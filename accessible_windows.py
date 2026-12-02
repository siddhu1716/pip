"""Give Tk child windows the control names read by Windows UI Automation."""
import ctypes
from ctypes import wintypes
import tkinter as tk


def tab_moves_focus(widget):
    def move(event):
        target = widget.tk_focusPrev() if event.state & 1 else widget.tk_focusNext()
        if target:
            target.focus_set()
        return "break"

    widget.bind("<Tab>", move)
    widget.bind("<Shift-Tab>", move)


def install(root):
    caption = ctypes.windll.user32.SetWindowTextW
    caption.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    caption.restype = wintypes.BOOL

    def name_control(event):
        widget = event.widget
        if not isinstance(widget, tk.Widget):
            return
        name = getattr(widget, "accessibility_label", None)
        if not name and widget.winfo_class() in (
            "Button", "TButton", "Checkbutton", "TCheckbutton", "Radiobutton",
            "TRadiobutton", "Menubutton", "TMenubutton",
        ):
            name = widget.cget("text")
        if name:
            caption(widget.winfo_id(), str(name))

    for event in ("<Map>", "<FocusIn>"):
        root.bind_all(event, name_control, add="+")
