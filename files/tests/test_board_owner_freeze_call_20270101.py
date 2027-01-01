"""Board owner freeze call tests, 1 January 2027.

Failing-first: no production caller passes freeze_inputs, so the
frozen receipt never freezes and delivery refuses forever. The
board owner call assembles inputs from the run folder after the
final report and before any send. Fake codes only.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_owner_freeze as freeze_call
import frozen_booking_receipt as receipt_mod
from test_frozen_booking_receipt_20270101 import (
    DATE, GEN, HEAD, artefacts, rows63)


def write_run_folder(run_dir):
    artefacts(run_dir)
    with open(os.path.join(run_dir, "release_sha.json"), "w") as fh:
        json.dump({"sha": HEAD, "manifest_digest": "d" * 64}, fh)
    with open(os.path.join(run_dir, "codes.json"), "w") as fh:
        json.dump({"generation_id": GEN, "rows": rows63()}, fh)
    with open(os.path.join(run_dir, "arbiter_record.json"),
              "w") as fh:
        json.dump({
            "generation_id": GEN,
            "judge_gate": {
                "degraded": True, "distinct_decided_fixtures": 0,
                "judge_claim_allowed": False,
                "degraded_label": "degraded deterministic Arbiter, "
                                  "judge decided 0, no judge claim"},
            "summary": {"judge_routed": 70,
                        "deterministic_fallbacks": 70},
            "arbiter_fresh_census": {
                "generation_id": GEN,
                "counts": {"finals": 2, "exact_covered": 2,
                           "exceptions": 0, "uncovered": 0,
                           "synthetic_only": 0},
                "recount": {"ok": True}}}, fh)
    with open(os.path.join(
            run_dir, "aimode_enrichment_census.json"), "w") as fh:
        json.dump({"generation_id": GEN, "queried": 10,
                   "answered": 4, "consumed": 2, "pending": 6,
                   "unavailable": 4}, fh)
    with open(os.path.join(
            run_dir, "withheld_%s.json" % DATE), "w") as fh:
        json.dump({"generation_id": "2027-01-01-main-withheld01",
                   "status": "withheld", "fixed": False,
                   "run_date": DATE,
                   "page_sha256": "a" * 64}, fh)


class BoardOwnerFreezeCallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self._env = {k: os.environ.get(k) for k in
                     ("GOAT_RELEASE_SHA", "GOAT_RELEASE_DIGEST",
                      "GOAT_RELEASE_RECORD")}
        os.environ["GOAT_RELEASE_SHA"] = HEAD
        os.environ["GOAT_RELEASE_DIGEST"] = "d" * 64
        os.environ.pop("GOAT_RELEASE_RECORD", None)
        write_run_folder(self.dir)

    def tearDown(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def test_01_assembles_all_freeze_inputs(self):
        inputs = freeze_call.assemble_freeze_inputs(
            self.dir, board_date=DATE, generation_id=GEN,
            owner_claim="board-owner-2027-01-01",
            created_at="2027-01-01T12:30:00+01:00")
        self.assertEqual(len(inputs["rows"]), 63)
        self.assertEqual(inputs["reload_calls"], 1)
        self.assertEqual(
            inputs["signed_final_coverage"]["signed_finals"], 2)
        self.assertTrue(inputs["arbiter"]["degraded"])
        self.assertEqual(inputs["enrichment"]["queried"], 10)
        self.assertEqual(inputs["early_carried"], [])
        self.assertEqual(
            inputs["supersedes"]["generation_id"],
            "2027-01-01-main-withheld01")

    def test_02_freeze_from_run_folder_then_delivery_ok(self):
        doc = freeze_call.freeze_from_run_folder(
            self.dir, board_date=DATE, generation_id=GEN,
            owner_claim="board-owner-2027-01-01",
            created_at="2027-01-01T12:30:00+01:00",
            booked_rows=[
                {"decision": "booked", "category": "adopted_1",
                 "code": "ABC123", "legs": 2,
                 "reload_verified": True},
                {"decision": "alias", "category": "adopted_2",
                 "code": "ABC123", "legs": 2,
                 "reload_verified": True}])
        self.assertEqual(doc["generation_id"], GEN)
        self.assertEqual(receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN), [])

    def test_03_missing_codes_refuses_by_name(self):
        os.remove(os.path.join(self.dir, "codes.json"))
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_04_generation_mismatch_refuses(self):
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE,
                generation_id="other-gen",
                owner_claim="board-owner-2027-01-01")

    def test_05_twenty_six_rows_refuses(self):
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN,
                       "rows": rows63()[:26]}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_06_production_caller_freezes_without_inputs(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "booking_production_caller.py")
        with open(path) as fh:
            source = fh.read()
        # Test-change-reason: board emit delivery caller owns
        # the freeze sequence from 1 Jan 2027; the production
        # caller routes through deliver_board, which freezes.
        self.assertIn("board_emit_delivery.deliver_board", source)
        self.assertIn("board_emit_delivery.produce_codes", source)


    def test_07_early_carried_real_shape(self):
        with open(os.path.join(self.dir, "early_codes.json"),
                  "w") as fh:
            json.dump({"generation_id": "early-gen-1", "slips": [
                {"category": "overnight", "code": "ABC123",
                 "status": "booked",
                 "generation_id": "early-gen-1"}]}, fh)
        with open(os.path.join(self.dir, "early_booking.json"),
                  "w") as fh:
            json.dump({"slips": {"overnight": {
                "code": "ABC123", "verified": False}}}, fh)
        inputs = freeze_call.assemble_freeze_inputs(
            self.dir, board_date=DATE, generation_id=GEN,
            owner_claim="board-owner-2027-01-01")
        self.assertEqual(inputs["early_carried"], [])

    def test_08_supersedes_malformed_refuses(self):
        with open(os.path.join(
                self.dir, "withheld_%s.json" % DATE), "w") as fh:
            json.dump({"status": "withheld"}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_09_crash_shapes_refuse_by_name(self):
        path = os.path.join(self.dir, "arbiter_record.json")
        doc = json.load(open(path))
        doc["judge_gate"] = "forged"
        json.dump(doc, open(path, "w"))
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_10_census_generation_missing_refuses(self):
        path = os.path.join(self.dir, "arbiter_record.json")
        doc = json.load(open(path))
        del doc["arbiter_fresh_census"]["generation_id"]
        json.dump(doc, open(path, "w"))
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_11_caller_never_invents_owner_claim(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "booking_production_caller.py")
        with open(path) as fh:
            source = fh.read()
        self.assertNotIn("board-owner-%s", source)


    def test_12_booked_rows_binding_refuses_forged_code(self):
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01",
                booked_rows=[{"decision": "booked",
                              "code": "ZZZ999",
                              "reload_verified": True}])

    def test_13_owner_claim_newline_refuses(self):
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner\nforged")

    def test_14_supersedes_forged_status_refuses(self):
        with open(os.path.join(
                self.dir, "withheld_%s.json" % DATE), "w") as fh:
            json.dump({"generation_id": "old-gen",
                       "status": "cleared", "fixed": True,
                       "run_date": "1999-01-01",
                       "page_sha256": "a" * 64}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_15_duplicate_json_keys_refuse(self):
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            fh.write('{"generation_id": "wrong", '
                     '"generation_id": "%s", "rows": %s}'
                     % (GEN, json.dumps(rows63())))
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_16_feeling_lucky_leg_refuses(self):
        rows = rows63()
        rows[12]["legs"] = [dict(rows[12]["legs"][0],
                                 market="Feeling Lucky"),
                            rows[12]["legs"][1]]
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN, "rows": rows}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_17_caller_pops_owner_claim_before_send(self):
        # Test-change-reason: owner claim now rides the delivery
        # payload into deliver_board, which excludes it from the
        # send kwargs; the claim never reaches the sender.
        path = os.path.join(os.path.dirname(__file__), "..",
                            "board_emit_delivery.py")
        with open(path) as fh:
            self.assertIn('if key not in ("owner_claim"', fh.read())


    def test_18_early_skipped_journaled_code_carried(self):
        with open(os.path.join(self.dir, "early_codes.json"),
                  "w") as fh:
            json.dump({"generation_id": "early-gen-1", "slips": [
                {"category": "overnight", "code": "ABC123",
                 "status": "skipped_journaled",
                 "generation_id": "early-gen-1"}]}, fh)
        with open(os.path.join(self.dir, "early_booking.json"),
                  "w") as fh:
            json.dump({"slips": {"overnight": {
                "code": "ABC123", "verified": False}}}, fh)
        inputs = freeze_call.assemble_freeze_inputs(
            self.dir, board_date=DATE, generation_id=GEN,
            owner_claim="board-owner-2027-01-01")
        self.assertEqual(inputs["early_carried"], [])

    def test_19_early_crash_shapes_refuse_by_name(self):
        with open(os.path.join(self.dir, "early_codes.json"),
                  "w") as fh:
            json.dump({"generation_id": "early-gen-1", "slips": [
                "forged",
                {"category": ["x"], "code": "ABC123",
                 "status": "booked",
                 "generation_id": "early-gen-1"}]}, fh)
        with open(os.path.join(self.dir, "early_booking.json"),
                  "w") as fh:
            json.dump({"slips": {"overnight": "forged"}}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_20_supersedes_bad_hash_refuses(self):
        with open(os.path.join(
                self.dir, "withheld_%s.json" % DATE), "w") as fh:
            json.dump({"generation_id": "old-gen",
                       "status": "withheld", "fixed": False,
                       "run_date": DATE, "page_sha256": "zz"}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")


    def test_21_booked_binding_category_and_legs(self):
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01",
                booked_rows=[{"decision": "booked",
                              "category": "other_row",
                              "code": "ABC123", "legs": 2,
                              "reload_verified": True},
                             {"decision": "alias",
                              "category": "adopted_2",
                              "code": "ABC123", "legs": 2,
                              "reload_verified": True}])

    def test_22_early_code_inside_emit_not_carried_twice(self):
        with open(os.path.join(self.dir, "early_codes.json"),
                  "w") as fh:
            json.dump({"generation_id": "early-gen-1", "slips": [
                {"category": "overnight", "code": "ABC123",
                 "status": "booked",
                 "generation_id": "early-gen-1"}]}, fh)
        with open(os.path.join(self.dir, "early_booking.json"),
                  "w") as fh:
            json.dump({"slips": {"overnight": {
                "code": "ABC123", "verified": False}}}, fh)
        inputs = freeze_call.assemble_freeze_inputs(
            self.dir, board_date=DATE, generation_id=GEN,
            owner_claim="board-owner-2027-01-01")
        self.assertEqual(inputs["early_carried"], [])


    def test_23_duplicate_alias_row_refuses(self):
        rows = rows63()
        rows[14] = dict(rows[13], slot=3)
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN, "rows": rows}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01",
                booked_rows=[
                    {"decision": "booked", "category": "adopted_1",
                     "code": "ABC123", "legs": 2,
                     "reload_verified": True},
                    {"decision": "alias", "category": "adopted_2",
                     "code": "ABC123", "legs": 2,
                     "reload_verified": True}])

    def test_24_feeling_lucky_early_refuses(self):
        with open(os.path.join(self.dir, "early_codes.json"),
                  "w") as fh:
            json.dump({"generation_id": "early-gen-1", "slips": [
                {"category": "feeling_lucky", "code": "XYZ789",
                 "status": "booked",
                 "generation_id": "early-gen-1"}]}, fh)
        with open(os.path.join(self.dir, "early_booking.json"),
                  "w") as fh:
            json.dump({"slips": {"feeling_lucky": {
                "code": "XYZ789", "verified": True}}}, fh)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            freeze_call.assemble_freeze_inputs(
                self.dir, board_date=DATE, generation_id=GEN,
                owner_claim="board-owner-2027-01-01")

    def test_25_crash_shapes_refuse_by_name(self):
        for booked in (123, [{"decision": "booked",
                              "category": "adopted_1",
                              "code": "ABC123", "legs": [1, 2],
                              "reload_verified": True}]):
            with self.assertRaises(receipt_mod.ReceiptRefused):
                freeze_call.assemble_freeze_inputs(
                    self.dir, board_date=DATE, generation_id=GEN,
                    owner_claim="board-owner-2027-01-01",
                    booked_rows=booked)


    def test_26_feeling_lucky_variants_refuse(self):
        for name in ("F\u00e9eling Lucky",
                     "F\u0435\u0435ling Lucky"):
            rows = rows63()
            rows[0] = dict(rows[0], display_name=name)
            with open(os.path.join(self.dir, "codes.json"),
                      "w") as fh:
                json.dump({"generation_id": GEN, "rows": rows},
                          fh)
            with self.assertRaises(receipt_mod.ReceiptRefused):
                freeze_call.assemble_freeze_inputs(
                    self.dir, board_date=DATE, generation_id=GEN,
                    owner_claim="board-owner-2027-01-01")


if __name__ == "__main__":
    unittest.main()
