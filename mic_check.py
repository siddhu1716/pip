"""A short, user-started check of Pip's normal local wake detector."""
import argparse
import math
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
import wave

import wake_keyword as keyword
from wake_voice import launch, messages


SECONDS = 15


def measure(model, name, blocks):
    import numpy as np

    stream = model.create_stream()
    keyword.emit("source", name)
    peak = -120
    frames = 0
    next_update = 0
    for samples, rate in blocks:
        power = float(np.mean(samples * samples))
        level = min(0, round(10 * math.log10(max(power, 1e-12))))
        peak = max(peak, level)
        if frames >= next_update:
            keyword.emit("level", [level, peak, max(0, SECONDS - frames // rate)])
            next_update = frames + rate // 5
        if keyword.detected(model, stream, samples, rate):
            return "match", peak
        frames += len(samples)
        if frames >= SECONDS * rate:
            break
    return "miss", peak


def run_check(path=None):
    model = keyword.load_model()
    if path is None:
        import soundcard
        mic = soundcard.default_microphone()
        if mic is None:
            raise RuntimeError("Choose an input in Windows Sound settings.")
        with mic.recorder(samplerate=keyword.RATE, blocksize=2 * keyword.BLOCK) as recorder:
            def live_blocks():
                while True:
                    yield recorder.record(keyword.BLOCK).mean(axis=1), keyword.RATE
            result = measure(model, mic.name, live_blocks())
    else:
        import numpy as np
        with wave.open(str(path), "rb") as wav:
            if wav.getsampwidth() != 2:
                raise ValueError("A PCM16 WAV is required.")
            rate, channels = wav.getframerate(), wav.getnchannels()
            def blocks():
                while pcm := wav.readframes(max(1, round(rate * keyword.BLOCK / keyword.RATE))):
                    samples = np.frombuffer(pcm, dtype="<i2").astype("float32").reshape(-1, channels)
                    yield samples.mean(axis=1) / 32768, rate
                    time.sleep(len(samples) / rate)
            result = measure(model, path.name, blocks())
    # Release the capture endpoint before reporting the terminal result.
    keyword.emit(*result)


class MicrophoneCheck(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Pip microphone check")
        self.resizable(False, False)
        self.process = None
        self.poll_id = None
        self.peak_db = -120
        self.source = tk.StringVar(self, "Windows default microphone")
        self.status = tk.StringVar(self, "Start the check, then say “Hey Pip” or “Hello Pip.”")
        self.readout = tk.StringVar(self, "Microphone check is off")
        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)
        ttk.Label(body, textvariable=self.source, wraplength=280).pack(anchor="w")
        self.meter = ttk.Progressbar(body, length=280, maximum=60)
        self.meter.pack(fill="x", pady=(10, 4))
        ttk.Label(body, textvariable=self.readout).pack(anchor="w")
        ttk.Label(body, textvariable=self.status, wraplength=280).pack(anchor="w", pady=(8, 10))
        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        self.action = ttk.Button(buttons, text="Start 15-second check", command=self.toggle)
        self.action.pack(side="left")
        ttk.Button(buttons, text="Sound settings", command=lambda: os.startfile("ms-settings:sound")).pack(side="right", padx=(6, 0))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _: self.close())
        if app.mini:
            self.attributes("-topmost", True)
            self.update_idletasks()
            area = app.mini.work_bounds()
            width, height = self.winfo_reqwidth(), self.winfo_reqheight()
            x = max(area.left, min(app.mini.x, area.right - width))
            y = max(area.top, min(app.mini.y - height - 32, area.bottom - height - 32))
            self.geometry(f"+{x}+{y}")
        self.action.focus_set()

    def toggle(self):
        if self.process is not None:
            self.stop()
            return
        if self.app.capture_paused():
            self.status.set("Capture is paused. Resume capture to run the check.")
            return
        if self.app.rec.active or self.app.actions.selecting or self.app.busy & {"Speaking", "Transcribing question", "Thinking"}:
            self.status.set("Finish the current capture or voice turn, then start the check.")
            return
        if not keyword.installed():
            self.status.set("Run Set up Pip.cmd to install the local wake model.")
            return
        self.app.pause_wake()
        try:
            proc = launch([sys.executable, str(Path(__file__).resolve()), "--owner", str(os.getpid())])
        except OSError as exc:
            self.status.set(str(exc))
            return
        self.process = proc
        self.source.set("Opening Windows default microphone…")
        self.status.set("Starting the local wake detector…")
        self.readout.set("Waiting for input")
        self.peak_db = -120
        self.meter["value"] = 0
        self.action.configure(text="Stop check")
        events = Queue()
        def read():
            try:
                with proc.stdout:
                    for event in messages(proc):
                        events.put(event)
            except (OSError, ValueError, KeyError) as exc:
                events.put(("error", str(exc)))
            finally:
                events.put(("eof", ""))
        threading.Thread(target=read, daemon=True).start()
        self.deadline = time.monotonic() + 20
        self.poll(events)

    def poll(self, events):
        self.poll_id = None
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "source":
                    self.source.set(value)
                    self.status.set("Listening. Say “Hey Pip” or “Hello Pip.”")
                    self.deadline = time.monotonic() + SECONDS + 3
                elif kind == "level":
                    level, self.peak_db, remaining = value
                    self.meter["value"] = max(0, 60 + level)
                    self.readout.set(f"{level} dBFS  ·  {remaining} s left")
                elif kind in ("match", "miss"):
                    self.peak_db = value
                    result = "Wake phrase detected." if kind == "match" else "No wake phrase detected."
                    if kind == "miss" and value < -60:
                        result += " Input stayed very quiet. Check Windows Sound settings."
                    self.stop(result, keep_peak=True)
                    return
                else:
                    self.stop(value if kind == "error" else "The audio input stopped. Check Windows Sound settings.")
                    return
        except Empty:
            pass
        if time.monotonic() > self.deadline:
            self.stop("The audio input stopped responding. Check Windows Sound settings.")
            return
        self.poll_id = self.after(100, self.poll, events)

    def stop(self, message="Microphone check stopped.", keep_peak=False):
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
            self.poll_id = None
        proc = self.process
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=3)
        self.process = None
        self.meter["value"] = 0
        self.readout.set(f"Check finished  ·  peak {self.peak_db} dBFS" if keep_peak else "Microphone check is off")
        self.status.set(message)
        self.action.configure(text="Start 15-second check")

    def close(self):
        self.stop()
        self.app.mic_check = None
        self.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", type=int)
    parser.add_argument("--wave", type=Path)
    args = parser.parse_args()
    try:
        if args.owner:
            keyword.follow_owner(args.owner)
        run_check(args.wave)
    except Exception as error:
        keyword.emit("error", f"Microphone check unavailable. {error}")
