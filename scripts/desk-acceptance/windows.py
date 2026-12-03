"""Exercise the installed Pip Desk via Windows UI Automation on a disposable runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager, nullcontext

from comtypes import COMError
from PIL import Image, ImageChops, ImageGrab
from pywinauto import Desktop
from pywinauto.uia_defines import NoPatternInterfaceError
import win32gui
import win32con
import win32process
import win32ts
import win32api
from windows_viewer import assert_viewer_received
from win32com.shell import shell, shellcon


def wait_for(get, description, timeout=20):
    end = time.monotonic() + timeout
    last_error = None
    while True:
        try:
            value = get()
            if value:
                return value
        except COMError as error:
            # WebView2 can replace its accessibility provider during a relaunch.
            # Only the read-only lookup is repeated within its original deadline.
            last_error = error
        if time.monotonic() >= end:
            raise AssertionError(f"Timed out waiting for {description}") from last_error
        time.sleep(.25)


@contextmanager
def offline(executable):
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Run this installed UI test on a disposable GitHub-hosted Windows runner.")
    runtimes = set()
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if location := os.environ.get(key):
            runtimes.update((Path(location) / "Microsoft/EdgeWebView/Application").glob("*/msedgewebview2.exe"))
    if not runtimes:
        raise RuntimeError("Could not locate the installed WebView2 runtime for the offline check.")
    group = "Pip Desk offline test " + uuid.uuid4().hex
    env = dict(os.environ, PIP_TEST_RULE_GROUP=group)
    shell = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command"]
    # Windows Firewall rejects some 8.3 %TEMP% aliases as program paths.
    # Use the same known-good installer directory and normalize all rule paths.
    with tempfile.TemporaryDirectory(prefix="pip-firewall-probe-", dir=executable.parent) as folder:
        probe = Path(folder) / "curl.exe"
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32/curl.exe", probe)

        def reaches_remote():
            result = subprocess.run([probe, "--disable", "--silent", "--head", "--noproxy", "*", "--output", "NUL",
                                     "--connect-timeout", "3", "--max-time", "6", "https://github.com/"])
            return result.returncode == 0

        wait_for(reaches_remote, "HTTPS connectivity before installing the temporary rules")
        try:
            for path in [executable, executable.parent / "providers/python.exe",
                         executable.parent / "providers/PipSpeech.exe", *sorted(runtimes), probe]:
                path = path.resolve(strict=True)
                print(f"Installing temporary outbound block for {path}", flush=True)
                subprocess.run(shell + [
                    "New-NetFirewallRule -DisplayName $env:PIP_TEST_RULE_GROUP -Group $env:PIP_TEST_RULE_GROUP "
                    "-Direction Outbound -Action Block -Profile Any -Program $env:PIP_TEST_RULE_APP "
                    "-ErrorAction Stop | Out-Null"
                ], env=dict(env, PIP_TEST_RULE_APP=str(path)), check=True)
            wait_for(lambda: not reaches_remote(), "the outbound program rule to block a real HTTPS connection")
            yield
            if reaches_remote():
                raise AssertionError("The offline probe regained network access during the installed test.")
        finally:
            subprocess.run(shell + [
                "Get-NetFirewallRule -Group $env:PIP_TEST_RULE_GROUP -ErrorAction SilentlyContinue "
                "| Remove-NetFirewallRule -ErrorAction Stop"
            ], env=env, check=True)
            wait_for(reaches_remote, "HTTPS connectivity after removing the temporary rules")


@contextmanager
def launch(executable, webview_profile, picker_folder, *, startup_sample=None, extra_env=None, accounting_job=None, microphone=None):
    browser_args = "--force-renderer-accessibility=complete"
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        webview_profile.with_suffix(".qa-port").write_text(str(port))
        browser_args += f" --remote-debugging-address=127.0.0.1 --remote-debugging-port={port}"
        if microphone:
            browser_args += (" --use-fake-device-for-media-stream --use-fake-ui-for-media-stream "
                             f'--use-file-for-fake-audio-capture="{microphone.resolve(strict=True)}%noloop"')
    env = dict(os.environ, WEBVIEW2_USER_DATA_FOLDER=str(webview_profile),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=browser_args)
    if extra_env:
        env.update(extra_env)
    started = time.perf_counter()
    process = subprocess.Popen([executable], env=env, cwd=picker_folder)
    if accounting_job is not None:
        import win32job
        win32job.AssignProcessToJobObject(accounting_job, int(process._handle))
    dispatched = time.perf_counter()
    win = Desktop(backend="win32").window(process=process.pid, title="Pip Desk")
    try:
        win.wait("visible", timeout=40)
        # WebView2 accessibility descendants can belong to the renderer process.
        # Bind to the native HWND, then traverse without a PID filter on descendants.
        desk = Desktop(backend="uia").window(handle=win.handle)
        try:
            start_button = control(desk, "Choose screenshot", "Button", timeout=40)
            usable = time.perf_counter()
            if startup_sample is not None:
                startup_sample["launch_to_usable_ms"] = round((usable - started) * 1000, 2)
                startup_sample["process_dispatch_ms"] = round((dispatched - started) * 1000, 2)
            activate(win.handle, start_button)
            if microphone:
                from win32com.client import GetObject
                children = GetObject("winmgmts:").ExecQuery(
                    f"SELECT CommandLine FROM Win32_Process WHERE ParentProcessId={process.pid} "
                    "AND Name='msedgewebview2.exe'"
                )
                virtual_input = False
                for child in children:
                    args = child.CommandLine or ""
                    # The registry contains the resolved long filename. TEMP on a
                    # hosted runner can still contain a DOS short-name component.
                    fixture_path = str(microphone.resolve(strict=True)).casefold()
                    fixture_attached = fixture_path in args.replace("/", "\\").casefold()
                    fake_device = "--use-fake-device-for-media-stream" in args
                    fake_file = "--use-file-for-fake-audio-capture" in args
                    virtual_input |= fake_device and fake_file and fixture_attached
                    print("Installed WebView test configuration", {
                        "virtual_microphone": fake_device and fake_file,
                        "expected_fixture": fixture_attached,
                        "debugger_requested": "--remote-debugging-port=" in args,
                        "temporary_profile": str(webview_profile).lower() in args.lower(),
                    }, flush=True)
                if not virtual_input:
                    raise AssertionError("The hosted Desk did not attach the file-backed virtual microphone")
            yield desk, process.pid, win.handle
        except Exception:
            print("Accessible Pip content:", [
                (e.element_info.control_type, e.element_info.name, e.element_info.automation_id)
                for e in desk.descendants()[:90]
            ], flush=True)
            raise
    finally:
        if process.poll() is None:
            if win.exists(timeout=1):
                win.close()
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
                raise AssertionError("The Desk did not quit normally")


def control(desk, name, kind, *, auto_id=None, timeout=15):
    candidates = [desk.child_window(title=name, control_type=kind)]
    if auto_id:
        candidates.append(desk.child_window(auto_id=auto_id, control_type=kind))

    def find():
        for candidate in candidates:
            if candidate.exists(timeout=.1):
                return candidate.wrapper_object()
        return None

    return wait_for(find, f"{kind} {name!r}", timeout)


def fill(element, value):
    # Chromium exposes accessible text replacement through ValuePattern. It works
    # even on hosted desktops where no physical input device owns the foreground.
    element.iface_value.SetValue(value)
    wait_for(lambda: element.iface_value.CurrentValue == value, "the edit control to accept its value")


def press_button(desk, label):
    button = control(desk, label, "Button")
    try:
        button.iface_invoke.Invoke()
    except NoPatternInterfaceError:
        # aria-pressed navigation buttons expose TogglePattern in Chromium.
        button.iface_toggle.Toggle()


def choose_fixture(pid, chosen, title="Choose a screenshot"):
    panel = Desktop(backend="win32").window(process=pid, class_name="#32770", title=title)
    panel.wait("visible", timeout=20)
    dialog = Desktop(backend="uia").window(handle=panel.handle)
    try:
        item = next((e for e in dialog.descendants(control_type="ListItem")
                     if e.element_info.name in (chosen.name, chosen.stem)), None)
        if item is not None:
            item.select()
        # Some fresh shell profiles open the user's Documents known folder regardless
        # of cwd. Use the exact accessible file-name input observed in the native dialog.
        input_id = "1152" if chosen.is_dir() else "1148"
        filename = dialog.child_window(auto_id=input_id, control_type="Edit").wrapper_object()
        filename.iface_value.SetValue(str(chosen))
        wait_for(lambda: filename.iface_value.CurrentValue == str(chosen), "the full native file name")
        # Clicking a shell button by the global Win32 ID can hit a hidden wrapper;
        # use the actual control exposed by the visible file dialog.
        buttons = [b for b in dialog.descendants()
                   if b.element_info.control_type in ("Button", "SplitButton")
                   and b.element_info.automation_id == "1" and b.is_visible()]
        if len(buttons) != 1:
            raise AssertionError(f"Expected one Open button, found {len(buttons)}.")
        buttons[0].iface_invoke.Invoke()
        panel.wait_not("visible", timeout=12)
    except Exception:
        if panel.exists(timeout=.2):
            details = []
            for e in dialog.descendants():
                info = e.element_info
                if info.control_type in ("Edit", "ListItem", "ComboBox", "Button", "SplitButton"):
                    try:
                        value = e.iface_value.CurrentValue
                    except Exception:
                        value = ""
                    details.append((info.control_type, info.name, info.automation_id, value))
            print("File dialog controls:", details[:100], flush=True)
        print("Window titles:", [w.window_text() for w in Desktop(backend="win32").windows()
                                if w.window_text()][:24], flush=True)
        raise


def visible_text(desk, label, timeout=20):
    def find():
        exact = desk.child_window(title=label, control_type="Text", found_index=0)
        if exact.exists(timeout=.05):
            result = exact.wrapper_object()
            if not result.is_visible():
                try:
                    result.iface_scroll_item.ScrollIntoView()
                except NoPatternInterfaceError:
                    pass
            if result.is_visible():
                return True
        # A sentence composed from JSX expressions can map to successive UIA Text
        # nodes, for example "Matched " and "reason". Read document-order text.
        names = [e.element_info.name.strip() for e in desk.descendants(control_type="Text")
                 if e.element_info.name and e.is_visible()]
        return label in " ".join(names)

    wait_for(find, f"visible text {label!r}", timeout)


def select_project(desk, project):
    combo = control(desk, "Saved project", "ComboBox", auto_id="resume-project")
    wait_for(combo.is_enabled, "the saved-project selector")
    if combo.iface_value.CurrentValue == project:
        return
    combo.expand()
    option = wait_for(lambda: next(iter(combo.descendants(title=project, control_type="ListItem")), None),
                      f"the saved project {project!r}")
    option.iface_selection_item.Select()
    wait_for(lambda: combo.iface_value.CurrentValue == project, "the selected project")
    if combo.iface_expand_collapse.CurrentExpandCollapseState == 1:
        combo.collapse()


def set_minutes(desk, minutes):
    field = desk.child_window(auto_id="focus-minutes").wrapper_object()
    try:
        fill(field, str(minutes))
    except NoPatternInterfaceError:
        field.iface_range_value.SetValue(float(minutes))
        wait_for(lambda: field.iface_range_value.CurrentValue == minutes, "one-minute focus duration")


def activate(hwnd, element):
    foreground = win32gui.GetForegroundWindow()
    print("Before activation:", {"session": win32ts.ProcessIdToSessionId(os.getpid()),
          "foreground_class": win32gui.GetClassName(foreground) if foreground else None,
          "foreground_title": win32gui.GetWindowText(foreground) if foreground else None,
          "foreground_session": win32ts.ProcessIdToSessionId(win32process.GetWindowThreadProcessId(foreground)[1])
          if foreground else None}, flush=True)
    if foreground != hwnd:
        try:
            element.element_info.element.SetFocus()
            if win32gui.GetForegroundWindow() != hwnd:
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                win32gui.SetForegroundWindow(hwnd)
        except (COMError, win32gui.error) as error:
            print(f"Native activation returned {error!r}", flush=True)
    return win32gui.GetForegroundWindow() == hwnd


def different_screens(before, after):
    def content(image):
        return image.convert("RGB").resize((160, 100), Image.Resampling.BOX)

    channels = ImageChops.difference(content(before), content(after)).split()
    largest = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    return sum(largest.histogram()[19:]) > 160 * 100 * .02


def capture_window(hwnd, path, *, previous=None):
    # PrintWindow can return an obsolete WebView surface after navigation. Read
    # the actual presented client, and only while Pip owns those screen pixels.
    last = None
    with Image.open(previous) if previous else nullcontext() as baseline:
        def frame():
            nonlocal last
            if win32gui.GetForegroundWindow() != hwnd:
                return False
            left, top, right, bottom = win32gui.GetClientRect(hwnd)
            x, y = win32gui.ClientToScreen(hwnd, (left, top))
            end_x, end_y = win32gui.ClientToScreen(hwnd, (right, bottom))
            # VM displays can be smaller than the default client and title bar.
            area = win32api.GetMonitorInfo(win32api.MonitorFromWindow(hwnd, 2))["Work"]
            x, y, end_x, end_y = max(x, area[0]), max(y, area[1]), min(end_x, area[2]), min(end_y, area[3])
            if end_x - x < 320 or end_y - y < 250:
                return False
            points = ((x + 16, y + 16), (end_x - 16, end_y - 16), ((x + end_x) // 2, (y + end_y) // 2))
            if any(win32gui.GetAncestor(win32gui.WindowFromPoint(point), win32con.GA_ROOT) != hwnd
                   for point in points):
                return False
            image = ImageGrab.grab(bbox=(x, y, end_x, end_y), all_screens=True).convert("RGB")
            if all(lo == hi for lo, hi in image.getextrema()) or (previous and not different_screens(baseline, image)):
                return False
            stable = last is not None and not different_screens(last, image)
            last = image
            if stable:
                image.save(path)
            return stable

        wait_for(frame, f"an unobscured, stable and distinct foreground Pip frame for {path.name}", timeout=4)


def record_frame(hwnd, path, errors, profile, expected, *, previous=None):
    try:
        try:
            capture_window(hwnd, path, previous=previous)
            source = "native foreground client pixels"
        except (AssertionError, OSError, win32gui.error) as display_error:
            print(f"{display_error}. Reading the installed WebView compositor.", flush=True)
            port = profile.with_suffix(".qa-port").read_text()
            subprocess.run(["node", Path(__file__).with_name("windows_frame.mjs"), port, path, expected],
                           check=True, timeout=15)
            with Image.open(path) as image:
                if all(low == high for low, high in image.convert("RGB").getextrema()):
                    raise AssertionError("The compositor returned a blank frame")
                if previous:
                    with Image.open(previous) as baseline:
                        if not different_screens(baseline, image):
                            raise AssertionError("The compositor returned the previous view")
            source = "installed Pip WebView2 viewport compositor"
        path.with_suffix(".json").write_text(json.dumps({"source": source, "expected_visible": expected}))
    except (AssertionError, OSError, win32gui.error, subprocess.SubprocessError) as error:
        # Complete independent workflow/CPU checks even if a hosted display is unavailable.
        errors.append(f"{path.name}: {error}")
        print(errors[-1], flush=True)


def record_viewer(path, pip_pid, errors):
    try:
        assert_viewer_received(path, pip_pid)
    except AssertionError as error:
        errors.append(str(error))
        print(error, flush=True)


def check_work_loop(executable, work, picker_folder, evidence, frame_errors):
    """A real legacy profile survives import, an offline restart, focus and rollback."""
    from windows_fixture import LegacyProfile
    from windows_measure import measure_idle, measure_search, write_sample

    legacy = LegacyProfile.create(work / "Legacy Pip")
    fresh_project = "Window fittings"
    fresh_step = "Order the second brass bracket"
    with launch(executable, work / "webview-work", picker_folder) as (desk, pid, _):
        press_button(desk, "Profile import")
        press_button(desk, "Choose old Pip folder")
        press_button(desk, "Confirm import")
        choose_fixture(pid, legacy.folder, title="Choose your old Pip folder")
        visible_text(desk, "Profile imported.")
        search = control(desk, "Search imported saves", "Edit", auto_id="imported-search")
        fill(search, legacy.reason)
        for text in [legacy.title, legacy.reason, *legacy.origins]:
            visible_text(desk, text)
        press_button(desk, "Project work")
        select_project(desk, legacy.project)
        press_button(desk, "Resume checkpoint")
        visible_text(desk, legacy.step)
        fill(control(desk, "Checkpoint project", "Edit", auto_id="checkpoint-project"), fresh_project)
        fill(control(desk, "Next step", "Edit", auto_id="checkpoint-next"), fresh_step)
        press_button(desk, "Save checkpoint")
        visible_text(desk, "Resumed checkpoint")
        visible_text(desk, fresh_step)
        press_button(desk, "Start focus")
        visible_text(desk, "Focus active")
        press_button(desk, "Finish focus")
        visible_text(desk, "Focus finished early")
        set_minutes(desk, 1)
        press_button(desk, "Start focus")
        visible_text(desk, "Focus active")

    legacy.verify_unchanged()
    legacy.folder.rename(legacy.folder.with_name("Moved legacy profile"))
    restart = {}
    with launch(executable, work / "webview-work", picker_folder, startup_sample=restart) as (desk, pid, hwnd):
        restart["measurement"] = "relaunch after normal quit using the same installed app and existing WebView profile"
        write_sample(evidence, "restart", restart)
        press_button(desk, "Project work")
        visible_text(desk, fresh_step)
        visible_text(desk, "Focus active")
        visible_text(desk, "Focus completed", timeout=80)
        record_frame(hwnd, evidence / "windows-focus-completed.png", frame_errors, work / "webview-work", "Focus completed")
        press_button(desk, "Screenshots")
        search = control(desk, "Search saved screenshots", "Edit")
        fill(search, legacy.reason)
        visible_text(desk, legacy.title)
        press_button(desk, "Open original")
        imported = wait_for(legacy.materialized, "the imported media viewer copy")
        record_viewer(imported, pid, frame_errors)
        assert imported.read_bytes() == legacy.image_bytes
        activate(hwnd, search)
        fill(search, legacy.note_query)
        visible_text(desk, legacy.note_body)
        measure_search(desk, search, legacy, evidence)
        press_button(desk, "Profile import")
        press_button(desk, "Undo import")
        press_button(desk, "Confirm rollback")
        visible_text(desk, "Import rolled back.")
        search = control(desk, "Search imported saves", "Edit", auto_id="imported-search")
        fill(search, legacy.reason)
        visible_text(desk, "No imported saves found")
        press_button(desk, "Project work")
        select_project(desk, fresh_project)
        press_button(desk, "Resume checkpoint")
        visible_text(desk, fresh_step)
        press_button(desk, "Screenshots")
        search = control(desk, "Search saved screenshots", "Edit")
        fill(search, legacy.reason)
        visible_text(desk, "No matching screenshots")
        fill(search, "retaining hinge")
        visible_text(desk, "Remember the brass retaining hinge")
        activate(hwnd, search)
        record_frame(hwnd, evidence / "windows-after-rollback.png", frame_errors, work / "webview-work",
                     "Remember the brass retaining hinge",
                     previous=evidence / "windows-focus-completed.png")
        measure_idle(pid, evidence)
    legacy.verify_unchanged(legacy.folder.with_name("Moved legacy profile"))
    legacy.verify_backup()


def check(executable, evidence):
    from windows_limits import check_performance
    from windows_measure import process_architecture, write_sample
    repo = Path(__file__).resolve().parents[2]
    fixture = repo / "crates/pip-core/tests/fixtures/screenshot.png"
    original_bytes = fixture.read_bytes()
    digest = hashlib.sha256(original_bytes).hexdigest()
    profile = Path(os.environ["APPDATA"]) / "app.pipcompanion.desk"
    recovered = profile / "originals" / f"{digest}.png"
    if (profile / "screenshot-library.sqlite3").exists() or recovered.exists():
        raise RuntimeError("Use a fresh runner so this test cannot change an existing Pip library.")
    reason = "Remember the brass retaining hinge"
    evidence.mkdir(parents=True, exist_ok=True)
    # Let Windows clean up the disposable WebView data folder with the runner. Its
    # browser child can hold a data-file handle briefly after the host window closes.
    work = Path(tempfile.mkdtemp(prefix="pip-installed-ui-"))
    frame_errors = []
    with offline(executable):
        if os.environ.get("PIP_QA_SPEECH_SAMPLE"):
            from windows_spoken_launch import measure_recognition
            measure_recognition(executable.parent / "providers", evidence)
        picker_folder = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PERSONAL, 0, 0))
        chosen = picker_folder / "hinge drawing.png"
        if chosen.exists() or chosen.with_suffix(".moved").exists():
            raise RuntimeError("The disposable fixture name is in use.")
        shutil.copyfile(fixture, chosen)
        startup = {}
        with launch(executable, work / "webview-first", picker_folder, startup_sample=startup) as (desk, pid, _):
            startup.update(process_architecture(pid, executable))
            startup["cold_launch_to_usable_ms"] = startup["launch_to_usable_ms"]
            write_sample(evidence, "startup", startup)
            control(desk, "Choose screenshot", "Button").invoke()
            choose_fixture(pid, chosen)
            visible_text(desk, chosen.name)
            fill(control(desk, "Project", "Edit", auto_id="project"), "Desk lamp")
            fill(control(desk, "Why I saved this", "Edit", auto_id="reason"), reason)
            control(desk, "Save screenshot", "Button").invoke()
            visible_text(desk, reason)
            visible_text(desk, "Saved hinge drawing.png to Desk lamp.")

        chosen.rename(chosen.with_suffix(".moved"))
        with launch(executable, work / "webview-reopened", picker_folder) as (desk, pid, hwnd):
            search = control(desk, "Search saved screenshots", "Edit")
            fill(search, "missing search result")
            visible_text(desk, "No matching screenshots")
            fill(search, "retaining hinge")
            for label in (reason, chosen.name, "Desk lamp", "Desktop file picker", "Matched reason"):
                visible_text(desk, label)
            record_frame(hwnd, evidence / "windows-recovered.png", frame_errors, work / "webview-reopened", reason)
            control(desk, "Open original", "Button").invoke()
            record_viewer(recovered, pid, frame_errors)
            assert recovered.read_bytes() == original_bytes
        check_work_loop(executable, work, picker_folder, evidence, frame_errors)
        from windows_commands import exercise
        exercise(executable, work, picker_folder, evidence)
    check_performance(evidence)
    if frame_errors:
        raise AssertionError("Installed visual evidence incomplete: " + ", ".join(frame_errors))
    print(f"Installed Desk recovered {digest} with outgoing traffic blocked, after a clean restart and source move.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--log-to-evidence", action="store_true")
    args = parser.parse_args()
    if args.log_to_evidence:
        sys.stdout = sys.stderr = (args.evidence / "native-console.log").open("w", encoding="utf-8", buffering=1)
    check(args.executable.resolve(strict=True), args.evidence)
