"""Installed native Desk checks with distinct local provider stores."""

import json
import os
from pathlib import Path
import sqlite3
import time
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

    def check(enabled, accounting_job=None):
        # WebView2 can keep its browser process alive briefly after the host exits.
        # A fresh WebView profile gives this host its own debugging port and job;
        # both launches still use the same native Pip index and provider settings.
        profile = work / ("commands-restarted" if enabled else "commands-first")
        with launch(
            executable,
            profile,
            picker_folder,
            extra_env=env,
            accounting_job=accounting_job,
        ) as (desk, pid, _):
            press_button(desk, "Assistant options")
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
            field = control(desk, "Ask Pip", "Edit")
            fill(field, "show my sessions")
            press_button(desk, "Ask")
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
            # Prove that each answer replaces the previous provider's result.
            # The optional inference route is off in this clean profile.
            for question, answer in [
                ("Did Codex ask me to confirm anything?", "No matching recorded sessions."),
                ("Do any of my coding agents need a decision?", "Shared fix · Needs your input"),
                ("Which Claude agents have a question for me?", "No matching recorded sessions."),
                ("Which Copilot in VS Code sessions need me?", "Shared fix · Needs your input"),
                ("Did Claude ask me to confirm anything?", "No matching recorded sessions."),
                ("Does an assistant need me to choose between alternatives?", "Shared fix · Needs your input"),
            ]:
                fill(field, question)
                press_button(desk, "Ask")
                visible_text(desk, answer, timeout=10)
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
                measure_session_form(desk, evidence)
                if os.environ.get("PIP_QA_EDITOR"):
                    measure_tracking_idle(accounting_job, pid, evidence)

    check(False)
    import win32job

    job = (
        win32job.CreateJobObject(None, "pip-desk-accounting-" + str(uuid.uuid4()))
        if os.environ.get("PIP_QA_EDITOR")
        else None
    )
    try:
        check(True, job)
    finally:
        if job is not None:
            job.Close()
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


def measure_session_form(desk, evidence):
    from pywinauto.uia_defines import IUIA
    from windows import control, fill, wait_for
    import statistics

    uia = IUIA().iuia
    root = desk.element_info.element

    def named(label):
        return uia.CreatePropertyCondition(30005, label)

    # This last fixture is created only after the Desk restarts. Count all rows
    # before timing to verify that discovery and the cross-surface merge finished.
    wait_for(
        lambda: root.FindFirst(4, named("Cached session 195")),
        "200 indexed fixtures",
        timeout=90,
    )
    assert root.FindAll(4, named("Open session")).Length == 200
    field = control(desk, "Ask Pip", "Edit")
    ask = control(desk, "Ask", "Button")
    feedback = root.FindFirst(4, uia.CreatePropertyCondition(30003, 50017))  # StatusBar
    if not feedback:
        raise AssertionError("The installed command form has no status feedback")

    def submit(query, expected):
        fill(field, query)
        result = named(expected)
        assert not feedback.FindFirst(4, result), "Timing requires a change of result"
        start = time.perf_counter()
        ask.iface_invoke.Invoke()
        while not feedback.FindFirst(4, result):
            if time.perf_counter() - start > 10:
                raise AssertionError(f"Missing result for {query}")
            time.sleep(0.005)
        return (time.perf_counter() - start) * 1000

    def describe(values):
        return {
            "n": len(values),
            "median_ms": round(statistics.median(values), 2),
            "p95_ms": round(sorted(values)[(len(values) * 95 + 99) // 100 - 1], 2),
        }

    all_rows, attention = [], []
    for _ in range(25):
        all_rows.append(submit("show my sessions", "200 matching sessions."))
        attention.append(
            submit("which sessions need me?", "Shared fix · Needs your input")
        )
    assert root.FindAll(4, named("Open session")).Length == 1
    result = {
        "sessions": 200,
        "show_all": describe(all_rows),
        "needs_input": describe(attention),
        "method": "Installed native Ask button dispatch to changed accessible command result",
    }
    (evidence / "windows-session-performance.json").write_text(
        json.dumps(result, indent=2)
    )
    print("Installed session form", result, flush=True)
    if max(result[key]["p95_ms"] for key in ("show_all", "needs_input")) >= 500:
        raise AssertionError("Installed session queries reached 500 ms p95")


def measure_tracking_idle(job, pid, evidence):
    import win32api
    import win32job
    from win32com.client import GetObject

    rows = [
        (int(p.ProcessId), int(p.ParentProcessId), p.Name.lower())
        for p in GetObject("winmgmts:").ExecQuery(
            "SELECT ProcessId,ParentProcessId,Name FROM Win32_Process"
        )
    ]
    owned = {pid}
    while True:
        children = {p for p, parent, _ in rows if parent in owned}
        if children <= owned:
            break
        owned.update(children)
    webviews = [p for p, _, name in rows if p in owned and name == "msedgewebview2.exe"]
    if not webviews:
        raise AssertionError("No WebView2 process joined the Desk")
    for p in webviews:
        handle = win32api.OpenProcess(0x1000, False, p)
        try:
            if not win32job.IsProcessInJob(handle, job):
                raise AssertionError(
                    "An installed WebView process is outside the accounting job"
                )
        finally:
            handle.Close()

    def accounting():
        value = win32job.QueryInformationJobObject(
            job, win32job.JobObjectBasicAccountingInformation
        )
        return value["TotalKernelTime"] + value["TotalUserTime"], value[
            "TotalProcesses"
        ]

    initial, count = accounting()
    started = time.perf_counter()
    time.sleep(65)
    ticks, final_count = accounting()
    elapsed = time.perf_counter() - started
    result = {
        "seconds": round(elapsed, 2),
        "percent_of_one_core": (ticks - initial) / 1e7 / elapsed * 100,
        "new_processes": final_count - count,
        "providers_enabled": 4,
        "indexed_sessions": 200,
        "scope": "Windows job CPU includes Desk, WebView2 and short-lived discovery descendants",
    }
    (evidence / "windows-session-idle.json").write_text(json.dumps(result, indent=2))
    print("Installed tracker idle CPU", result, flush=True)
    if result["percent_of_one_core"] >= 2:
        raise AssertionError("Idle session tracking used at least 2% of one core")
