#!/usr/bin/env python3
"""F-232 (7 Dec 2026): canonical midday value gate regression tests.

Reproduces the 7 Dec false-DROP cases from the evidence doc
(evidence_value_gate_false_drops_2026-12-07.md) using the 7 Dec
midday_odds.json fixture set, copied here so the tests never depend
on the run folder at test time:

- Mirandes / Karagumruk: 2H Double Chance EV-basis legs whose live
  edge the old gate computed with the verdict's p_win (-26.8 / -23.8);
  true live edges +21.9 / +13.2. Fix (a).
- Al Qadsiah: 1X2-1UP leg whose booking edge is implied-basis; the old
  gate applied the EV formula (-12.0); true live edge +13.6. Fix (b).
- Sepsi: 2H DC implied-basis leg whose live implied the old gate took
  from margin-removing over the overlapping DC outcomes (36.5%); true
  live implied comes from the 2H 1X2 market 83 (74.2%), live edge +4.9.
  Fix (d).
- Al Wasl / Bnei Yehuda / Kasimpasa / Venezia: Tier 1 Over 1.5 legs
  that are NOT the verdict's pick; the old gate borrowed the pick's
  raw_edge as the booking edge. True booking edges from the morning S4
  probabilities are -4.3 / -6.0 / +2.4 / +2.9 — all booked_below_gate.
  Fix (e). Bnei Yehuda also pins fix (c): its old live_edge was
  7976.1 (raw_prob*100 - implied); true -3.3.

Run targeted only (the coordinator runs the full suite serialized):
  cd files && python3 -m unittest tests.test_midday_value_gate_f232 -v
"""
import os
import sys
import unittest
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import midday_value_gate as mvg

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 7, 12, 30, tzinfo=WAT)

# --- legs as they appear in the delivered 7 Dec slips.json ---------------
def _leg(event_id, home, away, league, kickoff, market, market_id,
         outcome, specifier, odds, raw_prob, raw_edge):
    return {
        "eventId": event_id, "home": home, "away": away, "league": league,
        "kickoff_wat": kickoff, "market": market, "market_id": market_id,
        "outcome": outcome, "specifier": specifier, "odds": odds,
        "confidence": 0.0, "raw_prob": raw_prob, "raw_edge": raw_edge,
    }


LEGS = {
    "mirandes": _leg("sr:match:72559296", "CD Mirandes", "CD Extremadura",
                     "Primera Federacion", "2026-12-07 18:15:00+01:00",
                     "2nd Half - Double Chance", "85", "Draw or Away", "",
                     1.51, 80.7, 21.8),
    "karagumruk": _leg("sr:match:72735950", "Fatih Karagumruk Istanbul",
                       "Van Spor FK", "1. Lig", "2026-12-07 18:00:00+01:00",
                       "2nd Half - Double Chance", "85", "Draw or Away", "",
                       1.55, 74.0, 14.7),
    "alqadsiah": _leg("sr:match:73836118", "Al Qadsiah", "Al-Shamal",
                      "AFC Champions League Elite",
                      "2026-12-07 17:00:00+01:00",
                      "1X2 - 1UP", "60200", "Home", "", 1.15, 74.8, 11.8),
    "sepsi": _leg("sr:match:72388130", "ACS Sepsi OSK Sfantu Gheorghe",
                  "FC Corvinul Hunedoara 1921", "Superliga",
                  "2026-12-07 16:00:00+01:00",
                  "2nd Half - Double Chance", "85", "Draw or Away", "",
                  1.31, 79.1, 7.7),
    "alwasl_15": _leg("sr:match:73836116", "Al Wasl FC", "Al-Ittihad Club",
                      "AFC Champions League Elite",
                      "2026-12-07 17:00:00+01:00",
                      "Over/Under", "18", "Over 1.5", "total=1.5",
                      1.14, 81.0, None),
    "bnei": _leg("sr:match:75661194", "Bnei Yehuda Tel Aviv FC",
                 "Maccabi Kabilio Jaffa", "National League",
                 "2026-12-07 18:00:00+01:00",
                 "Over/Under", "18", "Over 1.5", "total=1.5",
                 1.11, 80.6, None),
    "kasimpasa": _leg("sr:match:72723360", "Kasimpasa Istanbul",
                      "Goztepe Izmir", "Super Lig",
                      "2026-12-07 18:00:00+01:00",
                      "Over/Under", "18", "Over 1.5", "total=1.5",
                      1.26, 80.0, None),
    "venezia": _leg("sr:match:71945464", "Venezia FC", "Sassuolo", "Serie A",
                    "2026-12-07 18:30:00+01:00",
                    "Over/Under", "18", "Over 1.5", "total=1.5",
                    1.25, 79.9, None),
    "alwasl_25": _leg("sr:match:73836116", "Al Wasl FC", "Al-Ittihad Club",
                      "AFC Champions League Elite",
                      "2026-12-07 17:00:00+01:00",
                      "Over/Under", "18", "Over 2.5", "total=2.5",
                      1.46, 70.8, 6.4),
}

# --- verdicts as in the delivered 7 Dec verdicts.json --------------------
def _verdict(leg, edge_basis, p_win, p_draw, implied_prob):
    v = dict(leg)
    v.update({"edge_basis": edge_basis, "p_win": p_win, "p_draw": p_draw,
              "implied_prob": implied_prob})
    return v


VERDICTS = {
    # The pick for each event. Note the four Over 1.5 legs are NOT the
    # pick: their verdicts are different markets (Over 2.5, Away O/U,
    # Home Team Or Under, Both Halves Under) — fix (e) turns on this.
    "sr:match:72559296": _verdict(LEGS["mirandes"], "EV", 0.485, 0.249, 60.7),
    "sr:match:72735950": _verdict(LEGS["karagumruk"], "EV", 0.498, 0.261, 59.9),
    "sr:match:73836118": _verdict(LEGS["alqadsiah"], "EV", 0.746, 0.15, 63.0),
    "sr:match:72388130": _verdict(LEGS["sepsi"], "implied", 0.422, 0.276, 71.4),
    "sr:match:73836116": _verdict(LEGS["alwasl_25"], "implied", 0.431, 0.228, 64.5),
    "sr:match:75661194": _verdict(
        _leg("sr:match:75661194", "Bnei Yehuda Tel Aviv FC",
             "Maccabi Kabilio Jaffa", "National League",
             "2026-12-07 18:00:00+01:00", "Away O/U", "20", "Over 0.5",
             "total=0.5", 1.53, 62.5, 1.9),
        "implied", 0.701, 0.171, 60.6),
    "sr:match:72723360": _verdict(
        _leg("sr:match:72723360", "Kasimpasa Istanbul", "Goztepe Izmir",
             "Super Lig", "2026-12-07 18:00:00+01:00",
             "Home Team Or Under X.5", "855", "Yes", "total=2.5",
             1.37, 71.3, 3.0),
        "implied", 0.389, 0.26, 68.3),
    "sr:match:71945464": _verdict(
        _leg("sr:match:71945464", "Venezia FC", "Sassuolo", "Serie A",
             "2026-12-07 18:30:00+01:00", "Both Halves Under X.5", "59",
             "No", "total=1.5", 1.48, 80.8, 16.6),
        "implied", 0.402, 0.27, 64.2),
}

# --- live midday markets, from midday/odds/midday_odds.json -------------
_LIVE_NAMES = {"85": "2nd Half - Double Chance", "60200": "1X2 - 1UP",
               "18": "Over/Under"}


def _live(market_id, specifier, outcomes):
    # Test-change-reason: midday identity is exact name + specifier +
    # outcome (Oracle rule, 16 Dec 2026); fixtures carry the name.
    return {"markets": [{"id": market_id, "name": _LIVE_NAMES[market_id],
                         "specifier": specifier, "outcomes": outcomes}]}


LIVE_EVENTS = {
    "sr:match:72559296": _live("85", None,
                               {"Home or Draw": 1.25, "Home or Away": 1.39,
                                "Draw or Away": 1.51}),
    "sr:match:72735950": _live("85", None,
                               {"Home or Draw": 1.24, "Home or Away": 1.45,
                                "Draw or Away": 1.53}),
    "sr:match:73836118": _live("60200", None,
                               {"Home": 1.18, "Draw": 5.6, "Away": 2.78}),
    "sr:match:72388130": _live("85", None,
                               {"Home or Draw": 1.48, "Home or Away": 1.46,
                                "Draw or Away": 1.28}),
    "sr:match:73836116": {"markets": [
        {"id": "18", "name": "Over/Under", "specifier": "total=1.5",
         "outcomes": {"Over 1.5": 1.14, "Under 1.5": 5.4}},
        {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
         "outcomes": {"Over 2.5": 1.47, "Under 2.5": 2.65}}]},
    "sr:match:75661194": _live("18", "total=1.5",
                               {"Over 1.5": 1.11, "Under 1.5": 5.8}),
    "sr:match:72723360": _live("18", "total=1.5",
                               {"Over 1.5": 1.29, "Under 1.5": 3.8}),
    "sr:match:71945464": _live("18", "total=1.5",
                               {"Over 1.5": 1.27, "Under 1.5": 3.9}),
}

# --- S4 probability maps (fractions, SportyBet's own fields) ------------
# Morning raw odds, market 18 total=1.5 Over 1.5 — fix (e) source.
MORNING_PROBS = {
    "sr:match:73836116": {("18", "total=1.5", "Over 1.5"): 0.8530964134},
    "sr:match:75661194": {("18", "total=1.5", "Over 1.5"): 0.865828},
    "sr:match:72723360": {("18", "total=1.5", "Over 1.5"): 0.776078},
    "sr:match:71945464": {("18", "total=1.5", "Over 1.5"): 0.770339},
}
# Midday S4 raw, Sepsi 2H 1X2 market 83 — fix (d) source.
MIDDAY_PROBS = {
    "sr:match:72388130": {
        ("83", "", "Home"): 0.258063, ("83", "", "Draw"): 0.365591,
        ("83", "", "Away"): 0.376346},
}


_DEFAULT = object()


def _gate(leg, live_event=_DEFAULT, morning=None, midday=None, now=NOW):
    event_id = leg["eventId"]
    # gate_leg takes the collected-leg shape (collect_legs maps the
    # slip leg's "odds" to "analysed_odds").
    collected = dict(leg)
    collected["analysed_odds"] = leg.get("odds")
    return mvg.gate_leg(
        collected, VERDICTS[event_id],
        LIVE_EVENTS[event_id] if live_event is _DEFAULT else live_event,
        False,
        MORNING_PROBS.get(event_id) if morning is None else morning,
        MIDDAY_PROBS.get(event_id) if midday is None else midday,
        now)


class TestF232FalseDrops(unittest.TestCase):
    def test_mirandes_dc_ev_uses_raw_prob_not_p_win(self):
        # Fix (a): old gate live_edge -26.8 (p_win 0.485); true +21.9.
        row = _gate(LEGS["mirandes"])
        self.assertAlmostEqual(row["live_edge"], 21.9, places=1)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["action"], "no_action")

    def test_karagumruk_dc_ev_uses_raw_prob_not_p_win(self):
        # Fix (a): old gate live_edge -23.8; true +13.2.
        row = _gate(LEGS["karagumruk"])
        self.assertAlmostEqual(row["live_edge"], 13.2, places=1)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["action"], "no_action")

    def test_alqadsiah_1up_uses_implied_basis(self):
        # Fix (b): old gate live_edge -12.0 (EV with p_win); true +13.6.
        row = _gate(LEGS["alqadsiah"])
        self.assertAlmostEqual(row["live_edge"], 13.6, places=1)
        self.assertAlmostEqual(row["live_implied_pct"], 61.2, places=1)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["action"], "no_action")

    def test_sepsi_dc_implied_from_1x2_market_83(self):
        # Fix (d): old gate live implied 36.5% (DC overlap) and live
        # edge 1.2 (wrong EV basis); true implied 74.2%, edge +4.9.
        row = _gate(LEGS["sepsi"])
        self.assertAlmostEqual(row["live_implied_pct"], 74.2, places=1)
        self.assertAlmostEqual(row["live_edge"], 4.9, places=1)
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["action"], "no_action")

    def test_alwasl_over15_does_not_borrow_pick_edge(self):
        # Fix (e): pick's edge is +6.4; true booking edge -4.3.
        row = _gate(LEGS["alwasl_15"])
        self.assertAlmostEqual(row["booking_edge"], -4.3, places=1)
        self.assertEqual(row["status"], "booked_below_gate")
        self.assertEqual(row["action"], "no_action")

    def test_bnei_yehuda_percent_units_and_no_borrow(self):
        # Fixes (c) + (e): old live_edge 7976.1 (raw_prob*100); true
        # -3.3. Booking edge -6.0, not the pick's +1.9.
        row = _gate(LEGS["bnei"])
        self.assertAlmostEqual(row["booking_edge"], -6.0, places=1)
        self.assertAlmostEqual(row["live_edge"], -3.3, places=1)
        self.assertEqual(row["status"], "booked_below_gate")
        self.assertEqual(row["action"], "no_action")

    def test_kasimpasa_below_gate_despite_live_pass(self):
        # Booking edge +2.4 < +3, so booked_below_gate even though the
        # live edge (+5.3) clears the gate.
        row = _gate(LEGS["kasimpasa"])
        self.assertAlmostEqual(row["booking_edge"], 2.4, places=1)
        self.assertAlmostEqual(row["live_edge"], 5.3, places=1)
        self.assertEqual(row["status"], "booked_below_gate")
        self.assertEqual(row["action"], "no_action")

    def test_venezia_below_gate(self):
        row = _gate(LEGS["venezia"])
        self.assertAlmostEqual(row["booking_edge"], 2.9, places=1)
        self.assertAlmostEqual(row["live_edge"], 4.5, places=1)
        self.assertEqual(row["status"], "booked_below_gate")
        self.assertEqual(row["action"], "no_action")

    def test_alwasl_over25_pick_leg_passes(self):
        # The pick leg itself keeps its own edge and passes.
        row = _gate(LEGS["alwasl_25"])
        self.assertAlmostEqual(row["booking_edge"], 6.4, places=1)
        self.assertAlmostEqual(row["live_edge"], 6.5, places=1)
        self.assertEqual(row["status"], "pass")

    def test_no_false_alarm_values(self):
        # The exact first/second-run false values must never reappear.
        self.assertNotEqual(_gate(LEGS["mirandes"])["live_edge"], -26.8)
        self.assertNotEqual(_gate(LEGS["karagumruk"])["live_edge"], -23.8)
        self.assertNotEqual(_gate(LEGS["alqadsiah"])["live_edge"], -12.0)
        self.assertNotEqual(_gate(LEGS["bnei"])["live_edge"], 7976.1)


class TestF232Helpers(unittest.TestCase):
    def test_margin_removed_implied_1up(self):
        outs = {"Home": 1.18, "Draw": 5.6, "Away": 2.78}
        self.assertAlmostEqual(
            mvg.margin_removed_implied(outs, "Home"), 61.2, places=1)

    def test_dc_implied_all_three_outcomes(self):
        pm = {("83", "", "Home"): 0.258063, ("83", "", "Draw"): 0.365591,
              ("83", "", "Away"): 0.376346}
        self.assertAlmostEqual(
            mvg.dc_implied_from_1x2(pm, "Draw or Away", "83"), 74.2, places=1)
        self.assertAlmostEqual(
            mvg.dc_implied_from_1x2(pm, "Home or Draw", "83"), 62.4, places=1)
        self.assertAlmostEqual(
            mvg.dc_implied_from_1x2(pm, "Home or Away", "83"), 63.4, places=1)
        self.assertIsNone(mvg.dc_implied_from_1x2({}, "Draw or Away", "83"))

    def test_s4_prob_map_from_nested_data(self):
        data = {"event": {"markets": [
            {"id": 18, "specifier": "total=1.5",
             "outcomes": [{"desc": "Over 1.5", "probability": "0.85"},
                          {"desc": "Under 1.5", "probability": "0.15"}]}]}}
        self.assertEqual(
            mvg.s4_prob_map_from_data(data),
            {("18", "total=1.5", "Over 1.5"): 0.85,
             ("18", "total=1.5", "Under 1.5"): 0.15})

    def test_booking_edge_pick_fallback_uses_percent_implied(self):
        # Latent 7 Dec copy defect: raw_prob - implied_prob * 100 would
        # give -6225.2; the canonical form is percent minus percent.
        leg = dict(LEGS["alqadsiah"], raw_edge=None)
        verdict = dict(VERDICTS["sr:match:73836118"], raw_edge=None)
        self.assertTrue(mvg.leg_is_pick(leg, verdict))
        self.assertAlmostEqual(
            mvg.booking_edge(leg, verdict, {}), 11.8, places=1)

    def test_booking_edge_nonpick_without_morning_prob_is_unknown(self):
        self.assertIsNone(
            mvg.booking_edge(LEGS["alwasl_15"],
                             VERDICTS["sr:match:73836116"], {}))
        row = _gate(LEGS["alwasl_15"], morning={})
        self.assertIsNone(row["booking_edge"])
        self.assertIsNone(row["gate_pass_booking"])
        self.assertEqual(row["status"], "booked_below_gate")

    def test_leg_is_pick_requires_market_specifier_outcome(self):
        self.assertTrue(mvg.leg_is_pick(
            LEGS["alwasl_25"], VERDICTS["sr:match:73836116"]))
        self.assertFalse(mvg.leg_is_pick(
            LEGS["alwasl_15"], VERDICTS["sr:match:73836116"]))


class TestF232GateBehaviour(unittest.TestCase):
    def test_price_collapse_flags_never_drops(self):
        # Doctrine change 14 Dec 2026 (delta slice D, information-only
        # midday drops): a DC EV leg whose price collapses
        # (1.51 -> 1.10) is price-only, so FLAG_ONLY, never DROP.
        # Same live-edge/status assertions as the old DROP test; only
        # the action follows the new rule. DROP now requires news
        # invalidation or a market no longer offered (both pinned
        # below / in test_delta_process_verifier.py).
        live = _live("85", None,
                     {"Home or Draw": 1.25, "Home or Away": 1.39,
                      "Draw or Away": 1.10})
        row = _gate(LEGS["mirandes"], live_event=live)
        self.assertLess(row["live_edge"], 3.0)
        self.assertEqual(row["status"], "edge_below_gate_live")
        self.assertEqual(row["action"], "FLAG_ONLY")

    def test_flag_only_on_big_move_with_edge_intact(self):
        # 1.51 -> 1.28 is -15.2% but the EV live edge (+3.3) still
        # clears +3, so FLAG_ONLY, not DROP.
        live = _live("85", None,
                     {"Home or Draw": 1.25, "Home or Away": 1.39,
                      "Draw or Away": 1.28})
        row = _gate(LEGS["mirandes"], live_event=live)
        self.assertTrue(row["move_flag_15pct"])
        self.assertAlmostEqual(row["live_edge"], 3.3, places=1)
        self.assertEqual(row["status"], "price_moved_over_15pct")
        self.assertEqual(row["action"], "FLAG_ONLY")

    def test_kicked_off_leg_no_action(self):
        row = _gate(LEGS["sepsi"],
                    now=datetime(2026, 12, 7, 16, 30, tzinfo=WAT))
        self.assertEqual(row["status"], "kicked_off_no_live_odds")
        self.assertEqual(row["action"], "no_action")

    def test_no_live_odds_yet_is_pending_not_drop(self):
        row = _gate(LEGS["mirandes"], live_event=None)
        self.assertEqual(row["status"], "no_live_odds_yet")
        self.assertEqual(row["action"], "pending")

    def test_market_no_longer_offered_drops(self):
        live = {"markets": [{"id": "18", "name": "Over/Under",
                             "specifier": "total=1.5",
                             "outcomes": {"Over 1.5": 1.14}}]}
        row = _gate(LEGS["mirandes"], live_event=live)
        self.assertEqual(row["status"], "market_no_longer_offered")
        self.assertEqual(row["action"], "DROP")

    def test_dc_implied_without_1x2_source_is_pending(self):
        # Sepsi with no midday S4 probs: no live implied -> pending.
        row = _gate(LEGS["sepsi"], midday={})
        self.assertEqual(row["status"], "no_live_implied")
        self.assertEqual(row["action"], "pending")

    def test_full_board_summary_matches_7dec_final_run(self):
        slips = {"slips": [
            {"name": "3 odds", "legs": [LEGS["alwasl_15"]]},
            {"name": "1000 odds", "legs": [
                LEGS["alwasl_15"], LEGS["mirandes"], LEGS["karagumruk"],
                LEGS["bnei"], LEGS["kasimpasa"], LEGS["venezia"]]},
            {"name": "100 odds", "legs": [LEGS["alwasl_25"]]},
            {"name": "Match result 10", "legs": [LEGS["alqadsiah"]]},
            {"name": "Halves 10", "legs": [
                LEGS["mirandes"], LEGS["karagumruk"], LEGS["sepsi"]]},
        ]}
        verdicts = {"verdicts": list(VERDICTS.values())}
        gate, _flags = mvg.gate_board(
            slips, verdicts, LIVE_EVENTS, {},
            morning_prob_fn=lambda eid: MORNING_PROBS.get(eid, {}),
            midday_prob_fn=lambda eid: MIDDAY_PROBS.get(eid, {}),
            now=NOW, date_label="7 Dec 2026")
        # Final 7 Dec run: legs=29 gated=23 drop=0 flag=0 below_gate=4
        # kicked_off=6 pending=0. This 9-leg subset must reproduce the
        # same shape: 0 drops, 0 flags, 4 below gate, 5 passes.
        self.assertEqual(gate["summary"]["unique_booked_legs"], 9)
        self.assertEqual(gate["summary"]["gated_with_live_odds"], 9)
        self.assertEqual(gate["summary"]["drop"], 0)
        self.assertEqual(gate["summary"]["flag_only"], 0)
        self.assertEqual(gate["summary"]["booked_below_gate"], 4)
        self.assertEqual(gate["summary"]["kicked_off_no_live_odds"], 0)
        self.assertEqual(gate["summary"]["no_live_odds_yet_pending"], 0)


if __name__ == "__main__":
    unittest.main()
