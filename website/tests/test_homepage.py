"""Run with Playwright's Python package and Chromium or PIP_WEB_BROWSER=msedge."""
import functools
import os
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


class StaticFiles(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class HomepageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(__file__).resolve().parents[1] / "dist"
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(StaticFiles, directory=folder))
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/"
        cls.driver = sync_playwright().start()
        cls.addClassCleanup(cls.driver.stop)
        cls.browser = cls.driver.chromium.launch(channel=os.environ.get("PIP_WEB_BROWSER"))
        cls.addClassCleanup(cls.browser.close)

    def test_scenarios_wave_and_downloads(self):
        for width in (360, 768, 1440):
            with self.subTest(width=width):
                page = self.browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
                try:
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(self.url)
                    page.keyboard.press("Tab")
                    expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
                    page.get_by_role("button", name="Wave at Sprout").click()
                    expect(page.locator("#stage-caption")).to_have_text("Sprout waves back.")
                    for name, text in [("Check coding sessions", "needs your permission"), ("Recall a save", "hinge sketch"),
                                       ("Resume a project", "measure the hinge"), ("Open an app", "Opening VS Code")]:
                        control = page.get_by_role("button", name=name)
                        control.focus()
                        page.keyboard.press("Enter")
                        expect(control).to_have_attribute("aria-pressed", "true")
                        expect(page.locator(".conversation:visible .answer")).to_contain_text(text)
                    page.get_by_role("link", name="Get Pip", exact=True).click()
                    expect(page).to_have_url(self.url + "#devices")
                    for title in ("Windows", "macOS", "Android"):
                        expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                    self.assertFalse(errors)
                finally:
                    page.close()

    def test_preview_downloads_fall_back_when_the_artifacts_expire(self):
        for date, available in [("2026-12-06T12:00:00Z", True), ("2027-03-06T12:00:00Z", False)]:
            with self.subTest(date=date):
                page = self.browser.new_page()
                try:
                    page.clock.set_fixed_time(date)
                    page.goto(self.url)
                    links = page.locator("a[data-artifact]:visible")
                    self.assertEqual(links.count(), 4 if available else 3)
                    for link in links.all():
                        self.assertIn("/artifacts/" if available else "/workflows/", link.get_attribute("href"))
                finally:
                    page.close()

    def test_page_remains_useful_without_javascript(self):
        page = self.browser.new_page(java_script_enabled=False)
        self.addCleanup(page.close)
        page.goto(self.url)
        expect(page.get_by_text("Opening VS Code.", exact=True)).to_be_visible()
        expect(page.get_by_text("Which coding sessions need me?", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name="Windows public release")).to_have_attribute("href", "https://github.com/siddhu1716/pip/releases/tag/v0.6.0")
