from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
import wave

from buddy import App
from wake_keyword import installed
from wake_voice import launch


SAMPLES = Path(__file__).parent / "fixtures" / "wake"


@unittest.skipUnless(installed(), "Install the local keyword pack for microphone check acceptance.")
class MicrophoneCheckTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.app = App(tk.Tk(), Path(home.name))
        self.addCleanup(self.app.close)
        pet = self.app.mini
        pet.populate_menu()
        pet.menu.invoke("Check microphone…")
        self.panel = self.app.mic_check
        self.assertIsNone(self.panel.process)

    def wait_until(self, condition):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            self.app.root.update()
            if condition():
                return
            time.sleep(.02)
        self.fail(self.panel.status.get())

    def start_clip(self, name):
        # Inject only the audio source. Run the real child, meter, model and UI.
        path = name if isinstance(name, Path) else SAMPLES / (name + ".wav")
        def file_input(command):
            return launch([*command, "--wave", str(path)])
        with patch("mic_check.launch", side_effect=file_input):
            self.panel.action.invoke()

    def test_input_level_wake_result_and_missed_phrase(self):
        for clip, expected in (("hello-pip", "Wake phrase detected"), ("hello-pete", "No wake phrase detected")):
            with self.subTest(clip=clip):
                self.start_clip(clip)
                self.wait_until(lambda: self.panel.peak_db > -60)
                self.wait_until(lambda: self.panel.process is None)
                self.assertIn(expected, self.panel.status.get())
                self.assertIn(clip + ".wav", self.panel.source.get())
                self.assertFalse(self.app.awaiting_voice)
                self.assertFalse(self.app.wake_enabled.get())
                self.assertFalse(list(self.app.j.home.rglob("*.wav")))

    def test_pause_stop_and_close_release_the_worker(self):
        self.start_clip("hello-pip")
        first = self.panel.process
        self.panel.action.invoke()
        self.assertIsNotNone(first.poll())
        self.start_clip("hello-pip")
        second = self.panel.process
        self.app.toggle_capture_pause()
        self.assertIsNotNone(second.poll())
        self.panel.action.invoke()
        self.assertIsNone(self.panel.process)
        self.app.toggle_capture_pause()
        self.start_clip("hello-pip")
        third = self.panel.process
        self.panel.close()
        self.assertIsNotNone(third.poll())
        self.assertIsNone(self.app.mic_check)

    def test_quiet_input_ends_at_deadline_and_preserves_wake_preference(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "quiet.wav"
            with wave.open(str(clip), "wb") as output:
                output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                output.writeframes(bytes(30 * 16000 * 2))
            # The operator previously enabled wake. Keep the subsequent background
            # listener acoustically isolated, too.
            self.app.wake_enabled.set(True)
            with patch.object(self.app.wake, "start") as resume:
                began = time.monotonic()
                self.start_clip(clip)
                self.wait_until(lambda: "Listening." in self.panel.status.get())
                self.assertEqual(self.app.privacy_state, "Microphone on")
                self.wait_until(lambda: self.panel.process is None)
                self.assertIn("Input stayed very quiet", self.panel.status.get())
                self.assertGreaterEqual(time.monotonic() - began, 14)
                self.assertEqual(self.panel.peak_db, -120)
                self.assertTrue(self.app.wake_enabled.get())
                self.app.sync_wake()
                resume.assert_called()
                self.app.wake_enabled.set(False)
