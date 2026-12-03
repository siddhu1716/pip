import json
from pathlib import Path
import tempfile
import unittest

from windows_limits import check_performance


class InstalledPerformanceLimits(unittest.TestCase):
    def check_sample(self, search_ms, idle_pct, passed, foreground=True):
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory)
            search = {"p95_ms": search_ms, "dispatch_to_result_p95_ms": search_ms + 2000,
                      "queries": 50, "imported_items": 200}
            idle = {"percent_of_one_core": idle_pct, "seconds": 60, "foreground_at_each_sample": foreground}
            (evidence / "windows-search.json").write_text(json.dumps(search))
            (evidence / "windows-idle.json").write_text(json.dumps(idle))
            if passed:
                check_performance(evidence)
            else:
                with self.assertRaises(AssertionError):
                    check_performance(evidence)
            outcome = json.loads((evidence / "windows-performance.json").read_text())
            self.assertEqual(outcome["passed"], passed)
            self.assertEqual(outcome["search_p95_ms"], search_ms)
            self.assertEqual(outcome["dispatch_to_result_p95_ms"], search_ms + 2000)
            self.assertEqual(outcome["idle_percent_of_one_core"], idle_pct)

    def test_strict_upper_bounds_and_evidence(self):
        for search, idle, passed in [(499.99, 1.999, True), (500, 1, False), (100, 2, False),
                                     (501, 2.01, False), (-1, 1, False)]:
            with self.subTest(search=search, idle=idle):
                self.check_sample(search, idle, passed)
        self.check_sample(200, 0.25, False, foreground=False)


if __name__ == "__main__":
    unittest.main()
