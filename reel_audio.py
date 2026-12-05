"""Read up to 90 seconds of an explicitly shared clip using the local English speech pack."""

from array import array
from pathlib import Path
import shutil
import subprocess
import sys


def ffmpeg_binary():
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        return None


def transcript(path):
    from local_dictation import RATE, installed, recognizer

    if not installed():
        return ""
    ffmpeg = ffmpeg_binary()
    if not ffmpeg:
        return ""
    result = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(path),
            "-map",
            "0:a:0?",
            "-vn",
            "-t",
            "90",
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-f",
            "s16le",
            "pipe:1",
        ],
        capture_output=True,
        timeout=45,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode or not result.stdout:
        return ""
    pcm = array("h")
    pcm.frombytes(result.stdout[: 90 * RATE * 2])
    if sys.byteorder != "little":
        pcm.byteswap()
    model, parts = None, []
    for offset in range(0, len(pcm), 30 * RATE):
        segment = pcm[offset : offset + 30 * RATE]
        if max(segment) == min(segment):
            continue
        if model is None:
            config = Path(__file__).resolve().with_name("whisper-cpu.conf")
            if not config.exists():
                config = config.parent / "apps/desktop/provider/whisper-cpu.conf"
            model = recognizer(config)
        stream = model.create_stream()
        stream.accept_waveform(RATE, array("f", (v / 32768 for v in segment)))
        model.decode_stream(stream)
        if text := stream.result.text.strip():
            parts.append(text)
    return " ".join(parts)
