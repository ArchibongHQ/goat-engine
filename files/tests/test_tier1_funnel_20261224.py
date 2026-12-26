"""Tier 1 3-odds funnel fixes, 24 Dec 2026.

Three faults emptied 3 odds on 24 Dec 2026 although lawful legs
existed. First, the Over 2.5 price came from parsing reason prose,
so a fixture whose reason never mentioned that line read as above
the 2.10 cap. Second, story-weak and M1 labels fenced legs out of
the Tier 1 pool although the governing spec makes story agreement
a tie-break and the directive register makes labels rank, never
fence. Third, attack rating never read enrichment goals scored per
match, so it sat at 1.0 and combined expected goals at the league
prior for every fixture. The 2.10 cap itself is unchanged.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import slip_builder as sb  # noqa: E402
import three_odds_optimizer as opt  # noqa: E402
import tier1_ratings as tr  # noqa: E402

BUILD = {"rollover_guard": True, "band_cap": 2.10,
         "admit_band_c": True, "target": 3.0, "ceiling": 4.0,
         "cap": 5, "joint_floor": 0.25, "product_floor": 3.0,
         "fifth_key": "p_model_pct", "fifth_min": 70.0,
         "optimizer": {"min_legs": 2, "search_pool": 24}}


def event(eid="e1", over15=1.20, over25=1.66):
    outcomes = {"Over 1.5": over15, "Under 1.5": 4.20}
    if over25 is not None:
        outcomes["Over 2.5"] = over25
        outcomes["Under 2.5"] = 2.10
    return {"eventId": eid, "home": "Home " + eid,
            "away": "Away " + eid, "league": "Premier League",
            "odds": {"markets": [
                {"id": "18", "name": "Over/Under",
                 "outcomes": outcomes}]}}


def verdict(eid="e1", reason=None, audit="SUPPORTED", **over):
    # The default reason never mentions the Over 2.5 line. That is
    # the 24 Dec shape: the story picked another market, so the
    # totals reason named a different line.
    if reason is None:
        reason = ("Over 1.5 @1.20 P 76.9% imp 80.0% "
                  "lambda_total 2.77 (book-implied 2.77)")
    out = {"eventId": eid, "home": "Home " + eid,
           "away": "Away " + eid, "league": "Premier League",
           "level": "senior",
           "kickoff_wat": "2027-12-12T21:00:00+01:00",
           "verdict": "SELECTION", "market": "Over/Under",
           "outcome": "Over 1.5", "specifier": "total=1.5",
           "market_id": "18", "market_family": "totals",
           "odds": 1.20, "thin_data": False,
           "story_disagrees": False, "story_data_100": 80,
           "goal_verifier": {"action": "KEEP", "trigger": "NONE",
                             "evidence_audit": {"verdict": audit}},
           "evaluated_families": {"totals": {"reason": reason}}}
    out.update(over)
    return out


class TestOver25PacketPrice(unittest.TestCase):
    def test_packet_price_inside_cap_enters_pool(self):
        # Reason text never mentions Over 2.5, packet price 1.66 is
        # inside the cap. Before the fix this read as band C above
        # cap and the leg was excluded.
        r = tr.rate_fixture(event(over25=1.66), verdict(), None, None)
        self.assertEqual(r["over25_odds"], 1.66)
        self.assertEqual(r["over25_odds_source"], "odds_packet")
        self.assertEqual(r["market_band"], "B")
        ok, why = sb._tier1_gates(r, BUILD, False, False, None, None)
        self.assertTrue(ok, why)

    def test_packet_price_above_former_cap_admitted(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. The Tier 1 cap of 2.10 is gone. A
        # band C fixture at 2.45 is admitted and ranked.
        r = tr.rate_fixture(event(over25=2.45), verdict(), None, None)
        self.assertEqual(r["over25_odds"], 2.45)
        self.assertEqual(r["market_band"], "C")
        ok, why = sb._tier1_gates(r, BUILD, False, False, None, None)
        self.assertTrue(ok, why)

    def test_missing_packet_price_is_unpriced_not_above_cap(self):
        # Test-change-reason: decision A2, 25 Dec 2026. A missing
        # Over 2.5 price labels and penalty-ranks the Over 1.5
        # leg and prints band unknown. It never fences the leg
        # out for the missing price alone.
        r = tr.rate_fixture(event(over25=None), verdict(), None, None)
        r["tier1_labels"] = []
        r["tier1_penalty_pts"] = 0.0
        self.assertIsNone(r["over25_odds"])
        self.assertEqual(r["over25_odds_source"], "unpriced")
        self.assertIsNone(r["market_band"])
        ok, why = sb._tier1_gates(r, BUILD, False, False, None, None)
        self.assertTrue(ok, why)
        self.assertTrue(r["band_unknown"])
        self.assertEqual(r["market_band_label"], "band unknown")
        self.assertIn("over25_unpriced_band_unknown",
                      r["tier1_labels"])
        self.assertEqual(r["tier1_penalty_pts"], 25.0)
        # A second gate pass never double-charges the penalty.
        ok, why = sb._tier1_gates(r, BUILD, False, False, None, None)
        self.assertTrue(ok, why)
        self.assertEqual(r["tier1_penalty_pts"], 25.0)
        self.assertEqual(
            r["tier1_labels"].count(
                "over25_unpriced_band_unknown"), 1)

    def test_unpriced_leg_enters_pool_below_clean_leg(self):
        rated, ranked, reasons, notes, _ = \
            sb._tier1_rate_board(
                [verdict("unpriced"), verdict("clean")],
                [event("unpriced", over15=1.10, over25=None),
                 event("clean", over15=1.35, over25=1.90)],
                {}, None, None, BUILD)
        self.assertEqual([r["eventId"] for r in ranked],
                         ["clean", "unpriced"], (reasons, notes))
        self.assertNotIn("over25_unpriced", reasons)
        leg = [r for r in ranked
               if r["eventId"] == "unpriced"][0]
        self.assertTrue(leg["band_unknown"])
        self.assertTrue(any(
            "over25_unpriced_band_unknown" in n for n in notes),
            notes)

    def test_band_unknown_prints_on_synthetic_leg(self):
        r = tr.rate_fixture(event(over25=None), verdict(), None, None)
        r["tier1_labels"] = []
        r["tier1_penalty_pts"] = 0.0
        ok, why = sb._tier1_gates(r, BUILD, False, False, None, None)
        self.assertTrue(ok, why)
        leg = sb._tier1_synthetic_leg(verdict(), r)
        self.assertEqual(leg["outcome"], "Over 1.5")
        self.assertTrue(leg["band_unknown"])
        self.assertEqual(leg["market_band_label"], "band unknown")
        self.assertIn("over25_unpriced_band_unknown",
                      leg["tier1_labels"])
        self.assertTrue(
            leg["score_breakdown"]["band_unknown"])
        self.assertEqual(
            leg["score_breakdown"]["market_band_label"],
            "band unknown")

    def test_priced_leg_carries_no_band_unknown_label(self):
        r = tr.rate_fixture(event(over25=1.66), verdict(), None, None)
        r["tier1_labels"] = []
        r["tier1_penalty_pts"] = 0.0
        ok, why = sb._tier1_gates(r, BUILD, False, False, None, None)
        self.assertTrue(ok, why)
        self.assertFalse(r.get("band_unknown"))
        self.assertEqual(r["tier1_labels"], [])
        self.assertEqual(r["tier1_penalty_pts"], 0.0)

    def test_unpriced_never_rescues_other_fences(self):
        # Thin data and an unpriced Over 1.5 leg still fence.
        # Only the missing Over 2.5 price stopped fencing.
        r = tr.rate_fixture(event(over25=None), verdict(), None, None)
        ok, why = sb._tier1_gates(r, BUILD, True, False, None, None)
        self.assertFalse(ok)
        self.assertEqual(why, "thin_data")
        r2 = tr.rate_fixture(event(over25=None), verdict(), None, None)
        r2["ft_over15_odds"] = None
        ok, why = sb._tier1_gates(r2, BUILD, False, False, None, None)
        self.assertFalse(ok)
        self.assertEqual(why, "over15_unpriced")

    def test_reason_text_is_labelled_fallback_only(self):
        reason = ("Over 2.5 @1.66 P 55.0% imp 57.0% "
                  "Over 1.5 @1.20 P 76.9% imp 80.0%")
        r = tr.rate_fixture(event(over25=None),
                            verdict(reason=reason), None, None)
        self.assertEqual(r["over25_odds"], 1.66)
        self.assertEqual(r["over25_odds_source"],
                         "reason_text_fallback")
        self.assertEqual(r["market_band"], "B")
        # A packet price wins over a different reason price.
        r2 = tr.rate_fixture(event(over25=1.98),
                             verdict(reason=reason), None, None)
        self.assertEqual(r2["over25_odds"], 1.98)
        self.assertEqual(r2["over25_odds_source"], "odds_packet")


class TestAttackFromEnrichment(unittest.TestCase):
    def test_goals_scored_wired_with_defence_shrinkage(self):
        enrichment = {"enrichment": {
            "attacking": {
                "home": {"goals_scored_per_match": {"value": 2.60}},
                "away": {"goals_scored_per_match": {"value": 0.65}}},
            "defensive": {
                "home": {"goals_conceded_per_match": {"value": 1.30}},
                "away": {"goals_conceded_per_match": {"value": 1.30}}}}}
        r = tr.rate_fixture(event(), verdict(), enrichment, None)
        self.assertEqual(r["attack_home_source"],
                         "goals_scored_enrichment")
        self.assertEqual(r["attack_away_source"],
                         "goals_scored_enrichment")
        # Raw home attack 2.60 / 1.30 = 2.0, shrunk at assumed
        # n=3, k=6 toward 1.0: (3 x 2.0 + 6 x 1.0) / 9 = 1.33.
        self.assertAlmostEqual(r["attack_home"], 1.33, places=2)
        self.assertLess(r["attack_away"], 1.0)
        self.assertNotEqual(r["lam_total"], 2.60)


class TestTier1PoolFenceNarrowed(unittest.TestCase):
    def _board(self, verdicts, events):
        return sb._tier1_rate_board(
            verdicts, events, {}, None, None, BUILD)

    def test_story_weak_weakly_supported_admitted_with_label(self):
        v = verdict("weak", audit="WEAKLY_SUPPORTED",
                    story_disagrees=True, story_data_100=45)
        rated, ranked, reasons, notes, _ = self._board(
            [v], [event("weak")])
        self.assertEqual([r["eventId"] for r in ranked], ["weak"],
                         (reasons, notes))
        self.assertIn("story_weak_disagreement",
                      ranked[0]["tier1_labels"])
        self.assertIn("audit_weakly_supported",
                      ranked[0]["tier1_labels"])
        self.assertGreater(ranked[0]["tier1_penalty_pts"], 0)
        self.assertTrue(any("story_weak_disagreement" in n
                            for n in notes), notes)
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation and slip simplification: judgement
        # labels penalty-rank on every clean slip, never fence.
        # The final fence admits it on Tier 1 and on another
        # clean slip, labelled.
        self.assertTrue(
            sb.slip_admission(v, None, "three_odds")[0])
        self.assertTrue(
            sb.slip_admission(v, None, "three_odds_enhanced")[0])
        self.assertTrue(
            sb.slip_admission(v, None, "banker_treble")[0])
        self.assertIn("story_weak_disagreement",
                      sb.slip_ranking_labels(v, None,
                                             "banker_treble"))

    def test_m1_admitted_to_tier1_with_label(self):
        v = verdict("m1")
        v["goal_verifier"]["trigger"] = "M1"
        rated, ranked, reasons, notes, _ = self._board(
            [v], [event("m1")])
        self.assertEqual([r["eventId"] for r in ranked], ["m1"],
                         (reasons, notes))
        self.assertIn("m1_hard_trigger", ranked[0]["tier1_labels"])
        self.assertTrue(sb.slip_admission(v, None, "three_odds")[0])
        # Test-change-reason: same discard authorisation as
        # above; M1 labels and penalty-ranks, never fences.
        self.assertTrue(
            sb.slip_admission(v, None, "banker_treble")[0])
        self.assertIn("m1_hard_trigger",
                      sb.slip_ranking_labels(v, None,
                                             "banker_treble"))

    def test_not_supported_and_thin_still_blocked(self):
        bad = verdict("bad", audit="NOT_SUPPORTED")
        thin = verdict("thin", thin_data=True)
        rated, ranked, reasons, notes, _ = self._board(
            [bad, thin], [event("bad"), event("thin")])
        self.assertEqual(ranked, [])
        self.assertEqual(reasons.get("audit_blocked"), 1, reasons)
        self.assertEqual(reasons.get("thin_data"), 1, reasons)
        self.assertFalse(
            sb.slip_admission(bad, None, "three_odds")[0])

    def test_labelled_leg_penalty_ranks_below_clean(self):
        clean = verdict("clean")
        weak = verdict("weak", audit="WEAKLY_SUPPORTED",
                       story_disagrees=True, story_data_100=45)
        # The labelled fixture is priced shorter, so its c_hat is
        # higher. Penalty ranking still puts the clean leg first.
        rated, ranked, reasons, notes, _ = self._board(
            [weak, clean],
            [event("weak", over15=1.10, over25=1.40),
             event("clean", over15=1.35, over25=1.90)])
        self.assertEqual([r["eventId"] for r in ranked],
                         ["clean", "weak"], (reasons, notes))

    def test_combined_xg_league_prior_disclosed(self):
        rated, ranked, reasons, notes, _ = self._board(
            [verdict("a")], [event("a")])
        self.assertTrue(
            any("combined expected goals" in n
                and "league prior" in n
                and "every rated fixture" in n for n in notes),
            notes)


class TestOptimizerLabelsRank(unittest.TestCase):
    def _leg(self, eid, audit=None, **extra):
        row = {"eventId": eid, "ft_over15_odds": 1.45,
               "c_hat": 72.0, "p_model_pct": 72.0,
               "p_market_pct": 66.0, "kickoff_wat": "20:00"}
        if audit:
            row["goal_verifier"] = {
                "evidence_audit": {"verdict": audit}}
        row.update(extra)
        return row

    def test_unverifiable_admitted_not_supported_blocked(self):
        cfg = dict(opt.DEFAULTS)
        self.assertIsNone(opt.leg_reject_reason(
            self._leg("u", audit="UNVERIFIABLE"), cfg))
        self.assertIsNone(opt.leg_reject_reason(
            self._leg("w", audit="WEAKLY_SUPPORTED",
                      tier1_labels=["story_weak_disagreement",
                                    "audit_weakly_supported"],
                      tier1_penalty_pts=50.0), cfg))
        self.assertEqual(
            opt.leg_reject_reason(
                self._leg("n", audit="NOT_SUPPORTED"), cfg),
            "audit_blocked")

    def test_unverifiable_penalty_ranks_in_score(self):
        cfg = dict(opt.DEFAULTS)
        clean = opt._leg_score(self._leg("c", audit="SUPPORTED"),
                               cfg, set(), None, None)[0]
        unver = opt._leg_score(
            self._leg("u", audit="UNVERIFIABLE"), cfg, set(),
            None, None)[0]
        self.assertLess(unver, clean)

    def test_unverifiable_leg_can_complete_band(self):
        pool = [self._leg("a", audit="SUPPORTED"),
                self._leg("b", audit="SUPPORTED"),
                self._leg("u", audit="UNVERIFIABLE")]
        result = opt.optimize(pool, BUILD)
        self.assertTrue(result["book"], result)
        self.assertIn("u", {row["eventId"]
                            for row in result["legs"]})


if __name__ == "__main__":
    unittest.main()
