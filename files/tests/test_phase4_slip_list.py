#!/usr/bin/env python3
"""Phase 4 adopted slip list (10 Dec 2026, Peter, 19:50 WAT).

The adopted list (13 slips when adopted; 14 since goal_rush,
Peter 13 Dec 2026): calibrated edge ranks the top-N slips, story
conviction keeps the odds-target slips, Top 5 is a new provisional
slip, Opp-1 exact-duplicate dedup stays (re-affirmed 11 Dec 2026,
D-21: identical leg sets emit one slip, never a duplicate code),
the 1000-odds cap is
40, Overnight is uncapped, VERIFIER_FLAG legs stay out of slips,
"Daily Top 40" retires as a product name, and Top 20 stays a board
list, never a slip. Thin days ship short with a reason, never pad.
No family quota and no line cap are enforced anywhere.

All Phase 4 behaviour is gated on the Phase 4 flag
(goat_scoring.phase4_price_blind_ranking(), read lazily by
slip_builder._phase4_enabled()): flag OFF boards are byte-identical
to the 13-slip base (top_5 dropped, goal_rush kept). Tests that
need the flag ON patch
slip_builder._phase4_enabled directly — the helper lives in
goat_scoring.py (worker A) and may not have landed yet, so no test
here depends on its env var name.

Run from files/tests: python3 -m unittest test_phase4_slip_list -v
"""
import copy
import json
import os
import sys
import unittest
from unittest import mock

from ci_skip import load_json_file, requires_path

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = "/home/hatch/workspace/daily-runs"
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
LEAGUE_TABLE_PATH = os.path.join(STAGE, "league_base_rates.json")

APPROVED_OFF = ["three_odds", "goal_rush", "hundred_odds", "thousand_odds",
                "lottery_ticket", "twenty_thousand_odds", "defensible_10",
                "match_result_10", "halves_10", "corners_10", "xg_10",
                "nonsenior", "overnight"]
APPROVED_ON = ["three_odds", "goal_rush", "top_5", "hundred_odds", "thousand_odds",
               "lottery_ticket", "twenty_thousand_odds", "defensible_10",
               "match_result_10", "halves_10", "corners_10", "xg_10",
               "nonsenior", "overnight"]


def mk(i, edge=5.0, combined=60.0, odds=1.50, early=False,
       market="Over/Under", outcome="Over 2.5", kickoff="12:00",
       verifier_label=None, league="Synthetic League"):
    """One synthetic eligible verdict. Edge and combined score are
    set independently so the rank-key tests can tell them apart:
    _rank_edge reads score_breakdown['edge'] (falling back to
    value_edge), _rank_combined reads combined_score."""
    verdict = {
        "eventId": "sr:match:910000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": league, "level": "Senior",
        "kickoff_wat": "2026-12-10 %s:00+01:00" % kickoff,
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "odds": odds, "raw_prob": 70.0, "combined_score": combined,
        "confidence": 92, "c_hat": 92.0, "lb_ev": 0.05,
        # ev_value on the c_hat basis, as real verdicts carry.
        "ev_value": round(92.0 * odds - 100.0, 1), "implied_prob": 100.0 / odds,
        "score_breakdown": {"edge": edge, "confidence": 65, "data": 70,
                            "lowvar": 85, "news": 70, "total": combined},
        "value_edge": edge, "thin_data": False,
        "early_pass_done": early, "pivoted": False,
        "specifier": "total=2.5", "market_id": "18",
        "goal_verifier": {
            "action": "KEEP",
            "agreement": {"agree": True, "distance_pts": 1.0,
                          "evidence": "synthetic", "story_pick": None},
            "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": 70.0},
            "reason": "no strong disagreement",
            "swap": None,
        },
    }
    if verifier_label is not None:
        verdict["verifier_label"] = verifier_label
    return verdict


def load_cfg():
    return slip_builder.load_config(CONFIG)


def load_day(day):
    """(verdicts, cfg, league_table) for one recorded day, read-only.
    events.json is NOT loaded: three_odds builds empty with
    events=None, the builder's documented degraded behaviour."""
    verdicts = load_json_file(
        os.path.join(RUNS, day, "verdicts.json"))["verdicts"]
    with open(LEAGUE_TABLE_PATH, encoding="utf-8") as f:
        league_table = json.load(f)
    return verdicts, load_cfg(), league_table


def expected_top_n(eligible, n, cfg=None):
    """The top-n legs by calibrated edge, one per fixture — the
    independent re-derivation the no-cap tests compare against.
    The pool is the main-run senior pool (early-pass and non-senior
    legs belong elsewhere, and cut-family legs are out), replicated
    here from the public predicates so the ranking itself — not the
    pool membership — is what the comparison proves."""
    # F-333: builder ranks haircut copies (family calibration +
    # raw-edge demotion); re-derive on the same copies.
    pool = [slip_builder.haircut_copy(v) for v in eligible]
    if cfg is not None:
        pool = [v for v in pool
                if not v.get("early_pass_done")
                and slip_builder.senior_eligible(v)[0]
                and slip_builder.whitelist_check(v, cfg)[0]]
    # Doctrine: lottery is EV-ranking exempt; re-derive in that
    # category context so the ranker matches the builder.
    slip_builder._DOCTRINE_CATEGORY[0] = "lottery_ticket"
    try:
        ranked = slip_builder._one_leg_per_fixture(
            slip_builder._rank_edge(pool))
    finally:
        slip_builder._DOCTRINE_CATEGORY[0] = None
    return [v["eventId"] for v in ranked[:n]]


class Phase4On:
    """Context manager: run the block with the Phase 4 flag ON (or
    OFF), by patching the builder's flag reader."""

    def __init__(self, on=True):
        self._patch = mock.patch.object(
            slip_builder, "_phase4_enabled", return_value=on)

    def __enter__(self):
        return self._patch.__enter__()

    def __exit__(self, *exc):
        return self._patch.__exit__(*exc)


class TestFlagWiring(unittest.TestCase):
    def test_flag_off_when_helper_absent(self):
        # The Phase 4 helper lives in goat_scoring.py (worker A). A
        # sibling module without it must read as flag OFF, never raise.
        stub = mock.Mock(spec=[])
        with mock.patch.object(slip_builder, "_goat_scoring_sibling",
                               return_value=stub):
            self.assertFalse(slip_builder._phase4_enabled())

    def test_flag_off_is_the_twelve_slip_board(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i) for i in range(10)]
        with Phase4On(False):
            out = slip_builder.build_slips(vs, None, cfg)
        self.assertEqual(list(out), APPROVED_OFF)
        self.assertNotIn("top_5", out)

    def test_flag_on_is_the_thirteen_slip_board(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i) for i in range(10)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        self.assertEqual(list(out), APPROVED_ON)
        self.assertIn("top_5", out)


class TestRankKeys(unittest.TestCase):
    def test_top_n_ranked_by_edge_when_flag_on(self):
        # Leg i has edge i and combined 100-i, so the edge order and
        # the combined order are exact reverses. 12 legs at 2.50: the
        # odds-target slips stop short of the full pool, so the
        # 12-leg Lottery ticket is not an exact duplicate of an
        # earlier slip and the Opp-1 dedup leaves it (and the
        # Defensible 10) alone in both flag states.
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=100.0 - i, odds=2.50)
              for i in range(12)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        # Peter 11 Dec 2026 combined-odds cap 1000: 2.50^7=610 fits,
        # 2.50^8=1526 does not, so Defensible keeps the top 7 in
        # edge order and the drop is counted in the slip notes.
        self.assertEqual(
            [v["eventId"] for v in out["defensible_10"]["legs"]],
            ["sr:match:91000011", "sr:match:91000010",
             "sr:match:91000009", "sr:match:91000008",
             "sr:match:91000007", "sr:match:91000006",
             "sr:match:91000005"])
        self.assertLessEqual(
            slip_builder.combined_odds(out["defensible_10"]["legs"]),
            1000.0)
        # F-307: 20,000 odds now reaches its target with a distinct
        # set instead of duplicating the Lottery ticket, so on this
        # pool no slip is an exact duplicate and dedup empties
        # nothing; the Lottery ticket holds all 12 edge-ranked legs.
        self.assertEqual(
            [v["eventId"] for v in out["lottery_ticket"]["legs"]],
            ["sr:match:91000011", "sr:match:91000010",
             "sr:match:91000009", "sr:match:91000008",
             "sr:match:91000007", "sr:match:91000006",
             "sr:match:91000005", "sr:match:91000004",
             "sr:match:91000003", "sr:match:91000002",
             "sr:match:91000001", "sr:match:91000000"])
        with Phase4On(False):
            out = slip_builder.build_slips(vs, None, cfg)
        self.assertEqual(
            [v["eventId"] for v in out["defensible_10"]["legs"]],
            # cap 1000 also binds flag-OFF: top 7 combined-ranked
            ["sr:match:91000000", "sr:match:91000001",
             "sr:match:91000002", "sr:match:91000003",
             "sr:match:91000004", "sr:match:91000005",
             "sr:match:91000006"])

    def test_odds_target_slips_keep_story_conviction(self):
        cfg = load_cfg()
        for name in ("hundred_odds", "thousand_odds"):
            cat = {c["name"]: c for c in cfg["categories"]}[name]
            self.assertEqual(cat["rank_key"], "story_conviction")
        self.assertEqual(
            {c["name"]: c for c in cfg["categories"]}
            ["three_odds"]["rank_key"], "calibrated_p")

    def test_top_n_categories_carry_edge_with_combined_legacy(self):
        cfg = load_cfg()
        cats = {c["name"]: c for c in cfg["categories"]}
        for name in ("lottery_ticket", "twenty_thousand_odds",
                     "defensible_10", "match_result_10", "halves_10",
                     "corners_10", "xg_10", "nonsenior", "overnight",
                     "top_5"):
            self.assertEqual(cats[name]["rank_key"], "edge", name)
        for name in ("lottery_ticket", "twenty_thousand_odds",
                     "defensible_10", "match_result_10", "halves_10",
                     "corners_10", "xg_10", "nonsenior", "overnight"):
            self.assertEqual(cats[name].get("rank_key_legacy"),
                             "combined_score", name)


class TestTop5(unittest.TestCase):
    def test_builds_five_by_edge_when_flag_on(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i) for i in range(7)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        top5 = out["top_5"]
        self.assertEqual(len(top5["legs"]), 5)
        self.assertEqual([v["eventId"] for v in top5["legs"]],
                         ["sr:match:91000006", "sr:match:91000005",
                          "sr:match:91000004", "sr:match:91000003",
                          "sr:match:91000002"])
        self.assertIsNone(top5["shortfall"])
        self.assertEqual(top5["category"]["display"], "Top 5")
        # Board order: Goal Rush after three_odds, then Top 5.
        self.assertEqual(list(out).index("top_5"),
                         list(out).index("three_odds") + 2)

    def test_ships_short_with_a_reason_never_pads(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i) for i in range(3)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        top5 = out["top_5"]
        self.assertEqual(len(top5["legs"]), 3)
        self.assertIsNotNone(top5["shortfall"])
        self.assertIn("books short", top5["shortfall"])
        self.assertIn("never pads", top5["shortfall"])

    def test_trial_rule_recorded_in_note(self):
        cfg = load_cfg()
        cat = {c["name"]: c for c in cfg["categories"]}["top_5"]
        note = cat["note"]
        self.assertIn("14 scored days", note)
        self.assertIn("twice", note)
        self.assertIn("75%", note)
        self.assertIn("retire", note)


class TestNoCapNoQuota(unittest.TestCase):
    def test_one_family_may_take_the_whole_slip(self):
        # 45 eligible legs, ALL from one family (Over/Under Over 2.5)
        # and one line shape: if any family quota or line cap existed,
        # the ticket could not hold all 40 top legs. Flag ON it must
        # hold exactly the top 40 by edge.
        cfg = load_cfg()
        vs = [mk(i, edge=float(45 - i), combined=float(i), odds=1.50)
              for i in range(45)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
            eligible, _ = slip_builder.eligible_legs(vs, cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        self.assertIsNone(ticket["shortfall"])
        ids = [v["eventId"] for v in ticket["legs"]]
        self.assertEqual(len(ids), len(set(ids)))  # one leg per fixture
        self.assertEqual(ids, expected_top_n(eligible, 40, cfg))
        fams = {v.get("market_family") or v.get("market")
                for v in ticket["legs"]}
        self.assertEqual(fams, {"Over/Under"})

    def test_top40_exact_40_and_unique_per_fixture(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i) for i in range(45)]
        # A duplicated fixture (same eventId, different market) must
        # not appear twice in the ticket.
        dup = mk(0, edge=99.0, combined=1.0, market="1X2",
                 outcome="Home")
        dup["eventId"] = vs[0]["eventId"]
        vs.append(dup)
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        ids = [v["eventId"] for v in ticket["legs"]]
        self.assertEqual(len(ids), len(set(ids)))

    @requires_path("/home/hatch/workspace/daily-runs/2026-12-09/verdicts.json")
    def test_no_cap_on_the_9dec_board(self):
        verdicts, cfg, league_table = load_day("2026-12-09")
        with Phase4On(True):
            out = slip_builder.build_slips(
                verdicts, None, cfg, league_table=league_table)
            eligible, _ = slip_builder.eligible_legs(verdicts, cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        # Doctrine handicap cap (14 Dec audit) may replace excess
        # handicap legs in the top 40 with story-aligned
        # alternatives: membership is top-40 modulo the cap, and
        # handicap share is <=35% or labelled UNMET.
        _hc = sum(1 for v in ticket["legs"]
                  if (v.get("market_family") or "") in (
                      "asian_handicap", "handicap_3way"))
        self.assertTrue(
            _hc <= 14 or any("UNMET" in n for n in ticket["notes"]),
            (_hc, ticket["notes"]))
        self.assertTrue({v["eventId"] for v in ticket["legs"]}
                        <= {v["eventId"] for v in eligible})
        # Peter 11 Dec 2026 cap: Defensible is the longest prefix of
        # the top-10 whose combined odds stay <= 1000.
        _exp = expected_top_n(eligible, 10, cfg)
        _by_id = {v["eventId"]: v for v in eligible}
        _prod, _keep = 1.0, []
        for _eid in _exp:
            if _keep and _prod * float(_by_id[_eid]["odds"]) > 1000.0:
                break
            _prod *= float(_by_id[_eid]["odds"]); _keep.append(_eid)
        # F-333 halves guard may swap excess halves legs after the
        # cap prefix: same length, cap held, halves share capped,
        # every leg eligible. The doctrine 35% handicap cap final
        # pass (14 Dec audit) may then book one short rather than
        # over cap when no story-aligned alternative exists.
        _def = out["defensible_10"]["legs"]
        _notes = " ".join(out["defensible_10"].get("notes") or [])
        if "clean-slip gate" in _notes or \
                "halves cap after clean gate" in _notes:
            # Clean rule softened 16 Dec 2026 (Peter, 16 Dec 09:15 WAT):
            # clean slips exclude legs failing the clean gate;
            # legacy boards ship short rather than padded.
            self.assertLessEqual(len(_def), len(_keep))
            self.assertTrue(all(
                (v.get("lb_ev") or 0)
                + (v.get("p_push") or v.get("p_draw") or 0)
                >= -0.218 for v in _def))
        elif "books short rather than over cap" in _notes:
            self.assertEqual(len(_def), len(_keep) - 1)
            _hc = sum(1 for v in _def
                      if (v.get("market_family") or "") in (
                          "asian_handicap", "handicap_3way"))
            self.assertLessEqual(_hc / len(_def), 0.35)
        else:
            self.assertEqual(len(_def), len(_keep))
        self.assertLessEqual(out["defensible_10"]["combined_odds"] or 0,
                             1000.0)
        # Test-change-reason (16 Dec fill rule): a 1-leg admitted
        # pool ships that leg; halves share cap binds multi-leg.
        if len(_def) > 1:
            self.assertLessEqual(slip_builder.halves_share(_def), 0.5)
        self.assertTrue({v["eventId"] for v in _def}
                        <= {v["eventId"] for v in eligible})
        _top = out["top_5"]["legs"]
        # Clean gate (16 Dec 09:15 WAT): top_5 ships only legs
        # with push-corrected lb_ev >= -0.218, short rather than
        # padded. Point EV does not gate.
        self.assertLessEqual(len(_top), 5)
        self.assertTrue(all((v.get("lb_ev") or 0)
                            + (v.get("p_push") or v.get("p_draw")
                               or 0) >= -0.218
                            for v in _top))
        if len(_top) > 1:
            self.assertLessEqual(slip_builder.halves_share(_top), 0.6)
        self.assertTrue({v["eventId"] for v in _top}
                        <= {v["eventId"] for v in eligible})
        # Model-labelled VERIFIER_FLAG legs are eligible (Phase 5
        # alignment); no HARD-trigger leg anywhere on the board.
        for name, slip in out.items():
            for v in slip["legs"]:
                self.assertIsNone(
                    slip_builder._hard_trigger_of(v, cfg),
                    (name, v["eventId"]))

    @requires_path("/home/hatch/workspace/daily-runs/2026-12-10/verdicts.json")
    def test_no_cap_on_the_10dec_board(self):
        verdicts, cfg, league_table = load_day("2026-12-10")
        with Phase4On(True):
            out = slip_builder.build_slips(
                verdicts, None, cfg, league_table=league_table)
            eligible, _ = slip_builder.eligible_legs(verdicts, cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 40)
        # Doctrine handicap cap (14 Dec audit) may replace excess
        # handicap legs in the top 40 with story-aligned
        # alternatives: membership is top-40 modulo the cap, and
        # handicap share is <=35% or labelled UNMET.
        _hc = sum(1 for v in ticket["legs"]
                  if (v.get("market_family") or "") in (
                      "asian_handicap", "handicap_3way"))
        self.assertTrue(
            _hc <= 14 or any("UNMET" in n for n in ticket["notes"]),
            (_hc, ticket["notes"]))
        self.assertTrue({v["eventId"] for v in ticket["legs"]}
                        <= {v["eventId"] for v in eligible})
        # Peter 11 Dec 2026 cap: Defensible is the longest prefix of
        # the top-10 whose combined odds stay <= 1000.
        _exp = expected_top_n(eligible, 10, cfg)
        _by_id = {v["eventId"]: v for v in eligible}
        _prod, _keep = 1.0, []
        for _eid in _exp:
            if _keep and _prod * float(_by_id[_eid]["odds"]) > 1000.0:
                break
            _prod *= float(_by_id[_eid]["odds"]); _keep.append(_eid)
        # F-333 halves guard may swap excess halves legs after the
        # cap prefix: same length, cap held, halves share capped,
        # every leg eligible. The doctrine 35% handicap cap final
        # pass (14 Dec audit) may then book one short rather than
        # over cap when no story-aligned alternative exists.
        _def = out["defensible_10"]["legs"]
        _notes = " ".join(out["defensible_10"].get("notes") or [])
        if "clean-slip gate" in _notes or \
                "halves cap after clean gate" in _notes:
            # Clean rule softened 16 Dec 2026 (Peter, 16 Dec 09:15 WAT):
            # clean slips exclude legs failing the clean gate;
            # legacy boards ship short rather than padded.
            self.assertLessEqual(len(_def), len(_keep))
            self.assertTrue(all(
                (v.get("lb_ev") or 0)
                + (v.get("p_push") or v.get("p_draw") or 0)
                >= -0.218 for v in _def))
        elif "books short rather than over cap" in _notes:
            self.assertEqual(len(_def), len(_keep) - 1)
            _hc = sum(1 for v in _def
                      if (v.get("market_family") or "") in (
                          "asian_handicap", "handicap_3way"))
            self.assertLessEqual(_hc / len(_def), 0.35)
        else:
            self.assertEqual(len(_def), len(_keep))
        self.assertLessEqual(out["defensible_10"]["combined_odds"] or 0,
                             1000.0)
        self.assertLessEqual(slip_builder.halves_share(_def), 0.5)
        self.assertTrue({v["eventId"] for v in _def}
                        <= {v["eventId"] for v in eligible})
        for name, slip in out.items():
            for v in slip["legs"]:
                self.assertIsNone(
                    slip_builder._hard_trigger_of(v, cfg),
                    (name, v["eventId"]))


class TestThinDay(unittest.TestCase):
    def test_lottery_books_short_with_a_reason(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i) for i in range(25)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        ticket = out["lottery_ticket"]
        self.assertEqual(len(ticket["legs"]), 25)
        self.assertIsNotNone(ticket["shortfall"])
        self.assertIn("books short", ticket["shortfall"])
        self.assertIn("never pads", ticket["shortfall"])


class TestOvernightUncapped(unittest.TestCase):
    def test_takes_all_early_legs_when_flag_on(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i, early=True,
                 kickoff="02:00") for i in range(10)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        self.assertEqual(len(out["overnight"]["legs"]), 10)
        self.assertEqual(
            {c["name"]: c for c in cfg["categories"]}
            ["overnight"]["build"]["n"], 40)

    def test_old_n6_when_flag_off(self):
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i, early=True,
                 kickoff="02:00") for i in range(10)]
        with Phase4On(False):
            out = slip_builder.build_slips(vs, None, cfg)
        self.assertEqual(len(out["overnight"]["legs"]), 6)


class TestVerifierFlag(unittest.TestCase):
    def test_flagged_leg_labelled_eligible_when_flag_on(self):
        # Phase 5 alignment (11 Dec 2026): VERIFIER_FLAG alone never
        # excludes — only a hard trigger does, flag ON or OFF.
        cfg = load_cfg()
        flagged = mk(1, verifier_label="VERIFIER_FLAG")
        for on in (True, False):
            with Phase4On(on):
                ok, reason = slip_builder.eligibility(flagged, cfg)
            self.assertTrue(ok, reason)
        # C-plus (F-350/F-351): even a hard M1 trigger is a
        # ranking-penalty label, never exclusion, flag ON or OFF.
        hard = mk(2, verifier_label="VERIFIER_FLAG")
        hard["goal_verifier"]["action"] = "KEEP_LABELLED"
        hard["goal_verifier"]["trigger"] = "M1"
        hard["goal_verifier"]["reason"] = "M1: synthetic hard"
        with Phase4On(True):
            ok, reason = slip_builder.eligibility(hard, cfg)
        self.assertTrue(ok, reason)

    def test_flagged_leg_ranked_last_on_flag_on_slips(self):
        # C-plus: a hard-flagged leg still makes slips, penalty-
        # ranked behind clean legs (never fenced off).
        cfg = load_cfg()
        hard = mk(1, verifier_label="VERIFIER_FLAG")
        hard["goal_verifier"]["action"] = "KEEP_LABELLED"
        hard["goal_verifier"]["trigger"] = "M1"
        hard["goal_verifier"]["reason"] = "M1: synthetic hard"
        vs = [hard, mk(2), mk(3)]
        with Phase4On(True):
            out = slip_builder.build_slips(vs, None, cfg)
        top = [v["eventId"] for v in out["top_5"]["legs"]]
        self.assertEqual(top[-1], "sr:match:91000001")


class TestDedupRemoved(unittest.TestCase):
    def test_identical_sets_survive_when_flag_on(self):
        # D-21 re-affirmed 11 Dec 2026: identical leg sets emit one
        # slip, flag ON or OFF. On a 5-leg pool hundred_odds is
        # first in board order among the identical slips and keeps
        # its legs; lottery and 20,000 odds are marked duplicates.
        cfg = load_cfg()
        vs = [mk(i, edge=float(i), combined=90.0 - i, odds=1.50)
              for i in range(5)]
        for on, keeper in ((True, "top_5"), (False, "hundred_odds")):
            with Phase4On(on):
                out = slip_builder.build_slips(
                    [dict(v) for v in vs], None, cfg)
            self.assertEqual(len(out[keeper]["legs"]), 5)
            self.assertEqual(out["lottery_ticket"]["legs"], [])
            self.assertEqual(out["twenty_thousand_odds"]["legs"], [])
            self.assertEqual(
                out["twenty_thousand_odds"]["duplicate_of"], keeper)


class TestNames(unittest.TestCase):
    def test_no_daily_top_40_product_name(self):
        with open(CONFIG, encoding="utf-8") as f:
            raw = f.read()
        self.assertNotIn("Daily Top 40", raw)
        self.assertNotIn("daily_top_40", raw)
        cfg = json.loads(raw)
        displays = [c["display"] for c in cfg["categories"]]
        self.assertNotIn("Daily Top 40", displays)
        self.assertIn("Lottery ticket", displays)

    def test_top_20_is_not_a_slip(self):
        cfg = load_cfg()
        names = slip_builder.category_names(cfg)
        self.assertNotIn("top_20", names)
        self.assertNotIn("top20", names)
        with Phase4On(True):
            out = slip_builder.build_slips([mk(1)], None, cfg)
        self.assertNotIn("top_20", out)
        self.assertNotIn("top20", out)


class TestCapsAndNotes(unittest.TestCase):
    def test_thousand_odds_cap_is_40_not_25(self):
        cfg = load_cfg()
        cat = {c["name"]: c for c in cfg["categories"]}["thousand_odds"]
        self.assertEqual(cat["build"]["cap"], 40)
        self.assertEqual(cat["max_legs"], 40)
        self.assertIn("Hard cap 40 legs", cat["note"])
        self.assertNotIn("25 legs", cat["note"])

    def test_provisional_verdict_rules_recorded(self):
        cfg = load_cfg()
        cats = {c["name"]: c for c in cfg["categories"]}
        corners = cats["corners_10"]["note"]
        self.assertIn("Phase 2", corners)
        self.assertIn("7 scored days", corners)
        self.assertIn("under 3 legs", corners)
        xg = cats["xg_10"]["note"]
        self.assertIn("xG wires", xg)
        self.assertIn("7 scored days", xg)
        self.assertIn("Defensible 10", xg)
        three = cats["three_odds"]["note"]
        self.assertIn("first scored outcome", three)


if __name__ == "__main__":
    unittest.main()
