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
cp ../mobile/ios/App/Assets.xcassets/PipPortrait.imageset/sprout.png "$app/Resources/Sprout.png"
icon="$out/Pip.iconset"
mkdir -p "$icon"
source_icon="../mobile/ios/App/Assets.xcassets/AppIcon.appiconset/Pip.png"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$source_icon" --out "$icon/icon_${size}x${size}.png" >/dev/null
  double=$((2 * size))
  sips -z "$double" "$double" "$source_icon" --out "$icon/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$icon" -o "$app/Resources/Pip.icns"
desktop="$app/Resources/Desktop"
mkdir -p "$desktop/macos" "$desktop/wearable/pip-stick"
cp ../*.py ../pip.ico ../wake_keywords.txt ../requirements-desktop.txt ../START_HERE.txt "$desktop/"
mkdir -p "$desktop/scripts"
cp ../scripts/*.py "$desktop/scripts/"
cp -R ../art ../phone_web "$desktop/"
cp ../wearable/pip-stick/eyes.bin "$desktop/wearable/pip-stick/"
cp *.py requirements.txt setup_desktop.command iphone-setup.txt "$desktop/macos/"
sources=(FullDesktop.swift ../mobile/ios/Shared/CopiedCheckpoint.swift Library.swift Companion.swift Pet.swift App/main.swift)
for arch in arm64 x86_64; do
  xcrun swiftc -swift-version 5 -O -parse-as-library -target "$arch-apple-macos13.0" Capture.swift -o "$out/capture-$arch"
  xcrun swiftc -swift-version 5 -O -target "$arch-apple-macos13.0" SpeechInput.swift     -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist -o "$out/speech-$arch"
  xcrun swiftc -swift-version 5 -O -target "$arch-apple-macos13.0" -framework AppKit -lsqlite3 "${sources[@]}" -o "$out/Pip-$arch"
done
xcrun lipo -create "$out/capture-arm64" "$out/capture-x86_64" -output "$desktop/macos/capture"
codesign --force --sign - "$desktop/macos/capture"
xcrun lipo -create "$out/speech-arm64" "$out/speech-x86_64" -output "$desktop/macos/speech-input"
codesign --force --sign - "$desktop/macos/speech-input"
xcrun lipo -create "$out/Pip-arm64" "$out/Pip-x86_64" -output "$app/MacOS/Pip"
/usr/bin/codesign --force --sign - "$out/Pip.app"
/usr/bin/codesign --verify --strict "$out/Pip.app"
ditto -c -k --keepParent "$out/Pip.app" "$out/Pip-macOS-Preview.zip"
