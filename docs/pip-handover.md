# Pip engineering handover

Pip helps a developer recover a piece of work they deliberately saved. A screenshot, reel link, note or coding-session handoff belongs to a project and carries the reason it was saved. The laptop keeps the original, its provenance and the next checkpoint. A dock tap starts focus on that checkpoint. This is the public engineering brief for both desktop chats. The owner keeps the full Word handover privately.

## The three desktop surfaces

- **Sprout** shows idle, listening, saving, local thinking, sending to cloud and active focus. Use a distinct eye state for each and persistent microphone and cloud indicators. Respect password fields, excluded apps and the capture pause. The idle budget is below 2% of one core.
- **Dock** provides Ask, Talk, Circle, Focus and “Where was I?” through a shared top-edge pill. A shortcut opens it and Escape dismisses it. In focus mode show the checkpoint title and remaining time.
- **Desk** organizes projects, checkpoints and saved originals. Each result shows origin, time, project, the user's note and the reason it matched. Home for edit, delete, export, pause, deny list and kill switch is the Desk. Keep onboarding, Sprout art, labels, component states and design tokens shared. Use native dialogs for OS permissions and file selection.

The portable interface uses React, TypeScript and Tailwind. Tauri 2 hosts one Rust core for memory, retrieval, policies, audit, sessions and focus. Thin platform adapters provide capture, OCR, foreground identity, shortcuts, credentials and packaging. Local inference programs run separately. A hardware tier and verified downloads control model availability. The phone and optional robot access the laptop through authenticated, revocable endpoints. Project memory stays on the laptop.

## Phase 0 and the first shared build

Preserve the working desktop references and the original release tags. Review the feature and performance evidence for both platforms, the SQLite layouts, credential boundaries and licences. Report contradictions and stop for the owner's audit acceptance. [Repository audit](repo-audit.md) · [Memory migration](memory-schema.md) · [Threat model](threat-model.md)

In Sprint 0, work together from `codex/s0-unify`. The first acceptance test follows this user story.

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

> Stay on your current Mac worktree and check `git status --short --branch`. Finish and push the Apple changes you already own, or confirm the checkout is clean and has no local-only commits. Give the owner your branch, full commit SHA and test results. Fetch `origin/codex/windows` and read its AGENTS.md, docs/pip-handover.md and docs/repo-audit.md. Review the Mac findings on PR #5. Once that PR is merged and the owner accepts Phase 0, take the shared Sprint 0 revision and validate the offline screenshot story on macOS. Put the tested revision, screenshot, result and any native fix on the shared PR.

## Engineering references and decisions

Kami informs sending a screenshot from the phone and finding it later by its reason. Brick and Opal inform the tap and the visible focus state. Hey Taby informs Sprout, onboarding and questions about a selected region. Dexter informs short, plain-language requests to resume developer work. AIBI Pocket Pet informs the portable character. Wearable capture is deferred. [Product references](product-plan.md#products-and-technical-references)

Use [OpenJarvis](borrowed/openjarvis.md) for desktop packaging research, [Mintu](borrowed/mintu.md) for overlay hit testing and [KuroCat](borrowed/kurocat.md) for later session hooks. Start the screenshot slice from Pip's own tested behavior. Before using another external pattern, record its immutable source files, licence and independent Pip implementation. Screenpipe and Karakeep are design references only. Any permitted verbatim MIT or Apache reuse requires retained notices in `THIRD_PARTY_NOTICES.md`. Check the licences of binaries and model weights separately.

At scaffolding time review and pin `peditx/tauri-skills` for workspace setup and `j4flmao/agent-skills` for Tauri capabilities. Review hooks before enabling Ponytail or Graphify. Use the retrieval fixture on the 16 GB tier to choose the vector index. Measure the 8 GB tier before keeping a router resident. Signing credentials, live-account access and hardware availability belong in the relevant acceptance record.

Both chats use the same GitHub PR and native acceptance suites. Consult the UI/UX accessibility and Apple HIG skills for interaction checks and the reverse-engineering skill for a specific unresolved reference question. Use the Multica Karpathy guidelines to keep each change small and its outcome verifiable. [Shared tools and plugins](product-plan.md#development-skills-and-plugins) · [Karpathy skills](https://github.com/multica-ai/andrej-karpathy-skills)
