#!/usr/bin/env python3
"""NE31 tests: no odds bounds anywhere in the engine (2 Dec 2026).

Peter's order (2 Dec 2026 ~16:12 WAT): REMOVE ALL odds ceiling and
floor from the engine. Selection is story-driven — the combined data
tells the story, the market that reflects it is selected at whatever
odds price that market comes with. This WITHDRAWS the FLOOR-1..6
proposal and removes the F-191 swap-target floor too.

This file pins the removal, and holds the Step-0 suite-repair
regression test (build_batch5 UnboundLocalError on `cand`).
"""
import os
import subprocess
import sys
import tempfile
import unittest
from ci_skip import materialize_archived_run, requires_fixture

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Phase 5: the verifier files moved into engine/ (verifier_agent.py
# stays in files/). _src() resolves a moved name to engine/.
ENGINE = os.path.join(FILES, "engine")
_MOVED = {"goal_verifier.py", "goat_verifier_swap.py",
          "goat_verifier_p8.py", "goat_verifier.py"}


def _src(name):
    return os.path.join(ENGINE if name in _MOVED else FILES, name)
sys.path.insert(0, FILES)


class TestBuildBatch5CandWrapper(unittest.TestCase):
    """NE31 Step 0(a): build_cands must not raise UnboundLocalError.

    NE28's F4 wrapper did `_cand_fn = cand` then `def cand(...)` in the
    same scope, so `cand` was local-but-unbound at the capture line and
    every batch-5 build died with UnboundLocalError (full-suite failure,
    2 Dec 2026). The fix captures the module-level cand via globals().
    The behavioural check runs in a subprocess so the 185 MB events.json
    import does not bloat the suite runner's memory.
    """

    DRIVER = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "import build_batch5 as b5\n"
        "eid = 'sr:match:test-ne31'\n"
        "b5.PREV = dict(b5.PREV)\n"
        "b5.PREV[eid] = {'n': 10, 'news': 50, 'note': 'stub'}\n"
        "b5.EV_BY_ID = dict(b5.EV_BY_ID)\n"
        "b5.EV_BY_ID[eid] = {'odds': {'markets': []}}\n"
        "b5.FIX = dict(b5.FIX)\n"
        "b5.FIX[eid] = {'league': 'Test League'}\n"
        "b5.get_markets = lambda e, name: (\n"
        "    {'Home': 1.50, 'Draw': 4.00, 'Away': 6.00}\n"
        "    if name == '1X2' else {})\n"
        "M = {'lh': 1.5, 'la': 1.0, 'ph': 0.55, 'pd': 0.25, 'pa': 0.20,\n"
        "     'covered': True, 'elo_h': 1500, 'elo_a': 1400,\n"
        "     'precip': None, 'wind': None, 'adequate': True,\n"
        "     'h1': 0.7, 'h2': 0.8, 'a1': 0.5, 'a2': 0.5,\n"
        "     'ch': None, 'ca': None, 'fd': {}, 'ng': {}}\n"
        "cands = b5.build_cands(eid, M)\n"
        "assert len(cands) == 3, cands\n"
        "assert sorted(c['outcome'] for c in cands) == ['Away', 'Draw', 'Home']\n"
        "print('CANDS=3')\n"
    )

    @requires_fixture("runs_2026_12_02")
    def test_build_cands_runs_without_unbound_local_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            driver = os.path.join(tmp, "run_build_cands.py")
            with open(driver, "w") as f:
                f.write(self.DRIVER % FILES)
            run_dir = materialize_archived_run(
                "/home/hatch/workspace/daily-runs/2026-12-02",
                os.path.join(tmp, "run"))
            # Hard gate fixture: the batch driver now fails
            # closed without a ready AI Mode enrichment record,
            # so the staged run carries the positive ready
            # fixture. The gate itself is unchanged.
            sys.path.insert(
                0, os.path.dirname(os.path.abspath(__file__)))
            from hard_gate_fixture import write_ready_gate
            write_ready_gate(run_dir, board_date="2026-12-02",
                             generation_id="gen1")
            env = dict(os.environ, GOAT_RUN_DIR=run_dir)
            proc = subprocess.run(
                [sys.executable, driver], env=env,
                capture_output=True, text=True, cwd=FILES, timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertIn("CANDS=3", proc.stdout)

    def test_capture_uses_globals_not_bare_name(self):
        # Source-level guard: a bare `_cand_fn = cand` before the nested
        # `def cand` is the exact bug (UnboundLocalError). The capture
        # must go through globals().
        with open(os.path.join(FILES, "build_batch5.py")) as f:
            src = f.read()
        self.assertIn('_cand_fn = globals()["cand"]', src)
        self.assertNotIn("\n    _cand_fn = cand\n", src)


class TestPickNoOddsBounds(unittest.TestCase):
    """NE31 Step 2: batch-5 selection has no odds bounds and no 65% bar.

    A 1.05 pick and a 2.95 pick are both selectable when the story
    (combined score) supports them, and a sub-65% pick ships as a
    selection — never a no-bet. Runs in a subprocess like the Step-0
    regression test, so the 185 MB events.json import does not bloat
    the suite runner's memory.
    """

    PICK_DRIVER = """
import sys
sys.path.insert(0, %r)
import build_batch5 as b5
eid = 'sr:match:test-ne31'
b5.FIX[eid] = {'league': 'Test League'}
b5.PREV[eid] = {'n': 10, 'news': 50, 'home': 70, 'away': 70, 'goals': 70}
M = {'lh': 1.5, 'la': 1.0, 'ph': 0.55, 'pd': 0.25, 'pa': 0.20,
     'covered': True, 'elo_h': 1500, 'elo_a': 1400,
     'precip': None, 'wind': None, 'adequate': True,
     'h1': 0.7, 'h2': 0.8, 'a1': 0.5, 'a2': 0.5,
     'ch': None, 'ca': None, 'fd': {}, 'ng': {}, 'bad_weather': False}
def cand(market, outcome, odds, family, direction, lv, edge, conf, raw_edge, raw_pct=85.0):
    # raw_pct: Slice 1's decide_pick (5 Dec 2026, §2/A1) requires a raw
    # probability for its >= 50%% pick floor. The test isolates the NE31
    # bars (no odds floor, no 65%% bar), so every synthetic candidate
    # clears the floor by default.
    return {'market': market, 'outcome': outcome, 'odds': odds,
            'family': family, 'direction': direction, 'in_set': True,
            'lv_pct': lv, 'value_edge': edge, 'conf': conf, 'raw_edge': raw_edge,
            'raw_pct': raw_pct}
# A: a 1.05 pick the data supports (top combined score) is selected.
candsA = [cand('1X2', 'Home', 1.05, '1x2', 'home', 90, 12.0, 85.0, 12.0),
          cand('1X2', 'Draw', 4.00, '1x2', 'home', 50, 0.0, 50.0, 0.0),
          cand('Over/Under', 'Over', 1.30, 'totals', 'goals', 50, 0.0, 50.0, 0.0)]
p, piv, scored, data, tier, decision = b5.pick(eid, M, candsA)
assert p is not None and p['odds'] == 1.05 and tier == 1, (p, tier)
print('PICK_A=1.05')
# B: a 2.95 pick the data supports is selected.
candsB = [cand('1X2', 'Away', 2.95, '1x2', 'away', 88, 11.0, 84.0, 11.0),
          cand('1X2', 'Home', 1.60, '1x2', 'home', 50, 0.0, 50.0, 0.0),
          cand('Over/Under', 'Over', 1.30, 'totals', 'goals', 50, 0.0, 50.0, 0.0)]
p, piv, scored, data, tier, decision = b5.pick(eid, M, candsB)
assert p is not None and p['odds'] == 2.95 and tier == 1, (p, tier)
print('PICK_B=2.95')
# C: a sub-65 pick (lv_pct 55) the data supports ships as a selection.
candsC = [cand('1X2', 'Home', 2.10, '1x2', 'home', 55, 12.0, 85.0, 12.0),
          cand('1X2', 'Draw', 4.00, '1x2', 'home', 50, 0.0, 50.0, 0.0),
          cand('Over/Under', 'Over', 1.30, 'totals', 'goals', 50, 0.0, 50.0, 0.0)]
p, piv, scored, data, tier, decision = b5.pick(eid, M, candsC)
assert p is not None and p['lv_pct'] == 55 and tier == 1, (p, tier)
print('PICK_C=sub65')
"""

    @requires_fixture("runs_2026_12_02")
    def test_1_05_and_2_95_and_sub65_all_selectable(self):
        with tempfile.TemporaryDirectory() as tmp:
            driver = os.path.join(tmp, "run_pick_ne31.py")
            with open(driver, "w") as f:
                f.write(self.PICK_DRIVER % FILES)
            run_dir = materialize_archived_run(
                "/home/hatch/workspace/daily-runs/2026-12-02",
                os.path.join(tmp, "run"))
            # Hard gate fixture: the batch driver now fails
            # closed without a ready AI Mode enrichment record,
            # so the staged run carries the positive ready
            # fixture. The gate itself is unchanged.
            sys.path.insert(
                0, os.path.dirname(os.path.abspath(__file__)))
            from hard_gate_fixture import write_ready_gate
            write_ready_gate(run_dir, board_date="2026-12-02",
                             generation_id="gen1")
            env = dict(os.environ, GOAT_RUN_DIR=run_dir)
            proc = subprocess.run(
                [sys.executable, driver], env=env,
                capture_output=True, text=True, cwd=FILES, timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertIn("PICK_A=1.05", proc.stdout)
            self.assertIn("PICK_B=2.95", proc.stdout)
            self.assertIn("PICK_C=sub65", proc.stdout)


class TestSlipEligibilityNoBounds(unittest.TestCase):
    """NE31 Step 2: slip eligibility is supported-only + the verifier's
    swap rules. A gate-failing leg (raw_edge under the old +3) and a
    sub-65% leg are both eligible like any other supported leg."""

    def _verdict(self, odds, raw_prob, raw_edge, action="KEEP",
                 audit="SUPPORTED", target_audit=None):
        gv = {"action": action,
              "evidence_audit": {"verdict": audit}}
        if target_audit is not None:
            gv["swap_target_audit"] = {"verdict": target_audit}
        # 5 Dec 2026 value fix: eligibility now reads the CALIBRATED
        # edge (value_edge), not raw_edge. These fixtures record a
        # calibrated edge above the -5 floor, so the NE31 assertions —
        # no raw-edge gate, no 65% bar — still hold under the new
        # contract; the floor itself is pinned by
        # tests/test_value_floor_slips.py.
        return {"verdict": "SELECTION", "market": "1X2",
                "outcome": "Home", "odds": odds, "raw_prob": raw_prob,
                "raw_edge": raw_edge, "value_edge": 1.0,
                "goal_verifier": gv}

    def test_gate_failing_and_sub65_legs_are_eligible(self):
        import slip_builder
        # F7 would have excluded this leg (raw_edge 1.0 < +3).
        v = self._verdict(odds=1.05, raw_prob=90.0, raw_edge=1.0)
        self.assertEqual(slip_builder.eligibility(v, {}),
                         (True, "eligible"))
        # The 65% bar would have excluded this leg (raw_prob 60).
        v = self._verdict(odds=2.95, raw_prob=60.0, raw_edge=1.0)
        self.assertEqual(slip_builder.eligibility(v, {}),
                         (True, "eligible"))
        # SWAP leg whose target is SUPPORTED, raw_edge 1.0.
        v = self._verdict(odds=1.40, raw_prob=55.0, raw_edge=1.0,
                          action="SWAP", target_audit="SUPPORTED")
        self.assertEqual(slip_builder.eligibility(v, {}),
                         (True, "eligible"))

    def test_not_supported_blocks_but_labelled_still_eligible(self):
        import slip_builder
        # Audit 18 Dec 2026 supersedes F-351 C-plus for this label:
        # a NOT_SUPPORTED leg blocks every slip, while a
        # KEEP_LABELLED leg with a supported audit stays eligible.
        v = self._verdict(odds=1.50, raw_prob=70.0, raw_edge=5.0,
                          audit="NOT_SUPPORTED")
        ok, _reason = slip_builder.eligibility(v, {})
        self.assertFalse(ok)
        v = self._verdict(odds=1.50, raw_prob=70.0, raw_edge=5.0,
                          action="KEEP_LABELLED")
        ok, _reason = slip_builder.eligibility(v, {})
        self.assertTrue(ok)


class TestSwapTargetNoFloor(unittest.TestCase):
    """NE31 Step 2: a swap target below 1.25 is no longer blocked on
    odds alone — clause (B) fails a target only when it has no price
    at all. Rule 17 (no Under) still holds."""

    def _target(self, odds):
        return {"family": "totals", "market": "Over/Under",
                "outcome": "Over", "specifier": "1.5", "odds": odds}

    def test_sub_1_25_target_passes_clause_b(self):
        from engine import goal_verifier
        for odds in (1.05, 1.10, 1.20, 1.24):
            ok, reasons = goal_verifier.target_passes_checks(
                self._target(odds), event=None)
            self.assertTrue(ok, (odds, reasons))
            self.assertEqual(reasons, [])

    def test_missing_price_still_fails(self):
        from engine import goal_verifier
        ok, reasons = goal_verifier.target_passes_checks(
            self._target(None), event=None)
        self.assertFalse(ok)
        self.assertTrue(any("odds missing" in r for r in reasons))

    def test_under_target_still_fails(self):
        from engine import goal_verifier
        target = self._target(1.10)
        target["outcome"] = "Under"
        ok, reasons = goal_verifier.target_passes_checks(
            target, event=None)
        self.assertFalse(ok)
        self.assertTrue(any("Under-direction" in r for r in reasons))


class TestRemovedSymbolsGone(unittest.TestCase):
    """NE31 Step 2: regression guard — the removed bounds must not
    come back. Source-level (a bare definition would re-impose the
    bound) and config-level (a stray key would be honoured nowhere,
    but must not linger)."""

    def test_slip_builder_has_no_gate_or_lowvar(self):
        import re
        with open(os.path.join(FILES, "slip_builder.py")) as f:
            src = f.read()
        self.assertIsNone(
            re.search(r"def (is_low_variance|_gate_ok)\b", src))
        self.assertNotIn("gate_raw_edge_below_3", src)
        self.assertNotIn("gate_1x2_below_65", src)

    def test_verifier_has_no_floor_definition(self):
        import re
        for name in ("goal_verifier.py", "goat_verifier_swap.py",
                     "goat_verifier_p8.py"):
            with open(_src(name)) as f:
                src = f.read()
            self.assertIsNone(
                re.search(r"^SWAP_MIN_ODDS\s*=", src, re.M), name)
            self.assertIsNone(
                re.search(r"^def swap_min_odds\b", src, re.M), name)

    def test_verifier_has_no_edge_gain_swap_rule(self):
        # NE32 (2 Dec 2026, Peter: drop the price check — pure win
        # probability): the calibrated-edge-gain swap rule is gone.
        # The old constant must not come back, and no decision logic
        # may compare calibrated-edge gains. (calibrated_edge itself
        # stays as a display/diagnostic utility, and the NE32 removal
        # comments naming the old constant are the only allowed
        # mentions.)
        import re
        for name in ("goal_verifier.py", "verifier_agent.py"):
            with open(_src(name)) as f:
                src = f.read()
            self.assertIsNone(
                re.search(r"^SWAP_MIN_CAL_EDGE_GAIN_PTS\s*=", src, re.M), name)
            self.assertIsNone(
                re.search(r"^GOAL_MIN_CAL_EDGE_GAIN_PTS\s*=", src, re.M), name)
            self.assertNotIn("gain < SWAP_MIN_CAL_EDGE_GAIN_PTS", src, name)
        # The replacement constant is present and is the 2pt ε.
        with open(_src("goal_verifier.py")) as f:
            src = f.read()
        self.assertIsNotNone(
            re.search(r"^SWAP_MIN_CHAT_GAIN_PTS = 2\.0", src, re.M))
        with open(_src("verifier_agent.py")) as f:
            src = f.read()
        self.assertIsNotNone(
            re.search(r"^GOAL_MIN_CHAT_GAIN_PTS = 2\.0", src, re.M))
        # The agent re-checks clause (C) from the record's d_chat.
        self.assertIn('delta.get("d_chat")', src)

    def test_params_and_config_carry_no_bounds(self):
        import json
        with open(os.path.join(FILES, "verifier_params.json")) as f:
            params = json.load(f)
        for key in ("lowvar_max_odds", "lowvar_raw_prob",
                    "lowvar_slips", "swap_min_pmm_odds"):
            self.assertNotIn(key, params)
        self.assertNotIn("min_odds", params.get("s6", {}))
        with open(os.path.join(FILES, "slips_config.json")) as f:
            cfg = json.load(f)
        self.assertNotIn("low_variance", cfg.get("global", {}))
        self.assertNotIn("low_variance", json.dumps(cfg))
        self.assertNotIn("low variance", json.dumps(cfg).lower())
