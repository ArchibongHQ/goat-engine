"""Slip-build ranking proof (16 Dec 2026 replacement board).

The checklist FAILed 9 slips as not ranked. Root causes, all in
how the built order is recorded and re-derived, not in the take:

1. The leg projection into slips.json dropped the doctrine EV
   rank inputs (implied_prob, p_win_pct, p_push_pct, p_lose_pct)
   and gate_labels, so the builder's rank key could not be
   recomputed from slips.json alone.
2. The checklist backfilled those fields from the fixture
   verdict. For a family best-line leg the verdict is a
   different market, so its implied_prob inflated the leg's EV
   lower bound and inverted the order (Top 5, 16 Dec: family
   GG/NG leg judged with the final selection's 79.3 implied).
3. The Phase 4 ranking flag was read from each process's own
   environment: the builder ran with it ON (edge order) and
   the checklist with it OFF (legacy combined order), so
   correctly built slips FAILed. The flag must be stamped at
   build time and verified against the stamp.
4. The data-rich route appended/swapped a Defensible leg after
   the builder's final sort without re-sorting.
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import build_report  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import slip_eligibility  # noqa: E402

EV_FIELDS = ("implied_prob", "p_fair_live", "p_win_pct",
             "p_lose_pct", "p_push_pct", "gate_labels")


def leg(eid, **kw):
    base = {
        "eventId": eid, "home": "H" + eid, "away": "A" + eid,
        "league": "League", "level": "Senior",
        "kickoff_wat": "2026-12-17T21:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "market_family": "totals", "market_id": "18",
        "specifier": "total=1.5", "outcome": "Over 1.5",
        "odds": 1.5, "confidence": 70.0, "c_hat": 70.0,
        "raw_prob": 70.0, "value_edge": 5.0, "raw_edge": 5.0,
        "combined_score": 55.0, "ranking_penalty_pts": 0.0,
        "combined_score_labelled": 55.0, "gate_labels": [],
        "implied_prob": 62.0, "p_win_pct": 70.0,
        "p_push_pct": 0.0, "p_lose_pct": 30.0,
        "score_breakdown": {"edge": 25.0, "confidence": 70.0,
                            "data": 85.0, "lowvar": 70.0,
                            "news": 40.0, "total": 55.0},
    }
    base.update(kw)
    return base


def cat(name):
    cfg = slip_builder.load_config()
    return next(c for c in cfg["categories"] if c["name"] == name)


class TestProjectionCarriesEvInputs(unittest.TestCase):
    def test_slip_builder_leg_object(self):
        out = slip_builder.leg_object(leg("e1", gate_labels=["x"]))
        for f in EV_FIELDS:
            self.assertIn(f, out)
        self.assertEqual(out["implied_prob"], 62.0)
        self.assertEqual(out["gate_labels"], ["x"])

    def test_build_report_leg_object(self):
        out = build_report._leg_object(leg("e1", gate_labels=["x"]))
        for f in EV_FIELDS:
            self.assertIn(f, out)
        self.assertEqual(out["implied_prob"], 62.0)
        self.assertEqual(out["gate_labels"], ["x"])


class TestFamilyLegNeverInheritsVerdictEv(unittest.TestCase):
    def test_family_leg_key_uses_leg_own_implied(self):
        # 16 Dec Top 5 shape: final leg first, family leg second.
        # Test-change-reason: 31 Dec 2026, a recorded push
        # only prices a market that can push. This final leg
        # carries p_push_pct 20.4 in its EV identity, so it
        # carries the Draw No Bet identity those numbers
        # claim. The default half-line totals identity cannot
        # push, and pricing its stale push split the rank key
        # from the lower bound proof.
        final = leg("e1", market="Draw No Bet",
                    market_family="draw_no_bet", market_id="",
                    specifier="", outcome="Home",
                    odds=1.4, confidence=59.6, c_hat=59.6,
                    raw_prob=69.8, implied_prob=67.06,
                    p_win_pct=59.6, p_push_pct=20.4,
                    p_lose_pct=20.0, ev_value=3.9,
                    ranking_penalty_pts=25.0,
                    combined_score=58.93,
                    combined_score_labelled=33.93,
                    ranking_edge=32.13, value_edge=2.8,
                    gate_labels=["audit_weakly_supported"])
        # implied_prob None: the pre-fix projection dropped it.
        # The checklist must not backfill the verdict's 79.3.
        family = leg("e2", odds=1.64, confidence=61.2, c_hat=61.2,
                     raw_prob=61.2, implied_prob=None,
                     p_win_pct=None, p_push_pct=None,
                     p_lose_pct=None, ev_value=0.4,
                     ranking_penalty_pts=25.0,
                     combined_score=44.49,
                     combined_score_labelled=19.49,
                     ranking_edge=4.6, value_edge=5.6,
                     sourced_from="family_best_line:btts",
                     gate_labels=["audit_weakly_supported"])
        # The fixture verdict is a different market at 1.21.
        verdict_e2 = leg("e2", odds=1.21, confidence=79.9,
                         c_hat=79.9, implied_prob=79.3,
                         p_win_pct=79.9, ev_value=-3.3,
                         ranking_penalty_pts=75.0,
                         gate_labels=["negative_ev",
                                      "audit_weakly_supported",
                                      "story_unaligned"])
        keys = [run_checklist.category_rank_key(cat("value_picks"), final,
                                                leg("e1")),
                run_checklist.category_rank_key(cat("value_picks"), family,
                                                verdict_e2)]
        self.assertEqual(keys, sorted(keys))

    def test_family_leg_never_inherits_final_story_disagreement(self):
        # 24 Dec 2026 Goal Rush and Halves 10 shape: the family leg
        # carries its own weak parity audit and penalty, but no
        # story_disagrees field. The final selection for the same
        # fixture disagrees with the story. Inheriting that field
        # added a story-weak penalty the builder never applied and
        # made a correctly ordered slip read as unranked.
        family = leg(
            "e3", sourced_from="family_best_line:totals",
            ranking_penalty_pts=25.0, gate_labels=["story_unaligned"],
            evidence_verdict="WEAKLY_SUPPORTED",
            goal_verifier={"evidence_audit": {
                "verdict": "WEAKLY_SUPPORTED"}})
        family.pop("story_disagrees", None)
        verdict = leg(
            "e3", market="1X2 & Over/Under", outcome="Home & Over 4.5",
            story_disagrees=True, story_exact_match=False,
            story_data_100=25.0,
            goal_verifier={"action": "KEEP_LABELLED",
                           "evidence_audit": {
                               "verdict": "WEAKLY_SUPPORTED"}})
        with_verdict = run_checklist.category_rank_key(
            cat("goal_rush"), family, verdict, phase4=True)
        leg_only = run_checklist.category_rank_key(
            cat("goal_rush"), family, None, phase4=True)
        self.assertEqual(with_verdict, leg_only)


class TestRankingFlagStamp(unittest.TestCase):
    def test_slips_document_stamps_phase4_flag(self):
        with mock.patch.dict(
                os.environ,
                {"GOAT_PHASE4_PRICE_BLIND_RANKING": "1"}):
            doc = slip_builder.slips_document({})
        self.assertEqual(
            doc.get("ranking_flags"),
            {"phase4_price_blind": True,
             "phase7_objective": False})

    def test_checklist_verifies_against_stamp_not_env(self):
        # Built edge-ordered (Phase 4 ON); checklist env OFF.
        # The stamp, not the checklist environment, decides.
        clean_low = leg("e1", ranking_penalty_pts=0.0,
                        combined_score=51.0,
                        combined_score_labelled=51.0,
                        ranking_edge=1.0, value_edge=1.0)
        labelled_high = leg("e2", ranking_penalty_pts=25.0,
                            combined_score=99.0,
                            combined_score_labelled=74.0,
                            ranking_edge=99.0, value_edge=99.0,
                            gate_labels=["negative_ev"])
        # Combined order would put e2's labelled score first
        # within... penalty tier still puts clean e1 first under
        # both keys, so use same penalty, edge vs score split:
        a = leg("e3", combined_score=90.0,
                combined_score_labelled=90.0,
                ranking_edge=1.0, value_edge=1.0)
        b = leg("e4", combined_score=50.0,
                combined_score_labelled=50.0,
                ranking_edge=40.0, value_edge=40.0)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOAT_PHASE4_PRICE_BLIND_RANKING", None)
            keys = run_checklist.slip_rank_keys(
                cat("lottery_ticket"), "edge", [b, a], {},
                phase4=True)
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(
            run_checklist.effective_rank_key(
                cat("lottery_ticket"), phase4=True), "edge")
        self.assertEqual(
            run_checklist.effective_rank_key(
                cat("lottery_ticket"), phase4=False),
            "combined_score")


class TestDataRichRouteResorts(unittest.TestCase):
    def test_routed_leg_lands_in_rank_order(self):
        cfg = slip_builder.load_config()
        weak = leg("e1", confidence=50.0, c_hat=50.0,
                   combined_score=40.0,
                   combined_score_labelled=40.0,
                   ranking_edge=1.0, value_edge=1.0,
                   lb_ev=-0.1)
        strong = leg("e2", confidence=80.0, c_hat=80.0,
                     combined_score=80.0,
                     combined_score_labelled=80.0,
                     ranking_edge=30.0, value_edge=10.0,
                     lb_ev=0.05)
        built = {"banker_treble": {"legs": [weak], "notes": []}}  # ROUTE_CATEGORY
        slip_eligibility.apply_data_rich_route(
            built, [weak, strong], cfg, eligible=[weak, strong])
        legs = built["banker_treble"]["legs"]
        self.assertEqual([l["eventId"] for l in legs],
                         ["e2", "e1"])


if __name__ == "__main__":
    unittest.main()
