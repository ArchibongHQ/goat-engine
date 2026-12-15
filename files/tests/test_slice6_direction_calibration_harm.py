"""Slice 6 (15 Dec 2026 board audit Phase 1 items 7-8 + harm feed).

Direction caps (opposite favourite, plus-line, family) printed on
every slip and enforced at slip build; calibration claim shrunk
toward the de-vigged market by the information-test w-hat with rung
and n stamped, claims narrowed while w-hat CI includes 0; harm
paired recording never counts identical or duplicate pairs as live
units, and direction-cap with/without pairs are recorded.
"""
import json
import os
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)


def leg(eid, family="asian_handicap", outcome="Away (+1.5)",
        favourite="home", odds=1.5, confidence=60.0):
    return {"eventId": eid, "market_family": family,
            "market": "Handicap" if "handicap" in family else family,
            "outcome": outcome, "favourite_side": favourite,
            "odds": odds, "confidence": confidence,
            "home": "H" + eid, "away": "A" + eid,
            "story_exact_match": True}


class DirectionCaps(unittest.TestCase):
    def test_classify_opposite_plus_and_family(self):
        import direction_caps as dc
        c = dc.classify(leg("1"))
        self.assertEqual(c["side"], "away")
        self.assertTrue(c["opposite_favourite"])
        self.assertTrue(c["plus_line"])
        self.assertEqual(c["family"], "asian_handicap")
        c2 = dc.classify(leg("2", outcome="Home (-0.5)",
                             favourite="home"))
        self.assertFalse(c2["opposite_favourite"])
        self.assertFalse(c2["plus_line"])
        # Neutral outcome: not classifiable, never guessed.
        c3 = dc.classify(leg("3", family="totals", outcome="Over 2.5"))
        self.assertIsNone(c3["opposite_favourite"])
        # Favourite parsed from the evaluated 1X2 implied reason.
        v = leg("4", outcome="Away (+0.5)", favourite=None)
        v.pop("favourite_side")
        v["evaluated_families"] = {"1x2": {"reason":
            "Model H 60% / D 25% / A 15% vs margin-removed implied "
            "H 58.0% / D 26.0% / A 16.0%. Not selected."}}
        self.assertTrue(dc.classify(v)["opposite_favourite"])

    def test_favourite_map_and_team_total_side(self):
        import direction_caps as dc
        events = [{"eventId": "sr:match:73601920",
                   "odds": {"markets": [{"name": "1X2", "outcomes":
                       {"Home": 1.34, "Draw": 4.7, "Away": 5.3}}]}}]
        fav = dc.favourite_map_from_events(events)
        self.assertEqual(fav["sr:match:73601920"], "home")
        v = leg("9", family="team_totals", outcome="Over 1.5",
                favourite="home")
        v["market"] = "Away O/U"
        self.assertTrue(dc.classify(v)["opposite_favourite"])

    def test_caps_enforced_by_replacement_and_printed(self):
        import direction_caps as dc
        legs = [leg(str(i)) for i in range(6)]  # all opp/plus/AH
        alts = [leg("a%d" % i, family=f, outcome=o, favourite="home")
                for i, (f, o) in enumerate([
                    ("1x2", "Home"), ("draw_no_bet", "Home"),
                    ("double_chance", "Home or Draw"),
                    ("team_totals", "Over 0.5"),
                    ("totals", "Over 2.5"), ("btts", "Yes")])]
        out, rec = dc.apply_direction_caps(legs, alts)
        self.assertTrue(rec["caps_met"], rec)
        self.assertLessEqual(rec["after"]["opposite_share"], 0.5)
        self.assertLessEqual(rec["after"]["plus_line_share"], 0.35)
        self.assertLessEqual(rec["after"]["max_family_share"], 0.35)
        note = dc.caps_note("top_5", rec)
        for token in ("opposite-favourite", "plus-line", "family",
                      "cap 50%", "cap 35%"):
            self.assertIn(token, note)

    def test_preserve_count_labels_unmet_never_silent(self):
        import direction_caps as dc
        legs = [leg(str(i)) for i in range(4)]
        out, rec = dc.apply_direction_caps(legs, [],
                                           preserve_count=True)
        self.assertEqual(len(out), 4)
        self.assertFalse(rec["caps_met"])
        self.assertIn("UNMET", dc.caps_note("lottery_ticket", rec))

    def test_homogeneous_slip_never_emptied_labels_unmet(self):
        # Every leg violates the family cap at any slip size (one
        # family = 100% > 35%), so dropping can only meet the cap
        # by emptying the slip. A non-quota slip books short, never
        # skipped: keep the legs and label UNMET, as quota slips do.
        import direction_caps as dc
        legs = [leg(str(i), family="goals", outcome="Over 1.5",
                    favourite="home") for i in range(5)]
        out, rec = dc.apply_direction_caps(legs, [])
        self.assertEqual([l["eventId"] for l in out],
                         [l["eventId"] for l in legs])
        self.assertEqual(rec["dropped"], 0)
        self.assertFalse(rec["caps_met"])
        self.assertIn("UNMET", dc.caps_note("defensible_10", rec))
        # Two-leg category (e.g. nonsenior): family cap allows
        # floor(0.35 * 2) = 0 legs, so it is unmeetable, not a
        # reason to drop both legs.
        out2, rec2 = dc.apply_direction_caps(legs[:2], [])
        self.assertEqual(len(out2), 2)
        self.assertFalse(rec2["caps_met"])

    def test_themed_family_slip_exempt_family_but_printed(self):
        import direction_caps as dc
        legs = [leg(str(i), family="halves", outcome="Home or Draw",
                    favourite="home") for i in range(5)]
        out, rec = dc.apply_direction_caps(
            legs, [], exempt_families={"halves"})
        self.assertEqual(len(out), 5)
        self.assertTrue(rec["caps_met"], rec)
        self.assertIn("family halves 5/5",
                      dc.caps_note("halves_10", rec))


class CalibrationShrink(unittest.TestCase):
    def test_w_hat_zero_shrinks_claim_to_market(self):
        import direction_caps as dc
        rec = dc.calibration_shrink(70.0, 55.0, w_hat=0.0,
                                    w_ci=[0.0, 0.0], rung="beta_shrunk",
                                    family_n=109)
        self.assertEqual(rec["shrunk_confidence_pct"], 55.0)
        self.assertEqual(rec["effective_w"], 0.0)
        self.assertIn("no confidence above market", rec["claim"])
        self.assertIn("beta_shrunk", rec["printed"])
        self.assertIn("n=109", rec["printed"])
        self.assertIn("w-hat 0.000", rec["printed"])

    def test_ci_including_zero_narrows_even_if_w_positive(self):
        import direction_caps as dc
        rec = dc.calibration_shrink(70.0, 55.0, w_hat=0.4,
                                    w_ci=[0.0, 0.7], rung="identity_only",
                                    family_n=12)
        self.assertEqual(rec["effective_w"], 0.0)
        self.assertEqual(rec["shrunk_confidence_pct"], 55.0)

    def test_proven_w_shrinks_part_way_and_missing_market_honest(self):
        import direction_caps as dc
        rec = dc.calibration_shrink(70.0, 55.0, w_hat=0.4,
                                    w_ci=[0.1, 0.7], rung="fitted",
                                    family_n=400)
        self.assertAlmostEqual(rec["shrunk_confidence_pct"], 61.0)
        rec2 = dc.calibration_shrink(70.0, None, w_hat=0.0,
                                     w_ci=[0.0, 0.0], rung="x",
                                     family_n=None)
        self.assertIsNone(rec2["shrunk_confidence_pct"])
        self.assertIn("market price missing", rec2["claim"])


class HarmPairedRecording(unittest.TestCase):
    def test_identical_and_duplicate_pairs_not_live_units(self):
        import goals_rich_harm_monitor as harm
        same = {"eventId": "sr:match:73601881", "market": "Over/Under",
                "outcome": "Over 1.5", "odds": 1.4, "result": "win"}
        rows = []
        for cat in ("three_odds", "goal_rush"):
            for slot in range(20):
                rows.append({"date": "2026-12-15", "category": cat,
                             "slot": slot, "source": "live",
                             "with": dict(same), "without": dict(same),
                             "profit_with": 0.4, "profit_without": 0.4})
        rep = harm.monitor(rows)
        self.assertEqual(rep["n_live_paired_units"], 0)
        self.assertEqual(rep["n_excluded_identical_pairs"], 40)
        self.assertEqual(rep["status"], "INSUFFICIENT")

    def test_duplicate_informative_pair_counted_once(self):
        import goals_rich_harm_monitor as harm
        w = {"eventId": "sr:match:73601882", "market": "Over/Under",
             "outcome": "Over 1.5", "odds": 1.4, "result": "lose"}
        wo = {"eventId": "sr:match:73601883", "market": "Over/Under",
              "outcome": "Over 1.5", "odds": 1.5, "result": "win"}
        rows = [{"date": "2026-12-15", "category": cat, "slot": 0,
                 "source": "live", "with": dict(w),
                 "without": dict(wo), "profit_with": -1.0,
                 "profit_without": 0.5}
                for cat in ("three_odds", "goal_rush")]
        rep = harm.monitor(rows)
        self.assertEqual(rep["n_live_paired_units"], 1)
        self.assertEqual(rep["n_excluded_duplicate_pairs"], 1)

    def test_paired_rows_mark_informative(self):
        import paired_settlement as ps
        a = leg("sr:match:73601890", family="totals", outcome="Over 1.5")
        b = leg("sr:match:73601891", family="totals", outcome="Over 1.5")
        rows, _, _ = ps.paired_rows("2026-12-15", "three_odds",
                                    [a, b], [a, b])
        self.assertTrue(all(r["informative"] is False for r in rows))
        rows2, _, _ = ps.paired_rows("2026-12-15", "three_odds",
                                     [a], [b])
        self.assertTrue(rows2[0]["informative"])

    def test_direction_paired_recording_dedupes(self):
        import direction_caps as dc
        with tempfile.TemporaryDirectory() as td:
            with_legs = [leg("sr:match:73601900", family="1x2",
                             outcome="Home")]
            without = [leg("sr:match:73601901")]
            r1 = dc.record_direction_paired(
                td, "2026-12-15", "top_5", with_legs, without)
            r2 = dc.record_direction_paired(
                td, "2026-12-15", "defensible_10", with_legs, without)
            self.assertEqual(r1["paired"], 1)
            self.assertEqual(r2["paired"], 0)
            self.assertEqual(r2["duplicates_excluded"], 1)
            path = os.path.join(td, dc.PAIRED_NAME)
            with open(path) as fh:
                rows = [json.loads(x) for x in fh if x.strip()]
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]["informative"])
            self.assertEqual(rows[0]["kind"], "direction_caps")


class Wiring(unittest.TestCase):
    def test_audit_live_stamps_direction_and_shrink(self):
        import audit_live_wiring as alw
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "information_test.json"),
                      "w") as fh:
                json.dump({"w_hat": 0.0, "n_primary": 925,
                           "days_primary": 10,
                           "overall": {"w_hat": 0.0,
                                       "w_ci": [0.0, 0.0], "n": 925,
                                       "days": 10},
                           "by_family": {"asian_handicap":
                                         {"n": 109}}}, fh)
            v = leg("sr:match:73601910")
            v.update({"verdict": "SELECTION", "implied_prob": 55.0,
                      "combined_score": 50.0,
                      "score_breakdown": {"confidence": 60, "data": 50,
                                          "edge": 50, "lowvar": 50,
                                          "news": 50,
                                          "weights": {"news": 0.1}}})
            rep = alw.apply_live([v], run_dir=td, date="2026-12-15")
            self.assertTrue(v["opposite_favourite"])
            self.assertTrue(v["plus_line"])
            self.assertEqual(v["confidence_market_shrunk_pct"], 55.0)
            self.assertEqual(v["cal_family_n"], 109)
            self.assertIn("beta_shrunk", v["calibration_printed"])
            self.assertFalse(rep["claims"]["edge_claim_allowed"])
            self.assertEqual(rep["direction_caps"]["opposite"], 1)
            self.assertEqual(rep["calibration_shrink"]["stamped"], 1)

    def test_slip_builder_prints_caps_and_records_paired(self):
        import slip_builder
        with open(os.path.join(FILES, "slip_builder.py")) as fh:
            src = fh.read()
        self.assertTrue("direction caps" in src)
        self.assertTrue("record_direction_paired" in src)
        for field in ("opposite_favourite", "plus_line",
                      "confidence_market_shrunk_pct",
                      "calibration_printed"):
            self.assertIn(field, slip_builder.LEG_FIELDS)


if __name__ == "__main__":
    unittest.main()
