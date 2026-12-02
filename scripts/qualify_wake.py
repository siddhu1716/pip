"""Play labelled WAV trials to the default microphone through the room, keeping aggregate evidence only."""
import argparse
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import queue
import subprocess
import threading
import time
import wave
import winsound


def trial(path, positive, wake_end):
    with wave.open(str(path), "rb") as src:
        duration = src.getnframes() / src.getframerate()
    if duration <= 0 or (positive and not 0 < wake_end <= duration):
        raise ValueError(f"Invalid clip duration or phrase end for {path.name}")
    script = Path(__file__).resolve().parents[1] / "wake_listener.ps1"
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                             "Bypass", "-File", str(script)], stdout=subprocess.PIPE, encoding="utf-8",
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    events = queue.Queue()
    def reader():
        with proc.stdout as output:
            for line in output:
                events.put((time.monotonic(), json.loads(line)["event"]))
    threading.Thread(target=reader, daemon=True).start()
    try:
        if events.get(timeout=20)[1] != "ready":
            raise RuntimeError("Windows wake recognizer did not open the microphone.")
        start = time.monotonic()
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        try:
            stamp, kind = events.get(timeout=duration + 2)
        except queue.Empty:
            return False, duration, None
        if kind != "wake":
            raise RuntimeError("Windows wake recognizer stopped during this trial.")
        elapsed = stamp-start
        return True, min(elapsed, duration), 1000 * (elapsed-wake_end) if positive else None
    finally:
        winsound.PlaySound(None, 0)
        if proc.poll() is None:
            proc.terminate()
        proc.wait()


def summarize(rows):
    positives = [r for r in rows if r["positive"]]
    negatives = [r for r in rows if not r["positive"]]
    latencies = sorted(r["latency_ms"] for r in positives if r["latency_ms"] is not None)
    exposure = sum(r["exposure_s"] for r in negatives)
    return {"positive_trials": len(positives), "negative_trials": len(negatives),
            "microphones": sorted({r["mic"] for r in rows}),
            "true_detection_rate": sum(r["detected"] for r in positives)/len(positives) if positives else None,
            "negative_hours": exposure/3600,
            "false_wakes_per_hour": 3600*sum(r["detected"] for r in negatives)/exposure if exposure else None,
            "p95_trigger_ms_from_end": latencies[math.ceil(.95*len(latencies))-1] if latencies else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="CSV columns: id,file,expected,wake_end_ms. expected is wake or noise.")
    parser.add_argument("--mic", required=True, help="Name of the physical default microphone selected in Windows")
    parser.add_argument("--results", type=Path, required=True, help="Local JSON-lines file. Completed (mic,id) trials resume.")
    args = parser.parse_args()
    rows = [json.loads(s) for s in args.results.read_text().splitlines()] if args.results.exists() else []
    seen = {(r["mic"],r["id"]) for r in rows}
    with args.manifest.open(encoding="utf-8-sig",newline="") as manifest, args.results.open("a", encoding="utf8") as output:
        for item in csv.DictReader(manifest):
            key = (args.mic, item["id"])
            if key in seen:
                continue
            if not item["id"] or item["expected"] not in ("wake","noise"):
                raise ValueError("Each trial needs an ID and an expected label.")
            positive = item["expected"] == "wake"
            detected, exposure, latency = trial(args.manifest.parent/item["file"], positive, float(item["wake_end_ms"] or 0)/1000)
            row = dict(mic=args.mic, id=item["id"], positive=positive, detected=detected, exposure_s=exposure,
                      latency_ms=latency, tested_at=datetime.now(timezone.utc).isoformat())
            output.write(json.dumps(row)+"\n"); output.flush()
            rows.append(row); seen.add(key)
    print(json.dumps(summarize(rows),indent=2))
