# Voice and daily briefings in Pip Desk

The [Desk and Android screening report](validation/companion-interface/README.md) includes the installer downloads, screenshots, voice timings and remaining device checks.

## Set up Pip

**Set up Pip** guides you through checking this computer, choosing how it answers and trying a conversation. The device check reports the OS, processor architecture and installed memory when available. If a local model is running, Pip times one short, fixed question and shows the result. A reply within two seconds suggests trying local answers. Without a running model, Pip suggests its local model on a 64-bit Intel or AMD Windows PC with at least 8 GB of memory, and your own OpenAI key otherwise. The setup always names what answers: Qwen3.5-2B on llama.cpp on this computer, OpenAI's gpt-4.1-mini with your key for general questions, or nothing yet.

**Download the local model** fetches the pinned llama.cpp server from GitHub and Qwen3.5-2B with its vision projector from Hugging Face, about 2 GB in total, into `%LOCALAPPDATA%\PipInference`. Pip checks each file's SHA-256 and resumes an interrupted download. Pip Desk starts the model when it opens and stops it when it quits. The server listens only on 127.0.0.1 and uses about 3 GB of memory. Circle to ask, photo descriptions and general questions need it or your own key. This sample measures the running model on this computer. GPU comparisons and choosing a quantization still need hardware benchmarks.

General questions use the local model by default. To use **Pip Cloud**, enter a personal OpenAI API key in the app, then say “Ask cloud why leaves are green”. You can also enable **Use my key for general questions**. Each cloud request sends the current question to OpenAI. Common commands and briefings stay local apart from the Gmail read you requested. Disconnecting deletes the key from Windows Credential Manager or macOS Keychain. OpenAI bills the owner of the key.

To include email, choose **Connect Gmail** and approve Google’s read-only consent screen. Builds without a configured Google desktop OAuth client first ask you to choose a Google Desktop client JSON file with the Gmail API enabled. Pip keeps the resulting grant in the OS credential store. A briefing looks up inbox subjects for yesterday and combines them with the phone recap on the laptop. **Disconnect Gmail** removes the local grant. You can revoke the Google grant under your account’s connected apps.

For an automatic recap, enable **Show a daily briefing** and choose a local time. Pip checks your paired phone inbox and connected Gmail at that time while the Desk is running, or once when you next open it that day. The recap appears in the Desk. Only the time and the last delivery date are saved. Release qualification still needs a signed-in WhatsApp Desktop, a physical microphone, a personal provider key and a consenting Gmail test account. WhatsApp address-book discovery remains open.

## Talk to Pip

Choose **Talk to Pip** from any Desk view. Say “open VS Code” or “open Downloads”. Windows resolves installed apps and familiar folders by name. macOS uses Launch Services. Common launches work offline. **Assistant options** provides a keyboard alternative and one-time provider permissions.

Pip releases the microphone while it speaks and listens for a follow-up for five seconds. Say “I’m done”, choose **Stop**, press Escape, or let the follow-up expire. Hiding the Desk document ends capture. Select an installed speech language in **Command preferences**. Windows supports system recognizers and an optional English Whisper download. macOS needs microphone and Speech Recognition access and an available on-device recognizer. Recognition, local voice availability and command language coverage depend on the device.

| Request | What happens |
| --- | --- |
| Which coding sessions need me? | Reads the last verified status from the Windows providers you enabled. For several matches Pip names up to three sessions and their projects. Say “open the second one”. |
| Open WhatsApp → text to Priya → I’ll be ten minutes late | Opens WhatsApp Desktop. Pip uses a name you previously saved, asks which Priya when names overlap, or asks you to speak and confirm an international number. “Yes and remember” saves that number on this device. The next utterance becomes a draft for that number. Review and send it in WhatsApp. |
| What did I send you yesterday? | Reads the latest three distinct items sent to Pip through the paired iMessage or Telegram inbox on the previous local calendar day. |
| Give me my morning briefing | Includes those phone saves and up to three inbox subjects if you explicitly connected Gmail. Ask at any time, or set a daily delivery time in **Set up Pip**. |
| Tell Maya on WhatsApp I’ll be ten minutes late | Opens an editable draft in Pip. Supply Maya’s international number once and optionally remember it on this device. Opening the WhatsApp link shares the phone number and draft with WhatsApp. You send it there. |
| Ask Claude Code to review these changes | Prepares a prompt for a new conversation. The destination needs a registered app link. You can copy the text if an app link is unavailable. “Dictate …” prepares text for pasting into another app. |
| Remind me to stretch in 20 minutes | Saves the reminder on this computer. Pip Desk shows due reminders while running, signals its background window when a reminder comes due, and shows outstanding reminders on relaunch. Fully quitting the Desk pauses alerts. |
| Add a task to review the PR, save a note, or add a habit | Open **My day** to manage saved items. Habit completion resets on the next local calendar day. |
| Find photos of a dog | In **Files**, add a folder and select **Index photo contents locally**. Pip sends one small JPEG or PNG preview at a time to the local vision service. Later searches use saved descriptions. **Refresh files** detects changes. Removing a folder drops its index and preserves the originals. |

Files are searched by name and, for indexed photos, by generated description. A model can miss an object. Pip never scans all your drives on startup. Download the local model in **Set up Pip** before describing photos or asking general questions. It runs on loopback port 8097. Common commands, reminders and cached file or session lookups work without it. [Local model setup](../scripts/setup_local.py)

