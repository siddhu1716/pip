import tempfile
import unittest
from urllib.error import HTTPError
from pathlib import Path
from endpoint_store import Endpoints


class PairingTest(unittest.TestCase):
    def test_eyes_follow_committed_focus_and_recheck_robot_access(self):
        from concurrent.futures import ThreadPoolExecutor
        import time
        import tkinter as tk
        from buddy import App
        from endpoint_robot import DeviceClient

        with tempfile.TemporaryDirectory() as tmp:
            app = App(tk.Tk(), Path(tmp))
            try:
                app.open_tab(app.desk)
                server, cert = app.start_endpoint("127.0.0.1", 0)
                url = f"https://127.0.0.1:{server.server_port}"
                robot, phone = DeviceClient(url, cert), DeviceClient(url, cert)
                peer = robot.pair(app.endpoints.invite("Eyes", "robot"))
                phone.pair(app.endpoints.invite("Desk phone", "phone"))
                state = robot.request("eyes")
                self.assertEqual(state, {"focus": False, "mood": "idle"})
                with ThreadPoolExecutor(max_workers=1) as worker:
                    future = worker.submit(robot.request, "eyes", {"after": state})
                    proposal = robot.request("focus", {"active": True, "request_id": "switch"})
                    time.sleep(.15)
                    self.assertFalse(future.done(), "A pending approval should leave the eyes unchanged")
                    phone.request("review", {"id": proposal["id"], "allow": True})
                    deadline = time.monotonic() + 3
                    while not future.done() and time.monotonic() < deadline:
                        app.root.update()
                        time.sleep(.01)
                    state = future.result(timeout=1)
                    self.assertTrue(app.active and state["focus"])
                    future = worker.submit(robot.request, "eyes", {"after": state})
                    time.sleep(.15)
                    self.assertFalse(future.done())
                    app.endpoints.revoke(peer["id"])
                    app.set_focus(False, "Test laptop")
                    app.root.update()
                    with self.assertRaises(HTTPError) as revoked:
                        future.result(timeout=8)
                    self.assertEqual(revoked.exception.code, 401)
                with self.assertRaises(HTTPError) as wrong_role:
                    phone.request("eyes")
                self.assertEqual(wrong_role.exception.code, 403)
            finally:
                app.close()

    def test_a_silent_connection_cannot_hold_the_paired_endpoint(self):
        import socket
        import threading
        from types import SimpleNamespace
        from endpoint_robot import DeviceClient
        from endpoint_server import serve

        with tempfile.TemporaryDirectory() as tmp:
            store = Endpoints(Path(tmp))
            inbox = SimpleNamespace(display_changed=threading.Condition())
            server, cert = serve(Path(tmp), "127.0.0.1", 0, store, inbox, lambda: None)
            # Any device on the network can open a socket and never start TLS.
            idle = socket.create_connection(("127.0.0.1", server.server_port))
            try:
                phone = DeviceClient(f"https://127.0.0.1:{server.server_port}", cert)
                peer = phone.request("pair", {"code": store.invite("Desk phone", "phone")}, timeout=5)
                self.assertEqual(peer["role"], "phone")
            finally:
                idle.close()
                server.shutdown()
                server.server_close()

    def test_three_distinct_phones_one_robot_expiry_revoke_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Endpoints(Path(tmp))
            people=[]
            for name,role in (("Desk phone","phone"),("Tablet","phone"),("Travel phone","phone"),("Sprout","robot")):
                code=store.invite(name,role)
                device=store.pair(code)
                people.append(device)
                self.assertIsNone(store.pair(code))
            self.assertEqual(len({d["id"] for d in people}),4)
            robot_code=store.invite("Bench robot","robot")
            self.assertIsNone(store.pair(robot_code,required_role="phone"))
            self.assertEqual(store.pair(robot_code)["role"],"robot")
            expired=store.invite("Expired","phone",lifetime=-1)
            self.assertIsNone(store.pair(expired))
            reopened=Endpoints(Path(tmp))
            for device in people:
                self.assertEqual(reopened.authenticate(device["token"])["id"],device["id"])
            reopened.revoke(people[1]["id"])
            self.assertIsNone(reopened.authenticate(people[1]["token"]))
            self.assertIsNotNone(reopened.authenticate(people[2]["token"]))

    def test_real_tls_capture_resume_and_approved_focus_after_reconnect(self):
        import tkinter as tk
        import time
        from buddy import App
        from endpoint_server import serve
        from endpoint_robot import DeviceClient
        with tempfile.TemporaryDirectory() as tmp:
            app=App(tk.Tk(),Path(tmp) / "desktop")
            app.saved.link_previews.set(False)
            server=None
            try:
                app.open_tab(app.desk)
                app.project.insert(0,"Fit study");app.next_step.insert("1.0","Measure the hinge.")
                app.checkpoint()
                counter=lambda:app.events.put(("paired_focus","",None))
                server,cert=serve(app.j.home,"127.0.0.1",0,app.endpoints,app.inbox,counter)
                addr="https://127.0.0.1:"+str(server.server_port)
                clients=[]
                for name,role in (("One","phone"),("Two","phone"),("Three","phone"),("Virtual","robot")):
                    client=DeviceClient(addr,cert)
                    peer=client.pair(app.endpoints.invite(name,role))
                    clients.append((client,peer))
                one,two,three,robot=[c for c,_ in clients]
                from urllib.request import Request
                switched = Request(addr + "/v1/save", data=b'{"text":"old phone draft"}',
                                   headers={"Authorization":"Bearer " + two.token,
                                            "X-Pip-Device":clients[0][1]["id"],
                                            "Content-Type":"application/json"})
                with self.assertRaises(HTTPError) as mismatch:
                    two.http.open(switched, timeout=5)
                self.assertEqual(mismatch.exception.code, 409)
                self.assertFalse(app.library.search("old phone draft"))
                one.request("save",{"text":"https://example.org/hinge","reason":"magnetic bracket"})
                self.assertIn("magnetic bracket",two.request("search",{"query":"bracket"})["result"])
                self.assertEqual(len(app.library.search("bracket",origin="Phone")),1)
                self.assertEqual(app.library.search("bracket", origin="Pip"), [])
                original = "Cut the brass collar to twelve millimetres."
                for reason in ("Use the caliper.", "Compare with https://example.org/drawing"):
                    one.request("save", {"text": original, "reason": reason})
                hits = app.library.search("brass collar", origin="Phone")
                self.assertEqual(len(hits), 1)
                self.assertEqual((hits[0]["kind"], hits[0]["source"]), ("Note", original))
                self.assertEqual(hits[0]["note"].splitlines(), [
                    "Use the caliper.", "Compare with https://example.org/drawing",
                ])
                self.assertIn("Why saved: Use the caliper.", two.request("search", {"query": "caliper"})["result"])
                from memory_archive import export_library, import_library
                from saved_items import SavedItems
                archive = Path(tmp) / "sources.zip"
                export_library(app.library, archive)
                restored = SavedItems(Path(tmp) / "restored")
                import_library(restored, archive)
                self.assertEqual(len(restored.search("caliper", origin="Phone")), 1)
                self.assertEqual(restored.search("caliper", origin="Pip"), [])
                restored.message(original, note="Checked at the desk")
                for origin in ("Phone", "Pip"):
                    self.assertEqual(len(restored.search("caliper", origin=origin)), 1)
                self.assertEqual(three.request("state")["next"],"Measure the hinge.")
                self.assertEqual(app.load_project("Fit study").splitlines()[-1],"Next: Measure the hinge.")
                with self.assertRaises(HTTPError) as denied:robot.request("search",{"query":"hinge"})
                self.assertEqual(denied.exception.code,403)
                self.assertTrue(robot.request("state")["muted"])
                robot.request("sensors",{"muted":False,"camera":False})
                request={"request_id":"press-1","active":True}
                pending=robot.request("focus",request)
                self.assertEqual(robot.request("focus",request)["id"],pending["id"])
                self.assertFalse(robot.request("state")["focus"])
                self.assertEqual(one.request("approvals")["requests"][0]["id"],pending["id"])
                one.request("review",{"id":pending["id"],"allow":True})
                until=time.monotonic()+4
                while not app.active and time.monotonic()<until:
                    app.root.update();time.sleep(.02)
                self.assertTrue(robot.request("state")["focus"])
                port=server.server_port
                server.shutdown();server.server_close();server=None
                server,_=serve(app.j.home,"127.0.0.1",port,app.endpoints,app.inbox,counter)
                self.assertEqual(two.request("state")["next"],"Measure the hinge.")
                app.endpoints.revoke(clients[1][1]["id"])
                with self.assertRaises(HTTPError) as revoked:two.request("state")
                self.assertEqual(revoked.exception.code,401)
                self.assertTrue(three.request("state")["focus"])
            finally:
                if server:server.shutdown();server.server_close()
                app.close()
