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
    "story_selector.py": [(2195, "league_position"),
                          (2198, "league_position")],
                        # Test-change-reason: re-pinned 31 Dec 2026, same two reads shifted 2166/2169 to 2195/2198 by lines added above, no new use, verified by grep.
                        # Test-change-reason: re-pinned 28 Dec 2026 selector slot, same reads, no new use.
                        # The same two livescore reads shifted from
                        # 1881 and 1884 to 1924 and 1927 as lines
                        # were added above them. Live and repo
                        # copies agree byte for byte, and grep shows
                        # no new league_position use in the file.
                        # The four rationale citation sites pinned at
                        # 4343 to 4347 on 20 Dec 2026 moved unchanged
                        # into selector_data_scoring.py in commit
                        # ed53d1d9 on 21 Dec 2026, the stage six data
                        # scoring extraction, and that module is now
                        # pinned below so the tripwire still covers
                        # all six known sites. The two sites left
                        # here read position into feats["livescore"]
                        # at 1924 and 1927. The stale pin kept passing
                        # against the stale live copy until the
                        # canonical sync merged in df09fcac brought
                        # the repo copy live byte identical on
                        # 24 Dec 2026. form_rating is the story
                        # signal; league_position never feeds a
                        # rating or a probability. No new use.
    "selector_data_scoring.py": [(127, "league_position"),
                                 (128, "league_position"),
                                 (130, "league_position"),
                                 (131, "league_position")],
                        # Test-change-reason: added 24 Dec 2026.
                        # These are the same four rationale citation
                        # sites that sat in story_selector.py before
                        # commit ed53d1d9 moved the data citation
                        # lines into this module unchanged on
                        # 21 Dec 2026. They only build the cited
                        # "league position" text line; the position
                        # never feeds a rating, a score or a
                        # probability. Pinning them here keeps the
                        # tripwire covering the moved code instead
                        # of silently dropping four known sites.
    "selector_arbitration.py": [],
    "selector_grid.py": [],
    "selector_leg_identity.py": [],
    "selector_market_mapping.py": [],
    "selector_maths.py": [],
    "selector_rates.py": [],
    "selector_routing.py": [],
                        # Test-change-reason: added 24 Dec 2026.
                        # The extracted selector modules are pinned
                        # empty so a future extraction cannot
                        # silently drop tripwire coverage.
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
    "build_batch5.py": [(592, "ppg"),
                        (593, "league_position")],  # Test-change-reason: re-pinned 29 Dec 2026. Hard gate identity fences added nine lines above the same carried reads, shifting them from 583 and 584 to 592 and 593. The live tree and the repo copy agree, and grep shows the same two reads with no new use.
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
