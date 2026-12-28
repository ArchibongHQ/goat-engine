"""Oracle native booking: plan, journal and reload resolver.

Lane 4672 slice B, 28 Dec 2026. Native Oracle rows populated
the Oracle way book exact through an injected existing booking
path, a journal records what was minted, and a reload resolver
proves the booked slip identity matches the row identity leg
for leg. Print-only, benchmark, empty, alias and mapped
confidence rows print a reason and carry no code and no link.

Failing first: at the base commit the module does not exist.
"""
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

# Windows host has no fcntl. The journal lock is a no-op stub
# here; Linux CI runs the real flock.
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
import oracle_native_slips as native  # noqa: E402


def _leg(i=1, market="Draw No Bet", spec="", outcome="Home",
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


def _entry(category, legs, name=None, **extra):
    row = {"category": category, "name": name or category,
           "legs": list(legs), "combined_odds": None,
           "empty_reason": None, "booked_surface": False,
           "booking_eligible": False}
    row.update(extra)
    return row


def _reload_leg(leg, odds=None, market=None, outcome=None,
                specifier=None):
    book = leg["book_as"]
    return {"eventId": leg["eventId"],
            "_market_name": market or book["market_name"],
            "specifier": (book["specifier"] if specifier is None
                          else specifier),
            "_outcome_desc": outcome or book["selection_desc"],
            "_odds": leg["odds"] if odds is None else odds}


def _verdict(i, family="double_chance", market="Draw No Bet",
             outcome="Home", odds=1.30, conf=72.0,
             level="Senior", ko="2026-12-28 15:00"):
    return {"verdict": "SELECTION", "arbiter_final": True,
            "eventId": "sr:match:%d" % i, "home": "H%d" % i,
            "away": "A%d" % i, "league": "Ligue 2", "level": level,
            "family": family, "market_family": family,
            "market_id": "11", "odds": odds,
            "confidence_calibrated": conf, "kickoff_wat": ko,
            "thin_data": False, "played_min": 10,
            "data_tier": 1, "story_strength": 0.7,
            "bookAs": {"market_name": market, "specifier": "",
                       "selection_desc": outcome}}


def _mapped_entries():
    verdicts = [_verdict(i, odds=1.30 + i * 0.05,
                         conf=80.0 - i) for i in range(1, 13)]
    verdicts.append(_verdict(
        30, level="Women", odds=1.45, conf=70.0))
    chosen, _ = native.chosen_from_arbiter_finals(verdicts)
    return native.build_native_categories(chosen)


def _native_entries():
    """Simulated native chosen population: no mapped stamp."""
    entries = _mapped_entries()
    for entry in entries:
        for leg in entry["legs"]:
            leg.pop("chance_provenance", None)
    return entries


class _TempJournal:
    def _journal(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return os.path.join(td.name, "oracle_native_journal.json")


class PlanTest(_TempJournal, unittest.TestCase):
    def test_journal_safe_labels_know_every_native_category(self):
        for key, name in native.DISPLAY.items():
            self.assertEqual(booking_journal.safe_category_label(key),
                             key)
            self.assertEqual(
                booking_journal.safe_category_label(name), name)

    def test_plan_classifies_print_only_benchmark_empty_book(self):
        entries = _native_entries()
        plan = native_booking.plan_native_booking(
            entries, generation_id="2026-12-28-main-000001-abcd1234")
        by = {r["category"]: r for r in plan["rows"]}
        self.assertEqual(len(by), 25)
        self.assertEqual(by["NONSENIOR"]["decision"], "print_only")
        self.assertFalse(by["NONSENIOR"]["bookable"])
        self.assertIn("A5", by["NONSENIOR"]["reason"])
        self.assertEqual(by["TOP39_PRICE_ONLY"]["decision"],
                         "benchmark")
        self.assertFalse(by["TOP39_PRICE_ONLY"]["bookable"])
        self.assertIn("benchmark", by["TOP39_PRICE_ONLY"]["reason"])
        self.assertEqual(by["STATS_CORNERS"]["decision"], "empty")
        self.assertTrue(by["STATS_CORNERS"]["reason"])
        for row in plan["rows"]:
            self.assertIsNone(row["code"])
            self.assertIsNone(row["loadUrl"])
        self.assertEqual(by["STATS_BEST"]["decision"], "book")
        self.assertTrue(by["STATS_BEST"]["bookable"])
        self.assertEqual(plan["book_count"],
                         sum(1 for r in plan["rows"]
                             if r["decision"] == "book"))
        self.assertGreater(plan["book_count"], 0)
        # Stats Best 40 covers all twelve senior finals.
        best = next(e for e in entries
                    if e["category"] == "STATS_BEST")
        self.assertEqual(len(best["legs"]), 12)

    def test_mapped_confidence_awaits_a7_and_never_books(self):
        plan = native_booking.plan_native_booking(_mapped_entries())
        self.assertEqual(plan["book_count"], 0)
        for row in plan["rows"]:
            if row["decision"] in ("empty", "print_only",
                                   "benchmark"):
                continue
            self.assertEqual(row["decision"], "awaiting_a7",
                             row["category"])
            self.assertFalse(row["bookable"])
            self.assertIn("A7", row["reason"])
        calls = []
        path = self._journal()
        result = native_booking.book_native_rows(
            _mapped_entries(), path,
            mint=lambda legs, category: calls.append(category),
            reload=lambda code: {"legs": []})
        self.assertEqual(calls, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["verified"], 0)
        for row in result["rows"]:
            self.assertIsNone(row["code"])
            self.assertIsNone(row["loadUrl"])
        self.assertFalse(os.path.exists(path))

    def test_alias_identical_leg_sets_one_code(self):
        legs = [_leg(1, odds=1.40), _leg(2, odds=1.50)]
        entries = [_entry("STATS_BEST", legs, "Stats Best 40"),
                   _entry("STATS_BEST_TOP5", legs,
                          "Stats Best 40 (Top 5)")]
        plan = native_booking.plan_native_booking(entries)
        by = {r["category"]: r for r in plan["rows"]}
        self.assertEqual(by["STATS_BEST"]["decision"], "book")
        self.assertEqual(by["STATS_BEST_TOP5"]["decision"], "alias")
        self.assertEqual(by["STATS_BEST_TOP5"]["alias_of"],
                         "STATS_BEST")
        self.assertFalse(by["STATS_BEST_TOP5"]["bookable"])
        self.assertIn("STATS_BEST",
                      by["STATS_BEST_TOP5"]["reason"])
        minted = []

        def mint(legs_, category):
            minted.append(category)
            return {"code": "ALIAS1", "loadUrl": None}

        path = self._journal()
        result = native_booking.book_native_rows(
            entries, path, mint=mint,
            reload=lambda code: {"legs": [
                _reload_leg(l) for l in legs]})
        self.assertEqual(minted, ["STATS_BEST"])
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_BEST"]["code"], "ALIAS1")
        self.assertEqual(by["STATS_BEST"]["loadUrl"],
                         booking_links.load_url("ALIAS1"))
        self.assertIsNone(by["STATS_BEST_TOP5"]["code"])
        self.assertIsNone(by["STATS_BEST_TOP5"]["loadUrl"])
        self.assertEqual(by["STATS_BEST_TOP5"]["decision"], "alias")

    def test_missing_identity_or_odds_refused_by_name(self):
        bad_identity = _leg(1)
        bad_identity["book_as"] = {"market_name": "Draw No Bet",
                                   "specifier": "",
                                   "selection_desc": ""}
        bad_identity["booking_identity"] = dict(
            bad_identity["book_as"])
        bad_odds = _leg(1, odds=None)
        entries = [_entry("STATS_GOALS", [bad_identity]),
                   _entry("STATS_BTTS", [bad_odds])]
        plan = native_booking.plan_native_booking(entries)
        by = {r["category"]: r for r in plan["rows"]}
        self.assertEqual(by["STATS_GOALS"]["decision"], "refused")
        self.assertIn("outcome", by["STATS_GOALS"]["reason"])
        self.assertEqual(by["STATS_BTTS"]["decision"], "refused")
        self.assertIn("odds", by["STATS_BTTS"]["reason"])
        self.assertEqual(plan["book_count"], 0)


class ResolverTest(unittest.TestCase):
    def test_resolver_proves_identity_leg_for_leg(self):
        legs = [_leg(1, "Over/Under", "total=1.5", "Over 1.5",
                     1.55),
                _leg(2, "Both Teams To Score", "", "Yes", 1.70)]
        payload = {"legs": [_reload_leg(legs[1]),
                            _reload_leg(legs[0])]}
        resolved = native_booking.resolve_reload(
            legs, payload, category="STATS_GOALS")
        self.assertTrue(resolved["ok"], resolved)
        self.assertEqual(resolved["matched"], 2)
        self.assertEqual(resolved["reload_legs"], 2)
        self.assertTrue(all(r["matched"] for r in resolved["legs"]))

    def test_resolver_refuses_substitution_trim_and_odds(self):
        legs = [_leg(1, odds=1.50), _leg(2, outcome="Away",
                                          odds=1.60)]
        wrong = native_booking.resolve_reload(
            legs, {"legs": [_reload_leg(legs[0]),
                            _reload_leg(legs[1],
                                        outcome="Home")]},
            category="STATS_GOALS")
        self.assertFalse(wrong["ok"])
        self.assertEqual(wrong["matched"], 1)
        self.assertTrue(wrong["missing"])
        self.assertTrue(wrong["extra"])
        trimmed = native_booking.resolve_reload(
            legs, {"legs": [_reload_leg(legs[0])]},
            category="STATS_GOALS")
        self.assertFalse(trimmed["ok"])
        self.assertIn("silently trimmed",
                      trimmed["mismatch"].lower())
        alias = native_booking.resolve_reload(
            legs, {"legs": [
                _reload_leg(legs[0], market="Other Market"),
                _reload_leg(legs[1])]},
            category="STATS_GOALS")
        self.assertFalse(alias["ok"])
        self.assertTrue(alias["alias_only"])
        odds = native_booking.resolve_reload(
            legs, {"legs": [
                _reload_leg(legs[0], odds=2.50),
                _reload_leg(legs[1])]},
            category="STATS_GOALS")
        self.assertFalse(odds["ok"])
        self.assertIn("odds", odds["mismatch"].lower())
        self.assertTrue(odds.get("odds_mismatch"))

    def test_share_read_payload_resolves_names_and_odds(self):
        legs = [_leg(1, "Draw No Bet", "", "Home", 1.50)]
        response = {
            "bizCode": 10000,
            "data": {
                "ticket": {"selections": [
                    {"eventId": "sr:match:1", "marketId": "11",
                     "specifier": "", "outcomeId": "1"}]},
                "outcomes": [
                    {"eventId": "sr:match:1", "markets": [
                        {"id": "11", "name": "Draw No Bet",
                         "specifier": "", "outcomes": [
                             {"id": "1", "desc": "Home",
                              "odds": "1.50"}]}]}]}}
        resolved = native_booking.resolve_reload(
            legs, response, category="STATS_GOALS")
        self.assertTrue(resolved["ok"], resolved)
        self.assertEqual(resolved["matched"], 1)
        failed = native_booking.resolve_reload(
            legs, {"bizCode": 40000}, category="STATS_GOALS")
        self.assertFalse(failed["ok"])
        self.assertIn("share", failed["mismatch"].lower())


class BookTest(_TempJournal, unittest.TestCase):
    def test_mint_journals_and_reload_proves_row(self):
        legs = [_leg(1, "Draw No Bet", "", "Home", 1.50),
                _leg(2, "Over/Under", "total=2.5", "Over 2.5",
                     1.80)]
        entries = [_entry("STATS_GOALS", legs)]
        calls = []

        def mint(booked_legs, category):
            calls.append((category, booked_legs))
            return {"code": "ABCD12",
                    "loadUrl": "https://evil.example/x?c=ZZZZ"}

        path = self._journal()
        result = native_booking.book_native_rows(
            entries, path, mint=mint,
            reload=lambda code: {"legs": [
                _reload_leg(l) for l in reversed(legs)]})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "STATS_GOALS")
        # The booking path receives exact bound legs, never
        # provenance stamps.
        self.assertEqual(calls[0][1][0]["bound_market"],
                         "Draw No Bet")
        self.assertEqual(calls[0][1][0]["bound_odds"], 1.50)
        self.assertNotIn("chance_provenance", calls[0][1][0])
        doc = booking_journal.load_journal_file(path)
        entry = doc["slips"]["STATS_GOALS"]
        self.assertEqual(entry["code"], "ABCD12")
        self.assertEqual(entry["loadUrl"],
                         booking_links.load_url("ABCD12"))
        self.assertEqual(entry["booked"], 2)
        self.assertAlmostEqual(entry["totalOdds"], 2.70, places=4)
        self.assertTrue(entry["verified"])
        self.assertEqual(
            entry["leg_set_hash"],
            native_booking.row_leg_set_hash(entries[0]))
        self.assertEqual(
            entry["leg_identity_hash"],
            native_booking.row_leg_identity_hash(entries[0]))
        row = result["rows"][0]
        self.assertEqual(row["decision"], "booked")
        self.assertEqual(row["code"], "ABCD12")
        self.assertEqual(row["loadUrl"],
                         booking_links.load_url("ABCD12"))
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 1)
        with open(path, "rb") as fh:
            import hashlib
            self.assertEqual(
                native_booking.journal_digest(path),
                hashlib.sha256(fh.read()).hexdigest())
        self.assertIsNone(native_booking.journal_digest(
            path + ".absent"))

    def test_reload_failure_keeps_code_in_journal_but_row_blank(self):
        legs = [_leg(1, odds=1.50)]
        entries = [_entry("STATS_GOALS", legs)]
        path = self._journal()
        result = native_booking.book_native_rows(
            entries, path,
            mint=lambda booked_legs, category: {
                "code": "WXYZ9", "loadUrl": None},
            reload=lambda code: {"legs": [
                _reload_leg(legs[0], outcome="Away")]})
        entry = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(entry["code"], "WXYZ9")
        self.assertFalse(entry["verified"])
        self.assertTrue(entry["error"])
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertIsNone(row["loadUrl"])
        self.assertTrue(row["reason"])
        self.assertEqual(result["verified"], 0)

    def test_mint_failure_ambiguous_blocks_retry(self):
        legs = [_leg(1, odds=1.50)]
        entries = [_entry("STATS_GOALS", legs)]
        path = self._journal()

        def boom(booked_legs, category):
            raise RuntimeError("timeout after request sent")

        result = native_booking.book_native_rows(
            entries, path, mint=boom,
            reload=lambda code: {"legs": []})
        entry = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(entry["status"], "ambiguous")
        self.assertIsNone(entry["code"])
        self.assertIsNone(result["rows"][0]["code"])
        self.assertIsNone(result["rows"][0]["loadUrl"])
        calls = []

        def mint(booked_legs, category):
            calls.append(category)
            return {"code": "ZZZZ1", "loadUrl": None}

        again = native_booking.book_native_rows(
            entries, path, mint=mint,
            reload=lambda code: {"legs": [
                _reload_leg(legs[0])]})
        self.assertEqual(calls, [])
        self.assertEqual(again["rows"][0]["decision"],
                         "blocked_ambiguous")
        self.assertEqual(again["minted"], 0)

    def test_rerun_is_idempotent_and_never_remints(self):
        legs = [_leg(1, odds=1.50)]
        entries = [_entry("STATS_GOALS", legs)]
        calls = []

        def mint(booked_legs, category):
            calls.append(category)
            return {"code": "ONCE22", "loadUrl": None}

        path = self._journal()
        good = lambda code: {"legs": [_reload_leg(legs[0])]}  # noqa: E731
        first = native_booking.book_native_rows(
            entries, path, mint=mint, reload=good)
        self.assertEqual(first["verified"], 1)
        second = native_booking.book_native_rows(
            entries, path, mint=mint, reload=good)
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(second["rows"][0]["decision"],
                         "journaled_verified")
        self.assertEqual(second["rows"][0]["code"], "ONCE22")
        self.assertEqual(second["rows"][0]["loadUrl"],
                         booking_links.load_url("ONCE22"))
        self.assertEqual(second["minted"], 0)
        # Without a verified journal entry the reload resolver runs
        # again; a failing reload un-verifies the row but never
        # re-mints the code.
        doc = booking_journal.load_journal_file(path)
        doc["slips"]["STATS_GOALS"]["verified"] = False
        booking_journal.atomic_write_json(path, doc)
        third = native_booking.book_native_rows(
            entries, path, mint=mint,
            reload=lambda code: {"legs": []})
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(third["rows"][0]["decision"],
                         "reload_failed")
        self.assertIsNone(third["rows"][0]["code"])
        self.assertEqual(third["minted"], 0)
        entry = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(entry["code"], "ONCE22")
        self.assertFalse(entry["verified"])

    def test_corrupt_journal_aborts_before_minting(self):
        path = self._journal()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"slips": {"STATS_GOALS": {
                "status": "booked", "code": None}}}, fh)
        calls = []
        with self.assertRaises(ValueError):
            native_booking.book_native_rows(
                [_entry("STATS_GOALS", [_leg(1)])], path,
                mint=lambda legs, category: calls.append(category),
                reload=lambda code: {"legs": []})
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
