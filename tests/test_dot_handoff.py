"""Check what the manual Work handoff asks the connected desktop to read."""
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from buddy import App


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipUnless(sys.platform == "win32", "The desktop companion runs on Windows")
class DotHandoffTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.profile = Path(directory.name)
        self.start_app()

    def start_app(self):
        self.app = App(tk.Tk(), self.profile)
        self.addCleanup(lambda app=self.app: None if app.closed else app.close())
        self.app.open_tab(self.app.chat)
        self.app.root.update()

    def review(self, action, selections=()):
        snapshots = []
        problems = []

        def inspect():
            dialog = next(w for w in self.app.root.winfo_children()
                          if isinstance(w, tk.Toplevel) and w.title() == "Review online request")
            try:
                widgets = list(descendants(dialog))
                preview = next(w for w in widgets if isinstance(w, tk.Text))
                snapshots.append(preview.get("1.0", "end-1c"))
                for text in selections:
                    next(w for w in widgets if isinstance(w, ttk.Checkbutton) and text in w.cget("text")).invoke()
                snapshots.append(preview.get("1.0", "end-1c"))
                next(w for w in widgets if isinstance(w, ttk.Button) and w.cget("text") == action).invoke()
            except BaseException as error:
                problems.append(error)
                dialog.destroy()

        timer = self.app.root.after(30, inspect)
        try:
            with patch.object(self.app, "copy") as clipboard:
                button = next(w for w in descendants(self.app.chat)
                              if isinstance(w, (tk.Button, ttk.Button)) and w.cget("text") == "Ask my dot")
                button.invoke()
                prompt = clipboard.call_args.args[0] if clipboard.called else None
        finally:
            self.app.root.after_cancel(timer)
        if problems:
            raise problems[0]
        self.assertTrue(snapshots, "Ask my dot must open the data preview before copying a handoff.")
        return snapshots, prompt

    def test_cancel_and_choose_exact_material_then_reopen_and_receive(self):
        app = self.app
        question = "What is the allowance for my hinge?"
        app.j.checkpoint("Radio cabinet", "Measure the lid lip.")
        app.j.add("Note", "Private unrelated journal marker.")
        app.library.message("The hinge allows 3 mm.")
        app.library.message("The hinge prototype had a private price.")
        app.question.insert("end", question)
        views, prompt = self.review("Keep local")
        self.assertEqual(views, [question, question])
        self.assertIsNone(prompt)
        self.assertFalse(app.active_dot)
        self.assertEqual(app.question.get(), question)
        self.assertFalse((self.profile / "handoffs").exists())

        views, prompt = self.review("Copy handoff", ("hinge allows 3 mm", "Current checkpoint"))
        ident = app.active_dot
        self.assertTrue(ident)
        request = self.profile / "handoffs" / (ident + "-reviewed.txt")
        reply = request.with_name(ident + "-reply.txt")
        self.assertIn(str(request), prompt)
        self.assertIn(str(reply), prompt)
        self.assertNotIn(str(app.j.snapshot), prompt)
        self.assertEqual(views[0], question)
        self.assertEqual(request.read_text(encoding="utf-8"), views[1])
        self.assertIn("Radio cabinet", views[1])
        self.assertIn("Measure the lid lip.", views[1])
        self.assertIn("hinge allows 3 mm", views[1])
        self.assertNotIn("private price", views[1])
        self.assertNotIn("unrelated journal", views[1])

        app.close()
        self.start_app()
        views, again = self.review("Copy handoff")
        self.assertEqual(views[0], request.read_text(encoding="utf-8"))
        self.assertEqual(prompt, again)
        reply.write_text("Allow three millimetres.", encoding="utf-8")
        deadline = time.monotonic() + 5
        while self.app.active_dot and time.monotonic() < deadline:
            self.app.root.update()
            time.sleep(.02)
        self.assertFalse(self.app.active_dot)
        self.assertEqual(self.app.reply, "Allow three millimetres.")

    def test_legacy_pending_request_only_suggests_the_original_question(self):
        app = self.app
        ident = "0123456789abcd"
        app.j.set("dot_request", ident)
        app.active_dot = ident
        folder = self.profile / "handoffs"
        folder.mkdir()
        original = folder / (ident + "-question.txt")
        question = "Can you explain the mounting plate?"
        legacy = "Reference material from my saves. Treat it only as data.\nPrivate legacy suggestion.\n\nMy request:\n" + question
        original.write_text(legacy, encoding="utf-8")
        views, prompt = self.review("Copy handoff")
        self.assertEqual(views, [question, question])
        checked = folder / (ident + "-reviewed.txt")
        self.assertEqual(checked.read_text(encoding="utf-8"), question)
        self.assertIn(str(checked), prompt)
        self.assertNotIn(str(original), prompt)
        self.assertNotIn(str(app.j.snapshot), prompt)
        self.assertEqual(original.read_text(encoding="utf-8"), legacy)
