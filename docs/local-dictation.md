# English push-to-talk with local Whisper

Open **Saves → Memory controls → Dictation engine → Whisper tiny.en · English**. The first selection offers a 104 MB download. Pip checks all three files against pinned SHA-256 digests before saving the preference in this profile. Select **Windows speech** in the same menu to switch back. The model files can be shared by other profiles on the same Windows account.

With Whisper selected, **Dictate**, **Ask aloud** and short voice requests from paired phones or robots use the laptop CPU. Whisper handles complete 16 kHz, mono, 16-bit PCM recordings up to 30 seconds, including imported WAV files in that format. Other recordings go to Windows speech. A failed model worker also hands the original recording to Windows. Wake detection and the hands-free follow-up recognizer retain their own separate paths.

Push-to-talk audio travels in memory to a short-lived recognizer. Cancelling a desktop question or pausing capture during desktop dictation stops its worker. With the pack installed, recognition runs without an API key, internet connection or per-question charge. Meeting recordings already explicitly saved by the user keep their normal behavior.

For offline provisioning, run this once while connected, then select Whisper in the menu. Setup verifies sizes and hashes again on a repeat run.

```powershell
.venv\Scripts\python.exe scripts\setup_dictation.py
```

## Model and measurements

The pack uses the int8 ONNX encoder and decoder of OpenAI Whisper tiny.en, plus its English token list. They total 103,627,191 bytes at revision `d026532c022fa99fd789d6b32446a1df7b6bfc43`. OpenAI publishes the Whisper code and weights under MIT. Pip runs the converted model with its existing Apache-2.0 sherpa-onnx dependency. [Whisper license](https://github.com/openai/whisper#license) · [Pinned ONNX files](https://huggingface.co/csukuangfj/sherpa-onnx-whisper-tiny.en/tree/d026532c022fa99fd789d6b32446a1df7b6bfc43) · [sherpa-onnx instructions](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/whisper/tiny.en.html)

On the Windows laptop on December 3, 2026, three separate Whisper workers transcribed the existing 1.99-second question fixture as “Where did I leave off?” in 2.53, 1.86 and 1.80 seconds. Three interleaved Windows speech runs returned the same words in 1.89, 1.16 and 1.34 seconds. These wall-clock times include process startup, model loading and recognition. This single recording establishes the integration and gives a reproducible cost estimate. It leaves real-room accuracy, performance across accents and longer turns unqualified. [Test recording](../tests/fixtures/wake/question.wav)

### Eight human readers

We took the first eligible utterance from each of the first eight distinct speakers in LibriSpeech `test-clean.tar.gz` archive order. An eligible clip had one 16 kHz channel and lasted 2–6 seconds. Both engines received the same losslessly decoded PCM through Pip's transcription entry point. Engine order alternated across speakers. Each engine began with a fresh process. Whisper ran with Windows fallback disabled for the measurement. [LibriSpeech test-clean and reference transcripts](https://www.openslr.org/12/)

| Utterance | Reference words | Whisper word errors | Windows word errors |
| --- | ---: | ---: | ---: |
| 6930-75918-0000 | 8 | 1 | 4 |
| 1320-122617-0026 | 15 | 0 | 3 |
| 5639-40744-0011 | 9 | 0 | 3 |
| 260-123440-0018 | 10 | 1 | 5 |
| 7729-102255-0012 | 10 | 0 | 1 |
| 2094-142345-0045 | 8 | 2 | 4 |
| 3575-170457-0001 | 9 | 0 | 8 |
| 7127-75947-0011 | 9 | 0 | 2 |

Across 28.725 seconds of read English and 78 reference words, Whisper made **4 word errors (5.1%)** and Windows made **30 (38.5%)**. The median wait from submission to final text was **2.62 seconds for Whisper** and **1.71 seconds for Windows**. Word error rate counts substitutions, insertions and deletions after lowercasing, removing apostrophes and splitting at other punctuation. This small, fixed sample favors Whisper for accuracy and Windows for response time on this laptop. Hands-free wake, spontaneous conversations and the user's microphone require separate measurements.
