#!/usr/bin/env python3
"""OddsPapi quota freeze flag tests (1 January 2027).

Peter January decision: no quota calls until after board proof and a
lawful sharp producer exists, preserve the full 250, closing line
value labelled SportyBet-close only until then. Every test here uses
a temporary budget file and a fake counter. No network, no key, no
quota spent.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import call_counter as cc
import sharp_record as sr

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def budget(**freeze_kw):
    freeze = {
        "provider": "oddspapi",
        "month": "2027-01",
        "frozen": True,
        "reason": "Peter January decision 1 January 2027: no quota "
                  "calls until after board proof and a lawful sharp "
                  "producer exists, preserve the full 250.",
        "release_conditions": {
            "board_proof": {"evidence_pointer": ""},
            "lawful_sharp_producer": {"evidence_pointer": ""},
        },
        "governing_daily_allowance": None,
        "released_by": "",
        "released_at": "",
    }
    freeze.update(freeze_kw)
    return {"provider": "oddspapi", "month": "2027-01",
            "monthly_quota": 250, "discovery_budget": 50,
            "closing_reserve": 200, "quota_freeze": freeze,
            "rules": ["Until a sharp close returns, CLV is labelled "
                      "SportyBet-close only."]}


def released_budget(**freeze_kw):
    doc = budget(frozen=False,
                 release_conditions={
                     "board_proof": {"evidence_pointer": "board-proof:x"},
                     "lawful_sharp_producer": {
                         "evidence_pointer": "producer:y"}},
                 governing_daily_allowance=6,
                 released_by="coordinator",
                 released_at="2027-01-01T09:00:00+01:00")
    doc["quota_freeze"].update(freeze_kw)
    return doc


class FreezeCase(unittest.TestCase):
    def counter(self, doc, run_date="2027-01-01", month_to_date=0):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(doc, fh)
        self.addCleanup(os.unlink, path)
        # Tests substitute the module constant. The production
        # constructor takes no budget path, so no caller can point
        # the guard at a fake released budget.
        old = cc.DEFAULT_QUOTA_BUDGET_PATH
        cc.DEFAULT_QUOTA_BUDGET_PATH = path
        self.addCleanup(setattr, cc, "DEFAULT_QUOTA_BUDGET_PATH", old)
        return cc.CallCounter(run_date, month_to_date=month_to_date)

    def refusal_name(self, counter, endpoint, **kw):
        with self.assertRaises(cc.QuotaFrozenError) as ctx:
            counter.check_before_quota_call("oddspapi", endpoint, **kw)
        return ctx.exception.error.subtype, str(ctx.exception)


class TestFrozenRefuses(FreezeCase):
    def test_frozen_refuses_discovery_live_unknown_history(self):
        for endpoint in ("/v4/fixtures", "/v4/odds", "/v4/whatever",
                         "/v4/historical-odds", "/v4/bookmakers"):
            counter = self.counter(budget())
            name, message = self.refusal_name(counter, endpoint)
            self.assertEqual(name, "oddspapi_quota_frozen", endpoint)
            self.assertIn("Peter January decision", message)
            self.assertEqual(counter.records, [])
            self.assertEqual(counter.quota_consumed_this_run(), 0)

    def test_account_refused_frozen_and_released(self):
        for doc in (budget(), released_budget()):
            counter = self.counter(doc)
            with self.assertRaises(cc.RefusedEndpointError):
                counter.check_before_quota_call("oddspapi", "/v4/account")

    def test_missing_freeze_record_refuses(self):
        doc = budget()
        del doc["quota_freeze"]
        name, _ = self.refusal_name(self.counter(doc), "/v4/fixtures")
        self.assertEqual(name, "oddspapi_quota_freeze_record_missing")

    def test_malformed_frozen_value_refuses(self):
        for bad in ("true", 1, 0, None, [], {}):
            name, _ = self.refusal_name(
                self.counter(budget(frozen=bad)), "/v4/fixtures")
            self.assertEqual(name, "oddspapi_quota_freeze_malformed", bad)
        doc = budget()
        del doc["quota_freeze"]["frozen"]
        name, _ = self.refusal_name(self.counter(doc), "/v4/fixtures")
        self.assertEqual(name, "oddspapi_quota_freeze_malformed")

    def test_month_mismatch_refuses(self):
        name, _ = self.refusal_name(
            self.counter(budget(month="2026-12")), "/v4/fixtures")
        self.assertEqual(name, "oddspapi_quota_freeze_month_mismatch")

    def test_february_not_inferred_from_january(self):
        # January budget file, February run: position unrecorded.
        counter = self.counter(budget(), run_date="2027-02-01")
        name, _ = self.refusal_name(counter, "/v4/fixtures")
        self.assertEqual(name, "oddspapi_quota_freeze_month_unrecorded")
        # February budget file with no freeze record refuses too,
        # judged in February. Judged in January the future run
        # refuses as unrecorded first.
        doc = budget()
        doc["month"] = "2027-02"
        del doc["quota_freeze"]
        allowed, name, _ = cc.validate_quota_freeze(
            doc, "2027-02", current_month="2027-02")
        self.assertFalse(allowed)
        self.assertEqual(name, "oddspapi_quota_freeze_record_missing")
        counter = self.counter(doc, run_date="2027-02-01")
        name, _ = self.refusal_name(counter, "/v4/fixtures")
        self.assertEqual(name, "oddspapi_quota_freeze_month_unrecorded")

    def test_backdated_run_inside_frozen_month_refuses(self):
        # A December-dated run executed in January spends January
        # quota, so the real current month is judged too.
        allowed, name, _ = cc.validate_quota_freeze(
            budget(), "2026-12", current_month="2027-01")
        self.assertFalse(allowed)
        self.assertEqual(name, "oddspapi_quota_frozen")
        # A future budget month never infers the current position:
        # December judged in December against a January budget file
        # refuses as unrecorded rather than allowing.
        allowed, name, _ = cc.validate_quota_freeze(
            budget(), "2026-12", current_month="2026-12")
        self.assertFalse(allowed)
        self.assertEqual(name, "oddspapi_quota_freeze_month_unrecorded")
        counter = self.counter(budget(), run_date="2026-12-01")
        with self.assertRaises(cc.QuotaFrozenError):
            counter.check_before_quota_call("oddspapi", "/v4/fixtures")


class TestReleaseGates(FreezeCase):
    def test_release_evidence_pointer_empty_refuses(self):
        for key in ("board_proof", "lawful_sharp_producer"):
            doc = released_budget()
            doc["quota_freeze"]["release_conditions"][key][
                "evidence_pointer"] = ""
            name, _ = self.refusal_name(self.counter(doc), "/v4/fixtures")
            self.assertEqual(
                name, "oddspapi_quota_release_evidence_missing", key)

    def test_release_without_allowance_refuses(self):
        for bad in (None, 0, -1, "6", True, 6.5):
            doc = released_budget(governing_daily_allowance=bad)
            name, _ = self.refusal_name(self.counter(doc), "/v4/fixtures")
            self.assertEqual(
                name, "oddspapi_quota_release_allowance_missing", bad)

    def test_release_without_releaser_or_time_refuses(self):
        for kw in ({"released_by": ""}, {"released_at": ""},
                   {"released_at": "soon"}):
            doc = released_budget(**kw)
            name, _ = self.refusal_name(self.counter(doc), "/v4/fixtures")
            self.assertEqual(
                name, "oddspapi_quota_release_actor_missing", kw)

    def test_complete_release_passes_then_baseline_and_cap_apply(self):
        counter = self.counter(released_budget())
        self.assertEqual(
            counter.check_before_quota_call("oddspapi", "/v4/fixtures"),
            249)
        # Baseline unknown still refuses after the freeze check passes.
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(released_budget(), fh)
        self.addCleanup(os.unlink, path)
        old = cc.DEFAULT_QUOTA_BUDGET_PATH
        cc.DEFAULT_QUOTA_BUDGET_PATH = path
        self.addCleanup(setattr, cc, "DEFAULT_QUOTA_BUDGET_PATH", old)
        counter = cc.CallCounter(
            "2027-01-01",
            root_ledger_path="/nonexistent/cost_ledger.json")
        with self.assertRaises(cc.QuotaBaselineUnknownError):
            counter.check_before_quota_call("oddspapi", "/v4/fixtures")
        # Monthly cap still refuses after the freeze check passes.
        counter = self.counter(released_budget(), month_to_date=250)
        with self.assertRaises(cc.QuotaExceededError):
            counter.check_before_quota_call("oddspapi", "/v4/fixtures")


class TestUnknownSpend(FreezeCase):
    def test_unknown_spend_stays_charged(self):
        counter = self.counter(released_budget())
        counter.record("oddspapi", "/v4/odds", status="timeout",
                       event_id="sr:match:1")
        counter.record("oddspapi", "/v4/odds", status="ambiguous",
                       event_id="sr:match:2")
        self.assertEqual(counter.unknown_spend_this_run(), 2)
        self.assertEqual(counter.quota_consumed_this_run(), 2)
        self.assertEqual(counter.remaining(), 248)

    def test_replacement_without_acceptance_refuses(self):
        counter = self.counter(released_budget())
        counter.record("oddspapi", "/v4/odds", status="timeout",
                       event_id="sr:match:1")
        with self.assertRaises(cc.UnknownSpendReplacementError) as ctx:
            counter.check_before_quota_call(
                "oddspapi", "/v4/odds", event_id="sr:match:1")
        self.assertEqual(ctx.exception.error.subtype,
                         "oddspapi_quota_unknown_spend_replacement")
        # A different fixture is not a replacement and passes.
        self.assertEqual(counter.check_before_quota_call(
            "oddspapi", "/v4/odds", event_id="sr:match:9"), 248)
        # Written acceptance recorded before the call lets it proceed,
        # and the unknown charge still stands.
        self.assertEqual(counter.check_before_quota_call(
            "oddspapi", "/v4/odds", event_id="sr:match:1",
            double_spend_acceptance="coordinator accepted double spend "
                                    "for sr:match:1 on 2027-01-01"), 248)
        self.assertEqual(counter.unknown_spend_this_run(), 1)
        self.assertEqual(len(counter.double_spend_acceptances), 1)
        log = counter.build_call_log()
        self.assertEqual(len(log["double_spend_acceptances"]), 1)

    def test_replacement_without_identity_refuses(self):
        counter = self.counter(released_budget())
        counter.record("oddspapi", "/v4/fixtures", status="timeout")
        with self.assertRaises(cc.UnknownSpendReplacementError):
            counter.check_before_quota_call("oddspapi", "/v4/fixtures")

    def test_daily_allowance_governs_after_release(self):
        counter = self.counter(
            released_budget(governing_daily_allowance=2))
        counter.record("oddspapi", "/v4/odds", status="ok",
                       event_id="sr:match:1")
        counter.record("oddspapi", "/v4/odds", status="ok",
                       event_id="sr:match:2")
        name, _ = self.refusal_name(counter, "/v4/odds",
                                    event_id="sr:match:3")
        self.assertEqual(
            name, "oddspapi_quota_daily_allowance_exceeded")

    def test_daily_allowance_judges_real_day_not_run_date(self):
        # Rotating the claimed run date must not reset the allowance:
        # spend recorded today in Nigerian time counts today whatever
        # run date the counter claims, and a fresh counter under
        # another run date in the same run folder sees it.
        with tempfile.TemporaryDirectory() as run_dir:
            first = self.counter(
                released_budget(governing_daily_allowance=2))
            first.run_dir = run_dir
            first.record("oddspapi", "/v4/odds", status="ok",
                         event_id="sr:match:1")
            first.record("oddspapi", "/v4/odds", status="ok",
                         event_id="sr:match:2")
            first.write_call_log(run_dir)
            for run_date in ("2026-12-31", "2027-01-02"):
                rotated = self.counter(
                    released_budget(governing_daily_allowance=2),
                    run_date=run_date)
                rotated.run_dir = run_dir
                name, _ = self.refusal_name(
                    rotated, "/v4/odds", event_id="sr:match:3")
                self.assertEqual(
                    name, "oddspapi_quota_daily_allowance_exceeded",
                    run_date)

    def test_unreadable_prior_log_refuses_before_spend(self):
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(
                    run_dir, "call_log_2027-01-01.json"), "w") as fh:
                fh.write("{corrupt")
            counter = self.counter(released_budget())
            counter.run_dir = run_dir
            name, _ = self.refusal_name(counter, "/v4/fixtures")
            self.assertEqual(
                name, "oddspapi_quota_prior_log_unreadable")

    def test_unknown_spend_survives_run_date_rotation(self):
        with tempfile.TemporaryDirectory() as run_dir:
            first = self.counter(released_budget())
            first.run_dir = run_dir
            first.record("oddspapi", "/v4/odds", status="timeout",
                         event_id="sr:match:1")
            first.write_call_log(run_dir)
            rotated = self.counter(released_budget(),
                                   run_date="2027-01-02")
            rotated.run_dir = run_dir
            with self.assertRaises(
                    cc.UnknownSpendReplacementError):
                rotated.check_before_quota_call(
                    "oddspapi", "/v4/odds", event_id="sr:match:1")

    def test_partial_identity_cannot_disprove_replacement(self):
        counter = self.counter(released_budget())
        counter.record("oddspapi", "/v4/odds", status="timeout",
                       fixture_id="id123")
        with self.assertRaises(cc.UnknownSpendReplacementError):
            counter.check_before_quota_call(
                "oddspapi", "/v4/odds", event_id="sr:match:1")

    def test_future_run_month_refuses_as_unrecorded(self):
        doc = released_budget()
        doc["month"] = "2027-02"
        doc["quota_freeze"]["month"] = "2027-02"
        allowed, name, _ = cc.validate_quota_freeze(
            doc, "2027-02", current_month="2027-01")
        self.assertFalse(allowed)
        self.assertEqual(name, "oddspapi_quota_freeze_month_unrecorded")

    def test_semantically_invalid_prior_log_refuses(self):
        with tempfile.TemporaryDirectory() as run_dir:
            doc = {"records": [{
                "provider": "oddspapi", "endpoint": "/v4/odds",
                "status": "timeout", "run_date": "2020-01-01",
                "timestamp_wat": "garbage", "timestamp_utc": "garbage",
                "event_id": "sr:match:1", "fixture_id": None}]}
            with open(os.path.join(
                    run_dir, "call_log_2027-01-01.json"), "w") as fh:
                json.dump(doc, fh)
            counter = self.counter(released_budget())
            counter.run_dir = run_dir
            name, _ = self.refusal_name(
                counter, "/v4/odds", event_id="sr:match:1")
            self.assertEqual(
                name, "oddspapi_quota_prior_log_unreadable")

    def test_prior_timeout_without_endpoint_refuses(self):
        with tempfile.TemporaryDirectory() as run_dir:
            doc = {"records": [{
                "provider": "oddspapi", "endpoint": "",
                "status": "timeout", "run_date": "2027-01-01",
                "timestamp_wat": "2027-01-01T10:00:00+01:00",
                "timestamp_utc": "2027-01-01T09:00:00+00:00",
                "quota_cost": 0, "event_id": "sr:match:1",
                "fixture_id": None}]}
            with open(os.path.join(
                    run_dir, "call_log_2027-01-01.json"), "w") as fh:
                json.dump(doc, fh)
            counter = self.counter(released_budget())
            counter.run_dir = run_dir
            name, _ = self.refusal_name(
                counter, "/v4/odds", event_id="sr:match:1")
            self.assertEqual(
                name, "oddspapi_quota_prior_log_unreadable")

    def test_prior_account_timeout_refuses_as_unreadable(self):
        with tempfile.TemporaryDirectory() as run_dir:
            doc = {"records": [{
                "provider": "oddspapi", "endpoint": "/v4/account",
                "status": "timeout", "run_date": "2027-01-01",
                "timestamp_wat": "2027-01-01T10:00:00+01:00",
                "timestamp_utc": "2027-01-01T09:00:00+00:00",
                "quota_cost": 1, "event_id": None,
                "fixture_id": None}]}
            with open(os.path.join(
                    run_dir, "call_log_2027-01-01.json"), "w") as fh:
                json.dump(doc, fh)
            counter = self.counter(released_budget())
            counter.run_dir = run_dir
            name, _ = self.refusal_name(counter, "/v4/odds")
            self.assertEqual(
                name, "oddspapi_quota_prior_log_unreadable")
            self.assertEqual(counter.records, [])

    def test_acceptance_survives_second_writer_merge(self):
        with tempfile.TemporaryDirectory() as run_dir:
            first = self.counter(released_budget())
            first.run_dir = run_dir
            first.record("oddspapi", "/v4/odds", status="timeout",
                         event_id="sr:match:1")
            first.check_before_quota_call(
                "oddspapi", "/v4/odds", event_id="sr:match:1",
                double_spend_acceptance="coordinator accepted")
            path = first.write_call_log(run_dir)
            with open(path) as fh:
                self.assertEqual(
                    len(json.load(fh)["double_spend_acceptances"]), 1)
            second = self.counter(released_budget())
            second.run_dir = run_dir
            second.record("oddspapi", "/v4/odds", status="ok",
                          event_id="sr:match:2")
            second.write_call_log(run_dir)
            with open(path) as fh:
                doc = json.load(fh)
            self.assertEqual(len(doc["double_spend_acceptances"]), 1)
            loaded = cc.CallCounter.from_call_log(path, run_dir=run_dir)
            self.assertEqual(len(loaded.double_spend_acceptances), 1)


class TestRealBudgetFile(unittest.TestCase):
    def test_real_budget_lands_frozen_with_label(self):
        with open(os.path.join(FILES, "oddspapi_quota_budget.json")) as fh:
            doc = json.load(fh)
        self.assertEqual(doc["month"], "2027-01")
        self.assertEqual(doc["monthly_quota"], 250)
        freeze = doc["quota_freeze"]
        self.assertIs(freeze["frozen"], True)
        self.assertEqual(freeze["month"], "2027-01")
        self.assertIn("Peter", freeze["reason"])
        for entry in freeze["release_conditions"].values():
            self.assertEqual(entry["evidence_pointer"], "")
        self.assertIsNone(freeze["governing_daily_allowance"])
        self.assertEqual(freeze["released_by"], "")
        self.assertEqual(freeze["released_at"], "")
        self.assertTrue(any("SportyBet-close only" in rule
                            for rule in doc["rules"]))
        for surface in ("morning_scoring.py", "build_scorecard.py"):
            with open(os.path.join(FILES, surface)) as fh:
                self.assertIn("SportyBet-close only", fh.read(), surface)


KO = "2027-01-01T20:00:00+01:00"
CAP = "2027-01-01T19:45:00+01:00"


def sharp_record(**kw):
    doc = {"event_id": "sr:match:1", "provider": "oddspapi",
           "bookmaker": "pinnacle", "captured_at": CAP, "kickoff": KO,
           "market": "1X2", "specifier": "", "active": True,
           "outcomes": {"Home": 1.45, "Draw": 4.20, "Away": 6.50},
           "target_outcome": "Home"}
    doc.update(kw)
    return doc


def sharp_leg(**kw):
    doc = {"event_id": "sr:match:1", "market": "1X2", "specifier": "",
           "outcome": "Home", "kickoff_iso": KO}
    doc.update(kw)
    return doc


class TestSelfDeclaredPartitionRetired(unittest.TestCase):
    def test_unknown_market_declaration_never_admits(self):
        leg = sharp_leg(market="Match Winner")
        base = sharp_record(market="Match Winner",
                            outcomes={"Home": 1.45, "Away": 2.80})
        for declared in (None, ["Home", "Away"], ["Away", "Home"],
                         ["Home", "Other"], "Home,Away", ["Home"]):
            rec = copy.deepcopy(base)
            if declared is not None:
                rec["declared_partition"] = declared
            ok, reason, _ = sr.validate_sharp_record(rec, leg)
            self.assertFalse(ok, declared)
            self.assertEqual(reason, "SHARP_PARTITION_UNPROVEN", declared)

    def test_known_market_declaration_is_evidence_only(self):
        ok, reason, _ = sr.validate_sharp_record(sharp_record(), sharp_leg())
        self.assertTrue(ok, reason)
        ok, reason, _ = sr.validate_sharp_record(
            sharp_record(declared_partition=["Home", "Draw", "Away"]),
            sharp_leg())
        self.assertTrue(ok, reason)
        for bad in ("Home,Draw,Away", ["Home"], ["Home", "home"],
                    ["Home", "Draw", ""]):
            ok, reason, _ = sr.validate_sharp_record(
                sharp_record(declared_partition=bad), sharp_leg())
            self.assertFalse(ok, bad)
            self.assertEqual(
                reason, "SHARP_DECLARED_PARTITION_MALFORMED", bad)
        ok, reason, _ = sr.validate_sharp_record(
            sharp_record(declared_partition=["Home", "Away"]), sharp_leg())
        self.assertFalse(ok)
        self.assertEqual(reason, "SHARP_DECLARED_PARTITION_MISMATCH")


if __name__ == "__main__":
    unittest.main()
