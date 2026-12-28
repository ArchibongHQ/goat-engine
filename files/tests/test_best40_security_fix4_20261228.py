"""Lane 4876 security fix 4: known field cleaning in leg cleaning.

Failing first on the stacked production: known fields data_tier,
story_family and kickoff are only rank gated, never cleaned, so a
huge integer or infinity data_tier echoes into agreement and
Arbiter legs, a huge, hostile or long kickoff echoes into GOAT
legs, and a long story_family echoes unbounded. Serialising the
result raises or carries the unbounded text. After the fix leg
cleaning drops an unclean known field value at the shared root,
the rank gate still names a dropped rank field, and every result
serialises as strict json. Arbitrary extra fields stay the named
limit for the slot allowlist decision.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import build_best40  # noqa: E402

HUGE = 10 ** 10001


def leg(engine="goat", event="e1", **kw):
    """One honest engine leg, hostile fields by keyword."""
    data = {"engine": engine, "event_id": event, "market": "1X2",
            "specifier": "", "outcome": "Home", "odds": 2.0,
            "probability": 0.6, "kickoff": "2026-12-28T12:00:00Z"}
    if engine == "oracle":
        data.update(data_tier=1, story_family="result",
                    story_strength=0.8, p_stats=0.7, delta_p=0.05)
    data.update(kw)
    return data


def fixture(goat=None, oracle=None):
    """One fixture row in builder input shape."""
    return {"goat": goat, "oracle": oracle}


class Bad:
    """Hostile value whose repr raises."""

    def __repr__(self):
        raise RuntimeError("boom")


class KnownFieldCleaning(unittest.TestCase):
    """Unclean known fields drop in cleaning, never echo."""

    def test_agreement_huge_and_infinity_tier(self):
        for tier in (HUGE, float("inf"), float("nan"), -1, True,
                     "1", 1.5):
            result = build_best40(
                [fixture(goat=leg(),
                         oracle=leg("oracle", data_tier=tier))], [])
            json.dumps(result)
            legs = result["agreement_best_40"]["legs"]
            self.assertEqual(len(legs), 1, tier)
            self.assertNotIn("data_tier", legs[0], tier)
            oracle = result["oracle_best_40"]
            self.assertEqual(len(oracle["legs"]), 0, tier)
            self.assertEqual(
                oracle["census"]["unrankable_reasons"]
                .get("data_tier"), 1, tier)

    def test_arbiter_huge_tier(self):
        final = leg(engine="arbiter", data_tier=HUGE)
        final.update(source="arbiter_final", chosen_engine="oracle")
        result = build_best40([], [final])
        json.dumps(result)
        legs = result["arbiter_best_40"]["legs"]
        self.assertEqual(len(legs), 1)
        self.assertNotIn("data_tier", legs[0])

    def test_goat_unclean_kickoff(self):
        for kickoff in (HUGE, Bad(), "y" * 100000, 123, None, ""):
            result = build_best40(
                [fixture(goat=leg(kickoff=kickoff))], [])
            json.dumps(result)
            legs = result["goat_best_40"]["legs"]
            self.assertEqual(len(legs), 1, type(kickoff))
            self.assertNotIn("kickoff", legs[0], type(kickoff))

    def test_long_story_family(self):
        result = build_best40(
            [fixture(goat=leg(),
                     oracle=leg("oracle",
                                story_family="x" * 100000))], [])
        json.dumps(result)
        legs = result["agreement_best_40"]["legs"]
        self.assertEqual(len(legs), 1)
        self.assertNotIn("story_family", legs[0])
        oracle = result["oracle_best_40"]
        self.assertEqual(len(oracle["legs"]), 0)
        self.assertEqual(
            oracle["census"]["unrankable_reasons"]
            .get("story_family"), 1)

    def test_honest_known_fields_kept(self):
        result = build_best40(
            [fixture(goat=leg(), oracle=leg("oracle"))], [])
        json.dumps(result)
        oracle_leg = result["oracle_best_40"]["legs"][0]
        self.assertEqual(oracle_leg["data_tier"], 1)
        self.assertEqual(oracle_leg["story_family"], "result")
        self.assertEqual(oracle_leg["kickoff"],
                         "2026-12-28T12:00:00Z")
        goat_leg = result["goat_best_40"]["legs"][0]
        self.assertEqual(goat_leg["kickoff"],
                         "2026-12-28T12:00:00Z")

    def test_integral_float_tier_kept(self):
        result = build_best40(
            [fixture(oracle=leg("oracle", data_tier=2.0))], [])
        json.dumps(result)
        legs = result["oracle_best_40"]["legs"]
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["data_tier"], 2.0)


if __name__ == "__main__":
    unittest.main()
