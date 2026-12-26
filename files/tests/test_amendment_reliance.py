"""Lane712 reliance settlement tests.

One shared definition for the probe denominator line convention,
the exact control identifier prefixes, the copied fixture constants,
and the validator naming decision. Hash pins below are independent
transcriptions: if a registry or constants block changes, these
tests fail until the change is reviewed and the pin is updated in
the open, instead of the fixture silently following the tool.
"""

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import amendment_evaluator as evaluator
import amendment_entry_registry_validator as validator
import amendment_reliance as reliance

SS_REGISTRY_SHA256_PIN = (
    "e23724c659327de0d1e1c33e0516fc4ac1b32b1dcdb77e1d0a8c16b9e698413a")
ENTRY_CONSTANTS_SHA256_PIN = (
    "e4ea21ad5ee5a862388b627353b8fb284dc9df3289de52d6e218fb8f9e310d94")


class DenominatorConventionTests(unittest.TestCase):
    def test_one_definition_named(self):
        self.assertEqual(reliance.PROBE_DENOMINATOR_CONVENTION,
                         "probe-denominator-lines-1")
        self.assertEqual(evaluator.PROBE_DENOMINATOR_CONVENTION,
                         reliance.PROBE_DENOMINATOR_CONVENTION)

    def test_recount_token_boundary(self):
        output = (
            b"shape=B02d cell=c1 judge=register result=ban\n"
            b"shape=B02d cell=c1 judge=native result=unjudged\n"
            b"xshape=B02d cell=c2 judge=native result=not_run\n"
            b"note shape= cell=c3 judge=native result=ban\n"
            b"\n"
            b"plain line with no markers\n")
        self.assertEqual(reliance.recount_probe_denominator(output), {
            "shape_executions": 2,
            "cell_executions": 4,
            "judge_executions": 4,
            "total_executions": 5,
            "unjudged_count": 1,
            "not_run_count": 1,
        })


class ControlPrefixTests(unittest.TestCase):
    def test_exact_prefixes(self):
        self.assertEqual(reliance.classify_control_id("C-LAW-1"),
                         "lawful")
        self.assertEqual(reliance.classify_control_id("C-BAN-12"),
                         "banned")
        for bad in ("C-LAWFUL-1", "C-BANNED-1", "C-LAW-", "C-LAW-x",
                    "C-XYZ-1", "law-1", "", None, 7):
            self.assertIsNone(reliance.classify_control_id(bad), bad)

    def test_trailing_newline_is_unclassified_lane1838(self):
        # Lane1812 block: the dollar anchor matched before a final
        # newline, so an identifier with a trailing newline read as
        # lawful or banned and echoed raw into findings. Exact means
        # whole string, nothing before or after.
        for bad in ("C-LAW-1\n", "C-BAN-2\n", "C-LAW-1\r\n",
                    "C-LAW-1\nforged line", "\nC-LAW-1"):
            self.assertIsNone(reliance.classify_control_id(bad),
                              repr(bad))
        self.assertEqual(reliance.classify_control_id("C-LAW-1"),
                         "lawful")
        self.assertEqual(reliance.classify_control_id("C-BAN-2"),
                         "banned")


class SingleSourceConstantsTests(unittest.TestCase):
    def test_validator_constants_are_the_shared_object(self):
        self.assertIs(validator.EXPECTED_CONSTANTS,
                      reliance.ENTRY_REGISTRY_CONSTANTS)
        self.assertEqual(reliance.entry_registry_constants_sha256(),
                         ENTRY_CONSTANTS_SHA256_PIN)

    def test_evaluator_registry_is_the_shared_object(self):
        self.assertIs(evaluator.SS_CASE_REGISTRY,
                      reliance.SS_CASE_REGISTRY)
        self.assertEqual(evaluator.ss_case_registry_sha256(),
                         SS_REGISTRY_SHA256_PIN)
        self.assertEqual(reliance.ss_case_registry_sha256(),
                         SS_REGISTRY_SHA256_PIN)


class NamingDecisionTests(unittest.TestCase):
    def test_names_decided_no_alias(self):
        self.assertEqual(
            reliance.ENTRY_REGISTRY_VALIDATOR_FILE,
            "files/amendment_entry_registry_validator.py")
        self.assertEqual(
            reliance.RESERVED_REGISTRY_VALIDATOR_FILE,
            "files/amendment_registry_validator.py")
        self.assertEqual(reliance.EVALUATOR_FILE,
                         "files/amendment_evaluator.py")
        reserved = (Path(__file__).resolve().parents[1]
                    / "amendment_registry_validator.py")
        self.assertFalse(reserved.exists(),
                         "reserved name must not exist as an alias")


class ProbeOutputUtf8Tests(unittest.TestCase):
    def test_recount_non_utf8_named_refusal(self):
        # Lane729: decode failure is a named refusal, never a bare
        # UnicodeDecodeError and never raw bytes echoed.
        with self.assertRaises(reliance.ProbeOutputNotUtf8) as caught:
            reliance.recount_probe_denominator(
                b"shape=B02d \xff\xfe\n")
        self.assertIn("probe-denominator-lines-1",
                      str(caught.exception))
        self.assertNotIn("\ufffd", str(caught.exception))


class DuplicateKeyPathTests(unittest.TestCase):
    # Lane729: the pairs hook receives no path, so a narrow scanner
    # tracks object nesting and key paths for duplicate locators.
    def test_nested_and_top_level_paths(self):
        self.assertEqual(
            reliance.duplicate_key_paths(
                '{"header":{"counts":1,"counts":2}}'),
            [(("header",), "counts")])
        self.assertEqual(
            reliance.duplicate_key_paths('{"a":1,"a":2}'),
            [((), "a")])
        self.assertEqual(
            reliance.duplicate_key_paths(
                '{"rows":[{"id":1},{"id":2,"id":3}]}'),
            [(("rows", 1), "id")])
        self.assertEqual(
            reliance.duplicate_key_paths('{"a":1,"b":{"a":2}}'), [])

    def test_escaped_keys_and_string_braces(self):
        self.assertEqual(
            reliance.duplicate_key_paths(
                '{"a\\u0062":1,"ab":2}'),
            [((), "ab")])
        self.assertEqual(
            reliance.duplicate_key_paths(
                '{"a":"}\\"{","a":1}'),
            [((), "a")])

    def test_malformed_after_duplicate_keeps_found_path(self):
        self.assertEqual(
            reliance.duplicate_key_paths('{"a":1,"a":2'),
            [((), "a")])
        self.assertEqual(reliance.duplicate_key_paths('not json'), [])


class DepthGuardTests(unittest.TestCase):
    # Lane741: one shared nesting cap. A real registry nests about
    # five deep and a record schema under ten, so the cap carries
    # wide headroom while staying far from the recursion limit.
    def test_cap_and_text_depth_boundary(self):
        cap = reliance.MAX_NESTING_DEPTH
        self.assertEqual(cap, 256)
        at_cap = "[" * cap + "1" + "]" * cap
        self.assertEqual(reliance.check_json_text_depth(at_cap), cap)
        for depth in (cap + 1, 1200):
            text = "[" * depth + "1" + "]" * depth
            with self.assertRaises(reliance.NestingTooDeep):
                reliance.check_json_text_depth(text)
        # Brackets inside strings, escaped quotes included, are
        # text and never nesting.
        self.assertEqual(
            reliance.check_json_text_depth(
                '{"a":"[[[\\"{{{"}'), 1)

    def test_value_depth_boundary_and_cycle(self):
        def nested(depth):
            root = current = []
            for _ in range(depth - 1):
                child = []
                current.append(child)
                current = child
            current.append(1)
            return root

        cap = reliance.MAX_NESTING_DEPTH
        self.assertEqual(reliance.check_value_depth(1), 0)
        self.assertEqual(reliance.check_value_depth({"a": [1]}), 2)
        self.assertEqual(reliance.check_value_depth(nested(cap)), cap)
        with self.assertRaises(reliance.NestingTooDeep):
            reliance.check_value_depth(nested(cap + 1))
        with self.assertRaises(reliance.NestingTooDeep):
            reliance.check_value_depth(nested(1200))
        cyclic = []
        cyclic.append(cyclic)
        with self.assertRaises(reliance.NestingTooDeep):
            reliance.check_value_depth(cyclic)

    def test_duplicate_scanner_refuses_extreme_depth_by_name(self):
        text = "[" * 1200 + "1" + "]" * 1200
        with self.assertRaises(reliance.NestingTooDeep):
            reliance.duplicate_key_paths(text)


class SharedSubstructureTests(unittest.TestCase):
    # Lane773: a direct caller can hand over a shared graph, one
    # list referenced twice at each level. Parsed JSON cannot
    # share references, so only these direct shapes reach the
    # walks. Value checks must cost distinct containers, not
    # references, while marker paths, float order, depth
    # refusal, and encoded bytes stay exactly as before.

    def shared(self, levels):
        value = [1]
        for _ in range(levels):
            value = [value, value]
        return value

    def chain(self, depth, leaf=1):
        root = current = []
        for _ in range(depth - 1):
            child = []
            current.append(child)
            current = child
        current.append(leaf)
        return root

    def test_depth30_shared_doubling_checks_are_bounded(self):
        # 31 distinct containers, about a billion references.
        # Before lane773 each check visited once per reference
        # and did not finish; the boolean here is bounded time
        # with the exact height and empty findings preserved.
        value = self.shared(30)
        started = time.monotonic()
        self.assertEqual(reliance.check_value_depth(value), 31)
        errors = []
        validator._find_markers(value, "", errors)
        self.assertEqual(errors, [])
        self.assertIsNone(evaluator._reject_floats(value))
        self.assertLess(time.monotonic() - started, 5)

    def test_shared_graph_encodes_identical_bytes_and_hash(self):
        # Encoded bytes are the expanded value by construction,
        # so byte equality is probed at depth 12 against a tree
        # copy with no sharing. All three encoders and the
        # record hash must agree byte for byte.
        shared = self.shared(12)
        expanded = json.loads(json.dumps(shared))
        for encode in (reliance._canonical_json_bytes,
                       validator.canonical_registry_bytes,
                       evaluator.canonical_json_bytes):
            self.assertEqual(encode(shared), encode(expanded))
        self.assertEqual(
            evaluator.record_sha256(
                {"a": shared, "record_sha256": "stated"}),
            evaluator.record_sha256(
                {"a": expanded, "record_sha256": "stated"}))

    def test_shared_branch_passes_shallow_and_refuses_deep(self):
        # A shallow pass must never memoise as a deep pass: the
        # same branch object is lawful near the root and beyond
        # the cap under a deep parent, in all three walks.
        branch = self.chain(200)
        self.assertEqual(reliance.check_value_depth([branch]), 201)
        deep = branch
        for _ in range(100):
            deep = [deep]
        with self.assertRaises(reliance.NestingTooDeep):
            reliance.check_value_depth(deep)
        self.assertEqual(reliance.check_value_depth([branch]), 201)

        marker_branch = self.chain(
            10, validator._Marker("float_forbidden"))
        wrapper = marker_branch
        for _ in range(250):
            wrapper = [wrapper]
        errors = []
        validator._find_markers(
            {"a": marker_branch, "b": wrapper}, "", errors)
        self.assertEqual([e["code"] for e in errors],
                         ["float_forbidden", "nesting_too_deep"])

        float_branch = self.chain(10, 1.5)
        float_wrapper = float_branch
        for _ in range(250):
            float_wrapper = [float_wrapper]
        with self.assertRaises(reliance.NestingTooDeep):
            evaluator._reject_floats(
                {"b": float_wrapper, "a": float_branch})
        with self.assertRaisesRegex(ValueError, r"float at \$\."):
            evaluator._reject_floats(
                {"a": float_branch, "b": float_wrapper})

    def test_shared_marker_and_float_keep_occurrence_order(self):
        leaf = [validator._Marker("float_forbidden")]
        pair = [leaf, leaf]
        errors = []
        validator._find_markers([pair, pair], "", errors)
        self.assertEqual(
            [(e["code"], e["field"]) for e in errors],
            [("float_forbidden", path) for path in
             ("/0/0/0", "/0/1/0", "/1/0/0", "/1/1/0")])
        float_leaf = [1.5]
        with self.assertRaisesRegex(
                ValueError, r"float at \$\[0\]\[0\]$"):
            evaluator._reject_floats([float_leaf, float_leaf])

    def test_cycle_refuses_by_name_and_float_precedence_holds(self):
        cyclic = []
        cyclic.append(cyclic)
        for encode in (reliance._canonical_json_bytes,
                       validator.canonical_registry_bytes,
                       evaluator.canonical_json_bytes):
            with self.assertRaises(reliance.NestingTooDeep):
                encode(cyclic)
        with self.assertRaises(reliance.NestingTooDeep):
            evaluator.record_sha256({"a": cyclic})
        # Document order decides which named refusal comes
        # first, exactly as the per-reference walk decided.
        with self.assertRaisesRegex(ValueError, "float at"):
            evaluator._reject_floats([1.5, cyclic])
        with self.assertRaises(reliance.NestingTooDeep):
            evaluator._reject_floats([cyclic, 1.5])

    def test_mutation_between_calls_is_rejudged(self):
        # No cache survives a call: the same object mutated
        # between checks is judged as it now stands.
        value = [1]
        self.assertEqual(reliance.check_value_depth(value), 1)
        value.append(self.chain(300))
        with self.assertRaises(reliance.NestingTooDeep):
            reliance.check_value_depth(value)
        value.pop()
        self.assertEqual(reliance.check_value_depth(value), 1)

        floats = [1]
        self.assertIsNone(evaluator._reject_floats(floats))
        floats.append(1.5)
        with self.assertRaises(ValueError):
            evaluator._reject_floats(floats)
        floats.pop()
        self.assertIsNone(evaluator._reject_floats(floats))

        markers = [1]
        errors = []
        validator._find_markers(markers, "", errors)
        self.assertEqual(errors, [])
        markers.append(validator._Marker("float_forbidden"))
        validator._find_markers(markers, "", errors)
        self.assertEqual([e["code"] for e in errors],
                         ["float_forbidden"])
        markers.pop()
        errors = []
        validator._find_markers(markers, "", errors)
        self.assertEqual(errors, [])


class ControlLengthBucketTests(unittest.TestCase):
    # Lane741: the unclassified finding carries a coarse length
    # class, never the exact length, so no length oracle remains
    # beyond the class.
    def test_bucket_boundaries(self):
        cases = [
            (0, "empty"), (1, "1 to 8"), (8, "1 to 8"),
            (9, "9 to 16"), (16, "9 to 16"),
            (17, "17 to 32"), (32, "17 to 32"),
            (33, "33 to 64"), (64, "33 to 64"),
            (65, "65 to 128"), (128, "65 to 128"),
            (129, "over 128"), (5000, "over 128"),
        ]
        for length, label in cases:
            self.assertEqual(
                reliance.control_id_length_bucket("x" * length),
                label, length)
        self.assertEqual(
            reliance.control_id_length_bucket(None), "non-string")
        self.assertEqual(
            reliance.control_id_length_bucket(7), "non-string")


if __name__ == "__main__":
    unittest.main()
