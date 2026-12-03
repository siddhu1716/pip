import tempfile
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from memory import Journal


class ProjectContinuityTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "Sprout uses desktop input")
    def test_resumed_project_opens_its_own_phone_save(self):
        import json
        import os
        import tkinter as tk
        from unittest.mock import patch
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
                        phone.request("save", {"text": note, "reason":"Use this for the " + project + " jig."})
                workspace = Path(folder) / "Orchard"
                workspace.mkdir()
                app.j.set("cli_sessions", json.dumps({"Orchard":["Claude", str(workspace), "local-fixture"]}))
                with patch("buddy.messagebox.askyesno", return_value=True):
                    app.close()
                app = App(tk.Tk(), Path(folder))
                app.mini.populate_menu()
                def resume_from_menu(project):
                    app.mini.resume_menu.invoke(project)
                    # Sprout dispatches the menu action at idle. Let the real event
                    # loop run it, even while Cocoa keeps posting new redraw events.
                    app.root.after(250, app.root.quit)
                    app.root.mainloop()
                    self.assertEqual(app.j.get("project"), project)
                resume_from_menu("Orchard")
                self.assertIn(step, app.pocket_message.get())
                self.assertIsNotNone(app.hint_id)
                app.open_save_hint()
                selected = app.saved.selected()
                self.assertEqual(selected["project"], "Orchard")
                self.assertEqual(selected["source"], "The orchard jig uses a brass ruler.")
                self.assertEqual(selected["note"], "Use this for the Orchard jig.")
                replies = []
                with patch.object(app, "speak_reply"):
                    if sys.platform == "darwin":
                        with patch("macos.open_targets.subprocess.run") as launch:
                            launch.return_value.returncode = 0
                            app.spoken_question("Open my project folder", replies.append)
                        launch.assert_called_once_with(["/usr/bin/open", "-a", "Finder", str(workspace.resolve())])
                        self.assertIn("Finder", replies[-1])
                    else:
                        with patch("windows_actions.os.startfile") as launch:
                            app.spoken_question("Open my project folder", replies.append)
                        self.assertIn("File Explorer", replies[-1])
                        self.assertEqual(Path(launch.call_args.args[0]), Path(os.environ["SystemRoot"]) / "explorer.exe")
                        self.assertTrue(workspace.samefile(Path(launch.call_args.kwargs["arguments"].strip('"'))))
                resume_from_menu("Windmill")
                self.assertIsNone(app.hint_id)
                self.assertFalse(app.save_hint.winfo_ismapped())
            finally:
                with patch("buddy.messagebox.askyesno", return_value=True):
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
