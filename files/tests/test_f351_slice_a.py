"""F-351 slice A regression tests (C-plus board audit, 12 Dec 2026).

Bug-first: whole-line AH EV double-counted the push, push-market
confidence overstated the hit rate, two definitions of story-aligned,
halves probabilities unshrunk toward implied, stale rationale,
raw-edge quarantine under-firing, and a U19/Juvenil fixture levelled
Senior. Labels rank, never block (C-plus stands).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import coherence_gate
import data_honesty
import goat_scoring
import story_gate


def sel(**kw):
    v = {"verdict": "SELECTION", "home": "Home FC", "away": "Away FC",
         "eventId": "sr:match:1", "league": "Premier League",
         "market": "Handicap", "outcome": "Away (+1.0)",
         "market_family": "asian_handicap", "odds": 2.0,
         "raw_prob": 47.7, "implied_prob": 46.5, "confidence": 47.7,
         "value_edge": 1.2, "raw_edge": 1.2, "p_push": 0.215,
         "level": "Senior", "thin_data": False,
         "score_breakdown": {"data": 65, "news": 40, "edge": 50,
                             "confidence": 47.7, "lowvar": 50},
         "story_data_100": 65, "story_thin_data": False,
         "story_pick": {"market": "Handicap", "outcome": "Away (+2.0)",
                        "family": "asian_handicap"},
         "odds_retrieved_at": "2026-12-12T00:40:00+00:00",
         "rationale": "THIN DATA: old market Over 2.5, retrieved 5 Dec 2026.",
         "decision_reason": "fall-through at 99.0% confidence, value +99.0"}
    v.update(kw)
    return v


# Audit appendix: the 14 whole-line AH picks (raw, push, odds, implied,
# stored EV, corrected EV). raw_prob = P(win) + 0.5*P(push).
AH14 = [
    (47.7, 21.5, 2.0, 46.5, 16.9, -4.6),
    (62.2, 21.1, 1.49, 62.7, 13.8, -1.9),
    (46.1, 25.6, 2.1, 44.6, 22.4, -4.5),
    (71.2, 17.3, 1.3, 71.9, 9.9, -1.4),
    (50.7, 21.1, 1.93, 48.4, 19.0, -1.4),
    (42.4, 24.4, 2.3, 40.9, 21.9, -6.1),
    (61.7, 24.1, 1.55, 60.8, 19.7, 1.1),
    (48.9, 24.3, 1.95, 48.8, 19.7, -4.0),
    (61.6, 23.6, 1.47, 64.7, 14.2, -3.2),
    (66.0, 23.0, 1.34, 71.1, 11.4, -4.0),
    (47.8, 26.8, 2.0, 47.2, 22.4, -4.4),
    (45.9, 20.9, 2.15, 44.4, 19.6, -2.9),
    (40.7, 24.4, 2.5, 38.1, 24.4, -4.4),
    (45.1, 26.4, 2.15, 43.4, 23.3, -5.0),
]


class TestWholeLineAhEv(unittest.TestCase):
    def test_14_audit_picks_corrected_ev(self):
        flips = 0
        for raw, push, odds, implied, stored, corrected in AH14:
            v = sel(raw_prob=raw, confidence=raw, implied_prob=implied,
                    odds=odds, p_push=push / 100.0)
            coherence_gate.normalise(v)
            # Phase 0 slice 1: EV prices c_hat (win less band
            # discount), so it sits at or below the raw corrected EV.
            self.assertAlmostEqual(
                v["ev_value"], v["c_hat"] * odds + push - 100.0,
                delta=0.35, msg=(raw, push, odds))
            self.assertLessEqual(v["ev_value"], corrected + 0.35)
            self.assertNotAlmostEqual(v["ev_value"], stored, delta=1.0)
            # headline confidence is the true (unconditional) win prob
            # calibrated headline: true win prob less any band discount
            self.assertLessEqual(v["confidence"], raw - 0.5 * push + 0.15)
            self.assertAlmostEqual(v["confidence"], raw - 0.5 * push,
                                   delta=1.0)
            self.assertAlmostEqual(v["p_win"] * 100, raw - 0.5 * push,
                                   delta=0.6)
            self.assertAlmostEqual(v["p_push"] * 100, push, delta=0.11)
            self.assertAlmostEqual(v["p_push_pct"], push, delta=0.11)
            self.assertAlmostEqual(
                v["p_win"] * 100 + v["p_push_pct"] + v["p_lose"] * 100,
                100.0, delta=0.3)
            if stored > 0 > corrected:
                flips += 1
                self.assertIn("negative_ev",
                              board_gate.selection_violations(v))
        self.assertEqual(flips, 13)

    def test_st_gallen_exact(self):
        v = sel()
        coherence_gate.normalise(v)
        self.assertAlmostEqual(v["ev_value"], -4.6, delta=0.15)
        self.assertAlmostEqual(v["confidence"], 37.0, delta=0.15)

    def test_goat_scoring_ah_ev_unconditional(self):
        # win 37%, push 21.5%, odds 2.0 -> EV -4.5 pts, discount 0
        ev = goat_scoring.calibrated_ev_edge(
            0.37, 2.0, 0.0, p_push=0.215, kind="ah")
        self.assertAlmostEqual(ev, -4.5, delta=0.15)
        scored = goat_scoring.score_from_raw(
            47.75, 46.5, 65, 40,
            ev={"p_win": 0.37, "book_odds": 2.0, "p_push": 0.215,
                "kind": "ah"})
        self.assertAlmostEqual(scored["raw_edge"], -4.5, delta=0.6)

    def test_board_gate_candidate_ev_corrected(self):
        v = sel()
        cand = {"cands": [
            {"market": "Handicap", "outcome": "Away (+1.0)",
             "family": "asian_handicap", "odds": 2.0, "confidence": 47.7,
             "raw_prob": 47.7, "imp": 46.5, "edge": 1.2,
             "value_edge": 1.2, "p_push": 0.215, "story_aligned": True},
            {"market": "Over/Under", "outcome": "Over 1.5",
             "family": "totals", "odds": 1.5, "confidence": 65.0,
             "raw_prob": 65.0, "imp": 62.0, "edge": 3.0,
             "value_edge": 3.0, "story_aligned": True}]}
        best = board_gate.best_aligned_candidate(v, cand)
        # corrected AH EV is -4.6, totals EV is -2.5: totals ranks first
        self.assertEqual(best["market"], "Over/Under")
        ranked = board_gate.fallthrough_candidates(
            sel(market="BTTS", outcome="Yes"), cand)
        ah = [c for c in ranked if c["family"] == "asian_handicap"][0]
        self.assertAlmostEqual(ah["ev_value"], -4.6, delta=0.35)


class TestPushConfidenceSplit(unittest.TestCase):
    def test_dnb_headline_is_unconditional_win(self):
        # conditional 93.6% = win 83.9% + push 10.3% (draw), lose 5.8%
        v = sel(market="Draw No Bet", outcome="Home",
                market_family="draw_no_bet", raw_prob=93.6,
                confidence=93.6, implied_prob=88.0, odds=1.05,
                p_win=0.839, p_draw=0.103, p_push=None,
                story_pick={"market": "Draw No Bet", "outcome": "Home",
                            "family": "draw_no_bet"})
        coherence_gate.normalise(v)
        self.assertAlmostEqual(v["confidence"], 83.9, delta=0.6)
        self.assertAlmostEqual(v["p_win"] * 100, 83.9, delta=0.6)
        self.assertAlmostEqual(v["p_push_pct"], 10.3, delta=0.6)
        self.assertAlmostEqual(v["p_lose"] * 100, 5.8, delta=0.6)
        # EV = win*odds + push - 100
        self.assertAlmostEqual(v["ev_value"],
                               83.9 * 1.05 + 10.3 - 100, delta=0.8)

    def test_report_prints_win_push_lose(self):
        import build_report
        v = sel()
        coherence_gate.normalise(v)
        text = build_report.push_split_text(v)
        self.assertIn("win 37.0%", text)
        self.assertIn("push 21.5%", text)
        self.assertIn("lose", text)


class TestSingleAlignedDefinition(unittest.TestCase):
    def _v(self, **kw):
        base = dict(market="Handicap", outcome="Away (+1.0)",
                    story_pick={"market": "Handicap",
                                "outcome": "Away (+2.0)",
                                "family": "asian_handicap"})
        base.update(kw)
        return sel(**base)

    def test_family_only_is_unaligned_and_labelled(self):
        v = self._v()  # same family/side, different line, no fallthrough
        self.assertFalse(story_gate.is_aligned(v))
        self.assertIn("story_unaligned", story_gate.violations(v))
        rates = story_gate.board_rates([v])
        self.assertEqual(rates["story_aligned"], 0)

    def test_opposite_side_fallthrough_is_unaligned(self):
        v = self._v(outcome="Home (0)",
                    story_fallthrough=[{"market": "Handicap",
                                        "outcome": "Home (0)",
                                        "chosen": True, "matched": True}])
        self.assertFalse(story_gate.is_aligned(v))
        self.assertIn("story_unaligned", story_gate.violations(v))
        self.assertFalse(data_honesty.story_aligned_fallthrough(v))

    def test_same_side_chosen_fallthrough_is_aligned(self):
        v = self._v(story_fallthrough=[{"market": "Handicap",
                                        "outcome": "Away (+1.0)",
                                        "chosen": True, "matched": True}])
        self.assertTrue(story_gate.is_aligned(v))
        self.assertNotIn("story_unaligned", story_gate.violations(v))
        self.assertTrue(data_honesty.story_aligned_fallthrough(v))
        self.assertEqual(story_gate.board_rates([v])["story_aligned"], 1)

    def test_exact_is_aligned_and_flag_truthful(self):
        v = self._v(outcome="Away (+2.0)", story_disagrees=True,
                    story_aligned_fallthrough=True)
        board_gate.apply_board_gate([v])
        self.assertTrue(v["story_exact_match"])
        self.assertFalse(v["story_disagrees"])
        self.assertNotIn("story_unaligned", v["gate_labels"])

    def test_family_only_gets_penalty_label_on_board(self):
        v = self._v()
        board_gate.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")  # C-plus: never blocks
        self.assertIn("story_unaligned", v["gate_labels"])
        self.assertTrue(v["story_disagrees"])
        self.assertFalse(v["story_aligned_fallthrough"])
        self.assertGreaterEqual(v["ranking_penalty_pts"], 25.0)


class TestHalvesShrinkAndQuarantine(unittest.TestCase):
    def test_lecce_both_halves_shrunk_toward_implied(self):
        v = sel(market="Both Halves Under X.5", outcome="No",
                market_family="both_halves", raw_prob=89.3,
                confidence=89.3, implied_prob=63.6, odds=1.49,
                p_push=0.0,
                story_pick={"market": "Both Halves Under X.5",
                            "outcome": "No", "family": "both_halves"})
        coherence_gate.normalise(v)
        # materially down from 89.3 toward 63.6, still above implied
        self.assertLess(v["raw_prob"], 76.0)
        self.assertGreater(v["raw_prob"], 63.6)
        self.assertEqual(v["raw_prob_unshrunk"], 89.3)
        # claimed (unshrunk) edge > 10 still quarantines by label
        self.assertIn("raw_edge_quarantine",
                      board_gate.selection_violations(v))
        # idempotent: a second normalise does not shrink again
        first = v["raw_prob"]
        coherence_gate.normalise(v)
        self.assertEqual(v["raw_prob"], first)

    def test_halves_family_shrunk_too(self):
        v = sel(market="2nd Half - Double Chance", outcome="Home or Draw",
                market_family="halves", raw_prob=82.0, confidence=82.0,
                implied_prob=70.5, odds=1.32, p_push=0.0,
                story_pick={"market": "2nd Half - Double Chance",
                            "outcome": "Home or Draw", "family": "halves"})
        coherence_gate.normalise(v)
        self.assertLess(v["raw_prob"], 82.0)
        self.assertGreater(v["raw_prob"], 70.5)

    def test_raw_edge_quarantine_fires_above_10(self):
        for edge in (10.1, 13.0, 25.7):
            v = sel(market="Over/Under", outcome="Over 2.5",
                    market_family="totals", raw_prob=60.0 + edge,
                    confidence=60.0 + edge, implied_prob=60.0,
                    raw_edge=edge, value_edge=edge, p_push=0.0,
                    story_pick={"market": "Over/Under",
                                "outcome": "Over 2.5", "family": "totals"})
            coherence_gate.normalise(v)
            self.assertIn("raw_edge_quarantine",
                          board_gate.selection_violations(v), edge)
        v = sel(market="Over/Under", outcome="Over 2.5",
                market_family="totals", raw_prob=70.0, confidence=70.0,
                implied_prob=60.0, raw_edge=10.0, value_edge=10.0,
                p_push=0.0,
                story_pick={"market": "Over/Under", "outcome": "Over 2.5",
                            "family": "totals"})
        coherence_gate.normalise(v)
        self.assertNotIn("raw_edge_quarantine",
                         board_gate.selection_violations(v))


class TestRationaleRegeneration(unittest.TestCase):
    def test_assigned_market_current_date_thin_iff_flag(self):
        v = sel()
        board_gate.apply_board_gate([v])
        rat = v["rationale"]
        self.assertIn("Handicap", rat)
        self.assertIn("Away (+1.0)", rat)
        self.assertIn("12 Dec 2026", rat)
        self.assertNotIn("THIN DATA", rat)
        self.assertNotIn("5 Dec", rat)
        self.assertNotIn("Over 2.5", rat)
        # decision_reason numbers are the final fields
        self.assertIn("%.1f%%" % v["confidence"], v["decision_reason"])
        self.assertNotIn("99.0", v["decision_reason"])

    def test_thin_flag_prints_thin_wording(self):
        v = sel(thin_data=True, story_thin_data=True,
                story_data_100=30)
        board_gate.apply_board_gate([v])
        self.assertIn("THIN DATA", v["rationale"])

    def test_non_verdict_family_leg_own_labels_and_rationale(self):
        import slip_builder
        v = sel(gate_labels=["negative_ev", "data_thin"],
                ranking_penalty_pts=50.0,
                rationale="verdict rationale for Handicap Away (+1.0)")
        line = {"market": "Corners - Over/Under", "outcome": "Over 9.5",
                "specifier": "total=9.5", "market_id": "99", "odds": 1.47,
                "raw_prob": 54.2, "confidence": 54.2, "value_edge": -14.8,
                "raw_edge": -14.8, "implied_prob": 69.0}
        leg = slip_builder._family_synthetic_leg(v, "corners", line)
        self.assertNotIn("verdict rationale", leg["rationale"])
        self.assertIn("Corners", leg["rationale"])
        self.assertIn("Over 9.5", leg["rationale"])
        # leg-level labels: negative value/raw/EV computed for this leg,
        # not the verdict's inherited pair
        self.assertIn("negative_value_edge", leg["gate_labels"])
        self.assertIn("negative_ev", leg["gate_labels"])
        self.assertNotIn("data_thin", leg["gate_labels"])
        # Test-change-reason: Peter discarded the clean floor
        # fence on 24 Dec 2026 at 11:22 WAT. This leg carries
        # the below_clean_floor label, but that label adds no
        # flat twenty five points. Its penalty is proportional:
        # lb_ev -0.3051 sits 8.71 points below the former
        # -0.218 floor, and penalty_pts adds those 8.71 points
        # on top of the flat label penalty.
        self.assertIn("below_clean_floor", leg["gate_labels"])
        self.assertAlmostEqual(leg["lb_ev"], -0.3051, places=4)
        self.assertEqual(leg["ranking_penalty_pts"],
                         25.0 * (len(leg["gate_labels"]) - 1))
        self.assertAlmostEqual(
            slip_builder.penalty_pts(leg),
            leg["ranking_penalty_pts"] + 8.71, places=4)

    def test_tier1_leg_own_labels_and_rationale(self):
        import slip_builder
        v = sel(gate_labels=["negative_ev", "data_thin"],
                ranking_penalty_pts=50.0,
                rationale="verdict rationale")
        r = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
             "league": "Premier League", "p_model_pct": 78.0,
             "p_market_pct": 66.0, "c_hat": 75.0, "ft_over15_odds": 1.4}
        leg = slip_builder._tier1_synthetic_leg(v, r)
        self.assertIn("Over 1.5", leg["rationale"])
        self.assertNotIn("verdict rationale", leg["rationale"])
        # Test-change-reason: claimed raw edge is p_model 78
        # minus p_market 66 = +12.0, past the 10 point quarantine
        # line. The old exact label list judged the c_hat value
        # edge instead and let the claim escape its label.
        self.assertEqual(leg["claimed_raw_edge_pts"], 12.0)
        self.assertEqual(leg["gate_labels"],
                         ["raw_edge_quarantine", "story_unaligned"])
        self.assertNotIn("data_thin", leg["gate_labels"])
        # Haircut judges the same claimed edge: 2.0 excess points
        # over the totals family haircut.
        self.assertAlmostEqual(
            slip_builder.haircut_pts(leg)
            - slip_builder.family_haircut_pts(leg), 2.0)


class TestLevelClassifier(unittest.TestCase):
    def test_u19_juvenil_not_senior(self):
        self.assertNotEqual(
            board_gate.classify_level("U19 Division de Honor Juvenil",
                                      "Calavera CF", "CD Mosquito"),
            "Senior")
        v = sel(league="U19 Division de Honor Juvenil",
                home="Calavera CF", away="CD Mosquito")
        board_gate.apply_board_gate([v])
        self.assertNotEqual(v["level"], "Senior")

    def test_age_and_youth_patterns(self):
        for league in ("U17 League", "U18 Premier League", "U20 League",
                       "U21 League", "U23 League", "Liga Juvenil",
                       "Junior League", "Youth League"):
            self.assertNotEqual(board_gate.classify_level(league, "A", "B"),
                                "Senior", league)
        self.assertEqual(
            board_gate.classify_level("Premier League", "A", "B"), "Senior")
        # a senior club name containing Juniors is not a youth fixture
        self.assertEqual(
            board_gate.classify_level("Primera Division", "Boca Juniors",
                                      "River Plate"), "Senior")

    def test_nonsenior_classifiers_see_juvenil(self):
        import goat_merge
        import slip_builder
        v = {"league": "Division de Honor Juvenil", "home": "A",
             "away": "B"}
        self.assertEqual(slip_builder.classify_nonsenior(v)[0],
                         "development")
        self.assertEqual(goat_merge.d42_classify(v)[0], "development")


if __name__ == "__main__":
    unittest.main()
