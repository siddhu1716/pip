"""Pip phone memory command line for Windows and macOS."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time

# Windows' bundled isolated Python deliberately excludes the caller's directory.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from phone_learning import (
    TOPICS,
    chat_messages,
    classify,
    model_url,
    preferences,
    process_pending,
)
from saved_items import SavedItems


def cloud_review(url, model, evidence):
    messages = chat_messages(evidence)
    estimated_tokens = sum((len(msg["content"]) + 3) // 4 + 4 for msg in messages)
    print(
        f"Send this text to {url} using {model}?\n{evidence}\n"
        f"Approximately {estimated_tokens} input tokens including instructions, up to 16 output tokens. "
        "Charges depend on your provider.",
        file=sys.stderr,
    )
    return sys.stdin.isatty() and input("Send this item? [y/N] ").strip().lower() == "y"


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    if sys.platform == "darwin":
        data = Path.home() / "Library/Application Support"
    elif os.name == "nt":
        data = Path(os.environ["APPDATA"])
    else:
        data = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share"))
    parser.add_argument(
        "--profile", type=Path, default=data / "app.pipcompanion.desk" / "phone-inbox"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser(
        "setup", help="Create or update this laptop's learning inbox"
    )
    setup.add_argument("--engine", choices=("rules", "local", "jev", "api"))
    setup.add_argument("--base", help="Model server base URL including /v1")
    setup.add_argument("--model", help="Model name served at that endpoint")
    setup.add_argument("--sender", help="Paired iMessage sender")
    setup.add_argument("--recipient", help="Receiving iMessage number")
    setup.add_argument(
        "--previews",
        choices=("on", "off"),
        help="Fetch public page descriptions for shared links",
    )
    commands.add_parser("status")
    commands.add_parser("pair-telegram")
    sync = commands.add_parser("sync")
    sync.add_argument("transport", choices=("imessage", "telegram"))
    listen = commands.add_parser("listen", help="Receive until you close this process")
    listen.add_argument("transport", choices=("imessage", "telegram"))
    commands.add_parser(
        "process", help="Retry pending local extraction and classification"
    )
    find = commands.add_parser("find")
    find.add_argument("query", nargs="?", default="")
    find.add_argument("--topic", choices=TOPICS)
    for name in ("classify", "read-media"):
        cmd = commands.add_parser(name)
        cmd.add_argument("id")
    opt = parser.parse_args(args)
    library = SavedItems(opt.profile)
    settings = preferences(library)
    if opt.command == "setup":
        updates = {
            key: getattr(opt, key)
            for key in settings
            if getattr(opt, key, None) is not None
        }
        settings.update(updates)
        if settings["engine"] != "rules":
            model_url(settings["engine"], settings["base"])
            if not settings["model"].strip():
                raise ValueError("Choose a model name.")
        with library.connection() as db:
            db.executemany(
                "INSERT OR REPLACE INTO phone_preferences VALUES(?,?)", updates.items()
            )
        return {
            "profile": str(opt.profile),
            "collection": "AIML",
            "engine": settings["engine"],
        }
    if opt.command == "status":
        from local_dictation import installed
        from reel_audio import ffmpeg_binary

        if sys.platform == "darwin":
            ocr_ready = all(
                importlib.util.find_spec(m) for m in ("AppKit", "Quartz", "Vision")
            )
        else:
            ocr_ready = (
                os.name == "nt"
                and bool(shutil.which("powershell.exe"))
                and Path(__file__).with_name("capture.ps1").is_file()
            )
        with library.connection() as db:
            pending = db.execute(
                "SELECT count(*) FROM phone_work WHERE done=0"
            ).fetchone()[0]
        return {
            "engine": settings["engine"],
            "collection": "AIML",
            "pending": pending,
            "screenshot_ocr_dependencies_available": ocr_ready,
            "clip_transcription_dependencies_available": bool(
                installed()
                and importlib.util.find_spec("sherpa_onnx")
                and ffmpeg_binary()
            ),
            "imessage_configured": bool(
                settings["sender"]
                and settings["recipient"]
                and os.getenv("SENDBLUE_API_KEY_ID")
                and os.getenv("SENDBLUE_API_SECRET_KEY")
            ),
            "telegram_token_available": bool(os.getenv("PIP_TELEGRAM_TOKEN")),
        }
    if opt.command == "pair-telegram" or (
        opt.command in ("sync", "listen") and opt.transport == "telegram"
    ):
        from messaging import TelegramClient, TelegramInbox

        inbox = TelegramInbox(library, TelegramClient(os.environ["PIP_TELEGRAM_TOKEN"]))
        if opt.command == "pair-telegram":
            state = inbox.state()
            return (
                {"paired": True}
                if state["owner"]
                else {"send_to_your_private_bot": state["code"]}
            )

        def receive():
            saved, notices = inbox.poll()
            return {"processed_shares": len(saved), "notices": notices}
    elif opt.command in ("sync", "listen"):
        from imessage_inbox import sync

        def receive():
            try:
                count = sync(library, settings["sender"], settings["recipient"])
            finally:
                completed, failed = process_pending(library)
            return {
                "receipts_seen": count,
                "processed_locally": completed,
                "retrying": failed,
            }

    if opt.command == "sync":
        return receive()
    if opt.command == "listen":
        from messaging import TelegramError

        if opt.transport == "imessage":
            # Setup errors stop here. The loop below only retries provider and network faults.
            from imessage_inbox import credentials

            credentials(settings["sender"], settings["recipient"])
        interval = 30 if opt.transport == "imessage" else 1
        delay = interval
        try:
            while True:
                try:
                    receive()
                    delay = interval
                except (TelegramError, OSError, ValueError, KeyError, sqlite3.OperationalError):
                    delay = min(300, max(5, delay * 2))
                    print(
                        f"Receiver unavailable. Retrying in {delay} seconds.",
                        file=sys.stderr,
                        flush=True,
                    )
                time.sleep(delay)
        except KeyboardInterrupt:
            return {"receiving": False}
    if opt.command == "process":
        completed, failed = process_pending(library)
        return {"processed_locally": completed, "retrying": failed}
    if opt.command == "find":
        rows = library.search(opt.query, topic=opt.topic, phone_only=True)
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "kind": r["kind"],
                "project": r["project"],
            }
            for r in rows
        ]
    if opt.command == "read-media":
        from media_context import analyze

        with library.connection() as db:
            item = db.execute("SELECT * FROM saves WHERE id=?", (opt.id,)).fetchone()
        if not item or item["kind"] not in ("Link", "Video", "Image"):
            raise ValueError("Select a saved link, video or image.")
        if item["kind"] == "Video":
            from reel_audio import transcript

            text = item["ocr"] or transcript(library.media / item["source"])
            if text:
                with library.connection() as db:
                    db.execute(
                        "UPDATE saves SET ocr=? WHERE id=? AND ocr=''", (text, opt.id)
                    )
                return {"id": opt.id, "audio_transcript_first_90_seconds": text}
        return {"id": opt.id, "evidence": analyze(library, item)}
    return {
        "id": opt.id,
        "topic": classify(
            library,
            opt.id,
            settings["engine"],
            base=settings["base"],
            model=settings["model"],
            approve=cloud_review,
        ),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(main(), indent=2, ensure_ascii=True))
    except KeyError as exc:
        sys.exit(f"Missing configuration or provider response field: {exc}")
    except (OSError, sqlite3.Error, ValueError, ImportError) as exc:
        sys.exit(str(exc))
