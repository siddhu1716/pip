from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
import base64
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
            return {"update_id":uid,"message":{"chat":{"id":chat,"type":"private"},"from":{"id":chat},**value}}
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
