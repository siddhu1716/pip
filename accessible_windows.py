"""Publish Tk control snapshots to Windows and apply reader actions on the UI thread."""
import ctypes
from ctypes import wintypes
from functools import lru_cache
from itertools import count
from logging import getLogger
from pathlib import Path
import sysconfig
import tkinter as tk

BUTTONS = {"Button", "TButton"}
FIELDS = {"Entry", "TEntry", "Text"}
CAPTION_CONTROLS = BUTTONS | {"Checkbutton", "TCheckbutton", "Radiobutton", "TRadiobutton", "Menubutton", "TMenubutton"}
ENABLED, READ_ONLY, FOCUSABLE, FOCUSED, BUTTON = 1, 2, 4, 8, 16
caption = ctypes.WinDLL("user32").SetWindowTextW
caption.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
caption.restype = wintypes.BOOL
free_string = ctypes.WinDLL("oleaut32").SysFreeString
free_string.argtypes = (ctypes.c_void_p,)
free_string.restype = None


@lru_cache(maxsize=1)
def native_library():
    path = Path(__file__).parent / "native" / sysconfig.get_platform() / "pip_accessibility.dll"
    try:
        dll = ctypes.CDLL(str(path.resolve()))
    except OSError as error:
        getLogger(__name__).warning("Windows accessibility bridge unavailable (%s)", error.winerror)
        return None
    pointer, wide, number = ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_uint
    signatures = (
        ("pip_queue", pointer, ()),
        ("pip_close", None, (pointer,)),
        ("pip_attach", pointer, (pointer, wintypes.HWND, ctypes.c_size_t, wide, wide, number)),
        ("pip_update", wintypes.BOOL, (pointer, wide, wide, number)),
        ("pip_observed", wintypes.BOOL, (pointer,)),
        ("pip_detach", None, (pointer,)),
        ("pip_next", wintypes.BOOL, (pointer, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(pointer))),
    )
    for name, result, args in signatures:
        function = getattr(dll, name)
        function.restype = result
        function.argtypes = args
    return dll


class Control:
    def __init__(self, widget, kind):
        self.widget = widget
        self.button = kind in BUTTONS
        self.multiline = kind == "Text"
        self.focused = False
        self.handle = None
        self.last = None

    def snapshot(self):
        widget = self.widget
        name = getattr(widget, "accessibility_label", None) or str(widget.cget("text"))
        mode = str(widget.cget("state"))
        read_only = getattr(widget, "accessibility_read_only", False)
        flags = ENABLED if read_only or mode != "disabled" else 0
        if read_only or mode in ("disabled", "readonly"):
            flags |= READ_ONLY
        if flags & ENABLED and str(widget.cget("takefocus")) != "0":
            flags |= FOCUSABLE
        if self.focused:
            flags |= FOCUSED
        if self.button:
            return name, None, flags | BUTTON
        value = widget.get("1.0", "end-1c") if self.multiline else widget.get()
        return name, value, flags

    def refresh(self, dll):
        snapshot = self.snapshot()
        if snapshot != self.last and dll.pip_update(self.handle, *snapshot):
            self.last = snapshot

    def apply(self, value):
        widget = self.widget
        if self.button:
            widget.after_idle(widget.invoke)
        elif not getattr(widget, "accessibility_read_only", False) and str(widget.cget("state")) not in ("readonly", "disabled"):
            start = "1.0" if self.multiline else 0
            widget.delete(start, "end")
            widget.insert(start, value)
            widget.event_generate("<<PipValueChanged>>")

    def detach(self, dll):
        handle, self.handle = self.handle, None
        if handle:
            dll.pip_detach(handle)


class WindowsControls:
    def __init__(self, root):
        self.root = root
        self.controls = {}
        self.ids = count(1)
        self.dll = native_library()
        self.queue = self.dll.pip_queue() if self.dll else None
        self.closed = False
        for event in ("<Map>", "<FocusIn>", "<FocusOut>"):
            root.bind_all(event, self.name_control, add="+")
        root.bind_all("<Destroy>", self.destroyed, add="+")

    def name_control(self, event):
        widget = event.widget
        if self.closed or not isinstance(widget, tk.Widget):
            return
        kind = widget.winfo_class()
        name = getattr(widget, "accessibility_label", None)
        if not name and kind in CAPTION_CONTROLS:
            name = widget.cget("text")
        if not name:
            return
        hwnd = widget.winfo_id()
        caption(hwnd, str(name))
        if not self.queue or (kind not in BUTTONS and kind not in FIELDS):
            return
        if kind in ("Entry", "TEntry") and widget.cget("show"):
            return
        token = getattr(widget, "_pip_accessible_token", None)
        control = self.controls.get(token)
        if control is None:
            token = next(self.ids)
            control = Control(widget, kind)
            control.last = control.snapshot()
            control.handle = self.dll.pip_attach(self.queue, hwnd, token, *control.last)
            if not control.handle:
                return
            self.controls[token] = control
            widget._pip_accessible_token = token
        if event.type in (tk.EventType.FocusIn, tk.EventType.FocusOut):
            control.focused = event.type == tk.EventType.FocusIn
            control.refresh(self.dll)

    def destroyed(self, event):
        if event.widget is self.root:
            self.close()
            return
        token = getattr(event.widget, "_pip_accessible_token", None)
        control = self.controls.pop(token, None)
        if control is not None:
            control.detach(self.dll)

    def poll(self):
        if not self.queue:
            return
        token, pointer = ctypes.c_size_t(), ctypes.c_void_p()
        while self.queue and self.dll.pip_next(self.queue, ctypes.byref(token), ctypes.byref(pointer)):
            try:
                value = ctypes.wstring_at(pointer.value) if pointer.value else None
            finally:
                free_string(pointer)
            control = self.controls.get(token.value)
            if control is not None:
                control.apply(value)
        for control in tuple(self.controls.values()):
            if control.handle and self.dll.pip_observed(control.handle):
                control.refresh(self.dll)

    def close(self):
        self.closed = True
        if self.queue:
            queue, self.queue = self.queue, None
            controls, self.controls = self.controls, {}
            for control in controls.values():
                control.detach(self.dll)
            self.dll.pip_close(queue)


def tab_moves_focus(widget):
    def move(event):
        target = widget.tk_focusPrev() if event.state & 1 else widget.tk_focusNext()
        if target:
            target.focus_set()
        return "break"

    widget.bind("<Tab>", move)
    widget.bind("<Shift-Tab>", move)
    # A Tk Text control otherwise consumes Ctrl+Tab before the notebook sees it.
    for sequence in ("<Control-Tab>", "<Control-Shift-Tab>"):
        traversal = widget.winfo_toplevel().bind(sequence)
        if traversal:
            widget.bind(sequence, traversal)
