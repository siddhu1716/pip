# Send something to Pip

## Learning inbox in Pip Desk

Pip stores incoming learning material on the paired laptop. **AIML** is the default collection. A phone sends a file, caption or link. In Pip Desk it appears on **Home** with everything else you saved, and under **Phone**. Search for a word from the item, then choose **Open original** or **Open link**. Use **Refresh inbox** under **Phone** to load new arrivals while that view is open.

### Pair your phone with Pip Desk

In **Phone**, choose **Receive from phones**, then **Pair a phone**. Scan the code with the phone's camera to open the Pip app and pair. You can also paste the link into the phone's Pip **Settings**. After that, share a screenshot, photo, link, MP4 or MOV to **Pip** from any app. It goes straight to this laptop without opening Pip or asking for a note. The Pip app itself is one chat with Pip: type a note or link, or tap **+** to take a photo or attach one or a video. A message that ends with "?" searches your laptop and Pip replies in the chat. Each sent item shows **Waiting**, **Sending…**, **Delivered ✓**, or **Remove** when the laptop couldn't save it. Captures arrive as **Phone app** in the library. On Windows the Desk reads the words in a screenshot as soon as it arrives.

If the laptop is asleep, off or on another network, captures wait on the phone and send automatically, oldest first, once it is reachable. You don't need to send them again. Pip retries while the app is open, after you share something and in the background: Android uses a scheduled job that needs a network, and iPhone uses background app refresh, which iOS runs when it chooses. After an Android phone restarts, waiting captures send the next time you open Pip or share something. Questions need the laptop awake and aren't queued.

The phone and laptop must be on the same home or office network. The Desk receives on the laptop's private address at port 47634 only while **Receive from phones** is on, and it turns receiving back on when it next starts. The connection is HTTPS. The phone trusts only the certificate named in the code it scanned. A code works once and expires after five minutes. A laptop pairs up to three phones, and **Remove** ends a phone's access immediately. Pip Desk receives by itself, so pairing, capture and search need no Python on Windows or a Mac. The first time, Windows or macOS may ask whether Pip Desk can accept connections on private networks. Allow it for phones to reach the laptop. Topic suggestions, clip transcripts and optional link previews use the Python runtime that the Windows installer includes. On a Mac they need Python 3.12 with the Mac desktop requirements, as for the setup below. Without them a capture is still saved and searchable by its note or link. Phones paired with an earlier Desk pair once more, because the Desk now creates its own certificate.

The pairing code holds the laptop's address on that network. If the address changes, for example on a different Wi-Fi, show a new code and pair again. Pairing over Bluetooth, using the phone's hotspot and finding the laptop after its address changes are planned for the next phase.

### One-time setup

Desk 0.3.1 includes the phone receiver. Run `status` to check the laptop's local screenshot OCR and clip transcription dependencies before sending an attachment.

From a checkout with Python 3.12, run `python phone_memory.py setup`. In the Windows installer the equivalent is `.\providers\python.exe -I .\phone\phone_memory.py setup` from the Pip Desk installation folder. In the Mac application use `python3.12 "/Applications/Pip Desk.app/Contents/Resources/phone/phone_memory.py" setup`. The sample commands below use the checkout spelling. Running setup again preserves existing choices. `status` reports the selected engine and pending work. Windows includes the Python runtime. The Mac receiver needs Python 3.12 and the Mac desktop requirements for native screenshot OCR. The Desk itself reads the local index with Rust.

| Phone | Connect and receive |
| --- | --- |
| Android with Telegram | Set `PIP_TELEGRAM_TOKEN` in the receiver process using your private BotFather token. Run `python phone_memory.py pair-telegram`, then paste the one-use pairing code into the bot's private chat. Run `python phone_memory.py listen telegram`. Use one receiver per bot. |
| iPhone with iMessage | The Sendblue adapter requires a receiving account, a routed Pip number and an authorized sender. Set `SENDBLUE_API_KEY_ID` and `SENDBLUE_API_SECRET_KEY` in the receiver environment. Run `python phone_memory.py setup --sender YOUR_SENDER --recipient YOUR_PIP_NUMBER`, then `python phone_memory.py listen imessage`. Sendblue documents an account contact-verification step for shared lines. [Inbound messages](https://docs.sendblue.com/getting-started/receiving-messages/) · [Polling API](https://docs.sendblue.com/api/resources/messages/methods/list/) |

Use `sync telegram` or `sync imessage` for a single pass. Closing a listener stops receiving. Setup starts no service and writes no API keys. An interrupted iMessage poll retries the same time window, including its boundary. The first poll looks back one day. Sendblue describes 30-day expiry for inbound attachment URLs. Telegram documents up to 24 hours for pending bot updates. A failed attachment can be retried while later messages are saved. [Sendblue media](https://docs.sendblue.com/getting-started/receiving-messages/) · [Telegram updates](https://core.telegram.org/bots/api#getting-updates)

### What becomes searchable

| Sent item | Available evidence |
| --- | --- |
| Screenshot | Original delivered bytes, any caption and local OCR. Send a Telegram image as a file for full resolution. |
| PowerPoint | The original file and text from supported DrawingML slides in a `.pptx` package. Binary `.ppt` files, image-only slides and decks above extraction limits retain the original. |
| Reel link | Original URL and shared caption. `setup --previews on` allows the laptop to request public page descriptions. A private or unavailable page remains a link. |
| Video attachment | Original clip and up to the first 90 seconds of English audio when FFmpeg and the local Whisper pack are available. `read-media ITEM_ID` can analyze an explicitly selected item, including sampled video frames with the local vision server. Audio and visual coverage depend on installed engines. |

Receivers share one content-addressed store. The receipt, save metadata and work queue commit together. Text extraction can retry independently. Repeated deliveries reuse the original and search opens a verified viewer copy. Full-text search works offline. The default folder is `phone-inbox` under the Desk's application-data directory. A custom `--profile` is useful for tests and has its own inbox. Existing users of the older desktop pet keep its separate journal.

For clip audio, install FFmpeg on the laptop's path and the local English Whisper pack. For optional visual descriptions, run the source receiver with the desktop Python dependencies (Pillow and imageio-ffmpeg) and the local vision server. The isolated Windows receiver ships without those optional image libraries.

### Choose the classifier

| Setup option | When it runs |
| --- | --- |
| `setup --engine rules` | Offline default. Clear evidence can suggest training, inference, retrieval or evaluation. A bare URL stays unclassified. |
| `setup --engine local --base http://127.0.0.1:8099/v1 --model pip-router` | Use an already running llama.cpp-compatible local model for ambiguous material. The server chooses the quantization and GPU settings. |
| `setup --engine jev --base http://127.0.0.1:8000/v1 --model laya` | Call a local System One endpoint. Pip accepts an allowed label above its confidence threshold. Colibri handles expert paging when the served model and engine support it. |
| `setup --engine api --base https://YOUR_PROVIDER/v1 --model YOUR_MODEL` | Keep ingestion local. For an ambiguous item, run `classify ITEM_ID` to review the destination, model and exact item text before sending. Supply a bearer token through `PIP_LEARNING_API_KEY` when required. |

Run `find gradient` or `find --topic training` to see IDs locally. Original data stays searchable if no model can classify it. Topic suggestions stay separate from the user's caption. Repeated calls with the same evidence, model and settings reuse the cached decision. [Shared pipeline](phone_learning.py) · [Indexed phone search](messaging.py)

**Self-hosting on an Apple Silicon Mac.** From the checkout, run `python3.12 scripts/setup_local.py --start` to install and start Pip's pinned llama.cpp server with the Q4 Qwen model and vision projector. The download is about 2 GB. Then run `python3.12 phone_memory.py setup --engine local --base http://127.0.0.1:8097/v1 --model pip-local`. This uses the same model process for learning topics and visual descriptions. Once installed, `--start-installed` starts it offline. An existing compatible model server can also be selected explicitly. Rules-only and API setups skip the model download. Physical M5 latency has yet to be measured. [Pinned model and Metal setup](scripts/setup_local.py)

### Performance measured on Windows

Fifty selective queries went through the same Telegram recall entry point with a fresh SQLite connection for each request. On 1,000 synthetic messages p95 fell from **11.14 to 1.50 ms**. Across three alternating 10,000-message runs p95 ranged from **94–106 ms before** and **2.26–4.34 ms after**. At 100,000 messages p95 fell from **702.16 to 2.79 ms**, about **252×**. All queries returned the expected original message. These figures measure selective chat recall. Phone delivery, OCR, video decoding and model time are separate. Repeat with `python scripts/benchmark_phone_recall.py --messages 100000`. [Benchmark](scripts/benchmark_phone_recall.py)

Windows OCR read “Gradient descent” from a generated screenshot and the local Whisper model found “Open VS Code” in a generated video. Whisper repeated part of the short clip. In a four-phrase check of ambiguous study topics, local Qwen returned three expected labels and abstained once. Colibri/Laya abstained on all four at the configured threshold. Both transports have synthetic retry and isolation tests. Live iPhone and Android delivery, M5 speed and battery use, and classification accuracy on real study material remain unqualified.

Pip reads screenshot text through one Windows OCR process, which closes after a minute without requests. Starting PowerShell for each image took about 0.8 s per 1290×2796 screenshot. In two local runs of eight such screenshots, the first took 0.66–0.81 s and later ones a median of 83–106 ms. The eight took 1.2–1.6 s in total, down from 6.6 s. The Mac reads text with Vision inside the receiver process.

Opening the newest 100 of **100,000 distinct shares** through the Rust Desk library took **2.23 ms at p95** with the date index and **844.91 ms** without it. Each of 25 local Windows debug-build trials checked the order, including tied timestamps. The release Windows CI workflow repeats this benchmark. A separate Open XML check found a phrase in a table on the second PowerPoint slide and recovered the complete 29 KB original. [Desk benchmark](crates/pip-core/tests/phone.rs)

We also tried ten short, handwritten phrases on two already-running Windows model servers. There were two examples per topic, including two without a topic. All ten bypassed the keyword rules. The smaller `pip-router` returned six expected labels and abstained on the remaining four, at a median of 285 ms. The pinned Q4 `pip-local` returned nine expected labels, with one confusion between inference and training, at a median of 750 ms. A second lookup of each item made zero model calls, with medians of 2.4 ms and 3.8 ms respectively. The first-call timings include classification and the local database write.

After setup, the Windows pet can stay on the desktop. Received items go straight into the same SQLite library as desktop saves. Save a note such as “magnetic clip for the collar” with a link or photo so Pip can recall it during that project.

## Forward from anywhere with Telegram

1. Create a personal bot in Telegram's verified **@BotFather** and copy its bot token. On Windows, right-click Pip → **Open desk → iPhone → Pair Telegram / copy code**. Paste the token in that local password field. Windows encrypts it for your Windows account. You can also supply `PIP_TELEGRAM_TOKEN` through your environment.
2. Switch to your bot's **private chat**, tap Start if needed, then paste the code Pip copied. Look for the paired status in Pip. Subsequent starts of Pip resume receiving.
3. From Photos, Instagram, Messages, or another app, share or forward the chosen content to the bot in Telegram. Text, one web link per message, photos, and image/video attachments up to 20 MB are supported. A photo caption becomes its reason. Sharing a screenshot as a file preserves its original resolution for OCR.
4. Wait for **Saved to Pip** in the bot conversation. Ask “find my hinge screenshot” or “show me the latch link” to get back the matching message, link or original Telegram attachment and caption. Use a word from the message, filename or reason. Chat recall covers shares received since this capability was added. Other chats and desktop-only notes stay private.

The bot receives updates while Windows Pip is running. Telegram holds undelivered bot updates for up to 24 hours, so use the synced Pip Inbox folder in START_HERE.txt if the PC will be offline longer. Telegram is the transport for this option; the local Wi-Fi option below sends directly to the PC. To use something from iMessage, explicitly share its text, link, or image. [Telegram Bot API](https://core.telegram.org/bots/api#getting-updates)

## Save from the paired phone browser

For a capture from the paired **My Pip** browser, tap **Save** after adding a link, note or photo. If the laptop disconnects, the browser keeps one pending item for that pairing. Reopen My Pip on the same browser and address when the laptop comes back. The status changes to **Saved on your laptop** after delivery. **Discard pending save** removes an unsent item. If browser storage is disabled, keep the page open and retry online.

## Tap to focus and hand off a copied item

Use a blank NTAG213 on a plastic dock. The tag identifies the dock to the iPhone. Shortcuts sends the chosen data over your private Wi-Fi. The ESP32 can be powered off.

**On Windows, once:** Open **iPhone → Enable Wi-Fi link**. Use the three Copy URL buttons when building the Shortcut. Treat these links as pairing secrets. Allow the listener on your private network if Windows asks. The listener restarts with Pip when enabled. If the PC's local IP changes, recopy the URLs.

**On iPhone, once:** Give Foqos Screen Time access, make a profile named Pip, select the apps to block, and choose a blocking strategy that permits starting and stopping from Shortcuts. In **Shortcuts → Automation → NFC**, scan your tag and choose **Run Immediately**. Use that one automation to control the profile.

1. Add **Check if Foqos Session is Active**. If active, **Stop Foqos Profile**. Otherwise **Start Foqos Profile**. Select Pip in each action. Check the actual state again after the action. The phone applies focus first, including when Windows is asleep.
2. For a focus-only dock, send an empty **POST** to the copied ON or OFF URL using **Get Contents of URL**, according to the resulting state. End here.
3. For a combined dock, when focus has just started, also run a shortcut named **Send copied item to Pip**. Before the tap, use **Copy Link**, **Copy** on the intended message, or **Copy Photo**. In the shortcut, use **Get Clipboard** and **Get Type**. For an image, **Convert Image** to JPEG or PNG. For a URL or text, use **Get Text from Input** and **Set Name** to `pip.txt` for the body.
4. Add **Get Contents of URL** to the copied save URL. Choose **POST → Request Body → File**, supply the converted image or named text, and set its **Content-Type** header to `image/jpeg`, `image/png`, or `text/plain; charset=utf-8` as appropriate. Skip empty or unsupported clipboard contents. This sends the current clipboard on every start tap where that shortcut runs. A dedicated focus-only automation reads no clipboard.
5. Try a copied reel URL and a copied screenshot. A successful save returns HTTP 201 after local storage. A second upload of the same image or link reuses its entry. The save endpoint accepts up to 16 MiB for an image. If Wi-Fi fails, the phone still applies focus; share to Telegram or retry the save shortcut when the PC is reachable.

A simpler capture from Apple Messages is to enable **Show in Share Sheet** for a copy of the send shortcut, receive Images, URLs and Text, and use **Shortcut Input** instead of Get Clipboard. This sends only the item you share. The tag itself has no access to Messages or Photos. [Apple NFC automations](https://support.apple.com/guide/shortcuts/apdfbdbd7123/ios) · [Foqos shortcut actions](https://github.com/awaseem/foqos#ios-shortcuts-setup)

## Prepare local Supermemory sync

Pip uses SQLite today. With the app already run once, inspect what would be sent with `py sync_memory.py --dry-run`. It counts changed journal entries and saves without making network requests. For an existing Supermemory Local server on this PC, expose it on loopback port 6767 and set `PIP_LOCAL_MEMORY_KEY` to its first-boot key. Run `py sync_memory.py` once or `py sync_memory.py --watch` to retry changes each minute. Use a separate namespace via `PIP_LOCAL_MEMORY_NAMESPACE` if desired.

The mirror sends journal text, links, notes and extracted screenshot text. Media files remain on disk. Each item has a stable ID and a receipt scoped to its namespace. Edits replace the local server document. The driver connects only to 127.0.0.1. Hosted Supermemory remains a separate manual option. The native Supermemory Local release we checked supports Linux and macOS. [Supermemory Local quickstart](https://github.com/supermemoryai/supermemory/blob/main/apps/docs/self-hosting/quickstart.mdx)
