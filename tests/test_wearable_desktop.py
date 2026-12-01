import sys
import tempfile
import unittest
from unittest.mock import Mock


@unittest.skipUnless(sys.platform == "win32", "Pip's desktop pet requires Windows")
class DesktopGesturesTest(unittest.TestCase):
    def test_revisit_and_shake_from_board(self):
        import tkinter as tk
        from buddy import App

        with tempfile.TemporaryDirectory() as data:
            root = tk.Tk()
            app = App(root, data)
            try:
                ident = app.library.link("https://example.org/clip", "Magnetic hinge")
                stick = Mock()
                stick.ready = True
                stick.port.port = "COM_TEST"
                stick.poll.side_effect = [["shake"], ["revisit"]]
                app.stick = stick
                app.poll_stick()
                self.assertEqual(app.mini.face.mood, "dizzy")
                app.poll_stick()
                self.assertEqual(app.book.select(), str(app.saves))
                self.assertEqual(app.saved.selected()["id"], ident)
                self.assertEqual(app.stick_status.get(), "Connected on COM_TEST")
            finally:
                app.close()
