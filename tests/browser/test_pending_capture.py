"""Exercise the paired controller across an offline page reopen and a lost upload response."""
import base64
from importlib.util import find_spec
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
import unittest

from endpoint_server import serve
from endpoint_store import Endpoints
from memory import Journal
from phone_inbox import PhoneInbox
from saved_items import SavedItems


@unittest.skipUnless(sys.platform == "win32" and find_spec("playwright"), "Needs Windows Edge and Playwright")
class PendingCaptureTest(unittest.TestCase):
    def test_link_and_photo_recover_without_duplicates(self):
        from playwright.sync_api import expect, sync_playwright

        with TemporaryDirectory() as folder, sync_playwright() as playwright:
            journal = Journal(Path(folder))
            library = SavedItems(journal.home)
            store = Endpoints(journal.home)
            app = SimpleNamespace(j=journal, library=library, events=Queue())
            server, _ = serve(journal.home, "127.0.0.1", 0, store, PhoneInbox(app), lambda: None)
            try:
                with playwright.chromium.launch(channel="msedge", args=["--ignore-certificate-errors"]) as browser:
                    phone = browser.new_context(ignore_https_errors=True, viewport={"width":390,"height":844})
                    url = f"https://127.0.0.1:{server.server_port}"
                    page = phone.new_page()
                    page.goto(url)
                    page.locator('[name="code"]').fill(store.invite("Personal phone","phone"))
                    page.get_by_role("button", name="Pair with Pip").click()
                    expect(page.locator("#desk")).to_be_visible()
                    page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=20000)
                    page.reload()
                    expect(page.locator("#desk")).to_be_visible()

                    phone.set_offline(True)
                    page.locator('[name="text"]').fill("https://example.org/hinge")
                    page.locator('[name="reason"]').fill("keep the brass retaining hinge")
                    page.get_by_role("button", name="Save", exact=True).click()
                    expect(page.locator("#delivery")).to_contain_text("retry")
                    page.close()
                    page = phone.new_page()
                    page.goto(url)
                    phone.set_offline(False)
                    page.reload()
                    expect(page.locator("#delivery")).to_have_text("Saved on your laptop.", timeout=20000)
                    self.assertEqual(library.search("retaining")[0]["note"], "keep the brass retaining hinge")

                    png = base64.b64decode(
                        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=")
                    page.locator('[name="file"]').set_input_files(
                        {"name":"sketch.png","mimeType":"image/png","buffer":png})
                    page.locator('[name="reason"]').fill("hinge sketch")
                    def lose_acknowledgement(route):
                        self.assertEqual(route.fetch().status, 201)
                        route.abort("connectionreset")
                    page.route("**/v1/image", lose_acknowledgement)
                    page.get_by_role("button", name="Save", exact=True).click()
                    expect(page.locator("#delivery")).to_contain_text("retry", timeout=45000)
                    page.unroute("**/v1/image", lose_acknowledgement)
                    page.get_by_role("button", name="Refresh", exact=True).click()
                    expect(page.locator("#delivery")).to_have_text("Saved on your laptop.", timeout=20000)
                    self.assertEqual(len(library.search()), 2)
                    photo, = library.search("sketch")
                    self.assertEqual((library.media / photo["source"]).read_bytes(), png)

                    phone.set_offline(True)
                    page.locator('[name="text"]').fill("discard this item")
                    page.get_by_role("button", name="Save", exact=True).click()
                    expect(page.locator("#delivery")).to_contain_text("retry")
                    page.get_by_role("button", name="Discard pending save").click()
                    expect(page.locator("#delivery")).to_have_text("Pending save discarded.")
                    self.assertFalse(library.search("discard"))
            finally:
                server.shutdown()
                server.server_close()
                journal.db.close()
