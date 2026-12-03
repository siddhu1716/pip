"""Offline framed speech worker. The 30-second idle limit releases the model."""

from array import array
import hashlib
import io
import os
from pathlib import Path
import struct
import sys
import threading
import wave


def load_model():
    import sherpa_onnx
    from whisper_assets import ENCODER, DECODER, TOKENS, ASSETS

    files = (
        Path(os.environ["LOCALAPPDATA"]) / "PipInference" / "whisper-tiny-en-d026532"
    )
    for name, (_, size, digest) in ASSETS.items():
        path = files / name
        if path.stat().st_size != size:
            raise ValueError("Invalid model")
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Invalid model")
    return sherpa_onnx.OfflineRecognizer.from_whisper(
        encoder=str(files / ENCODER),
        decoder=str(files / DECODER),
        tokens=str(files / TOKENS),
        language="en",
        task="transcribe",
        num_threads=min(3, os.cpu_count() or 1),
        provider=f"cpu:{Path(__file__).resolve().with_name('whisper-cpu.conf')}",
    )


PHRASES = (
    "open vs code",
    "open visual studio code",
    "open downloads",
    "open desktop",
    "open documents",
    "open pictures",
    "check my sessions",
    "show my sessions",
    "which of my coding sessions need me",
    "open that copilot session",
    "is claude done with pip",
)


def clean_command(text):
    import re

    text = re.sub(r"\bv\.?\s+s\.?\s+code\b", "VS Code", text, flags=re.IGNORECASE)
    tokens = list(re.finditer(r"[\w'+#&-]+(?:\.[\w'+#&-]+)*", text))
    words = [token.group().casefold() for token in tokens]
    # Tiny Whisper sometimes repeats a short phrase through its token limit. Only
    # collapse exact repetitions (including a clipped final repeat) of one supported command.
    for phrase in PHRASES:
        target = phrase.split()
        if len(words) > len(target) and all(
            w == target[i % len(target)] for i, w in enumerate(words)
        ):
            return phrase
    # Preserve punctuation in unfamiliar names (Notepad++ and Notepad are
    # different apps). Require two complete copies before removing a repeat.
    if words and words[0] in {"open", "start", "launch"}:
        repeat = next(
            (i for i in range(2, min(15, len(words))) if words[i] == words[0]), 0
        )
        if (
            repeat
            and len(words) >= 2 * repeat
            and all(word == words[i % repeat] for i, word in enumerate(words))
        ):
            return text[: tokens[repeat].start()].strip().rstrip(".,!?").rstrip()
    return text.strip()


def recognize(model, wav):
    with wave.open(io.BytesIO(wav)) as stream:
        if stream.getparams()[:3] != (1, 2, 16000) or stream.getnframes() > 480000:
            raise ValueError("Invalid WAV")
        pcm = array("h", stream.readframes(stream.getnframes()))
    if not pcm or max(pcm) == min(pcm):
        return ""
    samples = array("f", (x / 32768.0 for x in pcm))
    del pcm
    s = model.create_stream()
    s.accept_waveform(16000, samples)
    model.decode_stream(s)
    return clean_command(s.result.text)


def serve():
    model = None
    while True:
        idle = threading.Timer(30, lambda: os._exit(0))
        idle.daemon = True
        idle.start()
        size = sys.stdin.buffer.read(4)
        idle.cancel()
        if not size:
            return
        n = struct.unpack("<I", size)[0]
        if n != 0 and not 44 <= n <= 1000044:
            raise ValueError()
        data = sys.stdin.buffer.read(n)
        if len(data) != n:
            return
        if model is None:
            model = load_model()
        # A zero-length frame prepares the verified local model during an
        # explicit push-to-talk recording. It carries no audio.
        result = recognize(model, data).encode("utf-8") if data else b""
        del data
        sys.stdout.buffer.write(struct.pack("<I", len(result)) + result)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        from whisper_assets import install_at

        install_at(
            Path(os.environ["LOCALAPPDATA"])
            / "PipInference"
            / "whisper-tiny-en-d026532"
        )
    else:
        serve()
