"""Measure the installed local workers with temporary synthetic speech and silent playback."""

import argparse
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import re
import statistics
import struct
import subprocess
import tempfile
import time
import wave


COMMANDS = (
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
)
CONTRASTS = (
    "close the window",
    "I saw pictures of the desktop",
    "do not open downloads",
    "tell me a story",
    "the weather is cold today",
    "how do I open VS Code",
    "what time is it",
    "show my position",
    "a meadow by the river",
    "open the calculator",
)


def normalize(text):
    return " ".join(re.findall(r"[\w']+", text.casefold()))


def describe(values):
    values = sorted(values)
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "median_ms": round(statistics.median(values), 1),
        "p95_ms": round(values[(95 * len(values) + 99) // 100 - 1], 1),
    }


def synthesize_fixture(voice, path, phrase):
    import win32com.client

    stream = win32com.client.Dispatch("SAPI.SpFileStream")
    stream.Format.Type = 18  # SAFT16kHz16BitMono
    stream.Open(str(path), 3, False)
    try:
        voice.AllowAudioOutputFormatChangesOnNextSet = False
        voice.AudioOutputStream = stream
        voice.Speak(phrase)
    finally:
        stream.Close()
    with wave.open(str(path)) as audio:
        if audio.getparams()[:3] != (1, 2, 16000):
            raise ValueError("The voice did not produce 16 kHz mono PCM")
    return path.read_bytes()


@contextmanager
def framed(command, limit, resources=None):
    with (
        subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as child,
        ThreadPoolExecutor(1) as pool,
    ):

        def exchange(data):
            child.stdin.write(struct.pack("<I", len(data)) + data)
            child.stdin.flush()
            (size,) = struct.unpack("<I", child.stdout.read(4))
            if size > limit:
                raise ValueError("Invalid speech response")
            response = child.stdout.read(size)
            if len(response) != size:
                raise EOFError("Speech worker disconnected")
            return response

        try:
            yield lambda wav: pool.submit(exchange, wav).result(timeout=15)
        finally:
            try:
                if resources is not None and child.poll() is None:
                    import win32process

                    times = win32process.GetProcessTimes(child._handle)
                    memory = win32process.GetProcessMemoryInfo(child._handle)
                    resources.update(
                        cpu_s=round((times["UserTime"] + times["KernelTime"]) / 1e7, 2),
                        peak_working_set_mib=round(
                            memory["PeakWorkingSetSize"] / 2**20, 1
                        ),
                    )
            finally:
                child.kill()
                child.wait()


@contextmanager
def recognizer(worker, engine, resources=None):
    if engine == "system":

        def recognize(wav):
            return subprocess.run(
                [worker, "recognize"],
                input=wav,
                capture_output=True,
                timeout=15,
                check=True,
            ).stdout.decode()

        yield recognize
        return
    with framed(
        [worker.with_name("python.exe"), "-I", worker.with_name("command_stt.py")],
        8192,
        resources,
    ) as exchange:
        yield lambda wav: exchange(wav).decode()


def bench(worker, repeats, engine):
    import pythoncom
    import win32com.client

    timings, tts, errors, contrast_errors, voice_names = [], [], [], [], []
    stt_resources, tts_resources = {}, {}
    tested_targets = set(map(normalize, COMMANDS))
    positive = negative = 0
    pythoncom.CoInitialize()
    try:
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        with (
            tempfile.TemporaryDirectory() as tmp,
            recognizer(worker, engine, stt_resources) as recognize,
        ):
            for voice in speaker.GetVoices():
                if not any(
                    int(language, 16) & 0x3FF == 9
                    for language in voice.GetAttribute("Language").split(";")
                    if language
                ):
                    continue
                speaker.Voice = voice
                voice_names.append(voice.GetDescription())
                for i in range(repeats):
                    speaker.Rate = (i % 5) - 2
                    for phrase in (*COMMANDS, *CONTRASTS):
                        wav = synthesize_fixture(
                            speaker, Path(tmp) / "fixture.wav", phrase
                        )
                        start = time.perf_counter()
                        heard = normalize(recognize(wav))
                        timings.append((time.perf_counter() - start) * 1000)
                        if phrase in COMMANDS:
                            positive += 1
                            if heard != normalize(phrase):
                                errors.append({"expected": phrase, "heard": heard})
                        else:
                            negative += 1
                            if heard in tested_targets:
                                contrast_errors.append(
                                    {"expected": phrase, "heard": heard}
                                )
    finally:
        pythoncom.CoUninitialize()
    if not timings:
        raise ValueError("Install a Windows English voice to run this qualification")
    start = time.perf_counter()
    with framed(
        [worker, "serve-replies"], 16 * 1024 * 1024, tts_resources
    ) as synthesize:
        for phrase in COMMANDS:
            data = synthesize(phrase.encode())
            tts.append((time.perf_counter() - start) * 1000)
            with wave.open(io.BytesIO(data)) as audio:
                assert audio.getnframes() > 0
            start = time.perf_counter()
    return {
        "source": "Synthetic WAV to transcript, no application dispatch or microphone",
        "engine": engine,
        "voices": voice_names,
        "recognition_process": stt_resources or None,
        "synthesis_process": tts_resources,
        "first_request_ms": round(timings[0], 1),
        "subsequent_requests": describe(timings[1:]),
        "correct_commands": positive - len(errors),
        "commands": positive,
        "errors": errors,
        "contrast_phrases": negative,
        "contrast_recognized_as_tested_command": contrast_errors,
        "tts_first_wav_ms": round(tts[0], 1),
        "tts_subsequent_wav": describe(tts[1:]),
    }


def reply_onset(worker, pairs=30):
    """Compare both ways of speaking the same session list on one warm worker."""
    first = "1. Codex, Build, Alpha, Needs your input."
    full = (
        "2 matching sessions. " + first
        + " 2. Claude Code, Build, Beta, Needs your input. Say open the first or second one."
    )
    timings = {"full_reply": [], "first_session": []}
    requests = [("full_reply", full), ("first_session", first)]
    with framed([worker, "serve-replies"], 16 * 1024 * 1024) as synthesize:
        synthesize(b"Ready.")
        for index in range(pairs):
            for name, phrase in (requests if index % 2 == 0 else reversed(requests)):
                start = time.perf_counter()
                wav = synthesize(phrase.encode())
                ready_ms = (time.perf_counter() - start) * 1000
                with wave.open(io.BytesIO(wav)) as audio:
                    if audio.getsampwidth() != 2 or audio.getnchannels() != 1:
                        raise ValueError("Expected mono 16-bit synthesized speech")
                    samples = struct.iter_unpack("<h", audio.readframes(audio.getnframes()))
                    first_voiced = next(i for i, (value,) in enumerate(samples) if abs(value) > 104)
                    timings[name].append(ready_ms + first_voiced * 1000 / audio.getframerate())
    return {name: describe(values) for name, values in timings.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path, help="Installed PipSpeech.exe")
    parser.add_argument("--repeats", type=int, default=5, choices=range(1, 11))
    parser.add_argument("--engine", choices=("whisper", "system"), default="whisper")
    parser.add_argument("--reply-onset", action="store_true", help="Compare WAV readiness plus leading silence for a two-session reply")
    args = parser.parse_args()
    result = reply_onset(args.worker.resolve()) if args.reply_onset else bench(args.worker.resolve(), args.repeats, args.engine)
    print(json.dumps(result, indent=2))
