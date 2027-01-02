"""Enrichment-time AI Mode owner entry tests, lane 5986.

Purpose: prove the enrichment stage itself names and drives the
acquisition owner, so no coordinator dispatch is needed. Covers
dispatch manifest, duplicate claim, empty pack provenance, answered
carry, pacing, zero-consumed gate, census states and cron timing.
"""

import hashlib
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_enrichment_owner import build_dispatch, run_enrichment_owner


def pack(entries, stamp=None):
    """Build a minimal cloud query pack for owner tests."""
    result = {"tiers": [{"tier": "xg", "entries": entries}]}
    if stamp is not None:
        result["producer"] = stamp
    return result


def entry(event, query, field="xg", cache_key=None):
    """Build one pack entry with exact fixture identity."""
    result = {"eventId": event, "query": query, "field": field,
              "side": "home"}
    if cache_key is not None:
        result["cache_key"] = cache_key
    return result


class EnrichmentOwnerTest(unittest.TestCase):
    """Behaviour of the automatic enrichment owner entry."""

    def test_dispatch_names_owner_pacing_and_every_field(self):
        """Dispatch carries owner, pacing, stop rules, all fields."""
        tasks = [
            {"task_id": "a", "event_id": "sr:match:1", "field": "xg",
             "side": "home", "query": "q xg"},
            {"task_id": "b", "event_id": "sr:match:1",
             "field": "referee", "side": "home", "query": "q ref"},
        ]
        manifest = build_dispatch(tasks, "2026-12-29", "gen1",
                                  "agent-x", shard_count=2)
        self.assertEqual(manifest["owner_agent"], "agent-x")
        self.assertEqual(manifest["stage"], "enrichment")
        self.assertEqual(manifest["query_count"], 2)
        self.assertGreater(manifest["pace_seconds"], 0)
        self.assertIn("captcha", manifest["stop_reasons"])
        fields = {q["field"] for s in manifest["shards"]
                  for q in s["queries"]}
        self.assertEqual(fields, {"xg", "referee"})

    def test_pending_writes_dispatch_and_census_gate_waits(self):
        """No evidence means dispatch ready, gate waits, zero named."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(result["exit_code"], 2)
            self.assertTrue(result["dispatch_ready"])
            self.assertEqual(result["census"]["queried"], 1)
            self.assertEqual(result["census"]["consumed"], 0)
            self.assertEqual(result["census"]["pending"], 1)
            for name in ("aimode_enrichment_dispatch.json",
                         "aimode_enrichment_census.json"):
                self.assertTrue(os.path.exists(
                    os.path.join(run_dir, name)), name)

    def test_duplicate_live_claim_refused(self):
        """Second agent during live lease gets exit 3, no dispatch."""
        with tempfile.TemporaryDirectory() as run_dir:
            first = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(first["exit_code"], 2)
            second = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-y",
                evidence={}, now=1001.0)
            self.assertEqual(second["exit_code"], 3)
            self.assertFalse(second["dispatch_ready"])

    def test_duplicate_claim_leaves_census_bytes_unchanged(self):
        """Duplicate exit 3 never writes the owner census file."""
        with tempfile.TemporaryDirectory() as run_dir:
            first = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(first["exit_code"], 2)
            census_path = os.path.join(
                run_dir, "aimode_enrichment_census.json")
            sentinel = b'{"owner":"agent-x","sentinel":true}\n'
            with open(census_path, "wb") as handle:
                handle.write(sentinel)
            second = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-y",
                evidence={}, now=1001.0)
            self.assertEqual(second["exit_code"], 3)
            with open(census_path, "rb") as handle:
                self.assertEqual(handle.read(), sentinel)
            leftovers = [name for name in os.listdir(run_dir)
                         if name.endswith(".tmp")]
            self.assertEqual(leftovers, [])

    def test_object_shard_evidence_by_cache_key_answered(self):
        """Recorded object answers merge by cache key to exact query."""
        with tempfile.TemporaryDirectory() as run_dir:
            shard = {"answers": {"team a|league": {
                "team": "Team A", "xg_for_per_match": 1.5,
                "xg_basis": "expected_goals"}}}
            with open(os.path.join(
                    run_dir, "aimode_shard1_evidence.json"),
                    "w", encoding="utf-8") as handle:
                json.dump(shard, handle)
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "exact query q1",
                            cache_key="team a|league")]),
                "agent-x", now=1000.0)
            self.assertEqual(result["census"]["answered"], 1)
            self.assertEqual(result["census"]["consumed"], 0)
            self.assertNotIn("parsed", result["census"])

    def test_shard_evidence_conflict_and_malformed_named(self):
        """Conflicting or malformed shard evidence refuses by name."""
        for answers in ({"team a|league": {"xg": 1}},
                        {"team a|league": 7}):
            with tempfile.TemporaryDirectory() as run_dir:
                for shard_no, value in enumerate(
                        (answers, {"team a|league": {"xg": 2}}), 1):
                    if shard_no == 2 and answers[
                            "team a|league"] == 7:
                        continue
                    with open(os.path.join(
                            run_dir,
                            "aimode_shard%d_evidence.json" % shard_no),
                            "w", encoding="utf-8") as handle:
                        json.dump({"answers": value}, handle)
                result = run_enrichment_owner(
                    run_dir, "2026-12-29", "gen1",
                    pack([entry("sr:match:1", "exact query q1",
                                cache_key="team a|league")]),
                    "agent-x", now=1000.0)
                self.assertEqual(result["exit_code"], 5)
                self.assertIn("malformed",
                              result["census"]["stop_reason"])
                self.assertIn("team a|league",
                              result["census"]["stop_reason"])

    def test_empty_pack_without_provenance_named_exit(self):
        """Empty pack returns named exit 4 with census, no traceback."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1", pack([]), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(result["exit_code"], 4)
            self.assertIn("empty", result["census"]["stop_reason"])
            self.assertTrue(os.path.exists(os.path.join(
                run_dir, "aimode_enrichment_census.json")))

    def test_answered_carry_never_consumed(self):
        """Answered evidence carries, census keeps consumed zero."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={"q1": "verbatim answer"}, now=1000.0)
            self.assertEqual(result["census"]["answered"], 1)
            self.assertEqual(result["census"]["consumed"], 0)
            self.assertNotEqual(result["exit_code"], 0)

    def test_census_bound_shape_booking_gate_proceeds_gaps(self):
        """Producer census binds date, generation, fixtures, gaps.

        Answered-not-accepted is quarantined, so the
        partition reconciles and the booking gate proceeds
        with named gaps and zero consumed claim.
        """
        from booking_delivery_caller import enrichment_readiness
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1"),
                      entry("sr:match:2", "q2")]), "agent-x",
                evidence={"q1": "verbatim answer"},
                now=1000.0)
            census = result["census"]
            self.assertTrue(census["enrichment_run_completed"])
            self.assertEqual(census["board_date"], "2026-12-29")
            self.assertEqual(census["generation_id"], "gen1")
            self.assertEqual(census["fixture_event_ids"],
                             ["sr:match:1", "sr:match:2"])
            self.assertEqual(census["queried"], 2)
            self.assertEqual(census["bundle_universe_fields"], 2)
            self.assertEqual(census["accepted"], 0)
            self.assertEqual(census["quarantined"], 1)
            self.assertEqual(census["pending"], 1)
            self.assertEqual(census["rejected"], 0)
            self.assertEqual(
                census["refused_unknown_queries"], 0)
            self.assertTrue(census["gaps_named"])
            self.assertEqual(census["named_gap_count"], 2)
            self.assertEqual(census["reader_stamped"], 0)
            partition = sum(census[key] for key in (
                "accepted", "unavailable", "quarantined",
                "pending", "expired", "rejected"))
            self.assertEqual(partition, census["queried"])
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json"),
                    encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), census)
            report = enrichment_readiness(
                run_dir, board_date="2026-12-29",
                generation_id="gen1",
                acquired_event_ids=["sr:match:1", "sr:match:2"])
            self.assertTrue(report["ready"], report["reasons"])
            self.assertTrue(report["proceed_with_gaps"])
            self.assertEqual(report["consumed_claim"], 0)
            self.assertFalse(report["pending_zero_claim"])

    def test_refusal_census_never_claims_run_completed(self):
        """Duplicate and empty-pack census stay unbound refusals."""
        with tempfile.TemporaryDirectory() as run_dir:
            run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={}, now=1000.0)
            duplicate = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-y",
                evidence={}, now=1001.0)
            self.assertEqual(duplicate["exit_code"], 3)
            self.assertFalse(
                duplicate["census"]["enrichment_run_completed"])
            self.assertFalse(duplicate["census"]["gaps_named"])
        with tempfile.TemporaryDirectory() as run_dir:
            empty = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1", pack([]),
                "agent-x", evidence={}, now=1000.0)
            self.assertEqual(empty["exit_code"], 4)
            self.assertFalse(
                empty["census"]["enrichment_run_completed"])
            self.assertFalse(empty["census"]["gaps_named"])

    def test_cron_bodies_name_enrichment_entry(self):
        """Pipeline, early and owner crons name the entry command."""
        root = os.path.join(os.path.dirname(__file__), "..", "..")
        for rel in ("crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
                    "crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
                    "crons/daily/oddxg-aimode-acquisition-owner__daily@00:05:00.md"):
            with open(os.path.join(root, rel),
                      encoding="utf-8") as handle:
                body = handle.read()
            self.assertIn("aimode_enrichment_owner.py", body, rel)
            self.assertIn("enrichment", body.lower(), rel)
            # Test-change-reason lane 6035: gate-only check
            # carries expected date and generation beside the
            # one claim entry, so pipeline and early bodies
            # name the dated entry twice and the owner body
            # once. The claim entry stays exactly one.
            expected = 1 if "acquisition-owner" in rel else 2
            self.assertEqual(
                body.count("aimode_enrichment_owner.py --run-dir "
                           "<run folder> --date"), expected, rel)
            self.assertIn("HARD GATE (Peter, 29 Dec 2026", body,
                          rel)
            self.assertIn("No degraded proceed", body, rel)
        for rel, anchor in (
                ("crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
                 "analysis through"),
                ("crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
                 "batch split")):
            with open(os.path.join(root, rel),
                      encoding="utf-8") as handle:
                body = handle.read()
            self.assertLess(body.index("aimode_enrichment_owner.py"),
                            body.index(anchor), rel)
            self.assertLess(body.index("aimode_enrichment_owner.py"),
                            body.rindex("delivery"), rel)

    def test_manifest_note_names_eighth_module_recount(self):
        """Bundle/native notes kept; endpoints producer recounts 60 plus 383."""
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(root, "gate_modules_manifest.json"),
                  encoding="utf-8") as handle:
            manifest = json.load(handle)
        bundle_notes = [note for note in manifest["notes"]
                        if note.startswith("Deterministic fixture bundle")]
        self.assertTrue(bundle_notes)
        self.assertIn("54 core plus 362 import closure equals 416",
                      bundle_notes[-1])
        native_notes = [note for note in manifest["notes"]
                        if note.startswith("Oracle native chosen")]
        self.assertTrue(native_notes)
        self.assertIn("54 core plus 363 import closure equals 417",
                      native_notes[-1])
        featured_notes = [note for note in manifest["notes"]
                          if note.startswith("Featured 12")]
        self.assertTrue(featured_notes)
        self.assertIn("54 core plus 364 import closure equals 418",
                      featured_notes[-1])
        native_caller_notes = [note for note in manifest["notes"]
                               if note.startswith("Oracle native caller")]
        self.assertTrue(native_caller_notes)
        self.assertIn("54 core plus 365 import closure equals 419",
                      native_caller_notes[-1])
        booking_notes = [note for note in manifest["notes"]
                         if note.startswith("Booking and delivery caller")]
        self.assertTrue(booking_notes)
        self.assertIn("55 core plus 365 import closure equals 420",
                      booking_notes[-1])
        arbiter_notes = [note for note in manifest["notes"]
                         if note.startswith("Arbiter signed final")]
        self.assertTrue(arbiter_notes)
        self.assertIn("56 core plus 365 import closure equals 421",
                      arbiter_notes[-1])
        guard_notes = [note for note in manifest["notes"]
                       if note.startswith("Historical scoring guard")]
        self.assertTrue(guard_notes)
        self.assertIn("56 core plus 366 import closure equals 422",
                      guard_notes[-1])
        scored_notes = [note for note in manifest["notes"]
                        if note.startswith("Scored bundle validator")]
        self.assertTrue(scored_notes)
        self.assertIn("56 core plus 367 import closure equals 423",
                      scored_notes[-1])
        endpoint_notes = [note for note in manifest["notes"]
                          if note.startswith(
                              "Endpoint unavailable-reasons")]
        self.assertTrue(endpoint_notes)
        self.assertIn("endpoint_unavailable_reasons.py",
                      endpoint_notes[-1])
        self.assertIn("60 core plus 383 import closure equals 443",
                      endpoint_notes[-1])
        # Test-change-reason: sharp binding note is the last
        # manifest note after restacking onto the booking landing;
        # Test-change-reason: withheld entrypoints joined the manifest 30 Dec 2026, recount 64 core, 845 closure, 909 unique.
        # union recount is 64 core plus 845 closure equals 909.
        booking_notes = [note for note in manifest["notes"]
                         if note.startswith("Booking production")]
        self.assertTrue(booking_notes)
        self.assertIn("booking_production_caller.py",
                      booking_notes[-1])
        sharp_notes = [note for note in manifest["notes"]
                       if note.startswith("Sharp canonical")]
        self.assertTrue(sharp_notes)
        self.assertIn("sharp_record.py", sharp_notes[-1])
        self.assertIn("61 core plus 384 import closure equals 445",
                      sharp_notes[-1])
        # Test-change-reason: merge union keeps the PR 1220 oracle_xg
        # note, the main Oracle 409 note and a merge recount note;
        # assert each by name, never by position alone.
        xg_notes = [note for note in manifest["notes"]
                    if note.startswith("Oracle xG funnel restore")]
        self.assertTrue(xg_notes)
        self.assertIn("oracle_xg_plumbing.py", xg_notes[-1])
        full_notes = [note for note in manifest["notes"]
                      if note.startswith("Oracle 409 verbatim")]
        self.assertTrue(full_notes)
        self.assertIn("61 core plus 842 import closure equals 903",
                      full_notes[-1])
        # Test-change-reason: the withheld manifest note is the
        # last note after the 30 Dec 2026 restack, so select the
        # merge note by its opening words, never by position.
        merge_notes = [note for note in manifest["notes"]
                       if note.startswith(
                           "Merge of PR 1220 with main Oracle 409")]
        self.assertTrue(merge_notes)
        note = merge_notes[-1]
        # Test-change-reason: exactly one note carries the current
        # recount string (the withheld note asserted below); the
        # merge note names the union without repeating the recount,
        # so the recount pin test counts one carrier.
        self.assertIn("union recount is carried by the Oracle 409",
                      note)
        withheld_notes = [note for note in manifest["notes"]
                          if note.startswith(
                              "Withheld manifest sync route")]
        self.assertTrue(withheld_notes)
        self.assertIn("64", withheld_notes[-1])
        self.assertIn("845", withheld_notes[-1])
        self.assertIn("909 unique names", withheld_notes[-1])
        # Test-change-reason: dns_bootstrap shim note joined
        # 31 Dec 2026; the withheld note keeps its historical 845
        # and 909 recount above. Arbiter census closure note joined
        # later 31 Dec 2026 and is the last manifest note; the dns
        # note keeps its historical 847 and 911 recount.
        dns_notes = [note for note in manifest["notes"]
                     if note.startswith(
                         "Dns bootstrap shim sync route")]
        self.assertTrue(dns_notes)
        self.assertIn("oracle_shims/dns_bootstrap.py",
                      dns_notes[-1])
        self.assertIn("911 unique names", dns_notes[-1])
        arbiter_notes = [note for note in manifest["notes"]
                         if note.startswith(
                             "Arbiter census and ledger closure")]
        self.assertTrue(arbiter_notes)
        self.assertIn("851 import closure", arbiter_notes[-1])
        self.assertIn("915 unique names", arbiter_notes[-1])
        score_notes = [note for note in manifest["notes"]
                       if note.startswith("Score matrix record-only")]
        self.assertTrue(score_notes)
        self.assertIn("852 import closure", score_notes[-1])
        self.assertIn("916 unique names", score_notes[-1])
        basket_notes = [note for note in manifest["notes"]
                        if note.startswith("Basket link contract")]
        self.assertTrue(basket_notes)
        self.assertIn("853 import closure", basket_notes[-1])
        self.assertIn("917 unique names", basket_notes[-1])
        # Test-change-reason: frozen booking receipt note from
        # 1 Jan 2027 PR 1309, historical recount kept.
        frozen_notes = [note for note in manifest["notes"]
                        if note.startswith("Frozen booking receipt")]
        self.assertTrue(frozen_notes)
        self.assertIn("854 import closure", frozen_notes[-1])
        self.assertIn("918 unique names", frozen_notes[-1])
        # Test-change-reason: board owner freeze call note from
        # 1 Jan 2027 PR 1323, historical recount kept.
        freeze_notes = [note for note in manifest["notes"]
                        if note.startswith(
                            "Board owner freeze call")]
        self.assertTrue(freeze_notes)
        self.assertIn("854 import closure", freeze_notes[-1])
        self.assertIn("918 unique names", freeze_notes[-1])
        # Test-change-reason: board emit delivery caller note from
        # 1 Jan 2027 PR 1325, historical recount kept.
        emit_notes = [note for note in manifest["notes"]
                      if note.startswith(
                          "Board emit delivery caller")]
        self.assertTrue(emit_notes)
        self.assertIn("856 import closure", emit_notes[-1])
        self.assertIn("920 unique names", emit_notes[-1])
        # Test-change-reason: emit freeze restack recount note is
        # the latest manifest note from 1 Jan 2027 PR 1325.
        restack_notes = [note for note in manifest["notes"]
                         if note.startswith("Emit freeze restack recount")]
        self.assertTrue(restack_notes)
        self.assertIn("857 import closure", restack_notes[-1])
        self.assertIn("921 unique names", restack_notes[-1])
        # Test-change-reason: odds cache freshness note is the latest
        # manifest note from 2 Jan 2027, after the restack recount.
        self.assertTrue(manifest["notes"][-1].startswith(
            "Odds cache freshness"))
        self.assertIn("858 import closure", manifest["notes"][-1])
        self.assertIn("922 unique names", manifest["notes"][-1])
        self.assertIn("oracle_xg_plumbing.py",
                      manifest["import_closure"])
        self.assertIn("oracle_full_plumbing.py",
                      manifest["import_closure"])
        self.assertIn("historical_scoring_guard.py",
                      manifest["import_closure"])
        self.assertIn("scored_record.py", manifest["import_closure"])
        self.assertEqual(len(manifest["modules"]), 64)
        # Test-change-reason: emit freeze restack onto main 527bb5eb 1 Jan 2027 PR 1325, basket_contract joined main PR 1319 and frozen_booking_receipt, board_owner_freeze, board_emit63, board_emit_delivery joined this branch, recount 64 core, 857 closure, 921 unique.
        # Test-change-reason: odds_cache.py joined the manifest 2 Jan 2027 for the 4 hour cached odds body age limit, recount 64 core, 858 closure, 922 unique.
        self.assertEqual(len(manifest["import_closure"]), 858)


if __name__ == "__main__":
    unittest.main()


class EnrichmentFix2Test(unittest.TestCase):
    """Fresh blockers: cron order, consumption route, malformed CLI."""

    def test_cron_pinned_no_old_owner_backfill_steps(self):
        """Pinned paragraphs name enrichment sequence only."""
        root = os.path.join(os.path.dirname(__file__), "..", "..")
        for rel in ("crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
                    "crons/daily/daily-oracle-early-pass__daily@22:00:00.md"):
            with open(os.path.join(root, rel), encoding="utf-8") as h:
                body = h.read()
            self.assertNotIn("AI MODE OWNER STEP", body, rel)
            self.assertNotIn("AI MODE BACKFILL STEP", body, rel)
            self.assertIn("ENRICHMENT OWNER SEQUENCE", body, rel)
            self.assertLess(body.index("ENRICHMENT OWNER SEQUENCE"),
                            body.index("PINNED PIPELINE STEPS"), rel)

    def test_cli_answered_to_consumed_end_to_end(self):
        """CLI builds pack, validates, applies, consumes, gate opens."""
        from aimode_enrichment_owner import main
        with tempfile.TemporaryDirectory() as run_dir:
            events = [{"eventId": "sr:match:1", "home": "Team A",
                       "away": "Team B", "league": "League",
                       "kickoff_wat": "2026-12-29T20:00:00"}]
            with open(os.path.join(run_dir, "events.json"), "w") as h:
                json.dump(events, h)
            answer = {"team": "Team A", "competition": "League",
                      "season": "2026/27", "matches_sample": 10,
                      "xg_for_per_match": 1.5,
                      "xg_against_per_match": 1.1,
                      "xg_for_total": 15.0, "xg_against_total": 11.0,
                      "xg_basis": "expected_goals",
                      "as_of": "2026-12-28",
                      "source_urls": ["https://footystats.org/clubs/team-a"]}
            answer_b = dict(answer, team="Team B",
                            source_urls=[
                                "https://footystats.org/clubs/team-b"])
            shard = {"answers": {"team a|league": answer,
                                 "team b|league": answer_b}}
            with open(os.path.join(
                    run_dir, "aimode_shard1_evidence.json"), "w") as h:
                json.dump(shard, h)
            pack_path = os.path.join(
                run_dir, "aimode_cloud_query_pack.json")
            code = main(["--run-dir", run_dir, "--date", "2026-12-29",
                         "--generation", "gen1", "--pack", pack_path,
                         "--agent", "agent-x", "--now", "1000"])
            self.assertTrue(os.path.exists(pack_path))
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json")) as h:
                census = json.load(h)
            self.assertGreaterEqual(census["accepted"], 1)
            self.assertGreaterEqual(census["joined"], 1)
            self.assertGreaterEqual(census["consumed"], 1)
            # Other fields stay pending named, dispatch ready.
            self.assertGreater(census["pending"], 0)
            self.assertEqual(code, 2)
        # All answered single task: consumed proof stands, but
        # lane 6035 exit 0 needs the whole hard gate ready.
        # This minimal event misses canonical fields the pack
        # omitted, so the owner withholds exit 2 by name.
        with tempfile.TemporaryDirectory() as run_dir:
            events = [{"eventId": "sr:match:1", "home": "Team A",
                       "away": "Team B", "league": "League",
                       "kickoff_wat": "2026-12-29T20:00:00"}]
            with open(os.path.join(run_dir, "events.json"), "w") as h:
                json.dump(events, h)
            answer = {"team": "Team A", "competition": "League",
                      "season": "2026/27", "matches_sample": 10,
                      "xg_for_per_match": 1.5,
                      "xg_against_per_match": 1.1,
                      "xg_for_total": 15.0, "xg_against_total": 11.0,
                      "xg_basis": "expected_goals",
                      "as_of": "2026-12-28",
                      "source_urls": ["https://footystats.org/clubs/team-a"]}
            with open(os.path.join(
                    run_dir, "aimode_shard1_evidence.json"), "w") as h:
                json.dump({"answers": {"team a|league": answer}}, h)
            pack_path = os.path.join(run_dir, "pack.json")
            with open(pack_path, "w") as h:
                json.dump(pack([dict(entry(
                    "sr:match:1", "q1", cache_key="team a|league"),
                    team="Team A", league="League")]), h)
            code = main(["--run-dir", run_dir, "--date", "2026-12-29",
                         "--generation", "gen1", "--pack", pack_path,
                         "--agent", "agent-x", "--now", "1000"])
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json")) as h:
                census = json.load(h)
            self.assertEqual(census["consumed"], 1)
            self.assertEqual(census["pending"], 0)
            self.assertEqual(code, 2)
            self.assertTrue(census["hard_gate_blockers"])

    def test_dispatch_ready_false_no_pending(self):
        """Answered with no pending never claims dispatch ready."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={"q1": "verbatim"}, now=1000.0)
            if result["census"]["pending"] == 0:
                self.assertFalse(result["dispatch_ready"])

    def test_malformed_evidence_cli_named_exit_census(self):
        """Malformed shard evidence exits named, census written."""
        from aimode_enrichment_owner import main
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(
                    run_dir, "aimode_shard1_evidence.json"), "w") as h:
                h.write("{not json")
            pack_path = os.path.join(run_dir, "pack.json")
            with open(pack_path, "w") as h:
                json.dump(pack([entry("sr:match:1", "q1")]), h)
            code = main(["--run-dir", run_dir, "--date", "2026-12-29",
                         "--generation", "gen1", "--pack", pack_path,
                         "--agent", "agent-x", "--now", "1000"])
            self.assertNotEqual(code, 1)
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json")) as h:
                census = json.load(h)
            self.assertIn("malformed", census["stop_reason"])


def snapshot(run_dir):
    """Byte snapshot of every file in the run folder."""
    result = {}
    for root, _dirs, names in os.walk(run_dir):
        for name in names:
            path = os.path.join(root, name)
            with open(path, "rb") as handle:
                result[os.path.relpath(path, run_dir)] = handle.read()
    return result


class NoAgentClaimFirstTest(unittest.TestCase):
    """Lane 6003: deterministic no-agent mode, claim before writes."""

    def test_duplicate_malformed_write_free(self):
        """Duplicate malformed evidence exits 3, writes nothing."""
        with tempfile.TemporaryDirectory() as run_dir:
            first = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(first["exit_code"], 2)
            before = snapshot(run_dir)
            second = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-y",
                evidence={"unknown query": 7}, now=1001.0)
            self.assertEqual(second["exit_code"], 3)
            self.assertEqual(snapshot(run_dir), before)

    def test_duplicate_valid_write_free(self):
        """Duplicate valid evidence exits 3, writes nothing."""
        with tempfile.TemporaryDirectory() as run_dir:
            first = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), "agent-x",
                evidence={}, now=1000.0)
            self.assertEqual(first["exit_code"], 2)
            before = snapshot(run_dir)
            answer = {"team": "Team A", "xg_basis": "expected_goals",
                      "xg_for_per_match": 1.5,
                      "xg_against_per_match": 1.1}
            second = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([dict(entry("sr:match:1", "q1"),
                           team="Team A", league="League")]),
                "agent-y", evidence={"q1": answer}, now=1001.0)
            self.assertEqual(second["exit_code"], 3)
            self.assertEqual(snapshot(run_dir), before)

    def test_no_agent_deterministic_dispatch_named(self):
        """No agent: deterministic driver claims, dispatch named."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1",
                pack([entry("sr:match:1", "q1")]), None,
                evidence={}, now=1000.0)
            self.assertEqual(result["exit_code"], 2)
            self.assertTrue(result["claimed"])
            self.assertTrue(result["dispatch_ready"])
            self.assertEqual(result["census"]["pending"], 1)
            self.assertEqual(result["census"]["consumed"], 0)
            with open(os.path.join(
                    run_dir, "aimode_enrichment_dispatch.json")) as h:
                manifest = json.load(h)
            self.assertEqual(manifest["driver_mode"], "deterministic")
            self.assertIn("agent_needed", manifest)
            self.assertEqual(manifest["agent_needed"]["status"],
                             "unavailable_named")

    def test_no_agent_cli_without_agent_flag(self):
        """Command line runs with no agent flag, exit named."""
        from aimode_enrichment_owner import main
        with tempfile.TemporaryDirectory() as run_dir:
            pack_path = os.path.join(run_dir, "pack.json")
            with open(pack_path, "w") as h:
                json.dump(pack([entry("sr:match:1", "q1")]), h)
            code = main(["--run-dir", run_dir, "--date", "2026-12-29",
                         "--generation", "gen1", "--pack", pack_path,
                         "--now", "1000"])
            self.assertEqual(code, 2)
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json")) as h:
                census = json.load(h)
            self.assertEqual(census["pending"], 1)
            self.assertEqual(census["consumed"], 0)


def write_gate_record(run_dir, tasks, answers=None, census=None,
                      job=None, pack_doc=True):
    """Write owner job, verbatim answers and enrichment census.

    Lane 6035: also writes the current events packet the gate
    binds to, one fixture present in every canonical field
    except home expected goals, and the board generation
    manifest carrying expected identity.
    """
    sys.path.insert(0, os.path.dirname(__file__))
    from hard_gate_fixture import present_event
    events_raw = json.dumps(
        [present_event(xg_home=False)], sort_keys=True).encode()
    with open(os.path.join(run_dir, "events.json"), "wb") as h:
        h.write(events_raw)
    events_sha = hashlib.sha256(events_raw).hexdigest()
    with open(os.path.join(run_dir, "board_generation.json"),
              "w") as h:
        json.dump({"schema": "board-generation-v1",
                   "generation_id": "gen1",
                   "run_date": "2026-12-29", "pass": "main",
                   "state": "provisional"}, h)
    with open(os.path.join(run_dir, "aimode_owner_job.json"), "w") as h:
        json.dump(job or {"board_date": "2026-12-29",
                          "generation_id": "gen1",
                          "tasks": tasks}, h)
    with open(os.path.join(run_dir, "aimode_owner_answers.json"),
              "w") as h:
        json.dump(answers or {}, h)
    if census is None:
        census = {
            "board_date": "2026-12-29", "generation_id": "gen1",
            "queried": len(tasks),
            "answered": sum(1 for t in tasks
                            if t["state"] in ("answered", "accepted",
                                              "joined", "consumed")),
            "accepted": sum(1 for t in tasks
                            if "accepted" in (t.get("milestones")
                                              or [])),
            "joined": sum(1 for t in tasks
                          if "joined" in (t.get("milestones") or [])),
            "consumed": sum(1 for t in tasks
                            if t["state"] == "consumed"),
            "rejected": 0,
            "pending": sum(1 for t in tasks if t["state"] in
                           ("pending", "claimed", "answered",
                            "accepted", "joined")),
            "unavailable": sum(1 for t in tasks
                               if t["state"] == "unavailable_named"),
            "expired": sum(1 for t in tasks
                           if t["state"] == "expired"),
            "stop_reason": None,
            "acquired_fixture_count": 1,
            "acquired_fixture_coverage": {
                "basis": "owner_job_tasks_and_structured_present",
                "board_date": "2026-12-29",
                "generation_id": "gen1",
                "fixture_count": 1,
                "event_ids": ["sr:match:1"],
                "required_fields": [
                    {"event_id": t["event_id"],
                     "field": t["field"],
                     "side": t["side"]} for t in tasks] + [
                    {"event_id": "sr:match:1",
                     "field": "referee", "side": ""}],
                "required_field_count": len(tasks) + 1,
                "pack_provenance": {
                    "board_date": "2026-12-29",
                    "generation": "gen1",
                    "events_file": "events.json",
                    "events_sha256": events_sha,
                    "fixture_count": 1,
                    "fixture_ids": ["sr:match:1"],
                    "total_queries": len(tasks),
                    "task_count": len(tasks),
                    "proven_empty": False}},
            "empty_pack_provenance": None,
            "structured_present": [
                {"event_id": "sr:match:1", "field": "referee",
                 "side": "",
                 "basis": "structured_source_present_not_queried"}],
        }
    with open(os.path.join(
            run_dir, "aimode_enrichment_census.json"), "w") as h:
        json.dump(census, h)
    if not pack_doc:
        return
    pack_doc = {
        "tiers": [{"tier": "xg", "entries": [
            {"eventId": t["event_id"], "field": t["field"],
             "side": t["side"], "query": t["query"]}
            for t in tasks]}],
        "producer": {
            "board_date": "2026-12-29", "generation": "gen1",
            "events_file": "events.json",
            "events_sha256": events_sha,
            "fixture_count": 1, "fixture_ids": ["sr:match:1"],
            "total_queries": len(tasks),
            "task_count": len(tasks), "proven_empty": False}}
    with open(os.path.join(
            run_dir, "aimode_cloud_query_pack.json"), "w") as h:
        json.dump(pack_doc, h)


def gate_task(state, milestones=None, reason=None):
    """One owner task record for hard gate tests."""
    return {"task_id": "t1", "event_id": "sr:match:1",
            "field": "xg", "side": "home", "query": "q1",
            "state": state, "reason": reason,
            "milestones": milestones or []}


class HardEnrichmentGateTest(unittest.TestCase):
    """Peter corrected rule 29 Dec 2026: enrichment runs for
    every acquired fixture, analysis proceeds gaps named."""

    def test_pending_one_fixture_named_gap_analysis_proceeds(self):
        """Pending field is a named gap, analysis proceeds."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [gate_task("pending")])
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertEqual(gate["gap_display"],
                             "Not publicly available")
            self.assertEqual(gate["gap_weight"], 0)
            self.assertTrue(any(
                "state pending" in g and "field xg" in g
                for g in gate["gaps"]))

    def test_answered_writer_census_named_gap(self):
        """Answered task, writer-shaped census pending zero,
        gate opens with gap named, no census mismatch."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [gate_task("answered")])
            # Writer records pending as pending plus claimed.
            _rewrite_json(
                run_dir, "aimode_enrichment_census.json",
                lambda c: c.update(pending=0))
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertTrue(any("state answered" in g
                                for g in gate["gaps"]))

    def test_quarantined_never_blocks(self):
        """Quarantined field named gap, weight zero."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(
                run_dir, [gate_task("quarantined",
                                    reason="answer_not_json")])
            gate = hard_gate(run_dir)
            # Census pending count includes quarantined task.
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertTrue(any("state quarantined" in g
                                for g in gate["gaps"]))

    def test_claimed_named_gap_gate_opens(self):
        """Claimed task is named gap; gate opens, no block."""
        from aimode_enrichment_owner import hard_gate, require_hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [gate_task("claimed")])
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertEqual(gate["exit_code"], 0)
            self.assertTrue(any(
                "state claimed" in g and "field xg" in g
                and "count 1" in g for g in gate["gaps"]))
            require_hard_gate(run_dir, "board")

    def test_absent_census_blocks(self):
        """Absent census is a named defect, never a pass."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            gate = hard_gate(run_dir)
            self.assertFalse(gate["ready"])
            self.assertTrue(any("absent_census" in b
                                for b in gate["blockers"]))

    def test_expired_gap_and_malformed_block(self):
        """Expired is named gap. Malformed census blocks."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(
                run_dir,
                [gate_task("expired", reason="captcha")])
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertTrue(any("expired" in g
                                for g in gate["gaps"]))
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json"),
                    "w") as h:
                h.write("{not json")
            gate = hard_gate(run_dir)
            self.assertFalse(gate["ready"])
            self.assertTrue(any("malformed_census" in b
                                for b in gate["blockers"]))

    def test_unavailable_needs_verbatim_evidence(self):
        """Unavailable never blocks; missing evidence is a
        named gap and structured present stays named."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            task = gate_task("unavailable_named",
                             reason="not_publicly_available")
            write_gate_record(run_dir, [task], answers={})
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertTrue(any("unavailable_without" in g
                                for g in gate["gaps"]))
            write_gate_record(
                run_dir, [task],
                answers={"q1": "Not publicly available."})
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertEqual(
                gate["structured_present"][0]["basis"],
                "structured_source_present_not_queried")

    def test_all_consumed_opens(self):
        """Reader-stamp consumed for every task opens the gate."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            task = gate_task(
                "consumed",
                milestones=["answered", "accepted", "joined",
                            "consumed"])
            write_gate_record(
                run_dir, [task],
                answers={"q1": "Team A expected goals 1.50."})
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertEqual(gate["exit_code"], 0)

    def test_consumed_without_reader_stamp_named_gap(self):
        """Unproven consumed is named gap, never claimed."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(
                run_dir, [gate_task("consumed")],
                answers={"q1": "Team A expected goals 1.50."})
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertTrue(any("reader_stamp" in g
                                for g in gate["gaps"]))

    def test_empty_old_zero_record_blocks(self):
        """Old empty census and job prove no fixture coverage."""
        from aimode_enrichment_owner import hard_gate
        census = {
            "board_date": "2020-01-01", "generation_id": "old",
            "queried": 0, "answered": 0, "accepted": 0,
            "joined": 0, "consumed": 0, "rejected": 0,
            "pending": 0, "unavailable": 0, "expired": 0,
            "stop_reason": None, "structured_present": []}
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(
                run_dir, [], census=census, pack_doc=False,
                job={"board_date": "2020-01-01",
                     "generation_id": "old", "tasks": []})
            gate = hard_gate(run_dir)
            self.assertFalse(gate["ready"])
            self.assertTrue(any(
                "acquired_fixture_coverage" in b
                for b in gate["blockers"]), gate["blockers"])

    def test_missing_identity_blocks(self):
        """Board date and generation are required in both records."""
        from aimode_enrichment_owner import hard_gate
        task = gate_task(
            "consumed",
            milestones=["answered", "accepted", "joined",
                        "consumed"])
        cases = [
            ({"generation_id": "gen1", "tasks": [task]}, None),
            ({"board_date": "2026-12-29", "tasks": [task]}, None),
        ]
        for job, _unused in cases:
            with tempfile.TemporaryDirectory() as run_dir:
                write_gate_record(
                    run_dir, [task], job=job,
                    answers={"q1": "verbatim answer"})
                gate = hard_gate(run_dir)
                self.assertFalse(gate["ready"])
                self.assertTrue(any(
                    "missing_identity" in b
                    for b in gate["blockers"]), gate["blockers"])
        for missing in ("board_date", "generation_id"):
            with tempfile.TemporaryDirectory() as run_dir:
                write_gate_record(
                    run_dir, [task],
                    answers={"q1": "verbatim answer"})
                path = os.path.join(
                    run_dir, "aimode_enrichment_census.json")
                with open(path) as h:
                    census = json.load(h)
                del census[missing]
                with open(path, "w") as h:
                    json.dump(census, h)
                gate = hard_gate(run_dir)
                self.assertFalse(gate["ready"])
                self.assertTrue(any(
                    "missing_identity" in b and missing in b
                    for b in gate["blockers"]), gate["blockers"])

    def test_generation_and_board_date_mismatch_block(self):
        """Census identity must exactly match the owner job."""
        from aimode_enrichment_owner import hard_gate
        task = gate_task(
            "consumed",
            milestones=["answered", "accepted", "joined",
                        "consumed"])
        for key, value in (("generation_id", "gen2"),
                           ("board_date", "2026-12-28")):
            with tempfile.TemporaryDirectory() as run_dir:
                write_gate_record(
                    run_dir, [task],
                    answers={"q1": "verbatim answer"})
                path = os.path.join(
                    run_dir, "aimode_enrichment_census.json")
                with open(path) as h:
                    census = json.load(h)
                census[key] = value
                with open(path, "w") as h:
                    json.dump(census, h)
                gate = hard_gate(run_dir)
                self.assertFalse(gate["ready"])
                self.assertTrue(any(
                    "census_mismatch" in b and key in b
                    for b in gate["blockers"]), gate["blockers"])

    def test_early_manifest_does_not_block_main_census(self):
        """30 Dec 2026: early and main generations coexist.

        The early pass manifest names its own generation.
        The main census gate must judge identity against the
        main board generation only, never union both
        manifests into one expected identity.
        """
        from aimode_enrichment_owner import hard_gate
        task = gate_task(
            "consumed",
            milestones=["answered", "accepted", "joined",
                        "consumed"])
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(
                run_dir, [task],
                answers={"q1": "verbatim answer"})
            with open(os.path.join(
                    run_dir, "early_board_generation.json"),
                    "w") as h:
                json.dump({
                    "schema": "board-generation-v1",
                    "generation_id": "early-gen",
                    "run_date": "2026-12-29", "pass": "early",
                    "state": "provisional"}, h)
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])

    def test_zero_fixtures_named_empty_pack_provenance_opens(self):
        """Zero fixture opening removed lane 6035: it blocks.

        Test-change-reason: security review found the zero
        branch opened beside a real events packet with no
        binding. The producer refuses a zero fixture universe,
        so zero acquired fixtures withholds by name.
        """
        from aimode_enrichment_owner import hard_gate
        provenance = {
            "basis": "empty_pack_provenance_zero_acquired_fixtures",
            "proven_empty": True,
            "board_date": "2026-12-29",
            "generation_id": "gen1",
            "fixture_count": 0,
            "total_queries": 0,
            "task_count": 0}
        census = {
            "board_date": "2026-12-29", "generation_id": "gen1",
            "queried": 0, "answered": 0, "accepted": 0,
            "joined": 0, "consumed": 0, "rejected": 0,
            "pending": 0, "unavailable": 0, "expired": 0,
            "stop_reason": None, "structured_present": [],
            "acquired_fixture_count": 0,
            "acquired_fixture_coverage": dict(provenance),
            "empty_pack_provenance": dict(provenance)}
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [], census=census,
                              pack_doc=False)
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertFalse(gate["ready"], gate["blockers"])
            self.assertTrue(any(
                "acquired_fixture_coverage" in b
                for b in gate["blockers"]), gate["blockers"])

    def test_pack_provenance_omitted_fixture_or_field_blocks(self):
        """Pack provenance counts reconcile to job and coverage."""
        from aimode_enrichment_owner import hard_gate
        task = gate_task(
            "consumed",
            milestones=["answered", "accepted", "joined",
                        "consumed"])
        for key, value in (("fixture_count", 2),
                           ("task_count", 2),
                           ("total_queries", 2)):
            with tempfile.TemporaryDirectory() as run_dir:
                write_gate_record(
                    run_dir, [task],
                    answers={"q1": "verbatim answer"})
                path = os.path.join(
                    run_dir, "aimode_cloud_query_pack.json")
                with open(path) as h:
                    pack_doc = json.load(h)
                pack_doc["producer"][key] = value
                if key == "fixture_count":
                    pack_doc["producer"]["fixture_ids"] = [
                        "sr:match:1", "sr:match:2"]
                with open(path, "w") as h:
                    json.dump(pack_doc, h)
                gate = hard_gate(run_dir)
                self.assertFalse(gate["ready"], key)
                self.assertTrue(any(
                    "pack_provenance" in b
                    for b in gate["blockers"]),
                    (key, gate["blockers"]))

    def test_blocker_text_bounded_no_recorded_secret_echo(self):
        """Blockers carry bounded labels and counts only."""
        from aimode_enrichment_owner import hard_gate
        secret = "SECRET" + "CODE" + "123456"
        task = gate_task("pending", reason=secret)
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [task])
            path = os.path.join(
                run_dir, "aimode_enrichment_census.json")
            with open(path) as h:
                census = json.load(h)
            census["stop_reason"] = secret
            census["queried"] = secret
            with open(path, "w") as h:
                json.dump(census, h)
            gate = hard_gate(run_dir)
            self.assertFalse(gate["ready"])
            self.assertNotIn(secret, " ".join(gate["blockers"]))
            self.assertTrue(all(
                len(b) <= 180 for b in gate["blockers"]))

    def test_direct_analysis_bypass_fails_closed(self):
        """Missing run folder and direct entries refuse analysis."""
        import one_engine
        import story_selector
        self.assertEqual(one_engine.main([]), 2)
        with self.assertRaises(ValueError):
            one_engine.analyse_fixture({"eventId": "sr:match:1"})
        with self.assertRaises(ValueError):
            one_engine.analyse_board([{"eventId": "sr:match:1"}])
        with tempfile.TemporaryDirectory() as run_dir:
            with self.assertRaises(ValueError):
                story_selector.run_board(
                    [{"eventId": "sr:match:1"}], out_dir=run_dir,
                    run_date="2026-12-29", mode="live")
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "story_verdicts.json")))
            events = os.path.join(run_dir, "events.json")
            with open(events, "w") as h:
                json.dump([{"eventId": "sr:match:1"}], h)
            self.assertEqual(story_selector.main(
                [events, "--out", run_dir,
                 "--date", "2026-12-29", "--live"]), 2)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "story_verdicts.json")))

    def test_batch_drivers_carry_gate_fence(self):
        """Every batch driver gates BASE before loading analysis."""
        files_dir = os.path.join(os.path.dirname(__file__), "..")
        for name in ("analyse_batch1.py", "analyse_batch2.py",
                     "analyse_batch3.py", "analyse_batch4.py",
                     "build_batch5.py", "analyze_batch6.py",
                     "build_early_analysis.py"):
            with open(os.path.join(files_dir, name)) as h:
                source = h.read()
            self.assertIn("require_hard_gate(BASE", source, name)
            marker = next(
                value for value in ("BATCH =", "P = json.load",
                                    "EVENTS =")
                if value in source)
            self.assertLess(
                source.index("require_hard_gate(BASE"),
                source.index(marker), name)

    def test_gate_only_cli(self):
        """Gate-only exits 0 pending named gap, 0 ready."""
        from aimode_enrichment_owner import main
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [gate_task("pending")])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--run-dir", run_dir, "--gate-only",
                             "--date", "2026-12-29",
                             "--generation", "gen1"])
            self.assertEqual(code, 0)
            printed = out.getvalue()
            self.assertIn("gaps named", printed)
            self.assertIn("Not publicly available", printed)
            self.assertNotIn("consumed or unavailable", printed)
            task = gate_task(
                "consumed",
                milestones=["answered", "accepted", "joined",
                            "consumed"])
            write_gate_record(run_dir, [task],
                              answers={"q1": "verbatim answer"})
            self.assertEqual(
                main(["--run-dir", run_dir, "--gate-only",
                      "--date", "2026-12-29",
                      "--generation", "gen1"]), 0)
            # Missing expected identity blocks by name.
            os.unlink(os.path.join(
                run_dir, "board_generation.json"))
            self.assertEqual(
                main(["--run-dir", run_dir, "--gate-only"]), 2)


def _ready_task():
    return gate_task(
        "consumed",
        milestones=["answered", "accepted", "joined", "consumed"])


def _rewrite_json(run_dir, name, mutate):
    path = os.path.join(run_dir, name)
    with open(path) as h:
        doc = json.load(h)
    mutate(doc)
    with open(path, "w") as h:
        json.dump(doc, h)
    return doc


class Lane6035HardGateFreshBlockersTest(unittest.TestCase):
    """Fresh and security blockers on head 4338cf29."""

    def test_stale_positive_identity_blocks_entries(self):
        """Stale consistent record blocks analysis and board."""
        import build_report
        import one_engine
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            def stale_census(census):
                census["board_date"] = "2020-01-01"
                census["generation_id"] = "old"
                cov = census["acquired_fixture_coverage"]
                cov["board_date"] = "2020-01-01"
                cov["generation_id"] = "old"
                cov["pack_provenance"]["board_date"] = "2020-01-01"
                cov["pack_provenance"]["generation"] = "old"
            _rewrite_json(run_dir, "aimode_enrichment_census.json",
                          stale_census)
            _rewrite_json(
                run_dir, "aimode_owner_job.json",
                lambda job: job.update(
                    board_date="2020-01-01", generation_id="old"))
            _rewrite_json(
                run_dir, "aimode_cloud_query_pack.json",
                lambda pack_doc: pack_doc["producer"].update(
                    board_date="2020-01-01", generation="old"))
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertFalse(gate["ready"], gate["blockers"])
            self.assertTrue(any(
                "stale_identity" in b for b in gate["blockers"]),
                gate["blockers"])
            events = os.path.join(run_dir, "events.json")
            self.assertEqual(one_engine.main(
                [events, "--out", run_dir,
                 "--date", "2026-12-29",
                 "--generation", "gen1"]), 2)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "story_verdicts.json")))
            old_base = build_report.BASE
            build_report.BASE = run_dir
            try:
                self.assertEqual(build_report.main([]), 2)
            finally:
                build_report.BASE = old_base
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "report.html")))

    def test_missing_expected_identity_blocks(self):
        """No caller, folder or manifest identity means block."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            os.unlink(os.path.join(run_dir, "board_generation.json"))
            gate = hard_gate(run_dir)
            self.assertFalse(gate["ready"], gate["blockers"])
            self.assertTrue(any(
                "missing_expected_identity" in b
                for b in gate["blockers"]), gate["blockers"])
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertTrue(gate["ready"], gate["blockers"])

    def test_field_omitted_consistently_named_gap(self):
        """Uncovered required field is named gap, never blocks."""
        from aimode_enrichment_owner import hard_gate
        sys.path.insert(0, os.path.dirname(__file__))
        from hard_gate_fixture import present_event
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            # Current events packet now also misses home corners.
            # Pack, job and census omit that field consistently,
            # and the stamp digest is restamped to the packet.
            event = present_event(xg_home=False)
            del event["oracle_stats"]["recentCorners"]["home"]
            raw = json.dumps([event], sort_keys=True).encode()
            with open(os.path.join(run_dir, "events.json"),
                      "wb") as h:
                h.write(raw)
            sha = hashlib.sha256(raw).hexdigest()
            _rewrite_json(
                run_dir, "aimode_cloud_query_pack.json",
                lambda pack_doc: pack_doc["producer"].update(
                    events_sha256=sha))
            def restamp(census):
                census["acquired_fixture_coverage"][
                    "pack_provenance"]["events_sha256"] = sha
            _rewrite_json(run_dir, "aimode_enrichment_census.json",
                          restamp)
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertTrue(any(
                "required_field_universe" in g
                and "corners_for_against" in g
                for g in gate["gaps"]), gate["gaps"])

    def test_caller_checked_flag_and_direct_selector_refuse(self):
        """No caller flag and no direct selector analysis."""
        import one_engine
        import story_selector
        event = {"eventId": "sr:match:1"}
        with self.assertRaises((TypeError, ValueError)):
            one_engine.analyse_fixture(
                event, _hard_gate_checked=True)
        with self.assertRaises((TypeError, ValueError)):
            one_engine.analyse_board(
                [event], _hard_gate_checked=True)
        with self.assertRaises(ValueError):
            story_selector.select_fixture(event)
        pick = story_selector.get_story_pick("sr:match:1", event)
        self.assertTrue(pick["no_bet"], pick)
        self.assertIn("hard", pick["evidence"].lower())

    def test_events_packet_binding_blocks(self):
        """Recount, digest missing, malformed, mismatch block."""
        from aimode_enrichment_owner import hard_gate
        cases = ("changed_fixture", "missing_sha", "malformed_sha",
                 "mismatch_sha", "missing_events")
        for case in cases:
            with tempfile.TemporaryDirectory() as run_dir:
                write_gate_record(run_dir, [_ready_task()],
                                  answers={"q1": "verbatim answer"})
                if case == "changed_fixture":
                    sys.path.insert(0, os.path.dirname(__file__))
                    from hard_gate_fixture import present_event
                    raw = json.dumps(
                        [present_event("sr:match:2",
                                       xg_home=False)],
                        sort_keys=True).encode()
                    with open(os.path.join(run_dir, "events.json"),
                              "wb") as h:
                        h.write(raw)
                elif case == "missing_events":
                    os.unlink(os.path.join(run_dir, "events.json"))
                else:
                    value = {"missing_sha": None,
                             "malformed_sha": "not-a-digest",
                             "mismatch_sha": "0" * 64}[case]
                    def mutate(pack_doc, value=value):
                        if value is None:
                            pack_doc["producer"].pop(
                                "events_sha256", None)
                        else:
                            pack_doc["producer"][
                                "events_sha256"] = value
                    _rewrite_json(
                        run_dir, "aimode_cloud_query_pack.json",
                        mutate)
                    def restamp(census, value=value):
                        prov = census[
                            "acquired_fixture_coverage"][
                                "pack_provenance"]
                        if value is None:
                            prov.pop("events_sha256", None)
                        else:
                            prov["events_sha256"] = value
                    _rewrite_json(
                        run_dir, "aimode_enrichment_census.json",
                        restamp)
                gate = hard_gate(
                    run_dir, expected_board_date="2026-12-29",
                    expected_generation_id="gen1")
                self.assertFalse(gate["ready"], (case, gate))
                self.assertTrue(any(
                    "events_packet" in b
                    for b in gate["blockers"]),
                    (case, gate["blockers"]))

    def test_huge_recorded_counts_bounded_blockers(self):
        """Recorded counts echo bounded or as not_count only."""
        from aimode_enrichment_owner import hard_gate
        huge = 10 ** 400
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            _rewrite_json(
                run_dir, "aimode_enrichment_census.json",
                lambda census: census.update(
                    queried=huge, acquired_fixture_count=huge))
            _rewrite_json(
                run_dir, "aimode_cloud_query_pack.json",
                lambda pack_doc: pack_doc["producer"].update(
                    fixture_count=huge, task_count=huge,
                    total_queries=huge))
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertFalse(gate["ready"], gate["blockers"])
            self.assertTrue(all(
                len(b) <= 180 for b in gate["blockers"]),
                gate["blockers"])
            self.assertTrue(any(
                "not_count" in b for b in gate["blockers"]),
                gate["blockers"])


class Lane6043IdentityUnionProofTest(unittest.TestCase):
    """Lane 6041 fresh and security blockers on head 71543a5a."""

    def _stale_record(self, run_dir):
        """Ready record restamped stale, manifest included."""
        write_gate_record(run_dir, [_ready_task()],
                          answers={"q1": "verbatim answer"})

        def stale_census(census):
            census["board_date"] = "2020-01-01"
            census["generation_id"] = "oldgen"
            cov = census["acquired_fixture_coverage"]
            cov["board_date"] = "2020-01-01"
            cov["generation_id"] = "oldgen"
            cov["pack_provenance"]["board_date"] = "2020-01-01"
            cov["pack_provenance"]["generation"] = "oldgen"
        _rewrite_json(run_dir, "aimode_enrichment_census.json",
                      stale_census)
        _rewrite_json(
            run_dir, "aimode_owner_job.json",
            lambda job: job.update(
                board_date="2020-01-01", generation_id="oldgen"))
        _rewrite_json(
            run_dir, "aimode_cloud_query_pack.json",
            lambda pack_doc: pack_doc["producer"].update(
                board_date="2020-01-01", generation="oldgen"))
        _rewrite_json(
            run_dir, "board_generation.json",
            lambda doc: doc.update(
                run_date="2020-01-01", generation_id="oldgen"))

    def _assert_entries_block(self, run_dir, date, generation):
        """Analysis and board entries refuse, writing nothing."""
        import build_report
        import one_engine
        events = os.path.join(run_dir, "events.json")
        self.assertEqual(one_engine.main(
            [events, "--out", run_dir, "--date", date,
             "--generation", generation]), 2)
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, "story_verdicts.json")))
        old_base = build_report.BASE
        build_report.BASE = run_dir
        try:
            self.assertEqual(build_report.main(
                ["--date", date, "--generation", generation]), 2)
        finally:
            build_report.BASE = old_base
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, "report.html")))

    def test_stale_copied_manifest_new_date_folder_blocks(self):
        """Copied manifest cannot self-certify a stale record."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as parent:
            run_dir = os.path.join(parent, "2026-12-29")
            os.makedirs(run_dir)
            self._stale_record(run_dir)
            for kwargs in (
                    {},
                    {"expected_board_date": "2026-12-29",
                     "expected_generation_id": "gen1"},
                    {"expected_generation_id": "gen1"},
                    {"expected_board_date": "2026-12-29"}):
                gate = hard_gate(run_dir, **kwargs)
                self.assertFalse(gate["ready"], (kwargs, gate))
                self.assertTrue(any(
                    "stale_identity" in b
                    for b in gate["blockers"]),
                    (kwargs, gate["blockers"]))
            self._assert_entries_block(
                run_dir, "2026-12-29", "gen1")

    def test_caller_differing_while_manifest_matches_blocks(self):
        """Caller authority is exact, manifest only fills missing."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            for kwargs in (
                    {"expected_board_date": "2026-12-29",
                     "expected_generation_id": "gen2"},
                    {"expected_board_date": "2026-12-28",
                     "expected_generation_id": "gen1"},
                    {"expected_generation_id": "gen2"},
                    {"expected_board_date": "2026-12-28"}):
                gate = hard_gate(run_dir, **kwargs)
                self.assertFalse(gate["ready"], (kwargs, gate))
                self.assertTrue(any(
                    "stale_identity" in b and "caller" in b
                    for b in gate["blockers"]),
                    (kwargs, gate["blockers"]))
            self._assert_entries_block(
                run_dir, "2026-12-29", "gen2")

    def test_folder_differing_while_manifest_matches_blocks(self):
        """Folder date disagreement blocks even if caller matches."""
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as parent:
            run_dir = os.path.join(parent, "2026-12-28")
            os.makedirs(run_dir)
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertFalse(gate["ready"], gate["blockers"])
            self.assertTrue(any(
                "stale_identity" in b and "folder" in b
                for b in gate["blockers"]), gate["blockers"])
            self._assert_entries_block(
                run_dir, "2026-12-29", "gen1")

    def test_proof_bound_to_run_folder_date_generation(self):
        """Generation 1 proof cannot authorise generation 2."""
        import one_engine
        import story_selector
        from aimode_enrichment_owner import hard_gate
        event = {"eventId": "sr:match:1"}
        with tempfile.TemporaryDirectory() as run_dir:
            write_gate_record(run_dir, [_ready_task()],
                              answers={"q1": "verbatim answer"})
            gate = hard_gate(
                run_dir, expected_board_date="2026-12-29",
                expected_generation_id="gen1")
            self.assertTrue(gate["ready"], gate["blockers"])
            proof = gate["proof"]
            with self.assertRaises(ValueError) as caught:
                one_engine.analyse_fixture(
                    event, run_dir=run_dir,
                    board_date="2026-12-29",
                    generation_id="gen2", _gate_proof=proof)
            self.assertIn("gate_proof_identity_mismatch",
                          str(caught.exception))
            with self.assertRaises(ValueError) as caught:
                story_selector.select_fixture(
                    event, run_dir=run_dir,
                    board_date="2026-12-29",
                    generation_id="gen2", _gate_proof=proof)
            self.assertIn("gate_proof_identity_mismatch",
                          str(caught.exception))
            with self.assertRaises(ValueError) as caught:
                one_engine.analyse_board(
                    [], run_dir=os.path.join(run_dir, "elsewhere"),
                    board_date="2026-12-29",
                    generation_id="gen1", _gate_proof=proof)
            self.assertIn("gate_proof_identity_mismatch",
                          str(caught.exception))
            pick = story_selector.get_story_pick(
                "sr:match:1", event, run_dir=run_dir,
                board_date="2026-12-29", generation_id="gen2",
                _gate_proof=proof)
            self.assertTrue(pick["no_bet"], pick)
            self.assertIn("gate_proof_identity_mismatch",
                          pick["evidence"])
            self.assertTrue(proof.verify(
                run_dir=run_dir, board_date="2026-12-29",
                generation_id="gen1"))
            self.assertEqual(one_engine.analyse_board(
                [], run_dir=run_dir, board_date="2026-12-29",
                generation_id="gen1", _gate_proof=proof), [])

    def test_events_rows_unique_identity_row_count_bounded(self):
        """Duplicate, identity-less, malformed rows block bounded."""
        from aimode_enrichment_owner import hard_gate
        sys.path.insert(0, os.path.dirname(__file__))
        from hard_gate_fixture import present_event
        ready = present_event(xg_home=False)
        cases = {
            "duplicate": [ready, dict(ready)],
            "identity_less": [ready, {"home": "Team A"}],
            "non_record": [ready, "secret-shaped-row-value"],
            "blank_identity": [ready, {"eventId": "  "}],
            "numeric_identity": [ready, {"eventId": 123}],
            "split_identity": [ready, {
                "eventId": "sr:match:2",
                "event_id": "sr:match:3"}],
            "empty": [],
        }
        for case, rows in cases.items():
            with tempfile.TemporaryDirectory() as run_dir:
                write_gate_record(run_dir, [_ready_task()],
                                  answers={"q1": "verbatim answer"})
                raw = json.dumps(rows, sort_keys=True).encode()
                with open(os.path.join(run_dir, "events.json"),
                          "wb") as h:
                    h.write(raw)
                sha = hashlib.sha256(raw).hexdigest()
                _rewrite_json(
                    run_dir, "aimode_cloud_query_pack.json",
                    lambda pack_doc, sha=sha: pack_doc[
                        "producer"].update(events_sha256=sha))

                def restamp(census, sha=sha):
                    census["acquired_fixture_coverage"][
                        "pack_provenance"]["events_sha256"] = sha
                _rewrite_json(
                    run_dir, "aimode_enrichment_census.json",
                    restamp)
                gate = hard_gate(
                    run_dir, expected_board_date="2026-12-29",
                    expected_generation_id="gen1")
                self.assertFalse(gate["ready"], (case, gate))
                self.assertTrue(any(
                    "events_packet" in b and "row" in b
                    for b in gate["blockers"]),
                    (case, gate["blockers"]))
                self.assertTrue(all(
                    len(b) <= 180 for b in gate["blockers"]),
                    (case, gate["blockers"]))
                self.assertNotIn(
                    "secret-shaped-row-value",
                    " ".join(gate["blockers"]))
