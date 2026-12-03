"""Resolve a spoken or typed name to a Mac app or project folder."""
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess

from workspace_tools import linked_sessions
from windows_actions import EDITOR, FOLDERS, matching_folders, open_command, open_editor


@dataclass
class FolderQuestion:
    editor: bool
    choices: list[Path]


def open_named_application(name):
    """Pass only an installed application bundle to Launch Services."""
    roots = (Path("/Applications"), Path.home() / "Applications", Path("/System/Applications"))
    bundles = {app for root in roots for parent in (root, root / "Utilities")
               for app in parent.glob("*.app") if app.is_dir()}
    query = name.casefold()
    matches = sorted(app for app in bundles if app.stem.casefold() == query)
    if not matches and len(query) >= 3:
        matches = sorted(app for app in bundles if re.search(r"\b" + re.escape(query) + r"\b", app.stem.casefold()))
    if len(matches) == 1:
        if subprocess.run(["/usr/bin/open", "-a", str(matches[0])]).returncode:
            raise ValueError(f"macOS could not open {matches[0].stem}.")
        return f"Opened {matches[0].stem}.", False
    if matches:
        return "Which app did you mean? " + ", ".join(app.stem for app in matches[:5]) + ".", True
    return f"I couldn’t find {name} on this Mac. Is it listed under another name?", True


def named_save(app, name):
    """A short follow-up can identify an original by its displayed title or filename."""
    value = name.strip().strip('"').casefold()
    if re.fullmatch(EDITOR, value) or value in FOLDERS or value in ("finder", "textedit", "calculator"):
        return None
    items = app.library.search(name)
    matches = [item for item in items if value in (item["title"].casefold(), Path(item["title"]).stem.casefold())]
    return matches[0] if len(matches) == 1 else None


def request_folder(app, value, editor, notify, choices=None):
    if choices is None:
        name = re.sub(r"^(?:the|my) ", "", (value or "").strip().casefold()).removesuffix(" folder")
        project = app.j.get("project")
        if name in ("project", "current project", "project's", "current project's"):
            choices = matching_folders(app, project) if project else []
        else:
            choices = matching_folders(app, value)
            if not choices and name in ("projects", "current projects") and project:
                # Spoken “project's folder” can be transcribed without the apostrophe.
                choices = matching_folders(app, project)
    live = sorted({path.resolve() for path in choices if path.is_dir()})
    if len(live) == 1:
        folder = live[0]
        app.actions.pending_folder = None
        if editor:
            open_editor(folder)
            notify(f"Opened {folder.name} in VS Code.")
        elif subprocess.run(["/usr/bin/open", "-a", "Finder", str(folder)]).returncode:
            raise ValueError(f"Finder could not open {folder.name}.")
        else:
            notify(f"Opened {folder.name} in Finder.")
        return
    app.actions.pending_folder = FolderQuestion(editor, live)
    if not live:
        notify("Which project folder should I open? Say its name.")
        return
    labels = [f"{i}. {path.parent.name}/{path.name}" for i, path in enumerate(live, 1)]
    notify("Which folder? Say the parent folder or its number. " + ", ".join(labels))


def answer_folder(app, words, notify):
    pending = app.actions.pending_folder
    command = open_command(words)
    reply = command.strip('"').casefold()
    app.actions.pending_folder = None
    if reply in ("cancel", "never mind", "nevermind"):
        notify("Cancelled.")
        return True
    if re.match(r"^(open|launch|start|find|show|check|what|why|how|save|stop|finish|resume|switch)\b", reply):
        return False
    options = pending.choices
    if options:
        numbers = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        index = numbers.get(reply)
        if reply.isascii() and reply.isdigit() and len(reply) <= 4:
            index = int(reply)
        if index and 1 <= index <= len(options):
            options = [options[index - 1]]
        else:
            aliases = linked_sessions(app)
            matched = [path for path in options if reply in (str(path).casefold(), path.name.casefold(),
                       path.parent.name.casefold(), f"{path.parent.name}/{path.name}".casefold())
                       or any(label.casefold() == reply and Path(folder).resolve() == path
                              for label, (_, folder, _) in aliases.items())]
            options = matched or options
    try:
        request_folder(app, command, pending.editor, notify, options or None)
    except (OSError, ValueError) as error:
        notify(str(error))
    return True
