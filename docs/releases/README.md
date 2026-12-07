# Releasing Pip Desk for Windows

1. Set the same version in `apps/desktop/src-tauri/tauri.conf.json`, `apps/desktop/package.json`, `apps/desktop/package-lock.json`, `apps/desktop/src-tauri/Cargo.toml` and `Cargo.lock`.
2. Add the user-facing notes as `docs/releases/v<version>.md` and merge both changes into `main`.
3. Tag that commit on `main` and push the tag: `git tag v<version>` and `git push origin v<version>`.

The tag starts the [shared Desk workflow](../../.github/workflows/shared-desk.yml). It runs the full Windows and Mac build and tests, installs each Windows package and runs the Android emulator check. Only when everything passes does it create a **draft** release. The draft contains the four Windows installers (x64 and ARM64, NSIS and MSI), `Pip-Android.apk` and the notes file. Review the draft, then publish it. The website's download button opens the latest published release.

The workflow stops if the tag isn't on `main`, if a manifest has a different version or if the notes file is missing. The Windows installers aren't code-signed yet.
