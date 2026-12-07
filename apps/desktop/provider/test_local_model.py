"""Pip Desk starts llama.cpp itself, using the exact command from the bundled setup script."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import setup_local  # noqa: E402


class ServerCommand(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        # Small stand-ins for the pinned files keep the check quick.
        assets = {name: (base, 5, digest) for name, (base, _, digest) in setup_local.ASSETS.items()}
        for patch in (
            mock.patch.object(setup_local, "ASSETS", assets),
            mock.patch.object(setup_local, "data_dir", lambda: self.root),
            mock.patch.object(setup_local.platform, "machine", lambda: "AMD64"),
            mock.patch.object(setup_local.os, "name", "nt"),
            mock.patch.object(setup_local.sys, "platform", "win32"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["setup_local.py", *args]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            setup_local.main()
        return out.getvalue()

    def install(self):
        for name in setup_local.ASSETS:
            (self.root / name).write_bytes(b"12345")
        server = self.root / setup_local.BUILD / "bin" / "llama-server.exe"
        server.parent.mkdir(parents=True)
        server.write_bytes(b"MZ")
        (self.root / "installation.json").write_text(json.dumps(setup_local.file_marks(self.root)), encoding="utf-8")
        return server

    def test_prints_the_loopback_server_command_for_an_installed_model(self):
        server = self.install()
        command = json.loads(self.run_main("--command"))
        self.assertEqual(command[0], str(server))
        options = dict(zip(command[1::2], command[2::2]))
        self.assertEqual(options["--model"], str(self.root / setup_local.MODEL))
        self.assertEqual(options["--mmproj"], str(self.root / setup_local.PROJECTOR))
        self.assertEqual((options["--host"], options["--port"], options["--alias"]), ("127.0.0.1", "8097", "pip-local"))
        self.assertIn("--offline", command)
        self.assertIn("--no-webui", command)
        # Asking for the command never downloads or starts anything.
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted([*setup_local.ASSETS, setup_local.BUILD, "installation.json"]))

    def test_refuses_without_an_installed_model(self):
        with self.assertRaisesRegex(RuntimeError, "Install the model first"):
            self.run_main("--command")

    def test_refuses_a_changed_model_file(self):
        self.install()
        (self.root / setup_local.MODEL).write_bytes(b"123456")
        with self.assertRaisesRegex(RuntimeError, "Install the model first"):
            self.run_main("--command")


if __name__ == "__main__":
    unittest.main()
