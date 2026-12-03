"""Install and verify the optional English Whisper model used by Pip's short voice turns."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_dictation import model_dir
from scripts.setup_local import download, lock_setup


from scripts.whisper_assets import ASSETS


def install():
    directory = model_dir()
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            lock_setup(lock)
        except OSError as error:
            raise RuntimeError("Whisper setup is already running. Try again when it finishes.") from error
        for name in ASSETS:
            download(directory, name, ASSETS)


if __name__ == "__main__":
    install()
    print("English Whisper files verified. Choose Whisper in Pip's dictation menu to use them.")
