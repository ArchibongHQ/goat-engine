"""Feeling Lucky board fingerprint (18 Dec 2026).

Fault: the done-guard checked that a message file existed, not
which board the slip was built from. When the corrected board
replaced the morning board, the stale morning slip blocked the
fresh slip a replaced board requires. No sends, no booking here:
booking decisions are tested as a pure function and the WhatsApp
route only writes job files in a temp dir.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import book_feeling_lucky as book  # noqa: E402
import booking_journal  # noqa: E402
import build_feeling_lucky as bfl  # noqa: E402
import create_whatsapp_jobs as cw  # noqa: E402
import send_feeling_lucky as sfl  # noqa: E402
import suite_gate  # noqa: E402

DATE = "2026-12-10"
MSG = "Feeling Lucky message body\n"
FAKE_CODE = "FAKECODE1"


def board(verdict="SELECTION", market="Over 2.5"):
    return {"date": DATE, "run": "main", "verdicts": [
        {"eventId": "sr:match:1", "home": "A", "away": "B",
         "verdict": verdict, "market": market, "outcome": "Yes",
         "specifier": "total=2.5"},
        {"eventId": "sr:match:2", "home": "C", "away": "D",
         "verdict": "NO_BET", "market": None, "outcome": None,
         "specifier": None}]}


class FingerprintTests(unittest.TestCase):
    def test_same_board_same_fingerprint(self):
        self.assertEqual(bfl.board_fingerprint(board()),
                         bfl.board_fingerprint(board()))

    def test_changed_verdict_changes_fingerprint(self):
        self.assertNotEqual(
            bfl.board_fingerprint(board()),
            bfl.board_fingerprint(board(verdict="NO_BET")))

    def test_changed_market_changes_fingerprint(self):
        self.assertNotEqual(
            bfl.board_fingerprint(board()),
            bfl.board_fingerprint(board(market="Over 1.5")))


class DoneGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fp = bfl.board_fingerprint(board())

    def write(self, slip):
        if slip is not None:
            with open(os.path.join(self.tmp, "feeling_lucky.json"),
                      "w") as f:
                json.dump(slip, f)
        open(os.path.join(self.tmp, "feeling_lucky_message.txt"),
             "w").write(MSG)

    def test_no_message_is_fresh(self):
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "fresh")

    def test_same_board_is_done(self):
        self.write({"board_fingerprint": self.fp})
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "done")

    def test_changed_board_is_stale(self):
        self.write({"board_fingerprint": "0" * 64})
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "stale")

    def test_legacy_unfingerprinted_is_stale(self):
        self.write({"legs": []})
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "stale")

    def test_message_without_slip_is_stale(self):
        self.write(None)
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "stale")


class JournalDecisionTests(unittest.TestCase):
    def entry(self, fp="a" * 64):
        e = {"code": FAKE_CODE, "booked": 3, "totalOdds": 2.5}
        if fp is not None:
            e["board_fingerprint"] = fp
        return e

    def test_no_entry_books(self):
        self.assertEqual(book.journal_decision(
            None, {"board_fingerprint": "a" * 64}), "book")

    def test_same_board_skips(self):
        self.assertEqual(book.journal_decision(
            self.entry(), {"board_fingerprint": "a" * 64}), "skip")

    def test_changed_board_books_superseding(self):
        self.assertEqual(book.journal_decision(
            self.entry(), {"board_fingerprint": "b" * 64,
                           "supersedes_board_fingerprint": "a" * 64}),
            "book_superseding")

    def test_legacy_entry_without_supersedes_skips(self):
        self.assertEqual(book.journal_decision(
            self.entry(fp=None), {"board_fingerprint": "b" * 64}),
            "skip")

    def test_legacy_entry_with_supersedes_books_superseding(self):
        self.assertEqual(book.journal_decision(
            self.entry(fp=None),
            {"board_fingerprint": "b" * 64,
             "supersedes_board_fingerprint": "legacy-unfingerprinted"}),
            "book_superseding")

    def test_force_books(self):
        self.assertEqual(book.journal_decision(
            self.entry(), {"board_fingerprint": "a" * 64},
            force=True), "book")

    def test_skip_message_never_prints_code(self):
        text = book.skip_message(self.entry())
        self.assertNotIn(FAKE_CODE, text)
        self.assertIn("already journaled", text)

    def test_archive_keeps_old_entry(self):
        journal = {"slips": {"feeling_lucky": self.entry()}}
        book.archive_superseded(journal, "b" * 64)
        self.assertEqual(len(journal["superseded"]), 1)
        old = journal["superseded"][0]
        self.assertEqual(old["code"], FAKE_CODE)
        self.assertEqual(old["superseded_by_board_fingerprint"],
                         "b" * 64)
        self.assertIn("superseded_at_utc", old)


class RevisedWhatsAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.run)
        os.makedirs(self.crons)
        open(os.path.join(self.run, "feeling_lucky_message.txt"),
             "w").write(MSG)
        # Morning job already exists and fired.
        open(os.path.join(
            self.crons,
            f"goat-feeling-lucky-whatsapp-{DATE}"
            f"__runonce@{DATE}T06:35:00.md"), "w").write("morning\n")
        with open(os.path.join(self.run, "whatsapp_job_specs.json"),
                  "w") as f:
            json.dump({"run_date": DATE, "jobs": [
                {"id": f"goat-feeling-lucky-whatsapp-{DATE}"}]}, f)

    def args(self, *extra):
        return ["--run-dir", self.run, "--crons-dir", self.crons,
                "--feeling-lucky-only",
                "--feeling-lucky-at", f"{DATE}T14:05:00", *extra]

    def write_slip(self, **kw):
        slip = {"date": DATE, "legs": []}
        slip.update(kw)
        with open(os.path.join(self.run, "feeling_lucky.json"),
                  "w") as f:
            json.dump(slip, f)

    def test_normal_route_still_refuses_second_job(self):
        self.write_slip(board_fingerprint="b" * 64,
                        supersedes_board_fingerprint="a" * 64)
        self.assertEqual(cw.main(self.args()), 1)

    def test_revised_route_distinct_and_ledger_recorded(self):
        self.write_slip(board_fingerprint="b" * 64,
                        supersedes_board_fingerprint="a" * 64,
                        revised=True)
        self.assertEqual(
            cw.main(self.args("--feeling-lucky-revised")), 0)
        job = os.path.join(
            self.crons,
            f"goat-feeling-lucky-whatsapp-{DATE}-revised"
            f"__runonce@{DATE}T14:05:00.md")
        self.assertTrue(os.path.exists(job))
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        ids = [j["id"] for j in specs["jobs"]]
        self.assertEqual(ids, [
            f"goat-feeling-lucky-whatsapp-{DATE}",
            f"goat-feeling-lucky-whatsapp-{DATE}-revised"])
        rev = specs["jobs"][1]
        self.assertEqual(rev["ledger"]["artifact"], "feeling_lucky")
        self.assertIn("record-delivery", rev["body"])
        self.assertIn("--artifact feeling_lucky", rev["body"])
        self.assertIn("b" * 64, rev["ledger"]["evidence"])
        # A second revised job for the same date is refused.
        self.assertEqual(
            cw.main(self.args("--feeling-lucky-revised")), 1)

    def test_revised_route_requires_superseding_slip(self):
        self.write_slip(board_fingerprint="b" * 64)
        self.assertEqual(
            cw.main(self.args("--feeling-lucky-revised")), 1)
        self.assertEqual(len(os.listdir(self.crons)), 1)


class RevisedLabelTests(unittest.TestCase):
    def test_revised_stamp_labels_message_without_flag(self):
        self.assertTrue(sfl.resolve_revised({"revised": True}, False))
        self.assertTrue(sfl.resolve_revised({}, True))
        self.assertFalse(sfl.resolve_revised({}, False))


class CronBodyTests(unittest.TestCase):
    def test_cron_body_uses_fingerprint_guard(self):
        checked = 0
        for rel in ("crons/minutely/"
                    "goat-feeling-lucky__interval@30m.md",
                    "crons/daily/goat-feeling-lucky__daily@06:30:00.md"):
            path = os.path.join(REPO, rel)
            if not os.path.exists(path):
                continue
            text = open(path, encoding="utf-8").read()
            self.assertIn("board fingerprint", text, rel)
            self.assertIn("--feeling-lucky-revised", text, rel)
            self.assertIn("2026-12-18", text, rel)
            self.assertNotIn("never mint a second code for the "
                             "same day", text.lower(), rel)
            checked += 1
        self.assertGreaterEqual(checked, 1)



class FeelingSuiteGateCase(unittest.TestCase):
    """Lane684 c2 probes: shared suite gate in Feeling Lucky.

    Disposable run folder only. Composition is faked to pass
    and the bookmaker create call is a counting fake, so the
    suite gate is the only thing that can stop the mint. The
    key regression is green record plus newer red log: on the
    predecessor composition reads the record only, so the fake
    mints. After the fix the gate refuses first.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.run = os.path.join(self.tmp.name, self.today)
        os.makedirs(self.run)
        self.fake_creates = []
        self.fake_network = []
        self.composition_calls = []
        self._saved = {}
        for name in ("assess_release_composition",
                     "executing_head", "RATE_LIMIT_WAIT_S"):
            self._saved[name] = getattr(book, name)
        self._saved_create = book.bms.create_code
        self._saved_bind = book.bms.bind_live
        self._saved_get_json = book.bms.get_json
        self._saved_post_json = book.bms.post_json
        self._saved_atomic = book.bms.atomic_write_json
        self._saved_block = book.safety_gates.delivered_board_block
        # Fakes first, before any probe runs (lane727): listing
        # and post entry points count and raise, so no probe can
        # touch the network even on a failing-before path where
        # a gate wrongly passes. Counters asserted in tests.
        book.bms.get_json = self._fake_network_call
        book.bms.post_json = self._fake_network_call
        book.assess_release_composition = self._fake_composition
        book.executing_head = lambda *a, **k: (
            "a" * 40, "executing head aaaaaaaaaaaa (test fake)")
        book.RATE_LIMIT_WAIT_S = 0
        book.bms.create_code = self._fake_create
        book.bms.bind_live = self._fake_bind
        book.safety_gates.delivered_board_block = (
            lambda run, date: None)
        self.write_json("feeling_lucky.json", {
            "date": self.today, "board_fingerprint": "a" * 64,
            "legs": [{"eventId": "sr:match:1", "home": "A",
                      "away": "B", "market": "Over 2.5",
                      "outcome": "Yes", "specifier": "total=2.5",
                      "odds": 2.0}]})

    def tearDown(self):
        for name, value in self._saved.items():
            setattr(book, name, value)
        book.bms.create_code = self._saved_create
        book.bms.bind_live = self._saved_bind
        book.bms.get_json = self._saved_get_json
        book.bms.post_json = self._saved_post_json
        book.bms.atomic_write_json = self._saved_atomic
        book.safety_gates.delivered_board_block = self._saved_block
        self.tmp.cleanup()

    def _fake_network_call(self, *args, **kwargs):
        self.fake_network.append(args)
        raise AssertionError(
            "network entry point reached in a disposable probe")

    def _fake_composition(self, run_dir, expected_head=None):
        self.composition_calls.append((run_dir, expected_head))
        return {"booking_allowed": True, "failures": []}

    def _fake_create(self, sels):
        self.fake_creates.append(sels)
        return ({"code": "FAKECODE1",
                 "loadUrl": "https://x.invalid/FAKECODE1",
                 "ticket_legs": len(sels)}, {})

    def _fake_bind(self, leg, cache):
        return ({"eventId": leg["eventId"], "marketId": 1,
                 "outcomeId": 2, "specifier": "total=2.5",
                 "odds": 2.0, "_match": "A v B",
                 "_market": "Over 2.5", "_outcome": "Yes",
                 "_analysed_odds": 2.0}, None)

    def write_json(self, name, doc):
        with open(os.path.join(self.run, name), "w",
                  encoding="utf-8") as f:
            json.dump(doc, f)

    def write_journal(self):
        self.write_json("feeling_lucky_journal.json", {
            "date": self.today, "slips": {"feeling_lucky": {
                "code": "FAKECODE1", "booked": 1,
                "totalOdds": 2.0,
                "board_fingerprint": "a" * 64}}})

    def write_record(self, **over):
        now = datetime.now(timezone.utc)
        rec = {"status": "PASS", "exit_code": 0,
               "run_date": self.today, "suite_dir": FILES,
               "log": "main_suite.log",
               "ran_line": "Ran 10 tests in 1s",
               "result_line": "OK (skipped=35)",
               "log_completed_at_utc": now.isoformat(),
               "recorded_at_utc": now.isoformat()}
        rec.update(suite_gate.suite_provenance(FILES))
        log_text = "Ran 10 tests in 1s\nOK (skipped=35)\n"
        rec["suite_log_sha256"] = hashlib.sha256(
            log_text.encode()).hexdigest()
        rec.update(over)
        self.write_json("suite_result.json", rec)
        log_path = os.path.join(self.run, "main_suite.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(log_text)
        stamp = datetime.fromisoformat(
            rec["log_completed_at_utc"]).timestamp()
        os.utime(log_path, (stamp, stamp))

    def inventory(self):
        snap = {}
        for name in sorted(os.listdir(self.run)):
            path = os.path.join(self.run, name)
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    snap[name] = hashlib.sha256(f.read()).hexdigest()
        return snap

    def run_book(self, *argv):
        import contextlib
        import io
        out = io.StringIO()
        old_argv = sys.argv
        sys.argv = ["book_feeling_lucky.py", "--run-dir", self.run,
                    *argv]
        try:
            with contextlib.redirect_stdout(out):
                try:
                    code = book.main()
                except SystemExit as exc:
                    code = exc.code
        finally:
            sys.argv = old_argv
        return code, out.getvalue()

    def assert_refused_clean(self, before, code, output, needle):
        self.assertEqual(code, 2, output)
        self.assertIn(needle, output)
        self.assertEqual(self.fake_creates, [])
        self.assertEqual(self.composition_calls, [])
        self.assertEqual(self.inventory(), before)


class TestFeelingSuiteGate(FeelingSuiteGateCase):
    def test_feeling_lucky_red_log_after_green_record_refuses(self):
        self.write_record()
        log_path = os.path.join(self.run, "early_suite.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("Ran 10 tests\nFAILED (failures=1)\n")
        stamp = datetime.now(timezone.utc).timestamp() + 600
        os.utime(log_path, (stamp, stamp))
        before = self.inventory()
        code, output = self.run_book()
        self.assert_refused_clean(before, code, output,
                                  "later red result")

    def test_feeling_red_missing_stale_wrong_date_refuse(self):
        old = (datetime.now(timezone.utc)
               - timedelta(hours=13)).isoformat()
        yesterday = (datetime.now(timezone.utc)
                     - timedelta(days=1)).strftime("%Y-%m-%d")
        cases = [
            ("red", {"status": "FAIL", "exit_code": 1,
                     "result_line": "FAILED (failures=1)"},
             "red suite stops booking"),
            ("missing", None, "never recorded"),
            ("stale", {"recorded_at_utc": old,
                       "log_completed_at_utc": old}, "stale"),
            ("wrong-date", {"run_date": yesterday}, "leftover"),
        ]
        for label, over, needle in cases:
            with self.subTest(label=label):
                for name in ("suite_result.json", "main_suite.log",
                             "feeling_lucky_journal.json",
                             "feeling_lucky_code.json"):
                    path = os.path.join(self.run, name)
                    if os.path.exists(path):
                        os.remove(path)
                self.composition_calls = []
                if over is not None:
                    self.write_record(**over)
                before = self.inventory()
                code, output = self.run_book()
                self.assert_refused_clean(before, code, output,
                                          needle)

    def test_feeling_gate_runs_before_journal_touch(self):
        self.write_record(status="FAIL", exit_code=1,
                          result_line="FAILED (failures=1)")
        self.write_journal()
        journal_path = os.path.join(
            self.run, "feeling_lucky_journal.json")
        stamp = datetime.now(timezone.utc).timestamp() - 3600
        os.utime(journal_path, (stamp, stamp))
        before = self.inventory()
        code, output = self.run_book()
        self.assert_refused_clean(before, code, output,
                                  "red suite stops booking")
        self.assertEqual(os.path.getmtime(journal_path), stamp)

    def test_feeling_journaled_code_skips(self):
        self.write_record()
        self.write_journal()
        # Lane727 c5: a booked journal skips only beside its
        # matching code record. The lock file is the one named
        # new-file exception from lane609.
        self.write_json("feeling_lucky_code.json", {
            "generation_id": None,
            "board_fingerprint": "a" * 64,
            "code": "FAKECODE1", "booked": 1, "totalOdds": 2.0})
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 0, output)
        self.assertIn("SKIPPED: already journaled", output)
        self.assertEqual(self.fake_creates, [])
        self.assertEqual(self.fake_network, [])
        after = self.inventory()
        lock = "feeling_lucky_journal.json.lock"
        self.assertEqual(
            {k: v for k, v in after.items() if k != lock}, before)
        if lock in after:
            self.assertEqual(
                os.path.getsize(os.path.join(self.run, lock)), 0)

    def test_feeling_dry_run_ungated(self):
        self.write_record(status="FAIL", exit_code=1,
                          result_line="FAILED (failures=1)")
        self.write_journal()
        before = self.inventory()
        code, output = self.run_book("--dry-run")
        self.assertEqual(code, 0, output)
        self.assertIn("SKIPPED: already journaled", output)
        self.assertNotIn("suite gate: STOP", output)
        self.assertEqual(self.fake_creates, [])
        self.assertEqual(self.inventory(), before)


class TestFeelingIntent(FeelingSuiteGateCase):
    """Lane727 c5 probes: Feeling Lucky intent before post.

    Lane609 settlements govern. Disposable run folder only.
    Listing and post network entry points are counting fakes
    that raise, installed in the base setUp before any probe
    runs, and asserted zero in every probe. Create outcomes
    are scripted; the fake reads the journal during the call
    so intent-on-disk is proven, not assumed.
    """

    FP = "a" * 64
    OLD_FP = "0" * 64

    def setUp(self):
        super().setUp()
        self.write_record()
        self.write_json("feeling_lucky.json", {
            "date": self.today, "board_fingerprint": self.FP,
            "supersedes_board_fingerprint": self.OLD_FP,
            "legs": [{"eventId": "sr:match:1", "home": "A",
                      "away": "B", "market": "Over 2.5",
                      "outcome": "Yes", "specifier": "total=2.5",
                      "odds": 2.0}]})
        self.create_queue = []
        self.journal_at_post = []
        book.bms.create_code = self._scripted_create

    def _scripted_create(self, sels):
        self.fake_creates.append(sels)
        path = os.path.join(self.run, "feeling_lucky_journal.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.journal_at_post.append(json.load(f))
        else:
            self.journal_at_post.append(None)
        outcome = self.create_queue.pop(0) \
            if self.create_queue else self._success()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def _success(self):
        return ({"code": "FAKECODE1",
                 "loadUrl": "https://x.invalid/FAKECODE1",
                 "ticket_legs": 1}, {})

    def write_entry(self, entry, superseded=None):
        doc = {"date": self.today,
               "slips": {"feeling_lucky": entry}}
        if superseded is not None:
            doc["superseded"] = superseded
        self.write_json("feeling_lucky_journal.json", doc)

    def prior_booked(self):
        self.write_entry({
            "code": "OLDCODE12", "booked": 1, "totalOdds": 2.0,
            "generation_id": None,
            "board_fingerprint": self.OLD_FP})

    def journal(self):
        with open(os.path.join(
                self.run, "feeling_lucky_journal.json"),
                encoding="utf-8") as f:
            return json.load(f)

    def entry(self):
        return self.journal()["slips"]["feeling_lucky"]

    def archive_count(self):
        return len(self.journal().get("superseded") or [])

    def expected_hashes(self):
        leg = {"eventId": "sr:match:1", "home": "A", "away": "B",
               "market": "Over 2.5", "outcome": "Yes",
               "specifier": "total=2.5", "odds": 2.0}
        sel, _reason = self._fake_bind(leg, {})
        return (
            booking_journal.leg_identity_hash(
                [sel], category="feeling_lucky"),
            booking_journal.leg_set_hash(
                [sel], category="feeling_lucky"))

    def assert_invariant(self, before):
        after = self.inventory()
        for name, digest in before.items():
            self.assertEqual(after.get(name), digest, name)
        lock = "feeling_lucky_journal.json.lock"
        new = set(after) - set(before)
        self.assertLessEqual(new, {lock})
        if lock in after:
            self.assertEqual(
                os.path.getsize(os.path.join(self.run, lock)), 0)
        self.assertEqual(self.fake_network, [])

    def blocking_entry(self, status):
        identity, leg_set = self.expected_hashes()
        return {"status": status,
                "note": "recovery evidence required",
                "generation_id": None,
                "board_fingerprint": self.FP,
                "supersedes_board_fingerprint": self.OLD_FP,
                "requested": 1, "bound_legs": 1,
                "leg_identity_hash": identity,
                "leg_set_hash": leg_set,
                "intent_at_utc": "2026-12-25T00:00:00+00:00"}

    def test_feeling_intent_on_disk_before_post(self):
        self.prior_booked()
        code, output = self.run_book()
        self.assertEqual(code, 0, output)
        self.assertEqual(len(self.fake_creates), 1)
        self.assertEqual(self.fake_network, [])
        snap = self.journal_at_post[0]
        self.assertIsNotNone(snap)
        intent = snap["slips"]["feeling_lucky"]
        identity, leg_set = self.expected_hashes()
        self.assertEqual(set(intent), {
            "status", "note", "generation_id",
            "board_fingerprint", "supersedes_board_fingerprint",
            "requested", "bound_legs", "leg_identity_hash",
            "leg_set_hash", "intent_at_utc"})
        self.assertEqual(intent["status"], "intent")
        self.assertIn("recovery", intent["note"])
        self.assertIsNone(intent["generation_id"])
        self.assertEqual(intent["board_fingerprint"], self.FP)
        self.assertEqual(
            intent["supersedes_board_fingerprint"], self.OLD_FP)
        self.assertEqual(intent["requested"], 1)
        self.assertEqual(intent["bound_legs"], 1)
        self.assertEqual(intent["leg_identity_hash"], identity)
        self.assertEqual(intent["leg_set_hash"], leg_set)
        datetime.fromisoformat(intent["intent_at_utc"])
        self.assertEqual(len(snap.get("superseded") or []), 1)
        self.assertEqual(snap["superseded"][0]["code"], "OLDCODE12")
        self.assertEqual(self.archive_count(), 1)

    def test_feeling_crash_after_success_blocks_rerun(self):
        self.prior_booked()
        calls = []

        def crash_on_booked_write(path, obj):
            calls.append(path)
            if len(calls) > 1:
                raise OSError("simulated crash before booked write")
            return self._saved_atomic(path, obj)

        book.bms.atomic_write_json = crash_on_booked_write
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertEqual(self.entry()["status"], "intent")
        self.assertEqual(self.archive_count(), 1)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "feeling_lucky_code.json")))
        book.bms.atomic_write_json = self._saved_atomic
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("intent", output)
        self.assertIn("recovery evidence", output)
        self.assertEqual(len(self.fake_creates), 1)
        self.assertEqual(self.archive_count(), 1)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "feeling_lucky_code.json")))
        self.assert_invariant(before)

    def test_feeling_ambiguous_blocks_rerun(self):
        self.prior_booked()
        self.create_queue = [RuntimeError(
            "AMBIGUITY: success response carried an invalid "
            "share code; a code may exist server-side")]
        code, output = self.run_book()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.entry()["status"], "ambiguous")
        self.assertIn("AMBIGUITY", self.entry()["error"])
        self.assertNotIn("code", self.entry())
        self.assertEqual(self.archive_count(), 1)
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("ambiguous", output)
        self.assertIn("recovery evidence", output)
        self.assertEqual(len(self.fake_creates), 1)
        self.assertEqual(self.archive_count(), 1)
        self.assert_invariant(before)

    def test_feeling_clean_failure_marks_failed(self):
        self.prior_booked()
        self.create_queue = [(None, {"bizCode": 12345})]
        code, output = self.run_book()
        self.assertEqual(code, 1, output)
        entry = self.entry()
        self.assertEqual(entry["status"], "failed")
        self.assertIn("12345", entry["error"])
        self.assertNotIn("code", entry)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "feeling_lucky_code.json")))
        self.assertEqual(self.archive_count(), 1)
        self.assertEqual(len(self.fake_creates), 1)
        self.assertEqual(self.fake_network, [])

    def test_feeling_intent_write_failure_refuses_before_post(self):
        self.prior_booked()

        def unwritable(path, obj):
            raise OSError("journal path unwritable in probe")

        book.bms.atomic_write_json = unwritable
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("intent", output)
        self.assertEqual(self.fake_creates, [])
        self.assertEqual(self.entry()["code"], "OLDCODE12")
        self.assertEqual(self.archive_count(), 0)
        self.assert_invariant(before)

    def test_feeling_success_keeps_intent_hashes(self):
        self.prior_booked()
        code, output = self.run_book()
        self.assertEqual(code, 0, output)
        intent = self.journal_at_post[0]["slips"]["feeling_lucky"]
        booked = self.entry()
        self.assertEqual(booked["status"], "booked")
        self.assertEqual(booked["leg_identity_hash"],
                         intent["leg_identity_hash"])
        self.assertEqual(booked["leg_set_hash"],
                         intent["leg_set_hash"])
        self.assertEqual(self.archive_count(), 1)
        code, output = self.run_book()
        self.assertEqual(code, 0, output)
        self.assertIn("SKIPPED: already journaled", output)
        self.assertEqual(len(self.fake_creates), 1)
        self.assertEqual(self.archive_count(), 1)
        self.assertEqual(self.fake_network, [])

    def test_feeling_dry_run_writes_no_intent(self):
        before = self.inventory()
        code, output = self.run_book("--dry-run")
        self.assertEqual(code, 0, output)
        self.assertIn("DRY-RUN", output)
        self.assertEqual(self.fake_creates, [])
        self.assertEqual(self.inventory(), before)
        self.assertFalse(os.path.exists(os.path.join(
            self.run, "feeling_lucky_journal.json.lock")))
        self.assertEqual(self.fake_network, [])

    def test_feeling_pending_entry_blocks_rerun(self):
        self.write_entry(self.blocking_entry("pending"))
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("pending", output)
        self.assertIn("recovery evidence", output)
        self.assertIn("Peter decision", output)
        _identity, leg_set = self.expected_hashes()
        self.assertIn(leg_set[:12], output)
        self.assertEqual(self.fake_creates, [])
        self.assert_invariant(before)
        # Lock contention subcase: held journal lock exits 2
        # naming the lock, fake zero, inventory unchanged.
        journal_path = os.path.join(
            self.run, "feeling_lucky_journal.json")
        held = booking_journal.acquire_journal_lock(journal_path)
        try:
            before = self.inventory()
            code, output = self.run_book()
        finally:
            held.close()
        self.assertEqual(code, 2, output)
        self.assertIn("journal lock", output)
        self.assertEqual(self.fake_creates, [])
        self.assertEqual(self.inventory(), before)
        self.assertEqual(self.fake_network, [])

    def test_feeling_force_does_not_override_intent(self):
        self.write_entry(self.blocking_entry("intent"))
        before = self.inventory()
        code, output = self.run_book("--force")
        self.assertEqual(code, 2, output)
        self.assertIn("intent", output)
        self.assertIn("recovery evidence", output)
        self.assertEqual(self.fake_creates, [])
        self.assert_invariant(before)

    def test_feeling_rate_limit_retry_inside_one_intent(self):
        self.prior_booked()
        self.create_queue = [(None, {"bizCode": 19411}),
                             self._success()]
        code, output = self.run_book()
        self.assertEqual(code, 0, output)
        self.assertEqual(len(self.fake_creates), 2)
        first = self.journal_at_post[0]["slips"]["feeling_lucky"]
        second = self.journal_at_post[1]["slips"]["feeling_lucky"]
        self.assertEqual(first["status"], "intent")
        self.assertEqual(second["status"], "intent")
        self.assertEqual(first["leg_set_hash"],
                         second["leg_set_hash"])
        self.assertEqual(self.entry()["leg_set_hash"],
                         first["leg_set_hash"])
        self.assertEqual(self.archive_count(), 1)
        self.assertEqual(self.fake_network, [])

    def test_feeling_rate_limit_then_ambiguous_blocks_rerun(self):
        self.prior_booked()
        self.create_queue = [
            (None, {"bizCode": 19411}),
            RuntimeError("AMBIGUITY: transport failed after "
                         "internal retries")]
        code, output = self.run_book()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.entry()["status"], "ambiguous")
        self.assertEqual(self.archive_count(), 1)
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("ambiguous", output)
        self.assertEqual(len(self.fake_creates), 2)
        self.assert_invariant(before)

    def test_feeling_clean_failure_rerun_retries_once_cleanly(self):
        self.prior_booked()
        self.create_queue = [(None, {"bizCode": 12345})]
        code, output = self.run_book()
        self.assertEqual(code, 1, output)
        self.assertEqual(self.entry()["status"], "failed")
        self.assertEqual(self.archive_count(), 1)
        code, output = self.run_book()
        self.assertEqual(code, 0, output)
        second_intent = \
            self.journal_at_post[1]["slips"]["feeling_lucky"]
        self.assertEqual(second_intent["status"], "intent")
        self.assertEqual(self.entry()["status"], "booked")
        self.assertEqual(self.entry()["leg_set_hash"],
                         second_intent["leg_set_hash"])
        self.assertEqual(self.archive_count(), 1)
        self.assertEqual(len(self.fake_creates), 2)
        self.assertEqual(self.fake_network, [])

    def test_feeling_booked_journal_missing_code_file_refuses(self):
        self.write_entry({
            "status": "booked", "code": "FAKECODE1", "booked": 1,
            "totalOdds": 2.0, "generation_id": None,
            "board_fingerprint": self.FP})
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("missing code record", output)
        self.assertEqual(self.fake_creates, [])
        self.assert_invariant(before)
        # Mismatched generation subcase.
        self.write_entry({
            "status": "booked", "code": "FAKECODE1", "booked": 1,
            "totalOdds": 2.0, "generation_id": "gen-1",
            "board_fingerprint": self.FP})
        self.write_json("feeling_lucky_code.json", {
            "generation_id": "other-gen",
            "board_fingerprint": self.FP,
            "code": "FAKECODE1", "booked": 1, "totalOdds": 2.0})
        before = self.inventory()
        code, output = self.run_book()
        self.assertEqual(code, 2, output)
        self.assertIn("mismatched code record", output)
        self.assertEqual(self.fake_creates, [])
        self.assert_invariant(before)


if __name__ == "__main__":
    unittest.main()
