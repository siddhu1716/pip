"""A one-shot Windows screen selection. The full frame lives only in memory."""

import ctypes
import tkinter as tk
from PIL import ImageGrab, ImageTk


def select_region(parent, callback):
    user = ctypes.windll.user32
    left, top = user.GetSystemMetrics(76), user.GetSystemMetrics(77)
    frame = ImageGrab.grab(all_screens=True)
    width, height = frame.size
    overlay = tk.Toplevel(parent)
    overlay.withdraw()
    overlay.overrideredirect(True)
    overlay.attributes("-topmost", True)
    overlay.geometry(f"{width}x{height}+0+0")
    canvas = tk.Canvas(overlay, highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    photo = ImageTk.PhotoImage(frame, master=overlay)
    canvas.image = photo
    canvas.create_image(0, 0, image=photo, anchor="nw")
    canvas.create_text(
        width // 2,
        34,
        text="Drag to select an area   ·   Esc to cancel",
        fill="white",
        font=("Segoe UI", 14, "bold"),
        tags="tip",
    )
    canvas.create_rectangle(canvas.bbox("tip"), fill="#172139", outline="", tags="bg")
    canvas.tag_lower("bg", "tip")
    start = []

    def finish(image=None):
        overlay.destroy()
        callback(image)

    def press(event):
        start[:] = [event.x, event.y]
        canvas.delete("box")

    def drag(event):
        if start:
            canvas.delete("box")
            canvas.create_rectangle(
                *start, event.x, event.y, outline="#709cff", width=3, tags="box"
            )

    def release(event):
        if not start:
            return
        x1, x2 = sorted((start[0], max(0, min(width, event.x))))
        y1, y2 = sorted((start[1], max(0, min(height, event.y))))
        if x2 - x1 >= 4 and y2 - y1 >= 4:
            finish(frame.crop((x1, y1, x2, y2)))

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", release)
    overlay.bind("<Escape>", lambda _: finish())
    overlay.deiconify()
    overlay.update_idletasks()
    hwnd = user.GetParent(overlay.winfo_id()) or overlay.winfo_id()
    user.SetWindowPos(hwnd, -1, left, top, width, height, 0x0040)
    overlay.focus_force()
    overlay.grab_set()
