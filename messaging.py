"""Save and recall explicit shares in the paired owner's private Telegram chat."""
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from saved_items import IMAGES, VIDEOS, PRESENTATIONS, tokens
from phone_learning import AlreadyReceived, save_share

MAX_FILE = 20_000_000


def recall_words(message):
    text = message.get("text", "").strip()
    if message.get("forward_origin") or re.search(r"https?://", text, re.I):
        return None
    match = re.fullmatch(r"(?:(?:hey )?pip[, ]+)?(?:(?:can|could|would) you )?(?:please )?"
                         r"(?:/find|find|show(?: me)?|bring back|pull up|where (?:was|is)|what was)"
                         r"(?:\s+(.+?))?[?.!]*", text, re.I | re.S)
    return (match[1] or "") if match else None


class TelegramError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class TelegramClient:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]+:[\w-]{20,}",token,re.ASCII):
            raise ValueError("Use the full bot token from BotFather.")
        self.token = token
        self.bot = token.split(":",1)[0]

    def api(self, method, payload):
        req=Request("https://api.telegram.org/bot"+self.token+"/"+method,
                    data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
        try:
            with urlopen(req,timeout=20) as response:
                data=json.load(response)
            if data.get("ok"):
                return data["result"]
        except HTTPError as exc:
            raise TelegramError(f"Telegram returned HTTP {exc.code}. Check the bot token and any other polling client.", exc.code) from None
        except (OSError,URLError,ValueError):
            pass
        raise TelegramError("Telegram is unavailable. Pip will retry.")

    def download(self, file_id, folder, suffix):
        data=self.api("getFile",{"file_id":file_id})
        remote=data.get("file_path","")
        if not re.fullmatch(r"[\w./-]+",remote) or ".." in PurePosixPath(remote).parts or remote.startswith("/"):
            raise ValueError("Telegram sent an unsupported attachment path.")
        if data.get("file_size",0)>MAX_FILE:
            raise ValueError("Attachment exceeds the 20 MB inbox limit.")
        path=folder/("attachment"+suffix)
        try:
            with urlopen("https://api.telegram.org/file/bot"+self.token+"/"+remote,timeout=30) as stream, path.open("wb") as out:
                total=0
                while chunk:=stream.read(65536):
                    total+=len(chunk)
                    if total>MAX_FILE:
                        raise ValueError("Attachment exceeds the 20 MB inbox limit.")
                    out.write(chunk)
            if not total or (data.get("file_size") and total!=data["file_size"]):
                raise TelegramError("Incomplete attachment. Pip will retry.")
        except OSError:
            raise TelegramError("Could not download the attachment. Pip will retry.") from None
        return path


class TelegramInbox:
    def __init__(self, library, client):
        self.lib, self.client = library, client
        self.bot=client.bot
        self.paused=threading.Event()
        with library.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS telegram_pair
                       (bot TEXT PRIMARY KEY, owner INTEGER, code TEXT NOT NULL, cursor INTEGER NOT NULL DEFAULT 0,
                        seen REAL NOT NULL DEFAULT 0)""")
            db.execute("INSERT OR IGNORE INTO telegram_pair(bot,code) VALUES(?,?)",
                       (self.bot,secrets.token_urlsafe(14)))
            db.execute("""CREATE TABLE IF NOT EXISTS telegram_share(
                       bot TEXT NOT NULL, owner INTEGER NOT NULL, message_id INTEGER NOT NULL,
                       save_id TEXT NOT NULL REFERENCES saves(id) ON DELETE CASCADE,
                       body TEXT NOT NULL, filename TEXT NOT NULL, media_kind TEXT NOT NULL, file_id TEXT NOT NULL,
                       PRIMARY KEY(bot,owner,message_id))""")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='telegram_fts'").fetchone():
                db.execute("ALTER TABLE telegram_share ADD COLUMN attachment_text TEXT NOT NULL DEFAULT ''")
                db.execute("""UPDATE telegram_share SET attachment_text=coalesce(
                    (SELECT ocr FROM saves WHERE id=telegram_share.save_id), '') WHERE media_kind!=''""")
                db.execute("""CREATE VIRTUAL TABLE telegram_fts USING fts5(body,filename,attachment_text,
                    content='telegram_share',content_rowid='rowid')""")
                db.execute("""CREATE TRIGGER telegram_search_insert AFTER INSERT ON telegram_share BEGIN
                    INSERT INTO telegram_fts(rowid,body,filename,attachment_text)
                    VALUES(new.rowid,new.body,new.filename,new.attachment_text); END""")
                db.execute("""CREATE TRIGGER telegram_search_delete AFTER DELETE ON telegram_share BEGIN
                    INSERT INTO telegram_fts(telegram_fts,rowid,body,filename,attachment_text)
                    VALUES('delete',old.rowid,old.body,old.filename,old.attachment_text); END""")
                db.execute("INSERT INTO telegram_fts(telegram_fts) VALUES('rebuild')")
                import sqlite3
                if sqlite3.sqlite_version_info >= (3, 42, 0):
                    db.execute("INSERT INTO telegram_fts(telegram_fts,rank) VALUES('secure-delete',1)")
            db.execute("""CREATE TRIGGER IF NOT EXISTS telegram_search_update
                AFTER UPDATE OF body,filename,attachment_text ON telegram_share BEGIN
                INSERT INTO telegram_fts(telegram_fts,rowid,body,filename,attachment_text)
                VALUES('delete',old.rowid,old.body,old.filename,old.attachment_text);
                INSERT INTO telegram_fts(rowid,body,filename,attachment_text)
                VALUES(new.rowid,new.body,new.filename,new.attachment_text); END""")

    def state(self):
        with self.lib.connection() as db:
            return db.execute("SELECT * FROM telegram_pair WHERE bot=?",(self.bot,)).fetchone()

    def import_message(self, message, project="AIML"):
        owner, message_id = message["chat"]["id"], message["message_id"]
        with self.lib.connection() as db:
            existing = db.execute("SELECT save_id FROM telegram_share WHERE bot=? AND owner=? AND message_id=?",
                                  (self.bot, owner, message_id)).fetchone()
        if existing:
            return existing["save_id"]
        media = None
        kind = title = ""
        if message.get("photo"):
            media=max(message["photo"],key=lambda p:p["width"]*p["height"])
            suffix,title=".jpg","Telegram photo.jpg"
            kind = "photo"
        elif "document" in message or "video" in message:
            kind = "document" if "document" in message else "video"
            media=message.get("document") or message["video"]
            title=Path(media.get("file_name") or "Telegram video.mp4").name
            suffix=Path(title).suffix.lower()
            if suffix not in IMAGES | VIDEOS | PRESENTATIONS:
                raise ValueError("Send a photo, screenshot, video, PowerPoint or text.")
        def receipt(db, ident):
            # Search the attachment's own text. A private note merged on the desktop stays local.
            changed = db.execute("""INSERT OR IGNORE INTO telegram_share
                       (bot,owner,message_id,save_id,body,filename,media_kind,file_id,attachment_text)
                       SELECT ?,?,?,?,?,?,?,?,CASE WHEN ? THEN ocr ELSE '' END FROM saves WHERE id=?""",
                       (self.bot,owner,message_id,ident,body,title,kind,media["file_id"] if media else "", bool(media), ident)).rowcount
            if not changed:
                row = db.execute("SELECT save_id FROM telegram_share WHERE bot=? AND owner=? AND message_id=?",
                                 (self.bot,owner,message_id)).fetchone()
                raise AlreadyReceived(row[0])
        if media is None:
            body = message.get("text","").strip()
            if not body or body.startswith("/"):
                return None
            return save_share(self.lib, "Telegram", body, project, receipt=receipt)
        else:
            if media.get("file_size",0)>MAX_FILE:
                raise ValueError("Attachment exceeds the 20 MB inbox limit.")
            body = message.get("caption","")
            with tempfile.TemporaryDirectory() as tmp:
                path=self.client.download(media["file_id"],Path(tmp),suffix)
                return save_share(self.lib, "Telegram", body, project, attachment=path, name=title,receipt=receipt)

    def recall(self, owner, query):
        terms = tokens(query)
        wants_image = bool(re.search(r"\b(screenshots?|images?|photos?|pictures?)\b", query, re.I))
        wants_link = bool(re.search(r"\b(links?|reels?)\b", query, re.I))
        terms -= {"photo","photos","image","images","picture","pictures"}
        best = None
        best_score = 0
        with self.lib.connection() as db:
            sql = "SELECT s.* FROM telegram_share s WHERE bot=? AND owner=?"
            args = [self.bot, owner]
            if 0 < len(terms) <= 128:
                # Start with matching terms. The chat-first plan visits every message for this owner.
                sql = """SELECT s.* FROM telegram_fts CROSS JOIN telegram_share s ON s.rowid=telegram_fts.rowid
                         WHERE telegram_fts MATCH ? AND s.bot=? AND s.owner=?"""
                args.insert(0, " OR ".join('"' + term + '"' for term in sorted(terms)))
            shares = db.execute(sql + " ORDER BY message_id DESC", args)
            for share in shares:
                image = share["media_kind"] == "photo" or Path(share["filename"]).suffix.lower() in IMAGES
                if wants_image and not image:
                    continue
                if wants_link and not re.search(r"https?://", share["body"], re.I):
                    continue
                score = len(terms & tokens(" ".join((share["body"], share["filename"], share["attachment_text"]))))
                if not terms and (wants_image or wants_link):
                    score = 1
                if score > best_score:
                    best, best_score = share, score
                    if score >= len(terms):
                        break
        if best is None:
            return "sendMessage", {"text": "No matching share in this chat. Try asking “find my hinge screenshot” with a word you remember."}
        kind = best["media_kind"]
        if kind:
            return "send" + kind.capitalize(), {kind: best["file_id"], "caption": best["body"]}
        return "sendMessage", {"text": best["body"]}

    def reply(self, owner, method, data, notices):
        if self.paused.is_set():
            raise TelegramError("Telegram is paused.")
        try:
            self.client.api(method, {"chat_id": owner, **data})
        except TelegramError as error:
            if error.status not in (400, 403):
                raise
            notices.append("Telegram could not deliver the reply to the paired chat.")

    def poll(self,project="AIML"):
        state=self.state()
        # Telegram can pick a random update_id after a week of inactivity.
        cursor=state["cursor"] if time.time()-state["seen"]<6*86400 else 0
        updates=self.client.api("getUpdates",{"offset":cursor,"limit":12,"timeout":4,"allowed_updates":["message"]})
        saved=[]
        notices=[]
        for update in updates:
            if self.paused.is_set():
                break
            if update["update_id"] < cursor:
                continue
            message=update.get("message",{})
            chat=message.get("chat",{})
            owner=state["owner"]
            private=chat.get("type")=="private" and chat.get("id") == message.get("from",{}).get("id") and chat.get("id")
            if private and owner is None:
                pairing = message.get("text","").strip().removeprefix("/pair ")
                if secrets.compare_digest(pairing.encode(),state["code"].encode()):
                    owner=chat["id"]
                    notices.append("Telegram paired. Forward a link or photo to your bot.")
            elif private and chat["id"]==owner:
                try:
                    query = recall_words(message)
                    if query is not None:
                        method, data = self.recall(owner, query)
                        self.reply(owner, method, data, notices)
                    elif ident := self.import_message(message,project):
                        saved.append(ident)
                        self.reply(owner, "sendMessage", {"text": "Saved to Pip."}, notices)
                except ValueError as exc:
                    notices.append(str(exc))
            with self.lib.connection() as db:
                db.execute("UPDATE telegram_pair SET owner=?,cursor=?,seen=? WHERE bot=?",
                           (owner,update["update_id"]+1,time.time(),self.bot))
            state=self.state()
        if not self.paused.is_set():
            from phone_learning import process_pending
            _, pending = process_pending(self.lib)
            if pending:
                notices.append("Originals are saved. Pip will retry reading their contents.")
        return saved,notices
