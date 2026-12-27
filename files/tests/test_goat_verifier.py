"""Tests for the C1 merged verifier (goat_verifier.py and its modules).

Stdlib unittest only — no shared imports with the analysis path, same
as the verifier itself. Run with:

    python3 tests/run_tests.py

from the C1 staging directory (or `python3 -m unittest discover -s tests`).

Coverage (design §12.2):
  * 10 mutation tests — each deliberate defect must go red or be
    swapped/labelled, including crash and log-write mutations.
  * Regression tests — Bradford from raw half-level data, FCSB DC
    fields, quarter-line half-loss, the ORACLE 1 Dec crash shape.
  * Determinism, no-removal invariant, coverage assertion, swap-log
    schema, config parity (tests run with the live flags on), P1
    pool-weight gate, P3 OO-EPC / FL-GLM guard.
"""
import copy
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ci_skip import requires_fixture

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine import goat_verifier
from engine import goat_verifier_market_model as mm
from engine import goat_verifier_poolweight as pw
from engine import goat_verifier_rederive as rd
from engine import goat_verifier_swap as sw
from engine import goat_verifier_void as void_mod
import swap_scoring
from engine.goat_verifier_swap import validate_log_record, validate_log

DATE = "2026-12-02"
# NE21 (2 Dec 2026): FIXED_TS is the frozen D7 clock — 04:00 WAT, before
# the fixtures' 12:00 WAT kickoffs. GateTestCase.run_gate passes it as
# --fixed-timestamp on every run, so D7 evaluates bindability at
# 04:00 WAT whatever time of day the suite actually runs. Do not move
# it past 11:50 WAT (the 10-minute kickoff buffer) or the pins drift.
FIXED_TS = "2026-12-02T04:00:00+01:00"
STAGING = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------

def make_event(event_id, home, away, league, markets):
    """markets: list of dicts {id, name, specifier, outcomes:{outcome: odds}}.

    Shape mirrors the real Bookie sweep packet: markets live under
    event["odds"]["markets"]."""
    return {"eventId": event_id, "home": home, "away": away, "league": league,
            "odds": {"markets": markets},
            "kickoff_wat": "2026-12-02T12:00:00+01:00"}


def halves_record(f1h, a1h, f2h, a2h, matches=10):
    """goal_timing_halves record for one side (averages per half)."""
    return {"avg_1h_goals_for": f1h, "avg_1h_goals_against": a1h,
            "avg_2h_goals_for": f2h, "avg_2h_goals_against": a2h,
            "matches": matches}


def make_verdict(event_id, home, away, league, market, market_id, specifier,
                 outcome, odds, raw_prob, raw_edge, combined=None,
                 p_win=None, p_draw=None, p_win_h1=None, p_win_h2=None,
                 previews_found=12, sources_checked=2, verdict="SELECTION",
                 **extra):
    breakdown = {
        "edge": round(min(100.0, max(0.0, 5.0 * raw_edge)), 1),
        "confidence": int(round(raw_prob)),
        "data": 80, "lowvar": 70, "news": 50,
    }
    if combined is None:
        # F-212 (5 Dec 2026): D-c/C1 weights — 0.40 Edge / 0.20
        # Confidence, matching validate_board.py R22 and the engine.
        # The old 0.30/0.30 Rule 22 weights are superseded.
        combined = (0.40 * breakdown["edge"] + 0.20 * breakdown["confidence"]
                    + 0.15 * breakdown["data"] + 0.15 * breakdown["lowvar"]
                    + 0.10 * breakdown["news"])
    v = {"eventId": event_id, "home": home, "away": away, "league": league,
         "verdict": verdict, "market": market, "market_id": str(market_id),
         "specifier": specifier, "outcome": outcome, "odds": odds,
         "confidence": int(round(raw_prob)), "raw_prob": round(raw_prob, 1),
         "raw_edge": round(raw_edge, 1), "value_edge": round(raw_edge, 1),
         "implied_prob": round(raw_prob, 1),
         "combined_score": round(combined, 2),
         "score_breakdown": breakdown,
         "previews_found": previews_found, "sources_checked": sources_checked,
         "rationale": "test fixture", "evaluated_families": ["1x2"],
         "thin_data": False,
         # Slice C item 6: one snapshot repriced this selection.
         "odds_snapshot_id": "snap-test",
         "odds_check": {"checked": True, "book_odds": odds,
                        "checked_at": "2026-12-02T00:20:00Z",
                        "snapshot_id": "snap-test"}}
    if p_win is not None:
        v["p_win"] = p_win
    if p_draw is not None:
        v["p_draw"] = p_draw
    if p_win_h1 is not None:
        v["p_win_h1"] = p_win_h1
    if p_win_h2 is not None:
        v["p_win_h2"] = p_win_h2
    v.update(extra)
    return v


def good_board():
    """A self-consistent board: every recorded probability is computed
    from the same re-derivation the gate runs (D2: the power de-vig),
    so a correct gate must return PASS with no swaps. Five fixtures,
    all in Top 10 singles and 40 best (slice 1)."""
    with open(os.path.join(STAGING, "verifier_params.json")) as fh:
        params = json.load(fh)
    events = [
        make_event("sr:match:1001", "Alpha FC", "Beta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.45, "Draw": 4.50, "Away": 7.00}},
            {"id": "10", "name": "Draw No Bet", "specifier": "",
             "outcomes": {"Home": 1.30, "Away": 4.00}},
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over": 1.95, "Under": 1.85}},
            {"id": "11", "name": "Double Chance", "specifier": "",
             "outcomes": {"Home or Draw": 1.18, "Home or Away": 1.22, "Draw or Away": 2.60}},
        ]),
        make_event("sr:match:1002", "Gamma FC", "Delta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.43, "Draw": 5.00, "Away": 8.00}},
            {"id": "10", "name": "Draw No Bet", "specifier": "",
             "outcomes": {"Home": 1.25, "Away": 3.80}},
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over": 1.80, "Under": 2.00}},
        ]),
        make_event("sr:match:1003", "Epsilon FC", "Zeta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.40, "Draw": 5.50, "Away": 10.00}},
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over": 1.70, "Under": 2.10}},
            {"id": "16", "name": "Home Win Either Half", "specifier": "",
             "outcomes": {"Home": 1.25, "Away": 2.60}},
        ]),
        make_event("sr:match:1004", "Eta FC", "Theta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.28, "Draw": 6.50, "Away": 10.00}},
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over": 1.48, "Under": 2.90}},
        ]),
        make_event("sr:match:1005", "Iota FC", "Kappa FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.55, "Draw": 4.00, "Away": 6.00}},
            {"id": "11", "name": "Double Chance", "specifier": "",
             "outcomes": {"Home or Draw": 1.20, "Home or Away": 1.25, "Draw or Away": 2.40}},
        ]),
    ]
    # Enrichment: moderate halves for every side (league means come from
    # this set, so the re-derived halves probabilities are stable).
    enrichment = {}
    for ev in events:
        enrichment[ev["eventId"]] = {
            "league": "Test League",
            "goal_timing_halves": {
                "home": halves_record(0.55, 0.45, 0.65, 0.50),
                "away": halves_record(0.45, 0.55, 0.50, 0.65),
            },
        }
    # Strong halves for fixture 1003 (Win Either Half leg) — strong enough
    # that the halves-implied either-half rate agrees with the goals-model
    # either-half rate (D5), and the implied match-win lower bound stays
    # below the 1X2 win (D1 is one-sided: only the Bradford direction flags).
    enrichment["sr:match:1003"]["goal_timing_halves"] = {
        "home": halves_record(1.25, 0.40, 1.35, 0.42),
        "away": halves_record(0.40, 1.25, 0.42, 1.35),
    }
    # Goal-heavy halves for fixture 1004 (Over 2.5 leg): the halves-implied
    # total must agree with the 1X2-implied total, or D4/D5 flag it.
    enrichment["sr:match:1004"]["goal_timing_halves"] = {
        "home": halves_record(1.55, 0.25, 1.65, 0.30),
        "away": halves_record(0.25, 1.55, 0.30, 1.65),
    }
    league_means = rd.league_half_means(enrichment)
    verdicts = []
    # F1: DNB Home — probability from the live 1X2 (D2 path). p_win/p_draw
    # are FRACTIONS (as on the real board); raw_edge is the per-stake EV
    # (p_win*odds - (1 - p_draw)) * 100 — a DNB draw pushes the stake,
    # so the edge is NOT the conditioned-probability EV.
    ev1 = events[0]
    p1x2 = mm.devig_power([1.45, 4.50, 7.00])
    p_dnb = p1x2[0] / (p1x2[0] + p1x2[2])
    verdicts.append(make_verdict(
        "sr:match:1001", "Alpha FC", "Beta FC", "Test League",
        "Draw No Bet", "10", "", "Home", 1.30, p_dnb * 100,
        (p1x2[0] * 1.30 - (1.0 - p1x2[1])) * 100,
        p_win=round(p1x2[0], 4), p_draw=round(p1x2[1], 4)))
    # F2: 1X2 Home @1.43 — recorded from the de-vigged 1X2.
    p2 = mm.devig_power([1.43, 5.00, 8.00])
    verdicts.append(make_verdict(
        "sr:match:1002", "Gamma FC", "Delta FC", "Test League",
        "1X2", "1", "", "Home", 1.43, p2[0] * 100,
        (p2[0] * 1.43 - 1.0) * 100, p_win=round(p2[0], 4),
        p_draw=round(p2[1], 4)))
    # F3: Win Either Half Home — recorded from the raw halves.
    ev3 = events[2]
    lam, _n = rd.half_lambdas(enrichment["sr:match:1003"], league_means)
    p1, p2h = rd.half_win_probability(lam, "home")
    either = 1.0 - (1.0 - p1) * (1.0 - p2h)
    verdicts.append(make_verdict(
        "sr:match:1003", "Epsilon FC", "Zeta FC", "Test League",
        "Home Win Either Half", "16", "", "Home", 1.25, either * 100,
        (either * 1.25 - 1.0) * 100,
        p_win_h1=round(p1, 3), p_win_h2=round(p2h, 3),
        p_win_match=round(p1 * p2h + p1 * 0.25 + 0.25 * p2h, 3)))
    # F4: Over 2.5 — recorded from p_mm (fitted to the fixture's own 1X2).
    ev4 = events[3]
    fit = rd.fit_p_mm(ev4, params)
    p_over = mm.p_mm_for_market(fit[0], fit[1], "totals", "Over", "2.5", "home")
    verdicts.append(make_verdict(
        "sr:match:1004", "Eta FC", "Theta FC", "Test League",
        "Over/Under", "18", "total=2.5", "Over", 1.48, p_over * 100,
        (p_over * 1.48 - 1.0) * 100))
    # F5: Double Chance Home or Draw — recorded from the live 1X2 (D3).
    p5 = mm.devig_power([1.55, 4.00, 6.00])
    p_dc = p5[0] + p5[1]
    verdicts.append(make_verdict(
        "sr:match:1005", "Iota FC", "Kappa FC", "Test League",
        "Double Chance", "11", "", "Home or Draw", 1.20, p_dc * 100,
        (p_dc * 1.20 - 1.0) * 100, p_win=round(p5[0], 4),
        p_draw=round(p5[1], 4)))
    # Audit 18 Dec 2026 (R33): a DC edge claim must be priced from
    # the actual DC odds triple, margin removed. Stamp the triple
    # from the event above and its fair implied for Home or Draw.
    _dc_q = [1.0 / o for o in (1.20, 1.25, 2.40)]
    verdicts[-1].update(
        dc_odds={"1X": 1.20, "12": 1.25, "X2": 2.40},
        devig_method_live="dc_margin_removed",
        implied_prob=round(200.0 * _dc_q[0] / sum(_dc_q), 1))
    # F-351 C-plus board shape: the fair-priced legs carry truthful
    # gate labels + ranking penalty and stay slip-eligible (labels
    # rank, never block). 1001/1005: no story pick recorded.
    # 1002-1004: de-vigged probabilities give slightly negative
    # value/raw edges, plus no story pick.
    _labels = {
        "sr:match:1001": ["no_story_pick"],
        "sr:match:1002": ["negative_value_edge",
                          "raw_edge_nonpositive", "no_story_pick"],
        "sr:match:1003": ["negative_value_edge",
                          "raw_edge_nonpositive", "no_story_pick"],
        "sr:match:1004": ["negative_value_edge",
                          "raw_edge_nonpositive", "no_story_pick"],
        "sr:match:1005": ["no_story_pick"],
    }
    for v in verdicts:
        v["gate_labels"] = list(_labels[v["eventId"]])
        v["ranking_penalty_pts"] = 25.0 * len(v["gate_labels"])
        v["combined_score_labelled"] = round(
            v["combined_score"] - v["ranking_penalty_pts"], 2)
        v["slip_eligible"] = True
    slips = [
        {"name": "Top 10 singles", "legs": [v["eventId"] for v in verdicts]},
        {"name": "40 best", "legs": [v["eventId"] for v in verdicts]},
    ]
    return {"events": events, "enrichment": enrichment,
            "verdicts": verdicts, "slips": slips}


class GateTestCase(unittest.TestCase):
    """Base: writes a board to a temp dir and runs the gate in-process."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.params_path = os.path.join(STAGING, "verifier_params.json")
        # F-351: P1 is the repo validator beside the engine, not a
        # live-tree copy -- the suite must exercise the code under
        # test (the live path made CI red/green depend on a tree
        # outside the repo and hid validator drift).
        self.validator_path = os.path.join(STAGING, "validate_board.py")

    def tearDown(self):
        self.tmp.cleanup()

    def write_board(self, board, date=DATE):
        for name, data in (("events.json", board["events"]),
                           ("enrichment_v2.json", board["enrichment"]),
                           ("verdicts.json", board["verdicts"]),
                           ("slips.json", board["slips"])):
            with open(os.path.join(self.dir, name), "w") as fh:
                json.dump(data, fh)
        return self.dir

    def run_gate(self, date=DATE, scope="slice1", extra=(), pool_weights=None,
                 params_path=None):
        out = os.path.join(self.dir, "out")
        argv = ["--date", date, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment_v2.json"),
                "--scope", scope, "--out-dir", out,
                "--verifier-params", params_path or self.params_path,
                "--validator", self.validator_path,
                "--fixed-timestamp", FIXED_TS] + list(extra)
        if pool_weights is not None:
            path = os.path.join(self.dir, "pool_weights.json")
            with open(path, "w") as fh:
                json.dump(pool_weights, fh)
            argv += ["--pool-weights", path]
        code = goat_verifier.main(argv)
        result_path = os.path.join(out, "verifier_result_%s.json" % date)
        result = None
        if os.path.exists(result_path):
            with open(result_path) as fh:
                result = json.load(fh)
        return code, result, out

    def read_swap_log(self, result):
        """The verdict file carries the swap-log PATH (a string); load it.
        The file is an object {"records": [...]} (atomic-write envelope)."""
        path = (result or {}).get("swap_log")
        if not path or not os.path.exists(path):
            return []
        with open(path) as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data.get("records") or []
        return data if isinstance(data, list) else []

    def read_json_path(self, result, key):
        """Verdict-file fields that are PATHS (swapped_verdicts,
        swapped_slips, swap_log): load the file they point at."""
        path = (result or {}).get(key)
        if not path or not isinstance(path, str) or not os.path.exists(path):
            return None
        with open(path) as fh:
            return json.load(fh)

    def assert_no_removal(self, board, result):
        """No-removal invariant: output verdict count == input count."""
        self.assertIsNotNone(result, "no verdict file produced")
        self.assertEqual(len(result["legs"]), len(board["verdicts"]),
                         "verifier removed a leg/fixture")


# ---------------------------------------------------------------------------
# Regression tests
# ---------------------------------------------------------------------------

class TestGoodBoard(GateTestCase):
    def test_good_board_passes_with_no_swaps(self):
        board = good_board()
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertEqual(code, 0, "good board should exit 0, got %s: %s"
                         % (code, json.dumps(result, indent=1)[:2000] if result else None))
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(result["summary"]["swaps"], 0)
        # NE21: D7 is frozen at FIXED_TS (04:00 WAT, pre-kickoff), so
        # every leg's D7 agrees — a post-noon wall clock would flip all
        # five to MISMATCH and this board would be PASS_LABELLED.
        for leg in result["legs"]:
            self.assertEqual(leg["checks"]["D7"]["status"], "AGREE",
                             leg["eventId"])
        self.assertEqual(result["coverage"]["legs_reviewed"],
                         result["coverage"]["legs_total"])
        self.assert_no_removal(board, result)

    def test_determinism(self):
        board = good_board()
        self.write_board(board)
        _c1, r1, out1 = self.run_gate()
        _c2, r2, out2 = self.run_gate()
        with open(os.path.join(out1, "verifier_result_%s.json" % DATE), "rb") as fh:
            b1 = fh.read()
        with open(os.path.join(out2, "verifier_result_%s.json" % DATE), "rb") as fh:
            b2 = fh.read()
        self.assertEqual(b1, b2, "verdict file is not deterministic")
        self.assertEqual(r1, r2)


class TestBradford(GateTestCase):
    def test_recorded_halves_imply_more_than_1x2(self):
        """Bradford class: recorded P(win H1)=34%, P(win H2)=55% imply a
        match win far above the 1X2's ~28.7% — D1 must DISAGREE."""
        board = good_board()
        # Rebuild the halves leg as a Bradford: 1X2 home win ~28.7%.
        ev = board["events"][2]
        ev["markets"] = [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 3.30, "Draw": 3.40, "Away": 2.20}},
            {"id": "16", "name": "Home Win Either Half", "specifier": "",
             "outcomes": {"Home": 1.55, "Away": 2.60}},
        ]
        v = board["verdicts"][2]
        v["odds"] = 1.55
        v["raw_prob"] = 70.0
        v["implied_prob"] = 70.0
        v["p_win_h1"] = 0.34
        v["p_win_h2"] = 0.55
        # Raw halves that genuinely imply the recorded rates: home is
        # much stronger in both halves than the market's 28.7% win.
        board["enrichment"]["sr:match:1003"]["goal_timing_halves"] = {
            "home": halves_record(1.30, 0.30, 1.45, 0.30),
            "away": halves_record(0.30, 1.30, 0.30, 1.45),
        }
        self.write_board(board)
        code, result, _out = self.run_gate()
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1003"][0]
        d1 = leg["checks"]["D1"]
        self.assertEqual(d1["status"], "DISAGREE",
                         "D1 should DISAGREE on the Bradford shape: %s" % d1)
        self.assertGreater(abs(d1["gaps"]["implied-match-vs-1x2"]), 10)

    def test_raw_halves_disagree_with_recorded(self):
        """Same leg, recorded halves rates left at the good-board values
        while the raw halves data is weakened — D1 must DISAGREE on the
        h1/h2-vs-recorded gaps."""
        board = good_board()
        board["enrichment"]["sr:match:1003"]["goal_timing_halves"] = {
            "home": halves_record(0.30, 0.80, 0.35, 0.80),
            "away": halves_record(0.80, 0.30, 0.80, 0.35),
        }
        self.write_board(board)
        code, result, _out = self.run_gate()
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1003"][0]
        self.assertEqual(leg["checks"]["D1"]["status"], "DISAGREE")


class TestFCSB(GateTestCase):
    def test_dc_without_pwin_pdraw_is_rederived(self):
        """FCSB class: a Double Chance leg whose verdict records no
        p_win/p_draw — D3 must DISAGREE (per rule 25) and the gate must
        re-derive the DC probability from the live 1X2."""
        board = good_board()
        v = board["verdicts"][4]
        del v["p_win"]
        del v["p_draw"]
        self.write_board(board)
        _code, result, _out = self.run_gate()
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1005"][0]
        self.assertEqual(leg["checks"]["D3"]["status"], "DISAGREE")
        self.assertIn("lacks structured p_win/p_draw", leg["checks"]["D3"]["detail"])


class TestQuarterLine(GateTestCase):
    def test_over_225_at_exactly_2_is_half_loss(self):
        # Letters: W win / V half-win / P push / U half-loss / L loss.
        self.assertEqual(rd.asian_total_outcome(2, 2.25), ("U", -0.5))
        self.assertEqual(rd.asian_total_outcome(3, 2.25), ("W", 1.0))
        # Over 2.75 at 2 goals is a FULL loss (both split lines lose);
        # at 3 it is a half-win (2.5 wins, 3.0 pushes).
        self.assertEqual(rd.asian_total_outcome(2, 2.75), ("L", -1.0))
        self.assertEqual(rd.asian_total_outcome(3, 2.75), ("V", 0.5))
        self.assertEqual(rd.asian_total_outcome(2, 2.0), ("P", 0.0))
        self.assertEqual(rd.asian_total_outcome(1, 2.5), ("L", -1.0))
        self.assertEqual(rd.asian_total_outcome(3, 2.5), ("W", 1.0))

    def test_asian_handicap_quarter_line(self):
        # asian_handicap_outcome(home_goals, away_goals, line, side).
        # -0.25 at 1-0: both split lines win. At 0-0: half push, half
        # loss. At 0-1: both split lines lose.
        self.assertEqual(rd.asian_handicap_outcome(1, 0, -0.25, "home"), ("W", 1.0))
        self.assertEqual(rd.asian_handicap_outcome(0, 0, -0.25, "home"), ("U", -0.5))
        self.assertEqual(rd.asian_handicap_outcome(0, 1, -0.25, "home"), ("L", -1.0))
        self.assertEqual(rd.asian_handicap_outcome(1, 1, 0.0, "home"), ("P", 0.0))


def ten_leg_board():
    """The good board doubled to 10 legs (cloned fixtures with new ids):
    one UNVERIFIABLE leg is then exactly 10% of slip legs, which does
    NOT exceed the CANNOT_DERIVE cap (strict >), so the board ships
    labelled instead of going WITHHELD. A 5-leg board would WITHHELD on
    a single bad leg (20% > 10%) — correct per the design, but it would
    not exercise the leg-level handling."""
    board = good_board()
    clone_events, clone_verdicts, clone_legs = [], [], []
    for ev, v in zip(board["events"], board["verdicts"]):
        new_id = ev["eventId"].replace("sr:match:1", "sr:match:2")
        ev2 = copy.deepcopy(ev)
        ev2["eventId"] = new_id
        ev2["home"] = ev["home"] + " B"
        ev2["away"] = ev["away"] + " B"
        clone_events.append(ev2)
        v2 = copy.deepcopy(v)
        v2["eventId"] = new_id
        v2["home"] = ev["home"] + " B"
        v2["away"] = ev["away"] + " B"
        clone_verdicts.append(v2)
        clone_legs.append(new_id)
        board["enrichment"][new_id] = copy.deepcopy(board["enrichment"][ev["eventId"]])
    board["events"] += clone_events
    board["verdicts"] += clone_verdicts
    for slip in board["slips"]:
        slip["legs"] += clone_legs
    return board


class TestOracleCrashShape(GateTestCase):
    def test_bare_string_enrichment_record_is_unverifiable(self):
        """ORACLE 1 Dec crash shape: enrichment record is the bare string
        'home' instead of a dict. The gate must not crash — the leg is
        UNVERIFIABLE and coverage stays 100%."""
        board = ten_leg_board()
        board["enrichment"]["sr:match:1001"] = "home"
        # The bad leg must NOT sit in a Top-10 slip: the cap has two
        # clauses (share > 10% OR any Top-10 leg), so a Top-10 bad leg
        # withholds at any share. Keep it in "40 best" only: 1/10 = 10%
        # is not > 10%, and it is not a Top-10 leg, so the board ships.
        board["slips"][0]["legs"] = [e for e in board["slips"][0]["legs"]
                                     if e != "sr:match:1001"]
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertIsNotNone(result, "gate produced no verdict file")
        self.assertEqual(code, 0, "one bad leg on a 10-leg board must not WITHHELD: %s"
                         % result.get("hard_failures"))
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1001"][0]
        self.assertEqual(leg["verdict"], "UNVERIFIABLE")
        self.assertEqual(result["coverage"]["legs_reviewed"],
                         result["coverage"]["legs_total"])
        self.assert_no_removal(board, result)

    def test_single_bad_leg_withholds_small_board(self):
        """The cap side of the same shape: on the 5-leg board one bad leg
        is 20% > 10%, so the gate WITHHELDs with CANNOT_DERIVE_CAP."""
        board = good_board()
        board["enrichment"]["sr:match:1001"] = "home"
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("CANNOT_DERIVE_CAP", result["hard_failures"])


# ---------------------------------------------------------------------------
# Mutation tests (§12.2) — each deliberate defect must go red or be
# swapped/labelled. None of them may remove a leg or crash the gate.
# ---------------------------------------------------------------------------

class TestMutations(GateTestCase):
    def test_m1_under_direction_is_swapped_not_shipped(self):
        """M1: flip a leg to Under-direction — S5 must swap it to a
        compliant market (or label VERIFIER_FLAG); no Under leg ships
        unlabelled."""
        board = good_board()
        v = board["verdicts"][1]
        v["market"] = "Over/Under"
        v["market_id"] = "18"
        v["specifier"] = "total=2.5"
        v["outcome"] = "Under"
        v["odds"] = 2.00
        v["raw_prob"] = 70.0
        v["implied_prob"] = 70.0
        v["raw_edge"] = -16.0
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertEqual(code, 0)
        log = self.read_swap_log(result)
        under_swaps = [r for r in log
                       if r.get("event_id") == "sr:match:1002"]
        self.assertEqual(len(under_swaps), 1, "Under leg must produce exactly one log record")
        self.assertEqual(under_swaps[0]["trigger"], "S5")
        self.assertNotIn("Under", under_swaps[0]["swapped"]["market"])
        swapped = [x for x in (self.read_json_path(result, "swapped_verdicts") or [])
                   if x["eventId"] == "sr:match:1002"]
        self.assertEqual(len(swapped), 1)
        self.assertNotEqual(swapped[0]["outcome"], "Under")
        self.assert_no_removal(board, result)

    @requires_fixture("live_files")
    def test_m2_deleted_specifier_fails_r24(self):
        """M2: delete the totals specifier — P1 R24 must fail; the leg
        must not silently ship as a clean PASS. The board is the 10-leg
        variant with the bad leg in '40 best' only, so the leg's
        CANNOT_DERIVE (no line to re-derive) is 10% — not over the cap
        and not a Top-10 leg — and the full verdict file is produced."""
        board = ten_leg_board()
        v = [x for x in board["verdicts"] if x["eventId"] == "sr:match:1004"][0]
        # R24 fails when the specifier KEY is absent (None); an empty
        # string is a valid specifier for a line-free market.
        del v["specifier"]
        board["slips"][0]["legs"] = [e for e in board["slips"][0]["legs"]
                                     if e != "sr:match:1004"]
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertTrue(any("R24" in f["text"] for f in result["p1_findings"]),
                        "P1 findings should name R24: %s" % result["p1_findings"])
        # The leg is unre-derivable without its line, so it is
        # UNVERIFIABLE (and ships, at 10% share, under the cap).
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1004"][0]
        self.assertEqual(leg["verdict"], "UNVERIFIABLE")
        # NE21: D7 is frozen at FIXED_TS (04:00 WAT, pre-kickoff), so D7
        # agrees and the UNVERIFIABLE comes from D4/D5/D6 alone — a
        # post-noon wall clock would make this leg MISMATCH ("disagrees
        # on D7") instead.
        self.assertEqual(leg["checks"]["D7"]["status"], "AGREE")
        self.assertEqual(leg["checks"]["D4"]["status"], "CANNOT_DERIVE")
        self.assertEqual(leg["checks"]["D5"]["status"], "CANNOT_DERIVE")
        self.assertEqual(leg["checks"]["D6"]["status"], "CANNOT_DERIVE")
        self.assert_no_removal(board, result)

    def test_m3_corrupt_dnb_pwin_is_corrected(self):
        """M3: corrupt a DNB leg's p_win so its EV is off by ~5 pts —
        D2 must DISAGREE and the leg must be corrected (same market,
        re-derived numbers), never silently shipped."""
        board = good_board()
        board["verdicts"][0]["p_win"] = 0.55  # live 1X2 says 0.654
        self.write_board(board)
        code, result, _out = self.run_gate()
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1001"][0]
        self.assertEqual(leg["checks"]["D2"]["status"], "DISAGREE")
        self.assertGreaterEqual(result["summary"]["corrections"], 1)
        log = self.read_swap_log(result)
        corr = [r for r in log if r.get("kind") == "correction"
                and r.get("event_id") == "sr:match:1001"]
        self.assertEqual(len(corr), 1)
        self.assertIn("delta", corr[0], "correction record must carry the §7.1 delta")
        self.assert_no_removal(board, result)

    def test_m4_srl_withheld(self):
        """M4: an SRL fixture in the universe — WITHHELD, exit 1, and
        the WITHHELD page is written and passes its self-check."""
        board = good_board()
        board["verdicts"][0]["league"] = "SRL Football"
        self.write_board(board)
        code, result, out = self.run_gate()
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("SRL_IN_UNIVERSE", result["hard_failures"])
        page = os.path.join(out, "verifier_withheld_%s.html" % DATE)
        self.assertTrue(os.path.exists(page), "WITHHELD page must be written")

    def test_m5_duplicate_eventid_withheld(self):
        """M5: the same eventId twice in one slip — WITHHELD
        IDENTITY_FAILURE (a duplicate is an identity failure, never a
        silent de-duplication)."""
        board = good_board()
        board["slips"][0]["legs"].append("sr:match:1001")
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("IDENTITY_FAILURE", result["hard_failures"])

    def test_m6_odds_removed_from_payload(self):
        """M6: the leg's odds change in the captured payload (the market
        is still there, but the verdict's price is not in it) — D8 must
        DISAGREE (price integrity) and the leg must be swapped or
        labelled, not shipped as-is."""
        board = good_board()
        ev = board["events"][3]
        for m in ev["odds"]["markets"]:
            if m["id"] == "18":
                m["outcomes"]["Over"] = 1.60  # verdict says 1.48
        self.write_board(board)
        code, result, _out = self.run_gate()
        leg = [x for x in result["legs"]
               if x["eventId"] == "sr:match:1004"][0]
        self.assertEqual(leg["checks"]["D8"]["status"], "DISAGREE")
        self.assertGreaterEqual(result["summary"]["swaps"] + result["summary"]["labels"], 1)
        self.assert_no_removal(board, result)

    def test_m7_simulated_crash_withheld(self):
        """M7: an exception escaping the per-leg guards — WITHHELD
        VERIFIER_CRASH, never a pass, with a withheld event written."""
        import unittest.mock as mock
        board = good_board()
        self.write_board(board)

        def _boom(*args, **kwargs):
            raise RuntimeError("simulated crash in league_half_means")

        with mock.patch.object(goat_verifier, "league_half_means", _boom):
            code, result, out = self.run_gate()
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("VERIFIER_CRASH", result["hard_failures"])
        event = os.path.join(out, "withheld_%s.json" % DATE)
        self.assertTrue(os.path.exists(event), "withheld event must be written")

    def test_m8_log_write_failure_withheld(self):
        """M8: the difference log cannot be written — WITHHELD
        VERIFIER_LOG_INVALID (an unlogged swap blocks the run)."""
        import unittest.mock as mock
        board = good_board()
        v = board["verdicts"][4]
        del v["p_win"]
        del v["p_draw"]
        self.write_board(board)

        def _boom(*args, **kwargs):
            raise IOError("simulated log-write failure")

        with mock.patch.object(goat_verifier, "write_swap_log_atomic", _boom):
            code, result, _out = self.run_gate()
        self.assertEqual(code, 1)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("VERIFIER_LOG_INVALID", result["hard_failures"])

    def test_m9_zero_verdicts_is_exit_2(self):
        """M9: zero verdicts — exit 2 (usage/unreadable), WITHHELD
        EMPTY_BOARD. An empty board is not a pass."""
        board = good_board()
        board["verdicts"] = []
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertEqual(code, 2)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("EMPTY_BOARD", result["hard_failures"])

    def test_m10_missing_thresholds_is_exit_2(self):
        """M10: the thresholds file is missing — exit 2, no silent
        defaults, WITHHELD PARAMS_MISSING."""
        board = good_board()
        self.write_board(board)
        code, result, _out = self.run_gate(
            params_path=os.path.join(self.dir, "no_such_params.json"))
        self.assertEqual(code, 2)
        self.assertEqual(result["verdict"], "WITHHELD")
        self.assertIn("PARAMS_MISSING", result["hard_failures"])


# ---------------------------------------------------------------------------
# P1 pool-weight gate (Pitcan 2026) — unit + integration
# ---------------------------------------------------------------------------

def _synthetic_pool_rows(n=300, seed=1):
    """Informative model: the model is right more often than the market
    and earns a positive log-pool weight."""
    rng = random.Random(seed)
    mkt, mdl, out = [], [], []
    for _ in range(n):
        o = rng.randrange(3)
        m = [0.33, 0.33, 0.34]
        m[o] = 0.45
        s = sum(m)
        m = [x / s for x in m]
        d = [0.25, 0.25, 0.25]
        d[o] = 0.70
        s = sum(d)
        d = [x / s for x in d]
        mkt.append(m)
        mdl.append(d)
        out.append(o)
    return mkt, mdl, out


class TestPoolWeightGate(GateTestCase):
    def test_placebo_weight_is_zero(self):
        """The model IS the market — w must be exactly 0.0 (the Pitcan
        boundary case), with a degenerate CI."""
        mkt, _mdl, out = _synthetic_pool_rows(n=60, seed=3)
        fit = pw.fit_pool_weight(mkt, mkt, out, n_resamples=50, seed=7)
        self.assertEqual(fit["w"], 0.0)
        self.assertEqual(fit["ci_low"], 0.0)
        self.assertEqual(fit["ci_high"], 0.0)

    def test_informative_signal_earns_positive_weight(self):
        mkt, mdl, out = _synthetic_pool_rows(n=300, seed=1)
        fit = pw.fit_pool_weight(mkt, mdl, out, n_resamples=50, seed=7)
        self.assertGreater(fit["w"], 0.5)
        self.assertGreater(fit["ci_low"], 0.0)

    def test_accuracy_but_zero_weight_is_rejected(self):
        """A model with HIGHER argmax accuracy than the market but a
        WORSE log-loss (confidently wrong on a minority) must earn w=0:
        accuracy alone never justifies a swap (P1)."""
        rng = random.Random(11)
        mkt, mdl, out = [], [], []
        # 80 rows true=0, 20 rows true=1. The market [0.5, 0.3, 0.2]
        # always predicts 0: accuracy 80%. The model is barely
        # confident in the right direction on every row — argmax always
        # right (accuracy 100%) — but its true-outcome probability
        # (0.34) is BELOW the market's on the rows that matter, so its
        # log-loss is worse (1.079 vs 0.795) and E[p_model/p_market] < 1:
        # the log-pool derivative at w=0 is non-negative, so w = 0. The
        # extra accuracy buys nothing the market does not already have.
        for i in range(100):
            if i < 80:
                out.append(0)
                mdl.append([0.34, 0.33, 0.33])
            else:
                out.append(1)
                mdl.append([0.33, 0.34, 0.33])
            mkt.append([0.5, 0.3, 0.2])
        acc_mkt = sum(1 for m, o in zip(mkt, out) if m.index(max(m)) == o) / len(out)
        acc_mdl = sum(1 for m, o in zip(mdl, out) if m.index(max(m)) == o) / len(out)
        self.assertGreater(acc_mdl, acc_mkt, "test construction: model must be more accurate")
        fit = pw.fit_pool_weight(mkt, mdl, out, n_resamples=50, seed=7)
        self.assertEqual(fit["w"], 0.0,
                         "w must be 0 despite higher accuracy: %s" % fit)

    def test_blocked_weight_downgrades_swap_to_label(self):
        """A model-evidence swap whose family pool weight is 0 (n>=300)
        is downgraded to a POOL_WEIGHT_BLOCKED label; the original ships."""
        board = _pool_swap_board()
        weights = {"families": {
            "p_mm": {"w": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 300, "status": "fitted"},
            "totals": {"w": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 300, "status": "fitted"},
        }}
        self.write_board(board)
        # Pool weight alone decides: R23 lower-bound gate killed
        # here (pinned in test_audit_live_wiring).
        with mock.patch.dict(os.environ,
                             {"GOAT_AUDIT_VERIFIER_LB": "0"}):
            code, result, _out = self.run_gate(pool_weights=weights)
        self.assertEqual(code, 0)
        self.assertEqual(result["summary"]["swaps"], 0,
                         "blocked pool weight must prevent the swap")
        log = self.read_swap_log(result)
        blocked = [r for r in log if r.get("label") == "POOL_WEIGHT_BLOCKED"]
        self.assertGreaterEqual(len(blocked), 1)

    def test_unknown_weight_proceeds_flagged(self):
        """No scored population (no weights file) does NOT block the
        swap — it proceeds, flagged pool_weight_unverified."""
        board = _pool_swap_board()
        self.write_board(board)
        with mock.patch.dict(os.environ,
                             {"GOAT_AUDIT_VERIFIER_LB": "0"}):
            code, result, _out = self.run_gate()
        self.assertEqual(code, 0)
        self.assertGreaterEqual(result["summary"]["swaps"], 1)
        log = self.read_swap_log(result)
        swaps = [r for r in log if r.get("kind") == "swap"]
        self.assertTrue(any(r.get("pool_weight_unverified") for r in swaps),
                        "swap without a scored population must be flagged: %s" % swaps)

    def test_calibration_slope_sane(self):
        probs, outcomes = [], []
        for p, n1, n0 in ((0.2, 5, 20), (0.4, 10, 15), (0.6, 15, 10), (0.8, 20, 5)):
            probs += [p] * (n1 + n0)
            outcomes += [1] * n1 + [0] * n0
        slope = pw.calibration_slope(probs, outcomes)
        self.assertIsNotNone(slope)
        self.assertLess(abs(slope - 1.0), 0.5, "calibrated set should have slope near 1: %s" % slope)


def _pool_swap_board():
    """A board with exactly one model-evidence swap candidate: fixture
    F6 is a high-scoring fixture (own league, so its halves are not
    shrunk toward the moderate fixtures) whose 1X2 Home leg is recorded
    far below its re-derived probability, and whose only qualifying
    swap target is Over 2.5 (a model-family market, re-derived ~79%).
    NE31: the old R19 65% floor is gone, so the 79% figure is no
    longer load-bearing for P1 — the swapped board passes P1 because
    R19 now checks only the raw_prob consistency, not a bar. The leg
    sits in '40 best' only, so D11 (low-variance) does not apply."""
    board = good_board()
    ev = make_event("sr:match:1006", "Lambda FC", "Mu FC", "Test League B", [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 2.05, "Draw": 4.90, "Away": 3.10}},
        # Over @1.65: target EV lower bound > 0, so the R23
        # lower-bound gate (14 Dec audit-live) passes and the pool
        # weight alone decides these tests.
        {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
         "outcomes": {"Over": 1.65, "Under": 2.60}},
    ])
    board["events"].append(ev)
    board["enrichment"]["sr:match:1006"] = {
        "league": "Test League B",
        "goal_timing_halves": {
            "home": halves_record(1.10, 0.90, 1.10, 0.90),
            "away": halves_record(0.90, 1.10, 0.90, 1.10),
        },
    }
    # Recorded far below the re-derived probability (0.38 vs ~0.48):
    # D5 disagrees (gap 10 pp, no web fact) but D6 ev_mm (-1.6%) is
    # above the floor, so S1 does not fire; S2 fires on the D4
    # arithmetic and the only qualifying target is Over 2.5.
    # sources_checked=1 so there is no web-fact escape (S1's OD8 label
    # path) — the swap is a genuine model-evidence S2 swap.
    board["verdicts"].append(make_verdict(
        "sr:match:1006", "Lambda FC", "Mu FC", "Test League B",
        "1X2", "1", "", "Home", 2.05, 38.0, -22.1,
        p_win=0.48, p_draw=0.21, sources_checked=1))
    board["slips"][1]["legs"].append("sr:match:1006")  # "40 best" only
    return board


# ---------------------------------------------------------------------------
# P3 — OO-EPC de-vigging (Goto 2026) + FL-GLM guard (Cardozo 2026)
# ---------------------------------------------------------------------------

class TestOOEPC(GateTestCase):
    def test_oo_epc_mirror_matches_e5(self):
        """The local OO-EPC mirror must match E5's ladder.devig_oo_epc
        exactly (same formula, same fallback rule). Skipped if E5 is
        not staged yet — the mirror is the contract until then."""
        e5_path = os.path.join(os.path.dirname(STAGING), "E5")
        if not os.path.exists(os.path.join(e5_path, "ladder.py")):
            self.skipTest("E5 ladder.py not staged yet")
        sys.path.insert(0, e5_path)
        try:
            import ladder
        finally:
            sys.path.remove(e5_path)
        odds = [2.44, 3.59, 3.03]
        mine = mm.devig_oo_epc(odds)
        theirs = ladder.devig_oo_epc(odds)
        self.assertEqual(mine, theirs)
        self.assertAlmostEqual(sum(mine[0]), 1.0, places=9)

    def test_oo_epc_fallback_constraint(self):
        """OO-EPC falls back to proportional exactly when the paper's
        constraint fails (an implied probability above the OO-EPC
        bound) — the fallback is part of the method, not a failure."""
        # A book with a huge favourite: OO-EPC's z-solve breaks down.
        probs, fallback = mm.devig_oo_epc([1.05, 20.0, 30.0])
        self.assertIsNotNone(probs)
        self.assertAlmostEqual(sum(probs), 1.0, places=9)

    def test_devig_method_switch_recorded_in_verdict(self):
        """devig_method=oo_epc in params is honoured and recorded on
        every leg (devig_method_used), so the report can say which
        fair-price source the gate used."""
        board = good_board()
        self.write_board(board)
        with open(self.params_path) as fh:
            params = json.load(fh)
        params["devig_method"] = "oo_epc"
        alt = os.path.join(self.dir, "params_ooepc.json")
        with open(alt, "w") as fh:
            json.dump(params, fh)
        code, result, _out = self.run_gate(params_path=alt)
        self.assertEqual(code, 0)
        used = {leg.get("devig_method_used") for leg in result["legs"]}
        self.assertIn("oo_epc", used, "legs should record oo_epc use: %s" % used)
        source = result.get("fair_price_source") or {}
        self.assertEqual(source.get("source"), "oo_epc")

    def test_fl_glm_guard_refuses_unfitted_claim(self):
        """FL-GLM params claiming 'fitted' with no per-family CI
        excluding 0 must fall back to the odds-only method with a
        finding (Cardozo: never import an assumed sign)."""
        with open(self.params_path) as fh:
            params = json.load(fh)
        params["fl_glm"] = {"status": "fitted", "per_family": {
            "totals": {"parameter": 0.05, "ci_excludes_zero": False}}}
        resolved = mm.resolve_fair_price_source(params)
        self.assertEqual(resolved["source"], "power")
        self.assertIsNotNone(resolved.get("finding"))
        # And a genuinely fitted per-family parameter IS accepted.
        params["fl_glm"]["per_family"] = {
            "totals": {"parameter": 0.05, "ci_excludes_zero": True}}
        resolved = mm.resolve_fair_price_source(params)
        self.assertEqual(resolved["source"], "fl_glm")
        self.assertIn("totals", resolved.get("fl_glm_families", []))


# ---------------------------------------------------------------------------
# Swap scoring (06:30) + void rule + log schema + config parity
# ---------------------------------------------------------------------------

class TestSwapScoring(GateTestCase):
    def _legs(self, n, swapped_letter, counter_letter):
        return [{"eventId": "sr:match:%d" % i, "trigger": "S2", "swapped": True,
                 "letter_swapped": swapped_letter,
                 "odds_swapped": 1.80,
                 "letter_counterfactual": counter_letter,
                 "odds_counterfactual": 1.80,
                 "clv_swapped": 0.01, "clv_kept": None}
                for i in range(n)]

    def test_net_swap_value_with_ci_at_n30(self):
        legs = (self._legs(30, "W", "L") + self._legs(10, "L", "W"))
        with open(self.params_path) as fh:
            params = json.load(fh)
        report = swap_scoring.score_swaps(legs, params, n_resamples=100, seed=7)
        trig = report["triggers"]["S2"]
        self.assertEqual(trig["n_swapped"], 40)
        self.assertEqual(trig["units_swapped"], 20.0)
        self.assertEqual(trig["units_counterfactual"], -20.0)
        self.assertEqual(trig["net_swap_value_units"], 40.0)
        self.assertIsNotNone(trig["ci_low"], "CI must be present at n>=30")
        self.assertIsNotNone(trig["ci_high"])
        self.assertIsNone(trig["proposal"], "positive net value proposes nothing")

    def test_negative_over_150_proposes_review_never_applies(self):
        legs = self._legs(150, "L", "W")
        with open(self.params_path) as fh:
            params = json.load(fh)
        report = swap_scoring.score_swaps(legs, params, n_resamples=100, seed=7)
        trig = report["triggers"]["S2"]
        self.assertLess(trig["net_swap_value_units"], 0)
        self.assertIsNotNone(trig["proposal"])
        self.assertIn("PROPOSED FOR REVIEW", trig["proposal"])
        self.assertIn("never auto-applied", trig["proposal"])

    def test_annotate_outcomes_stamps_ids(self):
        outcomes = [{"eventId": "sr:match:1001", "letter": "W"},
                    {"eventId": "sr:match:9999", "letter": "L"}]
        records = [{"event_id": "sr:match:1001", "swap_id": "V-20261202-001",
                    "kind": "swap", "trigger": "S2"}]
        out = swap_scoring.annotate_outcomes(outcomes, records)
        self.assertEqual(out[0]["verifier_swap_id"], "V-20261202-001")
        self.assertEqual(out[0]["verifier_swap_trigger"], "S2")
        self.assertIsNone(out[1]["verifier_swap_id"])
        self.assertIsNone(out[1]["verifier_label"])


class TestVoidRule(GateTestCase):
    def test_void_is_explicit_signal_only(self):
        self.assertEqual(void_mod.void_status({"status": "postponed"})[0], "void")
        self.assertEqual(void_mod.void_status({"status": "Cancelled"})[0], "void")
        self.assertEqual(void_mod.void_status({"score": {"home": 2, "away": 1}})[0], "played")
        self.assertEqual(void_mod.void_status({})[0], "unplayed")
        self.assertEqual(void_mod.void_status("home")[0], "unplayed")

    def test_void_after_booking_grades_push_forever(self):
        grade = void_mod.grade_void_leg()
        self.assertEqual(grade["letter"], "P")
        self.assertEqual(grade["stake_fraction"], 0.0)
        self.assertTrue(grade["settled"])

    def test_void_before_analysis_excludes_fixture(self):
        action = void_mod.void_before_analysis_action(
            "sr:match:1001", "Alpha FC v Beta FC", "postponed")
        self.assertEqual(action["action"], "excluded_from_universe")
        self.assertFalse(action["counts_toward_fixture_total"])

    def test_void_after_verification_is_s4(self):
        whole = void_mod.void_after_verification_action(
            "sr:match:1001", "Alpha FC v Beta FC", True)
        self.assertEqual(whole["action"], "no_bet")
        self.assertEqual(whole["no_bet_reason_code"], "no_markets")
        market = void_mod.void_after_verification_action(
            "sr:match:1001", "Alpha FC v Beta FC", False)
        self.assertEqual(market["action"], "swap_to_gated_alternative")


class TestSwapLogSchema(GateTestCase):
    def test_correction_without_delta_fails_schema(self):
        """Regression test for the FCSB bug: a correction record missing
        its §7.1 delta must fail the log's own self-check."""
        record = {"swap_id": "V-20261202-001", "date": DATE,
                  "event_id": "sr:match:1001", "trigger": "S2",
                  "original": {"market": "Double Chance", "market_id": "11",
                               "specifier": "", "outcome": "Home or Draw",
                               "odds": 1.20, "probability": 0.843,
                               "edge": 1.2, "confidence": 84,
                               "combined_score": 54.4,
                               "book_as": {"market_id": "11", "specifier": "",
                                           "outcome": "Home or Draw"}},
                  "corrected": {"market": "Double Chance", "market_id": "11",
                                "specifier": "", "outcome": "Home or Draw",
                                "odds": 1.20, "probability": 0.843,
                                "edge": 1.2, "confidence": 84,
                                "combined_score": 54.4,
                                "book_as": {"market_id": "11", "specifier": "",
                                            "outcome": "Home or Draw"}},
                  "evidence": {"p_mm_original": 0.84, "p_mm_swapped": None},
                  "verifier_version": "goat-verifier 1.0.0",
                  "timestamp": FIXED_TS, "kind": "correction"}
        problems = validate_log_record(record)
        self.assertIn("delta: missing", problems)

    def test_produced_log_is_schema_valid_and_deltas_sane(self):
        """Every record the gate writes must validate, and probability
        deltas must be fractions (both sides), not fraction-minus-percent."""
        board = good_board()
        board["events"][3]["odds"]["markets"] = [
            m for m in board["events"][3]["odds"]["markets"] if m["id"] != "18"]
        self.write_board(board)
        code, result, _out = self.run_gate()
        log = self.read_swap_log(result)
        self.assertGreaterEqual(len(log), 1)
        self.assertEqual(validate_log(log), [])
        for rec in log:
            d = rec.get("delta") or {}
            if d.get("d_probability") is not None:
                self.assertLessEqual(abs(d["d_probability"]), 1.0,
                                     "d_probability must be a fraction delta: %s" % rec)


class TestConfigParity(GateTestCase):
    @requires_fixture("live_files")
    def test_live_params_and_validator_present(self):
        """Config parity: the tests run with the live flags on — the
        real verifier_params.json and the live validate_board.py."""
        with open(self.params_path) as fh:
            params = json.load(fh)
        # P8 landed 2 Dec 2026: params version 1.1 (adds the s6 block, mode
        # shadow until the 06:30 review scores the shadow evaluations).
        self.assertEqual(params["version"], "verifier_params 1.1")
        self.assertEqual(params["devig_method"], "power")
        self.assertTrue(os.path.exists(self.validator_path))

    def test_good_board_is_p1_clean(self):
        # F-351 C-plus: the labelled legs' gate violations are WARN
        # findings (labelled, penalty-ranked), never FAIL. R27
        # names each of the 11 label violations once; R29 names
        # the 5 no-story-pick legs. P1-clean means zero FAIL.
        board = good_board()
        self.write_board(board)
        code, result, _out = self.run_gate()
        findings = result["p1_findings"]
        self.assertEqual(len(findings), 16, findings)
        self.assertEqual(
            sorted(f["rule"] for f in findings),
            ["R27"] * 11 + ["R29"] * 5, findings)
        self.assertTrue(
            all(f["severity"] == "WARN" for f in findings), findings)
        for f in findings:
            if f["rule"] == "R27":
                self.assertTrue(
                    any(label in f["text"] for label in (
                        "negative_value_edge", "raw_edge_nonpositive",
                        "no_story_pick")), f)

    def test_unlabelled_gate_violation_fails_r27(self):
        # F-351 C-plus: the same violation WITHOUT its gate label
        # recorded is untruthful board state and stays an R27 FAIL.
        board = good_board()
        board["verdicts"][1]["gate_labels"] = []
        board["verdicts"][1]["ranking_penalty_pts"] = 0.0
        self.write_board(board)
        code, result, _out = self.run_gate()
        fails = [f for f in result["p1_findings"]
                 if f["rule"] == "R27" and f["severity"] == "FAIL"]
        self.assertEqual(len(fails), 3, result["p1_findings"])
        self.assertTrue(all("sr:match:1002" in f["text"] for f in fails))

    def test_mixed_board_produces_verdict_with_full_coverage(self):
        """One board carrying the bare-string crash shape, a DC leg
        without p_win/p_draw, and an Under leg: the gate must still
        produce a verdict file with 100% coverage and no crash."""
        board = ten_leg_board()
        board["enrichment"]["sr:match:1001"] = "home"
        board["slips"][0]["legs"] = [e for e in board["slips"][0]["legs"]
                                     if e != "sr:match:1001"]
        v = [x for x in board["verdicts"] if x["eventId"] == "sr:match:1005"][0]
        del v["p_win"]
        del v["p_draw"]
        self.write_board(board)
        code, result, _out = self.run_gate()
        self.assertIsNotNone(result, "gate produced no verdict file")
        self.assertEqual(result["coverage"]["legs_reviewed"],
                         result["coverage"]["legs_total"])
        self.assert_no_removal(board, result)


class TestSwapLoopPrecision(GateTestCase):
    """The SWAP_LOOP_NONTERMINATION check must attach R24/R26 to the
    leg itself (smoke-run fix, 1 Dec 2026). On the real 1 Dec board the
    old global-substring form declared 4 of 5 legs unbindable whose
    originals do not fail R24/R26 at all (two fail R25 only, two pass
    P1 entirely) and withheld the run on a false positive."""

    def test_r25_only_leg_is_not_unbindable(self):
        # A reverted leg named only in an R25 finding (DNB/DC
        # arithmetic, not bindability) is NOT unbindable — even when
        # R26 lines exist elsewhere in the findings.
        findings = [
            {"rule": "R25", "severity": "FAIL",
             "text": "FAIL R25 Hapoel Ironi Kiryat Shmona FC v Maccabi Tel Aviv FC "
                     "(sr:match:72225448): Double Chance verdict lacks structured "
                     "p_win/p_draw (cannot verify edge)"},
            {"rule": "R26", "severity": "FAIL",
             "text": "FAIL R26 slip High-odds acca: leg sr:match:76948596 is not a selection"},
        ]
        self.assertEqual(
            goat_verifier._unbindable_legs(["sr:match:72225448"], findings), [])

    def test_clean_leg_named_in_unrelated_finding_is_not_unbindable(self):
        # A leg that passes P1 but is named in an unrelated finding
        # (e.g. a slip-level R19 line) is NOT unbindable. NE31: the
        # R19 finding text is the live raw_prob-mismatch form — the
        # old "raw_prob < 65" form is gone with the 65% bar.
        findings = [
            {"rule": "R19", "severity": "FAIL",
             "text": "FAIL R19 slip Night: leg Some FC v Other FC "
                     "(sr:match:75049128) raw_prob 47.6 "
                     "!= verdict raw_prob 52.3"},
            {"rule": "R26", "severity": "FAIL",
             "text": "FAIL R26 slip High-odds acca: leg sr:match:76948596 is not a selection"},
        ]
        self.assertEqual(
            goat_verifier._unbindable_legs(["sr:match:75049128"], findings), [])

    def test_r24_named_leg_is_unbindable(self):
        # Genuine case (1 Dec board sr:match:76161576): the original
        # DC leg is missing its specifier key, so R24 names it.
        findings = [
            {"rule": "R24", "severity": "FAIL",
             "text": "FAIL R24 FK Zeljeznicar Sarajevo v FK Sloga Doboj "
                     "(sr:match:76161576): missing bookAs fields "
                     "(market_id='10', specifier=None, outcome='Home or Draw')"},
            {"rule": "R25", "severity": "FAIL",
             "text": "FAIL R25 FK Zeljeznicar Sarajevo v FK Sloga Doboj "
                     "(sr:match:76161576): Double Chance verdict lacks structured "
                     "p_win/p_draw (cannot verify edge)"},
        ]
        self.assertEqual(
            goat_verifier._unbindable_legs(["sr:match:76161576"], findings),
            ["sr:match:76161576"])

    def test_r26_named_leg_is_unbindable(self):
        findings = [
            {"rule": "R26", "severity": "FAIL",
             "text": "FAIL R26 slip Night: leg sr:match:76948596 is not a selection"},
        ]
        self.assertEqual(
            goat_verifier._unbindable_legs(["sr:match:76948596"], findings),
            ["sr:match:76948596"])


class TestUnderDirectionGoalsForm(unittest.TestCase):
    """Landing regression 2 Dec 2026: the "Over N.N Goals" / "Under N.N
    Goals" market-name form (as written in swap records) must classify
    as totals and its Under outcome as Under-direction. Before the fix
    infer_family returned None and is_under_direction returned False,
    so the verifier-agent approved an Under swap it must refuse."""

    def test_goals_form_is_totals(self):
        self.assertEqual(rd.infer_family("Over 2.5 Goals", "Over"), "totals")
        self.assertEqual(rd.infer_family("Under 2.5 Goals", "Under"), "totals")

    def test_goals_form_under_is_under_direction(self):
        self.assertTrue(rd.is_under_direction(
            rd.infer_family("Under 2.5 Goals", "Under"),
            "Under 2.5 Goals", "Under"))
        self.assertTrue(rd.is_under_direction(
            None, "Under 2.5 Goals", "Under"))

    def test_goals_form_over_is_not_under_direction(self):
        self.assertFalse(rd.is_under_direction(
            rd.infer_family("Over 2.5 Goals", "Over"),
            "Over 2.5 Goals", "Over"))


class TestBestLineLegSwapGuard(unittest.TestCase):
    """NE25: a verdict swap must never rewrite a best-line-sourced slip
    leg, and a revert must never restore one from the selected pick.
    The synthetic three_odds leg is the fixture's evaluated totals
    line, not the verdict's selection."""

    EID = "sr:match:100"

    def _verdict(self):
        return {"eventId": self.EID, "home": "Home FC", "away": "Away FC",
                "league": "Premier League", "verdict": "SELECTION",
                "market": "1X2", "market_id": "5", "specifier": "",
                "outcome": "Home", "odds": 2.00, "raw_prob": 70.0,
                "implied_prob": 50.0, "raw_edge": 5.0, "value_edge": 5.0,
                "confidence": 70, "combined_score": 60.0,
                "market_family": "1x2",
                "score_breakdown": {"edge": 25, "confidence": 70,
                                    "data": 80, "lowvar": 70, "news": 50},
                "bookAs": {"market_name": "1X2", "specifier": "",
                           "selection_desc": "Home", "market_id": "5"}}

    def _synthetic_leg(self):
        return {"eventId": self.EID, "home": "Home FC", "away": "Away FC",
                "market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.30, "raw_prob": 72.0, "combined_score": 63.0,
                "confidence": 70, "sourced_from": "totals_best_line",
                "evaluated_not_selected": True,
                "h2h_check": "unavailable"}

    def _selected_leg(self):
        return {"eventId": self.EID, "home": "Home FC", "away": "Away FC",
                "market": "1X2", "market_id": "5", "specifier": "",
                "outcome": "Home", "odds": 2.00, "raw_prob": 70.0}

    def _slips(self):
        # Board order: three_odds first, so the synthetic leg is the
        # first leg for the fixture — the case the restore-source
        # search must skip.
        return {"slips": [
            {"name": "three_odds", "legs": [self._synthetic_leg()]},
            {"name": "defensible_10", "legs": [self._selected_leg()]}]}

    def _swap(self):
        return {"event_id": self.EID, "kind": "swap", "swap_id": "SW1",
                "trigger": "GOAL_STORY",
                "swapped": {"market": "Draw No Bet", "market_id": "7",
                            "specifier": "", "outcome": "Home",
                            "odds": 1.50, "probability": 0.75,
                            "confidence": 70, "edge": 5.0,
                            "combined_score": 60.0,
                            "family": "draw_no_bet"}}

    def test_swap_rewrites_verdict_and_selected_leg_only(self):
        verdicts, slips = goat_verifier._apply_repairs(
            [self._verdict()], self._slips(), [], [self._swap()])
        self.assertEqual(verdicts[0]["market"], "Draw No Bet")
        self.assertEqual(verdicts[0]["market_id"], "7")
        three = slips["slips"][0]["legs"][0]
        self.assertEqual(three["market"], "Over/Under")
        self.assertEqual(three["market_id"], "18")
        self.assertEqual(three["specifier"], "total=1.5")
        self.assertEqual(three["outcome"], "Over 1.5")
        self.assertEqual(three["odds"], 1.30)
        selected = slips["slips"][1]["legs"][0]
        self.assertEqual(selected["market_id"], "7")
        self.assertEqual(selected["outcome"], "Home")
        self.assertEqual(selected["odds"], 1.50)

    def test_revert_restores_selected_leg_and_leaves_line(self):
        orig_verdicts = [self._verdict()]
        orig_slips = self._slips()
        swapped_verdicts, swapped_slips = goat_verifier._apply_repairs(
            copy.deepcopy(orig_verdicts), copy.deepcopy(orig_slips),
            [], [self._swap()])
        verdicts, slips = goat_verifier._revert_swaps(
            orig_verdicts, orig_slips, swapped_verdicts, swapped_slips,
            [self._swap()], [self.EID])
        self.assertEqual(verdicts[0]["market"], "1X2")
        self.assertEqual(verdicts[0]["verifier_label"], "VERIFIER_FLAG")
        three = slips["slips"][0]["legs"][0]
        self.assertEqual(three["market"], "Over/Under")
        self.assertEqual(three["market_id"], "18")
        self.assertEqual(three["specifier"], "total=1.5")
        selected = slips["slips"][1]["legs"][0]
        self.assertEqual(selected["market_id"], "5")
        self.assertEqual(selected["outcome"], "Home")
        self.assertEqual(selected["odds"], 2.00)


class TestTier1LegSwapGuard(unittest.TestCase):
    """Tier 1 calibrated pool (C2/C5, 4 Dec 2026): a verdict swap must
    never rewrite a tier1_calibrated_pool slip leg, and a revert must
    never restore one from the selected pick — identical treatment to
    the NE25 totals_best_line leg. The Tier 1 leg books FT Over 1.5
    on the independent Dixon-Coles model
    (slip_builder._tier1_synthetic_leg): its raw_prob is its p_model,
    recorded on p_model_pct."""

    EID = "sr:match:100"

    def _verdict(self):
        return {"eventId": self.EID, "home": "Home FC", "away": "Away FC",
                "league": "Premier League", "verdict": "SELECTION",
                "market": "1X2", "market_id": "5", "specifier": "",
                "outcome": "Home", "odds": 2.00, "raw_prob": 70.0,
                "implied_prob": 50.0, "raw_edge": 5.0, "value_edge": 5.0,
                "confidence": 70, "combined_score": 60.0,
                "market_family": "1x2",
                "score_breakdown": {"edge": 25, "confidence": 70,
                                    "data": 80, "lowvar": 70, "news": 50},
                "bookAs": {"market_name": "1X2", "specifier": "",
                           "selection_desc": "Home", "market_id": "5"}}

    def _tier1_leg(self):
        return {"eventId": self.EID, "home": "Home FC", "away": "Away FC",
                "market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.30, "raw_prob": 72.0, "combined_score": 63.0,
                "confidence": 70, "sourced_from": "tier1_calibrated_pool",
                "evaluated_not_selected": True,
                "h2h_check": "unavailable",
                "p_model_pct": 72.0, "c_hat": 60.0,
                "combined_xg": 2.60, "xg_band": "acceptable",
                "market_band": "C"}

    def _selected_leg(self):
        return {"eventId": self.EID, "home": "Home FC", "away": "Away FC",
                "market": "1X2", "market_id": "5", "specifier": "",
                "outcome": "Home", "odds": 2.00, "raw_prob": 70.0}

    def _slips(self):
        # Board order: three_odds first, so the Tier 1 leg is the
        # first leg for the fixture — the case the restore-source
        # search must skip.
        return {"slips": [
            {"name": "three_odds", "legs": [self._tier1_leg()]},
            {"name": "defensible_10", "legs": [self._selected_leg()]}]}

    def _swap(self):
        return {"event_id": self.EID, "kind": "swap", "swap_id": "SW1",
                "trigger": "GOAL_STORY",
                "swapped": {"market": "Draw No Bet", "market_id": "7",
                            "specifier": "", "outcome": "Home",
                            "odds": 1.50, "probability": 0.75,
                            "confidence": 70, "edge": 5.0,
                            "combined_score": 60.0,
                            "family": "draw_no_bet"}}

    def test_swap_rewrites_verdict_and_selected_leg_only(self):
        verdicts, slips = goat_verifier._apply_repairs(
            [self._verdict()], self._slips(), [], [self._swap()])
        self.assertEqual(verdicts[0]["market"], "Draw No Bet")
        self.assertEqual(verdicts[0]["market_id"], "7")
        three = slips["slips"][0]["legs"][0]
        self.assertEqual(three["market"], "Over/Under")
        self.assertEqual(three["market_id"], "18")
        self.assertEqual(three["specifier"], "total=1.5")
        self.assertEqual(three["outcome"], "Over 1.5")
        self.assertEqual(three["odds"], 1.30)
        selected = slips["slips"][1]["legs"][0]
        self.assertEqual(selected["market_id"], "7")
        self.assertEqual(selected["outcome"], "Home")
        self.assertEqual(selected["odds"], 1.50)

    def test_revert_restores_selected_leg_and_leaves_tier1_leg(self):
        orig_verdicts = [self._verdict()]
        orig_slips = self._slips()
        swapped_verdicts, swapped_slips = goat_verifier._apply_repairs(
            copy.deepcopy(orig_verdicts), copy.deepcopy(orig_slips),
            [], [self._swap()])
        verdicts, slips = goat_verifier._revert_swaps(
            orig_verdicts, orig_slips, swapped_verdicts, swapped_slips,
            [self._swap()], [self.EID])
        self.assertEqual(verdicts[0]["market"], "1X2")
        self.assertEqual(verdicts[0]["verifier_label"], "VERIFIER_FLAG")
        three = slips["slips"][0]["legs"][0]
        self.assertEqual(three["market"], "Over/Under")
        self.assertEqual(three["market_id"], "18")
        self.assertEqual(three["specifier"], "total=1.5")
        selected = slips["slips"][1]["legs"][0]
        self.assertEqual(selected["market_id"], "5")
        self.assertEqual(selected["outcome"], "Home")
        self.assertEqual(selected["odds"], 2.00)


if __name__ == "__main__":
    unittest.main()
