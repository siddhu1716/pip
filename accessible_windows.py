"""Give Tk child windows the control names read by Windows UI Automation."""
import ctypes
from ctypes import wintypes
from importlib.util import find_spec
from queue import Empty, SimpleQueue
import tkinter as tk
from logging import getLogger

from desktop_pet import SubclassProc, default_proc, install_subclass, remove_subclass


WM_GETOBJECT = 0x003D
WM_NCDESTROY = 0x0082
UIA_ROOT_OBJECT_ID = -25
OBJID_CLIENT = -4
SUBCLASS_ID = 0x5049
_widgets = {}
_providers = {}
_listening = ctypes.WinDLL("UIAutomationCore").UiaClientsAreListening
_listening.restype = wintypes.BOOL
_notify = ctypes.WinDLL("user32").NotifyWinEvent
_notify.argtypes = (wintypes.DWORD, wintypes.HWND, wintypes.LONG, wintypes.LONG)
_notify.restype = None


class WidgetState:
    """Snapshot for native callbacks. Only the regular Tk event loop touches widgets."""
    def __init__(self, widget, hwnd, actions):
        self.widget = widget
        self.hwnd = hwnd
        self.actions = actions
        self.button = widget.winfo_class() in ("Button", "TButton")
        self.multiline = isinstance(widget, tk.Text)
        self.closed = False
        self.value = ""
        self.focused = False
        self.refresh()

    def refresh(self):
        widget = self.widget
        self.name = getattr(widget, "accessibility_label", None) or str(widget.cget("text"))
        mode = str(widget.cget("state"))
        self.enabled = mode != "disabled"
        self.read_only = mode in ("disabled", "readonly")
        self.focusable = self.enabled and str(widget.cget("takefocus")) != "0"
        if not self.button:
            self.value = widget.get("1.0", "end-1c") if self.multiline else widget.get()


def provider_for(hwnd):
    if hwnd not in _providers:
        try:
            from uia_controls import Button, Field
            state = _widgets[hwnd]
            kind = Button if state.button else Field
            _providers[hwnd] = kind(state)
        except (ImportError, OSError, AttributeError) as error:
            # Keep the standard HWND provider available if Windows COM setup failed.
            getLogger(__name__).warning("Cannot initialize UI Automation (%s)", type(error).__name__)
            _providers[hwnd] = None
    return _providers[hwnd]


def detach(hwnd):
    state = _widgets.pop(hwnd, None)
    if state is None:
        return
    state.closed = True
    state.widget = state.actions = None
    state.value = ""
    provider = _providers.pop(hwnd, None)
    remove_subclass(hwnd, accessible_message, SUBCLASS_ID)
    if provider is not None:
        provider.disconnect()


@SubclassProc
def accessible_message(hwnd, msg, wparam, lparam, subclass_id, data):
    if msg == WM_NCDESTROY:
        detach(hwnd)
    elif msg == WM_GETOBJECT and ctypes.c_int32(lparam).value == UIA_ROOT_OBJECT_ID and hwnd in _widgets:
        provider = provider_for(hwnd)
        if provider is not None:
            return provider.expose(wparam, lparam)
    return default_proc(hwnd, msg, wparam, lparam)


def tab_moves_focus(widget):
    def move(event):
        target = widget.tk_focusPrev() if event.state & 1 else widget.tk_focusNext()
        if target:
            target.focus_set()
        return "break"

    widget.bind("<Tab>", move)
    widget.bind("<Shift-Tab>", move)


def install(root):
    actions = SimpleQueue()
    closed = False
    native_providers = find_spec("comtypes") is not None
    caption = ctypes.windll.user32.SetWindowTextW
    caption.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    caption.restype = wintypes.BOOL

    def name_control(event):
        widget = event.widget
        if closed or not isinstance(widget, tk.Widget):
            return
        name = getattr(widget, "accessibility_label", None)
        if not name and widget.winfo_class() in (
            "Button", "TButton", "Checkbutton", "TCheckbutton", "Radiobutton",
            "TRadiobutton", "Menubutton", "TMenubutton",
        ):
            name = widget.cget("text")
        if name:
            hwnd = widget.winfo_id()
            caption(hwnd, str(name))
            if not native_providers or widget.winfo_class() not in ("Button", "TButton", "Entry", "TEntry", "Text"):
                return
            if widget.winfo_class() in ("Entry", "TEntry") and widget.cget("show"):
                return
            if hwnd not in _widgets and install_subclass(hwnd, accessible_message, SUBCLASS_ID, 0):
                _widgets[hwnd] = WidgetState(widget, hwnd, actions)
                widget._pip_accessible_hwnd = hwnd
            if hwnd in _widgets and event.type in (tk.EventType.FocusIn, tk.EventType.FocusOut):
                state = _widgets[hwnd]
                state.focused = event.type == tk.EventType.FocusIn
                state.refresh()
                if state.focused and state.button:
                    _notify(0x8005, hwnd, OBJID_CLIENT, 0)  # EVENT_OBJECT_FOCUS
                if state.focused and _listening():
                    provider = provider_for(hwnd)
                    if provider is not None:
                        provider.focus_changed()

    for event in ("<Map>", "<FocusIn>", "<FocusOut>"):
        root.bind_all(event, name_control, add="+")

    def destroyed(event):
        hwnd = getattr(event.widget, "_pip_accessible_hwnd", None)
        state = _widgets.get(hwnd)
        if state is not None and state.widget is event.widget:
            detach(hwnd)

    root.bind_all("<Destroy>", destroyed, add="+")

    def poll():
        while True:
            try:
                state, value = actions.get_nowait()
            except Empty:
                break
            if state.closed:
                continue
            widget = state.widget
            if state.button:
                widget.after_idle(widget.invoke)
            elif str(widget.cget("state")) not in ("readonly", "disabled"):
                start = "1.0" if state.multiline else 0
                widget.delete(start, "end")
                widget.insert(start, value)
                widget.event_generate("<<PipValueChanged>>")
        for provider in tuple(_providers.values()):
            if provider is not None and provider.state.actions is actions and not provider.state.closed:
                provider.state.refresh()

    def close():
        nonlocal closed
        closed = True
        for hwnd, state in tuple(_widgets.items()):
            if state.actions is actions:
                detach(hwnd)
        while not actions.empty():
            actions.get_nowait()

    return poll, close
