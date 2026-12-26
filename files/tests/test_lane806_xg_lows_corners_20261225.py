#!/usr/bin/env python3
"""Lane 806: lane794 lows fixed, not accepted, plus corners.

Envelope outer proof beside a record quarantines by identity.
Totals-only and lone-null rows derive at the boundary on
every producer route instead of dropping silently. A wrapper
without an outer team emits a named record and a Q-key
wrapper counts once. A partial candidate beside an agreeing
full candidate does not quarantine both, and integer beside
float equal duplicates compare by numeric value. Stated flag
text never echoes in reason or cache. Stated fetched_at is
bounded and season never infers from an old fetched day.
Corners apply stamps named defaults and rejected fields for
an unbound entry, and a properly bound derived entry lands
and counts consumed in the census.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"
SENTINEL = "SENTINEL_FLAG_TEXT_" + "x" * 600


def event():
    return {"eventId": "e1", "home": "Alpha FC",
            "away": "Beta FC", "league": "Test League",
            "kickoff_wat": DATE + "T20:00:00+01:00",
            "marketCount_listing": 100, "stats": {}}


def proof(**over):
    row = {"competition": "Test League", "season": "2026/27",
           "metric_kind": "measured_xg", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
    row.update(over)
    return row


def ingest(payload, tmp=None):
    own = tmp is None
    tmp = tmp or tempfile.mkdtemp()
    evidence = Path(tmp) / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "cloud-test-20261224.json").write_text(
        json.dumps(payload))
    out = gam.ingest_evidence([event()], DATE, tmp, evidence)
    cache_path = (Path(tmp) / "google_ai_mode" / "xg" /
                  "ai_mode_xg.json")
    cache = (json.loads(cache_path.read_text())
             if cache_path.exists() else {})
    return out, cache, tmp


def xg_records(out):
    return [r for r in out["records"]
            if r["field"] == "expected_goals"]


class EnvelopeOuterProof(unittest.TestCase):
    def test_outer_totals_and_proof_quarantine_identity(self):
        inner = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12)
        payload = {"answered_wat": DATE, "cachekey": {
            "record": inner, "xg_for_total": 999.0,
            "xg_against_total": 888.0, "n": 99,
            "season": "1999/00", "competition": "Other League",
            "as_of": "2020-01-01", "metric_kind": "goals_estimate",
            "source_urls": ["https://footystats.org/clubs/other"]}}
        out, _cache, _tmp = ingest(payload)
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])

    def test_plain_envelope_still_accepts(self):
        inner = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12)
        payload = {"answered_wat": DATE, "cachekey": {
            "record": inner, "fetched_at": DATE,
            "query": "Alpha FC expected goals"}}
        out, _cache, _tmp = ingest(payload)
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 1, records)


class TotalsDerivation(unittest.TestCase):
    def totals_row(self, **over):
        return proof(xg_for_total=19.2, xg_against_total=12.0,
                     n=12, **over)

    def test_totals_only_teams_route_derives(self):
        row = self.totals_row(team="Alpha FC")
        out, cache, _tmp = ingest(
            {"answered_wat": DATE, "teams": [row]})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 1, records)
        accepted = [v for v in cache.values()
                    if isinstance(v, dict)
                    and v.get("status") != "quarantined"]
        self.assertAlmostEqual(accepted[0]["xgf"], 1.6)
        self.assertAlmostEqual(accepted[0]["xga"], 1.0)

    def test_totals_only_fixture_and_q_routes_derive(self):
        row = self.totals_row(team="Alpha FC")
        out, _c, _t = ingest({"answered_wat": DATE, "fixtures": [{
            "fixture": "Alpha FC vs Beta FC", "xg": [row]}]})
        self.assertEqual(xg_records(out)[0]["accepted"], 1,
                         xg_records(out))
        out, _c, _t = ingest({"answered_wat": DATE,
                              "Q001_xg_alpha_fc": self.totals_row()})
        self.assertEqual(xg_records(out)[0]["accepted"], 1,
                         xg_records(out))

    def test_lone_null_rates_beside_totals_derive(self):
        row = self.totals_row(xgf=None, xga=None)
        out, _c, _t = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        self.assertEqual(xg_records(out)[0]["accepted"], 1,
                         xg_records(out))

    def test_invalid_total_named_record_not_silent(self):
        row = proof(team="Alpha FC", xg_for_total="bad",
                    xg_against_total=12.0, n=12)
        out, _c, _t = ingest({"answered_wat": DATE, "teams": [row]})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_for_total_not_numeric",
                      records[0]["still_missing_reason"])

    def test_invalid_stated_rate_never_derives_over(self):
        row = self.totals_row(xgf="bad", xga=1.0)
        out, _c, _t = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("xg_for_not_numeric",
                      records[0]["still_missing_reason"])


class WrapperCensus(unittest.TestCase):
    def inner(self):
        return proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12)

    def test_teams_wrapper_no_outer_team_named_record(self):
        out, _c, _t = ingest({"answered_wat": DATE, "teams": [
            {"record": self.inner()}]})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])

    def test_fixture_wrapper_no_outer_rates_named_record(self):
        out, _c, _t = ingest({"answered_wat": DATE, "fixtures": [{
            "fixture": "Alpha FC vs Beta FC",
            "xg": [{"record": self.inner()}]}]})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])

    def test_q_wrapper_counts_once(self):
        out, _c, _t = ingest({"answered_wat": DATE,
                              "Q001_xg_alpha_fc":
                              {"record": self.inner()}})
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])


class PartialDedupe(unittest.TestCase):
    def test_partial_agreeing_beside_full_accepts(self):
        full = proof(xgf=1.6, xga=1.0, n=12)
        partial = proof(team="Alpha FC", xgf=1.6, n=12)
        payload = {"answered_wat": DATE,
                   "xg": {"Alpha FC": full}, "teams": [partial]}
        out, cache, tmp = ingest(payload)
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 1, records)
        # No sticky quarantine: a later lawful candidate in the
        # same run directory still accepts.
        out, _c, _t = ingest(
            {"answered_wat": DATE, "xg": {"Alpha FC": full}}, tmp)
        self.assertEqual(xg_records(out)[0]["accepted"], 1,
                         xg_records(out))

    def test_partial_disagreeing_beside_full_conflicts(self):
        full = proof(xgf=1.6, xga=1.0, n=12)
        partial = proof(team="Alpha FC", xg_against=0.4, n=12)
        payload = {"answered_wat": DATE,
                   "xg": {"Alpha FC": full}, "teams": [partial]}
        out, _c, _t = ingest(payload)
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("conflicting_duplicate_answers_quarantined",
                      records[0]["still_missing_reason"])

    def test_integer_float_equal_duplicate_collapses(self):
        first = proof(xgf=2, xga=1, n=12)
        second = proof(team="Alpha FC", xgf=2.0, xga=1.0, n=12)
        payload = {"answered_wat": DATE,
                   "xg": {"Alpha FC": first}, "teams": [second]}
        out, _c, _t = ingest(payload)
        records = xg_records(out)
        self.assertEqual(len(records), 1, records)
        self.assertEqual(records[0]["accepted"], 1, records)


class FlagEcho(unittest.TestCase):
    def test_identity_flag_text_never_echoes(self):
        row = proof(xgf=1.6, xga=1.0, n=12,
                    identity_flag=SENTINEL)
        out, cache, _t = ingest({"answered_wat": DATE,
                                 "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("identity_flag",
                      records[0]["still_missing_reason"])
        self.assertNotIn(SENTINEL, json.dumps(out))
        self.assertNotIn(SENTINEL, json.dumps(cache))

    def test_flag_and_note_text_never_echo(self):
        row = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12,
                    flag=SENTINEL)
        out, cache, _t = ingest({"answered_wat": DATE,
                                 "teams": [row]})
        self.assertEqual(xg_records(out)[0]["accepted"], 0)
        self.assertNotIn(SENTINEL, json.dumps(out))
        self.assertNotIn(SENTINEL, json.dumps(cache))
        row = proof(xgf=1.6, xga=1.0, n=12, note=SENTINEL)
        out, cache, _t = ingest({"answered_wat": DATE,
                                 "Q001_xg_alpha_fc": row})
        self.assertEqual(xg_records(out)[0]["accepted"], 0)
        self.assertNotIn(SENTINEL, json.dumps(out))
        self.assertNotIn(SENTINEL, json.dumps(cache))


class FetchedBounds(unittest.TestCase):
    def test_future_fetched_quarantines_named(self):
        row = proof(xgf=1.6, xga=1.0, n=12,
                    fetched_at="2027-01-01")
        out, _c, _t = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("fetched_at_after_kickoff",
                      records[0]["still_missing_reason"])

    def test_invalid_fetched_quarantines_named(self):
        row = proof(xgf=1.6, xga=1.0, n=12,
                    fetched_at="not-a-date")
        out, _c, _t = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("fetched_at_invalid",
                      records[0]["still_missing_reason"])

    def test_old_fetched_never_infers_season(self):
        row = proof(xgf=1.6, xga=1.0, n=12,
                    fetched_at="2020-01-01")
        del row["season"]
        out, _c, _t = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        records = xg_records(out)
        self.assertEqual(records[0]["accepted"], 0, records)
        self.assertIn("season_missing",
                      records[0]["still_missing_reason"])

    def test_recent_fetched_still_infers_season(self):
        row = proof(xgf=1.6, xga=1.0, n=12, fetched_at=DATE)
        del row["season"]
        out, _c, _t = ingest({"answered_wat": DATE,
                              "xg": {"Alpha FC": row}})
        self.assertEqual(xg_records(out)[0]["accepted"], 1,
                         xg_records(out))


def bound_corners_entries():
    entries, manifest = [], []
    for side, team, value in (
            ("home", "Alpha FC",
             {"for": 6, "against": 4, "matches": 10}),
            ("away", "Beta FC",
             {"for": 5, "against": 7, "matches": 10})):
        truth = {"confirmed": 10, "conflict": 0}
        rows_hash = "a" * 64
        value_hash = gam._canonical_hash({
            "eventId": "e1", "field": "corners_for_against",
            "side": side, "team": team, "value": value,
            "truth": truth, "rows_hash": rows_hash})
        entries.append({
            "eventId": "e1", "field": "corners_for_against",
            "side": side, "team": team, "value": value,
            "status": "accepted", "truth": truth,
            "derived": {"kind": "profile_truth_gate",
                        "rows_hash": rows_hash, "confirmed": 10,
                        "conflict": 0, "value_hash": value_hash}})
        manifest.append({
            "eventId": "e1", "field": "corners_for_against",
            "side": side, "team": team, "status": "accepted",
            "derived_kind": "profile_truth_gate",
            "rows_hash": rows_hash, "confirmed": 10,
            "conflict": 0, "value_hash": value_hash})
    return entries, manifest


class CornersContract(unittest.TestCase):
    def apply_with(self, entries, manifest=None):
        tmp = tempfile.mkdtemp()
        root = Path(tmp) / "google_ai_mode"
        (root / "aimode").mkdir(parents=True)
        (root / "gapfill_answers.json").write_text(
            json.dumps({"entries": entries}))
        (root / "aimode" /
         ("evidence_manifest_%s.json" % DATE)).write_text(
            json.dumps({"entries": manifest or []}))
        ev = {"eventId": "e1", "home": "Alpha FC",
              "away": "Beta FC", "league": "Test League",
              "kickoff_wat": DATE + "T20:00:00+01:00",
              "stats": {}}
        return gam.apply_backfill_to_events([ev], DATE, tmp)

    def test_bound_corners_land_and_census_counts(self):
        entries, manifest = bound_corners_entries()
        out = self.apply_with(entries, manifest)
        row = out["events"][0]
        self.assertIn("corners", row["backfill_fields"])
        self.assertEqual(out["consumed"]["corners"], 1)
        census = gam.census_fields(out["events"])
        self.assertEqual(
            census["gap_fields"]["corners_for_against"]["status"],
            "wired")
        self.assertEqual(
            census["gap_fields"]["corners_for_against"]
            ["consumed"], 1)

    def test_unbound_corners_named_defaults_no_consumption(self):
        entries = [{
            "eventId": "e1", "field": "corners_for_against",
            "side": "home",
            "value": {"for": 6, "against": 4, "matches": 10},
            "status": "accepted",
            "truth": {"confirmed": 10, "conflict": 0}}]
        out = self.apply_with(entries)
        row = out["events"][0]
        self.assertEqual(row["backfill_fields"], [])
        self.assertEqual(row["gapfill_rejected_fields"],
                         ["corners_for_against"])
        self.assertEqual(out["consumed"]["corners"], 0)
        census = gam.census_fields(out["events"])
        self.assertEqual(
            census["gap_fields"]["corners_for_against"]
            ["consumed"], 0)


if __name__ == "__main__":
    unittest.main()
