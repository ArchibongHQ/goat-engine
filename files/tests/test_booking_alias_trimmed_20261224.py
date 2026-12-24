"""24 Dec 2026 booking reload and Three Odds definition replay.

The alignment booking minted a Lottery code whose reload legs
matched in fixture, specifier and outcome but carried three
more SportyBet display aliases, so it read as trimmed and a
second code was minted. Post-booking verification still
reported zero problems because it never read the booking
record verified flag. The Three Odds slip was filled by the
Oracle odds3 bridge with clean selected legs of any market,
then the booker post-backfill gate removed every leg under
the older Tier 1 Over 1.5 only definition, so Three Odds
and Enhanced shipped no code although the builder had
lawfully filled the band.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import empty_majority_gate  # noqa: E402
import engine_selfcheck  # noqa: E402
import postbooking_quality  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))


class AliasCanonicalisation(unittest.TestCase):
    def test_exact_alignment_booking_alias_pairs(self):
        pairs = [
            (("Asian Handicap", "hcp=0:2"),
             ("Handicap 0:2", "hcp=0:2")),
            (("Away Or Any Clean Sheet", ""),
             ("Away Team or Any Clean Sheet", "")),
            (("Home Or Any Clean Sheet", ""),
             ("Home Team or Any Clean Sheet", "")),
            (("Double Chance & Total", "total=1.5"),
             ("Double Chance & Over/Under 1.5", "total=1.5")),
        ]
        for wanted, reloaded in pairs:
            self.assertEqual(
                booker._canonical_market_name(*wanted),
                booker._canonical_market_name(*reloaded),
                (wanted, reloaded))

    def test_unknown_alias_only_mismatch_is_named(self):
        want = [{"eventId": "e1", "market": "Some Market",
                 "specifier": "total=1.5", "outcome": "Yes",
                 "_match": "Home v Away"}]
        got = [{"eventId": "e1", "_market_name": "Some Market Renamed",
                "specifier": "total=1.5", "_outcome_desc": "Yes"}]
        with mock.patch.object(booker, "_share_read",
                               return_value={"bizCode": 10000}), \
                mock.patch.object(booker, "_share_legs_and_total",
                                  return_value=(got, 1.50, None)):
            ok, detail = booker.verify_code(
                "ABC123", 1, 1.50, want_selections=want)
        self.assertFalse(ok)
        self.assertTrue(detail.get("alias_only"))


class ThreeOddsDefinition(unittest.TestCase):
    def test_oracle_bridge_leg_belongs_unmarked_leg_does_not(self):
        bridge = {"eventId": "e1", "market": "Double Chance",
                  "specifier": "", "outcome": "Draw or Away",
                  "sourced_from": "oracle_odds3_bridge"}
        unmarked = dict(bridge)
        unmarked.pop("sourced_from")
        self.assertTrue(slip_gate.leg_definition_ok(
            "three_odds", bridge, CFG))
        self.assertTrue(slip_gate.leg_definition_ok(
            "three_odds_enhanced", bridge, CFG))
        self.assertFalse(slip_gate.leg_definition_ok(
            "three_odds", unmarked, CFG))


class PostBookingTrimmed(unittest.TestCase):
    def test_unverified_booking_entry_fails_postbooking(self):
        with tempfile.TemporaryDirectory() as run:
            verdict = {"eventId": "e1", "market": "Over/Under",
                       "outcome": "Over 1.5", "verdict": "SELECTION"}
            slip = {"category": "lottery_ticket", "name": "Lottery ticket",
                    "display_name": "Lottery ticket",
                    "legs": [{"eventId": "e1", "market": "Over/Under",
                              "outcome": "Over 1.5"}]}
            codes = {"codes": {"Lottery ticket": "L99RNB"},
                     "slips": [{"category": "lottery_ticket",
                                "display_name": "Lottery ticket",
                                "code": "L99RNB"}]}
            booking = {"slips": {"Lottery ticket": {
                "code": "L99RNB", "verified": False,
                "error": "reload mismatch after re-book",
                "reload": {"reload_legs": 25}}}}
            for name, doc in (("verdicts.json", {"verdicts": [verdict]}),
                              ("slips.json", {"slips": [slip]}),
                              ("codes.json", codes),
                              ("booking_2026-12-24.json", booking)):
                with open(os.path.join(run, name), "w") as handle:
                    json.dump(doc, handle)
            ok, problems, _detail = engine_selfcheck.verify_booked_codes(
                run, "2026-12-24")
        self.assertFalse(ok)
        self.assertTrue(any("Lottery" in p and "unverified" in p
                            for p in problems), problems)

    def test_numeric_category_names_are_not_unknown(self):
        slips = {"empty_majority_gate": {
                     "config_version":
                         empty_majority_gate.CONFIG_VERSION},
                 "slips": []}
        booking = {"slips": {
            "Bold 10": {"category": "bold_10", "code": None},
            "Corners Rush 10": {"category": "corners_10",
                                "code": None},
            "Singles Basket 01": {"category": "singles_basket",
                                  "code": None}}}
        result = postbooking_quality.assess_postbooking(
            slips, booking, {"verdicts": []}, "")
        self.assertFalse(any("unknown category" in failure
                             for failure in result["failures"]),
                         result["failures"])

    def test_below_half_named_slip_mints_no_code(self):
        legs = []
        for index in range(6):
            legs.append({
                "eventId": "e%d" % index, "home": "H", "away": "A",
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.27,
                "market_family": "totals_%d" % index,
                "confidence": 90.0, "c_hat": 90.0,
                "implied_prob": 78.0, "lb_ev": 0.05,
                "ev_value": 14.0})
        kept, removed, record = slip_gate.enforce_post_backfill(
            "bold_10", legs, requested=10, cfg=CFG)
        self.assertEqual(kept, [])
        self.assertTrue(any(reason == "below_half_target"
                            for _leg, reason in removed), removed)
        self.assertIn("below half", record["shortfall"])


if __name__ == "__main__":
    unittest.main()
