from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

from PIL import Image
from brain import stream_reply
from media_context import PageSummary
from memory import Journal
from saved_items import SavedItems
from phone_inbox import PhoneInbox
from devices import phone_bridge
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
from types import SimpleNamespace
from queue import Queue


class CompanionTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Journal(Path(self.temp.name))
        self.addCleanup(self.journal.db.close)
        self.library = SavedItems(Path(self.temp.name))

    def test_local_stream_includes_crop_and_never_calls_cloud(self):
        events = [
            {"choices": [{"delta": {"content": "Blue"}}]},
            {"choices": [{"delta": {"content": " eyes"}}]},
        ]
        body = (
            b"".join(b"data: " + json.dumps(e).encode() + b"\n" for e in events)
            + b"data: [DONE]\n"
        )
        opener = Mock()
        opener.open.return_value = BytesIO(body)
        partial = []
        with (
            patch("brain.build_opener", return_value=opener),
            patch("brain.urlopen", side_effect=AssertionError),
        ):
            result = stream_reply(
                "What color?",
                image=Image.new("RGB", (20, 20), "blue"),
                on_text=partial.append,
            )
        request = opener.open.call_args.args[0]
        self.assertTrue(request.full_url.startswith("http://127.0.0.1:8097/"))
        payload = json.loads(request.data)
        self.assertTrue(
            payload["messages"][0]["content"][1]["image_url"]["url"].startswith(
                "data:image/jpeg;base64,"
            )
        )
        self.assertEqual(result, "Blue eyes")
        self.assertEqual(partial, ["Blue", "Blue eyes"])
        opener.open.return_value = BytesIO(body.split(b"data: [DONE]")[0])
        with (
            patch("brain.build_opener", return_value=opener),
            self.assertRaisesRegex(ValueError, "interrupted"),
        ):
            stream_reply("What color?")

    def test_remote_question_search_and_state_use_paired_library(self):
        app = SimpleNamespace(j=self.journal, library=self.library, events=Queue())
        inbox = PhoneInbox(app)
        self.library.message(
            "https://example.org/hinge\nreference for a magnetic clasp"
        )
        server = phone_bridge(
            "127.0.0.1", 0, "pairkey", lambda _: None, inbox.capture, inbox.respond
        )
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = "http://127.0.0.1:" + str(server.server_port)
        client = build_opener(ProxyHandler({}))

        def post(action, body):
            with client.open(Request(base + action, data=body), timeout=4) as result:
                return result.read().decode()

        self.assertIn("example.org/hinge", post("/search/pairkey", b"magnetic"))
        self.assertEqual(post("/state/pairkey", b""), "idle")
        with self.assertRaises(HTTPError):
            post("/ask/wrong", b"private")
        with patch("brain.stream_reply", return_value="A magnetic clasp.") as model:
            self.assertEqual(post("/ask/pairkey", b"What clasp?"), "A magnetic clasp.")
            self.assertIn("example.org/hinge", model.call_args.args[0])
        self.assertEqual(app.events.get_nowait()[0], "remote_turn")

    def test_paired_controls_and_journal_answers(self):
        app = SimpleNamespace(j=self.journal, library=self.library, events=Queue())
        inbox = PhoneInbox(app)
        self.journal.checkpoint("Prototype", "Print the eye cover.")
        server = phone_bridge("127.0.0.1", 0, "key", lambda _: None, inbox.capture, inbox.respond)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = build_opener(ProxyHandler({}))

        def post(path, body=b""):
            request = Request(f"http://127.0.0.1:{server.server_port}/{path}", data=body)
            with client.open(request, timeout=3) as response:
                return response.read().decode()

        with patch("brain.stream_reply", side_effect=AssertionError):
            self.assertEqual(post("ask/key", b"What's my next step?"), "Print the eye cover.")
            post("ask/key", b"save this link https://example.org/eyes green enamel")
        self.assertEqual(self.library.search("enamel")[0]["project"], "Prototype")
        self.assertEqual(json.loads(post("overview/key"))["saved"], 1)
        with self.assertRaises(HTTPError) as bad:
            post("control/key", b"unknown")
        self.assertEqual(bad.exception.code, 400)
        with self.assertRaises(HTTPError):
            post("control/wrong", b"dock")
        self.assertIn("Dock", post("control/key", b"dock"))
        events = list(app.events.queue)
        self.assertEqual([event for event in events if event[0] == "pet_control"],
                         [("pet_control", "", "dock")])

    def test_general_questions_do_not_trigger_checkpoint_or_save(self):
        from conversation import checkpoint_reply, chat_capture, companion_prompt
        question = "Why is my next step risky?"
        self.assertIsNone(checkpoint_reply(question, "Prototype", "Build it."))
        self.assertIsNone(chat_capture("What does https://example.org/ mean?"))
        self.journal.add("Reply", "x" * 2500)
        self.journal.add("App", "Private title")
        prompt = companion_prompt(self.library, question)
        self.assertNotIn("Private title", prompt)
        self.assertNotIn("x" * 261, prompt)
        self.assertTrue(prompt.endswith(question))

    def test_media_preview_is_indexed_and_original_is_preserved(self):
        from media_context import analyze

        ident = self.library.link("https://example.org/design", "blue design", "Pip")
        item = self.library.search("blue")[0]
        with patch(
            "media_context.public_summary", return_value="Aluminum magnetic shroud"
        ):
            analyze(self.library, item)
        self.assertEqual(self.library.search("shroud")[0]["id"], ident)
        self.assertEqual(
            self.library.search("shroud")[0]["source"], "https://example.org/design"
        )
        with self.library.connection() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM media_queue").fetchone()[0], 0
            )
        parser = PageSummary()
        parser.feed(
            '<title>Page</title><meta property="og:description" content="Drawing">'
        )
        self.assertEqual(parser.meta["og:description"], "Drawing")
