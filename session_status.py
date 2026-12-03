"""Read the last recorded activity of a coding session linked by the user."""

from datetime import datetime
import json
import os
from pathlib import Path
import re
from uuid import UUID

def canonical_id(value):
    try:
        return str(UUID(value))
    except (ValueError, AttributeError):
        return None


def copilot_log(folder, ident):
    try:
        import yaml
    except ImportError:
        raise ValueError("Install the Windows desktop requirements to read Copilot session metadata.") from None
    root = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot") / "session-state"
    uid = canonical_id(ident)
    exact = root / uid if uid else None
    # Older Pip versions gave Copilot a UUID as its display name. Its actual
    # directory uses a different UUID, so also resolve user-linked names.
    candidates = [exact] if exact and exact.is_dir() else root.glob("*")
    matches = []
    for candidate in candidates:
        if not canonical_id(candidate.name):
            continue
        try:
            with (candidate / "workspace.yaml").open(encoding="utf-8-sig") as stream:
                meta = yaml.safe_load(stream.read(131072))
        except (OSError, ValueError, yaml.YAMLError):
            continue
        if not isinstance(meta, dict) or not meta.get("cwd") or Path(str(meta["cwd"])).resolve() != folder:
            continue
        names = (candidate.name, meta.get("name"), meta.get("summary"))
        prefix = re.fullmatch(r"[0-9a-fA-F-]{7,35}", ident) and candidate.name.startswith(ident.lower())
        if prefix or any(isinstance(name, str) and name.casefold() == ident.casefold() for name in names):
            matches.append(candidate / "events.jsonl")
    if len(matches) > 1:
        raise ValueError("Several Copilot sessions match. Link the full session ID from /session info.")
    return next(iter(matches), None)


def claude_log(folder, ident):
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    uid = canonical_id(ident)
    if not uid:
        raise ValueError("Link the Claude session by its full ID to check the recorded status.")
    for candidate in root.glob(f"*/{uid}.jsonl"):
        # The CLI's project-directory encoding can collide for distinct paths.
        with candidate.open("rb") as stream:
            for line in stream.read(2 * 1024 * 1024).splitlines():
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(event, dict) and event.get("sessionId") == uid and event.get("cwd") and not event.get("isSidechain"):
                    if Path(event["cwd"]).resolve() == folder:
                        return candidate
                    break
    return None


COPILOT_EVENTS = {
    "session.start": "Session opened.",
    "session.resume": "Session resumed.",
    "user.message": "Request recorded. Waiting for a finished reply.",
    "assistant.turn_start": "Last recorded activity was a turn starting.",
    "tool.execution_start": "Last recorded activity was a tool starting.",
    "tool.execution_complete": "A tool returned. The task has no recorded completion yet.",
    "permission.requested": "The last recorded request needs permission.",
    "permission.completed": "Permission answered. Waiting for the next result.",
    "user_input.requested": "The last recorded request needs your input.",
    "user_input.completed": "Input received. Waiting for the next result.",
    "assistant.turn_end": "The last assistant turn ended. Task completion is unverified.",
    "session.task_complete": "Copilot marked the task complete.",
    "session.error": "Copilot reported an error.",
    "abort": "The request was interrupted.",
    "session.shutdown": "Session closed. Task completion is unverified.",
}


def claude_activity(event, ident):
    if event.get("sessionId") != ident or event.get("isSidechain"):
        return None
    kind = event.get("type")
    message = event.get("message") or {}
    if kind == "system" and event.get("subtype") == "turn_duration":
        return "Claude finished its last turn. Task completion is unverified."
    if kind == "user":
        return "Input recorded. Waiting for a finished reply."
    if kind != "assistant" or not isinstance(message, dict):
        return None
    if event.get("isApiErrorMessage"):
        return "Claude reported an error."
    reason = message.get("stop_reason")
    if reason == "end_turn":
        return "Claude finished its last reply. Task completion is unverified."
    if reason == "max_tokens":
        return "The last reply hit its output limit."
    if reason == "tool_use":
        blocks = message.get("content")
        if isinstance(blocks, list) and any(isinstance(b, dict) and b.get("name") == "AskUserQuestion" for b in blocks):
            return "Claude requested your input."
        return "Claude requested a tool. Waiting for a finished reply."
    return "Claude recorded a response in progress."


def session_status(provider, folder, ident):
    folder = Path(folder).resolve()
    if provider == "Claude" and not canonical_id(ident):
        from workspace_tools import read_claude_choices
        choices = read_claude_choices(str(folder))
        ids = [uid for label, uid in choices if label.rsplit(" · ", 2)[0].casefold() == ident.casefold()]
        if len(ids) != 1:
            return "Link the full Claude session ID to check this name."
        ident = ids[0]
    path = claude_log(folder, ident) if provider == "Claude" else copilot_log(folder, ident)
    if not path or not path.is_file():
        return "No session record found for this folder and ID or name yet."
    # Transcripts can contain images and years of messages. Only inspect a
    # bounded tail and never return dialogue, prompts or tool arguments.
    with path.open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        start = max(0, size - 2 * 1024 * 1024)
        stream.seek(start)
        tail = stream.read(2 * 1024 * 1024)
    lines = tail.splitlines()
    status, stamp, previous = "", "", ""
    for line in lines[1:] if start else lines:
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            if line.strip():
                status, stamp, previous = "Session log is incomplete. Check again.", "", ""
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if provider == "Claude":
            activity = claude_activity(event, canonical_id(ident))
        else:
            if previous == "session.task_complete" and kind in ("assistant.turn_end", "session.shutdown", "session.idle"):
                continue
            activity = COPILOT_EVENTS.get(kind)
            if kind == "session.shutdown":
                if previous in ("session.error", "abort"):
                    activity = "Session closed after an error or interruption."
                elif previous == "assistant.turn_end":
                    activity = "Session closed after the last assistant turn ended. Task completion is unverified."
            if kind == "session.idle":
                data = event.get("data") or {}
                activity = "The request was interrupted." if data.get("aborted") else "Copilot is ready for input."
        if activity:
            previous, status, stamp = kind, activity, event.get("timestamp")
    if isinstance(stamp, str):
        try:
            when = datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M")
            return f"{status} ({when})"
        except ValueError:
            pass
    return status or "No recognizable turn status in the latest session records."
