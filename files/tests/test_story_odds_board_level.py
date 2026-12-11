"""Board-level story-odds test (FIX_PLAN §2(g) regression test).

§2(g) required: "a board-level test asserting every story pick's odds
equal the book's odds for that market within rounding, on every day's
story_verdicts.json". The synthetic tests in test_story_fix_stage1.py
never covered a real board, so the BTTS origin defect shipped: the
inventory indexer matched "No Draw Both Teams To Score Y/N" (a harder
market) by substring and never matched the plain "GG/NG" the engine
books, so BTTS story legs originated at the No-Draw price (ratios up
to 1.36x on 11 Dec 2026) and only the §2(g) guard corrected them.

Fixture: fixtures/story_board_2026-12-11.json — the real 11 Dec 2026
board, trimmed: every verdict's selection + odds_check from
story_verdicts.json, and per event only the selection's book market
(selection outcome) plus the BTTS spellings (Yes/No) from events.json.

Two assertions:
  1. Shipped odds: every story pick's odds equal the book odds for
     that market within rounding (the §2(g) board-level assertion).
  2. Origin odds: re-indexing each event's inventory sources the BTTS
     leg from the plain GG/NG / BTTS / Both Teams To Score market —
     never the No-Draw variant — and yields no BTTS source at all when
     no plain market is offered. This is the assertion that fails on
     the unfixed indexer (origin ratio != 1.0) and passes once the
     indexer matches the plain market by exact name, mirroring the
     Draw No Bet Option E tightening.
"""
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", os.path.join(PARENT, "story_selector.py"))

FIXTURE = os.path.join(HERE, "fixtures", "story_board_2026-12-11.json")
PLAIN_BTTS_NAMES = ("GG/NG", "BTTS", "Both Teams To Score")
NO_DRAW_BTTS_NAME = "No Draw Both Teams To Score Y/N"


def _board():
    with open(FIXTURE, encoding="utf-8") as fh:
        doc = json.load(fh)
    events = {e["eventId"]: e for e in doc["events"]}
    return doc, events


def _plain_btts_outcomes(event):
    for mk in (event.get("odds") or {}).get("markets") or []:
        if mk.get("name") in PLAIN_BTTS_NAMES:
            return mk.get("outcomes") or {}
    return None


class TestBoardStoryOdds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.events = _board()

    def test_fixture_is_the_real_11dec_board(self):
        self.assertEqual(self.doc["run_date"], "2026-12-11")
        self.assertEqual(len(self.doc["verdicts"]), 172)
        btts = [v for v in self.doc["verdicts"]
                if (v.get("selection") or {}).get("market") == "BTTS"]
        self.assertEqual(len(btts), 4)
        corrected = [v for v in self.doc["verdicts"]
                     if (v.get("odds_check") or {}).get("corrected")]
        self.assertEqual(len(corrected), 3)

    def test_every_story_pick_odds_equal_book_odds(self):
        checked = 0
        unverified = []
        for verdict in self.doc["verdicts"]:
            sel = verdict["selection"]
            event = self.events[verdict["eventId"]]
            book = ss.book_odds_for_leg(event, sel)
            if book is None:
                unverified.append(verdict["eventId"])
                continue
            checked += 1
            self.assertAlmostEqual(
                sel["odds"], book, delta=0.01,
                msg="story pick odds != book odds for %s %s %s"
                    % (verdict["eventId"], sel.get("market"),
                       sel.get("outcome")))
        self.assertGreater(checked, 150)
        # The one pick with no live book price is recorded as such,
        # never silently priced from another market.
        self.assertEqual(unverified, ["sr:match:74735348"])

    def test_btts_origin_is_plain_market_not_no_draw_variant(self):
        sourced = unsourced = 0
        for verdict in self.doc["verdicts"]:
            event = self.events[verdict["eventId"]]
            plain = _plain_btts_outcomes(event)
            idx = ss.index_inventory(event)
            if plain is None:
                unsourced += 1
                self.assertIsNone(
                    idx.get("btts"),
                    "no plain BTTS market offered for %s, but the "
                    "indexer sourced %r (the No-Draw variant must "
                    "never source the BTTS leg)"
                    % (verdict["eventId"], idx.get("btts")))
            else:
                sourced += 1
                self.assertIsNotNone(
                    idx.get("btts"),
                    "plain BTTS market offered for %s but the indexer "
                    "did not source it" % verdict["eventId"])
                self.assertAlmostEqual(idx["btts"]["Yes"], plain["Yes"],
                                       delta=0.01)
                self.assertAlmostEqual(idx["btts"]["No"], plain["No"],
                                       delta=0.01)
        self.assertGreater(sourced, 100)
        self.assertGreater(unsourced, 0)

    def test_corrected_btts_picks_now_originate_at_book_price(self):
        # The three picks the §2(g) guard corrected on 11 Dec 2026
        # (origin ratios 1.362 / 1.240 / 1.195): the indexer must now
        # source the book price directly, so the guard finds nothing
        # to correct (origin ratio 1.0).
        for verdict in self.doc["verdicts"]:
            oc = verdict.get("odds_check") or {}
            if not oc.get("corrected"):
                continue
            self.assertEqual(verdict["selection"]["market"], "BTTS")
            idx = ss.index_inventory(self.events[verdict["eventId"]])
            self.assertAlmostEqual(idx["btts"]["Yes"], oc["book_odds"],
                                   delta=0.01,
                                   msg=verdict["eventId"])
            self.assertNotAlmostEqual(idx["btts"]["Yes"],
                                      oc["story_odds"], delta=0.01,
                                      msg=verdict["eventId"])


class TestBttsIndexerExactNames(unittest.TestCase):
    def _event(self, markets):
        return {"eventId": "sr:match:1",
                "odds": {"markets": [
                    {"name": name, "status": 0, "outcomes": outcomes}
                    for name, outcomes in markets]}}

    def test_no_draw_variant_never_overwrites_plain_market(self):
        for markets in (
                [("GG/NG", {"Yes": 1.49, "No": 2.45}),
                 (NO_DRAW_BTTS_NAME, {"Yes": 1.78, "No": 1.92})],
                [(NO_DRAW_BTTS_NAME, {"Yes": 1.78, "No": 1.92}),
                 ("GG/NG", {"Yes": 1.49, "No": 2.45})]):
            idx = ss.index_inventory(self._event(markets))
            self.assertEqual(idx["btts"], {"Yes": 1.49, "No": 2.45})

    def test_plain_spellings_match(self):
        for name in PLAIN_BTTS_NAMES:
            idx = ss.index_inventory(
                self._event([(name, {"Yes": 1.80, "No": 2.00})]))
            self.assertEqual(idx["btts"], {"Yes": 1.80, "No": 2.00},
                             name)

    def test_no_draw_only_means_no_btts_source(self):
        idx = ss.index_inventory(self._event(
            [(NO_DRAW_BTTS_NAME, {"Yes": 2.18, "No": 1.56})]))
        self.assertIsNone(idx["btts"])


class TestBatch6LowVarBasis(unittest.TestCase):
    def test_batch6_lowvar_fallback_uses_p_win_basis(self):
        # analyze_batch6.py has no __main__ guard (importing executes
        # it), so this reads the source, as the other batch6 tests do.
        # score()'s raw_pct argument is the LowVar legacy fallback
        # basis: it must be conf_raw (P(win) for DC/DNB, as batch4 /
        # batch5 pass), not c['raw'] (the DC union / DNB push-adjusted
        # probability).
        with open(os.path.join(PARENT, "analyze_batch6.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("score(ce, conf, data, conf_raw, news", src)
        self.assertNotIn("score(ce, conf, data, c['raw'], news", src)


if __name__ == "__main__":
    unittest.main()
