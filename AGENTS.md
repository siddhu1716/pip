# Coordinating Pip on Windows and Apple

Pip helps someone save something worth returning to, remember the next step on a project, and spend a focus session on it. Use the product summary linked from the README for direction. Use the platform source and acceptance results for claims about what works today.

## Platform ownership

- The Windows chat works on `codex/windows`. It owns Sprout on Windows, desktop actions, local inference, Windows tests, and the Windows side of pairing.
- The MacBook chat works on `codex/macos-ios`. It owns `macos/`, `mobile/ios/`, Apple builds, and Apple device checks.
- Both tracks use `main` as the integration branch. Changes to a pairing request, focus behavior across devices, exported memory, or checkpoint fields affect both tracks. Give that change one owner and share one concrete input and expected result for both clients.

## Keeping the two chats aligned

1. At the start of a feature, run `git status --short --branch` and `git fetch origin`. Read the other track's new commits with `git log --oneline HEAD..origin/codex/macos-ios` on Windows or `git log --oneline HEAD..origin/codex/windows` on Mac. Use `git diff --name-status HEAD...origin/<other-branch>` to see which files overlap.
2. Before changing shared behavior, put the intended user-visible result, example data and compatibility expectations in the shared feature issue or PR when available. If the other track already owns it, implement the platform side against that example.
3. At a handoff, record the branch and commit, what a user can now do, the checks that passed, any checks that still need a real device or account, and the next action for the other platform. The commit body or PR description is enough. Keep private session logs and credentials on their originating computer.
4. Integrate a tested shared change through its feature PR to `main`. Both branches can then take that change into their own work. Fetching is sufficient to read progress between milestones. Preserve in-progress edits when updating a checkout.
