"""Use Pip's actual private Wi-Fi routes with two temporary owner profiles and the Swift client."""
from contextlib import ExitStack
from pathlib import Path
from queue import Queue
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from types import SimpleNamespace

from devices import lan_ip, phone_bridge
from memory import Journal
from phone_inbox import PhoneInbox
from saved_items import SavedItems


def run(client, root):
    host = lan_ip()
    profiles = []
    receivers = []
    with ExitStack() as stack:
        for label in ("first", "second"):
            folder = root / label
            journal = Journal(folder)
            stack.callback(journal.db.close)
            library = SavedItems(folder)
            inbox = PhoneInbox(SimpleNamespace(j=journal, library=library, events=Queue()))
            def set_focus(active, folder=folder):
                writer = Journal(folder)
                try:
                    writer.focus(active, "iPhone")
                finally:
                    writer.db.close()
            token = secrets.token_urlsafe(24)
            # Reserve an address without listening until both phones have started and retried offline.
            reservation = stack.enter_context(socket.socket())
            reservation.bind((host, 0))
            port = reservation.getsockname()[1]
            receivers.append((reservation, port, token, set_focus, inbox))
            profiles.append((journal, library, f"http://{host}:{port}/capture/{token}"))
        a, b = profiles
        def phase(name):
            attempt = subprocess.run([client, str(root), a[2], b[2], name], timeout=45, capture_output=True, text=True)
            if attempt.returncode:
                first_line = next(iter(attempt.stderr.splitlines()), "no diagnostic")
                for _, _, url in profiles:
                    first_line = first_line.replace(url, "[test receiver]")
                raise AssertionError(f"{name}: {first_line}")
        phase("offline")
        assert not a[0].get("focus_since") and not b[0].get("focus_since")
        for reservation, port, token, notify, inbox in receivers:
            reservation.close()
            server = phone_bridge(host, port, token, notify, inbox.capture, inbox.respond)
            stack.callback(server.server_close)
            stack.callback(server.shutdown)
        wrong = b[2].rsplit("/", 1)[0] + "/" + a[2].rsplit("/", 1)[1]
        try:
            build_opener(ProxyHandler({})).open(Request(wrong, data=b"wrong owner"), timeout=3)
        except HTTPError as error:
            assert error.code == 404
        else:
            raise AssertionError("B accepted A's credential")
        phase("reconnect")
        assert a[0].get("focus_since") and b[0].get("focus_since")
        rows = a[1].search()
        assert sorted(item["note"] for item in rows) == ["Fit the lamp", "Measure the sleeve"]
        assert not b[1].search()
        a[0].set("focus_deadline", str(time.time() - 1))
        assert a[0].expire_focus(time.time())
        phase("finish")
        assert not a[0].get("focus_since") and b[0].get("focus_since")
        phase("restart")
        assert a[0].get("focus_since")
        phase("recover")
        assert not a[0].get("focus_since") and b[0].get("focus_since")
        print("Two credentialed desktops, actual timer expiry, link and image retry, relaunch and recovery passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        run(sys.argv[1], Path(directory))
