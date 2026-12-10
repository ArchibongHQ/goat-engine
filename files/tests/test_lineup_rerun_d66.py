#!/usr/bin/env python3
"""test_lineup_rerun_d66.py — D-66 pre-kickoff lineup re-run, flag-only.

Tests the flag, the expected-XI baseline + materiality rule, the
lambda re-derivation, the re-score, the step itself (flag OFF is a
no-op; flag ON reports which booked legs the lineup news moves),
and the CLI on a synthetic run folder.

Stdlib only (unittest). Run from the repo root:
    python3 -m unittest files.tests.test_lineup_rerun_d66 -v
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import goat_pricing as gp
import lineup_rerun as RR


def _xi(names):
    """One side's XI in the stored-packet shape (quarantined names)."""
    return [{"player_name_quarantined": n} for n in names]


def _packet(event_id, home_xi, away_xi, date="2026-12-10"):
    return {"livescore": {event_id: {
        "event_id": event_id, "coverage_lineup": 2,
        "squads": {
            "home": {"formation": "4-3-3", "xi": _xi(home_xi),
                     "substitutes": []},
            "away": {"formation": "4-3-3", "xi": _xi(away_xi),
                     "substitutes": []}}}}}


def _names(prefix, n=11):
    return ["%s, Player %02d" % (prefix, i) for i in range(1, n + 1)]


EV = "sr:match:100"
HOME = "Home FC"
AWAY = "Away FC"
HOME_XI = _names("Home")
AWAY_XI = _names("Away")


def _leg(**kw):
    leg = {"eventId": EV, "home": HOME, "away": AWAY,
           "market_family": "1x2", "market": "1X2",
           "outcome": "Home", "specifier": "", "odds": 2.10,
           "raw_prob": 50.0, "value_edge": 5.0,
           "kickoff_wat": "2026-12-10 20:00:00+01:00"}
    leg.update(kw)
    return leg


class FlagCase(unittest.TestCase):
    def test_default_off(self):
        os.environ.pop("GOAT_D66_LINEUP_RERUN", None)
        self.assertFalse(RR.lineup_rerun_enabled())

    def test_on_values(self):
        for val in ("1", "true", "yes", "True", "YES"):
            os.environ["GOAT_D66_LINEUP_RERUN"] = val
            self.assertTrue(RR.lineup_rerun_enabled(), val)

    def test_off_values(self):
        for val in ("0", "false", "no", ""):
            os.environ["GOAT_D66_LINEUP_RERUN"] = val
            self.assertFalse(RR.lineup_rerun_enabled(), val)


class BaselineCase(unittest.TestCase):
    def _records(self):
        # Three prior dates; Home FC's XI changes once (Player 11 out,
        # Newcomer in, on the most recent date).
        recs = []
        for date, home_xi in (("2026-12-07", HOME_XI),
                              ("2026-12-08", HOME_XI),
                              ("2026-12-09", HOME_XI[:10] + ["Newcomer, Ned"])):
            pkt = _packet(EV, home_xi, AWAY_XI, date)
            evs = {EV: {"home": HOME, "away": AWAY}}
            recs.extend(RR.xi_records_from_packet(pkt, evs, date))
        return recs

    def test_records_from_packet(self):
        recs = self._records()
        home = [r for r in recs if r["team"] == HOME]
        self.assertEqual(len(home), 3)
        self.assertEqual(home[-1]["xi"][10], "Newcomer, Ned")
        self.assertEqual(home[-1]["date"], "2026-12-09")

    def test_no_coverage_yields_no_record(self):
        pkt = {"livescore": {EV: {"event_id": EV,
                                  "coverage": "no_lineup_coverage",
                                  "coverage_lineup": 0}}}
        recs = RR.xi_records_from_packet(pkt, {EV: {"home": HOME,
                                                    "away": AWAY}},
                                         "2026-12-09")
        self.assertEqual(recs, [])

    def test_missing_team_names_yield_no_record(self):
        pkt = _packet(EV, HOME_XI, AWAY_XI)
        recs = RR.xi_records_from_packet(pkt, {}, "2026-12-09")
        self.assertEqual(recs, [])

    def test_build_expected_xi_most_recent(self):
        recs = self._records()
        base = RR.build_expected_xi(recs, HOME)
        self.assertEqual(base["xi"][10], "Newcomer, Ned")
        self.assertEqual(base["as_of"], "2026-12-09")
        self.assertEqual(base["prior_matches"], 3)

    def test_build_expected_xi_unknown_team_is_none(self):
        recs = self._records()
        self.assertIsNone(RR.build_expected_xi(recs, "No Such FC"))

    def test_regular_starters(self):
        recs = self._records()
        regs = RR.regular_starters(recs, HOME)
        # Players 01-10 started all 3; Player 11 started 2 of 3 and is
        # NOT in the most recent XI, so not regular; Newcomer started
        # only the most recent, so not regular (needs >= 2 of 3).
        self.assertEqual(len(regs["regular"]), 10)
        self.assertNotIn("Home, Player 11", regs["regular"])
        self.assertNotIn("Newcomer, Ned", regs["regular"])
        self.assertEqual(regs["prior_matches"], 3)

    def test_single_prior_xi_is_the_whole_baseline(self):
        pkt = _packet(EV, HOME_XI, AWAY_XI)
        recs = RR.xi_records_from_packet(pkt, {EV: {"home": HOME,
                                                    "away": AWAY}},
                                         "2026-12-09")
        regs = RR.regular_starters(recs, HOME)
        self.assertEqual(len(regs["regular"]), 11)
        self.assertEqual(regs["prior_matches"], 1)

    def test_material_absences_counts_regulars_only(self):
        recs = self._records()
        # Confirmed XI drops Player 01 (regular) and Player 11
        # (not regular — only 2 of 3 starts and absent most recently).
        # Only Player 01 counts.
        confirmed = HOME_XI[1:10] + ["Newcomer, Ned", "Standin, Sam"]
        out = RR.material_absences(confirmed, recs, HOME)
        self.assertEqual(out["missing"], ["Home, Player 01"])
        self.assertEqual(out["n_missing"], 1)
        # Standin is in the confirmed XI but not the expected XI: a
        # surprise inclusion — reported, never counted as a shift.
        self.assertIn("Standin, Sam", out["surprise_inclusions"])
        self.assertNotIn("Standin, Sam", out["missing"])


class ProbabilityCase(unittest.TestCase):
    LAM_H, LAM_A = 1.6, 1.2

    def test_1x2_matches_goat_pricing_grid(self):
        leg = _leg(market_family="1x2", outcome="Home")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        ph, _, _ = gp._poisson_1x2(self.LAM_H, self.LAM_A)
        self.assertAlmostEqual(prob, ph * 100.0, places=6)

    def test_totals_over_under(self):
        leg = _leg(market_family="totals", outcome="Over 2.5",
                   specifier="total=2.5")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertAlmostEqual(
            prob, gp.poisson_over(self.LAM_H + self.LAM_A, 2.5) * 100.0,
            places=6)
        leg["outcome"] = "Under 2.5"
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertAlmostEqual(
            prob, gp.poisson_under(self.LAM_H + self.LAM_A, 2.5) * 100.0,
            places=6)

    def test_team_totals_uses_one_side(self):
        leg = _leg(market_family="team_totals", market="Home O/U",
                   outcome="Over 1.5", specifier="total=1.5")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertAlmostEqual(prob, gp.poisson_over(self.LAM_H, 1.5) * 100.0,
                               places=6)

    def test_asian_handicap_home_line_is_hcp(self):
        # Grading convention: bookie hcp is the HOME handicap; the
        # away line is -hcp. Home -1.5 at lam 1.6/1.2.
        leg = _leg(market_family="asian_handicap", market="Asian Handicap",
                   outcome="Home", specifier="hcp=-1.5")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        cover, _ = gp.ah_cover_prob(self.LAM_H, self.LAM_A, -1.5, "home")
        self.assertAlmostEqual(prob, cover * 100.0, places=6)
        leg["outcome"] = "Away"
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        cover, _ = gp.ah_cover_prob(self.LAM_H, self.LAM_A, 1.5, "away")
        self.assertAlmostEqual(prob, cover * 100.0, places=6)

    def test_handicap_3way_from_outcome_label(self):
        leg = _leg(market_family="handicap_3way", market="Handicap",
                   outcome="Away (0:2)", specifier="hcp=0:2")
        prob, detail = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertIsNotNone(prob)
        self.assertTrue(0.0 < prob < 100.0)
        # Disagreeing specifier is refused, never guessed.
        leg["specifier"] = "hcp=1:0"
        prob, detail = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertIsNone(prob)
        self.assertIn("disagree", detail["reason"])

    def test_dnb_dc_btts(self):
        leg = _leg(market_family="draw_no_bet", market="Draw No Bet",
                   outcome="Home")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        ph, pd, _ = gp._poisson_1x2(self.LAM_H, self.LAM_A)
        # NE28/F3: the DNB chance is the push-adjusted win probability
        # p_win / (1 - p_draw) — never p_win + 0.5 * p_draw.
        self.assertAlmostEqual(prob, (ph / (1.0 - pd)) * 100.0, places=6)
        leg = _leg(market_family="double_chance", market="Double Chance",
                   outcome="Home or Draw")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        _, _, pa = gp._poisson_1x2(self.LAM_H, self.LAM_A)
        self.assertAlmostEqual(prob, (1.0 - pa) * 100.0, places=6)
        leg = _leg(market_family="btts", market="Both Teams To Score",
                   outcome="Yes")
        prob, _ = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        import math
        want = (1 - math.exp(-self.LAM_H)) * (1 - math.exp(-self.LAM_A))
        self.assertAlmostEqual(prob, want * 100.0, places=6)

    def test_uncovered_family_is_not_invented(self):
        leg = _leg(market_family="corners", market="Home Team Total Corners",
                   outcome="Over 3.5", specifier="total=3.5")
        prob, detail = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertIsNone(prob)
        self.assertIn("not covered", detail["reason"])

    def test_unparseable_specifier_is_refused(self):
        leg = _leg(market_family="totals", outcome="Over 2.5",
                   specifier="total=banana")
        prob, detail = RR.probability_for_leg(self.LAM_H, self.LAM_A, leg)
        self.assertIsNone(prob)


class RescoreCase(unittest.TestCase):
    def test_one_missing_regular_moves_probability_down(self):
        leg = _leg()
        # Baseline re-derivation must reproduce the recorded raw_prob
        # within tolerance: set raw_prob to the grid value.
        ph, _, _ = gp._poisson_1x2(1.6, 1.2)
        leg["raw_prob"] = round(ph * 100.0, 2)
        out = RR.rescore_leg(leg, 1.6, 1.2,
                             missing_home=["Home, Player 01"],
                             missing_away=[])
        self.assertEqual(out["decision"], "rescored")
        self.assertLess(out["new_prob"], out["baseline_prob"])
        self.assertLess(out["new_edge"], out["old_edge"])
        self.assertEqual(out["missing_home"], ["Home, Player 01"])
        self.assertAlmostEqual(out["nominal_shift_home"], 0.15, places=6)
        # Net shift is the signed deduction on the weakened side's
        # lambda: 0.15 nominal, 10% kept, so -0.015.
        self.assertAlmostEqual(out["net_shift_home"], -0.015, places=6)
        self.assertFalse(out["moved"])  # edge 5.0 minus ~0.3 stays > 0

    def test_moved_when_edge_crosses_zero(self):
        leg = _leg()
        ph, _, _ = gp._poisson_1x2(1.6, 1.2)
        leg["raw_prob"] = round(ph * 100.0, 2)
        leg["value_edge"] = 0.2
        # Heavy rotation (3 missing) -> nominal 0.35, net 0.035.
        out = RR.rescore_leg(leg, 1.6, 1.2,
                             missing_home=["Home, Player 01",
                                         "Home, Player 02",
                                         "Home, Player 03"],
                             missing_away=[])
        self.assertTrue(out["moved"])
        self.assertLessEqual(out["new_edge"], 0.0)

    def test_rederivation_gap_is_not_trusted(self):
        leg = _leg()
        leg["raw_prob"] = 90.0  # grid says ~50%; gap far over tolerance
        out = RR.rescore_leg(leg, 1.6, 1.2,
                             missing_home=["Home, Player 01"],
                             missing_away=[])
        self.assertEqual(out["decision"], "not_rescored")
        self.assertIn("does not reproduce", out["reason"])


class StepCase(unittest.TestCase):
    NOW = datetime(2026, 12, 10, 18, 30, tzinfo=timezone.utc)

    def _setup(self):
        # Three prior XIs for both teams (regulars = all 11).
        recs = []
        for date in ("2026-12-07", "2026-12-08", "2026-12-09"):
            pkt = _packet(EV, HOME_XI, AWAY_XI, date)
            evs = {EV: {"home": HOME, "away": AWAY}}
            recs.extend(RR.xi_records_from_packet(pkt, evs, date))
        # Today's confirmed XI: home drops Player 01 (regular).
        confirmed_home = HOME_XI[1:]
        confirmed_home.append("Standin, Sam")
        lineups = {EV: {"home": {"team": HOME, "formation": "4-3-3",
                                 "xi": confirmed_home, "substitutes": []},
                        "away": {"team": AWAY, "formation": "4-3-3",
                                 "xi": AWAY_XI, "substitutes": []},
                        "source": "livescore_squads", "status": "ok"}}
        ph, _, _ = gp._poisson_1x2(1.6, 1.2)
        return recs, lineups, round(ph * 100.0, 2)

    def test_flag_off_is_a_no_op(self):
        os.environ.pop("GOAT_D66_LINEUP_RERUN", None)
        legs = [_leg()]
        snapshot = copy.deepcopy(legs)
        out = RR.run_lineup_rerun(legs, {}, [], {}, self.NOW)
        self.assertEqual(out["status"], "flag_off")
        self.assertEqual(legs, snapshot)

    def test_flag_on_reports_moved_legs(self):
        os.environ["GOAT_D66_LINEUP_RERUN"] = "1"
        try:
            recs, lineups, raw = self._setup()
            legs = [_leg(raw_prob=raw, value_edge=0.2)]
            out = RR.run_lineup_rerun(legs, lineups, recs,
                                      {EV: (1.6, 1.2)}, self.NOW)
        finally:
            os.environ.pop("GOAT_D66_LINEUP_RERUN", None)
        self.assertEqual(out["status"], "on")
        self.assertEqual(out["summary"]["checked"], 1)
        self.assertEqual(out["summary"]["rescored"], 1)
        self.assertEqual(out["summary"]["moved"], 1)
        rec = out["legs"][0]
        self.assertEqual(rec["decision"], "rescored")
        self.assertTrue(rec["moved"])
        self.assertEqual(rec["missing_home"], ["Home, Player 01"])
        self.assertIn("Home, Player 01", out["report_text"])

    def test_flag_on_honest_no_data_paths(self):
        os.environ["GOAT_D66_LINEUP_RERUN"] = "1"
        try:
            recs, lineups, raw = self._setup()
            legs = [
                # No lineup for this fixture.
                _leg(eventId="sr:match:200", raw_prob=raw),
                # No baseline for this team.
                _leg(eventId="sr:match:300", home="Unknown FC",
                     away="Other FC", raw_prob=raw),
                # Already kicked off.
                _leg(kickoff_wat="2026-12-10 17:00:00+01:00",
                     raw_prob=raw),
                # No lambdas recorded.
                _leg(eventId="sr:match:400", raw_prob=raw),
                # Family the re-derivation does not cover.
                _leg(eventId="sr:match:500", market_family="corners",
                     market="Home Team Total Corners",
                     outcome="Over 3.5", specifier="total=3.5",
                     raw_prob=raw),
            ]
            lineups2 = dict(lineups)
            lineups2["sr:match:300"] = lineups[EV]
            lineups2["sr:match:400"] = lineups[EV]
            lineups2["sr:match:500"] = lineups[EV]
            out = RR.run_lineup_rerun(
                legs, lineups2, recs,
                {EV: (1.6, 1.2), "sr:match:300": (1.6, 1.2),
                 "sr:match:500": (1.6, 1.2)}, self.NOW)
        finally:
            os.environ.pop("GOAT_D66_LINEUP_RERUN", None)
        by_event = {r["eventId"]: r for r in out["legs"]}
        self.assertIn("no confirmed lineup",
                      by_event["sr:match:200"]["reason"])
        self.assertIn("no expected-XI baseline",
                      by_event["sr:match:300"]["reason"])
        self.assertEqual(by_event[EV]["decision"], "skipped")
        self.assertEqual(by_event[EV]["reason"], "kicked_off")
        self.assertIn("no lambdas",
                      by_event["sr:match:400"]["reason"])
        corners = [r for r in out["legs"]
                   if r.get("market_family") == "corners"][0]
        self.assertIn("not covered", corners["reason"])
        self.assertEqual(out["summary"]["rescored"], 0)

    def test_no_material_change_when_xi_intact(self):
        os.environ["GOAT_D66_LINEUP_RERUN"] = "1"
        try:
            recs, lineups, raw = self._setup()
            lineups[EV]["home"]["xi"] = HOME_XI  # nobody missing
            legs = [_leg(raw_prob=raw)]
            out = RR.run_lineup_rerun(legs, lineups, recs,
                                      {EV: (1.6, 1.2)}, self.NOW)
        finally:
            os.environ.pop("GOAT_D66_LINEUP_RERUN", None)
        self.assertEqual(out["legs"][0]["decision"], "no_material_change")
        self.assertEqual(out["summary"]["moved"], 0)


class CliCase(unittest.TestCase):
    def _run_dir(self, root):
        run = os.path.join(root, "2026-12-10")
        os.makedirs(os.path.join(run, "analysis_results"))
        # One verdict (the board pick) + one booked leg in slips.json.
        ph, _, _ = gp._poisson_1x2(1.6, 1.2)
        verdict = _leg(raw_prob=round(ph * 100.0, 2), value_edge=5.0)
        verdict["verdict"] = "SELECTION"
        with open(os.path.join(run, "analysis_results", "batch_1.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"batch": 1, "verdicts": [verdict]}, f)
        with open(os.path.join(run, "slips.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"slips": [{"name": "3 odds", "legs": [dict(verdict)]}]},
                      f)
        with open(os.path.join(run, "livescore_packet_2026-12-10.json"),
                  "w", encoding="utf-8") as f:
            json.dump(_packet(EV, HOME_XI[1:] + ["Standin, Sam"], AWAY_XI), f)
        with open(os.path.join(run, "lambdas.json"), "w",
                  encoding="utf-8") as f:
            json.dump({EV: [1.6, 1.2]}, f)
        # One prior packet for the baseline.
        prior = os.path.join(root, "2026-12-09")
        os.makedirs(prior)
        with open(os.path.join(prior, "livescore_packet_2026-12-09.json"),
                  "w", encoding="utf-8") as f:
            json.dump(_packet(EV, HOME_XI, AWAY_XI), f)
        with open(os.path.join(prior, "events.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{"eventId": EV, "home": HOME, "away": AWAY}], f)
        return run

    def test_cli_flag_off_leaves_inputs_byte_identical(self):
        with tempfile.TemporaryDirectory(dir="/home/hatch/workspace/scratch/d66-lineup-rerun") as root:
            run = self._run_dir(root)
            before = {}
            for name in ("slips.json",
                         "analysis_results/batch_1.json",
                         "livescore_packet_2026-12-10.json"):
                with open(os.path.join(run, name), "rb") as f:
                    before[name] = f.read()
            env = dict(os.environ)
            env.pop("GOAT_D66_LINEUP_RERUN", None)
            rc = RR.main(["--run-dir", run, "--now",
                          "2026-12-10T18:30:00+00:00"], env=env)
            self.assertEqual(rc, 0)
            for name, data in before.items():
                with open(os.path.join(run, name), "rb") as f:
                    self.assertEqual(f.read(), data, name)
            report = json.load(open(os.path.join(
                run, "lineup_rerun_2026-12-10.json"), encoding="utf-8"))
            self.assertEqual(report["status"], "flag_off")

    def test_cli_flag_on_writes_report(self):
        with tempfile.TemporaryDirectory(dir="/home/hatch/workspace/scratch/d66-lineup-rerun") as root:
            run = self._run_dir(root)
            env = dict(os.environ)
            env["GOAT_D66_LINEUP_RERUN"] = "1"
            rc = RR.main(["--run-dir", run, "--now",
                          "2026-12-10T18:30:00+00:00"], env=env)
            self.assertEqual(rc, 0)
            report = json.load(open(os.path.join(
                run, "lineup_rerun_2026-12-10.json"), encoding="utf-8"))
            self.assertEqual(report["status"], "on")
            self.assertEqual(report["summary"]["checked"], 1)


if __name__ == "__main__":
    unittest.main()
