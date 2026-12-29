"""D-25 regression tests: plausibility quarantine + H2H as a match list.

Decision D-25 (ORACLE vs GOAT AI decisions report, 10 Dec 2026;
ORACLE-AUDIT.md section 6 item 6, A6 item 19; 30 Nov audit Issues 4-5):
per-competition bounds on every rate field (a field outside its bounds
is quarantined and the fixture's data tier drops until cleared, never
silently used); head-to-head stored as a list of matches (dates,
scores) so the average can always be recomputed; H2H moves the
expected total by at most 10%, only from same-competition meetings
within 36 months, minimum 3 meetings.

The 30 Nov audit case: a corrupted H2H average of 11 goals per game
drove the number-one pick of the day (AFC Chindia Targoviste v SCM
Ramnicu Valcea, "Both Halves Under 1.5 -- No" @ 1.22, justified by
"Head to head averages 11 goals, winning 100% of meetings").

Run:  python3 -m unittest tests.test_d25_h2h_quarantine -v
        (from the files/ dir)
"""
import calendar
import copy
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", os.path.join(PARENT, "story_selector.py"))
rq = _load("rate_quarantine", os.path.join(PARENT, "rate_quarantine.py"))
_tsp = _load("test_story_selector",
             os.path.join(HERE, "test_story_selector.py"))
full_enriched_packet = _tsp.full_enriched_packet

# The packet kicks off 2026-12-02 20:00 WAT (19:00 UTC).
KICKOFF_UTS = calendar.timegm((2026, 12, 2, 19, 0, 0, 0, 0, 0))
TID, UTID = 1001, 101  # the packet fixture's competition


def _uts(y, m, d):
    return calendar.timegm((y, m, d, 20, 0, 0, 0, 0, 0))


def _meeting(mid, y, m, d, home_g, away_g, tid=TID, utid=UTID,
             home_uid=111, away_uid=222, swap=False):
    """One gismo versusrecent past meeting (home side = packet home
    unless swap=True)."""
    h_uid, a_uid = (away_uid, home_uid) if swap else (home_uid, away_uid)
    winner = "home" if home_g > away_g else ("away" if away_g > home_g
                                             else "draw")
    return {
        "_id": mid, "_tid": tid, "_utid": utid, "_seasonid": 2026,
        "time": {"date": "%02d/%02d/%02d" % (d, m, y % 100),
                 "uts": _uts(y, m, d)},
        "teams": {"home": {"uid": h_uid, "name": "Highfield United"},
                  "away": {"uid": a_uid, "name": "Lowtown Rovers"}},
        "periods": {"ft": {"home": home_g, "away": away_g}},
        "result": {"home": home_g, "away": away_g, "winner": winner},
    }


def _envelope(meetings, event_id=10000001, tid=TID, utid=UTID):
    """A production-shape stats_team_versusrecent envelope."""
    return [{"event": "stats_team_versusrecent", "data": {
        "upcomingmatches": [{"_id": event_id, "_tid": tid, "_utid": utid,
                             "time": {"uts": KICKOFF_UTS}}],
        "tournaments": {str(tid): {"name": "Premier League",
                                   "_rcid": 1, "_utid": utid}},
        "matches": meetings}}]


def _packet_with_h2h(envelope):
    event, fd_row, last5, enr = full_enriched_packet()
    event["stats"]["h2h"] = envelope
    return event, fd_row, last5, enr


def _central(event, fd_row, last5, enr):
    """(feats, central, adjustments) for one packet."""
    feats = ss.build_features(event, fd_row, last5, enr)
    lh, la = ss.stats_lambdas(feats)
    central, adjustments = ss.central_estimate(feats, lh, la)
    return feats, central, adjustments


def _h2h_adj(adjustments):
    for adj in adjustments:
        if adj.get("name") == "h2h":
            return adj
    return None


class TestRateBounds(unittest.TestCase):
    """The bounds themselves (rate_quarantine.check_rate)."""

    def test_eleven_goals_per_game_is_out_of_bounds(self):
        ok, why = rq.check_rate("h2h_avg_goals", 11.0)
        self.assertFalse(ok)
        self.assertIn("11.000", why)

    def test_legitimate_rates_pass(self):
        for field, value in (("h2h_avg_goals", 2.75),
                             ("goals_for_pg", 1.6),
                             ("xg_pg", 1.5),
                             ("corners_pg", 5.6)):
            ok, _why = rq.check_rate(field, value)
            self.assertTrue(ok, field)

    def test_count_caps_catch_corruption(self):
        for field, value in (("corners_pg", 20.0), ("cards_pg", 15.0),
                             ("shots_pg", 60.0), ("fouls_pg", 50.0),
                             ("offsides_pg", 20.0)):
            ok, _why = rq.check_rate(field, value)
            self.assertFalse(ok, field)

    def test_missing_value_is_not_corrupt(self):
        ok, _why = rq.check_rate("xg_pg", None)
        self.assertTrue(ok)


class TestChindiaCase(unittest.TestCase):
    """The 30 Nov audit case: an 11-goals-per-game H2H average must be
    caught and quarantined, never drive a pick."""

    def test_eleven_goals_average_is_quarantined(self):
        # Eight recent same-competition meetings, each 6-5 (11 goals).
        meetings = [_meeting(9000 + i, 2026, 11, 25 - i, 6, 5)
                    for i in range(8)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, central, adjustments = _central(event, fd_row, last5, enr)
        self.assertTrue(feats["thin_data"])
        self.assertIn("h2h_avg_goals", feats.get("quarantined_fields", {}))
        self.assertEqual(feats["h2h"], [])
        # The total is NOT moved: it matches the no-H2H control.
        _f0, central0, _a0 = _central(*_packet_with_h2h([]))
        self.assertAlmostEqual(central["mu_total"], central0["mu_total"],
                               places=6)
        self.assertIsNone(_h2h_adj(adjustments))

    def test_chindia_packet_never_ranks_on_h2h(self):
        # Same 11-goals average, but the fixture would otherwise be
        # data-rich: the quarantine still drops its tier, so the slip
        # builder (which excludes thin_data) cannot take it.
        meetings = [_meeting(9000 + i, 2026, 11, 25 - i, 6, 5)
                    for i in range(8)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        v = ss._select_fixture_impl(event, fd_row=fd_row, last5=last5,
                              enrichment=enr)
        self.assertTrue(v["thin_data"])


class TestH2hQualification(unittest.TestCase):
    """Minimum 3 meetings, same competition, within 36 months."""

    def test_two_meetings_eight_years_apart_move_nothing(self):
        meetings = [_meeting(9101, 2018, 11, 25, 2, 1),
                    _meeting(9102, 2018, 10, 18, 1, 1)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, central, adjustments = _central(event, fd_row, last5, enr)
        self.assertEqual(feats["h2h"], [])
        _f0, central0, _a0 = _central(*_packet_with_h2h([]))
        self.assertAlmostEqual(central["mu_total"], central0["mu_total"],
                               places=6)
        self.assertIsNone(_h2h_adj(adjustments))

    def test_fewer_than_three_recent_meetings_move_nothing(self):
        # Two meetings qualify (recent, same competition) -- the list
        # keeps them -- but the minimum-3 rule in central_estimate
        # means they move nothing.
        meetings = [_meeting(9201, 2026, 11, 25, 2, 1),
                    _meeting(9202, 2026, 11, 8, 1, 1)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, central, adjustments = _central(event, fd_row, last5, enr)
        self.assertEqual(len(feats["h2h"]), 2)
        _f0, central0, _a0 = _central(*_packet_with_h2h([]))
        self.assertAlmostEqual(central["mu_total"], central0["mu_total"],
                               places=6)

    def test_cross_competition_meetings_are_excluded(self):
        # Four recent meetings, but a different competition (_tid 2002 /
        # _utid 202): none qualifies.
        meetings = [_meeting(9300 + i, 2026, 11, 25 - i, 2, 1,
                             tid=2002, utid=202) for i in range(4)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, central, adjustments = _central(event, fd_row, last5, enr)
        self.assertEqual(feats["h2h"], [])
        self.assertEqual(feats["h2h_all_matches"], feats["h2h_all_matches"])
        self.assertEqual(len(feats["h2h_all_matches"]), 4)
        _f0, central0, _a0 = _central(*_packet_with_h2h([]))
        self.assertAlmostEqual(central["mu_total"], central0["mu_total"],
                               places=6)

    def test_old_meetings_do_not_qualify_but_recent_ones_do(self):
        meetings = [_meeting(9401, 2022, 11, 25, 2, 1),   # > 36 months
                    _meeting(9402, 2026, 11, 25, 2, 1),
                    _meeting(9403, 2026, 11, 8, 1, 1),
                    _meeting(9404, 2026, 10, 18, 3, 1)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, _c, _a = _central(event, fd_row, last5, enr)
        self.assertEqual(len(feats["h2h"]), 3)
        self.assertEqual(len(feats["h2h_all_matches"]), 4)
        self.assertEqual(feats["h2h_info"]["meetings_qualifying"], 3)

    def test_flat_legacy_meetings_do_not_qualify(self):
        # The pre-D-25 shape (a flat list of totals, no dates or
        # competition) cannot be verified, so it never moves the total.
        # This is a deliberate contract change: the list must carry
        # dates and competition ids.
        event, fd_row, last5, enr = full_enriched_packet()
        event["stats"]["h2h"] = [{"total_goals": 3}, {"total_goals": 2},
                                 {"total_goals": 4}, {"total_goals": 2}]
        feats, central, adjustments = _central(event, fd_row, last5, enr)
        self.assertEqual(feats["h2h"], [])
        self.assertIsNone(_h2h_adj(adjustments))


class TestH2hMoveCap(unittest.TestCase):
    """The H2H move is capped at 10% of the expected total."""

    def test_three_meetings_apply_but_cap_at_ten_percent(self):
        # Three recent same-competition meetings averaging 5.0 goals;
        # the uncapped pull would move the total by ~11%, so it caps.
        meetings = [_meeting(9501, 2026, 11, 25, 3, 2),
                    _meeting(9502, 2026, 11, 8, 3, 2),
                    _meeting(9503, 2026, 10, 18, 3, 2)]
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, central, adjustments = _central(event, fd_row, last5, enr)
        _f0, central0, _a0 = _central(*_packet_with_h2h([]))
        adj = _h2h_adj(adjustments)
        self.assertIsNotNone(adj)
        self.assertEqual(adj["value"]["meetings"], 3)
        self.assertAlmostEqual(adj["value"]["avg_total"], 5.0)
        self.assertTrue(adj["value"]["capped_at_10pct"])
        self.assertEqual(adj["value"]["most_recent"], "2026-11-25")
        self.assertAlmostEqual(central["mu_total"],
                               central0["mu_total"] * 1.10, places=2)

    def test_qualifying_average_is_recomputed_from_the_list(self):
        # The average comes from the stored match list, never from a
        # pre-aggregated field: recompute it and compare.
        meetings = [_meeting(9601, 2026, 11, 25, 2, 1),
                    _meeting(9602, 2026, 11, 8, 1, 1),
                    _meeting(9603, 2026, 10, 18, 3, 1),
                    _meeting(9604, 2026, 9, 27, 0, 2)]
        all_m, qual, _info = rq.distill_h2h(
            _envelope(meetings), KICKOFF_UTS, ({TID}, {UTID}))
        self.assertEqual(len(all_m), 4)
        self.assertEqual(len(qual), 4)
        avg = rq.h2h_average(all_m)
        self.assertAlmostEqual(avg, (3 + 2 + 4 + 2) / 4.0)
        self.assertAlmostEqual(
            avg, sum(m["total_goals"] for m in all_m) / len(all_m))
        # And the packet carries the same list with the same average.
        event, fd_row, last5, enr = _packet_with_h2h(_envelope(meetings))
        feats, _c, adjustments = _central(event, fd_row, last5, enr)
        self.assertEqual(len(feats["h2h_all_matches"]), 4)
        adj = _h2h_adj(adjustments)
        self.assertIsNotNone(adj)
        self.assertAlmostEqual(adj["value"]["avg_total"], 2.75)


class TestRateQuarantine(unittest.TestCase):
    """Out-of-bounds rates fall back to the league mean and drop the
    fixture's data tier."""

    def test_goals_rate_quarantined_to_league_mean(self):
        event, fd_row, last5, enr = full_enriched_packet()
        fd_row["home"]["att_home"] = 7.5  # impossible season rate
        feats = ss.build_features(event, fd_row, last5, enr)
        self.assertTrue(feats["thin_data"])
        self.assertIn("goals_for_pg", feats.get("quarantined_fields", {}))
        self.assertAlmostEqual(feats["ah"], 1.45)  # league mean goals_home
        self.assertEqual(feats["ah_src"], "league-mean")

    def test_xg_rate_quarantined_to_none(self):
        event, fd_row, last5, enr = full_enriched_packet()
        # 110 xG over 16 games = 6.875 per game: impossible.
        event["external"]["fotmob"]["xg_home"] = {
            "xg": 110.0, "xg_conceded": 16.0, "played": 16}
        feats = ss.build_features(event, fd_row, last5, enr)
        self.assertTrue(feats["thin_data"])
        self.assertIn("xg_pg", feats.get("quarantined_fields", {}))
        self.assertIsNone(feats["xg_home_pg"])

    def test_corners_rate_quarantined_to_league_mean(self):
        event, fd_row, last5, enr = full_enriched_packet()
        last5["home"]["corners"] = 20.0  # impossible per-game rate
        feats = ss.build_features(event, fd_row, last5, enr)
        self.assertTrue(feats["thin_data"])
        self.assertIn("corners_pg", feats.get("quarantined_fields", {}))
        # League mean 4.75 + venue split +0.475 home (abe90f0:
        # home +0.95/2, away -0.95/2, total unchanged).
        self.assertAlmostEqual(feats["counts"]["corners"]["home"], 5.225)
        self.assertEqual(feats["counts"]["corners"]["src_home"],
                         "league-mean")

    def test_legitimate_rates_are_not_quarantined(self):
        event, fd_row, last5, enr = full_enriched_packet()
        feats = ss.build_features(event, fd_row, last5, enr)
        self.assertNotIn("goals_for_pg", feats.get("quarantined_fields", {}))
        self.assertNotIn("xg_pg", feats.get("quarantined_fields", {}))
        self.assertNotIn("corners_pg", feats.get("quarantined_fields", {}))
        self.assertAlmostEqual(feats["ah"], 1.6)
        # Last-5 home 5.6 + venue split +0.475 (abe90f0); away
        # 4.6 - 0.475 proves the split moves the total, not inflates it.
        self.assertAlmostEqual(feats["counts"]["corners"]["home"], 6.075)
        self.assertAlmostEqual(feats["counts"]["corners"]["away"], 4.125)


if __name__ == "__main__":
    unittest.main()
