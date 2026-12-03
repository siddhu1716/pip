"""Install and verify the optional English Whisper model used by Pip's short voice turns."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_dictation import model_dir
from scripts.whisper_assets import install_at


def install():
    install_at(model_dir())


if __name__ == "__main__":
    install()
    print(
        "English Whisper files verified. Choose Whisper in Pip's dictation menu to use them."
    )
