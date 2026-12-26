#!/usr/bin/env python3
"""Lane 688 xg-name-map-1: one canonical name map at the plumbing
boundary, used by every validated_xg_record caller."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aimode_validation as val  # noqa: E402
import aimode_xg  # noqa: E402
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"


def template(**over):
    row = {"team": "Alpha FC", "competition": "Test League",
           "season": "2026/27", "matches_sample": 12,
           "xg_for_per_match": 1.6, "xg_against_per_match": 1.0,
           "xg_for_total": 19.2, "xg_against_total": 12.0,
           "xg_basis": "expected_goals", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
    row.update(over)
    return row


def canonical(**over):
    row = {"team": "Alpha FC", "competition": "Test League",
           "season": "2026/27", "matches": 12,
           "xg_for": 1.6, "xg_against": 1.0,
           "metric_kind": "measured_xg", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
    row.update(over)
    return row


def validate(row):
    return gam.validated_xg_record(
        row, "Alpha FC", kickoff=DATE, competition="Test League",
        season="2026/27")


class NameMapShapes(unittest.TestCase):
    def test_version_named(self):
        self.assertEqual(gam.XG_NAME_MAP_VERSION, "xg-name-map-1")

    def test_direct_template_shape_accepts(self):
        payload, why = validate(template())
        self.assertIsNotNone(payload, why)
        self.assertEqual((payload["xgf"], payload["xga"],
                          payload["n"]), (1.6, 1.0, 12))
        # Accepted payload carries its metric proof, so a cache
        # round trip revalidates instead of flipping on itself.
        again, why = validate(payload)
        self.assertIsNotNone(again, why)

    def test_cache_and_fallback_canonical_shapes_accept(self):
        for row in (canonical(),
                    {"team": "Alpha FC", "competition": "Test League",
                     "season": "2026/27", "n": 12, "xgf": 1.6,
                     "xga": 1.0, "metric_kind": "measured_xg",
                     "as_of": "2026-12-23",
                     "source_urls": [
                         "https://footystats.org/clubs/alpha-fc"]},
                    {"record": canonical()}):
            payload, why = validate(row)
            self.assertIsNotNone(payload, (row, why))

    def test_parser_output_carries_metric_kind_and_totals(self):
        record, reasons = aimode_xg.parse_answer(template(), "Alpha FC")
        self.assertEqual(reasons, [])
        self.assertEqual(record["metric_kind"], "measured_xg")
        self.assertEqual(record["xg_for_total"], 19.2)
        self.assertEqual(record["xg_against_total"], 12.0)
        payload, why = validate(record)
        self.assertIsNotNone(payload, why)

    def test_totals_carried_and_judged(self):
        payload, why = validate(template(xg_for_total=40.0))
        self.assertIsNone(payload)
        self.assertIn("xg_for_total_inconsistent", why)


class NameMapConflicts(unittest.TestCase):
    def test_equal_duplicates_collapse(self):
        payload, why = validate(template(
            matches=12, n=12.0, xgf=1.6, xg_for=1.6,
            metric_kind="measured_xg"))
        self.assertIsNotNone(payload, why)

    def test_different_duplicates_quarantine_by_name(self):
        for over in ({"matches": 11}, {"xgf": 1.7},
                     {"xg_against": 0.9},
                     {"metric_kind": "goals_estimate"}):
            payload, why = validate(template(**over))
            self.assertIsNone(payload, over)
            self.assertIn("xg_name_conflict", why, over)

    def test_boolean_never_a_number(self):
        payload, why = validate(canonical(xg_for=True))
        self.assertIsNone(payload)
        self.assertIn("xg_for_missing", why)
        payload, why = validate(canonical(xgf=1.0, xg_for=True))
        self.assertIsNone(payload)
        self.assertIn("xg_name_conflict", why)

    def test_nan_and_inf_never_collapse(self):
        for bad in (math.nan, math.inf, -math.inf):
            payload, why = validate(canonical(xgf=bad, xg_for=bad))
            self.assertIsNone(payload)
            self.assertIn("xg_name_conflict", why)
            payload, why = validate(canonical(xg_for=bad))
            self.assertIsNone(payload)
            self.assertIn("xg_for_missing", why)

    def test_unparseable_beside_parseable_quarantines(self):
        payload, why = validate(canonical(xgf="1.6"))
        self.assertIsNone(payload)
        self.assertIn("xg_name_conflict", why)
        # A lone string stays unparseable, never silently coerced.
        payload, why = validate(canonical(xg_for="1.6"))
        self.assertIsNone(payload)
        self.assertIn("xg_for_missing", why)


class NameMapBasis(unittest.TestCase):
    def test_goals_basis_quarantines_never_consumes(self):
        for basis in ("goals_estimate", "goals", "goals_scored"):
            payload, why = validate(template(xg_basis=basis))
            self.assertIsNone(payload, basis)
            self.assertIn("goals_estimate_not_measured_xg", why)

    def test_unavailable_short_circuits_never_zero(self):
        payload, why = validate(template(
            xg_basis="unavailable", xg_for_per_match=None,
            xg_against_per_match=None, xg_for_total=None,
            xg_against_total=None))
        self.assertIsNone(payload)
        self.assertEqual(why, ["basis_unavailable_named"])
        # Even beside full numbers, unavailable never becomes data.
        payload, why = validate(template(xg_basis="unavailable"))
        self.assertIsNone(payload)
        self.assertIn("basis_unavailable_named", why)

    def test_unknown_basis_mismatch_missing_basis_missing(self):
        payload, why = validate(template(xg_basis="shots_model"))
        self.assertIsNone(payload)
        self.assertIn("metric_kind_mismatch", why)
        row = canonical()
        del row["metric_kind"]
        payload, why = validate(row)
        self.assertIsNone(payload)
        self.assertIn("metric_kind_missing", why)

    def test_legacy_row_without_metric_proof_flips(self):
        # Held replay flip, named: a cache-shaped row accepted
        # before the map quarantines until basis proof is carried.
        row = {"team": "Alpha FC", "xgf": 1.6, "xga": 1.0,
               "matches": 12, "competition": "Test League",
               "season": "2026/27", "as_of": "2026-12-23",
               "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
        payload, why = validate(row)
        self.assertIsNone(payload)
        self.assertIn("metric_kind_missing", why)


class ParserBasisAlignment(unittest.TestCase):
    """Lane709: parser basis spellings match the boundary set."""

    def test_every_boundary_measured_spelling_parses(self):
        for basis in ("expected_goals", "expected_goal", "xg",
                      "measured_xg", "measured_expected_goals",
                      "measured xG", "Measured Expected Goals"):
            record, reasons = aimode_xg.parse_answer(
                template(xg_basis=basis), "Alpha FC")
            self.assertEqual(reasons, [], basis)
            self.assertEqual(record["metric_kind"], "measured_xg",
                             basis)
            payload, why = validate(record)
            self.assertIsNotNone(payload, (basis, why))

    def test_metric_kind_and_basis_fields_carry_proof(self):
        for field in ("metric_kind", "basis"):
            row = template()
            del row["xg_basis"]
            row[field] = "measured_xg"
            record, reasons = aimode_xg.parse_answer(row, "Alpha FC")
            self.assertEqual(reasons, [], field)
            self.assertEqual(record["metric_kind"], "measured_xg",
                             field)

    def test_unknown_and_goals_basis_still_fail_closed(self):
        record, reasons = aimode_xg.parse_answer(
            template(xg_basis="shots_model"), "Alpha FC")
        self.assertIsNone(record)
        self.assertTrue(any("metric_kind_mismatch" in r
                            for r in reasons), reasons)
        for basis in ("goals_estimate", "goals_scored", "goals"):
            record, reasons = aimode_xg.parse_answer(
                template(xg_basis=basis), "Alpha FC")
            self.assertIsNone(record, basis)
            self.assertTrue(reasons, basis)

    def test_conflicting_basis_fields_quarantine(self):
        record, reasons = aimode_xg.parse_answer(
            template(metric_kind="goals_estimate"), "Alpha FC")
        self.assertIsNone(record)
        self.assertTrue(any("xg_name_conflict" in r
                            for r in reasons), reasons)

    def test_missing_basis_stays_legacy_no_proof_invented(self):
        row = template()
        del row["xg_basis"]
        record, reasons = aimode_xg.parse_answer(row, "Alpha FC")
        self.assertEqual(reasons, [])
        self.assertNotIn("metric_kind", record)
        payload, why = validate(record)
        self.assertIsNone(payload)
        self.assertIn("metric_kind_missing", why)

    def test_unavailable_spellings_named_unavailable(self):
        for basis in ("unavailable", "not_available", "no_data",
                      "not available"):
            record, reasons = aimode_xg.parse_answer(
                template(xg_basis=basis), "Alpha FC")
            self.assertIsNone(record, basis)
            self.assertTrue(reasons[0].startswith("unavailable"),
                            (basis, reasons))


class TotalsDuplicateSpellings(unittest.TestCase):
    """Lane709: duplicate totals spellings are conflict-judged."""

    def test_equal_totals_spellings_collapse(self):
        payload, why = validate(template(
            xgf_total=19.2, total_xg_for=19.2, xga_total=12,
            total_xg_against=12.0))
        self.assertIsNotNone(payload, why)
        self.assertEqual(payload["xg_for_total"], 19.2)
        self.assertEqual(payload["xg_against_total"], 12.0)

    def test_different_totals_spellings_quarantine_by_name(self):
        for over in ({"xgf_total": 20.0},
                     {"total_xg_for": 18.0},
                     {"xga_total": 13.0},
                     {"total_xg_against": 11.0},
                     {"xgf_total": True},
                     {"xgf_total": "19.2"}):
            payload, why = validate(template(**over))
            self.assertIsNone(payload, over)
            self.assertIn("xg_name_conflict", why, over)

    def test_lone_totals_spelling_carried_and_judged(self):
        row = template(xgf_total=19.2, xga_total=12.0)
        del row["xg_for_total"], row["xg_against_total"]
        payload, why = validate(row)
        self.assertIsNotNone(payload, why)
        self.assertEqual(payload["xg_for_total"], 19.2)
        # Totals still agree with per-match rates: a lone spelling
        # that disagrees quarantines under the totals check.
        row["xgf_total"] = 40.0
        payload, why = validate(row)
        self.assertIsNone(payload)
        self.assertIn("xg_for_total_inconsistent", why)


class TotalsNonNumericStated(unittest.TestCase):
    """Lane722: a stated non-numeric total refuses by name.

    Lane718 found a lone boolean or string total carried raw into
    the accepted payload because the validator totals check skipped
    non-numbers. A stated total that is not a finite number now
    quarantines as xg_for_total_not_numeric or
    xg_against_total_not_numeric, never coerced, never first-wins,
    and no accepted payload carries the raw value. A lone null
    stays lawful absence: the query template itself asks for a
    season total or null. A null stated beside a numeric spelling
    disagrees with that spelling and conflicts by name.
    """

    def test_lone_boolean_and_string_totals_refuse_by_name(self):
        for over in ({"xg_for_total": True},
                     {"xg_for_total": "19.2"},
                     {"xg_against_total": False},
                     {"xg_against_total": "12.0"}):
            payload, why = validate(template(**over))
            self.assertIsNone(payload, over)
            label = next(iter(over))
            self.assertIn("%s_not_numeric" % label, why, over)

    def test_lone_duplicate_spelling_non_numeric_refuses(self):
        for spelling, bad, label in (
                ("xgf_total", True, "xg_for_total"),
                ("xgf_total", "19.2", "xg_for_total"),
                ("total_xg_for", [19.2], "xg_for_total"),
                ("xg_for_season_total", {"value": 19.2},
                 "xg_for_total"),
                ("xga_total", True, "xg_against_total"),
                ("xga_total", "12.0", "xg_against_total"),
                ("total_xg_against", [12.0], "xg_against_total"),
                ("xg_against_season_total", {"value": 12.0},
                 "xg_against_total")):
            row = template()
            del row[label]
            row[spelling] = bad
            payload, why = validate(row)
            self.assertIsNone(payload, (spelling, bad))
            self.assertIn("%s_not_numeric" % label, why,
                          (spelling, bad))

    def test_non_numeric_beside_canonical_never_first_wins(self):
        for over, label in (({"xgf_total": True}, "xg_for_total"),
                            ({"xgf_total": "19.2"}, "xg_for_total"),
                            ({"xga_total": True},
                             "xg_against_total"),
                            ({"xga_total": "12.0"},
                             "xg_against_total")):
            payload, why = validate(template(**over))
            self.assertIsNone(payload, over)
            self.assertIn("xg_name_conflict", why, over)
            self.assertIn("%s_not_numeric" % label, why, over)

    def test_equal_non_numeric_duplicates_still_refuse(self):
        payload, why = validate(template(
            xg_for_total="19.2", xgf_total="19.2"))
        self.assertIsNone(payload)
        self.assertIn("xg_for_total_not_numeric", why)
        payload, why = validate(template(
            xg_against_total=True, xga_total=True))
        self.assertIsNone(payload)
        self.assertIn("xg_against_total_not_numeric", why)

    def test_non_finite_totals_refuse_by_name(self):
        for bad in (math.nan, math.inf, -math.inf):
            payload, why = validate(template(xg_for_total=bad))
            self.assertIsNone(payload, bad)
            self.assertIn("xg_for_total_not_numeric", why, bad)

    def test_null_beside_numeric_spelling_conflicts(self):
        payload, why = validate(template(xgf_total=None))
        self.assertIsNone(payload)
        self.assertIn("xg_name_conflict", why)
        row = template(xg_for_total=None, xgf_total=19.2)
        payload, why = validate(row)
        self.assertIsNone(payload)
        self.assertIn("xg_name_conflict", why)

    def test_lone_null_and_absent_totals_stay_lawful(self):
        payload, why = validate(template(
            xg_for_total=None, xg_against_total=None))
        self.assertIsNotNone(payload, why)
        self.assertNotIn("xg_for_total", payload)
        self.assertNotIn("xg_against_total", payload)
        row = template()
        del row["xg_for_total"], row["xg_against_total"]
        payload, why = validate(row)
        self.assertIsNotNone(payload, why)
        self.assertNotIn("xg_for_total", payload)
        self.assertNotIn("xg_against_total", payload)

    def test_validator_itself_refuses_stated_non_numeric_total(self):
        candidate = {"team": "Alpha FC",
                     "competition": "Test League",
                     "season": "2026/27", "matches": 12,
                     "xg_for": 1.6, "xg_against": 1.0,
                     "xg_for_total": "19.2",
                     "xg_against_total": True,
                     "metric_kind": "measured_xg",
                     "as_of": "2026-12-23",
                     "source_urls": [
                         "https://footystats.org/clubs/alpha-fc"]}
        verdict = val.validate_xg_record(
            candidate, expected_team="Alpha FC", kickoff=DATE,
            competition="Test League", season="2026/27")
        self.assertNotEqual(verdict["status"], "accepted")
        self.assertIsNone(verdict["payload"])
        self.assertIn("xg_for_total_not_numeric",
                      verdict["reasons"])
        self.assertIn("xg_against_total_not_numeric",
                      verdict["reasons"])


class ParserTotalsNeverCoerced(unittest.TestCase):
    """Lane737: the answer parser judges stated totals uncoerced.

    The canonical map and validator already refuse non-numeric
    totals by name. The parser must not coerce a string or
    boolean total into a number before that boundary, and
    duplicate-spelling totals in answer text must be visible
    and conflict-judged the same way.
    """

    def parse(self, row):
        return aimode_xg.parse_answer(row, "Alpha FC")

    def test_string_canonical_total_refuses_by_name(self):
        record, reasons = self.parse(template(xg_for_total="19.2"))
        self.assertIsNone(record)
        self.assertTrue(any("xg_for_total_not_numeric" in r
                            for r in reasons), reasons)

    def test_boolean_total_crafted_rate_refuses_by_name(self):
        record, reasons = self.parse(template(
            xg_for_per_match=0.083, xg_for_total=True))
        self.assertIsNone(record)
        self.assertTrue(any("xg_for_total_not_numeric" in r
                            for r in reasons), reasons)

    def test_non_numeric_total_shapes_refuse_by_name(self):
        for bad in ([19.2], {"total": 19.2}, math.nan, math.inf,
                    -math.inf):
            record, reasons = self.parse(template(xg_for_total=bad))
            self.assertIsNone(record, bad)
            self.assertTrue(any("xg_for_total_not_numeric" in r
                                for r in reasons), (bad, reasons))
        record, reasons = self.parse(template(
            xg_against_total="12.0"))
        self.assertIsNone(record)
        self.assertTrue(any("xg_against_total_not_numeric" in r
                            for r in reasons), reasons)

    def test_duplicate_spelling_total_visible_and_carried(self):
        row = template()
        del row["xg_for_total"]
        row["xgf_total"] = 19.2
        record, reasons = self.parse(row)
        self.assertEqual(reasons, [])
        self.assertEqual(record["xg_for_total"], 19.2)

    def test_duplicate_spelling_totals_conflict_judged(self):
        record, reasons = self.parse(template(xgf_total=25.0))
        self.assertIsNone(record)
        self.assertTrue(any("xg_name_conflict" in r
                            for r in reasons), reasons)
        record, reasons = self.parse(template(xgf_total=19.2))
        self.assertEqual(reasons, [])
        self.assertEqual(record["xg_for_total"], 19.2)

    def test_non_numeric_beside_numeric_reports_both_names(self):
        record, reasons = self.parse(template(xgf_total="19.2"))
        self.assertIsNone(record)
        self.assertTrue(any("xg_name_conflict" in r
                            for r in reasons), reasons)
        self.assertTrue(any("xg_for_total_not_numeric" in r
                            for r in reasons), reasons)

    def test_lone_duplicate_total_judged_against_rate(self):
        row = template()
        del row["xg_for_total"]
        row["xg_for_season_total"] = 40.0
        record, reasons = self.parse(row)
        self.assertIsNone(record)
        self.assertTrue(any("disagrees with rate" in r
                            for r in reasons), reasons)

    def test_lone_null_and_absent_totals_stay_lawful(self):
        record, reasons = self.parse(template(
            xg_for_total=None, xg_against_total=None))
        self.assertEqual(reasons, [])
        self.assertNotIn("xg_for_total", record)
        self.assertNotIn("xg_against_total", record)
        row = template()
        del row["xg_for_total"], row["xg_against_total"]
        record, reasons = self.parse(row)
        self.assertEqual(reasons, [])
        self.assertNotIn("xg_for_total", record)
        record, reasons = self.parse(template(xgf_total=None))
        self.assertIsNone(record)
        self.assertTrue(any("xg_name_conflict" in r
                            for r in reasons), reasons)

    def test_string_and_boolean_rates_never_coerced(self):
        record, reasons = self.parse(template(
            xg_for_per_match="1.6"))
        self.assertIsNone(record)
        self.assertTrue(any(
            "xg_for_per_match not a finite number" in r
            for r in reasons), reasons)
        record, reasons = self.parse(template(
            xg_for_per_match=True, xg_for_total=12.0))
        self.assertIsNone(record)
        self.assertTrue(any(
            "xg_for_per_match not a finite number" in r
                            for r in reasons), reasons)
        record, reasons = self.parse(template(matches_sample="12"))
        self.assertIsNone(record)
        self.assertTrue(any(
            "matches_sample not a finite number" in r
            for r in reasons), reasons)

    def test_measured_side_never_coerced(self):
        for pair in ({"xgf": "1.6", "xga": "1.0"},
                     {"xgf": True, "xga": True}):
            event = {"xg": {"home": pair}}
            self.assertFalse(
                aimode_xg.measured_side(event, "home"), pair)
        event = {"xg": {"home": {"xgf": 1.6, "xga": 1.0}}}
        self.assertTrue(aimode_xg.measured_side(event, "home"))


class ParserRateSpellings(unittest.TestCase):
    """Lane744: duplicate rate spellings judged like totals.

    Every stated rate spelling for and against is visible to
    the parser and the canonical map. Equal duplicates
    collapse, different duplicates conflict by name and never
    first-wins, non-numeric stated rates refuse by name and
    are never coerced or echoed, null beside numeric
    conflicts, and a lone null rate stays lawful absence the
    judged total may derive over.
    """

    def parse(self, row):
        return aimode_xg.parse_answer(row, "Alpha FC")

    def assertConflict(self, row):
        record, reasons = self.parse(row)
        self.assertIsNone(record, reasons)
        self.assertTrue(any("xg_name_conflict" in r
                            for r in reasons), reasons)
        return reasons

    def test_duplicate_different_rates_never_first_wins(self):
        for over in ({"xgf_per_match": 1.9}, {"xg_for": 1.9},
                     {"xgf": 1.9}, {"xga_per_match": 0.9},
                     {"xg_against": 0.9}, {"xga": 0.9}):
            self.assertConflict(template(**over))

    def test_equal_rate_spellings_collapse(self):
        record, reasons = self.parse(template(
            xgf_per_match=1.6, xg_for=1.6, xgf=1.6,
            xga_per_match=1.0, xg_against=1.0, xga=1.0))
        self.assertEqual(reasons, [])
        self.assertEqual((record["xgf"], record["xga"]),
                         (1.6, 1.0))

    def test_lone_alternate_rate_spelling_carries(self):
        row = template()
        del row["xg_for_per_match"], row["xg_against_per_match"]
        del row["xg_for_total"], row["xg_against_total"]
        row["xgf"] = 1.6
        row["xg_against"] = 1.0
        record, reasons = self.parse(row)
        self.assertEqual(reasons, [])
        self.assertEqual((record["xgf"], record["xga"]),
                         (1.6, 1.0))

    def test_string_rate_duplicate_refuses_never_echoed(self):
        reasons = self.assertConflict(
            template(xgf_per_match="9.99"))
        self.assertTrue(any(
            "xg_for_per_match not a finite number" in r
            for r in reasons), reasons)
        self.assertNotIn("9.99", " ".join(reasons))

    def test_boolean_rate_crafted_refuses(self):
        reasons = self.assertConflict(template(
            xg_for_per_match=1.0, xg_for_total=12.0, xgf=True))
        self.assertTrue(any(
            "xg_for_per_match not a finite number" in r
            for r in reasons), reasons)
        row = template(xg_for_total=12.0)
        del row["xg_for_per_match"]
        row["xgf_per_match"] = True
        record, reasons = self.parse(row)
        self.assertIsNone(record)
        self.assertTrue(any(
            "xg_for_per_match not a finite number" in r
            for r in reasons), reasons)

    def test_non_numeric_rate_shapes_refuse_by_name(self):
        for bad in ([1.6], {"rate": 1.6}, math.nan, math.inf,
                    -math.inf):
            row = template()
            del row["xg_for_per_match"]
            row["xgf"] = bad
            record, reasons = self.parse(row)
            self.assertIsNone(record, bad)
            self.assertTrue(any(
                "xg_for_per_match not a finite number" in r
                for r in reasons), (bad, reasons))

    def test_null_beside_numeric_rate_conflicts(self):
        self.assertConflict(template(
            xg_for_per_match=None, xgf_per_match=1.6))
        self.assertConflict(template(xgf=None))
        self.assertConflict(template(
            xg_against_per_match=None, xga=1.0))

    def test_lone_null_rate_derives_from_judged_total(self):
        record, reasons = self.parse(template(
            xg_for_per_match=None, xg_against_per_match=None))
        self.assertEqual(reasons, [])
        self.assertEqual((record["xgf"], record["xga"]),
                         (1.6, 1.0))

    def test_sample_spellings_conflict_judged(self):
        self.assertConflict(template(matches=11))
        self.assertConflict(template(n=11))
        self.assertConflict(template(
            matches_sample=None, matches=12))
        reasons = self.assertConflict(template(matches="99"))
        self.assertTrue(any(
            "matches_sample not a finite number" in r
            for r in reasons), reasons)
        self.assertNotIn("99", " ".join(reasons))
        record, reasons = self.parse(template(matches=12, n=12))
        self.assertEqual(reasons, [])
        self.assertEqual(record["n"], 12)

    def test_boundary_rate_not_numeric_named(self):
        for over, code in (
                ({"xg_for": "1.6"}, "xg_for_not_numeric"),
                ({"xg_for": True}, "xg_for_not_numeric"),
                ({"xg_against": [1.0]},
                 "xg_against_not_numeric"),
                ({"matches": "12"}, "matches_not_numeric")):
            payload, why = validate(canonical(**over))
            self.assertIsNone(payload, over)
            self.assertIn(code, why, over)
        payload, why = validate(canonical(
            xg_for=None, xgf=1.6))
        self.assertIsNone(payload)
        self.assertIn("xg_name_conflict", why)


if __name__ == "__main__":
    unittest.main()
