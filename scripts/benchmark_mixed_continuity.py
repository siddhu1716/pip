"""Run the frozen continuity questions through paired phone capture and desktop search."""
import argparse
from collections import Counter
from io import BytesIO
import json
import math
import os
from pathlib import Path
from queue import Queue
import sys
import tempfile
import textwrap
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "fixtures")]

from continuity_corpus import corpus
from endpoint_robot import DeviceClient
from endpoint_server import serve
from endpoint_store import Endpoints
from memory import Journal
from phone_inbox import PhoneInbox
from retrieval import FAST, backend, index_batch
from saved_items import SavedItems


def screenshot(text):
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts" / "segoeui.ttf"), 26)
    image = Image.new("RGB", (900, 220), "#faf8f2")
    ImageDraw.Draw(image).multiline_text(
        (28, 25), "\n".join(textwrap.wrap(text, 55)), font=font, fill="#252d27", spacing=10
    )
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def capture(profile, library, rows):
    journal = Journal(profile)
    inbox = PhoneInbox(SimpleNamespace(j=journal, library=library, events=Queue()))
    endpoints = Endpoints(profile)
    server, cert = serve(profile, "127.0.0.1", 0, endpoints, inbox, lambda: None)
    records = {}
    try:
        phone = DeviceClient(f"https://127.0.0.1:{server.server_port}", cert)
        phone.pair(endpoints.invite("Reading phone", "phone"))
        for position, (project, note) in enumerate(rows):
            code, text = note.split(" ", 1)
            if journal.get("project") != project:
                journal.checkpoint(project, "Return to the workbench.")
            # Rotate every source across decisions and near-duplicate distractors.
            mode = ("Note", "Link", "Image")[(position % 4 + (position // 4) * 2) % 3]
            if mode == "Image":
                phone.request("image", raw=screenshot(text), timeout=60)
            elif mode == "Link":
                phone.request("save", {"text": "https://example.invalid/library/" + code.lower(), "reason": text})
            else:
                phone.request("save", {"text": text})
            with library.connection() as db:
                row = db.execute("SELECT id,kind,ocr FROM saves ORDER BY rowid DESC LIMIT 1").fetchone()
            if row is None or row["kind"] != mode or row["id"] in records:
                raise RuntimeError(f"The phone did not create the expected {mode} for {code}.")
            records[row["id"]] = {"code": code, "kind": mode, "ocr_read": bool(row["ocr"])}
    finally:
        server.shutdown()
        server.server_close()
        journal.db.close()
    return records


def metrics(results):
    count = len(results)
    top5 = sum(0 < r["rank"] <= 5 for r in results)
    return {
        "n": count, "top5": top5, "recall_at_5": top5 / count,
        "mrr": round(sum(1 / r["rank"] for r in results if r["rank"]) / count, 4),
        "p95_ms": sorted(r["ms"] for r in results)[math.ceil(0.95 * count) - 1],
    }


def score(library, records, queries):
    if backend() != FAST:
        raise RuntimeError("Start the local English semantic search pack before running the benchmark.")
    while index_batch(library):
        pass
    with library.connection() as db:
        if db.execute("SELECT count(*) FROM save_vector").fetchone()[0] != len(records):
            raise RuntimeError("Indexing did not cover the complete collection.")
    targets = {r["code"]: r for r in records.values()}
    results = []
    for group, question, target in queries:
        start = time.perf_counter()
        candidates = library.search(question, semantic=True)
        elapsed = round((time.perf_counter() - start) * 1000, 1)
        ids = [records[r["id"]]["code"] for r in candidates]
        results.append({
            "group": group, "query": question, "target": target, "kind": targets[target]["kind"],
            "rank": ids.index(target) + 1 if target in ids else 0, "top5": ids[:5], "ms": elapsed,
        })
    counts = Counter(r["kind"] for r in records.values())
    return {
        "collection": counts, "images_with_ocr": sum(r["ocr_read"] for r in records.values() if r["kind"] == "Image"),
        "metrics": metrics(results), "by_kind": {k: metrics([r for r in results if r["kind"] == k]) for k in counts},
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Destination for per-query ranks and timings")
    args = parser.parse_args()
    external_attempts = []

    def offline(event, arguments):
        if event == "socket.connect" and isinstance(arguments[1], tuple):
            if arguments[1][0] not in ("127.0.0.1", "localhost", "::1"):
                external_attempts.append(arguments[1][0])
                raise OSError("This benchmark requires offline capture and recall.")

    sys.addaudithook(offline)
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder)
        library = SavedItems(profile)
        rows, queries = corpus()
        result = score(library, capture(profile, library, rows), queries)
    result["external_attempts"] = len(external_attempts)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "results"}, indent=2))
    if external_attempts:
        raise SystemExit("The benchmark attempted an external connection.")
