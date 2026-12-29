"""Peter discard authorisation, 24 Dec 2026 Nigerian time.

The Tier 1 cap of 2.10, the overlap cap as a fence,
empty-majority withholding and below-half suppression are
discarded. Each becomes ranking, labelling or reporting
information. The clean floor part was superseded on 29 Dec 2026:
below minus 21.8 percent routes to Lottery only. Hard bans stay: never Under, never GG-No,
Both Halves Under 1.5 Yes banned and No allowed, no simulated
fixtures, no padding, at most fifty legs, NOT_SUPPORTED and thin
data fences stay.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import empty_majority_gate
import leg_parity
import slip_builder
import slip_gate


def leg(event="e1", lb_ev=-0.30, odds=1.80, **over):
    row = {
        "eventId": event, "home": "Home", "away": "Away",
        "market": "Over/Under", "outcome": "Over 1.5",
        "specifier": "total=1.5", "market_id": "18",
        "odds": odds, "lb_ev": lb_ev, "lb_chance": 0.40,
        "lb_basis": leg_parity.LB_BASIS, "ev_value": -10.0,
        "confidence": 55.0, "c_hat": 55.0,
        "confidence_calibrated": 55.0, "implied_prob": 52.0,
        "thin_data": False, "kickoff_wat": "2026-12-24 20:00",
        "combined_score": 50.0, "value_edge": 3.0,
        "raw_prob": 55.0,
    }
    row.update(over)
    return row


class CleanFloorRoutesLotteryOnly(unittest.TestCase):
    def test_below_floor_leg_refused_clean_admitted_lottery(self):
        # Peter, 29 Dec 2026, superseding the 24 Dec discard for
        # this fence only.
        self.assertFalse(
            leg_parity.slip_admission_ok("steady_5", leg()))
        self.assertFalse(leg_parity.clean_lb_ok("steady_5", leg()))
        self.assertIn(
            "below_clean_floor_lottery_only",
            leg_parity.admission_reasons("steady_5", leg()))
        self.assertTrue(leg_parity.slip_admission_ok(
            "lottery_ticket", leg()))

    def test_penalty_is_proportional_and_labelled(self):
        shallow = leg_parity.clean_floor_penalty_pts(leg(lb_ev=-0.268))
        deep = leg_parity.clean_floor_penalty_pts(leg(lb_ev=-0.418))
        self.assertAlmostEqual(shallow, 5.0, places=6)
        self.assertAlmostEqual(deep, 20.0, places=6)
        self.assertEqual(
            leg_parity.clean_floor_penalty_pts(leg(lb_ev=-0.10)), 0.0)
        self.assertTrue(leg_parity.below_clean_floor(leg()))
        label = leg_parity.lottery_label("steady_5", [leg(), leg("e2", -0.1)])
        self.assertIn("cautious value margin below", label)
        self.assertIn("1 of 2", label)
        lottery = leg_parity.lottery_label("lottery_ticket", [leg()])
        self.assertIn("Lottery ticket", lottery)

    def test_clean_pool_excludes_below_floor_leg(self):
        pool = slip_builder._clean_pool(
            "steady_5", [leg(), leg("e2", -0.10)])
        self.assertEqual(len(pool), 1)
        self.assertFalse(any(row.get("below_clean_floor")
                             for row in pool))
        self.assertIn("below_clean_floor",
                      slip_builder.slip_ranking_labels(leg()))

    def test_ranking_penalty_orders_clean_leg_first(self):
        clean = leg("clean", -0.10)
        below = leg("below", -0.40)
        self.assertGreater(slip_builder.penalty_pts(below),
                           slip_builder.penalty_pts(clean))

    def test_hard_bans_still_fence(self):
        under = leg(outcome="Under 1.5")
        ok, reasons = slip_builder.slip_admission(
            under, None, "steady_5", verdict=under)
        self.assertFalse(ok)
        self.assertIn("under_direction", reasons)
        bh_yes = leg(market="Both Halves Under X.5", outcome="Yes",
                     specifier="total=1.5")
        self.assertFalse(slip_builder.slip_admission(
            bh_yes, None, "steady_5", verdict=bh_yes)[0])
        bh_no = leg(market="Both Halves Under X.5", outcome="No",
                    specifier="total=1.5")
        self.assertTrue(slip_builder.slip_admission(
            bh_no, None, "steady_5", verdict=bh_no)[0])
        self.assertFalse(leg_parity.slip_admission_ok(
            "steady_5", leg(evidence_verdict="NOT_SUPPORTED")))
        self.assertFalse(leg_parity.slip_admission_ok(
            "steady_5", leg(thin_data=True)))


class OverlapCapIsReportOnly(unittest.TestCase):
    def test_apply_overlap_cap_removes_nothing_and_counts(self):
        built = {}
        for name in ("steady_5", "bold_10", "long_50", "long_100",
                     "banker_treble"):
            built[name] = {"legs": [leg("shared")], "notes": []}
        removed = slip_builder.apply_overlap_cap(built, {})
        self.assertEqual(removed, {})
        for info in built.values():
            self.assertEqual(len(info["legs"]), 1)
            self.assertEqual(
                info["overlap_report"]["max_appearances"], 5)
            self.assertEqual(info["overlap_report"]["removals"], 0)
            self.assertTrue(any("overlap report" in note
                                for note in info["notes"]))

    def test_slip_gate_overlap_removes_nothing(self):
        slips = {"value_picks": [leg("a"), leg("b")],
                 "steady_5": [leg("a"), leg("b")]}
        kept, removed = slip_gate.enforce_overlap(slips)
        self.assertEqual(len(kept), 2)
        self.assertEqual(removed, [])
        self.assertEqual(slip_gate.validate_overlap(slips), [])
        report = slip_gate.overlap_report(slips)
        self.assertEqual(report["value_picks"]["shared_with"]
                         ["steady_5"], 2)


class Tier1CapDiscarded(unittest.TestCase):
    def test_over_2_5_price_2_50_admitted_and_ranked(self):
        rated = {
            "eventId": "e1", "over25_odds": 2.50, "market_band": "C",
            "xg_band": "ok", "league_status": "ok",
            "shape_pass": True, "ft_over15_odds": 1.80,
            "league": "Test League", "c_hat": 70.0,
            "kickoff_wat": "2026-12-24 20:00",
        }
        ok, reason = slip_builder._tier1_gates(
            dict(rated), {"band_cap": 2.10, "admit_band_c": True},
            False, False, None, None)
        self.assertTrue(ok, reason)
        other = dict(rated, eventId="e2", over25_odds=1.90,
                     market_band="B", c_hat=60.0)
        ranked = slip_builder._tier1_rank_pool([other, rated])
        self.assertEqual(ranked[0]["eventId"], "e1")


class EmptyMajorityIsInformational(unittest.TestCase):
    def _board(self, filled):
        rows = []
        for name in empty_majority_gate.ACTIVE_CATEGORIES:
            if name in filled:
                rows.append({"category": name, "legs": [leg(name)],
                             "qualified": 1})
            else:
                rows.append({
                    "category": name, "legs": [], "qualified": 0,
                    "empty_reason": "0 qualified leg(s) after every "
                                    "slip gate; ships empty, never "
                                    "padded"})
        return {"slips": rows, "board_type": "main",
                "empty_majority_gate": {
                    "board_type": "main",
                    "config_version":
                        empty_majority_gate.CONFIG_VERSION,
                    "eligible_selection_count": 30,
                    "lawful_pool": None}}

    def test_over_half_feasible_core_empty_does_not_withhold(self):
        result = empty_majority_gate.assess(
            self._board({"three_odds", "steady_5"}),
            stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertTrue(any("empty majority" in warning
                            for warning in result["warnings"]))
        self.assertGreater(len(result["empty_core"]), 0)

    def test_silent_empty_still_blocks(self):
        board = self._board(set(empty_majority_gate.CORE_CATEGORIES))
        for row in board["slips"]:
            if row["category"] == "steady_5":
                row["legs"] = []
                row["empty_reason"] = ""
        result = empty_majority_gate.assess(board, stage="prebooking")
        self.assertFalse(result["passed"])
        self.assertTrue(any("no named reason" in failure
                            for failure in result["failures"]))


class BelowHalfRenamesAndBooks(unittest.TestCase):
    def test_slip_gate_keeps_legs_and_renames(self):
        # Inside the clean floor, so this test isolates the
        # below-half rename from the 29 Dec 2026 floor rule.
        legs = [(leg("a", odds=1.60, confidence=65.0, c_hat=65.0,
                    confidence_calibrated=65.0, implied_prob=62.0,
                    raw_prob=65.0), {"odds": 1.60}),
                (leg("b", odds=1.60, confidence=65.0, c_hat=65.0,
                    confidence_calibrated=65.0, implied_prob=62.0,
                    raw_prob=65.0), {"odds": 1.60}),
                (leg("c", odds=1.60, confidence=65.0, c_hat=65.0,
                    confidence_calibrated=65.0, implied_prob=62.0,
                    raw_prob=65.0), {"odds": 1.60})]
        kept, removed, record = slip_gate.enforce_post_backfill(
            "bold_10", legs, 3, {})
        self.assertEqual(len(kept), 3)
        self.assertNotIn("below_half_target",
                         [reason for _leg, reason in removed])
        self.assertIn("below_half", record)
        self.assertTrue(record["ok"], record)
        self.assertIn("4.10", record["renamed_name"])


class OracleViews(unittest.TestCase):
    def test_views_populate_from_ranked_pool(self):
        import oracle_views
        verdicts = []
        for index in range(12):
            verdicts.append(leg(
                "e%d" % index, lb_ev=-0.10, odds=1.50,
                confidence=70.0 - index, story="GOALS",
                kickoff_wat="2026-12-24 %02d:00" % (12 + index),
                priced_legs=[{
                    "family": "totals", "market": "Over/Under",
                    "outcome": "Over 2.5", "specifier": "total=2.5",
                    "market_id": "18", "odds": 2.50,
                    "raw_prob": 45.0, "value_edge": 5.0,
                    "in_set": True}]))
        verdicts.append(leg("under", outcome="Under 1.5"))
        views = oracle_views.build_oracle_views(verdicts)
        self.assertIn("oracle_stats_best", views)
        self.assertEqual(len(views["oracle_stats_best"]["legs"]), 12)
        self.assertEqual(len(views["oracle_top20"]["legs"]), 12)
        self.assertEqual(len(views["oracle_ladder_over25"]["legs"]), 12)
        self.assertTrue(all(
            row["outcome"] != "Under 1.5"
            for view in views.values() for row in view["legs"]))
        for view in views.values():
            self.assertLessEqual(len(view["legs"]), 50)
            for row in view["legs"]:
                self.assertTrue(row["eventId"])
                self.assertTrue(row["market"])
                self.assertTrue(row["outcome"])
                self.assertIn("specifier", row)
                self.assertGreater(row["odds"], 1.0)
                self.assertIn("bookAs", row)
        odds100 = views["oracle_odds100"]
        self.assertTrue(odds100["legs"])
        if odds100["combined_odds"] < 50:
            self.assertIn("achieved", odds100["display_name"])


class ProducerPricedLegs(unittest.TestCase):
    def test_priced_legs_emission_shape_and_cap(self):
        import story_selector
        legs = []
        for index in range(20):
            legs.append({
                "story": "GOALS", "market": "Over/Under",
                "market_name": "Over/Under", "outcome": "Over 1.5",
                "specifier": "total=1.5", "odds": 1.50 + index / 100,
                "p_stats": 0.60, "p_fair": 0.55, "delta_p": 0.05,
                "ev": 0.02, "eligible": True})
        event = {"eventId": "e1", "odds": {"markets": [{
            "id": "18", "name": "Over/Under", "status": 0,
            "specifier": "total=1.5",
            "outcomes": {"Over 1.5": 1.50, "Under 1.5": 2.50}}]}}
        verdict = {"eventId": "e1", "legs": legs,
                   "evaluated_families": {"totals": {}}}
        story_selector.attach_priced_legs(verdict, event)
        rows = verdict["priced_legs"]
        self.assertTrue(rows)
        self.assertLessEqual(len(rows), 12)
        row = rows[0]
        for field in ("family", "market", "outcome", "specifier",
                      "market_id", "odds", "raw_prob", "value_edge",
                      "in_set"):
            self.assertIn(field, row)
        self.assertEqual(row["market_id"], "18")
        self.assertEqual(
            verdict["evaluated_families"]["totals"]["priced_legs"],
            rows)


class TestBelowFloorLabelSurfaces(unittest.TestCase):
    def test_leg_object_stamps_below_floor(self):
        # Regression 24 Dec 2026: Singles Basket legs below the
        # former clean floor shipped with no stamp and no face
        # label because build_report dropped builder notes on
        # the singles branch and leg_object dropped the stamp.
        import build_report
        leg = {"eventId": "e1", "lb_ev": -0.23, "odds": 1.42,
               "confidence": 65.8, "combined_score": 49.39}
        out = build_report._leg_object(dict(leg))
        self.assertTrue(out["below_clean_floor"])
        self.assertGreater(out["clean_floor_penalty_pts"], 0)
        out2 = slip_builder.leg_object(dict(leg))
        self.assertTrue(out2["below_clean_floor"])
        clean = dict(leg, lb_ev=-0.10)
        self.assertFalse(
            build_report._leg_object(clean)["below_clean_floor"])


if __name__ == "__main__":
    unittest.main()
