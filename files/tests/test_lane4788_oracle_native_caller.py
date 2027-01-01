"""Oracle native booking production caller.

Failing first: before this slice there is no production caller
that binds native legs to the existing booker, journals once,
reloads exact identity and masks unverified codes. These tests
use injected mint/reload seams only; nothing here calls a
bookmaker or mints a real code.
"""
import hashlib
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

if sys.platform == "win32":
    _fcntl = types.ModuleType("fcntl")
    _fcntl.LOCK_EX = 2
    _fcntl.LOCK_NB = 4
    _fcntl.LOCK_UN = 8
    _fcntl.flock = lambda fd, op: None
    sys.modules.setdefault("fcntl", _fcntl)

import booking_journal  # noqa: E402
import booking_links  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import oracle_native_caller as caller  # noqa: E402
import oracle_native_slips as native  # noqa: E402


def leg(i=1, market="Draw No Bet", spec="", outcome="Home",
        odds=1.50, provenance=None):
    row = {
        "eventId": "sr:match:%d" % i,
        "fixture": "H%d v A%d" % (i, i),
        "home": "H%d" % i, "away": "A%d" % i,
        "key": "%s|%s|%s" % (market, spec, outcome),
        "odds": odds,
        "book_as": {"market_name": market, "specifier": spec,
                    "selection_desc": outcome},
        "booking_identity": {"market_name": market,
                             "specifier": spec,
                             "selection_desc": outcome},
    }
    if provenance:
        row["chance_provenance"] = provenance
    return row


def entry(category, legs, name=None, **extra):
    row = {"category": category, "name": name or category,
           "legs": list(legs), "combined_odds": None,
           "empty_reason": None, "booked_surface": False,
           "booking_eligible": False}
    row.update(extra)
    return row


def reload_leg(item, odds=None, market=None, outcome=None,
               specifier=None):
    book = item["book_as"]
    return {"eventId": item["eventId"],
            "market": market or book["market_name"],
            "specifier": (book["specifier"] if specifier is None
                          else specifier),
            "outcome": outcome or book["selection_desc"],
            "odds": item["odds"] if odds is None else odds}


def share_read(legs):
    """Raw share-read response shape resolved through outcomes."""
    selections = []
    outcomes = {}
    for index, item in enumerate(legs):
        eid = item["eventId"]
        mid = str(item.get("market_id") or 100 + index)
        oid = str(item.get("outcome_id") or 1)
        spec = item["book_as"]["specifier"]
        selections.append({"eventId": eid, "marketId": mid,
                           "specifier": spec, "outcomeId": oid})
        ev = outcomes.setdefault(eid, {"eventId": eid, "markets": []})
        ev["markets"].append({
            "id": mid, "name": item["book_as"]["market_name"],
            "specifier": spec,
            "outcomes": [{"id": oid, "desc": item["book_as"]["selection_desc"],
                          "odds": str(item["odds"])}]})
    return {"bizCode": 10000, "data": {
        "ticket": {"selections": selections},
        "outcomes": list(outcomes.values())}}


class TempJournal(unittest.TestCase):
    def journal(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return os.path.join(td.name, "oracle_native_journal.json")


class LabelsTest(unittest.TestCase):
    def test_safe_labels_know_every_native_category(self):
        for key, name in native.DISPLAY.items():
            self.assertEqual(booking_journal.safe_category_label(key), key)
            self.assertEqual(booking_journal.safe_category_label(name), name)


class ClassificationTest(TempJournal):
    def test_former_print_only_mint_empty_never_mints(self):
        # Test-change-reason: Peter, 1 Jan 2027, both rows book
        # with exact reload; empty still never mints, and a mint
        # whose reload proof fails prints no code or link.
        entries = [
            entry("NONSENIOR", [leg(1)]),
            entry("TOP39_PRICE_ONLY", [leg(2)]),
            entry("STATS_CORNERS", [], "no corners qualified"),
        ]
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "NOPE12", "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertEqual(calls, ["NONSENIOR", "TOP39_PRICE_ONLY"])
        self.assertEqual(result["minted"], 2)
        self.assertEqual(result["verified"], 0)
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["NONSENIOR"]["decision"],
                         "reload_failed")
        self.assertEqual(by["TOP39_PRICE_ONLY"]["decision"],
                         "reload_failed")
        self.assertEqual(by["STATS_CORNERS"]["decision"], "empty")
        self.assertTrue(by["STATS_CORNERS"]["reason"])
        for row in result["rows"]:
            self.assertIsNone(row["code"])
            self.assertIsNone(row["loadUrl"])

    def test_mapped_provenance_awaits_a7_and_never_mints(self):
        mapped_leg = leg(1, provenance=caller.MAPPED_PROVENANCE_PREFIX
                         + ", not native stats story chance")
        mapped_entry = entry("STATS_GOALS", [mapped_leg],
                             chance_provenance=caller.MAPPED_PROVENANCE_PREFIX)
        clean = entry("STATS_SHOTS", [leg(2, "Shots on Target",
                                         "total=4.5", "Over", 1.90)])
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            [mapped_entry, clean], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "CLEAN1", "loadUrl": None},
            reload=lambda code: {"legs": [
                reload_leg(leg(2, "Shots on Target", "total=4.5",
                               "Over", 1.90))]})
        self.assertEqual(calls, ["STATS_SHOTS"])
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_GOALS"]["decision"], "awaiting_a7")
        self.assertFalse(by["STATS_GOALS"]["bookable"])
        self.assertIn("A7", by["STATS_GOALS"]["reason"])
        self.assertIsNone(by["STATS_GOALS"]["code"])
        self.assertIsNone(by["STATS_GOALS"]["loadUrl"])
        self.assertEqual(by["STATS_SHOTS"]["decision"], "booked")
        self.assertEqual(by["STATS_SHOTS"]["code"], "CLEAN1")
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 1)

    def test_hostile_entries_hold_by_name_without_mint(self):
        entries = ["not a record", entry("UNKNOWN_KIND", [leg(1)]),
                   entry("STATS_GOALS", [leg(1, odds=0)])]
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "NOPE12", "loadUrl": None})
        self.assertEqual(calls, [])
        self.assertEqual(len(result["rows"]), 3)
        for row in result["rows"]:
            self.assertEqual(row["decision"], "held")
            self.assertIsNone(row["code"])
            self.assertTrue(row["reason"])


class BookingTest(TempJournal):
    def test_specials_exact_book_once_alias_and_reload_proof(self):
        specials = [
            leg(10, "Player Shots On Target", "player=42", "Over 0.5", 2.00),
            leg(11, "Draw No Bet", "", "Home", 1.40),
        ]
        entries = [
            entry("STATS_PLAYER_SHOTS", specials, "Stats: Player shots"),
            entry("STATS_BEST", specials, "Stats Best 40"),
        ]
        minted = []

        def mint(booked_legs, category):
            minted.append((category, booked_legs))
            return {"code": "SPCL12",
                    "loadUrl": "https://evil.example/x?c=ZZZZ"}

        path = self.journal()
        result = caller.book_native_entries(
            entries, path, mint=mint,
            reload=lambda code: share_read(list(reversed(specials))))
        self.assertEqual([c for c, _ in minted], ["STATS_PLAYER_SHOTS"])
        handed = minted[0][1]
        self.assertEqual(handed[0]["market"],
                         "Player Shots On Target")
        self.assertEqual(handed[0]["specifier"], "player=42")
        self.assertEqual(handed[0]["outcome"], "Over 0.5")
        self.assertEqual(handed[0]["odds"], 2.0)
        self.assertNotIn("chance_provenance", handed[0])
        self.assertNotIn("book_as", handed[0])
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["decision"], "booked")
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["code"], "SPCL12")
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["loadUrl"],
                         booking_links.load_url("SPCL12"))
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["bookmaker"],
                         booking_links.BOOKMAKER)
        self.assertEqual(by["STATS_BEST"]["decision"], "alias")
        self.assertEqual(by["STATS_BEST"]["alias_of"], "STATS_PLAYER_SHOTS")
        self.assertEqual(by["STATS_BEST"]["code"], "SPCL12")
        self.assertEqual(by["STATS_BEST"]["loadUrl"],
                         booking_links.load_url("SPCL12"))
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 1)
        doc = booking_journal.load_journal_file(path)
        rec = doc["slips"]["STATS_PLAYER_SHOTS"]
        self.assertEqual(rec["code"], "SPCL12")
        self.assertTrue(rec["verified"])
        self.assertEqual(rec["booked"], 2)
        self.assertEqual(rec["totalOdds"], 2.8)
        self.assertEqual(rec["leg_set_hash"],
                         native_booking.journal_record_for(
                             entries[0], "SPCL12")["leg_set_hash"])
        with open(path, "rb") as fh:
            self.assertEqual(caller.journal_digest(path),
                             hashlib.sha256(fh.read()).hexdigest())
        self.assertIsNone(caller.journal_digest(path + ".absent"))

    def test_reload_mismatch_is_named_and_masks_code(self):
        item = leg(1, "Shots on Target", "total=4.5", "Over", 1.90)
        data = share_read([item])
        data["data"]["outcomes"][0]["markets"][0]["outcomes"][0]["desc"] = "Under"
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_SHOTS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "FAIL12", "loadUrl": None},
            reload=lambda code: data)
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertIsNone(row["loadUrl"])
        self.assertIsNone(row["sportybet_link"])
        self.assertIn("reload", row["reason"])
        rec = booking_journal.load_journal_file(path)["slips"]["STATS_SHOTS"]
        self.assertEqual(rec["code"], "FAIL12")
        self.assertFalse(rec["verified"])
        self.assertTrue(rec["error"])
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 0)
        # Rerun never re-mints and never prints the unverified code.
        again = caller.book_native_entries(
            [entry("STATS_SHOTS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "FAIL12", "loadUrl": None},
            reload=lambda code: data)
        self.assertEqual(calls, ["STATS_SHOTS"])
        self.assertEqual(again["minted"], 0)
        self.assertEqual(again["rows"][0]["decision"], "reload_failed")
        self.assertIsNone(again["rows"][0]["code"])

    def test_odds_drift_never_drops_open_market(self):
        item = leg(1, odds=1.50)
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: {"code": "DRIFT1", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item, odds=1.80)]})
        row = result["rows"][0]
        self.assertEqual(row["decision"], "booked")
        self.assertTrue(row["reload_verified"])
        self.assertEqual(row["code"], "DRIFT1")
        self.assertEqual(len(row["reload_drift"]), 1)
        self.assertEqual(row["reload_drift"][0]["analysed_odds"], 1.50)
        self.assertEqual(row["reload_drift"][0]["reload_odds"], 1.80)
        self.assertTrue(booking_journal.load_journal_file(path)[
            "slips"]["STATS_GOALS"]["verified"])

    def test_special_specifier_mismatch_is_named_exception(self):
        item = leg(1, "Player Shots On Target", "player=42",
                   "Over 0.5", 2.00)
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_PLAYER_SHOTS", [item])], path,
            mint=lambda legs, cat: {"code": "SPEC12", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(
                item, specifier="player=99")]})
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertIn("reload", row["reason"])
        self.assertFalse(booking_journal.load_journal_file(path)[
            "slips"]["STATS_PLAYER_SHOTS"]["verified"])

    def test_ambiguous_mint_hold_and_rerun_blocks(self):
        item = leg(1)
        path = self.journal()
        calls = []

        def boom(legs, cat):
            calls.append("boom")
            raise RuntimeError("timeout after request sent")

        result = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path, mint=boom,
            reload=lambda code: {"legs": []})
        rec = booking_journal.load_journal_file(path)["slips"]["STATS_GOALS"]
        self.assertEqual(rec["status"], "ambiguous")
        self.assertIsNone(rec["code"])
        self.assertEqual(result["rows"][0]["decision"], "mint_ambiguous")
        self.assertIsNone(result["rows"][0]["code"])
        again_calls = []
        again = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: again_calls.append(cat) or {
                "code": "ZZZZ12", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(again_calls, [])
        self.assertEqual(again["minted"], 0)
        self.assertEqual(again["rows"][0]["decision"],
                         "blocked_ambiguous")
        self.assertIsNone(again["rows"][0]["code"])

    def test_mint_no_code_and_invalid_code_never_retry(self):
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1)])], path,
            mint=lambda legs, cat: None,
            reload=lambda code: {"legs": []})
        self.assertEqual(result["rows"][0]["decision"], "mint_failed")
        self.assertIsNone(result["rows"][0]["code"])
        rec = booking_journal.load_journal_file(path)["slips"]["STATS_GOALS"]
        self.assertEqual(rec["status"], "failed")
        # Invalid code shape may still exist server-side -> ambiguous.
        path2 = self.journal()
        bad = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1)])], path2,
            mint=lambda legs, cat: {"code": "bad code!", "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertEqual(bad["rows"][0]["decision"], "mint_ambiguous")
        self.assertIsNone(bad["rows"][0]["code"])
        self.assertEqual(booking_journal.load_journal_file(path2)[
            "slips"]["STATS_GOALS"]["status"], "ambiguous")

    def test_rerun_idempotent_and_reload_rechecked(self):
        item = leg(1)
        entries = [entry("STATS_GOALS", [item])]
        calls = []
        good = lambda code: {"legs": [reload_leg(item)]}  # noqa: E731
        path = self.journal()
        first = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "ONCE22", "loadUrl": None},
            reload=good)
        self.assertEqual(first["verified"], 1)
        second = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "OTHER2", "loadUrl": None},
            reload=good)
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(second["minted"], 0)
        self.assertEqual(second["rows"][0]["decision"], "booked")
        self.assertEqual(second["rows"][0]["code"], "ONCE22")
        third = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "OTHER2", "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(third["minted"], 0)
        self.assertEqual(third["rows"][0]["decision"], "reload_failed")
        self.assertIsNone(third["rows"][0]["code"])
        self.assertEqual(booking_journal.load_journal_file(path)[
            "slips"]["STATS_GOALS"]["code"], "ONCE22")

    def test_corrupt_journal_aborts_before_minting(self):
        path = self.journal()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"slips": {"STATS_GOALS": {
                "status": "booked", "code": None}}}, fh)
        calls = []
        with self.assertRaises(ValueError):
            caller.book_native_entries(
                [entry("STATS_GOALS", [leg(1)])], path,
                mint=lambda legs, cat: calls.append(cat),
                reload=lambda code: {"legs": []})
        self.assertEqual(calls, [])

    def test_tombstone_never_remints(self):
        item = leg(1)
        path = self.journal()
        first = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: {"code": "TOMB12", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(first["verified"], 1)
        doc = booking_journal.load_journal_file(path)
        # Record a cancelled-code tombstone for the same leg set.
        kind = "STATS_GOALS"
        rec = doc["slips"][kind]
        booking_journal.record_cancelled_tombstone(
            path, "TOMB12", kind, "2026-12-29-main-000001-abcd1234",
            rec["leg_set_hash"], reason="test cancellation")
        doc = booking_journal.load_journal_file(path)
        doc["slips"].pop(kind)
        booking_journal.atomic_write_json(path, doc)
        calls = []
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "NEW123", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(calls, [])
        self.assertEqual(result["rows"][0]["decision"], "held")
        self.assertIn("tombstone", result["rows"][0]["reason"])
        self.assertIsNone(result["rows"][0]["code"])


class NormaliserTest(unittest.TestCase):
    def test_raw_share_read_resolves_names_and_odds(self):
        item = leg(1, "Draw No Bet", "", "Home", 1.50)
        legs, err = caller.normalise_reload_legs(share_read([item]))
        self.assertIsNone(err)
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["market"], "Draw No Bet")
        self.assertEqual(legs[0]["outcome"], "Home")
        self.assertEqual(legs[0]["specifier"], "")
        self.assertEqual(legs[0]["odds"], 1.50)
        legs, err = caller.normalise_reload_legs({"bizCode": 40000})
        self.assertEqual(legs, [])
        self.assertIn("share_read_failed", err)
        legs, err = caller.normalise_reload_legs({"legs": [reload_leg(item)]})
        self.assertIsNone(err)
        self.assertEqual(legs[0]["odds"], 1.50)
        legs, err = caller.normalise_reload_legs("junk")
        self.assertEqual(legs, [])
        self.assertTrue(err)

    def test_unresolved_selection_is_kept_not_silently_dropped(self):
        item = leg(1)
        data = share_read([item])
        data["data"]["outcomes"] = []
        legs, err = caller.normalise_reload_legs(data)
        self.assertIsNone(err)
        self.assertEqual(len(legs), 1)
        self.assertIsNone(legs[0]["odds"])
        self.assertIsNone(legs[0]["market"])


class BookerAdapterTest(unittest.TestCase):
    def test_booker_mint_binds_every_leg_then_calls_create_once(self):
        seen = []
        created = []

        def bind(item):
            seen.append(item["eventId"])
            return ({"eventId": item["eventId"], "marketId": "1",
                     "outcomeId": "2", "odds": item["odds"]}, None, {})

        def create(selections):
            created.append(list(selections))
            return {"code": "BOOK12", "loadUrl": None}, {"bizCode": 10000}

        mint = caller.make_booker_mint(bind, create)
        out = mint([leg(1), leg(2)], "STATS_GOALS")
        self.assertEqual(seen, ["sr:match:1", "sr:match:2"])
        self.assertEqual(len(created), 1)
        self.assertEqual(len(created[0]), 2)
        self.assertEqual(out["code"], "BOOK12")

    def test_bind_refusal_raises_before_create_no_silent_drop(self):
        created = []
        bind = lambda item: (None, "BOOK_AS_NOT_OFFERED", {})  # noqa: E731
        create = lambda sels: created.append(sels) or (  # noqa: E731
            {"code": "BAD123", "loadUrl": None}, {"bizCode": 10000})
        mint = caller.make_booker_mint(bind, create)
        with self.assertRaises(ValueError) as ctx:
            mint([leg(1), leg(2)], "STATS_GOALS")
        self.assertIn("BOOK_AS_NOT_OFFERED", str(ctx.exception))
        self.assertEqual(created, [])

    def test_booker_mint_no_code_returns_no_code(self):
        mint = caller.make_booker_mint(
            lambda item: ({"eventId": item["eventId"]}, None, {}),
            lambda sels: (None, {"bizCode": 40000}))
        out = mint([leg(1)], "STATS_GOALS")
        self.assertIsNone(out["code"])


if __name__ == "__main__":
    unittest.main()
