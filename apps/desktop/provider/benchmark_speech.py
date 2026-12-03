"""Silent, repeatable release-qualification sample. All audio is synthetic and stays in memory."""

import argparse
import io
import json
from pathlib import Path
import statistics
import subprocess
import time
import wave


def call(args, data):
    start = time.perf_counter()
    result = subprocess.run(
        args, input=data, capture_output=True, timeout=15, check=True
    )
    return result.stdout, (time.perf_counter() - start) * 1000


def describe(values):
    values = sorted(values)
    return {
        "n": len(values),
        "median_ms": round(statistics.median(values), 1),
        "p95_ms": round(values[(95 * len(values) + 99) // 100 - 1], 1),
    }


def bench(worker, repeats):
    # Installed SAPI voices produce varied fixtures without touching a microphone or speaker.
    import pythoncom
    import win32com.client
    import tempfile

    pythoncom.CoInitialize()
    speaker = win32com.client.Dispatch("SAPI.SpVoice")
    voices = speaker.GetVoices()
    phrases = [
        "open VS Code",
        "open downloads",
        "check my sessions",
        "show my sessions",
        "which of my coding sessions need me",
        "open documents",
        "open pictures",
        "open desktop",
        "open Visual Studio Code",
        "open that Copilot session",
    ]
    normalize = lambda s: " ".join(s.lower().strip().rstrip(".?!").split())
    timings = []
    tts = []
    errors = []
    voice_names = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.wav"
        try:
            for voice in voices:
                speaker.Voice = voice
                voice_names.append(voice.GetDescription())
                for i in range(repeats):
                    speaker.Rate = (i % 5) - 2
                    for phrase in phrases:
                        stream = win32com.client.Dispatch("SAPI.SpFileStream")
                        stream.Open(str(path), 3, False)
                        speaker.AudioOutputStream = stream
                        speaker.Speak(phrase)
                        stream.Close()
                        data = path.read_bytes()
                        result, ms = call([worker, "recognize"], data)
                        got = normalize(result.decode())
                        if got != normalize(phrase):
                            errors.append({"expected": phrase, "heard": got})
                        timings.append(ms)
        finally:
            del speaker, voices
            pythoncom.CoUninitialize()
    for phrase in phrases:
        data, ms = call([worker, "synthesize"], phrase.encode())
        with wave.open(io.BytesIO(data)) as w:
            assert w.getnframes() > 0
        tts.append(ms)
    return {
        "source": "Synthetic SAPI voices, generated WAV to transcript. No application dispatched.",
        "voices": voice_names,
        "stt": describe(timings),
        "correct_transcripts": len(timings) - len(errors),
        "errors": errors,
        "tts_complete_wav": describe(tts),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("worker")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(bench(args.worker, args.repeats), indent=2))
