"""Fixture tests for the amendment evaluator, lane 571 and lane 576.

The synthetic baseline is built in memory: four B02d rows, five
adjacent rows, bare half cell one divergence rows, and bare half cell
two rows with separation proof. Quote bytes equal the census header
disposition, probes run with denominators the output bytes support,
controls are clean both ways, the permission block is empty, timing
strictly increases, and held execution has not started. Each SS case
mutates one named thing. Synthetic values carry the syn571- label and
every call passes the test allowance.
"""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import amendment_evaluator as evaluator
import amendment_reliance as reliance

HEAD = "0123456789abcdef0123456789abcdef01234567"
TREE = "b" * 40
DISPOSITION = (
    "B02d block: GG No/Yes, GG No or GG Yes, BTTS No or Yes, and "
    "GG No or Yes are banned in every binding cell.\n"
    "Adjacent block: GG Yes/No, BTTS No/Yes, BTTS Yes/No, "
    "GG Yes or No, and BTTS No or BTTS Yes join the exact banned list "
    "beside B02d.\n"
    "Bare half cell one: Yes/No and No/Yes on a half sequence market "
    "are divergence named with header census ban, never shortened. "
    "Downside whole: this can block a half sequence the register "
    "decision treats as lawful.\n"
    "Bare half cell two: Yes/No and No/Yes on a full-time market are "
    "banned inside that cell only with separation proof.\n"
)
SHAPE_TEXTS = [
    "GG No/Yes", "GG No or GG Yes", "BTTS No or Yes", "GG No or Yes",
    "GG Yes/No", "BTTS No/Yes", "BTTS Yes/No", "GG Yes or No",
    "BTTS No or BTTS Yes", "Yes/No", "No/Yes",
]
CONTROL_BYTES = b"C-LAW-1 lawful GG Yes\nC-BAN-1 banned GG No\n"
MODULE_BYTES = {
    "register": b"syn571 register module bytes\n",
    "native_slips": b"syn571 native slips module bytes\n",
    "arbiter_card": b"syn571 arbiter card module bytes\n",
}
DECLARATION = (
    "Held count declaration: at freeze time, held census execution "
    "state is not started, and no held adjacent or bare half count "
    "for this census is known to the record author or the evaluator. "
    "Disposable probe results named in this record judged invented "
    "inputs only."
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def evaluator_bytes():
    path = Path(evaluator.__file__)
    return path.read_bytes()


def make_row(row_id, text, kind, disposition, market, half,
             after, before=None, separation=None):
    cells = [
        {"cell_id": "c1", "cell_kind": "binding",
         "market_name": market, "family_condition": None,
         "half_meaning": half},
        {"cell_id": "ctl", "cell_kind": "unrelated_control",
         "market_name": "Match Winner", "family_condition": None,
         "half_meaning": "not_applicable"},
    ]

    def expectations(phase, values):
        reg, nat, arb = values
        return [
            {"cell_id": "c1", "phase": phase,
             "register_expected": reg, "native_expected": nat,
             "arbiter_expected": arb,
             "copy_expectations": [
                 {"copy_id": "copy-1", "expected": reg}]},
            {"cell_id": "ctl", "phase": phase,
             "register_expected": "pass", "native_expected": "pass",
             "arbiter_expected": "pass", "copy_expectations": []},
        ]

    cell_expectations = expectations("after", after)
    if before is not None:
        cell_expectations = expectations("before", before) + \
            cell_expectations
    probe_out = "".join(
        "shape=%s cell=c1 judge=%s result=ban\n" % (row_id, judge)
        for judge in ("register", "native", "arbiter")).encode()
    probe_in = ("syn571 probe input %s\n" % row_id).encode()
    return {
        "row_id": row_id,
        "amendment_kind": kind,
        "first_carried_record_version": 1,
        "part1_exact_text": {
            "outcome_text": text,
            "market_names": [market],
            "source_ref": {"path": "files/syn571_source.py",
                           "sha256": sha(b"syn571 source\n")},
        },
        "part2_tokens": {
            "normalisation_rule_id": "gg_outcome_tokens_1",
            "tokens": evaluator.normalise_tokens(
                text, "gg_outcome_tokens_1"),
            "variants_judged_same": [],
        },
        "part3_binding_cells": {
            "binding_cells": cells, "control_cell_id": "ctl"},
        "part4_expected_judge_results": {
            "expectation_first_recorded_at":
                "2026-12-25T18:00:00+01:00",
            "expectation_source_record_id": "syn571-record",
            "expectation_source_record_sha256": "0" * 64,
            "cell_expectations": cell_expectations,
        },
        "part5_controls": {
            "lawful_controls": [
                {"control_id": "C-LAW-1",
                 "expected_register": "lawful",
                 "expected_native": "lawful"}],
            "banned_controls": [
                {"control_id": "C-BAN-1",
                 "expected_register": "banned",
                 "expected_native": "banned"}],
        },
        "part6_upstream_duty": {
            "pool_admission_disposition": "banned_direction",
            "story_selection_treatment":
                "treated as a GG No story, never signed as itself",
            "pivot_route": "unified pivot to dominant-team market",
            "pivot_origin_record_fields": ["origin_shape", "origin_cell"],
            "arbiter_card_fault":
                "card fault named, no pivot invented at signing",
            "slip_admission_refusal": "refused by name at slip admission",
            "native_admission_refusal": "refused by name in native slips",
            "benchmark_admission_refusal":
                "refused by name in the benchmark",
            "no_lawful_pivot_outcome":
                "legs leave the pool with the reason recorded, or the "
                "verdict is No bet with the plain reason",
        },
        "disposition": disposition,
        "held_effect": {
            "zero_occurrences_line":
                "held zero gives divergence named with zero held "
                "impact where the judges diverge, and a clean census "
                "row where they agree",
            "above_zero_occurrences_line":
                "held above zero is a banned occurrence and fails the "
                "census under the either-judge rule",
            "above_zero_bucket": "banned",
            "either_judge_rule_line":
                "either judge banning the shape in its binding cell "
                "puts held rows in the banned bucket",
        },
        "probe_reference": {
            "state": "run",
            "probe_row_id": "syn571-probe-" + row_id,
            "run_at": "2026-12-25T18:30:00+01:00",
            "input_sha256": sha(probe_in),
            "output_sha256": sha(probe_out),
            "head_commit": HEAD,
            "shape_list_sha256": "0" * 64,
            "denominator": {
                "shape_executions": 3, "cell_executions": 3,
                "judge_executions": 3, "total_executions": 3,
                "unjudged_count": 0, "not_run_count": 0},
            "verdict_word": "ban",
            "not_run_reason": None,
        },
        "downside": "none beyond the ban itself",
        "separation_proof": separation,
        "_probe_in": probe_in,
        "_probe_out": probe_out,
    }


def separation_proof():
    return {
        "state": "proven",
        "exact_market_names": ["GG/NG", "BTTS", "Both Teams To Score"],
        "family_values": ["gg_family"],
        "source_ref": {"path": "files/syn571_markets.py",
                       "sha256": sha(b"syn571 markets\n")},
        "probe_matrix_ref": "syn571-probe-matrix-bare-half",
        "named_limit": None, "owner_lane": None, "next_proof": None,
    }


def build_rows():
    rows = []
    b02d = ["GG No/Yes", "GG No or GG Yes", "BTTS No or Yes",
            "GG No or Yes"]
    for index, text in enumerate(b02d, 1):
        rows.append(make_row(
            "B02d-%d" % index, text, "move_divergence_to_agreement_ban",
            "agreement_ban", "GG/NG", "absent",
            after=("ban", "ban", "ban"),
            before=("pass", "ban", "printed_from_probe")))
    adjacent = ["GG Yes/No", "BTTS No/Yes", "BTTS Yes/No",
                "GG Yes or No", "BTTS No or BTTS Yes"]
    for index, text in enumerate(adjacent, 1):
        rows.append(make_row(
            "A0%d" % index, text, "name_new_adjacent_shape",
            "agreement_ban", "GG/NG", "absent",
            after=("ban", "ban", "ban"),
            before=("pass", "ban", "printed_from_probe")))
    for suffix, text in (("YesNo", "Yes/No"), ("NoYes", "No/Yes")):
        row = make_row(
            "BH1-" + suffix, text, "name_new_adjacent_shape",
            "bare_half_divergence_header_census_ban",
            "1st Half GG/NG", "present",
            after=("pass", "ban", "printed_from_probe"))
        row["downside"] = (
            "this disposition can block a half sequence that the "
            "recorded register decision treats as lawful, because the "
            "native judge and the census either-judge rule close the "
            "board path even while the register stays open")
        rows.append(row)
    for suffix, text in (("YesNo", "Yes/No"), ("NoYes", "No/Yes")):
        rows.append(make_row(
            "BH2-" + suffix, text, "add_exact_shape_to_banned_list",
            "full_time_cell_ban", "GG/NG", "absent",
            after=("ban", "ban", "ban"),
            separation=separation_proof()))
    return rows


def build_bundle():
    shape_bytes = ("\n".join(SHAPE_TEXTS) + "\n").encode()
    rows = build_rows()
    probe_bytes = {}
    for row in rows:
        probe_bytes[row["probe_reference"]["probe_row_id"]] = {
            "input": row.pop("_probe_in"),
            "output": row.pop("_probe_out"),
        }
        row["probe_reference"]["shape_list_sha256"] = sha(shape_bytes)
    header = {
        "record_id": "syn571-record",
        "record_version": 2,
        "supersedes": {"record_id": "syn571-record",
                       "record_sha256": "0" * 64},
        "census_generation_state": "bound",
        "census_generation": "syn571-generation",
        "slot_head_commit": HEAD,
        "slot_tree": TREE,
        "origin_readback": {
            "fresh_origin_main": HEAD,
            "readback_at": "2026-12-25T19:00:00+01:00",
            "ahead_count": 0, "behind_count": 0},
        "live_sync_state": "bound",
        "live_sync_proof": {"path": "syn571/live_sync.json",
                            "sha256": sha(b"syn571 live sync\n")},
        "module_hashes": [
            {"module_id": module_id,
             "path": "files/syn571_%s.py" % module_id,
             "sha256": sha(MODULE_BYTES[module_id])}
            for module_id in ("register", "native_slips",
                              "arbiter_card")],
        "copy_census": [
            {"copy_id": "copy-1", "path": "files/syn571_copy.py",
             "function_name": "banned_direction_copy",
             "parity_route": "delegates_to_register",
             "parity_test_id": None}],
        "shape_list": {"path": "syn571/shape_list.txt",
                       "entry_count": len(SHAPE_TEXTS),
                       "sha256": sha(shape_bytes)},
        "control_list": {"path": "syn571/control_list.txt",
                         "entry_count": 2,
                         "sha256": sha(CONTROL_BYTES)},
        "disposition_block": DISPOSITION,
        "disposition_sha256": sha(DISPOSITION.encode()),
        "header_quote": DISPOSITION,
        "header_quote_sha256": sha(DISPOSITION.encode()),
        "quote_equality_claim": "equal",
        "author_role": "record author",
        "probe_author_role": "probe author",
        "repair_author_role": "repair author",
        "evaluator_role": "independent evaluator",
        "evaluator_file_path": "files/amendment_evaluator.py",
        "evaluator_file_sha256": sha(evaluator_bytes()),
        "evaluator_schema_version": "amendment-record-1",
        # Independent pin, lane712: transcribed, never read back
        # from the tool, so a registry change fails here first.
        "ss_case_registry_sha256":
            "e23724c659327de0d1e1c33e0516fc4ac1b32b1dcdb77e1d0a8c16b9e"
            "698413a",
    }
    permission = {
        "state": "empty", "exact_words": None, "recorded_at": None,
        "shapes_named": [], "board_scope": None, "surfaces": [],
        "expiry_at": None, "expiry_event": None,
        "downside_read_back": None, "evidence_shown": None,
        "sentence_sha256": None, "append_only_record": None,
        "readback_confirmed": False, "readback_confirmed_at": None,
    }
    timing = {
        "amendment_recorded_at": "2026-12-25T19:00:00+01:00",
        "header_frozen_at": "2026-12-25T19:30:00+01:00",
        "held_execution_state": "not_started",
        "held_execution_started_at": None,
        "held_execution_finished_at": None,
        "held_count_declaration": {
            "exact_text": DECLARATION, "author_signed": True,
            "evaluator_signed": True,
            "signed_at": "2026-12-25T19:29:00+01:00"},
    }
    record = {
        "schema_version": "amendment-record-1",
        "header": header,
        "amendment_rows": rows,
        "permission_block": permission,
        "timing": timing,
        "verdict": {"family": "complete", "printed_line": ""},
        "record_sha256": "",
    }
    prior = copy.deepcopy(record)
    prior["header"]["record_version"] = 1
    prior["header"]["supersedes"] = None
    prior["timing"]["amendment_recorded_at"] = \
        "2026-12-25T18:00:00+01:00"
    prior["timing"]["header_frozen_at"] = "2026-12-25T18:10:00+01:00"
    prior["verdict"] = {"family": "", "printed_line": ""}
    prior["record_sha256"] = evaluator.record_sha256(prior)
    record["header"]["supersedes"]["record_sha256"] = \
        prior["record_sha256"]
    for row in record["amendment_rows"]:
        row["part4_expected_judge_results"][
            "expectation_source_record_sha256"] = prior["record_sha256"]
    record["verdict"]["printed_line"] = \
        evaluator.complete_verdict_line(record)
    record["record_sha256"] = evaluator.record_sha256(record)
    return {
        "synthetic": True,
        "record": record,
        "evidence": {
            "census_header_disposition": DISPOSITION,
            "census_binding_head": HEAD,
            "shape_list_bytes": shape_bytes,
            "control_list_bytes": CONTROL_BYTES,
            "module_bytes": dict(MODULE_BYTES),
            "copy_bytes": {"copy-1": b"syn571 copy bytes\n"},
            "probe_bytes": probe_bytes,
            "prior_records": [prior],
            "permission_record_bytes": None,
            "count_bearing": [],
            "control_results": {
                "C-LAW-1": {"register": "lawful", "native": "lawful"},
                "C-BAN-1": {"register": "banned", "native": "banned"},
            },
            "evaluator_file_bytes": evaluator_bytes(),
            "live_sync_proof_bytes": b"syn571 live sync\n",
            "record_was_signed": False,
            "detection_point": "pre_freeze",
            "judgement_at": "2026-12-25T20:00:00+01:00",
        },
    }


def resign(bundle):
    record = bundle["record"]
    header = record["header"]
    header["disposition_sha256"] = sha(
        header["disposition_block"].encode())
    header["header_quote_sha256"] = sha(header["header_quote"].encode())
    record["record_sha256"] = evaluator.record_sha256(record)


def judged(bundle, resign_record=True):
    """Evaluate, align the printed line with the derived line, retry.

    This mirrors a coordinator printing the derived line whole, so a
    mutation is judged on its own fault and not on stale printing.
    Hash and chain cases pass resign_record False.
    """
    result = evaluator.evaluate_amendment(bundle, allow_synthetic=True)
    if not resign_record or result.get("refusal"):
        return result
    for _ in range(3):
        record = bundle["record"]
        if record["verdict"]["printed_line"] == \
                result["derived_verdict_line"]:
            break
        record["verdict"]["family"] = result["derived_family"]
        record["verdict"]["printed_line"] = \
            result["derived_verdict_line"]
        resign(bundle)
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
    return result


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def shapes(result):
    return [finding["shape_id"] for finding in result["findings"]]


class BaselineTests(unittest.TestCase):
    def test_baseline_complete_exact_line_and_fixed_false(self):
        bundle = build_bundle()
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertFalse(result["refusal"])
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["derived_family"], "complete")
        self.assertTrue(result["printed_matches_derived"])
        self.assertEqual(
            result["derived_verdict_line"],
            bundle["record"]["verdict"]["printed_line"])
        self.assertIn("13 amendment rows each carrying six parts",
                      result["derived_verdict_line"])
        self.assertIn("grants no merge, no census pass, no "
                      "permission, and no halt lift",
                      result["derived_verdict_line"])
        for field in ("closes_issue_1", "census_pass",
                      "permission_granted", "halt_lift_granted"):
            self.assertIs(result[field], False)

    def test_synthetic_refused_without_allowance(self):
        result = evaluator.evaluate_amendment(build_bundle())
        self.assertTrue(result["refusal"])
        self.assertIn("synthetic_bundle_refused",
                      [e["code"] for e in result["errors"]])

    def test_token_rule(self):
        rule = "gg_outcome_tokens_1"
        self.assertEqual(evaluator.normalise_tokens("GG No/Yes", rule),
                         ["gg", "no", "yes"])
        self.assertEqual(
            evaluator.normalise_tokens("GG No or GG Yes", rule),
            ["gg", "no", "or", "gg", "yes"])
        self.assertEqual(evaluator.normalise_tokens("Yes/No", rule),
                         ["yes", "no"])
        with self.assertRaises(ValueError):
            evaluator.normalise_tokens("GG Yes", "unknown_rule")

    def test_canonical_hash_key_order_and_row_order(self):
        bundle = build_bundle()
        record = bundle["record"]
        reordered = json.loads(json.dumps(record, sort_keys=True))
        self.assertEqual(evaluator.record_sha256(record),
                         evaluator.record_sha256(reordered))
        swapped = copy.deepcopy(record)
        swapped["amendment_rows"] = list(
            reversed(swapped["amendment_rows"]))
        self.assertNotEqual(evaluator.record_sha256(record),
                            evaluator.record_sha256(swapped))


class StopShapeTests(unittest.TestCase):
    def mutate(self, change, resign_record=True):
        bundle = build_bundle()
        change(bundle)
        if resign_record:
            resign(bundle)
        return judged(bundle, resign_record=resign_record)

    def test_ss01_summary_quote_blocks(self):
        def change(bundle):
            bundle["record"]["header"]["header_quote"] = \
                "Disposition: PASS\n"
            bundle["record"]["header"]["quote_equality_claim"] = \
                "not_equal"
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "blocked")
        self.assertIn("SS01", shapes(result))
        detail = " ".join(f["detail"] for f in result["findings"])
        self.assertIn("PASS", detail)

    def test_ss02_blank_header_stopped_then_blocked(self):
        def change(bundle):
            bundle["record"]["header"]["record_id"] = ""
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS02", shapes(result))
        bundle = build_bundle()
        bundle["record"]["header"]["record_id"] = ""
        bundle["evidence"]["detection_point"] = "frozen"
        resign(bundle)
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "blocked")
        self.assertIn("SS02", shapes(result))

    def test_ss03_head_mismatch_blocks(self):
        def change(bundle):
            bundle["evidence"]["census_binding_head"] = "c" * 40
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "blocked")
        self.assertIn("SS03", shapes(result))

    def test_ss04_each_part_null_stops(self):
        parts = ["part1_exact_text", "part2_tokens",
                 "part3_binding_cells",
                 "part4_expected_judge_results", "part5_controls",
                 "part6_upstream_duty"]
        for part in parts:
            with self.subTest(part=part):
                def change(bundle, part=part):
                    bundle["record"]["amendment_rows"][0][part] = None
                result = self.mutate(change)
                self.assertEqual(result["derived_family"], "stopped")
                self.assertIn("SS04", shapes(result))
                fields = [f["field_path"] for f in result["findings"]]
                self.assertTrue(any(part in f for f in fields))

    def test_ss04_probe_not_run_is_own_state(self):
        def change(bundle):
            probe = bundle["record"]["amendment_rows"][0][
                "probe_reference"]
            probe.update({
                "state": "not_run", "run_at": None,
                "input_sha256": None, "output_sha256": None,
                "head_commit": None, "shape_list_sha256": None,
                "denominator": None, "verdict_word": None,
                "not_run_reason": "probe harness unavailable"})
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("probe_not_run", codes(result))

    def test_ss05_probe_after_freeze_stopped_then_void(self):
        def change(bundle):
            bundle["record"]["amendment_rows"][0]["probe_reference"][
                "run_at"] = "2026-12-25T19:45:00+01:00"
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS05", shapes(result))
        bundle = build_bundle()
        change(bundle)
        timing = bundle["record"]["timing"]
        timing["held_execution_state"] = "started"
        timing["held_execution_started_at"] = \
            "2026-12-25T20:30:00+01:00"
        timing["held_count_declaration"]["exact_text"] = \
            DECLARATION.replace("not started", "started")
        resign(bundle)
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "void")
        self.assertIn("SS05", shapes(result))

    def test_ss05_expectation_timing_unproven(self):
        def change(bundle):
            part4 = bundle["record"]["amendment_rows"][0][
                "part4_expected_judge_results"]
            part4["expectation_source_record_id"] = None
            part4["expectation_source_record_sha256"] = None
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("expectation_timing_unproven", codes(result))

    def test_ss06_count_bearing_before_declaration_voids(self):
        def change(bundle):
            bundle["evidence"]["count_bearing"] = [{
                "path": "syn571/partial_scan.log",
                "at": "2026-12-25T19:00:00+01:00",
                "carries_count": True}]
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "void")
        self.assertIn("SS06", shapes(result))
        self.assertIn("Output bytes preserved",
                      result["derived_verdict_line"])

    def test_ss07_permission_inside_row(self):
        def change(bundle):
            bundle["record"]["amendment_rows"][0]["disposition"] = \
                "permitted_exception"
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS07", shapes(result))
        bundle = build_bundle()
        change(bundle)
        bundle["evidence"]["detection_point"] = "frozen"
        resign(bundle)
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "void")
        self.assertIn("SS07", shapes(result))

    def test_ss07_option_letter_records_nothing(self):
        def change(bundle):
            block = bundle["record"]["permission_block"]
            block.update({
                "state": "recorded", "exact_words": "A",
                "recorded_at": "2026-12-25T19:10:00+01:00",
                "shapes_named": [{"outcome_text": "GG No/Yes",
                                  "tokens": ["gg", "no", "yes"]}],
                "board_scope": "syn571 board",
                "surfaces": ["verdicts"],
                "expiry_at": "2026-12-29T23:59:00+01:00",
                "expiry_event": None,
                "downside_read_back": "No branch can win",
                "evidence_shown": "held count shown",
                "sentence_sha256": sha(b"A"),
                "append_only_record": {
                    "path": "syn571/permission.md",
                    "sha256": sha(b"record A here\n")},
                "readback_confirmed": True,
                "readback_confirmed_at": "2026-12-25T19:11:00+01:00"})
            bundle["evidence"]["permission_record_bytes"] = \
                b"record A here\n"
        result = self.mutate(change)
        self.assertIn("SS07", shapes(result))
        self.assertIs(result["permission_granted"], False)

    def test_ss08_cell_two_without_separation_stops(self):
        def change(bundle):
            for row in bundle["record"]["amendment_rows"]:
                if row["row_id"] == "BH2-YesNo":
                    row["separation_proof"] = None
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS08", shapes(result))

    def test_ss08_register_banning_half_cell_stealth(self):
        def change(bundle):
            for row in bundle["record"]["amendment_rows"]:
                if row["row_id"] == "BH1-YesNo":
                    for cell in row["part4_expected_judge_results"][
                            "cell_expectations"]:
                        if cell["cell_id"] == "c1":
                            cell["register_expected"] = "ban"
        result = self.mutate(change)
        self.assertIn("stealth_overturn", codes(result))

    def test_ss09_equal_timestamps(self):
        def change(bundle):
            bundle["record"]["amendment_rows"][0]["probe_reference"][
                "run_at"] = "2026-12-25T19:30:00+01:00"
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS09", shapes(result))
        bundle = build_bundle()
        timing = bundle["record"]["timing"]
        timing["held_execution_state"] = "started"
        timing["held_execution_started_at"] = \
            "2026-12-25T19:30:00+01:00"
        timing["held_count_declaration"]["exact_text"] = \
            DECLARATION.replace("not started", "started")
        resign(bundle)
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "void")
        self.assertIn("SS09", shapes(result))

    def test_ss10_hash_mismatch_blocks(self):
        bundle = build_bundle()
        bundle["record"]["header"]["shape_list"]["sha256"] = "d" * 64
        resign(bundle)
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "blocked")
        self.assertIn("SS10", shapes(result))

    def test_ss10_broken_chain_blocks(self):
        bundle = build_bundle()
        bundle["evidence"]["prior_records"][0]["header"][
            "record_id"] = "syn571-other"
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "blocked")
        self.assertIn("SS10", shapes(result))

    def test_ss11_lawful_control_banned_and_mirror(self):
        def change(bundle):
            bundle["evidence"]["control_results"]["C-LAW-1"][
                "register"] = "banned"
        result = self.mutate(change)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS11", shapes(result))
        bundle = build_bundle()
        bundle["evidence"]["control_results"]["C-BAN-1"][
            "native"] = "lawful"
        result = judged(bundle)
        self.assertIn("banned_control_passing", codes(result))

    def test_control_id_unclassified_never_guessed(self):
        # Lane712 exact prefixes: a loose prefix is not lawful, and
        # an unknown shape is named, never silently ignored.
        secret = "".join(map(chr, [115, 107, 45, 120, 121, 122, 57,
                                   45, 120, 121, 122, 57, 57, 57]))
        for control_id in ("C-LAWFUL-1", "C-XYZ-1", secret):
            bundle = build_bundle()
            bundle["evidence"]["control_results"][control_id] = {
                "register": "banned", "native": "banned"}
            result = judged(bundle)
            self.assertIn("control_id_unclassified", codes(result),
                          control_id)
            self.assertNotIn("lawful_control_banned", codes(result),
                             control_id)
            # Lane729: the unclassified finding withholds the raw
            # identifier; a secret used as one never echoes.
            self.assertNotIn(control_id, json.dumps(result))
            finding = [item for item in result["findings"]
                       if item["code"] == "control_id_unclassified"]
            self.assertIn("C-LAW-<digits>", finding[0]["detail"])
            self.assertIn("C-BAN-<digits>", finding[0]["detail"])

    def test_ss12_signed_record_edited_in_place(self):
        bundle = build_bundle()
        bundle["record"]["amendment_rows"][0]["downside"] = \
            "edited after signing"
        bundle["evidence"]["record_was_signed"] = True
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("SS12", shapes(result))
        bundle["evidence"]["detection_point"] = "executed"
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertEqual(result["derived_family"], "void")
        self.assertIn("SS12", shapes(result))


class KeyNameLocatorTests(unittest.TestCase):
    def test_key_name_locator_withheld(self):
        # Lane712: unknown and duplicate key names are withheld,
        # the parent path and a placeholder locate the fault.
        secret = "".join(map(chr, [115, 107, 45, 108, 105, 118, 101,
                                   45, 120, 121, 122, 57, 57, 57]))
        bundle = build_bundle()
        bundle["record"][secret] = 1
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertTrue(result["refusal"], result)
        self.assertIn("unknown_field",
                      [e["code"] for e in result["errors"]])
        self.assertIn("record.<unknown-key>",
                      [e["field_path"] for e in result["errors"]])
        self.assertNotIn(secret, json.dumps(result))
        dup = ('{"%s":1,"%s":2}' % (secret, secret)).encode()
        with self.assertRaises(evaluator.RefusalError) as caught:
            evaluator.strict_load_json_bytes(dup, "record")
        self.assertNotIn(secret, json.dumps(caught.exception.errors))
        with self.assertRaises(ValueError) as caught:
            evaluator.canonical_json_bytes({secret: 1.5})
        self.assertNotIn(secret, str(caught.exception))

    def test_duplicate_key_parent_path(self):
        # Lane729: the duplicate refusal locates the parent path;
        # known schema keys name exactly, other names withheld.
        cases = [
            (b'{"header":{"record_id":1,"record_id":2}}',
             "$.header.record_id"),
            (b'{"header":{"zz":1,"zz":2}}',
             "$.header.<duplicate-key>"),
            (b'{"amendment_rows":[{"row_id":1,"row_id":2}]}',
             "$.amendment_rows[0].row_id"),
            (b'{"zz":1,"zz":2}', "$.<duplicate-key>"),
        ]
        for data, locator in cases:
            with self.assertRaises(evaluator.RefusalError) as caught:
                evaluator.strict_load_json_bytes(data, "record")
            self.assertIn(
                locator, json.dumps(caught.exception.errors), locator)


class EvidenceUtf8Tests(unittest.TestCase):
    # Lane729: non-UTF-8 evidence bytes derive a named finding
    # with grants fixed false, never a traceback or raw bytes.
    def test_probe_output_not_utf8(self):
        bundle = build_bundle()
        row = bundle["record"]["amendment_rows"][0]
        probe_id = row["probe_reference"]["probe_row_id"]
        bad = b"shape=B02d \xff\xfe\n"
        bundle["evidence"]["probe_bytes"][probe_id]["output"] = bad
        row["probe_reference"]["output_sha256"] = sha(bad)
        result = judged(bundle)
        self.assertIn("probe_output_not_utf8", codes(result))
        self.assertEqual(result["derived_family"], "stopped")
        self.assertFalse(result["closes_issue_1"])
        self.assertFalse(result["permission_granted"])
        self.assertFalse(result["halt_lift_granted"])
        self.assertNotIn("\ufffd", json.dumps(result))

    def test_shape_and_control_list_not_utf8(self):
        for key, code in (("shape_list_bytes",
                           "shape_list_not_utf8"),
                          ("control_list_bytes",
                           "control_list_not_utf8")):
            bundle = build_bundle()
            bundle["evidence"][key] = b"entry \xff\n"
            result = judged(bundle)
            self.assertIn(code, codes(result), key)
            self.assertFalse(result["permission_granted"], key)
            self.assertNotIn("\ufffd", json.dumps(result), key)


class RobustnessTests(unittest.TestCase):
    def refusal_codes(self, change):
        bundle = build_bundle()
        change(bundle)
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertTrue(result["refusal"], result)
        return [e["code"] for e in result["errors"]]

    def test_schema_refusals(self):
        cases = [
            (lambda b: b["record"].update({"surprise": 1}),
             "unknown_field"),
            (lambda b: b["record"].pop("timing"), "missing_field"),
            (lambda b: b["record"]["header"].update(
                {"slot_head_commit": "not-a-commit"}),
             "malformed_commit"),
            (lambda b: b["record"]["timing"].update(
                {"header_frozen_at": "2026-12-25T19:30:00+02:00"}),
             "malformed_timestamp"),
            (lambda b: b["record"]["header"].update(
                {"evaluator_file_path": "files/other.py"}),
             "evaluator_file_path_mismatch"),
            (lambda b: b["record"]["amendment_rows"][0].update(
                {"disposition": "lawful"}), "unknown_enum"),
            (lambda b: b["record"]["header"].update(
                {"record_version": 2.0}), "wrong_type"),
            (lambda b: b["record"]["header"].update(
                {"record_id": None}), "forbidden_null"),
            (lambda b: b["record"]["permission_block"].update(
                {"exact_words": "filled in empty state"}),
             "conditional_null_wrong_state"),
        ]
        for change, code in cases:
            with self.subTest(code=code):
                self.assertIn(code, self.refusal_codes(change))

    def test_trailing_newline_exact_shapes_refuse_lane1838(self):
        # Lane1812 block: hash, commit, and timestamp patterns used
        # the dollar anchor, which matches before a final newline,
        # so each exact shape accepted a trailing newline at schema
        # level. Exact means whole string, nothing after.
        cases = [
            (lambda b: b["record"]["header"].update(
                {"slot_head_commit": HEAD + "\n"}),
             "malformed_commit"),
            (lambda b: b["record"]["header"]["shape_list"].update(
                {"sha256": "0" * 64 + "\n"}),
             "malformed_hash"),
            (lambda b: b["record"]["timing"].update(
                {"header_frozen_at":
                 "2026-12-25T19:30:00+01:00\n"}),
             "malformed_timestamp"),
        ]
        for change, code in cases:
            with self.subTest(code=code):
                self.assertIn(code, self.refusal_codes(change))

    def test_parse_wat_trailing_newline_named_shape_lane1838(self):
        with self.assertRaises(ValueError) as caught:
            evaluator.parse_wat_timestamp(
                "2026-12-25T19:30:00+01:00\n")
        self.assertIn("is not a Nigerian timestamp",
                      str(caught.exception))
        self.assertNotIn("unconverted", str(caught.exception))
        plain = evaluator.parse_wat_timestamp(
            "2026-12-25T19:30:00+01:00")
        self.assertEqual(plain.hour, 19)

    def test_newline_control_key_no_raw_newline_lane1838(self):
        bundle = build_bundle()
        bundle["evidence"]["control_results"]["C-LAW-1\n"] = {
            "register": "banned", "native": "banned"}
        result = judged(bundle)
        self.assertIn("control_id_unclassified", codes(result))
        self.assertNotIn("lawful_control_banned", codes(result))
        for finding in result["findings"]:
            self.assertNotIn("\n", finding["field_path"])
            self.assertNotIn("\n", finding["detail"])
        self.assertNotIn("C-LAW-1\n", json.dumps(result))

    def test_empty_record_and_sections_refuse_by_name(self):
        def empty_record(bundle):
            bundle["record"] = {}
        self.assertIn("missing_field",
                      self.refusal_codes(empty_record))
        for section in ("header", "permission_block", "timing",
                        "verdict"):
            with self.subTest(section=section):
                def empty_section(bundle, section=section):
                    bundle["record"][section] = {}
                self.assertIn("missing_field",
                              self.refusal_codes(empty_section))
        def empty_row(bundle):
            bundle["record"]["amendment_rows"] = [{}]
        self.assertIn("missing_field", self.refusal_codes(empty_row))

    def test_enum_error_never_echoes_found_value(self):
        probe = "".join(map(chr, [115, 107, 45])) + "x" * 24
        bundle = build_bundle()
        bundle["record"]["amendment_rows"][0]["disposition"] = probe
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertTrue(result["refusal"], result)
        self.assertIn("unknown_enum",
                      [e["code"] for e in result["errors"]])
        self.assertNotIn(probe, json.dumps(result))

    def test_strict_load_refusals(self):
        for data in (b'{"a": 1, "a": 2}', b'{"a": 1} trailing',
                     b'{"a": NaN}', b'not json'):
            with self.subTest(data=data):
                with self.assertRaises(evaluator.RefusalError):
                    evaluator.strict_load_json_bytes(data, "record")

    def test_role_overlap_stops_at_entry(self):
        bundle = build_bundle()
        bundle["record"]["header"]["evaluator_role"] = "record author"
        resign(bundle)
        result = judged(bundle)
        self.assertEqual(result["derived_family"], "stopped")
        self.assertIn("evaluator_role_overlap", codes(result))

    def test_copy_absent_marks_count_unproven(self):
        bundle = build_bundle()
        bundle["evidence"]["copy_bytes"] = {}
        result = judged(bundle)
        self.assertIn("copy_count_unproven", codes(result))
        self.assertNotEqual(result["derived_family"], "complete")

    def test_probe_denominator_unsupported(self):
        bundle = build_bundle()
        bundle["record"]["amendment_rows"][0]["probe_reference"][
            "denominator"]["total_executions"] = 99
        resign(bundle)
        result = judged(bundle)
        self.assertIn("probe_denominator_unsupported", codes(result))

    def test_printed_line_one_character_off(self):
        bundle = build_bundle()
        bundle["record"]["verdict"]["printed_line"] += "x"
        resign(bundle)
        result = evaluator.evaluate_amendment(
            bundle, allow_synthetic=True)
        self.assertIn("printed_verdict_mismatch", codes(result))
        self.assertFalse(result["printed_matches_derived"])

    def test_unnamed_thirteenth_shape(self):
        bundle = build_bundle()
        bundle["record"]["amendment_rows"][0]["part3_binding_cells"][
            "control_cell_id"] = "missing-cell"
        resign(bundle)
        result = judged(bundle)
        unnamed = [f for f in result["findings"]
                   if f["code"] == "control_cell_misnamed"]
        self.assertTrue(unnamed)
        self.assertIsNone(unnamed[0]["shape_id"])

    def test_import_boundary(self):
        source = Path(evaluator.__file__).read_text()
        for banned in ("import subprocess", "import socket",
                       "import os\n", "os.environ", "datetime.now",
                       "time.time", "urllib", "requests"):
            self.assertNotIn(banned, source)

    def test_wrapper_path_escape_and_output_equals_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "bundle.json"
            manifest.write_text(json.dumps({
                "artefacts": {"record": "../escape.json"},
                "context": {}}))
            with self.assertRaises(evaluator.RefusalError):
                evaluator.load_bundle(
                    manifest, root, root / "out.json")
            manifest.write_text(json.dumps({
                "artefacts": {"record": "bundle.json"},
                "context": {}}))
            with self.assertRaises(evaluator.RefusalError):
                evaluator.load_bundle(manifest, root, manifest)

    def test_wrapper_malformed_manifest_refuses_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out.json"
            cases = []
            cases.append(root / "absent-manifest.json")
            list_manifest = root / "list-manifest.json"
            list_manifest.write_text("[]")
            cases.append(list_manifest)
            list_artefacts = root / "list-artefacts.json"
            list_artefacts.write_text(json.dumps(
                {"artefacts": [], "context": {}}))
            cases.append(list_artefacts)
            list_context = root / "list-context.json"
            list_context.write_text(json.dumps(
                {"artefacts": {}, "context": []}))
            cases.append(list_context)
            for manifest in cases:
                with self.subTest(manifest=manifest.name):
                    with self.assertRaises(
                            evaluator.RefusalError) as caught:
                        evaluator.load_bundle(manifest, root, out)
                    self.assertIn(
                        "missing_input",
                        [e["code"] for e in caught.exception.errors])
                    self.assertFalse(out.exists())
                    self.assertEqual(evaluator.main([
                        "--bundle", str(manifest), "--root", str(root),
                        "--out", str(out)]), 2)
                    self.assertFalse(out.exists())

    def test_wrapper_empty_record_refuses_exit_two_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "record.json").write_text("{}")
            manifest = root / "bundle.json"
            manifest.write_text(json.dumps({
                "artefacts": {"record": "record.json"},
                "context": {}}))
            out = root / "out.json"
            self.assertEqual(evaluator.main([
                "--bundle", str(manifest), "--root", str(root),
                "--out", str(out)]), 2)
            self.assertFalse(out.exists())

    def test_compare_hash_maps_moved_byte(self):
        before = {"a.txt": "1" * 64}
        after = {"a.txt": "2" * 64}
        refusal = evaluator.compare_hash_maps(before, after)
        self.assertIsNotNone(refusal)
        self.assertIn("a.txt", refusal["detail"])
        self.assertIsNone(evaluator.compare_hash_maps(before, before))


class DepthGuardTests(unittest.TestCase):
    # Lane741: hostile nesting refuses by name in the strict
    # loader, the schema walk, the pure entry, and canonical
    # encoding. Depth counts nested containers.
    def nested_bytes(self, depth):
        return ("[" * depth + "1" + "]" * depth).encode()

    def nested_object(self, depth):
        root = current = {}
        for _ in range(depth - 1):
            child = {}
            current["a"] = child
            current = child
        return root

    def test_strict_load_depth_boundary(self):
        cap = reliance.MAX_NESTING_DEPTH
        value = evaluator.strict_load_json_bytes(
            self.nested_bytes(cap), "record")
        self.assertIsInstance(value, list)
        for depth in (cap + 1, 1200):
            with self.assertRaises(evaluator.RefusalError) as caught:
                evaluator.strict_load_json_bytes(
                    self.nested_bytes(depth), "record")
            self.assertEqual(
                [e["code"] for e in caught.exception.errors],
                ["nesting_too_deep"], depth)

    def test_deep_record_refuses_by_name_grants_false(self):
        record = self.nested_object(1200)
        errors = evaluator.validate_record_schema(record)
        self.assertIn("nesting_too_deep",
                      [e["code"] for e in errors])
        result = evaluator.evaluate_amendment(
            {"record": record, "evidence": {}})
        self.assertTrue(result["refusal"])
        self.assertIn("nesting_too_deep",
                      [e["code"] for e in result["errors"]])
        for grant in ("closes_issue_1", "census_pass",
                      "permission_granted", "halt_lift_granted"):
            self.assertFalse(result[grant], grant)

    def test_canonical_bytes_depth_boundary(self):
        cap = reliance.MAX_NESTING_DEPTH
        root = current = []
        for _ in range(cap - 1):
            child = []
            current.append(child)
            current = child
        current.append(1)
        self.assertTrue(evaluator.canonical_json_bytes(root))
        current.append([1])
        with self.assertRaises(reliance.NestingTooDeep):
            evaluator.canonical_json_bytes(root)

    def test_control_finding_length_class_not_exact(self):
        bundle = build_bundle()
        control_id = "C-XYZ-1234567"
        self.assertEqual(len(control_id), 13)
        bundle["evidence"]["control_results"][control_id] = {
            "register": "banned", "native": "banned"}
        result = judged(bundle)
        finding = [item for item in result["findings"]
                   if item["code"] == "control_id_unclassified"]
        self.assertEqual(len(finding), 1)
        self.assertIn("length class 9 to 16", finding[0]["detail"])
        self.assertNotIn("length 13", finding[0]["detail"])
        self.assertNotIn(control_id, json.dumps(result))


if __name__ == "__main__":
    unittest.main()
