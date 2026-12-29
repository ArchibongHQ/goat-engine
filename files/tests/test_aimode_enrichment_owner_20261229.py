"""Enrichment-time AI Mode owner entry tests, lane 5986.

Purpose: prove the enrichment stage itself names and drives the
acquisition owner, so no coordinator dispatch is needed. Covers
dispatch manifest, duplicate claim, empty pack provenance, answered
carry, pacing, zero-consumed gate, census states and cron timing.
"""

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
                with self.assertRaises(ValueError) as caught:
                    run_enrichment_owner(
                        run_dir, "2026-12-29", "gen1",
                        pack([entry("sr:match:1", "exact query q1",
                                    cache_key="team a|league")]),
                        "agent-x", now=1000.0)
                self.assertIn("team a|league", str(caught.exception))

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
            self.assertEqual(
                body.count("aimode_enrichment_owner.py"), 1, rel)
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
        """Manifest note recounts 53 plus 358 equals 411 by name."""
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(root, "gate_modules_manifest.json"),
                  encoding="utf-8") as handle:
            manifest = json.load(handle)
        note = manifest["notes"][-1]
        self.assertIn("aimode_enrichment_owner.py", note)
        self.assertIn("53 core plus 358 import closure equals 411",
                      note)
        self.assertEqual(len(manifest["modules"]), 53)
        self.assertEqual(len(manifest["import_closure"]), 358)


if __name__ == "__main__":
    unittest.main()
