"""Opt-in provider hooks. Receive lifecycle metadata, never answer provider approvals."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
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
    root.mkdir(parents=True, exist_ok=True)
    before = config.read_bytes() if config.exists() else None
    settings = json.loads(before.decode("utf-8-sig")) if before else {}
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("Invalid hooks")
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
        group = hooks.get(event, [])
        if not isinstance(group, list):
            raise ValueError("Invalid hook list")
        group = [item for item in group if not ours(item, "--event")]
        if on:
            group.append(entry)
        if group:
            hooks[event] = group
        else:
            hooks.pop(event, None)
    if family == "copilot":
        settings["version"] = 1
    if not on and before is None:
        return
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


if __name__ == "__main__":
    try:
        _, mode, family, home, event = sys.argv
        if mode == "--event" and family in ("claude", "copilot"):
            data = sys.stdin.buffer.read(1024 * 1024 + 1)
            if len(data) <= 1024 * 1024:
                observe(family, Path(home), event, json.loads(data))
    except Exception:
        # Observation is best effort. Never affect an agent's execution or approvals.
        pass
