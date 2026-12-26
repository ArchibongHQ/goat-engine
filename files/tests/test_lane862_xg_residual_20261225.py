#!/usr/bin/env python3
"""Lane862: six residual lows from lane853 review."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"


def event():
    return {"eventId": "e1", "home": "Alpha FC",
            "away": "Beta FC", "league": "Test League",
            "kickoff_wat": "2026-12-25T20:00:00+01:00",
            "marketCount_listing": 100, "stats": {}}


def proof(**over):
    row = {"competition": "Test League", "season": "2026/27",
           "metric_kind": "measured_xg", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
    row.update(over)
    return row


def full(**over):
    return proof(xgf=1.6, xga=1.0, n=12, **over)


def ingest(payload):
    tmp = tempfile.mkdtemp()
    evidence = Path(tmp) / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "cloud-test-20261224.json").write_text(
        json.dumps(payload))
    out = gam.ingest_evidence([event()], DATE, tmp, evidence)
    cache_path = (Path(tmp) / "google_ai_mode" / "xg" /
                  "ai_mode_xg.json")
    cache = (json.loads(cache_path.read_text())
             if cache_path.exists() else {})
    return out, cache


def records(out):
    return [r for r in out["records"]
            if r["field"] == "expected_goals"]


def inner(**over):
    return proof(team="Alpha FC", xgf=1.6, xga=1.0, n=12, **over)


class EnvelopeRoutes(unittest.TestCase):
    def test_envelope_inner_flag_and_note_close(self):
        for stated in ({"flag": "wrong source"},
                       {"note": "wrong source"}):
            out, cache = ingest({"answered_wat": DATE,
                                 "cachekey": {
                                     "record": inner(**stated),
                                     "fetched_at": DATE}})
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertNotIn("wrong source", json.dumps(out))
            self.assertNotIn("wrong source", json.dumps(cache))

    def test_acquisition_spoof_teams_and_xg_dict_close(self):
        payloads = [
            {"answered_wat": DATE, "teams": [
                inner(acquisition="secret-spoof")]},
            {"answered_wat": DATE, "xg": {"Alpha FC": full(
                acquisition="secret-spoof")}},
            {"answered_wat": DATE, "fixtures": [{
                "fixture": "Alpha FC vs Beta FC",
                "xg": [inner(acquisition="secret-spoof")]}]},
        ]
        for payload in payloads:
            out, cache = ingest(payload)
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertNotIn("secret-spoof", json.dumps(out))
            self.assertNotIn("secret-spoof", json.dumps(cache))

    def test_envelope_binding_other_event_judged(self):
        out, _cache = ingest({"answered_wat": DATE, "cachekey": {
            "record": inner(), "fetched_at": DATE,
            "binding": {"eventId": "other-event"}}})
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("identity_flag",
                      records(out)[0]["still_missing_reason"])

    def test_envelope_binding_own_event_accepts(self):
        out, _cache = ingest({"answered_wat": DATE, "cachekey": {
            "record": inner(), "fetched_at": DATE,
            "binding": {"eventId": "e1", "team": "Alpha FC",
                        "side": "home"}}})
        self.assertEqual(records(out)[0]["accepted"], 1,
                         records(out))


class CachedReasons(unittest.TestCase):
    def test_invented_prefix_codes_never_echo(self):
        for reason in ("xg_secret_sentinel",
                       "conflict_secret_sentinel",
                       "season_secret_sentinel"):
            stated = inner(status="quarantined",
                           quarantine_reasons=[reason])
            out, cache = ingest({"answered_wat": DATE,
                                 "cachekey": {
                                     "record": stated,
                                     "fetched_at": DATE}})
            self.assertEqual(records(out)[0]["accepted"], 0,
                             records(out))
            self.assertNotIn(reason, json.dumps(out))
            self.assertNotIn(reason, json.dumps(cache))

    def test_exact_known_code_travels(self):
        self.assertEqual(
            gam._safe_quarantine_reason("season_missing"),
            "season_missing")
        self.assertEqual(
            gam._safe_quarantine_reason(
                "identity_flag:present_str_len_1_50"),
            "identity_flag:present_str_len_1_50")
        self.assertNotEqual(
            gam._safe_quarantine_reason("xg_secret_sentinel"),
            "xg_secret_sentinel")


class GenerationChronology(unittest.TestCase):
    def validate(self, row, **kw):
        kw.setdefault("expected_competition", "Test League")
        kw.setdefault("expected_season", "2026/27")
        return gam.validated_xg_record(
            dict(row, team="Alpha FC"), "Alpha FC", **kw)

    def test_answered_forms_exact_instant(self):
        forms = ["2026-12-24 10:00 WAT", "2026-12-24 10:00",
                 "2026-12-24T10:00", "2026-12-24 10:00 UTC",
                 "2026-12-24 10:00 GMT",
                 "2026-12-24 09:38-10:00",
                 "2026-12-24 09:38-10:00 WAT"]
        for generation in forms:
            payload, why = self.validate(
                full(fetched_at="2026-12-24T23:00:00+01:00"),
                kickoff="2026-12-25T20:00:00+01:00",
                generation=generation)
            self.assertIsNone(payload, generation)
            self.assertIn("fetched_at_after_generation", why,
                          generation)

    def test_fetched_before_range_end_accepts(self):
        payload, why = self.validate(
            full(fetched_at="2026-12-24T09:00:00+01:00"),
            kickoff="2026-12-25T20:00:00+01:00",
            generation="2026-12-24 13:38-13:40")
        self.assertIsNotNone(payload, why)

    def test_season_window_bounds_inference(self):
        for fetched, as_of, kickoff in (
                ("2026-01-15", "2026-01-10",
                 "2026-01-20T20:00:00+01:00"),
                ("2027-11-15", "2027-11-10",
                 "2027-11-20T20:00:00+01:00")):
            row = full(fetched_at=fetched, as_of=as_of)
            del row["season"]
            payload, why = self.validate(
                row, kickoff=kickoff, generation=fetched)
            self.assertIsNone(payload, fetched)
            self.assertIn("season_missing", why, fetched)

    def test_season_inside_window_infers(self):
        row = full(fetched_at=DATE)
        del row["season"]
        payload, why = self.validate(
            row, kickoff="2026-12-25T20:00:00+01:00",
            generation=DATE)
        self.assertIsNotNone(payload, why)
        self.assertEqual(payload["season"], "2026/27")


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


class CornersManifestShapes(unittest.TestCase):
    def apply_with(self, entries, manifest):
        tmp = tempfile.mkdtemp()
        root = Path(tmp) / "google_ai_mode"
        (root / "aimode").mkdir(parents=True)
        (root / "gapfill_answers.json").write_text(
            json.dumps({"entries": entries}))
        (root / "aimode" /
         ("evidence_manifest_%s.json" % DATE)).write_text(
            json.dumps({"entries": manifest}))
        return gam.apply_backfill_to_events([event()], DATE, tmp)

    def test_unhashable_manifest_identity_rejects_named(self):
        for key, value in (("field", ["corners_for_against"]),
                           ("side", ["home"]),
                           ("rows_hash", {"hash": "a"}),
                           ("value_hash", ["b"])):
            entries, manifest = bound_corners()
            bad = dict(manifest[0])
            bad[key] = value
            out = self.apply_with(entries, manifest + [bad])
            self.assertEqual(out["consumed"]["corners"], 0, key)
            self.assertIn(
                {"field": "corners_for_against", "side": "home"},
                out["events"][0]["gapfill_rejected_field_sides"],
                key)


class AuditFetchedExactness(unittest.TestCase):
    def envelope(self, outer, inner_fetched):
        return {"answered_wat": DATE, "cachekey": {
            "record": inner(fetched_at=inner_fetched),
            "fetched_at": outer}}

    def test_fractional_seconds_conflict(self):
        out, _cache = ingest(self.envelope(
            "2026-12-24T10:00:00.100+01:00",
            "2026-12-24T10:00:00.900+01:00"))
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("identity_flag",
                      records(out)[0]["still_missing_reason"])

    def test_date_beside_instant_conflicts(self):
        out, _cache = ingest(self.envelope(
            DATE, "2026-12-24T23:59:59+01:00"))
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("identity_flag",
                      records(out)[0]["still_missing_reason"])

    def test_same_instant_other_offset_accepts(self):
        out, _cache = ingest(self.envelope(
            "2026-12-24T10:00:00.100+01:00",
            "2026-12-24T09:00:00.100Z"))
        self.assertEqual(records(out)[0]["accepted"], 1,
                         records(out))

    def test_fictional_offset_refuses_real_bound_accepts(self):
        for offset in ("+14:01", "+23:59", "-12:01"):
            payload, why = gam.validated_xg_record(
                dict(full(
                    fetched_at="2026-12-24T10:00:00" + offset),
                    team="Alpha FC"),
                "Alpha FC", expected_competition="Test League",
                expected_season="2026/27",
                kickoff="2026-12-25T20:00:00+01:00",
                generation="2026-12-25")
            self.assertIsNone(payload, offset)
            self.assertIn("fetched_at_invalid", why, offset)
        payload, why = gam.validated_xg_record(
            dict(full(fetched_at="2026-12-24T10:00:00+14:00"),
                 team="Alpha FC"),
            "Alpha FC", expected_competition="Test League",
            expected_season="2026/27",
            kickoff="2026-12-25T20:00:00+01:00",
            generation="2026-12-25")
        self.assertIsNotNone(payload, why)


class PartialProvenance(unittest.TestCase):
    def beside_full(self, partial):
        return ingest({
            "answered_wat": DATE, "xg": {"Alpha FC": full()},
            "teams": [partial]})

    def test_partial_sample_disagreement_conflicts(self):
        out, _cache = self.beside_full(
            proof(team="Alpha FC", xgf=1.6, n=13))
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("conflict",
                      records(out)[0]["still_missing_reason"])

    def test_partial_as_of_disagreement_conflicts(self):
        out, _cache = self.beside_full(
            proof(team="Alpha FC", xgf=1.6, n=12,
                  as_of="2026-12-20"))
        self.assertEqual(records(out)[0]["accepted"], 0,
                         records(out))
        self.assertIn("conflict",
                      records(out)[0]["still_missing_reason"])

    def test_agreeing_partial_accepts(self):
        out, _cache = self.beside_full(
            proof(team="Alpha FC", xgf=1.6, n=12))
        self.assertEqual(records(out)[0]["accepted"], 1,
                         records(out))


if __name__ == "__main__":
    unittest.main()
