#!/usr/bin/env python3
"""Tests for the NE14-staged regeneration driver (regenerate_board.py).

Staging only: the pipeline steps are mocked (no acquire/enrich/analyse/
verifier/report/book subprocess runs), all writes go to a scratch dir,
and the real run folder is never touched. Covers the regen wiring: the
regen folder + regen journal, the manifest under the regen folder, the
pool-lists write after the verifier, and the book command carrying
--journal / --out-dir / --regen-time. NE15: the step list is the
integrated step-6 order (story -> consensus -> engine self-check -> report
-> book -> checklist); the verifier default is engine_selfcheck.py and the
report it must write is engine_selfcheck_result_<date>.json.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import requires_fixture, requires_path
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
# NE20 (2 Dec 2026): the MORNING board (184 verdicts, no Goal Verifier
# blocks) survives only in the preserved run backup — the regen driver
# works in-place in the live run folder and its ~11:15 WAT dry-run
# replaced verdicts.json with the 161-leg regen board WITH Goal
# Verifier blocks (161/161), so a test that needs the pre-verifier
# board must read the backup, never RUN. Do NOT point this back at
# the live run folder: the regen overwrites it on every run.
MORNING_RUN = "/home/hatch/workspace/backups/goat-run-2026-12-02"
NE5 = os.path.expanduser(
    "~/workspace/scratch/neural-engine/ne5-goal-verifier/fullboard4")
sys.path.insert(0, STAGE)
# NE15 landing layout: regenerate_board.py is staged into the run
# folder at run time; the canonical copy lives in the files dir.
# (The old files/run-folder/ sys.path entry never existed in this
# repo, so it is dropped rather than kept as a no-op.)

import regenerate_board as rb  # noqa: E402
import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
REGEN_TIME = "2026-12-02 08:47:00+01:00"


def ne5_verdicts():
    data = json.load(open(os.path.join(
        NE5, "swapped_verdicts_2026-12-02.json")))
    return data if isinstance(data, list) else data["verdicts"]


# Guard the exact file setUp reads, not the scratch directory: on a
# hosted runner another test can create ~/workspace/scratch/
# neural-engine, which made the directory guard report the fixture
# present and these tests error instead of skipping when the suite
# was sharded (30 Dec 2026). The file guard cannot be fooled that way.
@requires_path(os.path.join(NE5, "swapped_verdicts_2026-12-02.json"))
class TestRegenDriverWiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ne14-regen-")
        with open(os.path.join(self.tmp, "verdicts.json"), "w") as f:
            json.dump({"verdicts": ne5_verdicts()}, f)
        self.regen_dir = os.path.join(self.tmp, "regen_v2")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_steps_are_the_integrated_step6_order(self):
        # Test-change-reason: lane 112 put the named pre-booking
        # checklist pass and the suite record step between the
        # report build and booking, so booking can only run
        # after every governing record exists on one generation.
        # The exact full order is pinned, nothing dropped.
        # Test-change-reason: lane 195 put the pre-verify odds
        # refresh between consensus and verify, because the
        # 25 December 2026 regeneration withheld systemically
        # when preliminary selection prices met a fresher
        # comparator snapshot from a previous generation.
        self.assertEqual([n for n, _ in rb.STEPS],
                         ["acquire", "enrich", "analyse", "story",
                          "consensus", "preverify-odds-refresh",
                          "verify", "report",
                          "prebooking-checklist", "suite-record",
                          "book", "checklist"])

    def test_default_verifier_cmd_is_engine_selfcheck(self):
        cmd = rb.default_verifier_cmd(
            self.tmp, os.path.join(self.tmp, "verdicts.json"),
            os.path.join(self.tmp, "slips.json"), "2026-12-02")
        joined = " ".join(cmd)
        self.assertIn("engine_selfcheck.py", joined)
        self.assertNotIn("goat_verifier.py", joined)
        for flag in ("--consensus", "--story-verdicts", "--out-dir",
                     "--date", "--run-dir", "--verdicts", "--slips",
                     "--events", "--enrichment"):
            self.assertIn(flag, cmd)
        self.assertIn("consensus_2026-12-02.json", " ".join(cmd))
        # B1: the verify step promotes the swapped board (PASS only).
        self.assertIn("--promote", cmd)

    def test_driver_imports_from_run_folder_layout(self):
        # B5 (review, 2 Dec 2026): the integrated driver could not even
        # be imported from the run-folder layout — it inserted only its
        # own dir on sys.path and run-folder/ holds no slip_builder.py.
        # The merged driver falls back to the live files dir (mirroring
        # book_main_slips.py). Black-box: copy regenerate_board.py ALONE
        # to a temp dir, fake HOME so the live-files fallback points at
        # a scratch live dir holding slip_builder.py, and import it with
        # cwd set to the temp dir and no staging dir on the path.
        import subprocess
        script_dir = tempfile.mkdtemp(prefix="ne15-b5-script-")
        fake_home = tempfile.mkdtemp(prefix="ne15-b5-home-")
        try:
            shutil.copy(os.path.join(STAGE, "regenerate_board.py"),
                        os.path.join(script_dir, "regenerate_board.py"))
            live = os.path.join(
                fake_home, "workspace",
                "goals/daily-oracle-report-pipeline/files")
            os.makedirs(live)
            shutil.copy(os.path.join(STAGE, "slip_builder.py"),
                        os.path.join(live, "slip_builder.py"))
            # slip_builder imports market_register (GG-No ban) beside
            # itself; the fake live dir must stage it too or the
            # run-folder import dies on ModuleNotFoundError.
            # Test-change-reason: slip_builder also imports one_engine
            # unconditionally (Slice A published-score ranking, fail
            # loud by design), so the fake live dir stages it too.
            # Test-change-reason: slip_builder hard-imports
            # empty_majority_gate since the feasible-core gate
            # landed on 23 Dec 2026, and the staged chain carries
            # run_date beside it. The fake live dir must stage
            # both or the run-folder import dies before the
            # driver can prove its fallback path.
            # Test-change-reason: the driver hard imports the
            # board generation identity beside slip_builder, so
            # the fake live dir stages it too or the run folder
            # import dies before the fallback path is proven.
            # Test-change-reason: slip_builder hard-imports
            # best40_builder since the five Best 40 categories
            # landed 28 Dec 2026, so the fake live dir stages
            # it too or the run-folder import dies.
            # Test-change-reason: lane 1133 makes the driver
            # hard import booking_journal for duplicate-key
            # journal refusal, and booking_journal imports
            # booking_links, so the fake live dir stages both.
            # Test-change-reason: empty_majority_gate hard
            # imports three_odds_optimizer beside itself, so
            # the fake live dir stages it too (31 Dec 2026
            # suite failure in this layout).
            for mod in ("market_register.py", "one_engine.py",
                        "empty_majority_gate.py", "run_date.py",
                        "three_odds_optimizer.py",
                        "board_generation.py",
                        "claimed_probability.py", "best40_builder.py",
                        "booking_journal.py",
                        # Test-change-reason: slip_builder hard
                        # imports board_emit63 since the exactly
                        # 63 ordered board rows landed 1 Jan
                        # 2027, so the fake live dir stages it
                        # too or the run-folder import dies.
                        "board_emit63.py",
                        "booking_links.py"):
                shutil.copy(os.path.join(STAGE, mod),
                            os.path.join(live, mod))
            # NE25: slip_builder imports goal_verifier_story, which
            # imports goat_verifier_rederive -> goat_verifier_market_model
            # (stdlib only beyond that) — the fake live dir needs the
            # whole import chain, not just slip_builder.py. Phase 5:
            # those modules moved into engine/, so they are staged
            # under live/engine/ (with its __init__.py).
            live_engine = os.path.join(live, "engine")
            os.makedirs(live_engine)
            shutil.copy(os.path.join(STAGE, "engine", "__init__.py"),
                        os.path.join(live_engine, "__init__.py"))
            for mod in ("goal_verifier_story.py",
                        "goat_verifier_rederive.py",
                        "goat_verifier_market_model.py"):
                shutil.copy(os.path.join(STAGE, "engine", mod),
                            os.path.join(live_engine, mod))
            env = dict(os.environ)
            env["HOME"] = fake_home
            env.pop("PYTHONPATH", None)
            proc = subprocess.run(
                [sys.executable, "-c",
                 "import regenerate_board as rb; "
                 "print(rb.slip_builder.__file__); "
                 "print([n for n, _ in rb.STEPS])"],
                cwd=script_dir, env=env, capture_output=True, text=True,
                timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertIn(os.path.join(live, "slip_builder.py"),
                          proc.stdout)
            self.assertIn("checklist", proc.stdout)
        finally:
            shutil.rmtree(script_dir, ignore_errors=True)
            shutil.rmtree(fake_home, ignore_errors=True)

    def test_manifest_lives_under_regen_dir(self):
        os.makedirs(self.regen_dir, exist_ok=True)
        manifest, path = rb.build_manifest(
            self.tmp, rb.parse_regen_time(REGEN_TIME),
            out_dir=self.regen_dir)
        self.assertTrue(path.startswith(self.regen_dir))
        # Test-change-reason: the shared bookable cutoff is
        # thirty minutes. At the 08:47 regeneration time six
        # fixtures had kicked off and two more kick off at
        # 09:00, inside the buffer, so 176 are included and
        # eight are excluded from 184.
        self.assertEqual((manifest["included"], manifest["excluded"]),
                         (176, 8))
        for event_id in ("sr:match:76942650",
                         "sr:match:111111114717280"):
            self.assertIn(event_id, manifest["excluded_event_ids"])
        self.assertFalse(os.path.exists(
            os.path.join(self.tmp, "regen_manifest.json")))

    def test_journal_strict_uses_explicit_regen_path(self):
        journal_path = os.path.join(self.regen_dir, "regen_journal.json")
        journal, path = rb.load_journal_strict(journal_path)
        self.assertIsNone(journal)
        self.assertEqual(path, journal_path)
        os.makedirs(self.regen_dir, exist_ok=True)
        with open(journal_path, "w") as f:
            f.write("{not json")
        with self.assertRaises(rb.RegenError):
            rb.load_journal_strict(journal_path)

    def test_write_pool_lists(self):
        cfg = slip_builder.load_config(CONFIG)
        pools = rb.write_pool_lists(
            self.tmp, cfg, rb.parse_regen_time(REGEN_TIME))
        self.assertIsNotNone(pools)
        self.assertEqual({k: len(v) for k, v in pools.items()},
                         {"strongest_5": 5, "top_3": 3, "best_value_5": 5,
                          "top_10_singles": 10})
        data = json.load(open(os.path.join(self.tmp, "verdicts.json")))
        self.assertEqual(len(data["strongest_5"]), 5)

    @requires_fixture("backups_goat_run_2026_12_02")
    def test_write_pool_lists_skipped_without_selfcheck(self):
        morning = json.load(open(os.path.join(MORNING_RUN, "verdicts.json")))
        # Verdicts only: the morning file's own board lists must not be
        # mistaken for pool lists written by this step.
        with open(os.path.join(self.tmp, "verdicts.json"), "w") as f:
            json.dump({"verdicts": morning["verdicts"]}, f)
        cfg = slip_builder.load_config(CONFIG)
        self.assertIsNone(rb.write_pool_lists(
            self.tmp, cfg, rb.parse_regen_time(REGEN_TIME)))
        data = json.load(open(os.path.join(self.tmp, "verdicts.json")))
        self.assertNotIn("strongest_5", data)

    def test_dry_run_wires_regen_journal_and_book_args(self):
        calls = []

        def fake_run_step(name, cmd, run_dir, env_extra=None):
            calls.append((name, list(cmd)))
            if name.startswith("verify"):
                # Simulate the engine self-check writing a fresh PASS result.
                report = os.path.join(run_dir,
                                      "engine_selfcheck_result_2026-12-02.json")
                with open(report, "w") as f:
                    json.dump({"pass": True}, f)
                # Clearly fresh: the driver requires mtime > step start,
                # and same-microsecond writes can round below it.
                os.utime(report, (os.path.getatime(report),
                                  os.path.getmtime(report) + 2))
            if name.startswith("arbiter"):
                # Simulate the producer promoting the canonical
                # envelope. The driver refuses to continue on an
                # unpromoted board, and that refusal is the
                # behaviour under test here; real promotion is
                # proven in the end to end test.
                verdicts_path = os.path.join(run_dir, "verdicts.json")
                with open(verdicts_path, encoding="utf-8") as f:
                    promoted = json.load(f)
                promoted["arbiter_promoted"] = True
                with open(verdicts_path, "w", encoding="utf-8") as f:
                    json.dump(promoted, f)
            return mock.Mock()

        argv = ["--run-dir", self.tmp, "--config", CONFIG,
                "--regen-time", REGEN_TIME, "--skip-suite-check",
                "--regen-dir", self.regen_dir]
        with mock.patch.object(rb, "run_step",
                               side_effect=fake_run_step):
            rc = rb._main(argv)
        self.assertEqual(rc, 0)
        # The regen journal lives under the regen folder; the morning
        # run's journal was never touched.
        regen_journal = os.path.join(
            self.regen_dir, "booking_2026-12-02_regen_journal.json")
        self.assertFalse(os.path.exists(os.path.join(
            self.tmp, "booking_2026-12-02_journal.json")))
        # The book step carries the regen journal/out-dir. D-77: the
        # booker is book_slips_api.py, which has no --regen-time
        # argument (it reads slips.json directly; the driver already
        # retained pre-regen-time verdicts as named No bet rows),
        # so the driver must NOT
        # pass --regen-time — assert its absence.
        book_calls = [cmd for name, cmd in calls if name == "book"]
        self.assertEqual(len(book_calls), 1)
        cmd = book_calls[0]
        self.assertIn("--journal", cmd)
        self.assertEqual(cmd[cmd.index("--journal") + 1], regen_journal)
        self.assertIn("--out-dir", cmd)
        self.assertEqual(cmd[cmd.index("--out-dir") + 1], self.regen_dir)
        self.assertNotIn("--regen-time", cmd)
        # The manifest is under the regen folder and the pool lists were
        # written into the regen verdicts file.
        self.assertTrue(os.path.exists(os.path.join(
            self.regen_dir, "regen_manifest.json")))
        data = json.load(open(os.path.join(self.tmp, "verdicts.json")))
        self.assertEqual(len(data["strongest_5"]), 5)
        # Test-change-reason: lane 191, 25 Dec 2026. The
        # post-merge gate used to delete the six kicked-off
        # verdicts and the two verdicts inside the thirty
        # minute buffer, which left listed fixtures
        # unaccounted in the checklist count and the
        # all-fixtures report. Every listed fixture now
        # stays on the board exactly once, and the eight
        # excluded fixtures stand as named No bet rows that
        # cannot reach a slip or a booking.
        self.assertEqual(len(data["verdicts"]), 184)
        by_id = {v["eventId"]: v for v in data["verdicts"]}
        for event_id in ("sr:match:76942650",
                         "sr:match:111111114717280"):
            row = by_id[event_id]
            self.assertEqual(row["verdict"], "NO_BET")
            self.assertIn(row["no_bet_reason_code"],
                          ("kicked_off", "buffer"))
            self.assertFalse(row["slip_eligible"])
            self.assertIsNone(row["market"])
        # The Arbiter producer step ran after the board gate and
        # before the final slip rebuild. In this wiring test the
        # step runner is faked, so promotion itself is proven by
        # the end to end test and the producer contract tests.
        arbiter_calls = [cmd for name, cmd in calls
                         if name.startswith("arbiter")]
        self.assertEqual(len(arbiter_calls), 1)
        self.assertIn("arbiter_producer.py",
                      " ".join(arbiter_calls[0]))
        # NE15: the full step-6 order ran — story (live) and consensus
        # before the Goal Verifier, checklist last as the final gate.
        # M4: the slip-build step runs after the post-merge gate
        # (analyse) and before verify. F-322: after verify promotes
        # the swapped board, the board gate re-runs and slips are
        # rebuilt from the gated board before report/book.
        names = [name for name, _ in calls]
        # Test-change-reason: P0 20 Dec 2026. The story stage loads
        # events_story.json, so slim and the 400 MB preflight run
        # right before it, in that order.
        # Test-change-reason: lane 185 adds the exact Arbiter
        # final odds refresh after promotion and before the
        # final slip rebuild, because the 25 December 2026
        # regeneration promoted finals at thirteen hour old
        # odds and every non-Lottery slip then emptied as stale.
        # Test-change-reason: lane 195 adds the ordinary
        # pre-verify selection odds refresh and a slip rebuild
        # after consensus and before verify, because the same
        # day regeneration withheld systemically when
        # preliminary prices met a previous generation fresh
        # comparator snapshot at the self-check.
        self.assertEqual(names, ["acquire", "enrich", "analyse",
                                 "slips (rebuild slips.json from the new "
                                 "builder)",
                                 "slim (events_story.json)",
                                 "preflight-story (400 MB gate)",
                                 "story (story engine --live)", "consensus",
                                 "odds refresh (pre-verify selections)",
                                 "slips (rebuild slips.json from the new "
                                 "builder)",
                                 "verify (engine self-check)",
                                 "board gate (post-self-check swaps)",
                                 "arbiter (promote finals)",
                                 "odds refresh (Arbiter finals)",
                                 "slips (rebuild slips.json from the new "
                                 "builder)",
                                 "report",
                                 "checklist (pre-booking gate)",
                                 "book",
                                 "checklist (final gate)"])
        slips_calls = [cmd for name, cmd in calls
                       if name.startswith("slips")]
        # Test-change-reason: lane 195 rebuilds slips after
        # the pre-verify odds refresh as well, so three slip
        # rebuilds run in one regeneration: after the
        # post-merge gate, after the pre-verify refresh, and
        # after the Arbiter final refresh.
        self.assertEqual(len(slips_calls), 3)
        self.assertIn("build_report.py", " ".join(slips_calls[0]))
        self.assertIn("--slips-only", slips_calls[0])
        story_cmd = [cmd for name, cmd in calls
                     if name.startswith("story")][0]
        self.assertIn("--live", story_cmd)
        # Test-change-reason: Q8 one-engine entry replaces the
        # standalone selector CLI; the regen story step must now
        # name one_engine.py, and must not name the deprecated
        # selector entry.
        self.assertIn("one_engine.py", " ".join(story_cmd))
        self.assertIn("events_story.json", story_cmd)
        self.assertNotIn("events.json", story_cmd)
        for label in ("slim (events_story.json)",
                      "preflight-story (400 MB gate)",
                      "story (story engine --live)"):
            cmd = [c for name, c in calls if name == label][0]
            self.assertEqual(cmd[0], sys.executable, label)
        self.assertNotIn("story_selector.py", " ".join(story_cmd))
        consensus_cmd = [cmd for name, cmd in calls
                         if name == "consensus"][0]
        self.assertIn("build_consensus.py", " ".join(consensus_cmd))
        verify_cmd = [cmd for name, cmd in calls
                      if name.startswith("verify")][0]
        self.assertIn("engine_selfcheck.py", " ".join(verify_cmd))
        self.assertNotIn("goat_verifier.py", " ".join(verify_cmd))
        # Test-change-reason: two checklist passes now run, the
        # named pre-booking gate before booking and the final
        # gate after it. Each command is pinned by its exact
        # step name, and only the pre-booking pass carries the
        # pre-booking flag.
        prebooking_cmd = [cmd for name, cmd in calls
                          if name == "checklist (pre-booking gate)"][0]
        self.assertIn("--pre-booking", prebooking_cmd)
        checklist_cmd = [cmd for name, cmd in calls
                         if name == "checklist (final gate)"][0]
        self.assertNotIn("--pre-booking", checklist_cmd)
        self.assertIn("--verifier", checklist_cmd)
        self.assertEqual(
            checklist_cmd[checklist_cmd.index("--verifier") + 1],
            "engine_selfcheck_result_2026-12-02.json")
        # Dry-run: no --final (there is no booking file yet; the book
        # items are PENDING by design and --final would abort the preview).
        self.assertNotIn("--final", checklist_cmd)


class TestRegenStepTimeout(unittest.TestCase):
    """Every regeneration step is bounded and fails by name.

    The Arbiter producer step ran past seven minutes at high CPU
    with no output on 23 Dec 2026 because run_step had no timeout.
    These tests use small deterministic commands, never a live model
    or the network, and prove the slow, unavailable and malformed
    cases each stop inside the bound with the step named. No
    assertion in the end to end test is weakened by this bound: the
    default bound is thirty minutes for one step.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ne14-regen-timeout-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_slow_step_times_out_named_and_kills_its_tree(self):
        import time
        pid_path = os.path.join(self.tmp, "grandchild.pid")
        script = (
            "import subprocess, sys, time\n"
            "child = subprocess.Popen("
            "[sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "open(%r, 'w').write(str(child.pid))\n"
            "print('slow step started', flush=True)\n"
            "time.sleep(60)\n" % pid_path)
        start = time.monotonic()
        with self.assertRaises(rb.RegenError) as caught:
            rb.run_step("arbiter (promote finals)",
                        [sys.executable, "-c", script], self.tmp,
                        timeout_s=1)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 20)
        message = str(caught.exception)
        self.assertIn("arbiter (promote finals)", message)
        self.assertIn("timed out after 1 seconds", message)
        self.assertIn("slow step started", message)
        with open(pid_path, encoding="utf-8") as fh:
            grandchild_pid = int(fh.read())
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail("timed out step left grandchild %d running"
                      % grandchild_pid)

    def test_unavailable_command_fails_named_not_hung(self):
        missing = os.path.join(self.tmp, "no-such-step-binary")
        with self.assertRaises(rb.RegenError) as caught:
            rb.run_step("arbiter (promote finals)", [missing],
                        self.tmp, timeout_s=5)
        message = str(caught.exception)
        self.assertIn("arbiter (promote finals)", message)
        self.assertIn("could not start", message)
        self.assertIn(missing, message)

    def test_malformed_bound_fails_closed_before_running(self):
        marker = os.path.join(self.tmp, "step-ran")
        cmd = [sys.executable, "-c",
               "open(%r, 'w').write('ran')" % marker]
        for raw in ("soon", "0", "-5", "inf", "nan"):
            with mock.patch.dict(
                    os.environ,
                    {rb.STEP_TIMEOUT_ENV: raw}):
                with self.assertRaises(rb.RegenError) as caught:
                    rb.run_step("verify (engine self-check)", cmd,
                                self.tmp)
            self.assertIn(rb.STEP_TIMEOUT_ENV,
                          str(caught.exception))
            self.assertFalse(os.path.exists(marker), raw)

    def test_fast_step_and_failure_keep_their_old_shape(self):
        out = rb.run_step(
            "slips (rebuild slips.json from the new builder)",
            [sys.executable, "-c", "print('step output')"],
            self.tmp, timeout_s=30)
        self.assertEqual(out.returncode, 0)
        self.assertIn("step output", out.stdout)
        with self.assertRaises(rb.RegenError) as caught:
            rb.run_step("report",
                        [sys.executable, "-c",
                         "raise SystemExit(3)"],
                        self.tmp, timeout_s=30)
        self.assertIn("step report failed (exit 3)",
                      str(caught.exception))


class TestRegenGoverningEnvironment(unittest.TestCase):
    """Lane 185: the driver owns its pipeline environment.

    The 25 December 2026 regeneration first read the wrong run
    folder because GOAT_RUN_DIR was unset in the caller shell,
    then withheld because the cron rollout flags were unset in
    that same shell. A deterministic driver cannot depend on
    either accident of invocation.
    """

    def test_pipeline_env_sets_run_dir_and_governing_flags(self):
        regen_time = rb.parse_regen_time(
            "2026-12-25 11:11:00+01:00")
        env = rb.pipeline_env(
            "/tmp/run-2026-12-25",
            "/tmp/run-2026-12-25/regen_v2/regen_manifest.json",
            regen_time)
        self.assertEqual(env["GOAT_RUN_DIR"],
                         "/tmp/run-2026-12-25")
        self.assertEqual(
            env["GOAT_REGEN_MANIFEST"],
            "/tmp/run-2026-12-25/regen_v2/regen_manifest.json")
        self.assertEqual(env["GOAT_REGEN_TIME_WAT"],
                         "2026-12-25T11:11:00+01:00")
        for flag in ("GOAT_PHASE1_NEW_FAMILIES",
                     "GOAT_PHASE2_STORY_FIRST",
                     "GOAT_PHASE4_PRICE_BLIND_RANKING",
                     "GOAT_PHASE5_VERIFIER_FOLDIN",
                     "GOAT_PHASE7_OBJECTIVE",
                     "GOAT_BATCHC_CORNERS_NB"):
            self.assertEqual(env[flag], "1", flag)
        for flag in ("GOAT_PHASE3_EDGE_GATE",
                     "GOAT_PHASE6_ADVISOR",
                     "GOAT_D42_NON_SENIOR_EXCLUSION"):
            self.assertIsNone(env[flag], flag)
        self.assertEqual(
            set(rb.ROLLOUT_FLAGS),
            {"GOAT_PHASE1_NEW_FAMILIES",
             "GOAT_PHASE2_STORY_FIRST",
             "GOAT_PHASE3_EDGE_GATE",
             "GOAT_PHASE4_PRICE_BLIND_RANKING",
             "GOAT_PHASE5_VERIFIER_FOLDIN",
             "GOAT_PHASE6_ADVISOR",
             "GOAT_PHASE7_OBJECTIVE",
             "GOAT_BATCHC_CORNERS_NB",
             "GOAT_D42_NON_SENIOR_EXCLUSION"})

    def test_run_step_none_env_value_deletes_caller_flag(self):
        with mock.patch.dict(
                os.environ,
                {"GOAT_PHASE3_EDGE_GATE": "1",
                 "GOAT_RUN_DIR": "/wrong/run"}):
            out = rb.run_step(
                "enrich",
                [sys.executable, "-c",
                 "import os; print(os.environ.get("
                 "'GOAT_PHASE3_EDGE_GATE')); "
                 "print(os.environ.get('GOAT_RUN_DIR'))"],
                tempfile.gettempdir(),
                {"GOAT_PHASE3_EDGE_GATE": None,
                 "GOAT_RUN_DIR": "/right/run"},
                timeout_s=30)
        self.assertEqual(out.stdout.splitlines(),
                         ["None", "/right/run"])

    def test_arbiter_refresh_runs_before_final_slips(self):
        tmp = tempfile.mkdtemp(prefix="lane185-regen-order-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
            json.dump({"verdicts": []}, fh)
        calls = []

        def fake_run_step(name, cmd, run_dir, env_extra=None):
            calls.append((name, list(cmd), dict(env_extra or {})))
            if name.startswith("arbiter"):
                with open(os.path.join(
                        run_dir, "verdicts.json"), "w") as fh:
                    json.dump({"verdicts": [],
                               "arbiter_promoted": True}, fh)
            return mock.Mock()

        env = rb.pipeline_env(
            tmp, os.path.join(tmp, "regen_manifest.json"),
            rb.parse_regen_time("2026-12-25 11:11:00+01:00"))
        with mock.patch.object(rb, "run_step",
                               side_effect=fake_run_step), \
                mock.patch.object(rb, "build_slips_file") as slips:
            rb.apply_post_verify_gate(
                tmp, env, "remaining-fixtures",
                date="2026-12-25")
        self.assertEqual(
            [name for name, _cmd, _env in calls],
            ["board gate (post-self-check swaps)",
             "arbiter (promote finals)",
             "odds refresh (Arbiter finals)"])
        refresh_cmd = calls[-1][1]
        self.assertIn("refresh_selection_odds.py",
                      " ".join(refresh_cmd))
        for flag in ("--run-dir", "--date", "--arbiter-final",
                     "--no-regate",
                     "--invalidate-priced-board",
                     "--buffer-minutes"):
            self.assertIn(flag, refresh_cmd)
        self.assertEqual(
            refresh_cmd[refresh_cmd.index("--date") + 1],
            "2026-12-25")
        self.assertEqual(
            refresh_cmd[
                refresh_cmd.index("--buffer-minutes") + 1],
            "30")
        self.assertEqual(calls[-1][2]["GOAT_RUN_DIR"], tmp)
        slips.assert_called_once_with(
            tmp, env, "remaining-fixtures")

    def test_regeneration_refreshes_audit_before_final_slip_rebuild(self):
        tmp = tempfile.mkdtemp(prefix="lane675-regen-audit-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
            json.dump({"verdicts": []}, fh)
        order = []

        def fake_run_step(name, cmd, run_dir, env_extra=None):
            order.append(name)
            if name.startswith("arbiter"):
                with open(os.path.join(
                        run_dir, "verdicts.json"), "w") as fh:
                    json.dump({"verdicts": [],
                               "arbiter_promoted": True}, fh)
            return mock.Mock()

        def fake_audit(run_dir, env_extra=None):
            order.append("bound audit refresh")
            return {"bound": [], "stale": [],
                    "withheld": False, "plain": ""}

        env = rb.pipeline_env(
            tmp, os.path.join(tmp, "regen_manifest.json"),
            rb.parse_regen_time("2026-12-25 20:38:00+01:00"))
        with mock.patch.object(rb, "run_step",
                               side_effect=fake_run_step), \
                mock.patch.object(
                    rb, "apply_bound_audit_refresh",
                    side_effect=fake_audit), \
                mock.patch.object(
                    rb, "build_slips_file",
                    side_effect=lambda *a: order.append(
                        "final slip rebuild")):
            rb.apply_post_verify_gate(
                tmp, env, "remaining-fixtures",
                date="2026-12-25")
        self.assertEqual(order, [
            "board gate (post-self-check swaps)",
            "arbiter (promote finals)",
            "odds refresh (Arbiter finals)",
            "bound audit refresh",
            "final slip rebuild"])


if __name__ == "__main__":
    unittest.main()
