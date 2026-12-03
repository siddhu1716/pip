import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
import reader

ID = "aba214c1-f9c2-4c8f-bdea-f48a4316f601"


class Discovery(unittest.TestCase):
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
                                    }
                                },
                            }
                        ),
                    ),
                )
            rows, _ = reader.editor(Path(tmp))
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
