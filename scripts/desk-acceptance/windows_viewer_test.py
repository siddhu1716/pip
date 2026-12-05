import unittest
from pathlib import Path

from windows_viewer import viewer_command


class ViewerReceiptTest(unittest.TestCase):
    def test_only_an_image_viewer_with_the_exact_original_counts(self):
        image = Path(r"C:\Library\ab12.png")
        self.assertTrue(viewer_command("mspaint.exe", f'mspaint.exe "{image}"', image))
        self.assertFalse(viewer_command("python.exe", f'python.exe "{image}"', image))
        self.assertFalse(viewer_command("OpenWith.exe", f'OpenWith.exe "{image}"', image))
        self.assertFalse(viewer_command("Photos.exe", f'Photos.exe "{image}.tmp"', image))


if __name__ == "__main__":
    unittest.main()
