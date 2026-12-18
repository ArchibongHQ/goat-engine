#!/usr/bin/env python3
"""NE19 wiring-lists regression tests (2 Dec 2026).

Covers the three NE19 fixes against the STAGED copies in this directory:
  1. THIN-DATA WIRING -- BLOCKED (row-shape evidence only, no patch):
     the football-data envelope unwrap alone does not fix the wiring
     because the packet-block row shape is not the fd_row shape
     build_features reads. These tests pin the evidence so the block
     cannot be silently "fixed" by an unwrap-only patch.
  2. D12 STALE "APPROVED 22" LISTS (verify_board.py +
     goat_verifier_rederive.py): the approved 13 slip names (incl. Top 5, F-329), the old 22
     retired, "approved 22" wording gone, D12 arithmetic untouched.
  3. V-N1 STALE SENIOR-SLIP NAMES (story_validator.py): the small
     high-conviction slip is Tier 1 "3 odds".

Run from this directory:
  TMPDIR=$HOME/workspace/scratch/neural-engine python3 -m unittest \\
      test_ne19_wiring_lists -v
Stdlib only. Reads the 2 Dec run folder read-only; writes nothing
outside the temp dir unittest creates.
"""
import importlib.util
import json
import os
import sys
import unittest
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-02"

# Staged copies first (so goat_verifier_rederive resolves to the staged
# file); live dir second (its sibling imports, e.g.
# goat_verifier_market_model, are not staged).
sys.path.insert(0, LIVE)
sys.path.insert(0, HERE)


# Live copy: the patched modules live one level up from tests/ (the
# pipeline files dir), not beside this test file as in staging.
MODULES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def _load_staged(name):
    path = os.path.join(MODULES, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vb = _load_staged("verify_board")
sv = _load_staged("story_validator")
# Repo copy wins: LIVE ahead of MODULES silently tested the live
# tree's engine package instead of this checkout.
sys.path.insert(0, MODULES)
from engine import goat_verifier_rederive as rd

# Test-change-reason: strategy slips (17 Dec 2026) replaced the
# approved 13 with 16 categories; audit 18 Dec 2026 added three
# slips, restored three_odds first and PR #719 enhanced, 21 total.
APPROVED_21_DISPLAY = (
    "3 odds", "3.0 Odds Enhanced", "Steady 2", "Steady 5", "Bold 10", "Bold 20", "Long 50",
    "Long 100+", "Goal Rush", "Corners 10", "Halves 10",
    "Value Picks", "Banker Treble", "Clean Sheet",
    # Audit 18 Dec 2026: 3 new slips, 21 with enhanced.
    "EV+ Six", "Verified Three", "Plus-Line Away Five",
    "Lottery ticket", "xG 10", "NONSENIOR", "Overnight",
)
APPROVED_21_NORM = (
    "3odds", "30oddsenhanced", "steady2", "steady5", "bold10", "bold20", "long50", "long100",
    "goalrush", "corners10", "halves10", "valuepicks",
    "bankertreble", "cleansheet", "evplussix", "verifiedthree",
    "pluslineawayfive", "lotteryticket", "xg10",
    "nonsenior", "overnight",
)
RETIRED_STRATEGY_NORM = (
    "top5", "100odds", "1000odds", "20000odds",
    "defensible10", "matchresult10",
)
RETIRED_22_DISPLAY = (
    "Strongest 5", "Top 3 treble", "3 odds slip", "Top 10 singles",
    "Best value 5", "Defensible 10", "Value acca, max 10", "Top Best 20",
    "40 best", "Goals", "Match result", "Handicap & DNB", "BTTS", "Halves",
    "Team goals", "Corners", "Cards & stats", "Morning", "Afternoon",
    "Night", "Overnight", "High-odds acca",
)
# The 20 old names that are retired outright ("Defensible 10" and
# "Overnight" carry over into the approved 13).
RETIRED_20_NORM = (
    "strongest5", "top3treble", "3oddsslip", "top10singles",
    "bestvalue5", "valueaccamax10", "topbest20",
    "40best", "goals", "matchresult", "handicapdnb", "btts", "halves",
    "teamgoals", "corners", "cardsstats", "morning", "afternoon",
    "night", "highoddsacca",
)


def _regen_slips_and_verdicts():
    with open(os.path.join(RUN_DIR, "slips.json")) as fh:
        slips_raw = json.load(fh)
    with open(os.path.join(RUN_DIR, "verdicts.json")) as fh:
        verdicts = json.load(fh)
    if isinstance(verdicts, dict):
        verdicts = verdicts.get("verdicts", [])
    by_id = {v["eventId"]: v for v in verdicts
             if isinstance(v, dict) and v.get("eventId")}
    return slips_raw, by_id


def _non_senior_verdict(eid="sr:match:1"):
    return {"eventId": eid, "routing": {"senior_eligible": False},
            "selection": {"market": "Over/Under 1.5", "odds": 1.30,
                          "final_p": 0.75},
            "thin_data": False, "data_100": 80}


@requires_fixture("runs_2026_12_02")
class TestFix1BlockedByRowShape(unittest.TestCase):
    """Fix 1 is BLOCKED: the envelope unwrap alone is not a fix.

    Evidence pinned here (real 2 Dec football_data.json):
    blocks ARE keyed by eventId, but a packet-block row carries none of
    the top-level keys build_features reads as fd_row ("home" /
    "home_block" / "away" / "away_block"); the venue rates live nested
    under teams.{home,away}.season_rates. Worse, fd_covered is
    bool(fd_row), and even the 163 UNCOVERED rows are non-empty dicts,
    so an unwrap-only patch awards the +20 football-data Data points
    to fixtures with no football-data at all while venue_n stays 0 --
    the NE19 unwrap-only replay produced data_100 20 -> 40 on all 178
    picks with thin_data still 179/179, i.e. 178 V-T1 failures. The
    correct adaptation already exists in ne2_packet_adapter.py (a
    staging helper, not wired into the CLI); wiring it in is a
    coordinator decision, not a small list/wiring change.
    """

    def test_envelope_blocks_keyed_by_event_id(self):
        with open(os.path.join(RUN_DIR, "football_data.json")) as fh:
            fd = json.load(fh)
        self.assertIsInstance(fd, dict)
        self.assertIn("blocks", fd)
        self.assertEqual(len(fd["blocks"]), 179)
        self.assertTrue(all(k.startswith("sr:match:")
                            for k in fd["blocks"]))

    def test_covered_rows_carry_no_fd_row_home_away_keys(self):
        with open(os.path.join(RUN_DIR, "football_data.json")) as fh:
            fd = json.load(fh)
        covered = [r for r in fd["blocks"].values() if r.get("covered")]
        self.assertEqual(len(covered), 16)
        for row in covered:
            for key in ("home", "away", "home_block", "away_block"):
                self.assertNotIn(key, row)

    def test_rates_live_under_teams_season_rates(self):
        with open(os.path.join(RUN_DIR, "football_data.json")) as fh:
            fd = json.load(fh)
        covered = [r for r in fd["blocks"].values() if r.get("covered")]
        row = covered[0]
        sr = row["teams"]["home"]["season_rates"]
        for key in ("goals_for_home", "goals_against_home", "matches"):
            self.assertIn(key, sr)

    def test_uncovered_rows_are_nonempty_dicts(self):
        # The fd_covered trap: bool(fd_row) is True for these, so an
        # unwrap-only patch would credit football-data to all 179.
        with open(os.path.join(RUN_DIR, "football_data.json")) as fh:
            fd = json.load(fh)
        uncovered = [r for r in fd["blocks"].values()
                     if not r.get("covered")]
        self.assertEqual(len(uncovered), 163)
        self.assertTrue(all(isinstance(r, dict) and len(r) > 0
                            for r in uncovered))
        self.assertTrue(all(bool(r) for r in uncovered))


class TestFix2VerifyBoardD12(unittest.TestCase):
    def test_approved_list_is_exactly_the_twenty_one(self):
        self.assertEqual(tuple(vb.APPROVED_SLIP_CATEGORIES),
                         APPROVED_21_NORM)
        self.assertEqual(len(APPROVED_21_NORM), 21)

    def test_retired_list_holds_the_old_names(self):
        for name in RETIRED_20_NORM + RETIRED_STRATEGY_NORM:
            self.assertIn(name, vb.RETIRED_SLIP_CATEGORIES)
        # Overnight carries over and 3 odds is restored:
        # both approved, neither retired.
        self.assertNotIn("overnight", vb.RETIRED_SLIP_CATEGORIES)
        self.assertNotIn("3odds", vb.RETIRED_SLIP_CATEGORIES)

    def test_no_approved_22_wording_left(self):
        with open(os.path.join(MODULES, "verify_board.py")) as fh:
            src = fh.read()
        self.assertNotIn("approved 22", src)

    @requires_fixture("runs_2026_12_02")
    def test_regen_slips_flag_retired_names_only(self):
        # The 2 Dec regen board is historical: its retired names
        # must now be findings, its carry-over names must pass.
        slips_raw, by_id = _regen_slips_and_verdicts()
        names = [s["name"] for s in slips_raw["slips"]]
        self.assertGreater(len(names), 0)
        rep = vb.check_slip_arithmetic(slips_raw, names, by_id)
        for name in names:
            self.assertEqual(
                rep["categories"][name]["category_ok"],
                name in APPROVED_21_DISPLAY, name)

    @requires_fixture("runs_2026_12_02")
    def test_each_retired_display_name_is_a_finding(self):
        _slips, by_id = _regen_slips_and_verdicts()
        for name in RETIRED_22_DISPLAY:
            if name in ("Overnight",):
                continue  # carry-over: approved, not retired
            rep = vb.check_slip_arithmetic(
                {"slips": [{"name": name, "legs": []}]}, [name], by_id)
            self.assertTrue(
                any("retired slip category" in f
                    or "approved strategy" in f
                    for f in rep["findings"]),
                name)
            self.assertFalse(rep["categories"][name]["category_ok"], name)

    @requires_fixture("runs_2026_12_02")
    def test_d12_arithmetic_untouched(self):
        # 51 legs flagged over the 50 cap; misranking flagged.
        _slips, by_id = _regen_slips_and_verdicts()
        legs51 = [{"eventId": "sr:match:x%02d" % i,
                   "combined_score": 90.0 - i} for i in range(51)]
        rep = vb.check_slip_arithmetic(
            {"slips": [{"name": "Steady 2", "legs": legs51}]},
            ["Steady 2"], by_id)
        self.assertTrue(any("51 legs" in f and "> 50" in f
                            for f in rep["findings"]))
        bad_rank = [{"eventId": "sr:match:a", "combined_score": 80.0},
                    {"eventId": "sr:match:b", "combined_score": 90.0}]
        rep = vb.check_slip_arithmetic(
            {"slips": [{"name": "Steady 2", "legs": bad_rank}]},
            ["Steady 2"], by_id)
        self.assertTrue(any("not ranked by score" in f
                            for f in rep["findings"]))


class TestFix2RederiveD12(unittest.TestCase):
    def test_approved_set_is_exactly_the_twenty_one_display_names(self):
        self.assertEqual(rd.APPROVED_CATEGORIES,
                         set(APPROVED_21_DISPLAY))

    def test_no_approved_22_wording_left(self):
        # Phase 5: the rederive module moved into engine/.
        with open(os.path.join(MODULES, "engine",
                               "goat_verifier_rederive.py")) as fh:
            src = fh.read()
        self.assertNotIn("approved 22", src)

    @requires_fixture("runs_2026_12_02")
    def test_each_approved_name_passes_the_name_check(self):
        _slips, by_id = _regen_slips_and_verdicts()
        for name in APPROVED_21_DISPLAY:
            findings = rd.check_slip_arithmetic(name, [], by_id)
            self.assertEqual(
                [f for f in findings if "approved" in f], [], name)

    @requires_fixture("runs_2026_12_02")
    def test_regen_slips_flag_retired_names_only(self):
        slips_raw, by_id = _regen_slips_and_verdicts()
        for slip in slips_raw["slips"]:
            findings = rd.check_slip_arithmetic(
                slip["name"], slip.get("legs", []), by_id)
            approved_findings = [f for f in findings
                                 if "approved" in f]
            if slip["name"] in APPROVED_21_DISPLAY:
                self.assertEqual(approved_findings, [], slip["name"])
            else:
                self.assertTrue(approved_findings, slip["name"])

    @requires_fixture("runs_2026_12_02")
    def test_retired_name_is_a_finding(self):
        _slips, by_id = _regen_slips_and_verdicts()
        findings = rd.check_slip_arithmetic("Strongest 5", [], by_id)
        self.assertTrue(any("not in the approved 21" in f
                            for f in findings))

    @requires_fixture("runs_2026_12_02")
    def test_d12_arithmetic_untouched(self):
        _slips, by_id = _regen_slips_and_verdicts()
        legs51 = ["sr:match:x%02d" % i for i in range(51)]
        findings = rd.check_slip_arithmetic("Steady 2", legs51, by_id)
        self.assertTrue(any("exceeds the 50-leg cap" in f
                            for f in findings))
        # Steady 2 ranks by confidence; misranking is a D12 finding.
        v = {"sr:match:a": {"confidence": 80.0},
             "sr:match:b": {"confidence": 90.0}}
        findings = rd.check_slip_arithmetic(
            "Steady 2", ["sr:match:a", "sr:match:b"], v)
        self.assertTrue(any("not ranked by confidence" in f
                            for f in findings))


class TestFix3VN1SeniorSlips(unittest.TestCase):
    def test_non_senior_in_3_odds_fails_with_small_slip_message(self):
        fails, _ = sv.check_story_rules(
            [_non_senior_verdict()],
            slips={"3 odds": [{"eventId": "sr:match:1"}]})
        self.assertTrue(any("small high-conviction slip '3 odds'" in f
                            for f in fails if f.startswith("V-N1")))

    def test_senior_only_board_passes(self):
        v = _non_senior_verdict()
        v["routing"] = {"senior_eligible": True}
        fails, _ = sv.check_story_rules(
            [v], slips={"3 odds": [{"eventId": "sr:match:1"}]})
        self.assertEqual([f for f in fails if f.startswith("V-N1")], [])

    def test_first_loop_still_fails_for_any_slip(self):
        # Pre-existing behaviour, confirmed in code: the first V-N1 loop
        # fires for ANY slip (except one literally named "non-senior")
        # containing a non-senior leg.
        fails, _ = sv.check_story_rules(
            [_non_senior_verdict()],
            slips={"Goals": [{"eventId": "sr:match:1"}]})
        self.assertTrue(any(f.startswith("V-N1") for f in fails))

    def test_retired_names_no_longer_get_small_slip_message(self):
        for name in ("Strongest 5", "Top 3 treble", "3 odds slip"):
            fails, _ = sv.check_story_rules(
                [_non_senior_verdict()],
                slips={name: [{"eventId": "sr:match:1"}]})
            self.assertFalse(
                any("small high-conviction slip" in f for f in fails),
                name)

    def test_twenty_thousand_odds_not_a_small_slip(self):
        # Decision: "20,000 odds" is an accumulate-until-20,000 slip
        # (7 Dec 2026, issue #8 — the old 23-leg pool union is
        # retired), not a small high-conviction slip. It still fails
        # via the first loop; it just never gets the small-slip
        # wording.
        fails, _ = sv.check_story_rules(
            [_non_senior_verdict()],
            slips={"20,000 odds": [{"eventId": "sr:match:1"}]})
        self.assertTrue(any(f.startswith("V-N1") for f in fails))
        self.assertFalse(any("small high-conviction slip" in f
                             for f in fails))


if __name__ == "__main__":
    unittest.main()
