"""Production caller glue for Oracle native booking.

Lane 4788 successor, 29 Dec 2026. Slice B landed the pure
resolver in oracle_native_booking. This module is the thin
production caller around that resolver. It does four things and
nothing else:

- Guard mapped Arbiter confidence rows under decision A7: they
  never reach the booker, never carry a code and never alias a
  native row.
- Acquire the shared journal lock, load the journal strictly
  (a corrupt journal raises before any mint), and hand each
  ready native row's exact bound legs to an injected mint seam.
- Journal the minted code atomically before any reload, hold an
  ambiguous mint under its named record, and never re-mint a
  journaled code.
- Normalise a raw share-read response into reload legs, prove
  the reload identity through the landed resolver, keep odds
  drift as recorded evidence without dropping the market, and
  print a code and link only on a verified reload proof.

The mint seam receives the existing booker's leg shape (eventId,
home, away, market, specifier, outcome, odds, market_id, plus
kickoff and family when present) and is built for production by
make_booker_mint(bind) around book_slips_api.create_code, with
make_booker_reload() around book_slips_api._share_read. Every
test injects fakes; this module never books or mints by itself.
"""
import hashlib
import math
import os
from datetime import datetime, timezone

import booking_journal
import booking_links
import oracle_native_booking as native_booking
from oracle_native_slips import DISPLAY

MAPPED_PROVENANCE_PREFIX = "arbiter_final_confidence_mapped"
A7_REASON = (
    "mapped Arbiter confidence is not a native chosen population; "
    "decision A7 waits for Peter, prints no code and no link")


def _now_utc():
    return datetime.now(timezone.utc).isoformat()


def _safe_error(value, fallback):
    if value is None:
        return fallback
    try:
        text = str(value)
    except Exception:
        return fallback
    return native_booking._safe_reason(text, fallback)


def is_mapped_entry(entry):
    """True when the row or any of its legs came from mapped
    Arbiter finals rather than a native chosen population."""
    if type(entry) is not dict:
        return False
    provenance = entry.get("chance_provenance")
    if type(provenance) is str and \
            provenance.startswith(MAPPED_PROVENANCE_PREFIX):
        return True
    legs = entry.get("legs")
    if type(legs) in (list, tuple):
        for leg in legs:
            if type(leg) is not dict:
                continue
            provenance = leg.get("chance_provenance")
            if type(provenance) is str and \
                    provenance.startswith(MAPPED_PROVENANCE_PREFIX):
                return True
    return False


def to_booking_leg(leg):
    """Exact bound leg for the existing booker seam.

    Uses the resolver's own journal identity reader, so the leg
    handed to the booker carries the same eventId, market,
    specifier, outcome and odds the journal hash binds. Analysis
    stamps (provenance, story chance, confidence) are dropped.
    """
    checked = native_booking.journal_leg(leg)
    mid = leg.get("market_id")
    if mid is None or mid == "":
        mid = leg.get("mid")
    booking_leg = {
        "eventId": checked["eventId"],
        "fixture": (leg.get("fixture")
                    if type(leg.get("fixture")) is str else ""),
        "home": checked["home"],
        "away": checked["away"],
        "market": checked["market"],
        "specifier": checked["specifier"],
        "outcome": checked["outcome"],
        "odds": checked["odds"],
        "market_id": (str(mid) if type(mid) in (str, int) else ""),
    }
    kickoff = leg.get("kickoff_wat")
    if kickoff is None:
        kickoff = leg.get("ko")
    if kickoff is not None and type(kickoff) in (str, int, float):
        booking_leg["kickoff_wat"] = kickoff
    family = leg.get("market_family")
    if family is None:
        family = leg.get("family")
    if family is not None and type(family) is str:
        booking_leg["market_family"] = family
    league = leg.get("league")
    if league is not None and type(league) is str:
        booking_leg["league"] = league
    return booking_leg


def _first_field(record, keys):
    for key in keys:
        value = record.get(key)
        if value is not None:
            return value
    return None


def _finite_odds(value):
    if value is None or type(value) is bool:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def normalise_reload_legs(payload):
    """(legs, error) normalised from a reload payload.

    Accepts the raw share-read response (bizCode 10000, data.ticket
    selections and data.outcomes) or a record carrying "legs".
    Each normalised leg carries eventId, market, specifier, outcome
    and odds in the shape the landed reload check reads. An
    unresolved selection stays in the list with None fields so the
    reload proof refuses it by name; nothing is silently dropped.
    """
    if type(payload) is not dict:
        return [], "reload payload is not a record"
    if "bizCode" in payload:
        biz = payload.get("bizCode")
        if type(biz) is bool or biz != 10000:
            return [], ("share_read_failed (bizCode=%s)"
                        % booking_journal.safe_biz_code(payload))
    data = payload.get("data")
    if type(data) is dict and type(data.get("ticket")) is dict:
        raw = data["ticket"].get("selections")
        raw = raw if type(raw) is list else []
        outcomes_by_eid = {}
        outcomes = data.get("outcomes")
        for outcome in outcomes if type(outcomes) is list else []:
            if type(outcome) is dict and outcome.get("eventId"):
                outcomes_by_eid[str(outcome["eventId"])] = outcome
        legs = []
        for sel in raw:
            if type(sel) is not dict:
                continue
            sel_spec = sel.get("specifier")
            row = {
                "eventId": str(sel.get("eventId") or ""),
                "market": None,
                "outcome": None,
                "odds": None,
                "specifier": sel_spec,
            }
            event = outcomes_by_eid.get(row["eventId"])
            if type(event) is dict:
                for market in event.get("markets") or []:
                    if type(market) is not dict:
                        continue
                    mid = sel.get("marketId", sel.get("market_id"))
                    if str(market.get("id")) != str(mid):
                        continue
                    spec = market.get("specifier")
                    if spec is not None and sel_spec is not None \
                            and str(spec) != str(sel_spec):
                        continue
                    oid = sel.get("outcomeId", sel.get("outcome_id"))
                    for outcome in market.get("outcomes") or []:
                        if type(outcome) is not dict:
                            continue
                        if str(outcome.get("id")) == str(oid):
                            row["market"] = (
                                market.get("name")
                                or market.get("desc")
                                or market.get("marketName"))
                            row["outcome"] = outcome.get("desc")
                            row["specifier"] = (
                                sel_spec if sel_spec is not None
                                else spec)
                            row["odds"] = _finite_odds(
                                outcome.get("odds"))
                            break
                    if row["market"] is not None:
                        break
            legs.append(row)
        return legs, None
    raw = payload.get("legs")
    if type(raw) is not list:
        return [], "reload payload carries no legs"
    legs = []
    for sel in raw:
        if type(sel) is not dict:
            continue
        market = _first_field(sel, (
            "_market_name", "bound_market", "market", "marketName",
            "market_name"))
        outcome = _first_field(sel, (
            "_outcome_desc", "bound_outcome", "outcome",
            "outcomeDesc", "outcome_desc"))
        specifier = sel.get("specifier")
        if specifier is None:
            specifier = sel.get("bound_specifier", "")
        odds = None
        for key in ("_odds", "odds", "bound_odds"):
            odds = _finite_odds(sel.get(key))
            if odds is not None:
                break
        legs.append({
            "eventId": str(sel.get("eventId") or ""),
            "market": market,
            "outcome": outcome,
            "specifier": "" if specifier is None else str(specifier),
            "odds": odds,
        })
    return legs, None


def make_booker_mint(bind, create_code=None):
    """Build the production mint seam around the existing booker.

    bind(leg) returns a selection record (or a tuple whose first
    item is one). A refused leg raises by name before create_code
    runs, so a partial slip is never minted and a leg is never
    silently dropped. create_code defaults to the existing
    book_slips_api.create_code at call time.
    """
    def mint(bound_legs, category):
        creator = create_code
        if creator is None:
            import book_slips_api as _booker
            creator = _booker.create_code
        selections = []
        for bound in bound_legs:
            result = bind(bound)
            if type(result) is tuple:
                selection = result[0] if result else None
                reason = result[1] if len(result) > 1 else None
            else:
                selection, reason = result, None
            if type(selection) is not dict or not selection:
                raise ValueError(
                    "booker bind refused a native leg for %s: %s; "
                    "no code minted" % (category, reason or
                                        "no selection"))
            selections.append(selection)
        code_info, resp = creator(selections)
        if type(code_info) is not dict or not code_info.get("code"):
            return {"code": None, "loadUrl": None}
        return {"code": code_info.get("code"),
                "loadUrl": code_info.get("loadUrl")}
    return mint


def make_booker_reload(share_read=None):
    """Build the production reload seam around the existing
    read-only share-read call."""
    def reload(code):
        reader = share_read
        if reader is None:
            import book_slips_api as _booker
            reader = _booker._share_read
        return reader(code)
    return reload


def journal_digest(journal_path):
    """SHA-256 of the journal bytes, or None when absent."""
    if not os.path.exists(journal_path):
        return None
    with open(journal_path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _ambiguous_record(entry, kind, message, now):
    legs = entry.get("legs")
    count = len(legs) if type(legs) in (list, tuple) else 0
    return {
        "status": "ambiguous",
        "code": None,
        "loadUrl": None,
        "booked": 0,
        "totalOdds": None,
        "requested": count,
        "requested_legs": count,
        "category": kind,
        "display_name": DISPLAY.get(kind, kind),
        "error": message,
        "note": "mint outcome unknown; never retried without "
                "Peter's decision",
        "verified": False,
        "superseded": [],
        "booked_at_utc": now,
    }


def _failed_record(entry, kind, message, now):
    legs = entry.get("legs")
    count = len(legs) if type(legs) in (list, tuple) else 0
    return {
        "status": "failed",
        "code": None,
        "loadUrl": None,
        "booked": 0,
        "totalOdds": None,
        "requested": count,
        "requested_legs": count,
        "category": kind,
        "display_name": DISPLAY.get(kind, kind),
        "error": message,
        "verified": False,
        "superseded": [],
        "booked_at_utc": now,
    }


def _mapped_row(entry):
    kind = entry.get("category") if type(entry) is dict else None
    known = kind if type(kind) is str and kind in DISPLAY else None
    legs = entry.get("legs") if type(entry) is dict else None
    count = len(legs) if type(legs) in (list, tuple) else 0
    return {
        "category": known,
        "name": DISPLAY.get(known),
        "state": "held",
        "decision": "awaiting_a7",
        "bookable": False,
        "reason": A7_REASON,
        "code": None,
        "sportybet_link": None,
        "loadUrl": None,
        "bookmaker": None,
        "legs": count,
        "leg_identities": [],
        "reload_verified": False,
        "reload_drift": [],
        "alias_of": None,
    }


def _output_row(entry, resolved_row, journal, reload_errors,
                mint_outcomes=None):
    row = dict(resolved_row)
    state = row.get("state")
    row["loadUrl"] = row.get("sportybet_link")
    row["bookable"] = False
    decision = state
    if state == "booked_verified":
        decision = "booked"
    elif state == "booked_unverified":
        code = row.get("code")
        why = reload_errors.get(code) or row.get("reason")
        decision = "reload_failed"
        row.update(
            code=None, sportybet_link=None, loadUrl=None,
            bookmaker=None, reload_verified=False,
            reason="minted code journaled but reload identity proof "
                   "failed: %s; no code or link printed" % why)
    elif state == "alias":
        if not row.get("reload_verified"):
            row.update(
                code=None, sportybet_link=None, loadUrl=None,
                bookmaker=None, reload_verified=False,
                reason="identical leg set to %s; canonical code not "
                       "reload verified, no code or link printed"
                       % row.get("alias_of"))
    elif state == "ready_to_book":
        row["bookable"] = True
    elif state == "print_only":
        if row.get("category") == "TOP39_PRICE_ONLY":
            decision = "benchmark"
    elif state == "held":
        kind = row.get("category")
        slips = journal.get("slips") if type(journal) is dict else None
        record = (slips.get(kind)
                  if type(kind) is str and type(slips) is dict
                  else None)
        if type(kind) is str and mint_outcomes \
                and kind in mint_outcomes:
            decision = mint_outcomes[kind]
            if type(record) is dict and record.get("error"):
                row["reason"] = record["error"]
        elif type(record) is dict and not record.get("code") \
                and record.get("status") in (
                    "ambiguous", "intent", "pending"):
            decision = "blocked_ambiguous"
            row["reason"] = (
                "journal holds an ambiguous entry for this category; "
                "never retried without Peter's decision")
    row["decision"] = decision
    return row


def book_native_entries(entries, journal_path, mint, reload=None,
                        generation_id=None, clock=None):
    """Book every eligible Oracle native entry exact, once.

    mint(bound_legs, category) returns {"code", "loadUrl"} or
    None (or raises when the mint outcome is ambiguous).
    reload(code) returns a raw share-read response or a record
    carrying "legs". The journal is locked and read strictly
    before any mint. Returns rows in entry order plus named
    counts, minted and verified totals.
    """
    if type(entries) not in (list, tuple):
        entries = [entries] if entries is not None else []
    now = clock or _now_utc
    mapped_flags = [
        type(entry) is dict and is_mapped_entry(entry)
        for entry in entries]
    normal_indices = []
    normal_entries = []
    for index, entry in enumerate(entries):
        if mapped_flags[index]:
            continue
        normal_indices.append(index)
        normal_entries.append(entry)
    max_entries = native_booking.MAX_NATIVE_ENTRIES
    minted = 0
    mint_outcomes = {}
    lock_fh = booking_journal.acquire_journal_lock(journal_path)
    try:
        if os.path.exists(journal_path):
            journal = booking_journal.load_journal_file(journal_path)
            if type(journal) is not dict \
                    or type(journal.get("slips")) is not dict:
                raise ValueError("booking journal corrupt")
        else:
            journal = {"slips": {}}
        slips = journal.setdefault("slips", {})
        initial = native_booking.resolve_native_booking(
            normal_entries, journal, reload_legs=None,
            generation_id=generation_id)
        for index in range(min(len(normal_entries), max_entries)):
            entry = normal_entries[index]
            if index >= len(initial):
                break
            row = initial[index]
            if row.get("state") != "ready_to_book":
                continue
            kind = entry.get("category")
            try:
                code_info = mint(
                    [to_booking_leg(leg) for leg in entry.get("legs") or []],
                    kind)
            except Exception as exc:  # noqa: BLE001
                message = _safe_error(
                    exc, "mint raised; outcome unknown")
                record = _ambiguous_record(
                    entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                booking_journal.atomic_write_json(journal_path, journal)
                mint_outcomes[kind] = "mint_ambiguous"
                continue
            code = (code_info.get("code")
                    if type(code_info) is dict else None)
            if type(code) is not str or not code:
                message = _safe_error(
                    (code_info.get("error")
                     if type(code_info) is dict else None),
                    "mint returned no code")
                record = _failed_record(entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                booking_journal.atomic_write_json(journal_path, journal)
                mint_outcomes[kind] = "mint_failed"
                continue
            try:
                record = native_booking.journal_record_for(
                    entry, code, reload_verified=False)
                load_url = booking_links.load_url(
                    code, code_info.get("loadUrl"))
                record["loadUrl"] = load_url
                record["error"] = "reload verification pending"
            except (ValueError, TypeError) as exc:
                message = _safe_error(
                    "minted code refused (%s); a code may exist "
                    "server-side, never retried" % exc,
                    "minted code refused; a code may exist "
                    "server-side, never retried")
                record = _ambiguous_record(
                    entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                booking_journal.atomic_write_json(journal_path, journal)
                mint_outcomes[kind] = "mint_ambiguous"
                continue
            booking_journal.validate_journal_entry(kind, record)
            slips[kind] = record
            booking_journal.atomic_write_json(journal_path, journal)
            minted += 1
        # Reload proof for every journaled code this run claims.
        codes = []
        seen_codes = set()
        for entry in normal_entries[:max_entries]:
            if type(entry) is not dict:
                continue
            kind = entry.get("category")
            record = slips.get(kind) if type(kind) is str else None
            if type(record) is not dict:
                continue
            code = record.get("code")
            if type(code) is str and code and code not in seen_codes:
                seen_codes.add(code)
                codes.append(code)
        reload_legs = {}
        reload_errors = {}
        for code in codes:
            if reload is None:
                reload_errors[code] = "reload verification not run"
                continue
            try:
                payload = reload(code)
            except Exception as exc:  # noqa: BLE001
                payload = {"error": str(exc)}
            legs, error = normalise_reload_legs(payload)
            if error is None and type(payload) is dict \
                    and payload.get("error") and not legs:
                error = _safe_error(
                    payload.get("error"),
                    "reload call failed")
            if error is not None:
                reload_errors[code] = error
            else:
                reload_legs[code] = legs
        final = native_booking.resolve_native_booking(
            normal_entries, journal, reload_legs=reload_legs,
            generation_id=generation_id)
        # Record the reload proof on each journaled code.
        changed = False
        for index in range(min(len(normal_entries), max_entries)):
            entry = normal_entries[index]
            if type(entry) is not dict or index >= len(final):
                continue
            kind = entry.get("category")
            record = slips.get(kind) if type(kind) is str else None
            row = final[index]
            if type(record) is not dict:
                continue
            code = record.get("code")
            if type(code) is not str or not code:
                continue
            if row.get("state") not in (
                    "booked_verified", "booked_unverified"):
                continue
            verified = row.get("state") == "booked_verified"
            why = row.get("reason")
            if not verified and code in reload_errors:
                why = reload_errors[code]
            error = None if verified else why
            detail = {
                "ok": verified,
                "mismatch": None if verified else why,
                "reload_legs": len(reload_legs.get(code, [])),
                "drift": list(row.get("reload_drift") or []),
            }
            if record.get("verified") != verified \
                    or record.get("error") != error \
                    or record.get("reload") != detail:
                record["verified"] = verified
                record["error"] = error
                record["reload"] = detail
                changed = True
        if changed:
            booking_journal.atomic_write_json(journal_path, journal)
    finally:
        lock_fh.close()
    rows = [None] * len(entries)
    for index in range(min(len(normal_entries), max_entries)):
        original = normal_indices[index]
        rows[original] = _output_row(
            normal_entries[index], final[index], journal,
            reload_errors, mint_outcomes)
    for index, flag in enumerate(mapped_flags):
        if flag:
            rows[index] = _mapped_row(entries[index])
    excess = len(normal_entries) - max_entries
    if excess > 0 and len(final) > max_entries:
        rows.append(_output_row(
            {}, final[max_entries], journal, reload_errors,
            mint_outcomes))
    counts = {}
    for row in rows:
        counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    return {
        "generation_id": generation_id,
        "journal_path": journal_path,
        "rows": rows,
        "counts": counts,
        "minted": minted,
        "verified": counts.get("booked", 0),
    }
