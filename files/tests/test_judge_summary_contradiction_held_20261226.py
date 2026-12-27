"""Held judge summary contradiction evaluator tests.

A lawful summary contradicting the decided flags still reads
coherent in arbiter_core, because the summary is judged for
shape only. This held evaluator names that contradiction. It
grants nothing and is never proof a model ran.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import judge_summary_contradiction_held as held


def decided(summary):
    return {"judge_model_decided": True,
            "model_fact_check_ran": True,
            "judge_degraded": False,
            "model_fact_check_note_summary": summary}


def degraded(summary):
    return {"judge_model_decided": False,
            "model_fact_check_ran": False,
            "judge_degraded": True,
            "model_fact_check_note_summary": summary}


class JudgeSummaryContradictionHeldTests(unittest.TestCase):
    def test_agreeing_summary_no_contradiction(self):
        report = held.evaluate(
            [decided("model_fact_check_ran_and_decided")])
        self.assertEqual(report["contradiction_count"], 0)
        self.assertEqual(report["agreeing_count"], 1)
        self.assertFalse(report["rows"][0]["contradiction"])

    def test_no_model_summary_beside_decided_contradicts(self):
        report = held.evaluate(
            [decided("no_model_fact_check_ran")])
        row = report["rows"][0]
        self.assertTrue(row["contradiction"])
        self.assertEqual(
            row["expected_summary"],
            "model_fact_check_ran_and_decided")
        self.assertEqual(report["contradiction_count"], 1)

    def test_ran_and_decided_beside_degraded_contradicts(self):
        report = held.evaluate(
            [degraded("model_fact_check_ran_and_decided")])
        self.assertTrue(report["rows"][0]["contradiction"])
        self.assertEqual(
            report["rows"][0]["expected_summary"],
            "no_model_fact_check_decided_degraded_fallback")

    def test_ran_but_did_not_decide_derivation(self):
        record = {"judge_model_decided": False,
                  "model_fact_check_ran": True,
                  "judge_degraded": True,
                  "model_fact_check_note_summary":
                      "model_fact_check_ran_but_did_not_decide"}
        report = held.evaluate([record])
        self.assertFalse(report["rows"][0]["contradiction"])

    def test_missing_and_invalid_summary_named_not_echoed(self):
        report = held.evaluate([
            {"judge_model_decided": True},
            decided("free text secret shaped value"),
            decided(10 ** 400),
            "not a record",
            None,
        ])
        self.assertEqual(report["missing_summary_count"], 1)
        self.assertEqual(report["invalid_summary_count"], 2)
        self.assertEqual(report["malformed_count"], 2)
        self.assertEqual(report["contradiction_count"], 0)
        for row in report["rows"]:
            self.assertNotIn(
                "secret", str(row.get("summary")))

    def test_malformed_flags_named_no_crash(self):
        report = held.evaluate([{
            "judge_model_decided": "yes",
            "model_fact_check_note_summary":
                "no_model_fact_check_ran"}])
        self.assertEqual(report["malformed_count"], 1)
        self.assertIsNone(report["rows"][0]["expected_summary"])
        self.assertFalse(report["rows"][0]["contradiction"])

    def test_huge_list_echo_bounded_counts_all(self):
        records = [decided("no_model_fact_check_ran")] * 100000
        report = held.evaluate(records)
        self.assertEqual(report["total"], 100000)
        self.assertEqual(report["contradiction_count"], 100000)
        self.assertEqual(len(report["rows"]), 100)
        self.assertEqual(report["rows_echoed"], 100)
        self.assertEqual(report["rows_omitted"], 99900)
        self.assertEqual(report["rows_bound"], 100)
        self.assertTrue(
            all(value is False
                for value in report["grants"].values()))

    def test_small_list_echoes_all_rows(self):
        report = held.evaluate(
            [decided("model_fact_check_ran_and_decided")] * 3)
        self.assertEqual(report["total"], 3)
        self.assertEqual(len(report["rows"]), 3)
        self.assertEqual(report["rows_echoed"], 3)
        self.assertEqual(report["rows_omitted"], 0)
        self.assertEqual(report["rows_bound"], 100)

    def test_grants_all_false_and_never_proof(self):
        report = held.evaluate(
            [decided("no_model_fact_check_ran")])
        self.assertTrue(report["grants"])
        self.assertTrue(
            all(value is False
                for value in report["grants"].values()))
        self.assertIn("never proof a model ran",
                      report["proof_note"])
        mutated = held.evaluate([])
        mutated["grants"]["merge"] = True
        self.assertFalse(held.evaluate([])["grants"]["merge"])


if __name__ == "__main__":
    unittest.main()
