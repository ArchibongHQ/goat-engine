"""Inventory widening (F-325): classification, budget plan, merge,
fail-open refetch, honest not-offered accounting."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import inventory_widening as iw


def ev(eid, listing, markets):
    return {"eventId": eid, "home": "H", "away": "A", "league": "L",
            "marketCount_listing": listing,
            "odds": {"markets": markets, "market_count": len(markets)}}


def mk(name, group="Main", desc=""):
    return {"id": name, "name": name, "desc": desc, "group": group,
            "outcomes": {"1": 2.0}}


def test_classify_statuses():
    assert iw.classify_fixture(ev("sr:match:1", 63, []))["status"] == "missing_detail"
    assert iw.classify_fixture(
        ev("sr:match:2", 515, [mk("1X2")] * 226))["status"] == "thin_detail"
    # Test-change-reason (24 Dec 2026 corners funnel fix): no
    # listing threshold proves absence. A large catalogue with no
    # Corners group is unconfirmed until the probe re-fetch.
    assert iw.classify_fixture(
        ev("sr:match:3", 515, [mk("1X2")] * 300)
    )["status"] == "no_corners_unconfirmed"
    assert iw.classify_fixture(
        ev("sr:match:4", 900, [mk("Corners Over/Under", "Corners")]
           + [mk("1X2")] * 600)
    )["status"] == "full_with_corners"
    assert iw.classify_fixture(
        ev("sr:match:5", 84, [mk("1X2")] * 75)
    )["status"] == "no_corners_unconfirmed"


def test_plan_priority_and_budget():
    events = [ev("sr:match:3", 515, [mk("1X2")] * 300),
              ev("sr:match:1", 63, []),
              ev("sr:match:2", 200, [mk("1X2")] * 50),
              ev("sr:match:4", 84, [mk("1X2")] * 75)]
    plan, deferred = iw.widening_plan(events, budget=2)
    assert [p["eventId"] for p in plan] == ["sr:match:1", "sr:match:2"]
    # Test-change-reason (24 Dec 2026 corners funnel fix): both
    # no-corners fixtures are probe candidates now, largest first,
    # so two probes sit behind the missing and thin refetches.
    assert deferred == 2
    plan, deferred = iw.widening_plan(events, budget=80)
    assert [p["eventId"] for p in plan] == [
        "sr:match:1", "sr:match:2", "sr:match:3", "sr:match:4"]
    assert [p["status"] for p in plan[2:]] == ["corners_probe"] * 2
    assert deferred == 0


def test_merge_union_fetched_wins():
    merged, added = iw.merge_markets(
        [mk("1X2"), mk("Over/Under", "Goals", "2.5")],
        [mk("1X2"), mk("Corners Over/Under", "Corners", "9.5")])
    assert added == 1 and len(merged) == 3


def test_widen_merges_and_confirms_not_offered():
    events = [ev("sr:match:1", 63, []),
              ev("sr:match:3", 515, [mk("1X2")] * 300)]
    fetched = {"sr:match:1": ([mk("1X2"),
                               mk("Corners Over/Under", "Corners", "9.5")], "ok"),
               "sr:match:3": ([mk("1X2")] * 300, "ok")}
    rep = iw.widen_events(events, pace_s=0,
                          fetcher=lambda eid: fetched[eid],
                          sleep=lambda s: None)
    outcomes = {r["eventId"]: r["outcome"] for r in rep["results"]}
    assert outcomes["sr:match:1"] == "widened"
    assert outcomes["sr:match:3"] == "not_offered_confirmed"
    assert events[0]["odds"]["market_count"] == 2
    assert events[0]["odds"]["inventory_widened"] is True


def test_widen_fail_open_keeps_stage1():
    events = [ev("sr:match:1", 63, [mk("1X2")])]
    rep = iw.widen_events(events, pace_s=0,
                          fetcher=lambda eid: (None, "bizCode=19411 rejected"),
                          sleep=lambda s: None)
    assert rep["results"][0]["outcome"] == "refetch_failed_kept_stage1"
    assert events[0]["odds"]["market_count"] == 1


def test_coverage_report_counts():
    events = [ev("sr:match:1", 900, [mk("Corners Over/Under", "Corners")]
                 + [mk("1X2")] * 600),
              ev("sr:match:2", 84, [mk("1X2")] * 75)]
    rep = iw.coverage_report(events)
    assert rep["fixtures"] == 2
    assert rep["corners_offered_fixtures"] == 1
    assert rep["fixtures_by_group"]["Corners"] == 1
