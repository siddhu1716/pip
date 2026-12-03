"""Verify a synthetic utterance reaches the real, Microsoft-signed VS Code window."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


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


def microphone_file(work, utterance=FIXTURE):
    # Leave time for the packaged WebView to attach its AudioWorklet to the
    # newly opened virtual device before the first word starts.
    path = work / "command-microphone.wav"
    with wave.open(str(utterance)) as source, wave.open(str(path), "wb") as fixture:
        fixture.setparams(source.getparams())
        fixture.writeframes(b"\0" * source.getframerate() * source.getsampwidth())
        fixture.writeframes(source.readframes(source.getnframes()))
    return path


def hosted_microphone_file():
    if (
        os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        or os.environ.get("GITHUB_ACTIONS") != "true"
    ):
        raise RuntimeError(
            "The shared synthetic microphone fixture requires a disposable hosted VM"
        )
    # The browser audio service can read this synthetic WAV without access to
    # the runner account's private TEMP folder. Restrict the grant to its fixture.
    folder = Path(
        tempfile.mkdtemp(
            prefix="pip-synthetic-audio-", dir=Path(os.environ["PUBLIC"]) / "Documents"
        )
    )
    path = microphone_file(folder)
    for item in (folder, path):
        subprocess.run(
            ["icacls.exe", str(item), "/grant", "*S-1-15-2-1:(RX)", "*S-1-15-2-2:(RX)"],
            check=True,
            capture_output=True,
        )
    return path


def microphone_args(path):
    # WebView2 forwards these switches as Windows arguments. Embedded quotes
    # in the filename make Chromium open a different path and deliver silence.
    return subprocess.list2cmdline(
        [
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            f"--use-file-for-fake-audio-capture={path.resolve(strict=True)}%noloop",
        ]
    )


@contextmanager
def hosted_microphone(executable, path):
    if path is None:
        yield
        return
    import winreg

    # Elevated WebView2 hosts ignore additional browser arguments from the
    # process environment. Configure only Pip's fixture device on the hosted VM.
    # Microsoft Learn: WebView2 security, "For an elevated host app".
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        or executable.name != "pip-desktop.exe"
    ):
        raise RuntimeError(
            "The virtual device is limited to the disposable installed Desk test"
        )
    key_name = r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
    log_file = path.with_suffix(".browser.log")
    flags = (
        microphone_args(path)
        + " "
        + subprocess.list2cmdline(["--enable-logging", f"--log-file={log_file}"])
    )
    with winreg.CreateKeyEx(
        winreg.HKEY_LOCAL_MACHINE,
        key_name,
        0,
        winreg.KEY_READ | winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY,
    ) as key:
        try:
            winreg.QueryValueEx(key, executable.name)
        except FileNotFoundError:
            pass
        else:
            raise RuntimeError("This runner already configures WebView options for Pip")
        winreg.SetValueEx(key, executable.name, 0, winreg.REG_SZ, flags)
        try:
            yield
        except Exception:
            if log_file.is_file():
                matches = [
                    line
                    for line in log_file.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines()
                    if any(
                        word in line.casefold()
                        for word in (
                            "fake device",
                            "wav",
                            "audio service",
                            "audioservice",
                        )
                    )
                ]
                print("Synthetic input diagnostics", matches[-15:], flush=True)
            raise
        finally:
            winreg.DeleteValue(key, executable.name)


def native_launch(desk, evidence, microphone):
    from windows import control, press_button
    from pywinauto.uia_defines import IUIA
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

    def visible_time():
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if editor_window():
                return time.perf_counter()
            time.sleep(0.025)
        raise AssertionError(
            "No visible signed VS Code window received the spoken launch"
        )

    uia = IUIA().iuia
    root = desk.element_info.element
    field = control(desk, "Ask Pip", "Edit")

    def speak(expect_editor):
        label = "Opening VS Code." if expect_editor else "Shared fix · Needs your input"
        ack = uia.CreatePropertyCondition(30005, label)
        if root.FindFirst(4, ack) or editor_window():
            raise AssertionError(
                "The test needs a changed result and a closed or minimized editor"
            )
        press_button(desk, "Talk")
        finish = control(desk, "Finish speaking", "Button")
        with wave.open(str(microphone)) as source:
            time.sleep(source.getnframes() / source.getframerate())
        with ThreadPoolExecutor(1) as observer:
            window = observer.submit(visible_time) if expect_editor else None
            released = time.perf_counter()
            finish.iface_invoke.Invoke()
            while not root.FindFirst(4, ack):
                if time.perf_counter() - released > 15:
                    raise AssertionError(
                        f"No changed result. Transcript: {field.iface_value.CurrentValue!r}"
                    )
                time.sleep(0.01)
            accepted = time.perf_counter()
            result = {
                "heard": field.iface_value.CurrentValue,
                "release_to_dispatch_ack_ms": round((accepted - released) * 1000, 1),
            }
            if window:
                result["release_to_visible_ms"] = round(
                    (window.result(timeout=20) - released) * 1000, 1
                )
            elif editor_window():
                raise AssertionError(
                    "A session question unexpectedly surfaced the editor"
                )
            return result

    trace = {
        **speak(True),
        "voice": "Microsoft David Desktop, synthetic fixture",
        "target": "Microsoft VS Code",
        "method": "File-backed WebView microphone, native Talk and Finish controls, visible window matched by signed executable",
    }
    (evidence / "windows-spoken-launch.json").write_text(
        json.dumps(trace, indent=2), encoding="utf-8"
    )
    print("Installed spoken launch", trace, flush=True)
    if os.environ.get("PIP_QA_VOICE_TRIALS") != "100":
        return

    import win32com.client
    import win32con
    from benchmark_speech import describe, synthesize_fixture

    speaker = win32com.client.Dispatch("SAPI.SpVoice")
    voices = [
        v
        for v in speaker.GetVoices()
        if any(
            int(language, 16) & 0x3FF == 9
            for language in v.GetAttribute("Language").split(";")
            if language
        )
    ]
    if not voices:
        raise AssertionError(
            "The installed speech benchmark needs an English Windows voice"
        )
    rows = [dict(trace, trial=1, request="open VS Code", rate=0)]
    fixture = microphone.with_name("next-utterance.wav")
    for i in range(1, 100):
        launch = i % 2 == 0
        if launch and editor_window():
            raise AssertionError("The previous session query opened the editor")
        for hwnd in editor_window():
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        speaker.Voice = voices[(i // 10) % len(voices)]
        speaker.Rate = (i // 2) % 5 - 2
        request = (
            ("open Visual Studio Code" if i // 20 % 2 else "open VS Code")
            if launch
            else "which of my coding sessions need me"
        )
        synthesize_fixture(speaker, fixture, request)
        microphone_file(microphone.parent, fixture)
        row = dict(
            speak(launch),
            trial=i + 1,
            request=request,
            voice=speaker.Voice.GetDescription(),
            rate=speaker.Rate,
        )
        rows.append(row)
        (evidence / "windows-spoken-trials.json").write_text(
            json.dumps(rows, indent=2), encoding="utf-8"
        )
        if len(rows) % 10 == 0:
            print("Verified installed spoken requests", len(rows), flush=True)
    warm = [r for r in rows[1:] if "release_to_visible_ms" in r]
    print(
        "Installed warm spoken editor requests",
        {
            "dispatch": describe([r["release_to_dispatch_ack_ms"] for r in warm]),
            "visible": describe([r["release_to_visible_ms"] for r in warm]),
        },
        flush=True,
    )
