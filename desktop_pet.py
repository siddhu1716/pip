"""A transparent Windows desktop pet. Input activity stays in transient animation state."""
import ctypes as ct
from ctypes import wintypes as wt
import math
import re
import time
import tkinter as tk

from face import Buddy, MASK
from pocket_chat import PocketChat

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


class DesktopPet(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.withdraw()
        self.app = app
        self.title("Pip desktop pet")
        self.overrideredirect(True)
        self.configure(bg=MASK)
        self.attributes("-transparentcolor", MASK, "-topmost", True)
        self.size = 122
        self.panel = None
        self.geometry(f"{self.size}x{self.size}")
        self.face = Buddy(self, app.expression, cutout=True)
        self.face.pack(fill="both", expand=True)
        self.last_privacy = ""
        self.privacy_dot = self.face.create_oval(101, 10, 113, 22, fill="#d98739", outline="#233429", state="hidden")
        self.menu = tk.Menu(self, tearoff=False)
        self.resume_menu = tk.Menu(self.menu, tearoff=False)
        self.start_xy = self.origin = None
        self.dragged = False
        self.pulse = None
        self.enabled = tk.BooleanVar(self, value=app.j.get("react_input") != "off")
        self.input_error = ""
        self.configure_input(persist=False)
        self.prev_button = False
        self.next_glance = 0
        self.face.bind("<ButtonPress-1>", self.press)
        self.face.bind("<B1-Motion>", self.drag)
        self.face.bind("<ButtonRelease-1>", self.release)
        self.face.bind("<Button-3>", self.popup)
        self.protocol("WM_DELETE_WINDOW", app.close)
        self.update_idletasks()
        self.hwnd = ancestor(self.winfo_id(), 2)  # GA_ROOT
        # Clicking the pet must not take the caret out of the active editor.
        flags = get_style(self.hwnd, -20)
        set_style(self.hwnd, -20, flags | 0x08000000 | 0x80)  # NOACTIVATE | TOOLWINDOW
        self.deiconify()
        self.update_idletasks()
        self.hwnd = ancestor(self.winfo_id(), 2)
        set_style(self.hwnd, -20, get_style(self.hwnd, -20) | 0x08000000 | 0x80)
        area = work_area(0, 0)
        try:
            x, y = map(int, app.j.get("pet_position").split(","))
        except ValueError:
            x, y = area.right - self.size - 28, area.bottom - self.size - 52
        self.move(x, y)
        from edge_dock import EdgeDock
        self.dock=EdgeDock(self)
        self.timer = self.after(32, self.observe_pointer)

    def configure_input(self, persist=True):
        self.input_error = ""
        if self.pulse:
            self.pulse.close()
            self.pulse = None
        if self.enabled.get():
            try:
                self.pulse = TypingPulse()
            except OSError as exc:
                self.input_error = str(exc)
                self.enabled.set(False)
                self.app.tell("Windows typing reactions unavailable. " + str(exc))
        if persist:
            self.app.j.set("react_input", "on" if self.enabled.get() else "off")

    def move(self, x, y):
        area = work_area(x + self.size//2, y + self.size//2)
        self.x = max(area.left, min(x, area.right - self.size))
        self.y = max(area.top, min(y, area.bottom - self.size))
        position_window(self.hwnd, -1, self.x, self.y, 0, 0, 0x0011)  # NOSIZE | NOACTIVATE
        if self.panel:
            self.panel.reposition()

    def work_bounds(self):
        return work_area(self.x+self.size//2, self.y+self.size//2)

    def quick_chat(self, write=False):
        if self.panel is None:
            self.panel=PocketChat(self)
        if self.panel.visible and not write:
            self.panel.dismiss()
        else:
            self.panel.show()
            if write: self.panel.write()

    def press(self, event):
        self.start_xy = (event.x_root, event.y_root)
        self.origin = self.x, self.y
        self.dragged = False
        self.face.last_x = event.x_root
        self.face.direction = self.face.turns = 0

    def drag(self, event):
        if self.start_xy is None:
            return
        dx, dy = event.x_root - self.start_xy[0], event.y_root - self.start_xy[1]
        if not self.dragged and max(abs(dx), abs(dy)) < 5:
            return
        self.dragged = True
        change = event.x_root - self.face.last_x
        if abs(change) >= 8:
            direction = 1 if change > 0 else -1
            if self.face.direction and direction != self.face.direction:
                self.face.turns += 1
            self.face.last_x, self.face.direction = event.x_root, direction
            if self.face.turns >= 2:
                self.face.react("dizzy")
        self.move(self.origin[0]+dx, self.origin[1]+dy)

    def release(self, _event):
        if self.start_xy is None:
            return
        if self.dragged:
            if self.dock.enabled:
                self.dock.enabled=False
                self.app.j.set("edge_dock","off")
            self.app.j.set("pet_position", f"{self.x},{self.y}")
        else:
            self.face.react("happy")
            self.quick_chat()
        self.start_xy = None

    def observe_pointer(self):
        if not self.winfo_ismapped():
            # The folded dock reveals itself on a native pointer event.
            self.timer = self.after(200, self.observe_pointer)
            return
        now = time.monotonic()
        px, py = self.winfo_pointerxy()
        # Poll only the left mouse button. The keyboard path above is event-only.
        pressed = bool(mouse_state(0x01) & 0x8000)
        if self.enabled.get():
            self.face.look = (max(-3,min(3,round((px-self.x-self.size/2)/80))),
                              max(-2,min(2,round((py-self.y-self.size/2)/85))))
            if pressed and not self.prev_button and self.start_xy is None and now >= self.next_glance:
                self.face.clicked_until = now + 0.35
                self.next_glance = now + 0.45
            if self.pulse:
                self.face.typing_until = self.pulse.last + 0.9
                self.face.fast_until = self.pulse.burst_until
        else:
            self.face.look = (0,0)
            self.face.typing_until = self.face.clicked_until = -math.inf
        self.dock.track(px,py,now)
        self.prev_button = pressed
        self.timer = self.after(32, self.observe_pointer)

    def react_to_clip(self):
        try:
            text = self.clipboard_get()[:2000].casefold()
        except tk.TclError:
            self.face.react("curious")
            return
        if re.search(r"\b(error|crash|failed|bug|stuck)\b", text):
            mood = "dizzy"
        elif "?" in text or re.search(r"\b(why|how|wonder)\b", text):
            mood = "thinking"
        elif re.search(r"\b(done|thanks|love|yay|works|shipped)\b", text) or "🎉" in text:
            mood = "happy"
        else:
            mood = "curious"
        self.face.react(mood)

    def select_screen(self, circle=False, explain=False):
        self.quick_chat(write=True)
        self.app.actions.select(self.panel, circle=circle, explain=explain)

    def privacy_indicator(self, state):
        if state != self.last_privacy:
            self.last_privacy = state
            colors = {"Microphone on":"#f9a749", "Capture paused":"#a8afaf", "Cloud provider":"#849cfa", "Selecting screen":"#75dfa1"}
            self.face.itemconfigure(self.privacy_dot, state="normal" if state in colors else "hidden", fill=colors.get(state,"#a8afaf"))

    def populate_menu(self):
        menu = self.menu
        menu.delete(0,"end")
        menu.add_command(label="Save to Pip…", command=lambda:self.after_idle(lambda:self.app.open_tab(self.app.saves)))
        menu.add_command(label="Point at my screen…",command=self.select_screen)
        menu.add_command(label="Circle something…",command=lambda:self.select_screen(circle=True))
        menu.add_command(label="Circle and explain…", command=lambda: self.after_idle(self.app.explain_circle),
                         accelerator="Ctrl+Shift+F9" if self.app.window_shortcut.explain_enabled else "")
        menu.add_command(label="Active window: Ctrl+Alt+Space" if self.app.window_shortcut.enabled else "Window shortcut in use by another app",state="disabled")
        menu.add_command(label="Undock Pip" if self.dock.enabled else "Dock at the top edge",command=self.dock.toggle)
        menu.add_command(label="Open desk", accelerator="Ctrl+Alt+P" if self.app.window_shortcut.desk_enabled else "",
                         command=lambda:self.after_idle(lambda:self.app.open_tab(self.app.desk)))
        projects=self.app.j.projects()
        if projects:
            resume=self.resume_menu
            resume.delete(0,"end")
            for name in projects:
                resume.add_command(label=name,command=lambda p=name:self.after_idle(lambda:self.resume_project(p)))
            menu.add_cascade(label="Resume project",menu=resume)
        menu.add_command(label="Try virtual board…", command=lambda:self.after_idle(self.app.open_board_preview))
        menu.add_command(label="Talk to Pip…", command=lambda:self.after_idle(lambda:self.quick_chat(write=True)),
                         accelerator="Ctrl+Shift+F8" if self.app.window_shortcut.quick_enabled else "")
        menu.add_command(label="Inbox and applications…",command=lambda:self.after_idle(lambda:self.app.open_tab(self.app.mail_tab)))
        menu.add_command(label="Meetings…", command=lambda:self.after_idle(lambda:self.app.open_tab(self.app.meet)))
        menu.add_command(label="React to copied text", command=self.react_to_clip)
        menu.add_command(label="Finish desk focus" if self.app.active else "Start desk focus",
                         command=lambda:self.app.set_focus(not self.app.active, "desktop pet"))
        menu.add_checkbutton(label="React to typing and mouse activity", variable=self.enabled, command=self.configure_input)
        menu.add_checkbutton(label="Listen for Hey Pip or Hello Pip", variable=self.app.wake_enabled,
                             command=self.app.configure_wake)
        menu.add_command(label="Check microphone…", command=self.app.open_mic_check)
        menu.add_command(label="Resume capture" if self.app.capture_paused() else "Pause capture for 15 minutes",
                         command=self.app.toggle_capture_pause)
        if self.input_error:
            menu.add_command(label="Keyboard input unavailable", state="disabled")
        menu.add_separator()
        menu.add_command(label="Quit Pip", command=lambda:self.after_idle(self.app.close))

    def popup(self, event):
        self.populate_menu()
        menu = self.menu
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def resume_project(self, project):
        self.dock.reveal()
        self.quick_chat(write=True)
        self.app.load_project(project)

    def destroy(self):
        if getattr(self,'dock',None):self.dock.destroy()
        if self.panel:
            self.panel.destroy()
            self.panel=None
        if getattr(self, "timer", None):
            self.after_cancel(self.timer)
        if self.pulse:
            self.pulse.close()
        super().destroy()
