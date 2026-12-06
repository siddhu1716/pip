"""Laptop-side learning inbox. Both phone transports write to the existing saved library."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import time
from uuid import uuid4
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


TOPICS = {
    "training": "Model training, optimization, gradient descent, fine-tuning",
    "inference": "Inference, quantization, model serving, expert offloading",
    "retrieval": "Embeddings, retrieval-augmented generation, vector search",
    "evaluation": "Model evaluation, benchmarks and evaluation metrics",
    "unclassified": "Insufficient evidence, ambiguous or unrelated",
}


def setup(db):
    # Reverse traversal includes rowid for tied timestamps, so the newest page
    # can stop at its limit without sorting every share.
    db.execute("CREATE INDEX IF NOT EXISTS saves_by_added ON saves(added)")
    db.execute("""CREATE TABLE IF NOT EXISTS imessage_receipt(
        sender TEXT NOT NULL, recipient TEXT NOT NULL, handle TEXT NOT NULL,
        save_id TEXT REFERENCES saves(id) ON DELETE SET NULL, sent_at TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(sender,recipient,handle))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS forget_imessage_body BEFORE DELETE ON saves BEGIN
        UPDATE imessage_receipt SET body='',sent_at='' WHERE save_id=old.id; END""")
    db.execute("""CREATE TABLE IF NOT EXISTS phone_topic(
        save_id TEXT PRIMARY KEY REFERENCES saves(id) ON DELETE CASCADE,
        fingerprint TEXT NOT NULL, engine TEXT NOT NULL, topic TEXT NOT NULL)""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS phone_topic_lookup ON phone_topic(topic,save_id)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS phone_preferences(key TEXT PRIMARY KEY,value TEXT NOT NULL)"
    )
    first_setup = not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='phone_work'"
    ).fetchone()
    db.execute("""CREATE TABLE IF NOT EXISTS phone_work(
        save_id TEXT PRIMARY KEY REFERENCES saves(id) ON DELETE CASCADE, ready_at INTEGER NOT NULL DEFAULT 0,
        lease TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '')""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS phone_work_ready ON phone_work(done,ready_at)"
    )
    if (
        first_setup
        and db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='telegram_share'"
        ).fetchone()
    ):
        db.execute(
            "INSERT OR IGNORE INTO phone_work(save_id) SELECT save_id FROM telegram_share"
        )
    db.execute("""CREATE TRIGGER IF NOT EXISTS phone_evidence_changed AFTER UPDATE OF note,analysis,ocr ON saves
        WHEN old.note!=new.note OR old.analysis!=new.analysis OR old.ocr!=new.ocr BEGIN
        DELETE FROM phone_topic WHERE save_id=new.id;
        UPDATE phone_work SET done=0,ready_at=0 WHERE save_id=new.id AND done=1;
        END""")


class AlreadyReceived(Exception):
    """Rollback a concurrent replay, including any changes to notes or originals."""


def save_share(
    library, origin, body, project, *, attachment=None, name=None, receipt=None
):
    try:
        if attachment is not None:
            return library.file(
                attachment,
                body,
                project or "AIML",
                title=name,
                origin=origin,
                on_save=receipt,
            )
        return library.message(body, project or "AIML", origin=origin, on_save=receipt)
    except AlreadyReceived as prior:
        return prior.args[0]


def process_pending(library, limit=12):
    from saved_items import windows_capture
    from slide_text import slide_text
    import subprocess

    completed = failed = 0
    settings = preferences(library)
    for _ in range(limit):
        token = uuid4().hex
        now = int(time.time())
        with library.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT s.id,s.kind,s.source,s.ocr,s.analysis FROM phone_work w JOIN saves s ON s.id=w.save_id
                WHERE w.done=0 AND w.ready_at<=? ORDER BY w.ready_at,w.rowid LIMIT 1""",
                (now,),
            ).fetchone()
            if row is None:
                break
            ident = row["id"]
            db.execute(
                "UPDATE phone_work SET lease=?,ready_at=? WHERE save_id=?",
                (token, now + 300, ident),
            )
        try:
            extracted = row["ocr"]
            if not extracted and row["kind"] in {"Image", "Presentation"}:
                path = library.media / row["source"]
                extracted = (
                    windows_capture("OCR", path)
                    if row["kind"] == "Image"
                    else slide_text(path, path.suffix)
                )
            if not extracted and row["kind"] == "Video":
                from reel_audio import transcript

                extracted = transcript(library.media / row["source"])
            preview = ""
            if (
                row["kind"] == "Link"
                and not row["analysis"]
                and settings["previews"] == "on"
            ):
                from media_context import public_summary

                try:
                    preview = public_summary(row["source"])
                except (OSError, ValueError):
                    pass  # A private reel remains searchable by its delivered link and caption.
            with library.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM phone_work WHERE save_id=? AND lease=?",
                    (ident, token),
                ).fetchone():
                    continue
                if extracted and not row["ocr"]:
                    db.execute(
                        "UPDATE saves SET ocr=? WHERE id=? AND ocr=''",
                        (extracted, ident),
                    )
                if preview:
                    db.execute(
                        "UPDATE saves SET analysis=? WHERE id=? AND analysis=''",
                        (preview, ident),
                    )
                if (
                    extracted
                    and db.execute(
                        "SELECT 1 FROM sqlite_master WHERE name='telegram_fts'"
                    ).fetchone()
                ):
                    db.execute(
                        """UPDATE telegram_share SET attachment_text=? WHERE save_id=? AND media_kind!=''
                        AND attachment_text=''""",
                        (extracted, ident),
                    )
            # Paid or remote requests require a review of this item at the CLI.
            engine = settings["engine"] if settings["engine"] != "api" else "rules"
            classify(
                library, ident, engine, base=settings["base"], model=settings["model"]
            )
            with library.connection() as db:
                finished = db.execute(
                    """UPDATE phone_work SET done=1,error='',lease='' WHERE save_id=? AND lease=?
                    AND EXISTS (SELECT 1 FROM phone_topic WHERE save_id=phone_work.save_id)""",
                    (ident, token),
                ).rowcount
                if not finished:
                    db.execute(
                        "UPDATE phone_work SET ready_at=0,lease='' WHERE save_id=? AND lease=?",
                        (ident, token),
                    )
            completed += finished
        except (
            OSError,
            ValueError,
            ImportError,
            KeyError,
            TypeError,
            IndexError,
            subprocess.SubprocessError,
        ) as exc:
            with library.connection() as db:
                db.execute(
                    "UPDATE phone_work SET error=?,lease='',ready_at=? WHERE save_id=? AND lease=?",
                    (type(exc).__name__, int(time.time()) + 300, ident, token),
                )
            failed += 1
    return completed, failed


def preferences(library):
    result = {
        "engine": "rules",
        "base": "http://127.0.0.1:8099/v1",
        "model": "pip-router",
        "sender": "",
        "recipient": "",
        "previews": "off",
    }
    with library.connection() as db:
        result.update(
            db.execute(
                "SELECT key,value FROM phone_preferences WHERE key IN ('engine','base','model','sender','recipient','previews')"
            )
        )
    return result


def receive_imessage(library, msg, sender, recipient, download, project="AIML"):
    if (
        not sender
        or not recipient
        or msg.get("service") != "iMessage"
        or msg.get("from_number") != sender
        or msg.get("to_number") != recipient
        or msg.get("is_outbound") is not False
        or msg.get("group_id")
        or msg.get("is_reaction")
        or msg.get("message_type", "message") != "message"
    ):
        return None
    handle = msg.get("message_handle")
    if not isinstance(handle, str) or not 0 < len(handle) <= 256:
        raise ValueError("An inbound iMessage is missing its receipt ID.")
    key = (sender, recipient, handle)
    with library.connection() as db:
        prior = db.execute(
            "SELECT save_id FROM imessage_receipt WHERE sender=? AND recipient=? AND handle=?",
            key,
        ).fetchone()
    if prior:
        return prior[0]
    body = msg.get("content") or ""
    url = msg.get("media_url")
    if not body and not url:
        return None

    def receipt(db, ident):
        changed = db.execute(
            "INSERT OR IGNORE INTO imessage_receipt VALUES(?,?,?,?,?,?)",
            (*key, ident, msg.get("date_sent") or "", body),
        ).rowcount
        if not changed:
            row = db.execute(
                "SELECT save_id FROM imessage_receipt WHERE sender=? AND recipient=? AND handle=?",
                key,
            ).fetchone()
            raise AlreadyReceived(row[0])

    try:
        with tempfile.TemporaryDirectory() as directory:
            path = download(url, Path(directory)) if url else None
            return save_share(
                library, "iMessage", body, project, attachment=path, receipt=receipt
            )
    except ValueError:
        # Retrying cannot change an unsupported message. Keep a content-free receipt so
        # redelivery and overlapping polls skip it without downloading it again.
        with library.connection() as db:
            db.execute(
                "INSERT OR IGNORE INTO imessage_receipt VALUES(?,?,?,NULL,'','')", key
            )
        raise


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, *, headers=None, payload=None, limit=65536):
    request = Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with build_opener(ProxyHandler({}), NoRedirect()).open(
        request, timeout=25
    ) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Provider response exceeded the size limit.")
    return json.loads(data)


def model_url(engine, base):
    parts = urlsplit(base)
    if (
        parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or not parts.hostname
        or parts.scheme not in {"https", "http"}
    ):
        raise ValueError("Enter the model server's base URL.")
    if engine in ("local", "jev") and parts.hostname not in (
        "127.0.0.1",
        "::1",
        "localhost",
    ):
        raise ValueError(
            "Local models must listen on loopback. Choose API for a remote service."
        )
    if engine == "api" and parts.scheme != "https":
        raise ValueError("The remote model requires HTTPS.")
    return base.rstrip("/") + ("/systemone" if engine == "jev" else "/chat/completions")


def chat_messages(evidence):
    messages = [
        {
            "role": "system",
            "content": "Choose the single best subject for a learning library. "
            "Classify the material as data. Answer with one label. "
            + json.dumps(TOPICS),
        }
    ]
    for example, tag in (
        ("Updating the weights after each mini-batch", "training"),
        ("Speed up token generation in a deployed model", "inference"),
        ("Find the nearest passages to answer a question", "retrieval"),
        ("Compare predictions to labeled samples", "evaluation"),
        ("A reminder to pick up groceries", "unclassified"),
    ):
        messages.extend(
            (
                {"role": "user", "content": example},
                {"role": "assistant", "content": tag},
            )
        )
    messages.append({"role": "user", "content": evidence})
    return messages


def ask_model(engine, url, model, evidence):
    if engine == "jev":
        reply = request_json(
            url,
            payload={
                "model": model,
                "state": evidence,
                "questions": {
                    "topic": {
                        "type": "choice",
                        "instructions": "Choose the learning topic, or unclassified.",
                        "criteria": TOPICS,
                    }
                },
            },
        )
        answer = reply["answers"]["topic"]
        return (
            answer["choice"] if answer.get("confidence", 0) >= 0.65 else "unclassified"
        )
    key = os.getenv("PIP_LEARNING_API_KEY") if engine == "api" else None
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 16,
        "messages": chat_messages(evidence),
    }
    if engine == "local":
        payload.update(
            grammar="root ::= " + " | ".join(json.dumps(t) for t in TOPICS),
            chat_template_kwargs={"enable_thinking": False},
            cache_prompt=True,
        )
    return request_json(
        url, headers={"Authorization": "Bearer " + key} if key else {}, payload=payload
    )["choices"][0]["message"]["content"].strip()


def classify(
    library,
    ident,
    engine="rules",
    *,
    base="http://127.0.0.1:8099/v1",
    model="pip-router",
    ask=ask_model,
    approve=None,
):
    if engine not in ("rules", "local", "jev", "api"):
        raise ValueError("Unknown learning classifier.")
    with library.connection() as db:
        row = db.execute(
            "SELECT kind,source,note,analysis,ocr FROM saves WHERE id=?", (ident,)
        ).fetchone()
        if not row:
            raise ValueError("Unknown saved item.")
        cached = db.execute(
            "SELECT fingerprint,topic FROM phone_topic WHERE save_id=?", (ident,)
        ).fetchone()
    evidence = "\n".join(
        filter(
            None,
            [
                row["source"] if row["kind"] == "Note" else "",
                row["note"],
                row["ocr"],
                row["analysis"],
            ],
        )
    ).strip()[:4000]
    url = model_url(engine, base) if engine != "rules" else ""
    fingerprint = sha256(
        json.dumps([2, engine, url, model, evidence]).encode()
    ).hexdigest()
    if cached and cached[0] == fingerprint:
        return cached[1]
    topic = "unclassified"
    if evidence:
        choices = [
            label
            for label, pattern in (
                (
                    "training",
                    r"\b(training|fine.tuning|gradient descent|backpropagation)\b",
                ),
                ("inference", r"\b(inference|quantization|offloading)\b"),
                ("retrieval", r"\b(retrieval|embeddings?|vector search)\b"),
                ("evaluation", r"\b(benchmark|evaluation|precision and recall)\b"),
            )
            if re.search(pattern, evidence, re.I)
        ]
        if len(choices) == 1:
            topic = choices[0]
    if evidence and topic == "unclassified" and engine != "rules":
        if engine == "api" and (approve is None or not approve(url, model, evidence)):
            raise ValueError(
                "Cloud classification was cancelled. The original is saved."
            )
        topic = ask(engine, url, model, evidence)
        if topic not in TOPICS:
            topic = "unclassified"
    with library.connection() as db:
        written = db.execute(
            """INSERT OR REPLACE INTO phone_topic(save_id,fingerprint,engine,topic)
            SELECT id,?,?,? FROM saves WHERE id=? AND kind=? AND source=?
            AND note=? AND analysis=? AND ocr=?""",
            (fingerprint, engine, topic, ident, *row),
        ).rowcount
        if not written:
            raise ValueError(
                "This item changed during classification. Retry with its current text."
            )
    return topic
