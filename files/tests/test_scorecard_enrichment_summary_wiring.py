#!/usr/bin/env python3
"""Scorecard wiring: enrichment summary reaches the night board.

The enricher reports every step by name in enrichment_summary.json
(D-28): ok, partial, missing or failed, with the top-level partial
flag and missing_steps naming the steps that produced nothing. The
gate reads it for reporting only and no board showed it, so a day
analysed on partial enrichment read the same as a full day. The
night board must surface each step, derive the standing from the
step rows rather than trusting the summary fields, and flag where
the summary fields disagree with the steps they summarise.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import build_scorecard as builder


def _run_dir(tmp, summary=None, name="enrichment_summary.json"):
    run = os.path.join(tmp, "2026-12-17")
    os.makedirs(run)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": []}, f)
    if summary is not None:
        with open(os.path.join(run, name), "w") as f:
            json.dump(summary, f)
    return run


SUMMARY = {
    "run": "2026-12-17",
    "generated_at_utc": "2026-12-17T05:10:00Z",
    "partial": True,
    "missing_steps": ["match_timeline"],
    "steps": [
        {"name": "match_statistics", "status": "ok",
         "duration_ms": 1200,
         "detail": {"needed": 80, "fetched": 80, "failed": 0}},
        {"name": "match_timeline", "status": "missing",
         "duration_ms": 900,
         "detail": {"needed": 80, "fetched": 0, "failed": 80}},
        {"name": "livescore", "status": "partial",
         "duration_ms": 300,
         "detail": {"needed": 80, "fetched": 61, "failed": 19}},
        {"name": "coverage", "status": "ok", "duration_ms": 50,
         "detail": {"families": 12}},
    ],
}


class TestScorecardEnrichmentSummaryWiring(unittest.TestCase):
    def test_steps_rendered_with_missing_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, SUMMARY), "main"))
        self.assertIn("Enrichment steps", doc)
        self.assertIn("2 of 4", doc)           # steps ok
        self.assertIn("match_timeline", doc)   # missing step named
        self.assertIn("missing", doc)
        self.assertIn("livescore", doc)        # partial step named
        self.assertIn("partial", doc)

    def test_missing_file_is_honest_not_full_enrichment(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, None), "main"))
        self.assertIn("Enrichment steps", doc)
        self.assertIn("not available", doc)
        self.assertIn("never read as every step ran", doc)

    def test_standing_derived_not_trusted(self):
        # A summary claiming all clear must not override the step
        # rows it actually carries.
        lying = dict(SUMMARY, partial=False, missing_steps=[])
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, lying), "main"))
        self.assertIn("2 of 4", doc)
        self.assertIn("match_timeline", doc)
        self.assertIn("disagrees", doc)

    def test_all_ok_reads_plainly(self):
        summary = {"run": "2026-12-17", "partial": False,
                   "missing_steps": [],
                   "steps": [{"name": "coverage", "status": "ok",
                              "duration_ms": 50}]}
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertIn("1 of 1", doc)
        self.assertIn("produced nothing: none", doc)

    def test_early_summary_used_when_main_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, SUMMARY,
                         name="early_enrichment_summary.json"), "main"))
        self.assertIn("2 of 4", doc)
        self.assertIn("early_enrichment_summary.json", doc)

    def test_hostile_values_escaped_and_typed(self):
        summary = {"partial": "yes", "missing_steps": "coverage",
                   "steps": [
                       {"name": "<b>coverage</b>", "status": "ok",
                        "duration_ms": "<script>x</script>",
                        "detail": {"needed": True, "failed": -1},
                        "note": "<i>note</i>"},
                       {"name": "livescore", "status": "banana"},
                       "not-a-step",
                   ]}
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertNotIn("<b>coverage</b>", doc)
        self.assertIn("&lt;b&gt;coverage&lt;/b&gt;", doc)
        self.assertNotIn("<script>x</script>", doc)
        self.assertNotIn("<i>note</i>", doc)
        self.assertIn("not recorded", doc)

    def test_huge_integer_count_does_not_crash_scorecard(self):
        summary = {"steps": [{"name": "coverage", "status": "ok",
                              "duration_ms": 10 ** 400}]}
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertIn("coverage", doc)

    def test_wrong_shape_steps_do_not_crash_scorecard(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, {"steps": 123}), "main"))
        self.assertIn("Enrichment steps: 0 of 0", doc)

    def test_non_finite_counts_read_not_recorded(self):
        summary = {"steps": [{"name": "coverage", "status": "ok",
                              "duration_ms": float("nan"),
                              "detail": {"needed": float("inf")}}]}
        with tempfile.TemporaryDirectory() as tmp:
            doc = builder.build(builder.gather(
                _run_dir(tmp, summary), "main"))
        self.assertIn("needed not recorded", doc)


if __name__ == "__main__":
    unittest.main()
