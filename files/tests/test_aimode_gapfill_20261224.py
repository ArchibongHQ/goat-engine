"""Lane C gap engine: detector, queue, truth gate, consumption.

Peter rules under test: only fields Sportradar/gismo/SportyBet does
not supply are queued, thin and placeholder fixtures included, no
caps, accepted data used with no google_ai tag and no confidence
penalty, unknown never reads as zero, gismo always wins.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as agf  # noqa: E402
import data_consumption_census as dcc  # noqa: E402
import tier1_ratings  # noqa: E402

NOW = datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc)


def event(eid="sr:match:1", home="Alpha FC", away="Beta FC", **kw):
    base = {"eventId": eid, "home": home, "away": away,
            "league": "Test League",
            "kickoff_wat": "2026-12-24 19:00:00+01:00",
            "marketCount_listing": 220,
            "odds": {"markets": [{"name": "Total Corners"},
                                 {"name": "Both Teams To Score"}]},
            "stats": {}}
    base.update(kw)
    return base


def rows(team_scores):
    return [{"date": d, "opponent": o, "venue": v,
             "goals_for": gf, "goals_against": ga}
            for d, o, v, gf, ga in team_scores]


ARIO = rows([
    ("2026-12-16", "Shahin Bandar Ameri", "H", 0, 0),
    ("2026-12-07", "Sanat Mes Kerman", "A", 2, 0),
    ("2026-12-01", "Nirooye Zamini", "H", 0, 1),
    ("2026-11-23", "Kara Gostar Shabestar", "A", 0, 2),
    ("2026-11-16", "Saipa", "H", 0, 1),
    ("2026-11-09", "Foolad Khuzestan B", "A", 0, 0),
    ("2026-11-02", "FC Fard Alborz", "H", 0, 3),
    ("2026-10-27", "Pars Jonoubi Jam", "A", 0, 1),
    ("2026-10-20", "Palayesh Naft Bandar Abbas", "H", 4, 0),
    ("2026-10-12", "Beasat Kermanshah", "H", 2, 1),
])
ARIO_GISMO = [{"date": r["date"],
               "home": "Ario Eslamshahr" if r["venue"] == "H"
               else r["opponent"],
               "away": r["opponent"] if r["venue"] == "H"
               else "Ario Eslamshahr",
               "home_goals": r["goals_for"] if r["venue"] == "H"
               else r["goals_against"],
               "away_goals": r["goals_against"] if r["venue"] == "H"
               else r["goals_for"]} for r in ARIO]


class DetectorQueueTest(unittest.TestCase):
    def test_only_missing_fields_queued_present_never_queued(self):
        ev = event(xg={"home": {"xgf": 1.4, "xga": 1.1, "n": 15},
                       "away": {"xgf": 1.2, "xga": 1.3, "n": 15}},
                   referee={"name": "Jane Ref", "cards_per_match": 3.4})
        gaps = agf.detect_gaps([ev], now=NOW)
        fields = {(g["field"], g["side"]) for g in gaps}
        self.assertNotIn(("xg", "home"), fields)
        self.assertNotIn(("referee", None), fields)
        self.assertNotIn(("referee_card_avg", None), fields)
        self.assertIn(("injuries", "home"), fields)
        self.assertIn(("corners_for_against", "away"), fields)
        self.assertIn(("recent_results", "home"), fields)

    def test_thin_placeholder_included_and_boosted(self):
        thin = event("sr:match:thin", stats={})
        rich = event("sr:match:rich",
                     stats={"a": {"x": 1}, "b": {"x": 1}, "c": {"x": 1},
                            "d": {"x": 1}})
        gaps = agf.detect_gaps(
            [rich, thin], verdicts_by_id={
                "sr:match:thin": {"thin_data": True}}, now=NOW)
        thin_gaps = [g for g in gaps if g["eventId"] == "sr:match:thin"]
        self.assertTrue(thin_gaps)
        self.assertTrue(all(g["thin_data"] and g["placeholder"]
                            for g in thin_gaps))
        rich_xg = [g for g in gaps if g["eventId"] == "sr:match:rich"
                   and g["field"] == "xg"][0]
        thin_xg = [g for g in thin_gaps if g["field"] == "xg"][0]
        self.assertGreater(thin_xg["priority"], rich_xg["priority"])

    def test_queue_dedupes_team_and_referee_query_no_cap(self):
        evs = [event("sr:match:%d" % i, home="Alpha FC",
                     away="Team %d FC" % i) for i in range(30)]
        queue = agf.build_queue(agf.detect_gaps(evs, now=NOW))
        alpha_xg = [q for q in queue if q["field"] == "xg"
                    and q["team"] == "Alpha FC"]
        self.assertEqual(len(alpha_xg), 1)
        self.assertEqual(len(alpha_xg[0]["event_ids"]), 30)
        ref = [q for q in queue if q["query_kind"] == "referee_injuries"]
        self.assertEqual(len(ref), 30)  # one shared query per fixture
        batches = agf.plan_batches(queue, batch_size=6, shards=4)
        planned = [q for b in batches for q in b["queries"]]
        self.assertEqual(len(planned), len(queue))  # nothing capped away
        self.assertTrue(all(b["same_page"] for b in batches))
        self.assertEqual({b["shard"] for b in batches}, {0, 1, 2, 3})

    def test_past_kickoff_retained_but_ranked_last(self):
        now = datetime(2026, 12, 24, 13, 0, tzinfo=timezone.utc)
        past = event("sr:match:past", home="Past FC", away="Old FC",
                     kickoff_wat="2026-12-24 11:00:00+01:00")
        future = event("sr:match:future", home="Future FC",
                       away="Next FC",
                       kickoff_wat="2026-12-24 19:00:00+01:00")
        queue = agf.build_queue(agf.detect_gaps([past, future], now=now))
        self.assertEqual(queue[0]["eventId"], "sr:match:future")
        self.assertTrue(any(q["eventId"] == "sr:match:past"
                            for q in queue))

    def test_cache_resume_never_reasks_accepted(self):
        queue = agf.build_queue(agf.detect_gaps([event()], now=NOW))
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "cache.json")
            cache = agf.GapfillCache(path)
            cache.record(queue[0]["dedupe_key"], "accepted", {"x": 1})
            cache.record(queue[1]["dedupe_key"], "unknown")
            again = agf.GapfillCache(path)
            remaining = again.remaining(queue)
            keys = {q["dedupe_key"] for q in remaining}
            self.assertNotIn(queue[0]["dedupe_key"], keys)
            self.assertNotIn(queue[1]["dedupe_key"], keys)
            self.assertEqual(len(remaining), len(queue) - 2)


class TruthGateTest(unittest.TestCase):
    def test_ario_exact_block_accepted(self):
        out = agf.judge_stats_block(ARIO, "Ario Eslamshahr", ARIO_GISMO,
                                    "DWLLLDLLWW")
        self.assertEqual(out["verdict"], "accepted")
        self.assertEqual(out["counts"]["confirmed"], 10)
        self.assertEqual(len(out["usable_rows"]), 10)

    def test_one_conflict_quarantines_whole_block(self):
        bad = copy.deepcopy(ARIO)
        bad[0]["goals_for"] = 3  # Shenavar-style invented score
        out = agf.judge_stats_block(bad, "Ario Eslamshahr", ARIO_GISMO,
                                    "DWLLLDLLWW")
        self.assertEqual(out["verdict"], "quarantined")
        self.assertEqual(out["usable_rows"], [])

    def test_form_sequence_conflict_quarantines(self):
        out = agf.judge_stats_block(ARIO, "Ario Eslamshahr", [],
                                    "WWWWWWWWWW")
        self.assertEqual(out["verdict"], "quarantined")

    def test_unverifiable_only_block_insufficient(self):
        # Trabzonspor shape: sequence matches, nothing confirmed.
        out = agf.judge_stats_block(ARIO, "Trabzonspor", [],
                                    "DWLLLDLLWW")
        self.assertEqual(out["verdict"], "insufficient")
        self.assertEqual(out["counts"]["unverifiable"], 10)
        self.assertEqual(out["usable_rows"], [])

    def test_five_confirmed_unlocks_labelled_context(self):
        out = agf.judge_stats_block(ARIO, "Ario Eslamshahr",
                                    ARIO_GISMO[:5], "DWLLLDLLWW")
        self.assertEqual(out["verdict"], "accepted")
        self.assertEqual(out["counts"]["confirmed"], 5)
        context = [r for r in out["usable_rows"] if r["context_only"]]
        self.assertEqual(len(context), 5)

    def test_extract_gismo_matches_shape_and_dedupe(self):
        doc = [{"data": {"matches": [
            {"_id": 1, "teams": {"home": {"name": "Ario Eslamshahr"},
                                 "away": {"name": "Shahin"}},
             "result": {"home": 0, "away": 0},
             "time": {"date": "16/12/26"}},
            {"_id": 1, "teams": {"home": {"name": "Ario Eslamshahr"},
                                 "away": {"name": "Shahin"}},
             "result": {"home": 0, "away": 0},
             "time": {"date": "16/12/26"}},
            {"_id": 2, "teams": {"home": {"name": "Ario Eslamshahr"},
                                 "away": {"name": "Saipa"}},
             "result": {}, "time": {"date": "20/12/26"}},
        ]}}]
        ev = event(stats={"stats_season_fixtures": doc})
        out = agf.extract_gismo_matches([ev, ev])
        self.assertEqual(out, [{"date": "2026-12-16",
                                "home": "Ario Eslamshahr",
                                "away": "Shahin",
                                "home_goals": 0.0, "away_goals": 0.0}])

    def test_gismo_row_always_wins_merge(self):
        gismo = [{"date": "2026-12-16", "opponent": "Shahin",
                  "venue": "H", "goals_for": 0, "goals_against": 0}]
        usable = [{"date": "2026-12-16", "opponent": "Shahin",
                   "venue": "H", "goals_for": 9, "goals_against": 9},
                  {"date": "2026-12-07", "opponent": "Sanat",
                   "venue": "A", "goals_for": 2, "goals_against": 0}]
        merged = agf.merge_stats_rows(gismo, usable)
        self.assertEqual(merged[0]["goals_for"], 0)
        self.assertEqual(merged[0]["source"], "gismo")
        self.assertEqual(merged[1]["source"], "backfill")


class ConsumptionTest(unittest.TestCase):
    def _filled_event(self):
        ev = event()
        trace = agf.apply_gapfill(ev, [
            {"field": "xg", "side": "home", "status": "accepted",
             "value": {"xgf": 1.6, "xga": 1.0, "n": 16}},
            {"field": "xg", "side": "away", "status": "accepted",
             "value": {"xgf": 1.2, "xga": 1.4, "n": 16}},
            {"field": "referee", "side": None, "status": "found",
             "value": {"name": "Davut Dakul Celik",
                       "cards_per_match": 5.13}},
            {"field": "injuries", "side": "home", "status": "listed",
             "value": {"players": [{"name": "A Player",
                                    "status": "out"}]}},
            {"field": "injuries", "side": "away", "status": "unknown",
             "value": None},
            {"field": "corners_for_against", "side": "home",
             "status": "accepted",
             "value": {"for": 5.8, "against": 4.1, "n": 16}},
            {"field": "recent_results", "side": "home",
             "status": "accepted", "value": {"rows": ARIO}},
        ])
        return ev, trace

    def test_bucket_verdict_arbiter_report_all_consume(self):
        ev, trace = self._filled_event()
        verdict = {"eventId": ev["eventId"], "confidence": 72.0}
        agf.stamp_verdict(verdict, ev)
        # Bucket locations analysis reads.
        self.assertEqual(ev["oracle_xg"]["home"]["xgf"], 1.6)
        self.assertTrue(ev["statscoverage"]["xg_present"])
        self.assertEqual(ev["referee"]["name"], "Davut Dakul Celik")
        self.assertEqual(
            ev["oracle_stats"]["liveInjuries"]["home"]["count"], 1)
        # Unknown preserved, never zero.
        self.assertIsNone(ev["injuries"]["away"]["count"])
        self.assertEqual(ev["injuries"]["away"]["status"], "unknown")
        # Verdict stamped, confidence untouched, no google_ai tag.
        self.assertEqual(verdict["referee"]["cards_per_match"], 5.13)
        self.assertEqual(verdict["expected_goals_split"]["kind"], "xg")
        self.assertEqual(verdict["expected_goals_split"]["home"], 1.5)
        self.assertEqual(verdict["confidence"], 72.0)
        blob = json.dumps({"ev": ev, "verdict": verdict, "trace": trace})
        self.assertNotIn("google_ai", blob)
        self.assertNotIn("low_confidence", blob)
        # Consumption trace proves every surface.
        ct = verdict["gapfill_consumption"]
        for field in ("xg", "referee", "injuries", "recent_results",
                      "corners_for_against"):
            self.assertTrue(ct[field]["bucket"], field)
            self.assertTrue(ct[field]["arbiter"], field)
            self.assertTrue(ct[field]["report"], field)
        self.assertTrue(ct["xg"]["verdict"])
        self.assertTrue(ct["referee"]["verdict"])
        # Report line counts consumed values.
        line = agf.report_line([ev], [verdict])
        self.assertIn("expected goals pair 1 of 1", line)
        self.assertIn("referee 1 of 1", line)
        self.assertIn("unknown 1", line)
        # Census counts referee and injuries from the verdict.
        census = dcc.consumption_census([verdict], [ev])
        self.assertEqual(census["referee"]["present"], 1)
        self.assertEqual(census["injuries"]["present"], 1)
        self.assertEqual(
            census["expected_goals_split"]["present"], 1)

    def test_tier1_split_consumes_gapfill_pair_structured_wins(self):
        ev, _ = self._filled_event()
        split = tier1_ratings.expected_goals_split(ev, {})
        self.assertEqual(split["kind"], "xg")
        self.assertEqual(split["source"], "backfill_xg")
        self.assertEqual(split["total"], 2.6)
        ev["football_data"] = {"xg": {"home_season_xg_for": 2.0,
                                      "away_season_xg_for": 0.5}}
        split = tier1_ratings.expected_goals_split(ev, {})
        self.assertEqual(split["source"], "fd_xg_season")

    def test_arbiter_coverage_consumes_referee_injuries_xg(self):
        import arbiter_core
        ev, _ = self._filled_event()
        verdict = {"eventId": ev["eventId"]}
        agf.stamp_verdict(verdict, ev)
        fixture = dict(ev, verdict=verdict)
        slots = arbiter_core._coverage_slots(
            fixture, {"market": "Total Corners", "outcome": "Over"},
            "corners")
        self.assertEqual(slots["expected_goals"], 1.0)
        bare = arbiter_core._coverage_slots(
            {"verdict": {}}, {"market": "Total Corners",
                              "outcome": "Over"}, "corners")
        # Finding 23: context denominator stays weather, Elo and
        # news. Referee and injuries are separate evidence slots,
        # so filled evidence raises those slots and never moves
        # context by denominator change alone.
        self.assertEqual(slots["context"], bare["context"])
        self.assertGreater(slots["referee_evidence"],
                           bare["referee_evidence"])
        self.assertGreater(slots["injuries_evidence"],
                           bare["injuries_evidence"])

    def test_none_reported_never_confirmed_zero(self):
        ev = event()
        agf.apply_gapfill(ev, [
            {"field": "injuries", "side": "home",
             "status": "none_reported", "value": None}])
        self.assertEqual(ev["injuries"]["home"]["status"],
                         "none_reported")
        self.assertIsNone(ev["injuries"]["home"]["count"])

    def test_existing_structured_value_never_overwritten(self):
        ev = event(referee={"name": "Gismo Ref", "cards_per_match": 3.0},
                   xg={"home": {"xgf": 2.0, "xga": 0.9, "n": 10}})
        agf.apply_gapfill(ev, [
            {"field": "referee", "side": None, "status": "found",
             "value": {"name": "Other Ref", "cards_per_match": 9.9}},
            {"field": "xg", "side": "home", "status": "accepted",
             "value": {"xgf": 0.1, "xga": 3.0, "n": 1}},
        ])
        self.assertEqual(ev["referee"]["name"], "Gismo Ref")
        self.assertEqual(ev["referee"]["cards_per_match"], 3.0)
        self.assertEqual(ev["xg"]["home"]["xgf"], 2.0)


if __name__ == "__main__":
    unittest.main()
