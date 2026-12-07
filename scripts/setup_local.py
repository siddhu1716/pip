"""Install Pip's pinned Windows llama.cpp server and Qwen vision model in user storage."""

import argparse
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile

if __package__:
    from .model_download import open_asset
else:
    from model_download import open_asset


BUILD = "b12900"
REVISION = "f6d5376be1edb4d416d56da11e5397a961aca8ae"
MODEL = "Qwen3.5-2B-Q4_K_M.gguf"
PROJECTOR = "mmproj-F16.gguf"
ARCHIVE = f"llama-{BUILD}-bin-win-cpu-x64.zip"
RELEASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/"
WEIGHTS = f"https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/{REVISION}/"
ASSETS = {
    ARCHIVE: (
        RELEASE,
        25441198,
        "a42bf47b04636cc41a7bde6f3c8da2ce42435d8d8f5403123dc172aaf64316cc",
    ),
    MODEL: (
        WEIGHTS,
        1280835840,
        "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
    ),
    PROJECTOR: (
        WEIGHTS,
        668227264,
        "7035e9cb8d7c6a9681d07eef9a364783e86ea4cd73faab2eabb4f43a101830c7",
    ),
}
if sys.platform == "darwin":
    ASSETS.pop(ARCHIVE)
    if platform.machine() == "arm64":
        ARCHIVE = f"llama-{BUILD}-bin-macos-arm64.tar.gz"
        ASSETS[ARCHIVE] = (RELEASE, 16989766, "bdd085f886c173251c0b5eb7481581e1bab1a631dcd3a07584c5344cfda8cb5e")
    else:
        ARCHIVE = f"llama-{BUILD}-bin-macos-x64.tar.gz"
        ASSETS[ARCHIVE] = (RELEASE, 12714632, "f8e3f9149e8988cb0ab8daaea4e1f078bbe3da7276c346b62937a30180346806")

ADDRESS = "127.0.0.1"
PORT = 8097
ALIAS = "pip-local"
LOOPBACK = build_opener(ProxyHandler({}))


def data_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Pip/PipInference"
    return Path(os.environ["LOCALAPPDATA"]) / "PipInference"


def lock_setup(file):
    if sys.platform == "darwin":
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        import msvcrt
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)


def sha256(path):
    with path.open("rb") as file:
        return _digest(file)


def _digest(file):
    digest = hashlib.sha256()
    for block in iter(lambda: file.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def download(root, name, assets=ASSETS):
    base, size, expected = assets[name]
    target = root / name
    if (
        target.is_file()
        and target.stat().st_size == size
        and sha256(target) == expected
    ):
        return
    partial = root / (name + ".part")
    for attempt in range(3):
        try:
            offset = partial.stat().st_size if partial.exists() else 0
            if offset > size:
                partial.unlink()
                offset = 0
            if offset < size:
                print(
                    f"Downloading {name} ({offset:,} of {size:,} bytes already present)",
                    flush=True,
                )
                headers = {
                    "User-Agent": "Pip-Desktop-Setup",
                    "Accept-Encoding": "identity",
                }
                if offset:
                    headers["Range"] = f"bytes={offset}-"
                # A fresh redirect matters when resuming a signed asset URL.
                request = Request(
                    base + name + f"?download=1&request={time.time_ns()}",
                    headers=headers,
                )
                with open_asset(request, timeout=90) as response:
                    if response.status == 206:
                        if (
                            response.headers.get("Content-Range")
                            != f"bytes {offset}-{size - 1}/{size}"
                        ):
                            raise ValueError("Unexpected partial download range")
                    elif response.status == 200:
                        offset = 0
                    else:
                        raise ValueError(
                            f"Unexpected download status {response.status}"
                        )
                    with partial.open("ab" if offset else "wb") as out:
                        next_progress = (offset * 10 // size + 1) * 10
                        for block in iter(lambda: response.read(1024 * 1024), b""):
                            out.write(block)
                            offset += len(block)
                            percent = 100 * offset // size
                            if percent >= next_progress:
                                print(f"  {name} {percent}%", flush=True)
                                next_progress = (percent // 10 + 1) * 10
            if partial.stat().st_size != size:
                raise OSError("Incomplete transfer")
            if sha256(partial) != expected:
                partial.unlink()
                raise ValueError(f"SHA-256 mismatch for {name}")
            partial.replace(target)
            return
        except (OSError, ValueError, HTTPError, URLError, IncompleteRead) as error:
            if attempt == 2:
                raise RuntimeError(
                    f"{name}: {error}. Run setup again to retry."
                ) from error
            time.sleep(attempt + 1)


def executable(root):
    return next((root / BUILD).rglob("llama-server" if sys.platform == "darwin" else "llama-server.exe"), None)


def installed(root):
    try:
        marks = json.loads((root / "installation.json").read_text(encoding="utf-8"))
        return marks == file_marks(root) and executable(root) is not None
    except (OSError, ValueError):
        return False


def file_marks(root):
    return {
        name: [
            ASSETS[name][2],
            (root / name).stat().st_size,
            (root / name).stat().st_mtime_ns,
        ]
        for name in ASSETS
    }


def install(root):
    for name in ASSETS:
        download(root, name)
    if sys.platform == "darwin":
        with tarfile.open(root / ARCHIVE) as archive:
            archive.extractall(root / BUILD, filter="data")
    else:
        with ZipFile(root / ARCHIVE) as archive:
            # A running Windows server locks its executable and DLLs. Leave matching
            # files in place during verification and restore only changed entries.
            for entry in archive.infolist():
                target = root / BUILD / entry.filename
                if target.is_file() and target.stat().st_size == entry.file_size:
                    with archive.open(entry) as source:
                        if sha256(target) == _digest(source):
                            continue
                archive.extract(entry, root / BUILD)
    if not executable(root):
        raise RuntimeError(
            "The verified binary archive does not contain llama-server.exe"
        )
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=root, delete=False
    ) as file:
        json.dump(file_marks(root), file)
    Path(file.name).replace(root / "installation.json")
    print("Verified llama.cpp and both Qwen model files.")


def serving():
    try:
        with LOOPBACK.open(f"http://{ADDRESS}:{PORT}/health", timeout=2) as health:
            if json.load(health).get("status") != "ok":
                return False
        with LOOPBACK.open(f"http://{ADDRESS}:{PORT}/v1/models", timeout=2) as response:
            return any(item["id"] == ALIAS for item in json.load(response)["data"])
    except (OSError, ValueError, KeyError):
        return False


def server_args(root):
    # The default kernels in this CPU build emitted repeated tokens with these
    # weights on an i5-1345U. This configuration passed text and visual prompts.
    args = [
        str(executable(root)),
        "--model",
        str(root / MODEL),
        "--mmproj",
        str(root / PROJECTOR),
        "--alias",
        ALIAS,
        "--host",
        ADDRESS,
        "--port",
        str(PORT),
        "--ctx-size",
        "8192",
        "--parallel",
        "1",
        "--threads",
        str(min(6, os.cpu_count() or 1)),
        "--n-gpu-layers",
        "99" if sys.platform == "darwin" else "0",
        "--no-repack",
        "--flash-attn",
        "off",
        "--reasoning",
        "off",
        "--no-webui",
        "--offline",
        "--log-disable",
    ]
    if sys.platform == "darwin":
        args.append("--no-warmup")
    return args


def start(root):
    if serving():
        print(f"Pip's local model is ready at http://{ADDRESS}:{PORT}/v1")
        return
    with socket.socket() as probe:
        if probe.connect_ex((ADDRESS, PORT)) == 0:
            raise RuntimeError(
                f"Port {PORT} is already in use. Check the process using that port."
            )
    args = server_args(root)
    with (root / "server-startup.log").open("wb") as log:
        proc = subprocess.Popen(
            args,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    # The first Metal launch on Apple silicon compiles kernels before opening the port.
    for _ in range(600 if sys.platform == "darwin" else 120):
        if serving():
            print(f"Ready at http://{ADDRESS}:{PORT}/v1 (PID {proc.pid}).")
            return
        if proc.poll() is not None:
            raise RuntimeError(
                f"llama.cpp exited ({proc.returncode}). See {root / 'server-startup.log'}."
            )
        time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("Local model startup timed out.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--start",
        action="store_true",
        help="install if needed and start local inference",
    )
    mode.add_argument(
        "--start-installed",
        action="store_true",
        help="start an installed model without any download",
    )
    mode.add_argument(
        "--verify",
        action="store_true",
        help="recheck hashes and restore the executable",
    )
    mode.add_argument(
        "--command",
        action="store_true",
        help="print the server command of the installed model as JSON, without starting it",
    )
    args = parser.parse_args()
    if sys.platform != "darwin" and (os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64")):
        parser.error("This pinned build supports 64-bit Intel/AMD Windows.")

    root = data_dir()
    if args.command:
        # Pip Desk runs the server itself so it can stop it when the Desk quits.
        if not installed(root):
            raise RuntimeError("Install the model first with python scripts/setup_local.py --start")
        print(json.dumps(server_args(root)))
        return
    root.mkdir(parents=True, exist_ok=True)
    # Serialize installers and startups without recording user inputs.
    with (root / "setup.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            lock_setup(lock)
        except OSError:
            raise RuntimeError(
                "Another Pip setup is running. Try again after it finishes."
            ) from None
        if not installed(root) or args.verify:
            if args.start_installed:
                raise RuntimeError(
                    "Install the model first with python scripts/setup_local.py --start"
                )
            install(root)
        if args.start or args.start_installed:
            start(root)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
