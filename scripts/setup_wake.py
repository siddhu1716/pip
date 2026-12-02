"""Install the pinned English keyword model. The microphone is never opened by setup."""
from contextlib import closing
import msvcrt
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile

from setup_local import data_dir, download

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wake_keyword import FILES, MODEL_DIR

PACKAGE="sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
ARCHIVE=PACKAGE+".tar.bz2"
ASSETS={ARCHIVE:("https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/",
                 17626723,"f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a")}


def install():
    root=data_dir()
    root.mkdir(parents=True,exist_ok=True)
    with (root/"wake-install.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        download(root,ARCHIVE,ASSETS)
        with tarfile.open(root/ARCHIVE,"r:bz2") as tar, tempfile.TemporaryDirectory(dir=root) as stage:
            for name in FILES:
                member=tar.getmember(PACKAGE+"/"+name)
                if not member.isfile():
                    raise ValueError("Unexpected wake model archive.")
                with closing(tar.extractfile(member)) as src,(Path(stage)/name).open("xb") as dest:
                    shutil.copyfileobj(src,dest)
            MODEL_DIR.mkdir(exist_ok=True)
            for name in FILES:
                os.replace(Path(stage)/name,MODEL_DIR/name)
    print("English wake model installed locally.")


if __name__=="__main__":
    install()
