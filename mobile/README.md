# Pair a phone with Pip

Open the Windows pet’s full desk, choose **iPhone → Enable Wi-Fi link → Copy save URL**, then paste that private address in the companion on the same private Wi-Fi. Pairing URLs contain a bearer token. Keep the receiver on a trusted network. The model and the library live on your laptop. Ask uses the local model even when the desktop composer uses another provider.

Open **My Pip** and connect to verify the address. This screen shows Pip’s mood, saved items count, project, next step, focus, and dock state. Wave at Pip or switch between floating and top-edge modes. **Capture & chat** lets you save, search, ask questions, and control focus.

## Android

Run `mobile/android/build.ps1` in PowerShell with a JDK 17 or newer and the Android SDK installed. The script prints the signed debug APK path. Sideload on Android 8 or newer. **Share → Pip** accepts text, URLs, PNG/JPEG images and MP4 files. Add a reason and tap **Save to Pip**. The app also asks questions, finds existing saves and starts or finishes focus on the laptop.

## iPhone

On a Mac, install Xcode and XcodeGen, run `xcodegen generate` in `mobile/ios` and open `Pip.xcodeproj`. Set your signing team and unique `PIP_BUNDLE`, then register the matching app group for Pip and the Share extension. Enable Family Controls for the app and approve Screen Time on the iPhone to shield selected apps. Distribution of that capability requires Apple approval. A simulator build runs on GitHub Actions for changes to the iOS source. Installing on a physical iPhone requires signing.

Use **Share → Save to Pip** for a link, screenshot, or short video. **Choose apps to shield** controls which apps a focus session covers. An active session can show Pip’s eyes in the Dynamic Island on supported iPhones and a Live Activity on the Lock Screen. For a physical tap, create a personal NFC automation in Shortcuts and select the **Set Pip Focus** action. The tag identifies the automation. Media travels over Wi-Fi.

The laptop accepts up to 16 MiB per picture and 64 MiB per movie. Keep the capture in the app if an upload fails and retry after reconnecting. [Live Activities](https://developer.apple.com/documentation/activitykit/displaying-live-data-with-live-activities) · [Screen Time entitlement](https://developer.apple.com/documentation/familycontrols/requesting-the-family-controls-entitlement)
