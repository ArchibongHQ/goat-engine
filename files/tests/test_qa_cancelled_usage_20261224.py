import copy
import json
import tempfile
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import aimode_backfill_schedule as sched
import board_acceptance_gate as gate
import build_report
import google_ai_mode as gam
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
    # Test-change-reason: the acceptance gate requires the
    # Feeling Lucky receipt to belong to the latest declared
    # correction, pinned by the lane 49 receipts tests. This
    # fixture receipt therefore carries that correction
    # identity, as a real corrected delivery records it.
    receipts.append({"channel": "whatsapp", "kind": "feeling_lucky",
                     "status": "sent", "sequence": 4, "code": "LUCKY1",
                     "correction_id": "corr-24dec"})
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

        # Every stage and every declaration shape the report reads
        # refuses reuse, not only delivered structured rows.
        for mutate in (
                lambda b: b["codes"].update(
                    superseded_codes={"3 odds": "CODE00"}),
                lambda b: b["codes"].update(slips=[
                    {"code": "CODE00", "status": "cancelled"}]),
                lambda b: b["codes"].update(slips=[
                    {"category": "3 odds",
                     "cancelled_codes": ["CODE00"]}]),
                lambda b: b["codes"].update(cancelled_codes=[
                    {"CODE00": {"status": "cancelled"}}]),
                lambda b: b["codes"].update(
                    cancelled_codes=[{"code": ["CODE00"]}]),
                lambda b: b["codes"].update(
                    cancelled_codes=["code00"])):
            board = good_board()
            mutate(board)
            board["report_html"] += " Cancelled code CODE00: do not use."
            result = gate.assess_final_board(**board)
            self.assertFalse(result["passed"], result)
            self.assertTrue(any("cancelled code" in x
                                and "current code" in x
                                for x in result["failures"]),
                            result["failures"])

        # Current-code universe: comma joined booking code, codes
        # map, codes slip entry and receipt code field all count.
        board = good_board()
        board["booking"]["slips"]["three_odds"]["code"] = \
            "CODE00,OLD123"
        board["codes"]["cancelled_codes"] = ["OLD123"]
        board["report_html"] += " OLD123 do not use."
        self.assertFalse(gate.assess_final_board(**board)["passed"])
        for mutate in (
                lambda b: b["codes"].update(
                    codes={"three_odds": "OLD123"},
                    cancelled_codes=["OLD123"]),
                lambda b: b["codes"].update(
                    slips=[{"category": "3 odds", "code": "OLD123"}],
                    cancelled_codes=["OLD123"])):
            board = good_board()
            mutate(board)
            board["report_html"] += " OLD123 do not use."
            result = gate.assess_final_board(**board)
            self.assertFalse(result["passed"], result["failures"])
        board = good_board()
        board["codes"]["cancelled_codes"] = ["OLD123"]
        board["report_html"] += " OLD123 do not use."
        board["delivery"] = {"receipts": [
            {"channel": "telegram", "kind": "board",
             "status": "sent", "code": "OLD123",
             "text": "board OLD123 do not use"}]}
        self.assertFalse(gate.assess_final_board(**board)["passed"])

        # Declaration universe: supersedes sentence, superseded
        # entry, code-as-key variants, comma joined declaration.
        for mutate in (
                lambda b: b["booking"].update(
                    supersedes="supersedes CODE00 from earlier"),
                lambda b: b["booking"]["slips"]["three_odds"].update(
                    superseded_entry={"code": "CODE00"}),
                lambda b: b["codes"].update(
                    cancelled_codes={"CODE00": "cancelled"}),
                lambda b: b["codes"].update(
                    cancelled_codes={"CODE00": True}),
                lambda b: b["codes"].update(cancelled_codes={
                    "CODE00": {"cancelled": True}}),
                lambda b: b["codes"].update(cancelled_codes={
                    "CODE00": {"status": "cancelled "}}),
                lambda b: b["codes"].update(
                    cancelled_codes=["CODE00,OLD123"])):
            board = good_board()
            mutate(board)
            board["report_html"] += " CODE00 do not use."
            result = gate.assess_final_board(**board)
            self.assertFalse(result["passed"], result["failures"])

        # Malformed artefact roots fail by name, never crash.
        board = good_board()
        board["codes"] = ["CODE00"]
        result = gate.assess_final_board(**board)
        self.assertFalse(result["passed"])
        self.assertTrue(any("codes artefact" in x
                            for x in result["failures"]))

        # Root level codes map and load link presentation count as
        # current code surfaces even beside a do-not-use warning.
        board = good_board()
        board["codes"] = {"3 odds": "OLD123",
                          "cancelled_codes": ["OLD123"]}
        board["report_html"] += " OLD123 do not use."
        self.assertFalse(gate.assess_final_board(**board)["passed"])
        board = good_board()
        board["codes"]["cancelled_codes"] = ["OLD123"]
        board["report_html"] += (
            " OLD123 do not use."
            " <a href=\"https://www.sportybet.com/ng/?shareCode="
            "OLD123\">Load</a>"
            " <button data-copy=\"OLD123\">Copy</button>")
        result = gate.assess_final_board(**board)
        self.assertFalse(result["passed"])
        self.assertTrue(any("load link" in x
                            for x in result["failures"]))

        # Renderer: a booked entry still holding the cancelled
        # code never renders it; the cleaned map reissue shows.
        slip = {"name": "3 odds", "category": "three_odds",
                "hit_rate": 0.5, "legs": [{}],
                "leg_summaries": ["A v B"],
                "combined_odds": 3.0}
        html = build_report.slip_table(
            [slip], {"three_odds": "NEW999"}, display={},
            booked_entries=[{"category": "three_odds",
                             "code": "OLD123"}],
            cancelled_codes={"OLD123"})
        self.assertIn("shareCode=NEW999", html)
        self.assertNotIn("shareCode=OLD123", html)
        self.assertNotIn('data-copy="OLD123"', html)
        # Early pass cancellation names the code on the main line
        # even when the main codes document never declared it.
        line = build_report._cancelled_codes_line(
            {"codes": {"Overnight": "OLD123"}},
            [{"slips": [{"category": "Overnight",
                         "code": "OLD123",
                         "status": "cancelled"}]}])
        self.assertIn("OLD123", line)
        self.assertIn("do not use", line)
        # Bare list shape names its cancelled entry do not use.
        line = build_report._cancelled_codes_line(
            [{"category": "3 odds", "code": "OLD123",
              "status": "cancelled"}])
        self.assertIn("OLD123", line)
        self.assertIn("do not use", line)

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
        # Test-change-reason (lane 119): every cancelled
        # and reissued entry carries its own code label, so
        # a code spelled like a shorthand word stays exact
        # however far into the list it sits.
        self.assertIn(
            "Cancelled codes, do not use: 3 odds code: OLD123",
            line)
        self.assertIn("Reissued and reload-verified separately", line)
        self.assertIn(
            "3 odds code: CODE00 (reissue of code: OLD123)",
            line)
        self.assertNotIn("OLD123 (reissue", line)

        # The do-not-use line names codes only, never leg fields.
        self.assertNotIn("eventId", line)
        self.assertNotIn("bound_market", line)
        self.assertNotIn("category 3 odds", line)

        board["codes"] = codes_doc
        board["report_html"] += " " + line
        result = gate.assess_final_board(
            **dict(board, stage="delivered",
                   delivery=delivery(codes_doc["cancelled_codes"])))
        self.assertTrue(result["passed"], result)

        # Unproven reissues are never named as verified identical:
        # same code back, different legs, source never cancelled,
        # unverified row, and a plain map value.
        for row in (
                {"category": "3 odds", "code": "OLD123",
                 "reissued_from": "OLD123", "verified": True,
                 "legs": legs},
                {"category": "3 odds", "code": "CODE00",
                 "reissued_from": "OLD123", "verified": True,
                 "legs": legs[:1]},
                {"category": "3 odds", "code": "CODE00",
                 "reissued_from": "NEVER1", "verified": True,
                 "legs": legs},
                {"category": "3 odds", "code": "CODE00",
                 "reissued_from": "OLD123", "verified": False,
                 "legs": legs}):
            doc = {"cancelled_codes": codes_doc["cancelled_codes"],
                   "reissued_codes": [row]}
            self.assertNotIn(
                "Reissued and reload-verified",
                build_report._cancelled_codes_line(doc), row)
        doc = {"cancelled_codes": codes_doc["cancelled_codes"],
               "reissued_codes": {"3 odds": "NEW999"}}
        self.assertNotIn("NEW999",
                         build_report._cancelled_codes_line(doc))
        # Case folded identity: old123 cannot reissue as OLD123.
        doc = {"cancelled_codes": [
                   {"category": "3 odds", "code": "old123",
                    "legs": legs}],
               "reissued_codes": [
                   {"category": "3 odds", "code": "OLD123",
                    "reissued_from": "old123", "verified": True,
                    "legs": legs}]}
        self.assertNotIn("Reissued and reload-verified",
                         build_report._cancelled_codes_line(doc))
        # Cancelled source category must match the reissue.
        doc = {"cancelled_codes": [
                   {"category": "Steady 5", "code": "OLD123",
                    "legs": legs}],
               "reissued_codes": [
                   {"category": "3 odds", "code": "CODE00",
                    "reissued_from": "OLD123", "verified": True,
                    "legs": legs}]}
        self.assertNotIn("Reissued and reload-verified",
                         build_report._cancelled_codes_line(doc))
        # Gate: cancelled legs differ, category differs, and a
        # malformed reissue row all fail by name.
        wrong_legs = copy.deepcopy(legs)
        wrong_legs[0]["eventId"] = "different-event"
        for cancelled_row, reissue_row in (
                ({"category": "3 odds", "code": "OLD123",
                  "legs": wrong_legs},
                 {"category": "3 odds", "code": "CODE00",
                  "reissued_from": "OLD123", "verified": True,
                  "legs": legs}),
                ({"category": "3 odds", "code": "OLD123",
                  "legs": legs},
                 {"category": "Steady 5", "code": "CODE00",
                  "reissued_from": "OLD123", "verified": True,
                  "legs": legs}),
                ({"category": "3 odds", "code": "OLD123",
                  "legs": legs},
                 "CODE00")):
            board = good_board()
            board["codes"] = {
                "codes": board["codes"]["codes"],
                "cancelled_codes": [cancelled_row],
                "reissued_codes": [reissue_row]}
            board["report_html"] += " OLD123 do not use."
            result = gate.assess_final_board(**board)
            self.assertFalse(result["passed"], result["failures"])
            self.assertTrue(any("reissued" in x
                                for x in result["failures"]),
                            result["failures"])

    def _run_usage(self, routes, wait_until=None):
        tasks = sched.build_queue([gap("e1"), gap("e2"), gap("e3")])
        events = []
        launches = []
        buckets = {}
        clock = FakeClock()

        def launcher(route_name, task_ids, agent_id, nonce=None):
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
            result["nonce"] = nonce
            result["assigned_task_ids"] = list(task_ids)
            result["query_hashes"] = {
                task.task_id: sched.query_hash(task.query)
                for task in assigned}
            result["kickoffs"] = {
                task.task_id: task.kickoff_utc for task in assigned}
            result["answer_hashes"] = {
                task_id: sched.answer_hash(answer)
                for task_id, answer in answers.items()}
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
        self.assertEqual(result["census"]["merged"], 3, result)
        self.assertEqual(result["census"]["consumed"], 0, result)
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
        self.assertEqual(result["census"]["merged"], 3, result)
        self.assertEqual(result["census"]["consumed"], 0, result)
        self.assertEqual(clock.slept, [120])
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0][2], launches[1][2])
        second_asks = [row[2] for row in events
                       if row[0] == "ask" and row[1] == launches[1][2]]
        self.assertFalse(any("e1" in q for q in second_asks))
        self.assertTrue(any("e2" in q for q in second_asks))

        # Detection and reset wording variants.
        for text in ("Usage-limit reached",
                     "Your usage\nlimit  resets at 03:02 WAT",
                     "You have reached your AI Mode limit",
                     "Too many requests. Quota exceeded"):
            self.assertTrue(sched.is_usage_limit_answer(text), text)
        self.assertTrue(sched.is_usage_limit_answer(
            {"status": "rate-limited"}))
        self.assertTrue(sched.is_usage_limit_answer({"code": 429}))
        self.assertTrue(sched.is_usage_limit_answer(
            {"error": {"status": "usage_limit"}}))
        # 14:00 WAT is 13:00 UTC. Reset 2:04 PM WAT is four
        # minutes later, not the next morning.
        now_1400_wat = datetime(2026, 12, 24, 13, 0,
                                tzinfo=timezone.utc).timestamp()
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets at 2:04 PM WAT", now_1400_wat),
            now_1400_wat + 240)
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets in 1 hour 30 minutes",
                now_1400_wat),
            now_1400_wat + 5400)
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets at 14:04:59 WAT", now_1400_wat),
            now_1400_wat + 299)
        self.assertIsNone(sched.usage_limit_reset_epoch(
            "usage limit resets in 0 minutes", now_1400_wat))
        self.assertTrue(sched.is_usage_limit_answer(
            "Rate limited. Try again later."))
        self.assertTrue(sched.is_usage_limit_answer(
            {"text": USAGE_TEXT}))
        self.assertTrue(sched.is_usage_limit_answer({"code": "429"}))
        self.assertTrue(sched.is_usage_limit_answer(
            {"error_code": 429}))
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets in 2 days", now_1400_wat),
            now_1400_wat + 172800)
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets in 1h30m", now_1400_wat),
            now_1400_wat + 5400)
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets on 25 Dec at 09:00 WAT",
                now_1400_wat),
            now_1400_wat + 19 * 3600)
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets tomorrow 09:00 WAT",
                now_1400_wat),
            now_1400_wat + 19 * 3600)
        self.assertEqual(
            sched.usage_limit_reset_epoch(
                "usage limit resets on 25 December 2026 at "
                "09:00 WAT", now_1400_wat),
            now_1400_wat + 19 * 3600)

        # A lambda wrapping a live asker cannot hide it: the owner
        # closes on the block and the same wrapper is refused in a
        # later queue call without asking again.
        class LiveAsker:
            def __init__(self):
                self.calls = 0
                self.closed = False

            def ask(self, query):
                self.calls += 1
                return USAGE_TEXT

            def close(self):
                self.closed = True

        live = LiveAsker()
        wrapper = lambda query: live.ask(query)  # noqa: E731
        gam.run_query_queue([{"query": "w1"}], [("vm", wrapper)])
        self.assertTrue(live.closed)
        self.assertEqual(live.calls, 1)
        gam.run_query_queue([{"query": "w2"}], [("vm", wrapper)])
        self.assertEqual(live.calls, 1)

        # A notice inside child answers is never merged, and a past
        # or non-numeric child cooldown never relaunches at once.
        for bad_cooldown in (NOW.timestamp() - 10, "soon"):
            tasks = sched.build_queue([gap("e1")])
            routes = [sched.Route("vm:shared", pages=1),
                      sched.Route("cloud:shared", pages=1)]
            launches = []

            def launcher(route_name, task_ids, agent_id, nonce=None,
                         bad=bad_cooldown):
                launches.append(route_name)
                answer = (USAGE_TEXT if route_name.startswith("vm")
                          else "real answer")
                result = {
                    "status": "complete", "exit_code": 0,
                    "agent_id": agent_id, "route": route_name,
                    "nonce": nonce, "closed": True,
                    "assigned_task_ids": list(task_ids),
                    "query_hashes": {tasks[0].task_id:
                                     sched.query_hash(tasks[0].query)},
                    "kickoffs": {tasks[0].task_id:
                                 tasks[0].kickoff_utc},
                    "answers": {tasks[0].task_id: answer},
                    "answer_hashes": {tasks[0].task_id:
                                      sched.answer_hash(answer)},
                    "pending_task_ids": []}
                if route_name.startswith("vm"):
                    result["cooldown_until"] = bad
                return FakeProcess(result)

            buckets = {}
            result = sched.supervise_route_agents(
                tasks, routes, launcher,
                lambda task, answer: buckets.update(
                    {task.event_id: {"xg": {"home": answer}}}),
                lambda task: buckets.get(task.event_id, {}),
                load1=7.5, clock=FakeClock(), sleep=lambda s: None)
            self.assertEqual(launches, ["vm:shared", "cloud:shared"])
            self.assertEqual(buckets["e1"]["xg"]["home"], "real answer")
            self.assertGreater(routes[0].cooldown_until,
                               NOW.timestamp())

        # Legacy path: a notice labelled answered is not consumed,
        # and the closed bound owner is never called again.
        class BoundAsker:
            def __init__(self):
                self.calls = 0
                self.closed = False

            def ask(self, route_name, task):
                self.calls += 1
                return {"status": "answered", "answer": USAGE_TEXT}

            def close(self):
                self.closed = True

        bound = BoundAsker()
        tasks = sched.build_queue([gap("e1"), gap("e2")])
        routes = [sched.Route("vm:shared", pages=1)]
        clock = FakeClock()
        census = sched.run_backfill(
            tasks, routes, bound.ask,
            lambda task, answer: self.fail("notice merged"),
            lambda task: {}, clock=clock, sleep=clock.sleep)
        self.assertTrue(bound.closed)
        self.assertEqual(bound.calls, 1)
        self.assertEqual(census["consumed"], 0)
        self.assertEqual(census["pending"], 2)

        # Queue path: duplicate entries ask once, and a route
        # blocked in one batch is not asked again in another.
        asked = []

        def queue_ask(query):
            asked.append(query)
            return USAGE_TEXT if query == "q1" else "answer:" + query

        result = gam.run_query_queue(
            [{"query": "q1"}, {"query": "q1"}, {"query": "q2"}],
            [("vm", queue_ask)], workers=2)
        self.assertEqual(asked.count("q1"), 1)
        self.assertNotIn("q1", result["answers"])
        self.assertEqual(result["blocked_routes"], ["vm"])

        # Checkpoint: poisoned answered task is re-asked, egress
        # cooldown survives a route rename, and an unbound orphan
        # child result recovers nothing.
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint_path = Path(tmp) / "checkpoint.json"
            entries = [{"eventId": "e1", "tier": "xg",
                        "field": "xg.home", "query": "e1 xg",
                        "kickoff_utc": (NOW + timedelta(
                            hours=6)).isoformat()},
                       {"eventId": "e2", "tier": "xg",
                        "field": "xg.home", "query": "e2 xg",
                        "kickoff_utc": (NOW + timedelta(
                            hours=6)).isoformat()}]
            tasks, _routes = gam.write_route_agent_checkpoint(
                checkpoint_path, entries,
                routes=[sched.Route("vm:shared", egress="vm")],
                metadata={"date": "2026-12-24"})
            tasks[0].status = "answered"
            tasks[0].answer = USAGE_TEXT
            tasks[0].fetched_at = "2026-12-24T02:00:00+00:00"
            route = sched.Route(
                "vm:shared", egress="vm",
                cooldown_until=NOW.timestamp() + 3600,
                usage_limit_count=1)
            sched.Checkpoint(checkpoint_path).save(
                tasks, [route], metadata={"date": "2026-12-24"})
            results_dir = Path(tmp) / "agent_results"
            results_dir.mkdir()
            (results_dir / "agent-1.json").write_text(json.dumps({
                "answers_by_task_id": {tasks[1].task_id: "real e2"}}))
            tasks, routes = gam.write_route_agent_checkpoint(
                checkpoint_path, entries,
                routes=[sched.Route("vm:stats", egress="vm")],
                metadata={"date": "2026-12-24"})
            by_event = {task.event_id: task for task in tasks}
            self.assertEqual(by_event["e1"].status, "pending")
            self.assertIsNone(by_event["e1"].answer)
            self.assertEqual(by_event["e2"].status, "pending")
            self.assertIsNone(by_event["e2"].answer)
            self.assertEqual(routes[0].cooldown_until,
                             NOW.timestamp() + 3600)
            self.assertEqual(routes[0].usage_limit_count, 1)


if __name__ == "__main__":
    unittest.main()
