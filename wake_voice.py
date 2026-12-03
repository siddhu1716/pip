"""One local Windows wake-and-question session, owned by the desktop app."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import wake_keyword

ROOT = Path(__file__).resolve().parent


def launch(args, stdin=subprocess.DEVNULL):
    return subprocess.Popen(args,stdin=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                            encoding="utf-8",creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def messages(process):
    for line in process.stdout:
        data=json.loads(line)
        yield data["event"],data["text"]


class WakeListener:
    def __init__(self, events, mode=wake_keyword.STANDARD):
        self.events = events
        self.mode = mode if mode in wake_keyword.MODES else wake_keyword.STANDARD
        self.process = None
        self.question_process = None
        self.generation = 0

    def start(self, *, wake_wave=None, question_wave=None):
        if self.process is not None:
            return
        if bool(wake_wave)!=bool(question_wave):
            raise ValueError("File trials require both a wake clip and a question clip.")
        self.generation += 1
        generation = self.generation
        native = ["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",
                  "-File",str(ROOT/"wake_listener.ps1"),"-OwnerId",str(os.getpid())]
        if question_wave:
            native += ["-QuestionWave",str(question_wave)]
        question = None
        try:
            if wake_keyword.installed():
                if sys.platform == "darwin":
                    args = [sys.executable, "-m", "macos.wake_question", "--owner", str(os.getpid())]
                    if question_wave:
                        args.extend(["--fixture", str(question_wave)])
                else:
                    args = [*native, "-QuestionOnSignal"]
                question = launch(args, stdin=subprocess.PIPE)
                command = [sys.executable,str(ROOT/"wake_keyword.py"),"--owner",str(os.getpid()),
                           "--mode",self.mode]
                if wake_wave:
                    command += ["--wave",str(wake_wave)]
            else:
                if sys.platform == "darwin":
                    raise OSError(f"{wake_keyword.SETUP_ACTION} to install the English wake model.")
                if self.mode == wake_keyword.CAREFUL:
                    raise OSError(f"{wake_keyword.SETUP_ACTION} to use the Careful wake filter.")
                command = native + (["-WakeWave",str(wake_wave)] if wake_wave else [])
            detector = launch(command)
        except OSError as error:
            if question:
                question.terminate()
                question.communicate()
            self.events.put(("wake_voice",generation,("error",str(error))))
            return
        self.process, self.question_process = detector, question

        def read_events():
            def send(kind, words):
                self.events.put(("wake_voice",generation,(kind,words)))
            try:
                if question:
                    prepared = next(messages(question),None)
                    if not prepared or prepared[0]!="prepared":
                        raise RuntimeError(prepared[1] if prepared else "Windows dictation did not start.")
                for kind,words in messages(detector):
                    if kind=="wake" and question:
                        # The keyword worker releases its microphone before sending this event.
                        question.stdin.write("wake\n")
                        question.stdin.flush()
                        for kind,words in messages(question):
                            send(kind,words)
                            if kind in ("question","timeout","error"):
                                return
                        break
                    send(kind,words)
                    if kind in ("question","timeout","error"):
                        return
                raise RuntimeError("Wake listening ended without a question.")
            except (OSError,ValueError,KeyError,RuntimeError) as error:
                send("error",str(error))
            finally:
                for proc in (detector,question):
                    if proc:
                        if proc.poll() is None:
                            proc.terminate()
                        proc.wait()
                        if proc.stdin:
                            proc.stdin.close()
                        proc.stdout.close()

        threading.Thread(target=read_events,daemon=True).start()

    def stop(self):
        self.generation += 1
        active = (self.process,self.question_process)
        self.process = self.question_process = None
        for proc in active:
            if proc is not None and proc.poll() is None:
                proc.terminate()
        for proc in active:
            if proc is not None:
                proc.wait(timeout=3)
