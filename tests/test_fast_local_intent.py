import unittest
from unittest.mock import patch
from local_routing import intent


class FastLocalIntent(unittest.TestCase):
    def test_checkpoint_requests_need_no_inference(self):
        with patch(
            "local_routing.build_opener",
            side_effect=AssertionError("Unexpected model call"),
        ):
            for question in (
                "Where did I leave off?",
                "Resume my work.",
                "What was I working on?",
                "Where was I?",
            ):
                with self.subTest(question=question):
                    self.assertEqual(intent(question), "checkpoint")

    def test_qualifiers_do_not_open_private_checkpoints(self):
        with patch("local_routing.build_opener", side_effect=OSError):
            self.assertEqual(intent("Where was I born?"), "chat")
            self.assertEqual(
                intent(
                    "Where did I leave off in a novel I am writing about someone else?"
                ),
                "chat",
            )
