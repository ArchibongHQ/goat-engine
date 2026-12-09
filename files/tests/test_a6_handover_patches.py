#!/usr/bin/env python3
"""Tests for the A6 slice-1 -> C1 handover patches (P-A6-01/02/03) against
the PATCHED copy (staging/verify_board_patched.py).

Standalone: python3 tests/test_a6_handover_patches.py
Stdlib only (unittest + subprocess). Every test builds its inputs in a
temp dir and runs the patched verifier as a subprocess; nothing is
written into the live run folder. The real-board regression test (r)
reads the live 1 Dec files read-only.

The patches under test:
  P-A6-01  D12 slip arithmetic (leg cap, approved-22 categories,
           ranking order, mean recompute) — REPORT-ONLY in slice 1.
  P-A6-02  D9 phantom check (leg eventId absent from the sweep packet)
           — runs only when the events file is the complete packet.
  P-A6-03  Structured sample-size fields (n / low_n / rederived_edge)
           on every leg result — verdict-neutral by design.
"""

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
PATCHED = os.path.join(HERE, "..", "verify_board.py")  # live file (A6 patches landed 1 Dec 2026)
RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"


def pmf(k, lam):
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def p_over(lam, line):
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        return (1.0 - sum(pmf(k, lam) for k in range(whole + 1))
                + 0.5 * pmf(whole, lam))
    n = int(line) + 1
    return 1.0 - sum(pmf(k, lam) for k in range(n))


def halves_record(home_for, home_against, away_for, away_against, matches=200):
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


def enrichment_record(event_id, home, away, league, halves=None):
    return {"eventId": event_id, "home": home, "away": away,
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


def verdict(event_id, home, away, market, outcome, odds, raw_prob,
            family="", **extra):
    out = {"eventId": event_id, "home": home, "away": away,
           "league": "Test League", "verdict": "SELECTION",
           "market": market, "market_family": family, "outcome": outcome,
           "odds": odds, "raw_prob": raw_prob, "raw_edge": extra.pop("raw_edge", 0),
           "market_id": "1", "specifier": extra.pop("specifier", "")}
    out.update(extra)
    return out


def run_patched(tmp, verdicts, slips, events=None, enrichment=None,
                extra_args=None, out_name="report.json"):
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
    cmd = [sys.executable, PATCHED, v_path, s_path,
           "--events", e_path, "--enrichment", n_path,
           "--out", os.path.join(tmp, out_name)]
    cmd += list(extra_args or [])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    report = None
    report_path = os.path.join(tmp, out_name)
    if os.path.exists(report_path):
        with open(report_path) as fh:
            report = json.load(fh)
    return proc.returncode, proc.stdout + proc.stderr, report


def totals_board(n_legs=4, scores=None, mean=None, category="top_10"):
    """A board of totals legs (lambda 2.4 -> P(Over 1.5)) with the given
    combined scores, ordered as listed. Returns (verdicts, slips,
    enrichment)."""
    halves = halves_record((0.6, 0.6), (0.6, 0.6), (0.6, 0.6), (0.6, 0.6))
    p_tot = p_over(2.4, 1.5)
    if scores is None:
        scores = [90.0 - 2.0 * i for i in range(n_legs)]
    verdicts, legs, enrichment = [], [], {}
    for i in range(n_legs):
        eid = "sr:match:6000%d" % (i + 1)
        verdicts.append(verdict(
            eid, "Home %02d" % (i + 1), "Away %02d" % (i + 1),
            "Over/Under", "Over 1.5", 1.40, round(p_tot * 100, 1),
            family="totals", specifier="total=1.5",
            combined_score=scores[i]))
        legs.append({"eventId": eid, "combined_score": scores[i]})
        enrichment[eid] = enrichment_record(
            eid, "Home %02d" % (i + 1), "Away %02d" % (i + 1),
            "Test League", halves=halves)
    for i in range(5):
        enrichment["sr:match:900000%d" % i] = enrichment_record(
            "sr:match:900000%d" % i, "Filler Home", "Filler Away",
            "Test League", halves=halves)
    entry = {"legs": legs}
    if mean is not None:
        entry["mean_combined_score"] = mean
    slips = {category: entry}
    return verdicts, slips, enrichment


class TestHandoverPatches(unittest.TestCase):
    # P-A6-01: D12 passes on a clean board.
    def test_p01_d12_clean_board(self):
        # NE19: "top_10" (alias top10singles) is retired 2 Dec 2026; the
        # clean-board case now uses an approved name, "Defensible 10".
        verdicts, slips, enrichment = totals_board(
            4, mean=87.0, category="Defensible 10")  # mean of 90/88/86/84
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "Defensible 10"])
        self.assertEqual(code, 0, out)
        self.assertIsNotNone(report, out)
        d12 = report["slip_arithmetic"]
        self.assertTrue(d12["ok"], out)
        self.assertEqual(d12["findings"], [])
        cat = d12["categories"]["Defensible 10"]
        self.assertEqual(cat["legs"], 4)
        self.assertTrue(cat["leg_count_ok"])
        self.assertTrue(cat["category_ok"])
        self.assertTrue(cat["ranking_ok"])
        self.assertTrue(cat["mean_ok"])
        self.assertEqual(cat["mean_basis"], "ranking")
        self.assertIn("D12 slip arithmetic: OK", out)

    # P-A6-01 mutation: 41 legs -> D12 finding, exit code UNCHANGED
    # (report-only in slice 1 — the board still exits 0 on AGREE legs).
    def test_p01_d12_leg_cap_mutation_is_report_only(self):
        verdicts, slips, enrichment = totals_board(
            41, scores=[90.0 - 0.5 * i for i in range(41)])
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        self.assertEqual(code, 0, out)  # report-only: no exit change
        d12 = report["slip_arithmetic"]
        self.assertFalse(d12["ok"])
        self.assertFalse(d12["categories"]["top_10"]["leg_count_ok"])
        self.assertTrue(any("41 legs" in f and "> 40" in f
                            for f in d12["findings"]), out)
        self.assertIn("D12 slip arithmetic: FINDINGS", out)

    # P-A6-01 mutation: misranked legs -> D12 finding.
    def test_p01_d12_ranking_mutation(self):
        verdicts, slips, enrichment = totals_board(
            4, scores=[90.0, 84.0, 88.0, 86.0], mean=87.0)
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        d12 = report["slip_arithmetic"]
        self.assertFalse(d12["ok"])
        self.assertFalse(d12["categories"]["top_10"]["ranking_ok"])
        self.assertTrue(any("not ranked by score" in f
                            for f in d12["findings"]), out)

    # P-A6-01 mutation: wrong recorded mean -> D12 finding.
    def test_p01_d12_mean_mutation(self):
        verdicts, slips, enrichment = totals_board(4, mean=70.0)
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        d12 = report["slip_arithmetic"]
        self.assertFalse(d12["ok"])
        self.assertFalse(d12["categories"]["top_10"]["mean_ok"])
        self.assertTrue(any("mean_combined_score" in f
                            for f in d12["findings"]), out)

    # P-A6-01 mutation: a retired category name -> D12 finding.
    def test_p01_d12_retired_category_mutation(self):
        verdicts, slips, enrichment = totals_board(
            4, mean=85.0, category="All selections")
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "All selections"])
        d12 = report["slip_arithmetic"]
        self.assertFalse(d12["ok"])
        self.assertFalse(d12["categories"]["All selections"]["category_ok"])
        self.assertTrue(any("retired slip category" in f
                            for f in d12["findings"]), out)

    # P-A6-01: ranking follows corrected_score when present (the 1 Dec
    # board ranks top_40 by corrected_score, not combined_score).
    def test_p01_d12_ranking_uses_corrected_score(self):
        verdicts, slips, enrichment = totals_board(4, mean=85.0)
        # Combined scores descend 90/88/86/84, but corrected scores
        # invert legs 2 and 3 — ranking by corrected is then broken
        # only if the check reads combined; it must read corrected.
        slips["top_10"]["legs"][1]["corrected_score"] = 80.0
        slips["top_10"]["legs"][2]["corrected_score"] = 87.0
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        d12 = report["slip_arithmetic"]
        self.assertFalse(d12["ok"])
        self.assertFalse(d12["categories"]["top_10"]["ranking_ok"])

    # P-A6-02: phantom leg with a complete packet -> UNVERIFIABLE phantom.
    def test_p02_phantom_with_complete_packet(self):
        verdicts, slips, enrichment = totals_board(2, mean=89.0)
        events = [{"eventId": "sr:match:60001"},
                  {"eventId": "sr:match:60002"},
                  {"eventId": "sr:match:60003"}]  # 3 events >= 2 verdicts
        slips["top_10"]["legs"].append({"eventId": "sr:match:69999"})
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, events=events, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        self.assertIsNotNone(report, out)
        self.assertTrue(report["phantom_check"]["packet_complete"], out)
        phantom = [r for r in report["legs"]
                   if r["eventId"] == "sr:match:69999"]
        self.assertEqual(len(phantom), 1, out)
        self.assertEqual(phantom[0]["verdict"], "UNVERIFIABLE", out)
        self.assertIn("phantom", phantom[0]["reason"], out)
        self.assertIn("phantom", out)

    # P-A6-02: partial packet -> check skipped, leg classified normally.
    def test_p02_phantom_skipped_on_partial_packet(self):
        verdicts, slips, enrichment = totals_board(2, mean=89.0)
        slips["top_10"]["legs"].append({"eventId": "sr:match:69999"})
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, events=[], enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        self.assertIsNotNone(report, out)
        self.assertFalse(report["phantom_check"]["packet_complete"], out)
        phantom = [r for r in report["legs"]
                   if r["eventId"] == "sr:match:69999"]
        self.assertEqual(len(phantom), 1, out)
        self.assertEqual(phantom[0]["verdict"], "UNVERIFIABLE", out)
        # Not a phantom verdict — the leg simply has no verdict.
        self.assertNotIn("phantom", phantom[0]["reason"], out)
        self.assertIn("not a selection in the verdicts",
                      phantom[0]["reason"], out)

    # P-A6-03: totals leg carries n, low_n=False, rederived_edge.
    def test_p03_structured_fields_on_totals_leg(self):
        verdicts, slips, enrichment = totals_board(1, mean=90.0)
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        leg = report["legs"][0]
        self.assertEqual(leg["verdict"], "AGREE", out)
        self.assertEqual(leg["n"], 200, out)
        self.assertFalse(leg["low_n"], out)
        # rederived edge = (p_rederived * odds - 1) * 100, computed
        # from the UNROUNDED re-derived probability (the report rounds
        # rederived_prob to 1dp for display only).
        expect = round((p_over(2.4, 1.5) * 1.40 - 1.0) * 100, 1)
        self.assertAlmostEqual(leg["rederived_edge"], expect, places=1)
        self.assertEqual(leg["lambda_source"], "halves", out)

    # P-A6-03 mutation: an n=1 halves leg is flagged low_n, and the
    # flag alone does NOT change the verdict (minimum-n rule is C1's).
    def test_p03_low_n_flag_does_not_change_verdict(self):
        # Symmetric halves with matches=1: shrinkage is a no-op (the
        # raw blend equals the league mean), so the test-side
        # P(either) below is exactly what the verifier re-derives.
        halves = halves_record((0.6, 0.6), (0.6, 0.6),
                               (0.6, 0.6), (0.6, 0.6), matches=1)
        p1 = sum(pmf(x, 0.6) * pmf(y, 0.6)
                 for x in range(13) for y in range(x))
        p_either = 1.0 - (1.0 - p1) * (1.0 - p1)
        record = enrichment_record(
            "sr:match:70001", "Home 01", "Away 01", "Test League",
            halves=halves)
        enrichment = {"sr:match:70001": record}
        for i in range(5):
            enrichment["sr:match:900000%d" % i] = enrichment_record(
                "sr:match:900000%d" % i, "Filler Home", "Filler Away",
                "Test League", halves=halves)
        leg = verdict("sr:match:70001", "Home 01", "Away 01",
                      "Home Team to Win Either Half", "Yes", 1.30,
                      round(p_either * 100, 1),
                      family="halves", specifier="Yes",
                      p_win_h1=round(p1, 3), p_win_h2=round(p1, 3),
                      p_win_match=0.5, combined_score=80.0)
        slips = {"top_10": {"legs": [{"eventId": "sr:match:70001",
                                      "combined_score": 80.0}]}}
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, [leg], slips, enrichment=enrichment,
                extra_args=["--slips", "top_10"])
        result = report["legs"][0]
        self.assertEqual(result["n"], 1, out)
        self.assertTrue(result["low_n"], out)
        # The leg agrees within tolerance on n=1 data: the flag is
        # informational in slice 1 — the verdict is still AGREE.
        self.assertEqual(result["verdict"], "AGREE", out)
        self.assertEqual(code, 0, out)

    # (r) Real-board regression: the patches change NO slice-1 verdict.
    @requires_fixture("runs_2026_12_01")
    def test_r_real_board_unchanged_by_patches(self):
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
        # The minimal-events file is a PARTIAL packet, so the phantom
        # check must record itself skipped (not flag real legs).
        with tempfile.TemporaryDirectory() as tmp:
            code, out, report = run_patched(
                tmp, verdicts, slips, events=minimal_events,
                enrichment=enrichment)
        self.assertEqual(code, 1, out)
        self.assertIn("ENGINE_MISMATCH", out)
        # D25 (approved 3 Dec 2026): P-D25-1 made xg_lambdas return None
        # without explicit matches (it used to derive matches as
        # pts/ppg), so total_lambdas falls back to the halves path.
        # The one leg that flips: York City FC v Shrewsbury Town
        # Over 0.5 — live re-derived via xG lambda 1.35 -> 74.0% vs
        # recorded 85.0% (gap -11.0, MISMATCH); integration re-derives
        # via halves lambda 1.53 -> 78.3% (gap -6.7, AGREE). Hence
        # agree 24 (was 23), mismatch 13 (was 14); everything else
        # below is unchanged.
        self.assertEqual(report["summary"]["agree"], 24, out)
        self.assertEqual(report["summary"]["mismatch"], 13, out)
        self.assertEqual(report["summary"]["unverifiable"], 3, out)
        self.assertAlmostEqual(report["summary"]["mismatch_rate"],
                               13 / 37, places=4)
        self.assertEqual(report["board_hash"],
                         "926401bd815b7a900997cc3815f8464456a4014efd6e87b1796c7cc506a99bb7")
        # D12 on the real board: the 1 Dec board used the retired
        # 22-category structure, so D12 now (correctly) flags top_10 /
        # top_40 as retired names (NE19, 2 Dec 2026) while the board
        # itself is unchanged (agree/mismatch/hash above). The ranking
        # and mean arithmetic are still verified.
        d12 = report["slip_arithmetic"]
        self.assertFalse(d12["ok"], out)
        self.assertEqual(d12["findings"], [
            "top_10 is a retired slip category — must not be built",
            "top_40 is a retired slip category — must not be built",
        ], out)
        self.assertEqual(d12["categories"]["top_40"]["mean_basis"],
                         "ranking", out)
        # Phantom check skipped on the partial packet — and no real leg
        # was flagged phantom.
        self.assertFalse(report["phantom_check"]["packet_complete"], out)
        self.assertFalse(any("phantom" in (r.get("reason") or "")
                             for r in report["legs"]), out)
        # Every leg now carries structured sample fields.
        for leg in report["legs"]:
            self.assertIn("n", leg, out)
            self.assertIn("low_n", leg, out)
            self.assertIn("rederived_edge", leg, out)
        # The 5 n=1 mismatches are flagged low_n (review M2, measured
        # via the structured field — the earlier text grep counted 3
        # because some detail strings write "(n=1)," with a comma).
        low_n_mismatch = [r["fixture"] for r in report["legs"]
                          if r["verdict"] == "MISMATCH" and r.get("low_n")]
        self.assertEqual(sorted(low_n_mismatch), sorted([
            "Go Ahead Eagles v TOP Oss",
            "CD Numancia v Athletic Bilbao",
            "SD Ponferradina v FC Andorra",
            "Uzbekistan v Ghana",
            "CD Extremadura v Betis"]), out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
