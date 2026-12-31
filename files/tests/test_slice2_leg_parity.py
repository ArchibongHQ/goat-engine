"""Slice 2 (15 Dec board audit): backfill/themed leg parity.

Golden fixtures: Alvechurch (themed leg opposite verdict/story),
Peterborough (DNB leg, no lb/cal fields, UNVERIFIABLE, bound odds
shortened), Zaragoza (c_hat 0 backfill). Clean slips exclude
cautious value margin below; Lottery keeps them labelled.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import leg_parity as lp  # noqa: E402
import slip_gate  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Alvechurch",
         "away": "Leighton Town", "verdict": "SELECTION",
         "market": "Double Chance", "market_id": "10",
         "specifier": "", "outcome": "Home or Draw", "odds": 1.11,
         "c_hat": 75.7, "confidence": 75.7, "confidence_calibrated":75.7,"ev_value":-15.973,"lb_chance":0.8108, "implied_prob": 85.5,
         "thin_data": False,
         "story_pick": {"family": "double_chance",
                        "market": "Double Chance",
                        "outcome": "Home or Draw"},
         "goal_verifier": {"evidence_audit":
                           {"verdict": "WEAKLY_SUPPORTED"}}}
    v.update(kw)
    return v


def leg(**kw):
    l = {"eventId": "sr:match:1", "home": "Alvechurch",
         "away": "Leighton Town", "market": "Double Chance",
         "market_id": "10", "specifier": "",
         "outcome": "Draw or Away", "odds": 2.40,
         "c_hat": 55.0, "confidence": 55.0, "confidence_calibrated":55.0,"ev_value":32.0, "implied_prob": 40.0,
         "sourced_from": "family_best_line:double_chance"}
    l.update(kw)
    return l


class TestParityStamp(unittest.TestCase):
    def test_alvechurch_opposite_direction_labels(self):
        # Family alternatives are overlapping views of one pool.
        # Direction against the verdict or story prints and
        # penalty-ranks; proof failures still fence.
        l = leg()
        rec = lp.stamp_parity(l, verdict())
        self.assertTrue(rec["ok"], rec)
        self.assertIn("direction_disagrees_verdict", rec["labels"])
        self.assertNotIn("direction_disagrees_verdict", rec["reasons"])
        self.assertEqual(l["parity"]["ok"], True)

    def test_peterborough_agrees_unverifiable_labels_and_fields(self):
        v = verdict(home="Peterborough United", away="Notts County",
                    market="Handicap", outcome="Away (+1.0)",
                    odds=1.32, c_hat=64.4, confidence=64.4,
                    story_pick={"family": "asian_handicap",
                                "market": "Handicap",
                                "outcome": "Away (+1.0)"},
                    goal_verifier={"evidence_audit":
                                   {"verdict": "UNVERIFIABLE"}})
        l = leg(home="Peterborough United", away="Notts County",
                market="Draw No Bet", outcome="Away", odds=2.25,
                c_hat=None, confidence=60.0, implied_prob=42.0,
                sourced_from="family_best_line:draw_no_bet")
        rec = lp.stamp_parity(l, v, bound_odds=2.10)
        self.assertTrue(rec["direction_agree"])
        self.assertIn("audit_unverifiable", rec["labels"])
        self.assertNotIn("evidence_floor", rec["reasons"])
        # UNVERIFIABLE now labels. This fixture still fails
        # parity on proof: its ev_value stamp matches neither
        # analysed nor bound odds for its confidence.
        self.assertIn("ev_basis_mismatch", rec["reasons"])
        self.assertFalse(rec["ok"], rec)
        # lb/cal fields present and repriced at bound odds, not 2.25
        self.assertIsNotNone(l["lb_ev"])
        self.assertEqual(l["c_hat"], 60.0)
        self.assertEqual(l["confidence_calibrated"], 60.0)
        self.assertEqual(rec["bound_odds"], 2.10)
        self.assertTrue(rec["repriced"])
        at_analysed = lp.compute_lb(dict(l, odds=2.25))["lb_ev"]
        self.assertLess(l["lb_ev"], at_analysed)

    def test_zaragoza_zero_c_hat_fails_floor(self):
        v = verdict(home="Real Zaragoza", away="Barcelona",
                    market="Double Chance & Total",
                    outcome="Home/Draw & Over 4.5", odds=39.0,
                    c_hat=0.0, confidence=0.0, thin_data=True)
        l = dict(v, sourced_from="backfill")
        rec = lp.stamp_parity(l, v, bound_odds=36.0)
        self.assertFalse(rec["ok"])
        self.assertIn("c_hat_floor", rec["reasons"])

    def test_agreeing_supported_leg_passes(self):
        l = leg(outcome="Home or Draw", odds=1.35, c_hat=88.0,
                confidence=88.0, confidence_calibrated=88.0, ev_value=18.8, implied_prob=70.0)
        rec = lp.stamp_parity(l, verdict())
        self.assertTrue(rec["ok"], rec)
        self.assertGreaterEqual(l["lb_ev"], 0)


class TestCleanLbEv(unittest.TestCase):
    def _legs(self):
        # Leg a is inside the -0.218 clean floor (Peter, 16 Dec
        # 09:15 WAT), leg b is below it but inside the Lottery
        # fence (Option A, 17 Dec 2026), leg c has no lb_ev.
        base = {"market": "1X2", "outcome": "Home", "odds": 1.5,
                "confidence": 62.0, "c_hat": 62.0,
                "implied_prob": 60.0,
                "story_pick": {"market": "1X2",
                               "outcome": "Home"},
                "story_disagrees": False, "thin_data": False}
        return [dict(base, eventId="a", lb_ev=0.05, ev_value=5.0),
                dict(base, eventId="b", lb_ev=-0.30,
                     ev_value=-5.0),
                dict(base, eventId="c",
                     ev_value=5.0)]  # missing lb: not clean

    def test_clean_excludes_negative_and_missing(self):
        # Test-change-reason: Peter 29 Dec 2026. Below the clean
        # floor and missing lower-bound value route to Lottery
        # only; the clean slip ships short, never padded.
        kept, removed, label = lp.apply_clean_lb_filter(
            "top_5", self._legs())
        self.assertEqual([l["eventId"] for l in kept], ["a"])
        self.assertEqual([l["eventId"] for l in removed],
                         ["b", "c"])
        self.assertIsNone(label)

    def test_lottery_keeps_labelled(self):
        # Option A fence: below-clean-floor leg b stays labelled;
        # leg c has no lb_ev, so the fence removes it.
        kept, removed, label = lp.apply_clean_lb_filter(
            "lottery_ticket", self._legs())
        self.assertEqual([l["eventId"] for l in kept], ["a", "b"])
        self.assertEqual([l["eventId"] for l in removed], ["c"])
        self.assertIn("cautious value margin below", label)
        self.assertIn("Lottery", label)

    # Peter, 15 Dec 2026: cautious value margin below is excluded from every
    # clean slip; only the Lottery keeps it, labelled. The
    # already-booked Overnight record is the one other exception,
    # labelled, because its legs cannot be unbooked. Regression:
    # a Tre Fiori leg at lb_ev -0.476 shipped label-only on the
    # hundred/thousand slips in the final-1710 pre-booking slips.
    FORMER_LABEL_ONLY = ("hundred_odds", "thousand_odds",
                         "twenty_thousand_odds", "three_odds",
                         "goal_rush", "nonsenior")

    def test_former_label_only_categories_are_clean(self):
        # Test-change-reason: Peter 29 Dec 2026. Every clean
        # category refuses below-floor legs; Lottery only keeps
        # them labelled with a proportional ranking penalty.
        for category in self.FORMER_LABEL_ONLY:
            with self.subTest(category=category):
                kept, removed, label = lp.apply_clean_lb_filter(
                    category, self._legs())
                self.assertEqual([l["eventId"] for l in kept],
                                 ["a"])
                self.assertEqual([l["eventId"] for l in removed],
                                 ["b", "c"])
                self.assertIsNone(label)
                self.assertFalse(lp.clean_lb_ok(
                    category, {"lb_ev": -0.476}))
                self.assertTrue(lp.below_clean_floor(
                    {"lb_ev": -0.476}))
                self.assertGreater(lp.clean_floor_penalty_pts(
                    {"lb_ev": -0.476}), 25.0)
                self.assertTrue(lp.below_clean_floor({}))
                self.assertFalse(lp.below_clean_floor(
                    {"lb_ev": -0.218}))
                self.assertTrue(lp.below_clean_floor(
                    {"lb_ev": -0.219, "ev_value": 9.0}))

    def test_overnight_record_keeps_labelled(self):
        # Fresh Overnight is clean; the already-booked record
        # keeps every leg labelled.
        kept, removed, label = lp.apply_clean_lb_filter(
            "overnight", self._legs())
        self.assertEqual([l["eventId"] for l in kept], ["a"])
        self.assertEqual([l["eventId"] for l in removed],
                         ["b", "c"])
        booked = [dict(l, early_pass_done=True)
                  for l in self._legs()]
        kept, removed, label = lp.apply_clean_lb_filter(
            "overnight", booked)
        self.assertEqual(len(kept), 3)
        self.assertEqual(removed, [])
        self.assertIn("cautious value margin below", label)

    def test_unknown_category_is_clean_not_label_only(self):
        # Test-change-reason: Peter 29 Dec 2026, as above for
        # every clean category, known or future.
        kept, removed, label = lp.apply_clean_lb_filter(
            "some_future_slip", self._legs())
        self.assertEqual([l["eventId"] for l in kept], ["a"])
        self.assertEqual([l["eventId"] for l in removed],
                         ["b", "c"])
        self.assertIsNone(label)

    def test_category_sets_partition_the_approved_slips(self):
        import json
        cfg_path = os.path.join(os.path.dirname(__file__), "..",
                                "slips_config.json")
        with open(cfg_path) as f:
            approved = {c["name"] for c in json.load(f)["categories"]}
        self.assertEqual(lp.LABEL_ONLY_CATEGORIES,
                         frozenset({"lottery_ticket", "overnight"}))
        self.assertFalse(lp.CLEAN_CATEGORIES
                         & lp.LABEL_ONLY_CATEGORIES)
        # Approved slips partition exactly; retired names stay in
        # CLEAN_CATEGORIES so historical boards keep the floor.
        self.assertEqual(
            (lp.CLEAN_CATEGORIES & approved)
            | lp.LABEL_ONLY_CATEGORIES, approved)
        # Test-change-reason: the six categories Peter retired
        # on 23 Dec 2026 at 18:22 WAT join the older retired
        # names in CLEAN_CATEGORIES, so historical boards keep
        # the same clean floor while new boards never build them.
        self.assertEqual(
            lp.CLEAN_CATEGORIES - approved,
            frozenset({"top_5", "hundred_odds",
                       "thousand_odds", "twenty_thousand_odds",
                       "defensible_10", "match_result_10",
                       "top_3_slip_score", "top_5_slip_score",
                       "top_8_slip_score", "non_under_three",
                       "verified_three", "plus_line_away_five"}))

    def test_slip_gate_enforces_clean_on_former_label_only(self):
        for category in self.FORMER_LABEL_ONLY:
            with self.subTest(category=category):
                legs = self._legs()
                want = ["a"]
                if category in ("three_odds", "goal_rush"):
                    # Tier 1 definition legs: Over 1.5 only.
                    legs = [dict(l, market="Over/Under",
                                 outcome="Over 1.5") for l in legs]
                if category == "three_odds":
                    # Test-change-reason: D31 booked minimum is
                    # 3 legs in the [3.00, 4.00) band, so the
                    # clean claim needs three clean legs in band
                    # (1.45 x 1.45 x 1.45 = 3.05) beside the same
                    # negative and missing-lb legs, which must
                    # still drop as negative_lb_ev.
                    legs = [dict(legs[0], odds=1.45),
                            dict(legs[0], eventId="a2", odds=1.45),
                            dict(legs[0], eventId="a3", odds=1.45),
                            legs[1], legs[2]]
                    want = ["a", "a2", "a3"]
                kept, removed, rec = \
                    slip_gate.enforce_post_backfill(
                        category, legs, 3, {})
                # Test-change-reason: Peter 29 Dec 2026. Below
                # floor and missing-value legs drop from clean
                # slips as negative_lb_ev and route to Lottery
                # only. The three clean three-odds legs stay in
                # band at 1.45 x 1.45 x 1.45 = 3.05.
                self.assertEqual(
                    [l["eventId"] for l, _s in kept], want)
                self.assertEqual(
                    [l["eventId"] for l, r in removed
                     if r == "negative_lb_ev"], ["b", "c"])

    def test_slip_gate_drops_below_floor_and_labels_lottery(self):
        # Test-change-reason: Peter 29 Dec 2026. The clean slip
        # drops below-floor and missing-value legs; Lottery
        # keeps the below-floor leg labelled and its sanity
        # fence still removes the missing-value leg.
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "top_5", self._legs(), 3, {})
        self.assertEqual([l["eventId"] for l, _s in kept],
                         ["a"])
        self.assertEqual(
            [l["eventId"] for l, r in removed
             if r == "negative_lb_ev"], ["b", "c"])
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "lottery_ticket", self._legs(), 3, {})
        self.assertEqual(len(kept), 2)
        self.assertEqual([r for _l, r in removed],
                         ["lottery_fence"])
        self.assertIn("cautious value margin below", rec.get("lottery_label") or "")


class TestShippedAudit(unittest.TestCase):
    def test_no_shipped_leg_absent_verdict_parity(self):
        v = verdict()
        bad = leg()  # opposite, no parity record
        slips = [{"name": "Match result 10",
                  "category": "match_result_10", "legs": [bad]}]
        violations = lp.audit_shipped_legs(slips, [v])
        self.assertTrue(any("parity" in x for x in violations),
                        violations)

    def test_shipped_leg_without_verdict_fails(self):
        orphan = leg(eventId="sr:match:999", outcome="Home or Draw")
        slips = [{"name": "Top 5", "category": "top_5",
                  "legs": [orphan]}]
        violations = lp.audit_shipped_legs(slips, [verdict()])
        self.assertTrue(any("no verdict" in x for x in violations))

    def test_clean_shipped_negative_lb_fails_lottery_labelled_ok(self):
        v = verdict()
        # Below the -0.218 clean floor (Peter, 16 Dec 09:15 WAT).
        l = dict(v, lb_ev=-0.30, lb_chance=0.6306)
        clean = [{"name": "Top 5", "category": "top_5", "legs": [l]}]
        self.assertTrue(lp.audit_shipped_legs(clean, [v]))
        # Test-change-reason: lane 110 exact label audit,
        # 25 Dec 2026. The fixture carried an abbreviated
        # label no writer generates. The shipped note must
        # carry the exact generated label, counts, threshold
        # and missing value wording together.
        lot = [{"name": "Lottery ticket", "category": "lottery_ticket",
                "legs": [l],
                "notes": [lp.lottery_label("lottery_ticket", [l])]}]
        self.assertEqual(lp.audit_shipped_legs(lot, [v]), [])

    def test_shipped_negative_lb_labelled_off_lottery_passes(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. A labelled below-floor leg ships on
        # any category. An unlabelled one still fails, below.
        v = verdict()
        l = dict(v, lb_ev=-0.476, lb_chance=0.4721)
        # Test-change-reason: lane 110 exact label audit,
        # 25 Dec 2026, as above. Each slip carries the exact
        # generated label for its category and legs.
        for category in ("hundred_odds", "thousand_odds",
                         "twenty_thousand_odds", "three_odds",
                         "goal_rush", "nonsenior"):
            with self.subTest(category=category):
                slips = [{"name": category, "category": category,
                          "legs": [l],
                          "notes": [lp.lottery_label(category, [l])]}]
                violations = lp.audit_shipped_legs(slips, [v])
                self.assertEqual(violations, [])
        overnight = [{"name": "Overnight", "category": "overnight",
                      "legs": [l],
                      "notes": [lp.lottery_label("overnight", [l])]}]
        self.assertEqual(lp.audit_shipped_legs(overnight, [v]), [])
        unlabelled = [dict(overnight[0], notes=[])]
        self.assertTrue(lp.audit_shipped_legs(unlabelled, [v]))


class TestBackfillRefill(unittest.TestCase):
    def test_refill_admits_negative_lb_lottery_only(self):
        # Test-change-reason: Peter 29 Dec 2026. Booking refill
        # refuses a below-floor leg on a clean slip and admits
        # it on Lottery inside its own sanity band.
        import book_slips_api as book
        cand = {"eventId": "x", "home": "A", "away": "B",
                "market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.0, "c_hat": 60.0,
                "confidence": 60.0, "implied_prob": 48.0,
                # Below the -0.218 clean floor (16 Dec 09:15 WAT).
                # Test-change-reason: proof-missing legs ship nowhere
                # (R31), so the fixture carries ev_value proof.
                "lb_ev": -0.30, "ev_value": 20.0,
                "story_pick": {"market": "1X2",
                               "outcome": "Home"},
                "story_disagrees": False, "thin_data": False,
                # Exact-leg audit and odds age (Q4/Q17): Lottery
                # admits the below-floor leg labelled, but never
                # an audit-missing or stale-odds leg.
                "odds_age_hours": 1.0,
                "goal_verifier": {"action": "KEEP",
                    "evidence_audit": {"verdict": "SUPPORTED",
                        "audited_market": "1X2",
                        "audited_specifier": "",
                        "audited_outcome": "Home",
                        "audited_odds": 2.0}},
                "kickoff_wat": "2099-01-01T00:00:00Z"}
        binder = lambda c: ({"odds": 2.0}, None, {})  # noqa: E731
        out = book.refill_slip([], [dict(cand)], binder, want_legs=1,
                               max_legs=40, category="top_5")
        self.assertEqual(len(out["legs"]), 0)
        out = book.refill_slip([], [dict(cand)], binder, want_legs=1,
                               max_legs=40, category="lottery_ticket")
        self.assertEqual(len(out["legs"]), 1)

    def test_refill_excludes_negative_lb_on_hundred_odds(self):
        import book_slips_api as book
        cand = {"eventId": "x", "home": "A", "away": "B",
                "market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.0, "c_hat": 60.0,
                "confidence": 60.0, "implied_prob": 48.0,
                "lb_ev": -0.476, "kickoff_wat": "2099-01-01T00:00:00Z"}
        binder = lambda c: ({"odds": 2.0}, None, {})  # noqa: E731
        for category in ("hundred_odds", "thousand_odds",
                         "twenty_thousand_odds", "three_odds",
                         "goal_rush", "nonsenior"):
            with self.subTest(category=category):
                out = book.refill_slip(
                    [], [dict(cand)], binder, want_legs=1,
                    max_legs=40, category=category)
                self.assertEqual(out["legs"], [])

    def test_refill_reprices_at_bound_odds(self):
        import book_slips_api as book
        cand = {"eventId": "x", "home": "A", "away": "B",
                "market": "Draw No Bet", "market_id": "11",
                "specifier": "", "outcome": "Away", "odds": 2.25,
                "c_hat": 60.0, "confidence": 60.0,
                "implied_prob": 42.0, "lb_ev": 0.10,
                # ev_value at analysed odds: the bound reprice
                # must flip it negative with lb_ev.
                "ev_value": 35.0,
                "kickoff_wat": "2099-01-01T00:00:00Z",
                "sourced_from": "family_best_line:draw_no_bet",
                # Test-change-reason: 23 Dec 2026 release gate
                # synthetic leg fence. A family best line leg
                # must carry its marker, confidence basis and
                # coherent value edge, or the refill drop names
                # that fence before bind drift is judged.
                "evaluated_not_selected": True,
                "confidence_basis": "recorded_best_line",
                "value_edge": 18.0, "raw_prob": 60.0,
                # Exact-leg audit and odds age (Q4/Q17), so the
                # drop reason is the bind drift fence itself.
                "odds_age_hours": 1.0,
                "goal_verifier": {"action": "KEEP",
                    "evidence_audit": {"verdict": "SUPPORTED",
                        "audited_market": "Draw No Bet",
                        "audited_specifier": "",
                        "audited_outcome": "Away",
                        "audited_odds": 2.25}},
                "parity": {"ok": True, "reasons": []}}
        binder = lambda c: ({"odds": 1.40}, None, {})  # noqa: E731
        out = book.refill_slip([], [dict(cand)], binder, want_legs=1,
                               max_legs=40, category="top_5")
        # Peter 24 Dec 2026: 38% drift is flagged and kept.
        self.assertEqual(len(out["legs"]), 1)
        self.assertFalse(any(d["reason"] == "bind_drift"
                             for d in out["drops"]), out["drops"])


class TestCleanLbFloor(unittest.TestCase):
    """Peter, 16 Dec 2026 09:15 WAT (superseding option 2):
    clean eligibility is push-corrected lb_ev >= -0.218, exact
    boundary admitted, ranked cleanest-first by existing keys.
    No point-EV requirement: ev_value is ranking/label only."""

    def test_within_floor_admitted_exact_boundary(self):
        self.assertTrue(lp.clean_lb_ok(
            "top_5", {"ev_value": 5.0, "lb_ev": -0.08}))
        self.assertTrue(lp.clean_lb_ok(
            "top_5", {"ev_value": 5.0, "lb_ev": -0.218}))
        self.assertTrue(lp.clean_lb_ok(
            "top_5", {"ev_value": 5.0, "lb_ev": 0.02}))

    def test_below_floor_labelled_and_excluded_from_clean(self):
        # Test-change-reason: Peter 29 Dec 2026, below minus
        # 21.8 percent routes to Lottery only.
        self.assertFalse(lp.clean_lb_ok(
            "top_5", {"ev_value": 5.0, "lb_ev": -0.219}))
        self.assertTrue(lp.clean_lb_ok(
            "lottery_ticket", {"ev_value": 5.0, "lb_ev": -0.219}))
        self.assertTrue(lp.below_clean_floor(
            {"ev_value": 5.0, "lb_ev": -0.219}))
        self.assertAlmostEqual(lp.clean_floor_penalty_pts(
            {"lb_ev": -0.219}), 0.1, places=6)
        self.assertEqual(lp.clean_floor_penalty_pts(
            {"lb_ev": -1.0}), 50.0)

    def test_point_ev_does_not_gate_clean(self):
        # Slip builder is a filler, not a second engine: a
        # point-EV-negative or missing-ev leg inside the floor
        # is clean-eligible; ev_value ranks and labels only.
        self.assertTrue(lp.clean_lb_ok(
            "top_5", {"ev_value": -5.0, "lb_ev": -0.10}))
        self.assertTrue(lp.clean_lb_ok(
            "top_5", {"ev_value": 0.0, "lb_ev": -0.218}))
        self.assertTrue(lp.clean_lb_ok("top_5", {"lb_ev": -0.05}))

    def test_missing_lb_labelled_and_excluded_from_clean(self):
        # Test-change-reason: Peter 29 Dec 2026. Missing value
        # is unproven under the floor, carries the fixed twenty
        # five point penalty and the label, and routes Lottery
        # only where the Lottery fence then judges it.
        self.assertFalse(lp.clean_lb_ok("top_5", {"ev_value": 5.0}))
        self.assertTrue(lp.below_clean_floor({"ev_value": 5.0}))
        self.assertEqual(lp.clean_floor_penalty_pts({}), 25.0)

    def test_push_correction_admits_refund_leg(self):
        # Stamped lb_ev + p_push: -0.40 + 0.20 = -0.20, inside
        # the floor even though raw lb_ev is below it.
        # Test-change-reason: 31 Dec 2026, a recorded push only
        # prices a market that can push, so the fixture carries
        # its whole-line outcome identity like a shipped leg.
        leg_push = {"market": "Handicap", "outcome": "Home (0)",
                    "odds": 1.8,
                    "lb_ev": -0.40, "p_push": 0.20,
                    "p_push_pct": 20.0, "ev_value": -2.0}
        self.assertFalse(lp.below_clean_floor(leg_push))
        # Same leg without a recorded push chance: stamped lb_ev
        # stands and the leg is below the floor.
        no_push = {k: v for k, v in leg_push.items()
                   if k not in ("p_push", "p_push_pct")}
        self.assertTrue(lp.below_clean_floor(no_push))
        # p_push_pct alone (percent units) also corrects.
        pct_only = dict(no_push, p_push_pct=20.0)
        self.assertFalse(lp.below_clean_floor(pct_only))
        # Exact corrected boundary: -0.418 + 0.20 = -0.218.
        edge = dict(leg_push, lb_ev=-0.418)
        self.assertFalse(lp.below_clean_floor(edge))

    def test_bound_odds_reprice_stamps(self):
        leg_bound = {"market": "1X2", "outcome": "Home",
                     "odds": 2.25, "c_hat": 50.0, "confidence": 50.0,
                     "implied_prob": 44.0, "ev_value": 12.5,
                     "lb_ev": -0.02}
        self.assertTrue(lp.clean_lb_ok("top_5", leg_bound))
        lp.ensure_lb_fields(leg_bound, odds=1.80)
        # Point EV reprices at the bound price: 50*1.80-100 = -10,
        # and lb_ev reprices with it below the floor.
        self.assertLess(leg_bound["ev_value"], 0)
        self.assertLess(leg_bound["lb_ev"], -0.218)
        # Test-change-reason: Peter 29 Dec 2026. Repriced below
        # the floor is labelled and excluded from clean slips;
        # bound admission still judges the analysed price, so
        # drift alone does not rebuild the fence.
        self.assertTrue(lp.below_clean_floor(leg_bound))
        self.assertFalse(lp.clean_lb_ok("top_5", leg_bound))

    def test_lottery_and_overnight_exemptions_unchanged(self):
        below_floor = {"ev_value": -5.0, "lb_ev": -0.40}
        self.assertTrue(lp.clean_lb_ok(
            "lottery_ticket", below_floor))
        # Fresh Overnight is clean; only the already-booked
        # record is exempt.
        self.assertFalse(lp.clean_lb_ok("overnight", below_floor))
        self.assertTrue(lp.clean_lb_ok(
            "overnight", dict(below_floor, early_pass_done=True)))
        base = {"market": "1X2", "outcome": "Home", "odds": 1.5,
                "confidence": 62.0, "c_hat": 62.0,
                "implied_prob": 60.0,
                "story_pick": {"market": "1X2",
                               "outcome": "Home"},
                "story_disagrees": False, "thin_data": False}
        kept, removed, label = lp.apply_clean_lb_filter(
            "lottery_ticket",
            [dict(base, eventId="x", ev_value=-5.0, lb_ev=-0.30),
             dict(base, eventId="y", ev_value=-5.0, lb_ev=-0.10),
             dict(base, eventId="z", ev_value=-5.0, lb_ev=-0.40)])
        # Inside the fence the below-clean-floor leg stays
        # labelled; below the fence floor (-0.35) it drops.
        self.assertEqual([l["eventId"] for l in kept], ["x", "y"])
        self.assertEqual([l["eventId"] for l in removed], ["z"])
        # Label counts only legs below the floor; the leg inside
        # the floor is not counted, whatever its point EV.
        self.assertIn("1 of 2", label)
        self.assertIn("cautious value margin below", label)


if __name__ == "__main__":
    unittest.main()
