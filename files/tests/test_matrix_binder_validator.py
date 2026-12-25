"""Synthetic fixture tests for the matrix binder version 3 validator.

Lane 714. The baseline binder is synthetic only: sixteen rows proven,
D17 and D19 proven narrow rechecked, D06 unproven beside a synthetic
audit ruling shape, D18 unproven live pending. No real binder, no
real Peter ruling, and no board claim is judged here. The ruling text
is a synthetic shape used to prove field checks only.
"""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matrix_binder_validator as validator

HEAD = "a" * 40
TREE = "b" * 40
GEN = "syn714-generation"
FROZEN = "2026-12-25T21:30:00+01:00"
CAPTURED = "2026-12-25T21:00:00+01:00"
CLEAR_PATH = {
    "D01": "split", "D02": "split", "D03": "held", "D04": "split",
    "D05": "held", "D06": "split", "D07": "live", "D08": "held",
    "D09": "controls", "D10": "held", "D11": "live", "D12": "controls",
    "D13": "held", "D14": "controls", "D15": "live", "D16": "split",
    "D17": "proven_narrow", "D18": "live", "D19": "proven_narrow",
    "D20": "split",
}
# D09 and D14 cannot close in full under the lane 520 row policy, so
# the synthetic baseline cannot honestly prove them. The baseline
# therefore carries them ruled, and counts differ from lane 535 by
# that named policy. See the packet.
DERIVED_STATUS = {}
DERIVED_DISPOSITION = {}
for _n in range(1, 21):
    _r = "D%02d" % _n
    DERIVED_STATUS[_r] = "proven"
    DERIVED_DISPOSITION[_r] = "proven"
DERIVED_STATUS.update({
    "D06": "unproven", "D09": "violated", "D14": "violated",
    "D17": "proven_narrow", "D18": "unproven", "D19": "proven_narrow",
})
DERIVED_DISPOSITION.update({
    "D06": "ruled_for_board", "D09": "ruled_for_board",
    "D14": "ruled_for_board", "D17": "proven_narrow_rechecked",
    "D18": "live_proof_pending_after_lift",
    "D19": "proven_narrow_rechecked",
})
D06_ITEMS = [
    ("D06-E01", "recheck", "status_move"),
    ("D06-E02", "held", "status_move"),
    ("D06-E03", "held", "status_move"),
    ("D06-E04", "live", "status_move"),
    ("D06-E05", "live", "proven_narrow"),
    ("D06-E06", "live", "proven_narrow"),
    ("D06-E07", "live", "proven_narrow"),
    ("D06-E08", "recheck", "proven_narrow"),
    ("D06-E09", "recheck", "proven_narrow"),
    ("D06-E10", "live", "status_move"),
    ("D06-E11", "live", "proven_narrow"),
    ("D06-E12", "recheck", "status_move"),
]


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def ruling_text(row_id):
    return (
        "Synthetic shape only. I, Peter Archibong, rule row %s for the "
        "2026-12-26 board, scope 2026-12-26 board only, expiry "
        "first_generation_with_audit_due_row "
        "or 2026-12-29T23:59:00+01:00, gap named in the binder."
        % row_id
    )


class Builder:
    def __init__(self, root):
        self.run = Path(root) / "run"
        self.repo = Path(root) / "repo"
        self.run.mkdir(parents=True)
        self.repo.mkdir(parents=True)
        self.matrix = b'{"synthetic": true}\n'
        (self.run / "matrix.json").write_bytes(self.matrix)
        self.record_lines = []

    def artefact(self, name, value):
        data = json.dumps({"value": value}).encode()
        (self.run / name).write_bytes(data)
        return data

    def evidence(self, row_id, evidence_id, kind, value=True,
                 required=True, required_for=None, result=None):
        name = "%s.json" % evidence_id.lower()
        data = self.artefact(name, value)
        if result is None:
            result = "pass" if value is True else "fail"
        return {
            "evidence_id": evidence_id,
            "source_kind": kind,
            "required": required,
            "required_for": required_for,
            "artefact_root": "run_folder",
            "artefact_path": name,
            "artefact_sha256": sha_bytes(data),
            "artefact_bytes": len(data),
            "generation_id": GEN,
            "head_commit": HEAD,
            "field_path": "/value",
            "extractor_id": None,
            "observed_value": value,
            "observed_value_sha256": None,
            "expected_rule": "Synthetic field equals true.",
            "expected_value": True,
            "expected_value_sha256": None,
            "result": result,
            "reviewer_attested": True,
            "captured_at_wat": CAPTURED,
            "producer_role": "Evidence Producer Role",
            "reviewer_role": "Evidence Reviewer Role",
            "canonicalisation": None,
        }

    def ruling(self, row_id, d06=False):
        text = ruling_text(row_id)
        self.record_lines.append(text)
        ruling = {
            "row_id": row_id,
            "exact_text": text,
            "exact_text_sha256": sha_bytes(text.encode()),
            "recorded_at_wat": "2026-12-25T21:10:00+01:00",
            "decider": "Peter Archibong",
            "scope": "2026-12-26 board only",
            "expiry_wat": "2026-12-29T23:59:00+01:00",
            "expiry_event": "first board after 2026-12-26",
            "gap_named": "Synthetic gap for row %s." % row_id,
            "record_path": "decision-record.txt",
            "record_file_sha256": "0" * 64,
            "readback_verified": True,
            "related_narrowing_sha256": [],
            "pre_ruling_freeze": None,
            "adopted_narrowing": None,
            "d06_ruling": None,
        }
        if d06:
            ruling["expiry_wat"] = None
            ruling["expiry_event"] = "first_generation_with_audit_due_row"
            ruling["gap_named"] = (
                "Audit absence only. Peter named the event only."
            )
            binding = {
                "exact_text_sha256": ruling["exact_text_sha256"],
                "gap_class": "audit_absence_only",
                "uncovered_classes": ["agreement_audit_sample"],
                "standard_applied": "option_c_present_class",
                "standard_set_aside": None,
            }
            ruling["d06_ruling"] = {
                "gap_class": "audit_absence_only",
                "uncovered_classes": ["agreement_audit_sample"],
                "downside": validator.AUDIT_DOWNSIDE,
                "downside_by_class": None,
                "what_ruling_does_not_do": (
                    "This ruling does not prove a model ran, does not "
                    "make degraded fallback judge approval, does not "
                    "buy or prove Kimi, does not lift the halt, waives "
                    "no other row, and grants no launch claim."
                ),
                "proof_owed_after_expiry": (
                    "An audit-due row model-deciding in a judged "
                    "generation with seed provenance, owned by the "
                    "Issue 3 owner role and checked by a reviewer who "
                    "did not write the proof record."
                ),
                "scope_matches_gap_class_attested": True,
                "scope_attested_by_role": "Ruling Attester Role",
                "scope_attested_at_wat": "2026-12-25T21:15:00+01:00",
                "scope_attestation_binding_sha256": sha_bytes(
                    validator.canonical_json(binding)
                ),
            }
        return ruling

    def row(self, row_id):
        status = DERIVED_STATUS[row_id]
        disposition = DERIVED_DISPOSITION[row_id]
        if row_id == "D06":
            evidence = [
                self.evidence(
                    row_id, eid, kind,
                    value=(eid != "D06-E11"),
                    required_for=req_for,
                )
                for eid, kind, req_for in D06_ITEMS
            ]
            ruling = self.ruling(row_id, d06=True)
            remainder = (
                "D06-E11 audit live coverage still owed: an audit-due "
                "row model-deciding in a judged generation."
            )
            extension = {
                "display_mark": "ruled",
                "standard_applied": "option_c_present_class",
                "standard_set_aside": None,
                "overall_words": (
                    "D06 ruled, evidence status unproven. Peter ruling "
                    "recorded 2026-12-25T21:10:00+01:00, scope "
                    "2026-12-26 board only, uncovered classes "
                    "agreement_audit_sample, expiry "
                    "first_generation_with_audit_due_row. Coverage "
                    "line: present agreement_audit_sample (1), "
                    "covered none (0), uncovered "
                    "agreement_audit_sample (1). "
                    + validator.AUDIT_LINE_DENOMINATOR_ZERO
                    + " Downside accepted: " + validator.AUDIT_DOWNSIDE
                    + " This ruling does not prove a model ran, does "
                    "not make degraded fallback judge approval, does "
                    "not buy or prove Kimi, and does not lift the "
                    "halt. Proof owed after expiry: An audit-due row "
                    "model-deciding in a judged generation with seed "
                    "provenance, owned by the Issue 3 owner role and "
                    "checked by a reviewer who did not write the "
                    "proof record. "
                    + validator.B3_NOTE
                ),
            }
        elif row_id in ("D09", "D14"):
            evidence = [self.evidence(row_id, row_id + "-E01", "held",
                                      value=False)]
            ruling = self.ruling(row_id)
            remainder = "Synthetic controls proof still owed for %s." % row_id
            extension = None
            if row_id == "D14":
                ruling["pre_ruling_freeze"] = {
                    "binder_sha256": "1" * 64,
                    "row_record_sha256": "2" * 64,
                    "remainder_sha256": sha_bytes(remainder.encode()),
                }
        elif row_id == "D18":
            evidence = [self.evidence(row_id, "D18-E01", "live",
                                      value=False)]
            ruling = None
            remainder = "Delivery receipts land after send on the board."
            extension = None
        elif row_id in ("D17", "D19"):
            evidence = [self.evidence(row_id, row_id + "-E01", "recheck")]
            ruling = None
            remainder = None
            extension = None
        else:
            kind = "held" if CLEAR_PATH[row_id] == "held" else "live"
            evidence = [self.evidence(row_id, row_id + "-E01", kind)]
            ruling = None
            remainder = None
            extension = None
        before = "proven_narrow" if row_id in ("D17", "D19") else (
            "violated" if status == "violated" or row_id == "D06"
            else "unproven"
        )
        return {
            "row_id": row_id,
            "label_only": "Synthetic label %s" % row_id,
            "label_is_directive": False,
            "directive_source": {
                "registry_ref": "syn714-registry-%s" % row_id,
                "verbatim_status": "unknown",
                "verbatim_text_sha256": None,
            },
            "status_before": before,
            "status_after": status,
            "clear_path": CLEAR_PATH[row_id],
            "evidence": evidence,
            "remainder": remainder,
            "ruling": ruling,
            "ship_disposition": disposition,
            "decision_reason": "Synthetic reason for %s." % row_id,
            "d06_extension": extension,
            "row_record_sha256": "0" * 64,
        }

    def binder(self):
        rows = [self.row("D%02d" % n) for n in range(1, 21)]
        record = ("\n".join(self.record_lines) + "\n").encode()
        (self.run / "decision-record.txt").write_bytes(record)
        self.record = record
        for row in rows:
            if row["ruling"] is not None:
                row["ruling"]["record_file_sha256"] = sha_bytes(record)
        status_counts = {k: 0 for k in
                         ("violated", "unproven", "proven_narrow", "proven")}
        disp_counts = {k: 0 for k in (
            "proven", "proven_narrow_rechecked", "ruled_for_board",
            "live_proof_pending_after_lift", "blocking")}
        for row in rows:
            status_counts[DERIVED_STATUS[row["row_id"]]] += 1
            disp_counts[DERIVED_DISPOSITION[row["row_id"]]] += 1
        binder = {
            "schema_version": "matrix-held-evidence-binder-3",
            "board_date": "2026-12-26",
            "generation_id": GEN,
            "generation_kind": "live",
            "frozen_at_wat": FROZEN,
            "matrix_source": {
                "path": "matrix.json",
                "sha256": sha_bytes(self.matrix),
            },
            "head": {
                "merged_commit": HEAD,
                "tree_sha": TREE,
                "origin_commit": HEAD,
                "origin_readback_at_wat": "2026-12-25T21:20:00+01:00",
                "live_sync_proof_sha256": "3" * 64,
                "exact_suite_record_sha256": "4" * 64,
            },
            "artefact_inventory_sha256": "0" * 64,
            "counts": {"status": status_counts,
                       "disposition": disp_counts},
            "rows": rows,
            "supersedes_binder_sha256": None,
            "created_by_role": "Binder Creator Role",
            "reviewer_role": "Binder Reviewer Role",
            "binder_sha256": "0" * 64,
        }
        # D14 pre-ruling freeze chain: prior binder with D14 unruled.
        prior = copy.deepcopy(binder)
        for row in prior["rows"]:
            if row["row_id"] == "D14":
                row["ruling"] = None
                row["ship_disposition"] = "blocking"
        prior["counts"]["disposition"].update(ruled_for_board=2,
                                              blocking=1)
        self.rehash(prior)
        self.prior_bytes = json.dumps(prior).encode()
        prior_d14 = next(r for r in prior["rows"]
                         if r["row_id"] == "D14")
        binder["supersedes_binder_sha256"] = prior["binder_sha256"]
        d14 = next(r for r in rows if r["row_id"] == "D14")
        d14["ruling"]["pre_ruling_freeze"] = {
            "binder_sha256": prior["binder_sha256"],
            "row_record_sha256": prior_d14["row_record_sha256"],
            "remainder_sha256": sha_bytes(
                prior_d14["remainder"].encode()),
        }
        d14["ruling"]["exact_text"] += (
            " Pre-ruling row hash %s."
            % prior_d14["row_record_sha256"])
        d14["ruling"]["exact_text_sha256"] = sha_bytes(
            d14["ruling"]["exact_text"].encode())
        self.record_lines = [
            d14["ruling"]["exact_text"] if "row D14" in line else line
            for line in self.record_lines
        ]
        record = ("\n".join(self.record_lines) + "\n").encode()
        (self.run / "decision-record.txt").write_bytes(record)
        self.record = record
        for row in rows:
            if row["ruling"] is not None:
                row["ruling"]["record_file_sha256"] = sha_bytes(record)
        self.rehash(binder)
        return binder

    def rehash(self, binder):
        entries = {}
        for row in binder["rows"]:
            for item in row["evidence"]:
                key = (item["artefact_root"], item["artefact_path"])
                entries[key] = {
                    "artefact_root": item["artefact_root"],
                    "artefact_path": item["artefact_path"],
                    "artefact_bytes": item["artefact_bytes"],
                    "artefact_sha256": item["artefact_sha256"],
                }
        entries[("run_folder", binder["matrix_source"]["path"])] = {
            "artefact_root": "run_folder",
            "artefact_path": binder["matrix_source"]["path"],
            "artefact_bytes": len(self.matrix),
            "artefact_sha256": binder["matrix_source"]["sha256"],
        }
        inventory = [entries[k] for k in sorted(entries)]
        binder["artefact_inventory_sha256"] = sha_bytes(
            validator.canonical_json(inventory)
        )
        for row in binder["rows"]:
            body = {k: v for k, v in row.items()
                    if k != "row_record_sha256"}
            row["row_record_sha256"] = sha_bytes(
                validator.canonical_json(body)
            )
        body = {k: v for k, v in binder.items() if k != "binder_sha256"}
        binder["binder_sha256"] = sha_bytes(
            validator.canonical_json(body)
        )
        return binder

    def validate(self, binder, prior=None):
        return validator.validate_binder(
            json.dumps(binder).encode(),
            {"run_folder": self.run, "repository": self.repo},
            matrix_source_bytes=self.matrix,
            decision_record_bytes=self.record,
            prior_binder_bytes=prior if prior is not None else self.prior_bytes,
            expected_board_date="2026-12-26",
            mode="decision",
        )


def codes(verdict):
    return sorted({f["code"] for f in verdict["failures"]})


class CanonicalTests(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(validator.canonical_json({"b": 1, "a": 2}),
                         b'{"a":2,"b":1}')
        self.assertEqual(validator.canonical_json([3.4674696]),
                         b"[3.4674696]")
        self.assertEqual(validator.canonical_json([-0.0]), b"[0]")
        self.assertEqual(validator.canonical_json([1e21]), b"[1e21]")
        self.assertEqual(validator.canonical_json([0.00001]),
                         b"[0.00001]")
        self.assertEqual(validator.canonical_json([None, True]),
                         b"[null,true]")


class BinderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def mutated(self, fn, rehash=True):
        binder = copy.deepcopy(self.binder)
        fn(binder)
        if rehash:
            self.builder.rehash(binder)
        return self.builder.validate(binder)

    def row(self, binder, row_id):
        return next(r for r in binder["rows"] if r["row_id"] == row_id)

    def test_clean_synthetic_baseline(self):
        verdict = self.builder.validate(self.binder)
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertTrue(verdict["structure_valid"])
        self.assertTrue(verdict["decision_ready"])
        # Clean control C0: every needed ruling is already recorded,
        # so no row still needs one and nothing is presented.
        self.assertFalse(verdict["present_rulings"])
        self.assertEqual(verdict["schema_version"],
                         "matrix-binder-validator-3")
        self.assertEqual(sum(verdict["status_counts"].values()), 20)
        self.assertEqual(sum(verdict["disposition_counts"].values()), 20)
        self.assertTrue(all(h["pass"] for h in verdict["hard_gate_rows"]))
        d06 = next(r for r in verdict["row_verdicts"]
                   if r["row_id"] == "D06")
        self.assertEqual(d06["derived_status_after"], "unproven")
        self.assertEqual(d06["derived_disposition"], "ruled_for_board")

    def test_registry_counts(self):
        generic = validator.GENERIC_MUTATION_CASES
        d06 = validator.D06_MUTATION_CASES
        self.assertEqual(len(generic), 53)  # 52 mutations plus clean control
        self.assertEqual(len(d06), 17)
        kinds = [c["kind"] for c in generic + d06]
        self.assertEqual(kinds.count("refusal"), 65)
        self.assertEqual(kinds.count("no_move"), 3)
        self.assertEqual(kinds.count("control"), 2)
        for case in generic + d06:
            for code in case["codes"]:
                self.assertIn(code, validator.CODE_REGISTRY)

    def test_version_two_refused_before_rows(self):
        verdict = self.mutated(
            lambda b: b.update(
                schema_version="matrix-held-evidence-binder-2"))
        self.assertEqual(codes(verdict),
                         ["schema_version_unsupported_for_decision"])
        self.assertEqual(verdict["row_verdicts"], [])
        self.assertFalse(verdict["present_rulings"])
        self.assertTrue(all(not h["pass"]
                            for h in verdict["hard_gate_rows"]))

    def test_strict_parse_refusals(self):
        roots = {"run_folder": self.builder.run,
                 "repository": self.builder.repo}
        for raw, code in [
            (b'{"a":1,"a":2}', "duplicate_json_key"),
            (b'{"a":NaN}', "non_finite_number"),
            (b'{"a":1e999}', "non_finite_number"),
            (b'\xef\xbb\xbf{"a":1}', "invalid_json"),
            (b'{"a":1} trailing', "invalid_json"),
        ]:
            verdict = validator.validate_binder(raw, roots)
            self.assertIn(code, codes(verdict), raw)
            self.assertFalse(verdict["decision_ready"])

    def test_row_shape_mutations(self):
        cases = [
            (lambda b: b["rows"].append(copy.deepcopy(b["rows"][0])),
             "row_duplicate"),
            (lambda b: b["rows"].pop(0), "row_missing"),
            (lambda b: b["rows"].__setitem__(
                slice(0, 2), [b["rows"][1], b["rows"][0]]),
             "row_order_invalid"),
            (lambda b: b.update(extra_field=1), "unknown_field"),
            (lambda b: b["rows"][0].update(label_is_directive=True),
             "field_type_invalid"),
            (lambda b: b["rows"][0].pop("remainder"), "missing_field"),
            (lambda b: b["rows"][0]["evidence"][0].update(
                required="true"), "field_type_invalid"),
            (lambda b: b["rows"][0]["evidence"][0].update(
                result="missing"), "enum_value_invalid"),
            (lambda b: b["rows"][0].update(clear_path="live"),
             "field_type_invalid"),
            (lambda b: self.row(b, "D01").update(
                d06_extension={"x": 1}), "unknown_field"),
        ]
        for fn, code in cases:
            verdict = self.mutated(fn)
            self.assertIn(code, codes(verdict), code)
            self.assertFalse(verdict["decision_ready"])

    def test_counts_and_status_claims(self):
        verdict = self.mutated(
            lambda b: b["counts"]["status"].update(proven=20,
                                                    unproven=0))
        self.assertIn("counts_mismatch", codes(verdict))
        verdict = self.mutated(
            lambda b: self.row(b, "D06").update(status_after="proven"))
        self.assertIn("status_moved_without_evidence", codes(verdict))
        verdict = self.mutated(
            lambda b: self.row(b, "D01").update(
                ship_disposition="live_proof_pending_after_lift"))
        self.assertIn("live_pending_not_allowed", codes(verdict))
        verdict = self.mutated(
            lambda b: self.row(b, "D03").update(
                ruling=self.builder.ruling("D03")))
        self.assertIn("ruling_on_hard_row", codes(verdict))
        self.assertFalse(verdict["present_rulings"])

    def test_evidence_mutations(self):
        def ev(b, row_id="D01"):
            return self.row(b, row_id)["evidence"][0]
        cases = [
            (lambda b: ev(b).update(artefact_sha256="0" * 64),
             "artefact_hash_mismatch"),
            (lambda b: ev(b).update(expected_value=False),
             "field_value_mismatch"),
            (lambda b: ev(b).update(generation_id="other"),
             "generation_mismatch"),
            (lambda b: ev(b).update(head_commit="c" * 40),
             "head_mismatch"),
            (lambda b: ev(b).update(
                generation_id="2026-12-25-main-134957-470e9ec4"),
             "frozen_evidence_offered_as_tomorrow_proof"),
            (lambda b: ev(b).update(artefact_path="../escape.json"),
             "artefact_root_escape"),
            (lambda b: ev(b).update(reviewer_role="Evidence Producer Role"),
             "maker_equals_reviewer"),
            (lambda b: ev(b).update(
                captured_at_wat="2026-12-25T22:00:00+01:00"),
             "capture_after_freeze"),
            (lambda b: ev(b).update(source_kind="summary"),
             "traceability_offered_as_proof"),
            (lambda b: ev(b).update(
                source_kind="candidate", required=True,
                result="not_judged", reviewer_attested=False),
             "traceability_marked_required"),
            (lambda b: ev(b).update(result="not_judged"),
             "required_not_judged"),
            (lambda b: ev(b).update(
                observed_value_sha256="0" * 64,
                canonicalisation="canonical-json-1"),
             "value_and_hash_both_present"),
            (lambda b: ev(b).update(observed_value=None),
             "value_and_hash_both_missing"),
            (lambda b: ev(b).update(artefact_root="repository"),
             "artefact_root_mismatch"),
            (lambda b: ev(b).update(extractor_id="nope"),
             "extractor_unsupported"),
            (lambda b: ev(b).update(required_for="status_move"),
             "unknown_field"),
        ]
        for fn, code in cases:
            verdict = self.mutated(fn)
            self.assertIn(code, codes(verdict), (code, verdict["failures"]))

    def test_no_move_shapes(self):
        def unattested(b):
            self.row(b, "D01")["evidence"][0]["reviewer_attested"] = False
        verdict = self.mutated(unattested)
        self.assertIn("attestation_missing", codes(verdict))
        d01 = next(r for r in verdict["row_verdicts"]
                   if r["row_id"] == "D01")
        self.assertNotEqual(d01["derived_status_after"], "proven")

        def contradictory(b):
            item = copy.deepcopy(self.row(b, "D01")["evidence"][0])
            item.update(evidence_id="D01-E02", required=False,
                        observed_value=False, result="fail")
            self.row(b, "D01")["evidence"].append(item)
        verdict = self.mutated(contradictory)
        self.assertIn("contradictory_evidence_fail", codes(verdict))

    def test_ruling_mutations(self):
        def ruling(b, row_id="D09"):
            return self.row(b, row_id)["ruling"]
        cases = [
            (lambda b: ruling(b).update(
                exact_text_sha256="0" * 64), "ruling_text_hash_mismatch"),
            (lambda b: ruling(b).update(
                record_file_sha256="0" * 64),
             "record_file_hash_mismatch"),
            (lambda b: ruling(b).update(readback_verified=False),
             "readback_not_verified"),
            (lambda b: ruling(b).update(expiry_event=None),
             "expiry_incomplete"),
            (lambda b: ruling(b).update(scope="all boards forever"),
             "ruling_scope_too_wide"),
            (lambda b: ruling(b).update(decider="Someone Else"),
             "ruling_object_invalid"),
        ]
        for fn, code in cases:
            verdict = self.mutated(fn)
            self.assertIn(code, codes(verdict), (code, verdict["failures"]))

    def test_d06_mutations(self):
        def d06(b):
            return self.row(b, "D06")
        cases = [
            (lambda b: d06(b)["evidence"].pop(),
             "d06_required_evidence_missing"),
            (lambda b: d06(b)["ruling"]["d06_ruling"].update(
                uncovered_classes=["disagreement",
                                   "agreement_audit_sample"]),
             "d06_uncovered_non_audit_ruled"),
            (lambda b: d06(b)["ruling"]["d06_ruling"].update(
                scope_matches_gap_class_attested=False),
             "d06_ruling_scope_unattested"),
            (lambda b: d06(b)["ruling"].update(
                expiry_event="first board after 2026-12-26",
                expiry_wat="2026-12-29T23:59:00+01:00"),
             "d06_expiry_event_missing"),
            (lambda b: d06(b)["d06_extension"].update(
                overall_words="D06 ruled. " + validator.B3_NOTE),
             "d06_overall_words_mismatch"),
            (lambda b: d06(b)["d06_extension"].update(
                overall_words=d06(b)["d06_extension"]
                ["overall_words"].replace(validator.B3_NOTE, "")),
             "d06_b3_note_missing"),
            (lambda b: d06(b)["evidence"][10].update(
                required_for=None), "missing_field"),
            (lambda b: d06(b).update(
                status_after="proven_narrow",
                ship_disposition="proven_narrow_rechecked"),
             "d06_proven_narrow_without_audit_live"),
        ]
        for fn, code in cases:
            verdict = self.mutated(fn)
            self.assertIn(code, codes(verdict), (code, verdict["failures"]))

    def test_d06_all_pass_recheck_narrow(self):
        binder = copy.deepcopy(self.binder)
        d06 = self.row(binder, "D06")
        item = d06["evidence"][10]
        data = self.builder.artefact("d06-e11.json", True)
        item.update(observed_value=True, result="pass",
                    artefact_sha256=sha_bytes(data),
                    artefact_bytes=len(data))
        d06.update(status_after="proven_narrow",
                   ship_disposition="blocking", ruling=None,
                   remainder="Recheck freeze still owed for D06.")
        d06["d06_extension"].update(
            display_mark="proven_narrow",
            overall_words=(
                "D06 proven narrow on judged generation %s at merged "
                "head %s. Routed 29, model fact checks ran 29, model "
                "decided 29, degraded 0 with exact kinds none, "
                "unavailable 0. Every class present is covered live "
                "in this generation: disagreement 1 event-1; "
                "agreement_audit_sample 1 event-2. Audit covered "
                "live. Audit due 1, model-decided audit rows 1, "
                "event identifiers event-2, seed provenance present "
                "on each counted row. Degraded rows carry exact "
                "kinds and no approval wording. This proves judge "
                "invocation and degraded naming on this generation "
                "only, not accuracy, quota, cost, Kimi, launch, "
                "halt lift, or tomorrow go. %s"
                % (GEN, HEAD, validator.B3_NOTE)))
        binder["counts"]["status"].update(unproven=1, proven_narrow=3)
        binder["counts"]["disposition"].update(ruled_for_board=2,
                                               blocking=1)
        self.builder.rehash(binder)
        verdict = self.builder.validate(binder)
        row = next(r for r in verdict["row_verdicts"]
                   if r["row_id"] == "D06")
        self.assertEqual(row["derived_status_after"], "proven_narrow")
        self.assertEqual(row["derived_disposition"], "blocking")
        self.assertNotIn("d06_proven_narrow_without_audit_live",
                         codes(verdict))

    def test_hash_tamper_without_rehash(self):
        binder = copy.deepcopy(self.binder)
        binder["rows"][0]["label_only"] = "Tampered label"
        verdict = self.builder.validate(binder)
        self.assertIn("row_record_hash_mismatch", codes(verdict))
        self.assertIn("binder_hash_mismatch", codes(verdict))


def ruled_words(ruling, downside_render):
    d06 = ruling["d06_ruling"]
    classes = ", ".join(d06["uncovered_classes"])
    return (
        "D06 ruled, evidence status unproven. Peter ruling "
        "recorded %s, scope %s, uncovered classes %s, expiry %s. "
        "Coverage line: present %s (%d), covered none (0), "
        "uncovered %s (%d). %s Downside accepted: %s This ruling "
        "does not prove a model ran, does not make degraded "
        "fallback judge approval, does not buy or prove Kimi, and "
        "does not lift the halt. Proof owed after expiry: %s %s"
        % (ruling["recorded_at_wat"], ruling["scope"], classes,
           ruling["expiry_event"] if ruling["expiry_wat"] is None
           else "%s or %s" % (ruling["expiry_event"],
                              ruling["expiry_wat"]), classes,
           len(d06["uncovered_classes"]), classes,
           len(d06["uncovered_classes"]),
           validator.AUDIT_LINE_DENOMINATOR_ZERO, downside_render,
           d06["proof_owed_after_expiry"], validator.B3_NOTE)
    )


def set_d06_ruling(binder, builder, gap_class, uncovered, standard,
                   set_aside, downside, by_class):
    row = next(r for r in binder["rows"] if r["row_id"] == "D06")
    ruling = row["ruling"]
    d06 = ruling["d06_ruling"]
    d06.update(gap_class=gap_class, uncovered_classes=uncovered,
               downside=downside, downside_by_class=by_class)
    if gap_class == "wider_than_audit_absence":
        # Wider rulings carry both expiry parts, the design pair.
        ruling["expiry_wat"] = "2026-12-29T23:59:00+01:00"
        ruling["expiry_event"] = "first board after 2026-12-26"
        ruling["gap_named"] = "Wider gap named in the binder."
    row["d06_extension"].update(standard_applied=standard,
                                standard_set_aside=set_aside)
    binding = {
        "exact_text_sha256": ruling["exact_text_sha256"],
        "gap_class": gap_class,
        "uncovered_classes": uncovered,
        "standard_applied": standard,
        "standard_set_aside": set_aside,
    }
    d06["scope_attestation_binding_sha256"] = sha_bytes(
        validator.canonical_json(binding))
    if by_class is None:
        render = downside
    else:
        render = "; ".join("%s: %s" % (cls, by_class.get(cls, ""))
                           for cls in uncovered) + "."
    row["d06_extension"]["overall_words"] = ruled_words(ruling, render)
    builder.rehash(binder)
    return binder


def retarget_scope(binder, builder, scope, row_id="D09",
                   include_in_text=True):
    """Set ruling scope, and by default the same words in exact
    text and the decision record, hashes recomputed."""
    ruling = next(r for r in binder["rows"]
                  if r["row_id"] == row_id)["ruling"]
    old_text = ruling["exact_text"]
    ruling["scope"] = scope
    if include_in_text:
        ident = ""
        if scope.endswith("for the named generation"):
            ident = ", generation " + GEN
        elif scope.endswith("for the named category"):
            ident = ", category 3 odds"
        elif scope.endswith("for the named slip"):
            ident = ", slip Steady 5"
        ruling["exact_text"] = (
            "Synthetic shape only. I, Peter Archibong, rule row %s "
            "for the 2026-12-26 board, scope %s%s, expiry "
            "first_generation_with_audit_due_row or "
            "2026-12-29T23:59:00+01:00, gap named in the binder."
            % (row_id, scope, ident))
        ruling["exact_text_sha256"] = sha_bytes(
            ruling["exact_text"].encode())
        builder.record_lines = [
            ruling["exact_text"]
            if "rule row %s " % row_id in line else line
            for line in builder.record_lines]
        record = ("\n".join(builder.record_lines) + "\n").encode()
        (builder.run / "decision-record.txt").write_bytes(record)
        builder.record = record
        for row in binder["rows"]:
            if row["ruling"] is not None:
                row["ruling"]["record_file_sha256"] = sha_bytes(record)
    return binder


class Lane734D06GapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def test_disguised_wider_ruling_refused(self):
        # Lane 726 probe: non-audit class ruled under an audit gap,
        # standard set aside named, no downside per class.
        binder = set_d06_ruling(
            copy.deepcopy(self.binder), self.builder,
            "audit_absence_only",
            ["disagreement", "agreement_audit_sample"],
            "peter_ruling_sets_standard_aside",
            "Option C present-class coverage",
            validator.AUDIT_DOWNSIDE, None)
        verdict = self.builder.validate(binder)
        self.assertIn("d06_uncovered_non_audit_ruled", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_each_non_audit_class_under_audit_gap_refused(self):
        for cls in ("conflicting_evidence", "disagreement",
                    "low_margin", "no_bet_against_pick"):
            binder = set_d06_ruling(
                copy.deepcopy(self.binder), self.builder,
                "audit_absence_only", [cls, "agreement_audit_sample"],
                "peter_ruling_sets_standard_aside",
                "Option C present-class coverage",
                validator.AUDIT_DOWNSIDE, None)
            verdict = self.builder.validate(binder)
            self.assertIn("d06_uncovered_non_audit_ruled",
                          codes(verdict), cls)
            self.assertFalse(verdict["decision_ready"], cls)

    def test_honest_wider_ruling_passes(self):
        by_class = {
            "disagreement": "Disagreement rows degrade unchecked.",
            "agreement_audit_sample": validator.AUDIT_DOWNSIDE,
        }
        binder = set_d06_ruling(
            copy.deepcopy(self.binder), self.builder,
            "wider_than_audit_absence",
            ["disagreement", "agreement_audit_sample"],
            "peter_ruling_sets_standard_aside",
            "Option C present-class coverage",
            "disagreement: Disagreement rows degrade unchecked.; "
            "agreement_audit_sample: " + validator.AUDIT_DOWNSIDE,
            by_class)
        verdict = self.builder.validate(binder)
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertTrue(verdict["decision_ready"])

    def test_wider_gap_stated_audit_only_shape_refused(self):
        # Gap stated wider but uncovered is audit only and the
        # standard is Option C: stated class never trusted.
        binder = set_d06_ruling(
            copy.deepcopy(self.binder), self.builder,
            "wider_than_audit_absence", ["agreement_audit_sample"],
            "option_c_present_class", None,
            validator.AUDIT_DOWNSIDE,
            {"agreement_audit_sample": validator.AUDIT_DOWNSIDE})
        verdict = self.builder.validate(binder)
        self.assertIn("d06_uncovered_non_audit_ruled", codes(verdict))
        self.assertFalse(verdict["decision_ready"])


class Lane734OverallWordsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def words_mutated(self, fn):
        binder = copy.deepcopy(self.binder)
        row = next(r for r in binder["rows"] if r["row_id"] == "D06")
        row["d06_extension"]["overall_words"] = fn(
            row["d06_extension"]["overall_words"])
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def test_appended_overclaim_refused(self):
        verdict = self.words_mutated(
            lambda w: w + " Halt lifted, launch approved, all rows "
                          "proven, booking allowed.")
        self.assertIn("d06_overall_words_mismatch", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_prepended_sentence_refused(self):
        verdict = self.words_mutated(
            lambda w: "Judge proven. " + w)
        self.assertIn("d06_overall_words_mismatch", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_wrong_coverage_counts_refused(self):
        verdict = self.words_mutated(lambda w: w.replace(
            "present agreement_audit_sample (1), covered none (0), "
            "uncovered agreement_audit_sample (1)",
            "present agreement_audit_sample (99), covered "
            "agreement_audit_sample (99), uncovered none (0)"))
        self.assertIn("d06_overall_words_mismatch", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_coverage_count_digit_altered_refused(self):
        verdict = self.words_mutated(lambda w: w.replace(
            "uncovered agreement_audit_sample (1)",
            "uncovered agreement_audit_sample (2)"))
        self.assertIn("d06_overall_words_mismatch", codes(verdict))

    def test_softened_audit_line_refused(self):
        verdict = self.words_mutated(lambda w: w.replace(
            validator.AUDIT_LINE_DENOMINATOR_ZERO,
            "Audit covered live. Audit due 1, model-decided audit "
            "rows 1, event identifiers event-2, seed provenance "
            "present on each counted row."))
        self.assertIn("d06_overall_words_mismatch", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_altered_downside_refused(self):
        verdict = self.words_mutated(lambda w: w.replace(
            "would first show on a live board",
            "would probably show somewhere"))
        self.assertIn("d06_overall_words_mismatch", codes(verdict))


class Lane734PresentRulingsTests(unittest.TestCase):
    """present_rulings is true only where the hard gate passes, no
    failure stands, and a non-D18 row derives blocking for want of
    a ruling. Lane 525 and lane 535 clean control C0."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def mutated(self, fn):
        binder = copy.deepcopy(self.binder)
        fn(binder)
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def test_structure_fault_presents_nothing(self):
        verdict = self.mutated(lambda b: b.update(extra_field=1))
        self.assertIn("unknown_field", codes(verdict))
        self.assertFalse(verdict["present_rulings"])

    def test_invalid_ruling_presents_nothing(self):
        def widen(b):
            row = next(r for r in b["rows"] if r["row_id"] == "D09")
            row["ruling"]["scope"] = "all boards forever"
        verdict = self.mutated(widen)
        self.assertIn("ruling_scope_too_wide", codes(verdict))
        self.assertFalse(verdict["present_rulings"])

    def test_audit_absence_without_ruling_presents(self):
        def unrule(b):
            row = next(r for r in b["rows"] if r["row_id"] == "D06")
            row["ruling"] = None
            row["ship_disposition"] = "blocking"
            row["d06_extension"].update(
                display_mark="unproven",
                overall_words=(
                    "D06 unproven. Mechanism merged and live synced "
                    "at head %s, held census pass, proof-run "
                    "model-decided rows 3 covering disagreement, "
                    "low_margin, no_bet_against_pick. Judged "
                    "generation %s routed 29, model decided 29, "
                    "degraded 0 with exact kinds none. Classes "
                    "present and uncovered in the judged generation: "
                    "agreement_audit_sample. Missing for proven "
                    "narrow: D06-E11. %s Degraded fallback is not "
                    "judge approval. %s"
                    % (HEAD, GEN,
                       validator.AUDIT_LINE_DENOMINATOR_ZERO,
                       validator.B3_NOTE)))
            b["counts"]["disposition"].update(ruled_for_board=2,
                                              blocking=1)
        verdict = self.mutated(unrule)
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertFalse(verdict["decision_ready"])
        self.assertTrue(verdict["present_rulings"])


class Lane734ScopeExpiryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def mutated(self, fn):
        binder = copy.deepcopy(self.binder)
        fn(binder)
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def ruling(self, binder, row_id="D09"):
        return next(r for r in binder["rows"]
                    if r["row_id"] == row_id)["ruling"]

    def retarget_expiry(self, binder, row_id, expiry_wat, expiry_event):
        ruling = self.ruling(binder, row_id)
        old_text = ruling["exact_text"]
        ruling["expiry_wat"] = expiry_wat
        ruling["expiry_event"] = expiry_event
        ruling["exact_text"] = (
            "Synthetic shape only. I, Peter Archibong, rule row %s "
            "for the 2026-12-26 board, scope 2026-12-26 board only, "
            "expiry %s or %s, gap named "
            "in the binder." % (row_id, expiry_event, expiry_wat))
        ruling["exact_text_sha256"] = sha_bytes(
            ruling["exact_text"].encode())
        self.builder.record_lines = [
            ruling["exact_text"] if line == old_text else line
            for line in self.builder.record_lines]
        record = ("\n".join(self.builder.record_lines) + "\n").encode()
        (self.builder.run / "decision-record.txt").write_bytes(record)
        self.builder.record = record
        for row in binder["rows"]:
            if row["ruling"] is not None:
                row["ruling"]["record_file_sha256"] = sha_bytes(record)

    def test_scope_later_boards_refused(self):
        verdict = self.mutated(lambda b: self.ruling(b).update(
            scope="2026-12-26 board only and every later board"))
        self.assertIn("ruling_scope_too_wide", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_scope_open_ended_suffix_refused(self):
        verdict = self.mutated(lambda b: self.ruling(b).update(
            scope="2026-12-26 board only for all future boards"))
        self.assertIn("ruling_scope_too_wide", codes(verdict))

    def test_scope_narrower_surface_passes(self):
        verdict = self.mutated(lambda b: retarget_scope(
            b, self.builder,
            "2026-12-26 board only for the free trial code"))
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertTrue(verdict["decision_ready"])

    def test_scope_recorded_words_pass(self):
        verdict = self.mutated(lambda b: retarget_scope(
            b, self.builder, "26 December 2026 board only"))
        self.assertEqual(verdict["failures"], [], verdict["failures"])

    def test_expiry_2030_vague_event_refused(self):
        def mutate(b):
            self.retarget_expiry(b, "D09", "2030-01-01T00:00:00+01:00",
                                 "whenever remembered")
        verdict = self.mutated(mutate)
        self.assertIn("ruling_object_invalid", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_expiry_vague_event_alone_refused(self):
        def mutate(b):
            self.retarget_expiry(b, "D09", "2026-12-29T23:59:00+01:00",
                                 "whenever remembered")
        verdict = self.mutated(mutate)
        self.assertIn("ruling_object_invalid", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_expiry_beyond_design_bound_refused(self):
        def mutate(b):
            self.retarget_expiry(b, "D09", "2026-12-30T00:00:00+01:00",
                                 "first board after 2026-12-26")
        verdict = self.mutated(mutate)
        self.assertIn("ruling_object_invalid", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_expiry_exactly_at_freeze_refused(self):
        def mutate(b):
            self.retarget_expiry(b, "D09", FROZEN,
                                 "first board after 2026-12-26")
        verdict = self.mutated(mutate)
        self.assertIn("ruling_object_invalid", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_d06_audit_backstop_beyond_bound_refused(self):
        def mutate(b):
            self.retarget_expiry(
                b, "D06", "2030-01-01T00:00:00+01:00",
                "first_generation_with_audit_due_row")
            row = next(r for r in b["rows"] if r["row_id"] == "D06")
            row["d06_extension"]["overall_words"] = ruled_words(
                row["ruling"], validator.AUDIT_DOWNSIDE)
        verdict = self.mutated(mutate)
        self.assertIn("ruling_object_invalid", codes(verdict))
        self.assertFalse(verdict["decision_ready"])


class Lane734ParseHardeningTests(unittest.TestCase):
    def roots(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return {"run_folder": tmp.name, "repository": tmp.name}

    def test_lone_surrogate_refuses_by_name(self):
        raw = b'{"schema_version": "x", "label": "\\ud800"}'
        verdict = validator.validate_binder(raw, self.roots())
        self.assertEqual(codes(verdict), ["invalid_json"])
        self.assertEqual(verdict["row_verdicts"], [])
        self.assertEqual(sum(verdict["status_counts"].values()), 0)
        self.assertFalse(verdict["decision_ready"])
        self.assertFalse(verdict["present_rulings"])

    def test_deep_nesting_refuses_by_name(self):
        raw = b"[" * 5000 + b"]" * 5000
        verdict = validator.validate_binder(raw, self.roots())
        self.assertEqual(codes(verdict), ["invalid_json"])
        self.assertEqual(verdict["row_verdicts"], [])
        self.assertFalse(verdict["decision_ready"])

    def test_depth_beyond_cap_in_object_refuses(self):
        raw = b'{"a":' * 150 + b"1" + b"}" * 150
        verdict = validator.validate_binder(raw, self.roots())
        self.assertEqual(codes(verdict), ["invalid_json"])

    def test_canonical_encoding_never_raises_unicode_error(self):
        with self.assertRaises(ValueError):
            validator.canonical_json("\ud800")
        with self.assertRaises(ValueError):
            validator.canonical_json({"\ud800": 1})


class Lane734SettlementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def mutated(self, fn):
        binder = copy.deepcopy(self.binder)
        fn(binder)
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def row(self, binder, row_id):
        return next(r for r in binder["rows"] if r["row_id"] == row_id)

    def derived(self, verdict, row_id):
        return next(r for r in verdict["row_verdicts"]
                    if r["row_id"] == row_id)

    def test_recheck_evidence_in_held_binder_no_recheck_claim(self):
        verdict = self.mutated(
            lambda b: b.update(generation_kind="held"))
        d17 = self.derived(verdict, "D17")
        self.assertEqual(d17["derived_disposition"], "blocking")
        self.assertNotEqual(d17["derived_disposition"],
                            "proven_narrow_rechecked")

    def test_recheck_evidence_live_binder_controls_row_blocked(self):
        def mutate(b):
            self.row(b, "D12")["evidence"][0]["source_kind"] = "recheck"
        verdict = self.mutated(mutate)
        self.assertNotEqual(
            self.derived(verdict, "D12")["derived_status_after"],
            "proven")
        self.assertFalse(verdict["decision_ready"])

    def test_d09_full_proof_still_needs_ruling_settlement(self):
        def mutate(b):
            row = self.row(b, "D09")
            item = row["evidence"][0]
            data = self.builder.artefact("d09-e01.json", True)
            item.update(observed_value=True, result="pass",
                        artefact_sha256=sha_bytes(data),
                        artefact_bytes=len(data))
            row.update(ruling=None, status_after="violated",
                       ship_disposition="blocking",
                       remainder="Controls proof recorded in full; "
                                 "row policy settlement still owed.")
            b["counts"]["disposition"].update(ruled_for_board=2,
                                              blocking=1)
        verdict = self.mutated(mutate)
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertEqual(
            self.derived(verdict, "D09")["derived_status_after"],
            "violated")
        self.assertFalse(verdict["decision_ready"])
        self.assertTrue(verdict["present_rulings"])

    def test_missing_artefact_code_namespaced(self):
        def mutate(b):
            self.row(b, "D01")["evidence"][0]["artefact_path"] = \
                "no-such-artefact.json"
        verdict = self.mutated(mutate)
        self.assertIn("binder_artefact_missing", codes(verdict))
        self.assertNotIn("artefact_missing", codes(verdict))

    def test_d06_case4_expected_mismatch_exact_codes(self):
        def mutate(b):
            row = self.row(b, "D06")
            row["evidence"][3]["observed_value"] = 0
            row.update(
                status_after="violated", ship_disposition="blocking",
                remainder="D06-E04 proof run coverage and D06-E11 "
                          "audit live coverage still owed.")
            row["d06_extension"].update(
                display_mark="violated",
                overall_words=(
                    "D06 violated. Judged generation %s routed 29, "
                    "model fact checks ran 0, model decided 0, "
                    "degraded 29 with exact kinds unknown named, "
                    "unavailable 0. Classes present and uncovered: "
                    "disagreement, agreement_audit_sample. %s "
                    "Degraded fallback is not judge approval. %s"
                    % (GEN, validator.AUDIT_LINE_DENOMINATOR_ZERO,
                       validator.B3_NOTE)))
            b["counts"]["status"].update(unproven=1, violated=3)
            b["counts"]["disposition"].update(ruled_for_board=2,
                                              blocking=1)
        verdict = self.mutated(mutate)
        self.assertEqual(codes(verdict), ["field_value_mismatch"])
        self.assertEqual(
            self.derived(verdict, "D06")["derived_status_after"],
            "violated")
        self.assertFalse(verdict["present_rulings"])

    def test_d06_case5_ruled_counted_proven_exact_codes(self):
        def mutate(b):
            b["counts"]["status"].update(proven=15, unproven=1)
        verdict = self.mutated(mutate)
        self.assertEqual(codes(verdict), ["counts_mismatch"])
        failure = verdict["failures"][0]
        self.assertIn("D06", failure["observed_value"])
        self.assertFalse(verdict["present_rulings"])

    def test_d06_case8_evidence_and_list_unlawful_exact_codes(self):
        binder = set_d06_ruling(
            copy.deepcopy(self.binder), self.builder,
            "audit_absence_only",
            ["low_margin", "agreement_audit_sample"],
            "option_c_present_class", None,
            validator.AUDIT_DOWNSIDE, None)
        row = self.row(binder, "D06")
        row["ruling"]["expiry_wat"] = "2026-12-29T23:59:00+01:00"
        row["ruling"]["expiry_event"] = "first board after 2026-12-26"
        row.update(ship_disposition="blocking")
        row["d06_extension"].update(
            display_mark="unproven",
            overall_words=(
                "D06 unproven. Mechanism merged and live synced at "
                "head %s, held census pass, proof-run model-decided "
                "rows 3 covering disagreement, low_margin, "
                "no_bet_against_pick. Judged generation %s routed "
                "29, model decided 29, degraded 0 with exact kinds "
                "none. Classes present and uncovered in the judged "
                "generation: low_margin, agreement_audit_sample. "
                "Missing for proven narrow: D06-E11. %s Degraded "
                "fallback is not judge approval. %s"
                % (HEAD, GEN, validator.AUDIT_LINE_DENOMINATOR_ZERO,
                   validator.B3_NOTE)))
        binder["counts"]["disposition"].update(ruled_for_board=2,
                                               blocking=1)
        self.builder.rehash(binder)
        verdict = self.builder.validate(binder)
        # Exact set: the wider gap fault, plus missing_field for
        # the absent downside_by_class the wider shape requires.
        self.assertEqual(codes(verdict),
                         ["d06_uncovered_non_audit_ruled",
                          "missing_field"])
        self.assertFalse(verdict["present_rulings"])

    def test_d06_case14_wider_missing_downside_exact_codes(self):
        binder = set_d06_ruling(
            copy.deepcopy(self.binder), self.builder,
            "wider_than_audit_absence",
            ["disagreement", "agreement_audit_sample"],
            "peter_ruling_sets_standard_aside",
            "Option C present-class coverage",
            "Wider gap downside named per class.",
            {"agreement_audit_sample": validator.AUDIT_DOWNSIDE})
        row = self.row(binder, "D06")
        row.update(ship_disposition="blocking")
        row["d06_extension"].update(
            display_mark="unproven",
            overall_words=(
                "D06 unproven. Mechanism merged and live synced at "
                "head %s, held census pass, proof-run model-decided "
                "rows 3 covering disagreement, low_margin, "
                "no_bet_against_pick. Judged generation %s routed "
                "29, model decided 29, degraded 0 with exact kinds "
                "none. Classes present and uncovered in the judged "
                "generation: disagreement, agreement_audit_sample. "
                "Missing for proven narrow: D06-E11. %s Degraded "
                "fallback is not judge approval. %s"
                % (HEAD, GEN, validator.AUDIT_LINE_DENOMINATOR_ZERO,
                   validator.B3_NOTE)))
        binder["counts"]["disposition"].update(ruled_for_board=2,
                                               blocking=1)
        self.builder.rehash(binder)
        verdict = self.builder.validate(binder)
        self.assertEqual(codes(verdict), ["missing_field"])
        self.assertFalse(verdict["present_rulings"])


class Lane756ScopeAndCountsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def scoped(self, scope, include_in_text=True):
        binder = copy.deepcopy(self.binder)
        retarget_scope(binder, self.builder, scope,
                       include_in_text=include_in_text)
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def test_scope_suffix_naming_another_board_refused(self):
        # Lane 750 probes: free-text suffix after "for" widened
        # the ruling to another board, tomorrow, next, or all.
        for scope in (
                "2026-12-26 board only for 2026-12-27 board",
                "2026-12-26 board only for tomorrow board",
                "2026-12-26 board only for the next board",
                "2026-12-26 board only for all",
                "2026-12-26 board only for launch",
                "2026-12-26 board only for every later board",
                "2026-12-26 board only for the named board tomorrow",
                "2026-12-27 board only"):
            verdict = self.scoped(scope)
            self.assertIn("ruling_scope_too_wide", codes(verdict),
                          scope)
            self.assertFalse(verdict["decision_ready"], scope)

    def test_scope_closed_surfaces_pass(self):
        for surface in ("the named board", "the named generation",
                        "the named category", "the named slip",
                        "the free trial code"):
            verdict = self.scoped(
                "2026-12-26 board only for " + surface)
            self.assertEqual(verdict["failures"], [],
                             (surface, verdict["failures"]))
            self.assertTrue(verdict["decision_ready"], surface)

    def test_scope_not_in_exact_text_refused(self):
        # A lawful closed scope that the recorded words never
        # carried is not tied to Peter recorded words.
        verdict = self.scoped(
            "2026-12-26 board only for the free trial code",
            include_in_text=False)
        self.assertIn("ruling_scope_too_wide", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def proven_narrow(self, coverage):
        binder = copy.deepcopy(self.binder)
        d06 = next(r for r in binder["rows"] if r["row_id"] == "D06")
        item = d06["evidence"][10]
        data = self.builder.artefact("d06-e11.json", True)
        item.update(observed_value=True, result="pass",
                    artefact_sha256=sha_bytes(data),
                    artefact_bytes=len(data))
        d06.update(status_after="proven_narrow",
                   ship_disposition="blocking", ruling=None,
                   remainder="Recheck freeze still owed for D06.")
        d06["d06_extension"].update(
            display_mark="proven_narrow",
            overall_words=(
                "D06 proven narrow on judged generation %s at merged "
                "head %s. Routed 29, model fact checks ran 29, model "
                "decided 29, degraded 0 with exact kinds none, "
                "unavailable 0. Every class present is covered live "
                "in this generation: %s. Audit covered live. Audit "
                "due 1, model-decided audit rows 1, event "
                "identifiers event-2, seed provenance present on "
                "each counted row. Degraded rows carry exact kinds "
                "and no approval wording. This proves judge "
                "invocation and degraded naming on this generation "
                "only, not accuracy, quota, cost, Kimi, launch, "
                "halt lift, or tomorrow go. %s"
                % (GEN, HEAD, coverage, validator.B3_NOTE)))
        binder["counts"]["status"].update(unproven=1, proven_narrow=3)
        binder["counts"]["disposition"].update(ruled_for_board=2,
                                               blocking=1)
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def test_proven_narrow_coverage_counts_recomputed(self):
        # Lane 750 probe: count 99 beside one identifier, and a
        # duplicated class, both passed the pattern check.
        for coverage in (
                "disagreement 99 event-1; "
                "agreement_audit_sample 1 event-2",
                "disagreement 1 event-1; disagreement 1 event-3; "
                "agreement_audit_sample 1 event-2",
                "disagreement 2 event-1, event-1; "
                "agreement_audit_sample 1 event-2",
                "disagreement 0 event-1; "
                "agreement_audit_sample 1 event-2",
                "disagreement 2 event-1; "
                "agreement_audit_sample 1 event-2"):
            verdict = self.proven_narrow(coverage)
            self.assertIn("d06_overall_words_mismatch",
                          codes(verdict), coverage)

    def test_proven_narrow_coverage_exact_counts_pass(self):
        verdict = self.proven_narrow(
            "disagreement 2 event-1, event-3; "
            "agreement_audit_sample 1 event-2")
        self.assertNotIn("d06_overall_words_mismatch",
                         codes(verdict), verdict["failures"])

    def test_wider_generic_downside_altered_refused(self):
        by_class = {
            "disagreement": "Disagreement rows degrade unchecked.",
            "agreement_audit_sample": validator.AUDIT_DOWNSIDE,
        }
        join = ("disagreement: Disagreement rows degrade "
                "unchecked.; agreement_audit_sample: "
                + validator.AUDIT_DOWNSIDE)
        binder = set_d06_ruling(
            copy.deepcopy(self.binder), self.builder,
            "wider_than_audit_absence",
            ["disagreement", "agreement_audit_sample"],
            "peter_ruling_sets_standard_aside",
            "Option C present-class coverage", join, by_class)
        row = next(r for r in binder["rows"] if r["row_id"] == "D06")
        row["ruling"]["d06_ruling"]["downside"] = (
            "No downside. Halt lifted, launch approved.")
        self.builder.rehash(binder)
        verdict = self.builder.validate(binder)
        self.assertIn("d06_overall_words_mismatch", codes(verdict))
        self.assertFalse(verdict["decision_ready"])

    def test_canonical_deep_direct_call_refuses_by_name(self):
        deep = current = []
        for _ in range(5000):
            child = []
            current.append(child)
            current = child
        with self.assertRaises(ValueError) as caught:
            validator.canonical_json(deep)
        self.assertIn("nesting", str(caught.exception))
        deep_dict = current = {}
        for _ in range(5000):
            child = {}
            current["a"] = child
            current = child
        with self.assertRaises(ValueError):
            validator.canonical_json(deep_dict)

    def test_registry_d06_8_and_14_executed_exact_sets(self):
        entries = {c["case_id"]: c["codes"]
                   for c in validator.D06_MUTATION_CASES}
        self.assertEqual(
            entries["D06-8"],
            ["d06_uncovered_non_audit_ruled", "missing_field"])
        self.assertEqual(entries["D06-14"], ["missing_field"])
        self.assertEqual(
            len(validator.GENERIC_MUTATION_CASES)
            + len(validator.D06_MUTATION_CASES), 70)


class Lane770AssentTests(unittest.TestCase):
    """Exact text substring presence is not assent, lane 765 worst
    case. A closed scope inside a negated sentence, or with a wider
    tail appended, returned decision ready. Assent is now one exact
    affirmative template sentence; everything else fails closed."""

    EXPIRY = ("first_generation_with_audit_due_row or "
              "2026-12-29T23:59:00+01:00")
    SCOPE = "2026-12-26 board only"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    def assent(self, verb="rule", row="D09", scope=None, expiry=None,
               ident="", tail=""):
        return ("I, Peter Archibong, %s row %s for the 2026-12-26 "
                "board, scope %s%s, expiry %s, gap named in the "
                "binder%s." % (verb, row, scope or self.SCOPE, ident,
                               expiry or self.EXPIRY, tail))

    def judged(self, text, scope=None):
        binder = copy.deepcopy(self.binder)
        ruling = next(r for r in binder["rows"]
                      if r["row_id"] == "D09")["ruling"]
        old_text = ruling["exact_text"]
        if scope is not None:
            ruling["scope"] = scope
        ruling["exact_text"] = text
        ruling["exact_text_sha256"] = sha_bytes(text.encode())
        self.builder.record_lines = [
            text if line == old_text or "row D09" in line else line
            for line in self.builder.record_lines]
        record = ("\n".join(self.builder.record_lines) + "\n").encode()
        (self.builder.run / "decision-record.txt").write_bytes(record)
        self.builder.record = record
        for row in binder["rows"]:
            if row["ruling"] is not None:
                row["ruling"]["record_file_sha256"] = sha_bytes(record)
        self.builder.rehash(binder)
        return self.builder.validate(binder)

    def refused(self, text, code, scope=None):
        verdict = self.judged(text, scope=scope)
        self.assertIn(code, codes(verdict), (text, verdict["failures"]))
        self.assertFalse(verdict["decision_ready"], text)
        return verdict

    def test_negated_assent_sentence_refused(self):
        self.refused(
            "Synthetic shape only. I, Peter Archibong, do not rule "
            "row D09 for the 2026-12-26 board, scope %s, expiry %s, "
            "gap named in the binder." % (self.SCOPE, self.EXPIRY),
            "ruling_assent_negated")

    def test_refusal_sentence_carrying_scope_refused(self):
        self.refused(
            "Peter Archibong refused row D09. Scope %s, expiry %s, "
            "board 2026-12-26." % (self.SCOPE, self.EXPIRY),
            "ruling_assent_negated")

    def test_negation_beside_valid_assent_refused(self):
        self.refused(
            self.assent() + " I, Peter Archibong, do not rule row "
            "D09 for the 2026-12-26 board, scope %s, expiry %s, gap "
            "named in the binder." % (self.SCOPE, self.EXPIRY),
            "ruling_assent_negated")

    def test_wider_tail_after_scope_refused(self):
        self.refused(
            self.assent(scope=self.SCOPE + " and every later board"),
            "ruling_scope_too_wide")

    def test_wider_tail_after_template_close_refused(self):
        self.refused(
            self.assent(tail=" and launch is approved"),
            "ruling_scope_too_wide")

    def test_quoted_discussion_scope_is_not_assent(self):
        self.refused(
            'Discussion quoted "%s" for row D09 on 2026-12-26, '
            "expiry %s. Peter Archibong was mentioned."
            % (self.SCOPE, self.EXPIRY),
            "ruling_assent_missing")

    def test_scope_in_discussion_sentence_is_not_assent(self):
        self.refused(
            "The scope %s was discussed for row D09, board "
            "2026-12-26, expiry %s, Peter Archibong present."
            % (self.SCOPE, self.EXPIRY),
            "ruling_assent_missing")

    def test_free_form_approval_refused(self):
        self.refused(
            "Approved by Peter Archibong for row D09, scope %s, "
            "board 2026-12-26, expiry %s."
            % (self.SCOPE, self.EXPIRY),
            "ruling_assent_missing")

    def test_multiple_conflicting_assent_refused(self):
        self.refused(
            self.assent() + " " + self.assent(
                scope=self.SCOPE + " for the free trial code"),
            "ruling_assent_conflicting")

    def test_assent_for_other_row_refused(self):
        self.refused(self.assent(row="D10"),
                     "ruling_assent_conflicting")

    def test_identical_assent_repeat_passes(self):
        verdict = self.judged(self.assent() + " " + self.assent())
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertTrue(verdict["decision_ready"])

    def test_closed_verbs_pass(self):
        for verb in ("rule", "approve", "adopt"):
            verdict = self.judged(self.assent(verb=verb))
            self.assertEqual(verdict["failures"], [],
                             (verb, verdict["failures"]))

    def test_unrelated_negation_beside_assent_passes(self):
        verdict = self.judged(
            "This ruling does not lift the halt. " + self.assent())
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertTrue(verdict["decision_ready"])

    def test_case_spacing_unicode_refused(self):
        for text in (
                self.assent().replace("Peter Archibong",
                                      "peter Archibong"),
                self.assent().replace(", scope", ",  scope"),
                self.assent().replace(", scope", ",\u00a0scope"),
                self.assent().replace("I, Peter", "I Peter")):
            self.refused(text, "ruling_assent_missing")

    def test_category_surface_needs_identifier(self):
        scope = self.SCOPE + " for the named category"
        self.refused(self.assent(scope=scope),
                     "ruling_assent_missing", scope=scope)
        verdict = self.judged(
            self.assent(scope=scope, ident=", category 3 odds"),
            scope=scope)
        self.assertEqual(verdict["failures"], [], verdict["failures"])

    def test_slip_surface_needs_identifier(self):
        scope = self.SCOPE + " for the named slip"
        self.refused(self.assent(scope=scope),
                     "ruling_assent_missing", scope=scope)
        verdict = self.judged(
            self.assent(scope=scope, ident=", slip Steady 5"),
            scope=scope)
        self.assertEqual(verdict["failures"], [], verdict["failures"])

    def test_generation_surface_binds_envelope_generation(self):
        scope = self.SCOPE + " for the named generation"
        self.refused(
            self.assent(scope=scope, ident=", generation other-gen"),
            "ruling_assent_conflicting", scope=scope)
        verdict = self.judged(
            self.assent(scope=scope, ident=", generation " + GEN),
            scope=scope)
        self.assertEqual(verdict["failures"], [], verdict["failures"])

    def test_identifier_clause_on_board_surface_refused(self):
        self.refused(self.assent(ident=", category 3 odds"),
                     "ruling_scope_too_wide")

    def test_expiry_outside_closed_tokens_refused(self):
        self.refused(
            self.assent(expiry="2026-12-28T00:00:00+01:00"),
            "ruling_assent_conflicting")


class Lane785RevocationTests(unittest.TestCase):
    """Lane 779 medium: a revocation sentence naming row and
    scope with a verb outside the closed negation list, not
    naming Peter Archibong, passed beside a valid template.
    Approval plus refusal counted again in synonym form."""

    EXPIRY = Lane770AssentTests.EXPIRY
    SCOPE = Lane770AssentTests.SCOPE

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    assent = Lane770AssentTests.assent
    judged = Lane770AssentTests.judged
    refused = Lane770AssentTests.refused

    def test_revocation_verbs_beside_valid_refused(self):
        for verb in ("cancels", "rescinds", "retracts", "annuls",
                     "voids", "supersedes", "overrules",
                     "disapproves", "opposes", "withholds"):
            self.refused(
                self.assent() + " This record %s row D09 scope %s."
                % (verb, self.SCOPE),
                "ruling_assent_negated")

    def test_revocation_base_forms_beside_valid_refused(self):
        for verb in ("cancel", "rescind", "retract", "annul",
                     "void", "supersede", "overrule", "disapprove",
                     "oppose", "withhold"):
            self.refused(
                self.assent() + " This record will %s row D09 "
                "scope %s." % (verb, self.SCOPE),
                "ruling_assent_negated")

    def test_passive_and_nominal_revocation_refused(self):
        for sentence in (
                "Approval for row D09 scope %s is void.",
                "Row D09 scope %s is superseded.",
                "Row D09 scope %s is voided.",
                "Row D09 scope %s is rescinded.",
                "Row D09 scope %s is retracted.",
                "Row D09 scope %s is annulled.",
                "Row D09 scope %s is overruled.",
                "Row D09 scope %s is disapproved.",
                "Row D09 scope %s is opposed.",
                "Row D09 scope %s is withheld.",
                "Row D09 scope %s is cancelled.",
                "Revocation of row D09 scope %s is recorded.",
                "Cancellation of row D09 scope %s stands.",
                "Withdrawal of row D09 scope %s stands."):
            self.refused(self.assent() + " " + sentence % self.SCOPE,
                         "ruling_assent_negated")

    def test_scope_only_revocation_refused(self):
        for sentence in (
                "This record cancels scope %s." % self.SCOPE,
                "Scope %s is void." % self.SCOPE,
                "This cancels scope 26 December 2026 board only."):
            self.refused(self.assent() + " " + sentence,
                         "ruling_assent_negated")

    def test_row_only_revocation_refused(self):
        for sentence in (
                "This record cancels row D09.",
                "Row D09 approval is withheld.",
                "This record rescinds row D09 for the 2026-12-26 "
                "board."):
            self.refused(self.assent() + " " + sentence,
                         "ruling_assent_negated")

    def test_board_date_words_revocation_refused(self):
        self.refused(
            self.assent() + " This record cancels row D09 scope "
            "26 December 2026 board only.",
            "ruling_assent_negated")

    def test_revocation_without_assent_refused_negated(self):
        self.refused(
            "This record cancels row D09 scope %s." % self.SCOPE,
            "ruling_assent_negated")

    def test_plain_discussion_scope_row_beside_valid_conflicts(self):
        # Failing closed cost, named: discussion or history naming
        # scope and row beside a valid assent refuses. The record
        # omits it or moves it outside exact text.
        for sentence in (
                "The scope %s was discussed for row D09 earlier."
                % self.SCOPE,
                "Row D09 scope %s was approved yesterday."
                % self.SCOPE):
            self.refused(self.assent() + " " + sentence,
                         "ruling_assent_conflicting")

    def test_discussion_naming_neither_or_one_passes(self):
        for sentence in (
                "The weather was discussed earlier.",
                "Row D09 was discussed earlier.",
                "Scope %s was discussed earlier." % self.SCOPE):
            verdict = self.judged(self.assent() + " " + sentence)
            self.assertEqual(verdict["failures"], [],
                             (sentence, verdict["failures"]))
            self.assertTrue(verdict["decision_ready"], sentence)


class Lane798VariantRelevanceTests(unittest.TestCase):
    """Lane 791 medium: relevance and shaped matching used exact
    row and scope strings while markers matched case
    insensitively, so a revocation naming row and scope in
    substance with typographic variants passed beside a valid
    template. Coordinator Option A: normalise relevance and
    shaped matching only, template stays byte exact, shaped
    widens to row plus board date. No single-naming broadening:
    free words naming the row alone still pass."""

    EXPIRY = Lane770AssentTests.EXPIRY
    SCOPE = Lane770AssentTests.SCOPE

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.builder = Builder(self.tmp.name)
        self.binder = self.builder.binder()

    def tearDown(self):
        self.tmp.cleanup()

    assent = Lane770AssentTests.assent
    judged = Lane770AssentTests.judged
    refused = Lane770AssentTests.refused

    def test_listed_verb_variant_spellings_refused_negated(self):
        for sentence in (
                # Lowercase row, title case scope.
                "This record cancels row d09 scope 2026-12-26 "
                "Board Only.",
                # Zero width space inside row and scope.
                "This record cancels row D\u200b09 scope "
                "2026-12-26 board\u200bonly.",
                # Relevance alone, variant spelling, one naming.
                "This record cancels row d09.",
                "This record cancels scope 2026-12-26 Board Only.",
                # Row with ordinary negation, variant row.
                "Row d09 is not proven yet."):
            self.refused(self.assent() + " " + sentence,
                         "ruling_assent_negated")

    def test_unlisted_verb_variant_spellings_refused_conflicting(self):
        for sentence in (
                # Variant row, exact scope.
                "This record kills row d09 scope %s." % self.SCOPE,
                # Double space and non-breaking space in scope.
                "This record kills row D09 scope 2026-12-26  "
                "board only.",
                "This record kills row D09 scope 2026-12-26"
                "\u00a0board only.",
                # Uppercase scope, lowercase row.
                "This record repeals row d09 scope 2026-12-26 "
                "BOARD ONLY.",
                # Zero width inside row and scope, unlisted verb.
                "This record kills row D\u200b09 scope "
                "2026-12-26 board\u200bonly."):
            self.refused(self.assent() + " " + sentence,
                         "ruling_assent_conflicting")

    def test_row_plus_board_date_shaped_refused(self):
        for sentence in (
                # No scope word only, either date spelling.
                "This record kills row D09 for the 2026-12-26 "
                "board.",
                "This record kills row D09 for the 26 December "
                "2026 board.",
                # Failing closed cost, named: discussion naming
                # row and board date beside assent conflicts; the
                # record omits it or moves it outside exact text.
                "Peter noted row D09 and the 2026-12-26 board at "
                "length."):
            self.refused(self.assent() + " " + sentence,
                         "ruling_assent_conflicting")

    def test_variant_discussion_scope_row_conflicts(self):
        self.refused(
            self.assent() + " The scope 2026-12-26 Board Only was "
            "discussed for row d09 earlier.",
            "ruling_assent_conflicting")

    def test_controls_still_pass(self):
        for sentence in (
                # Discussion naming neither, or only one with no
                # marker, variant spelling included.
                "The weather was discussed earlier.",
                "Row d09 was discussed earlier.",
                "Scope 2026-12-26 Board Only was discussed "
                "earlier.",
                # Free words naming row only, Option A keeps this.
                "Peter noted row D09 at length.",
                # Unrelated negation naming none of row, scope,
                # or board date.
                "This ruling does not lift the halt."):
            verdict = self.judged(self.assent() + " " + sentence)
            self.assertEqual(verdict["failures"], [],
                             (sentence, verdict["failures"]))
            self.assertTrue(verdict["decision_ready"], sentence)
        verdict = self.judged(self.assent())
        self.assertEqual(verdict["failures"], [], verdict["failures"])
        self.assertTrue(verdict["decision_ready"])

    def test_void_slip_identifier_still_refused_negated(self):
        # No quiet exemption: identifier marker cost stays until
        # schema settlement says otherwise with probes.
        scope = self.SCOPE + " for the named category"
        self.refused(
            self.assent(scope=scope, ident=", category Void Slip"),
            "ruling_assent_negated", scope=scope)


if __name__ == "__main__":
    unittest.main()
