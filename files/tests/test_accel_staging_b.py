#!/usr/bin/env python3
"""Offline tests for staging-b. No network, fake clock throughout."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from closing_batch import fetch_closing_listing, plan_closing_listing
from refresh_dedup import execute_refresh_dedup, plan_refresh_dedup
from shared_budget import (GlobalBreaker, HardStop429, Job, Priority,
                           SharedBudget, SingleFlight, exact_leg_key)


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


def listing_budget(clock, pace=2.0):
    return SharedBudget.listing(pace_s=pace, now_fn=clock.now,
                                sleep_fn=clock.sleep)


def page(events, total=None, retrieved_at="2026-12-19T00:00:00Z"):
    return {"bizCode": 10000, "retrieved_at": retrieved_at,
            "data": {"totalNum": total if total is not None
                     else len(events),
                     "tournaments": [{"events": events}]}}


def event(eid, markets):
    return {"eventId": eid, "markets": markets}


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"desc": d, "odds": o} for d, o in outcomes]}


class TestBudgetAndBreaker(unittest.TestCase):
    def test_listing_pace_floor_refuses_faster_rate(self):
        clock = FakeClock()
        with self.assertRaises(ValueError):
            listing_budget(clock, pace=0.5)
        listing_budget(clock, pace=2.0)  # proven pace builds

    def test_starts_stay_pace_apart_across_lanes(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        for prio in (Priority.BACKFILL, Priority.CLOSING_BOOKING,
                     Priority.ACQUIRE_REFRESH):
            budget.acquire(prio)
        self.assertEqual(budget.starts, [0.0, 2.0, 4.0])

    def test_priority_order_closing_first_backfill_last(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        for key, prio in (("backfill", Priority.BACKFILL),
                          ("refresh", Priority.ACQUIRE_REFRESH),
                          ("closing", Priority.CLOSING_BOOKING)):
            budget.submit(Job(key=(key,), priority=prio))
        order = []
        out = budget.run_queue(
            lambda job: (order.append(job.key[0]), ("ok", 1))[1])
        self.assertEqual(order, ["closing", "refresh", "backfill"])
        self.assertEqual(budget.starts, [0.0, 2.0, 4.0])
        self.assertEqual(out["requests"], 3)

    def test_breaker_cooldown_doubles_and_caps_at_120(self):
        breaker = GlobalBreaker()
        ends = [breaker.trip(0.0) for _ in range(6)]
        self.assertEqual(ends, [10.0, 20.0, 40.0, 80.0, 120.0, 120.0])
        breaker.success()
        self.assertEqual(breaker.trip(200.0), 210.0)  # reset to 10

    def test_19411_requeues_behind_cooldown_never_inside_it(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        budget.submit(Job(key=("a",), priority=Priority.CLOSING_BOOKING))
        budget.submit(Job(key=("b",), priority=Priority.BACKFILL))
        calls = []

        def execute(job):
            calls.append((job.key[0], clock.now()))
            if job.key == ("a",) and job.attempts == 1:
                return "rate_limited", None
            return "ok", job.key

        out = budget.run_queue(execute)
        # a at 0 trips breaker to 10; b (backfill) also waits: one
        # breaker for every lane. a retries first at 10, b at 12.
        self.assertEqual(calls, [("a", 0.0), ("a", 10.0), ("b", 12.0)])
        self.assertEqual(len(out["done"]), 2)

    def test_19411_attempts_exhausted_reports_failed(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        budget.submit(Job(key=("a",), priority=Priority.ACQUIRE_REFRESH))
        out = budget.run_queue(lambda job: ("rate_limited", None),
                               max_attempts=3)
        self.assertEqual(out["failed"], [("a",)])
        self.assertEqual(out["requests"], 3)
        self.assertEqual(budget.starts, [0.0, 10.0, 30.0])

    def test_429_hard_stop_cancels_everything_queued(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        for key in ("a", "b", "c"):
            budget.submit(Job(key=(key,),
                              priority=Priority.CLOSING_BOOKING))
        calls = []

        def execute(job):
            calls.append(job.key)
            return ("http_429", None) if job.key == ("a",) \
                else ("ok", 1)

        out = budget.run_queue(execute)
        self.assertEqual(calls, [("a",)])  # no retry, no next lane
        self.assertEqual(out["cancelled_429"],
                         [("a",), ("b",), ("c",)])
        with self.assertRaises(HardStop429):
            budget.acquire(Priority.CLOSING_BOOKING)

    def test_deadline_defers_low_priority_work(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        budget.submit(Job(key=("backfill",), priority=Priority.BACKFILL))
        budget.submit(Job(key=("closing",),
                          priority=Priority.CLOSING_BOOKING))
        out = budget.run_queue(lambda job: ("ok", 1), deadline=1.0)
        self.assertEqual(list(out["done"]), [("closing",)])
        self.assertEqual(out["deferred"], [("backfill",)])

    def test_submit_dedup_joins_waiters_and_lifts_priority(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        key = ("sportybet.com", "event", "sr:match:1")
        self.assertTrue(budget.submit(
            Job(key=key, priority=Priority.BACKFILL, waiters=["bf"])))
        self.assertFalse(budget.submit(
            Job(key=key, priority=Priority.CLOSING_BOOKING,
                waiters=["closing"])))
        seen = []
        out = budget.run_queue(
            lambda job: (seen.append((job.priority, job.waiters)),
                         ("ok", 1))[1])
        self.assertEqual(out["requests"], 1)
        self.assertEqual(seen, [(Priority.CLOSING_BOOKING,
                                 ["bf", "closing"])])


class TestExactIdentity(unittest.TestCase):
    def test_market_id_alone_never_identifies(self):
        # Same group id, different product name: different legs.
        a = exact_leg_key("e1", "Home Team Clean Sheet", "", "Yes")
        b = exact_leg_key("e1", "Draw Or Any Clean Sheet", "", "Yes")
        self.assertNotEqual(a, b)

    def test_specifier_and_outcome_are_identity(self):
        base = exact_leg_key("e1", "Over/Under", "total=2.5", "Over")
        self.assertNotEqual(base, exact_leg_key(
            "e1", "Over/Under", "total=3.5", "Over"))
        self.assertNotEqual(base, exact_leg_key(
            "e1", "Over/Under", "total=2.5", "Under"))

    def test_dialect_specifiers_fold_to_one_leg(self):
        self.assertEqual(
            exact_leg_key("e1", "Asian Handicap", "hcp=0:1", "Home"),
            exact_leg_key("e1", "Asian Handicap", "hcp=-1", "Home"))
        self.assertEqual(
            exact_leg_key("e1", "Over/Under", "line=2.5", "Over"),
            exact_leg_key("e1", "Over/Under", "total=2.5", "Over"))

    def test_missing_name_or_outcome_fails_closed(self):
        with self.assertRaises(ValueError):
            exact_leg_key("e1", "", "", "Yes")
        with self.assertRaises(ValueError):
            exact_leg_key("e1", "Clean Sheet", "", "")

    def test_single_flight_fetches_once_and_never_caches_429(self):
        flight = SingleFlight()
        calls = []
        fn = lambda: (calls.append(1), {"bizCode": 10000})[1]
        self.assertIs(flight.get_or_call(("e1",), fn),
                      flight.get_or_call(("e1",), fn))
        self.assertEqual((flight.calls, flight.shared), (1, 1))
        with self.assertRaises(HardStop429):
            flight.get_or_call(("e2",), lambda: {"http_status": 429})


class TestClosingBatch(unittest.TestCase):
    def test_plan_chunks_by_six_and_counts_pages(self):
        plan = plan_closing_listing(
            ["e%d" % i for i in range(59)], list(range(12)))
        self.assertEqual([len(c) for c in plan["chunks"]], [6, 6])
        self.assertEqual(plan["max_pages"], 2)  # 59 calls become 2

    def test_batch_filters_to_due_events_only(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        payload = page(
            [event("e1", [market(1, "1X2", "", [("1", 2.0)])]),
             event("other", [market(1, "1X2", "", [("1", 9.9)])])])
        out = fetch_closing_listing(
            ["e1", "e2"], ["1", "2", "3"],
            lambda chunk, num: payload, budget)
        self.assertEqual(out["missing"], ["e2"])
        self.assertNotIn("other", out["by_event"])

    def test_two_chunks_merge_and_missing_falls_back(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        ids = [str(i) for i in range(1, 9)]  # chunks of 6 and 2
        pages = {
            tuple(ids[:6]): page(
                [event("e1", [market(1, "1X2", "", [("1", 2.0)])])],
                retrieved_at="t1"),
            tuple(ids[6:]): page(
                [event("e1", [market(7, "BTTS", "", [("Yes", 1.8)])])],
                retrieved_at="t2"),
        }
        out = fetch_closing_listing(
            ["e1", "e2"], ids, lambda chunk, num: pages[chunk], budget)
        payload, retrieved_at = out["by_event"]["e1"]
        self.assertEqual([m["id"] for m in payload["data"]["markets"]],
                         [1, 7])
        self.assertEqual(retrieved_at, "t2")  # honest assembled stamp
        self.assertEqual(out["missing"], ["e2"])  # per-event fallback
        self.assertTrue(out["not_full_book"])
        self.assertEqual(budget.starts, [0.0, 2.0])  # 1 call per 2s

    def test_19411_page_is_never_empty_and_retries_same_page(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        answers = [{"bizCode": 19411},
                   page([event("e1", [market(1, "1X2", "",
                                             [("1", 2.0)])])])]
        calls = []

        def page_fn(chunk, num):
            calls.append((chunk, num, clock.now()))
            return answers.pop(0)

        out = fetch_closing_listing(["e1"], ["1"], page_fn, budget)
        self.assertEqual([c[1] for c in calls], [1, 1])  # same page
        self.assertEqual(calls[1][2], 10.0)  # after 10s cooldown
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["requests"], 2)

    def test_429_stops_with_no_fallback_signal(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        out = fetch_closing_listing(
            ["e1", "e2"], ["1"],
            lambda chunk, num: {"http_status": 429}, budget)
        self.assertTrue(out["stopped_429"])
        self.assertEqual(out["requests"], 1)
        self.assertTrue(budget.breaker.hard_stopped)

    def test_conflicting_market_dropped_not_priced_by_arrival(self):
        clock = FakeClock()
        budget = listing_budget(clock)
        ids = [str(i) for i in range(1, 9)]
        pages = {
            tuple(ids[:6]): page([event(
                "e1", [market(1, "1X2", "", [("1", 2.0)])])]),
            tuple(ids[6:]): page([event(
                "e1", [market(1, "1X2", "", [("1", 2.5)])])]),
        }
        out = fetch_closing_listing(
            ["e1"], ids, lambda chunk, num: pages[chunk], budget)
        self.assertEqual(
            out["by_event"]["e1"][0]["data"]["markets"], [])
        self.assertEqual(len(out["conflicts"]), 1)

    def test_full_book_claim_needs_complete_market_list(self):
        clock = FakeClock()
        with self.assertRaises(ValueError):
            fetch_closing_listing(["e1"], ["1"], lambda c, n: page([]),
                                  listing_budget(clock), full_book=True)


def verdict(eid, mid, name, spec, desc, **kw):
    v = {"eventId": eid, "verdict": "SELECTION",
         "bookAs": {"market_id": mid, "market_name": name,
                    "specifier": spec, "selection_desc": desc}}
    v.update(kw)
    return v


class TestRefreshDedup(unittest.TestCase):
    def test_plan_groups_events_and_keeps_market_1_first(self):
        verdicts = [
            verdict("e1", 18, "Over/Under", "total=2.5", "Over"),
            verdict("e1", 29, "BTTS", "", "Yes"),
            verdict("e1", 18, "Over/Under", "total=2.5", "Over"),
            verdict("e2", 18, "Over/Under", "total=3.5", "Over",
                    needs_odds_refresh=True),
        ]
        plan = plan_refresh_dedup(verdicts)
        self.assertEqual(plan["leg_instances"], 4)
        self.assertEqual(plan["unique_legs"], 3)
        self.assertEqual(plan["unique_events"], 2)
        self.assertEqual(plan["market_ids"], ["1", "18", "29"])
        # Needs-refresh event fetches before the rest.
        self.assertEqual(plan["groups"][0]["event_id"], "e2")

    def test_gated_identity_survives_and_candidates_opt_in(self):
        gated = {"eventId": "e1", "verdict": "SELECTION",
                 "bookAs": None,
                 "gated_original_pick": {"bookAs": {
                     "market_id": 18, "market_name": "Over/Under",
                     "specifier": "total=2.5",
                     "selection_desc": "Over"}}}
        candidate = verdict("e2", 29, "BTTS", "", "Yes",
                            verdict="NO_BET")
        plan = plan_refresh_dedup([gated, candidate])
        self.assertEqual(plan["unique_events"], 1)
        plan = plan_refresh_dedup([gated, candidate],
                                  include_candidates=True)
        self.assertEqual(plan["unique_events"], 2)

    def test_batch_supplies_all_waiters_fallback_fetches_once(self):
        verdicts = [
            verdict("e1", 18, "Over/Under", "total=2.5", "Over"),
            verdict("e1", 29, "BTTS", "", "Yes"),
            verdict("e2", 18, "Over/Under", "total=2.5", "Over"),
            verdict("e2", 29, "BTTS", "", "Yes"),
        ]
        payload = {"bizCode": 10000, "data": {"markets": [
            market(18, "Over/Under", "total=2.5", [("Over", 1.9)])]}}
        batch = lambda ids: ({"e1": (payload, "t1")}, 1)
        fetches = []
        fetch = lambda eid: (fetches.append(eid), (payload, "t2"))[1]
        out = execute_refresh_dedup(verdicts, batch, fetch)
        self.assertEqual(fetches, ["e2"])  # one fetch, two waiters
        self.assertEqual(len(out["supplied"]), 4)
        self.assertEqual(out["pending_event_ids"], [])
        self.assertEqual(out["supplied_events"], 2)

    def test_429_in_fallback_stops_queue_rest_pending(self):
        verdicts = [verdict("e%d" % i, 18, "Over/Under",
                            "total=2.5", "Over") for i in range(3)]
        fetches = []

        def fetch(eid):
            fetches.append(eid)
            return {"http_status": 429}, "t"

        out = execute_refresh_dedup(
            verdicts, lambda ids: ({}, 1), fetch)
        self.assertEqual(len(fetches), 1)  # hard stop, no more calls
        self.assertTrue(out["stopped_429"])
        self.assertEqual(len(out["pending_event_ids"]), 3)

    def test_19411_fallback_trips_breaker_and_stays_pending(self):
        clock = FakeClock()
        budget = SharedBudget("sportybet.com", "event", 0.4,
                              now_fn=clock.now, sleep_fn=clock.sleep)
        verdicts = [verdict("e1", 18, "Over/Under", "total=2.5",
                            "Over")]
        out = execute_refresh_dedup(
            verdicts, lambda ids: ({}, 1),
            lambda eid: ({"bizCode": 19411}, "t"), budget=budget)
        self.assertEqual(out["rate_limited"], 1)
        self.assertEqual(out["pending_event_ids"], ["e1"])
        self.assertEqual(out["supplied"], [])
        self.assertTrue(budget.breaker.blocked(clock.now()))

    def test_snapshot_stamp_and_skip_spend_no_budget(self):
        verdicts = [
            verdict("e1", 18, "Over/Under", "total=2.5", "Over",
                    odds_snapshot_id="snap-1"),
            verdict("e2", 18, "Over/Under", "total=2.5", "Over"),
        ]
        plan = plan_refresh_dedup(verdicts, snapshot_id="snap-1",
                                  skip_event_ids=["e2"])
        self.assertEqual(plan["unique_events"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
