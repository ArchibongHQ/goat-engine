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
from unittest import mock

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
        # rule-map: D31 effect=floor
        info = self._fence("three_odds", legs, verdicts)
        self.assertEqual(info["legs"], [])

    def test_short_below_target_publishes_empty_with_reason(self):
        legs = [leg(str(i), odds=1.20) for i in range(4)]
        verdicts = [verdict(str(i)) for i in range(4)]
        info = self._fence("three_odds", legs, verdicts)
        self.assertEqual(info["legs"], [])
        self.assertIn("below the 3.00", " ".join(info["notes"]))

    def test_drop_to_two_in_band_empties_the_slip(self):
        # Booked minimum 3: pair at 3.24 still mints no code.
        legs = [leg("a", odds=1.80), leg("b", odds=1.80),
                leg("c", odds=1.10)]
        verdicts = [verdict("a"), verdict("b"),
                    verdict("c", thin_data=True)]
        # rule-map: D31 effect=floor
        info = self._fence("three_odds", legs, verdicts)
        self.assertEqual(info["legs"], [])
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


    def test_pair_in_band_mints_no_code(self):
        legs = [leg("a", odds=1.80), leg("b", odds=1.80)]
        # rule-map: D31 effect=floor
        kept, _r, _rec = slip_gate.enforce_post_backfill(
            "three_odds", self._pairs(legs), 2, CFG)
        self.assertEqual(kept, [])

class TestParityPoolBeforeOptimizer(unittest.TestCase):
    def test_parity_failing_leg_excluded_before_optimizing(self):
        # 23 Dec 2026: optimizer chose 4 legs at 3.03, then the
        # parity gate removed one leg and the rollover guard emptied
        # both slips at 2.33. Parity must judge the pool first, so
        # the optimizer searches only legs that can actually ship
        # and the remaining clean legs can still reach the band.
        ranked = [rated("bad"), rated("a"), rated("b"), rated("c")]
        verdicts = {
            eid: verdict(
                eid, market="Over/Under", outcome="Over 1.5",
                evidence_verdict="SUPPORTED",
                story_pick={"market": "Over/Under",
                            "outcome": "Over 1.5"})
            for eid in ("bad", "a", "b", "c")}
        # Double Chance verdict without p_win/p_draw fails R25, so
        # its synthetic Over 1.5 leg can never ship on any slip.
        verdicts["bad"].update(market="Double Chance",
                               outcome="Home or Draw")
        admitted, excluded = slip_builder._tier1_parity_admitted(
            ranked, verdicts, "three_odds")
        self.assertEqual([r["eventId"] for r in admitted],
                         ["a", "b", "c"])
        self.assertEqual(excluded, {"bad": ["verdict_r25"]})

    def test_audit_second_in_joined_violations_excluded(self):
        # Karbalaa shape, 24 Dec 2026: release_gate_reason joins
        # every violation with commas. When another violation
        # comes first, the audit fence is second in the string.
        # The pool must still exclude the leg before the
        # optimizer, not choose it and drop it at contract time.
        ranked = [rated("karbalaa"), rated("a"), rated("b"),
                  rated("c")]
        verdicts = {
            eid: verdict(
                eid, market="Over/Under", outcome="Over 1.5",
                evidence_verdict="SUPPORTED",
                story_pick={"market": "Over/Under",
                            "outcome": "Over 1.5"})
            for eid in ("karbalaa", "a", "b", "c")}
        # Test-change-reason, lane 197 on 25 Dec 2026: the
        # joined audit part is now a hard audit reason,
        # audit_stale. An audit_unverifiable part alone is a
        # label and no longer excludes before the optimizer;
        # that label emptied both three odds slips that
        # morning. The joined-string parsing proof stands.
        joined = ("release_gate:synthetic_leg_confidence_mismatch,"
                  "audit_stale")

        def contract_reason(_cat, leg):
            if leg.get("eventId") == "karbalaa":
                return joined
            return None

        with mock.patch.object(
                slip_builder._contract, "leg_contract_reason",
                side_effect=contract_reason):
            admitted, excluded = slip_builder._tier1_parity_admitted(
                ranked, verdicts, "three_odds")
        self.assertEqual([r["eventId"] for r in admitted],
                         ["a", "b", "c"])
        self.assertEqual(
            excluded, {"karbalaa": ["slip_contract:%s" % joined]})
        # The label part on its own, even second in a joined
        # string, admits the leg to the pool.
        label_only = ("release_gate:"
                      "synthetic_leg_confidence_mismatch,"
                      "audit_unverifiable")

        def label_reason(_cat, leg):
            if leg.get("eventId") == "karbalaa":
                return label_only
            return None

        with mock.patch.object(
                slip_builder._contract, "leg_contract_reason",
                side_effect=label_reason):
            admitted, excluded = \
                slip_builder._tier1_parity_admitted(
                    ranked, verdicts, "three_odds")
        self.assertEqual([r["eventId"] for r in admitted],
                         ["karbalaa", "a", "b", "c"])
        self.assertEqual(excluded, {})

    def test_overlap_cap_reserves_whole_rollover_slip(self):
        # Same day, second cut: parity fixed, the overlap cap then
        # removed one leg because only the optimizer minimum of
        # two legs was reserved, leaving 2.23 and an empty slip.
        # The priority rollover slip reserves every chosen leg;
        # larger slips absorb the cap instead.
        shared = leg("shared", odds=1.36)
        built = {
            "long_100": {"legs": [dict(shared), leg("x1"),
                                   leg("x2")], "notes": []},
            "long_50": {"legs": [dict(shared), leg("y1")],
                         "notes": []},
            "bold_20": {"legs": [dict(shared), leg("z1")],
                         "notes": []},
            "three_odds": {"legs": [leg("a", odds=1.28),
                                     leg("b", odds=1.31),
                                     leg("c", odds=1.33),
                                     dict(shared)], "notes": []},
        }
        slip_builder.apply_overlap_cap(built, CFG, eligible=[],
                                       verdicts=[])
        kept = built["three_odds"]["legs"]
        self.assertEqual(len(kept), 4)
        self.assertGreaterEqual(
            slip_builder.combined_odds(kept), 3.0)

    def test_identical_enhanced_empties_as_duplicate(self):
        # Test-change-reason: Peter final classification on
        # 23 Dec 2026 at 18:22 WAT exempts optional categories
        # from the overlap cap only. Exact-duplicate dedup
        # still binds Enhanced, so an identical leg set empties
        # with a named duplicate reason and mints no second
        # code. The full builder may refill a distinct lawful
        # combination; this unit proves the dedup step itself.
        legs = [leg("a", odds=1.28), leg("b", odds=1.31),
                leg("c", odds=1.33), leg("d", odds=1.36)]
        built = {
            "three_odds": {"legs": list(legs), "notes": []},
            "three_odds_enhanced": {
                "legs": [dict(row) for row in legs], "notes": []},
        }
        pairs = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(pairs,
                         [("three_odds_enhanced", "three_odds")])
        enhanced = built["three_odds_enhanced"]
        self.assertEqual(len(enhanced["legs"]), 0)
        self.assertEqual(len(enhanced["duplicate_legs"]), 4)
        self.assertEqual(enhanced["duplicate_of"], "three_odds")
        self.assertIn("identical leg set to three_odds",
                      enhanced["empty_reason"])
        self.assertEqual(len(built["three_odds"]["legs"]), 4)

    def test_synthetic_leg_carries_exact_leg_audit(self):
        # The slip contract excludes synthetic legs without an
        # exact-leg audit, but analysis only audits the selected
        # pick. The Tier 1 leg must stamp its own deterministic
        # parity audit, bound to market, specifier, outcome, odds.
        v = verdict(
            "a", market="2nd Half - Total", outcome="Over 0.5",
            evidence_verdict="WEAKLY_SUPPORTED", odds_age_hours=1.0,
            story_pick={"market": "Over/Under",
                        "outcome": "Over 1.5"})
        r = rated("a")
        r.update(home="Ha", away="Aa", league="Test League")
        leg = slip_builder._tier1_synthetic_leg(v, r)
        audit = leg["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["audited_market"], "Over/Under")
        self.assertEqual(audit["audited_specifier"], "total=1.5")
        self.assertEqual(audit["audited_outcome"], "Over 1.5")
        self.assertEqual(audit["audited_odds"], 1.45)
        self.assertEqual(audit["verdict"], "WEAKLY_SUPPORTED")
        self.assertEqual(audit["basis"], "parity_exact_leg")


if __name__ == "__main__":
    unittest.main()
