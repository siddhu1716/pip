import tempfile
import unittest
from pathlib import Path

from memory import Journal
from saved_items import SavedItems
from memory_archive import export_library, import_library, delete_save


class ArchiveAcceptance(unittest.TestCase):
    def test_legacy_profile_migration_and_source_deletion(self):
        import hashlib, sqlite3
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "journal.sqlite"
            ident = hashlib.sha256(b"note\0Decide tomorrow").hexdigest()
            with sqlite3.connect(path) as db, sqlite3.connect(root/"before.sqlite") as previous:
                db.execute("""CREATE TABLE saves(id TEXT PRIMARY KEY,kind TEXT,source TEXT,title TEXT,note TEXT,
                           project TEXT,ocr TEXT,added TEXT,visited TEXT DEFAULT '')""")
                db.execute("INSERT INTO saves VALUES(?,?,?,?,?,?,?,?,?)",
                           (ident,"Note","Decide tomorrow","Decide tomorrow","","Sprint","","2026-01-02",""))
                db.commit()
                db.backup(previous)
            db.close()
            previous.close()
            library = SavedItems(root)
            self.assertEqual(library.search("tomorrow")[0]["project"], "Sprint")
            self.assertTrue(delete_save(library, ident))
            with library.connection() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM source_event").fetchone()[0], 0)

    def test_fifty_originals_and_reasons_round_trip_without_credentials(self):
        import json, zipfile
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            first, second = SavedItems(base / "one"), SavedItems(base / "two")
            journal = Journal(base / "one")
            secret = journal.get("pair")
            journal.db.close()
            ids = [first.message(f"Part number {i} needs a brass collar", "Workbench") for i in range(47)]
            ids.append(first.link("https://example.org/hinge", "Fold flat", "Workbench"))
            for count in (1, 2):
                video = base / f"fixture-{count}.mp4"
                video.write_bytes(bytes([count]) * 128)
                ids.append(first.file(video, "Fit test", "Workbench"))
            backup = base / "saves.zip"
            self.assertEqual(export_library(first, backup), 50)
            with zipfile.ZipFile(backup) as archive:
                manifest = archive.read("library.json")
                self.assertNotIn(secret.encode(), manifest)
                self.assertEqual(len(json.loads(manifest)["saves"]), 50)
            self.assertEqual(import_library(second, backup), 50)
            self.assertEqual(import_library(second, backup), 0)
            self.assertEqual(first.search(), second.search())
            for ident in ids:
                delete_save(second, ident)
            self.assertEqual(second.search(), [])
            self.assertEqual(list(second.media.iterdir()), [])
            with second.connection() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM media_queue").fetchone()[0], 0)
            self.assertEqual(len(first.search()), 50)
