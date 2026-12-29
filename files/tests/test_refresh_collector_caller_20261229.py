"""Collector and caller seams: one bundle path, or refuse."""

import copy
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

from refresh_bundle import read_bundle  # noqa: E402
from refresh_collector_caller import (  # noqa: E402
    RefreshCollectorCallerError, assert_single_pricing_path,
    collect_bundle, reprice_from_bundle)

SNAPSHOT_ID = "snap-2026-12-29-0600"
SOURCE = "sportybet_nigeria_refresh"
GENERATION = "gen-2026-12-29-1"
DECISION = "2026-12-29T06:30:00Z"
START = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)


def clock(step_seconds=60):
    """Deterministic clock advancing one step per reading."""
    state = {"now": START}

    def read():
        moment = state["now"]
        state["now"] = moment + timedelta(seconds=step_seconds)
        return moment

    return read


def payload(markets=None, **overrides):
    """One fresh event payload in the refresh shape."""
    doc = {"bizCode": 10000, "data": {"markets": markets
           if markets is not None else [{
               "id": "18", "name": "Total Goals",
               "specifier": "2.5", "status": 0,
               "outcomes": [{"desc": "Over", "odds": 1.95},
                            {"desc": "Under", "odds": 1.85}]}]}}
    doc.update(overrides)
    return doc


def double_chance_market(name="Double Chance", family=None):
    """A complete exact Double Chance market, recorded in full."""
    market = {"id": "10", "name": name, "specifier": "",
              "status": 0,
              "outcomes": [
                  {"desc": "Home or Draw", "odds": 1.30},
                  {"desc": "Home or Away", "odds": 1.25},
                  {"desc": "Draw or Away", "odds": 1.60}]}
    if family is not None:
        market["family"] = family
    return market


def collect(fetch, requested=("sr:match:1",), **overrides):
    """Collect a bundle with the recorded test identity."""
    kwargs = {
        "snapshot_id": SNAPSHOT_ID, "source": SOURCE,
        "board_date": "2026-12-29", "generation_id": GENERATION,
        "collector": {"name": "refresh_collector_caller",
                      "version": 1, "head": "fc6e61a2+c522972b"},
        "clock_fn": clock(),
    }
    kwargs.update(overrides)
    return collect_bundle(list(requested), fetch, **kwargs)


def verdict(event_id="sr:match:1", **overrides):
    """A selection in the recorded verdict shape."""
    row = {
        "verdict": "SELECTION", "eventId": event_id,
        "market": "Total Goals", "specifier": "2.5",
        "outcome": "Over", "odds": 1.80, "raw_prob": 60.0,
        "implied_prob": 55.6, "c_hat": 60.0, "ev_value": 8.0,
        "value_edge": 4.4, "raw_edge": 4.4,
        "needs_odds_refresh": True,
        "bookAs": {"market_id": "18",
                   "market_name": "Total Goals",
                   "selection_desc": "Over", "specifier": "2.5"},
        "arbiter": {"final_pick": {"odds": 1.80}},
    }
    row.update(overrides)
    return row


class CollectorSeamTest(unittest.TestCase):
    """The collector records every fixture, fetches nothing."""

    def test_no_injected_fetch_refuses_by_name(self):
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "collector_fetch_missing"):
            collect(None)

    def test_collected_and_refused_fixtures_reconcile(self):
        def fetch(event_id):
            if event_id == "sr:match:2":
                raise ConnectionError("down")
            if event_id == "sr:match:3":
                return {"bizCode": 19411, "data": {"markets": []}}
            if event_id == "sr:match:4":
                return payload(markets=[])
            return payload()

        bundle, report = collect(
            fetch, ("sr:match:1", "sr:match:2", "sr:match:3",
                    "sr:match:4"))
        self.assertEqual(bundle["bundle_counts"]["requested"], 4)
        self.assertEqual(bundle["bundle_counts"]["collected"], 1)
        self.assertEqual(bundle["bundle_counts"]["refused"], 3)
        self.assertEqual(report["refused_fixtures"], {
            "sr:match:2": "transport_failed",
            "sr:match:3": "rate_limited",
            "sr:match:4": "rate_limited"})  # stop: never fetched
        market = bundle["fixtures"]["sr:match:1"]["markets"][0]
        self.assertEqual(market["outcomes"],
                         {"Over": 1.95, "Under": 1.85})

    def test_unusable_and_foreign_payloads_refuse_fixture(self):
        cases = [
            payload(markets=[{"name": "Total Goals",
                              "specifier": "2.5",
                              "outcomes": [{"desc": "Over",
                                            "odds": "soon"}]}]),
            payload(snapshot_id="snap-other"),
            None,
        ]
        for doc in cases:
            bundle, report = collect(lambda _id, doc=doc: doc)
            self.assertEqual(report["refused_fixtures"],
                             {"sr:match:1": "payload_unusable"})

    def test_inactive_outcome_recorded_not_priceable(self):
        doc = payload(markets=[{
            "id": "18", "name": "Total Goals", "specifier": "2.5",
            "outcomes": [{"desc": "Over", "odds": 1.95},
                         {"desc": "Under", "odds": 1.85,
                          "isActive": 0}]}])
        bundle, _report = collect(lambda _id: doc)
        market = bundle["fixtures"]["sr:match:1"]["markets"][0]
        self.assertEqual(market["outcomes"], {"Over": 1.95})
        self.assertEqual(market["outcomes_inactive"], ["Under"])

    def test_bundle_written_once_and_read_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(
                directory, "refresh_snapshot_2026-12-29.json")
            bundle, report = collect(
                lambda _id: payload(), bundle_path=path)
            self.assertEqual(report["bundle_path"], path)
            self.assertEqual(
                read_bundle(path, GENERATION, SOURCE,
                            "2026-12-29")["content_hash"],
                bundle["content_hash"])

    def test_identity_validated_before_first_fetch(self):
        calls = []
        def fetch(event_id):
            calls.append(event_id)
            return payload()
        for requested, overrides, reason in (
                (("sr:match:1", "sr:match:1"), {}, "fixture_duplicate"),
                ((), {}, "requested_universe_missing"),
                (("sr:match:1",), {"board_date": "29-12-2026"},
                 "board_date_unparsable"),
                (("sr:match:1",), {"snapshot_id": " "},
                 "snapshot_id_missing")):
            with self.assertRaisesRegex(Exception, reason):
                collect(fetch, requested, **overrides)
        self.assertEqual(calls, [])

    def test_rate_limit_stops_fetching_rest_refuse_named(self):
        calls = []
        def fetch(event_id):
            calls.append(event_id)
            return {"bizCode": 19411, "data": {"markets": []}}
        bundle, report = collect(
            fetch, ("sr:match:1", "sr:match:2", "sr:match:3"))
        self.assertEqual(calls, ["sr:match:1"])
        self.assertEqual(report["refused_fixtures"], {
            "sr:match:1": "rate_limited",
            "sr:match:2": "rate_limited",
            "sr:match:3": "rate_limited"})

    def test_sibling_odds_at_or_below_one_refuses_fixture(self):
        doc = payload(markets=[{
            "id": "18", "name": "Total Goals", "specifier": "2.5",
            "status": 0,
            "outcomes": [{"desc": "Over", "odds": 1.95},
                         {"desc": "Under", "odds": 1.0}]}])
        _bundle, report = collect(lambda _id: doc)
        self.assertEqual(report["refused_fixtures"],
                         {"sr:match:1": "payload_unusable"})


class CallerSeamTest(unittest.TestCase):
    """The caller prices from one bundle alone, or refuses."""

    def bundle(self, fetch=None, requested=("sr:match:1",)):
        doc, _report = collect(
            fetch or (lambda _id: payload()), requested)
        return doc

    def reprice(self, verdicts, bundle, **overrides):
        kwargs = {"expected_generation_id": GENERATION,
                  "decision_time": DECISION,
                  "expected_source": SOURCE,
                  "expected_board_date": "2026-12-29"}
        kwargs.update(overrides)
        return reprice_from_bundle(verdicts, bundle, **kwargs)

    def test_happy_path_stamps_one_snapshot(self):
        rows, report = self.reprice([verdict()], self.bundle())
        self.assertEqual(rows[0]["odds"], 1.95)
        self.assertEqual(rows[0]["odds_snapshot_id"], SNAPSHOT_ID)
        self.assertNotIn("needs_odds_refresh", rows[0])
        consumption = report["consumption"]
        self.assertEqual(consumption["pricing_path"],
                         "bundle_caller")
        self.assertEqual(consumption["old_loop"],
                         "replaced_not_run")
        self.assertEqual(consumption["generation_id"], GENERATION)

    def test_double_pricing_paths_refuse(self):
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "replace_old_loop_double_pricing"):
            assert_single_pricing_path(True, True)
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "replace_old_loop_no_pricing_path"):
            assert_single_pricing_path(False, False)
        self.assertEqual(assert_single_pricing_path(False, True),
                         "bundle_caller")
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "replace_old_loop_double_pricing"):
            self.reprice([verdict()], self.bundle(),
                         old_loop_also_wired=True)

    def test_prior_old_loop_record_refuses(self):
        row = verdict(arbiter_odds_refresh={
            "snapshot_id": "snap-old-loop"})
        before = copy.deepcopy(row)
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "old_loop_record_present"):
            self.reprice([row], self.bundle())
        self.assertEqual(row, before)
        row = verdict(odds_snapshot_id=SNAPSHOT_ID)
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "bundle_caller_already_repriced"):
            self.reprice([row], self.bundle())

    def test_refused_or_missing_fixture_refuses(self):
        bundle = self.bundle(
            lambda _id: {"bizCode": 19411, "data": {"markets": []}})
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "fixture_refused: sr:match:1 rate_limited"):
            self.reprice([verdict()], bundle)
        with self.assertRaisesRegex(
                RefreshCollectorCallerError, "fixture_missing"):
            self.reprice([verdict("sr:match:9")], self.bundle())

    def test_generation_mismatch_refuses(self):
        with self.assertRaisesRegex(Exception, "generation_"):
            self.reprice([verdict()], self.bundle(),
                         expected_generation_id="gen-other")
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "expected_generation_missing"):
            self.reprice([verdict()], self.bundle(),
                         expected_generation_id=None)

    def test_double_chance_refuses_pending_not_chosen(self):
        bundle = self.bundle(lambda _id: payload(
            markets=[double_chance_market()]))
        row = verdict(
            market="Double Chance", specifier="",
            outcome="Home or Draw",
            bookAs={"market_id": "10",
                    "market_name": "Double Chance",
                    "selection_desc": "Home or Draw",
                    "specifier": ""})
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "double_chance_pricing_decision_pending"):
            self.reprice([row], bundle)

    def test_mislabelled_double_chance_still_refuses(self):
        # Verdict labels hide it; the bundle market identity
        # names it across separators, so it still refuses.
        bundle = self.bundle(lambda _id: payload(markets=[
            double_chance_market(name="Double-Chance",
                                 family="goals")]))
        row = verdict(
            market="Double-Chance", specifier="",
            outcome="Home or Draw", market_family="goals",
            bookAs={"market_id": "10",
                    "market_name": "Double-Chance",
                    "selection_desc": "Home or Draw",
                    "specifier": ""})
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "double_chance_pricing_decision_pending"):
            self.reprice([row], bundle)

    def test_double_chance_1up_refuses_unruled(self):
        bundle = self.bundle(lambda _id: payload(markets=[
            double_chance_market(name="Double Chance - 1UP")]))
        row = verdict(
            market="Double Chance - 1UP", specifier="",
            outcome="Home or Draw",
            bookAs={"market_id": "10",
                    "market_name": "Double Chance - 1UP",
                    "selection_desc": "Home or Draw",
                    "specifier": ""})
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "double_chance_variant_unruled"):
            self.reprice([row], bundle)

    def test_suspended_selected_market_refuses(self):
        doc = payload(markets=[{
            "id": "18", "name": "Total Goals", "specifier": "2.5",
            "status": 1,
            "outcomes": [{"desc": "Over", "odds": 1.95},
                         {"desc": "Under", "odds": 1.85}]}])
        bundle = self.bundle(lambda _id: doc)
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "market_status_suspended"):
            self.reprice([verdict()], bundle)

    def test_nested_prior_pricing_stamp_refuses(self):
        row = verdict()
        row["arbiter"]["final_pick"]["odds_snapshot_id"] = "snap-old"
        with self.assertRaisesRegex(
                RefreshCollectorCallerError,
                "old_loop_record_present"):
            self.reprice([row], self.bundle())


if __name__ == "__main__":
    unittest.main()
