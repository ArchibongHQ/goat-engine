"""Lane 4788 plus 4819, 4844, 4861, 4869, 4888, 4909, 4921 fixes.

Slice B of the 51 order. Test-change-reason: Peter ruled
1 Jan 2027 all twenty five native entries book with exact
reload, superseding A5 print-only and benchmark never books. A code is claimed only when the journal leg
set hash matches the current legs exactly and reload legs match the
same identity set. Nothing here mints a code or calls a bookmaker.
"""
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

import booking_journal  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import oracle_native_slips as native  # noqa: E402


def leg(event="E1", market="Shots on Target", specifier="total=4.5",
        outcome="Over", odds=1.9):
    return {
        "eventId": event,
        "fixture": "Home v Away",
        "key": "%s|%s|%s" % (market, specifier, outcome),
        "odds": odds,
        "book_as": {"market_name": market, "specifier": specifier,
                    "selection_desc": outcome},
    }


def entry(kind, legs, reason=None):
    # Genuine native entries always carry a state label;
    # unlabelled entries refuse since 2 Jan 2027 review.
    # A bookable entry carries booking_eligible true from
    # the builder; false beside bookable refuses since
    # the same review.
    return {"category": kind, "name": native.DISPLAY.get(kind, kind),
            "state": "bookable",
            "legs": legs, "empty_reason": reason,
            "booked_surface": False, "booking_eligible": True}


class VocabularyTests(unittest.TestCase):
    def test_twenty_four_eligible_player_named_exception(self):
        self.assertEqual(len(native.DISPLAY), 25)
        self.assertEqual(len(native_booking.BOOKING_ELIGIBLE), 24)
        self.assertNotIn("STATS_PLAYER_SHOTS",
                         native_booking.BOOKING_ELIGIBLE)
        self.assertIn("NONSENIOR", native_booking.BOOKING_ELIGIBLE)
        self.assertIn("TOP39_PRICE_ONLY",
                      native_booking.BOOKING_ELIGIBLE)
        self.assertEqual(native_booking.PRINT_ONLY, {})
        self.assertIn("STATS_SHOTS", native_booking.BOOKING_ELIGIBLE)


class ResolverTests(unittest.TestCase):
    def test_specials_entry_ready_to_book_exact_identity(self):
        rows = native_booking.resolve_native_booking(
            [entry("STATS_SHOTS", [leg()])], {"slips": {}})
        self.assertEqual(rows[0]["state"], "ready_to_book")
        self.assertIsNone(rows[0]["code"])
        self.assertIsNone(rows[0]["sportybet_link"])
        self.assertEqual(rows[0]["leg_identities"],
                         [["E1", "Shots on Target", "total=4.5",
                           "Over"]])

    def test_journal_plus_exact_reload_books_verified_with_link(self):
        shots = entry("STATS_SHOTS", [leg(), leg("E2", odds=2.1)])
        record = native_booking.journal_record_for(shots, "ABC123")
        journal = {"slips": {"STATS_SHOTS": record}}
        reload_legs = {"ABC123": [
            {"eventId": "E2", "market": "Shots on Target",
             "specifier": "total=4.5", "outcome": "Over",
             "odds": 2.05},
            {"eventId": "E1", "market": "Shots on Target",
             "specifier": "total=4.5", "outcome": "Over",
             "odds": 1.95}]}
        rows = native_booking.resolve_native_booking(
            [shots], journal, reload_legs=reload_legs)
        self.assertEqual(rows[0]["state"], "booked_verified")
        self.assertEqual(rows[0]["code"], "ABC123")
        self.assertEqual(
            rows[0]["sportybet_link"],
            "https://www.sportybet.com/ng/?shareCode=ABC123")
        self.assertTrue(rows[0]["reload_verified"])
        # Odds drift on reload is recorded, never a drop.
        self.assertEqual(len(rows[0]["reload_drift"]), 2)

    def test_former_print_only_book_verified_exact_reload(self):
        for kind in ("NONSENIOR", "TOP39_PRICE_ONLY"):
            planted = entry(kind, [leg()])
            native_booking.journal_record_for(planted, "ABC123")
            journal = {"slips": {kind: {
                "status": "booked", "code": "ABC123", "booked": 1,
                "totalOdds": 1.9,
                "leg_set_hash": booking_journal.leg_set_hash(
                    [native_booking.journal_leg(leg())], kind)}}}
            rows = native_booking.resolve_native_booking(
                [planted], journal,
                reload_legs={"ABC123": [leg()]})
            self.assertEqual(rows[0]["state"], "booked_verified", kind)
            self.assertEqual(rows[0]["code"], "ABC123", kind)
            self.assertIn("ABC123", rows[0]["sportybet_link"], kind)

    def test_hash_mismatch_and_tombstone_and_corrupt_hold(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        other = entry("STATS_SHOTS", [leg("E9")])
        rows = native_booking.resolve_native_booking(
            [other], {"slips": {"STATS_SHOTS": record}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertIsNone(rows[0]["code"])

        journal = {"slips": {},
                   "cancelled_tombstones": [{
                       "code_hash": booking_journal.code_hash("ZZZ999"),
                       "category": "STATS_SHOTS",
                       "generation_id": None,
                       "leg_set_hash": booking_journal.leg_set_hash(
                           [native_booking.journal_leg(leg())],
                           "STATS_SHOTS"),
                       "cancelled_at_utc":
                           "2026-12-28T05:00:00+00:00",
                       "reason": "cancelled in test"}]}
        rows = native_booking.resolve_native_booking([shots], journal)
        self.assertEqual(rows[0]["state"], "held")
        self.assertIn("tombstone", rows[0]["reason"])

        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": {"status": "booked"}}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertIsNone(rows[0]["code"])

    def test_identical_sets_alias_to_one_code(self):
        best = entry("STATS_BEST", [leg()])
        top20 = entry("STATS_TOP20", [leg()])
        record = native_booking.journal_record_for(best, "ABC123")
        rows = native_booking.resolve_native_booking(
            [best, top20], {"slips": {"STATS_BEST": record}},
            reload_legs={"ABC123": [leg()]})
        self.assertEqual(rows[0]["state"], "booked_verified")
        self.assertEqual(rows[1]["state"], "alias")
        self.assertEqual(rows[1]["alias_of"], "STATS_BEST")
        self.assertEqual(rows[1]["code"], "ABC123")

    def test_reload_mismatch_unverified_named(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}},
            reload_legs={"ABC123": [leg("E7")]})
        self.assertEqual(rows[0]["state"], "booked_unverified")
        self.assertFalse(rows[0]["reload_verified"])
        self.assertIn("reload", rows[0]["reason"])

    def test_banned_missing_identity_and_unknown_kind_hold(self):
        banned = entry("STATS_GOALS", [leg(
            market="Over/Under", specifier="total=2.5",
            outcome="Under")])
        rows = native_booking.resolve_native_booking(
            [banned], {"slips": {}})
        self.assertEqual(rows[0]["state"], "held")

        missing = entry("STATS_SHOTS", [{"eventId": "E1",
                                         "odds": 1.9}])
        rows = native_booking.resolve_native_booking(
            [missing], {"slips": {}})
        self.assertEqual(rows[0]["state"], "held")

        rows = native_booking.resolve_native_booking(
            [entry("SECRET999", [leg()])], {"slips": {}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertNotIn("SECRET999", rows[0]["reason"])
        self.assertIsNone(rows[0]["code"])

    def test_empty_and_forged_link_rebuilt(self):
        rows = native_booking.resolve_native_booking(
            [entry("STATS_CARDS", [], "no qualified legs")],
            {"slips": {}})
        self.assertEqual(rows[0]["state"], "empty")
        self.assertEqual(rows[0]["reason"], "no qualified legs")

        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        record["loadUrl"] = "https://evil.example/?shareCode=ABC123"
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}},
            reload_legs={"ABC123": [leg()]})
        self.assertEqual(
            rows[0]["sportybet_link"],
            "https://www.sportybet.com/ng/?shareCode=ABC123")

    def test_journal_record_validates_in_existing_schema(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(
            shots, "ABC123", reload_verified=True)
        checked = booking_journal.validate_journal_entry(
            "STATS_SHOTS", dict(record))
        self.assertEqual(checked["code"], "ABC123")
        self.assertTrue(checked["verified"])
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(shots, "bad code!")
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(
                entry("STATS_SHOTS", []), "ABC123")


class Lane4819FixTests(unittest.TestCase):
    """Lane 4807 probe shapes: fail closed, never crash."""

    def test_verified_flag_alone_never_verifies(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(
            shots, "ABC123", reload_verified=True)
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}})
        self.assertEqual(rows[0]["state"], "booked_unverified")
        self.assertFalse(rows[0]["reload_verified"])

    def test_alias_never_hides_honest_second_code(self):
        shots = entry("STATS_SHOTS", [leg()])
        goals = entry("STATS_GOALS", [leg()])
        bad = native_booking.journal_record_for(
            entry("STATS_SHOTS", [leg("E9")]), "ABC123")
        good = native_booking.journal_record_for(goals, "XYZ789")
        journal = {"slips": {"STATS_SHOTS": bad,
                             "STATS_GOALS": good}}
        rows = native_booking.resolve_native_booking(
            [shots, goals], journal,
            reload_legs={"XYZ789": [leg()]})
        self.assertEqual(rows[0]["state"], "held")
        self.assertEqual(rows[1]["state"], "booked_verified")
        self.assertEqual(rows[1]["code"], "XYZ789")

    def test_ready_first_aliases_to_booked_second(self):
        shots = entry("STATS_SHOTS", [leg()])
        goals = entry("STATS_GOALS", [leg()])
        good = native_booking.journal_record_for(goals, "XYZ789")
        rows = native_booking.resolve_native_booking(
            [shots, goals], {"slips": {"STATS_GOALS": good}},
            reload_legs={"XYZ789": [leg()]})
        self.assertEqual(rows[0]["state"], "alias")
        self.assertEqual(rows[0]["code"], "XYZ789")
        self.assertEqual(rows[1]["state"], "booked_verified")

    def test_duplicate_codes_and_tombstone_group_hold(self):
        shots = entry("STATS_SHOTS", [leg()])
        goals = entry("STATS_GOALS", [leg()])
        journal = {"slips": {
            "STATS_SHOTS": native_booking.journal_record_for(
                shots, "ABC123"),
            "STATS_GOALS": native_booking.journal_record_for(
                goals, "XYZ789")}}
        rows = native_booking.resolve_native_booking(
            [shots, goals], journal,
            reload_legs={"ABC123": [leg()], "XYZ789": [leg()]})
        self.assertEqual(rows[0]["code"], "ABC123")
        self.assertEqual(rows[1]["state"], "held")
        self.assertIsNone(rows[1]["code"])

        journal = {"slips": {}, "cancelled_tombstones": [{
            "code_hash": booking_journal.code_hash("ZZZ999"),
            "category": "STATS_GOALS", "generation_id": None,
            "leg_set_hash": booking_journal.leg_set_hash(
                [native_booking.journal_leg(leg())], "STATS_GOALS"),
            "cancelled_at_utc": "2026-12-28T05:00:00+00:00",
            "reason": "cancelled in test"}]}
        rows = native_booking.resolve_native_booking(
            [shots, goals], journal)
        self.assertEqual([r["state"] for r in rows],
                         ["held", "held"])
        self.assertIsNone(rows[0]["code"])

    def test_record_category_and_requested_mismatch_hold(self):
        shots = entry("STATS_SHOTS", [leg()])
        for change in ({"category": "STATS_GOALS"},
                       {"requested": 5}):
            record = native_booking.journal_record_for(
                shots, "ABC123")
            record.update(change)
            rows = native_booking.resolve_native_booking(
                [shots], {"slips": {"STATS_SHOTS": record}},
                reload_legs={"ABC123": [leg()]})
            self.assertEqual(rows[0]["state"], "held", change)
            self.assertIsNone(rows[0]["code"], change)

    def test_hostile_shapes_hold_never_crash(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        journal = {"slips": {"STATS_SHOTS": record}}
        rows = native_booking.resolve_native_booking(
            [shots], journal, reload_legs={"ABC123": 123})
        self.assertEqual(rows[0]["state"], "booked_unverified")
        rows = native_booking.resolve_native_booking(
            [{"category": "STATS_SHOTS", "legs": 123}], {})
        self.assertEqual(rows[0]["state"], "held")
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(["x"], "ABC123")
        odd = leg()
        odd["book_as"] = "x"
        odd["market"] = "Shots on Target"
        odd["outcome"] = "Over"
        odd["specifier"] = "total=4.5"
        odd["home"] = 123
        odd["away"] = ["x"]
        rows = native_booking.resolve_native_booking(
            [entry("STATS_SHOTS", [odd])], {})
        self.assertEqual(rows[0]["state"], "ready_to_book")

    def test_markup_never_echoed_in_reasons(self):
        rows = native_booking.resolve_native_booking(
            [entry("STATS_CARDS", [],
                   "<script>alert(1)</script>")], {})
        self.assertNotIn("<script>", rows[0]["reason"])
        banned = entry("STATS_GOALS", [leg(
            market="<script>Over/Under</script>",
            specifier="total=2.5", outcome="Under")])
        rows = native_booking.resolve_native_booking([banned], {})
        self.assertEqual(rows[0]["state"], "held")
        self.assertNotIn("<script>", rows[0]["reason"])



class Lane4844FixTwoTests(unittest.TestCase):
    """Lane 4838 probe shapes: fail closed, never crash."""

    def test_non_text_category_holds_and_builder_refuses(self):
        for kind in (["STATS_SHOTS"], {"x": 1}, 7, b"STATS_SHOTS"):
            rows = native_booking.resolve_native_booking(
                [{"category": kind, "legs": [leg()]}], {})
            self.assertEqual(rows[0]["state"], "held", kind)
            self.assertIsNone(rows[0]["category"], kind)
            self.assertIsNone(rows[0]["code"], kind)
            with self.assertRaises(ValueError):
                native_booking.journal_record_for(
                    {"category": kind, "legs": [leg()]}, "ABC123")

    def test_non_scalar_specifier_never_invents_identity(self):
        for specifier in (["<script>"], {"x": 1}, True, float("nan")):
            odd = leg()
            odd["book_as"] = dict(odd["book_as"], specifier=specifier)
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [odd])], {})
            self.assertEqual(rows[0]["state"], "held", specifier)
            self.assertIsNone(rows[0]["code"], specifier)
            self.assertNotIn("<script>", rows[0]["reason"])

    def test_ready_twin_held_beside_corrupt_or_codeless_journal(self):
        shots = entry("STATS_SHOTS", [leg()])
        goals = entry("STATS_GOALS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        codeless = dict(record)
        codeless.pop("code")
        for journal in ({"slips": {"STATS_SHOTS": "corrupt"}},
                        {"slips": {"STATS_SHOTS": codeless}}):
            rows = native_booking.resolve_native_booking(
                [shots, goals], journal)
            self.assertEqual([r["state"] for r in rows],
                             ["held", "held"], journal)
            self.assertIsNone(rows[1]["code"], journal)
            self.assertIn("identical leg set", rows[1]["reason"])

    def test_corrupt_containers_and_entries_hold_named(self):
        shots = entry("STATS_SHOTS", [leg()])
        for journal in ("corrupt", {"slips": "corrupt"},
                        {"slips": None}):
            rows = native_booking.resolve_native_booking(
                [shots], journal)
            self.assertEqual(rows[0]["state"], "held", journal)
            self.assertIsNone(rows[0]["code"], journal)
            self.assertIn("corrupt", rows[0]["reason"], journal)
        for entries in ("STATS_SHOTS", 123, {"category": "x"}):
            rows = native_booking.resolve_native_booking(entries, {})
            self.assertEqual(len(rows), 1, entries)
            self.assertEqual(rows[0]["state"], "held", entries)
            self.assertIsNone(rows[0]["code"], entries)

class Lane4861FixThreeTests(unittest.TestCase):
    """Lane 4854 probe shapes: fail closed, never crash."""

    def test_non_text_identity_never_invents_identity(self):
        cases = []
        odd = leg(); odd["book_as"] = dict(odd["book_as"], market_name=["Shots"]); cases.append(odd)
        odd = leg(); odd["book_as"] = dict(odd["book_as"], selection_desc={"a": 1}); cases.append(odd)
        odd = leg(); odd["eventId"] = ["E1"]; cases.append(odd)
        odd = leg(); odd["book_as"] = dict(odd["book_as"], market_name=True); cases.append(odd)
        odd = leg(); odd["eventId"] = 10 ** 5000; cases.append(odd)
        odd = leg(); odd["book_as"] = dict(odd["book_as"], specifier=10 ** 5000); cases.append(odd)
        for odd in cases:
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [odd])], {})
            self.assertEqual(rows[0]["state"], "held")
            self.assertIsNone(rows[0]["code"])
            self.assertEqual(rows[0]["leg_identities"], [])
            with self.assertRaises(ValueError):
                native_booking.journal_record_for(
                    entry("STATS_SHOTS", [odd]), "ABC123")

    def test_huge_odds_hold_never_crash(self):
        for odds in (10 ** 5000, float("inf"), "9" * 5000):
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [leg(odds=odds)])], {})
            self.assertEqual(rows[0]["state"], "held", type(odds))
            self.assertIsNone(rows[0]["code"])

    def test_ready_twin_held_beside_hash_matched_mismatch(self):
        shots = entry("STATS_SHOTS", [leg()])
        fouls = entry("STATS_CORNERS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        for bad in (dict(record, booked=7),
                    dict(record, category="STATS_CARDS"),
                    dict(record, requested=7)):
            rows = native_booking.resolve_native_booking(
                [shots, fouls], {"slips": {"STATS_SHOTS": bad}})
            self.assertEqual([r["state"] for r in rows],
                             ["held", "held"], bad)
            self.assertIsNone(rows[1]["code"])
            self.assertIn("identical leg set", rows[1]["reason"])

    def test_hash_mismatch_different_set_twin_stays_ready(self):
        shots = entry("STATS_SHOTS", [leg()])
        fouls = entry("STATS_CORNERS", [leg()])
        other = native_booking.journal_record_for(
            entry("STATS_SHOTS", [leg("E9")]), "ABC123")
        rows = native_booking.resolve_native_booking(
            [shots, fouls], {"slips": {"STATS_SHOTS": other}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertEqual(rows[1]["state"], "ready_to_book")

class Lane4869FixFourTests(unittest.TestCase):
    """Lane 4866 probe shapes: hostile dunders and key bound."""

    def test_hostile_equality_and_length_hold_never_crash(self):
        class Boom:
            def __eq__(self, other):
                raise RuntimeError("boom")
            def __bool__(self):
                return True
        class BoomStr(str):
            def __len__(self):
                raise RuntimeError("boomlen")
        cases = []
        odd = leg(); odd["book_as"] = dict(odd["book_as"], market_name=Boom()); cases.append(odd)
        odd = leg(); odd["book_as"] = dict(odd["book_as"], selection_desc=Boom()); cases.append(odd)
        odd = leg(); odd["eventId"] = Boom(); cases.append(odd)
        odd = leg(); odd["book_as"] = dict(odd["book_as"], market_name=BoomStr("Shots")); cases.append(odd)
        odd = leg(); odd["eventId"] = BoomStr("E1"); cases.append(odd)
        odd = leg(); odd["book_as"] = dict(odd["book_as"], specifier=BoomStr("total=4.5")); cases.append(odd)
        for odd in cases:
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [odd])], {})
            self.assertEqual(rows[0]["state"], "held")
            self.assertIsNone(rows[0]["code"])
            self.assertEqual(rows[0]["leg_identities"], [])
            with self.assertRaises(ValueError):
                native_booking.journal_record_for(
                    entry("STATS_SHOTS", [odd]), "ABC123")

    def test_reload_hostile_leg_unverified_never_crash(self):
        class Boom:
            def __eq__(self, other):
                raise RuntimeError("boom")
            def __bool__(self):
                return True
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        bad = leg(); bad["book_as"] = dict(bad["book_as"], market_name=Boom())
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}},
            reload_legs={"ABC123": [bad]})
        self.assertEqual(rows[0]["state"], "booked_unverified")
        self.assertFalse(rows[0]["reload_verified"])

    def test_key_fallback_obeys_identity_bound(self):
        big = "M" * 300
        for key in (big + "|total=4.5|Over",
                    "Shots|total=4.5|" + "O" * 300,
                    "Shots|" + "s" * 300 + "|Over"):
            odd = {"eventId": "E1", "odds": 1.9, "key": key}
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [odd])], {})
            self.assertEqual(rows[0]["state"], "held", key[:20])
            self.assertIsNone(rows[0]["code"])
            self.assertEqual(rows[0]["leg_identities"], [])
            with self.assertRaises(ValueError):
                native_booking.journal_record_for(
                    entry("STATS_SHOTS", [odd]), "ABC123")
        honest = {"eventId": "E1", "odds": 1.9,
                  "key": "Shots on Target|total=4.5|Over"}
        rows = native_booking.resolve_native_booking(
            [entry("STATS_SHOTS", [honest])], {})
        self.assertEqual(rows[0]["state"], "ready_to_book")


class Lane4888FixFiveTests(unittest.TestCase):
    """Lane 4884 probe shapes: journal category, key splice."""

    def test_journal_hostile_category_holds_never_crash(self):
        class Boom:
            def __eq__(self, other):
                raise RuntimeError("boom")
            def __bool__(self):
                return True
            def __hash__(self):
                raise RuntimeError("boomhash")
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        for bad_category in (Boom(), ["STATS_SHOTS"], 7):
            bad = dict(record, category=bad_category)
            rows = native_booking.resolve_native_booking(
                [shots], {"slips": {"STATS_SHOTS": bad}})
            self.assertEqual(rows[0]["state"], "held")
            self.assertIsNone(rows[0]["code"])
            self.assertIsNone(rows[0]["sportybet_link"])

    def test_key_fallback_never_splices_identity_sources(self):
        cases = [
            {"eventId": "E1", "odds": 1.9, "market": "Corners",
             "key": "Shots|total=9.5|Over"},
            {"eventId": "E1", "odds": 1.9, "outcome": "Under",
             "key": "Shots|total=9.5|Over"},
            {"eventId": "E1", "odds": 1.9, "specifier": "total=1.5",
             "key": "Shots|total=9.5|Over"},
        ]
        for odd in cases:
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [odd])], {})
            self.assertEqual(rows[0]["state"], "held", odd)
            self.assertIsNone(rows[0]["code"])
            self.assertEqual(rows[0]["leg_identities"], [])
            with self.assertRaises(ValueError):
                native_booking.journal_record_for(
                    entry("STATS_SHOTS", [odd]), "ABC123")

    def test_key_fallback_agreeing_parts_still_fill(self):
        agreeing = [
            {"eventId": "E1", "odds": 1.9,
             "market": "Shots on Target",
             "key": "Shots on Target|total=4.5|Over"},
            {"eventId": "E1", "odds": 1.9, "outcome": "Over",
             "specifier": "total=4.5",
             "key": "Shots on Target|total=4.5|Over"},
            {"eventId": "E1", "odds": 1.9,
             "key": "Shots on Target|total=4.5|Over"},
        ]
        for odd in agreeing:
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [odd])], {})
            self.assertEqual(rows[0]["state"], "ready_to_book", odd)
            self.assertEqual(
                rows[0]["leg_identities"],
                [["E1", "Shots on Target", "total=4.5", "Over"]])


class Lane4909SecurityFixTests(unittest.TestCase):
    """Lane 4903 probe shapes: bounds, finite odds, reason text."""

    def test_leg_cap_holds_entry_and_builder(self):
        over = entry("STATS_SHOTS",
                     [leg("E%d" % i) for i in range(51)])
        rows = native_booking.resolve_native_booking([over], {})
        self.assertEqual(rows[0]["state"], "held")
        self.assertIn("50", rows[0]["reason"])
        self.assertIsNone(rows[0]["code"])
        self.assertEqual(rows[0]["leg_identities"], [])
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(over, "ABC123")
        at_cap = entry("STATS_SHOTS",
                       [leg("E%d" % i) for i in range(50)])
        rows = native_booking.resolve_native_booking([at_cap], {})
        self.assertEqual(rows[0]["state"], "ready_to_book")
        self.assertEqual(rows[0]["legs"], 50)

    def test_entries_bound_and_duplicate_kind_hold(self):
        shots = entry("STATS_SHOTS", [leg()])
        rows = native_booking.resolve_native_booking(
            [shots, entry("STATS_SHOTS", [leg("E2")])], {})
        self.assertEqual(rows[0]["state"], "ready_to_book")
        self.assertEqual(rows[1]["state"], "held")
        self.assertIn("duplicate", rows[1]["reason"])
        self.assertIsNone(rows[1]["code"])
        many = [entry(kind, []) for kind in native.DISPLAY]
        many.append(entry("STATS_SHOTS", [leg()]))
        rows = native_booking.resolve_native_booking(many, {})
        self.assertEqual(len(rows), 26)
        self.assertEqual(rows[25]["state"], "held")
        self.assertIn("25", rows[25]["reason"])
        self.assertIsNone(rows[25]["code"])
        self.assertEqual(rows[25]["leg_identities"], [])

    def test_reload_leg_cap_unverified_named(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        reload_legs = {"ABC123": [leg("E%d" % i)
                                  for i in range(51)]}
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}},
            reload_legs=reload_legs)
        self.assertEqual(rows[0]["state"], "booked_unverified")
        self.assertFalse(rows[0]["reload_verified"])
        self.assertIn("50", rows[0]["reason"])

    def test_combined_odds_overflow_refuses(self):
        # Lane 4903 shape: sixty legs at odds 1,000,000 wrote
        # totalOdds infinity. The leg cap refuses it now.
        huge = entry("STATS_SHOTS",
                     [leg("E%d" % i, odds=1000000)
                      for i in range(60)])
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(huge, "ABC123")
        rows = native_booking.resolve_native_booking([huge], {})
        self.assertEqual(rows[0]["state"], "held")
        self.assertIsNone(rows[0]["code"])
        # At the cap the product stays finite and the record
        # passes the journal validator it will be read by.
        at_cap = entry("STATS_SHOTS",
                       [leg("E%d" % i, odds=1000000)
                        for i in range(50)])
        record = native_booking.journal_record_for(
            at_cap, "ABC123")
        self.assertTrue(record["totalOdds"] > 0)
        self.assertEqual(
            record["totalOdds"], record["totalOdds"])
        booking_journal.validate_journal_entry(
            "STATS_SHOTS", dict(record))

    def test_reason_format_characters_fall_back(self):
        fallback = "no qualified legs; short and honest, no code"
        for bad in ("thin \u202e day", "thin\u2028day",
                    "thin\x00day", "thin\u200bday",
                    "thin\u2066day", "thin\u00adday"):
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [], reason=bad)], {})
            self.assertEqual(rows[0]["state"], "empty", repr(bad))
            self.assertEqual(rows[0]["reason"], fallback, repr(bad))
        rows = native_booking.resolve_native_booking(
            [entry("STATS_SHOTS", [],
                   reason="no qualified legs today")], {})
        self.assertEqual(rows[0]["reason"],
                         "no qualified legs today")


class Lane4921SecurityFix2Tests(unittest.TestCase):
    """Lane 4916 probe shapes: bounded output, ignorable text."""

    def test_entries_flood_output_bounded_no_code(self):
        shots = entry("STATS_SHOTS", [leg()])
        # 26 entries: 25 kinds plus one excess row naming count.
        many = [entry(kind, []) for kind in native.DISPLAY]
        many.append(entry("STATS_SHOTS", [leg()]))
        rows = native_booking.resolve_native_booking(many, {})
        self.assertEqual(len(rows), 26)
        self.assertEqual(rows[25]["state"], "held")
        self.assertIn("25", rows[25]["reason"])
        self.assertIn("1 excess", rows[25]["reason"])
        self.assertIsNone(rows[25]["code"])
        self.assertIsNone(rows[25]["sportybet_link"])
        # Duplicate flood: output stays bounded, excess named
        # once, never one held row per excess entry.
        for total in (5000, 200000):
            rows = native_booking.resolve_native_booking(
                [shots] * total, {})
            self.assertLessEqual(len(rows), 26, total)
            self.assertEqual(rows[0]["state"], "ready_to_book")
            self.assertIn("%d excess" % (total - 25),
                          rows[-1]["reason"])
            self.assertEqual(rows[-1]["state"], "held")
            for row in rows[1:]:
                self.assertIsNone(row["code"], total)
                self.assertIsNone(row["sportybet_link"], total)

    def test_reason_default_ignorable_falls_back(self):
        fallback = "no qualified legs; short and honest, no code"
        for bad in ("thin\u034fday", "thin\ufe0fday",
                    "thin\u17b4day", "thin\U000e0100day",
                    "thin\u17b5day", "thin\u180bday",
                    "thin\ufe00day", "thin\u115fday",
                    "thin\u3164day", "thin\uffa0day"):
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [], reason=bad)], {})
            self.assertEqual(rows[0]["state"], "empty", repr(bad))
            self.assertEqual(rows[0]["reason"], fallback, repr(bad))
        # Honest combining accents stay lawful, decomposed and
        # precomposed alike.
        for good in ("cafe\u0301 thin day", "café thin day"):
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [], reason=good)], {})
            self.assertEqual(rows[0]["reason"], good, repr(good))


class Lane5936EmptyReasonCodeTests(unittest.TestCase):
    """Lane 5935 blocker: empty_reason must never print a code."""

    def test_code_shaped_empty_reason_falls_back(self):
        fallback = "no qualified legs; short and honest, no code"
        for bad in ("ABC123", "Code ABC123 here", "AB CD 12",
                    "no legs ABC123 today"):
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [], reason=bad)], {})
            self.assertEqual(rows[0]["state"], "empty", repr(bad))
            self.assertEqual(rows[0]["reason"], fallback, repr(bad))
            self.assertIsNone(rows[0]["code"], repr(bad))
            self.assertIsNone(rows[0]["sportybet_link"], repr(bad))

    def test_honest_empty_reason_stays_printed(self):
        for good in ("no qualified legs today",
                     "thin day, 3 legs short",
                     "Top 20 thin today"):
            rows = native_booking.resolve_native_booking(
                [entry("STATS_SHOTS", [], reason=good)], {})
            self.assertEqual(rows[0]["reason"], good, repr(good))


if __name__ == "__main__":
    unittest.main()
