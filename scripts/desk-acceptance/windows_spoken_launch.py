"""Verify a synthetic utterance reaches the real, Microsoft-signed VS Code window."""

import json
from pathlib import Path
import sys
import time


FIXTURE = Path(__file__).with_name("fixtures") / "open-vs-code.wav"


def measure_recognition(helpers, evidence):
    import platform

    sys.path.insert(
        0, str(Path(__file__).resolve().parents[2] / "apps/desktop/provider")
    )
    from benchmark_speech import describe, normalize, recognizer

    wav = FIXTURE.read_bytes()
    timings = []
    start = time.perf_counter()
    with recognizer(helpers / "PipSpeech.exe", "whisper") as recognize:
        for _ in range(6):
            transcript = normalize(recognize(wav))
            timings.append((time.perf_counter() - start) * 1000)
            if transcript != "open vs code":
                raise AssertionError(f"Unexpected fixture transcript: {transcript!r}")
            start = time.perf_counter()
    result = {
        "architecture": platform.machine(),
        "fixture": FIXTURE.name,
        "correct": len(timings),
        "first_ms": round(timings[0], 1),
        "warm": describe(timings[1:]),
    }
    (evidence / "windows-installed-speech.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print("Installed speech recognition", result, flush=True)
