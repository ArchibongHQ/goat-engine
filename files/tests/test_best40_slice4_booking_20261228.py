"""Best 40 slice 4 booking, report naming and links.

Peter, 28 Dec 2026: fix and make live before the next board
ships, report carries SportyBet slip links for every slip
category. Optional gate: short or empty prints the reason,
never withholds, never carries a code or a link.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_booking  # noqa: E402
import arbiter_slips  # noqa: E402

BEST40 = ("oracle_best_40", "goat_best_40", "oracle_goat_best_40",
          "agreement_best_40", "arbiter_best_40")
NOW = "2026-12-28T10:00:00+00:00"
BOARD = {"board_id": "b1", "gate_passed": True, "withheld": False,
         "built_at": "2026-12-28T09:55:00+00:00"}


def goat_leg(i, p=0.8):
    return {"engine": "goat", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "market_id": "m1",
            "booking_identity_fault": None, "odds": 1.5,
            "probability": p, "implied_prob": 0.75,
            "lower_bound_ev": -0.05,
            "kickoff": "2026-12-28T18:00:00"}


def oracle_leg(i, p=0.8):
    leg = goat_leg(i, p)
    leg.update({"engine": "oracle", "data_tier": 0,
                "story_family": "goals", "story_strength": 0.9,
                "p_stats": p, "delta_p": 0.1, "rankable": True,
                "unrankable_reason": None})
    return leg


def fixture(i, stamped=True):
    goat, oracle = goat_leg(i), oracle_leg(i)
    return {"goat": goat, "oracle": oracle, "agreement": {
        "exact": True, "goat_probability": 0.8,
        "oracle_probability": 0.8, "gap": 0.0,
        "stamped": stamped, "strong": False}}


def final(i):
    return {"source": "arbiter_final", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.5, "market_id": "m1",
            "booking_identity_fault": None, "probability": 0.8,
            "implied_prob": 0.75, "lower_bound_ev": -0.05,
            "kickoff": "2026-12-28T18:00:00",
            "chosen_engine": "goat", "slip_score": 50.0, "tags": []}


def built(n=3):
    rows = [fixture(i) for i in range(1, n + 1)]
    finals = [final(i) for i in range(1, n + 1)]
    return arbiter_slips.build_slips(finals, engine_legs=rows)


def live_lookup(identity):
    return {"event_id": identity[0], "market": identity[1],
            "specifier": identity[2], "outcome": identity[3],
            "odds": 1.5, "kickoff": "2026-12-28T18:00:00+00:00"}


class BookingTest(unittest.TestCase):
    def test_all_five_book_with_name_and_link(self):
        slips = built()
        by_key = {s["key"]: s for s in slips}
        for key in BEST40:
            self.assertTrue(by_key[key]["bookable"], key)
            self.assertTrue(by_key[key]["legs"], key)
        minted = []

        def mint(legs):
            minted.append(legs)
            return "CODE%02d" % len(minted)

        out = arbiter_booking.book_final_slips(
            slips, BOARD, live_lookup, mint, now=NOW)
        self.assertEqual(out["status"], "booked")
        # Identical leg sets alias to one mint, named, never
        # one code per category for one leg set. Lottery and
        # all five Best 40 rows hold the same three legs here.
        three_leg = [c for c in out["codes"]
                     if len(c["legs"]) == 3]
        self.assertEqual(len(three_leg), 1)
        only = three_leg[0]
        for key in BEST40:
            if key != only["slip_key"].rsplit(":", 1)[-1]:
                self.assertIn(key, only["alias_categories"])
        self.assertTrue(only["display"])
        self.assertEqual(
            only["sportybet_link"],
            "https://www.sportybet.com/ng/?shareCode="
            + only["code"])

    def test_distinct_sets_mint_distinct_codes(self):
        slips = [s for s in built(3) if s["key"] in BEST40]
        slips[0]["legs"] = slips[0]["legs"][:1]
        slips[1]["legs"] = slips[1]["legs"][:2]
        for s in slips[2:]:
            s["legs"] = []
            s["bookable"] = False
        out = arbiter_booking.book_final_slips(
            slips, BOARD, live_lookup,
            lambda legs: "CODE%02d" % len(legs), now=NOW)
        self.assertEqual(out["status"], "booked")
        self.assertEqual(len(out["codes"]), 2)
        for code in out["codes"]:
            self.assertIn("shareCode=" + code["code"],
                          code["sportybet_link"])

    def test_empty_row_no_code_no_link(self):
        slips = arbiter_slips.build_slips([], engine_legs=[])
        for s in slips:
            if s["key"] in BEST40:
                self.assertFalse(s["bookable"])
                self.assertTrue(s["empty_reason"])
        out = arbiter_booking.book_final_slips(
            slips, BOARD, live_lookup, lambda legs: "XXXX",
            now=NOW)
        self.assertEqual(
            [c for c in out["codes"]
             if c["slip_key"].rsplit(":", 1)[-1] in BEST40], [])

    def test_mismatched_engine_refuses_zero_codes(self):
        slips = [s for s in built() if s["key"] == "oracle_best_40"]
        slips[0]["legs"][0]["engine"] = "goat"
        out = arbiter_booking.book_final_slips(
            slips, BOARD, live_lookup, lambda legs: "XXXX",
            now=NOW)
        self.assertEqual(out["status"], "refused")
        self.assertEqual(out["codes"], [])

    def test_engine_leg_on_core_slip_refuses(self):
        slips = [s for s in built() if s["key"] == "steady_5"]
        slips[0]["legs"][0] = dict(goat_leg(9))
        out = arbiter_booking.book_final_slips(
            slips, BOARD, live_lookup, lambda legs: "XXXX",
            now=NOW)
        self.assertEqual(out["status"], "refused")
        self.assertEqual(out["codes"], [])

    def test_arbiter_best40_unsigned_leg_refuses(self):
        slips = [s for s in built() if s["key"] == "arbiter_best_40"]
        slips[0]["legs"][0]["source"] = "goat"
        out = arbiter_booking.book_final_slips(
            slips, BOARD, live_lookup, lambda legs: "XXXX",
            now=NOW)
        self.assertEqual(out["status"], "refused")
        self.assertEqual(out["codes"], [])


class ReportTest(unittest.TestCase):
    def _slip(self, category, name, legs, summaries, **extra):
        slip = {"name": name, "category": category, "note": "",
                "legs": legs, "leg_summaries": summaries,
                "combined_odds": 1.5, "hit_rate": 0.5,
                "empty_reason": extra.get("empty_reason")}
        return slip

    def test_booked_best40_card_name_code_link_origin(self):
        import build_report
        leg = {"eventId": "e1", "home": "A", "away": "B",
               "market": "Over/Under", "specifier": "total=1.5",
               "outcome": "Over 1.5", "odds": 1.5,
               "engine_origin": "agreement",
               "goat_probability": 0.81, "oracle_probability": 0.79,
               "agreement_gap": 0.02, "agreement_stamped": True}
        slip = self._slip(
            "agreement_best_40", "Oracle and GOAT Agreement 40",
            [leg], ["A v B Over 1.5 @ 1.50"])
        html = build_report.slip_table(
            [slip], {"agreement_best_40": "ABCD12"}, display={})
        self.assertIn("Oracle and GOAT Agreement 40", html)
        self.assertIn("shareCode=ABCD12", html)
        self.assertIn("SportyBet code", html)
        self.assertIn("Engine: agreement", html)
        self.assertIn("GOAT chance 0.81", html)
        self.assertIn("stamped yes", html)

    def test_alias_card_carries_canonical_link(self):
        import build_report
        leg = {"eventId": "e1", "home": "A", "away": "B",
               "market": "Over/Under", "specifier": "total=1.5",
               "outcome": "Over 1.5", "odds": 1.5,
               "engine_origin": "arbiter"}
        slip = self._slip("arbiter_best_40", "Arbiter Best 40",
                          [leg], ["A v B Over 1.5 @ 1.50"])
        entries = [{"category": "arbiter_best_40",
                    "display_name": "Arbiter Best 40",
                    "code": "WXYZ99", "code_claim": False,
                    "alias_of": "lottery_ticket",
                    "alias_disclosure": "Identical leg set as "
                                        "Lottery ticket, same code."}]
        html = build_report.slip_table(
            [slip], {}, display={}, booked_entries=entries)
        self.assertIn("shareCode=WXYZ99", html)
        self.assertIn("Identical leg set", html)

    def test_codeless_card_reason_no_link(self):
        import build_report
        slip = self._slip(
            "oracle_best_40", "Oracle only Best 40", [], [],
            empty_reason="Oracle pool empty, empty with reason named")
        slip["combined_odds"] = None
        slip["hit_rate"] = None
        html = build_report.slip_table([slip], {}, display={})
        self.assertNotIn("shareCode=", html)
        self.assertIn("Oracle", html)


if __name__ == "__main__":
    unittest.main()
