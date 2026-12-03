"""Installed native Desk checks with distinct local provider stores."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
from contextlib import closing
import uuid


def provider_stores(work):
    projects = [work / "Lamp", work / "Pip"]
    [p.mkdir(exist_ok=True) for p in projects]
    stores = work / "provider-fixtures"
    stores.mkdir()
    copilot = stores / "copilot"
    claude = stores / "claude"
    codex = stores / "codex"
    editor = stores / "roaming"
    ident = str(uuid.uuid4())
    claude_id = str(uuid.uuid4())
    directory = copilot / "session-state" / ident
    directory.mkdir(parents=True)
    (directory / "workspace.yaml").write_text(
        "name: Shared fix\ncwd: " + str(projects[1]) + "\n"
    )
    (directory / "events.jsonl").write_text(
        json.dumps(
            {"type": "permission.requested", "timestamp": "2026-12-03T10:00:00Z"}
        )
        + "\n"
    )
    folder = claude / "projects" / "sample"
    folder.mkdir(parents=True)
    common = {
        "cwd": str(projects[0]),
        "sessionId": claude_id,
        "timestamp": "2026-12-03T09:00:00Z",
    }
    records = [
        dict(
            common,
            type="user",
            message={"role": "user", "content": "synthetic permission test"},
        ),
        dict(common, type="custom-title", customTitle="Lamp check"),
        dict(
            common,
            type="assistant",
            message={"role": "assistant", "content": [], "stop_reason": "end_turn"},
        ),
    ]
    (folder / (claude_id + ".jsonl")).write_text(
        "".join(json.dumps(r) + "\n" for r in records)
    )
    codex.mkdir()
    (codex / "session_index.jsonl").write_text(
        json.dumps(
            {
                "id": str(uuid.uuid4()),
                "thread_name": "Codex history fixture",
                "updated_at": "2026-12-02T10:00:00Z",
            }
        )
        + "\n"
    )
    vs = editor / "Code/User/workspaceStorage" / "sample"
    vs.mkdir(parents=True)
    separate = str(uuid.uuid4())
    with closing(sqlite3.connect(vs / "state.vscdb")) as db, db:
        db.execute("CREATE TABLE ItemTable(key,value)")
        db.execute(
            "INSERT INTO ItemTable VALUES(?,?)",
            (
                "chat.ChatSessionStore.index",
                json.dumps(
                    {
                        "version": 1,
                        "entries": {
                            "copilotcli:/" + ident: {
                                "sessionId": ident,
                                "title": "Shared fix",
                                "isExternal": True,
                                "workingDirectory": projects[1].as_uri(),
                                "lastMessageDate": 1000,
                            },
                            separate: {
                                "sessionId": separate,
                                "title": "Editor history fixture",
                                "workingDirectory": projects[0].as_uri(),
                                "timing": {"lastRequestEnded": 1000},
                            },
                        },
                    }
                ),
            ),
        )
    return {
        "COPILOT_HOME": str(copilot),
        "CLAUDE_CONFIG_DIR": str(claude),
        "CODEX_HOME": str(codex),
        "APPDATA": str(editor),
        # Exercise the saved Codex index without discovering a host user's CLI.
        # The app-server pagination contract is covered by the provider tests.
        "PATH": os.pathsep.join(
            [
                os.environ["SystemRoot"],
                os.path.join(os.environ["SystemRoot"], "System32"),
            ]
        ),
    }


def exercise(executable, work, picker_folder, evidence):
    from windows import launch, press_button, control, fill, visible_text, wait_for

    env = provider_stores(work)

    def check(enabled):
        with launch(
            executable, work / "commands-webview", picker_folder, extra_env=env
        ) as (desk, _, _):
            press_button(desk, "Commands and sessions")
            if not enabled:
                for name in (
                    "Claude Code",
                    "Copilot CLI",
                    "Copilot in VS Code",
                    "Codex",
                ):
                    box = control(desk, name, "CheckBox")
                    wait_for(
                        lambda: box.is_enabled(), name + " control enabled", timeout=90
                    )
                    box.iface_toggle.Toggle()
                    wait_for(
                        lambda: box.get_toggle_state() == 1,
                        name + " opted in",
                        timeout=90,
                    )
            visible_text(desk, "Editor history fixture", timeout=90)
            visible_text(desk, "Lamp check", timeout=90)
            visible_text(desk, "Codex history fixture", timeout=90)
            visible_text(desk, "Shared fix", timeout=90)
            visible_text(desk, "Turn finished", timeout=90)
            field = control(desk, "Ask Pip", "Edit")
            fill(field, "Which of my coding sessions need me?")
            press_button(desk, "Ask")
            visible_text(desk, "Shared fix · Needs your input", timeout=45)
            if (
                len(
                    [
                        w
                        for w in desk.descendants(control_type="Button")
                        if w.element_info.name == "Open session"
                    ]
                )
                != 1
            ):
                raise AssertionError(
                    "Expected exactly one matching Copilot session across CLI and editor"
                )
            if enabled:
                for i in range(196):
                    folder = (
                        Path(env["COPILOT_HOME"]) / "session-state" / str(uuid.uuid4())
                    )
                    folder.mkdir()
                    (folder / "workspace.yaml").write_text(
                        f"name: Cached session {i}\n"
                    )
                press_button(desk, "Show all and refresh")
                port = (work / "commands-webview.qa-port").read_text()
                subprocess.run(
                    [
                        "node",
                        Path(__file__).with_name("windows_session_performance.mjs"),
                        port,
                        evidence / "windows-session-performance.json",
                    ],
                    check=True,
                    timeout=180,
                )
                if os.environ.get("PIP_QA_EDITOR"):
                    from windows_spoken_launch import exercise as spoken_launch

                    spoken_launch(port, work, evidence)

    check(False)
    check(True)
    (evidence / "windows-coding-sessions.json").write_text(
        json.dumps(
            {
                "provider_data": "synthetic local stores",
                "installed": True,
                "restart": True,
                "deduplicated_attention_results": 1,
                "needs_input_verified": True,
            }
        )
    )
