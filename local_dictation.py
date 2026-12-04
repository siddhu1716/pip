"""Optional offline Whisper recognizer for short English push-to-talk recordings."""
from io import BytesIO
import os
from pathlib import Path
from desktop_paths import data_root
import subprocess
import sys
import wave


RATE = 16000
MAX_SECONDS = 30
from scripts.whisper_assets import DECODER, ENCODER, TOKENS


def model_dir():
    return data_root() / "PipInference" / "whisper-tiny-en-d026532"


def installed():
    return all((model_dir() / name).is_file() for name in (ENCODER, DECODER, TOKENS))


def short_pcm(source):
    """Leave other formats and longer recordings to the existing Windows recognizer."""
    try:
        with wave.open(BytesIO(source) if isinstance(source, bytes) else str(source), "rb") as recording:
            frames = recording.getnframes()
            if (recording.getparams()[:3] != (1, 2, RATE)
                    or not 0 < frames <= MAX_SECONDS * RATE):
                return None
            pcm = recording.readframes(frames)
            return pcm if len(pcm) == 2 * frames else None
    except (OSError, EOFError, wave.Error):
        return None


def recognize(pcm, cancellation):
    """Use a killable worker so a stopped question cannot outlive its desktop turn."""
    args = [sys.executable, str(Path(__file__).resolve())]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as worker:
        with cancellation.track(worker):
            try:
                response, _ = worker.communicate(pcm, timeout=45)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.communicate()
                raise
    if cancellation.cancelled:
        return ""
    if worker.returncode:
        raise RuntimeError("Local Whisper could not transcribe the question.")
    return response.decode("utf-8").strip()


def recognizer(cpu_config=None):
    import sherpa_onnx

    folder = model_dir()
    return sherpa_onnx.OfflineRecognizer.from_whisper(
        encoder=str(folder / ENCODER), decoder=str(folder / DECODER), tokens=str(folder / TOKENS),
        language="en", task="transcribe", num_threads=min(3, os.cpu_count() or 1),
        provider=f"cpu:{cpu_config}" if cpu_config is not None else "cpu",
    )


def decode(pcm):
    import numpy as np

    samples = np.frombuffer(pcm, dtype="<i2")
    if not len(samples) or samples.max() == samples.min():
        return ""  # Autoregressive models can produce text for digital silence.
    model = recognizer()
    stream = model.create_stream()
    stream.accept_waveform(RATE, samples.astype("float32") / 32768.0)
    model.decode_stream(stream)
    return stream.result.text.strip()


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(MAX_SECONDS * RATE * 2 + 1)
    if len(raw) > MAX_SECONDS * RATE * 2 or len(raw) % 2:
        sys.exit(2)
    sys.stdout.buffer.write(decode(raw).encode("utf-8"))
