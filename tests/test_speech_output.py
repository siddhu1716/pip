from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import pip_speech
from voice import spoken_wave


class SpeechOutputTest(unittest.TestCase):
    def test_damaged_optional_voice_falls_back_to_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            model = root / pip_speech.NAME
            model.write_bytes(b"incomplete portable voice model")
            config = model.with_suffix(".onnx.json")
            valid_config = {
                "audio": {"sample_rate": 22050},
                "espeak": {"voice": "en-us"},
                "inference": {}, "num_symbols": 256, "num_speakers": 1,
                "phoneme_id_map": {},
            }
            for description, content in (("incomplete config", "{"),
                                         ("incomplete ONNX", json.dumps(valid_config))):
                with self.subTest(description), patch.object(pip_speech, "voice_dir", return_value=root), \
                     patch.object(pip_speech, "_voice", None):
                    config.write_text(content, encoding="utf-8")
                    audio = spoken_wave("Pip is ready.", root)
                    with wave.open(BytesIO(audio)) as result:
                        self.assertGreater(result.getnframes(), result.getframerate() // 4)

    def test_unspeakable_reply_reports_no_audio(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(pip_speech, "voice_dir", return_value=Path(folder)):
            with self.assertRaisesRegex(ValueError, "speakable"):
                spoken_wave("   ", folder)

    def test_interrupted_synthesis_replaces_partial_reply(self):
        class InterruptedVoice:
            def synthesize_wav(self, text, wav, **options):
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(b"\0\0")
                raise RuntimeError("Interrupted voice inference")

        with tempfile.TemporaryDirectory() as folder, patch.object(pip_speech, "load_voice", return_value=InterruptedVoice()):
            audio = spoken_wave("Pip is ready.", folder)
            with wave.open(BytesIO(audio)) as result:
                frames = result.readframes(result.getnframes())
                self.assertGreater(result.getnframes(), result.getframerate() // 4)
                self.assertEqual(len(frames), result.getnframes() * result.getsampwidth() * result.getnchannels())
