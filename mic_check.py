"""A short, user-started check of Pip's normal local wake detector."""
import argparse
import math
import os
from desktop_paths import open_item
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


def measure(models, name, blocks):
    import numpy as np

    streams = {mode: model.create_stream() for mode, model in models.items()}
    matches = {}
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
        for mode, model in models.items():
            if mode in matches:
                continue
            size = max(1, round(keyword.block_size(mode) * rate / keyword.RATE))
            for start in range(0, len(samples), size):
                packet = samples[start:start + size]
                if keyword.detected(model, streams[mode], packet, rate):
                    matches[mode] = round(1000 * (frames + start + len(packet)) / rate)
                    break
        frames += len(samples)
        if len(matches) == len(models) or frames >= SECONDS * rate:
            break
    if len(models) > 1:
        return "comparison", [peak, matches]
    return ("match" if matches else "miss"), peak


def run_check(path=None, mode=keyword.STANDARD, compare=False):
    choices = keyword.MODES if compare else (mode,)
    models = {choice: keyword.load_model(choice) for choice in choices}
    input_mode = keyword.STANDARD if compare else mode
    size = keyword.block_size(input_mode)
    if path is None:
        import soundcard
        mic = soundcard.default_microphone()
        if mic is None:
            raise RuntimeError("Choose an input in system sound settings.")
        with mic.recorder(samplerate=keyword.RATE, blocksize=2 * size) as recorder:
            def live_blocks():
                while True:
                    yield keyword.mono_input(recorder.record(size)), keyword.RATE
            result = measure(models, mic.name, live_blocks())
    else:
        with wave.open(str(path), "rb") as wav:
            rate = wav.getframerate()
            def blocks():
                deadline = time.monotonic()
                for samples in keyword.pcm_blocks(wav, input_mode):
                    yield samples, rate
                    deadline += len(samples) / rate
                    remaining = deadline - time.monotonic()
                    if remaining > 0:
                        time.sleep(remaining)
            result = measure(models, path.name, blocks())
    # Release the capture endpoint before reporting the terminal result.
    keyword.emit(*result)


class MicrophoneCheck(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Pip microphone check")
        self.resizable(False, False)
        self.process = None
        self.comparing = False
        self.poll_id = None
        self.peak_db = -120
        self.source = tk.StringVar(self, "default microphone")
        self.status = tk.StringVar(self, "Start the check, then say “Hey Pip” or “Hello Pip.”")
        self.careful = tk.BooleanVar(self, app.wake.mode == keyword.CAREFUL)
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
        ttk.Button(buttons, text="Sound settings", command=lambda: open_item("x-apple.systempreferences:com.apple.Sound-Settings.extension" if sys.platform == "darwin" else "ms-settings:sound")).pack(side="right", padx=(6, 0))
        ttk.Separator(body).pack(fill="x", pady=10)
        self.filter = ttk.Checkbutton(body, text="Use Careful wake filter", variable=self.careful,
                                      command=self.change_filter)
        self.filter.pack(anchor="w")
        ttk.Label(body, text="Careful waits longer for the phrase to end. It can reduce wakes on similar names and miss more commands.",
                  wraplength=280).pack(anchor="w", pady=(2, 6))
        self.compare = ttk.Button(body, text="Compare both filters", command=lambda: self.toggle(compare=True))
        self.compare.pack(anchor="w")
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

    def change_filter(self):
        mode = keyword.CAREFUL if self.careful.get() else keyword.STANDARD
        if mode == keyword.CAREFUL and not keyword.installed():
            self.careful.set(False)
            self.status.set(f"{keyword.SETUP_ACTION} to use the Careful wake filter.")
            return
        self.app.j.set("wake_filter", mode)
        self.app.wake.mode = mode
        self.status.set(f"{mode.title()} filter selected.")
        if self.app.wake.process is not None and not self.app.awaiting_voice:
            self.app.pause_wake()
            self.app.sync_wake()

    def toggle(self, compare=False):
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
            self.status.set(f"{keyword.SETUP_ACTION} to install the local wake model.")
            return
        self.app.pause_wake()
        command = [sys.executable, str(Path(__file__).resolve()), "--owner", str(os.getpid()),
                   "--mode", self.app.wake.mode]
        if compare:
            command.append("--compare")
        try:
            proc = launch(command)
        except OSError as exc:
            self.status.set(str(exc))
            return
        self.process = proc
        self.comparing = compare
        self.source.set("Opening default microphone…")
        self.status.set("Starting the local wake detector…")
        self.readout.set("Waiting for input")
        self.peak_db = -120
        self.meter["value"] = 0
        self.action.configure(text="Stop check")
        self.compare.state(["disabled"])
        self.filter.state(["disabled"])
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
                    if self.comparing:
                        self.status.set("Listening. Say one wake phrase or a similar name once to compare both filters.")
                    else:
                        self.status.set("Listening. Say “Hey Pip” or “Hello Pip.”")
                    self.deadline = time.monotonic() + SECONDS + 3
                elif kind == "level":
                    level, self.peak_db, remaining = value
                    self.deadline = time.monotonic() + remaining + 3
                    self.meter["value"] = max(0, 60 + level)
                    self.readout.set(f"{level} dBFS  ·  {remaining} s left")
                elif kind == "comparison":
                    self.peak_db, matched = value
                    summary = " · ".join(f"{name.title()} {'detected' if name in matched else 'missed'}"
                                         for name in keyword.MODES)
                    self.stop(summary, keep_peak=True)
                    return
                elif kind in ("match", "miss"):
                    self.peak_db = value
                    result = "Wake phrase detected." if kind == "match" else "No wake phrase detected."
                    if kind == "miss" and value < -60:
                        result += " Input stayed very quiet. Check system sound settings."
                    self.stop(result, keep_peak=True)
                    return
                else:
                    self.stop(value if kind == "error" else "The audio input stopped. Check system sound settings.")
                    return
        except Empty:
            pass
        if time.monotonic() > self.deadline:
            self.stop("The audio input stopped responding. Check system sound settings.")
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
        self.comparing = False
        self.meter["value"] = 0
        self.readout.set(f"Check finished  ·  peak {self.peak_db} dBFS" if keep_peak else "Microphone check is off")
        self.status.set(message)
        self.action.configure(text="Start 15-second check")
        self.compare.state(["!disabled"])
        self.filter.state(["!disabled"])

    def close(self):
        self.stop()
        self.app.mic_check = None
        self.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", type=int)
    parser.add_argument("--wave", type=Path)
    parser.add_argument("--mode", choices=keyword.MODES, default=keyword.STANDARD)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    try:
        if args.owner:
            keyword.follow_owner(args.owner)
        run_check(args.wave, args.mode, args.compare)
    except Exception as error:
        keyword.emit("error", f"Microphone check unavailable. {error}")
