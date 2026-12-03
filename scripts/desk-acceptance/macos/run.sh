#!/bin/bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: bash scripts/desk-acceptance/macos/run.sh <evidence-directory>" >&2
  exit 2
fi
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
app="${PIP_DESK_APP:-/Applications/Pip Desk.app}"
test -f "$app/Contents/Info.plist"
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")" = app.pipcompanion.desk
if [[ -f "$HOME/Library/Application Support/app.pipcompanion.desk/screenshot-library.sqlite3" ]]; then
  echo "Run this test in a fresh macOS account. The current account already has a Pip Desk library." >&2
  exit 1
fi
mkdir -p "$1"
evidence="$(cd "$1" && pwd)"
scratch="$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/pip-desk-ui.XXXXXX")"
cp "$here/project.yml" "$here/DeskUITests.swift" "$scratch/"
cp "$repo/crates/pip-core/tests/fixtures/screenshot.png" "$scratch/hinge drawing.png"
python3 - "$scratch" "$app" "$evidence" "$here/offline.sb" <<'PY'
import errno
import plistlib
import socket
import subprocess
import sys
from pathlib import Path

scratch, app, evidence, policy = map(Path, sys.argv[1:])
# A real listener distinguishes a sandbox denial from a service being offline.
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    check = subprocess.check_output([
        "/usr/bin/sandbox-exec", "-f", str(policy), sys.executable, "-c",
        "import socket,sys; print(socket.socket().connect_ex(('127.0.0.1',int(sys.argv[1]))))",
        str(port)], text=True)
    if int(check.strip()) not in (errno.EACCES, errno.EPERM):
        raise SystemExit("The offline profile did not deny the test connection.")
with (scratch / "Scenario.plist").open("wb") as target:
    plistlib.dump({"app": str(app.resolve()), "source": str(scratch / "hinge drawing.png"),
                   "evidence": str(evidence), "policy": str(policy)}, target)
PY

command -v xcodegen >/dev/null || brew install xcodegen
cd "$scratch"
xcodegen generate
xcodebuild -project DeskAcceptance.xcodeproj -scheme DeskAcceptance -destination 'platform=macOS' \
  -derivedDataPath "$scratch/build" -resultBundlePath "$evidence/Desk.xcresult" \
  -parallel-testing-enabled NO test
test -s "$evidence/macos-desk.png"
