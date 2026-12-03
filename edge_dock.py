import tkinter as tk
import time
from face import MASK


class EdgeDock(tk.Toplevel):
    def __init__(self, pet):
        super().__init__(pet.app.root)
        self.pet = pet
        self.withdraw()
        self.enabled = pet.app.j.get("edge_dock") == "on"
        self.last = time.monotonic()
        self.overrideredirect(True)
        self.attributes("-topmost", True, "-transparentcolor", MASK)
        self.canvas = tk.Canvas(
            self, width=78, height=19, bg=MASK, bd=0, highlightthickness=0
        )
        self.canvas.pack()
        self.label = None
        self.canvas.bind("<Enter>", lambda _: self.reveal())
        self.canvas.bind("<Button-1>", lambda _: self.reveal())
        if self.enabled:
            self.fold()

    def toggle(self):
        pet = self.pet
        self.enabled = not self.enabled
        pet.app.j.set("edge_dock", "on" if self.enabled else "off")
        if self.enabled:
            pet.app.j.set("pet_position", f"{pet.x},{pet.y}")
            self.fold()
        else:
            self.reveal()
            try:
                pet.move(*map(int, pet.app.j.get("pet_position").split(",")))
            except ValueError:
                pass

    def update_status(self):
        app = self.pet.app
        if app.capture_paused():
            label = "Paused"
        elif app.rec.active or app.awaiting_voice:
            label = "Recording" if app.mic_mode == "meeting" else "Listening"
        elif app.busy & {"Transcribing question", "Transcribing locally"}:
            label = "Transcribing"
        elif "Speaking" in app.busy:
            label = "Speaking"
        elif "Thinking" in app.busy:
            label = "Thinking"
        elif app.active:
            label = f"Focus {(app.focus_remaining() + 59) // 60}m" if app.focus_deadline else "Focusing"
        elif app.wake.process:
            label = "Wake on"
        else:
            label = ""
        if label == self.label:
            return
        self.label = label
        width = 128 if label else 78
        canvas = self.canvas
        canvas.configure(width=width)
        canvas.delete("all")
        canvas.create_rectangle(0, 0, width, 8, fill="#202227", outline="")
        canvas.create_oval(0, -12, width, 19, fill="#202227", outline="")
        first = 19 if label else 29
        for x in (first, first + 15):
            canvas.create_oval(x, 4, x + 6, 10, fill="#95edff", outline="")
        if label:
            canvas.create_text(48, 7, text=label, anchor="w", fill="#f1f4f8", font=("Segoe UI", 9))
        area = self.pet.work_bounds()
        self.geometry(f"{width}x19+{(area.left + area.right - width) // 2}+{area.top}")

    def fold(self):
        pet = self.pet
        area = pet.work_bounds()
        pet.move((area.left + area.right - pet.size) // 2, area.top)
        self.label = None
        self.update_status()
        pet.withdraw()
        self.deiconify()

    def reveal(self):
        self.withdraw()
        self.pet.deiconify()
        self.last = time.monotonic()

    def track(self, x, y, now):
        pet = self.pet
        if not self.enabled or self.state() != "withdrawn":
            return
        inside = (
            pet.x - 6 <= x <= pet.x + pet.size + 6
            and pet.y - 6 <= y <= pet.y + pet.size + 6
        )
        if inside or (pet.panel and pet.panel.visible) or pet.start_xy:
            self.last = now
        elif now - self.last > 1.2:
            self.fold()
