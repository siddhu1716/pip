import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
import unittest
import wave

from wake_keyword import installed
from wake_voice import WakeListener


SAMPLES = Path(__file__).parent / "fixtures" / "wake"


@unittest.skipUnless(installed(), "Install the local English wake pack to run recorded speech acceptance.")
class KeywordTurnTest(unittest.TestCase):
    def test_both_phrases_and_similar_sounding_non_command(self):
        detector = SAMPLES.parents[2] / "wake_keyword.py"
        for clip, expected in (("hey-pip","wake"),("hello-pip","wake"),("hello-pete","missed")):
            with self.subTest(clip=clip):
                run=subprocess.run([sys.executable,str(detector),"--wave",str(SAMPLES/(clip+".wav"))],
                                   capture_output=True,encoding="utf-8",check=True,timeout=25)
                self.assertEqual([json.loads(line)["event"] for line in run.stdout.splitlines()],["ready",expected])

    def test_one_wake_hands_one_recorded_question_to_windows(self):
        events=Queue()
        listener=WakeListener(events)
        try:
            listener.start(wake_wave=SAMPLES/"hey-pip.wav",question_wave=SAMPLES/"question.wav")
            received=[]
            while len(received)<3:
                _,generation,(kind,text)=events.get(timeout=30)
                self.assertEqual(generation,listener.generation)
                if kind=="error" and "Install a working English speech language" in text:
                    self.skipTest(text)
                self.assertNotEqual(kind,"error",text)
                received.append((kind,text))
            self.assertEqual([kind for kind,_ in received],["ready","wake","question"])
            self.assertIn("leave off",received[-1][1].lower())
        finally:
            listener.stop()

    def test_stop_releases_detector_and_prepared_dictation(self):
        with tempfile.TemporaryDirectory() as folder:
            silence=Path(folder)/"quiet.wav"
            with wave.open(str(silence),"wb") as wav:
                wav.setparams((1,2,16000,0,"NONE","not compressed"))
                wav.writeframes(bytes(16000*2*60))
            events=Queue()
            listener=WakeListener(events)
            try:
                listener.start(wake_wave=silence,question_wave=SAMPLES/"question.wav")
                _,generation,(kind,text)=events.get(timeout=30)
                if kind=="error" and "Install a working English speech language" in text:
                    self.skipTest(text)
                self.assertEqual(kind,"ready",text)
                detector,dictation=listener.process,listener.question_process
                listener.stop()
                self.assertGreater(listener.generation,generation)
                self.assertIsNotNone(detector.poll())
                self.assertIsNotNone(dictation.poll())
            finally:
                listener.stop()

    def test_privacy_pause_cancels_desktop_wake_notifications(self):
        import time
        import tkinter as tk
        from unittest.mock import patch
        from buddy import App

        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(), Path(folder))
            try:
                start = app.wake.start
                with patch.object(app.wake, "start", side_effect=lambda: start(
                    wake_wave=SAMPLES / "hey-pip.wav", question_wave=SAMPLES / "question.wav"
                )):
                    app.wake_enabled.set(True)
                    app.configure_wake()
                    detector, question = app.wake.process, app.wake.question_process
                    self.assertIsNotNone(app.wake_poll_id)
                    app.toggle_capture_pause()
                    until = time.monotonic() + 1
                    while time.monotonic() < until:
                        app.root.update()
                        time.sleep(.01)
                    self.assertTrue(app.capture_paused())
                    self.assertIsNone(app.wake_poll_id)
                    self.assertTrue(app.wake_events.empty())
                    self.assertIsNotNone(detector.poll())
                    self.assertIsNotNone(question.poll())
                    self.assertFalse(app.awaiting_voice)
                    self.assertNotIn("I’m listening", app.pocket_message.get())
                    self.assertFalse(list(Path(folder).rglob("*.wav")))
            finally:
                app.close()
