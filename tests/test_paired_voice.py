from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import wave

from buddy import App
from endpoint_robot import DeviceClient, VirtualRobot
from endpoint_server import serve
from question_audio import launch


class PairedVoiceTest(unittest.TestCase):
    def test_incomplete_phone_recordings_do_not_start_transcription(self):
        from types import SimpleNamespace
        from endpoint_store import Endpoints
        from memory import Journal
        from phone_inbox import PhoneInbox

        question = (Path(__file__).parent / "fixtures" / "wake" / "question.wav").read_bytes()
        with ExitStack() as cleanup:
            profile = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
            journal = Journal(profile)
            cleanup.callback(journal.db.close)
            store = Endpoints(profile)
            server, cert = serve(profile, "127.0.0.1", 0, store, PhoneInbox(SimpleNamespace(j=journal)), lambda: None)
            cleanup.callback(server.server_close)
            cleanup.callback(server.shutdown)
            client = DeviceClient(f"https://127.0.0.1:{server.server_port}", cert)
            client.pair(store.invite("Voice test", "phone"))
            empty = BytesIO()
            with wave.open(empty, "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(b"")
            with patch("voice.transcribe", side_effect=RuntimeError("Unexpected transcription")) as transcribe:
                for label, body in (("empty", empty.getvalue()), ("interrupted", question[:-100])):
                    with self.subTest(recording=label):
                        with self.assertRaises(HTTPError) as rejected:
                            client.request("voice", raw=body)
                        self.assertEqual(rejected.exception.code, 400)
                self.assertEqual(transcribe.call_count, 0)

    def test_robot_mutes_locally_offline_and_updates_the_restarted_laptop(self):
        from threading import Event

        question = Path(__file__).parent / "fixtures" / "wake" / "question.wav"
        with ExitStack() as cleanup:
            profile = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
            app = App(tk.Tk(), profile)
            cleanup.callback(app.close)
            server, cert = app.start_endpoint("127.0.0.1", 0)
            port = server.server_port
            client = DeviceClient(f"https://127.0.0.1:{port}", cert)
            client.pair(app.endpoints.invite("Mute test", "robot"))
            delivery_failed = Event()
            request = client.request
            def observe(action, body=None, **options):
                try:
                    return request(action, body, **options)
                except OSError:
                    if action == "sensors" and body.get("muted"):
                        delivery_failed.set()
                    raise
            cleanup.enter_context(patch.object(client, "request", side_effect=observe))
            parent = tk.Toplevel(app.root)
            parent.app = app
            robot = VirtualRobot(parent, client)
            cleanup.callback(robot.destroy)

            def until(check):
                deadline = time.monotonic() + 10
                while not check() and time.monotonic() < deadline:
                    app.root.update()
                    time.sleep(.01)
                self.assertTrue(check(), robot.status.get())

            robot.mute_button.invoke()
            until(lambda: not robot.muted and not robot.busy)
            with patch("question_audio.launch", side_effect=lambda: launch(question)):
                robot.ptt.invoke()
            self.assertTrue(robot.rec.active)
            capture = robot.rec.question
            app.stop_endpoint()
            robot.mute_button.invoke()
            self.assertTrue(robot.muted)
            self.assertFalse(robot.rec.active)
            self.assertIsNotNone(capture.poll())
            self.assertTrue(robot.ptt.instate(["disabled"]))
            self.assertIn("muted", robot.sensor.get().lower())
            until(delivery_failed.is_set)
            self.assertTrue(robot.muted and not robot.rec.active)
            app.start_endpoint("127.0.0.1", port)
            until(lambda: client.request("state")["muted"])
            self.assertFalse(list(profile.rglob("*.wav")))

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

            with patch("question_audio.launch", side_effect=lambda: launch(question)), patch("macos.audio.play" if sys.platform == "darwin" else "winsound.PlaySound") as speaker:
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
