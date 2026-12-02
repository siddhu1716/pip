"""Receive-only Telegram inbox. Only the paired user's private chat can add to the library."""
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from saved_items import IMAGES, VIDEOS

MAX_FILE = 20_000_000


class TelegramError(Exception):
    pass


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
            raise TelegramError(f"Telegram returned HTTP {exc.code}. Check the bot token and any other polling client.") from None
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
            db.execute("""CREATE TABLE IF NOT EXISTS telegram_pair
                       (bot TEXT PRIMARY KEY, owner INTEGER, code TEXT NOT NULL, cursor INTEGER NOT NULL DEFAULT 0,
                        seen REAL NOT NULL DEFAULT 0)""")
            db.execute("INSERT OR IGNORE INTO telegram_pair(bot,code) VALUES(?,?)",
                       (self.bot,secrets.token_urlsafe(14)))

    def state(self):
        with self.lib.connection() as db:
            return db.execute("SELECT * FROM telegram_pair WHERE bot=?",(self.bot,)).fetchone()

    def import_message(self, message, project):
        if message.get("photo"):
            media=max(message["photo"],key=lambda p:p["width"]*p["height"])
            suffix,title=".jpg","Telegram photo.jpg"
        elif "document" in message or "video" in message:
            media=message.get("document") or message["video"]
            title=Path(media.get("file_name") or "Telegram video.mp4").name
            suffix=Path(title).suffix.lower()
            if suffix not in IMAGES|VIDEOS:
                raise ValueError("Send a photo, screenshot, video or text.")
        else:
            text=message.get("text","").strip()
            if not text or text.startswith("/"):
                return None
            return self.lib.message(text,project,origin="Telegram")
        if media.get("file_size",0)>MAX_FILE:
            raise ValueError("Attachment exceeds the 20 MB inbox limit.")
        with tempfile.TemporaryDirectory() as tmp:
            path=self.client.download(media["file_id"],Path(tmp),suffix)
            return self.lib.file(path,message.get("caption",""),project,title=title,origin="Telegram")

    def poll(self,project):
        state=self.state()
        # Telegram can pick a random update_id after a week of inactivity.
        cursor=state["cursor"] if time.time()-state["seen"]<6*86400 else 0
        updates=self.client.api("getUpdates",{"offset":cursor,"limit":12,"timeout":4,"allowed_updates":["message"]})
        saved=[]
        notices=[]
        for update in updates:
            if self.paused.is_set():
                break
            message=update.get("message",{})
            chat=message.get("chat",{})
            owner=state["owner"]
            private=chat.get("type")=="private" and chat.get("id") == message.get("from",{}).get("id") and chat.get("id")
            if private and owner is None:
                if secrets.compare_digest(message.get("text","").encode(),("/pair "+state["code"]).encode()):
                    owner=chat["id"]
                    notices.append("Telegram paired. Forward a link or photo to your bot.")
            elif private and chat["id"]==owner:
                try:
                    ident=self.import_message(message,project)
                    if ident: saved.append(ident)
                except ValueError as exc:
                    notices.append(str(exc))
            with self.lib.connection() as db:
                db.execute("UPDATE telegram_pair SET owner=?,cursor=?,seen=? WHERE bot=?",
                           (owner,update["update_id"]+1,time.time(),self.bot))
            state=self.state()
        return saved,notices
