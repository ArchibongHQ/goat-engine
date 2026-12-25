"""Fixture tests for the amendment entry registry validator.

Baseline A0 is synthetic and built in memory from lane 644 shape rules.
Each stop shape from lane 648 changes exactly one named thing. Unless
the shape targets canonical bytes or the external binding, the mutated
artefact is re-emitted canonically and the binding hash and byte count
are updated, so the named fault is the cause. The reviewer
transcription record stays extracted from the original A0, so a
softened delta is caught as transcription drift.
"""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import amendment_entry_registry_validator as validator
import amendment_reliance as reliance

FAMILIES = [
    ("P", 10), ("A", 22), ("S", 14), ("F", 20), ("B", 28), ("X", 16),
    ("M", 14), ("O", 14), ("G", 18), ("V", 18), ("C", 12),
]
SOURCE_BYTES = {630: b"lane 630 source packet bytes\n",
                636: b"lane 636 source packet bytes\n"}
EXPECTED_SOURCES = [
    {"lane": 630, "path": "lane630-amendment-registry-validator-entry.md",
     "byte_count": len(SOURCE_BYTES[630]),
     "sha256": hashlib.sha256(SOURCE_BYTES[630]).hexdigest()},
    {"lane": 636,
     "path": "lane636-amendment-registry-validator-entry-stops.md",
     "byte_count": len(SOURCE_BYTES[636]),
     "sha256": hashlib.sha256(SOURCE_BYTES[636]).hexdigest()},
]


def entry_row(entry_id):
    family = entry_id[0]
    number = int(entry_id[1:])
    if family == "P" and number <= 9:
        layer, exit_code, kind, repair = "REFUSAL", 2, None, "RA"
    elif family == "V":
        layer, exit_code, kind, repair = "VOID", 1, "void", "RE"
    elif family == "C":
        layer = "CONTROL"
        if entry_id == "C11":
            exit_code, kind, repair = 1, "stopped", "RA"
        else:
            exit_code, kind, repair = 0, "complete", "NONE"
    else:
        layer, exit_code, kind, repair = "STOPPED", 1, "stopped", "RA"
        if entry_id == "B28":
            repair = "RD"
        elif entry_id in ("M13", "M14"):
            repair = "RG"
        elif entry_id in ("M01", "M06", "M07", "M08", "M12"):
            repair = "RH"
    delta = "Synthetic delta for %s." % entry_id
    if entry_id == "S10":
        delta = ("External binding field ss_case_registry_sha256 stops "
                 "entry by field name.")
    if entry_id == "B06":
        delta = ("Missing transcription record is a judged finding, "
                 "not a wrapper stop.")
    return {"id": entry_id, "family": family, "delta": delta,
            "layer": layer, "exit_code": exit_code,
            "derived_kind": kind, "field": "field_%s" % entry_id.lower(),
            "repair_code": repair}


def build_a0():
    entries = []
    for family, total in FAMILIES:
        for number in range(1, total + 1):
            entries.append(entry_row("%s%02d" % (family, number)))
    counts = {
        "registry_rows": 186, "unique_identifiers": 186,
        "counted_executions": 186, "alias_rows": 0,
        "stop_void_shapes": 174, "refusal_rows": 9, "stopped_rows": 147,
        "void_rows": 18, "control_rows": 12, "control_complete_rows": 11,
        "control_stopped_rows": 1, "exit_0_rows": 11, "exit_1_rows": 166,
        "exit_2_rows": 9,
        "family_counts": {family: total for family, total in FAMILIES},
    }
    return {
        "header": {
            "schema_version": "amendment-entry-fixture-registry-1",
            "canonical_form": "canonical-json-1",
            "registry_revision": "lane636-registry-1",
            "baseline_id": "B0",
            "entry_schema_name": "amendment-registry-validator-entry-1",
            "separate_count_families": {
                "validator_fixture_rows": 94,
                "amendment_registry_counted_executions": 103,
                "amendment_registry_rows": 104,
                "manifest_modules_at_lane623_read": 51,
                "manifest_closure_at_lane623_read": 341,
            },
            "source_packets": copy.deepcopy(EXPECTED_SOURCES),
            "counts": counts,
        },
        # Shared single source, lane712: the fixture reads the
        # reliance constants, whose hash is pinned independently
        # in test_amendment_reliance, never the validator copy.
        "constants": copy.deepcopy(
            reliance.ENTRY_REGISTRY_CONSTANTS),
        "entries": entries,
    }


def transcription_of(obj):
    return {"reviewer_role": "independent reviewer",
            "compared_at_wat": "2026-12-25T20:05:00+01:00",
            "entries": {row["id"]: {key: row[key] for key in (
                "delta", "field", "layer", "exit_code", "derived_kind",
                "repair_code")} for row in obj["entries"]}}


def bundle_for(obj, artefact_bytes=None):
    if artefact_bytes is None:
        artefact_bytes = validator.canonical_registry_bytes(obj)
    return {
        "artefact_bytes": artefact_bytes,
        "source_bytes": dict(SOURCE_BYTES),
        "transcription": transcription_of(build_a0()),
        "binding": {
            "registry_schema": "amendment-entry-fixture-registry-1",
            "registry_revision": "lane636-registry-1",
            "amendment_entry_registry_sha256":
                hashlib.sha256(artefact_bytes).hexdigest(),
            "registry_byte_count": len(artefact_bytes),
            "lane636_source_sha256": EXPECTED_SOURCES[1]["sha256"],
            "bound_at_wat": "2026-12-25T20:05:00+01:00",
            "bound_by_role": "coordinator",
            "supersedes_amendment_entry_registry_sha256": None,
            "no_earlier_registry_statement":
                "No earlier entry registry exists.",
        },
        "rerun_scope": {"registry_rows": 186, "counted_executions": 186,
                        "scope": "all_rows"},
    }


def judge(bundle):
    return validator.validate_registry(
        bundle, expected_sources=EXPECTED_SOURCES)


def mutated(change):
    obj = build_a0()
    change(obj)
    return bundle_for(obj)


def by_id(obj, entry_id):
    return next(row for row in obj["entries"] if row["id"] == entry_id)


def codes(result):
    return [item["code"] for item in result["errors"] + result["findings"]]


def fields(result):
    return [item["field"] for item in result["errors"] + result["findings"]]


class ControlsTest(unittest.TestCase):
    def test_k01_to_k10_controls_pass(self):
        result = judge(bundle_for(build_a0()))
        self.assertEqual(result["exit_code"], 0, result)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["derived_counts"]["registry_rows"], 186)
        self.assertEqual(result["derived_counts"]["counted_executions"],
                         186)
        for grant in ("closes_issue_1", "entry_complete",
                      "code_start_granted", "census_pass",
                      "permission_granted", "narrowing_recorded",
                      "ruling_granted", "ship_permission",
                      "halt_lift_granted"):
            self.assertIs(result[grant], False, grant)

    def test_k02_builder_order_canonical_emission_passes(self):
        obj = build_a0()
        reordered = {"entries": obj["entries"],
                     "constants": obj["constants"],
                     "header": obj["header"]}
        self.assertEqual(judge(bundle_for(reordered))["exit_code"], 0)

    def test_k03_digits_inside_delta_pass(self):
        obj = build_a0()
        by_id(obj, "A01")["delta"] = "Counts 94 103 104 51 341 186 named."
        bundle = bundle_for(obj)
        bundle["transcription"] = transcription_of(obj)
        self.assertEqual(judge(bundle)["exit_code"], 0)

    def test_k08_separate_hash_contexts_pass(self):
        bundle = bundle_for(build_a0())
        other = hashlib.sha256(b"lane 612 artefact bytes\n").hexdigest()
        bundle["binding"]["separate_binding_contexts"] = {
            "lane612_amendment_registry": {
                "amendment_registry_sha256": other}}
        self.assertNotEqual(
            other,
            bundle["binding"]["amendment_entry_registry_sha256"])
        result = judge(bundle)
        self.assertEqual(result["exit_code"], 0, result)
        self.assertEqual(result["findings"], [])

    def test_k10_fault_wording_inside_deltas_passes(self):
        obj = build_a0()
        by_id(obj, "S10")["delta"] = (
            "Fault wording names ss_case_registry_sha256, copied "
            "manifest counts 51 and 341, a shipping caller, and "
            "equal signature times.")
        by_id(obj, "B28")["delta"] = (
            "Fault wording names copied manifest counts and a "
            "shipping caller beside equal signature times.")
        bundle = bundle_for(obj)
        bundle["transcription"] = transcription_of(obj)
        result = judge(bundle)
        self.assertEqual(result["exit_code"], 0, result)
        self.assertEqual(result["findings"], [])


class ParseRefusalsTest(unittest.TestCase):
    def assert_refusal(self, bundle, code):
        result = judge(bundle)
        self.assertEqual(result["exit_code"], 2, result)
        self.assertIn(code, codes(result))
        self.assertEqual(result["findings"], [])
        self.assertTrue(all(item["repair"] == "VA"
                            for item in result["errors"]))

    def raw(self, data):
        bundle = bundle_for(build_a0())
        bundle["artefact_bytes"] = data
        bundle["binding"]["amendment_entry_registry_sha256"] = \
            hashlib.sha256(data).hexdigest()
        bundle["binding"]["registry_byte_count"] = len(data)
        return bundle

    def test_p01_invalid_utf8(self):
        data = validator.canonical_registry_bytes(build_a0())
        self.assert_refusal(self.raw(data.replace(b"Synthetic", b"\xff", 1)),
                            "parse_invalid_utf8")

    def test_p02_duplicate_key(self):
        data = validator.canonical_registry_bytes(build_a0())
        text = data.decode()
        dup = text.replace('"header":', '"header":{}, "header":', 1)
        result = judge(self.raw(dup.encode()))
        self.assertEqual(result["exit_code"], 2)
        self.assertIn("duplicate_key", codes(result))
        # Lane729: a known schema key duplicate locates exactly.
        self.assertIn("/header", fields(result))

    def test_duplicate_key_parent_path(self):
        # Lane729: duplicate locators carry the parent path plus a
        # placeholder, or the exact known schema key name.
        cases = [
            (b'{"header":{"counts":{},"counts":{}}}\n',
             "/header/counts"),
            (b'{"header":{"zz":1,"zz":2}}\n',
             "/header/<duplicate-key>"),
            (b'{"entries":[{"id":1,"id":2}]}\n', "/entries/0/id"),
            (b'{"zz":1,"zz":2}\n', "/<duplicate-key>"),
        ]
        for data, field in cases:
            result = judge(self.raw(data))
            self.assertEqual(result["exit_code"], 2, field)
            self.assertIn("duplicate_key", codes(result), field)
            self.assertIn(field, fields(result), field)

    def test_key_name_locator_withheld(self):
        # Lane712 low disposition fixed, not accepted: a secret
        # used as a key name never appears in errors or findings.
        secret = "".join(map(chr, [115, 107, 45, 108, 105, 118, 101,
                                   45, 120, 121, 122, 57, 57, 57]))
        obj = build_a0()
        obj[secret] = 1
        result = judge(bundle_for(obj))
        self.assertIn("unknown_field", codes(result))
        self.assertIn("/<unknown-key>", fields(result))
        self.assertNotIn(secret, json.dumps(result))
        dup = ('{"%s":1,"%s":2}' % (secret, secret)).encode()
        result = judge(self.raw(dup))
        self.assertIn("duplicate_key", codes(result))
        self.assertNotIn(secret, json.dumps(result))
        marker = ('{"%s":1.5}\n' % secret).encode()
        result = judge(self.raw(marker))
        self.assertIn("float_forbidden", codes(result))
        self.assertNotIn(secret, json.dumps(result))

    def test_p03_trailing_bytes(self):
        data = validator.canonical_registry_bytes(build_a0()) + b" "
        self.assert_refusal(self.raw(data), "trailing_bytes")

    def test_p04_p05_newline(self):
        data = validator.canonical_registry_bytes(build_a0())
        self.assert_refusal(self.raw(data[:-1]),
                            "canonical_bytes_mismatch")
        self.assert_refusal(self.raw(data + b"\n"),
                            "canonical_bytes_mismatch")

    def test_p06_p07_p12_canonical_bytes(self):
        obj = build_a0()
        spaced = (json.dumps(obj, sort_keys=True,
                             separators=(", ", ": ")) + "\n").encode()
        self.assert_refusal(self.raw(spaced), "canonical_bytes_mismatch")
        unsorted = (json.dumps(obj, separators=(",", ":")) + "\n").encode()
        self.assert_refusal(self.raw(unsorted), "canonical_bytes_mismatch")
        canonical = validator.canonical_registry_bytes(obj)
        self.assert_refusal(self.raw(b" " + canonical),
                            "canonical_bytes_mismatch")

    def test_p08_escaped_slash(self):
        obj = build_a0()
        by_id(obj, "A01")["delta"] = "Path files/example named."
        bundle = bundle_for(obj)
        bundle["transcription"] = transcription_of(obj)
        data = bundle["artefact_bytes"].replace(
            b"files/example", b"files\\/example")
        bundle["artefact_bytes"] = data
        bundle["binding"]["amendment_entry_registry_sha256"] = \
            hashlib.sha256(data).hexdigest()
        bundle["binding"]["registry_byte_count"] = len(data)
        self.assert_refusal(bundle, "canonical_bytes_mismatch")

    def test_p09_float_and_p10_non_finite(self):
        data = validator.canonical_registry_bytes(build_a0())
        self.assert_refusal(
            self.raw(data.replace(b'"registry_rows":186',
                                  b'"registry_rows":186.0')),
            "float_forbidden")
        result = judge(self.raw(data.replace(b'"registry_rows":186',
                                             b'"registry_rows":NaN')))
        self.assertEqual(result["exit_code"], 2)
        self.assertIn("non_finite_number", codes(result))
        self.assertIn("/header/counts/registry_rows", fields(result))

    def test_p11_top_level_array(self):
        data = b"[" + validator.canonical_registry_bytes(build_a0())[:-1] \
            + b"]\n"
        self.assert_refusal(self.raw(data), "top_level_shape")

    def test_oversize_integer_token_refuses_by_name(self):
        data = validator.canonical_registry_bytes(build_a0())
        big = b"1" + b"0" * 5000
        result = judge(self.raw(data.replace(
            b'"registry_rows":186', b'"registry_rows":' + big)))
        self.assertEqual(result["exit_code"], 2, result)
        self.assertIn("parse_invalid_utf8", codes(result))
        self.assertEqual(result["findings"], [])

    def test_secret_shaped_identity_value_never_echoed(self):
        probe_value = "".join(map(chr, [115, 107, 45])) + "x" * 24
        result = judge(mutated(
            lambda o: o["header"].update(schema_version=probe_value)))
        self.assertEqual(result["exit_code"], 2, result)
        self.assertIn("identity_mismatch", codes(result))
        self.assertIn("/header/schema_version", fields(result))
        self.assertNotIn(probe_value, json.dumps(result))


class ShapeRefusalsTest(unittest.TestCase):
    def assert_shape(self, change, code, field=None):
        result = judge(mutated(change))
        self.assertEqual(result["exit_code"], 2, result)
        self.assertIn(code, codes(result))
        if field:
            self.assertIn(field, fields(result))
        self.assertEqual(result["findings"], [])

    def test_s01_to_s32(self):
        cases = [
            ("S01", lambda o: o.pop("constants"),
             "missing_field", "/constants"),
            ("S02", lambda o: o.update(summary="pass"),
             "unknown_field", "/<unknown-key>"),
            ("S03", lambda o: o["header"].update(
                amendment_entry_registry_sha256="0" * 64),
             "unknown_field", "/header/<unknown-key>"),
            ("S04", lambda o: o["header"].update(
                schema_version="amendment-entry-fixture-registry-2"),
             "identity_mismatch", "/header/schema_version"),
            ("S05", lambda o: o["header"].update(
                canonical_form="canonical-json-2"),
             "identity_mismatch", "/header/canonical_form"),
            ("S06", lambda o: o["header"].update(
                registry_revision="lane644-registry-1"),
             "identity_mismatch", "/header/registry_revision"),
            ("S07", lambda o: o["header"].update(baseline_id="B1"),
             "identity_mismatch", "/header/baseline_id"),
            ("S08", lambda o: o["header"].update(
                entry_schema_name="amendment-registry-validator-entry-2"),
             "identity_mismatch", "/header/entry_schema_name"),
            ("S14", lambda o: o["header"].update(
                source_packets=o["header"]["source_packets"][:1]),
             "field_type_invalid", "/header/source_packets"),
            ("S15", lambda o: o["header"]["source_packets"][0].update(
                note="x"),
             "unknown_field", "/header/source_packets/0/<unknown-key>"),
            ("S16", lambda o: o["header"]["source_packets"][0].update(
                lane="630"),
             "field_type_invalid", "/header/source_packets/0/lane"),
            ("S17", lambda o: o["header"]["source_packets"][1].update(
                sha256=o["header"]["source_packets"][1]["sha256"][:-1]),
             "field_type_invalid", "/header/source_packets/1/sha256"),
            ("S18", lambda o: o["constants"].pop("alias_map"),
             "missing_field", "/constants/alias_map"),
            ("S19", lambda o: o["constants"].update(
                alias_map={"C11": "A01"}),
             "field_type_invalid", "/constants/alias_map"),
            ("S20", lambda o: o["constants"].update(baseline_id="B1"),
             "identity_mismatch", "/constants/baseline_id"),
            ("S21", lambda o: o["constants"].update(pass_flag=True),
             "unknown_field", "/constants/<unknown-key>"),
            ("S22", lambda o: o.update(
                entries={row["id"]: row for row in o["entries"]}),
             "field_type_invalid", "/entries"),
            ("S23", lambda o: by_id(o, "P01").pop("delta"),
             "missing_field", "/entries/0/delta"),
            ("S24", lambda o: by_id(o, "C11").update(alias_of="A01"),
             "unknown_field", None),
            ("S25", lambda o: by_id(o, "P01").update(counted=1),
             "unknown_field", "/entries/0/<unknown-key>"),
            ("S26", lambda o: by_id(o, "P01").update(delta=""),
             "field_type_invalid", "/entries/0/delta"),
            ("S27", lambda o: by_id(o, "P01").update(family="p"),
             "enum_invalid", "/entries/0/family"),
            ("S28", lambda o: by_id(o, "P01").update(layer="STOP"),
             "enum_invalid", "/entries/0/layer"),
            ("S29", lambda o: by_id(o, "P01").update(exit_code=True),
             "field_type_invalid", "/entries/0/exit_code"),
            ("S30", lambda o: by_id(o, "P01").update(exit_code=3),
             "field_type_invalid", "/entries/0/exit_code"),
            ("S31", lambda o: by_id(o, "P01").update(
                derived_kind="passed"),
             "enum_invalid", "/entries/0/derived_kind"),
            ("S32", lambda o: by_id(o, "P01").update(repair_code="RZ"),
             "enum_invalid", "/entries/0/repair_code"),
        ]
        for shape, change, code, field in cases:
            with self.subTest(shape=shape):
                self.assert_shape(change, code, field)
        families = [
            ("validator_fixture_rows", "S09"),
            ("amendment_registry_counted_executions", "S10"),
            ("amendment_registry_rows", "S11"),
            ("manifest_modules_at_lane623_read", "S12"),
            ("manifest_closure_at_lane623_read", "S13"),
        ]
        for name, shape in families:
            with self.subTest(shape=shape):
                self.assert_shape(
                    lambda o, n=name: o["header"][
                        "separate_count_families"].update({n: 186}),
                    "identity_mismatch",
                    "/header/separate_count_families/%s" % name)


class FindingsTest(unittest.TestCase):
    def assert_finding(self, bundle, code, field_part=None):
        result = judge(bundle)
        self.assertEqual(result["exit_code"], 1, result)
        self.assertIn(code, codes(result))
        self.assertEqual(result["errors"], [])
        self.assertTrue(all(item["repair"] == "VB"
                            for item in result["findings"]), result)
        if field_part:
            self.assertTrue(any(field_part in field
                                for field in fields(result)), result)
        return result

    def test_x01_to_x03_sequence(self):
        def swap(obj):
            obj["entries"][0], obj["entries"][1] = \
                obj["entries"][1], obj["entries"][0]
        self.assert_finding(mutated(swap), "sequence_mismatch", "/entries")
        self.assert_finding(
            mutated(lambda o: by_id(o, "A03").update(id="A02")),
            "sequence_mismatch")
        self.assert_finding(
            mutated(lambda o: by_id(o, "C12").update(id="C13")),
            "sequence_mismatch")

    def test_x04_to_x12_counts(self):
        changes = [
            ("registry_rows", 185), ("counted_executions", 94),
            ("refusal_rows", 10), ("stopped_rows", 146),
            ("void_rows", 19), ("control_rows", 11),
            ("exit_1_rows", 165),
        ]
        for name, value in changes:
            with self.subTest(count=name):
                self.assert_finding(
                    mutated(lambda o, n=name, v=value:
                            o["header"]["counts"].update({n: v})),
                    "count_mismatch", "/header/counts/%s" % name)
        result = self.assert_finding(
            mutated(lambda o: o["header"]["counts"].update(alias_rows=1)),
            "count_mismatch", "/header/counts/alias_rows")
        self.assertIn("alias_mismatch", codes(result))
        self.assert_finding(
            mutated(lambda o: o["header"]["counts"][
                "family_counts"].update(B=27)),
            "count_mismatch", "/header/counts/family_counts/B")

    def test_x13_to_x19_boundary(self):
        cases = [
            ("P10", {"layer": "REFUSAL"}), ("P01", {"layer": "STOPPED"}),
            ("C11", {"layer": "STOPPED"}), ("C11", {"exit_code": 0}),
            ("C01", {"exit_code": 1}), ("V16", {"layer": "STOPPED"}),
            ("G14", {"layer": "CONTROL"}),
        ]
        for entry_id, change in cases:
            with self.subTest(entry=entry_id, change=change):
                self.assert_finding(
                    mutated(lambda o, i=entry_id, c=change:
                            by_id(o, i).update(c)),
                    "boundary_outcome_mismatch", entry_id)

    def test_x20_to_x25_cross_field(self):
        cases = [("V01", "RA"), ("B28", "RA"), ("M13", "RA"),
                 ("M01", "RA"), ("C01", "RA")]
        for entry_id, repair in cases:
            with self.subTest(entry=entry_id):
                self.assert_finding(
                    mutated(lambda o, i=entry_id, r=repair:
                            by_id(o, i).update(repair_code=r)),
                    "cross_field_mismatch", entry_id)
        self.assert_finding(
            mutated(lambda o: by_id(o, "P01").update(family="A")),
            "cross_field_mismatch", "P01")

    def test_x26_x30_transcription_and_x27_to_x29_constants(self):
        self.assert_finding(
            mutated(lambda o: by_id(o, "S10").update(
                delta="ss_case_registry_sha256 is the lawful field.")),
            "transcription_mismatch", "S10")

        def swap_rules(obj):
            rules = obj["constants"]["construction_rules"]
            rules[0], rules[1] = rules[1], rules[0]
        self.assert_finding(mutated(swap_rules), "constants_mismatch",
                            "/constants/construction_rules")
        self.assert_finding(
            mutated(lambda o: o["constants"]["repair_codes"].pop("RH")),
            "constants_mismatch", "/constants/repair_codes")
        self.assert_finding(
            mutated(lambda o: o["constants"]["layer_exit_map"][
                "STOPPED"].update(exit_code=2)),
            "constants_mismatch", "/constants/layer_exit_map")
        self.assert_finding(
            mutated(lambda o: by_id(o, "B06").update(
                delta="Missing transcription record stops at wrapper.")),
            "transcription_mismatch", "B06")


class BundleFindingsTest(unittest.TestCase):
    def assert_finding(self, bundle, code, field_part=None):
        result = judge(bundle)
        self.assertEqual(result["exit_code"], 1, result)
        self.assertIn(code, codes(result))
        self.assertEqual(result["errors"], [])
        self.assertTrue(all(item["repair"] == "VB"
                            for item in result["findings"]), result)
        if field_part:
            self.assertTrue(any(field_part in field
                                for field in fields(result)), result)
        return result

    def test_b01_b02_sources(self):
        bundle = bundle_for(build_a0())
        bundle["source_bytes"][630] = b"changed byte\n"
        self.assert_finding(bundle, "source_hash_mismatch", "630")
        bundle = bundle_for(build_a0())
        bundle["source_bytes"][636] = None
        self.assert_finding(bundle, "source_missing", "636")

    def test_b03_to_b05_header_sources(self):
        def change_hash(obj):
            packet = obj["header"]["source_packets"][0]
            packet["sha256"] = ("0" if packet["sha256"][0] != "0"
                                else "1") + packet["sha256"][1:]
        self.assert_finding(mutated(change_hash), "source_hash_mismatch",
                            "630")
        self.assert_finding(
            mutated(lambda o: o["header"].update(
                source_packets=list(reversed(
                    o["header"]["source_packets"])))),
            "sequence_mismatch", "/header/source_packets")
        self.assert_finding(
            mutated(lambda o: o["header"]["source_packets"][1].update(
                path=EXPECTED_SOURCES[0]["path"])),
            "source_hash_mismatch", "/header/source_packets/1/path")

    def test_b06_b07_transcription(self):
        bundle = bundle_for(build_a0())
        bundle["transcription"] = None
        self.assert_finding(bundle, "transcription_mismatch")
        bundle = bundle_for(build_a0())
        bundle["transcription"]["entries"]["S10"]["delta"] = "one word off"
        self.assert_finding(bundle, "transcription_mismatch", "S10")

    def test_b08_to_b14_binding(self):
        bundle = bundle_for(build_a0())
        bundle["binding"] = None
        self.assert_finding(bundle, "external_binding_mismatch")
        bundle = bundle_for(build_a0())
        digest = bundle["binding"]["amendment_entry_registry_sha256"]
        bundle["binding"]["amendment_entry_registry_sha256"] = \
            ("0" if digest[0] != "0" else "1") + digest[1:]
        self.assert_finding(bundle, "external_binding_mismatch",
                            "amendment_entry_registry_sha256")
        bundle = bundle_for(build_a0())
        bundle["binding"]["registry_byte_count"] += 1
        self.assert_finding(bundle, "external_binding_mismatch",
                            "registry_byte_count")
        bundle = bundle_for(build_a0())
        bundle["binding"]["amendment_registry_sha256"] = \
            bundle["binding"].pop("amendment_entry_registry_sha256")
        result = self.assert_finding(bundle, "external_binding_mismatch",
                                     "amendment_registry_sha256")
        self.assertTrue(any("conflat" in item["message"].lower()
                            for item in result["findings"]))
        bundle = bundle_for(build_a0())
        bundle["binding"]["amendment_entry_registry_sha256"] = \
            EXPECTED_SOURCES[1]["sha256"]
        self.assert_finding(bundle, "external_binding_mismatch",
                            "amendment_entry_registry_sha256")
        bundle = bundle_for(build_a0())
        bundle["binding"]["registry_revision"] = "lane636-registry-0"
        self.assert_finding(bundle, "external_binding_mismatch",
                            "registry_revision")
        bundle = bundle_for(build_a0())
        bundle["binding"].pop("no_earlier_registry_statement")
        self.assert_finding(
            bundle, "external_binding_mismatch",
            "supersedes_amendment_entry_registry_sha256")

    def test_b15_b16_rerun(self):
        bundle = bundle_for(build_a0())
        bundle["rerun_scope"] = {"registry_rows": 94,
                                 "counted_executions": 94,
                                 "scope": "all_rows"}
        self.assert_finding(bundle, "rerun_scope_mismatch")
        bundle = bundle_for(build_a0())
        bundle["rerun_scope"] = {"registry_rows": 186,
                                 "counted_executions": 186,
                                 "scope": "changed_rows_only"}
        self.assert_finding(bundle, "rerun_scope_mismatch")


class WrapperTest(unittest.TestCase):
    def test_wrapper_writes_only_output_and_refuses_input_path(self):
        obj = build_a0()
        bundle = bundle_for(obj)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "artefact.json").write_bytes(bundle["artefact_bytes"])
            (root / "lane630.md").write_bytes(SOURCE_BYTES[630])
            (root / "lane636.md").write_bytes(SOURCE_BYTES[636])
            (root / "transcription.json").write_text(
                json.dumps(bundle["transcription"]))
            (root / "binding.json").write_text(json.dumps(bundle["binding"]))
            (root / "rerun_scope.json").write_text(
                json.dumps(bundle["rerun_scope"]))
            out = root / "result.json"
            code = validator.main(
                ["--bundle-dir", str(root), "--out", str(out)],
                expected_sources=EXPECTED_SOURCES)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.read_text())["exit_code"], 0)
            code = validator.main(
                ["--bundle-dir", str(root),
                 "--out", str(root / "artefact.json")],
                expected_sources=EXPECTED_SOURCES)
            self.assertEqual(code, 2)

    def write_bundle(self, root):
        bundle = bundle_for(build_a0())
        (root / "artefact.json").write_bytes(bundle["artefact_bytes"])
        (root / "lane630.md").write_bytes(SOURCE_BYTES[630])
        (root / "lane636.md").write_bytes(SOURCE_BYTES[636])
        (root / "transcription.json").write_text(
            json.dumps(bundle["transcription"]))
        (root / "binding.json").write_text(json.dumps(bundle["binding"]))
        (root / "rerun_scope.json").write_text(
            json.dumps(bundle["rerun_scope"]))
        return bundle

    def test_wrapper_symlink_escape_refuses(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "bundle"
            root.mkdir()
            self.write_bundle(root)
            outside = Path(folder) / "outside.json"
            outside.write_text("sentinel\n")
            (root / "result.json").symlink_to(outside)
            code = validator.main(
                ["--bundle-dir", str(root),
                 "--out", str(root / "result.json")],
                expected_sources=EXPECTED_SOURCES)
            self.assertEqual(code, 2)
            self.assertEqual(outside.read_text(), "sentinel\n")

    def test_wrapper_relative_subfolder_output_refuses(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.write_bundle(root)
            code = validator.main(
                ["--bundle-dir", str(root),
                 "--out", "sub/result.json"],
                expected_sources=EXPECTED_SOURCES)
            self.assertEqual(code, 2)
            self.assertFalse((root / "result.json").exists())
            self.assertFalse((root / "sub" / "result.json").exists())

    def test_wrapper_malformed_bundle_json_refuses_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.write_bundle(root)
            (root / "binding.json").write_text("{not json")
            out = root / "result.json"
            code = validator.main(
                ["--bundle-dir", str(root), "--out", str(out)],
                expected_sources=EXPECTED_SOURCES)
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())

    def test_import_boundary(self):
        source = Path(validator.__file__).read_text()
        imports = [line for line in source.splitlines()
                   if line.startswith(("import ", "from "))]
        for banned in ("subprocess", "socket", "urllib", "os",
                       "requests"):
            self.assertFalse(
                any(banned in line for line in imports),
                "banned import %s in %r" % (banned, imports))
        for banned in ("eval(", "exec(", "environ[", "getenv"):
            self.assertNotIn(banned, source)


class DepthGuardTests(unittest.TestCase):
    # Lane741: hostile nesting refuses by name before the parser
    # or the marker walk can recurse into a crash. Depth counts
    # nested containers, root object included.
    def nested_bytes(self, depth):
        return ('{"a":' + "[" * (depth - 1) + "1"
                + "]" * (depth - 1) + "}\n").encode()

    def test_depth_at_cap_passes_parse(self):
        obj, errors = validator.strict_load_registry(
            self.nested_bytes(reliance.MAX_NESTING_DEPTH))
        self.assertEqual(errors, [])
        self.assertIsInstance(obj, dict)

    def test_depth_beyond_cap_refuses_by_name(self):
        for depth in (reliance.MAX_NESTING_DEPTH + 1, 1200):
            obj, errors = validator.strict_load_registry(
                self.nested_bytes(depth))
            self.assertIsNone(obj, depth)
            self.assertEqual([e["code"] for e in errors],
                             ["nesting_too_deep"], depth)

    def test_canonical_bytes_deep_object_refuses_by_name(self):
        root = current = []
        for _ in range(reliance.MAX_NESTING_DEPTH):
            child = []
            current.append(child)
            current = child
        with self.assertRaises(reliance.NestingTooDeep):
            validator.canonical_registry_bytes(root)


if __name__ == "__main__":
    unittest.main()
