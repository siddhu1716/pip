"""Exercise the installed Pip Desk via Windows UI Automation on a disposable runner."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager

from comtypes import COMError
from PIL import ImageGrab
from pywinauto import Desktop
from pywinauto.uia_defines import NoPatternInterfaceError
import win32gui
from win32com.client import GetObject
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
            for path in [executable, *sorted(runtimes), probe]:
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
def launch(executable, webview_profile, picker_folder, *, startup_sample=None):
    env = dict(os.environ, WEBVIEW2_USER_DATA_FOLDER=str(webview_profile),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--force-renderer-accessibility=complete")
    started = time.perf_counter()
    process = subprocess.Popen([executable], env=env, cwd=picker_folder)
    dispatched = time.perf_counter()
    win = Desktop(backend="win32").window(process=process.pid, title="Pip Desk")
    try:
        win.wait("visible", timeout=40)
        win.set_focus()
        # WebView2 accessibility descendants can belong to the renderer process.
        # Bind to the native HWND, then traverse without a PID filter on descendants.
        desk = Desktop(backend="uia").window(handle=win.handle)
        try:
            control(desk, "Choose screenshot", "Button", timeout=40)
            if startup_sample is not None:
                startup_sample["cold_launch_to_usable_ms"] = round((time.perf_counter() - started) * 1000, 2)
                startup_sample["process_dispatch_ms"] = round((dispatched - started) * 1000, 2)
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


def capture_window(hwnd, path):
    image = ImageGrab.grab(window=hwnd)
    if image.convert("RGB").getextrema() == ((0, 0), (0, 0), (0, 0)):
        raise AssertionError("The native Pip window screenshot was blank.")
    image.save(path)


def assert_viewer_received(path, pip_pid):
    # Packaged viewers can reuse an existing window or launch with the path in argv.
    # Observe both common OS handoff forms using the unique managed content hash.
    processes = GetObject("winmgmts:")

    def viewer():
        for w in Desktop(backend="win32").windows(visible_only=True):
            title = w.window_text()
            if w.process_id() == pip_pid:
                continue
            if path.stem.lower() in title.lower():
                return title
            if title in {"Photos", "Paint", "Windows Photo Viewer"}:
                viewer_window = Desktop(backend="uia").window(handle=w.handle)
                if any(path.stem.lower() in (e.element_info.name or "").lower()
                       for e in viewer_window.descendants()):
                    return title
        for p in processes.ExecQuery("SELECT ProcessId,Name,CommandLine FROM Win32_Process"):
            if p.ProcessId != pip_pid and str(path).lower() in (p.CommandLine or "").lower():
                return p.Name
        return None

    try:
        observed = wait_for(viewer, f"default viewer to receive {path.name}", timeout=25)
    except AssertionError:
        print("Visible windows after Open original:", [w.window_text() for w in Desktop(backend="win32").windows()
                                                       if w.window_text()][:30], flush=True)
        raise
    print(f"Observed the managed original in the viewer: {observed}", flush=True)


def check_work_loop(executable, work, picker_folder, evidence):
    """A real legacy profile survives import, an offline restart, focus and rollback."""
    from windows_fixture import LegacyProfile
    from windows_measure import measure_idle, measure_search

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
    with launch(executable, work / "webview-work", picker_folder) as (desk, pid, hwnd):
        press_button(desk, "Project work")
        visible_text(desk, fresh_step)
        visible_text(desk, "Focus active")
        visible_text(desk, "Focus completed", timeout=80)
        capture_window(hwnd, evidence / "windows-focus-completed.png")
        press_button(desk, "Screenshots")
        search = control(desk, "Search saved screenshots", "Edit")
        fill(search, legacy.reason)
        visible_text(desk, legacy.title)
        press_button(desk, "Open original")
        imported = wait_for(legacy.materialized, "the imported media viewer copy")
        assert_viewer_received(imported, pid)
        assert imported.read_bytes() == legacy.image_bytes
        Desktop(backend="win32").window(handle=hwnd).set_focus()
        wait_for(lambda: win32gui.GetForegroundWindow() == hwnd, "the Desk foreground after its external viewer")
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
        capture_window(hwnd, evidence / "windows-after-rollback.png")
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
    with offline(executable):
        picker_folder = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PERSONAL, 0, 0))
        chosen = picker_folder / "hinge drawing.png"
        if chosen.exists() or chosen.with_suffix(".moved").exists():
            raise RuntimeError("The disposable fixture name is in use.")
        shutil.copyfile(fixture, chosen)
        startup = {}
        with launch(executable, work / "webview-first", picker_folder, startup_sample=startup) as (desk, pid, _):
            startup.update(process_architecture(pid, executable))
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
            capture_window(hwnd, evidence / "windows-recovered.png")
            control(desk, "Open original", "Button").invoke()
            assert_viewer_received(recovered, pid)
            assert recovered.read_bytes() == original_bytes
        check_work_loop(executable, work, picker_folder, evidence)
    check_performance(evidence)
    print(f"Installed Desk recovered {digest} with outgoing traffic blocked, after a clean restart and source move.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    check(args.executable.resolve(strict=True), args.evidence)
