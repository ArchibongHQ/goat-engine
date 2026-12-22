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
            # The Arbiter record still chooses one engine pick for the
            # fixture, but the board verdict keeps the GOAT no bet gate.
            # A story pick behind a no bet verdict is never promoted
            # into a board selection by the Arbiter stamp.
            self.assertEqual(applied[0]["verdict"], "NO_BET")
            self.assertIsNone(applied[0]["market"])
            self.assertEqual(applied[0]["arbiter"]["mode"], "live")
            self.assertTrue(applied[0]["arbiter"]["goat_pick"])
            self.assertTrue(applied[0]["arbiter"]["oracle_pick"])

    def test_selection_keeps_board_slip_eligibility(self):
        # The Arbiter record eligibility is its own audit gate. It must
        # never overwrite the board slip eligibility that the engine
        # gates already decided for the same exact leg, or every slip
        # builds empty even though the selections passed their gates.
        r = row(verdict="SELECTION")
        r.update({"market": "Over/Under", "specifier": "total=1.5",
                  "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
                  "slip_eligible": True, "gate_labels": ["clean"],
                  "thin_data": False, "implied_prob": 64.0,
                  "ev_value": -2.0})
        result = {"fixtures": [{
            "event_id": "sr:1",
            "final_pick": {"market": "Over/Under", "specifier": "total=1.5",
                           "outcome": "Over 1.5", "odds": 1.42,
                           "probability": 0.72, "chosen_engine": "goat",
                           "agreement": True, "thin_data": True,
                           "data_tier": "full"},
            "record": {"slip_eligible": False, "path": "deterministic",
                       "reason": "chosen_a",
                       "gate_failures": {"a": ["audit_not_supported"]}},
            "goat_card": {"leg": {"market_name": "Over/Under",
                                  "specifier": "total=1.5",
                                  "outcome": "Over 1.5"}, "core": {}},
            "oracle_card": {"leg": {"market_name": "Over/Under",
                                    "specifier": "total=1.5",
                                    "outcome": "Over 1.5"}, "core": {}},
            "presentation": None}]}
        applied = producer.apply_to_verdicts(result, [r])
        self.assertEqual(applied[0]["verdict"], "SELECTION")
        self.assertIs(applied[0]["slip_eligible"], True)
        self.assertEqual(applied[0]["gate_labels"], ["clean"])
        self.assertIs(applied[0]["arbiter"]["record_slip_eligible"], False)
        # The board row for the same exact leg is preserved whole.
        # The Arbiter card thin flag, raw implied chance, and raw
        # value must never overwrite the board fields.
        self.assertIs(applied[0]["thin_data"], False)
        self.assertEqual(applied[0]["implied_prob"], 64.0)
        self.assertEqual(applied[0]["ev_value"], -2.0)
        self.assertEqual(applied[0]["odds"], 1.40)

    def test_no_bet_keeps_reason_and_eligibility(self):
        r = row()
        r.update({"slip_eligible": None,
                  "no_bet_reason": "thin youth fixture",
                  "no_bet_reason_code": "nonsenior_thin",
                  "gate_labels": ["data_thin"]})
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": [r]}, fh)
            result, rows, selected = producer.build(tmp)
            applied = producer.apply_to_verdicts(result, rows)
        self.assertEqual(applied[0]["verdict"], "NO_BET")
        self.assertEqual(applied[0]["no_bet_reason_code"], "nonsenior_thin")
        self.assertEqual(applied[0]["no_bet_reason"], "thin youth fixture")
        self.assertIsNone(applied[0]["slip_eligible"])
        self.assertEqual(applied[0]["gate_labels"], ["data_thin"])
        self.assertTrue(applied[0]["arbiter"]["chosen_engine"])

    def test_oracle_pick_is_exact_offered_not_invented(self):
        r = row()
        cands = producer.candidates(r)
        offered = {(c["market"], c["specifier"], c["outcome"]): c["odds"]
                   for c in cands}
        pick = producer.oracle_pick(r, cands, offered)
        self.assertIn((pick["market"], pick["specifier"], pick["outcome"]), offered)


if __name__ == "__main__":
    unittest.main()
