"""Drive the installed Desk in the disposable Windows standard-user profile."""

import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
import uuid

import win32api
import win32con
import win32event
import win32gui
import win32job
import win32process
import win32service
import win32com.client
from win32com.shell import shell

from benchmark_speech import describe, synthesize_fixture
from windows_commands import provider_stores


def visible_apps(desktop, job):
    windows = {}
    for hwnd in desktop.EnumDesktopWindows():
        if (
            not win32gui.IsWindowVisible(hwnd)
            or win32gui.IsIconic(hwnd)
            or not win32gui.GetWindowText(hwnd)
        ):
            continue
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            process = win32api.OpenProcess(0x1000, False, pid)
            try:
                if win32job.IsProcessInJob(process, job):
                    windows[hwnd] = Path(win32process.GetModuleFileNameEx(process, 0))
            finally:
                process.Close()
        except win32api.error:
            continue
    return windows


def run(spec, work):
    if ctypes.windll.shell32.IsUserAnAdmin():
        raise RuntimeError("Run speech acceptance as a standard user")
    driver = Path(__file__).parent
    local = work / "profile/AppData/Local"
    roaming = local.parent / "Roaming"
    exe, node = Path(spec["desk"]), Path(spec["node"])
    editor = local / "Programs/Microsoft VS Code/Code.exe"
    if not editor.is_file() or not exe.is_file():
        raise FileNotFoundError("The signed editor or the installed Desk is missing")
    os.environ.update(
        USERPROFILE=str(local.parent.parent),
        LOCALAPPDATA=str(local),
        APPDATA=str(roaming),
    )
    roaming.mkdir(parents=True, exist_ok=True)
    if Path(shell.SHGetKnownFolderPath(shell.FOLDERID_RoamingAppData, 0, 0)) != roaming:
        raise RuntimeError(
            "The Windows roaming-data location did not resolve to the disposable profile"
        )
    if Path(shell.SHGetKnownFolderPath(shell.FOLDERID_LocalAppData, 0, 0)) != local:
        raise RuntimeError(
            "The Windows local-data location did not resolve to the disposable profile"
        )
    stores = provider_stores(work)
    source_id = next((Path(stores["COPILOT_HOME"]) / "session-state").iterdir()).name
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    env = dict(os.environ, **stores)
    env.update(
        APPDATA=str(roaming),
        WEBVIEW2_USER_DATA_FOLDER=str(work / "webview"),
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-address=127.0.0.1 --remote-debugging-port={port} --autoplay-policy=no-user-gesture-required --use-fake-device-for-media-stream --use-fake-ui-for-media-stream",
    )
    desktop_name = "PipVoice" + uuid.uuid4().hex
    desktop = win32service.CreateDesktop(desktop_name, 0, win32con.GENERIC_ALL, None)
    job = win32job.CreateJobObject(None, desktop_name)
    limits = win32job.QueryInformationJobObject(
        job, win32job.JobObjectExtendedLimitInformation
    )
    limits["BasicLimitInformation"]["LimitFlags"] |= (
        win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    win32job.SetInformationJobObject(
        job, win32job.JobObjectExtendedLimitInformation, limits
    )
    startup = win32process.STARTUPINFO()
    station = win32service.GetUserObjectInformation(
        win32service.GetProcessWindowStation(), 2
    )
    startup.lpDesktop = station + "\\" + desktop_name
    flags = (
        win32con.CREATE_UNICODE_ENVIRONMENT
        | win32con.CREATE_SUSPENDED
        | win32con.CREATE_NO_WINDOW
    )
    process, thread, _, _ = win32process.CreateProcess(
        None,
        subprocess.list2cmdline([str(exe)]),
        None,
        None,
        False,
        flags,
        env,
        str(work),
        startup,
    )
    try:
        win32job.AssignProcessToJobObject(job, process)
        win32process.ResumeThread(thread)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/list", timeout=1
                ) as response:
                    if any(t.get("title") == "Pip Desk" for t in json.load(response)):
                        break
            except OSError:
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError(
                "The standard-user Desk did not expose its loopback test page"
            )
        subprocess.run(
            [node, driver / "windows_voice_prepare.mjs", port, source_id],
            check=True,
            timeout=55,
        )
        if not (roaming / "app.pipcompanion.desk").is_dir():
            raise AssertionError(
                "The installer failed to create an isolated Desk profile"
            )
        bench(
            desk=exe,
            desktop=desktop,
            job=job,
            work=work,
            node=node,
            port=port,
            editor=editor,
            count=spec["trials"],
        )
    finally:
        job.Close()
        win32event.WaitForSingleObject(process, 8000)
        thread.Close()
        process.Close()
        desktop.CloseDesktop()


def bench(*, desk, desktop, job, work, node, port, editor, count):
    speaker = win32com.client.Dispatch("SAPI.SpVoice")
    voices = [
        v
        for v in speaker.GetVoices()
        if any(
            int(lang, 16) & 1023 == 9
            for lang in v.GetAttribute("Language").split(";")
            if lang
        )
    ]
    if not voices or count not in (1, 100):
        raise ValueError(
            "The speech battery requires an English voice and one or 100 trials"
        )
    baseline = set(visible_apps(desktop, job).values()) | {desk}
    attention = "Shared fix · Needs your input"
    # Every group of ten status trials covers the same question with both
    # voices at five rates. Only Copilot is enabled in this disposable profile.
    questions = [
        ("which of my coding sessions need me", attention),
        ("Do any of my coding agents need a decision?", attention),
        ("Which developer agents have a question for me?", attention),
        ("Did Codex ask me to confirm anything?", "Enable Codex to see its sessions."),
        ("Does an assistant need me to choose between alternatives?", attention),
    ]
    results = []
    for i in range(count):
        for hwnd, path in visible_apps(desktop, job).items():
            if path == editor:
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        if editor in visible_apps(desktop, job).values():
            raise AssertionError(
                "The editor was already visible before the spoken command"
            )
        launch = i % 2 == 0
        if launch:
            request = "open Visual Studio Code" if i // 20 % 2 else "open VS Code"
            feedback = "Opening VS Code."
        else:
            request, feedback = questions[i // 20]
        speaker.Voice = voices[(i // 10) % len(voices)]
        speaker.Rate = (i // 2) % 5 - 2 if count > 1 else 0
        wav = work / "utterance.wav"
        synthesize_fixture(speaker, wav, request)
        trace_path = work / "current.json"
        cmd = [
            node,
            Path(__file__).with_name("windows_spoken_launch.mjs"),
            port,
            wav,
            trace_path,
            feedback,
        ]
        with subprocess.Popen(cmd) as driver:
            visible = None
            unexpected = set()
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                paths = set(visible_apps(desktop, job).values())
                unexpected.update(paths - baseline - {editor})
                if editor in paths and visible is None:
                    visible = time.time_ns() // 1_000_000
                if driver.poll() is not None and (
                    driver.returncode or not launch or visible is not None
                ):
                    break
                time.sleep(0.025)
            if driver.poll() is None:
                driver.kill()
            if driver.wait() or unexpected:
                raise AssertionError(
                    f"Spoken trial {i + 1} failed or opened an unexpected window: {[p.name for p in unexpected]}"
                )
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        if (launch and (visible is None or visible < trace["end_ms"])) or (
            not launch and visible is not None
        ):
            raise AssertionError(f"Trial {i + 1} failed the visible-editor check")
        trace.update(
            trial=i + 1,
            request=request,
            voice=speaker.Voice.GetDescription(),
            rate=speaker.Rate,
        )
        if launch:
            trace["release_to_visible_ms"] = visible - trace["end_ms"]
            trace["speech_end_to_visible_ms"] = (
                trace["release_to_visible_ms"] + trace["fixture_tail_ms"]
            )
        trace["release_to_dispatch_ack_ms"] = trace["end_to_dispatch_ack_ms"]
        results.append(trace)
        if i == 0:
            (work / "windows-spoken-launch.json").write_text(
                json.dumps(trace, indent=2)
            )
        (work / "windows-spoken-trials.json").write_text(json.dumps(results, indent=2))
        if (i + 1) % 10 == 0:
            print("Verified installed spoken requests", i + 1, flush=True)
    warm = [t for t in results[1:] if "speech_end_to_visible_ms" in t]
    print(
        "Correct",
        len(results),
        "warm speech end to dispatch",
        describe([r["estimated_speech_end_to_ack_ms"] for r in warm]),
        "to editor",
        describe([r["speech_end_to_visible_ms"] for r in warm]),
        "warm speech end to first rendered voice sample (all requests)",
        describe([r["speech_end_to_rendered_reply_ms"] for r in results[1:]]),
        flush=True,
    )


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve(strict=True)
    with (work / "voice-console.log").open("w", encoding="utf-8", buffering=1) as log:
        sys.stdout = sys.stderr = log
        try:
            run(json.loads((work / "spec.json").read_text(encoding="utf-8-sig")), work)
        except Exception:
            traceback.print_exc()
            raise
        (work / "succeeded").touch()
