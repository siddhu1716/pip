"""Take one local question after the wake detector has released the microphone."""
import argparse
import io
import wave
import sys
from pathlib import Path
import numpy as np
from question_audio import input_blocks
from wake_keyword import RATE, BLOCK, emit, follow_owner
from macos.audio import decode_file


def question():
    chunks = []
    quiet = 0
    started = False
    with input_blocks(None) as read:
        for index in range(15 * RATE // BLOCK):
            raw = read()
            loud = np.sqrt(np.mean(np.frombuffer(raw, dtype="<i2").astype("float32") ** 2)) > 180
            started |= loud
            chunks.append(raw)
            quiet = 0 if loud else quiet + BLOCK
            if started and quiet >= RATE or not started and index * BLOCK >= 5 * RATE:
                break
    if not started:
        return ""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(b"".join(chunks))
    return decode_file(buffer.getvalue())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--owner", type=int, required=True)
    parser.add_argument("--fixture", type=Path)
    args = parser.parse_args()
    follow_owner(args.owner)
    emit("prepared")
    if sys.stdin.readline().strip() == "wake":
        emit("wake")
        try:
            text = decode_file(str(args.fixture)) if args.fixture else question()
            emit("question" if text else "timeout", text)
        except Exception as error:
            emit("error", str(error))
