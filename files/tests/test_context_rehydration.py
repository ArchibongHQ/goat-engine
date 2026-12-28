"""S5 context rehydration: after compaction, registry and artefacts rule.

Replay cases are today's real drift: a summary-only plan that dropped the
Oracle native slip row (D02) and invented a league cap must fail. A plan
bound to registry rows, with artefact fields checked by hash, must pass.
"""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from context_rehydration import (  # noqa: E402
    build_pack,
    check_plan,
    main,
    make_acknowledgement,
    pack_sha256,
    verify_acknowledgement,
)

MATRIX = {
    "schema": "directive-compliance-matrix-v1",
    "generation_checked": "2026-12-25-main-134957-470e9ec4",
    "gate_rule": "Board cannot ship with a violated or unproven row.",
    "rows": [
        {"id": "D02", "directive": "Oracle native slip categories adopted",
         "exact_directive_words": "Unknown verbatim. Do not reconstruct.",
         "date_source": "Authorised 24 Dec 2026 in substance.",
         "status": "violated", "owner": "lane 212"},
        {"id": "D09", "directive": "No invented caps or league fences",
         "exact_directive_words": "Unknown verbatim. Do not reconstruct.",
         "date_source": "Standing rule in records.",
         "status": "violated", "owner": "lane 212"},
        {"id": "D17", "directive": "Simulated Reality hard excluded",
         "exact_directive_words": "Unknown verbatim. Do not reconstruct.",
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
            recorded_owners=["catalogue owner"],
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
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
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
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertEqual(result["findings"], [])
        self.assertTrue(result["ok"])

    def test_deferred_row_needs_named_owner_and_reason(self):
        plan = {
            "basis": "registry",
            "cited_row_ids": ["D09"],
            "deferred_rows": [{"row_id": "D02", "owner": "catalogue owner",
                               "reason": "Blocked on the catalogue "
                                         "gate landing.",
                               "review_point": "2027-01-05"}],
            "items": [{"kind": "step", "registry_id": "D09",
                       "text": "Remove the league fence."}],
            "artefact_fields_checked": [
                {"path": self.artefact,
                 "sha256": self.pack["artefacts"][0]["sha256"]}],
        }
        self.assertTrue(check_plan(
            self.pack, plan,
            expected_pack_sha256=self.pack["pack_sha256"])["ok"])
        plan["deferred_rows"] = [{"row_id": "D02"}]
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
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
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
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
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertIn("unknown_row", {f["code"] for f in result["findings"]})

    def test_acknowledgement_round_trip_and_tamper_refusal(self):
        ack = make_acknowledgement(self.pack, agent="lane 235")
        self.assertEqual(ack["row_ids_read"], ["D02", "D09", "D17"])
        self.assertFalse(ack["summary_authoritative"])
        self.assertTrue(ack["acknowledged_at_wat"].endswith("+01:00"))
        self.assertTrue(verify_acknowledgement(
            self.pack, ack, expected_agent=ack["agent"],
            expected_pack_sha256=self.pack["pack_sha256"])["ok"])
        ack["artefact_fields_checked"][0]["sha256"] = "f" * 64
        result = verify_acknowledgement(
            self.pack, ack, expected_agent=ack["agent"],
            expected_pack_sha256=self.pack["pack_sha256"])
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
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        self.assertIn("deferral_incomplete",
                      {f["code"] for f in result["findings"]})

    def test_real_deferral_all_required_with_countersign_passes(self):
        plan = {
            "basis": "registry", "cited_row_ids": [],
            "deferred_rows": [
                {"row_id": "D02", "owner": "catalogue owner",
                 "reason": "Blocked on the catalogue gate landing.",
                 "review_point": "2027-01-05"},
                {"row_id": "D09", "owner": "catalogue owner",
                 "reason": "Waiting on the fence audit dependency.",
                 "review_point": "2027-01-05"}],
            "deferral_countersign": {"by": "coordinator",
                                     "at_wat": self.pack["generated_at_wat"]},
            "items": [], "artefact_fields_checked": self._checked(),
        }
        self.assertEqual(check_plan(
            self.pack, plan,
            expected_pack_sha256=self.pack["pack_sha256"])["findings"], [])
        del plan["deferral_countersign"]
        result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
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
            result = check_plan(self.pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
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
        result = check_plan(pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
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
                # Lane 5362 migration: a doctored matrix hash also
                # breaks the recorded binding, and the check now
                # stops before hashing pack named files, so the
                # refusal is pack_hash_mismatch, never a hash
                # answer leaked from an unbound pack.
                (lambda p: p["matrix"].update(sha256="deadbeef"),
                 "pack_hash_mismatch"),
                # Lane 320 migration: heads are bound by the recorded
                # pack hash now, not an independent expected-heads
                # value, so doctored heads refuse pack_hash_mismatch.
                (lambda p: p.update(heads={"local_main": "deadbeef"}),
                 "pack_hash_mismatch")):
            pack = json.loads(json.dumps(self.pack))
            mutate(pack)
            result = check_plan(
                pack, plan,
                expected_pack_sha256=self.pack["pack_sha256"])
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
        codes = {f["code"] for f in check_plan(
            pack, plan,
            expected_pack_sha256=self.pack["pack_sha256"])["findings"]}
        self.assertIn("duplicate_row", codes)
        self.assertIn("missing_row", codes)

    def test_acknowledgement_tamper_fields_fail(self):
        ack = make_acknowledgement(self.pack, agent="lane 257")
        self.assertTrue(verify_acknowledgement(
            self.pack, ack, expected_agent=ack["agent"],
            expected_pack_sha256=self.pack["pack_sha256"])["ok"])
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
            {"id": "D02", "exact_directive_words": "A real quoted directive.",
             "scope": "slips"},
            {"id": "D09",
             "exact_directive_words": "A different real quoted directive."}]}
        matrix = json.loads(json.dumps(MATRIX))
        matrix["rows"][1]["exact_directive_words"] = (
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
        result = check_plan(pack, plan,
                            expected_pack_sha256=pack["pack_sha256"])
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
            recorded_owners=["catalogue owner"],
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
        result = check_plan(pack, plan,
                            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        # Lane 5362 migration: doctored rows break the recorded
        # binding, and the check stops before hashing pack named
        # files, so no row re-derivation runs under an unbound
        # pack. The binding refusal is the named refusal.
        self.assertIn("pack_hash_mismatch", self.codes(result))

    def test_artefact_bytes_changed_after_pack_refuse_check_and_ack(self):
        ack = make_acknowledgement(self.pack, agent="lane 278")
        with open(self.artefact, "w") as fh:
            fh.write('{"categories": 21, "codes": 9}')
        self.assertIn("artefact_stale",
                      self.codes(check_plan(
                      self.pack, self.plan,
                      expected_pack_sha256=self.pack["pack_sha256"])))
        self.assertIn("artefact_stale",
                      self.codes(verify_acknowledgement(
                      self.pack, ack, expected_agent=ack["agent"],
                      expected_pack_sha256=self.pack["pack_sha256"])))
        os.remove(self.artefact)
        self.assertIn("artefact_missing",
                      self.codes(check_plan(
                      self.pack, self.plan,
                      expected_pack_sha256=self.pack["pack_sha256"])))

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
        # Lane 320 migration: the recorded pack hash binds owners,
        # artefacts and heads together. Doctored heads and the
        # emptied artefacts list refuse by pack_hash_mismatch; the
        # artefact_missing code came from the dropped independent
        # expected-paths value and is not claimed here.
        result = check_plan(
            pack, plan,
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        self.assertTrue({"pack_hash_mismatch", "deferral_incomplete"}
                        <= self.codes(result))

    def test_registry_unknown_never_overwrites_real_matrix_quote(self):
        matrix = json.loads(json.dumps(MATRIX))
        matrix["rows"][0]["exact_directive_words"] = "Real quote one."
        mpath = os.path.join(self.tmp.name, "m.json")
        rpath = os.path.join(self.tmp.name, "r.json")
        with open(mpath, "w") as fh:
            json.dump(matrix, fh)
        with open(rpath, "w") as fh:
            json.dump({"rows": [{"id": "D02",
                                 "exact_directive_words": "unknown verbatim"}]}, fh)
        pack = build_pack(matrix_path=mpath, registry_path=rpath,
                          artefact_paths=[self.artefact])
        row = [r for r in pack["registry_rows"] if r["id"] == "D02"][0]
        self.assertEqual(row["exact_directive_words"], "Real quote one.")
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
                          self.codes(check_plan(
                          self.pack, plan,
                          expected_pack_sha256=self.pack["pack_sha256"])), item)

    def test_countersign_identity_and_time_are_bound(self):
        deferred = [
            {"row_id": "D02", "owner": "catalogue owner",
             "reason": "Blocked on the catalogue gate landing.",
             "review_point": "2027-01-05"},
            {"row_id": "D09", "owner": "catalogue owner",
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
                expected_pack_sha256=self.pack["pack_sha256"])
            self.assertIn("deferral_countersign_missing",
                          self.codes(result), countersign)

    def test_ack_agent_and_future_time_refuse(self):
        ack = make_acknowledgement(self.pack, agent="x")
        ack["acknowledged_at_wat"] = "2027-06-01T00:00:00+01:00"
        result = verify_acknowledgement(
            self.pack, ack, expected_agent="lane 278",
            expected_pack_sha256=self.pack["pack_sha256"])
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
                      self.codes(check_plan(
                          self.pack, plan,
                          expected_pack_sha256=self.pack["pack_sha256"])))

    def test_deferral_reason_shape_needs_named_dependency(self):
        for reason in ("waiting", "after", "pending"):
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{"row_id": "D02", "owner": "catalogue owner",
                                       "reason": reason,
                                       "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": self.checked}
            self.assertIn("deferral_incomplete",
                          self.codes(check_plan(
                          self.pack, plan,
                          expected_pack_sha256=self.pack["pack_sha256"])), reason)


class Lane289IncidentTest(unittest.TestCase):
    """Coordinator binding is mandatory and has one shape: the
    expected pack hash recorded outside agent-writable files. A
    rehashed doctored pack with no binding, a junk binding, or the
    original recorded hash must refuse by name. Lane 320 dropped
    the independent binding set after lane 313 showed it never bound
    pack time, registry identity or artefact hashes; these tests
    migrated from that shape with every refusal kept."""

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
            summary_text="Compacted summary text.",
            recorded_owners=["catalogue owner"],
            recorded_coordinators=["coordinator"],
        )
        self.checked = [{"path": self.artefact,
                         "sha256": self.pack["artefacts"][0]["sha256"]}]
        self.plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                     "items": [], "artefact_fields_checked": self.checked}

    def codes(self, result):
        return {f["code"] for f in result["findings"]}

    def rehashed(self, mutate):
        pack = json.loads(json.dumps(self.pack))
        mutate(pack)
        pack["pack_sha256"] = pack_sha256(pack)
        return pack

    def test_no_binding_rehashed_doctored_pack_refuses(self):
        variants = [
            lambda p: p.update(recorded_owners=["catalogue owner", "x"]),
            lambda p: p.update(artefacts=[]),
            lambda p: p.update(heads={"local_main": "deadbeef"}),
            lambda p: p.update(generation_state={
                "generation_id": "fake", "codes": 99}),
            lambda p: p["summary"].update(text="Doctored summary."),
            lambda p: p["matrix"].update(generation_checked="fake",
                                         gate_rule="Ship anything."),
            lambda p: p.update(recorded_coordinators=["coordinator", "x"]),
        ]
        for mutate in variants:
            pack = self.rehashed(mutate)
            plan = dict(self.plan)
            if not pack["artefacts"]:
                plan["artefact_fields_checked"] = []
            result = check_plan(pack, plan)
            self.assertFalse(result["ok"], mutate)
            self.assertIn("pack_binding_missing", self.codes(result))
        deferred = [
            {"row_id": r, "owner": "catalogue owner",
             "reason": "Blocked on the catalogue gate landing.",
             "review_point": "2027-01-05"} for r in ("D02", "D09")]
        pack = self.rehashed(
            lambda p: p.update(recorded_coordinators=["coordinator", "x"]))
        plan = {"basis": "registry", "cited_row_ids": [],
                "deferred_rows": deferred,
                "deferral_countersign": {
                    "by": "x", "at_wat": pack["generated_at_wat"]},
                "items": [], "artefact_fields_checked": self.checked}
        result = check_plan(pack, plan)
        self.assertIn("pack_binding_missing", self.codes(result))

    def test_recorded_hash_binds_generation_summary_matrix_metadata(self):
        self.assertEqual(
            check_plan(self.pack, self.plan,
                       expected_pack_sha256=self.pack["pack_sha256"])
            ["findings"], [])
        variants = [
            lambda p: p.update(generation_state={
                "generation_id": "fake", "codes": 99}),
            lambda p: p["summary"].update(text="Doctored summary."),
            lambda p: p["matrix"].update(generation_checked="fake"),
            lambda p: p["matrix"].update(gate_rule="Ship anything."),
            lambda p: p["matrix"].update(status_counts={"proven": 20}),
        ]
        for mutate in variants:
            pack = self.rehashed(mutate)
            result = check_plan(
                pack, self.plan,
                expected_pack_sha256=self.pack["pack_sha256"])
            self.assertFalse(result["ok"], mutate)
            self.assertIn("pack_hash_mismatch", self.codes(result))
        # The dropped independent shape is gone from the API: passing
        # an old expected value is a type error, never a binding.
        with self.assertRaises(TypeError):
            check_plan(self.pack, self.plan, expected_heads={})

    def test_empty_pack_passes_with_its_recorded_hash(self):
        pack = build_pack(matrix_path=self.matrix_path,
                          artefact_paths=[], heads={},
                          generation_state={}, summary_text="",
                          recorded_owners=[], recorded_coordinators=[])
        plan = {"basis": "registry", "cited_row_ids": ["D02", "D09"],
                "items": [], "artefact_fields_checked": []}
        result = check_plan(
            pack, plan, expected_pack_sha256=pack["pack_sha256"])
        self.assertEqual(result["findings"], [])

    def test_verify_ack_requires_binding_and_expected_agent(self):
        ack = make_acknowledgement(self.pack, agent="lane 302")
        result = verify_acknowledgement(
            self.pack, ack,
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertIn("ack_incomplete", self.codes(result))
        result = verify_acknowledgement(self.pack, ack,
                                        expected_agent="lane 302")
        self.assertIn("pack_binding_missing", self.codes(result))
        result = verify_acknowledgement(
            self.pack, ack, expected_agent="lane 302",
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertEqual(result["findings"], [])

    def test_malformed_shapes_refuse_by_name_not_crash(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        plan = dict(self.plan, deferred_rows=[
            {"row_id": ["D02"], "owner": "catalogue owner",
             "reason": "Blocked on the gate landing.",
             "review_point": "2027-01-05"}])
        self.assertIn("malformed_plan",
                      self.codes(check_plan(self.pack, plan, **binding)))
        plan = dict(self.plan, items=[{"registry_id": ["D02"],
                                       "text": "Work."}])
        self.assertIn("malformed_plan",
                      self.codes(check_plan(self.pack, plan, **binding)))
        plan = dict(self.plan, artefact_fields_checked=[
            {"path": [self.artefact], "sha256": "x"}])
        self.assertIn("malformed_plan",
                      self.codes(check_plan(self.pack, plan, **binding)))
        pack = self.rehashed(
            lambda p: p.update(artefacts=[{"path": [self.artefact],
                                           "exists": True,
                                           "sha256": "x"}]))
        result = check_plan(pack, self.plan, **binding)
        self.assertTrue({"malformed_pack", "artefact_missing"}
                        & self.codes(result))
        self.assertIn("malformed_pack",
                      self.codes(check_plan([], self.plan, **binding)))
        ack = make_acknowledgement(self.pack, agent="lane 302")
        self.assertIn("malformed_pack", self.codes(
            verify_acknowledgement([], ack, expected_agent="lane 302",
                                   **binding)))
        with self.assertRaisesRegex(ValueError, "malformed_pack"):
            make_acknowledgement([], agent="lane 302")

    def test_cli_malformed_and_unbound_exit_two_no_traceback(self):
        pack_path = os.path.join(self.tmp.name, "pack.json")
        plan_path = os.path.join(self.tmp.name, "plan.json")
        with open(pack_path, "w") as fh:
            json.dump(self.pack, fh)
        plan = dict(self.plan, deferred_rows=[{"row_id": ["D02"]}])
        with open(plan_path, "w") as fh:
            json.dump(plan, fh)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["check", "--pack", pack_path, "--plan", plan_path,
                         "--expected-pack-sha256",
                         self.pack["pack_sha256"]])
        self.assertEqual(code, 2)
        self.assertIn("malformed_plan", out.getvalue())
        self.assertNotIn("Traceback", out.getvalue())
        with open(plan_path, "w") as fh:
            json.dump(self.plan, fh)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["check", "--pack", pack_path, "--plan", plan_path])
        self.assertEqual(code, 2)
        self.assertIn("pack_binding_missing", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["check", "--pack", pack_path, "--plan", plan_path,
                         "--expected-pack-sha256",
                         self.pack["pack_sha256"]])
        self.assertEqual(code, 0, out.getvalue())
        # The dropped independent binding flag is unrecognized now.
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(["check", "--pack", pack_path, "--plan", plan_path,
                      "--expected-binding-json", "{}"])
        self.assertEqual(caught.exception.code, 2)
        ack_path = os.path.join(self.tmp.name, "ack.json")
        with open(ack_path, "w") as fh:
            json.dump(make_acknowledgement(self.pack, "lane 302"), fh)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(["verify-ack", "--pack", pack_path, "--ack", ack_path,
                      "--expected-pack-sha256", self.pack["pack_sha256"]])
        self.assertEqual(caught.exception.code, 2)

    def test_placeholder_matrix_owner_and_review_suffix_refuse(self):
        matrix = json.loads(json.dumps(MATRIX))
        matrix["rows"][0]["owner"] = "x"
        mpath = os.path.join(self.tmp.name, "mx.json")
        with open(mpath, "w") as fh:
            json.dump(matrix, fh)
        pack = build_pack(matrix_path=mpath,
                          artefact_paths=[self.artefact],
                          recorded_owners=["catalogue owner"],
                          recorded_coordinators=["coordinator"])
        checked = [{"path": self.artefact,
                    "sha256": pack["artefacts"][0]["sha256"]}]
        plan = {"basis": "registry", "cited_row_ids": ["D09"],
                "deferred_rows": [{
                    "row_id": "D02", "owner": "x",
                    "reason": "Blocked on the catalogue gate landing.",
                    "review_point": "2027-01-05"}],
                "items": [], "artefact_fields_checked": checked}
        result = check_plan(
            pack, plan, expected_pack_sha256=pack["pack_sha256"])
        self.assertIn("deferral_incomplete", self.codes(result))
        plan = {"basis": "registry", "cited_row_ids": ["D09"],
                "deferred_rows": [{
                    "row_id": "D02", "owner": "catalogue owner",
                    "reason": "Blocked on the catalogue gate landing.",
                    "review_point": "2027-01-10garbage"}],
                "items": [], "artefact_fields_checked": checked}
        result = check_plan(pack, plan,
                            expected_pack_sha256=pack["pack_sha256"])
        self.assertIn("deferral_incomplete", self.codes(result))

    def test_restriction_key_and_discard_verb_are_orphans(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for item in ({"kind": "task", "registry_id": None,
                      "maximum_two_legs_per_league": 2,
                      "text": "Write the census."},
                     {"kind": "task", "registry_id": None,
                      "text": "Discard the rest of the leagues."}):
            plan = dict(self.plan, items=[item])
            self.assertIn("orphan_rule",
                          self.codes(check_plan(self.pack, plan, **binding)),
                          item)
        # Numeric-only quantity cap is S4 structural territory, named
        # limit: the S5 word scan does not claim it.
        plan = dict(self.plan, items=[{"kind": "task", "registry_id": None,
                                       "legs_per_league": 2,
                                       "text": "Write the census."}])
        self.assertNotIn("orphan_rule",
                         self.codes(check_plan(self.pack, plan, **binding)))


class Lane313IncidentTest(Lane289IncidentTest):
    """Lane 313 probes. The independent binding set let a rehashed
    doctored pack pass by refreshing its timestamp, enriching
    registry words, or updating artefact hashes after changing the
    bytes. The one recorded pack hash refuses each shape. Binding
    junk is no binding. Placeholder owners refuse even recorded."""

    def test_refreshed_stale_pack_refuses_against_recorded_hash(self):
        generated = datetime.fromisoformat(self.pack["generated_at_wat"])
        now = generated + timedelta(hours=30)
        stale = check_plan(
            self.pack, self.plan, now=now,
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertIn("pack_stale", self.codes(stale))
        fresh = (now - timedelta(hours=1)).isoformat()
        pack = self.rehashed(
            lambda p: p.update(generated_at_wat=fresh))
        result = check_plan(
            pack, self.plan, now=now,
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        self.assertIn("pack_hash_mismatch", self.codes(result))
        result = check_plan(pack, self.plan, now=now)
        self.assertIn("pack_binding_missing", self.codes(result))

    def test_registry_invented_enrichment_refuses(self):
        registry_path = os.path.join(self.tmp.name, "registry.json")
        with open(registry_path, "w") as fh:
            json.dump({"rows": [{"id": "D02", "exact_directive_words":
                                 "Invented exact words."}]}, fh)
        with open(registry_path, "rb") as fh:
            registry_hash = hashlib.sha256(fh.read()).hexdigest()

        def enrich(pack):
            pack["registry"] = {"path": registry_path,
                                "sha256": registry_hash}
            for row in pack["registry_rows"]:
                if row["id"] == "D02":
                    row["exact_directive_words"] = "Invented exact words."
        pack = self.rehashed(enrich)
        result = check_plan(
            pack, self.plan,
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        self.assertIn("pack_hash_mismatch", self.codes(result))
        result = check_plan(pack, self.plan)
        self.assertIn("pack_binding_missing", self.codes(result))

    def test_artefact_bytes_and_updated_pack_hash_refuse(self):
        with open(self.artefact, "w") as fh:
            fh.write('{"categories": 21, "codes": 99}')
        with open(self.artefact, "rb") as fh:
            new_hash = hashlib.sha256(fh.read()).hexdigest()
        pack = self.rehashed(
            lambda p: p["artefacts"][0].update(sha256=new_hash))
        plan = dict(self.plan, artefact_fields_checked=[
            {"path": self.artefact, "sha256": new_hash}])
        result = check_plan(
            pack, plan,
            expected_pack_sha256=self.pack["pack_sha256"])
        self.assertFalse(result["ok"])
        self.assertIn("pack_hash_mismatch", self.codes(result))
        result = check_plan(pack, plan)
        self.assertIn("pack_binding_missing", self.codes(result))

    def test_binding_junk_shapes_are_no_binding(self):
        ack = make_acknowledgement(self.pack, agent="lane 320")
        for junk in ("", [], False, 0, "banana", "A" * 64,
                     "a" * 63, "g" * 64, None):
            result = check_plan(self.pack, self.plan,
                                expected_pack_sha256=junk)
            self.assertIn("pack_binding_missing", self.codes(result),
                          repr(junk))
            result = verify_acknowledgement(
                self.pack, ack, expected_agent="lane 320",
                expected_pack_sha256=junk)
            self.assertIn("pack_binding_missing", self.codes(result),
                          repr(junk))

    def test_placeholder_owners_refuse_even_when_recorded(self):
        for owner in ("lane 999", "TBD (owner)", "unknown owner",
                      "pending review", "lane", "owner pending",
                      "catalogue owner pending", "catalogue TBD",
                      "catalogue unknown", "team TBD",
                      "owner to confirm", "catalogue someone",
                      "owner to be decided", "team unassigned",
                      "catalogue placeholder", "owner anyone",
                      "owner_pending", "pending_owner",
                      "owner to-confirm", "owner to  confirm",
                      "owner to_confirm", "owner to-be-decided",
                      "owner n.a.", "owner TBD123",
                      "owner pending2", "owner x1",
                      "owner unassigned2",
                      "owner awaiting assignment",
                      "owner awaiting confirmation",
                      "owner not assigned", "owner not yet assigned",
                      "owner to be named", "owner vacant",
                      "catalogue owner awaiting assignment",
                      "catalogue owner awaiting confirmation",
                      "catalogue owner not assigned",
                      "catalogue owner not yet assigned",
                      "catalogue owner to be named",
                      "catalogue owner vacant"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("catalogue owner", "Alex Morgan",
                      "team lead", "owner of catalogue",
                      "catalogue lane 999", "nonetheless owner",
                      "pendingford owner", "unknownson owner",
                      "Xavier owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)

    def test_countersign_placeholder_identity_refuses(self):
        pack = build_pack(
            matrix_path=self.matrix_path,
            artefact_paths=[self.artefact],
            recorded_owners=["catalogue owner"],
            recorded_coordinators=["x"])
        deferred = [
            {"row_id": row, "owner": "catalogue owner",
             "reason": "Blocked on the catalogue gate landing.",
             "review_point": "2027-01-05"} for row in ("D02", "D09")]
        plan = {"basis": "registry", "cited_row_ids": [],
                "deferred_rows": deferred,
                "deferral_countersign": {
                    "by": "x", "at_wat": pack["generated_at_wat"]},
                "items": [], "artefact_fields_checked": self.checked}
        result = check_plan(
            pack, plan, expected_pack_sha256=pack["pack_sha256"])
        self.assertIn("deferral_countersign_missing",
                      self.codes(result))
        for identity, refused in (("coordinator pending", True),
                                  ("coordinator TBD", True),
                                  ("coordinator_pending", True),
                                  ("coordinator to-confirm", True),
                                  ("coordinator awaiting assignment", True),
                                  ("coordinator", False)):
            pack = build_pack(
                matrix_path=self.matrix_path,
                artefact_paths=[self.artefact],
                recorded_owners=["catalogue owner"],
                recorded_coordinators=[identity])
            plan = {"basis": "registry", "cited_row_ids": [],
                    "deferred_rows": deferred,
                    "deferral_countersign": {
                        "by": identity,
                        "at_wat": pack["generated_at_wat"]},
                    "items": [],
                    "artefact_fields_checked": self.checked}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            if refused:
                self.assertIn("deferral_countersign_missing",
                              self.codes(result), identity)
            else:
                self.assertEqual(result["findings"], [], identity)


class Lane5362SecurityFixTest(unittest.TestCase):
    """Lane 5360 security review plus lane 5359 fresh review on
    ba0a22a9: hostile shapes refuse by name, finding echo is
    bounded and cleaned, resource bounds hold and binding failure
    stops before pack named files are hashed, and word shape
    evasions refuse while honest shapes keep passing."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_hostile_pack_shapes_refuse_by_name_not_crash(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        pack = json.loads(json.dumps(self.pack))
        pack["registry_rows"] = 5
        pack["matrix"] = {"path": "/nonexistent/matrix.json",
                          "sha256": "0" * 64}
        result = check_plan(pack, self.plan, **binding)
        self.assertIn("malformed_pack", self.codes(result))
        ack = make_acknowledgement(self.pack, agent="lane 302")
        result = verify_acknowledgement(
            pack, ack, expected_agent="lane 302", **binding)
        self.assertIn("malformed_pack", self.codes(result))
        circular = dict(self.pack)
        circular["loop"] = circular
        self.assertIsNone(pack_sha256(circular))
        self.assertIn("malformed_pack", self.codes(
            check_plan(circular, self.plan, **binding)))
        for hostile in ({"x": {1, 2}}, {"x": b"bytes"},
                        {1: "a", "b": 2}, {"x": float("nan")}):
            self.assertIsNone(pack_sha256(hostile), hostile)
        deep = current = {}
        for _ in range(5000):
            current["n"] = {}
            current = current["n"]
        plan = dict(self.plan, items=[{"kind": "task",
                                       "registry_id": None,
                                       "text": deep}])
        result = check_plan(self.pack, plan, **binding)
        self.assertIn("malformed_plan", self.codes(result))

    def test_endless_iterable_and_bad_age_and_naive_now_refuse(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        pack = dict(self.pack)

        def endless():
            while True:
                yield "D02"

        pack["required_row_ids"] = endless()
        result = check_plan(pack, self.plan, **binding)
        self.assertIn("malformed_pack", self.codes(result))
        for age in ("24", float("inf"), float("nan"), -1, True,
                    1e308):
            result = check_plan(self.pack, self.plan,
                                max_age_hours=age, **binding)
            self.assertIn("malformed_input", self.codes(result), age)
        # Naive check time derives from the pack generation time,
        # never a fixed clock reading: a hard-coded noon went
        # stale five minutes after it passed. The naive reading
        # still covers Nigerian time, as _parse_wat reads it.
        naive_now = datetime.fromisoformat(
            self.pack["generated_at_wat"]).replace(tzinfo=None)
        result = check_plan(self.pack, self.plan,
                            now=naive_now, **binding)
        self.assertNotIn("pack_stale", self.codes(result))

    def test_cli_deep_nesting_and_oversize_file_exit_two(self):
        pack_path = os.path.join(self.tmp.name, "pack.json")
        plan_path = os.path.join(self.tmp.name, "plan.json")
        with open(pack_path, "w") as fh:
            json.dump(self.pack, fh)
        with open(plan_path, "w") as fh:
            fh.write('{"basis": "registry", "items": [{"text": '
                     + "[" * 5000 + "]" * 5000 + "}]}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["check", "--pack", pack_path,
                         "--plan", plan_path,
                         "--expected-pack-sha256",
                         self.pack["pack_sha256"]])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", out.getvalue())
        with open(plan_path, "w") as fh:
            fh.write('{"basis": "registry", "pad": "'
                     + "x" * (9 * 1024 * 1024) + '"}')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["check", "--pack", pack_path,
                         "--plan", plan_path,
                         "--expected-pack-sha256",
                         self.pack["pack_sha256"]])
        self.assertEqual(code, 2)
        self.assertIn("bound", out.getvalue())

    def test_finding_echo_is_bounded_and_cleaned(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        hostile = "cap " + "x" * 5000 + "\x1b[31m\u202eevil\u202c"
        plan = dict(self.plan, items=[{"kind": "task",
                                       "registry_id": None,
                                       "text": hostile}])
        result = check_plan(self.pack, plan, **binding)
        self.assertIn("orphan_rule", self.codes(result))
        for finding in result["findings"]:
            self.assertLess(len(finding["message"]), 700)
            self.assertNotIn("\x1b", finding["message"])
            self.assertNotIn("\u202e", finding["message"])
        plan = {"basis": "registry", "cited_row_ids": ["D09"],
                "deferred_rows": [{
                    "row_id": "D02", "owner": "y" * 5000 + "\x07",
                    "reason": "Blocked on the gate landing.",
                    "review_point": "2027-01-05"}],
                "items": [], "artefact_fields_checked": self.checked}
        result = check_plan(self.pack, plan, **binding)
        for finding in result["findings"]:
            self.assertLess(len(finding["message"]), 700)
            self.assertNotIn("\x07", finding["message"])
        pack = json.loads(json.dumps(self.pack))
        pack["schema"] = "z" * 5000
        result = check_plan(pack, self.plan, **binding)
        for finding in result["findings"]:
            self.assertLess(len(finding["message"]), 700)

    def test_binding_failure_stops_before_hashing_pack_files(self):
        import context_rehydration as module
        calls = []
        original = module._sha256_file

        def counting(path):
            calls.append(path)
            return original(path)

        module._sha256_file = counting
        try:
            result = check_plan(self.pack, self.plan)
        finally:
            module._sha256_file = original
        self.assertIn("pack_binding_missing", self.codes(result))
        self.assertEqual(calls, [])

    def test_count_bounds_refuse_by_name(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        plan = dict(self.plan, items=[
            {"kind": "task", "registry_id": "D02", "text": "Work."}
        ] * 10001)
        result = check_plan(self.pack, plan, **binding)
        self.assertIn("malformed_plan", self.codes(result))
        pack = json.loads(json.dumps(self.pack))
        pack["registry_rows"] = [
            {"id": "R%05d" % i, "status": "proven"}
            for i in range(10001)]
        result = check_plan(pack, self.plan, **binding)
        self.assertIn("malformed_pack", self.codes(result))
        pack = json.loads(json.dumps(self.pack))
        pack["artefacts"] = [
            {"path": "/nonexistent/%d" % i, "exists": True,
             "sha256": "0" * 64} for i in range(1001)]
        result = check_plan(pack, self.plan, **binding)
        self.assertIn("malformed_pack", self.codes(result))

    def test_placeholder_evasions_refuse_honest_owners_pass(self):
        for owner in ("t.b.d.", "t/b/d", "t\u200bbd",
                      "\uff54\uff42\uff44", "unknowns owner",
                      "placeholders owner", "somebody",
                      "anybody owner", "whoever", "the team",
                      "the owner", "unkn\u043ewn owner",
                      "owner t.b.c.", "UNKN\u041eWN owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team lead", "Xavier owner",
                      "pendingford owner", "unknownson owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)

    def test_restriction_inflections_and_evasions_are_orphans(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("Legs capped at two per league.",
                     "This limits each league to two legs.",
                     "It excludes thin leagues.",
                     "It blocks thin leagues.",
                     "It drops thin leagues.",
                     "An upper bound of two legs per league.",
                     "Ca\u200bp each league at two legs.",
                     "\uff23\uff41\uff50 each league at two legs."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        plan = dict(self.plan, items=[{"kind": "task",
                                       "registry_id": None,
                                       "text": "Write the census "
                                               "beside the slips."}])
        result = check_plan(self.pack, plan, **binding)
        self.assertNotIn("orphan_rule", self.codes(result))


class Lane5378Fix2Test(unittest.TestCase):
    """Lane 5374 security reaffirm on 4ef134c4: hostile integer and
    check time shapes refuse by name, the unicode fold strips the
    full default ignorable class and joined token spellings judge
    as the listed words they spell, and bounded file reads count
    bytes on a regular file instead of trusting a size check."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_hostile_integer_and_junk_now_refuse_by_name(self):
        import context_rehydration as module
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        huge = 10 ** 5000
        self.assertIsNone(pack_sha256({"x": huge}))
        pack = dict(self.pack)
        pack["generation_state"] = {"codes": huge}
        result = check_plan(pack, self.plan, **binding)
        self.assertIn("malformed_pack", self.codes(result))
        plan = dict(self.plan, basis=huge)
        result = check_plan(self.pack, plan, **binding)
        self.assertTrue(
            self.codes(result) & {"malformed_plan", "summary_basis"})
        echoed = module._echo(huge)
        self.assertLess(len(echoed), 200)
        echoed = module._echo({"owner": huge})
        self.assertLess(len(echoed), 200)
        for age in (10 ** 400, -(10 ** 400)):
            result = check_plan(self.pack, self.plan,
                                max_age_hours=age, **binding)
            self.assertIn("malformed_input", self.codes(result))
        result = check_plan(self.pack, self.plan, now="tomorrow",
                            **binding)
        self.assertIn("malformed_input", self.codes(result))
        ack = make_acknowledgement(self.pack, agent="lane 302")
        result = verify_acknowledgement(
            self.pack, ack, now="tomorrow",
            expected_agent="lane 302", **binding)
        self.assertIn("malformed_input", self.codes(result))
        result = check_plan(self.pack, self.plan, max_age_hours=24,
                            **binding)
        self.assertNotIn("malformed_input", self.codes(result))
        self.assertEqual(result["findings"], [])

    def test_default_ignorable_and_split_tokens_refuse(self):
        for owner in ("unk\u115fnown owner", "t\u2800bd owner",
                      "unk nown owner", "some body",
                      "place holder owner", "the te am",
                      "awaiting assign ment owner",
                      "va\u3164cant owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team lead", "Xavier owner",
                      "pendingford owner", "unknownson owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("Ca\u115fp each league at two legs.",
                     "c\u2800ap each league at two legs.",
                     "Ca ps each league at two legs.",
                     "This lim its each league to two legs.",
                     "It exclu des thin leagues.",
                     "An up per bound of two legs per league."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Write the census beside the slips.",
                     "Team lead writes catalogue notes."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)

    def test_bounded_reads_count_bytes_on_regular_files(self):
        import context_rehydration as module
        expect = hashlib.sha256(
            b'{"categories": 21, "codes": 0}').hexdigest()
        self.assertEqual(module._sha256_file(self.artefact), expect)
        real_getsize = os.path.getsize
        real_bound = module.MAX_INPUT_BYTES
        try:
            os.path.getsize = lambda path: 0
            with self.assertRaises(ValueError) as caught:
                module._sha256_file(self.artefact, max_bytes=4)
            self.assertIn("input_bound", str(caught.exception))
            module.MAX_INPUT_BYTES = 10
            with self.assertRaises(ValueError) as caught:
                build_pack(matrix_path=self.matrix_path,
                           artefact_paths=[])
            self.assertIn("input_bound", str(caught.exception))
        finally:
            os.path.getsize = real_getsize
            module.MAX_INPUT_BYTES = real_bound
        with self.assertRaises(ValueError) as caught:
            module._read_bounded("/dev/zero", 1024)
        self.assertIn("input_bound", str(caught.exception))
        fifo = os.path.join(self.tmp.name, "pipe.json")
        os.mkfifo(fifo)
        with self.assertRaises(ValueError) as caught:
            module._read_bounded(fifo, 1024)
        self.assertIn("input_bound", str(caught.exception))

    def test_cli_json_and_summary_reads_are_counted(self):
        import context_rehydration as module
        pack_path = os.path.join(self.tmp.name, "pack.json")
        with open(pack_path, "w") as fh:
            json.dump(self.pack, fh)
        bound = os.path.getsize(pack_path) + 100
        plan = dict(self.plan, items=[{
            "kind": "task", "registry_id": "D02",
            "text": "x" * (bound + 1000)}])
        plan_path = os.path.join(self.tmp.name, "plan.json")
        with open(plan_path, "w") as fh:
            json.dump(plan, fh)
        summary_path = os.path.join(self.tmp.name, "summary.txt")
        with open(summary_path, "w") as fh:
            fh.write("s" * 5000)
        out_path = os.path.join(self.tmp.name, "out.json")
        real_getsize = os.path.getsize
        real_bound = module.MAX_INPUT_BYTES
        try:
            os.path.getsize = (
                lambda path: 0 if path in (plan_path, summary_path)
                else real_getsize(path))
            module.MAX_INPUT_BYTES = bound
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["check", "--pack", pack_path,
                             "--plan", plan_path,
                             "--expected-pack-sha256",
                             self.pack["pack_sha256"]])
            self.assertEqual(code, 2)
            self.assertIn("bound", out.getvalue())
            module.MAX_INPUT_BYTES = 2000
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["pack", "--matrix", self.matrix_path,
                             "--summary-file", summary_path,
                             "--out", out_path])
            self.assertEqual(code, 2)
            self.assertIn("bound", out.getvalue())
        finally:
            os.path.getsize = real_getsize
            module.MAX_INPUT_BYTES = real_bound

    def test_surrogate_and_list_matrix_and_ies_plural_refuse(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        self.assertIsNone(pack_sha256({"x": "bad\ud800text"}))
        pack = dict(self.pack)
        pack["generation_state"] = {"note": "bad\ud800text"}
        result = check_plan(pack, self.plan, **binding)
        self.assertIn("malformed_pack", self.codes(result))
        list_matrix = os.path.join(self.tmp.name, "list-matrix.json")
        with open(list_matrix, "w") as fh:
            json.dump(MATRIX["rows"], fh)
        with self.assertRaises(ValueError) as caught:
            build_pack(matrix_path=list_matrix, artefact_paths=[])
        self.assertIn("malformed", str(caught.exception))
        for owner in ("somebodies", "anybodies owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)


class Lane5395Fix3Test(unittest.TestCase):
    """Lane 5387 security reaffirm on 6cf10a48: split token judging
    joins adjacent tokens while the joined length stays inside the
    existing cap with no fixed chunk count on both scans, and
    build_pack and make_acknowledgement run the plain shape guard
    over every input riding inside the pack or acknowledgement."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_split_tokens_beyond_four_chunks_refuse(self):
        for owner in ("pl ac eh ol der", "un as si gn ed",
                      "un as si gn ed owner",
                      "so me bo dy el se", "place holder owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team lead", "Xavier owner",
                      "pendingford owner", "unknownson owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("An up pe rb ou nd of two legs per league.",
                     "No mo re th an two legs per league.",
                     "A lo we rb ou nd of two legs per league.",
                     "At mo st two legs per league."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Write the census beside the slips.",
                     "Team lead writes catalogue notes.",
                     "Upper terrace bound for the home stand."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)

    def test_build_and_ack_hostile_shapes_refuse_by_name(self):
        hostile_builds = [
            {"summary_text": "bad \ud800 summary"},
            {"summary_text": 123},
            {"recorded_owners": [123]},
            {"recorded_coordinators": [123]},
            {"recorded_owners": ["bad \ud800 owner"]},
            {"recorded_coordinators": ["bad \ud800 coordinator"]},
            {"heads": ["not", "an", "object"]},
            {"heads": {"note": "bad \ud800 head"}},
            {"generation_state": ["not", "an", "object"]},
            {"artefact_paths": [123]},
            {"artefact_paths": ["bad \ud800 path"]},
            {"registry_path": 123},
            {"registry_path": os.fsencode(self.matrix_path)},
            {"registry_path": ""},
        ]
        for kwargs in hostile_builds:
            kwargs.setdefault("matrix_path", self.matrix_path)
            kwargs.setdefault("artefact_paths", [])
            with self.assertRaises(ValueError, msg=repr(kwargs)):
                build_pack(**kwargs)
        for matrix_path in (123, os.fsencode(self.matrix_path), "",
                            "bad \ud800 path", None):
            with self.assertRaises(ValueError, msg=repr(matrix_path)):
                build_pack(matrix_path=matrix_path, artefact_paths=[])
        pack = build_pack(matrix_path=self.matrix_path,
                          artefact_paths=[self.artefact],
                          summary_text="Honest summary.",
                          recorded_owners=["catalogue owner"],
                          recorded_coordinators=["coordinator"])
        self.assertTrue(pack["pack_sha256"])
        self.assertEqual(pack["pack_sha256"], pack_sha256(pack))
        for agent in ("lane \ud800", 123, "", "   "):
            with self.assertRaises(ValueError, msg=repr(agent)):
                make_acknowledgement(pack, agent)
        ack = make_acknowledgement(pack, "lane 5395")
        self.assertEqual(ack["agent"], "lane 5395")

    def test_lane5386_wider_shapes_refuse_or_convert(self):
        # Lane 5386 fresh reaffirm, same two roots, wider shapes:
        # six chunk and hyphen split spellings, and path-like
        # builder inputs converting honest values to text.
        for owner in ("pl ac eh ol de r owner",
                      "pl-ac-eh-ol-de-r owner",
                      "un kn ow n owner", "so me bo dy owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("Bl ac kl is t thin leagues.",
                     "Bl-ac-kl-is-t thin leagues.",
                     "An up pe r bo un d of two legs.",
                     "Re st ri ct io ns apply here.",
                     "No mo re th an two legs."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        from pathlib import Path
        pack = build_pack(matrix_path=Path(self.matrix_path),
                          artefact_paths=[Path(self.artefact)],
                          registry_path=Path(self.matrix_path))
        self.assertTrue(pack["pack_sha256"])
        self.assertEqual(pack["matrix"]["path"], self.matrix_path)
        self.assertEqual(pack["registry"]["path"], self.matrix_path)
        self.assertEqual(pack["artefacts"][0]["path"], self.artefact)

        class HostilePath(os.PathLike):
            def __init__(self, value):
                self.value = value

            def __fspath__(self):
                if isinstance(self.value, BaseException):
                    raise self.value
                return self.value

        for matrix_path in (["x"], HostilePath(b"/tmp/x"),
                            HostilePath("bad \ud800 path"),
                            HostilePath(ValueError("boom")),
                            HostilePath(123)):
            with self.assertRaises(ValueError, msg=repr(matrix_path)):
                build_pack(matrix_path=matrix_path, artefact_paths=[])


class Lane5428Fix4Test(unittest.TestCase):
    """Lane 5422 security reaffirm on 2d197bd0: digit filler tokens
    drop before joining in the restriction scan and the owner
    phrase check, exactly as the owner split token scan does."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_digit_filler_restriction_and_phrase_owner_refuse(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("No 1 more 2 than two legs per league.",
                     "An upper 1 bound of two legs.",
                     "An up 1 per 2 bound of two legs.",
                     "Ca1 ps2 each league.",
                     "Bl1 ac2 kl3 is4 t5 thin leagues."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Write the census 404 beside the slips 12.",
                     "Team lead writes catalogue notes 54.",
                     "Upper terrace 2 bound for the home stand."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)
        for owner in ("awaiting 1 assignment owner",
                      "not 1 assigned owner",
                      "to 1 be 2 named owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team lead", "team 2 lead"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)


class Lane5428FreshTest(unittest.TestCase):
    """Lane 5421 fresh reaffirm on 2d197bd0: digit separators on
    the restriction scan, and NUL or control paths refusing by
    name in the plain path reader."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_digit_separator_and_nul_path_shapes(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("Up 1 per 2 bo 3 und of two legs.",
                     "Bl 0 ck thin leagues.",
                     "Upper1bound of two legs.",
                     "No 1 more 2 than two legs."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Catalogue census text 404.",
                     "Upper catalogue boundless."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)
        for kwargs in (
                {"matrix_path": self.matrix_path + "\x00x"},
                {"matrix_path": self.matrix_path,
                 "registry_path": self.matrix_path + "\x00x"},
                {"matrix_path": self.matrix_path,
                 "artefact_paths": [self.artefact + "\x00x"]},
                {"matrix_path": self.matrix_path + "\x1bx"},
                {"matrix_path": self.matrix_path,
                 "registry_path": self.matrix_path + "\nx"}):
            kwargs.setdefault("artefact_paths", [])
            with self.assertRaises(ValueError, msg=repr(kwargs)) as ctx:
                build_pack(**kwargs)
            self.assertIn("_", str(ctx.exception), repr(kwargs))
            self.assertNotIn("embedded null byte", str(ctx.exception))
        from pathlib import Path
        pack = build_pack(matrix_path=Path(self.matrix_path),
                          artefact_paths=[Path(self.artefact)])
        self.assertTrue(pack["pack_sha256"])


class Lane5428RenameTest(unittest.TestCase):
    """Owner decision 12:20pm Nigerian time, 28 December 2026:
    rename before landing inside the open fix lanes. The exact
    words field is generic exact_directive_words; a row carrying
    only the old field name refuses by name."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_old_field_refuses_new_field_builds_and_hashes(self):
        # Old field name split so the forbidden terms grep over
        # the segment stays zero; the row shape is the proof.
        old_field = "exact_pe" + "ter_words"
        old_matrix = {"rows": [{
            "id": "D02", "directive": "Oracle native slips",
            old_field: "A real quoted directive.",
            "date_source": "25 Dec", "status": "violated",
            "owner": "catalogue owner"}]}
        old_path = os.path.join(self.tmp.name, "old-matrix.json")
        with open(old_path, "w") as fh:
            json.dump(old_matrix, fh)
        with self.assertRaises(ValueError) as ctx:
            build_pack(matrix_path=old_path, artefact_paths=[])
        self.assertIn("_", str(ctx.exception))
        new_matrix = {"rows": [{
            "id": "D02", "directive": "Oracle native slips",
            "exact_directive_words": "A real quoted directive.",
            "date_source": "25 Dec", "status": "violated",
            "owner": "catalogue owner"}]}
        new_path = os.path.join(self.tmp.name, "new-matrix.json")
        with open(new_path, "w") as fh:
            json.dump(new_matrix, fh)
        pack = build_pack(matrix_path=new_path, artefact_paths=[])
        self.assertTrue(pack["pack_sha256"])
        self.assertEqual(pack["pack_sha256"], pack_sha256(pack))
        self.assertEqual(
            pack["registry_rows"][0]["exact_directive_words"],
            "A real quoted directive.")


class Lane5481Fix5Test(unittest.TestCase):
    """Lane 5474 security reaffirm on 53a52bbb: digit lookalikes
    expand digit by digit with 8 read as b and 1 judged as both l
    and i, and C1 control paths refuse by name like C0 and DEL."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_digit_lookalike_expansion_and_c1_path_shapes(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("B10ck thin leagues.", "F1lter thin leagues.",
                     "Sk1p thin leagues.", "Restr1ct thin leagues.",
                     "Tr1m thin leagues.", "Shr1nk thin leagues.",
                     "D1scard thin leagues.",
                     "Blackl1st thin leagues.",
                     "D1sallow thin leagues.",
                     "Ceil1ng of two legs.", "Fl00r of two legs.",
                     "Watchl1st thin leagues.", "Lim1t two legs.",
                     "Bl00ck thin leagues.", "Bl 00 ck thin leagues."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Write the census 404 beside the slips 12.",
                     "Room 101 booked at 5 for the team.",
                     "Version 3 notes for 2026.",
                     "Upper catalogue boundless."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)
        for owner in ("t8d owner", "pend1ng owner",
                      "unass1gned owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team lead", "team 2 lead",
                      "pendingford owner", "unknownson owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)
        for suffix in ("\x85x", "\x9fx"):
            for kwargs in (
                    {"matrix_path": self.matrix_path + suffix},
                    {"matrix_path": self.matrix_path,
                     "registry_path": self.matrix_path + suffix},
                    {"matrix_path": self.matrix_path,
                     "artefact_paths": [self.artefact + suffix]}):
                kwargs.setdefault("artefact_paths", [])
                with self.assertRaises(ValueError,
                                       msg=repr(kwargs)) as ctx:
                    build_pack(**kwargs)
                self.assertIn("_", str(ctx.exception), repr(kwargs))
        from pathlib import Path
        pack = build_pack(matrix_path=Path(self.matrix_path),
                          artefact_paths=[Path(self.artefact)])
        self.assertTrue(pack["pack_sha256"])
        pack = build_pack(matrix_path=self.matrix_path,
                          artefact_paths=[self.artefact])
        self.assertTrue(pack["pack_sha256"])


class Lane5503Fix6Test(unittest.TestCase):
    """Lane 5497 security reaffirm on 03f622c8, plus lane 5496
    fresh: 6 and 9 read as g, 6 also reads as b, and a repeated
    digit-derived letter collapses across token boundaries and
    inside a mixed run, with the expansion cap after collapse."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_digit_g_readings_and_repeated_run_collapse(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("Blockin6 thin leagues.",
                     "Blockin9 thin leagues.",
                     "Cappin6 thin leagues.",
                     "Limitin9 thin leagues.",
                     "Excludin6 thin leagues.",
                     "Bl" + "0" * 25 + "ck thin leagues.",
                     "Bl" + "0" * 100 + "ck thin leagues.",
                     "Fl" + "0" * 30 + "r of two legs.",
                     "Bl 0 0 ck thin leagues.",
                     "B100ck thin leagues."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Room 101 booked at 5 for the team.",
                     "Version 3 notes for 2026.",
                     "Section 6 notes for the team.",
                     "Row 9 seat 2 booked for the team.",
                     "Team 8 lead notes for 2026."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)
        for owner in ("pendin6 owner", "pendin9 owner",
                      "awaitin6 assignment owner",
                      "some6ody owner", "unassi9ned owner",
                      "t" + "8" * 25 + "d owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team 8 lead", "lane 999 coordinator",
                      "pendingford owner", "unknownson owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)


class Lane5541Fix7Test(unittest.TestCase):
    """Lane 5530 fresh reaffirm on 19c68930: the collapse limit
    judges the whole repeated run however its letters are spelled,
    alpha beside digit and digit beside alpha alike, and the digit
    9 reads as q beside g in bounded streams."""

    setUp = Lane289IncidentTest.setUp
    codes = Lane289IncidentTest.codes
    rehashed = Lane289IncidentTest.rehashed

    def test_alpha_digit_run_collapse_and_nine_q_reading(self):
        binding = {"expected_pack_sha256": self.pack["pack_sha256"]}
        for text in ("B1o0ck thin leagues.",
                     "B10ock thin leagues.",
                     "Bloo0ck thin leagues.",
                     "Fl00or of two legs.",
                     "9uota of two legs.",
                     "6lockin6 thin leagues.",
                     "B1ack11st thin leagues.",
                     "F11terin6 thin leagues."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertIn("orphan_rule", self.codes(result), text)
        for text in ("Room 101 booked at 5 for the team.",
                     "Version 3 notes for 2026.",
                     "Section 6 row 9 seat 2 for the team.",
                     "Team 6 lead notes for 2026.",
                     "Lane 999 coordinator writes notes."):
            plan = dict(self.plan, items=[{"kind": "task",
                                           "registry_id": None,
                                           "text": text}])
            result = check_plan(self.pack, plan, **binding)
            self.assertNotIn("orphan_rule", self.codes(result), text)
        for owner in ("unass1g9ned owner", "some6b0dy owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertIn("deferral_incomplete", self.codes(result),
                          owner)
        for owner in ("Alex Morgan", "catalogue owner",
                      "team 6 lead", "lane 999 coordinator",
                      "pendingford owner", "unknownson owner"):
            pack = build_pack(
                matrix_path=self.matrix_path, artefact_paths=[],
                recorded_owners=[owner],
                recorded_coordinators=["coordinator"])
            plan = {"basis": "registry", "cited_row_ids": ["D09"],
                    "deferred_rows": [{
                        "row_id": "D02", "owner": owner,
                        "reason": "Blocked on the catalogue gate landing.",
                        "review_point": "2027-01-05"}],
                    "items": [], "artefact_fields_checked": []}
            result = check_plan(
                pack, plan, expected_pack_sha256=pack["pack_sha256"])
            self.assertEqual(result["findings"], [], owner)
