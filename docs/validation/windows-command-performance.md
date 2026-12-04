# Windows command and speech measurements

On 4 December 2026, a Windows laptop with a Core i5-1345U and 16 GB RAM ran the local routing and speech tests below. The installed Desk uses deterministic commands for “open VS Code”, “open Downloads” and “which sessions need me?”. Its optional model can choose among read-only session views. Launching an app and producing spoken feedback are independent operations.

## Current installer

Application commit `cac0f7d` passed the four Windows installations (x64 and ARM64, MSI and NSIS) and the Intel Mac installation of the universal DMG. The Windows build also ran the two-conversation VS Code reopen check. The x64 MSI SHA-256 is `dc8b3e9c6d6428877db04a3d6fccc7f643a083d61f312366a8c1c30fc81df283`. [Package and installation checks](https://github.com/siddhu1716/pip/actions/runs/47337596240)

A separate hosted x64 MSI run sent 100 generated utterances through the installed Desk. All 50 requests to open VS Code and all 50 session questions produced the expected outcome, with zero wrong-app launches. Each of five session questions ran ten times. The suite included the case where Codex tracking was disabled. [Full run and per-trial evidence](https://github.com/siddhu1716/pip/actions/runs/47339787528/job/145064434935)

| Installed Windows x64 measurement | Result |
| --- | ---: |
| End of speech to Windows accepting the launch, 49 warm trials, p95 | 1,590 ms |
| End of speech to the VS Code window appearing, same trials, p95 | 2,556 ms |
| End of speech to the answer to a session question, 50 trials, p95 | 1,860 ms |
| Typed request to show 200 cached sessions, 25 trials, p95 | 147 ms |
| Typed request to show sessions needing input, 25 trials, p95 | 65 ms |
| Desk and child processes with four trackers enabled, over 65 seconds | 0.19% of one core, zero new processes |

On the 16 GB laptop, the speech workers from this MSI transcribed 98 of 100 generated commands exactly. Both alternate transcripts came from “open that Copilot session.” None of 100 comparison utterances transcribed as one of the tested commands. The first transcript took 8.29 s and the warm p95 was 1.43 s. The first synthesized WAV took 4.02 s and the warm p95 was 40 ms. Recognition and synthesis peaked at 284 and 55 MiB respectively. In a shorter, back-to-back repeat on the same machine (20 commands and 20 comparison utterances per build), the previous and current MSIs transcribed every command exactly. Warm recognition p95 was 1.22 s and 1.11 s respectively. The first WAV took 681 ms and 561 ms. These runs show substantial startup variation. Microphone-to-action timing with several people, audible reply onset, a second wake microphone, 8 GB hardware and signed-in Copilot lifecycle transitions still need qualification. [Speech benchmark](../../apps/desktop/provider/benchmark_speech.py)

## Inference

| Route | Correct on 90 labelled questions | Median | p95 |
| --- | ---: | ---: | ---: |
| Previous Pip rules and local Qwen | 86 | 441 ms | 1,199 ms |
| Updated Pip rules and local Qwen | 87 | 338 ms | 519 ms |
| Colibri/Laya on CPU, three threads | 66 | 561 ms | 846 ms |

The two Pip rows time full routing calls on the existing checkpoint, saved-item and general-chat questions. Laya's row times the engine's decision per record after loading. Its process took 57 seconds for the batch and peaked at 1,648 MiB working set. The measurements were taken sequentially under varying machine load. The four tested common checkpoint phrasings also resolved with the model endpoint disabled. The Desk's coding-session router has its own three output choices, so these accuracy figures apply specifically to the checkpoint corpus. [Questions](router-questions-windows.csv) · [Colibri benchmark](../../scripts/benchmark_decision_router.py) · [Engine and model choice](../borrowed/colibri.md)

A repeat with a freshly started, isolated Qwen3-0.6B Q8_0 server scored 87/90, peaked at 1,162 MiB working set, and took 2.37 s to become ready. Median and p95 routing times after startup were 280 ms and 421 ms. Pip retains its existing router. The constrained action pattern comes from the Alfred review. A shortcut explicitly taught by the user can replay through the same Windows resolver without inference, following the Atticus example. An 8 GB hardware comparison remains open. [Alfred](../borrowed/alfred.md) · [Atticus](../borrowed/atticus.md)

The Desk's read-only session classifier initially routed 7 of 18 questions correctly. Replacing single-letter labels with named choices and six short examples brought the score to 16/18. It also scored 16/18 on an additional set held out during tuning. Across all 36 calls, the median was 199 ms and p95 was 340 ms. All 12 unrelated requests stayed outside the session views. The four misses involved requests for attention. Reproduce with the local model running and `cargo test -p pip-desktop measure_session_router -- --ignored --nocapture`. [36 labelled requests](session-router.tsv)

The four attention requests missed in the model-only benchmark now resolve in the Desk before inference. The Windows browser test submits decisions, questions, confirmations and choices with the optional model switched off. It checks provider scope, unrelated instructions and the visible matching rows. A separate test exercises named providers on the model-assisted path. The installed Windows acceptance repeats the queries against the native index before and after restart. Windows x64 and ARM64 MSI and NSIS and the installed Intel Mac passed on commit `fd89479`. [Installer results](https://github.com/siddhu1716/pip/actions/runs/47309269697) · [Command-form tests](../../apps/desktop/tests/sessions.spec.ts) · [Installer acceptance](../../scripts/desk-acceptance/windows_commands.py)

## Speech

The four attention questions were spoken by two generated Windows voices at five rates. The packaged English recognizer returned 35 of 40 transcripts verbatim after punctuation and case normalization. On five clips it heard “Doesn't assistant need me” for “Does an assistant need me.” Replaying all 40 transcripts through the command form produced the expected status or provider-enrollment message, with zero model, launch or reopen calls. The 100-trial MSI battery now includes these questions. It retains 50 editor launches for comparison with earlier runs. [Installed speech trials](../../scripts/desk-acceptance/windows_voice_profile.py)

| Measurement | Observation |
| --- | --- |
| Windows system recognizer | 31 exact transcripts in 100 generated commands with the system recognizer and its default fixture format |
| Optional English Whisper, three runs | 98 exact transcripts in 100 generated commands per run. Zero of 100 comparison utterances transcribed as one of those ten commands in each run |
| Whisper latency, first run | First request 1,127 ms. Subsequent 199 requests had a 198 ms median and 324 ms p95 |
| Whisper latency, repeat during builds | First request 2,277 ms. Subsequent requests had a 293 ms median and 641 ms p95 |
| Prepare Whisper while speaking | Across three fresh worker processes, a 2.415-second synthetic “open VS Code” clip returned the correct text 884, 597 and 506 ms after simulated speech end |
| Windows text to speech, ten paired prompts | Previous PowerShell path 922 ms median. Compiled helper starting once per reply 432 ms median |
| Windows text to speech, reusable worker | Initial reply 423 ms. Nine later replies had a 5.7 ms median and 11.2 ms p95. The idle worker exited after 30 seconds |
| Packaged workers, complete repeat | Whisper first request 1,406 ms, warm p95 418 ms. The initial spoken reply took 1,700 ms, and nine subsequent replies had a 4.2 ms median and 5.7 ms p95 |

Microsoft David and Zira generated the commands at five speaking rates. The Whisper worker accepted 16 kHz mono PCM. The two misses in the repeated run involved “open that Copilot session”. Comparison utterances included a negation, a question about how to open VS Code and a valid request for a different application. The speech tests end when text or a valid complete WAV is returned. They use synthetic audio and do not time a physical microphone, speaker or visible application window. [Speech benchmark](../../apps/desktop/provider/benchmark_speech.py)

Whisper repeated “open the calculator” on all ten Calculator clips. Removing exact repetitions recovered the original app name in all ten cases. The parser preserves punctuation in application names and requires two complete copies for unfamiliar commands. “Open Notepad++. Open Notepad.” stays two distinct instructions. [Parser and regression cases](../../apps/desktop/provider/test_reader.py)

To repeat the speech test on Windows, install the English pack from **Commands and sessions → Command preferences**. From a checkout with pywin32 installed, run the following command using the helper in the installation to be tested. The benchmark generates temporary audio and does not play it.

```powershell
python apps/desktop/provider/benchmark_speech.py "C:\path\to\Pip Desk\providers\PipSpeech.exe" --engine whisper
```

The English pack downloads on request and is checked against pinned file lengths and SHA-256 hashes. Voice recordings stay local. Both recognition and reply synthesis start on demand, and each reusable worker releases its engine after 30 seconds idle. Push-to-talk sends one binary WAV when the speaker finishes. Cancelling releases the microphone and discards the recording. [Pack manifest](../../scripts/whisper_assets.py) · [Capture test](../../apps/desktop/tests/command-voice.spec.ts)

The MSI check uses the same 1.97-second synthetic Microsoft David clip on x64 and ARM64. It decodes the WAV six times with the installed speech helper after blocking outbound connections. The end-to-end test sends generated speech through the actual Desk's Talk and Finish controls and checks the visible window's executable. [Fixture](../../scripts/desk-acceptance/fixtures/open-vs-code.wav) · [Installed recognizer test](../../scripts/desk-acceptance/windows_spoken_launch.py) · [Standard-user voice test](../../scripts/desk-acceptance/windows_voice_profile.py)

With the same three recognition threads and 200 prerecorded clips, letting unused ONNX threads sleep reduced worker CPU time from 306.22 to 86.64 seconds. The batch finished in 44.79 seconds, down from 63.04 seconds. Median decoding latency fell from 278 to 203 ms and p95 from 465 to 383 ms. All 200 transcripts were identical across the two runs. CPU time measures work on the processor. Battery life has yet to be measured. [Bundled CPU settings](../../apps/desktop/provider/whisper-cpu.conf) · [Sherpa-ONNX provider configuration](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/csrc/session.cc)

In a separate run through the packaged workers, recognition peaked at 281 MiB working set and synthesis peaked at 49 MiB. Recognition returned the first transcript in 1,047 ms and subsequent transcripts at 405 ms p95. Speech synthesis returned the first WAV in 243 ms and later WAVs at 5.7 ms p95. These are worker measurements. Playback onset and the application's own memory usage are separate.

### Speaking to the Windows Desk

Two Windows voices at five rates sent 50 editor commands and 50 session questions through the actual Desk WebView, local recognizer and Rust backend on a private Windows desktop. The first build acknowledged 81 of 100. It answered all 50 session questions and missed the beginning of 19 editor requests. Waiting for the first audio buffer before showing **Listening** recovered those requests. A second check found that activating **Finish speaking** could also submit whatever had previously been typed. Giving the microphone controls explicit button types fixed the duplicate action. [Capture change](https://github.com/siddhu1716/pip/commit/6dbca7c) · [Duplicate action fix](https://github.com/siddhu1716/pip/commit/5120929)

In the final 100 trials, every editor request surfaced the Microsoft-signed VS Code window and every session question showed the expected **Needs your input** result. Each trial began with the editor closed or minimized. The observer checked that session queries left the editor minimized and counted unexpected windows. All 100 passed, with zero unintended windows and zero text-form submissions. The editor, provider data and generated audio belonged to the test. [All 100 paired trials](windows-spoken-commands.csv)

| Measurement on the 16 GB Windows laptop | Trials | Median | p95 |
| --- | ---: | ---: | ---: |
| Finish speaking to Windows launch acknowledgement, warm | 49 | 342 ms | 533 ms |
| End of speech to Windows launch acknowledgement, warm | 49 | 1,102 ms | 1,416 ms |
| End of speech to visible VS Code window, warm | 49 | 1,538 ms | 2,006 ms |
| End of speech to the requested session status | 50 | 1,096 ms | 1,274 ms |

The first cold editor launch took 3.01 seconds to acknowledge and 6.37 seconds to display its window. The remaining requests used a warm speech worker and a running editor. Timing starts at the last synthetic sample above −50 dBFS, including 0.59–0.95 seconds of generated silence before the driver presses **Finish speaking**. These data come from a local debug build with a separate application profile. The two-second dispatch target passed in this synthetic run. The p95 to a visible window was 6 ms over two seconds. Physical microphone and speaker latency still need measurement. [Speech timing method](../../scripts/desk-acceptance/windows_spoken_launch.mjs)

The unmodified production executable and speech workers from the x64 MSI then repeated all 100 trials on the same laptop. Windows Installer created a separate administrative image. The test checked both Windows application-data locations before opening the Desk and verified that the new profile started with zero enabled providers. All 50 editor commands and all 50 session questions produced the expected outcome, with zero wrong-app windows. Warm end-of-speech p95 was **1,573 ms to Windows dispatch**, **2,058 ms to the visible editor** and **1,391 ms to the requested session status**. The cold editor timings were 2.73 s to dispatch and 6.13 s to its window. The tested MSI has SHA-256 `1b566f501a4a30ea024ad1fd9f71af75455a16b41b52f45de0ed3a7679321e13`. [Per-trial MSI results](windows-spoken-commands.csv) · [x64 package build](https://github.com/siddhu1716/pip/actions/runs/47224496182/job/144675223434)

The standard-user test driver repeated the 100 requests against the same MSI on the laptop and recorded 100 correct outcomes. Its warm p95s were 1,497 ms to dispatch and 2,507 ms to a visible editor. The two runs capture the variation in window startup on this machine. [Test driver](../../scripts/desk-acceptance/windows_voice_profile.py)

A clean hosted Windows x64 VM installed the MSI normally. A disposable standard account sent 100 spoken requests through the installed Desk, with 50 per synthetic voice and 20 per speaking rate. All 50 editor launches and all 50 session queries passed. The warm p95 from speech end was 1,963 ms to dispatch and 2,417 ms to the visible editor. On this run the 200-session list reached the screen in 154 ms p95, the input-needed view in 72 ms p95, and tracker idle CPU was 0.12% of one core over 65 seconds. To repeat it, select **Run workflow → Run 100 synthetic spoken commands** in the installed Desk workflow and specify the matching package run. [Completed installer matrix](https://github.com/siddhu1716/pip/actions/runs/47232486895) · [100-trial MSI job and downloadable evidence](https://github.com/siddhu1716/pip/actions/runs/47232486895/job/144703000956)

## Session status and release qualification

A local debug build read 200 cached sessions 50 times with a p95 of 6.3 ms. This measures Rust and SQLite reads. In a separate one-session synthetic Claude profile, initial discovery took 5.5 s and an unchanged refresh took 441 ms, including helper startup. The repeat avoided the SDK import and transcript reads. [Index benchmark](../../crates/pip-core/tests/sessions.rs) · [Installed discovery fixtures](../../scripts/desk-acceptance/windows_commands.py)

An unchanged 200-session fixture used 1.34 CPU seconds in four reader processes per refresh. At one refresh every 30 seconds that alone would consume 4.48% of one core. Windows now checks directory change notifications before starting a reader, reconciles periodically, and continues to poll a reachable Codex CLI for live status. A manual refresh reads every enabled provider. The installed check measures the entire Desk process job for 65 seconds with four enabled sources. [Windows change notifications](../../apps/desktop/src-tauri/src/provider_watch.rs) · [CPU measurement](../../scripts/desk-acceptance/windows_commands.py)

Three installed provider CLIs created real conversations in disposable profiles using a loopback test model. For each, Pip found two externally started sessions with the same title in separate projects. Codex CLI 0.171.0-alpha.13.2 returned the same two IDs through its own list and through two independent Pip reads. The independent runtime reported unverified status. Claude Code 2.1.332 and Copilot CLI 1.0.119 both showed **Turn finished**. Resuming by the ID Pip indexed advanced the original conversation in each CLI. All tests used synthetic messages and left the signed-in profiles untouched. The initial VS Code checks used a separate fixture with editor-created and shared IDs. [Codex runtime test](../../scripts/desk-acceptance/codex_history.py) · [Claude and Copilot CLI test](../../scripts/desk-acceptance/cli_history.py)

On Windows with VS Code 1.149.0, a disposable signed-out profile forked two imported conversations into its local history. Pip discovered both as **Turn finished**. After the editor quit, each workspace link opened a fresh editor process. Exporting the active chat confirmed its original question and reply in both cases. The test passes the link to VS Code's protocol handler through its command line so the user's default editor profile stays separate. Run `cargo test --release -p pip-platform --lib reopen_two_editor_created_conversations -- --ignored --nocapture` on a Windows PC with VS Code and Python installed. A signed-in Copilot permission request, interruption and reconnect remain separate live checks. [Real editor test](../../scripts/desk-acceptance/editor_history.py) · [VS Code session management](https://code.visualstudio.com/docs/agents/run/sessions/manage-sessions)

When a Copilot CLI and editor record share an ID, the Desk shows one status and retains both reopen destinations. Asking specifically for Copilot in VS Code uses its editor record even if the CLI supplied the latest permission event. The reader also recognizes local UUID addresses from VS Code's `agent-host-copilotcli` harness and ignores untitled drafts. The harness address and shared-session routing are covered by fixtures. [Provider tests](../../apps/desktop/provider/test_reader.py) · [Identity and revocation tests](../../crates/pip-core/tests/sessions.rs)

All five installation checks passed for application commit `5120929`. The Windows x64 MSI displayed all 200 sessions in 124 ms p95 and the sessions needing input in 56 ms p95 (25 trials each). With all four sources enabled, the Desk and its children used 0.19% of one CPU core over 65 seconds and started zero child processes during that interval. Windows x64 Paint and native ARM64 Edge both displayed the recovered image in a real window. The universal Mac package passed the installed Intel Mac workflow. [All five installations](https://github.com/siddhu1716/pip/actions/runs/47232490603) · [Windows x64 MSI evidence](https://github.com/siddhu1716/pip/actions/runs/47232490603/job/144702996800) · [Windows ARM64 viewer evidence](https://github.com/siddhu1716/pip/actions/runs/47232486895/job/144703000819)

The remaining physical acceptance covers 100 utterances from multiple people, wrong-app launches, end of speech to dispatch, dispatch to visible window, and audible feedback onset. Hands-free wake has a separate two-microphone test. Live provider-account tests must also confirm return to the original conversation, including sessions started outside Pip. The desktop target remains warm launch p95 below two seconds, at least 95% correct outcomes and zero wrong-app launches. [Windows work loop](../windows-work-loop.md)
