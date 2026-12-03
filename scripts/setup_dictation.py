"""Install and verify the optional English Whisper model used by Pip's short voice turns."""
import msvcrt
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_dictation import DECODER, ENCODER, TOKENS, model_dir
from scripts.setup_local import download


REVISION = "d026532c022fa99fd789d6b32446a1df7b6bfc43"
BASE = "https://huggingface.co/csukuangfj/sherpa-onnx-whisper-tiny.en/resolve/" + REVISION + "/"
ASSETS = {
    ENCODER: (BASE, 12937772, "0ce578b827c94a961aacb8fa14b02f096504b337e5c94be37c36238cbe3e8bc6"),
    DECODER: (BASE, 89853865, "06c0e6ff6348d427e51839219d1c886c18cfdf411e629e33f5e1679bff9c1527"),
    TOKENS: (BASE, 835554, "306cd27f03c1a714eca7108e03d66b7dc042abe8c258b44c199a7ed9838dd930"),
}


def install():
    directory = model_dir()
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("Whisper setup is already running. Try again when it finishes.") from error
        for name in ASSETS:
            download(directory, name, ASSETS)


if __name__ == "__main__":
    install()
    print("English Whisper files verified. Choose Whisper in Pip's dictation menu to use them.")
