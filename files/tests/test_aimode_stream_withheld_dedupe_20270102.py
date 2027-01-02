"""2 January 2027 board blockers: large joined events and unsafe dedupe.

Purpose: a full day events.json is far larger than 20 MB, so the
consumed producer must stream it and keep only the identity and
expected-goals fields readback needs, never whole-load it and never
refuse it for size alone. A withheld emit made unsafe only by a fix
note must not block a later safe emit for the same failure, while a
repeated unsafe emit still deduplicates and no unsafe page stands.
Inputs: temporary run folders built in each test. Outputs: pass or
fail by name. Failure behaviour: any contract drift fails here.
"""

import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import delivery_ledger as dl  # noqa: E402
import emit_withheld  # noqa: E402
from aimode_consumed_producer import (  # noqa: E402
    derive_consumed, load_joined_events)
from aimode_owner_pipeline import tasks_from_tiers  # noqa: E402

RUN_DATE = "2027-01-02"
XG_HOME = {"xgf": 1.42, "xga": 1.10, "n": 9, "src": "google_ai",
           "kind": "proxy", "weight": 0.5, "measured": False}


def _big_events(path, wrapper=False):
    """Events file over the old 20 MB cap, one google_ai xG side."""
    blob = "x" * 120000
    rows = [{"eventId": "e1", "home": "Home FC", "away": "Away FC",
             "xg": {"home": dict(XG_HOME)}, "blob": blob}]
    rows += [{"eventId": "e%d" % index, "blob": blob}
             for index in range(2, 220)]
    payload = {"events": rows} if wrapper else rows
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    assert os.path.getsize(path) > 20000000


class TestJoinedEventsStreaming(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_large_bare_array_streams_slim_rows(self):
        _big_events(os.path.join(self.run, "events.json"))
        rows = load_joined_events(self.run)
        self.assertEqual(len(rows), 219)
        self.assertEqual(rows[0]["eventId"], "e1")
        self.assertEqual(rows[0]["xg"]["home"]["src"], "google_ai")
        # The bulky payload is dropped per fixture, so peak memory
        # is one fixture plus the slim rows, never the whole file.
        self.assertTrue(all("blob" not in row for row in rows))

    def test_large_wrapper_streams_slim_rows(self):
        _big_events(os.path.join(self.run, "events.json"),
                    wrapper=True)
        rows = load_joined_events(self.run)
        self.assertEqual(len(rows), 219)
        self.assertEqual(rows[0]["xg"]["home"]["xgf"], 1.42)

    def test_large_joined_events_prove_xg_consumed(self):
        _big_events(os.path.join(self.run, "events.json"))
        pack = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
            {"event_id": "e1", "field": "xg", "side": "home",
             "query": "q xg home"}]}]}
        tasks = tasks_from_tiers(pack)
        derived = derive_consumed(
            tasks, {"q xg home": "1.42 verbatim"},
            [{"field": "expected_goals", "eventId": "e1",
              "side": "home", "accepted": 1, "joined_bucket": 1,
              "consumed": 1}],
            joined_events=load_joined_events(self.run))
        self.assertEqual(derived["consumed"],
                         [tasks[0]["task_id"]])

    def test_truncated_large_events_refuse_by_name(self):
        path = os.path.join(self.run, "events.json")
        _big_events(path)
        with open(path, "r+b") as handle:
            handle.truncate(os.path.getsize(path) - 5000)
        with self.assertRaises(ValueError):
            load_joined_events(self.run)

    def test_absent_events_still_empty(self):
        self.assertEqual(load_joined_events(self.run), [])

    def test_malformed_wrapper_shapes_refuse(self):
        # Fresh review shapes: the old whole-file reader refused
        # each of these, so the streaming reader must refuse too.
        # A malformed file must never supply a readback row.
        row = json.dumps({"eventId": "e1",
                          "xg": {"home": dict(XG_HOME)}})
        shapes = [
            '{"events": [%s]} garbage' % row,
            '{"events": [%s], "note": }' % row,
            '{"events": [%s],}' % row,
            '{"events": {"nested": [%s]}}' % row,
            '[%s, 7, "text", null]' % row,
            '{"events": [%s], "fixtures": "nope"}' % row,
        ]
        path = os.path.join(self.run, "events.json")
        for shape in shapes:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(shape)
            with self.assertRaises(ValueError, msg=shape):
                load_joined_events(self.run)

    def test_empty_events_falls_back_to_fixtures(self):
        row = {"eventId": "e1", "xg": {"home": dict(XG_HOME)}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"events": [], "fixtures": [row]}, handle)
        rows = load_joined_events(self.run)
        self.assertEqual([r["eventId"] for r in rows], ["e1"])

    def test_wrapper_key_after_first_megabyte_reads(self):
        row = {"eventId": "e1", "xg": {"home": dict(XG_HOME)}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"pad": "x" * 1200000, "events": [row]},
                      handle)
        rows = load_joined_events(self.run)
        self.assertEqual([r["eventId"] for r in rows], ["e1"])

    def test_slimming_preserves_identity_precedence(self):
        # A present but unusable first spelling must not let the
        # fallback spelling prove consumption after slimming.
        from aimode_consumed_producer import _xg_readback_ok
        record = {"eventId": "e1", "side": "home"}
        for first in (999, True, "x" * 300):
            row = {"eventId": first, "event_id": "e1",
                   "xg": {"home": dict(XG_HOME)}}
            with open(os.path.join(self.run, "events.json"),
                      "w", encoding="utf-8") as handle:
                json.dump([row], handle)
            rows = load_joined_events(self.run)
            self.assertFalse(
                _xg_readback_ok(record, rows), repr(first))
        # A numeric identity alone still proves, as before.
        row = {"eventId": 123, "xg": {"home": dict(XG_HOME)}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            json.dump([row], handle)
        rows = load_joined_events(self.run)
        self.assertTrue(_xg_readback_ok(
            {"eventId": "123", "side": "home"}, rows))

    def test_slimming_preserves_source_precedence(self):
        from aimode_consumed_producer import _xg_readback_ok
        record = {"eventId": "e1", "side": "home"}
        for src in ("x" * 65, ["google_ai"], {"a": 1}):
            block = dict(XG_HOME, src=src, source="google_ai")
            row = {"eventId": "e1", "xg": {"home": block}}
            with open(os.path.join(self.run, "events.json"),
                      "w", encoding="utf-8") as handle:
                json.dump([row], handle)
            rows = load_joined_events(self.run)
            self.assertFalse(
                _xg_readback_ok(record, rows), repr(src))

    def test_large_wrapper_member_is_skipped_not_held(self):
        import tracemalloc
        row = {"eventId": "e1", "xg": {"home": dict(XG_HOME)}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"pad": "x" * 30000000, "events": [row]},
                      handle)
        tracemalloc.start()
        try:
            rows = load_joined_events(self.run)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual([r["eventId"] for r in rows], ["e1"])
        self.assertLess(peak, 20000000)

    def test_skipped_member_many_small_strings_stays_fast(self):
        # A skipped member of many tiny strings must not copy the
        # remaining buffer per string: 300k tiny strings beside
        # one honest row read in well under the old slicing cost.
        import time
        row = {"eventId": "e1", "xg": {"home": dict(XG_HOME)}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            handle.write('{"pad": [')
            handle.write(",".join(['"a"'] * 300000))
            handle.write('], "events": [')
            json.dump(row, handle)
            handle.write("]}")
        start = time.monotonic()
        rows = load_joined_events(self.run)
        elapsed = time.monotonic() - start
        self.assertEqual([r["eventId"] for r in rows], ["e1"])
        # Bound widened 2.0 to 5.0 seconds on 2 Jan 2027: clean
        # runs measure 0.70 to 0.86 seconds, but a parallel suite
        # on the shared box measured 2.309 seconds and failed a
        # correct reader. Five seconds still catches the
        # quadratic buffer-copy regression this test guards,
        # which costs orders of magnitude more on 300k strings,
        # while leaving headroom for a loaded machine.
        self.assertLess(elapsed, 5.0)

    def test_null_events_falls_back_to_fixtures(self):
        row = {"eventId": "e1", "xg": {"home": dict(XG_HOME)}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"events": None, "fixtures": [row]},
                      handle)
        rows = load_joined_events(self.run)
        self.assertEqual([r["eventId"] for r in rows], ["e1"])

    def test_sentinel_identity_never_proves_consumption(self):
        # The dropped-identity marker must not be matchable text.
        from aimode_consumed_producer import _xg_readback_ok
        for first in (["e1"], "x" * 5000):
            row = {"eventId": first,
                   "xg": {"home": dict(XG_HOME)}}
            with open(os.path.join(self.run, "events.json"),
                      "w", encoding="utf-8") as handle:
                json.dump([row], handle)
            rows = load_joined_events(self.run)
            marker = rows[0].get("eventId")
            self.assertFalse(_xg_readback_ok(
                {"eventId": str(marker), "side": "home"}, rows))
            self.assertFalse(_xg_readback_ok(
                {"eventId": marker, "side": "home"}, rows))

    def test_malformed_large_file_refuses_bounded_memory(self):
        import tracemalloc
        path = os.path.join(self.run, "events.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('[{"eventId": "e1", BROKEN')
            chunk = "x" * 1000000
            for _ in range(80):
                handle.write(chunk)
            handle.write("}]")
        tracemalloc.start()
        try:
            with self.assertRaises(ValueError):
                load_joined_events(self.run)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 90000000)

    def test_falsy_events_and_nan_member_fall_back(self):
        row = {"eventId": "e1", "xg": {"home": dict(XG_HOME)}}
        path = os.path.join(self.run, "events.json")
        for shape in ('{"events": false, "fixtures": [%s]}',
                      '{"events": 0, "fixtures": [%s]}',
                      '{"events": "", "fixtures": [%s]}',
                      '{"pad": NaN, "events": [%s]}'):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(shape % json.dumps(row))
            rows = load_joined_events(self.run)
            self.assertEqual(
                [r["eventId"] for r in rows], ["e1"], shape)

    def test_bulky_xg_payload_is_slimmed(self):
        row = {"eventId": "e1",
               "xg": {"home": dict(XG_HOME, blob="x" * 100000),
                      "away": {"blob": "y" * 100000}}}
        with open(os.path.join(self.run, "events.json"), "w",
                  encoding="utf-8") as handle:
            json.dump([row], handle)
        rows = load_joined_events(self.run)
        self.assertNotIn("blob", rows[0]["xg"]["home"])
        self.assertEqual(rows[0]["xg"]["home"]["src"],
                         "google_ai")


def _checklist(items):
    fp = {key: {"file": key + ".json",
                "sha256": hashlib.sha256(body).hexdigest()}
          for key, body in (("verdicts", b"[]"),
                            ("slips", b"{}"))}
    return {"run_dir": RUN_DATE, "version": "2",
            "validator_exit": 0, "board_fingerprint": fp,
            "summary": {"PASS": 1, "FAIL": 1, "WARN": 0,
                        "N/A": 0, "PENDING": 0},
            "items": items}


class TestUnsafeDedupeSafeReemit(unittest.TestCase):
    def _run_dir(self):
        folder = tempfile.mkdtemp(prefix="withheld_dedupe_")
        for name, body in (("verdicts.json", "[]"),
                           ("slips.json", "{}")):
            with open(os.path.join(folder, name), "w") as handle:
                handle.write(body)
        item = {"id": "aimode-gate", "stage": "B",
                "title": "AI Mode gate", "rule": "Gate rule",
                "blocking": True, "status": "FAIL",
                "evidence": "Census mismatch named."}
        with open(os.path.join(folder, "checklist.json"),
                  "w") as handle:
            json.dump(_checklist([item]), handle)
        dl.init_ledger(os.path.join(folder, "ledger.json"))
        return folder

    def _emit(self, folder, *extra):
        return emit_withheld.main(
            [folder, "--run-date", RUN_DATE, "--ledger",
             os.path.join(folder, "ledger.json"), *extra])

    def _event(self, folder):
        with open(os.path.join(
                folder, "withheld_%s.json" % RUN_DATE)) as handle:
            return json.load(handle)

    def test_safe_reemit_after_unsafe_fix_note_produces_page(self):
        folder = self._run_dir()
        # Six-letter plain words in the fix note make this emit
        # unsafe, so no page stands and the event is the unsafe
        # escalation record.
        self.assertEqual(self._emit(
            folder, "--fix-note",
            "banana repair underway for census stream"), 3)
        self.assertFalse(os.path.exists(
            os.path.join(folder, "withheld.html")))
        self.assertEqual(self._event(folder)["event_type"],
                         "WITHHELD_PAGE_UNSAFE")
        # The same failure with no fix note renders safely, so the
        # unsafe dedupe must not refuse it as already emitted.
        self.assertEqual(self._emit(folder), 0)
        page_path = os.path.join(folder, "withheld.html")
        self.assertTrue(os.path.isfile(page_path))
        event = self._event(folder)
        self.assertEqual(event["event_type"], "WITHHELD")
        with open(page_path, "rb") as handle:
            self.assertEqual(
                event["page_sha256"],
                hashlib.sha256(handle.read()).hexdigest())
        # And the safe page then deduplicates as before.
        self.assertEqual(self._emit(folder), 4)

    def test_repeated_unsafe_emit_still_deduplicates(self):
        folder = self._run_dir()
        note = ("--fix-note", "banana repair underway")
        self.assertEqual(self._emit(folder, *note), 3)
        event_path = os.path.join(
            folder, "withheld_%s.json" % RUN_DATE)
        with open(event_path, "rb") as handle:
            before = handle.read()
        self.assertEqual(self._emit(folder, *note), 4)
        with open(event_path, "rb") as handle:
            self.assertEqual(handle.read(), before)
        self.assertFalse(os.path.exists(
            os.path.join(folder, "withheld.html")))


if __name__ == "__main__":
    unittest.main()
