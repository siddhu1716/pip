import json
from contextlib import closing
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import reader

ID = "aba214c1-f9c2-4c8f-bdea-f48a4316f601"


class Discovery(unittest.TestCase):
    def test_whisper_repetitions_preserve_the_app_name_and_distinct_instructions(self):
        from command_stt import clean_command

        self.assertEqual(clean_command("Open V S Code."), "Open VS Code.")
        self.assertEqual(
            clean_command("Open V. S. Code. Open V. S. Code."), "open vs code"
        )
        self.assertEqual(clean_command("Do not open V S Code."), "Do not open VS Code.")

        for name in ("Calculator", "Notepad++", "Paint.NET", "My Workbench"):
            phrase = "Open the " + name
            self.assertEqual(clean_command(f"{phrase}. {phrase}. Open the"), phrase)
        for text in (
            "Do not open Calculator. Do not open Calculator.",
            "Open Notepad++. Open Notepad.",
            "Open Calculator then open Downloads.",
            "Open Calculator. Open Cal",
            "How do I open Calculator?",
        ):
            self.assertEqual(clean_command(text), text)

    def test_copilot_event_evidence_and_private_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / ID
            directory.mkdir()
            (directory / "workspace.yaml").write_text("cwd: C:/work/Pip\nname: Build\n")
            events = directory / "events.jsonl"
            for event, expected in [
                ("permission.requested", "needsInput"),
                ("assistant.turn_end", "turnFinished"),
                ("session.task_complete", "taskComplete"),
                ("assistant.turn_end", "taskComplete"),
                ("abort", "interrupted"),
            ]:
                with events.open("a") as f:
                    f.write(
                        json.dumps(
                            {
                                "type": event,
                                "timestamp": "2026-01-01T00:00:00Z",
                                "data": {"content": "private text"},
                            }
                        )
                        + "\n"
                    )
                rows = reader.copilot(Path(tmp), {})[0]
                self.assertEqual(rows[0]["status"], expected)
                self.assertNotIn("private text", json.dumps(rows))

    def test_editor_session_created_outside_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "workspaceStorage" / "sample"
            ws.mkdir(parents=True)
            (ws / "workspace.json").write_text('{"folder":"file:///C:/work/Pip"}')
            with closing(sqlite3.connect(ws / "state.vscdb")) as db, db:
                db.execute("CREATE TABLE ItemTable(key,value)")
                db.execute(
                    "INSERT INTO ItemTable VALUES(?,?)",
                    (
                        "chat.ChatSessionStore.index",
                        json.dumps(
                            {
                                "version": 1,
                                "entries": {
                                    ID: {
                                        "sessionId": ID,
                                        "title": "Editor session",
                                        "timing": {"lastRequestEnded": 2000},
                                        "lastMessageDate": 2000,
                                    },
                                    "copilotcli:/" + ID: {
                                        "sessionId": ID,
                                        "title": "External session",
                                        "isExternal": True,
                                    },
                                    "copilotcli://other/" + ID: {
                                        "sessionId": ID,
                                        "title": "Remote address",
                                        "isExternal": True,
                                    },
                                    "agent-host-copilotcli:/" + ID: {
                                        "title": "Editor Copilot harness",
                                        "isExternal": True,
                                    },
                                    "agent-host-copilotcli:/untitled-" + ID: {
                                        "title": "Unsent editor draft",
                                        "sessionId": ID,
                                    },
                                },
                            }
                        ),
                    ),
                )
            rows, _ = reader.editor(Path(tmp))
            self.assertEqual(
                [(r["title"], r.get("editor_scheme")) for r in rows],
                [("Editor session", None), ("External session", "copilotcli"),
                 ("Editor Copilot harness", "agent-host-copilotcli")],
            )
            self.assertEqual(
                (rows[0]["source"], rows[0]["id"], rows[0]["status"]),
                ("vsCode", ID, "turnFinished"),
            )

    def test_codex_runtime_evidence(self):
        self.assertEqual(
            reader.codex_status(
                {"type": "active", "activeFlags": ["waitingOnApproval"]}
            ),
            "needsInput",
        )
        self.assertEqual(reader.codex_status({"type": "notLoaded"}), "unknown")
        self.assertEqual(reader.codex_status({"type": "idle"}), "idle")


def status_file(folder, pid, status, at_ms, ident=ID, start="1"):
    record = dict(pid=pid, procStart=start, sessionId=ident, cwd="C:/work/Pip", status=status,
                  statusUpdatedAt=at_ms, waitingFor="permission" if status == "waiting" else None)
    (folder / f"{pid}.json").write_text(json.dumps(record))


class ClaudeStatusFiles(unittest.TestCase):
    """Claude Code writes ~/.claude/sessions/<pid>.json itself. A killed session leaves its file behind."""

    def test_a_running_session_reports_waiting_even_when_no_hook_fired(self):
        with tempfile.TemporaryDirectory() as tmp:
            status_file(Path(tmp), 4242, "waiting", 1_800_000_100_000)
            live = reader.claude_live(Path(tmp), alive=lambda pid, start: True)
            self.assertEqual(reader.settle("working", 1_800_000_000, live[ID]), ("needsInput", 1_800_000_100))
            status_file(Path(tmp), 4242, "busy", 1_800_000_200_000)
            live = reader.claude_live(Path(tmp), alive=lambda pid, start: True)
            self.assertEqual(reader.settle("turnFinished", 1_800_000_000, live[ID]), ("working", 1_800_000_200))

    def test_a_turn_whose_process_ended_is_interrupted_not_working(self):
        with tempfile.TemporaryDirectory() as tmp:
            status_file(Path(tmp), 4242, "busy", 1_800_000_000_000)
            live = reader.claude_live(Path(tmp), alive=lambda pid, start: False)
            self.assertEqual(reader.settle("working", 1_800_000_050, live[ID]), ("interrupted", 1_800_000_050))
            self.assertEqual(reader.settle("needsInput", 1_800_000_050, live[ID]), ("interrupted", 1_800_000_050))
            # A finished turn stays finished, and a session without a status file keeps its transcript status.
            self.assertEqual(reader.settle("turnFinished", 1_800_000_050, live[ID]), ("turnFinished", 1_800_000_050))
            self.assertEqual(reader.settle("working", 1_800_000_050, None), ("working", 1_800_000_050))

    def test_a_running_file_wins_over_one_a_resumed_session_left_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            status_file(Path(tmp), 100, "busy", 1_800_000_900_000)
            status_file(Path(tmp), 200, "idle", 1_800_000_100_000)
            live = reader.claude_live(Path(tmp), alive=lambda pid, start: pid == 200)
            self.assertEqual(live[ID], ("idle", 1_800_000_100, True))

    def test_unreadable_and_foreign_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "1.json").write_text("{not json")
            (folder / "2.json").write_text(json.dumps({"pid": 2, "sessionId": "not-a-session", "status": "busy"}))
            (folder / "3.json").write_text(json.dumps({"pid": True, "sessionId": ID, "status": "busy"}))
            (folder / "4.json").write_text(json.dumps(["a list"]))
            (folder / "5.json").write_text(json.dumps({"pid": 5, "sessionId": ID, "status": "busy", "cwd": "x" * 70000}))
            self.assertEqual(reader.claude_live(folder, alive=lambda pid, start: True), {})
            self.assertEqual(reader.claude_live(folder / "missing"), {})

    def test_a_cached_session_is_marked_interrupted_once_its_process_ends(self):
        with tempfile.TemporaryDirectory() as tmp:
            claude = Path(tmp)
            transcript = claude / "projects" / "C--work-Pip" / f"{ID}.jsonl"
            transcript.parent.mkdir(parents=True)
            transcript.write_text("{}\n")
            meta = transcript.stat()
            cached = dict(reader.row("claude", ID, "Fix the hinge test", "C:/work/Pip", "working", 1_800_000_000),
                          signature=f"{meta.st_mtime_ns}/{meta.st_size}", evidence=["working", 1_800_000_000])
            (claude / "sessions").mkdir()
            status_file(claude / "sessions", 4242, "busy", 1_799_999_000_000)
            # Nothing in the transcript changed, so the warm path runs without the Claude SDK.
            running = reader.claude_live(claude / "sessions", alive=lambda pid, start: True)
            rows, _ = reader.claude(claude / "projects", {ID: cached}, live=running)
            self.assertEqual(rows[0]["status"], "working")
            ended = reader.claude_live(claude / "sessions", alive=lambda pid, start: False)
            rows, _ = reader.claude(claude / "projects", {ID: rows[0]}, live=ended)
            self.assertEqual((rows[0]["status"], rows[0]["at"]), ("interrupted", 1_800_000_000))
            # The transcript's own status is kept, so a resumed session is read afresh.
            self.assertEqual(rows[0]["evidence"], ["working", 1_800_000_000])

    @unittest.skipUnless(os.name == "nt", "Windows process times")
    def test_a_process_counts_as_running_only_while_it_runs_and_is_the_same_process(self):
        self.assertTrue(reader.process_alive(os.getpid()))
        # A recycled process ID belongs to a process that started at another time.
        self.assertFalse(reader.process_alive(os.getpid(), 1))
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.assertFalse(reader.process_alive(child.pid))


# A stand-in for `codex app-server`. Like older Codex releases, it rejects the parameters newer ones accept.
FAKE_CODEX = r'''
import json, sys
log = open(sys.argv[1], "a")
for line in sys.stdin:
    message = json.loads(line)
    method, ident, params = message.get("method"), message.get("id"), message.get("params")
    log.write(method + "\n"); log.flush()
    if ident is None:
        continue
    if method == "initialize":
        result = {}
    elif method == "thread/list":
        data = [] if params.get("archived") else [{"id": "aba214c1-f9c2-4c8f-bdea-f48a4316f601", "name": "Add retry",
                 "cwd": "C:/work/pip-link", "status": {"type": "idle"}, "updatedAt": 1800000000}]
        result = {"data": data, "nextCursor": None}
    elif method == "account/rateLimits/read" and params:
        print(json.dumps({"id": ident, "error": {"code": -32602, "message": "unknown field"}}), flush=True)
        continue
    elif method == "account/rateLimits/read":
        result = {"rateLimits": {"primary": {"usedPercent": 82, "windowDurationMins": 300, "resetsAt": 1800003600}}}
    print(json.dumps({"id": ident, "result": result}), flush=True)
'''


class CodexLimits(unittest.TestCase):
    def test_limits_name_their_window_and_when_they_reset(self):
        result = {"rateLimits": {
            "primary": {"usedPercent": 82.4, "windowDurationMins": 300, "resetsAt": 1800000000},
            "secondary": {"usedPercent": 31, "windowDurationMins": 10080, "resetsAt": 1800400000},
        }}
        self.assertEqual(reader.codex_limits(result), [
            {"label": "5-hour", "used_percent": 82.4, "resets_at": 1800000000, "window_minutes": 300},
            {"label": "Weekly", "used_percent": 31, "resets_at": 1800400000, "window_minutes": 10080},
        ])
        # Codex's own entry wins over the general one. A window without a reset time still counts.
        both = {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 5, "windowDurationMins": 2880}}}, **result}
        self.assertEqual(reader.codex_limits(both),
                         [{"label": "2-day", "used_percent": 5, "resets_at": 0, "window_minutes": 2880}])
        for unusable in ({}, {"rateLimits": None}, {"rateLimits": {"primary": {"usedPercent": "lots"}}},
                         {"rateLimits": {"primary": {"usedPercent": float("nan")}}},
                         {"rateLimits": {"primary": {"usedPercent": True}}}):
            self.assertEqual(reader.codex_limits(unusable), [])

    def test_the_codex_runtime_reports_limits_only_when_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "methods.txt"
            command = [sys.executable, "-c", FAKE_CODEX, str(log)]
            found = []
            rows = reader.codex_pages(command, on_limits=found.append)
            self.assertEqual([(r["title"], r["status"]) for r in rows], [("Add retry", "idle")])
            self.assertEqual(found, [[{"label": "5-hour", "used_percent": 82, "resets_at": 1800003600, "window_minutes": 300}]])
            log.unlink()
            rows = reader.codex_pages(command)
            self.assertEqual(len(rows), 1)
            self.assertNotIn("account/rateLimits/read", log.read_text())
