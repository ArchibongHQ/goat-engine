"""Oracle native booking: plan, journal and reload resolver.

Lane 4672 slice B (v15 item 1), 28 Dec 2026. Oracle native
categories were held and unbooked: no booking journal, no reload
resolver and no caller that books native rows exact. This module
is the smallest complete shape around the parts that already
work, reused not copied:

- exact identity and hashing come from booking_journal
  (leg_identity_hash, leg_set_hash, journal_skip_proof) and
  booking_links (canonical market name, share code shape,
  canonical load URL);
- the journal is validated, locked and written through
  booking_journal, so one schema and one atomic writer hold;
- minting and reloading are injected callables. Production
  passes the existing booker primitives (book_slips_api
  create_code and share-read); tests pass fakes. Nothing here
  opens a network connection and nothing here edits the
  supplied oracle_imported builders.

Booking rules enforced by the plan, in board order:

- empty row: prints its empty reason, no code, no link.
- NONSENIOR (Women's, youth & reserve): print only under
  decision A5, never books, no code, no link.
- TOP39_PRICE_ONLY: price-only benchmark, never books, no
  code, no link.
- leg without exact booking identity (eventId, market name,
  outcome) or without usable odds: refused by name.
- mapped Arbiter confidence provenance: decision A7 waits for
  Peter, prints no code and no link, never books. Only a leg
  that carries native chosen population (no mapped provenance
  stamp) is bookable.
- identical leg set under a second booking-eligible name:
  alias to the first category in board order, one code only,
  never booked separately.

Every bookable row is minted once, journaled with the leg
identity and leg set hashes, and verified by the reload
resolver leg for leg. A code is printed on the row only when
the journal entry is verified; an unverified mint stays in the
journal as what was minted and the row prints its reason with
no code and no link. A rerun never re-mints; an ambiguous
entry blocks retry like every other booker.
"""
import hashlib
import json
import math
import os
from datetime import datetime, timezone

import booking_journal
import booking_links

MAPPED_PROVENANCE_PREFIX = "arbiter_final_confidence_mapped"
A5_REASON = (
    "nonsenior native slip prints only and never books under "
    "decision A5; no code and no link")
BENCHMARK_REASON = (
    "price-only benchmark never books; no code and no link")
A7_REASON = (
    "mapped Arbiter confidence is not a native chosen population; "
    "decision A7 waits for Peter, prints no code and no link")


def _odds(leg):
    for key in ("bound_odds", "odds", "_odds"):
        value = leg.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number > 1.0:
            return number
    return None


def _booking_fields(leg):
    """(market, specifier, outcome) from native or bound leg."""
    if not isinstance(leg, dict):
        raise ValueError("leg is not a record")
    book = leg.get("booking_identity")
    if not isinstance(book, dict):
        book = leg.get("book_as")
    if not isinstance(book, dict):
        book = {}
    market = (book.get("market_name") or leg.get("bound_market")
              or leg.get("market") or "")
    outcome = (book.get("selection_desc") or leg.get("bound_outcome")
               or leg.get("outcome") or "")
    specifier = book.get("specifier")
    if specifier is None:
        specifier = leg.get("bound_specifier", leg.get("specifier"))
    market = str(market).strip()
    outcome = " ".join(str(outcome).split())
    specifier = str(specifier or "").strip()
    return market, specifier, outcome


def leg_identity(leg):
    """Exact identity: eventId, canonical market, specifier, outcome.

    Same canonicalisation as the booking journal hashes and the
    reload check: market alias table, canonical specifier pairs,
    outcome whitespace folded. Raises ValueError naming the
    missing part, never guesses.
    """
    market, specifier, outcome = _booking_fields(leg)
    missing = [name for name, value in (
        ("eventId", leg.get("eventId")),
        ("market name", market),
        ("outcome", outcome)) if not str(value or "").strip()]
    if missing:
        raise ValueError("missing exact booking identity: %s"
                         % ", ".join(missing))
    canonical = booking_links.canonical_market_name(
        market, specifier=specifier,
        home=leg.get("home") or "", away=leg.get("away") or "")
    return (str(leg["eventId"]).strip(), canonical,
            booking_journal._canonical_specifier(specifier),
            outcome)


def to_booking_leg(leg):
    """Bound-shape leg for booking_journal hashing and minting.

    Drops provenance and analysis-only keys so only the exact
    booking identity, odds and teams reach the booking path.
    """
    market, specifier, outcome = _booking_fields(leg)
    return {
        "eventId": str(leg.get("eventId") or ""),
        "home": leg.get("home") or "",
        "away": leg.get("away") or "",
        "bound_market": market,
        "bound_specifier": specifier,
        "bound_outcome": outcome,
        "bound_odds": _odds(leg),
    }


def row_leg_set_hash(entry):
    """Journal leg set hash of one row, bound to its category."""
    return booking_journal.leg_set_hash(
        [to_booking_leg(l) for l in entry.get("legs") or []],
        category=entry.get("category"))


def row_leg_identity_hash(entry):
    """Journal leg identity hash (with odds) of one row."""
    return booking_journal.leg_identity_hash(
        [to_booking_leg(l) for l in entry.get("legs") or []],
        category=entry.get("category"))


def _is_mapped(entry, legs):
    """True when the row is populated from mapped Arbiter finals."""
    if str(entry.get("chance_provenance") or "").startswith(
            MAPPED_PROVENANCE_PREFIX):
        return True
    return any(
        str(leg.get("chance_provenance") or "").startswith(
            MAPPED_PROVENANCE_PREFIX)
        for leg in legs)


def plan_native_booking(entries, generation_id=None):
    """Classify every native row before anything is minted.

    Pure: no network, no file writes. Returns one row per native
    entry in board order with decision, bookable flag, reason,
    and alias target or leg set hash where they apply. Code and
    loadUrl start null; only a verified journal booking fills
    them in book_native_rows.
    """
    rows = []
    claimed = {}
    counts = {}
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        category = str(entry.get("category") or "")
        legs = [l for l in (entry.get("legs") or [])
                if isinstance(l, dict)]
        row = {
            "category": category,
            "name": entry.get("name") or category,
            "decision": None,
            "bookable": False,
            "reason": None,
            "code": None,
            "loadUrl": None,
        }
        if not legs:
            row["decision"] = "empty"
            row["reason"] = (entry.get("empty_reason")
                             or "no legs; nothing to book")
            rows.append(row)
            counts["empty"] = counts.get("empty", 0) + 1
            continue
        if category == "NONSENIOR":
            row["decision"] = "print_only"
            row["reason"] = A5_REASON
            rows.append(row)
            counts["print_only"] = counts.get("print_only", 0) + 1
            continue
        if category == "TOP39_PRICE_ONLY":
            row["decision"] = "benchmark"
            row["reason"] = BENCHMARK_REASON
            rows.append(row)
            counts["benchmark"] = counts.get("benchmark", 0) + 1
            continue
        try:
            identities = [leg_identity(l) for l in legs]
        except ValueError as exc:
            row["decision"] = "refused"
            row["reason"] = str(exc)
            rows.append(row)
            counts["refused"] = counts.get("refused", 0) + 1
            continue
        missing_odds = [
            str(l.get("eventId") or "?") for l in legs
            if _odds(l) is None]
        if missing_odds:
            row["decision"] = "refused"
            row["reason"] = (
                "missing usable odds (> 1.0) for %s; exact booking "
                "refused" % ", ".join(missing_odds))
            rows.append(row)
            counts["refused"] = counts.get("refused", 0) + 1
            continue
        if _is_mapped(entry, legs):
            row["decision"] = "awaiting_a7"
            row["reason"] = A7_REASON
            rows.append(row)
            counts["awaiting_a7"] = counts.get("awaiting_a7", 0) + 1
            continue
        identity_key = tuple(sorted(identities))
        if identity_key in claimed:
            row["decision"] = "alias"
            row["alias_of"] = claimed[identity_key]
            row["reason"] = (
                "identical leg set to %s; one code only, not booked "
                "separately" % claimed[identity_key])
            rows.append(row)
            counts["alias"] = counts.get("alias", 0) + 1
            continue
        claimed[identity_key] = category
        row["decision"] = "book"
        row["bookable"] = True
        row["reason"] = ("native population; exact booking identity "
                         "present")
        row["leg_set_hash"] = row_leg_set_hash(entry)
        rows.append(row)
        counts["book"] = counts.get("book", 0) + 1
    return {
        "generation_id": generation_id,
        "rows": rows,
        "counts": counts,
        "book_count": counts.get("book", 0),
    }


def _reload_legs(payload):
    """(legs, error) normalised from a reload payload.

    Accepts either a list under "legs" of already-read legs, or
    the raw share-read response (bizCode 10000, data.ticket
    selections and data.outcomes). Each normalised leg carries
    eventId, market, specifier, outcome and odds. Odds resolve
    through the share-read outcomes by event, market, specifier
    and outcome id, the same match the booker uses.
    """
    if not isinstance(payload, dict):
        return [], "reload payload is not a record"
    if "bizCode" in payload and payload.get("bizCode") != 10000:
        return [], ("share_read_failed (bizCode=%s)"
                    % booking_journal.safe_biz_code(payload))
    data = payload.get("data") if isinstance(
        payload.get("data"), dict) else None
    if data is not None and isinstance(data.get("ticket"), dict):
        raw = data["ticket"].get("selections")
        raw = raw if isinstance(raw, list) else []
        outcomes_by_eid = {}
        for outcome in data.get("outcomes") or []:
            if isinstance(outcome, dict) and outcome.get("eventId"):
                outcomes_by_eid[str(outcome["eventId"])] = outcome
        legs = []
        for sel in raw:
            if not isinstance(sel, dict):
                continue
            row = {
                "eventId": str(sel.get("eventId") or ""),
                "market": None, "outcome": None, "odds": None,
                "marketId": sel.get("marketId",
                                    sel.get("market_id")),
                "outcomeId": sel.get("outcomeId",
                                     sel.get("outcome_id")),
                "specifier": sel.get("specifier"),
            }
            event = outcomes_by_eid.get(row["eventId"])
            if event:
                for market in event.get("markets") or []:
                    if not isinstance(market, dict):
                        continue
                    if str(market.get("id")) != str(
                            row["marketId"]):
                        continue
                    spec = market.get("specifier")
                    if spec is not None and row["specifier"] is not None \
                            and str(spec) != str(row["specifier"]):
                        continue
                    for outcome in market.get("outcomes") or []:
                        if str(outcome.get("id")) == str(
                                row["outcomeId"]):
                            row["market"] = (market.get("name")
                                             or market.get("desc"))
                            row["outcome"] = outcome.get("desc")
                            try:
                                row["odds"] = float(
                                    outcome.get("odds"))
                            except (TypeError, ValueError):
                                row["odds"] = None
                            break
                    if row["market"]:
                        break
            legs.append(row)
        return legs, None
    raw = payload.get("legs")
    if not isinstance(raw, list):
        return [], "reload payload carries no legs"
    legs = []
    for sel in raw:
        if not isinstance(sel, dict):
            continue
        market = (sel.get("_market_name") or sel.get("bound_market")
                  or sel.get("market") or sel.get("marketName")
                  or sel.get("market_name"))
        outcome = (sel.get("_outcome_desc")
                   or sel.get("bound_outcome")
                   or sel.get("outcome") or sel.get("outcomeDesc")
                   or sel.get("outcome_desc"))
        specifier = sel.get("specifier")
        if specifier is None:
            specifier = sel.get("bound_specifier", "")
        odds = None
        for key in ("_odds", "odds", "bound_odds"):
            value = sel.get(key)
            if value is None or isinstance(value, bool):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number) and number > 0:
                odds = number
                break
        legs.append({
            "eventId": str(sel.get("eventId") or ""),
            "market": market, "outcome": outcome,
            "specifier": str(specifier or ""), "odds": odds,
            "marketId": sel.get("marketId", sel.get("market_id")),
            "outcomeId": sel.get("outcomeId",
                                 sel.get("outcome_id")),
        })
    return legs, None


def _reload_identity(leg):
    market = str(leg.get("market") or "").strip()
    outcome = " ".join(str(leg.get("outcome") or "").split())
    specifier = str(leg.get("specifier") or "").strip()
    if not leg.get("eventId") or not market or not outcome:
        return None
    return (str(leg.get("eventId")).strip(),
            booking_links.canonical_market_name(
                market, specifier=specifier),
            booking_journal._canonical_specifier(specifier),
            outcome)


def resolve_reload(row_legs, reload_payload, category=None):
    """Prove the reloaded slip identity matches the row leg for leg.

    Rules mirror the booker reload check: the reload must carry
    the same leg count (fewer is a silent trim), every row leg
    must pair one-to-one with a reload leg on eventId, canonical
    market name, canonical specifier and outcome, and each paired
    leg price must sit within fifteen percent of the row price
    when both are known. A market-name-only difference is named
    alias_only and is not re-minted. Anything else fails with
    the reason named; odds_mismatch carries the pair.
    """
    row_legs = list(row_legs or [])
    out = {
        "ok": False, "category": category,
        "row_legs": len(row_legs), "reload_legs": 0,
        "matched": 0, "legs": [], "missing": [], "extra": [],
        "mismatch": None, "alias_only": False,
        "reload_total": None,
    }
    want = []
    for leg in row_legs:
        try:
            identity = leg_identity(leg)
        except ValueError as exc:
            out["mismatch"] = "row identity unproven: %s" % exc
            return out
        want.append((identity, _odds(leg)))
    if not want:
        out["mismatch"] = "row carries no legs; reload cannot prove it"
        return out
    got_raw, error = _reload_legs(reload_payload)
    if error:
        out["mismatch"] = error
        return out
    out["reload_legs"] = len(got_raw)
    got = []
    for leg in got_raw:
        got.append((leg, _reload_identity(leg)))
    if len(got) != len(want):
        out["mismatch"] = (
            "reload has %d legs, row has %d (%s)"
            % (len(got), len(want),
               "silently trimmed" if len(got) < len(want)
               else "extra legs"))
        out["missing"] = [list(idt) for idt, _ in want[
            len(got):]] if len(got) < len(want) else []
        out["extra"] = [list(idt) if idt else None for _, idt in got[
            len(want):]] if len(got) > len(want) else []
        out["alias_only"] = False
        return out
    available = list(range(len(got)))
    missing = []
    for identity, row_odds in want:
        found = None
        for idx in available:
            if got[idx][1] == identity:
                found = idx
                break
        record = {"identity": list(identity), "matched": False,
                  "reason": None, "row_odds": row_odds,
                  "reload_odds": None}
        if found is None:
            record["reason"] = "missing from reload"
            missing.append(list(identity))
            out["legs"].append(record)
            continue
        available.remove(found)
        reload_leg = got[found][0]
        record["reload_odds"] = reload_leg.get("odds")
        if row_odds is not None:
            reload_odds = reload_leg.get("odds")
            if reload_odds is None or not (
                    row_odds * 0.85 <= reload_odds <= row_odds * 1.15):
                record["reason"] = (
                    "reload odds %s outside 15%% of row odds %s"
                    % (reload_odds, row_odds))
                out["odds_mismatch"] = {
                    "identity": list(identity),
                    "booked_odds": row_odds,
                    "reload_odds": reload_odds}
                out["legs"].append(record)
                continue
        record["matched"] = True
        out["matched"] += 1
        out["legs"].append(record)
    extra = [list(got[idx][1]) if got[idx][1] else None
             for idx in available]
    out["extra"] = extra
    out["missing"] = missing
    if not missing and not extra and out["matched"] == len(want) \
            and "odds_mismatch" not in out:
        out["ok"] = True
        return out
    out["mismatch"] = (
        "reloaded legs do not match the row identity leg for leg "
        "(substitution or trim)")
    if "odds_mismatch" in out:
        out["mismatch"] = out["legs"][
            next(i for i, r in enumerate(out["legs"])
                 if not r["matched"]
                 and r["reason"]
                 and "odds" in r["reason"])]["reason"]
    elif missing and extra and len(missing) == len(extra):
        # Same fixture, specifier and outcome, market name only
        # differs: an unproven SportyBet alias, never re-minted.
        left = sorted((i[0], i[2], i[3]) for i in missing)
        right = sorted((e[0], e[2], e[3]) for e in extra
                       if e and len(e) == 4)
        out["alias_only"] = left == right and bool(left)
    return out


def _now_utc():
    return datetime.now(timezone.utc).isoformat()


def _dict_entries(entries):
    return [e for e in (entries or []) if isinstance(e, dict)]


def book_native_rows(entries, journal_path, mint, reload=None,
                     generation_id=None, clock=None):
    """Book every bookable native row exact, journal, prove reload.

    mint(bound_legs, category) -> {"code": ..., "loadUrl": ...} or
    None. Production passes the existing booker mint primitive;
    the legs handed over are bound-shape exact legs. reload(code)
    -> a payload resolve_reload understands (raw share-read
    response or {"legs": [...]}). clock() -> ISO time for tests.

    The journal is read strictly and validated first: a corrupt
    journal raises ValueError before anything is minted. Each
    entry is written atomically under the journal lock. The
    result merges plan rows with booking outcomes; code and
    loadUrl are set only on verified rows.
    """
    entries = _dict_entries(entries)
    now = clock or _now_utc
    plan = plan_native_booking(entries, generation_id=generation_id)
    by_category = {r["category"]: r for r in plan["rows"]}
    minted = 0
    verified = 0
    # Lock first, then load strictly: a corrupt or duplicate-key
    # journal raises ValueError before a single mint.
    lock_fh = booking_journal.acquire_journal_lock(journal_path)
    try:
        if os.path.exists(journal_path):
            journal = booking_journal.load_journal_file(journal_path)
        else:
            journal = {"slips": {}}
        slips = journal.setdefault("slips", {})
        for entry in entries:
            category = str(entry.get("category") or "")
            row = by_category.get(category)
            if row is None or row["decision"] != "book":
                continue
            legs = [l for l in entry.get("legs") or []
                    if isinstance(l, dict)]
            bound = [to_booking_leg(l) for l in legs]
            total = 1.0
            for leg in legs:
                total *= _odds(leg)
            total = round(total, 4)
            set_hash = row_leg_set_hash(entry)
            identity_hash = row_leg_identity_hash(entry)
            existing = slips.get(category)
            if isinstance(existing, dict) and not existing.get("code") \
                    and existing.get("status") in (
                        "ambiguous", "intent", "pending"):
                row.update(
                    decision="blocked_ambiguous",
                    reason=("journal holds an %s entry for this row; "
                            "never retried without Peter's decision"
                            % existing.get("status")))
                continue
            if isinstance(existing, dict) and existing.get("code"):
                code = existing["code"]
                proof, why = booking_journal.journal_skip_proof(
                    existing, bound,
                    existing.get("booked_legs") or [],
                    category=category)
                if proof:
                    existing["verified"] = True
                    existing["error"] = None
                    row.update(
                        decision="journaled_verified", code=code,
                        loadUrl=booking_links.load_url(
                            code, existing.get("loadUrl")),
                        reason="already journaled; leg identity "
                               "hash proof, no re-mint")
                    verified += 1
                    booking_journal.atomic_write_json(
                        journal_path, journal)
                    continue
                if reload is None:
                    existing["verified"] = False
                    existing["error"] = (
                        "%s; reload verification not run" % why)
                    booking_journal.atomic_write_json(
                        journal_path, journal)
                    row.update(
                        decision="reload_failed",
                        reason=existing["error"])
                    continue
                try:
                    payload = reload(code)
                except Exception as exc:  # noqa: BLE001
                    payload = {"error": "reload call failed: %s" % exc}
                resolved = resolve_reload(
                    legs, payload, category=category)
                existing["verified"] = bool(resolved["ok"])
                existing["error"] = (None if resolved["ok"]
                                     else resolved["mismatch"])
                existing["reload"] = resolved
                if resolved["ok"]:
                    existing["leg_set_hash"] = set_hash
                    existing["leg_identity_hash"] = identity_hash
                    existing["booked_legs"] = bound
                    row.update(
                        decision="journaled_verified", code=code,
                        loadUrl=booking_links.load_url(
                            code, existing.get("loadUrl")),
                        reason="already journaled; reload identity "
                               "proof, no re-mint")
                    verified += 1
                else:
                    row.update(
                        decision="reload_failed",
                        reason="journaled code %s did not pass reload "
                               "identity proof: %s; not re-minted"
                               % (code, resolved["mismatch"]))
                booking_journal.atomic_write_json(
                    journal_path, journal)
                continue
            # No usable entry: mint once through the injected path.
            try:
                code_info = mint(bound, category)
            except Exception as exc:  # noqa: BLE001
                slips[category] = {
                    "status": "ambiguous", "code": None,
                    "loadUrl": None, "booked": 0,
                    "totalOdds": None, "requested": len(legs),
                    "requested_legs": len(legs),
                    "category": category,
                    "display_name": row["name"],
                    "error": "mint raised: %s" % exc,
                    "note": "mint outcome unknown; never retried "
                            "without Peter's decision",
                    "verified": False, "superseded": [],
                    "booked_at_utc": now(),
                }
                booking_journal.atomic_write_json(
                    journal_path, journal)
                row.update(decision="mint_ambiguous",
                           reason=slips[category]["error"])
                continue
            code = (code_info or {}).get("code") \
                if isinstance(code_info, dict) else None
            if not code:
                slips[category] = {
                    "status": "failed", "code": None,
                    "loadUrl": None, "booked": 0,
                    "totalOdds": None, "requested": len(legs),
                    "requested_legs": len(legs),
                    "category": category,
                    "display_name": row["name"],
                    "error": "mint returned no code",
                    "verified": False, "superseded": [],
                    "booked_at_utc": now(),
                }
                booking_journal.atomic_write_json(
                    journal_path, journal)
                row.update(decision="mint_failed",
                           reason="mint returned no code")
                continue
            minted += 1
            try:
                load_url = booking_links.load_url(
                    code, (code_info or {}).get("loadUrl"))
                if not isinstance(code, str) or not code:
                    raise ValueError("not a booking code")
            except (ValueError, TypeError) as exc:
                slips[category] = {
                    "status": "ambiguous", "code": None,
                    "loadUrl": None, "booked": 0,
                    "totalOdds": None, "requested": len(legs),
                    "requested_legs": len(legs),
                    "category": category,
                    "display_name": row["name"],
                    "error": "minted code refused (%s); a code may "
                             "exist server-side, never retried" % exc,
                    "note": "untrusted mint response; never retried "
                            "without Peter's decision",
                    "verified": False, "superseded": [],
                    "booked_at_utc": now(),
                }
                booking_journal.atomic_write_json(
                    journal_path, journal)
                row.update(decision="mint_ambiguous",
                           reason=slips[category]["error"])
                continue
            if reload is None:
                resolved = {
                    "ok": False,
                    "mismatch": "reload verification not run"}
            else:
                try:
                    payload = reload(code)
                except Exception as exc:  # noqa: BLE001
                    payload = {"error": "reload call failed: %s" % exc}
                resolved = resolve_reload(
                    legs, payload, category=category)
            record = {
                "status": "booked",
                "code": code, "loadUrl": load_url,
                "booked": len(legs), "totalOdds": total,
                "requested": len(legs),
                "requested_legs": len(legs),
                "category": category,
                "display_name": row["name"],
                "verified": bool(resolved["ok"]),
                "error": (None if resolved["ok"]
                          else resolved["mismatch"]),
                "reload": resolved, "superseded": [],
                "booked_at_utc": now(),
                "leg_identity_hash": identity_hash,
                "leg_set_hash": set_hash,
                "booked_legs": bound,
            }
            booking_journal.validate_journal_entry(category, record)
            slips[category] = record
            booking_journal.atomic_write_json(journal_path, journal)
            if resolved["ok"]:
                verified += 1
                row.update(decision="booked", code=code,
                           loadUrl=booking_links.load_url(
                               code, load_url),
                           reason="booked exact and reload identity "
                                  "proved leg for leg")
            else:
                row.update(
                    decision="reload_failed",
                    reason="minted code %s recorded in journal but "
                           "reload identity proof failed: %s; no "
                           "code or link printed"
                           % (code, resolved["mismatch"]))
    finally:
        lock_fh.close()
    counts = {}
    for row in plan["rows"]:
        counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    plan["counts"] = counts
    plan["book_count"] = sum(
        1 for r in plan["rows"] if r["decision"] == "book")
    return {
        "generation_id": generation_id,
        "journal_path": journal_path,
        "rows": plan["rows"],
        "counts": counts,
        "minted": minted,
        "verified": verified,
    }


def journal_digest(journal_path):
    """SHA-256 of the journal bytes, or None when absent.

    Read-only evidence helper for a board record: one digest
    names the journal generation the row codes came from.
    """
    if not os.path.exists(journal_path):
        return None
    with open(journal_path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()
