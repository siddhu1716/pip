"""The installed evidence must distinguish app screens, including stale captures."""
import unittest

from PIL import Image, ImageDraw
from windows import different_screens


class ScreenEvidenceTest(unittest.TestCase):
    def test_wait_for_the_content_area_to_change(self):
        work = Image.new("RGB", (900, 620), "#efebe7")
        cursor = work.copy()
        ImageDraw.Draw(cursor).ellipse((60, 60, 70, 70), fill="black")
        results = work.copy()
        ImageDraw.Draw(results).rectangle((100, 140, 800, 340), fill="#303339")
        self.assertFalse(different_screens(work, work))
        self.assertFalse(different_screens(work, cursor))
        self.assertTrue(different_screens(work, results))


if __name__ == "__main__":
    unittest.main()
