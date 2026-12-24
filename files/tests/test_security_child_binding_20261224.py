import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aimode_backfill_schedule as sched
import google_ai_mode as gam

NOW = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)


def gap(event, hours=6):
    return {"event_id": event, "field": "xg.home",
            "query": "%s expected goals" % event,
            "kickoff_utc": (NOW + timedelta(hours=hours)).isoformat(),
            "market_count": 100, "severity": 2}


class FakeClock:
    def __init__(self):
        self.now = NOW.timestamp()
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class FakeProcess:
    def __init__(self, result, returncode=0, pid=None):
        self._result = result
        self.returncode = returncode
        self.pid = pid

    def wait(self, timeout=None):
        return self.returncode

    def poll(self):
        return self.returncode

    def terminate(self):
        pass

    def kill(self):
        pass

    def result(self):
        return self._result


def bound_result(agent_id, route, nonce, answers, tasks=None, **extra):
    row = {"status": "complete", "exit_code": 0, "agent_id": agent_id,
           "route": route, "nonce": nonce, "answers": answers,
           "assigned_task_ids": [t.task_id for t in (tasks or [])],
           "query_hashes": {t.task_id: sched.query_hash(t.query)
                            for t in (tasks or [])},
           "answer_hashes": {tid: sched.answer_hash(answer)
                             for tid, answer in answers.items()},
           "kickoffs": {t.task_id: t.kickoff_utc
                        for t in (tasks or [])},
           "pending_task_ids": []}
    row.update(extra)
    return row


class ChildBindingTest(unittest.TestCase):
    def test_unassigned_answer_rejected_named_assigned_merges(self):
        tasks = sched.build_queue([gap("e1"), gap("e2")])
        routes = [sched.Route("vm:shared", pages=1)]
        launches = []

        def launcher(route, task_ids, agent_id, nonce=None):
            launches.append((route, list(task_ids), agent_id, nonce))
            if len(launches) == 1:
                # Only e1 is assigned in a one-page shard? Both may be
                # assigned, so answer e1 plus an invented task id.
                return FakeProcess(bound_result(
                    agent_id, route, nonce,
                    {tasks[0].task_id: "ok", "f" * 20: "planted",
                     tasks[1].task_id: "also-assigned"}, tasks=tasks), 0)
            return FakeProcess(bound_result(agent_id, route, nonce, {}), 0)

        merged = {}
        result = sched.supervise_route_agents(
            tasks, routes, launcher,
            lambda t, a: merged.update({t.task_id: a}),
            lambda t: {}, load1=7.5, clock=FakeClock(),
            sleep=lambda s: None, max_rounds=1)
        self.assertEqual(merged[tasks[0].task_id], "ok")
        self.assertNotIn("f" * 20, merged)
        self.assertIn("f" * 20, result["rejected_task_ids"])
        self.assertIn("f" * 20, result["agents"][0]["rejected_task_ids"])
        # Strong agent id: full uuid hex, not eight characters.
        self.assertRegex(launches[0][2], r"^agent-[0-9a-f]{32}$")
        self.assertTrue(launches[0][3] and len(launches[0][3]) >= 32)

    def test_wrong_agent_route_nonce_or_pid_rejects_all_answers(self):
        for field, bad in (("agent_id", "agent-other"),
                           ("route", "cloud:shared"),
                           ("nonce", "wrong-nonce"),
                           ("pid", 999999)):
            with self.subTest(field=field):
                tasks = sched.build_queue([gap("e1")])
                routes = [sched.Route("vm:shared", pages=1)]

                def launcher(route, task_ids, agent_id, nonce=None):
                    row = bound_result(agent_id, route, nonce,
                                       {tasks[0].task_id: "planted"}, tasks=tasks)
                    row[field] = bad
                    return FakeProcess(row, 0, pid=4242)

                merged = {}
                result = sched.supervise_route_agents(
                    tasks, routes, launcher,
                    lambda t, a: merged.update({t.task_id: a}),
                    lambda t: {}, clock=FakeClock(),
                    sleep=lambda s: None, max_rounds=1)
                self.assertEqual(merged, {})
                self.assertEqual(tasks[0].status, "pending")
                self.assertIn(tasks[0].task_id,
                              result["rejected_task_ids"])
                self.assertTrue(result["agents"][0]["binding_error"])

    def test_preplanted_result_cleared_and_nonce_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "agent_results" / "agent-x.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"answers": {"q": "stale"}}))
            gam._prepare_agent_result_path(path)
            self.assertFalse(path.exists())
            # Symlink result path is refused, never followed.
            target = Path(tmp) / "target.json"
            target.write_text("{}")
            path.symlink_to(target)
            with self.assertRaises(ValueError):
                gam._prepare_agent_result_path(path)
        # A result file with the wrong nonce merges nothing.
        task = sched.build_queue([gap("e1")])[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            path.write_text(json.dumps(bound_result(
                "agent-a", "vm:shared", "stale-nonce",
                {task.task_id: "planted"})))
            handle = gam._ResultProcess(
                FakeProcess({}, sched.EXIT_CHILD_CRASH), path, [task],
                agent_id="agent-a", route="vm:shared", nonce="fresh")
            result = handle.result()
        self.assertEqual(result["answers"], {})
        self.assertIn(task.task_id, result["rejected_task_ids"])
        self.assertTrue(result["binding_error"])

    def test_consumed_only_by_real_reader_readback(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]

        def launcher(route, task_ids, agent_id, nonce=None):
            return FakeProcess(bound_result(
                agent_id, route, nonce, {tasks[0].task_id: 1.4}, tasks=tasks), 0)

        buckets = {}
        result = sched.supervise_route_agents(
            tasks, routes, launcher,
            lambda t, a: buckets.update({t.event_id: {"xg": {"home": a}}}),
            lambda t: buckets.get(t.event_id, {}),
            clock=FakeClock(), sleep=lambda s: None)
        # Scheduler self-wrap readback is not consumption.
        self.assertEqual(result["census"]["merged"], 1)
        self.assertEqual(result["census"]["consumed"], 0)
        # No reader, no change, or missing after value: refused.
        self.assertFalse(sched.stamp_consumed_by_reader(
            tasks[0], "", None, 1.4))
        self.assertFalse(sched.stamp_consumed_by_reader(
            tasks[0], "story_selector", 1.4, 1.4))
        self.assertFalse(sched.stamp_consumed_by_reader(
            tasks[0], "story_selector", None, None))
        self.assertTrue(sched.stamp_consumed_by_reader(
            tasks[0], "story_selector", None, 1.4))
        self.assertEqual(tasks[0].status, "consumed")
        self.assertEqual(tasks[0].consumed_by, "story_selector")
        self.assertEqual(sched.census(tasks)["consumed"], 1)

    def test_cooldown_and_expired_are_parent_owned(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]
        clock = FakeClock()

        def launcher(route, task_ids, agent_id, nonce=None):
            row = bound_result(
                agent_id, route, nonce, {},
                status="complete", exit_code=sched.EXIT_CAPTCHA,
                cooldown_until=clock() + 999999,
                expired_task_ids=["invented", tasks[0].task_id])
            return FakeProcess(row, sched.EXIT_CAPTCHA)

        result = sched.supervise_route_agents(
            tasks, routes, launcher, lambda t, a: None, lambda t: {},
            clock=clock, sleep=lambda s: None, max_rounds=1)
        self.assertEqual(result["agents"][0]["status"], "captcha")
        self.assertEqual(routes[0].cooldown_until,
                         clock() + sched.ROUTE_COOLDOWN_S)
        self.assertEqual(result["expired_task_ids"], [])
        self.assertEqual(tasks[0].status, "pending")

    def test_close_failure_is_honest(self):
        class BadAsker:
            def close(self):
                raise RuntimeError("browser stuck")

        record = sched.close_asker(BadAsker())
        self.assertFalse(record["closed"])
        self.assertTrue(record["close_failed"])
        self.assertIn("browser stuck", record["errors"][0])

        class NoClose:
            pass

        record = sched.close_asker(NoClose())
        self.assertFalse(record["closed"])
        self.assertTrue(record["close_failed"])

    def test_nonce_never_written_to_checkpoint(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]
        seen = {}

        def launcher(route, task_ids, agent_id, nonce=None):
            seen["nonce"] = nonce
            return FakeProcess(bound_result(
                agent_id, route, nonce, {tasks[0].task_id: "ok"},
                tasks=tasks), 0)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.json"
            sched.supervise_route_agents(
                tasks, routes, launcher, lambda t, a: None,
                lambda t: {}, clock=FakeClock(), sleep=lambda s: None,
                checkpoint=sched.Checkpoint(path))
            text = path.read_text()
        self.assertNotIn(seen["nonce"], text)


class CheckpointStrictTest(unittest.TestCase):
    def _saved(self, tmp):
        tasks = sched.build_queue([gap("e1"), gap("e2")])
        tasks[0].status = "merged"
        tasks[0].answer = "cached"
        tasks[0].fetched_at = NOW.isoformat()
        path = Path(tmp) / "checkpoint.json"
        sched.Checkpoint(path).save(
            tasks, [sched.Route("vm:shared")],
            metadata={"date": "2026-12-24"})
        return path

    def _tamper(self, path, fn):
        payload = json.loads(path.read_text())
        fn(payload)
        path.write_text(json.dumps(payload))

    def test_strict_schema_and_hash_refusals(self):
        cases = {
            "extra_key": lambda p: p["tasks"][0].update(evil=1),
            "wrong_status": lambda p: p["tasks"][0].update(
                status="done-ish"),
            "attempts_type": lambda p: p["tasks"][0].update(
                attempts="two"),
            "answer_hash": lambda p: p["tasks"][0].update(
                answer="tampered"),
            "query_hash": lambda p: p["tasks"][0].update(
                query="different query"),
            "task_id": lambda p: p["tasks"][0].update(
                task_id="0" * 20),
            "route_extra": lambda p: p["routes"][0].update(evil=1),
            "top_extra": lambda p: p.update(evil=1),
            "oversized": lambda p: p["tasks"][0].update(
                answer="x" * (sched.MAX_ANSWER_BYTES + 1)),
        }
        for name, fn in cases.items():
            with self.subTest(name=name), \
                    tempfile.TemporaryDirectory() as tmp:
                path = self._saved(tmp)
                self._tamper(path, fn)
                with self.assertRaises(ValueError):
                    sched.Checkpoint(path).load(
                        expected_date="2026-12-24")

    def test_stale_date_and_same_query_later_date_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._saved(tmp)
            with self.assertRaises(ValueError):
                sched.Checkpoint(path).load(expected_date="2026-12-25")
            entries = [{"tier": "referee_injuries_shared",
                        "eventId": "e1", "query": "e1 expected goals",
                        "kickoff_utc": (NOW + timedelta(
                            hours=6)).isoformat()}]
            with self.assertRaises(ValueError):
                gam.write_route_agent_checkpoint(
                    path, entries, metadata={"date": "2026-12-25"})

    def test_changed_kickoff_does_not_inherit_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.json"
            entry = {"tier": "referee_injuries_shared", "eventId": "e1",
                     "query": "q1",
                     "kickoff_utc": "2026-12-24T20:00:00+00:00"}
            tasks, _ = gam.write_route_agent_checkpoint(
                path, [entry], metadata={"date": "2026-12-24"})
            tasks[0].status = "merged"
            tasks[0].answer = "old"
            tasks[0].fetched_at = NOW.isoformat()
            sched.Checkpoint(path).save(
                tasks, [], metadata={"date": "2026-12-24"})
            moved = dict(entry,
                         kickoff_utc="2026-12-24T22:00:00+00:00")
            tasks, _ = gam.write_route_agent_checkpoint(
                path, [moved], metadata={"date": "2026-12-24"})
        self.assertEqual(tasks[0].status, "pending")
        self.assertIsNone(tasks[0].answer)
        self.assertIn("kickoff", tasks[0].last_error)

    def test_checkpoint_lock_parallel_saves_and_private_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.json"
            errors = []

            def save_many(event):
                try:
                    for _ in range(15):
                        tasks = sched.build_queue([gap(event)])
                        sched.Checkpoint(path).save(
                            tasks, [], metadata={"date": "2026-12-24"})
                        sched.Checkpoint(path).load(
                            expected_date="2026-12-24")
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=save_many, args=(e,))
                       for e in ("e1", "e2")]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            mode = path.stat().st_mode & 0o777
            loaded, _ = sched.Checkpoint(path).load(
                expected_date="2026-12-24")
        self.assertEqual(errors, [])
        self.assertEqual(len(loaded), 1)
        self.assertEqual(mode, 0o600)


class ChildProcessHardeningTest(unittest.TestCase):
    def test_child_env_is_allowlist_without_secrets(self):
        base = {"PATH": "/usr/bin", "HOME": "/home/x", "LANG": "en_GB",
                "https_proxy": "http://127.0.0.1:18080",
                "SECRET_TOKEN": "do-not-pass", "AWS_SECRET": "nope"}
        env = gam._child_env("agent-a", "/tmp/profile", "nonce-1",
                             base_env=base)
        self.assertNotIn("SECRET_TOKEN", env)
        self.assertNotIn("AWS_SECRET", env)
        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertEqual(env["https_proxy"], "http://127.0.0.1:18080")
        self.assertEqual(env["AIMODE_AGENT_NONCE"], "nonce-1")

    def test_terminate_kills_whole_process_group(self):
        code = ("import subprocess,sys,time;"
                "p=subprocess.Popen([sys.executable,'-c',"
                "'import time;time.sleep(30)']);"
                "print(p.pid,flush=True);time.sleep(30)")
        process = subprocess.Popen(
            [sys.executable, "-c", code], stdout=subprocess.PIPE,
            text=True, start_new_session=True)
        grandchild = int(process.stdout.readline().strip())
        handle = gam._ChildProcess(process, Path("/tmp/no-result.json"))
        try:
            handle.terminate()
            process.wait(timeout=5)
            deadline = time.time() + 5
            alive = True
            while time.time() < deadline:
                try:
                    os.kill(grandchild, 0)
                except ProcessLookupError:
                    alive = False
                    break
                time.sleep(0.05)
            self.assertFalse(alive, "grandchild survived terminate")
        finally:
            for pid in (grandchild, process.pid):
                try:
                    os.kill(pid, 9)
                except (ProcessLookupError, PermissionError):
                    pass
            if process.stdout:
                process.stdout.close()


class ReviewFindings1721Test(unittest.TestCase):
    def test_bare_captcha_word_in_lawful_json_is_not_blocked(self):
        lawful = json.dumps({"team": "Alpha", "note":
                             "no captcha issue, referee confirmed",
                             "xgf_per_match": 1.4})
        self.assertFalse(sched.is_blocked_answer(lawful))
        self.assertFalse(sched.is_blocked_answer(
            '{"injuries": [{"player": "Captcha Silva"}]}'))
        self.assertTrue(sched.is_blocked_answer(
            "Our systems have detected unusual traffic. "
            "Please complete the captcha."))
        self.assertTrue(sched.is_blocked_answer(
            "I'm not a robot - reCAPTCHA"))
        self.assertTrue(sched.is_blocked_answer("captcha"))

    def test_close_failure_on_captcha_attempt_is_honest(self):
        tasks = sched.build_queue([gap("e1")])

        class BadAsker:
            def ask(self, query):
                return "detected unusual traffic, captcha"

            def close(self):
                raise RuntimeError("browser stuck")

        result = sched.run_route_agent_attempt(
            tasks, "vm:shared", "agent-a",
            asker_factory=lambda route, aid: BadAsker(),
            merge=lambda t, a: None, bucket_for=lambda t: {},
            clock=FakeClock())
        self.assertEqual(result["exit_code"], sched.EXIT_CAPTCHA)
        self.assertFalse(result["closed"])
        self.assertTrue(result["close_failed"])
        self.assertIn("browser stuck", result["close_errors"][0])
        self.assertEqual(tasks[0].status, "pending")

    def test_pairing_query_hash_and_assigned_set_verified(self):
        for mutate in ("query_hash", "assigned_set", "missing_hash"):
            with self.subTest(mutate=mutate):
                tasks = sched.build_queue([gap("e1")])
                routes = [sched.Route("vm:shared", pages=1)]

                def launcher(route, task_ids, agent_id, nonce=None):
                    row = bound_result(
                        agent_id, route, nonce,
                        {tasks[0].task_id: "ok"}, tasks=tasks)
                    if mutate == "query_hash":
                        row["query_hashes"][tasks[0].task_id] = "0" * 64
                    elif mutate == "assigned_set":
                        row["assigned_task_ids"] = ["f" * 20]
                    else:
                        row["query_hashes"] = {}
                    return FakeProcess(row, 0)

                merged = {}
                result = sched.supervise_route_agents(
                    tasks, routes, launcher,
                    lambda t, a: merged.update({t.task_id: a}),
                    lambda t: {}, clock=FakeClock(),
                    sleep=lambda s: None, max_rounds=1)
                self.assertEqual(merged, {})
                self.assertIn(tasks[0].task_id,
                              result["rejected_task_ids"])
                self.assertTrue(result["agents"][0]["binding_error"])

    def test_repeated_launch_failure_stops_all_routes_unhealthy(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]
        launches = []

        def launcher(route, task_ids, agent_id, nonce=None):
            launches.append(agent_id)
            raise RuntimeError("cannot spawn browser child")

        result = sched.supervise_route_agents(
            tasks, routes, launcher, lambda t, a: None, lambda t: {},
            clock=FakeClock(), sleep=lambda s: None)
        self.assertEqual(result["status"], "all_routes_unhealthy")
        self.assertLessEqual(len(launches), 3)
        self.assertFalse(routes[0].healthy)
        self.assertEqual(tasks[0].status, "pending")

    def test_parallel_shards_all_launch_before_any_wait(self):
        tasks = sched.build_queue([gap("e1"), gap("e2"), gap("e3")])
        routes = [sched.Route("vm:shared", pages=3)]
        order = []

        class OrderedProcess(FakeProcess):
            def wait(self, timeout=None):
                order.append(("wait", self._result["agent_id"]))
                return 0

        def launcher(route, task_ids, agent_id, nonce=None):
            order.append(("launch", agent_id))
            assigned = [t for t in tasks if t.task_id in task_ids]
            row = bound_result(
                agent_id, route, nonce,
                {t.task_id: "ok" for t in assigned}, tasks=assigned)
            return OrderedProcess(row, 0)

        result = sched.supervise_route_agents(
            tasks, routes, launcher, lambda t, a: None, lambda t: {},
            load1=0.0, clock=FakeClock(), sleep=lambda s: None)
        kinds = [kind for kind, _ in order]
        self.assertEqual(kinds[:3], ["launch"] * 3)
        self.assertEqual(kinds[3:], ["wait"] * 3)
        self.assertEqual(result["census"]["merged"], 3)

    def test_checkpoint_and_route_lock_parallel_supervisors(self):
        # Two kind supervisors share checkpoint and route objects.
        # Every merged answer must survive in the final checkpoint
        # and captcha counts must not lose increments.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.json"
            checkpoint = sched.Checkpoint(path)
            routes = [sched.Route("vm:shared", pages=1),
                      sched.Route("vm:stats", pages=1)]
            groups = []
            for index, route in enumerate(routes):
                tasks = sched.build_queue(
                    [gap("g%d-e%d" % (index, i)) for i in range(4)])
                groups.append((tasks, route))
            all_tasks = [t for tasks, _ in groups for t in tasks]
            checkpoint.save(all_tasks, routes,
                            metadata={"date": "2026-12-24"})
            errors = []

            def run(tasks, route):
                def launcher(route_name, task_ids, agent_id,
                             nonce=None):
                    assigned = [t for t in tasks
                                if t.task_id in task_ids]
                    row = bound_result(
                        agent_id, route_name, nonce,
                        {t.task_id: "ok" for t in assigned},
                        tasks=assigned)
                    return FakeProcess(row, 0)
                try:
                    sched.supervise_route_agents(
                        tasks, routes, launcher, lambda t, a: None,
                        lambda t: {}, load1=7.5, clock=FakeClock(),
                        sleep=lambda s: None, checkpoint=checkpoint,
                        checkpoint_state=lambda: (
                            all_tasks, routes,
                            {"date": "2026-12-24"}),
                        shard_routes=[route])
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=run, args=group)
                       for group in groups]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            checkpoint.save(all_tasks, routes,
                            metadata={"date": "2026-12-24"})
            loaded, _ = checkpoint.load(expected_date="2026-12-24")
        self.assertEqual(errors, [])
        self.assertEqual(
            sum(1 for t in loaded if t.status == "merged"), 8)


class IndependentReviewFixTest(unittest.TestCase):
    def test_complete_no_progress_stops_unhealthy(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]
        launches = []

        def launcher(route, task_ids, agent_id, nonce=None):
            launches.append(agent_id)
            return FakeProcess(bound_result(
                agent_id, route, nonce, {}, tasks=tasks,
                pending_task_ids=task_ids), 0)

        result = sched.supervise_route_agents(
            tasks, routes, launcher, lambda t, a: None, lambda t: {},
            clock=FakeClock(), sleep=lambda s: None)
        self.assertEqual(result["status"], "all_routes_unhealthy")
        self.assertLessEqual(len(launches), 3)

    def test_malformed_result_types_are_binding_errors(self):
        for field, bad in (("pending_task_ids", 5),
                           ("empty_task_ids", [[1]]),
                           ("assigned_task_ids", [[1]]),
                           ("rejected_task_ids", 5)):
            with self.subTest(field=field):
                tasks = sched.build_queue([gap("e1")])
                routes = [sched.Route("vm:shared", pages=1)]

                def launcher(route, task_ids, agent_id, nonce=None):
                    row = bound_result(agent_id, route, nonce, {},
                                       tasks=tasks)
                    row[field] = bad
                    return FakeProcess(row, 0)

                result = sched.supervise_route_agents(
                    tasks, routes, launcher, lambda t, a: None,
                    lambda t: {}, clock=FakeClock(),
                    sleep=lambda s: None, max_rounds=1)
                self.assertTrue(result["agents"][0]["binding_error"])

    def test_missing_pid_and_empty_only_wrong_query_hash_reject(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]

        def launcher(route, task_ids, agent_id, nonce=None):
            row = bound_result(agent_id, route, nonce, {}, tasks=tasks)
            row["empty_task_ids"] = task_ids
            row["query_hashes"][tasks[0].task_id] = "0" * 64
            return FakeProcess(row, 0, pid=4242)

        result = sched.supervise_route_agents(
            tasks, routes, launcher, lambda t, a: None, lambda t: {},
            clock=FakeClock(), sleep=lambda s: None, max_rounds=1)
        self.assertTrue(result["agents"][0]["binding_error"])
        self.assertEqual(tasks[0].status, "pending")

    def test_empty_null_blocked_answers_do_not_merge(self):
        for answer in ("", None,
                       "detected unusual traffic, complete the captcha"):
            with self.subTest(answer=answer):
                tasks = sched.build_queue([gap("e1")])
                routes = [sched.Route("vm:shared", pages=1)]

                def launcher(route, task_ids, agent_id, nonce=None):
                    return FakeProcess(bound_result(
                        agent_id, route, nonce,
                        {tasks[0].task_id: answer}, tasks=tasks), 0)

                merged = {}
                result = sched.supervise_route_agents(
                    tasks, routes, launcher,
                    lambda t, a: merged.update({t.task_id: a}),
                    lambda t: {}, clock=FakeClock(),
                    sleep=lambda s: None, max_rounds=1)
                self.assertEqual(merged, {})
                self.assertNotEqual(tasks[0].status, "merged")
                self.assertIn(tasks[0].task_id,
                              result["rejected_task_ids"])

    def test_json_strong_captcha_markers_block(self):
        self.assertTrue(sched.is_blocked_answer(
            '{"status":"captcha","error":"detected unusual traffic"}'))
        self.assertTrue(sched.is_blocked_answer(
            '[{"note":"complete the captcha"}]'))
        self.assertFalse(sched.is_blocked_answer(
            '{"note":"captcha mentioned in passing"}'))

    def test_consumed_bound_to_answer(self):
        task = sched.build_queue([gap("e1")])[0]
        task.status = "merged"
        self.assertFalse(sched.stamp_consumed_by_reader(
            task, "story", None, "unrelated"))
        task.answer = 1.4
        self.assertFalse(sched.stamp_consumed_by_reader(
            task, "story", None, "unrelated"))
        self.assertTrue(sched.stamp_consumed_by_reader(
            task, "story", None, 2.8, readback=1.4))
        self.assertEqual(task.consumed_readback_hash,
                         sched.answer_hash(1.4))

    def test_invalid_calendar_date_and_fetched_at_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.json"
            tasks = sched.build_queue([gap("e1")])
            with self.assertRaises(ValueError):
                sched.Checkpoint(path).save(
                    tasks, [], metadata={"date": "2026-99-99"})
            tasks[0].status = "merged"
            tasks[0].answer = "x"
            tasks[0].fetched_at = "banana"
            with self.assertRaises(ValueError):
                sched.Checkpoint(path).save(
                    tasks, [], metadata={"date": "2026-12-24"})

    def test_oversized_result_file_refused(self):
        task = sched.build_queue([gap("e1")])[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            path.write_text('{"pad":"' + "x" * (9 * 1024 * 1024) + '"}')
            handle = gam._ResultProcess(
                FakeProcess({}, 0), path, [task], agent_id="a",
                route="vm:shared", nonce="n")
            result = handle.result()
        self.assertEqual(result["answers"], {})
        self.assertIn("too large", result["binding_error"])


if __name__ == "__main__":
    unittest.main()
