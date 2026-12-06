"""Create a disposable old Windows Pip profile through the legacy storage APIs."""
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
import runpy
import sqlite3
import sys
from contextlib import closing

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from memory import Journal
from saved_items import SavedItems


def checksums(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


@dataclass
class LegacyProfile:
    folder: Path
    image_bytes: bytes
    digest: str
    original_hashes: dict
    queries: list
    note_body: str
    project = "Desk lamp"
    step = "Measure the brass hinge"
    title = "Retaining plate detail"
    reason = "Reuse the copper plate spacing"
    origins = ("Windows Desk", "Phone companion")
    note_query = "waxed linen | Open question"

    @classmethod
    def create(cls, folder):
        folder.mkdir()
        rows, _ = runpy.run_path(str(REPO / "tests/fixtures/continuity_corpus.py"))["corpus"]()
        library = SavedItems(folder)
        queries = []
        note_body = None
        for index, (project, text) in enumerate(rows[:199]):
            library.message(text, project, origin="Windows Desk")
            # Each timing checks for a unique, literal result drawn from the
            # frozen corpus. Semantic ranking quality has a separate benchmark.
            if index % 4 == 0:
                queries.append((text.split(" ", 1)[1].split(".", 1)[0], text[:72]))
            if cls.note_query in text:
                note_body = text
        assert len(queries) == 50 and note_body is not None
        image = (REPO / "apps/desktop/src-tauri/icons/32x32.png").read_bytes()
        digest = hashlib.sha256(image).hexdigest()
        media = library.media / f"{digest}.png"
        media.write_bytes(image)
        for origin in cls.origins:
            library.store(digest, "Image", media.name, cls.title, cls.reason, cls.project, origin=origin)
        journal = Journal(folder)
        try:
            journal.checkpoint(cls.project, "Check the lamp hinge")
            journal.checkpoint(cls.project, cls.step)
        finally:
            journal.db.close()
        with library.connection() as db:
            assert db.execute("SELECT count(*) FROM saves").fetchone()[0] == 200
        return cls(folder, image, digest, checksums(folder), queries, note_body)

    def materialized(self):
        profile = Path(os.environ["APPDATA"]) / "app.pipcompanion.desk"
        paths = list((profile / "legacy-media").glob(f"*/view/{self.digest}.png"))
        if len(paths) > 1:
            raise AssertionError(f"Expected one managed imported viewer copy, found {paths}")
        return paths[0] if paths else None

    def verify_unchanged(self, folder=None):
        assert checksums(folder or self.folder) == self.original_hashes, "The old Pip profile changed"

    def verify_backup(self):
        profile = Path(os.environ["APPDATA"]) / "app.pipcompanion.desk"
        copies = list((profile / "legacy-backups").glob("*/journal.sqlite"))
        assert len(copies) == 1, "Expected one retained backup of the synthetic legacy journal"
        backup = copies[0]
        with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert db.execute("SELECT count(*) FROM saves").fetchone() == (200,)
            origins = db.execute("SELECT origin FROM source_event WHERE artefact=?", (self.digest,))
            assert {row[0] for row in origins} == set(self.origins)
            versions = db.execute("SELECT id,supersedes_id,next_step FROM project_checkpoint ORDER BY rowid").fetchall()
            assert len(versions) == 2 and versions[1][1:] == (versions[0][0], self.step)
        assert (backup.parent / "saved-media" / f"{self.digest}.png").read_bytes() == self.image_bytes
