"""Run the inbox acceptance against files delivered by the installer."""

from pathlib import Path
import runpy
import sys
import unittest

path = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(path))
suite = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "tests/test_phone_learning.py")
)
import saved_items

assert Path(saved_items.__file__).resolve().parent == path
result = unittest.TextTestRunner(verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromTestCase(suite["PhoneLearning"])
)
sys.exit(not result.wasSuccessful())
