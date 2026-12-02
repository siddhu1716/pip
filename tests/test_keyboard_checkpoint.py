import ctypes
from ctypes import wintypes
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest

from buddy import App


class KeyboardCheckpointTest(unittest.TestCase):
    def test_tab_to_labelled_save_button_and_activate(self):
        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(),Path(folder))
            try:
                app.keyboard_desk()
                app.root.update()
                app.project.insert(0,"Bench")
                app.project.event_generate("<Tab>")
                app.root.update()
                self.assertIs(app.root.focus_get(),app.next_step)
                app.next_step.insert("1.0","Check the bracket.")
                app.next_step.event_generate("<Tab>")
                app.root.update()
                button = app.root.focus_get()
                self.assertEqual(button.cget("text"),"Save checkpoint")
                caption = ctypes.create_unicode_buffer(80)
                ctypes.windll.user32.GetWindowTextW(wintypes.HWND(button.winfo_id()),caption,len(caption))
                self.assertEqual(caption.value,"Save checkpoint")
                button.event_generate("<KeyPress-space>")
                button.event_generate("<KeyRelease-space>")
                deadline=time.monotonic()+2
                while time.monotonic()<deadline and not app.j.checkpoints("Bench"):
                    app.root.update()
                    time.sleep(.015)
                self.assertEqual(app.j.get("next"),"Check the bracket.")
            finally:
                app.close()
