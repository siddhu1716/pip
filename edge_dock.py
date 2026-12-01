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
        canvas = tk.Canvas(
            self, width=78, height=19, bg=MASK, bd=0, highlightthickness=0
        )
        canvas.pack()
        canvas.create_rectangle(0, 0, 78, 8, fill="#202227", outline="")
        canvas.create_oval(0, -12, 78, 19, fill="#202227", outline="")
        for x in (29, 44):
            canvas.create_oval(x, 4, x + 6, 10, fill="#95edff", outline="")
        canvas.bind("<Enter>", lambda _: self.reveal())
        canvas.bind("<Button-1>", lambda _: self.reveal())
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

    def fold(self):
        pet = self.pet
        area = pet.work_bounds()
        pet.move((area.left + area.right - pet.size) // 2, area.top)
        self.geometry(f"78x19+{(area.left + area.right - 78) // 2}+{area.top}")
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
