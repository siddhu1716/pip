"""Read-only Sendblue polling for an explicitly selected sender and Pip number."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
import zipfile

from media_context import public_response
from messaging import MAX_FILE
from phone_learning import receive_imessage, request_json


def download_attachment(url, directory):
    with public_response(url, accept="*/*", https_only=True) as response:
        length = response.getheader("Content-Length")
        expected = int(length) if length is not None else None
        if expected is not None and not 0 < expected <= MAX_FILE:
            raise ValueError("Phone attachments must be between 1 byte and 20 MB.")
        path = directory / "original.part"
        size = 0
        with path.open("wb") as out:
            while chunk := response.read(65536):
                size += len(chunk)
                if size > MAX_FILE:
                    raise ValueError("Phone attachment exceeds 20 MB.")
                out.write(chunk)
        if not size or (expected is not None and size != expected):
            raise OSError("Attachment transfer was incomplete.")
        suggested = Path(response.headers.get_filename() or "Phone attachment").name
    with path.open("rb") as src:
        head = src.read(16)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = ".png"
    elif head.startswith(b"\xff\xd8\xff"):
        ext = ".jpg"
    elif head.startswith(
        bytes.fromhex("d0cf11e0a1b11ae1")
    ) and suggested.lower().endswith(".ppt"):
        ext = ".ppt"
    elif head.startswith(b"PK\x03\x04") and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as deck:
            if "ppt/presentation.xml" not in deck.namelist():
                raise ValueError("This attachment is not a PowerPoint presentation.")
        ext = ".pptx"
    elif head[4:8] == b"ftyp":
        ext = ".heic" if head[8:12] in (b"heic", b"heix", b"mif1", b"hevc") else ".mp4"
    else:
        raise ValueError("Unsupported phone attachment format.")
    # The provider filename is display metadata. Keep it out of filesystem paths.
    dest = directory / ("attachment" + ext)
    path.rename(dest)
    return dest


def credentials(sender, recipient):
    if not sender.strip() or not recipient.strip() or sender == recipient:
        raise ValueError("Select the sender and the separate receiving Pip number.")
    return {
        "sb-api-key-id": os.environ["SENDBLUE_API_KEY_ID"],
        "sb-api-secret-key": os.environ["SENDBLUE_API_SECRET_KEY"],
    }


def sync(
    library,
    sender,
    recipient,
    *,
    fetch=request_json,
    download=download_attachment,
    clock=None,
):
    headers = credentials(sender, recipient)
    end = clock or datetime.now(timezone.utc)
    key = f"sendblue-cursor/{sender}/{recipient}"
    with library.connection() as db:
        db.execute(
            "INSERT OR IGNORE INTO phone_preferences VALUES(?,?)",
            (key, (end - timedelta(days=1)).isoformat()),
        )
        row = db.execute(
            "SELECT value FROM phone_preferences WHERE key=?", (key,)
        ).fetchone()
    # Fix the upper bound across pages. Revisit the boundary on the next pass.
    start = datetime.fromisoformat(row[0]) - timedelta(minutes=1)
    offset = 0
    received = 0
    errors = 0
    rejected = 0
    while True:
        query = urlencode(
            dict(
                is_outbound="false",
                service="iMessage",
                from_number=sender,
                sendblue_number=recipient,
                created_at_gte=start.isoformat(),
                created_at_lte=end.isoformat(),
                order_by="createdAt",
                order_direction="asc",
                limit=50,
                offset=offset,
            )
        )
        payload = fetch(
            "https://api.sendblue.co/api/v2/messages?" + query,
            headers=headers,
            limit=2_000_000,
        )
        rows = payload["data"]
        if not isinstance(rows, list) or len(rows) > 50:
            raise ValueError("Unexpected iMessage response.")
        for msg in rows:
            try:
                if receive_imessage(library, msg, sender, recipient, download):
                    received += 1
            except OSError:
                errors += 1
            except ValueError:
                rejected += 1
        more = payload.get("pagination", {}).get("hasMore", len(rows) == 50)
        if not more:
            break
        if not rows:
            raise ValueError("The iMessage provider returned an incomplete page.")
        offset += len(rows)
    if rejected:
        print(
            f"Pip skipped {rejected} iMessage item(s) in an unsupported format or size.",
            file=sys.stderr,
        )
    if errors:
        raise OSError(
            f"{errors} iMessage item(s) could not be saved. Later items were processed. "
            "The receiver will retry this interval."
        )
    with library.connection() as db:
        db.execute(
            """INSERT INTO phone_preferences VALUES(?,?) ON CONFLICT(key)
            DO UPDATE SET value=excluded.value WHERE excluded.value>phone_preferences.value""",
            (key, end.isoformat()),
        )
    return received
