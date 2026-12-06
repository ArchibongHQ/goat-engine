#!/usr/bin/env python3
"""Tests for the targeted research trigger (staging only).

Run:  python3 -m unittest test_research_trigger -v
      (from ~/workspace/scratch/loop-research-trigger-2026-12-04/)

Coverage (the brief's three required tests, plus the plug-ins):
  (a) the trigger fires for genuinely stuck components and does NOT fire
      for healthy ones — on the REAL Phase 2 experiment log fixture.
  (b) a research output produces a well-formed candidate (transform +
      expectation + falsifier + sources, all present).
  (c) the H4 separation holds — an import audit over the research
      module's own source proves it has no import/call path to the
      evaluator's scoring functions.
  (d) the H6 plug-in: detect_stuck_components on the real log returns
      exactly the expected triggers.
  (e) the H7 plug-in: propose_from_research produces a STAGED_FOR_REVIEW
      proposal with the real evaluation_spec, and rejects a bad candidate.
  (f) reproduction de-duplication: a re-run of the same spec on the
      same snapshot is not a distinct attempt.
"""

from __future__ import annotations

import ast
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import h7_bridge
import research_trigger as rt
import stuck_detector as sd

FIXTURES = HERE / "fixtures"
LOG = FIXTURES / "experiment_log.jsonl"
REFUTATIONS = FIXTURES / "refutations.json"

EVALUATOR_VERSION = "evaluator-v1.0.4-2026-12-04"
GATE_MIN_N = 300

# --- Mock backend (same canned findings as demo.py) -------------------------
# Kept small here: one finding per family, enough to synthesise a
# well-formed candidate. The full canned set lives in demo.py.

MOCK_FINDINGS = {
    "temperature": [{
        "title": "On Calibration of Modern Neural Networks",
        "source": "Guo et al. 2017, temperature scaling",
        "claim": "A single global temperature is a compromise across regimes.",
        "applies_why": "The global T helps on 2 Dec and hurts on 3 Dec.",
        "identifier": "Guo et al. 2017",
    }],
    "band_temperature": [{
        "title": "On Calibration of Modern Neural Networks",
        "source": "Guo et al. 2017, reliability diagrams",
        "claim": "Calibration is binned by claimed confidence, not by odds.",
        "applies_why": "The Loop's band is an odds band, not a confidence bin.",
        "identifier": "Guo et al. 2017",
    }],
}


def mock_search(question: str) -> list[dict]:
    q = question.lower()
    if "band" in q:
        return list(MOCK_FINDINGS["band_temperature"])
    return list(MOCK_FINDINGS["temperature"])


def _worked_transform(family: str) -> dict:
    if family == "temperature":
        return {
            "name": "conditional_temperature",
            "params": {"k": 1.0, "trailing_days": 2},
            "definition": "Apply temperature T = 1 + k*g where g is the "
                          "trailing calibration gap.",
            "allow_listed": False,
        }
    return {
        "name": "drop_band_temperature",
        "params": {},
        "definition": "Remove the band_temperature family from future sweeps.",
        # Review fix (6 Dec 2026): was True — a drop names no transform,
        # so allow_listed must be False (see research_trigger.
        # validate_candidate). Mirrors the canned H7-RT02 candidate.
        "allow_listed": False,
    }


class TestTriggerDetection(unittest.TestCase):
    """(a) + (d): fires for stuck components, not for healthy ones."""

    def setUp(self):
        self.entries = sd.load_experiment_log(LOG)
        self.refutations = sd.load_refutations(REFUTATIONS)

    def test_real_log_fires_exactly_two_triggers(self):
        triggers = sd.detect_stuck_components(self.entries, self.refutations)
        fired = {t["family"]: t["condition"] for t in triggers}
        self.assertEqual(
            fired,
            {
                "temperature": "T1_direction_refuted",
                "band_temperature": "T3_hypothesis_refuted",
            },
            "on the real log exactly temperature (T1) and "
            "band_temperature (T3) must fire",
        )

    def test_temperature_fires_on_worsening_on_largest_n(self):
        triggers = sd.detect_stuck_components(self.entries, self.refutations)
        temp = next(t for t in triggers if t["family"] == "temperature")
        self.assertEqual(temp["condition"], "T1_direction_refuted")
        # The evidence is P2-202: +0.008068 on n=183 (the largest set).
        self.assertEqual(temp["evidence"]["largest_n_id"], "P2-202")
        self.assertAlmostEqual(temp["evidence"]["largest_n_delta"], 0.008068)
        self.assertEqual(temp["n_current"], 183)
        self.assertFalse(temp["gate_met"])  # n=183 < 300
        self.assertTrue(temp["method_blocked"])  # T1 is a method question

    def test_band_temperature_fires_on_refutation(self):
        triggers = sd.detect_stuck_components(self.entries, self.refutations)
        band = next(t for t in triggers if t["family"] == "band_temperature")
        self.assertEqual(band["condition"], "T3_hypothesis_refuted")
        self.assertEqual(band["evidence"]["hypothesis_id"], "H7-P03")

    def test_temp_shrink_does_not_fire_thin_data_is_not_stuck(self):
        # temp_shrink has 3 distinct attempts, all improving, all noise
        # at n<300 — that is a DATA problem (hold for n>=300), not a
        # method problem. The trigger must NOT fire for it.
        triggers = sd.detect_stuck_components(self.entries, self.refutations)
        self.assertNotIn("temp_shrink", [t["family"] for t in triggers])

    def test_shrink_does_not_fire_only_two_attempts(self):
        triggers = sd.detect_stuck_components(self.entries, self.refutations)
        self.assertNotIn("shrink_to_fair", [t["family"] for t in triggers])

    def test_untried_families_do_not_fire(self):
        # band_shift and corners were never tried in Phase 2 — deferred,
        # not stuck. A family with no attempts must never trigger.
        triggers = sd.detect_stuck_components(self.entries, self.refutations)
        fired = [t["family"] for t in triggers]
        self.assertNotIn("band_shift", fired)
        self.assertNotIn("corner_shift", fired)

    def test_no_refutations_file_means_no_t3(self):
        # Without refutations.json, band_temperature must not fire (its
        # only firing condition is T3, and it has only 2 distinct
        # attempts, below the T2 threshold of 3).
        triggers = sd.detect_stuck_components(self.entries, {})
        fired = {t["family"]: t["condition"] for t in triggers}
        self.assertEqual(fired, {"temperature": "T1_direction_refuted"})

    def test_t2_exhausted_without_signal_synthetic(self):
        # A family tried 3+ times with negligible effects must fire T2.
        entries = [
            {"id": f"SYN-{i}", "change": f"Band shift delta {d} on odds 1.30-1.50",
             "status": "DISCARD — noise", "delta_logloss": d,
             "n_decisive": 96, "bootstrap_ci": "[-0.010, +0.008]"}
            for i, d in enumerate([-0.002, -0.001, -0.004])
        ]
        # Distinct specs: the deltas differ, so spec keys differ.
        triggers = sd.detect_stuck_components(entries, {})
        self.assertEqual(len(triggers), 1)
        self.assertEqual(triggers[0]["family"], "band_shift")
        self.assertEqual(triggers[0]["condition"], "T2_exhausted_without_signal")


class TestReproductionDedup(unittest.TestCase):
    """(f): a re-run of the same spec on the same snapshot is not distinct."""

    def test_p2_101_is_a_reproduction_of_p2_002(self):
        entries = sd.load_experiment_log(LOG)
        attempts = sd.distinct_attempts(entries, "temp_shrink")
        # P2-002 (T=1.5, n96), P2-004 (T=1.2, n96), P2-201 (T=1.5, n183).
        # P2-101 (same spec as P2-002, same n=96) must NOT add one.
        self.assertEqual(len(attempts), 3)
        self.assertEqual(
            [e["id"] for e in attempts],
            ["P2-201", "P2-002", "P2-004"],
            "newest (largest-n) first; P2-101 deduplicated away",
        )

    def test_machinery_check_does_not_count(self):
        entries = sd.load_experiment_log(LOG)
        attempts = sd.distinct_attempts(entries, "temperature")
        # P2-000 is a machinery check, not a temperature experiment.
        self.assertEqual([e["id"] for e in attempts], ["P2-202", "P2-102"])


class TestResearchCandidate(unittest.TestCase):
    """(b): a research output produces a well-formed candidate."""

    def _candidate_for(self, family: str) -> dict:
        entries = sd.load_experiment_log(LOG)
        refutations = sd.load_refutations(REFUTATIONS)
        trigger = next(
            t for t in sd.detect_stuck_components(entries, refutations)
            if t["family"] == family)
        result = rt.run_research(trigger, entries, mock_search,
                                 EVALUATOR_VERSION, GATE_MIN_N)
        self.assertGreater(len(result["findings"]), 0,
                           "the mock backend must return findings")
        kind = "transform" if family == "temperature" else "drop"
        return rt.synthesize_candidate(
            result["brief"], result["findings"],
            candidate_id=f"RT-{family}-01",
            kind=kind,
            transform=_worked_transform(family),
            expectation="Log-loss falls versus the global soften on the "
                        "cumulative held-out set.",
            falsifier="If it does not beat the global T=1.5 on the "
                      "cumulative set, discard it.",
            evaluator_version=EVALUATOR_VERSION,
            gate_min_n=GATE_MIN_N,
        )

    def test_temperature_candidate_is_well_formed(self):
        c = self._candidate_for("temperature")
        for field in rt.REQUIRED_CANDIDATE_FIELDS:
            self.assertIn(field, c, f"candidate missing {field}")
            self.assertTrue(c[field] not in (None, "", [], {}),
                            f"candidate field {field} is empty")
        self.assertEqual(c["kind"], "transform")
        self.assertEqual(c["transform"]["name"], "conditional_temperature")
        self.assertFalse(c["transform"]["allow_listed"])
        self.assertEqual(c["status"], "STAGED_FOR_REVIEW")
        self.assertEqual(c["evaluation_spec"]["evaluator_version"],
                         EVALUATOR_VERSION)
        self.assertEqual(c["evaluation_spec"]["gate_minN"], 300)
        self.assertEqual(len(c["sources"]), 1)
        self.assertTrue(c["sources"][0]["applies_why"])

    def test_drop_candidate_is_well_formed(self):
        c = self._candidate_for("band_temperature")
        self.assertEqual(c["kind"], "drop")
        self.assertEqual(c["transform"]["name"], "drop_band_temperature")
        self.assertTrue(c["falsifier"])

    def test_candidate_without_falsifier_is_rejected(self):
        entries = sd.load_experiment_log(LOG)
        refutations = sd.load_refutations(REFUTATIONS)
        trigger = next(
            t for t in sd.detect_stuck_components(entries, refutations)
            if t["family"] == "temperature")
        brief = rt.build_research_brief("temperature", trigger, entries)
        findings = mock_search("temperature")
        with self.assertRaises(ValueError):
            rt.synthesize_candidate(
                brief, findings, candidate_id="RT-temperature-01",
                kind="transform", transform=_worked_transform("temperature"),
                expectation="Log-loss falls.",
                falsifier="",  # empty falsifier
                evaluator_version=EVALUATOR_VERSION)

    def test_candidate_without_sources_is_rejected(self):
        entries = sd.load_experiment_log(LOG)
        refutations = sd.load_refutations(REFUTATIONS)
        trigger = next(
            t for t in sd.detect_stuck_components(entries, refutations)
            if t["family"] == "temperature")
        brief = rt.build_research_brief("temperature", trigger, entries)
        with self.assertRaises(ValueError):
            rt.synthesize_candidate(
                brief, [], candidate_id="RT-temperature-01",
                kind="transform", transform=_worked_transform("temperature"),
                expectation="Log-loss falls.",
                falsifier="If it does not beat T=1.5, discard it.",
                evaluator_version=EVALUATOR_VERSION)

    def test_candidate_with_forbidden_key_is_rejected(self):
        entries = sd.load_experiment_log(LOG)
        refutations = sd.load_refutations(REFUTATIONS)
        trigger = next(
            t for t in sd.detect_stuck_components(entries, refutations)
            if t["family"] == "temperature")
        brief = rt.build_research_brief("temperature", trigger, entries)
        findings = mock_search("temperature")
        candidate = rt.synthesize_candidate(
            brief, findings, candidate_id="RT-temperature-01",
            kind="transform", transform=_worked_transform("temperature"),
            expectation="Log-loss falls.",
            falsifier="If it does not beat T=1.5, discard it.",
            evaluator_version=EVALUATOR_VERSION)
        candidate["verdict"] = "KEEP"  # forbidden: the research step never grades
        with self.assertRaises(ValueError):
            rt.validate_candidate(candidate)

    def test_candidate_naming_evaluator_is_rejected(self):
        entries = sd.load_experiment_log(LOG)
        refutations = sd.load_refutations(REFUTATIONS)
        trigger = next(
            t for t in sd.detect_stuck_components(entries, refutations)
            if t["family"] == "temperature")
        brief = rt.build_research_brief("temperature", trigger, entries)
        findings = mock_search("temperature")
        bad_transform = dict(_worked_transform("temperature"))
        bad_transform["definition"] = (
            "Edit evaluator.py so the gate threshold is lower.")
        with self.assertRaises(ValueError):
            rt.synthesize_candidate(
                brief, findings, candidate_id="RT-temperature-01",
                kind="transform", transform=bad_transform,
                expectation="Log-loss falls.",
                falsifier="If it does not beat T=1.5, discard it.",
                evaluator_version=EVALUATOR_VERSION)


class TestH7Bridge(unittest.TestCase):
    """(e): H7 turns a validated candidate into a proposal, or rejects it."""

    def _proposal_for(self, family: str):
        entries = sd.load_experiment_log(LOG)
        refutations = sd.load_refutations(REFUTATIONS)
        trigger = next(
            t for t in sd.detect_stuck_components(entries, refutations)
            if t["family"] == family)
        result = rt.run_research(trigger, entries, mock_search,
                                 EVALUATOR_VERSION, GATE_MIN_N)
        kind = "transform" if family == "temperature" else "drop"
        candidate = rt.synthesize_candidate(
            result["brief"], result["findings"],
            candidate_id=f"RT-{family}-01",
            kind=kind, transform=_worked_transform(family),
            expectation="Log-loss falls versus the global soften.",
            falsifier="If it does not beat T=1.5, discard it.",
            evaluator_version=EVALUATOR_VERSION, gate_min_n=GATE_MIN_N)
        return h7_bridge.propose_from_research(
            candidate, "H7-RT01", "window2-cumulative-2026-12-04",
            EVALUATOR_VERSION, GATE_MIN_N)

    def test_proposal_is_staged_with_real_evaluation_spec(self):
        proposal, rejection = self._proposal_for("temperature")
        self.assertIsNone(rejection)
        self.assertEqual(proposal["status"], "STAGED_FOR_REVIEW")
        self.assertEqual(proposal["evaluation_spec"]["evaluator_version"],
                         EVALUATOR_VERSION)
        self.assertEqual(proposal["evaluation_spec"]["metric"], "log_loss")
        self.assertEqual(proposal["evaluation_spec"]["gate_minN"], 300)
        self.assertEqual(proposal["source"], "h7_gepa_proposer")
        self.assertEqual(proposal["provenance"]["origin"], "research_trigger")
        self.assertEqual(proposal["research_candidate_id"], "RT-temperature-01")
        self.assertIn("P2-202", proposal["parent_experiment_ids"])

    def test_drop_candidate_gets_add_support_ladder(self):
        proposal, rejection = self._proposal_for("band_temperature")
        self.assertIsNone(rejection)
        self.assertEqual(proposal["ladder_action"], "add_support")

    def test_bridge_rejects_invalid_candidate(self):
        proposal, rejection = h7_bridge.propose_from_research(
            {"id": "RT-bad-01"}, "H7-RT99",
            "window2-cumulative-2026-12-04", EVALUATOR_VERSION, GATE_MIN_N)
        self.assertIsNone(proposal)
        self.assertIsNotNone(rejection)
        self.assertEqual(rejection["reason"], "validation_failed")


class TestH4Separation(unittest.TestCase):
    """(c): the research module has no import/call path to the evaluator."""

    # The evaluator's scoring surface: module names and function names
    # the research step must never touch. (Names only — this test reads
    # the module's source and asserts absence; it does not import the
    # evaluator.)
    FORBIDDEN_IMPORTS = (
        "evaluator", "checker", "calibration_gate", "calibration_diagnostics",
        "clv", "closing_odds", "backtest_harness", "scoring", "goat_scoring",
        "goal_verifier", "run_experiment", "transforms", "goat_history",
    )
    FORBIDDEN_CALLS = (
        "run_experiment", "apply_transform", "score", "evaluate",
        "load_picks", "heldout_split", "sqlite3", "connect(",
    )

    def _module_source(self, name: str) -> str:
        return (HERE / name).read_text(encoding="utf-8")

    def test_research_trigger_import_audit(self):
        source = self._module_source("research_trigger.py")
        tree = ast.parse(source)
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module.split(".")[0])
        # Only the standard library may be imported.
        stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else None
        for imp in imports:
            if stdlib is not None:
                self.assertIn(imp, stdlib,
                              f"research_trigger imports non-stdlib {imp!r}")
            self.assertNotIn(imp, self.FORBIDDEN_IMPORTS,
                             f"research_trigger imports forbidden {imp!r}")
        lowered = source.lower()
        for name in self.FORBIDDEN_IMPORTS:
            self.assertNotIn(f"import {name}", lowered)
            self.assertNotIn(f"from {name}", lowered)
        for call in ("sqlite3", "run_experiment(", "apply_transform(",
                     "heldout_split("):
            self.assertNotIn(call, source,
                             f"research_trigger contains forbidden call {call!r}")

    def test_stuck_detector_import_audit(self):
        source = self._module_source("stuck_detector.py")
        tree = ast.parse(source)
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module.split(".")[0])
        stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else None
        for imp in imports:
            if stdlib is not None:
                self.assertIn(imp, stdlib,
                              f"stuck_detector imports non-stdlib {imp!r}")
        for call in ("sqlite3", "run_experiment(", "apply_transform(",
                     "heldout_split("):
            self.assertNotIn(call, source)

    def test_h7_bridge_import_audit(self):
        source = self._module_source("h7_bridge.py")
        tree = ast.parse(source)
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module.split(".")[0])
        # h7_bridge may import research_trigger (its own sibling) and
        # stdlib — nothing else.
        allowed = {"research_trigger"}
        stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else None
        for imp in imports:
            self.assertTrue(
                imp in allowed or (stdlib is not None and imp in stdlib),
                f"h7_bridge imports unexpected {imp!r}")
        for call in ("sqlite3", "run_experiment(", "apply_transform(",
                     "heldout_split("):
            self.assertNotIn(call, source)

    def test_no_network_code_in_research_trigger(self):
        source = self._module_source("research_trigger.py")
        for token in ("urllib", "requests", "http.client", "socket",
                      "urlopen", "curl", "wget"):
            self.assertNotIn(token, source,
                             f"research_trigger contains network token {token!r}")

    def test_backend_is_injected_not_imported(self):
        # run_research takes the backend as a parameter — the module
        # never constructs one itself.
        import inspect
        sig = inspect.signature(rt.run_research)
        self.assertIn("search_backend", sig.parameters)


if __name__ == "__main__":
    unittest.main()
