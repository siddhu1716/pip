import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image
from buddy import App


class WindowTurnTest(unittest.TestCase):
    def test_image_lasts_one_turn_and_never_follows_a_greeting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            app = App(root, directory)
            try:
                app.mini.quick_chat(write=True)
                app.actions.region = Image.new("RGB", (32, 32), "green")
                with patch(
                    "buddy.stream_reply", return_value="A bright green rectangle."
                ) as model:
                    self.assertTrue(
                        app.submit_question("What color is this?", compact=True)
                    )
                    until = time.monotonic() + 5
                    while app.busy and time.monotonic() < until:
                        root.update()
                        time.sleep(0.015)
                    self.assertIsNone(app.actions.region)
                    self.assertIsNotNone(model.call_args.args[2])
                    self.assertTrue(app.submit_question("Hi Pip!", compact=True))
                    self.assertIn("Hi!", app.pocket_message.get())
                    model.assert_called_once()
                    self.assertNotIn(
                        "green rectangle", app.prompt("How do magnets work?")
                    )
                app.actions.region = Image.new("RGB", (8, 8))
                app.mini.panel.dismiss()
                self.assertIsNone(app.actions.region)
            finally:
                app.close()
