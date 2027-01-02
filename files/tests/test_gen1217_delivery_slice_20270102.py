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
                time.sleep(2)
        self.assertIn("whatsapp_jobs", str(ctx.exception))
        self.assertIn("timeout", str(ctx.exception))

    def test_nested_deadline_cannot_extend_outer(self):
        import delivery_deadline as dd
        # An inner budget longer than the outer remainder must
        # not replace the outer deadline.
        started = time.monotonic()
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(0.2, "outer_step"):
                with dd.deadline(5, "inner_step"):
                    time.sleep(1)
        self.assertIn("outer_step", str(ctx.exception))
        self.assertLess(time.monotonic() - started, 0.8)
        # Restoring the outer timer after the inner block must
        # subtract the time the inner block used, not hand the
        # outer step its full remaining budget again.
        started = time.monotonic()
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(0.5, "outer_step"):
                with dd.deadline(0.4, "inner_step"):
                    time.sleep(0.3)
                time.sleep(0.3)
        self.assertIn("outer_step", str(ctx.exception))
        self.assertLess(time.monotonic() - started, 0.9)

    def test_caught_inner_timeout_keeps_outer_deadline(self):
        import delivery_deadline as dd
        started = time.monotonic()
        with self.assertRaises(dd.DeliveryTimeout) as ctx:
            with dd.deadline(0.45, "outer_step"):
                try:
                    with dd.deadline(0.1, "inner_step"):
                        time.sleep(1)
                except dd.DeliveryTimeout:
                    pass
                time.sleep(1)
        self.assertIn("outer_step", str(ctx.exception))
        self.assertLess(time.monotonic() - started, 0.9)

    def test_prior_timer_restored_with_time_deducted(self):
        import signal

        import delivery_deadline as dd
        previous_handler = signal.getsignal(signal.SIGALRM)
        previous_timer = signal.getitimer(signal.ITIMER_REAL)
        signal.signal(signal.SIGALRM, lambda signum, frame: None)
        signal.setitimer(signal.ITIMER_REAL, 5.0)
        try:
            with dd.deadline(2, "inner_step"):
                time.sleep(0.2)
            remaining = signal.getitimer(signal.ITIMER_REAL)[0]
            self.assertGreater(remaining, 4.0)
            self.assertLess(remaining, 4.95)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)
            if previous_timer[0] > 0:
                signal.setitimer(
                    signal.ITIMER_REAL, previous_timer[0],
                    previous_timer[1])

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
            time.sleep(5)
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
