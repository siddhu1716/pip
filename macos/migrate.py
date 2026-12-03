"""One-time import of the native Mac preview into the desktop journal."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import hashlib
import sqlite3
import time
import uuid

from memory import Journal, now
from saved_items import SavedItems, split_link


def import_preview(directory, home):
    source = Path(directory) / "library.sqlite3"
    if not source.exists():
        return
    journal = Journal(home)
    with closing(journal.db) as db, closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as old:
        library = SavedItems(home)
        old.execute("BEGIN")
        db.execute("BEGIN IMMEDIATE")
        if journal.get("mac_preview_imported"):
            return
        with db:
            for ident, body in old.execute("SELECT id,body FROM saves ORDER BY id"):
                try:
                    url, rest = split_link(body)
                except ValueError:
                    url, rest = None, None
                if url and not rest:
                    key, title = library.link_info(url)
                    library.save_row(db, key, "Link", url, title, "", "", origin="Mac preview")
                else:
                    key = hashlib.sha256(("note\0" + body).encode()).hexdigest()
                    library.save_row(db, key, "Note", body, body.splitlines()[0][:72], "", "", origin="Mac preview")
            checkpoint = old.execute("SELECT project,step FROM checkpoint WHERE id=1").fetchone()
            if checkpoint and not journal.get("project"):
                project, step = checkpoint
                db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)", (("project",project),("next",step)))
                journal._checkpoint_version(uuid.uuid4().hex, project, now(), step)
                journal._event("Checkpoint", step, project)
            if old.execute("SELECT 1 FROM sqlite_master WHERE name='focus_sessions'").fetchone():
                for project, step, start, deadline, end in old.execute(
                        "SELECT project,step,started,deadline,ended FROM focus_sessions ORDER BY id"):
                    def event(at, text):
                        stamp = datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds")
                        db.execute("INSERT INTO events(uid,time,kind,body,project) VALUES(?,?,'Focus',?,?)",
                                   (uuid.uuid4().hex,stamp,text,project))
                    event(start, "Started · " + step)
                    if end is not None or deadline <= time.time():
                        event(end if end is not None else deadline, "Finished · " + step)
                    elif not journal.get("focus_since"):
                        stamp = datetime.fromtimestamp(start).astimezone().isoformat(timespec="seconds")
                        db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?)",
                                       (("focus_since", stamp), ("focus_deadline", str(deadline))))
            db.execute("INSERT INTO settings VALUES('mac_preview_imported','1')")
        journal.export()
