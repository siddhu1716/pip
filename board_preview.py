"""A software StickS3 that speaks Pip's USB protocol and exercises the phone receiver on loopback."""
import math
from pathlib import Path
import secrets
import time
import tkinter as tk
from tkinter import filedialog
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from devices import phone_bridge
from wearable_link import MOODS

BG, FG, MINT = "#13232a", "#fff6e7", "#b4f2c9"


class PreviewPort:
    port = "Virtual K150"

    def __init__(self):
        self.pending = bytearray()
        self.desk_mood = "idle"
        self.gesture_mood = "idle"
        self.until = 0

    @property
    def in_waiting(self):
        return len(self.pending)

    def read(self, size):
        data = bytes(self.pending[:size])
        del self.pending[:size]
        return data

    def write(self, data):
        if data == b"PIP/1 HELLO\n":
            self.pending.extend(b"PIP/1 READY\n")
        elif data.startswith(b"PIP/1 MOOD "):
            mood = data[11:].strip().decode("ascii")
            if mood in MOODS:
                self.desk_mood = mood
        return len(data)

    def gesture(self, name):
        self.gesture_mood = {"pet":"happy","revisit":"curious","shake":"dizzy"}[name]
        self.until = time.monotonic() + 1.4
        self.pending.extend(f"PIP/1 EVENT {name}\n".encode())

    def close(self):
        self.pending.clear()


class BoardPreview(tk.Toplevel):
    def __init__(self, app, port):
        super().__init__(app.root)
        self.app, self.port = app, port
        self.title("Pip • Virtual board")
        self.iconbitmap(str(Path(__file__).with_name("pip.ico")))
        self.configure(bg="#faf6ed", padx=18, pady=14)
        self.resizable(False,False)
        self.protocol("WM_DELETE_WINDOW",app.disconnect_stick)
        self.server = None
        self.secret = secrets.token_urlsafe(24)
        self.t0 = time.monotonic()
        self.columnconfigure(0,weight=1)
        tk.Label(self,text="Virtual StickS3",font=("Segoe UI",17,"bold"),fg=BG,bg="#faf6ed").grid(row=0,column=0,sticky="w")
        shell = tk.Frame(self,bg=BG,padx=12,pady=10)
        shell.grid(row=1,column=0,sticky="ew",pady=(8,0))
        self.screen = tk.Canvas(shell,width=240,height=135,bg=BG,bd=0,highlightthickness=0)
        self.screen.pack()
        controls=tk.Frame(self,bg="#faf6ed")
        controls.grid(row=2,column=0,sticky="ew",pady=8)
        for i,(title,event) in enumerate((("A · Pet","pet"),("B · Revisit","revisit"),("Shake","shake"))):
            controls.columnconfigure(i,weight=1)
            self.button(controls,title,lambda e=event:self.port.gesture(e)).grid(row=0,column=i,sticky="ew",padx=2)
        self.focus_button=self.button(self,"Tap tag · Start focus",self.tap_focus)
        self.focus_button.grid(row=3,column=0,sticky="ew")
        tk.Label(self,text="Send something to Pip",font=("Segoe UI",11,"bold"),bg="#faf6ed",fg=BG).grid(row=4,column=0,sticky="w",pady=(14,3))
        self.input=tk.Entry(self,font=("Segoe UI",10),width=36,relief="solid",bd=1)
        self.input.grid(row=5,column=0,sticky="ew",ipady=4)
        self.input.bind("<Return>",lambda _:self.send_text())
        send=tk.Frame(self,bg="#faf6ed")
        send.grid(row=6,column=0,sticky="ew",pady=5)
        self.button(send,"Send link or note",self.send_text).pack(side="left")
        self.button(send,"Send image…",self.choose_image).pack(side="right")
        self.feedback=tk.StringVar(value="The preview saves to your real Pip library.")
        tk.Label(self,textvariable=self.feedback,bg="#faf6ed",fg="#456056",font=("Segoe UI",9),
                 wraplength=270,justify="left").grid(row=7,column=0,sticky="w")
        self.timer=self.after(1,self.draw)

    @staticmethod
    def button(parent,title,command):
        return tk.Button(parent,text=title,command=command,relief="flat",bg="#e0e9df",fg=BG,
                         activebackground="#c9dbd2",font=("Segoe UI",9),padx=7,pady=4,cursor="hand2")

    def send_text(self):
        text=self.input.get().strip()
        if not text:
            self.feedback.set("Paste a link or type a note first.")
            return
        self.send("text/plain; charset=utf-8",text.encode(),text)

    def choose_image(self):
        name=filedialog.askopenfilename(parent=self,title="Send to Pip",filetypes=[("Screenshot or photo","*.png *.jpg *.jpeg")])
        if name:
            self.send("image/png" if Path(name).suffix.lower()==".png" else "image/jpeg",Path(name))

    def request(self, endpoint, media_type, body, expected, task_name, done):
        if task_name in self.app.busy:
            return
        try:
            if self.server is None:
                self.server=phone_bridge("127.0.0.1",0,self.secret,
                                        lambda active:self.app.events.put(("phone","",active)),self.app.inbox.capture)
        except OSError as err:
            self.feedback.set(str(err))
            return
        url=f"http://127.0.0.1:{self.server.server_port}/{endpoint}"
        def submit():
            try:
                if isinstance(body,Path):
                    if body.stat().st_size>16*1024*1024:
                        return "Choose an image under 16 MiB."
                    data=body.read_bytes()
                else:
                    data=body
                request=Request(url,data=data,headers={"Content-Type":media_type})
                with build_opener(ProxyHandler({})).open(request,timeout=65) as reply:
                    if reply.status!=expected:
                        return "Pip could not confirm the request."
                return ""
            except HTTPError as err:
                return f"Pip rejected this request (HTTP {err.code})."
            except (OSError,URLError):
                return "Could not reach Pip's receiver. Reopen the preview and retry."
        self.app.task(task_name,submit,done)

    def tap_focus(self):
        target="off" if self.app.active else "on"
        def done(error):
            if self.winfo_exists():
                self.feedback.set(error or f"Tap received. Desk focus is {target}.")
        self.request(f"focus/{self.secret}/{target}","text/plain",b"",202,"Tapping virtual tag",done)

    def send(self, media_type, body, entered=None):
        self.feedback.set("Saving to Pip…")
        def done(error):
            if self.winfo_exists():
                self.feedback.set(error or "Saved. Press B to revisit your library.")
                if not error and entered is not None and self.input.get().strip()==entered:
                    self.input.delete(0,"end")
            self.app.tell(error or "Saved from the virtual phone.")
        self.request(f"capture/{self.secret}",media_type,body,201,"Saving from virtual phone",done)

    def draw(self):
        now=time.monotonic()
        title="Tap tag · Finish focus" if self.app.active else "Tap tag · Start focus"
        if self.focus_button.cget("text")!=title:
            self.focus_button.config(text=title)
        t=now-self.t0
        mood=self.port.gesture_mood if now<self.port.until else self.port.desk_mood
        screen=self.screen
        screen.delete("all")
        for center in (80,160):
            if mood=="dizzy":
                points=[]
                for step in range(41):
                    angle=step*.28+t*4.5
                    radius=step*.52
                    points.extend((center+math.cos(angle)*radius,67+math.sin(angle)*radius))
                screen.create_line(*points,fill=MINT,width=3)
                continue
            x=center+round(3*math.sin(t*(7.7 if mood=="typing" else .6)))
            y=67
            if mood=="typing":
                y+=4
            elif mood=="speaking":
                y+=round(3*math.sin(t*10))
            if t%3.9<.145:
                screen.create_rectangle(x-21,y-2,x+21,y+2,fill=MINT,outline="")
                continue
            screen.create_oval(x-21,y-21,x+21,y+21,fill=MINT,outline="")
            if mood in ("happy","speaking"):
                screen.create_oval(x-14,y-14,x+14,y+14,fill=BG,outline="")
                screen.create_rectangle(x-23,y,x+23,y+23,fill=BG,outline="")
            elif mood=="focus":
                screen.create_rectangle(x-23,y-23,x+23,y,fill=BG,outline="")
        self.timer=self.after(40,self.draw)

    def destroy(self):
        if getattr(self,"timer",None):
            self.after_cancel(self.timer)
            self.timer=None
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server=None
        super().destroy()
