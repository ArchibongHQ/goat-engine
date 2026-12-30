"""Board generation identity rebind tests, 30 Dec 2026.

Purpose: pin that AI Mode enrichment adopts the board manifest
generation, a mismatched caller generation refuses before any
dispatch, and the rebind producer aligns a coherent enrichment
set to the manifest with provenance instead of a hand edit.
Inputs: temporary run folders. Outputs: assertions only.
Failure behaviour: any third generation, promoted manifest,
live lease or existing codes must refuse with files untouched.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_enrichment_owner as owner  # noqa: E402

BOARD = "2026-12-30-main-011012-5325e59e"
OLD = "2026-12-30-main-015655"
DATE = "2026-12-30"


def write(run, name, doc):
    with open(os.path.join(run, name), "w") as handle:
        json.dump(doc, handle)


def read(run, name):
    with open(os.path.join(run, name)) as handle:
        return json.load(handle)


def seed(run, state="provisional", shard_gen=OLD):
    write(run, "board_generation.json", {
        "schema": "board-generation-v1", "generation_id": BOARD,
        "run_date": DATE, "pass": "main", "state": state})
    write(run, "aimode_cloud_query_pack.json", {
        "date": DATE, "tiers": {},
        "producer": {"board_date": DATE, "generation": OLD}})
    write(run, "aimode_owner_job.json", {
        "board_date": DATE, "generation_id": OLD, "tasks": [],
        "owner": None, "lease_expires_at": None})
    for shard in (1, 2):
        write(run, "aimode_bundle_evidence_shard%d.json" % shard, {
            "board_date": DATE, "generation_id": shard_gen,
            "bundles": {}})


class RebindTest(unittest.TestCase):
    def test_rebind_aligns_set_with_provenance(self):
        with tempfile.TemporaryDirectory() as run:
            seed(run)
            result = owner.rebind_to_board_generation(run, DATE)
            self.assertEqual(result["generation_id"], BOARD)
            self.assertEqual(result["previous_generation_id"], OLD)
            pack = read(run, "aimode_cloud_query_pack.json")
            self.assertEqual(pack["producer"]["generation"], BOARD)
            self.assertEqual(
                pack["producer"]["previous_generation_id"], OLD)
            job = read(run, "aimode_owner_job.json")
            self.assertEqual(job["generation_id"], BOARD)
            shard = read(run, "aimode_bundle_evidence_shard1.json")
            self.assertEqual(shard["generation_id"], BOARD)
            record = read(run, "aimode_generation_rebind.json")
            self.assertEqual(record["previous_generation_id"], OLD)

    def test_third_generation_refuses_untouched(self):
        with tempfile.TemporaryDirectory() as run:
            seed(run, shard_gen="2026-12-30-main-999999")
            with self.assertRaises(ValueError):
                owner.rebind_to_board_generation(run, DATE)
            job = read(run, "aimode_owner_job.json")
            self.assertEqual(job["generation_id"], OLD)

    def test_promoted_manifest_and_codes_refuse(self):
        with tempfile.TemporaryDirectory() as run:
            seed(run, state="promoted")
            with self.assertRaises(ValueError):
                owner.rebind_to_board_generation(run, DATE)
        with tempfile.TemporaryDirectory() as run:
            seed(run)
            write(run, "codes.json", {})
            with self.assertRaises(ValueError):
                owner.rebind_to_board_generation(run, DATE)

    def test_main_defaults_and_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as run:
            seed(run)
            # Mismatched caller generation: named refusal, exit 2,
            # no census written by a doomed dispatch.
            code = owner.main([
                "--run-dir", run, "--date", DATE,
                "--generation", OLD,
                "--pack", os.path.join(
                    run, "aimode_cloud_query_pack.json")])
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(
                os.path.join(run, "aimode_enrichment_census.json")))


if __name__ == "__main__":
    unittest.main()
