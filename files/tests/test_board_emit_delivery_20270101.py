"""Board emit producer and delivery caller tests, 1 Jan 2027.

Failing-first: codes.json carries no generation plus rows emit
shape and no production delivery payload caller supplies the
owner claim, so the freeze call can never run in production.
Fake codes and fake senders only. Nothing books or sends.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_emit63
import board_emit_delivery as emit_delivery

DATE = "2027-01-01"
GEN = "2027-01-01-main-011425-55f5eabd"
LEG = {"eventId": "sr:match:1", "market": "Over/Under",
       "specifier": "total=1.5", "outcome": "Over 1.5",
       "odds": 1.5}
LEG2 = dict(LEG, eventId="sr:match:2", odds=2.0)


def emit_doc():
    return board_emit63.emit_board(
        featured_slips={"single_pick": {"legs": [LEG]}},
        adopted_slips={"steady_2": {"legs": [LEG]},
                       "three_odds": {"legs": [LEG2]}},
        board_date=DATE, generation_id=GEN)


def booked_rows():
    return [
        {"row_id": "featured12_single_pick", "category": "single_pick",
         "decision": "booked", "code": "ABC123", "legs": 1,
         "reload_verified": True},
        {"row_id": "steady_2", "category": "steady_2",
         "decision": "alias", "code": "ABC123", "legs": 1,
         "reload_verified": True,
         "alias_of": "featured12_single_pick"},
        {"row_id": "three_odds", "category": "three_odds",
         "decision": "booked", "code": "XYZ789", "legs": 1,
         "reload_verified": True},
    ]


class ProducerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def produce(self, rows=None, doc=None):
        return emit_delivery.produce_codes(
            self.dir, board_date=DATE, generation_id=GEN,
            emit_doc=doc or emit_doc(),
            booked_rows=booked_rows() if rows is None else rows)

    def test_01_codes_shape_generation_rows_codes63(self):
        doc = self.produce()
        self.assertEqual(doc["generation_id"], GEN)
        self.assertEqual(doc["date"], DATE)
        self.assertEqual(len(doc["rows"]), 63)
        self.assertEqual(len(doc["codes"]), 63)
        self.assertEqual([r["position"] for r in doc["codes"]],
                         list(range(1, 64)))
        first = doc["rows"][0]
        self.assertEqual(first["section"], "featured12")
        self.assertEqual(first["slot"], 1)
        self.assertEqual(first["state"], "booked")
        self.assertEqual(first["code"], "ABC123")
        self.assertTrue(first["link"].endswith("ABC123"))
        self.assertEqual(first["combined_odds"], 1.5)
        alias = [r for r in doc["rows"]
                 if r["source_key"] == "steady_2"][0]
        self.assertEqual(alias["state"], "alias")
        self.assertEqual(alias["canonical_row_id"],
                         "featured12:1:single_pick")
        empty = [r for r in doc["rows"]
                 if r["state"] in ("lawful_empty",
                                   "named_exception")]
        self.assertTrue(all(r["reason"] and "code" not in r
                            for r in empty))
        on_disk = json.load(open(os.path.join(
            self.dir, "codes.json")))
        self.assertEqual(on_disk["rows"], doc["rows"])

    def test_02_claim_without_verified_booking_refuses(self):
        rows = booked_rows()[:2]
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce(rows=rows)
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "codes.json")))

    def test_03_unverified_or_leg_mismatch_refuses(self):
        rows = booked_rows()
        rows[0] = dict(rows[0], reload_verified=False)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce(rows=rows)
        rows = booked_rows()
        rows[2] = dict(rows[2], legs=2)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce(rows=rows)

    def test_04_ambiguous_category_without_row_id_refuses(self):
        rows = booked_rows()
        rows[0] = {k: v for k, v in rows[0].items()
                   if k != "row_id"}
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce(rows=rows)

    def test_05_existing_codes_other_generation_refuses(self):
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": "other-gen",
                       "codes": {}, "slips": []}, fh)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce()

    def test_06_existing_codes_map_and_slips_preserved(self):
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN,
                       "codes": {"3 odds": "XYZ789"},
                       "slips": [{"category": "three_odds", "code": "XYZ789"}]}, fh)
        doc = self.produce()
        self.assertEqual(doc["codes_map"], {"3 odds": "XYZ789"})
        self.assertEqual(doc["slips"],
                         [{"category": "three_odds", "code": "XYZ789"}])
        self.assertEqual(len(doc["codes"]), 63)


    def test_06b_preserved_forged_fields_refuse(self):
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN,
                       "codes": {"Feeling Lucky": "ABC123"},
                       "slips": []}, fh)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce()
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"codes": {}, "slips": []}, fh)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce()

    def test_06c_symlinked_run_folder_refuses(self):
        link = os.path.join(self.dir, "link")
        os.symlink(self.dir, link)
        with self.assertRaises(emit_delivery.EmitRefused):
            emit_delivery.produce_codes(
                link, board_date=DATE, generation_id=GEN,
                emit_doc=emit_doc(), booked_rows=booked_rows())


    def test_06d_symlink_spellings_and_forged_preserved(self):
        link = os.path.join(self.dir, "link")
        os.symlink(self.dir, link)
        for spelling in (link + "/", link + "/.",
                         os.path.join(link, "sub")):
            with self.assertRaises(emit_delivery.EmitRefused):
                emit_delivery.produce_codes(
                    spelling, board_date=DATE, generation_id=GEN,
                    emit_doc=emit_doc(),
                    booked_rows=booked_rows())
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN, "codes": {},
                       "slips": [],
                       "booking_manifest": {
                           "code": "FORGED1"}}, fh)
        doc = self.produce()
        self.assertNotIn("booking_manifest", doc)
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN,
                       "codes": {"Featured 1": "XYZ789"},
                       "slips": []}, fh)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce()
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN,
                       "codes": {"Feeling Lucky": "ABC123"},
                       "slips": []}, fh)
        # Diacritic spelling folds to the same refusal.
        doc = json.load(open(os.path.join(self.dir, "codes.json")))
        doc["codes"] = {"Féeling Lucky": "ABC123"}
        json.dump(doc, open(os.path.join(
            self.dir, "codes.json"), "w"))
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce()


    def test_06e_forged_slip_variants_refuse(self):
        for slip in (
                {"code": "ABC123", "load_url": "https://x"},
                {"code": "ABC123", "category": "steady_2"},
                {"code": "ABC123", "status": "cancelled"},
                {"code": "ABC123", "cancelled_codes": ["XYZ789"]}):
            with open(os.path.join(self.dir, "codes.json"),
                      "w") as fh:
                json.dump({"generation_id": GEN, "codes": {},
                           "slips": [slip]}, fh)
            with self.assertRaises(emit_delivery.EmitRefused):
                self.produce()
        with open(os.path.join(self.dir, "codes.json"), "w") as fh:
            json.dump({"generation_id": GEN, "codes": {},
                       "slips": [{"code": "ABC123"},
                                 {"code": "ABC123"}]}, fh)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.produce()


    def test_06f_codeless_and_odds_forged_refuse(self):
        for slip in ({"category": "feeling_lucky"},
                     {"category": "three_odds"},
                     {"code": "ABC123", "leg_count": 99},
                     {"code": "ABC123",
                      "combined_odds": {"status": "x"}}):
            with open(os.path.join(self.dir, "codes.json"),
                      "w") as fh:
                json.dump({"generation_id": GEN, "codes": {},
                           "slips": [slip]}, fh)
            with self.assertRaises(emit_delivery.EmitRefused):
                self.produce()


    def test_13_populated_basket_subentry_proof(self):
        leg3 = dict(LEG, eventId="sr:match:3", odds=1.8)
        doc_emit = board_emit63.emit_board(
            adopted_slips={"singles_basket": {
                "legs": [LEG2, leg3],
                "singles": [{"legs": [LEG2]},
                            {"legs": [leg3]}]}},
            board_date=DATE, generation_id=GEN)
        basket = [r for r in doc_emit["rows"]
                  if r["source_key"] == "singles_basket"
                  and r["subentries"]][0]
        rows = [
            {"row_id": s["subentry_id"],
             "category": "singles_basket",
             "decision": "booked", "code": code, "legs": 1,
             "reload_verified": True}
            for s, code in zip(basket["subentries"],
                               ("BSK001", "BSK002"))]
        doc = self.produce(rows=rows, doc=doc_emit)
        parent = [r for r in doc["rows"]
                  if r.get("subentries")][0]
        self.assertIsNone(parent["code"])
        self.assertIsNone(parent["link"])
        self.assertEqual(
            [s["code"] for s in parent["subentries"]],
            ["BSK001", "BSK002"])
        self.assertTrue(all(
            s["link"].endswith(s["code"])
            and s["reload_verified"] is True
            and s["reload_leg_count"] == 1
            for s in parent["subentries"]))
        code_row = [c for c in doc["codes"]
                    if c.get("subentries")][0]
        self.assertIsNone(code_row["code"])
        self.assertEqual(len(code_row["subentries"]), 2)
        self.assertEqual(doc["denominators"], {
            "row_denominator": 63, "subentry_denominator": 2,
            "expanded_denominator": 64})
        import frozen_booking_receipt
        checked, counts, unique, groups = \
            frozen_booking_receipt._validate_rows(
                doc["rows"], reload_calls=2)
        self.assertEqual(unique, ["BSK001", "BSK002"])
        checked_parent = [r for r in checked
                          if r.get("subentries")][0]
        self.assertIsNone(checked_parent["code"])
        self.assertEqual(len(checked_parent["subentries"]), 2)


class DeliveryCallerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        emit_delivery.produce_codes(
            self.dir, board_date=DATE, generation_id=GEN,
            emit_doc=emit_doc(), booked_rows=booked_rows())
        with open(os.path.join(self.dir, "report.html"), "w") as fh:
            fh.write("<html>board</html>")
        self.write_checklist(passed=True)
        self.order = []

    def tearDown(self):
        self.tmp.cleanup()

    def write_checklist(self, passed):
        with open(os.path.join(self.dir, "checklist.json"),
                  "w") as fh:
            json.dump({"generation_id": GEN,
                       "final_gate": {
                           "final": True,
                           "pass": "final" if passed else "interim",
                           "blocked": not passed},
                       "items": [
                           {"id": "x", "status": "PASS",
                            "blocking": True},
                           {"id": "rep-deliver",
                            "status": "PENDING",
                            "blocking": True},
                           {"id": "wa-deliver",
                            "status": "PENDING",
                            "blocking": True}]}, fh)

    def payload(self, **over):
        base = {"channel": "telegram", "kind": "board",
                "text": "board text", "recipient": "chat",
                "run_date": DATE, "artifact": "report.html",
                "size_bytes": 18,
                "sender": lambda *a: 42,
                "owner_claim": "board-owner-2027-01-01"}
        base.update(over)
        return base

    def freeze(self, run_dir, **kw):
        self.order.append(("freeze", kw["owner_claim"]))
        return {"generation_id": GEN}

    def send(self, run_dir, **kw):
        self.order.append(("send", kw["channel"]))
        return {"sent": True, "receipt": {"status": "sent",
                                          "message_id": 42}}

    def deliver(self, payload=None, freeze=None, send=None):
        return emit_delivery.deliver_board(
            self.dir, board_date=DATE, generation_id=GEN,
            payload=payload or self.payload(),
            booked_rows=booked_rows(),
            freeze=freeze or self.freeze,
            send=send or self.send,
            receipt_problems=lambda *a, **kw: [])

    def test_07_sequence_freeze_once_before_send(self):
        out = self.deliver()
        self.assertTrue(out["sent"])
        self.assertEqual(self.order, [
            ("freeze", "board-owner-2027-01-01"),
            ("send", "telegram")])

    def test_08_missing_owner_claim_refuses_no_send(self):
        payload = self.payload()
        del payload["owner_claim"]
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver(payload=payload)
        self.assertEqual(self.order, [])

    def test_09_checklist_not_passed_refuses_no_freeze(self):
        self.write_checklist(passed=False)
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver()
        self.assertEqual(self.order, [])

    def test_10_missing_report_refuses_no_freeze(self):
        os.remove(os.path.join(self.dir, "report.html"))
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver()
        self.assertEqual(self.order, [])

    def test_11_freeze_refusal_never_sends(self):
        def bad_freeze(run_dir, **kw):
            self.order.append(("freeze", kw["owner_claim"]))
            raise emit_delivery.EmitRefused("freeze refused")
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver(freeze=bad_freeze)
        self.assertEqual([step for step, _ in self.order],
                         ["freeze"])

    def test_12b_kind_and_override_refuse(self):
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver(payload=self.payload(
                kind="feeling_lucky"))
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver(payload=self.payload(
                receipts=[{"status": "sent"}]))
        self.assertEqual(self.order, [])

    def test_12_payload_generation_mismatch_refuses(self):
        with self.assertRaises(emit_delivery.EmitRefused):
            self.deliver(payload=self.payload(
                generation_id="other-gen"))
        self.assertEqual(self.order, [])


if __name__ == "__main__":
    unittest.main()
