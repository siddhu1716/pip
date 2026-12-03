import json
from pathlib import Path
from queue import Queue
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from buddy import App
from wake_keyword import CAREFUL, STANDARD, check_file, installed, load_model
from wake_voice import WakeListener, launch


SAMPLES = Path(__file__).parent / "fixtures" / "wake"
MIC_CHECK = SAMPLES.parents[2] / "mic_check.py"
SETUP_NAME = "Set up full desktop…" if sys.platform == "darwin" else "Set up Pip.cmd"


class WakeFilterSetupTest(unittest.TestCase):
    def test_missing_pack_reports_how_to_restore_the_selected_filter(self):
        events = Queue()
        listener = WakeListener(events, CAREFUL)
        with patch("wake_voice.wake_keyword.installed", return_value=False), patch("wake_voice.launch") as spawn:
            listener.start()
        spawn.assert_not_called()
        _, generation, (kind, message) = events.get_nowait()
        self.assertEqual((generation, kind), (listener.generation, "error"))
        self.assertIn(SETUP_NAME, message)


@unittest.skipUnless(installed(), "Install Pip's English wake pack for filter acceptance.")
class WakeFilterTest(unittest.TestCase):
    def test_comparison_matches_each_detector_on_the_same_recording(self):
        models = {mode: load_model(mode) for mode in (STANDARD, CAREFUL)}
        for clip in ("hey-pip", "hello-pip", "hello-pete"):
            with self.subTest(clip=clip):
                path = SAMPLES / (clip + ".wav")
                expected = {}
                for mode, model in models.items():
                    pos = check_file(model, path, mode)
                    if pos is not None:
                        expected[mode] = round(1000 * pos)
                process = launch([sys.executable, str(MIC_CHECK), "--wave", str(path), "--compare"])
                stdout = process.communicate(timeout=20)[0]
                event = json.loads(stdout.splitlines()[-1])
                self.assertEqual(event["event"], "comparison")
                self.assertEqual(event["text"][1], expected)

    def test_filter_is_profile_scoped_and_used_by_the_pet(self):
        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(), Path(folder))
            try:
                app.mini.populate_menu()
                app.mini.menu.invoke("Check microphone…")
                panel = app.mic_check
                self.assertEqual(app.wake.mode, STANDARD)
                with patch("mic_check.keyword.installed", return_value=False):
                    panel.filter.invoke()
                    self.assertFalse(panel.careful.get())
                    self.assertEqual(app.wake.mode, STANDARD)
                    self.assertIn(SETUP_NAME, panel.status.get())
                panel.filter.invoke()
                self.assertEqual(app.j.get("wake_filter"), CAREFUL)
                self.assertIsNone(app.wake.process)
                def from_file(command):
                    self.assertIn("--compare", command)
                    return launch([*command, "--wave", str(SAMPLES / "hello-pip.wav")])
                with patch("mic_check.launch", side_effect=from_file):
                    panel.compare.invoke()
                self.assertTrue(panel.filter.instate(["disabled"]))
                deadline = time.monotonic() + 35
                while panel.process is not None and time.monotonic() < deadline:
                    app.root.update()
                    time.sleep(.02)
                self.assertEqual(panel.status.get(), "Standard detected · Careful detected")
                self.assertTrue(panel.filter.instate(["!disabled"]))
                self.assertFalse(list(Path(folder).rglob("*.wav")))
            finally:
                app.close()
            app = App(tk.Tk(), Path(folder))
            try:
                self.assertEqual(app.wake.mode, CAREFUL)
                with patch("wake_voice.launch", wraps=launch) as launching:
                    app.wake.start(wake_wave=SAMPLES / "hey-pip.wav", question_wave=SAMPLES / "question.wav")
                commands = [call.args[0] for call in launching.call_args_list]
                detector = next(cmd for cmd in commands if any(str(s).endswith("wake_keyword.py") for s in cmd))
                self.assertEqual(detector[detector.index("--mode") + 1], CAREFUL)
            finally:
                app.close()
