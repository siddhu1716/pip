"""Drive an installed Pip Desk on a disposable Windows CI account."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from pywinauto import Desktop


@contextmanager
def launch(playwright, executable, denied):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    # Keep the local WebView2 inspector reachable while external HTTP is unavailable
    # from launch, including before the page's request assertions are attached.
    args = f"--remote-debugging-port={port} --proxy-server=http://127.0.0.1:9 --proxy-bypass-list=*.localhost;localhost;127.0.0.1"
    env = dict(os.environ, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=args)
    process = subprocess.Popen([executable], env=env)
    endpoint = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Pip exited with status {process.returncode}")
            try:
                with urlopen(endpoint + "/json/list", timeout=1) as reply:
                    if any(t.get("type") == "page" for t in json.load(reply)):
                        break
            except OSError:
                pass
            time.sleep(.2)
        browser = playwright.chromium.connect_over_cdp(endpoint, timeout=10000)
        context = browser.contexts[0]

        def local_only(route):
            url = urlsplit(route.request.url)
            if url.scheme in {"data", "blob", "about", "ipc", "tauri"} or url.hostname in {"tauri.localhost", "ipc.localhost"}:
                route.continue_()
            else:
                denied.append(url.hostname)
                route.abort()

        context.route("**/*", local_only)
        page = context.pages[0]
        expect(page.get_by_role("button", name="Choose screenshot")).to_be_visible(timeout=20000)
        yield page, process.pid
    finally:
        if process.poll() is None:
            # WM_CLOSE follows the installed window's regular quit path.
            Desktop(backend="win32").window(process=process.pid, title="Pip Desk").close()
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
                raise AssertionError("The Desk did not quit normally")


def check(executable, evidence):
    repo = Path(__file__).resolve().parents[2]
    fixture = repo / "crates/pip-core/tests/fixtures/screenshot.png"
    original_bytes = fixture.read_bytes()
    digest = hashlib.sha256(original_bytes).hexdigest()
    profile = Path(os.environ["APPDATA"]) / "app.pipcompanion.desk"
    if (profile / "screenshot-library.sqlite3").exists():
        raise RuntimeError("Use an unused CI account so the test cannot change an existing library.")
    reason = "Remember the brass retaining hinge"
    denied = []
    evidence.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        chosen = Path(tmp) / "hinge drawing.png"
        shutil.copyfile(fixture, chosen)
        with launch(playwright, executable, denied) as (page, pid):
            page.get_by_role("button", name="Choose screenshot").click()
            panel = Desktop(backend="win32").window(process=pid, class_name="#32770", title="Choose a screenshot")
            panel.wait("visible", timeout=15)
            panel.child_window(class_name="Edit", found_index=0).set_edit_text(str(chosen))
            panel.child_window(control_id=1, class_name="Button").click()
            expect(page.get_by_text(chosen.name, exact=True)).to_be_visible()
            page.get_by_role("textbox", name="Project", exact=True).fill("Desk lamp")
            page.get_by_role("textbox", name="Why I saved this").fill(reason)
            page.get_by_role("button", name="Save screenshot").click()
            expect(page.get_by_role("article").get_by_text(reason, exact=True)).to_be_visible()

        chosen.rename(chosen.with_suffix(".moved"))
        with launch(playwright, executable, denied) as (page, _):
            search = page.get_by_role("searchbox", name="Search saved screenshots")
            search.fill("missing search result")
            expect(page.get_by_text("No matching screenshots")).to_be_visible()
            search.fill("retaining hinge")
            result = page.get_by_role("article").filter(has_text=reason)
            for label in (chosen.name, "Desk lamp", "Desktop file picker"):
                expect(result.get_by_text(label, exact=True)).to_be_visible()
            page.screenshot(path=evidence / "windows-recovered.png")
            open_original = result.get_by_role("button", name="Open original")
            open_original.click()
            recovered = profile / "originals" / f"{digest}.png"
            deadline = time.monotonic() + 8
            while not recovered.exists() and time.monotonic() < deadline:
                time.sleep(.1)
            assert recovered.read_bytes() == original_bytes
            expect(open_original).to_be_enabled(timeout=10000)
            expect(page.get_by_role("alert")).to_have_count(0)
        assert not denied, f"Unexpected outgoing web requests: {denied}"
    print(f"Installed Desk recovered {digest} after a clean restart and source move.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    check(args.executable.resolve(strict=True), args.evidence)
