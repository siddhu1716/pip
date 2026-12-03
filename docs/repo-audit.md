# Pip repository audit

## Phase 0 decision record

When the audit began, the Windows tip `6993bf8` contained the Apple tip `a07f43b` and 17 further commits. The final Mac handoff `07873a4` builds on `6993bf8` and adds the microphone and onboarding changes observed on the owner's M1 MacBook Air. The integration at `215f465` contains the exact Mac commits and the public audit. Both full desktop launchers instantiate the same Python/Tk `buddy.App`. Apple also ships a smaller Swift/AppKit preview. The engineering change is a port to one Rust service and one React interface with native adapters. The audited application has no Rust/Tauri or React desktop workspace of its own.

| Reference | Published revision and purpose |
| --- | --- |
| Windows before unification | [6993bf8](https://github.com/siddhu1716/pip/tree/6993bf8). `legacy/windows-0.6.0` preserves this working branch snapshot. The separate release tag `v0.6.0` identifies `1090760`. |
| Apple audit input | [a07f43b](https://github.com/siddhu1716/pip/tree/a07f43b). The tag `phase0/mac-audit-input` preserves the Mac and iPhone work inspected at the start. The historical release tag `mac-preview-0.1.0` identifies `a984fb2`. |
| Final MacBook handoff | [07873a4](https://github.com/siddhu1716/pip/tree/07873a4). Both `legacy/mac-preview-0.1.0` and `phase0/mac-baseline` preserve it. It includes the owner's M1 results for all six screens, native Mac button changes and the shared three-call practice flow. [Physical walkthrough](acceptance.md#macbook-air-first-run-walkthrough) |

### Feature matrix and port choices

| User workflow | Windows reference | Apple reference | Carry forward |
| --- | --- | --- | --- |
| Install, meet Sprout and ask by name | Python venv, Tk pet/desk and six-step setup. App discovery uses Windows identifiers. | Native menu-bar preview can start the full desktop installer. Full desktop has native shortcuts, Finder and named app opening. Combined tip adds shared onboarding, voice choice and first request. | One onboarding and set of UI tokens. Keep native launch, permission and file-picker adapters. |
| Save screenshots, links, reels and notes with a reason | `saved_items.py` hashes originals and retains the managed copy and origin. Desktop and phone can save. | Full desktop uses the same store. Swift preview keeps note/link bodies in a different schema. | Port full-desktop identity and provenance. Preserve native preview input through migration. Picked screenshots are the first offline slice. |
| Search, open, edit, delete and export | FTS5, optional local vectors/reranker, archive round trip, deletion recovery and original-open actions. | Shared full-desktop search and archive code plus native open and Vision OCR. Preview search is limited. | Use shared retrieval and archive fixtures. Consolidate controls in Desk and test deletion of every derived object. |
| Resume a project and coding session | Checkpoint history, last action, linked Claude/Copilot sessions and provider-specific status checks. | Shared checkpoint plus native terminal, ambiguous-folder resolution and tested project return. | Keep version history, plain names and return-to-project tests. Port observed outputs through reviewed adapters. A fully qualified four-agent registry is still pending. |
| Focus and edge dock | 25/50-minute focus, persistent deadlines, Sprout and a top-edge timer. | Swift preview has local focus. Full runtime uses shared focus and native work-area/shortcut adapters. iPhone has its own focus state. | One laptop state machine and Dock. Keep phone state owner-specific. NFC hardware and enforcement are separate gates. |
| Voice, circle, local and cloud inference | Push-to-talk, fixture-verified wake, speech output, selection/circle and explicit visual review. Cloud speech can read later replies after setup. | Mac full desktop has recording, speech playback, screen-region helper and Vision OCR. Both architectures exercised the packaged desktop. | Keep behaviors and consent tests. Live wake qualification and per-item cloud review remain open. Archive the current native permissions and adapters for Sprint 2. |
| Meetings, Gmail, Telegram and manual handoff | Meeting recording/transcription, read-only Gmail, Telegram captures and reviewed handoff files have distinct data lifetimes. | Full desktop reuses the views and receiver with native audio and Keychain support. | Preserve fixture evidence. Defer account qualification and additional connectors. |
| Phone and physical endpoints | Older HTTP receiver, paired HTTPS receiver, Android preview, simulator and compiled StickS3/CoreS3 targets. | iPhone app, share extension, Live Activity, offline queue, dock and recovery fixtures. Mac receiver handles the same owner-scoped flows. | Keep revocation, idempotence, offline replay and simulator tests. Audit legacy HTTP clients before retirement. Physical board, NFC and two-owner enforcement need devices. |
| Accessibility and privacy | Native Windows accessibility bridge, keyboard and screen-reader checks, exclusions and capture pause. | Native accessibility elements, keyboard shortcuts, screen and microphone permission paths. | Match labels, keyboard actions and six shared states. Measure privacy and idle behavior separately on both systems. |

### Entry points, builds and tests

Both full desktops render Sprout through `desktop_pet.py` and `face.py`, the Dock in `edge_dock.py`, and the Desk through `buddy.py`, `project_panel.py` and `saves_ui.py`. The combined tip adds the shared first-run screens in `desktop_setup.py`. The Swift preview separately renders a button in `macos/Pet.swift` and a window in `macos/Companion.swift`. Keep the shared full-desktop interaction as the design reference and use the native preview as an import and installation reference. [Original six-screen walkthrough](validation/desktop-first-run.png)

### Onboarding at the same window size

Both runners opened the same `07873a4` application on a disposable profile at 565 × 615. Sprout, progress, copy and action order match on the sampled screens. At this size the Windows welcome heading wraps to two lines and the Mac heading fits on one. Mac uses different button styles and adds its window-controls permission action. The earlier Mac rendering had a light Continue label on a pale button. The handoff shows a dark label. Carry the shared hierarchy, artwork and three-call states into React and make body text size and heading wrap explicit in the shared design tokens. [Native capture run](https://github.com/siddhu1716/pip/actions/runs/47160397840)

| Screen | Windows | macOS |
| --- | --- | --- |
| Meet Pip | [Windows welcome](validation/phase0-onboarding/windows-meet-pip.png) | [Mac welcome](validation/phase0-onboarding/mac-meet-pip.png) |
| Screen help | [Windows permissions](validation/phase0-onboarding/windows-screen-help.png) | [Mac permissions](validation/phase0-onboarding/mac-screen-help.png) |
| Wake practice before speaking | [Windows three-call state](validation/phase0-onboarding/windows-wake-practice.png) | [Mac three-call state](validation/phase0-onboarding/mac-wake-practice.png) |

### Port entry points

| Workflow | Implementation to inspect during the port |
| --- | --- |
| Save, search and recover originals | [Save identity and media](../saved_items.py), [retrieval](../retrieval.py), [archive](../memory_archive.py), [Swift preview store](../macos/Library.swift) |
| Checkpoint, coding sessions and launch by name | [Project history](../memory.py), [session status](../session_status.py), [Windows actions](../windows_actions.py), [Mac targets](../macos/open_targets.py) |
| Speech, selection and explicit cloud use | [Wake](../wake_keyword.py), [audio setup](../setup_audio.py), [screen region](../screen_region.py), [cloud review](../cloud_review.py), [Mac capture](../macos/Capture.swift) |
| Phone, focus and device delivery | [Paired service](../endpoint_server.py), [device records](../endpoint_store.py), [earlier bridge](../devices.py), [iPhone focus](../mobile/ios/Shared/DockFocus.swift), [robot](../endpoint_robot.py) |
| Other integrations and accessibility | [Meeting recorder](../voice.py), [mail briefing](../mail_brief.py), [phone inbox](../phone_inbox.py), [Windows accessibility](../accessible_windows.py), [Mac accessibility](../macos/accessibility.py) |

Read both desktop READMEs, platform setup scripts, requirements, CI and native preview tests at the recorded revisions. Windows starts with `Start Pip.cmd` → `buddy.py`. The Mac launcher selects `Pet` or `FullDesktop` in `macos/App/main.swift`; the full installer provisions Python and models, then `macos/launch.py` opens the shared app. Dependencies mix exact pins and version ranges. Native build inputs include the Windows accessibility DLL, Swift helper sources and model download manifests. Phone builds use XcodeGen/Xcode or the Android build script. Third-party submodules are separate source trees.

- Windows CI on the combined application passed 100 desktop tests and one Edge offline-phone test. It installs dependencies and model fixtures, builds the USB simulator, sets `PIP_CORE_SETUP_SIM`, and runs `python -m unittest discover -s tests -v` and the equivalent command for `tests/browser`. [Windows run](https://github.com/siddhu1716/pip/actions/runs/47151303246) · [Screen-reader run](https://github.com/siddhu1716/pip/actions/runs/47145248852)
- The Apple input passed packaged desktop and iPhone simulator checks. The combined application passed Intel and Apple Silicon desktop acceptance and a clean Apple Silicon install. Reproduce through `macos/build.sh` and the `macos.yml` workflow with `fresh_install=true`. Native preview and full desktop have different acceptance cases. [Apple input](https://github.com/siddhu1716/pip/actions/runs/47108705714) · [Combined desktop](https://github.com/siddhu1716/pip/actions/runs/47151304135) · [iPhone](https://github.com/siddhu1716/pip/actions/runs/47145248978)
- At the final Mac handoff, packaged desktop checks passed on Intel and Apple Silicon. On Windows, both the handoff and the integration passed 101 desktop tests and the Edge offline capture case. Nine focused Windows onboarding and audio tests also passed locally. Only public documentation differed between the handoff application and the integration tested here. [Final Mac](https://github.com/siddhu1716/pip/actions/runs/47159861566) · [Windows handoff](https://github.com/siddhu1716/pip/actions/runs/47159861546) · [Windows integration](https://github.com/siddhu1716/pip/actions/runs/47160451614)
- A fresh Phase 0 probe added a synthetic PNG, a reason and a project using the Windows reference. After closing and reopening the library and moving the selected file, a search by the reason returned the original SHA-256 bytes, project and recorded origin. The Python process attempted zero socket connections during that probe. The Rust implementation must repeat this through its installed UI on both systems.

### Distribution size and steady-state idle sample

The published Windows v0.6.0 launcher ZIP is 10,889,891 bytes. The published Mac native preview ZIP is 219,989 bytes. These identify historical downloads at their release tags. The later combined Mac ZIP includes the launcher and full desktop resources. Python environments and downloaded models add to the installed footprint. The legacy Windows release uses a setup script, so it has no NSIS or MSI size to compare yet. [Windows release](https://github.com/siddhu1716/pip/releases/tag/v0.6.0) · [Mac preview release](https://github.com/siddhu1716/pip/releases/tag/mac-preview-0.1.0)

The actual ZIP passed by Apple acceptance at `a07f43b` is 1,131,335 bytes. The combined application ZIP at `0bab014` is 1,147,829 bytes. Both contain the native executable, Python desktop and native capture helper. Only documentation changed between `0bab014` and `6993bf8`. Sizes were taken from the application ZIP inside the GitHub artifact. [Apple input package](https://github.com/siddhu1716/pip/actions/runs/47108705714) · [Combined package](https://github.com/siddhu1716/pip/actions/runs/47151304135)

The universal ZIP from the final `07873a4` acceptance run is 1,148,641 bytes. [Final Mac package](https://github.com/siddhu1716/pip/actions/runs/47159861566)

The native runner probe opens the full Python desktop on a fresh local profile with Sprout visible, the Desk closed, and wake and recording off. After a 15-second warm-up it samples the process seven times over one minute. CPU is the percentage of one core. Memory is process resident size, using working set on Windows. The figures exclude inference services, child processes and the Mac native preview. [Measurement procedure and logs](https://github.com/siddhu1716/pip/actions/runs/47156432254)

| Native host | Application revision | One-core CPU | Memory in MiB, min / median / max | Built universal Mac ZIP, bytes |
| --- | --- | ---: | --- | ---: |
| Windows x64 | `6993bf8` | 1.72% | 49.57 / 49.69 / 49.74 | — |
| Mac Intel | `a07f43b` | 1.73% | 86.64 / 86.84 / 87.01 | 1,131,336 |
| Mac Intel | `6993bf8` | 1.65% | 86.92 / 87.12 / 87.29 | 1,147,831 |
| Windows x64 | `07873a4` | 1.77% | 49.44 / 49.49 / 49.49 | — |
| Mac Intel | `07873a4` | 3.89% | 87.36 / 87.50 / 87.67 | 1,148,643 |

The first two Mac samples ran sequentially on the same Intel runner. The final handoff was measured on another Intel runner and exceeded the under-2% budget in that sample. Isolate the runtime cost on the same host before attributing it to the handoff. GitHub could not allocate Apple Silicon for the original performance probe. Its separate packaged functionality checks did pass. The probe and acceptance jobs built separate ZIPs. [Original Intel samples](https://github.com/siddhu1716/pip/actions/runs/47159073869) · [Final Windows and Intel Mac samples](https://github.com/siddhu1716/pip/actions/runs/47160397840)

For comparison, a 90-minute v0.4.9 Windows run measured 6.20% of one core after warm-up and a 75.1–77.0 MiB working set. The hosts, revisions and durations differ. Repeat the one-minute probe on the shared build and separately verify a long idle session on each user's machine before claiming the Sprout budget. [Long Windows run](validation/overnight-windows-2026-12-03.md)

### Differences from the handover and risks

- The shared desk already has voice/circle adapters, archive and delete controls, and measured retrieval. The mixed Windows fixture scored 47/50 top-five hits, MRR 0.7522 and overall p95 215.2 ms. Use it as a baseline for Rust and retain per-category failures. The unified memory control centre, performance parity and live wake gate still need qualification. [Retrieval results](validation/mixed-continuity-windows.json) · [Library round trip](validation/desktop-library-roundtrip.json)
- Both boards have firmware work and the iPhone has simulated dock focus. Hardware readings, release signing/notarization and live connector qualification require independent evidence. The current legacy product plan calls for phone blocking; the new brief defers it.
- On the owner's M1 MacBook Air, Pip opened VS Code by name and gave a clear reply for a missing app. A Core Audio buffer change restored the microphone check. Three live wake attempts still missed. Screen Recording and Accessibility grants and audible playback remained unconfirmed. Keep push-to-talk available and carry these cases into physical qualification. [M1 results](acceptance.md#macbook-air-first-run-walkthrough)
- Review distribution before selecting speech binaries. `requirements-desktop.txt` pins `piper-tts==1.4.2`. Its package metadata points to OHF-Voice/piper1-gpl, whose upstream licence is GPL-3.0. Inspect the pinned distribution, voice-weight licences and distribution terms separately. The grouped MIT/Apache statement in the handover is insufficient evidence for copying or bundling. [Pinned distribution](https://pypi.org/project/piper-tts/1.4.2/) · [Upstream licence](https://github.com/OHF-Voice/piper1-gpl/blob/de58f1d636f8b4f9cc839f67a34e45f45b6e7fa7/COPYING)
- The Swift preview overlaps with the Tk desk but remains an installer entry point and migration source. The older HTTP receiver is still used by published clients, and the simulator exercises a different trust boundary from physical firmware. These are migration candidates with live callers. This audit establishes no safe deletion of either path.
- Secrets, implicit online operations and data lifetimes need explicit migration decisions. The new runtime must prove per-item cloud consent, OS credential storage and original-file recovery before using personal profiles. [Threat model](threat-model.md) · [Memory mapping](memory-schema.md) · [Current handover](pip-handover.md)

## Historical Windows v0.3.0 foundation
Baseline: Windows release v0.3.0, e8f821f. Start Pip.cmd launches buddy.py. Tk owns the UI. Background workers deliver results through App.events. SavedItems and Journal share a per-profile SQLite database. Copied media is stored under saved-media. The database, original files, journal Markdown and user-created exports can contain personal information.

| Entry point | Local path through the app | Boundary |
| --- | --- | --- |
| Save a link, note, photo or video | SavesPanel or phone receiver → SavedItems → SQLite and original file | The explicit capture can be searched immediately. Windows OCR and media_context enrich supported content. Public link preview makes an HTTP request. |
| Ask a visual question | DesktopPet → screen_region → PocketChat → App.ask_model | A single selected crop accompanies one question. The local model is served by llama.cpp on loopback. OpenAI is an optional external destination. |
| Wake and ask | WakeListener → Windows System.Speech → spoken_question → Piper or Windows TTS | The microphone is off until enabled. Recorded playback alone cannot establish live sensitivity. |
| Connect Gmail | InboxView → read-only OAuth → mail_brief → locally cached summary | A real, authorized account is required for a live briefing. |
| Connect a phone or board | devices.phone_bridge / wearable_link → local project and saves | v0.3.0 used one shared URL secret for the private LAN. The virtual StickS3 sends through the real focus and capture handlers. |

The baseline measured 26/50 correct sources in the top five, MRR 0.361 and p95 search 40.8 ms on 200 synthetic notes. The desktop used 192.2 MiB working set and 7.2% of one core in a 30-second idle sample, excluding llama-server. Both live acoustic wake attempts missed. Priorities are artefact control, paraphrase retrieval and individual device credentials.

Run the desktop suite with `python -m unittest discover -s tests` on Windows. Use isolated `DESKBUDDY_DATA_DIR` profiles for acceptance testing. Back up a legacy fixture with SQLite's backup API before exercising migrations. Physical devices, live OAuth and microphone qualification have separate acceptance results.

## Where a save travels

```mermaid
flowchart LR
    phone["Paired phone browser"] -->|HTTPS| receiver["Private device receiver"]
    robot["Paired robot simulator"] <-->|HTTPS| receiver
    receiver -->|Explicit save and reason| library["Saved items and media originals"]
    desk["Sprout and the Windows desk"] -->|Explicit save| library
    desk -->|Project and next step| journal["Project checkpoints"]
    library --> db[("Local SQLite profile")]
    journal --> db
    db -->|Keyword hits and stored vectors| search["Local search and reranking"]
    search -->|Original, reason and provenance| desk
    desk -->|Selected question or crop| local["Local model on loopback"]
    desk -->|Question and explicitly selected context| preview["Online payload preview"]
    preview -->|User chooses Send| provider["Online provider"]
```

`saved_items.py` deduplicates explicit saves and records where they came from. `retrieval.py` and `local_rerank.py` rank them. `memory.py` versions project checkpoints. `memory_archive.py` exports the saved library with its originals and removes an individual save from the local store. The journal, Gmail cache, device identities and model downloads have separate lifetimes. [Memory records](memory-schema.md) · [Data boundaries](threat-model.md)

Two phone receivers coexist. The HTTPS controller pairs each browser or robot separately. The earlier HTTP receiver still serves published native mobile previews and existing iPhone Shortcuts. A focus intent reaches the laptop through either path. Device-side app blocking requires separate phone capabilities. [Device setup](../COMPANION.md)

## Regression coverage since v0.3.0

The published v0.4.7 suite retained all 26 original test names and passed 51 tests in total. Four original test files changed. The board and pocket-chat fixtures now supply consent when exercising online-provider paths. The board fixture also checks the cancellable transcription argument. The phone fixture added source-isolation assertions, and the wake-and-circle suite added a test that pauses or excludes a window mid-selection. Separate tests open the actual cloud-preview UI and check its local-cancel path. [Windows acceptance](acceptance.md) · [Windows release check](https://github.com/siddhu1716/pip/actions/runs/46984993796)
