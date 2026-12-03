# Save a screenshot and find it again

Open **Pip Desk**, choose a PNG or JPEG, and give it a project and a reason. For example, keep a photo in “Desk lamp” with the reason “Remember the brass retaining hinge”. Choose **Save screenshot**. You can now quit Pip and move the file you originally chose. Reopen Pip offline, search for “retaining hinge” and choose **Open original**. The result shows your project, reason, original filename, source and capture time.

Both platforms use the same React interface and Rust library. The Sprint 0 Desk has its own local profile under the app identifier `app.pipcompanion.desk`. SQLite stores the original image bytes with the capture in one transaction. Repeated saves can attach different reasons to the same bytes. Opening an original gives the system image viewer a locally verified copy. This is the first screenshot workflow. Legacy import, checkpoint and focus have separate Sprint 0 acceptance cases.

## Install or build

The *Shared screenshot workflow* produces Windows x64 and ARM64 packages and a universal Mac DMG. Choose the artifact for your computer from a successful run, extract it and use its installer. These development packages use the system webview. Public release signing and notarization are pending. [Native builds](https://github.com/siddhu1716/pip/actions/workflows/shared-desk.yml) · [Sprint 0 pull request](https://github.com/siddhu1716/pip/pull/6)

For development, install the Tauri 2 prerequisites, stable Rust and Node 24. From `apps/desktop`, run `npm ci` and `npm run tauri -- dev`. To run the tests, build the frontend with `npm run build`, run `npx playwright install chromium` and `npm test`, then run `cargo test --workspace --locked` from the repository root. The workflow also exercises the installed application using a disposable profile. [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/)

## Data and permissions

The native file picker authorizes one selection. The interface passes its token when you choose **Save screenshot**. It can request a saved original by ID. The Desk bundles its interface locally and requires no cloud key, account, microphone or screen-recording permission. Deliberately picked images may contain private material. The new profile stores them under the OS user's account. [Memory inventory](memory-schema.md) · [Threat model](threat-model.md)
