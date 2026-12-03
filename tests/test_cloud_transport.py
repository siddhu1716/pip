import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from PIL import Image
from buddy import App


@unittest.skipUnless(sys.platform == "win32", "Pip's desktop controls run on Windows")
class CloudPreviewTransportTest(unittest.TestCase):
    def test_provider_receives_only_what_the_desktop_preview_approved(self):
        receipts = []

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                receipts.append(body["messages"])
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"Received the question."}}]}\n\ndata: [DONE]\n\n')

            def log_message(self, *_):
                pass

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        receiver = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        self.addCleanup(receiver.server_close)
        thread = threading.Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(receiver.shutdown)
        url = f"http://127.0.0.1:{receiver.server_port}/v1/chat/completions"
        with tempfile.TemporaryDirectory() as folder, patch("brain.CLOUD", url), patch.dict(
            os.environ, {"OPENAI_API_KEY": "local-test-fixture", "NO_PROXY": "127.0.0.1"}
        ):
            app = App(tk.Tk(), Path(folder))
            try:
                app.actions.provider.set("openai")
                app.j.checkpoint("Unselected project", "Private checkpoint marker.")
                app.library.message("The marquetry allowance is 2 mm.")
                app.library.message("Private marquetry quote from the supplier.")
                app.mini.quick_chat(write=True)
                app.root.update()
                question = "What does this marquetry diagram show?"
                previews = []

                def submit(action, select=False):
                    def choose():
                        dialog = next(w for w in app.root.winfo_children()
                                      if isinstance(w, tk.Toplevel) and w.title() == "Review online request")
                        try:
                            controls = list(widgets(dialog))
                            if select:
                                next(w for w in controls if isinstance(w, ttk.Checkbutton)
                                     and "allowance is 2 mm" in w.cget("text")).invoke()
                            view = next(w for w in controls if isinstance(w, tk.Text))
                            previews.append(view.get("1.0", "end-1c"))
                            next(w for w in controls if isinstance(w, ttk.Button) and w.cget("text") == action).invoke()
                        finally:
                            if dialog.winfo_exists():
                                dialog.destroy()
                    app.pocket_draft.set(question)
                    app.root.after(30, choose)
                    app.mini.panel.submit()
                    deadline = time.monotonic() + 8
                    while app.busy and time.monotonic() < deadline:
                        app.root.update()
                        time.sleep(.01)
                    self.assertFalse(app.busy)

                app.actions.region = Image.new("RGB", (32, 18), (16, 118, 74))
                submit("Keep local")
                self.assertFalse(receipts)
                submit("Send to OpenAI API")
                submit("Send to OpenAI API", select=True)
                self.assertEqual(len(receipts), 2)
                self.assertEqual(previews[:2], [question, question])
                self.assertIn("allowance is 2 mm", previews[2])
                for index, messages in enumerate(receipts):
                    self.assertEqual(len(messages), 1)
                    self.assertEqual(messages[0]["role"], "user")
                    content = messages[0]["content"]
                    self.assertEqual(content[0], {"type": "text", "text": previews[index + 1]})
                    self.assertNotIn("Private", content[0]["text"])
                parts = receipts[0][0]["content"]
                self.assertEqual(len(parts), 2)
                encoded = parts[1]["image_url"]["url"].split(",", 1)[1]
                with Image.open(BytesIO(base64.b64decode(encoded))) as decoded:
                    self.assertEqual(decoded.size, (32, 18))
                    self.assertLess(max(abs(a-b) for a,b in zip(decoded.convert("RGB").getpixel((3, 3)), (16,118,74))), 6)
                self.assertEqual(len(receipts[1][0]["content"]), 1)
                self.assertEqual(app.pocket_message.get(), "Received the question.")
            finally:
                app.close()
