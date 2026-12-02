from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from buddy import App
from question_audio import launch


QUESTION = Path(__file__).parent / "fixtures" / "wake" / "question.wav"


class PrivateQuestionTest(unittest.TestCase):
    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.home = Path(profile.name)
        self.app = App(tk.Tk(), self.home)
        self.addCleanup(self.close_app)
        self.app.open_tab(self.app.chat)
        self.input = patch("question_audio.launch", side_effect=lambda: launch(QUESTION))
        self.input.start()
        self.addCleanup(self.input.stop)

    def close_app(self):
        if not self.app.closed:
            with patch("buddy.messagebox.askyesno", return_value=True):
                self.app.close()

    def wait_until(self, predicate):
        deadline = time.monotonic() + 25
        while not predicate() and time.monotonic() < deadline:
            self.app.root.update()
            time.sleep(.015)
        self.assertTrue(predicate(), self.app.status.get())

    def assert_private(self):
        self.assertEqual(list(self.home.rglob("*.wav")), [])
        if not self.app.closed:
            self.assertFalse(self.app.rec.active)
            self.assertEqual(self.app.j.db.execute("SELECT count(*) FROM events WHERE kind='Recording'").fetchone()[0], 0)

    def test_dictate_to_the_entry_and_pause_a_submitted_question(self):
        app = self.app
        app.dict_button.invoke()
        self.assertTrue(app.rec.active)
        self.assertIsNone(app.rec.path)
        # The labelled audio is supplied to the capture process at normal speed.
        time.sleep(2.25)
        app.dict_button.invoke()
        self.wait_until(lambda: "Transcribing question" not in app.busy)
        self.assertIn("leave off", app.question.get().casefold())
        self.assert_private()
        app.aloud_button.invoke()
        time.sleep(2.25)
        app.aloud_button.invoke()
        self.assertIn("Transcribing question", app.busy)
        self.wait_until(lambda: app.question_speech.process is not None)
        recognizer = app.question_speech.process
        started = time.monotonic()
        app.toggle_capture_pause()
        self.wait_until(lambda: "Transcribing question" not in app.busy)
        self.assertLess(time.monotonic() - started, 5)
        self.assertIsNotNone(recognizer.poll())
        self.assertEqual(app.reply, "")
        self.assert_private()

    def test_dismiss_pause_and_close_discard_the_open_recording(self):
        app = self.app
        app.pocket()
        app.mini.quick_chat()
        panel = app.mini.panel
        panel.voice()
        process = app.rec.question
        panel.dismiss()
        self.assertIsNotNone(process.poll())
        self.assert_private()
        app.dict_button.invoke()
        process = app.rec.question
        app.toggle_capture_pause()
        self.assertIsNotNone(process.poll())
        self.assert_private()
        app.toggle_capture_pause()
        app.dict_button.invoke()
        process = app.rec.question
        app.close()
        self.assertTrue(app.closed)
        self.assertIsNotNone(process.poll())
        self.assert_private()

    def test_interrupted_input_recovers_and_explicit_meeting_keeps_its_wav(self):
        app = self.app
        app.dict_button.invoke()
        app.rec.question.kill()
        app.rec.question.wait(timeout=5)
        app.dict_button.invoke()
        self.assertFalse(app.rec.active)
        self.assertEqual(app.dict_button.cget("text"), "Dictate")
        self.assert_private()

        # Only replace the meeting device. Save, transcription and journal are real.
        def meeting_device(command):
            if command.startswith("save "):
                Path(command.split('"')[1]).write_bytes(QUESTION.read_bytes())
        app.open_tab(app.meet)
        with patch.object(app.rec, "command", side_effect=meeting_device):
            app.rec_button.invoke()
            original = app.rec.path
            app.rec_button.invoke()
            self.wait_until(lambda: "Transcribing locally" not in app.busy)
        self.assertEqual(original.read_bytes(), QUESTION.read_bytes())
        self.assertIn("leave off", app.transcript.get("1.0", "end").casefold())
        saved = app.j.db.execute("SELECT body FROM events WHERE kind='Recording'").fetchone()
        self.assertEqual(saved[0], str(original))
