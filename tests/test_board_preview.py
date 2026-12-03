from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(sys.platform == "win32", "The desktop pet uses the Windows input API")
class BoardPreviewTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from buddy import App

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = tk.Tk()
        self.app = App(self.root, folder.name)
        self.addCleanup(self.close_app)

    def close_app(self):
        if not self.app.closed:
            with patch("buddy.messagebox.askyesno", return_value=True):
                self.app.close()

    def finish_tasks(self):
        deadline = time.monotonic() + 10
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.015)
        self.assertFalse(self.app.busy, self.app.status.get())

    def test_receive_revisit_and_restart(self):
        from memory import Journal
        from saved_items import SavedItems

        app = self.app
        home = app.j.home
        app.j.checkpoint("Workshop", "Choose a hinge finish")
        app.open_board_preview()
        preview = app.board_preview
        self.assertTrue(app.stick.ready)
        app.open_board_preview()
        self.assertIs(app.board_preview, preview)
        self.assertIsNone(preview.server)
        for gesture, reaction in (("pet", "happy"), ("shake", "dizzy")):
            preview.port.gesture(gesture)
            app.poll_stick()
            self.assertEqual(app.mini.face.mood, reaction)
        preview.tap_focus()
        self.finish_tasks()
        self.assertTrue(app.active)
        app.mini.face.until = 0
        app.poll_stick()
        self.assertEqual(preview.port.desk_mood, "focus")

        preview.input.insert(0, "Workshop hinge finish: saffron enamel.")
        preview.send_text()
        self.finish_tasks()
        self.assertEqual(preview.input.get(), "")
        self.assertEqual(preview.server.server_address[0], "127.0.0.1")
        preview.port.gesture("revisit")
        app.poll_stick()
        selected = app.saved.selected()
        self.assertEqual(selected["project"], "Workshop")
        self.assertIn("saffron", selected["source"])
        self.assertIn("saffron", app.prompt("Which finish did I save?"))
        app.disconnect_stick()
        self.assertIsNone(preview.server)
        app.close()

        self.assertEqual(SavedItems(home).search("saffron")[0]["id"], selected["id"])
        reopened = Journal(home)
        try:
            self.assertEqual(reopened.get("project"), "Workshop")
            self.assertTrue(reopened.get("focus_since"))
        finally:
            reopened.db.close()

    def test_preview_preserves_connected_board(self):
        app = self.app
        app.stick = physical = Mock()
        app.open_board_preview()
        self.assertIsNone(app.board_preview)
        self.assertIs(app.stick, physical)
        physical.close.assert_not_called()

    def test_ask_aloud_uses_saves_and_keeps_typed_draft(self):
        app = self.app
        app.actions.provider.set("codex")
        from cloud_review import payload
        consent=patch("buddy.review_cloud_request",side_effect=lambda parent,mode,q,image,lib:
                      payload(q,[lib.describe(item) for item in lib.search(q,limit=2)]))
        consent.start();self.addCleanup(consent.stop)
        app.library.message("Workshop hinge finish: saffron enamel.")
        app.question.insert(0, "unsent draft")
        path = Path("test-question.wav")
        def start(_):
            app.rec.path = path
        def stop():
            app.rec.path = None
            return path

        with patch.object(app.rec, "start", side_effect=start), patch.object(app.rec, "stop", side_effect=stop), \
             patch("buddy.transcribe", return_value="Which hinge finish?") as transcript, \
             patch("buddy.ask_codex", return_value="Saffron enamel.") as model, patch("buddy.speak") as speaker:
            app.ask_aloud()
            self.assertEqual(app.expression(), "listening")
            app.ask_aloud()
            self.finish_tasks()
            transcript.assert_called_once_with(path, app.question_speech, engine=app.j.get("dictation_engine"))
            self.assertIn("saffron enamel", model.call_args.args[0])
            self.assertTrue(model.call_args.args[0].endswith("Which hinge finish?"))
            speaker.assert_called_once_with("Saffron enamel.")
        self.assertEqual(app.reply, "Saffron enamel.")
        self.assertEqual(app.question.get(), "unsent draft")
