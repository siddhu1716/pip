"""The personal collection of links, screenshots and video files explicitly sent to Pip."""
import sys
from contextlib import closing, contextmanager, ExitStack
from datetime import datetime
import hashlib
import json
from pathlib import Path
import queue
import re
import sqlite3
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit, urlunsplit

from memory import now
from slide_text import PRESENTATIONS, slide_text

IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".heic", ".heif"}
VIDEOS = {".mov", ".mp4", ".m4v", ".webm"}
SUPPORTED = IMAGES | VIDEOS | PRESENTATIONS | {".txt"}
# Phone transports save the original first. phone_learning.process_pending reads it later.
# The Desk's phone inbox and its receipt index list these same origins in this order.
PHONE_ORIGINS = ("iMessage", "Telegram", "Phone app")
STOP = set("a an and are as at be by about did do does for from find how i in is it me my of on or pip please remember saved saves save show something that the this to was what what's where which with you your reel reels screenshot screenshots link links file files clip".split())


def split_link(shared):
    match = re.search(r'https?://[^\s<>"\x00-\x1f]+', shared.strip(), re.I)
    if not match:
        raise ValueError("Paste a web link, or use Add files for a screenshot or video.")
    url = match.group().rstrip(".,;")
    parts = urlsplit(url)
    if not parts.hostname or parts.username is not None or "\\" in parts.netloc:
        raise ValueError("Use a web link starting with https:// or http:// and a host name.")
    remainder = (shared.strip()[:match.start()] + shared.strip()[match.end():]).strip()
    return url, remainder


class OcrWorker:
    """Reads screenshot text through one PowerShell process instead of starting one per image.

    Most of a one-shot read was PowerShell start-up and loading Windows OCR. The worker
    exits after a minute without requests or when this Python process closes its input.
    """

    def __init__(self, idle=60, timeout=35):
        self.idle, self.timeout = idle, timeout
        self.lock = threading.Lock()
        self.proc = self.replies = None
        self.generation = 0

    def read(self, path):
        with self.lock:
            self.generation += 1
            if self.proc is None or self.proc.poll() is not None:
                self.stop()
                self.start()
            try:
                self.proc.stdin.write(json.dumps(str(path)) + "\n")
                self.proc.stdin.flush()
                line = self.replies.get(timeout=self.timeout)
            except queue.Empty:
                self.stop(kill=True)
                raise subprocess.TimeoutExpired("capture.ps1 Serve", self.timeout) from None
            except OSError:
                self.stop(kill=True)
                raise
            if line is None:
                self.stop(kill=True)
                raise subprocess.SubprocessError("Windows OCR stopped unexpectedly.")
            idle = threading.Timer(self.idle, self.close_if_idle, (self.generation,))
            idle.daemon = True
            idle.start()
        reply = json.loads(line)
        if "error" in reply:
            raise subprocess.SubprocessError(reply["error"])
        return reply["text"].strip()

    def start(self):
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
                "-File", str(Path(__file__).with_name("capture.ps1")), "Serve"]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        self.replies = queue.Queue()
        threading.Thread(target=self.forward, args=(self.proc.stdout, self.replies), daemon=True).start()

    @staticmethod
    def forward(stream, replies):
        with stream:
            for line in stream:
                replies.put(line)
        replies.put(None)

    def close_if_idle(self, generation):
        with self.lock:
            if generation == self.generation:
                self.stop()

    def stop(self, kill=False):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            if kill:
                proc.kill()
            proc.stdin.close()
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()


OCR = OcrWorker()


def windows_capture(mode, path):
    if sys.platform == "darwin":
        from macos.desktop import capture
        return capture(mode, path)
    if mode == "OCR":
        return OCR.read(path)
    args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
            "-File", str(Path(__file__).with_name("capture.ps1")), mode, str(path)]
    return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=35,
                          creationflags=subprocess.CREATE_NO_WINDOW, check=True).stdout.strip()


def tokens(text):
    return {word for word in re.findall(r"\w+", text.casefold()) if word not in STOP}


class SavedItems:
    def __init__(self, home):
        self.dbpath = Path(home) / "journal.sqlite"
        self.media = Path(home) / "saved-media"
        self.media.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS saves (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL,
                    title TEXT NOT NULL, note TEXT NOT NULL, project TEXT NOT NULL,
                    ocr TEXT NOT NULL, added TEXT NOT NULL, visited TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS inbox_files (
                    path TEXT PRIMARY KEY, size INTEGER NOT NULL, modified INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_save (
                    project TEXT PRIMARY KEY, day TEXT NOT NULL,
                    pick TEXT NOT NULL REFERENCES saves(id) ON DELETE CASCADE
                );
            """)

            db.execute("CREATE TABLE IF NOT EXISTS media_queue(id TEXT PRIMARY KEY, next_try REAL DEFAULT 0, attempts INTEGER DEFAULT 0)")
            db.execute("BEGIN IMMEDIATE")
            if "analysis" not in {field[1] for field in db.execute("PRAGMA table_info(saves)")}:
                db.execute("ALTER TABLE saves ADD COLUMN analysis TEXT NOT NULL DEFAULT ''")
            db.execute("""CREATE TABLE IF NOT EXISTS source_event(
                artefact TEXT NOT NULL REFERENCES saves(id) ON DELETE CASCADE,
                origin TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(artefact,origin))""")
            db.execute("DROP INDEX IF EXISTS phone_receipt_time")
            db.execute("""CREATE INDEX IF NOT EXISTS phone_receipt_by_origin ON source_event(julianday(recorded_at),artefact)
                WHERE origin IN ('iMessage','Telegram','Phone app')""")
            # Old versions assigned every new save to the desktop, including phone saves.
            db.execute("DROP TRIGGER IF EXISTS save_source")
            self.fill_missing_origins(db)
            from memory_archive import recover_deletions
            recover_deletions(self, db)
            from retrieval import setup
            setup(db)
            from phone_learning import setup as setup_phone_learning
            setup_phone_learning(db)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.dbpath, timeout=12)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db

    @staticmethod
    def fill_missing_origins(db):
        db.execute("""INSERT INTO source_event(artefact,origin,recorded_at)
            SELECT id,'Pip',added FROM saves WHERE NOT EXISTS
            (SELECT 1 FROM source_event WHERE artefact=saves.id)""")

    def save_row(self, db, ident, kind, source, title, note, project, ocr="", added="", *, origin="Pip"):
        old = db.execute("SELECT note,project FROM saves WHERE id=?", (ident,)).fetchone()
        recorded_at = added or now()
        note = note.strip()
        if old:
            notes = old["note"].splitlines()
            additions = [line for line in note.splitlines() if line and line not in notes]
            db.execute("UPDATE saves SET note=?,project=? WHERE id=?",
                       ("\n".join(notes + additions), old["project"] or project, ident))
        else:
            db.execute("INSERT INTO saves(id,kind,source,title,note,project,ocr,added) VALUES(?,?,?,?,?,?,?,?)",
                       (ident,kind,source,title,note,project,ocr,recorded_at))
            if kind == "Link":
                db.execute("INSERT OR IGNORE INTO media_queue(id) VALUES(?)",(ident,))
        db.execute("INSERT OR IGNORE INTO source_event(artefact,origin,recorded_at) VALUES(?,?,?)",
                   (ident, origin, recorded_at))
        if origin in PHONE_ORIGINS:
            db.execute("INSERT OR IGNORE INTO phone_work(save_id) VALUES(?)", (ident,))
        return ident

    def store(self, *values, origin="Pip", on_save=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            ident = self.save_row(db,*values,origin=origin)
            if on_save is not None:
                on_save(db, ident)
            return ident

    def link_info(self, url):
        parts = urlsplit(url)
        title = parts.hostname + (parts.path.rstrip("/") if parts.path != "/" else "")
        # Instagram exports sometimes use /p/ even when the shared URL uses /reel/.
        post = re.fullmatch(r"/(?:p|reels?|tv)/([A-Za-z0-9_-]+)/?",parts.path)
        if parts.hostname in {"instagram.com","www.instagram.com","m.instagram.com"} and post:
            canonical = "https://www.instagram.com/p/" + post[1]
        else:
            canonical = urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, parts.fragment))
        ident = hashlib.sha256(canonical.encode()).hexdigest()
        return ident, title

    def link(self, shared, note="", project="", *, origin="Pip", on_save=None):
        url, caption = split_link(shared)
        ident, title = self.link_info(url)
        return self.store(ident, "Link", url, title, "\n".join(filter(None,[caption,note.strip()])), project, origin=origin, on_save=on_save)

    def message(self, text, project="", *, note="", origin="Pip", on_save=None):
        text = text.strip()
        if not text or len(text) > 65536:
            raise ValueError("Send a message of 1 to 65,536 characters.")
        if re.search(r"https?://", text, re.I):
            try:
                split_link(text)
            except ValueError:
                pass  # Text that only mentions a web address stays readable as a note.
            else:
                return self.link(text, note=note, project=project, origin=origin, on_save=on_save)
        ident = hashlib.sha256(("note\0" + text).encode()).hexdigest()
        return self.store(ident,"Note",text,text.splitlines()[0][:72],note,project,origin=origin,on_save=on_save)

    def instagram_export(self, path):
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        records = data.get("saved_saved_media") if isinstance(data, dict) else None
        if not isinstance(records,list):
            raise ValueError("Choose saved_posts.json from an Instagram Saved items JSON export.")
        ids, skipped = [], 0
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in records:
                try:
                    saved = row["string_map_data"]["Saved on"]
                    url, _ = split_link(saved["href"])
                    if urlsplit(url).hostname not in {"instagram.com","www.instagram.com","m.instagram.com"}:
                        raise ValueError("Unknown host")
                    ident, title = self.link_info(url)
                except (AttributeError, TypeError, ValueError, KeyError):
                    skipped += 1
                    continue
                creator = row.get("title")
                note = f"Saved from {creator}" if isinstance(creator,str) and creator.strip() else ""
                try:
                    added = datetime.fromtimestamp(int(saved["timestamp"])).astimezone().isoformat(timespec="seconds")
                except (TypeError,ValueError,KeyError,OSError,OverflowError):
                    added = ""
                ids.append(self.save_row(db,ident,"Link",url,title,note,"",added=added,origin="Instagram export"))
        return ids,skipped

    def file(self, path, note="", project="", title=None, *, origin="Pip", on_save=None):
        path = Path(path)
        ext = path.suffix.lower()
        if ext not in SUPPORTED:
            raise ValueError(f"Unsupported file type for {path.name}.")
        if ext == ".txt":
            if path.stat().st_size > 262144:
                raise ValueError("A shared-link text file must be under 256 KB.")
            return self.link(path.read_text(encoding="utf-8-sig"), note, project, origin=origin,on_save=on_save)
        digest = hashlib.sha256()
        # Read a single snapshot. Only publish to the library after the full copy succeeds.
        before = path.stat()
        if not before.st_size:
            raise ValueError(f"{path.name} is empty.")
        with tempfile.TemporaryDirectory(dir=self.media) as directory:
            temp = Path(directory) / "original.part"
            with temp.open("wb") as out:
                with path.open("rb") as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(chunk)
                        out.write(chunk)
            after = path.stat()
            if (before.st_size,before.st_mtime_ns) != (after.st_size,after.st_mtime_ns):
                raise OSError(f"{path.name} is still changing. Try again when the transfer finishes.")
            ident = digest.hexdigest()
            with self.connection() as db:
                existing = db.execute("SELECT source FROM saves WHERE id=?", (ident,)).fetchone()
            kind = "Presentation" if ext in PRESENTATIONS else "Image" if ext in IMAGES else "Video"
            ocr = ""
            phone_share = origin in PHONE_ORIGINS
            if kind == "Presentation" and not existing and not phone_share:
                ocr = slide_text(temp, ext)
            if kind == "Image" and not existing and not phone_share:
                try:
                    ocr = windows_capture("OCR", temp)
                except (subprocess.SubprocessError, OSError):
                    pass  # The original and its note remain available without an OCR language or compatible codec.
            from memory_archive import install_original, media_name
            with self.connection() as db, ExitStack() as rollback:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT id,kind,source FROM saves WHERE id=?", (ident,)).fetchone()
                name = media_name(row) if row else ident + ext
                if not name:
                    raise ValueError("This media ID already belongs to a different kind of save.")
                dest = self.media / name
                self.save_row(db, ident, kind, dest.name, title or path.name, note, project, ocr, origin=origin)
                if on_save is not None:
                    on_save(db, ident)
                install_original(temp, dest, ident, rollback)
                db.commit()
                rollback.pop_all()
            return ident

    def clipboard_image(self, note, project):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "screenshot.png"
            try:
                windows_capture("Clipboard", path)
            except subprocess.SubprocessError as exc:
                raise ValueError("Copy a screenshot or a web link first.") from exc
            title = datetime.now().strftime("Screenshot %Y-%m-%d %H.%M.%S.png")
            return self.file(path, note, project, title)

    def scan(self, folder, project):
        folder = Path(folder)
        if not folder.is_dir():
            raise OSError("The shared folder is unavailable. Check its sync or choose another inbox.")
        imported, failed = [], []
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in SUPPORTED or not path.is_file() or path.name.startswith((".", "~")):
                continue
            try:
                stat = path.stat()
                sig = (str(path),stat.st_size,stat.st_mtime_ns)
                with self.connection() as db:
                    if db.execute("SELECT 1 FROM inbox_files WHERE path=? AND size=? AND modified=?", sig).fetchone():
                        continue
                ident = self.file(path, project=project, origin="Shared folder")
                with self.connection() as db:
                    db.execute("INSERT OR REPLACE INTO inbox_files VALUES(?,?,?)", sig)
                imported.append(ident)
            except (OSError, ValueError) as exc:
                failed.append(f"{path.name}: {exc}")
        return imported, failed

    def search(self, query="", limit=120, *, project="", kind="", since="", semantic=False, origin="", unassigned_only=False, topic=None, phone_only=False):
        from retrieval import search
        return search(self, query, limit, project, kind, since, semantic, origin, unassigned_only=unassigned_only, topic=topic, phone_only=phone_only)

    def related(self, query):
        rows = self.search(query, limit=3)
        return "\n\n".join(self.describe(r,900) for r in rows)

    def describe(self, item, text_limit=2500):
        lines = [item["title"]]
        if item.get("why_matched"):
            lines.append("Matched by " + item["why_matched"] + ".")
        if item.get("added"):
            lines.append("Saved " + item["added"][:10])
        if item["note"]:
            lines.append("Why saved: " + item["note"])
        if item["project"]:
            lines.append("Project: " + item["project"])
        if item.get("analysis"):
            lines.append("Preview: " + item["analysis"][:text_limit])
        if item["ocr"]:
            label = {"Presentation": "Slide text: ", "Video": "Clip transcript: "}.get(item["kind"], "Text read from image: ")
            lines.append(label + item["ocr"][:text_limit])
        if item["kind"] != "Note":
            lines.append(item["source"] if item["kind"] == "Link" else str(self.media / item["source"]))
        else:
            lines.append(item["source"][:text_limit])
        return "\n".join(lines)

    def update_note(self, ident, note):
        with self.connection() as db:
            db.execute("UPDATE saves SET note=? WHERE id=?", (note.strip(),ident))

    def revisit(self, project, *, day=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if day:
                previous = db.execute("""SELECT s.* FROM saves s JOIN daily_save d ON d.pick=s.id
                                         WHERE d.project=? AND d.day=?""", (project, day)).fetchone()
                if previous:
                    return dict(previous)
            item = db.execute("""SELECT * FROM saves ORDER BY (project=? AND project!='') DESC,
                                 visited ASC,added ASC,rowid ASC LIMIT 1""", (project,)).fetchone()
            if item:
                db.execute("UPDATE saves SET visited=? WHERE id=?",
                           (datetime.now().isoformat(timespec="microseconds"), item["id"]))
                if day:
                    db.execute("INSERT OR REPLACE INTO daily_save VALUES(?,?,?)", (project, day, item["id"]))
                return dict(item)
