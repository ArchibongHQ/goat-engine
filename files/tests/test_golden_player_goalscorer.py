"""Golden-check arm for M1 player_goalscorer — landed 7 Dec 2026
(closeout/market-unlock).

Standalone (does NOT edit the shared golden_check.py). Recorded data
only: Phase B packet (5 Dec squads) + PL topgoals a22 + Phase B bank.
Never a live call. Run: python3 -m unittest
tests.test_golden_player_goalscorer -v (from the files/ dir).

Golden values below are HAND-COMPUTED from the recorded topgoals rows
with the module's stated formula (shrunk per-90, 2-match prior, 90
expected minutes, neutral team factor 1.0) and pinned to 4dp:
  Haaland  11 goals / 1160 min, F prior 0.30 -> lam 0.7791 -> P 0.5412
  Isak      7 / 1080, F -> lam 0.5429 -> P 0.4189
  Rogers    5 / 1243, M prior 0.10 -> lam 0.3289 -> P 0.2803
  Palmer    3 / 1234, M -> lam 0.2037 -> P 0.1843
  Neto      3 / 1037, F -> lam 0.2662 -> P 0.2337
  Caicedo   1 / 734,  M -> lam 0.1182 -> P 0.1114
The tests ALSO re-derive each P from the raw numbers with inline
arithmetic (independent of the module's helper), so a pinned value
and a formula change cannot both drift silently.
"""

import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import player_markets as pm  # noqa: E402

PACKET = ("/home/hatch/workspace/scratch/overnight-closeout-2026-12-05/"
          "A-livescore-phaseB/live-prep-proof/livescore_packet_2026-12-05.json")
TOPGOALS = ("/home/hatch/workspace/scratch/livescore-rea-probe-2026-12-05/"
            "slice-2-endpoints/raw/a22_topgoals_s.json")
BANK = ("/home/hatch/workspace/scratch/overnight-closeout-2026-12-05/"
        "A-livescore-phaseB/live-prep-proof/bank")
FIXTURE = "sr:match:72221462"  # Chelsea (uid 38) vs Liverpool (uid 44)


def load_topgoals_by_id():
    """{player_id: (entry, team_uid)} — team_uid is the key of the
    player's (single) teams row in the recorded topgoals payload."""
    with open(TOPGOALS) as f:
        doc = json.load(f)
    out = {}
    for entry in doc["doc"][0]["data"]["players"]:
        teams = entry.get("teams", {}) or {}
        uid = int(list(teams.keys())[0]) if teams else None
        out[int(entry["playerid"])] = (entry, uid)
    return out


def load_squads_row():
    with open(PACKET) as f:
        packet = json.load(f)
    return packet["livescore"][FIXTURE]["squads"]


def fixture_inputs():
    return pm.build_player_inputs(
        load_squads_row(), load_topgoals_by_id(), BANK,
        {"season_id": 140756, "league_name": "England Premier League",
         "tables_ok": True, "topgoals_n": 172, "squads_coverage": True,
         "team_uids": {"home": 38, "away": 44}})


def hand_p_anytime(goals, minutes, prior):
    """Independent hand derivation of P(anytime) from raw numbers."""
    per90 = (goals + prior * 2.0) / (minutes / 90.0 + 2.0)
    return 1.0 - math.exp(-per90), per90


class TestNameVerificationKnownCases(unittest.TestCase):
    def test_martinez_rejected(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        p = players[158263]
        self.assertEqual(p["name"], "Martinez, Emiliano")
        self.assertFalse(p["name_verified"])
        self.assertEqual(p["verify_reason"], "no_id_match")

    def test_welbeck_rejected(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        p = players[33902]
        self.assertEqual(p["name"], "Welbeck, Danny")
        self.assertFalse(p["name_verified"])
        self.assertEqual(p["verify_reason"], "no_id_match")

    def test_alonso_manager_rejected(self):
        v = pm.verify_player_name(
            {"player_id": 708, "name": "Alonso, Xabi", "position": "M",
             "shirtnumber": None, "team_uid": 38, "in_xi": False},
            [], manager_names=["Alonso, Xabi", "Iraola, Andoni"])
        self.assertFalse(v["name_verified"])
        self.assertEqual(v["reason"], "manager_name")

    def test_team_mismatch_rejects_even_when_name_and_id_agree(self):
        # Synthetic second source: same id + name as Welbeck, but the
        # team is Brighton (uid 31), not the fixture team 38. The rule
        # must reject on V3 even though V1/V2 pass.
        v = pm.verify_player_name(
            {"player_id": 33902, "name": "Welbeck, Danny", "position": "F",
             "shirtnumber": "18", "team_uid": 38, "in_xi": True},
            [{"source": "stats_season_topgoals", "player_id": 33902,
              "name": "Welbeck, Danny", "position": "F",
              "shirtnumber": "18", "team_uid": 31}],
            manager_names=["Alonso, Xabi"])
        self.assertFalse(v["name_verified"])
        self.assertEqual(v["reason"], "team_mismatch")

    def test_substitute_never_verifies(self):
        v = pm.verify_player_name(
            {"player_id": 1577506, "name": "Rogers, Morgan",
             "position": "M", "shirtnumber": "17", "team_uid": 38,
             "in_xi": False},
            [{"source": "stats_season_topgoals", "player_id": 1577506,
              "name": "Rogers, Morgan", "position": "M",
              "shirtnumber": "17", "team_uid": 38}])
        self.assertFalse(v["name_verified"])
        self.assertEqual(v["reason"], "not_starter")

    def test_known_good_names_accepted(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        for pid in (1577506, 1737609, 1796106, 1115761, 925724):
            with self.subTest(pid=pid):
                self.assertTrue(players[pid]["name_verified"], players[pid])
                self.assertEqual(players[pid]["verify_reason"], "verified")


class TestM1PricingGolden(unittest.TestCase):
    # (player_id, goals, minutes, prior, pinned lam, pinned P)
    GOLDEN = [
        (991181, 11, 1160, 0.30, 0.7791, 0.5412),  # Haaland
        (925724, 7, 1080, 0.30, 0.5429, 0.4189),   # Isak
        (1577506, 5, 1243, 0.10, 0.3289, 0.2803),  # Rogers
        (1737609, 3, 1234, 0.10, 0.2037, 0.1843),  # Palmer
        (1115761, 3, 1037, 0.30, 0.2662, 0.2337),  # Neto
        (1796106, 1, 734, 0.10, 0.1182, 0.1114),   # Caicedo
    ]

    def test_pinned_probabilities(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        # Haaland is not in this fixture's XI; price him from his
        # verified topgoals row directly (same code path, team 17).
        by_id = load_topgoals_by_id()
        for pid, goals, minutes, prior, lam, p in self.GOLDEN:
            with self.subTest(pid=pid):
                if pid in players:
                    player = dict(players[pid])
                else:
                    entry, uid = by_id[pid]
                    player = {"player_id": pid,
                              "name": entry["player"]["name"],
                              "position": entry["player"]["position"]["abbr"],
                              "name_verified": True,
                              "topgoals_team_row":
                                  entry["teams"][str(uid)]}
                leg = pm.price_anytime_goalscorer(player, team_factor=1.0)
                self.assertTrue(leg["priced"], leg)
                self.assertAlmostEqual(leg["lambda_player"], lam, places=3)
                self.assertAlmostEqual(leg["p_anytime"], p, places=3)
                # Hand re-derivation from raw numbers, independent path.
                p_hand, _ = hand_p_anytime(goals, minutes, prior)
                self.assertAlmostEqual(leg["p_anytime"], p_hand, places=3)
                # Probabilities in [0,1] and complements sum to 1.
                self.assertTrue(0.0 <= leg["p_anytime"] <= 1.0)
                self.assertAlmostEqual(
                    leg["p_anytime"] + leg["p_not_to_score"], 1.0, places=3)

    def test_unverified_player_never_priced(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        for pid in (158263, 33902):
            leg = pm.price_anytime_goalscorer(players[pid])
            self.assertFalse(leg["priced"])
            self.assertIn("name_not_verified", leg["reason"])

    def test_verifier_arm_rederives(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        player = players[1577506]  # Rogers
        leg = pm.price_anytime_goalscorer(player, team_factor=1.0)
        ok, detail = pm.rederive_player_goalscorer(
            leg, player["topgoals_team_row"], player["position"],
            team_factor=1.0)
        self.assertTrue(ok, detail)

    def test_verifier_arm_catches_tampered_leg(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        player = players[1577506]
        leg = pm.price_anytime_goalscorer(player, team_factor=1.0)
        leg["p_anytime"] = 0.99
        ok, _ = pm.rederive_player_goalscorer(
            leg, player["topgoals_team_row"], player["position"],
            team_factor=1.0)
        self.assertFalse(ok)

    def test_proof_step(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        player = players[1577506]
        leg = pm.price_anytime_goalscorer(player, team_factor=1.0)
        ok, _ = pm.prove_priced_leg(leg, player.get("verification"))
        self.assertTrue(ok)
        bad = dict(players[158263])  # Martinez: unverified
        ok, reason = pm.prove_priced_leg(
            {"priced": True, "player_id": 158263},
            {"name_verified": False, "reason": "no_id_match"})
        self.assertFalse(ok)

    def test_unpriced_variants_recorded_not_priced(self):
        # Last / First / half / method variants have no rate: the
        # module must list them as unpriced with a reason, never price.
        self.assertIn("Last Goalscorer", pm.M1_UNPRICED)
        self.assertIn("To score in first 10 mins", pm.M1_UNPRICED)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestVerifierAndMergeArms(unittest.TestCase):
    """M1 verifier re-derivation + merge mapping (landed 7 Dec 2026)."""

    def _record(self):
        players = {p["player_id"]: p for p in fixture_inputs()}
        return {"player_inputs": list(players.values())}

    def test_verifier_rederives_rogers(self):
        import goat_verifier_rederive as gvr
        rec = self._record()
        p, desc = gvr.rederive_probability(
            "player_goalscorer", "Anytime Goalscorer", "Morgan Rogers",
            "", None, rec, {"__global__": (0.7, 0.7)}, 10.0, "Home", "Away")
        self.assertIsNotNone(p, desc)
        # No lambdas/seasonstats on the record -> team factor 1.0, so
        # P must equal the pinned M1 price (lam 0.3289 -> 0.2803).
        self.assertAlmostEqual(p, 0.2803, delta=0.002, msg=desc)

    def test_verifier_cannot_derive_without_inputs(self):
        import goat_verifier_rederive as gvr
        p, why = gvr.rederive_probability(
            "player_goalscorer", "Anytime Goalscorer", "Morgan Rogers",
            "", None, {}, {"__global__": (0.7, 0.7)}, 10.0, "Home", "Away")
        self.assertIsNone(p)
        self.assertIn("no verified player input", why)

    def test_verifier_refuses_unverified_player(self):
        import goat_verifier_rederive as gvr
        rec = self._record()
        p, why = gvr.rederive_probability(
            "player_goalscorer", "Anytime Goalscorer", "Emiliano Martinez",
            "", None, rec, {"__global__": (0.7, 0.7)}, 10.0, "Home", "Away")
        self.assertIsNone(p)
        self.assertIn("not name-verified", why)

    def test_infer_family(self):
        import goat_verifier_rederive as gvr
        import goat_merge as gm
        self.assertEqual(gvr.infer_family("Anytime Goalscorer"),
                         "player_goalscorer")
        self.assertEqual(gm._infer_family("Anytime Goalscorer", "Erling Haaland"),
                         "player_goalscorer")
        # The trailing stat arm must NOT claim it as the cards family.
        self.assertNotEqual(gm._infer_family("Anytime Goalscorer", "Erling Haaland"),
                            "cards_shots_fouls_offsides")

    def test_merge_implied_is_raw_odds(self):
        import goat_merge as gm
        # Anytime Goalscorer Yes outcomes are not a partition: the
        # merge must NOT de-vig over all players' Yes odds.
        market = {"name": "Anytime Goalscorer",
                  "outcomes": {"Erling Haaland": 2.0, "Mohamed Salah": 2.5,
                               "Bukayo Saka": 4.0}}
        self.assertAlmostEqual(
            gm._market_aware_implied(market, {"outcome": "Erling Haaland"},
                                     2.0, None), 50.0, delta=0.01)

    def test_merge_derives_player_goalscorer(self):
        import goat_merge as gm
        ef = {f: {"combined_score": 10.0, "selected": f == "player_goalscorer"}
              for f in sorted(gm.WHITELIST_FAMILIES)}
        v = {
            "eventId": "sr:match:1", "home": "A", "away": "B",
            "verdict": "SELECTION", "market": "Anytime Goalscorer",
            "outcome": "Morgan Rogers", "odds": 3.0, "market_family": None,
            "confidence": 45.0, "raw_prob": 28.0,
            "implied_prob": 33.3, "value_edge": -5.3, "raw_edge": -5.3,
            "evaluated_families": ef,
        }
        ev = {"eventId": "sr:match:1",
              "odds": {"markets": [{"name": "Anytime Goalscorer",
                                    "outcomes": {"Morgan Rogers": 3.0,
                                                 "Cole Palmer": 4.0,
                                                 "Nicolas Jackson": 5.0}}]}}
        res = gm.normalise_verdict(v, ev, {})
        self.assertEqual(v.get("market_family"), "player_goalscorer")
        self.assertEqual([p for p in res["problems"] if "cut family" in p], [])
        # Implied must stay raw 1/odds (33.3), NOT de-vigged over all
        # players' Yes odds (which would be ~14%).
        self.assertAlmostEqual(v.get("implied_prob"), 33.3, delta=0.6)
