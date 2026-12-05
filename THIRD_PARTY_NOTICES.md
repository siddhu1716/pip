# Windows speech and session reader

Pip Desk bundles a private CPython runtime for local session metadata and optional speech recognition. The Windows installation includes CPython's LICENSE.txt under providers and the installed wheels' distribution metadata, notices and license files under providers/packages. The build copies the runtime and its declared dependencies from the build environment and isolates its import path from user projects.

The Claude Agent SDK (MIT) supplies local session listing. PyYAML (MIT) reads Copilot CLI workspace metadata. Sherpa-ONNX (Apache-2.0) supplies optional CPU inference. The build excludes the Claude agent executable. The separately provisioned Whisper tiny.en pack uses the existing verified model manifest. Windows supplies System.Speech and signed operating system voices.

The typed routing and explicit shortcut behavior were implemented for Pip. Upstream reviews and immutable source references are recorded in [Alfred](docs/borrowed/alfred.md), [Atticus](docs/borrowed/atticus.md), [KuroCat](docs/borrowed/kurocat.md) and [Colibri](docs/borrowed/colibri.md).

# Contributor guidelines

The "Coding guidelines" section of [AGENTS.md](AGENTS.md) reproduces [CLAUDE.md from multica-ai/andrej-karpathy-skills at 2c60614](https://github.com/multica-ai/andrej-karpathy-skills/blob/2c606141936f1eeef17fa3043a72095b4765b9c2/CLAUDE.md). The upstream README states that the project is licensed under MIT. The repository at that commit has no separate LICENSE file or copyright line.
