"""QA-010 to QA-013: error injected detector proof.

Each detector is fed a deliberately broken input and must name the
break, and a clean input and must stay quiet. These tests prove the
detectors. They do not prove a live board, a live restart, or a live
checkout; those need the named live runs in docs/qa-proof.md.
"""
import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load_proof():
    spec = importlib.util.spec_from_file_location(
        "qa_proof", os.path.join(ROOT, ".qa/qa_proof.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GOOD = {"expected_goals": 1.4, "weather": "dry, 24C",
        "market_manifest": ["1X2", "Over 2.5"],
        "rationale": "Home side creates more and concedes little."}


class SilentGapTests(unittest.TestCase):
    def test_clean_record_is_quiet(self):
        result = load_proof().detect_silent_gaps(dict(GOOD))
        self.assertEqual(result["silent"], [])

    def test_silent_zero_and_missing_fields_are_named(self):
        bad = {"expected_goals": 0, "weather": "",
               "market_manifest": [], "rationale": ""}
        result = load_proof().detect_silent_gaps(bad)
        self.assertEqual(len(result["silent"]), 4)

    def test_named_gap_is_reported_not_failed(self):
        record = dict(GOOD, expected_goals=0,
                      expected_goals_gap_reason=(
                          "Not publicly available for this league"))
        result = load_proof().detect_silent_gaps(record)
        self.assertEqual(result["silent"], [])
        self.assertEqual(len(result["named"]), 1)

    def test_fixture_level_gap_carries_its_index(self):
        board = {"fixtures": [dict(GOOD), dict(GOOD, weather=None)]}
        result = load_proof().detect_silent_gaps(board)
        self.assertIn("fixtures[1].weather", result["silent"][0])


class DeliveryLedgerTests(unittest.TestCase):
    def entry(self, **over):
        base = {"board_date": "2026-12-24", "channel": "whatsapp",
                "idempotency_key": "board-2026-12-24",
                "status": "delivered", "receipt_id": "r1"}
        base.update(over)
        return base

    def test_single_delivery_with_receipt_is_quiet(self):
        proof = load_proof()
        self.assertEqual(
            proof.check_delivery_ledger([self.entry()]), [])

    def test_restart_duplicate_is_named(self):
        proof = load_proof()
        problems = proof.check_delivery_ledger(
            [self.entry(), self.entry(receipt_id="r2")])
        self.assertTrue(any("duplicate delivery" in p
                            for p in problems))

    def test_delivered_without_receipt_is_named(self):
        proof = load_proof()
        problems = proof.check_delivery_ledger(
            [self.entry(receipt_id="")])
        self.assertTrue(any("no receipt" in p for p in problems))


class ProofEnvTests(unittest.TestCase):
    def test_clean_settled_env_is_quiet(self):
        proof = load_proof()
        self.assertEqual(proof.proof_env_problems(
            "abc", "abc", [], 1.0, 8.0, 2, "/usr/bin/python3"), [])

    def test_moved_head_dirty_tree_load_and_workers_named(self):
        proof = load_proof()
        problems = proof.proof_env_problems(
            "def", "abc", [" M files/calibration.json"], 99.0, 8.0,
            8, "")
        self.assertEqual(len(problems), 5)


class DriftTests(unittest.TestCase):
    def test_identical_trees_are_quiet_and_drift_is_named(self):
        proof = load_proof()
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            live = os.path.join(tmp, "live")
            os.makedirs(repo)
            os.makedirs(live)
            for folder, text in ((repo, "same"), (live, "same")):
                with open(os.path.join(folder, "a.py"), "w") as fh:
                    fh.write(text)
            clean = proof.compare_trees(repo, live)
            self.assertEqual(clean["differ"], [])
            with open(os.path.join(live, "shadow_calibration.json"),
                      "w") as fh:
                fh.write("{}")
            with open(os.path.join(live, "a.py"), "w") as fh:
                fh.write("changed")
            drift = proof.compare_trees(repo, live)
            self.assertEqual(drift["only_live"],
                             ["shadow_calibration.json"])
            self.assertEqual(drift["differ"], ["a.py"])


if __name__ == "__main__":
    unittest.main()
