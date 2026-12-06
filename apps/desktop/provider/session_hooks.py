"""Opt-in provider hooks. Receive lifecycle metadata. With phone approvals on, pass Claude Code's
permission requests to a paired phone and return its answer."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
from uuid import UUID

CLAUDE = {
    "SessionStart": "idle",
    "UserPromptSubmit": "working",
    "PermissionRequest": "needsInput",
    "Notification": "needsInput",
    "Stop": "turnFinished",
    "StopFailure": "failed",
    "SessionEnd": "unknown",
}
COPILOT = {
    "sessionStart": "idle",
    "userPromptSubmitted": "working",
    "agentStop": "turnFinished",
    "errorOccurred": "failed",
    "sessionEnd": "unknown",
}
# A phone answers within this many seconds, or Claude Code asks in the terminal.
WAIT = 90
# The hook waits only if a phone asked for requests this recently.
WATCHING = 10
POLL = 0.2
# Read-only tools need one tap on the phone. Every other tool needs a confirmation.
LOW = {"Read", "Glob", "Grep", "LS"}
# Claude Code needs these answers from its own dialog.
TERMINAL_ONLY = {"AskUserQuestion", "ExitPlanMode"}
WITHDRAWN_BY = {"UserPromptSubmit", "Stop", "StopFailure", "SessionEnd"}


def arguments(family, profile, event):
    return [
        sys.executable,
        "-I",
        str(Path(__file__).resolve()),
        "--event",
        family,
        str(profile),
        event,
    ]


def ours(item, mode):
    """An entry this script installed, in this or any earlier format or location."""
    text = json.dumps(item)
    return "session_hooks.py" in text and mode in text


def configuration(family, profile, on):
    if family == "claude":
        root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        config = root / "settings.json"
    else:
        root = (
            Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot") / "hooks"
        )
        config = root / "pip-local-status.json"

    def change(settings, hooks):
        for event in CLAUDE if family == "claude" else COPILOT:
            args = arguments(family, profile, event)
            if family == "claude":
                # Exec form needs no shell. Without Git Bash, Claude runs shell-form hooks in
                # PowerShell, and a failed PermissionRequest hook there denies the request.
                entry = {
                    "hooks": [
                        {
                            "type": "command",
                            "command": args[0],
                            "args": args[1:],
                            "timeout": 3,
                            "onFailure": "continue",
                        }
                    ]
                }
                if event == "Notification":
                    entry["matcher"] = "permission_prompt|idle_prompt"
            else:
                # Use the shell-free executable/argument form supplied by Copilot.
                entry = {
                    "type": "command",
                    "exec": args[0],
                    "args": args[1:],
                    "timeoutSec": 3,
                }
            place(hooks, event, "--event", entry if on else None)
        if family == "copilot":
            settings["version"] = 1

    rewrite(root, config, on, change)


def approvals(profile, on):
    """Adds or removes the Claude Code hook that asks a paired phone."""
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    entry = {
        "hooks": [
            {
                "type": "command",
                "command": sys.executable,
                "args": [
                    "-I",
                    str(Path(__file__).resolve()),
                    "--approve",
                    "claude",
                    str(profile),
                ],
                "timeout": WAIT + 10,
                "onFailure": "continue",
                "statusMessage": "Asking your phone through Pip",
            }
        ]
    }
    rewrite(
        root,
        root / "settings.json",
        on,
        lambda _, hooks: place(
            hooks, "PermissionRequest", "--approve", entry if on else None
        ),
    )


def place(hooks, event, mode, entry):
    group = hooks.get(event, [])
    if not isinstance(group, list):
        raise ValueError("Invalid hook list")
    group = [item for item in group if not ours(item, mode)]
    if entry:
        group.append(entry)
    if group:
        hooks[event] = group
    else:
        hooks.pop(event, None)


def rewrite(root, config, on, change):
    root.mkdir(parents=True, exist_ok=True)
    before = config.read_bytes() if config.exists() else None
    if not on and before is None:
        return
    settings = json.loads(before.decode("utf-8-sig")) if before else {}
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("Invalid hooks")
    change(settings, hooks)
    # Preserve unrelated settings. Refuse to overwrite concurrent external edits.
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
        staged = Path(f.name)
        f.write((json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())
    try:
        if (config.read_bytes() if config.exists() else None) != before:
            raise RuntimeError("Settings changed")
        os.replace(staged, config)
    finally:
        staged.unlink(missing_ok=True)


def observe(family, profile, event, payload):
    states = CLAUDE if family == "claude" else COPILOT
    if event not in states or payload.get("agent_id") or payload.get("subagentId"):
        return
    if event == "Notification" and payload.get("notification_type") not in (
        "permission_prompt",
        "idle_prompt",
    ):
        return
    status = states[event]
    if event == "sessionEnd":
        status = {
            "error": "failed",
            "abort": "interrupted",
            "timeout": "interrupted",
        }.get(payload.get("reason"), "unknown")
    ident = str(UUID(payload.get("session_id") or payload.get("sessionId")))
    # Ignore a stale installed hook after the Desk was removed or tracking disabled.
    db_path = profile / "coding-sessions.sqlite3"
    if not db_path.is_file():
        return
    with (
        closing(
            sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True, timeout=0.2)
        ) as db,
        db,
    ):
        db.execute("PRAGMA secure_delete=ON")
        sources = {
            r[0]
            for r in db.execute(
                "SELECT name FROM sources JOIN hook_sources USING(name)"
            )
        }
        accepted = ["claude"] if family == "claude" else ["copilot", "vsCode"]
        authorized = [s for s in accepted if s in sources]
        if not authorized:
            return
        # A shared CLI/editor hook cannot identify an unseen editor-only session.
        # Associate it with an ID discovered in an enabled source.
        discovered = db.execute(
            "SELECT source FROM observations WHERE id=?", (ident,)
        ).fetchall()
        allowed = [s for s in authorized if (s,) in discovered]
        if not allowed and family == "claude":
            allowed = ["claude"]
        if not allowed:
            return
        at = int(datetime.now(timezone.utc).timestamp())
        for source in allowed:
            db.execute(
                "INSERT INTO live_events(source,id,status,at) VALUES(?,?,?,?) ON CONFLICT(source,id) DO UPDATE SET status=excluded.status,at=excluded.at WHERE excluded.at>=live_events.at",
                (source, ident, status, at),
            )
        if family == "claude" and event in WITHDRAWN_BY:
            # The session moved on, so a request still on the phone no longer applies.
            try:
                db.execute("DELETE FROM approvals WHERE session=?", (ident,))
            except sqlite3.OperationalError:
                pass  # A Desk that hasn't opened since updating has no approvals yet.


def request(payload):
    """The project, tool, one-line detail and risk a phone shows for a permission request."""
    cwd = str(payload.get("cwd") or "")
    tool = str(payload.get("tool_name") or "")
    data = payload.get("tool_input")
    data = data if isinstance(data, dict) else {}
    if tool.startswith("mcp__") and tool.count("__") >= 2:
        _, server, name = tool.split("__", 2)
        detail = f"{server} · {name}"
    else:
        keys = ("command", "file_path", "notebook_path", "url", "query", "pattern", "path")
        detail = next(
            (data[k] for k in keys if isinstance(data.get(k), str) and data[k].strip()),
            "",
        )
        if cwd and detail and any(k in data for k in ("file_path", "notebook_path")):
            try:
                detail = str(Path(detail).relative_to(cwd))
            except ValueError:
                pass
    detail = " ".join(detail.split())
    if len(detail) > 300:
        detail = detail[:299] + "…"
    return Path(cwd).name if cwd else "", tool, detail, "low" if tool in LOW else "high"


def approve(profile, payload, wait=WAIT):
    """Waits for a paired phone to allow or deny one request. None leaves it to the terminal."""
    if payload.get("tool_name") in TERMINAL_ONLY:
        return None
    db_path = profile / "coding-sessions.sqlite3"
    if not db_path.is_file():
        return None
    session = str(UUID(payload.get("session_id")))
    project, tool, detail, risk = request(payload)
    with closing(
        sqlite3.connect(db_path.as_uri() + "?mode=rw", uri=True, timeout=1)
    ) as db:
        db.execute("PRAGMA secure_delete=ON")
        now = int(time.time())
        with db:
            on = db.execute(
                "SELECT EXISTS(SELECT 1 FROM approve_sources WHERE name='claude')"
            ).fetchone()[0]
            seen = db.execute("SELECT at FROM phone_watch").fetchone()
            if not on or not seen or seen[0] < now - WATCHING:
                return None
            key = secrets.token_urlsafe(18)
            db.execute(
                "INSERT INTO approvals(id,session,project,tool,detail,risk,asked,expires) VALUES(?,?,?,?,?,?,?,?)",
                (key, session, project, tool, detail, risk, now, now + wait),
            )
        try:
            deadline = time.monotonic() + wait
            while time.monotonic() < deadline:
                row = db.execute(
                    "SELECT decision FROM approvals WHERE id=?", (key,)
                ).fetchone()
                if row is None:
                    return None
                if row[0] in ("allow", "deny"):
                    return row[0]
                time.sleep(POLL)
            return None
        finally:
            with db:
                db.execute("DELETE FROM approvals WHERE id=?", (key,))


def output(decision):
    if decision == "allow":
        answer = {"behavior": "allow"}
    else:
        answer = {
            "behavior": "deny",
            "message": "Denied from Pip on your phone.",
            "interrupt": False,
        }
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PermissionRequest",
                "decision": answer,
            }
        }
    )


if __name__ == "__main__":
    try:
        mode, family, home, *event = sys.argv[1:]
        if family in ("claude", "copilot"):
            data = sys.stdin.buffer.read(1024 * 1024 + 1)
            if len(data) <= 1024 * 1024:
                if mode == "--event" and len(event) == 1:
                    observe(family, Path(home), event[0], json.loads(data))
                elif mode == "--approve" and family == "claude" and not event:
                    decision = approve(Path(home), json.loads(data))
                    if decision:
                        print(output(decision), flush=True)
    except Exception:
        # Best effort. Without an answer, Claude Code asks in the terminal as usual.
        pass
