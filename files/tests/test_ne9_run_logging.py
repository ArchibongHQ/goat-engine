#!/usr/bin/env python3
"""Tests for NE9 run logging + daily hit-rate comparison (GOAT Neural Engine).

Staged under builds/neural-engine/ne9-run-logging/tests/. Run from the
staging dir:

  TMPDIR=$HOME/workspace/scratch/neural-engine/ne9-run-logging \
      python3 -m unittest discover -s tests -v

All temp files go under TMPDIR (never the shared /tmp). The 1 Dec
review dry-run test reads the live results_v3v4_review.json read-only.
The scoring.py wiring test imports the STAGED scoring.py copy with the
live pipeline dir on sys.path for its sibling imports (grading, clv,
panel, ...) — no live file is modified.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import requires_fixture, requires_path

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
LIVE = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")
SCRATCH = os.path.expanduser(
    "~/workspace/scratch/neural-engine/ne9-run-logging")

for _p in (STAGING, LIVE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import neural_run_log as nrl
import verifier_comparison as vc

REVIEW_1DEC = os.path.expanduser(
    "~/workspace/daily-runs/2026-12-01/results_v3v4_review.json")


def _tmpdir():
    os.makedirs(SCRATCH, exist_ok=True)
    return tempfile.mkdtemp(dir=SCRATCH)


def _pick(market, outcome, odds, family="1x2", specifier=""):
    return {"market": market, "market_family": family,
            "specifier": specifier, "outcome": outcome, "odds": odds,
            "confidence": 70, "raw_prob": 55, "value_edge": 5.0,
            "combined_score": 65.0}


def _swap_record(swap_id, trigger, swapped_pick):
    return {"swap_id": swap_id, "kind": "swap", "date": "2026-12-02",
            "event_id": swapped_pick.get("eventId", ""),
            "trigger": trigger, "original": {}, "swapped": swapped_pick,
            "delta": {"combined_score": 5.0},
            "evidence": {"p_mm_original": 0.5, "p_mm_swapped": 0.6},
            "verifier_version": "goal-verifier-v1",
            "timestamp": "2026-12-02T05:00:00Z"}


def _handbuilt_scored_legs():
    """Four legs with known grades — the comparison-math fixture.

    engine: W@2.00, L@1.50, P@1.80, W@2.50  -> hit 2/3, profit +1.50, roi +0.375
    swapped (legs 1-2, board): W@3.00, L@1.40 -> hit 1/2, profit +1.00, roi +0.50
    kept (legs 3-4, board): P@1.80, W@2.50    -> hit 1/1, profit +1.50, roi +0.75
    board: W, L, P, W                        -> hit 2/3, profit +2.50, roi +0.625
    """
    def leg(eid, action, e_grade, e_profit, b_grade, b_profit):
        return {"eventId": eid, "verifier_action": action,
                "engine": {"grade": e_grade, "profit_units": e_profit},
                "board": {"grade": b_grade, "profit_units": b_profit}}
    return [
        leg("sr:match:1", "SWAP", "W", 1.00, "W", 2.00),
        leg("sr:match:2", "SWAP", "L", -1.00, "L", -1.00),
        leg("sr:match:3", "KEEP", "P", 0.0, "P", 0.0),
        leg("sr:match:4", "KEEP_LABELLED", "W", 1.50, "W", 1.50),
    ]


def _load_staged_scoring():
    spec = importlib.util.spec_from_file_location(
        "scoring_ne9", os.path.join(STAGING, "scoring.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRunLog(unittest.TestCase):
    def test_records_keep_swap_and_labelled_legs(self):
        keep = nrl.build_leg_record(
            "sr:match:100", _pick("1X2", "Home", 2.00), "KEEP",
            evidence_audit={"verdict": "supported"},
            agreement={"result": "agree"})
        swap = nrl.build_leg_record(
            "sr:match:101", _pick("1X2", "Away", 2.50), "SWAP",
            board_pick=_pick("1X2", "Home", 2.00),
            swap=_swap_record("SW-1", "S1", _pick("1X2", "Home", 2.00)),
            evidence_audit={"verdict": "weakly_supported"},
            agreement={"result": "mismatch"})
        labelled = nrl.build_leg_record(
            "sr:match:102", _pick("Draw No Bet", "Home", 1.80, "draw_no_bet"),
            "KEEP_LABELLED", label="thin data: halves rate from n=2",
            evidence_audit={"verdict": "weakly_supported"},
            agreement={"result": "unverifiable"})
        log = nrl.build_run_log("2026-12-02", [keep, swap, labelled],
                                engine_version="neural-v1",
                                verifier_version="goal-verifier-v1")
        self.assertEqual(log["schema_version"], 1)
        self.assertEqual(log["totals"]["legs"], 3)
        self.assertEqual(log["totals"]["by_verifier_action"],
                         {"KEEP": 1, "SWAP": 1, "KEEP_LABELLED": 1})
        self.assertEqual(log["totals"]["swapped"], 1)
        self.assertEqual(log["totals"]["kept"], 2)
        self.assertEqual(log["totals"]["labelled"], 1)
        # Swap leg: board pick is the swapped pick, swap details kept.
        self.assertEqual(swap["board_pick"]["outcome"], "Home")
        self.assertEqual(swap["swap"]["swap_id"], "SW-1")
        self.assertEqual(swap["swap"]["trigger"], "S1")
        # Labelled leg: board pick is the engine pick, label recorded.
        self.assertEqual(labelled["board_pick"]["market"], "Draw No Bet")
        self.assertIn("thin data", labelled["label"])
        self.assertEqual(nrl.validate_run_log(log), [])

    def test_difference_log_kinds_map_to_actions(self):
        # A correction maps to KEEP with the correction block preserved.
        corr = {"swap_id": "SW-9", "kind": "correction", "date": "2026-12-02",
                "event_id": "sr:match:200", "trigger": "S3",
                "original": {}, "corrected": _pick("1X2", "Home", 2.00),
                "fields_corrected": ["confidence"],
                "delta": {}, "evidence": {},
                "verifier_version": "goal-verifier-v1",
                "timestamp": "2026-12-02T05:00:00Z"}
        leg = nrl.build_leg_from_difference_record(
            "sr:match:200", _pick("1X2", "Home", 2.10), corr)
        self.assertEqual(leg["verifier_action"], "KEEP")
        self.assertEqual(leg["correction"]["swap_id"], "SW-9")
        self.assertEqual(leg["board_pick"]["odds"], 2.00)
        # A label maps to KEEP_LABELLED; no record maps to plain KEEP.
        label_rec = dict(corr, kind="label", label="low-n halves rate")
        leg2 = nrl.build_leg_from_difference_record(
            "sr:match:201", _pick("1X2", "Home", 2.00), label_rec)
        self.assertEqual(leg2["verifier_action"], "KEEP_LABELLED")
        self.assertEqual(leg2["label"], "low-n halves rate")
        leg3 = nrl.build_leg_from_difference_record(
            "sr:match:202", _pick("1X2", "Home", 2.00), None)
        self.assertEqual(leg3["verifier_action"], "KEEP")
        self.assertIsNone(leg3["swap"])
        with self.assertRaises(ValueError):
            nrl.build_leg_from_difference_record(
                "sr:match:203", _pick("1X2", "Home", 2.00),
                {"kind": "refill"})

    def test_rejects_bad_action_swap_without_details_and_duplicates(self):
        with self.assertRaises(ValueError):
            nrl.build_leg_record("sr:match:300", _pick("1X2", "Home", 2.0),
                                 "REMOVE")
        with self.assertRaises(ValueError):  # SWAP needs board pick + swap
            nrl.build_leg_record("sr:match:301", _pick("1X2", "Away", 2.5),
                                 "SWAP")
        with self.assertRaises(ValueError):  # KEEP_LABELLED needs a label
            nrl.build_leg_record("sr:match:302", _pick("1X2", "Home", 2.0),
                                 "KEEP_LABELLED")
        leg = nrl.build_leg_record("sr:match:303", _pick("1X2", "Home", 2.0),
                                   "KEEP")
        with self.assertRaises(ValueError):  # duplicate eventId
            nrl.build_run_log("2026-12-02", [leg, dict(leg)])
        with self.assertRaises(ValueError):  # bad run date
            nrl.build_run_log("2 Dec 2026", [leg])

    def test_write_load_roundtrip(self):
        tmp = _tmpdir()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        leg = nrl.build_leg_record("sr:match:400", _pick("1X2", "Home", 2.0),
                                   "KEEP")
        log = nrl.build_run_log("2026-12-02", [leg])
        path = os.path.join(tmp, nrl.run_log_filename("2026-12-02"))
        self.assertEqual(nrl.run_log_filename("2026-12-02"),
                         "neural_run_log_2026-12-02.json")
        nrl.write_run_log_atomic(path, log)
        loaded = nrl.load_run_log(path)
        self.assertEqual(loaded["legs"][0]["eventId"], "sr:match:400")
        self.assertEqual(loaded["totals"]["legs"], 1)
        with self.assertRaises(ValueError):  # tampered totals fail load
            bad = dict(loaded, totals=dict(loaded["totals"], legs=99))
            bad_path = os.path.join(tmp, "bad.json")
            with open(bad_path, "w") as f:
                json.dump(bad, f)
            nrl.load_run_log(bad_path)


class TestComparisonMath(unittest.TestCase):
    def test_math_exact_on_handbuilt_sample(self):
        report = vc.compare(_handbuilt_scored_legs(), "2026-12-02")
        c = report["cohorts"]
        eng = c["engine"]
        self.assertEqual((eng["n"], eng["n_graded"], eng["n_decided"],
                          eng["n_win"], eng["n_loss"], eng["n_push"]),
                         (4, 4, 3, 2, 1, 1))
        self.assertEqual(eng["hit_rate"], round(2 / 3, 4))
        self.assertEqual(eng["profit_units"], 1.50)
        self.assertEqual(eng["roi"], 0.375)
        sw = c["swapped"]
        self.assertEqual((sw["n"], sw["hit_rate"], sw["profit_units"],
                          sw["roi"]), (2, 0.5, 1.00, 0.5))
        kept = c["kept"]
        self.assertEqual((kept["n"], kept["hit_rate"], kept["profit_units"],
                          kept["roi"]), (2, 1.0, 1.50, 0.75))
        board = c["board"]
        self.assertEqual((board["n"], board["hit_rate"],
                          board["profit_units"], board["roi"]),
                         (4, round(2 / 3, 4), 2.50, 0.625))
        self.assertEqual(report["comparison"]["hit_rate_gap_board_vs_engine"],
                         0.0)

    def test_small_n_caveat_fires_below_min_n_and_clears_above(self):
        report = vc.compare(_handbuilt_scored_legs(), "2026-12-02",
                            min_n=300)
        for name in ("engine", "swapped", "kept", "board"):
            self.assertTrue(report["cohorts"][name]["below_min_n"], name)
            self.assertIn("below the significance gate",
                          report["cohorts"][name]["note"])
        self.assertIn("sample too small to conclude",
                      report["comparison"]["recommendation"])
        # Above the gate the caveat clears (min_n=2: every cohort has
        # n_graded >= 2, and the best cohort — kept — has n_graded=2).
        report2 = vc.compare(_handbuilt_scored_legs(), "2026-12-02", min_n=2)
        self.assertFalse(report2["cohorts"]["engine"]["below_min_n"])
        self.assertIsNone(report2["cohorts"]["engine"]["note"])
        self.assertNotIn("sample too small to conclude",
                         report2["comparison"]["recommendation"])

    def test_recommendation_names_best_cohort_by_hit_rate(self):
        report = vc.compare(_handbuilt_scored_legs(), "2026-12-02", min_n=3)
        # kept 100% (ROI 0.75) beats swapped 50% and engine 66.7%.
        self.assertEqual(report["comparison"]["best_by_hit_rate"], "kept")
        self.assertTrue(
            report["comparison"]["recommendation"].startswith("kept had the "
                                                             "better hit rate"))

    def test_empty_swapped_cohort_is_no_data_not_zero(self):
        legs = [dict(l, verifier_action="KEEP")
                for l in _handbuilt_scored_legs()]
        report = vc.compare(legs, "2026-12-02")
        sw = report["cohorts"]["swapped"]
        self.assertEqual(sw["n"], 0)
        self.assertIsNone(sw["hit_rate"])
        self.assertIsNone(sw["roi"])
        self.assertIn("no graded legs", sw["note"])
        self.assertIn("swapped no data",
                      report["comparison"]["recommendation"])

    def test_build_scored_legs_grades_engine_and_board_picks(self):
        # Real grading: engine Away loses 2-1, swapped Home wins 2-1;
        # DNB Home pushes on a 1-1 draw.
        run_log = nrl.build_run_log("2026-12-02", [
            nrl.build_leg_record(
                "sr:match:500", _pick("1X2", "Away", 2.50), "SWAP",
                board_pick=_pick("1X2", "Home", 2.00),
                swap=_swap_record("SW-2", "S1", _pick("1X2", "Home", 2.00))),
            nrl.build_leg_record(
                "sr:match:501",
                _pick("Draw No Bet", "Home", 1.80, "draw_no_bet"),
                "KEEP_LABELLED", label="thin data"),
        ])
        verdicts = [
            {"eventId": "sr:match:500", "market": "1X2", "outcome": "Away",
             "odds": 2.50},
            {"eventId": "sr:match:501", "market": "Draw No Bet",
             "outcome": "Home", "odds": 1.80},
        ]
        results_by_id = {
            "sr:match:500": {"eventId": "sr:match:500",
                             "home_score": 2, "away_score": 1},
            "sr:match:501": {"eventId": "sr:match:501",
                             "home_score": 1, "away_score": 1},
        }
        scored, problems = vc.build_scored_legs(run_log, verdicts,
                                                results_by_id)
        self.assertEqual(problems, [])
        self.assertEqual(scored[0]["engine"]["grade"], "L")   # Away lost
        self.assertEqual(scored[0]["board"]["grade"], "W")    # Home won
        self.assertEqual(scored[0]["engine"]["profit_units"], -1.0)
        self.assertEqual(scored[0]["board"]["profit_units"], 1.0)
        self.assertEqual(scored[1]["engine"]["grade"], "P")   # DNB draw
        self.assertEqual(scored[1]["board"]["grade"], "P")

    @requires_path("~/workspace/daily-runs/2026-12-01/results_v3v4_review.json")
    def test_dry_run_on_1dec_v3_review(self):
        report, _ = vc.compare_from_review(REVIEW_1DEC, "2026-12-01",
                                           set_name="v3")
        c = report["cohorts"]
        eng = c["engine"]
        # v3 aggregates in the review file: 62 picks, 33W/27L/2P,
        # hit 0.55, profit -3.29, roi -0.0531.
        self.assertEqual((eng["n"], eng["n_graded"], eng["n_win"],
                          eng["n_loss"], eng["n_push"]),
                         (62, 62, 33, 27, 2))
        self.assertEqual(eng["hit_rate"], 0.55)
        self.assertEqual(eng["profit_units"], -3.29)
        self.assertEqual(eng["roi"], -0.0531)
        self.assertEqual(c["swapped"]["n"], 0)
        self.assertIsNone(c["swapped"]["hit_rate"])
        self.assertTrue(c["engine"]["below_min_n"])  # 62 < 300
        self.assertIn("sample too small to conclude",
                      report["comparison"]["recommendation"])


class TestReviewWiring(unittest.TestCase):
    def _synthetic_run_dir(self, with_run_log=True):
        tmp = _tmpdir()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        run_dir = os.path.join(tmp, "2026-12-02")
        os.makedirs(run_dir)
        verdicts = [
            {"eventId": "sr:match:600", "verdict": "SELECTION",
             "home": "Alpha", "away": "Beta", "league": "Test League",
             "kickoff_wat": "2026-12-02 12:00:00+01:00",
             "market": "1X2", "market_family": "1x2", "specifier": "",
             "outcome": "Home", "odds": 2.00, "confidence": 70,
             "raw_prob": 55, "raw_edge": 5.0, "combined_score": 65.0},
            {"eventId": "sr:match:601", "verdict": "SELECTION",
             "home": "Gamma", "away": "Delta", "league": "Test League",
             "kickoff_wat": "2026-12-02 13:00:00+01:00",
             "market": "1X2", "market_family": "1x2", "specifier": "",
             "outcome": "Away", "odds": 2.50, "confidence": 70,
             "raw_prob": 55, "raw_edge": 5.0, "combined_score": 65.0},
            {"eventId": "sr:match:602", "verdict": "SELECTION",
             "home": "Epsilon", "away": "Zeta", "league": "Test League",
             "kickoff_wat": "2026-12-02 14:00:00+01:00",
             "market": "Draw No Bet", "market_family": "draw_no_bet",
             "specifier": "", "outcome": "Home", "odds": 1.80,
             "confidence": 70, "raw_prob": 55, "raw_edge": 5.0,
             "combined_score": 65.0},
        ]
        results = {"fixtures": [
            {"eventId": "sr:match:600", "home_score": 2, "away_score": 1},
            {"eventId": "sr:match:601", "home_score": 2, "away_score": 1},
            {"eventId": "sr:match:602", "home_score": 1, "away_score": 1},
        ]}
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump(verdicts, f)
        with open(os.path.join(run_dir, "results.json"), "w") as f:
            json.dump(results, f)
        # Delivered board proof: the writing scoring path refuses
        # a codeless board since 25 Dec 2026.
        with open(os.path.join(run_dir, "codes.json"), "w") as f:
            json.dump({"codes": {"3 odds": "ABC123"}}, f)
        if with_run_log:
            legs = [
                nrl.build_leg_record(
                    "sr:match:600",
                    _pick("1X2", "Home", 2.00), "KEEP",
                    evidence_audit={"verdict": "supported"},
                    agreement={"result": "agree"}),
                nrl.build_leg_record(
                    "sr:match:601",
                    _pick("1X2", "Away", 2.50), "SWAP",
                    board_pick=_pick("1X2", "Home", 2.00),
                    swap=_swap_record("SW-3", "S1",
                                      _pick("1X2", "Home", 2.00)),
                    evidence_audit={"verdict": "supported"},
                    agreement={"result": "mismatch"}),
                nrl.build_leg_record(
                    "sr:match:602",
                    _pick("Draw No Bet", "Home", 1.80, "draw_no_bet"),
                    "KEEP_LABELLED", label="thin data",
                    evidence_audit={"verdict": "weakly_supported"},
                    agreement={"result": "unverifiable"}),
            ]
            log = nrl.build_run_log("2026-12-02", legs)
            nrl.write_run_log_atomic(
                os.path.join(run_dir, nrl.run_log_filename("2026-12-02")),
                log)
        return run_dir

    def test_wiring_calls_comparison_and_writes_section(self):
        scoring = _load_staged_scoring()
        run_dir = self._synthetic_run_dir(with_run_log=True)
        rc = scoring.main(["--run-dir", run_dir, "--write"])
        self.assertEqual(rc, 0)
        with open(os.path.join(run_dir, "scores.json")) as f:
            scores = json.load(f)
        vc_section = scores.get("verifier_comparison")
        self.assertIsNotNone(vc_section, "scores.json has no "
                             "verifier_comparison section")
        self.assertEqual(vc_section.get("status"), "ok")
        c = vc_section["cohorts"]
        # engine: W, L, P -> hit 1/2, profit 0.00; swapped: W -> hit 1.0;
        # kept: W, P -> hit 1.0; board: W, W, P -> hit 1.0.
        self.assertEqual((c["engine"]["n"], c["engine"]["hit_rate"],
                          c["engine"]["profit_units"]), (3, 0.5, 0.0))
        self.assertEqual((c["swapped"]["n"], c["swapped"]["hit_rate"]),
                         (1, 1.0))
        self.assertEqual((c["kept"]["n"], c["kept"]["hit_rate"]), (2, 1.0))
        self.assertEqual(c["board"]["hit_rate"], 1.0)
        self.assertEqual(vc_section["comparison"]["best_by_hit_rate"],
                         "swapped")  # tie 1.0 hit rate, swapped ROI wins
        self.assertIn("swapped had the better hit rate",
                      vc_section["comparison"]["recommendation"])

    def test_wiring_without_run_log_is_not_available_not_a_crash(self):
        scoring = _load_staged_scoring()
        run_dir = self._synthetic_run_dir(with_run_log=False)
        rc = scoring.main(["--run-dir", run_dir, "--write"])
        self.assertEqual(rc, 0)
        with open(os.path.join(run_dir, "scores.json")) as f:
            scores = json.load(f)
        vc_section = scores.get("verifier_comparison")
        self.assertEqual(vc_section.get("status"), "not_available")
        self.assertIn("no neural run log", vc_section.get("reason", ""))

    @requires_path("~/workspace/goals/daily-oracle-report-pipeline/files/scoring.py")
    def test_patch_already_applied_to_live_scoring(self):
        """Post-landing form (2 Dec 2026): the NE9 wiring is already IN
        the live scoring.py (landed with the GOAT Neural Engine), and
        this test proves the wiring is present in the live file.

        NOTE (5 Dec 2026, M1 / REVIEW3): this test used to prove the
        wiring by a REVERSE dry-run of staging/scoring_ne9.patch
        against a copy of the live file — it succeeded iff the patched
        hunks were in the file. That round-trip broke on 5 Dec when
        parallel Nightly Scorecard work inserted code adjacent to the
        NE9 wiring in the live file (--runs-root at :773-775, scorecard
        block at :873-891), so patch hunks #2/#3 failed on context even
        though every NE9 wiring piece was still present. A patch
        round-trip is fragile by design: any adjacent live edit breaks
        it. The test now asserts the four wiring pieces directly in
        the live file instead, which keeps the intent (the NE9 wiring
        is present in live scoring.py) without coupling the suite to
        unrelated live drift. The patch file itself is NOT regenerated
        (it is NE9-only; the scorecard hunks must not be folded in).
        Pre-landing this test was
        test_patch_applies_cleanly_to_live_scoring (forward dry-run +
        apply + compare against the staged copy)."""
        live = os.path.join(LIVE, "scoring.py")
        with open(live, "rb") as f:
            data = f.read()
        # 1. The comparison function definition (was patch hunk #1).
        self.assertIn(b"def add_verifier_comparison", data,
                      "NE9 wiring entry point missing from live scoring.py")
        # 2. The --run-log CLI argument (was patch hunk #2).
        self.assertIn(b'ap.add_argument("--run-log"', data,
                      "--run-log argument missing from live scoring.py")
        self.assertIn(b"run_log_path=args.run_log", data,
                      "--run-log argument never passed through in live "
                      "scoring.py")
        # 3. The scores["verifier_comparison"] call (was patch hunk #3).
        self.assertIn(b'scores["verifier_comparison"] '
                      b'= add_verifier_comparison(', data,
                      'scores["verifier_comparison"] assignment missing '
                      "from live scoring.py")
        # 4. The vc print block (was patch hunk #4).
        self.assertIn(b'vc = scores.get("verifier_comparison")', data,
                      "verifier_comparison print block missing from live "
                      "scoring.py")


if __name__ == "__main__":
    unittest.main()
