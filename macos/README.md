# Pip for Mac developer preview

Pip for Mac is a small native desktop pet for macOS 13 or later. The ZIP contains a universal app for Apple silicon and Intel. This preview has its own local SQLite library and a single current project checkpoint.

## Try the preview

1. Download and extract the Mac ZIP. Open **Pip.app**. Sprout appears near the lower-right corner of the desktop. A **Pip** menu also appears in the menu bar.
2. Click Sprout. Enter a project and its next step, then choose **Save checkpoint**. Drag Sprout to move it.
3. Enter a note or a complete web address and choose **Save item**. Type part of its text in the search field. Select a result to copy it, open a web link, or delete it after confirmation.
4. Choose **Pip → Quit Pip** from the menu bar. Reopen the app to return to the checkpoint and saved items.

The preview uses ad-hoc code signing. Apple has not notarized it and Gatekeeper may restrict opening a downloaded copy. You can build it from source with the Xcode command-line tools. [Apple’s guide to opening apps](https://support.apple.com/en-us/102445)

```bash
out="$(mktemp -d)"
bash macos/build.sh "$out"
open "$out/Pip.app"
```

The library is stored in `~/Library/Application Support/Pip/MacPreview/library.sqlite3`. This build works offline. Windows profile import, phone pairing, dictation, screen capture, model replies and the wake phrase are future Mac work. The public product page lists each platform separately.
