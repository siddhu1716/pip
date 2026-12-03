"""First-run setup shared by the Windows and Mac desktop companions."""
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

import desktop_speech as voices
from desktop_paths import open_item
from voice import speak
import wake_keyword


ROOT = Path(__file__).resolve().parent
STEPS = (
    ("Meet Pip", "Meet your desk companion", "Pip lives at the edge of your screen. Click Sprout to chat, or call out while you work."),
    ("Microphone", "Let Pip hear you", "Check the microphone you’ll use for questions. Your computer may ask for permission when you start the check."),
    ("Screen help", "Choose what Pip can see", "Point to a window or circle part of your screen when you want help. Pip attaches that selection to your question."),
    ("Wake phrase", "Practice calling Pip", "Select the next microphone. When it says “Listening”, say “Hey Pip” once. A green check means Pip recognized that call."),
    ("Voice", "Choose Pip’s voice", "Pick a voice and hear a short introduction. You can change it here anytime."),
    ("First request", "Give Pip a first task", "Try an app or folder name you already use. Pip will open it here and tell you what happened."),
)
PAPER, WHITE, INK, MUTED, GREEN, PALE = "#f3f6f2", "#ffffff", "#192e29", "#4d645c", "#195741", "#e0ede4"
FONT = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI"


def microphone_icon(parent, background):
    from PIL import Image, ImageDraw, ImageTk
    image = Image.new("RGBA", (80, 80))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 77, 77), fill=background)
    draw.rounded_rectangle((33, 17, 47, 42), radius=7, fill=WHITE)
    draw.arc((24, 24, 56, 52), start=0, end=180, fill=WHITE, width=4)
    draw.line((40, 51, 40, 60), fill=WHITE, width=4)
    draw.line((32, 60, 48, 60), fill=WHITE, width=4)
    return ImageTk.PhotoImage(image.resize((40, 40), Image.Resampling.LANCZOS), master=parent)


class DesktopSetup(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.withdraw()
        self.title("Set up Pip")
        self.configure(bg=PAPER)
        self.minsize(485, 495)
        self.geometry(f"565x{min(615, max(495, self.winfo_screenheight()-90))}")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _: self.close())
        self.process = self.timer = None
        self.trial_process = None
        self.generation = 0
        self.message = tk.StringVar(self)
        self.page = self.saved_number("setup_step", len(STEPS)-1) if not app.j.get("setup_complete") else 0
        self.count = self.saved_number("setup_heard", 3)
        self.call_icons = {}
        from PIL import Image, ImageTk
        with Image.open(ROOT / "art/desk.png") as sheet:
            cell = sheet.width // 3
            self.poses = []
            for index in (1, 5, 8, 5, 7, 3):
                x, y = (index % 3) * cell, (index // 3) * cell
                frame = sheet.crop((x, y, x + cell, y + cell)).resize((114, 114), Image.Resampling.LANCZOS)
                self.poses.append(ImageTk.PhotoImage(frame, master=self))
        self.render()
        self.deiconify()
        self.lift()
        self.focus_force()

    def saved_number(self, key, maximum):
        value = self.app.j.get(key)
        return min(int(value), maximum) if value.isascii() and value.isdigit() and len(value) <= 2 else 0

    def text(self, parent, words, size=11, color=INK, bold=False):
        item = tk.Label(parent, text=words, justify="left", anchor="w", bg=parent["bg"], fg=color,
                        font=(FONT, size, "bold" if bold else "normal"), wraplength=430)
        item.pack(anchor="w", fill="x", pady=(0, 7))
        return item

    def button(self, parent, words, call, *, primary=False, side=None):
        if self.tk.call("tk", "windowingsystem") == "aqua":
            b = ttk.Button(parent, text=words, command=call, takefocus=True,
                           default="active" if primary else "normal")
        else:
            b = tk.Button(parent, text=words, command=call, font=(FONT, 10, "bold"), relief="flat",
                          bg=GREEN if primary else PALE, fg=WHITE if primary else GREEN,
                          highlightthickness=2, highlightcolor=GREEN, highlightbackground=parent["bg"],
                          borderwidth=0, padx=12, pady=5, cursor="hand2", takefocus=True)
        b.pack(side=side or "top", anchor="w", padx=(0, 5), pady=2)
        return b

    def render(self):
        self.generation += 1
        for child in self.winfo_children():
            child.destroy()
        self.message.set("")
        nav = tk.Frame(self, bg=PAPER, padx=22, pady=10)
        nav.pack(side="bottom", fill="x")
        if self.page:
            self.button(nav, "Back", lambda: self.move(-1), side="left")
        self.next_button = self.button(nav, "Finish setup" if self.page == 5 else "Continue",
                                       lambda: self.move(1), primary=True, side="right")
        self.button(nav, "Finish later", self.close, side="right")
        head = tk.Frame(self, bg="#183c31", padx=22, pady=12)
        head.pack(fill="x", padx=18, pady=(16, 0))
        portrait = tk.Canvas(head, width=120, height=120, bg=head["bg"], highlightthickness=0)
        portrait.pack(side="right", padx=(8, 0))
        portrait.create_oval(3, 3, 117, 117, fill="#355e48", outline="")
        portrait.create_image(60, 61, image=self.poses[self.page])
        tk.Label(head, text=f"{self.page+1} of 6   ·   {STEPS[self.page][0]}", bg=head["bg"], fg="#c4e7c8",
                 anchor="w", font=(FONT, 10, "bold")).pack(fill="x", pady=(8, 5))
        title = tk.Label(head, text=STEPS[self.page][1], bg=head["bg"], fg=WHITE, justify="left",
                         anchor="w", font=(FONT, 21, "bold"))
        title.pack(fill="x", expand=True)
        title.bind("<Configure>", lambda event: title.configure(wraplength=event.width))
        progress = tk.Frame(head, bg=head["bg"])
        progress.pack(fill="x", pady=(8, 5))
        for i in range(len(STEPS)):
            tk.Frame(progress, bg="#b6e7aa" if i <= self.page else "#4e705f", height=3).pack(
                side="left", expand=True, fill="x", padx=(0, 3))
        card = tk.Frame(self, bg=WHITE, padx=22, pady=14)
        card.pack(fill="both", expand=True, padx=18, pady=(0, 2))
        self.text(card, STEPS[self.page][2], 11, MUTED)
        self.body = tk.Frame(card, bg=WHITE)
        self.body.pack(fill="x", pady=4)
        tk.Label(card, textvariable=self.message, bg=WHITE, fg=GREEN, font=(FONT, 11), wraplength=425,
                 justify="left", anchor="w").pack(fill="x", pady=(4, 0))
        (self.welcome, self.microphone, self.screen, self.practice, self.voice, self.trial)[self.page]()
        if self.page == 3 and self.record_call is not None:
            self.record_call.focus_set()
        else:
            self.next_button.focus_set()

    def welcome(self):
        self.text(self.body, "“Open VS Code.”", 16, GREEN, True)
        self.text(self.body, "“Open my Downloads folder.”", 14)
        self.text(self.body, "Typing works from the start. You can decide about the microphone, screen help and voice as you go.")

    def microphone(self):
        self.button(self.body, "Check my microphone", lambda: self.start_check("mic"), primary=True)
        self.button(self.body, "Open microphone settings", lambda: open_item(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
            if sys.platform == "darwin" else "ms-settings:privacy-microphone"))
        self.text(self.body, "The check briefly opens the default input. Wake listening is a separate choice.")

    def screen(self):
        self.button(self.body, "Enable screen help", lambda: self.set_screen(True), primary=True)
        self.button(self.body, "Keep screen help off", lambda: self.set_screen(False))
        if sys.platform == "darwin":
            self.button(self.body, "Allow window controls…", self.window_permission)
        if self.app.j.get("screen_help"):
            self.message.set("Screen help is " + self.app.j.get("screen_help") + ".")

    def window_permission(self):
        import ApplicationServices as ax
        granted = ax.AXIsProcessTrustedWithOptions({ax.kAXTrustedCheckOptionPrompt: True})
        self.message.set("Window controls are ready." if granted else
                         "Allow Pip in Accessibility in System Settings to move or resize windows.")

    def set_screen(self, enabled):
        if enabled and sys.platform == "darwin":
            def request():
                helper = ROOT / "macos/capture"
                if not helper.is_file():
                    raise ValueError("Open the built Pip app to grant screen access.")
                return subprocess.run([str(helper), "permission"], timeout=120).returncode == 0
            def requested(granted):
                self.app.j.set("screen_help", "on" if granted else "off")
                self.message.set("Ready. You choose each window or area." if granted else
                                 "Allow Pip in Screen Recording in System Settings, then reopen Pip and try again.")
            self.background("Requesting screen access", request, requested)
            return
        self.generation += 1
        self.app.j.set("screen_help", "on" if enabled else "off")
        if not enabled:
            self.app.actions.clear_screen_capture()
        self.message.set("Ready. You choose each window or area." if enabled else "Screen help is off.")

    def practice(self):
        self.text(self.body, f"{self.count} of 3 calls recognized", 14, GREEN, True)
        self.record_call = None
        if not self.call_icons:
            for state, color in (("ready", "#435b6e"), ("waiting", "#697278"), ("heard", "#187643")):
                self.call_icons[state] = microphone_icon(self, color)
        row = tk.Frame(self.body, bg=WHITE)
        row.pack(fill="x", pady=(2, 9))
        installed = wake_keyword.installed()
        self.call_tiles = []
        for index in range(3):
            number = index + 1
            if index == self.count and installed:
                tile = ttk.Button(row, text=f"Record {number}", image=self.call_icons["ready"], compound="top",
                                  takefocus=True, command=lambda: self.start_check("practice"))
                tile.accessibility_label = f"Record wake call {number}"
                self.record_call = tile
            else:
                heard = index < self.count
                tile = tk.Label(row, text=f"✓ Heard {number}" if heard else f"Call {number}",
                                image=self.call_icons["heard" if heard else "waiting"], compound="top",
                                bg=WHITE, fg=GREEN if heard else MUTED, font=(FONT, 11))
                tile.accessibility_label = f"Wake call {number}, " + ("recognized" if heard else "waiting")
            row.columnconfigure(index, weight=1, uniform="call")
            tile.grid(row=0, column=index, padx=4, sticky="ew")
            self.call_tiles.append(tile)
        if self.count < 3 and not installed:
            self.button(self.body, "Download the offline wake model", self.install_wake)
        elif self.count == 3:
            self.button(self.body, "Practice again", self.reset_practice)
        self.wake_choice = tk.BooleanVar(self, self.app.wake_enabled.get())
        tk.Checkbutton(self.body, text="Listen for “Hey Pip” while Pip is running", variable=self.wake_choice,
                       command=self.save_wake, bg=WHITE, fg=INK, activebackground=WHITE, activeforeground=INK,
                       disabledforeground=MUTED, anchor="w", font=(FONT, 11),
                       state="normal" if self.count == 3 or self.wake_choice.get() else "disabled").pack(fill="x")

    def reset_practice(self):
        self.count = 0
        self.app.j.set("setup_heard", "0")
        self.render()

    def save_wake(self):
        self.app.wake_enabled.set(self.wake_choice.get())
        if self.wake_choice.get():
            self.app.wake.mode = wake_keyword.STANDARD
            self.app.j.set("wake_filter", wake_keyword.STANDARD)
        self.app.configure_wake()

    def install_wake(self):
        def install():
            command = [sys.executable, str(ROOT / "scripts/setup_wake.py")]
            result = subprocess.run(command, capture_output=True, timeout=360,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode or not wake_keyword.installed():
                raise ValueError("The wake model could not be prepared. Check your connection and try again.")
        self.background("Preparing wake model", install, lambda _: self.render())

    def background(self, name, work, done):
        generation = self.generation
        def current(callback):
            return lambda value: callback(value) if self.app.setup_window is self and generation == self.generation else None
        self.message.set(name + "…")
        self.app.task(name, work, current(done), current(self.message.set))

    def start_check(self, mode):
        if self.process:
            return
        if self.app.capture_paused() or self.app.rec.active or self.app.busy & {"Speaking", "Transcribing question"}:
            self.message.set("Finish the current audio turn or resume capture, then try again.")
            return
        if self.app.mic_check and self.app.mic_check.process:
            self.message.set("Close the other microphone check and try again.")
            return
        self.app.pause_wake()
        try:
            proc = subprocess.Popen([sys.executable, str(ROOT / "setup_audio.py"), mode], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.message.set("Pip couldn’t open the microphone check. Try again.")
            return
        self.process = proc
        events = queue.SimpleQueue()
        def read():
            with proc.stdout:
                for line in proc.stdout:
                    events.put(line.strip())
            proc.wait()
            events.put("end")
        threading.Thread(target=read, daemon=True).start()
        deadline = time.monotonic() + 25
        self.message.set("Opening the microphone…")
        def poll():
            self.timer = None
            if self.app.capture_paused() or time.monotonic() > deadline:
                self.stop_check()
                self.message.set("Microphone check stopped. Check access and try again.")
                return
            while not events.empty():
                event = events.get()
                if event == "ready":
                    if mode == "practice" and self.record_call is not None:
                        self.record_call.configure(text="Listening…")
                    self.message.set("Listening now. Say “Hey Pip”." if mode == "practice" else "Checking input…")
                elif event in ("heard", "missed") or event.startswith("error ") or event == "end":
                    self.stop_check()
                    if event == "heard" and mode == "practice":
                        self.count = min(3, self.count + 1)
                        self.app.j.set("setup_heard", str(self.count))
                        self.render()
                        self.message.set("Pip heard you." if self.count < 3 else "All three heard. Turn on wake listening if you’d like.")
                    elif event == "heard":
                        self.message.set("Microphone ready. Pip could open your input.")
                    elif event == "missed":
                        if self.record_call is not None:
                            self.record_call.configure(text=f"Retry {self.count+1}")
                        self.message.set("Pip didn’t hear “Hey Pip”. Try once more after the listening prompt.")
                    else:
                        self.message.set("Pip couldn’t use the microphone. Check microphone access and your selected input.")
                    return
            self.timer = self.after(40, poll)
        poll()

    def stop_check(self):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        if self.process:
            if self.process.poll() is None:
                self.process.kill()
            self.process = None
        if self.page == 3 and self.record_call is not None:
            self.record_call.configure(text=f"Record {self.count+1}")

    def voice(self):
        saved = self.app.j.get("desktop_voice") or "default"
        self.kind = tk.StringVar(self, "Cloud" if saved.startswith("cloud:") else "On this device")
        self.voice_name = tk.StringVar(self)
        self.local = dict(voices.DEFAULT)
        if saved.startswith("system:"):
            self.local[saved[7:]] = saved
        self.key = tk.StringVar(self)
        bar = tk.Frame(self.body, bg=WHITE)
        bar.pack(fill="x")
        for name in ("On this device", "Cloud"):
            tk.Radiobutton(bar, text=name, variable=self.kind, value=name, command=self.voice_options,
                           bg=WHITE, fg=INK, activebackground=WHITE, activeforeground=INK,
                           font=(FONT, 11)).pack(side="left")
        self.options = tk.Frame(self.body, bg=WHITE)
        self.options.pack(fill="x")
        self.voice_options()
        def loaded(result):
            self.local = result
            if self.kind.get() == "On this device":
                self.voice_options()
            self.message.set("")
        self.background("Finding installed voices", voices.local_choices, loaded)

    def voice_options(self):
        old = self.voice_name.get()
        for child in self.options.winfo_children():
            child.destroy()
        cloud = self.kind.get() == "Cloud"
        self.choices = voices.CLOUD if cloud else self.local
        saved = self.app.j.get("desktop_voice")
        self.voice_name.set(old if old in self.choices else next((n for n,v in self.choices.items() if v == saved), next(iter(self.choices))))
        picker = ttk.Combobox(self.options, textvariable=self.voice_name, values=list(self.choices), state="readonly")
        picker.accessibility_label = "Pip’s voice"
        picker.pack(fill="x", pady=5)
        if cloud:
            self.text(self.options, "OpenAI makes these AI voices. Previewing or using one sends the text Pip reads to OpenAI and uses your API balance.", 10, MUTED)
            self.text(self.options, "OpenAI API key · leave blank to use your connected key", 10)
            key_entry = tk.Entry(self.options, textvariable=self.key, show="•", font=(FONT, 11))
            key_entry.accessibility_label = "OpenAI API key"
            key_entry.pack(fill="x", pady=(0, 5))
        else:
            self.text(self.options, "These voices read aloud on your computer, including when you’re offline.", 10, MUTED)
        self.button(self.options, "Hear a preview", self.preview)

    def selected_voice(self):
        profile = self.choices[self.voice_name.get()]
        key = ""
        if profile.startswith("cloud:"):
            key = self.key.get().strip() or voices.cloud_key(self.app.j.home)
            if not key:
                raise ValueError("Enter your OpenAI API key or choose an on-device voice.")
        return profile, key

    def preview(self):
        try:
            profile, key = self.selected_voice()
        except (OSError, ValueError) as exc:
            self.message.set(str(exc))
            return
        self.background("Speaking", lambda: speak("Hi, I’m Pip. What shall we work on?", profile, key),
                        lambda _: self.message.set("Preview finished."))

    def trial(self):
        self.words = tk.StringVar(self, "Open VS Code")
        entry = tk.Entry(self.body, textvariable=self.words, font=(FONT, 14), relief="solid", bd=1)
        entry.accessibility_label = "Your first request"
        entry.pack(fill="x", ipady=7, pady=(0, 8))
        entry.bind("<Return>", lambda _: self.try_request())
        bar = tk.Frame(self.body, bg=WHITE)
        bar.pack(fill="x")
        self.button(bar, "Try this request", self.try_request, primary=True, side="left")
        self.talk = self.button(bar, "Ask by voice", self.speak_request, side="left")
        self.text(self.body, "After setup, click Sprout to type. Hold Ctrl + Shift + F8 to speak." if self.app.window_shortcut.quick_enabled
                  else "After setup, click Sprout to type or use the microphone in chat.", 10, MUTED)

    def speak_request(self):
        if self.app.rec.active and (self.trial_process is None or self.trial_process is not self.app.rec.question):
            self.message.set("Finish your other recording before asking Pip.")
            return
        generation = self.generation
        def current():
            return self.app.setup_window is self and self.generation == generation
        def notice(message):
            if current():
                self.message.set(str(message))
        def received(words):
            if current():
                self.words.set(words)
                self.try_request(aloud=True)
        self.app.record_question(True, notice, on_transcript=received)
        self.trial_process = self.app.rec.question
        self.talk.configure(text="Stop and ask" if self.trial_process else "Ask by voice")

    def end_trial(self):
        if self.trial_process is not None and self.app.rec.question is self.trial_process:
            self.app.rec.cancel()
            self.app.mic_mode = ""
            self.app.record_flag.configure(text="")
            self.app.aloud_button.configure(text="Ask aloud")
        self.trial_process = None

    def try_request(self, aloud=False):
        words = self.words.get().strip()
        generation = self.generation
        def report(message, *args):
            if self.app.setup_window is self and generation == self.generation:
                self.message.set(str(message))
                if aloud:
                    self.app.answer(str(message), aloud=True, kind=None)
        self.message.set("Checking…")
        try:
            if words and self.app.actions.handle(words, report):
                return
            report("Try “open Calculator” or “open Downloads”.")
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            report(exc)

    def move(self, delta):
        self.end_trial()
        if self.page == 2 and delta == 1 and not self.app.j.get("screen_help"):
            self.app.j.set("screen_help", "off")
        if self.page == 4 and delta == 1:
            try:
                profile, key = self.selected_voice()
                if profile.startswith("cloud:") and self.key.get().strip():
                    voices.save_key(self.app.j.home, key)
                self.app.j.set("desktop_voice", profile)
            except (OSError, ValueError) as exc:
                self.message.set(str(exc))
                return
        self.stop_check()
        if self.page + delta == len(STEPS):
            self.app.j.set("setup_complete", "yes")
            self.close()
            return
        self.page += delta
        self.app.j.set("setup_step", str(self.page))
        self.render()

    def close(self):
        self.stop_check()
        self.end_trial()
        self.app.setup_window = None
        self.destroy()
        if not self.app.closed:
            self.app.sync_wake()
