# Pip engineering handover

Pip helps a developer recover something they deliberately saved and resume their work. The phone sends the item. The paired laptop preserves the original, makes it searchable and holds the user's checkpoints. A project and a personal note are optional. A dock tap starts focus on a checkpoint. This is the public engineering brief for both desktop chats.

## Send a memory to Pip

The learning inbox now has two receiving adapters in the shared backend. Android can send to a paired private Telegram bot. The experimental iMessage adapter polls a configured Sendblue account for one sender and Pip number. Both store the original on the laptop, use AIML as the default collection, keep captions optional and queue extraction after the database commit. The **Phone inbox** in the shared Desk searches this library in place. Confirm delivery, redelivery and offline recovery with real accounts before selecting an iMessage service for release. [Setup and measured coverage](../PHONE_SETUP.md#learning-inbox-in-pip-desk)

Use the same setup on lower-memory Windows and Apple Silicon. Basic capture and search use SQLite. When local rules have insufficient evidence, the optional classifier can call a quantized chat model, a Jev-compatible decision endpoint or an individually approved HTTPS API. A self-hosted Mac can use a Metal-capable model server. Mixture-of-experts paging belongs to the chosen engine and supported weights. Physical M5 performance, classification quality on real study material, and the cost of the remote route remain to be measured. [llama.cpp](https://github.com/ggml-org/llama.cpp) · [Colibri evaluation](borrowed/colibri.md)

The [Word handoff](Pip%20phone%20capture%20and%20desktop%20memory.docx) opens with the tested revision and a prompt for the next session. It records the interaction, verified baseline, platform owners and remaining acceptance tests.

The owner clarified the capture flow on 4 December 2026. Send a screenshot or forward an Instagram reel link in an iMessage conversation with **Pip**. Pressing Send completes the user's part. The user can add a message such as “for my desk” if they wish. A screenshot is stored as the attachment Pip received. A shared reel URL is stored as a link with any supplied caption or preview. If the reel becomes private, the link and original message remain searchable. [Kami interaction reference](https://kami.so/)

The paired Windows PC or Mac owns durable storage and inference. It records the sender's paired conversation, message identity, source and time, saves the original first, then extracts available text locally. A second delivery of a message reuses the first receipt. If the laptop is asleep, the transport may acknowledge receipt and show a queued state. **Saved to your laptop** requires a durable acknowledgement from Pip. First prove the receiving route's attachment handling, offline retention, expiry and redelivery on a real iPhone paired to each desktop OS.

Pip can propose a title, topic or existing project using text visible in the screenshot, a shared caption and the user's existing projects. On capable laptops, evaluate a local vision model for pictures with little readable text. Uncertain items stay in the Inbox. A user can find and correct them later. Keep suggestions separate from the user's words and preserve corrections during reclassification. For example, sending a screenshot of a missing Python module without a caption should let the user later find “that Python import error” and open the original. Store a reason only when the user supplies one.

The next shared milestone is one real iMessage → local Inbox → search and open round trip. An ordinary Pip contact needs a receiving service. Sendblue documents an inbound message ID and a temporary attachment URL. Its published inbound media lifetime is 30 days. Evaluate the provider's platform terms, regional availability, attachment handling, deletion, retention and cost using synthetic images before choosing a service. The relay should deliver to the paired laptop and expire its temporary copy. Actual provider retention needs disclosure. [Sendblue receiving documentation](https://docs.sendblue.com/getting-started/receiving-messages/)

Apple Messages for Business offers a separate business conversation entered through a link or button. Apple requires a registered business, an approved messaging provider and a route to a human agent. Treat this as an option only if that experience fits Pip. The existing native phone share clients and private Wi-Fi receiver can exercise the same memory contract in development. The ordinary desktop experience should open on the Inbox and project work. Keep recovery of existing desktop saves during this transition. [Apple program FAQ](https://register.apple.com/resources/messages/messaging-documentation/faq) · [Current phone prototypes](../mobile/README.md)

Benchmark a small local classifier only after delivery works. Compare simple local matching, the existing local model path and a Colibri decision model on the same labeled screenshots and reel shares, including ambiguous and link-only cases. Measure correct project suggestions, wrong assignments, abstentions, search quality, cold and warm latency, peak resident memory, idle CPU and disk reads on 8 GB and 16 GB laptops. Enable a model only where it improves retrieval at an acceptable resource cost. The Inbox and exact search work with classification disabled. [Jev decision pattern](borrowed/alfred.md) · [Colibri evaluation](borrowed/colibri.md)

## The three desktop surfaces

- **Sprout** shows idle, listening, saving, local thinking, sending to cloud and active focus. Use a distinct eye state for each and persistent microphone and cloud indicators. Respect password fields, excluded apps and the capture pause. The idle budget is below 2% of one core.
- **Dock** provides Ask, Talk, Circle, Focus and “Where was I?” through a shared top-edge pill. A shortcut opens it and Escape dismisses it. In focus mode show the checkpoint title and remaining time.
- **Desk** organizes projects, checkpoints and saved originals. Each result shows origin, time, project, the user's note and the reason it matched. Home for edit, delete, export, pause, deny list and kill switch is the Desk. Keep onboarding, Sprout art, labels, component states and design tokens shared. Use native dialogs for OS permissions and file selection.

The portable interface uses React, TypeScript and Tailwind. Tauri 2 hosts one Rust core for memory, retrieval, policies, audit, sessions and focus. Thin platform adapters provide capture, OCR, foreground identity, shortcuts, credentials and packaging. Local inference programs run separately. A hardware tier and verified downloads control model availability. The phone and optional robot access the laptop through authenticated, revocable endpoints. Project memory stays on the laptop.

## Phase 0 and the first shared build

Preserve the working desktop references and the original release tags. Review the feature and performance evidence for both platforms, the SQLite layouts, credential boundaries and licences. Report contradictions and stop for the owner's audit acceptance. [Repository audit](repo-audit.md) · [Memory migration](memory-schema.md) · [Threat model](threat-model.md)

The owner accepted Phase 0 on 3 December 2026 after PR #5 merged at `64eb41c`. Both platforms use `main` as their permanent base and `codex/s0-unify` as their shared working branch for PR #6. Five merged development branches were renamed under `old/` at their original commits. On 6 December 2026 they became `old/` tags at the same commits, so the branch list holds only `main`, `codex/s0-unify` and the baselines. `legacy/` preserves the two release baselines. [Shared acceptance case and implementation](https://github.com/siddhu1716/pip/pull/6)

The original screenshot release at `c4bf579` passed its installed Windows and Mac tests. The Mac chat also recorded successful physical M1 recovery on PR #6. The Windows chat continues on the shared branch with migration, checkpoints, focus and installer qualification. [Windows work loop](windows-work-loop.md)

The first Sprint 0 acceptance test used the following desktop story to establish offline byte recovery. The phone capture decision above supersedes its form as the everyday product design.

> On either laptop I pick a screenshot, choose a project and write “why I saved this.” After quitting Pip and moving the source file, I reopen Pip offline, search for my reason and open the saved original.

Use a disposable profile. Verify the saved bytes, result provenance and failure behavior on both OSes. Back up both legacy profile formats before running any additive, reversible migration. Completing the screenshot story is the first milestone. Sprint 0 finishes when the same suite passes on both OSes and installations can save, search, checkpoint and complete a focus session offline. Package Windows x64 and ARM64 as NSIS and MSI, and macOS as a universal DMG. Record signing and notarization separately until credentials are available.

## Ordered backlog and exit checks

| Worktree | Work and evidence |
| --- | --- |
| `codex/s1-trustworthy-memory` | Round-trip 50 provenance-bearing artefacts through save, export, import and delete on both systems. Verify deletion of derived data, privacy controls and visible capture state. On at least 200 artefacts and 50 queries require Recall@5 ≥0.85, MRR ≥0.70 and local p95 <500 ms. Qualify wake on two microphones with ≥200 positive and ≥400 negative clips, ≥90% detection, ≤0.5 false wakes/hour and p95 <700 ms. Until qualified, use push-to-talk as the dependable path. |
| `codex/s2-continuity` | Create a checkpoint within 30 seconds, resume within two interactions and render the card at p95 <1 second excluding generation. A coding-session handoff carries repo, worktree, agent, objective, status, last action, sources and next action. Use reviewed adapters, hooks and declared outputs. Enrich captures on request. Qualify local model routing, per-item cloud review, Mac voice/circle with native permissions and signing, and opt-in read-only Gmail. |
| `codex/s3-endpoints` | Pair up to three phones to a laptop, expire one-use codes and revoke immediately. Exercise phone save, query, approval and checkpoint-linked focus. Test NFC start, early finish and offline recovery on devices. Recover from robot reboot and network loss. Measure LAN intent-to-animation below 200 ms. Demonstrate phone save → desktop resume → robot tap → focus on that checkpoint. |

The first physical target in this brief is the CoreS3/StackChan class. Test the simulator and a meaningful gesture before the board. Qualify touch, push-to-talk, playback and a physical mute indicator. Disable and shutter the camera. The robot keeps only its identity, certificates and animation assets. The older StickS3 firmware and enclosure measurements are separate evidence. Phone app blocking is a later entitlement and policy gate. Wearable capture, drawing, health reminders, general computer control and autonomous sending are outside these sprints.

## The two-chat development loop

One chat owns each shared change. Windows owns shared Rust and frontend edits for the first slice. Mac owns its adapters, installer and validation at the same revision. Start from an acceptance test, implement the smallest complete behavior, run it on both platforms and compare screenshots at the same logical window size. Record actual outcomes, open cases and the next owner on one PR. Use reviewed merges and fast-forwards. Wait for a push or a clean-worktree handoff before moving another chat's branch.

Every action passes policy. Reads and drafts are distinct from mutations and destructive actions, which need confirmation and an idempotent audit entry. An uncertain result needs review. Cloud use requires an item-specific payload, provider, usage estimate and cancel action. Store secrets in Credential Manager or Keychain. Capture starts deliberately and remains visible. Preserve the privacy review, acceptance-first rules and reporting requirements in the opening block of [AGENTS.md](../AGENTS.md).

**Handoff for the Mac chat**

> Use `main` as the permanent base and `codex/s0-unify` as the shared working branch for open PR #6. Preserve any local edits, fetch origin, and fast-forward the shared branch. Read AGENTS.md and the “Send a memory to Pip” section of docs/pip-handover.md. The physical M1 screenshot check for 0.1 is recorded. For the new flow, the iPhone sends an ordinary iMessage to Pip with an image or reel URL and no required explanation. The paired laptop owns storage, inference and recall. Coordinate the receiving transport and shared Rust contract on the PR before implementing a Mac adapter. Record the tested commit and device result there.

## Engineering references and decisions

### Reusing the four desktop-control references

For voice commands, app control and taught shortcuts, start with the following four references. Check for a reusable component before writing a new one. Keep the shared Desk and the native adapters that already open apps and folders and return to a coding session.

| Reference | What Pip can reuse |
| --- | --- |
| Alfred | Its MIT-licensed router checks explicit names and context before consulting a model. Its Mac controls use Apple-specific interfaces. Pip can reuse portable routing logic where it improves a measured case and send the chosen action through the Windows or Mac adapter. [Routing source](https://github.com/zisshh/computer-use/blob/d291f322579e5f442048f3f6f0b195789f7bff8b/alfred_computer_use/routing.py) · [Mac adapter](https://github.com/zisshh/computer-use/blob/d291f322579e5f442048f3f6f0b195789f7bff8b/alfred_computer_use/osa.py) |
| Atticus | Its MIT-licensed shortcut tests show how a phrase can replay a successful action. Pip already supports “when I say my editor, open VS Code” and lets the user forget it. Item corrections and project memory are later work. [Shortcut tests](https://github.com/SaarthurR/atticus-mac/blob/73822cb07b2c3404e2e6876d659a27f49f4005b4/tests/test_learning_e2e.py) · [Desk implementation](../apps/desktop/src/Commands.tsx) |
| OpenJarvis | Its Apache-2.0 desktop configuration demonstrates packaging a single frontend with Tauri. Both Pip installers already consume the shared Desk. [Tauri configuration](https://github.com/open-jarvis/OpenJarvis/blob/aa0faf8d7821464b5860cb6fc656e1ebe5951b86/frontend/src-tauri/tauri.conf.json) · [Licence](https://github.com/open-jarvis/OpenJarvis/blob/aa0faf8d7821464b5860cb6fc656e1ebe5951b86/LICENSE) |
| Dexter | The public demos show a user asking for an action in plain language and seeing the result in the connected app. Use them to design Pip's interactions. Dexter retains ownership of its software and its published terms restrict copying and reverse engineering. [Product demos](https://dextercopilot.ai/) · [Terms, sections 5 and 8](https://dextercopilot.ai/terms) |

The acceptance case for these decisions is “Which coding session needs me? Open that one.” The provider supplies the session ID and the last verified event. Pip selects the owning application and reopens the same conversation. Confirm the outcome in the real application, including two projects with identically named sessions. [Session and reopen evidence](validation/windows-command-performance.md#session-status-and-release-qualification)

Kami informs sending a screenshot from the phone and finding it later by its reason. Brick and Opal inform the tap and the visible focus state. Hey Taby informs Sprout, onboarding and questions about a selected region. Dexter informs short, plain-language requests to resume developer work. AIBI Pocket Pet informs the portable character. Wearable capture is deferred. [Product references](product-plan.md#products-and-technical-references)

Use [OpenJarvis](borrowed/openjarvis.md) for desktop packaging research, [Mintu](borrowed/mintu.md) for overlay hit testing and [KuroCat](borrowed/kurocat.md) for later session hooks. Start the screenshot slice from Pip's own tested behavior. Before using another external pattern, record its immutable source files, licence and independent Pip implementation. Screenpipe and Karakeep are design references only. Any permitted verbatim MIT or Apache reuse requires retained notices in `THIRD_PARTY_NOTICES.md`. Check the licences of binaries and model weights separately.

For Sprint 0, the two chats can consult the same pinned Tauri development skills. Review hooks before enabling Ponytail or Graphify. Use the retrieval fixture on the 16 GB tier to choose the vector index. Measure the 8 GB tier before keeping a router resident. Signing credentials, live-account access and hardware availability belong in the relevant acceptance record. [Desktop workspace skill at 179dcd2](https://github.com/peditx/tauri-skills/tree/179dcd23d3b4883a3bf12eed8e1dc5f93f2f039a/skills/tauri-desktop-apps) · [Tauri capabilities skill at bee4cfc](https://github.com/j4flmao/agent-skills/tree/bee4cfce58544ee4cb602cd12a4be61ee8956886/skills/desktop/tauri)

Both chats use the same GitHub PR and native acceptance suites. Consult the UI/UX accessibility and Apple HIG skills for interaction checks and the reverse-engineering skill for a specific unresolved reference question. Use the Multica Karpathy guidelines to keep each change small and its outcome verifiable. [Shared tools and plugins](product-plan.md#development-skills-and-plugins) · [Karpathy skills](https://github.com/multica-ai/andrej-karpathy-skills)

Atticus informs how Pip should remember a person's corrections and the shortcuts they explicitly teach. Use it to guide later continuity work. The immediate milestone remains iMessage capture and laptop recall. [Atticus source review](borrowed/atticus.md)

EricTechPro’s Jarvis provides a separate reference for streaming spoken replies, adapting context to local hardware and linking answers to original notes. Its proposed first experiment measures time to first audible reply on the existing voice path. [Jarvis source review](borrowed/erictech-jarvis.md)
