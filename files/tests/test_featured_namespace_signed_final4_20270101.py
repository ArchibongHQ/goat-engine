"""Featured namespace identity and Signed Final 4, 1 Jan 2027.

Failing-first packet tests from NAMESPACE-CLAIM-1029.md and
SIGNED-FINAL-4-BUILD-1027.md. Signed Final 4 is a coordinator
decision under Peter delegation, reversible by Peter in exact
words. Feeling Lucky is WhatsApp only and never a board row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import featured12_builder as f  # noqa: E402
from test_featured12_prd_20261229 import leg, leg3, NOW  # noqa: E402

SOURCE_KEYS = ["single_pick", "singles_basket", "3_odds", "double_pick",
               "steady_5", "consensus_8", "value_six", "goal_rush",
               "xg_edge_6", "halves_tempo_6", "lottery_ticket",
               "signed_final_4"]
COLLIDING = ["single_pick", "singles_basket", "steady_5", "goal_rush",
             "lottery_ticket"]


def with_fillers(legs):
    # Unsigned higher-probability fillers take earlier accumulator
    # overlap first, so signed legs reach slot 12 lawfully.
    fillers = signed_legs(8, prob=.75, odds=1.50)
    for i, filler in enumerate(fillers):
        filler["event_id"] = "sr:match:%d" % (100 + i)
        filler["league"] = "FL%d" % i
        filler["is_signed_arbiter"] = False
        filler["sharp_record"] = dict(
            filler["sharp_record"], event_id=filler["event_id"])
    return legs + fillers


def slot12(board):
    return board["slips"][11]


def signed_legs(n=8, prob=.72, odds=1.50):
    # Distinct leagues and families so league and family caps pass.
    fams = [("totals over 1.5", "Over/Under", "Over 1.5"),
            ("double chance", "Double Chance", "Home or Draw"),
            ("draw no bet", "Draw No Bet", "Home"),
            ("btts yes", "Both Teams to Score", "Yes"),
            ("1x2", "1X2", "Home"),
            ("team totals over 0.5", "Team Total", "Over 0.5"),
            ("totals over 2.5", "Over/Under", "Over 2.5"),
            ("1h over 0.5", "1st Half Total", "Over 0.5")]
    legs = []
    for i in range(n):
        fam, market, outcome = fams[i % len(fams)]
        rec = {"event_id": "sr:match:%d" % i, "provider": "oddspapi",
               "bookmaker": "pinnacle",
               "captured_at": "2026-12-29T19:45:00+01:00",
               "kickoff": "2026-12-29T20:00:00+01:00", "market": market,
               "specifier": "", "active": True,
               "outcomes": {outcome: 1.45, "Other": 2.80},
               "declared_partition": [outcome, "Other"],
               "target_outcome": outcome}
        legs.append(leg(i, prob, odds, league="SL%d" % i, family=fam,
                        market=market, outcome=outcome, sharp_record=rec))
    return legs


class NamespaceIdentity(unittest.TestCase):
    def test_twelve_rows_carry_identity_in_order(self):
        board = f.build_featured12([], NOW)
        self.assertEqual([s["source_key"] for s in board["slips"]],
                         SOURCE_KEYS)
        self.assertEqual([s["row_id"] for s in board["slips"]],
                         ["featured12_" + k for k in SOURCE_KEYS])
        self.assertEqual([s["slot"] for s in board["slips"]],
                         list(range(1, 13)))
        self.assertTrue(all(s["section"] == "featured12"
                            for s in board["slips"]))
        self.assertEqual(board["presentation_order"],
                         ["featured12_" + k for k in SOURCE_KEYS])

    def test_colliding_rows_distinct_from_adopted(self):
        board = f.build_featured12([], NOW)
        featured_ids = {s["row_id"] for s in board["slips"]}
        for key in COLLIDING:
            self.assertIn("featured12_" + key, featured_ids)
            identity, refusal = f.resolve_identity(key)
            self.assertIsNone(identity)
            self.assertEqual(refusal, "BARE_COLLIDING_SLUG_REFUSED")
            identity, refusal = f.resolve_identity(key, section="featured12")
            self.assertIsNone(refusal)
            self.assertEqual(identity["row_id"], "featured12_" + key)
            identity, refusal = f.resolve_identity("featured12_" + key)
            self.assertIsNone(refusal)
            self.assertEqual(identity["source_key"], key)

    def test_slot4_double_pick_and_steady2_untouched(self):
        board = f.build_featured12([], NOW)
        self.assertEqual(board["slips"][3]["row_id"],
                         "featured12_double_pick")
        identity, refusal = f.resolve_identity("double_pick")
        self.assertIsNone(identity)
        self.assertEqual(refusal, "RETIRED_CATEGORY_REFUSED")
        self.assertNotIn("steady_2", SOURCE_KEYS)

    def test_feeling_lucky_refused_every_form(self):
        for value in ("feeling_lucky", "feeling_lucky_whatsapp",
                      "featured12_feeling_lucky",
                      "featured12_feeling_lucky_whatsapp",
                      "Feeling Lucky", "Feeling Lucky (WhatsApp)"):
            identity, refusal = f.resolve_identity(value,
                                                   section="featured12")
            self.assertIsNone(identity, value)
            self.assertEqual(refusal, "FEELING_LUCKY_BOARD_REFUSED", value)
        board = f.build_featured12(signed_legs(), NOW)
        self.assertNotIn("feeling", str(board["presentation_order"]))
        self.assertNotIn("Feeling Lucky", board["presentation_html"])

    def test_duplicate_and_mismatched_identity_refused(self):
        rows = [dict(s) for s in f.build_featured12([], NOW)["slips"]]
        self.assertIsNone(f.validate_identity_rows(rows))
        dup = rows + [dict(rows[0])]
        self.assertEqual(f.validate_identity_rows(dup),
                         "DUPLICATE_ROW_ID_REFUSED")
        bad = [dict(s) for s in rows]
        bad[11]["slot"] = 3
        self.assertEqual(f.validate_identity_rows(bad),
                         "ROW_IDENTITY_MISMATCH_REFUSED")
        bare = [dict(s) for s in rows]
        bare[0] = {"key": "single_pick", "status": "EMPTY"}
        self.assertEqual(f.validate_identity_rows(bare),
                         "BARE_COLLIDING_SLUG_REFUSED")

    def test_withheld_replay_zero_codes(self):
        board = f.build_featured12([], NOW)
        calls = []
        booked = f.book_featured12(
            board, lambda leg_: {"odds": 1.5},
            lambda chunk: calls.append(chunk) or "CODE01", now=NOW)
        self.assertEqual(calls, [])
        self.assertEqual(booked["booking_codes"], [])
        self.assertTrue(all(s["booking_code"] is None
                            for s in booked["slips"]))


class SignedFinal4(unittest.TestCase):
    def test_definition_tuple_exact(self):
        spec = f.SPEC["signed_final_4"]
        self.assertEqual(spec[1], "Signed Final 4")
        self.assertEqual(spec[2:12],
                         ("accumulator", 3, 4, 4, 1.45, 1.85, 3.00,
                          11.50, 0.03, 0.60))
        self.assertEqual(spec[12]["tier"], 1)
        self.assertTrue(spec[12]["signed"])
        self.assertEqual(spec[12]["league"], 1)
        # Family fraction of target 4 gives a cap of exactly one.
        self.assertEqual(int(4 * spec[12]["family"]), 1)
        self.assertEqual(spec[12]["rank"], ("prob", "ev"))

    def test_four_lawful_legs_book_at_target(self):
        board = f.build_featured12(signed_legs(8), NOW)
        row = slot12(board)
        self.assertEqual(row["row_id"], "featured12_signed_final_4")
        self.assertEqual(row["status"], "BOOKED")
        self.assertEqual(row["legs_count"], 4)
        self.assertTrue(3.00 <= row["combined_odds"] <= 11.50)
        self.assertTrue(all(l["is_signed_arbiter"] for l in row["legs"]))

    def test_three_legs_ship_short_renamed_never_padded(self):
        # Only three legs pass the signed fence.
        board = f.build_featured12(with_fillers(signed_legs(3)), NOW)
        row = slot12(board)
        self.assertEqual(row["status"], "SHORT_SHIPPED")
        self.assertEqual(row["legs_count"], 3)
        self.assertIn("never padded", row["shortfall_reason"])
        self.assertIn("Signed Final 4 (3/4 legs shipped)",
                      board["presentation_html"])

    def test_two_legs_lawful_empty_no_code_no_alias(self):
        board = f.build_featured12(with_fillers(signed_legs(2)), NOW)
        row = slot12(board)
        self.assertEqual(row["status"], "EMPTY")
        self.assertEqual(row["legs"], [])
        self.assertIsNone(row["booking_code"])
        self.assertIn("below minimum legs 2/3", row["shortfall_reason"])

    def test_fences_refuse_by_name(self):
        cases = [
            (dict(is_signed_arbiter=False), "SIGNED_ARBITER_REQUIRED"),
            (dict(data_tier=2), "DATA_TIER"),
        ]
        for kw, code in cases:
            legs = [leg(70 + i, .72, 1.50, league="F%d" % i, **kw)
                    for i in range(6)]
            board = f.build_featured12(legs, NOW)
            self.assertEqual(slot12(board)["status"], "EMPTY", code)
            self.assertIn(code, [r["rejection_code"] for r in
                                 board["rejected_audit_log"]
                                 if r["category"] ==
                                 "featured12_signed_final_4"], code)
        # Odds band and floors, one refusal each.
        for prob, odds, code in ((.72, 1.44, "LEG_ODDS_BAND"),
                                 (.72, 1.86, "LEG_ODDS_BAND"),
                                 (.686, 1.50, "MIN_EV"),
                                 (.59, 1.80, "MIN_PROB")):
            # Direct category fence: earlier rows may consume the
            # pool first, so the named refusal is pinned at the
            # fence itself, with the build staying empty beside it.
            leg_ = f.normalize(signed_legs(1, prob=prob, odds=odds)[0])
            self.assertEqual(
                f._cat_reject(leg_, f.SPEC["signed_final_4"], {}), code)
            board = f.build_featured12(
                with_fillers(signed_legs(6, prob=prob, odds=odds)), NOW)
            self.assertEqual(slot12(board)["status"], "EMPTY", code)

    def test_league_and_family_caps(self):
        legs = signed_legs(8)
        for leg_ in legs:
            leg_["league"] = "SAME"
        board = f.build_featured12(legs, NOW)
        self.assertLessEqual(slot12(board)["legs_count"], 1)
        legs = signed_legs(8)
        for leg_ in legs:
            leg_["family"] = "totals over 1.5"
        board = f.build_featured12(legs, NOW)
        self.assertLessEqual(slot12(board)["legs_count"], 1)

    def test_ranking_probability_then_ev_deterministic(self):
        legs = signed_legs(8)
        legs[0]["model_prob"] = .76
        legs[1]["model_prob"] = .74
        first = slot12(f.build_featured12(with_fillers(legs), NOW))
        second = slot12(f.build_featured12(with_fillers(legs), NOW))
        self.assertEqual([l["event_id"] for l in first["legs"]],
                         [l["event_id"] for l in second["legs"]])
        probs = [l["model_prob"] for l in first["legs"]]
        self.assertEqual(probs, sorted(probs, reverse=True))

    def test_rebind_reruns_category_fences(self):
        board = f.build_featured12(signed_legs(8), NOW)
        row = slot12(board)
        self.assertEqual(row["status"], "BOOKED")
        # Live odds drift above the 1.85 band on every leg: the row
        # must empty by name, never book outside its definition.
        live = {l["event_id"]: {"odds": 1.90} for l in row["legs"]}
        rebound = f.rebind_featured(row, live, NOW)
        self.assertEqual(rebound["status"], "EMPTY")
        self.assertFalse(rebound["booking_eligible"])
        # Drift below the plus 3 percent EV floor while staying
        # positive also drops the leg.
        live = {l["event_id"]: {"odds": 1.46} for l in row["legs"]}
        for leg_ in row["legs"]:
            leg_["model_prob"] = .70
        rebound = f.rebind_featured(row, live, NOW)
        self.assertEqual(rebound["status"], "EMPTY")

    def test_alias_identical_set_mints_once(self):
        board = f.build_featured12(signed_legs(8), NOW)
        # Force slot 12 legs identical to an earlier booked row set
        # by copying the earlier row legs into a synthetic board.
        twin = dict(slot12(board))
        earlier = dict(twin)
        earlier.update(key="steady_5", row_id="featured12_steady_5",
                       source_key="steady_5", slot=5, name="Steady 5")
        twin["legs"] = [dict(l) for l in earlier["legs"]]
        twin["legs_count"] = 4
        twin["status"] = "BOOKED"
        twin["booking_eligible"] = True
        board["slips"] = [earlier, twin]
        calls = []

        def mint(chunk):
            calls.append(chunk)
            return "C%05d" % len(calls)

        booked = f.book_featured12(
            board, lambda leg_: {"odds": leg_["bookie_odds"]}, mint,
            now=NOW)
        self.assertEqual(len(calls), 1)
        self.assertEqual(booked["slips"][1]["booking_code"],
                         booked["slips"][0]["booking_code"])
        self.assertEqual(booked["slips"][1]["alias_of"],
                         earlier["row_id"])
        self.assertEqual(booked["slips"][1]["primary_state"], "alias")

    def test_forged_feeling_lucky_slip_mints_and_renders_nothing(self):
        board = f.build_featured12(signed_legs(8), NOW)
        forged = dict(slot12(board))
        forged.update(key="feeling_lucky_whatsapp",
                      row_id="featured12_feeling_lucky_whatsapp",
                      source_key="feeling_lucky_whatsapp",
                      name="Feeling Lucky (WhatsApp)",
                      status="BOOKED", booking_eligible=True)
        board["slips"] = [forged]
        calls = []
        booked = f.book_featured12(
            board, lambda leg_: {"odds": leg_["bookie_odds"]},
            lambda chunk: calls.append(chunk) or "LUCKY1", now=NOW,
            link_builder=lambda code: "https://example.invalid/" + code)
        self.assertEqual(calls, [])
        self.assertIsNone(booked["slips"][0]["booking_code"])
        self.assertNotIn("LUCKY1", booked["presentation_html"])
        self.assertNotIn("Feeling Lucky", booked["presentation_html"])


class ReviewBlockers(unittest.TestCase):
    """Fresh and security review blockers at head 7df7ab13."""

    def test_key_name_category_mismatch_refuses(self):
        board = f.build_featured12(with_fillers(signed_legs(4)), NOW)
        row = dict(slot12(board))
        row.update(key="lottery_ticket", name="Lottery Ticket (Priority)")
        identity, refusal = f._slip_identity(row)
        self.assertEqual(refusal, "ROW_IDENTITY_MISMATCH_REFUSED")
        row = dict(slot12(board), category="feeling_lucky_whatsapp")
        identity, refusal = f._slip_identity(row)
        self.assertEqual(refusal, "FEELING_LUCKY_BOARD_REFUSED")
        row = dict(slot12(board), name="Feeling Lucky WhatsApp!")
        identity, refusal = f._slip_identity(row)
        self.assertEqual(refusal, "FEELING_LUCKY_BOARD_REFUSED")

    def test_row_id_wrong_section_refuses(self):
        identity, refusal = f.resolve_identity(
            "featured12_steady_5", section="adopted51")
        self.assertIsNone(identity)
        self.assertEqual(refusal, "ROW_IDENTITY_MISMATCH_REFUSED")

    def test_duplicate_row_id_books_once_refuses_second(self):
        board = f.build_featured12(with_fillers(signed_legs(8)), NOW)
        twin = dict(slot12(board))
        board["slips"] = board["slips"] + [twin]
        calls = []
        booked = f.book_featured12(
            board, lambda l: {"odds": l["bookie_odds"]},
            lambda chunk: calls.append(chunk) or "C%05d" % len(calls), now=NOW)
        rows = [s for s in booked["slips"]
                if s.get("row_id") == "featured12_signed_final_4"]
        self.assertEqual(rows[0]["primary_state"], "bookable")
        self.assertEqual(rows[1]["primary_state"], "named_exception")
        self.assertEqual(rows[1]["shortfall_reason"],
                         "DUPLICATE_ROW_ID_REFUSED")
        self.assertIsNone(rows[1]["booking_code"])

    def test_render_drops_refused_and_escapes_count_rebuilds_link(self):
        board = f.build_featured12(with_fillers(signed_legs(4)), NOW)
        row = slot12(board)
        row.update(status="BOOKED", booking_code="ABC123", primary_state="bookable", booking_reload_exact=True,
                   legs_count="<script>x</script>",
                   sportybet_link="https://evil.example/ABC123")
        forged = {"key": "feeling_lucky_whatsapp", "status": "BOOKED",
                  "booking_code": "LUCKY1", "booking_reload_exact": True, "legs": row["legs"]}
        html = f.render_featured12_html(
            {"generation_id": "g1", "slips": [row, forged],
             "reload_records": [{"category": row["row_id"],
               "code": "ABC123", "generation_id": "g1",
               "booking_reload_exact": True, "legs": row["legs"]}],
             "rejected_audit_log": []})
        self.assertNotIn("<script>", html)
        self.assertNotIn("evil.example", html)
        self.assertNotIn("LUCKY1", html)
        self.assertEqual(html.count('class="featured-slip"'), 1)
        self.assertIn("shareCode=ABC123", html)

    def test_rebind_caps_max_drops_duplicate_event_bad_fields(self):
        board = f.build_featured12(with_fillers(signed_legs(8)), NOW)
        row = dict(slot12(board))
        extra = [dict(l) for l in row["legs"]]
        row["legs"] = row["legs"] + extra
        live = {l["event_id"]: {"odds": l["bookie_odds"]}
                for l in row["legs"]}
        rebound = f.rebind_featured(row, live, NOW)
        self.assertLessEqual(rebound["legs_count"], 4)
        self.assertEqual(len({l["event_id"] for l in rebound["legs"]}),
                         rebound["legs_count"])
        bad = dict(slot12(board))
        bad["legs"] = [dict(l, model_prob=1.5) for l in bad["legs"]]
        self.assertEqual(f.rebind_featured(bad, live, NOW)["status"],
                         "EMPTY")
        bad2 = dict(slot12(board))
        bad2["legs"] = [dict(l, is_signed_arbiter="false")
                        for l in bad2["legs"]]
        self.assertEqual(f.rebind_featured(bad2, live, NOW)["status"],
                         "EMPTY")

    def test_mint_reuse_and_failure_named_exception(self):
        board = f.build_featured12(with_fillers(signed_legs(8)), NOW)
        booked = f.book_featured12(
            board, lambda l: {"odds": l["bookie_odds"]},
            lambda chunk: "SAME01", now=NOW)
        coded = [s for s in booked["slips"] if s.get("booking_code")]
        self.assertEqual(len({s["booking_code"] for s in coded}), 1)
        self.assertTrue(any(
            s["primary_state"] == "named_exception"
            and s["shortfall_reason"] == "MINT_CODE_REUSE_REFUSED"
            for s in booked["slips"]))
        board = f.build_featured12(with_fillers(signed_legs(8)), NOW)
        booked = f.book_featured12(
            board, lambda l: {"odds": l["bookie_odds"]},
            lambda chunk: None, now=NOW)
        self.assertFalse(any(s.get("booking_code")
                             for s in booked["slips"]))
        self.assertTrue(any(
            s["primary_state"] == "named_exception"
            and s["shortfall_reason"] == "MINT_FAILED_REFUSED"
            for s in booked["slips"]))

    def test_booking_tail_past_cap_refused_cleared(self):
        board = f.build_featured12(with_fillers(signed_legs(4)), NOW)
        forged = [{"key": "feeling_lucky_whatsapp", "status": "BOOKED",
                   "booking_code": "LUCKY1", "booking_reload_exact": True,
                   "sportybet_link": "https://evil.example/LUCKY1",
                   "legs": []} for _ in range(25)]
        board["slips"] = board["slips"] + forged
        booked = f.book_featured12(
            board, lambda l: {"odds": l["bookie_odds"]},
            lambda chunk: "ABC123", now=NOW)
        tail = booked["slips"][32:]
        self.assertTrue(tail)
        for row in tail:
            self.assertIsNone(row["booking_code"])
            self.assertIsNone(row["sportybet_link"])
            self.assertEqual(row["primary_state"], "named_exception")

    def test_validate_unhashable_row_id_refuses(self):
        self.assertEqual(
            f.validate_identity_rows([{"row_id": ["x"]}]),
            "ROW_IDENTITY_MISMATCH_REFUSED")

    def test_render_code_only_on_booked_rows(self):
        board = f.build_featured12(with_fillers(signed_legs(4)), NOW)
        row = slot12(board)
        row.update(status="EMPTY", primary_state="lawful_empty",
                   booking_code="ABC123")
        html = f.render_featured12_html(
            {"slips": [row], "rejected_audit_log": []})
        self.assertNotIn("ABC123", html)
        self.assertNotIn("shareCode", html)


    def test_round13_python_proof_type_and_render_completeness(self):
        board = f.build_featured12(with_fillers(signed_legs(4)), NOW)
        row = slot12(board)
        row.update(status="BOOKED", booking_code="ABC123",
                   primary_state="bookable", booking_reload_exact=True)
        record_legs = [dict(leg, specifier=2.5) for leg in row["legs"]]
        row["legs"] = [dict(leg, specifier="2.5") for leg in row["legs"]]
        proof_board = {"generation_id": "g1", "slips": [row]}
        f.apply_reload_proof(proof_board, [{
            "category": row["row_id"], "code": "ABC123",
            "generation_id": "g1", "booking_reload_exact": True,
            "legs": record_legs}])
        self.assertFalse(row["booking_reload_exact"])
        row["legs"] = [dict(leg, specifier="2.5", bookie_odds=None,
                            odds=None, event_id="")
                       for leg in row["legs"]]
        html = f.render_featured12_html({
            "generation_id": "g1", "slips": [row],
            "reload_records": [{
                "category": row["row_id"], "code": "ABC123",
                "generation_id": "g1", "booking_reload_exact": True,
                "legs": row["legs"]}],
            "rejected_audit_log": []})
        self.assertNotIn("shareCode=ABC123", html)
        deep = {"key": "signed_final_4"}
        cursor = deep
        for _ in range(13):
            cursor["deep"] = {}
            cursor = cursor["deep"]
        cursor["note"] = "Feeling Lucky"
        self.assertEqual(f._slip_identity(deep)[1],
                         "FEELING_LUCKY_BOARD_REFUSED")

    def test_round36_leg_text_binds_to_reload_identity_not_shape(self):
        # Honest club spellings render their proved code because
        # the reload record proves the exact leg tuple; fixture
        # text the record does not prove, and a single-token
        # fixture, render no code.
        def render(fixture, record_fixture=None):
            leg_row = {"fixture": fixture, "market": "Over",
                       "outcome": "Yes", "specifier": "1.5",
                       "bookie_odds": 1.9, "event_id": "sr:match:1"}
            record_leg = dict(
                leg_row, fixture=record_fixture or fixture)
            slip = {"key": "single_pick",
                    "row_id": "featured12_single_pick",
                    "section": "featured12", "slot": 1,
                    "source_key": "single_pick",
                    "name": "Single Pick (Anchor)",
                    "status": "BOOKED", "primary_state": "bookable",
                    "booking_code": "ABC123", "legs": [leg_row]}
            return f.render_featured12_html({
                "generation_id": "g1", "slips": [slip],
                "reload_records": [{
                    "category": "featured12_single_pick",
                    "code": "ABC123", "generation_id": "g1",
                    "booking_reload_exact": True,
                    "legs": [record_leg]}],
                "rejected_audit_log": []})
        self.assertIn("shareCode=ABC123",
                      render("BAYERN v DORTMUND"))
        self.assertIn("shareCode=ABC123",
                      render("GOLDEN Arrows v CASTLE"))
        self.assertNotIn("shareCode=ABC123",
                         render("BAN v ANA", "A v B"))
        self.assertNotIn("shareCode=ABC123", render("TEST09"))


if __name__ == "__main__":
    unittest.main()
