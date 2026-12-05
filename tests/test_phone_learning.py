import io
from pathlib import Path
import tempfile
import unittest
from functools import lru_cache
from unittest.mock import Mock, patch
import zipfile

from saved_items import SavedItems
from messaging import TelegramInbox


@lru_cache(maxsize=1)
def slides():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "ppt/presentation.xml",
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>',
        )
        z.writestr(
            "ppt/slides/slide1.xml",
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Gradient descent</a:t></a:r></a:p></p:sld>',
        )
    return data.getvalue()


class PhoneLearning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.library = SavedItems(self.home)

    def test_two_receivers_racing_on_one_handle_commit_only_one_original(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from phone_learning import receive_imessage

        gate = Barrier(2)

        def download(url, directory):
            path = directory / "attachment.jpg"
            path.write_bytes(url.encode())
            gate.wait(timeout=5)
            return path

        def receive(tag):
            msg = dict(
                service="iMessage",
                from_number="sender",
                to_number="pip",
                is_outbound=False,
                message_handle="shared",
                content=tag,
                media_url="https://example.org/" + tag,
            )
            return receive_imessage(self.library, msg, "sender", "pip", download)

        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(receive, ("first", "second")))
        self.assertEqual(ids[0], ids[1])
        (item,) = self.library.search()
        self.assertIn(item["note"], ("first", "second"))
        self.assertEqual(len(list(self.library.media.glob("*.jpg"))), 1)

    def test_ocr_failure_preserves_original_and_retries_without_a_second_download(self):
        from phone_learning import process_pending, save_share

        image = self.home / "screenshot.png"
        image.write_bytes(b"synthetic image bytes")
        ident = save_share(self.library, "Telegram", "", "AIML", attachment=image)
        with patch(
            "saved_items.windows_capture", side_effect=OSError("OCR unavailable")
        ):
            self.assertEqual(process_pending(self.library), (0, 1))
        (item,) = self.library.search(phone_only=True)
        self.assertEqual(
            (self.library.media / item["source"]).read_bytes(), image.read_bytes()
        )
        with self.library.connection() as db:
            db.execute("UPDATE phone_work SET ready_at=0 WHERE save_id=?", (ident,))
        with patch("saved_items.windows_capture", return_value="Gradient descent"):
            self.assertEqual(process_pending(self.library), (1, 0))
        self.assertEqual(
            self.library.search("gradient", topic="training")[0]["id"], ident
        )

    def test_telegram_deck_without_caption_is_searchable_and_recoverable(self):
        api = Mock(bot="123")

        def download(file_id, folder, suffix):
            path = folder / ("original" + suffix)
            path.write_bytes(slides())
            return path

        api.download.side_effect = download
        inbox = TelegramInbox(self.library, api)
        message = {
            "chat": {"id": 7},
            "message_id": 4,
            "document": {"file_id": "file4", "file_name": "lecture.pptx"},
        }
        saved = inbox.import_message(message)
        self.assertEqual(
            TelegramInbox(self.library, api).import_message(message), saved
        )
        api.download.assert_called_once()
        from phone_learning import process_pending

        self.assertEqual(process_pending(self.library), (1, 0))
        (item,) = self.library.search("gradient", project="AIML")
        self.assertEqual((item["kind"], item["note"]), ("Presentation", ""))
        self.assertEqual((self.library.media / item["source"]).read_bytes(), slides())
        self.assertEqual(inbox.recall(7, "gradient")[1]["document"], "file4")
        self.assertIn("No matching", inbox.recall(8, "gradient")[1]["text"])

    def test_imessage_processes_saved_shares_when_network_poll_fails(self):
        from phone_learning import save_share
        from phone_memory import main

        deck = self.home / "lecture.pptx"
        deck.write_bytes(slides())
        ident = save_share(self.library, "iMessage", "", "", attachment=deck)
        with patch("imessage_inbox.sync", side_effect=OSError("offline")):
            with self.assertRaisesRegex(OSError, "offline"):
                main(["--profile", str(self.home), "sync", "imessage"])
        self.assertEqual(
            self.library.search("gradient", topic="training")[0]["id"], ident
        )

    def test_imessage_listener_survives_garbled_replies_but_not_missing_setup(self):
        import os
        from phone_memory import main

        profile = ["--profile", str(self.home)]
        main([*profile, "setup", "--sender", "Alice", "--recipient", "Pip"])
        unset = {k: v for k, v in os.environ.items() if not k.startswith("SENDBLUE_")}
        with (
            patch.dict("os.environ", unset, clear=True),
            patch("phone_memory.time.sleep") as sleep,
            self.assertRaises(KeyError),
        ):
            main([*profile, "listen", "imessage"])
        sleep.assert_not_called()
        # A captive portal answers with a web page. A provider fault can omit a field.
        replies = Mock(
            side_effect=[ValueError("Expecting value"), KeyError("data"), 0, KeyboardInterrupt]
        )
        with (
            patch.dict(
                "os.environ",
                {"SENDBLUE_API_KEY_ID": "fixture", "SENDBLUE_API_SECRET_KEY": "fixture"},
            ),
            patch("imessage_inbox.sync", replies),
            patch("phone_memory.time.sleep"),
        ):
            self.assertEqual(main([*profile, "listen", "imessage"]), {"receiving": False})
        self.assertEqual(replies.call_count, 4)

    def test_imessage_retries_without_loading_attachment_twice(self):
        from phone_learning import receive_imessage

        msg = dict(
            message_handle="sample-1",
            service="iMessage",
            from_number="+15550000001",
            to_number="+15550000002",
            is_outbound=False,
            media_url="https://example.org/sample",
        )
        original = self.home / "lecture.pptx"
        original.write_bytes(slides())
        download = Mock(return_value=original)
        with patch.dict(msg, {"group_id": "someone-else"}):
            self.assertIsNone(
                receive_imessage(
                    self.library, msg, msg["from_number"], msg["to_number"], download
                )
            )
        download.assert_not_called()
        saved = receive_imessage(
            self.library, msg, msg["from_number"], msg["to_number"], download
        )
        self.assertEqual(
            receive_imessage(
                SavedItems(self.home),
                msg,
                msg["from_number"],
                msg["to_number"],
                download,
            ),
            saved,
        )
        download.assert_called_once()
        from phone_learning import process_pending

        self.assertEqual(process_pending(self.library), (1, 0))
        self.assertEqual(
            self.library.search("gradient", origin="iMessage")[0]["id"], saved
        )

    def test_optional_classifier_and_link_only_evidence(self):
        from phone_learning import classify

        link = self.library.link(
            "https://www.instagram.com/reel/example/", project="AIML"
        )
        call = Mock()
        self.assertEqual(
            classify(self.library, link, "local", ask=call), "unclassified"
        )
        call.assert_not_called()
        note = self.library.message("Learning to train neural networks", "AIML")
        call.return_value = "training"
        self.assertEqual(classify(self.library, note, "local", ask=call), "training")
        self.assertEqual(classify(self.library, note, "local", ask=call), "training")
        call.assert_called_once()
        self.assertEqual(self.library.search("neural")[0]["note"], "")

    def test_failed_imessage_keeps_cursor_and_later_receipt_then_retries_and_honors_delete(
        self,
    ):
        from datetime import datetime, timezone
        from urllib.parse import parse_qs, urlsplit
        from imessage_inbox import sync
        from memory_archive import delete_save
        from phone_learning import process_pending

        base = dict(
            service="iMessage", is_outbound=False, from_number="Alice", to_number="Pip"
        )
        media = dict(base, message_handle="slide", media_url="https://example.org/deck")
        reel = dict(
            base, message_handle="reel", content="https://www.instagram.com/reel/demo/"
        )
        offsets = []

        def page(url, **kwargs):
            query = parse_qs(urlsplit(url).query)
            offset = int(query["offset"][0])
            offsets.append(offset)
            self.assertEqual(
                (query["from_number"], query["sendblue_number"]), (["Alice"], ["Pip"])
            )
            return {
                "data": [reel] if offset else [media],
                "pagination": {"hasMore": not offset},
            }

        clock = datetime(2026, 2, 3, tzinfo=timezone.utc)
        deck = self.home / "lecture.pptx"
        deck.write_bytes(slides())
        load = Mock(side_effect=[OSError("offline"), deck])
        with patch.dict(
            "os.environ",
            {"SENDBLUE_API_KEY_ID": "fixture", "SENDBLUE_API_SECRET_KEY": "fixture"},
        ):
            with self.assertRaises(OSError):
                sync(
                    self.library, "Alice", "Pip", fetch=page, download=load, clock=clock
                )
            (first,) = self.library.search(origin="iMessage")
            self.assertEqual(first["kind"], "Link")
            self.assertEqual(
                sync(
                    self.library, "Alice", "Pip", fetch=page, download=load, clock=clock
                ),
                2,
            )
            process_pending(self.library)
            self.assertEqual(
                len(self.library.search("gradient", phone_only=True, topic="training")),
                1,
            )
            self.assertTrue(delete_save(self.library, first["id"]))
            self.assertEqual(
                sync(
                    self.library, "Alice", "Pip", fetch=page, download=load, clock=clock
                ),
                1,
            )
        self.assertEqual(offsets, [0, 1] * 3)
        self.assertEqual(load.call_count, 2)
        self.assertEqual(len(self.library.search(origin="iMessage")), 1)

    def test_unsupported_imessage_is_skipped_once_and_never_holds_the_cursor(self):
        from datetime import datetime, timedelta, timezone
        from imessage_inbox import sync

        base = dict(
            service="iMessage", is_outbound=False, from_number="Alice", to_number="Pip"
        )
        page = {
            "data": [
                dict(base, message_handle="gif", media_url="https://example.org/a.gif"),
                dict(base, message_handle="note", content="Remember the hinge tolerance"),
            ],
            "pagination": {"hasMore": False},
        }
        download = Mock(side_effect=ValueError("Unsupported phone attachment format."))
        clock = datetime(2026, 2, 3, tzinfo=timezone.utc)
        later = clock + timedelta(minutes=5)
        with patch.dict(
            "os.environ",
            {"SENDBLUE_API_KEY_ID": "fixture", "SENDBLUE_API_SECRET_KEY": "fixture"},
        ):
            for now in (clock, later):
                received = sync(
                    self.library,
                    "Alice",
                    "Pip",
                    fetch=lambda url, **_: page,
                    download=download,
                    clock=now,
                )
                self.assertEqual(received, 1)
        download.assert_called_once()
        with self.library.connection() as db:
            cursor = db.execute(
                "SELECT value FROM phone_preferences WHERE key='sendblue-cursor/Alice/Pip'"
            ).fetchone()[0]
            skipped = db.execute(
                "SELECT body,sent_at FROM imessage_receipt WHERE save_id IS NULL"
            ).fetchall()
        self.assertEqual(cursor, later.isoformat())
        self.assertEqual([tuple(row) for row in skipped], [("", "")])
        (item,) = self.library.search(origin="iMessage")
        self.assertEqual(item["source"], "Remember the hinge tolerance")

    def test_a_message_that_only_mentions_a_web_scheme_is_kept_as_a_note(self):
        from phone_learning import receive_imessage

        text = "Proxy notes: requests to http:// fail behind the VPN"
        msg = dict(
            service="iMessage",
            from_number="Alice",
            to_number="Pip",
            is_outbound=False,
            message_handle="scheme-only",
            content=text,
        )
        ident = receive_imessage(self.library, msg, "Alice", "Pip", Mock())
        (item,) = self.library.search("proxy", origin="iMessage")
        self.assertEqual((item["id"], item["kind"], item["source"]), (ident, "Note", text))

    def test_a_busy_media_host_is_retried_but_a_missing_file_is_not(self):
        import socket
        from media_context import public_response

        address = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
        for status, expected in ((503, OSError), (429, OSError), (404, ValueError)):
            ours, theirs = socket.socketpair()
            self.addCleanup(theirs.close)
            theirs.sendall(
                f"HTTP/1.1 {status} Status\r\nContent-Length: 0\r\n\r\n".encode()
            )
            with (
                patch("media_context.socket.getaddrinfo", return_value=address),
                patch("media_context.socket.create_connection", return_value=ours),
                self.assertRaises(expected),
            ):
                with public_response("http://media.example/clip", accept="*/*"):
                    pass

    def test_edit_while_classifying_never_attaches_the_old_topic_to_the_new_note(self):
        from phone_learning import classify

        ident = self.library.message("What happened during the experiment?", "AIML")

        def delayed_reply(*_):
            self.library.update_note(ident, "gradient descent")
            return "evaluation"

        with self.assertRaisesRegex(ValueError, "changed"):
            classify(self.library, ident, "local", ask=delayed_reply)
        self.assertEqual(self.library.search(topic="evaluation"), [])
        self.assertEqual(classify(self.library, ident), "training")

    def test_rules_local_jev_and_reviewed_api_share_evidence(self):
        from phone_learning import ask_model, classify, model_url

        note = self.library.message(
            "A lecture explaining the nearest passages to a question", "AIML"
        )
        ask = Mock(return_value="retrieval")
        with self.assertRaisesRegex(ValueError, "cancelled"):
            classify(self.library, note, "api", base="https://example.org/v1", ask=ask)
        ask.assert_not_called()
        review = Mock(return_value=True)
        self.assertEqual(
            classify(
                self.library,
                note,
                "api",
                base="https://example.org/v1",
                ask=ask,
                approve=review,
            ),
            "retrieval",
        )
        self.assertEqual(review.call_args.args[-1], ask.call_args.args[-1])
        with self.assertRaises(ValueError):
            model_url("local", "https://example.org/v1")
        result = {"answers": {"topic": {"choice": "retrieval", "confidence": 0.86}}}
        with patch("phone_learning.request_json", return_value=result) as http:
            self.assertEqual(
                ask_model(
                    "jev", "http://127.0.0.1:8000/v1/systemone", "laya", "passages"
                ),
                "retrieval",
            )
            self.assertEqual(
                http.call_args.kwargs["payload"]["questions"]["topic"]["type"], "choice"
            )
            result["answers"]["topic"]["confidence"] = 0.12
            self.assertEqual(
                ask_model(
                    "jev", "http://127.0.0.1:8000/v1/systemone", "laya", "passages"
                ),
                "unclassified",
            )

    def test_repeated_setup_preserves_configuration_and_does_not_contact_a_model(self):
        from phone_memory import main

        args = ["--profile", str(self.home)]
        with patch(
            "phone_learning.request_json",
            side_effect=AssertionError("unexpected network request"),
        ):
            main(
                args
                + ["setup", "--engine", "local", "--base", "http://127.0.0.1:8099/v1"]
            )
            self.assertEqual(main(args + ["setup"])["engine"], "local")
            status = main(args + ["status"])
            self.assertFalse(status["imessage_configured"])
            self.assertIsInstance(
                status["clip_transcription_dependencies_available"], bool
            )
            self.assertIsInstance(status["screenshot_ocr_dependencies_available"], bool)
