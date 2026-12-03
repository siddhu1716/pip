"""Registered Windows shortcuts for the desk and explicit foreground capture."""

import ctypes as ct
from collections import deque
from ctypes import wintypes as wt
import os
import time

from windows_pet_api import (
    SubclassProc,
    create_window,
    install_subclass,
    remove_subclass,
    default_proc,
    destroy_window,
    user,
    winfun,
)

QUICK_CHAT_ID = 9
EXPLAIN_ID = 10
VK_F8, VK_F9 = 0x77, 0x78
CTRL_SHIFT_NOREPEAT = 0x4006
HOLD_SECONDS = 0.35

class DesktopInstance:
    """Keep one pet per sign-in and let subsequent launches bring it back."""
    def __init__(self, name="Local\\DeskBuddy-Pip-Personal"):
        self.kernel = ct.WinDLL("kernel32", use_last_error=True)
        for function, args, result in (
            ("CreateEventW", (ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR), wt.HANDLE),
            ("CreateMutexW", (ct.c_void_p, wt.BOOL, wt.LPCWSTR), wt.HANDLE),
            ("SetEvent", (wt.HANDLE,), wt.BOOL),
            ("CloseHandle", (wt.HANDLE,), wt.BOOL),
            ("WaitForSingleObject", (wt.HANDLE, wt.DWORD), wt.DWORD),
        ):
            api = getattr(self.kernel, function)
            api.argtypes, api.restype = args, result
        self.event = self.kernel.CreateEventW(None, False, False, name + "-Reveal")
        if not self.event:
            raise ct.WinError(ct.get_last_error())
        self.existing_event = ct.get_last_error() == 183
        self.mutex = self.kernel.CreateMutexW(None, False, name)
        if not self.mutex:
            error = ct.WinError(ct.get_last_error())
            self.kernel.CloseHandle(self.event)
            raise error
        self.already_open = ct.get_last_error() == 183

    def requested(self):
        return self.kernel.WaitForSingleObject(self.event, 0) == 0

    def reveal_existing(self):
        if self.existing_event:
            return bool(self.kernel.SetEvent(self.event))
        return False

    def close(self):
        self.kernel.CloseHandle(self.mutex)
        self.kernel.CloseHandle(self.event)

class WindowShortcut:
    def __init__(self, root, capture, open_desk=None, quick_chat=None, explain=None):
        self.hwnd = create_window(
            0, "STATIC", None, 0, 0, 0, 0, 0, -3, None, None, None
        )
        self.enabled = False
        self.capture = capture
        self.open_desk = open_desk
        self.desk_enabled = False
        self.quick_chat = quick_chat
        self.explain = explain
        self.quick_enabled = self.explain_enabled = False
        self.pressed_at = None
        self.holding = False
        self.pending = deque(maxlen=8)
        self.callback = SubclassProc(self.message)
        if self.hwnd and install_subclass(self.hwnd, self.callback, 7, 0):
            self.enabled = bool(
                user.RegisterHotKey(wt.HWND(self.hwnd), 7, 0x4003, 0x20)
            )
            if open_desk:
                self.desk_enabled = bool(user.RegisterHotKey(wt.HWND(self.hwnd),8,0x4003,ord("P")))
            if quick_chat:
                self.quick_enabled = bool(user.RegisterHotKey(wt.HWND(self.hwnd), QUICK_CHAT_ID, CTRL_SHIFT_NOREPEAT, VK_F8))
            if explain:
                self.explain_enabled = bool(user.RegisterHotKey(wt.HWND(self.hwnd), EXPLAIN_ID, CTRL_SHIFT_NOREPEAT, VK_F9))

    def message(self, hwnd, msg, wp, lp, subclass_id, ref):
        if msg == 0x0312 and wp == QUICK_CHAT_ID and self.quick_enabled:
            if self.pressed_at is None:
                self.pressed_at = time.monotonic()
            return 0
        if msg == 0x0312 and wp == EXPLAIN_ID and self.explain_enabled:
            self.pending.append((self.explain, ()))
            return 0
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
        if self.pressed_at is not None:
            # Only sample F8, and only during an explicitly registered shortcut.
            if not (user.GetAsyncKeyState(VK_F8) & 0x8000):
                phase = "release" if self.holding else "tap"
                self.pressed_at, self.holding = None, False
                self.quick_chat(phase)
            elif not self.holding and time.monotonic() - self.pressed_at >= HOLD_SECONDS:
                self.holding = True
                self.quick_chat("hold")

    def close(self):
        if self.hwnd:
            if self.quick_enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd), QUICK_CHAT_ID)
            if self.explain_enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd), EXPLAIN_ID)
            if self.desk_enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd),8)
            if self.enabled:
                user.UnregisterHotKey(wt.HWND(self.hwnd), 7)
            remove_subclass(self.hwnd, self.callback, 7)
            destroy_window(self.hwnd)
            self.hwnd = None
