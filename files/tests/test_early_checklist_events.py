"""Early checklist must verify against early_events.json.

19 Dec 2026: the early board checklist FAILed four acq items as
"events.json unreadable or empty" because the main events.json was
an empty placeholder while early_events.json held the real early
acquisition. The checklist now pairs early verdicts with the early
events file; main boards are unchanged.

Guard added later on 19 Dec: an early board must never fall back to
the main events, sweep total or coverage. A missing early_events.json
is a blocking FAIL naming that file, not a check of the wrong
universe and not an N/A. Evidence names the file actually checked.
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

    def test_early_without_early_events_never_uses_main_events(self):
        # Falling back would verify the early board against the main
        # universe: a false PASS when main events exist, and the
        # 19 Dec false FAIL when main events were still a placeholder.
        os.remove(os.path.join(self.run, "early_events.json"))
        path = rc.choose_events_path(
            self.run, os.path.join(self.run, "early_verdicts.json"))
        self.assertEqual(os.path.basename(path), "early_events.json")

    def test_early_board_detection(self):
        self.assertTrue(rc.is_early_board("early_verdicts.json"))
        self.assertTrue(rc.is_early_board("/run/early_verdicts.json"))
        self.assertFalse(rc.is_early_board("verdicts.json"))
        self.assertFalse(rc.is_early_board(None))

    def test_early_sweep_total_is_window_count_not_full_sweep(self):
        # 19 Dec early_coverage: sweep totalNum 594, window 13.
        cov = {"sweep": {"totalNum": 594}, "events_in_window": 13,
               "early_events_count": 13}
        self.assertEqual(rc.early_sweep_total(cov), 13)
        self.assertEqual(
            rc.early_sweep_total({"early_events_count": 4}), 4)
        self.assertIsNone(rc.early_sweep_total({"sweep": {"totalNum": 594}}))
        self.assertIsNone(rc.early_sweep_total(None))
        self.assertIsNone(rc.early_sweep_total({"events_in_window": "13"}))


class EarlyLevelLabelTests(unittest.TestCase):
    def test_gate_stamps_senior_level_the_checklist_requires(self):
        # 19 Dec early verdicts: Senior fixtures carried level=None
        # (only non-senior fixtures were reclassified), so once the
        # events pairing was fixed acq-identity FAILed blocking on
        # 9 unlabelled verdicts and Telegram withheld again. The gate
        # stamps the classified level on every verdict it writes.
        import board_gate
        base = {"verdict": "NO_BET", "home": "Home FC", "away": "Away FC",
                "eventId": "sr:match:1", "league": "Premier League",
                "level": None, "no_bet_reason": "kicked_off"}
        senior = dict(base)
        youth = dict(base, eventId="sr:match:2", league="U21 League",
                     home="Home U21", away="Away U21")
        board_gate.gate_early_verdicts([senior, youth])
        self.assertEqual(senior["level"], "Senior")
        self.assertEqual(youth["level"], "U21")


if __name__ == "__main__":
    unittest.main()
