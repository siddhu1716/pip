import tempfile
import unittest
from pathlib import Path
from memory import Journal


class ProjectContinuityTest(unittest.TestCase):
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
