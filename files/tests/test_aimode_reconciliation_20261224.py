#!/usr/bin/env python3
"""Reconciliation proof: one apply path, one scheduler, gates first.

Peter order 24 Dec 2026 13:33 WAT: AI Mode fills only needed gaps,
accepted data used at full weight with no downstream tag or
penalty, validator and truth gate before consumption, census
counts consumed separately from answered and attached.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aimode_consumption_census as census  # noqa: E402
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"


def event(eid="sr:match:1", home="Alpha FC", away="Beta FC"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "Test League",
            "kickoff_wat": DATE + "T20:00:00+01:00",
            "marketCount_listing": 100, "stats": {}}


def xg_record(team, xgf=1.6, xga=1.0, source=None, **extra):
    row = {"team": team, "xgf": xgf, "xga": xga, "matches": 12,
           "competition": "Test League", "season": "2026/27",
           "metric_kind": "measured_xg", "as_of": "2026-12-23",
           "source": source or
           "https://footystats.org/clubs/%s-1" % team.split()[0].lower()}
    row.update(extra)
    return row


class EventsFileLoadTest(unittest.TestCase):
    def test_slim_wrapper_and_list_load_empty_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "events_backfill_input.json"
            wrapper.write_text(json.dumps(
                {"date": None, "events": [event()]}))
            self.assertEqual(
                [e["eventId"] for e in gam.load_events_file(wrapper)],
                ["sr:match:1"])
            plain = Path(tmp) / "events.json"
            plain.write_text(json.dumps([event()]))
            self.assertEqual(len(gam.load_events_file(plain)), 1)
            empty = Path(tmp) / "events_backfilled.json"
            empty.write_text("[]")
            with self.assertRaises(ValueError):
                gam.load_events_file(empty)
            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{")
            with self.assertRaises(ValueError):
                gam.load_events_file(corrupt)


class EvidenceGateTest(unittest.TestCase):
    def ingest(self, payload, events=None):
        events = events or [event()]
        with tempfile.TemporaryDirectory() as tmp:
            evidence = Path(tmp) / "evidence"
            evidence.mkdir()
            (evidence / "cloud-test-20261224.json").write_text(
                json.dumps(payload))
            out = gam.ingest_evidence(events, DATE, tmp, evidence)
            applied = gam.apply_backfill_to_events(events, DATE, tmp)
            records = gam.stamp_consumption_records(
                out["records"], applied["events"])
            return out, applied, records

    def test_wat_range_and_cache_envelope_evidence_consumed(self):
        # Cloud batches stamp a West Africa Time range and cache
        # files carry the stamp per record. Neither shape may
        # quarantine the whole file as stale. League naming variant
        # plus season in the scope text, with no stated as-of, is
        # current-season data retrieved on the answered day.
        payload = {"answered_wat": DATE + " 13:38-13:40", "fixtures": [{
            "fixture": "Alpha FC vs Beta FC",
            "xg": [{"team": "Alpha FC", "xgf": 1.6, "xga": 1.0,
                    "n": 12, "competition": "Test Premier League 2026/27",
                    "metric_kind": "measured_xg",
                    "source_urls": [
                        "https://footystats.org/clubs/alpha-1"]}]}]}
        out, applied, records = self.ingest(payload)
        xg = [r for r in records if r["field"] == "expected_goals"]
        self.assertEqual(xg[0]["accepted"], 1, records)
        self.assertEqual(
            applied["events"][0]["xg"]["home"]["xgf"], 1.6)
        cache = {"alpha fc|premier league": {
            "record": {"team": "Alpha FC", "xgf": 1.6, "xga": 1.0,
                       "n": 12, "competition": "Test Premier League",
                       "metric_kind": "measured_xg", "season": None,
                       "source_urls": [
                           "https://footystats.org/clubs/alpha-1"]},
            "fetched_at": DATE + "T13:39:00+01:00"}}
        out, applied, records = self.ingest(cache)
        xg = [r for r in records if r["field"] == "expected_goals"]
        self.assertEqual(xg[0]["accepted"], 1, records)

    def test_stage_collectors_never_erase_evidence_referee_injuries(self):
        # Regression 24 Dec 2026: evidence ingestion wrote referee
        # and injuries detail stores, then the offline collector
        # pass overwrote both with empty raw-cache entries, so
        # accepted answers never landed on analysis events.
        payload = {"answered_wat": DATE + "T10:00:00+01:00",
                   "fixtures": [{
                       "fixture": "Alpha FC vs Beta FC",
                       "referee": "Ref One", "yellow_avg": 4.0,
                       "yellow_sample": 20,
                       "absences": "none publicly reported",
                       "xg": [xg_record("Alpha FC")]}]}
        with tempfile.TemporaryDirectory() as tmp:
            ev = Path(tmp) / "evidence"; ev.mkdir()
            (ev / "cloud-test-20261224.json").write_text(
                json.dumps(payload))
            out = gam.run_backfill_stage(
                [event()], DATE, tmp, evidence_dir=ev)
            row = out["events"][0]
            self.assertEqual(row["referee"]["name"], "Ref One")
            self.assertIn("injuries", row)
            # Landed is joined. Reader-proven consumed needs a
            # verdict stamp, which the stage cannot have yet.
            self.assertEqual(out["summary"]["joined"]["referee"], 1)
            self.assertEqual(out["summary"]["joined"]["injuries"], 1)
            self.assertEqual(out["summary"]["consumed"]["referee"], 0)
            self.assertEqual(out["summary"]["consumed"]["injuries"], 0)

    def test_valid_xg_consumed_generic_and_identity_quarantined(self):
        payload = {"answered_wat": DATE, "fixtures": [{
            "fixture": "Alpha FC vs Beta FC",
            "referee": "not publicly announced",
            "absences": "none publicly reported",
            "xg": [xg_record("Alpha FC"),
                   xg_record("Beta FC", source="https://footystats.org")],
            "profiles": [{
                "team": "Alpha FC",
                "summary": {"corners_for": 5.0, "corners_against": 4.0,
                            "corners_sample": 10}}]}]}
        _out, applied, records = self.ingest(payload)
        filled = applied["events"][0]
        self.assertEqual(filled["xg"]["home"]["xgf"], 1.6)
        self.assertEqual(filled["xg"]["home"]["src"], "backfill_xg")
        self.assertNotIn("away", filled["xg"])
        self.assertNotIn("google_ai", json.dumps(filled))
        by_field = {(r["field"], r.get("team")): r for r in records}
        self.assertEqual(
            by_field[("expected_goals", "Alpha FC")]["joined_bucket"], 1)
        self.assertEqual(
            by_field[("expected_goals", "Alpha FC")]["consumed"], 0)
        beta = by_field[("expected_goals", "Beta FC")]
        self.assertEqual(beta["accepted"], 0)
        self.assertIn("generic_source_url", beta["still_missing_reason"])
        corners = by_field[("corners", "Alpha FC")]
        self.assertEqual(corners["accepted"], 0)
        self.assertIn("truth_gate", corners["still_missing_reason"])
        injuries = [r for r in records if r["field"] == "injuries"][0]
        self.assertEqual(injuries["joined_bucket"], 1)
        self.assertEqual(injuries["consumed"], 0)
        self.assertEqual(injuries["availability_consumed"], 0)
        self.assertIsNone(filled["injuries"]["home_count"])
        self.assertIsNone(
            filled["injuries"]["home"]["missing_usual_starters"])
        self.assertEqual(filled["injuries"]["status"], "none_reported")

    def test_identity_flag_and_conflict_never_consume(self):
        payload = {"answered_wat": DATE, "fixtures": [{
            "fixture": "Alpha FC vs Beta FC",
            "xg": [xg_record("Alpha FC",
                             identity_flag="source slug other-club"),
                   xg_record("Beta FC")]}]}
        _out, applied, records = self.ingest(payload)
        self.assertNotIn("home", applied["events"][0].get("xg") or {})
        alpha = [r for r in records if r.get("team") == "Alpha FC"][0]
        self.assertIn("identity_flag", alpha["still_missing_reason"])

    def test_quarantine_only_field_is_not_funnel_alarm(self):
        records = [{"field": "corners", "unit_id": "Alpha FC",
                    "gap_before": 1, "queried": 1, "answered": 1,
                    "parsed": 1, "accepted": 0, "still_missing": 1,
                    "still_missing_reason": "truth_gate_quarantine"}]
        result = census.build_aimode_consumption_census(
            records=records, summary={"consumption_records": records,
                                      "xg": {"teams": 2, "consumed": 2}})
        self.assertEqual(
            [a["code"] for a in result["alarms"]],
            ["aimode_classification_conflict"])
        self.assertEqual(len(result["fields"]), 2)


class EvidenceMergeConflictTest(unittest.TestCase):
    """8928 merge: found evidence is never silently erased.

    Found against none-reported, and same-referee average or
    sample disagreement, quarantine both answers by name. An
    empty side of a found row never erases the other answer's
    named detail.
    """

    def collect(self, referee_entry, injuries_entry, answer,
                stale_store=False):
        with tempfile.TemporaryDirectory() as tmp:
            aimode = Path(tmp) / "google_ai_mode" / "aimode"
            aimode.mkdir(parents=True)
            for name, entry in (("referee", referee_entry),
                                ("injuries", injuries_entry)):
                if entry is not None:
                    (aimode / ("%s_%s.json" % (name, DATE))).write_text(
                        json.dumps({"entries": [entry]}))
            if stale_store:
                store = (Path(tmp) / "google_ai_mode" /
                         "oracle-store")
                store.mkdir(parents=True)
                (store / "injuries.json").write_text(json.dumps(
                    {"injuries": [{
                        "home": "Alpha FC", "away": "Beta FC",
                        "fixture_id": "sr:match:1",
                        "home_injuries": [{"name": "Jane Doe"}],
                        "away_injuries": [], "home_count": 1,
                        "away_count": 0, "home_status": "listed",
                        "away_status": "none_reported",
                        "source": "x", "fetchedAt": "x",
                        "evidence": "x"}]}))
            gam.collect_referee_injuries(
                [event()], DATE, tmp, lambda q: answer, sleep_s=0)
            out = {}
            for name in ("referee", "injuries"):
                rows = json.loads(
                    (aimode / ("%s_%s.json" % (name, DATE)))
                    .read_text())["entries"]
                out[name] = rows[0] if rows else {}
            store = (Path(tmp) / "google_ai_mode" / "oracle-store" /
                     "injuries.json")
            out["store_injuries"] = (
                json.loads(store.read_text()).get("injuries")
                if store.exists() else [])
            return out

    def test_found_vs_none_reported_quarantines_both_named(self):
        out = self.collect(
            {"eventId": "sr:match:1", "status": "found",
             "referee": "Ref One", "cards_avg": 4.0,
             "cards_sample": 20},
            {"eventId": "sr:match:1", "status": "found",
             "home_injuries": [{"name": "Jane Doe"}],
             "away_injuries": []},
            "Referee: not publicly announced.\nAlpha FC:\n"
            "No injuries reported.\nBeta FC:\n"
            "No injuries reported.")
        # Referee audit is unknown, so found evidence stands.
        self.assertEqual(out["referee"]["referee"], "Ref One")
        inj = out["injuries"]
        self.assertEqual(inj["status"], "quarantined")
        self.assertIn("conflicting_injuries_found_vs_none_reported",
                      inj["quarantine_reasons"][0])
        self.assertEqual(
            inj["conflict"]["existing"]["home_injuries"][0]["name"],
            "Jane Doe")
        self.assertEqual(inj["conflict"]["new"]["status"],
                         "none_reported")
        # Reverse: evidence none-reported, collector found names.
        out = self.collect(
            None,
            {"eventId": "sr:match:1", "status": "none_reported",
             "home_injuries": [], "away_injuries": []},
            "Alpha FC:\n- Jane Doe - injured (ruled out)\n"
            "Beta FC:\nNo injuries reported.", stale_store=True)
        self.assertEqual(out["injuries"]["status"], "quarantined")
        self.assertIn("found_vs_none_reported",
                      out["injuries"]["quarantine_reasons"][0])
        # Quarantined conflict never enters the consumer store.
        self.assertEqual(out["store_injuries"], [])

    def test_empty_side_found_never_erases_named_detail(self):
        out = self.collect(
            {"eventId": "sr:match:1", "status": "found",
             "referee": "", "cards_avg": 9.0},
            {"eventId": "sr:match:1", "status": "found",
             "home_injuries": [{"name": "Jane Doe"}],
             "away_injuries": []},
            "Referee: Ref Two. He averages 4.0 yellow cards "
            "per match.\nAlpha FC:\nNo injuries reported.\n"
            "Beta FC:\n- John Roe - injured (ruled out)")
        # Empty-name found row does not erase or poison the
        # named collector referee, average included.
        self.assertEqual(out["referee"]["referee"], "Ref Two")
        self.assertEqual(out["referee"]["avgYellowCards"], 4.0)
        inj = out["injuries"]
        self.assertEqual(inj["status"], "found")
        self.assertEqual(inj["home_injuries"][0]["name"], "Jane Doe")
        self.assertEqual(inj["away_injuries"][0]["name"], "John Roe")

    def test_same_referee_average_or_sample_conflict_quarantines(self):
        out = self.collect(
            {"eventId": "sr:match:1", "status": "found",
             "referee": "Ref One", "cards_avg": 4.0,
             "cards_sample": 20},
            None,
            "Referee: Ref One. He averages 3.0 yellow cards "
            "per match.\nAlpha FC:\nNo injuries reported.\n"
            "Beta FC:\nNo injuries reported.")
        ref = out["referee"]
        self.assertEqual(ref["status"], "quarantined")
        self.assertIn("conflicting_referee_answers",
                      ref["quarantine_reasons"][0])
        self.assertEqual(ref["conflict"]["existing"]["cards_avg"], 4.0)
        self.assertEqual(ref["conflict"]["new"]["avgYellowCards"], 3.0)


    def test_top_scorer_only_found_vs_none_quarantines(self):
        out = self.collect(
            None,
            {"eventId": "sr:match:1", "status": "found",
             "home_injuries": [], "away_injuries": [],
             "home_top_scorer_out": True},
            "Alpha FC:\nNo injuries reported.\n"
            "Beta FC:\nNo injuries reported.")
        self.assertEqual(out["injuries"]["status"], "quarantined")

    def test_existing_only_found_row_reaches_store(self):
        out = self.collect(
            {"eventId": "sr:match:1", "status": "found",
             "referee": "Ref One", "cards_avg": 4.0,
             "cards_sample": 20},
            None, None)
        self.assertEqual(out["referee"]["referee"], "Ref One")
        self.assertEqual(out["referee"]["home"], "Alpha FC")

    def test_summary_consumed_needs_accepted_joined_record(self):
        joined, consumed = gam._joined_consumed(
            {"referee": 1, "injuries": 1},
            [{"field": "referee", "eventId": "sr:match:1",
              "consumed": 1, "accepted": 0, "joined_bucket": 0},
             {"field": "injuries", "eventId": "",
              "consumed": 1, "accepted": 1, "joined_bucket": 1},
             {"field": "injuries", "eventId": "sr:match:1",
              "consumed": 1, "accepted": 1, "joined_bucket": 1}])
        self.assertEqual(joined, {"referee": 1, "injuries": 1})
        self.assertEqual(consumed, {"referee": 0, "injuries": 1})


class EligibilitySchedulerTest(unittest.TestCase):
    def test_women_youth_reserve_eligible_simulated_excluded(self):
        kept, excluded = gam.eligible_fixtures([
            {"eventId": "1", "home": "Alpha Women", "away": "Beta U21",
             "league": "Women League"},
            {"eventId": "2", "home": "Alpha Srl", "away": "Beta",
             "league": "SRL"}])
        self.assertEqual([row["eventId"] for row in kept], ["1"])
        self.assertEqual(excluded[0]["reason"], "srl_simulated")

    def test_scheduler_captcha_switches_route_pairing_kept(self):
        routes = [("vm", lambda q: "unusual traffic recaptcha"),
                  ("cloud", lambda q: "answer " + q)]
        result = gam.run_query_queue(
            [{"query": "q1"}, {"query": "q2"}], routes, workers=1)
        self.assertEqual(result["answers"],
                         {"q1": "answer q1", "q2": "answer q2"})
        self.assertEqual(result["blocked_routes"], ["vm"])
        self.assertEqual(
            result["scheduler"],
            "aimode_backfill_schedule.run_backfill")


class StatsTruthGateTest(unittest.TestCase):
    def test_false_stats_block_quarantined_before_apply(self):
        ev = event()
        # Gismo says Alpha lost 0-3 on 20 Dec; cache claims a 2-1 win.
        ev["stats"] = {"stats_season_fixtures": [{"data": {"matches": [{
            "_id": "m1", "time": {"date": "20/12/26"},
            "teams": {"home": {"name": "Alpha FC"},
                      "away": {"name": "Rivals 0"}},
            "result": {"home": 0, "away": 3}}]}}]}
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = (Path(tmp) / "google_ai_mode" / "stats_aimode"
                         / DATE)
            cache_dir.mkdir(parents=True)
            rows = [{"date": "2026-12-%02d" % (20 - i),
                     "opponent": "Rivals %d" % i, "venue": "H",
                     "gf": 2, "ga": 1, "ht_for": 1, "ht_against": 0}
                    for i in range(6)]
            entry = {"status": "ok", "sides": {
                "home": {"status": "ok", "rows": rows},
                "away": {"status": "ok", "rows": rows}}}
            (cache_dir / "sr_match_1.json").write_text(
                json.dumps(entry))
            # Cache filename comes from the Oracle tool; write via it.
            tool = gam.oracle_tool("fetch_stats_aimode")
            path = tool.cache_file(
                Path(tmp) / "google_ai_mode" / "stats_aimode",
                DATE, "sr:match:1")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(entry))
            applied = gam.apply_stats_cache([ev], DATE, tmp)
        self.assertEqual(applied["filled"], 0)
        self.assertTrue(applied["quarantined"])
        self.assertNotIn("recentGoals",
                         applied["events"][0]["stats"])


class MergeIntoRunTest(unittest.TestCase):
    def test_backfilled_fields_merge_into_full_events_gap_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            full = [dict(event(), xg={"home": {"xgf": 9.9}})]
            Path(tmp, "events.json").write_text(json.dumps(full))
            backfilled = [dict(event(), xg={
                "home": {"xgf": 1.6}, "away": {"xgf": 1.2}},
                referee={"name": "Ref One"},
                backfill_fields=["xg", "referee"])]
            result = gam.merge_backfilled_into_run(backfilled, tmp)
            merged = json.loads(Path(tmp, "events.json").read_text())
        self.assertEqual(result["merged"], 1)
        self.assertEqual(merged[0]["xg"]["home"]["xgf"], 9.9)
        self.assertEqual(merged[0]["xg"]["away"]["xgf"], 1.2)
        self.assertEqual(merged[0]["referee"]["name"], "Ref One")


if __name__ == "__main__":
    unittest.main()
