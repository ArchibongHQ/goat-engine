"""S5 context rehydration: after compaction, registry and artefacts rule.

Replay cases are today's real drift: a summary-only plan that dropped the
Oracle native slip row (D02) and invented a league cap must fail. A plan
bound to registry rows, with artefact fields checked by hash, must pass.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from context_rehydration import (  # noqa: E402
    build_pack,
    check_plan,
    make_acknowledgement,
    verify_acknowledgement,
)

MATRIX = {
    "schema": "directive-compliance-matrix-v1",
    "generation_checked": "2026-12-25-main-134957-470e9ec4",
    "gate_rule": "Board cannot ship with a violated or unproven row.",
    "rows": [
        {"id": "D02", "directive": "Oracle native slip categories adopted",
         "exact_peter_words": "Unknown verbatim. Do not reconstruct.",
         "date_source": "Authorised 24 Dec 2026 in substance.",
         "status": "violated", "owner": "lane 212"},
        {"id": "D09", "directive": "No invented caps or league fences",
         "exact_peter_words": "Unknown verbatim. Do not reconstruct.",
         "date_source": "Standing rule in records.",
         "status": "violated", "owner": "lane 212"},
        {"id": "D17", "directive": "Simulated Reality hard excluded",
         "exact_peter_words": "Unknown verbatim. Do not reconstruct.",
         "date_source": "Standing rule in records.",
         "status": "proven", "owner": "acquisition"},
    ],
}


class RehydrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.matrix_path = os.path.join(self.tmp.name, "matrix.json")
        with open(self.matrix_path, "w") as fh:
            json.dump(MATRIX, fh)
        self.artefact = os.path.join(self.tmp.name, "slips.json")
        with open(self.artefact, "w") as fh:
            fh.write('{"categories": 21, "codes": 0}')
        self.pack = build_pack(
            matrix_path=self.matrix_path,
            artefact_paths=[self.artefact],
            heads={"local_main": "2337c32b", "origin_main": "9dd66964"},
            generation_state={"generation_id": MATRIX["generation_checked"],
                              "codes": 0, "delivered": False},
            summary_text="Compacted summary. Oracle slips roughly handled.",
        )

    def test_pack_marks_summary_non_authoritative_and_hashes_artefacts(self):
        self.assertFalse(self.pack["summary"]["authoritative"])
        self.assertIn("interpretation", self.pack["summary"]["label"].lower())
        row_ids = [r["id"] for r in self.pack["registry_rows"]]
        self.assertEqual(row_ids, ["D02", "D09", "D17"])
        art = self.pack["artefacts"][0]
        expect = hashlib.sha256(b'{"categories": 21, "codes": 0}').hexdigest()
        self.assertEqual(art["sha256"], expect)
        self.assertEqual(self.pack["heads"]["local_main"], "2337c32b")
        self.assertEqual(self.pack["required_row_ids"], ["D02", "D09"])
        self.assertTrue(self.pack["generated_at_wat"].endswith("+01:00"))

    def test_summary_only_plan_missing_oracle_row_and_invented_cap_fails(self):
        plan = {
            "basis": "summary",
            "cited_row_ids": ["D09"],
            "items": [
                {"kind": "rule", "registry_id": None,
                 "text": "Cap each league at two legs per slip."},
                {"kind": "step", "registry_id": "D09",
                 "text": "Remove the league fence."},
            ],
            "artefact_fields_checked": [],
        }
        result = check_plan(self.pack, plan)
        self.assertFalse(result["ok"])
        codes = {(f["code"], f.get("row_id")) for f in result["findings"]}
        self.assertIn(("summary_basis", None), codes)
        self.assertIn(("missing_row", "D02"), codes)
        self.assertIn(("orphan_rule", None), codes)
        self.assertIn(("artefact_not_checked", None), codes)

    def test_registry_bound_plan_passes(self):
        plan = {
            "basis": "registry",
            "cited_row_ids": ["D02", "D09"],
            "items": [
                {"kind": "step", "registry_id": "D02",
                 "text": "Invoke Oracle native slips through plumbing."},
                {"kind": "rule", "registry_id": "D09",
                 "text": "League priority ranks legs, never fences them."},
                {"kind": "step", "registry_id": None,
                 "text": "Lane choice: write the census beside the slips."},
            ],
            "artefact_fields_checked": [
                {"path": self.artefact,
                 "sha256": self.pack["artefacts"][0]["sha256"]}],
        }
        result = check_plan(self.pack, plan)
        self.assertEqual(result["findings"], [])
        self.assertTrue(result["ok"])

    def test_deferred_row_needs_named_owner_and_reason(self):
        plan = {
            "basis": "registry",
            "cited_row_ids": ["D09"],
            "deferred_rows": [{"row_id": "D02", "owner": "lane 212",
                               "reason": "Catalogue table not yet landed."}],
            "items": [{"kind": "step", "registry_id": "D09",
                       "text": "Remove the league fence."}],
            "artefact_fields_checked": [
                {"path": self.artefact,
                 "sha256": self.pack["artefacts"][0]["sha256"]}],
        }
        self.assertTrue(check_plan(self.pack, plan)["ok"])
        plan["deferred_rows"] = [{"row_id": "D02"}]
        result = check_plan(self.pack, plan)
        self.assertFalse(result["ok"])
        self.assertIn("deferral_incomplete",
                      {f["code"] for f in result["findings"]})

    def test_stale_artefact_hash_fails(self):
        plan = {
            "basis": "registry",
            "cited_row_ids": ["D02", "D09"],
            "items": [],
            "artefact_fields_checked": [
                {"path": self.artefact, "sha256": "0" * 64}],
        }
        result = check_plan(self.pack, plan)
        self.assertIn("artefact_stale", {f["code"] for f in result["findings"]})

    def test_unknown_registry_id_fails(self):
        plan = {
            "basis": "registry",
            "cited_row_ids": ["D02", "D09", "D99"],
            "items": [{"kind": "rule", "registry_id": "D99",
                       "text": "Invented row, invented rule."}],
            "artefact_fields_checked": [
                {"path": self.artefact,
                 "sha256": self.pack["artefacts"][0]["sha256"]}],
        }
        result = check_plan(self.pack, plan)
        self.assertIn("unknown_row", {f["code"] for f in result["findings"]})

    def test_acknowledgement_round_trip_and_tamper_refusal(self):
        ack = make_acknowledgement(self.pack, agent="lane 235")
        self.assertEqual(ack["row_ids_read"], ["D02", "D09", "D17"])
        self.assertFalse(ack["summary_authoritative"])
        self.assertTrue(ack["acknowledged_at_wat"].endswith("+01:00"))
        self.assertTrue(verify_acknowledgement(self.pack, ack)["ok"])
        ack["artefact_fields_checked"][0]["sha256"] = "f" * 64
        result = verify_acknowledgement(self.pack, ack)
        self.assertFalse(result["ok"])
        self.assertIn("artefact_stale", {f["code"] for f in result["findings"]})


if __name__ == "__main__":
    unittest.main()
