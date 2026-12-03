"""Give a disposable ARM GUI job its own input desktop in the active console."""
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pywintypes
import win32api
import win32con
import win32event
import win32gui
import win32process
import win32service
import win32ts


def name(desktop):
    return win32service.GetUserObjectInformation(desktop, 2)  # UOI_NAME


def desktop_state():
    foreground = win32gui.GetForegroundWindow()
    own = win32service.GetThreadDesktop(win32api.GetCurrentThreadId())
    return {"session": win32ts.ProcessIdToSessionId(os.getpid()),
            "active_console_session": win32ts.WTSGetActiveConsoleSessionId(), "desktop": name(own),
            "foreground_class": win32gui.GetClassName(foreground) if foreground else None,
            "foreground_title": win32gui.GetWindowText(foreground) if foreground else None}


def return_to_original(original, private_name):
    try:
        current = win32service.OpenInputDesktop(0, False, 1)
    except pywintypes.error:
        return  # Never switch away from an inaccessible secure desktop.
    try:
        if name(current) == private_name:
            original.SwitchDesktop()
    finally:
        current.CloseDesktop()


def restore_when_parent_exits(parent_pid, private_name):
    # This detached safeguard also runs if the workflow cancels the test host.
    original = win32service.OpenDesktop("Default", 0, False, 0x101)
    parent = win32api.OpenProcess(win32con.SYNCHRONIZE, False, int(parent_pid))
    try:
        win32event.WaitForSingleObject(parent, 17 * 60 * 1000)
        return_to_original(original, private_name)
    finally:
        parent.Close()
        original.CloseDesktop()


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.environ.get("PIP_DESK_EXPECTED_ARCH") != "arm64"):
        raise SystemExit("Desktop switching is limited to the disposable hosted Windows ARM64 acceptance job.")
    if sys.argv[1] == "--restore":
        restore_when_parent_exits(*sys.argv[2:])
        return 0

    state = desktop_state()
    print("Initial hosted desktop:", state, flush=True)
    original = win32service.OpenInputDesktop(0, False, 0x101)  # READOBJECTS and SWITCHDESKTOP
    private_name = "PipAcceptance" + uuid.uuid4().hex
    try:
        if (name(original) != "Default" or state["desktop"] != "Default" or
                state["session"] != state["active_console_session"]):
            raise RuntimeError("An unlocked, interactive hosted console is required for foreground measurements.")
        qa_desktop = win32service.CreateDesktop(private_name, 0, win32con.GENERIC_ALL, None)
        try:
            watcher = subprocess.Popen([sys.executable, __file__, "--restore", str(os.getpid()), private_name],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                qa_desktop.SwitchDesktop()
                info = win32process.STARTUPINFO()
                info.lpDesktop = "winsta0\\" + private_name
                args = [sys.executable, "-u", *sys.argv[1:], "--log-to-evidence"]
                process, thread, _, _ = win32process.CreateProcess(None, subprocess.list2cmdline(args), None, None,
                    False, win32con.CREATE_NO_WINDOW, None, str(Path.cwd()), info)
                try:
                    if win32event.WaitForSingleObject(process, 16 * 60 * 1000) != win32event.WAIT_OBJECT_0:
                        win32process.TerminateProcess(process, 1)
                        raise RuntimeError("The isolated installed acceptance exceeded its deadline")
                    return win32process.GetExitCodeProcess(process)
                finally:
                    log = Path(sys.argv[-1]) / "native-console.log"
                    if log.is_file():
                        print(log.read_text(encoding="utf-8"), flush=True)
                    thread.Close()
                    process.Close()
            finally:
                return_to_original(original, private_name)
                watcher.terminate()
                watcher.wait()
        finally:
            qa_desktop.CloseDesktop()
    finally:
        original.CloseDesktop()


if __name__ == "__main__":
    sys.exit(main())
