import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import accel_budget as ab


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s


class TestAccelBudget(unittest.TestCase):
    def test_dedup_by_identity_shares_waiters(self):
        units = [ab.Unit("e1", "h", payload={"waiter": "a"}),
                 ab.Unit("e1", "h", payload={"waiter": "b"}),
                 ab.Unit("e2", "h")]
        out = ab.dedup(units)
        self.assertEqual([u.key for u in out], ["e1", "e2"])
        self.assertEqual(out[0].payload["waiters"], ["b"])

    def test_listing_pages_closing_slice(self):
        self.assertEqual(ab.listing_pages(59, list(range(12))), 2)
        self.assertEqual(ab.listing_pages(451, list(range(32))), 30)
        self.assertEqual(ab.listing_pages(0, [1]), 0)

    def test_contract_19411_never_data(self):
        self.assertEqual(ab.contract({"bizCode": 10000}), "data")
        self.assertEqual(ab.contract({}), "data")
        self.assertEqual(ab.contract({"bizCode": 19411}), "rate_limited")
        self.assertEqual(ab.contract({"bizCode": 19000}), "reject")
        self.assertEqual(ab.contract(None), "reject")

    def test_breaker_escalates_and_caps(self):
        b = ab.Breaker()
        self.assertEqual(b.trip(0), 10)
        self.assertEqual(b.trip(0), 20)
        for _ in range(6):
            until = b.trip(0)
        self.assertEqual(until, 120)
        b.success()
        self.assertEqual(b.trip(0), 10)

    def test_budget_never_beats_pace(self):
        clock = FakeClock()
        budget = ab.Budget("sportybet-listing", clock=clock, sleep=clock.sleep)
        for _ in range(5):
            self.assertTrue(budget.wait_turn())
        # 5 calls at 2.0s pace span at least 8s of waiting.
        self.assertGreaterEqual(clock.now, 8.0)
        self.assertEqual(budget.calls, 5)

    def test_deadline_abandons_instead_of_burning_window(self):
        clock = FakeClock()
        budget = ab.Budget("sportybet-listing", clock=clock, sleep=clock.sleep)
        budget.wait_turn()
        self.assertFalse(budget.wait_turn(deadline=1.0))

    def test_429_hard_stop(self):
        budget = ab.Budget("gismo")
        with self.assertRaises(ab.HardStop):
            budget.note({}, http_status=429)

    def test_priority_order_backfill_yields(self):
        units = [ab.Unit("bf", "h", ab.P3_BACKFILL),
                 ab.Unit("cl", "h", ab.P0_CLOSING_BOOKING),
                 ab.Unit("ac", "h", ab.P1_ACQUIRE_REFRESH)]
        self.assertEqual([u.key for u in ab.order(units)], ["cl", "ac", "bf"])


if __name__ == "__main__":
    unittest.main()
