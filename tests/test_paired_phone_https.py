"""Acceptance: the full desktop answers a phone paired over pinned HTTPS.

Pip Desk's own receiver and its pairing limits are tested in crates/pip-link/tests/receiver.rs.
"""
import hashlib
import http.client
import json
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit


class PinnedPhone:
    """Talks to the laptop like the phone apps: it trusts only the certificate named in the pairing link."""

    def __init__(self, link):
        query = parse_qs(urlsplit(link).query)
        address = urlsplit(query["u"][0])
        self.host, self.port = address.hostname, address.port
        self.fingerprint, self.code = query["f"][0], query["c"][0]
        self.token = ""

    def send(self, route, body):
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        connection = http.client.HTTPSConnection(self.host, self.port, context=context, timeout=10)
        try:
            connection.connect()
            if hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest() != self.fingerprint:
                raise ssl.SSLError("The laptop's certificate doesn't match the pairing link.")
            headers = {"Content-Type": "application/json"}
            if self.token:
                headers["Authorization"] = "Bearer " + self.token
            connection.request("POST", "/v1/" + route, body=json.dumps(body).encode(), headers=headers)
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


class PairedPhoneTest(unittest.TestCase):
    def test_the_full_desktop_answers_a_paired_phone_over_https(self):
        from endpoint_server import serve
        from endpoint_store import Endpoints
        from endpoint_tls import fingerprint

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        store, asked = Endpoints(home), []
        inbox = SimpleNamespace(
            display_changed=threading.Condition(),
            respond=lambda action, body, **_: asked.append((action, body)) or "Measure the hinge first.",
        )
        server, cert = serve(home, "127.0.0.1", 0, store, inbox, lambda: None)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        phone = PinnedPhone("pip://pair?" + urlencode({
            "u": f"https://127.0.0.1:{server.server_port}", "c": store.invite("Phone", "phone"), "f": fingerprint(cert),
        }))
        self.assertIn("ask", phone.pair()[1]["features"])
        self.assertEqual(phone.send("ask", {"query": "what next?"}), (200, {"result": "Measure the hinge first."}))
        self.assertEqual(asked, [("ask", b"what next?")])


if __name__ == "__main__":
    unittest.main()
