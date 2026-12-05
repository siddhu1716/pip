"""Build an isolated CPython reader using the installed, pinned provider dependencies."""

import importlib.metadata as md
from pathlib import Path
import shutil
import sys
import zipfile
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name


def bundle(dest):
    base = Path(sys.base_prefix)
    version = f"python{sys.version_info.major}{sys.version_info.minor}"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("python.exe", "python3.dll", version + ".dll", "LICENSE.txt"):
        shutil.copy2(base / name, dest / name)
    for lib in base.glob("vcruntime*.dll"):
        shutil.copy2(lib, dest / lib.name)
    dlls = dest / "DLLs"
    dlls.mkdir(exist_ok=True)
    for lib in (base / "DLLs").iterdir():
        if lib.suffix.lower() in (".dll", ".pyd") and not lib.name.startswith(
            ("_test", "_tkinter", "tk", "tcl")
        ):
            shutil.copy2(lib, dlls / lib.name)
    stdlib = base / "Lib"
    omit = {
        "site-packages",
        "__pycache__",
        "test",
        "tests",
        "idlelib",
        "tkinter",
        "ensurepip",
        "venv",
        "turtledemo",
    }
    with zipfile.ZipFile(
        dest / (version + ".zip"), "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for p in stdlib.rglob("*.py"):
            rel = p.relative_to(stdlib)
            if not any(part in omit for part in rel.parts):
                archive.write(p, rel.as_posix())
    # Copy wheel records, including their licenses and data. The Claude executable
    # bundled for starting agents is unnecessary for the SDK's local list API.
    packages = dest / "packages"
    pending = [(name, "") for name in ("claude-agent-sdk", "PyYAML", "sherpa-onnx", "cryptography")]
    seen = set()
    copied = set()
    while pending:
        requested, extra = pending.pop()
        name = canonicalize_name(requested)
        if (name, extra) in seen:
            continue
        dist = md.distribution(name)
        seen.add((name, extra))
        for requirement in dist.requires or []:
            dep = Requirement(requirement)
            if dep.marker is None or dep.marker.evaluate({"extra": extra}):
                pending.append((dep.name, ""))
                pending.extend((dep.name, e) for e in dep.extras)
        if name in copied:
            continue
        copied.add(name)
        for rel in dist.files or []:
            if rel.is_absolute() or any(
                part in ("..", "__pycache__", "_bundled") for part in rel.parts
            ):
                continue
            source = Path(dist.locate_file(rel))
            if not source.is_file() or source.suffix == ".pyc":
                continue
            target = packages / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    for dll in (packages / "pywin32_system32").glob("*.dll"):
        shutil.copy2(dll, dest / dll.name)
    (dest / (version + "._pth")).write_text(
        f"{version}.zip\nDLLs\npackages\npackages/win32\npackages/win32/lib\n.\n",
        encoding="ascii",
    )
    shutil.copy2(Path(__file__).with_name("reader.py"), dest / "reader.py")
    shutil.copy2(
        Path(__file__).with_name("session_hooks.py"), dest / "session_hooks.py"
    )
    for name in ("command_stt.py", "whisper-cpu.conf"):
        shutil.copy2(Path(__file__).with_name(name), dest / name)
    for script in ("whisper_assets.py", "setup_local.py", "model_download.py"):
        shutil.copy2(
            Path(__file__).resolve().parents[3] / "scripts" / script, dest / script
        )


if __name__ == "__main__":
    bundle(Path(sys.argv[1]))
