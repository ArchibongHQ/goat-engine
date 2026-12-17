"""Preview credits: free search is the default, keyed Firecrawl is
reserved for the top 20 fixtures only (Peter, 17 Dec 2026).

Before this, run_preview_pass sent every fixture to the keyed search
when credits allowed: 107 fixtures at limit 10 is 214 credits a day.
The missing-stat pass from PR #535 already runs free first; the
preview pass now matches it. Guards kept: credit pre-flight, break
on the first 402 / 429 / auth error, and a fixture nobody searched
records previews_found=None, preview_status not-attempted-credit and
the note "Not publicly available". No network: injected fakes only.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import preview_search as ps


def fixtures(n, scored=True):
    out = []
    for i in range(n):
        f = {"eventId": "sr:match:%d" % i, "query": "Team %d preview" % i}
        if scored:
            # Fixture 0 ranks last, fixture n-1 ranks first, so input
            # order and ranking order disagree on purpose.
            f["combined_score"] = float(i)
        out.append(f)
    return out


def one_preview(q, limit):
    return [{"title": "Preview", "url": "https://free.example/p"}]


def ten_previews(q, limit):
    return [{"title": "P%d" % i, "url": "https://d%d.example/p" % i}
            for i in range(10)]


class PreviewCreditsTop20Tests(unittest.TestCase):
    def test_free_default_all_keyed_only_top20_by_score(self):
        free_calls, keyed_calls = [], []
        out = ps.run_preview_pass(
            fixtures(30),
            free_search_fn=lambda q, limit: free_calls.append(q)
            or one_preview(q, limit),
            keyed_search_fn=lambda q, limit: keyed_calls.append(q)
            or [{"title": "K", "url": "https://keyed.example/p"}],
            credit_fn=lambda: 1000)
        self.assertEqual(len(free_calls), 30)
        self.assertEqual(len(keyed_calls), 20)
        # Top 20 by combined_score are fixtures 10..29.
        self.assertEqual(sorted(keyed_calls),
                         sorted("Team %d preview" % i
                                for i in range(10, 30)))
        self.assertEqual(out["summary"]["searched"], 30)
        self.assertEqual(out["summary"]["keyed_used"], 20)
        self.assertEqual(out["summary"]["keyed_eligible"], 20)
        by_id = {r["eventId"]: r for r in out["records"]}
        self.assertEqual(by_id["sr:match:29"]["provider"], "free+keyed")
        self.assertEqual(by_id["sr:match:0"]["provider"], "free")
        self.assertEqual(by_id["sr:match:0"]["previews_found"], 1)

    def test_keyed_skipped_when_free_already_found_ten(self):
        keyed_calls = []
        out = ps.run_preview_pass(
            fixtures(25), free_search_fn=ten_previews,
            keyed_search_fn=lambda q, limit: keyed_calls.append(q) or [],
            credit_fn=lambda: 1000)
        self.assertEqual(keyed_calls, [])
        self.assertEqual(out["summary"]["keyed_used"], 0)
        self.assertEqual(out["summary"]["searched"], 25)

    def test_no_free_fn_keyed_capped_at_top20_rest_not_attempted(self):
        calls = []
        out = ps.run_preview_pass(
            fixtures(30),
            search_fn=lambda q, limit: calls.append(q) or one_preview(q, limit),
            credit_fn=lambda: 1000)
        self.assertEqual(len(calls), 20)
        self.assertEqual(out["summary"]["searched"], 20)
        self.assertEqual(out["summary"]["not_attempted_credit"], 10)
        for rec in out["records"][:10]:  # lowest ranked, never searched
            self.assertEqual(rec["preview_status"], "not-attempted-credit")
            self.assertIsNone(rec["previews_found"])
            self.assertEqual(rec["preview_note"], "Not publicly available")
        self.assertEqual(len(out["fallback_queue"]), 10)

    def test_unknown_credits_free_still_runs_keyed_never_called(self):
        keyed_calls = []
        out = ps.run_preview_pass(
            fixtures(30), free_search_fn=one_preview,
            keyed_search_fn=lambda q, limit: keyed_calls.append(q) or [],
            credit_fn=lambda: None)
        self.assertEqual(keyed_calls, [])
        self.assertEqual(out["summary"]["searched"], 30)
        self.assertEqual(out["summary"]["preflight_reason"],
                         "preflight-credit-unknown")
        self.assertTrue(all(r["provider"] == "free"
                            for r in out["records"]))

    def test_partial_credits_keyed_goes_to_highest_ranked(self):
        keyed_calls = []
        out = ps.run_preview_pass(
            fixtures(30), free_search_fn=one_preview,
            keyed_search_fn=lambda q, limit: keyed_calls.append(q) or [],
            credit_fn=lambda: 6)  # 3 keyed searches at 2 credits each
        self.assertEqual(sorted(keyed_calls),
                         sorted("Team %d preview" % i
                                for i in (27, 28, 29)))
        self.assertEqual(out["summary"]["keyed_used"], 3)
        self.assertEqual(out["summary"]["searched"], 30)

    def test_first_429_or_auth_breaks_keyed_free_records_stand(self):
        for err in ("429 Too Many Requests", "401 Unauthorized",
                    "403 Forbidden", "402 out of credits"):
            with self.subTest(err=err):
                keyed_calls = []

                def keyed(q, limit):
                    keyed_calls.append(q)
                    raise RuntimeError(err)

                out = ps.run_preview_pass(
                    fixtures(30), free_search_fn=one_preview,
                    keyed_search_fn=keyed, credit_fn=lambda: 1000)
                self.assertEqual(len(keyed_calls), 1)
                self.assertTrue(out["summary"]["circuit_broken"])
                # Free search already covered every fixture, so no
                # record claims an absence that never happened.
                self.assertEqual(out["summary"]["searched"], 30)
                self.assertTrue(all(r["previews_found"] == 1
                                    for r in out["records"]))

    def test_keyed_break_without_free_marks_rest_not_attempted(self):
        calls = []

        def keyed(q, limit):
            calls.append(q)
            if len(calls) == 2:
                raise RuntimeError("429 rate limit")
            return one_preview(q, limit)

        out = ps.run_preview_pass(fixtures(30), search_fn=keyed,
                                  credit_fn=lambda: 1000)
        self.assertEqual(len(calls), 2)
        self.assertTrue(out["summary"]["circuit_broken"])
        self.assertEqual(out["summary"]["searched"], 1)
        for rec in out["records"]:
            if rec["preview_status"] != "searched":
                self.assertEqual(rec["preview_status"],
                                 "not-attempted-credit")
                self.assertIsNone(rec["previews_found"])
                self.assertEqual(rec["preview_note"],
                                 "Not publicly available")

    def test_ranking_falls_back_to_confidence_then_input_order(self):
        conf = [{"eventId": "sr:match:%d" % i,
                 "query": "Team %d preview" % i, "confidence": float(i)}
                for i in range(25)]
        keyed_calls = []
        ps.run_preview_pass(
            conf, free_search_fn=one_preview,
            keyed_search_fn=lambda q, limit: keyed_calls.append(q) or [],
            credit_fn=lambda: 1000)
        self.assertEqual(sorted(keyed_calls),
                         sorted("Team %d preview" % i
                                for i in range(5, 25)))
        plain_calls = []
        ps.run_preview_pass(
            fixtures(25, scored=False), free_search_fn=one_preview,
            keyed_search_fn=lambda q, limit: plain_calls.append(q) or [],
            credit_fn=lambda: 1000)
        self.assertEqual(plain_calls,
                         ["Team %d preview" % i for i in range(20)])

    def test_estimated_credits_counts_keyed_top20_only(self):
        out = ps.run_preview_pass(
            fixtures(107), free_search_fn=one_preview,
            keyed_search_fn=lambda q, limit: [], credit_fn=lambda: 1000)
        # 20 keyed searches at 2 credits, not 107 fixtures at 214.
        self.assertEqual(out["summary"]["estimated_credits"], 40)
        self.assertEqual(out["summary"]["keyed_used"], 20)


if __name__ == "__main__":
    unittest.main()
