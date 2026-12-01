"""Pip's full-body character and transient input reactions."""
import math
from pathlib import Path
import time
import tkinter as tk


SKY = "#f9e7c7"
OUT = "#304a43"
MASK = "#ff00ff"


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
        self.timer = self.after(90, self.draw)

    def current_mood(self,now):
        mood = self.state()
        if now < self.until:
            mood = self.mood
        elif mood in ("idle","focus"):
            if now < self.clicked_until: mood = "curious"
            elif now < self.typing_until: mood = "typing"
        return mood

    def load_poses(self):
        size = 133 if self.cutout else 208
        path = Path(__file__).with_name("art") / ("pet.png" if self.cutout else "desk.png")
        sheet = tk.PhotoImage(master=self,file=str(path))
        names = ("idle","happy","dizzy","typing","focus","listening","thinking","speaking","curious")
        self.poses = {}
        for i,name in enumerate(names):
            x,y = (i%3)*size, (i//3)*size
            frame = tk.PhotoImage(master=self,width=size,height=size)
            self.tk.call(frame,"copy",sheet,"-from",x,y,x+size,y+size,"-to",0,0)
            self.poses[name] = frame
        reverse = tk.PhotoImage(master=self,width=size,height=size)
        self.tk.call(reverse,"copy",self.poses["idle"],"-subsample",-1,1)
        self.poses["look_right"] = reverse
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
            if self.look[0] > 0:
                mood = "look_right"
        if not self.cutout:
            # A fixed landing spot makes Pip's bounce legible on the Desk tab.
            self.coords(self.shadow,w/2-49,h/2+89,w/2+49,h/2+98)
        self.coords(self.sprite,round(w/2+dx),round(h/2+dy))
        self.itemconfigure(self.sprite,image=self.poses.get(mood,self.poses["idle"]))
