#!/usr/bin/env python3
"""Tests for call_counter.py (STAGED build).

Stdlib unittest only. No live calls, no credentials, no writes outside
the test's own temp dir (tempfile honours TMPDIR — run with an isolated
TMPDIR under ~/workspace/scratch/, never the shared /tmp).

    TMPDIR=~/workspace/scratch/call-counting-tmpdir \
        python3 -m unittest test_call_counter -v
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# Live files dir, read-only import: the manifest-compatibility test feeds
# this module's cost.json into the REAL run_manifest.build_cost_block.
sys.path.insert(0, os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files"))

import call_counter as cc

# Test-change-reason: January 2027 quota freeze judges the real
# current month, so December-dated counting fixtures would refuse as
# frozen. These tests prove counting, not the freeze, so the module
# substitutes a complete release record for the real current month
# and restores the production budget path on teardown. Freeze
# behaviour itself is proven in test_oddspapi_quota_freeze_20270101.
import call_counter as _cc_freeze_fixture
_FREEZE_FIXTURE_OLD = None
_FREEZE_FIXTURE_PATH = None


def setUpModule():
    global _FREEZE_FIXTURE_OLD, _FREEZE_FIXTURE_PATH
    if _FREEZE_FIXTURE_PATH:
        return
    month = datetime.now(timezone.utc).astimezone(
        _cc_freeze_fixture.WAT).strftime("%Y-%m")
    doc = {"provider": "oddspapi", "month": month,
           "monthly_quota": 250, "discovery_budget": 50,
           "closing_reserve": 200,
           "quota_freeze": {
               "provider": "oddspapi", "month": month,
               "frozen": False,
               "reason": "test fixture complete release",
               "release_conditions": {
                   "board_proof": {"evidence_pointer": "fixture"},
                   "lawful_sharp_producer": {
                       "evidence_pointer": "fixture"}},
               "governing_daily_allowance": 250,
               "released_by": "test fixture",
               "released_at": "2026-01-01T00:00:00+01:00"},
           "rules": []}
    fd, _FREEZE_FIXTURE_PATH = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh)
    _FREEZE_FIXTURE_OLD = _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH
    _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH = _FREEZE_FIXTURE_PATH


def tearDownModule():
    global _FREEZE_FIXTURE_OLD, _FREEZE_FIXTURE_PATH
    if not _FREEZE_FIXTURE_PATH:
        return
    _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH = _FREEZE_FIXTURE_OLD
    os.unlink(_FREEZE_FIXTURE_PATH)
    _FREEZE_FIXTURE_OLD = None
    _FREEZE_FIXTURE_PATH = None




class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cc-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = os.path.join(self.tmp, "2026-12-02")
        os.makedirs(self.run_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def counter(self, mtd=13, **kw):
        return cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                              month_to_date=mtd, **kw)


class TestRecordAndSummary(_Base):
    def test_counts_by_provider(self):
        c = self.counter()
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:111", status="ok")
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:222", status="ok")
        c.record("bookie", "orders/share", status="ok",
                 note="code minted")
        c.record("msport", "facts-center/match/detail",
                 event_id="sr:match:111", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id100", status="ok")
        s = c.summary()
        self.assertEqual(s["total_calls"], 6)
        by = s["calls_by_provider"]
        self.assertEqual(by["bookie"]["total"], 3)
        self.assertEqual(by["msport"]["total"], 1)
        self.assertEqual(by["oddspapi"]["total"], 2)
        self.assertEqual(by["oddspapi"]["quota_consumed"], 1)
        self.assertEqual(s["free_calls_this_run"]["oddspapi"], 1)
        q = s["quota"]["oddspapi"]
        self.assertEqual(q["calls_month_to_date_before_run"], 13)
        self.assertEqual(q["calls_this_run"], 1)
        self.assertEqual(q["projected_month_total"], 14)
        self.assertEqual(q["remaining_after_run"], 236)
        self.assertEqual(q["status"], "ok")
        self.assertFalse(s["over_cap"])

    def test_summary_text_names_remaining(self):
        c = self.counter(mtd=13)
        c.record("oddspapi", "/v4/fixtures", status="ok")
        text = c.summary_text()
        self.assertIn("13 used this month + 1 this run = 14/250", text)
        self.assertIn("remaining 236", text)

    def test_e3_ambiguous_recorded_never_retried(self):
        c = self.counter()
        rec = c.record("bookie", "orders/share", status="ambiguous",
                       note="POST timed out after send; may have minted")
        self.assertEqual(rec["status"], "ambiguous")
        # The record carries the outcome, never a code value. The
        # canonical "code minted" note is allowed (it names the
        # outcome, not the code); a code-shaped token is not.
        self.assertFalse(cc._contains_share_code(json.dumps(rec)))
        rec2 = c.record("bookie", "orders/share", status="ok",
                        note="code minted")
        self.assertFalse(cc._contains_share_code(json.dumps(rec2)))
        self.assertEqual(c.summary()["calls_by_provider"]["bookie"]
                         ["ambiguous"], 1)

    def test_unknown_provider_rejected(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("betfair", "/v1/odds", status="ok")


class TestQuotaGuard(_Base):
    def test_quota_exceeded_refusal(self):
        # Baseline 249 + 1 recorded = 250 used; the next quota call
        # must be refused BEFORE it is made — loudly, never silently.
        c = self.counter(mtd=249)
        c.check_before_quota_call("oddspapi", "/v4/fixtures")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        with self.assertRaises(cc.QuotaExceededError) as ctx:
            c.check_before_quota_call("oddspapi", "/v4/odds")
        err = ctx.exception.error
        self.assertEqual(err.code, "CONFIG_ERROR")
        self.assertEqual(err.subtype, "oddspapi_monthly_cap")
        self.assertEqual(err.retryable, "no")
        self.assertIn("250", err.message)
        # The refused call was never recorded.
        self.assertEqual(c.quota_consumed_this_run("oddspapi"), 1)

    def test_quota_exceeded_at_exact_cap(self):
        c = self.counter(mtd=250)
        with self.assertRaises(cc.QuotaExceededError):
            c.check_before_quota_call("oddspapi", "/v4/fixtures")

    def test_quota_free_path(self):
        # History is quota-free: it never consumes quota, and it is
        # allowed while quota remains.
        c = self.counter(mtd=13)
        remaining_before = c.remaining("oddspapi")
        c.check_before_quota_call("oddspapi", "/v4/historical-odds")
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id100", status="ok")
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id200", status="ok")
        self.assertEqual(c.quota_consumed_this_run("oddspapi"), 0)
        self.assertEqual(c.remaining("oddspapi"), remaining_before)
        self.assertEqual(c.free_calls_this_run("oddspapi"), 2)
        self.assertEqual(c.summary()["quota"]["oddspapi"]["status"], "ok")

    def test_history_refused_when_quota_exhausted(self):
        # OddsPapi refuses history once the quota is used up (FAQ) —
        # the free path is gated by the same allow() check.
        c = self.counter(mtd=250)
        with self.assertRaises(cc.QuotaExceededError) as ctx:
            c.check_before_quota_call("oddspapi", "/v4/historical-odds")
        self.assertEqual(ctx.exception.error.subtype,
                         "oddspapi_history_refused")

    def test_unknown_oddspapi_endpoint_assumed_quota(self):
        c = self.counter(mtd=13)
        kind, cost = cc._classify_oddspapi("/v4/something-new")
        self.assertEqual(cost, 1)
        c.record("oddspapi", "/v4/something-new", status="ok")
        self.assertEqual(c.quota_consumed_this_run("oddspapi"), 1)

    def test_unknown_baseline_fails_loud(self):
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=os.path.join(self.tmp, "nope.json"),
                           jsonl_ledger_path=None)
        mtd, source = c.resolve_baseline()
        self.assertIsNone(mtd)
        self.assertEqual(source, "not_available")
        with self.assertRaises(cc.QuotaBaselineUnknownError) as ctx:
            c.check_before_quota_call("oddspapi", "/v4/fixtures")
        self.assertEqual(ctx.exception.error.subtype,
                         "oddspapi_baseline_unknown")
        # Ledger paths live in the error context, not the message
        # (they are filesystem paths, not user-facing text).
        self.assertIn("nope.json",
                      ctx.exception.error.context["attempted_sources"]
                      ["root_ledger"])
        self.assertNotIn("nope.json", ctx.exception.error.message)
        # Unmetered providers are unaffected by an unknown OddsPapi
        # baseline.
        self.assertIsNone(c.check_before_quota_call(
            "bookie", "factsCenter/event"))

    def test_account_endpoint_refused_and_logged(self):
        c = self.counter()
        with self.assertRaises(cc.RefusedEndpointError) as ctx:
            c.record("oddspapi", "/v4/account", status="ok")
        self.assertEqual(ctx.exception.error.subtype,
                         "oddspapi_account_refused")
        # The refusal itself leaves evidence — but no account data.
        self.assertEqual(len(c.records), 1)
        self.assertEqual(c.records[0]["status"], "refused")
        self.assertEqual(c.records[0]["endpoint"], "/v4/account")
        self.assertIsNone(c.records[0]["note"])
        with self.assertRaises(cc.RefusedEndpointError):
            c.check_before_quota_call("oddspapi", "/v4/account")

    def test_endpoint_redaction(self):
        c = self.counter()
        rec = c.record(
            "oddspapi",
            "/v4/fixtures?from=2026-12-01&apiKey=SECRETKEY123&to=2026-12-03",
            status="ok")
        self.assertNotIn("SECRETKEY123", rec["endpoint"])
        self.assertIn("apiKey=<redacted>", rec["endpoint"])
        self.assertIn("from=2026-12-01", rec["endpoint"])


class TestCallLogFile(_Base):
    def test_write_and_reload_roundtrip(self):
        c = self.counter(mtd=13)
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:111", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        path = c.write_call_log()
        self.assertEqual(path, os.path.join(
            self.run_dir, "call_log_2026-12-02.json"))
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["schema_version"], 1)
        self.assertEqual(doc["run_date"], "2026-12-02")
        self.assertEqual(len(doc["records"]), 2)
        self.assertEqual(cc.validate_call_log(doc), [])
        # Reload and re-print: same counts, no re-running.
        c2 = cc.CallCounter.from_call_log(path)
        self.assertEqual(c2.summary()["total_calls"], 2)
        self.assertEqual(c2.quota_consumed_this_run("oddspapi"), 1)

    def test_write_merges_existing_log_instead_of_overwriting(self):
        # M1 (security review 2 Dec 2026): a second writer for the
        # same run date must MERGE, not clobber the first writer's
        # records (capture at 04:15, history pull after settlement).
        c1 = self.counter(mtd=13)
        c1.record("bookie", "factsCenter/event",
                  event_id="sr:match:111", status="ok")
        c1.record("oddspapi", "/v4/fixtures", status="ok")
        c1.write_call_log()
        c2 = self.counter(mtd=13)
        c2.record("oddspapi", "/v4/historical-odds",
                  fixture_id="id123", status="ok")
        c2.write_call_log()
        with open(os.path.join(self.run_dir,
                               "call_log_2026-12-02.json")) as f:
            doc = json.load(f)
        self.assertEqual(len(doc["records"]), 3)
        self.assertEqual([r["seq"] for r in doc["records"]], [1, 2, 3])
        self.assertEqual(doc["summary"]["total_calls"], 3)
        self.assertEqual(cc.validate_call_log(doc), [])

    def test_write_dedups_reloaded_counter(self):
        # A counter loaded from the log (the CLI path) and written
        # again must not duplicate its own records.
        c1 = self.counter(mtd=13)
        c1.record("bookie", "factsCenter/event",
                  event_id="sr:match:111", status="ok")
        path = c1.write_call_log()
        c2 = cc.CallCounter.from_call_log(path, run_dir=self.run_dir)
        c2.record("oddspapi", "/v4/fixtures", status="ok")
        c2.write_call_log()
        with open(path) as f:
            doc = json.load(f)
        self.assertEqual(len(doc["records"]), 2)
        self.assertEqual([r["seq"] for r in doc["records"]], [1, 2])
        self.assertEqual(cc.validate_call_log(doc), [])

    def test_write_refuses_corrupt_existing_log(self):
        path = os.path.join(self.run_dir, "call_log_2026-12-02.json")
        with open(path, "w") as f:
            f.write("{not json")
        c = self.counter(mtd=13)
        c.record("bookie", "factsCenter/event", status="ok")
        with self.assertRaises(ValueError):
            c.write_call_log()
        with open(path) as f:
            self.assertEqual(f.read(), "{not json")

    def test_call_log_rejects_bad_schema(self):
        c = self.counter()
        c.record("bookie", "factsCenter/event", status="ok")
        doc = c.build_call_log()
        doc["schema_version"] = 99
        self.assertTrue(cc.validate_call_log(doc))

    def test_cost_json_feeds_real_manifest(self):
        import run_manifest
        c = self.counter(mtd=13)
        c.record("bookie", "factsCenter/event", status="ok")
        c.record("bookie", "factsCenter/event", status="ok")
        c.record("msport", "facts-center/match/detail", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        c.record("oddspapi", "/v4/historical-odds", status="ok")
        cost = c.cost_json()
        self.assertEqual(cost["oddspapi_calls"], 1)
        self.assertEqual(cost["oddspapi_calls_month_to_date"], 13)
        self.assertEqual(cost["bookie_calls"], 2)
        self.assertEqual(cost["msport_calls"], 1)
        block = run_manifest.build_cost_block(cost)
        self.assertEqual(block["oddspapi"]["status"], "ok")
        self.assertEqual(block["oddspapi"]["remaining_after_run"], 236)
        self.assertIsNone(run_manifest.check_cost_cap(cost))
        # And the over-cap shape is caught by the same manifest check.
        over = dict(cost, oddspapi_calls=238)
        err = run_manifest.check_cost_cap(over)
        self.assertIsNotNone(err)
        self.assertEqual(err.subtype, "oddspapi_monthly_cap")

    def test_pacing_warning(self):
        c = self.counter()
        base = datetime.now(timezone.utc)
        for i, ts in enumerate([base, base + timedelta(seconds=2)]):
            rec = c.record("oddspapi", "/v4/historical-odds",
                           fixture_id=f"id{i}", status="ok")
            rec["timestamp_utc"] = ts.isoformat()
        warns = c.pacing_warnings()
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0]["gap_seconds"], 2.0)
        # 6 s apart is fine.
        c2 = self.counter()
        for i, ts in enumerate([base, base + timedelta(seconds=6)]):
            rec = c2.record("oddspapi", "/v4/historical-odds",
                            fixture_id=f"id{i}", status="ok")
            rec["timestamp_utc"] = ts.isoformat()
        self.assertEqual(c2.pacing_warnings(), [])

    def test_baseline_from_root_ledger(self):
        ledger = os.path.join(self.tmp, "cost_ledger.json")
        with open(ledger, "w", encoding="utf-8") as f:
            json.dump({"month": "2026-12",
                       "oddspapi_calls_month_to_date": 13,
                       "oddspapi_monthly_cap": 250}, f)
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=ledger)
        mtd, source = c.resolve_baseline()
        self.assertEqual(mtd, 13)
        self.assertIn("root_ledger", source)
        # A ledger for the wrong month does not resolve.
        with open(ledger, "w", encoding="utf-8") as f:
            json.dump({"month": "2026-11",
                       "oddspapi_calls_month_to_date": 200}, f)
        c2 = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                            root_ledger_path=ledger)
        self.assertIsNone(c2.resolve_baseline()[0])

    def test_baseline_from_jsonl_ledger(self):
        jl = os.path.join(self.tmp, "quota.jsonl")
        with open(jl, "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "seed", "month": "2026-12",
                                "quota_calls": 13}) + "\n")
            f.write(json.dumps({"kind": "live", "month": "2026-12",
                                "quota_cost": 1,
                                "run_date": "2026-12-01"}) + "\n")
            f.write(json.dumps({"kind": "history", "month": "2026-12",
                                "quota_cost": 0,
                                "run_date": "2026-12-01"}) + "\n")
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=os.path.join(self.tmp, "nope.json"),
                           jsonl_ledger_path=jl)
        mtd, source = c.resolve_baseline()
        self.assertEqual(mtd, 14)  # seed 13 + 1 live call; history is free
        self.assertIn("jsonl_ledger", source)

    def test_provider_baselines_not_shared(self):
        # Regression: the OddsPapi baseline (13) must never be read as
        # The Odds API's credit usage. A capped provider with no own
        # baseline reports not_available and refuses quota calls.
        c = self.counter(mtd=13)
        self.assertIsNone(c.month_to_date_for("odds_api"))
        self.assertEqual(c.quota_status("odds_api")["status"],
                         "not_available")
        with self.assertRaises(cc.QuotaBaselineUnknownError):
            c.check_before_quota_call("odds_api", "/v3/odds", quota_cost=10)
        # The summary must not show an odds_api quota line built from
        # OddsPapi's numbers.
        self.assertNotIn("odds_api", c.summary()["quota"])
        # With an explicit baseline it works.
        c2 = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                            month_to_date=13, baselines={"odds_api": 500})
        self.assertEqual(c2.month_to_date_for("odds_api"), 500)
        self.assertEqual(c2.remaining("odds_api"), 19500)


class TestCLI(_Base):
    def _run_cli(self, *argv):
        return cc.main(["--run-dir", self.run_dir, "--run-date",
                        "2026-12-02", "--mtd", "13",
                        "--root-ledger",
                        os.path.join(self.tmp, "nope.json")] + list(argv))

    def test_cli_check_record_summary_cost_json(self):
        self.assertEqual(self._run_cli(
            "check", "--provider", "oddspapi",
            "--endpoint", "/v4/fixtures"), 0)
        self.assertEqual(self._run_cli(
            "record", "--provider", "oddspapi", "--endpoint", "/v4/fixtures",
            "--status", "ok"), 0)
        self.assertEqual(self._run_cli(
            "record", "--provider", "bookie",
            "--endpoint", "factsCenter/event",
            "--event-id", "sr:match:111", "--status", "ok"), 0)
        self.assertEqual(self._run_cli("summary"), 0)
        out = os.path.join(self.run_dir, "cost.json")
        self.assertEqual(self._run_cli("cost-json", "--out", out), 0)
        with open(out, encoding="utf-8") as f:
            cost = json.load(f)
        self.assertEqual(cost["oddspapi_calls"], 1)
        self.assertEqual(cost["oddspapi_calls_month_to_date"], 13)
        self.assertEqual(cost["bookie_calls"], 1)

    def test_cli_check_refuses_over_cap(self):
        rc = cc.main(["--run-dir", self.run_dir, "--run-date", "2026-12-02",
                      "--mtd", "250", "--root-ledger",
                      os.path.join(self.tmp, "nope.json"),
                      "check", "--provider", "oddspapi",
                      "--endpoint", "/v4/fixtures"])
        self.assertEqual(rc, 1)

    def test_cli_record_refuses_account(self):
        rc = self._run_cli("record", "--provider", "oddspapi",
                           "--endpoint", "/v4/account", "--status", "ok")
        self.assertEqual(rc, 1)
        # The refusal was written to the call log as evidence.
        with open(os.path.join(self.run_dir,
                               "call_log_2026-12-02.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["records"][0]["status"], "refused")


class TestFreeTextScrub(_Base):
    """Security H1: free-text fields are scrubbed fail-closed."""

    def test_note_with_share_code_rejected(self):
        c = self.counter()
        # Digit-bearing code and all-letters code alike.
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="code minted QV2EF0")
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="code minted KWTDBC")
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="QV2EF0")
        self.assertEqual(len(c.records), 0)

    def test_note_with_credential_fragment_or_long_token_rejected(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="apiKey=SECRETKEY123")
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="x" * 201)
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="A" * 32)
        # The canonical short phrases still pass.
        c.record("bookie", "orders/share", status="ok",
                 note="code minted")
        c.record("bookie", "orders/share", status="ambiguous",
                 note="POST timed out after send; may have minted")

    def test_event_id_fixture_id_kind_validated(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("bookie", "factsCenter/event",
                     event_id="Coventry", status="ok")
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/historical-odds",
                     fixture_id="QV2EF0", status="ok")
        with self.assertRaises(ValueError):
            c.record("bookie", "factsCenter/event",
                     kind="QV2EF0", status="ok")
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:123456", status="ok")
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id1000002371945434", status="ok")

    def test_http_status_and_duration_must_be_ints(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("bookie", "factsCenter/event", status="ok",
                     http_status="200")
        with self.assertRaises(ValueError):
            c.record("bookie", "factsCenter/event", status="ok",
                     duration_ms=1.5)
        c.record("bookie", "factsCenter/event", status="ok",
                 http_status=200, duration_ms=123)


class TestAccountRefusalVariants(_Base):
    """Security H2: /v4/account is refused in every spelling, for
    every provider."""

    VARIANTS = (
        "/v4/account", "/V4/ACCOUNT", "/v4/account/",
        "https://api.oddspapi.io/v4/account", "//v4/account",
        "/v4/account%2f", "v4/account", "/api/v4/account",
        "/v4/account/123",
    )

    def test_variants_refused_on_record(self):
        for variant in self.VARIANTS:
            for provider in ("oddspapi", "bookie"):
                c = self.counter()
                with self.assertRaises(cc.RefusedEndpointError,
                                       msg=f"{provider} {variant}"):
                    c.record(provider, variant, status="ok")
                self.assertEqual(len(c.records), 1)
                self.assertEqual(c.records[0]["status"], "refused")

    def test_variants_refused_on_check(self):
        for variant in self.VARIANTS:
            c = self.counter()
            with self.assertRaises(cc.RefusedEndpointError,
                                   msg=variant):
                c.check_before_quota_call("oddspapi", variant)


class TestRedactor(_Base):
    """Security H3/H4: the redactor strips userinfo, path codes and
    every sensitive param name, however it is spelled."""

    def test_userinfo_and_fragment_stripped(self):
        c = self.counter()
        rec = c.record(
            "oddspapi",
            "https://SECRETKEY123@api.oddspapi.io/v4/fixtures"
            "?from=2026-12-01#apiKey=ALSOSECRET", status="ok")
        self.assertNotIn("SECRETKEY123", rec["endpoint"])
        self.assertNotIn("ALSOSECRET", rec["endpoint"])
        self.assertNotIn("@", rec["endpoint"])
        self.assertNotIn("#", rec["endpoint"])

    def test_share_code_in_path_redacted(self):
        c = self.counter()
        rec = c.record("bookie", "orders/share/QV2EF0", status="ok")
        self.assertNotIn("QV2EF0", rec["endpoint"])
        self.assertEqual(rec["endpoint"], "orders/share/<redacted>")
        rec2 = c.record("bookie", "factsCenter/event/QV2EF0",
                        status="ok")
        self.assertNotIn("QV2EF0", rec2["endpoint"])

    def test_encoded_param_name_and_semicolon_redacted(self):
        c = self.counter()
        rec = c.record("oddspapi",
                       "/v4/fixtures?api%4Bey=SECRETKEY123", status="ok")
        self.assertNotIn("SECRETKEY123", rec["endpoint"])
        self.assertIn("apiKey=<redacted>", rec["endpoint"])
        rec2 = c.record(
            "oddspapi", "/v4/fixtures?apiKey=SECRET;token=OTHER",
            status="ok")
        self.assertNotIn("SECRET", rec2["endpoint"])
        self.assertNotIn("OTHER", rec2["endpoint"])

    def test_second_question_mark_value_redacted(self):
        c = self.counter()
        rec = c.record(
            "oddspapi",
            "/v4/fixtures?from=2026-12-01?apiKey=SECRET&to=2026-12-03",
            status="ok")
        self.assertNotIn("SECRET", rec["endpoint"])

    def test_sensitive_param_names(self):
        c = self.counter()
        for name in ("authorization", "bearer", "secret",
                     "client_secret", "password", "x-api-key",
                     "api_secret", "client_id", "signature"):
            rec = c.record("oddspapi",
                           f"/v4/fixtures?{name}=SECRETVALUE", status="ok")
            self.assertNotIn("SECRETVALUE", rec["endpoint"],
                             msg=name)
            self.assertIn(f"{name}=<redacted>", rec["endpoint"],
                          msg=name)


class TestQuotaCostValidation(_Base):
    """Correctness C1/H1/M1: quota costs can never be understated."""

    def test_odds_api_check_record_loop_accumulates(self):
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           month_to_date=13, baselines={"odds_api": 19990})
        for _ in range(5):
            c.check_before_quota_call("odds_api", "/v3/odds")
            c.record("odds_api", "/v3/odds", status="ok")
        self.assertEqual(c.quota_consumed_this_run("odds_api"), 5)
        self.assertEqual(c.remaining("odds_api"), 5)

    def test_negative_quota_cost_rejected(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/fixtures", quota_cost=-1)
        with self.assertRaises(ValueError):
            c.check_before_quota_call("oddspapi", "/v4/fixtures",
                                      quota_cost=-1)

    def test_oddspapi_cost_floor_enforced(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/fixtures", quota_cost=0)
        with self.assertRaises(ValueError):
            c.check_before_quota_call("oddspapi", "/v4/fixtures",
                                      quota_cost=0)

    def test_negative_or_float_baselines_rejected(self):
        with self.assertRaises(ValueError):
            cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           month_to_date=-1)
        with self.assertRaises(ValueError):
            cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           month_to_date=1.5)
        with self.assertRaises(ValueError):
            cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           baselines={"odds_api": -5})
        with self.assertRaises(ValueError):
            cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           baselines={"odds_api": True})


class TestOverCapPersists(_Base):
    """Correctness H2: an over-cap run's log is evidence — it must
    be written, not destroyed."""

    def test_over_cap_call_log_writes_and_reloads(self):
        c = self.counter(mtd=13)
        for _ in range(238):
            c.record("oddspapi", "/v4/fixtures", status="ok")
        path = c.write_call_log()
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        self.assertTrue(doc["summary"]["over_cap"])
        self.assertEqual(
            doc["summary"]["quota"]["oddspapi"]["projected_month_total"],
            251)
        # The validator must NOT flag the over-cap block.
        self.assertEqual(cc.validate_call_log(doc), [])
        c2 = cc.CallCounter.from_call_log(path, run_dir=self.run_dir,
                                         month_to_date=13)
        self.assertEqual(len(c2.records), 238)


class TestJsonlBaselineStrict(_Base):
    """Correctness H3/L3: a JSONL ledger with no seed, two seeds or
    a malformed line refuses to resolve — never invents a baseline."""

    def _write_jsonl(self, lines):
        jl = os.path.join(self.tmp, "ledger.jsonl")
        with open(jl, "w", encoding="utf-8") as f:
            for line in lines:
                f.write(line + "\n")
        return jl

    def test_history_only_jsonl_has_no_baseline(self):
        jl = self._write_jsonl([
            json.dumps({"kind": "history", "month": "2026-12",
                        "quota_cost": 0})])
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=os.path.join(self.tmp,
                                                        "nope.json"),
                           jsonl_ledger_path=jl)
        self.assertEqual(c.resolve_baseline(), (None, "not_available"))

    def test_two_seeds_refused(self):
        jl = self._write_jsonl([
            json.dumps({"kind": "seed", "month": "2026-12",
                        "quota_calls": 8}),
            json.dumps({"kind": "seed", "month": "2026-12",
                        "quota_calls": 5})])
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=os.path.join(self.tmp,
                                                        "nope.json"),
                           jsonl_ledger_path=jl)
        self.assertEqual(c.resolve_baseline(), (None, "not_available"))

    def test_malformed_line_refused(self):
        jl = self._write_jsonl([
            json.dumps({"kind": "seed", "month": "2026-12",
                        "quota_calls": 13}),
            "{not json"])
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=os.path.join(self.tmp,
                                                        "nope.json"),
                           jsonl_ledger_path=jl)
        self.assertEqual(c.resolve_baseline(), (None, "not_available"))


class TestRecordChecked(_Base):
    """Correctness H4: record() alone does not gate — record_checked()
    is the pattern wrap points use."""

    def test_record_checked_refuses_before_recording(self):
        c = self.counter(mtd=250)
        with self.assertRaises(cc.QuotaExceededError):
            c.record_checked("oddspapi", "/v4/fixtures")
        self.assertEqual(len(c.records), 0)

    def test_record_checked_refuses_history_at_exhaustion(self):
        c = self.counter(mtd=250)
        with self.assertRaises(cc.QuotaExceededError) as ctx:
            c.record_checked("oddspapi", "/v4/historical-odds",
                             fixture_id="id100")
        self.assertEqual(ctx.exception.error.subtype,
                         "oddspapi_history_refused")
        self.assertEqual(len(c.records), 0)

    def test_record_checked_records_account_refusal(self):
        c = self.counter()
        with self.assertRaises(cc.RefusedEndpointError):
            c.record_checked("oddspapi", "/v4/account")
        self.assertEqual(len(c.records), 1)
        self.assertEqual(c.records[0]["status"], "refused")

    def test_ungated_history_after_exhaustion_is_flagged(self):
        c = self.counter(mtd=249)
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id100", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        s = c.summary()
        self.assertTrue(s["over_cap"])
        self.assertEqual(s["history_after_exhaustion"], [1])
        self.assertIn("HISTORY AFTER EXHAUSTION", c.summary_text())


class TestValidatorRecompute(_Base):
    """Correctness M2/M3, security H6, integration M5: the validator
    recomputes the summary and scans free text per field."""

    def _valid_doc(self):
        c = self.counter(mtd=13)
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:111", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        return c.build_call_log()

    def test_tampered_remaining_is_a_problem(self):
        doc = self._valid_doc()
        doc["summary"]["quota"]["oddspapi"]["remaining_after_run"] += 1
        self.assertTrue(cc.validate_call_log(doc))

    def test_tampered_projected_total_calls_failures_are_problems(self):
        doc = self._valid_doc()
        doc["summary"]["quota"]["oddspapi"]["projected_month_total"] += 1
        self.assertTrue(cc.validate_call_log(doc))
        doc = self._valid_doc()
        doc["summary"]["total_calls"] += 1
        self.assertTrue(cc.validate_call_log(doc))
        doc = self._valid_doc()
        doc["summary"]["failures"].append({"seq": 99})
        self.assertTrue(cc.validate_call_log(doc))
        doc = self._valid_doc()
        doc["summary"]["calls_by_provider"]["bookie"]["total"] += 1
        self.assertTrue(cc.validate_call_log(doc))

    def test_unredacted_second_param_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][1]["endpoint"] = (
            "/v4/fixtures?apiKey=<redacted>&token=SECRETLEAK")
        problems = cc.validate_call_log(doc)
        self.assertTrue(any("token" in p for p in problems))

    def test_empty_sensitive_param_value_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][1]["endpoint"] = "/v4/fixtures?apiKey="
        problems = cc.validate_call_log(doc)
        self.assertTrue(any("apiKey" in p for p in problems))

    def test_bool_quota_cost_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][0]["quota_cost"] = True
        self.assertTrue(cc.validate_call_log(doc))

    def test_record_run_date_mismatch_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][0]["run_date"] = "2026-12-03"
        self.assertTrue(cc.validate_call_log(doc))
        doc = self._valid_doc()
        del doc["records"][0]["run_date"]
        self.assertTrue(cc.validate_call_log(doc))

    def test_note_that_is_a_code_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][0]["note"] = "QV2EF0"
        self.assertTrue(cc.validate_call_log(doc))

    def test_account_case_variant_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][1]["endpoint"] = "/v4/ACCOUNT"
        self.assertTrue(cc.validate_call_log(doc))

    def test_unparseable_timestamp_is_a_problem(self):
        doc = self._valid_doc()
        doc["records"][0]["timestamp_utc"] = "not-a-timestamp"
        self.assertTrue(cc.validate_call_log(doc))


class TestPacingMalformed(_Base):
    """Correctness M6: pacing never crashes on a bad timestamp."""

    def test_malformed_timestamp_reported_not_crashed(self):
        c = self.counter()
        rec = c.record("oddspapi", "/v4/historical-odds",
                       fixture_id="id1", status="ok")
        rec["timestamp_utc"] = "not-a-timestamp"
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id2", status="ok")
        warns = c.pacing_warnings()
        self.assertTrue(any(w.get("malformed_timestamp") for w in warns))

    def test_naive_vs_aware_mix_reported_not_crashed(self):
        c = self.counter()
        base = datetime.now(timezone.utc)
        rec1 = c.record("oddspapi", "/v4/historical-odds",
                        fixture_id="id1", status="ok")
        rec1["timestamp_utc"] = base.replace(tzinfo=None).isoformat()
        rec2 = c.record("oddspapi", "/v4/historical-odds",
                        fixture_id="id2", status="ok")
        rec2["timestamp_utc"] = base.isoformat()
        warns = c.pacing_warnings()  # must not raise TypeError
        self.assertTrue(any(w.get("malformed_timestamp") for w in warns))


class TestCostJsonZeros(_Base):
    """Correctness L4 / integration M4: zero calls is 0, not unknown."""

    def test_cost_json_always_emits_bookie_msport(self):
        c = self.counter(mtd=13)
        cost = c.cost_json()
        self.assertEqual(cost["bookie_calls"], 0)
        self.assertEqual(cost["msport_calls"], 0)
        self.assertEqual(cost["oddspapi_calls"], 0)


class TestShimShape(_Base):
    """Integration H1: the staging _LocalError has the same to_dict()
    shape as the real AgentError."""

    def test_local_error_to_dict_matches_agent_error(self):
        from goat_errors import AgentError
        local = cc._LocalError("CONFIG_ERROR", "oddspapi_monthly_cap",
                               "msg", context={}, retryable="no")
        real = AgentError("CONFIG_ERROR", "oddspapi_monthly_cap", "msg",
                          retryable="no")
        self.assertEqual(sorted(local.to_dict().keys()),
                         sorted(real.to_dict().keys()))
        self.assertEqual(local.to_dict()["default_action"],
                         real.to_dict()["default_action"])

    def test_local_error_rejects_bad_retryable(self):
        with self.assertRaises(ValueError):
            cc._LocalError("CONFIG_ERROR", "x", "m", retryable="maybe")


class TestNoneBaselineCostJson(_Base):
    """Integration M1: the None-baseline cost.json is the key
    contract case — the manifest must report not_available."""

    def test_none_baseline_cost_json_feeds_manifest(self):
        import run_manifest
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=os.path.join(self.tmp,
                                                        "nope.json"),
                           jsonl_ledger_path=None)
        cost = c.cost_json()
        self.assertIsNone(cost["oddspapi_calls_month_to_date"])
        self.assertEqual(cost["bookie_calls"], 0)
        block = run_manifest.build_cost_block(cost)
        self.assertEqual(block["oddspapi"]["status"], "not_available")
        self.assertIsNone(run_manifest.check_cost_cap(cost))


class TestOddsApiNoBaseline(_Base):
    """Integration M2: odds_api has no baseline source — it refuses
    quota calls until an explicit baselines entry is passed."""

    def test_odds_api_refuses_without_baseline(self):
        c = self.counter(mtd=13)
        with self.assertRaises(cc.QuotaBaselineUnknownError):
            c.check_before_quota_call("odds_api", "/v3/odds")


class TestBaselineStale(_Base):
    """Correctness M5: a root ledger older than 48 h is flagged stale."""

    def _ledger(self, updated_at):
        path = os.path.join(self.tmp, "cost_ledger.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"month": "2026-12",
                       "oddspapi_calls_month_to_date": 13,
                       "updated_at_utc": updated_at}, f)
        return path

    def test_stale_ledger_flagged(self):
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=self._ledger(
                               "2026-11-29T00:00:00Z"))
        q = c.quota_status("oddspapi")
        self.assertTrue(q["baseline_stale"])
        self.assertEqual(q["baseline_updated_at"],
                         "2026-11-29T00:00:00Z")
        self.assertIn("BASELINE STALE", c.summary_text())

    def test_fresh_ledger_not_stale(self):
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=self._ledger(
                               "2026-12-01T21:34:00Z"))
        q = c.quota_status("oddspapi")
        self.assertFalse(q["baseline_stale"])

    def test_no_updated_at_means_unknown_not_stale(self):
        path = os.path.join(self.tmp, "cost_ledger.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"month": "2026-12",
                       "oddspapi_calls_month_to_date": 13}, f)
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=path)
        self.assertIsNone(c.quota_status("oddspapi")["baseline_stale"])


class TestCLIExtra(_Base):
    """Security H5, correctness M4/L5, integration M6: CLI output
    hygiene and exit codes."""

    def _run_cli(self, *argv):
        return cc.main(["--run-dir", self.run_dir, "--run-date",
                        "2026-12-02", "--mtd", "13",
                        "--root-ledger",
                        os.path.join(self.tmp, "nope.json")] + list(argv))

    def test_cli_check_prints_redacted_endpoint(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self._run_cli(
                "check", "--provider", "oddspapi",
                "--endpoint", "/v4/fixtures?apiKey=SECRETKEY123")
        self.assertEqual(rc, 0)
        self.assertNotIn("SECRETKEY123", buf.getvalue())
        self.assertIn("<redacted>", buf.getvalue())

    def test_cli_check_on_unmetered_says_unmetered(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self._run_cli(
                "check", "--provider", "bookie",
                "--endpoint", "factsCenter/event")
        self.assertEqual(rc, 0)
        self.assertIn("unmetered", buf.getvalue())
        self.assertNotIn("remaining: None", buf.getvalue())

    def test_cli_bad_run_date_exits_2_not_traceback(self):
        rc = cc.main(["--run-dir", self.run_dir, "--run-date",
                      "not-a-date", "summary"])
        self.assertEqual(rc, 2)

    def test_cli_cost_json_out_is_complete(self):
        out = os.path.join(self.run_dir, "cost.json")
        self.assertEqual(self._run_cli("cost-json", "--out", out), 0)
        with open(out, encoding="utf-8") as f:
            cost = json.load(f)
        self.assertEqual(cost["oddspapi_calls_month_to_date"], 13)
        # No half-written temp files left behind.
        leftovers = [n for n in os.listdir(self.run_dir)
                     if n.startswith(".cost-json-")]
        self.assertEqual(leftovers, [])


class TestCorrectnessRereview(_Base):
    """Regression tests for the correctness re-review's NEW findings
    (1 Dec 2026 ~23:55 WAT)."""

    def test_odds_api_explicit_zero_cost_rejected(self):
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           month_to_date=13, baselines={"odds_api": 19990})
        with self.assertRaises(ValueError):
            c.record("odds_api", "/v3/odds", quota_cost=0)
        with self.assertRaises(ValueError):
            c.check_before_quota_call("odds_api", "/v3/odds",
                                      quota_cost=0)
        # And the bypass it closed: 5 explicit-zero calls must not
        # leave the cap untouched.
        c2 = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                            month_to_date=13, baselines={"odds_api": 19990})
        for _ in range(5):
            c2.check_before_quota_call("odds_api", "/v3/odds")
            c2.record("odds_api", "/v3/odds", status="ok")
        self.assertEqual(c2.quota_consumed_this_run("odds_api"), 5)
        self.assertEqual(c2.remaining("odds_api"), 5)

    def test_record_non_numeric_quota_cost_raises_value_error(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/fixtures", quota_cost="2")

    def test_validator_returns_problems_not_keyerror(self):
        import copy
        c = self.counter(mtd=13)
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:111", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id100", status="ok")
        for key in ("quota_cost", "provider", "timestamp_utc", "seq",
                    "kind", "endpoint"):
            doc = copy.deepcopy(c.build_call_log())
            del doc["records"][0][key]
            problems = cc.validate_call_log(doc)  # must not raise
            self.assertTrue(problems, msg=key)

    def test_validator_flags_deleted_quota_block(self):
        c = self.counter(mtd=13)
        c.record("oddspapi", "/v4/fixtures", status="ok")
        doc = c.build_call_log()
        del doc["summary"]["quota"]["oddspapi"]
        self.assertTrue(cc.validate_call_log(doc))
        doc = c.build_call_log()
        doc["summary"]["quota"] = {}
        self.assertTrue(cc.validate_call_log(doc))

    def test_validator_flags_tampered_monthly_cap(self):
        c = self.counter(mtd=13)
        c.record("oddspapi", "/v4/fixtures", status="ok")
        doc = c.build_call_log()
        doc["summary"]["quota"]["oddspapi"]["monthly_cap"] = 999
        self.assertTrue(cc.validate_call_log(doc))
        doc = c.build_call_log()
        doc["summary"]["quota"]["oddspapi"]["unit"] = "credits"
        self.assertTrue(cc.validate_call_log(doc))

    def test_oddspapi_kind_override_rejected(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/historical-odds", kind="live",
                     fixture_id="id100", status="ok")
        # A matching kind is accepted (same value).
        rec = c.record("oddspapi", "/v4/historical-odds", kind="history",
                       fixture_id="id100", status="ok")
        self.assertEqual(rec["kind"], "history")

    def test_validator_flags_kind_mismatch(self):
        c = self.counter(mtd=13)
        c.record("oddspapi", "/v4/fixtures", status="ok")
        doc = c.build_call_log()
        doc["records"][0]["kind"] = "history"
        self.assertTrue(cc.validate_call_log(doc))

    def test_impossible_run_date_rejected(self):
        with self.assertRaises(ValueError):
            cc.CallCounter("2026-13-45", run_dir=self.run_dir)
        with self.assertRaises(ValueError):
            cc.CallCounter("2026-02-30", run_dir=self.run_dir)

    def test_staleness_uses_wat_midnight(self):
        # updated_at 2026-11-30T23:30Z is 48.5 h before midnight UTC
        # on 2 Dec but only 47.5 h before midnight WAT (1 Dec 23:00Z)
        # — with WAT it is NOT stale, with UTC it would be.
        path = os.path.join(self.tmp, "cost_ledger.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"month": "2026-12",
                       "oddspapi_calls_month_to_date": 13,
                       "updated_at_utc": "2026-11-30T23:30:00Z"}, f)
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=path)
        self.assertFalse(c.quota_status("oddspapi")["baseline_stale"])

    def test_validator_flags_tampered_baseline_stale(self):
        path = os.path.join(self.tmp, "cost_ledger.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"month": "2026-12",
                       "oddspapi_calls_month_to_date": 13,
                       "updated_at_utc": "2026-11-29T00:00:00Z"}, f)
        c = cc.CallCounter("2026-12-02", run_dir=self.run_dir,
                           root_ledger_path=path)
        c.record("oddspapi", "/v4/fixtures", status="ok")
        doc = c.build_call_log()
        self.assertTrue(
            doc["summary"]["quota"]["oddspapi"]["baseline_stale"])
        doc["summary"]["quota"]["oddspapi"]["baseline_stale"] = False
        self.assertTrue(cc.validate_call_log(doc))


class TestSecurityRereview(_Base):
    """Regression tests for the security re-review's NEW findings
    F1–F9 (1 Dec 2026 ~00:00 WAT)."""

    def test_share_code_substring_in_note_rejected(self):
        c = self.counter()
        for note in ("see_QV2EF0", "xQV2EF0y", "code QV2EF0 here"):
            with self.assertRaises(ValueError, msg=note):
                c.record("bookie", "orders/share", status="ok",
                         note=note)
        # Legitimate phrases still pass.
        c.record("bookie", "orders/share", status="ok",
                 note="code minted")
        c.record("bookie", "orders/share", status="ok",
                 note="authentication failed")

    def test_share_code_substring_in_query_value_redacted(self):
        c = self.counter()
        rec = c.record("oddspapi", "/v4/fixtures?debug=xQV2EF0y",
                       status="ok")
        self.assertNotIn("QV2EF0", rec["endpoint"])
        self.assertIn("debug=<redacted>", rec["endpoint"])

    def test_fixture_id_and_kind_shape_enforced(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/historical-odds",
                     fixture_id="A" * 40, status="ok")
        with self.assertRaises(ValueError):
            c.record("oddspapi", "/v4/historical-odds",
                     fixture_id="sk_live_AAAAAAAAAAAAAAAAAAAA",
                     status="ok")
        with self.assertRaises(ValueError):
            c.record("bookie", "factsCenter/event",
                     kind="A" * 32, status="ok")
        with self.assertRaises(ValueError):
            c.record("bookie", "factsCenter/event",
                     kind="E2", status="ok")
        c.record("oddspapi", "/v4/historical-odds",
                 fixture_id="id100", status="ok")
        c.record("bookie", "factsCenter/event",
                 kind="live", status="ok")

    def test_credential_fragments_with_colon_or_space_rejected(self):
        c = self.counter()
        for note in ("apiKey: hunter2", "apiKey hunter2",
                     "token is hunter2", "password=hunter2"):
            with self.assertRaises(ValueError, msg=note):
                c.record("bookie", "orders/share", status="ok",
                         note=note)

    def test_dotted_long_token_in_note_rejected(self):
        c = self.counter()
        with self.assertRaises(ValueError):
            c.record("bookie", "orders/share", status="ok",
                     note="A" * 20 + "." + "B" * 20)

    def test_dot_segment_account_variants_refused(self):
        variants = ("/v4/./account", "/v4/account ",
                    "/v4/../v4/account", "/v4/account;foo",
                    "/v4\\account", "/v4%5caccount")
        for variant in variants:
            for provider in ("oddspapi", "bookie"):
                c = self.counter()
                with self.assertRaises(cc.RefusedEndpointError,
                                       msg=f"{provider} {variant}"):
                    c.record(provider, variant, status="ok")
                with self.assertRaises(cc.RefusedEndpointError,
                                       msg=f"check {variant}"):
                    c.check_before_quota_call("oddspapi", variant)

    def test_innocent_param_values_and_long_segments_redacted(self):
        c = self.counter()
        rec = c.record("oddspapi", "/v4/fixtures?from=SECRETKEY123",
                       status="ok")
        self.assertNotIn("SECRETKEY123", rec["endpoint"])
        rec = c.record("oddspapi",
                       "/v4/fixtures?debug=" + "A" * 40, status="ok")
        self.assertNotIn("A" * 40, rec["endpoint"])
        rec = c.record("bookie",
                       "factsCenter/event/SECRETKEY123", status="ok")
        self.assertNotIn("SECRETKEY123", rec["endpoint"])
        rec = c.record("bookie",
                       "factsCenter/event/" + "A" * 40, status="ok")
        self.assertNotIn("A" * 40, rec["endpoint"])

    def test_encoded_slash_share_code_redacted(self):
        c = self.counter()
        rec = c.record("bookie", "orders%2Fshare%2FQV2EF0",
                       status="ok")
        self.assertNotIn("QV2EF0", rec["endpoint"])
        self.assertEqual(rec["endpoint"], "orders/share/<redacted>")

    def test_extra_sensitive_param_names_redacted(self):
        c = self.counter()
        for name in ("passwd", "pwd", "pass", "session", "sessionid",
                     "cookie"):
            rec = c.record("oddspapi",
                           f"/v4/fixtures?{name}=SECRETVALUE",
                           status="ok")
            self.assertNotIn("SECRETVALUE", rec["endpoint"], msg=name)
            self.assertIn(f"{name}=<redacted>", rec["endpoint"],
                          msg=name)

    def test_check_floor_error_does_not_echo_secret(self):
        c = self.counter()
        with self.assertRaises(ValueError) as ctx:
            c.check_before_quota_call(
                "oddspapi", "/v4/fixtures?apiKey=SECRETKEY123",
                quota_cost=0)
        self.assertNotIn("SECRETKEY123", str(ctx.exception))
        self.assertIn("<redacted>", str(ctx.exception))

    def test_cli_record_error_does_not_echo_code_to_stderr(self):
        import io
        from contextlib import redirect_stderr
        for field, value in (("--event-id", "QV2EF0"),
                             ("--fixture-id", "QV2EF0")):
            buf = io.StringIO()
            with redirect_stderr(buf):
                rc = cc.main(["--run-dir", self.run_dir, "--run-date",
                              "2026-12-02", "--mtd", "13",
                              "--root-ledger",
                              os.path.join(self.tmp, "nope.json"),
                              "record", "--provider", "bookie",
                              "--endpoint", "factsCenter/event",
                              field, value, "--status", "ok"])
            self.assertEqual(rc, 2, msg=field)
            self.assertNotIn("QV2EF0", buf.getvalue(), msg=field)

    def test_validator_flags_userinfo_fragment_and_bad_types(self):
        c = self.counter(mtd=13)
        c.record("bookie", "factsCenter/event",
                 event_id="sr:match:111", status="ok")
        c.record("oddspapi", "/v4/fixtures", status="ok")

        def problems_for(mutator):
            import copy
            doc = copy.deepcopy(c.build_call_log())
            mutator(doc)
            return cc.validate_call_log(doc)

        self.assertTrue(problems_for(lambda d: d["records"][0].update(
            endpoint="https://AK" "IAIOSFODNN7EXAMPLE@api.oddspapi.io"
                     "/v4/fixtures")))
        self.assertTrue(problems_for(lambda d: d["records"][0].update(
            endpoint="/v4/fixtures#apiKey=AK" "IAIOSFODNN7EXAMPLE")))
        self.assertTrue(problems_for(
            lambda d: d["records"][0].update(http_status="QV2EF0")))
        self.assertTrue(problems_for(
            lambda d: d["records"][0].update(duration_ms="QV2EF0")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
