# Dexter's Windows voice workflow

The supplied December 3, 2026 installer identifies itself as Dexter 3.5.3. The Electron package inside reports the same version. Dexter is a streaming copilot that accepts typed or spoken commands and can use connected tools such as OBS. Its website describes voice as a paid feature and typed commands as available on every plan. [Dexter product and FAQ](https://dextercopilot.ai/)

| Question | Evidence from the shipped Windows package |
| --- | --- |
| What hears “Hey Dexter”? | An audio worklet feeds a dedicated worker that loads a bundled wake-phrase ONNX model using WebAssembly. The model configuration uses 16 kHz audio, a rolling 1.6-second window, an 80 ms hop, two consecutive qualifying scores and a 1.5-second delay before another detection. The client can override the score threshold. Those parameters belong to Dexter's trained model. |
| How does it recognize speech? | A separate speech worker receives the bundled Silero voice activity model. This identifies speech. One transcription path in the main process sends audio chunks to OpenAI Realtime and requests English transcription with `gpt-4o-transcribe`. The code also references a local Whisper CLI and English base model. Neither referenced file appears in the installer payload or its Electron archive. |
| What produces the spoken reply? | The real-time transport worker accepts successive audio chunks. The renderer associates them with the current response and checks mute and cancellation state before playback. This establishes a streamed reply path. The installed package alone cannot identify the synthesis voice or model selected for a user's account. |
| What does the user see? | The notch view changes presentation across listening, thinking and speaking. It can keep a compact strip visible during a voice turn and show a work state when an operation runs longer. |

**Design decision for Pip.** Treat hearing the wake phrase, finding the end of the question, transcribing it and playing the reply as independently measurable steps. Preserve typed and push-to-talk input when a step fails. Dexter's packaged classifier was trained for a different phrase. Setting Pip's threshold to Dexter's number would give no evidence about how well Pip hears “Hey Pip.” A compact listening or thinking indicator can expose a late step without opening the full desk. [Pip's measured wake results](wake-validation.md) · [Taby's local voice design](voice-stack-review.md)

## Evidence and limits

The installer was inspected statically. Its embedded 7z payload was located and checked against its archive header CRCs. We inventoried the contained Electron archive, verified its internal hashes for the selected frontend bundle, main process, model configuration and two ONNX models, and read the relevant workers and routing branches. No Dexter account, installer execution, microphone or recorded user session was involved. Installed runtime settings, actual network traffic, model quality and latency remain unmeasured. Dexter's privacy policy describes possible service-provider processing. [Dexter privacy policy](https://dextercopilot.ai/privacy-policy)

| Record | SHA-256 or REA evidence ID |
| --- | --- |
| Supplied Windows installer | `498b1a1cdf93d0f972f981b40083b91b9ac93dffe92d3bba4c9b1e4fc1578b9f` |
| Packaged `resources/app.asar` | `a112edf5b501b6abd8529c2ad3e4aa329d46fae96f0240fd074992c61f921273` |
| REA inspection of the installer PE resources | `ev_b6c14b92d18433dfe14639a1976deba5e4f57f2566757325f4887200570c153c` |
| REA analysis of the selected Electron transport worker, capture worklet and package metadata | `ev_1a7ade4d871bcbc6c058ff91e794adb929312adc56f8c05dc36394187e579f32` |

The main-process and renderer findings above also use direct reading of the corresponding archived modules. The REA JavaScript record covers the selected worker and worklet only. [REA tooling](https://github.com/morluto/rea)
