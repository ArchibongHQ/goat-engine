#!/usr/bin/env python3
"""Audit slice 4 (14 Dec 2026): sidecars/hypothesis/harm LIVE.

Regressions for the header-only NB/DC sidecars (inner story_verdict
read instead of outer record), hypothesis registry FileNotFoundError
in the run folder, and harm monitor silent n=0.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hypothesis_registry as hr  # noqa: E402
import p0_live  # noqa: E402
import p1_shadow_wiring as wiring  # noqa: E402


def _outer_record(eid="sr:match:1"):
    """Live story_verdicts.json shape: model fields OUTER, pick INNER."""
    return {
        "eventId": eid, "league": "Test League",
        "lambda_home": 1.6, "lambda_away": 1.1,
        "mu_corners_home": 5.4, "mu_corners_away": 4.6,
        "count_serial_rho": {"CORNERS": 0.12},
        "story_verdict": {"eventId": eid, "market": "1X2",
                          "outcome": "Home", "confidence": 60},
    }


def _events(eid="sr:match:1"):
    return {eid: {"odds": {"markets": [
        {"name": "Corners - Over/Under", "specifier": "total=9.5",
         "outcomes": {"Over 9.5": 1.9, "Under 9.5": 1.9}},
        {"name": "Home Team Total Corners", "specifier": "total=4.5",
         "outcomes": {"Over 4.5": 2.0, "Under 4.5": 1.8}},
    ]}}}


class TestSidecarsLiveShape(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _write_story(self, records):
        with open(os.path.join(self.dir, "story_verdicts.json"), "w") as fh:
            json.dump({"verdicts": records}, fh)

    def test_inner_story_by_eid_still_records_rows(self):
        # Exactly the 14 Dec driver call: story_by_eid is the INNER
        # story_verdict (no mu/lambda); outer file carries them.
        self._write_story([_outer_record()])
        inner = {"sr:match:1": {"eventId": "sr:match:1",
                                "market": "1X2", "outcome": "Home"}}
        rep = wiring.run_p1_shadows(
            self.dir, [{"eventId": "sr:match:1"}], {}, _events(),
            inner, "2026-12-14", env={})
        self.assertEqual(rep["errors"], {})
        nb = rep["slices"]["nb_corners"]
        self.assertEqual(nb["fixtures_recorded"], 1)
        self.assertGreater(nb["rows"], 0)
        self.assertEqual(nb["skip_reasons"]["missing_mu_corners"], 0)
        dc = rep["slices"]["dixon_coles"]
        self.assertEqual(dc["fixtures_recorded"], 1)
        self.assertGreater(dc["rows"], 0)
        for name in ("nb_corners_shadow.jsonl",
                     "dixon_coles_shadow.jsonl"):
            lines = open(os.path.join(self.dir, name)).readlines()
            self.assertGreater(len(lines), 1, name)  # not header-only
            rec = json.loads(lines[1])
            self.assertFalse(rec["decides"])
        nb_rec = json.loads(open(os.path.join(
            self.dir, "nb_corners_shadow.jsonl")).readlines()[1])
        self.assertTrue(all(not r["selectable"]
                            for r in nb_rec["rows"]))  # corners OFF

    def test_empty_sidecar_is_loud_not_silent(self):
        rec = _outer_record()
        for k in ("mu_corners_home", "mu_corners_away",
                  "lambda_home", "lambda_away"):
            rec[k] = None
        self._write_story([rec])
        rep = wiring.run_p1_shadows(
            self.dir, [], {}, _events(), {}, "2026-12-14", env={})
        self.assertIn("nb_corners_empty", rep["errors"])
        self.assertIn("dixon_coles_empty", rep["errors"])
        self.assertEqual(
            rep["slices"]["nb_corners"]["skip_reasons"]
            ["missing_mu_corners"], 1)
        self.assertEqual(
            rep["slices"]["dixon_coles"]["skip_reasons"]
            ["missing_lambda"], 1)

    def test_registry_materialised_into_run_folder(self):
        self._write_story([_outer_record()])
        rep = wiring.run_p1_shadows(
            self.dir, [], {}, _events(), {}, "2026-12-14", env={})
        reg = rep["slices"]["hypothesis_registry"]
        self.assertGreater(reg["hypotheses"], 0)
        self.assertEqual(reg["validation_errors"], [])
        self.assertTrue(os.path.exists(reg["run_folder_copy"]))
        self.assertEqual(hr.validate(hr.load(reg["run_folder_copy"])), [])


class TestHypothesisLoaderFailLoud(unittest.TestCase):
    def test_load_missing_is_loud(self):
        with self.assertRaises(FileNotFoundError) as cm:
            hr.load(os.path.join(tempfile.mkdtemp(), "nope.json"))
        self.assertIn("GOAT_HYPOTHESIS_REGISTRY", str(cm.exception))

    def test_load_resolved_names_searched_paths(self):
        empty = tempfile.mkdtemp()
        # Point env at a missing file and hide the module default by
        # checking candidate order; resolved load must still find the
        # repo registry via DEFAULT_PATH, never invent zero.
        registry, path, searched = hr.load_resolved(
            run_dir=empty, env={"GOAT_HYPOTHESIS_REGISTRY":
                                os.path.join(empty, "missing.json")})
        self.assertTrue(os.path.exists(path))
        self.assertGreater(len(registry["hypotheses"]), 0)
        self.assertEqual(len(searched), 3)


class TestHarmLoudSkip(unittest.TestCase):
    def test_no_feed_names_the_skip(self):
        rep = p0_live.harm_report(tempfile.mkdtemp())
        self.assertEqual(rep["paired_rows_found"], 0)
        self.assertIn("NO paired feed", rep["skip_reason"])
        self.assertIsNone(rep["pending_paired_rows_found"])

    def test_pending_feed_explains_insufficient(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(
                d, "goals_rich_paired_pending.jsonl"), "w") as fh:
            fh.write(json.dumps({"date": "2026-12-14"}) + "\n")
        rep = p0_live.harm_report(d)
        self.assertEqual(rep["pending_paired_rows_found"], 1)
        self.assertIn("awaiting", rep["skip_reason"])


if __name__ == "__main__":
    unittest.main()
