from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import wave

import numpy as np

from question_audio import BLOCK, RATE, input_blocks
from voice import transcribe


class StereoDictationTest(TestCase):
    def test_wired_channels_with_opposite_polarity_preserve_spoken_question(self):
        source = Path(__file__).parent / "fixtures" / "wake" / "question.wav"
        with wave.open(str(source)) as fixture:
            self.assertEqual(fixture.getparams()[:3], (1, 2, RATE))
            samples = np.frombuffer(fixture.readframes(fixture.getnframes()), dtype="<i2")
        mono = samples.astype("float32") / 32768.0
        stereo = np.column_stack((mono, -mono))
        output = BytesIO()
        with patch("soundcard.default_microphone") as mic, wave.open(output, "wb") as captured:
            recorder = mic.return_value.recorder.return_value.__enter__.return_value
            recorder.record.side_effect = (stereo[i:i + BLOCK] for i in range(0, len(stereo), BLOCK))
            captured.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            with input_blocks(None) as read:
                for i in range(0, len(stereo), BLOCK):
                    captured.writeframesraw(read())
        self.assertIn("leave off", transcribe(output.getvalue()).casefold())
