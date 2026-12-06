from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import reader
import session_hooks


class Lifecycle(unittest.TestCase):
    def test_claude_sdk_finds_external_session_without_copying_prompt(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}),
        ):
            cwd = str(Path(tmp) / "project")
            ident = str(uuid4())
            folder = Path(tmp) / "projects" / "external"
            folder.mkdir(parents=True)
            records = [
                {
                    "type": "user",
                    "cwd": cwd,
                    "sessionId": ident,
                    "timestamp": "2026-01-01T12:00:00Z",
                    "message": {"role": "user", "content": "private fixture phrase"},
                },
                {
                    "type": "assistant",
                    "cwd": cwd,
                    "sessionId": ident,
                    "timestamp": "2026-01-01T12:00:01Z",
                    "message": {
                        "role": "assistant",
                        "stop_reason": "end_turn",
                        "content": [],
                    },
                },
            ]
            (folder / (ident + ".jsonl")).write_text(
                "".join(json.dumps(r) + "\n" for r in records)
            )
            rows, _ = reader.discover("claude", {})
            self.assertEqual(
                [(r["id"], r["status"]) for r in rows], [(ident, "turnFinished")]
            )
            self.assertNotIn("private fixture phrase", json.dumps(rows))

    def test_codex_pages_both_live_and_archived_without_resuming(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / "server.py"
            helper.write_text("""import sys,json
for line in sys.stdin:
 r=json.loads(line)
 if "id" not in r:continue
 m=r["method"]
 if m=="initialize":result={}
 elif m=="thread/list":
  p=r["params"]; n=(2 if p["archived"] else 0)+(1 if p["cursor"] else 0)
  session={"id":"00000000-0000-4000-8000-%012d"%n,"name":"Test","cwd":"C:/one" if n<2 else "C:/two","preview":"private fixture","status":{"type":"active","activeFlags":["waitingOnApproval"]} if n==0 else {"type":"idle"},"updatedAt":1728000000}
  result={"data":[session],"nextCursor":None if p["cursor"] else "next"}
 else:raise ValueError(m)
 print(json.dumps({"id":r["id"],"result":result}),flush=True)
""")
            rows = reader.codex_pages([sys.executable, "-I", str(helper)])
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0]["status"], "needsInput")
            self.assertNotIn("private fixture", json.dumps(rows))

    def test_claude_hooks_run_without_a_shell_and_never_block(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}),
        ):
            profile = Path(tmp) / "Pip Desk profile"
            script = str(Path(session_hooks.__file__).resolve())
            theirs = {"hooks": [{"type": "command", "command": "notify-me"}]}
            # Shell form, as installed by earlier versions of Pip Desk.
            older = {
                "hooks": [
                    {
                        "type": "command",
                        "command": f"'C:/Program Files/Pip Desk/providers/python.exe' -I '{script.replace(os.sep, '/')}' --event claude 'C:/old' PermissionRequest",
                        "timeout": 3,
                    }
                ]
            }
            settings = Path(tmp) / "settings.json"
            settings.write_text(
                json.dumps({"hooks": {"PermissionRequest": [theirs, older]}})
            )

            session_hooks.configuration("claude", profile, True)
            hooks = json.loads(settings.read_text())["hooks"]
            self.assertEqual(set(hooks), set(session_hooks.CLAUDE))
            self.assertEqual(hooks["PermissionRequest"][0], theirs)
            for event, groups in hooks.items():
                ours = [g for g in groups if g != theirs]
                self.assertEqual(len(ours), 1, event)
                entry = ours[0]["hooks"][0]
                self.assertEqual(entry["command"], sys.executable)
                self.assertEqual(
                    entry["args"],
                    ["-I", script, "--event", "claude", str(profile), event],
                )
                self.assertEqual(entry["onFailure"], "continue")

            session_hooks.configuration("claude", profile, False)
            self.assertEqual(
                json.loads(settings.read_text())["hooks"],
                {"PermissionRequest": [theirs]},
            )

    def test_permission_hook_persists_only_metadata_and_honors_revocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ident = str(uuid4())
            with closing(sqlite3.connect(root / "coding-sessions.sqlite3")) as db, db:
                db.executescript(
                    "CREATE TABLE sources(name PRIMARY KEY);CREATE TABLE hook_sources(name PRIMARY KEY);"
                    "CREATE TABLE observations(source,id);CREATE TABLE live_events(source,id,status,at,PRIMARY KEY(source,id));"
                    "INSERT INTO sources VALUES('claude');INSERT INTO hook_sources VALUES('claude');"
                )
            payload = {"session_id": ident, "tool_input": {"text": "sensitive fixture"}}
            session_hooks.observe("claude", root, "PermissionRequest", payload)
            with closing(sqlite3.connect(root / "coding-sessions.sqlite3")) as db, db:
                self.assertEqual(
                    db.execute("SELECT id,status FROM live_events").fetchall(),
                    [(ident, "needsInput")],
                )
                db.execute("DELETE FROM hook_sources")
            session_hooks.observe("claude", root, "Stop", payload)
            with closing(sqlite3.connect(root / "coding-sessions.sqlite3")) as db:
                self.assertEqual(
                    db.execute("SELECT status FROM live_events").fetchone(),
                    ("needsInput",),
                )
            self.assertNotIn(
                b"sensitive fixture", (root / "coding-sessions.sqlite3").read_bytes()
            )


SCHEMA = (
    "CREATE TABLE sources(name PRIMARY KEY);CREATE TABLE hook_sources(name PRIMARY KEY);"
    "CREATE TABLE approve_sources(name TEXT PRIMARY KEY);"
    "CREATE TABLE observations(source,id);CREATE TABLE live_events(source,id,status,at,PRIMARY KEY(source,id));"
    "CREATE TABLE approvals(id TEXT PRIMARY KEY,session TEXT NOT NULL,project TEXT NOT NULL,tool TEXT NOT NULL,"
    "detail TEXT NOT NULL,risk TEXT NOT NULL,asked INTEGER NOT NULL,expires INTEGER NOT NULL,decision TEXT);"
    "CREATE TABLE phone_watch(id INTEGER PRIMARY KEY CHECK(id=1),at INTEGER NOT NULL);"
    "INSERT INTO sources VALUES('claude');INSERT INTO hook_sources VALUES('claude');"
    "INSERT INTO approve_sources VALUES('claude');"
)


class PhoneApprovals(unittest.TestCase):
    """The Desk's index is the only channel between Claude Code's hook and a paired phone."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "coding-sessions.sqlite3"
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.executescript(SCHEMA)
        self.session = str(uuid4())
        self.payload = {
            "session_id": self.session,
            "cwd": str(self.root / "work" / "pip"),
            "hook_event_name": "PermissionRequest",
            "tool_name": "Bash",
            "tool_input": {"command": "cargo   test\n  -p secret-fixture"},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def sql(self, query, *args):
        with closing(sqlite3.connect(self.db_path)) as db, db:
            return db.execute(query, args).fetchall()

    def watch(self, at=None):
        self.sql("INSERT OR REPLACE INTO phone_watch VALUES(1,?)", int(at or time.time()))

    def ask(self, payload=None, wait=5):
        result = {}
        thread = threading.Thread(
            target=lambda: result.update(
                answer=session_hooks.approve(self.root, payload or self.payload, wait=wait)
            )
        )
        thread.start()
        return thread, result

    def waiting(self):
        for _ in range(200):
            rows = self.sql("SELECT id,project,tool,detail,risk,asked,expires FROM approvals")
            if rows:
                return rows
            time.sleep(0.01)
        self.fail("The hook didn't record the request.")

    def test_no_phone_watching_leaves_the_prompt_to_the_terminal(self):
        self.watch(time.time() - 60)
        started = time.monotonic()
        self.assertIsNone(session_hooks.approve(self.root, self.payload, wait=5))
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(self.sql("SELECT * FROM approvals"), [])

    def test_option_off_or_dialog_only_tools_stay_in_the_terminal(self):
        self.watch()
        for tool in ("AskUserQuestion", "ExitPlanMode"):
            self.assertIsNone(
                session_hooks.approve(self.root, {**self.payload, "tool_name": tool}, wait=5)
            )
        self.sql("DELETE FROM approve_sources")
        self.assertIsNone(session_hooks.approve(self.root, self.payload, wait=5))
        self.assertEqual(self.sql("SELECT * FROM approvals"), [])

    def test_a_phone_answer_reaches_claude_and_leaves_no_trace(self):
        for decision, expected in (
            ("allow", {"behavior": "allow"}),
            (
                "deny",
                {
                    "behavior": "deny",
                    "message": "Denied from Pip on your phone.",
                    "interrupt": False,
                },
            ),
        ):
            self.watch()
            thread, result = self.ask()
            [(key, project, tool, detail, risk, asked, expires)] = self.waiting()
            self.assertEqual(
                (project, tool, detail, risk), ("pip", "Bash", "cargo test -p secret-fixture", "high")
            )
            self.assertEqual(expires - asked, 5)
            self.sql("UPDATE approvals SET decision=? WHERE id=?", decision, key)
            thread.join(5)
            self.assertEqual(result["answer"], decision)
            self.assertEqual(
                json.loads(session_hooks.output(decision)),
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PermissionRequest",
                        "decision": expected,
                    }
                },
            )
            self.assertEqual(self.sql("SELECT * FROM approvals"), [])
        self.assertNotIn(b"secret-fixture", self.db_path.read_bytes())

    def test_a_new_prompt_or_finished_turn_withdraws_the_request(self):
        self.watch()
        thread, result = self.ask(wait=30)
        self.waiting()
        session_hooks.observe("claude", self.root, "Stop", {"session_id": self.session})
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertIsNone(result["answer"])

    def test_no_answer_in_time_returns_to_the_terminal(self):
        self.watch()
        thread, result = self.ask(wait=1)
        self.waiting()
        thread.join(5)
        self.assertIsNone(result["answer"])
        self.assertEqual(self.sql("SELECT * FROM approvals"), [])

    def test_read_only_tools_need_one_tap_and_details_stay_short(self):
        cwd = str(self.root / "work" / "pip")
        cases = [
            ("Read", {"file_path": str(Path(cwd) / "src" / "main.rs")}, str(Path("src") / "main.rs"), "low"),
            ("Grep", {"pattern": "TODO", "path": cwd}, "TODO", "low"),
            ("WebFetch", {"url": "https://example.org/a"}, "https://example.org/a", "high"),
            ("mcp__github__create_issue", {"title": "x"}, "github · create_issue", "high"),
            ("Bash", {"command": "x" * 400}, "x" * 299 + "…", "high"),
        ]
        for tool, data, detail, risk in cases:
            self.assertEqual(
                session_hooks.request({"cwd": cwd, "tool_name": tool, "tool_input": data}),
                ("pip", tool, detail, risk),
                tool,
            )

    def test_the_approval_hook_is_separate_and_never_blocks(self):
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp.name}):
            profile = self.root / "Pip Desk profile"
            session_hooks.configuration("claude", profile, True)
            session_hooks.approvals(profile, True)
            settings = Path(self.tmp.name) / "settings.json"
            groups = json.loads(settings.read_text())["hooks"]["PermissionRequest"]
            self.assertEqual(len(groups), 2)
            self.assertEqual(
                groups[1],
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": sys.executable,
                            "args": [
                                "-I",
                                str(Path(session_hooks.__file__).resolve()),
                                "--approve",
                                "claude",
                                str(profile),
                            ],
                            "timeout": 100,
                            "onFailure": "continue",
                            "statusMessage": "Asking your phone through Pip",
                        }
                    ]
                },
            )
            session_hooks.approvals(profile, False)
            groups = json.loads(settings.read_text())["hooks"]["PermissionRequest"]
            self.assertEqual(len(groups), 1)
            self.assertIn("--event", json.dumps(groups))
