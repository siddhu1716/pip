# OpenJarvis desktop packaging

Reviewed upstream revision `aa0faf8d7821464b5860cb6fc656e1ebe5951b86`. Its Tauri configuration points at the built web assets, runs a frontend build before bundling and carries OS-specific packaging settings. The relevant pattern for Sprint 0 is a single frontend build consumed by each native package. [Configuration](https://github.com/open-jarvis/OpenJarvis/blob/aa0faf8d7821464b5860cb6fc656e1ebe5951b86/frontend/src-tauri/tauri.conf.json) · [Apache-2.0 licence](https://github.com/open-jarvis/OpenJarvis/blob/aa0faf8d7821464b5860cb6fc656e1ebe5951b86/LICENSE)

Pip will write its own configuration and permissions around its SQLite core. Both installers must open the same offline Desk. The first screenshot round trip requires no inference service. Review model provisioning as a separate change with its own download and integrity tests. No upstream code was imported.
