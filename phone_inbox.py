"""Desktop wiring for personal phone capture. Tokens stay under the Windows user's DPAPI key."""
import sys
import base64
import ctypes
from ctypes import wintypes
import os
import threading
import time

from messaging import TelegramClient, TelegramError, TelegramInbox


def protect(value, decrypt=False):
    if sys.platform == "darwin":
        from macos.credentials import protect as mac_protect
        return mac_protect(value, decrypt)
    class Blob(ctypes.Structure):
        _fields_=[("size",wintypes.DWORD),("data",ctypes.c_void_p)]

    raw=base64.b64decode(value,validate=True) if decrypt else value.encode("utf-8")
    buf=ctypes.create_string_buffer(raw)
    source=Blob(len(raw),ctypes.cast(buf,ctypes.c_void_p))
    result=Blob()
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,
                 ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL
    if not fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(result)):
        raise ValueError("Windows could not access the saved bot credential. Pair again.")
    try:
        out=ctypes.string_at(result.data,result.size)
        return out.decode("utf-8") if decrypt else base64.b64encode(out).decode("ascii")
    finally:
        free=ctypes.windll.kernel32.LocalFree
        free.argtypes=[ctypes.c_void_p]
        free.restype=ctypes.c_void_p
        free(result.data)


class PhoneInbox:
    def __init__(self, app):
        self.app=app
        self.display_changed = threading.Condition()
        active = bool(app.j.get("focus_since"))
        self.display_state = (active, "focus" if active else "idle")
        self.worker=False
        self.next_poll=0
        self.bot=None
        self.message=""
        self.secret_file=app.j.home/"telegram.dpapi"
        if app.j.get("telegram_enabled")=="on":
            try:
                token=os.environ.get("PIP_TELEGRAM_TOKEN") or protect(self.secret_file.read_text(),True)
                self.bot=TelegramInbox(app.library,TelegramClient(token))
            except (OSError,ValueError):
                self.message="Telegram needs pairing again on this Windows account."

    def update_display(self, focus, mood):
        with self.display_changed:
            state = (focus, "focus" if focus else mood)
            if state != self.display_state:
                self.display_state = state
                self.display_changed.notify_all()

    def wait_for_display(self, previous, stopping):
        with self.display_changed:
            self.display_changed.wait_for(lambda: stopping.is_set() or self.display_state != previous, timeout=4)
            return self.display_state

    def pair(self):
        if self.bot is None:
            from tkinter import simpledialog
            token=os.environ.get("PIP_TELEGRAM_TOKEN") or simpledialog.askstring(
                "Connect Telegram","Paste the token from your own @BotFather bot.",show="*",parent=self.app.root)
            if not token:
                return
            try:
                client=TelegramClient(token.strip())
                if not os.environ.get("PIP_TELEGRAM_TOKEN"):
                    blob=protect(token.strip())
                    temp=self.secret_file.with_suffix(".new")
                    temp.write_text(blob,encoding="ascii")
                    os.replace(temp,self.secret_file)
                self.bot=TelegramInbox(self.app.library,client)
                self.app.j.set("telegram_enabled","on")
            except (ValueError,OSError) as exc:
                self.app.tell(exc)
                return
        state=self.bot.state()
        if state["owner"]:
            return self.app.tell("Paired. Forward a message, photo or reel to your personal bot.")
        self.app.copy(state["code"])
        self.next_poll=0
        self.app.tell("Pairing code copied. Paste it in your bot’s private chat, then share an item.")

    def pause(self):
        self.app.j.set("telegram_enabled","off")
        if self.bot:
            self.bot.paused.set()
        self.bot=None
        self.app.tell("Telegram receiving paused.")

    def poll(self):
        if self.bot is None or self.worker or time.monotonic()<self.next_poll:
            return
        self.worker=True
        bot, project=self.bot,self.app.j.get("phone_learning_project") or "AIML"
        def receive():
            try:
                result=(*bot.poll(project),False)
            except (TelegramError,OSError) as exc:
                result=([],[str(exc)],True)
            except Exception:
                result=([],["Could not save a Telegram update. Pip will retry."],True)
            self.app.events.put(("telegram",bot,result))
        threading.Thread(target=receive,daemon=True).start()

    def received(self, bot, result):
        self.worker=False
        if self.bot is not bot:
            return
        items,notices,failed=result
        self.next_poll=time.monotonic()+(30 if failed else 1)
        if items:
            self.arrived()
        if notices:
            self.message=notices[-1]
            self.app.tell(self.message)

    def arrived(self):
        self.app.saved.refresh()
        self.app.refresh_save_hint()
        self.app.react("happy")
        self.app.tell("Received from your phone and saved locally.")

    def respond(self, action, body, *, origin="Phone"):
        from brain import stream_reply
        from voice import transcribe, spoken_wave
        from io import BytesIO
        from tempfile import TemporaryDirectory
        import wave
        if action=="overview":
            import json
            with self.app.library.connection() as db:
                settings=dict(db.execute("SELECT key,value FROM settings WHERE key IN ('project','next','focus_since','edge_dock')"))
                count=db.execute("SELECT count(*) FROM saves").fetchone()[0]
            return json.dumps({"companion":"Pip","project":settings.get("project",""),
                               "next":settings.get("next",""),"saved":count,"focus":bool(settings.get("focus_since")),
                               "docked":settings.get("edge_dock")=="on","mood":getattr(self.app,"device_expression","idle")})
        if action=="control":
            command=body.decode("utf-8")
            if command not in ("wave","dock","undock"):raise ValueError("Unknown desktop control.")
            self.app.events.put(("pet_control","",command))
            return {"wave":"Wave requested.","dock":"Dock requested.","undock":"Undock requested."}[command]
        if action=="state":
            with self.app.library.connection() as db:
                row=db.execute("SELECT value FROM settings WHERE key='focus_since'").fetchone()
            return "focus" if row and row[0] else getattr(self.app,"device_expression","idle")
        if action=="voice":
            with TemporaryDirectory() as directory:
                try:
                    with wave.open(BytesIO(body),"rb") as audio:
                        if audio.getnchannels()!=1 or audio.getframerate()!=16000 or audio.getsampwidth()!=2:
                            raise ValueError("Expected 16 kHz mono PCM")
                        frames = audio.getnframes()
                        if not frames or frames > len(body) // 2 or len(audio.readframes(frames + 1)) != frames * 2:
                            raise ValueError("The voice recording is empty or incomplete.")
                except (wave.Error, EOFError) as error:
                    raise ValueError("Invalid WAV") from error
                with self.app.library.connection() as db:
                    setting = db.execute("SELECT value FROM settings WHERE key='dictation_engine'").fetchone()
                words = transcribe(body, engine=setting[0] if setting else "windows")
                return spoken_wave(self.respond("ask",words.encode("utf-8"),origin=origin),directory)
        words=body.decode("utf-8").strip()
        if not words: raise ValueError("Enter a question.")
        lib=self.app.library
        with lib.connection() as db:
            setting=db.execute("SELECT value FROM settings WHERE key='semantic_enabled'").fetchone()
        semantic=bool(setting and setting[0]=="on")
        if action=="search":
            return "\n\n".join(lib.describe(item,400) for item in lib.search(words,limit=4,semantic=semantic)) or "No matching saves."
        from mail_brief import intent, render
        if mode := intent(words):
            try:
                data = self.app.mail.store.refresh(self.app.j.home)
            except (OSError, ValueError) as error:
                cached = self.app.mail.store.read()
                return str(error) + ("\n\nLast successful check\n" + render(cached, mode) if cached else "")
            self.app.events.put(("mail_updated", "", data))
            return render(data, mode)
        from conversation import checkpoint_reply, companion_prompt, chat_capture, greeting
        with lib.connection() as db:
            context=dict(db.execute("SELECT key,value FROM settings WHERE key IN ('project','next')"))
        project = context.get("project", "")
        capture = chat_capture(words)
        if capture:
            ident = lib.message(capture, project, origin=origin)
            self.app.events.put(("phone_save", "", ident))
            answer = "Saved that link in Pip."
        else:
            answer = greeting(words) or checkpoint_reply(words, project, context.get("next", "")) or stream_reply(companion_prompt(lib, words,semantic=semantic))
        self.app.events.put(("remote_turn",words,answer))
        return answer

    def capture(self, path, note=''):
        with self.app.library.connection() as db:
            setting=db.execute("SELECT value FROM settings WHERE key='project'").fetchone()
        project=setting[0] if setting else ""
        if path.suffix==".txt":
            ident=self.app.library.message(path.read_text(encoding="utf-8-sig"),project,note=note,origin="Phone")
        else:
            with path.open("rb") as stream:
                head=stream.read(12)
            if ((path.suffix==".png" and not head.startswith(b"\x89PNG\r\n\x1a\n")) or
                (path.suffix==".jpg" and not head.startswith(b"\xff\xd8\xff"))):
                raise ValueError("Share a PNG or JPEG image.")
            if path.suffix in (".mp4",".mov") and head[4:8]!=b"ftyp":
                raise ValueError("Share an MP4 video.")
            ident=self.app.library.file(path,note=note,project=project,title="Phone capture"+path.suffix,origin="Phone")
        self.app.events.put(("phone_save","",ident))
