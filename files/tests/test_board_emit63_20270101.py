# Failing-first packet for the 63-row emit, 1 Jan 2027.
# Peter: all slips emit today as built when the board goes out.
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_emit63 as emit


def leg(i, market="Over/Under", outcome="Over 1.5", specifier="total=1.5"):
    return {"eventId": "sr:match:%d" % i, "market": market,
            "specifier": specifier, "outcome": outcome}


def adopted_with(key, legs):
    return {key: {"legs": legs}}


class Emit63Test(unittest.TestCase):
    def test_registry_is_63_ordered_distinct(self):
        rows = emit.REGISTRY
        self.assertEqual(len(rows), 63)
        self.assertEqual([r["position"] for r in rows], list(range(1, 64)))
        self.assertEqual(len({r["row_id"] for r in rows}), 63)
        self.assertEqual(rows[0]["row_id"], "featured12_single_pick")
        self.assertEqual(rows[11]["row_id"], "featured12_signed_final_4")
        self.assertEqual(rows[12]["section"], "oracle_native")
        self.assertEqual(rows[37]["source_key"], "three_odds")
        self.assertEqual(rows[39]["source_key"], "steady_2")
        self.assertEqual(rows[62]["source_key"], "arbiter_best_40")
        self.assertNotIn("feeling_lucky",
                         " ".join(r["row_id"] for r in rows))

    def test_empty_inputs_emit_63_named_states_no_codes(self):
        out = emit.emit_board(board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        self.assertEqual(len(out["rows"]), 63)
        self.assertEqual(len(out["codes"]), 63)
        self.assertIsInstance(out["codes"], list)
        states = [r["state"] for r in out["rows"]]
        self.assertTrue(all(s in emit.STATES for s in states))
        self.assertEqual(sum(out["census"]["counts"].values()), 63)
        self.assertTrue(all(c["code"] is None and c["link"] is None
                            for c in out["codes"]))
        self.assertTrue(all(r["reason"] for r in out["rows"]))
        slot12 = out["rows"][11]
        self.assertEqual(slot12["state"], "named_exception")
        self.assertIn("slot12_pending_category", slot12["reason"])
        native = out["rows"][12:37]
        self.assertTrue(all(r["state"] == "named_exception"
                            for r in native))
        emit.validate_emit(out)

    def test_claim_alias_earliest_one_code_exact_reload_only(self):
        legs = [leg(1), leg(2)]
        featured = [{"key": "single_pick", "legs": legs}]
        adopted = adopted_with("single_pick", list(legs))
        booking = {"featured12_single_pick": {
            "code": "ABC123", "link": "https://example.test/ABC123",
            "reload_exact": True}}
        out = emit.emit_board(featured_slips=featured,
                              adopted_slips=adopted, booking=booking,
                              board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        first, core = out["rows"][0], out["rows"][48]
        self.assertEqual(first["state"], "claim")
        self.assertEqual(core["state"], "alias")
        self.assertEqual(core["alias_of"], "featured12_single_pick")
        self.assertEqual(core["code"], "ABC123")
        self.assertEqual(core["link"], first["link"])
        self.assertEqual(out["census"]["unique_codes"], 1)
        self.assertEqual(out["census"]["planned_booking_calls"],
                         out["census"]["counts"]["claim"])
        emit.validate_emit(out)

    def test_code_without_exact_reload_never_exposed(self):
        adopted = adopted_with("three_odds", [leg(1)])
        booking = {"three_odds": {"code": "XYZ", "link": "https://x",
                                  "reload_exact": False}}
        out = emit.emit_board(adopted_slips=adopted, booking=booking,
                              board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        row = out["rows"][37]
        self.assertEqual(row["state"], "claim")
        self.assertIsNone(row["code"])
        self.assertIsNone(row["link"])
        self.assertEqual(row["booking_outcome"], "reload_failed")
        emit.validate_emit(out)

    def test_empty_rows_never_alias_and_keep_reasons(self):
        adopted = {"three_odds": {"legs": [],
                                  "empty_reason": "no lawful legs"},
                   "lottery_ticket": {"legs": [],
                                      "empty_reason": "pool empty"}}
        out = emit.emit_board(adopted_slips=adopted,
                              board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        self.assertEqual(out["rows"][37]["state"], "lawful_empty")
        self.assertEqual(out["rows"][38]["state"], "lawful_empty")
        self.assertIsNone(out["rows"][38]["alias_of"])

    def test_feeling_lucky_input_becomes_slot12_exception(self):
        featured = [{"key": "feeling_lucky_whatsapp",
                     "legs": [leg(9)], "booking_code": "LUCKY"}]
        out = emit.emit_board(featured_slips=featured,
                              board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        slot12 = out["rows"][11]
        self.assertEqual(slot12["state"], "named_exception")
        self.assertEqual(slot12["legs"], [])
        self.assertIsNone(slot12["code"])
        self.assertNotIn("LUCKY", str(out["codes"]))

    def test_duplicate_leg_identity_refuses_row_by_name(self):
        adopted = adopted_with("three_odds", [leg(1), leg(1)])
        out = emit.emit_board(adopted_slips=adopted,
                              board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        row = out["rows"][37]
        self.assertEqual(row["state"], "named_exception")
        self.assertIn("duplicate_leg_identity", row["reason"])
        self.assertIsNone(row["code"])

    def test_census_binds_generation_and_hashes(self):
        hashes = {"verdicts": "v1", "slips": "s1",
                  "codes": "c1", "report": "r1"}
        out = emit.emit_board(board_date="2027-01-01",
                              generation_id="gen-9",
                              settled_head="deadbeef", hashes=hashes)
        census = out["census"]
        self.assertEqual(census["board_date"], "2027-01-01")
        self.assertEqual(census["generation_id"], "gen-9")
        self.assertEqual(census["settled_head"], "deadbeef")
        self.assertEqual(census["hashes"], hashes)
        broken = dict(out)
        broken["codes"] = out["codes"][:-1]
        with self.assertRaises(ValueError):
            emit.validate_emit(broken)

    def test_basket_subentries_keep_identity(self):
        featured = [{"key": "singles_basket", "legs": [leg(1)],
                     "singles": [{"legs": [leg(1)]},
                                 {"legs": [leg(2)]}]}]
        adopted = {"singles_basket": {
            "legs": [leg(3)],
            "singles": [{"legs": [leg(1)]}]}}
        booking = {"featured12_singles_basket#0": {
            "code": "B1", "link": "https://example.test/B1",
            "reload_exact": True}}
        out = emit.emit_board(featured_slips=featured,
                              adopted_slips=adopted, booking=booking,
                              board_date="2027-01-01",
                              generation_id="gen-1",
                              settled_head="abc123")
        f_sub = out["rows"][1]["subentries"]
        c_sub = out["rows"][49]["subentries"]
        self.assertEqual(f_sub[0]["subentry_id"],
                         "featured12_singles_basket#0")
        self.assertEqual(c_sub[0]["state"], "alias")
        self.assertEqual(c_sub[0]["code"], "B1")
        emit.validate_emit(out)


class WiringTest(unittest.TestCase):
    def test_slip_builder_helper_emits_63(self):
        import slip_builder
        out = slip_builder.emit63_board(
            {"slips": [{"key": "feeling_lucky_whatsapp",
                        "legs": [leg(9)]}]},
            adopted_with("three_odds", [leg(1)]))
        self.assertEqual(len(out["rows"]), 63)
        self.assertEqual(out["rows"][37]["state"], "claim")
        self.assertEqual(out["rows"][11]["state"],
                         "named_exception")


if __name__ == "__main__":
    unittest.main()
