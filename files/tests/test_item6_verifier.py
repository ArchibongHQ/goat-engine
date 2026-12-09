#!/usr/bin/env python3
"""Tests for verify_board.py (ORACLE import item 6, first slice).

Standalone: python3 tests/test_item6_verifier.py
Stdlib only (unittest + subprocess). Every test builds its inputs in a
temp dir and runs verify_board.py as a subprocess; nothing is written
into the live run folder. The real-board regression test (h) copies the
1 Dec files into a temp dir (read-only source) and builds a minimal
events file from the real 1X2 markets it extracts at test time.

Expected probabilities in the synthetic tests are computed HERE, in this
file, with an independent Poisson implementation written for the tests —
never by reading the verdict's recorded fields, and never by importing
verify_board.py's helpers.
"""

import ast
import copy
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.join(HERE, "..", "verify_board.py")
RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"


# --- independent Poisson math (test-side only) -----------------------------

def pmf(k, lam):
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def p_over(lam, line):
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        return (1.0 - sum(pmf(k, lam) for k in range(whole + 1))
                + 0.5 * pmf(whole, lam))
    n = int(line) + 1
    return 1.0 - sum(pmf(k, lam) for k in range(n))


def p_win_half(lam_for, lam_against):
    total = 0.0
    for x in range(13):
        for y in range(x):
            total += pmf(x, lam_for) * pmf(y, lam_against)
    return total


def power_devig_1x2(odds):
    """Independent power de-vig (test-side only): p_i = pi_i ** e, e
    solved so sum(p_i) == 1. Written here, never imported from the
    module under test — same convention as the Poisson helpers above."""
    inv = [1.0 / o for o in odds]
    if sum(inv) <= 1.0:
        total = sum(inv)
        return [v / total for v in inv]

    def _total(e):
        return sum(v ** e for v in inv)

    lo, hi = 1.0, 2.0
    while _total(hi) > 1.0 and hi < 64.0:
        hi *= 2.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if _total(mid) > 1.0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    e = 0.5 * (lo + hi)
    out = [v ** e for v in inv]
    s = sum(out)
    return [v / s for v in out]


# --- fixture builders ------------------------------------------------------

def halves_record(home_for, home_against, away_for, away_against, matches=200):
    """goal_timing_halves record. Each arg is (h1, h2) per-match averages."""
    return {
        "home": {"matches": matches,
                 "avg_1h_goals_for": home_for[0],
                 "avg_2h_goals_for": home_for[1],
                 "avg_1h_goals_against": home_against[0],
                 "avg_2h_goals_against": home_against[1],
                 "status": "Verified"},
        "away": {"matches": matches,
                 "avg_1h_goals_for": away_for[0],
                 "avg_2h_goals_for": away_for[1],
                 "avg_1h_goals_against": away_against[0],
                 "avg_2h_goals_against": away_against[1],
                 "status": "Verified"},
        "source": "synthetic",
    }


def enrichment_record(event_id, home, away, league, halves=None,
                      xg=None, corners=None):
    record = {"eventId": event_id, "home": home, "away": away,
              "league": league, "kickoff_wat": "2026-12-01 20:45:00+01:00",
              "goal_timing_halves": halves,
              "non_goal_rates": {"home": None, "away": None},
              "enrichment": {
                  "match_performance": {
                      "home": {"ppg": {"value": None}, "points": {"value": None}},
                      "away": {"ppg": {"value": None}, "points": {"value": None}}},
                  "attacking": {"home": {"xg": {"value": None}},
                                "away": {"xg": {"value": None}}},
                  "defensive": {"home": {"xga": {"value": None}},
                                "away": {"xga": {"value": None}}}}}
    if corners is not None:
        record["non_goal_rates"] = corners
    return record


def corner_side(team, per_match):
    """non_goal_rates side block from [(corners_for, corners_against)]."""
    return {"team": team, "matches_considered": len(per_match),
            "matches_with_data": len(per_match),
            "per_match": [{"usable": True, "corners_for": f,
                           "corners_against": a} for f, a in per_match]}


def verdict(event_id, home, away, market, outcome, odds, raw_prob,
            family="", **extra):
    out = {"eventId": event_id, "home": home, "away": away,
           "league": "Test League", "verdict": "SELECTION",
           "market": market, "market_family": family, "outcome": outcome,
           "odds": odds, "raw_prob": raw_prob, "raw_edge": extra.pop("raw_edge", 0),
           "market_id": "1", "specifier": extra.pop("specifier", "")}
    out.update(extra)
    return out


def run_verifier(tmp, verdicts, slips, events=None, enrichment=None,
                 extra_args=None):
    """Write inputs to tmp, run verify_board.py, return (exit, stdout)."""
    v_path = os.path.join(tmp, "verdicts.json")
    s_path = os.path.join(tmp, "slips.json")
    e_path = os.path.join(tmp, "events.json")
    n_path = os.path.join(tmp, "enrichment.json")
    with open(v_path, "w") as fh:
        json.dump(verdicts, fh)
    with open(s_path, "w") as fh:
        json.dump(slips, fh)
    with open(e_path, "w") as fh:
        json.dump(events if events is not None else [], fh)
    with open(n_path, "w") as fh:
        json.dump(enrichment if enrichment is not None else {}, fh)
    cmd = [sys.executable, VERIFY, v_path, s_path,
           "--events", e_path, "--enrichment", n_path]
    cmd += list(extra_args or [])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


def one_leg_board(tmp, verdicts, events=None, enrichment=None, extra_args=None):
    """A board with one slip category (top_10) holding the given verdicts."""
    legs = [{"eventId": v["eventId"]} for v in verdicts]
    slips = {"top_10": {"legs": legs}}
    args = ["--slips", "top_10"] + list(extra_args or [])
    return run_verifier(tmp, verdicts, slips, events, enrichment,
                        extra_args=args)


class TestVerifier(unittest.TestCase):
    # (a) The verifier CATCHES Bradford.
    @requires_fixture("runs_2026_12_01")
    def test_a_bradford_caught(self):
        """Original v6 Bradford: recorded H1 34% / H2 55% (P(either) 70.3%)
        against raw half-level data that implies the true rates (~20%/35%,
        P(either) ~48-54%). The verifier must MISMATCH, never pass it."""
        with open(os.path.join(RUN_DIR, "enrichment_v2.json")) as fh:
            real_enrichment = json.load(fh)
        bradford_halves = copy.deepcopy(
            real_enrichment["sr:match:72341434"]["goal_timing_halves"])
        # The real halves record has matches=10; keep it as-is (real data).
        record = enrichment_record(
            "sr:match:72341434", "Bradford City FC", "Milton Keynes Dons",
            "League One", halves=bradford_halves)
        # Fillers with the same league so the league mean is well-defined.
        enrichment = {"sr:match:72341434": record}
        for i in range(5):
            filler = enrichment_record(
                "sr:match:9000000%d" % i, "Filler Home", "Filler Away",
                "League One", halves=bradford_halves)
            enrichment[filler["eventId"]] = filler
        bradford = verdict(
            "sr:match:72341434", "Bradford City FC", "Milton Keynes Dons",
            "Away To Win Either Half", "Yes", 2.05, 70.3,
            family="halves", p_win_h1=0.34, p_win_h2=0.55, p_win_match=0.287)
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [bradford], enrichment=enrichment)
        self.assertEqual(code, 1, out)  # 1/1 mismatched -> ENGINE_MISMATCH
        self.assertIn("ENGINE_MISMATCH", out)
        self.assertIn("MISMATCH", out)
        # The re-derived P(either) must sit near the true ~48-54%, far
        # below the claimed 70.3% (plan: "the true P(win either half) was
        # ~43-48%"). Parse it out of the output line.
        import re
        m = re.search(r"re-derived (\d+\.\d)%", out)
        self.assertIsNotNone(m, out)
        rederived = float(m.group(1))
        self.assertGreaterEqual(rederived, 40.0)
        self.assertLessEqual(rederived, 62.0)
        self.assertLess(rederived, 70.3 - 5.0)

    # (b) The verifier PASSES a correct board.
    def test_b_correct_board_passes(self):
        """Four synthetic legs whose recorded fields match the values
        re-derived from the raw data (computed here, independently)."""
        halves = halves_record((0.6, 0.6), (0.6, 0.6), (0.6, 0.6), (0.6, 0.6))
        # Totals leg: lambdas 1.2/1.2 -> total 2.4 -> P(Over 1.5).
        lam_total = 2.4
        p_tot = p_over(lam_total, 1.5)
        # Halves leg (asymmetric, matches=200 so shrinkage is negligible):
        # home H1 for 0.9 / against 0.4; away H1 for 0.4 / against 0.9, etc.
        halves_h = halves_record((0.9, 1.0), (0.4, 0.5),
                                 (0.4, 0.5), (0.9, 1.0))
        lam_h1_home = (0.9 + 0.9) / 2.0
        lam_h1_away = (0.4 + 0.4) / 2.0
        lam_h2_home = (1.0 + 1.0) / 2.0
        lam_h2_away = (0.5 + 0.5) / 2.0
        p1 = p_win_half(lam_h1_home, lam_h1_away)
        p2 = p_win_half(lam_h2_home, lam_h2_away)
        p_either = 1.0 - (1.0 - p1) * (1.0 - p2)
        enrichment = {}
        for eid, halves_data, corners in [
                ("sr:match:10001", halves, None),
                ("sr:match:10002", halves_h, None),
                ("sr:match:10003", halves, None),
                ("sr:match:10004", halves, None)]:
            enrichment[eid] = enrichment_record(
                eid, "Home %s" % eid[-2:], "Away %s" % eid[-2:],
                "Test League", halves=halves_data)
        # Corners leg: identical corner averages everywhere (for == against
        # on average), so the league corner mean equals the raw blend and
        # shrinkage is a no-op.
        per_match = [(4.5, 4.5)] * 5
        enrichment["sr:match:10004"]["non_goal_rates"] = {
            "home": corner_side("Home 04", per_match),
            "away": corner_side("Away 04", per_match)}
        lam_corners = (5.0 + 4.0) / 2.0
        p_corners = p_over(lam_corners, 3.5)
        # Fillers so the league means are computed over several records.
        for i in range(5):
            enrichment["sr:match:900000%d" % i] = enrichment_record(
                "sr:match:900000%d" % i, "Filler Home", "Filler Away",
                "Test League", halves=halves)
        totals_leg = verdict("sr:match:10001", "Home 01", "Away 01",
                             "Over/Under", "Over 1.5", 1.40,
                             round(p_tot * 100, 1),
                             family="totals", specifier="total=1.5")
        halves_leg = verdict("sr:match:10002", "Home 02", "Away 02",
                             "Home Team to Win Either Half", "Yes", 1.30,
                             round(p_either * 100, 1),
                             family="halves", specifier="Yes",
                             p_win_h1=round(p1, 3), p_win_h2=round(p2, 3),
                             p_win_match=0.5)
        # DNB leg: 1X2 Home 2.00 / Draw 3.50 / Away 4.00 (margin-removed
        # p_home 0.4828, p_draw 0.2759); book DNB 1.60 -> EV +4.8 pts.
        inv = 1 / 2.0 + 1 / 3.5 + 1 / 4.0
        p_win = (1 / 2.0) / inv
        p_draw = (1 / 3.5) / inv
        fair = (1.0 - p_draw) / p_win
        edge = p_win * (1.60 - fair) * 100
        dnb_leg = verdict("sr:match:10003", "Home 03", "Away 03",
                          "Draw No Bet", "Home", 1.60, 70.0,
                          family="draw_no_bet", specifier="",
                          p_win=round(p_win, 4), p_draw=round(p_draw, 4),
                          raw_edge=round(edge, 1))
        corners_leg = verdict("sr:match:10004", "Home 04", "Away 04",
                              "Away Team Total Corners", "Over 3.5", 1.70,
                              round(p_corners * 100, 1),
                              family="corners", specifier="total=3.5")
        events = [{"eventId": "sr:match:10003",
                   "odds": {"markets": [{"id": "1", "name": "1X2",
                                         "outcomes": {"Home": 2.0,
                                                      "Draw": 3.5,
                                                      "Away": 4.0}}]}}]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(
                tmp, [totals_leg, halves_leg, dnb_leg, corners_leg],
                events=events, enrichment=enrichment)
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: AGREE", out)
        leg_lines = [ln for ln in out.splitlines() if ln.startswith("[")]
        self.assertTrue(leg_lines, out)
        self.assertTrue(all(ln.startswith("[AGREE]") for ln in leg_lines), out)

    # (c) The verifier flags the FCSB DC leg (missing p_win/p_draw).
    def test_c_fcsb_missing_fields_is_mismatch(self):
        """FCSB Home or Draw @1.05, raw_edge +4.8, p_win/p_draw None.
        Must be MISMATCH (missing fields), never AGREE or UNVERIFIABLE."""
        fcsb = verdict("sr:match:20001", "Fotbal Club FCSB",
                       "AFK Csikszereda Miercurea Ciuc",
                       "Double Chance", "Home or Draw", 1.05, 92.0,
                       family="double_chance", specifier="",
                       p_win=None, p_draw=None, raw_edge=4.8)
        events = [{"eventId": "sr:match:20001",
                   "odds": {"markets": [{"id": "1", "name": "1X2",
                                         "outcomes": {"Home": 1.2,
                                                      "Draw": 5.9,
                                                      "Away": 10.0}}]}}]
        enrichment = {"sr:match:20001": enrichment_record(
            "sr:match:20001", "Fotbal Club FCSB",
            "AFK Csikszereda Miercurea Ciuc", "Liga 1")}
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [fcsb], events=events,
                                      enrichment=enrichment)
        self.assertEqual(code, 1, out)
        self.assertIn("MISMATCH", out)
        self.assertIn("lacks structured p_win/p_draw", out)
        # The leg line itself must not be UNVERIFIABLE.
        leg_lines = [ln for ln in out.splitlines()
                     if "FCSB" in ln and ln.startswith("[")]
        self.assertTrue(leg_lines, out)
        self.assertTrue(all(ln.startswith("[MISMATCH]") for ln in leg_lines), out)

    # (d) The >25% threshold yields ENGINE_MISMATCH; <=25% LABELS
    # (METHOD_DISAGREEMENT, exit 0) — it never drops or refills.
    # (Correction C1, 1 Dec 2026: ORACLE owner ruling 2026-10-21 P1 —
    # "A method disagreement LABELS, it never deletes".)
    def test_d_threshold(self):
        halves = halves_record((0.6, 0.6), (0.6, 0.6), (0.6, 0.6), (0.6, 0.6))
        p_tot = p_over(2.4, 1.5)

        def totals_leg(eid, raw_prob):
            return verdict(eid, "Home %s" % eid[-2:], "Away %s" % eid[-2:],
                           "Over/Under", "Over 1.5", 1.40, raw_prob,
                           family="totals", specifier="total=1.5")

        enrichment = {}
        for i in range(1, 5):
            eid = "sr:match:3000%d" % i
            enrichment[eid] = enrichment_record(
                eid, "Home 0%d" % i, "Away 0%d" % i, "Test League",
                halves=halves)
        for i in range(5):
            enrichment["sr:match:900000%d" % i] = enrichment_record(
                "sr:match:900000%d" % i, "Filler Home", "Filler Away",
                "Test League", halves=halves)
        good = [totals_leg("sr:match:3000%d" % i, round(p_tot * 100, 1))
                for i in (1, 2, 3)]
        bad = totals_leg("sr:match:30004", 99.0)  # ~30 pts above re-derived
        bad2 = totals_leg("sr:match:30003", 99.0)
        with tempfile.TemporaryDirectory() as tmp:
            # 1 of 4 mismatched = 25% -> METHOD_DISAGREEMENT, exit 0.
            # The leg ships LABELLED; nothing is dropped, nothing refilled.
            code, out = one_leg_board(tmp, good + [bad], enrichment=enrichment)
            self.assertEqual(code, 0, out)
            self.assertIn("METHOD_DISAGREEMENT", out)
            self.assertIn("LABEL", out)
            self.assertNotIn("DROP + REFILL", out)
            self.assertNotIn("DROP_REFILL", out)
            # 2 of 4 mismatched = 50% -> ENGINE_MISMATCH, exit 1.
            code, out = one_leg_board(
                tmp, good[:2] + [bad, bad2], enrichment=enrichment)
            self.assertEqual(code, 1, out)
            self.assertIn("ENGINE_MISMATCH", out)

    # (e) Zero shared imports with validate_board.py / any analysis module.
    def test_e_zero_shared_imports(self):
        with open(VERIFY, encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        banned = {"validate_board", "acquire", "acquire2", "acquire3",
                  "enrich_v2", "distill", "distill_v2", "analyse_late",
                  "evaluate_late", "assemble_verdicts", "book_slips",
                  "book_over15_3odds", "build_report", "build_report_v3",
                  "build_report_v4", "run_checklist", "finalize_run",
                  "midday_refresh", "refresh", "checklist"}
        self.assertFalse(imported & banned,
                         "verify_board.py imports a banned module: %s"
                         % (imported & banned))
        # No import statement naming validate_board (the docstring may
        # mention it in prose; the AST check above is the real test).
        import re as _re
        self.assertIsNone(
            _re.search(r"^ *(import|from) +validate_board\b", source,
                       _re.MULTILINE))
        stdlib = set(sys.stdlib_module_names)
        non_stdlib = {m for m in imported if m not in stdlib}
        self.assertFalse(non_stdlib,
                         "verify_board.py imports non-stdlib modules: %s"
                         % non_stdlib)

    # (f) Football-data cross-check (Use 2).
    def test_f_football_data_cross_check(self):
        """Covered halves leg: fd measured rates agree -> AGREE; fd rates
        far from the recorded value -> MISMATCH via football-data; a
        not-covered leg -> fd_status not_covered, gismo decides."""
        halves = halves_record((0.9, 1.0), (0.4, 0.5),
                               (0.4, 0.5), (0.9, 1.0))
        lam_h1_home = (0.9 + 0.9) / 2.0
        lam_h1_away = (0.4 + 0.4) / 2.0
        lam_h2_home = (1.0 + 1.0) / 2.0
        lam_h2_away = (0.5 + 0.5) / 2.0
        p1 = p_win_half(lam_h1_home, lam_h1_away)
        p2 = p_win_half(lam_h2_home, lam_h2_away)
        p_either = 1.0 - (1.0 - p1) * (1.0 - p2)
        enrichment = {}
        for eid, home in (("sr:match:40001", "Alpha FC"),
                          ("sr:match:40002", "Gamma FC"),
                          ("sr:match:40003", "Alpha FC")):
            enrichment[eid] = enrichment_record(
                eid, home, "Beta FC", "Test League", halves=halves)
        for i in range(5):
            enrichment["sr:match:900000%d" % i] = enrichment_record(
                "sr:match:900000%d" % i, "Filler Home", "Filler Away",
                "Test League", halves=halves)

        def halves_leg(eid, home):
            return verdict(eid, home, "Beta FC",
                           "Home Team to Win Either Half", "Yes", 1.30,
                           round(p_either * 100, 1),
                           family="halves", specifier="Yes",
                           p_win_h1=round(p1, 3), p_win_h2=round(p2, 3),
                           p_win_match=0.5)

        with tempfile.TemporaryDirectory() as tmp:
            fd_tmp = os.path.join(tmp, "fd")
            os.makedirs(fd_tmp)
            self._write_fd_dir(fd_tmp)
            # Covered leg, fd agrees (rows built so measured ~ gismo).
            code, out = one_leg_board(
                tmp, [halves_leg("sr:match:40001", "Alpha FC")],
                enrichment=enrichment,
                extra_args=["--football-data", fd_tmp, "--out",
                            os.path.join(tmp, "report.json")])
            self.assertEqual(code, 0, out)
            with open(os.path.join(tmp, "report.json")) as fh:
                report = json.load(fh)
            leg = report["legs"][0]
            self.assertEqual(leg["verdict"], "AGREE", out)
            self.assertEqual(leg["fd_status"], "covered", out)
            self.assertIsNotNone(leg.get("fd_prob"))
            # Covered leg, fd measured rates far below the recorded value.
            code, out = one_leg_board(
                tmp, [halves_leg("sr:match:40002", "Gamma FC")],
                enrichment=enrichment,
                extra_args=["--football-data", fd_tmp])
            self.assertEqual(code, 1, out)
            self.assertIn("football-data", out)
            self.assertIn("MISMATCH", out)
            # Not-covered leg: fd skipped, gismo decides -> AGREE.
            code, out = one_leg_board(
                tmp, [halves_leg("sr:match:40003", "Alpha FC")],
                enrichment=enrichment,
                extra_args=["--football-data", fd_tmp, "--out",
                            os.path.join(tmp, "report2.json")])
            self.assertEqual(code, 0, out)
            with open(os.path.join(tmp, "report2.json")) as fh:
                report = json.load(fh)
            self.assertEqual(report["legs"][0]["fd_status"], "not_covered", out)

    def _write_fd_dir(self, fd_dir):
        """Division E2 rows: Alpha FC home matches (10) with H1 wins in 5
        and H2 wins in 6; Beta FC away matches (10) with H1 wins in 1 and
        H2 wins in 2 — so the measured rates differ per fixture leg.
        League rows are padded so the division half-win means are 0.50/0.50
        (10 of 20 home teams win H1, 10 of 20 win H2)."""
        rows = []
        # Alpha FC home rows (event sr:match:40001 uses Alpha home):
        # H1 wins in 5 of 10, H2 wins in 6 of 10.
        for i in range(10):
            h1_win = i < 5
            h2_win = i < 6
            rows.append({"HomeTeam": "Alpha", "AwayTeam": "Opp%d" % i,
                         "HTHG": 1 if h1_win else 0, "HTAG": 0,
                         "FTHG": 2 if (h1_win and h2_win) else (1 if h2_win else 0),
                         "FTAG": 0})
        # OppB home rows (Beta away): home team wins H1 in 5 of 10 and
        # H2 in 5 of 10. They pad the division means; Beta's own away
        # rows are not used by the home-side check.
        for i in range(10):
            h1_win_opp = i < 5   # home team wins H1 in 5 of 10
            h2_win_opp = i < 5   # home team wins H2 in 5 of 10
            rows.append({"HomeTeam": "OppB%d" % i, "AwayTeam": "Beta",
                         "HTHG": 1 if h1_win_opp else 0, "HTAG": 0,
                         "FTHG": 2 if (h1_win_opp and h2_win_opp) else (1 if h2_win_opp else 0),
                         "FTAG": 0})
        # Gamma FC home rows (event sr:match:40002 uses Gamma home):
        # 0 H1 wins and 1 H2 win in 10 — the disagreeing case.
        for i in range(10):
            rows.append({"HomeTeam": "Gamma", "AwayTeam": "OppG%d" % i,
                         "HTHG": 0, "HTAG": 0,
                         "FTHG": 1 if i == 0 else 0, "FTAG": 0})
        # Division means over the 30 rows: home H1 wins (5+5+0)/30 = 0.333,
        # home H2 wins (6+5+1)/30 = 0.40. Alpha shrunk (k=10, n=10):
        # p1 = (10*0.5 + 10*0.333)/20 = 0.417, p2 = (10*0.6 + 10*0.40)/20
        # = 0.50 -> P(either) = 0.708, within +/-10 of the recorded ~0.735
        # (gismo). Gamma shrunk: p1 = (0 + 10*0.333)/20 = 0.167, p2 =
        # (10*0.1 + 10*0.40)/20 = 0.25 -> P(either) = 0.375, far below
        # the recorded ~0.735 -> MISMATCH via football-data. The
        # not-covered leg (40003) is a cup fixture in the dry-run.
        parsed = {"divisions": {"E2": {"rows": rows}}}
        mapping = {"mapping": {"Alpha": "Alpha FC", "Beta": "Beta FC",
                               "Gamma": "Gamma FC"}}
        dryrun = {"blocks": [
            {"eventId": "sr:match:40001", "covered": True, "division": "E2"},
            {"eventId": "sr:match:40002", "covered": True, "division": "E2"},
            {"eventId": "sr:match:40003", "covered": False,
             "reason": "cup fixture not in the 21 divisions"},
        ]}
        with open(os.path.join(fd_dir, "parsed.json"), "w") as fh:
            json.dump(parsed, fh)
        with open(os.path.join(fd_dir, "team_mapping.json"), "w") as fh:
            json.dump(mapping, fh)
        with open(os.path.join(fd_dir, "dryrun_2026-12-01.json"), "w") as fh:
            json.dump(dryrun, fh)

    # (g) Board-hash rule (REVIEW_PASSES, M1).
    def test_g_board_hash(self):
        halves = halves_record((0.6, 0.6), (0.6, 0.6), (0.6, 0.6), (0.6, 0.6))
        p_tot = p_over(2.4, 1.5)
        leg = verdict("sr:match:50001", "Home 01", "Away 01",
                      "Over/Under", "Over 1.5", 1.40, round(p_tot * 100, 1),
                      family="totals", specifier="total=1.5")
        enrichment = {"sr:match:50001": enrichment_record(
            "sr:match:50001", "Home 01", "Away 01", "Test League",
            halves=halves)}
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [leg], enrichment=enrichment)
            self.assertEqual(code, 0, out)
            import re
            m = re.search(r"board_hash ([0-9a-f]{64})", out)
            self.assertIsNotNone(m, out)
            digest = m.group(1)
            # Correct expected hash -> proceeds.
            code, out = one_leg_board(
                tmp, [leg], enrichment=enrichment,
                extra_args=["--expect-hash", digest])
            self.assertEqual(code, 0, out)
            # Wrong expected hash -> exit 2, BOARD_CHANGED, both re-run.
            code, out = one_leg_board(
                tmp, [leg], enrichment=enrichment,
                extra_args=["--expect-hash", "0" * 64])
            self.assertEqual(code, 2, out)
            self.assertIn("BOARD_CHANGED", out)

    # (h) Real-board regression anchor (copies in a temp dir; read-only).
    @requires_fixture("runs_2026_12_01")
    def test_h_real_board_engine_mismatch(self):
        """The 1 Dec corrected board's Top 10/Top 40, run from temp copies,
        must come back ENGINE_MISMATCH with FCSB on the mismatch list.
        This pins the verifier's behaviour on the real board (the
        validator already fails this board 2 FAIL / 24 WARN). The
        mismatching legs ship LABELLED — nothing is dropped or refilled
        (correction C1, 1 Dec 2026)."""
        with open(os.path.join(RUN_DIR, "verdicts_v6_corrected.json")) as fh:
            verdicts = json.load(fh)
        with open(os.path.join(RUN_DIR, "slips_v6_corrected.json")) as fh:
            slips = json.load(fh)
        with open(os.path.join(RUN_DIR, "enrichment_v2.json")) as fh:
            enrichment = json.load(fh)
        with open(os.path.join(RUN_DIR, "events.json")) as fh:
            events = json.load(fh)
        events_by_id = {e["eventId"]: e for e in events}
        slip_ids = set()
        for cat in ("top_10", "top_40"):
            for leg in slips[cat]["legs"]:
                slip_ids.add(leg["eventId"])
        # Minimal events file: only the 1X2 market for the DNB/DC legs
        # (the only legs that read events.json); everything else reads
        # the enrichment record.
        minimal_events = []
        for eid in sorted(slip_ids):
            event = events_by_id.get(eid)
            if event is None:
                continue
            markets = (event.get("odds") or {}).get("markets") or []
            x12 = [m for m in markets
                   if str(m.get("id")) == "1" and m.get("name") == "1X2"]
            if x12:
                minimal_events.append({"eventId": eid,
                                      "odds": {"markets": x12}})
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_verifier(tmp, verdicts, slips,
                                     events=minimal_events,
                                     enrichment=enrichment)
        self.assertEqual(code, 1, out)
        self.assertIn("ENGINE_MISMATCH", out)
        self.assertIn("FCSB", out)
        self.assertNotIn("DROP + REFILL", out)

    # (i) Safety: C1 delta — an Under-direction selection is LABELLED
    # VERIFIER_FLAG and ships (merged verifier S5 swap is the repair);
    # it is never dropped. (Pre-C1 this was RESULT SAFETY_DROP.)
    def test_i_under_direction_is_verifier_flag(self):
        """An Under-direction selection is a restricted market (rule 17)
        — labelled VERIFIER_FLAG, ships; the board result here is
        ENGINE_MISMATCH because the single leg also mismatches."""
        under = verdict("sr:match:40001", "Home 01", "Away 01",
                        "Over/Under", "Under 2.5", 1.70, 80.0,
                        family="totals", specifier="total=2.5")
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [under])
        self.assertEqual(code, 1, out)
        self.assertIn("RESULT: ENGINE_MISMATCH", out)
        self.assertIn("VERIFIER_FLAG", out)
        self.assertIn("Under-direction", out)
        self.assertNotIn("RESULT: SAFETY_DROP", out)
        self.assertNotIn("METHOD_DISAGREEMENT", out)

    # (j) Safety: C1 delta — a duplicate eventId inside ONE slip is an
    # identity failure: the WHOLE BOARD withholds (RESULT
    # SAFETY_WITHHELD, exit 1) and the leg is retained, never dropped.
    def test_j_duplicate_event_is_safety_withheld(self):
        """The same eventId twice inside ONE slip category is an identity
        failure (one pick per fixture). The same leg appearing
        in Top 10 and Top 40 is the same leg verified once, not a
        duplicate — so this test duplicates inside top_10 only."""
        good = verdict("sr:match:40002", "Home 02", "Away 02",
                       "Over/Under", "Over 1.5", 1.40, 85.0,
                       family="totals", specifier="total=1.5")
        halves = halves_record((0.6, 0.6), (0.6, 0.6), (0.6, 0.6), (0.6, 0.6))
        enrichment = {"sr:match:40002": enrichment_record(
            "sr:match:40002", "Home 02", "Away 02", "Test League",
            halves=halves)}
        slips = {"top_10": {"legs": [{"eventId": "sr:match:40002"},
                                     {"eventId": "sr:match:40002"}]}}
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_verifier(tmp, [good], slips,
                                     enrichment=enrichment,
                                     extra_args=["--slips", "top_10"])
        self.assertEqual(code, 1, out)
        self.assertIn("RESULT: SAFETY_WITHHELD", out)
        self.assertIn("WITHHELD sr:match:40002", out)
        self.assertIn("duplicate eventId", out)

    # (k) HEAD merge #296 lesson: a bare-string enrichment record must
    # never crash the verifier (ORACLE's 1 Dec 06:00 crash: a story
    # leg's bare favourite string indexed as a dict failed ALL 302
    # legs, because tests ran with the enrichment flag off).
    def test_k_bare_string_enrichment_record_is_unverifiable_not_a_crash(self):
        """A halves leg whose enrichment record is the bare string
        'home' (story-leg favourite shape) is UNVERIFIABLE, flagged —
        and the other legs on the board are still checked."""
        halves = halves_record((0.6, 0.6), (0.6, 0.6), (0.6, 0.6), (0.6, 0.6))
        p_tot = p_over(2.4, 1.5)
        good = verdict("sr:match:40003", "Home 03", "Away 03",
                       "Over/Under", "Over 1.5", 1.40,
                       round(p_tot * 100, 1),
                       family="totals", specifier="total=1.5")
        bad_record = verdict("sr:match:40004", "Home 04", "Away 04",
                             "Home Team to Win Either Half", "Yes", 1.30,
                             70.0, family="halves", specifier="Yes",
                             p_win_h1=0.5, p_win_h2=0.5, p_win_match=0.5)
        enrichment = {
            "sr:match:40003": enrichment_record(
                "sr:match:40003", "Home 03", "Away 03", "Test League",
                halves=halves),
            # Bare string, not an object — the #296 shape.
            "sr:match:40004": "home",
        }
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [good, bad_record],
                                      enrichment=enrichment)
        self.assertEqual(code, 0, out)
        self.assertNotIn("Traceback", out)
        self.assertIn("[UNVERIFIABLE]", out)
        self.assertIn("not an object", out)
        self.assertIn("[AGREE]", out)

    def test_l_bare_string_outcome_does_not_crash(self):
        """A verdict whose outcome is the bare string 'home' (story-leg
        favourite shape) is handled without a TypeError."""
        odd = verdict("sr:match:40005", "Home 05", "Away 05",
                      "Over/Under", "home", 1.40, 80.0,
                      family="totals", specifier="total=1.5")
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [odd])
        self.assertNotIn("Traceback", out)
        # No recorded probability exists for a bare-side outcome, so
        # the leg is UNVERIFIABLE and the board has no verifiable legs.
        self.assertEqual(code, 2, out)
        self.assertIn("NO_VERIFIABLE_LEGS", out)

    # (q) De-vig ruling (7 Dec 2026): this layer uses the live POWER
    # de-vig, not proportional. 1X2 1.20/5.90/10.00 separates the two:
    # power gives p_home 0.8077 / p_draw 0.1250, DNB Home fair 1.0834,
    # edge +1.3 at 1.10; proportional gives p_home 0.7556 /
    # p_draw 0.1537, edge -1.5 — a 5.2pp field gap (tolerance 5.0) and
    # a 2.9pp edge gap (tolerance 1.5), so the leg recorded on the
    # power basis AGREEs here and would MISMATCH under proportional.
    def test_q_dnb_uses_power_devig(self):
        p_home, p_draw, _p_away = power_devig_1x2([1.20, 5.90, 10.00])
        fair = (1.0 - p_draw) / p_home
        edge = p_home * (1.10 - fair) * 100
        leg = verdict("sr:match:40006", "Home 06", "Away 06",
                      "Draw No Bet", "Home", 1.10, 80.8,
                      family="draw_no_bet", specifier="",
                      p_win=round(p_home, 4), p_draw=round(p_draw, 4),
                      raw_edge=round(edge, 1))
        events = [{"eventId": "sr:match:40006",
                   "odds": {"markets": [{"id": "1", "name": "1X2",
                                         "outcomes": {"Home": 1.20,
                                                      "Draw": 5.90,
                                                      "Away": 10.00}}]}}]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = one_leg_board(tmp, [leg], events=events)
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: AGREE", out)
        leg_lines = [ln for ln in out.splitlines() if ln.startswith("[")]
        self.assertTrue(leg_lines, out)
        self.assertTrue(all(ln.startswith("[AGREE]") for ln in leg_lines), out)


# --- slip_legs alias resolution (F-A6-04) ---------------------------------
# Loaded directly (import is safe: verify_board.py only runs main() under
# __main__). The cron bodies pass --slips top_10,top_40 but the daily
# slips.json carries display names ("Top 10 singles", "40 best").

import importlib.util as _importlib_util

_spec = _importlib_util.spec_from_file_location("verify_board_alias", VERIFY)
verify_board = _importlib_util.module_from_spec(_spec)
_spec.loader.exec_module(verify_board)


class TestSlipLegsAliases(unittest.TestCase):
    def test_m_canonical_wanted_vs_display_named_file(self):
        """--slips top_10,top_40 resolves against a daily-shape file
        carrying display names, keyed canonically."""
        data = {"slips": [
            {"name": "Top 10 singles", "legs": [{"eventId": "sr:match:1"}]},
            {"name": "40 best", "legs": [{"eventId": "sr:match:2"}]},
        ]}
        out = verify_board.slip_legs(data, ["top_10", "top_40"])
        self.assertEqual(sorted(out), ["top_10", "top_40"])
        self.assertEqual(out["top_10"][0]["eventId"], "sr:match:1")
        self.assertEqual(out["top_40"][0]["eventId"], "sr:match:2")

    def test_n_display_wanted_vs_canonical_named_file(self):
        """Display names as --slips also resolve, to the same keys."""
        data = {"top_10": {"legs": [{"eventId": "sr:match:1"}]},
                "top_40": {"legs": [{"eventId": "sr:match:2"}]}}
        out = verify_board.slip_legs(data, ["Top 10 singles", "40 best"])
        self.assertEqual(sorted(out), ["top_10", "top_40"])

    def test_o_unknown_category_still_raises(self):
        """Alias resolution does not weaken strictness: an unknown
        category still raises ValueError (pass 2 INPUT_ERROR)."""
        data = {"slips": [{"name": "Top 10 singles", "legs": []}]}
        with self.assertRaises(ValueError):
            verify_board.slip_legs(data, ["top_10", "no_such_slip"])

    def test_p_re_run_shape_with_display_names(self):
        """The {name: {legs}} re-run shape resolves display names too."""
        data = {"Top 10 singles": {"legs": [{"eventId": "sr:match:1"}]},
                "40 best": {"legs": [{"eventId": "sr:match:2"}]}}
        out = verify_board.slip_legs(data, ["top_10", "top_40"])
        self.assertEqual(sorted(out), ["top_10", "top_40"])


# --- power de-vig (D2 live method; ruling 7 Dec 2026) ----------------------
# Direct unit checks on verify_board.devig_1x2, using the module import
# this file already performs above for the alias tests. Expected values
# come from the independent power_devig_1x2 helper at the top of this
# file, never from the module under test.

class TestDevigPower(unittest.TestCase):
    def test_power_values_match_independent_bisection(self):
        for odds in ([2.00, 3.50, 4.00], [1.20, 5.90, 10.00],
                     [1.45, 4.50, 7.00], [3.10, 3.40, 2.40]):
            got = verify_board.devig_1x2(
                {"Home": odds[0], "Draw": odds[1], "Away": odds[2]})
            want = power_devig_1x2(odds)
            self.assertAlmostEqual(got["Home"], want[0], places=6)
            self.assertAlmostEqual(got["Draw"], want[1], places=6)
            self.assertAlmostEqual(got["Away"], want[2], places=6)
            self.assertAlmostEqual(
                got["Home"] + got["Draw"] + got["Away"], 1.0, places=9)

    def test_power_differs_from_proportional_where_it_matters(self):
        # 1.20/5.90/10.00: power p_home 0.8077 vs proportional 0.7556 —
        # a 5.2pp gap, larger than the DNB field tolerance (5.0). If
        # this layer were still proportional, test_q above would fail.
        got = verify_board.devig_1x2(
            {"Home": 1.20, "Draw": 5.90, "Away": 10.00})
        self.assertAlmostEqual(got["Home"], 0.8077, places=3)
        self.assertAlmostEqual(got["Draw"], 0.1250, places=3)

    def test_no_overround_falls_back_to_proportional(self):
        # Booksum <= 1: no margin to remove; power has no root, so the
        # proportional split is returned (same as the market-model
        # devig_power fallback).
        got = verify_board.devig_1x2(
            {"Home": 2.00, "Draw": 3.50, "Away": 8.00})
        inv = [1.0 / 2.00, 1.0 / 3.50, 1.0 / 8.00]
        total = sum(inv)
        self.assertAlmostEqual(got["Home"], inv[0] / total, places=9)
        self.assertAlmostEqual(got["Draw"], inv[1] / total, places=9)
        self.assertAlmostEqual(got["Away"], inv[2] / total, places=9)

    def test_unusable_market_returns_none(self):
        self.assertIsNone(verify_board.devig_1x2(
            {"Home": 1.00, "Draw": 3.50, "Away": 4.00}))
        self.assertIsNone(verify_board.devig_1x2(
            {"Home": 2.00, "Draw": 3.50}))
        self.assertIsNone(verify_board.devig_1x2("not a dict"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
