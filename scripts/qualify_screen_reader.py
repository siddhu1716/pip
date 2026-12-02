"""Observe NVDA announcements as keyboard input moves through Pip on a hosted Windows runner."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from buddy import App

CONFIG = """[general]
    language = en
    playStartAndExitSounds = false
    showWelcomeDialogAtStartup = false
    askToExit = false
    saveConfigurationOnExit = false
[speech]
    synth = silence
[audio]
    audioDuckingMode = 0
    soundVolume = 0
[update]
    autoCheck = false
    allowUsageStats = false
    askedAllowUsageStats = true
    startupNotification = false
[addonStore]
    automaticUpdates = disabled
[development]
    enableScratchpadDir = true
[debugLog]
    UIA = true
"""


def run(portable, home):
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("This foreground keyboard check requires a disposable GitHub-hosted runner.")
    events = home / "reader-events.jsonl"
    config = home / "reader-profile"
    plugins = config / "scratchpad" / "globalPlugins"
    plugins.mkdir(parents=True)
    shutil.copyfile(ROOT / "tests" / "fixtures" / "nvda_speech_probe.py", plugins / "pipCheck.py")
    (config / "nvda.ini").write_text(CONFIG, encoding="utf-8")
    os.environ["DESKBUDDY_DATA_DIR"] = str(home / "pip-profile")
    app = App(tk.Tk(), home / "pip-profile")
    reader = None
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.keybd_event.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)

    def foreground_pid():
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
        return pid.value

    def pump(seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            app.root.update()
            time.sleep(.012)

    def key(virtual_key, *, control=False, settle=1.1):
        if foreground_pid() != os.getpid():
            raise RuntimeError("Pip lost the foreground before the test key.")
        if control:
            user.keybd_event(0x11, 0, 0, 0)
        user.keybd_event(virtual_key, 0, 0, 0)
        user.keybd_event(virtual_key, 0, 2, 0)
        if control:
            user.keybd_event(0x11, 0, 2, 0)
        pump(settle)

    def tab_to(predicate):
        for _ in range(32):
            if predicate(app.root.focus_get()):
                pump(1.2)
                return
            key(0x09, settle=.25)
        raise RuntimeError("Tab could not reach the requested control.")

    try:
        env = dict(os.environ, PIP_READER_PID=str(os.getpid()), PIP_READER_EVENTS=str(events))
        reader = subprocess.Popen(
            [str(portable / "nvda_noUIAccess.exe"), "--minimal", "--no-sr-flag", "--config-path", str(config),
             "--log-level", "10", "--log-file", str(home / "reader.log")], env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        until = time.monotonic() + 45
        while not events.exists() and time.monotonic() < until and reader.poll() is None:
            pump(.15)
        if not events.exists():
            raise RuntimeError("NVDA did not finish startup.")
        app.library.message("Fit a copper bracket to the hinge.", project="Lamp")
        app.saved.refresh()
        app.keyboard_desk()
        pump(1.2)
        app.quick.focus_force()
        pump(1.2)
        app.project.focus_force()
        pump(1.5)
        app.project.insert(0, "Lamp")
        key(0x09)  # Tab
        if app.root.focus_get() is not app.next_step:
            raise RuntimeError("Tab did not reach Next action.")
        app.next_step.insert("1.0", "Check the hinge.")
        key(0x09)
        key(0x20)  # Space activates the focused save button.
        if app.j.get("next") != "Check the hinge.":
            raise RuntimeError("The keyboard journey did not save the checkpoint.")
        key(0x09, control=True)
        if app.book.select() != str(app.saves):
            raise RuntimeError("Ctrl+Tab did not open Saves.")
        tab_to(lambda widget: widget is app.saved.query)
        for character in "bracket":
            key(ord(character.upper()), settle=.08)
        if app.saved.query.get() != "bracket" or len(app.saved.found) != 1:
            raise RuntimeError("The keyboard search did not find the saved source.")
        tab_to(lambda widget: widget is app.saved.tree)
        key(0x28)  # Down selects the first search result.
        tab_to(lambda widget: widget is app.saved.detail)
        if "copper bracket" not in app.saved.detail.get("1.0", "end"):
            raise RuntimeError("The keyboard did not expose the selected save.")
        for _ in range(len(app.book.tabs())):
            if app.book.select() == str(app.conn):
                break
            key(0x09, control=True, settle=.3)
        tab_to(lambda w: isinstance(w, tk.Button) and w.cget("text") == "Pause / resume capture")
        key(0x20)
        if not app.capture_paused():
            raise RuntimeError("Space did not pause capture.")
        key(0x20)
        if app.capture_paused():
            raise RuntimeError("Space did not resume capture.")
    finally:
        if reader and reader.poll() is None:
            reader.terminate()
            reader.wait(timeout=15)
        app.close()
        if events.exists():
            print(events.read_text(encoding="utf-8"), flush=True)
    observed = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    spoken = {value for event, value in observed if event == "spoken"}
    missing = {"Project name", "Next action", "Save checkpoint", "Search saved items",
               "Selected save details", "copper bracket", "Pause / resume capture"} - spoken
    if missing:
        for line in (home / "reader.log").read_text(encoding="utf-8", errors="replace").splitlines():
            if any(word in line.lower() for word in ("handlefocuschanged", "ignoring for non native", "ignoring duplicate")):
                print(line)
        raise RuntimeError("Missing focus announcements: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portable", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        run(args.portable.resolve(), Path(temp))
