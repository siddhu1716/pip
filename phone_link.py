"""Pip Desk's receiver for paired phones on the local network.

Pip Desk runs this while receiving from phones is on. It serves the HTTPS endpoint for the
phone inbox profile: pairing, captures and search. The Desk sends one JSON request per line
on standard input and reads one JSON reply per line. Closing standard input stops receiving.
"""
import argparse
import ipaddress
import json
import socket
import sqlite3
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

# Windows' bundled isolated Python deliberately excludes the caller's directory.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from endpoint_server import serve
from endpoint_store import PHONE_LIMIT, DeviceLimit, Endpoints
from endpoint_tls import fingerprint
from saved_items import OCR, SavedItems

FEATURES = ("capture", "search")
PORT = 47634
INVITE_SECONDS = 300
ORIGIN = "Phone app"
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


class DeskInbox:
    """What the HTTPS endpoint needs from the laptop when Pip Desk receives phone captures."""

    def __init__(self, library, arrived):
        self.library = library
        self.arrived = arrived
        self.display_changed = threading.Condition()

    def capture(self, path, note=""):
        if path.suffix == ".txt":
            self.library.message(path.read_text(encoding="utf-8-sig"), "AIML", note=note, origin=ORIGIN)
        else:
            with path.open("rb") as stream:
                head = stream.read(12)
            if (
                (path.suffix == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"))
                or (path.suffix == ".jpg" and not head.startswith(b"\xff\xd8\xff"))
                or (path.suffix in (".mp4", ".mov") and head[4:8] != b"ftyp")
            ):
                raise ValueError("The shared file doesn't match its type.")
            self.library.file(path, note=note, project="AIML", title="Phone capture" + path.suffix, origin=ORIGIN)
        self.arrived()

    def respond(self, action, body, *, origin=ORIGIN):
        if action != "search":
            raise ValueError("This laptop doesn't offer that yet.")
        items = self.library.search(body.decode("utf-8").strip(), limit=4)
        return "\n\n".join(self.library.describe(item, 400) for item in items) or "No matching saves."


class PhoneLink:
    def __init__(self, home, host, port=PORT):
        self.home = Path(home)
        self.library = SavedItems(self.home)
        self.store = Endpoints(self.home)
        self.waiting = threading.Event()
        self.stopping = threading.Event()
        inbox = DeskInbox(self.library, self.waiting.set)
        self.server, certificate = serve(self.home, host, port, self.store, inbox, lambda: None, features=FEATURES)
        self.host, self.port = host, self.server.server_port
        self.fingerprint = fingerprint(certificate)
        # Earlier captures may still be waiting for their text.
        self.waiting.set()
        self.reader = threading.Thread(target=self.read_waiting, daemon=True, name="Pip phone text")
        self.reader.start()

    @property
    def url(self):
        return f"https://{self.host}:{self.port}"

    def invite(self, name):
        # Pairing enforces the limit too. This avoids showing a code that can't work.
        if len(self.devices()) >= PHONE_LIMIT:
            raise DeviceLimit()
        code = self.store.invite(name, "phone", lifetime=INVITE_SECONDS)
        query = urlencode({"u": self.url, "c": code, "f": self.fingerprint, "n": socket.gethostname()})
        return {"link": "pip://pair?" + query, "expires": int(time.time()) + INVITE_SECONDS}

    def devices(self):
        return [{"id": d["id"], "name": d["label"], "paired": int(d["paired"])}
                for d in self.store.devices() if d["role"] == "phone"]

    def revoke(self, ident):
        return self.store.revoke(ident)

    def read_waiting(self):
        from phone_learning import process_pending

        while not self.stopping.is_set():
            # Retry failed extraction every few minutes even without a new capture.
            self.waiting.wait(timeout=300)
            self.waiting.clear()
            try:
                while not self.stopping.is_set() and any(process_pending(self.library)):
                    pass
            except (OSError, sqlite3.Error, ValueError) as error:
                print(f"Pip will read phone captures again later: {error}", file=sys.stderr, flush=True)

    def stop(self):
        if self.stopping.is_set():
            return
        self.stopping.set()
        self.waiting.set()
        self.server.shutdown()
        self.server.server_close()
        self.reader.join(timeout=30)
        OCR.stop()


def lan_address():
    """This laptop's address on its private network. Connecting a UDP socket sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            address = ipaddress.ip_address(probe.getsockname()[0])
        except (OSError, ValueError):
            return None
    return str(address) if any(address in network for network in PRIVATE) else None


def main(args=None):
    parser = argparse.ArgumentParser(description="Receive captures from paired phones for Pip Desk.")
    parser.add_argument("--profile", required=True, help="the phone inbox folder")
    parser.add_argument("--host", help="private address to listen on (default: this laptop's network address)")
    parser.add_argument("--port", type=int, default=PORT)
    opt = parser.parse_args(args)
    sys.stdin.reconfigure(encoding="utf-8")

    def reply(value):
        print(json.dumps(value), flush=True)

    host = opt.host or lan_address()
    if host is None:
        reply({"error": "Connect this laptop to a home or office Wi-Fi or wired network to receive from your phone."})
        return 2
    try:
        link = PhoneLink(Path(opt.profile), host, opt.port)
    except ImportError as missing:
        reply({"error": f"This computer's Python is missing {missing.name}, which Pip needs to receive from phones."})
        return 2
    except OSError:
        reply({"error": f"Pip couldn't receive on {host}:{opt.port}. Another app may be using that port."})
        return 2
    try:
        reply({"ready": True, "url": link.url, "fingerprint": link.fingerprint, "devices": link.devices()})
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if "invite" in request:
                    response = {"invite": link.invite(str(request["invite"]))}
                elif "revoke" in request:
                    link.revoke(str(request["revoke"]))
                    response = {"devices": link.devices()}
                elif "devices" in request:
                    response = {"devices": link.devices()}
                else:
                    response = {"error": "Unknown request."}
            except (ValueError, TypeError, sqlite3.Error) as error:
                response = {"error": str(error)}
            reply(response)
    finally:
        link.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
