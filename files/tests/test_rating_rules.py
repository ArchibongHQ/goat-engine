#!/usr/bin/env python3
"""Tests for rating_rules.py (D25) — including the regression tripwire.

The tripwire test pins the EXACT known points/position uses in the
live tree. It fails if a new use appears AND if a known use is fixed
without updating the expectation — both are deliberate: fixing a
known site must update this test (the tripwire is maintained, not
silently passed). Skipped when the live files dir is absent.
"""
import os
import unittest

from rating_rules import (BANNED_RATING_INPUTS, check_rating_inputs,
                          scan_file, scan_source_for_rating_inputs,
                          scan_tree)

LIVE = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")

# Expected scanner hits per live file: {filename: [(line, pattern)]}.
# Classification (see rating_rules.py header):
#   goat_verifier_rederive.py, verify_board.py:
#       FIXED (D25, Phase 1) — xg_lambdas takes explicit matches only;
#       no pts/ppg derivation remains (0 violations).
#   build_batch5.py 373: FIXED (D25, Phase 1) — season_matches reads
#       fd season_rates["matches"] only, never pts/ppg.
#   build_batch5.py 402-403: carried, never scored (no other reference).
#       Re-pinned 3 Dec 2026 (corners landing): +5 line shift from the
#       F1 home-advantage insertion above the reads; same two reads,
#       no new use, verified by grep + scan.
#   analyse_batch4.py 337-338: display-only (rationale string, line 1016).
#       Re-pinned 3 Dec 2026: +8 (batch4) / +7 (batch5) line shift from
#       Agent A's Option A landing (D1/D5/p_win/halves edits); same two
#       reads in each file, no new use, verified by grep + scan.
#       Re-pinned 3 Dec 2026 (corners landing): +5 line shift from the
#       F1 home-advantage insertion above the reads; same two reads,
#       no new use, verified by grep + scan.
EXPECTED_LIVE_HITS = {
    "model_core.py": [],
    "story_selector.py": [(1751, "league_position"),
                          (1754, "league_position"),
                          (4195, "league_position"),
                          (4196, "league_position"),
                          (4198, "league_position"),
                          (4199, "league_position")],  # 14 Dec livescore wiring
                        # (d4ba4c4): position read into feats["livescore"]
                        # (1751/1754) and cited in rationale only
                        # (4195-4199); form_rating is the story signal,
                        # league_position never feeds a rating/probability.
                        # Verified by grep: no other league_position use
                        # in story_selector.py. Re-pinned 16 Dec 2026
                        # twice as main moved: first +42 above the
                        # rationale reads, then the all-markets story
                        # expansion shifted the livescore reads +4 and
                        # the rationale reads to 4195-4199. Same six
                        # reads, verified line by line in live and repo
                        # copies (identical files), no new use.
    "goat_scoring.py": [],
    "goat_merge.py": [],
    "ne2_packet_adapter.py": [],
    "learning.py": [],
    "engine/goat_verifier_rederive.py": [],  # moved under engine/ (Phase 5)
    "verify_board.py": [],
    "analyse_batch4.py": [(482, "ppg"), (483, "league_position")],  # re-pinned 15 Dec 2026: driver slimming shifted same two reads (live==repo scan 482/483); was 541/542.
                        # ppg/league_position at 541/542 (verified by grep + scan;
                        # +1 line shift 11 Dec 2026, same two reads).
                        # Re-pinned 11 Dec 2026 (replacement-board live sync):
                        # analyse_batch4.py live-synced from repo main 5d753de,
                        # so live and repo agreed at 540/541 then. The temporary
                        # 510/511 live pin is retired.
                        # F9 (9 Dec 2026): the added `import draw_rule` line moved
                        # the reads 459/460 -> 460/461. Same two reads, no new use,
                        # verified by grep + scan.
    "build_batch5.py": [(581, "ppg"),
                        (582, "league_position")],  # re-pinned 15 Dec 2026, same reads (live==repo scan 581/582); was 603/604.
                        # ppg/league_position at 603/604 (verified by grep + scan;
                        # +1 line shift 11 Dec 2026, same two reads).
                        # Repo and live agree here (both 602/603). The F-264 pin of
                        # 535/536 was superseded by the D-77 / Phase 4 merges adding
                        # lines above the reads. Same two reads, no new use,
                        # verified by grep + scan.
}
# Re-pinned 5 Dec 2026 (value-fix landing): the merged drivers shifted
# the reads (analyse_batch4 358/359 -> 388/389, +30 from the story-loader
# + F2/G1a inserts; build_batch5 423/424 -> 523/524, +100 from the story
# loader + halves/Excluded + decide_pick inserts). Same code, same two
# violations per file — a line-number shift only, not a new
# points/position use. Verified by grep + the scanner's own output
# (analyse_batch4 got [(388, 'ppg'), (389, 'league_position')]).
# Files allowlisted whole as display-only (reader/fixtures display).
EXPECTED_DISPLAY_ONLY = {"build_fixtures_file.py": 3,
                         "reader_evidence.py": 2}


class TestCheckRatingInputs(unittest.TestCase):
    def test_rating_namespace_is_violation(self):
        out = check_rating_inputs(
            {"pi_ratings": {"pi_home": 0.5, "league_position": 3}})
        self.assertEqual(len(out["violations"]), 1)
        self.assertEqual(out["violations"][0]["path"],
                         "pi_ratings.league_position")

    def test_display_namespace_is_allowed(self):
        out = check_rating_inputs(
            {"rationale": {"league_position": 3, "ppg": 1.8}})
        self.assertEqual(out["violations"], [])
        self.assertEqual(len(out["display_only"]), 2)

    def test_unlabelled_namespace_is_violation(self):
        # A banned key hiding in an unlabelled namespace is still a
        # rating input until proven otherwise.
        out = check_rating_inputs({"features": {"ppg": 1.8}})
        self.assertEqual(len(out["violations"]), 1)

    def test_clean_packet_passes(self):
        out = check_rating_inputs(
            {"pi_ratings": {"pi_home": 0.5, "pi_away": -0.2,
                            "pi_diff": 0.7},
             "rationale": {"league_position": 3}})
        self.assertEqual(out["violations"], [])
        self.assertEqual(len(out["display_only"]), 1)

    def test_banned_list_covers_the_rule(self):
        for key in ("league_position", "points", "ppg",
                    "points_per_game", "league_points"):
            self.assertIn(key, BANNED_RATING_INPUTS)


class TestScanner(unittest.TestCase):
    def test_finds_points_read(self):
        src = 'ppg = _num((perf.get(side) or {}).get("ppg", {}).get("value"))\n'
        hits = scan_source_for_rating_inputs(src)
        self.assertEqual([(h["line"], h["pattern"]) for h in hits],
                         [(1, "ppg")])

    def test_ignores_comments_and_rule_mentions(self):
        src = ("# never use ppg as a rating input (D25)\n"
               "x = 1  # Q18: points are not a rating\n")
        self.assertEqual(scan_source_for_rating_inputs(src), [])

    def test_ignores_pts_unit_noise(self):
        # "pts" as a unit / chart variable is deliberately NOT a pattern.
        src = ("pts = []\n"
               'note = "edge +2.1 pts, combined score 61.24"\n')
        self.assertEqual(scan_source_for_rating_inputs(src), [])

    def test_ignores_rationale_lines(self):
        src = ('f"Form: {h} (ppg {ppg_h}, pos {pos_h}) vs {a}"\n')
        self.assertEqual(scan_source_for_rating_inputs(src), [])


class TestLiveTreeTripwire(unittest.TestCase):
    """Regression tripwire: fails if points/position come back as a
    rating input anywhere in the engine, or if a known site changes
    without this test being updated."""

    def test_live_tree_matches_known_set_exactly(self):
        if not os.path.isdir(LIVE):
            self.skipTest("live files dir absent")
        found = scan_tree(LIVE, list(EXPECTED_LIVE_HITS))
        for name, expected in EXPECTED_LIVE_HITS.items():
            got = [(h["line"], h["pattern"])
                   for h in found[name]["violations"]]
            self.assertEqual(got, expected,
                             "%s: got %r, expected %r — a new "
                             "points/position use appeared, or a known "
                             "site was fixed without updating this test"
                             % (name, got, expected))

    def test_display_only_files_stay_display_only(self):
        if not os.path.isdir(LIVE):
            self.skipTest("live files dir absent")
        for name, count in EXPECTED_DISPLAY_ONLY.items():
            res = scan_file(os.path.join(LIVE, name))
            self.assertEqual(res["violations"], [],
                             "%s gained a non-display use" % name)
            self.assertEqual(len(res["display_only"]), count,
                             "%s display hits changed" % name)

    def test_staging_modules_are_clean(self):
        # Integrated layout: the modules under test live in the files
        # dir (the parent of tests/), not beside this test file as in
        # the slice staging dir. Same scan, same files, adapted path.
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # rating_rules.py itself is excluded by construction: its
        # pattern table necessarily spells the banned keys (that IS
        # the rule's definition, not a use of them as rating inputs).
        for name in ("pi_ratings.py", "feature_discipline.py",
                     "lineup_shrinkage.py", "home_advantage.py",
                     "ne2_packet_adapter.py",
                     "goat_merge.py", "goat_scoring.py"):
            res = scan_file(os.path.join(here, name))
            self.assertEqual(res["violations"], [],
                             "%s: %r" % (name, res["violations"]))


if __name__ == "__main__":
    unittest.main()
