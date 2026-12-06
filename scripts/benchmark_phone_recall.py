"""Time selective private-chat recall, including opening SQLite for every request."""

import json
import argparse
from pathlib import Path
import statistics
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from messaging import TelegramInbox
from saved_items import SavedItems


def measure(size=10000, trials=50):
    with tempfile.TemporaryDirectory() as root:
        library = SavedItems(root)
        inbox = TelegramInbox(library, SimpleNamespace(bot="fixture"))
        ident = library.message("synthetic benchmark")
        with library.connection() as db:
            db.executemany(
                """INSERT INTO telegram_share
                (bot,owner,message_id,save_id,body,filename,media_kind,file_id)
                VALUES ('fixture',1,?,?,?,'','','')""",
                ((i, ident, f"Lecture topic{i}") for i in range(size)),
            )
        times = []
        for i in range(trials):
            term = f"topic{i * (size // trials)}"
            start = time.perf_counter()
            method, result = inbox.recall(1, term)
            times.append((time.perf_counter() - start) * 1000)
            assert method == "sendMessage" and result["text"] == f"Lecture {term}"
        return dict(
            messages=size,
            correct=trials,
            p50_ms=round(statistics.median(times), 2),
            p95_ms=round(sorted(times)[(trials * 95 + 99) // 100 - 1], 2),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--messages", type=int, default=10000)
    parser.add_argument("--trials", type=int, default=50)
    args = parser.parse_args()
    if not 0 < args.trials <= args.messages:
        parser.error(
            "Choose at least one trial and at least as many messages as trials."
        )
    print(json.dumps(measure(args.messages, args.trials)))
