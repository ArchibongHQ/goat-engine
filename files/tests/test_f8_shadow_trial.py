#!/usr/bin/env python3
"""Tests for the F8 shadow trial (Phase A, design-only instrument).

Verifies the repo module (files/shadow_trial_f8.py, own code, no repo
imports): solver / arm properties, independent of any repo code, plus
the R2 replication pinned to the published numbers (which also proves
the run-folder loaders re-derive the staging extraction exactly).

Run from files/: python3 -m unittest tests.test_f8_shadow_trial -v
(or from files/tests/: python3 -m unittest test_f8_shadow_trial -v)
"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/: shadow_trial_f8.py

import shadow_trial_f8 as st


class TestDevigSolvers(unittest.TestCase):
    def test_proportional_sums_to_one(self):
        p = st.devig_proportional([2.0, 3.0, 6.0])
        self.assertAlmostEqual(sum(p), 1.0, places=12)
        # q = .5/.333/.167, sum = 1.0 exactly -> probs are q
        self.assertAlmostEqual(p[0], 0.5, places=12)

    def test_power_sums_to_one_and_loads_margin_on_longshots(self):
        odds = [1.5, 4.0, 6.0]
        pw, k, fb = st.devig_power(odds)
        self.assertFalse(fb)
        self.assertGreater(k, 1.0)
        self.assertAlmostEqual(sum(pw), 1.0, places=12)
        pq = st.devig_proportional(odds)
        # power raises the favourite, lowers the longshots
        self.assertGreater(pw[0], pq[0])
        self.assertLess(pw[1], pq[1])
        self.assertLess(pw[2], pq[2])

    def test_power_falls_back_when_no_margin(self):
        # booksum 0.5+0.25+0.125 = 0.875 <= 1: no margin to remove
        pw, k, fb = st.devig_power([2.0, 4.0, 8.0])
        self.assertTrue(fb)
        self.assertEqual(k, 1.0)
        self.assertEqual(pw, st.devig_proportional([2.0, 4.0, 8.0]))

    def test_power_matches_r2_coventry_book(self):
        # R2 verified its power solver against live ladder.devig_power
        # on the Coventry book; pin the shape here (probabilities sum
        # to 1, favourite raised vs proportional).
        odds = [2.44, 3.59, 3.03]  # Coventry v Ipswich, Nigeria 1 Dec
        pw, k, fb = st.devig_power(odds)
        self.assertFalse(fb)
        self.assertAlmostEqual(sum(pw), 1.0, places=12)
        self.assertGreater(pw[0],
                           st.devig_proportional(odds)[0])


class TestArms(unittest.TestCase):
    BOOKS = {"sportybet_ng": [2.0, 3.5, 4.0],
             "msport": [2.1, 3.4, 3.8]}

    def test_current_is_mean_of_proportional_self_included(self):
        c = st.consensus_current(self.BOOKS)
        expect = [(a + b) / 2 for a, b in zip(
            st.devig_proportional(self.BOOKS["sportybet_ng"]),
            st.devig_proportional(self.BOOKS["msport"]))]
        for got, want in zip(c, expect):
            self.assertAlmostEqual(got, want, places=12)

    def test_trial_excludes_the_betting_book_two_books(self):
        t = st.consensus_trial(self.BOOKS, exclude="sportybet_ng")
        expect = st.devig_power(self.BOOKS["msport"])[0]
        for got, want in zip(t, expect):
            self.assertAlmostEqual(got, want, places=12)

    def test_trial_is_median_of_power_of_others_three_books(self):
        books = dict(self.BOOKS)
        books["pinnacle"] = [1.95, 3.6, 4.2]
        t = st.consensus_trial(books, exclude="sportybet_ng")
        for i in range(3):
            vals = sorted([st.devig_power(books["msport"])[0][i],
                           st.devig_power(books["pinnacle"])[0][i]])
            self.assertAlmostEqual(t[i], 0.5 * (vals[0] + vals[1]),
                                   places=12)

    def test_trial_never_uses_the_excluded_book(self):
        # Moving the excluded book's odds must not move the trial price.
        books_a = dict(self.BOOKS)
        books_b = {"sportybet_ng": [1.2, 8.0, 15.0],
                   "msport": self.BOOKS["msport"]}
        self.assertEqual(st.consensus_trial(books_a, "sportybet_ng"),
                         st.consensus_trial(books_b, "sportybet_ng"))


def _r2_corpus_missing():
    """2-4 Dec run folders whose replication inputs are absent.

    Mirrors shadow_trial_f8._load_json: events.json, else events.json.gz,
    plus results.json, for each day. The corpus is VM-only daily run
    data (2 Dec events.json alone is ~186 MB) and must stay off GitHub,
    so on the runner -- where none of it exists -- the replication test
    skips instead of failing on 0 rows. Follows the ci_skip pattern
    (path-based skipUnless at the narrowest level: this one test; the
    other 8 tests in this module are pure and keep running on CI).
    """
    missing = []
    for day in ("2026-12-02", "2026-12-03", "2026-12-04"):
        d = os.path.join(st.DEFAULT_RUN_ROOT, day)
        has_events = (os.path.isfile(os.path.join(d, "events.json"))
                      or os.path.isfile(os.path.join(d, "events.json.gz")))
        has_results = os.path.isfile(os.path.join(d, "results.json"))
        if not (has_events and has_results):
            missing.append(day)
    return missing


_R2_CORPUS_MISSING = _r2_corpus_missing()


class TestR2Replication(unittest.TestCase):
    @unittest.skipUnless(
        not _R2_CORPUS_MISSING,
        "VM-only fixture absent: 2-4 Dec run folders %s "
        "(events.json[.gz] + results.json)"
        % ", ".join(_R2_CORPUS_MISSING))
    def test_replication_reproduces_r2_numbers(self):
        # R2 published (474 fixtures, 2-4 Dec): LL prop 0.9728, power
        # 0.9744, mean diff +0.0016, z +0.60. The harness must land
        # within a tight band of those numbers or it is not trusted.
        rows = st.load_sb_books_2_4_dec()
        self.assertEqual(len(rows), 474)
        stats = st.run_r2_replication(rows)
        self.assertAlmostEqual(stats["logloss_proportional"], 0.9728,
                               places=3)
        self.assertAlmostEqual(stats["logloss_power"], 0.9744, places=3)
        self.assertAlmostEqual(stats["mean"], 0.0016, places=3)
        self.assertAlmostEqual(stats["z"], 0.60, places=1)


if __name__ == "__main__":
    unittest.main()
