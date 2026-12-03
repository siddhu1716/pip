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
python3 - "$scratch" "$app" <<'PY'
import hashlib
import plistlib
import sys
from pathlib import Path

scratch, app = map(Path, sys.argv[1:])
with (scratch / "Scenario.plist").open("wb") as target:
    source = scratch / "hinge drawing.png"
    plistlib.dump({"app": str(app.resolve()), "source": str(source),
                   "digest": hashlib.sha256(source.read_bytes()).hexdigest()}, target)
PY

command -v xcodegen >/dev/null || brew install xcodegen
cd "$scratch"
xcodegen generate
build=(-project DeskAcceptance.xcodeproj -scheme DeskAcceptance -destination 'platform=macOS'
  -derivedDataPath "$scratch/build" -parallel-testing-enabled NO)
xcodebuild "${build[@]}" -resultBundlePath "$evidence/Save.xcresult" \
  -only-testing:DeskUITests/DeskUITests/testSaveAndQuit test

# The test host stays sandboxed. The shell owns the synthetic source file.
mv "$scratch/hinge drawing.png" "$scratch/moved.png"
test ! -e "$scratch/hinge drawing.png"
result="$evidence/Desk.xcresult"
offline_status=0
python3 "$here/hosted_offline.py" xcodebuild "${build[@]}" -resultBundlePath "$result" \
  -only-testing:DeskUITests/DeskUITests/testSearchAndOpenOriginal test-without-building || offline_status=$?
if (( offline_status )); then
  # If the offline environment could not start, preserve the independent
  # installed recovery result and retain the failed offline exit status.
  [[ ! -d "$result" ]] || exit "$offline_status"
  result="$evidence/NormalLaunch.xcresult"
  xcodebuild "${build[@]}" -resultBundlePath "$result" \
    -only-testing:DeskUITests/DeskUITests/testSearchAndOpenOriginal test-without-building
fi

digest=$(/usr/libexec/PlistBuddy -c 'Print :digest' "$scratch/Scenario.plist")
cmp "$scratch/moved.png" "$HOME/Library/Application Support/app.pipcompanion.desk/originals/$digest.png"
xcrun xcresulttool export attachments --path "$result" --output-path "$scratch/attachments"
python3 - "$scratch/attachments" "$evidence/macos-desk.png" <<'PY'
import json
import sys
from pathlib import Path

attachments, output = map(Path, sys.argv[1:])
manifest = json.loads((attachments / "manifest.json").read_text())
captures = [attachments / item["exportedFileName"] for test in manifest for item in test["attachments"]
            if "macos-desk" in item["suggestedHumanReadableName"]]
if len(captures) != 1:
    raise SystemExit(f"Expected one macOS Desk window capture in {manifest}")
capture = captures[0].read_bytes()
if not capture.startswith(b"\x89PNG\r\n\x1a\n"):
    raise SystemExit("The Desk window capture is not a PNG")
output.write_bytes(capture)
PY
exit "$offline_status"
