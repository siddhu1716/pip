"""Run with Playwright's Python package and Chromium or PIP_WEB_BROWSER=msedge."""
import functools
import os
import re
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

# Each story section's heading and copy that a visitor must be able to read in it.
STORY = {
    "Send it like a message": ("Delivered ✓", "Waiting · sends when your laptop is awake", "Where’s the hinge sketch?",
                               "Nothing goes to a cloud unless you choose."),
    "Circle anything on your laptop": ("Ctrl+Alt+Space", "The circled crop is never saved.",
                                       "One click saves the whole window to your library"),
    "Focus that sticks": ("50:00", "Block apps", "until you finish"),
    "Remembers how you work": ("LearnKit learns your routines", "Supermemory is optional", "Good morning"),
}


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
        for title, copy in STORY.items():
            section = page.get_by_role("region", name=title)
            expect(section.get_by_role("heading", name=title, level=2)).to_be_visible()
            for text in copy:
                expect(section.get_by_text(text)).to_be_visible()
        # Scroll reveals are an enhancement, so nothing may start hidden.
        for block in page.locator("[data-reveal]").all():
            expect(block).to_have_css("opacity", "1")
        expect(page.get_by_text("Send your first thing")).to_be_visible()
        next_steps = page.get_by_role("article").filter(has=page.get_by_role("heading", name="What’s next?"))
        expect(next_steps).to_contain_text(re.compile("Bluetooth.*hotspot.*address changes.*voice calls with Pip"))

    def test_story_sections_read_well_at_every_width(self):
        for width in (360, 768, 1440):
            with self.subTest(width=width):
                page = self.browser.new_page(viewport={"width": width, "height": 900})
                try:
                    page.goto(self.url)
                    for title, copy in STORY.items():
                        section = page.get_by_role("region", name=title)
                        heading = section.get_by_role("heading", name=title, level=2)
                        heading.scroll_into_view_if_needed()
                        expect(heading).to_be_in_viewport()
                        # Blocks fade in as they scroll into view and must end fully visible.
                        for block in section.locator("[data-reveal]").all():
                            block.scroll_into_view_if_needed()
                            expect(block).to_have_css("opacity", "1")
                        for text in copy:
                            expect(section.get_by_text(text)).to_be_visible()
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                finally:
                    page.close()

    def test_lasso_demo_is_described_and_holds_still_for_reduced_motion(self):
        for motion in ("reduce", "no-preference"):
            with self.subTest(motion=motion):
                page = self.browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion=motion)
                try:
                    page.goto(self.url)
                    demo = page.get_by_role("img", name="Circle to ask demo")
                    expect(demo).to_have_accessible_description(re.compile("lasso circles a Python import error"))
                    demo.scroll_into_view_if_needed()
                    lasso = demo.locator(".lasso")
                    if motion == "reduce":
                        page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
                        expect(lasso).to_have_css("animation-name", "none")
                        expect(lasso).to_have_css("opacity", "1")
                        expect(lasso).to_have_css("stroke-dashoffset", "0px")
                        self.assertEqual(page.evaluate("document.getAnimations().length"), 0)
                    else:
                        expect(lasso).to_have_css("animation-name", "lasso-draw")
                    expect(page.get_by_text("Python can’t find the requests package")).to_be_visible()
                finally:
                    page.close()

    def test_every_request_stays_on_this_server(self):
        for width in (360, 768, 1440):
            with self.subTest(width=width):
                page = self.browser.new_page(viewport={"width": width, "height": 900})
                try:
                    requested = []
                    page.on("request", lambda request: requested.append(request.url))
                    page.goto(self.url)
                    for image in page.locator("img:visible").all():
                        image.scroll_into_view_if_needed()
                    page.wait_for_function("[...document.images].every(image => image.complete)")
                    page.wait_for_load_state("networkidle")
                    self.assertIn(self.url + "assets/dm-sans.woff2", requested)
                    self.assertEqual([url for url in requested if not url.startswith(self.url)], [])
                finally:
                    page.close()
