# Pip product plan
Legacy prototype scope and acceptance · 3 December 2026. Use the [current engineering handover](pip-handover.md) for the shared-core migration, phase gates and phone-blocking deferral.

Pip helps a software engineer return to a project and protect the time to work on it. Sprout is the same green, two-leaf character on the laptop, phone and desk. The laptop holds the project memory. A tap on the shared dock starts a personal focus session on the phone.

### The experience we are building

The first desktop launch walks through meeting Sprout, microphone access, screen help, three local wake-phrase checks, voice choice and one real app-opening request. Permission steps can be skipped and setup reopened from Sprout or the desk. On Mac the native preview offers to install the full desktop before this guide runs. [Six setup screens](validation/desktop-first-run.png) · [Desktop setup reference](voice-stack-review.md#the-first-run-flow)

In the evening, send Pip a screenshot or a reel link and a few words about why it matters. Ask for it back in the same conversation. The next morning, tap the dock. On the laptop Sprout shows the next step and one relevant save. Choose to open the correct folder or coding session. On returning to the dock, finish phone focus and leave the next checkpoint.

- **On the desk.** Give the physical Sprout expressive eyes and an obvious tap spot. Validate the gesture with a passive NFC tag before building the electronics.
- **On the laptop.** Keep Sprout at the screen edge. Clicking opens Ask, Talk, Circle or Focus. Everyday requests use ordinary speech. Say “open VS Code”, “open my project folder” or “open this” after Pip shows a save. If the target is unclear, Pip asks which one and accepts its name. Show the current project, one next step and one relevant save. Expose what the microphone and model are doing.
- **On the phone.** Support a short message and the share sheet. Keep each person’s app selection, active focus and private captures separate, even when two people use the same dock.

### Scope and focus behavior
The first release covers physical focus, capture and recall, return to a project, and a small set of desktop actions for engineers. The laptop timer measures work time. Selected apps stay blocked when the laptop timer ends. The owner taps the same dock again to unblock them. If the dock is lost, the owner can recover access on their own phone. Test both paths on each supported phone.

Keep push-to-talk, explanations of a selected screen region, and meeting notes that a person explicitly starts or imports. Keep existing integrations available. Defer screen drawing, shopping, proactive wellness prompts and a wearable voice client. Continuous recording, private Instagram crawling and unrelated app automation are outside the frozen release. New ideas can be discussed after the acceptance gates close.

## What works today
The Windows and Apple desktop tracks are combined in prototype candidate `0bab014`. The sections below cover the frozen milestones. The December 3 handoff records the first-run results and the next physical checks. [Combined desktop acceptance](acceptance.md#desktop-prototype-handoff) · [Apple device checks](apple-acceptance.md)

- **Windows.** Sprout restores checkpoints and timers, answers visual questions, opens folders and VS Code, and starts, resumes or checks linked Claude Code and Copilot sessions. Pip distinguishes a finished assistant turn from a completed task. An accepted dock tap survives restart. A test with two independent laptop profiles left the second owner’s session active when the first finished. [Desktop and dock checks](https://github.com/siddhu1716/pip/actions/runs/47099551283)
- **macOS.** The developer build includes native capture, speech, Finder and Terminal actions. On `codex/macos-ios` at `0e68971`, the Apple track verified that relaunching the desktop restored the intended project, original screenshot, reason and linked coding session. Its M1 package check used an empty profile. Public signing and physical permissions checks remain open. [Apple acceptance record](https://github.com/siddhu1716/pip/blob/0e68971/docs/apple-acceptance.md)
- **Phone focus.** The iPhone now owns its selected apps and focus state offline. Its simulator and two-owner fixtures cover relaunch, reconnect, the return tap, lost-dock recovery and retrying a capture. Verify the real Screen Time shield and NFC scan on two signed iPhones. The Android preview controls desktop focus. Phone-side Android enforcement still needs implementation and device qualification. [iOS Simulator](https://github.com/siddhu1716/pip/actions/runs/47101465013) · [Apple device checklist](https://github.com/siddhu1716/pip/blob/0e68971/docs/apple-acceptance.md) · [Android preview](https://github.com/siddhu1716/pip/blob/d803682/mobile/README.md)
- **Phone memory.** On Windows, a paired private Telegram chat accepts screenshots and links with a reason. Ask “find my hinge screenshot” or “show me the latch link” to retrieve the original. Same-chat recall and retry passed with a simulated bot. The paired My Pip browser kept a pending save across an offline reopen in Edge. Phones paired to one laptop can search that owner’s library. Two people sharing a dock use separate profiles. Live Telegram delivery and the two-phone tag test are open. [Phone setup](https://github.com/siddhu1716/pip/blob/codex/windows/PHONE_SETUP.md) · [Windows acceptance](https://github.com/siddhu1716/pip/blob/codex/windows/docs/acceptance.md)
- **Voice and hardware.** Laptop inference, speech and push-to-talk have fixture coverage. Real-room wake reliability is open. The StickS3 K150 firmware, virtual board, animations and printable shell exist. Physical NFC range, button feel, reconnect, audio and battery life need hardware. [Desktop measurements](https://github.com/siddhu1716/pip/blob/d803682/docs/desktop-companion-report.md) · [Shell and fit gauge](https://github.com/siddhu1716/pip/blob/d803682/wearable/body/README.md)

## Milestones and acceptance
Work can proceed on independent desktop and phone checks in parallel. A passing simulation closes only the software part of a gate. Record the build, fixture or device, observed result and remaining gaps.

### 1. Protect focus with one shared dock
The Apple track owns iPhone enforcement and recovery. Apply the selected shields on the phone when the laptop sleeps or Wi-Fi is off. Persist the state through relaunch, handle denied or revoked permission, and support the agreed finish and lost-dock recovery rules. Desktop synchronization can catch up on reconnect.

The Windows track owns the desktop receiver and its compatibility tests. Use one passive tag with two independently configured phones. Starting or ending A’s session must leave B’s session, app choices and private saves alone. A dock tap starts or ends focus on the phone that scanned it. Pairing with a laptop requires that laptop owner’s credentials. Qualify iPhone first. For Android, establish the supported enforcement mechanism for the chosen distribution channel and run the same physical tests before claiming parity.

### 2. Recover yesterday’s material and act on it
First prove Telegram capture, acknowledgement and private same-chat recall using one link, one screenshot and their reasons. Test repeats, interruption, an unavailable receiver and a request from a different sender. On a phone client, keep a pending capture through a disconnect and show when delivery succeeds. A duplicate retry should yield one durable save.

Use one acceptance story on both desktops. Save two projects with similar material, restart Pip, resume the intended checkpoint, show the original with its reason, and open the correct workspace or linked coding session. Test cancelling a visual or voice request. Then use real saves for a week and record which resurfaced items actually helped someone resume work.

### 3. Qualify the physical Sprout and package the desktop builds
Bench-test the stock K150 before printing a case. Test the eyes, both buttons, shake, USB reconnect and the tag’s read range in its intended position. Measure battery behavior and test mute, capture and playback on hardware before promising voice from the robot. Keep project memory and inference on the laptop.

Run fresh-install, signed-distribution where applicable, microphone, screen-access and accessibility checks on real Windows and Mac systems. Verify the selected Telegram path with an owner-controlled bot and the phone blocker on real iOS and Android hardware. Track optional Gmail consent separately. Publish platform claims only for checks with evidence.

## Products and technical references
Each reference supplies an interaction or a test. Studying a reference does not extend Pip’s release scope.

- **Brick.** Study the physical start and return gesture, leaving the dock behind and using one object with independently configured phones. [Brick](https://getbrick.com/)
- **Opal.** Study how a person chooses apps, sees focus state and understands how a session ends. [Opal](https://opalapp.com/)
- **Hey Taby.** Study asking about a circled detail, push-to-talk, cancellation and visual explanation. Screen annotation remains later work. [Hey Taby](https://www.heytaby.com/)
- **Dexter.** Study short typed or spoken commands with visible outcomes. Pip adapts the pattern to opening a project or checking a coding session. [Dexter](https://dextercopilot.ai/)
- **LivingAI AIBI Pocket Pet.** Use the portable character, recognizable expressions and gentle reminders as design references. User-started meeting capture is Pip’s own design choice. [AIBI](https://living.ai/aibi/)
- **Kami.** Study sending an item as casually as messaging a friend, recalling it in that conversation, and resurfacing a useful save. For Pip, a project and a reason give the save its context. [Kami](https://kami.so/)

### Earlier engineering references
- **Phone focus and capture.** Foqos is a reference for an NFC-triggered iPhone focus profile. ActivityWatch and CopyQ are earlier references for opt-in activity and explicit capture. [Foqos](https://github.com/awaseem/foqos) · [ActivityWatch](https://github.com/ActivityWatch/activitywatch) · [CopyQ](https://github.com/hluk/CopyQ)
- **Reference board and firmware.** StickS3 K150 is the bench target. Pixel-Pets informs gesture behavior, Stack-chan M5Stack-Avatar informs expressions, Xiaozhi ESP32 informs audio transport, M5StickS3 Demo provides diagnostics and Meta Muse Gadget SDK is a board and mobile reference. [Hardware inventory and pinned upstreams](https://github.com/siddhu1716/pip/blob/d803682/README.md#voice-and-upstream-projects)
- **Other robot studies.** Tiny Engineer, QBIT, TongDou V9 and Sarah Li’s Build a Tiny Desk Robot are references for poses, small displays, voice and laptop-hosted memory. [Original project links](https://github.com/siddhu1716/pip/blob/d803682/README.md#voice-and-upstream-projects)

## Development skills and plugins
Use tools only for an acceptance question in the frozen plan. Developer tooling is separate from the software a Pip user installs.

- **Implementation.** Use the Codex repo workflow, Git, and the existing platform test suites. Apply the Multica repository’s Karpathy-inspired guidance by stating assumptions, choosing the smallest sufficient change, keeping the diff focused, and verifying the requested outcome. It is third-party guidance and can be read directly in either chat. [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills)
- **Apple interaction.** Use `hig-platforms`, `hig-patterns`, `hig-components-controls` and `hig-components-status` for app selection, permissions, offline focus and recovery. Use `uiuxdesigner:accessibility-audit` for shared checks. Verify keyboard behavior, Narrator on Windows and VoiceOver on Apple hardware.
- **Product research.** Use `reverse-engineer-anything` for a specific unresolved question about shipped behavior. Start with existing Taby and Dexter reports. Use source inspection for Pip. Measure real behavior when a static package cannot establish latency, power use or microphone reliability. [Taby report](https://github.com/siddhu1716/pip/blob/d803682/docs/voice-stack-review.md) · [Dexter report](https://github.com/siddhu1716/pip/blob/d803682/docs/dexter-windows-review.md)
- **GitHub and browser testing.** Use the GitHub connector or authenticated GitHub CLI for branch comparisons, scoped PRs and Actions results. Use the browser or Playwright against the phone controller with synthetic data. Use the computer-use plugin for native UI checks when it helps. Xcode and native Windows test tools cover device permissions and desktop actions.
- **Diagnostics and publishing.** Use WPR/WPA or py-spy for a measured Windows regression, Instruments for a Mac regression, and Ruff with existing tests for Python changes. Use the Documents skill to render and inspect the Word edition. Gmail, Telegram and coding CLIs are product integrations with separate qualification. Use fixtures for routine tests.

## Working agreement and handoff
Windows owns `codex/windows`, the Windows receiver, Windows acceptance and the Windows side of shared features. Apple owns `codex/macos-ios`, `macos/`, `mobile/ios/` and physical Apple checks. The Android client belongs to the phone focus milestone and needs an Android device owner for qualification. Coordinate changes to shared Python code, the pairing API, focus semantics and checkpoint data through one owner and one example that both platforms can run.

**Development loop.** Fetch both remote branches, pick the next unfinished acceptance case, reproduce it, make the smallest change, and run its focused check plus the applicable suite. Commit and push the tested change to the owning branch. Check CI, fix failures, and record the commit, result, remaining external dependency and next action. Move to another independent case if hardware or an account is unavailable. Stop when all assigned gates have evidence or further progress requires the owner. Use a reviewed integration into `main`.

**First shared example.** One dock, two phones and a sleeping laptop. Phone A starts focus offline while B remains usable. B can start its own session. Restart A, reconnect the laptop, then finish A and check that B keeps its state. Repeat with a lost-dock recovery on A. Record the phone OS, build revision and observed enforcement. Both desktop tracks can test independent focus and project-recall behavior while phones are being qualified.

**Prompt for the Mac Codex chat.** Stay on `codex/macos-ios` and preserve local edits. Fetch both branches and read the Windows branch’s current `docs/product-plan.md`, the repository’s `AGENTS.md` and the Apple acceptance record. Continue from the existing offline focus and recovery work. Verify “open VS Code”, “open my project folder” and “open this” after showing a save. When the target is unclear, ask for its name. Test typed and spoken requests. Keep the return-tap rule and separate owners. Run Mac and iOS checks, push tested Apple changes, check CI and give me the first physical test that needs my devices.
