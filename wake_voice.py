"""One local Windows wake-and-question session, owned by the desktop app."""

import json
import os
from pathlib import Path
import subprocess
import threading


class WakeListener:
    def __init__(self, events):
        self.events = events
        self.process = None
        self.generation = 0

    def start(self):
        if self.process is not None:
            return
        self.generation += 1
        generation = self.generation
        script = Path(__file__).with_name("wake_listener.ps1")
        try:
            process = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                 "Bypass", "-File", str(script), "-OwnerId", str(os.getpid())],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as error:
            self.events.put(("wake_voice", generation, ("error", str(error))))
            return
        self.process = process

        def read_events():
            terminal = False
            try:
                with process.stdout as output:
                    for line in output:
                        message = json.loads(line)
                        kind = message["event"]
                        terminal = kind in ("question", "timeout", "error")
                        self.events.put(("wake_voice", generation, (kind, message["text"])))
            except (ValueError, KeyError, OSError):
                pass
            finally:
                process.wait()
                if not terminal:
                    self.events.put(("wake_voice", generation,
                                     ("error", "Windows speech stopped. Check the default microphone and try again.")))

        threading.Thread(target=read_events, daemon=True).start()

    def stop(self):
        self.generation += 1
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=3)
