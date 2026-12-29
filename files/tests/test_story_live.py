"""NE2 tests: story selector LIVE as the GOAT Neural Engine's second engine.

Covers the NE2 patch to story_selector.py (staged copy in this dir's
parent) plus the ne2_packet_adapter:
  * live mode produces a pick per fixture (get_story_pick + run_board);
  * shadow mode produces picks but marks them shadow;
  * bad config fails closed to shadow; kill switch (config + env) works;
  * get_story_pick returns the documented verifier shape;
  * run_board writes story_picks_<date>.json + the shadow artefacts in
    BOTH modes, and the shadow rows validate under story_shadow.py.

Run from this staging dir:
  TMPDIR=$HOME/workspace/scratch/neural-engine/ne2-story-live \
    python3 -m unittest discover -s tests -v
"""
import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from ci_skip import require_fixture_or_skip

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
LIVE_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")
sys.path.insert(0, PARENT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)



def _write_ready_gate(out_dir):
    """Zero-fixture named empty-pack provenance gate record."""
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-02",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {
        "board_date": "2026-12-02", "generation_id": "gen1",
        "queried": 0, "consumed": 0, "unavailable": 0,
        "expired": 0, "pending": 0, "stop_reason": None,
        "structured_present": [],
        "acquired_fixture_count": 0,
        "acquired_fixture_coverage": dict(provenance),
        "empty_pack_provenance": dict(provenance)}
    with open(os.path.join(
            out_dir, "aimode_enrichment_census.json"), "w") as h:
        json.dump(census, h)
    with open(os.path.join(out_dir, "aimode_owner_job.json"),
              "w") as h:
        json.dump({"board_date": "2026-12-02",
                   "generation_id": "gen1", "tasks": []}, h)
    with open(os.path.join(out_dir, "aimode_owner_answers.json"),
              "w") as h:
        json.dump({}, h)


require_fixture_or_skip("live_files")

ss = _load("story_selector_ne2", os.path.join(PARENT, "story_selector.py"))
adapter = _load("ne2_packet_adapter",
                os.path.join(PARENT, "ne2_packet_adapter.py"))
story_shadow = _load("story_shadow_ne2",
                     os.path.join(LIVE_DIR, "story_shadow.py"))

EMPTY_ENV = {}  # isolate from any ambient GOAT_STORY_KILL_SWITCH


def packet():
    """A small but complete fixture packet (1X2 + O/U + BTTS + corners)."""
    event = {
        "eventId": "sr:match:10000001",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "outcomes": {
                "Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 0.5": 1.03, "Under 0.5": 12.00}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 1.5": 1.22, "Under 1.5": 4.20}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 2.5": 2.00, "Under 2.5": 1.85}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 3.5": 3.40, "Under 3.5": 1.32}},
            {"id": "19", "name": "BTTS", "status": 0, "outcomes": {
                "Yes": 1.90, "No": 1.90}},
            {"id": "20", "name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 8.5": 1.80, "Under 8.5": 2.00}},
            {"id": "20", "name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 9.5": 2.10, "Under 9.5": 1.75}},
            {"id": "20", "name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 10.5": 2.60, "Under 10.5": 1.50}},
        ]},
        "stats": {"form": [{"type": "W"}]},
        "external": {"fotmob": {"xg_home": {"xg": 8.0, "xg_conceded": 5.0,
                                             "played": 5},
                                "xg_away": {"xg": 6.0, "xg_conceded": 7.0,
                                            "played": 5}},
                     "elo": {"home": {"elo": 1800, "n": 10},
                             "away": {"elo": 1700, "n": 10}}},
        "statscoverage": {"xg_present": True},
    }
    fd_row = {"home": {"goals_for_home": 1.6, "goals_against_home": 1.1,
                       "att_home": 1.6, "def_home": 1.1, "n": 6,
                       "venue_n": 6, "rest_days": 5},
              "away": {"goals_for_away": 1.1, "goals_against_away": 1.4,
                       "att_away": 1.1, "def_away": 1.4, "n": 6,
                       "venue_n": 6, "rest_days": 4}}
    last5 = {"home": {"n": 5, "goals_for": 1.6, "goals_against": 1.0,
                      "corners": 5.0, "shots": 13.0, "fouls": 10.0,
                      "offsides": 2.0, "cards": 2.0,
                      "seq_corners": [5, 6, 4, 5, 5]},
             "away": {"n": 5, "goals_for": 1.1, "goals_against": 1.5,
                      "corners": 4.5, "shots": 11.0, "fouls": 11.0,
                      "offsides": 2.0, "cards": 2.5,
                      "seq_corners": [4, 5, 4, 5, 4]}}
    enrichment = {"injuries": [], "previews": [], "half_timeline": None}
    return event, fd_row, last5, enrichment


def three_events():
    ev, fd, l5, enr = packet()
    events, fds, l5s, enrs = [], {}, {}, {}
    for i in range(3):
        e = copy.deepcopy(ev)
        e["eventId"] = "sr:match:1000000%d" % (i + 1)
        events.append(e)
        fds[e["eventId"]] = copy.deepcopy(fd)
        l5s[e["eventId"]] = copy.deepcopy(l5)
        enrs[e["eventId"]] = copy.deepcopy(enr)
    return events, fds, l5s, enrs


class TestModeResolution(unittest.TestCase):
    def test_default_is_live_with_no_config_file(self):
        mode, problems = ss.resolve_story_mode(
            config_path="/nonexistent/story_params.json", env=EMPTY_ENV)
        self.assertEqual(mode, "live")
        self.assertEqual(problems, [])

    def test_staged_config_resolves_live(self):
        mode, problems = ss.resolve_story_mode(env=EMPTY_ENV)
        self.assertEqual(mode, "live")
        self.assertEqual(problems, [])

    def test_explicit_shadow_config(self):
        mode, _ = ss.resolve_story_mode(config={"mode": "shadow"},
                                        env=EMPTY_ENV)
        self.assertEqual(mode, "shadow")

    def test_bad_mode_fails_closed_to_shadow(self):
        for bad in ("bogus", "LIVE", "Live", 123, None, True, ""):
            mode, problems = ss.resolve_story_mode(
                config={"mode": bad}, env=EMPTY_ENV)
            self.assertEqual(mode, "shadow", bad)
            self.assertTrue(problems, bad)

    def test_non_dict_config_fails_closed(self):
        mode, problems = ss.resolve_story_mode(config=["live"],
                                               env=EMPTY_ENV)
        self.assertEqual(mode, "shadow")
        self.assertTrue(problems)

    def test_unreadable_config_file_fails_closed(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            f.write("{not json")
            path = f.name
        try:
            mode, problems = ss.resolve_story_mode(config_path=path,
                                                   env=EMPTY_ENV)
            self.assertEqual(mode, "shadow")
            self.assertTrue(problems)
        finally:
            os.unlink(path)

    def test_kill_switch_config_reverts_to_shadow(self):
        mode, problems = ss.resolve_story_mode(
            config={"mode": "live", "kill_switch": True}, env=EMPTY_ENV)
        self.assertEqual(mode, "shadow")
        self.assertTrue(any("kill switch" in p for p in problems))

    def test_kill_switch_env_reverts_to_shadow(self):
        mode, _ = ss.resolve_story_mode(
            config={"mode": "live"},
            env={"GOAT_STORY_KILL_SWITCH": "1"})
        self.assertEqual(mode, "shadow")
        for val in ("true", "YES", "on"):
            mode, _ = ss.resolve_story_mode(
                config={"mode": "live"},
                env={"GOAT_STORY_KILL_SWITCH": val})
            self.assertEqual(mode, "shadow", val)

    def test_kill_switch_env_off_does_not_revert(self):
        mode, _ = ss.resolve_story_mode(
            config={"mode": "live"},
            env={"GOAT_STORY_KILL_SWITCH": "0"})
        self.assertEqual(mode, "live")

    def test_bad_kill_switch_value_fails_closed(self):
        mode, problems = ss.resolve_story_mode(
            config={"mode": "live", "kill_switch": "yes"}, env=EMPTY_ENV)
        self.assertEqual(mode, "shadow")
        self.assertTrue(problems)


class TestGetStoryPick(unittest.TestCase):
    def test_shape_event_form(self):
        ev, fd, l5, enr = packet()
        pick = ss.get_story_pick(ev["eventId"], ev, mode="live",
                                 fd_row=fd, last5=l5, enrichment=enr,
                                 env=EMPTY_ENV)
        for key in ("market", "outcome", "odds", "specifier",
                    "story_scores", "confidence", "evidence"):
            self.assertIn(key, pick)
        self.assertIsInstance(pick["market"], str)
        self.assertIsInstance(pick["outcome"], str)
        self.assertIsInstance(pick["odds"], float)
        self.assertIsInstance(pick["specifier"], str)
        self.assertIsInstance(pick["story_scores"], dict)
        self.assertIsInstance(pick["confidence"], float)
        self.assertIsInstance(pick["evidence"], str)
        self.assertTrue(pick["evidence"])
        self.assertEqual(pick["mode"], "live")
        self.assertFalse(pick["no_bet"])
        self.assertGreater(pick["odds"], 1.0)
        self.assertGreaterEqual(pick["confidence"], 0.0)
        self.assertLessEqual(pick["confidence"], 100.0)

    def test_shape_bundle_form(self):
        ev, fd, l5, enr = packet()
        bundle = {"event": ev, "fd_row": fd, "last5": l5,
                  "enrichment": enr}
        pick = ss.get_story_pick(ev["eventId"], bundle, mode="live",
                                 env=EMPTY_ENV)
        self.assertEqual(pick["eventId"], ev["eventId"])
        self.assertIsInstance(pick["market"], str)
        self.assertEqual(pick["mode"], "live")

    def test_no_bet_shape(self):
        bad = {"eventId": "sr:match:99999999", "home": "A", "away": "B",
               "league": "X", "odds": {"markets": []}}
        pick = ss.get_story_pick(bad["eventId"], bad, mode="live",
                                 env=EMPTY_ENV)
        self.assertTrue(pick["no_bet"])
        self.assertIsNone(pick["market"])
        self.assertIsNone(pick["outcome"])
        self.assertIsNone(pick["odds"])
        self.assertEqual(pick["specifier"], "")
        self.assertIn("no_markets", pick["evidence"]
                      + str(pick["no_bet_reason_code"]))

    def test_never_raises(self):
        # A non-dict fixture_data blows up inside the try and must still
        # return a pick-shaped no-bet record, never raise.
        pick = ss.get_story_pick("sr:match:1", "not-a-dict", mode="live",
                                 env=EMPTY_ENV)
        self.assertTrue(pick["no_bet"])
        self.assertIn("error", pick["evidence"].lower())
        self.assertIsNone(pick["market"])
        # And a bare event dict with no inventory is a clean no-bet.
        pick2 = ss.get_story_pick("sr:match:1", {}, mode="live",
                                  env=EMPTY_ENV)
        self.assertTrue(pick2["no_bet"])
        self.assertEqual(pick2["no_bet_reason_code"], "no_markets")

    def test_bad_explicit_mode_fails_closed(self):
        ev, fd, l5, enr = packet()
        pick = ss.get_story_pick(ev["eventId"], ev, mode="bogus",
                                 fd_row=fd, last5=l5, enrichment=enr,
                                 env=EMPTY_ENV)
        self.assertEqual(pick["mode"], "shadow")
        self.assertIsInstance(pick["market"], str)

    def test_live_and_shadow_pick_same_market(self):
        # Mode changes the label, not the selection logic.
        ev, fd, l5, enr = packet()
        live = ss.get_story_pick(ev["eventId"], ev, mode="live",
                                 fd_row=fd, last5=l5, enrichment=enr,
                                 env=EMPTY_ENV)
        shadow = ss.get_story_pick(ev["eventId"], ev, mode="shadow",
                                   fd_row=fd, last5=l5, enrichment=enr,
                                   env=EMPTY_ENV)
        self.assertEqual((live["market"], live["outcome"], live["odds"]),
                         (shadow["market"], shadow["outcome"],
                          shadow["odds"]))
        self.assertEqual(live["mode"], "live")
        self.assertEqual(shadow["mode"], "shadow")


class TestOutcomeMapping(unittest.TestCase):
    def test_every_leg_shape(self):
        cases = [
            ({"market": "Over/Under", "line": 2.5},
             ("Over/Under", "Over 2.5")),
            ({"market": "Over/Under", "line": 1.0},
             ("Over/Under", "Over 1")),
            ({"market": "Double Chance", "line": None,
              "outcome": "Home or Draw"},
             ("Double Chance", "Home or Draw")),
            ({"market": "Goal Bounds", "line": "1-3", "outcome": "1-3"},
             ("Goal Bounds", "1-3")),
            ({"market": "To Qualify", "line": None, "outcome": "Home"},
             ("To Qualify", "Home")),
            ({"market": "1X2 & Over/Under", "line": None,
              "outcome": "Home & Over 1.5"},
             ("1X2 & Over/Under", "Home & Over 1.5")),
            ({"market": "2nd Half - Double Chance", "line": None,
              "outcome": "Home or Draw"},
             ("2nd Half - Double Chance", "Home or Draw")),
            ({"market": "1X2", "line": None, "team": "home"},
             ("1X2", "Home")),
            ({"market": "1X2", "line": None, "team": "away"},
             ("1X2", "Away")),
            ({"market": "DNB", "line": None, "team": "away"},
             ("Draw No Bet", "Away")),
            ({"market": "AH", "line": 1.5, "team": "home"},
             ("Handicap", "Home (+1.5)")),
            ({"market": "AH", "line": -1.0, "team": "away"},
             ("Handicap", "Away (-1)")),
            ({"market": "Win Either Half", "line": None, "team": "home"},
             ("Home To Win Either Half", "Yes")),
            ({"market": "Both Halves Under 1.5 - No", "line": None},
             ("Both Halves Under X.5", "No")),
            ({"market": "Total Corners", "line": 9.5},
             ("Corners - Over/Under", "Over 9.5")),
            ({"market": "Team Home Corners", "line": 3.5},
             ("Home Team Total Corners", "Over 3.5")),
        ]
        for leg, (want_market, want_outcome) in cases:
            self.assertEqual(ss.engine_market_for_leg(leg), want_market,
                             leg)
            self.assertEqual(ss.outcome_for_leg(leg), want_outcome, leg)

    def test_unknown_leg_never_raises(self):
        self.assertIsNone(ss.outcome_for_leg({}))
        self.assertIsNone(ss.outcome_for_leg(None))
        self.assertIsNone(ss.outcome_for_leg({"market": "1X2"}))
        self.assertEqual(ss.engine_market_for_leg({}), None)


class TestRunBoard(unittest.TestCase):
    def run_board(self, mode, out):
        _write_ready_gate(out)
        events, fds, l5s, enrs = three_events()
        return ss.run_board(events, fd_by_id=fds, last5_by_id=l5s,
                            enrichment_by_id=enrs, out_dir=out,
                            run_date="2026-12-02", mode=mode,
                            env=EMPTY_ENV), events

    def test_live_board_pick_per_fixture_and_files(self):
        with tempfile.TemporaryDirectory() as d:
            res, events = self.run_board("live", d)
            self.assertEqual(res["mode"], "live")
            self.assertEqual(len(res["picks"]), 3)
            self.assertEqual(len(res["verdicts"]), 3)
            self.assertTrue(all(p["mode"] == "live"
                                for p in res["picks"]))
            self.assertTrue(all(isinstance(p["market"], str)
                                for p in res["picks"]))
            for name in ("story_picks_2026-12-02.json",
                         "story_verdicts.json", "story_benchmark.json",
                         "story_shadow_rows_2026-12-02.json"):
                self.assertTrue(os.path.isfile(os.path.join(d, name)),
                                name)
            doc = _load_json(os.path.join(d, "story_picks_2026-12-02.json"))
            self.assertEqual(doc["mode"], "live")
            self.assertEqual(doc["n_picks"], 3)
            self.assertEqual(len(doc["picks"]), 3)
            verdicts = _load_json(os.path.join(d, "story_verdicts.json"))
            self.assertEqual(verdicts["mode"], "live")

    def test_shadow_board_still_records_and_marks_shadow(self):
        with tempfile.TemporaryDirectory() as d:
            res, events = self.run_board("shadow", d)
            self.assertEqual(res["mode"], "shadow")
            self.assertTrue(all(p["mode"] == "shadow"
                                for p in res["picks"]))
            self.assertTrue(all(isinstance(p["market"], str)
                                for p in res["picks"]))
            doc = _load_json(os.path.join(d, "story_picks_2026-12-02.json"))
            self.assertEqual(doc["mode"], "shadow")
            rows = _load_json(os.path.join(d, "story_shadow_rows_2026-12-02.json"))["rows"]
            self.assertEqual(len(rows), 3)
            self.assertTrue(all(r["track"] == "shadow" for r in rows))

    def test_live_board_still_writes_shadow_rows(self):
        # Calibration continues in live mode: the rows file exists and
        # the rows validate under story_shadow.py.
        with tempfile.TemporaryDirectory() as d:
            res, _ = self.run_board("live", d)
            rows = _load_json(os.path.join(d, "story_shadow_rows_2026-12-02.json"))["rows"]
            self.assertEqual(len(rows), 3)
            self.assertTrue(all(r["track"] == "live" for r in rows))
            for r in rows:
                for key in ("eventId", "story", "track", "p", "p_v3",
                            "p_claimed", "odds", "outcome", "date"):
                    self.assertIn(key, r)
                self.assertIsNone(r["outcome"])  # unsettled
            # Unsettled rows score cleanly (n_decided 0, no crash).
            by_story = {}
            for r in rows:
                by_story.setdefault(r["story"], []).append(r)
            for story, srows in by_story.items():
                stats = story_shadow.story_stats(srows)
                self.assertEqual(stats["n_decided"], 0)
                promo = story_shadow.promote_story(story, srows)
                self.assertEqual(promo["decision"], "hold")

    def test_run_shadow_board_unchanged(self):
        # The old entry point still forces shadow even with a live config.
        events, fds, l5s, enrs = three_events()
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            res = ss.run_shadow_board(
                events, fd_by_id=fds, last5_by_id=l5s,
                enrichment_by_id=enrs, out_dir=d, run_date="2026-12-02")
            self.assertTrue(all(v["mode"] == "shadow"
                                for v in res["verdicts"]))
            doc = _load_json(os.path.join(d, "story_verdicts.json"))
            self.assertEqual(doc["mode"], "shadow")

    def test_bad_explicit_mode_fails_closed(self):
        events, fds, l5s, enrs = three_events()
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            res = ss.run_board(events, fd_by_id=fds, last5_by_id=l5s,
                               enrichment_by_id=enrs, out_dir=d,
                               run_date="2026-12-02", mode="bogus",
                               env=EMPTY_ENV)
            self.assertEqual(res["mode"], "shadow")
            self.assertTrue(res["params_problems"])

    def test_select_fixture_default_mode_is_live_from_staged_config(self):
        ev, fd, l5, enr = packet()
        v = ss.select_fixture(ev, fd_row=fd, last5=l5, enrichment=enr,
                              env=EMPTY_ENV)
        self.assertEqual(v["mode"], "live")


class TestPacketAdapter(unittest.TestCase):
    def test_fd_row_maps_venue_rates(self):
        block = {"covered": True,
                 "teams": {
                     "home": {"season_rates": {
                         "goals_for_home": 2.0, "goals_against_home": 1.0,
                         "matches_home": 6}},
                     "away": {"season_rates": {
                         "goals_for_away": 1.2, "goals_against_away": 1.8,
                         "matches_away": 5}}}}
        row = adapter.fd_row_for(block)
        self.assertEqual(row["home"]["goals_for_home"], 2.0)
        self.assertEqual(row["home"]["venue_n"], 6)
        self.assertEqual(row["away"]["goals_against_away"], 1.8)
        self.assertEqual(row["away"]["n"], 5)
        self.assertEqual(adapter.fd_row_for({"covered": False}), {})
        self.assertEqual(adapter.fd_row_for(None), {})

    def test_last5_aggregates_counts(self):
        enr = {"non_goal_rates": {
            "home": {"matches_with_data": 5,
                     "corners": {"for_avg": 5.0},
                     "shots_on_target": {"for_avg": 4.0},
                     "shots_off_target": {"for_avg": 3.0},
                     "shots_blocked": {"for_avg": 1.0},
                     "fouls": {"for_avg": 10.0},
                     "offsides": {"for_avg": 2.0},
                     "yellow_cards": {"for_avg": 1.5},
                     "red_cards": {"for_avg": 0.5},
                     "per_match": [
                         {"usable": True, "corners_for": 5,
                          "goal_attempts_for": 12, "fouls_for": 9,
                          "offsides_for": 2, "yellow_cards_for": 1,
                          "red_cards_for": 0}]},
            "away": {"matches_with_data": 5}},
            "goal_timing_halves": {
                "home": {"avg_1h_goals_for": 0.5, "avg_2h_goals_for": 1.0,
                         "avg_1h_goals_against": 0.6,
                         "avg_2h_goals_against": 1.2},
                "away": {"avg_1h_goals_for": 0.6, "avg_2h_goals_for": 0.7,
                         "avg_1h_goals_against": 1.3,
                         "avg_2h_goals_against": 1.1}}}
        l5 = adapter.last5_for(enr)
        self.assertEqual(l5["home"]["n"], 5)
        self.assertAlmostEqual(l5["home"]["goals_for"], 1.5)
        self.assertAlmostEqual(l5["home"]["goals_against"], 1.8)
        self.assertAlmostEqual(l5["home"]["corners"], 5.0)
        self.assertAlmostEqual(l5["home"]["shots"], 8.0)
        self.assertAlmostEqual(l5["home"]["cards"], 2.0)
        self.assertEqual(l5["home"]["seq_corners"], [5.0])
        self.assertEqual(adapter.last5_for({}), {})
        self.assertEqual(adapter.last5_for(None), {})

    def test_enrichment_collects_injuries(self):
        enr = {"enrichment": {"squad_availability": {
            "home": {"confirmed_injuries_gismo": {
                "value": [{"player": "X"}]}},
            "away": {"confirmed_injuries_gismo": {"value": None}}}}}
        out = adapter.enrichment_for(enr)
        # F-353: decision shape, not flat list (was shape-dead).
        self.assertEqual(out["injuries"]["home"]["confirmed_missing"], ["X"])
        self.assertEqual(out["injuries"]["home"]["missing_usual_starters"], 1)
        self.assertEqual(out["injuries"]["away"]["missing_usual_starters"], 0)
        self.assertEqual(out["previews"], [])
        self.assertIsNone(out["half_timeline"])


if __name__ == "__main__":
    unittest.main()
