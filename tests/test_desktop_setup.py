import io
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch
import wave

from buddy import App
import desktop_speech
import setup_audio
import wake_keyword


class DesktopSetupTest(unittest.TestCase):
    def setUp(self):
        self.profile = tempfile.TemporaryDirectory()
        self.root = tk.Tk()
        self.app = App(self.root, Path(self.profile.name))

    def tearDown(self):
        self.wait_for(lambda: not self.app.busy)
        self.app.close()
        self.profile.cleanup()

    def wait_for(self, condition):
        until = time.monotonic() + 12
        while not condition() and time.monotonic() < until:
            self.root.update()
            time.sleep(.015)
        self.assertTrue(condition())

    def test_first_launch_resume_permissions_and_real_request_dispatch(self):
        self.app.first_run()
        self.root.update()
        guide = self.app.setup_window
        self.assertEqual(guide.page, 0)
        self.app.open_setup()
        self.assertIs(guide, self.app.setup_window)
        guide.move(1)
        guide.close()
        self.app.first_run()
        self.root.update()
        guide = self.app.setup_window
        self.assertEqual(guide.page, 1)
        guide.move(1)
        guide.set_screen(False)
        self.app.actions.select(None)
        self.assertIn("Screen help is off", self.app.pocket_message.get())
        guide.move(1)
        self.assertFalse(self.app.wake_enabled.get())
        with patch("desktop_speech.local_choices", return_value={"Sprout (offline)": "default", "Sample": "system:Sample"}):
            guide.move(1)
            self.wait_for(lambda: "Sample" in guide.choices)
        guide.kind.set("Cloud")
        guide.voice_options()
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            guide.move(1)
        self.assertEqual(guide.page, 4)
        self.assertIn("API key", guide.message.get())
        guide.kind.set("On this device")
        guide.voice_options()
        guide.voice_name.set("Sample")
        guide.move(1)
        self.assertEqual(self.app.j.get("desktop_voice"), "system:Sample")
        with patch("windows_actions.open_editor") as launch:
            guide.try_request()
            launch.assert_called_once_with(None)
        self.assertIn("VS Code", guide.message.get())
        guide.move(1)
        self.assertIsNone(self.app.setup_window)
        self.app.first_run()
        self.root.update()
        self.assertIsNone(self.app.setup_window)

    def test_three_distinct_takes_and_retry(self):
        installed = patch("desktop_setup.wake_keyword.installed", return_value=True)
        installed.start()
        self.addCleanup(installed.stop)
        self.app.j.set("setup_step", "3")
        self.app.open_setup()
        guide = self.app.setup_window
        self.assertFalse(self.app.wake_enabled.get())
        self.assertEqual([w.cget("text") for w in guide.call_tiles], ["Record 1", "Call 2", "Call 3"])
        for event, expected in (("missed", 0), ("heard", 1), ("heard", 2), ("heard", 3)):
            proc = Mock(stdout=io.StringIO("ready\n" + event + "\n"))
            with patch("desktop_setup.subprocess.Popen", return_value=proc):
                self.assertTrue(guide.record_call.cget("takefocus"))
                guide.record_call.invoke()
                self.wait_for(lambda: guide.process is None)
            self.assertEqual(guide.count, expected)
            if event == "missed":
                self.assertEqual(guide.record_call.cget("text"), "Retry 1")
            for index in range(expected):
                tile = guide.call_tiles[index]
                self.assertEqual(tile.cget("text"), f"✓ Heard {index+1}")
                self.assertEqual(str(tile.cget("image")), str(guide.call_icons["heard"]))
        self.assertIsNone(guide.record_call)
        self.assertFalse(self.app.wake_enabled.get())
        self.assertEqual(self.app.j.get("setup_heard"), "3")
        guide.close()
        self.app.open_setup()
        self.assertEqual(self.app.setup_window.count, 3)
        self.app.setup_window.reset_practice()
        self.assertEqual(self.app.j.get("setup_heard"), "0")

    def test_spoken_trial_opens_the_app_only_while_trial_is_visible(self):
        self.app.j.set("setup_step", "5")
        self.app.open_setup()
        guide = self.app.setup_window
        with patch.object(self.app, "record_question") as record, patch("windows_actions.open_editor") as launch, \
             patch.object(self.app, "speak_reply") as speak:
            guide.speak_request()
            received = record.call_args.kwargs["on_transcript"]
            received("Open VS Code")
            launch.assert_called_once_with(None)
            speak.assert_called_once()
            self.assertEqual(guide.words.get(), "Open VS Code")
            guide.close()
            received("Open VS Code")
            self.assertEqual(launch.call_count, 1)


class VoiceChoiceTest(unittest.TestCase):
    def test_cloud_contract_and_failed_key(self):
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b"\0\0" * 240
        with patch("desktop_speech.http.client.HTTPSConnection", return_value=connection):
            data = desktop_speech.cloud_audio("Hi", "cloud:cedar", "fixture")
            with wave.open(io.BytesIO(data)) as wav:
                self.assertEqual((wav.getframerate(), wav.getnframes()), (24000, 240))
            args = connection.request.call_args.args
            self.assertEqual(args[:2], ("POST", "/v1/audio/speech"))
            self.assertIn('"voice": "cedar"', args[2])
            response.status = 401
            with self.assertRaisesRegex(ValueError, "key"):
                desktop_speech.cloud_audio("Hi", "cloud:cedar", "fixture")

    @unittest.skipUnless(wake_keyword.installed(), "offline wake model required")
    def test_practice_detects_spoken_fixture_and_rejects_near_miss(self):
        folder = Path(__file__).parent / "fixtures/wake"
        self.assertTrue(setup_audio.check("practice", folder / "hey-pip.wav"))
        self.assertFalse(setup_audio.check("practice", folder / "hello-pete.wav"))
