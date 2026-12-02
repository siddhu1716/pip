from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "The floating pet uses Windows input")
class PocketChatTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from buddy import App
        self.home=TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root=tk.Tk()
        self.app=App(self.root,Path(self.home.name))
        self.addCleanup(self.app.close)
        self.app.actions.provider.set("codex")
        from cloud_review import payload
        preview = patch("buddy.review_cloud_request", side_effect=lambda parent,mode,q,image,lib:
                        payload(q,[lib.describe(item) for item in lib.search(q,limit=2)]))
        preview.start()
        self.addCleanup(preview.stop)
        self.pet=self.app.mini
        self.pet.quick_chat()
        self.panel=self.pet.panel
        self.panel.write()
        self.root.update()

    def finish(self):
        deadline=time.monotonic()+8
        while self.app.busy and time.monotonic()<deadline:
            self.root.update()
            time.sleep(.02)
        self.assertFalse(self.app.busy)

    def test_click_drag_and_draft(self):
        self.app.pocket_draft.set("unsent question")
        event=SimpleNamespace(x_root=80,y_root=90)
        self.pet.press(event)
        self.pet.release(event)
        self.assertFalse(self.panel.visible)
        self.pet.press(event)
        self.pet.drag(SimpleNamespace(x_root=102,y_root=95))
        self.pet.release(event)
        self.assertFalse(self.panel.visible)
        self.pet.press(event)
        self.pet.release(event)
        self.assertEqual(self.panel.mode,"tools")
        self.assertTrue(self.panel.visible)
        self.panel.write()
        self.assertEqual(self.panel.entry.get(),"unsent question")
        self.assertEqual(self.root.state(),"withdrawn")

    def test_ask_find_and_errors_stay_in_the_popover(self):
        app=self.app
        app.library.message("The Pip tag goes on the wood stand.")
        with patch("buddy.ask_codex",return_value="On the wood stand.") as model:
            app.pocket_draft.set("Where does the Pip tag go?")
            self.panel.submit()
            self.assertEqual(app.pocket_message.get(),"Thinking…")
            self.panel.dismiss()
            self.finish()
            self.pet.quick_chat(write=True)
            self.assertIn("wood stand",model.call_args.args[0])
            self.assertEqual(app.pocket_message.get(),"On the wood stand.")
        with patch("buddy.ask_codex",side_effect=ValueError("Sign in to continue.")):
            app.pocket_draft.set("Try again")
            self.panel.submit()
            self.finish()
            self.assertEqual(app.pocket_message.get(),"Sign in to continue.")
        app.pocket_draft.set("/find wood")
        self.panel.submit()
        self.assertIn("wood stand",app.pocket_message.get())
        self.assertEqual(self.root.state(),"withdrawn")

    def test_local_recall_opens_the_answered_note_then_clears_a_stale_match(self):
        app = self.app
        app.actions.provider.set("local")
        app.j.set("router_enabled", "on")
        app.library.message("Dovetail jig clearance is 12 mm.")
        app.library.message("Vellum cover is 7 mm.")
        for query, expected in (("/find vellum", "Vellum cover is 7 mm."),
                                ("Do you have the note I kept about dovetail?", "Dovetail jig clearance is 12 mm.")):
            app.pocket_draft.set(query)
            self.panel.submit()
            self.finish()
            self.assertIn("Open found original", app.pocket_message.get())
            self.panel.menu.invoke("Open found original")
            self.assertEqual(app.pocket_message.get(), expected)
        app.pocket_draft.set("Do you have the screenshot I saved about zebralight?")
        self.panel.submit()
        self.finish()
        self.assertEqual(app.pocket_message.get(), "No matching saves.")
        self.panel.menu.invoke("Open found original")
        self.assertEqual(app.pocket_message.get(), "Find a saved item first.")

    def test_voice_stop_cancel_and_clipboard(self):
        app=self.app
        path=Path(self.home.name)/"sample.wav"
        def start(_):
            app.rec.path=path
        def stop():
            app.rec.path=None
            return path
        with patch.object(app.rec,"start",side_effect=start),patch.object(app.rec,"stop",side_effect=stop), \
             patch.object(app.rec,"cancel",side_effect=stop) as cancel,patch("buddy.transcribe",return_value="What now?"), \
             patch("buddy.ask_codex",return_value="Try the tag.") as model,patch("buddy.speak") as speaker:
            self.panel.voice()
            self.assertTrue(self.panel.listening)
            self.panel.dismiss()
            cancel.assert_called_once()
            model.assert_not_called()
            self.pet.quick_chat()
            self.panel.voice()
            self.panel.voice()
            self.finish()
            speaker.assert_called_once_with("Try the tag.")
            self.assertEqual(app.pocket_message.get(),"Try the tag.")
        with patch.object(app.saved.frame,"clipboard_get",return_value="https://example.org/pip"):
            self.panel.menu.invoke(0)
        self.assertEqual(app.pocket_message.get(),"Saved to Pip.")
        self.assertEqual(len(app.library.search("example.org")),1)
        self.assertEqual(self.root.state(),"withdrawn")
