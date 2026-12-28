"""Best 40 hybrid fix, lane 4816, 28 Dec 2026.

Lane 4804 blockers: dedupe crash safety, valid duplicate
preference, per engine leg event dedupe, agreement event
reason, plus integral float tier and widened shared census.
"""
import copy
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import best40_builder  # noqa: E402


def leg(eid, engine="goat", p=0.8, **kw):
    out = {"event_id": eid, "engine": engine, "market": "1X2",
           "specifier": "", "outcome": "Home", "odds": 1.5,
           "probability": p, "kickoff": "2026-12-28"}
    out.update(kw)
    return out


def oleg(eid, **kw):
    base = {"data_tier": 0, "story_family": "goals",
            "story_strength": 1.0, "p_stats": 0.7,
            "delta_p": 0.1}
    base.update(kw)
    return leg(eid, "oracle", **base)


class HybridFixTest(unittest.TestCase):
    def test_mixed_keys_and_circular_row_do_not_crash(self):
        rows = [{"goat": leg("e1"), 1: "x", "a": "y"}]
        out = best40_builder.build_best40(rows, [])
        self.assertEqual(len(out["goat_best_40"]["legs"]), 1)
        circ = {"goat": leg("e1")}
        circ["self"] = circ
        out = best40_builder.build_best40([circ], [])
        self.assertEqual(len(out["goat_best_40"]["legs"]), 1)

    def test_valid_duplicate_beats_malformed_both_orders(self):
        valid = {"goat": leg("e1"), "oracle": None}
        bad = {"goat": leg("e1", odds=0.5), "oracle": None}
        for order in ([valid, bad], [bad, valid]):
            out = best40_builder.build_best40(
                copy.deepcopy(order), [])
            row = out["goat_best_40"]
            self.assertEqual(len(row["legs"]), 1)
            self.assertEqual(row["census"]["duplicate_fixtures"], 1)
        fv = dict(leg("e1"), source="arbiter_final",
                  chosen_engine="goat")
        fb = dict(leg("e1", odds=0.5), source="arbiter_final",
                  chosen_engine="goat")
        for order in ([fv, fb], [fb, fv]):
            out = best40_builder.build_best40(
                [], copy.deepcopy(order))
            self.assertEqual(
                len(out["arbiter_best_40"]["legs"]), 1)

    def test_same_leg_event_per_engine_counted_once(self):
        rows = [{"goat": leg("e1"), "oracle": oleg("e2")},
                {"goat": leg("e3"), "oracle": oleg("e2")}]
        out = best40_builder.build_best40(rows, [])
        row = out["oracle_best_40"]
        self.assertEqual([x["event_id"] for x in row["legs"]],
                         ["e2"])
        self.assertEqual(row["census"]["duplicate_leg_events"], 1)
        rows = [{"goat": leg("e2"), "oracle": oleg("e1")},
                {"goat": leg("e2"), "oracle": oleg("e3")}]
        out = best40_builder.build_best40(rows, [])
        row = out["goat_best_40"]
        self.assertEqual(len(row["legs"]), 1)
        # GOAT repeat is the fixture identity itself, so the
        # fixture dedupe counts it before the pool.
        self.assertEqual(row["census"]["duplicate_fixtures"], 1)

    def test_agreement_event_mismatch_reason(self):
        rows = [{"goat": leg("e1"), "oracle": oleg("e2")}]
        out = best40_builder.build_best40(rows, [])
        census = out["agreement_best_40"]["census"]
        self.assertEqual(census["near_reasons"],
                         {"different_event": 1})

    def test_integral_float_tier_rankable(self):
        rows = [{"goat": None, "oracle": oleg("e1", data_tier=1.0)}]
        out = best40_builder.build_best40(rows, [])
        self.assertEqual(len(out["oracle_best_40"]["legs"]), 1)
        rows = [{"goat": None, "oracle": oleg("e1", data_tier=1.5)}]
        out = best40_builder.build_best40(rows, [])
        row = out["oracle_best_40"]
        self.assertEqual(len(row["legs"]), 0)
        self.assertEqual(
            row["census"]["unrankable_reasons"]["data_tier"], 1)

    def test_shared_ids_wider_than_contested(self):
        rows = [{"goat": leg("e%d" % i, p=0.99 - i * 0.01),
                 "oracle": oleg("e%d" % i, p_stats=0.99 - i * 0.01)}
                for i in range(25)]
        out = best40_builder.build_best40(rows, [])
        census = out["oracle_goat_best_40"]["census"]
        self.assertEqual(census["shared_fixtures"], 25)
        self.assertEqual(len(census["shared_fixture_ids"]), 25)
        self.assertLessEqual(
            len(census["contested_fixture_ids"]), 20)


if __name__ == "__main__":
    unittest.main()
