"""Pip's full-body character and transient input reactions."""
import ctypes
import sys
import math
from pathlib import Path
import time
import tkinter as tk


SKY = "#f9e7c7"
OUT = "#304a43"
MASK = "systemTransparent" if sys.platform == "darwin" else "#ff00ff"


def make_floating(window):
    window.attributes("-topmost", True)
    if sys.platform == "darwin":
        window.attributes("-transparent", True)
    else:
        window.attributes("-transparentcolor", MASK)


class Buddy(tk.Canvas):
    def __init__(self, parent, state, cutout=False, **kwargs):
        super().__init__(parent, bg=MASK if cutout else SKY, highlightthickness=0,
                         borderwidth=0, cursor="hand2", **kwargs)
        self.cutout = cutout
        self.typing_until = self.fast_until = self.clicked_until = 0
        self.look = (0,0)
        self.state = state
        self.mood = "idle"
        self.until = 0
        self.born = time.monotonic()
        self.last_frame = self.born
        self.shift = (0.0, 0.0)
        self.last_pose = "idle"
        self.from_pose = "idle"
        self.facing_right = False
        self.pose_since = self.born
        system_motion = ctypes.c_int(1)
        if sys.platform == "darwin":
            from AppKit import NSWorkspace
            system_motion.value = not NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()
        else:
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(system_motion), 0)
        self.motion = bool(system_motion.value)
        self.last_x = self.direction = self.turns = 0
        self.pressed = False
        if not cutout:
            self.shadow = self.create_oval(0,0,0,0,fill="#dbc6a6",outline="")
        self.load_poses()
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<space>", lambda _: self.react("happy"))
        self.bind("<Destroy>", self.stop)
        self.timer = self.after(10, self.draw)

    def stop(self, event):
        if event.widget is self:
            self.after_cancel(self.timer)
            # ImageTk releases native images on the thread dropping the last reference.
            self.poses.clear()
            self.squash.clear()

    def press(self, event):
        self.focus_set()
        self.last_x, self.direction, self.turns, self.pressed = event.x, 0, 0, True

    def drag(self, event):
        if not self.pressed or abs(event.x - self.last_x) < 8:
            return
        direction = 1 if event.x > self.last_x else -1
        if self.direction and direction != self.direction:
            self.turns += 1
        self.last_x, self.direction = event.x, direction
        if self.turns >= 2:
            self.react("dizzy")

    def release(self, _):
        self.pressed = False
        if self.turns < 2:
            self.react("happy")

    def react(self, mood):
        self.mood = mood
        self.until = time.monotonic() + (3.4 if mood == "dizzy" else 2)

    def draw(self):
        if self.winfo_ismapped():
            self.paint()
        self.timer = self.after(32 if self.winfo_ismapped() and self.motion else 120, self.draw)

    def current_mood(self,now):
        mood = self.state()
        if mood in ("listening", "thinking", "speaking"):
            return mood
        if now < self.until:
            mood = self.mood
        elif mood == "idle":
            if now < self.clicked_until: mood = "curious"
            elif now < self.typing_until: mood = "typing"
        return mood

    def load_poses(self):
        size = 133 if self.cutout else 208
        path = Path(__file__).with_name("art") / ("pet.png" if self.cutout else "desk.png")
        from PIL import Image, ImageTk
        with Image.open(path) as source:
            sheet = source.convert("RGBA")

        def photo(image):
            if self.cutout:
                # Tk keys out exact background RGB. Partially transparent pixels
                # otherwise blend with magenta and leave an opaque pink fringe.
                image.putalpha(image.getchannel("A").point(lambda a: 255 if a >= 128 else 0))
            return ImageTk.PhotoImage(image, master=self)
        names = ("idle","happy","dizzy","typing","focus","listening","thinking","speaking","curious")
        self.poses = {}
        self.squash = {}
        frames = {name: sheet.crop(((i%3)*size,(i//3)*size,(i%3+1)*size,(i//3+1)*size))
                  for i,name in enumerate(names)}
        frames["look_right"] = frames["idle"].transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        for name, frame in frames.items():
            self.poses[name] = photo(frame.copy())
            if self.motion:
                self.squash[name] = [photo(frame.resize((size+amount, size-amount), Image.Resampling.LANCZOS))
                                     for amount in range(1, 7)]
        self.sprite = self.create_image(0,0,anchor="center",image=self.poses["idle"])

    def paint(self):
        w,h = self.winfo_width(),self.winfo_height()
        now = time.monotonic()
        age = now-self.born
        mood = self.current_mood(now)
        dx,dy = 0.0, math.sin(age*2.5)*1.1
        if mood == "happy":
            dy = -abs(math.sin(age*7))*5
        elif mood == "dizzy":
            dx,dy = math.sin(age*11)*3, math.cos(age*10)*1.5
        elif mood == "typing":
            dy = abs(math.sin(age*(23 if now < self.fast_until else 14)))*2
        elif mood == "speaking":
            dy = -abs(math.sin(age*10))*2.5
        elif mood == "idle" and self.cutout:
            dx += self.look[0] * .9
            dy += self.look[1] * .5
            if self.look[0]:
                self.facing_right = self.look[0] > 0
            if self.facing_right:
                mood = "look_right"
        if not self.cutout:
            # A fixed landing spot makes Pip's bounce legible on the Desk tab.
            self.coords(self.shadow,w/2-49,h/2+89,w/2+49,h/2+98)
        if mood != self.last_pose:
            self.from_pose = self.last_pose
            self.last_pose, self.pose_since = mood, now
        pose = self.poses.get(mood, self.poses["idle"])
        if self.motion:
            ease = 1 - math.exp(-18 * max(0, now-self.last_frame))
            x, y = self.shift
            self.shift = (x+(dx-x)*ease, y+(dy-y)*ease)
            dx, dy = self.shift
            phase = (now-self.pose_since) / 0.24
            if 0 <= phase < 1 and mood in self.squash:
                # Change drawings at the bottom of the anticipation, then settle.
                display = self.from_pose if phase < .36 else mood
                amount = phase / .36 if phase < .36 else (1-phase) / .64
                squeeze = round(6 * (.5 - .5 * math.cos(math.pi * amount)))
                pose = self.poses[display]
                if squeeze:
                    pose = self.squash[display][squeeze-1]
                    dy += squeeze / 2
        else:
            dx = dy = 0
        self.last_frame = now
        self.coords(self.sprite,round(w/2+dx),round(h/2+dy))
        self.itemconfigure(self.sprite,image=pose)
