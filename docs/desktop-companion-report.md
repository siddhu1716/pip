# Pip desktop companion release review

## Windows workspace actions on the development branch

Sprout accepts typed and spoken requests to open VS Code, show a folder, manage a named window, start or resume a linked coding session, and check its last recorded activity. An editable project handoff carries source references, the last completed action and the saved next step into another session. The repeatable commands are in the [desktop guide](../COMPANION.md#windows-actions-from-ask-or-talk).

The Windows suite passed 92 tests on a disposable Windows desktop, including the firmware console fixture. A separate smoke check launched the installed VS Code with a clean profile, verified the requested folder in the window title, and observed maximize, minimize and restore. Windows denied foreground activation on the inactive test desktop. Pip surfaced that outcome. On the interactive desktop the Windows Shell reported the exact requested directory after Pip launched File Explorer.

Claude Code 2.1.330 and GitHub Copilot CLI 1.0.119 each opened a fresh session in a temporary project. A loopback provider returned the expected reply only when the CLI supplied the source URL, last action and next step from Pip’s reviewed handoff for the selected project. Both CLIs passed. Pip read each CLI's own on-disk events, identified the finished Claude reply and the Copilot shutdown after its turn, and kept the task outcome unverified. The regression suite also exercises permission requests, explicit Copilot completion, a subsequent request and a partially written record.

On this laptop, 20 push-to-talk trials replayed the same synthetic English question through the Windows recording worker. The selected Whisper engine, saved hinge note, local model prompt and preloaded Piper voice were held fixed. From the release action, median time to transcript was 1.46 seconds, first displayed reply text took 1.86 seconds and synthesized audio was ready for playback at 3.79 seconds. The corresponding 95th percentiles were 2.02, 2.56 and 4.89 seconds. All 20 replies identified the saved finish. Whisper heard “finished” for “finish” in the repeated question. Playback was redirected, so the measurement ends before physical speaker onset.

Kami's conversational recall informed the daily saved-item command. Windows keeps one pick per project and local date. Dexter's typed and spoken commands informed how the same requested action reaches the desktop handler. Taby's screen selection remains a separate input for visual questions. [Kami](https://kami.so/) · [Dexter](https://dextercopilot.ai/) · [Taby](https://www.heytaby.com/)

Pip runs on the Windows laptop. Sprout gives the user a small place to type, talk, or ask about a screen detail. The laptop holds the memory and runs local inference. A paired phone or robot can send a question to that same library.

## Changes you can try

In Windows v0.6.0, clicking Sprout opens four compact controls. **Focus** brings the current project and next step into a 25- or 50-minute session. The session deadline survives a restart. The folded pet shows the minutes remaining and a paired controller can end the session. Starting Pip again reveals the existing pet. The folded pet also stops sampling global pointer movement while it is hidden.

The updated source passed 88 Windows tests, including a restart past the timer deadline, an idempotent paired-device start, a paired finish and the Windows signal for reopening the existing pet. Desktop focus records time spent on a project. Native phone app restrictions and physical NFC testing are later milestones.

| Action | What Pip does |
| --- | --- |
| Tap Ctrl+Shift+F8 | Opens the compact composer and keeps the unsent draft. |
| Hold Ctrl+Shift+F8 | Opens the Windows input for one question. Speak when **Listening** appears and release F8 to ask. Esc cancels. An existing meeting or question keeps ownership of its recording. |
| Press Ctrl+Shift+F9 or choose **Circle and explain…** | Circling an area sends that crop as a visual question through the selected provider. The local explanation uses the image as its only source. The compact reply leaves your draft intact. Esc cancels before submission. An online provider still requires its normal payload review. |
| Dock Sprout at the top | The folded pet identifies an active recording, transcription, model response or spoken reply. It also shows when wake listening is armed or capture is paused. |
| Choose **Saves → Memory controls → Dictation engine** | Select the optional 104 MB local English Whisper model for short voice questions and compatible WAVs. Windows speech remains available as the default and fallback. |
| Choose **Check microphone… → Compare both filters** | One input feeds both wake configurations in memory. After you speak once, the panel shows which configurations detected the phrase. |

## What influenced the implementation

Taby 1.0.14 has separate Windows paths for wake detection, local dictation and local voice. Pip adopted the tap-or-hold interaction and engine selection, and shortened its existing circle workflow to one gesture. Pip uses its own implementation and independently distributed model files. [Taby’s dictation interface](https://www.heytaby.com/speech-to-text) · [Windows package review](voice-stack-review.md)

Dexter 3.5.3 includes a dedicated local wake model, a separate voice-activity detector, an online transcription path and streamed reply playback. Its compact notch distinguishes stages of a turn. Pip adopted that visible status in its folded pet. Static package analysis did not establish Dexter’s active account voice or live latency. [Dexter product](https://dextercopilot.ai/) · [Installer findings and hashes](dexter-windows-review.md)

## Measured results and limits

- An end-to-end run drove the Windows shortcut messages and selection overlay on a disposable desktop. The local vision model identified a red circle in the crop. The hold-to-talk path transcribed a recorded question with Whisper, retrieved the saved copper-hinge checkpoint and synthesized a spoken reply. Sprout kept the unsent draft, made zero external socket attempts in the test process and left zero WAVs in the temporary profile. The speaker output was redirected and the microphone input was a fixture.
- On eight LibriSpeech readers and 78 reference words, Whisper made 4 word errors and Windows made 30. Median time to text was 2.62 seconds for Whisper and 1.71 seconds for Windows. Both run locally on this laptop. This small sample covers clean read English. [Method, recordings and per-speaker results](local-dictation.md)
- The Standard and Careful settings respectively detected 183 and 181 of 200 recorded commands. Both rejected all 400 original negatives. On 144 deliberately confusable names, Careful reduced false wakes from 50 to 22. It also needed more audio to confirm a command. The live wired-mic test on the earlier build registered zero detections. Neither recalibration nor the new dictation model establishes live wake reliability. [Wake evidence](wake-validation.md)
- Windows desktop privacy controls, offline project recall, and phone/robot pairing retain their earlier acceptance coverage. In the held-out retrieval run, 46/50 questions found the intended save in the top five. Three phone identities and one robot completed the paired simulation. Real iPhone trust, ESP32 radio and peripherals, and live Gmail OAuth still need device or account checks. [Desktop and endpoint acceptance](acceptance.md)

Use push-to-talk for voice today. Live recognition of both wake phrases on the updated wired microphone is the next acceptance test. A physical prototype can use the existing endpoint protocol when hardware is available.
