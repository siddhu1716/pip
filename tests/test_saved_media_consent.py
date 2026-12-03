from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
from buddy import App


@unittest.skipUnless(sys.platform == "win32", "Pip's desktop and OCR use Windows")
class SavedMediaTest(unittest.TestCase):
    def test_saved_visuals_reach_the_model_only_after_analyze(self):
        def wait(app, condition):
            end = time.monotonic() + 20
            while not condition() and time.monotonic() < end:
                app.root.update()
                time.sleep(.01)
            self.assertTrue(condition())

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            picture, clip = base / "label.png", base / "green.mp4"
            image = Image.new("RGB", (720, 140), "white")
            ImageDraw.Draw(image).text((18, 14), "COPPER WASHER", fill="black",
                                       font=ImageFont.truetype("segoeui.ttf", 42))
            image.save(picture)
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=c=green:s=64x48:r=2:d=1", "-c:v", "mpeg4", str(clip)],
                           check=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            app = App(tk.Tk(), base / "profile")
            try:
                app.open_tab(app.saves)
                app.next_analysis = time.monotonic() + 60
                with patch("saves_ui.filedialog.askopenfilenames", return_value=(str(picture), str(clip))):
                    app.saved.add_files()
                    wait(app, lambda: not app.busy)
                rows = app.library.search()
                self.assertEqual({row["kind"] for row in rows}, {"Image", "Video"})
                self.assertIn("WASHER", next(row["ocr"] for row in rows if row["kind"] == "Image").upper())
                # Profiles from v0.4.8 can already have both kinds waiting in the old queue.
                with app.library.connection() as db:
                    db.executemany("INSERT OR IGNORE INTO media_queue(id) VALUES(?)", [(r["id"],) for r in rows])
                with patch("brain.stream_reply", return_value="A fixture description.") as model:
                    app.next_analysis = 0
                    wait(app, lambda: app.next_analysis > time.monotonic() and not app.indexing)
                    model.assert_not_called()
                    for row in rows:
                        app.saved.show_item(row["id"])
                        app.saved.analyze()
                        wait(app, lambda: not app.busy)
                        self.assertEqual(app.saved.selected()["analysis"], "A fixture description.")
                    self.assertEqual(model.call_count, 2)
                    sizes = [call.kwargs["image"].size for call in model.call_args_list]
                    self.assertIn(image.size, sizes)
                    self.assertTrue(all(width > 0 and height > 0 for width, height in sizes))
            finally:
                app.close()
