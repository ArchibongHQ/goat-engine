#!/usr/bin/env python3
"""Promotion refusal fixes, 2 Jan 2027.

The 11:30am Nigerian time generation signed 267 future
fixtures with the judge gate ok and degraded, minimum three
met, and still refused promotion on exact final coverage:
uncovered 13 and synthetic only 2. Four reachable causes sat
behind that refusal and the notices around it. One unusable
fixture killed the whole Oracle native population. A below
clean floor final had no placement move when the Lottery
stood full of clean sole exact legs whose only destination
was a swap, not an addition. The withheld page refused its
own checklist item identifiers book-buffer and book-verify
as code-like tokens, so no withheld page was sent. The
coverage stamp refused because canonical slips did not exist
yet, and the early variant judged the main board files.
"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import arbiter_producer  # noqa: E402
import emit_withheld  # noqa: E402
import generation_producers  # noqa: E402
import slip_builder  # noqa: E402
from test_arbiter_producers import event, verdict  # noqa: E402
from test_board_exact_completion_20261230 import (  # noqa: E402
    built_info, exact_row)

CONFIG = os.path.join(STAGE, "slips_config.json")
WAT = timezone(timedelta(hours=1))
GENERATION = "2027-01-02-main-094706-6ef95aab"


class NativeBucketTest(unittest.TestCase):
    def test_unusable_event_named_and_skipped_not_fatal(self):
        # Real shape from 2 Jan: one kicked off data void
        # fixture with no usable raw markets beside usable
        # fixtures. The native population must build from
        # the usable fixtures and name the skipped one.
        usable = event()
        unusable = event(eventId="sr:match:2",
                         odds={"markets": []})
        applied = [verdict(), verdict(eventId="sr:match:2")]
        chosen = types.ModuleType("oracle_native_chosen")
        chosen.produce = lambda fixtures, now_ts: {
            "fixtures": [f["event_id"] for f in fixtures]}
        chosen.build_artefact = lambda population, generation_id=None: {
            "categories": [{"category": "STATS_BTTS"}],
            "population": population}
        slips = types.ModuleType("oracle_native_slips")
        slips.project_native_entries = lambda categories: categories
        now = datetime(2027, 1, 2, 11, 30, tzinfo=WAT)
        with mock.patch.dict(sys.modules, {
                "oracle_native_chosen": chosen,
                "oracle_native_slips": slips}):
            entries, status = arbiter_producer._native_projection(
                {"generation_id": GENERATION}, applied,
                [usable, unusable], now)
        self.assertEqual(entries, [{"category": "STATS_BTTS"}])
        self.assertIn("sr:match:2", status)
        self.assertIn("no usable raw markets", status)


class ChainDisplacementTest(unittest.TestCase):
    def test_chain_swap_frees_lottery_slot(self):
        # Lottery full at 50 sole exact clean legs. The below
        # clean floor final is Lottery only. Its clean
        # destination steady_5 stands full at cap 8, so a
        # Lottery leg can only move there by swapping out the
        # unsigned leg. Chain displacement must place both
        # finals and erase neither.
        cfg = slip_builder.load_config(CONFIG)
        regen = datetime(2026, 12, 30, 15, 0, tzinfo=WAT)
        lottery = [exact_row("sr:match:f%d" % i) for i in range(50)]
        steady = [exact_row("sr:match:s%d" % i, odds=1.3)
                  for i in range(7)]
        unsigned = exact_row("sr:match:unsigned", odds=1.3,
                             arbiter_final=False, arbiter={})
        steady.append(unsigned)
        a = exact_row("sr:match:a", lb_ev=-0.30,
                      lower_bound_ev=-0.30)
        built = {
            "lottery_ticket": built_info(lottery),
            "steady_5": built_info(steady),
        }
        verdicts = ([exact_row("sr:match:f%d" % i)
                     for i in range(50)]
                    + [exact_row("sr:match:s%d" % i, odds=1.3)
                       for i in range(7)] + [a])
        record = slip_builder._complete_exact_final_coverage(
            built, verdicts, cfg, regen_time=regen)
        self.assertEqual(record["exact_uncovered"], [], record)
        lottery_ids = [leg["eventId"]
                       for leg in built["lottery_ticket"]["legs"]]
        steady_ids = [leg["eventId"]
                      for leg in built["steady_5"]["legs"]]
        self.assertIn("sr:match:a", lottery_ids)
        self.assertEqual(len(lottery_ids), 50)
        self.assertEqual(len(steady_ids), 8)
        self.assertNotIn("sr:match:unsigned", steady_ids)
        moved = [event_id for event_id in steady_ids
                 if event_id.startswith("sr:match:f")]
        self.assertEqual(len(moved), 1, steady_ids)
        self.assertNotIn(moved[0], lottery_ids)


class WithheldPageTest(unittest.TestCase):
    def test_known_checklist_ids_are_not_code_tokens(self):
        # Real failing items from the 2 Jan checklist. Plain
        # six letter words inside known checklist identifiers
        # must not refuse the withheld page, while an unknown
        # identifier carrying a code shape still refuses.
        failing = [
            {"id": "book-buffer", "status": "PENDING"},
            {"id": "book-verify", "status": "PENDING"},
            {"id": "slip-funnel-census", "status": "PENDING"},
        ]
        emit_withheld._assert_dynamic_code_free(
            failing, {"PASS": 4, "FAIL": 5}, "report.html",
            None, "checklist.json", GENERATION)
        with self.assertRaises(
                emit_withheld.WithheldPageUnsafeError):
            emit_withheld._assert_dynamic_code_free(
                [{"id": "x-QV2EF0", "status": "FAIL"}],
                None, "report.html", None, "checklist.json",
                GENERATION)


class ProducerStampTest(unittest.TestCase):
    def _board_files(self, run_dir, prefix=""):
        leg = {
            "eventId": "sr:match:1", "home": "Home FC",
            "away": "Away FC", "kickoff_wat": "2027-01-02T18:00",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_id": "18",
            "bookAs": {"market_name": "Over/Under",
                       "specifier": "total=2.5",
                       "selection_desc": "Over 2.5"},
            "odds": 1.9}
        with open(os.path.join(
                run_dir, prefix + "verdicts.json"), "w",
                encoding="utf-8") as handle:
            json.dump({"generation_id": GENERATION,
                       "verdicts": [dict(leg, verdict="SELECTION")]},
                      handle)
        with open(os.path.join(
                run_dir, prefix + "slips.json"), "w",
                encoding="utf-8") as handle:
            json.dump({"generation_id": GENERATION,
                       "slips": [{"category": "three_odds",
                                  "legs": [dict(leg)]}]}, handle)

    def test_absent_slips_defers_stamp_without_ledger_entry(self):
        # Coverage runs before canonical slips exist on a
        # withheld board. That staged shape defers by name
        # with no ledger entry, and the same record records
        # once slips are written. Present but malformed
        # boards still refuse in the lane 133 suite.
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2027-01-02")
            os.makedirs(run_dir)
            record_path = os.path.join(
                run_dir, "coverage_manifest.json")
            with open(record_path, "w", encoding="utf-8") as handle:
                json.dump({"kind": "coverage_manifest"}, handle)
            with open(os.path.join(run_dir, "verdicts.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"generation_id": GENERATION,
                           "verdicts": []}, handle)
            deferred = generation_producers.record_gate_file(
                "coverage", record_path, run_dir,
                generation_id=GENERATION)
            self.assertEqual(deferred["status"], "deferred",
                             deferred)
            self.assertIn("slips.json", deferred["reason"])
            self.assertEqual(
                generation_producers.load_ledger(os.path.join(
                    run_dir, generation_producers.LEDGER_NAME)), [])
            self._board_files(run_dir)
            recorded = generation_producers.record_gate_file(
                "coverage", record_path, run_dir,
                generation_id=GENERATION)
            self.assertEqual(recorded["status"], "recorded",
                             recorded)

    def test_early_variant_judges_early_artefacts(self):
        # The early pass board lives in early_verdicts.json
        # and early_slips.json. An early variant stamp must
        # judge those files, not the absent main board.
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "2027-01-02")
            os.makedirs(run_dir)
            record_path = os.path.join(run_dir, "checklist.json")
            with open(record_path, "w", encoding="utf-8") as handle:
                json.dump({"generation_id": GENERATION}, handle)
            self._board_files(run_dir, prefix="early_")
            recorded = generation_producers.record_gate_file(
                "checklist", record_path, run_dir,
                generation_id=GENERATION, variant="early")
            self.assertEqual(recorded["status"], "recorded",
                             recorded)
            with open(record_path, encoding="utf-8") as handle:
                stamp = json.load(handle)["producer_gate_stamp"]
            self.assertTrue(
                stamp["judged_board_fingerprint_sha256"])



class SuiteRecordConflictTest(unittest.TestCase):
    def test_conflict_names_and_rebind_adopts_settled_board(self):
        # Real shape from 2 Jan: clean suite, artefacts from
        # two generations beside each other at record time.
        # Suite status stays the truth about the suite, the
        # conflict stops the gate, and the guarded rebind
        # adopts the settled board generation once both board
        # files agree and the fingerprint computes.
        import suite_gate
        now = datetime(2027, 1, 2, 10, 36,
                       tzinfo=timezone.utc)
        leg = {
            "eventId": "sr:match:1", "home": "Home FC",
            "away": "Away FC", "kickoff_wat": "2027-01-02T18:00",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_id": "18",
            "bookAs": {"market_name": "Over/Under",
                       "specifier": "total=2.5",
                       "selection_desc": "Over 2.5"},
            "odds": 1.9, "verdict": "SELECTION"}
        with tempfile.TemporaryDirectory() as folder:
            run = os.path.join(folder, "2027-01-02")
            os.makedirs(run)
            log_path = os.path.join(run, "main_suite.log")
            with open(log_path, "w", encoding="utf-8") as handle:
                handle.write(
                    "Ran 14102 tests in 1423.001s\n"
                    "OK (skipped=6)\n")
            stamp = now.timestamp()
            os.utime(log_path, (stamp, stamp))
            with open(os.path.join(run, "verdicts.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"generation_id":
                           "2027-01-02-main-051339-6eb873e4",
                           "verdicts": [leg]}, handle)
            with open(os.path.join(run, "slips.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"generation_id": GENERATION,
                           "slips": [{"category": "three_odds",
                                      "legs": [leg]}]}, handle)
            rec = suite_gate.record_suite_result(
                run, log_path, 0, STAGE, now=now)
            self.assertEqual(rec["status"], "PASS", rec)
            self.assertIn("generation_conflict", rec)
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run, now=now)
            self.assertFalse(allowed)
            self.assertIn("generation", " ".join(reasons))
            with open(os.path.join(run, "verdicts.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"generation_id": GENERATION,
                           "verdicts": [leg]}, handle)
            bound, reasons = suite_gate.rebind_suite_record(
                run, now=now)
            self.assertEqual(reasons, [], reasons)
            self.assertEqual(bound["generation_id"], GENERATION)
            self.assertNotIn("generation_conflict", bound)
            self.assertIn("board_content_fingerprint", bound)


class GenerationResolutionMemoryTest(unittest.TestCase):
    def test_resolve_releases_each_artefact_before_next(self):
        # The checklist memory kill: identity resolution held
        # every artefact whole at once. Each document must be
        # released before the next one loads.
        import weakref
        import board_generation
        live = []
        refs = []

        class Doc(dict):
            pass

        def fake_load(path):
            live.append(sum(1 for ref in refs
                            if ref() is not None))
            doc = Doc(generation_id=GENERATION,
                      padding="x" * 1000)
            refs.append(weakref.ref(doc))
            return doc

        with mock.patch.object(board_generation, "load_json_doc",
                               fake_load):
            resolved = board_generation.resolve_from_files(
                "/run", ("verdicts.json", "slips.json",
                         "arbiter_record.json"))
        self.assertEqual(resolved, GENERATION)
        self.assertEqual(live, [0, 0, 0], live)


class OddsCacheFreshnessTest(unittest.TestCase):
    def test_cache_age_limit_named(self):
        # A same day cached odds body past the 4 hour
        # threshold is stale and must refetch, never reuse.
        import odds_cache
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "123.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{}")
            now = 2000000000.0
            os.utime(path, (now - 5 * 3600, now - 5 * 3600))
            self.assertFalse(odds_cache.cached_body_fresh(
                path, odds_cache.ODDS_CACHE_MAX_AGE_S, now=now))
            os.utime(path, (now - 3600, now - 3600))
            self.assertTrue(odds_cache.cached_body_fresh(
                path, odds_cache.ODDS_CACHE_MAX_AGE_S, now=now))
            self.assertFalse(odds_cache.cached_body_fresh(
                os.path.join(folder, "absent.json"),
                odds_cache.ODDS_CACHE_MAX_AGE_S, now=now))
            self.assertEqual(
                odds_cache.ODDS_CACHE_MAX_AGE_S, 4 * 3600)


if __name__ == "__main__":
    unittest.main()
