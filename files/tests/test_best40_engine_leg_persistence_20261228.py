"""Best 40 slice 1: full engine legs persist beside the Arbiter stamp.

Lane 4659 bound slice 1. The stamp used to carry each engine pick as
identity only, and Oracle rank fields were stripped by the live core
allowlist, so no Best 40 category could rank from the board record.
"""
import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_live
import arbiter_producer as producer

WAT = timezone(timedelta(hours=1))
KICKOFF = "2026-12-28T20:00:00+01:00"
LEG = {"market_name": "Over/Under", "specifier": "total=1.5",
       "outcome": "Over 1.5"}


def fixture():
    return {
        "event_id": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff": KICKOFF,
        "raw_markets": [{
            "market_name": "Over/Under", "specifier": "total=1.5",
            "id": "mkt-18",
            "outcomes": [{"outcome": "Over 1.5", "odds": 1.40},
                         {"outcome": "Under 1.5", "odds": 2.90}],
        }],
    }


def card(engine, probability, odds=1.40, decision="pick"):
    return {
        "engine": engine, "event_id": "sr:1", "decision": decision,
        "leg": dict(LEG) if decision == "pick" else None,
        "odds": odds if decision == "pick" else None,
        "probability": probability if decision == "pick" else None,
        "no_bet_reason": None if decision == "pick" else "oracle_no_pick",
    }


def oracle_core(**over):
    core = {
        "oracle_data_tier": 0, "oracle_story_family": "GOALS",
        "oracle_story_strength": 0.91, "oracle_p_stats": 0.69,
        "oracle_delta_p": 0.05,
    }
    core.update(over)
    return core


class EngineLegPersistence(unittest.TestCase):
    def legs(self, goat_p=0.40, oracle_p=0.69, ocore=None,
             oracle_decision="pick", record=None):
        return arbiter_live.engine_legs(
            card("goat", goat_p), {},
            card("oracle", oracle_p, decision=oracle_decision),
            oracle_core() if ocore is None else ocore,
            fixture(), record or {})

    def test_full_goat_and_oracle_legs_persist(self):
        legs = self.legs()
        goat = legs["goat"]
        self.assertEqual(goat["engine"], "goat")
        self.assertEqual(goat["event_id"], "sr:1")
        self.assertEqual(goat["market"], "Over/Under")
        self.assertEqual(goat["specifier"], "total=1.5")
        self.assertEqual(goat["outcome"], "Over 1.5")
        self.assertEqual(goat["market_id"], "mkt-18")
        self.assertEqual(goat["odds"], 1.40)
        self.assertEqual(goat["probability"], 0.40)
        self.assertEqual(goat["kickoff"], KICKOFF)
        oracle = legs["oracle"]
        self.assertEqual(oracle["engine"], "oracle")
        self.assertEqual(oracle["odds"], 1.40)
        self.assertEqual(oracle["probability"], 0.69)
        self.assertEqual(oracle["data_tier"], 0)
        self.assertEqual(oracle["story_family"], "GOALS")
        self.assertEqual(oracle["story_strength"], 0.91)
        self.assertEqual(oracle["p_stats"], 0.69)
        self.assertEqual(oracle["delta_p"], 0.05)
        self.assertIs(oracle["rankable"], True)
        self.assertIsNone(oracle["unrankable_reason"])

    def test_exact_agreement_wide_gap_stamped_false(self):
        # Same exact leg, chances 29 points apart. Exact agreement
        # stands for Agreement 40, stamped agreement does not, and
        # both chances plus the gap persist so the weakness prints.
        legs = self.legs(record={"agreement_case": False,
                                 "strong_agreement": False})
        agreement = legs["agreement"]
        self.assertIs(agreement["exact"], True)
        self.assertEqual(agreement["goat_probability"], 0.40)
        self.assertEqual(agreement["oracle_probability"], 0.69)
        self.assertAlmostEqual(agreement["gap"], 0.29)
        self.assertIs(agreement["stamped"], False)

    def test_oracle_no_bet_persists_none(self):
        legs = self.legs(oracle_decision="no_bet")
        self.assertIsNone(legs["oracle"])
        self.assertIs(legs["agreement"]["exact"], False)
        self.assertIsNone(legs["agreement"]["oracle_probability"])

    def test_missing_oracle_rank_fields_named_unrankable(self):
        legs = self.legs(ocore=oracle_core(oracle_data_tier=None,
                                           oracle_delta_p=None))
        oracle = legs["oracle"]
        self.assertIs(oracle["rankable"], False)
        self.assertIn("data_tier", oracle["unrankable_reason"])
        self.assertIn("delta_p", oracle["unrankable_reason"])

    def test_core_allowlist_carries_oracle_rank_fields(self):
        clean = arbiter_live._clean_core(oracle_core())
        for name in ("oracle_data_tier", "oracle_story_family",
                     "oracle_story_strength", "oracle_p_stats",
                     "oracle_delta_p"):
            self.assertIn(name, clean)

    def test_stamp_copies_engine_legs_final_unchanged(self):
        kickoff = datetime.now(WAT) + timedelta(hours=3)
        row = {
            "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
            "slip_eligible": True, "gate_labels": ["clean"],
            "thin_data": False,
        }
        final = {"market": "Over/Under", "specifier": "total=1.5",
                 "outcome": "Over 1.5", "odds": 1.40,
                 "probability": 0.69, "chosen_engine": "oracle",
                 "agreement": False, "thin_data": False,
                 "data_tier": "full"}
        legs = self.legs()
        result = {"fixtures": [{
            "event_id": "sr:1", "final_pick": copy.deepcopy(final),
            "record": {"slip_eligible": True, "path": "deterministic",
                       "reason": "chosen_b", "gate_failures": {}},
            "goat_card": {"leg": dict(LEG), "core": {}},
            "oracle_card": {"leg": dict(LEG), "core": {}},
            "engine_legs": legs,
            "presentation": None}]}
        applied = producer.apply_to_verdicts(result, [row])
        stamp = applied[0]["arbiter"]
        self.assertEqual(stamp["engine_legs"], legs)
        self.assertEqual(stamp["goat_pick"], LEG)
        self.assertEqual(stamp["oracle_pick"], LEG)
        for key, value in final.items():
            self.assertEqual(stamp["final_pick"][key], value)


if __name__ == "__main__":
    unittest.main()
