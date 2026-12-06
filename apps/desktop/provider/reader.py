"""Bundled Windows helper. stdout contains only allowlisted local session metadata."""

from __future__ import annotations
from datetime import datetime
from contextlib import closing
import json
import math
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlsplit
from uuid import UUID


def uid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def stamp(value):
    if isinstance(value, (int, float)):
        return int(value / 1000 if value > 10**11 else value)
    try:
        return int(
            datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        )
    except (ValueError, OverflowError, OSError):
        return 0


def row(source, ident, title, project, status, at):
    return dict(
        source=source,
        id=ident,
        title=str(title or "Untitled session")[:240],
        project=str(project or "")[:32768],
        status=status,
        at=stamp(at),
    )


def tail(path):
    with path.open("rb") as stream:
        size = stream.seek(0, 2)
        if size > 256 * 1024:
            stream.seek(size - 256 * 1024)
            stream.readline()
        else:
            stream.seek(0)
        for line in stream:
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError, RecursionError):
                continue
            if isinstance(event, dict):
                yield event


COPILOT = {
    "session.start": "idle",
    "session.resume": "idle",
    "assistant.turn_start": "working",
    "user.message": "working",
    "tool.execution_start": "working",
    "tool.execution_complete": "working",
    "permission.requested": "needsInput",
    "user_input.requested": "needsInput",
    "permission.completed": "working",
    "user_input.completed": "working",
    "assistant.turn_end": "turnFinished",
    "session.task_complete": "taskComplete",
    "session.error": "failed",
    "abort": "interrupted",
}


def copilot(root, previous):
    if not root.exists():
        return [], "No local Copilot CLI session store found."
    rows = []
    for folder in root.iterdir():
        ident = uid(folder.name)
        if not ident or not folder.is_dir():
            continue
        meta = folder / "workspace.yaml"
        events = folder / "events.jsonl"
        if not meta.is_file():
            continue
        signature = f"{meta.stat().st_mtime_ns}/{events.stat().st_mtime_ns if events.is_file() else 0}"
        cached = previous.get(ident)
        if cached and cached.get("signature") == signature:
            rows.append(cached)
            continue
        import yaml

        with meta.open(encoding="utf-8-sig") as f:
            info = yaml.safe_load(f.read(131072)) or {}
        if not isinstance(info, dict):
            continue
        state = "unknown"
        at = stamp(info.get("updated_at")) or int(meta.stat().st_mtime)
        for event in tail(events) if events.is_file() else ():
            kind = event.get("type")
            next_state = COPILOT.get(kind)
            if state == "taskComplete" and kind in (
                "assistant.turn_end",
                "tool.execution_complete",
            ):
                next_state = None
            if kind == "session.idle" and state not in (
                "taskComplete",
                "interrupted",
                "failed",
            ):
                next_state = (
                    "interrupted"
                    if (event.get("data") or {}).get("aborted")
                    else "idle"
                )
            if next_state:
                state, at = next_state, stamp(event.get("timestamp")) or at
        result = row(
            "copilot",
            ident,
            info.get("name") or "Copilot session",
            info.get("cwd"),
            state,
            at,
        )
        rows.append(dict(result, signature=signature))
    return rows, ""


def claude(root, previous, live=None):
    # Claude Code keeps <pid>.json status files next to its projects folder.
    live = claude_live(root.parent / "sessions") if live is None else live
    paths = {p.stem: p for p in root.glob("*/*.jsonl") if uid(p.stem)}
    signatures = {}
    for ident, path in paths.items():
        metadata = path.stat()
        signatures[ident] = f"{metadata.st_mtime_ns}/{metadata.st_size}"
    # The SDK's metadata comes from the same JSONL files. A warm refresh can
    # reuse all verified observations without importing the SDK or reading text.
    if (
        previous
        and previous.keys() == paths.keys()
        and all(
            previous[ident].get("signature") == signature
            for ident, signature in signatures.items()
        )
    ):
        return [settled(r, live) for r in previous.values()], ""
    from claude_agent_sdk import list_sessions

    rows = []
    for item in list_sessions():
        ident = uid(item.session_id)
        if not ident:
            continue
        path = paths.get(ident)
        signature = signatures.get(ident, str(item.last_modified))
        cached = previous.get(ident)
        if cached and cached.get("signature") == signature:
            rows.append(settled(cached, live))
            continue
        status, at = "unknown", stamp(item.last_modified)
        for event in tail(path) if path else ():
            if event.get("sessionId") != ident or event.get("isSidechain"):
                continue
            msg = event.get("message") or {}
            kind = event.get("type")
            value = None
            if kind == "user":
                value = "working"
            if kind == "system" and event.get("subtype") == "turn_duration":
                value = "turnFinished"
            if kind == "assistant" and isinstance(msg, dict):
                if event.get("isApiErrorMessage"):
                    value = "failed"
                elif msg.get("stop_reason") == "end_turn":
                    value = "turnFinished"
                elif msg.get("stop_reason") == "tool_use":
                    value = (
                        "needsInput"
                        if any(
                            isinstance(b, dict) and b.get("name") == "AskUserQuestion"
                            for b in msg.get("content", [])
                        )
                        else "working"
                    )
            if value:
                status, at = value, stamp(event.get("timestamp")) or at
        rows.append(
            settled(
                dict(
                    row(
                        "claude",
                        ident,
                        item.custom_title or "Claude session",
                        item.cwd,
                        status,
                        at,
                    ),
                    signature=signature,
                    evidence=[status, stamp(at)],
                ),
                live,
            )
        )
    return rows, "" if root.is_dir() else "No local Claude Code session store found."


CLAUDE_LIVE = {"busy": "working", "shell": "working", "waiting": "needsInput", "idle": "idle"}


def process_alive(pid, start=None):
    """Whether this process still runs. `start` is its creation time as a Windows FILETIME."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except PermissionError:
            return True
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        # Access denied means it exists, for example an elevated Claude Code.
        return ctypes.get_last_error() == 5
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
            return False
        if start is None:
            return True
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return True
        created = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        # Windows can give a dead session's process ID to another program.
        return abs(created - start) < 10_000_000
    finally:
        kernel.CloseHandle(handle)


def claude_live(folder, alive=process_alive):
    """Claude Code's own status files: session id -> (status, at, running).

    A session that was killed leaves its file behind, so a file only counts as current while its
    process runs. Only the status fields are kept.
    """
    found = {}
    if not folder.is_dir():
        return found
    for path in folder.glob("*.json"):
        try:
            if path.stat().st_size > 65536:
                continue
            record = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, UnicodeError, RecursionError):
            continue
        if not isinstance(record, dict):
            continue
        ident, pid = uid(record.get("sessionId")), record.get("pid")
        if not ident or type(pid) is not int or pid <= 0:
            continue
        start = record.get("procStart")
        start = int(start) if str(start).isdigit() else None
        at = stamp(record.get("statusUpdatedAt") or record.get("updatedAt") or 0)
        current = (CLAUDE_LIVE.get(record.get("status")), at, alive(pid, start))
        earlier = found.get(ident)
        # A resumed session can leave an older file behind. Trust a running one, then the newest.
        if earlier and (earlier[2], earlier[1]) >= (current[2], current[1]):
            continue
        found[ident] = current
    return found


def settle(status, at, live):
    """The transcript's last status, corrected by Claude Code's own status file when there is one."""
    if not live:
        return status, at
    live_status, live_at, running = live
    if running:
        return (live_status, max(at, live_at)) if live_status else (status, at)
    # The process has gone, so a turn still marked active ended without finishing.
    if status in ("working", "needsInput"):
        return "interrupted", max(at, live_at)
    return status, at


def settled(record, live):
    status, at = record.get("evidence") or (record.get("status"), record.get("at"))
    status, at = settle(status, at, live.get(record.get("id")))
    return dict(record, status=status, at=at)


def folder_path(uri):
    parts = urlsplit(uri or "")
    if parts.scheme != "file" or parts.netloc:
        return ""
    return unquote(parts.path).lstrip("/") if os.name == "nt" else unquote(parts.path)


EDITOR_COPILOT_SCHEMES = {"copilotcli", "copilot-cli", "agent-host-copilotcli"}


def editor(user):
    rows = []
    if not user.is_dir():
        return [], "VS Code has no local profile on this PC."
    profiles = [user] + list((user / "profiles").glob("*"))
    for profile in profiles:
        databases = [
            profile / "globalStorage" / "state.vscdb",
            *(profile / "workspaceStorage").glob("*/state.vscdb"),
        ]
        for path in databases:
            if not path.is_file():
                continue
            with closing(
                sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)
            ) as db:
                found = db.execute(
                    "SELECT value FROM ItemTable WHERE key=?",
                    ("chat.ChatSessionStore.index",),
                ).fetchone()
            if not found:
                continue
            index = json.loads(found[0])
            if index.get("version") != 1:
                raise ValueError("Unsupported VS Code session index")
            workspace = path.parent / "workspace.json"
            fallback = (
                folder_path(
                    json.loads(workspace.read_text(encoding="utf-8-sig")).get("folder")
                )
                if workspace.exists()
                else ""
            )
            for key, m in index["entries"].items():
                scheme = urlsplit(key).scheme
                external = scheme in EDITOR_COPILOT_SCHEMES
                if scheme and scheme != "vscode-chat-session" and not external:
                    continue
                if m.get("isEmpty") or (m.get("isExternal") and not external):
                    continue
                ident = uid(m.get("sessionId")) or uid(urlsplit(key).path.strip("/"))
                if not ident:
                    continue
                if external:
                    link = urlsplit(key)
                    if (
                        link.netloc
                        or link.query
                        or link.fragment
                        or uid(link.path.removeprefix("/")) != ident
                    ):
                        continue
                timing = m.get("timing") or {}
                end = timing.get("lastRequestEnded") or 0
                start = timing.get("lastRequestStarted") or 0
                state = "turnFinished" if end and end >= start else "unknown"
                result = row(
                    "vsCode",
                    ident,
                    m.get("title"),
                    folder_path(m.get("workingDirectory")) or fallback,
                    state,
                    max(start, end, m.get("lastMessageDate") or 0),
                )
                if external:
                    result["editor_scheme"] = scheme
                rows.append(result)
    return (
        rows,
        "Coverage includes locally indexed editor chats. VS Code can omit older or extension-owned sessions.",
    )


def codex_status(s):
    kind = s.get("type")
    flags = s.get("activeFlags") or []
    if kind == "active":
        return (
            "needsInput"
            if any(f in ("waitingOnApproval", "waitingOnUserInput") for f in flags)
            else "working"
        )
    return {"idle": "idle", "systemError": "failed"}.get(kind, "unknown")


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def codex_limits(result):
    """Codex's usage windows: how much is used and when each resets. Plan and credit details stay out."""
    if not isinstance(result, dict):
        return []
    by_id = result.get("rateLimitsByLimitId")
    rate = by_id.get("codex") if isinstance(by_id, dict) else None
    if not isinstance(rate, dict):
        rate = result.get("rateLimits")
    if not isinstance(rate, dict):
        return []
    limits = []
    for key in ("primary", "secondary"):
        window = rate.get(key)
        if not isinstance(window, dict) or not number(window.get("usedPercent")):
            continue
        minutes, reset = window.get("windowDurationMins"), window.get("resetsAt")
        minutes = int(minutes) if number(minutes) and 0 < minutes <= 525600 else 0
        reset = int(reset) if number(reset) and 0 <= reset <= 253402300799 else 0
        label = {300: "5-hour", 10080: "Weekly"}.get(minutes) or (
            f"{minutes / 1440:g}-day" if minutes >= 1440 else f"{minutes / 60:g}-hour" if minutes else key.title()
        )
        limits.append(dict(label=label, used_percent=max(0, window["usedPercent"]), resets_at=reset, window_minutes=minutes))
    return limits


def codex_pages(command, on_limits=None):
    proc = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    messages = queue.Queue(maxsize=128)

    def read():
        try:
            for line in proc.stdout:
                try:
                    messages.put(json.loads(line), timeout=2)
                except (ValueError, UnicodeError):
                    continue
        except (OSError, queue.Full):
            pass
        finally:
            try:
                messages.put(None, timeout=1)
            except queue.Full:
                pass

    listener = threading.Thread(target=read, daemon=True)
    listener.start()
    seq = 0

    def call(method, params):
        nonlocal seq
        seq += 1
        proc.stdin.write(
            (json.dumps(dict(id=seq, method=method, params=params)) + "\n").encode()
        )
        proc.stdin.flush()
        end = time.monotonic() + 6
        while time.monotonic() < end:
            response = messages.get(timeout=max(0.01, end - time.monotonic()))
            if response is None:
                raise RuntimeError("Codex runtime disconnected")
            if response.get("id") == seq:
                if "error" in response:
                    raise RuntimeError("Codex runtime returned an error")
                return response["result"]
        raise TimeoutError()

    try:
        call(
            "initialize",
            {
                "clientInfo": {
                    "name": "pip_desk",
                    "title": "Pip Desk",
                    "version": "0.3.0",
                },
                "capabilities": {},
            },
        )
        proc.stdin.write(b'{"method":"initialized"}\n')
        proc.stdin.flush()
        rows = []
        for archived in (False, True):
            cursor = None
            seen = set()
            while True:
                page = call(
                    "thread/list",
                    {
                        "limit": 100,
                        "cursor": cursor,
                        "archived": archived,
                        "modelProviders": [],
                        "sourceKinds": [
                            "cli",
                            "vscode",
                            "exec",
                            "appServer",
                            "subAgent",
                            "subAgentReview",
                            "subAgentCompact",
                            "subAgentThreadSpawn",
                            "subAgentOther",
                            "unknown",
                        ],
                    },
                )
                for item in page["data"]:
                    ident = uid(item.get("id"))
                    if ident:
                        rows.append(
                            row(
                                "codex",
                                ident,
                                item.get("name") or "Codex session",
                                item.get("cwd"),
                                codex_status(item.get("status") or {}),
                                item.get("updatedAt"),
                            )
                        )
                cursor = page.get("nextCursor")
                if not cursor:
                    break
                if cursor in seen:
                    raise RuntimeError("Codex repeated a page")
                seen.add(cursor)
        if on_limits:
            # Older Codex releases take no parameters. A missing or failed read leaves the sessions intact.
            for params in ({"excludeResetCreditDetails": True, "supportsLunaReserve": False}, {}):
                try:
                    on_limits(codex_limits(call("account/rateLimits/read", params)))
                    break
                except (RuntimeError, TimeoutError, queue.Empty):
                    continue
        return rows
    finally:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        listener.join(timeout=3)
        proc.stdout.close()


def codex(on_limits=None):
    exe = shutil.which("codex.exe")
    if exe:
        for args in (["app-server", "proxy"], ["app-server", "--listen", "stdio://"]):
            try:
                rows = codex_pages([exe, *args], on_limits)
                return (
                    rows,
                    ""
                    if "proxy" in args
                    else "Stored threads are visible. Live status requires the owning Codex runtime.",
                )
            except (
                RuntimeError,
                OSError,
                TimeoutError,
                queue.Empty,
                subprocess.TimeoutExpired,
            ):
                continue
    index = (
        Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        / "session_index.jsonl"
    )
    if not index.is_file():
        raise RuntimeError("Codex session list is unavailable")
    rows = []
    with index.open("rb") as f:
        for line in f:
            try:
                record = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            ident = uid(record.get("id"))
            if ident:
                rows.append(
                    row(
                        "codex",
                        ident,
                        record.get("thread_name"),
                        "",
                        "unknown",
                        record.get("updated_at"),
                    )
                )
    return (
        rows,
        "Showing the local Codex history index. Live status and some older threads are unavailable.",
    )


def discover(source, previous, on_limits=None):
    if source == "codex":
        return codex(on_limits)
    if source == "claude":
        return claude(
            Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
            / "projects",
            previous,
        )
    if source == "copilot":
        return copilot(
            Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")
            / "session-state",
            previous,
        )
    if source == "vsCode":
        return editor(Path(os.environ["APPDATA"]) / "Code" / "User")
    raise ValueError("Unknown provider")


if __name__ == "__main__":
    try:
        request = json.load(sys.stdin)
        usage = []
        if request.get("mode") == "hooks":
            from session_hooks import configuration

            configuration(
                request["family"], Path(request["profile"]), request["enabled"]
            )
            rows, notice = [], ""
        elif request.get("mode") == "approvals":
            from session_hooks import approvals

            approvals(Path(request["profile"]), request["enabled"])
            rows, notice = [], ""
        else:
            rows, notice = discover(
                request["source"],
                request.get("previous", {}),
                usage.append if request.get("limits") else None,
            )
        message = {"rows": rows, "notice": notice}
        if usage:
            message["limits"] = usage[0]
        print(json.dumps(message, ensure_ascii=True))
    except Exception:
        # Paths, messages and provider payloads must not enter telemetry or UI on failure.
        print(
            '{"error":"Provider metadata could not be read. Previous observations are still available."}'
        )
        sys.exit(1)
