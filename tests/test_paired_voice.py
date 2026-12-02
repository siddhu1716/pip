from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
import wave

from buddy import App
from endpoint_robot import DeviceClient, VirtualRobot
from endpoint_server import serve
from question_audio import launch


class PairedVoiceTest(unittest.TestCase):
    def test_push_to_talk_returns_audio_and_privacy_pause_cancels_recording(self):
        question = Path(__file__).parent / "fixtures" / "wake" / "question.wav"
        with ExitStack() as cleanup:
            folder = cleanup.enter_context(tempfile.TemporaryDirectory())
            app = App(tk.Tk(), Path(folder))
            cleanup.callback(app.close)
            app.j.checkpoint("Bench", "Measure the hinge.")
            server, cert = serve(app.j.home, "127.0.0.1", 0, app.endpoints, app.inbox, lambda: None)
            cleanup.callback(server.server_close)
            cleanup.callback(server.shutdown)
            client = DeviceClient(f"https://127.0.0.1:{server.server_port}", cert)
            client.pair(app.endpoints.invite("Test Sprout", "robot"))
            parent = tk.Toplevel(app.root)
            parent.app = app
            robot = VirtualRobot(parent, client)
            cleanup.callback(robot.destroy)

            def until(ready, timeout=8):
                deadline = time.monotonic() + timeout
                while not ready() and time.monotonic() < deadline:
                    app.root.update()
                    time.sleep(.02)
                self.assertTrue(ready(), robot.status.get())

            with patch("question_audio.launch", side_effect=lambda: launch(question)), patch("winsound.PlaySound") as speaker:
                robot.mute_button.invoke()
                until(lambda: not robot.muted and not robot.busy)
                robot.ptt.invoke()
                self.assertTrue(robot.rec.active)
                self.assertIsNone(robot.rec.path)
                time.sleep(2.25)
                robot.ptt.invoke()
                until(lambda: speaker.called and not robot.busy, timeout=80)
                speaker.assert_called_once()
                with wave.open(BytesIO(speaker.call_args.args[0]), "rb") as reply:
                    self.assertGreater(reply.getnframes(), reply.getframerate() // 4)

                robot.ptt.invoke()
                capture = robot.rec.question
                self.assertIsNotNone(capture)
                app.toggle_capture_pause()
                until(lambda: not robot.rec.active)
                self.assertIsNotNone(capture.poll())
                self.assertIn("paused", robot.sensor.get().lower())
                app.toggle_capture_pause()
                until(lambda: "enabled" in robot.sensor.get().lower())
                self.assertFalse(list(Path(folder).rglob("*.wav")))
                self.assertEqual(speaker.call_count, 1)
