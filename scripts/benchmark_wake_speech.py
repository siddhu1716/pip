"""Measure false wakes on the original LibriSpeech test archives using Pip's file input."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wake_keyword as keyword

ARCHIVES = {
    "test-clean.tar.gz": "32fa31d27d2e1cad72775fee3f4849a9",
    "test-other.tar.gz": "fb5a50374b501bb3bac4815ee91d3135",
}


def digest(path, algorithm):
    with path.open("rb") as source:
        return hashlib.file_digest(source, algorithm).hexdigest()


def transcripts(archive):
    labels = {}
    with tarfile.open(archive, "r|gz") as subset:
        for entry in subset:
            if entry.isfile() and entry.name.endswith(".trans.txt"):
                for line in subset.extractfile(entry).read().decode().splitlines():
                    ident, text = line.split(None, 1)
                    if ident in labels:
                        raise ValueError(f"Repeated transcript {ident}")
                    labels[ident] = bool(re.search(r"\b(?:HEY|HELLO) PIP\b", text))
    return labels


def recordings(archive, labels, completed):
    import soundfile as sf

    with tarfile.open(archive, "r|gz") as subset:
        for entry in subset:
            if not entry.isfile() or not entry.name.endswith(".flac"):
                continue
            ident = Path(entry.name).stem
            if labels[ident] or ident in completed:
                continue
            with sf.SoundFile(io.BytesIO(subset.extractfile(entry).read())) as source:
                if source.samplerate != keyword.RATE or source.channels != 1:
                    raise ValueError(f"Unexpected audio format in {ident}")
                yield ident, source.read(dtype="int16").astype("<i2", copy=False)


def replay(path, temp, timeout):
    with wave.open(str(path), "rb") as source:
        total = source.getnframes()
    current, offset, events = path, 0, []
    model = None
    while offset < total:
        child = subprocess.run(
            [sys.executable, str(ROOT / "wake_keyword.py"), "--wave", str(current)], capture_output=True,
            encoding="utf-8", timeout=timeout, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        decisions = [json.loads(line)["event"] for line in child.stdout.splitlines() if line]
        if decisions == ["ready", "missed"]:
            break
        if decisions != ["ready", "wake"]:
            raise RuntimeError(f"Unexpected detector output: {decisions}")
        if model is None:
            model = keyword.load_model()
        position = keyword.check_file(model, current)
        if position is None or not 0 < round(position * keyword.RATE) <= total - offset:
            raise RuntimeError("Could not reproduce the activation's audio position.")
        offset += round(position * keyword.RATE)
        events.append(offset)
        current = temp / "remaining.wav"
        with wave.open(str(path), "rb") as source, wave.open(str(current), "wb") as dest:
            source.setpos(offset)
            dest.setparams((1, 2, keyword.RATE, 0, "NONE", "not compressed"))
            while frames := source.readframes(1024 * 1024):
                dest.writeframesraw(frames)
    return events


def continuous_replay(archive, labels):
    gap = keyword.RATE // 4
    speech_frames = 0
    ids = set()
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        path = temp / "continuous.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setparams((1, 2, keyword.RATE, 0, "NONE", "not compressed"))
            for ident, pcm in recordings(archive, labels, set()):
                if ids:
                    clip.writeframesraw(bytes(2 * gap))
                if ident in ids:
                    raise ValueError(f"Repeated audio for {ident}")
                ids.add(ident)
                clip.writeframesraw(pcm.tobytes())
                speech_frames += len(pcm)
        if ids != {ident for ident, contains in labels.items() if not contains}:
            raise ValueError("The continuous stream is missing eligible recordings.")
        events = replay(path, temp, 3600)
    total_frames = speech_frames + (len(ids) - 1) * gap
    return {
        "utterances": len(ids), "speech_hours": speech_frames / keyword.RATE / 3600,
        "continuous_hours": total_frames / keyword.RATE / 3600, "inter_recording_gap_ms": 250,
        "activation_frames": events,
    }


def measure(archive, folder, continuous=False):
    checksum = ARCHIVES.get(archive.name)
    if checksum is None or digest(archive, "md5") != checksum:
        raise ValueError("Use an original test-clean.tar.gz or test-other.tar.gz from OpenSLR 12.")
    detector = ROOT / "wake_keyword.py"
    files = [detector, keyword.KEYWORDS, *(keyword.MODEL_DIR / name for name in keyword.FILES)]
    identity = {"archive": archive.name, "md5": checksum, "model": {p.name: digest(p, "sha256") for p in files}}
    labels = transcripts(archive)
    prefix = archive.name.removesuffix(".tar.gz")
    folder.mkdir(parents=True, exist_ok=True)
    if continuous:
        report = {**identity, **continuous_replay(archive, labels)}
        (folder / (prefix + "-continuous.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    progress = folder / (prefix + "-trials.jsonl")
    if progress.exists():
        with progress.open(encoding="utf-8") as source:
            if json.loads(next(source)) != identity:
                raise ValueError("These results belong to a different archive or detector.")
            recorded = [json.loads(line) for line in source]
        results = {row["id"]: row for row in recorded}
        if len(results) != len(recorded) or not results.keys() <= labels.keys():
            raise ValueError("The existing trial list contains duplicate or unknown recordings.")
    else:
        progress.write_text(json.dumps(identity) + "\n", encoding="utf-8")
        results = {}
    with tempfile.TemporaryDirectory() as temp, progress.open("a", encoding="utf-8", buffering=1) as log:
        path = Path(temp) / "utterance.wav"
        for ident, pcm in recordings(archive, labels, results):
            with wave.open(str(path), "wb") as clip:
                clip.setparams((1, 2, keyword.RATE, 0, "NONE", "not compressed"))
                clip.writeframes(pcm.tobytes())
            row = {"id": ident, "frames": len(pcm), "wake_at_frame": replay(path, Path(temp), 90)}
            log.write(json.dumps(row) + "\n")
            results[ident] = row

    if set(results) != {ident for ident, contains in labels.items() if not contains}:
        raise ValueError("The results do not cover every eligible transcript.")
    hours = sum(r["frames"] for r in results.values()) / keyword.RATE / 3600
    activations = sum(len(r["wake_at_frame"]) for r in results.values())
    report = {
        **identity, "hours": hours, "utterances": len(results), "target_transcripts_excluded": sum(labels.values()),
        "false_activations": activations, "per_hour": activations / hours,
        "triggered_utterances": [r for r in results.values() if r["wake_at_frame"]],
    }
    if not activations:
        report["poisson_upper_95_per_hour"] = -math.log(0.05) / hours
    (folder / (prefix + "-report.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="An original test-clean.tar.gz or test-other.tar.gz")
    parser.add_argument("--results", type=Path, required=True, help="Directory for trial logs and results")
    parser.add_argument("--continuous", action="store_true", help="Replay the subset without resetting between recordings")
    args = parser.parse_args()
    print(json.dumps(measure(args.archive, args.results, args.continuous), indent=2))
