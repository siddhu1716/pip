"""Acceptance: a phone pairs with Pip Desk on the local network and its captures reach the Desk's phone inbox."""
import base64
import hashlib
import http.client
import json
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAECAIAAADJUWIXAAAAEklEQVR4nGNkaGBABkwoPMJ8ACBAAIjhWxzpAAAAAElFTkSuQmCC"
)
MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64


class PinnedPhone:
    """Talks to the laptop like the phone apps: it trusts only the certificate named in the pairing link."""

    def __init__(self, link):
        query = parse_qs(urlsplit(link).query)
        address = urlsplit(query["u"][0])
        self.host, self.port = address.hostname, address.port
        self.fingerprint, self.code = query["f"][0], query["c"][0]
        self.token = ""

    def send(self, route, body=b"", kind="application/json", note=None):
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        connection = http.client.HTTPSConnection(self.host, self.port, context=context, timeout=10)
        try:
            connection.connect()
            if hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest() != self.fingerprint:
                raise ssl.SSLError("The laptop's certificate doesn't match the pairing link.")
            headers = {"Content-Type": kind}
            if self.token:
                headers["Authorization"] = "Bearer " + self.token
            if note is not None:
                headers["X-Pip-Note"] = base64.b64encode(note.encode()).decode()
            if isinstance(body, dict):
                body = json.dumps(body).encode()
            connection.request("POST", "/v1/" + route, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read()
            return response.status, json.loads(payload) if payload else {}
        finally:
            connection.close()

    def pair(self):
        status, reply = self.send("pair", {"code": self.code})
        if status == 201:
            self.token = reply["token"]
        return status, reply


class PhoneLinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def link(self):
        from phone_link import PhoneLink

        link = PhoneLink(self.home, "127.0.0.1", 0)
        self.addCleanup(link.stop)
        return link

    def test_a_paired_phone_saves_to_the_desk_inbox_until_it_is_removed(self):
        from saved_items import SavedItems

        link = self.link()
        invite = link.invite("Sid's iPhone")
        self.assertTrue(invite["link"].startswith("pip://pair?"))
        phone = PinnedPhone(invite["link"])
        self.assertEqual((phone.host, phone.port), ("127.0.0.1", link.port))
        status, device = phone.pair()
        self.assertEqual(
            (status, device["name"], device["role"], device["features"]),
            (201, "Sid's iPhone", "phone", ["capture", "search"]),
        )
        self.assertEqual(PinnedPhone(invite["link"]).pair()[0], 401, "A pairing code worked twice")

        self.assertEqual(phone.send("capture", PNG, "image/png", note="for my desk")[0], 201)
        self.assertEqual(phone.send("capture", b"https://example.org/brass-hinge", "text/plain")[0], 201)
        self.assertEqual(phone.send("capture", MP4, "video/mp4")[0], 201)
        # The phone resends when a reply is lost. The laptop keeps one save.
        self.assertEqual(phone.send("capture", PNG, "image/png", note="for my desk")[0], 201)
        # The phone sets these aside instead of retrying them.
        self.assertEqual(phone.send("capture", b"GIF89a", "image/gif")[0], 415)
        self.assertEqual(phone.send("capture", b"not a picture", "image/png")[0], 400)

        with SavedItems(self.home).connection() as db:
            rows = db.execute(
                """SELECT s.kind, s.note, s.project FROM saves s JOIN phone_work w ON w.save_id=s.id
                JOIN source_event e ON e.artefact=s.id AND e.origin='Phone app' ORDER BY s.kind"""
            ).fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [("Image", "for my desk", "AIML"), ("Link", "", "AIML"), ("Video", "", "AIML")],
        )
        status, found = phone.send("search", {"query": "brass hinge"})
        self.assertEqual(status, 200)
        self.assertIn("brass-hinge", found["result"])
        self.assertEqual(phone.send("focus", {"request_id": "one", "active": True})[0], 404)

        link.revoke(device["id"])
        self.assertEqual(phone.send("capture", PNG, "image/png")[0], 401)

    def test_a_laptop_pairs_at_most_three_phones(self):
        link = self.link()
        late = link.invite("Fourth phone")
        for name in ("One", "Two", "Three"):
            self.assertEqual(PinnedPhone(link.invite(name)["link"]).pair()[0], 201)
        with self.assertRaisesRegex(ValueError, "three"):
            link.invite("Four")
        self.assertEqual(PinnedPhone(late["link"]).pair()[0], 409)
        link.revoke(link.devices()[0]["id"])
        self.assertEqual(PinnedPhone(link.invite("Replacement")["link"]).pair()[0], 201)

    def test_the_full_desktop_answers_a_paired_phone_over_https(self):
        import threading
        from types import SimpleNamespace
        from urllib.parse import urlencode
        from endpoint_server import serve
        from endpoint_store import Endpoints
        from endpoint_tls import fingerprint

        store, asked = Endpoints(self.home), []
        inbox = SimpleNamespace(
            display_changed=threading.Condition(),
            respond=lambda action, body, **_: asked.append((action, body)) or "Measure the hinge first.",
        )
        server, cert = serve(self.home, "127.0.0.1", 0, store, inbox, lambda: None)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        phone = PinnedPhone("pip://pair?" + urlencode({
            "u": f"https://127.0.0.1:{server.server_port}", "c": store.invite("Phone", "phone"), "f": fingerprint(cert),
        }))
        self.assertIn("ask", phone.pair()[1]["features"])
        self.assertEqual(phone.send("ask", {"query": "what next?"}), (200, {"result": "Measure the hinge first."}))
        self.assertEqual(asked, [("ask", b"what next?")])

    def test_the_receiver_stops_when_the_desk_closes_its_connection(self):
        # The Desk's bundled Python has no tkinter.
        code = (
            "import sys; sys.modules['tkinter'] = None; sys.path.insert(0, sys.argv[1]); "
            "import phone_link; phone_link.main(['--profile', sys.argv[2], '--host', '127.0.0.1', '--port', '0'])"
        )
        helper = subprocess.Popen(
            [sys.executable, "-c", code, str(ROOT), str(self.home)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        self.addCleanup(lambda: helper.poll() is None and helper.kill())
        ready = json.loads(helper.stdout.readline())
        self.assertTrue(ready["url"].startswith("https://127.0.0.1:"))
        helper.stdin.write(json.dumps({"invite": "Desk phone"}) + "\n")
        helper.stdin.flush()
        invite = json.loads(helper.stdout.readline())["invite"]
        phone = PinnedPhone(invite["link"])
        self.assertEqual(phone.fingerprint, ready["fingerprint"])
        self.assertEqual(phone.pair()[0], 201)
        helper.stdin.write(json.dumps({"devices": True}) + "\n")
        helper.stdin.flush()
        self.assertEqual([d["name"] for d in json.loads(helper.stdout.readline())["devices"]], ["Desk phone"])
        helper.stdin.close()
        self.assertEqual(helper.wait(timeout=20), 0)
        helper.stdout.close()
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", phone.port), timeout=2).close()


if __name__ == "__main__":
    unittest.main()
