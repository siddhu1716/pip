from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

import numpy as np

import mic_check
import wake_keyword as wake


SAMPLES = Path(__file__).parent / "fixtures" / "wake"


def opposed_input(clip):
    with wave.open(str(SAMPLES / (clip + ".wav")), "rb") as source:
        assert source.getsampwidth() == 2 and source.getnchannels() == 1
        frames = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
        # Halving leaves headroom for negating the most negative PCM16 value.
        left = frames // 2
        return source.getframerate(), np.column_stack((left, -left)).astype("<i2")


class MicrophoneBufferTest(unittest.TestCase):
    def test_driver_buffer_for_mac_and_two_detector_blocks_for_windows(self):
        for platform, expected in (("darwin", None), ("win32", 2 * wake.BLOCK)):
            mic = Mock()
            with self.subTest(platform=platform), patch.object(wake.sys, "platform", platform):
                wake.microphone_recorder(mic, wake.BLOCK)
                mic.recorder.assert_called_once_with(samplerate=wake.RATE, blocksize=expected)


class StereoMixTest(unittest.TestCase):
    def test_preserves_normal_stereo_and_silence(self):
        first = np.array([0.25, -0.25, 0.125, -0.125], dtype="float32")
        for other in (first, first / 2, np.zeros_like(first), np.roll(first, 2)):
            frames = np.column_stack((first, other))
            np.testing.assert_array_equal(wake.mono_input(frames), frames.mean(axis=1))
        near_opposed = np.column_stack((first, -0.8 * first))
        np.testing.assert_allclose(wake.mono_input(near_opposed), 0.9 * first)
        multichannel = np.column_stack((first, 0.5 * first, np.zeros_like(first)))
        np.testing.assert_array_equal(wake.mono_input(multichannel), multichannel.mean(axis=1))
        np.testing.assert_array_equal(wake.mono_input(np.zeros((4, 2), "f")), np.zeros(4))


@unittest.skipUnless(wake.installed(), "Install the local wake pack for stereo input acceptance.")
class StereoWakeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = wake.load_model()

    def test_file_and_microphone_check_agree_on_opposite_polarity(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, expected in (("hey-pip", True), ("hello-pip", True), ("hello-pete", False)):
                with self.subTest(clip=name):
                    rate, frames = opposed_input(name)
                    path = Path(tmp) / (name + ".wav")
                    with wave.open(str(path), "wb") as out:
                        out.setparams((2, 2, rate, 0, "NONE", "not compressed"))
                        out.writeframes(frames.tobytes())
                    self.assertEqual(wake.check_file(self.model, path) is not None, expected)
                    with patch.object(wake, "load_model", return_value=self.model), \
                         patch.object(wake, "emit") as events, patch("mic_check.time.sleep"):
                        mic_check.run_check(path)
                    status, peak = events.call_args.args
                    self.assertEqual(status, "match" if expected else "miss")
                    self.assertGreater(peak, -60)

    def test_wasapi_listener_and_meter_receive_the_same_channel_mix(self):
        rate, frames = opposed_input("hey-pip")
        self.assertEqual(rate, wake.RATE)
        blocks = frames.astype("float32") / 32768.0
        corrupt = np.zeros((wake.BLOCK, 2), dtype="float32")
        corrupt[0] = (np.nan, np.inf)
        corrupt[1, 0] = -np.inf
        packets = [corrupt] + [blocks[i:i + wake.BLOCK] for i in range(0, len(blocks), wake.BLOCK)]
        for run, result in ((lambda: wake.listen(self.model), "wake"), (mic_check.run_check, "match")):
            with self.subTest(event=result), patch("soundcard.default_microphone") as default, \
                 patch.object(wake, "load_model", return_value=self.model), patch.object(wake, "emit") as events:
                scope = default.return_value.recorder.return_value
                recorder = scope.__enter__.return_value
                recorder.record.side_effect = iter(packets)
                run()
                self.assertEqual(events.call_args.args[0], result)
                scope.__exit__.assert_called_once()
