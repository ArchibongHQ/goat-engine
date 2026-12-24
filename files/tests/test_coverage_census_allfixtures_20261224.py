"""24 Dec 2026 main board: stale early artefacts and the asian
handicap candidate line.

Three non-blocking checklist failures shared one shape: an early
pass artefact for 2 fixtures was read against the 56 fixture main
board, and one genuine Handicap selection had no candidate line in
the coverage ledger because the evaluated family record came from
the other engine's analysis.

1. an-checklist: a selected Handicap leg is itself a concrete
   candidate line for asian_handicap, a partial stage family,
   even when the evaluated family record carries no best_line.
   A Double Chance leg stamped asian_handicap stays a
   contradiction: the family stamp is wrong and must not be
   papered over here. A fully priced family scored with no
   best_line recorded stays a contradiction too: the selection
   stamp does not manufacture the missing candidate line.
2. an-scored-share: a census covering fewer fixtures than the
   board is stale and must be regenerated, not quoted.
3. rep-fixtures: an all-fixtures file whose proof manifest counts
   a different fixture total than the board is stale and must be
   rebuilt before verification, not verified against main inputs.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import market_coverage
import run_checklist


def _fixture(selected_family, selected_market):
    return {
        "markets_offered": ["Handicap", "Double Chance"],
        "evaluated_families": {
            "asian_handicap": {"selected": False, "best_line": None,
                               "combined_score": 0.0},
            "double_chance": {"selected": False, "best_line": None,
                              "combined_score": 0.0},
        },
        "selected_family": selected_family,
        "selected_market": selected_market,
    }


class AsianHandicapCandidateLine(unittest.TestCase):
    def test_selected_handicap_leg_is_the_candidate_line(self):
        board = market_coverage.board_coverage(
            [_fixture("asian_handicap", "Handicap")])
        self.assertEqual(board["contradictions"], [])
        fam = board["families"]["asian_handicap"]
        self.assertEqual(fam["candidate"], 1)
        self.assertEqual(fam["selectable"], 1)

    def test_double_chance_stamped_asian_stays_contradiction(self):
        board = market_coverage.board_coverage(
            [_fixture("asian_handicap", "Double Chance")])
        self.assertTrue(any("asian_handicap selected" in c
                            for c in board["contradictions"]),
                        board["contradictions"])

    def test_fully_priced_family_scored_without_line_contradicts(self):
        # Totals is fully priced: scored 70 with no best_line and
        # no selected mark, then stamped selected as Over/Under.
        # The stamp must not manufacture the missing candidate.
        status, evidence = market_coverage.checklist_coverage_check([{
            "markets_offered": ["Over/Under"],
            "evaluated_families": {
                "totals": {"combined_score": 70.0}},
            "selected_family": "totals",
            "selected_market": "Over/Under"}])
        self.assertEqual(status, "FAIL")
        self.assertIn("no candidate", evidence)


class StaleScoredShareCensus(unittest.TestCase):
    def test_stale_census_is_regenerated_for_this_board(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "analysis_results"))
            with open(os.path.join(
                    td, "analysis_results",
                    "batch_1_candidates.json"), "w") as fh:
                json.dump({"sr:match:1": {"candidates": [
                    {"market": "1X2", "outcome": "Home"}]}}, fh)
            # Early census: 2 fixtures, quoted against a 3 board.
            with open(os.path.join(td, "scored_share.json"), "w") as fh:
                json.dump({"fixtures_analysed": 2,
                           "markets_offered": 254,
                           "markets_scored": 64,
                           "markets_logged_only": 190,
                           "scored_share": 64 / 254,
                           "floor": 0.95, "unavailable": None,
                           "residue": []}, fh)
            verdicts = [{"eventId": "sr:match:%d" % n}
                        for n in (1, 2, 3)]
            events = [{"eventId": "sr:match:%d" % n,
                       "odds": {"markets": [
                           {"name": "1X2",
                            "outcomes": {"Home": 2.0, "Away": 3.0}}]}}
                      for n in (1, 2, 3)]
            status, evidence = run_checklist.scored_share_for_run(
                td, board_fixtures=3, verdicts=verdicts, events=events)
            self.assertNotIn("stale", evidence)
            self.assertIn("1 of 3 markets scored", evidence)
            with open(os.path.join(td, "scored_share.json")) as fh:
                census = json.load(fh)
            self.assertEqual(census["fixtures_analysed"], 3)
            self.assertEqual(census["markets_offered"], 3)
            self.assertEqual(census["markets_scored"], 1)


class StaleAllFixturesFile(unittest.TestCase):
    def _write_manifest(self, td, fixtures):
        with open(os.path.join(
                td, "all_fixtures_2026-12-24.manifest.json"),
                "w") as fh:
            json.dump({"fixtures": fixtures}, fh)

    def _fake_builder(self, td):
        path = os.path.join(td, "fake_builder.py")
        with open(path, "w") as fh:
            fh.write(
                "import json, os, sys\n"
                "run = sys.argv[sys.argv.index('--run-dir') + 1]\n"
                "with open(os.path.join(run,\n"
                "    'all_fixtures_2026-12-24.html'), 'w') as f:\n"
                "    f.write('rebuilt')\n"
                "with open(os.path.join(run,\n"
                "    'all_fixtures_2026-12-24.manifest.json'),\n"
                "        'w') as f:\n"
                "    json.dump({'fixtures': 3}, f)\n")
        return path

    def test_stale_manifest_triggers_rebuild(self):
        with tempfile.TemporaryDirectory() as td:
            self._write_manifest(td, 2)
            rebuilt, note = run_checklist.rebuild_stale_all_fixtures(
                td, "2026-12-24", 3,
                builder_path=self._fake_builder(td))
            self.assertTrue(rebuilt, note)
            with open(os.path.join(
                    td, "all_fixtures_2026-12-24.html")) as fh:
                self.assertEqual(fh.read(), "rebuilt")

    def test_matching_manifest_is_left_alone(self):
        with tempfile.TemporaryDirectory() as td:
            self._write_manifest(td, 3)
            rebuilt, note = run_checklist.rebuild_stale_all_fixtures(
                td, "2026-12-24", 3,
                builder_path=self._fake_builder(td))
            self.assertFalse(rebuilt, note)
            self.assertFalse(os.path.exists(os.path.join(
                td, "all_fixtures_2026-12-24.html")))

    def test_missing_manifest_is_left_alone(self):
        with tempfile.TemporaryDirectory() as td:
            rebuilt, note = run_checklist.rebuild_stale_all_fixtures(
                td, "2026-12-24", 3,
                builder_path=self._fake_builder(td))
            self.assertFalse(rebuilt, note)


if __name__ == "__main__":
    unittest.main()
