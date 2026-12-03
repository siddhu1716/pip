"""Verify a synthetic utterance reaches the real, Microsoft-signed VS Code window."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time


FIXTURE = Path(__file__).with_name("fixtures") / "open-vs-code.wav"


def measure_recognition(helpers, evidence):
    import platform

    sys.path.insert(
        0, str(Path(__file__).resolve().parents[2] / "apps/desktop/provider")
    )
    from benchmark_speech import describe, normalize, recognizer

    wav = FIXTURE.read_bytes()
    timings = []
    start = time.perf_counter()
    with recognizer(helpers / "PipSpeech.exe", "whisper") as recognize:
        for _ in range(6):
            transcript = normalize(recognize(wav))
            timings.append((time.perf_counter() - start) * 1000)
            if transcript != "open vs code":
                raise AssertionError(f"Unexpected fixture transcript: {transcript!r}")
            start = time.perf_counter()
    result = {
        "architecture": platform.machine(),
        "fixture": FIXTURE.name,
        "correct": len(timings),
        "first_ms": round(timings[0], 1),
        "warm": describe(timings[1:]),
    }
    (evidence / "windows-installed-speech.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print("Installed speech recognition", result, flush=True)


def exercise(port, evidence):
    import win32api
    import win32gui
    import win32process

    expected = os.path.normcase(os.path.normpath(os.environ["PIP_QA_EDITOR"]))

    def editor_window():
        handles = []

        def check(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return
            if win32gui.GetClassName(
                hwnd
            ) != "Chrome_WidgetWin_1" or not win32gui.GetWindowText(hwnd):
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            try:
                handle = win32api.OpenProcess(0x1000, False, pid)
                try:
                    exe = win32process.GetModuleFileNameEx(handle, 0)
                finally:
                    handle.Close()
            except win32api.error:
                return
            if os.path.normcase(os.path.normpath(exe)) == expected:
                handles.append(hwnd)

        win32gui.EnumWindows(check, None)
        return handles

    if editor_window():
        raise AssertionError("The spoken-launch test needs a fresh editor window")
    out = evidence / "windows-spoken-launch.json"
    with subprocess.Popen(
        ["node", Path(__file__).with_suffix(".mjs"), port, FIXTURE, out]
    ) as driver:
        deadline = time.monotonic() + 40
        visible = None
        while time.monotonic() < deadline:
            if visible is None and editor_window():
                visible = time.time_ns() // 1_000_000
            if driver.poll() is not None and (driver.returncode or visible is not None):
                break
            time.sleep(0.025)
        if driver.poll() is None:
            driver.kill()
        if driver.wait() or visible is None:
            raise AssertionError(
                "The installed Desk did not open a visible Microsoft VS Code window"
            )
    trace = json.loads(out.read_text())
    if trace["end_ms"] > visible or trace["ack_ms"] < trace["end_ms"]:
        raise AssertionError("Inconsistent spoken launch observation times")
    trace.update(
        end_to_visible_ms=visible - trace["end_ms"],
        visible_ms=visible,
        voice="Microsoft David Desktop, synthetic fixture",
        target="Microsoft VS Code",
        method="Synthetic microphone stream, normal Talk and Finish controls, native Windows app and visible top-level window",
    )
    out.write_text(json.dumps(trace, indent=2), encoding="utf-8")
    print("Installed spoken launch", trace, flush=True)
