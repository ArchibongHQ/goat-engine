"""Early checklist must verify against early_events.json.

19 Dec 2026: the early board checklist FAILed four acq items as
"events.json unreadable or empty" because the main events.json was
an empty placeholder while early_events.json held the real early
acquisition. The checklist now pairs early verdicts with the early
events file; main boards are unchanged.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import run_checklist as rc  # noqa: E402


class ChooseEventsPathTests(unittest.TestCase):
    def setUp(self):
        self.run = tempfile.mkdtemp(prefix="early-checklist-")
        for name in ("events.json", "early_events.json"):
            with open(os.path.join(self.run, name), "w") as fh:
                fh.write("[]")

    def test_early_verdicts_pair_with_early_events(self):
        path = rc.choose_events_path(
            self.run, os.path.join(self.run, "early_verdicts.json"))
        self.assertEqual(os.path.basename(path), "early_events.json")

    def test_main_verdicts_keep_main_events(self):
        path = rc.choose_events_path(
            self.run, os.path.join(self.run, "verdicts.json"))
        self.assertEqual(os.path.basename(path), "events.json")

    def test_early_without_early_events_falls_back(self):
        os.remove(os.path.join(self.run, "early_events.json"))
        path = rc.choose_events_path(
            self.run, os.path.join(self.run, "early_verdicts.json"))
        self.assertEqual(os.path.basename(path), "events.json")


if __name__ == "__main__":
    unittest.main()
