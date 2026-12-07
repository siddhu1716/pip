from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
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
