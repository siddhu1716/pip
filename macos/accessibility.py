"""Expose the shared Tk desk's controls to macOS accessibility clients."""
import tkinter as tk
import weakref

import AppKit as kit

ROLES = {
    "Button": "AXButton", "TButton": "AXButton", "Checkbutton": "AXCheckBox", "TCheckbutton": "AXCheckBox",
    "Radiobutton": "AXRadioButton", "TRadiobutton": "AXRadioButton", "Entry": "AXTextField",
    "TEntry": "AXTextField", "Text": "AXTextArea", "Treeview": "AXList",
    "Label": "AXStaticText", "TLabel": "AXStaticText", "TCombobox": "AXComboBox",
    "Menubutton": "AXMenuButton", "TMenubutton": "AXMenuButton",
}


class WidgetElement(kit.NSAccessibilityElement):
    def accessibilityLabel(self):
        w = self.widget
        if not w.winfo_exists():
            return ""
        return getattr(w, "accessibility_label", None) or (str(w.cget("text")) if "text" in w.keys() else w.winfo_class())

    def accessibilityValue(self):
        w = self.widget
        if not w.winfo_exists():
            return None
        kind = w.winfo_class()
        if kind == "Text":
            return w.get("1.0", "end-1c")
        if kind in ("Entry", "TEntry", "TCombobox"):
            return w.get()
        if kind == "Treeview":
            return "\n".join(" · ".join(map(str, w.item(i, "values"))) for i in w.selection())
        return None

    def setAccessibilityValue_(self, value):
        w = self.widget
        if w.winfo_exists() and w.winfo_class() in ("Text", "Entry", "TEntry") and self.isAccessibilityEnabled():
            if getattr(w, "accessibility_read_only", False) or str(w.cget("state")) == "readonly":
                return
            start = "1.0" if w.winfo_class() == "Text" else 0
            w.delete(start, "end")
            w.insert(start, str(value))
            w.event_generate("<<PipValueChanged>>")

    def isAccessibilityEnabled(self):
        w = self.widget
        return w.winfo_exists() and ("state" not in w.keys() or str(w.cget("state")) != "disabled")

    def accessibilityPerformPress(self):
        w = self.widget
        if self.isAccessibilityEnabled() and hasattr(w, "invoke"):
            w.after_idle(w.invoke)
            return True
        return False

    def setAccessibilityFocused_(self, focused):
        if focused and self.widget.winfo_exists():
            self.widget.focus_set()


class ControlGroup(kit.NSAccessibilityElement):
    def accessibilityChildren(self):
        found = []
        def visit(w):
            if not w.winfo_ismapped():
                return
            kind = w.winfo_class()
            role = "AXButton" if kind == "Canvas" and hasattr(w, "invoke") else ROLES.get(kind)
            if role and not (kind in ("Entry", "TEntry") and w.cget("show")):
                element = getattr(w, "_mac_accessibility", None)
                if element is None:
                    element = WidgetElement.alloc().init()
                    element.widget = weakref.proxy(w)
                    element.setAccessibilityRole_(role)
                    element.setAccessibilityParent_(self)
                    w._mac_accessibility = element
                top = kit.NSScreen.screens()[0].frame().size.height
                element.setAccessibilityFrame_(((w.winfo_rootx(), top - w.winfo_rooty() - w.winfo_height()),
                                                 (w.winfo_width(), w.winfo_height())))
                found.append(element)
            for child in w.winfo_children():
                if not isinstance(child, tk.Toplevel):
                    visit(child)
        if self.top is not None and self.top.winfo_exists():
            visit(self.top)
        return found


class MacControls:
    def __init__(self, root):
        self.root = root
        self.groups = {}
        self.changed = True
        root.bind_all("<Map>", self.mapped, add="+")
        root.bind_all("<Destroy>", self.destroyed, add="+")

    def mapped(self, event):
        if isinstance(event.widget, (tk.Tk, tk.Toplevel)):
            self.changed = True

    def destroyed(self, event):
        group = self.groups.pop(event.widget, None)
        if group is not None:
            group.top = None

    def poll(self):
        if not self.changed:
            return
        self.changed = False
        windows = {w.title(): w for w in kit.NSApplication.sharedApplication().windows() if w.title()}
        for top in [self.root, *(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))]:
            native = windows.get(top.title())
            if not native or not top.winfo_ismapped() or top in self.groups:
                continue
            group = ControlGroup.alloc().init()
            group.top = weakref.proxy(top)
            group.setAccessibilityRole_("AXGroup")
            group.setAccessibilityLabel_(top.title())
            group.setAccessibilityParent_(native)
            native.setAccessibilityChildren_([group])
            self.groups[top] = group

    def close(self):
        for group in self.groups.values():
            group.accessibilityParent().setAccessibilityChildren_(None)
            group.top = None
        self.groups.clear()
