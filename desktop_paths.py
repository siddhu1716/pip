"""Platform paths and the system document opener."""
import os
from pathlib import Path
import subprocess
import sys


def data_root():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Pip"
    return Path(os.getenv("LOCALAPPDATA", Path.home() / ".local/share"))


def open_item(path):
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", str(path)])
    else:
        os.startfile(path)
