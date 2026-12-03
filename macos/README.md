# Pip on macOS

The full desktop runs the same desk, pet, chat, journal, project checkpoints, focus timer, saved-media library, inbox briefings, meeting notes, phone receiver and virtual board as the Windows application. The macOS build adds native keyboard shortcuts, screen capture, Vision OCR, microphone input, speech output, Keychain storage, Finder and Terminal actions. Its Windows reference on this branch is `d803682`.

## Install on a Mac

Build the application with the Xcode command-line tools or extract the Mac workflow artifact. The app is ad-hoc signed. The developer build uses a per-user Python environment with Tk and local model files.

```bash
out="$(mktemp -d)"
bash macos/build.sh "$out"
open "$out/Pip.app"
```

On a fresh Mac the native Sprout preview opens immediately. Choose **Pip → Set up full desktop…** from the menu bar. Setup uses Python 3.12 or later with Tk, installs the desktop packages, then downloads the pinned llama.cpp, Qwen vision, Piper, Whisper and wake models. Allow several gigabytes of disk space. Reopen Pip when setup finishes. From a source checkout, the same installer is `macos/setup_desktop.command`.

On first use the full desktop introduces Sprout and offers microphone, screen and window-control permissions. Practice “Hey Pip” three times, preview an on-device or cloud voice, then type or speak “open VS Code” to try it. Reopen the guide from the desk or Sprout’s menu.

The full desktop imports local preview notes, links, the checkpoint, and focus history. It keeps the preview database in `~/Library/Application Support/Pip/MacPreview`. The full desktop stores its journal and media in `~/Library/Application Support/Pip/DeskBuddyPersonal`. The profile encryption key lives in the login Keychain.

## Use Sprout

- Click Sprout for **Ask**, **Talk**, **Circle**, or **Focus**. Control-click for the desk, inbox, meetings, project list, virtual board and capture controls.
- Tap **Control–Shift–F8** to type. Hold to speak and release to ask. **Control–Shift–F9** circles a detail. **Control–Option–Space** captures the foreground window. **Control–Option–P** opens the desk. Depending on the keyboard settings, hold Fn for function keys.
- The first screen or microphone action may ask for macOS access. Choose the apps and windows Pip may capture in the desk. Window control uses macOS Accessibility permission. Apple Speech uses on-device recognition and falls back to installed local Whisper. The wake listener is opt-in.
- Use **+ → Copy checkpoint for iPhone** to paste the current checkpoint into My Pip. Use **Desk → iPhone** to pair a browser or enable the private save URL for the native iOS companion. Wired boards and paired robots use the existing desktop protocols.
- Say or type **Open VS Code**, **Open my project folder**, or **Open this** after Pip shows a save. If Pip asks which folder, reply with its name, its parent, or the displayed number. **Cancel** drops the question.
- Try **Open VS Code in Downloads**, **Check my sessions**, **Today's save**, or **Start focus for 25 minutes**. Claude and Copilot actions use each tool’s own sign-in. **Saves → Memory controls** offers optional semantic search and local intent routing.

The shared desktop guide covers providers, capture review, saved-item archives, integrations and device setup. [Desktop guide](../COMPANION.md)

## Verification

The Mac workflow builds a universal launcher and capture/speech helpers, checks the lightweight preview, and exercises the packaged full desktop with a disposable profile. The local Mac acceptance check covers migration, timed focus, checkpoint copy, search, accessibility actions and the virtual board. The shared Windows workflow also runs on this branch.

The M1 checks used recorded speech, generated images and simulated phone/robot clients. Live wake and microphone quality, OS permission dialogs, physical phone trust and recovery, ESP32 peripherals, VoiceOver narration and third-party account flows require separate device or account checks.
