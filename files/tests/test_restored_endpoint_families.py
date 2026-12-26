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
            if spec["group"] in ref.DECISION_GROUPS:
                self.assertGreater(spec["weight"], 0.0)
                self.assertTrue(spec["affects_selections"])
                self.assertEqual(spec["role"], "decision_maker")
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
        self.assertTrue(entry["consumed"])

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
            events, record("google_ai_mode"), retrieved_at=NOW)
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
        self.assertEqual(len(signal["contributions"]), 6)
        self.assertLessEqual(signal["score"], ref.DECISION_SIGNAL_CAP)
        self.assertGreater(signal["score"], 0.0)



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

    def test_bad_run_date_refused_without_producer(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            calls = []
            out = ref.ensure_livescore_diff(
                work, "../2026-12-25",
                producer=lambda *a: calls.append(a))
            self.assertEqual(out["status"], "refused")
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
