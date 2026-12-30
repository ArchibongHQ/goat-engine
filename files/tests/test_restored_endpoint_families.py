#!/usr/bin/env python3
"""Synthetic tests for the restored endpoint families.

Every payload here is synthetic and labelled as such. No network
call is made. Run from files with the unittest module naming this
test file.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import restored_endpoint_families as ref

NOW = "2026-12-21T05:30:00+00:00"


def event(**kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "league": "Synthetic League"}
    base.update(kw)
    return base


def record(family, **kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "retrieved_at": NOW,
            "source": "synthetic lawful route",
            "value": {"note": "synthetic context"}}
    base.update(kw)
    return {family: [base]}


class TestRegistry(unittest.TestCase):
    def test_thirteen_families_in_three_groups(self):
        # Deviation audit, 24 Dec 2026: Apify Flashscore, the
        # unused OpenWeather key and OpenClaw are discarded and do
        # not return renamed as substitutes.
        self.assertEqual(len(ref.REGISTRY), 13)
        for discarded in ("apify_flashscore_actor",
                          "openweather_dead_config",
                          "openclaw_gateway"):
            self.assertNotIn(discarded, ref.REGISTRY)
        counts = {}
        for spec in ref.REGISTRY.values():
            counts[spec["group"]] = counts.get(spec["group"], 0) + 1
            if (spec["group"] in ref.DECISION_GROUPS
                    and spec["role"] == "decision_maker"):
                self.assertGreater(spec["weight"], 0.0)
                self.assertTrue(spec["affects_selections"])
            elif spec["role"] == "audit":
                # Audit fence: perplexity and gemini families are
                # recorded at weight zero and never move a pick.
                self.assertEqual(spec["weight"], 0.0)
                self.assertFalse(spec["affects_selections"])
            else:
                self.assertEqual(spec["weight"], 0.0)
                self.assertFalse(spec["affects_selections"])
            self.assertTrue(spec["lawful_route"])
            self.assertTrue(spec["terms_blocker"])
            self.assertTrue(spec["consumer"])
        self.assertEqual(counts, ref.EXPECTED_GROUPS)


class TestAttach(unittest.TestCase):
    def test_present_record_consumed_with_provenance(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("espn_fixture_discovery"),
            retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(
            block["espn_fixture_discovery"]["status"], "present")
        self.assertEqual(
            block["espn_fixture_discovery"]["source"],
            "synthetic lawful route")
        self.assertEqual(
            out["coverage"]["espn_fixture_discovery"]["present"], 1)
        entry = [e for e in out["consumption_ledger"]
                 if e["family"] == "espn_fixture_discovery"][0]
        # Audit-only family: presence is not consumption. The row
        # stays unread until a downstream consumer reads it.
        self.assertEqual(entry["present"], 1)
        self.assertEqual(entry["consumed"], 0)
        self.assertEqual(entry["unread"], 1)
        self.assertEqual(entry["affected"], 0)

    def test_missing_family_named_honestly(self):
        events = [event()]
        out = ref.attach_restored_context(events, {},
                                          retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(len(block), 13)
        for row in block.values():
            self.assertEqual(row["status"], "missing")
            self.assertTrue(row["reason"])
            self.assertTrue(row["lawful_route"])
        self.assertEqual(len(out["consumption_ledger"]), 13)
        for entry in out["consumption_ledger"]:
            self.assertFalse(entry["consumed"])
            self.assertTrue(entry["honest_gap"])

    def test_identity_mismatch_never_attaches(self):
        events = [event()]
        bad = record("betfair_exchange", eventId="sr:match:999")
        ref.attach_restored_context(events, bad, retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "betfair_exchange"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("identity", row["reason"])

    def test_no_fixture_added_and_simulated_excluded(self):
        events = [event(), event(eventId="sr:match:2",
                                 league="SRL Simulated League")]
        out = ref.attach_restored_context(
            events, record("flashscore_fixture_discovery"),
            retrieved_at=NOW)
        self.assertEqual(len(events), 2)
        self.assertEqual(out["eligible_fixtures"], 1)
        self.assertEqual(
            events[1]["restored_endpoint_context"]["status"],
            "excluded_simulated_fixture")

    def test_language_model_context_unverified_and_no_price(self):
        events = [event()]
        ref.attach_restored_context(
            events, record("google_ai_mode", value={"lean": "home"}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"]["google_ai_mode"]
        self.assertTrue(row["unverified"])
        self.assertGreater(row["weight"], 0.0)
        events = [event()]
        priced = record("gemini_odds_gap_fill",
                        value={"odds": 1.9})
        ref.attach_restored_context(events, priced,
                                    retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "gemini_odds_gap_fill"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("model price refused", row["reason"])

    def test_decision_signal_contributes_capped(self):
        events = [event()]
        records = {}
        for family in ("betfair_exchange", "live_odds_consensus",
                       "perplexity_platform_predictions",
                       "fixture_intel_panel", "google_ai_mode",
                       "gemini_odds_gap_fill"):
            records.update(record(family, value={"lean": "home"}))
        ref.attach_restored_context(events, records,
                                    retrieved_at=NOW)
        signal = events[0]["restored_decision_signal"]
        self.assertTrue(signal["affects_selections"])
        # Four decision makers contribute. The two audit families
        # stay present but unread, never counted as consumed.
        self.assertEqual(len(signal["contributions"]), 4)
        self.assertEqual(
            {c["family"] for c in signal["contributions"]},
            {"betfair_exchange", "live_odds_consensus",
             "fixture_intel_panel", "google_ai_mode"})
        self.assertLessEqual(signal["score"], ref.DECISION_SIGNAL_CAP)
        self.assertGreater(signal["score"], 0.0)

    def test_duplicate_records_first_wins_and_is_named(self):
        events = [event()]
        first = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                 "away": "Beta United", "retrieved_at": NOW,
                 "source": "first lawful source",
                 "value": {"market": "1X2",
                           "fair_probs": {"Home": 0.60}}}
        second = dict(first, source="second lawful source",
                      value={"market": "1X2",
                             "fair_probs": {"Home": 0.40}})
        summary = ref.attach_restored_context(
            events, {"live_odds_consensus": [first, second]},
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["source"], "first lawful source")
        self.assertEqual(row["value"]["fair_probs"]["Home"], 0.60)
        self.assertEqual(row["duplicate_records"], 1)
        self.assertEqual(row["duplicate_sources"],
                         ["second lawful source"])
        coverage = summary["coverage"]["live_odds_consensus"]
        self.assertEqual(coverage["duplicate_records"], 1)

    def test_list_event_identifier_refused_by_name(self):
        events = [event()]
        hostile = {"eventId": ["sr:match:12345678"],
                   "home": "Alpha FC", "away": "Beta United",
                   "retrieved_at": NOW, "source": "hostile source",
                   "value": {"note": "synthetic hostile"}}
        summary = ref.attach_restored_context(
            events, {"espn_fixture_discovery": [hostile]},
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("no lawful record", row["reason"])
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual(coverage["refused_records"], 1)
        self.assertIn("event identifier is not lawful text",
                      coverage["refused_reason"])

    def test_list_event_identifier_on_event_does_not_crash(self):
        events = [event(eventId=["sr:match:12345678"])]
        ref.attach_restored_context(
            events, record("espn_fixture_discovery"),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")

    def test_duplicate_source_copy_is_bounded(self):
        events = [event()]
        first = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                 "away": "Beta United", "retrieved_at": NOW,
                 "source": "first lawful source",
                 "value": {"note": "synthetic context",
                           "lean": "home"}}
        duplicates = [dict(first, source="x" * 5000)
                      for _ in range(149)]
        duplicates.append(dict(first, source=["y"] * 5000))
        summary = ref.attach_restored_context(
            events,
            {"live_odds_consensus": [first] + duplicates},
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["duplicate_records"], 150)
        self.assertLessEqual(len(row["duplicate_sources"]), 100)
        self.assertEqual(row["duplicate_sources_omitted"], 50)
        for source in row["duplicate_sources"]:
            self.assertIsInstance(source, str)
            self.assertLessEqual(len(source), 200)
        coverage = summary["coverage"]["live_odds_consensus"]
        self.assertEqual(coverage["duplicate_records"], 150)

    def test_first_source_huge_text_is_bounded_with_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("espn_fixture_discovery", source="x" * 100000),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["source"], "x" * 200)
        self.assertEqual(row["source_length"], 100000)
        self.assertTrue(row["source_truncated"])

    def test_first_source_huge_list_named_by_type_and_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("live_odds_consensus", source=["y"] * 100000,
                   value={"lean": "home"}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertIsInstance(row["source"], str)
        self.assertIn("list", row["source"])
        self.assertIn("100000", row["source"])
        self.assertLessEqual(len(row["source"]), 200)
        self.assertEqual(row["source_length"], 100000)
        contribution = events[0]["restored_decision_signal"][
            "contributions"][0]
        self.assertEqual(contribution["source"], row["source"])

    def test_first_source_non_text_named_on_problem_row(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("gemini_odds_gap_fill", source={"a": "b" * 5000},
                   value={"odds": 1.9}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "gemini_odds_gap_fill"]
        self.assertEqual(row["status"], "missing")
        self.assertIsInstance(row["source"], str)
        self.assertIn("dict", row["source"])
        self.assertLessEqual(len(row["source"]), 200)
        self.assertEqual(row["source_length"], 1)

    def test_first_source_lawful_and_exact_bound_unchanged(self):
        for source in ("synthetic lawful route", "z" * 200):
            events = [event()]
            ref.attach_restored_context(
                events,
                record("espn_fixture_discovery", source=source),
                retrieved_at=NOW)
            row = events[0]["restored_endpoint_context"][
                "espn_fixture_discovery"]
            self.assertEqual(row["source"], source)
            self.assertNotIn("source_length", row)
            self.assertNotIn("source_truncated", row)

    def test_retrieved_at_huge_text_is_bounded_with_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("espn_fixture_discovery",
                   retrieved_at="x" * 100000),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["retrieved_at"], "x" * 200)
        self.assertEqual(row["retrieved_at_length"], 100000)
        self.assertTrue(row["retrieved_at_truncated"])

    def test_retrieved_at_huge_list_named_by_type_and_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("espn_fixture_discovery",
                   retrieved_at=["y"] * 100000),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertIsInstance(row["retrieved_at"], str)
        self.assertIn("list", row["retrieved_at"])
        self.assertIn("100000", row["retrieved_at"])
        self.assertLessEqual(len(row["retrieved_at"]), 200)
        self.assertEqual(row["retrieved_at_length"], 100000)

    def test_retrieved_at_non_text_named_on_problem_row(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("gemini_odds_gap_fill",
                   retrieved_at={"a": "b" * 5000},
                   value={"odds": 1.9}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "gemini_odds_gap_fill"]
        self.assertEqual(row["status"], "missing")
        self.assertIsInstance(row["retrieved_at"], str)
        self.assertIn("dict", row["retrieved_at"])
        self.assertLessEqual(len(row["retrieved_at"]), 200)
        self.assertEqual(row["retrieved_at_length"], 1)

    def test_caller_retrieved_at_huge_text_bounded_everywhere(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("live_odds_consensus",
                           value={"lean": "home"}),
            retrieved_at="x" * 100000)
        block = events[0]["restored_endpoint_context"]
        missing = block["espn_fixture_discovery"]
        self.assertEqual(missing["retrieved_at"], "x" * 200)
        self.assertEqual(missing["retrieved_at_length"], 100000)
        self.assertTrue(missing["retrieved_at_truncated"])
        for entry in out["consumption_ledger"]:
            self.assertEqual(entry["recorded_at"], "x" * 200)
            self.assertEqual(entry["recorded_at_length"], 100000)
            self.assertTrue(entry["recorded_at_truncated"])
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["recorded_at"], "x" * 200)
        self.assertEqual(signal["recorded_at_length"], 100000)
        self.assertTrue(signal["recorded_at_truncated"])
        self.assertEqual(out["retrieved_at"], "x" * 200)
        self.assertEqual(out["retrieved_at_length"], 100000)
        self.assertTrue(out["retrieved_at_truncated"])

    def test_retrieved_at_lawful_and_exact_bound_unchanged(self):
        for stamp in (NOW, "z" * 200):
            events = [event()]
            out = ref.attach_restored_context(
                events,
                record("espn_fixture_discovery",
                       retrieved_at=stamp),
                retrieved_at=stamp)
            row = events[0]["restored_endpoint_context"][
                "espn_fixture_discovery"]
            self.assertEqual(row["retrieved_at"], stamp)
            self.assertNotIn("retrieved_at_length", row)
            self.assertNotIn("retrieved_at_truncated", row)
            missing = events[0]["restored_endpoint_context"][
                "betfair_exchange"]
            self.assertEqual(missing["retrieved_at"], stamp)
            self.assertNotIn("retrieved_at_length", missing)
            self.assertEqual(out["retrieved_at"], stamp)
            self.assertNotIn("retrieved_at_length", out)
            for entry in out["consumption_ledger"]:
                self.assertEqual(entry["recorded_at"], stamp)
                self.assertNotIn("recorded_at_length", entry)
            signal = events[0]["restored_decision_signal"]
            self.assertEqual(signal["recorded_at"], stamp)
            self.assertNotIn("recorded_at_length", signal)

    def test_empty_identifier_never_matches(self):
        events = [event(eventId="")]
        summary = ref.attach_restored_context(
            events, record("espn_fixture_discovery", eventId=""),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual(coverage["refused_records"], 1)
        self.assertEqual(coverage["present"], 0)

    def test_refused_reason_not_repeated_per_missing_fixture(self):
        events = [event(), event(eventId="sr:match:2",
                                 home="Gamma FC", away="Delta FC")]
        lawful = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                  "away": "Beta United", "retrieved_at": NOW,
                  "source": "synthetic lawful route",
                  "value": {"note": "synthetic context"}}
        hostile = dict(lawful, eventId=["sr:match:2"])
        summary = ref.attach_restored_context(
            events, {"espn_fixture_discovery": [lawful, hostile]},
            retrieved_at=NOW)
        row = events[1]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("identity mismatch", row["reason"])
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual(coverage["refused_records"], 1)
        self.assertIn("not lawful text", coverage["refused_reason"])

    def test_duplicate_count_excludes_unknown_fixtures(self):
        events = [event()]
        first = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                 "away": "Beta United", "retrieved_at": NOW,
                 "source": "first lawful source",
                 "value": {"note": "synthetic context",
                           "lean": "home"}}
        unknown = dict(first, eventId="sr:match:unknown",
                       source="unknown source")
        summary = ref.attach_restored_context(
            events,
            {"live_odds_consensus": [first, dict(first),
                                     unknown, dict(unknown),
                                     dict(unknown)]},
            retrieved_at=NOW)
        coverage = summary["coverage"]["live_odds_consensus"]
        self.assertEqual(coverage["duplicate_records"], 1)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["duplicate_records"], 1)

    def test_oversized_value_refused_not_echoed(self):
        for value in ({"note": "x" * 100000},
                      {"nested": [{"note": "y" * 5000}] * 20},
                      "z" * 100000):
            events = [event()]
            ref.attach_restored_context(
                events,
                record("live_odds_consensus", value=value),
                retrieved_at=NOW)
            row = events[0]["restored_endpoint_context"][
                "live_odds_consensus"]
            self.assertEqual(row["status"], "missing")
            self.assertIsNone(row["value"])
            self.assertIn("value exceeds", row["reason"])
            signal = events[0]["restored_decision_signal"]
            self.assertEqual(signal["contributions"], [])

    def test_lawful_value_unchanged(self):
        value = {"note": "synthetic context", "lean": "home",
                 "score": 0.5, "tags": ["a", "b"]}
        events = [event()]
        ref.attach_restored_context(
            events, record("live_odds_consensus", value=value),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["value"], value)


class TestEspnRssProducer(unittest.TestCase):
    """Lane 1137: the ESPN fixture discovery family had a consumer
    and a lawful route naming the public ESPN soccer news feed, but
    no producer converted the news rows the pipeline already writes
    into restored family records, so the family read missing on
    every fixture. Synthetic rows only, no network."""

    def _write_rss(self, folder, teams):
        import json
        path = os.path.join(folder, "rss_news_2026-12-26.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"fetched_at_utc": "2026-12-25T22:00:00Z",
                       "date": "2026-12-26",
                       "feeds": [{"name": "espn", "status": "ok"}],
                       "teams": teams}, handle)
        return path

    def test_espn_rows_become_present_context_weight_zero(self):
        import tempfile
        import selector_data_scoring as scoring
        events = [event(), event(eventId="sr:match:87654321",
                                 home="Gamma Rovers",
                                 away="Delta City")]
        with tempfile.TemporaryDirectory() as folder:
            self._write_rss(folder, {
                "alpha": [{
                    "source": "espn",
                    "summary": "Alpha FC name squad for Beta United",
                    "category": "team_news", "polarity": "neutral",
                    "sourceDateUtc": NOW, "guid": "synthetic-1"}],
                "beta_united": [{
                    "source": "bbc_sport",
                    "summary": "BBC row must not fill the ESPN family",
                    "guid": "synthetic-2"}],
            })
            records = ref.records_from_rss_news(
                folder, events, "2026-12-26T05:30:00+00:00",
                run_date="2026-12-26")
        self.assertEqual(list(records), ["espn_fixture_discovery"])
        self.assertEqual(len(records["espn_fixture_discovery"]), 1)
        summary = ref.attach_restored_context(
            events, records, retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["weight"], 0.0)
        self.assertFalse(row["affects_selections"])
        self.assertEqual(row["value"]["matched_sides"], ["home"])
        self.assertEqual(row["value"]["news_count"], 1)
        other = events[1]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(other["status"], "missing")
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual((coverage["present"], coverage["eligible"]),
                         (1, 2))
        # Named reader: the selector news score reads the restored
        # decision signal. A weight zero context family plainly does
        # not change that selection input.
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["score"], 0.0)
        self.assertEqual(signal["contributions"], [])
        self.assertEqual(
            scoring.news_score(
                {"restored_decision_signal": signal}),
            scoring.news_score({}))

    def test_missing_rss_file_yields_no_records(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(
                ref.records_from_rss_news(folder, [event()], NOW), {})


RUN_NOW = "2026-12-26T05:30:00+00:00"


def espn_row(summary, guid="synthetic-guid-1"):
    return {"source": "espn", "summary": summary,
            "category": "team_news", "polarity": "neutral",
            "sourceDateUtc": "2026-12-25T21:00:00Z", "guid": guid,
            "raw": {"title": summary, "description": "",
                    "source": "espn"}}


class TestEspnProducerIdentity(unittest.TestCase):
    """Lane 1150: lane 1143 blocked the ESPN producer because one
    row could mark senior, youth, and reserve fixtures present, a
    one-team row claimed a fixture cross-check, the slug did not
    mirror the news route, and stale files read as fresh."""

    def _records(self, teams, events, filename="rss_news_2026-12-26.json",
                 payload_date="2026-12-26",
                 fetched="2026-12-25T22:00:00Z", extra_files=None):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            def write(name, date, teams_value):
                with open(os.path.join(folder, name), "w",
                          encoding="utf-8") as handle:
                    json.dump({"fetched_at_utc": fetched,
                               "date": date,
                               "feeds": [{"name": "espn",
                                          "status": "ok"}],
                               "teams": teams_value}, handle)
            if filename:
                write(filename, payload_date, teams)
            for name, date, value in extra_files or []:
                write(name, date, value)
            return ref.records_from_rss_news(
                folder, events, RUN_NOW, run_date="2026-12-26")

    def _collision_events(self):
        return [
            event(eventId="sr:match:1", home="Alpha FC",
                  away="Beta United"),
            event(eventId="sr:match:2", home="Alpha U21",
                  away="Gamma Rovers"),
            event(eventId="sr:match:3", home="Alpha B",
                  away="Delta City"),
        ]

    def test_senior_row_never_marks_youth_or_reserve_present(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            self._collision_events())
        rows = records.get("espn_fixture_discovery") or []
        self.assertEqual([r["eventId"] for r in rows], ["sr:match:1"])

    def test_youth_row_marks_only_the_youth_fixture(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha U21 name squad for Gamma Rovers")]},
            self._collision_events())
        rows = records.get("espn_fixture_discovery") or []
        self.assertEqual([r["eventId"] for r in rows], ["sr:match:2"])

    def test_row_naming_no_opponent_claims_no_cross_check(self):
        records = self._records(
            {"alpha": [espn_row("Alpha only, no opponent named")]},
            [event()])
        self.assertEqual(records, {})

    def test_ambiguous_candidate_fixtures_get_no_record(self):
        events = [event(eventId="sr:match:1"),
                  event(eventId="sr:match:2")]
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]}, events)
        self.assertEqual(records, {})

    def test_slug_parity_with_news_route(self):
        import rss_news
        for name in ("Alpha U21 FC", "Alpha II FC", "Alpha B FC",
                     "Alpha FC", "Beta United", "Gamma Rovers SC",
                     "Delta City AFC", "Epsilon U23 CF"):
            self.assertEqual(ref._rss_slug(name),
                             rss_news.slugify(name), name)

    def test_stale_file_only_yields_no_records(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [event()], filename="rss_news_2026-12-20.json",
            payload_date="2026-12-20")
        self.assertEqual(records, {})

    def test_future_and_misnamed_files_never_beat_run_date(self):
        current = {"alpha": [espn_row(
            "Alpha FC name squad for Beta United", guid="current")]}
        future = {"alpha": [espn_row(
            "Alpha FC future squad for Beta United", guid="future")]}
        records = self._records(
            current, [event()],
            extra_files=[("rss_news_2027-01-01.json", "2027-01-01",
                          future),
                         ("rss_news_zzz.json", "2026-12-26", future)])
        rows = records["espn_fixture_discovery"]
        self.assertEqual(rows[0]["value"]["headlines"],
                         ["Alpha FC name squad for Beta United"])

    def test_payload_date_mismatch_yields_no_records(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [event()], payload_date="2026-12-20")
        self.assertEqual(records, {})

    def test_retrieved_time_and_source_dates_are_honest(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [event()])
        row = records["espn_fixture_discovery"][0]
        self.assertEqual(row["retrieved_at"], "2026-12-25T22:00:00Z")
        self.assertEqual(row["value"]["news_file_date"],
                         "2026-12-26")
        self.assertEqual(row["value"]["source_dates"],
                         ["2026-12-25T21:00:00Z"])

    def test_duplicate_rows_dedupe_by_guid(self):
        row = espn_row("Alpha FC name squad for Beta United")
        records = self._records(
            {"alpha": [row, dict(row)], "beta_united": [dict(row)]},
            [event()])
        value = records["espn_fixture_discovery"][0]["value"]
        self.assertEqual(value["news_count"], 1)
        self.assertEqual(len(value["headlines"]), 1)
        self.assertEqual(value["matched_sides"], ["home", "away"])

    def test_missing_event_identifier_skipped(self):
        bad = event()
        del bad["eventId"]
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]}, [bad])
        self.assertEqual(records, {})

    def test_duplicate_event_identifier_emits_once(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [event(), event()])
        self.assertEqual(
            len(records["espn_fixture_discovery"]), 1)

    def test_simulated_fixture_still_excluded(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [event(league="SRL Simulated League")])
        self.assertEqual(records, {})


def sky_row(summary, guid="synthetic-sky-1"):
    return {"source": "sky_sports", "summary": summary,
            "category": "team_news", "polarity": "neutral",
            "sourceDateUtc": "2026-12-25T21:00:00Z", "guid": guid,
            "raw": {"title": summary, "description": "",
                    "source": "sky_sports"}}


class TestSkySportsProducer(unittest.TestCase):
    """Lane 1170: Sky Sports rows were written by the news route
    but never converted into restored records. The conversion
    reuses the ESPN identity law from lanes 1150 and 1163.
    Synthetic rows only, no network."""

    def _records(self, teams, events,
                 filename="rss_news_2026-12-26.json",
                 payload_date="2026-12-26",
                 fetched="2026-12-25T22:00:00Z", extra_files=None):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            def write(name, date, teams_value):
                with open(os.path.join(folder, name), "w",
                          encoding="utf-8") as handle:
                    json.dump({"fetched_at_utc": fetched,
                               "date": date,
                               "feeds": [{"name": "sky_sports",
                                          "status": "ok"}],
                               "teams": teams_value}, handle)
            if filename:
                write(filename, payload_date, teams)
            for name, date, value in extra_files or []:
                write(name, date, value)
            return ref.records_from_rss_news(
                folder, events, RUN_NOW, run_date="2026-12-26")

    def _collision_events(self):
        return [
            event(eventId="sr:match:1", home="Alpha FC",
                  away="Beta United"),
            event(eventId="sr:match:2", home="Alpha U21",
                  away="Gamma Rovers"),
            event(eventId="sr:match:3", home="Alpha B",
                  away="Delta City"),
        ]

    def test_sky_rows_become_present_context_weight_zero(self):
        import selector_data_scoring as scoring
        events = [event(), event(eventId="sr:match:87654321",
                                 home="Gamma Rovers",
                                 away="Delta City")]
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United")]}, events)
        self.assertEqual(list(records),
                         ["sky_sports_fixture_discovery"])
        summary = ref.attach_restored_context(
            events, records, retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "sky_sports_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["weight"], 0.0)
        self.assertFalse(row["affects_selections"])
        self.assertEqual(row["value"]["matched_sides"], ["home"])
        self.assertEqual(row["value"]["news_count"], 1)
        self.assertEqual(row["retrieved_at"], "2026-12-25T22:00:00Z")
        coverage = summary["coverage"]["sky_sports_fixture_discovery"]
        self.assertEqual((coverage["present"], coverage["eligible"]),
                         (1, 2))
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["score"], 0.0)
        self.assertEqual(signal["contributions"], [])
        self.assertEqual(
            scoring.news_score(
                {"restored_decision_signal": signal}),
            scoring.news_score({}))

    def test_espn_and_bbc_rows_never_fill_sky_family(self):
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United"),
                {"source": "bbc_sport",
                 "summary": "Alpha FC name squad for Beta United",
                 "guid": "synthetic-bbc-1"}]}, [event()])
        self.assertNotIn("sky_sports_fixture_discovery", records)
        self.assertEqual(
            len(records.get("espn_fixture_discovery") or []), 1)

    def test_senior_row_never_marks_youth_or_reserve_present(self):
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United")]},
            self._collision_events())
        rows = records.get("sky_sports_fixture_discovery") or []
        self.assertEqual([r["eventId"] for r in rows], ["sr:match:1"])

    def test_youth_row_marks_only_the_youth_fixture(self):
        records = self._records(
            {"alpha": [sky_row(
                "Alpha U21 name squad for Gamma Rovers")]},
            self._collision_events())
        rows = records.get("sky_sports_fixture_discovery") or []
        self.assertEqual([r["eventId"] for r in rows], ["sr:match:2"])

    def test_row_naming_no_opponent_claims_no_cross_check(self):
        records = self._records(
            {"alpha": [sky_row("Alpha only, no opponent named")]},
            [event()])
        self.assertEqual(records, {})

    def test_ambiguous_candidate_fixtures_get_no_record(self):
        events = [event(eventId="sr:match:1"),
                  event(eventId="sr:match:2")]
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United")]}, events)
        self.assertEqual(records, {})

    def test_stale_future_misnamed_and_mismatched_files_refuse(self):
        teams = {"alpha": [sky_row(
            "Alpha FC name squad for Beta United")]}
        self.assertEqual(self._records(
            teams, [event()], filename="rss_news_2026-12-20.json",
            payload_date="2026-12-20"), {})
        self.assertEqual(self._records(
            teams, [event()], filename="rss_news_2027-01-01.json",
            payload_date="2027-01-01"), {})
        self.assertEqual(self._records(
            teams, [event()], filename="rss_news_zzz.json"), {})
        self.assertEqual(self._records(
            teams, [event()], payload_date="2026-12-20"), {})
        self.assertEqual(self._records(
            teams, [event()], fetched="2026-12-27T22:00:00Z"), {})

    def test_duplicate_rows_dedupe_by_guid(self):
        row = sky_row("Alpha FC name squad for Beta United")
        records = self._records(
            {"alpha": [row, dict(row)], "beta_united": [dict(row)]},
            [event()])
        value = records["sky_sports_fixture_discovery"][0]["value"]
        self.assertEqual(value["news_count"], 1)
        self.assertEqual(len(value["headlines"]), 1)
        self.assertEqual(value["matched_sides"], ["home", "away"])

    def test_missing_and_duplicate_event_identifiers(self):
        bad = event()
        del bad["eventId"]
        teams = {"alpha": [sky_row(
            "Alpha FC name squad for Beta United")]}
        self.assertEqual(self._records(teams, [bad]), {})
        records = self._records(teams, [event(), event()])
        self.assertEqual(
            len(records["sky_sports_fixture_discovery"]), 1)
        conflicting = [event(),
                       event(home="Gamma Rovers", away="Delta City")]
        self.assertEqual(self._records(teams, conflicting), {})

    def test_simulated_fixture_still_excluded(self):
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United")]},
            [event(league="SRL Simulated League")])
        self.assertEqual(records, {})

    def test_espn_list_source_refuses_without_crash(self):
        row = espn_row("Alpha FC name squad for Beta United")
        row["source"] = ["espn"]
        records = self._records({"alpha": [row]}, [event()])
        self.assertEqual(records, {})

    def test_espn_record_source_refuses_without_crash(self):
        row = espn_row("Alpha FC name squad for Beta United")
        row["source"] = {"name": "espn"}
        records = self._records({"alpha": [row]}, [event()])
        self.assertEqual(records, {})

    def test_sky_list_source_refuses_without_crash(self):
        row = sky_row("Alpha FC name squad for Beta United")
        row["source"] = ["sky_sports"]
        records = self._records({"alpha": [row]}, [event()])
        self.assertEqual(records, {})

    def test_sky_record_source_refuses_without_crash(self):
        row = sky_row("Alpha FC name squad for Beta United")
        row["source"] = {"name": "sky_sports"}
        records = self._records({"alpha": [row]}, [event()])
        self.assertEqual(records, {})

    def test_espn_list_guid_falls_back_without_crash(self):
        row = espn_row("Alpha FC name squad for Beta United",
                       guid=["synthetic-1"])
        records = self._records(
            {"alpha": [row, dict(row)]}, [event()])
        value = records["espn_fixture_discovery"][0]["value"]
        self.assertEqual(value["news_count"], 1)

    def test_espn_record_guid_falls_back_without_crash(self):
        row = espn_row("Alpha FC name squad for Beta United",
                       guid={"id": "synthetic-1"})
        records = self._records(
            {"alpha": [row, dict(row)]}, [event()])
        value = records["espn_fixture_discovery"][0]["value"]
        self.assertEqual(value["news_count"], 1)

    def test_sky_list_guid_falls_back_without_crash(self):
        row = sky_row("Alpha FC name squad for Beta United",
                      guid=["synthetic-sky-1"])
        records = self._records(
            {"alpha": [row, dict(row)]}, [event()])
        value = records["sky_sports_fixture_discovery"][0]["value"]
        self.assertEqual(value["news_count"], 1)

    def test_sky_record_guid_falls_back_without_crash(self):
        row = sky_row("Alpha FC name squad for Beta United",
                      guid={"id": "synthetic-sky-1"})
        records = self._records(
            {"alpha": [row, dict(row)]}, [event()])
        value = records["sky_sports_fixture_discovery"][0]["value"]
        self.assertEqual(value["news_count"], 1)

    def test_espn_list_event_identifier_skipped_lawful_lands(self):
        bad = event(eventId=["sr:match:1"])
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [bad, event()])
        rows = records["espn_fixture_discovery"]
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:12345678"])

    def test_espn_record_event_identifier_skipped_lawful_lands(self):
        bad = event(eventId={"id": "sr:match:1"})
        records = self._records(
            {"alpha": [espn_row(
                "Alpha FC name squad for Beta United")]},
            [bad, event()])
        rows = records["espn_fixture_discovery"]
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:12345678"])

    def test_sky_list_event_identifier_skipped_lawful_lands(self):
        bad = event(eventId=["sr:match:1"])
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United")]},
            [bad, event()])
        rows = records["sky_sports_fixture_discovery"]
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:12345678"])

    def test_sky_record_event_identifier_skipped_lawful_lands(self):
        bad = event(eventId={"id": "sr:match:1"})
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United")]},
            [bad, event()])
        rows = records["sky_sports_fixture_discovery"]
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:12345678"])

    def test_sky_and_espn_rows_coexist_in_one_call(self):
        records = self._records(
            {"alpha": [sky_row(
                "Alpha FC name squad for Beta United"),
                espn_row("Alpha FC name squad for Beta United")]},
            [event()])
        self.assertEqual(
            len(records["sky_sports_fixture_discovery"]), 1)
        self.assertEqual(
            len(records["espn_fixture_discovery"]), 1)


class TestBbcRssProducer(unittest.TestCase):
    """Lane 1220 restack: BBC Sport rows from lane 1168, converted
    by the one shared rss conversion beside ESPN and Sky Sports.
    Synthetic rows only, no network."""

    RUN_DATE = "2026-12-26"
    FETCHED = "2026-12-25T21:11:17+00:00"
    RETRIEVED = "2026-12-26T00:30:00+00:00"

    def _write(self, tmp, teams, date=None, fetched=None,
               name=None):
        import json
        payload = {"date": date or self.RUN_DATE,
                   "fetched_at_utc": fetched or self.FETCHED,
                   "teams": teams}
        path = os.path.join(
            tmp, name or "rss_news_%s.json" % self.RUN_DATE)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        return tmp

    def _row(self, summary, source="bbc_sport", guid="g1"):
        return {"source": source, "summary": summary, "guid": guid,
                "sourceDateUtc": "2026-12-25T20:00:00Z",
                "raw": {"title": summary, "description": ""}}

    def _produce(self, tmp, events):
        return ref.records_from_rss_news(
            tmp, events, self.RETRIEVED, run_date=self.RUN_DATE)

    def test_bbc_row_naming_both_teams_attaches_weight_zero(self):
        import tempfile
        events = [event(), event(eventId="sr:match:87654321",
                                 home="Gamma Rovers",
                                 away="Delta Town")]
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, {"alpha": [self._row(
                "Alpha FC face Beta United in the cup")]})
            records = self._produce(tmp, events)
        rows = records["bbc_sport_fixture_discovery"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["retrieved_at"], self.FETCHED)
        summary = ref.attach_restored_context(
            events, records, retrieved_at=self.RETRIEVED)
        block = events[0]["restored_endpoint_context"][
            "bbc_sport_fixture_discovery"]
        self.assertEqual(block["status"], "present")
        self.assertEqual(block["weight"], 0.0)
        self.assertFalse(block["affects_selections"])
        coverage = summary["coverage"]["bbc_sport_fixture_discovery"]
        self.assertEqual((coverage["present"], coverage["eligible"]),
                         (1, 2))
        self.assertEqual(
            events[0]["restored_decision_signal"]["score"], 0.0)
        self.assertFalse(events[0]["restored_decision_signal"]
                         ["affects_selections"])

    def test_wrong_family_rows_never_fill_bbc_family(self):
        import tempfile
        for source, family in (
                ("espn", "espn_fixture_discovery"),
                ("sky_sports", "sky_sports_fixture_discovery")):
            with tempfile.TemporaryDirectory() as tmp:
                self._write(tmp, {"alpha": [self._row(
                    "Alpha FC face Beta United", source=source)]})
                records = self._produce(tmp, [event()])
            self.assertNotIn("bbc_sport_fixture_discovery", records)
            self.assertEqual(len(records.get(family) or []), 1)
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, {"alpha": [self._row(
                "Alpha FC train today")]})
            self.assertEqual(self._produce(tmp, [event()]), {})

    def test_senior_row_never_marks_youth_or_reserve(self):
        import tempfile
        events = [event(),
                  event(eventId="sr:match:22222222",
                        home="Alpha U21", away="Beta United"),
                  event(eventId="sr:match:33333333",
                        home="Alpha B", away="Beta United")]
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, {"alpha": [self._row(
                "Alpha FC face Beta United in the cup")]})
            records = self._produce(tmp, events)
        rows = records["bbc_sport_fixture_discovery"]
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:12345678"])

    def test_youth_row_marks_only_youth_fixture(self):
        import tempfile
        events = [event(),
                  event(eventId="sr:match:22222222",
                        home="Alpha U21", away="Beta United")]
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, {"alpha": [self._row(
                "Alpha U21 face Beta United in the cup")]})
            records = self._produce(tmp, events)
        rows = records["bbc_sport_fixture_discovery"]
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:22222222"])

    def test_ambiguous_candidates_get_no_record(self):
        import tempfile
        events = [event(), event(eventId="sr:match:44444444")]
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, {"alpha": [self._row(
                "Alpha FC face Beta United in the cup")]})
            self.assertEqual(self._produce(tmp, events), {})

    def test_stale_future_misnamed_and_mismatched_files_refused(self):
        import tempfile
        teams = {"alpha": [self._row("Alpha FC face Beta United")]}
        cases = [
            {"name": "rss_news_2026-12-20.json",
             "date": "2026-12-20"},
            {"name": "rss_news_2027-01-01.json",
             "date": "2027-01-01"},
            {"name": "rss_news_zzz.json"},
            {"name": "rss_news_2026-12-26_delta.json"},
            {"date": "2026-12-25"},
            {"fetched": "2026-12-27T00:00:00+00:00"},
            {"fetched": "not a time"},
        ]
        for kwargs in cases:
            with tempfile.TemporaryDirectory() as tmp:
                self._write(tmp, teams, **kwargs)
                self.assertEqual(self._produce(tmp, [event()]), {},
                                 kwargs)

    def test_guid_dedupe_and_duplicate_identifier_once(self):
        import tempfile
        row = self._row("Alpha FC face Beta United in the cup")
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, {"alpha": [row],
                              "beta_united": [dict(row)]})
            records = self._produce(tmp, [event(), event()])
        rows = records["bbc_sport_fixture_discovery"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["value"]["news_count"], 1)
        self.assertEqual(rows[0]["value"]["matched_sides"],
                         ["home", "away"])

    def test_conflicting_duplicate_identifier_and_missing_id(self):
        import tempfile
        teams = {"alpha": [self._row("Alpha FC face Beta United")]}
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, teams)
            conflict = [event(), event(away="Gamma Rovers")]
            self.assertEqual(self._produce(tmp, conflict), {})
            self.assertEqual(
                self._produce(tmp, [event(eventId="")]), {})
            self.assertEqual(
                self._produce(tmp, [event(eventId=None)]), {})

    def test_simulated_fixture_excluded(self):
        import tempfile
        teams = {"alpha": [self._row("Alpha FC face Beta United")]}
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, teams)
            simulated = event(league="Simulated Reality League")
            self.assertEqual(self._produce(tmp, [simulated]), {})

    def test_all_three_feeds_coexist_in_one_call(self):
        import tempfile
        summary = "Alpha FC face Beta United in the cup"
        teams = {"alpha": [self._row(summary),
                           self._row(summary, source="espn",
                                     guid="g2"),
                           self._row(summary, source="sky_sports",
                                     guid="g3")]}
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, teams)
            records = self._produce(tmp, [event()])
        for family in ("bbc_sport_fixture_discovery",
                       "espn_fixture_discovery",
                       "sky_sports_fixture_discovery"):
            self.assertEqual(len(records.get(family) or []), 1,
                             family)

    def test_malformed_bbc_shapes_refuse_without_crash(self):
        import tempfile
        summary = "Alpha FC face Beta United in the cup"
        for row in (self._row(summary, source=["bbc_sport"]),
                    self._row(summary, source={"name": "bbc"})):
            with tempfile.TemporaryDirectory() as tmp:
                self._write(tmp, {"alpha": [row]})
                self.assertEqual(self._produce(tmp, [event()]), {})
        for guid in (["g1"], {"id": "g1"}):
            row = self._row(summary, guid=guid)
            with tempfile.TemporaryDirectory() as tmp:
                self._write(tmp, {"alpha": [row, dict(row)]})
                records = self._produce(tmp, [event()])
            rows = records["bbc_sport_fixture_discovery"]
            self.assertEqual(rows[0]["value"]["news_count"], 1)

    def test_alias_names_matched_side_and_opponent(self):
        import tempfile
        cases = [
            ({"manchester_united": [self._row(
                "Man Utd face Arsenal in the cup")]},
             event(home="Manchester United", away="Arsenal")),
            ({"arsenal": [self._row(
                "Arsenal face Spurs in the cup")]},
             event(home="Arsenal", away="Tottenham Hotspur")),
            ({"wolverhampton_wanderers": [self._row(
                "Wolves face Arsenal in the cup")]},
             event(home="Wolverhampton Wanderers", away="Arsenal")),
            ({"ajax": [self._row(
                "Ajax face Arsenal in the cup")]},
             event(home="Ajax", away="Arsenal")),
            ({"sporting_cp": [self._row(
                "Sporting face Arsenal in the cup")]},
             event(home="Sporting CP", away="Arsenal")),
        ]
        for teams, fixture in cases:
            with tempfile.TemporaryDirectory() as tmp:
                self._write(tmp, teams)
                records = self._produce(tmp, [fixture])
            rows = records["bbc_sport_fixture_discovery"]
            self.assertEqual(len(rows), 1, teams)
            self.assertEqual(rows[0]["eventId"],
                             fixture["eventId"])

    def test_alias_seniority_and_negative_phrase_refuse(self):
        import tempfile
        cases = [
            ({"manchester_united": [self._row(
                "Man Utd U21 face Arsenal in the cup")]},
             event(home="Manchester United", away="Arsenal")),
            ({"inter": [self._row(
                "Inter Miami face Arsenal in the cup")]},
             event(home="Inter", away="Arsenal")),
            ({"tottenham_hotspur": [self._row(
                "spurs face Arsenal in the cup")]},
             event(home="Tottenham Hotspur", away="Arsenal")),
            ({"ajax": [self._row(
                "Ajax Cape Town face Arsenal in the cup")]},
             event(home="Ajax", away="Arsenal")),
            ({"sporting_cp": [self._row(
                "Sporting Kansas City face Arsenal in the cup")]},
             event(home="Sporting CP", away="Arsenal")),
            ({"sporting_cp": [self._row(
                "Sporting KC face Arsenal in the cup")]},
             event(home="Sporting CP", away="Arsenal")),
        ]
        for teams, fixture in cases:
            with tempfile.TemporaryDirectory() as tmp:
                self._write(tmp, teams)
                self.assertEqual(self._produce(tmp, [fixture]),
                                 {}, teams)

    def test_alias_list_parity_with_news_route(self):
        import rss_news
        self.assertEqual(ref._RSS_ALIASES, rss_news.ALIASES)
        self.assertEqual(ref._RSS_NEGATIVE_PHRASES,
                         rss_news.NEGATIVE_PHRASES)


class TestLivescoreProducer(unittest.TestCase):
    """Synthetic livescore diff rows only. No network."""

    def _write(self, work, payload, name="livescore_diff_2026-12-25.json"):
        import json
        with open(os.path.join(work, name), "w",
                  encoding="utf-8") as handle:
            json.dump(payload, handle)

    def _payload(self, rows, **kw):
        base = {"schema_version": 1, "step": "crosscheck",
                "date": "2026-12-25",
                "generated_at_wat": "2026-12-25T01:03:53+01:00",
                "in_both": rows}
        base.update(kw)
        return base

    def _row(self, **kw):
        base = {"event_id": "sr:match:12345678",
                "kickoff_wat": "2026-12-25T18:00:00+01:00",
                "fixture_kickoff": "2026-12-25T18:00:00+01:00",
                "kickoff_match": True, "status": "Not started"}
        base.update(kw)
        return base

    def test_exact_identity_row_attaches_present_weight_zero(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            self._write(work, self._payload([self._row()]))
            events = [event(), event(eventId="sr:match:87654321",
                                     home="Gamma FC",
                                     away="Delta United")]
            records = ref.records_from_livescore_diff(
                work, events, "2026-12-25T02:00:00+01:00", run_date="2026-12-25")
            rows = records["livescore_fixture_discovery"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["home"], "Alpha FC")
            self.assertEqual(rows[0]["away"], "Beta United")
            self.assertEqual(rows[0]["retrieved_at"],
                             "2026-12-25T01:03:53+01:00")
            out = ref.attach_restored_context(
                events, records, retrieved_at=NOW)
            block = events[0]["restored_endpoint_context"]
            row = block["livescore_fixture_discovery"]
            self.assertEqual(row["status"], "present")
            self.assertEqual(row["weight"], 0.0)
            self.assertFalse(row["affects_selections"])
            self.assertEqual(
                out["coverage"]["livescore_fixture_discovery"]
                ["present"], 1)
            self.assertEqual(
                out["coverage"]["livescore_fixture_discovery"]
                ["eligible"], 2)
            signal = events[0]["restored_decision_signal"]
            self.assertEqual(signal["score"], 0.0)
            self.assertEqual(signal["contributions"], [])

    def test_stale_misnamed_future_and_wrong_step_yield_nothing(self):
        import tempfile
        cases = [
            (self._payload([self._row()], date="2026-12-24"),
             "livescore_diff_2026-12-25.json"),
            (self._payload([self._row()], step="morning"),
             "livescore_diff_2026-12-25.json"),
            (self._payload(
                [self._row()],
                generated_at_wat="2026-12-26T01:03:53+01:00"),
             "livescore_diff_2026-12-25.json"),
            (self._payload([self._row()]),
             "livescore_diff_2026-12-24.json"),
            (self._payload([self._row()]),
             "livescore_diff_2026-12-25_midday.json"),
        ]
        for payload, name in cases:
            with tempfile.TemporaryDirectory() as work:
                self._write(work, payload, name=name)
                self.assertEqual(
                    ref.records_from_livescore_diff(
                        work, [event()], "2026-12-25T02:00:00+01:00",
                        run_date="2026-12-25"), {})

    def test_duplicate_conflict_malformed_and_simulated(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            self._write(work, self._payload(
                [self._row(), self._row()]))
            records = ref.records_from_livescore_diff(
                work, [event()], "2026-12-25T02:00:00+01:00", run_date="2026-12-25")
            self.assertEqual(
                len(records["livescore_fixture_discovery"]), 1)
        with tempfile.TemporaryDirectory() as work:
            self._write(work, self._payload([
                self._row(),
                self._row(status="Finished"),
                self._row(event_id=["sr:match:12345678"]),
                self._row(event_id={"id": "sr:match:12345678"}),
                self._row(event_id="sr:match:99999999"),
                self._row(kickoff_match=False),
            ]))
            self.assertEqual(
                ref.records_from_livescore_diff(
                    work, [event()], "2026-12-25T02:00:00+01:00", run_date="2026-12-25"),
                {})
        with tempfile.TemporaryDirectory() as work:
            self._write(work, self._payload([self._row()]))
            simulated = event(league="SRL Simulated League")
            self.assertEqual(
                ref.records_from_livescore_diff(
                    work, [simulated], "2026-12-25T02:00:00+01:00",
                    run_date="2026-12-25"), {})

    def _records(self, payload, events=None,
                 retrieved="2026-12-25T02:00:00+01:00"):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            self._write(work, payload)
            return ref.records_from_livescore_diff(
                work, events if events is not None else [event()],
                retrieved, run_date="2026-12-25")

    def test_kickoff_agreement_is_judged_not_trusted(self):
        bad_rows = [
            self._row(fixture_kickoff="2026-12-25T23:00:00+01:00"),
            self._row(kickoff_wat=None, fixture_kickoff=None),
            self._row(kickoff_wat="not a time"),
            self._row(fixture_kickoff="2026-12-25T18:00:00"),
            self._row(kickoff_uts=1798218000,
                      fixture_kickoff_uts=1798236000),
            self._row(kickoff_uts=1798236000),
            self._row(fixture_kickoff_uts="1798218000"),
            self._row(kickoff_uts=True),
        ]
        for row in bad_rows:
            self.assertEqual(
                self._records(self._payload([row])), {}, row)
        good = self._row(kickoff_uts=1798218000,
                         fixture_kickoff_uts=1798218000)
        self.assertEqual(
            len(self._records(self._payload([good]))
                ["livescore_fixture_discovery"]), 1)

    def test_generated_time_bound_to_run_date_window(self):
        for generated in ("2020-12-25T01:03:53+01:00",
                          "2026-12-24T23:59:59+01:00",
                          "2026-12-26T00:00:01+01:00"):
            payload = self._payload(
                [self._row()], generated_at_wat=generated)
            self.assertEqual(
                self._records(
                    payload,
                    retrieved="2026-12-27T02:00:00+01:00"),
                {}, generated)
        payload = self._payload(
            [self._row()],
            generated_at_wat="2026-12-25T03:00:00+01:00")
        self.assertEqual(
            self._records(payload, retrieved="garbage"), {})

    def test_status_echo_bounded_and_names_required(self):
        records = self._records(self._payload(
            [self._row(status="x" * 5000)]))
        status = records["livescore_fixture_discovery"][0][
            "value"]["status"]
        self.assertLessEqual(len(status), 96)
        self.assertIn("5000", status)
        for events in ([event(home=None)], [event(home="  ")],
                       [event(away=None)], [event(away="")]):
            self.assertEqual(
                self._records(self._payload([self._row()]),
                              events=events), {})


class TestLivescoreProducerTiming(unittest.TestCase):
    """The crosscheck producer runs before acquisition reads it."""

    def test_present_diff_untouched_producer_not_called(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(
                work, "livescore_diff_2026-12-25.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{}")
            calls = []
            out = ref.ensure_livescore_diff(
                work, "2026-12-25",
                producer=lambda *a: calls.append(a))
            self.assertEqual(out["status"], "present")
            self.assertEqual(calls, [])

    def test_missing_diff_produced_first_then_readable(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            def producer(date, run_dir, fixtures_path):
                payload = {
                    "schema_version": 1, "step": "crosscheck",
                    "date": date,
                    "generated_at_wat":
                        "2026-12-25T01:03:53+01:00",
                    "in_both": [{
                        "event_id": "sr:match:12345678",
                        "kickoff_wat":
                            "2026-12-25T18:00:00+01:00",
                        "fixture_kickoff":
                            "2026-12-25T18:00:00+01:00",
                        "kickoff_match": True,
                        "status": "Not started"}]}
                path = os.path.join(
                    run_dir, "livescore_diff_%s.json" % date)
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh)
                return payload, "ok", path
            out = ref.ensure_livescore_diff(
                work, "2026-12-25", producer=producer)
            self.assertEqual(out["status"], "produced")
            records = ref.records_from_livescore_diff(
                work, [event()], "2026-12-25T02:00:00+01:00",
                run_date="2026-12-25")
            self.assertEqual(
                len(records["livescore_fixture_discovery"]), 1)

    def test_producer_failure_named_never_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            def producer(date, run_dir, fixtures_path):
                raise RuntimeError("day list down")
            out = ref.ensure_livescore_diff(
                work, "2026-12-25", producer=producer)
            self.assertEqual(out["status"], "producer_failed")
            self.assertIn("day list down", out["reason"])
            self.assertEqual(
                ref.records_from_livescore_diff(
                    work, [event()],
                    "2026-12-25T02:00:00+01:00",
                    run_date="2026-12-25"), {})

    def test_producer_import_failure_named_never_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            saved = sys.modules.get("livescore_daylist")
            sys.modules["livescore_daylist"] = None
            try:
                out = ref.ensure_livescore_diff(
                    work, "2026-12-25")
            finally:
                if saved is None:
                    sys.modules.pop("livescore_daylist", None)
                else:
                    sys.modules["livescore_daylist"] = saved
            self.assertEqual(out["status"], "producer_failed")
            self.assertIn("livescore_daylist", out["reason"])

    def test_bad_run_date_refused_without_producer(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            calls = []
            out = ref.ensure_livescore_diff(
                work, "../2026-12-25",
                producer=lambda *a: calls.append(a))
            self.assertEqual(out["status"], "refused")
            self.assertEqual(calls, [])


class TestConsumptionLedgerRepair(unittest.TestCase):
    def entry(self, out, family):
        return [e for e in out["consumption_ledger"]
                if e["family"] == family][0]

    def test_decision_present_consumed_one_affected_nonzero(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange",
                           value={"lean": "home"}),
            retrieved_at=NOW)
        row = self.entry(out, "betfair_exchange")
        self.assertEqual(row["present"], 1)
        self.assertEqual(row["consumed"], 1)
        self.assertEqual(row["affected"], 1)
        self.assertEqual(row["unread"], 0)
        self.assertTrue(
            events[0]["restored_decision_signal"]["affects_selections"])

    def test_decision_zero_lean_consumed_one_affected_zero(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange",
                           value={"lean": "nowhere"}),
            retrieved_at=NOW)
        row = self.entry(out, "betfair_exchange")
        self.assertEqual(row["consumed"], 1)
        self.assertEqual(row["affected"], 0)
        self.assertFalse(
            events[0]["restored_decision_signal"]["affects_selections"])

    def test_audit_only_family_affected_zero(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("sky_sports_fixture_discovery"),
            retrieved_at=NOW)
        row = self.entry(out, "sky_sports_fixture_discovery")
        self.assertEqual(row["consumed"], 0)
        self.assertEqual(row["affected"], 0)
        self.assertEqual(row["unread"], 1)

    def test_missing_prints_not_publicly_available(self):
        events = [event()]
        out = ref.attach_restored_context(events, {},
                                          retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(block["espn_fixture_discovery"]["display"],
                         "Not publicly available")
        row = self.entry(out, "espn_fixture_discovery")
        self.assertEqual(row["display"], "Not publicly available")

    def test_duplicate_rows_first_wins_named_and_counted_once(self):
        # Main's later signed duplicate rule (first wins, later
        # duplicates named, never silently dropped) stands on the
        # restack; the ledger counts the surviving row once.
        events = [event()]
        rows = record("betfair_exchange",
                      value={"lean": "home"})["betfair_exchange"]
        dup = dict(rows[0], source="second route")
        out = ref.attach_restored_context(
            events, {"betfair_exchange": [rows[0], dup]},
            retrieved_at=NOW)
        row = self.entry(out, "betfair_exchange")
        self.assertEqual(row["present"], 1)
        self.assertEqual(row["consumed"], 1)
        self.assertEqual(row["affected"], 1)
        block = events[0]["restored_endpoint_context"][
            "betfair_exchange"]
        self.assertEqual(block["status"], "present")
        self.assertEqual(block["source"], "synthetic lawful route")
        self.assertEqual(block["duplicate_records"], 1)
        self.assertEqual(block["duplicate_sources"], ["second route"])

    def test_naive_retrieved_time_refused_by_name(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange",
                           value={"lean": "home"},
                           retrieved_at="2026-12-21T05:30:00"),
            retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"][
            "betfair_exchange"]
        self.assertEqual(block["status"], "missing")
        self.assertIn("naive", block["reason"])
        self.assertEqual(self.entry(out, "betfair_exchange")["failure"], 1)

    def test_unparsed_time_refused_and_offset_named(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange",
                           value={"lean": "home"},
                           retrieved_at="21/12/2026 05:30"),
            retrieved_at=NOW)
        self.assertIn("unparsed", events[0][
            "restored_endpoint_context"]["betfair_exchange"]["reason"])
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange", value={"lean": "home"}),
            retrieved_at=NOW)
        # Caller echo stays exact as main's bounded echo contract
        # requires; the consumed decision row normalises to WAT.
        self.assertEqual(out["retrieved_at"], NOW)
        self.assertEqual(events[0]["restored_endpoint_context"][
            "betfair_exchange"]["retrieved_at"],
            "2026-12-21T06:30:00+01:00")

    def test_simulated_excluded_counted_zero(self):
        events = [event(), event(eventId="sr:match:2",
                                 league="SRL Simulated League")]
        out = ref.attach_restored_context(
            events, record("betfair_exchange", value={"lean": "home"}),
            retrieved_at=NOW)
        self.assertEqual(out["simulated_excluded"], 1)
        self.assertEqual(out["eligible_fixtures"], 1)
        row = self.entry(out, "betfair_exchange")
        self.assertEqual(row["simulated"], 1)
        self.assertEqual(row["consumed"], 1)
        self.assertNotIn("restored_decision_signal", events[1])

    def test_synthetic_counted_separately_zero_consumed(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("google_ai_mode", synthetic=True,
                           value={"lean": "home"}),
            retrieved_at=NOW)
        row = self.entry(out, "google_ai_mode")
        self.assertEqual(row["synthetic"], 1)
        self.assertEqual(row["present"], 0)
        self.assertEqual(row["consumed"], 0)
        self.assertEqual(row["affected"], 0)
        block = events[0]["restored_endpoint_context"]["google_ai_mode"]
        self.assertEqual(block["status"], "synthetic")
        self.assertEqual(
            events[0]["restored_decision_signal"]["contributions"], [])

    def test_value_shape_refused_by_name(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("betfair_exchange", value={"note": "x"}),
            retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"][
            "betfair_exchange"]
        self.assertEqual(block["status"], "missing")
        self.assertIn("value shape refused", block["reason"])
        self.assertEqual(self.entry(out, "betfair_exchange")["failure"], 1)

    def test_producer_evaluator_blank_or_equal_refused(self):
        for producer, evaluator in (("", "roundtrip"),
                                    ("producer", " "),
                                    ("same", "same"),
                                    ("Same", " same ")):
            with self.assertRaises(ValueError):
                ref.attach_restored_context(
                    [event()], {}, retrieved_at=NOW,
                    producer=producer, evaluator=evaluator)

    def test_census_equations_reconcile(self):
        events = [event(), event(eventId="sr:match:3",
                                 league="SRL Simulated League")]
        records = record("betfair_exchange", value={"lean": "home"})
        out = ref.attach_restored_context(
            events, records, retrieved_at=NOW,
            producer="restored_feed", evaluator="separate_readback")
        self.assertTrue(out["census"]["reconciles"])
        self.assertEqual(out["census"]["expected_slots"],
                         out["eligible_fixtures"] * out["families"])
        self.assertEqual(
            out["census"]["present"] + out["census"]["synthetic"]
            + out["census"]["failure"] + out["census"]["missing"],
            out["census"]["expected_slots"])
        for row in out["consumption_ledger"]:
            self.assertEqual(
                row["present"] + row["synthetic"] + row["failure"]
                + row["missing"], row["eligible"])
            self.assertEqual(row["consumed"] + row["unread"],
                             row["present"])
        self.assertEqual(out["producer"], "restored_feed")
        self.assertEqual(out["evaluator"], "separate_readback")


if __name__ == "__main__":
    unittest.main()
