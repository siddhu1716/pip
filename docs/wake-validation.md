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

A later 45-second spoken check on the reconnected wired microphone reached −11.3 dBFS and registered zero wakes on v0.4.9. Both inputs were closed after testing. No room audio was saved.

The next desktop revision fixes cancellation when stereo inputs carry opposite polarity. Both known-positive clips were recognized through the corrected stereo input path. Replaying all 600 published WAVs preserved every previous decision and detection time. The channel relationship during the earlier human check is unknown. A new spoken check on the updated desktop is still needed to establish whether it helps this microphone. [Windows speech implementation review](voice-stack-review.md)

## Checking the input beside Sprout

Right-click Sprout and choose **Check microphone…**. Opening the window leaves the check off. **Start 15-second check** opens the Windows default input and displays its name. The meter shows the level of the same mono audio blocks the local detector receives. A moving meter shows that sound reached Pip. The separate phrase result shows whether the model recognized a wake command. The check stores neither audio nor a transcript.

The desktop acceptance test opens this panel through Sprout’s menu and supplies labelled WAVs at the audio input. It checks a recognized phrase, a similar-sounding non-command, silence, the time limit, manual stop, privacy pause, window close and the user's previous wake preference. These file-driven checks do not contribute to the physical accuracy or latency measurements above.

[Upstream English model and keyword spotting documentation](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html) · [Per-clip results](validation/wake-windows.csv)

## False wakes on words other than the wake phrase

### Similar names and words

When two Windows voices spoke 24 deliberately similar phrases at three speeds, the released detector woke **50 times across 144 non-commands**. Examples included “Hey Pippa” and “Hello Pippin.” It recognized 10 of the 12 exact wake-phrase controls from the same recording session. The original 400 negative fixtures and the English audiobook recordings did not cover this concentration of similar words. Someone using Pip around people with similar names may experience accidental activations. [Every phrase and decision](validation/wake-neighbours-windows.csv)

### Choosing a wake filter

Right-click Sprout, open **Check microphone…** and select **Use Careful wake filter** if similar names wake the pet. **Compare both filters** checks one input with both settings. Say one phrase once. Each filter reports whether it detected a wake during the same check. The comparison stops once both respond or after 15 seconds of input. The preference stays in the local profile. Changing it leaves wake listening off when it was already off. The check saves no recording or voiceprint.

| Local wake filter | Correct wake phrases | False wakes on original 400 negatives | False wakes on 144 similar names | p95 from phrase end to detector decision |
| --- | --- | --- | --- | --- |
| Standard (default) | 183/200 | 0 | 50 | 641 ms |
| Careful | 181/200 | 0 | 22 | 713 ms |

Standard waits for one blank output after the keyword. Careful waits for three and feeds the detector smaller audio blocks. Both use Pip’s installed English keyword model. [Upstream keyword settings](https://k2-fsa.github.io/sherpa/onnx/c-api/html/structSherpaOnnxKeywordSpotterConfig.html)

The 600 original files were replayed through both settings. The similar-name figures come from the earlier tuning run using those same configurations on two synthetic voices. Microphone acoustics, device delay and the time until Sprout displays its prompt are outside these numbers. If the microphone is missing genuine commands, keep Standard. Physical recognition and the 700 ms live latency target remain open. [Per-phrase comparison](validation/wake-filter-neighbours-windows.csv)

An earlier experiment with no trailing blank reduced end-to-prompt p95 to 676 ms and triggered one additional “Hey Pippa” recording.

The Careful file-input benchmark accepts the published fixtures.

```powershell
.venv\Scripts\python.exe scripts\qualify_wake.py .\wake-fixtures\manifest.csv --mode file --engine keyword --wake-filter careful --results .\wake-careful.jsonl
```

```powershell
.venv\Scripts\python.exe scripts\benchmark_wake_neighbours.py --output wake-neighbours.csv
```

### Audiobook speech

Pip processed all 5,559 recordings in the LibriSpeech test-clean and test-other sets. Their transcripts contained zero instances of either wake phrase. The released keyword detector produced **zero false wakes in 10.75 hours of unique recorded speech**. It also produced zero when each subset played as one continuous input with a quarter-second gap between recordings. This second pass contained the same speech and lasted 11.13 hours including gaps. [Dataset and authors](https://www.openslr.org/12/) · [Publisher checksums](https://www.openslr.org/resources/12/md5sum.txt) · [Measured durations and detector hashes](validation/wake-audiobooks-windows.json)

For that recorded-speech condition, zero events in 10.75 hours gives a one-sided 95% upper bound of 0.28 false wakes per hour under a constant-rate Poisson model. Real rooms, laptop speakers, meetings and microphones have different acoustics. The two-microphone results above remain the evidence for live use.

To reproduce, download the original two test archives from OpenSLR. The optional benchmark uses SoundFile to decode their FLAC audio. Install it in the test environment, then run the commands below for each archive. The individual-recording mode can resume from its trial log.

```powershell
.venv\Scripts\python.exe -m pip install soundfile==0.13.1
.venv\Scripts\python.exe scripts\benchmark_wake_speech.py .\test-clean.tar.gz --results .\speech-results
.venv\Scripts\python.exe scripts\benchmark_wake_speech.py .\test-clean.tar.gz --results .\speech-results --continuous
```

## Time until Sprout shows the question prompt

The desktop replayed the 200 labelled positive WAVs at their original pace. After recognizing a phrase, Pip handed the turn to Windows dictation with a recorded follow-up question. The timer stopped when Sprout’s listening prompt was mapped in the desktop event loop. These timings include model lookahead, the worker handoff and the UI update. Audio hardware and physical display refresh were outside the measurement.

| Successful phrase timings | v0.4.6 median / p95 | Updated desktop median / p95 |
| --- | --- | --- |
| Labelled phrase end to visible prompt | 622 / 766 ms | 588 / 742 ms |
| Detector decision to visible prompt | 106 / 151 ms | 65 / 95 ms |

Both runs detected the same 183/200 phrases. The updated laptop app checks the wake queue every 20 ms while wake listening is active. In four one-minute runs with a silent, paced test input, the desktop used 5.0% and 5.7% of one CPU core with the previous queue and 6.2% and 6.5% with the faster checks. These figures exclude the separate detector and dictation processes. The 742 ms end-to-prompt p95 still exceeds the 700 ms target even with file input. [Matched per-phrase measurements](validation/wake-prompt-windows.csv)

```powershell
.venv\Scripts\python.exe scripts\benchmark_wake_prompt.py run .\wake-fixtures\manifest.csv --output .\wake-prompt.jsonl
```
