"""An eyes-only simulator using the same paired HTTPS endpoint as a physical robot."""
import json
from pathlib import Path
import queue
import ssl
import subprocess
import tempfile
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
        self.rec=Recorder();self.rec.alias="pipvirtual"+uuid.uuid4().hex
        self.app=parent.app
        self.folder=tempfile.TemporaryDirectory()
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
        if wanted and self.rec.path:self.rec.cancel()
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
            if self.rec.path:self.rec.cancel()
            self.status.set("Capture is paused on the laptop.")
            return
        if not self.rec.path:
            try:self.rec.start(Path(self.folder.name))
            except Exception as err:self.status.set(str(err));return
            self.sensor.set("Mic recording · Camera closed")
            self.ptt.config(text="Stop and ask");return
        wav=self.rec.stop();self.sensor.set("Mic enabled · Camera closed");self.ptt.config(text="Start voice question")
        def send():
            import imageio_ffmpeg, winsound
            converted=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error","-i",str(wav),
                "-ac","1","-ar","16000","-f","wav","pipe:1"],capture_output=True,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                result=self.client.request("voice",raw=converted.stdout,timeout=150)
                winsound.PlaySound(result,winsound.SND_MEMORY|winsound.SND_NODEFAULT)
            finally:wav.unlink(missing_ok=True)
        self.run(send,lambda _:self.status.set("Spoken reply received."))

    def draw(self):
        import time
        if self.app.capture_paused() and self.rec.path:
            self.rec.cancel()
            self.sensor.set("Mic paused · Camera closed");self.ptt.config(text="Start voice question")
        while not self.queue.empty():
            done,result,error=self.queue.get_nowait();self.busy=False
            if error:self.status.set("Connection or device error · "+error)
            else:done(result)
        now=time.monotonic()
        if not self.busy and now>=self.next_poll and not self.rec.path:
            self.next_poll=now+1.0
            def state(data):
                self.focus=data["focus"];self.mood="focus" if self.focus else data["mood"]
                if self.status.get().startswith("Connection or device error"):
                    self.status.set("Reconnected")
            self.run(lambda:self.client.request("state",timeout=2),state)
        mood="listening" if self.rec.path else "happy" if now<self.gesture_until else self.mood
        self.frame.itemconfigure(self.sprite,image=self.eyes.at(mood,now))
        self.timer=self.after(55,self.draw)

    def destroy(self):
        if self.closed:return
        self.closed=True
        self.after_cancel(self.timer)
        if self.rec.path:self.rec.cancel()
        try:self.folder.cleanup()
        except OSError:pass
        super().destroy()
