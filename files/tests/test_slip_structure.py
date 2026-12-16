#!/usr/bin/env python3
"""Tests for the NE14 14-slip structure (GOAT Neural Engine; 13
slips while the Phase 4 flag is OFF, top_5 dropped, goal_rush kept).

Run from the ne14-slip-structure staging dir:
    python3 -m unittest discover -s tests -v

Staging only: no booking, no codes, no live files. Synthetic verdicts
are built by make_verdict(); the golden preview (PREVIEW_SLIPS.md) is
the only test that touches real 2 Dec data, and it is read-only.
"""
import copy
import json
import os
import sys
import unittest
from ci_skip import requires_fixture

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
NE5 = os.path.expanduser(
    "~/workspace/scratch/neural-engine/ne5-goal-verifier/fullboard4")
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
REGEN_TIME = "2026-12-02 08:47:00+01:00"

APPROVED = ["three_odds", "goal_rush", "hundred_odds", "thousand_odds", "lottery_ticket",
            "twenty_thousand_odds", "defensible_10", "match_result_10",
            "halves_10", "corners_10", "xg_10", "nonsenior", "overnight"]
# Phase 4 (adopted slip list, 10 Dec 2026): the config carries 13
# categories — the 12 above plus the new top_5 after three_odds.
# Flag OFF the builder outputs the 12 (APPROVED); flag ON it outputs
# all 13 (APPROVED_CONFIG).
APPROVED_CONFIG = ["three_odds", "goal_rush", "top_5", "hundred_odds", "thousand_odds",
                   "lottery_ticket", "twenty_thousand_odds",
                   "defensible_10", "match_result_10", "halves_10",
                   "corners_10", "xg_10", "nonsenior", "overnight"]
RETIRED = ["strongest_5", "top_3_treble", "three_odds_slip",
           "top_10_singles", "best_value_5", "value_acca_10",
           "top_best_20", "forty_best", "goals", "match_result",
           "handicap_dnb", "btts", "halves", "team_goals", "corners",
           "cards_stats", "morning", "afternoon", "night",
           "high_odds_acca"]


def make_verdict(i, market="Over/Under", outcome="Over 1.5", odds=1.30,
                 raw_prob=70.0, combined=60.0, edge=5.0, thin=False,
                 early=False, action="KEEP", audit="SUPPORTED",
                 agree=True, swap_target_audit=None, kickoff="12:00",
                 verdict="SELECTION", best_line=None, story_pick=None):
    """One synthetic verdict. Top-level fields are the FINAL selection;
    goal_verifier blocks carry the Q1/Q2 evidence. NE25: best_line is
    the fixture's evaluated totals best line (recorded under
    evaluated_families.totals.best_line); story_pick is the story
    engine's pick (goal_verifier.agreement.story_pick). Both default
    to absent — a fixture with no recorded best_line never sources a
    three_odds leg (fail-closed)."""
    gv = {
        "action": action,
        "agreement": {"agree": agree, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": story_pick},
        "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": raw_prob},
        "reason": {"KEEP": "no strong disagreement",
                   "KEEP_LABELLED": "GOAL_STORY: synthetic label",
                   "SWAP": "GOAL_STORY: synthetic swap"}[action],
        "swap": None,
    }
    if swap_target_audit is not None:
        gv["swap_target_audit"] = {"verdict": swap_target_audit,
                                   "evidence": "synthetic re-audit"}
    verdict_dict = {
        "eventId": f"sr:match:900000{i:02d}",
        "home": f"Home {i}", "away": f"Away {i}",
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": f"2026-12-02 {kickoff}:00+01:00",
        "verdict": verdict, "market": market, "outcome": outcome,
        "odds": odds, "raw_prob": raw_prob, "combined_score": combined,
        "confidence": 92, "c_hat": 92.0, "lb_ev": 0.05,
        # ev_value on the c_hat basis, as real verdicts carry.
        "ev_value": round(92.0 * odds - 100.0, 1), "implied_prob": (100.0 / odds if odds else None),
        "score_breakdown": {"edge": edge, "confidence": 65, "data": 70,
                            "lowvar": 85, "news": 70, "total": combined},
        "value_edge": edge, "thin_data": thin, "early_pass_done": early,
        "pivoted": False, "specifier": "total=1.5",
        "goal_verifier": gv,
    }
    if best_line is not None:
        verdict_dict["evaluated_families"] = {
            "totals": {"best_line": best_line,
                       "combined_score": best_line["combined_score"],
                       "selected": market == "Over/Under"}}
    return verdict_dict


def over15_line(odds=1.30, combined=60.0, raw_prob=95.0, **overrides):
    """One synthetic evaluated totals best line (NE25): Over/Under
    Over 1.5 with the given numbers."""
    line = {"market": "Over/Under", "market_id": "18",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": odds, "raw_prob": raw_prob,
            "combined_score": combined, "confidence": 92, "implied_prob": (100.0 / odds if odds else None),
            "value_edge": 5.0, "raw_edge": 5.0,
            "score_breakdown": {"edge": 25, "confidence": 70, "data": 70,
                                "lowvar": 85, "news": 70, "total": combined}}
    line.update(overrides)
    return line


def story_over15(odds=1.30):
    """The story engine's pick for an Over 1.5 line (NE25)."""
    return {"market": "Over/Under", "outcome": "Over 1.5",
            "odds": odds, "specifier": "total=1.5"}


def totals_reason(o15=None, o25=None):
    """A synthetic totals reason pricing the given lines, in the
    analysis stage's format: 'Over X @odds P p% imp i%'."""
    parts = []
    if o15 is not None:
        parts.append(f"Over 1.5 @{o15[0]} P {o15[1]}% imp {o15[2]}%")
    if o25 is not None:
        parts.append(f"Over 2.5 @{o25[0]} P {o25[1]}% imp {o25[2]}%")
    return "Priced: " + "; ".join(parts) + "."


def w_fixture(i, edge=5.0, o15_odds=1.30, o15_p=70.0, o15_imp=65.0,
              o25_odds=2.00, o25_p=50.0, combined=60.0, **kw):
    """A fixture in the W pool (3 Dec 2026): the totals reason prices
    Over 2.5 with the given edge (model P minus implied P) and Over
    1.5, and the book offers FT Over 1.5 at o15_odds (strict market id
    18). Returns (verdict, event) — the caller passes the events to
    build_slips()/build_board() as events=[...]."""
    o25_imp = round(o25_p - edge, 1)
    v = make_verdict(i, combined=combined, **kw)
    v["evaluated_families"] = {
        "totals": {"reason": totals_reason(
                       o15=(o15_odds, o15_p, o15_imp),
                       o25=(o25_odds, o25_p, o25_imp)),
                   "combined_score": combined, "selected": False}}
    ev = {"eventId": v["eventId"], "home": v["home"], "away": v["away"],
          "odds": {"markets": [{"id": "18", "name": "Over/Under",
                                "outcomes": {"Over 1.5": o15_odds,
                                             "Under 1.5": 3.50}}]}}
    return v, ev


def w_board(fixtures):
    """Split [(verdict, event), ...] into (verdicts, events)."""
    return [v for v, _ in fixtures], [e for _, e in fixtures]


def _strong_event(ev):
    """Attach a football-data block that rates the fixture strong:
    home attack 2.6 goals/match at home (raw 2.0 vs the league-mean
    1.30), everything else league-average. lam_h ~2.31 / lam_a ~1.10
    -> p_model ~85.8 (F6 re-pin 9 Dec 2026: fitted RHO -0.042,
    was ~86), so the leg passes the 5th-leg quality gate
    (p_model >= 75) and ranks above the 73.8 league-mean legs. Used
    by the cap test: on a no-enrichment board every fixture rates
    p_model 73.8, below the gate, so the 5th leg is never taken and
    the quality gate binds before the cap."""
    ev["football_data"] = {
        "teams": {
            "home": {"season_rates": {
                "matches_home": 10, "goals_for_home": 2.6,
                "goals_against_home": 1.3}},
            "away": {"season_rates": {
                "matches_away": 10, "goals_for_away": 1.3,
                "goals_against_away": 1.3}}}}
    return ev


def goals_leg(i, **kw):
    """A selected Over 1.5 leg whose evaluated totals best line IS that
    same Over 1.5 line (NE25: the line is the pick here, so the leg
    sources exactly as the old selected-only rule did). The line's
    numbers mirror the verdict's odds / combined / raw_prob."""
    kw.setdefault("market", "Over/Under")
    kw.setdefault("outcome", "Over 1.5")
    kw.setdefault("best_line", over15_line(
        odds=kw.get("odds", 1.30), combined=kw.get("combined", 60.0),
        raw_prob=kw.get("raw_prob", 70.0)))
    kw.setdefault("story_pick", story_over15(odds=kw.get("odds", 1.30)))
    return make_verdict(i, **kw)


class TestEligibilityContract(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_keep_supported_eligible(self):
        ok, reason = slip_builder.eligibility(make_verdict(1), self.cfg)
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def assert_labelled_below_clean(self, v, label):
        # F-351 C-plus: labelled selections ARE slip-eligible; the
        # label is a ranking penalty, so an otherwise identical
        # clean leg always ranks ahead of the labelled leg.
        ok, reason = slip_builder.eligibility(v, self.cfg)
        self.assertTrue(ok, reason)
        self.assertIn(label, slip_builder.verifier_labels(v))
        self.assertGreater(slip_builder.penalty_pts(v), 0)
        clean = make_verdict(2, combined=v["combined_score"])
        self.assertLess(slip_builder.cplus_rank_key(clean),
                        slip_builder.cplus_rank_key(v))

    def test_keep_audit_verdicts_labelled_eligible(self):
        # C-plus (F-350/F-351): WEAKLY_SUPPORTED / UNVERIFIABLE /
        # NOT_SUPPORTED are all labels + ranking penalty only;
        # every one stays slip-eligible below clean legs.
        for audit, label in (
                ("WEAKLY_SUPPORTED", "audit_weakly_supported"),
                ("UNVERIFIABLE", "audit_unverifiable"),
                ("NOT_SUPPORTED", "audit_not_supported")):
            self.assert_labelled_below_clean(
                make_verdict(1, audit=audit), label)

    def test_keep_labelled_eligible_penalty_ranked(self):
        # F-351 C-plus: KEEP_LABELLED legs (model triggers and M1
        # alike) ship eligible and penalty-ranked below clean legs.
        # M1 is demoted to a label here; the never-ship-Under
        # integrity rule is enforced upstream by the pivot/swap.
        for trigger in ("GOAL_STORY", "GOAL_BOTH"):
            v = make_verdict(1, action="KEEP_LABELLED", audit="SUPPORTED")
            v["goal_verifier"]["reason"] = f"{trigger}: synthetic"
            self.assert_labelled_below_clean(v, "verifier_labelled")
        v = make_verdict(1, action="KEEP_LABELLED", audit="SUPPORTED")
        v["goal_verifier"]["trigger"] = "M1"
        v["goal_verifier"]["reason"] = "M1: synthetic"
        self.assert_labelled_below_clean(v, "m1_hard_trigger")

    def test_swap_target_audit_labels_never_blocks(self):
        # F-351 C-plus: a SUPPORTED swap target is clean; a weaker
        # target audit labels + penalty-ranks the leg, never blocks.
        # The ORIGINAL pick's audit never decides a swap.
        v = make_verdict(1, action="SWAP", audit="NOT_SUPPORTED",
                         swap_target_audit="SUPPORTED")
        ok, reason = slip_builder.eligibility(v, self.cfg)
        self.assertTrue(ok, reason)
        self.assertEqual(slip_builder.penalty_pts(v), 0)
        v = make_verdict(1, action="SWAP", audit="SUPPORTED",
                         swap_target_audit="WEAKLY_SUPPORTED")
        self.assert_labelled_below_clean(
            v, "swap_target_weakly_supported")
        v = make_verdict(1, action="SWAP", audit="SUPPORTED",
                         swap_target_audit="NOT_SUPPORTED")
        # C-plus: unsupported swap target labels + penalty-ranks,
        # never blocks slip eligibility.
        ok, reason = slip_builder.eligibility(v, self.cfg)
        self.assertTrue(ok, reason)
        self.assertIn("unsupported_audit",
                      slip_builder.quarantine_reasons(v, self.cfg))

    def test_trigger_field_preferred_over_reason_text(self):
        # m7 (review, 2 Dec 2026): the block stores trigger explicitly
        # (goal_verifier.py); _trigger_of prefers it over parsing the
        # reason. The M1 revert reason starts "GOAL_TARGET_AUDIT: ..."
        # but the trigger is still the one that proposed the swap.
        v = make_verdict(1, action="KEEP_LABELLED", audit="SUPPORTED")
        v["goal_verifier"]["trigger"] = "GOAL_STORY"
        v["goal_verifier"]["reason"] = (
            "GOAL_TARGET_AUDIT: swap target 1st Half - 1X2 Home @1.70 "
            "audited NOT_SUPPORTED — swap reverted, leg kept with flag")
        self.assertEqual(slip_builder._trigger_of(v["goal_verifier"]),
                         "GOAL_STORY")
        ok, reason = slip_builder.eligibility(v, self.cfg)
        self.assertTrue(ok, reason)  # model label, eligible
        # Legacy blocks without the field still parse the reason prefix.
        v2 = make_verdict(1, action="KEEP_LABELLED", audit="SUPPORTED")
        v2["goal_verifier"]["reason"] = "GOAL_BOTH: synthetic"
        self.assertNotIn("trigger", v2["goal_verifier"])
        self.assertEqual(slip_builder._trigger_of(v2["goal_verifier"]),
                         "GOAL_BOTH")
        ok, reason = slip_builder.eligibility(v2, self.cfg)
        self.assertTrue(ok, reason)

    def test_swap_target_audit_absent_labelled_eligible(self):
        # F-351 C-plus: no re-audit of the swap target is a label +
        # ranking penalty, never ineligibility.
        v = make_verdict(1, action="SWAP", audit="SUPPORTED")
        self.assertNotIn("swap_target_audit", v["goal_verifier"])
        self.assert_labelled_below_clean(v, "swap_no_target_audit")

    def test_missing_goal_verifier_labelled_eligible(self):
        # F-351 C-plus: a missing verifier block is a label +
        # ranking penalty, never ineligibility.
        v = make_verdict(1)
        del v["goal_verifier"]
        self.assert_labelled_below_clean(v, "no_goal_verifier")

    def test_non_selection_ineligible(self):
        v = make_verdict(1, verdict="NO_BET")
        ok, reason = slip_builder.eligibility(v, self.cfg)
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("not_selection"))


class TestConfig(unittest.TestCase):
    def test_categories_are_exactly_the_approved_thirteen(self):
        cfg = slip_builder.load_config(CONFIG)
        self.assertEqual(slip_builder.category_names(cfg), APPROVED_CONFIG)
        self.assertEqual(cfg["global"]["board_order"], APPROVED_CONFIG)
        self.assertEqual(sorted(cfg["global"]["build_order"]),
                         sorted(APPROVED_CONFIG))

    def test_retired_categories_rejected(self):
        with open(CONFIG) as f:
            cfg = json.load(f)
        bad = copy.deepcopy(cfg)
        bad["categories"][0]["name"] = "forty_best"
        bad["approved_slips"][0] = "forty_best"
        bad["global"]["board_order"][0] = "forty_best"
        bad["global"]["build_order"][0] = "forty_best"
        path = "/tmp/ne14_bad_config.json"
        with open(path, "w") as f:
            json.dump(bad, f)
        with self.assertRaises(slip_builder.SlipConfigError):
            slip_builder.load_config(path)

    def test_unknown_build_kind_rejected(self):
        with open(CONFIG) as f:
            cfg = json.load(f)
        bad = copy.deepcopy(cfg)
        bad["categories"][0]["build"]["kind"] = "mystery"
        path = "/tmp/ne14_bad_config2.json"
        with open(path, "w") as f:
            json.dump(bad, f)
        with self.assertRaises(slip_builder.SlipConfigError):
            slip_builder.load_config(path)


class TestTier4Quota(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_quota_exactly_40_when_pool_allows(self):
        vs = [goals_leg(i, combined=90.0 - i, odds=1.30, raw_prob=70.0)
              for i in range(50)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        self.assertIsNone(ticket["shortfall"])
        self.assertEqual(ticket["qualified"], 50)
        # Top 40 by combined score, one leg per fixture.
        self.assertEqual([v["eventId"] for v in ticket["legs"]],
                         [f"sr:match:900000{i:02d}" for i in range(40)])

    def test_ticket_fills_from_labelled_pool_never_pads_beyond_pool(self):
        # C-plus (F-350/F-351): audit-NOT_SUPPORTED and M1-labelled
        # legs stay eligible and penalty-ranked, so the ticket
        # fills its 40 quota from the full 72-leg eligible pool --
        # clean first, labelled after -- and never pads beyond the
        # pool or repeats a fixture.
        vs = [goals_leg(i, combined=90.0 - i) for i in range(6)]
        vs += [make_verdict(100 + i, market="1X2", outcome="Home",
                            combined=84.0 - i) for i in range(6)]
        vs += [goals_leg(200 + i, audit="NOT_SUPPORTED") for i in range(30)]
        for i in range(30):
            hard = make_verdict(300 + i, action="KEEP_LABELLED",
                                audit="SUPPORTED")
            hard["goal_verifier"]["trigger"] = "M1"
            hard["goal_verifier"]["reason"] = "M1: synthetic hard"
            vs.append(hard)
        out = slip_builder.build_slips(vs, None, self.cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        self.assertIsNone(ticket["shortfall"])
        self.assertEqual(ticket["qualified"], 72)
        ids = [v["eventId"] for v in ticket["legs"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(set(ids) <= {v["eventId"] for v in vs})
        clean_ids = ([f"sr:match:900000{i:02d}" for i in range(6)]
                     + [f"sr:match:900000{100 + i}" for i in range(6)])
        self.assertEqual(ids[:12], clean_ids)
        self.assertTrue(all(
            slip_builder.penalty_pts(v) > 0 for v in ticket["legs"][12:]))

    def test_tier4_takes_top_40_overall_not_goals_only(self):
        # 7 Dec 2026, issue #7 (Peter's slip-structure model): the
        # lottery ticket is the top 40 best legs of the day OVERALL by
        # combined score — any market family. The goals-only filter is
        # gone: the 1X2 leg now enters, ranked with the rest.
        # NE31: the low-variance odds/probability bound is gone, so the
        # 2.50 leg and the raw-60 leg qualify alongside the 1.30 leg.
        vs = [goals_leg(1, odds=2.50, raw_prob=70.0),   # goals, odds 2.50
              goals_leg(2, odds=1.30, raw_prob=60.0),   # goals, prob 60
              make_verdict(3, market="1X2", outcome="Home",
                           odds=1.30, raw_prob=70.0),   # 1X2, now in
              goals_leg(4)]                              # goals, 1.30/70
        out = slip_builder.build_slips(vs, None, self.cfg)
        # F10 Opp-1 (option b): on a 4-leg pool hundred_odds takes
        # all 4 and every later slip holding the same set is a marked
        # duplicate — so the order assertion moves to the keeper
        # (hundred_odds); the ticket carries the duplicate marking.
        # All combined 60.0: rank by raw_prob desc, then kickoff
        # (stable input order): 1, 3, 4 (raw 70), then 2 (raw 60).
        kept = out["hundred_odds"]
        self.assertEqual([v["eventId"] for v in kept["legs"]],
                         ["sr:match:90000001", "sr:match:90000003",
                          "sr:match:90000004", "sr:match:90000002"])
        # The 1X2 leg is in the kept slip now.
        self.assertIn("sr:match:90000003",
                      {v["eventId"] for v in kept["legs"]})
        ticket = out["lottery_ticket"]
        self.assertEqual(ticket["legs"], [])
        self.assertEqual(ticket["duplicate_of"], "hundred_odds")


class TestTier1(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_calibrated_pool_c_hat_ranked_over_1_5_only_not_thin(self):
        # Tier 1 calibrated pool (C2/C5 decision, 4 Dec 2026):
        # three_odds sources from fixtures rated by tier1_ratings
        # (Dixon-Coles attack x defence lambda), gated by the
        # plan §2.1/§2.2 support test, ranked c_hat-first, booked as
        # FT Over 1.5 at live book odds. The six fixtures rate
        # IDENTICALLY here: the synthetic board carries no enrichment,
        # so every rating falls back to league means (lam 1.50/1.10,
        # p_model 73.8, c_hat 77.6 with the F7 fitted map live and the
        # F6 fitted RHO -0.042, band C, xg acceptable) — the edge
        # values (10..5) no longer rank anything, and the leg order is
        # Python's stable sort preserving input order, NOT a ranking
        # signal. (Real boards, where ratings differ, are covered by
        # compiler/test_tier1_compiler.py.) F6 re-pin (9 Dec 2026):
        # the fitted pooled RHO -0.042 (was hand-set -0.1) lowers the
        # league-mean p_model 74.5 -> 73.8 and c_hat 78.3 -> 77.6; the
        # joint rates move with them. Accumulate at 1.50 (the legs
        # clear the clean-slip lb_ev gate, 15 Dec 2026: three_odds
        # is clean like every non-Lottery slip; at 1.30 the
        # c_hat 77.4 legs are negative lb_ev and excluded):
        # 1.50^3 = 3.375 first reaches the 2.50 target, so 3 legs
        # book; joint prod(p_model) = 0.738^3 = 40.2% >= 25% floor.
        fixtures = [w_fixture(i, edge=11.0 - i, combined=90.0 - i,
                              o15_odds=1.50, o15_imp=66.7)
                    for i in range(1, 7)]
        # 7: thin_data -> OUT
        fixtures.append(w_fixture(7, edge=99.0, thin=True))
        # 8: Over 2.5 not priced in the totals reason -> OUT. With no
        # Over 2.5 price the leg defaults to band C with over25_odds
        # None, and the C-band cap check (band_C_above_2.10) excludes
        # it — that is how the §2.1.4 first filter is enforced in the
        # new code; there is no separate "no Over 2.5 price" gate.
        v8, e8 = w_fixture(8, edge=99.0)
        v8["evaluated_families"]["totals"]["reason"] = totals_reason(
            o15=(1.50, 70.0, 66.7))
        fixtures.append((v8, e8))
        # 9: FT Over 1.5 not offered on the book -> OUT via the
        # over15_unpriced gate (Fix 3). NOTE: fixture 9 keeps a
        # normal edge (5.0) on purpose — edge=99.0 would make the
        # reason's Over 2.5 implied P negative (-49.0%), which breaks
        # the totals-reason parse, drops over25_odds to None and
        # excludes the fixture at the band gate instead, hiding the
        # gate this fixture is meant to exercise.
        v9, e9 = w_fixture(9, edge=5.0)
        e9["odds"]["markets"] = [{"id": "18", "name": "Over/Under",
                                  "outcomes": {"Over 2.5": 2.00,
                                               "Under 2.5": 1.80}}]
        fixtures.append((v9, e9))
        vs, evs = w_board(fixtures)
        out = slip_builder.build_slips(vs, None, self.cfg, events=evs)
        t1 = out["three_odds"]
        self.assertEqual([v["eventId"] for v in t1["legs"]],
                         [f"sr:match:9000000{i}" for i in range(1, 4)])
        self.assertAlmostEqual(t1["combined_odds"], 1.50 ** 3, places=6)
        self.assertGreaterEqual(t1["combined_odds"], 2.50)
        self.assertLess(t1["combined_odds"], 3.50)
        self.assertIsNone(t1["shortfall"])
        self.assertEqual(t1["qualified"], 6)
        # The book test runs on prod(p_model), not prod(c_hat):
        # joint_hit_rate 0.738^3 = 40.2% >= 25% floor.
        jr = t1["joint_rates"]
        self.assertEqual(jr["joint_input"], "p_model")
        self.assertAlmostEqual(jr["joint_hit_rate"], 0.738 ** 3,
                               places=4)
        # Monotone band map live by default (14 Dec 2026, bc06e8c):
        # c_hat 77.2 at the 1.50 band, joint = 0.772^3.
        # Market-implied per leg: de-vigged 1.50/3.50 = 70.0%.
        self.assertAlmostEqual(jr["joint_c_hat"], 0.772 ** 3, places=4)
        self.assertAlmostEqual(jr["market_implied_joint"], 0.700 ** 3,
                               places=4)
        self.assertAlmostEqual(jr["break_even"], 1.0 / 1.50 ** 3,
                               places=4)
        # The exclusion reasons name all three OUT fixtures.
        excl = [n for n in t1["notes"]
                if "calibrated-pool exclusions" in n]
        self.assertEqual(len(excl), 1)
        for reason in ("thin_data", "band_C_above_2.10",
                       "over15_unpriced"):
            self.assertIn(reason, excl[0])
        self.assertTrue(any("sourced from the Tier 1 calibrated pool"
                            in n for n in t1["notes"]))
        # Every leg is a calibrated-pool leg, not a selected pick.
        for v in t1["legs"]:
            self.assertEqual(v.get("sourced_from"),
                             "tier1_calibrated_pool")
            self.assertTrue(v.get("evaluated_not_selected"))
            self.assertEqual(v["market"], "Over/Under")
            self.assertEqual(v["outcome"], "Over 1.5")
            self.assertEqual(v["specifier"], "total=1.5")
            self.assertEqual(v["bookAs"], {
                "market_name": "Over/Under", "specifier": "total=1.5",
                "selection_desc": "Over 1.5", "market_id": "18"})
            self.assertNotIn("goal_verifier", v)
            self.assertEqual(v["p_model_pct"], 73.8)
            self.assertEqual(v["c_hat"], 77.2)  # monotone map, 1.50 band
            self.assertEqual(v["confidence"], 77.2)

    def test_empty_when_no_qualifying_over_1_5(self):
        # No totals reason at all -> empty. A selected Over 1.5 pick
        # with NO priced Over 2.5 line is also empty: the pick alone
        # never sources three_odds (W pool needs the priced line).
        vs = [make_verdict(1, market="1X2", outcome="Home"),
              make_verdict(2, market="Over/Under", outcome="Over 1.5")]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNone(t1["combined_odds"])
        self.assertIsNotNone(t1["shortfall"])

    def test_empty_when_no_events_inventory(self):
        # W fixtures exist, but no events inventory is passed: the FT
        # Over 1.5 price cannot be sourced, so the pool is empty and
        # the shortfall says so plainly (never guessed).
        fixtures = [w_fixture(i, edge=11.0 - i) for i in range(1, 4)]
        vs, _evs = w_board(fixtures)
        out = slip_builder.build_slips(vs, None, self.cfg)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("no events inventory", t1["shortfall"])


class TestTier1Accumulate(unittest.TestCase):
    """Tier 1 calibrated-pool accumulate (C2/C5 decision, 4 Dec 2026):
    three_odds accumulates c_hat-ranked calibrated legs until the
    product first reaches the 2.50 target (4 legs preferred, 5th only
    to reach the target and only if p_model >= 75, never 6; ceiling
    3.50 with a later-fitting-leg search), then books iff legs >= 3
    AND product >= 2.00 AND joint prod(p_model) >= 25%. A day that
    fails the book test returns EMPTY legs with a "no slip: book test
    failed" shortfall — the recipe NEVER books short. (On these
    synthetic boards there is no enrichment, so every fixture rates
    the league-mean fallback: p_model 73.8, c_hat 77.6 with the F7
    fitted map live and the F6 fitted RHO -0.042, band C.)"""

    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def _build(self, n, odds, edge_start=10.0, combined_start=90.0):
        fixtures = [w_fixture(i, edge=edge_start - i, o15_odds=odds,
                              combined=combined_start - i)
                    for i in range(n)]
        vs, evs = w_board(fixtures)
        return slip_builder.build_slips(vs, None, self.cfg, events=evs)

    def test_accumulate_stops_at_first_product_at_or_above_target(self):
        # 1.50^2 = 2.25 < 2.50; 1.50^3 = 3.375 >= 2.50: stops at 3 legs
        # even though 6 eligible legs exist — the 4th leg is NOT taken.
        # Book test: 3 legs, product 3.375 >= 2.00, joint 0.738^3 =
        # 40.2% >= 25% -> books.
        out = self._build(6, 1.50)
        t1 = out["three_odds"]
        self.assertEqual([v["eventId"] for v in t1["legs"]],
                         ["sr:match:90000000", "sr:match:90000001",
                          "sr:match:90000002"])
        self.assertAlmostEqual(t1["combined_odds"], 1.50 ** 3, places=6)
        self.assertLess(t1["combined_odds"], 3.50)
        self.assertIsNone(t1["shortfall"])

    def test_pool_exhaustion_returns_no_slip_with_honest_shortfall(self):
        # Only 2 eligible legs at 1.30: 1.69 < 2.50 and the pool is
        # exhausted. The book test fails on legs (2 < 3) and product
        # (1.69 < 2.00) — under C2/C5 the slip returns EMPTY legs
        # with the honest shortfall, never a 2-leg slip. (The joint
        # 0.738^2 = 54.5% would have passed on its own.)
        out = self._build(2, 1.30)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNone(t1["combined_odds"])
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("no slip: book test failed", t1["shortfall"])
        self.assertIn("legs 2 < 3", t1["shortfall"])
        self.assertIn("product 1.69 < 2.00", t1["shortfall"])
        self.assertIn("accumulated 2 leg(s) @1.69", t1["shortfall"])

    def test_one_leg_pool_returns_no_slip(self):
        # One eligible leg at 1.30: the book test needs >= 3 legs, so
        # the slip returns EMPTY legs with the honest shortfall — the
        # recipe never books a 1-leg slip, however strong the leg.
        out = self._build(1, 1.30)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNone(t1["combined_odds"])
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("no slip: book test failed", t1["shortfall"])
        self.assertIn("legs 1 < 3", t1["shortfall"])
        self.assertIn("product 1.30 < 2.00", t1["shortfall"])
        self.assertIn("accumulated 1 leg(s) @1.30", t1["shortfall"])

    def test_first_leg_alone_reaching_target_returns_no_slip(self):
        # A single leg at 3.10 already clears the 2.50 target (and
        # stays under the 3.50 ceiling), so accumulation stops at 1
        # leg — and the book test needs >= 3 legs, so the slip returns
        # EMPTY legs. A lone leg can never book under C2/C5, however
        # far above target it sits; and no 2nd leg could fit either
        # (3.10^2 = 9.61 > 3.50 ceiling).
        out = self._build(3, 3.10)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNone(t1["combined_odds"])
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("no slip: book test failed", t1["shortfall"])
        self.assertIn("legs 1 < 3", t1["shortfall"])
        self.assertIn("accumulated 1 leg(s) @3.10", t1["shortfall"])

    def test_cap_5_when_target_never_reached(self):
        # 1.02^5 = 1.10 < 2.50: the product never reaches the target,
        # so accumulation runs to the cap — exactly 5 legs, no more.
        # The first 5 fixtures are rated strong via football-data
        # goals (p_model ~85.8, F6 re-pin 9 Dec 2026: the fitted pooled
        # RHO -0.042, was hand-set -0.1, lowers the strong rating from
        # ~86), so they pass the 5th-leg quality gate
        # (p_model >= 75); the remaining 45 rate the league-mean
        # 73.8 and are never reached. The book test then fails on
        # product (1.10 < 2.00) — the joint (46.5%) passes — so the
        # slip returns EMPTY legs with the honest shortfall. (On a
        # no-enrichment board the quality gate binds first: every
        # fixture rates 73.8, the 5th leg is never taken and
        # accumulation stops at 4 legs @1.08.)
        fixtures = []
        for i in range(50):
            v, e = w_fixture(i, edge=10.0 - i, o15_odds=1.02,
                             combined=90.0 - i)
            if i < 5:
                _strong_event(e)
            fixtures.append((v, e))
        vs, evs = w_board(fixtures)
        out = slip_builder.build_slips(vs, None, self.cfg, events=evs)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNone(t1["combined_odds"])
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("no slip: book test failed", t1["shortfall"])
        self.assertIn("product 1.10 < 2.00", t1["shortfall"])
        self.assertIn("accumulated 5 leg(s) @1.10", t1["shortfall"])
        self.assertIn("joint prod(p_model) 46.5%", t1["shortfall"])

    def test_ceiling_stops_before_three(self):
        # The ceiling (3.50) bites before the target: first leg 2.00
        # < 2.50, but the second leg would take the product to exactly
        # 4.00 — above the ceiling — and no later leg fits (all 2.00),
        # so accumulation stops at 1 leg. The book test needs >= 3
        # legs, so the slip returns EMPTY legs. The shortfall reports
        # the failed book test; the ceiling bite itself is pinned by
        # the accumulated count (1 leg @2.00, not 3).
        out = self._build(3, 2.00)
        t1 = out["three_odds"]
        self.assertEqual(t1["legs"], [])
        self.assertIsNone(t1["combined_odds"])
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("no slip: book test failed", t1["shortfall"])
        self.assertIn("legs 1 < 3", t1["shortfall"])
        self.assertIn("accumulated 1 leg(s) @2.00", t1["shortfall"])


class TestTier1TotalsBestLine(unittest.TestCase):
    """NE25: three_odds sources from the whole day's evaluated totals
    best lines (evaluated_families.totals.best_line), not from the
    board's selected legs. RETAINED as a pool source — the builder
    still supports pool_source "totals_best_line" — so these tests run
    against a config VARIANT with the NE25 build restored. The live
    config now uses the W pool (over25_edge_pool); see TestTier1 and
    TestTier1Accumulate for the live three_odds behavior."""

    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        # NE25 variant: the three_odds build as it was under NE25
        # (totals_best_line pool, target 2.80, rank by line combined
        # score). The mutation restores exactly the build load_config
        # accepted before the W rewrite, so the dict needs no
        # re-validation here.
        variant = copy.deepcopy(self.cfg)
        t1 = [c for c in variant["categories"]
              if c["name"] == "three_odds"][0]
        t1["build"] = {"cap": 40, "exclude_thin_data": True,
                       "kind": "accumulate", "over_1_5_only": True,
                       "pool": "eligible",
                       "pool_source": "totals_best_line",
                       "require_agree": True, "target": 2.8}
        t1["rank_key"] = "combined_score"
        self.cfg = variant

    def _line_fixture(self, i, pick_market="1X2", pick_outcome="Home",
                      line=None, story=None, **kw):
        return make_verdict(i, market=pick_market, outcome=pick_outcome,
                            best_line=(line if line is not None
                                       else over15_line()),
                            story_pick=(story if story is not None
                                        else story_over15()),
                            **kw)

    def test_evaluated_not_selected_line_is_sourced(self):
        # (a) The pick is 1X2; the totals best line is Over 1.5 and the
        # story pick is that line -> the slip takes the LINE.
        vs = [self._line_fixture(1, combined=90.0),
              self._line_fixture(2, combined=80.0)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t1 = out["three_odds"]
        self.assertEqual(len(t1["legs"]), 2)
        for leg in t1["legs"]:
            self.assertEqual(leg["market"], "Over/Under")
            self.assertEqual(leg["outcome"], "Over 1.5")
            self.assertEqual(leg["specifier"], "total=1.5")
            self.assertEqual(leg["sourced_from"], "totals_best_line")
            self.assertTrue(leg["evaluated_not_selected"])
            self.assertEqual(leg["bookAs"], {
                "market_name": "Over/Under", "specifier": "total=1.5",
                "selection_desc": "Over 1.5", "market_id": "18"})
            # No goal_verifier block: it would describe the pick, not
            # the line.
            self.assertNotIn("goal_verifier", leg)

    def test_selected_only_sourcing_is_gone(self):
        # (b) A selected Over 1.5 pick whose best line is Over 2.5, and
        # a selected Over 1.5 pick with NO recorded best line, both
        # yield no leg — the pick alone never sources three_odds now.
        vs = [make_verdict(1, market="Over/Under", outcome="Over 1.5",
                           best_line=over15_line(outcome="Over 2.5",
                                                 specifier="total=2.5"),
                           story_pick={"market": "Over/Under",
                                       "outcome": "Over 2.5",
                                       "odds": 1.60,
                                       "specifier": "total=2.5"}),
              make_verdict(2, market="Over/Under", outcome="Over 1.5")]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual(out["three_odds"]["legs"], [])

    def test_barcelona_regression_story_pick_on_other_market(self):
        # (c) Barcelona, 2 Dec: the totals line IS Over 1.5 (raw 90%)
        # but the story pick is a team total, not Over 1.5 -> the
        # fixture does NOT qualify, even though its line is Over 1.5.
        vs = [self._line_fixture(
            1, pick_market="Home O/U", pick_outcome="Home Over 0.5",
            line=over15_line(odds=1.07, combined=63.41, raw_prob=90.0),
            story={"market": "Home O/U", "outcome": "Home Over 0.5",
                   "odds": 1.05, "specifier": "total=0.5"})]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual(out["three_odds"]["legs"], [])

    def test_pool_exhaustion_books_short(self):
        # (d) Two qualifying lines at 1.30: 1.69 < 2.80 — books short
        # with the honest total, never pads.
        vs = [self._line_fixture(1, combined=90.0),
              self._line_fixture(2, combined=80.0)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t1 = out["three_odds"]
        self.assertEqual(len(t1["legs"]), 2)
        self.assertAlmostEqual(t1["combined_odds"], 1.30 ** 2, places=6)
        self.assertIsNotNone(t1["shortfall"])
        self.assertIn("target not reached", t1["shortfall"])
        self.assertIn("books short", t1["shortfall"])

    def test_h2h_check_recorded_unavailable(self):
        # (e) No H2H Over 1.5 rate exists in the archive, so the leg
        # records the check unavailable — never an invented number.
        vs = [self._line_fixture(1, combined=90.0)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual(out["three_odds"]["legs"][0]["h2h_check"],
                         "unavailable")

    def test_malformed_best_line_never_guessed(self):
        # A line missing market_id, specifier, odds or raw_prob is
        # ineligible, never guessed from the reason text.
        bad = [
            over15_line(market_id=""),
            over15_line(specifier=None),
            over15_line(odds=None),
            over15_line(raw_prob=None),
            over15_line(combined=None),
        ]
        vs = [self._line_fixture(i + 1, line=line)
              for i, line in enumerate(bad)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual(out["three_odds"]["legs"], [])
        self.assertIn("best_line", out["three_odds"]["notes"][0])

    def test_line_raw_below_65_admitted(self):
        # NE31: the 65% raw-probability bar on the three_odds line is
        # removed entirely — a sub-65% Over 1.5 line is now admitted.
        vs = [self._line_fixture(1, line=over15_line(raw_prob=60.0,
                                                 odds=2.20))]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t1 = out["three_odds"]
        self.assertEqual([v["eventId"] for v in t1["legs"]],
                         ["sr:match:90000001"])
        self.assertEqual(t1["legs"][0]["raw_prob"], 60.0)
        self.assertEqual(t1["legs"][0]["sourced_from"], "totals_best_line")
        # One leg at 2.20 (clean lb_ev at raw 60; three_odds is a
        # clean slip, 15 Dec 2026) books short of the 2.80 target.
        self.assertAlmostEqual(t1["combined_odds"], 2.20, places=6)
        self.assertIn("target not reached", t1["shortfall"])

    def test_no_goal_verifier_block_excluded(self):
        # Pre-verify verdicts carry no goal_verifier block, so there is
        # no story pick to agree on the line: fail-closed (the
        # pre-verify slips.json stays empty, as designed).
        v = self._line_fixture(1)
        del v["goal_verifier"]
        out = slip_builder.build_slips([v], None, self.cfg)
        self.assertEqual(out["three_odds"]["legs"], [])

    def test_ranking_uses_line_combined_score_not_pick(self):
        # The pick's combined score must not rank the line: fixture A
        # has the better pick (99) but the weaker line (50); fixture B
        # has the weaker pick (50) but the stronger line (90). B's line
        # ranks first.
        vs = [self._line_fixture(1, combined=99.0,
                                 line=over15_line(odds=1.50,
                                                  combined=50.0)),
              self._line_fixture(2, combined=50.0,
                                 line=over15_line(odds=1.50,
                                                  combined=90.0))]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual([v["eventId"] for v in
                          out["three_odds"]["legs"]],
                         ["sr:match:90000002", "sr:match:90000001"])


class TestTier2Band(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def _ticket_pool(self, n, odds):
        return [goals_leg(i, combined=90.0 - i, odds=odds, raw_prob=70.0)
                for i in range(n)]

    def test_first_reach_stops_at_floor(self):
        # F-309 leading-digit band [100, 200): 1.30^17 = 86.5 is
        # below the floor, 1.30^18 = 112.5 first reaches it.
        vs = self._ticket_pool(40, 1.30)
        out = slip_builder.build_slips(vs, None, self.cfg)
        t2 = out["hundred_odds"]
        self.assertEqual(len(t2["legs"]), 18)
        self.assertGreaterEqual(t2["combined_odds"], 100)
        self.assertLess(t2["combined_odds"], 200)
        self.assertIsNone(t2["shortfall"])
        # Legs are the lottery ticket's legs, in combined-score order.
        self.assertEqual([v["eventId"] for v in t2["legs"]],
                         [v["eventId"]
                          for v in out["lottery_ticket"]["legs"][:18]])

    def test_cap_40_when_floor_never_reached(self):
        # 1.10^40 = 45.3 < 80: books short at the 40-leg cap (NE22: cap
        # lifted 20 -> 40 by Peter 2 Dec 2026 ~13:05 WAT).
        vs = self._ticket_pool(40, 1.10)
        out = slip_builder.build_slips(vs, None, self.cfg)
        t2 = out["hundred_odds"]
        self.assertEqual(len(t2["legs"]), 40)
        self.assertLess(t2["combined_odds"], 80)
        self.assertIsNotNone(t2["shortfall"])
        self.assertIn("band floor not reached", t2["shortfall"])

    def test_combined_odds_reported_honestly(self):
        vs = self._ticket_pool(40, 1.30)
        out = slip_builder.build_slips(vs, None, self.cfg)
        t2 = out["hundred_odds"]
        prod = 1.0
        for v in t2["legs"]:
            prod *= v["odds"]
        self.assertAlmostEqual(t2["combined_odds"], prod, places=9)


class TestTier3Composite(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_composite_legs_base_plus_tier5_rest_deduped(self):
        # NE31: no odds/probability bound on Tier 3 any more. 40
        # Goals-family legs feed the ticket; Tier 2 takes the first 18
        # (1.30 odds, F-309 band [100, 200)) — the base is Tier 2's 18
        # legs (Tier 1 is empty:
        # no events inventory, so no calibrated pool). 7 Dec 2026,
        # issue #8: the Tier 5 union now holds the 20,000-odds
        # accumulate legs (38 of them), so the rest pool is the 21
        # legs ranked 19..38 — Tier 3 adds the top 9 of them and
        # first-reaches the [1000, 2000) band floor at 27 legs
        # (1.30^27 = 1193.6).
        vs = [goals_leg(i, combined=90.0 - i, odds=1.30, raw_prob=70.0)
              for i in range(40)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t3 = out["thousand_odds"]
        t1_ids = {v["eventId"] for v in out["three_odds"]["legs"]}
        t2_ids = {v["eventId"] for v in out["hundred_odds"]["legs"]}
        t3_ids = [v["eventId"] for v in t3["legs"]]
        # Base legs all present, each fixture once.
        self.assertEqual(len(t3_ids), len(set(t3_ids)))
        self.assertTrue(t1_ids <= set(t3_ids))
        self.assertTrue(t2_ids <= set(t3_ids))
        # 18 base + 9 rest = 27 legs, first reach of 1000.
        self.assertEqual(len(t3_ids), 27)
        self.assertAlmostEqual(t3["combined_odds"], 1.30 ** 27, places=6)
        self.assertGreaterEqual(t3["combined_odds"], 1000)
        self.assertLess(t3["combined_odds"], 2000)
        self.assertIsNone(t3["shortfall"])
        # The rest legs are the next best Tier 5 legs (ranks 19..27),
        # each once.
        self.assertEqual(t3_ids[18:],
                         [f"sr:match:900000{i:02d}" for i in range(18, 27)])

    def test_tier1_base_legs_and_tier5_rest_leg_in_tier3(self):
        # C2/C5 (4 Dec 2026): Tier 1 legs enter Tier 3 as base legs
        # like any other, and a Tier 5 leg enters as a rest leg. The
        # old 1.80 premise is gone — a 1.80 leg can never be in a
        # booked Tier 1 slip (3 legs at 1.80 = 5.83 > 3.50 ceiling,
        # and the book test needs >= 3 legs) — so the board uses
        # 1.30 legs: fixtures 1-3 (combined 50/49/48, below the Tier 5
        # cutoff) rate into the Tier 1 pool, and the 4th accumulated
        # leg is filler 10 (1.30^4 = 2.86 first reaches 2.50; joint
        # 0.738^4 = 29.7% >= 25% -> books). Fixture 4 is a goals_leg
        # with combined 97.0 and NO event, so it is not Tier 1-rated
        # at all — it enters Tier 3 as a Tier 5 rest leg (top
        # combined score). Fixtures 1-3 reach Tier 3 with only Tier 1
        # behind them.
        # 1.50 legs clear the clean-slip lb_ev gate (15 Dec 2026);
        # 1.50^3 = 3.375 first reaches 2.50, so fixtures 1-3 book
        # and no filler leg is accumulated.
        fixtures = [w_fixture(1, edge=10.0, o15_odds=1.50,
                              o15_imp=66.7, combined=50.0, odds=1.50),
                    w_fixture(2, edge=9.0, o15_odds=1.50,
                              o15_imp=66.7, combined=49.0, odds=1.50),
                    w_fixture(3, edge=8.0, o15_odds=1.50,
                              o15_imp=66.7, combined=48.0, odds=1.50)]
        fixtures += [w_fixture(10 + i, edge=0.0, o15_odds=1.50,
                               o15_imp=66.7,
                               combined=80.0 - i)
                     for i in range(40)]
        vs, evs = w_board(fixtures)
        vs.append(goals_leg(4, combined=97.0, odds=1.30, raw_prob=70.0))
        out = slip_builder.build_slips(vs, None, self.cfg, events=evs)
        self.assertEqual([v["eventId"] for v in out["three_odds"]["legs"]],
                         ["sr:match:90000001", "sr:match:90000002",
                          "sr:match:90000003"])
        self.assertAlmostEqual(out["three_odds"]["combined_odds"],
                               1.50 ** 3, places=6)
        self.assertIsNone(out["three_odds"]["shortfall"])
        t3_ids = {v["eventId"] for v in out["thousand_odds"]["legs"]}
        for i in (1, 2, 3, 4):
            self.assertIn(f"sr:match:9000000{i}", t3_ids)

    def test_tier3_rest_leg_in_two_tier5_slips_counts_once(self):
        # Regression: the Tier 5 union lists a leg once per Tier 5 slip
        # it is in. The composite must count it once — the running
        # product and the leg count must both be honest.
        vs = [goals_leg(i, combined=90.0 - i, odds=1.30, raw_prob=70.0)
              for i in range(40)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t3 = out["thousand_odds"]
        ids = [v["eventId"] for v in t3["legs"]]
        self.assertEqual(len(ids), len(set(ids)))
        prod = 1.0
        for v in t3["legs"]:
            prod *= v["odds"]
        self.assertAlmostEqual(t3["combined_odds"], prod, places=9)
        # The top legs sit in both the 20,000-odds accumulate slip and
        # Defensible 10, so without rest dedup the product would be
        # inflated and the floor wrongly reported as reached early.
        # With dedup, Tier 3 first-reaches 1000 at 27 legs (1.30^27).
        self.assertEqual(len(ids), 27)
        self.assertAlmostEqual(t3["combined_odds"], 1.30 ** 27, places=6)
        self.assertIsNone(t3["shortfall"])

    def test_rest_comes_from_tier5_pools_only(self):
        # A leg outside every Tier 5 slip must not enter Tier 3 as a
        # rest leg. 7 Dec 2026, issue #8: the 20,000-odds accumulate
        # slip now holds the top 38 legs, so Tier 5 reaches rank 38 —
        # only the legs ranked 39th and 40th sit outside every Tier 5
        # slip (and outside Tier 1/2), and neither may appear in
        # Tier 3. The rest legs Tier 3 does take are ranks 19..27.
        vs = [goals_leg(i, combined=90.0 - i, odds=1.30, raw_prob=70.0)
              for i in range(40)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        t3_ids = {v["eventId"] for v in out["thousand_odds"]["legs"]}
        t2_ids = {v["eventId"] for v in out["hundred_odds"]["legs"]}
        t1_ids = {v["eventId"] for v in out["three_odds"]["legs"]}
        for v in out["lottery_ticket"]["legs"][38:]:
            self.assertNotIn(v["eventId"], t1_ids | t2_ids)
            self.assertNotIn(v["eventId"], t3_ids)
        for i in range(18, 27):
            self.assertIn(f"sr:match:900000{i:02d}", t3_ids)


class TestTwentyThousandAccumulate(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_accumulate_first_reach_20000(self):
        # 7 Dec 2026, issue #8 (Peter's slip-structure model): the
        # 20,000-odds slip accumulates the top eligible legs by
        # combined score until combined odds first reach 20,000.
        # 40 legs at 1.30: 1.30^37 = 16,470 < 20,000 <= 1.30^38 =
        # 21,430 — first reach is 38 legs, the top 38 by score.
        vs = [goals_leg(i, combined=90.0 - i, odds=1.30, raw_prob=70.0)
              for i in range(40)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        slip = out["twenty_thousand_odds"]
        self.assertEqual(len(slip["legs"]), 38)
        self.assertGreaterEqual(slip["combined_odds"], 20000)
        self.assertIsNone(slip["shortfall"])
        self.assertEqual([v["eventId"] for v in slip["legs"]],
                         [f"sr:match:900000{i:02d}" for i in range(38)])

    def test_accumulate_books_short_when_pool_exhausts(self):
        # 12 legs at 1.30: 1.30^12 = 23.3 < 20,000 — books short with
        # the honest total, never pads.
        vs = [goals_leg(i, combined=90.0 - i, odds=1.30, raw_prob=70.0)
              for i in range(12)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        # F10 Opp-1 (option b): on a 12-leg pool hundred_odds takes
        # all 12 and twenty_thousand_odds holds the same set, so the
        # 20,000-odds slip is a marked duplicate of hundred_odds.
        # Its shortfall survives the dedup; the honest total lives
        # on the keeper.
        slip = out["twenty_thousand_odds"]
        self.assertEqual(slip["legs"], [])
        self.assertEqual(slip["duplicate_of"], "hundred_odds")
        self.assertEqual(len(slip["duplicate_legs"]), 12)
        self.assertIsNotNone(slip["shortfall"])
        self.assertIn("target not reached", slip["shortfall"])
        self.assertIn("books short", slip["shortfall"])
        kept = out["hundred_odds"]
        self.assertEqual(len(kept["legs"]), 12)
        self.assertAlmostEqual(kept["combined_odds"], 1.30 ** 12, places=6)

    def test_accumulate_cap_40_when_target_never_reached(self):
        # 50 legs at 1.10: 1.10^40 = 45.3 < 20,000 — stops at the
        # 40-leg cap, books short.
        vs = [goals_leg(i, combined=90.0 - i, odds=1.10, raw_prob=70.0)
              for i in range(50)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        # 11 Dec 2026: twenty_thousand_odds must never hold the
        # Lottery-identical set — it swaps its lowest-odds leg for
        # the next distinct candidate, so it books its own 40 legs
        # short of target instead of dedup-emptying.
        slip = out["twenty_thousand_odds"]
        self.assertEqual(len(slip["legs"]), 40)
        self.assertNotEqual(
            {v["eventId"] for v in slip["legs"]},
            {v["eventId"] for v in out["lottery_ticket"]["legs"]})
        self.assertIsNotNone(slip["shortfall"])
        self.assertIn("target not reached", slip["shortfall"])
        self.assertIn("cap 40", slip["shortfall"])
        kept = out["hundred_odds"]
        self.assertEqual(len(kept["legs"]), 40)
        self.assertLess(kept["combined_odds"], 20000)

    def test_accumulate_labelled_leg_ranked_last_never_skipped(self):
        # C-plus (F-350/F-351): a NOT_SUPPORTED leg is labelled and
        # penalty-ranked last however high its combined score/edge;
        # it is never skipped or fenced.
        vs = [goals_leg(i, combined=90.0 - i, edge=float(i))
              for i in range(12)]
        vs.append(goals_leg(99, combined=999.0, edge=999.0,
                            audit="NOT_SUPPORTED"))
        out = slip_builder.build_slips(vs, None, self.cfg)
        # hundred_odds takes the 12 clean legs first, then the
        # labelled leg last (pool exhausted below the band), so
        # twenty_thousand_odds is a marked duplicate of it.
        slip = out["twenty_thousand_odds"]
        self.assertEqual(slip["legs"], [])
        self.assertEqual(slip["duplicate_of"], "hundred_odds")
        self.assertEqual(len(slip["duplicate_legs"]), 13)
        kept = out["hundred_odds"]
        self.assertEqual([v["eventId"] for v in kept["legs"]],
                         [f"sr:match:900000{i:02d}" for i in range(12)]
                         + ["sr:match:90000099"])
        self.assertIn("target not reached", slip["shortfall"])

    def test_pools_still_computed_for_dashboard(self):
        # The four pools no longer build the slip, but they still feed
        # the dashboard Strongest 5 table (build_board pools).
        vs = [goals_leg(i, combined=90.0 - i) for i in range(12)]
        board = slip_builder.build_board(vs, self.cfg)
        self.assertEqual(set(board["pools"]),
                         {"strongest_5", "top_3", "best_value_5",
                          "top_10_singles"})
        self.assertEqual(len(board["pools"]["strongest_5"]), 5)
        self.assertEqual(len(board["pools"]["top_10_singles"]), 10)


class TestRetiredAndOrder(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_output_is_exactly_the_twelve_approved_slips(self):
        vs = [goals_leg(i, combined=90.0 - i) for i in range(45)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual(list(out), APPROVED)
        self.assertFalse(set(out) & set(RETIRED))

    def test_board_order_tier1_to_tier5(self):
        vs = [goals_leg(i, combined=90.0 - i) for i in range(45)]
        board = slip_builder.build_board(vs, self.cfg)
        self.assertEqual(list(board["slips"]), APPROVED)

    def test_overnight_uses_early_pass_only(self):
        vs = [goals_leg(1, early=True, kickoff="02:00"),
              goals_leg(2, early=True, kickoff="03:00"),
              goals_leg(3, kickoff="12:00")]
        out = slip_builder.build_slips(vs, None, self.cfg)
        self.assertEqual([v["eventId"] for v in out["overnight"]["legs"]],
                         ["sr:match:90000001", "sr:match:90000002"])
        # Early legs never leak into the main-run slips.
        for name in APPROVED:
            if name == "overnight":
                continue
            ids = {v["eventId"] for v in out[name]["legs"]}
            self.assertNotIn("sr:match:90000001", ids)
            self.assertNotIn("sr:match:90000002", ids)

    def test_overnight_empty_after_regen_time(self):
        vs = [goals_leg(1, early=True, kickoff="02:00")]
        out = slip_builder.build_slips(vs, None, self.cfg,
                                       regen_time=REGEN_TIME)
        self.assertEqual(out["overnight"]["legs"], [])
        self.assertIsNotNone(out["overnight"]["shortfall"])


class TestNesting(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_top_leg_appears_in_six_slips_no_cap(self):
        # The day's best leg: Over 1.5, top combined score,
        # Goals-family, AND in the Tier 1 pool (top Over 2.5 edge) ->
        # it lands in SIX slips: 3 odds (Tier 1), 100 odds (via
        # ticket), 1000 odds (via Tier 1), lottery ticket, 20,000
        # pool, AND Defensible 10. There is no nesting cap any more
        # (removed 7 Dec 2026, Peter's decision): a fixture may appear
        # in any number of slips, so thousand_odds — built last —
        # keeps the leg instead of dropping it. The leg is never
        # removed from the board. C2/C5 (4 Dec 2026): Tier 1 needs
        # >= 3 rated fixtures to book (book test legs >= 3), so the
        # board carries three Tier 1 fixtures (combined 99/98/97):
        # 1.30^3 = 2.197 >= 2.00 floor, joint 0.738^3 = 40.2% >= 25%
        # floor -> books all three, and the top leg lands in
        # three_odds.
        # 1.50 Tier 1 legs clear the clean-slip lb_ev gate
        # (15 Dec 2026); 1.50^3 = 3.375 books all three.
        top, top_ev = w_fixture(0, edge=12.0, combined=99.0,
                                o15_odds=1.50, o15_imp=66.7)
        f1, f1_ev = w_fixture(1, edge=11.0, combined=98.0,
                              o15_odds=1.50, o15_imp=66.7)
        f2, f2_ev = w_fixture(2, edge=10.0, combined=97.0,
                              o15_odds=1.50, o15_imp=66.7)
        vs = [top, f1, f2]
        vs += [goals_leg(3 + i, combined=90.0 - i, odds=1.30,
                         raw_prob=70.0) for i in range(42)]
        board = slip_builder.build_board(
            vs, self.cfg, events=[top_ev, f1_ev, f2_ev])
        top_id = "sr:match:90000000"
        appearances = [name for name, info in board["slips"].items()
                       if top_id in {v["eventId"] for v in info["legs"]}]
        self.assertEqual(appearances,
                         ["three_odds", "hundred_odds", "thousand_odds",
                          "lottery_ticket", "twenty_thousand_odds",
                          "defensible_10"])
        self.assertEqual(board["exposure"]["max_slips_per_fixture"], 6)
        self.assertEqual(board["exposure"]["counts"][top_id], 6)
        # thousand_odds keeps the leg, and no slip's notes name a cap.
        t3 = board["slips"]["thousand_odds"]
        self.assertIn(top_id, {v["eventId"] for v in t3["legs"]})
        for info in board["slips"].values():
            self.assertFalse(any("nesting cap" in n
                                 for n in info["notes"]))
        # No exposure-cap rebalancing: the leg survives in all six.
        for name in appearances:
            self.assertIn(top_id, {v["eventId"]
                                   for v in board["slips"][name]["legs"]})

    def test_widened_lottery_top_leg_in_six_slips_no_cap(self):
        # 7 Dec 2026, issue #7: the widened lottery takes the top
        # match-result leg too, so it lands in SIX slips — lottery,
        # 100 odds (via the ticket), the 20,000 pool, Defensible 10,
        # Match result 10, AND thousand_odds, which builds last.
        # There is no nesting cap any more (removed 7 Dec 2026,
        # Peter's decision): no slip drops the leg, and the cap is
        # named in no slip's notes. The leg is never removed from the
        # board.
        vs = [make_verdict(0, market="1X2", outcome="Home", odds=1.30,
                           raw_prob=70.0, combined=99.0)]
        vs += [goals_leg(1 + i, combined=90.0 - i, odds=1.30,
                         raw_prob=70.0) for i in range(44)]
        board = slip_builder.build_board(vs, self.cfg)
        top = "sr:match:90000000"
        appearances = [name for name, info in board["slips"].items()
                       if top in {v["eventId"] for v in info["legs"]}]
        self.assertEqual(appearances,
                         ["hundred_odds", "thousand_odds",
                          "lottery_ticket", "twenty_thousand_odds",
                          "defensible_10", "match_result_10"])
        # A leg may reach 6 slips now; exposure is counted, not capped.
        self.assertEqual(board["exposure"]["max_slips_per_fixture"], 6)
        self.assertEqual(board["exposure"]["counts"][top], 6)
        t3 = board["slips"]["thousand_odds"]
        self.assertIn(top, {v["eventId"] for v in t3["legs"]})
        for info in board["slips"].values():
            self.assertFalse(any("nesting cap" in n
                                 for n in info["notes"]))


class TestPreviewData(unittest.TestCase):
    """Golden preview: real 2 Dec morning verdicts joined with NE5's
    full-board goal_verifier output (stub-based audit/story). Read-only.

    Test-change-reason: Peter 16 Dec 2026 09:23 WAT made corners
    default ON; this golden was measured under corners flag OFF
    (8 corners legs ineligible), so pin the explicit kill switch
    to keep the measurement comparable."""

    def setUp(self):
        self._old_corners = os.environ.get("GOAT_BATCHC_CORNERS_NB")
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"

    def tearDown(self):
        if self._old_corners is None:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        else:
            os.environ["GOAT_BATCHC_CORNERS_NB"] = self._old_corners

    @requires_fixture("runs_2026_12_02", "scratch_neural_engine")
    def test_preview_builds_twelve_slips_and_reports_shortfalls(self):
        with open(os.path.join(NE5,
                               "swapped_verdicts_2026-12-02.json")) as f:
            data = json.load(f)
        verdicts = data if isinstance(data, list) else data["verdicts"]
        self.assertEqual(len(verdicts), 184)
        cfg = slip_builder.load_config(CONFIG)
        board = slip_builder.build_board(verdicts, cfg,
                                         regen_time=REGEN_TIME)
        self.assertEqual(list(board["slips"]), APPROVED)
        # C-plus (F-350/F-351): unsupported picks are labels +
        # ranking penalty only, never board-only, so 165 of 184
        # selections are slip-eligible. Ineligible are product /
        # integrity definitions only: 8 corners family while the
        # corners flag is OFF (14 Dec 2026), 6 kicked off,
        # 5 cut-family.
        self.assertTrue(board["swap_fallback"])
        self.assertEqual(board["eligibility"]["eligible"], 165)
        self.assertEqual(board["eligibility"]["ineligible"], 19)
        self.assertEqual(board["eligibility"]["by_reason"], {
            "corners_flag_off": 8,
            "kicked_off": 6,
            "cut_halves_over_0_5": 5})
        # Tier 1 is empty on the preview data: the NE5-era verdicts
        # record no totals best_line (the field did not exist), so no
        # line can be sourced \u2014 fail-closed (NE25).
        self.assertEqual(board["slips"]["three_odds"]["legs"], [])
        # Tier 4 still fills its 40 quota from the clean pool.
        ticket = board["slips"]["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        self.assertIsNone(ticket["shortfall"])
        # Overnight is empty at regen time (early fixtures kicked off).
        self.assertEqual(board["slips"]["overnight"]["legs"], [])
        # No retired slip, one leg per fixture per slip, exposure counted.
        for info in board["slips"].values():
            ids = [v["eventId"] for v in info["legs"]]
            self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
