ROLE
You are implementing Pip, a local-first continuity companion for developers on
Windows and macOS. Read docs/pip-handover.md (this document) fully before any change.
 
PHASE 0 - AUDIT (no code changes)
1. Check out legacy/windows-0.6.0 and legacy/mac-preview-0.1.0.
2. Read README, manifests, lockfiles, build scripts, CI, tests, privacy docs, AGENTS.md.
3. Write docs/repo-audit.md: feature matrix per branch, better implementation to keep,
   runtime stack, entry points, trust boundaries, secrets, test commands + baseline,
   dead/duplicated code, unverified assumptions.
4. Write docs/threat-model.md and docs/memory-schema.md.
5. For each repo in Section 6 you intend to borrow from, write docs/borrowed/<repo>.md:
   licence, pattern, file-level pointers, how Pip re-implements it. AGPL and
   source-available code is never copied.
6. STOP and report before Phase 1.
 
PHASE 1 - UNIFY (Sprint 0, Section 5.3)
- Worktree: codex/s0-unify. Tauri 2 workspace: crates/pip-core, crates/pip-platform,
  apps/desktop, apps/phone-pwa, firmware/esp32, firmware/simulator.
- Port schema with additive, reversible migrations from both legacy DBs. Back up first.
- Reach Windows v0.6.0 parity on both OSes (voice/circle on Mac deferred to Sprint 2).
- CI matrix: windows-latest (NSIS+MSI, x64+arm64), macos-latest (DMG universal).
- Exit: same test-suite green on both OSes; both installers complete
  save -> search -> checkpoint -> focus offline.
 
PHASES 2-4 - Sprints 1-3 in Section 7, one worktree each:
  codex/s1-trustworthy-memory, codex/s2-continuity, codex/s3-endpoints.
 
RULES
- Add or update an acceptance test before each feature. Never weaken a test to pass.
- No new dependency until std lib, platform APIs and existing code are checked.
- Never change OAuth scopes, retention, telemetry, network calls, autostart or
  capture behaviour without a dedicated privacy section in the PR.
- No background screen/audio capture. No terminal scraping. No keystroke injection.
- Secrets go to Credential Manager / Keychain only.
- Every PR: user outcome, files changed, schema/API change, privacy impact,
  tests run, screenshots for UI on BOTH OSes, explicit deferrals.
- Conventional Commits; no mixed refactor+feature PRs.
- The website, Desk, Android and iPhone share one design language
  (design/README.md). A redesign of one carries to the others.
- Stop and report if the code contradicts this document or a claimed capability
  cannot be found in the repository.
 
OUT OF SCOPE (do not start even if asked by a sub-task):
  general computer control, drawing on screen, health nagging, always-on recording,
  autonomous email, emotion recognition, robot navigation, servos, wearable capture,
  marketplace, team features.

## Coordinating the Windows and Mac chats

Use the [public engineering brief](docs/pip-handover.md) for current scope and phase gates. The [earlier product plan](docs/product-plan.md) and [desktop acceptance record](docs/acceptance.md) describe the legacy builds. Record observed differences in the [repository audit](docs/repo-audit.md).

- Before moving a platform branch, fetch both branches and establish that its owner has pushed the intended work or confirmed a clean handoff. Preserve each pre-alignment tip under its named legacy reference. Keep the historical release tags intact.
- Use `main` for reviewed integration. For Sprint 0 the Windows chat owns shared Rust and React changes. The Mac chat owns native Mac integration, packaging and validation on the same revision. Put the first expected input and output on the shared PR before implementing them.
- `main` is the sole long-lived base. Both chats work on `codex/s0-unify` while PR #6 is open. Future milestone worktrees from the handover are temporary and shared across both platforms. Retired platform and prototype branches are kept as `old/` tags at their original commits. Keep the two `legacy/` baseline branches for migration tests. Start each session by fetching and fast-forwarding the shared branch. Preserve local edits before integrating and push normally so Git can reject a stale update.
- Follow the owner's current [phone capture and laptop memory decision](docs/pip-handover.md#send-a-memory-to-pip). Keep the released desktop import and recovery paths usable. The target user flow sends the original attachment or reel URL to Pip from the share sheet or the Pip chat over the same Wi-Fi. Cloud relays are opt-in. Classification runs on the paired laptop and capture needs zero project or reason fields.
- Use separate worktrees for concurrent edits. Start each feature with an acceptance test. Exercise the same workflow on both platforms, compare screenshots, fix differences and record the commit, checks, deferrals and next owner. Keep private logs, captures and credentials on their originating machine.

## Coding guidelines

These guidelines are reproduced from [Multica's Karpathy-inspired CLAUDE.md](https://github.com/multica-ai/andrej-karpathy-skills/blob/2c606141936f1eeef17fa3043a72095b4765b9c2/CLAUDE.md) (MIT). Where they differ, the project rules above take precedence.

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

### 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

### 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

### 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.
