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
import math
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
        # 30 first searches, then the top 20 are deepened with 4
        # variant queries each (18 Dec 2026 depth fix): free calls
        # grow, keyed calls do not.
        self.assertEqual(len(free_calls), 30 + 20 * 4)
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


class ReviewerDefectTests(unittest.TestCase):
    def test_unknown_credits_never_burn_and_never_raise(self):
        bad_credit_fns = [
            None,  # credit_fn omitted entirely
            lambda: None,
            lambda: math.nan,
            lambda: math.inf,
            lambda: -math.inf,
            lambda: "1000",
            lambda: True,
            lambda: object(),
        ]
        for credit_fn in bad_credit_fns:
            with self.subTest(credit_fn=credit_fn):
                keyed_calls = []
                kwargs = {} if credit_fn is None else {
                    "credit_fn": credit_fn}
                out = ps.run_preview_pass(
                    fixtures(30), free_search_fn=one_preview,
                    keyed_search_fn=lambda q, limit:
                    keyed_calls.append(q) or [],
                    **kwargs)
                self.assertEqual(keyed_calls, [])
                self.assertEqual(out["summary"]["keyed_used"], 0)
                self.assertEqual(out["summary"]["searched"], 30)
                self.assertEqual(out["summary"]["preflight_reason"],
                                 "preflight-credit-unknown")
        # Keyed-only caller with no credit_fn: nothing searched, and
        # absence is never claimed.
        calls = []
        out = ps.run_preview_pass(
            fixtures(3),
            search_fn=lambda q, limit: calls.append(q) or one_preview(
                q, limit))
        self.assertEqual(calls, [])
        self.assertEqual(out["summary"]["searched"], 0)
        self.assertTrue(all(r["previews_found"] is None
                            for r in out["records"]))
        # The missing-stat pass shares the rule.
        plan = [{"stat": "xg", "query": "q", "eventIds": ["e1"]}]
        for credit_fn in (lambda: math.inf, lambda: "1000",
                          lambda: math.nan):
            keyed_calls = []
            out = ps.run_missing_stat_pass(
                plan, lambda q, limit: [],
                keyed_search_fn=lambda q, limit:
                keyed_calls.append(q) or [],
                credit_fn=credit_fn)
            self.assertEqual(keyed_calls, [])
            self.assertEqual(out["summary"]["keyed_used"], 0)

    def test_auth_wording_and_status_attr_break_circuit(self):
        for err in ("Invalid API key", "authentication failed",
                    "api key expired", "invalid_api_key",
                    "Authentication Failed: bad credentials",
                    "expired api key"):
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

        class StatusError(RuntimeError):
            pass

        for attr, value in (("status", 401), ("status_code", 429),
                            ("status", 403), ("status_code", 402)):
            with self.subTest(attr=attr, value=value):
                exc = StatusError("provider refused")
                setattr(exc, attr, value)
                self.assertTrue(ps.is_keyed_break_error(exc))
        resp_exc = StatusError("provider refused")
        resp_exc.response = type("R", (), {"status_code": 401})()
        self.assertTrue(ps.is_keyed_break_error(resp_exc))
        str_exc = StatusError("provider refused")
        str_exc.status = "403"
        self.assertTrue(ps.is_keyed_break_error(str_exc))

        class HostileError(RuntimeError):
            @property
            def response(self):
                raise RuntimeError("boom")

        self.assertFalse(ps.is_keyed_break_error(
            HostileError("provider refused")))

    def test_status_code_substrings_do_not_false_break(self):
        for err in ("upstream error 4030", "code 14290",
                    "request 14020 failed", "id 4019"):
            with self.subTest(err=err):
                self.assertFalse(ps.is_keyed_break_error(RuntimeError(err)))
                self.assertFalse(ps.is_credit_error(RuntimeError(err)))
        for err in ("HTTP 403", "(429) slow down", "status:401",
                    "FIRECRAWL_OUT_OF_CREDITS (402)"):
            with self.subTest(err=err):
                self.assertTrue(ps.is_keyed_break_error(RuntimeError(err)))

    def _keyed_order(self, rows, top_n=1):
        calls = []
        ps.run_preview_pass(
            rows, free_search_fn=one_preview,
            keyed_search_fn=lambda q, limit: calls.append(q) or [],
            credit_fn=lambda: 1000, keyed_top_n=top_n)
        return calls

    def test_ranking_tuple_combined_then_confidence_then_input(self):
        rows = [
            {"eventId": "a", "query": "A", "combined_score": 50,
             "confidence": 10},
            {"eventId": "b", "query": "B", "combined_score": 50,
             "confidence": 90},
            {"eventId": "c", "query": "C", "combined_score": 60,
             "confidence": 1},
        ]
        # Combined first (C), confidence breaks the 50 tie (B before A,
        # against input order).
        self.assertEqual(self._keyed_order(rows, top_n=3),
                         ["C", "B", "A"])
        tied = [
            {"eventId": "a", "query": "A", "combined_score": 50,
             "confidence": 90},
            {"eventId": "b", "query": "B", "combined_score": 50,
             "confidence": 90},
        ]
        self.assertEqual(self._keyed_order(tied, top_n=2), ["A", "B"])

    def test_ranking_mixed_scale_rule(self):
        # Confidence is never compared against combined_score: any
        # recorded combined_score, even a negative one, outranks a
        # confidence-only fixture however high its confidence. Missing
        # or non-finite values rank below every recorded value.
        rows = [
            {"eventId": "a", "query": "A", "confidence": 95},
            {"eventId": "b", "query": "B", "combined_score": 5,
             "confidence": 1},
            {"eventId": "c", "query": "C", "combined_score": -1,
             "confidence": 0},
            {"eventId": "d", "query": "D", "combined_score": math.nan,
             "confidence": 99},
            {"eventId": "e", "query": "E", "combined_score": "80",
             "confidence": 50},
        ]
        self.assertEqual(self._keyed_order(rows, top_n=5),
                         ["B", "C", "D", "A", "E"])

    def test_keyed_top_n_clamped_to_0_20(self):
        for top_n, expected in ((100, 20), (21, 20), (20, 20),
                                (0, 0), (-5, 0), (math.nan, 0),
                                ("20", 0), (None, 0), (True, 0)):
            with self.subTest(top_n=top_n):
                out = ps.run_preview_pass(
                    fixtures(30), free_search_fn=one_preview,
                    keyed_search_fn=lambda q, limit: [],
                    credit_fn=lambda: 1000, keyed_top_n=top_n)
                self.assertEqual(out["summary"]["keyed_eligible"],
                                 expected)
                self.assertEqual(out["summary"]["keyed_used"], expected)

    def test_estimated_credits_capped_at_40_regardless_of_limit(self):
        for limit, expected_used in ((10, 20), (20, 10), (100, 2)):
            with self.subTest(limit=limit):
                out = ps.run_preview_pass(
                    fixtures(30), free_search_fn=one_preview,
                    keyed_search_fn=lambda q, limit: [],
                    credit_fn=lambda: 1000, limit=limit)
                self.assertEqual(out["summary"]["estimated_credits"], 40)
                self.assertEqual(out["summary"]["keyed_used"],
                                 expected_used)
        for limit in (0, -1, "10", math.nan, None):
            with self.subTest(limit=limit):
                out = ps.run_preview_pass(
                    fixtures(30), free_search_fn=one_preview,
                    keyed_search_fn=lambda q, limit: [],
                    credit_fn=lambda: 1000, limit=limit)
                self.assertEqual(out["summary"]["limit"],
                                 ps.DEFAULT_LIMIT)
                self.assertEqual(out["summary"]["estimated_credits"], 40)
                self.assertEqual(out["summary"]["keyed_used"], 20)

    def test_cron_prose_pins_limit_10(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        path = os.path.join(
            root, "crons", "daily",
            "daily-oracle-pipeline__daily@01:00:00.md")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("limit=10", text)


if __name__ == "__main__":
    unittest.main()
