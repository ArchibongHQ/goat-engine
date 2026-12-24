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
            (("2nd Half - Away Clean Sheet", ""),
             ("2nd Half - Away Team Clean Sheet", "")),
            (("1st Half - Home Team Clean Sheet", ""),
             ("1st Half - Home Clean Sheet", "")),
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
    def test_tier1_over15_only_bridge_stamp_is_not_authority(self):
        # Test-change-reason: 24 Dec 2026 directive audit found
        # no Peter approval for the Oracle odds3 any-market
        # bridge; Three Odds is Tier 1 Over 1.5 only, so a
        # bridge-stamped any-market leg fails exactly like an
        # unmarked one and only Tier 1 Over 1.5 belongs.
        bridge = {"eventId": "e1", "market": "Double Chance",
                  "specifier": "", "outcome": "Draw or Away",
                  "sourced_from": "oracle_odds3_bridge"}
        tier1 = {"eventId": "e2", "market": "Over/Under",
                 "specifier": "total=1.5", "outcome": "Over 1.5"}
        self.assertFalse(slip_gate.leg_definition_ok(
            "three_odds", bridge, CFG))
        self.assertFalse(slip_gate.leg_definition_ok(
            "three_odds_enhanced", bridge, CFG))
        self.assertTrue(slip_gate.leg_definition_ok(
            "three_odds", tier1, CFG))

    def test_both_halves_under_no_allowed_yes_banned(self):
        # Peter correction 07:08 Nigerian time 24 Dec 2026:
        # Both Halves Under 1.5 No is allowed, Yes is banned.
        import arbiter_card
        import validate_board
        leg = {"market": "Both Halves Under X.5",
               "specifier": "total=1.5", "outcome": "No"}
        self.assertFalse(arbiter_card.is_banned_leg(leg))
        self.assertFalse(validate_board.is_under(leg))
        leg["outcome"] = "Yes"
        self.assertTrue(arbiter_card.is_banned_leg(leg))
        self.assertTrue(validate_board.is_under(leg))


class NoLeagueCap(unittest.TestCase):
    def test_three_same_league_legs_allowed_no_cap(self):
        # Peter correction 07:10 Nigerian time 24 Dec 2026:
        # no maximum two legs per league was ever directed.
        import slip_builder
        self.assertNotIn("max_per_league",
                         CFG.get("goals_rich") or {})
        ranked = [{"eventId": "e%d" % i, "league": "Same League",
                   "home": "H%d" % i, "away": "A%d" % i,
                   "market": "Over/Under", "outcome": "Over 1.5",
                   "odds": 1.40, "confidence": 80.0 - i,
                   "c_hat": 80.0 - i, "lb_ev": 0.01}
                  for i in range(3)]
        notes = []
        shipped = slip_builder._goals_rich_shadow(
            "goal_rush", ranked, CFG, notes,
            lambda rows: list(rows[:3]))
        self.assertEqual(len(shipped), 3)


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
        # Test-change-reason: below-half suppression is now
        # non-destructive at the gate so refill can top the slip
        # back up; the mint step refuses the code while the
        # below_half record stands (24 Dec 2026 Bold 10 and
        # Bold 20 lost every leg and could never refill).
        self.assertEqual(len(kept), 6)
        self.assertFalse(any(reason == "below_half_target"
                             for _leg, reason in removed), removed)
        self.assertIn("below_half", record)
        self.assertLess(record["below_half"]["achieved_odds"], 5.0)
        self.assertIn("below half", record["shortfall"])

    def test_achieved_name_explicit_empty_is_recorded_no_code(self):
        # Bold 20 built at 25.46 odds, booking drops left it at
        # 4.56 odds, below half its target, so no code minted and
        # codes.json records the achieved name with an empty code.
        # Verification must read that as a recorded no-code
        # outcome, not a missing code (24 Dec 2026).
        with tempfile.TemporaryDirectory() as run:
            slips = {"slips": [{"category": "bold_20",
                                "display_name": "Bold 20",
                                "name": "Bold 20", "legs": []}]}
            codes = {"codes": {"Bold 20 (achieved 4.56 odds)": ""},
                     "slips": []}
            booking = {"slips": {"Bold 20": {
                "category": "bold_20", "code": None,
                "display_name": "Bold 20 (achieved 4.56 odds)"}}}
            for name, doc in (("slips.json", slips),
                              ("codes.json", codes),
                              ("verdicts.json", {"verdicts": []}),
                              ("booking_2026-12-24.json", booking)):
                with open(os.path.join(run, name), "w") as handle:
                    json.dump(doc, handle)
            ok, problems, _detail = engine_selfcheck.verify_booked_codes(
                run, "2026-12-24")
        self.assertTrue(ok, problems)
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
