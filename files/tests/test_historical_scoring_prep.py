#!/usr/bin/env python3
"""Issue 7: copied-folder fresh fetch prep for 24 Dec 2026.

The historical guard needs a validator bundle naming 24 Dec as latest
with scored_days 22 before the real run, but the producer needs a
real 24 Dec scores record, which only exists after scoring. The safe
route scores a copy first: fresh BetExplorer fetch into the copy,
never the stale 25 Dec results, tracker untouched until every guard
passes on the copy. These tests pin the prep half of that route.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import historical_scoring_guard as guard  # noqa: E402
import historical_scoring_prep as prep  # noqa: E402

TODAY = "2026-12-30"


def tracker_doc(n=21):
    days = [{"date": "2026-12-%02d" % d} for d in range(1, 20)]
    days += [{"date": "2026-12-22"}, {"date": "2026-12-23"}]
    return {"days": days[:n]}


class PrepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.source = os.path.join(self.tmp.name, "runs", "2026-12-24")
        os.makedirs(self.source)
        for name, doc in (
                ("verdicts.json", {"date": "2026-12-24", "picks": []}),
                ("events.json", {"events": []}),
                ("early_events.json", {"events": []}),
                ("results.json", {"date": "2026-12-24",
                                  "second_source": "betexplorer",
                                  "fetched_at": "2026-12-25T05:41:46Z",
                                  "second_source_delta": {"disputed": 0}}),
                ("scores.json", {"date": "2026-12-24", "picks": []}),
                ("postmortem_2026-12-24.json", {"stale": True})):
            with open(os.path.join(self.source, name), "w") as fh:
                json.dump(doc, fh)
        self.tracker = os.path.join(self.tmp.name, "tracker.json")
        with open(self.tracker, "w") as fh:
            json.dump(tracker_doc(), fh)
        self.dest = os.path.join(self.tmp.name, "copy", "2026-12-24")

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self, **kw):
        kw.setdefault("authority_ref", guard.AUTHORITY_REF)
        kw.setdefault("today_iso", TODAY)
        kw.setdefault("prepared_at_wat", "2026-12-30T21:55:00+01:00")
        return prep.prepare_copy(self.source, self.dest, "2026-12-24",
                                 self.tracker, **kw)

    def tracker_hash(self):
        with open(self.tracker, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    def test_copy_excludes_stale_outputs_and_keeps_inputs(self):
        before = self.tracker_hash()
        manifest = self.prepare()
        self.assertTrue(os.path.isfile(
            os.path.join(self.dest, "verdicts.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.dest, "early_events.json")))
        for stale in ("results.json", "scores.json",
                      "postmortem_2026-12-24.json"):
            self.assertFalse(os.path.exists(
                os.path.join(self.dest, stale)), stale)
            self.assertIn(stale, manifest["excluded_stale_outputs"])
        self.assertEqual(manifest["tracker_before"], 21)
        self.assertEqual(manifest["tracker_after_expected"], 22)
        self.assertEqual(manifest["second_source_expected"],
                         "betexplorer")
        self.assertIn("results_fetch.py", manifest["fetch_argv"][1])
        self.assertIn("--include-events", manifest["fetch_argv"])
        # Prep never touches the tracker.
        self.assertEqual(self.tracker_hash(), before)
        self.assertTrue(os.path.isfile(
            os.path.join(self.dest, "historical_prep.json")))

    def test_wrong_authority_refuses_and_copies_nothing(self):
        with self.assertRaises(prep.PrepRefusal):
            self.prepare(authority_ref="Peter said go")
        self.assertFalse(os.path.exists(self.dest))

    def test_tracker_not_21_refuses(self):
        with open(self.tracker, "w") as fh:
            json.dump(tracker_doc(20), fh)
        with self.assertRaises(prep.PrepRefusal):
            self.prepare()
        self.assertFalse(os.path.exists(self.dest))

    def test_existing_dest_refuses(self):
        os.makedirs(self.dest)
        with self.assertRaises(prep.PrepRefusal):
            self.prepare()

    def write_results(self, **over):
        doc = {"date": "2026-12-24", "second_source": "betexplorer",
               "fetched_at": "2026-12-30T21:00:00Z",
               "second_source_delta": {"disputed": 0, "confirmed": 5},
               "missing": [], "header": {"disputed": []}}
        doc.update(over)
        with open(os.path.join(self.dest, "results.json"), "w") as fh:
            json.dump(doc, fh)
        return doc

    def test_fresh_results_verify(self):
        self.prepare()
        self.write_results()
        verdict = prep.verify_fresh_results(
            self.dest, "2026-12-24",
            fresh_after_wat="2026-12-30T21:55:00+01:00")
        self.assertEqual(verdict["second_source"], "betexplorer")
        self.assertEqual(verdict["disputed"], 0)

    def test_stale_fetch_refused(self):
        self.prepare()
        self.write_results(fetched_at="2026-12-25T05:41:46Z")
        with self.assertRaises(prep.PrepRefusal) as ctx:
            prep.verify_fresh_results(
                self.dest, "2026-12-24",
                fresh_after_wat="2026-12-30T21:55:00+01:00")
        self.assertIn("stale", str(ctx.exception))

    def test_disputed_and_off_refused(self):
        self.prepare()
        self.write_results(second_source_delta={"disputed": 1})
        with self.assertRaises(prep.PrepRefusal):
            prep.verify_fresh_results(
                self.dest, "2026-12-24",
                fresh_after_wat="2026-12-30T21:55:00+01:00")
        self.write_results(second_source="off")
        with self.assertRaises(prep.PrepRefusal):
            prep.verify_fresh_results(
                self.dest, "2026-12-24",
                fresh_after_wat="2026-12-30T21:55:00+01:00")


if __name__ == "__main__":
    unittest.main()
