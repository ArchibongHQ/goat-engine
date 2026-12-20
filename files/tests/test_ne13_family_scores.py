#!/usr/bin/env python3
"""NE13 tests: per-family combined_score recording (unblocks NE6 fix 9).

Run from the stage dir with the NE13 scratch TMPDIR (never the shared
/tmp):
  TMPDIR=$HOME/workspace/scratch/neural-engine/ne13-family-scores/tmp \
    python3 -m unittest discover -s tests -v

setUpModule runs golden_check.main() once (all four patched drivers in
scratch + the NE6 fix-9 check); the tests then assert on its outputs.
That run takes ~1-2 minutes — the drivers are the test.
"""
import ast
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from ci_skip import require_path_or_skip, require_fixture_or_skip

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRATCH = os.environ.get(
    "NE13_SCRATCH", "/home/hatch/workspace/scratch/neural-engine/ne13-family-scores")
RUN = os.path.join(SCRATCH, "run")
TMP = os.path.join(SCRATCH, "tmp")
NE1 = "/home/hatch/workspace/daily-runs/2026-12-02/builds/neural-engine/ne1-v4-scoring"
NE6 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # INTEGRATION: goat_merge.py is at the tree root

sys.path.insert(0, STAGE)
sys.path.insert(0, NE6)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # INTEGRATION: tests/golden_check.py

# No import-time TMPDIR assignment: importing this module must
# not redirect every later test and subprocess in the suite
# process into this fixed scratch dir (20 Dec 2026 suite
# investigation). setUpModule scopes TMPDIR to the golden
# run that needs it and restores the caller value after.

# Phase 1 (10 Dec 2026): the 22-key union — the 21 whitelist keys
# D-27 (10 Dec 2026): clean_sheet joins the whitelist.
# plus the ONE cut family (cards_shots_fouls_offsides), which the
# drivers now RECORD as evaluated-not-selected (F-228 ruling). Cut
# still means never priced and never selected. (5 Dec 2026 gate fix:
# the engine records exactly the merge whitelist; Fix-4 keys under
# the merge's names.)
CANONICAL = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
             "handicap_3way", "totals", "team_totals", "btts",
             "both_halves", "halves", "result_and_totals", "goal_bounds",
             "to_qualify", "corners", "second_half_goals",
             "excluded_number_of_goals", "asian_totals",
             "anytime_goalscorer", "shots_on_target", "draw_or_btts",
             "clean_sheet",
             "cards_shots_fouls_offsides"]

GOLDEN = None


require_path_or_skip(RUN)
require_fixture_or_skip("runs_2026_12_02")

def setUpModule():
    global GOLDEN
    import golden_check
    os.makedirs(TMP, exist_ok=True)
    old_tmpdir = os.environ.get("TMPDIR")
    old_tempdir = tempfile.tempdir
    os.environ["TMPDIR"] = TMP
    tempfile.tempdir = TMP
    try:
        rc = golden_check.main()
    finally:
        if old_tmpdir is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = old_tmpdir
        tempfile.tempdir = old_tempdir
    assert rc == 0, "golden_check failed (see its output)"
    with open(os.path.join(SCRATCH, "golden_report.json")) as f:  # INTEGRATION: golden_check writes the report to SCRATCH, never into the tree
        GOLDEN = json.load(f)


def _verdicts(name, rel):
    with open(os.path.join(RUN, rel)) as f:
        return json.load(f)["verdicts"]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _families(sel_score=70.0, alt_score=60.0, selected="1x2"):
    fams = {}
    for fam in CANONICAL:
        fams[fam] = {"selected": fam == selected,
                     "reason": "top" if fam == selected else "lower",
                     "combined_score": sel_score if fam == selected
                     else alt_score}
    return fams


def _verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "H", "away": "A",
         "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
         "odds": 2.0, "confidence": 60.0, "implied_prob": 50.0,
         "raw_prob": 65.0, "value_edge": 10.0, "raw_edge": 15.0,
         "combined_score": 70.0, "p_win": 0.55, "p_draw": 0.25,
         "market_family": "1x2", "evaluated_families": _families()}
    v.update(kw)
    return v


class TestFix9MissingScoreFlagged(unittest.TestCase):
    """A family entry without combined_score is flagged by the fix-9
    check (NE6 goat_merge._best_pick / normalise_verdict)."""

    def test_missing_one_family_score_is_a_problem(self):
        import goat_merge
        v = _verdict()
        del v["evaluated_families"]["corners"]["combined_score"]
        problems, _flags = goat_merge._best_pick(dict(v))
        self.assertTrue(any("without a combined_score" in p
                            for p in problems), problems)

    def test_no_scores_at_all_is_a_problem(self):
        # The 2 Dec condition: 179/179 verdicts recorded no family score.
        import goat_merge
        v = _verdict()
        for d in v["evaluated_families"].values():
            d.pop("combined_score", None)
        problems, _flags = goat_merge._best_pick(dict(v))
        self.assertTrue(any("without a combined_score" in p
                            for p in problems), problems)

    def test_missing_scores_is_a_problem_through_normalise(self):
        import goat_merge
        v = _verdict()
        for d in v["evaluated_families"].values():
            d.pop("combined_score", None)
        event = {"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "1X2", "outcomes": {"Home": 2.0, "Draw": 3.5,
                                         "Away": 4.0}}]}}
        res = goat_merge.normalise_verdict(dict(v), event, {})
        self.assertTrue(any("without a combined_score" in p
                            for p in res["problems"]), res["problems"])

    def test_top_pick_passes_and_flag_is_true(self):
        import goat_merge
        v = _verdict()
        problems, _flags = goat_merge._best_pick(v)
        self.assertEqual(problems, [])
        self.assertTrue(v["best_pick_flag"])
        self.assertNotIn("best_alternative", v)

    def test_non_top_pick_carries_flag_and_alternative(self):
        import goat_merge
        v = _verdict()
        v["evaluated_families"]["corners"]["combined_score"] = 71.3
        v["evaluated_families"]["corners"]["reason"] = "higher"
        problems, flags = goat_merge._best_pick(v)
        self.assertEqual(problems, [])
        self.assertFalse(v["best_pick_flag"])
        self.assertEqual(v["best_alternative"]["family"], "corners")
        self.assertEqual(v["best_alternative"]["combined_score"], 71.3)
        self.assertTrue(any("outscored by corners" in f for f in flags))

    def test_selected_family_with_ban_phrase_has_no_eligible_score(self):
        # Regression test for the batch-4 totals bug: the reason carried
        # "banned by rule 17" even when totals was SELECTED, so the merge
        # excluded it and the verdict failed fix 9.
        import goat_merge
        v = _verdict()
        v["market_family"] = "totals"
        v["evaluated_families"]["1x2"]["selected"] = False
        v["evaluated_families"]["totals"]["selected"] = True
        v["evaluated_families"]["totals"]["reason"] = (
            "Under-direction lines priced and banned by rule 17 "
            "(never selected). SELECTED.")
        problems, _flags = goat_merge._best_pick(dict(v))
        self.assertTrue(any("has no eligible score" in p for p in problems),
                        problems)


class TestDriversEmitScores(unittest.TestCase):
    """A patched driver emits a numeric combined_score for every family
    it evaluates (all four drivers, all 94 re-run fixtures)."""

    def test_every_verdict_has_all_22_family_scores(self):
        for name, rel in (("batch_6", "analysis_results/batch_6.json"),
                          ("batch_4", "analysis_results/batch_4.json"),
                          ("batch_5", "analysis_results/batch_5.json"),
                          ("early", "early_analysis.json")):
            for v in _verdicts(name, rel):
                ef = v.get("evaluated_families")
                self.assertIsInstance(ef, dict, (name, v["eventId"]))
                self.assertEqual(sorted(ef), sorted(CANONICAL),
                                 (name, v["eventId"]))
                for fam, d in ef.items():
                    self.assertIsInstance(d, dict, (name, v["eventId"], fam))
                    self.assertIsNotNone(_num(d.get("combined_score")),
                                         (name, v["eventId"], fam))
                    self.assertGreaterEqual(_num(d["combined_score"]), 0.0)
                    self.assertLessEqual(_num(d["combined_score"]), 100.0)

    def test_exactly_one_selected_family_per_selection(self):
        for name, rel in (("batch_6", "analysis_results/batch_6.json"),
                          ("batch_4", "analysis_results/batch_4.json"),
                          ("batch_5", "analysis_results/batch_5.json"),
                          ("early", "early_analysis.json")):
            for v in _verdicts(name, rel):
                if v.get("verdict") != "SELECTION":
                    continue
                sel = [f for f, d in v["evaluated_families"].items()
                       if d.get("selected")]
                self.assertEqual(len(sel), 1, (name, v["eventId"], sel))
                # The early driver does not set market_family (merge_main
                # derives it from the selected family); the scripted
                # batches do, and it must agree with the selected family.
                if v.get("market_family") is not None:
                    self.assertEqual(sel[0], v.get("market_family"),
                                     (name, v["eventId"]))

    def test_selected_family_reason_has_no_ban_phrase(self):
        for name, rel in (("batch_6", "analysis_results/batch_6.json"),
                          ("batch_4", "analysis_results/batch_4.json"),
                          ("batch_5", "analysis_results/batch_5.json"),
                          ("early", "early_analysis.json")):
            for v in _verdicts(name, rel):
                for fam, d in v["evaluated_families"].items():
                    if d.get("selected"):
                        self.assertNotIn("banned by rule 17",
                                         d.get("reason") or "",
                                         (name, v["eventId"], fam))


class TestRecordedEqualsDriverScore(unittest.TestCase):
    """The recorded score equals the driver's own score() output for the
    same inputs (no second definition)."""

    def test_selected_family_score_is_the_verdict_score(self):
        for name, rel in (("batch_6", "analysis_results/batch_6.json"),
                          ("batch_4", "analysis_results/batch_4.json"),
                          ("batch_5", "analysis_results/batch_5.json"),
                          ("early", "early_analysis.json")):
            for v in _verdicts(name, rel):
                if v.get("verdict") != "SELECTION":
                    continue
                sel = [f for f, d in v["evaluated_families"].items()
                       if d.get("selected")][0]
                self.assertEqual(
                    _num(v["evaluated_families"][sel]["combined_score"]),
                    _num(v["combined_score"]), (name, v["eventId"]))

    def test_family_scores_are_the_eligible_max_from_the_dumps(self):
        import golden_check
        dumps = {}
        with open(os.path.join(RUN, "analysis_results",
                               "batch_6_candidates.json")) as f:
            dumps["batch_6"] = json.load(f)
        with open(os.path.join(TMP, "early_candidates.json")) as f:
            dumps["early"] = json.load(f)
        with open(os.path.join(RUN, "analysis_results",
                               "batch_4_candidates.json")) as f:
            dumps["batch_4"] = json.load(f)
        with open(os.path.join(RUN, "analysis_results",
                               "batch_5_candidates.json")) as f:
            dumps["batch_5"] = json.load(f)
        cases = (("batch_6", "analysis_results/batch_6.json"),
                 ("batch_4", "analysis_results/batch_4.json"),
                 ("batch_5", "analysis_results/batch_5.json"),
                 ("early", "early_analysis.json"))
        for name, rel in cases:
            for v in _verdicts(name, rel):
                if v.get("verdict") != "SELECTION":
                    continue
                sel = [f for f, d in v["evaluated_families"].items()
                       if d.get("selected")][0]
                cands = (dumps[name][v["eventId"]]["cands"]
                         if name == "batch_6"
                         else dumps[name][v["eventId"]])
                for fam, d in v["evaluated_families"].items():
                    if fam == sel:
                        continue
                    self.assertEqual(
                        _num(d["combined_score"]),
                        golden_check.eligible_best(name, cands, fam),
                        (name, v["eventId"], fam))

    def test_no_second_score_definition_in_the_patches(self):
        # The patch copies already-computed scores; it must not call the
        # scoring function again or redefine it. Compare against NE1:
        # same number of gs.combined_score() calls, same score()
        # definitions, no new "0.30" weight literals.
        for fname in ("analyse_batch4.py", "analyze_batch6.py",
                      "build_batch5.py", "build_early_analysis.py"):
            ne1 = open(os.path.join(NE1, fname)).read()
            stg = open(os.path.join(STAGE, fname)).read()
            self.assertEqual(stg.count("gs.combined_score("),
                             ne1.count("gs.combined_score("), fname)
            self.assertEqual(stg.count("def score("),
                             ne1.count("def score("), fname)
            self.assertEqual(stg.count("0.30"), ne1.count("0.30"), fname)
            self.assertIn("NE13", stg, fname)

    def test_calibrated_ev_edge_completion(self):
        # The v4 crash: NE1's calibrated_ev_edge raises when the
        # discounted win probability is <= 0 (underdog DNB/DC lines).
        # The staged copy completes v4 with its own documented identity
        # (dnb/dc) / honest limit (ah) and changes nothing where v4 is
        # defined (p_cal > 0: bit-identical to NE1).
        import importlib.util
        def load(path, name):
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
        ne1_gs = load(os.path.join(NE1, "goat_scoring.py"), "ne1_gs")
        stg_gs = load(os.path.join(STAGE, "goat_scoring.py"), "stg_gs")
        # Defined region: identical on a grid.
        for kind, kw in (("dnb", {"p_draw": 0.22}),
                         ("dc", {}),
                         ("ah", {"p_push": 0.10})):
            for p_win in (0.4, 0.55, 0.7, 0.9):
                for disc in (5.0, 11.0, 18.0, 23.0):
                    if p_win * 100 <= disc:
                        continue
                    a = ne1_gs.calibrated_ev_edge(
                        p_win, 1.8, disc, kind=kind, **kw)
                    b = stg_gs.calibrated_ev_edge(
                        p_win, 1.8, disc, kind=kind, **kw)
                    if kind == "ah":
                        # F-351: staged AH fair odds corrected to
                        # (1-push)/win; NE1 copy keeps the push
                        # double-count, so AH intentionally differs.
                        self.assertNotEqual(a, b, (kind, p_win, disc))
                    else:
                        self.assertEqual(a, b, (kind, p_win, disc))
        # Crash region: NE1 raises, staged returns the identity / limit.
        with self.assertRaises(ValueError):
            ne1_gs.calibrated_ev_edge(0.15, 1.5, 18.0, p_draw=0.22,
                                      kind="dnb")
        got = stg_gs.calibrated_ev_edge(0.15, 1.5, 18.0, p_draw=0.22,
                                        kind="dnb")
        raw_ev = (0.15 * 1.5 - (1 - 0.22)) * 100
        self.assertAlmostEqual(got, raw_ev - 18.0 * 1.5, places=9)
        self.assertLess(got, 0.0)
        got_dc = stg_gs.calibrated_ev_edge(0.12, 1.4, 18.0, kind="dc")
        self.assertAlmostEqual(got_dc, (0.12 * 1.4 - 1) * 100 - 18.0 * 1.4,
                               places=9)
        got_ah = stg_gs.calibrated_ev_edge(0.10, 1.9, 18.0, p_push=0.10,
                                           kind="ah")
        # F-351 unconditional AH EV: EV pts = P(win_cal)*odds +
        # P(push) - 1 (x100). With P(win_cal) floored at 0.001 and
        # P(push)=0.10 the honest limit is -89.81 pts (win ~0%,
        # push 10%, lose ~90%) — the old -1.77 came from the
        # push double-count in 1/(P(win)+0.5*P(push)) fair odds.
        self.assertAlmostEqual(got_ah, -89.81, places=9)
        self.assertTrue(got_ah == got_ah)  # finite, not NaN
        # Signed Edge (FIX 5 Dec 2026, §2(a), D-c/C1): the Edge component
        # no longer clips negatives to 0 — calibrated edge in [-20, +20]
        # maps linearly to [0, 100], so a fallback value scores BELOW
        # the 0-edge midpoint (50) and can never win on Edge; values
        # <= -20 still floor at 0. The dnb/dc fallbacks and the
        # F-351 unconditional-EV ah fallback (-89.81) are all far
        # below -20, so all score 0 on Edge.
        for val in (got, got_dc, got_ah):
            self.assertLess(stg_gs.edge_component(val), 50.0)
        self.assertEqual(stg_gs.edge_component(got), 0.0)
        self.assertEqual(stg_gs.edge_component(got_dc), 0.0)
        self.assertEqual(stg_gs.EDGE_CLIP, 20.0)
        self.assertEqual(stg_gs.edge_component(got_ah), 0.0)


class TestEarlyLabelMap(unittest.TestCase):
    """The early driver's label -> family map covers every candidate the
    driver actually produces (no pick can map to None)."""

    def test_map_covers_every_dumped_label(self):
        # Extract family_of_label from the staged driver source alone
        # (the driver cannot be imported — it runs the batch on import).
        src = open(os.path.join(STAGE, "build_early_analysis.py")).read()
        tree = ast.parse(src)
        fn = next(n for n in tree.body
                  if isinstance(n, ast.FunctionDef)
                  and n.name == "family_of_label")
        ns = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "<map>", "exec"),
             ns)
        fmap = ns["family_of_label"]
        with open(os.path.join(TMP, "early_candidates.json")) as f:
            dump = json.load(f)
        labels = set()
        for eid, cs in dump.items():
            for c in cs:
                labels.add(c["label"])
                self.assertIsNotNone(fmap(c["label"]), (eid, c["label"]))
        # The oracle in golden_check agrees with the driver on all of them.
        import golden_check
        for label in labels:
            self.assertEqual(golden_check.oracle_family_of_label(label),
                             fmap(label), label)
        # Every pick label maps to the verdict's selected family. The pick
        # is gs.decide_pick (F8, 5 Dec 2026) — max CALIBRATED edge among
        # candidates with raw_prob >= 50% (raw_prob is not_lose*100 for
        # EV candidates, raw*100 otherwise). The old rule-19 bar (raw /
        # NOT-LOSE >= 65%, odds <= 1.55, in-set, max total score) no
        # longer decides the pick — the value-fix landing replaced it
        # with decide_pick, so this oracle is re-pinned to decide_pick
        # (called here with the same inputs the driver passes, and no
        # story input, exactly as the 22:00 early pass runs it).
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "stg_gs_pick", os.path.join(STAGE, "goat_scoring.py"))
        gs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gs)
        for v in _verdicts("early", "early_analysis.json"):
            sel = [f for f, d in v["evaluated_families"].items()
                   if d.get("selected")][0]
            cands = []
            for i, c in enumerate(dump[v["eventId"]]):
                raw_prob = ((c.get("not_lose") if c["ev"] else c["raw"])
                            * 100)
                cands.append(dict(key=i, edge=c["score"]["value_edge"],
                                  raw_prob=raw_prob,
                                  eligible=raw_prob >= 50.0,
                                  market=None, outcome=None,
                                  label=c["label"], ref=c))
            decision = gs.decide_pick(cands, None)
            pick = decision["pick"]["ref"]
            self.assertEqual(fmap(pick["label"]), sel, v["eventId"])
            self.assertAlmostEqual(pick["score"]["total"],
                                   v["combined_score"], places=1)


class TestConvertFamiliesIdempotent(unittest.TestCase):
    """The staged convert_families.py passes dict-form output through
    unchanged and converts legacy list-form, carrying combined_score."""

    # convert_families.py is the FROZEN 2 Dec migration script: it only
    # ever sees the 2 Dec files, which have 18 keys. Its CANONICAL
    # stays 18 — do not "fix" it to 21 (a 21-key CANONICAL would make
    # it reject the real 2 Dec files). This test therefore builds its
    # synthetic data from the frozen 18-key register, not the current
    # 21-key CANONICAL.
    EIGHTEEN = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
                "handicap_3way", "totals", "team_totals", "btts",
                "both_halves", "halves", "result_and_totals", "goal_bounds",
                "to_qualify", "corners", "second_half_goals",
                "excluded_number_of_goals", "asian_totals",
                "cards_shots_fouls_offsides"]

    def test_dict_passthrough_and_list_conversion(self):
        td = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, td, ignore_errors=True)
        dict_form = {"verdicts": [{
            "eventId": "sr:match:1",
            "evaluated_families": {
                f: {"selected": f == "1x2", "reason": "r",
                    "combined_score": 61.24 if f == "1x2" else 0.0}
                for f in self.EIGHTEEN}}]}
        list_form = {"verdicts": [{
            "eventId": "sr:match:2",
            "evaluated_families": [
                {"family": f, "selected": f == "totals", "reason": "r",
                 "combined_score": 55.0 if f == "totals" else 0.0}
                for f in self.EIGHTEEN]}]}
        with open(os.path.join(td, "early_analysis.json"), "w") as f:
            json.dump(dict_form, f)
        with open(os.path.join(td, "early_verdicts.json"), "w") as f:
            json.dump(list_form, f)
        env = dict(os.environ, GOAT_RUN_DIR=td, TMPDIR=TMP)
        proc = subprocess.run(
            [sys.executable, os.path.join(STAGE, "convert_families.py")],
            capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(os.path.join(td, "early_analysis.json")) as f:
            after_dict = json.load(f)
        self.assertEqual(after_dict, dict_form)
        with open(os.path.join(td, "early_verdicts.json")) as f:
            after_list = json.load(f)
        ef = after_list["verdicts"][0]["evaluated_families"]
        self.assertIsInstance(ef, dict)
        self.assertEqual(ef["totals"]["combined_score"], 55.0)
        self.assertEqual(ef["1x2"]["combined_score"], 0.0)


class TestGoldenReport(unittest.TestCase):
    """The golden run's headline numbers."""

    def test_fix9_passes_on_the_whole_sample(self):
        # 93, not 94: the 94th totals fixture was the batch-6 phantom
        # 11111111 Over 1.5 pick (sr:match:111111114699539, no Sportradar
        # record), removed from the batch inputs 2 Dec 2026 under fix 8
        # before the regen. Was 94 while the phantom was still counted.
        self.assertEqual(GOLDEN["totals"]["fixtures"], 93)
        self.assertEqual(GOLDEN["totals"]["selection_verdicts"], 93)
        self.assertEqual(GOLDEN["totals"]["fix9_pass"], 93)
        self.assertEqual(GOLDEN["totals"]["fix9_problems"], 0)
        self.assertEqual(GOLDEN["totals"]["score_mismatches"], 0)
        self.assertEqual(
            GOLDEN["totals"]["normalise_verdict_fix9_problems"], 0)
        for name, d in GOLDEN["drivers"].items():
            self.assertEqual(d["fix9_problems"], 0, name)
            self.assertEqual(d["score_mismatches"], 0, name)


class TestInstrumentedDriverUsesStagedPricing(unittest.TestCase):
    """F-225: the instrumented batch_4/5 copies import goat_pricing from
    TMP (their own dir wins over the hardcoded live path), so TMP must
    carry the STAGED goat_pricing.py — the live copy has no
    resolve_blended_lambdas yet, and without the staged copy the
    instrumented driver dies with AttributeError. setUpModule already
    ran golden_check.main(), which calls setup_scratch()."""

    def test_setup_scratch_copies_staged_goat_pricing(self):
        with open(os.path.join(STAGE, "goat_pricing.py")) as f:
            staged = f.read()
        with open(os.path.join(TMP, "goat_pricing.py")) as f:
            tmp = f.read()
        self.assertEqual(tmp, staged)
        self.assertIn("def resolve_blended_lambdas", tmp)


if __name__ == "__main__":
    unittest.main()
