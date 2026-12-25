#!/usr/bin/env python3
"""Lane 219: internally pinned paired test for Phase 5 flag dispatch.

The suite runner strips GOAT_PHASE5_VERIFIER_FOLDIN before discovery,
so flag-on behaviour is proven only where a test pins the flag itself.
Before this file, the flag audit found zero pinned references for
Phase 5: every test mention was a name in a rollout flag list, and
test_phase5_verifier_foldin.py exercises the phase5_checks mechanism
directly without ever turning the flag on. The dispatch branch in
engine_selfcheck.main was therefore unproven in both directions.

This paired test runs the same argv through engine_selfcheck.main
twice, once with the flag absent and once with the flag pinned on
inside the test, with the goal verifier module replaced by a fake at
the module boundary. It proves exactly one behaviour: flag off
delegates to the moved goal_verifier entry point unchanged, and flag
on parses args, stamps args["phase5"] true, and runs the folded-in
run_goal_verifier path instead. It proves nothing about verifier
internals, board behaviour, or any other flag.

Run: PYTHONPATH=..:. python3 -m unittest test_phase5_pinned_dispatch
(from files/tests). Stdlib only, no board run, no network.
"""
import os
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import engine_selfcheck  # noqa: E402

ARGV = ["--date", "2026-12-25"]


def _fake_goal_verifier():
    gv = types.ModuleType("engine.goal_verifier")
    gv.main = mock.Mock(return_value=7)
    gv.parse_args = mock.Mock(return_value={
        "date": "2026-12-25",
        "run_dir": "/tmp/lane219-phase5",
        "verdicts": "/tmp/lane219-phase5/verdicts.json",
        "slips": "/tmp/lane219-phase5/slips.json",
        "events": "/tmp/lane219-phase5/events.json",
        "enrichment": "/tmp/lane219-phase5/enrichment_v2.json",
        "stage": None,
        "verifier_params": None,
        "fixed_timestamp": None,
    })
    gv.load_params = mock.Mock(return_value={})
    gv.run_goal_verifier = mock.Mock(return_value=9)
    gv._now_iso = mock.Mock(return_value="2026-12-25T00:00:00Z")
    return gv


def _run_main(flag_value):
    """Run engine_selfcheck.main on ARGV with the flag pinned here."""
    gv = _fake_goal_verifier()
    engine_pkg = types.ModuleType("engine")
    engine_pkg.goal_verifier = gv
    env = {}
    if flag_value is not None:
        env["GOAT_PHASE5_VERIFIER_FOLDIN"] = flag_value
    with mock.patch.dict(os.environ, env):
        if flag_value is None:
            os.environ.pop("GOAT_PHASE5_VERIFIER_FOLDIN", None)
        with mock.patch.dict(sys.modules,
                             {"engine": engine_pkg,
                              "engine.goal_verifier": gv}):
            rc = engine_selfcheck.main(list(ARGV))
    return rc, gv


class TestPhase5FlagParsing(unittest.TestCase):
    def test_flag_values(self):
        cases = [("1", True), ("true", True), ("yes", True),
                 (" TRUE ", True), ("0", False), ("", False),
                 ("off", False)]
        for value, expected in cases:
            with mock.patch.dict(os.environ, {"GOAT_PHASE5_VERIFIER_FOLDIN": value}):
                self.assertEqual(
                    engine_selfcheck.phase5_verifier_foldin(), expected,
                    value)
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("GOAT_PHASE5_VERIFIER_FOLDIN", None)
            self.assertFalse(engine_selfcheck.phase5_verifier_foldin())


class TestPhase5PairedDispatch(unittest.TestCase):
    def test_flag_off_delegates_to_moved_verifier(self):
        rc, gv = _run_main(None)
        self.assertEqual(rc, 7)
        gv.main.assert_called_once_with(ARGV)
        gv.parse_args.assert_not_called()
        gv.run_goal_verifier.assert_not_called()

    def test_flag_on_runs_folded_in_selfcheck(self):
        rc, gv = _run_main("1")
        self.assertEqual(rc, 9)
        gv.main.assert_not_called()
        gv.parse_args.assert_called_once_with(ARGV)
        gv.load_params.assert_called_once_with(None)
        args, params, stamp = gv.run_goal_verifier.call_args[0]
        self.assertIs(args["phase5"], True)
        self.assertEqual(params, {})
        self.assertEqual(stamp, "2026-12-25T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
