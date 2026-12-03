# Send something to Pip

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
