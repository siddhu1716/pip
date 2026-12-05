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
                from urllib.parse import parse_qs, urlsplit
                from endpoint_tls import fingerprint
                panel.name.insert(0, "Desk phone")
                panel.invite()
                self.assertTrue(panel.app_link.startswith("pip://pair?"))
                query = {key: value[0] for key, value in parse_qs(urlsplit(panel.app_link).query).items()}
                self.assertEqual(query["u"], f"https://127.0.0.1:{server.server_port}")
                self.assertEqual(query["f"], fingerprint(app.endpoint_service[1]))
                self.assertEqual(app.endpoints.pair(query["c"])["name"], "Desk phone")
                panel.stop()
                self.assertIsNone(app.endpoint_service)
                self.assertFalse(scope.instate(["disabled"]))
                scope.invoke()
                self.assertTrue(panel.lan.get())
            finally:
                app.close()
