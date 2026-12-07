"""Hook test for the landed M1 player hook in analyze_batch6.py.

The engine's top-level loop MUST NOT execute in a test, so this file
does not import it. Instead it execs only the PLAYER MARKETS helper
block (from the "# PLAYER MARKETS (M1)" banner to "ALL_CANDS = {}")
with stubbed find_markets/_is_live, then calls price_player_cands
against REAL fixture inputs (Chelsea-Liverpool 72221462, built by
player_markets.build_player_inputs from the recorded packet + topgoals)
and a synthetic Anytime Goalscorer market in real packet shape.
M2 is NOT wired: the guard test below asserts no player_shots
candidate is ever built, even when a Player Total Shots market is
present.
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import player_markets as pm  # noqa: E402

COPY = os.path.join(os.path.dirname(HERE), "analyze_batch6.py")
BANK = ("/home/hatch/workspace/scratch/overnight-closeout-2026-12-05/"
        "A-livescore-phaseB/live-prep-proof/bank")


def load_helper():
    """Exec the helper block only, with the two engine functions stubbed."""
    with open(COPY) as f:
        src = f.read()
    start = src.index("# PLAYER MARKETS (M1)")
    end = src.index("ALL_CANDS = {}")
    ns = {"__name__": "hook_test"}

    def find_markets(p, name, desc_pred=None):
        return [m for m in (p.get("markets") or [])
                if m["name"] == name
                and (not desc_pred or desc_pred(m["desc"]))]

    def _is_live(odds):
        return odds is not None and odds > 1.0

    ns["find_markets"] = find_markets
    ns["_is_live"] = _is_live
    exec(compile(src[start:end], COPY, "exec"), ns)
    return ns["price_player_cands"]


def fixture_inputs():
    sys.path.insert(0, HERE)
    from test_golden_player_goalscorer import load_topgoals_by_id, \
        load_squads_row
    return pm.build_player_inputs(
        load_squads_row(), load_topgoals_by_id(), BANK,
        {"season_id": 140756, "league_name": "England Premier League",
         "tables_ok": True, "topgoals_n": 172, "squads_coverage": True,
         "team_uids": {"home": 38, "away": 44}})


class TestPlayerHook(unittest.TestCase):
    def test_rogers_candidate_built_and_bound(self):
        price_player_cands = load_helper()
        p = {"markets": [
            {"name": "Anytime Goalscorer", "id": "AG1", "desc": "",
             "outcomes": {"Morgan Rogers": 3.0, "Cole Palmer": 4.0,
                          "Emiliano Martinez": 26.0,
                          "Danny Welbeck": 9.0}}]}
        enr = {"player_inputs": fixture_inputs(),
               "player_bank_dir": BANK}
        cands, notes = price_player_cands(p, enr, 1.9, 1.3)
        by_outcome = {c["outcome"]: c for c in cands}
        # Rogers (verified, lam 0.3289 at tf=1.0 -> raw 28.03) binds.
        self.assertIn("Morgan Rogers", by_outcome)
        rogers = by_outcome["Morgan Rogers"]
        self.assertEqual(rogers["family"], "player_goalscorer")
        self.assertTrue(rogers["name_verified"])
        self.assertAlmostEqual(rogers["raw"], 28.03, places=1)
        self.assertAlmostEqual(rogers["imp"], 1.0 / 3.0, places=4)
        self.assertAlmostEqual(rogers["edge"], (0.2803 - 1 / 3.0) * 100,
                               places=1)
        # Palmer binds too.
        self.assertIn("Cole Palmer", by_outcome)
        # Martinez / Welbeck (unverified) NEVER produce a candidate.
        self.assertNotIn("Emiliano Martinez", by_outcome)
        self.assertNotIn("Danny Welbeck", by_outcome)
        self.assertTrue(any("M1 not priced" in n for n in notes))

    def test_no_player_inputs_is_fail_closed(self):
        price_player_cands = load_helper()
        p = {"markets": [{"name": "Anytime Goalscorer", "id": "AG1",
                          "desc": "",
                          "outcomes": {"Morgan Rogers": 3.0}}]}
        cands, notes = price_player_cands(p, {}, 1.9, 1.3)
        self.assertEqual(cands, [])
        self.assertTrue(notes)

    def test_m2_not_wired(self):
        # M2 (player_shots) is NOT landed: even with a Player Total
        # Shots market present and a bank dir on the record, the hook
        # builds no player_shots candidate and never touches the bank.
        price_player_cands = load_helper()
        p = {"markets": [
            {"name": "Anytime Goalscorer", "id": "AG1", "desc": "",
             "outcomes": {"Morgan Rogers": 3.0}},
            {"name": "Player Total Shots", "id": "PS1",
             "desc": "Morgan Rogers - Total Shots",
             "outcomes": {"Over 1.5": 2.0}}]}
        enr = {"player_inputs": fixture_inputs(),
               "player_bank_dir": BANK}
        cands, notes = price_player_cands(p, enr, 1.9, 1.3)
        self.assertEqual([c for c in cands
                          if c["family"] == "player_shots"], [])
        self.assertTrue(all(c["family"] == "player_goalscorer"
                            for c in cands))
        self.assertFalse(any("M2" in n for n in notes))


if __name__ == "__main__":
    unittest.main(verbosity=2)
