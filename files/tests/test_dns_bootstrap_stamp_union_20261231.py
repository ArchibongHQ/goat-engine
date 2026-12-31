"""31 Dec 2026 board blockers: dns_bootstrap shim, stamp union.

Purpose: the 31 Dec main pass crashed twice in plumbing. First,
google_ai_mode --offline imported the verbatim Oracle
fetch_xg_fallback, which imports scrape_fixtures, which imports
dns_bootstrap; that module was absent from oracle_imported/tools
and from the synced run folder, so the import died before any
query ran. Second, the enrichment owner refused the main pack
because the producer stamp counted 467 main pack tasks while the
saved early job carried 471 union tasks, so a lawful early to
main carryover read as a stamp lie.

Inputs: synthetic packs and owner records in a temp run folder,
plus the gate manifest and a manifest-only copy of the files
tree for the import proof. No network, no booking.
Outputs: pass or fail only.
Failure behaviour: a missing shim, a stamp compared against the
union, a retained early task blocking the hard gate, or a stamp
lie that stops refusing fails by name. Oracle files stay
verbatim; only plumbing around them changes.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

FILES = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, FILES)

from aimode_owner_caller import run_caller  # noqa: E402


def stamped_pack(entries, generation):
    """One tier pack whose producer stamp counts its own tasks."""
    return {
        "date": "2026-12-31", "egress": "cloud",
        "generatedAt": "x", "execution": {},
        "excluded_fixtures": [],
        "producer": {
            "board_date": "2026-12-31", "generation": generation,
            "fixture_count": 1, "fixture_ids": ["sr:match:1"],
            "total_queries": len(entries),
            "task_count": len(entries), "proven_empty": False},
        "tiers": [{"tier": "xg_all_fixtures",
                   "queries": len(entries), "entries": entries}],
    }


def entry(query, field="xg", side="home"):
    return {"rank": 1, "tier": "xg_all_fixtures",
            "eventId": "sr:match:1", "home": "A", "away": "B",
            "league": "L", "query": query, "cache_path": "c",
            "validation": {}, "side": side, "team": "A",
            "field": field}


class StampUnionTest(unittest.TestCase):
    """Stamp counts the pack; the union still gates."""

    def test_early_carryover_main_stamp_counts_main_pack(self):
        with tempfile.TemporaryDirectory() as run_dir:
            early = stamped_pack(
                [entry("q1"), entry("q2", "corners_rate"),
                 entry("q-early-only", "referee", "")],
                "2026-12-31-early")
            result = run_caller(
                run_dir, "2026-12-31", "2026-12-31-early", early,
                "agent-one", {"q-early-only": "named referee"},
                now=1000.0)
            self.assertEqual(result["census"]["total"], 3)
            # Main pack drops the early-only task; its stamp
            # honestly counts the two main tasks, while the saved
            # job union still holds all three.
            main = stamped_pack(
                [entry("q1"), entry("q2", "corners_rate")],
                "2026-12-31-main")
            result = run_caller(
                run_dir, "2026-12-31", "2026-12-31-main", main,
                "agent-one", {}, now=2000.0)
            self.assertEqual(result["exit_code"], 2)
            self.assertEqual(result["census"]["total"], 3)
            self.assertEqual(
                len(result["gate"]["pending_task_ids"]), 3)

    def test_stamp_lie_still_refuses(self):
        with tempfile.TemporaryDirectory() as run_dir:
            pack = stamped_pack([entry("q1")], "2026-12-31-main")
            pack["producer"]["task_count"] = 99
            with self.assertRaisesRegex(ValueError, "task_count"):
                run_caller(run_dir, "2026-12-31",
                           "2026-12-31-main", pack, "agent-one",
                           {}, now=1000.0)

    def test_hard_gate_retained_early_task_does_not_block(self):
        sys.path.insert(0, os.path.dirname(__file__))
        from hard_gate_fixture import present_event
        from aimode_enrichment_owner import hard_gate
        with tempfile.TemporaryDirectory() as run_dir:
            events_raw = json.dumps(
                [present_event(xg_home=False)],
                sort_keys=True).encode()
            with open(os.path.join(run_dir, "events.json"),
                      "wb") as handle:
                handle.write(events_raw)
            events_sha = hashlib.sha256(events_raw).hexdigest()
            with open(os.path.join(
                    run_dir, "board_generation.json"), "w") as h:
                json.dump({"schema": "board-generation-v1",
                           "generation_id": "gen1",
                           "run_date": "2026-12-31",
                           "pass": "main",
                           "state": "provisional"}, h)
            pack_task = {"task_id": "t1",
                         "event_id": "sr:match:1", "field": "xg",
                         "side": "home", "query": "q1",
                         "state": "pending", "reason": None,
                         "milestones": []}
            retained = dict(pack_task, task_id="t-early",
                            field="referee", side="",
                            query="q-early-only")
            with open(os.path.join(
                    run_dir, "aimode_owner_job.json"), "w") as h:
                json.dump({"board_date": "2026-12-31",
                           "generation_id": "gen1",
                           "tasks": [pack_task, retained]}, h)
            with open(os.path.join(
                    run_dir, "aimode_owner_answers.json"),
                    "w") as h:
                json.dump({}, h)
            stamp = {"board_date": "2026-12-31",
                     "generation": "gen1",
                     "events_file": "events.json",
                     "events_sha256": events_sha,
                     "fixture_count": 1,
                     "fixture_ids": ["sr:match:1"],
                     "total_queries": 1, "task_count": 1,
                     "proven_empty": False}
            census = {
                "board_date": "2026-12-31",
                "generation_id": "gen1", "queried": 2,
                "answered": 0, "accepted": 0, "joined": 0,
                "consumed": 0, "rejected": 0, "pending": 2,
                "unavailable": 0, "expired": 0,
                "stop_reason": None,
                "acquired_fixture_count": 1,
                "acquired_fixture_coverage": {
                    "basis": "owner_job_tasks_and_structured_present",
                    "board_date": "2026-12-31",
                    "generation_id": "gen1", "fixture_count": 1,
                    "event_ids": ["sr:match:1"],
                    "required_fields": [
                        {"event_id": "sr:match:1", "field": "xg",
                         "side": "home"},
                        {"event_id": "sr:match:1",
                         "field": "referee", "side": ""}],
                    "required_field_count": 2,
                    "pack_provenance": stamp},
                "empty_pack_provenance": None,
                "structured_present": [
                    {"event_id": "sr:match:1", "field": "referee",
                     "side": "",
                     "basis": "structured_source_present_not_queried"}],
            }
            with open(os.path.join(
                    run_dir, "aimode_enrichment_census.json"),
                    "w") as h:
                json.dump(census, h)
            pack_doc = {
                "tiers": [{"tier": "xg", "entries": [
                    {"eventId": "sr:match:1", "field": "xg",
                     "side": "home", "query": "q1"}]}],
                "producer": stamp}
            with open(os.path.join(
                    run_dir, "aimode_cloud_query_pack.json"),
                    "w") as h:
                json.dump(pack_doc, h)
            gate = hard_gate(run_dir)
            self.assertTrue(gate["ready"], gate["blockers"])
            self.assertFalse(any(
                "pack_provenance" in blocker
                for blocker in gate["blockers"]))


class DnsBootstrapShimTest(unittest.TestCase):
    """Oracle import resolves dns_bootstrap in a synced copy."""

    def test_shim_in_manifest_exactly_once(self):
        with open(os.path.join(
                FILES, "gate_modules_manifest.json")) as handle:
            manifest = json.load(handle)
        names = manifest["modules"] + manifest["import_closure"]
        self.assertEqual(
            names.count("oracle_shims/dns_bootstrap.py"), 1)
        self.assertTrue(os.path.isfile(os.path.join(
            FILES, "oracle_shims", "dns_bootstrap.py")))

    def test_manifest_only_copy_imports_oracle_xg_fallback(self):
        with open(os.path.join(
                FILES, "gate_modules_manifest.json")) as handle:
            manifest = json.load(handle)
        names = manifest["modules"] + manifest["import_closure"]
        with tempfile.TemporaryDirectory() as run_dir:
            for name in names:
                source = os.path.join(FILES, name)
                target = os.path.join(run_dir, name)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(source, target)
            # The synced run folder carries the top level
            # diagnostic dns_bootstrap.py beside the shim; the
            # shim must still win the Oracle import, because the
            # diagnostic module has no ensure or chromium_args.
            self.assertTrue(os.path.exists(
                os.path.join(run_dir, "dns_bootstrap.py")))
            probe = (
                "import google_ai_mode\n"
                "tool = google_ai_mode.oracle_tool("
                "'fetch_xg_fallback')\n"
                "import dns_bootstrap\n"
                "assert callable(tool.fetch_xg_fallback_table)\n"
                "assert callable(dns_bootstrap.ensure)\n"
                "assert dns_bootstrap.chromium_args() == []\n"
                "print('dns shim ok')\n")
            result = subprocess.run(
                [sys.executable, "-c", probe], cwd=run_dir,
                capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0,
                             result.stdout + result.stderr)
            self.assertIn("dns shim ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
