"""Separate reviewer tests for the missing-stats search (17 Dec 2026).

Each test pins a gap found in review. They fail against the first
implementation and should pass once the defect is fixed. No network:
injected fakes only.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import preview_search as ps


def verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
         "league": "Test League", "verdict": "SELECTION",
         "market_family": "totals", "combined_score": 80,
         "raw_edge": 5.0, "thin_data": False, "xg_source": "none"}
    v.update(kw)
    return v


class MissingStatReviewTests(unittest.TestCase):
    def test_shadow_or_unavailable_xg_source_still_searches(self):
        # APWin is shadow only, so engine xG stays not publicly
        # available and the targeted search is still owed. The same
        # holds for the unavailable label itself and for case or
        # spacing variants of "none".
        for source in ("apwin", "APWin", "Not publicly available",
                       "NONE", " none "):
            with self.subTest(xg_source=source):
                self.assertEqual(
                    ps.missing_stats_for(verdict(xg_source=source)),
                    ["xg"])

    def test_fixture_specific_stats_do_not_dedupe_across_opponents(self):
        # Head to head and referee belong to one fixture. A search for
        # Alpha against Beta must never stamp Alpha against Gamma.
        for stat in ("h2h", "referee"):
            with self.subTest(stat=stat):
                vs = [verdict(missing_stats=[stat]),
                      verdict(eventId="sr:match:2", away="Gamma",
                              missing_stats=[stat])]
                plan = ps.plan_missing_stat_searches(vs)
                self.assertEqual(len(plan), 2)
                queries = " | ".join(p["query"] for p in plan)
                self.assertIn("Beta", queries)
                self.assertIn("Gamma", queries)

    def test_explicit_empty_missing_list_wins_over_inference(self):
        # Analysis saying nothing is missing is an explicit answer.
        # Inference must not plan a search anyway.
        self.assertEqual(
            ps.plan_missing_stat_searches([verdict(missing_stats=[])]),
            [])

    def test_duplicate_explicit_stat_counts_one_attempt(self):
        vs = [verdict(missing_stats=["xg", "xg"])]
        plan = ps.plan_missing_stat_searches(vs)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["eventIds"], ["sr:match:1"])
        out = ps.run_missing_stat_pass(plan, lambda q, limit: [])
        cov = ps.apply_missing_stat_records(vs, out["records"])
        self.assertEqual(cov["attempted"], 1)
        self.assertEqual(vs[0]["missing_stats_unavailable"], ["xg"])

    def test_goal_family_variants_are_inferred(self):
        # Canonical family names from the engine register. Asian
        # totals needs xG like totals does, and a thin both-halves
        # pick needs the half-goals stat.
        self.assertIn("xg", ps.missing_stats_for(
            verdict(market_family="asian_totals")))
        self.assertIn("half_goals", ps.missing_stats_for(
            verdict(market_family="both_halves", thin_data=True,
                    xg_source="fotmob")))

    def test_subdomains_of_one_site_are_not_two_sources(self):
        # Two subdomains of one site are one publisher, not two
        # independent sources, so the stat stays unavailable.
        plan = ps.plan_missing_stat_searches([verdict()])
        out = ps.run_missing_stat_pass(
            plan,
            free_search_fn=lambda q, limit: [
                {"title": "stats", "url": "https://a.example.com/x"},
                {"title": "stats", "url": "https://b.example.com/y"},
            ])
        rec = out["records"][0]
        self.assertEqual(rec["status"], "unavailable")
        self.assertFalse(rec["second_source_ok"])


if __name__ == "__main__":
    unittest.main()
