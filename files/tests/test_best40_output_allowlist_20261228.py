"""Lane 4913: Best 40 output allowlist, Option A.

Failing first on lane 4894 production: leg cleaning deep
copies the whole supplied leg and cleans known fields one
by one, so an arbitrary extra field, huge, hostile or
markup carrying, echoes into GOAT, Oracle, agreement and
Arbiter legs, and an unclean market_id travels to the
generic leg builder which stringifies it. After the fix
leg cleaning rebuilds each leg from the exact lane 4906
allowlist, nothing unnamed travels, a present market_id
that is not bounded text excludes the leg counted
identity_fault, and replay pool counts mirror that rule.
Honest shape change, lane 4910: a direct supplied integer
or oversized market_id excludes the leg, and Arbiter row
legs lose core final fields such as claimed_probability.
Core slips, finals, verdicts and the persisted engine leg
record keep every field. Only Best 40 builder output legs
change.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import best40_replay  # noqa: E402
from best40_builder import build_best40  # noqa: E402

HUGE = 10 ** 10001


class Bad:
    def __repr__(self):
        raise RuntimeError("boom")


def leg(engine="goat", event="1", **kw):
    data = {"engine": engine, "event_id": event, "market": "1X2",
            "specifier": "", "outcome": "Home", "odds": 1.9,
            "probability": 0.6, "market_id": "m1",
            "kickoff": "2026-12-28T20:00",
            "booking_identity_fault": None}
    if engine == "oracle":
        data.update(data_tier=0, story_family="f",
                    story_strength=0.7, p_stats=0.6, delta_p=0.1,
                    rankable=True, unrankable_reason=None)
    data.update(kw)
    return data


def row(goat=None, oracle=None):
    return {"goat": goat, "oracle": oracle,
            "agreement": {"stamped": True, "strong": True}}


def strict(out):
    json.dumps(out, allow_nan=False)


EXTRAS = {"evil_huge": HUGE, "evil_hostile": Bad(),
          "evil_markup": "<script>alert(1)</script>",
          "evil_long": "x" * 100000,
          "evil_nested": {"a": [HUGE, Bad()]},
          "evil_inf": float("inf")}


class AllowlistTest(unittest.TestCase):
    def test_extra_fields_absent_all_engine_paths(self):
        out = build_best40(
            [row(leg("goat", **EXTRAS), leg("oracle", **EXTRAS))],
            [])
        strict(out)
        for key in ("goat_best_40", "oracle_best_40",
                    "oracle_goat_best_40", "agreement_best_40"):
            legs = out[key]["legs"]
            self.assertTrue(legs, key)
            for item in legs:
                for name in EXTRAS:
                    self.assertNotIn(name, item, (key, name))

    def test_exact_key_sets(self):
        out = build_best40([row(leg("goat"), leg("oracle"))], [])
        strict(out)
        self.assertEqual(
            set(out["goat_best_40"]["legs"][0]),
            {"engine", "source", "event_id", "market",
             "specifier", "outcome", "odds", "probability",
             "market_id", "kickoff"})
        # story_strength_percentile is stamped by Oracle ranking
        # on 2 Jan 2027 so checklist can verify rank order.
        self.assertEqual(
            set(out["oracle_best_40"]["legs"][0]),
            {"engine", "source", "event_id", "market",
             "specifier", "outcome", "odds", "probability",
             "market_id", "kickoff", "data_tier", "story_family",
             "story_strength", "story_strength_percentile",
             "p_stats", "delta_p", "rankable"})
        agreement = out["agreement_best_40"]["legs"][0]
        self.assertEqual(
            set(agreement),
            {"engine", "source", "event_id", "market",
             "specifier", "outcome", "odds", "probability",
             "market_id", "kickoff", "data_tier", "story_family",
             "story_strength", "p_stats", "delta_p",
             "rankable", "goat_probability",
             "oracle_probability", "agreement_gap",
             "weaker_probability", "mean_probability",
             "odds_mismatch", "agreement_stamped",
             "agreement_strong"})
        self.assertIs(agreement["agreement_stamped"], True)
        self.assertIs(agreement["agreement_strong"], True)

    def test_arbiter_final_core_fields_dropped_kept_fields_stay(self):
        final = leg("arbiter", chosen_engine="oracle",
                    lower_bound_ev=-0.05, slip_score=99,
                    tags=["x"], taxonomy="t", thin_data=False,
                    data_tier="full", evidence_source="e",
                    market_family="1x2", support_label="s",
                    evidence_confidence=0.9, slip_eligible=True,
                    booking_allowed=True, agreement=True,
                    claimed_probability={"probability_fraction": 0.6},
                    claimed_probability_status="stamped",
                    claimed_probability_reason="r",
                    odds_retrieved_at="2026-12-28T10:00",
                    odds_snapshot_id="snap", odds_source="sportybet",
                    **EXTRAS)
        final["source"] = "arbiter_final"
        out = build_best40([], [final])
        strict(out)
        item = out["arbiter_best_40"]["legs"][0]
        self.assertEqual(
            set(item),
            {"engine", "event_id", "market", "specifier",
             "outcome", "odds", "probability", "market_id",
             "kickoff", "source", "chosen_engine",
             "lower_bound_ev", "lb_ev",
             # market_family travels since 2 Jan 2027:
             # validator R31 and grading read it on shipped
             # Best 40 legs.
             "market_family"})
        self.assertEqual(item["source"], "arbiter_final")
        self.assertEqual(item["chosen_engine"], "oracle")
        self.assertEqual(item["lower_bound_ev"], -0.05)
        split = out["arbiter_best_40"]["census"][
            "chosen_engine_split"]
        self.assertEqual(split, {"goat": 0, "oracle": 1})

    def test_unclean_market_id_excludes_counted_identity_fault(self):
        for value in (18, HUGE, Bad(), "x" * 257, "", "   ",
                      ["m1"], 1.5, True):
            out = build_best40(
                [row(leg("goat", market_id=value),
                     leg("oracle", market_id=value))], [])
            strict(out)
            self.assertEqual(out["goat_best_40"]["legs"], [],
                             value)
            self.assertEqual(out["oracle_best_40"]["legs"], [],
                             value)
            self.assertEqual(
                out["goat_best_40"]["census"]["identity_fault"],
                1, value)
            self.assertEqual(
                out["oracle_best_40"]["census"]["identity_fault"],
                1, value)
            final = leg("arbiter", market_id=value)
            final["source"] = "arbiter_final"
            out = build_best40([], [final])
            strict(out)
            self.assertEqual(out["arbiter_best_40"]["legs"], [],
                             value)
            self.assertEqual(
                out["arbiter_best_40"]["census"]["identity_fault"],
                1, value)

    def test_honest_market_id_shapes_kept(self):
        out = build_best40([row(leg("goat", market_id="18"))], [])
        strict(out)
        self.assertEqual(
            out["goat_best_40"]["legs"][0]["market_id"], "18")
        out = build_best40([row(leg("goat", market_id=None))], [])
        strict(out)
        self.assertIsNone(
            out["goat_best_40"]["legs"][0]["market_id"])
        bare = leg("goat")
        del bare["market_id"]
        out = build_best40([row(bare)], [])
        strict(out)
        self.assertNotIn("market_id",
                         out["goat_best_40"]["legs"][0])

    def test_replay_pools_mirror_market_id_rule(self):
        record = {
            "fixtures": [{
                "event_id": "1",
                "engine_legs": {
                    "goat": leg("goat", market_id=18),
                    "oracle": leg("oracle", market_id="x" * 257),
                    "agreement": {},
                },
            }, {
                "event_id": "2",
                "engine_legs": {
                    "goat": leg("goat", event="2"),
                    "oracle": None,
                    "agreement": {},
                },
            }],
            "final_picks": [
                dict(leg("arbiter", market_id=18),
                     source="arbiter_final"),
                dict(leg("arbiter", event="2"),
                     source="arbiter_final"),
            ],
        }
        replay = best40_replay.replay_best40(record)
        strict(replay)
        self.assertEqual(replay["pools"]["goat"], 1)
        self.assertEqual(replay["pools"]["goat_malformed"], 1)
        self.assertEqual(replay["pools"]["oracle"], 0)
        self.assertEqual(replay["pools"]["oracle_malformed"], 1)
        self.assertEqual(replay["pools"]["arbiter_finals"], 1)
        self.assertEqual(
            replay["pools"]["arbiter_finals_malformed"], 1)
        cats = replay["categories"]
        self.assertEqual(cats["goat_best_40"]["legs"], 1)
        self.assertEqual(cats["oracle_best_40"]["legs"], 0)
        self.assertEqual(cats["arbiter_best_40"]["legs"], 1)
        self.assertEqual(
            cats["goat_best_40"]["census"]["identity_fault"], 1)


if __name__ == "__main__":
    unittest.main()
