"""F-335: side identification + non-goal lambda fallback (12 Dec corners)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goat_scoring as gs  # noqa: E402


def _extract_helpers(path):
    src = open(path).read()
    start = src.index("# F-335: side identification repair.")
    end = src.index("\ndef gismo_cached")
    ns = {"season_matches": lambda ev: ev.get("_season_matches") or []}
    exec(src[start:end], ns)
    return ns


class SideIdentificationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = os.path.join(os.path.dirname(__file__), "..")
        cls.enrich = _extract_helpers(os.path.join(base, "enrich_v2.py"))
        cls.early = _extract_helpers(os.path.join(base, "early_enrich_v2.py"))

    def test_compact_retains_team_uids_recorded_fixture(self):
        # Recorded 12 Dec: Tottenham (uid 33) v Fulham (uid 43), match 72221454.
        doc = {"statistics": {"x": 1},
               "match": {"_id": 72221454, "_seasonid": 1, "cards": {},
                         "teams": {"home": {"uid": 33, "_id": 5187, "name": "Tottenham"},
                                   "away": {"uid": 43, "_id": 26511, "name": "Fulham"}}}}
        for ns in (self.enrich, self.early):
            slim = ns["_compact_stats_doc"](doc)
            self.assertEqual(ns["_identify_side"](slim, 43, {}, 72221454), "away")
            self.assertEqual(ns["_identify_side"](slim, "33", {}, 72221454), "home")

    def test_season_fixtures_fallback_when_teams_dropped(self):
        # The 12 Dec failure shape: compacted doc with no teams at all.
        slim = {"statistics": {}, "match": {"_id": 72221454, "cards": {}}}
        season = {72221454: {"home": {"uid": 33}, "away": {"uid": "43"}}}
        self.assertEqual(
            self.enrich["_identify_side"](slim, 43, season, 72221454), "away")
        self.assertIsNone(
            self.enrich["_identify_side"](slim, 999, season, 72221454))


class LambdaFallbackTest(unittest.TestCase):
    def test_lastx_fallback_recorded_fulham_brentford(self):
        # Recorded 12 Dec enrichment: per_match unusable, lastx present.
        ngr = {
            "home": {"matches_with_data": 0,
                     "per_match": [{"usable": False, "reason": "team side not identified"}],
                     "corners_lastxextended": {"for_avg": 3.6, "against_avg": 5.8,
                                                "for_n": 5, "against_n": 5}},
            "away": {"matches_with_data": 0, "per_match": [],
                     "corners_lastxextended": {"for_avg": 4.8, "against_avg": 4.4,
                                                "for_n": 5, "against_n": 5}},
        }
        lam, prov = gs.non_goal_lambda(ngr, "corners", 4.75, venue_adjust=True)
        self.assertIsNotNone(lam)
        self.assertEqual(prov, {"home": "corners_lastxextended",
                                "away": "corners_lastxextended"})
        self.assertGreater(lam[2], 7.0)

    def test_per_match_preferred_and_season_labelled(self):
        pm = [{"usable": True, "corners_for": 6, "corners_against": 4}] * 5
        ngr = {"home": {"per_match": pm},
               "away": {"per_match": [],
                        "season_average_fallback": {
                            "corner_kicks": {"avg": 5.31, "matches": 13}}}}
        lam, prov = gs.non_goal_lambda(ngr, "corners", 4.75)
        self.assertEqual(prov["home"], "per_match_last5")
        self.assertEqual(prov["away"], "season_average_labelled")
        self.assertIsNotNone(lam)

    def test_sot_and_cards_season_fallback(self):
        ngr = {s: {"per_match": [], "season_average_fallback": {
            "shots_on_goal": {"avg": 3.85, "matches": 13},
            "cards_given": {"avg": 2.08, "matches": 13}}}
            for s in ("home", "away")}
        self.assertIsNotNone(gs.non_goal_lambda(ngr, "shots_on_target", 4.5)[0])
        self.assertIsNotNone(gs.non_goal_lambda(ngr, "cards", 2.2)[0])

    def test_no_source_no_lambda(self):
        lam, prov = gs.non_goal_lambda({"home": {}, "away": {}}, "corners", 4.75)
        self.assertIsNone(lam)
        self.assertEqual(prov, {"home": None, "away": None})


if __name__ == "__main__":
    unittest.main()
