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
            recorded_owners=["lane 212"],
            recorded_coordinators=["coordinator"],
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
                               "reason": "Blocked on the catalogue "
                                         "gate landing.",
                               "review_point": "2027-01-05"}],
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


class Lane246IncidentTest(RehydrationTest):
    """Incident cases from the lane 246 review. Each bypass must fail
    by name. Registry-bound and real deferral shapes must pass."""

    def _checked(self):
        return [{"path": self.artefact,
                 "sha256": self.pack["artefacts"][0]["sha256"]}]

    def test_defer_all_placeholder_fails(self):
        plan = {
            "basis": "registry", "cited_row_ids": [],
            "deferred_rows": [
                {"row_id": "D02", "owner": "x", "reason": "later"},
                {"row_id": "D09", "owner": "x", "reason": "later"}],
            "items": [], "artefact_fields_checked": self._checked(),
        }
        result = check_plan(self.pack, plan)
        self.assertFalse(result["ok"])
        self.assertIn("deferral_incomplete",
                      {f["code"] for f in result["findings"]})

    def test_real_deferral_all_required_with_countersign_passes(self):
        plan = {
            "basis": "registry", "cited_row_ids": [],
            "deferred_rows": [
                {"row_id": "D02", "owner": "lane 212",
                 "reason": "Blocked on the catalogue gate landing.",
                 "review_point": "2027-01-05"},
                {"row_id": "D09", "owner": "lane 212",
                 "reason": "Waiting on the fence audit dependency.",
                 "review_point": "2027-01-05"}],
            "deferral_countersign": {"by": "coordinator",
                                     "at_wat": self.pack["generated_at_wat"]},
            "items": [], "artefact_fields_checked": self._checked(),
        }
        self.assertEqual(check_plan(self.pack, plan)["findings"], [])
        del plan["deferral_countersign"]
        result = check_plan(self.pack, plan)
        self.assertIn("deferral_countersign_missing",
                      {f["code"] for f in result["findings"]})

    def test_restriction_as_task_item_is_orphan(self):
        for item in (
                {"kind": "task", "registry_id": None,
                 "text": "Maximum two legs per league, watchlist "
                         "demoted leagues."},
                {"registry_id": None,
                 "text": "Cap each league at two legs."},
                {"kind": "note", "registry_id": None, "waiver": True,
                 "text": "Never book a league below the floor."}):
            plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                    "items": [item],
                    "artefact_fields_checked": self._checked()}
            result = check_plan(self.pack, plan)
            self.assertIn("orphan_rule",
                          {f["code"] for f in result["findings"]}, item)

    def test_missing_artefact_refused_at_build_and_in_check(self):
        missing = os.path.join(self.tmp.name, "nope.json")
        with self.assertRaises(ValueError):
            build_pack(matrix_path=self.matrix_path,
                       artefact_paths=[missing])
        pack = json.loads(json.dumps(self.pack))
        pack["artefacts"] = [{"path": missing, "exists": False,
                              "bytes": None, "sha256": None}]
        plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                "items": [],
                "artefact_fields_checked": [{"path": missing,
                                             "sha256": None}]}
        result = check_plan(pack, plan)
        self.assertIn("artefact_missing",
                      {f["code"] for f in result["findings"]})

    def test_stale_or_doctored_pack_fails(self):
        plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                "items": [], "artefact_fields_checked": self._checked()}
        for mutate, code in (
                (lambda p: p.update(generated_at_wat="2026-01-01T00:00:00+01:00"),
                 "pack_stale"),
                (lambda p: p["summary"].update(authoritative=True),
                 "summary_basis"),
                (lambda p: p.update(schema="other-v9"), "pack_schema"),
                (lambda p: p["matrix"].update(sha256="deadbeef"),
                 "matrix_stale"),
                (lambda p: p.update(heads={"local_main": "deadbeef"}),
                 "head_mismatch")):
            pack = json.loads(json.dumps(self.pack))
            mutate(pack)
            result = check_plan(
                pack, plan,
                expected_heads={"local_main": "2337c32b"})
            self.assertIn(code, {f["code"] for f in result["findings"]},
                          code)

    def test_duplicate_row_and_status_typo_fail_closed(self):
        bad = json.loads(json.dumps(MATRIX))
        bad["rows"].append(dict(bad["rows"][0], status="proven"))
        path = os.path.join(self.tmp.name, "dup.json")
        with open(path, "w") as fh:
            json.dump(bad, fh)
        with self.assertRaises(ValueError):
            build_pack(matrix_path=path)
        pack = json.loads(json.dumps(self.pack))
        pack["registry_rows"].append(
            dict(pack["registry_rows"][0], status="proven"))
        for row in pack["registry_rows"]:
            if row["id"] == "D09":
                row["status"] = "violatd"
        pack["required_row_ids"] = []
        plan = {"basis": "registry", "cited_row_ids": [],
                "items": [], "artefact_fields_checked": self._checked()}
        codes = {f["code"] for f in check_plan(pack, plan)["findings"]}
        self.assertIn("duplicate_row", codes)
        self.assertIn("missing_row", codes)

    def test_acknowledgement_tamper_fields_fail(self):
        ack = make_acknowledgement(self.pack, agent="lane 257")
        self.assertTrue(verify_acknowledgement(self.pack, ack)["ok"])
        for field, value in (("heads", {"local_main": "deadbeef"}),
                             ("generation_state", {"codes": 9}),
                             ("pack_generated_at_wat",
                              "2026-01-01T00:00:00+01:00"),
                             ("agent", "")):
            tampered = json.loads(json.dumps(ack))
            tampered[field] = value
            result = verify_acknowledgement(self.pack, tampered)
            self.assertFalse(result["ok"], field)
            self.assertIn("ack_incomplete",
                          {f["code"] for f in result["findings"]}, field)

    def test_registry_hash_recorded_and_exact_conflict_flagged(self):
        registry = {"rows": [
            {"id": "D02", "exact_peter_words": "A real quoted directive.",
             "scope": "slips"},
            {"id": "D09",
             "exact_peter_words": "A different real quoted directive."}]}
        matrix = json.loads(json.dumps(MATRIX))
        matrix["rows"][1]["exact_peter_words"] = (
            "The original real quoted directive.")
        mpath = os.path.join(self.tmp.name, "m2.json")
        rpath = os.path.join(self.tmp.name, "registry.json")
        with open(mpath, "w") as fh:
            json.dump(matrix, fh)
        with open(rpath, "w") as fh:
            json.dump(registry, fh)
        pack = build_pack(matrix_path=mpath, registry_path=rpath,
                          artefact_paths=[self.artefact])
        self.assertEqual(pack["registry"]["path"], rpath)
        self.assertEqual(len(pack["registry"]["sha256"]), 64)
        self.assertEqual([c["row_id"] for c in pack["registry_conflicts"]],
                         ["D09"])
        plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                "items": [],
                "artefact_fields_checked": [
                    {"path": self.artefact,
                     "sha256": pack["artefacts"][0]["sha256"]}]}
        result = check_plan(pack, plan)
        self.assertIn("registry_conflict",
                      {f["code"] for f in result["findings"]})


class Lane270IncidentTest(unittest.TestCase):
    """Residual doctored-pack cases from lane 270. Each must fail by
    name; a coordinator-bound pack and plan must still pass."""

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
            heads={"local_main": "2337c32b"},
            generation_state={"codes": 0},
            recorded_owners=["lane 212"],
            recorded_coordinators=["coordinator lane 278"],
        )
        self.checked = [{"path": self.artefact,
                         "sha256": self.pack["artefacts"][0]["sha256"]}]
        self.plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                     "items": [], "artefact_fields_checked": self.checked}

    def codes(self, result):
        return {f["code"] for f in result["findings"]}

    def test_doctored_proven_rows_refuse(self):
        pack = json.loads(json.dumps(self.pack))
        for row in pack["registry_rows"]:
            row["status"] = "proven"
        pack["required_row_ids"] = []
        plan = dict(self.plan, cited_row_ids=[])
        result = check_plan(pack, plan)
        self.assertFalse(result["ok"])
        self.assertIn("pack_row_mismatch", self.codes(result))
        self.assertIn("missing_row", self.codes(result))

    def test_artefact_bytes_changed_after_pack_refuse_check_and_ack(self):
        ack = make_acknowledgement(self.pack, agent="lane 278")
        with open(self.artefact, "w") as fh:
            fh.write('{"categories": 21, "codes": 9}')
        self.assertIn("artefact_stale",
                      self.codes(check_plan(self.pack, self.plan)))
        self.assertIn("artefact_stale",
                      self.codes(verify_acknowledgement(self.pack, ack)))
        os.remove(self.artefact)
        self.assertIn("artefact_missing",
                      self.codes(check_plan(self.pack, self.plan)))

    def test_doctored_owners_artefacts_and_heads_refuse(self):
        pack = json.loads(json.dumps(self.pack))
        pack["recorded_owners"] = ["x"]
        pack["artefacts"] = []
        pack["heads"] = {"local_main": "deadbeef"}
        plan = {"basis": "registry", "cited_row_ids": ["D09"],
                "deferred_rows": [{"row_id": "D02", "owner": "x",
                                   "reason": "Blocked on the catalogue gate.",
                                   "review_point": "2027-01-05"}],
                "items": [], "artefact_fields_checked": []}
        result = check_plan(
            pack, plan,
            expected_heads={"local_main": "2337c32b"},
            expected_artefact_paths=[self.artefact],
            expected_recorded_owners=["lane 212"],
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        self.assertTrue({"pack_hash_mismatch", "head_mismatch",
                         "artefact_missing", "deferral_incomplete"}
                        <= self.codes(result))

    def test_registry_unknown_never_overwrites_real_matrix_quote(self):
        matrix = json.loads(json.dumps(MATRIX))
        matrix["rows"][0]["exact_peter_words"] = "Real quote one."
        mpath = os.path.join(self.tmp.name, "m.json")
        rpath = os.path.join(self.tmp.name, "r.json")
        with open(mpath, "w") as fh:
            json.dump(matrix, fh)
        with open(rpath, "w") as fh:
            json.dump({"rows": [{"id": "D02",
                                 "exact_peter_words": "unknown verbatim"}]}, fh)
        pack = build_pack(matrix_path=mpath, registry_path=rpath,
                          artefact_paths=[self.artefact])
        row = [r for r in pack["registry_rows"] if r["id"] == "D02"][0]
        self.assertEqual(row["exact_peter_words"], "Real quote one.")
        self.assertEqual([c["row_id"] for c in pack["registry_conflicts"]],
                         ["D02"])

    def test_restriction_synonyms_and_title_field_are_orphans(self):
        for item in (
                {"kind": "task", "registry_id": None,
                 "text": "Keep two legs per league and drop the rest."},
                {"kind": "task", "registry_id": None,
                 "text": "Quota of two per league, skip thin leagues."},
                {"kind": "task", "registry_id": None,
                 "title": "Cap each league at two legs",
                 "text": "Write the census."}):
            plan = dict(self.plan, items=[item])
            self.assertIn("orphan_rule",
                          self.codes(check_plan(self.pack, plan)), item)

    def test_countersign_identity_and_time_are_bound(self):
        deferred = [
            {"row_id": "D02", "owner": "lane 212",
             "reason": "Blocked on the catalogue gate landing.",
             "review_point": "2027-01-05"},
            {"row_id": "D09", "owner": "lane 212",
             "reason": "Waiting on the fence audit dependency proof.",
             "review_point": "2027-01-05"}]
        for countersign in ({"by": "x",
                             "at_wat": "2027-06-01T00:00:00+01:00"},
                            {"by": "coordinator lane 278",
                             "at_wat": "2027-06-01T00:00:00+01:00"}):
            plan = {"basis": "registry", "cited_row_ids": [],
                    "deferred_rows": deferred,
                    "deferral_countersign": countersign,
                    "items": [], "artefact_fields_checked": self.checked}
            result = check_plan(
                self.pack, plan,
                expected_coordinator_identities=["coordinator lane 278"])
            self.assertIn("deferral_countersign_missing",
                          self.codes(result), countersign)

    def test_ack_agent_and_future_time_refuse(self):
        ack = make_acknowledgement(self.pack, agent="x")
        ack["acknowledged_at_wat"] = "2027-06-01T00:00:00+01:00"
        result = verify_acknowledgement(self.pack, ack,
                                        expected_agent="lane 278")
        self.assertIn("ack_incomplete", self.codes(result))

    def test_malformed_shapes_refuse_by_name(self):
        bad = json.loads(json.dumps(MATRIX))
        del bad["rows"][0]["id"]
        path = os.path.join(self.tmp.name, "bad.json")
        with open(path, "w") as fh:
            json.dump(bad, fh)
        with self.assertRaisesRegex(ValueError, "malformed_row"):
            build_pack(matrix_path=path)
        plan = dict(self.plan, deferred_rows=["D02"])
        self.assertIn("malformed_plan",
                      self.codes(check_plan(self.pack, plan)))

    def test_deferral_reason_shape_needs_named_dependency(self):
        for reason in ("waiting", "after", "pending"):
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{"row_id": "D02", "owner": "lane 212",
                                       "reason": reason,
                                       "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": self.checked}
            self.assertIn("deferral_incomplete",
                          self.codes(check_plan(self.pack, plan)), reason)
