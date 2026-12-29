#!/usr/bin/env python3
"""F8 (5 Dec 2026, fix round 2): the early-pass driver picks by
gs.decide_pick (max calibrated value edge, raw_prob >= 50%), not by
max combined score — with story_verdict=None (no story input at
22:00, a documented known gap) and the G1a floor applied only to the
rule-21 fallback landing (flagged, never a NO_BET).

Run targeted only (the coordinator runs the full suite serialized):
  cd impl/staging && python3 -m unittest tests.test_fix2_f8 -v
The end-to-end test runs the staging driver once as a subprocess on
a scratch copy of the 2 Dec early events (read-only source); it
writes only into a tempfile run dir.
"""
import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVER = os.path.join(STAGE, "build_early_analysis.py")
DEC02_EVENTS = "/home/hatch/workspace/daily-runs/2026-12-02/early_events.json"
DEC02_DELIVERED = "/home/hatch/workspace/daily-runs/2026-12-02/early_analysis.json"

OLD_VERDICT_KEYS = {
    "eventId", "home", "away", "league", "kickoff_wat", "verdict",
    "market", "market_id", "specifier", "outcome", "odds", "confidence",
    "implied_prob", "raw_prob", "value_edge", "raw_edge", "edge_basis",
    "rationale", "bookAs", "flag_for_oddsportal", "evaluated_families",
    "score_breakdown", "combined_score", "p_win", "p_draw", "pivoted",
    "thin_data", "previews_found",
}
NEW_VERDICT_KEYS = {
    "fallback_below_floor", "fallback_below_floor_reason",
    "decision_reason", "pick_changed_from",
}
# F-226 (7 Dec 2026): 18 keys — the 16 whitelist keys plus the two
# cut families, now RECORDED as evaluated-not-selected (F-228 ruling).
# Phase 1 (10 Dec 2026): 22 keys — 21 whitelist keys (anytime_goalscorer,
# D-27 (10 Dec 2026): 22 keys — clean_sheet joins the whitelist.
# shots_on_target, draw_or_btts added; asian_totals moved CUT -> WHITELIST)
# plus the ONE cut family (cards_shots_fouls_offsides).
CANONICAL_FAMILIES = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
                      "handicap_3way", "totals", "team_totals", "btts",
                      "both_halves", "halves", "result_and_totals",
                      "goal_bounds", "to_qualify", "corners",
                      "second_half_goals", "excluded_number_of_goals",
                      "asian_totals", "anytime_goalscorer",
                      "shots_on_target", "draw_or_btts",
                      "clean_sheet",
                      "cards_shots_fouls_offsides"]


def _read_driver():
    with open(DRIVER) as f:
        return f.read()


def _helpers():
    """Exec only the two pure F8 helpers out of the driver source (the
    driver is a script: importing it would run the whole analysis)."""
    tree = ast.parse(_read_driver())
    # S3 (5 Dec 2026): VALUE_FLOOR is now gs.PIVOT_FALLBACK_VALUE_FLOOR,
    # so the exec namespace needs the real staging goat_scoring module.
    _spec = importlib.util.spec_from_file_location(
        "goat_scoring_fix2_f8",
        os.path.join(STAGE, "goat_scoring.py"))
    _gs = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_gs)
    ns = {"gs": _gs}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "VALUE_FLOOR"
                for t in node.targets):
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         DRIVER, "exec"), ns)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in (
                "label_to_book", "fallback_below_floor_of"):
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         DRIVER, "exec"), ns)
    assert "label_to_book" in ns and "fallback_below_floor_of" in ns, (
        "F8 helpers missing from build_early_analysis.py")
    return ns["label_to_book"], ns["fallback_below_floor_of"]


class TestF8StaticWiring(unittest.TestCase):
    def test_pick_is_decide_pick_not_max_combined(self):
        src = _read_driver()
        self.assertIn("gs.decide_pick(", src)
        self.assertNotIn('best = max(elig, key=lambda c: c["score"]["total"])', src)
        self.assertNotIn("raw\"] * 100 >= 65", src)
        self.assertNotIn('c["odds"] <= 1.55 and c["in_set"]', src)

    def test_story_verdict_is_none_with_known_gap_note(self):
        src = _read_driver()
        self.assertIn("None)  # F8 known gap", src)
        self.assertIn("KNOWN GAP (F8)", src)

    def test_g1a_floor_constant_and_flag_wiring(self):
        src = _read_driver()
        # S3 (5 Dec 2026): the floor is the shared constant, not a
        # local -5.0 literal — a future D-a floor change must flow
        # into the early pass instead of silently desyncing it.
        self.assertIn("VALUE_FLOOR = gs.PIVOT_FALLBACK_VALUE_FLOOR", src)
        self.assertNotIn("VALUE_FLOOR = -5.0", src)
        self.assertIn('"fallback_below_floor": below_floor', src)
        self.assertIn('"fallback_below_floor_reason":', src)
        self.assertIn('"decision_reason": decision["reason"]', src)
        self.assertIn('"pick_changed_from":', src)

    def test_verdict_keeps_pivoted_false_and_all_old_fields(self):
        src = _read_driver()
        self.assertIn('"pivoted": False', src)
        for key in OLD_VERDICT_KEYS:
            self.assertIn('"%s"' % key, src, "verdict field lost: %s" % key)

    def test_no_rule18_pivot_in_early_driver(self):
        # F8 task premise, pinned: the driver has no pivot block and
        # the verdict carries pivoted=False (see also G1a: the floor
        # therefore applies only to decide_pick's rule-21 fallback).
        src = _read_driver()
        self.assertIn("no pivot applies here", src)
        self.assertNotIn("pivot_record", src)


class TestLabelToBook(unittest.TestCase):
    CASES = {
        "1X2 Home": ("1X2", "", "Home"),
        "1X2 Draw": ("1X2", "", "Draw"),
        "1X2 Away": ("1X2", "", "Away"),
        "DNB Home": ("Draw No Bet", "", "Home"),
        "DNB Away": ("Draw No Bet", "", "Away"),
        "DC 1X": ("Double Chance", "", "Home or Draw"),
        "DC 12": ("Double Chance", "", "Home or Away"),
        "DC X2": ("Double Chance", "", "Draw or Away"),
        "Over 1.5": ("Over/Under", "total=1.5", "Over 1.5"),
        "Over 2.5": ("Over/Under", "total=2.5", "Over 2.5"),
        "BTTS Yes": ("GG/NG", "", "Yes"),
        "BTTS Yes (Which Team To Score - Both teams)":
            ("Which Team To Score", "", "Both teams"),
        "Home Team Total Over 0.5": ("Home O/U", "total=0.5", "Over 0.5"),
        "Home Team Total Over 1.5": ("Home O/U", "total=1.5", "Over 1.5"),
        "Away Team Total Over 0.5": ("Away O/U", "total=0.5", "Over 0.5"),
        "1H Over 0.5": ("1st Half - Over/Under", "total=0.5", "Over 0.5"),
        "1H Over 1.5": ("1st Half - Over/Under", "total=1.5", "Over 1.5"),
        "2H Over 0.5": ("2nd Half - Total", "total=0.5", "Over 0.5"),
        "2H Over 1.5": ("2nd Half - Total", "total=1.5", "Over 1.5"),
        # F-216 (6 Dec 2026): specifier is total=1.5, not "" — the live
        # market is line-specific (proven by the 7 Dec early-pass ticket:
        # marketId 59, specifier total=1.5). The old pin encoded the bug.
        "Both Halves Under 1.5 - No": ("Both Halves Under X.5", "total=1.5", "No"),
        "Win Either Half Home": ("Home To Win Either Half", "", "Yes"),
        "Win Either Half Away": ("Away To Win Either Half", "", "Yes"),
        "Goal Bounds 1-3": ("Goal Bounds", "", "1-3"),
        "Goal Bounds 2-4": ("Goal Bounds", "", "2-4"),
        "Home Corners Over 3.5":
            ("Home Team Total Corners", "total=3.5", "Over 3.5"),
        "Away Corners Over 3.5":
            ("Away Team Total Corners", "total=3.5", "Over 3.5"),
        "Total Corners Over 7.5":
            ("Corners - Over/Under", "total=7.5", "Over 7.5"),
        "AH Home +1.5": ("Handicap", "hcp=1.5", "Home (+1.5)"),
        "AH Away +1.5": ("Handicap", "hcp=-1.5", "Away (+1.5)"),
        "AH Home -0.5": ("Handicap", "hcp=-0.5", "Home (-0.5)"),
        "AH Away -0.5": ("Handicap", "hcp=0.5", "Away (-0.5)"),
        "AH Home -1.5": ("Handicap", "hcp=-1.5", "Home (-1.5)"),
        "AH Away +0.5": ("Handicap", "hcp=-0.5", "Away (+0.5)"),
        "AH Home +0.5": ("Handicap", "hcp=0.5", "Home (+0.5)"),
        "AH Away +1.0": ("Handicap", "hcp=-1", "Away (+1.0)"),
        "AH Home +1.0": ("Handicap", "hcp=1", "Home (+1.0)"),
    }

    def test_every_label_shape_maps(self):
        label_to_book, _ = _helpers()
        for label, want in self.CASES.items():
            with self.subTest(label=label):
                self.assertEqual(label_to_book(label), want)

    def test_unknown_label_raises(self):
        label_to_book, _ = _helpers()
        for bad in ("Under 2.5", "Draw Or Over 1.5", "", "Mystery Market"):
            with self.subTest(label=bad):
                with self.assertRaises(ValueError):
                    label_to_book(bad)


class TestFallbackBelowFloor(unittest.TestCase):
    def test_floor_fires_only_on_fallback_below_minus5(self):
        _, below = _helpers()
        self.assertTrue(below({"fallback_used": True}, -5.1))
        self.assertFalse(below({"fallback_used": True}, -5.0))
        self.assertFalse(below({"fallback_used": True}, -4.9))
        self.assertFalse(below({"fallback_used": False}, -27.9))
        self.assertFalse(below({}, -27.9))


@unittest.skipIf(not os.path.exists(DEC02_EVENTS),
                 "2 Dec early events not present (read-only fixture)")
@unittest.skipIf(not os.path.exists(DEC02_DELIVERED),
                 "2 Dec delivered early analysis not present")
class TestF8EndToEndDec02(unittest.TestCase):
    """One subprocess run of the edited staging driver on the 2 Dec
    overnight fixtures: the pick must be the max-EDGE eligible line,
    the verdict schema must be intact, and bookAs must bind live."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fix2_f8_e2e_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.run_dir = os.path.join(cls.tmp, "run")
        cls.tmpdir = os.path.join(cls.tmp, "tmp")
        os.makedirs(cls.run_dir)
        os.makedirs(cls.tmpdir)
        shutil.copy(DEC02_EVENTS, os.path.join(cls.run_dir, "early_events.json"))
        # Hard gate fixture: the early driver now fails closed
        # without a ready AI Mode enrichment record, so the
        # staged run carries the positive ready fixture. The
        # gate itself is unchanged.
        sys.path.insert(
            0, os.path.dirname(os.path.abspath(__file__)))
        from hard_gate_fixture import write_ready_gate
        write_ready_gate(cls.run_dir, board_date="2026-12-02",
                         generation_id="gen1")
        env = dict(os.environ, GOAT_RUN_DIR=cls.run_dir, TMPDIR=cls.tmpdir)
        proc = subprocess.run([sys.executable, DRIVER], env=env,
                              capture_output=True, text=True, timeout=300)
        cls.proc = proc
        assert proc.returncode == 0, "driver failed:\n%s\n%s" % (
            proc.stdout[-3000:], proc.stderr[-3000:])
        assert "VALIDATION: OK - 0 errors" in proc.stdout, (
            "driver self-validation failed:\n%s" % proc.stdout[-3000:])
        with open(os.path.join(cls.run_dir, "early_analysis.json")) as f:
            cls.out = json.load(f)
        with open(os.path.join(cls.tmpdir, "early_candidates.json")) as f:
            cls.cands = json.load(f)
        with open(DEC02_EVENTS) as f:
            ev = json.load(f)
        cls.events = {e["eventId"]: e for e in (
            ev["events"] if isinstance(ev, dict) else ev)}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_six_verdicts_all_selections(self):
        self.assertEqual(len(self.out["verdicts"]), 6)
        for v in self.out["verdicts"]:
            self.assertEqual(v["verdict"], "SELECTION")

    def test_pick_is_max_edge_eligible_not_max_combined(self):
        # Recompute decide_pick's rule from the dumped candidates:
        # max value_edge among raw_prob >= 50%; the rule-21 fallback
        # (max edge over all) only when none clears 50%.
        for v in self.out["verdicts"]:
            eid = v["eventId"]
            cs = self.cands[eid]
            pool = [c for c in cs if c["raw_prob"] >= 50.0]
            fallback = not pool
            if fallback:
                pool = list(cs)
            best = max(pool, key=lambda c: (c["score"]["value_edge"],
                                            c["raw_prob"]))
            with self.subTest(fixture=eid):
                self.assertAlmostEqual(v["value_edge"],
                                       best["score"]["value_edge"], places=1)
                self.assertEqual(v["odds"], best["odds"])
                self.assertEqual(v["edge_basis"],
                                 "EV" if best["ev"] else "implied")
                self.assertEqual(v["fallback_below_floor"], bool(
                    fallback and best["score"]["value_edge"] < -5.0))
                # F-351 C-plus decision_reason: penalty-ranked best
                # available non-Under candidate (no story input on
                # the early pass); labels never block assignment.
                self.assertTrue(v["decision_reason"].startswith(
                    "best available non-Under candidate"),
                    v["decision_reason"])

    def test_verdict_schema_intact_plus_new_fields(self):
        for v in self.out["verdicts"]:
            with self.subTest(fixture=v["eventId"]):
                self.assertTrue(OLD_VERDICT_KEYS <= set(v),
                                "missing old keys: %s" % (
                                    OLD_VERDICT_KEYS - set(v),))
                self.assertTrue(NEW_VERDICT_KEYS <= set(v),
                                "missing new keys: %s" % (
                                    NEW_VERDICT_KEYS - set(v),))
                self.assertIs(v["pivoted"], False)
                self.assertIsNotNone(v["specifier"])
                self.assertEqual(list(v["evaluated_families"]),
                                 CANONICAL_FAMILIES)

    def test_bookas_binds_live_odds(self):
        for v in self.out["verdicts"]:
            ev = self.events[v["eventId"]]
            mk = {}
            for m in ev.get("odds", {}).get("markets", []):
                if m.get("name") == v["bookAs"]["market_name"]:
                    mk.update(m.get("outcomes", {}))
            with self.subTest(fixture=v["eventId"]):
                self.assertIn(v["bookAs"]["selection_desc"], mk)
                self.assertEqual(mk[v["bookAs"]["selection_desc"]],
                                 v["odds"])

    def test_no_under_or_or_market_candidates_exist(self):
        # The reduced-eligibility claim, checked behaviourally: no
        # candidate label is Under-direction and none is an OR market.
        # ("Both Halves Under 1.5 - No" is over-direction: outcome No.)
        for eid, cs in self.cands.items():
            for c in cs:
                self.assertFalse(c["label"].startswith("Under"),
                                 c["label"])
                self.assertNotIn(" Or ", c["label"], c["label"])

    def test_pick_changed_from_tracks_pick_meta_moves(self):
        with open(DEC02_DELIVERED) as f:
            old = {v["eventId"]: v for v in
                   json.load(f)["verdicts"]}
        for v in self.out["verdicts"]:
            o = old[v["eventId"]]
            moved = (o["market"], o["outcome"]) != (
                v["market"], v["outcome"])
            with self.subTest(fixture=v["eventId"]):
                if moved:
                    self.assertEqual(v["pick_changed_from"],
                                     "%s %s" % (o["market"], o["outcome"]))
                else:
                    self.assertIsNone(v["pick_changed_from"])


if __name__ == "__main__":
    unittest.main()
