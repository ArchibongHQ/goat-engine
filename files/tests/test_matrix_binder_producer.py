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
        frozen_content = json.dumps(
            {"status_before": frozen_before},
            sort_keys=True).encode()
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
            "frozen_status_source": {
                "path": "frozen-status.json",
                "sha256": sha(frozen_content),
                "bytes": len(frozen_content),
                "content": frozen_content,
            },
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
        binder, raw, _prov = producer.produce_candidate(self.fx.spec())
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
        binder, _raw, _prov = producer.produce_candidate(spec)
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
        binder, _raw, _prov = producer.produce_candidate(spec)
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
        binder, _raw, _prov = producer.produce_candidate(spec)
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
        self.binder, self.raw, self.prov = producer.produce_candidate(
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
        binder, raw, _prov = producer.produce_candidate(spec)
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
        _binder, raw, _prov = producer.produce_candidate(spec)
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=record)
        self.assertTrue(verdict["attestation_ok"], verdict)
        self.assertTrue(any("exotic" in limit
                            for limit in verdict["limits"]))


class Lane828Tests(unittest.TestCase):
    """Lane 826 low families and frozen map provenance, synthetic."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.binder, self.raw, self.prov = producer.produce_candidate(
            self.fx.spec())
        self.roots = {"run_folder": self.fx.run,
                      "repository": self.fx.repo}

    def tearDown(self):
        self.tmp.cleanup()

    def refuse_code(self, spec):
        with self.assertRaises(producer.ProducerRefusal) as caught:
            producer.produce_candidate(spec)
        return caught.exception.code

    def ruling_binder(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        ruling = self.fx.ruling(
            "D09", related_narrowing_sha256=["1" * 64])
        record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(record)
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board", ruling=ruling)
        binder, raw, _prov = producer.produce_candidate(spec)
        return binder, raw, record

    def test_frozen_map_provenance_recorded_and_wrong_map_refused(self):
        spec = self.fx.spec()
        _binder, _raw, prov = producer.produce_candidate(spec)
        source = spec["frozen_status_source"]
        self.assertEqual(prov["frozen_status_source"], {
            "path": source["path"], "sha256": source["sha256"],
            "bytes": source["bytes"]})
        self.assertEqual(
            prov["frozen_status_before_sha256"],
            sha(validator.canonical_json(spec["frozen_status_before"])))
        self.assertEqual(prov["binder_sha256"],
                         _binder["binder_sha256"])
        self.assertEqual(prov["board_date"], "2026-12-26")
        # Wrong map at the caller: rows follow the wrong map, the
        # frozen source artefact does not, so production refuses.
        spec = self.fx.spec()
        spec["frozen_status_before"]["D01"] = "violated"
        spec["rows"][0]["status_before"] = "violated"
        self.assertEqual(self.refuse_code(spec),
                         "frozen_status_source_mismatch")
        spec = self.fx.spec()
        del spec["frozen_status_source"]
        self.assertEqual(self.refuse_code(spec),
                         "frozen_status_source_mismatch")
        spec = self.fx.spec()
        spec["frozen_status_source"]["sha256"] = "0" * 64
        self.assertEqual(self.refuse_code(spec),
                         "frozen_status_source_mismatch")
        spec = self.fx.spec()
        spec["frozen_status_source"]["content"] = b"not json"
        spec["frozen_status_source"]["sha256"] = sha(b"not json")
        spec["frozen_status_source"]["bytes"] = len(b"not json")
        self.assertEqual(self.refuse_code(spec),
                         "frozen_status_source_mismatch")

    def test_attestation_invalid_times_attester_prior_named(self):
        binder, _raw, record = self.ruling_binder()
        bad = copy.deepcopy(binder)
        bad["frozen_at_wat"] = "not-a-time"
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode(), decision_record_bytes=record)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        bad = copy.deepcopy(binder)
        bad["rows"][8]["ruling"]["recorded_at_wat"] = "not-a-time"
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode(), decision_record_bytes=record)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        for attester in (None, "", "   "):
            bad = copy.deepcopy(binder)
            bad["rows"][5]["ruling"] = {
                "exact_text": "Synthetic D06 shape.",
                "exact_text_sha256": sha(b"Synthetic D06 shape."),
                "recorded_at_wat": "2026-12-25T22:10:00+01:00",
                "readback_verified": True,
                "related_narrowing_sha256": [],
                "d06_ruling": {
                    "scope_matches_gap_class_attested": True,
                    "scope_attested_by_role": attester,
                    "scope_attested_at_wat":
                        "2026-12-25T22:15:00+01:00",
                    "scope_attestation_binding_sha256": "0" * 64,
                    "gap_class": "audit_absence_only",
                    "uncovered_classes": ["agreement_audit_sample"],
                },
            }
            verdict = producer.evaluate_attestations(
                json.dumps(bad).encode())
            self.assertFalse(verdict["attestation_ok"])
            self.assertIn("d06_attester_not_separate",
                          verdict["failure_codes"])
        verdict = producer.evaluate_attestations(
            _raw, decision_record_bytes=record,
            prior_binder_bytes=b"not json")
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("prior_binder_unparseable",
                      verdict["failure_codes"])

    def test_recompute_booleans_never_clean_beside_failures(self):
        raw = self.raw.replace(
            b'"board_date":"2026-12-26"',
            b'"board_date":"2026-12-26","board_date":"2026-12-26"', 1)
        self.assertNotEqual(raw, self.raw)
        verdict = producer.recompute_binder(
            raw, self.roots, matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["hashes_match"])
        self.assertFalse(verdict["counts_match"])
        self.assertIn("duplicate_json_key", verdict["failure_codes"])
        binder = copy.deepcopy(self.binder)
        for row in binder["rows"][1:]:
            row["status_after"] = "violated"
        binder["counts"]["status"] = {
            "violated": 19, "unproven": 0, "proven_narrow": 0,
            "proven": True}
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["counts_match"])
        binder = copy.deepcopy(self.binder)
        binder["artefact_inventory_sha256"] = "0" * 64
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots)
        self.assertFalse(verdict["hashes_match"])
        self.assertIn("inventory_hash_mismatch",
                      verdict["failure_codes"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][1]["evidence"][0]["artefact_path"] = (
            binder["rows"][0]["evidence"][0]["artefact_path"])
        binder["rows"][1]["evidence"][0]["artefact_sha256"] = "f" * 64
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots)
        self.assertFalse(verdict["hashes_match"])
        self.assertIn("inventory_entry_conflict",
                      verdict["failure_codes"])

    def test_producer_malformed_shapes_refuse_by_name(self):
        cases = []
        spec = self.fx.spec(); spec["head"] = []
        cases.append((spec, "field_type_invalid"))
        spec = self.fx.spec(); spec["matrix_source"] = []
        cases.append((spec, "field_type_invalid"))
        spec = self.fx.spec()
        spec["rows"][0]["directive_source"] = []
        cases.append((spec, "field_type_invalid"))
        spec = self.fx.spec(); spec["rows"][0]["evidence"] = 5
        cases.append((spec, "field_type_invalid"))
        spec = self.fx.spec()
        spec["rows"][8]["ruling"] = self.fx.ruling(
            "D09", related_narrowing_sha256=[[]])
        cases.append((spec, "related_narrowing_not_append_only_set"))
        spec = self.fx.spec()
        spec["rows"][8]["ruling"] = self.fx.ruling(
            "D09", exact_text="Synthetic \ud800 D09 2026-12-26")
        cases.append((spec, "field_type_invalid"))
        spec = self.fx.spec()
        spec["rows"][0]["directive_source"] = {
            "registry_ref": "syn828",
            "verbatim_status": "exact",
            "verbatim_text": "Words \ud800 here.",
            "verbatim_text_sha256": "0" * 64,
        }
        cases.append((spec, "field_type_invalid"))
        spec = self.fx.spec()
        spec["head"]["merged_commit"] = []
        cases.append((spec, "field_type_invalid"))
        for spec, code in cases:
            self.assertEqual(self.refuse_code(spec), code)

    def test_evaluator_malformed_shapes_named_no_traceback(self):
        binder = copy.deepcopy(self.binder)
        binder["counts"] = []
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["counts_match"])
        self.assertFalse(verdict["hashes_match"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["evidence"] = 5
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["hashes_match"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["evidence"][0]["artefact_path"] = []
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["hashes_match"])
        binder = copy.deepcopy(self.binder)
        binder["matrix_source"]["path"] = []
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["hashes_match"])
        ruling_binder, _raw, record = self.ruling_binder()
        bad = copy.deepcopy(ruling_binder)
        bad["rows"][8]["ruling"]["related_narrowing_sha256"] = [[]]
        raw = json.dumps(bad).encode()
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=record)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("related_narrowing_not_append_only_set",
                      verdict["failure_codes"])
        verdict = producer.recompute_binder(
            raw, self.roots, matrix_source_bytes=MATRIX,
            decision_record_bytes=record)
        self.assertFalse(verdict["decision_ready"])
        bad = copy.deepcopy(ruling_binder)
        bad["rows"][8]["ruling"]["record_path"] = []
        verdict = producer.recompute_binder(
            json.dumps(bad).encode(), self.roots,
            matrix_source_bytes=MATRIX, decision_record_bytes=record)
        self.assertFalse(verdict["decision_ready"])
        bad = copy.deepcopy(self.binder)
        bad["rows"][0]["evidence"][0]["producer_role"] = []
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode())
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        deep = b"[" * 5000 + b"]" * 5000
        verdict = producer.recompute_binder(deep, self.roots)
        self.assertFalse(verdict["hashes_match"])
        self.assertIn("invalid_json", verdict["failure_codes"])
        verdict = producer.evaluate_attestations(deep)
        self.assertFalse(verdict["attestation_ok"])
        surrogate = json.dumps(
            {"rows": [{"ruling": {"exact_text": "\ud800"}}]}).encode()
        verdict = producer.evaluate_attestations(surrogate)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("invalid_json", verdict["failure_codes"])


class Lane842Tests(unittest.TestCase):
    """Lane 837 residual lows: unhashable shapes, attestation."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.binder, self.raw, self.prov = producer.produce_candidate(
            self.fx.spec())
        self.roots = {"run_folder": self.fx.run,
                      "repository": self.fx.repo}

    def tearDown(self):
        self.tmp.cleanup()

    def ruling_binder(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        ruling = self.fx.ruling(
            "D09", related_narrowing_sha256=["1" * 64])
        record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(record)
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board", ruling=ruling)
        binder, raw, _prov = producer.produce_candidate(spec)
        return binder, raw, record

    def test_recompute_unhashable_row_fields_named(self):
        for field, value in (("status_after", ["proven"]),
                             ("ship_disposition", {"x": 1})):
            binder = copy.deepcopy(self.binder)
            binder["rows"][0][field] = value
            verdict = producer.recompute_binder(
                json.dumps(binder).encode(), self.roots,
                matrix_source_bytes=MATRIX)
            self.assertFalse(verdict["counts_match"], field)
            self.assertFalse(verdict["decision_ready"], field)
            self.assertFalse(
                verdict["decision_ready_grants_anything"], field)
            self.assertIn("field_type_invalid",
                          verdict["failure_codes"], field)

    def test_validator_roots_values_named_no_traceback(self):
        verdict = producer.recompute_binder(
            self.raw,
            {"run_folder": 123, "repository": self.fx.repo},
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["evidence"][0]["artefact_path"] = (
            "missing.json")
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(),
            {"run_folder": self.fx.run, "repository": 123},
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        verdict = validator.validate_binder(self.raw, ["run_folder"])
        self.assertFalse(verdict["decision_ready"])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["evidence"][0]["extractor_id"] = "syn842"
        verdict = validator.validate_binder(
            json.dumps(binder).encode(), self.roots, extractors=[])
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("extractor_unsupported",
                      [f["code"] for f in verdict["failures"]])
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["row_id"] = ["D01"]
        binder["rows"][0]["evidence"][0]["artefact_path"] = []
        verdict = producer.recompute_binder(
            json.dumps(binder).encode(), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        for kwargs in ({"matrix_source_bytes": "not-bytes"},
                       {"decision_record_bytes": "not-bytes"},
                       {"prior_binder_bytes": "not-bytes"}):
            verdict = validator.validate_binder(
                self.raw, self.roots, **kwargs)
            self.assertFalse(verdict["decision_ready"], kwargs)
            self.assertIn("field_type_invalid",
                          [f["code"] for f in verdict["failures"]],
                          kwargs)
        verdict = validator.validate_binder("not-bytes", self.roots)
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid",
                      [f["code"] for f in verdict["failures"]])

    def test_attestation_prior_rows_shape_never_empties(self):
        binder, raw, record = self.ruling_binder()
        prior = copy.deepcopy(binder)
        first = copy.deepcopy(prior["rows"][8])
        first["ruling"]["related_narrowing_sha256"] = [
            "1" * 64, "2" * 64]
        second = copy.deepcopy(prior["rows"][8])
        second["ruling"]["related_narrowing_sha256"] = []
        prior["rows"] = [first, second]
        verdict = producer.evaluate_attestations(
            raw, decision_record_bytes=record,
            prior_binder_bytes=json.dumps(prior).encode())
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("prior_binder_unparseable",
                      verdict["failure_codes"])
        for rows in ([["not-a-record"]],
                     [{"row_id": ["D09"], "ruling": None}],
                     [{"row_id": "D09", "ruling": "not-a-record"}],
                     [{"ruling": None}]):
            prior = copy.deepcopy(binder)
            prior["rows"] = rows
            verdict = producer.evaluate_attestations(
                raw, decision_record_bytes=record,
                prior_binder_bytes=json.dumps(prior).encode())
            self.assertFalse(verdict["attestation_ok"], rows)
            self.assertIn("prior_binder_unparseable",
                          verdict["failure_codes"], rows)

    def test_attestation_roles_text_d06_shapes_named(self):
        for field in ("producer_role", "reviewer_role"):
            binder = copy.deepcopy(self.binder)
            item = binder["rows"][0]["evidence"][0]
            item[field] = ["role"]
            item["reviewer_attested"] = False
            verdict = producer.evaluate_attestations(
                json.dumps(binder).encode())
            self.assertFalse(verdict["attestation_ok"], field)
            self.assertIn("field_type_invalid",
                          verdict["failure_codes"], field)
        binder, _raw, record = self.ruling_binder()
        bad = copy.deepcopy(binder)
        ruling = bad["rows"][8]["ruling"]
        ruling["exact_text"] = ""
        ruling["exact_text_sha256"] = sha(b"")
        ruling["record_file_sha256"] = sha(record)
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode(), decision_record_bytes=record)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        for d06 in ("not-a-record", None,
                    {"scope_matches_gap_class_attested": False,
                     "scope_attested_by_role": ""}):
            bad = copy.deepcopy(binder)
            bad["rows"][5]["ruling"] = {
                "exact_text": "Synthetic D06 shape.",
                "exact_text_sha256": sha(b"Synthetic D06 shape."),
                "recorded_at_wat": "2026-12-25T22:10:00+01:00",
                "readback_verified": True,
                "related_narrowing_sha256": [],
                "d06_ruling": d06,
            }
            verdict = producer.evaluate_attestations(
                json.dumps(bad).encode())
            self.assertFalse(verdict["attestation_ok"], d06)
            self.assertTrue(
                {"field_type_invalid",
                 "d06_ruling_scope_unattested"}
                & set(verdict["failure_codes"]), d06)
        bad = copy.deepcopy(binder)
        bad["rows"][8]["ruling"]["d06_ruling"] = {
            "scope_matches_gap_class_attested": True}
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode(), decision_record_bytes=record)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])

    def test_frozen_source_exact_bytes_shape_narrowed(self):
        def refuse(spec):
            with self.assertRaises(
                    producer.ProducerRefusal) as caught:
                producer.produce_candidate(spec)
            return caught.exception.code
        spec = self.fx.spec()
        content = spec["frozen_status_source"]["content"]
        spec["frozen_status_source"]["content"] = content.decode()
        self.assertEqual(refuse(spec),
                         "frozen_status_source_mismatch")
        spec = self.fx.spec()
        spec["frozen_status_source"]["extra"] = True
        self.assertEqual(refuse(spec),
                         "frozen_status_source_mismatch")
        spec = self.fx.spec()
        spec["frozen_status_source"]["path"] = "./frozen-status.json"
        self.assertEqual(refuse(spec),
                         "frozen_status_source_mismatch")

class Lane856Tests(unittest.TestCase):
    """Lane 850 residual lows: roots entry, rename, invisible."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.binder, self.raw, self.prov = producer.produce_candidate(
            self.fx.spec())
        self.roots = {"run_folder": self.fx.run,
                      "repository": self.fx.repo}

    def tearDown(self):
        self.tmp.cleanup()

    def ruling_binder(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        ruling = self.fx.ruling(
            "D09", related_narrowing_sha256=["1" * 64])
        record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(record)
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board", ruling=ruling)
        binder, raw, _prov = producer.produce_candidate(spec)
        return binder, raw, record

    def test_roots_validated_at_entry_artefacts_present(self):
        # Every artefact resolves in run_folder; the malformed
        # other root and the unknown root must still be named.
        for roots, field in (
                ({"run_folder": self.fx.run, "repository": 123},
                 "roots/repository"),
                ({"run_folder": self.fx.run,
                  "repository": self.fx.repo, "extra_root": 123},
                 "roots"),
                ({"run_folder": self.fx.run,
                  "repository": self.fx.repo,
                  "extra_root": self.fx.repo}, "roots"),
                ({"run_folder": self.fx.run}, "roots/repository"),
                ({"run_folder": "", "repository": self.fx.repo},
                 "roots/run_folder"),
                ({"run_folder": self.fx.run, "repository": "  "},
                 "roots/repository"),
                ({1: self.fx.run, "run_folder": self.fx.run,
                  "repository": self.fx.repo}, "roots")):
            verdict = validator.validate_binder(
                self.raw, roots, matrix_source_bytes=MATRIX)
            self.assertFalse(verdict["decision_ready"], roots)
            self.assertIn(
                ("field_type_invalid", field),
                [(f["code"], f["field_path"])
                 for f in verdict["failures"]], roots)
        verdict = producer.recompute_binder(
            self.raw,
            {"run_folder": self.fx.run, "repository": 123},
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])

    def test_prior_row_identity_exact_never_renamed(self):
        binder, raw, record = self.ruling_binder()
        for renamed in ("D09 ", "D99", "d09", "\u200bD09"):
            prior = copy.deepcopy(binder)
            prior["rows"][8]["row_id"] = renamed
            prior["rows"][8]["ruling"][
                "related_narrowing_sha256"] = ["1" * 64, "2" * 64]
            verdict = producer.evaluate_attestations(
                raw, decision_record_bytes=record,
                prior_binder_bytes=json.dumps(prior).encode())
            self.assertFalse(verdict["attestation_ok"], renamed)
            self.assertIn("prior_binder_unparseable",
                          verdict["failure_codes"], renamed)
        # Current side rename empties append-only the same way.
        bad = copy.deepcopy(binder)
        bad["rows"][8]["row_id"] = "D99"
        prior = copy.deepcopy(binder)
        prior["rows"][8]["ruling"][
            "related_narrowing_sha256"] = ["1" * 64, "2" * 64]
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode(), decision_record_bytes=record,
            prior_binder_bytes=json.dumps(prior).encode())
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])

    def test_invisible_only_text_and_roles_refuse_visible_floor(self):
        binder, _raw, record = self.ruling_binder()
        for text in ("\u200b", "\u0301", "\u2060\ufeff",
                     "\u2800", "\u3164"):
            bad = copy.deepcopy(binder)
            ruling = bad["rows"][8]["ruling"]
            ruling["exact_text"] = text
            ruling["exact_text_sha256"] = sha(text.encode())
            inv_record = text.encode()
            ruling["record_file_sha256"] = sha(inv_record)
            verdict = producer.evaluate_attestations(
                json.dumps(bad).encode(),
                decision_record_bytes=inv_record)
            self.assertFalse(verdict["attestation_ok"], repr(text))
            self.assertIn("field_type_invalid",
                          verdict["failure_codes"], repr(text))
            verdict = validator.validate_binder(
                json.dumps(bad).encode(), self.roots,
                matrix_source_bytes=MATRIX,
                decision_record_bytes=inv_record)
            self.assertIn(
                ("field_type_invalid",
                 "rows/D09/ruling/exact_text"),
                [(f["code"], f["field_path"])
                 for f in verdict["failures"]], repr(text))
        for mutate in (
                lambda b: b["rows"][0]["evidence"][0].update(
                    producer_role="\u200b"),
                lambda b: b.update(created_by_role="\u0301"),
                lambda b: b["rows"][8]["ruling"].update(
                    scope="\u200b"),
                lambda b: b["rows"][8]["ruling"].update(
                    decider="\u200b")):
            bad = copy.deepcopy(binder)
            mutate(bad)
            verdict = producer.evaluate_attestations(
                json.dumps(bad).encode(),
                decision_record_bytes=record)
            # Scope is validator and producer ground; attestation
            # role and creator shapes must name here, scope is
            # asserted through the validator below.
            self.assertFalse(verdict["attestation_ok"])
        bad = copy.deepcopy(binder)
        bad["rows"][8]["ruling"]["scope"] = "\u200b"
        verdict = validator.validate_binder(
            json.dumps(bad).encode(), self.roots,
            matrix_source_bytes=MATRIX,
            decision_record_bytes=record)
        self.assertIn("field_type_invalid",
                      [f["code"] for f in verdict["failures"]])
        # Visible words carrying invisible or combining marks
        # inside visible text still pass attestation clean.
        good = copy.deepcopy(binder)
        ruling = good["rows"][8]["ruling"]
        ruling["exact_text"] = ruling["exact_text"].replace(
            "Synthetic", "Syn\u200bthetic cafe\u0301", 1)
        ruling["exact_text_sha256"] = sha(
            ruling["exact_text"].encode())
        good_record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(good_record)
        verdict = producer.evaluate_attestations(
            json.dumps(good).encode(),
            decision_record_bytes=good_record)
        self.assertTrue(verdict["attestation_ok"], verdict)

    def test_exact_bytes_and_canonical_provenance_path(self):
        verdict = validator.validate_binder(
            bytearray(self.raw), self.roots,
            matrix_source_bytes=MATRIX)
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid",
                      [f["code"] for f in verdict["failures"]])
        verdict = validator.validate_binder(
            self.raw, self.roots,
            matrix_source_bytes=bytearray(MATRIX))
        self.assertFalse(verdict["decision_ready"])
        self.assertIn("field_type_invalid",
                      [f["code"] for f in verdict["failures"]])
        verdict = producer.evaluate_attestations(bytearray(self.raw))
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("invalid_json", verdict["failure_codes"])

        def refuse(spec):
            with self.assertRaises(
                    producer.ProducerRefusal) as caught:
                producer.produce_candidate(spec)
            return caught.exception.code

        spec = self.fx.spec()
        spec["frozen_status_source"]["content"] = bytearray(
            spec["frozen_status_source"]["content"])
        self.assertEqual(refuse(spec),
                         "frozen_status_source_mismatch")
        for path in ("a//frozen-status.json",
                     "frozen-status.json/",
                     ".frozen-status.json",
                     ".hidden/frozen-status.json",
                     "a\\.\\frozen-status.json",
                     " frozen-status.json",
                     "frozen-status.json "):
            spec = self.fx.spec()
            spec["frozen_status_source"]["path"] = path
            self.assertEqual(
                refuse(spec), "frozen_status_source_mismatch", path)


class Lane873Tests(unittest.TestCase):
    """Lane 866 residual lows: Cn floor, provenance segments."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        self.binder, self.raw, self.prov = producer.produce_candidate(
            self.fx.spec())
        self.roots = {"run_folder": self.fx.run,
                      "repository": self.fx.repo}

    def tearDown(self):
        self.tmp.cleanup()

    def ruling_binder(self):
        spec = self.fx.spec()
        row = spec["rows"][8]
        ruling = self.fx.ruling(
            "D09", related_narrowing_sha256=["1" * 64])
        record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(record)
        row.update(status_after="violated", remainder="Synthetic gap.",
                   ship_disposition="ruled_for_board", ruling=ruling)
        binder, raw, _prov = producer.produce_candidate(spec)
        return binder, raw, record

    def test_unassigned_codepoints_carry_no_visible_content(self):
        binder, _raw, record = self.ruling_binder()
        for text in ("\u2065", "\u0378"):
            bad = copy.deepcopy(binder)
            ruling = bad["rows"][8]["ruling"]
            ruling["exact_text"] = text
            ruling["exact_text_sha256"] = sha(text.encode())
            inv_record = text.encode()
            ruling["record_file_sha256"] = sha(inv_record)
            verdict = producer.evaluate_attestations(
                json.dumps(bad).encode(),
                decision_record_bytes=inv_record)
            self.assertFalse(verdict["attestation_ok"], repr(text))
            self.assertIn("field_type_invalid",
                          verdict["failure_codes"], repr(text))
            verdict = validator.validate_binder(
                json.dumps(bad).encode(), self.roots,
                matrix_source_bytes=MATRIX,
                decision_record_bytes=inv_record)
            self.assertIn(
                ("field_type_invalid",
                 "rows/D09/ruling/exact_text"),
                [(f["code"], f["field_path"])
                 for f in verdict["failures"]], repr(text))
        # Creator role of one unassigned codepoint, both modules.
        bad = copy.deepcopy(binder)
        bad["created_by_role"] = "\u2065"
        verdict = producer.evaluate_attestations(
            json.dumps(bad).encode(), decision_record_bytes=record)
        self.assertFalse(verdict["attestation_ok"])
        self.assertIn("field_type_invalid", verdict["failure_codes"])
        verdict = validator.validate_binder(
            json.dumps(bad).encode(), self.roots,
            matrix_source_bytes=MATRIX,
            decision_record_bytes=record)
        self.assertIn(
            ("field_type_invalid", "created_by_role"),
            [(f["code"], f["field_path"])
             for f in verdict["failures"]])
        # Visible words carrying an unassigned codepoint inside
        # visible text still pass: the floor needs one visible
        # character, not a clean string.
        good = copy.deepcopy(binder)
        ruling = good["rows"][8]["ruling"]
        ruling["exact_text"] = ruling["exact_text"].replace(
            "Synthetic", "Syn\u2065thetic", 1)
        ruling["exact_text_sha256"] = sha(
            ruling["exact_text"].encode())
        good_record = (ruling["exact_text"] + "\n").encode()
        ruling["record_file_sha256"] = sha(good_record)
        verdict = producer.evaluate_attestations(
            json.dumps(good).encode(),
            decision_record_bytes=good_record)
        self.assertTrue(verdict["attestation_ok"], verdict)
        # Private-use stays the named font-dependent limit: it can
        # carry a real glyph by private agreement, not folded.
        self.assertTrue(validator._visible_content("\ue000"))

    def test_provenance_every_segment_visible_name(self):
        def refuse(spec):
            with self.assertRaises(
                    producer.ProducerRefusal) as caught:
                producer.produce_candidate(spec)
            return caught.exception.code

        for segment in ("\u0301", "\u2800", "\u3164", "\ufe0f",
                        "\u2065", " ", "\u00a0"):
            path = "a/%s/frozen-status.json" % segment
            spec = self.fx.spec()
            spec["frozen_status_source"]["path"] = path
            self.assertEqual(
                refuse(spec), "frozen_status_source_mismatch",
                repr(path))
        # Nested canonical control still passes and records the
        # path verbatim; segment space spelling is a real filename.
        for path in ("a/b/frozen-status.json",
                     "a/ b /frozen-status.json"):
            spec = self.fx.spec()
            spec["frozen_status_source"]["path"] = path
            _binder, _raw, prov = producer.produce_candidate(spec)
            self.assertEqual(
                prov["frozen_status_source"]["path"], path)


if __name__ == "__main__":
    unittest.main()
