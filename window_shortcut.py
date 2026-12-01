"""One registered Windows shortcut for one foreground window snapshot."""

import ctypes as ct
from ctypes import wintypes as wt
import os

from desktop_pet import (
    SubclassProc,
    create_window,
    install_subclass,
    remove_subclass,
    default_proc,
    destroy_window,
    user,
    winfun,
)


class WindowShortcut:
    def __init__(self, root, capture):
        self.hwnd = create_window(
            0, "STATIC", None, 0, 0, 0, 0, 0, -3, None, None, None
        )
        self.enabled = False
        self.capture = capture
        self.root = root
        self.callback = SubclassProc(self.message)
        if self.hwnd and install_subclass(self.hwnd, self.callback, 7, 0):
            self.enabled = bool(
                user.RegisterHotKey(wt.HWND(self.hwnd), 7, 0x4003, 0x20)
            )

    def message(self, hwnd, msg, wp, lp, subclass_id, ref):
        if msg == 0x0312 and wp == 7:
            foreground = winfun(user, "GetForegroundWindow", wt.HWND)()
            pid = wt.DWORD()
            if foreground:
                user.GetWindowThreadProcessId(wt.HWND(foreground), ct.byref(pid))
            if foreground and pid.value != os.getpid():
                self.root.after_idle(lambda: self.capture(foreground))
            return 0
        return default_proc(hwnd, msg, wp, lp)

    def close(self):
        if self.hwnd:
            if self.enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd), 7)
            remove_subclass(self.hwnd, self.callback, 7)
            destroy_window(self.hwnd)
            self.hwnd = None
