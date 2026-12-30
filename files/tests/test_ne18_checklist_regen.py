"""NE18 regression tests for the 2 Dec 2026 checklist-regen fixes (B12/B13/B15).

Live copy: run from the pipeline files dir with
    python3 -m unittest tests.test_ne18_checklist_regen -v
It loads ONLY the staged modules (run_checklist, story_selector,
story_validator, build_report) plus the staged test helpers. It never
touches the live pipeline, the run folder, Telegram or booking.

B12 -- slip-build uses the approved 12 slip names (slips_config.json
display names), not the retired 22.
B13 -- st-story-line counts against the RENDERED board (verdicts.json),
and the renderer emits an explicit "Story: no bet" line for story
no-bet fixtures.
B15 -- the story engine's step-down applies only to the distance leg,
and selection admits only legs satisfying V-L1 (at most one rung below
the distance line) AND V-L2 (a reason recorded when the selected line
differs from the distance line).
"""
import copy
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # live: test lives in tests/, modules one level up
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.join(STAGE, "tests"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = _load("run_checklist", os.path.join(STAGE, "run_checklist.py"))
ss = _load("story_selector", os.path.join(STAGE, "story_selector.py"))
sv = _load("story_validator", os.path.join(STAGE, "story_validator.py"))
br = _load("build_report", os.path.join(STAGE, "build_report.py"))
from ci_skip import has_path, load_json_file  # noqa: E402
import test_story_selector as tst  # staged copy; packet builder + select_full
import repro_b15  # staged; SHOTS-heavy packet mirroring sr:match:72221446

# Test-change-reason: strategy slips (17 Dec 2026) replaced the
# approved 12 with 16 categories; audit 18 Dec 2026 adds EV+ Six,
# Verified Three and Plus-Line Away Five, and three_odds was
# restored as "3 odds" and PR #719 enhanced, for 21 total.
# DS19 slips (PR #829): Steady 2 renamed Double Pick plus Single
# Pick, slip-score Top 3 / Short 5 / Top 8, Non-Under Three and
# Singles Basket, for 27 total.
# Test-change-reason: Peter retired Top 3, Short 5, Top 8,
# Non-Under Three, Verified Three and Plus-Line Away Five on
# 23 Dec 2026 and renamed Corners 10 display to Corners Rush
# 10, leaving twenty-one. Peter added five Best 40 categories
# 28 Dec 2026 for twenty-six active categories in total.
APPROVED_26 = ["3 odds", "3.0 Odds Enhanced", "Double Pick", "Steady 5", "Bold 10", "Bold 20",
               "Long 50", "Long 100+", "Goal Rush", "Corners Rush 10",
               "Halves 10", "Value Picks", "Banker Treble",
               "Clean Sheet", "Single Pick",
               "Singles Basket (separate codes)",
               "EV+ Six", "Lottery ticket", "xG 10",
               "NONSENIOR", "Overnight", "Oracle only Best 40",
               "GOAT only Best 40", "Oracle and GOAT Best 40",
               "Oracle and GOAT Agreement 40", "Arbiter Best 40"]
RETIRED = ["Strongest 5", "Top 3 treble", "3 odds slip", "Top 10 singles",
           "Best value 5", "Value acca, max 10", "Top Best 20", "40 best",
           "Goals", "Match result", "Handicap & DNB", "BTTS", "Halves",
           "Team goals", "Corners", "Cards & stats", "Morning",
           "Afternoon", "Night", "High-odds acca"]


def verdict(**kw):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "level": "Senior",
         "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "verdict": "SELECTION", "market": "Over/Under",
         "market_family": "totals", "market_id": "18", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 80,
         "raw_edge": 5.0, "confidence": 70, "implied_prob": 76.9,
         "value_edge": 3.0, "combined_score": 70.0, "previews_found": 10,
         "thin_data": False,
         "score_breakdown": {"edge": 70, "confidence": 70, "data": 70,
                             "lowvar": 70, "news": 70},
         "evaluated_families": {k: "x" for k in
                                ("1x2", "double_chance", "draw_no_bet",
                                 "asian_handicap", "handicap_3way", "totals",
                                 "asian_totals", "team_totals", "btts",
                                 "both_halves", "halves", "result_and_totals",
                                 "goal_bounds", "to_qualify", "corners",
                                 "cards_shots_fouls_offsides")},
         "pivoted": False}
    v.update(kw)
    return v


def event(**kw):
    e = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "marketCount_listing": 5,
         "odds": {"markets": [{"name": "1X2"}, {"name": "Over/Under"}]},
         "stats": {"stats_season_goals": True,
                   "stats_season_fixtures": True, "h2h": []},
         "statscoverage": {"odds_present": True, "xg_present": True,
                           "weather_present": True, "elo_present": True}}
    e.update(kw)
    return e


def coverage(**kw):
    c = {"odds_present_share": 1.0, "stats_present_share": 1.0,
         "xg_share": 1.0, "weather_share": 1.0, "elo_share": 1.0,
         "leagues_total": 1}
    c.update(kw)
    return c


class ChecklistHarness(unittest.TestCase):
    """Minimal run_checklist driver: temp run dir, main(), checklist.json."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.vs = [verdict()]
        self.ev = [event()]
        self.slips = {"top_10": {"legs": [dict(self.vs[0])]}}
        self.story = None
        self.report_html = None

    def write(self):
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump(self.vs, f)
        with open(os.path.join(self.dir, "events.json"), "w") as f:
            json.dump(self.ev, f)
        with open(os.path.join(self.dir, "coverage.json"), "w") as f:
            json.dump(coverage(), f)
        with open(os.path.join(self.dir, "slips.json"), "w") as f:
            json.dump(self.slips, f)
        if self.story is not None:
            with open(os.path.join(self.dir, "story_verdicts.json"), "w") as f:
                json.dump(self.story, f)
        if self.report_html is not None:
            with open(os.path.join(self.dir, "report.html"), "w") as f:
                f.write(self.report_html)

    def check(self, extra=None):
        self.write()
        args = ["run_checklist.py", self.dir, "--verdicts", "verdicts.json",
                "--slips", "slips.json", "--report", "no_such_report.html"]
        if extra:
            args += extra
        old = sys.argv
        sys.argv = args
        try:
            rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(self.dir, "checklist.json")) as f:
            out = json.load(f)
        return {i["id"]: i for i in out["items"]}


# ---------------------------------------------------------------- B12
class TestB12ApprovedSlips(ChecklistHarness):
    def _slips(self, names):
        # Six legs at 2.00 odds: every named ladder slip clears
        # half its target, so no slip reads below-half empty.
        # One shared 1.30 leg made Bold 10 and above silent
        # empty under the feasible-core gate.
        legs = [dict(self.vs[0], combined_score=70.0, odds=2.0,
                     eventId="sr:match:%d" % (100 + i))
                for i in range(6)]
        return {n: {"legs": legs, "combined_odds": 64.0}
                for n in names}

    def test_new_approved_names_pass(self):
        self.slips = self._slips(["Double Pick", "Long 100+",
                                  "Lottery ticket", "Value Picks",
                                  "Banker Treble", "Clean Sheet",
                                  "Corners Rush 10"])
        items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS",
                         items["slip-build"]["evidence"])

    def test_all_twenty_six_approved_names_pass(self):
        self.slips = self._slips(APPROVED_26)
        items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS",
                         items["slip-build"]["evidence"])

    def test_retired_name_still_fails(self):
        self.slips = self._slips(["Strongest 5"])
        items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("approved 26", items["slip-build"]["evidence"])
        self.assertIn("Strongest 5", items["slip-build"]["evidence"])

    def test_every_retired_name_fails(self):
        for name in RETIRED:
            if name in ("Overnight",):
                continue  # still approved under strategy slips
            self.slips = self._slips([name])
            items = self.check()
            self.assertEqual(items["slip-build"]["status"], "FAIL", name)

    def test_unknown_name_still_fails(self):
        self.slips = self._slips(["Mystery slip"])
        items = self.check()
        self.assertEqual(items["slip-build"]["status"], "FAIL")
        self.assertIn("approved 26", items["slip-build"]["evidence"])

    def test_rerun_categories_still_allowed(self):
        self.slips = self._slips(["top_10", "top_40", "over15_3odds"])
        items = self.check()
        self.assertEqual(items["slip-build"]["status"], "PASS",
                         items["slip-build"]["evidence"])


# ---------------------------------------------------------------- B13
def _story_verdict(eid, no_bet=False):
    if no_bet:
        return {"eventId": eid, "home": "H", "away": "A",
                "league": "2. Liga", "kickoff_wat": "2026-12-02 17:00",
                "no_bet": True, "no_bet_reason_code": "no_markets",
                "thin_data": True, "story": None, "selection": None,
                "legs": [], "data_100": None}
    return {"eventId": eid, "home": "H", "away": "A",
            "league": "Premier League", "kickoff_wat": "2026-12-02 18:00",
            "no_bet": False, "thin_data": False, "data_100": 80,
            "story": "GOALS",
            "selection": {"story": "GOALS", "market": "Over/Under",
                          "line": 1.5, "line_distance": 1.5,
                          "line_selected": 1.5, "odds": 1.30,
                          "final_p": 0.70, "direction": "over",
                          "step_down_reason": None, "pivoted": False,
                          "p_stats": 0.70, "p_fair": 0.60},
            "legs": [], "central": None, "adjustments": []}


class TestB13StoryLineRenderer(unittest.TestCase):
    def test_no_bet_renders_explicit_line(self):
        out = br.render_story_line(_story_verdict("sr:match:1", no_bet=True))
        self.assertIn("class='story-line'", out)
        self.assertIn("no bet", out)
        self.assertIn("no story markets offered", out)

    def test_data_void_no_bet_reason(self):
        v = _story_verdict("sr:match:1", no_bet=True)
        v["no_bet_reason_code"] = "data_void"
        out = br.render_story_line(v)
        self.assertIn("no eligible story market", out)

    def test_normal_verdict_still_renders(self):
        out = br.render_story_line(_story_verdict("sr:match:1"))
        self.assertIn("class='story-line'", out)
        self.assertIn("GOALS", out)

    def test_no_story_verdict_renders_nothing(self):
        self.assertEqual(br.render_story_line(None), "")
        self.assertEqual(br.render_story_line("not-a-dict"), "")


class TestB13StoryLineChecklist(ChecklistHarness):
    def _regen_shape(self, n_lines=161):
        # 161 rendered fixtures, 179 story verdicts (18 kicked off),
        # 1 story no-bet among the rendered (sr:match:77014694 shape).
        self.vs = [verdict(eventId="sr:match:%d" % (1000 + i),
                           home="Home %d" % i) for i in range(161)]
        self.ev = [event(eventId="sr:match:%d" % (1000 + i))
                   for i in range(161)]
        s_vs = [_story_verdict("sr:match:%d" % (1000 + i))
                for i in range(161)]
        s_vs[0] = _story_verdict("sr:match:1000", no_bet=True)
        s_vs += [_story_verdict("sr:match:%d" % (2000 + i))
                 for i in range(18)]
        self.story = {"mode": "live", "verdicts": s_vs}
        lines = ["<p class='story-line'>Story: <b>GOALS</b></p>"] * 160
        lines.append("<p class='story-line'>Story: <b>no bet</b> &middot; "
                     "no story markets offered</p>")
        self.report_html = "\n".join(lines[:n_lines])

    def test_regen_shape_passes(self):
        self._regen_shape(n_lines=161)
        items = self.check()
        self.assertEqual(items["st-story-line"]["status"], "PASS",
                         items["st-story-line"]["evidence"])
        self.assertIn("161 story lines = 161 verdicts",
                      items["st-story-line"]["evidence"])

    def test_genuinely_missing_line_still_fails(self):
        self._regen_shape(n_lines=160)
        items = self.check()
        self.assertEqual(items["st-story-line"]["status"], "FAIL")
        self.assertIn("160 story lines but the board has 161 verdicts",
                      items["st-story-line"]["evidence"])

    def test_old_denominator_shape_would_have_failed(self):
        # 161 lines against 179 story verdicts: the OLD check compared
        # against len(story verdicts) and failed this exact shape.
        self._regen_shape(n_lines=161)
        self.assertEqual(len(self.story["verdicts"]), 179)
        self.assertEqual(len(self.vs), 161)


# ---------------------------------------------------------------- B15
class TestB15SelectionGuard(unittest.TestCase):
    def _legs(self):
        # One (story, market) ladder, offered lines 1.5..12.5, distance 11.5.
        return [{"story": "SHOTS", "market": "Total Shots", "line": l,
                 "line_distance": 11.5, "line_selected": l,
                 "step_down_reason": None}
                for l in (1.5, 2.5, 4.5, 5.5, 7.5, 8.5, 11.5, 12.5)]

    def test_distance_leg_selectable(self):
        legs = self._legs()
        self.assertTrue(ss._line_rules_selectable(legs[6], legs))

    def test_one_rung_below_with_reason_selectable(self):
        legs = self._legs()
        stepped = dict(legs[5], line_selected=8.5,
                       step_down_reason="stepped down one rung to 8.5")
        self.assertTrue(ss._line_rules_selectable(stepped, legs))

    def test_one_rung_below_without_reason_not_selectable(self):
        # A plain leg one rung below the distance line fails V-L2
        # (no step-down reason recorded) and must not be selectable.
        legs = self._legs()
        self.assertFalse(ss._line_rules_selectable(legs[5], legs))

    def test_many_rungs_below_with_reason_not_selectable(self):
        legs = self._legs()
        far = dict(legs[1], line_selected=2.5,
                   step_down_reason="stepped down one rung to 2.5")
        self.assertFalse(ss._line_rules_selectable(far, legs))

    def test_above_distance_without_reason_not_selectable(self):
        legs = self._legs()
        self.assertFalse(ss._line_rules_selectable(legs[7], legs))

    def test_line_less_leg_selectable(self):
        legs = self._legs()
        lineless = {"story": "BTTS", "market": "BTTS", "line": None,
                    "line_distance": None, "line_selected": None}
        self.assertTrue(ss._line_rules_selectable(lineless, legs))


class TestB15ShotsRepro(unittest.TestCase):
    def test_shots_packet_no_longer_picks_far_below_line(self):
        event, fd_row, last5, enr = repro_b15.build_packet()
        v = ss._select_fixture_impl(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        sel = v.get("selection") or {}
        fails, _warns = sv.check_story_rules([v])
        self.assertEqual([f for f in fails if f.startswith("V-L1")], [],
                         "V-L1 still failing: %s (sel %s ld=%s ls=%s)"
                         % (fails, sel.get("market"),
                            sel.get("line_distance"), sel.get("line_selected")))
        self.assertEqual([f for f in fails if f.startswith("V-L2")], [],
                         "V-L2 failing: %s" % fails)
        # The far-below SHOTS line must not be the pick any more.
        self.assertFalse(sel.get("story") == "SHOTS"
                         and (sel.get("line_distance") or 0)
                         - (sel.get("line_selected") or 0) > 1.0,
                         "still picks a far-below SHOTS line: %r" % (sel,))

    def test_step_down_applies_only_to_distance_leg(self):
        event, fd_row, last5, enr = repro_b15.build_packet()
        v = ss._select_fixture_impl(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        for leg in v.get("legs") or []:
            if leg.get("step_down_reason") and leg.get("stepped_down_from"):
                self.assertEqual(leg["stepped_down_from"]["line"],
                                 leg.get("line_distance"),
                                 "step-down not from the distance leg: %r"
                                 % (leg,))

    def test_genuinely_over_stepped_pick_still_fails(self):
        # A hand-built over-stepped pick must still go red under V-L1
        # (the validator is unchanged; the guard is in the engine).
        v = tst.select_full()
        sel = v["selection"]
        if sel.get("line") is None:
            self.skipTest("selection has no line")
        sel["line_distance"] = 3.5
        sel["line_selected"] = 1.5
        fails, _w = sv.check_story_rules([v])
        self.assertTrue(any(f.startswith("V-L1") for f in fails), fails)

    def test_five_dry_run_shots_cases_pass_under_fix(self):
        # Simulate the FIXED selection on the 5 real dry-run SHOTS
        # verdicts (read-only) and require zero V-L1/V-L2 failures.
        # The fixed engine re-runs this selection live; the simulation
        # replays Step 8 exactly on the stored legs/scores.
        path = os.path.join(RUN, "story_verdicts.json")
        if not has_path(path):  # archived .json.gz counts present
            self.skipTest("dry-run story_verdicts.json not present")
        import sim_b15_new_picks as sim
        doc = load_json_file(path)
        ids = ["sr:match:72221442", "sr:match:72221446", "sr:match:72221448",
               "sr:match:72221450", "sr:match:72221432"]
        fixed = []
        for v in doc["verdicts"]:
            if v["eventId"] not in ids:
                continue
            v = copy.deepcopy(v)
            best, runner, legs = sim.fixed_selection(v)
            self.assertIsNotNone(best, "no compliant leg for %s" % v["eventId"])
            v["legs"] = legs
            v["selection"] = best
            v["story"] = best["story"]
            v["runner_up"] = runner
            fixed.append(v)
        self.assertEqual(len(fixed), 5)
        fails, _w = sv.check_story_rules(fixed)
        self.assertEqual([f for f in fails if f.startswith(("V-L1", "V-L2"))],
                         [], fails)

    def test_whole_dry_run_board_passes_under_fix(self):
        path = os.path.join(RUN, "story_verdicts.json")
        if not has_path(path):  # archived .json.gz counts present
            self.skipTest("dry-run story_verdicts.json not present")
        import sim_b15_new_picks as sim
        doc = load_json_file(path)
        slips = json.load(open(os.path.join(RUN, "slips.json")))
        bench = json.load(open(os.path.join(RUN, "story_benchmark.json")))
        fixed = []
        for v in doc["verdicts"]:
            v = copy.deepcopy(v)
            if v.get("no_bet") or not v.get("selection"):
                fixed.append(v)
                continue
            best, runner, legs = sim.fixed_selection(v)
            if best is None:
                v["no_bet"] = True
                v["selection"] = None
                v["story"] = None
            else:
                v["legs"] = legs
                v["selection"] = best
                v["story"] = best["story"]
                v["runner_up"] = runner
            fixed.append(v)
        fails, warns = sv.check_story_rules(fixed, slips=slips,
                                            benchmark=bench)
        self.assertEqual(fails, [], fails)


if __name__ == "__main__":
    unittest.main()
