#!/usr/bin/env python3
"""Lane 6075b: historical scoring once-guard.

Issue 7 state behind this guard: the calibration tracker holds 21
scored days, the last is 23 Dec 2026, and 24 Dec 2026 is unscored.
Scoring that day late would move the tracker from 21 to 22 days, so it
needs Peter's named authority, a second results source, the scored
bundle validator shape (PR 1133, bb430904), and a once-guard so a
second run changes nothing. These tests prove the guard only. No test
runs an actual historical scoring pass.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import historical_scoring_guard as guard  # noqa: E402

TODAY = "2026-12-29"
HISTORICAL = "2026-12-24"
TRACKER_21 = [{"date": "2026-12-%02d" % day} for day in range(3, 24)]
RESULTS_OK = {
    "second_source": "betexplorer",
    "second_source_delta": {"confirmed": 40, "filled": 2, "disputed": 0},
    "missing": [],
}
AUTHORITY = guard.AUTHORITY_REF


def valid_bundle_bytes(scored_days=22, latest=HISTORICAL):
    """A minimal bundle in the PR 1133 validator shape, signed with the
    validator's own digest helpers so the shape check is the real one."""
    # Same explicit-path loader the guard uses, so the test runs in
    # the repo layout and in a flat live or run folder layout alike.
    sr = guard.load_scored_record()
    bundle = {
        "schema_version": 1,
        "generated_at_wat": "2026-12-29T08:00:00+01:00",
        "timezone": "Africa/Lagos",
        "latest_scored_date": latest,
        "edition": {"date": latest,
                    "summary": {"n": 1, "n_graded": 1, "n_win": 1,
                                "n_loss": 0, "n_push": 0, "n_half": 0},
                    "hits": [{"fixture": "Synthetic Fixture",
                              "league": "Synthetic League",
                              "market": "Over 1.5 goals",
                              "outcome": "Over",
                              "odds_decimal": "1.500000",
                              "result": "win"}]},
        "calibration": {
            "scored_days": scored_days, "target_days": 30,
            "decisive_picks": 10, "wins": 6, "losses": 4,
            "headline_picks": 12, "claimed_confidence_n": 0,
            "claimed_confidence_denominator": 0,
            "claimed_confidence_pct": None, "hit_rate_pct": None,
            "hit_rate_ci": None, "per_bin_min_resolved": 0,
            "clv_n": 0, "clv_denominator": 12, "mean_clv_pct": None,
            "claim": ("Confidence is interim judgement. No proven "
                      "edge is claimed from this snapshot.")},
        "denominators": {
            key: {"plain_definition": definition,
                  "numerator_field": numerator,
                  "denominator_field": denominator,
                  "excludes": excludes}
            for key, definition, numerator, denominator, excludes in [
                ("edition_graded", "Graded picks in the dated edition.",
                 "edition.summary.n_graded", "edition.summary.n",
                 ["ungraded", "pending", "cancelled", "not gradeable"]),
                ("decisive_picks", "Headline picks that won or lost.",
                 "calibration.decisive_picks",
                 "calibration.headline_picks",
                 ["push", "half", "void", "pending", "not gradeable",
                  "cancelled", "unbooked"]),
                ("claimed_confidence",
                 "Decisive picks eligible for the claimed comparison.",
                 "calibration.claimed_confidence_n",
                 "calibration.claimed_confidence_denominator",
                 ["decisive picks outside the eligible claimed "
                  "population", "missing signed claimed value",
                  "substitute claimed value"]),
                ("hit_rate", "Wins divided by decisive picks.",
                 "calibration.wins", "calibration.decisive_picks",
                 ["push", "half", "void", "pending", "not gradeable",
                  "cancelled", "unbooked"]),
                ("clv_coverage",
                 "Headline picks due a closing price with a close.",
                 "calibration.clv_n", "calibration.clv_denominator",
                 ["cancelled", "unbooked", "not due",
                  "ambiguous close", "missing close"])]},
        "claims_policy": {
            "hit_rate_bar": {"scored_days_min": 30,
                             "resolved_per_bin_min": 300,
                             "confidence_interval_required": True},
            "clv_bar": {"coverage_min_pct": "80.000000",
                        "close_source_required": True},
            "publishable": False,
            "reason": "Scored days bar is not met.",
            "close_source": None},
        "source": {
            "tracker_sha256": "a" * 64, "scores_sha256": "b" * 64,
            "generation_ids": ["synthetic-generation-2026-12-24"],
            "scoring_owner_role": "Scoring Owner",
            "evaluator_role": "Independent Evaluator",
            "producer_command": "synthetic bundle producer fixture only",
            "signing": {"owner_role": "Scoring Owner",
                        "evaluator_role": "Independent Evaluator",
                        "signed_at_wat": "2026-12-29T08:05:00+01:00",
                        "attestation_sha256": "0" * 64}},
        "bundle_sha256": "0" * 64,
    }
    bundle["source"]["signing"]["attestation_sha256"] = \
        sr.attestation_digest(bundle)
    bundle["bundle_sha256"] = sr.bundle_digest(bundle)
    return json.dumps(bundle).encode()


class HistoricalGuardTests(unittest.TestCase):
    def block(self, **over):
        kw = dict(date_iso=HISTORICAL, today_iso=TODAY,
                  tracker_days=TRACKER_21, authority_ref=AUTHORITY,
                  results_doc=RESULTS_OK)
        kw.update(over)
        # Build the signed bundle only when the caller did not supply
        # one, so a prebuilt bundle works while the validator is hidden.
        if "bundle_bytes" not in kw:
            kw["bundle_bytes"] = valid_bundle_bytes()
        return guard.historical_block(**kw)

    def test_yesterday_is_not_historical(self):
        self.assertIsNone(self.block(date_iso="2026-12-28",
                                     authority_ref=None,
                                     results_doc=None, bundle_bytes=None))

    def test_no_peter_authority_refuses(self):
        for bad in (None, "", "lane6075b self approved"):
            self.assertIn("Peter authority", self.block(authority_ref=bad))

    def test_already_scored_is_idempotent_refusal(self):
        days = TRACKER_21 + [{"date": HISTORICAL}]
        self.assertIn("already scored", self.block(tracker_days=days))

    def test_second_source_required_and_undisputed(self):
        self.assertIn("second source", self.block(results_doc=None))
        off = dict(RESULTS_OK, second_source="off")
        self.assertIn("second source", self.block(results_doc=off))
        disputed = json.loads(json.dumps(RESULTS_OK))
        disputed["second_source_delta"]["disputed"] = 1
        self.assertIn("disputed", self.block(results_doc=disputed))

    def test_validator_shape_required(self):
        self.assertIn("scored bundle", self.block(bundle_bytes=None))
        self.assertIn("scored bundle",
                      self.block(bundle_bytes=b'{"schema_version": 1}'))
        wrong_days = valid_bundle_bytes(scored_days=21)
        self.assertIn("22", self.block(bundle_bytes=wrong_days))
        wrong_latest = valid_bundle_bytes(latest="2026-12-23")
        self.assertIn("latest_scored_date",
                      self.block(bundle_bytes=wrong_latest))

    def test_missing_validator_refuses_by_name_not_crash(self):
        # Flat live layout without app/ and without a synced sibling
        # validator: refusal names the gap, never ModuleNotFoundError.
        # Build the valid bundle before hiding the validator, because
        # the bundle helper signs with the validator digest helpers.
        prebuilt = valid_bundle_bytes()
        original = guard._scored_record_candidates
        guard._scored_record_candidates = lambda: [
            "/nonexistent/scored_record.py"]
        try:
            bundle, error = guard._validate_bundle(b"{}")
            self.assertIsNone(bundle)
            self.assertIn("validator unavailable", error)
            self.assertIn("validator unavailable",
                          self.block(bundle_bytes=prebuilt))
        finally:
            guard._scored_record_candidates = original

    def test_sibling_validator_layout_loads_by_path(self):
        # A scored_record.py beside the guard (flat sync layout) is
        # loaded by explicit path even with no app/ tree present.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "scored_record.py")
            with open(path, "w") as fh:
                fh.write(
                    "def validate_bundle(raw):\n"
                    "    return {'exit': 0, '_bundle': {'ok': True}}\n")
            original = guard._scored_record_candidates
            guard._scored_record_candidates = lambda: [path]
            try:
                bundle, error = guard._validate_bundle(b"{}")
                self.assertIsNone(error)
                self.assertEqual({"ok": True}, bundle)
            finally:
                guard._scored_record_candidates = original

    def test_named_missing_validator_path_refuses_without_fallthrough(self):
        # Option A single copy: default candidate is the sibling in
        # files. An operator named path replaces it entirely, so a
        # typo refuses by name instead of silently using the sibling.
        old = os.environ.get("GOAT_SCORED_RECORD_PATH")
        try:
            os.environ.pop("GOAT_SCORED_RECORD_PATH", None)
            candidates = guard._scored_record_candidates()
            self.assertEqual(1, len(candidates))
            self.assertTrue(candidates[0].endswith(
                os.path.join("files", "scored_record.py")))
            self.assertTrue(os.path.isfile(candidates[0]))
            os.environ["GOAT_SCORED_RECORD_PATH"] = (
                "/nonexistent/operator-typo.py")
            self.assertEqual(["/nonexistent/operator-typo.py"],
                             guard._scored_record_candidates())
            bundle, error = guard._validate_bundle(b"{}")
            self.assertIsNone(bundle)
            self.assertIn("operator-typo.py", error)
        finally:
            if old is None:
                os.environ.pop("GOAT_SCORED_RECORD_PATH", None)
            else:
                os.environ["GOAT_SCORED_RECORD_PATH"] = old

    def test_all_guards_pass_for_21_to_22(self):
        self.assertEqual(21, len(TRACKER_21))
        self.assertIsNone(self.block())

    def test_authority_values_filled_one_run_24_dec_only(self):
        auth = guard.HISTORICAL_AUTHORITY
        self.assertEqual("Peter Archibong", auth["authorised_by"])
        self.assertEqual("2026-12-29 10:44 WAT (Africa/Lagos)",
                         auth["authorised_on"])
        self.assertIn("Approve all recommended Peter gates",
                      auth["approval_reference"])
        self.assertEqual("2026-12-24", auth["scope_date"])
        self.assertEqual(1, auth["runs_allowed"])
        self.assertEqual((21, 22),
                         (auth["tracker_before"], auth["tracker_after"]))
        joined = " ".join(auth["conditions"])
        self.assertIn("guard landed", joined)
        self.assertIn("second source named", joined)
        self.assertIn("idempotent", joined)

    def test_loose_reference_does_not_spend_approval(self):
        loose = "Peter 2026-12-29 historical scoring 2026-12-24"
        self.assertIn("one run only",
                      self.block(authority_ref=loose))

    def test_filled_authority_does_not_cover_other_dates(self):
        block = guard.historical_pre_block(
            "2026-12-23", TODAY, TRACKER_21[:20], AUTHORITY)
        self.assertIn("2026-12-24 only", block)

    def test_tracker_must_stand_at_21_for_approved_run(self):
        self.assertIn("21 to 22",
                      self.block(tracker_days=TRACKER_21[:20],
                                 bundle_bytes=valid_bundle_bytes(
                                     scored_days=21)))

    def test_once_guard_upsert_second_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tracker.json")
            with open(path, "w") as fh:
                json.dump({"description": "x", "days": TRACKER_21}, fh)
            record = {"date": HISTORICAL, "picks": {"n": 1}}
            n_days, is_new = guard.upsert_historical_day(path, record)
            self.assertEqual((22, True), (n_days, is_new))
            with open(path, "rb") as fh:
                after_first = fh.read()
            n_days, is_new = guard.upsert_historical_day(
                path, {"date": HISTORICAL, "picks": {"n": 999}})
            self.assertEqual((22, False), (n_days, is_new))
            with open(path, "rb") as fh:
                self.assertEqual(after_first, fh.read())


if __name__ == "__main__":
    unittest.main()
