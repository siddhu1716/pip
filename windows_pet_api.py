"""Win32 window and input primitives used by the desktop pet."""
import ctypes as ct
from ctypes import wintypes as wt
import math
import time

user = ct.WinDLL("user32", use_last_error=True)
controls = ct.WinDLL("comctl32", use_last_error=True)
PTR = ct.c_ssize_t
UINTPTR = ct.c_size_t
SubclassProc = ct.WINFUNCTYPE(PTR, wt.HWND, wt.UINT, UINTPTR, PTR, UINTPTR, UINTPTR)


def winfun(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes = args
    fn.restype = result
    return fn


class RawDevice(ct.Structure):
    _fields_ = [("page", wt.USHORT), ("usage", wt.USHORT),
                ("flags", wt.DWORD), ("target", wt.HWND)]


register_input = winfun(user, "RegisterRawInputDevices", wt.BOOL, ct.POINTER(RawDevice), wt.UINT, wt.UINT)
create_window = winfun(user, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                       ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, ct.c_void_p)
destroy_window = winfun(user, "DestroyWindow", wt.BOOL, wt.HWND)
install_subclass = winfun(controls, "SetWindowSubclass", wt.BOOL, wt.HWND, SubclassProc, UINTPTR, UINTPTR)
remove_subclass = winfun(controls, "RemoveWindowSubclass", wt.BOOL, wt.HWND, SubclassProc, UINTPTR)
default_proc = winfun(controls, "DefSubclassProc", PTR, wt.HWND, wt.UINT, UINTPTR, PTR)
ancestor = winfun(user, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
get_style = winfun(user, "GetWindowLongW", wt.LONG, wt.HWND, ct.c_int)
set_style = winfun(user, "SetWindowLongW", wt.LONG, wt.HWND, ct.c_int, wt.LONG)
position_window = winfun(user, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND,
                         ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT)
mouse_state = winfun(user, "GetAsyncKeyState", ct.c_short, ct.c_int)


class MonitorInfo(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


near_monitor = winfun(user, "MonitorFromPoint", wt.HMONITOR, wt.POINT, wt.DWORD)
monitor_info = winfun(user, "GetMonitorInfoW", wt.BOOL, wt.HMONITOR, ct.POINTER(MonitorInfo))


def work_area(x, y):
    result = MonitorInfo()
    result.size = ct.sizeof(result)
    if not monitor_info(near_monitor(wt.POINT(x, y), 2), ct.byref(result)):
        raise ct.WinError(ct.get_last_error())
    return result.work


class TypingPulse:
    """A message-only HWND registered for keyboard activity, never key payloads."""
    def __init__(self):
        self.last = self.burst_until = -math.inf
        self.hwnd = create_window(0, "STATIC", None, 0, 0, 0, 0, 0, -3, None, None, None)
        if not self.hwnd:
            raise ct.WinError(ct.get_last_error())
        self.callback = SubclassProc(self.message)
        if not install_subclass(self.hwnd, self.callback, 1, 0):
            destroy_window(self.hwnd)
            raise OSError("Windows could not attach the typing animation.")
        # Only keyboard devices are routed to this private window. WM_INPUT itself
        # is enough to animate. Never request scan codes, key values or typed text.
        dev = RawDevice(1, 6, 0x100, self.hwnd)
        if not register_input(ct.byref(dev), 1, ct.sizeof(dev)):
            error = ct.get_last_error()
            remove_subclass(self.hwnd, self.callback, 1)
            destroy_window(self.hwnd)
            raise ct.WinError(error)

    def message(self, hwnd, msg, wp, lp, subclass_id, ref):
        if msg == 0x00FF:  # WM_INPUT
            now = time.monotonic()
            if 0.055 < now - self.last < 0.30:
                self.burst_until = now + 0.5
            self.last = now
        return default_proc(hwnd, msg, wp, lp)

    def close(self):
        if self.hwnd:
            dev = RawDevice(1, 6, 1, None)  # RIDEV_REMOVE
            register_input(ct.byref(dev), 1, ct.sizeof(dev))
            remove_subclass(self.hwnd, self.callback, 1)
            destroy_window(self.hwnd)
            self.hwnd = None
