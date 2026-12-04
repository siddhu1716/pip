"""Portable saved artefacts. Credentials and unrelated journal records stay in the profile."""

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

FIELDS = ("id", "kind", "source", "title", "note", "project", "ocr", "added", "visited", "analysis")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def media_name(row):
    from saved_items import IMAGES, VIDEOS, PRESENTATIONS
    formats = {"Image": IMAGES, "Video": VIDEOS, "Presentation": PRESENTATIONS}
    if row["kind"] in formats:
        name = row["source"]
        suffix = Path(name).suffix
        allowed = formats[row["kind"]]
        if suffix not in allowed or name != row["id"] + suffix:
            raise ValueError("Invalid original media name in saved library.")
        return name


def validate(lib, row):
    if not isinstance(row, dict) or any(not isinstance(row.get(k), str) for k in FIELDS):
        raise ValueError("Incomplete saved item.")
    if not DIGEST.fullmatch(row["id"]):
        raise ValueError("Invalid saved item ID.")
    if media_name(row):
        return
    if row["kind"] == "Link":
        from saved_items import split_link
        url, extra = split_link(row["source"])
        if extra or url != row["source"]:
            raise ValueError("Invalid original link.")
        expected, _ = lib.link_info(url)
    elif row["kind"] == "Note":
        expected = hashlib.sha256(("note\0" + row["source"]).encode()).hexdigest()
    else:
        raise ValueError("Unknown saved item type.")
    if expected != row["id"]:
        raise ValueError("Saved item does not match its ID.")


def copy_original(source, target, ident):
    digest = hashlib.sha256()
    while chunk := source.read(1024 * 1024):
        digest.update(chunk)
        target.write(chunk)
    if digest.hexdigest() != ident:
        raise ValueError("Original media differs from its saved ID.")


def install_original(staged, destination, ident, rollback):
    """Publish verified bytes under the SQLite write lock, keeping repairs reversible."""
    if destination.exists():
        with destination.open("rb") as original:
            if hashlib.file_digest(original, "sha256").hexdigest() == ident:
                return False
        previous = staged.with_name(staged.name + ".previous")
        shutil.copyfile(destination, previous)
        os.replace(staged, destination)
        rollback.callback(os.replace, previous, destination)
    else:
        os.replace(staged, destination)
        rollback.callback(destination.unlink, missing_ok=True)
    return True


def export_library(lib, destination):
    destination = Path(destination)
    if destination.resolve().is_relative_to(lib.dbpath.parent.resolve()):
        raise ValueError("Choose an export destination outside Pip’s profile.")
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".part", delete=False) as f:
        tmp = Path(f.name)
    try:
        with lib.connection() as db, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as bundle:
            db.execute("BEGIN IMMEDIATE")
            rows = [dict(r) for r in db.execute("SELECT " + ",".join(FIELDS) + " FROM saves ORDER BY rowid")]
            for row in rows:
                name = media_name(row)
                if name:
                    with (lib.media / name).open("rb") as original, bundle.open(
                        "media/" + name, "w", force_zip64=True
                    ) as archived:
                        copy_original(original, archived, row["id"])
            sources = [dict(r) for r in db.execute("SELECT artefact,origin,recorded_at FROM source_event")]
            bundle.writestr("library.json", json.dumps({"format": 1, "saves": rows, "sources": sources}, ensure_ascii=False))
        os.replace(tmp, destination)
        return len(rows)
    finally:
        tmp.unlink(missing_ok=True)


def import_library(lib, source):
    imported, _ = restore_library(lib, source)
    return imported


def restore_library(lib, source):
    try:
        with zipfile.ZipFile(source) as bundle, tempfile.TemporaryDirectory(dir=lib.media) as directory:
            stage = Path(directory)
            info = bundle.getinfo("library.json")
            if info.file_size > 128 * 1024 * 1024:
                raise ValueError("Saved-library manifest is too large.")
            manifest = json.loads(bundle.read(info))
            if not isinstance(manifest, dict) or manifest.get("format") != 1 or not isinstance(manifest.get("saves"), list):
                raise ValueError("Unsupported saved-library format.")
            rows = manifest["saves"]
            sources = manifest.get("sources", [])
            if not isinstance(sources, list):
                raise ValueError("Invalid source history.")
            seen = set()
            for row in rows:
                validate(lib, row)
                if row["id"] in seen:
                    raise ValueError("Duplicate ID in saved library.")
                seen.add(row["id"])
                name = media_name(row)
                if name:
                    with bundle.open("media/" + name) as src, (stage / name).open("wb") as out:
                        copy_original(src, out, row["id"])
            count = 0
            repaired = 0
            with lib.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                with ExitStack() as rollback:
                    for row in rows:
                        name = media_name(row)
                        existing = db.execute("SELECT id,kind,source FROM saves WHERE id=?", (row["id"],)).fetchone()
                        existing_name = media_name(existing) if existing else None
                        if existing and bool(name) != bool(existing_name):
                            raise ValueError("A saved ID belongs to a different kind of item in this profile.")
                        if name:
                            dest = lib.media / (existing_name or name)
                            installed = install_original(stage / name, dest, row["id"], rollback)
                            if existing and installed:
                                repaired += 1
                        if existing:
                            continue
                        db.execute("INSERT INTO saves(" + ",".join(FIELDS) + ") VALUES(" + ",".join("?" for _ in FIELDS) + ")",
                                   tuple(row[f] for f in FIELDS))
                        if row["kind"] == "Link" and not row["analysis"]:
                            db.execute("INSERT OR IGNORE INTO media_queue(id) VALUES(?)", (row["id"],))
                        count += 1
                    for entry in sources:
                        if not isinstance(entry, dict) or any(not isinstance(entry.get(k), str)
                                for k in ("artefact","origin","recorded_at")) or entry["artefact"] not in seen:
                            raise ValueError("Invalid source history.")
                        db.execute("INSERT OR IGNORE INTO source_event VALUES(?,?,?)",
                                   (entry["artefact"], entry["origin"], entry["recorded_at"]))
                    lib.fill_missing_origins(db)
                    db.commit()
                    rollback.pop_all()
            return count, repaired
    except (zipfile.BadZipFile, KeyError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("This file is not a complete Pip saved-library export.") from error


def recover_deletions(lib, db):
    for folder in (lib.media, lib.dbpath.parent / "phone-view"):
        if folder.is_symlink() or folder.resolve() != folder.absolute():
            continue
        for path in folder.glob(".deleting-*"):
            name = path.name.removeprefix(".deleting-")
            if db.execute("SELECT 1 FROM saves WHERE source=? AND kind IN ('Image','Video','Presentation')", (name,)).fetchone():
                os.replace(path, folder / name)
            else:
                path.unlink(missing_ok=True)


def delete_save(lib, ident):
    with lib.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM saves WHERE id=?", (ident,)).fetchone()
        if not row:
            return False
        name = media_name(row)
        original = lib.media / name if name else None
        with ExitStack() as rollback:
            moved = []
            view = lib.dbpath.parent / "phone-view"
            copies = [original] if original else []
            if name and view.is_dir() and view.resolve() == view.absolute():
                copies.append(view / name)
            for copy in copies:
                if copy.exists():
                    staged = copy.with_name(".deleting-" + name)
                    os.replace(copy, staged)
                    rollback.callback(os.replace, staged, copy)
                    moved.append(staged)
            db.execute("DELETE FROM media_queue WHERE id=?", (ident,))
            db.execute("DELETE FROM saves WHERE id=?", (ident,))
            db.commit()
            rollback.pop_all()
        for staged in moved:
            staged.unlink(missing_ok=True)
        return True
