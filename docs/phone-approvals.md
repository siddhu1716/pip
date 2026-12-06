# Answer Claude Code from your phone

Claude Code stops and waits whenever it needs permission to run a command or change a file. With this option on, Pip shows that request on your paired phone. You can allow or deny it without returning to the laptop. The option is off by default and covers Claude Code only.

## How it works

1. In Pip Desk, open **Commands and sessions**, enable **Claude Code**, open **Live provider events** and turn on **Answer permission prompts from my phone**. Pip also turns on Claude Code's live status, whose events withdraw requests, and adds one more hook to `~/.claude/settings.json`. Turning the option off removes that hook and clears any request still waiting. Turning off Claude Code or its live status also turns this option off.
2. When Claude Code is about to ask, Pip's hook checks whether a paired phone has shown Pip in the last 10 seconds. If no phone has, the hook returns at once and Claude Code asks in the terminal as usual.
3. Otherwise the request appears on the phone with the project, the tool and a one-line detail, such as the command or file. The terminal shows **Asking your phone through Pip** while it waits.
4. Read-only tools (Read, Glob, Grep and LS) need one tap. Every other tool, including web and MCP tools, needs **Allow** followed by **Confirm**. There's no "always allow".
5. Claude Code continues as soon as you answer. A denial tells Claude **Denied from Pip on your phone.** and leaves the session running. With no answer after 90 seconds, Claude Code asks in the terminal.
6. A new prompt, a finished turn or the end of the session withdraws the request from the phone.

Claude Code needs the answer for `AskUserQuestion` and `ExitPlanMode` in its own dialog, so Pip leaves those prompts to the terminal. Phones see requests only while Pip is open on screen. Pip has no push service, so a locked phone never holds up Claude Code.

## Contract

### Hook entry

Pip installs this entry under `hooks.PermissionRequest` in the Claude Code user settings. Exec form runs Pip's bundled Python without a shell. `onFailure: "continue"` means a missing or failed hook never denies a request.

```json
{
  "hooks": [
    {
      "type": "command",
      "command": "<Pip Desk>\\providers\\python.exe",
      "args": ["-I", "<Pip Desk>\\providers\\session_hooks.py", "--approve", "claude", "<Desk profile>"],
      "timeout": 100,
      "onFailure": "continue",
      "statusMessage": "Asking your phone through Pip"
    }
  ]
}
```

### Hook output

| Outcome | Standard output | Exit code |
| --- | --- | --- |
| Allowed on the phone | `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}` | 0 |
| Denied on the phone | `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"deny","message":"Denied from Pip on your phone.","interrupt":false}}}` | 0 |
| No phone watching, no answer within 90 seconds, request withdrawn, option off or any error | nothing | 0 |

### Phone requests

Both routes use the paired HTTPS connection with the phone's own token, like capture and search. The laptop lists the feature `approve` to phones paired from this version on. A phone paired earlier finds the feature by calling the list route: a 404 means that laptop doesn't offer it.

`POST /v1/approvals` with an empty body lists the waiting requests. While the option is on, each call also records that a phone is watching.

```json
{
  "enabled": true,
  "now": 1767225600,
  "approvals": [
    {
      "id": "3sXvYbP0VQ6nH1m9cW2aKe8u",
      "project": "pip",
      "title": "Fix the pairing test",
      "tool": "Bash",
      "detail": "cargo test -p pip-link",
      "risk": "high",
      "expires": 1767225690
    }
  ]
}
```

`title` is empty when Pip hasn't seen the session yet. Phones count down with `expires - now`, so the phone clock doesn't matter. With the option off, the laptop answers `{"enabled": false, "now": …, "approvals": []}`. The phone then stops asking until Pip is next opened.

`POST /v1/approve` with `{"id": "3sXvYbP0VQ6nH1m9cW2aKe8u", "allow": true}` answers one request.

| Result | Status | Body |
| --- | --- | --- |
| Answer recorded | 200 | `{"answered": true}` |
| Already answered, withdrawn or expired | 410 | `{"error": "This request was already answered or has expired."}` |
| Missing `id` or `allow` | 400 | `{"error": "Invalid request. Check the item and try again."}` |
| No token or a removed phone | 401 | `{"error": "Please pair this device."}` |

The first answer wins. Another phone answering the same request receives 410.

## Privacy and security

- **New data:** while a request waits, the Desk's local session index (`coding-sessions.sqlite3`) holds the project folder name, tool name and a detail of up to 300 characters: the command, file path, URL, search or pattern. Pip deletes the request as soon as it is answered, withdrawn or expired, with SQLite's secure delete on. Pip stores no prompts, conversation text or tool output.
- **Network:** no new listener and no new destination. The hook talks to the Desk through the local index in your account. Requests and answers travel only over the existing pinned HTTPS link on your local network, to phones you paired.
- **Who can answer:** only a phone you paired, using its own token. Requests from unpaired devices, removed phones and browsers are refused. Other accounts on the laptop can't read the Desk profile. A program already running in your own account could change Claude Code's settings directly, so Pip doesn't try to defend against it.
- **On the phone:** the card shows the detail while the request waits. Pip keeps no copy after you answer or the request expires, and doesn't add it to the chat history.
- **Failure:** every failure leads to the normal terminal prompt. Pip never approves on its own and never denies a request you didn't deny.
- **Telemetry:** none.

## Not yet

- Copilot CLI and Codex approvals.
- Answering while the phone is locked. That needs a push service, which conflicts with local-first.
- Answering from the Desk window or the dock. The dock will reuse these routes.
- Bluetooth or remote access when the phone isn't on the laptop's network.
