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
            (("Draw Or Any Clean Sheet", ""),
             ("Draw or Any Clean Sheet", "")),
            (("2nd Half - Away Clean Sheet", ""),
             ("2nd Half - Away Team Clean Sheet", "")),
            (("1st Half - Home Team Clean Sheet", ""),
             ("1st Half - Home Clean Sheet", "")),
            (("Double Chance & Total", "total=1.5"),
             ("Double Chance & Over/Under 1.5", "total=1.5")),
            (("1X2 & Over/Under", "total=3.5"),
             ("1X2 & Over/Under 3.5", "total=3.5")),
        ]
        for wanted, reloaded in pairs:
            self.assertEqual(
                booker._canonical_market_name(*wanted),
                booker._canonical_market_name(*reloaded),
                (wanted, reloaded))

    def test_all_proven_24_dec_alias_shapes(self):
        pairs = [
            (("Handicap", "hcp=0:2"), ("Asian Handicap", "hcp=0:2")),
            (("2nd Half Total", "total=0.5"),
             ("2nd Half Over/Under", "total=0.5")),
            (("2nd Half - Total", "total=0.5"),
             ("2nd Half - Over/Under", "total=0.5")),
            (("Excluded Goals", ""), ("Excluded Number of Goals", "")),
            (("Both Halves Under X.5", "total=1.5"),
             ("Both Halves Under 1.5", "total=1.5")),
        ]
        for wanted, reloaded in pairs:
            self.assertEqual(
                booker._canonical_market_name(*wanted),
                booker._canonical_market_name(*reloaded),
                (wanted, reloaded))
        self.assertEqual(
            booker._canonical_market_name(
                "Away O/U", "total=0.5", home="Home FC", away="Away FC"),
            booker._canonical_market_name(
                "Away FC Over/Under", "total=0.5",
                home="Home FC", away="Away FC"))

    def test_long100_team_insertion_and_half_prefix_alias_pair(self):
        # Exact 24 Dec 2026 Long 100+ reload pair: same legs,
        # specifiers, outcomes and total, but SportyBet inserted
        # Team and expanded HT to 1st Half in one name, and
        # inserted Team in the other.
        pairs = [
            (("HT Away to Win to Nil Yes/No", ""),
             ("1st Half Away Team to Win to Nil", "")),
            (("Home To Win Both Halves", ""),
             ("Home Team to Win Both Halves", "")),
            (("HT Home to Win to Nil Yes/No", ""),
             ("1st Half Home Team to Win to Nil", "")),
            (("2nd Half Away to Win to Nil Y/N", ""),
             ("2nd Half Away Team to Win to Nil", "")),
            (("Away To Win Either Half", ""),
             ("Away Team to Win Either Half", "")),
        ]
        for wanted, reloaded in pairs:
            self.assertEqual(
                booker._canonical_market_name(*wanted),
                booker._canonical_market_name(*reloaded),
                (wanted, reloaded))

        want = [
            {"eventId": "e1", "market": pairs[0][0][0],
             "specifier": "", "outcome": "Yes", "odds": 2.00,
             "_match": "Home v Away"},
            {"eventId": "e2", "market": pairs[1][0][0],
             "specifier": "", "outcome": "Yes", "odds": 3.00,
             "_match": "Home v Away"},
        ]
        got = [
            {"eventId": "e1", "_market_name": pairs[0][1][0],
             "specifier": "", "_outcome_desc": "Yes", "_odds": 2.00},
            {"eventId": "e2", "_market_name": pairs[1][1][0],
             "specifier": "", "_outcome_desc": "Yes", "_odds": 3.00},
        ]
        with mock.patch.object(booker, "_share_read",
                               return_value={"bizCode": 10000}), \
                mock.patch.object(booker, "_share_legs_and_total",
                                  return_value=(got, 6.00, None)):
            ok, detail = booker.verify_code(
                "ABC123", 2, 6.00, want_selections=want)
        self.assertTrue(ok, detail)

    def test_team_and_half_aliases_do_not_collide(self):
        names = [
            "1st Half Home Team to Win to Nil",
            "1st Half Away Team to Win to Nil",
            "2nd Half Home Team to Win to Nil",
            "2nd Half Away Team to Win to Nil",
            "Home Team to Win Both Halves",
            "Away Team to Win Both Halves",
            "Home Team to Win Either Half",
            "Away Team to Win Either Half",
            "Home Team Clean Sheet",
            "Away Team Clean Sheet",
        ]
        canonical = [booker._canonical_market_name(name)
                     for name in names]
        self.assertEqual(len(canonical), len(set(canonical)),
                         list(zip(names, canonical)))

    def test_reload_selection_count_is_authoritative(self):
        leg = {"eventId": "e1", "market": "Over/Under",
               "specifier": "total=1.5", "outcome": "Over 1.5",
               "odds": 1.50, "_match": "Home v Away"}
        got = [dict(leg, _market_name="Over/Under",
                    _outcome_desc="Over 1.5", _odds=1.50)]
        with mock.patch.object(booker, "_share_read",
                               return_value={"bizCode": 10000}), \
                mock.patch.object(booker, "_share_legs_and_total",
                                  return_value=(got, 1.50, None)):
            ok, detail = booker.verify_code(
                "ABC123", 1, 1.50, want_selections=[leg, dict(leg)])
        self.assertFalse(ok)
        self.assertIn("2", detail["mismatch"])

    def test_reload_per_leg_odds_cannot_compensate(self):
        want = [
            {"eventId": "e1", "market": "Over/Under",
             "specifier": "total=1.5", "outcome": "Over 1.5",
             "odds": 2.00, "_match": "Home v Away"},
            {"eventId": "e2", "market": "Over/Under",
             "specifier": "total=1.5", "outcome": "Over 1.5",
             "odds": 2.00, "_match": "Home v Away"},
        ]
        got = [
            {"eventId": "e1", "_market_name": "Over/Under",
             "specifier": "total=1.5", "_outcome_desc": "Over 1.5",
             "_odds": 3.00},
            {"eventId": "e2", "_market_name": "Over/Under",
             "specifier": "total=1.5", "_outcome_desc": "Over 1.5",
             "_odds": 1.33},
        ]
        with mock.patch.object(booker, "_share_read",
                               return_value={"bizCode": 10000}), \
                mock.patch.object(booker, "_share_legs_and_total",
                                  return_value=(got, 3.99, None)):
            ok, detail = booker.verify_code(
                "ABC123", 2, 4.00, want_selections=want)
        self.assertFalse(ok)
        self.assertIn("odds", detail["mismatch"])

    def test_journal_record_keeps_verification_and_supersession(self):
        old = {"code": "OLD123", "verified": False,
               "error": "reload mismatch after re-book",
               "booked_at_utc": "2026-12-24T05:20:00+00:00"}
        record = booker.journal_code_record(
            old, {"code": "NEW123", "loadUrl": "https://example.invalid"},
            booked=2, total=3.00, display_name="Double Pick",
            category="steady_2", verified=True, error=None,
            reload_detail={"reload_legs": 2},
            booked_at_utc="2026-12-24T06:55:00+00:00")
        self.assertTrue(record["verified"])
        self.assertEqual(record["reload"], {"reload_legs": 2})
        self.assertEqual(record["superseded"][0]["code"], "OLD123")
        self.assertFalse(record["superseded"][0]["verified"])
        again = booker.journal_code_record(
            record, {"code": "NEW123",
                     "loadUrl": "https://example.invalid"},
            booked=2, total=3.00, display_name="Double Pick",
            category="steady_2", verified=True, error=None,
            reload_detail={"reload_legs": 2},
            booked_at_utc="2026-12-24T06:56:00+00:00")
        self.assertEqual(len(again["superseded"]), 1)
        ambiguous = booker.ambiguous_journal_record(
            "Double Pick", "timeout", 2, category="steady_2",
            existing=[record, {"code": "ALIAS1", "verified": True}])
        self.assertEqual(
            {row["code"] for row in ambiguous["superseded"]},
            {"OLD123", "NEW123", "ALIAS1"})
        self.assertFalse(ambiguous["verified"])

    def test_exact_24_dec_lottery_reload_alias_set_verifies(self):
        shapes = [
            ("sr:match:72814364", "Asian Handicap", "hcp=0:2",
             "Away (0:2)", "Handicap 0:2"),
            ("sr:match:72942646", "Away Or Any Clean Sheet", "",
             "Yes", "Away Team or Any Clean Sheet"),
            ("sr:match:73463792", "Double Chance & Total", "total=1.5",
             "Home/Away & Over 1.5",
             "Double Chance & Over/Under 1.5"),
            ("sr:match:73774680", "Away Or Any Clean Sheet", "",
             "Yes", "Away Team or Any Clean Sheet"),
            ("sr:match:77708598", "Double Chance & Total", "total=1.5",
             "Home/Away & Over 1.5",
             "Double Chance & Over/Under 1.5"),
        ]
        want = [{"eventId": event, "market": market,
                 "specifier": specifier, "outcome": outcome,
                 "odds": 1.50, "_match": "Home v Away"}
                for event, market, specifier, outcome, _reload in shapes]
        got = [{"eventId": event, "_market_name": reload_name,
                "specifier": specifier, "_outcome_desc": outcome,
                "_odds": 1.50}
               for event, _market, specifier, outcome, reload_name
               in shapes]
        with mock.patch.object(booker, "_share_read",
                               return_value={"bizCode": 10000}), \
                mock.patch.object(
                    booker, "_share_legs_and_total",
                    return_value=(got, 1.50 ** len(got), None)):
            ok, detail = booker.verify_code(
                "L99RNB", len(want), round(1.50 ** len(want), 2),
                want_selections=want)
        self.assertTrue(ok, detail)

    def test_reload_substitution_injection_fails_by_identity(self):
        want = [{"eventId": "e1", "market": "Asian Handicap",
                 "specifier": "hcp=0:2", "outcome": "Away (0:2)",
                 "odds": 1.50, "_match": "Home v Away"}]
        injections = [
            {"eventId": "e2", "_market_name": "Handicap 0:2",
             "specifier": "hcp=0:2", "_outcome_desc": "Away (0:2)",
             "_odds": 1.50},
            {"eventId": "e1", "_market_name": "Handicap 0:1",
             "specifier": "hcp=0:1", "_outcome_desc": "Away (0:2)",
             "_odds": 1.50},
            {"eventId": "e1", "_market_name": "Handicap 0:2",
             "specifier": "hcp=0:2", "_outcome_desc": "Home (0:2)",
             "_odds": 1.50},
        ]
        for got in injections:
            with mock.patch.object(booker, "_share_read",
                                   return_value={"bizCode": 10000}), \
                    mock.patch.object(
                        booker, "_share_legs_and_total",
                        return_value=([got], 1.50, None)):
                ok, detail = booker.verify_code(
                    "ABC123", 1, 1.50, want_selections=want)
            self.assertFalse(ok, got)
            self.assertFalse(detail.get("alias_only"), detail)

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

    def test_postbooking_quality_itself_fails_trimmed_code(self):
        slips = {"empty_majority_gate": {
                     "config_version":
                         empty_majority_gate.CONFIG_VERSION},
                 "slips": [{"category": "lottery_ticket",
                            "name": "Lottery ticket", "legs": []}]}
        booking = {"slips": {"Lottery ticket": {
            "category": "lottery_ticket", "code": "L99RNB",
            "booked": 25, "totalOdds": 9829.99, "verified": False,
            "error": "reload mismatch after re-book",
            "reload": {"reload_legs": 25,
                       "mismatch": "substitution or trim"},
            "booked_legs": []}}}
        result = postbooking_quality.assess_postbooking(
            slips, booking, {"verdicts": []}, "")
        self.assertFalse(result["passed"])
        self.assertTrue(any("unverified" in failure
                            or "trimmed" in failure
                            for failure in result["failures"]),
                        result["failures"])
        self.assertTrue(any("booked_legs" in failure
                            for failure in result["failures"]),
                        result["failures"])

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
