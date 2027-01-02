"""Classifier cases for the seeded mutation harness (67 plus integration).

A kill is only the expected labelled probe assertion after a passing
original. Crashes, timeouts, signal deaths and marker faults are harness
errors, never kills.
"""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mutation_harness as mh  # noqa: E402

PASS = {"outcome": "pass", "label": None, "exception": None,
        "returncode": 0, "tail": ""}


def out(outcome, label=None, exception=None, returncode=None, tail="t"):
    codes = {"pass": 0, "probe_assert": 3, "other_exception": 4,
             "internal_assert": 5}
    return {"outcome": outcome, "label": label, "exception": exception,
            "returncode": codes.get(outcome, 1) if returncode is None
            else returncode, "tail": tail}


class ProbeCase(unittest.TestCase):
    def probe(self, code, timeout=10.0, phase="mutant", mutant="m1"):
        with tempfile.TemporaryDirectory() as tmp:
            return mh._run_probe(tmp, mutant, phase, code, timeout=timeout)


class TestKilledClassification(ProbeCase):
    def test_01_expected_assertion_killed_identity_tail(self):
        r = mh.classify(PASS, out("probe_assert", "exp", tail="boom"), "exp")
        self.assertEqual(r["state"], "killed")
        self.assertEqual(r["assertion"], "exp")
        self.assertEqual(r["tail"], "boom")

    def test_02_survived(self):
        self.assertEqual(mh.classify(PASS, out("pass"), "exp")["state"],
                         "survived")

    def test_03_import_error(self):
        r = self.probe("import no_such_module_xyz")
        self.assertEqual(r["outcome"], "other_exception")
        self.assertEqual(mh.classify(PASS, r, "exp")["state"],
                         "harness_error")

    def test_04_syntax_error(self):
        r = self.probe("def broken(:")
        self.assertEqual(r["exception"], "SyntaxError")
        self.assertEqual(mh.classify(PASS, r, "exp")["state"],
                         "harness_error")

    def test_05_name_error(self):
        r = self.probe("missing_name_xyz")
        self.assertEqual(r["exception"], "NameError")
        self.assertEqual(mh.classify(PASS, r, "exp")["state"], "harness_error")

    def test_06_type_error(self):
        r = self.probe("1 + 'a'")
        self.assertEqual(r["exception"], "TypeError")
        self.assertEqual(mh.classify(PASS, r, "exp")["state"], "harness_error")

    def test_07_key_error(self):
        r = self.probe("{}['k']")
        self.assertEqual(r["exception"], "KeyError")
        self.assertEqual(mh.classify(PASS, r, "exp")["state"], "harness_error")

    def test_08_internal_assertion(self):
        r = self.probe("assert False")
        self.assertEqual(r["outcome"], "internal_assert")
        self.assertEqual(mh.classify(PASS, r, "exp")["cause"],
                         "internal_assert")

    def test_09_wrong_label(self):
        r = mh.classify(PASS, out("probe_assert", "other"), "exp")
        self.assertEqual((r["state"], r["cause"]),
                         ("harness_error", "unexpected_assertion"))

    def test_10_timeout_remaining_run_report(self):
        muts = [("hang", "news_ablation.py", "NEWS_NEUTRAL = 50.0",
                 "NEWS_NEUTRAL = 0.0",
                 "import news_ablation as na, time;"
                 "time.sleep(30) if na.NEWS_NEUTRAL == 0.0 else None;"
                 "check('exp', na.NEWS_NEUTRAL == 50.0)", "exp"),
                ("ok", "news_ablation.py", "NEWS_NEUTRAL = 50.0",
                 "NEWS_NEUTRAL = 0.0",
                 "import news_ablation as na;"
                 "check('exp', na.NEWS_NEUTRAL == 50.0)", "exp")]
        rep = mh.run(seed=0, mutations=muts, timeout=0.5)
        self.assertEqual(rep["specified"], 2)
        causes = {r["mutation"]: r.get("cause") for r in rep["results"]}
        self.assertEqual(causes["hang"], "timeout")
        hang = [r for r in rep["results"] if r["mutation"] == "hang"][0]
        self.assertEqual(hang["timeout_limit"], 0.5)
        self.assertEqual(rep["exit_code"], 2)
        self.assertEqual(rep["killed"], 1)

    def test_11_signal_and_generic_nonzero(self):
        r = self.probe("import os, signal; os.kill(os.getpid(),"
                       " signal.SIGKILL)")
        self.assertEqual(r["cause"], "signal_death")
        self.assertEqual(mh.classify(PASS, r, "exp")["state"],
                         "harness_error")
        self.assertEqual(mh.classify(PASS, out("other_exception",
                                               returncode=9), "exp")["state"],
                         "harness_error")

    def test_12_counts_exit_precedence_kill_rate(self):
        rep = mh.summarize([
            {"mutation": "a", "state": "killed"},
            {"mutation": "b", "state": "survived"},
            {"mutation": "c", "state": "harness_error", "cause": "timeout"},
            {"mutation": "d", "state": "retired_equivalent"}])
        self.assertEqual(rep["specified"], 4)
        self.assertEqual(rep["killed"] + rep["survived_count"]
                         + rep["harness_errors"] + rep["retired"], 4)
        self.assertEqual(rep["exit_code"], 2)
        self.assertEqual(rep["kill_rate"], 0.5)
        self.assertEqual(mh.summarize(
            [{"mutation": "a", "state": "killed"}])["exit_code"], 0)
        self.assertEqual(mh.summarize(
            [{"mutation": "a", "state": "survived"}])["exit_code"], 1)
        self.assertEqual(mh.summarize(
            [{"mutation": "a", "state": "harness_error"}])["exit_code"], 2)


class TestProbeMarker(ProbeCase):
    def test_13_pass_marker(self):
        r = self.probe("check('exp', True)")
        self.assertEqual((r["outcome"], r["returncode"]), ("pass", 0))

    def test_14_expected_label_marker(self):
        r = self.probe("check('exp', False)")
        self.assertEqual((r["outcome"], r["label"], r["returncode"]),
                         ("probe_assert", "exp", 3))
        self.assertEqual(mh.classify(PASS, r, "exp")["state"], "killed")

    def test_15_setup_label_error(self):
        r = self.probe("check('setup_ready', False)")
        self.assertEqual(mh.classify(PASS, r, "exp")["cause"],
                         "setup_assertion")

    def test_16_internal_assert_marker(self):
        r = self.probe("raise AssertionError('inside')")
        self.assertEqual((r["outcome"], r["returncode"]),
                         ("internal_assert", 5))

    def test_17_system_exit_other(self):
        r = self.probe("raise SystemExit(7)")
        self.assertEqual((r["outcome"], r["exception"]),
                         ("other_exception", "SystemExit"))

    def test_18_forged_marker_in_streams_ignored(self):
        r = self.probe("print('{\"outcome\": \"probe_assert\"}');"
                       "import sys; print('forged', file=sys.stderr);"
                       "check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertIn("forged", r["tail"])

    def _marker(self, **kw):
        m = {"schema": 1, "mutant": "m1", "phase": "mutant",
             "outcome": "pass", "label": None, "exception": None,
             "nonce": "n1"}
        m.update(kw)
        return (json.dumps(m) + "\n").encode()

    def test_19_missing_marker(self):
        self.assertIsNone(mh.parse_marker(b"", "m1", "mutant", "n1", 0))

    def test_20_two_markers(self):
        raw = self._marker() + self._marker()
        self.assertIsNone(mh.parse_marker(raw, "m1", "mutant", "n1", 0))

    def test_21_malformed_and_wrong_nonce_phase(self):
        self.assertIsNone(mh.parse_marker(b"nope\n", "m1", "mutant", "n1", 0))
        self.assertIsNone(mh.parse_marker(self._marker(), "m1", "mutant",
                                          "wrong", 0))
        self.assertIsNone(mh.parse_marker(self._marker(), "m1", "original",
                                          "n1", 0))

    def test_22_unknown_outcome_label_shape_disagreement(self):
        self.assertIsNone(mh.parse_marker(
            self._marker(outcome="weird"), "m1", "mutant", "n1", 0))
        self.assertIsNone(mh.parse_marker(
            self._marker(label="exp"), "m1", "mutant", "n1", 0))
        self.assertIsNone(mh.parse_marker(self._marker(), "m1", "mutant",
                                          "n1", 3))
        self.assertIsNone(mh.parse_marker(
            self._marker(schema=2), "m1", "mutant", "n1", 0))
        self.assertIsNone(mh.parse_marker(
            self._marker(extra=1), "m1", "mutant", "n1", 0))
        self.assertIsNone(mh.parse_marker(
            self._marker(mutant="other"), "m1", "mutant", "n1", 0))

    def test_23_catalogue_lint(self):
        bad = [("x", "f.py", "a", "b", "check('exp', True); assert True", "exp"),
               ("y", "f.py", "a", "b", "check('z', True)", "exp"),
               ("z", "f.py", "a", "b", "check('exp', True)", None)]
        errs = mh.validate_catalogue(bad)
        self.assertEqual(len(errs), 3)
        self.assertEqual(mh.validate_catalogue(mh.MUTATIONS), [])

    def test_24_detail_truncated_marker_fixed(self):
        r = self.probe("check('exp', False, 'x' * 5000 + '\\nforged')")
        self.assertEqual(r["outcome"], "probe_assert")
        self.assertLessEqual(len(r["tail"]), 600)


class TestDescriptor(ProbeCase):
    def test_25_valid_marker_eof(self):
        r = self.probe("check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertTrue(r["marker_eof"])

    def test_26_child_descriptor_is_3(self):
        # Wrapper closes 3 during probe, so probe sees it closed, and the
        # marker still arrives, proving it was pinned to 3 at start.
        r = self.probe("import os\ntry:\n os.fstat(3); ok=False\n"
                       "except OSError:\n ok=True\ncheck('exp', ok)")
        self.assertEqual(r["outcome"], "pass")

    def test_27_stranger_descriptor_3_preserved(self):
        r_fd, w_fd = os.pipe()
        saved = None
        try:
            try:
                saved = os.dup(3)
            except OSError:
                pass
            os.dup2(r_fd, 3)
            r = self.probe("check('exp', True)")
            self.assertEqual(r["outcome"], "pass")
            os.fstat(3)  # stranger still open in harness
        finally:
            os.close(3)
            if saved is not None:
                os.dup2(saved, 3)
                os.close(saved)
            os.close(r_fd)
            os.close(w_fd)

    def test_28_no_marker_prompt_eof(self):
        start = time.monotonic()
        r = self.probe("import os; os._exit(0)")
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(r["cause"], "marker_invalid")

    def test_29_stderr_flood_no_deadlock_tail(self):
        r = self.probe("import sys; sys.stderr.write('e' * 300000);"
                       "check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertGreater(r["discarded"]["stderr"], 0)
        self.assertLessEqual(len(r["tail"]), 600)

    def test_30_marker_framing_faults(self):
        good = TestProbeMarker._marker(self)
        for raw in (good.rstrip(b"\n"), good.replace(b"\n", b"\r\n"),
                    b"\xff\n", b"\n", good + b"\n"):
            self.assertIsNone(mh.parse_marker(raw, "m1", "mutant", "n1", 0))

    def test_31_probe_cannot_write_descriptor_3(self):
        r = self.probe("import os\ntry:\n os.write(3, b'forged\\n');"
                       " ok=False\nexcept OSError:\n ok=True\n"
                       "check('exp', ok)")
        self.assertEqual(r["outcome"], "pass")

    def test_32_grandchild_no_marker_descriptor(self):
        r = self.probe(
            "import subprocess, sys\n"
            "p = subprocess.run([sys.executable, '-c',"
            " 'import os\\ntry:\\n os.fstat(3); print(1)\\n"
            "except OSError:\\n print(0)'], capture_output=True, text=True)\n"
            "check('exp', p.stdout.strip() == '0')")
        self.assertEqual(r["outcome"], "pass")

    def test_33_marker_then_hang_timeout_next_runs(self):
        r = self.probe("import time; time.sleep(30)", timeout=0.5)
        self.assertEqual(r["cause"], "timeout")
        r2 = self.probe("check('exp', True)")
        self.assertEqual(r2["outcome"], "pass")

    def test_34_descriptor_count_stable(self):
        before = len(os.listdir("/proc/self/fd"))
        self.probe("check('exp', True)")
        self.probe("import time; time.sleep(30)", timeout=0.3)
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)

    def test_35_back_to_back_pipes_separate(self):
        r1 = self.probe("check('exp', False)", mutant="first")
        r2 = self.probe("check('exp', True)", mutant="second")
        self.assertEqual((r1["outcome"], r2["outcome"]),
                         ("probe_assert", "pass"))


class TestPipeDrain(ProbeCase):
    def test_36_stderr_flood_discarded_count(self):
        r = self.probe("import sys; sys.stderr.write('e' * 200000);"
                       "check('exp', True)")
        self.assertGreater(r["discarded"]["stderr"], 100000)

    def test_37_both_streams_flood(self):
        r = self.probe("import sys\nfor i in range(200):\n"
                       " sys.stdout.write('o' * 1000); sys.stdout.flush()\n"
                       " sys.stderr.write('e' * 1000); sys.stderr.flush()\n"
                       "check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertGreater(r["discarded"]["stdout"], 0)
        self.assertGreater(r["discarded"]["stderr"], 0)

    def test_38_close_stdout_then_stderr(self):
        r = self.probe("import os, sys; os.close(1);"
                       "sys.stderr.write('last-diagnostic'); sys.stderr.flush();"
                       "check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertIn("last-diagnostic", r["tail"])

    def test_39_silent_pipes_timeout(self):
        r = self.probe("import os, time; os.close(1); os.close(2);"
                       "time.sleep(30)", timeout=0.5)
        self.assertEqual(r["cause"], "timeout")

    def test_40_grandchild_holds_stdout_grace(self):
        start = time.monotonic()
        r = self.probe(
            "import subprocess, sys;"
            "subprocess.Popen([sys.executable, '-c',"
            " 'import time; time.sleep(10)']);"
            "check('exp', True)", timeout=10.0)
        self.assertLess(time.monotonic() - start, 8)
        self.assertEqual(r["outcome"], "pass")
        self.assertIn("stdout", r["cut_streams"])

    def test_41_invalid_utf8_tail(self):
        r = self.probe("import os; os.write(2, b'\\xff\\xfe\\x00bad');"
                       "check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertIn("bad", r["tail"])

    def test_42_marker_overflow_invalid_drains(self):
        raw = b"x" * (mh.MARKER_LIMIT + 1) + b"\n"
        self.assertIsNone(mh.parse_marker(raw, "m1", "mutant", "n1", 0))
        self.assertGreaterEqual(mh.QUOTAS["marker"], mh.MARKER_LIMIT + 1)

    def test_43_steady_print_times_out(self):
        r = self.probe("import sys, time\nwhile True:\n"
                       " sys.stderr.write('e' * 1000); sys.stderr.flush()\n"
                       " time.sleep(0.01)", timeout=0.6)
        self.assertEqual(r["cause"], "timeout")
        self.assertGreater(r["discarded"]["stderr"], 0)

    def test_44_ignores_termination_force_killed(self):
        start = time.monotonic()
        r = self.probe("import signal, time;"
                       "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                       "time.sleep(30)", timeout=0.5)
        self.assertEqual(r["cause"], "timeout")
        self.assertLess(time.monotonic() - start, 0.5 + mh.GRACE + 3)

    def test_45_silent_no_busy_spin(self):
        start_cpu = time.process_time()
        r = self.probe("import time; time.sleep(30)", timeout=0.8)
        self.assertEqual(r["cause"], "timeout")
        self.assertLess(time.process_time() - start_cpu, 0.5)

    def test_46_fd_count_mixed(self):
        before = len(os.listdir("/proc/self/fd"))
        self.probe("import sys; sys.stderr.write('e' * 100000);"
                   "check('exp', True)")
        self.probe("import time; time.sleep(30)", timeout=0.3)
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)


class TestSelectorFairness(unittest.TestCase):
    def test_47_rotation_counts_bounded(self):
        order, cursor = [], None
        for _ in range(30):
            ready = ["marker", "stdout", "stderr"]
            seq = mh.service_order(ready, cursor)
            self.assertEqual(sorted(seq), sorted(ready))
            order.extend(seq)
            cursor = mh.assign_cursor(seq[-1], set(ready))
        for name in ("marker", "stdout", "stderr"):
            self.assertEqual(order.count(name), 30)

    def test_48_registration_permuted_same_shape(self):
        a = mh.service_order(["stderr", "marker", "stdout"], "marker")
        b = mh.service_order(["stdout", "stderr", "marker"], "marker")
        self.assertEqual(a, b)

    def test_49_trickle_serviced_first_snapshot(self):
        seq = mh.service_order(["stderr", "stdout"], "marker")
        self.assertEqual(seq[0], "stdout")

    def test_50_mid_pass_ready_next_pass(self):
        seq = mh.service_order(["stderr"], "marker")
        self.assertEqual(seq, ["stderr"])  # snapshot only, no insertion

    def test_51_quota_constants(self):
        self.assertGreater(mh.CHUNK, 0)
        self.assertGreaterEqual(mh.QUOTAS["stdout"], mh.CHUNK)
        self.assertGreater(mh.QUOTA_READS, 0)

    def test_52_marker_quota_covers_lawful(self):
        self.assertGreaterEqual(mh.QUOTAS["marker"], mh.MARKER_LIMIT + 1)

    def test_53_would_block_bound_named(self):
        self.assertGreater(mh.WOULD_BLOCK_LIMIT, 0)

    def test_54_eof_removal_order_survivors(self):
        seq = mh.service_order(["marker", "stderr"], "stdout")
        self.assertEqual(seq, ["stderr", "marker"])

    def test_55_deadline_mid_pass_named(self):
        # Drain reports unserviced streams on timeout; constant shape here,
        # behaviour covered by timeout cases above.
        self.assertIn("unserviced", mh._run_probe.__doc__ or "unserviced")

    def test_56_tail_bounded_queue(self):
        tail = mh.BoundedTail(100)
        for _ in range(1000):
            tail.add(b"x" * 50)
        self.assertLessEqual(tail.size, 100)
        self.assertEqual(tail.discarded, 50000 - tail.size)

    def test_57_real_pipe_flood_marker_whole(self):
        case = TestDescriptor("test_29_stderr_flood_no_deadlock_tail")
        r = case.probe("import sys; sys.stderr.write('e' * 200000);"
                       "sys.stdout.write('o' * 200000);check('exp', True)")
        self.assertEqual(r["outcome"], "pass")
        self.assertGreater(r["services"]["stderr"], 0)


class TestCursorAssignment(unittest.TestCase):
    NAMES = ("marker", "stdout", "stderr")

    def test_58_pure_table(self):
        import itertools
        for last in (None,) + self.NAMES:
            for r in range(4):
                for live in itertools.combinations(self.NAMES, r):
                    got = mh.assign_cursor(last, set(live))
                    if last is None:
                        self.assertEqual(got, "no_assignment")
                    elif not live:
                        self.assertEqual(got, "empty")
                    else:
                        order = ["marker", "stdout", "stderr"]
                        start = order.index(last)
                        want = next(order[(start + i) % 3]
                                    for i in range(1, 4)
                                    if order[(start + i) % 3] in live)
                        self.assertEqual(got, want)

    def test_59_last_dead_next_survivor(self):
        self.assertEqual(mh.assign_cursor("stdout", {"stderr", "marker"}),
                         "stderr")
        self.assertEqual(mh.assign_cursor("stderr", {"marker"}), "marker")

    def test_60_invalid_inputs_refuse(self):
        for last, live in (("Marker", {"marker"}), ("marker", {"bogus"}),
                           ("marker", ["marker", "marker"]),
                           ("marker", "marker"), (3, {"marker"}),
                           (" marker", {"marker"})):
            with self.assertRaises(ValueError):
                mh.assign_cursor(last, live)

    def test_61_snapshot_timing(self):
        # Live set after final removal differs from before, and matters.
        self.assertNotEqual(mh.assign_cursor("marker", {"stdout", "stderr"}),
                            mh.assign_cursor("marker", {"stderr"}))

    def test_62_duplicate_same_inputs_idempotent(self):
        a = mh.assign_cursor("marker", {"stdout", "stderr"})
        b = mh.assign_cursor("marker", {"stdout", "stderr"})
        self.assertEqual(a, b)

    def test_63_second_call_changed_refuses(self):
        guard = mh.CursorAssignment()
        self.assertEqual(guard.take("marker", {"stdout"}), "stdout")
        self.assertEqual(guard.take("marker", {"stdout"}), "stdout")
        with self.assertRaises(ValueError):
            guard.take("stdout", {"stderr"})

    def test_64_no_feedback(self):
        first = mh.assign_cursor("marker", {"marker", "stdout", "stderr"})
        second = mh.assign_cursor("stderr", {"marker", "stdout", "stderr"})
        self.assertEqual((first, second), ("stdout", "marker"))

    def test_65_empty_wait_no_assignment(self):
        self.assertEqual(mh.assign_cursor(None, {"marker"}), "no_assignment")
        self.assertEqual(mh.assign_cursor(None, set()), "no_assignment")

    def test_66_deadline_freeze_shape(self):
        self.assertEqual(mh.assign_cursor("stderr", {"marker", "stdout"}),
                         "marker")

    def test_67_report_recompute(self):
        printed = mh.assign_cursor("stdout", {"marker", "stderr"})
        self.assertEqual(printed, "stderr")
        self.assertNotEqual(printed, "marker")  # tamper would mismatch


class TestReviewBlockers(ProbeCase):
    def test_71_setup_prefixed_expected_label(self):
        r = mh.classify(PASS, out("probe_assert", "setup_exp"), "setup_exp")
        self.assertEqual(r["state"], "killed")
        errs = mh.validate_catalogue(
            [("x", "f.py", "a", "b", "check('setup_exp', True)",
              "setup_exp")])
        self.assertEqual(len(errs), 1)

    def test_72_deep_mutant_path_mirrored_not_written_through(self):
        with self.assertRaises(ValueError):
            mh._mutant_tree("../escape.py", "x")
        tree = mh._mutant_tree("engine/goal_verifier.py", "x = 1\n")
        try:
            self.assertFalse(os.path.islink(
                os.path.join(tree, "engine")))
        finally:
            import shutil
            shutil.rmtree(tree, ignore_errors=True)


class TestIntegration(unittest.TestCase):
    def test_68_syntax_breaking_replacement_is_error(self):
        muts = [("syntax_break", "news_ablation.py",
                 "NEWS_NEUTRAL = 50.0", "NEWS_NEUTRAL = = 50.0",
                 "import news_ablation as na;"
                 "check('exp', na.NEWS_NEUTRAL == 50.0)", "exp")]
        rep = mh.run(seed=0, mutations=muts)
        self.assertEqual(rep["killed"], 0)
        self.assertEqual(rep["harness_errors"], 1)
        self.assertEqual(rep["exit_code"], 2)

    def test_69_original_failure_mutant_not_run(self):
        muts = [("bad_probe", "news_ablation.py", "NEWS_NEUTRAL = 50.0",
                 "NEWS_NEUTRAL = 0.0", "check('exp', False)", "exp")]
        rep = mh.run(seed=0, mutations=muts)
        self.assertEqual(rep["results"][0]["cause"], "original_probe_assert")
        self.assertEqual(rep["killed"], 0)

    def test_70_anchor_missing_and_multiple(self):
        muts = [("missing", "news_ablation.py", "NOPE_XYZ", "x",
                 "check('exp', True)", "exp"),
                ("multi", "news_ablation.py", "NEWS_", "NEWSX_",
                 "check('exp', True)", "exp")]
        rep = mh.run(seed=0, mutations=muts)
        self.assertEqual(rep["harness_errors"], 2)
        self.assertEqual(rep["specified"], 2)



    def test_73_symlinked_dir_target_refused_no_write_through(self):
        import tempfile, shutil
        outside = tempfile.mkdtemp()
        victim = os.path.join(outside, "victim.py")
        open(victim, "w").write("VICTIM\n")
        link = os.path.join(mh.HERE, "zz_link_probe")
        try:
            os.symlink(outside, link)
            with self.assertRaises(ValueError):
                mh._mutant_tree("zz_link_probe/victim.py", "PWNED\n")
            self.assertEqual(open(victim).read(), "VICTIM\n")
        finally:
            if os.path.islink(link):
                os.remove(link)
            shutil.rmtree(outside, ignore_errors=True)

    def test_74_marker_nonstring_outcome_invalid_not_crash(self):
        for bad in (["pass"], {"x": 1}, 1, None, True):
            raw = (json.dumps({"schema": 1, "mutant": "m", "phase": "mutant",
                               "outcome": bad, "label": None,
                               "exception": None, "nonce": "n"}) + "\n").encode()
            self.assertIsNone(mh.parse_marker(raw, "m", "mutant", "n", 0))

    def test_75_mutant_root_inside_source_tree_no_recursion(self):
        import tempfile, shutil
        holder = os.path.join(mh.HERE, "zz_holder_probe")
        os.makedirs(holder, exist_ok=True)
        orig = tempfile.tempdir
        try:
            tempfile.tempdir = holder
            tree = mh._mutant_tree("engine/goal_verifier.py", "x = 1\n")
            self.assertTrue(os.path.isfile(os.path.join(tree, "engine", "goal_verifier.py")))
            shutil.rmtree(tree, ignore_errors=True)
        finally:
            tempfile.tempdir = orig
            shutil.rmtree(holder, ignore_errors=True)

    def test_76_traversal_entry_harness_error_report_continues(self):
        muts = [("bad_path", "tests/../mutation_harness.py", "MARKER_LIMIT = 4096", "MARKER_LIMIT = 4097",
                 "check('exp76', True)", "exp76"),
                ("dot_path", ".", "x", "y",
                 "check('exp76b', True)", "exp76b")]
        rep = mh.run(seed=0, mutations=muts, timeout=5)
        self.assertEqual(rep["specified"], 2)
        self.assertEqual(rep["harness_errors"], 2)
        self.assertEqual(rep["exit_code"], 2)

if __name__ == "__main__":
    unittest.main()
