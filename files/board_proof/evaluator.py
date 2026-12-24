"""Separate evaluator with capped revision (Item 3).

Three seats stay separate. Producers produce picks. The
Arbiter chooses between them and signs. This evaluator checks
the signed board against stated criteria and can fail it,
naming the check. It cannot change a pick: it is pure, it
never mutates the board, and its result carries no board and
no pick. Revision rounds cap at two; a board still failing
after two rounds withholds with the failing checks named,
instead of looping. Deterministic checks run here; a judge
model seat, where the coordinator wires one, only ever adds
failures through the same result shape and holds the same
powers: fail and name, never fix by editing selections.
"""
from __future__ import annotations

from . import scopes

MAX_REVISION_ROUNDS = 2
_BANNED_DASHES = ("\u2014", "\u2013")


def _event_id(row):
    return str(row.get("eventId") or row.get("event_id") or "")


def _categories(board):
    slips = board.get("slips") or {}
    categories = slips.get("categories") or {}
    return categories if isinstance(categories, dict) else {}


def _is_forbidden(row):
    # One fence, one home: market_register.is_under_direction,
    # the same classifier acceptance must use. The local copy
    # missed Both Halves Under Yes, Both Halves Over No and
    # Or Under combos. Both Halves Under 1.5 - No is allowed
    # (Peter, 24 Dec 2026).
    import os as _os
    import sys as _sys
    _files = _os.path.dirname(_os.path.dirname(
        _os.path.abspath(__file__)))
    if _files not in _sys.path:
        _sys.path.insert(0, _files)
    from market_register import is_under_direction as _shared
    return _shared(row.get("market"), row.get("outcome"),
                   row.get("market_family") or row.get("family"))


def evaluate_board(board):
    """Check one signed board. Pure; never mutates the board.

    Returns ok, withheld, failures with named checks, and
    flags for disagreements that do not withhold, such as a
    side file disagreeing with the canonical board.
    """
    failures = []
    flags = []

    def fail(code, detail):
        failures.append({"code": code, "detail": detail})

    rows = [row for row in board.get("rows") or []
            if isinstance(row, dict)]
    categories = _categories(board)
    board_date = board.get("board_date")
    arbiter = board.get("arbiter") or {}

    if arbiter.get("producer_ok") is False:
        fail("producer_failed",
             "A producer step failed. Producer failure fails "
             "closed and the board withholds.")

    seen_ids = {}
    seen_fixtures = {}
    for row in rows:
        event_id = _event_id(row)
        if event_id in seen_ids:
            fail("duplicate_fixture_identity",
                 "Fixture %s appears twice under two names. "
                 "Identity is the Sportradar event identifier; "
                 "keep one row." % event_id)
        seen_ids[event_id] = row
        fixture_key = (str(row.get("home") or "").strip().lower(),
                       str(row.get("away") or "").strip().lower())
        if all(fixture_key) and fixture_key in seen_fixtures \
                and seen_fixtures[fixture_key] != event_id:
            fail("duplicate_fixture_identity",
                 "Fixture %s against %s appears under two event "
                 "identifiers." % fixture_key)
        seen_fixtures[fixture_key] = event_id

    finals = {str(final.get("event_id")): final
              for final in arbiter.get("final_picks") or []
              if isinstance(final, dict)}
    for row in rows:
        if row.get("verdict") != "SELECTION":
            continue
        final = finals.get(_event_id(row))
        if final is not None and (
                str(final.get("market")) != str(row.get("market"))
                or str(final.get("specifier") or "")
                != str(row.get("specifier") or "")
                or str(final.get("outcome"))
                != str(row.get("outcome"))):
            fail("canonical_final_mismatch",
                 "Canonical row for %s reads %s %s while the "
                 "Arbiter final reads %s %s. Booking from "
                 "pre-Arbiter files is forbidden; promote the "
                 "finals through the canonical step or withhold."
                 % (_event_id(row), row.get("market"),
                    row.get("outcome"), final.get("market"),
                    final.get("outcome")))
        if _is_forbidden(row):
            fail("forbidden_selection",
                 "Selection for %s is %s %s, which the standing "
                 "fence forbids. Pivot in the producer seat; "
                 "the evaluator never edits a pick."
                 % (_event_id(row), row.get("market"),
                    row.get("outcome")))

    slip_event_ids = set()
    for name, info in categories.items():
        legs = (info or {}).get("legs") or []
        if not legs and not (info or {}).get("empty_reason"):
            fail("category_empty_without_reason",
                 "Category %s is empty with no plain reason. "
                 "An honest short slip names why it is short."
                 % name)
        for leg in legs:
            event_id = str(leg.get("event_id")
                           or leg.get("eventId") or "")
            slip_event_ids.add(event_id)
            row = seen_ids.get(event_id)
            if row is None or row.get("verdict") != "SELECTION" \
                    or row.get("slip_eligible") is not True:
                fail("leg_not_in_selection_pool",
                     "Leg %s in %s is not an eligible selection. "
                     "A slip is never padded with a leg outside "
                     "the selection pool." % (event_id, name))
            elif row.get("simulated"):
                fail("simulated_fixture_in_slips",
                     "Simulated fixture %s reached %s. Simulated "
                     "fixtures stay excluded." % (event_id, name))
            for label in (row or {}).get("labels") or []:
                if not scopes.label_can_attach(
                        label, leg, board_date):
                    fail("stale_label_attached",
                         "A label stamped for %s on %s is attached "
                         "to leg %s on board %s. A stale label "
                         "cannot attach to a different leg or day."
                         % (label.get("event_id"),
                            label.get("board_date"), event_id,
                            board_date))

    for row in rows:
        if row.get("verdict") == "SELECTION" \
                and row.get("slip_eligible") is True \
                and _event_id(row) not in slip_event_ids \
                and not row.get("exception"):
            fail("selected_fixture_not_in_slips",
                 "Selected fixture %s reached no slip and "
                 "carries no named exception. Every selected "
                 "fixture reaches slips or names why not."
                 % _event_id(row))

    for dropped in board.get("dropped") or []:
        if not dropped.get("reason"):
            fail("silent_drop",
                 "Fixture %s was dropped with no reason "
                 "recorded. No fixture drops silently."
                 % dropped.get("event_id"))

    text = str(board.get("report_text") or "")
    if any(dash in text for dash in _BANNED_DASHES):
        fail("report_text_unclean",
             "Report text carries a banned dash. Fix the text "
             "in the producer seat and resubmit.")

    for name, side in (board.get("side_files") or {}).items():
        _delivered, side_flags = scopes.resolve_delivery(
            board, side)
        flags.extend("%s: %s" % (name, flag)
                     for flag in side_flags)

    return {"ok": not failures, "withheld": bool(failures),
            "failures": failures, "flags": flags}


def run_revision_loop(board, revise, max_rounds=MAX_REVISION_ROUNDS):
    """Evaluate, hand named failures to the producer seat,
    and cap revision at two rounds. The evaluator never
    edits the board itself; revise is the producer seat.
    A board still failing at the cap withholds."""
    if max_rounds > MAX_REVISION_ROUNDS:
        raise ValueError(
            "revision cap is two rounds; a higher cap needs a "
            "rule change, not a parameter")
    current = board
    result = evaluate_board(current)
    rounds = 0
    while not result["ok"] and rounds < max_rounds:
        current = revise(current, result["failures"])
        rounds += 1
        result = evaluate_board(current)
    return {
        "outcome": "ship" if result["ok"] else "withheld",
        "rounds": rounds,
        "failures": result["failures"],
        "flags": result["flags"],
        "board": current,
    }
