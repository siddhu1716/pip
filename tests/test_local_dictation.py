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
from endpoint_robot import DeviceClient
import local_dictation
from question_audio import launch
from voice import SpeechCancellation, transcribe


QUESTION = Path(__file__).parent / "fixtures" / "wake" / "question.wav"


class LocalDictationTest(unittest.TestCase):
    def test_fallback_for_unavailable_model_failed_worker_and_long_recordings(self):
        with patch("voice.powershell", return_value="Windows answer") as windows:
            with patch("local_dictation.installed", return_value=False):
                self.assertEqual(transcribe(QUESTION, engine="whisper"), "Windows answer")
            with patch("local_dictation.installed", return_value=True), \
                 patch("local_dictation.recognize", side_effect=RuntimeError("Bad model")) as whisper:
                self.assertEqual(transcribe(QUESTION, engine="whisper"), "Windows answer")
                with BytesIO() as buffer:
                    with wave.open(buffer, "wb") as recording:
                        recording.setparams((1, 2, 16000, 0, "NONE", "PCM"))
                        recording.writeframes(bytes((30 * 16000 + 1) * 2))
                    self.assertEqual(transcribe(buffer.getvalue(), engine="whisper"), "Windows answer")
                self.assertEqual(whisper.call_count, 1)
            self.assertEqual(windows.call_count, 3)

    def test_cancelled_or_silent_question_never_falls_through_to_windows(self):
        cancellation = SpeechCancellation()
        def cancelled(*args):
            cancellation.cancel()
            raise RuntimeError("Worker stopped")
        with patch("local_dictation.installed", return_value=True), \
             patch("voice.powershell", side_effect=AssertionError("Unexpected second recognizer")):
            with patch("local_dictation.recognize", side_effect=cancelled):
                self.assertEqual(transcribe(QUESTION, cancellation, engine="whisper"), "")
            with BytesIO() as silent:
                with wave.open(silent, "wb") as recording:
                    recording.setparams((1, 2, 16000, 0, "NONE", "PCM"))
                    recording.writeframes(bytes(32000))
                with self.assertRaisesRegex(ValueError, "no speech"):
                    transcribe(silent.getvalue(), engine="whisper")

    @unittest.skipUnless(local_dictation.installed(), "Install Pip's optional English Whisper pack.")
    def test_desktop_menu_and_paired_robot_use_local_whisper(self):
        with ExitStack() as cleanup:
            home = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
            app = App(tk.Tk(), home)
            cleanup.callback(app.close)
            def until(ready):
                deadline = time.monotonic() + 45
                while not ready() and time.monotonic() < deadline:
                    app.root.update()
                    time.sleep(.02)
                self.assertTrue(ready(), app.status.get())

            app.open_tab(app.saves)
            self.assertEqual(app.saved.dictation_choice.get(), "windows")
            app.saved.dictation_menu.invoke(1)
            until(lambda: app.j.get("dictation_engine") == "whisper")

            # Both application paths must decode the fixture with the selected
            # model. The endpoint can still use Windows to synthesize its reply.
            from voice import powershell
            def forbid_windows_asr(script, *args, **kwargs):
                if "DictationGrammar" in script:
                    raise AssertionError("A Whisper question went to Windows dictation.")
                return powershell(script, *args, **kwargs)

            with patch("voice.powershell", side_effect=forbid_windows_asr), \
                 patch("question_audio.launch", side_effect=lambda: launch(QUESTION)):
                app.open_tab(app.chat)
                app.dict_button.invoke()
                time.sleep(2.25)
                app.dict_button.invoke()
                until(lambda: "Transcribing question" not in app.busy)
                self.assertEqual(app.question.get().strip().casefold().rstrip(".?"), "where did i leave off")
                app.aloud_button.invoke()
                time.sleep(.25)
                app.aloud_button.invoke()
                until(lambda: app.question_speech.process is not None)
                worker = app.question_speech.process
                app.toggle_capture_pause()
                until(lambda: "Transcribing question" not in app.busy)
                self.assertIsNotNone(worker.poll())
                self.assertEqual(app.reply, "")
                app.toggle_capture_pause()
                app.j.checkpoint("Bench", "Measure the hinge.")
                server, cert = app.start_endpoint("127.0.0.1", 0)
                client = DeviceClient(f"https://127.0.0.1:{server.server_port}", cert)
                client.pair(app.endpoints.invite("Whisper test", "robot"))
                client.request("sensors", {"muted": False, "camera": False})
                audio = client.request("voice", raw=QUESTION.read_bytes(), timeout=45)
                with wave.open(BytesIO(audio), "rb") as reply:
                    self.assertGreater(reply.getnframes(), reply.getframerate() // 4)
                until(lambda: "hinge" in app.reply.lower())
            app.saved.dictation_menu.invoke(0)
            self.assertEqual(app.j.get("dictation_engine"), "windows")
            self.assertFalse(list(home.rglob("*.wav")))
