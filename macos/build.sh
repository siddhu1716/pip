#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
out=${1:?Pass an empty output directory with an absolute path}
case "$out" in /*) ;; *) echo "Use an absolute output directory." >&2; exit 1 ;; esac
mkdir -p "$out"
if [ -e "$out/Pip.app" ]; then echo "Choose a fresh build folder." >&2; exit 1; fi
app="$out/Pip.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources"
cp Info.plist "$app/Info.plist"
cp ../website/dist/assets/sprout-icon.png "$app/Resources/Sprout.png"
sources=(Library.swift Companion.swift Pet.swift App/main.swift)
for arch in arm64 x86_64; do
  xcrun swiftc -swift-version 5 -O -target "$arch-apple-macos13.0" -framework AppKit -lsqlite3 "${sources[@]}" -o "$out/Pip-$arch"
done
xcrun lipo -create "$out/Pip-arm64" "$out/Pip-x86_64" -output "$app/MacOS/Pip"
/usr/bin/codesign --force --sign - "$out/Pip.app"
/usr/bin/codesign --verify --strict "$out/Pip.app"
ditto -c -k --keepParent "$out/Pip.app" "$out/Pip-macOS-Preview.zip"
