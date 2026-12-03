"""Explicit user-operated desktop sessions and provider MCP tools."""

import asyncio
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import uuid
from tkinter import ttk, filedialog, simpledialog, messagebox
from urllib.parse import urlsplit, parse_qs
import webbrowser

SERVERS = {
    "Gmail": "https://gmailmcp.googleapis.com/mcp/v1",
    "Drive": "https://drivemcp.googleapis.com/mcp/v1",
    "Notion": "https://mcp.notion.com/mcp",
}
REDIRECT = "http://127.0.0.1:47639/callback"


async def request_tools(home, provider, tool="", args=None):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import (
        OAuthClientMetadata,
        OAuthClientInformationFull,
        OAuthToken,
    )
    from phone_inbox import protect

    url = SERVERS[provider]

    class Vault:
        def file(self, key):
            return home / ("mcp-" + provider + "-" + key + ".dpapi")

        def read(self, key, kind):
            path = self.file(key)
            return (
                kind.model_validate_json(protect(path.read_text(), True))
                if path.exists()
                else None
            )

        def write(self, key, obj):
            path = self.file(key)
            temp = path.with_suffix(".tmp")
            temp.write_text(protect(obj.model_dump_json()))
            os.replace(temp, path)

        async def get_tokens(self):
            return self.read("token", OAuthToken)

        async def set_tokens(self, value):
            self.write("token", value)

        async def get_client_info(self):
            if provider != "Notion" and os.getenv("PIP_GOOGLE_CLIENT_ID"):
                secret = os.getenv("PIP_GOOGLE_CLIENT_SECRET")
                return OAuthClientInformationFull(
                    client_id=os.environ["PIP_GOOGLE_CLIENT_ID"],
                    client_secret=secret,
                    redirect_uris=[REDIRECT],
                    token_endpoint_auth_method="client_secret_post"
                    if secret
                    else "none",
                )
            return self.read("client", OAuthClientInformationFull)

        async def set_client_info(self, value):
            self.write("client", value)

    server = None
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            if parts.path != "/callback":
                self.send_error(404)
                return
            result.update(parse_qs(parts.query))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Return to Pip.")

    async def redirect(address):
        nonlocal server
        if urlsplit(address).scheme != "https":
            raise ValueError("Expected a secure provider sign-in.")
        server = HTTPServer(("127.0.0.1", 47639), Callback)
        server.timeout = 1
        webbrowser.open(address)

    async def callback():
        deadline = asyncio.get_running_loop().time() + 150
        while not result and asyncio.get_running_loop().time() < deadline:
            await asyncio.to_thread(server.handle_request)
        if not result.get("code"):
            raise ValueError("Provider sign-in was cancelled or expired.")
        return result["code"][0], result.get("state", [None])[0]

    token = os.getenv("PIP_" + provider.upper() + "_TOKEN")
    auth = (
        None
        if token
        else OAuthClientProvider(
            url,
            OAuthClientMetadata(client_name="Pip desktop", redirect_uris=[REDIRECT]),
            Vault(),
            redirect_handler=redirect,
            callback_handler=callback,
        )
    )
    try:
        async with streamablehttp_client(
            url,
            auth=auth,
            headers={"Authorization": "Bearer " + token} if token else {},
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                if tool:
                    answer = await session.call_tool(tool, args or {})
                    return answer.model_dump_json(indent=2)[:28000]
                tools = []
                cursor = None
                while True:
                    page = await session.list_tools(cursor=cursor)
                    tools.extend(page.tools)
                    cursor = page.nextCursor
                    if not cursor:
                        break
                return {it.name: it.inputSchema for it in tools}
    finally:
        if server:
            server.server_close()


def executable(provider):
    if sys.platform == "darwin":
        name = "claude" if provider == "Claude" else "copilot"
        from desktop_paths import data_root
        candidates = [shutil.which(name), Path.home() / ".local/bin" / name]
        modules = data_root() / "DesktopRuntime/tools/node_modules"
        if name == "copilot":
            import platform
            architecture = {"arm64": "arm64", "x86_64": "x64"}.get(platform.machine())
            if architecture:
                candidates.append(modules / f"@github/copilot-darwin-{architecture}/copilot")
        candidates.append(modules / ".bin" / name)
        if name == "claude" and (sdk := find_spec("claude_agent_sdk")) and sdk.origin:
            candidates.append(Path(sdk.origin).parent / "_bundled/claude")
        for path in candidates:
            if path and os.access(path, os.X_OK) and Path(path).is_file():
                return str(path)
        raise ValueError(f"Install and sign in to the {provider} CLI on this Mac.")
    if provider == "Claude":
        standalone = (
            Path(os.environ["LOCALAPPDATA"]) / "PipTools" / "bin" / "claude.exe"
        )
        if standalone.is_file():
            return str(standalone)
        local = (
            Path(os.environ["LOCALAPPDATA"])
            / "PipTools"
            / "node_modules"
            / "@anthropic-ai"
        )
        for path in local.glob("**/claude.exe"):
            return str(path)
    path = shutil.which("claude.exe" if provider == "Claude" else "copilot.exe")
    if not path and provider == "Claude":
        sdk = find_spec("claude_agent_sdk")
        if sdk and sdk.origin:
            bundled = Path(sdk.origin).parent / "_bundled" / "claude.exe"
            if bundled.is_file():
                return str(bundled)
    if not path:
        raise ValueError("Install and sign in to " + provider + " CLI on this laptop.")
    return path


def claude_session_choices(folder):
    from claude_agent_sdk import list_sessions

    choices = []
    project = Path(folder).resolve()
    for session in list_sessions(directory=folder, include_worktrees=False, limit=50):
        # Distinct paths can encode to the same Claude project directory.
        if not session.cwd or Path(session.cwd).resolve() != project:
            continue
        date = datetime.fromtimestamp(session.last_modified / 1000).strftime("%Y-%m-%d %H:%M")
        title = session.custom_title or session.git_branch or "Claude session"
        choices.append((f"{title} · {date} · {session.session_id[:8]}", session.session_id))
    return choices


def read_claude_choices(folder):
    # Keep the SDK and its dependencies out of the desktop process.
    result = subprocess.run(
        [sys.executable, __file__, "--list-claude", folder],
        capture_output=True, encoding="utf-8", timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise ValueError("Could not read local Claude sessions. You can still link one by ID.")
    return json.loads(result.stdout)


def linked_sessions(app):
    return json.loads(app.j.get("cli_sessions") or "{}")


def start_terminal(provider, folder, args):
    if not Path(folder).is_dir():
        raise ValueError("The linked project folder is missing: " + str(folder))
    if sys.platform == "darwin":
        from macos.workspace import terminal
        return terminal(executable(provider), folder, args)
    child = subprocess.Popen([executable(provider), *args], cwd=folder,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
    threading.Thread(target=child.wait, daemon=True).start()


def new_session(app, provider, folder, label):
    sessions = linked_sessions(app)
    label = label.strip()
    if not label or any(label.casefold() == key.casefold() for key in sessions):
        raise ValueError("Choose a new session name.")
    ident = str(uuid.uuid4())
    start_terminal(provider, folder, ["--session-id", ident])
    sessions[label] = [provider, str(folder), ident]
    app.j.set("cli_sessions", json.dumps(sessions))
    return label


def check_sessions(app, sessions, notify):
    from session_status import session_status

    def read():
        lines = []
        for label, (provider, folder, ident) in sessions.items():
            try:
                status = session_status(provider, folder, ident)
            except (OSError, ValueError) as error:
                status = str(error)
            lines.append(f"{label} ({provider}) · {status}")
        return "\n".join(lines)

    app.task("Checking session status", read, notify, notify)


class WorkspaceTools(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Pip · Tools and sessions")
        self.geometry("600x585")
        self.columnconfigure(0, weight=1)
        area = ttk.Frame(self, padding=18)
        area.grid(sticky="nsew")
        area.columnconfigure(0, weight=1)
        self.sessions = linked_sessions(app)
        ttk.Label(area, text="Coding sessions", font=("Segoe UI", 15, "bold")).grid(
            sticky="w"
        )
        self.saved = ttk.Combobox(area, state="readonly", values=list(self.sessions))
        self.saved.grid(sticky="ew", pady=5)
        row = ttk.Frame(area)
        row.grid(sticky="w")
        for name in ("Claude", "Copilot"):
            ttk.Button(
                row, text="New " + name, command=lambda n=name: self.launch(n)
            ).pack(side="left")
        ttk.Button(row, text="Link existing", command=self.link_session).pack(side="left")
        ttk.Button(row, text="Resume selected", command=self.resume).pack(side="left")
        ttk.Button(row, text="Check status", command=self.check_selected).pack(side="left")
        ttk.Button(area, text="Prepare project handoff…", command=self.handoff).grid(sticky="w", pady=(4, 0))
        ttk.Label(area, text="Connected tools", font=("Segoe UI", 15, "bold")).grid(
            sticky="w", pady=(18, 4)
        )
        row = ttk.Frame(area)
        row.grid(sticky="ew")
        self.provider = ttk.Combobox(
            row, state="readonly", values=list(SERVERS), width=12
        )
        self.provider.set("Gmail")
        self.provider.pack(side="left")
        self.provider.bind("<<ComboboxSelected>>", lambda _: self.clear())
        self.schemas = {}
        self.tool = ttk.Combobox(area, state="readonly")
        ttk.Button(row, text="Connect and list tools", command=self.discover).pack(
            side="left"
        )
        self.task_text = ttk.Entry(area)
        self.task_text.grid(sticky="ew", pady=(6, 1))
        ttk.Button(
            area, text="Draft tool arguments from my request", command=self.draft
        ).grid(sticky="w")
        self.tool.grid(sticky="ew", pady=5)
        self.tool.bind("<<ComboboxSelected>>", lambda _: self.describe())
        self.schema = tk.Text(area, height=6, wrap="word")
        self.schema.grid(sticky="ew")
        ttk.Label(area, text="Arguments (JSON)").grid(sticky="w")
        self.arguments = tk.Text(area, height=4)
        self.arguments.grid(sticky="ew")
        self.arguments.insert("1.0", "{}")
        ttk.Button(area, text="Run selected tool…", command=self.run).grid(sticky="w")
        self.status = ttk.Label(area, text="", wraplength=540)
        self.status.grid(sticky="w", pady=4)
        self.activity = False
        ttk.Button(area, text="Sync local Supermemory", command=self.sync_memory).grid(
            sticky="w", pady=(10, 0)
        )

    def sync_memory(self):
        from sync_memory import sync

        key = os.getenv("PIP_LOCAL_MEMORY_KEY", "")
        if not key:
            self.status.config(
                text="Set PIP_LOCAL_MEMORY_KEY to the first-boot key from your local Supermemory server."
            )
            return
        namespace = os.getenv("PIP_LOCAL_MEMORY_NAMESPACE", "desk-buddy")
        self.call(
            lambda: sync(self.app.library, namespace, key),
            lambda count: self.status.config(text=f"Synced {count} changed records."),
        )

    def clear(self):
        self.schemas = {}
        self.tool.set("")
        self.tool["values"] = ()
        self.describe()

    def describe(self):
        self.schema.delete("1.0", "end")
        self.schema.insert(
            "1.0", json.dumps(self.schemas.get(self.tool.get(), {}), indent=2)
        )

    def call(self, work, done):
        if self.activity:
            return
        self.activity = True
        self.status.config(text="Contacting provider…")

        def finish(value, error=False):
            self.activity = False
            if self.winfo_exists():
                self.status.config(text=str(value) if error else "Ready.")
                if not error:
                    done(value)

        self.app.task("MCP request", work, finish, lambda text: finish(text, True))

    def discover(self):
        name = self.provider.get()
        self.clear()

        def done(value):
            if self.provider.get() != name:
                return
            self.schemas = value
            self.tool["values"] = list(value)
            if value:
                self.tool.current(0)
                self.describe()

        self.call(lambda: asyncio.run(request_tools(self.app.j.home, name)), done)

    def draft(self):
        from brain import stream_reply

        goal = self.task_text.get().strip()
        if not goal or not self.schemas:
            self.status.config(
                text="Connect a provider and enter what you want to do first."
            )
            return
        provider = self.provider.get()
        words = set(re.findall(r"[a-z]{3,}", goal.lower()))

        def score(name):
            vocab = set(
                re.findall(
                    r"[a-z]{3,}", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower()
                )
            )
            return len(vocab & words)

        names = sorted(self.schemas, key=score, reverse=True)[:6]
        schema = {name: self.schemas[name] for name in names}

        def work():
            value = stream_reply(
                "Draft ONE provider tool call for the user's request. Use only the supplied schema. "
                'Reply with JSON {"tool":"name","arguments":{}}. If information is missing, use an empty tool. '
                + "\nAvailable tools: "
                + json.dumps(schema)[:14000]
                + "\nRequest: "
                + goal
            )
            raw = value.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            proposal = json.loads(raw)
            if proposal.get("tool") not in schema or not isinstance(
                proposal.get("arguments"), dict
            ):
                raise ValueError(
                    "Pip needs more detail. You can also select a tool manually."
                )
            return proposal

        def done(proposal):
            if self.provider.get() != provider:
                return
            self.tool.set(proposal["tool"])
            self.describe()
            self.arguments.delete("1.0", "end")
            self.arguments.insert("1.0", json.dumps(proposal["arguments"], indent=2))
            self.status.config(
                text="Draft ready. Review the tool and arguments before running."
            )

        self.call(work, done)

    def run(self):
        name, tool = self.provider.get(), self.tool.get()
        if tool not in self.schemas:
            return
        try:
            args = json.loads(self.arguments.get("1.0", "end"))
            if not isinstance(args, dict):
                raise ValueError("Use a JSON object.")
        except ValueError as error:
            self.status.config(text=str(error))
            return
        if messagebox.askokcancel(
            "Run provider tool",
            name + " · " + tool + "\n" + json.dumps(args, ensure_ascii=False)[:800],
            parent=self,
        ):
            self.call(
                lambda: asyncio.run(request_tools(self.app.j.home, name, tool, args)),
                lambda value: self.app.read_window(name + " · " + tool, value),
            )

    def launch(self, provider):
        folder = filedialog.askdirectory(parent=self, title="Session project")
        if not folder:
            return
        label = simpledialog.askstring(provider, "Session name", parent=self)
        if not label:
            return
        try:
            label = new_session(self.app, provider, folder, label)
        except (OSError, ValueError) as error:
            self.status.config(text=str(error))
            return
        self.refresh_sessions(label)
        self.status.config(text=provider + " session opened.")

    def refresh_sessions(self, selected=None):
        self.sessions = linked_sessions(self.app)
        self.saved["values"] = list(self.sessions)
        if selected:
            self.saved.set(selected)

    def check_selected(self):
        self.refresh_sessions()
        label = self.saved.get()
        if label not in self.sessions:
            self.status.config(text="Select a linked session to check.")
            return
        def show(text):
            if self.winfo_exists():
                self.status.config(text=text)
        self.status.config(text="Checking local session records…")
        check_sessions(self.app, {label: self.sessions[label]}, show)

    def handoff(self):
        from project_panel import checkpoint_card
        project = self.app.j.get("project")
        rows = self.app.j.checkpoints(project)
        if not rows:
            self.status.config(text="Save a project checkpoint in Desk first.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Project handoff")
        dialog.transient(self)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Review the checkpoint, source links and next action for the receiving session.").pack(anchor="w")
        body = tk.Text(frame, width=68, height=9, wrap="word")
        body.insert("1.0", checkpoint_card(rows))
        body.pack(fill="both", expand=True, pady=6)
        ttk.Label(frame, text="Last action you completed").pack(anchor="w")
        last = ttk.Entry(frame)
        last.pack(fill="x")
        ttk.Label(frame, text="You can add a source link or file path to the text above.").pack(anchor="w", pady=4)
        status = ttk.Label(frame)
        def copy():
            text = body.get("1.0", "end-1c").strip()
            if not text or not last.get().strip():
                status.config(text="Include the checkpoint and your last action before copying.")
                return
            self.app.copy(text + "\nLast action completed: " + last.get().strip())
            self.status.config(text="Handoff copied. Open the receiving session and paste it there.")
            dialog.destroy()
        ttk.Button(frame, text="Copy handoff", command=copy).pack(anchor="w", pady=4)
        status.pack(anchor="w")
        last.focus_set()

    def link_session(self):
        dialog = tk.Toplevel(self)
        dialog.title("Link a coding session")
        dialog.transient(self)
        form = ttk.Frame(dialog, padding=16)
        form.pack(fill="both", expand=True)
        provider = ttk.Combobox(form, state="readonly", values=("Claude", "Copilot"))
        provider.set("Claude")
        provider.pack(fill="x")
        name, ident = tk.StringVar(dialog), tk.StringVar(dialog)
        for caption, value in (("Name in Pip", name), ("Existing session ID or name", ident)):
            ttk.Label(form, text=caption).pack(anchor="w", pady=(7, 2))
            ttk.Entry(form, textvariable=value, width=44).pack(fill="x")
        folder = ""
        choices = []
        suggested = ""
        matches = ttk.Combobox(form, state="readonly")
        message = ttk.Label(form, wraplength=365)

        def reset(_event=None):
            nonlocal folder, choices, suggested
            folder, choices = "", []
            if name.get() == suggested:
                name.set("")
            suggested = ""
            matches.pack_forget()
            ident.set("")
            message.config(text="")

        def select(_event):
            nonlocal suggested
            row = matches.current()
            if 0 <= row < len(choices):
                caption, session_id = choices[row]
                ident.set(session_id)
                if not name.get().strip() or name.get() == suggested:
                    name.set(caption)
                suggested = caption

        def browse():
            nonlocal folder, choices
            chosen = filedialog.askdirectory(parent=dialog, title="Choose the original project folder")
            if not chosen:
                return
            reset()
            folder = chosen
            if provider.get() == "Claude" and find_spec("claude_agent_sdk"):
                message.config(text="Finding local sessions…")

                def show(items):
                    nonlocal choices
                    if not dialog.winfo_exists() or folder != chosen or provider.get() != "Claude":
                        return
                    choices = items
                    matches.configure(values=[item[0] for item in items])
                    matches.set("")
                    if items:
                        matches.pack(fill="x", before=message)
                    message.config(text="Choose a session to link." if items else "No sessions found in this folder. You can also enter an ID above.")

                def failed(text):
                    if dialog.winfo_exists() and folder == chosen and provider.get() == "Claude":
                        message.config(text=text)

                self.app.task("Find Claude sessions", lambda: read_claude_choices(chosen), show, failed)
            elif self.start(provider.get(), folder, ["--resume"]):
                message.config(text="The CLI picker is open. You can resume there, or enter its session ID here to save a shortcut.")
            else:
                message.config(text=self.status.cget("text"))

        provider.bind("<<ComboboxSelected>>", reset)
        matches.bind("<<ComboboxSelected>>", select)
        ttk.Button(form, text="Browse sessions…", command=browse).pack(anchor="w", pady=6)
        message.pack(anchor="w")

        def link():
            label, session_id = name.get().strip(), ident.get().strip()
            self.refresh_sessions()
            if not label or any(label.casefold() == key.casefold() for key in self.sessions):
                message.config(text="Choose a new name for this session.")
                return
            if not re.fullmatch(r"[\w][\w .-]{0,127}", session_id):
                message.config(text="Enter the ID or name from the CLI session picker.")
                return
            project = folder or filedialog.askdirectory(parent=dialog, title="Choose the original project folder")
            if not project:
                return
            self.sessions[label] = [provider.get(), project, session_id]
            self.app.j.set("cli_sessions", json.dumps(self.sessions))
            self.saved["values"] = list(self.sessions)
            self.saved.set(label)
            dialog.destroy()
            self.status.config(text="Session linked. Choose Resume selected to open it.")

        ttk.Button(form, text="Link session", command=link).pack(anchor="w", pady=8)
        provider.focus_set()

    def resume(self):
        item = self.sessions.get(self.saved.get())
        if item:
            name, folder, ident = item
            self.start(name, folder, ["--resume", ident])

    def start(self, name, folder, args):
        try:
            start_terminal(name, folder, args)
        except (OSError, ValueError) as error:
            self.status.config(text=str(error))
            return False
        self.status.config(text=name + " session opened.")
        return True


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--list-claude":
    if not Path(sys.argv[2]).is_dir():
        sys.exit(1)
    print(json.dumps(claude_session_choices(sys.argv[2])))
