"""Missing-stats search (Peter, 17 Dec 2026): before a stat the story
needs is recorded "Not publicly available", run ONE targeted search.
Free search first; keyed only behind the preview credit guards. A fact
needs two independent sources. Never invent. No network: injected fakes.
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


def results(*domains):
    return [{"title": "stats", "url": "https://%s/x" % d} for d in domains]


class MissingStatPlanTests(unittest.TestCase):
    def test_xg_missing_for_totals_is_planned(self):
        plan = ps.plan_missing_stat_searches([verdict()])
        self.assertEqual([p["stat"] for p in plan], ["xg"])
        self.assertIn("Alpha", plan[0]["query"])
        self.assertIn("expected goals", plan[0]["query"])

    def test_present_xg_and_explicit_list(self):
        self.assertEqual(ps.plan_missing_stat_searches(
            [verdict(xg_source="fotmob")]), [])
        plan = ps.plan_missing_stat_searches(
            [verdict(xg_source="fotmob", missing_stats=["referee", "h2h"])])
        self.assertEqual([p["stat"] for p in plan], ["referee", "h2h"])

    def test_caps_and_priority(self):
        vs = [verdict(eventId="sr:match:%d" % i, home="H%d" % i,
                      combined_score=i, missing_stats=["xg", "h2h",
                                                     "referee"])
              for i in range(30)]
        plan = ps.plan_missing_stat_searches(vs, per_fixture_cap=2,
                                            board_cap=10)
        self.assertEqual(len(plan), 10)
        # Highest combined score first.
        self.assertEqual(plan[0]["eventIds"], ["sr:match:29"])

    def test_dedupe_team_stat_shared(self):
        vs = [verdict(eventId="sr:match:1"),
              verdict(eventId="sr:match:2", away="Gamma")]
        plan = ps.plan_missing_stat_searches(vs)
        self.assertEqual(len(plan), 1)
        self.assertEqual(sorted(plan[0]["eventIds"]),
                         ["sr:match:1", "sr:match:2"])


class MissingStatRunTests(unittest.TestCase):
    def plan(self):
        return ps.plan_missing_stat_searches([verdict()])

    def test_free_first_two_sources_found(self):
        keyed = []
        out = ps.run_missing_stat_pass(
            self.plan(),
            free_search_fn=lambda q, limit: results("a.com", "b.com"),
            keyed_search_fn=lambda q, limit: keyed.append(q) or [],
            credit_fn=lambda: 1000)
        rec = out["records"][0]
        self.assertEqual(keyed, [])
        self.assertEqual(rec["status"], "found")
        self.assertEqual(rec["provider"], "free")
        self.assertEqual(rec["vetted_count"], 2)
        self.assertTrue(rec["second_source_ok"])

    def test_one_source_is_not_a_fact(self):
        out = ps.run_missing_stat_pass(
            self.plan(),
            free_search_fn=lambda q, limit: results("a.com"))
        rec = out["records"][0]
        self.assertEqual(rec["status"], "unavailable")
        self.assertEqual(rec["note"], "Not publicly available")
        self.assertFalse(rec["second_source_ok"])
        self.assertTrue(rec["attempted"])

    def test_keyed_only_with_credits_and_circuit_break(self):
        calls = []

        def keyed(q, limit):
            calls.append(q)
            raise RuntimeError("402 out of credits")

        vs = [verdict(eventId="sr:match:%d" % i, home="H%d" % i)
              for i in range(3)]
        out = ps.run_missing_stat_pass(
            ps.plan_missing_stat_searches(vs),
            free_search_fn=lambda q, limit: [],
            keyed_search_fn=keyed, credit_fn=lambda: 1000)
        self.assertEqual(len(calls), 1)  # first 402 breaks circuit
        self.assertTrue(out["summary"]["circuit_broken"])

        calls.clear()
        out = ps.run_missing_stat_pass(
            self.plan(), free_search_fn=lambda q, limit: [],
            keyed_search_fn=lambda q, limit: calls.append(q) or [],
            credit_fn=lambda: None)
        self.assertEqual(calls, [])  # unknown credits never burn
        self.assertEqual(out["records"][0]["status"], "unavailable")

    def test_stamp_and_coverage(self):
        vs = [verdict()]
        out = ps.run_missing_stat_pass(
            ps.plan_missing_stat_searches(vs),
            free_search_fn=lambda q, limit: [])
        cov = ps.apply_missing_stat_records(vs, out["records"])
        self.assertEqual(vs[0]["missing_stats_unavailable"], ["xg"])
        self.assertEqual(vs[0]["missing_stat_searches"][0]["query"],
                         out["records"][0]["query"])
        self.assertEqual(cov["attempted"], 1)
        self.assertEqual(cov["unavailable"], 1)
        self.assertEqual(ps.coverage_summary(vs)["missing_stat_attempted"], 1)


if __name__ == "__main__":
    unittest.main()
