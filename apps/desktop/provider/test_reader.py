import json
from contextlib import closing
import sqlite3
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
