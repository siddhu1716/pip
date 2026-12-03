"""A one-shot Windows screen selection. The full frame lives only in memory."""

import sys
import ctypes
import tkinter as tk
from PIL import ImageGrab, ImageTk


def crop_bounds(points, size, circle=False):
    if not points:
        return None
    xs, ys = zip(*points)
    left, top = max(0, min(xs)), max(0, min(ys))
    right, bottom = min(size[0], max(xs)), min(size[1], max(ys))
    if right - left < 4 or bottom - top < 4:
        return None
    pad = 6 if circle else 0
    return (max(0, left-pad), max(0, top-pad),
            min(size[0], right+pad), min(size[1], bottom+pad))


def select_region(parent, callback, circle=False):
    if sys.platform == "darwin":
        from macos.desktop import screen_frame
        frame, left, top = screen_frame()
    else:
        user = ctypes.windll.user32
        left, top = user.GetSystemMetrics(76), user.GetSystemMetrics(77)
        frame = ImageGrab.grab(all_screens=True)
    width, height = frame.size
    overlay = tk.Toplevel(parent)
    overlay.withdraw()
    overlay.overrideredirect(True)
    overlay.attributes("-topmost", True)
    overlay.geometry(f"{width}x{height}+{left}+{top}" if sys.platform == "darwin" else f"{width}x{height}+0+0")
    canvas = tk.Canvas(overlay, highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    photo = ImageTk.PhotoImage(frame, master=overlay)
    canvas.image = photo
    canvas.bind("<Destroy>", lambda event: setattr(event.widget, "image", None), add="+")
    canvas.create_image(0, 0, image=photo, anchor="nw")
    canvas.create_text(
        width // 2,
        34,
        text=("Circle a detail and release" if circle else "Drag to select an area") + "   ·   Esc to cancel",
        fill="white",
        font=("Segoe UI", 14, "bold"),
        tags="tip",
    )
    canvas.create_rectangle(canvas.bbox("tip"), fill="#172139", outline="", tags="bg")
    canvas.tag_lower("bg", "tip")
    points = []

    def finish(image=None):
        overlay.destroy()
        callback(image)

    def press(event):
        points[:] = [(event.x, event.y)]
        canvas.delete("box")

    def drag(event):
        if points:
            if circle:
                canvas.create_line(*points[-1], event.x, event.y, fill="#5b9dff",
                                   width=3, capstyle="round", tags="box")
                points.append((event.x, event.y))
                return
            canvas.delete("box")
            canvas.create_rectangle(
                *points[0], event.x, event.y, outline="#709cff", width=3, tags="box"
            )

    def release(event):
        if not points:
            return
        points.append((event.x, event.y))
        bounds = crop_bounds(points, frame.size, circle)
        if bounds:
            finish(frame.crop(bounds))
        else:
            points.clear()
            canvas.delete("box")

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", release)
    overlay.bind("<Escape>", lambda _: finish())
    overlay.deiconify()
    overlay.update_idletasks()
    if sys.platform != "darwin":
        hwnd = user.GetParent(overlay.winfo_id()) or overlay.winfo_id()
        user.SetWindowPos(hwnd, -1, left, top, width, height, 0x0040)
    overlay.focus_force()
    overlay.grab_set()
    return finish
