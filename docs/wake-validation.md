# Wake-word validation on Windows

Pip v0.4.2 listens for “Hey Pip” and “Hello Pip” with a local English keyword model when the wake pack is installed. Windows dictation opens its microphone for the follow-up question after the detector releases its input. Wake listening is opt-in. Capture pause and app exit stop both workers. Normal listening writes no raw microphone audio to disk.

## Recorded-input results

The fixture set contains 600 unique 16 kHz WAVs. Two Windows synthesizer voices spoke each wake phrase across five rates, with varied level, leading silence and background sound. The negatives contain 150 similar-sounding phrases, 150 other utterances and 100 generated noise clips. Rebuilding the corpus twice on this machine produced the same 600 WAV hashes.

| Fixture group | Correct decisions |
| --- | --- |
| Hey Pip | 84 / 100 |
| Hello Pip | 99 / 100 |
| Similar-sounding negatives | 150 / 150 |
| Other speech | 150 / 150 |
| Noise | 100 / 100 |

**183 of 200 wake phrases were detected (91.5%).** The released Windows-grammar detector scored 59/200 in the initial file replay, with zero detections on the same 400 negatives. Seventeen misses remain in the keyword model, including 16 for “Hey Pip.” These are synthetic English voices. The negative clips contain only 15 minutes of audio.

The 95th percentile audio position at a successful model decision was 641 ms after the labelled phrase end. That number measures how much file audio the model needed. Physical microphone, driver, scheduling and UI delays are additional. A physical false-activation rate per hour requires measured microphone exposure.

For both wake phrases, a separate Windows desktop run passed a recorded question through the detector, native dictation, project checkpoint and Piper speech output. Pip transcribed “Where did I leave off” and generated a WAV containing the expected project and next step. The test redirected the speaker output to a WAV sink and used a temporary profile.

## Run it again

Run **Set up Pip.cmd** on Windows for the dependencies and checksum-pinned model. The wake pack downloads a 17.6 MB upstream archive and extracts 5.25 MB of inference files. Existing installations can run the two setup commands below. Model setup and file-based qualification do not open the microphone.

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.venv\Scripts\python.exe scripts\setup_wake.py
.venv\Scripts\python.exe scripts\make_wake_trials.py .\wake-fixtures
.venv\Scripts\python.exe scripts\qualify_wake.py .\wake-fixtures\manifest.csv --mode file --engine keyword --jobs 2 --results .\wake-file.jsonl
```

To replay the exact measured audio, extract the [600 labelled WAVs](https://github.com/siddhu1716/pip/releases/download/v0.4.2/Pip-Wake-Fixtures.zip) into the wake-fixtures directory and skip generation. The generator requires an installed English Windows speech voice. Matching the two reported voices requires Microsoft David Desktop and Microsoft Zira Desktop. The manifest identifies the voice, rate, expected outcome, timing and SHA-256 of each WAV. Keep the generated files outside your Pip memory profile.

To run **physical acoustic qualification**, select the intended Windows input and speaker output. The next command plays the labelled clips aloud, listens through that input, and records detections and timing. Press Ctrl+C to stop. The harness resumes completed trials when run again with the same manifest, engine and results file.

```powershell
.venv\Scripts\python.exe scripts\qualify_wake.py .\wake-fixtures\manifest.csv --mode microphone --engine keyword --mic "Built-in array" --results .\wake-room.jsonl
```

Repeat using the second physical microphone and the same results file. The harness identifies the actual input endpoint independently of the descriptive label. Keep file-input and microphone results in separate files. Preserving the manifest and foreground speech/noise conditions makes the comparison reproducible.

## Live microphone follow-up

On December 3, 2026 the wired Senary microphone and built-in Intel array opened as two distinct Windows audio inputs. The laptop speakers played the three labelled clips below once while both inputs fed the released keyword model. The listener used the same 16 kHz channel mix, 640-frame blocks and detection function as the desktop. The operator confirmed hearing the clips from the laptop speakers.

| Clip | Direct WAV input | Wired microphone | Built-in array |
| --- | --- | --- | --- |
| `pip-008` · Hey Pip | Wake | Missed | Missed |
| `pip-013` · Hello Pip | Wake | Missed | Missed |
| `pip-003` · hello tip | No wake | No wake | No wake |

During a separate 40-second check the operator confirmed speaking the wake phrases. Neither input produced a detection. The highest 40 ms level was −14.6 dBFS at the wired input and −54.2 dBFS at the array. Those measurements establish that sound reached the inputs. They do not identify which sound or word caused the peaks. The diagnostic retained event counts and signal levels only.

A later two-clip replay on the array compared standard and Windows raw capture at the same time. Peak block level rose from −58.9 to −32.0 dBFS in raw mode. Both streams missed both phrases. The wired endpoint was unavailable for that comparison. Pip's shipping sensitivity and Windows audio settings were unchanged.

The earlier synthetic results still describe file input. The live samples leave sensitivity, false activations per hour and p95 trigger latency unqualified. The 600-clip physical run is pending a repeatable acoustic path.

## Checking the input beside Sprout

Right-click Sprout and choose **Check microphone…**. Opening the window leaves the check off. **Start 15-second check** opens the Windows default input and displays its name. The meter shows the level of the same mono audio blocks the local detector receives. A moving meter shows that sound reached Pip. The separate phrase result shows whether the model recognized a wake command. The check stores neither audio nor a transcript.

The desktop acceptance test opens this panel through Sprout’s menu and supplies labelled WAVs at the audio input. It checks a recognized phrase, a similar-sounding non-command, silence, the time limit, manual stop, privacy pause, window close and the user's previous wake preference. These file-driven checks do not contribute to the physical accuracy or latency measurements above.

[Upstream English model and keyword spotting documentation](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html) · [Per-clip results](validation/wake-windows.csv)
