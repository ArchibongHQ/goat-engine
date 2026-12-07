"""Golden test for the D6 asian_totals label + the H merge-mapping fix.

Landed 7 Dec 2026 (closeout/market-unlock), adapted from the staged
5 Dec merge-fix golden (21/21). F-228 adaptation (7 Dec 2026,
decisions slice): the D6 label lives in evaluated_families only —
normalise_verdict records a whole-line Over/Under selection as
market_family "totals" with a correction note, and a verdict carrying
market_family "asian_totals" is STILL a cut-family problem.

Arms:
  A. D6 label: the whole-line subset of the match Over/Under market is
     reported as asian_totals; .5 lines stay totals.
  B. D6 scope: half totals, team totals and the Early Goals variant are
     NOT relabelled.
  C. Merge-mapping fix: the 21 dual-mapped names map to
     cards_shots_fouls_offsides, not halves.
  D. Merge acceptance (F-228): normalise_verdict derives "totals" for
     a whole-line selection (D6 label in the correction note, never as
     the selection's family), still rejects asian_totals as a recorded
     market_family on any market, and still rejects a cut cards family.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import goat_merge as gm  # noqa: E402


class TestGoldenAsianTotals(unittest.TestCase):
    def test_d6_whole_lines_are_asian_totals(self):
        for outcome in ("Over 1", "Over 2", "Over 3", "Over 4",
                        "Under 1", "Under 2", "Under 3", "Under 4"):
            self.assertEqual(
                gm._infer_family("Over/Under", outcome), "asian_totals",
                "Over/Under %r" % outcome)

    def test_d6_half_lines_stay_totals(self):
        for outcome in ("Over 0.5", "Over 1.5", "Over 2.5", "Over 3.5",
                        "Under 0.5", "Under 1.5", "Under 2.5", "Under 3.5"):
            self.assertEqual(
                gm._infer_family("Over/Under", outcome), "totals",
                "Over/Under %r" % outcome)

    def test_d6_scope_half_team_early_goals_unchanged(self):
        cases = [
            ("1st Half - Over/Under", "Over 1.5", "halves"),
            ("2nd Half - Over/Under", "Over 2", "second_half_goals"),
            ("2nd Half - Total", "Over 2", "second_half_goals"),
            ("Home O/U", "Over 2", "team_totals"),
            ("Over/Under - Early Goals", "Over 2", "totals"),
            ("Asian Total", "Over 2", "asian_totals"),
            ("Asian Total", "Over 2.5", "asian_totals"),
        ]
        for market, outcome, want in cases:
            self.assertEqual(gm._infer_family(market, outcome), want,
                             "%s %s" % (market, outcome))

    def test_merge_fix_dual_mapped_names(self):
        dual = [
            "1st Half - Xth Booking", "1st Half - Away Exact Bookings",
            "1st Half - Home Exact Bookings", "1st Half - Exact Bookings",
            "1st Half - Total Bookings", "1st Half - Total Booking Points",
            "1st Half - Home Total Bookings", "1st Half - Away Total Bookings",
            "1st Half - Away Sending Off", "1st Half - Sending Off",
            "1st Half - Home Team Sending Off",
            "1st Half Offsides Over/Under", "1st Half Shots On Target Total",
            "1st Half Home Offsides O/U", "1st Half Shots Over/Under",
            "1st Half Away Team Fouls Total", "1st Half Home Team Fouls Total",
            "1st Half Fouls Over/Under", "1st Half Home Team Shots O/U",
            "1st Half Away Offsides O/U", "1st Half Away Team Shots O/U",
        ]
        self.assertEqual(len(dual), 21,
                         "dual list must be the 21 FINDING section 7 names")
        for name in dual:
            self.assertEqual(
                gm._infer_family(name, "Over 2.5"),
                "cards_shots_fouls_offsides", name)

    def _verdict(self, market, outcome, odds, market_family):
        ef = {f: {"combined_score": 10.0, "selected": f == "totals"}
              for f in sorted(gm.WHITELIST_FAMILIES)}
        return {
            "eventId": "sr:match:1", "home": "A", "away": "B",
            "verdict": "SELECTION", "market": market, "outcome": outcome,
            "odds": odds, "market_family": market_family,
            "confidence": 60.0, "raw_prob": 55.0,
            "implied_prob": 50.0, "value_edge": 10.0, "raw_edge": 5.0,
            "evaluated_families": ef,
        }

    @staticmethod
    def _event(markets):
        return {"eventId": "sr:match:1",
                "odds": {"markets": [{"name": n, "outcomes": o}
                                     for n, o in markets]}}

    def test_merge_derives_totals_for_whole_line(self):
        # F-228: the D6 label lives in evaluated_families only. A
        # whole-line selection derives market_family "totals" with a
        # correction note naming the D6 label — never asian_totals.
        ev = self._event([("Over/Under", {"Over 2": 1.9, "Under 2": 1.9})])
        v = self._verdict("Over/Under", "Over 2", 1.9, None)
        res = gm.normalise_verdict(v, ev, {})
        self.assertEqual(v.get("market_family"), "totals")
        self.assertEqual([p for p in res["problems"] if "cut family" in p], [])
        self.assertTrue(any("asian_totals" in c and "D6" in c
                            for c in res.get("corrections", [])),
                        "correction note must name the D6 label: %r"
                        % res.get("corrections", []))

    def test_merge_still_rejects_recorded_asian_totals(self):
        # F-228: a verdict carrying market_family asian_totals is a cut
        # problem even on the whole-line market it labels.
        ev = self._event([("Over/Under", {"Over 2": 1.9, "Under 2": 1.9})])
        v = self._verdict("Over/Under", "Over 2", 1.9, "asian_totals")
        res = gm.normalise_verdict(v, ev, {})
        self.assertTrue(any("cut family" in p for p in res["problems"]),
                        "recorded asian_totals must stay a cut problem")

    def test_merge_still_rejects_mislabelled_asian_totals(self):
        ev = self._event([("Player Shots", {"Over 2.5": 1.9, "Under 2.5": 1.9})])
        v = self._verdict("Player Shots", "Over 2.5", 1.9, "asian_totals")
        res = gm.normalise_verdict(v, ev, {})
        self.assertTrue(any("cut family" in p for p in res["problems"]),
                        "asian_totals on a player market is a cut problem")

    def test_merge_still_rejects_cut_cards_family(self):
        ev = self._event([("1st Half - Total Bookings",
                          {"Over 2.5": 1.9, "Under 2.5": 1.9})])
        v = self._verdict("1st Half - Total Bookings", "Over 2.5", 1.9, None)
        res = gm.normalise_verdict(v, ev, {})
        # A cut derivation is a problem and is NOT written onto the
        # verdict (normalise_verdict only writes non-cut derivations);
        # the family stays None and the problem names the cut family.
        self.assertIsNone(v.get("market_family"))
        self.assertTrue(any("cut family" in p for p in res["problems"]),
                        "half bookings must still be a cut-family problem")


if __name__ == "__main__":
    unittest.main()
