"""Register only Pip's four keyboard shortcuts with the macOS event dispatcher."""
import ctypes as c
from collections import deque
import time

from macos.desktop import front_id

UInt32 = c.c_uint32
Ptr = c.c_void_p
carbon = c.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")


def fourcc(text):
    return int.from_bytes(text.encode("ascii"), "big")


class EventType(c.Structure):
    _fields_ = [("eventClass", UInt32), ("eventKind", UInt32)]


class HotKey(c.Structure):
    _fields_ = [("signature", UInt32), ("id", UInt32)]


Handler = c.CFUNCTYPE(c.c_int32, Ptr, Ptr, Ptr)


def api(name, result, *args):
    function = getattr(carbon, name)
    function.restype = result
    function.argtypes = args
    return function


target = api("GetApplicationEventTarget", Ptr)
register = api("RegisterEventHotKey", c.c_int32, UInt32, UInt32, HotKey, Ptr, UInt32, c.POINTER(Ptr))
unregister = api("UnregisterEventHotKey", c.c_int32, Ptr)
install = api("InstallEventHandler", c.c_int32, Ptr, Handler, UInt32, c.POINTER(EventType), Ptr, c.POINTER(Ptr))
remove = api("RemoveEventHandler", c.c_int32, Ptr)
kind = api("GetEventKind", UInt32, Ptr)
parameter = api("GetEventParameter", c.c_int32, Ptr, UInt32, UInt32, Ptr, UInt32, Ptr, Ptr)


class WindowShortcut:
    def __init__(self, root, capture, desk, quick, explain):
        self.capture, self.desk, self.quick, self.explain = capture, desk, quick, explain
        self.pending = deque()
        self.held = False
        self.pressed = None
        self.keys = []
        self.handler = Ptr()
        self.callback = Handler(self.event)
        types = (EventType * 2)(EventType(fourcc("keyb"), 5), EventType(fourcc("keyb"), 6))
        installed = install(target(), self.callback, 2, types, None, c.byref(self.handler)) == 0
        ctrl, option, shift = 4096, 2048, 512
        for ident, (name, code, modifiers) in enumerate((
            ("enabled", 49, ctrl | option), ("desk_enabled", 35, ctrl | option),
            ("quick_enabled", 100, ctrl | shift), ("explain_enabled", 101, ctrl | shift))):
            ref = Ptr()
            ok = installed and register(code, modifiers, HotKey(fourcc("PipK"), ident), target(), 0, c.byref(ref)) == 0
            setattr(self, name, ok)
            if ok:
                self.keys.append(ref)

    def event(self, _, event, unused):
        value = HotKey()
        if parameter(event, fourcc("----"), fourcc("hkid"), None, c.sizeof(value), None, c.byref(value)) or value.signature != fourcc("PipK"):
            return -9874
        self.pending.append((value.id, kind(event) == 5, time.monotonic()))
        return 0

    def dispatch(self):
        while self.pending:
            ident, down, at = self.pending.popleft()
            if ident == 2:
                if down and self.pressed is None:
                    self.pressed = at
                elif not down and self.pressed is not None:
                    self.quick("release" if self.held else "tap")
                    self.pressed, self.held = None, False
            elif down and ident == 0:
                window = front_id()
                if window:
                    self.capture(window)
            elif down:
                (self.desk if ident == 1 else self.explain)()
        if self.pressed is not None and not self.held and time.monotonic() - self.pressed >= 0.35:
            self.held = True
            self.quick("hold")

    def close(self):
        for ref in self.keys:
            unregister(ref)
        if self.handler:
            remove(self.handler)
