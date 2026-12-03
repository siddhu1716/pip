from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest

from buddy import App
from endpoint_panel import EndpointPanel


class EndpointControlsTest(unittest.TestCase):
    def test_running_link_scope_and_reopening_the_controls(self):
        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(), Path(folder))
            try:
                server, _ = app.start_endpoint("127.0.0.1", 0)
                app.open_tab(app.phone)
                open_button = next(widget for widget in app.phone.winfo_children()
                                   if isinstance(widget, (tk.Button, ttk.Button))
                                   and widget.cget("text") == "Pair and manage devices…")
                open_button.invoke()
                panel, = [child for child in app.root.winfo_children() if isinstance(child, EndpointPanel)]
                controls = panel.winfo_children()[0]
                scope = next(child for child in controls.winfo_children() if isinstance(child, ttk.Checkbutton))
                self.assertIn(f"127.0.0.1:{server.server_port}", panel.address.get())
                self.assertTrue(scope.instate(["disabled"]))
                self.assertFalse(panel.lan.get())
                open_button.invoke()
                self.assertEqual([child for child in app.root.winfo_children() if isinstance(child, EndpointPanel)], [panel])
                panel.stop()
                self.assertIsNone(app.endpoint_service)
                self.assertFalse(scope.instate(["disabled"]))
                scope.invoke()
                self.assertTrue(panel.lan.get())
            finally:
                app.close()
