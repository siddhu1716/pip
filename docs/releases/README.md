# Releasing Pip Desk for Windows

1. Set the same version in `apps/desktop/src-tauri/tauri.conf.json`, `apps/desktop/package.json`, `apps/desktop/package-lock.json`, `apps/desktop/src-tauri/Cargo.toml` and `Cargo.lock`.
2. Add the user-facing notes as `docs/releases/v<version>.md` and merge both changes into `main`.
3. Tag that commit on `main` and push the tag: `git tag v<version>` and `git push origin v<version>`.

The tag starts the [shared Desk workflow](../../.github/workflows/shared-desk.yml). It runs the full Windows and Mac build and tests, installs each Windows package, runs the Android emulator check and builds the iPhone app for sideloading. Only when everything passes does it create a **draft** release with the notes file and these files:

- `Pip-Desk-Setup-x64.exe` and `Pip-Desk-Setup-arm64.exe`, the installers. Their names never change, so the website's buttons download them straight from the latest published release.
- The x64 and ARM64 MSI packages, named with the version.
- `Pip-Android.apk`, which the website also downloads directly. CI signs it with Pip's release key from the `ANDROID_KEYSTORE_BASE64` and `ANDROID_KEY_PASSWORD` secrets and checks the certificate against `mobile/android/release-cert.sha256`. A tag build fails without the key, so a release never carries a debug-signed APK. The owner keeps the keystore and its password backed up outside GitHub. A lost key means testers must uninstall before the next update.
- `Pip-iPhone.ipa`, which testers install with their own free Apple ID. It has no dock focus. [Sideloading guide](../iphone-sideload.md)

Review the draft, then publish it with **Set as the latest release**. Don't create the release with GitHub's **Draft a new release** button. That makes a second, empty release for the same tag.

The workflow stops if the tag isn't on `main`, if a manifest has a different version or if the notes file is missing. The Windows installers aren't code-signed yet.
