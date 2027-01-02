"""24 Dec 2026 main board withheld on two producer defects.

First, Dodoma FC v Young Africans SC shipped Home To Score In Both
Halves No at odds 1.02 as the Arbiter final. That is an Under
direction selection and the standing fence bans it in every market
shape. The Arbiter classifiers missed the shape, so an Oracle pick
that was never a lawful candidate stood as a pick card and won.

Second, Baku SC v Cabrayil shipped Double Chance Draw or Away with
no market identifier in its booking identity, and five swap log
records carried a market identifier on the final leg while the
final booking identity carried none. The promotion writer nulled
the booking identity identifier whenever the chosen market differed
from the board market and never restamped the top level identifier,
so the stale board identifier, or none, rode beside the final leg.

These tests pin the lawful behaviour. A banned GOAT read pivots to
the best offered allowed leg with the pivot recorded. A banned
Oracle read becomes a no bet card naming the fence, so the GOAT
pick stands. Both banned still ends in one lawful final, because
the GOAT side pivots. The final booking identity carries the exact
market identifier bound from the frozen bucket, and an identity
that truly cannot bind fails closed by name and reaches no slip
as a bookable leg.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card  # noqa: E402
import arbiter_core  # noqa: E402
import arbiter_producer as producer  # noqa: E402
import arbiter_producers  # noqa: E402
import arbiter_slips  # noqa: E402
import market_register  # noqa: E402
import oracle_adapter  # noqa: E402
import validate_board  # noqa: E402
from engine import goat_verifier  # noqa: E402
from engine.goat_verifier_swap import validate_log  # noqa: E402

WAT = timezone(timedelta(hours=1))

BANNED_SHAPES = [
    ("Home To Score In Both Halves", "No"),
    ("Away To Score In Both Halves", "No"),
    ("Home To Win Either Half", "No"),
    ("Away To Win Either Half", "No"),
    ("Both Halves Over X.5", "No"),
    ("Both Halves Under X.5", "Yes"),
    ("Home Team Or Under X.5", "Yes"),
    ("Draw Or Under X.5", "Yes"),
    ("Away Team Or Under X.5", "Yes"),
    # A combo market stays banned even with an Over outcome
    # written on it. Only the totals market named Over or
    # Under has a lawful Over side.
    ("Home Team Or Under X.5", "Over 2.5"),
    ("Over or Under", "Under 2.5"),
    ("Over or Under", "Yes"),
    ("GG/NG", "No"),
    ("Both Teams To Score", "No"),
    ("1X2 & GG/NG", "Home & No"),
    ("Goal Bounds", "0-1"),
    ("Goal Bounds", "0-2"),
    ("Goal Bounds", "0"),
    ("Goal Bounds - Away", "1-2"),
    ("Over/Under", "Under 2.5"),
    ("Home O/U", "Under 0.5"),
    ("1st Half - Over/Under", "Under 0.5"),
]

ALLOWED_SHAPES = [
    ("Home To Score In Both Halves", "Yes"),
    ("Home To Win Either Half", "Yes"),
    ("Both Halves Over X.5", "Yes"),
    ("Both Halves Under X.5", "No"),
    ("GG/NG", "Yes"),
    ("GG/NG", "Yes/No"),
    ("GG/NG", "No/Yes"),
    ("Goal Bounds", "1-3"),
    ("Goal Bounds", "0-3"),
    ("Goal Bounds", "2-3+"),
    ("Over/Under", "Over 2.5"),
    ("Over or Under", "Over 2.5"),
    ("Home Team Over or Under", "Over 1.5"),
    ("1st Half Over or Under", "Over 0.5"),
    ("Double Chance", "Draw or Away"),
    ("Home Clean Sheet", "Yes"),
    ("1X2", "Away"),
]


def markets(with_ids=True, strip_id_for=None):
    rows = [
        ("1", "1X2", "", {"Home": 6.10, "Draw": 4.00, "Away": 1.40}),
        ("10", "Double Chance", "",
         {"Home or Draw": 2.25, "Home or Away": 1.18,
          "Draw or Away": 1.10}),
        ("56", "Home To Score In Both Halves", "",
         {"Yes": 8.90, "No": 1.02}),
        ("18", "Over/Under", "total=1.5",
         {"Over 1.5": 1.35, "Under 1.5": 3.10}),
        ("11", "Draw No Bet", "", {"Home": 4.20, "Away": 1.22}),
    ]
    out = []
    for market_id, name, specifier, outcomes in rows:
        row = {"name": name, "specifier": specifier,
               "outcomes": outcomes}
        if with_ids and name != strip_id_for:
            row["id"] = market_id
        out.append(row)
    return out


def verdict_row(**over):
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    row = {
        "eventId": "sr:match:73927294", "home": "Baku SC",
        "away": "Cabrayil", "league": "First Division",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": "1X2", "market_id": None, "specifier": "",
        "outcome": "Away", "odds": 1.40, "confidence": 63.5,
        "bookAs": {"market_name": "1X2", "specifier": "",
                   "selection_desc": "Away", "market_id": None},
        "slip_eligible": True, "gate_labels": [],
        "thin_data": False, "implied_prob": 62.8, "ev_value": -10.5,
        "odds_age_hours": 1.0,
        "data_score_published": 65,
        "story_pick": {"family": "1x2", "market": "1X2",
                       "outcome": "Away", "odds": 1.40,
                       "confidence": 63.5, "story": "AWAY_STRONG"},
        "evaluated_families": {
            "1x2": {"best_line": {
                "market": "1X2", "specifier": "", "outcome": "Away",
                "odds": 1.40, "confidence": 63.5,
                "combined_score": 50, "implied_prob": 62.8}},
        },
    }
    row.update(over)
    return row


def oracle_result(market, outcome, odds, specifier=""):
    return [{
        "status": "pick",
        "chosen": {
            "book_as": {"market_name": market, "specifier": specifier,
                        "selection_desc": outcome},
            "odds": odds, "p_stats": 0.90, "ev": 0.02,
            "story": "TEAM_GOALS", "story_strength": 0.9,
            "chosen_by": "imported story selection",
            "rationale": "Imported Oracle chose this exact leg.",
            "evidence_lines": [], "caveats": [],
        },
        "no_bet_reason": None, "story_scores": {"TEAM_GOALS": 0.9},
        "story_unscored": {}, "coverage": {"stats": 1.0},
        "stats_src": "sidecar", "fixture_class": "senior",
        "priced_market_keys": [[market, specifier]],
        "missing_features": [], "warnings": [],
        "oracle_version": oracle_adapter.ORACLE_VERSION,
    }]


def build_board(row=None, oracle=None, with_ids=True,
                strip_id_for=None):
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
            json.dump({"verdicts": [row or verdict_row()]}, fh)
        event = {"eventId": "sr:match:73927294", "home": "Baku SC",
                 "away": "Cabrayil",
                 "odds": {"markets": markets(
                     with_ids=with_ids, strip_id_for=strip_id_for)}}
        with open(os.path.join(tmp, "events.json"), "w") as fh:
            json.dump({"events": [event]}, fh)
        with mock.patch.object(
                arbiter_producers.oracle_adapter, "run_oracle_many",
                return_value=oracle), mock.patch.object(
                producer.arbiter_judge, "default_judge_checker",
                return_value=None):
            result, rows, _selected = producer.build(tmp)
    applied = producer.apply_to_verdicts(result, rows)
    return result, applied[0]


class ClassifierParity(unittest.TestCase):
    def test_every_banned_shape_is_banned_everywhere(self):
        for market, outcome in BANNED_SHAPES:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(validate_board.is_under(
                    {"market": market, "outcome": outcome}))
                self.assertTrue(market_register.is_under_direction(
                    market, outcome))
                self.assertTrue(arbiter_card.is_banned_leg(
                    {"market_name": market, "specifier": "",
                     "outcome": outcome}))
                self.assertTrue(arbiter_core.is_banned_direction(
                    {"market": market, "specifier": "",
                     "outcome": outcome}))
                self.assertTrue(arbiter_slips._banned(
                    {"market": market, "outcome": outcome}))

    def test_plain_gg_no_labels_banned_beyond_validator_markers(self):
        # NG and a bare GG market name are GG-No in plain words,
        # even where the validator name markers do not see them.
        for market, outcome in (("GG/NG", "NG"), ("GG", "GG No"),
                                ("BTTS", "NG")):
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(arbiter_card.is_banned_leg(
                    {"market_name": market, "specifier": "",
                     "outcome": outcome}))

    def test_lawful_shapes_stay_lawful_everywhere(self):
        for market, outcome in ALLOWED_SHAPES:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(validate_board.is_under(
                    {"market": market, "outcome": outcome}))
                self.assertFalse(market_register.is_under_direction(
                    market, outcome))
                self.assertFalse(arbiter_card.is_banned_leg(
                    {"market_name": market, "specifier": "",
                     "outcome": outcome}))
                self.assertFalse(arbiter_core.is_banned_direction(
                    {"market": market, "specifier": "",
                     "outcome": outcome}))
                self.assertFalse(arbiter_slips._banned(
                    {"market": market, "outcome": outcome}))


class BannedFinalNeverShips(unittest.TestCase):
    def test_oracle_dodoma_shape_becomes_no_bet_and_goat_stands(self):
        result, applied = build_board(oracle=oracle_result(
            "Home To Score In Both Halves", "No", 1.02))
        fixture = result["fixtures"][0]
        self.assertEqual(fixture["oracle_card"]["decision"], "no_bet")
        self.assertEqual(fixture["oracle_card"]["no_bet_reason"],
                         "oracle_pick_banned_direction")
        final = fixture["final_pick"]
        self.assertEqual(final["chosen_engine"], "goat")
        self.assertFalse(arbiter_card.is_banned_leg(
            {"market_name": final["market"], "specifier": "",
             "outcome": final["outcome"]}))
        self.assertEqual(applied["market"], "1X2")
        self.assertEqual(applied["outcome"], "Away")

    def test_goat_dodoma_shape_pivots_with_record(self):
        row = verdict_row(
            market="Home To Score In Both Halves", outcome="No",
            odds=1.02, market_id="56",
            bookAs={"market_name": "Home To Score In Both Halves",
                    "specifier": "", "selection_desc": "No",
                    "market_id": "56"})
        result, applied = build_board(
            row=row,
            oracle=oracle_result("Double Chance", "Draw or Away", 1.10))
        goat = result["fixtures"][0]["goat_card"]
        self.assertEqual(goat["pivot_from"]["market_name"],
                         "Home To Score In Both Halves")
        self.assertEqual(goat["pivot_from"]["outcome"], "No")
        self.assertIn("pivoted", goat["core"]["pivot_record"])
        self.assertFalse(arbiter_card.is_banned_leg(goat["leg"]))
        final = result["fixtures"][0]["final_pick"]
        self.assertFalse(arbiter_card.is_banned_leg(
            {"market_name": final["market"], "specifier": "",
             "outcome": final["outcome"]}))
        self.assertFalse(validate_board.is_under(
            {"market": applied["market"],
             "outcome": applied["outcome"]}))

    def test_both_engines_banned_still_one_lawful_final(self):
        row = verdict_row(
            market="Home To Score In Both Halves", outcome="No",
            odds=1.02, market_id="56",
            bookAs={"market_name": "Home To Score In Both Halves",
                    "specifier": "", "selection_desc": "No",
                    "market_id": "56"})
        result, applied = build_board(
            row=row,
            oracle=oracle_result(
                "Home To Score In Both Halves", "No", 1.02))
        fixture = result["fixtures"][0]
        self.assertEqual(fixture["oracle_card"]["decision"], "no_bet")
        self.assertIsNotNone(fixture["goat_card"]["pivot_from"])
        final = fixture["final_pick"]
        self.assertEqual(final["chosen_engine"], "goat")
        self.assertFalse(validate_board.is_under(
            {"market": applied["market"],
             "outcome": applied["outcome"]}))


class BookingIdentityCarryThrough(unittest.TestCase):
    def test_baku_shape_binds_exact_market_identifier(self):
        result, applied = build_board(oracle=oracle_result(
            "Double Chance", "Draw or Away", 1.10))
        final = result["fixtures"][0]["final_pick"]
        # The Arbiter may choose either engine. Whichever stands,
        # the identity must name that exact market. Force the Baku
        # shape through the promotion writer as well, because that
        # writer is where the identifier was dropped.
        self.assertIn(final["market_id"], ("1", "10"))
        self.assertEqual(applied["market_id"], final["market_id"])
        self.assertEqual(applied["bookAs"]["market_id"],
                         final["market_id"])
        self.assertEqual(applied["bookAs"]["market_name"],
                         applied["market"])

    def test_promotion_writer_carries_final_identifier(self):
        result, _applied = build_board(oracle=oracle_result(
            "Double Chance", "Draw or Away", 1.10))
        fixture = result["fixtures"][0]
        fixture["final_pick"] = dict(
            fixture["final_pick"], market="Double Chance",
            specifier="", outcome="Draw or Away", odds=1.10,
            market_id="10", chosen_engine="oracle",
            claimed_probability=None,
            claimed_probability_status="missing",
            claimed_probability_reason="test_final_resigned")
        applied = producer.apply_to_verdicts(
            result, [verdict_row()])[0]
        self.assertEqual(applied["market"], "Double Chance")
        self.assertEqual(applied["market_id"], "10")
        self.assertEqual(applied["bookAs"], {
            "market_name": "Double Chance", "specifier": "",
            "selection_desc": "Draw or Away", "market_id": "10"})

    def test_stale_board_identifier_never_rides_the_final(self):
        row = verdict_row(market_id="450004", bookAs={
            "market_name": "Excluded Goals", "specifier": "",
            "selection_desc": "0", "market_id": "450004"})
        result, _applied = build_board(
            row=row, oracle=oracle_result(
                "Double Chance", "Draw or Away", 1.10))
        fixture = result["fixtures"][0]
        fixture["final_pick"] = dict(
            fixture["final_pick"], market="Double Chance",
            specifier="", outcome="Draw or Away", odds=1.10,
            market_id="10", chosen_engine="oracle",
            claimed_probability=None,
            claimed_probability_status="missing",
            claimed_probability_reason="test_final_resigned")
        applied = producer.apply_to_verdicts(result, [row])[0]
        self.assertEqual(applied["market_id"], "10")
        self.assertEqual(applied["bookAs"]["market_id"], "10")

    def test_unbindable_identity_fails_closed_by_name(self):
        # The source carries market identifiers, but this exact
        # leg binds none. That identity truly cannot bind, so it
        # fails closed by name instead of booking a guess.
        row = verdict_row(
            market="Double Chance", outcome="Draw or Away", odds=1.10,
            bookAs={"market_name": "Double Chance", "specifier": "",
                    "selection_desc": "Draw or Away",
                    "market_id": None})
        result, applied = build_board(
            row=row,
            oracle=oracle_result("Double Chance", "Draw or Away", 1.10),
            strip_id_for="Double Chance")
        final = result["fixtures"][0]["final_pick"]
        self.assertIsNone(final["market_id"])
        self.assertIn("booking_identity", final["booking_identity_fault"])
        self.assertIsNone(applied["market_id"])
        self.assertIsNone(applied["bookAs"]["market_id"])
        self.assertIn("booking_identity",
                      applied["booking_identity_fault"])
        self.assertFalse(applied["slip_eligible"])
        self.assertEqual(applied["booking_trace"]["state"], "watchlist")
        # The Arbiter slip builder must not book it either.
        leg = dict(final, event_id="sr:match:73927294",
                   tags=["lottery", "singles"], slip_score=99.0,
                   lower_bound_ev=0.05)
        slips = arbiter_slips.build_slips([leg])
        booked = [row for info in slips
                  for row in info.get("legs") or []]
        self.assertEqual(booked, [])


class SwapLogFinalIdentity(unittest.TestCase):
    def _record(self, final_market_id, book_as_id):
        block = {
            "market": "Double Chance", "market_id": final_market_id,
            "specifier": "", "outcome": "Draw or Away", "odds": 1.10,
            "probability": 82.0, "edge": -3.0, "confidence": 82.0,
            "combined_score": 53.0,
            "book_as": {"market_id": book_as_id,
                        "market_name": "Double Chance",
                        "specifier": "",
                        "selection_desc": "Draw or Away",
                        "outcome": "Draw or Away"},
            "decision_reason": "Assigned Double Chance Draw or Away.",
        }
        return {
            "swap_id": "GV-TEST-001", "date": "2026-12-24",
            "event_id": "sr:match:73927294", "kind": "swap",
            "trigger": "test", "original": dict(block),
            "swapped": dict(block, market="1X2", market_id="1",
                            outcome="Away", odds=1.40,
                            book_as={"market_id": "1",
                                     "market_name": "1X2",
                                     "specifier": "",
                                     "selection_desc": "Away",
                                     "outcome": "Away"}),
            "delta": {}, "evidence": {"p_mm_original": 80.0,
                                      "p_mm_swapped": 70.0},
            "verifier_version": "test", "timestamp": "2026-12-24T03:00",
            "reason": "test swap then revert",
        }

    def test_reverted_final_carries_exact_block_identity(self):
        # Tonight shape: the promoted verdict booking identity had
        # no market identifier while the swap record original block
        # carried the exact identity for the same leg. The final
        # block must carry that exact identifier through.
        verdict = verdict_row(
            market="Double Chance", outcome="Draw or Away", odds=1.10,
            market_id="10",
            bookAs={"market_name": "Double Chance", "specifier": "",
                    "selection_desc": "Draw or Away",
                    "market_id": None},
            decision_reason="Assigned Double Chance Draw or Away.")
        record = self._record("10", "10")
        swapped = dict(verdict, market="1X2", outcome="Away",
                       market_id="1", odds=1.40,
                       bookAs={"market_name": "1X2", "specifier": "",
                               "selection_desc": "Away",
                               "market_id": "1"})
        _verdicts, _slips = goat_verifier._revert_swaps(
            [verdict], {}, [swapped], {}, [record],
            ["sr:match:73927294"])
        self.assertEqual(record["final"]["bookAs"]["market_id"], "10")
        self.assertEqual(validate_log([record]), [])


if __name__ == "__main__":
    unittest.main()
