# Install Pip on your iPhone with a free Apple ID

Pip isn't on the App Store yet. Testers with a Windows PC can install it with [Sideloadly](https://sideloadly.io) and their own free Apple ID. You need an iPhone with iOS 17 or later, a USB cable and Pip Desk on your laptop.

## What this build can and can't do

Chat, **Share → Save to Pip**, questions to your laptop, pairing and captures that wait until the laptop is back all work.

- **No dock focus or app blocking.** A free Apple ID can't sign the NFC and Screen Time permissions they need. The **Focus** tab says that focus with the Pip dock needs the App Store version.
- **No Live Activity.** It showed only dock focus, so this build leaves it out.

Apple limits apps installed with a free Apple ID:

- Pip stops opening after **7 days** unless it's refreshed. Sideloadly can refresh it for you.
- At most **3** such apps can be on the iPhone at once. If you use AltStore or SideStore, it takes one of them.
- One Apple ID can register **10 App IDs every 7 days**. Pip uses 2: the app and Save to Pip.

## Install

1. If Sideloadly asks for iTunes or iCloud, install them from Apple's website, not the Microsoft Store: [iTunes for Windows (64-bit)](https://www.apple.com/itunes/download/win64), and iCloud from the direct link in [AltStore's Windows guide](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows). If you have the Microsoft Store versions, uninstall them first.
2. Install Sideloadly for Windows from [sideloadly.io](https://sideloadly.io).
3. Download `Pip-iPhone.ipa` from the [latest Pip release](https://github.com/siddhu1716/pip/releases/latest).
4. Connect the iPhone with USB, unlock it and tap **Trust**.
5. Open Sideloadly, drag `Pip-iPhone.ipa` into it and enter your Apple ID. A separate Apple ID just for sideloading is a good idea. Sideloadly sends it only to Apple. Turn on Sideloadly's automatic refresh option for Pip. Don't remove app extensions, because Save to Pip is one. Then start.
6. On the iPhone, open **Settings → Privacy & Security → Developer Mode**, turn it on and tap **Restart**. After the restart, confirm and enter your passcode.
7. Open **Settings → General → VPN & Device Management**, tap your Apple ID and trust it.

## Pair and save

1. Put the laptop and iPhone on the same Wi-Fi.
2. On the laptop, open **Pip Desk → Phone**, choose **Receive from phones**, then **Pair a phone**.
3. Scan the code with the iPhone's **Camera** and open the link. Pip asks to pair with your laptop. Tap **Pair**, and allow local network access if iOS asks.
4. In Photos, Safari or another app, tap **Share → Save to Pip**. The capture appears in Pip's chat and waits there if the laptop is away.

## Keep Pip working past 7 days

Sideloadly's background service refreshes Pip before it expires whenever the PC can see the iPhone, over USB or Wi-Fi. To use Wi-Fi, connect the iPhone with USB once, open iTunes, select the iPhone, then **Summary → Options**, turn on **Sync with this iPhone over Wi-Fi**, then choose **Sync** and **Done**. Keep the PC on and on the same Wi-Fi as the iPhone. Windows may also need Apple's Bonjour service.

If Pip has expired, sideload it again. For a new version, sideload the new `Pip-iPhone.ipa`. Use the same Apple ID, and the same bundle ID if you changed it in Sideloadly, so the new install replaces Pip and keeps its pairing and waiting captures.

## Other installers

AltStore Classic and SideStore can install the same `Pip-iPhone.ipa`. They rename Pip's app group for your Apple ID by adding your team ID. Pip reads the name from the profile installed with it, so the app and Save to Pip still share their captures.

## Sources

[Sideloadly FAQ](https://sideloadly.io/faq) · [AltStore: App IDs](https://faq.altstore.io/altstore-classic/app-ids) · [AltStore: Activating Apps](https://faq.altstore.io/altstore-classic/activating-apps) · [Apple: Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device) · [Apple: capabilities for each membership](https://developer.apple.com/help/account/reference/supported-capabilities-ios)
