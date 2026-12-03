"""User-requested Windows workspace actions shared by the text and voice UI."""

import sys
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from tkinter import filedialog, simpledialog
from uuid import UUID

from workspace_tools import check_sessions, linked_sessions, new_session, start_terminal


EDITOR = r"(?:v[.\s]*s\.?\s*code|visual studio code)"
PROVIDER = r"(?:claude(?: code)?|(?:github )?copilot)"
FOLDERS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
}
EXAMPLES = (
    "Open VS Code\nOpen my project folder\nOpen Claude Code\nOpen Downloads\n"
    "Resume Copilot session Workshop\nIs my Copilot session Workshop done?\n"
    "Check my sessions\nSwitch to VS Code\nSave a note: measure the hinge\nStart focus for 25 minutes"
)


def known_folder(name):
    if sys.platform == "darwin":
        return Path.home() / name.capitalize()
    guid = ctypes.create_string_buffer(UUID(FOLDERS[name]).bytes_le)
    pointer = ctypes.c_void_p()
    result = ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(pointer))
    if result:
        raise OSError(f"Windows could not locate your {name} folder.")
    try:
        return Path(ctypes.wstring_at(pointer))
    finally:
        ctypes.windll.ole32.CoTaskMemFree(pointer)


def dialog_parent(app):
    panel = app.mini.panel if app.mini else None
    return panel if panel and panel.visible else app.root


def matching_folders(app, value):
    text = (value or "").strip().strip('"')
    name = re.sub(r"^(?:my|the) ", "", text.casefold()).removesuffix(" folder")
    if name in ("project", "current project") and app.j.get("project"):
        name = app.j.get("project").casefold()
    if name in FOLDERS:
        folder = known_folder(name)
    elif Path(text).expanduser().is_absolute():
        folder = Path(text).expanduser()
    else:
        paths = {Path(folder) for label, (_, folder, _) in linked_sessions(app).items()
                 if name in (label.casefold(), Path(folder).name.casefold())}
        if not paths and name and Path(name).name == name and name not in (".", ".."):
            for location in ("desktop", "documents", "downloads"):
                try:
                    candidate = known_folder(location) / name
                    if candidate.is_dir():
                        paths.add(candidate.resolve())
                except OSError:
                    continue
        return sorted(paths)
    return [folder]


def choose_folder(app, value):
    paths = matching_folders(app, value)
    if len(paths) == 1:
        folder = paths[0]
    else:
        chosen = filedialog.askdirectory(parent=dialog_parent(app), mustexist=True, title="Which folder?")
        if not chosen:
            return None
        folder = Path(chosen)
    if not folder.is_dir():
        raise ValueError(f"Folder could not be opened: {folder}")
    return folder.resolve()


def vscode_executable():
    launcher = shutil.which("code.cmd")
    candidates = [Path(launcher).resolve().parents[1] / "Code.exe"] if launcher else []
    candidates.extend(Path(base) / suffix for key, suffix in (
        ("LOCALAPPDATA", "Programs/Microsoft VS Code/Code.exe"),
        ("ProgramFiles", "Microsoft VS Code/Code.exe"),
        ("ProgramFiles(x86)", "Microsoft VS Code/Code.exe"),
    ) if (base := os.environ.get(key)))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ValueError("I couldn't find Visual Studio Code on this PC.")


def open_editor(folder):
    if sys.platform == "darwin":
        if subprocess.run(["/usr/bin/open", "-a", "Visual Studio Code"] + ([str(folder)] if folder else [])).returncode:
            raise ValueError("I couldn’t open VS Code on this Mac. Check that it’s installed.")
        return
    # Launch the executable directly. Paths are arguments even when they contain
    # spaces or command-shell metacharacters.
    os.startfile(str(vscode_executable()), arguments=subprocess.list2cmdline(
        ["--new-window"] + ([str(folder)] if folder else [])))


def _native_windows_apps():
    try:
        import pythoncom
        import winerror
        from win32com.client.dynamic import Dispatch
    except ImportError:
        return None

    # Get-StartApps reads this same virtual folder. Initialize COM on the
    # calling thread because voice requests can run on a worker.
    owns_initialization = False
    try:
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
            owns_initialization = True
        except pythoncom.com_error as error:
            if error.hresult != winerror.RPC_E_CHANGED_MODE:
                raise
        rows = [(item.Name, item.Path) for item in
                Dispatch("Shell.Application").NameSpace("shell:AppsFolder").Items()]
    except (pythoncom.com_error, AttributeError, OSError):
        return None
    finally:
        if owns_initialization:
            pythoncom.CoUninitialize()
    apps = [{"Name": name, "AppID": app_id} for name, app_id in rows
            if isinstance(name, str) and isinstance(app_id, str) and app_id]
    return sorted(apps, key=lambda app: app["Name"].casefold())


def _read_windows_apps():
    # Only Windows supplies launch identifiers. The person's words are used for matching.
    apps = _native_windows_apps()
    if apps is not None:
        return apps
    command = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
               "ConvertTo-Json -Compress -InputObject @(Get-StartApps | Select-Object Name,AppID)")
    try:
        result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",command],
                                capture_output=True, encoding="utf-8", errors="replace", timeout=40,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Windows couldn’t load the list of apps. Try asking again in a moment.") from exc
    apps = json.loads(result.stdout)
    return [row for row in apps if isinstance(row.get("Name"), str) and row.get("AppID")]


class WindowsAppCatalog:
    """Keep the Start menu snapshot in memory between explicit launch requests."""

    def __init__(self):
        self._apps = None
        self._expires = 0
        self._lock = threading.Lock()

    def snapshot(self, stale=None):
        with self._lock:
            if self._apps is stale or time.monotonic() >= self._expires:
                self._apps = _read_windows_apps()
                self._expires = time.monotonic() + 300
                return self._apps, True
            return self._apps, False


_app_catalog = WindowsAppCatalog()


def _matching_apps(name, apps):
    query = name.casefold()
    matches = [row for row in apps if row["Name"].casefold() == query]
    if not matches and len(query) >= 3:
        matches = [row for row in apps if re.search(r"\b" + re.escape(query) + r"\b",row["Name"].casefold())]
    return matches


def open_named_app(name):
    if sys.platform == "darwin":
        from macos.open_targets import open_named_application
        return open_named_application(name)
    apps, refreshed = _app_catalog.snapshot()
    matches = _matching_apps(name, apps)
    if not matches and not refreshed:
        apps, _ = _app_catalog.snapshot(stale=apps)
        matches = _matching_apps(name, apps)
    if len(matches) == 1:
        app = matches[0]
        try:
            os.startfile("shell:AppsFolder\\" + app["AppID"])
            return f"Opened {app['Name']}.", False
        except OSError:
            fresh, _ = _app_catalog.snapshot(stale=apps)
            matches = _matching_apps(name, fresh)
            if len(matches) == 1:
                replacement = matches[0]
                if replacement["AppID"] == app["AppID"]:
                    raise
                os.startfile("shell:AppsFolder\\" + replacement["AppID"])
                return f"Opened {replacement['Name']}.", False
    if matches:
        return "Which app did you mean? " + ", ".join(row["Name"] for row in matches[:5]) + ".", True
    return f"I couldn’t find {name} on this PC. Is it listed under another name?", True


def change_window(action, target, exclusions, cancelled=lambda: False):
    if sys.platform == "darwin":
        from macos.workspace import change_window as mac_change
        return mac_change(action, target, exclusions, cancelled)
    from devices import excluded_window, window_context
    user = ctypes.windll.user32
    target = target.casefold()
    aliases = {"vs code": "code", "vscode": "code", "visual studio code": "code", "file explorer": "explorer"}
    key = aliases.get(target, target)
    exact, partial = [], []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        hwnd = wintypes.HWND(handle)
        if user.IsWindowVisible(hwnd):
            context = window_context(handle)
            app, _, title = context.partition(" · ")
            if title and not excluded_window(context, exclusions):
                if key in (app.casefold(), title.casefold()):
                    exact.append((hwnd, title))
                elif key in title.casefold():
                    partial.append((hwnd, title))
        return True
    user.EnumWindows(visit, 0)
    if cancelled():
        return "Window selection cancelled by capture settings."
    matches = exact or partial
    if not matches:
        return "No matching visible window. Use the app name or part of its window title."
    if len(matches) > 1:
        return "Several windows match. Use a more specific window title:\n" + "\n".join(title for _, title in matches[:5])
    hwnd, title = matches[0]
    context = window_context(hwnd.value)
    if cancelled() or context.partition(" · ")[2] != title or excluded_window(context, exclusions):
        return "The window changed. Try again."
    user.GetForegroundWindow.restype = wintypes.HWND
    if action == "switch to":
        if user.IsIconic(hwnd):
            user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        user.SetForegroundWindow(hwnd)
        def done():
            return user.GetForegroundWindow() == hwnd.value and not user.IsIconic(hwnd)
    else:
        was_minimized = user.IsIconic(hwnd)
        user.ShowWindowAsync(hwnd, {"minimize": 6, "maximize": 3, "restore": 9}[action])
        def done():
            if action == "minimize":
                return user.IsIconic(hwnd)
            if action == "maximize":
                return user.IsZoomed(hwnd)
            return not user.IsIconic(hwnd) and (was_minimized or not user.IsZoomed(hwnd))
    deadline = time.monotonic() + .6
    while user.IsWindow(hwnd):
        if done():
            return {"switch to": "Switched to ", "minimize": "Minimized ", "maximize": "Maximized ",
                    "restore": "Restored "}[action] + title + "."
        if time.monotonic() >= deadline:
            break
        time.sleep(.025)
    return "Windows did not apply that window change. Select the window from the taskbar."


def select_sessions(app, provider=None, label=None):
    sessions = linked_sessions(app)
    if provider:
        provider = "Claude" if "claude" in provider.casefold() else "Copilot"
        sessions = {key: item for key, item in sessions.items() if item[0] == provider}
    if label:
        value = label.strip().strip('"').casefold()
        sessions = {key: item for key, item in sessions.items() if key.casefold() == value}
    if not sessions:
        raise ValueError("No matching linked session. Open Tools and sessions to link one.")
    return sessions


def session_request(app, command, notify):
    bare = re.fullmatch(rf"(?:open|launch|start) ({PROVIDER})", command, re.I)
    if bare:
        provider = "Claude" if "claude" in bare[1].lower() else "Copilot"
        project = app.j.get("project")
        candidates = matching_folders(app, project) if project else []
        folder = candidates[0] if len(candidates) == 1 and candidates[0].is_dir() else Path.home()
        start_terminal(provider, str(folder), [])
        notify(f"Opened {provider} in {folder.name}.")
        return True
    check = re.fullmatch(
        rf"(?:check(?: the status of| whether| if)?|status of|what(?:'s| is) the status of|are|is|did|has|have)"
        rf" (?:my |the )?(?:({PROVIDER}|coding) )?sessions?"
        rf"(?: (?:called |named )?(.+?))?(?: (?:is |are |has |have )?(?:done|completed|finished|complete|finish))?",
        command, re.I)
    if check:
        provider, label = check.groups()
        if label and label.casefold() in ("done", "completed", "finished", "complete"):
            label = None
        matches = select_sessions(app, provider if provider and provider.lower() != "coding" else None, label)
        check_sessions(app, matches, notify)
        return True
    named_status = re.fullmatch(r"(?:is|has|did) (?:my |the )?(.+?) (?:session )?(?:done|completed|finished|complete|finish)",
                                command, re.I)
    if named_status:
        matches = {key: item for key, item in linked_sessions(app).items()
                   if key.casefold() == named_status[1].casefold()}
        if matches:
            check_sessions(app, matches, notify)
            return True

    listing = re.fullmatch(rf"(?:list|show|open) (?:my |the )?(?:({PROVIDER}|coding) )?sessions", command, re.I)
    if listing:
        provider = listing[1]
        matches = select_sessions(app, provider if provider and provider.lower() != "coding" else None)
        notify("\n".join(f"{label} · {item[0]}" for label, item in matches.items()))
        return True

    resume = re.fullmatch(rf"(?:resume|open) (?:my |the )?(?:({PROVIDER}) )?session(?: (?:called |named )?(.+))?",
                          command, re.I)
    if resume and not (resume[2] and resume[2].casefold().startswith("in ")):
        matches = select_sessions(app, *resume.groups())
        if len(matches) > 1:
            notify("Which session? Say “resume session” followed by a name: " + ", ".join(matches))
            return True
        label, (provider, folder, ident) = next(iter(matches.items()))
        start_terminal(provider, folder, ["--resume", ident])
        notify(f"Opened {provider} session {label}.")
        return True

    create = re.fullmatch(rf"(?:open|start|launch|create) (?:a |an )?(?:new )?({PROVIDER})(?: session)?"
                          r"(?: (?:named|called) (.+?))?(?: in (.+))?", command, re.I)
    if create:
        provider = "Claude" if "claude" in create[1].casefold() else "Copilot"
        folder = choose_folder(app, create[3])
        if folder is None:
            notify("Folder selection cancelled.")
            return True
        label = create[2] or simpledialog.askstring(provider, "Name this session in Pip", parent=dialog_parent(app),
                                                     initialvalue=f"{folder.name} {provider}")
        if not label:
            notify("Session creation cancelled.")
            return True
        label = new_session(app, provider, folder, label)
        window = getattr(app, "tools_window", None)
        if window and window.winfo_exists():
            window.refresh_sessions(label)
        notify(f"Opened {provider} session {label} in {folder}.")
        return True
    return False


def strip_request_prefix(words):
    return re.sub(r"^(?:(?:hey )?pip[, ]+)?(?:(?:can|could|would) you )?(?:please )?", "", words.strip(), flags=re.I)


def open_command(words):
    return re.sub(r",? please$", "", strip_request_prefix(words).rstrip("?! .").replace("’", "'"), flags=re.I)


def workspace_request(app, words, notify):
    command = open_command(words)
    if command.casefold() in ("/actions", "windows actions", "what can you do on windows", "mac actions", "what can you do on mac"):
        notify(EXAMPLES)
        return True
    if session_request(app, command, notify):
        return True
    window = re.fullmatch(r"(switch to|minimize|maximize|restore) (?:the )?(.+?)(?: window)?", command, re.I)
    if window:
        if app.capture_paused():
            notify("Window selection is paused with screen capture.")
            return True
        excluded = set(app.excluded_apps)
        generation = app.privacy_generation
        def cancelled():
            return app.privacy_generation != generation or app.capture_paused()
        app.task("Changing window", lambda: change_window(window[1].lower(), window[2], excluded, cancelled), notify, notify)
        return True
    if sys.platform == "darwin":
        utility = re.fullmatch(r"(?:open|launch|start) (notepad|textedit|calculator|file explorer|finder)", command, re.I)
        if utility:
            name = {"notepad": "TextEdit", "file explorer": "Finder"}.get(utility[1].lower(), utility[1])
            if subprocess.run(["/usr/bin/open", "-a", name]).returncode:
                raise ValueError("Could not open " + name)
            notify("Opened " + name + ".")
            return True
    utility = re.fullmatch(r"(?:open|launch|start) (notepad|calculator|file explorer)", command, re.I)
    if utility:
        executable = {"notepad": "System32/notepad.exe", "calculator": "System32/calc.exe",
                      "file explorer": "explorer.exe"}[utility[1].lower()]
        os.startfile(str(Path(os.environ["SystemRoot"]) / executable))
        notify(f"Opened {utility[1]}.")
        return True

    editor = re.fullmatch(rf"(?:open|launch|start) {EDITOR}(?: (?:in|for) (.+))?", command, re.I)
    in_editor = re.fullmatch(rf"open (.+) in {EDITOR}", command, re.I)
    if editor or in_editor:
        target = (editor or in_editor)[1]
        folder = None
        if target is not None:
            target = re.sub(r"^(?:the |a )?folder(?:\s+|$)", "", target, flags=re.I)
            if sys.platform == "darwin":
                from macos.open_targets import request_folder
                request_folder(app, target, True, notify)
                return True
            folder = choose_folder(app, target)
            if folder is None:
                notify("Folder selection cancelled.")
                return True
        open_editor(folder)
        notify(f"Opened {folder.name} in VS Code." if folder else "Opened VS Code.")
        return True
    folder_match = re.fullmatch(r"open (?:a |the |my )?folder(?: (.+))?|open (?:my |the )?"
                                r"(desktop|downloads|documents|pictures)(?: folder)?|open (?:the |my )?(.+) folder",
                                command, re.I)
    if folder_match:
        target = next((s for s in folder_match.groups() if s), None)
        if sys.platform == "darwin":
            from macos.open_targets import request_folder
            request_folder(app, target, False, notify)
            return True
        folder = choose_folder(app, target)
        if folder is None:
            notify("Folder selection cancelled.")
        else:
            explorer = Path(os.environ["SystemRoot"]) / "explorer.exe"
            os.startfile(str(explorer), arguments=subprocess.list2cmdline([str(folder)]))
            notify(f"Opened {folder.name} in File Explorer.")
        return True

    focus = re.fullmatch(r"(?:start (?:a )?(?:desk )?focus(?: session)?(?: for)?|focus for)"
                         r"(?: (25|50|twenty[- ]five|fifty)(?: minutes?)?)?", command, re.I)
    if focus:
        if app.active:
            notify("Focus is already running.")
        else:
            minutes = 50 if (focus[1] or "").casefold() in ("50", "fifty") else 25
            app.set_focus(True, "desktop request", minutes)
            notify(f"Started {minutes} minutes of focus.")
        return True
    if command.casefold() in ("finish focus", "stop focus", "end focus", "finish my focus session"):
        if app.active:
            app.set_focus(False, "desktop request")
            notify("Finished your focus session.")
        else:
            notify("There is no active focus session.")
        return True
    note = re.fullmatch(r"(?:save|take|make) (?:a |this )?note(?:\s*:\s*|\s+)(.+)", strip_request_prefix(words), re.S | re.I)
    if note:
        ident = app.library.message(note[1], app.j.get("project"))
        app.saved.captured(ident, "")
        notify("Saved in Pip.")
        return True
    named = re.fullmatch(r"(?:open|launch) (?:the |my )?(.+)", command, re.I)
    if named:
        name = named[1].strip()
        folders = matching_folders(app, name)
        if folders and all(folder.is_dir() for folder in folders):
            if sys.platform == "darwin":
                from macos.open_targets import request_folder
                request_folder(app, name, False, notify)
                return True
            folder = choose_folder(app, name) if len(folders) > 1 else folders[0]
            if folder is None:
                notify("Folder selection cancelled.")
                return True
            explorer = Path(os.environ["SystemRoot"]) / "explorer.exe"
            os.startfile(str(explorer), arguments=subprocess.list2cmdline([str(folder)]))
            notify(f"Opened {folder.name}.")
            return True
        def found(result):
            message, app.actions.awaiting_open_name = result
            notify(message)
        if sys.platform == "darwin":
            found(open_named_app(name))
        else:
            app.task("Finding the app", lambda: open_named_app(name), found, notify)
        return True
    return False
