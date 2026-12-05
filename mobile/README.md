# Pair a phone with Pip

Open the Windows pet’s full desk, choose **iPhone → Enable Wi-Fi link → Copy save URL**, then paste that private address in the companion on the same private Wi-Fi. Pairing URLs contain a bearer token. Keep the receiver on a trusted network. The model and the library live on your laptop. Ask uses the local model even when the desktop composer uses another provider.

Open **My Pip** and connect to verify the address. This screen shows Pip’s mood, saved items count, project, next step, focus, and dock state. Wave at Pip or switch between floating and top-edge modes. **Capture & chat** lets you save, search and ask questions. On iPhone, **Phone focus** controls the shields on that phone.

## Android

Run `mobile/android/build.ps1` in PowerShell with a JDK 17 or newer and the Android SDK installed. The script prints the signed debug APK path. Sideload on Android 8 or newer. **Share → Pip** accepts text, URLs, PNG/JPEG images and MP4 files. Add a reason and tap **Save to Pip**. The app also asks questions, finds existing saves and starts or finishes focus on the laptop.

## iPhone

Use iOS 17 or later. Install full Xcode with the iOS SDK and XcodeGen on the signing Mac. In `mobile/ios`, run `xcodegen generate` and open `Pip.xcodeproj`. Select your signing team and unique `PIP_BUNDLE`. Register the matching app group for Pip and Save to Pip. Enable Family Controls and NFC Tag Reading on the app. For distribution, request the Family Controls distribution entitlement from Apple. [Apple entitlement guide](https://developer.apple.com/documentation/familycontrols/requesting-the-family-controls-entitlement)

In **Phone focus**, allow Screen Time access and choose apps, categories or websites. Tap **Scan dock to start focus** and hold the top of the iPhone against one passive NTAG213/215/216. The first start remembers that dock on this iPhone. **Scan same dock to finish** requires a new physical scan. The **Scan Pip Dock** Shortcut also opens the foreground scanner. Replace older **Set Pip Focus** automations. If you lose the dock, **Lost dock recovery** asks for device-owner authentication. Focus works with the laptop asleep. A desktop timer ending leaves the phone session active. Revoking Screen Time prevents iOS enforcement; restore the permission to reapply the saved selection.

Use the private URL from **your own** laptop profile in My Pip. One dock can serve two owners. Each phone keeps its app choices, current session and outgoing captures locally. A laptop URL grants access to that laptop’s library. Verify each owner’s URL before capture. **Share → Save to Pip** accepts a link, screenshot or video and a reason. A capture stays queued for the original paired laptop when offline. Open Pip on private Wi-Fi for automatic retry or choose **Retry delivery**. If the laptop refuses a capture because of its format or size, Pip sets it aside so later captures still send. **Capture & chat** then shows how many were refused and offers **Remove refused captures**. **Capture & chat** shows the pending count and last delivery. Pictures are limited to 16 MiB and movies to 64 MiB.

The physical test steps and expected results are in the [Apple acceptance record](../docs/apple-acceptance.md).
