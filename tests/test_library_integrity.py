from pathlib import Path
import sqlite3
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from memory_archive import export_library, import_library
from saved_items import SavedItems


class LibraryIntegrityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = SavedItems(self.root / "profile")
        self.original = self.root / "workbench.mp4"
        self.original.write_bytes(b"synthetic video fixture")
        self.backup = self.root / "library.zip"

    def test_desktop_preserves_good_backup_and_restores_original_with_local_edits(self):
        from buddy import App

        ident = self.library.file(self.original, note="First review", origin="Phone")
        app = App(tk.Tk(), self.library.dbpath.parent)
        self.addCleanup(app.close)
        app.open_tab(app.saves)

        def invoke(label, dialog):
            with patch("saves_ui.filedialog." + dialog, return_value=str(self.backup)):
                app.saved.memory_menu.invoke(label)
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                app.root.update()
                time.sleep(.01)
            self.assertFalse(app.busy)
            return app.status.get()

        self.assertIn("Exported 1", invoke("Export saved library…", "asksaveasfilename"))
        expected = self.backup.read_bytes()
        app.library.update_note(ident, "Keep my later edit")
        path = app.library.media / (ident + ".mp4")
        path.write_bytes(b"truncated")
        self.assertIn("Original media differs", invoke("Export saved library…", "asksaveasfilename"))
        self.assertEqual(self.backup.read_bytes(), expected)
        self.assertIn("Repaired 1 original file", invoke("Import saved library…", "askopenfilename"))
        self.assertEqual(path.read_bytes(), self.original.read_bytes())
        rows = app.library.search("later", origin="Phone")
        self.assertEqual([(r["id"], r["note"]) for r in rows], [(ident, "Keep my later edit")])
        self.assertEqual(invoke("Import saved library…", "askopenfilename"), "Imported 0 new saves.")

    def test_failed_media_capture_leaves_no_untracked_original_and_can_be_retried(self):
        with self.library.connection() as db:
            db.execute("""CREATE TRIGGER fail_save BEFORE INSERT ON saves
                BEGIN SELECT RAISE(ABORT, 'test write failure'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "test write failure"):
            self.library.file(self.original, origin="Phone")
        self.assertEqual(list(self.library.media.iterdir()), [])
        self.assertEqual(self.library.search(), [])
        with self.library.connection() as db:
            db.execute("DROP TRIGGER fail_save")
        ident = self.library.file(self.original, origin="Phone")
        self.assertEqual((self.library.media / (ident + ".mp4")).read_bytes(), self.original.read_bytes())

    def test_restore_rolls_back_repairs_and_new_originals_when_history_cannot_commit(self):
        ident = self.library.file(self.original, note="Recorded at desk")
        restored = SavedItems(self.root / "restored")
        restored.file(self.original, note="Later note", origin="Phone")
        second = self.root / "assembly.mp4"
        second.write_bytes(b"another synthetic video")
        other = self.library.file(second)
        export_library(self.library, self.backup)
        path = restored.media / (ident + ".mp4")
        path.write_bytes(b"local damaged bytes")
        with restored.connection() as db:
            db.execute("""CREATE TRIGGER fail_history BEFORE INSERT ON source_event
                BEGIN SELECT RAISE(ABORT, 'test restore failure'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "test restore failure"):
            import_library(restored, self.backup)
        self.assertEqual(path.read_bytes(), b"local damaged bytes")
        self.assertEqual(list(restored.media.iterdir()), [path])
        self.assertEqual([row["note"] for row in restored.search()], ["Later note"])
        with restored.connection() as db:
            db.execute("DROP TRIGGER fail_history")
        self.assertEqual(import_library(restored, self.backup), 1)
        self.assertEqual(path.read_bytes(), self.original.read_bytes())
        self.assertEqual((restored.media / (other + ".mp4")).read_bytes(), second.read_bytes())
