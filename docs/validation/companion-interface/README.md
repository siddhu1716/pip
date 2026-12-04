# Pip Desk 0.5.1 and Android 0.2.0

The Mac and Windows Desk open with **Talk to Pip**. On Android, **Capture & chat** accepts an Android share and sends it to the paired laptop. Sprout, the pine and pear palette, and light and dark appearances carry across these screens. Desktop keeps keyboard navigation. Android follows the device’s font size, keyboard insets and touch controls.

| Mac Desk | Android companion |
| --- | --- |
| <img src="mac-desk.png" alt="Mac Desk with Talk to Pip, the navigation rail and saved items" width="640"> | <img src="android-home.png" alt="Android home with the laptop pairing form and two navigation tabs" width="230"> |

The desktop images show the installed universal DMG on an Intel Mac and the installed x64 NSIS package on Windows, both after recovering the same saved screenshot. The Android images came from the installed APK on an Android 15 Pixel 6 emulator. [Windows Desk](windows-desk.png) · [Android capture at 130% font size in dark mode](android-capture-dark.png)

## Builds

The shared desktop app was packaged from `4c21531`. The Android debug APK was built from `1664e7c`. The following desktop-only commit changed selection styling and its regression test. Use the universal DMG on Mac. The Windows artifact contains MSI and NSIS installers. The Android package uses a development signature. [Universal Mac](https://github.com/siddhu1716/pip/actions/runs/47427533798/artifacts/15893336423) · [Windows x64](https://github.com/siddhu1716/pip/actions/runs/47427533798/artifacts/15892742109) · [Windows ARM64](https://github.com/siddhu1716/pip/actions/runs/47427533798/artifacts/15891224929) · [Android](https://github.com/siddhu1716/pip/actions/runs/47426720352/artifacts/15891346758)

## Initial screening

- The shared Desk passed 30 interface tests on each desktop OS. Coverage includes keyboard focus, six destinations, widths from 360 to 1280 pixels, both color schemes, conversational follow-up, draft review, morning briefings, offline recovery and session selection. A separate axe-core 4.14.1 check covered eight Desk views in both themes. It found a contrast loss when changing the selected view. The corrected build passed all 16 checks. [Desktop checks](https://github.com/siddhu1716/pip/actions/runs/47427533798)
- Android passed package signature verification and installed on the emulator. A share opened directly in the capture form. The test verified the unpaired error was visible, paired to a loopback laptop receiver, restarted the activity, then checked that a shared note reached that receiver byte-for-byte and the user saw confirmation. [Android checks](https://github.com/siddhu1716/pip/actions/runs/47426720352)
- The Rust workspace tests passed. The Windows Python regression suite and offline browser retry test passed, including the USB provisioning check with its compiled simulator. The desktop frontend’s npm audit reported zero known advisories in the lockfile at screening time. The earlier Apple Silicon job failed during runner allocation and passed on retry. Intel passed on the original attempt. [Windows acceptance](https://github.com/siddhu1716/pip/actions/runs/47425929261) · [Mac acceptance](https://github.com/siddhu1716/pip/actions/runs/47425929264)

## Installed performance

The Windows x64 MSI handled 100 of 100 synthetic spoken requests with two system voices at five speaking rates. Fifty requests opened VS Code and fifty asked about coding sessions. The test observed zero unexpected app windows. Across 49 warm launches, p95 from the estimated end of speech was **1.816 seconds to dispatch** and **2.370 seconds to a visible VS Code window**. The two-second dispatch target passed. [Installer speech qualification](https://github.com/siddhu1716/pip/actions/runs/47430209148)

With 200 indexed sessions, the installed Desk displayed the complete list in **162 ms p95** and sessions needing input in **72 ms p95**, with 25 requests per measurement. Idle CPU with four providers enabled averaged **0.22% of one core** over 65 seconds. The universal Mac DMG and both Windows installer formats on x64 and ARM64 passed the offline workflow, including opening the recovered original. [Installation and recovery](https://github.com/siddhu1716/pip/actions/runs/47427533798) · [Measured results](https://github.com/siddhu1716/pip/actions/runs/47430209148/artifacts/15893294868)

## Real-device follow-up

Live microphone and speaker latency, hands-free wake on two microphones, a signed-in WhatsApp Desktop and personal Gmail and model-provider consent still need hands-on qualification. The Android emulator used a disposable receiver. Physical phone pairing and iMessage delivery have separate acceptance steps. [Voice setup and available actions](../../daily-desktop.md)
