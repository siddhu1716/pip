"""Registered Windows shortcuts for the desk and explicit foreground capture."""

import ctypes as ct
from collections import deque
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
    def __init__(self, root, capture, open_desk=None):
        self.hwnd = create_window(
            0, "STATIC", None, 0, 0, 0, 0, 0, -3, None, None, None
        )
        self.enabled = False
        self.capture = capture
        self.open_desk = open_desk
        self.desk_enabled = False
        self.pending = deque(maxlen=8)
        self.callback = SubclassProc(self.message)
        if self.hwnd and install_subclass(self.hwnd, self.callback, 7, 0):
            self.enabled = bool(
                user.RegisterHotKey(wt.HWND(self.hwnd), 7, 0x4003, 0x20)
            )
            if open_desk:
                self.desk_enabled = bool(user.RegisterHotKey(wt.HWND(self.hwnd),8,0x4003,ord("P")))

    def message(self, hwnd, msg, wp, lp, subclass_id, ref):
        if msg == 0x0312 and wp == 8 and self.desk_enabled:
            self.pending.append((self.open_desk,()))
            return 0
        if msg == 0x0312 and wp == 7:
            foreground = winfun(user, "GetForegroundWindow", wt.HWND)()
            pid = wt.DWORD()
            if foreground:
                user.GetWindowThreadProcessId(wt.HWND(foreground), ct.byref(pid))
            if foreground and pid.value != os.getpid():
                self.pending.append((self.capture,(foreground,)))
            return 0
        return default_proc(hwnd, msg, wp, lp)

    def dispatch(self):
        # A Win32 window procedure can run while Tcl has released the GIL.
        # Only call Tk from the normal event loop.
        while self.pending:
            callback,args=self.pending.popleft()
            callback(*args)

    def close(self):
        if self.hwnd:
            if self.desk_enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd),8)
            if self.enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd), 7)
            remove_subclass(self.hwnd, self.callback, 7)
            destroy_window(self.hwnd)
            self.hwnd = None
