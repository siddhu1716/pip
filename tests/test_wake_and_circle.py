from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import time
import unittest
from unittest.mock import patch

from PIL import Image

from buddy import App
from screen_region import crop_bounds, select_region


class WakeAndCircleTest(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.app = App(tk.Tk(), Path(home.name))
        self.addCleanup(self.app.close)

    def test_privacy_stops_pending_and_visible_screen_selection(self):
        app = self.app
        app.pocket()
        app.mini.quick_chat(write=True)
        panel = app.mini.panel
        image = Image.new("RGB", (160, 100), "green")
        def wait_for(condition):
            end = time.monotonic() + 4
            while not condition() and time.monotonic() < end:
                app.root.update()
                time.sleep(.01)
            self.assertTrue(condition())

        with patch("devices.visible_exclusion", return_value=False) as excluded, patch(
                "screen_region.ImageGrab.grab", return_value=image) as grab:
            panel.menu.invoke("Circle something…")
            app.toggle_capture_pause()
            self.assertFalse(app.actions.selecting)
            app.toggle_capture_pause()
            panel.menu.invoke("Point at my screen…")
            excluded.return_value = True
            wait_for(lambda: not app.actions.selecting)
            grab.assert_not_called()
            excluded.return_value = False
            panel.menu.invoke("Circle something…")
            wait_for(lambda: grab.call_count == 1)
            overlay = app.root.grab_current()
            self.assertIsNotNone(overlay)
            app.toggle_capture_pause()
            self.assertFalse(overlay.winfo_exists())
            self.assertIsNone(app.actions.region)
            self.assertFalse(app.actions.selecting)
            app.toggle_capture_pause()
            app.actions.attach(panel, image, "Window")
            self.assertIsNotNone(panel.thumb)
            app.toggle_capture_pause()
            self.assertIsNone(panel.thumb)
            self.assertEqual(panel.canvas.itemcget(panel.preview_window,"state"), "hidden")

    def test_wake_question_uses_attached_crop_and_stale_events_are_ignored(self):
        app = self.app
        app.wake_enabled.set(True)
        app.wake_event(app.wake.generation, ("wake", ""))
        self.assertEqual(app.expression(), "listening")
        self.assertTrue(app.mini.panel.visible)
        image = Image.new("RGB", (30, 20), "green")
        app.actions.attach(app.mini.panel, image, "Selection")
        with patch.object(app, "task") as task:
            app.wake_event(app.wake.generation, ("question", "What color is this?"))
            self.assertFalse(app.awaiting_voice)
            self.assertIsNone(app.actions.region)
            name, work, done, _ = task.call_args.args
            self.assertEqual(name, "Thinking")
            with patch("buddy.stream_reply", return_value="Green.") as model:
                done(work())
            self.assertIs(model.call_args.args[2], image)
            self.assertEqual(task.call_args.args[0], "Speaking")
            self.assertEqual(app.pocket_message.get(), "Green.")
            app.wake_event(app.wake.generation - 1, ("wake", ""))
            self.assertFalse(app.awaiting_voice)
        app.wake_enabled.set(False)
        app.configure_wake()
        app.wake_event(app.wake.generation, ("wake", ""))
        self.assertFalse(app.awaiting_voice)

    def test_circle_overlay_crops_the_whole_stroke_and_escape_cancels(self):
        root = self.app.root
        original = Image.new("RGB", (150, 120), "#345678")
        results = []
        with patch("screen_region.ImageGrab.grab", return_value=original):
            select_region(root, results.append, circle=True)
            overlay = root.winfo_children()[-1]
            canvas = overlay.winfo_children()[0]
            root.update()
            for action, x, y in [("ButtonPress-1", 30, 40), ("B1-Motion", 60, 20),
                                 ("B1-Motion", 90, 40), ("B1-Motion", 60, 65),
                                 ("ButtonRelease-1", 30, 40)]:
                canvas.event_generate("<" + action + ">", x=x, y=y)
            self.assertEqual(results[0].size, (72, 57))
            self.assertEqual(results[0].getpixel((2, 3)), (0x34, 0x56, 0x78))
            select_region(root, results.append, circle=True)
            root.update()
            root.winfo_children()[-1].event_generate("<Escape>")
            self.assertIsNone(results[1])
        self.assertIsNone(crop_bounds([(1, 1), (2, 2)], original.size, True))
        self.assertEqual(crop_bounds([(149, 0), (120, 21)], original.size, True),
                         (114, 0, 150, 27))
