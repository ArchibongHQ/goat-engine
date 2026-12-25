#!/usr/bin/env python3
"""Book the "Feeling Lucky" slip on Bookie Nigeria via E3.

Feeling Lucky plan (Peter approved 4 Dec 2026):
~/workspace/your_files/daily-oracle-plan/feeling-lucky-plan-2026-12-04.md

Reads feeling_lucky.json (built by build_feeling_lucky.py) from
--run-dir, binds each leg live exactly like book_main_slips.py, and
mints ONE share code for the slip. Codes only — never a login, never
stake money.

Rules (same as the main slips, plan §4):
- Book at whatever live odds for the chosen market. Skip a leg only
  if its market is no longer offered or its kickoff is inside 10
  minutes (bind_live enforces both); the slip books short and the
  dropped legs are recorded.
- E3 share-code POST is NOT idempotent: retried ONLY on curl exit 6/7
  (inside post_json), max 3 attempts. Any other failure is an
  ambiguity error and is NEVER retried.
- Booking failure on bizCode 19411 (rate limit): ONE paced retry
  after a 180 s wait. If it still fails, the run fails with the error
  recorded — no silent failure, no silent skip.
- Journal: the code is journaled to feeling_lucky_journal.json
  IMMEDIATELY after its E3 success (atomic write). On start, a slip
  that already has a journaled code for the same board
  fingerprint is skipped unless --force; a changed board books
  a revised slip and archives the old entry as superseded. A
  corrupt booking journal ABORTS the run — it is never treated as
  empty. A re-run never mints a duplicate code.
- Never create a code with zero legs.

Writes feeling_lucky_code.json (code, loadUrl, booked legs, total
odds, unmatched legs) to --out-dir (default the run folder).
--dry-run binds live (E2 GET only) but makes NO E3 POST and writes
no journal or code file. It still honours an existing journal entry
(already journaled -> skip), so the duplicate guard is testable
without booking.

Usage:
    python3 book_feeling_lucky.py --run-dir <run folder> [--dry-run]
        [--out-dir <dir>] [--force]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

# Release gate composition (25 Dec 2026): Feeling Lucky mints a
# code from the main board generation, so it applies the same
# one authoritative decision as the pipeline booker. A withheld
# or disagreeing main board can never mint a Feeling Lucky code
# from a stale slip file. The module syncs with the gate set;
# if it is absent the import fails and nothing mints.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from release_gate_composition import assess_release_composition  # noqa: E402
# Shared suite stop gate (lane684 c2): same check as the early
# and main bookers, so a red, missing, stale, wrong-date or
# later-red-log suite state refuses before composition, journal
# touch, slip load for booking, or binding. The module syncs
# with the gate set; if it is absent the import fails and
# nothing mints, which is the safe direction.
from suite_gate import executing_head, suite_gate_or_stop  # noqa: E402

_HERE = os.path.dirname(os.path.abspath(__file__))
# book_main_slips.py lives in the run folder (the copy the board used);
# it is NOT in the live files dir. Resolve candidate dirs from --run-dir
# / GOAT_RUN_DIR first (production: the run folder holds it), then the
# current run folder, then the live files dir. The import below takes
# the first dir on the path that has it.
def _candidate_dirs():
    dirs = []
    for i, a in enumerate(sys.argv):
        if a == "--run-dir" and i + 1 < len(sys.argv):
            dirs.append(sys.argv[i + 1])
        elif a.startswith("--run-dir="):
            dirs.append(a.split("=", 1)[1])
    env = os.environ.get("GOAT_RUN_DIR")
    if env:
        dirs.append(env)
    dirs.append(os.path.expanduser("~/workspace/daily-runs/2026-12-04"))
    dirs.append(os.path.expanduser(
        "~/workspace/goals/daily-oracle-report-pipeline/files"))
    return dirs


for _d in reversed(_candidate_dirs()):
    sys.path.insert(0, _d)
sys.path.insert(0, _HERE)
import book_main_slips as bms  # noqa: E402
import safety_gates  # noqa: E402 delivered board proof guard
import run_date as _run_date  # noqa: E402 one calendar date from any run label
import board_generation  # noqa: E402
import delivery_receipts  # noqa: E402

SLIP_NAME = "feeling_lucky"
RATE_LIMIT_WAIT_S = 180


def _load_journal(path):
    return bms.load_journal(path)


def journal_decision(entry, slip, force=False):
    """book / skip / book_superseding (18 Dec 2026).

    A journaled code blocks re-booking only for the same board
    fingerprint. A changed board books a revised slip and the
    old entry is archived as superseded. A legacy entry with no
    fingerprint still blocks unless the slip records that it
    supersedes a board, so an unchanged board can never mint a
    duplicate."""
    if entry is None or force:
        return "book"
    entry_fp = entry.get("board_fingerprint")
    slip_fp = slip.get("board_fingerprint")
    if entry_fp and slip_fp and entry_fp == slip_fp:
        return "skip"
    if slip.get("supersedes_board_fingerprint") and \
            entry_fp != slip_fp:
        return "book_superseding"
    return "skip"


def skip_message(entry):
    """Skip line with no booking code in it: codes go to
    WhatsApp only, never to logs or chat."""
    return (f"SKIPPED: already journaled for this board "
            f"({entry.get('booked')} legs, total "
            f"{entry.get('totalOdds')}); not re-booked")


def archive_superseded(journal, new_fingerprint):
    """Move the current entry into journal['superseded']."""
    old = journal.get("slips", {}).get(SLIP_NAME)
    if not old:
        return
    journal.setdefault("superseded", []).append({
        **old,
        "superseded_at_utc": datetime.now(timezone.utc).isoformat(),
        "superseded_by_board_fingerprint": new_fingerprint,
    })


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="re-book even if a code is already journaled")
    args = ap.parse_args()

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    run_dir = args.run_dir or os.environ.get("GOAT_RUN_DIR") or \
        os.path.expanduser(f"~/workspace/daily-runs/{today}")
    out_dir = args.out_dir or run_dir
    if not args.dry_run:
        if not suite_gate_or_stop(run_dir):
            return 2
        _executing_head, _executing_detail = executing_head()
        print(_executing_detail)
        composition = assess_release_composition(
            run_dir, expected_head=_executing_head)
        if not composition["booking_allowed"]:
            for failure in composition["failures"]:
                print(f"FATAL: release gate composition: "
                      f"{failure}")
            print("FATAL: governing gate records do not agree "
                  "on one passing generation; Feeling Lucky "
                  "refuses to mint exactly as the pipeline "
                  "booker refuses")
            return 2
    journal_path = os.path.join(out_dir, "feeling_lucky_journal.json")
    code_path = os.path.join(out_dir, "feeling_lucky_code.json")

    with open(os.path.join(run_dir, "feeling_lucky.json"),
              encoding="utf-8") as f:
        slip = json.load(f)
    try:
        # Acceptance judges the merged delivery declaration set,
        # including legacy correction sibling files. Resolve
        # against its top level latest generation only, so older
        # correction rows do not create a false conflict.
        delivery_doc = delivery_receipts.load_delivery_receipts_set(
            run_dir)
        delivery_source = None
        if isinstance(delivery_doc, dict):
            delivery_source = {
                "generation_id": delivery_doc.get("generation_id"),
                "generation_conflict": delivery_doc.get(
                    "generation_conflict")}
        generation_id = board_generation.resolve_generation(
            slip,
            board_generation.load_json_doc(
                os.path.join(run_dir, "verdicts.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "slips.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "arbiter_record.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "release_gate.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "suite_result.json")),
            delivery_source,
            run_dir=run_dir)
        carried = board_generation.conflict_in_paths(
            [journal_path, code_path])
        if carried:
            raise board_generation.GenerationConflict(
                "carried Feeling Lucky record records a "
                "generation conflict: %s" % carried)
    except (board_generation.GenerationConflict,
            delivery_receipts.ReceiptError) as exc:
        print("FATAL: generation identity conflict, Feeling Lucky "
              "booking refused: %s" % exc)
        return 2
    legs = slip.get("legs") or []
    if not legs:
        print("NO SLIP: feeling_lucky.json has 0 legs — nothing to book")
        return 0
    # Delivered board stop, in code and not only in the job body:
    # minting needs a board that is not authoritatively withheld,
    # carries booked codes, and delivered both report files. A
    # prepared report beside a stale gate pass with no codes
    # refuses. Dry runs mint nothing and stay ungated.
    if not args.dry_run:
        slip_date = str(slip.get("date") or "")[:10]
        folder_date = _run_date.run_date(run_dir)
        if slip_date and slip_date != folder_date:
            print("REFUSED: feeling_lucky.json is dated %s but the "
                  "run folder board date is %s; refusing to book "
                  "Feeling Lucky from a stale slip"
                  % (slip_date, folder_date))
            return 2
        block = safety_gates.delivered_board_block(run_dir, folder_date)
        if block:
            print("REFUSED: %s; refusing to book Feeling Lucky"
                  % block)
            return 2

    journal = _load_journal(journal_path)
    decision = journal_decision(
        journal.get("slips", {}).get(SLIP_NAME), slip, args.force)
    if decision == "skip":
        print(skip_message(journal["slips"][SLIP_NAME]))
        return 0

    event_cache = {}
    bound = {}
    for leg in legs:
        # bind_live expects the verdict-shaped leg (eventId, bookAs,
        # market, specifier, outcome, odds, home, away).
        sel, reason = bms.bind_live(leg, event_cache)
        bound[leg["eventId"]] = (sel, reason, leg)
    sels = [s for (s, r, x) in bound.values() if s is not None]
    unmatched = [{"eventId": x["eventId"],
                  "match": f"{x['home']} v {x['away']}",
                  "reason": r}
                 for (s, r, x) in bound.values() if s is None]
    print(f"bound: {len(sels)}/{len(legs)}; unmatched: {len(unmatched)}")
    for u in unmatched:
        print(f"  dropped: {u['match']} — {u['reason']}")
    if not sels:
        print("NO CODE: 0 legs bound — refusing to create an empty code")
        return 1

    if args.dry_run:
        total = 1.0
        for s in sels:
            total *= s["odds"]
        print(f"DRY-RUN: would book {len(sels)}/{len(legs)} legs, "
              f"total odds {round(total, 2)} (no E3 POST, no journal)")
        for s in sels:
            print(f"  {s['_match']} | {s['_market']} {s['_outcome']} "
                  f"@{s['odds']} (analysed @{s['_analysed_odds']})")
        return 0

    code_info, resp = None, None
    try:
        code_info, resp = bms.create_code(sels)
    except Exception as e:
        print(f"E3 FAILED ({type(e).__name__}): {e}")
        return 1
    if code_info is None:
        biz = (resp or {}).get("bizCode")
        if biz == 19411:
            print(f"E3 rate-limited (bizCode 19411) — waiting "
                  f"{RATE_LIMIT_WAIT_S}s for the limit to lift, one retry")
            time.sleep(RATE_LIMIT_WAIT_S)
            try:
                code_info, resp = bms.create_code(sels)
            except Exception as e:
                print(f"E3 RETRY FAILED ({type(e).__name__}): {e}")
                return 1
        if code_info is None:
            print(f"E3 FAILED bizCode={biz}: {str(resp)[:300]}")
            return 1

    total = 1.0
    for s in sels:
        total *= s["odds"]
    total = round(total, 2)
    if decision != "skip":
        # Changed board, or a forced re-book: keep the old entry.
        archive_superseded(journal, slip.get("board_fingerprint"))
    journal["slips"][SLIP_NAME] = {
        "code": code_info["code"],
        "generation_id": generation_id,
        "board_fingerprint": slip.get("board_fingerprint"),
        "supersedes_board_fingerprint":
            slip.get("supersedes_board_fingerprint"),
        "loadUrl": code_info["loadUrl"],
        "booked": len(sels),
        "totalOdds": total,
        "booked_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    bms.atomic_write_json(journal_path, journal)
    record = {
        "date": slip.get("date"),
        "generation_id": generation_id,
        "board_fingerprint": slip.get("board_fingerprint"),
        "supersedes_board_fingerprint":
            slip.get("supersedes_board_fingerprint"),
        "revised": bool(slip.get("revised")),
        "code": code_info["code"],
        "loadUrl": code_info["loadUrl"],
        "requested": len(legs),
        "booked": len(sels),
        "ticket_legs": code_info.get("ticket_legs"),
        "totalOdds": total,
        "booked_at_utc": datetime.now(timezone.utc).isoformat(),
        "booked_legs": [{"eventId": s["eventId"], "match": s["_match"],
                         "bound_market": s["_market"],
                         "bound_outcome": s["_outcome"],
                         "bound_odds": s["odds"],
                         "analysed_odds": s["_analysed_odds"]}
                        for s in sels],
        "unmatched": unmatched,
    }
    os.makedirs(out_dir, exist_ok=True)
    bms.atomic_write_json(code_path, record)
    print(f"Feeling Lucky: booked {len(sels)}/{len(legs)} "
          f"legs total {total} (ticket {code_info.get('ticket_legs')}); "
          f"code goes to WhatsApp only")
    print(f"wrote {code_path} and journaled {journal_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
