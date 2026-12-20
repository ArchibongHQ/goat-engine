"""3 odds rollover guard (Peter, 20 Dec 2026).

The 3 odds slip and its Enhanced paired trial accept no thin leg
and no padded filler. Only slip-eligible Tier 1 Over 1.5 legs,
max 5, may ship. When clean legs cannot reach the [3.00, 4.00)
band, the slip publishes empty with the reason and mints no code,
never a renamed short slip and never a filler leg to reach 3.00.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import slip_builder  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))
CATS = {c["name"]: c for c in CFG["categories"]}
ROLLOVER = ("three_odds", "three_odds_enhanced")


def leg(eid, odds=1.45, **over):
    out = {"eventId": eid, "home": "H" + eid, "away": "A" + eid,
           "market": "Over/Under", "market_family": "totals",
           "market_id": "18", "specifier": "total=1.5",
           "outcome": "Over 1.5", "odds": odds,
           "kickoff_wat": "2027-12-12T21:00:00+01:00",
           "c_hat": 80.0, "confidence": 80.0, "implied_prob": 69.0,
           "thin_data": False, "story_disagrees": False,
           "lb_ev": 0.05, "ev_value": 0.1}
    out.update(over)
    return out


def verdict(eid, **over):
    out = {"eventId": eid, "verdict": "SELECTION",
           "thin_data": False, "story_disagrees": False}
    out.update(over)
    return out


def rated(eid, odds=1.45):
    return {"eventId": eid, "ft_over15_odds": odds,
            "p_model_pct": 80.0, "c_hat": 80.0,
            "p_market_pct": 69.0, "kickoff_wat": "2027-12-12"}


class TestRolloverConfig(unittest.TestCase):
    def test_both_slips_carry_the_guard(self):
        for name in ROLLOVER:
            build = CATS[name]["build"]
            self.assertTrue(build.get("rollover_guard"), name)
            self.assertTrue(build["exclude_thin_data"], name)
            self.assertEqual(build["pool_source"],
                             "tier1_calibrated_pool", name)
            self.assertEqual(build["cap"], 5, name)
            self.assertEqual(build["target"], 3.0, name)
            self.assertEqual(build["product_floor"], 3.0, name)
            self.assertEqual(build["ceiling"], 4.0, name)


class TestTier1AccumulateGuard(unittest.TestCase):
    def test_clean_target_passes(self):
        build = CATS["three_odds"]["build"]
        acc = slip_builder._tier1_accumulate(
            [rated("a"), rated("b"), rated("c")], build)
        self.assertTrue(acc["book"], acc)
        self.assertGreaterEqual(acc["product"], 3.0)
        self.assertLess(acc["product"], 4.0)
        self.assertLessEqual(len(acc["legs"]), 5)

    def test_short_below_target_books_nothing(self):
        build = CATS["three_odds"]["build"]
        acc = slip_builder._tier1_accumulate(
            [rated(str(i), odds=1.20) for i in range(5)], build)
        self.assertFalse(acc["book"], acc)
        self.assertTrue(
            any("rollover" in f and "no code" in f
                for f in acc["failed_tests"]), acc)


class TestBuilderFenceGuard(unittest.TestCase):
    def _fence(self, name, legs, verdicts):
        out = {name: {"legs": list(legs),
                      "combined_odds": slip_builder.combined_odds(legs),
                      "notes": []}}
        slip_builder.apply_slip_blocking_fence(out, verdicts, CFG)
        return out[name]

    def test_thin_leg_empties_the_slip(self):
        for name in ROLLOVER:
            legs = [leg("a"), leg("b"), leg("c")]
            verdicts = [verdict("a"), verdict("b"),
                        verdict("c", thin_data=True)]
            info = self._fence(name, legs, verdicts)
            self.assertEqual(info["legs"], [], name)
            self.assertIsNone(info["combined_odds"], name)
            self.assertIn("rollover guard",
                          " ".join(info["notes"]), name)

    def test_padded_filler_empties_the_slip(self):
        # A gate-failed filler added to reach 3.00 is not a leg.
        for name in ROLLOVER:
            legs = [leg("a"), leg("b"), leg("c")]
            verdicts = [verdict("a"), verdict("b"),
                        verdict("c", slip_eligible=False)]
            info = self._fence(name, legs, verdicts)
            self.assertEqual(info["legs"], [], name)
            self.assertIn("rollover guard",
                          " ".join(info["notes"]), name)

    def test_audit_blocked_filler_empties_the_slip(self):
        legs = [leg("a"), leg("b"), leg("c")]
        verdicts = [verdict("a"), verdict("b"),
                    verdict("c", evidence_verdict="NOT_SUPPORTED")]
        info = self._fence("three_odds", legs, verdicts)
        self.assertEqual(info["legs"], [])

    def test_short_below_target_publishes_empty_with_reason(self):
        legs = [leg(str(i), odds=1.20) for i in range(4)]
        verdicts = [verdict(str(i)) for i in range(4)]
        info = self._fence("three_odds", legs, verdicts)
        self.assertEqual(info["legs"], [])
        self.assertIn("below the 3.00", " ".join(info["notes"]))

    def test_clean_target_passes_the_fence(self):
        legs = [leg("a"), leg("b"), leg("c")]
        verdicts = [verdict("a"), verdict("b"), verdict("c")]
        info = self._fence("three_odds", legs, verdicts)
        self.assertEqual(len(info["legs"]), 3)


class TestBookingGateGuard(unittest.TestCase):
    def _pairs(self, legs):
        return [(l, {"eventId": l["eventId"], "odds": l["odds"]})
                for l in legs]

    def test_thin_leg_mints_no_code(self):
        for name in ROLLOVER:
            legs = [leg("a"), leg("b"), leg("c", thin_data=True)]
            kept, removed, record = slip_gate.enforce_post_backfill(
                name, self._pairs(legs), 3, CFG)
            self.assertEqual(kept, [], name)
            self.assertTrue(removed, name)
            self.assertIn("rollover", record.get("shortfall") or "",
                          name)

    def test_padded_filler_mints_no_code(self):
        # Wrong-definition filler (not Over 1.5) never pads to 3.00.
        legs = [leg("a"), leg("b"),
                leg("c", market="1X2", outcome="Home",
                    market_family="1x2")]
        kept, _removed, _record = slip_gate.enforce_post_backfill(
            "three_odds", self._pairs(legs), 3, CFG)
        self.assertEqual(kept, [])

    def test_short_below_target_mints_no_code(self):
        legs = [leg(str(i), odds=1.20) for i in range(4)]
        kept, removed, record = slip_gate.enforce_post_backfill(
            "three_odds", self._pairs(legs), 4, CFG)
        self.assertEqual(kept, [])
        self.assertIn("rollover_below_target",
                      [r for _l, r in removed])
        self.assertFalse(record["ok"])

    def test_clean_target_passes_the_gate(self):
        legs = [leg("a"), leg("b"), leg("c")]
        kept, removed, record = slip_gate.enforce_post_backfill(
            "three_odds", self._pairs(legs), 3, CFG)
        self.assertEqual(len(kept), 3, record)
        self.assertEqual(removed, [])
        self.assertTrue(record["ok"], record)


if __name__ == "__main__":
    unittest.main()
