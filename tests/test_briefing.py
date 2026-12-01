from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from inbox_view import due
from mail_brief import Briefings, intent, render, source_url, summarize
from memory import Journal
from saved_items import SavedItems


def envelope(n, subject, excerpt, thread="100"):
    return {
        "id": str(n),
        "threadId": thread,
        "internalDate": str(1800000000000 + n * 1000),
        "payload": {
            "headers": [
                {"name": "From", "value": "Fern Talent <team@example.org>"},
                {"name": "Subject", "value": subject},
            ]
        },
        "snippet": excerpt,
    }


class MailTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        journal = Journal(self.home)
        self.addCleanup(journal.db.close)
        self.store = Briefings(SavedItems(self.home))
        self.when = datetime(2026, 12, 2, 8, 10, tzinfo=timezone.utc)
        self.rows = {
            "1": envelope(
                1, "Application received", "Thanks for applying for the design role."
            ),
            "2": envelope(
                2, "Interview invitation for designer", "Choose a time on Thursday."
            ),
            "3": envelope(3, "Recommended jobs", "Applications are open.", "200"),
        }
        self.account = "example@example.org"

    def fixture(self, path, **params):
        if path == "profile":
            return {"emailAddress": self.account}
        if path == "messages":
            return {"messages": [{"id": i} for i in self.rows]}
        return self.rows[path.split("/")[-1]]

    def test_refresh_cache_and_source_links(self):
        summary = Mock(return_value="[2] Fern invited you to interview.")
        data = self.store.refresh(self.home, self.fixture, self.when, summary)
        self.assertEqual(len(data["inbox"]), 3)
        self.assertEqual([m["stage"] for m in data["updates"]], ["Interview"])
        self.assertIn("Fern", render(data, "applications"))
        self.assertIn("Pip’s summary", render(data))
        self.assertEqual(
            source_url(data["account"], data["updates"][0]["thread"]),
            "https://mail.google.com/mail/u/?authuser=example%40example.org#all/100",
        )
        self.store.refresh(self.home, self.fixture, self.when, summary)
        summary.assert_called_once()
        self.rows.clear()
        self.assertEqual(
            self.store.refresh(self.home, self.fixture, self.when, summary)["updates"][
                0
            ]["stage"],
            "Interview",
        )
        self.account = "different@example.org"
        self.assertEqual(
            self.store.refresh(self.home, self.fixture, self.when, summary)["updates"],
            [],
        )

    def test_failure_leaves_cache_and_bad_ai_uses_excerpts(self):
        data = self.store.refresh(self.home, self.fixture, self.when, lambda _: "")
        with self.assertRaises(OSError):
            self.store.refresh(
                self.home, Mock(side_effect=OSError("Offline")), self.when
            )
        self.assertEqual(self.store.read(), data)
        with patch(
            "brain.stream_reply", return_value='[{"id":99,"summary":"unrelated"}]'
        ) as server:
            self.assertEqual(summarize(data["inbox"]), "")
            self.assertEqual(server.call_args.kwargs["mode"], "local")
        self.assertIn("Choose a time", render(data))

    def test_morning_catchup_and_intent(self):
        self.assertTrue(due(self.when, "08:00", "2026-12-01"))
        self.assertFalse(due(self.when, "08:00", "2026-12-02"))
        self.assertFalse(due(self.when, "09:00", ""))
        self.assertEqual(intent("What have I applied to?"), "applications")
        self.assertEqual(intent("Summarize my inbox!"), "brief")
        self.assertIsNone(intent("Write an application"))
