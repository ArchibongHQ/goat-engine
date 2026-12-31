"""Producer lower bound proof stamp, 30 Dec 2026 board.

Lane A found Oracle chosen and engine legs in the 30 Dec
arbiter_record carrying no lb_ev, so every Best 40 category
emptied as lb_proof_missing. The producer and Arbiter final
and engine leg persistence must stamp the atomic lower bound
proof, both spellings with basis and push snapshot, computed
from that exact leg identity, probability and odds only.
Another leg number is never borrowed. Missing probability
or odds fails closed with the fault named and no partial
triple. Arbiter promotion stamps engine legs onto verdicts
before the slip build, or the slips pool is absent.
"""
import copy
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_live  # noqa: E402
import arbiter_producer  # noqa: E402
import leg_parity  # noqa: E402
import slip_builder  # noqa: E402


def leg(**kw):
    out = {"event_id": "sr:1", "market": "Over/Under",
           "specifier": "total=1.5", "outcome": "Over 1.5",
           "odds": 1.5, "probability": 0.80,
           "implied_prob": 0.75, "p_push": None,
           "lower_bound_ev": None, "lb_ev": None,
           "lb_basis": None}
    out.update(kw)
    return out


def assert_atomic(test, row):
    test.assertIsInstance(row["lb_ev"], float)
    test.assertEqual(row["lower_bound_ev"], row["lb_ev"])
    test.assertEqual(row["lb_basis"], "push_included_v2")
    test.assertIsInstance(row["p_push"], float)
    test.assertNotIn("lb_proof_fault", row)


class StampLbProofTest(unittest.TestCase):
    def test_computes_atomic_triple_from_exact_leg(self):
        row = leg()
        fault = leg_parity.stamp_lb_proof(row)
        self.assertIsNone(fault)
        assert_atomic(self, row)
        expected = leg_parity.compute_lb(
            {"c_hat": 0.80, "odds": 1.5, "implied_prob": 0.75,
             "market": "Over/Under", "p_push": 0.0})
        self.assertEqual(row["lb_ev"], expected["lb_ev"])
        self.assertEqual(row["lb_chance"], expected["lb_chance"])
        self.assertEqual(row["p_push"], 0.0)
        self.assertEqual(row["p_push_pct"], 0.0)

    def test_never_borrows_another_leg_number(self):
        strong = leg(probability=0.80)
        weak = leg(event_id="sr:2", probability=0.55, odds=2.5,
                   implied_prob=0.45)
        leg_parity.stamp_lb_proof(strong)
        leg_parity.stamp_lb_proof(weak)
        self.assertNotEqual(strong["lb_ev"], weak["lb_ev"])
        expected = leg_parity.compute_lb(
            {"c_hat": 0.55, "odds": 2.5, "implied_prob": 0.45,
             "market": "Over/Under", "p_push": 0.0})
        self.assertEqual(weak["lb_ev"], expected["lb_ev"])

    def test_recorded_push_snapshot_travels_in_stamp(self):
        row = leg(market="Draw No Bet", specifier="",
                  outcome="Home", p_push=0.20)
        leg_parity.stamp_lb_proof(row)
        assert_atomic(self, row)
        self.assertEqual(row["p_push"], 0.20)
        self.assertEqual(row["p_push_pct"], 20.0)
        # Push already in the stamp, never added twice.
        self.assertEqual(leg_parity.push_corrected_lb_ev(row),
                         row["lb_ev"])

    def test_complete_recorded_triple_is_kept(self):
        row = leg(lower_bound_ev=-0.05, lb_ev=-0.05,
                  lb_basis="push_included_v2", p_push=0.0)
        leg_parity.stamp_lb_proof(row)
        self.assertEqual(row["lb_ev"], -0.05)
        assert_atomic(self, row)

    def test_bogus_push_on_no_push_market_restamps(self):
        # 31 Dec 2026: Pyramids GG/NG Yes signed final carried
        # p_push 0.201 from the other engine leg. Both Teams To
        # Score cannot push, yet the recorded lower bound priced
        # the refund in, so the verifier read the final above
        # the clean floor while the builder recomputed it far
        # below and the exception proof split. A push snapshot
        # on a market that cannot push is stale, never proof:
        # restamp with push zero on the one lower bound basis.
        row = leg(market="GG/NG", market_family="btts",
                  specifier="", outcome="Yes", odds=2.05,
                  probability=0.397, implied_prob=0.488,
                  p_push=0.201, lower_bound_ev=-0.1867,
                  lb_ev=-0.1867, lb_basis="push_included_v2")
        fault = leg_parity.stamp_lb_proof(row)
        self.assertIsNone(fault)
        assert_atomic(self, row)
        self.assertEqual(row["p_push"], 0.0)
        expected = leg_parity.compute_lb(
            {"c_hat": 0.397, "odds": 2.05, "implied_prob": 0.488,
             "market": "GG/NG", "market_family": "btts",
             "outcome": "Yes", "p_push": 0.201})
        self.assertEqual(row["lb_ev"], expected["lb_ev"])
        self.assertLess(row["lb_ev"], -0.35)

    def test_missing_probability_fails_closed_named(self):
        row = leg(probability=None, lower_bound_ev=-0.05,
                  lb_ev=-0.05)
        fault = leg_parity.stamp_lb_proof(row)
        self.assertIn("lb_proof_missing", fault)
        self.assertIn("probability", fault)
        self.assertEqual(row["lb_proof_fault"], fault)
        for key in ("lb_ev", "lower_bound_ev", "lb_basis",
                    "p_push"):
            self.assertIsNone(row[key], key)

    def test_missing_odds_fails_closed_named(self):
        row = leg(odds=None)
        fault = leg_parity.stamp_lb_proof(row)
        self.assertIn("lb_proof_missing", fault)
        self.assertIn("odds", fault)
        self.assertIsNone(row["lb_ev"])
        self.assertIsNone(row["lower_bound_ev"])
        self.assertIsNone(row["lb_basis"])

    def test_missing_identity_fails_closed_named(self):
        row = leg(market=None, outcome=None)
        fault = leg_parity.stamp_lb_proof(row)
        self.assertIn("lb_proof_missing", fault)
        self.assertIn("identity", fault)
        self.assertIsNone(row["lb_ev"])


FIXTURE = {
    "event_id": "sr:1", "home": "Home FC", "away": "Away FC",
    "kickoff": "2026-12-30T18:00:00",
    "raw_markets": [{
        "market_name": "Over/Under", "specifier": "total=1.5",
        "id": "mkt-18",
        "outcomes": [{"outcome": "Over 1.5", "odds": 1.5},
                     {"outcome": "Under 1.5", "odds": 2.5}]}]}


def clean(engine, probability=0.80, odds=1.5):
    return {"engine": engine, "event_id": "sr:1",
            "decision": "pick",
            "leg": {"market_name": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5"},
            "odds": odds, "probability": probability}


class PersistedLegStampTest(unittest.TestCase):
    def test_engine_legs_stamp_when_core_carries_no_lb(self):
        # The 30 Dec record shape: Oracle chosen carries no
        # lower bound at all, GOAT core cleared the same way.
        core = {"fair_probability": 0.75, "lower_bound_ev": None,
                "lb_basis": None, "p_push": None,
                "oracle_data_tier": 0,
                "oracle_story_family": "goals",
                "oracle_story_strength": 0.9,
                "oracle_p_stats": 0.70, "oracle_delta_p": 0.05}
        legs = arbiter_live.engine_legs(
            clean("goat", 0.80), dict(core),
            clean("oracle", 0.70), dict(core), FIXTURE, {})
        assert_atomic(self, legs["goat"])
        assert_atomic(self, legs["oracle"])
        # Each leg priced from its own probability, not borrowed.
        self.assertNotEqual(legs["goat"]["lb_ev"],
                            legs["oracle"]["lb_ev"])

    def test_final_pick_stamps_when_core_carries_no_lb(self):
        core = {"fair_probability": 0.75, "lower_bound_ev": None,
                "lb_basis": None, "p_push": None,
                "slip_score": 80}
        record = {"chosen": "b", "badge": None,
                  "scores": {"b": {"total": 80}}}
        final = arbiter_live._final_pick(
            clean("oracle", 0.70), core, record, FIXTURE)
        assert_atomic(self, final)


def engine_row(engine, probability):
    row = leg(engine=engine, source=engine,
              probability=probability, market_id="mkt-18",
              booking_identity_fault=None,
              kickoff="2026-12-30T18:00:00")
    if engine == "oracle":
        row.update(data_tier=0, story_family="goals",
                   story_strength=0.9, p_stats=probability,
                   delta_p=0.05, rankable=True,
                   unrankable_reason=None)
    return row


class PromotionStampTest(unittest.TestCase):
    def _result(self):
        final = leg(source="arbiter_final",
                    chosen_engine="oracle", slip_score=80,
                    tags=[], probability=0.70)
        return {"fixtures": [{
            "event_id": "sr:1", "final_pick": final,
            "record": {"path": "deterministic"},
            "goat_card": {"leg": None, "decision": "pick",
                          "core": {}},
            "oracle_card": {"leg": None, "decision": "pick",
                            "core": {}},
            "engine_legs": {
                "goat": engine_row("goat", 0.80),
                "oracle": engine_row("oracle", 0.70),
                "agreement": {"exact": True, "stamped": True,
                              "strong": True}},
            "presentation": {}}]}

    def test_promotion_stamps_engine_legs_and_final(self):
        rows = [{"eventId": "sr:1", "verdict": "SELECTION",
                 "market": "Over/Under", "specifier": "total=1.5",
                 "outcome": "Over 1.5", "odds": 1.5,
                 "home": "Home FC", "away": "Away FC"}]
        applied = arbiter_producer.apply_to_verdicts(
            self._result(), rows)
        stamp = applied[0]["arbiter"]
        assert_atomic(self, stamp["engine_legs"]["goat"])
        assert_atomic(self, stamp["engine_legs"]["oracle"])
        assert_atomic(self, stamp["final_pick"])
        self.assertNotEqual(
            stamp["engine_legs"]["goat"]["lb_ev"],
            stamp["engine_legs"]["oracle"]["lb_ev"])

    def test_repository_slips_stamps_pool_before_build(self):
        # Applied row reached the slip build with no engine
        # legs on its stamp, the 30 Dec pool absent shape.
        # The Arbiter result holds the legs, so promotion into
        # the slip pool stamps them, with proof, before build.
        applied = [{"eventId": "sr:1", "verdict": "SELECTION",
                    "market": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5", "odds": 1.5,
                    "arbiter": {"chosen_engine": "oracle"}}]
        captured = {}
        original = slip_builder.build_slips

        def capture(finals, **kw):
            captured["finals"] = copy.deepcopy(finals)
            return {}

        slip_builder.build_slips = capture
        try:
            arbiter_producer.repository_slips(
                self._result(), applied, None)
        finally:
            slip_builder.build_slips = original
        stamp = captured["finals"][0]["arbiter"]
        assert_atomic(self, stamp["engine_legs"]["goat"])
        assert_atomic(self, stamp["engine_legs"]["oracle"])


if __name__ == "__main__":
    unittest.main()
