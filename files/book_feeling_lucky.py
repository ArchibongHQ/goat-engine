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
- Journal: an intent entry carrying the bound leg hashes is
  written to feeling_lucky_journal.json BEFORE the E3 post
  (lane727 c5), under the journal lock, and the superseded
  code-bearing entry is archived in that same atomic write.
  Success replaces the intent with the booked entry keeping
  the intent hashes. A parsed rejection marks the entry
  failed and a later run may retry; any exception from the
  post marks it ambiguous and never auto-retries. On start,
  an intent, pending, or ambiguous entry with no code stops
  the run, even under --force, until recovery evidence closes
  it: reload of a found code proving leg identity then a
  journal completion entry, or a recorded Peter decision that
  no code exists. A booked entry for the same board
  fingerprint skips only beside its matching code record; a
  missing or mismatched code record refuses and never
  re-mints. A changed board books a revised slip. A corrupt
  booking journal ABORTS the run. A re-run never mints a
  duplicate code.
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
import booking_journal  # noqa: E402 intent hashes and journal lock
import safety_gates  # noqa: E402 delivered board proof guard
import run_date as _run_date  # noqa: E402 one calendar date from any run label
import board_generation  # noqa: E402
import delivery_receipts  # noqa: E402

SLIP_NAME = "feeling_lucky"
RATE_LIMIT_WAIT_S = 180


def _load_journal(path):
    return bms.load_journal(path)


BLOCKING_STATUSES = ("intent", "pending", "ambiguous")
RECOVERY_NOTE = (
    "intent recorded before the post; if this entry remains, "
    "recovery evidence closes it: reload of a found code "
    "proving leg identity then a journal completion entry, "
    "or a recorded Peter decision that no code exists")


def journal_decision(entry, slip, force=False):
    """book / skip / book_superseding / blocked (18 Dec 2026,
    lane727 c5).

    Blocking status is tested before force: an intent,
    pending, or ambiguous entry with no code may sit beside a
    live code, so no run mints over it, forced or not. A
    failed entry with no code is a clean rejection and may
    retry. A journaled code blocks re-booking only for the
    same board fingerprint. A changed board books a revised
    slip and the old entry is archived as superseded. A
    legacy entry with no fingerprint still blocks unless the
    slip records that it supersedes a board, so an unchanged
    board can never mint a duplicate."""
    if entry is None:
        return "book"
    if entry.get("status") in BLOCKING_STATUSES \
            and not entry.get("code"):
        return "blocked"
    if entry.get("status") in ("failed", "not_booked") \
            and not entry.get("code"):
        return "book"
    if force:
        return "book"
    entry_fp = entry.get("board_fingerprint")
    slip_fp = slip.get("board_fingerprint")
    if entry_fp and slip_fp and entry_fp == slip_fp:
        return "skip"
    if slip.get("supersedes_board_fingerprint") and \
            entry_fp != slip_fp:
        return "book_superseding"
    return "skip"


def blocking_refusal(entry):
    """Refusal line for a blocking entry, naming the status,
    the leg set hash prefix, and the recovery evidence that
    closes it. Never carries a code."""
    leg_set = str(entry.get("leg_set_hash") or "")
    prefix = leg_set[:12] if leg_set else "unrecorded"
    return (
        "REFUSED: Feeling Lucky journal holds status %s with "
        "no code (leg set %s); a code may already exist "
        "server-side, so this run mints nothing, forced or "
        "not, until recovery evidence closes it: reload of a "
        "found code proving leg identity then a journal "
        "completion entry, or a recorded Peter decision that "
        "no code exists" % (entry.get("status"), prefix))


def code_record_refusal(entry, code_path):
    """None when the code record beside a booked journal
    entry exists and its generation and fingerprint match
    the entry, else the refusal line. A booked journal with
    no matching code record is the crash-after-journal-write
    case; it never re-mints to rebuild the file."""
    try:
        with open(code_path, encoding="utf-8") as f:
            record = booking_journal.strict_json_load(f)
    except (OSError, ValueError):
        return (
            "REFUSED: Feeling Lucky journal holds a booked "
            "entry but the code record %s is a missing code "
            "record; refusing to re-mint to rebuild it"
            % code_path)
    if not isinstance(record, dict) \
            or record.get("generation_id") \
            != entry.get("generation_id") \
            or record.get("board_fingerprint") \
            != entry.get("board_fingerprint"):
        return (
            "REFUSED: Feeling Lucky code record %s is a "
            "mismatched code record beside the booked journal "
            "entry (generation or board fingerprint differs); "
            "refusing to re-mint" % code_path)
    return None


def orphan_code_record_refusal(entry, code_path):
    """Refusal when a code record has no journal entry beside it.

    The booked journal write lands before the code record, so
    a code record beside a missing journal entry, or beside
    an entry carrying no code, means the intent or booked
    entry was removed after a mint may already have happened.
    Minting again could duplicate that code. A code-bearing
    entry is judged by the normal skip, superseding, and
    force paths and never by this orphan guard.
    """
    if entry and entry.get("code"):
        return None
    if not os.path.lexists(code_path):
        return None
    if entry is None:
        beside = "a missing journal entry"
    else:
        beside = "a journal entry carrying no code"
    return (
        "REFUSED: Feeling Lucky code record %s sits beside %s; "
        "a code may already exist server-side, so this run "
        "mints nothing until recovery evidence closes it: "
        "reload of a found code proving leg identity then a "
        "journal completion entry, or a recorded Peter "
        "decision that no code exists" % (code_path, beside))


def standing_code_record_refusal(entry, code_path):
    """Refusal when a standing booked entry code record does
    not match it. A superseding or forced mint must never
    silently overwrite a record from another generation: that
    record may be the only local trace of a newer code while
    the journal was rolled back to an older entry."""
    if not entry or not entry.get("code"):
        return None
    if not os.path.lexists(code_path):
        return None
    return code_record_refusal(entry, code_path)


def intent_entry(slip, generation_id, requested, sels):
    """The exact intent shape lane609 settles: status, note,
    generation, both fingerprints, requested and bound leg
    counts, both leg hashes over the bound selections with
    category feeling_lucky, and intent time. No booked
    field, no totalOdds, no code, so the journal validator
    accepts it today with no schema edit."""
    return {
        "status": "intent",
        "note": RECOVERY_NOTE,
        "generation_id": generation_id,
        "board_fingerprint": slip.get("board_fingerprint"),
        "supersedes_board_fingerprint":
            slip.get("supersedes_board_fingerprint"),
        "requested": requested,
        "bound_legs": len(sels),
        "leg_identity_hash": booking_journal.leg_identity_hash(
            sels, category=SLIP_NAME),
        "leg_set_hash": booking_journal.leg_set_hash(
            sels, category=SLIP_NAME),
        "intent_at_utc": datetime.now(timezone.utc).isoformat(),
    }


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


def parsed_biz_code(resp):
    """Business code from a parsed mint response, or None.

    A non-record response is a parsed rejection, never a crash
    and never a code. Only a record can carry a business code.
    """
    return resp.get("bizCode") if isinstance(resp, dict) else None


def valid_mint_result(code_info):
    """True only for a record carrying code and load URL."""
    return (isinstance(code_info, dict)
            and bool(code_info.get("code"))
            and bool(code_info.get("loadUrl")))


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
        _executing_head, _executing_detail = executing_head(fallback_dir=run_dir)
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

    try:
        with open(os.path.join(run_dir, "feeling_lucky.json"),
                  encoding="utf-8") as f:
            slip = booking_journal.strict_json_load(f)
    except (OSError, ValueError) as exc:
        print(f"FATAL: feeling_lucky.json unreadable ({exc}); "
              "refusing to book Feeling Lucky")
        return 2
    if not isinstance(slip, dict):
        print("FATAL: feeling_lucky.json is not a JSON object; "
              "refusing to book Feeling Lucky")
        return 2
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

    # Journal lock (lane727 c5): after the suite gate and
    # composition pass, before journal load, held across load,
    # decision, binding, intent write, the post and its paced
    # retry, and the final write. Released on every exit,
    # including skip. Dry run takes no lock and writes
    # nothing. Holding across the rate-limit wait is accepted:
    # this lock guards only the Feeling Lucky journal, and
    # releasing mid-attempt would reopen the duplicate mint
    # window the intent exists to close.
    lock_fh = None
    if not args.dry_run:
        try:
            lock_fh = booking_journal.acquire_journal_lock(
                journal_path)
        except BlockingIOError:
            print("REFUSED: Feeling Lucky journal lock is held "
                  "by another run; refusing to mint beside a "
                  "held journal lock")
            return 2
    try:
        return _finish_booking(
            args, run_dir, out_dir, journal_path, code_path,
            slip, generation_id, legs)
    finally:
        if lock_fh is not None:
            lock_fh.close()


def _finish_booking(args, run_dir, out_dir, journal_path,
                    code_path, slip, generation_id, legs):
    journal = _load_journal(journal_path)
    entry = journal.get("slips", {}).get(SLIP_NAME)
    decision = journal_decision(entry, slip, args.force)
    if decision == "blocked":
        print(blocking_refusal(entry))
        return 2
    if decision == "skip":
        # A recorded code that was cancelled is never claimed
        # again from the journal entry (lane727 c6).
        _tomb = booking_journal.tombstone_match(
            journal, SLIP_NAME, generation_id,
            (entry or {}).get("leg_set_hash"),
            recorded_code=(entry or {}).get("code"))
        if _tomb is not None:
            print(booking_journal.tombstone_refusal(
                _tomb, SLIP_NAME, generation_id))
            return 2
        if not args.dry_run:
            refusal = code_record_refusal(entry, code_path)
            if refusal:
                print(refusal)
                return 2
        print(skip_message(entry))
        return 0

    orphan_refusal = orphan_code_record_refusal(entry, code_path)
    if orphan_refusal:
        if args.dry_run:
            print("DRY-RUN WARNING: %s This slip is not "
                  "bookable." % orphan_refusal)
            return 0
        print(orphan_refusal)
        return 2

    standing_refusal = standing_code_record_refusal(
        entry, code_path)
    if standing_refusal:
        if args.dry_run:
            print("DRY-RUN WARNING: %s This slip is not "
                  "bookable." % standing_refusal)
            return 0
        print(standing_refusal)
        return 2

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

    # Cancelled-code tombstone (lane727 c6): judged on the
    # bound leg set before the intent write and before any
    # post, force included. Dry run prints the match as a
    # warning, writes nothing, and never claims the slip
    # bookable.
    _tomb = booking_journal.tombstone_match(
        journal, SLIP_NAME, generation_id,
        booking_journal.leg_set_hash(sels, category=SLIP_NAME),
        recorded_code=(entry or {}).get("code"))
    if _tomb is not None:
        _line = booking_journal.tombstone_refusal(
            _tomb, SLIP_NAME, generation_id)
        if args.dry_run:
            print("DRY-RUN WARNING: %s This slip is not "
                  "bookable." % _line)
            return 0
        print(_line)
        return 2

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

    # Intent before post (lane727 c5): the archive move and
    # the intent entry land in one atomic journal write, so
    # an intent-write failure moves nothing and mints
    # nothing. Only a prior code-bearing entry is archived;
    # a prior failed entry is replaced without an archive
    # move, so clean-failure retries do not grow the archive.
    intent = intent_entry(slip, generation_id, len(legs), sels)
    if entry and entry.get("code"):
        archive_superseded(journal, slip.get("board_fingerprint"))
    journal["slips"][SLIP_NAME] = intent
    try:
        booking_journal.validate_journal(journal)
        bms.atomic_write_json(journal_path, journal)
    except (OSError, ValueError) as e:
        print(f"FATAL: Feeling Lucky intent write failed "
              f"({type(e).__name__}): {e}; refusing before "
              f"the post, because a code that cannot be "
              f"journaled must not be minted")
        return 2

    def mark_outcome(status, error):
        """Replace the intent with a failed or ambiguous
        entry keeping the intent hashes. Returns False when
        the marking write fails; the intent then remains on
        disk and blocks any rerun, which is the safe state."""
        marked = dict(intent)
        marked["status"] = status
        marked["error"] = error
        marked[status + "_at_utc"] = \
            datetime.now(timezone.utc).isoformat()
        journal["slips"][SLIP_NAME] = marked
        try:
            booking_journal.validate_journal(journal)
            bms.atomic_write_json(journal_path, journal)
        except (OSError, ValueError) as exc:
            print(f"FATAL: Feeling Lucky {status} journal "
                  f"write failed ({type(exc).__name__}): "
                  f"{exc}; the intent entry remains and "
                  f"blocks any rerun until recovery evidence "
                  f"closes it")
            return False
        return True

    # Outcome classification is exact (lane609): a parsed
    # non-success bizCode, including 19411 after the one
    # paced retry, is a clean failure. Any exception from
    # create_code, the AMBIGUITY invalid-code error or a
    # transport failure after its internal retries, is
    # ambiguous and never auto-retries. One intent covers
    # the first post and the paced retry.
    code_info, resp = None, None
    try:
        code_info, resp = bms.create_code(sels)
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
        print(f"E3 AMBIGUOUS ({error}); marked ambiguous, "
              f"never auto-retried")
        return 1 if mark_outcome("ambiguous", error) else 2
    if code_info is None:
        biz = parsed_biz_code(resp)
        if biz == 19411:
            print(f"E3 rate-limited (bizCode 19411) — waiting "
                  f"{RATE_LIMIT_WAIT_S}s for the limit to lift, one retry")
            time.sleep(RATE_LIMIT_WAIT_S)
            try:
                code_info, resp = bms.create_code(sels)
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
                print(f"E3 RETRY AMBIGUOUS ({error}); marked "
                      f"ambiguous, never auto-retried")
                return 1 if mark_outcome(
                    "ambiguous", error) else 2
            biz = parsed_biz_code(resp)
        if code_info is None:
            error = booking_journal.safe_response_label(resp)
            print(f"E3 FAILED {error}; marked failed, a later "
                  f"run may retry")
            return 1 if mark_outcome("failed", error) else 2

    if not valid_mint_result(code_info):
        error = ("mint result is not a record carrying code "
                 "and loadUrl; a code may exist server-side")
        print(f"E3 AMBIGUOUS ({error}); marked ambiguous, "
              f"never auto-retried")
        return 1 if mark_outcome("ambiguous", error) else 2
    total = 1.0
    for s in sels:
        total *= s["odds"]
    total = round(total, 2)
    journal["slips"][SLIP_NAME] = {
        "status": "booked",
        "code": code_info["code"],
        "generation_id": generation_id,
        "board_fingerprint": slip.get("board_fingerprint"),
        "supersedes_board_fingerprint":
            slip.get("supersedes_board_fingerprint"),
        "requested": intent["requested"],
        "bound_legs": intent["bound_legs"],
        "leg_identity_hash": intent["leg_identity_hash"],
        "leg_set_hash": intent["leg_set_hash"],
        "loadUrl": code_info["loadUrl"],
        "booked": len(sels),
        "totalOdds": total,
        "booked_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    try:
        booking_journal.validate_journal(journal)
        bms.atomic_write_json(journal_path, journal)
    except (OSError, ValueError) as e:
        print(f"FATAL: Feeling Lucky booked journal write "
              f"failed ({type(e).__name__}): {e}; the intent "
              f"entry remains on disk and blocks any rerun "
              f"until recovery evidence closes it: reload of "
              f"a found code proving leg identity then a "
              f"journal completion entry, or a recorded Peter "
              f"decision that no code exists")
        return 2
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
    try:
        bms.atomic_write_json(code_path, record)
    except OSError as e:
        print(f"FATAL: Feeling Lucky code record write failed "
              f"({type(e).__name__}): {e}; the booked journal "
              f"entry stands and a rerun refuses beside the "
              f"missing code record instead of re-minting")
        return 2
    print(f"Feeling Lucky: booked {len(sels)}/{len(legs)} "
          f"legs total {total} (ticket {code_info.get('ticket_legs')}); "
          f"code goes to WhatsApp only")
    print(f"wrote {code_path} and journaled {journal_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
