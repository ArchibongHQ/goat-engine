"""Slice 2 (15 Dec board audit): backfill/themed leg parity.

Golden fixtures: Alvechurch (themed leg opposite verdict/story),
Peterborough (DNB leg, no lb/cal fields, UNVERIFIABLE, bound odds
shortened), Zaragoza (c_hat 0 backfill). Clean slips exclude
negative lb_ev; Lottery keeps them labelled.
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
    def test_alvechurch_opposite_direction_fails(self):
        l = leg()
        rec = lp.stamp_parity(l, verdict())
        self.assertFalse(rec["ok"])
        self.assertIn("direction_disagrees_verdict", rec["reasons"])
        self.assertEqual(l["parity"]["ok"], False)

    def test_peterborough_agrees_but_evidence_floor_and_fields(self):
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
        self.assertIn("evidence_floor", rec["reasons"])
        self.assertFalse(rec["ok"])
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
        return [{"eventId": "a", "market": "1X2", "outcome": "Home",
                 "odds": 1.5, "lb_ev": 0.05},
                {"eventId": "b", "market": "1X2", "outcome": "Home",
                 "odds": 1.5, "lb_ev": -0.20},
                {"eventId": "c", "market": "1X2", "outcome": "Home",
                 "odds": 1.5}]  # missing lb_ev: not clean

    def test_clean_excludes_negative_and_missing(self):
        kept, removed, label = lp.apply_clean_lb_filter(
            "top_5", self._legs())
        self.assertEqual([l["eventId"] for l in kept], ["a"])
        self.assertEqual(len(removed), 2)
        self.assertIsNone(label)

    def test_lottery_keeps_labelled(self):
        kept, removed, label = lp.apply_clean_lb_filter(
            "lottery_ticket", self._legs())
        self.assertEqual(len(kept), 3)
        self.assertEqual(removed, [])
        self.assertIn("negative lb_ev", label)
        self.assertIn("Lottery", label)

    # Peter, 15 Dec 2026: negative lb_ev is excluded from every
    # clean slip; only the Lottery keeps it, labelled. The
    # already-booked Overnight record is the one other exception,
    # labelled, because its legs cannot be unbooked. Regression:
    # a Tre Fiori leg at lb_ev -0.476 shipped label-only on the
    # hundred/thousand slips in the final-1710 pre-booking slips.
    FORMER_LABEL_ONLY = ("hundred_odds", "thousand_odds",
                         "twenty_thousand_odds", "three_odds",
                         "goal_rush", "nonsenior")

    def test_former_label_only_categories_are_clean(self):
        for category in self.FORMER_LABEL_ONLY:
            with self.subTest(category=category):
                kept, removed, label = lp.apply_clean_lb_filter(
                    category, self._legs())
                self.assertEqual([l["eventId"] for l in kept], ["a"])
                self.assertEqual(len(removed), 2)
                self.assertIsNone(label)
                self.assertFalse(lp.clean_lb_ok(
                    category, {"lb_ev": -0.476}))
                self.assertFalse(lp.clean_lb_ok(category, {}))
                self.assertTrue(lp.clean_lb_ok(
                    category, {"lb_ev": 0.0}))

    def test_overnight_record_keeps_labelled(self):
        kept, removed, label = lp.apply_clean_lb_filter(
            "overnight", self._legs())
        self.assertEqual(len(kept), 3)
        self.assertEqual(removed, [])
        self.assertIn("negative lb_ev", label)

    def test_unknown_category_is_clean_not_label_only(self):
        kept, removed, label = lp.apply_clean_lb_filter(
            "some_future_slip", self._legs())
        self.assertEqual([l["eventId"] for l in kept], ["a"])
        self.assertEqual(len(removed), 2)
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
        self.assertEqual(lp.CLEAN_CATEGORIES
                         | lp.LABEL_ONLY_CATEGORIES, approved)

    def test_slip_gate_enforces_clean_on_former_label_only(self):
        for category in self.FORMER_LABEL_ONLY:
            with self.subTest(category=category):
                legs = self._legs()
                if category in ("three_odds", "goal_rush"):
                    # Tier 1 definition legs: Over 1.5 only.
                    legs = [dict(l, market="Over/Under",
                                 outcome="Over 1.5") for l in legs]
                kept, removed, rec = \
                    slip_gate.enforce_post_backfill(
                        category, legs, 3, {})
                self.assertEqual(
                    [l["eventId"] for l, _s in kept], ["a"])
                self.assertTrue(any(r == "negative_lb_ev"
                                    for _l, r in removed))

    def test_slip_gate_enforces_clean_and_labels_lottery(self):
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "top_5", self._legs(), 3, {})
        self.assertEqual([l["eventId"] for l, _s in kept], ["a"])
        self.assertTrue(any(r == "negative_lb_ev"
                            for _l, r in removed))
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "lottery_ticket", self._legs(), 3, {})
        self.assertEqual(len(kept), 3)
        self.assertIn("negative lb_ev", rec.get("lottery_label") or "")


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
        l = dict(v, lb_ev=-0.1)
        clean = [{"name": "Top 5", "category": "top_5", "legs": [l]}]
        self.assertTrue(lp.audit_shipped_legs(clean, [v]))
        lot = [{"name": "Lottery ticket", "category": "lottery_ticket",
                "legs": [l],
                "notes": ["Lottery ticket: 1 leg(s) negative lb_ev, "
                          "labelled, no edge claimed"]}]
        self.assertEqual(lp.audit_shipped_legs(lot, [v]), [])

    def test_shipped_negative_lb_fails_even_labelled_off_lottery(self):
        # A face label does not make a clean slip clean: the
        # final-1710 hundred/thousand slips carried the label and
        # the negative leg. Only Lottery and the already-booked
        # Overnight record may ship it, and only labelled.
        v = verdict()
        l = dict(v, lb_ev=-0.476, lb_chance=0.4721)
        note = ["%s: 1 of 1 leg(s) negative lb_ev (or lb_ev "
                "missing), labelled, no edge claimed"]
        for category in ("hundred_odds", "thousand_odds",
                         "twenty_thousand_odds", "three_odds",
                         "goal_rush", "nonsenior"):
            with self.subTest(category=category):
                slips = [{"name": category, "category": category,
                          "legs": [l],
                          "notes": [note[0] % category]}]
                violations = lp.audit_shipped_legs(slips, [v])
                self.assertTrue(
                    any("clean slip" in x for x in violations),
                    violations)
        overnight = [{"name": "Overnight", "category": "overnight",
                      "legs": [l],
                      "notes": [note[0] % "overnight"]}]
        self.assertEqual(lp.audit_shipped_legs(overnight, [v]), [])
        unlabelled = [dict(overnight[0], notes=[])]
        self.assertTrue(lp.audit_shipped_legs(unlabelled, [v]))


class TestBackfillRefill(unittest.TestCase):
    def test_refill_excludes_negative_lb_clean_allows_lottery(self):
        import book_slips_api as book
        cand = {"eventId": "x", "home": "A", "away": "B",
                "market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.0, "c_hat": 60.0,
                "confidence": 60.0, "implied_prob": 48.0,
                "lb_ev": -0.05, "kickoff_wat": "2099-01-01T00:00:00Z"}
        binder = lambda c: ({"odds": 2.0}, None, {})  # noqa: E731
        out = book.refill_slip([], [dict(cand)], binder, want_legs=1,
                               max_legs=40, category="top_5")
        self.assertEqual(out["legs"], [])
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
                "kickoff_wat": "2099-01-01T00:00:00Z",
                "sourced_from": "family_best_line:draw_no_bet",
                "parity": {"ok": True, "reasons": []}}
        binder = lambda c: ({"odds": 1.40}, None, {})  # noqa: E731
        out = book.refill_slip([], [dict(cand)], binder, want_legs=1,
                               max_legs=40, category="top_5")
        # bound 1.40 reprices lb_ev negative: clean slip drops it
        self.assertEqual(out["legs"], [])
        self.assertTrue(any(d["reason"] == "negative_lb_ev_bound"
                            for d in out["drops"]), out["drops"])


if __name__ == "__main__":
    unittest.main()
