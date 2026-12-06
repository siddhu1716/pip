# Windows speech and session reader

Pip Desk bundles a private CPython runtime for local session metadata and optional speech recognition. The Windows installation includes CPython's LICENSE.txt under providers and the installed wheels' distribution metadata, notices and license files under providers/packages. The build copies the runtime and its declared dependencies from the build environment and isolates its import path from user projects.

The Claude Agent SDK (MIT) supplies local session listing. PyYAML (MIT) reads Copilot CLI workspace metadata. Sherpa-ONNX (Apache-2.0) supplies optional CPU inference. The build excludes the Claude agent executable. The separately provisioned Whisper tiny.en pack uses the existing verified model manifest. Windows supplies System.Speech and signed operating system voices.

The typed routing and explicit shortcut behavior were implemented for Pip. Upstream reviews and immutable source references are recorded in [Alfred](docs/borrowed/alfred.md), [Atticus](docs/borrowed/atticus.md), [KuroCat](docs/borrowed/kurocat.md) and [Colibri](docs/borrowed/colibri.md).

# Phone pairing code

The Desk draws the phone pairing QR code with [uqr](https://github.com/unjs/uqr) 0.1.3 (MIT), which has no dependencies and is bundled into the Desk interface.

# Phone receiver

Pip Desk receives from paired phones over [rustls](https://github.com/rustls/rustls) 0.23 (Apache-2.0, ISC or MIT) with the [ring](https://github.com/briansmith/ring) 0.17 provider (Apache-2.0 and ISC). It creates its certificate with [rcgen](https://github.com/rustls/rcgen) 0.14 (MIT or Apache-2.0) and reads requests with [httparse](https://github.com/seanmonstar/httparse) 1 (MIT or Apache-2.0). These compile in rustls-webpki (ISC), untrusted (ISC), subtle (BSD-3-Clause), yasna (MIT or Apache-2.0) and getrandom 0.2 (MIT or Apache-2.0).

# Circle shortcut

Pip Desk registers its circle shortcut with [tauri-plugin-global-shortcut](https://github.com/tauri-apps/plugins-workspace) 2.4 (MIT or Apache-2.0) and [global-hotkey](https://github.com/tauri-apps/global-hotkey) 0.8 (MIT or Apache-2.0). These compile in keyboard-types 0.7 (MIT or Apache-2.0) and, on Windows, windows-sys 0.59 (MIT or Apache-2.0). The shortcut only reports its own key combination. It doesn't read other typing.

# Optional LearnKit memory

Pip Desk can use [LearnKit](https://github.com/siddhu1716/LearnKit) (Apache-2.0) when the user installs it separately, for example with `pipx install "learnkit-ai[coding-agents]"`. Pip runs its `learnkit` command and includes none of its code.

# Contributor guidelines

The "Coding guidelines" section of [AGENTS.md](AGENTS.md) reproduces [CLAUDE.md from multica-ai/andrej-karpathy-skills at 2c60614](https://github.com/multica-ai/andrej-karpathy-skills/blob/2c606141936f1eeef17fa3043a72095b4765b9c2/CLAUDE.md). The upstream README states that the project is licensed under MIT. The repository at that commit has no separate LICENSE file or copyright line.
