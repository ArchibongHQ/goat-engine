import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import aimode_backfill_schedule as sched
import board_acceptance_gate as gate
import build_report
from test_board_acceptance_gate_20261224 import good_board

NOW = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)  # 03:00 WAT
USAGE_TEXT = ("Unlock more AI Mode access. "
              "Your usage limit resets at 03:02 WAT.")


def gap(event):
    return {"event_id": event, "field": "xg.home",
            "query": "%s expected goals" % event,
            "kickoff_utc": (NOW + timedelta(hours=6)).isoformat(),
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
        events.append(("created", agent_id, route, self.browser_id))

    def ask(self, query):
        self.events.append(("ask", self.agent_id, query))
        return self.script(query)

    def close(self):
        self.events.append(("closed", self.agent_id, self.browser_id))


class FakeProcess:
    def __init__(self, result):
        self._result = result
        self.returncode = result["exit_code"]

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


def delivery(cancelled):
    receipts = [
        {"channel": channel, "kind": "board", "status": "sent",
         "correction_id": "corr-24dec", "sequence": index + 1,
         "text": "Corrected board supersedes withheld message 205. "
                 "Cancelled code OLD123 do not use."}
        for index, channel in enumerate(("telegram", "whatsapp", "main"))]
    receipts[0]["supersedes_message_id"] = 205
    receipts.append({"channel": "whatsapp", "kind": "feeling_lucky",
                     "status": "sent", "sequence": 4, "code": "LUCKY1"})
    return {"receipts": receipts, "correction_id": "corr-24dec",
            "prior_withheld_message_id": 205,
            "cancelled_codes": cancelled}


class CancelledUsageQaTest(unittest.TestCase):
    def test_cancelled_code_never_reused_and_reissue_named(self):
        # Reuse refusal: a cancelled code recorded in the structured
        # shape build_report already accepts must still fail the gate
        # when it is booked as a current code.
        board = good_board()
        board["codes"]["cancelled_codes"] = [
            {"category": "3 odds", "code": "CODE00"}]
        board["report_html"] += " Cancelled code CODE00: do not use."
        result = gate.assess_final_board(
            **dict(board, stage="delivered",
                   delivery=delivery(
                       [{"category": "3 odds", "code": "CODE00"}])))
        self.assertFalse(result["passed"], result)
        self.assertTrue(
            any("cancelled code CODE00 is booked as a current code" in x
                for x in result["failures"]), result["failures"])

        # Identical reissue: same booked legs, new verified code. The
        # old code stays cancelled and do-not-use, and the new code is
        # named separately as the reissue, never as the old code back
        # in use.
        board = good_board()
        legs = copy.deepcopy(
            board["booking"]["slips"]["three_odds"]["booked_legs"])
        codes_doc = {
            "codes": board["codes"]["codes"],
            "cancelled_codes": [
                {"category": "3 odds", "code": "OLD123", "legs": legs}],
            "reissued_codes": [
                {"category": "3 odds", "code": "CODE00",
                 "reissued_from": "OLD123", "verified": True,
                 "legs": copy.deepcopy(legs)}],
        }
        line = build_report._cancelled_codes_line(codes_doc)
        self.assertIn("Cancelled codes, do not use: 3 odds OLD123", line)
        self.assertIn("Reissued and reload-verified separately", line)
        self.assertIn("3 odds CODE00 (reissue of OLD123)", line)
        self.assertNotIn("OLD123 (reissue", line)

        board["codes"] = codes_doc
        board["report_html"] += " " + line
        result = gate.assess_final_board(
            **dict(board, stage="delivered",
                   delivery=delivery(codes_doc["cancelled_codes"])))
        self.assertTrue(result["passed"], result)

    def _run_usage(self, routes, wait_until=None):
        tasks = sched.build_queue([gap("e1"), gap("e2"), gap("e3")])
        events = []
        launches = []
        buckets = {}
        clock = FakeClock()

        def launcher(route_name, task_ids, agent_id):
            launches.append((route_name, list(task_ids), agent_id))
            assigned = [t for t in tasks if t.task_id in task_ids]
            first_on_route = sum(
                1 for row in launches if row[0] == route_name) == 1
            if route_name.startswith("vm") and (
                    len(routes) > 1 or first_on_route):
                script = lambda q: (USAGE_TEXT if "e2" in q
                                    else "answer:" + q)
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
                clock=clock)
            result["answers"] = answers
            return FakeProcess(result)

        result = sched.supervise_route_agents(
            tasks, routes, launcher,
            lambda task, answer: buckets.update(
                {task.event_id: {"xg": {"home": answer}}}),
            lambda task: buckets.get(task.event_id, {}),
            load1=7.5, clock=clock, sleep=clock.sleep,
            wait_until_epoch=wait_until)
        return result, launches, events, clock

    def test_usage_limit_waits_or_switches_route(self):
        # Switch: a healthy second route takes the pending work at
        # once. The limited agent is closed and discarded first, the
        # replacement is a different agent and browser, and the
        # already answered query is never asked again.
        routes = [sched.Route("vm:shared", pages=1),
                  sched.Route("cloud:shared", pages=1)]
        result, launches, events, _clock = self._run_usage(routes)
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["census"]["consumed"], 3, result)
        self.assertEqual([row[0] for row in launches],
                         ["vm:shared", "cloud:shared"])
        self.assertNotEqual(launches[0][2], launches[1][2])
        self.assertEqual(result["agents"][0]["status"], "usage_limit")
        self.assertEqual(result["agents"][0]["exit_code"],
                         sched.EXIT_USAGE_LIMIT)
        self.assertTrue(result["agents"][0]["discarded"])
        created = [row for row in events if row[0] == "created"]
        closed = [row for row in events if row[0] == "closed"]
        self.assertNotEqual(created[0][3], created[1][3])
        self.assertIn(("closed", launches[0][2], created[0][3]), closed)
        self.assertLess(events.index(
            ("closed", launches[0][2], created[0][3])),
            events.index(created[1]))
        second_asks = [row[2] for row in events
                       if row[0] == "ask" and row[1] == launches[1][2]]
        self.assertFalse(any("e1" in q for q in second_asks))
        self.assertTrue(any("e2" in q for q in second_asks))
        self.assertGreater(routes[0].cooldown_until, NOW.timestamp())
        self.assertEqual(getattr(routes[0], "usage_limit_count", 0), 1)
        self.assertEqual(routes[0].captcha_count, 0)

        # Wait: with no second route, the parent waits until the
        # stated reset, then a different agent resumes pending work.
        routes = [sched.Route("vm:shared", pages=1)]
        result, launches, events, clock = self._run_usage(
            routes, wait_until=NOW.timestamp() + 1000)
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["census"]["consumed"], 3, result)
        self.assertEqual(clock.slept, [120])
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0][2], launches[1][2])
        second_asks = [row[2] for row in events
                       if row[0] == "ask" and row[1] == launches[1][2]]
        self.assertFalse(any("e1" in q for q in second_asks))
        self.assertTrue(any("e2" in q for q in second_asks))


if __name__ == "__main__":
    unittest.main()
