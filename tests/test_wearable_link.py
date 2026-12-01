import unittest
from unittest.mock import patch

from wearable_link import StickLink


class Port:
    def __init__(self):
        self.incoming = bytearray()
        self.sent = []

    @property
    def in_waiting(self):
        return len(self.incoming)

    def read(self, size):
        data = self.incoming[:size]
        del self.incoming[:size]
        return data

    def write(self, data):
        self.sent.append(data)


class StickProtocolTest(unittest.TestCase):
    def setUp(self):
        self.port = Port()
        self.link = StickLink(self.port)

    def receive(self, data, mood="focus"):
        self.port.incoming.extend(data)
        return self.link.poll(mood)

    def test_identity_and_partial_frames(self):
        self.assertEqual(self.receive(b"PIP/1 EVENT revisit\nPIP/1 RE"), [])
        self.assertEqual(self.port.sent, [b"PIP/1 HELLO\n"])
        self.assertEqual(self.receive(b"ADY\r\nPIP/1 EVENT sh"), [])
        self.assertEqual(self.port.sent[-1], b"PIP/1 MOOD focus\n")
        self.assertEqual(self.receive(b"ake\nPIP/1 EVENT revisit\r\n"), ["shake","revisit"])
        self.assertEqual(len(self.port.sent), 2)

    def test_unknown_frames_and_reboot(self):
        self.receive(b"PIP/1 READY\n")
        self.assertEqual(self.receive(b"x"*1000 + b"PIP/1 EVENT pet\nPIP/1 EVENT record\n"), [])
        self.assertEqual(self.receive(b"PIP/1 READY\nPIP/1 EVENT pet\n", "happy"), ["pet"])
        self.assertEqual(self.port.sent[-1], b"PIP/1 MOOD happy\n")
        self.receive(b"PIP/1 READY\n","happy")
        self.assertEqual(self.port.sent.count(b"PIP/1 MOOD happy\n"), 2)

    def test_handshake_timeout(self):
        with patch("wearable_link.time.monotonic", return_value=self.link.deadline + 1):
            with self.assertRaisesRegex(ValueError, "handshake"):
                self.receive(b"stock board boot log\n")

    def test_reset_with_same_com_handle(self):
        self.receive(b"PIP/1 READY\n")
        with patch("wearable_link.time.monotonic", return_value=self.link.next_hello):
            self.receive(b"")
            self.assertEqual(self.port.sent[-1], b"PIP/1 HELLO\n")
            self.receive(b"PIP/1 READY\n")
            self.assertEqual(self.port.sent[-1], b"PIP/1 MOOD focus\n")
