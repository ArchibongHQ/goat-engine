#!/usr/bin/env python3
"""Lane 780: producer constructions carry the whole stated row.

The xg dict route and the Q-key route in ingest_evidence used
to pick one spelling before the boundary and drop metric,
season, and as-of proof, so a spelling disagreement was
dropped silently and no figure from either route could be
accepted. Both routes now carry every stated spelling and
proof field to validated_xg_record, which names conflict,
not-numeric, and null beside numeric, never echoed.
Presence gates and dedupe judge every rate spelling too.
"""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"
SENTINEL = "SENTINEL_RATE_VALUE"


def event():
    return {"eventId": "sr:match:1", "home": "Alpha FC",
            "away": "Beta FC", "league": "Test League",
            "kickoff_wat": DATE + "T20:00:00+01:00",
            "marketCount_listing": 100, "stats": {}}


def proof(**over):
    row = {"competition": "Test League", "season": "2026/27",
           "metric_kind": "measured_xg", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
    row.update(over)
    return row


def ingest(payload):
    with tempfile.TemporaryDirectory() as tmp:
        evidence = Path(tmp) / "evidence"
        evidence.mkdir()
        (evidence / "cloud-test-20261224.json").write_text(
            json.dumps(payload))
        out = gam.ingest_evidence([event()], DATE, tmp, evidence)
        cache_path = (Path(tmp) / "google_ai_mode" / "xg" /
                      "ai_mode_xg.json")
        cache = (json.loads(cache_path.read_text())
                 if cache_path.exists() else {})
        return out, cache


def xg_records(out):
    return [r for r in out["records"]
            if r["field"] == "expected_goals"]


def assert_recursive_clean(test, value):
    if isinstance(value, dict):
        for item in value.values():
            assert_recursive_clean(test, item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            assert_recursive_clean(test, item)
    elif isinstance(value, float):
        test.assertTrue(math.isfinite(value))
    elif isinstance(value, str):
        test.assertNotIn(SENTINEL, value)
    test.assertNotIsInstance(value, bool)


class XgDictRoute(unittest.TestCase):
    def test_conflicting_spellings_named_conflict(self):
        row = proof(xgf=1.92, xg_for=0.50, xga=0.85,
                    xg_against=2.50, n=10, matches_sample=12)
        out, cache = ingest({"answered_wat": DATE,
                             "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0)
        self.assertIn("xg_name_conflict",
                      records[0]["still_missing_reason"])
        self.assertNotIn("1.92", json.dumps(records))
        self.assertNotIn("1.92", json.dumps(cache))

    def test_null_first_spelling_hides_no_numeric_alternate(self):
        row = proof(xgf=None, xg_for=1.6, xga=1.0, n=12)
        out, _cache = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_name_conflict",
                      records[0]["still_missing_reason"])

    def test_string_rate_refused_named_never_echoed(self):
        row = proof(xgf=SENTINEL, xg_for=1.6, xga=1.0, n=12)
        out, cache = ingest({"answered_wat": DATE,
                             "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_for_not_numeric",
                      records[0]["still_missing_reason"])
        self.assertNotIn(SENTINEL, json.dumps(out))
        self.assertNotIn(SENTINEL, json.dumps(cache))

    def test_lawful_single_spellings_and_proof_accept(self):
        row = proof(xg_for=1.6, xg_against=1.0,
                    matches_sample=12, xg_for_total=19.2,
                    xg_against_total=12.0)
        out, cache = ingest({"answered_wat": DATE,
                             "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 1, records)
        accepted = [v for v in cache.values()
                    if isinstance(v, dict)
                    and v.get("status") != "quarantined"]
        self.assertEqual(len(accepted), 1, cache)
        self.assertEqual(
            (accepted[0]["xgf"], accepted[0]["xga"],
             accepted[0]["n"], accepted[0]["xg_for_total"],
             accepted[0]["xg_against_total"]),
            (1.6, 1.0, 12, 19.2, 12.0))
        assert_recursive_clean(self, accepted[0])

    def test_equal_duplicate_spellings_collapse(self):
        row = proof(xgf=1.6, xg_for=1.6, xg_for_per_match=1.6,
                    xga=1.0, xg_against=1.0, n=12, matches=12,
                    matches_sample=12, xgf_total=19.2,
                    xg_for_total=19.2, xga_total=12.0,
                    total_xg_against=12.0)
        out, _cache = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        self.assertEqual(xg_records(out)[0]["accepted"], 1,
                         xg_records(out))

    def test_proof_absent_still_metric_kind_missing(self):
        row = {"xgf": 1.92, "xg_for": 0.50, "xga": 0.85,
               "xg_against": 2.50, "n": 10, "matches_sample": 12}
        out, _cache = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_name_conflict",
                      records[0]["still_missing_reason"])
        self.assertIn("metric_kind_missing",
                      records[0]["still_missing_reason"])

    def test_inner_team_mismatch_identity_quarantine(self):
        row = proof(team="Beta FC", xgf=1.6, xga=1.0, n=12)
        out, _cache = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])

    def test_record_wrapper_outer_spellings_not_ignored(self):
        inner = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12)
        row = {"record": inner, "xgf": 2.9, "xga": 0.2, "n": 12}
        out, _cache = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])

    def test_scope_competition_mismatch_quarantine(self):
        row = proof(scope="Other League", xgf=1.6, xga=1.0, n=12)
        out, _cache = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])


class QKeyRoute(unittest.TestCase):
    def payload(self, row):
        return {"answered_wat": DATE, "Q001_xg_alpha_fc": row}

    def test_conflicting_spellings_named_conflict(self):
        row = proof(xg_for=0.50, xgf=1.92, xg_against=2.50,
                    xga=0.85, sample=12, n=10)
        out, cache = ingest(self.payload(row))
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0)
        self.assertIn("xg_name_conflict",
                      records[0]["still_missing_reason"])
        self.assertNotIn("1.92", json.dumps(records))
        self.assertNotIn("1.92", json.dumps(cache))

    def test_null_first_spelling_hides_no_numeric_alternate(self):
        row = proof(xg_for=None, xgf=1.6, xg_against=1.0,
                    sample=12)
        out, _cache = ingest(self.payload(row))
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_name_conflict",
                      records[0]["still_missing_reason"])

    def test_lawful_single_spellings_and_proof_accept(self):
        row = proof(xgf=1.6, xga=1.0, n=12, xgf_total=19.2,
                    xga_total=12.0, xg_basis="expected_goals")
        del row["metric_kind"]
        out, cache = ingest(self.payload(row))
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 1, records)
        accepted = [v for v in cache.values()
                    if isinstance(v, dict)
                    and v.get("status") != "quarantined"]
        self.assertEqual(len(accepted), 1, cache)
        assert_recursive_clean(self, accepted[0])

    def test_proof_absent_still_metric_kind_missing(self):
        row = {"xg_for": 0.50, "xgf": 1.92, "xg_against": 2.50,
               "xga": 0.85, "sample": 12, "n": 10}
        out, _cache = ingest(self.payload(row))
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_name_conflict",
                      records[0]["still_missing_reason"])
        self.assertIn("metric_kind_missing",
                      records[0]["still_missing_reason"])


class PresenceAndDedupe(unittest.TestCase):
    def test_fixture_route_alternate_spellings_present(self):
        row = proof(team="Alpha FC", xg_for=1.6, xg_against=1.0,
                    matches_sample=12)
        payload = {"answered_wat": DATE, "fixtures": [{
            "fixture": "Alpha FC vs Beta FC", "xg": [row]}]}
        out, _cache = ingest(payload)
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 1, records)

    def test_fixture_teams_list_not_hidden_by_xg_list(self):
        alpha = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12)
        beta = proof(team="Beta FC", xg_for=1.1, xg_against=1.3,
                     matches_sample=12,
                     source_urls=[
                         "https://footystats.org/clubs/beta-fc"])
        payload = {"answered_wat": DATE, "fixtures": [{
            "fixture": "Alpha FC vs Beta FC", "xg": [alpha],
            "teams": [beta]}]}
        out, _cache = ingest(payload)
        records = xg_records(out)
        self.assertEqual(
            sorted(r["team"] for r in records),
            ["Alpha FC", "Beta FC"], records)
        self.assertTrue(all(r["accepted"] == 1 for r in records),
                        records)

    def test_teams_route_alternate_spellings_present(self):
        row = proof(team="Alpha FC", xg_for_per_match=1.6,
                    xg_against_per_match=1.0, matches_sample=12)
        out, _cache = ingest({"answered_wat": DATE,
                              "teams": [row]})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 1, records)

    def test_duplicate_candidates_quarantine_no_value_echo(self):
        first = proof(xgf=1.6, xga=1.0, n=12)
        second = proof(team="Alpha FC", xg_for=2.2,
                       xg_against=0.4, matches_sample=12)
        payload = {"answered_wat": DATE,
                   "xg": {"Alpha FC": first}, "teams": [second]}
        out, cache = ingest(payload)
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0)
        self.assertIn("conflicting_duplicate_answers_quarantined",
                      records[0]["still_missing_reason"])
        self.assertNotIn("2.2", json.dumps(records))
        self.assertNotIn("2.2", json.dumps(cache))
        self.assertNotIn("conflict_values", json.dumps(cache))


if __name__ == "__main__":
    unittest.main()
