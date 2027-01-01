"""Wave1A pipeline wiring: PROD-006 and PROD-012 reach real callers.

PROD-006 coverage counts are wired into producer_health.build_report,
which run_checklist already calls for every run folder. PROD-012
delivery guard is wired into send_document_telegram, the distinct
artifact document delivery caller, before any ledger intent or
network call. Transport is faked in every test here: nothing is
sent, booked, or printed from a real board.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import delivery_ledger as dl
import producer_health
import send_document_telegram as sdt
from data_coverage_counts import coverage_counts


def _write(run, name, doc):
    with open(os.path.join(run, name), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


class CoverageWiringTest(unittest.TestCase):
    def test_producer_health_carries_honest_coverage_counts(self):
        with tempfile.TemporaryDirectory() as td:
            _write(td, "fixtures.json", [
                {"eventId": "sr:match:%d" % n} for n in range(1, 5)])
            _write(td, "verdicts.json", {"verdicts": [
                {"eventId": "sr:match:1", "xg_kind": "real",
                 "xg_source": "fotmob"},
                {"eventId": "sr:match:2", "xg_kind": "shots-proxy",
                 "xg_source": "proxy_shots"},
                {"eventId": "sr:match:3", "xg_kind": "copied",
                 "xg_source": "mirrored"},
                # sr:match:4 has no verdict row: it must stay in the
                # denominator as unavailable, never vanish.
            ]})
            _write(td, "events.json", [
                {"eventId": "sr:match:1", "weather": {
                    "source": "met-norway", "value": {"temp_c": 20},
                    "attribution": "Weather data from MET Norway, "
                                   "CC BY 4.0",
                    "terms_accepted": True}},
                # Present with attribution but no recorded terms
                # acceptance: present, not lawful. The caller must
                # not infer the missing stamp.
                {"eventId": "sr:match:2", "weather": {
                    "source": "met-norway", "value": {"temp_c": 21},
                    "attribution": "Weather data from MET Norway, "
                                   "CC BY 4.0"}},
                {"eventId": "sr:match:3", "weather": {
                    "source": "met-norway", "value": None,
                    "error": "no stadium coordinates"}},
                # sr:match:4 has no event row at all.
            ])
            report = producer_health.build_report(td, "2026-12-24")
            cov = report["data_coverage"]
            self.assertEqual(cov["fixtures"], 4)
            self.assertEqual(cov["xg"]["measured"], 1)
            self.assertEqual(cov["xg"]["proxy"], 1)
            self.assertEqual(cov["xg"]["mirrored"], 1)
            self.assertEqual(cov["xg"]["unavailable"], 1)
            self.assertEqual(cov["xg"]["measured_pct"], 25.0)
            self.assertEqual(cov["weather"]["lawful"], 1)
            self.assertEqual(cov["weather"]["present_not_lawful"], 1)
            self.assertEqual(cov["weather"]["unavailable"], 2)
            self.assertEqual(cov["weather"]["unavailable_label"],
                             "Not publicly available")
            # Additive only: the existing source rows and their
            # statuses are untouched by the coverage block.
            self.assertEqual(
                [s["name"] for s in report["sources"]],
                ["Real expected goals", "Weather", "Football data",
                 "Learning closing prices"])

    def test_empty_run_is_unavailable_not_zero_percent(self):
        with tempfile.TemporaryDirectory() as td:
            report = producer_health.build_report(td, "2026-12-24")
            cov = report["data_coverage"]
            self.assertEqual(cov["fixtures"], 0)
            self.assertIsNone(cov["xg"]["measured_pct"])
            self.assertIsNone(cov["weather"]["measured_pct"])
            self.assertEqual(cov["xg"]["unavailable_label"],
                             "Not publicly available")

    def test_kind_aliases_match_xg_provenance_spellings(self):
        out = coverage_counts([
            {"xg_kind": "shots-proxy"}, {"xg_kind": "copied"}])
        self.assertEqual(out["xg"]["proxy"], 1)
        self.assertEqual(out["xg"]["mirrored"], 1)


class DeliveryGuardWiringTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._real = sdt.st.api_post_multipart

        def fake_multipart(method, fields, token_override=None):
            self.calls.append(method)
            return {"message_id": 42}

        sdt.st.api_post_multipart = fake_multipart

    def tearDown(self):
        sdt.st.api_post_multipart = self._real

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            try:
                rc = sdt.main()
            except SystemExit as exc:  # argparse refusal
                rc = exc.code
        return rc, out.getvalue(), err.getvalue()

    def _argv(self, td, filename, artifact="all_fixtures",
              dry_run=False):
        argv = ["send_document_telegram.py", "send-document",
                "--chat-id", "12345",
                "--file", os.path.join(td, filename),
                "--artifact", artifact,
                "--run-date", "2026-12-24",
                "--ledger", os.path.join(td, "ledger.json")]
        if dry_run:
            argv.append("--dry-run")
        return argv

    def _seed(self, td, entries):
        ledger = dl.init_ledger(os.path.join(td, "ledger.json"))
        ledger["entries"].update(entries)
        dl._save_ledger(os.path.join(td, "ledger.json"), ledger)

    def test_clean_dry_run_sends_nothing_and_writes_no_intent(self):
        with tempfile.TemporaryDirectory() as td:
            dl.init_ledger(os.path.join(td, "ledger.json"))
            with open(os.path.join(td, "all_fixtures.html"), "w") as fh:
                fh.write("<p>fixtures</p>")
            rc, out, err = self._run(
                self._argv(td, "all_fixtures.html", dry_run=True))
            self.assertEqual(rc, 0, err)
            self.assertIn("dry run", out.lower())
            self.assertEqual(self.calls, [])
            ledger = dl.load_ledger(os.path.join(td, "ledger.json"))
            self.assertEqual(ledger["entries"], {})

    def test_clean_send_still_works_then_duplicate_refused(self):
        with tempfile.TemporaryDirectory() as td:
            dl.init_ledger(os.path.join(td, "ledger.json"))
            with open(os.path.join(td, "all_fixtures.html"), "w") as fh:
                fh.write("<p>fixtures</p>")
            rc, _out, err = self._run(
                self._argv(td, "all_fixtures.html"))
            self.assertEqual(rc, 0, err)
            self.assertEqual(self.calls, ["sendDocument"])
            rc, _out, err = self._run(
                self._argv(td, "all_fixtures.html"))
            self.assertEqual(rc, 2)
            self.assertIn("duplicate", err)
            # The refusal happened before transport: still one call.
            self.assertEqual(self.calls, ["sendDocument"])

    def test_oversize_refused_by_guard_before_transport(self):
        with tempfile.TemporaryDirectory() as td:
            dl.init_ledger(os.path.join(td, "ledger.json"))
            path = os.path.join(td, "all_fixtures.html")
            with open(path, "wb") as fh:
                fh.truncate(51 * 1024 * 1024)
            rc, _out, err = self._run(
                self._argv(td, "all_fixtures.html", dry_run=True))
            self.assertEqual(rc, 2)
            self.assertIn("above the telegram limit", err)
            self.assertEqual(self.calls, [])

    def test_feeling_lucky_refused_on_telegram_without_printing(self):
        with tempfile.TemporaryDirectory() as td:
            dl.init_ledger(os.path.join(td, "ledger.json"))
            secret = "fake placeholder content never printed"
            with open(os.path.join(td, "feeling_lucky.txt"), "w") as fh:
                fh.write(secret)
            rc, out, err = self._run(self._argv(
                td, "feeling_lucky.txt", artifact="feeling_lucky",
                dry_run=True))
            self.assertEqual(rc, 2)
            self.assertIn("WhatsApp only", err)
            self.assertNotIn(secret, out + err)
            self.assertEqual(self.calls, [])
            ledger = dl.load_ledger(os.path.join(td, "ledger.json"))
            self.assertEqual(ledger["entries"], {})

    def test_verified_not_sent_resend_is_not_a_duplicate(self):
        # An earlier unresolved attempt settled by a verified
        # NOT_SENT attempt
        # is a lawful resend in the ledger. The guard must judge
        # the latest family entry, not any prior receipt, or it
        # would break that recovery path.
        with tempfile.TemporaryDirectory() as td:
            base = dl.make_key("2026-12-24", "all_fixtures", 12345)
            self._seed(td, {
                base: {"status": "AMBIGUOUS", "attempt_number": 1},
                base + "|attempt-2": {"status": "NOT_SENT",
                                      "attempt_number": 2},
            })
            with open(os.path.join(td, "all_fixtures.html"), "w") as fh:
                fh.write("<p>fixtures</p>")
            rc, _out, err = self._run(
                self._argv(td, "all_fixtures.html", dry_run=True))
            self.assertEqual(rc, 0, err)
            self.assertEqual(self.calls, [])

    def test_failed_terminal_still_refused_by_ledger(self):
        # The guard alone would allow a retry after a terminal
        # failure; the ledger rule is stricter and must still win,
        # including in dry run, so dry run never promises a send
        # the real path would refuse.
        with tempfile.TemporaryDirectory() as td:
            base = dl.make_key("2026-12-24", "all_fixtures", 12345)
            self._seed(td, {
                base: {"status": "FAILED_TERMINAL",
                       "attempt_number": 1, "error": "bad request"},
            })
            with open(os.path.join(td, "all_fixtures.html"), "w") as fh:
                fh.write("<p>fixtures</p>")
            rc, _out, err = self._run(
                self._argv(td, "all_fixtures.html", dry_run=True))
            self.assertEqual(rc, 2)
            self.assertIn("FAILED_TERMINAL", err)
            self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
