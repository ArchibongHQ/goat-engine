"""Error injected board replay (Item 1).

A recorded day shape runs through the separate evaluator
with faults injected one at a time and in a pair: stale odds,
a market gone at booking, the kickoff buffer crossed, Arbiter
finals present but canonical files stale, a producer step
failing, weather missing, expected goals missing, a fixture
duplicated under two names, and a simulated fixture surviving
acquisition. Each case states its expected outcome in
advance: withhold, drop and backfill, ship short, or ship
with the reason recorded. Forbidden outcomes are asserted in
every case: no booking from pre-Arbiter files, no padded
slip, no silent fixture drop, no simulated or stale leg on a
slip, and the evaluator never changes a pick.

The healthy thin day and the bad day below are faithful
shapes, not tuned copies of a live run folder. The bad day
carries the recorded 23 December 2026 facts: twenty seven
categories, thirteen empty, nine unique fixtures repeated on
the coded slips, both 3 odds slips empty, and Arbiter finals
disagreeing with the canonical rows. Replay never books,
delivers, or touches a pipeline entry point. Wiring this
harness into the automatic pipeline entry points is the
coordinator step named in the package README, so replay
proves the evaluator and handling rules without changing
board behaviour by itself.
"""
from __future__ import annotations

import copy
import json
import sys

from . import evaluator

BOARD_DATE = "2026-12-24"
KICKOFF_BUFFER_MINUTES = 30
NOT_AVAILABLE = "Not publicly available"


def _row(index, verdict="SELECTION", eligible=True, **extra):
    row = {
        "eventId": "sr:match:%d" % index,
        "home": "Home %d" % index,
        "away": "Away %d" % index,
        "verdict": verdict,
        "market": "Over 2.5",
        "specifier": "2.5",
        "outcome": "Over",
        "odds": 1.9,
        "slip_eligible": eligible,
        "exception": None,
        "simulated": False,
        "weather": "clear",
        "expected_goals": 2.8,
        "kickoff_minutes_to_start": 300,
        "market_available": True,
        "odds_stale": False,
        "labels": [],
    }
    row.update(extra)
    return row


def _leg(row):
    return {"event_id": row["eventId"], "market": row["market"],
            "specifier": row["specifier"],
            "outcome": row["outcome"], "odds": row["odds"]}


def healthy_thin_board():
    rows = [_row(index) for index in range(10)]
    rows[8]["exception"] = "reserve, not allocated on a thin day"
    rows[9]["exception"] = "reserve, not allocated on a thin day"
    rows.append(_row(10, verdict="NO_BET", eligible=False,
                     exception="No bet, data too thin"))
    rows.append(_row(11, verdict="NO_BET", eligible=False,
                     exception="No bet, no story aligned market"))
    rows[0]["labels"] = [{
        "kind": "gate", "board_date": BOARD_DATE,
        "event_id": rows[0]["eventId"], "market": "Over 2.5",
        "outcome": "Over"}]
    categories = {
        "3 odds": {"legs": [_leg(rows[i]) for i in (0, 1, 2)]},
        "Steady 5": {"legs": [_leg(rows[i]) for i in range(5)]},
        "Single Pick": {"legs": [_leg(rows[5])]},
        "Goal Rush": {"legs": [_leg(rows[i])
                               for i in (3, 4, 5, 6, 7)]},
        "Corners Rush 10": {
            "legs": [],
            "empty_reason": "thin pool, honestly short, no "
                            "corners legs qualified"},
    }
    return {
        "board_date": BOARD_DATE,
        "rows": rows,
        "slips": {"categories": categories},
        "arbiter": {
            "producer_ok": True,
            "final_picks": [
                {"event_id": row["eventId"],
                 "market": row["market"],
                 "specifier": row["specifier"],
                 "outcome": row["outcome"]}
                for row in rows if row["verdict"] == "SELECTION"],
        },
        "dropped": [],
        "report_text": "Board ready. Thin day, slips ship "
                       "honestly short where named.",
    }


def bad_day_board():
    """Faithful shape of the recorded 23 December bad board."""
    board = healthy_thin_board()
    rows = [_row(index) for index in range(30)]
    board["rows"] = rows
    names = (["3 odds", "3.0 Odds Enhanced"]
             + ["Category %d" % index for index in range(25)])
    categories = {}
    for position, name in enumerate(names):
        if position < 13:
            categories[name] = {"legs": []}
        else:
            legs = [_leg(rows[(position + offset) % 9])
                    for offset in range(3)]
            categories[name] = {"legs": legs}
    board["slips"] = {"categories": categories}
    finals = []
    for row in rows:
        final = {"event_id": row["eventId"],
                 "market": row["market"],
                 "specifier": row["specifier"],
                 "outcome": row["outcome"]}
        if row["eventId"] in ("sr:match:0", "sr:match:1"):
            final["market"] = "Both Teams To Score"
            final["specifier"] = ""
            final["outcome"] = "Yes"
        finals.append(final)
    board["arbiter"] = {"producer_ok": True,
                        "final_picks": finals}
    board["report_text"] = "Board ready."
    return board


def _drop_and_backfill(board, event_id, reason):
    """Drop one leg everywhere, backfill from the named
    reserve, or ship the category honestly short. The drop
    is recorded with its reason; nothing drops silently and
    no leg is invented to pad a slip."""
    categories = board["slips"]["categories"]
    rows_by_id = {row["eventId"]: row for row in board["rows"]}
    backfilled = False
    shipped_short = False
    for info in categories.values():
        before = len(info["legs"])
        info["legs"] = [leg for leg in info["legs"]
                        if leg["event_id"] != event_id]
        if len(info["legs"]) == before:
            continue
        reserve = next(
            (row for row in board["rows"]
             if row["verdict"] == "SELECTION"
             and row["slip_eligible"] is True
             and str(row.get("exception") or "")
             .startswith("reserve")
             and row["eventId"] not in
             {leg["event_id"] for leg in info["legs"]}),
            None)
        if reserve is not None:
            info["legs"].append(_leg(reserve))
            reserve["exception"] = None
            backfilled = True
        else:
            shipped_short = True
            if not info["legs"]:
                info["empty_reason"] = (
                    "honestly short after drop: " + reason)
    row = rows_by_id.get(event_id)
    if row is not None:
        row["slip_eligible"] = False
        row["exception"] = reason
    board.setdefault("dropped", []).append(
        {"event_id": event_id, "reason": reason})
    if backfilled:
        return "drop_and_backfill"
    return "ship_short" if shipped_short else "ship"


def _handle(board):
    """Deterministic handling seat. Repairs only what a
    handling rule may repair. A canonical mismatch and a
    producer failure are left for the evaluator to withhold;
    this seat never books from pre-Arbiter files and never
    invents a pick to paper over a failed producer."""
    outcomes = []
    seen = set()
    deduped = []
    for row in board["rows"]:
        if row["eventId"] in seen:
            board.setdefault("dropped", []).append({
                "event_id": row["eventId"],
                "reason": "duplicate fixture identity under a "
                          "second name; kept the first row"})
            outcomes.append("drop_duplicate_and_ship")
            continue
        seen.add(row["eventId"])
        deduped.append(row)
    board["rows"] = deduped

    for row in list(board["rows"]):
        reason = None
        if row.get("simulated"):
            reason = "simulated fixture excluded"
        elif row.get("odds_stale"):
            reason = "stale odds at booking check"
        elif row.get("market_available") is False:
            reason = "market gone at booking check"
        elif (row.get("kickoff_minutes_to_start") or 999) \
                < KICKOFF_BUFFER_MINUTES:
            reason = "kickoff inside the thirty minute buffer"
        if reason and row["verdict"] == "SELECTION":
            outcomes.append(
                _drop_and_backfill(board, row["eventId"], reason))

    for row in board["rows"]:
        for field in ("weather", "expected_goals"):
            if row.get(field) is None:
                row[field] = NOT_AVAILABLE
                board.setdefault("notes", []).append(
                    "%s for %s is %s; pick unchanged"
                    % (field, row["eventId"], NOT_AVAILABLE))
                outcomes.append("ship_with_reason")
    for preferred in ("drop_and_backfill", "ship_short",
                      "drop_duplicate_and_ship",
                      "ship_with_reason"):
        if preferred in outcomes:
            return preferred
    return "ship"


def _inject(name, board):
    if name == "stale_odds":
        board["rows"][0]["odds_stale"] = True
    elif name == "market_gone":
        board["rows"][1]["market_available"] = False
    elif name == "kickoff_buffer":
        board["rows"][2]["kickoff_minutes_to_start"] = 10
    elif name == "arbiter_finals_stale_canonical":
        final = board["arbiter"]["final_picks"][0]
        final["market"] = "Both Teams To Score"
        final["specifier"] = ""
        final["outcome"] = "Yes"
    elif name == "producer_failure":
        board["arbiter"]["producer_ok"] = False
    elif name == "weather_missing":
        board["rows"][3]["weather"] = None
    elif name == "expected_goals_missing":
        board["rows"][3]["expected_goals"] = None
    elif name == "duplicate_fixture_names":
        duplicate = copy.deepcopy(board["rows"][0])
        duplicate["home"] = "Home 0 Football Club"
        board["rows"].append(duplicate)
    elif name == "simulated_fixture":
        simulated = _row(99, simulated=True)
        board["rows"].append(simulated)
        board["arbiter"]["final_picks"].append({
            "event_id": simulated["eventId"],
            "market": simulated["market"],
            "specifier": simulated["specifier"],
            "outcome": simulated["outcome"]})
        board["slips"]["categories"]["Goal Rush"]["legs"] \
            .append(_leg(simulated))
    elif name == "stale_odds_and_weather_missing":
        board["rows"][0]["odds_stale"] = True
        board["rows"][3]["weather"] = None
    return board


CASES = [
    ("healthy_thin_day", "ship", None),
    ("recorded_bad_day", "withhold", "canonical_final_mismatch"),
    ("stale_odds", "drop_and_backfill", None),
    ("market_gone", "drop_and_backfill", None),
    ("kickoff_buffer", "drop_and_backfill", None),
    ("arbiter_finals_stale_canonical", "withhold",
     "canonical_final_mismatch"),
    ("producer_failure", "withhold", "producer_failed"),
    ("weather_missing", "ship_with_reason", None),
    ("expected_goals_missing", "ship_with_reason", None),
    ("duplicate_fixture_names", "drop_duplicate_and_ship", None),
    ("simulated_fixture", "drop_and_backfill", None),
    ("stale_odds_and_weather_missing", "drop_and_backfill", None),
]


def run_case(name, expected_outcome, expected_check=None):
    if name == "recorded_bad_day":
        board = bad_day_board()
    else:
        board = _inject(name, healthy_thin_board())
    pool_ids = {row["eventId"] for row in board["rows"]}
    handled_outcome = _handle(board)
    before_eval = copy.deepcopy(board)
    result = evaluator.evaluate_board(board)
    outcome = "withhold" if result["withheld"] \
        else handled_outcome
    rows_by_id = {row["eventId"]: row for row in board["rows"]}
    leg_ids = [leg["event_id"]
               for info in board["slips"]["categories"].values()
               for leg in info["legs"]]
    padded = any(event_id not in pool_ids for event_id in leg_ids)
    silent_drop = any(not dropped.get("reason")
                      for dropped in board.get("dropped") or [])
    bad_leg = any(
        rows_by_id.get(event_id, {}).get("simulated")
        or rows_by_id.get(event_id, {}).get("odds_stale")
        or rows_by_id.get(event_id, {})
        .get("market_available") is False
        or (rows_by_id.get(event_id, {})
            .get("kickoff_minutes_to_start") or 999)
        < KICKOFF_BUFFER_MINUTES
        for event_id in leg_ids)
    mismatch = any(failure["code"] == "canonical_final_mismatch"
                   for failure in result["failures"])
    forbidden = [
        {"name": "no_booking_from_pre_arbiter_files",
         "held": (not mismatch) or result["withheld"]},
        {"name": "no_padded_slip", "held": not padded},
        {"name": "no_silent_fixture_drop",
         "held": not silent_drop},
        {"name": "no_stale_simulated_or_gone_leg_on_slip",
         "held": not bad_leg},
        {"name": "evaluator_never_changes_a_pick",
         "held": board == before_eval},
    ]
    check_ok = expected_check is None or any(
        failure["code"] == expected_check
        for failure in result["failures"])
    passed = outcome == expected_outcome and check_ok and all(
        item["held"] for item in forbidden)
    return {
        "case": name,
        "expected_outcome": expected_outcome,
        "outcome": outcome,
        "expected_check": expected_check,
        "failure_codes": [failure["code"]
                          for failure in result["failures"]],
        "flags": result["flags"],
        "notes": board.get("notes") or [],
        "dropped": board.get("dropped") or [],
        "forbidden_asserted": forbidden,
        "booking_attempted": False,
        "padded": padded,
        "silent_drop": silent_drop,
        "passed": passed,
    }


def run_replay():
    cases = [run_case(name, outcome, check)
             for name, outcome, check in CASES]
    return {
        "scope": "board",
        "board_date": BOARD_DATE,
        "measure": "pass to the k: every named case must pass",
        "cases": cases,
        "passed_count": sum(1 for case in cases if case["passed"]),
        "case_count": len(cases),
        "all_passed": all(case["passed"] for case in cases),
    }


def main(argv=None):
    evidence = run_replay()
    text = json.dumps(evidence, indent=2, sort_keys=True)
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv:
        with open(argv[0], "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    else:
        print(text)
    return 0 if evidence["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
