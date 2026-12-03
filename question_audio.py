"""Capture a push-to-talk question into memory in a short-lived Windows audio process."""
from contextlib import contextmanager
import io
import os
from pathlib import Path
import subprocess
import sys
import threading
import wave

from wake_keyword import BLOCK, RATE, follow_owner, microphone_recorder, mono_input


@contextmanager
def input_blocks(fixture):
    import numpy as np

    if fixture is None:
        import soundcard
        mic = soundcard.default_microphone()
        if mic is None:
            raise OSError("Choose an input in Windows Sound settings.")
        with microphone_recorder(mic, BLOCK) as stream:
            def read():
                mono = mono_input(stream.record(BLOCK))
                return (np.clip(mono, -1, 1) * 32767).astype("<i2").tobytes()
            yield read
    else:
        # The recorded acceptance path supplies the same mono PCM as the device.
        import time
        with wave.open(str(fixture), "rb") as stream:
            if stream.getparams()[:3] != (1, 2, RATE):
                raise ValueError("Expected a mono 16 kHz PCM WAV.")
            def read():
                time.sleep(BLOCK / RATE)
                return stream.readframes(BLOCK) or bytes(2 * BLOCK)
            yield read


def record(fixture):
    stopped = threading.Event()

    def listen_for_stop():
        if sys.stdin.buffer.readline() == b"stop\n":
            stopped.set()
        else:
            os._exit(0)  # The desktop closed its pipe.

    with input_blocks(fixture) as read:
        with io.BytesIO() as buffer:
            with wave.open(buffer, "wb") as audio:
                audio.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                threading.Thread(target=listen_for_stop, daemon=True).start()
                sys.stdout.buffer.write(b"ready\n")
                sys.stdout.buffer.flush()
                while not stopped.is_set():
                    audio.writeframesraw(read())
            sys.stdout.buffer.write(buffer.getbuffer())
            sys.stdout.buffer.flush()


def launch(fixture=None):
    args = [sys.executable, str(Path(__file__).resolve()), str(os.getpid())]
    if fixture is not None:
        args.append(str(fixture))
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    ready = []
    reader = threading.Thread(target=lambda: ready.append(proc.stdout.readline(32)), daemon=True)
    reader.start()
    reader.join(10)
    if ready != [b"ready\n"]:
        proc.kill()
        reader.join()
        proc.communicate()
        raise RuntimeError("Could not open the microphone. Check Windows Sound settings and run Set up Pip.")
    return proc


if __name__ == "__main__":
    follow_owner(int(sys.argv[1]))
    record(Path(sys.argv[2]) if len(sys.argv) == 3 else None)
