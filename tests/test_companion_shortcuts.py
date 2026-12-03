from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

from buddy import App
from question_audio import launch
from window_shortcut import EXPLAIN_ID, HOLD_SECONDS, QUICK_CHAT_ID


class CompanionShortcutTest(unittest.TestCase):
    def setUp(self):
        profile = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(profile)
        self.app = App(tk.Tk(), self.home)
        self.addCleanup(self.app.close)
        self.keys = self.app.window_shortcut
        # Drive the registered message handler on runners where a key is already reserved.
        self.enterContext(patch.object(self.keys, "quick_enabled", True))
        self.enterContext(patch.object(self.keys, "explain_enabled", True))

    def shortcut(self, key):
        self.keys.message(self.keys.hwnd, 0x0312, key, 0, 0, 0)

    def until(self, condition):
        end = time.monotonic() + 20
        while not condition() and time.monotonic() < end:
            self.app.root.update()
            time.sleep(.015)
        self.assertTrue(condition(), self.app.status.get())

    def test_tap_types_and_hold_asks_one_recorded_question(self):
        app = self.app
        app.pocket_draft.set("Unsent draft")
        recording = Path(__file__).parent / "fixtures" / "wake" / "question.wav"
        with patch("window_shortcut.user.GetAsyncKeyState", return_value=0) as key, \
             patch("question_audio.launch", side_effect=lambda: launch(recording)) as capture, \
             patch.object(app, "spoken_question") as got:
            self.shortcut(QUICK_CHAT_ID)
            self.keys.dispatch()
            self.assertEqual(app.mini.panel.entry.get(), "Unsent draft")
            self.assertEqual(app.root.state(), "withdrawn")
            capture.assert_not_called()
            self.shortcut(QUICK_CHAT_ID)
            self.keys.pressed_at -= HOLD_SECONDS + .1
            key.return_value = 0x8000
            self.keys.dispatch()
            self.assertTrue(app.mini.panel.listening)
            self.assertIn("Release F8", app.pocket_message.get())
            self.keys.dispatch()
            time.sleep(2.25)
            key.return_value = 0
            self.keys.dispatch()
            self.until(lambda: "Transcribing question" not in app.busy)
            capture.assert_called_once_with()
            got.assert_called_once()
            self.assertIn("leave off", got.call_args.args[0].lower())
            self.assertEqual(app.pocket_draft.get(), "Unsent draft")
            self.assertFalse(app.rec.active)
            self.assertFalse(list(self.home.rglob("*.wav")))

    def test_cancel_and_paused_hold_do_not_submit(self):
        app = self.app
        recording = Path(__file__).parent / "fixtures" / "wake" / "question.wav"
        with patch("question_audio.launch", side_effect=lambda: launch(recording)) as capture, \
             patch.object(app, "spoken_question") as got:
            app.quick_shortcut("hold")
            proc = app.rec.question
            app.mini.panel.dismiss()
            app.quick_shortcut("release")
            self.assertIsNotNone(proc.poll())
            app.toggle_capture_pause()
            app.quick_shortcut("hold")
            app.quick_shortcut("release")
            self.assertEqual(capture.call_count, 1)
            self.assertFalse(app.rec.active)
            self.assertIsNone(app.shortcut_recording)
            got.assert_not_called()

    def test_circle_shortcut_asks_only_about_crop_and_preserves_draft(self):
        app = self.app
        app.actions.provider.set("local")
        app.pocket_draft.set("Unsent draft")
        app.library.message("Private project code for the screen is zebra-42.")
        captured = Image.new("RGB", (160, 120), "#80c050")
        with patch("devices.visible_exclusion", return_value=False), \
             patch("screen_region.ImageGrab.grab", return_value=captured) as grab, \
             patch("buddy.stream_reply", return_value="A green detail.") as model:
            self.shortcut(EXPLAIN_ID)
            self.keys.dispatch()
            self.until(lambda: app.root.grab_current() is not None)
            area = app.root.grab_current().winfo_children()[0]
            for action, x, y in (("ButtonPress-1", 20, 30), ("B1-Motion", 60, 65), ("ButtonRelease-1", 20, 30)):
                area.event_generate("<" + action + ">", x=x, y=y)
            self.until(lambda: app.pocket_message.get() == "A green detail.")
            model.assert_called_once()
            self.assertEqual(model.call_args.args[2].size, (52, 47))
            self.assertIn("image as your only source", model.call_args.args[0])
            self.assertNotIn("zebra-42", model.call_args.args[0])
            self.assertIsNone(app.actions.region)
            self.assertEqual(app.pocket_draft.get(), "Unsent draft")
            self.assertEqual(app.root.state(), "withdrawn")
            app.toggle_capture_pause()
            app.mini.panel.menu.invoke("Circle and explain…")
            app.root.update()
            self.assertEqual(grab.call_count, 1)
            self.assertFalse(app.actions.selecting)

    def test_folded_pet_reports_each_voice_stage_and_clears_when_idle(self):
        app = self.app
        dock = app.mini.dock
        dock.toggle()
        for busy, label in (("Transcribing question", "Transcribing"), ("Thinking", "Thinking"), ("Speaking", "Speaking")):
            app.busy.add(busy)
            dock.update_status()
            self.assertEqual(dock.label, label)
            self.assertIsNone(app.mini.panel)
            app.busy.remove(busy)
        app.toggle_capture_pause()
        dock.update_status()
        self.assertEqual(dock.label, "Paused")
        app.toggle_capture_pause()
        dock.update_status()
        self.assertEqual(dock.label, "")

    def test_cloud_circle_requires_review_and_escape_does_not_submit(self):
        app = self.app
        app.actions.provider.set("openai")
        app.pocket_draft.set("Keep this draft")
        image = Image.new("RGB", (100, 80), "green")
        with patch("devices.visible_exclusion", return_value=False), \
             patch("screen_region.ImageGrab.grab", return_value=image), \
             patch("buddy.review_cloud_request", return_value=None) as review, \
             patch("buddy.stream_reply") as model:
            app.explain_circle()
            self.until(lambda: app.root.grab_current() is not None)
            app.root.grab_current().event_generate("<Escape>")
            review.assert_not_called()
            self.assertIsNone(app.actions.region)
            app.explain_circle()
            self.until(lambda: app.root.grab_current() is not None)
            area = app.root.grab_current().winfo_children()[0]
            for action, x, y in (("ButtonPress-1", 20, 20), ("B1-Motion", 40, 40), ("ButtonRelease-1", 20, 20)):
                area.event_generate("<" + action + ">", x=x, y=y)
            self.assertEqual(review.call_args.args[3].size, (32, 32))
            self.assertEqual(app.pocket_draft.get(), "Keep this draft")
            self.assertIsNotNone(app.actions.region)
            model.assert_not_called()
            app.mini.panel.dismiss()
            self.assertIsNone(app.actions.region)
