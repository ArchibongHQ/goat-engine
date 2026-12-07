"""Regression tests for book_slips_api.py — F-224.

The main-run booker recorded bound_market_id / bound_market /
bound_outcome / bound_odds per booked leg but never bound_specifier
(or bound_outcome_id). run_checklist.py book-verify (C9 triple check)
compares (bound_market_id, bound_specifier) against the slip leg's
(market_id, specifier); a missing bound_specifier reads as "", so
every non-empty-specifier leg FAILed. The early-pass booker
(book_early_slips.py) records both fields — this booker must too.

The E2/E3 network is stubbed: get_json and post_json are
monkeypatched with canned payloads, so no live call is ever made.
main() is run with --book against a temp run dir.

Run: python3 -m unittest tests.test_book_slips_api -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_book_slips_api():
    path = os.path.join(FILES, "book_slips_api.py")
    spec = importlib.util.spec_from_file_location("book_slips_api", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BSA = load_book_slips_api()


def future_ms(hours=5):
    return int((datetime.now(timezone.utc) + timedelta(hours=hours)).timestamp() * 1000)


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": oid, "desc": desc, "odds": odds}
                         for oid, desc, odds in outcomes]}


EVENTS = {
    "sr:match:1": {"eventId": "sr:match:1", "gameId": "g1",
                   "estimateStartTime": future_ms(), "matchStatus": "Not start",
                   "markets": [market("18", "Over/Under", "total=1.5",
                                      [("o1", "Over 1.5", 1.50),
                                       ("o2", "Under 1.5", 2.50)])]},
    "sr:match:2": {"eventId": "sr:match:2", "gameId": "g2",
                   "estimateStartTime": future_ms(), "matchStatus": "Not start",
                   "markets": [market("1", "1X2", "",
                                      [("o1", "Home", 2.00),
                                       ("o2", "Draw", 3.40),
                                       ("o3", "Away", 3.60)])]},
}


def leg(**kw):
    x = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "market": "Over/Under", "market_id": "18", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.50}
    x.update(kw)
    return x


class BookSlipsApiCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        # main() takes the date from the run-dir basename.
        self.run_dir = os.path.join(self.dir, "2026-12-07")
        os.makedirs(self.run_dir)
        self._saved = (BSA.get_json, BSA.post_json, BSA.time.sleep)
        BSA.time.sleep = lambda s: None
        self._orig_argv = sys.argv
        self.post_calls = {"n": 0}

    def tearDown(self):
        BSA.get_json, BSA.post_json, BSA.time.sleep = self._saved
        sys.argv = self._orig_argv

    def _stub_network(self):
        def get_json(url, retries=3):
            if "pcUpcomingEvents" in url:
                return {"bizCode": 10000,
                        "data": {"totalNum": 2,
                                 "tournaments": [{"name": "Test League",
                                                  "events": [
                                                      {"eventId": "sr:match:1",
                                                       "homeTeamName": "Home FC",
                                                       "awayTeamName": "Away FC",
                                                       "estimateStartTime": future_ms()},
                                                      {"eventId": "sr:match:2",
                                                       "homeTeamName": "Other FC",
                                                       "awayTeamName": "Third FC",
                                                       "estimateStartTime": future_ms()},
                                                  ]}]}}
            if "factsCenter/event" in url:
                for eid, ev in EVENTS.items():
                    if eid.replace(":", "%3A") in url or eid in url:
                        return {"bizCode": 10000, "data": ev}
                return {"bizCode": 10000, "data": {}}
            if "/orders/share/" in url:
                return {"bizCode": 10000,
                        "data": {"ticket": {"selections": [
                            {"eventId": "sr:match:1", "marketId": "18",
                             "specifier": "total=1.5", "outcomeId": "o1"},
                            {"eventId": "sr:match:2", "marketId": "1",
                             "specifier": "", "outcomeId": "o1"}]},
                                  "outcomes": [dict(EVENTS["sr:match:1"]),
                                               dict(EVENTS["sr:match:2"])]}}
            raise AssertionError(f"unexpected GET {url}")

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            n = len(payload["selections"])
            return (200, {"bizCode": 10000,
                          "data": {"shareCode": "TEST01",
                                   "shareURL": "https://x/TEST01",
                                   "ticket": {"selections": [{"id": i}
                                                             for i in range(n)]}}})

        BSA.get_json = get_json
        BSA.post_json = post_json

    def _write_slips(self, slips):
        with open(os.path.join(self.run_dir, "slips.json"), "w") as f:
            json.dump({"slips": slips}, f)

    def _book(self):
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir, "--book"]
        self.assertEqual(BSA.main(), 0)
        with open(os.path.join(self.run_dir, "booking_2026-12-07.json")) as f:
            return json.load(f)

    def test_booked_legs_record_bound_specifier_and_outcome_id(self):
        # F-224: a non-empty-specifier leg must record the specifier
        # it was bound to, and the live outcome id — the C9 triple
        # check compares (bound_market_id, bound_specifier) against
        # the slip leg, and the early-pass booker records both.
        self._stub_network()
        self._write_slips([{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00)]}])
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self.assertIsNone(entry["error"])
        self.assertEqual(entry["booked"], 2)
        self.assertEqual(self.post_calls["n"], 1)
        legs = entry["booked_legs"]
        self.assertEqual(len(legs), 2)
        # Non-empty specifier leg: specifier and outcome id recorded.
        self.assertEqual(legs[0]["bound_market_id"], "18")
        self.assertEqual(legs[0]["bound_specifier"], "total=1.5")
        self.assertEqual(legs[0]["bound_outcome_id"], "o1")
        # Empty-specifier leg: the keys exist and record "" / the id,
        # so the C9 check compares "" against "" instead of a missing key.
        self.assertEqual(legs[1]["bound_market_id"], "1")
        self.assertEqual(legs[1]["bound_specifier"], "")
        self.assertEqual(legs[1]["bound_outcome_id"], "o1")
        # The recorded triple matches the slip leg, as C9 requires.
        with open(os.path.join(self.run_dir, "slips.json")) as f:
            slips = json.load(f)["slips"]
        slip_legs = {l["eventId"]: l for l in slips[0]["legs"]}
        for bl in legs:
            sl = slip_legs[bl["eventId"]]
            self.assertEqual(str(bl["bound_market_id"]), str(sl["market_id"]))
            self.assertEqual(str(bl["bound_specifier"] or ""),
                             str(sl["specifier"] or ""))


if __name__ == "__main__":
    unittest.main()
