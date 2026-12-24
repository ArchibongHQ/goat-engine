import json
import os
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


def future_kickoff_utc(hours=6):
    """Kickoff safely outside the thirty-minute buffer at run time.

    The worker entrypoint is a child process and reads its own
    wall clock, so its fixture kickoff must be relative to real
    time. A fixed calendar kickoff turned these tests red in the
    lane 58 full suite once real time passed it on 24 December
    2026 evening, while the code correctly expired the tasks.
    """
    return (datetime.now(timezone.utc)
            + timedelta(hours=hours)).isoformat()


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


class FakeAsker:
    def __init__(self, agent_id, route, script, events):
        self.agent_id = agent_id
        self.route = route
        self.script = script
        self.events = events
        self.browser_id = "browser-%s" % agent_id
        self.closed = False
        events.append(("created", agent_id, route, self.browser_id))

    def ask(self, query):
        self.events.append(("ask", self.agent_id, query))
        return self.script(query)

    def close(self):
        self.closed = True
        self.events.append(("closed", self.agent_id, self.browser_id))


class FakeProcess:
    def __init__(self, result, returncode=0):
        self._result = result
        self.returncode = returncode
        self.terminated = False
        self.killed = False

    def wait(self, timeout=None):
        return self.returncode

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def result(self):
        return self._result


def bind(row, agent_id, route, nonce, tasks, task_ids):
    assigned = [t for t in tasks if t.task_id in task_ids]
    row.update(agent_id=agent_id, route=route, nonce=nonce,
               assigned_task_ids=list(task_ids),
               query_hashes={t.task_id: sched.query_hash(t.query)
                             for t in assigned},
               answer_hashes={tid: sched.answer_hash(answer)
                              for tid, answer
                              in (row.get("answers") or {}).items()},
               kickoffs={t.task_id: t.kickoff_utc for t in assigned})
    return row


class CaptchaChildAgentTest(unittest.TestCase):
    def test_captcha_closes_old_agent_and_new_process_resumes_pending(self):
        tasks = sched.build_queue([gap("e1"), gap("e2"), gap("e3")])
        routes = [sched.Route("vm:shared", pages=1),
                  sched.Route("cloud:shared", pages=1)]
        events = []
        launches = []
        buckets = {}

        def merge(task, answer):
            buckets.setdefault(task.event_id, {})["xg"] = {"home": answer}

        def launcher(route_name, task_ids, agent_id, nonce=None):
            launches.append((route_name, list(task_ids), agent_id))
            assigned = [t for t in tasks if t.task_id in task_ids]
            if route_name.startswith("vm"):
                script = lambda q: ("unusual traffic recaptcha"
                                    if "e2" in q else "answer:" + q)
            else:
                script = lambda q: "answer:" + q
            answers = {}

            def collect(task, answer):
                answers[task.task_id] = answer

            result = sched.run_route_agent_attempt(
                assigned, route_name, agent_id,
                asker_factory=lambda route, aid: FakeAsker(
                    aid, route, script, events),
                merge=collect,
                bucket_for=lambda task: {"xg": {"home": answers.get(
                    task.task_id)}},
                clock=FakeClock())
            result["answers"] = answers
            bind(result, agent_id, route_name, nonce, tasks, task_ids)
            return FakeProcess(result, result["exit_code"])

        result = sched.supervise_route_agents(
            tasks, routes, launcher, merge,
            lambda t: buckets.get(t.event_id, {}),
            load1=7.5, clock=FakeClock(), sleep=lambda s: None)

        self.assertEqual(result["census"]["merged"], 3)
        self.assertEqual([row[0] for row in launches],
                         ["vm:shared", "cloud:shared"])
        self.assertNotEqual(launches[0][2], launches[1][2])
        created = [row for row in events if row[0] == "created"]
        closed = [row for row in events if row[0] == "closed"]
        self.assertEqual(len(created), 2)
        self.assertNotEqual(created[0][3], created[1][3])
        self.assertIn(("closed", launches[0][2], created[0][3]), closed)
        # e1 answered before captcha is never asked again by child two.
        second_asks = [row[2] for row in events
                       if row[0] == "ask" and row[1] == launches[1][2]]
        self.assertFalse(any("e1" in q for q in second_asks))
        self.assertTrue(any("e2" in q for q in second_asks))
        vm = routes[0]
        self.assertEqual(vm.captcha_count, 1)
        self.assertGreater(vm.cooldown_until, NOW.timestamp())

    def test_all_routes_cooldown_named_and_expired_named(self):
        tasks = sched.build_queue([gap("live"), gap("gone", hours=0.2)])
        routes = [sched.Route("vm:shared", pages=1,
                              cooldown_until=NOW.timestamp() + 900)]
        result = sched.supervise_route_agents(
            tasks, routes,
            lambda *args: self.fail("cooldown route launched"),
            lambda task, answer: None, lambda task: {},
            clock=FakeClock(), sleep=lambda s: None)
        self.assertEqual(result["status"], "all_routes_cooldown")
        self.assertEqual(result["cooldown_routes"], ["vm:shared"])
        self.assertEqual(len(result["expired_task_ids"]), 1)
        self.assertEqual(result["census"]["pending"], 1)
        self.assertEqual(result["census"]["late_unmerged"], 1)

    def test_child_crash_resumes_with_different_agent_no_reask(self):
        tasks = sched.build_queue([gap("e1"), gap("e2")])
        routes = [sched.Route("vm:shared", pages=1)]
        launches = []

        def launcher(route_name, task_ids, agent_id, nonce=None):
            launches.append((route_name, list(task_ids), agent_id))
            if len(launches) == 1:
                first = tasks[0]
                return FakeProcess(bind({
                    "status": "crash", "exit_code": sched.EXIT_CHILD_CRASH,
                    "answers": {first.task_id: 1.4},
                    "pending_task_ids": [tasks[1].task_id],
                    "error": "segfault"}, agent_id, route_name, nonce,
                    tasks, task_ids), sched.EXIT_CHILD_CRASH)
            return FakeProcess(bind({
                "status": "complete", "exit_code": 0,
                "answers": {tasks[1].task_id: 1.5},
                "pending_task_ids": []}, agent_id, route_name, nonce,
                tasks, task_ids), 0)

        buckets = {}

        def merge(task, answer):
            buckets[task.event_id] = {"xg": {"home": answer}}

        result = sched.supervise_route_agents(
            tasks, routes, launcher, merge,
            lambda t: buckets.get(t.event_id, {}),
            clock=FakeClock(), sleep=lambda s: None)
        self.assertEqual(result["census"]["merged"], 2)
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0][2], launches[1][2])
        self.assertEqual(launches[1][1], [tasks[1].task_id])

    def test_checkpoint_atomic_and_answered_resume_state(self):
        tasks = sched.build_queue([gap("e1"), gap("e2")])
        tasks[0].status = "answered"
        tasks[0].answer = "cached"
        tasks[0].fetched_at = NOW.isoformat()
        routes = [sched.Route("vm:shared", cooldown_until=123)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.json"
            checkpoint = sched.Checkpoint(path)
            checkpoint.save(tasks, routes, metadata={"agents": ["a1"]})
            self.assertFalse(list(Path(tmp).glob("*.tmp*")))
            loaded, loaded_routes = checkpoint.load()
            state = checkpoint.load_state()
        self.assertEqual(loaded[0].status, "answered")
        self.assertEqual(loaded[0].answer, "cached")
        self.assertEqual(loaded_routes[0].cooldown_until, 123)
        self.assertEqual(state["metadata"]["agents"], ["a1"])


    def test_cooldown_wait_spawns_different_agent_after_route_rests(self):
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]
        clock = FakeClock()
        launches = []

        def launcher(route_name, task_ids, agent_id, nonce=None):
            launches.append(agent_id)
            if len(launches) == 1:
                return FakeProcess(bind({
                    "status": "captcha", "exit_code": sched.EXIT_CAPTCHA,
                    "answers": {}, "pending_task_ids": task_ids,
                    "cooldown_until": clock() + 900}, agent_id,
                    route_name, nonce, tasks, task_ids),
                    sched.EXIT_CAPTCHA)
            return FakeProcess(bind({
                "status": "complete", "exit_code": 0,
                "answers": {tasks[0].task_id: 1.2},
                "pending_task_ids": []}, agent_id, route_name, nonce,
                tasks, task_ids), 0)

        buckets = {}
        result = sched.supervise_route_agents(
            tasks, routes, launcher,
            lambda task, answer: buckets.update(
                {task.event_id: {"xg": {"home": answer}}}),
            lambda task: buckets.get(task.event_id, {}),
            clock=clock, sleep=clock.sleep,
            wait_until_epoch=clock() + 1000)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0], launches[1])
        self.assertEqual(clock.slept, [900])


    def test_parent_terminates_hung_child_then_replaces_it(self):
        import subprocess
        tasks = sched.build_queue([gap("e1")])
        routes = [sched.Route("vm:shared", pages=1)]
        launches = []

        class HungProcess(FakeProcess):
            def wait(self, timeout=None):
                if not self.terminated:
                    raise subprocess.TimeoutExpired("child", timeout)
                return -15

        def launcher(route_name, task_ids, agent_id, nonce=None):
            launches.append(agent_id)
            if len(launches) == 1:
                return HungProcess(bind({
                    "status": "crash", "exit_code": sched.EXIT_CHILD_CRASH,
                    "answers": {}, "pending_task_ids": task_ids},
                    agent_id, route_name, nonce, tasks, task_ids), -15)
            return FakeProcess(bind({
                "status": "complete", "exit_code": 0,
                "answers": {tasks[0].task_id: 1.3},
                "pending_task_ids": []}, agent_id, route_name, nonce,
                tasks, task_ids), 0)

        buckets = {}
        result = sched.supervise_route_agents(
            tasks, routes, launcher,
            lambda task, answer: buckets.update(
                {task.event_id: {"xg": {"home": answer}}}),
            lambda task: buckets.get(task.event_id, {}),
            clock=FakeClock(), sleep=lambda s: None,
            child_timeout_s=0.01)
        self.assertEqual(result["census"]["merged"], 1)
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0], launches[1])
        self.assertTrue(result["agents"][0]["timeout"])


class GoogleWorkerModeTest(unittest.TestCase):
    def test_worker_captcha_closes_asker_and_writes_pending_result(self):
        kickoff = future_kickoff_utc()
        entries = [
            {"tier": "referee_injuries_shared", "eventId": "e1",
             "query": "q1", "kickoff_utc": kickoff},
            {"tier": "referee_injuries_shared", "eventId": "e2",
             "query": "q2", "kickoff_utc": kickoff},
        ]
        events = []
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "checkpoint.json"
            result_path = Path(tmp) / "agent-result.json"
            gam.write_route_agent_checkpoint(
                checkpoint, entries, metadata={"date": "2026-12-24"})
            task_ids = [row["task_id"] for row in
                        json.loads(checkpoint.read_text())["tasks"]]
            code = gam.run_route_agent_worker(
                checkpoint, result_path, "agent-1", "vm:shared",
                task_ids,
                nonce="test-nonce",
                asker_factory=lambda kind: FakeAsker(
                    "agent-1", "vm:shared",
                    lambda q: "answer" if q == "q1" else
                    "unusual traffic recaptcha", events))
            result = json.loads(result_path.read_text())
        self.assertEqual(code, sched.EXIT_CAPTCHA)
        self.assertEqual(result["status"], "captcha")
        self.assertEqual(result["answers"], {"q1": "answer"})
        self.assertEqual(result["pending_queries"], ["q2"])
        self.assertTrue(any(row[0] == "closed" for row in events))

    def test_worker_expired_kickoff_asks_nothing(self):
        # The behaviour the wall clock accidentally triggered in
        # lane 58, kept as a named case: a task inside the
        # thirty-minute kickoff buffer expires in the worker, no
        # asker is created, and nothing stays pending.
        entries = [
            {"tier": "referee_injuries_shared", "eventId": "e1",
             "query": "q1", "kickoff_utc": future_kickoff_utc(-1)},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "checkpoint.json"
            result_path = Path(tmp) / "agent-result.json"
            gam.write_route_agent_checkpoint(
                checkpoint, entries, metadata={"date": "2026-12-24"})
            task_ids = [row["task_id"] for row in
                        json.loads(checkpoint.read_text())["tasks"]]
            code = gam.run_route_agent_worker(
                checkpoint, result_path, "agent-1", "vm:shared",
                task_ids, nonce="test-nonce",
                asker_factory=lambda kind: self.fail(
                    "expired task created an asker"))
            result = json.loads(result_path.read_text())
        self.assertEqual(code, 0)
        self.assertEqual(result["answers"], {})
        self.assertEqual(result["pending_queries"], [])
        self.assertEqual(result["expired_task_ids"], task_ids)

    def test_live_supervisor_spawns_child_and_merges_exact_answers(self):
        entries = [
            {"tier": "referee_injuries_shared", "eventId": "e1",
             "query": "q1", "kickoff_utc": "2026-12-24T20:00:00+00:00"},
            {"tier": "stats_gap_thin", "eventId": "e2", "side": "home",
             "team": "Alpha", "query": "q2",
             "kickoff_utc": "2026-12-24T20:00:00+00:00"},
        ]
        launches = []

        def launcher(command, agent_id, route, task_ids, result_path, nonce=None):
            launches.append((command, agent_id, route, list(task_ids)))
            checkpoint = json.loads(Path(command[
                command.index("--agent-checkpoint") + 1]).read_text())
            by_id = {row["task_id"]: row for row in checkpoint["tasks"]}
            answers = {by_id[tid]["query"]: "answer-" + by_id[tid]["query"]
                       for tid in task_ids}
            gam.write_json_atomic(Path(result_path), {
                "status": "complete", "exit_code": 0,
                "agent_id": agent_id, "route": route, "pid": 4242,
                "nonce": nonce,
                "assigned_task_ids": list(task_ids),
                "query_hashes": {tid: sched.query_hash(
                    by_id[tid]["query"]) for tid in task_ids},
                "kickoffs": {tid: by_id[tid]["kickoff_utc"]
                             for tid in task_ids},
                "answer_hashes": {tid: sched.answer_hash(
                    answers[by_id[tid]["query"]]) for tid in task_ids},
                "answers": answers, "pending_queries": []})
            return FakeProcess({}, 0)

        with tempfile.TemporaryDirectory() as tmp:
            result = gam.supervise_live_query_queue(
                entries, tmp, "2026-12-24", workers=2,
                process_launcher=launcher, now=NOW)
            checkpoint = json.loads(Path(
                result["checkpoint"]).read_text())
        self.assertEqual(result["answers"],
                         {"q1": "answer-q1", "q2": "answer-q2"})
        self.assertEqual(len(launches), 2)
        self.assertTrue(all("--worker-mode" in row[0] for row in launches))
        self.assertEqual(len({row[1] for row in launches}), 2)
        self.assertTrue(all(row["status"] == "answered"
                            for row in checkpoint["tasks"]))

    def test_fixed_clock_cooling_route_wakes_and_answers(self):
        # Independent review blocking case, supervisor half: with
        # a frozen injected clock, a captcha route cooling down
        # for fifteen minutes slept in real time, woke to the
        # same frozen time, and slept again without end whenever
        # the deadline sat beyond the wake time. The stage clock
        # must advance on sleep so the route wakes and retries.
        entries = [
            {"tier": "referee_injuries_shared", "eventId": "e1",
             "query": "q1", "kickoff_utc": "2026-12-24T20:00:00+00:00"},
        ]
        launches = []

        def launcher(command, agent_id, route, task_ids, result_path,
                     nonce=None):
            launches.append(agent_id)
            checkpoint = json.loads(Path(command[
                command.index("--agent-checkpoint") + 1]).read_text())
            by_id = {row["task_id"]: row
                     for row in checkpoint["tasks"]}
            first = len(launches) == 1
            answers = {} if first else {"q1": "answer-q1"}
            gam.write_json_atomic(Path(result_path), {
                "status": "captcha" if first else "complete",
                "exit_code": sched.EXIT_CAPTCHA if first else 0,
                "agent_id": agent_id, "route": route, "pid": 4242,
                "nonce": nonce,
                "assigned_task_ids": list(task_ids),
                "query_hashes": {tid: sched.query_hash(
                    by_id[tid]["query"]) for tid in task_ids},
                "kickoffs": {tid: by_id[tid]["kickoff_utc"]
                             for tid in task_ids},
                "answer_hashes": {tid: sched.answer_hash(
                    answers[by_id[tid]["query"]])
                    for tid in task_ids if not first},
                "answers": answers,
                "pending_queries": ["q1"] if first else []})
            return FakeProcess({}, sched.EXIT_CAPTCHA if first else 0)

        with tempfile.TemporaryDirectory() as tmp:
            result = gam.supervise_live_query_queue(
                entries, tmp, "2026-12-24", workers=1,
                process_launcher=launcher, now=NOW,
                deadline_epoch=NOW.timestamp() + 3600)
        self.assertEqual(result["answers"], {"q1": "answer-q1"})
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0], launches[1])

    def test_fixed_clock_two_groups_cool_down_independently(self):
        # Two supervisor groups run in parallel threads. If they
        # share one injected stage clock, one group sleeping out
        # its fifteen-minute captcha cooldown advances time for
        # the other group too, pushing its wake time past the
        # deadline so it never retries. Each group needs its own
        # stage clock starting at the same injected time.
        # Reviewer scenario: the statistics fixture kicks off
        # fifty minutes after the injected stage time, so its
        # buffer deadline is twenty minutes after stage time.
        # Both routes captcha first and cool down fifteen
        # minutes, so the statistics retry must run at fifteen
        # minutes, before its buffer deadline. The statistics
        # child returns a fraction of a real second after the
        # shared child, which is what exposed the shared clock:
        # the shared group had already slept the stage clock to
        # fifteen minutes, so the statistics cooldown was stamped
        # to thirty minutes and its task expired unretried.
        entries = [
            {"tier": "referee_injuries_shared", "eventId": "e1",
             "query": "q1",
             "kickoff_utc": (NOW + timedelta(hours=6)).isoformat()},
            {"tier": "stats_gap_thin", "eventId": "e2", "side": "home",
             "team": "Alpha", "query": "q2",
             "kickoff_utc": (NOW + timedelta(minutes=50)).isoformat()},
        ]
        launches = {}
        # Both children launch at the stage time. The barrier
        # holds each first launch until the other has launched,
        # so the race under test is return order, not launch
        # order: the shared child returns at once and its group
        # sleeps out the cooldown, while the statistics child
        # returns a fraction of a real second later.
        both_launched = threading.Barrier(2)

        def launcher(command, agent_id, route, task_ids, result_path,
                     nonce=None):
            launches[route] = launches.get(route, 0) + 1
            first = launches[route] == 1
            if first:
                both_launched.wait(timeout=10)
            if first and route == "vm:stats":
                time.sleep(0.3)
            checkpoint = json.loads(Path(command[
                command.index("--agent-checkpoint") + 1]).read_text())
            by_id = {row["task_id"]: row
                     for row in checkpoint["tasks"]}
            answers = {} if first else {
                by_id[tid]["query"]: "answer-" + by_id[tid]["query"]
                for tid in task_ids}
            gam.write_json_atomic(Path(result_path), {
                "status": "captcha" if first else "complete",
                "exit_code": sched.EXIT_CAPTCHA if first else 0,
                "agent_id": agent_id, "route": route, "pid": 4242,
                "nonce": nonce,
                "assigned_task_ids": list(task_ids),
                "query_hashes": {tid: sched.query_hash(
                    by_id[tid]["query"]) for tid in task_ids},
                "kickoffs": {tid: by_id[tid]["kickoff_utc"]
                             for tid in task_ids},
                "answer_hashes": {tid: sched.answer_hash(
                    answers[by_id[tid]["query"]])
                    for tid in task_ids if not first},
                "answers": answers,
                "pending_queries": [by_id[tid]["query"]
                                    for tid in task_ids] if first
                else []})
            return FakeProcess({}, sched.EXIT_CAPTCHA if first else 0)

        with tempfile.TemporaryDirectory() as tmp:
            result = gam.supervise_live_query_queue(
                entries, tmp, "2026-12-24", workers=2,
                process_launcher=launcher, now=NOW,
                deadline_epoch=NOW.timestamp() + 3600)
        self.assertEqual(result["answers"],
                         {"q1": "answer-q1", "q2": "answer-q2"})
        self.assertEqual(sorted(launches.values()), [2, 2])

    def test_fixed_clock_group_cooldown_cannot_stamp_other_group(self):
        # Round three review probe. Per-group clocks alone are
        # not enough while route objects stay shared: the shared
        # group meets a captcha twice, sleeping its virtual
        # clock to thirty minutes after stage time, and each
        # captcha stamps every route on the shared egress. The
        # statistics child returns two real seconds after launch
        # and meets its first captcha, but its route already
        # carries a cooldown stamp of thirty minutes from the
        # other group timeline, past its twenty-minute buffer
        # deadline, so it expires without a retry. Under an
        # injected stage clock each group needs its own route
        # copies. On the production wall clock the shared egress
        # cooldown stays shared, as intended.
        entries = [
            {"tier": "referee_injuries_shared", "eventId": "e1",
             "query": "q1",
             "kickoff_utc": (NOW + timedelta(hours=6)).isoformat()},
            {"tier": "stats_gap_thin", "eventId": "e2", "side": "home",
             "team": "Alpha", "query": "q2",
             "kickoff_utc": (NOW + timedelta(minutes=50)).isoformat()},
        ]
        launches = {}
        both_launched = threading.Barrier(2)

        def launcher(command, agent_id, route, task_ids, result_path,
                     nonce=None):
            launches[route] = launches.get(route, 0) + 1
            attempt = launches[route]
            if attempt == 1:
                both_launched.wait(timeout=10)
            if attempt == 1 and route == "vm:stats":
                time.sleep(2)
            captcha = attempt <= (2 if route == "vm:shared" else 1)
            checkpoint = json.loads(Path(command[
                command.index("--agent-checkpoint") + 1]).read_text())
            by_id = {row["task_id"]: row
                     for row in checkpoint["tasks"]}
            answers = {} if captcha else {
                by_id[tid]["query"]: "answer-" + by_id[tid]["query"]
                for tid in task_ids}
            gam.write_json_atomic(Path(result_path), {
                "status": "captcha" if captcha else "complete",
                "exit_code": sched.EXIT_CAPTCHA if captcha else 0,
                "agent_id": agent_id, "route": route, "pid": 4242,
                "nonce": nonce,
                "assigned_task_ids": list(task_ids),
                "query_hashes": {tid: sched.query_hash(
                    by_id[tid]["query"]) for tid in task_ids},
                "kickoffs": {tid: by_id[tid]["kickoff_utc"]
                             for tid in task_ids},
                "answer_hashes": {tid: sched.answer_hash(
                    answers[by_id[tid]["query"]])
                    for tid in task_ids if not captcha},
                "answers": answers,
                "pending_queries": [by_id[tid]["query"]
                                    for tid in task_ids] if captcha
                else []})
            return FakeProcess(
                {}, sched.EXIT_CAPTCHA if captcha else 0)

        with tempfile.TemporaryDirectory() as tmp:
            result = gam.supervise_live_query_queue(
                entries, tmp, "2026-12-24", workers=2,
                process_launcher=launcher, now=NOW,
                deadline_epoch=NOW.timestamp() + 3600)
        self.assertEqual(result["answers"],
                         {"q1": "answer-q1", "q2": "answer-q2"})
        self.assertEqual(launches, {"vm:shared": 3, "vm:stats": 2})
        self.assertEqual(result["expired_task_ids"], [])

    def test_run_backfill_stage_live_uses_children_not_parent_asker(self):
        event = {"eventId": "sr:match:1", "home": "Alpha FC",
                 "away": "Beta FC", "league": "Test League",
                 "kickoff_wat": "2026-12-24T20:00:00",
                 "marketCount_listing": 120,
                 "stats": {"error": "no docs"}}
        launches = []
        old_preflight = gam.vm_egress_preflight
        old_start = gam.start_asker
        gam.vm_egress_preflight = lambda: {"ok": True}
        gam.start_asker = lambda *args: self.fail(
            "parent started a browser asker")
        try:
            def launcher(command, agent_id, route, task_ids, result_path, nonce=None):
                launches.append((agent_id, route, list(task_ids)))
                checkpoint = json.loads(Path(command[
                    command.index("--agent-checkpoint") + 1]).read_text())
                by_id = {row["task_id"]: row
                         for row in checkpoint["tasks"]}
                answers = {by_id[tid]["query"]: "answer"
                           for tid in task_ids}
                gam.write_json_atomic(Path(result_path), {
                    "status": "complete", "exit_code": 0,
                    "agent_id": agent_id, "route": route, "pid": 99,
                    "nonce": nonce,
                    "assigned_task_ids": list(task_ids),
                    "query_hashes": {tid: sched.query_hash(
                        by_id[tid]["query"]) for tid in task_ids},
                    "kickoffs": {tid: by_id[tid]["kickoff_utc"]
                                 for tid in task_ids},
                    "answer_hashes": {tid: sched.answer_hash(
                    answers[by_id[tid]["query"]]) for tid in task_ids},
                "answers": answers, "pending_queries": []})
                return FakeProcess({}, 0)

            with tempfile.TemporaryDirectory() as tmp:
                result = gam.run_backfill_stage(
                    [event], "2026-12-24", tmp, live=True,
                    workers=2, process_launcher=launcher, now=NOW)
        finally:
            gam.vm_egress_preflight = old_preflight
            gam.start_asker = old_start
        self.assertTrue(launches)
        self.assertEqual(
            result["funnel"]["live_child_agents"]["status"], "complete")
        self.assertGreater(
            result["funnel"]["live_child_agents"]["answered"], 0)


if __name__ == "__main__":
    unittest.main()
