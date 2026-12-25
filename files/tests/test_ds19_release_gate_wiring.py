"""Release gate wiring tests (19 Dec 2026, Phase 0).

Pins the section B caller in build_report.py (fail closed, before
slips.json is rewritten, full render path only), the cron order
fix (step 7B report gate before step 8 booking) and the manifest
arm. The gate module itself is Slice D; here a fake module proves
the caller shape without depending on gate internals.
"""
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

MAIN = "daily-oracle-pipeline__daily@01:00:00.md"
EARLY = "daily-oracle-early-pass__daily@22:00:00.md"
MIDDAY = "daily-oracle-midday-refresh__daily@12:00:00.md"
PREP = "daily-oracle-prep__daily@22:00:00.md"


def body(name):
    with open(os.path.join(REPO, "crons", "daily", name),
              encoding="utf-8") as fh:
        return fh.read()


def source(name):
    with open(os.path.join(FILES, name), encoding="utf-8") as fh:
        return fh.read()


class CronReportBeforeBook(unittest.TestCase):
    def test_report_gate_step_before_booking(self):
        text = body(MAIN)
        self.assertLess(text.index("7B. Report build and release gate"),
                        text.index("8. Booking"))
        self.assertLess(text.index("VALIDATION GATE"),
                        text.index("7B. Report build and release gate"))
        span = text[text.index("7B. Report build"):text.index("8. Booking")]
        self.assertIn("build_report.py", span)

    def test_gate_failure_means_do_not_book(self):
        text = body(MAIN)
        span = text[text.index("7B. Report build"):text.index("8. Booking")]
        for needle in ("nonzero", "DO NOT BOOK",
                       "withheld_release_gate.txt", "release_gate.json",
                       "passed true", "stale"):
            self.assertIn(needle, span)

    def test_no_slips_only_on_gating_build(self):
        text = body(MAIN)
        span = text[text.index("7B. Report build"):text.index("8. Booking")]
        self.assertIn("never --slips-only", span)

    def test_step9_is_rerun_and_regates(self):
        text = body(MAIN)
        step9 = text[text.index("\n9. "):text.index("\n9B.")]
        self.assertIn("Re-run the HTML report", step9)
        self.assertIn("step 7B", step9)
        self.assertIn("must exit 0 again", step9)

    def test_booking_step_requires_7b_pass(self):
        # Test-change-reason: lane 112 added step 7C, the named
        # pre-booking checklist pass and suite record rebind,
        # between the report gate and booking. The booking step
        # now requires both steps by their exact names.
        text = body(MAIN)
        self.assertIn("7C. PRE-BOOKING CHECKLIST AND SUITE RECORD",
                      text)
        self.assertLess(text.index("7B. Report build"),
                        text.index("7C. PRE-BOOKING CHECKLIST"))
        self.assertLess(text.index("7C. PRE-BOOKING CHECKLIST"),
                        text.index("8. Booking"))
        self.assertIn("8. Booking, only after steps 7B and 7C passed",
                      text)

    def test_other_bodies_unchanged_scope(self):
        for name in (EARLY, MIDDAY, PREP):
            with self.subTest(cron=name):
                self.assertNotIn("build_report.py", body(name))
                self.assertNotIn("book_slips_api.py", body(name))


class ReleaseGateCaller(unittest.TestCase):
    def setUp(self):
        import build_report
        self.br = build_report
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._base = build_report.BASE
        build_report.BASE = self.tmp.name
        self.addCleanup(setattr, build_report, "BASE", self._base)
        self._gate = build_report.release_gates
        self.addCleanup(setattr, build_report, "release_gates",
                        self._gate)

    def _fake(self, passed):
        fake = types.SimpleNamespace()
        fake.load_config = lambda: {"version": "test"}
        fake.release_gate = lambda board, cfg=None: {
            "passed": passed,
            "checks": {
                "zero_threshold_violating_slip_legs": {
                    "passed": passed, "failures": []}},
            "withheld_page": None if passed else "WITHHELD\nreason"}
        self.br.release_gates = fake

    def test_gate_failure_withholds_and_names_check(self):
        self._fake(False)
        slips_path = os.path.join(self.tmp.name, "slips.json")
        with open(slips_path, "w", encoding="utf-8") as fh:
            fh.write('{"stale": true}')
        with self.assertRaises(SystemExit) as ctx:
            self.br._run_release_gate([], [])
        self.assertIn("zero_threshold_violating_slip_legs",
                      str(ctx.exception))
        with open(os.path.join(self.tmp.name,
                               "withheld_release_gate.txt"),
                  encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("WITHHELD"))
        with open(os.path.join(self.tmp.name, "release_gate.json"),
                  encoding="utf-8") as fh:
            self.assertIs(json.load(fh)["passed"], False)
        # Stale slips.json bytes untouched by the failed gate.
        with open(slips_path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), '{"stale": true}')
        self.assertFalse(os.path.exists(
            os.path.join(self.tmp.name, "report.html")))

    def test_gate_pass_clears_stale_withheld(self):
        self._fake(True)
        stale = os.path.join(self.tmp.name, "withheld_release_gate.txt")
        with open(stale, "w", encoding="utf-8") as fh:
            fh.write("WITHHELD old run")
        gate = self.br._run_release_gate([], [])
        self.assertIs(gate["passed"], True)
        self.assertFalse(os.path.exists(stale))

    def test_stated_regen_time_governs_release_gate_clock(self):
        # The regeneration driver states its regeneration time for
        # every step. The release gate judges at that stated time,
        # so a replayed board is judged at its own time and a live
        # board, which states the current time, is unchanged.
        from unittest import mock
        with mock.patch.dict(
                os.environ,
                {"GOAT_REGEN_TIME_WAT":
                 "2026-12-02T08:47:00+01:00"}):
            self.assertEqual(
                self.br._release_gate_booking_time(),
                "2026-12-02T08:47:00+01:00")
        with mock.patch.dict(
                os.environ, {"GOAT_REGEN_TIME_WAT": "not-a-time"}):
            with self.assertRaises(ValueError):
                self.br._release_gate_booking_time()

    def test_import_is_unguarded_and_no_placeholder_line(self):
        src = source("build_report.py")
        self.assertIn("\nimport release_gates", src)
        self.assertNotIn("Config line unavailable", src)
        self.assertIn("release_gates.board_config_line()", src)

    def test_gate_runs_before_slips_write_full_path_only(self):
        src = source("build_report.py")
        # Test-change-reason: the gate result is now captured
        # so the governing records can bind to the written
        # slips after the build. The exact guarded call shape
        # is pinned, full render path only, before the write.
        call = src.index("if not args.slips_only:\n"
                         "        _release_gate_result = "
                         "_run_release_gate(")
        write = src.index('os.path.join(BASE, "slips.json"), "w"')
        self.assertLess(call, write)

    def test_manifest_carries_release_gate(self):
        manifest = json.loads(source("gate_modules_manifest.json"))
        closure = manifest["import_closure"]
        for name in ("release_gates.py", "gate_config.json",
                     "board_presentation.py"):
            self.assertEqual(closure.count(name), 1, name)


if __name__ == "__main__":
    unittest.main()
