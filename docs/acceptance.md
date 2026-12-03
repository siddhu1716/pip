# Pip v0.4 Windows acceptance

## Desktop prototype handoff

On 3 December 2026, candidate `0bab014` on `codex/windows` included the Mac and iPhone work through `a07f43b`. Windows opened VS Code from the setup guide and named an unavailable app in its reply. This PC listed Microsoft David and Zira alongside Sprout and produced a playable local WAV. A spoken fixture passed the wake check and a similar-sounding phrase failed. The cloud request, response format and rejected-key message used a test connection. [Six setup screens](validation/desktop-first-run.png) · [Windows acceptance run](https://github.com/siddhu1716/pip/actions/runs/47151303246)

All 100 Windows desktop tests and the Edge offline capture test passed. The universal Mac application passed acceptance on Intel and Apple Silicon. The Apple Silicon fresh-install check installed the full desktop and confirmed that the local answer model started. The iPhone simulator passed offline focus, recovery and reconnect with the same application sources. [Mac build and installer](https://github.com/siddhu1716/pip/actions/runs/47151304135) · [iPhone simulator](https://github.com/siddhu1716/pip/actions/runs/47145248978) · [Windows screen reader](https://github.com/siddhu1716/pip/actions/runs/47145248852)

The stock M5Stack StickS3 K150 firmware compiled. Hardware work starts with a USB-connected stock board and a passive dock tag. Test the idle and focus eyes and reconnect, then try two independently configured phones against the tag. Check microphone access, three human wake attempts, the chosen voice and a missing-app reply on each laptop. A live cloud preview needs the owner’s OpenAI API key. Check physical fit with the gauge before printing the full shell. [Apple device checklist](apple-acceptance.md) · [Fit gauge and shell](../wearable/body/README.md)

### MacBook Air first-run walkthrough

On 3 December 2026, the M1 MacBook Air running macOS 26.2 (25C56) opened the universal app built from draft PR #5 at `6993bf8`. Launch Services started the full desktop with an empty, separate Pip profile and the installed desktop runtime. The Mac kept its existing system permission decisions.

| Setup screen | Observed on this Mac |
| --- | --- |
| 1. Meet Pip | The fresh profile opened **Meet your desk companion**. Continue opened **Let Pip hear you**. |
| 2. Microphone | The owner clicked **Allow**. The original build still failed. It requested a 1,280-frame hardware buffer and the MacBook Air microphone reported a maximum of 512. With the Core Audio change in `8ae7a7b`, the guide repeatedly displayed **Microphone ready** on the built-in input. |
| 3. Screen help | The window-controls check directed the owner to Accessibility in System Settings. The screen check directed them to Screen Recording and asked them to reopen Pip. Screen help remained off. A grant for either permission was unconfirmed. |
| 4. Wake phrase | The owner reported saying “Hey Pip” and no activation. The guide reached **Listening now** and recorded three completed misses, zero recognitions and one separate take interrupted by navigation. The local fixture recognized the positive clip. Room wake recognition remains an open failure on this M1. |
| 5. Voice | The runtime listed 184 local choices. The guide played **Sprout (offline)** and reported **Preview finished**. The owner did not confirm what reached their ears. |
| 6. First request | **Open VS Code** opened the installed editor. For **Open Pip Acceptance ZQ47**, the guide answered “I couldn’t find Pip Acceptance ZQ47 on this Mac. Is it listed under another name?” |

The owner also reported white buttons that were hard to read in macOS Dark Mode. The Apple branch switched setup actions to native Mac buttons. Wake practice now shows three microphone symbols. A recognized call turns its symbol green and adds a checkmark. A miss leaves the same call available for retry. The three success states were exercised with controlled detector events. The owner’s live run had zero green confirmations. No room audio was retained for this record.

## Frozen release checks on 3 December 2026

- Typed and spoken requests include “open VS Code”, “open Claude Code” and “open my project folder”. After Pip showed a saved note, “open that” returned its original text. With no selected item, “open this thing” prompted for a name and the single-word reply “VS Code” reached the launcher. Telegram understood “show me the latch link” and “can you find my torsion screenshot?”.
- Two independent Windows profiles each received dock commands over a loopback HTTP connection. A repeated start produced one journal event. An accepted start survived reopening the first profile before the UI processed it. Ending its session left the other profile active. Using the first owner's credential on the second receiver returned HTTP 404.
- The paired Telegram conversation acknowledged a link and a photo in a simulated Bot API session. After restart, a lookup returned the original link or photo with the owner's words. A failed acknowledgement retried with one durable save. Another sender, another bot and a desktop-only note produced no private result. Deleting the desktop save also removed it from chat recall.
- A phone-sized Edge browser kept an unsent link across an offline page close and reopen. When the laptop became reachable the original link and reason appeared in the library. A photo upload lost its response after the server committed it. Retrying preserved the original bytes and left one photo. The desktop rejected an upload bound to another pairing. A pending save could also be discarded on the phone.
- After a desktop restart, resuming one of two similarly described projects reopened its own original save with the recorded reason. The spoken request to open the current project folder passed that project's linked directory to the File Explorer launcher in the fixture.
- These checks use synthetic profiles and Telegram responses. Physical tag recognition, actual phone shields after timer expiry, lost-dock recovery and delivery from an owner-operated Telegram chat require device trials. The desktop timer reports only the laptop's focus state.

## Earlier desktop acceptance

Tested December 2, 2026 on a plugged-in Windows laptop using fresh profiles. The phone and robot tests ran against the desktop process over HTTPS. All saved content in the tests was synthetic.

| Journey | Observed result |
| --- | --- |
| Preserve and remove saves | 50 notes, links and media fixtures survived export and import. Importing twice created no duplicates. Deleting all 50 removed their database records, local originals and work queue entries. Separate checks covered index and embedding deletion and migration of a legacy SQLite profile. |
| Find a save by meaning | 45 of 50 questions found their designated source in the first five results across 200 saved notes. Mean reciprocal rank was 0.726. p95 was 315.1 ms from search invocation to ranked records after indexing. The first search, which loaded the ranker, took 1.39 s. |
| Create and resume | Automated entry and save of a checkpoint took 21 ms. From Sprout’s menu, selecting the project restored its next step. Twenty menu dispatches gave a p95 card-render time of 158 ms. Human typing and menu navigation time are additional. |
| Use Pip offline | With public link previews switched off, an audit hook rejected external socket connections in the desktop test process. The save, search, screenshot OCR, checkpoint and paired-device flows completed with zero external socket attempts. Local HTTPS and installed models were available. |
| Inspect a cloud request | A real desktop preview showed the typed question with zero saves selected. Choosing **Keep local** dismissed it. The payload assembly test checked that only explicitly selected context was included. |
| Pair phones and approve robot actions | Three isolated Chromium profiles at 390, 360 and 768 pixels paired through the actual controller. A phone saved a link with a reason and a screenshot. Another found the link. Windows OCR read the screenshot. The eyes reflected the approved focus state. Revocation, expiring and consumed codes, secure cookies and reconnect were checked. |
| Restart and reconnect | The simulator reopened with the same protected credential and defaulted to muted. Restarting the receiver on the same address preserved the laptop checkpoint, active focus and paired identities. The robot could not read the phone search endpoint. |
| Voice | A recorded 16 kHz question reached the paired robot endpoint and returned audible-format WAV data. In the standard Tk event loop, five warm checkpoint turns returned complete audio 0.21–0.47 s after transcription, 1.24–1.57 s end to end. In a mixed browser and GUI automation run the same path took 4.10 s after transcription. These are receipt times. Physical speaker onset, long generated answers and actual Wi-Fi latency remain unmeasured. |
| Idle and keyboard entry | Over 30 s the visible desktop process used 3.38% of one CPU core and 62.9 MiB working set in a fresh profile. This excludes separate inference servers. The registered **Ctrl+Alt+P** shortcut opened the desk and focused the project field. A full screen-reader walkthrough remains open. |
| Web layout | The landing page passed 16 viewport sizes plus reduced motion, keyboard interaction and image-loading checks. The three phone profiles had no horizontal overflow. |

The v0.4.1 accessibility follow-up exposed the Project name, Next action, Save checkpoint and Quick note names in the Windows UI Automation tree. A keyboard regression test opened the desk, advanced through the checkpoint form with Tab, and saved with Space. The generic Tk provider still reported zero keyboard-focusable nodes to UI Automation in this snapshot while the form accepted the Tab and Space keys in the end-to-end test. Full Narrator navigation and announcement of changes remain unqualified.

## Search results by question type

The frozen corpus contains near-duplicate notes with different decisions, alternatives, questions and tests. Each query has one designated correct source. The v0.3 baseline found 26 of 50 in the top five, with MRR 0.361. The optional English search pack uses BGE-small, indexed keywords and a MiniLM cross-encoder on five candidates. The Qwen embedding experiment reached 45 of 50 with p95 above 700 ms here. These results describe this corpus and laptop. A heterogeneous personal library and multilingual queries have yet to be evaluated.

| Question type | In top five | MRR | Missed source IDs |
| --- | --- | --- | --- |
| Literal | 17 / 17 | 1.000 | None |
| Partial paraphrase | 14 / 17 | 0.59 | P112, P128, P171 |
| Full paraphrase | 14 / 16 | 0.58 | P043, P160 |

[Per-query ranks, timings and top five results](validation/continuity-windows.json) · [Benchmark runner](../scripts/benchmark_continuity.py) · [Frozen collection](../tests/fixtures/continuity_corpus.py)

## Reproduce the software checks

Use Python 3.12 with Tk on Windows and install the desktop requirements. The test suite uses temporary data. To rerun semantic retrieval, first install the optional search pack from **Saves → Memory controls → Set up local semantic search**.

```powershell
python -m unittest discover -s tests -v
python scripts/benchmark_continuity.py --semantic --output results.json
```

## Physical and account checks

The v0.4.2 local keyword detector and 600-clip evaluation are documented separately. [Wake evaluation, failed cases and reproduction steps](wake-validation.md)

The December 3 live check opened two physical inputs, a wired microphone and the built-in array. Both missed the two positive speaker-playback clips and produced zero detections in a confirmed spoken-phrase window. No room audio was retained. The full two-microphone set of 200 positive and 400 negative or noise clips, false activations per hour and p95 trigger latency remain open. [Live microphone measurements](wake-validation.md#live-microphone-follow-up) · [Wake qualification harness](../scripts/qualify_wake.py)

The simulator’s 30 authenticated state reads had a loopback p95 of 29.8 ms. The phone-browser, radio, microphone, camera shutter, speaker and display have separate physical acceptance checks. A real iPhone needs a certificate it trusts for the laptop’s address. Native app blocking and physical NFC were outside this release. The Gmail connector was exercised with fixtures only. Live OAuth and the contents of a personal inbox were outside the test.

## Paired phone notes and revocation

On December 3, the secure phone controller passed the following journeys in both Chromium and Playwright WebKit on Windows. Each browser used a temporary desktop profile, a 390 × 844 viewport and a loopback HTTPS connection. The isolated browser contexts accepted the test certificate.

| Action | Observed result |
| --- | --- |
| Save one plain-text note twice, supplying a different reason each time | Searching for the first reason returned one original note with both reasons. A URL in the second reason remained part of the reason. |
| Revoke a phone on the laptop with a search result and unfinished draft on screen | The next authenticated request returned to pairing and cleared the result, project, query and draft. Re-pairing the same tab showed empty fields. |
| Replace the phone pairing in a second tab sharing the browser cookies | The first tab cleared its old draft when it checked the new device identity. |
| Start focus, forget the phone, then reload | The laptop applied focus and the phone returned to the pairing screen after reload. |

These checks cover the web controller. iPhone Safari, installation on a phone and trust of the laptop certificate still need a physical device.

## Desktop capture controls

On December 3 a fresh profile received a labelled 16 kHz question through the desktop dictation button. The capture worker streamed WAV bytes to Windows speech, which put “Where did I leave off” in the text field. Pausing immediately after submitting the same audio as a voice question discarded the resulting transcript. Dismissing Sprout, pausing an open recording and closing Pip each released the question worker. The synthetic profile contained zero WAVs and zero recording journal entries after these checks.

In the screen picker, pausing during its opening delay prevented the screenshot. An excluded window becoming visible during that delay also prevented capture. Pausing an open selection closed the overlay and pausing an attached selection cleared its thumbnail. These checks supplied fixture pixels and audio at the capture boundary.

## Windows access to checkpoints and saves

On December 3, a separate Windows UI Automation client entered a project name and a next action, read back both fields, and invoked **Save checkpoint**. Pip stored the two values in the test profile. In the Saves tab, the client read a selected note and searched for an absent word. The details changed to “No saves match.” The keyboard journey also saved a checkpoint with Tab and Space.

Portable NVDA 2026.3.2 inspected four controls on an isolated Windows desktop. Its speech pipeline produced the labels **Project name**, **Next action**, **Quick note**, and **Save checkpoint**. It identified three editable fields and one button. The check queried the controls directly and used NVDA’s silent synthesizer. Live keyboard announcements and navigation of the entire interface with a screen reader still need a walkthrough.

Twelve consecutive open-and-close cycles visited both Desk and Saves in a single Windows process. After each close, Pip held zero accessibility controls and providers. Windows reported 57 GDI objects and 48 USER objects after every cycle.

A repeated pairing test exposed a Windows stall while an HTTP worker tried to release old Tk images and variables. Pip now releases sprite images when their windows close and collects the previous desktop’s unreachable objects on the UI thread when reopening. The same HTTPS capture, search, approval, server restart and revocation sequence then passed 15 consecutive times.

A two-hour run against the published v0.4.4 package timed out on the phone search immediately after the second hourly reopen. SQLite integrity and foreign-key checks passed, and all 25 synthetic saves were present. A separate accelerated run reproduced the timeout on the old package after 20 successful cycles. Its phone search worker was finalizing a Tk image while the UI thread waited for the HTTPS response. The same 30-cycle accelerated run passed all 30 on v0.4.6. The test also reopened a backup of the overnight profile with v0.4.6, retrieved the interrupted save over HTTPS and successfully repeated the failed cycle.

### Taking a phone library through the desktop memory controls

The v0.4.8 Windows ZIP received 17 notes, 17 links and 16 screenshots from a paired phone. The test used **Export saved library** in the first desktop profile and **Import saved library** twice in a new desktop profile. All 50 records and phone origins survived, each screenshot had OCR text, and all 16 original files matched by SHA-256. The second import created zero records. The test supplied file paths and confirmation choices at the native dialog boundary.

After generating 50 local embeddings, the test selected and deleted each item through **Delete selected save**. The restored library, keyword index, vector table, source history and media work queue all had zero rows. No original files remained in the restored media folder. Reopening Pip still showed an empty library. The first profile and its originals remained intact. The run recorded zero external socket attempts. [Counts and integrity results](validation/desktop-library-roundtrip.json)

### Reviewing requests that leave Pip

The older **Ask my dot** button copied instructions asking the connected chat to read Pip’s full local journal snapshot. Its question file automatically included matching saves. The updated button previews the question and any context the user selects. A Windows test cancelled the preview, selected a checkpoint and one of two matching notes, reopened Pip, copied the pending request again and delivered a synthetic reply through the existing reply file. A separate upgrade test checked a pending v0.4.8-format request. The clipboard destination was intercepted and no connected chat was contacted. [Handoff preview](validation/manual-handoff-preview.png)

For the OpenAI provider path, a Windows test sent requests to a loopback HTTP fixture. Cancelling produced zero requests. Approving a question with a selected image produced one request with the displayed text and that image. A second approval included an explicitly checked note and omitted the previous image. The test compared the received message bodies with the desktop preview. It used a fixture credential and did not contact OpenAI.

### Foreground keyboard walkthrough

A later foreground keyboard check used portable NVDA 2026.3.2 and a disposable GitHub-hosted Windows desktop. Pip initially saved the checkpoint while NVDA missed the project and next-action announcements. After a change to Windows focus notifications, the screen reader announced both fields and the save button as Tab moved through the form. Space saved the checkpoint. [First failing run](https://github.com/siddhu1716/pip/actions/runs/46976921241) · [Passing keyboard walkthrough](https://github.com/siddhu1716/pip/actions/runs/46979087493)

In the same walkthrough, Ctrl+Tab opened Saves. Typing “bracket” found the synthetic note, and moving through the result to its details produced both the field name and “copper bracket” in NVDA’s speech output. Ctrl+Tab reached Connections, where NVDA announced the capture control. Space paused and resumed capture. The test used the silent synthesizer and recorded only known fixture labels. It covered checkpoints, saved-item search and privacy controls.

During a separate Windows run, the focused project, next action, search and saved-detail fields each painted a two-pixel dark green outline. The project field returned to the surrounding background colour when Tab moved to the next action.

## Voice cancellation and capture sources

A recorded question reached the running Windows recognizer. Pausing capture terminated that process and released the desktop turn within the five-second test deadline. In a separate test the paired robot simulator sent a recorded question over HTTPS and received a playable WAV reply. The test intercepted playback at the speaker boundary. Starting another recording and pausing the laptop released the simulator’s capture process. Both sides handle the input WAV in memory.

The paired phone test saved a link and a note with a reason. Only the Phone source filter found those saves on the desktop. Export and import preserved that history. Saving the same note directly in the restored desktop profile added Pip as a second source on the existing record. A Telegram fixture also kept its own source after a failed download and retry. Older records retain their recorded source labels because the previous version did not record enough information to reconstruct them.

## Finding a screenshot or link by what it contained

Windows OCR extracted “RED CIRCLE” from a synthetic screenshot at save time. On v0.4.8, saving that screenshot and a five-second green video also caused two local vision requests while the desktop was idle. In the updated app, the same save and idle check made zero vision requests. Choosing **Analyze content** on each item then produced two descriptions from the real local llama.cpp server. It described the red circle and the green frames correctly. The test observed zero external socket attempts in either run. A separate desktop regression check repeated the idle check with image and video jobs already queued by an older release. [Model calls, timings and descriptions](validation/on-demand-visuals-windows.json)

On December 3 a paired phone client sent 67 notes, 66 links with a reason, and 67 screenshots over HTTPS. Windows OCR read all 67 screenshots. The same 50 frozen questions were scored against this library. Links used opaque addresses, with the decision written in the reason. Screenshots contained the decision as pixels. No external socket connections were attempted by the benchmark process.

| Target source | v0.4.6 found in first five | Updated search found in first five | Updated mean reciprocal rank |
| --- | --- | --- | --- |
| Note | 16 / 18 | 17 / 18 | 0.736 |
| Link | 12 / 16 | 15 / 16 | 0.771 |
| Screenshot | 15 / 16 | 15 / 16 | 0.752 |
| All | 43 / 50 | 47 / 50 | 0.752 |

The mixed-library MRR rose from 0.624 to 0.752. The updated run had a p95 of 215.2 ms after indexing, including a 958.9 ms first search. All 17 literal questions found the designated source. Two partial paraphrases missed the top five (P033 and P128), as did one full paraphrase (P160). The questions were available during development. The measurements cover English text, links with reasons, and legible screenshots on this laptop. [Per-query results](validation/mixed-continuity-windows.json) · [v0.4.6 comparison](validation/mixed-continuity-v046.json)

On the original 200-note collection, the new search found 46/50 with MRR 0.716 and p95 229.4 ms. The earlier note-only result was 45/50 with MRR 0.726. [Note-only results](validation/note-continuity-windows.json)

A separate upgrade started from a SQLite backup of the 200 previously indexed mixed saves. Search worked before and during the upgrade. Seventeen small batches updated the 133 link and screenshot vectors. The 67 note vectors, all save records and their source histories stayed identical. Reopening the upgraded profile required zero more indexing batches and reproduced the same 47/50.

To repeat the mixed benchmark, start the local English search pack and run the following command on Windows. It creates a disposable profile, captures the images through the paired endpoint and writes per-query timings to the chosen output file.

```powershell
.venv\Scripts\python.exe scripts\benchmark_mixed_continuity.py --output mixed-results.json
```

### From entering a question to seeing a result

The Saves tab shows keyword matches immediately and updates them when the local ranking finishes. While a ranking is running, Pip keeps only the latest pending query. Clearing the field, pausing semantic search or closing the desktop cancels the pending screen update.

On the same indexed 200-item library, we measured 50 queries four times in this order. Each timing starts when the search field receives the edit and ends after the ranking appears in the visible results list.

| Windows run | p95 to final results |
| --- | ---: |
| v0.4.7, first pass | 519 ms |
| Updated desktop, first pass | 369 ms |
| Updated desktop, second pass | 355 ms |
| v0.4.7, second pass | 573 ms |

In a separate run a paired phone created all 200 items again. From the search field's key release, the updated desktop showed keyword results in 34 ms at p95 and the final ranking in 446 ms at p95. All five runs returned the same top five for each question. The intended source appeared in those five for 47/50 questions, with MRR 0.752. The fresh capture and search run recorded zero external socket attempts in the benchmark process. [Per-question timings](validation/search-screen-windows.csv)

```powershell
.venv\Scripts\python.exe scripts\benchmark_mixed_continuity.py --desktop --output desktop-results.json
```

### Asking Sprout to resume work or find a save

A two-project phone capture test gave both projects the same next step. One project's saved note matched that step word for word. When the other project was resumed from Sprout's menu on v0.4.8, its **View saved item** button opened the wrong project's note. The desk now looks up a checkpoint's suggested save within its own project. The regression test opens the correct phone note and confirms that a third project with no saves shows no suggestion.

With the optional local intent router enabled, Sprout can answer a question about your last checkpoint directly and open the original for a saved-item answer. You can enable the router from **Saves → Memory controls → Set up local intent router**. The Qwen3-0.6B service runs on the laptop. The router selects an answer source and has no tools or write access.

On the published v0.4.7 classifier, the model chose ordinary chat for all 90 English questions. The updated router selected the expected answer source for 36/36 development questions, 33/36 questions used during review and 18/18 separately worded final checks. Three saved-item questions in the review set still went to ordinary chat, including a question about a label in an uploaded photo. These are small, balanced sets of written questions. [Questions, expected routes and actual decisions](validation/router-questions-windows.csv)

A separate Windows test typed nine questions into the floating pet using a temporary profile. It saved a project checkpoint and three distinct workshop notes. Time started at submission and stopped when the first answer text appeared, excluding the thinking indicator. Sprout gave the saved checkpoint for all three requests in **620–651 ms**, compared with **3.2–4.1 s** for the first answer text on v0.4.7. All three searches returned the expected fact, and **Open found original** opened the correct note each time. The three general questions still used the local chat model. The test rejected external socket connections. [Desktop results and timings](validation/router-desktop-windows.csv)

### From phone focus to visible robot eyes

A paired phone alternated between requesting focus directly and approving a robot request. Timing started before sending the authenticated command. It ended after the laptop committed the change, the phone received its acknowledgement and the simulator mapped the matching focus or idle bitmap.

| Windows loopback run | Commands | Median | p95 |
| --- | ---: | ---: | ---: |
| v0.4.7 | 30 | 589 ms | 919 ms |
| Updated desktop and simulator | 60 | 96 ms | 118 ms |

All 60 updated commands produced the expected frame. The slowest took 124 ms. In two 45-second idle samples, v0.4.7 made 45 and 44 state requests and used 12.3% of one CPU core in each run. The updated desktop and simulator made 11 display requests in each sample and used 10.4% and 9.7% of one core. These measurements exclude physical Wi-Fi, board firmware and LCD scanout. [Per-command timings](validation/robot-display-windows.csv) · [Paired simulator with focus active](validation/paired-robot-focus.png)

The updated simulator also paired with a published v0.4.7 receiver. When that receiver stopped, the simulator displayed a connection error. It reconnected to the updated receiver on the same port with its existing credential. The phone could still find its saved note and checkpoint. The simulator then displayed the approved focus state and returned to idle when the phone ended focus.

```powershell
.venv\Scripts\python.exe scripts\benchmark_robot_display.py --trials 60 --output display-results.json
```

### CoreS3 USB provisioning and firmware images

The v0.4.8 CoreS3 build with its optional local Wi-Fi header contained all four synthetic test values in the flash image, including the Wi-Fi password and the laptop Shortcut key. The updated firmware produced the same 1,457,024-byte image with or without that header. Neither image contained any of the four test values. Both used the pinned PlatformIO target and the project's eye artwork. [Firmware hashes, sizes and scan results](validation/cores3-credential-builds.json)

On Windows, the USB setup command sent a synthetic configuration to the firmware's C++ decoder running in a native process. A different handshake received only the initial probe. The simulated radio accepted a valid frame, retained its active session after a malformed frame and started unconfigured in a new process. The console displayed a confirmation without printing the password or laptop key. The test used pipes for USB and an in-memory stand-in for Wi-Fi. Physical reset and radio behavior need a board. [Setup procedure](../COMPANION.md) · [Windows checks](https://github.com/siddhu1716/pip/actions/runs/47003270167)

### v0.4.9 Windows download

A fresh download matched the tested 10,807,344-byte archive. All 62 desktop tests passed. The Windows runner also built the USB setup simulator and passed its desktop suite. A separate Windows runner used NVDA to navigate checkpoints, Saves and capture controls. [Windows tests](https://github.com/siddhu1716/pip/actions/runs/47004712918) · [NVDA walkthrough](https://github.com/siddhu1716/pip/actions/runs/47004717422)

A paired phone saved 17 notes, 17 links and 16 screenshots. From the Windows desktop, we exported them, imported the archive twice into a fresh profile and deleted all 50. All 16 screenshots had recognized text and matching original-file hashes. The second import created zero duplicates. Deletion removed all 50 search entries, source records, embeddings and the pending link previews. Reopening the restored profile showed an empty library. The original profile remained intact. Saving a different screenshot and short video made zero calls to the local vision model before selection. After selecting **Analyze content**, the model described the red circle and the green video frames. [Packaged results and SHA-256](validation/v049-windows.json)

We wrote 50 new English questions about the existing 200-item synthetic collection, fixing each intended source before running the published download. All captures went through the paired HTTPS phone endpoint. All questions went into the desktop Saves field. The intended item appeared among the first five for **46/50 questions (92%)**, with **MRR 0.708**. Keyword results appeared in **25 ms at p95** and the final ranking in **364 ms at p95**. The first search took 2.26 seconds. The benchmark process attempted zero external socket connections.

| Newly worded question | In first five | Missed sources |
| --- | ---: | --- |
| What did I choose? | 11/13 | P017 (spacer), P033 (camera battery) |
| What was the backup? | 12/13 | P006 (lamp cord covering) |
| What was unresolved? | 11/12 | P091 (milk frother) |
| What did I plan to test? | 12/12 | None |

These questions exercise different wording for the same saved material used in development. The collection has synthetic text and legible English screenshots. Personal libraries, multilingual speech and the contents of private reels still need separate evaluation. [All questions, source ranks and timings](validation/v049-reworded-retrieval.csv)

## Overnight endurance

An eight-hour Windows observation caught a desktop reopen failure on v0.4.4. All 25 phone saves survived it. The recovered profile finished all remaining cycles on v0.4.6. Separate processes exercised revocation and reconnection across clean restarts and forced stops. Each of the five disposable profiles passed the final on-disk checks. The v0.4.9 floating pet also completed a 90-minute idle and privacy check. [Per-build durations, failures and results](validation/overnight-windows-2026-12-03.md)
