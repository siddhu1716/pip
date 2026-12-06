"""Read native image-viewer receipts, including a shell broker on the original hosted desktop."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from pywinauto import Desktop
import win32api
import win32con
import win32gui
import win32process
import win32service
from win32com.client import GetObject


VIEWERS = {"photos.exe", "microsoft.photos.exe", "mspaint.exe", "photoviewer.exe",
           "msedge.exe", "firefox.exe", "chrome.exe", "dllhost.exe", "rundll32.exe"}


def viewer_command(name, command, path):
    if name.lower() not in VIEWERS or not command:
        return False
    if name.lower() in {"dllhost.exe", "rundll32.exe"} and "photoviewer.dll" not in command.lower():
        return False
    return str(path).casefold() in [a.casefold() for a in win32api.CommandLineToArgv(command)]


def png_association():
    fields = {}
    for key, value in (("executable", 2), ("app", 4), ("prog_id", 20)):
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        status = ctypes.windll.shlwapi.AssocQueryStringW(0, value, ".png", None, buffer, ctypes.byref(size))
        fields[key] = buffer.value if status == 0 else hex(status & 0xffffffff)
    return fields


def window_receipt(path, pip_pid, observations):
    for window in Desktop(backend="win32").windows(visible_only=True):
        title = window.window_text()
        if window.process_id() == pip_pid or not title:
            continue
        observations.add(title)
        if path.stem.casefold() in title.casefold():
            return title
        if title in {"Photos", "Microsoft Photos", "Paint", "Windows Photo Viewer"}:
            accessible = Desktop(backend="uia").window(handle=window.handle)
            if any(path.stem.casefold() in (child.element_info.name or "").casefold()
                   for child in accessible.descendants()):
                return title
    return None


def observe_shell_desktop():
    path = Path(os.environ["PIP_QA_MANAGED_ORIGINAL"])
    output = Path(os.environ["PIP_QA_VIEWER_RESULT"])
    titles = set()
    end = time.monotonic() + 26
    while time.monotonic() < end:
        receipt = window_receipt(path, int(os.environ["PIP_QA_DESK_PID"]), titles)
        if receipt:
            break
        time.sleep(.25)
    else:
        receipt = None
    pending = output.with_suffix(".partial")
    pending.write_text(json.dumps({"receipt": receipt, "desktop": "Default", "observed_windows": sorted(titles)}))
    pending.replace(output)


@contextmanager
def original_desktop_observer(path, pip_pid, output):
    current = win32service.GetThreadDesktop(win32api.GetCurrentThreadId())
    desktop_name = win32service.GetUserObjectInformation(current, 2)
    process = None
    if (desktop_name.startswith("PipAcceptance") and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"):
        info = win32process.STARTUPINFO()
        info.lpDesktop = r"winsta0\Default"
        env = dict(os.environ, PIP_QA_MANAGED_ORIGINAL=str(path), PIP_QA_DESK_PID=str(pip_pid),
                   PIP_QA_VIEWER_RESULT=str(output))
        process, thread, _, _ = win32process.CreateProcess(None, subprocess.list2cmdline([sys.executable, __file__]),
            None, None, False, win32con.CREATE_NO_WINDOW, env, None, info)
        thread.Close()
    try:
        yield
    finally:
        if process is not None:
            if win32process.GetExitCodeProcess(process) == 259:
                win32process.TerminateProcess(process, 0)
            process.Close()


def assert_viewer_received(path, pip_pid):
    titles = set()
    print("Registered PNG viewer:", png_association(), flush=True)
    wmi = GetObject("winmgmts:")
    with tempfile.TemporaryDirectory(prefix="pip-viewer-receipt-") as temp:
        output = Path(temp) / "receipt.json"
        with original_desktop_observer(path, pip_pid, output):
            end = time.monotonic() + 33
            while time.monotonic() < end:
                match = window_receipt(path, pip_pid, titles)
                if not match and output.is_file():
                    match = json.loads(output.read_text())["receipt"]
                if not match:
                    for proc in wmi.ExecQuery("SELECT Name,CommandLine FROM Win32_Process"):
                        if viewer_command(proc.Name, proc.CommandLine, path):
                            match = proc.Name
                            break
                if match:
                    print(f"Observed the managed original in the viewer: {match}", flush=True)
                    return
                time.sleep(.3)
            details = output.read_text() if output.is_file() else "unavailable"
            raise AssertionError(f"No viewer received {path.name}. Pip desktop {sorted(titles)}; shell desktop {details}")


if __name__ == "__main__":
    observe_shell_desktop()
