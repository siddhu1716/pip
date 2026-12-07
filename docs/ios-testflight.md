# Put Pip on your iPhone with TestFlight

GitHub's Mac runners build, sign and upload Pip, so you don't need a Mac. You need an Apple Developer Program membership and about 20 minutes for the one-time setup. After that, each upload takes one click.

## One-time setup

1. **Pick a bundle ID you own**, for example `com.yourname.pip`. Apple requires it to be unique, so the project's default `app.pip.personal` may not be available.
2. **Register the IDs.** In [Certificates, Identifiers & Profiles](https://developer.apple.com/account/resources/identifiers/list), add these App IDs:
   - `<bundle>`, with **App Groups**, **NFC Tag Reading** and **Family Controls (Development)** enabled;
   - `<bundle>.share`, with **App Groups** enabled;
   - `<bundle>.island`.

   Then add the app group `group.<bundle>` and assign it to both `<bundle>` and `<bundle>.share`.
3. **Create the app record.** In [App Store Connect](https://appstoreconnect.apple.com/apps), choose **+ → New App** for iOS and select `<bundle>`. The name has to be unique on the App Store, so something like "Pip – Send it to Pip" may be needed. The SKU can be anything.
4. **Create an API key.** Go to **Users and Access → Integrations → App Store Connect API → Team Keys** and generate a key with **Admin** access. Xcode needs Admin to create the cloud-managed signing certificate and profiles. Download the `.p8` file. Apple lets you download it only once.
5. **Add the settings to GitHub.** Open the repository's **Settings → Secrets and variables → Actions**.
   - Variables: `APPLE_TEAM_ID` (Membership details in your developer account) and `IOS_BUNDLE_ID` (`<bundle>`).
   - Secrets: `ASC_KEY_ID`, `ASC_ISSUER_ID`, and `ASC_KEY_P8` (the whole text of the `.p8` file).

## Upload a build

1. Open **Actions → Send Pip for iPhone to TestFlight → Run workflow**. Leave **Include Screen Time app blocking** off for now.
2. Apple processes the build, which usually takes 10–30 minutes. Then App Store Connect asks an export compliance question for the build. Answer it there.
3. In **TestFlight → Internal Testing**, add yourself. Install Apple's TestFlight app on your iPhone and accept the invite.
4. In Pip Desk on Windows, open **Phone → Pair a phone** and scan the code with the iPhone camera. Both devices must be on the same Wi-Fi.

Each run uploads the build number of that workflow run. If a setting is missing, the workflow builds the release app without signing, lists what's missing and stops.

## App blocking

Pip's Focus uses Apple's Screen Time API, so TestFlight and App Store builds need Apple's approval. The Account Holder requests it once through [Family Controls distribution](https://developer.apple.com/contact/request/family-controls-distribution). Until Apple approves it, builds leave the entitlement out. Capture, chat, search, pairing and the NFC dock still work, and Focus says Screen Time access wasn't granted. After approval, run the workflow with **Include Screen Time app blocking** on. [Apple's guide](https://developer.apple.com/documentation/familycontrols/requesting-the-family-controls-entitlement)

## What stays private

The workflow uses the API key only to sign and upload. The key is written to the runner's temporary folder and deleted when the step ends. The app itself is unchanged. It talks only to the laptop you pair.
