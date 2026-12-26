"""Lane 233 S2 consumption proof standard replay tests.

Today's violations are the failing cases. A mechanism that is only
present, merged or shadow is not done. Done needs a caller trace on
the production path, an artefact field, board reflection on the same
generation and head, consumed above zero, and a mutation or removal
control that moved the output.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import (  # noqa: E402
    check_consumption_ledger, stamp_ledger)

HASH = 'a' * 64
HASH2 = 'b' * 64

GEN = "2026-12-25-main-134957-470e9ec4"
HEAD = "2337c32b"


def row(**over):
    base = {
        "mechanism_id": "synthetic_consumed",
        "directive_id": "S2",
        "status": "consumed_proven",
        "claimed_done": True,
        "generation_id": GEN,
        "head": HEAD,
        "unit": "team_sides",
        "caller_trace": {
            "entrypoint": "regenerate_board.py",
            "production_path": ["regenerate_board.py", "story_selector.py"],
            "evidence_kind": "runtime_trace",
            "evidence_sha256": HASH,
        },
        "artefact": {"path": "verdicts.json", "field": "xg.home",
                     "sha256": HASH, "readback_value": "1.42"},
        "board_reflection": {
            "artefact": "board.html", "field": "card.expected_goals",
            "sha256": HASH2, "value": "1.42",
        },
        "counts": {
            "gap": 10, "queried": 10, "answered": 9, "returned": 9,
            "preserved": 8, "parsed": 8, "accepted": 7, "joined": 7,
            "consumed": 6, "affected": 4, "missing": 4,
        },
        "mutation_control": {
            "kind": "removal",
            "target": "xg.home",
            "expected_effect": "selection stamp disappears",
            "observed_effect": "selection stamp disappeared on replay",
            "passed": True,
            "replay_artefact": "mutation_replay.json",
            "replay_sha256": HASH,
            "before_sha256": HASH, "after_sha256": HASH2,
        },
    }
    base.update(over)
    return base


def ledger(rows):
    return stamp_ledger(
        {"schema": "consumption-ledger-v1", "generation_id": GEN,
         "head": HEAD, "rows": rows},
        producer="board_producer.py",
        generated_from=[{"path": "verdicts.json", "sha256": HASH},
                        {"path": "board.html", "sha256": HASH2}])


def codes(result, mechanism_id):
    return {f["code"] for f in result["failures"]
            if f["mechanism_id"] == mechanism_id}


class ConsumptionProofTest(unittest.TestCase):
    def test_synthetic_consumed_row_passes(self):
        result = check_consumption_ledger(ledger([row()]))
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["done"], ["synthetic_consumed"])

    def test_expected_goals_zero_consumed_fails_named(self):
        counts = {"gap": 118, "queried": 118, "answered": 48,
                  "returned": 48, "preserved": 40, "parsed": 40,
                  "accepted": 0, "joined": 0, "consumed": 0,
                  "affected": 0, "missing": 118}
        result = check_consumption_ledger(ledger([row(
            mechanism_id="google_expected_goals", status="present",
            counts=counts)]))
        self.assertFalse(result["passed"])
        self.assertIn("zero_consumed", codes(result, "google_expected_goals"))
        self.assertIn("status_not_done",
                      codes(result, "google_expected_goals"))

    def test_endpoint_twelve_zero_producer_fails_named(self):
        counts = {"gap": 12, "queried": 0, "answered": 0, "returned": 0,
                  "preserved": 0, "parsed": 0, "accepted": 0, "joined": 0,
                  "consumed": 0, "affected": 0, "missing": 12}
        result = check_consumption_ledger(ledger([row(
            mechanism_id="endpoint_families", status="present",
            caller_trace={"entrypoint": "", "production_path": []},
            counts=counts)]))
        got = codes(result, "endpoint_families")
        self.assertIn("caller_trace_missing", got)
        self.assertIn("zero_consumed", got)
        self.assertIn("status_not_done", got)

    def test_oracle_views_shadow_not_done(self):
        result = check_consumption_ledger(ledger([row(
            mechanism_id="oracle_views", status="shadow",
            counts={**row()["counts"], "joined": 0, "consumed": 0,
                    "affected": 0, "missing": 10})]))
        got = codes(result, "oracle_views")
        self.assertIn("status_not_done", got)
        self.assertIn("zero_consumed", got)

    def test_merged_status_not_done(self):
        result = check_consumption_ledger(ledger([row(status="merged")]))
        self.assertIn("status_not_done", codes(result, "synthetic_consumed"))

    def test_lawful_pool_manifest_null_fails_named(self):
        counts = {"gap": 4, "queried": 4, "answered": 4, "returned": 4,
                  "preserved": 4, "parsed": 4, "accepted": 4, "joined": 4,
                  "consumed": 0, "affected": 0, "missing": 4}
        result = check_consumption_ledger(ledger([row(
            mechanism_id="three_odds_lawful_pool", status="wired",
            artefact={"path": "slips.json",
                      "field": "empty_majority_gate.lawful_pool.three_odds"},
            board_reflection={"artefact": "slips.json",
                              "field": "manifest.three_odds",
                              "value": None},
            counts=counts)]))
        got = codes(result, "three_odds_lawful_pool")
        self.assertIn("board_reflection_null", got)
        self.assertIn("zero_consumed", got)

    def test_generation_head_mismatch_fails(self):
        result = check_consumption_ledger(ledger([row(
            generation_id="other-generation", head="deadbeef")]))
        got = codes(result, "synthetic_consumed")
        self.assertIn("generation_mismatch", got)
        self.assertIn("head_mismatch", got)

    def test_mutation_control_required_and_passing(self):
        no_control = row()
        del no_control["mutation_control"]
        result = check_consumption_ledger(ledger([no_control]))
        self.assertIn("mutation_control_missing",
                      codes(result, "synthetic_consumed"))
        failed = row(mutation_control={
            "kind": "removal", "target": "xg.home",
            "expected_effect": "stamp disappears",
            "observed_effect": "no change", "passed": False})
        result = check_consumption_ledger(ledger([failed]))
        self.assertIn("mutation_control_failed",
                      codes(result, "synthetic_consumed"))

    def test_zero_consumed_passes_only_with_exact_peter_ruling(self):
        counts = {**row()["counts"], "consumed": 0, "affected": 0,
                  "missing": 10}
        ruling = {"mechanism_id": "synthetic_consumed",
                  "decided_by": "Peter Archibong",
                  "date": "2026-12-25",
                  "scope": "generation %s ships with this gap disclosed" % GEN,
                  "expiry": "2026-12-26"}
        result = check_consumption_ledger(ledger([row(
            status="present", claimed_done=False, counts=counts,
            ruling=ruling,
            disclosed_sentence="The gap is printed on the board.")]))
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["done"], [])
        self.assertEqual(result["ruled"], ["synthetic_consumed"])
        bad = copy.deepcopy(ruling)
        bad["mechanism_id"] = "some_other_row"
        result = check_consumption_ledger(ledger([row(
            status="present", claimed_done=False, counts=counts,
            ruling=bad,
            disclosed_sentence="The gap is printed on the board.")]))
        self.assertIn("ruling_row_mismatch",
                      codes(result, "synthetic_consumed"))
        self.assertIn("zero_consumed", codes(result, "synthetic_consumed"))

    def test_count_chain_and_missing_field_fail(self):
        counts = {**row()["counts"], "accepted": 99}
        del counts["missing"]
        result = check_consumption_ledger(ledger([row(counts=counts)]))
        got = codes(result, "synthetic_consumed")
        self.assertIn("count_chain_broken", got)
        self.assertIn("count_missing", got)


if __name__ == "__main__":
    unittest.main()
