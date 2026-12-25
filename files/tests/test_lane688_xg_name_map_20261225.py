#!/usr/bin/env python3
"""Lane 688 xg-name-map-1: one canonical name map at the plumbing
boundary, used by every validated_xg_record caller."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


if __name__ == "__main__":
    unittest.main()
