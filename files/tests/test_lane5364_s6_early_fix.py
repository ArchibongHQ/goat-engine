"""Lane 5364 failing-first tests for the nine S6 blocker roots.

Roots 1 to 5 are the lane 5361 fresh review blockers. Roots 6 to 9
are the lane 5366 security review blockers. Every hostile shape here
passed, crashed, or echoed on tip da0cbfc6. Honest shapes stay clean.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import coordinator_report_gate as gate
import report_claim_linter as linter
from report_claim_linter import lint_report, main


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)
LAWFUL = STAGES + " Booking code AB12-CD34 is preserved exactly."


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def channel(text, **kwargs):
    return lint_report(text, profile="channel", **kwargs)


class EnumeratedStateFactsTest(unittest.TestCase):
    # Root 1: a mistyped state fact must refuse by name, never read
    # as no truth and switch its contradiction check off.
    def test_mistyped_state_variants_refuse_by_name(self):
        cases = (
            ("merged_scope", "Local"), ("merged_scope", "local "),
            ("merged_scope", "LOCAL"), ("merged_scope", "branch"),
            ("oracle_views", "Present_Not_Consumed"),
            ("oracle_views", "present-not-consumed"),
            ("oracle_views", "consumed"),
            ("three_odds_manifest", "Empty"),
            ("three_odds_manifest", "EMPTY"),
            ("three_odds_manifest", "present "),
            ("three_odds_manifest", "missing"),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError) as caught:
                    channel("Hello.", facts={key: value})
                self.assertIn(key, str(caught.exception))

    def test_honest_state_values_stay_lawful(self):
        honest = (
            {"merged_scope": "local"}, {"merged_scope": "main"},
            {"merged_scope": None},
            {"oracle_views": "present_not_consumed"},
            {"oracle_views": "present_consumed"},
            {"oracle_views": "absent"}, {"oracle_views": None},
            {"three_odds_manifest": "present"},
            {"three_odds_manifest": "empty"},
            {"three_odds_manifest": "null"},
            {"three_odds_manifest": ""},
            {"three_odds_manifest": None},
        )
        for facts in honest:
            with self.subTest(facts=facts):
                self.assertTrue(channel("Hello.", facts=facts)["ok"])

    def test_exact_local_state_still_contradicts_live_claim(self):
        result = channel("The board is live.",
                         facts={"merged_scope": "local"})
        self.assertIn("CONTRADICTION_LOCAL_NOT_LIVE", codes(result))


class GateWrapperFactsTest(unittest.TestCase):
    # Root 2: wrapper keys without a facts key must refuse. An
    # omitted facts key is not an explicitly empty mapping.
    def run_gate(self, facts_obj):
        with tempfile.TemporaryDirectory() as directory:
            draft_path = os.path.join(directory, "draft.md")
            facts_path = os.path.join(directory, "facts.json")
            with open(draft_path, "w", encoding="utf-8") as handle:
                handle.write(LAWFUL)
            raw = facts_obj if isinstance(facts_obj, str) \
                else json.dumps(facts_obj)
            with open(facts_path, "w", encoding="utf-8") as handle:
                handle.write(raw)
            return gate.run([draft_path, "--facts", facts_path])

    def test_wrapper_without_facts_key_refuses(self):
        for facts_obj in ({"expected_codes": ["AB12-CD34"]},
                          {"grants": {}},
                          {"expected_codes": [], "grants": {}}):
            with self.subTest(facts_obj=facts_obj):
                code, payload = self.run_gate(facts_obj)
                self.assertEqual(2, code)
                self.assertIn("facts",
                              payload["findings"][0]["detail"])

    def test_flat_empty_and_explicit_facts_stay_lawful(self):
        for facts_obj in ({}, {"facts": {}},
                          {"facts": {}, "expected_codes": ["AB12-CD34"]}):
            with self.subTest(facts_obj=facts_obj):
                code, payload = self.run_gate(facts_obj)
                self.assertEqual(0, code, payload)


class ModuleDocstringTest(unittest.TestCase):
    # Root 3: the module docstring must name the gate caller and
    # the current manifest boundary, not the stale unwired state.
    def test_docstring_names_gate_caller_and_recount(self):
        doc = linter.__doc__
        self.assertNotIn("not yet wired", doc)
        self.assertNotIn("393", doc)
        self.assertIn("coordinator_report_gate", doc)
        self.assertIn("404", doc)
        self.assertIn("recount", doc.lower())


class DirectBoundaryTest(unittest.TestCase):
    # Root 4: the direct checker boundary refuses hostile shapes
    # by name instead of coercing, crashing, or iterating them.
    def test_falsy_non_mapping_facts_refuse(self):
        for facts in ([], False, 0, ""):
            with self.subTest(facts=facts):
                with self.assertRaises(ValueError):
                    channel("Hello.", facts=facts)

    def test_non_text_input_refuses_by_name(self):
        for text in (None, 123, b"Hello.", ["Hello."]):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    channel(text)

    def test_expected_codes_shape_refuses(self):
        for expected in ("AB12-CD34", [""], [123], [None],
                         ["A" * 129], ["AB12"] * 51, 123):
            with self.subTest(expected=repr(expected)[:40]):
                with self.assertRaises(ValueError):
                    channel("Code AB12-CD34 here.",
                            expected_codes=expected)

    def test_honest_codes_shapes_stay_lawful(self):
        self.assertTrue(channel(
            "Code AB12-CD34 here.",
            expected_codes=("AB12-CD34",))["ok"])
        self.assertTrue(channel("Hello.", expected_codes=[])["ok"])
        self.assertTrue(channel("Hello.", expected_codes=None)["ok"])


class LinterCommandLineTest(unittest.TestCase):
    # Root 4, second surface: the linter command line interface is
    # bounded like the gate. No unbounded reads, no traceback, no
    # duplicate JSON keys, no unbounded code echo.
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exit_error:
                code = exit_error.code
        return code, out.getvalue(), err.getvalue()

    def write(self, directory, name, content):
        path = os.path.join(directory, name)
        mode = "wb" if isinstance(content, bytes) else "w"
        with open(path, mode) as handle:
            handle.write(content)
        return path

    def test_missing_file_refuses_without_traceback(self):
        code, _out, err = self.run_main(
            ["--profile", "channel", "/nonexistent/draft.md"])
        self.assertEqual(2, code)
        self.assertNotIn("Traceback", err)

    def test_duplicate_facts_keys_refuse(self):
        code, _out, err = self.run_main(
            ["--profile", "channel", os.devnull, "--facts-json",
             '{"live": false, "live": true}'])
        self.assertEqual(2, code)
        self.assertIn("duplicate", err)

    def test_non_object_facts_refuse(self):
        code, _out, _err = self.run_main(
            ["--profile", "channel", os.devnull,
             "--facts-json", "[1, 2]"])
        self.assertEqual(2, code)

    def test_oversized_facts_json_refuses(self):
        raw = '{"live": false, "pad": "' + "x" * 70000 + '"}'
        code, _out, err = self.run_main(
            ["--profile", "channel", os.devnull,
             "--facts-json", raw])
        self.assertEqual(2, code)
        self.assertLess(len(err), 1000)

    def test_oversized_draft_file_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory, "draft.md",
                              "x" * (1024 * 1024 + 1))
            code, _out, _err = self.run_main(
                ["--profile", "channel", path])
        self.assertEqual(2, code)

    def test_oversized_standard_input_refuses(self):
        fake_stdin = io.TextIOWrapper(
            io.BytesIO(b"x" * (1024 * 1024 + 1)), encoding="utf-8")
        with mock.patch.object(sys, "stdin", fake_stdin):
            code, _out, _err = self.run_main(["--profile", "channel"])
        self.assertEqual(2, code)

    def test_huge_code_argument_refuses_without_echo(self):
        huge = "Z" * 5000
        code, out, err = self.run_main(
            ["--profile", "channel", os.devnull, "--code", huge])
        self.assertEqual(2, code)
        self.assertNotIn(huge, out + err)
        self.assertLess(len(out + err), 1000)

    def test_missing_code_detail_never_echoes_code(self):
        result = channel("Hello.", expected_codes=["ZZ99-SECRET1"])
        self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))
        self.assertNotIn("ZZ99-SECRET1", json.dumps(result))


class UnknownKeyDetailTest(unittest.TestCase):
    # Root 5: unknown key refusal detail stays bounded and names
    # the total, however many tiny keys the facts file carries.
    def run_gate_raw(self, raw):
        with tempfile.TemporaryDirectory() as directory:
            draft_path = os.path.join(directory, "draft.md")
            facts_path = os.path.join(directory, "facts.json")
            with open(draft_path, "w", encoding="utf-8") as handle:
                handle.write(LAWFUL)
            with open(facts_path, "w", encoding="utf-8") as handle:
                handle.write(raw)
            return gate.run([draft_path, "--facts", facts_path])

    def test_many_unknown_fact_keys_detail_bounded_with_total(self):
        facts = {"k%d" % index: True for index in range(3000)}
        raw = json.dumps({"facts": facts})
        self.assertLess(len(raw.encode()), gate.MAX_FACTS_BYTES)
        code, payload = self.run_gate_raw(raw)
        self.assertEqual(2, code)
        detail = payload["findings"][0]["detail"]
        self.assertLessEqual(len(detail), 300)
        self.assertIn("3000", detail)

    def test_many_unknown_wrapper_and_grant_keys_bounded(self):
        wrapper = {"facts": {}}
        wrapper.update({"w%d" % index: 1 for index in range(2000)})
        grants = {"facts": {}, "grants": {
            "g%d" % index: False for index in range(2000)}}
        for obj, total in ((wrapper, "2000"), (grants, "2000")):
            code, payload = self.run_gate_raw(json.dumps(obj))
            self.assertEqual(2, code)
            detail = payload["findings"][0]["detail"]
            self.assertLessEqual(len(detail), 300)
            self.assertIn(total, detail)


class ScanCopyLookalikeTest(unittest.TestCase):
    # Root 6: invisible and lookalike shapes must not evade the
    # listed scans. A scan copy is normalised; exact codes still
    # read the original text.
    def test_zero_width_split_claim_word_flags(self):
        result = channel("The board is li\u200bve.")
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_fullwidth_claim_word_flags(self):
        result = channel("The board is \uff4c\uff49\uff56\uff45.")
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_homoglyph_claim_word_flags(self):
        result = channel("The board is liv\u0435.")
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_fullwidth_shorthand_flags(self):
        result = channel("The \uff58\uff27 figure moved.")
        self.assertIn("SHORTHAND", codes(result))

    def test_fullwidth_stage_label_counts_as_stage(self):
        text = STAGES.replace("Live:", "\uff2c\uff49\uff56\uff45:")
        result = lint_report(text, facts={})
        self.assertNotIn("MISSING_STAGE_FIELD", codes(result))

    def test_dash_lookalikes_flag_as_banned_dash(self):
        for char in ("\u2010", "\u2011", "\u2043", "\u2053",
                     "\u2e3a", "\ufe58", "\uff0d", "\u1806"):
            with self.subTest(char=hex(ord(char))):
                result = channel("Hello " + char + " world.")
                self.assertIn("BANNED_DASH", codes(result))

    def test_honest_accented_and_decomposed_text_stays_clean(self):
        result = channel("Caf\u00e9 r\u00e9sum\u00e9, na\u00efve, "
                         "decomposed cafe\u0301 beside it.")
        self.assertTrue(result["ok"], result)


class ControlFormatBidiTest(unittest.TestCase):
    # Root 7: control, format and bidi characters refuse by name
    # with counts only, never echoed into the answer.
    def test_hostile_character_classes_refuse_without_echo(self):
        cases = ("\x1b[31mHello.", "Hello \u202e world.",
                 "Hello \u2060 world.", "Hello \ufeff world.",
                 "Hello \u00ad world.", "Hello \x07 world.")
        for text in cases:
            with self.subTest(text=repr(text)):
                result = channel(text)
                self.assertFalse(result["ok"])
                self.assertIn("CONTROL_OR_FORMAT_CHARACTERS",
                              codes(result))
                rendered = json.dumps(result, ensure_ascii=False)
                for char in text:
                    if ord(char) < 32 or char in (
                            "\u202e", "\u2060", "\ufeff", "\u00ad"):
                        self.assertNotIn(char, rendered)

    def test_honest_punctuation_accents_and_emoji_stay_clean(self):
        result = channel(
            "Caf\u00e9, well played \U0001f389 family "
            "\U0001f468\u200d\U0001f469\u200d\U0001f467, "
            "tabs\tand lines\nstay ordinary.")
        self.assertTrue(result["ok"], result)


class ExactCodeBoundaryTest(unittest.TestCase):
    # Root 8: the exact code whole-token boundary is unicode
    # aware. A corrupted token is not the preserved code.
    def test_unicode_joined_code_is_not_preserved(self):
        cases = (
            "Code \u00e9AB12-CD34 here.",
            "Code AB12-CD34\u00e9 here.",
            "Code AB12-CD34\u0301 here.",
            "Code AB12-CD34\u200bX here.",
            "Code \u200bAB12-CD34 here.",
            "Code AB12-CD34\u2060 here.",
        )
        for text in cases:
            with self.subTest(text=repr(text)):
                result = channel(text, expected_codes=["AB12-CD34"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED",
                              codes(result))

    def test_honest_code_boundaries_stay_clean(self):
        cases = (
            "Code (AB12-CD34).", "Code [AB12-CD34] here.",
            "Code \"AB12-CD34\" here.", "Code: AB12-CD34\nNext line.",
            "AB12-CD34",
        )
        for text in cases:
            with self.subTest(text=text):
                result = channel(text, expected_codes=["AB12-CD34"])
                self.assertTrue(result["ok"], result)


class FindingsCapTest(unittest.TestCase):
    # Root 9: findings output is capped with the total named, so
    # a bounded draft cannot return an unbounded answer.
    def test_many_claim_sentences_cap_findings_with_total(self):
        text = " ".join(
            "Item %d is live." % index for index in range(500))
        result = channel(text)
        self.assertFalse(result["ok"])
        self.assertLessEqual(len(result["findings"]), 100)
        self.assertIn("FINDINGS_TRUNCATED", codes(result))
        detail = [finding["detail"] for finding in result["findings"]
                  if finding["code"] == "FINDINGS_TRUNCATED"][0]
        self.assertIn("500", detail)


if __name__ == "__main__":
    unittest.main()
