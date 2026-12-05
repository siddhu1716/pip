"""Private HTTPS endpoint shared by the phone controller and robot simulator."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie, CookieError
import json
from pathlib import Path
import sqlite3
import ssl
import tempfile
import threading
from urllib.parse import urlsplit

from endpoint_store import DeviceLimit
from endpoint_tls import context

WEB=Path(__file__).with_name("phone_web")
STATIC={"/":("index.html","text/html; charset=utf-8"),"/phone.js":("phone.js","text/javascript"),
        "/phone.css":("phone.css","text/css"),"/pip-theme.css":("pip-theme.css","text/css"),"/manifest.webmanifest":("manifest.webmanifest","application/manifest+json"),
        "/sw.js":("sw.js","text/javascript"),"/sprout.png":("sprout.png","image/png")}
# What a paired phone can ask of a laptop. Pip Desk offers a subset.
PHONE_FEATURES=("capture","search","ask","focus","state","voice","approvals")
ROUTES={"/v1/capture":"capture","/v1/save":"capture","/v1/image":"capture","/v1/search":"search","/v1/ask":"ask",
        "/v1/focus":"focus","/v1/state":"state","/v1/voice":"voice","/v1/approvals":"approvals","/v1/review":"approvals"}
# The phone apps' share formats, with the original phone receiver's size limits.
CAPTURE_TYPES={"text/plain":(".txt",262144),"text/uri-list":(".txt",262144),"image/png":(".png",16*1024*1024),
               "image/jpeg":(".jpg",16*1024*1024),"video/mp4":(".mp4",64*1024*1024),"video/quicktime":(".mov",64*1024*1024)}


def serve(home,host,port,store,inbox,focus_changed,features=None):
    tls,certificate=context(home,host)
    inference=threading.BoundedSemaphore(1)
    display_waiters = threading.BoundedSemaphore(8)
    stopping = threading.Event()

    class PairedServer(ThreadingHTTPServer):
        def shutdown(self):
            stopping.set()
            with inbox.display_changed:
                inbox.display_changed.notify_all()
            super().shutdown()

        def finish_request(self, request, client_address):
            # Negotiate TLS on this connection's thread so a silent client cannot hold the accept loop.
            request.settimeout(30)
            try:
                connection = tls.wrap_socket(request, server_side=True)
            except OSError:
                return
            try:
                super().finish_request(connection, client_address)
            finally:
                self.shutdown_request(connection)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*unused):pass

        def respond(self,status,body,kind="application/json",cookie=None):
            if not isinstance(body,bytes):
                body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(body)))
            if cookie is not None:
                self.send_header("Set-Cookie",f"pip_peer={cookie}; Path=/v1; Max-Age={2592000 if cookie else 0}; HttpOnly; Secure; SameSite=Strict")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
            try:
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionError,ssl.SSLEOFError):
                return

        def do_GET(self):
            resource=STATIC.get(self.path)
            if not resource or features is not None:return self.respond(404,{"error":"Unknown page."})
            name,kind=resource
            return self.respond(200,(WEB/name).read_bytes(),kind)

        def do_POST(self):
            self.connection.settimeout(30)
            route=urlsplit(self.path).path
            if self.headers.get("Origin") and self.headers["Origin"]!="https://"+self.headers.get("Host",""):
                return self.respond(403,{"error":"Cross-origin requests are disabled."})
            token=self.headers.get("Authorization","").removeprefix("Bearer ")
            if not token:
                jar=SimpleCookie()
                try:jar.load(self.headers.get("Cookie",""))
                except CookieError:pass
                if "pip_peer" in jar:token=jar["pip_peer"].value
            peer=None if route=="/v1/pair" else store.authenticate(token)
            if route!="/v1/pair" and not peer:return self.respond(401,{"error":"Please pair this device."})
            if features is not None and route not in ("/v1/pair","/v1/unpair") and ROUTES.get(route) not in features:
                return self.respond(404,{"error":"This laptop doesn't offer that yet."})
            try:
                n=int(self.headers.get("Content-Length","0"))
                maximum=(2097152 if route=="/v1/voice" else 16*1024*1024 if route=="/v1/image"
                         else 64*1024*1024 if route=="/v1/capture" else 64000)
                if n<0 or n>maximum:return self.respond(413,{"error":"Item is too large."})
                raw=self.rfile.read(n)
                if len(raw)!=n:raise ValueError("Incomplete request.")
                if route in ("/v1/voice","/v1/image","/v1/capture"):data={}
                else:data=json.loads(raw or b"{}")
                if not isinstance(data,dict):raise ValueError("Expected an object.")
                if route=="/v1/pair":
                    code=data.get("code","")
                    if not isinstance(code,str):raise ValueError("Enter the pairing code.")
                    try:identity=store.pair(code,required_role="phone" if data.get("delivery")=="cookie" else None)
                    except DeviceLimit as full:return self.respond(409,{"error":str(full)})
                    if identity and identity["role"]=="phone":identity["features"]=list(features or PHONE_FEATURES)
                    if identity and data.get("delivery")=="cookie":
                        key=identity.pop("token")
                        return self.respond(201,identity,cookie=key)
                    return self.respond(201,identity) if identity else self.respond(401,{"error":"Code expired or already used."})
                role=peer["role"]
                if route=="/v1/unpair":
                    store.revoke(peer["id"])
                    return self.respond(200,{"unpaired":True},cookie="")
                if route=="/v1/state":
                    overview=json.loads(inbox.respond("overview",b""))
                    if role=="robot":overview={k:overview[k] for k in ("focus","mood")}
                    else:overview["device_id"]=peer["id"]
                    return self.respond(200,{**overview,"muted":bool(peer["muted"]),"camera":bool(peer["camera"])})
                if route == "/v1/eyes":
                    if role != "robot":
                        return self.respond(403, {"error": "This action requires a paired robot."})
                    after = data.get("after")
                    previous = None
                    if after is not None:
                        if not isinstance(after, dict) or type(after.get("focus")) is not bool or not isinstance(after.get("mood"), str):
                            raise ValueError("Expected the last displayed state.")
                        previous = after["focus"], after["mood"]
                    if not display_waiters.acquire(blocking=False):
                        return self.respond(429, {"error": "Display connections are busy. Try again."})
                    try:
                        focus, mood = inbox.wait_for_display(previous, stopping)
                    finally:
                        display_waiters.release()
                    if stopping.is_set():
                        return self.respond(503, {"error": "The paired link is stopping."})
                    if not store.authenticate(token):
                        return self.respond(401, {"error": "Device has been unpaired."})
                    return self.respond(200, {"focus": focus, "mood": mood})
                if route=="/v1/focus":
                    ident=store.request_focus(peer["id"],data.get("request_id"),data.get("active"),role=="robot")
                    if role=="phone":focus_changed()
                    return self.respond(202,{"id":ident,"requires_approval":role=="robot"})
                if route=="/v1/sensors" and role=="robot":
                    store.sensors(peer["id"],data.get("muted"),data.get("camera"))
                    return self.respond(200,{"ok":True})
                if route=="/v1/voice" and (role=="phone" or not peer["muted"]):
                    import time
                    with store.db() as db:
                        pause=db.execute("SELECT value FROM settings WHERE key='capture_resume_at'").fetchone()
                    if pause and float(pause[0])>time.time():
                        return self.respond(409,{"error":"Voice capture is paused on the laptop."})
                    if not inference.acquire(blocking=False):return self.respond(429,{"error":"Pip is answering another question."})
                    try:audio=inbox.respond("voice",raw,origin="Robot" if role=="robot" else "Phone")
                    finally:inference.release()
                    if not store.authenticate(token):return self.respond(401,{"error":"Device has been unpaired."})
                    return self.respond(200,audio,"audio/wav")
                if role!="phone":return self.respond(403,{"error":"This action requires a paired phone."})
                if route=="/v1/search":
                    words=data.get("query","")
                    if not isinstance(words,str) or not words.strip():raise ValueError("Enter search words.")
                    return self.respond(200,{"result":inbox.respond("search",words.encode())})
                if route=="/v1/ask":
                    words=data.get("query","")
                    if not isinstance(words,str) or not words.strip():raise ValueError("Enter a question.")
                    if not inference.acquire(blocking=False):return self.respond(429,{"error":"Pip is answering another question."})
                    try:answer=inbox.respond("ask",words.encode())
                    finally:inference.release()
                    return self.respond(200,{"result":answer})
                if route in ("/v1/save","/v1/image","/v1/capture"):
                    expected = self.headers.get("X-Pip-Device")
                    if expected is not None and expected != peer["id"]:
                        return self.respond(409, {"error":"Pairing changed. Reopen My Pip before saving."})
                    with tempfile.TemporaryDirectory() as folder:
                        if route=="/v1/capture":
                            kind=self.headers.get("Content-Type","").partition(";")[0].strip().lower()
                            if kind not in CAPTURE_TYPES:
                                return self.respond(415,{"error":"Share a link, a PNG or JPEG picture, or an MP4 or MOV video."})
                            suffix,limit=CAPTURE_TYPES[kind]
                            if len(raw)>limit:return self.respond(413,{"error":"Item is too large."})
                            import base64
                            note=base64.b64decode(self.headers.get("X-Pip-Note",""),validate=True).decode()
                            if len(note)>8192:raise ValueError("The note is too long.")
                            path=Path(folder)/("share"+suffix);path.write_bytes(raw)
                            inbox.capture(path,note)
                        elif route=="/v1/image":
                            if raw.startswith(b"\x89PNG\r\n\x1a\n"):ext=".png"
                            elif raw.startswith(b"\xff\xd8\xff"):ext=".jpg"
                            else:raise ValueError("Share a PNG or JPEG.")
                            path=Path(folder)/("share"+ext);path.write_bytes(raw)
                            import base64
                            reason=base64.b64decode(self.headers.get("X-Pip-Note",""),validate=True).decode()
                            inbox.capture(path,reason)
                        else:
                            words=data.get("text","");reason=data.get("reason","")
                            if not isinstance(words,str) or not words.strip() or not isinstance(reason,str):raise ValueError("Enter something to save.")
                            path=Path(folder)/"share.txt";path.write_text(words,encoding="utf-8")
                            inbox.capture(path,reason)
                    return self.respond(201,{"saved":True})
                if route=="/v1/approvals":return self.respond(200,{"requests":store.approvals()})
                if route=="/v1/review":
                    changed=store.review(data.get("id",""),data.get("allow"),peer["id"])
                    if changed:focus_changed()
                    return self.respond(200,{"reviewed":changed})
                return self.respond(404,{"error":"Unknown action."})
            except (ValueError,TypeError,KeyError):
                return self.respond(400,{"error":"Invalid request. Check the item and try again."})
            except (OSError,RuntimeError,sqlite3.Error):
                return self.respond(503,{"error":"Pip could not complete that action."})

    server=PairedServer((host,port),Handler)
    try:
        threading.Thread(target=server.serve_forever,daemon=True,name="Pip paired endpoints").start()
    except BaseException:
        server.server_close();raise
    return server,certificate
