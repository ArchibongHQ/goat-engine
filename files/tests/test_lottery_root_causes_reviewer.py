"""Independent reviewer tests, 17 Dec 2026, commit 588e2dc.

Gaps probed: unnamed markets in a group id, missing market name on
record, duplicate exact identities, and missing thin_data proof.
Each test states the fail-closed behaviour the fence promises.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import leg_parity
import p0_live
import refresh_selection_odds as rso

UNNAMED = {"id": "864", "name": "", "specifier": "",
           "outcomes": {"Yes": 1.24, "No": 3.60}}
NAMED = {"id": "864", "name": "Away Team Clean Sheet", "specifier": "",
         "outcomes": {"Yes": 2.30, "No": 1.55}}
VERDICT = {"market_id": "864", "market": "Away Team Clean Sheet",
           "specifier": "", "outcome": "Yes"}


def _event(markets):
    return {"odds": {"markets": markets}}


class TestP0NameIdentity(unittest.TestCase):
    def test_unnamed_group_member_never_prices_named_pick(self):
        found = p0_live._market_odds(_event([UNNAMED, NAMED]), VERDICT)
        self.assertIsNotNone(found)
        odds, idx = found
        self.assertEqual(odds[idx], 2.30)

    def test_no_market_name_on_record_fails_closed_on_group(self):
        verdict = dict(VERDICT, market="")
        self.assertIsNone(
            p0_live._market_odds(_event([UNNAMED, NAMED]), verdict))

    def test_non_dict_market_entry_does_not_crash(self):
        found = p0_live._market_odds(_event(["junk", NAMED]), VERDICT)
        self.assertIsNotNone(found)
        odds, idx = found
        self.assertEqual(odds[idx], 2.30)


class TestRefreshNameIdentity(unittest.TestCase):
    PAYLOAD = {"data": {"markets": [
        {"id": 864, "name": "Draw Or Any Clean Sheet", "specifier": "",
         "outcomes": [{"desc": "Yes", "odds": 1.24}]},
        {"id": 864, "name": "Away Team Clean Sheet", "specifier": "",
         "outcomes": [{"desc": "Yes", "odds": 2.30}]},
    ]}}

    def test_no_name_on_record_ambiguous_group_fails_closed(self):
        book = {"market_id": "864", "specifier": "",
                "selection_desc": "Yes"}
        self.assertIsNone(rso.find_price(self.PAYLOAD, book))

    def test_duplicate_exact_identity_ambiguous_fails_closed(self):
        payload = {"data": {"markets": [
            {"id": 864, "name": "Away Team Clean Sheet", "specifier": "",
             "outcomes": [{"desc": "Yes", "odds": 9.90}]},
            {"id": 864, "name": "Away Team Clean Sheet", "specifier": "",
             "outcomes": [{"desc": "Yes", "odds": 2.30}]},
        ]}}
        book = {"market_id": "864",
                "market_name": "Away Team Clean Sheet",
                "specifier": "", "selection_desc": "Yes"}
        self.assertIsNone(rso.find_price(payload, book))

    def test_snapshot_unnamed_stale_base_not_priced(self):
        base = [{"eventId": "e1", "odds": {"markets": [dict(UNNAMED)]}}]
        fresh = {"e1": ({"data": {"markets": [
            {"id": 864, "name": "Away Team Clean Sheet", "specifier": "",
             "outcomes": [{"desc": "Yes", "odds": 2.30},
                          {"desc": "No", "odds": 1.55}]}]}},
            "2026-12-17T00:00:00Z")}
        snap = rso.build_fresh_snapshot(base, fresh)
        found = p0_live._market_odds(snap[0], VERDICT)
        self.assertIsNotNone(found)
        odds, idx = found
        self.assertEqual(odds[idx], 2.30)


class TestLotteryThinProof(unittest.TestCase):
    def _leg(self, **kw):
        leg = {"market": "Away Team Clean Sheet", "outcome": "Yes",
               "odds": 2.30, "c_hat": 55.0, "confidence": 55.0,
               "lb_ev": -0.10, "implied_prob": 40.0,
               "thin_data": False,
               "story_pick": {"market": "Away Team Clean Sheet",
                              "outcome": "Yes"}}
        leg.update(kw)
        return leg

    def test_baseline_leg_passes_so_thin_is_isolated(self):
        self.assertTrue(leg_parity.slip_admission_ok(
            "lottery_ticket", self._leg()))

    def test_thin_leg_rejected_with_named_reason(self):
        ok, reasons = leg_parity.lottery_fence(
            self._leg(thin_data=True))
        self.assertFalse(ok)
        self.assertIn("lottery_thin_data", reasons)

    def test_missing_thin_proof_fails_closed(self):
        leg = self._leg()
        del leg["thin_data"]
        self.assertFalse(leg_parity.lottery_fence(leg)[0])

    def test_none_thin_proof_fails_closed(self):
        self.assertFalse(
            leg_parity.lottery_fence(self._leg(thin_data=None))[0])


if __name__ == "__main__":
    unittest.main()
