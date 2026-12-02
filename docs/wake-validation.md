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

Only one physical input was available for this release. The original two speaker-to-built-in-mic probes missed both phrases. The new model still needs a two-microphone session with natural speech and representative background audio to qualify sensitivity, false activations per hour and end-to-end wake latency.

[Upstream English model and keyword spotting documentation](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html) · [Per-clip results](validation/wake-windows.csv)
