import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import tempfile
import time
import tkinter as tk
import unittest

from buddy import App
from accessible_windows import _widgets


class KeyboardCheckpointTest(unittest.TestCase):
    def run_windows_client(self, app, journey):
        script = Path(__file__).parent / "fixtures" / "checkpoint_accessibility.ps1"
        user = ctypes.windll.user32
        user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        user.GetAncestor.restype = wintypes.HWND
        hwnd = user.GetAncestor(app.root.winfo_id(), 2)
        with subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script), str(hwnd), journey], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as client:
            deadline = time.monotonic() + 35
            while client.poll() is None and time.monotonic() < deadline:
                app.root.update()
                time.sleep(.01)
            if client.poll() is None:
                client.kill()
            self.assertEqual(client.wait(), 0, client.stdout.read().decode(errors="replace"))

    def test_windows_automation_searches_and_reads_a_save(self):
        before = set(_widgets)
        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(), Path(folder))
            try:
                ident = app.library.message("A copper bracket for the hinge", project="Bench")
                app.open_tab(app.saves)
                app.saved.show_item(ident)
                app.root.update()
                self.run_windows_client(app, "Search")
                self.assertEqual(app.saved.query.get(), "zirconium")
                self.assertFalse(app.saved.found)
                self.assertEqual(len(app.library.search("copper bracket")), 1)
            finally:
                app.close()
            self.assertEqual(set(_widgets), before)

    def test_windows_automation_edits_and_saves_a_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(), Path(folder))
            try:
                app.keyboard_desk()
                app.root.update()
                self.run_windows_client(app, "Checkpoint")
                deadline = time.monotonic() + 3
                while not app.j.checkpoints("Bench accessibility") and time.monotonic() < deadline:
                    app.root.update()
                    time.sleep(.015)
                self.assertEqual(app.j.get("project"), "Bench accessibility")
                self.assertEqual(app.j.get("next"), "Inspect the fit of the hinge.")
            finally:
                app.close()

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
