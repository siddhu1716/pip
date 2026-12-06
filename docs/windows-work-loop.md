# Use Pip Desk on Windows

Pip Desk 0.3 adds spoken commands and a shared view of your Windows coding sessions. It also opens your existing screenshot library, project checkpoints and focus timer. [Installers and verification](https://github.com/siddhu1716/pip/pull/6)

## Talk to Pip

1. Select **Commands and sessions**. Type **Open VS Code** or **Open Downloads**, or choose **Talk**, wait for **Listening**, speak and choose **Finish speaking**. Both commands run locally. To hear Pip's response, select **Read replies aloud with a local voice**.
2. For the more accurate English recognizer, open **Command preferences** and install the English Whisper pack. With **Automatic** selected, Pip uses the pack as soon as it is ready.
3. Enable the coding tools you use. Pip looks for their local sessions across projects. Optional provider hooks add live status where supported. Ask **Which of my coding sessions need me?** to see permission and input requests. **Turn finished** means the assistant finished a reply. **Task complete** requires an explicit completion signal. [Windows measurements and provider coverage](validation/windows-command-performance.md)
4. Every status shows when Pip last observed it. Where Claude Code writes its own status files, Pip uses them: a prompt that fires no hook shows **Needs your input**, and a session whose process ended mid-turn shows **Interrupted**. Pip stops calling a session **Working** after 30 minutes without news and shows **Status unavailable** with the age instead. A waiting prompt keeps showing until it is answered.
5. With Codex sessions enabled, the session list also shows each Codex usage window, for example **Codex 5-hour limit: 82% used · resets at 2:20 PM**. Pip asks the local Codex runtime at most every five minutes. The morning update mentions a window only once it is 80% used.
6. To answer Claude Code's permission prompts from your phone, open **Live provider events** and turn on **Answer permission prompts from my phone**. While Pip is open on your paired phone, Claude Code asks there first. With no answer within 90 seconds, it asks in the terminal. [How phone approvals work](phone-approvals.md)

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

For the v0.3.0 Desk, see the [command, local inference and speech measurements](validation/windows-command-performance.md). The report distinguishes synthetic recognition, worker latency and the physical microphone-to-window qualification.

The installed checks use a disposable legacy profile, the system picker and a real viewer. They exercise import, restart, moving the source, offline search, checkpoint resume, early focus completion, expiry after a restart and rollback. Windows x64 and ARM64 have separate NSIS and MSI jobs. Each job checks the installed executable and running architecture. The Windows measurements separate process launch, first usable control, visible search results, and idle CPU for Pip plus its WebView2 processes. The Rust benchmark also times 50 literal queries against 200 distinct saved images. These measurements cover exact retrieval. The semantic retrieval evaluation belongs to Sprint 1. [Installer and measurement harness](../scripts/desk-acceptance/windows.py) · [Rust benchmark](../crates/pip-core/tests/search_latency.rs)

Both x64 installers completed the full workflow on GitHub-hosted Windows using the application built at `40e0744`. The search figures time accepted input to the matching visible result for 50 queries against 200 imported saves. The separate raw figure starts before UI Automation dispatch. Idle covers the foreground app and its own WebView2 children for at least 60 seconds. First launch includes initializing a new WebView2 profile on the runner. [Release Rust search p95 of 0.708 ms](https://github.com/siddhu1716/pip/actions/runs/47187343198/job/144542894728) · [Windows legacy suite with 107 tests and the browser test](https://github.com/siddhu1716/pip/actions/runs/47189244156)

| Installed package | First usable control | Search p95 | Raw dispatch to result p95 | Idle CPU, one core |
| --- | ---: | ---: | ---: | ---: |
| [x64 MSI](https://github.com/siddhu1716/pip/actions/runs/47190680135/job/144555110269) | 8.63 s | 207 ms | 226 ms | 0.29% |
| [x64 NSIS](https://github.com/siddhu1716/pip/actions/runs/47190680135/job/144555110319) | 7.96 s | 201 ms | 226 ms | 0.44% |

In the closing verification, both x64 formats and the installed Intel Mac passed. The x64 MSI reached the first usable control in 0.79 s when reopened with the same WebView2 profile. Its native foreground screenshots show the expired timer and the independent save after undo. The ARM64 jobs are tracked separately on the same run. [Installed checks](https://github.com/siddhu1716/pip/actions/runs/47193821284) · [Completed focus](validation/windows-work/installed-x64-focus.png) · [Library after rollback](validation/windows-work/installed-x64-rollback.png)

## Opening an app by name

The existing Windows command interface accepts “Open VS Code” or the name of an installed app. It reads the Windows Apps folder on demand and keeps the list in memory for five minutes. A missing name or a stale launch ID prompts a refresh. Several matching names prompt a choice. The Rust Desk in this release handles the library, checkpoints and focus.

On an Intel i5-1345U laptop with 137 app entries, the direct shell lookup took a median **740 ms** across five fresh Pip processes. Reading through PowerShell on the same machine took **1,502 ms**. Both methods returned the same names and launch IDs on all five comparisons. Repeated name matching took under **0.01 ms at p95** in each 100-query sample. These are lookup timings. In a separate live “Open Character Map” check with a populated catalog, Windows accepted the launch in **660 ms** and its window became visible **2.61 s** after the request. Launch times vary by application and machine.

Alfred uses Jev to choose an action from supplied candidates through a remote request. Pip's app-name lookup uses the local Windows catalog and works offline. [Alfred architecture at the reviewed revision](https://github.com/zisshh/computer-use/blob/d291f322579e5f442048f3f6f0b195789f7bff8b/README.md)

## Shared interface on both systems

The six shared browser tests passed on both build hosts. The screenshots below use the same 1040 × 760 viewport, fixed clock and sample data. The checkpoint, focus timer, import controls and bottom navigation occupy the same positions. Text rasterization varies by host. [Build and interface checks](https://github.com/siddhu1716/pip/actions/runs/47187343198)

| Screen | Windows | macOS |
| --- | --- | --- |
| Resume work and focus | [Windows project work](validation/windows-work/win-project-work.png) | [Mac project work](validation/windows-work/mac-project-work.png) |
| Bring in an old profile | [Windows profile import](validation/windows-work/win-profile-import.png) | [Mac profile import](validation/windows-work/mac-profile-import.png) |
