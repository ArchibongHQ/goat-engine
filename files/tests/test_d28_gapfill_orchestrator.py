#!/usr/bin/env python3
"""D-28 gap-fill orchestrator (10 Dec 2026): per-step reporting, summary
file, partial flag, and a chain that never blocks on a missing step.

Decision D-28 (Peter adopted 10 Dec 2026 ~15:55 WAT): adopt the gap-fill
orchestrator pattern — report each enrichment step by name, with a summary
file and a partial flag when steps are missing; never block the chain on a
missing step. Adopt the pattern, not the sources.

What this pins:
- A run whose fetch step hits a throttle storm still completes: the
  second throttle trigger records the step as failed (throttle_aborted)
  and returns the partial results instead of raising SystemExit(3).
- Every enrichment step reports by name in enrichment_summary.json
  (early_enrichment_summary.json for the early enricher) with a status
  (ok/partial/missing/failed); the top-level `partial` flag is true when
  any step is not ok, and `missing_steps` names the steps that produced
  nothing.
- A slate-wide F-230 absence is recorded in the summary (partial step,
  family named) instead of failing the run; the gate still blocks
  analysis (see tests.test_f225_f230_enrichment).
- The gate attaches the summary's missing_steps / partial flag to its
  record on both PASS and BLOCKED, without changing any gate check.

The enrichers are scripts (importing one would run the whole
enrichment), so the behavioural tests exec the pure functions out of the
source with ast, the same pattern as tests.test_f225_f230_enrichment.

Run targeted only (the coordinator runs the full suite serialized):
    cd files && python3 -m unittest tests.test_d28_gapfill_orchestrator -v
"""
import ast
import importlib.util
import io
import json
import os
import tempfile
import threading
import time as _real_time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENRICH = os.path.join(STAGE, "enrich_v2.py")
EARLY_ENRICH = os.path.join(STAGE, "early_enrich_v2.py")
GATE = os.path.join(STAGE, "gate_enrichment_v2.py")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _extract(path, names, extra=None):
    """Exec named top-level functions out of a script's source into a
    fresh namespace (with `extra` globals pre-seeded)."""
    tree = ast.parse(_read(path))
    nodes = [n for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name in names]
    found = {n.name for n in nodes}
    missing = set(names) - found
    if missing:
        raise AssertionError("%s: functions not found: %s"
                             % (os.path.basename(path), sorted(missing)))
    ns = dict(extra or {})
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), ns)
    return ns


class _FakeTime:
    """time replacement for _parallel_collect: sleep is a no-op that
    records its argument (the 30 s backoff must still be requested),
    time() delegates to the real clock."""

    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def time(self):
        return _real_time.time()


def _collect_namespace():
    """Namespace for _parallel_collect: real executor, fake time, a
    fresh throttle counter under a real lock."""
    fake_time = _FakeTime()
    ns = _extract(ENRICH, ["_parallel_collect", "_throttle_count",
                            "_note_throttle", "_item_key"], extra={
        "threading": threading,
        "time": fake_time,
        "ThreadPoolExecutor": ThreadPoolExecutor,
        "WORKERS": 2,
        "throttle": {"gismo_429_503": 0, "livescore_429_403_5xx": 0,
                     "retry_after": []},
        "_throttle_lock": threading.Lock(),
    })
    ns["_fake_time"] = fake_time
    return ns


def _make_one(note_throttle, fail_keys):
    """A fetch worker: ids in fail_keys throttle-fail (and note the
    throttle, as the real fetch_json does); the rest succeed."""
    def one(item):
        c = {"fetched": 0, "cache_hit": 0, "failed": 0}
        if item in fail_keys:
            note_throttle("gismo_429_503")
            c["failed"] += 1
            return (item, None, c)
        c["fetched"] += 1
        return (item, {"ok": item}, c)
    return one


class TestThrottleAbortReturnsPartial(unittest.TestCase):
    """The chain never blocks on a missing step: the second throttle
    trigger returns partial results instead of aborting the run."""

    def test_all_throttle_fail_returns_partial_not_systemexit(self):
        ns = _collect_namespace()
        counters = {"fetched": 0, "cache_hit": 0, "failed": 0}
        items = list(range(10))
        with redirect_stdout(io.StringIO()):
            out = ns["_parallel_collect"](
                "stats", items, _make_one(ns["_note_throttle"], set(items)),
                counters, "gismo_429_503", len(items))
        self.assertIsInstance(out, dict)
        self.assertEqual(sorted(out), items)  # every id attempted once
        self.assertTrue(counters.get("throttle_aborted"))
        # Each id contributes exactly one final outcome.
        self.assertEqual(counters["fetched"] + counters["cache_hit"]
                         + counters["failed"], len(items))
        # First trigger still halves workers and backs off 30 s before
        # the retry; only the second trigger gives up (by returning).
        self.assertEqual(ns["_fake_time"].sleeps, [30])

    def test_some_succeed_partial_out_returned(self):
        ns = _collect_namespace()
        counters = {"fetched": 0, "cache_hit": 0, "failed": 0}
        items = list(range(10))
        fail = {7, 8, 9}
        with redirect_stdout(io.StringIO()):
            out = ns["_parallel_collect"](
                "stats", items, _make_one(ns["_note_throttle"], fail),
                counters, "gismo_429_503", len(items))
        self.assertEqual(sorted(k for k, v in out.items() if v is not None),
                         [0, 1, 2, 3, 4, 5, 6])
        self.assertTrue(counters.get("throttle_aborted"))
        self.assertEqual(counters["fetched"], 7)
        self.assertEqual(counters["failed"], 3)
        self.assertEqual(counters["fetched"] + counters["cache_hit"]
                         + counters["failed"], len(items))

    def test_clean_run_unchanged(self):
        ns = _collect_namespace()
        counters = {"fetched": 0, "cache_hit": 0, "failed": 0}
        items = list(range(10))
        with redirect_stdout(io.StringIO()):
            out = ns["_parallel_collect"](
                "stats", items, _make_one(ns["_note_throttle"], set()),
                counters, "gismo_429_503", len(items))
        self.assertEqual(sorted(out), items)
        self.assertEqual(counters["fetched"], 10)
        self.assertEqual(counters["failed"], 0)
        self.assertNotIn("throttle_aborted", counters)
        self.assertEqual(ns["_fake_time"].sleeps, [])


class TestStepRecordHelpers(unittest.TestCase):
    """_step_begin/_step_end produce the per-step records the summary
    is built from."""

    def _step_ns(self, path):
        fake_time = _FakeTime()
        return _extract(path, ["_step_begin", "_step_end"], extra={
            "time": fake_time,
            "_step_records": {},
            "_step_started_at": {},
        })

    def test_record_shape(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                ns = self._step_ns(path)
                ns["_step_begin"]("match_statistics")
                rec = ns["_step_end"](
                    "match_statistics", "partial",
                    detail={"fetched": 8, "failed": 2, "needed": 10},
                    note_text="2 of 10 failed")
                self.assertEqual(rec["name"], "match_statistics")
                self.assertEqual(rec["status"], "partial")
                self.assertIn("duration_ms", rec)
                self.assertGreaterEqual(rec["duration_ms"], 0)
                self.assertEqual(rec["detail"]["failed"], 2)
                self.assertEqual(rec["note"], "2 of 10 failed")
                self.assertIs(ns["_step_records"]["match_statistics"], rec)

    def test_no_note_means_no_note_key(self):
        ns = self._step_ns(ENRICH)
        ns["_step_begin"]("coverage")
        rec = ns["_step_end"]("coverage", "ok",
                              detail={"families": 40})
        self.assertNotIn("note", rec)


class TestFetchStepStatus(unittest.TestCase):
    """The status rule for a fetch step, from its counters."""

    def test_status_rules(self):
        ns = _extract(ENRICH, ["_fetch_step_status"])
        fn = ns["_fetch_step_status"]
        self.assertEqual(fn({"failed": 0}, 10), "ok")
        self.assertEqual(fn({"failed": 3}, 10), "partial")
        self.assertEqual(fn({"failed": 10}, 10), "missing")
        self.assertEqual(fn({"failed": 0}, 0), "ok")  # nothing to fetch
        self.assertEqual(fn({"failed": 0, "throttle_aborted": True}, 10),
                         "failed")
        # A throttled step is failed even when some ids succeeded.
        self.assertEqual(fn({"fetched": 6, "failed": 4,
                             "throttle_aborted": True}, 10), "failed")


class TestBuildEnrichmentSummary(unittest.TestCase):
    """The pure summary builder: partial flag + missing_steps."""

    def _summary(self, path, steps):
        ns = _extract(path, ["build_enrichment_summary"])
        return ns["build_enrichment_summary"](
            "2026-12-10", "2026-12-10T04:00:00Z", steps)

    def _steps(self, statuses):
        return [{"name": name, "status": status, "duration_ms": 1}
                for name, status in statuses]

    def test_all_ok_not_partial(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                s = self._summary(path, self._steps([
                    ("match_statistics", "ok"), ("match_timeline", "ok"),
                    ("coverage", "ok")]))
                self.assertFalse(s["partial"])
                self.assertEqual(s["missing_steps"], [])
                self.assertEqual(s["run"], "2026-12-10")

    def test_partial_step_sets_partial_flag_but_is_not_missing(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                s = self._summary(path, self._steps([
                    ("match_statistics", "partial"),
                    ("match_timeline", "ok")]))
                self.assertTrue(s["partial"])
                # A partial step produced something, so it is not missing.
                self.assertEqual(s["missing_steps"], [])

    def test_missing_and_failed_steps_are_named(self):
        s = self._summary(ENRICH, self._steps([
            ("match_statistics", "ok"),
            ("match_timeline", "missing"),
            ("lastxextended", "ok"),
            ("livescore", "failed"),
            ("sportlist_validation", "ok"),
            ("enrichment_standard", "ok"),
            ("coverage", "ok")]))
        self.assertTrue(s["partial"])
        self.assertEqual(s["missing_steps"], ["match_timeline", "livescore"])

    def test_empty_steps(self):
        s = self._summary(ENRICH, [])
        self.assertFalse(s["partial"])
        self.assertEqual(s["missing_steps"], [])


class TestSourceStructure(unittest.TestCase):
    """The wiring is present in both enrichers and the gate."""

    def test_main_enricher_writes_summary_and_never_raises(self):
        source = _read(ENRICH)
        self.assertIn("enrichment_summary.json", source)
        self.assertIn("throttle_aborted", source)
        self.assertIn("STEP_ORDER", source)
        self.assertNotIn("raise SystemExit", source)
        self.assertIn('atomic_write(os.path.join(WORK, "enrichment_summary.json")',
                      source)

    def test_early_enricher_writes_summary_and_never_raises(self):
        source = _read(EARLY_ENRICH)
        self.assertIn("early_enrichment_summary.json", source)
        self.assertNotIn("raise SystemExit", source)
        self.assertIn('atomic_write(os.path.join(WORK, "early_enrichment_summary.json")',
                      source)

    def test_every_step_in_step_order_is_wrapped(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                source = _read(path)
                tree = ast.parse(source)
                order = next(
                    n for n in tree.body
                    if isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", "") == "STEP_ORDER")
                names = [e.value for e in order.value.elts]
                self.assertTrue(names, "STEP_ORDER is empty")
                for name in names:
                    self.assertIn('_step_begin("%s")' % name, source,
                                  "step %s has no _step_begin" % name)
                    self.assertIn('_step_end("%s"' % name, source,
                                  "step %s has no _step_end" % name)

    def test_gate_reads_summary(self):
        source = _read(GATE)
        self.assertIn("load_enrichment_summary", source)
        self.assertIn('"missing_steps"', source)
        self.assertIn('"enrichment_partial"', source)
        # No gate check became advisory: the checks still return False.
        self.assertIn("return False, results, results[-1]", source)


def _load_gate():
    spec = importlib.util.spec_from_file_location(
        "gate_enrichment_v2_d28_test", GATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestGateSummaryWiring(unittest.TestCase):
    """The gate attaches the summary to its record on PASS and BLOCKED
    without changing any gate outcome."""

    def test_load_missing_file_is_empty(self):
        mod = _load_gate()
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(mod.load_enrichment_summary(d), {})

    def test_load_valid_summary(self):
        mod = _load_gate()
        summary = {"run": "2026-12-10", "partial": True,
                   "missing_steps": ["livescore"], "steps": []}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "enrichment_summary.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(summary, fh)
            self.assertEqual(mod.load_enrichment_summary(d), summary)

    def test_load_unparseable_or_wrong_shape_is_empty(self):
        mod = _load_gate()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "enrichment_summary.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            self.assertEqual(mod.load_enrichment_summary(d), {})
            with open(path, "w", encoding="utf-8") as fh:
                json.dump([1, 2, 3], fh)
            self.assertEqual(mod.load_enrichment_summary(d), {})

    def test_write_record_carries_summary_fields(self):
        mod = _load_gate()
        with tempfile.TemporaryDirectory() as d:
            mod._write_record(d, "2026-12-10", True, [], None,
                              {"partial": True,
                               "missing_steps": ["livescore"]})
            with open(os.path.join(d, "gate_enrichment_v2_2026-12-10.json"),
                      encoding="utf-8") as fh:
                record = json.load(fh)
            self.assertEqual(record["status"], "PASS")
            self.assertTrue(record["enrichment_partial"])
            self.assertEqual(record["missing_steps"], ["livescore"])

    def test_write_record_without_summary_is_explicit(self):
        mod = _load_gate()
        with tempfile.TemporaryDirectory() as d:
            mod._write_record(d, "2026-12-10", False,
                              [{"check": "x", "passed": False,
                                "detail": "y"}],
                              {"check": "x", "detail": "y"})
            with open(os.path.join(d, "gate_enrichment_v2_2026-12-10.json"),
                      encoding="utf-8") as fh:
                record = json.load(fh)
            self.assertEqual(record["status"], "BLOCKED")
            self.assertEqual(record["missing_steps"], [])
            # null = no enrichment_summary.json was present (older run).
            self.assertIsNone(record["enrichment_partial"])


if __name__ == "__main__":
    unittest.main()
