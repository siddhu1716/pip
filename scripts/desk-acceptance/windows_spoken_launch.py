"""Verify a synthetic utterance reaches the real, Microsoft-signed VS Code window."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time


def exercise(port, work, evidence):
    import win32api
    import win32com.client
    import win32gui
    import win32process

    sys.path.insert(
        0, str(Path(__file__).resolve().parents[2] / "apps/desktop/provider")
    )
    from benchmark_speech import synthesize_fixture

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
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    voices = list(voice.GetVoices("Language=409"))
    if not voices:
        raise RuntimeError("The Windows test image needs an English synthetic voice")
    voice.Voice = voices[0]
    wav = work / "synthetic-open-code.wav"
    synthesize_fixture(voice, wav, "open VS Code")
    out = evidence / "windows-spoken-launch.json"
    with subprocess.Popen(
        ["node", Path(__file__).with_suffix(".mjs"), port, wav, out]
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
        voice=voices[0].GetDescription(),
        target="Microsoft VS Code",
        method="Synthetic microphone stream, normal Talk and Finish controls, native Windows app and visible top-level window",
    )
    out.write_text(json.dumps(trace, indent=2), encoding="utf-8")
    print("Installed spoken launch", trace, flush=True)
