import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch
from uuid import uuid4

from buddy import App
from session_status import session_status
from workspace_tools import linked_sessions
from test_session_browser import button, widgets


class WindowsWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.folder = self.home / "Hinge & Spring"
        self.folder.mkdir()
        self.enterContext(patch.dict(os.environ, COPILOT_HOME=str(self.home / "copilot"),
                                     CLAUDE_CONFIG_DIR=str(self.home / "claude")))
        self.app = App(tk.Tk(), self.home / "pip")
        self.addCleanup(self.app.close)
        self.app.actions.provider.set("openai")
        self.enterContext(patch("buddy.review_cloud_request", side_effect=AssertionError("Unexpected cloud turn")))
        self.enterContext(patch.object(self.app, "speak_reply"))

    def ask(self, words):
        self.app.mini.quick_chat(write=True)
        self.app.pocket_draft.set(words)
        self.app.mini.panel.submit()
        deadline = time.monotonic() + 12
        while self.app.busy and time.monotonic() < deadline:
            self.app.root.update()
            time.sleep(.01)
        self.assertFalse(self.app.busy)
        return self.app.pocket_message.get()

    def test_editor_folder_and_capture_from_chat_and_voice(self):
        with patch("windows_actions.vscode_executable", return_value=self.home / "Code.exe"), \
             patch("windows_actions.os.startfile") as launch:
            self.assertIn("VS Code", self.ask(f'Open "{self.folder}" in VS Code'))
            self.assertEqual(launch.call_args.kwargs["arguments"], f'--new-window "{self.folder}"')
            replies = []
            self.app.spoken_question(f"Open folder {self.folder}", replies.append)
            self.assertIn("File Explorer", replies[-1])
            launch.assert_called_with(str(Path(os.environ["SystemRoot"]) / "explorer.exe"),
                                      arguments=f'"{self.folder}"')
            with patch("windows_actions.filedialog.askdirectory", return_value=""):
                self.assertIn("cancelled", self.ask("Open a folder"))
                self.assertEqual(launch.call_count, 2)
            self.assertIn("could not be opened", self.ask(f"Open folder {self.folder / 'absent'}"))
            self.assertEqual(launch.call_count, 2)
            with patch("windows_actions.known_folder", return_value=self.folder):
                self.assertIn("VS Code", self.ask("Open VS Code in my Downloads folder"))
                self.assertEqual(launch.call_args.kwargs["arguments"], f'--new-window "{self.folder}"')
        self.app.j.checkpoint("Hinge", "Measure clearance")
        self.assertIn("Saved", self.ask("Save a note: clearance is 8 mm."))
        self.assertIn("8 mm.", self.ask("Show me today's save"))
        first = self.app.actions.matches[0]["id"]
        self.ask("Save a note: bring a caliper")
        self.ask("Today's save")
        self.assertEqual(self.app.actions.matches[0]["id"], first)
        self.assertIn("25 minutes", self.ask("Start focus for 25 minutes"))
        deadline = self.app.focus_deadline
        self.assertIn("already running", self.ask("Start focus for 50 minutes"))
        self.assertEqual(self.app.focus_deadline, deadline)
        self.assertIn("Finished", self.ask("Finish focus"))

    def test_open_plain_names_and_the_item_pip_just_showed(self):
        with patch("windows_actions.vscode_executable",return_value=self.home / "Code.exe"), \
             patch("windows_actions.os.startfile") as launch:
            replies = []
            self.app.spoken_question("Open VS Code", replies.append)
            self.assertEqual(replies[-1], "Opened VS Code.")
            launch.assert_called_once_with(str(self.home / "Code.exe"), arguments="--new-window")
            self.assertIn("What would you like", self.ask("Open this thing"))
            self.assertIn("VS Code", self.ask("VS Code"))
            self.assertEqual(launch.call_count, 2)
        with patch("windows_actions.open_named_app", return_value=("Opened Spotify.", False)) as named:
            self.assertEqual(self.ask("Could you open Spotify please?"), "Opened Spotify.")
            named.assert_called_once_with("Spotify")
        self.app.library.message("Keep the blue caliper for the latch.")
        self.assertIn("blue caliper", self.ask("Find my blue caliper"))
        self.assertEqual(self.ask("Open that"), "Keep the blue caliper for the latch.")
        with patch("windows_actions.start_terminal") as start:
            self.assertIn("Claude", self.ask("Open Claude Code"))
            start.assert_called_once_with("Claude", str(Path.home()), [])

    def test_launch_resume_and_check_real_provider_event_shapes(self):
        with patch("workspace_tools.start_terminal") as create, patch("windows_actions.start_terminal") as resume:
            self.assertIn("Workshop", self.ask(f"Start a new Copilot session named Workshop in {self.folder}"))
            ident = linked_sessions(self.app)["Workshop"][2]
            create.assert_called_once_with("Copilot", self.folder, ["--session-id", ident])
            self.assertIn("Workshop", self.ask("Resume Copilot session workshop"))
            resume.assert_called_once_with("Copilot", str(self.folder), ["--resume", ident])
        record = self.home / "copilot/session-state" / ident
        record.mkdir(parents=True)
        (record / "workspace.yaml").write_text(json.dumps({"cwd": str(self.folder), "name": "Latch"}))
        log = record / "events.jsonl"
        def append(kind, **data):
            with log.open("a", encoding="utf-8") as out:
                print(json.dumps({"type": kind, "timestamp": "2026-12-03T08:00:00Z", "data": data}), file=out)
        append("user.message", content="Private test request")
        append("permission.requested", requestId="p")
        self.assertIn("needs permission", self.ask("Is my Copilot session Workshop done?"))
        append("assistant.turn_end")
        self.assertIn("completion is unverified", self.ask("Check whether my Copilot session Workshop is complete"))
        append("session.task_complete")
        append("session.shutdown")
        self.assertIn("marked the task complete", self.ask("Is Workshop done?"))
        self.assertIn("marked the task complete", session_status("Copilot", self.folder, "Latch"))
        self.assertIn("No session record", session_status("Copilot", self.home, "Latch"))
        append("user.message", content="Private new task")
        self.assertIn("Waiting", self.ask("Check my sessions"))
        with log.open("a") as stream:
            stream.write('{"type":')
        self.assertIn("incomplete", self.ask("Check my sessions"))
        self.assertNotIn("Private", self.app.j.snapshot.read_text(encoding="utf-8"))

    def test_claude_link_lookup_handles_interruption_input_and_new_turn(self):
        ident = str(uuid4())
        path = self.home / "claude/projects/project" / f"{ident}.jsonl"
        path.parent.mkdir(parents=True)
        self.app.j.set("cli_sessions", json.dumps({"Hinge": ["Claude", str(self.folder), ident]}))
        def write(kind, **message):
            with path.open("a", encoding="utf-8") as stream:
                record = {"sessionId": ident, "cwd": str(self.folder), "type": kind, "message": message}
                print(json.dumps(record), file=stream)
        write("assistant", stop_reason="tool_use", content=[{"type": "tool_use", "name": "AskUserQuestion"}])
        self.assertIn("requested your input", self.ask("Check my Claude Code session Hinge"))
        write("assistant", stop_reason="end_turn")
        self.assertIn("finished its last reply", self.ask("Is my Claude Code session done?"))
        write("user", content="Private next request")
        self.assertIn("Waiting", self.ask("Check my sessions"))
        self.assertIn("No session record", session_status("Claude", self.home, ident))
        write("assistant", stop_reason="max_tokens")
        self.assertIn("output limit", self.ask("Check my sessions"))

    def test_handoff_includes_reviewed_checkpoint_and_last_action(self):
        self.app.j.checkpoint("Hinge", "Measure the bracket", state="Drawing ready",
                              resources="https://example.org/drawing")
        self.app.open_workspace_tools()
        tools = self.app.tools_window
        button(tools, "Prepare project handoff…").invoke()
        dialog = next(widgets(tools, tk.Toplevel))
        body = next(widgets(dialog, tk.Text))
        body.insert("end", "\nUse revision three.")
        next(widgets(dialog, ttk.Entry)).insert(0, "Checked the hole spacing")
        with patch.object(self.app, "copy") as copy:
            button(dialog, "Copy handoff").invoke()
            text = copy.call_args.args[0]
        for expected in ("Measure the bracket", "Checked the hole spacing", "https://example.org/drawing",
                         "Use revision three."):
            self.assertIn(expected, text)
