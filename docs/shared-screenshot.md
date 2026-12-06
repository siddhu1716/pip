# Save a screenshot and find it again

For the Windows 0.2 import, checkpoint and focus workflow, see the [Windows guide](windows-work-loop.md).

Open **Pip Desk**, choose a PNG or JPEG and choose **Save screenshot**. A project and a note about why you saved it are optional. Add them when they will help you find the screenshot later. For example, keep a photo in “Desk lamp” with the note “Remember the brass retaining hinge”. You can now quit Pip and move the file you originally chose. Reopen Pip offline, search for “retaining hinge” and choose **Open original**. A screenshot saved without a note is found by its filename. The result shows your project and note when you gave them, the original filename, source and capture time.

On Windows, the Desk also reads the words in each saved screenshot on this computer after saving it, so you can find an uncaptioned screenshot of a Python error by searching for “python import error”. The words stay in the local library and are deleted with the original. Earlier saves are read when the Desk starts. Reading takes about 65 ms per phone-sized screenshot after the first, which takes about 0.2 s. It needs a Windows OCR language, which English Windows installs include. The Mac reader is not implemented yet.

Both platforms use the same React interface and Rust library. The Sprint 0 Desk has its own local profile under the app identifier `app.pipcompanion.desk`. SQLite stores the original image bytes with the capture in one transaction. Repeated saves can attach different reasons to the same bytes. Opening an original gives the system image viewer a locally verified copy. This is the first screenshot workflow. Legacy import, checkpoint and focus have separate Sprint 0 acceptance cases.

## Install or build

The *Shared screenshot workflow* produces Windows x64 and ARM64 packages and a universal Mac DMG. Choose the artifact for your computer from a successful run, extract it and use its installer. These development packages use the system webview. Public release signing and notarization are pending. [Native builds](https://github.com/siddhu1716/pip/actions/workflows/shared-desk.yml) · [Sprint 0 pull request](https://github.com/siddhu1716/pip/pull/6)

For development, install the Tauri 2 prerequisites, stable Rust and Node 24. From `apps/desktop`, run `npm ci` and `npm run tauri -- dev`. To run the tests, build the frontend with `npm run build`, run `npx playwright install chromium` and `npm test`, then run `cargo test --workspace --locked` from the repository root. The workflow also exercises the installed application using a disposable profile. [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/)

## Data and permissions

The native file picker authorizes one selection. The interface passes its token when you choose **Save screenshot**. It can request a saved original by ID. The Desk bundles its interface locally and requires no cloud key, account, microphone or screen-recording permission. Deliberately picked images may contain private material. The new profile stores them under the OS user's account. [Memory inventory](memory-schema.md) · [Threat model](threat-model.md)

## Installed acceptance

The Windows x64 NSIS installation saved `hinge drawing.png` to “Desk lamp” with the reason “Remember the brass retaining hinge”. The test quit the app, moved the source and launched Pip again with outbound connections blocked for Pip and WebView2. An unrelated search returned zero results. Searching “retaining hinge” recovered the project, filename and picker origin. **Open original** opened the managed PNG in Microsoft Paint and its bytes matched the chosen file. [Windows result screen](validation/shared-screenshot/windows.png) · [Installed Windows test](https://github.com/siddhu1716/pip/actions/runs/47171185972/job/144484789591)

An Intel Mac installed the universal DMG and completed the same sequence. The system picker selected the file, Pip saved it and quit, and the test moved the source. The runner verified remote connections were blocked through relaunch, search and opening the managed PNG in the system viewer. The recovered bytes matched and the runner verified connectivity after restoring its network settings. The two captured windows show the same project, reason, origin and result action. [Mac result screen](validation/shared-screenshot/macos.png) · [Installed Mac test](https://github.com/siddhu1716/pip/actions/runs/47173513862/job/144493121401)

The installed tests use the shared application source at `d7ec043`. Later changes in this PR cover test drivers, packaging checks and documentation. Windows ARM64 and the MSI format have build coverage. A physical Apple Silicon Mac and Windows ARM64 device can repeat the user steps above to add hardware evidence.
