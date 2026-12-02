import gc
import json
from importlib.util import find_spec
import os
from pathlib import Path
import re
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch
import uuid

from buddy import App


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def button(parent, title):
    return next(item for item in widgets(parent, ttk.Button) if item.cget("text") == title)


class SessionBrowserTest(unittest.TestCase):
    def setUp(self):
        # Release earlier Tk windows on their owning thread before starting workers.
        gc.collect()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.project = self.home / "project one"
        self.project.mkdir()
        self.app = App(tk.Tk(), self.home)
        self.addCleanup(self.close_fixture)
        self.app.open_workspace_tools()
        self.tools = self.app.tools_window
        button(self.tools, "Link existing").invoke()
        self.dialog = next(widgets(self.tools, tk.Toplevel))
        self.provider, self.matches = list(widgets(self.dialog, ttk.Combobox))
        self.name, self.ident = [item for item in widgets(self.dialog, ttk.Entry)
                                 if not isinstance(item, ttk.Combobox)]

    def close_fixture(self):
        with patch("buddy.messagebox.askyesno", return_value=True):
            self.app.close()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            self.app.root.update()
            if predicate():
                return
            time.sleep(.02)
        self.fail("Session handoff did not finish")

    @unittest.skipUnless(find_spec("claude_agent_sdk"), "Optional Claude SDK is required for local discovery.")
    def test_choose_scoped_claude_session_and_save_its_id(self):
        config = self.home / "claude-config"
        selected_id = str(uuid.uuid4())
        for project, ident, title in [
            (self.project, selected_id, "Review the bracket"),
            (self.project.with_name("project-two"), str(uuid.uuid4()), "Other project"),
            (self.project.with_name("project-one"), str(uuid.uuid4()), "Colliding folder"),
        ]:
            project.mkdir(exist_ok=True)
            # Claude keys its session directory by the canonical project path.
            # Windows can supply a short name or junction as the temp root.
            canonical = str(project.resolve())
            folder = config / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", canonical)
            folder.mkdir(parents=True, exist_ok=True)
            entries = [
                {"type": "user", "cwd": canonical, "sessionId": ident,
                 "message": {"role": "user", "content": "Private fixture prompt"}},
                {"type": "custom-title", "sessionId": ident, "customTitle": title},
            ]
            (folder / (ident + ".jsonl")).write_text("\n".join(map(json.dumps, entries)), encoding="utf-8")
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(config)), patch(
            "workspace_tools.filedialog.askdirectory", return_value=str(self.project)
        ):
            button(self.dialog, "Browse sessions…").invoke()
            self.wait_for(lambda: "Find Claude sessions" not in self.app.busy)
            feedback = [item.cget("text") for item in widgets(self.dialog, ttk.Label)]
            self.assertEqual(len(self.matches["values"]), 1, feedback)
            self.assertIn("Review the bracket", self.matches["values"][0])
            self.matches.current(0)
            self.matches.event_generate("<<ComboboxSelected>>")
            self.app.root.update()
            self.assertEqual(self.ident.get(), selected_id)
            button(self.dialog, "Link session").invoke()
        rows = json.loads(self.app.j.get("cli_sessions"))
        self.assertEqual(list(rows.values()), [["Claude", str(self.project), selected_id]])
        self.assertNotIn("Private fixture prompt", self.app.j.get("cli_sessions"))

    def test_browse_and_resume_copilot_from_the_chosen_folder(self):
        # Use a fixture CLI so the real UI and Windows process launch never open an account.
        cli = self.home / "fixture.cmd"
        cli.write_text('@echo off\n>handoff.txt echo %1 %2\n', encoding="ascii")
        output = self.project / "handoff.txt"
        self.provider.set("Copilot")
        self.provider.event_generate("<<ComboboxSelected>>")
        self.app.root.update()
        with patch("workspace_tools.executable", return_value=str(cli)), patch(
            "workspace_tools.filedialog.askdirectory", return_value=str(self.project)
        ) as choose:
            button(self.dialog, "Browse sessions…").invoke()
            self.wait_for(lambda: output.exists() and output.read_text().strip() == "--resume")
            self.name.insert(0, "Pip desktop")
            self.ident.insert(0, "abc12345")
            button(self.dialog, "Link session").invoke()
            self.assertEqual(choose.call_count, 1)
            button(self.tools, "Resume selected").invoke()
            self.wait_for(lambda: output.read_text().strip() == "--resume abc12345")
        self.assertEqual(json.loads(self.app.j.get("cli_sessions"))["Pip desktop"],
                         ["Copilot", str(self.project), "abc12345"])
