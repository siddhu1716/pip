# Pip

[Current Windows and Mac engineering handover](docs/pip-handover.md) · [Legacy product plan and acceptance](docs/product-plan.md) · [Earlier product summary in Word](website/dist/Pip-product-summary.docx)

Windows and Mac use `main` as their permanent base and share `codex/s0-unify` for Sprint 0. Pip Desk 0.2 can bring in an older Windows library, resume a project checkpoint and keep a focus timer across restarts. The next milestone is sending an ordinary iMessage to Pip and finding the memory on the paired laptop. [Phone capture plan](docs/pip-handover.md#send-a-memory-to-pip) · [Windows import and project work](docs/windows-work-loop.md) · [Save and recover a screenshot](docs/shared-screenshot.md)

Pip is a personal Windows desktop pet that remembers screenshots, reel links, and the reason you saved them. Give Pip a project and a next step. When a save matches that checkpoint, Pip brings it back to your desk. Start a focus session beside Sprout to work on your next step. Brick-style phone controls and an optional physical companion are on the roadmap.

![Pip reacting on the desktop](Pip-preview.gif)

[Visit Pip on GitHub Pages](https://siddhu1716.github.io/pip/) · [Download the apps](https://github.com/siddhu1716/pip/releases/latest) · [Desktop guide](COMPANION.md) · [Android and iPhone](mobile/README.md)

[Daily commands, conversation, drafts, reminders and file search in the shared Desk](docs/daily-desktop.md) · [Desktop companion release report and remaining checks](docs/desktop-companion-report.md)

**Looking for Pip on Mac?** The published native preview includes Sprout, local saves and a project checkpoint. The Apple development branch also runs the shared desktop with voice, screen explanations, timed focus, meetings and pairing. Follow the Mac setup guide to run that build. The iPhone and Android browser controller remains in device testing. [Mac preview](https://github.com/siddhu1716/pip/releases/tag/mac-preview-0.1.0) · [Mac setup and source](macos/README.md) · [Product summary and roadmap (Word)](https://siddhu1716.github.io/pip/Pip-product-summary.docx)

## How Pip works

The optional local wake detector listens for **Hey Pip** and **Hello Pip**. It recognized 183/200 synthetic wake phrases and had zero false wakes in 10.75 hours of recorded human speech. The live check missed both phrases on the wired and built-in microphones. You can click Sprout to ask a question or use **Check microphone…** to see what the selected input hears. [Wake setup and measurements](docs/wake-validation.md)

Save a link, note or screenshot from a paired phone, then find it by its content or the reason you kept it. Right-click Sprout and choose **Resume project** to see the last checkpoint. **Desk → iPhone → Pair and manage devices** opens the HTTPS phone controller and virtual robot setup. The controller runs in a phone browser. The downloadable native mobile previews use the earlier Wi-Fi receiver. [Pairing guide](COMPANION.md) · [Windows acceptance results](docs/acceptance.md)

Sprout is the face of a desktop app on your Windows laptop. SQLite stores the journal and saved media references, llama.cpp answers local questions, and Piper speaks replies. Your paired phone and optional ESP32 device use the laptop over a private connection.

Windows speech handles dictation by default. To try the English Whisper model for short questions, choose **Saves → Memory controls → Dictation engine**. The top-edge pet shows when Pip is listening, transcribing, thinking or speaking. [Local dictation setup and measurements](docs/local-dictation.md)

| Try this | What happens |
| --- | --- |
| Click **Sprout → Focus** | Choose 25 or 50 minutes for your current project. The timer resumes after relaunch and the top-edge dock shows the minutes left. Finish early or let Pip log completion. Phone app blocking is a future milestone. |
| Tap **Ctrl+Shift+F8** | Opens the small chat beside Sprout and preserves your draft. Hold the shortcut until **Listening** appears, speak, then release F8 to ask. Esc cancels an open recording. |
| Press **Ctrl+Shift+F9** and circle a detail | On release, Pip explains the selected area in the compact chat. Choosing a cloud provider opens a review first. You can also choose **Circle and explain…** from Sprout’s menu. |
| Say **“Hey Pip”** or **“Hello Pip”** | Enable wake listening in Sprout’s right-click menu. Say the phrase, pause for the listening prompt, then ask one question aloud. An English Windows speech language and a microphone are required. |
| Circle a detail or press **Ctrl+Alt+Space** in another Windows app | Choose **+ → Circle something** and draw around the item. The shortcut captures the whole foreground window. Send the crop or snapshot with a spoken or typed question. |
| Paste a link or share a screenshot to Pip | Pip saves the original, your reason and the project. Search for it later by words you remember. |
| Ask **“Where did I leave off?”** | Pip reads your saved project checkpoint immediately. |
| Open **Desk → Inbox → Connect Gmail** | Read the last day’s message excerpts, open source emails, and see application updates by thread. Ask **“Summarize my inbox”** or **“What have I applied to?”**. Choose a daily briefing time. [Gmail setup](COMPANION.md#gmail-and-morning-briefings) |
| Use **My Pip** on your phone | Check the project, start focus, wave or dock the desktop pet, and send captures on private Wi-Fi. |

Download Pip Desk for [Windows](https://github.com/siddhu1716/pip/releases/latest/download/Pip-Desk-Setup-x64.exe) or [Windows on Arm](https://github.com/siddhu1716/pip/releases/latest/download/Pip-Desk-Setup-arm64.exe) from the latest release. The [Android APK](https://github.com/siddhu1716/pip/releases/latest/download/Pip-Android.apk) is a sideloadable preview. The Python companion's [Windows package](https://github.com/siddhu1716/pip/releases/download/v0.6.0/Pip-Windows.zip) and [iOS Simulator package](https://github.com/siddhu1716/pip/releases/download/v0.6.0/Pip-iOS-Simulator.zip) stay with 0.6.0. A physical iPhone needs an Apple-signed build.

## Try Pip today on Windows

On a new PC run **Set up Pip.cmd** once for local inference. Double-click **Start Pip.cmd** to launch Sprout, the green desktop pet with big eyes. Click Sprout for **Ask**, **Talk**, **Circle** and **Focus**. Choose **Ask**, type and press **Enter**. Pip answers beside you. The **+** menu saves a copied link or screenshot. Choose **Talk** to start a voice question and **Stop & ask** to send it. **Esc** dismisses the controls and keeps your draft, or cancels an active recording. Right-click **Open desk** for the full workspace. Drag Pip to move it, or shake it left and right for spiral eyes. [Character and poses](design/README.md)

1. Right-click Pip → **Open desk**. Set the project to `Workshop`, enter `Choose a hinge finish` as the next step, then **Save checkpoint**.
2. Choose **Try virtual board**. Its two-eye screen previews the K150 at 240 × 135. Try **A · Pet**, **Shake** and **Tap tag · Start focus**. The gestures use the desktop USB protocol handler. The simulated tag sends the same HTTP request as an iPhone Shortcut to start desk focus. An actual iPhone is needed to check phone-side Focus and app blocking.
3. Enter `Workshop hinge finish: saffron enamel` and choose **Send link or note**. Or use **Send image…** with your own screenshot. The preview submits it through the real phone receiver, bound to this PC, into your normal SQLite library.
4. Press **B · Revisit**. Open **Talk** and ask `Which finish did I save for the workshop hinge?` Pip uses the installed local model by default. For offline recall, ask “find my saved hinge note”. Quit and restart Pip and repeat that lookup.
5. For a spoken turn, use **Talk → Ask aloud**, speak a question, then **Stop & ask**. Pip transcribes using Windows speech, includes matching saves in the model request, and speaks the answer through the PC. **Dictate** lets you review the words before sending.

## Start on Windows

1. Install Python 3 with Tk. The desktop app has been exercised on Windows with Python 3.12.
2. Clone the repository and double-click **Start Pip.cmd**. If an older copy of Pip is running, right-click its character and choose **Quit Pip** first. Both copies use the same local journal.
3. Copy a reel link or take a screenshot with **Win + Shift + S**. Right-click the character, choose **Save to Pip**, add a short reason, and click **Paste link or screenshot**.
4. Use **Desk** to save a checkpoint, or ask “find my saved magnetic clip” in **Talk**. **Revisit a save** rotates through earlier saves for the active project.

For daily phone capture, forward a message, reel or screenshot to Pip's private Telegram bot, or use an iPhone NFC Shortcut to start focus and send an explicitly copied item over Wi-Fi. [One-time phone setup and local memory sync](PHONE_SETUP.md)

The setup guide covers iPhone sharing, Windows OCR, optional Supermemory, local microphone recordings, model replies, and ChatGPT Work handoffs. Personal files are stored under `%LOCALAPPDATA%\DeskBuddyPersonal`. [Desktop and iPhone setup](START_HERE.txt)

## Order for the first physical prototype in India

| Part | India listing | When to buy |
| --- | --- | --- |
| M5Stack StickS3, SKU **K150** | [Robu, ₹3,779 listed](https://robu.in/product/m5stack-k150-m5sticks3-esp32s3-mini-iot-dev-kit/) or [M5Stack, US$21.50 before shipping](https://shop.m5stack.com/products/m5sticks3-esp32s3-mini-iot-dev-kit) | No exact K150 listing surfaced on Amazon India. M5Stack showed stock and Add to Cart. Check Robu stock and compare delivered totals. |
| USB-A to USB-C data cable | [Ambrane RCT15A 1.5 m, ₹170 on Amazon.in](https://www.amazon.in/dp/B098NS6PVG) | Reuse a data cable if you have one. Choose this cable for a PC with USB-A. |
| Passive NTAG213 stickers | [10 for ₹169 on Amazon.in](https://www.amazon.in/dp/B0CW2H8BMH) or [one for ₹25 at LINQS](https://shop.linqs.in/product/nfc-ntag213-compatible-white-sticker-30mm) | Later, for the iPhone focus shortcut. The phone sends the selected item over Wi-Fi. |
| Magnetic badge backing | [Two 44 × 13 mm backings, ₹159 on Amazon.in](https://www.amazon.in/dp/B0HJ1R9P2P) or [one 33 × 13 mm backing for ₹30](https://onlyscrews.in/products/33mm-x-13mm-curved-rectangular-name-badge-magnet-with-self-adhesive-foam-tape-nickel-plated-steel-disc) | Later, after checking the clip position and balance against clothing. |

Checked 1 December 2026. The three Amazon accessory pages showed a price and an Add to Cart button. Delivery depends on your postcode. The K150 and a data cable cover the first bench test, including the display, buttons, IMU, battery, microphone and speaker. [Manufacturer's board guide](https://docs.m5stack.com/en/core/StickS3)

## Print the first body

Pip's rounded desk shell, removable back keeper and narrow fit gauge are ready for a first print. Start with the gauge and your stock K150. The body was checked digitally against the manufacturer's case model. The bare board and a USB data cable are enough to test the display and motion before printing. [Printable parts, dimensions and assembly](wearable/body/README.md)

The firmware and virtual board play the same 144 monochrome eye frames for nine expressions, including a sideways glance, focused squint, happy arcs and shake spirals. [Preview the actual eye animations](wearable/pip-stick/eyes-preview.gif)

## Build the USB prototype

Use PowerShell from the repository root. These commands install the hardware tools in a project-local environment and compile the firmware. The desktop launcher uses that environment when present.

```powershell
git submodule update --init --depth 1 upstream/pixel-pets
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
| [Stack-chan M5Stack-Avatar](https://github.com/stack-chan/m5stack-avatar) | Pinned reference for the first eye prototype. The current board and simulator share Pip’s own bitmap animations. |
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
