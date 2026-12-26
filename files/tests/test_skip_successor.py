"""Skip successor proof, lane 1138, 26 December 2026 Nigerian time.

The skip register is an artefact, not a gate. This checker is the
successor shape: UNKNOWN is never truth, owner and evaluator stay
separate, flag currency is read at the settled head, and both flag
modes run on that one head. Synthetic and cached inputs only; no
suite run, board, booking, or delivery is claimed here.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import skip_successor  # noqa: E402

HEAD = "a986eff4" + "0" * 32
FLAGS = ["GOAT_PHASE1_NEW_FAMILIES", "GOAT_PHASE2_STORY_FIRST",
         "GOAT_PHASE3_EDGE_GATE", "GOAT_PHASE4_PRICE_BLIND_RANKING",
         "GOAT_PHASE5_VERIFIER_FOLDIN", "GOAT_PHASE7_OBJECTIVE",
         "GOAT_BATCHC_CORNERS_NB", "GOAT_D42_NON_SENIOR_EXCLUSION"]


def clean_record():
    return {
        "schema": "skip-successor-1",
        "board_date": "2026-12-26",
        "settled_head": HEAD,
        "producer": "lane-register",
        "owner": "lane-nightly-owner",
        "evaluator": "lane-nightly-evaluator",
        "expected_flags": list(FLAGS),
        "rows": [
            {"check_id": "check-alpha", "result": "skip",
             "reason": "fixture absent on this machine",
             "owner": "lane-owner-a", "evaluator": "lane-eval-a",
             "expiry": "2027-01-26"},
            {"check_id": "check-beta", "result": "pass",
             "reason": "ran and passed",
             "owner": "lane-owner-b", "evaluator": "lane-eval-b",
             "expiry": "2027-01-26"},
        ],
        "flag_currency": {
            "read_at_head": HEAD,
            "flags": {name: True for name in FLAGS},
        },
        "modes": {
            "flag_on": {"head": HEAD, "ran": 9555, "skipped": 33,
                        "real_exit": 0, "wrapper_exit": 0,
                        "strips": list(FLAGS)},
            "flag_off": {"head": HEAD, "ran": 9555, "skipped": 33,
                         "real_exit": 0, "wrapper_exit": 0,
                         "strips": list(FLAGS)},
        },
    }


def codes(record):
    result = skip_successor.judge(record)
    return result, [finding["code"] for finding in result["findings"]]


class SkipSuccessorTest(unittest.TestCase):
    def test_clean_baseline_passes_same_caller(self):
        result, found = codes(clean_record())
        self.assertEqual(found, [])
        self.assertTrue(result["ok"])
        self.assertEqual(result["counts"],
                         {"total": 2, "pass": 1, "warn": 0, "skip": 1,
                          "unknown": 0, "fail": 0})
        self.assertFalse(result["grants"]["board"])
        self.assertFalse(result["grants"]["booking"])
        self.assertFalse(result["grants"]["delivery"])
        self.assertFalse(result["grants"]["halt_lift"])

    def test_unknown_rows_refuse_and_never_count_as_skip(self):
        record = clean_record()
        record["rows"] = [
            {"check_id": "check-%02d" % index, "result": "unknown",
             "reason": "owner and expiry not named",
             "owner": "UNKNOWN", "evaluator": "lane-eval",
             "expiry": "UNKNOWN"}
            for index in range(65)]
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("unknown_unjudged", found)
        self.assertIn("unknown_owner_or_expiry", found)
        self.assertEqual(result["counts"]["unknown"], 65)
        self.assertEqual(result["counts"]["skip"], 0)
        self.assertEqual(result["counts"]["pass"], 0)

    def test_real_register_rows_refuse_as_unknown(self):
        path = os.path.join(os.path.dirname(__file__), "..", "..",
                            "docs", "qa-skip-register.md")
        with open(path, encoding="utf-8") as handle:
            rows = skip_successor.rows_from_register(handle.read())
        self.assertGreaterEqual(len(rows), 65)
        record = clean_record()
        record["rows"] = rows
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("unknown_owner_or_expiry", found)
        self.assertEqual(result["counts"]["pass"], 0)

    def test_owner_equal_evaluator_refuses(self):
        record = clean_record()
        record["evaluator"] = record["owner"]
        _, found = codes(record)
        self.assertIn("owner_is_evaluator", found)

    def test_producer_equal_evaluator_refuses(self):
        record = clean_record()
        record["evaluator"] = record["producer"]
        _, found = codes(record)
        self.assertIn("producer_is_evaluator", found)

    def test_row_owner_equal_evaluator_refuses(self):
        record = clean_record()
        record["rows"][0]["evaluator"] = record["rows"][0]["owner"]
        _, found = codes(record)
        self.assertIn("row_owner_is_evaluator", found)

    def test_flag_currency_at_older_head_refuses(self):
        record = clean_record()
        record["flag_currency"]["read_at_head"] = "cd02258a" + "0" * 32
        _, found = codes(record)
        self.assertIn("flag_currency_stale_head", found)

    def test_flag_currency_missing_flag_refuses(self):
        record = clean_record()
        del record["flag_currency"]["flags"]["GOAT_PHASE5_VERIFIER_FOLDIN"]
        _, found = codes(record)
        self.assertIn("flag_currency_set_mismatch", found)

    def test_ninth_flag_after_the_fact_refuses(self):
        record = clean_record()
        record["flag_currency"]["flags"]["phase9"] = True
        _, found = codes(record)
        self.assertIn("flag_currency_set_mismatch", found)

    def test_modes_on_different_heads_refuse(self):
        record = clean_record()
        record["modes"]["flag_off"]["head"] = "cd02258a" + "0" * 32
        _, found = codes(record)
        self.assertIn("mode_head_mismatch", found)

    def test_mode_counts_differing_refuse(self):
        record = clean_record()
        record["modes"]["flag_off"]["skipped"] = 34
        _, found = codes(record)
        self.assertIn("mode_counts_differ", found)

    def test_wrapper_zero_beside_real_failure_refuses(self):
        record = clean_record()
        record["modes"]["flag_on"]["real_exit"] = 1
        _, found = codes(record)
        self.assertIn("wrapper_masks_real_exit", found)

    def test_expired_row_refuses_whole_record(self):
        record = clean_record()
        record["rows"][0]["expiry"] = "2026-12-25"
        _, found = codes(record)
        self.assertIn("row_expired", found)

    def test_boolean_count_never_counts(self):
        record = clean_record()
        record["modes"]["flag_on"]["ran"] = True
        _, found = codes(record)
        self.assertIn("mode_count_not_exact_int", found)

    def test_extra_field_refuses(self):
        record = copy.deepcopy(clean_record())
        record["permission"] = True
        _, found = codes(record)
        self.assertIn("record_fields_mismatch", found)


class ReviewBlockerTest(unittest.TestCase):
    """Lane 1141 findings, each reproduced there by probe."""

    def test_fail_row_never_clean(self):
        record = clean_record()
        record["rows"][1]["result"] = "fail"
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("row_failed", found)
        self.assertEqual(result["counts"]["fail"], 1)

    def test_warn_row_never_clean(self):
        record = clean_record()
        record["rows"][1]["result"] = "warn"
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("row_warned", found)

    def test_producer_equal_owner_refuses(self):
        record = clean_record()
        record["producer"] = record["owner"]
        _, found = codes(record)
        self.assertIn("producer_is_owner", found)

    def test_role_case_and_spacing_variants_refuse(self):
        for variant in ("LANE-NIGHTLY-OWNER", "lane-nightly-owner ",
                        " lane-nightly-owner"):
            record = clean_record()
            record["evaluator"] = variant
            _, found = codes(record)
            self.assertIn("owner_is_evaluator", found, variant)

    def test_row_evaluator_unknown_or_blank_refuses(self):
        for variant in ("UNKNOWN", "", "  ", "TBD"):
            record = clean_record()
            record["rows"][0]["evaluator"] = variant
            _, found = codes(record)
            self.assertIn("row_evaluator_unset", found, repr(variant))

    def test_placeholder_owner_variants_refuse(self):
        variants = ("UNKNOWN.", "(UNKNOWN)", "UNKNOWN owner", "TBD",
                    "N/A", "none", "lane-280", "\u200bUNKNOWN",
                    "unknown-owner", "[tbd]")
        for variant in variants:
            record = clean_record()
            record["rows"][0]["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("unknown_owner_or_expiry", found, variant)

    def test_blank_check_id_and_reason_refuse(self):
        record = clean_record()
        record["rows"][0]["check_id"] = "  "
        _, found = codes(record)
        self.assertIn("row_check_id_unset", found)
        record = clean_record()
        record["rows"][0]["reason"] = ""
        _, found = codes(record)
        self.assertIn("row_reason_unset", found)

    def test_duplicate_check_id_spacing_variant_refuses(self):
        record = clean_record()
        record["rows"][1]["check_id"] = "check-alpha "
        _, found = codes(record)
        self.assertIn("row_duplicate", found)

    def test_empty_modes_refuse(self):
        record = clean_record()
        for mode in record["modes"].values():
            mode["ran"] = 0
            mode["skipped"] = 0
        _, found = codes(record)
        self.assertIn("mode_ran_zero", found)

    def test_every_test_skipped_refuses(self):
        record = clean_record()
        for mode in record["modes"].values():
            mode["skipped"] = mode["ran"]
        _, found = codes(record)
        self.assertIn("mode_all_skipped", found)

    def test_strips_bound_to_expected_flags(self):
        for strips in ([], ["nonsense"], list(reversed(FLAGS))):
            record = clean_record()
            for mode in record["modes"].values():
                mode["strips"] = list(strips)
            _, found = codes(record)
            self.assertIn("mode_strips_mismatch", found, repr(strips))

    def test_expected_flags_must_be_canonical_set(self):
        record = clean_record()
        record["expected_flags"] = ["GOAT_PHASE1_NEW_FAMILIES"]
        record["flag_currency"]["flags"] = {
            "GOAT_PHASE1_NEW_FAMILIES": True}
        for mode in record["modes"].values():
            mode["strips"] = ["GOAT_PHASE1_NEW_FAMILIES"]
        _, found = codes(record)
        self.assertIn("expected_flags_not_canonical", found)

    def test_hostile_unhashable_shapes_refuse_never_crash(self):
        record = clean_record()
        record["rows"][0]["check_id"] = ["check-alpha"]
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("row_check_id_unset", found)
        record = clean_record()
        record["expected_flags"] = [["GOAT_PHASE1_NEW_FAMILIES"]]
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("expected_flags_invalid", found)
        record = clean_record()
        record["modes"]["flag_on"]["strips"] = [["x"]]
        result, found = codes(record)
        self.assertFalse(result["ok"])
        self.assertIn("mode_strips_mismatch", found)

    def test_expiry_beyond_ninety_days_refuses(self):
        record = clean_record()
        record["rows"][0]["expiry"] = "9999-12-31"
        _, found = codes(record)
        self.assertIn("row_expiry_beyond_ninety_days", found)

    def test_parser_keeps_future_site_outside_files_and_app(self):
        text = ("| Skip site | Reason | Owner | Expiry | Unskip |\n"
                "| --- | --- | --- | --- | --- |\n"
                "| scripts/tool.py:10 | fixture absent | "
                "named-person | 2027-01-26 | fixture lands |\n")
        rows = skip_successor.rows_from_register(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["owner"], "named-person")


class SecondTokenPlaceholderTest(unittest.TestCase):
    """Lane 1161 finding: placeholder word in second position."""

    VARIANTS = ("owner UNKNOWN", "review pending",
                "UNKNOWN\u0301", "UNKNOW\u0301N",
                "U.N.K.N.O.W.N", "u.n.k.n.o.w.n",
                "team TBD lead", "owner to be named",
                "lead lane-280", "owner n/a")

    def test_header_identity_any_token_placeholder_refuses(self):
        for variant in self.VARIANTS:
            record = clean_record()
            record["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("role_unset", found, variant)
            self.assertFalse(any(result["grants"].values()), variant)

    def test_row_identity_any_token_placeholder_refuses(self):
        for variant in self.VARIANTS:
            record = clean_record()
            record["rows"][0]["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("unknown_owner_or_expiry", found, variant)
            record = clean_record()
            record["rows"][0]["evaluator"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("row_evaluator_unset", found, variant)
            record = clean_record()
            record["rows"][0]["check_id"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("row_check_id_unset", found, variant)

    def test_canonical_strips_combining_marks_for_separation(self):
        record = clean_record()
        record["evaluator"] = "lane-nightly-owner\u0301"
        _, found = codes(record)
        self.assertIn("owner_is_evaluator", found)

    def test_reason_keeps_first_token_judgement(self):
        record = clean_record()
        record["rows"][0]["reason"] = \
            "fixture absent on this machine, pending fix lands"
        result, found = codes(record)
        self.assertEqual(found, [])
        self.assertTrue(result["ok"])
        record = clean_record()
        record["rows"][0]["reason"] = "pending fixture fix"
        _, found = codes(record)
        self.assertIn("row_reason_unset", found)


class PlaceholderDressTest(unittest.TestCase):
    """Lane 1174 finding: placeholder in dotted, spaced-letter,
    or digit-suffix dress is the same nobody-assigned meaning."""

    VARIANTS = ("owner U.N.K.N.O.W.N", "lead u.n.k.n.o.w.n team",
                "owner u n k n o w n", "u n k n o w n lead",
                "team t b d lead", "TBD2", "unknown2",
                "owner TBD123", "team pending2 lead",
                "owner-unknown2", "none3 lead")

    def test_header_identity_placeholder_dress_refuses(self):
        for variant in self.VARIANTS:
            record = clean_record()
            record["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("role_unset", found, variant)
            self.assertFalse(any(result["grants"].values()), variant)

    def test_row_identity_placeholder_dress_refuses(self):
        for variant in self.VARIANTS:
            record = clean_record()
            record["rows"][0]["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("unknown_owner_or_expiry", found, variant)
            record = clean_record()
            record["rows"][0]["evaluator"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("row_evaluator_unset", found, variant)
            record = clean_record()
            record["rows"][0]["check_id"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("row_check_id_unset", found, variant)

    def test_lawful_substring_names_still_pass(self):
        for name in ("Unknownson", "Pendleton", "Nullman",
                     "Nonette", "Tbdawson", "Adaeze Okafor"):
            record = clean_record()
            record["owner"] = name
            result, found = codes(record)
            self.assertEqual(found, [], name)
            self.assertTrue(result["ok"], name)


class PhraseAndReasonDressTest(unittest.TestCase):
    """Lane 1191 finding: phrase placeholders wearing a digit
    suffix, and dressed placeholders opening reason text, are the
    same nobody-assigned meaning in different dress."""

    PHRASES = ("to be named2", "owner to be named2",
               "to be decided3", "team to be decided12 lead")

    def test_header_phrase_digit_suffix_refuses(self):
        for variant in self.PHRASES:
            record = clean_record()
            record["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("role_unset", found, variant)
            self.assertFalse(any(result["grants"].values()), variant)
            record = clean_record()
            record["evaluator"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("role_unset", found, variant)

    def test_row_phrase_digit_suffix_refuses(self):
        for variant in self.PHRASES:
            record = clean_record()
            record["rows"][0]["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("unknown_owner_or_expiry", found, variant)
            record = clean_record()
            record["rows"][0]["check_id"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("row_check_id_unset", found, variant)

    def test_reason_opening_dress_refuses(self):
        for reason in ("tbd2 awaiting fixture",
                       "unknown2 fixture absent",
                       "pending2 fixture",
                       "u n k n o w n fixture",
                       "to be named2 fixture"):
            record = clean_record()
            record["rows"][0]["reason"] = reason
            result, found = codes(record)
            self.assertFalse(result["ok"], reason)
            self.assertIn("row_reason_unset", found, reason)
            self.assertFalse(any(result["grants"].values()), reason)

    def test_lawful_reason_and_names_still_pass(self):
        for reason in ("fixture absent, pending fix lands",
                       "fixture absent, owner to be named later",
                       "a b c fixture absent on this machine"):
            record = clean_record()
            record["rows"][0]["reason"] = reason
            result, found = codes(record)
            self.assertEqual(found, [], reason)
            self.assertTrue(result["ok"], reason)
        for name in ("Unknownson", "Pendleton", "J R R Tolkien",
                     "Adaeze Okafor"):
            record = clean_record()
            record["owner"] = name
            result, found = codes(record)
            self.assertEqual(found, [], name)
            self.assertTrue(result["ok"], name)


class CombinedDressTest(unittest.TestCase):
    """Lane 1206 finding: spaced letters wearing a trailing
    digit on the final letter, and partial spacing inside a
    phrase, are the same nobody-assigned meaning worn together."""

    IDENTITY = ("t b d2", "u n k n o w n2", "owner t b d2",
                "team u n k n o w n2 lead", "p e n d i n g2",
                "owner t o be named", "owner to b e named",
                "owner n / a")

    def test_header_combined_dress_refuses(self):
        for variant in self.IDENTITY:
            record = clean_record()
            record["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("role_unset", found, variant)
            self.assertFalse(any(result["grants"].values()), variant)
            record = clean_record()
            record["evaluator"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("role_unset", found, variant)

    def test_row_combined_dress_refuses(self):
        for variant in self.IDENTITY:
            record = clean_record()
            record["rows"][0]["owner"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("unknown_owner_or_expiry", found, variant)
            record = clean_record()
            record["rows"][0]["check_id"] = variant
            result, found = codes(record)
            self.assertFalse(result["ok"], variant)
            self.assertIn("row_check_id_unset", found, variant)

    def test_reason_combined_dress_opening_refuses(self):
        for reason in ("t b d2 fixture",
                       "u n k n o w n2 fixture",
                       "p e n d i n g2 fixture",
                       "t o be named fixture",
                       "to b e named fixture",
                       "n / a fixture"):
            record = clean_record()
            record["rows"][0]["reason"] = reason
            result, found = codes(record)
            self.assertFalse(result["ok"], reason)
            self.assertIn("row_reason_unset", found, reason)
            self.assertFalse(any(result["grants"].values()), reason)

    def test_lawful_initials_and_names_still_pass(self):
        for reason in ("j r r fixture absent on this machine",
                       "fixture absent, t o be named later",
                       "a b2 fixture absent on this machine"):
            record = clean_record()
            record["rows"][0]["reason"] = reason
            result, found = codes(record)
            self.assertEqual(found, [], reason)
            self.assertTrue(result["ok"], reason)
        for name in ("Unknownson", "Pendleton", "Nullman",
                     "Nonette", "Tbdawson", "Adaeze Okafor",
                     "J R R Tolkien", "Unsettle", "Nonez",
                     "Pendington"):
            record = clean_record()
            record["owner"] = name
            result, found = codes(record)
            self.assertEqual(found, [], name)
            self.assertTrue(result["ok"], name)


if __name__ == "__main__":
    unittest.main()
