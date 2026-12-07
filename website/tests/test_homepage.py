"""Run with Playwright's Python package and Chromium or PIP_WEB_BROWSER=msedge."""
import functools
import os
import re
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

RELEASES = "https://github.com/siddhu1716/pip/releases"
LATEST = RELEASES + "/latest"
SETUP_X64 = LATEST + "/download/Pip-Desk-Setup-x64.exe"
SETUP_ARM64 = LATEST + "/download/Pip-Desk-Setup-arm64.exe"
ANDROID_APK = LATEST + "/download/Pip-Android.apk"
IPHONE_IPA = LATEST + "/download/Pip-iPhone.ipa"
HERO = "Send it to Pip. Pick it up later."
FINAL = "Your desk, with a memory."
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36"
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.5 Mobile/15E148 Safari/604.1")
PHONE = {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}

# The three moves: each step's heading and what a visitor must be able to read with it.
STEPS = {
    "Send it like a message.": ("waits on your phone", "Delivered ✓"),
    "Circle anything on your screen.": ("Ctrl+Alt+Space", "The circle isn’t saved", "Python can’t find the requests package"),
    "Find it by what’s inside.": ("even offline", "found in its text"),
}
# Every other section, by heading, and what it must say.
SECTIONS = {
    "A little companion that remembers everything you send it.": ("Where’s my CORS error screenshot?", "One useful thing each morning"),
    "Know which coding session needs you.": ("Needs your input", "Last observed 4 minutes ago", "Claude Code, Codex and GitHub Copilot",
                                              "an old status never passes for a fresh one"),
    "Tap to focus. Tap to finish.": ("25:00", "Block apps", "in development"),
    "Your memories live on your laptop.": ("no Pip account", "your own AI key"),
    "Start in three steps.": ("Send your first thing", "Windows", "Mac", "Android and iPhone"),
    "Questions": ("When can I get the Pip dock?", "What happens if my laptop is asleep?", "Can Pip find something said inside a reel?"),
    FINAL: ("Free preview",),
}


class StaticFiles(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def center(locator):
    locator.evaluate("element => element.scrollIntoView({block: 'center'})")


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

    def open(self, **options):
        context = self.browser.new_context(**options)
        self.addCleanup(context.close)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        return page

    def test_the_download_matches_the_visitors_computer(self):
        for name, agent, label, href in [
            ("Windows", WINDOWS, "Download for Windows", SETUP_X64),
            ("Mac", MAC, "Follow the Mac preview", RELEASES),
        ]:
            with self.subTest(name):
                page = self.open(user_agent=agent, viewport={"width": 1440, "height": 900})
                page.goto(self.url)
                for region in (HERO, FINAL):
                    link = page.get_by_role("region", name=region).get_by_role("link", name=label)
                    expect(link).to_have_attribute("href", href)
                expect(page.get_by_role("banner").get_by_role("link", name=label)).to_be_visible()
        # Anything else, such as Linux, is offered the Windows preview.
        page = self.open(user_agent="Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/140.0")
        page.goto(self.url)
        expect(page.locator("#get-pip")).to_have_text("Download for Windows")
        expect(page.locator("#get-pip-note")).to_contain_text("Windows 10 and 11")

    def test_a_phone_visitor_sends_the_page_to_their_computer(self):
        for name, agent in [("Android", ANDROID), ("iPhone", IPHONE)]:
            with self.subTest(name, share=True):
                page = self.open(user_agent=agent, **PHONE)
                page.add_init_script("navigator.share = async data => { window.shared = data; };")
                page.goto(self.url)
                page.locator("#get-pip").click()
                expect(page.locator("#get-pip")).to_have_text("Send Pip to your computer")
                self.assertEqual(page.evaluate("window.shared.url"), self.url)
                expect(page.locator("#get-pip-note")).to_have_text("Open the link on your computer to download Pip Desk.")
            with self.subTest(name, share=False):
                page = self.open(user_agent=agent, **PHONE)
                page.add_init_script("""
                    Object.defineProperty(navigator, 'share', {value: undefined});
                    Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => { window.copied = text; }}});
                """)
                page.goto(self.url)
                page.locator("#get-pip").click()
                expect(page.locator("#get-pip-note")).to_have_text("Link copied. Open it on your computer to download Pip Desk.")
                self.assertEqual(page.evaluate("window.copied"), self.url)

    def test_page_remains_useful_without_javascript(self):
        page = self.open(java_script_enabled=False, viewport={"width": 1440, "height": 900})
        page.goto(self.url)
        hero = page.get_by_role("region", name=HERO)
        expect(hero.get_by_role("heading", name=HERO, level=1)).to_be_visible()
        expect(hero.get_by_role("img", name="Pip", exact=True)).to_be_visible()
        expect(page.locator("#get-pip")).to_have_text("Download for Windows")
        expect(page.locator("#get-pip")).to_have_attribute("href", SETUP_X64)
        for title, copy in STEPS.items():
            step = page.locator(".step").filter(has=page.get_by_role("heading", name=title, level=3))
            for text in copy:
                expect(step.get_by_text(text).first).to_be_visible()
        for title, copy in SECTIONS.items():
            section = page.get_by_role("region", name=title)
            for text in copy:
                expect(section.get_by_text(text).first).to_be_visible()
        # Scroll reveals are an enhancement, so nothing may start hidden.
        for block in page.locator("[data-reveal]").all():
            expect(block).to_have_css("opacity", "1")
        expect(page.get_by_role("link", name="Download Android preview")).to_have_attribute("href", ANDROID_APK)

    def test_the_story_reads_well_at_every_width(self):
        for width in (360, 768, 1440):
            with self.subTest(width=width):
                page = self.open(viewport={"width": width, "height": 900})
                page.goto(self.url)
                page.keyboard.press("Tab")
                expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
                expect(page.get_by_role("heading", name=HERO, level=1)).to_be_in_viewport()
                expect(page.locator("#get-pip")).to_be_in_viewport()
                for title, copy in STEPS.items():
                    heading = page.get_by_role("heading", name=title, level=3)
                    center(heading)
                    expect(heading).to_be_in_viewport()
                    step = page.locator(".step").filter(has=heading)
                    for text in copy:
                        expect(step.get_by_text(text).first).to_be_visible()
                for title, copy in SECTIONS.items():
                    section = page.get_by_role("region", name=title)
                    heading = section.get_by_role("heading", name=title, level=2)
                    center(heading)
                    expect(heading).to_be_in_viewport()
                    for block in section.locator("[data-reveal]").all():
                        center(block)
                        expect(block).to_have_css("opacity", "1")
                    for text in copy:
                        expect(section.get_by_text(text).first).to_be_visible()
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_the_three_moves_fill_their_cards_once_they_play(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                page = self.open(viewport={"width": width, "height": 900})
                page.goto(self.url)
                for step in page.locator("#how .step").all():
                    visual = step.locator(".step-visual")
                    center(visual)
                    if visual.evaluate("v => v.matches('.circle-demo, .find')"):
                        expect(visual).to_have_class(re.compile(r"\bplay\b"))
                    self.assertGreater(visual.bounding_box()["width"], step.bounding_box()["width"] * .95)
                lasso = page.get_by_role("img", name="Circle to ask demo")
                self.assertGreater(lasso.bounding_box()["width"], width * .2)

    def test_pip_is_the_only_character(self):
        page = self.open(viewport={"width": 1440, "height": 900})
        page.goto(self.url)
        hero = page.locator(".hero-center")
        expect(hero.get_by_role("img")).to_have_count(1)
        expect(hero.get_by_role("img", name="Pip", exact=True)).to_be_visible()
        expect(page.get_by_role("group", name="Choose your Pip")).to_have_count(0)
        expect(page.locator("img[src*='sprout']")).to_have_count(0)
        expect(page.get_by_text("Sprout")).to_have_count(0)
        icon = page.locator("link[rel='icon']").get_attribute("href")
        response = page.request.get(self.url + icon)
        self.assertEqual((response.status, response.headers["content-type"]), (200, "image/svg+xml"))
        self.assertIn('class="av-body"', response.text())

    def test_waking_the_laptop_delivers_what_waited_on_the_phone(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                page = self.open(viewport={"width": width, "height": 900})
                page.goto(self.url)
                asleep = page.get_by_role("button", name="Laptop asleep")
                center(asleep)
                reel = page.locator("#send-demo .reel")
                laptop = page.get_by_role("list", name="Saved on your laptop")
                status = page.locator("#send-demo .phone-status")
                expect(asleep).to_have_attribute("aria-pressed", "true")
                expect(status).to_have_text("1 waiting · sends when your laptop is awake")
                expect(reel).to_contain_text("Waiting")
                # What the visitor sees on the laptop, not text waiting in a hidden row.
                expect(laptop).not_to_contain_text("Git rebase in 60 seconds", use_inner_text=True)
                asleep.click()
                expect(asleep).to_have_attribute("aria-pressed", "false")
                expect(status).to_have_text("Connected to your laptop")
                expect(reel).to_contain_text("Delivered ✓")
                expect(laptop).to_contain_text("Git rebase in 60 seconds", use_inner_text=True)
                expect(page.locator("#send-said")).to_have_text("Your laptop is awake. The reel arrived.")
                asleep.click()
                expect(reel).to_contain_text("Waiting")
                expect(page.locator("#send-said")).to_have_text("Your laptop is asleep. New saves wait on your phone.")

    def test_reduced_motion_holds_everything_still(self):
        for motion in ("reduce", "no-preference"):
            with self.subTest(motion=motion):
                page = self.open(viewport={"width": 1440, "height": 900}, reduced_motion=motion)
                page.goto(self.url)
                demo = page.get_by_role("img", name="Circle to ask demo")
                expect(demo).to_have_accessible_description(re.compile("lasso circles a Python import error"))
                center(demo)
                lasso = demo.locator(".lasso")
                if motion == "reduce":
                    page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
                    expect(lasso).to_have_css("opacity", "1")
                    expect(lasso).to_have_css("stroke-dashoffset", "0px")
                    self.assertEqual(page.evaluate("document.getAnimations().length"), 0)
                    # The demos still work, just without movement.
                    asleep = page.get_by_role("button", name="Laptop asleep")
                    center(asleep)
                    asleep.click()
                    expect(page.locator("#send-demo .reel")).to_contain_text("Delivered ✓")
                    self.assertEqual(page.evaluate("document.getAnimations().length"), 0)
                else:
                    expect(lasso).to_have_css("animation-name", "lasso-draw")
                    self.assertGreater(page.evaluate("document.getAnimations().length"), 0)

    def test_pip_waves_back(self):
        page = self.open(viewport={"width": 1440, "height": 900})
        page.goto(self.url)
        focus = page.get_by_role("region", name="Tap to focus. Tap to finish.")
        focus.get_by_role("button", name="Wave at Pip").click()
        expect(focus.get_by_role("status")).to_have_text("Pip waves back.")

    def test_visitors_choose_light_or_dark(self):
        paper = lambda page: page.evaluate("getComputedStyle(document.documentElement).backgroundColor")
        tokens = """() => { const s = getComputedStyle(document.documentElement);
            return ['--pip-paper','--pip-card','--pip-ink','--pip-muted','--pip-line','--accent','--on-accent',
                    '--display-accent','--shadow','--error','--rb-head','--rb-screen','--av-shadow','--av-shadow-opacity']
                   .map(name => s.getPropertyValue(name).trim()); }"""
        system_dark = self.open(color_scheme="dark")
        system_dark.goto(self.url)
        night = system_dark.evaluate(tokens)
        self.assertEqual(paper(system_dark), "rgb(17, 30, 26)")
        toggle = system_dark.get_by_role("banner").get_by_role("button", name="Dark mode")
        expect(toggle).to_have_attribute("aria-pressed", "true")
        toggle.click()
        expect(toggle).to_have_attribute("aria-pressed", "false")
        self.assertEqual(paper(system_dark), "rgb(246, 246, 239)")
        # The choice holds on the next visit.
        system_dark.reload()
        self.assertEqual(paper(system_dark), "rgb(246, 246, 239)")
        expect(system_dark.get_by_role("button", name="Dark mode")).to_have_attribute("aria-pressed", "false")
        # Choosing dark on a light system looks exactly like the system's dark mode.
        for width in (390, 1440):
            with self.subTest(width=width):
                page = self.open(color_scheme="light", viewport={"width": width, "height": 900})
                page.goto(self.url)
                self.assertEqual(paper(page), "rgb(246, 246, 239)")
                button = page.get_by_role("banner").get_by_role("button", name="Dark mode")
                expect(button).to_be_visible()
                button.click()
                expect(button).to_have_attribute("aria-pressed", "true")
                self.assertEqual(page.evaluate(tokens), night)
                self.assertEqual(page.locator('meta[name="theme-color"]').first.get_attribute("content"), "#111e1a")
        # Without JavaScript the page follows the system and offers no switch.
        page = self.open(java_script_enabled=False, color_scheme="dark")
        page.goto(self.url)
        self.assertEqual(paper(page), "rgb(17, 30, 26)")
        expect(page.get_by_role("button", name="Dark mode")).to_be_hidden()

    def test_questions_open_from_the_keyboard(self):
        page = self.open(viewport={"width": 768, "height": 900})
        page.goto(self.url)
        question = page.get_by_text("What happens if my laptop is asleep?", exact=True)
        answer = page.get_by_text(re.compile("waits on your phone and goes through, oldest first"))
        expect(answer).to_be_hidden()
        question.focus()
        page.keyboard.press("Enter")
        expect(answer).to_be_visible()

    def test_the_page_promises_only_what_pip_does_today(self):
        page = self.open(java_script_enabled=False, viewport={"width": 1440, "height": 900})
        page.goto(self.url)
        text = page.locator("main").inner_text()
        # The phone searches the laptop; answering questions from the phone isn't built yet.
        self.assertNotIn("Ask from your phone", text)
        self.assertIn("Search from your phone or your laptop", text)
        # Pip keeps a reel's link and caption, not what is said inside it.
        reel = page.locator("details").filter(has_text="Can Pip find something said inside a reel?")
        expect(reel.locator("p")).to_contain_text("Not yet.")

    def test_downloads_start_straight_from_the_latest_release(self):
        page = self.open(user_agent=WINDOWS, viewport={"width": 1440, "height": 900})
        page.goto(self.url)
        hero = page.get_by_role("region", name=HERO)
        expect(hero.get_by_role("link", name="Windows on Arm")).to_have_attribute("href", SETUP_ARM64)
        start = page.get_by_role("region", name="Start in three steps.")
        expect(start.get_by_role("link", name="Download for Windows")).to_have_attribute("href", SETUP_X64)
        expect(start.get_by_role("link", name="Windows on Arm")).to_have_attribute("href", SETUP_ARM64)
        expect(start.get_by_role("link", name="Download Android preview")).to_have_attribute("href", ANDROID_APK)
        expect(start.get_by_role("link", name="Download iPhone beta")).to_have_attribute("href", IPHONE_IPA)
        expect(start.get_by_role("link", name="iPhone install guide")).to_have_attribute(
            "href", "https://github.com/siddhu1716/pip/blob/main/docs/iphone-sideload.md")
        expect(start).to_contain_text("free Apple ID")
        expect(page.get_by_text("the iPhone app is in testing")).to_have_count(0)
        expect(page.get_by_text("may ask you to sign in")).to_have_count(0)

    def test_every_request_stays_on_this_server(self):
        for width in (360, 768, 1440):
            with self.subTest(width=width):
                page = self.open(viewport={"width": width, "height": 900})
                requested = []
                page.on("request", lambda request: requested.append(request.url))
                page.goto(self.url)
                for image in page.locator("img:visible").all():
                    image.scroll_into_view_if_needed()
                page.wait_for_function("[...document.images].every(image => image.complete)")
                page.wait_for_load_state("networkidle")
                self.assertIn(self.url + "assets/dm-sans.woff2", requested)
                self.assertEqual([url for url in requested if not url.startswith(self.url)], [])


if __name__ == "__main__":
    unittest.main()
