"""Read foreground context on Windows and accept optional iPhone focus updates."""
import sys
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import base64
import threading
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import time
from threading import Thread


def foreground(include_title=False):
    if sys.platform == "darwin":
        from macos.desktop import front_id
        return window_context(front_id(), include_title)
    user = ctypes.windll.user32
    kernel = ctypes.windll.kernel32

    class LastInput(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]
    last = LastInput()
    last.size = ctypes.sizeof(last)
    if not user.GetLastInputInfo(ctypes.byref(last)) or (kernel.GetTickCount() - last.tick) % 2**32 > 90000:
        return ""
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user.GetForegroundWindow()
    return window_context(hwnd, include_title)


def window_context(hwnd, include_title=True):
    if sys.platform == "darwin":
        from macos.desktop import window_context as mac_window
        return mac_window(hwnd, include_title)
    user = ctypes.windll.user32
    kernel = ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value or pid.value == os.getpid():
        return ""
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    path = ctypes.create_unicode_buffer(32768)
    size = wintypes.DWORD(len(path))
    try:
        ok = kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size))
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))
    if not ok:
        return ""
    app = Path(path.value).stem
    if include_title:
        title = ctypes.create_unicode_buffer(300)
        user.GetWindowTextW(wintypes.HWND(hwnd), title, len(title))
        if title.value:
            app += " · " + title.value
    return app


def excluded_window(context, exclusions):
    name, _, title = context.casefold().partition(" · ")
    return name in exclusions or (name in {"chrome","msedge","firefox","brave","opera","safari","google chrome","microsoft edge","brave browser"} and
        any(mark in title for mark in ("inprivate","incognito","private browsing","private window")))


def visible_exclusion(exclusions):
    if sys.platform == "darwin":
        from macos.desktop import windows, window_name
        return any(excluded_window(window_name(w, True), exclusions) for w in windows())
    user = ctypes.windll.user32
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    def visit(hwnd, _):
        if user.IsWindowVisible(wintypes.HWND(hwnd)) and not user.IsIconic(wintypes.HWND(hwnd)):
            if excluded_window(window_context(hwnd), exclusions):
                found.append(True)
                return False
        return True
    user.EnumWindows(visit, 0)
    return bool(found)


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return socket.gethostbyname(socket.gethostname())


def phone_bridge(host, port, secret, notify, capture=None, companion=None):
    turn = threading.BoundedSemaphore(1)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass

        def do_POST(self):
            parts = self.path.strip("/").split("/")
            if len(parts) < 2 or not hmac.compare_digest(parts[1].encode(), secret.encode()):
                self.send_error(404)
                # Let Windows deliver the rejection before closing a socket with an in-flight body.
                try:
                    self.connection.shutdown(socket.SHUT_WR)
                    remaining = int(self.headers.get("Content-Length","0"))
                    deadline = time.monotonic()+0.25
                    while remaining>0 and time.monotonic()<deadline:
                        self.connection.settimeout(max(.001,deadline-time.monotonic()))
                        chunk=self.rfile.read1(min(remaining,8192))
                        if not chunk:break
                        remaining-=len(chunk)
                except (OSError,ValueError):
                    pass
                return
            if len(parts)==3 and parts[0]=="focus" and parts[2] in {"on","off"}:
                try:
                    notify(parts[2] == "on")
                except (OSError,sqlite3.Error):
                    self.send_error(503, "Could not store focus. Try again.")
                    return
                status=202
            elif len(parts)==2 and parts[0]=="capture" and capture:
                status=self.capture_item()
                if status is None:
                    return
            elif len(parts)==2 and parts[0] in {"ask","search","voice","state","overview","control"} and companion:
                inference = parts[0] in ('ask','voice')
                if inference and not turn.acquire(blocking=False):
                    self.send_error(429)
                    return
                try:
                    size=int(self.headers.get("Content-Length","0"))
                    limit=2097152 if parts[0]=="voice" else 8192
                    if not (0<=size<=limit and (size or parts[0] in ('state','overview'))):
                        self.send_error(413)
                        return
                    self.connection.settimeout(15)
                    body=self.rfile.read(size)
                    if len(body)!=size: raise ValueError("Incomplete request")
                    if parts[0]=="control" and body not in (b"wave", b"dock", b"undock"):
                        self.send_error(400)
                        return
                    result=companion(parts[0],body)
                    binary=isinstance(result,bytes)
                    response=result if binary else result.encode("utf-8")
                    self.send_response(200)
                    content_type = "application/json" if parts[0]=="overview" else "text/plain; charset=utf-8"
                    self.send_header("Content-Type","audio/wav" if binary else content_type)
                    self.send_header("Content-Length",str(len(response)))
                    self.send_header("Cache-Control","no-store")
                    self.end_headers()
                    self.wfile.write(response)
                except (ValueError,OSError,RuntimeError,sqlite3.Error):
                    self.send_error(503)
                finally:
                    if inference: turn.release()
                return
            else:
                self.send_error(404)
                return
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def capture_item(self):
            media_type = self.headers.get("Content-Type","").partition(";")[0].strip().lower()
            formats={"text/plain":".txt","text/uri-list":".txt","image/png":".png","image/jpeg":".jpg","video/mp4":".mp4","video/quicktime":".mov"}
            if media_type not in formats:
                self.send_error(415)
                return
            try:
                size=int(self.headers.get("Content-Length",""))
            except ValueError:
                self.send_error(411)
                return
            limit=262144 if formats[media_type]==".txt" else (64 if media_type.startswith("video/") else 16)*1024*1024
            if not 0<size<=limit:
                self.send_error(413)
                return
            self.connection.settimeout(15)
            try:
                with tempfile.TemporaryDirectory() as folder:
                    path=Path(folder)/("iPhone"+formats[media_type])
                    with path.open("wb") as out:
                        remaining=size
                        while remaining:
                            data=self.rfile.read(min(65536,remaining))
                            if not data:
                                raise ValueError("Incomplete upload")
                            out.write(data)
                            remaining-=len(data)
                    note=self.headers.get("X-Pip-Note","")
                    if len(note)>8192: raise ValueError("Note is too long")
                    if note: capture(path,base64.b64decode(note,validate=True).decode("utf-8"))
                    else: capture(path)
            except (UnicodeError,ValueError):
                self.send_error(400)
                return
            except (OSError,RuntimeError,sqlite3.Error):
                self.send_error(503)
                return
            return 201
    server = ThreadingHTTPServer((host, port), Handler)
    Thread(target=server.serve_forever, daemon=True, name="iPhone focus bridge").start()
    return server
