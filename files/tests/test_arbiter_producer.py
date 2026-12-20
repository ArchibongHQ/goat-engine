"""Live Arbiter producer: must pick GOAT or Oracle, never No bet."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer

WAT = timezone(timedelta(hours=1))


def row(event="sr:1", verdict="NO_BET"):
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    return {
        "eventId": event, "home": "Home FC", "away": "Away FC",
        "kickoff_wat": kickoff.isoformat(), "verdict": verdict,
        "market": None, "outcome": None, "odds": None, "confidence": None,
        "data_score_published": 65, "gate_labels": [],
        "story_pick": {"family": "totals", "market": "Over/Under",
                       "outcome": "Over 1.5", "odds": 1.40,
                       "confidence": 72.0, "story": "GOALS"},
        "evaluated_families": {
            "totals": {"best_line": {
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
                "combined_score": 50, "implied_prob": 68.0}},
            "btts": {"best_line": {
                "market": "Both Teams To Score", "specifier": "",
                "outcome": "Yes", "odds": 1.85, "confidence": 58.0,
                "combined_score": 45, "implied_prob": 52.0}},
            "under": {"best_line": {
                "market": "Over/Under", "specifier": "total=2.5",
                "outcome": "Under 2.5", "odds": 1.70, "confidence": 60.0,
                "combined_score": 99, "implied_prob": 56.0}},
        },
    }


class Producer(unittest.TestCase):
    def test_no_bet_verdict_still_gets_arbiter_final_pick(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": [row()]}, fh)
            result, rows, selected = producer.build(tmp)
            self.assertEqual(result["mode"], "live")
            self.assertEqual(result["summary"]["chosen"], 1)
            self.assertEqual(result["summary"]["producer_faults"], 0)
            final = result["fixtures"][0]["final_pick"]
            self.assertIn(final["chosen_engine"], ("goat", "oracle"))
            self.assertNotIn("Under", final["outcome"])
            applied = producer.apply_to_verdicts(result, rows)
            self.assertEqual(applied[0]["verdict"], "SELECTION")
            self.assertEqual(applied[0]["arbiter"]["mode"], "live")
            self.assertTrue(applied[0]["arbiter"]["goat_pick"])
            self.assertTrue(applied[0]["arbiter"]["oracle_pick"])

    def test_oracle_pick_is_exact_offered_not_invented(self):
        r = row()
        cands = producer.candidates(r)
        offered = {(c["market"], c["specifier"], c["outcome"]): c["odds"]
                   for c in cands}
        pick = producer.oracle_pick(r, cands, offered)
        self.assertIn((pick["market"], pick["specifier"], pick["outcome"]), offered)


if __name__ == "__main__":
    unittest.main()
