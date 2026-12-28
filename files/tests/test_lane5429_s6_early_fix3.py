"""Lane 5429 failing-first tests for the lane 5426 and 5401 blockers.

Every hostile shape here passed, crashed, escaped or ran unbounded
on head 7c263822, apart from the shapes fix2 already closed, which
are asserted here as regression guards and named in the packet.
Honest shapes stay clean.
"""

import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import coordinator_report_gate as gate
import report_claim_linter as linter
from report_claim_linter import lint_report


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def channel(text, **kwargs):
    return lint_report(text, profile="channel", **kwargs)


class ReplacementNoncharacterTest(unittest.TestCase):
    # Lane 5426 blocker 1: replacement and noncharacter shapes
    # split a claim word and join a code token clean.
    SHAPES = ("\ufffd", "\ufffe", "\uffff", "\ufdd0", "\ufdef",
              "\U0001fffe", "\U0010ffff")

    def test_split_claim_word_detected_or_refused(self):
        for char in self.SHAPES:
            with self.subTest(codepoint=hex(ord(char))):
                found = codes(channel("Board is li" + char + "ve."))
                self.assertTrue(
                    "CLAIM_WITHOUT_EVIDENCE" in found
                    or "CONTROL_OR_FORMAT_CHARACTERS" in found,
                    found)

    def test_code_joined_by_shape_not_preserved(self):
        for char in self.SHAPES:
            with self.subTest(codepoint=hex(ord(char))):
                result = channel("Code ABC123" + char + "XYZ.",
                                 expected_codes=["ABC123"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))

    def test_honest_punctuation_boundaries_clean(self):
        for text in ("Code (ABC123).", 'Code "ABC123".',
                     "Code ABC123\nNext."):
            result = channel(text, expected_codes=["ABC123"])
            self.assertNotIn("EXACT_CODE_NOT_PRESERVED", codes(result))


class NearDuplicateVerificationTest(unittest.TestCase):
    # Lane 5426 blocker 2: a respelled duplicate verification
    # sentence must not name its own lane claim.
    SENTENCE = ("Lane 9 reports fixed, coordinator verified the "
                "artefact at head abcdef1234.")

    def _lane_finding(self, text):
        result = lint_report(STAGES + " " + text, facts={},
                             profile="coordinator")
        return "LANE_CLAIM_UNVERIFIED" in codes(result)

    def test_single_sentence_flags(self):
        self.assertTrue(self._lane_finding(self.SENTENCE))

    def test_respelled_duplicates_flag_the_same(self):
        variants = (
            "Lane 9  reports fixed, coordinator verified the "
            "artefact at head abcdef1234.",
            "lane 9 reports fixed, coordinator verified the "
            "artefact at head abcdef1234.",
            "LANE 9 REPORTS FIXED, COORDINATOR VERIFIED THE "
            "ARTEFACT AT HEAD ABCDEF1234.",
        )
        for variant in variants:
            with self.subTest(variant=variant[:24]):
                self.assertTrue(
                    self._lane_finding(self.SENTENCE + " " + variant))

    def test_distinct_verification_sentence_still_escapes(self):
        distinct = ("Coordinator verified fixed in the artefact "
                    "at head abcdef1234.")
        self.assertFalse(
            self._lane_finding(self.SENTENCE + " " + distinct))


class DashLookalikeTest(unittest.TestCase):
    # Lane 5426 blocker 3 and lane 5401 blocker 1 dash shapes.
    SHAPES = (
        "\u02cd", "\u301c", "\u3030", "\uff5e", "\u201e", "\u201a",
        "\u058a", "\u05be", "\u2796", "\uffe3",
    )

    def test_dash_shapes_flagged(self):
        for char in self.SHAPES:
            with self.subTest(codepoint=hex(ord(char))):
                self.assertIn("BANNED_DASH",
                              codes(channel("Word" + char + "word.")))

    def test_hyphen_minus_lawful(self):
        self.assertNotIn("BANNED_DASH",
                         codes(channel("Well-known word.")))


class CombiningMarkAndC1Test(unittest.TestCase):
    # Lane 5401 blockers 1 and 2: combining acute on a claim
    # letter passes, and C1 controls pass whole.
    def test_combining_acute_claim_detected(self):
        for text in ("Board is li\u0301ve.", "Board is live\u0301.",
                     "Board is \u0301live."):
            with self.subTest(text=text):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(channel(text)))

    def test_honest_accented_text_clean(self):
        result = channel(
            "Cafe\u0301 note for the family "
            "\U0001f468\u200d\U0001f469\u200d\U0001f467 today.")
        self.assertTrue(result["ok"], codes(result))

    def test_c1_controls_refused_by_class(self):
        for char in ("\u0080", "\u0085", "\u009b", "\u009f"):
            with self.subTest(codepoint=hex(ord(char))):
                found = codes(channel("Hello " + char + "evil."))
                self.assertIn("CONTROL_OR_FORMAT_CHARACTERS", found)

    def test_tab_newline_emoji_joiner_lawful(self):
        result = channel(
            "Hello\tworld.\nFamily "
            "\U0001f468\u200d\U0001f469 note \u2764\ufe0f.")
        self.assertNotIn("CONTROL_OR_FORMAT_CHARACTERS",
                         codes(result))


class CodeBoundaryAndShapeTest(unittest.TestCase):
    # Lane 5401 blocker 3: middle dot joins a code token, and a
    # code carrying bidi or C1 shapes is accepted as lawful.
    def test_middle_dot_joined_code_not_preserved(self):
        for char in ("\u00b7", "\u0387", "\u2027", "\u30fb", "\uff65"):
            with self.subTest(codepoint=hex(ord(char))):
                result = channel("Code ABC123" + char + "XYZ.",
                                 expected_codes=["ABC123"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))

    def test_hostile_code_shapes_refused_by_length(self):
        for code in ("ABC\u202e123", "ABC\u009b123", "ABC\u0085123",
                     "ABC\u200b123", "ABC\ufffd123", "ABC\u2800123",
                     "ABC\u00b7123"):
            with self.subTest(code=ascii(code)):
                with self.assertRaises(ValueError) as caught:
                    channel("Code here.", expected_codes=[code])
                self.assertNotIn("ABC", str(caught.exception))
                with self.assertRaises(ValueError):
                    gate._check_codes([code])

    def test_honest_code_shapes_lawful(self):
        for code in ("ABC123", "AB12-CD34", "AB_12"):
            channel("Code " + code + " here.", expected_codes=[code])
            gate._check_codes([code])


class WorkAndOutputBoundTest(unittest.TestCase):
    # Lane 5401 blocker 4: quoted masking quadratic, duplicate
    # stage detail unbounded, direct text past the draft cap.
    def test_quote_dense_sentence_bounded(self):
        sentence = " ".join(['"live" is a claim word'] * 1000) + "."
        start = time.monotonic()
        channel(sentence)
        self.assertLess(time.monotonic() - start, 5.0)

    def test_duplicate_stage_detail_bounded(self):
        text = ("Recorded: yes " + "x" * 20000
                + ". Recorded: no. Built: no. Merged: no. "
                "Live: no. Delivered: no. Proven: no.")
        result = lint_report(text, facts={}, profile="coordinator")
        details = [finding["detail"] for finding in result["findings"]
                   if finding["code"]
                   == "DUPLICATE_STAGE_CONTRADICTION"]
        self.assertTrue(details, codes(result))
        for detail in details:
            self.assertLessEqual(len(detail), 300)

    def test_direct_text_past_cap_refused(self):
        with self.assertRaises(ValueError):
            channel("x" * (linter.MAX_DRAFT_BYTES + 1))
        with self.assertRaises(ValueError):
            channel("\u00e9" * (linter.MAX_DRAFT_BYTES // 2 + 1))

    def test_direct_text_at_cap_accepted(self):
        result = channel("x" * linter.MAX_DRAFT_BYTES)
        self.assertIn("ok", result)


class HostileShapeAndReadTest(unittest.TestCase):
    # Lane 5401 blocker 5: repr-raising fact values crash, and a
    # named pipe at a supplied path blocks the bounded reads.
    def test_repr_raising_fact_value_refused_by_name(self):
        class EvilRepr:
            def __repr__(self):
                raise RuntimeError("boom")

        class EvilStr(str):
            def __repr__(self):
                raise RuntimeError("boom")

        class EvilFloat(float):
            def __repr__(self):
                raise RuntimeError("boom")

        for facts in ({"merged_scope": EvilRepr()},
                      {"merged": EvilRepr()},
                      {"merged_scope": EvilStr("bogus")},
                      {"expected_goals_consumed": EvilFloat(-1.5)}):
            with self.subTest(facts=list(facts)):
                with self.assertRaises(ValueError):
                    channel("Hello.", facts=facts)

    def test_named_pipe_refused_not_blocking(self):
        with tempfile.TemporaryDirectory() as folder:
            pipe = os.path.join(folder, "draft.pipe")
            os.mkfifo(pipe)
            with self.assertRaises((ValueError, OSError)):
                linter._read_draft_bounded(pipe)
            with self.assertRaises((ValueError, OSError)):
                gate._read_bounded(pipe, gate.MAX_DRAFT_BYTES, "draft")

    def test_regular_file_reads_still_work(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "draft.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("Hello.")
            self.assertEqual("Hello.", linter._read_draft_bounded(path))
            self.assertEqual(
                "Hello.",
                gate._read_bounded(path, gate.MAX_DRAFT_BYTES, "draft"))


class ConfiguredAudienceTest(unittest.TestCase):
    # Rename decision, 28 December 2026: the recipient name
    # lives in the facts file, never in code. Generic roles are
    # the built in default. With a name supplied, named
    # recipient sentences flag exactly as the generic shapes
    # do. With no name supplied they read as generic text, the
    # named limit in code and packet.
    def test_named_recipient_flags_when_name_supplied(self):
        facts = {"delivered": False, "audience_names": ["Adaeze"]}
        for claim in (
                "The codes are with Adaeze at files/board.json.",
                "Adaeze has the codes at files/board.json.",
                "The codes reached Adaeze at files/board.json.",
                "The codes are in Adaeze's hand at files/board.json.",
                "Adaeze is holding the codes at files/board.json."):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts=facts)
                self.assertIn("CONTRADICTION_NOT_DELIVERED",
                              codes(result))

    def test_named_recipient_generic_without_name(self):
        result = lint_report(
            "The codes are with Adaeze at files/board.json. "
            + STAGES, facts={"delivered": False})
        self.assertNotIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_generic_recipient_flags_without_name(self):
        result = lint_report(
            "The codes are with the recipient at files/board.json. "
            + STAGES, facts={"delivered": False})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_hostile_audience_names_refuse(self):
        for names in ("Adaeze", [""], ["x" * 65], ["Ada\u202eeze"],
                      ["Adaeze"] * 21, [123], ["Adaeze;drop"]):
            with self.subTest(names=ascii(names)[:40]):
                with self.assertRaises(ValueError):
                    channel("Hello.", facts={"audience_names": names})

    def test_gate_accepts_audience_names_fact(self):
        facts, _codes, _grants = gate._parse_facts(
            '{"facts": {"delivered": false, '
            '"audience_names": ["Adaeze"]}}')
        self.assertEqual(["Adaeze"], facts["audience_names"])


if __name__ == "__main__":
    unittest.main()
