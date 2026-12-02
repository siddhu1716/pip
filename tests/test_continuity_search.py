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

    def test_exact_link_and_image_name_respect_project_and_source(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            lib = SavedItems(folder)
            url = "https://sample.invalid/f2q/1261"
            target = lib.link(url, "Level entrance", "Concert", origin="Phone")
            lib.link("https://sample.invalid/f2q/1260", "Compare " + url, "Concert")
            hits = lib.search(url, project="Concert")
            self.assertEqual(hits[0]["id"], target)
            self.assertIn("exact URL", hits[0]["why_matched"])
            self.assertFalse(lib.search(url, project="Garden"))
            self.assertEqual([r["id"] for r in lib.search(url, origin="Phone")], [target])

            image = Path(folder) / "IMG_9721.png"
            Image.new("RGB", (80, 80), "white").save(image)
            target = lib.file(image, "Lunch menu", "Kitchen")
            lib.message("Print IMG_9721.png once.", "Kitchen")
            self.assertEqual(lib.search("img_9721.PNG", project="Kitchen")[0]["id"], target)
            self.assertFalse(lib.search("IMG_9721.png", kind="Link"))
