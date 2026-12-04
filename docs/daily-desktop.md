# Daily commands in Pip Desk

Open **Commands and sessions**. Type “open VS Code” or “open Downloads”, or press **Talk** and finish speaking. Windows resolves installed apps and familiar folders by name. On macOS the Desk uses Launch Services. Both run common launch commands locally.

**Start conversation** turns on spoken replies and listens for another question after playback ends. The follow-up window lasts five seconds. Speak during that window to continue, say “I’m done”, press **Stop**, or press Escape. Leaving the view ends the conversation. Select an installed speech language in **Command preferences**. Windows supports system recognizers and an optional English Whisper download. macOS needs microphone and Speech Recognition access and an available on-device recognizer. Local spoken voices depend on the device and language. Common commands use English, with a few Spanish and Hindi shortcuts. General questions use the configured local model.

| Request | What happens |
| --- | --- |
| Which coding sessions need me? | Shows the last verified status from the Windows providers you enabled. “Open the Claude one” uses the results of the preceding question. An ambiguous choice shows matching projects. |
| Tell Maya on WhatsApp I’ll be ten minutes late | Opens an editable draft in Pip. Supply Maya’s international number once and optionally remember it on this device. Opening the WhatsApp link shares the phone number and draft with WhatsApp. You send it there. |
| Ask Claude Code to review these changes | Prepares a prompt for a new conversation. The destination needs a registered app link. You can copy the text if an app link is unavailable. “Dictate …” prepares text for pasting into another app. |
| Remind me to stretch in 20 minutes | Saves the reminder on this computer. Pip Desk shows due reminders while running, signals its background window when a reminder comes due, and shows outstanding reminders on relaunch. Fully quitting the Desk pauses alerts. |
| Add a task to review the PR, save a note, or add a habit | Open **My day** to manage saved items. Habit completion resets on the next local calendar day. |
| Find photos of a dog | In **Files**, add a folder and select **Index photo contents locally**. Pip sends one small JPEG or PNG preview at a time to the local vision service. Later searches use saved descriptions. **Refresh files** detects changes. Removing a folder drops its index and preserves the originals. |

Files are searched by name and, for indexed photos, by generated description. A model can miss an object. Pip never scans all your drives on startup. Start the local multimodal service before describing photos or asking general questions. It uses the existing Pip model setup on loopback port 8097. Common commands, reminders and cached file or session lookups work without it. [Local model setup](../scripts/setup_local.py)

