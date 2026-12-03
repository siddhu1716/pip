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
cp "$repo/crates/pip-core/tests/fixtures/screenshot.png" "$scratch/hinge-detail.png"
python3 - "$scratch" "$app" "$evidence" <<'PY'
import plistlib
import sys
from pathlib import Path

scratch, app, evidence = map(Path, sys.argv[1:])
with (scratch / "Scenario.plist").open("wb") as target:
    plistlib.dump({"app": str(app.resolve()), "source": str(scratch / "hinge-detail.png"),
                   "evidence": str(evidence)}, target)
PY

command -v xcodegen >/dev/null || brew install xcodegen
cd "$scratch"
xcodegen generate
xcodebuild -project DeskAcceptance.xcodeproj -scheme DeskAcceptance -destination 'platform=macOS' \
  -derivedDataPath "$scratch/build" -resultBundlePath "$evidence/Desk.xcresult" \
  -parallel-testing-enabled NO test
test -s "$evidence/macos-desk.png"
