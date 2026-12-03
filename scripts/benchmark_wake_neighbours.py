"""Replay two wake phrases and similar names with the installed Windows English voices."""
import argparse
import csv
from pathlib import Path
import sys
import tempfile
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wake_keyword import MODES, RATE, STANDARD, check_file, load_model
from make_wake_trials import WAKE, synthesize


NEIGHBOURS = (
    "hey Pippa", "hello Pippin", "hey pipsqueak", "hello people", "hello Piper",
    "hey Piper", "hey pickle", "hello picnic", "hey pipette", "hello pips",
    "hey peep", "hello pit", "hello Pippa", "hey Pippin", "hello pipsqueak",
    "hey people", "hello pipette", "hey pips", "hey pipedream", "hello pixel",
    "hey pimple", "hello peeps", "hey pit stop", "hello pickles",
)


def run(output, wake_filter=STANDARD):
    settings = [(phrase, voice, rate) for phrase in (*WAKE, *NEIGHBOURS)
                for voice in (0, 1) for rate in (-2, 0, 2)]
    model = load_model(wake_filter)
    with tempfile.TemporaryDirectory() as folder, output.open("x", encoding="utf-8", newline="") as log:
        scratch = Path(folder)
        voices, samples = synthesize(settings, scratch)
        if len(voices) < 2:
            raise ValueError("This benchmark needs two English Windows voices.")
        results = csv.DictWriter(log, fieldnames=("phrase", "voice", "rate", "expected", "detected"))
        results.writeheader()
        clip = scratch / "trial.wav"
        for phrase, voice, rate in settings:
            pcm = np.clip(samples[phrase, voice, rate], -32768, 32767).astype("<i2")
            with wave.open(str(clip), "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                wav.writeframes(bytes(12800) + pcm.tobytes() + bytes(38400))
            results.writerow(dict(phrase=phrase, voice=voices[voice], rate=rate,
                                  expected=int(phrase in WAKE), detected=int(check_file(model, clip, wake_filter) is not None)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--wake-filter", choices=MODES, default=STANDARD)
    args = parser.parse_args()
    run(args.output, args.wake_filter)
