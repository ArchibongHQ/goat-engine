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
            "reload_exact": True, "legs": legs}}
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
        featured = [{"key": "singles_basket",
                     "legs": [leg(1), leg(2)],
                     "singles": [{"legs": [leg(1)]},
                                 {"legs": [leg(2)]}]}]
        adopted = {"singles_basket": {
            "legs": [leg(1), leg(3)],
            "singles": [{"legs": [leg(1)]}]}}
        booking = {"featured12_singles_basket#0": {
            "code": "B1", "link": "https://example.test/B1",
            "reload_exact": True, "legs": [leg(1)]}}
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


class SecurityBlockerTest(unittest.TestCase):
    def test_forged_booking_record_never_exposes_code(self):
        adopted = adopted_with("three_odds", [leg(9)])
        booking = {"three_odds": {
            "code": "<script>alert(1)</script>",
            "link": "javascript:alert(1)", "reload_exact": True,
            "legs": [leg(99)]}}
        out = emit.emit_board(adopted_slips=adopted, booking=booking)
        row = out["rows"][37]
        self.assertIsNone(row["code"])
        self.assertIsNone(row["link"])
        self.assertEqual(row["booking_outcome"], "reload_failed")

    def test_empty_row_cannot_smuggle_subentry_code(self):
        adopted = {"steady_2": {"legs": [],
                                "empty_reason": "qualified nothing",
                                "singles": [{"legs": [leg(1)]}]}}
        booking = {"steady_2#0": {
            "code": "SECRET1", "link": "https://example.test/S",
            "reload_exact": True, "legs": [leg(1)]}}
        out = emit.emit_board(adopted_slips=adopted, booking=booking)
        row = out["rows"][39]
        self.assertEqual(row["state"], "lawful_empty")
        self.assertEqual(row["subentries"], [])
        self.assertNotIn("SECRET1", str(out["codes"]))

    def test_validate_refuses_forged_census_and_alias(self):
        import copy
        legs = [leg(1)]
        out = emit.emit_board(
            featured_slips=[{"key": "single_pick", "legs": legs}],
            adopted_slips=adopted_with("single_pick", legs),
            booking={"featured12_single_pick": {
                "code": "ABC123",
                "link": "https://example.test/ABC123",
                "reload_exact": True, "legs": legs}})
        for mutate in (
                lambda o: o["census"].update(unique_codes=99),
                lambda o: o["census"].update(codes_sha256="0" * 64),
                lambda o: o["rows"][48].update(code="EVIL"),
                lambda o: o["rows"][37].update(legs=[leg(5)]),
                lambda o: o["rows"][0].update(
                    booking_outcome="not_booked")):
            broken = copy.deepcopy(out)
            mutate(broken)
            # Keep codes list in step where the tamper is row-only,
            # so the refusal must come from the deeper equation.
            for code, row in zip(broken["codes"], broken["rows"]):
                code["code"], code["link"] = row["code"], row["link"]
            with self.assertRaises(ValueError):
                emit.validate_emit(broken)

    def test_twin_of_basket_subentry_aliases_without_crash(self):
        featured = [{"key": "singles_basket", "legs": [leg(1)],
                     "singles": [{"legs": [leg(1)]}]}]
        adopted = adopted_with("single_pick", [leg(1)])
        booking = {"featured12_singles_basket#0": {
            "code": "B1", "link": "https://example.test/B1",
            "reload_exact": True, "legs": [leg(1)]}}
        out = emit.emit_board(featured_slips=featured,
                              adopted_slips=adopted, booking=booking)
        core = out["rows"][48]
        self.assertEqual(core["state"], "alias")
        self.assertEqual(core["alias_of"],
                         "featured12_singles_basket#0")
        self.assertEqual(core["code"], "B1")
        emit.validate_emit(out)


class FreshBlockerTest(unittest.TestCase):
    def test_identical_baskets_alias_without_crash(self):
        basket = {"legs": [leg(1), leg(2)],
                  "singles": [{"legs": [leg(1)]},
                              {"legs": [leg(2)]}]}
        out = emit.emit_board(
            featured_slips=[dict(basket, key="singles_basket")],
            adopted_slips={"singles_basket": dict(basket)})
        core = out["rows"][49]
        self.assertEqual(core["state"], "alias")
        self.assertEqual(core["alias_of"],
                         "featured12_singles_basket")
        self.assertEqual([s["state"] for s in core["subentries"]],
                         ["alias", "alias"])
        emit.validate_emit(out)

    def test_alias_subentry_never_bypasses_bound_reload(self):
        featured = [{"key": "single_pick", "legs": [leg(1)]}]
        adopted = {"singles_basket": {
            "legs": [leg(1)], "singles": [{"legs": [leg(1)]}]}}
        booking = {"featured12_single_pick": {
            "code": "BAD CODE!", "link": "javascript:alert(1)",
            "reload_exact": True, "legs": [leg(99)]}}
        out = emit.emit_board(featured_slips=featured,
                              adopted_slips=adopted, booking=booking)
        sub = out["rows"][49]["subentries"][0]
        self.assertEqual(sub["state"], "alias")
        self.assertIsNone(sub["code"])
        self.assertIsNone(sub["link"])

    def test_featured_basket_legs_become_subentries(self):
        featured = [{"key": "singles_basket",
                     "legs": [leg(1), leg(2), leg(3)]}]
        out = emit.emit_board(featured_slips=featured)
        row = out["rows"][1]
        self.assertEqual(len(row["subentries"]), 3)
        self.assertEqual(out["census"]["planned_booking_calls"], 3)
        emit.validate_emit(out)


class SecurityResidualTest(unittest.TestCase):
    def test_validate_recomputes_legs(self):
        import copy
        legs = [leg(1)]
        out = emit.emit_board(
            featured_slips=[{"key": "single_pick", "legs": legs}],
            adopted_slips=adopted_with("single_pick", legs),
            booking={"featured12_single_pick": {
                "code": "ABC123",
                "link": "https://example.test/ABC123",
                "reload_exact": True, "legs": legs}})
        for mutate in (
                lambda o: o["rows"][48].update(legs=[leg(7)]),
                lambda o: o["rows"][48].update(
                    leg_identity_set=[["x", "y", "", "z"]]),
                lambda o: o["rows"][0].update(legs=[leg(7)]),
                lambda o: o["rows"][0].update(leg_count=99)):
            broken = copy.deepcopy(out)
            mutate(broken)
            with self.assertRaises(ValueError):
                emit.validate_emit(broken)

    def test_hostile_types_and_link_charset_fail_closed(self):
        adopted = {"three_odds": {"legs": [leg(1)],
                                  "singles": {"a": 1}}}
        out = emit.emit_board(adopted_slips=adopted,
                              booking=["not", "a", "dict"])
        row = out["rows"][37]
        self.assertEqual(row["state"], "claim")
        self.assertIsNone(row["code"])
        booking = {"three_odds": {
            "code": "ABC123",
            "link": 'https://x.test/"><script>alert(1)</script>',
            "reload_exact": True, "legs": [leg(1)]}}
        out = emit.emit_board(
            adopted_slips=adopted_with("three_odds", [leg(1)]),
            booking=booking)
        self.assertIsNone(out["rows"][37]["code"])
        self.assertEqual(out["rows"][37]["booking_outcome"],
                         "reload_failed")

    def test_non_basket_singles_spawn_no_subentry_codes(self):
        adopted = {"three_odds": {"legs": [leg(1)],
                                  "singles": [{"legs": [leg(1)]}]}}
        booking = {"three_odds#0": {
            "code": "SPAWN1", "link": "https://example.test/S",
            "reload_exact": True, "legs": [leg(1)]}}
        out = emit.emit_board(adopted_slips=adopted, booking=booking)
        row = out["rows"][37]
        self.assertEqual(row["subentries"], [])
        self.assertNotIn("SPAWN1", str(out["codes"]))


class BasketCoverageTest(unittest.TestCase):
    def test_hostile_or_partial_singles_never_aggregate_code(self):
        for singles in ({"a": 1}, "junk", ["x"],
                        [{"legs": [leg(1)]}], [{"legs": []}]):
            featured = [{"key": "singles_basket",
                         "legs": [leg(1), leg(2)],
                         "singles": singles}]
            booking = {"featured12_singles_basket": {
                "code": "AGGCODE",
                "link": "https://example.test/AGG",
                "reload_exact": True, "legs": [leg(1), leg(2)]}}
            out = emit.emit_board(featured_slips=featured,
                                  booking=booking)
            row = out["rows"][1]
            self.assertIsNone(row["code"], singles)
            self.assertEqual(len(row["subentries"]), 2, singles)
            self.assertEqual(
                out["census"]["planned_booking_calls"], 2, singles)
            emit.validate_emit(out)

    def test_validate_refuses_subentry_alias_leg_tamper(self):
        import copy
        out = emit.emit_board(
            featured_slips=[{"key": "single_pick", "legs": [leg(1)]}],
            adopted_slips={"singles_basket": {
                "legs": [leg(1), leg(2)],
                "singles": [{"legs": [leg(1)]},
                            {"legs": [leg(2)]}]}},
            booking={"featured12_single_pick": {
                "code": "ABC123",
                "link": "https://example.test/ABC123",
                "reload_exact": True, "legs": [leg(1)]}})
        broken = copy.deepcopy(out)
        broken["rows"][49]["subentries"][0]["legs"] = [leg(2)]
        with self.assertRaises(ValueError):
            emit.validate_emit(broken)

    def test_player_shots_hard_named_exception(self):
        native = {"STATS_PLAYER_SHOTS": {"legs": [leg(1)]}}
        booking = {"STATS_PLAYER_SHOTS": {
            "code": "PS1", "link": "https://example.test/PS1",
            "reload_exact": True, "legs": [leg(1)]}}
        out = emit.emit_board(native_slips=native, booking=booking)
        row = out["rows"][26]
        self.assertEqual(row["state"], "named_exception")
        self.assertIsNone(row["code"])


class GroupedBasketTest(unittest.TestCase):
    def test_grouped_single_never_mints_aggregate_code(self):
        featured = [{"key": "singles_basket",
                     "legs": [leg(1), leg(2)],
                     "singles": [{"legs": [leg(1), leg(2)]}]}]
        booking = {"featured12_singles_basket#0": {
            "code": "AGGCODE", "link": "https://example.test/AGG",
            "reload_exact": True, "legs": [leg(1), leg(2)]}}
        out = emit.emit_board(featured_slips=featured,
                              booking=booking)
        row = out["rows"][1]
        self.assertEqual(len(row["subentries"]), 2)
        self.assertTrue(all(s["leg_count"] == 1
                            for s in row["subentries"]))
        self.assertNotIn("AGGCODE", str(out["codes"]))
        self.assertEqual(out["census"]["planned_booking_calls"], 2)

    def test_validate_refuses_stripped_basket_subentries(self):
        import copy
        out = emit.emit_board(
            adopted_slips={"singles_basket": {
                "legs": [leg(1), leg(2)],
                "singles": [{"legs": [leg(1)]},
                            {"legs": [leg(2)]}]}})
        broken = copy.deepcopy(out)
        broken["rows"][49]["subentries"] = []
        broken["codes"][49]["subentries"] = []
        broken["rows"][49]["code"] = "AGGCODE"
        broken["codes"][49]["code"] = "AGGCODE"
        with self.assertRaises(ValueError):
            emit.validate_emit(broken)


class RegistryPinTest(unittest.TestCase):
    def test_validate_refuses_relabelled_basket_row(self):
        import copy
        out = emit.emit_board(
            adopted_slips={"singles_basket": {
                "legs": [leg(1), leg(2)],
                "singles": [{"legs": [leg(1)]},
                            {"legs": [leg(2)]}]}})
        broken = copy.deepcopy(out)
        broken["rows"][49]["source_key"] = "steady_5"
        broken["codes"][49]["source_key"] = "steady_5"
        broken["rows"][49]["subentries"] = []
        broken["codes"][49]["subentries"] = []
        broken["rows"][49]["code"] = "AGGCODE"
        broken["codes"][49]["code"] = "AGGCODE"
        with self.assertRaises(ValueError):
            emit.validate_emit(broken)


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
