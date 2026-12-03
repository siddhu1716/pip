"""Pip's offline US-English voice. Desktop and wearable share the same rendering path."""

import hashlib
import json
import os
from pathlib import Path
from desktop_paths import data_root
import shutil
import tempfile
import threading
from scripts.model_download import open_asset
import wave

NAME = "en_US-ljspeech-medium.onnx"
REV = "4564f994a916fb1ff316c1024ecabd80283247ab"
BASE = f"https://huggingface.co/rhasspy/piper-voices/resolve/{REV}/en/en_US/ljspeech/medium/"
HASHES = {
    NAME: "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22",
    NAME + ".json": "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860",
}
_lock = threading.Lock()
_voice = None


def voice_dir():
    return data_root() / "PipInference" / "voice"


def install():
    target = voice_dir()
    target.mkdir(parents=True, exist_ok=True)
    for name, digest in HASHES.items():
        path = target / name
        if path.exists():
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == digest:
                    continue
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=target, delete=False) as out:
                temp = Path(out.name)
                with open_asset(BASE + name, timeout=90) as response:
                    shutil.copyfileobj(response, out)
            with temp.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError(
                        "Voice download checksum did not match. Run setup again."
                    )
            temp.replace(path)
        finally:
            if temp:
                temp.unlink(missing_ok=True)


def load_voice():
    """Load on a worker so a first spoken request can reuse the ONNX session."""
    global _voice
    path = voice_dir() / NAME
    if not path.is_file() or not (path.parent / (NAME + ".json")).is_file():
        return False
    with _lock:
        if _voice is None:
            try:
                from piper import PiperVoice
                from piper.config import PiperConfig
                from onnxruntime import InferenceSession, SessionOptions

                options = SessionOptions()
                options.intra_op_num_threads = min(3, os.cpu_count() or 1)
                options.inter_op_num_threads = 1
                options.add_session_config_entry("session.intra_op.allow_spinning", "0")
                config = json.loads(
                    path.with_suffix(".onnx.json").read_text(encoding="utf-8")
                )
                session = InferenceSession(
                    str(path), sess_options=options, providers=["CPUExecutionProvider"]
                )
                _voice = PiperVoice(session=session, config=PiperConfig.from_dict(config))
            except Exception:
                # Native ONNX errors have no common public exception type. Windows
                # can still speak, and a repaired model can load on the next call.
                return False
        return _voice


def render(text, destination):
    voice = load_voice()
    if not voice:
        return False
    with _lock, open(destination, "wb") as output:
        try:
            from piper import SynthesisConfig

            with wave.open(output, "wb") as wav:
                voice.synthesize_wav(
                    text, wav, syn_config=SynthesisConfig(length_scale=1.04, volume=0.93)
                )
                return wav.getnframes() > 0
        except Exception:
            # The caller replaces any partial WAV using the system synthesizer.
            return False


if __name__ == "__main__":
    install()
    print("Pip's offline voice is installed.")
