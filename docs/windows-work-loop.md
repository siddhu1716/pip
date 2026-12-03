# Bring your Windows library into Pip Desk

Pip Desk 0.2 adds local profile import, project checkpoints and a focus timer to the shared desktop app. Install the Windows build for your architecture. Your earlier Desk screenshots remain available when the 0.1 profile opens in 0.2. The development installers and their verification results are linked on the [shared pull request](https://github.com/siddhu1716/pip/pull/6).

## Import and resume

1. Open **Profile import** and review the confirmation. Choose your old Pip folder. On Windows, the native picker starts in the standard legacy folder when it exists. You can also choose a separate copy of that folder.
2. Pip backs up the original journal and its referenced media locally. Once the import finishes, search by a reason, project or words from a saved item. A note shows its text. **Open original** opens a local media copy. **Open link** asks your default browser to visit a saved web address.
3. In **Project work**, enter a project and its next step, then choose **Save checkpoint**. To return later, choose the saved project and **Resume checkpoint**. The resumed card shows the next step.
4. Choose the focus duration and **Start focus**. Pip keeps the original checkpoint and deadline even if you quit, work offline or save a newer checkpoint. Reopen the app to see the remaining time or completion. **Finish focus** ends the session early.

## Recovery and privacy

The import reads the selected source and publishes its records in one transaction. A missing or changed original stops the import. The error identifies the affected file so you can restore it and retry. Repeating a successful import of the same folder reuses that snapshot. To read later changes from the old app, undo that snapshot and import again.

Choose **Undo import**, then **Confirm rollback**, to remove the imported snapshot from the Desk. Your source folder, local backup and work created independently in the new Desk stay available. Checkpoint ancestors required by a newer checkpoint or focus session are retained. To use the backup with the legacy app or reimport it, copy its complete named folder to a separate location first. Windows stores the named backup under `%APPDATA%\app.pipcompanion.desk\legacy-backups`.

The backup includes the original SQLite journal, which can contain old settings and pairing data. Keep it in your local account. The new active library imports saved content, provenance and checkpoint history. Eligible focus state follows its checkpoint. Saved content and verified media have their own active copy. Credentials, cloud connections, microphone permissions and phone pairing require separate setup. [Memory schema](memory-schema.md)

## Windows verification

The installed checks use a disposable legacy profile, the system picker and a real viewer. They exercise import, restart, moving the source, offline search, checkpoint resume, early focus completion, expiry after a restart and rollback. Windows x64 and ARM64 have separate NSIS and MSI jobs. Each job checks the installed executable and running architecture. The Windows measurements separate process launch, first usable control, visible search results, and idle CPU for Pip plus its WebView2 processes. The Rust benchmark also times 50 literal queries against 200 distinct saved images. These measurements cover exact retrieval. The semantic retrieval evaluation belongs to Sprint 1. [Installer and measurement harness](../scripts/desk-acceptance/windows.py) · [Rust benchmark](../crates/pip-core/tests/search_latency.rs)
