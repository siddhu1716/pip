# What Pip can learn from Taby's Windows voice stack

On December 3, 2026 we inspected the installed Windows copy of Taby 1.0.14 with REA 6.4.0. We read the packaged Electron application and its bundled wake assets. No Taby account, microphone, cloud request or running Taby session was involved. Static inspection identifies available code paths. The active settings, selected voice and performance on a particular laptop require runtime evidence. [REA](https://github.com/morluto/rea) · [Taby’s description of local processing](https://www.heytaby.com/local)

| Stage | Evidence in Taby 1.0.14 for Windows | Implication for Pip |
| --- | --- | --- |
| Wake phrase | The wake worker loads a speech embedding model and a dedicated Hey Taby ONNX classifier. The worker supports a second verification step against enrolled phrase examples. The installation includes `speech_embedding.onnx`, `hey_taby.onnx` and `verifier.json`. | This Windows build implements its own local wake path. A dedicated phrase model is worth comparing with Pip’s current keyword spotter using the same human-voice trials. |
| Dictation | The model registry and local router include Parakeet, Canary and Whisper Small. The Parakeet worker builds features and decodes encoder output into words. Model installation and language affect routing. | Compare local dictation engines on real follow-up questions after the wake detector releases the mic. Count missed words and measure time to final text separately from wake latency. |
| Voice | The local voice router can choose Kokoro or Supertonic by voice and language. The Kokoro provider returns audio and phoneme timing. | Keep Pip’s existing Piper voice and Windows fallback. Evaluate another voice only if it improves intelligibility or time to first audible speech on the target laptop. |

Direct evidence came from `dist/main/wake-word/compose.js`, `wake-word-worker-source.js`, `listen-models.js`, `local-listen-router.js`, `parakeet-worker-source.js`, `local-voice-router.js` and `kokoro-tts-provider.js`. The installed `resources/app.asar` SHA-256 was `2dca67552898cbb2d44139839fc3f426060c97cb2705d3062be27df390681957`. The REA JavaScript analysis covered the selected speech modules. Its evidence ID was `ev_9ba6a1f9d2ec862011d3756bd5f033a2156e682f88269e7efb39979b09457d2f`. Taby also documents Parakeet dictation publicly. [Taby dictation](https://www.heytaby.com/speech-to-text)

## The first-run flow

REA 6.4.0 traced the onboarding service, voice initialization, step analytics and desktop contracts in the installed Taby 1.0.14 package. Its active sequence is **Hello → Brain → Allow → Desk → Open → Aloud**. The renderer’s setup copy also asks for three repetitions of the wake phrase. This was a package inspection. We did not sign into Taby or measure its recognition accuracy. REA evidence ID `ev_2139aae9b52142be0156bd817a50202f970844ee2bd72a8587a9d62f1ebe98cc`. [Taby](https://www.heytaby.com/)

Pip’s first run introduces Sprout, checks the microphone, offers on-demand screen help, verifies three “Hey Pip” takes locally, previews a voice, and lets the person try a real request. Wake listening is opt-in. The stored practice result is a count of recognized takes. Raw recordings are discarded. The desktop uses the chosen voice for future spoken replies. Local choices include installed system voices. Cloud choices send the reply text to OpenAI using the person’s key. The cloud setting applies to desktop speech. [OpenAI speech API](https://developers.openai.com/api/docs/guides/text-to-speech/)

The compact listening and reply surface takes a cue from Dexter. Kami’s conversational interface informed the editable first request. Sprout’s artwork, screens and desktop actions are Pip’s own. [Dexter](https://dextercopilot.ai/) · [Kami](https://kami.so/)

## Open-source implementations to compare

- **Wake detection.** Pip currently uses sherpa-onnx. openWakeWord offers a comparison with shared audio features, phrase-specific classifiers and optional custom verification. Use identical audio on both and measure false wakes on names such as “Tip” as well as missed commands. [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) · [openWakeWord](https://github.com/dscripka/openWakeWord)
- **Speech to text.** whisper.cpp runs Whisper locally, including on CPU, and can accept 16-bit WAV input. It is a candidate for an offline dictation comparison against Pip’s Windows recognizer. [whisper.cpp](https://github.com/ggml-org/whisper.cpp)
- **Text to speech.** Piper turns text into phonemes and synthesizes a waveform locally. Pip already uses it and now recovers from a damaged optional voice pack or interrupted synthesis. [Piper](https://github.com/OHF-Voice/piper1-gpl)
- **Laptop and device boundary.** The Wyoming voice pipeline separates wake, dictation and synthesis services. This is a working reference for an ESP32 that captures and plays audio while the paired laptop runs inference. [Home Assistant Wyoming integration](https://www.home-assistant.io/integrations/wyoming/)

The first acceptance check is a human saying both phrases to the updated Pip in the room where it will be used. Preserve push-to-talk as the working voice entry point. If the acoustic miss persists, compare model candidates against the same utterances and ordinary conversation before changing the default. [Measured Pip wake results](wake-validation.md)
