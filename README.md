# Pip

Pip is a personal Windows desktop pet that remembers screenshots, reel links, and the reason you saved them. Give Pip a project and a next step. When a save matches that checkpoint, Pip brings it back to your desk.

![Pip reacting on the desktop](Pip-preview.gif)

## First bench test

Start with the stock M5Stack StickS3 K150 and a USB-C data cable. The Windows pet shows its full body. The 240 × 135 board displays two eyes. Flash the USB build below, look for an idle blink, press A for happy eyes, and shake gently for two spirals. Then connect Pip on Windows and press B to revisit a save. Test the microphone and speaker separately with the board diagnostics. A custom enclosure can wait until these checks pass.

The three [desktop character concepts](design/README.md) are ready for selection.

## Start on Windows

1. Install Python 3 with Tk. The desktop app has been exercised on Windows with Python 3.12.
2. Clone the repository and double-click **Start Pip.cmd**. If an older copy of Pip is running, right-click its character and choose **Quit Pip** first. Both copies use the same local journal.
3. Copy a reel link or take a screenshot with **Win + Shift + S**. Right-click the character, choose **Save to Pip**, add a short reason, and click **Paste link or screenshot**.
4. Use **Desk** to save a checkpoint, or type `/find magnetic clip` in **Talk**. **Revisit a save** rotates through earlier saves for the active project.

For daily phone capture, forward a message, reel or screenshot to Pip's private Telegram bot, or use an iPhone NFC Shortcut to start focus and send an explicitly copied item over Wi-Fi. [One-time phone setup and local memory sync](PHONE_SETUP.md)

The setup guide covers iPhone sharing, Windows OCR, optional Supermemory, local microphone recordings, model replies, and ChatGPT Work handoffs. Personal files are stored under `%LOCALAPPDATA%\DeskBuddyPersonal`. [Desktop and iPhone setup](START_HERE.txt)

## Order for the first physical prototype in India

| Qty | Part | What it does | Listed price |
| --- | --- | --- | ---: |
| 1 | [M5Stack StickS3, SKU K150](https://robu.in/product/m5stack-k150-m5sticks3-esp32s3-mini-iot-dev-kit/) | Screen, accelerometer and gyroscope, buttons, microphone, speaker, battery, Wi-Fi, and USB-C in one enclosure | ₹3,779 |
| 1 | [NTAG213-compatible NFC sticker](https://shop.linqs.in/product/nfc-ntag213-compatible-white-sticker-30mm) | Passive iPhone focus trigger on a plastic dock | ₹25 |
| 1 | [Two-piece 33 × 13 mm magnetic badge backing](https://onlyscrews.in/products/33mm-x-13mm-curved-rectangular-name-badge-magnet-with-self-adhesive-foam-tape-nickel-plated-steel-disc) | Holds the enclosed board through a shirt or jacket | ₹30 |
| 1 | USB-C **data** cable that fits your PC | Power, programming, and the desktop connection | Reuse one |

Prices checked 1 December 2026. The three listed parts total **₹3,834 before delivery**. The K150 and a cable are enough for the desktop hardware test. The sticker and backing can wait until you want tap-to-focus and a wearable fit. [Manufacturer's board guide and download mode](https://docs.m5stack.com/en/core/StickS3)

## Build the USB prototype

Use PowerShell from the repository root. These commands install the hardware tools in a project-local environment and compile the firmware. The desktop launcher uses that environment when present.

```powershell
git submodule update --init --depth 1 upstream/m5stack-avatar upstream/pixel-pets
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install platformio==6.2.0 -r wearable/requirements.txt
.\.venv\Scripts\pio.exe run -d wearable/pip-stick
.\.venv\Scripts\pio.exe device list
```

1. Connect the **K150** with the USB data cable. Locate its COM port by comparing the device list with the board plugged in and unplugged.
2. Upload to that board, replacing `COM7` with its port. Uploading replaces the board’s current firmware. If the port is missing, use the manufacturer’s StickS3 download-mode instructions linked above.

   ```powershell
   .\.venv\Scripts\pio.exe run -d wearable/pip-stick -t upload --upload-port COM7
   ```

3. Close any serial monitor. Start Pip, right-click **Open desk → Connections → Connect StickS3**, select the same port, and wait for **Connected**.
4. Pet Pip or start desk focus and watch the board’s expression. Press **A** on the board for a happy reaction, shake it for dizzy, or press **B** to revisit a save on Windows. The USB link carries only named moods and button/gesture events.
5. Register the sticker in a Foqos NFC blocking profile on iPhone. Place it on a plastic dock and verify both start and stop before fixing it in place. Try the badge backing on clothing and keep the microphone opening exposed. The on-board face and shake reaction work on battery. The Windows saves and state sharing use USB in this version. [Foqos](https://github.com/awaseem/foqos)

## Voice and upstream projects

| Upstream | Integration in this repo |
| --- | --- |
| [Stack-chan M5Stack-Avatar](https://github.com/stack-chan/m5stack-avatar) | Pip's USB firmware builds its animated expressions with the pinned v0.10.0 renderer. |
| [Pixel-Pets](https://github.com/marceld23/Pixel-Pets) | A complete virtual-pet family with a pocket accessory for this exact K150. Pip's firmware uses its pinned v1.0.3 wrist-gesture thresholds. The upstream `pip-s3` target also gives us a reference for battery sleep and wake. |
| [Xiaozhi ESP32](https://github.com/78/xiaozhi-esp32) | Pinned v2.6.0 source and the matching [StickS3 voice firmware archive](wearable/xiaozhi-v2.6.0_m5stack-stick-s3.zip). Use it as a separate microphone/speaker conversation test on the same K150. |
| [M5StickS3 Demo](https://github.com/mongonta0716/M5StickS3_Demo) | Independent display, IMU, microphone, speaker, and button diagnostics under `wearable/board-check`. |
| [Meta Muse Gadget SDK](https://github.com/facebookincubator/muse-gadget-sdk) | Optional pinned checkout with an exact StickS3 board driver, build configuration and iPhone examples. Muse's own firmware pairs with the mobile app using an SDK token. Pairing and the Pip memory connection require a separate hardware experiment. |

To reproduce the reviewed revisions, run `git submodule update --init --depth 1` from the repo root. On subsequent updates use `git pull --ff-only` followed by the same submodule command. Each dependency keeps its upstream license. The desk app runs without these checkouts.

Other references for the next iteration:

- Tiny Engineer maps computer activity to Wi-Fi or USB poses on its servo-equipped ESP32-C3. Its pose vocabulary is relevant once Pip has more physical actions. [Source](https://github.com/jamro/tiny-engineer/tree/badafe036f511d3057400e9e5f4cc86c66ffeae8)
- QBIT uses its OLED for brief expressions and incoming messages. Its small-screen interaction is a useful reference for the two-eye display. [Source](https://github.com/SeanChangX/QBIT/tree/86be48beaea7805c1e44a38963184c371d2c65f2)
- TongDou documents an S3 voice client paired with server-side long-term memory. Sarah Li's guide shows push-to-talk transcription and mood classification. Pip's voice target is microphone capture and streamed playback on the board, with retrieval and model calls on the PC or server. [TongDou V9](https://github.com/solitary-dev-50/tongdou/tree/b9267e4400a74cc9e3482b804a1253e0d8750d20) · [Build a Tiny Desk Robot](https://sarahli-desk-robot.haveaniceday.chatgpt.site/)

The K150 runs one firmware image at a time. For a voice experiment, follow Xiaozhi’s [StickS3 instructions](https://github.com/78/xiaozhi-esp32/tree/v2.6.0/main/boards/m5stack/stick-s3) and use the bundled archive. Its SHA-256 is `af72e94d955eb1faa36dad11f00cd6b4d5f75b4fd3e46826ef9fabaaedaeb047`. To return to Pip’s gestures and USB sync, upload the Pip firmware again. A future voice bridge would send push-to-talk audio to Windows and return Pip's answer so the wearable can use the same memory. Meeting notes currently use the Windows microphone or an imported transcript.

## Verify the USB protocol without a board

```powershell
py -3 -m unittest discover -s tests -v
```

The protocol tests exercise a simulated serial port. The physical checks are the display, both buttons, motion sensitivity, USB reconnect, NFC read range, and battery runtime on your actual unit.
