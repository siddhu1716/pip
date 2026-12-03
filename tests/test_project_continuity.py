import tempfile
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from memory import Journal


class ProjectContinuityTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "Sprout uses desktop input")
    def test_resumed_project_opens_its_own_phone_save(self):
        import tkinter as tk
        from buddy import App
        from endpoint_robot import DeviceClient

        with tempfile.TemporaryDirectory() as folder:
            app = App(tk.Tk(), Path(folder))
            try:
                hostname = "pip-runner." + "long-host-label-" * 3 + "ci.example.invalid"
                with patch("endpoint_tls.socket.gethostname", return_value=hostname):
                    server, cert = app.start_endpoint("127.0.0.1", 0)
                from cryptography import x509
                identity = x509.load_pem_x509_certificate(cert.read_bytes())
                names = identity.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
                self.assertIn(hostname, names.get_values_for_type(x509.DNSName))
                phone = DeviceClient(f"https://127.0.0.1:{server.server_port}", cert)
                phone.pair(app.endpoints.invite("Workbench phone", "phone"))
                step = "Measure the copper mounting sleeve against the six calibration marks."
                for project, note in (
                    ("Orchard", "The orchard jig uses a brass ruler."),
                    ("Tidepool", step),
                    ("Windmill", None),
                ):
                    app.project.delete(0, "end")
                    app.project.insert(0, project)
                    app.next_step.delete("1.0", "end")
                    app.next_step.insert("1.0", step)
                    app.checkpoint()
                    if note:
                        phone.request("save", {"text": note})
                app.mini.populate_menu()
                app.mini.resume_menu.invoke("Orchard")
                app.root.update()
                self.assertIn(step, app.pocket_message.get())
                self.assertIsNotNone(app.hint_id)
                app.open_save_hint()
                selected = app.saved.selected()
                self.assertEqual(selected["project"], "Orchard")
                self.assertEqual(selected["source"], "The orchard jig uses a brass ruler.")
                app.mini.resume_menu.invoke("Windmill")
                app.root.update()
                self.assertIsNone(app.hint_id)
                self.assertFalse(app.save_hint.winfo_ismapped())
            finally:
                app.close()

    def test_switch_projects_and_keep_version_history(self):
        with tempfile.TemporaryDirectory() as folder:
            j = Journal(Path(folder))
            j.checkpoint("Sprout", "Measure the hinge", goal="A removable shell", state="Rough fit", blocker="Missing screw", resources="hinge.step")
            j.checkpoint("Lamp", "Measure the cord")
            j.checkpoint("Sprout", "Print the bracket", goal="A removable shell", state="Fit checked")
            first, second = reversed(j.checkpoints("Sprout"))
            self.assertEqual(second["supersedes_id"], first["id"])
            self.assertEqual(first["resources"], "hinge.step")
            j.resume_project("Lamp")
            self.assertEqual(j.get("next"), "Measure the cord")
            j.db.close()
            j = Journal(Path(folder))
            self.assertEqual(len(j.checkpoints("Sprout")), 2)
            self.assertEqual(j.get("project"), "Lamp")
            j.db.close()
