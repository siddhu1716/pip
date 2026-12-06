"""Compare the pinned Colibri/Laya decision engine with Pip's 90 labelled router questions."""

import argparse
import csv
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


class Memory(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (s, ctypes.c_size_t)
        for s in (
            "peak_working_set",
            "working_set",
            "peak_paged",
            "paged",
            "peak_nonpaged",
            "nonpaged",
            "pagefile",
            "peak_pagefile",
        )
    ]


def benchmark(source, model):
    sys.path.insert(0, str(source))
    from openai_server import systemone_decision_record

    with (
        Path(__file__).resolve().parents[1]
        / "docs/validation/router-questions-windows.csv"
    ).open(encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    question = {
        "route": {
            "type": "choice",
            "instructions": "Which read-only answer source fits the question?",
            "criteria": {
                "checkpoint": "Resume prior work or recall a previously planned next action",
                "search": "Find a saved personal artifact, image, note or link",
                "chat": "Any other request, new advice or general conversation",
            },
        }
    }
    records = [
        {
            "payload": json.dumps(
                systemone_decision_record(
                    {"state": c["question"], "questions": question}
                )
            )
        }
        for c in cases
    ]
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "records.json"
        path.write_text(json.dumps(records))
        log = Path(work) / "results.jsonl"
        errors = Path(work) / "runtime.log"
        start = time.perf_counter()
        with (
            log.open("wb") as out,
            errors.open("wb") as err,
            subprocess.Popen(
                [source / "laya.exe", "--model", model, "--records", path],
                stdout=out,
                stderr=err,
                env=dict(os.environ, OMP_NUM_THREADS="3"),
            ) as p,
        ):
            try:
                p.wait(timeout=900)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                raise
            wall = time.perf_counter() - start
            if p.returncode:
                raise RuntimeError(errors.read_text(errors="replace")[-700:])
            memory = Memory()
            memory.size = ctypes.sizeof(memory)
            if not ctypes.windll.psapi.GetProcessMemoryInfo(
                wintypes.HANDLE(int(p._handle)), ctypes.byref(memory), memory.size
            ):
                raise OSError("Could not obtain peak working set")
        rows = [json.loads(line) for line in log.read_text().splitlines()]
    if len(rows) != len(cases):
        raise ValueError("Missing decisions")
    return {
        "engine": "Colibri/Laya",
        "threads": 3,
        "cases": len(cases),
        "wall_seconds": round(wall, 2),
        "peak_working_set_mib": round(memory.peak_working_set / 1024**2, 1),
        "rows": rows,
        "expected": [c["expected"] for c in cases],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.source.resolve(), args.model.resolve())))
