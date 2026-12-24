"""Lottery coverage order, Peter 23 Dec 2026.

The ticket fills second, after 3 odds, toward forty distinct
fixtures. It is exempt from the overlap cap and from family,
handicap, halves and direction concentration caps. Sanity fences
still block absurd, thin, incoherent and NOT_SUPPORTED legs, so
forty is reached from eligible selections only and never padded.
Story disagreement, an UNVERIFIABLE audit and clean-sheet or
corners category proof are labels on this labelled ticket, not
silent pool drains. A short ticket names pool, kickoff or not
offered only.
"""
import copy
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import leg_parity as parity  # noqa: E402
import slip_builder  # noqa: E402
import slip_gate  # noqa: E402

CFG = slip_builder.load_config()


def leg(i, **over):
    market = over.pop("market", "Asian Handicap")
    outcome = over.pop("outcome", "Home -0.5")
    family = over.pop("family", "handicap")
    audit = over.pop("audit", "SUPPORTED")
    aligned = over.pop("aligned", True)
    v = {
        "eventId": f"e{i}", "home": f"Home{i}", "away": f"Away{i}",
        "league": "Premier League", "level": over.pop("level", "senior"),
        "verdict": "SELECTION", "market": market,
        "market_family": family, "market_id": "16",
        "specifier": "hcp=-0.5", "outcome": outcome, "odds": 1.80,
        "confidence": 62.0, "c_hat": 62.0,
        "confidence_calibrated": 62.0, "implied_prob": 52.0,
        "raw_prob": 62.0, "value_edge": 6.44, "ev_value": 11.6,
        "lb_ev": -0.10, "lb_chance": 0.5, "lb_basis": parity.LB_BASIS,
        "kickoff_wat": "2027-12-12T21:00:00+01:00",
        "ranking_penalty_pts": 0.0, "combined_score": 90.0 - i / 100.0,
        "thin_data": False, "odds_age_hours": 1.0,
        "story_pick": {"market": market, "outcome": outcome}
        if aligned else {"market": "1X2", "outcome": "Home"},
        "story_disagrees": not aligned,
        "goal_verifier": {"action": "KEEP", "evidence_audit": {
            "verdict": audit, "audited_market": market,
            "audited_specifier": "hcp=-0.5",
            "audited_outcome": outcome, "audited_odds": 1.80}},
    }
    v.update(over)
    return v


def sel(v):
    return {"eventId": v["eventId"], "odds": v["odds"],
            "_match": f"{v['home']} v {v['away']}",
            "_market": v["market"], "_outcome": v["outcome"],
            "_market_id": str(v["market_id"]),
            "_kickoff_wat": v["kickoff_wat"]}


class TestLottery40Second(unittest.TestCase):
    def test_config_second_target_40_max_50_overlap_exempt(self):
        order = CFG["global"]["build_order"]
        self.assertEqual(order[:2], ["three_odds", "lottery_ticket"])
        cat = next(c for c in CFG["categories"]
                   if c["name"] == "lottery_ticket")
        self.assertEqual(cat["build"]["n"], 40)
        self.assertEqual(cat["max_legs"], 50)
        self.assertIn("lottery_ticket", slip_builder.OVERLAP_EXEMPT)

    def test_fills_40_eligible_despite_labels_and_concentration(self):
        verdicts = []
        for i in range(45):
            over = {}
            if i % 3 == 0:
                over["aligned"] = False
            if i % 4 == 0:
                over["audit"] = "UNVERIFIABLE"
            if i % 5 == 0:
                over.update(market="Clean Sheet", outcome="Yes",
                            family="clean_sheet", audit="WEAKLY_SUPPORTED")
            if i == 44:
                over["level"] = "U21"
            verdicts.append(leg(i, **over))
        built = slip_builder.build_slips(copy.deepcopy(verdicts), None, CFG)
        lottery = built["lottery_ticket"]
        self.assertEqual(len(lottery["legs"]), 40, lottery.get("notes"))
        self.assertEqual(
            len({x["eventId"] for x in lottery["legs"]}), 40)
        self.assertFalse(lottery.get("shortfall"))
        # D-17 routing stands: the U21 leg keeps the nonsenior
        # slip and never mixes into the senior coverage ticket.
        self.assertNotIn("e44",
                         {x["eventId"] for x in lottery["legs"]})

    def test_sanity_fences_still_block_and_shortfall_names_pool(self):
        verdicts = [leg(i) for i in range(6)] + [
            leg(90, odds=65.0, confidence=1.9, c_hat=1.9,
                confidence_calibrated=1.9, implied_prob=1.4,
                aligned=False),
            leg(91, thin_data=True),
            leg(92, audit="NOT_SUPPORTED"),
            leg(93, confidence=95.0, c_hat=95.0,
                confidence_calibrated=95.0, implied_prob=40.0),
        ]
        built = slip_builder.build_slips(copy.deepcopy(verdicts), None, CFG)
        lottery = built["lottery_ticket"]
        ids = {x["eventId"] for x in lottery["legs"]}
        self.assertEqual(ids, {f"e{i}" for i in range(6)})
        self.assertIn("pool", str(lottery.get("shortfall") or "").lower())

    def test_post_backfill_gate_does_not_trim_concentration(self):
        pairs = [(leg(i, aligned=False, audit="UNVERIFIABLE"),
                  sel(leg(i))) for i in range(40)]
        kept, removed, record = slip_gate.enforce_post_backfill(
            "lottery_ticket", pairs, 40, CFG)
        self.assertEqual(len(kept), 40, record)
        self.assertEqual(removed, [])

    def test_reload_identity_uses_market_specifier_outcome(self):
        want = [{"eventId": f"e{i}", "marketId": "old",
                 "specifier": "hcp=-0.5", "outcomeId": "old",
                 "market": "Asian Handicap", "outcome": "Home -0.5"}
                for i in range(40)]
        resp = {"bizCode": 10000, "data": {
            "ticket": {"selections": [
                {"eventId": f"e{i}", "marketId": "new",
                 "specifier": "hcp=-0.5", "outcomeId": "new"}
                for i in range(40)]},
            "outcomes": [
                {"eventId": f"e{i}", "markets": [{
                    "id": "new", "name": "Asian Handicap",
                    "specifier": "hcp=-0.5", "outcomes": [{
                        "id": "new", "desc": "Home -0.5",
                        "odds": 1.80}]}]} for i in range(40)]}}
        with mock.patch.object(booker, "_share_read", return_value=resp):
            ok, detail = booker.verify_code(
                "CODE40", 40, 1.80 ** 40, want_selections=want)
        self.assertTrue(ok, detail)
        self.assertEqual(detail["reload_legs"], 40)

    def test_reload_identity_canonicalises_sportybet_aliases(self):
        # Exact alias pairs from the 24 Dec 2026 booking log. Leg
        # count, specifier and outcome were identical; only the
        # market display name differed, yet reload read trimmed
        # and the booker minted a duplicate code for each slip.
        pairs = [
            ("Handicap", "hcp=-0.5", "Away (+0.5)",
             "Asian Handicap -0.5"),
            ("2nd Half - Total", "total=0.5", "Over 0.5",
             "2nd Half - Over/Under"),
            ("Excluded Goals", "", "1", "Excluded Number of Goals"),
            ("Away O/U", "total=0.5", "Over 0.5",
             "Baladiyyat AL Mehalla Over/Under"),
            ("Both Halves Under X.5", "total=1.5", "No",
             "Both Halves Under 1.5"),
        ]
        want = [{"eventId": f"e{i}", "home": "Home FC",
                 "away": "Baladiyyat AL Mehalla",
                 "market": market, "specifier": spec,
                 "outcome": outcome}
                for i, (market, spec, outcome, _alias)
                in enumerate(pairs)]
        resp = {"bizCode": 10000, "data": {
            "ticket": {"selections": [
                {"eventId": f"e{i}", "marketId": "new",
                 "specifier": spec, "outcomeId": "new"}
                for i, (_m, spec, _o, _a) in enumerate(pairs)]},
            "outcomes": [
                {"eventId": f"e{i}", "markets": [{
                    "id": "new", "name": alias, "specifier": spec,
                    "outcomes": [{"id": "new", "desc": outcome,
                                  "odds": 1.50}]}]}
                for i, (_m, spec, outcome, alias)
                in enumerate(pairs)]}}
        with mock.patch.object(booker, "_share_read", return_value=resp):
            ok, detail = booker.verify_code(
                "ALIAS1", len(pairs), 1.50 ** len(pairs),
                want_selections=want)
        self.assertTrue(ok, detail)


if __name__ == "__main__":
    unittest.main()
