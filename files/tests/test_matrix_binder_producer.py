"""Synthetic tests for lane 819 binder producer and evaluators.

No real binder, no real ruling, no board claim. Ruling text here is
a synthetic shape proving field binding only. Codes zero.
"""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matrix_binder_producer as producer
import matrix_binder_validator as validator

HEAD = "a" * 40
GEN = "syn819-generation"
FROZEN = "2026-12-25T22:30:00+01:00"
CAPTURED = "2026-12-25T22:00:00+01:00"
MATRIX = b'{"synthetic": true}\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Fixture:
    def __init__(self, root):
        self.run = Path(root) / "run"
        self.repo = Path(root) / "repo"
        self.run.mkdir(parents=True)
        self.repo.mkdir(parents=True)
        (self.run / "matrix.json").write_bytes(MATRIX)

    def evidence(self, row_id, kind="held", **over):
        name = "%s.json" % row_id.lower()
        data = json.dumps({"value": True}).encode()
        (self.run / name).write_bytes(data)
        item = {
            "evidence_id": row_id + "-E01",
            "source_kind": kind,
            "required": True,
            "required_for": None,
            "artefact_root": "run_folder",
            "artefact_path": name,
            "artefact_sha256": sha(data),
            "artefact_bytes": len(data),
            "generation_id": GEN,
            "head_commit": HEAD,
            "field_path": "/value",
            "extractor_id": None,
            "observed_value": True,
            "observed_value_sha256": None,
            "expected_rule": "Synthetic field equals true.",
            "expected_value": True,
            "expected_value_sha256": None,
            "result": "pass",
            "reviewer_attested": True,
            "captured_at_wat": CAPTURED,
            "producer_role": "Evidence Producer Role",
            "reviewer_role": "Evidence Reviewer Role",
            "canonicalisation": None,
        }
        item.update(over)
        return item

    def ruling(self, row_id="D09", **over):
        text = (
            "Synthetic shape only. I, Peter Archibong, rule row %s "
            "for the 2026-12-26 board, scope 2026-12-26 board only, "
            "expiry first board after 2026-12-26 or "
            "2026-12-29T23:59:00+01:00, gap named in the binder."
            % row_id
        )
        ruling = {
            "row_id": row_id,
            "exact_text": text,
            "exact_text_sha256": sha(text.encode()),
            "recorded_at_wat": "2026-12-25T22:10:00+01:00",
            "decider": "Peter Archibong",
            "scope": "2026-12-26 board only",
            "expiry_wat": "2026-12-29T23:59:00+01:00",
            "expiry_event": "first board after 2026-12-26",
            "gap_named": "Synthetic gap.",
            "record_path": "decision-record.txt",
            "record_file_sha256": "0" * 64,
            "readback_verified": True,
            "related_narrowing_sha256": [],
            "pre_ruling_freeze": None,
            "adopted_narrowing": None,
            "d06_ruling": None,
        }
        ruling.update(over)
        return ruling

    def spec(self):
        rows = []
        frozen_before = {}
        for n in range(1, 21):
            row_id = "D%02d" % n
            frozen_before[row_id] = "unproven"
            rows.append({
                "row_id": row_id,
                "label_only": "Synthetic label %s" % row_id,
                "directive_source": {
                    "registry_ref": "syn819-registry-%s" % row_id,
                    "verbatim_status": "unknown",
                    "verbatim_text_sha256": None,
                },
                "status_before": "unproven",
                "status_after": "proven",
                "evidence": [self.evidence(row_id)],
                "remainder": None,
                "ruling": None,
                "ship_disposition": "proven",
                "decision_reason": "Synthetic reason %s." % row_id,
                "d06_extension": None,
            })
            if row_id == "D06":
                rows[-1]["evidence"][0]["required_for"] = "status_move"
                rows[-1]["d06_extension"] = {
                    "display_mark": "unproven",
                    "standard_applied": "option_c_present_class",
                    "standard_set_aside": None,
                    "overall_words": "Synthetic overall words.",
                }
        return {
            "board_date": "2026-12-26",
            "generation_id": GEN,
            "generation_kind": "held",
            "frozen_at_wat": FROZEN,
            "matrix_source": {"path": "matrix.json",
                              "sha256": sha(MATRIX),
                              "bytes": len(MATRIX)},
            "head": {
                "merged_commit": HEAD,
                "tree_sha": "b" * 40,
                "origin_commit": HEAD,
                "origin_readback_at_wat": "2026-12-25T22:20:00+01:00",
                "live_sync_proof_sha256": "3" * 64,
                "exact_suite_record_sha256": "4" * 64,
            },
            "supersedes_binder_sha256": None,
            "created_by_role": "Binder Creator Role",
            "reviewer_role": "Binder Reviewer Role",
            "frozen_status_before": frozen_before,
            "rows": rows,
        }


class ProducerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def refuse_code(self, spec):
        with self.assertRaises(producer.ProducerRefusal) as caught:
            producer.produce_candidate(spec)
        return caught.exception.code

    def test_candidate_canonical_hashes_and_counts(self):
        binder, raw = producer.produce_candidate(self.fx.spec())
        self.assertEqual(binder["schema_version"],
                         validator.BINDER_SCHEMA)
        self.assertEqual([r["row_id"] for r in binder["rows"]],
                         list(validator.ROW_IDS))
        self.assertEqual(binder["counts"]["status"]["proven"], 20)
        self.assertEqual(binder["counts"]["disposition"]["proven"], 20)
        body = {k: v for k, v in binder.items()
                if k != "binder_sha256"}
        self.assertEqual(binder["binder_sha256"],
                         sha(validator.canonical_json(body)))
        self.assertEqual(raw, validator.canonical_json(binder))
        for row in binder["rows"]:
            self.assertEqual(row["clear_path"],
                             validator.CLEAR_PATH[row["row_id"]])
            self.assertFalse(row["label_is_directive"])

    def test_status_before_must_be_frozen25_never_future(self):
        spec = self.fx.spec()
        spec["rows"][0]["status_before"] = "violated"
        self.assertEqual(self.refuse_code(spec),
                         "status_before_not_frozen25")
        spec = self.fx.spec()
        spec["rows"][0]["evidence"][0]["captured_at_wat"] = (
            "2026-12-25T23:00:00+01:00")
        self.assertEqual(self.refuse_code(spec), "capture_after_freeze")
        spec = self.fx.spec()
        spec["generation_id"] = validator.FROZEN_GENERATION
        self.assertEqual(self.refuse_code(spec),
                         "frozen25_generation_not_tomorrow_proof")

    def test_verbatim_source_hash_binds(self):
        spec = self.fx.spec()
        spec["rows"][0]["directive_source"] = {
            "registry_ref": "syn819-registry-D01",
            "verbatim_status": "exact",
            "verbatim_text": "Synthetic directive words.",
            "verbatim_text_sha256": "0" * 64,
        }
        self.assertEqual(self.refuse_code(spec),
                         "verbatim_text_hash_mismatch")
        spec["rows"][0]["directive_source"]["verbatim_text_sha256"] = (
            sha(b"Synthetic directive words."))
        binder, _raw = producer.produce_candidate(spec)
        source = binder["rows"][0]["directive_source"]
        self.assertNotIn("verbatim_text", source)

    def test_traceability_never_proof(self):
        spec = self.fx.spec()
        spec["rows"][0]["evidence"][0].update(
            source_kind="summary", required=False,
            reviewer_attested=False, result="pass")
        self.assertEqual(self.refuse_code(spec),
                         "traceability_offered_as_proof")
        spec = self.fx.spec()
        spec["rows"][0]["evidence"][0].update(
            source_kind="review", required=True)
        self.assertEqual(self.refuse_code(spec),
                         "traceability_offered_as_proof")

    def test_maker_reviewer_and_binding_refusals(self):
        spec = self.fx.spec()
        spec["reviewer_role"] = spec["created_by_role"]
        self.assertEqual(self.refuse_code(spec), "maker_equals_reviewer")
        spec = self.fx.spec()
        spec["rows"][0]["evidence"][0]["generation_id"] = "other-gen"
        self.assertEqual(self.refuse_code(spec),
                         "evidence_generation_unbound")
        spec = self.fx.spec()
        spec["rows"][0]["evidence"][0]["artefact_path"] = "../escape.json"
        self.assertEqual(self.refuse_code(spec), "artefact_root_escape")

    def test_d06_extension_and_required_for_shape(self):
        spec = self.fx.spec()
        spec["rows"][5]["d06_extension"] = None
        self.assertEqual(self.refuse_code(spec),
                         "d06_extension_missing")
        spec = self.fx.spec()
        spec["rows"][5]["evidence"][0]["required_for"] = None
        self.assertEqual(self.refuse_code(spec),
                         "d06_required_for_invalid")
        spec["rows"][5]["evidence"][0]["required_for"] = "status_move"
        binder, _raw = producer.produce_candidate(spec)
        self.assertIsNotNone(binder["rows"][5]["d06_extension"])
        spec = self.fx.spec()
        spec["rows"][0]["evidence"][0]["required_for"] = "status_move"
        self.assertEqual(self.refuse_code(spec),
                         "d06_required_for_invalid")

    def test_ruling_binding_and_hard_rows(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board",
                   ruling=self.fx.ruling("D09"))
        binder, _raw = producer.produce_candidate(spec)
        self.assertEqual(binder["rows"][8]["ruling"]["decider"],
                         "Peter Archibong")
        spec = self.fx.spec()
        spec["rows"][2]["ruling"] = self.fx.ruling("D03")
        self.assertEqual(self.refuse_code(spec),
                         "ruling_on_hard_or_live_pending_row")
        spec = self.fx.spec()
        bad = self.fx.ruling("D09", exact_text_sha256="0" * 64)
        spec["rows"][8]["ruling"] = bad
        self.assertEqual(self.refuse_code(spec),
                         "ruling_exact_text_hash_mismatch")
        spec = self.fx.spec()
        bad = self.fx.ruling("D09", readback_verified=False)
        spec["rows"][8]["ruling"] = bad
        self.assertEqual(self.refuse_code(spec),
                         "ruling_readback_unverified")
        spec = self.fx.spec()
        bad = self.fx.ruling(
            "D09", related_narrowing_sha256=["1" * 64, "1" * 64])
        spec["rows"][8]["ruling"] = bad
        self.assertEqual(self.refuse_code(spec),
                         "related_narrowing_not_append_only_set")


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.binder, self.raw = producer.produce_candidate(
            self.fx.spec())
        self.roots = {"run_folder": self.fx.run,
                      "repository": self.fx.repo}

    def tearDown(self):
        self.tmp.cleanup()

    def test_recompute_clean_hashes_counts(self):
        verdict = producer.recompute_binder(
            self.raw, self.roots, matrix_source_bytes=MATRIX)
        self.assertTrue(verdict["hashes_match"])
        self.assertTrue(verdict["counts_match"])
        self.assertEqual(verdict["recomputed_binder_sha256"],
                         self.binder["binder_sha256"])
        self.assertFalse(verdict["decision_ready_grants_anything"])

    def test_recompute_tamper_named(self):
        binder = copy.deepcopy(self.binder)
        binder["counts"]["status"]["proven"] = 19
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["counts_match"])
        self.assertIn("counts_mismatch", verdict["failure_codes"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["decision_reason"] = "Tampered reason."
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["hashes_match"])
        self.assertIn("row_record_hash_mismatch",
                      verdict["failure_codes"])
        self.assertIn("binder_hash_mismatch", verdict["failure_codes"])

    def test_attestation_separation_and_windows(self):
        verdict = producer.evaluate_attestations(self.raw)
        self.assertTrue(verdict["attestation_ok"])
        binder = copy.deepcopy(self.binder)
        item = binder["rows"][0]["evidence"][0]
        item["reviewer_role"] = item["producer_role"]
        verdict = producer.evaluate_attestations(
            json.dumps(binder).encode())
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("maker_equals_reviewer", verdict["failure_codes"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["evidence"][0]["captured_at_wat"] = (
            "2026-12-26T01:00:00+01:00")
        verdict = producer.evaluate_attestations(
            json.dumps(binder).encode())
        self.assertIn("capture_after_freeze", verdict["failure_codes"])

    def test_attestation_ruling_record_and_append_only(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        ruling = self.fx.ruling(
            "D09", related_narrowing_sha256=["1" * 64])
        record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(record)
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board", ruling=ruling)
        binder, raw = producer.produce_candidate(spec)
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=record)
        self.assertTrue(verdict["attestation_ok"], verdict)
        self.assertTrue(any("bytes cannot prove" in limit
                            for limit in verdict["limits"]))
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=b"other record\n")
        self.assertIn("ruling_text_not_in_record",
                      verdict["failure_codes"])
        prior = copy.deepcopy(binder)
        prior["rows"][8]["ruling"]["related_narrowing_sha256"] = [
            "1" * 64, "2" * 64]
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=record,
            prior_binder_bytes=json.dumps(prior).encode())
        self.assertIn("related_narrowing_not_append_only_set",
                      verdict["failure_codes"])

    def test_exotic_residue_named_limit_not_widened(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        ruling = self.fx.ruling("D09")
        ruling["exact_text"] += " Fullwidth Ｄ09 and soft­hyphen."
        ruling["exact_text_sha256"] = sha(
            ruling["exact_text"].encode())
        record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(record)
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board", ruling=ruling)
        _binder, raw = producer.produce_candidate(spec)
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=record)
        self.assertTrue(verdict["attestation_ok"], verdict)
        self.assertTrue(any("exotic" in limit
                            for limit in verdict["limits"]))


if __name__ == "__main__":
    unittest.main()
