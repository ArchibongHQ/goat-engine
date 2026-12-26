"""Stage nine selector candidate identity extraction tests.

The extracted module must import only the standard regular
expression module, the selector must re-export the same objects,
and known candidate and outcome identity outputs must not change.
The run folder staging list and gate manifest must carry the new
module, or a staged selector would fail on import.
"""
import ast
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


selector_candidate_identity = _load(
    "selector_candidate_identity_stage9_test",
    os.path.join(FILES, "selector_candidate_identity.py"))
story_selector = _load(
    "story_selector_stage9_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage9_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "_pick_confidence_pct",
    "_candidate_market",
    "_candidate_edge",
    "_candidate_raw_prob",
    "_pre_story_max_edge_candidate",
    "_canonical_outcome",
    "_outcomes_agree",
)


class TestSelectorCandidateIdentityStage9(unittest.TestCase):
    def test_selector_reexports_extracted_names(self):
        loaded = story_selector._selector_candidate_identity
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(
                os.path.join(FILES, "selector_candidate_identity.py")))
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name), getattr(loaded, name), name)

    def test_extracted_module_imports_only_re(self):
        path = os.path.join(FILES, "selector_candidate_identity.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = [node for node in tree.body
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(len(imports), 1)
        self.assertIsInstance(imports[0], ast.Import)
        self.assertEqual([alias.name for alias in imports[0].names], ["re"])

    def test_known_candidate_outputs_unchanged(self):
        identity = selector_candidate_identity
        self.assertEqual(identity._pick_confidence_pct(None), 0.0)
        self.assertEqual(
            identity._pick_confidence_pct(
                {"score": {"confidence_adj": 0.625}, "final_p": 0.9}),
            62.5)
        self.assertEqual(
            identity._pick_confidence_pct({"final_p": 0.734}), 73.4)
        self.assertEqual(
            identity._candidate_market({"market_name": "Over/Under"}),
            "Over/Under")
        self.assertEqual(
            identity._candidate_market({"bookAs": "1X2"}), "1X2")
        self.assertIsNone(identity._candidate_market("not a candidate"))
        self.assertEqual(
            identity._candidate_edge({"value_edge": 4, "edge": 9}), 4.0)
        self.assertEqual(
            identity._candidate_edge({"score": {"edge": 3.5}}), 3.5)
        self.assertIsNone(identity._candidate_edge({"edge": "high"}))
        self.assertEqual(
            identity._candidate_raw_prob({"raw": 55}), 55.0)
        self.assertEqual(
            identity._candidate_raw_prob({"p_stats": 0.625}), 62.5)
        self.assertIsNone(identity._candidate_raw_prob({"raw_prob": "55"}))
        low = {"market": "1X2", "calibrated_edge": 8, "raw_prob": 49.9}
        winner = {"market": "Over/Under", "calibrated_edge": 6,
                  "raw_prob": 50}
        other = {"market": "BTTS", "calibrated_edge": 7, "p_stats": 0.51}
        chosen, eligible = identity._pre_story_max_edge_candidate(
            [low, winner, other, {"edge": 99}])
        self.assertIs(chosen, other)
        self.assertEqual(eligible, 2)
        self.assertEqual(
            identity._pre_story_max_edge_candidate([]), (None, 0))

    def test_known_outcome_outputs_unchanged(self):
        identity = selector_candidate_identity
        self.assertEqual(
            identity._canonical_outcome("Over 2.50 goals"), ("over", 2.5))
        self.assertEqual(
            identity._canonical_outcome("Away (+1.0)"),
            ("ah", "away", 1.0))
        self.assertEqual(
            identity._canonical_outcome("1X"),
            ("dc", frozenset(("home", "draw"))))
        self.assertEqual(
            identity._canonical_outcome("Home Win"), ("side", "home"))
        self.assertEqual(
            identity._canonical_outcome("GG Yes"), ("yes",))
        self.assertEqual(
            identity._canonical_outcome("1 - 3"), ("range", "1-3"))
        self.assertIsNone(identity._canonical_outcome(""))
        self.assertIsNone(identity._canonical_outcome(None))
        self.assertTrue(identity._outcomes_agree("o 2.5", "Over 2.50"))
        self.assertTrue(identity._outcomes_agree("1", "Home Win"))
        self.assertFalse(identity._outcomes_agree("Over 2.5", "Under 2.5"))
        self.assertFalse(identity._outcomes_agree("Home", None))

    def test_staging_and_manifest_carry_module(self):
        self.assertIn(
            "selector_candidate_identity.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn(
            "selector_candidate_identity.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
