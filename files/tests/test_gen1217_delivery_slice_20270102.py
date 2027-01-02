"""Gen1217 slice D: phantom, snapshot stamp, delivery hangs.

2 Jan 2027 board: eight sr:match:1111111142104xx placeholder
fixtures reached verdicts and slips, selections carried no
odds_snapshot_id with odds spanning 14.3 hours, and the Telegram
withheld send, WhatsApp job creation and checklist restart all
hung with empty logs and no ledger record. These tests pin the
fixes: placeholders drop at acquisition and batch split as a named
exclusion, a fresh acquisition snapshot identity reaches verdicts
(and slip legs already copy it), and every delivery step runs
under a named deadline whose timeout is recorded ambiguous so a
retry can never duplicate a send.
"""
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)


def _src(name):
    with open(os.path.join(FILES, name), encoding="utf-8") as fh:
        return fh.read()


# Waits and elapsed reads that a same-worker leak cannot fake.
# Other suite tests replace time.sleep on the shared stdlib
# module and patch time.monotonic globally. When either leaked
# into this module in a local full-suite run, all five timing
# tests below failed together in a fraction of a second: every
# sleep returned at once, no deadline fired, and the prior
# timer came back with almost its full budget. A clean run and
# a run under 32 CPU hogs both passed, and a stopped process
# still raised on resume, so load alone never explained the
# two tests with no elapsed bound. Event.wait waits in real
# time whatever time.sleep now points at, and clock_gettime
# reads the real monotonic clock whatever time.monotonic now
# points at.
def _wait(seconds):
    threading.Event().wait(seconds)


def _now():
    return time.clock_gettime(time.CLOCK_MONOTONIC)


class PhantomDropTest(unittest.TestCase):
    def test_priced_placeholder_excluded_named_at_split(self):
        import main_split_batches as msb
        priced = [{"name": "1X2",
                   "outcomes": {"Home": 2.75, "Draw": 3.9,
                                "Away": 2.1}}]
        fixtures = [
            {"eventId": "sr:match:111111114210410",
             "home": "Brightlingsea Regent",
             "away": "Felixstowe & Walton United",
             "league": "England Isthmian League North Division",
             "ko": "2027-01-02T15:00:00+01:00",
             "listing_markets": priced,
             "placeholder_markets_bind": True,
             "placeholder_bindable_markets": 9},
            {"eventId": "sr:match:73062486", "home": "A",
             "away": "B", "league": "L",
             "ko": "2027-01-02T15:00:00+01:00"},
        ]
        batches, excluded = msb.split_batches(fixtures)
        batched = [f["eventId"] for b in batches for f in b]
        self.assertEqual(batched, ["sr:match:73062486"])
        self.assertEqual(
            [(e["eventId"], e["reason_code"]) for e in excluded],
            [("sr:match:111111114210410", "phantom_11111111")])

    def test_acquire_drops_placeholder_unconditionally(self):
        src = _src("acquire.py")
        self.assertIn("phantom_11111111", src)
        # The bindable-market exception is what let the eight
        # gen1217 placeholders through; it must be gone from the
        # acquisition drop condition.
        self.assertNotIn(
            "and not _placeholder_bindable(r)", src)


class SnapshotStampTest(unittest.TestCase):
    def test_acquire_stamps_snapshot_identity(self):
        src = _src("acquire.py")
        self.assertIn("ODDS_SNAPSHOT_ID", src)
        self.assertIn('"snapshot_id": ODDS_SNAPSHOT_ID', src)
        self.assertIn('"odds_snapshot_id"', src)

    def test_merge_propagates_snapshot_from_event(self):
        import goat_merge
        verdict = {"eventId": "sr:match:73062486",
                   "verdict": "SELECTION"}
        event = {"eventId": "sr:match:73062486",
                 "odds": {"retrieved_at": "2027-01-02T11:20:15Z",
                          "snapshot_id": "snap-test-1",
                          "snapshot_captured_at":
                              "2027-01-02T11:00:00Z"}}
        goat_merge.propagate_story_data(
            [verdict], {}, {"sr:match:73062486": event})
        self.assertEqual(verdict.get("odds_snapshot_id"),
                         "snap-test-1")
        self.assertEqual(verdict.get("odds_retrieved_at"),
                         "2027-01-02T11:20:15Z")

    def test_merge_never_borrows_snapshot_for_other_price(self):
        import goat_merge
        verdict = {"eventId": "sr:match:73062486",
                   "verdict": "SELECTION",
                   "odds_retrieved_at": "2027-01-01T21:00:58Z"}
        event = {"eventId": "sr:match:73062486",
                 "odds": {"retrieved_at": "2027-01-02T11:20:15Z",
                          "snapshot_id": "snap-test-1",
                          "snapshot_captured_at":
                              "2027-01-02T11:00:00Z"}}
        goat_merge.propagate_story_data(
            [verdict], {}, {"sr:match:73062486": event})
        self.assertNotEqual(verdict.get("odds_snapshot_id"),
                            "snap-test-1")

    def test_data_honesty_stamps_snapshot_on_inventory_check(self):
        import data_honesty
        verdict = {"eventId": "sr:match:73062486",
                   "verdict": "SELECTION", "market": "1X2",
                   "outcome": "Home", "specifier": "",
                   "odds": 2.75}
        event = {"eventId": "sr:match:73062486",
                 "odds": {"retrieved_at": "2027-01-02T11:20:15Z",
                          "snapshot_id": "snap-test-1",
                          "snapshot_captured_at":
                              "2027-01-02T11:00:00Z",
                          "markets": [{"name": "1X2",
                                       "specifier": "",
                                       "outcomes": {"Home": 2.75}}]}}
        data_honesty.reconcile(verdict, event=event)
        self.assertEqual(verdict.get("odds_snapshot_id"),
                         "snap-test-1")
        self.assertEqual(
            (verdict.get("odds_check") or {}).get("snapshot_id"),
            "snap-test-1")


class DeliveryDeadlineTest(unittest.TestCase):
    def test_deadline_raises_named_timeout(self):
        import delivery_deadline as dd
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(0.05, "whatsapp_jobs"):
                _wait(2)
        self.assertIn("whatsapp_jobs", str(ctx.exception))
        self.assertIn("timeout", str(ctx.exception))

    def test_nested_deadline_cannot_extend_outer(self):
        import delivery_deadline as dd
        # An inner budget longer than the outer remainder must
        # not replace the outer deadline.
        # The wait is ten seconds and the bound is five: a
        # correct outer deadline fires at 0.2 seconds with
        # seconds of scheduling slack, while a broken inner
        # deadline that replaced it would only surface when
        # the ten second wait ended. A bound a few tenths
        # above the budget failed under ordinary suite load
        # without proving anything extra.
        started = _now()
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(0.2, "outer_step"):
                with dd.deadline(5, "inner_step"):
                    _wait(10)
        self.assertIn("outer_step", str(ctx.exception))
        self.assertLess(_now() - started, 5)
        # Restoring the outer timer after the inner block must
        # subtract the time the inner block used, not hand the
        # outer step its full remaining budget again.
        # Scaled up for the same reason. Correct behaviour
        # fires the outer deadline at 3 seconds. Handing the
        # outer step its full remaining budget again after
        # the inner block would fire at about 4.2 seconds.
        # The bound sits between the two, and the inner wait
        # leaves over a second of margin before either the
        # inner or the outer budget expires, so a scheduling
        # delay cannot turn this into an inner timeout.
        started = _now()
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(3, "outer_step"):
                with dd.deadline(2.4, "inner_step"):
                    _wait(1.2)
                _wait(10)
        self.assertIn("outer_step", str(ctx.exception))
        self.assertLess(_now() - started, 3.6)

    def test_caught_inner_timeout_keeps_outer_deadline(self):
        import delivery_deadline as dd
        started = _now()
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(0.45, "outer_step"):
                try:
                    with dd.deadline(0.1, "inner_step"):
                        _wait(10)
                except dd.DeliveryTimeout:
                    pass
                _wait(10)
        self.assertIn("outer_step", str(ctx.exception))
        # Correct: outer fires at 0.45 seconds. Broken, with
        # the caught inner timeout clearing the outer timer:
        # only the end of the ten second wait surfaces it.
        self.assertLess(_now() - started, 5)

    def test_prior_timer_restored_with_time_deducted(self):
        import signal

        import delivery_deadline as dd
        previous_handler = signal.getsignal(signal.SIGALRM)
        previous_timer = signal.getitimer(signal.ITIMER_REAL)
        signal.signal(signal.SIGALRM, lambda signum, frame: None)
        # Bracket the remaining time between two real clock
        # reads instead of asserting a fixed window. The
        # relation remaining = budget - elapsed holds however
        # long the process was delayed, while a fixed window
        # failed whenever the delay passed a second and also
        # when a leaked instant sleep made the elapsed time
        # near zero. Budgets are large so the deadline itself
        # cannot fire during the short wait under load.
        budget = 30.0
        armed_at = _now()
        signal.setitimer(signal.ITIMER_REAL, budget)
        try:
            with dd.deadline(20, "inner_step"):
                _wait(0.2)
            before = _now()
            remaining = signal.getitimer(signal.ITIMER_REAL)[0]
            after = _now()
            self.assertLessEqual(
                remaining, budget - (before - armed_at) + 0.05)
            self.assertGreaterEqual(
                remaining, budget - (after - armed_at) - 0.05)
            # The wait inside really elapsed, so the timer was
            # not handed back in full.
            self.assertLess(remaining, budget - 0.1)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)
            if previous_timer[0] > 0:
                signal.setitimer(
                    signal.ITIMER_REAL, previous_timer[0],
                    previous_timer[1])

    def test_deadline_ignores_patched_sleep_and_monotonic(self):
        # The exact local full-suite signature: a same-worker
        # leak replaced time.sleep with an instant return and
        # froze time.monotonic, and every timing test failed
        # together. The deadline reads its clock directly
        # and this wait is real, so the timeout still fires.
        import delivery_deadline as dd
        real_sleep = time.sleep
        real_monotonic = time.monotonic
        time.sleep = lambda seconds: None
        time.monotonic = lambda: 1000.0
        try:
            with self.assertRaises(dd.DeliveryTimeout) as ctx:
                with dd.deadline(0.05, "whatsapp_jobs"):
                    _wait(2)
        finally:
            time.sleep = real_sleep
            time.monotonic = real_monotonic
        self.assertIn("whatsapp_jobs", str(ctx.exception))

    def test_late_completion_raises_even_if_signal_blocked(self):
        # A block that returns after its budget is a timeout
        # even when the handler never ran inside it. Blocking
        # SIGALRM proves the exit check, not the handler.
        import signal

        import delivery_deadline as dd
        previous_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, lambda signum, frame: None)
        signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGALRM])
        try:
            with self.assertRaises(dd.DeliveryTimeout) as ctx:
                with dd.deadline(0.05, "blocked_step"):
                    _wait(0.2)
            self.assertIn("blocked_step", str(ctx.exception))
        finally:
            # Deliver the pending signal to the harmless
            # handler above, then restore what was there.
            signal.pthread_sigmask(
                signal.SIG_UNBLOCK, [signal.SIGALRM])
            signal.signal(signal.SIGALRM, previous_handler)

    def test_invalid_budgets_refuse_before_ledger_intent(self):
        import delivery_ledger as dl
        import send_telegram as st
        calls = []

        def ok_api(method, payload):
            calls.append(method)
            return {"message_id": 7}

        original = st.api_post_json
        st.api_post_json = ok_api
        try:
            for budget in (0, -1, float("nan"), float("inf"),
                           True, "soon"):
                with tempfile.TemporaryDirectory() as tmp:
                    ledger = os.path.join(tmp, "ledger.json")
                    with open(ledger, "w", encoding="utf-8") as fh:
                        json.dump({"version": 1, "entries": {},
                                   "notices": []}, fh)
                    text_path = os.path.join(
                        tmp, "telegram_withheld_message.txt")
                    with open(text_path, "w",
                              encoding="utf-8") as fh:
                        fh.write("WITHHELD: board withheld, fix "
                                 "underway.\n")
                    args = types.SimpleNamespace(
                        chat_id="123", run_date="2027-01-02",
                        artifact="withheld_text", file=text_path,
                        allow_picks_text=False, ledger=ledger,
                        ledger_override=None,
                        reply_markup_file=None, run_dir=tmp,
                        cosmetic_disclosure=None,
                        timeout_seconds=budget)
                    with self.assertRaises(
                            st.TelegramError, msg=repr(budget)):
                        st.cmd_send_text(args)
                    # Nothing was sent and no intent or ambiguous
                    # entry may block a corrected retry. Zero in
                    # particular must never become the default.
                    self.assertEqual(
                        dl.load_ledger(ledger)["entries"], {},
                        repr(budget))
            self.assertEqual(calls, [])
        finally:
            st.api_post_json = original

    def test_invalid_document_budget_refuses_before_intent(self):
        import delivery_ledger as dl
        import send_telegram as st
        calls = []
        original = st.api_post_multipart
        st.api_post_multipart = lambda method, fields: \
            calls.append(method) or {"message_id": 7}
        try:
            for budget in (0, -2):
                with tempfile.TemporaryDirectory() as tmp:
                    ledger = os.path.join(tmp, "ledger.json")
                    with open(ledger, "w", encoding="utf-8") as fh:
                        json.dump({"version": 1, "entries": {},
                                   "notices": []}, fh)
                    doc_path = os.path.join(tmp, "report.html")
                    with open(doc_path, "w",
                              encoding="utf-8") as fh:
                        fh.write("<p>board</p>\n")
                    args = types.SimpleNamespace(
                        chat_id="123", run_date="2027-01-02",
                        artifact="report.html", file=doc_path,
                        caption="", ledger=ledger,
                        ledger_override=None, run_dir=tmp,
                        cosmetic_disclosure=None,
                        timeout_seconds=budget)
                    with self.assertRaises(st.TelegramError):
                        st.cmd_send_document(args)
                    self.assertEqual(
                        dl.load_ledger(ledger)["entries"], {})
            self.assertEqual(calls, [])
        finally:
            st.api_post_multipart = original

    def test_whatsapp_and_checklist_carry_deadlines(self):
        self.assertIn("delivery_deadline",
                      _src("create_whatsapp_jobs.py"))
        self.assertIn("--timeout-seconds",
                      _src("create_whatsapp_jobs.py"))
        self.assertIn("delivery_deadline",
                      _src("run_checklist.py"))
        self.assertIn("--timeout-seconds",
                      _src("run_checklist.py"))

    def test_telegram_timeout_ledgers_ambiguous_no_duplicate(self):
        import delivery_ledger as dl
        import send_telegram as st
        calls = []

        def hanging_api(method, payload):
            calls.append(method)
            _wait(10)
            return {"message_id": 1}

        original = st.api_post_json
        st.api_post_json = hanging_api
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                with open(ledger, "w", encoding="utf-8") as fh:
                    json.dump({"version": 1, "entries": {},
                               "notices": []}, fh)
                text_path = os.path.join(
                    tmp, "telegram_withheld_message.txt")
                with open(text_path, "w", encoding="utf-8") as fh:
                    fh.write("WITHHELD: board withheld, fix "
                             "underway.\n")
                args = types.SimpleNamespace(
                    chat_id="123", run_date="2027-01-02",
                    artifact="withheld_text", file=text_path,
                    allow_picks_text=False, ledger=ledger,
                    ledger_override=None, reply_markup_file=None,
                    run_dir=tmp, cosmetic_disclosure=None,
                    timeout_seconds=0.2)
                with self.assertRaises(st.TelegramError) as ctx:
                    st.cmd_send_text(args)
                self.assertIn("timeout", str(ctx.exception))
                entries = dl.load_ledger(ledger)["entries"]
                self.assertEqual(len(entries), 1)
                entry = next(iter(entries.values()))
                self.assertEqual(entry["status"], dl.AMBIGUOUS)
                # A retry is refused before any network call, so
                # the ambiguous send can never duplicate.
                with self.assertRaises(st.TelegramError):
                    st.cmd_send_text(args)
                self.assertEqual(len(calls), 1)
        finally:
            st.api_post_json = original


if __name__ == "__main__":
    unittest.main()
