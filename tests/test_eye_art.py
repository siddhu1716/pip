import unittest
from pathlib import Path
from struct import unpack_from

from wearable_link import MOODS


class EyeArtworkTest(unittest.TestCase):
    def test_firmware_art_covers_the_protocol_and_fits_the_screen(self):
        root = Path(__file__).resolve().parents[1]
        data = (root/"wearable"/"pip-stick"/"eyes.bin").read_bytes()
        magic, w, h, frames, moods = unpack_from("<4sBBBB", data)
        self.assertEqual(magic, b"EYE1")
        self.assertEqual(w % 8, 0)
        self.assertLessEqual(w, 240)
        self.assertLessEqual(h, 135)
        stride = w*h//8
        start = 8 + 16*moods
        self.assertEqual(len(data), start + moods*frames*stride)
        names, sequences = set(), set()
        for index in range(moods):
            name, ms = unpack_from("<12sH2x", data, 8+16*index)
            self.assertGreater(ms, 0)
            names.add(name.rstrip(b"\0").decode())
            left = start+index*frames*stride
            sequence = data[left:left+frames*stride]
            sequences.add(sequence)
            pictures = {sequence[j:j+stride] for j in range(0,len(sequence),stride)}
            self.assertGreater(len(pictures), 1, name)
            self.assertNotIn(bytes(stride), pictures)
        self.assertEqual(names, MOODS)
        self.assertEqual(len(sequences), len(MOODS))
