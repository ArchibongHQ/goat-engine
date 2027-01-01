"""Production entrypoint for the booking delivery caller.

Purpose: the one production booking path. It replaced the
book_slips_api.py booking loop and the Oracle native daily
call in the serial slot (30 December 2026); book_slips_api.py
keeps gate composition, backfill, journal lock, booking log
and codes merge, and hands its final composition here.

Today the pipeline book step (PIPELINE_WIRING.md step 1f) runs
book_slips_api.py --book. That loop books GOAT slips through its
own book_one path and Oracle native categories through
oracle_native_caller.book_oracle_native_daily. Calling
booking_delivery_caller.book_board beside that loop would mint
the same leg sets twice through two journals, so the serial slot
must replace the loop with this caller in one change, never add
it beside the loop.

Check mode ships in the CLI beside --book; run_production_booking
below is the one-caller replacement, live seams only on
explicit live=True:

- It loads the real run-folder artefacts the slot will book:
  slips.json for GOAT entries, oracle_native_categories.json
  for Oracle native entries, and verdicts.json for the Arbiter
  signed finals and acquired fixture universe.
- It runs book_board with no mint and no reload seam, so the
  enrichment census gate, the signed-final guard and the seam
  checks all run and refuse by name with zero side effects. An
  empty or malformed population, an absent signed-final
  artefact, and every other refusal exit nonzero from the
  command line; a refused check never reads as success.
- Check mode never mints a code, sends a message, writes a
  journal or places a stake. The --book flag wires the bind
  adapter over the existing booker seams and books through
  the same one caller; it never stakes money.

Slot wiring, landed:

1. Build the bind adapter over book_slips_api.bind_leg with the
   same event cache, listing, reprice context and fetcher the
   loop uses today, and pass make_booker_mint(bind) plus
   make_booker_reload() into book_board. No second create_code
   path: both seams already default to book_slips_api.
2. Delete the book_one loop and the book_oracle_native_daily
   call from book_slips_api.py in the same change, keeping its
   gate composition, journal lock, booking log and codes merge.
   One journal path, shared, so intent and ambiguous records
   from either era block duplicate mints.
3. Signed finals and the acquired fixture universe already
   load from verdicts.json in check mode; keep that binding
   when the mint seam is wired, so the guard and the census
   bind to the same generation.
4. Send through send_board_once only after booking rows carry
   reload-verified codes and SportyBet links, then reconcile
   delivery receipts against delivery_ledger before any resend
   decision. Receipts record once; the ledger is the resend
   authority, never the sender return value alone.
5. Rollback is the predecessor head: the old loop returns whole,
   and the shared journal makes already-minted leg sets alias
   instead of re-minting.
"""
import argparse
import json
import os
import sys

import board_generation
import run_date
import booking_delivery_caller as caller
import board_emit_delivery
import delivery_receipts
import frozen_booking_receipt

SLIPS_NAME = "slips.json"
NATIVE_NAME = "oracle_native_categories.json"
VERDICTS_NAME = "verdicts.json"
# Peter, 1 Jan 2027: no print-only native rows; both book
# with exact reload. Empty named contract, count zero.
PRINT_ONLY_NATIVE = frozenset()
# One shared journal with the old loop era: the dated journal
# path run_date resolves, never a second journal beside it.
JOURNAL_NAME = None

def journal_path_for(run_dir):
    """Shared dated booking journal for a run folder."""
    return run_date.default_journal_path(run_dir)


class ArtefactRefused(ValueError):
    """A run-folder artefact is absent or unreadable; fail closed."""


def _load_json(run_dir, name):
    """Load one run-folder JSON artefact or refuse by name.

    Inputs: run directory and artefact file name. Output: the
    parsed document. Failure: ArtefactRefused naming the file,
    never raw parser text, so a corrupt artefact cannot leak
    content into a report.
    """
    path = os.path.join(run_dir, name)
    if not os.path.exists(path):
        raise ArtefactRefused(
            "%s absent in the run folder; nothing booked" % name)
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise ArtefactRefused(
            "%s unreadable: %s; nothing booked"
            % (name, type(exc).__name__)) from None


def load_goat_entries(run_dir):
    """GOAT booking entries from the verified slips.json.

    The slips document is membership authority: entries pass
    through exactly as built, category and legs unchanged, so
    check mode sees the same leg sets the slot will book.
    """
    doc = _load_json(run_dir, SLIPS_NAME)
    slips = doc.get("slips") if type(doc) is dict else None
    if type(slips) is not list:
        raise ArtefactRefused(
            "slips.json carries no slips list; nothing booked")
    return slips


def load_native_entries(run_dir, generation_id=None):
    """Oracle native entries, or an empty list when absent.

    Absence is a named empty population here, matching the
    native caller today: the board can still check GOAT entries
    while the native artefact blocker is reported by name in
    the plan. A present but unreadable artefact refuses.
    """
    path = os.path.join(run_dir, NATIVE_NAME)
    if not os.path.exists(path):
        return [], "%s absent; native population not supplied" % (
            NATIVE_NAME)
    doc = _load_json(run_dir, NATIVE_NAME)
    entries = None
    if type(doc) is dict:
        if "entries" in doc and "categories" in doc:
            raise ArtefactRefused(
                "%s carries both entries and categories; one "
                "recorded shape must win by name, nothing booked"
                % NATIVE_NAME)
        entries = doc.get("entries") if "entries" in doc \
            else doc.get("categories")
    if type(entries) is not list:
        raise ArtefactRefused(
            "%s carries no entries list; nothing booked"
            % NATIVE_NAME)
    # Generation stamp, as the old native daily caller required:
    # a present native population books only under its exact
    # board generation. A wholly mapped population holds under
    # decision A7 either way and reaches its held rows.
    if generation_id is not None and entries and not all(
            type(entry) is dict and caller.is_mapped_entry(entry)
            for entry in entries):
        stamp = doc.get("generation_id") if type(doc) is dict \
            else None
        if stamp != generation_id:
            raise ArtefactRefused(
                "%s generation stamp does not match the board "
                "generation; native categories held, nothing "
                "booked" % NATIVE_NAME)
    return entries, None


def _is_signed_final(row):
    """Arbiter signed-final stamp, mirroring leg_parity."""
    if type(row) is not dict:
        return False
    if row.get("arbiter_final") is True:
        return True
    if row.get("arbiter_final") is False:
        return False
    return row.get("source") == "arbiter_final"


def load_signed_final_inputs(run_dir, *, board_date=None,
                             generation_id=None):
    """Signed finals and acquired ids from verdicts.json.

    Output: (signed_finals, acquired_event_ids, blocker). An
    absent, unreadable, unbound or final-free artefact returns
    a named blocker instead of letting the guard pass
    vacuously or silently skip. Binding is the real envelope:
    "date" must match the requested board date, generation
    resolves from the stamped generation_id through
    board_generation (manifest corroboration included), and
    fixture_universe_event_ids must be a non-empty list of
    unique event ids. A bare list is unbound and refuses.
    """
    path = os.path.join(run_dir, VERDICTS_NAME)
    if not os.path.exists(path):
        return None, None, (
            "%s absent in the run folder; signed-final guard "
            "cannot run, nothing booked" % VERDICTS_NAME)
    try:
        doc = _load_json(run_dir, VERDICTS_NAME)
    except ArtefactRefused as exc:
        return None, None, str(exc)
    if type(doc) is list:
        return None, None, (
            "%s is a bare verdicts list with no date or "
            "generation binding; signed-final guard refused, "
            "nothing booked" % VERDICTS_NAME)
    if type(doc) is not dict:
        return None, None, (
            "%s is not a verdicts envelope record; "
            "signed-final guard refused, nothing booked"
            % VERDICTS_NAME)
    # The real merge_main envelope binds by "date", never
    # "board_date". A stale or undated artefact must not pass
    # beside a requested board date.
    recorded_date = doc.get("date")
    legacy_date = doc.get("board_date")
    if legacy_date and recorded_date \
            and legacy_date != recorded_date:
        return None, None, (
            "%s date and board_date disagree; signed-final "
            "guard refused, nothing booked" % VERDICTS_NAME)
    if board_date and recorded_date != board_date:
        return None, None, (
            "%s date %r does not match the requested board "
            "date %r; signed-final guard refused, nothing "
            "booked" % (VERDICTS_NAME, recorded_date, board_date))
    # Generation source, named: the generation_id stamped on
    # verdicts.json, resolved through board_generation so a
    # conflicting board_generation.json manifest also refuses.
    # No stamped identity is unproven, never assumed current.
    try:
        resolved = board_generation.resolve_generation(
            doc, run_dir=run_dir)
    except board_generation.GenerationConflict as exc:
        return None, None, (
            "%s generation binding refused: %s; nothing booked"
            % (VERDICTS_NAME, exc))
    if not resolved:
        return None, None, (
            "%s carries no generation_id; generation source "
            "unproven, signed-final guard refused, nothing "
            "booked" % VERDICTS_NAME)
    if generation_id and resolved != generation_id:
        return None, None, (
            "%s generation_id does not match the requested "
            "board generation; signed-final guard refused, "
            "nothing booked" % VERDICTS_NAME)
    rows = doc.get("verdicts")
    universe = doc.get("fixture_universe_event_ids")
    if type(universe) is not list or not universe or any(
            type(row) is not str or not row.strip()
            or row != row.strip() for row in universe) \
            or len(set(universe)) != len(universe):
        return None, None, (
            "%s fixture_universe_event_ids is absent, empty "
            "or malformed; census gate cannot bind, nothing "
            "booked" % VERDICTS_NAME)
    acquired = list(universe)
    if type(rows) is not list:
        return None, None, (
            "%s carries no verdicts list; signed-final guard "
            "cannot run, nothing booked" % VERDICTS_NAME)
    if not any(_is_signed_final(row) for row in rows):
        return None, None, (
            "%s carries no Arbiter signed finals; the guard "
            "never passes vacuously, nothing booked"
            % VERDICTS_NAME)
    return rows, acquired, None


def _population_problems(goat_entries, native_entries):
    """Named refusals for an empty or unmintable population.

    Check mode must refuse these by name itself: book_board
    seam checks skip entries that could not mint, and the
    booking loops then raise on the missing seam instead of
    returning a refusal record.
    """
    problems = []
    mintable = 0
    for label, entries in (("GOAT", goat_entries),
                           ("Oracle native", native_entries)):
        for index, entry in enumerate(entries):
            where = "%s entry %d" % (label, index)
            if type(entry) is not dict:
                problems.append(
                    "%s is not a record; check refused, "
                    "nothing booked" % where)
                continue
            legs = entry.get("legs")
            if label == "Oracle native" and type(legs) in (
                    list, tuple) and not legs:
                # Lawful empty native row: thin ships short,
                # never padded, and empty never mints. It is a
                # named state, not a population refusal.
                continue
            if type(legs) not in (list, tuple) or not legs:
                problems.append(
                    "%s carries no legs; check refused, "
                    "nothing booked" % where)
                continue
            if any(type(leg) is not dict for leg in legs):
                problems.append(
                    "%s carries a leg that is not a record; "
                    "check refused, nothing booked" % where)
                continue
            mintable += 1
    if not goat_entries and not native_entries:
        problems.append(
            "booking population is empty: slips.json carries "
            "no GOAT entries and no Oracle native population "
            "was supplied; check refused, nothing booked")
    elif not mintable and not problems:
        problems.append(
            "booking population carries no mintable entry; "
            "check refused, nothing booked")
    return problems


def check_production_booking(run_dir, *, board_date, generation_id,
                             signed_finals=None,
                             acquired_event_ids=None):
    """Assemble entries and run every pre-mint gate, minting none.

    Output: a plan record naming entry counts, the native
    artefact blocker when present, and the book_board refusal.
    With entries present the refusal must be the missing mint
    seam, which proves census and signed-final gates passed.
    Any other refusal names the gate that stopped the board.
    """
    try:
        goat_entries = load_goat_entries(run_dir)
        native_entries, native_blocker = \
            load_native_entries(run_dir, generation_id)
    except ArtefactRefused as exc:
        return {
            "mode": "check", "board_date": board_date,
            "generation_id": generation_id, "goat_entries": 0,
            "native_entries": 0, "native_blocker": None,
            "signed_finals": 0,
            "journal_path": journal_path_for(run_dir),
            "minted": 0, "verified": 0, "refused": True,
            "reasons": [str(exc)], "report": None}
    journal_path = journal_path_for(run_dir)
    signed_blocker = None
    if signed_finals is None:
        signed_finals, loaded_acquired, signed_blocker = \
            load_signed_final_inputs(
                run_dir, board_date=board_date,
                generation_id=generation_id)
        if acquired_event_ids is None:
            acquired_event_ids = loaded_acquired
    problems = _population_problems(goat_entries, native_entries)
    if native_blocker:
        problems.append(native_blocker + "; check refused, "
                        "nothing booked")
    if signed_blocker:
        problems.append(signed_blocker)
    elif type(signed_finals) not in (list, tuple) \
            or not signed_finals \
            or not any(_is_signed_final(row)
                       for row in signed_finals):
        # An explicitly supplied empty or final-free list must
        # refuse by name; the guard never passes vacuously.
        problems.append(
            "supplied signed_finals is empty or carries no "
            "Arbiter signed final; check refused, nothing "
            "booked")
    if acquired_event_ids is not None and (
            type(acquired_event_ids) not in (list, tuple)
            or not acquired_event_ids or any(
                type(row) is not str or not row.strip()
                for row in acquired_event_ids)):
        problems.append(
            "supplied acquired fixture universe is empty or "
            "malformed; check refused, nothing booked")
    if problems:
        return {
            "mode": "check",
            "board_date": board_date,
            "generation_id": generation_id,
            "goat_entries": len(goat_entries),
            "native_entries": len(native_entries),
            "native_blocker": native_blocker,
            "signed_finals": len(signed_finals or []),
            "journal_path": journal_path,
            "minted": 0,
            "verified": 0,
            "refused": True,
            "reasons": problems,
            "report": None,
        }
    result = caller.book_board(
        run_dir, board_date=board_date,
        generation_id=generation_id,
        native_entries=native_entries,
        goat_entries=goat_entries,
        journal_path=journal_path,
        mint=None, reload=None,
        acquired_event_ids=acquired_event_ids,
        signed_finals=signed_finals)
    return {
        "mode": "check",
        "board_date": board_date,
        "generation_id": generation_id,
        "goat_entries": len(goat_entries),
        "native_entries": len(native_entries),
        "native_blocker": native_blocker,
        "signed_finals": len(signed_finals or []),
        "journal_path": journal_path,
        "minted": result.get("minted", 0),
        "verified": result.get("verified", 0),
        "refused": bool(result.get("refused")),
        "reasons": list(result.get("reasons") or []),
        "report": result.get("report"),
    }


def main(argv=None):
    """Check command line; --book books through the one caller."""
    parser = argparse.ArgumentParser(
        description="Booking production caller. Check mode "
                    "mints nothing; --book mints share codes "
                    "only, never stakes money.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--board-date", required=True)
    parser.add_argument("--generation-id", required=True)
    parser.add_argument("--book", action="store_true",
                        help="bind and mint share codes through "
                             "the one production caller")
    args = parser.parse_args(argv)
    if args.book:
        import book_slips_api as booker
        listing, listing_error = booker.fetch_listing_or_error(
            booker.fetch_listing, dry_run=False)
        if listing is None:
            print("listing fetch failed: %s; nothing booked"
                  % listing_error)
            return 2
        event_cache = {}
        result = run_production_booking(
            args.run_dir, board_date=args.board_date,
            generation_id=args.generation_id,
            event_cache=event_cache, listing=listing,
            reprice_ctx=booker._build_reprice_ctx(
                args.run_dir, args.board_date),
            fetcher=booker.EventFetcher(event_cache),
            live=True)
        print(json.dumps(
            {key: result.get(key) for key in (
                "mode", "refused", "reasons", "minted",
                "verified", "counts", "native_blocker")},
            indent=2, sort_keys=True))
        return 2 if result["refused"] else 0
    try:
        plan = check_production_booking(
            args.run_dir, board_date=args.board_date,
            generation_id=args.generation_id)
    except ArtefactRefused as exc:
        print(str(exc))
        return 2
    print(json.dumps(
        {key: plan[key] for key in (
            "mode", "board_date", "generation_id", "goat_entries",
            "native_entries", "native_blocker", "signed_finals",
            "minted",
            "verified", "refused", "reasons")},
        indent=2, sort_keys=True))
    return 2 if (plan["refused"] or plan["native_blocker"]
                 or plan["minted"] != 0) else 0


if __name__ == "__main__":
    sys.exit(main())


def make_bind_adapter(event_cache, listing, reprice_ctx=None,
                      fetcher=None, bind_leg=None):
    """Bind adapter over existing book_slips_api.bind_leg.

    Same event cache, listing, reprice context and fetcher the
    old loop used. Identity stays market name, specifier and
    outcome inside bind_leg; no second bind path is invented.
    """
    if bind_leg is None:
        import book_slips_api as _booker
        bind_leg = _booker.bind_leg
    if not callable(bind_leg):
        raise ValueError("bind_leg seam is not callable")

    def bind(leg):
        return bind_leg(leg, event_cache, listing,
                        reprice_ctx=reprice_ctx, fetcher=fetcher)
    return bind


def delivery_gate(rows):
    """Reasons delivery must wait, from booking rows.

    Delivery only after reload-verified codes and links: every
    booked or alias row must carry code, link and reload proof,
    and at least one such row must exist. Codeless named
    exceptions (retryable failures) do
    not block, but reload failure and ambiguous journal holds do.
    """
    reasons = []
    verified = 0
    for row in rows or []:
        decision = row.get("decision")
        name = row.get("name") or row.get("category") or "row"
        if decision in ("booked", "alias"):
            if not row.get("reload_verified") or not row.get("code") \
                    or not (row.get("loadUrl")
                            or row.get("sportybet_link")):
                reasons.append(
                    "%s is %s without reload-verified code and "
                    "link; delivery refused" % (name, decision))
            else:
                verified += 1
        elif decision in ("reload_failed", "blocked_ambiguous",
                          "awaiting_a7", "held"):
            reasons.append(
                "%s is %s; delivery refused until resolved by "
                "name" % (name, decision))
        elif decision not in ("empty", "failed_retryable",
                              "bind_refused", "mint_failed"):
            # Lawful empty is a named codeless exception: thin
            # ships short and never blocks delivery of the
            # verified rows. Print-only and benchmark decisions
            # no longer exist; Peter wired both rows to book on
            # 1 Jan 2027, so either word now refuses as unknown.
            reasons.append(
                "%s carries unknown decision %r; delivery "
                "refused" % (name, decision))
    if not verified and not reasons:
        reasons.append(
            "no reload-verified booked row; delivery refused")
    return reasons


def _receipt_key(row):
    """Stable delivery key for a receipt or ledger entry.

    Explicit key wins; otherwise channel, kind and correction
    identify the one send slot send_board_once records.
    """
    if type(row) is not dict:
        return None
    key = row.get("key") or row.get("ledger_key")
    if key:
        return key
    if row.get("channel") and row.get("kind"):
        return "%s:%s:%s" % (row["channel"], row["kind"],
                             row.get("correction_id"))
    return None


def reconcile_receipts(receipts, ledger_entries):
    """Actual sent receipts reconciled against ledger entries.

    Every sent receipt must match a ledger entry by key with the
    same message id; every ledger sent entry must have a receipt.
    Returns named mismatches; empty means reconciled. Receipts
    come from the send_board_once return, never caller-supplied
    claims; the ledger is the resend authority.
    """
    problems = []
    ledger = {}
    for entry in ledger_entries or []:
        key = _receipt_key(entry)
        if key:
            if key in ledger:
                problems.append(
                    "duplicate delivery ledger key %s; "
                    "reconciliation refused" % key)
                continue
            ledger[key] = entry
    seen = set()
    for receipt in receipts or []:
        if type(receipt) is not dict or receipt.get("status") != "sent":
            continue
        key = _receipt_key(receipt)
        if not key or key not in ledger:
            problems.append(
                "sent receipt %s has no delivery ledger entry"
                % (key or "without key"))
            continue
        seen.add(key)
        entry = ledger[key]
        if entry.get("message_id") in (None, "") \
                or receipt.get("message_id") in (None, ""):
            problems.append(
                "receipt %s or its ledger entry carries no "
                "message id; not reconciled" % key)
        elif str(entry.get("message_id")) != str(
                receipt.get("message_id")):
            problems.append(
                "receipt %s message id disagrees with ledger" % key)
    for key, entry in ledger.items():
        if entry.get("status") in ("sent", "delivered") \
                and key not in seen:
            problems.append(
                "ledger entry %s sent with no receipt" % key)
    return problems


def _load_ledger_entries(run_dir, actual):
    """Ledger entries for this send slot, loaded after send.

    The recorded delivery_receipts document in the run folder
    is the resend authority. Entries for other slots (a prior
    withheld receipt, another channel) were reconciled by
    their own delivery and are not this send's ledger; only
    entries carrying the actual receipt key reconcile here,
    duplicates included so they refuse by name. A missing or
    unreadable record yields no entries and a named problem,
    so reconciliation fails closed instead of passing on a
    caller-supplied claim.
    """
    try:
        doc = delivery_receipts.load_delivery_receipts(run_dir)
    except delivery_receipts.ReceiptError as exc:
        return [], ["delivery ledger unreadable after send: %s; "
                    "delivery failed, never resend without "
                    "checking" % exc]
    if not isinstance(doc, dict):
        return [], ["no delivery ledger recorded in run folder "
                    "after send; delivery failed, never resend "
                    "without checking"]
    entries = doc.get("receipts")
    entries = entries if isinstance(entries, list) else []
    key = _receipt_key(actual) if type(actual) is dict else None
    if key:
        entries = [entry for entry in entries
                   if _receipt_key(entry) == key]
    return entries, []


def run_production_booking(run_dir, *, board_date, generation_id,
                           bind=None, event_cache=None, listing=None,
                           reprice_ctx=None, fetcher=None,
                           create_code=None, share_read=None,
                           live=False, delivery=None,
                           goat_entries=None, native_entries=None,
                           journal_path=None,
                           journal_lock_held=False,
                           signed_final_exceptions=None,
                           freeze_inputs=None):
    """One caller replacing the --book loop and native daily.

    GOAT and Oracle native entries book through book_board with
    one shared journal, so identical leg sets alias one code and
    mint once. Mint and reload are the existing booker seams.
    Real create_code/share_read defaults require live=True,
    stated explicitly by the production slot; tests inject fakes
    and mint nothing real. Delivery, when supplied as
    send_board_once kwargs, runs only after delivery_gate passes
    on reload-verified codes and links.
    """
    if bind is None:
        if event_cache is None or listing is None:
            return {"mode": "book", "refused": True, "minted": 0,
                    "verified": 0, "rows": [],
                    "reasons": ["no bind adapter and no event "
                                "cache/listing supplied; nothing "
                                "booked"]}
        bind = make_bind_adapter(event_cache, listing,
                                 reprice_ctx=reprice_ctx,
                                 fetcher=fetcher)
    if not live and (create_code is None or share_read is None):
        return {"mode": "book", "refused": True, "minted": 0,
                "verified": 0, "rows": [],
                "reasons": ["live seams not authorised and fake "
                            "create_code/share_read not both "
                            "supplied; nothing booked"]}
    # Caller-supplied entries are the book_slips_api.py final
    # composition (bound, backfilled, gated); absent overrides
    # load the run-folder artefacts exactly as check mode does.
    native_blocker = None
    try:
        if goat_entries is None:
            goat_entries = load_goat_entries(run_dir)
        if native_entries is None:
            native_entries, native_blocker = \
                load_native_entries(run_dir, generation_id)
    except ArtefactRefused as exc:
        return {"mode": "book", "refused": True, "minted": 0,
                "verified": 0, "rows": [], "reasons": [str(exc)],
                "native_blocker": None}
    signed_finals, acquired, signed_blocker = \
        load_signed_final_inputs(run_dir, board_date=board_date,
                                 generation_id=generation_id)
    problems = _population_problems(goat_entries, native_entries)
    if native_blocker:
        problems.append(native_blocker + "; booking refused, "
                        "nothing booked")
    if signed_blocker:
        problems.append(signed_blocker)
    if problems:
        return {"mode": "book", "refused": True, "minted": 0,
                "verified": 0, "rows": [], "reasons": problems,
                "native_blocker": native_blocker}
    journal_path = journal_path or journal_path_for(run_dir)
    mint = caller.make_booker_mint(bind, create_code)
    reload_seam = caller.make_booker_reload(share_read)
    result = caller.book_board(
        run_dir, board_date=board_date,
        generation_id=generation_id,
        native_entries=native_entries, goat_entries=goat_entries,
        journal_path=journal_path, mint=mint, reload=reload_seam,
        acquired_event_ids=acquired, signed_finals=signed_finals,
        journal_lock_held=journal_lock_held,
        signed_final_exceptions=signed_final_exceptions)
    out = {"mode": "book", "refused": bool(result.get("refused")),
           "reasons": list(result.get("reasons") or []),
           "minted": result.get("minted", 0),
           "verified": result.get("verified", 0),
           "rows": result.get("rows") or [],
           "counts": result.get("counts") or {},
           "journal_path": journal_path,
           "journal_digest": result.get("journal_digest"),
           "native_blocker": native_blocker,
           "delivery": None, "receipt_problems": []}
    if delivery is not None and not out["refused"]:
        gate = delivery_gate(out["rows"])
        sent = None
        if not gate:
            # Board owner sequence, packet order: produce the
            # 63-row codes emit from the slips emit and booked
            # rows, prove codes plus final report plus checklist,
            # freeze the receipt once with the payload owner
            # claim, then send once. Caller-supplied receipts and
            # ledger entries are claims, never proof, and drop.
            # No sequence proof, no freeze, no send.
            payload = dict(delivery)
            payload.pop("receipts", None)
            payload.pop("ledger_entries", None)
            try:
                slips_doc = _load_json(run_dir, SLIPS_NAME)
                emit_doc = slips_doc.get("emit63") \
                    if isinstance(slips_doc, dict) else None
                if not isinstance(emit_doc, dict):
                    raise board_emit_delivery.EmitRefused(
                        "slips emit63 absent; delivery refused")
                # Adopted and native row identity equals the
                # source key. Featured entries must carry an
                # explicit featured12 row_id when that booking
                # route lands; a bare shared key never guesses.
                entry_row_id = {}
                for entry in list(goat_entries or []) + \
                        list(native_entries or []):
                    if isinstance(entry, dict) \
                            and entry.get("category"):
                        entry_row_id.setdefault(
                            entry["category"],
                            entry.get("row_id")
                            or entry["category"])
                booked_rows = []
                for row in out["rows"]:
                    booked = dict(row)
                    if not booked.get("row_id") and \
                            booked.get("category") in entry_row_id:
                        booked["row_id"] = entry_row_id[
                            booked["category"]]
                    booked_rows.append(booked)
                board_emit_delivery.sequence_proof(
                    run_dir, board_date=board_date,
                    generation_id=generation_id,
                    require_codes=False)
                board_emit_delivery.produce_codes(
                    run_dir, board_date=board_date,
                    generation_id=generation_id,
                    emit_doc=emit_doc, booked_rows=booked_rows)
                sent = board_emit_delivery.deliver_board(
                    run_dir, board_date=board_date,
                    generation_id=generation_id, payload=payload,
                    booked_rows=booked_rows)
            except (board_emit_delivery.EmitRefused,
                    ArtefactRefused) as exc:
                gate = gate + [str(exc)]
        if gate:
            out["reasons"].extend(gate)
            out["delivery"] = {"refused": True, "reasons": gate}
            return out
        out["delivery"] = sent
        actual = sent.get("receipt") if type(sent) is dict \
            else None
        ledger_entries, ledger_problems = _load_ledger_entries(
            run_dir, actual)
        if type(actual) is dict and actual.get("status") == "sent":
            receipts = [actual]
            problems = ledger_problems + reconcile_receipts(
                receipts, ledger_entries)
        else:
            receipts = []
            problems = [
                "send_board_once returned no actual sent "
                "receipt; delivery failed, never resend "
                "without checking"]
            problems.extend(ledger_problems)
            problems.extend(reconcile_receipts(
                receipts, ledger_entries))
        out["receipts"] = receipts
        out["receipt_problems"] = problems
        if problems:
            out["reasons"].extend(problems)
            out["delivery"] = {
                "refused": True, "failed": True,
                "sent": sent,
                "reasons": problems}
    return out
