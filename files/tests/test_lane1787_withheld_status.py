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

    def _agent(self, out_dir):
        agent = verifier_agent.VerifierAgent.__new__(
            verifier_agent.VerifierAgent)
        agent.args = {"verifier_dir": self.dir}
        agent.out_dir = out_dir
        agent.date = DATE
        agent.run_id = "r"
        agent.verdict_path = ""
        return agent

    def _cli(self, effective_dir):
        loader = importlib.machinery.SourceFileLoader(
            "goat_verify_lane2571", os.path.join(FILES, "goat_verify"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cli = mod.GoatVerify.__new__(mod.GoatVerify)
        cli.args = {"verifier_dir": self.dir}
        cli.effective_dir = effective_dir
        cli.date = DATE
        cli.run_id = "r"
        return cli

    def test_bad_run_folder_refused_by_every_writer(self):
        file_path = os.path.join(self.dir, "not-a-folder")
        with open(file_path, "w", encoding="utf-8") as fh:
            fh.write("x")
        missing = os.path.join(self.dir, "missing")
        cwd = os.getcwd()
        os.chdir(self.dir)
        try:
            for bad in ("", None, missing, file_path):
                with self.assertRaises(ValueError, msg=repr(bad)):
                    write_withheld_event(bad, DATE, "r", ["X"], "")
                with self.assertRaises(ValueError, msg=repr(bad)):
                    self._agent(bad)._write_withheld_event(["X"])
                with self.assertRaises(ValueError, msg=repr(bad)):
                    self._cli(bad)._write_withheld_event(["X"])
        finally:
            os.chdir(cwd)
        self.assertEqual(os.listdir(self.dir), ["not-a-folder"])

    def test_symlink_tmp_refused_by_every_writer(self):
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("sentinel")
        writers = (
            lambda run_dir: write_withheld_event(
                run_dir, DATE, "r", ["X"], ""),
            lambda run_dir: self._agent(run_dir)._write_withheld_event(
                ["X"]),
            lambda run_dir: self._cli(run_dir)._write_withheld_event(
                ["X"]),
        )
        for index, writer in enumerate(writers):
            run_dir = os.path.join(self.dir, "run-%d" % index)
            os.makedirs(run_dir)
            os.symlink(
                outside,
                os.path.join(run_dir, "withheld_%s.json.tmp" % DATE))
            with self.assertRaises(ValueError):
                writer(run_dir)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "withheld_%s.json" % DATE)))
        with open(outside, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sentinel")

    def test_fallback_swap_after_validation_cannot_redirect_write(self):
        # Lane 2640, updated lane 4393: validation passes, then a link
        # is swapped in at the old fixed temporary name before the
        # fallback write. The writer now creates a unique exclusive
        # temp, so the planted link is never opened: the event lands
        # inside the run folder and the outside file stays untouched.
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("sentinel")

        def swap_after(real_validate):
            def validate(run_dir, date):
                resolved = real_validate(run_dir, date)
                os.symlink(
                    outside,
                    os.path.join(
                        resolved, "withheld_%s.json.tmp" % date))
                return resolved
            return validate

        agent_dir = os.path.join(self.dir, "agent-run")
        os.makedirs(agent_dir)
        agent = self._agent(agent_dir)
        real_agent_validate = verifier_agent._validate_withheld_run_dir
        verifier_agent._validate_withheld_run_dir = swap_after(
            real_agent_validate)
        saved = sys.modules.get("engine.goat_verifier_withheld")
        sys.modules["engine.goat_verifier_withheld"] = types.ModuleType(
            "engine.goat_verifier_withheld")
        try:
            agent_path = agent._write_withheld_event(["X"])
        finally:
            verifier_agent._validate_withheld_run_dir = (
                real_agent_validate)
            if saved is None:
                del sys.modules["engine.goat_verifier_withheld"]
            else:
                sys.modules["engine.goat_verifier_withheld"] = saved
        self.assertEqual(
            agent_path,
            os.path.join(agent_dir, "withheld_%s.json" % DATE))
        self.assertTrue(os.path.exists(agent_path))

        cli_dir = os.path.join(self.dir, "cli-run")
        os.makedirs(cli_dir)
        loader = importlib.machinery.SourceFileLoader(
            "goat_verify_lane2640", os.path.join(FILES, "goat_verify"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cli = mod.GoatVerify.__new__(mod.GoatVerify)
        cli.args = {"verifier_dir": self.dir}
        cli.effective_dir = cli_dir
        cli.date = DATE
        cli.run_id = "r"
        mod._validate_withheld_run_dir = swap_after(
            mod._validate_withheld_run_dir)
        cli_path = cli._write_withheld_event(["X"])
        self.assertTrue(os.path.exists(cli_path))

        with open(outside, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sentinel")

    def test_hardlink_tmp_cannot_truncate_outside_file(self):
        # Lane 4393, lane 4325 finding: O_NOFOLLOW stops symlink swap,
        # not a hardlink. A hardlink planted at the old fixed temp
        # name shared the outside inode, and the write truncated it.
        # Every writer must leave the outside file byte-identical.
        # The event itself may land inside the run folder; what must
        # never happen is writing through the planted link.
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("sentinel")

        def plant(run_dir):
            os.makedirs(run_dir)
            os.link(
                outside,
                os.path.join(run_dir, "withheld_%s.json.tmp" % DATE))

        engine_dir = os.path.join(self.dir, "engine-run")
        plant(engine_dir)
        write_withheld_event(engine_dir, DATE, "r", ["X"], "")

        agent_dir = os.path.join(self.dir, "agent-run")
        plant(agent_dir)
        saved = sys.modules.get("engine.goat_verifier_withheld")
        sys.modules["engine.goat_verifier_withheld"] = types.ModuleType(
            "engine.goat_verifier_withheld")
        try:
            self._agent(agent_dir)._write_withheld_event(["X"])
        finally:
            if saved is None:
                del sys.modules["engine.goat_verifier_withheld"]
            else:
                sys.modules["engine.goat_verifier_withheld"] = saved

        cli_dir = os.path.join(self.dir, "cli-run")
        plant(cli_dir)
        self._cli(cli_dir)._write_withheld_event(["X"])

        with open(outside, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sentinel")
        for run_dir in (engine_dir, agent_dir, cli_dir):
            with open(os.path.join(
                    run_dir, "withheld_%s.json" % DATE),
                    "r", encoding="utf-8") as fh:
                self.assertEqual(json.load(fh).get("status"), "withheld")

    def test_shell_hardlink_tmp_cannot_truncate_outside_file(self):
        fake = os.path.join(self.dir, "agent")
        os.makedirs(fake)
        with open(os.path.join(fake, "goat_verify"), "w") as fh:
            fh.write("import sys\nsys.exit(3)\n")
        run_dir = os.path.join(self.dir, "run")
        os.makedirs(run_dir)
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("sentinel")
        os.link(
            outside,
            os.path.join(run_dir, "withheld_%s.json.tmp" % DATE))
        proc = subprocess.run(
            ["bash", os.path.join(FILES, "run_verifier_agent.sh"),
             "--date", DATE, "--run-dir", run_dir,
             "--verifier-dir", self.dir, "--agent-dir", fake],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        with open(outside, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sentinel")
        with open(os.path.join(run_dir, "withheld_%s.json" % DATE),
                  "r", encoding="utf-8") as fh:
            self.assertEqual(json.load(fh).get("status"), "withheld")

    def test_shell_crash_writer_refuses_bad_run_folder(self):
        fake = os.path.join(self.dir, "agent")
        os.makedirs(fake)
        with open(os.path.join(fake, "goat_verify"), "w") as fh:
            fh.write("import sys\nsys.exit(3)\n")
        file_path = os.path.join(self.dir, "not-a-folder")
        with open(file_path, "w", encoding="utf-8") as fh:
            fh.write("x")
        for bad in (os.path.join(self.dir, "missing"), file_path):
            proc = subprocess.run(
                ["bash", os.path.join(FILES, "run_verifier_agent.sh"),
                 "--date", DATE, "--run-dir", bad,
                 "--verifier-dir", self.dir, "--agent-dir", fake],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertIn("refusing withheld event", proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
        run_dir = os.path.join(self.dir, "run")
        os.makedirs(run_dir)
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("sentinel")
        os.symlink(
            outside, os.path.join(run_dir, "withheld_%s.json.tmp" % DATE))
        proc = subprocess.run(
            ["bash", os.path.join(FILES, "run_verifier_agent.sh"),
             "--date", DATE, "--run-dir", run_dir,
             "--verifier-dir", self.dir, "--agent-dir", fake],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("refusing withheld event", proc.stdout)
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, "withheld_%s.json" % DATE)))
        with open(outside, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "sentinel")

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
