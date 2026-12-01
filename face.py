"""A pixel character drawn directly at the window's current size."""
import math
import time
import tkinter as tk


SKY = "#dfebdb"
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

    def paint(self):
        w, h = self.winfo_width(), self.winfo_height()
        width, height = (134,134) if self.cutout else (220,153)
        s = min(w / width, h / height)
        if s <= 0:
            return
        now = time.monotonic()
        t = now - self.born
        mood = self.current_mood(now)
        self.delete("all")
        ox, oy = (w - width*s)/2, (h - height*s)/2
        if self.cutout:
            ox -= 43*s
            oy -= 9*s
        dx = dy = 0

        def box(x,y,X,Y,color):
            self.create_rectangle(ox+(x+dx)*s, oy+(y+dy)*s, ox+(X+dx)*s, oy+(Y+dy)*s,
                                  fill=color, outline="")
        def pixels(points, color):
            args=[]
            for x,y in points:
                args.extend([ox+(x+dx)*s,oy+(y+dy)*s])
            self.create_polygon(*args,fill=color,outline="")

        # Distant cloud and clover pixels are fixed while the character bobs.
        if not self.cutout:
            for x,y in [(18,32),(167,45),(40,81)]:
                box(x,y,x+18,y+3,"#f0f5e7")
                box(x+4,y-4,x+12,y,"#f0f5e7")
            box(0,126,220,153,"#ccddca")
            box(0,126,220,127,"#bfcebb")
            for x in (14,42,164,195):
                box(x,135,x+2,137,"#99af98"); box(x+2,133,x+3,136,"#99af98")
            box(77,131,145,133,"#b2c7ad"); box(85,133,137,135,"#b2c7ad")
        dy = round(math.sin(t*(5 if mood=="happy" else 2))* (2 if mood=="happy" else 1))
        dx = round(math.sin(t*13)*3) if mood == "dizzy" else 0
        # Sprout, stem, feet, and two little arms.
        box(108,32,112,45,OUT)
        pixels([(109,36),(99,36),(99,33),(94,33),(94,25),(102,25),(102,28),(107,28),(107,31),(109,31)], "#70976d")
        pixels([(110,34),(110,28),(114,28),(114,23),(125,23),(125,28),(121,28),(121,32),(115,32),(115,34)], "#58765c")
        for x in (85,123):
            box(x,115,x+9,127,OUT); box(x-3,125,x+10,130,OUT); box(x,125,x+7,127,"#80a295")
        tap = round(math.sin(t*(19 if now < self.fast_until else 12))*4) if mood=="typing" else 0
        box(57,80+tap,68,94+tap,OUT); box(59,80+tap,66,90+tap,"#b1ceaa")
        box(152,77-tap,162,91-tap,OUT); box(154,77-tap,160,87-tap,"#b1ceaa")
        def shell(x,y,X,Y,cut,color):
            pixels([(x+cut,y),(X-cut,y),(X-cut,y+3),(X-3,y+3),(X-3,y+cut),(X,y+cut),
                    (X,Y-cut),(X-3,Y-cut),(X-3,Y-3),(X-cut,Y-3),(X-cut,Y),(x+cut,Y),
                    (x+cut,Y-3),(x+3,Y-3),(x+3,Y-cut),(x,Y-cut),(x,y+cut),(x+3,y+cut),
                    (x+3,y+3),(x+cut,y+3)],color)
        shell(63,40,157,119,9,OUT); shell(66,43,154,115,8,"#a6c7a2")
        box(74,45,146,48,"#dceaca"); box(74,111,146,114,"#7fa28a")
        shell(71,52,149,100,6,"#759585"); shell(73,54,147,98,5,OUT)
        shell(76,57,144,95,5,"#f4efd3")
        gaze, lift = self.look if self.cutout else (2 if 1.8 < t % 9 < 4 else 0,0)
        if mood=="thinking": gaze=round(3*math.sin(t*3))
        if mood=="typing":
            gaze=round(2*math.sin(t*6))
            lift=3
        for x in (92,122):
            if mood == "dizzy":
                for a,b,c,d in [(0,0,8,2),(6,1,8,9),(0,7,7,9),(0,3,2,8),(1,3,5,5)]:
                    box(x+a,68+b,x+c,68+d,OUT)
            elif mood == "happy":
                box(x,70,x+2,74,OUT); box(x+2,68,x+6,71,OUT); box(x+6,70,x+8,74,OUT)
            elif mood == "focus" or t % 4.3 < .16:
                box(x,73,x+9,76,OUT)
            else:
                top = 65 if mood=="curious" else 67
                box(x+gaze,top+lift,x+gaze+6,78+lift,OUT)
                box(x+gaze,top+lift,x+gaze+2,top+2+lift,"#91a38b")
        for x in (82,132):
            box(x,79,x+7,82,"#e6ac90")
        if mood == "speaking":
            height=round(2+abs(math.sin(t*7))*6)
            box(106,80,114,80+height,OUT)
        elif mood in ("dizzy","curious"):
            box(106,81,114,85,OUT); box(108,82,112,84,"#ebc9a7")
        else:
            box(104,80,106,83,OUT); box(106,82,113,85,OUT); box(113,80,115,83,OUT)
        for x in (77,81,85): box(x,105,x+2,108,"#709180")
        box(136,104,143,108,OUT); box(137,104,142,106,"#ecc57c")
        if mood=="listening":
            box(135,104,143,108,"#c94e46")
            for i in range(3):
                bar=round(3+3*abs(math.sin(t*5+i)))
                box(161+i*4,70-bar,163+i*4,70+bar,"#72987c")
        if mood=="thinking":
            for i in range(3):
                if i <= int(t*3)%4:box(156+5*i,50-i,159+5*i,53-i,"#72987c")
        if mood=="happy":
            for x,y in [(151,44),(164,36)]:
                box(x,y+2,x+7,y+5,"#c67868"); box(x+2,y,x+5,y+7,"#c67868")
