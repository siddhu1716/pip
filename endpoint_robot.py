"""An eyes-only simulator using the same paired HTTPS endpoint as a physical robot."""
import json
import queue
import ssl
import threading
import tkinter as tk
from tkinter import ttk
from urllib.request import Request,build_opener,HTTPSHandler,ProxyHandler
import uuid

from wearable_eyes import EyeFrames
from voice import Recorder


class DeviceClient:
    def __init__(self,address,cert,token=""):
        ctx=ssl.create_default_context(cafile=str(cert))
        self.http=build_opener(ProxyHandler({}),HTTPSHandler(context=ctx))
        self.address=address.rstrip("/")
        self.token=token

    def request(self,action,body=None,*,raw=None,timeout=12):
        data=raw if raw is not None else json.dumps(body or {}).encode()
        headers={"Content-Type":"audio/wav" if raw is not None else "application/json"}
        if self.token:headers["Authorization"]="Bearer "+self.token
        req=Request(self.address+"/v1/"+action,data=data,headers=headers)
        with self.http.open(req,timeout=timeout) as response:
            payload=response.read()
            return payload if response.headers.get_content_type()=="audio/wav" else json.loads(payload)

    def pair(self,code):
        data=self.request("pair",{"code":code})
        self.token=data["token"]
        return data


class VirtualRobot(tk.Toplevel):
    def __init__(self,parent,client):
        super().__init__(parent);self.title("Paired virtual Sprout")
        self.client=client
        self.queue=queue.Queue();self.busy=False;self.muted=True;self.focus=False
        self.frame=tk.Canvas(self,width=240,height=135,bg="#0f1824",highlightthickness=0)
        self.frame.pack();self.eyes=EyeFrames(self.frame);self.sprite=self.frame.create_image(40,27,anchor="nw")
        self.mood="idle";self.gesture_until=0
        controls=ttk.Frame(self,padding=8);controls.pack(fill="x")
        self.sensor=tk.StringVar(self,value="Mic muted · Camera closed")
        ttk.Label(controls,textvariable=self.sensor).pack()
        self.status=tk.StringVar(self,value="Paired")
        ttk.Label(controls,textvariable=self.status,wraplength=250).pack()
        ttk.Button(controls,text="Touch",command=self.touch).pack(fill="x")
        self.mute_button=ttk.Button(controls,text="Unmute microphone",command=self.toggle_mute);self.mute_button.pack(fill="x")
        self.ptt=ttk.Button(controls,text="Start voice question",command=self.voice,state="disabled");self.ptt.pack(fill="x")
        ttk.Button(controls,text="Request focus change",command=self.request_focus).pack(fill="x")
        self.rec=Recorder()
        self.app=parent.app
        self.next_poll=0;self.closed=False
        self.protocol("WM_DELETE_WINDOW",self.destroy);self.timer=self.after(10,self.draw)

    def run(self,fn,done):
        if self.busy:return
        self.busy=True
        def work():
            try:result=(done,fn(),None)
            except Exception as error:result=(done,None,str(error))
            self.queue.put(result)
        threading.Thread(target=work,daemon=True).start()

    def touch(self):
        import time
        self.gesture_until=time.monotonic()+.8

    def toggle_mute(self):
        if self.busy:return
        wanted=not self.muted
        if wanted and self.rec.active:
            self.rec.cancel()
            self.sensor.set("Mic enabled · Camera closed")
            self.ptt.config(text="Start voice question")
        def done(_):
            self.muted=wanted
            self.sensor.set(("Mic muted" if wanted else "Mic enabled")+" · Camera closed")
            self.mute_button.config(text="Unmute microphone" if wanted else "Mute microphone")
            self.ptt.config(state="disabled" if wanted else "normal",text="Start voice question")
        self.run(lambda:self.client.request("sensors",{"muted":wanted,"camera":False}),done)

    def request_focus(self):
        data={"active":not self.focus,"request_id":uuid.uuid4().hex}
        self.run(lambda:self.client.request("focus",data),lambda _:self.status.set("Waiting for phone approval."))

    def voice(self):
        if self.busy or self.muted:return
        if self.app.capture_paused():
            if self.rec.active:self.rec.cancel()
            self.sensor.set("Mic paused · Camera closed")
            self.ptt.config(text="Start voice question")
            self.status.set("Capture is paused on the laptop.")
            return
        if not self.rec.active:
            try:self.rec.start(None)
            except Exception as err:self.status.set(str(err));return
            self.sensor.set("Mic recording · Camera closed")
            self.ptt.config(text="Stop and ask");return
        try:
            audio = self.rec.stop()
        except (OSError, RuntimeError) as error:
            self.status.set(str(error))
            return
        finally:
            self.sensor.set("Mic enabled · Camera closed")
            self.ptt.config(text="Start voice question")
        generation = self.app.privacy_generation
        def send():
            import winsound
            result=self.client.request("voice",raw=audio,timeout=150)
            if not self.closed and generation == self.app.privacy_generation:
                winsound.PlaySound(result,winsound.SND_MEMORY|winsound.SND_NODEFAULT)
        self.run(send,lambda _:self.status.set("Spoken reply received."))

    def draw(self):
        import time
        paused = self.app.capture_paused()
        if paused and self.rec.active:
            self.rec.cancel()
            self.ptt.config(text="Start voice question")
        mic = "enabled"
        if self.muted:
            mic = "muted"
        elif paused:
            mic = "paused"
        elif self.rec.active:
            mic = "recording"
        sensors = f"Mic {mic} · Camera closed"
        if self.sensor.get() != sensors:
            self.sensor.set(sensors)
        while not self.queue.empty():
            done,result,error=self.queue.get_nowait();self.busy=False
            if error:self.status.set("Connection or device error · "+error)
            else:done(result)
        now=time.monotonic()
        if not self.busy and now>=self.next_poll and not self.rec.active:
            self.next_poll=now+1.0
            def state(data):
                self.focus=data["focus"];self.mood="focus" if self.focus else data["mood"]
                if self.status.get().startswith("Connection or device error"):
                    self.status.set("Reconnected")
            self.run(lambda:self.client.request("state",timeout=2),state)
        mood="listening" if self.rec.active else "happy" if now<self.gesture_until else self.mood
        self.frame.itemconfigure(self.sprite,image=self.eyes.at(mood,now))
        self.timer=self.after(55,self.draw)

    def destroy(self):
        if self.closed:return
        self.closed=True
        self.after_cancel(self.timer)
        if self.rec.active:self.rec.cancel()
        super().destroy()
