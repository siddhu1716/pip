"""Time the desktop question prompt using labelled WAVs at their original playback speed."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qualify_wake import read_manifest
import wake_keyword
import wake_voice


def feed(wav, timing, owner):
    wake_keyword.follow_owner(owner)
    model = wake_keyword.load_model()
    read = wave.Wave_read.readframes
    start = None

    def realtime(source, frames):
        nonlocal start
        if start is None:
            start = time.perf_counter()
        pcm = read(source, frames)
        delay = start + source.tell() / source.getframerate() - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        return pcm

    wake_keyword.emit("ready")
    with patch.object(wave.Wave_read, "readframes", realtime):
        position = wake_keyword.check_file(model, wav)
    decided = time.perf_counter()
    timing.write_text(json.dumps([start, position, decided]), encoding="utf-8")
    wake_keyword.emit("wake" if position is not None else "missed")


def run(manifest, output, limit):
    import buddy

    samples = [r for r in read_manifest(manifest) if r["expected"] == "wake"]
    if limit is not None:
        if limit < 1:
            raise ValueError("Choose a positive trial count.")
        samples = samples[:limit]
    if not samples or not wake_keyword.installed():
        raise ValueError("Provide labelled wake phrases and install the local English wake pack.")
    question = ROOT / "tests" / "fixtures" / "wake" / "question.wav"
    launch = wake_voice.launch
    with tempfile.TemporaryDirectory() as temp, output.open("x", encoding="utf-8", buffering=1) as log:
        home = Path(temp)
        clock_file = home / "decision.json"

        def launch_file(args, *positional, **keywords):
            if len(args) > 1 and Path(args[1]) == ROOT / "wake_keyword.py" and "--wave" in args:
                wav = args[args.index("--wave") + 1]
                args = [sys.executable, str(Path(__file__).resolve()), "feed", wav, str(clock_file), str(os.getpid())]
            elif "-QuestionWave" not in args or "-QuestionOnSignal" not in args:
                raise RuntimeError("The prompt benchmark requires file input for both workers.")
            return launch(args, *positional, **keywords)

        with patch.dict(os.environ, DESKBUDDY_DATA_DIR=str(home / "profile")), patch.object(
            wake_voice, "launch", launch_file
        ), patch.object(buddy, "speak", lambda *args: None):
            app = buddy.App(tk.Tk(), home / "profile")
            observed = {}
            handle_event = app.wake_event

            def visible():
                panel = app.mini.panel if app.mini else None
                if panel and panel.winfo_ismapped() and app.pocket_message.get().startswith("I’m listening."):
                    observed.setdefault("visible", time.perf_counter())

            def wake_event(generation, event):
                if generation == app.wake.generation:
                    if event[0] == "wake":
                        handle_event(generation, event)
                        app.wake_enabled.set(False)
                        app.root.after_idle(visible)
                        return
                    if event[0] == "missed":
                        observed["missed"] = True
                        app.wake_enabled.set(False)
                    if event[0] == "error" and "missed" not in observed:
                        observed["error"] = event[1]
                handle_event(generation, event)

            app.wake_event = wake_event
            try:
                for sample in samples:
                    observed.clear()
                    clock_file.unlink(missing_ok=True)
                    if app.mini and app.mini.panel:
                        app.mini.panel.dismiss()
                    app.wake_enabled.set(True)
                    app.wake.start(wake_wave=sample["path"], question_wave=question)
                    until = time.monotonic() + sample["duration"] + 20
                    while not observed and time.monotonic() < until:
                        app.root.update()
                        time.sleep(.003)
                    app.wake_enabled.set(False)
                    app.pause_wake()
                    if not observed or "error" in observed:
                        raise RuntimeError(f"Desktop trial {sample['id']} failed: {observed}")
                    start, position, decided = json.loads(clock_file.read_text(encoding="utf-8"))
                    row = {"id": sample["id"], "phrase": sample.get("text", ""), "detected": position is not None}
                    if position is not None:
                        row.update(
                            lookahead_ms=round((position - sample["end"]) * 1000, 2),
                            visible_ms=round((observed["visible"] - start - sample["end"]) * 1000, 2),
                            handoff_ms=round((observed["visible"] - decided) * 1000, 2),
                        )
                    log.write(json.dumps(row) + "\n")
            finally:
                app.wake_enabled.set(False)
                app.pause_wake()
                app.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    measurement = commands.add_parser("run", help="Show Sprout and replay positive test phrases from a manifest")
    measurement.add_argument("manifest", type=Path)
    measurement.add_argument("--output", type=Path, required=True, help="New JSONL file for per-phrase timings")
    measurement.add_argument("--limit", type=int)
    worker = commands.add_parser("feed", help=argparse.SUPPRESS)
    worker.add_argument("wave", type=Path)
    worker.add_argument("timing", type=Path)
    worker.add_argument("owner", type=int)
    args = parser.parse_args()
    if args.command == "feed":
        feed(args.wave, args.timing, args.owner)
    else:
        run(args.manifest.resolve(), args.output, args.limit)
