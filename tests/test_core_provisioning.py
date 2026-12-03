from contextlib import contextmanager, redirect_stdout
from io import StringIO
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from scripts import configure_core_wifi as setup


@contextmanager
def firmware_console(binary, profile):
    proc = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            env={**os.environ, **profile})
    lines = Queue()

    def receive():
        for line in proc.stdout:
            lines.put(line)

    reader = threading.Thread(target=receive, daemon=True)
    reader.start()

    class SerialPort:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def write(self, data):
            written = proc.stdin.write(data)
            proc.stdin.flush()
            return written

        def readline(self, size):
            try:
                return lines.get(timeout=.1)[:size]
            except Empty:
                return b""

    try:
        yield SerialPort()
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            reader.join(2)
            proc.stdout.close()


class CoreSetupTest(unittest.TestCase):
    def test_setup_requires_the_core_handshake_and_the_private_save_url(self):
        class OtherDevice:
            def __init__(self):
                self.written = []

            def write(self, data):
                self.written.append(data)
                return len(data)

            def readline(self, size):
                return b"PIP/1 READY\n"

        device = OtherDevice()
        with self.assertRaises(TimeoutError):
            setup.probe(device, timeout=.025)
        self.assertEqual(device.written, [b"PIP/1 NET?\n"])
        for url in ("https://example.org/capture/fixture", "http://192.168.1.4:0/capture/fixture",
                    "http://192.168.1.4/focus/fixture/on"):
            with self.assertRaises(ValueError):
                setup.frame("Test network", "Test password", url)

    @unittest.skipUnless(os.environ.get("PIP_CORE_SETUP_SIM"), "Build the firmware console to exercise USB provisioning")
    def test_usb_cli_reaches_the_firmware_decoder_and_reboot_starts_unconfigured(self):
        binary = Path(os.environ["PIP_CORE_SETUP_SIM"])
        profile = {"PIP_TEST_SSID": 'Pip lab "A"', "PIP_TEST_PASSWORD": "Synthetic password!",
                   "PIP_TEST_ORIGIN": "http://192.168.1.44:47632", "PIP_TEST_TOKEN": "test-robot_key"}
        url = profile["PIP_TEST_ORIGIN"] + "/capture/" + profile["PIP_TEST_TOKEN"]
        with firmware_console(binary, profile) as port:
            setup.probe(port, timeout=5)
            port.write(b"TEST STATE\n")
            self.assertEqual(port.readline(100).strip(), b"OFFLINE")
            console = StringIO()
            with patch.object(sys, "argv", ["configure_core_wifi.py", "TEST"]), \
                 patch.object(setup.serial, "Serial", return_value=port), \
                 patch("builtins.input", return_value=profile["PIP_TEST_SSID"]), \
                 patch.object(setup, "getpass", side_effect=[profile["PIP_TEST_PASSWORD"], url]), \
                 redirect_stdout(console):
                setup.main()
            self.assertIn("Settings accepted", console.getvalue())
            self.assertFalse(port.dtr or port.rts)
            for value in profile.values():
                self.assertNotIn(value, console.getvalue())
            port.write(b"TEST STATE\n")
            self.assertEqual(port.readline(100).strip(), b"CONNECTED")
            with self.assertRaisesRegex(ValueError, "rejected"):
                setup.send_settings(port, b"PIP/1 NET incomplete\n")
            port.write(b"TEST STATE\n")
            self.assertEqual(port.readline(100).strip(), b"CONNECTED")
        with firmware_console(binary, profile) as restarted:
            setup.probe(restarted, timeout=5)
            restarted.write(b"TEST STATE\n")
            self.assertEqual(restarted.readline(100).strip(), b"OFFLINE")
