import tempfile
import unittest
from pathlib import Path

from memory import Journal
from saved_items import SavedItems
from memory_archive import delete_save
from cloud_review import payload


class ContinuitySearchTest(unittest.TestCase):
    def test_provenance_filters_delete_and_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            lib=SavedItems(folder)
            a=lib.link("https://example.org/green","A removable hinge","Sprout")
            b=lib.message("A removable hinge sample","Lamp")
            self.assertEqual([r["id"] for r in lib.search("hinge",project="Sprout",kind="Link",since="2000-01-01")],[a])
            self.assertEqual(lib.search("hinge",since="2099-01-01"),[])
            self.assertIn("hinge",lib.search("hinge")[0]["why_matched"])
            lib.update_note(a,"A new shell")
            self.assertEqual([r["id"] for r in lib.search("hinge")],[b])
            with lib.connection() as db:
                db.execute("INSERT INTO save_vector VALUES(?,?,?)",(a,"fixture",bytes(8)))
            delete_save(lib,a)
            with lib.connection() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM save_vector").fetchone()[0],0)
            self.assertEqual(lib.search("shell"),[])

    def test_cloud_review_starts_with_just_current_question(self):
        self.assertEqual(payload("What is this?",[]),"What is this?")
        text=payload("How long?",["Selected hinge · 37 mm"])
        self.assertIn("Selected hinge",text)
        self.assertTrue(text.endswith("How long?"))
