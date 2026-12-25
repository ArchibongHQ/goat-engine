#!/usr/bin/env python3
"""Lane836: duplicate effective pair and lane824 lows."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"
HUGE = 10 ** 400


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


def records(out):
    return [r for r in out["records"]
            if r["field"] == "expected_goals"]


def full(**over):
    return proof(xgf=1.6, xga=1.0, n=12, **over)


def totals(for_total=30.0, against_total=24.0, **over):
    return proof(team="Alpha FC", xg_for_total=for_total,
                 xg_against_total=against_total, n=12, **over)


class DuplicateEffective(unittest.TestCase):
    def assert_conflict(self, payload):
        out, _c, _t = ingest(payload)
        recs = records(out)
        self.assertEqual(len(recs), 1, recs)
        self.assertEqual(recs[0]["accepted"], 0, recs)
        self.assertIn("conflict", recs[0]["still_missing_reason"])

    def test_full_beside_disagreeing_totals_conflicts(self):
        self.assert_conflict({
            "answered_wat": DATE, "xg": {"Alpha FC": full()},
            "teams": [totals()]})

    def test_totals_beside_totals_conflict_both_orders(self):
        agreeing = totals(19.2, 12.0)
        disagreeing = totals()
        for first, second in ((agreeing, disagreeing),
                              (disagreeing, agreeing)):
            first = dict(first)
            first.pop("team")
            self.assert_conflict({
                "answered_wat": DATE,
                "xg": {"Alpha FC": first}, "teams": [second]})

    def test_partial_plus_total_beside_full_conflicts(self):
        partial = proof(team="Alpha FC", xgf=1.6,
                        xg_against_total=24.0, n=12)
        self.assert_conflict({
            "answered_wat": DATE, "xg": {"Alpha FC": full()},
            "teams": [partial]})

    def test_agreeing_totals_beside_full_accepts(self):
        out, _c, _t = ingest({
            "answered_wat": DATE, "xg": {"Alpha FC": full()},
            "teams": [totals(19.2, 12.0)]})
        self.assertEqual(records(out)[0]["accepted"], 1,
                         records(out))

    def test_bad_provenance_agreeing_partial_quarantines(self):
        partial = proof(
            team="Alpha FC", xgf=1.6, n=2,
            competition="Wrong League", season="1999/00",
            source_urls=["https://example.com/alpha"])
        out, _c, _t = ingest({
            "answered_wat": DATE, "xg": {"Alpha FC": full()},
            "teams": [partial]})
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))

    def test_same_rates_different_sample_payload_conflicts(self):
        other = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=13)
        self.assert_conflict({
            "answered_wat": DATE, "xg": {"Alpha FC": full()},
            "teams": [other]})


class EnvelopeCensus(unittest.TestCase):
    def inner(self, **over):
        return proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12,
                     **over)

    def test_nested_envelope_outer_rates_quarantine(self):
        payload = {"answered_wat": DATE, "cachekey": {
            "record": {"record": self.inner(), "xg_for": 9.9,
                       "xg_against": 9.9, "n": 99,
                       "season": "1999/00"},
            "fetched_at": DATE}}
        out, _c, _t = ingest(payload)
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("identity_flag",
                      records(out)[0]["still_missing_reason"])

    def test_exact_acquisition_shape_accepts_spoof_refuses(self):
        payload = {"answered_wat": DATE, "cachekey": {
            "record": self.inner(), "acquisition": "ai_mode",
            "fetched_at": DATE, "query": "Alpha expected goals"}}
        out, _c, _t = ingest(payload)
        self.assertEqual(records(out)[0]["accepted"], 1,
                         records(out))
        payload["cachekey"]["acquisition"] = "secret-spoof"
        out, cache, _t = ingest(payload)
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertNotIn("secret-spoof", json.dumps(out))
        self.assertNotIn("secret-spoof", json.dumps(cache))

    def test_audit_conflicts_named(self):
        cases = [
            {"query": "outer query"},
            {"fetched_at": "2026-12-23"},
            {"binding": {"eventId": "other"}},
        ]
        inners = [
            self.inner(query="inner query"),
            self.inner(fetched_at=DATE),
            self.inner(binding={"eventId": "e1"}),
        ]
        for outer, inner in zip(cases, inners):
            envelope = {"record": inner, "fetched_at": DATE}
            envelope.update(outer)
            out, _c, _t = ingest(
                {"answered_wat": DATE, "cachekey": envelope})
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertIn("identity_flag",
                          records(out)[0]["still_missing_reason"])

    def test_missing_team_rows_emit_records_every_route(self):
        row = proof(xgf=1.6, xga=1.0, n=12)
        payloads = [
            {"answered_wat": DATE, "cachekey": {
                "record": row, "fetched_at": DATE}},
            {"answered_wat": DATE, "teams": [row]},
            {"answered_wat": DATE, "fixtures": [{
                "fixture": "Alpha FC vs Beta FC", "xg": [row]}]},
        ]
        for payload in payloads:
            out, _c, _t = ingest(payload)
            recs = records(out)
            self.assertEqual(len(recs), 1, recs)
            self.assertEqual(recs[0]["accepted"], 0, recs)
            self.assertIn("team", recs[0]["still_missing_reason"])


class HugeAndText(unittest.TestCase):
    def test_huge_rate_and_total_refuse_named_no_crash(self):
        for row in (proof(team="Alpha FC", xgf=HUGE, xga=1.0,
                          n=12),
                    totals(HUGE, 12.0)):
            out, cache, _t = ingest(
                {"answered_wat": DATE, "teams": [row]})
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertNotIn(str(HUGE), json.dumps(cache))

    def test_short_flag_teams_and_fixture_routes_close(self):
        payloads = [
            {"answered_wat": DATE, "teams": [
                proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12,
                      flag="wrong source")]},
            {"answered_wat": DATE, "fixtures": [{
                "fixture": "Alpha FC vs Beta FC",
                "xg": [proof(team="Alpha FC", xgf=1.6, xga=1.0,
                             n=12, flag="wrong source")]}]},
        ]
        for payload in payloads:
            out, _c, _t = ingest(payload)
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertNotIn("wrong source", json.dumps(out))

    def test_q_note_flags_every_rate_spelling(self):
        for row in (proof(xgf=1.6, xga=1.0, n=12,
                          note="wrong source"),
                    proof(xg_for=1.6, xg_against=1.0, n=12,
                          note="wrong source")):
            out, _c, _t = ingest(
                {"answered_wat": DATE, "Q001_xg_alpha_fc": row})
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertNotIn("wrong source", json.dumps(out))

    def test_cached_reason_phrase_never_echoes(self):
        inner = proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12,
                      status="quarantined",
                      quarantine_reasons=["secret sentinel phrase"])
        out, cache, _t = ingest({"answered_wat": DATE,
                                 "cachekey": {
                                     "record": inner,
                                     "fetched_at": DATE}})
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertNotIn("secret sentinel phrase",
                         json.dumps(out))
        self.assertNotIn("secret sentinel phrase",
                         json.dumps(cache))

    def test_fetched_suffix_invalid_and_never_echoes(self):
        row = full(fetched_at=DATE + " secret-suffix")
        out, cache, _t = ingest(
            {"answered_wat": DATE, "xg": {"Alpha FC": row}})
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("fetched_at_invalid",
                      records(out)[0]["still_missing_reason"])
        self.assertNotIn("secret-suffix", json.dumps(cache))


class FetchedChronology(unittest.TestCase):
    def validate(self, row, **kw):
        kw.setdefault("expected_competition", "Test League")
        kw.setdefault("expected_season", "2026/27")
        return gam.validated_xg_record(
            dict(row, team="Alpha FC"), "Alpha FC", **kw)

    def test_fetched_after_generation_refuses(self):
        payload, why = self.validate(
            full(fetched_at="2026-12-25"),
            kickoff="2026-12-25T20:00:00+01:00",
            generation="2026-12-24")
        self.assertIsNone(payload)
        self.assertIn("fetched_at_after_generation", why)

    def test_fetched_before_as_of_refuses(self):
        payload, why = self.validate(
            full(fetched_at="2020-01-01"),
            kickoff=DATE + "T20:00:00+01:00",
            generation=DATE)
        self.assertIsNone(payload)
        self.assertIn("fetched_at_before_as_of", why)

    def test_fetched_instant_after_kickoff_refuses(self):
        payload, why = self.validate(
            full(fetched_at="2026-12-24T23:00:00-12:00"),
            kickoff=DATE + "T20:00:00+01:00",
            generation="2026-12-25")
        self.assertIsNone(payload)
        self.assertIn("fetched_at_after_kickoff", why)

    def test_direct_future_and_no_year_season_refuse(self):
        payload, why = self.validate(
            full(fetched_at="2099-01-01"), generation=DATE)
        self.assertIsNone(payload)
        self.assertIn("fetched_at_after_generation", why)
        row = full(fetched_at="2020-01-01", as_of="2019-12-31")
        del row["season"]
        payload, why = self.validate(
            row, generation=DATE, expected_season="current")
        self.assertIsNone(payload)
        self.assertIn("season_missing", why)


def bound_corners():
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


class CornersSides(unittest.TestCase):
    def apply_with(self, entries, manifest=None):
        tmp = tempfile.mkdtemp()
        root = Path(tmp) / "google_ai_mode"
        (root / "aimode").mkdir(parents=True)
        (root / "gapfill_answers.json").write_text(
            json.dumps({"entries": entries}))
        (root / "aimode" /
         ("evidence_manifest_%s.json" % DATE)).write_text(
            json.dumps({"entries": manifest or []}))
        return gam.apply_backfill_to_events([event()], DATE, tmp)

    def test_one_bound_side_rejected_pair_and_no_consumption(self):
        entries, manifest = bound_corners()
        entries[1] = dict(entries[1])
        entries[1].pop("derived")
        out = self.apply_with(entries, manifest)
        row = out["events"][0]
        self.assertIn(
            {"field": "corners_for_against", "side": "away"},
            row["gapfill_rejected_field_sides"])
        self.assertEqual(out["consumed"]["corners"], 0)
        self.assertEqual(out["joined_sides"]["corners"], 1)
        census = gam.census_fields(out["events"])
        self.assertEqual(
            census["gap_fields"]["corners_for_against"]
            ["consumed"], 0)

    def test_duplicate_manifest_identity_refuses(self):
        entries, manifest = bound_corners()
        wrong = dict(manifest[0], confirmed=9)
        out = self.apply_with(entries, [wrong] + manifest)
        row = out["events"][0]
        self.assertIn(
            {"field": "corners_for_against", "side": "home"},
            row["gapfill_rejected_field_sides"])
        self.assertEqual(out["consumed"]["corners"], 0)

    def test_huge_corners_value_refuses_no_crash(self):
        entries, manifest = bound_corners()
        entries[0] = dict(entries[0], value={
            "for": HUGE, "against": 4, "matches": 10})
        out = self.apply_with(entries, manifest)
        self.assertEqual(out["consumed"]["corners"], 0)
        self.assertIn(
            {"field": "corners_for_against", "side": "home"},
            out["events"][0]["gapfill_rejected_field_sides"])


if __name__ == "__main__":
    unittest.main()
