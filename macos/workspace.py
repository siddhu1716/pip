"""Finder, Terminal and accessibility actions requested explicitly by the user."""
from pathlib import Path
import shlex
import subprocess


_zoomed = set()


def terminal(executable, folder, args):
    # Terminal accepts a shell command. Quote each filesystem path and argument.
    command = "cd -- " + shlex.quote(str(folder)) + " && exec " + shlex.join([str(executable), *args])
    script = """on run argv
tell application "Terminal"
    do script (item 1 of argv)
    activate
end tell
end run"""
    run = subprocess.run(["/usr/bin/osascript", "-e", script, command], capture_output=True)
    if run.returncode:
        raise ValueError("Terminal could not open the session. Check Automation access in System Settings.")


def change_window(action, target, exclusions, cancelled):
    import ApplicationServices as ax
    from AppKit import NSWorkspace, NSApplicationActivationPolicyRegular, NSApplicationActivateIgnoringOtherApps
    from devices import excluded_window
    if not ax.AXIsProcessTrustedWithOptions({ax.kAXTrustedCheckOptionPrompt: True}):
        return "Allow Accessibility access for Pip in System Settings to control windows."
    def attr(element, name):
        error, value = ax.AXUIElementCopyAttributeValue(element, name, None)
        return value if error == 0 else None
    key = {"vs code": "code", "vscode": "code", "visual studio code": "code", "file explorer": "finder"}.get(target.casefold(), target.casefold())
    exact, partial = [], []
    for app in NSWorkspace.sharedWorkspace().runningApplications():
        if app.activationPolicy() != NSApplicationActivationPolicyRegular:
            continue
        name = str(app.localizedName() or "")
        element = ax.AXUIElementCreateApplication(app.processIdentifier())
        for window in attr(element, "AXWindows") or []:
            title = str(attr(window, "AXTitle") or "")
            if not title or excluded_window(name + " · " + title, exclusions):
                continue
            row = (app, window, title)
            if key in (name.casefold(), title.casefold()):
                exact.append(row)
            elif key in title.casefold():
                partial.append(row)
    matches = exact or partial
    if not matches:
        return "No matching window. Use an app name or part of the window title."
    if len(matches) > 1:
        return "Several windows match. Choose a title:\n" + "\n".join(row[2] for row in matches[:5])
    app, window, title = matches[0]
    if cancelled() or title != attr(window, "AXTitle"):
        return "Window selection changed. Try again."
    if action in ("maximize", "restore"):
        error = ax.AXUIElementSetAttributeValue(window, "AXMinimized", False)
        if error:
            return "The app could not restore this window."
        button = attr(window, "AXZoomButton")
        if not button:
            return "This window has no zoom control."
        # Prefer the window's zoomed state when the owning app exposes it.
        zoomed = attr(window, "AXZoomed")
        key = (app.processIdentifier(), title)
        if zoomed is None:
            zoomed = key in _zoomed
        desired = action == "maximize"
        error = ax.AXUIElementPerformAction(button, "AXPress") if bool(zoomed) != desired else 0
        if not error:
            if desired:
                _zoomed.add(key)
            else:
                _zoomed.discard(key)
    else:
        error = ax.AXUIElementSetAttributeValue(window, "AXMinimized", action == "minimize")
        if not error and action != "minimize":
            app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
            error = ax.AXUIElementPerformAction(window, "AXRaise")
    return ("Updated " + title) if not error else "The app could not apply that window action."
