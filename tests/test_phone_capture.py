from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
import base64
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from devices import phone_bridge
from memory import Journal
from messaging import TelegramInbox, TelegramError
from phone_inbox import PhoneInbox
from saved_items import SavedItems
from sync_memory import sync


class PhoneCaptureTest(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.j=Journal(Path(self.tmp.name))
        self.addCleanup(self.j.db.close)
        self.lib=SavedItems(self.j.home)
        self.app=SimpleNamespace(j=self.j,library=self.lib,events=Queue())
        self.j.checkpoint("Pip","choose a spring clip")

    @unittest.skipUnless(sys.platform == "win32", "Windows OCR")
    def test_windows_ocr_reuses_one_reader_and_recovers_after_it_stops(self):
        import subprocess
        import time
        from PIL import Image, ImageDraw, ImageFont
        from saved_items import OCR, windows_capture
        OCR.stop()
        self.addCleanup(OCR.stop)
        started = []
        launch = subprocess.Popen
        def counted(*args, **kwargs):
            started.append(launch(*args, **kwargs))
            return started[-1]
        folder = Path(self.tmp.name)
        def screenshot(words):
            image = Image.new("RGB", (900, 200), "white")
            ImageDraw.Draw(image).text((30, 60), words, fill="black", font=ImageFont.truetype("arial.ttf", 48))
            path = folder / (words.replace(" ", "-") + ".png")
            image.save(path)
            return path
        with patch("subprocess.Popen", side_effect=counted):
            try:
                first = windows_capture("OCR", screenshot("brass hinge"))
            except subprocess.SubprocessError as error:
                self.skipTest(f"Windows OCR is unavailable here: {error}")
            self.assertIn("hinge", first.lower())
            self.assertIn("collar", windows_capture("OCR", screenshot("copper collar")).lower())
            self.assertEqual(len(started), 1, "Each screenshot started a new PowerShell process")
            started[0].kill()
            started[0].wait()
            self.assertIn("spring", windows_capture("OCR", screenshot("spring clip")).lower())
            self.assertEqual(len(started), 2)
        OCR.stop()
        for proc in started:
            # The reader thread closes stdout once the process has gone.
            deadline = time.monotonic() + 5
            while not proc.stdout.closed and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(proc.stdin.closed and proc.stdout.closed, "Windows OCR left a pipe open")

    def test_nfc_private_capture_focus_and_retry(self):
        focus=[]
        server=phone_bridge("127.0.0.1",0,"secret",focus.append,PhoneInbox(self.app).capture)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        addr="http://127.0.0.1:"+str(server.server_address[1])
        def post(path,body,kind):
            with urlopen(Request(addr+path,data=body,headers={"Content-Type":kind}),timeout=5) as res:
                return res.status
        self.assertEqual(post("/focus/secret/on",b"","text/plain"),202)
        self.assertEqual(focus,[True])
        for _ in range(2):
            self.assertEqual(post("/capture/secret",b"https://example.org/clip\nspring case","text/plain"),201)
        with self.assertRaises(HTTPError) as err:
            post("/capture/wrong",b"","text/plain")
        self.assertEqual(err.exception.code,404)
        with self.assertRaises(HTTPError) as err:
            post("/capture/secret",b"bad bytes","image/jpeg")
        self.assertEqual(err.exception.code,400)
        self.assertEqual(len(self.lib.search()),1)
        self.assertEqual(self.lib.search("case")[0]["project"],"Pip")
        png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=")
        with patch("saved_items.windows_capture",return_value="wire diagram"):
            self.assertEqual(post("/capture/secret",png,"image/png"),201)
        saved=self.lib.search("wire diagram")[0]
        self.assertEqual((self.lib.media/saved["source"]).read_bytes(),png)

    def test_telegram_pair_source_isolation_and_download_retry(self):
        api=Mock(bot="12")
        inbox=TelegramInbox(self.lib,api)
        def message(uid,chat=9,**value):
            return {"update_id":uid,"message":{"message_id":uid,"chat":{"id":chat,"type":"private"},"from":{"id":chat},**value}}
        pair="/pair "+inbox.state()["code"]
        api.api.return_value=[message(1,text="too soon"),message(2,text=pair),message(3,99,text="other user"),
                              message(4,text="hinge drawing"),message(5,text="https://example.org/hinge")]
        items,_=inbox.poll("Wearable")
        self.assertEqual(len(items),2)
        self.assertEqual(inbox.state()["cursor"],6)
        self.assertEqual(inbox.state()["owner"],9)
        picture=message(6,photo=[{"file_id":"sm","width":10,"height":15},{"file_id":"large","width":100,"height":140}],caption="blue clip")
        api.api.return_value=[picture]
        api.download.side_effect=TelegramError("offline")
        with self.assertRaises(TelegramError):
            inbox.poll("Wearable")
        self.assertEqual(inbox.state()["cursor"],6)
        def download(ident, folder,suffix):
            self.assertEqual(ident,"large")
            path=folder/("pic"+suffix)
            path.write_bytes(b"fake photo fixture")
            return path
        api.download.side_effect=download
        with patch("saved_items.windows_capture",return_value="board diagram"):
            inbox.poll("Wearable")
        self.assertEqual(self.lib.search("diagram")[0]["note"],"blue clip")
        self.assertEqual(self.lib.search("diagram", origin="Pip"), [])
        self.assertEqual(len(self.lib.search("diagram", origin="Telegram")), 1)
        self.assertFalse(self.lib.search("other user"))
        self.assertEqual(inbox.state()["cursor"],7)

    def test_telegram_returns_chat_original_after_restart_and_retries_one_durable_save(self):
        client = Mock(bot="first")
        inbox = TelegramInbox(self.lib,client)
        outgoing = []
        updates = []
        def api(method, data):
            if method == "getUpdates":
                return [row for row in updates if row["update_id"] >= data["offset"]]
            outgoing.append((method,data))
        client.api.side_effect = api
        def send(uid, owner=9, **body):
            updates.append({"update_id":uid,"message":{"message_id":uid,"chat":{"id":owner,"type":"private"},
                            "from":{"id":owner},**body}})
        def download(ident, folder, suffix):
            path = folder / ("screenshot" + suffix)
            path.write_bytes(b"original screenshot")
            return path
        client.download.side_effect = download
        send(1,text=inbox.state()["code"])
        send(2,text="https://example.org/latch\nkeep the brass latch specification")
        send(3,photo=[{"file_id":"original-photo","width":100,"height":90}],caption="magnetic torsion diagram")
        with patch("saved_items.windows_capture",return_value="dimensions"):
            with patch.object(inbox,"reply",side_effect=TelegramError("offline")):
                with self.assertRaises(TelegramError):
                    inbox.poll("Workshop")
            self.assertEqual(inbox.state()["cursor"],2)
            reopened = TelegramInbox(self.lib,client)
            items,_ = reopened.poll("Workshop")
        self.assertEqual(len(items),2)
        self.assertEqual(len(self.lib.search(origin="Telegram")),2)
        self.assertEqual(client.download.call_count,1)
        self.assertEqual(len(outgoing),2)
        self.assertTrue(all(data["text"].startswith("Saved") for method,data in outgoing))
        self.lib.link("https://example.org/latch","private unshared client note")
        self.lib.message("desktop-only zirconium",origin="Telegram")
        send(4,text="Show me the latch link")
        send(5,text="Can you find my torsion screenshot?")
        send(6,text="/find zirconium")
        send(7,owner=77,text="/find latch")
        send(8,text="/find unshared")
        items,_ = reopened.poll("Workshop")
        self.assertFalse(items)
        responses = outgoing[2:]
        self.assertEqual(len(responses),4)
        self.assertEqual(responses[0],("sendMessage",{"chat_id":9,"text":updates[1]["message"]["text"]}))
        self.assertEqual(responses[1],("sendPhoto",{"chat_id":9,"photo":"original-photo","caption":"magnetic torsion diagram"}))
        self.assertTrue(all("No matching share" in data["text"] for _,data in responses[2:]))
        other = TelegramInbox(self.lib,Mock(bot="another"))
        self.assertIn("No matching share",other.recall(9,"torsion")[1]["text"])
        from memory_archive import delete_save
        delete_save(self.lib,self.lib.search("torsion")[0]["id"])
        self.assertIn("No matching share",reopened.recall(9,"torsion")[1]["text"])

    def test_shortcut_receipt_survives_restart_and_is_private_to_its_owner(self):
        from endpoint_store import Endpoints

        homes = [self.j.home, Path(self.tmp.name) / "second-owner"]
        other = Journal(homes[1])
        self.addCleanup(other.db.close)
        journals = [self.j, other]
        urls = []
        for journal in journals:
            store = Endpoints(journal.home)
            server = phone_bridge("127.0.0.1", 0, journal.get("pair"), store.queue_shortcut_focus)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            urls.append(f"http://127.0.0.1:{server.server_port}/focus/")

        def tap(endpoint, credential, state):
            url = urls[endpoint] + credential + "/" + state
            with urlopen(Request(url, data=b""), timeout=5) as response:
                return response.status

        first_key, second_key = (journal.get("pair") for journal in journals)
        with self.assertRaises(HTTPError) as denied:
            tap(1, first_key, "on")
        self.assertEqual(denied.exception.code, 404)
        self.assertEqual(tap(0, first_key, "on"), 202)
        self.assertEqual(tap(0, first_key, "on"), 202)
        # Reopen the profile before the desktop event loop has consumed either receipt.
        restarted = Journal(homes[0])
        self.addCleanup(restarted.db.close)
        first, second = (Endpoints(home) for home in homes)
        self.assertTrue(first.apply_focus(restarted))
        self.assertFalse(second.apply_focus(other))
        self.assertEqual(len([row for row in restarted.rows() if row["kind"] == "Focus"]), 1)
        self.assertFalse(other.get("focus_since"))
        self.assertEqual(tap(1, second_key, "on"), 202)
        self.assertTrue(second.apply_focus(other))
        self.assertEqual(tap(0, first_key, "off"), 202)
        self.assertTrue(first.apply_focus(restarted))
        self.assertFalse(restarted.get("focus_since"))
        self.assertTrue(other.get("focus_since"))
        self.assertFalse(first.apply_focus(restarted))

    def test_local_sync_dry_run_repeat_edits_and_interruption(self):
        ident=self.lib.message("https://example.org/hinge")
        send=Mock(side_effect=lambda ns,k,doc,remote:remote or doc["id"])
        self.assertEqual(sync(self.lib,"pip","",send,dry=True),2)
        send.assert_not_called()
        self.assertEqual(sync(self.lib,"pip","test",send),2)
        self.assertEqual(sync(self.lib,"pip","test",send),0)
        self.lib.update_note(ident,"pocket clip")
        with self.assertRaises(OSError):
            sync(self.lib,"pip","test",Mock(side_effect=OSError("offline")))
        self.assertEqual(sync(self.lib,"pip","test",send),1)
        self.assertEqual(send.call_args.args[-1],"pip-save-"+ident)
