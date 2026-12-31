#!/usr/bin/env python3
"""All-issues package D: validator, verifier, chain ledger and refresh listing.

Purpose: failing-first regression tests for appendix GS. Covers the
dated validator result artefact, stale validator generation refusal,
missing RESULT and timeout complete false exit 2, discover_verifier_file
edge cases, checklist.html invalidation and transition marker, exhausted
listing chunk classification and 10/20/40 retry backoff.

Inputs: temporary fixtures and fake transports only. No live board,
network, booking or delivery.
Exit: unittest/pytest status.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import book_slips_api as BSA  # noqa: E402
import refresh_selection_odds as r  # noqa: E402
import run_checklist as rc  # noqa: E402
from test_run_checklist import ChecklistCase  # noqa: E402
import test_run_checklist as _trc  # noqa: E402

TRC = _trc.rc


PAY = {"bizCode": 10000, "data": {"markets": [
    {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
     "outcomes": [{"desc": "Over 2.5", "odds": 1.9},
                  {"desc": "Under 2.5", "odds": 1.9}]}]}}


def sel(event_id="sr:match:1", market_id="18"):
    return {
        "eventId": event_id, "verdict": "SELECTION",
        "market": "Over/Under", "outcome": "Over 2.5", "odds": 2.0,
        "confidence": 60, "raw_prob": 60, "implied_prob": 50,
        "value_edge": 10, "raw_edge": 10, "odds_age_hours": 10,
        "kickoff_wat": "2026-12-12 18:00:00+01:00",
        "odds_check": {"book_odds": 2.0},
        "bookAs": {"market_id": market_id,
                   "market_name": "Over/Under",
                   "selection_desc": "Over 2.5",
                   "specifier": "total=2.5"}}


class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ListingClassificationTests(unittest.TestCase):
    def test_exhausted_chunk_is_rate_limited_pending_never_gone(self):
        def urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if "marketId=1&" in url:
                return _Resp(json.dumps({"bizCode": 19411}).encode())
            return _Resp(json.dumps({
                "bizCode": 10000, "data": {"totalNum": 1, "tournaments": [
                    {"events": [{"eventId": "sr:match:2",
                                 "markets": PAY["data"]["markets"]}]}]}
            }).encode())
        sleeps = []
        by, req, outcomes = r.fetch_listing_batch(
            ["1", "2"], urlopen_fn=urlopen, sleep_fn=sleeps.append,
            pace=0, chunk=1, return_outcomes=True)
        # Chunk 1 exhausted after 4 attempts; backoff 10, 20, 40.
        self.assertEqual(sleeps, [10.0, 20.0, 40.0])
        self.assertTrue(outcomes[0]["exhausted"])
        self.assertEqual(outcomes[0]["biz_code"], 19411)
        self.assertEqual(outcomes[0]["market_ids"], ["1"])
        self.assertFalse(outcomes[1]["exhausted"])
        self.assertIn("sr:match:2", by)

    def test_batch_refresh_exhausted_chunk_stays_pending_no_rescue(self):
        v1 = sel("sr:match:1", "18")
        v2 = sel("sr:match:2", "19")

        pay19 = json.loads(json.dumps(PAY))
        pay19["data"]["markets"][0]["id"] = "19"

        def batch_fn(ids, log_fn=None, return_outcomes=False):
            return ({"sr:match:2": (pay19, "2026-12-12T12:00:00Z")}, 4,
                    [{"market_ids": ["18"], "exhausted": True,
                      "biz_code": 19411},
                     {"market_ids": ["19"], "exhausted": False,
                      "biz_code": 10000}])

        with mock.patch.object(
                r, "_rescue_gone",
                side_effect=AssertionError("rescue never called")), \
                mock.patch.object(
                r, "mark_gone",
                side_effect=AssertionError("mark_gone never called")):
            stats = r.batch_refresh(
                [v1, v2], batch_fn=batch_fn,
                now_fn=lambda: "2026-12-12T12:30:00Z")
        self.assertEqual(stats["rate_limited"], 1)
        self.assertEqual(stats["batch_gone"], 0)
        self.assertEqual(stats["batch_unresolved"], 1)
        self.assertTrue(v1.get("needs_odds_refresh"))
        self.assertEqual(v1.get("needs_odds_refresh_reason"),
                         "rate_limited")

    def test_first_chunk_paced_when_prior_step_ran(self):
        def urlopen(req, timeout=0):
            return _Resp(json.dumps({
                "bizCode": 10000, "data": {"totalNum": 1, "tournaments": [
                    {"events": [{"eventId": "sr:match:1",
                                 "markets": PAY["data"]["markets"]}]}]}
            }).encode())
        sleeps = []
        r.fetch_listing_batch(
            ["18"], urlopen_fn=urlopen, sleep_fn=sleeps.append,
            pace=2.0, pace_first=True)
        self.assertEqual(sleeps[0], 2.0)


class ValidatorArtefactTests(ChecklistCase):
    def _dated_path(self):
        return os.path.join(
            self.dir, rc.validator_result_name(self.dir))

    def test_checklist_writes_dated_validator_result(self):
        code, _items = self.check()
        path = self._dated_path()
        self.assertTrue(os.path.isfile(path), path)
        with open(path, encoding="utf-8") as f:
            vr = json.load(f)
        with open(os.path.join(self.dir, "checklist.json"),
                  encoding="utf-8") as f:
            ck = json.load(f)

        def sha(name):
            with open(os.path.join(self.dir, name), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(vr["verdicts_sha256"], sha("verdicts.json"))
        self.assertEqual(vr["slips_sha256"], sha("slips.json"))
        self.assertEqual(vr["validator_exit"], ck["validator_exit"])
        self.assertEqual(vr["generation_id"], ck.get("generation_id"))
        self.assertIn("complete", vr)
        self.assertIn("+01:00", vr["timestamp_wat"])
        self.assertIsInstance(vr["findings_by_rule"], dict)

    def test_stale_generation_validator_result_refused(self):
        self.write()
        path = self._dated_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"generation_id": "old-generation", "validator_exit": 0,
                       "complete": True}, f)
        doc, reason = rc.load_validator_result(
            self.dir, generation_id="new-generation")
        self.assertIsNone(doc)
        self.assertIn("stale result refused", reason)
        self.check()
        with open(os.path.join(self.dir, "checklist.json"),
                  encoding="utf-8") as f:
            ck = json.load(f)
        self.assertIn("old-generation",
                      ck.get("stale_validator_result_refused", ""))
        with open(path, encoding="utf-8") as f:
            fresh = json.load(f)
        self.assertNotEqual(fresh["generation_id"], "old-generation")

    def test_validator_missing_result_line_writes_complete_false_exit_2(self):
        fake = os.path.join(self.dir, "fake_validator.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("print('no result line here')\n")
        with mock.patch.object(TRC, "VALIDATOR", fake):
            self.check()
        with open(self._dated_path(), encoding="utf-8") as f:
            vr = json.load(f)
        self.assertFalse(vr["complete"])
        self.assertEqual(vr["validator_exit"], 2)

    def test_validator_timeout_writes_complete_false_exit_2(self):
        real_run = subprocess.run

        def fake_run(cmd, *a, **kw):
            if any(str(x) == str(TRC.VALIDATOR) for x in cmd):
                raise subprocess.TimeoutExpired(cmd, 120)
            return real_run(cmd, *a, **kw)
        with mock.patch.object(TRC.subprocess, "run", side_effect=fake_run):
            self.check()
        with open(self._dated_path(), encoding="utf-8") as f:
            vr = json.load(f)
        self.assertFalse(vr["complete"])
        self.assertEqual(vr["validator_exit"], 2)

    def test_discover_verifier_file_edges(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        dd = os.path.join(d, "2026-12-31")
        os.makedirs(dd)
        # Early prefix never wires onto a main verdicts file.
        with open(os.path.join(
                dd, "early_engine_selfcheck_result_2026-12-31.json"),
                "w") as f:
            json.dump({"verdict": "PASS"}, f)
        self.assertIsNone(
            rc.discover_verifier_file(dd, "verdicts.json"))
        # Same-date engine_selfcheck preferred, then verifier_result.
        with open(os.path.join(
                dd, "verifier_result_2026-12-31.json"), "w") as f:
            json.dump({"verdict": "PASS"}, f)
        self.assertEqual(
            rc.discover_verifier_file(dd, "verdicts.json"),
            "verifier_result_2026-12-31.json")
        with open(os.path.join(
                dd, "engine_selfcheck_result_2026-12-31.json"),
                "w") as f:
            json.dump({"verdict": "PASS"}, f)
        self.assertEqual(
            rc.discover_verifier_file(dd, "verdicts.json"),
            "engine_selfcheck_result_2026-12-31.json")
        # Ambiguous undated folder wires nothing.
        with open(os.path.join(dd, "verifier_result_a.json"), "w") as f:
            json.dump({"verdict": "PASS"}, f)
        with open(os.path.join(dd, "verifier_result_b.json"), "w") as f:
            json.dump({"verdict": "PASS"}, f)
        self.assertIsNone(
            rc.discover_verifier_file("not-a-date-folder", "verdicts.json"))


class ChecklistTransitionTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": []}, f)
        for name in ("slips.json", "checklist.json",
                     "checklist.html", "report.html"):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write("stale")

    def _refresh(self, extra=None):
        argv = ["--run-dir", self.dir, "--date", "2026-12-31",
                "--invalidate-priced-board", "--no-batch", "--no-regate",
                "--no-dead-conversion", "--no-snapshot", "--pace", "0"]
        if extra:
            argv += extra
        return r.main(argv, fetch_fn=lambda eid: PAY)

    def test_invalidation_renames_checklist_html_with_same_stamp(self):
        self._refresh()
        live = set(os.listdir(self.dir))
        for name in ("slips.json", "checklist.json", "report.html"):
            self.assertNotIn(name, live)
        backups = [n for n in live if ".pre-refresh-" in n]
        self.assertTrue(any(n.startswith("checklist.html.pre-refresh-")
                            for n in backups), backups)
        stamps = set(n.split(".pre-refresh-", 1)[1] for n in backups)
        self.assertEqual(len(stamps), 1)

    def test_refresh_failure_leaves_named_transition_and_booking_refuses(self):
        old = os.environ.get("GOAT_REGEN_TIME_WAT")
        os.environ["GOAT_REGEN_TIME_WAT"] = "not-a-valid-time"
        try:
            code = r.main([
                "--run-dir", self.dir, "--date", "2026-12-31",
                "--invalidate-priced-board", "--no-batch", "--no-regate",
                "--no-snapshot", "--pace", "0"],
                fetch_fn=lambda eid: PAY)
        finally:
            if old is None:
                os.environ.pop("GOAT_REGEN_TIME_WAT", None)
            else:
                os.environ["GOAT_REGEN_TIME_WAT"] = old
        self.assertEqual(code, 2)
        with open(os.path.join(self.dir,
                               "refresh_transition.json")) as f:
            marker = json.load(f)
        self.assertEqual(marker["status"], "failed")
        self.assertEqual(marker["failed_step"],
                         "dead_conversion_invalid_regen_time")
        self.assertTrue(marker["codes_zero"])
        self.assertIn("checklist.html", marker["backups"])
        self.assertTrue(marker["stamp"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as caught:
                BSA.refuse_if_withheld(self.dir, "a" * 40)
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("refresh_transition.json", out.getvalue())


if __name__ == "__main__":
    unittest.main()
