#!/usr/bin/env python3
"""Lane 1787: verifier withheld writers must name status and run_date.

Regression: morning scoring for 25 December 2026 refused because
withheld_2026-12-25.json had no usable status field. The verifier
writers wrote date, event_type WITHHELD and fixed false, but no
status and no run_date, so safety_gates.withheld_event_state read
their record as unverifiable. The record already meant withheld;
the fix names it. Temp dirs only; nothing live.
"""

import importlib.machinery
import importlib.util
import json
import subprocess
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, FILES)

import safety_gates as gates  # noqa: E402
import verifier_agent  # noqa: E402
from engine.goat_verifier_withheld import write_withheld_event  # noqa: E402

DATE = "2026-12-25"


class WithheldStatusWriterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def assert_withheld_readable(self, path):
        with open(path, "r", encoding="utf-8") as fh:
            event = json.load(fh)
        self.assertEqual(event.get("status"), "withheld")
        self.assertEqual(event.get("run_date"), DATE)
        self.assertEqual(event.get("date"), DATE)
        self.assertEqual(event.get("event_type"), "WITHHELD")
        self.assertIs(event.get("fixed"), False)
        state = gates.withheld_event_state(self.dir, DATE)
        self.assertEqual(state.state, "withheld")
        self.assertTrue(state.blocking)
        self.assertEqual(state.status, "withheld")

    def test_engine_writer_names_status_and_run_date(self):
        path = write_withheld_event(
            self.dir, DATE, "run-1", ["CHECK_X"], "verdict.json")
        self.assert_withheld_readable(path)

    def test_fallback_writer_names_status_and_run_date(self):
        agent = verifier_agent.VerifierAgent.__new__(
            verifier_agent.VerifierAgent)
        agent.args = {"verifier_dir": self.dir}
        agent.out_dir = self.dir
        agent.date = DATE
        agent.run_id = "run-2"
        agent.verdict_path = "verdict.json"
        saved = sys.modules.get("engine.goat_verifier_withheld")
        sys.modules["engine.goat_verifier_withheld"] = types.ModuleType(
            "engine.goat_verifier_withheld")
        try:
            path = agent._write_withheld_event(["CHECK_Y"])
        finally:
            if saved is None:
                del sys.modules["engine.goat_verifier_withheld"]
            else:
                sys.modules["engine.goat_verifier_withheld"] = saved
        self.assert_withheld_readable(path)


    def test_goat_verify_fallback_names_status_and_run_date(self):
        loader = importlib.machinery.SourceFileLoader(
            "goat_verify_lane1828", os.path.join(FILES, "goat_verify"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cli = mod.GoatVerify.__new__(mod.GoatVerify)
        empty = os.path.join(self.dir, "empty")
        os.makedirs(empty)
        cli.args = {"verifier_dir": empty}
        cli.effective_dir = self.dir
        cli.date = DATE
        cli.run_id = "run-3"
        path = cli._write_withheld_event(["CHECK_Z"])
        self.assert_withheld_readable(path)

    def test_bad_run_date_refused_by_every_writer(self):
        for bad in ("../escape", "2026-02-30", "2026-12-25/x", "25-12-2026"):
            with self.assertRaises(ValueError, msg=bad):
                write_withheld_event(self.dir, bad, "r", ["X"], "")
            agent = verifier_agent.VerifierAgent.__new__(
                verifier_agent.VerifierAgent)
            agent.args = {"verifier_dir": self.dir}
            agent.out_dir = self.dir
            agent.date = bad
            agent.run_id = "r"
            agent.verdict_path = ""
            with self.assertRaises(ValueError, msg=bad):
                agent._write_withheld_event(["X"])
            loader = importlib.machinery.SourceFileLoader(
                "goat_verify_lane2486", os.path.join(FILES, "goat_verify"))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            cli = mod.GoatVerify.__new__(mod.GoatVerify)
            cli.args = {"verifier_dir": self.dir}
            cli.effective_dir = self.dir
            cli.date = bad
            cli.run_id = "r"
            with self.assertRaises(ValueError, msg=bad):
                cli._write_withheld_event(["X"])
        self.assertEqual(os.listdir(self.dir), [])
        self.assertFalse(os.path.exists(
            os.path.join(os.path.dirname(self.dir), "escape.json")))

    def test_shell_crash_writer_refuses_bad_run_date(self):
        fake = os.path.join(self.dir, "agent")
        os.makedirs(fake)
        with open(os.path.join(fake, "goat_verify"), "w") as fh:
            fh.write("import sys\nsys.exit(3)\n")
        proc = subprocess.run(
            ["bash", os.path.join(FILES, "run_verifier_agent.sh"),
             "--date", "../escape", "--run-dir", self.dir,
             "--verifier-dir", self.dir, "--agent-dir", fake],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertEqual(sorted(os.listdir(self.dir)), ["agent"])

    def test_shell_crash_writer_names_status_and_run_date(self):
        fake = os.path.join(self.dir, "agent")
        os.makedirs(fake)
        with open(os.path.join(fake, "goat_verify"), "w") as fh:
            fh.write("import sys\nsys.exit(3)\n")
        proc = subprocess.run(
            ["bash", os.path.join(FILES, "run_verifier_agent.sh"),
             "--date", DATE, "--run-dir", self.dir,
             "--verifier-dir", self.dir, "--agent-dir", fake],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assert_withheld_readable(
            os.path.join(self.dir, "withheld_%s.json" % DATE))


if __name__ == "__main__":
    unittest.main()
