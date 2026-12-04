"""Peer for the opt-in Rust reopen test. Only the temporary editor profile is read."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop/provider"))
from reader import editor


def verify(root, executable):
    workspace = root / "Pip QA #1"
    workspace.mkdir()
    profile = root / "profile"
    user = profile / "User"
    user.mkdir(parents=True)
    (user / "settings.json").write_text(json.dumps({
        "telemetry.telemetryLevel": "off", "update.mode": "none",
        "extensions.autoUpdate": False, "extensions.autoCheckUpdates": False,
        "workbench.startupEditor": "none",
        "security.promptForLocalFileProtocolHandling": False,
    }))
    extension = root / "extension"
    extension.mkdir()
    shutil.copy(Path(__file__).with_name("editor_history.cjs"), extension)
    (extension / "package.json").write_text(json.dumps({
        "name": "pip-history-test", "publisher": "pip", "version": "0.0.1",
        "engines": {"vscode": "^1.100.0"}, "activationEvents": ["onStartupFinished"],
        "main": "./editor_history.cjs",
    }))

    def run(stage, *args):
        (root / "stage").write_text(stage)
        with (root / "editor.log").open("ab") as log:
            subprocess.run([
                executable, "--user-data-dir", profile, "--extensions-dir", root / "extensions",
                "--extensionDevelopmentPath=" + str(extension), "--disable-telemetry",
                "--skip-welcome", "--skip-release-notes", "--disable-workspace-trust", *args,
            ], stdout=log, stderr=log, check=True, timeout=100)
        if (root / "error").exists():
            raise AssertionError((root / "error").read_text())
        if not (root / (stage + ".ok")).exists():
            raise AssertionError(f"VS Code did not complete {stage}")

    markers = ["pip-qa-" + uuid4().hex for _ in range(2)]
    (root / "markers.json").write_text(json.dumps(markers))
    run("seed", workspace)
    rows, _ = editor(user)
    for i, marker in enumerate(markers):
        matches = [r for r in rows if marker[:24] in r["title"]]
        if len(matches) != 1:
            raise AssertionError("The editor-created session was missing or duplicated")
        row = matches[0]
        if Path(row["project"]) != workspace or row["status"] != "turnFinished":
            raise AssertionError("Incorrect workspace or completion status")
        # The Rust caller builds the same URL as the Desk's Open session button.
        print(row["id"], row["project"], sep="\t", flush=True)
        url = sys.stdin.readline().strip()
        if not url.startswith("vscode://file/"):
            raise AssertionError("Expected a local VS Code workspace link")
        run(str(i), "--open-url", "--", url)


if __name__ == "__main__":
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Microsoft VS Code/Code.exe",
    ]
    exe = next((p for p in candidates if p.is_file()), None)
    if exe is None:
        sys.exit("Install VS Code to run the editor reopen check.")
    with TemporaryDirectory(prefix="pip-editor-history-", ignore_cleanup_errors=True) as tmp:
        verify(Path(tmp), exe)
