#!/usr/bin/env python3
"""Structural tests for the v4 (NE1) patches — they pin the SHAPE of the
change, which unit tests of goat_scoring cannot: the gate/score math
lives in one place (goat_scoring), the batch scripts and the verifier
delegate to it, and no second definition of raw_edge, calibrated edge
or margin removal survives in the code touched.

A full end-to-end run of the batch scripts is not feasible here (they
need live enrichment data), so these source-level checks plus
py_compile plus the goat_scoring unit tests are the verification.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

BATCH = ["build_early_analysis.py", "analyse_batch4.py",
         "build_batch5.py", "analyze_batch6.py"]
# Phase 5 (10 Dec 2026): the verifier modules moved into engine/.
VERIFIER = ["engine/goat_verifier.py", "engine/goat_verifier_rederive.py",
            "engine/goat_verifier_swap.py", "verify_board.py"]


def read(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


# The three rule-18 AH pivot gates (review F2, 5 Dec 2026) are the ONE
# deliberate exception to the raw-edge gate rule: they pass the
# CALIBRATED value edge at the same +3 bar, because the calibration
# had already discounted the raw value away. Map of file -> the exact
# calibrated-edge argument that site must pass.
AH_CALIBRATED_GATES = {
    "analyse_batch4.py": 'c["score"]["value_edge"]',
    "build_batch5.py": 'c["value_edge"]',
    "analyze_batch6.py": "c['value_edge']",
}


def _gate_call_sites():
    """Yield (relpath, line_no, argument, context) for every
    value_gate_passes( call in the staging tree's production code
    (tests/ excluded — test files call the gate with literal edges
    to unit-test the predicate itself).

    The function definition itself and docstring mentions of the
    name with an empty argument list are skipped: only real calls
    (non-empty argument) count."""
    sites = []
    for root, dirs, files in os.walk(STAGE):
        dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__")]
        for fn in sorted(files):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, STAGE)
            with open(path) as f:
                src = f.read()
            for m in re.finditer(r"value_gate_passes\(", src):
                line_no = src.count("\n", 0, m.start()) + 1
                line = src.splitlines()[line_no - 1]
                if line.lstrip().startswith("def "):
                    continue  # the definition, not a call site
                i = m.end()  # just past "("
                depth = 1
                j = i
                while j < len(src) and depth:
                    if src[j] == "(":
                        depth += 1
                    elif src[j] == ")":
                        depth -= 1
                    j += 1
                arg = src[i:j - 1].strip()
                if not arg:
                    continue  # docstring mention, e.g. value_gate_passes()
                lines = src.splitlines()
                context = "\n".join(lines[max(0, line_no - 11):line_no])
                sites.append((rel, line_no, arg, context))
    return sites


class TestNoDuplicateDefinitions(unittest.TestCase):
    def test_one_definition_each_in_goat_scoring(self):
        src = read("goat_scoring.py")
        for name in ("def raw_edge(", "def calibrated_edge(",
                     "def margin_removed_implied(",
                     "def calibrated_ev_edge(",
                     "def recorded_calibrated_edge(",
                     "def value_gate_passes("):
            self.assertEqual(src.count(name), 1, name)

    def test_no_second_margin_removal_in_batch_scripts(self):
        # ti() must delegate; no inline "sum(1.0 / o ...)" de-vig left.
        for name in BATCH:
            src = read(name)
            self.assertNotIn("sum(1.0 / o for o in", src, name)
            self.assertNotIn("1.0 / o1 + 1.0 / o12", src, name)

    def test_no_inline_band_table_in_batch_scripts(self):
        for name in BATCH:
            src = read(name)
            self.assertNotIn("return 33", src, name)
            self.assertNotIn("return 23", src, name)
            self.assertIn("gs.band_gap", src, name)

    def test_batch_scripts_import_goat_scoring(self):
        for name in BATCH:
            self.assertIn("import goat_scoring as gs", read(name), name)

    def test_rederive_keeps_its_own_margin_removal_by_design(self):
        # D20 independence: the verifier re-derives from scratch and
        # must NOT import the analysis scoring module — but its copy
        # must exist and be the only margin-removal definition there.
        src = read("engine/goat_verifier_rederive.py")
        self.assertNotIn("import goat_scoring", src)
        self.assertIn("def _margin_removed_implied_for_market(", src)
        self.assertEqual(
            src.count("def _margin_removed_implied_for_market("), 1)


class TestGateIsRawInPatchedCode(unittest.TestCase):
    def test_pivot_gates_use_value_gate_passes(self):
        # The three rule-18 AH pivot gates call value_gate_passes
        # with the CALIBRATED value edge (review F2/G2, 5 Dec 2026)
        # — the one deliberate exception to the raw-edge gate rule,
        # at the same +3 bar. (The old comment claiming a raw edge
        # here was false.)
        self.assertIn('gs.value_gate_passes(c["score"]["value_edge"])',
                      read("analyse_batch4.py"))
        self.assertIn('gs.value_gate_passes(c["value_edge"])',
                      read("build_batch5.py"))
        self.assertIn("gs.value_gate_passes(c['value_edge'])",
                      read("analyze_batch6.py"))

    def test_no_gate_on_band_discounted_confidence(self):
        # SEMANTIC pin (review G2, 5 Dec 2026): value_gate_passes()
        # takes a raw edge everywhere EXCEPT the three named AH pivot
        # gates, which pass the CALIBRATED value edge at the same +3
        # bar. The old version of this test only checked that no call
        # argument contained "conf" — and c["value_edge"] contains no
        # "conf" — so the calibrated gate slipped straight past it.
        # This version enumerates EVERY value_gate_passes() call site
        # in the staging tree (production code; tests/ excluded) and
        # classifies its argument: a fourth call site passing a
        # calibrated edge fails the exact-three assertion below, and
        # an AH gate silently reverting to a raw edge fails it too
        # (the calibrated set would drop to two).
        sites = _gate_call_sites()
        self.assertTrue(sites, "no value_gate_passes call sites found")
        calibrated = [(rel, arg) for rel, _ln, arg, _ctx in sites
                      if "value_edge" in arg]
        self.assertEqual(
            sorted(calibrated),
            sorted(AH_CALIBRATED_GATES.items()),
            "calibrated-edge gate sites must be exactly the three "
            "AH pivot gates")
        for rel, ln, arg, ctx in sites:
            if "value_edge" in arg:
                # A calibrated-edge call must sit in an AH-gate
                # context: the dominant-side AH pool it qualifies.
                self.assertTrue("asian_handicap" in ctx or "ah_all" in ctx,
                                (rel, ln, arg))
            else:
                self.assertNotIn("value_edge", arg, (rel, ln))
                self.assertNotIn("conf", arg, (rel, ln))
                self.assertNotIn("calibrated", arg, (rel, ln))

    def test_score_takes_calibrated_edge(self):
        # score_cand / cand pass the calibrated edge (value_edge) to
        # score(), never the raw edge.
        for name in BATCH:
            src = read(name)
            self.assertNotIn('score(c["edge"]', src, name)
            self.assertNotIn("score(c['edge']", src, name)


class TestVerifierV4Wiring(unittest.TestCase):
    def test_swap_candidate_uses_margin_removed_implied(self):
        src = read("engine/goat_verifier_swap.py")
        self.assertIn("gs.margin_removed_implied_for_market", src)
        self.assertNotIn("cand_edge = (prob * odds - 1.0) * 100", src)
        self.assertIn('"calibrated_edge"', src)
        self.assertIn('"implied_prob"', src)

    def test_apply_path_rebuilds_edge_from_calibrated(self):
        src = read("engine/goat_verifier.py")
        self.assertIn('swapped["calibrated_edge"]', src)
        self.assertNotIn('5.0 * swapped["edge"]', src)
        self.assertIn('swapped.get("implied_prob")', src)

    def test_d4_uses_margin_removed_basis(self):
        src = read("engine/goat_verifier_rederive.py")
        self.assertIn("_margin_removed_implied_for_market(live_market", src)
        self.assertIn("rederived_edge = (rederived - imp_mr) * 100", src)

    def test_verify_board_comment_updated(self):
        src = read("verify_board.py")
        self.assertIn("v4 (NE1)", src)
        self.assertNotIn("the D4 Edge component\n    follows from it exactly",
                         src)


if __name__ == "__main__":
    unittest.main()
