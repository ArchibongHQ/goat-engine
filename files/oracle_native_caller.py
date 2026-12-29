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
import json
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


class BindRefused(ValueError):
    """A leg refused binding before any mint request ran.

    This is retryable by name: no code was created, no partial
    slip was minted, and a later run may bind the same exact
    leg set again. It is never an ambiguous mint.
    """


def _now_utc():
    return datetime.now(timezone.utc).isoformat()


# Allowlisted internal bind codes, lane 6031. Bind refusal text
# is untrusted: it can carry a code, a credential or an address
# from a downstream error. Only these exact internal codes may
# survive into output or journal; everything else becomes the
# generic bind_refused label. Prefix forms such as
# fetch_failed:<detail> keep only the allowlisted prefix.
SAFE_BIND_CODES = frozenset({
    "BOOK_AS_NOT_OFFERED", "ambiguous", "already_started",
    "fetch_failed", "gg_no_banned", "kickoff_too_close",
    "no_event_id", "repriced_below_fair_close",
    "repriced_lineup_adverse", "suspended",
})
GENERIC_BIND_REASON = "bind_refused"


def _safe_bind_code(value):
    """Allowlisted internal bind code from untrusted text.

    Exact code, allowlisted prefix before a colon, or an
    allowlisted code standing alone as a token in a longer
    internal message. Anything else is the generic label, so
    no raw refusal text ever reaches output or journal.
    """
    if type(value) is not str:
        return GENERIC_BIND_REASON
    text = value.strip()
    if text in SAFE_BIND_CODES:
        return text
    prefix = text.split(":", 1)[0].strip()
    if prefix in SAFE_BIND_CODES:
        return prefix
    for token in text.replace(";", " ").replace(",", " ").split():
        if token in SAFE_BIND_CODES:
            return token
    return GENERIC_BIND_REASON


def _safe_category_label(category):
    """Native category label, or a generic label when unknown."""
    return category if category in DISPLAY else "native category"


def _generation_label(value):
    """Bounded safe generation label: presence plus short hash.

    The raw stamp never prints, however long or hostile it is.
    """
    if value is None or (type(value) is str and not value.strip()):
        return "absent"
    raw = value if type(value) is str else type(value).__name__
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return "present sha256:%s" % digest


def _safe_error(value, fallback):
    """Generic safe reason for mint and reload error paths.

    Lane 6038: mint, create_code and reload error text is
    untrusted, the same as bind refusal text. A lowercase
    credential, address or code passes character filtering, so
    filtering is not a safe reason. The raw value is dropped
    whole and only the generic reason for the path survives
    into output or journal. The decision name on the row,
    mint_ambiguous, mint_failed or reload_failed, is the
    internal code a reader needs.
    """
    return fallback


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
    silently dropped. A bind that raises is converted to the
    same named refusal with a generic safe reason, because no
    mint request ran and the leg set stays retryable. Raw bind
    text never prints: only allowlisted internal codes survive
    a tuple refusal. create_code
    exceptions are not converted: a code may exist, so they
    stay ambiguous. create_code defaults to the existing
    book_slips_api.create_code at call time.
    """
    def mint(bound_legs, category):
        creator = create_code
        if creator is None:
            import book_slips_api as _booker
            creator = _booker.create_code
        selections = []
        for bound in bound_legs:
            try:
                result = bind(bound)
            except BindRefused:
                raise
            except Exception:  # noqa: BLE001
                # Only the bind call is wrapped. Binding runs
                # before any mint request, so a raised bind
                # created no code and stays retryable by name.
                # The raw exception text is dropped whole: it
                # can carry a code, credential or address.
                # create_code below is never wrapped: its
                # exceptions stay ambiguous in the caller.
                raise BindRefused(
                    "booker bind raised for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(category),
                        GENERIC_BIND_REASON)) from None
            if type(result) is tuple:
                selection = result[0] if result else None
                reason = result[1] if len(result) > 1 else None
            else:
                selection, reason = result, None
            if type(selection) is not dict or not selection:
                raise BindRefused(
                    "booker bind refused a native leg for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(category),
                        _safe_bind_code(reason)))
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


def _record_hashes(entry, kind):
    legs = entry.get("legs") if type(entry) is dict else None
    if type(legs) not in (list, tuple) or not legs:
        return {}
    try:
        checked = [native_booking.journal_leg(leg) for leg in legs]
        return {
            "leg_identity_hash": booking_journal.leg_identity_hash(
                checked, kind),
            "leg_set_hash": booking_journal.leg_set_hash(
                checked, kind),
        }
    except Exception:
        return {}


def _ambiguous_record(entry, kind, message, now):
    legs = entry.get("legs")
    count = len(legs) if type(legs) in (list, tuple) else 0
    return {
        **_record_hashes(entry, kind),
        "retryable": False,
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


def _intent_record(entry, kind, now):
    legs = entry.get("legs")
    count = len(legs) if type(legs) in (list, tuple) else 0
    return {
        **_record_hashes(entry, kind),
        "retryable": False,
        "status": "intent",
        "code": None,
        "loadUrl": None,
        "booked": 0,
        "totalOdds": None,
        "requested": count,
        "requested_legs": count,
        "category": kind,
        "display_name": DISPLAY.get(kind, kind),
        "error": "mint intent journaled before mint; outcome "
                 "not yet known, never retried beside it",
        "verified": False,
        "superseded": [],
        "booked_at_utc": now,
    }


def _failed_record(entry, kind, message, now):
    legs = entry.get("legs")
    count = len(legs) if type(legs) in (list, tuple) else 0
    return {
        **_record_hashes(entry, kind),
        "retryable": True,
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
        kind = row.get("category")
        if type(kind) is str and mint_outcomes \
                and kind in mint_outcomes:
            decision = mint_outcomes[kind]
            slips = journal.get("slips") if type(journal) is dict else None
            record = (slips.get(kind)
                      if type(slips) is dict else None)
            if type(record) is dict and record.get("error"):
                row["reason"] = record["error"]
            row["bookable"] = True
        else:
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
    if decision == "booked" or (
            state == "alias" and row.get("code")):
        legs = entry.get("legs") if type(entry) is dict else None
        booked_legs = []
        for leg in legs or []:
            try:
                booked_legs.append(native_booking.journal_leg(leg))
            except Exception:
                booked_legs = []
                break
        row["booked_legs"] = booked_legs
    row["decision"] = decision
    return row


def book_native_entries(entries, journal_path, mint, reload=None,
                        generation_id=None, clock=None,
                        journal_lock_held=False):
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
    lock_fh = (None if journal_lock_held else
               booking_journal.acquire_journal_lock(journal_path))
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
            intent = _intent_record(entry, kind, now())
            booking_journal.validate_journal_entry(kind, intent)
            slips[kind] = intent
            booking_journal.atomic_write_json(journal_path, journal)
            try:
                code_info = mint(
                    [to_booking_leg(leg) for leg in entry.get("legs") or []],
                    kind)
            except BindRefused as exc:
                # Journal boundary, lane 6031: refusal text is
                # untrusted wherever it was raised. Only an
                # allowlisted internal code survives; raw text
                # never reaches journal or output.
                message = (
                    "booker bind refused for %s: %s; "
                    "no code minted, retryable" % (
                        _safe_category_label(kind),
                        _safe_bind_code(str(exc))))
                record = _failed_record(entry, kind, message, now())
                booking_journal.validate_journal_entry(kind, record)
                slips[kind] = record
                booking_journal.atomic_write_json(journal_path, journal)
                mint_outcomes[kind] = "bind_refused_retryable"
                continue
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
            except (ValueError, TypeError):
                message = _safe_error(
                    None,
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
            except Exception:  # noqa: BLE001
                # Raw reload exception text is dropped whole,
                # lane 6038. It can carry a code, credential
                # or address into output or journal.
                payload = {"error": "reload call failed"}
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
        if lock_fh is not None:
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


def book_oracle_native_daily(run_dir, journal_path, bind,
                             create_code=None, share_read=None,
                             generation_id=None, dry_run=False,
                             journal_lock_held=False):
    """Daily booking wiring for Oracle native categories.

    Reads oracle_native_categories.json in the run folder. An
    absent artefact is a named blocker and writes nothing. A
    mapped Arbiter population holds under decision A7 and mints
    nothing. A native chosen population binds through the live
    bind seam supplied by the daily booker, mints through the
    existing booker once per distinct leg set, journals intent
    before mint and code before reload, and prints a code only
    after exact reload proof. Dry run mints and writes nothing.
    """
    path = os.path.join(run_dir, "oracle_native_categories.json")
    if not os.path.exists(path):
        return {
            "decision": "native_population_absent",
            "reason": "oracle_native_categories.json absent in "
                      "the run folder; native chosen population "
                      "not supplied, nothing booked",
            "rows": [], "counts": {}, "minted": 0, "verified": 0,
        }
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return {
            "decision": "native_population_unreadable",
            "reason": "oracle_native_categories.json unreadable: "
                      "%s; nothing booked" % type(exc).__name__,
            "rows": [], "counts": {}, "minted": 0, "verified": 0,
        }
    entries = None
    if type(doc) is dict:
        entries = doc.get("entries") or doc.get("categories")
    if type(entries) is not list:
        return {
            "decision": "native_population_unreadable",
            "reason": "oracle_native_categories.json carries no "
                      "entries list; nothing booked",
            "rows": [], "counts": {}, "minted": 0, "verified": 0,
        }
    # Generation stamp compare, lane 6031: native chosen booking
    # requires a present artefact stamp and a present current
    # generation in exact agreement. Both absent holds too; an
    # unproven generation never books. A wholly mapped
    # population is the one exception: it holds under decision
    # A7 and mints nothing either way, so it reaches the A7
    # rows below instead of the generation hold. Raw stamps
    # never print; the reason carries bounded safe labels with
    # short hashes only.
    doc_generation = doc.get("generation_id") \
        if type(doc) is dict else None
    all_mapped = bool(entries) and all(
        type(entry) is dict and is_mapped_entry(entry)
        for entry in entries)
    generation_proven = (
        type(doc_generation) is str and bool(doc_generation.strip())
        and type(generation_id) is str and bool(generation_id.strip())
        and doc_generation == generation_id)
    if not all_mapped and not generation_proven:
        return {
            "decision": "native_generation_mismatch",
            "reason": "oracle_native_categories.json generation "
                      "stamp %s does not match current board "
                      "generation %s; native categories held, "
                      "nothing booked" % (
                          _generation_label(doc_generation),
                          _generation_label(generation_id)),
            "rows": [], "counts": {}, "minted": 0, "verified": 0,
        }
    if dry_run:
        mapped = [entry for entry in entries
                  if type(entry) is dict and is_mapped_entry(entry)]
        normal = [entry for entry in entries
                  if not (type(entry) is dict
                          and is_mapped_entry(entry))]
        journal = {"slips": {}}
        if os.path.exists(journal_path):
            journal = booking_journal.load_journal_file(journal_path)
        resolved = native_booking.resolve_native_booking(
            normal, journal, reload_legs=None,
            generation_id=generation_id)
        rows = [_mapped_row(entry) for entry in mapped]
        for entry, row in zip(normal, resolved):
            rows.append(_output_row(entry, row, journal, {}))
        counts = {}
        for row in rows:
            counts[row["decision"]] = counts.get(row["decision"], 0) + 1
        return {"decision": "dry_run", "rows": rows,
                "counts": counts, "minted": 0,
                "verified": counts.get("booked", 0)}
    result = book_native_entries(
        entries, journal_path,
        mint=make_booker_mint(bind, create_code=create_code),
        reload=make_booker_reload(share_read),
        generation_id=generation_id,
        journal_lock_held=journal_lock_held)
    result["decision"] = "booked" if result["verified"] else "held"
    return result
