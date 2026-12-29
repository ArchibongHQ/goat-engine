"""Arbiter signed final board proof.

Every Arbiter signed final must reach the final board as itself. This
module proves that exact identity, event plus market plus specifier
plus outcome, on the final verdict row, the board card, the slip legs
and the booked legs. A signed final is never watchlisted, split,
renamed or erased. A recorded lawful exception is carried as its own
proof state and names its code.

The proof is pure and changes no pick, slip, booking or delivery. It
is written beside board_data.json by build_report.py and recomputed
from the final artefacts by board_acceptance_gate.py, so a missing,
stale or tampered proof fails acceptance closed.
"""
from __future__ import annotations

import copy
import hashlib
from decimal import Decimal, InvalidOperation
import json
import os

import arbiter_board_verifier
import leg_parity

SCHEMA = "arbiter-signed-final-board-proof-v1"
PROOF_FILENAME = "arbiter_signed_final_proof.json"
SURFACE_STATES = ("exact", "lawful_exception", "erased", "split",
                  "renamed", "watchlisted", "not_slip_eligible",
                  "incomplete", "not_checked")
_WATCHLIST_KEYS = ("watchlisted", "watchlist", "watch_list",
                   "_watchlisted")
_LAWFUL_CODES = frozenset({
    "market_gone", "no_bet", "kickoff_passed", "kickoff_buffer",
    "peter_ruling"})
_REQUIRED_SURFACES = ("verdicts", "arbiter", "slips", "booking",
                      "board_data", "codes", "report_html")


def _clip(value, limit=80):
    """Bound recorded text so a proof never carries a payload."""
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit] + "..."


class SignedFinalProofError(ValueError):
    """A board carries a signed final that is not exact and intact."""


def _rows(doc, key="verdicts"):
    if isinstance(doc, dict):
        rows = doc.get(key)
        if rows is None:
            rows = doc.get("rows")
        return rows if isinstance(rows, list) else []
    return doc if isinstance(doc, list) else []


def _normalise_leg(leg):
    """Map booked bound fields onto the shared identity field names."""
    if not isinstance(leg, dict):
        return {}
    row = dict(leg)
    if row.get("bound_market") is not None and not row.get("market"):
        row["market"] = row["bound_market"]
    if row.get("bound_specifier") is not None \
            and "specifier" not in row:
        row["specifier"] = row["bound_specifier"]
    if row.get("bound_specifier") is not None \
            and not str(row.get("specifier") or "").strip():
        row["specifier"] = row["bound_specifier"]
    if row.get("bound_outcome") is not None and not row.get("outcome"):
        row["outcome"] = row["bound_outcome"]
    if row.get("bound_odds") is not None and row.get("odds") is None:
        row["odds"] = row["bound_odds"]
    return row


def _specifier_identity(raw):
    """Specifier key and value as one identity, never value alone.

    player=42 and team=42 are different signed legs. The numeric
    formatting rule stays: total=2.50 and total=2.5 are one line.
    A bare value keeps an empty key, matched only against the same
    value under _identity_match.
    """
    text = " ".join(str(raw or "").split()).lower()
    key, sep, value = text.partition("=")
    if not sep:
        key, value = "", text
    try:
        number = Decimal(value)
    except InvalidOperation:
        number = None
    if number is not None:
        if not number.is_finite():
            return None
        value = "0" if number == 0 else format(number.normalize(), "f")
    return "%s=%s" % (key.strip(), value.strip())


def _identity(leg):
    row = _normalise_leg(leg)
    base = leg_parity.signed_leg_identity(row)
    raw = row.get("specifier")
    if raw is None and isinstance(row.get("bookAs"), dict):
        raw = row["bookAs"].get("specifier")
    specifier = _specifier_identity(raw)
    if base[2] is None:
        specifier = None
    return (base[0], base[1], specifier, base[3])


def _identity_match(left, right):
    """Exact identity, specifier key included where both carry one."""
    if not left or not right:
        return False
    if left[0] != right[0] or left[1] != right[1] \
            or left[3] != right[3]:
        return False
    if left[2] is None or right[2] is None:
        return False
    left_key, _, left_value = left[2].partition("=")
    right_key, _, right_value = right[2].partition("=")
    if left_value != right_value:
        return False
    return left_key == right_key or not left_key or not right_key


def _has_specifier_key(leg):
    return isinstance(leg, dict) and (
        "specifier" in leg or "bound_specifier" in leg)


def _complete_identity(final):
    if not isinstance(final, dict) or not _has_specifier_key(final):
        return False
    raw_spec = (final.get("specifier") if "specifier" in final
                else final.get("bound_specifier"))
    if raw_spec is None:
        return False
    ident = _identity(final)
    return bool(ident[0] and ident[1] and ident[2] is not None
                and ident[3])


def _identity_record(final):
    """Record the signed identity as the Arbiter record spells it."""
    row = final if isinstance(final, dict) else {}
    book = row.get("bookAs") if isinstance(row.get("bookAs"), dict) else {}

    def raw(*keys):
        for source in (row, book):
            for key in keys:
                value = source.get(key)
                if value is not None and str(value).strip():
                    return str(value).strip()
        return ""

    event_id = raw("eventId", "event_id")
    market = raw("market", "market_name")
    specifier = row.get("specifier")
    if specifier is None:
        specifier = row.get("bound_specifier")
    if specifier is None:
        specifier = book.get("specifier")
    outcome = raw("outcome", "selection_desc")
    return {"event_id": _clip(event_id), "market": _clip(market),
            "specifier": _clip("" if specifier is None
                               else str(specifier)),
            "outcome": _clip(outcome)}


def _is_watchlisted(row):
    if not isinstance(row, dict):
        return False
    for key in _WATCHLIST_KEYS:
        if row.get(key):
            return True
    for key in ("card_label", "label", "pick_label"):
        value = str(row.get(key) or "").lower()
        if "watchlist" in value:
            return True
    reason = str(row.get("watchlist_reason")
                 or row.get("analysis_only_reason") or "").strip()
    return bool(reason)


def _is_not_slip_eligible(row):
    return isinstance(row, dict) and row.get("slip_eligible") is False


def _signed_finals(arbiter, verdicts):
    """Every signed final, from the Arbiter record and stamped rows."""
    finals = []
    seen = set()
    seen_events = set()
    record = arbiter if isinstance(arbiter, dict) else {}
    for final in record.get("final_picks") or []:
        if not isinstance(final, dict):
            continue
        event_id = str(final.get("event_id")
                       or final.get("eventId") or "").strip()
        key = (event_id, _identity(final))
        if key in seen:
            continue
        seen.add(key)
        seen_events.add(event_id)
        row = copy.deepcopy(final)
        row.setdefault("event_id", event_id)
        finals.append(row)
    for row in _rows(verdicts):
        if not isinstance(row, dict):
            continue
        if not leg_parity.arbiter_final(row):
            continue
        event_id = str(row.get("eventId")
                       or row.get("event_id") or "").strip()
        if event_id in seen_events:
            continue
        key = (event_id, _identity(row))
        if key in seen:
            continue
        seen.add(key)
        seen_events.add(event_id)
        entry = copy.deepcopy(row)
        entry.setdefault("event_id", event_id)
        entry.setdefault("arbiter_final", True)
        finals.append(entry)
    finals.sort(key=lambda item: (
        str(item.get("event_id") or item.get("eventId") or ""),
        tuple(str(part or "") for part in _identity(item))))
    return finals


def _slip_categories(slips):
    """Yield (name, legs) pairs from either slips document shape."""
    categories = []
    if isinstance(slips, dict):
        if isinstance(slips.get("categories"), dict):
            for name, info in slips["categories"].items():
                categories.append((str(name), info))
        elif isinstance(slips.get("slips"), dict):
            for name, info in slips["slips"].items():
                categories.append((str(name), info))
        elif isinstance(slips.get("slips"), list):
            for index, info in enumerate(slips["slips"]):
                if isinstance(info, dict):
                    categories.append((str(
                        info.get("category") or info.get("name")
                        or index), info))
    elif isinstance(slips, list):
        for index, info in enumerate(slips):
            if isinstance(info, dict):
                categories.append((str(
                    info.get("category") or info.get("name")
                    or index), info))
    out = []
    for name, info in categories:
        legs = []
        if isinstance(info, dict):
            for leg in info.get("legs") or []:
                if isinstance(leg, dict):
                    legs.append(leg)
            # Singles Basket writers ship the aggregate legs list and
            # the per-single entries for the same physical legs. A
            # singles leg already present in the aggregate is that
            # leg once, never a duplicate split. A singles leg with
            # no aggregate copy still counts, so a genuine duplicate
            # across two singles still splits.
            aggregate = [_identity(leg) for leg in legs]
            for single in info.get("singles") or []:
                if isinstance(single, dict):
                    for leg in single.get("legs") or []:
                        if not isinstance(leg, dict):
                            continue
                        ident = _identity(leg)
                        for index, held in enumerate(aggregate):
                            if _identity_match(ident, held):
                                del aggregate[index]
                                break
                        else:
                            legs.append(leg)
        out.append((name, legs))
    return out


def _booking_entries(booking):
    """Yield (name, legs) pairs from the booking document."""
    entries = []
    if isinstance(booking, dict):
        slips = booking.get("slips")
        if isinstance(slips, dict):
            for name, info in slips.items():
                if isinstance(info, dict):
                    entries.append((str(name), info))
        elif isinstance(slips, list):
            for index, info in enumerate(slips):
                if isinstance(info, dict):
                    entries.append((str(
                        info.get("category") or info.get("name")
                        or index), info))
    names = [name for name, _info in entries]
    if "singles_basket" in names and any(
            name.startswith("singles_basket_") for name in names):
        # Numbered one-leg entries are the booked claims; the
        # aggregate entry beside them is the same legs again.
        entries = [(name, info) for name, info in entries
                   if name != "singles_basket"]
    out = []
    for name, info in entries:
        raw = info.get("booked_legs")
        if not isinstance(raw, list):
            raw = info.get("legs")
        legs = [leg for leg in raw or [] if isinstance(leg, dict)]
        out.append((name, legs))
    return out


def _match_surface(final_identity, final_event_id, entries,
                   surface_name):
    """Return state, exact categories, duplicate categories, variants."""
    exact_categories = []
    duplicate = []
    variants = []
    exact_count = 0
    for name, legs in entries:
        local_exact = 0
        for leg in legs:
            ident = _identity(leg)
            if _identity_match(ident, final_identity):
                exact_count += 1
                local_exact += 1
                if name not in exact_categories:
                    exact_categories.append(name)
            elif ident and ident[0] == final_event_id:
                variants.append(_clip("%s: %s %s %s" % (
                    name, ident[1], ident[2] or "", ident[3]), 160))
        if local_exact > 1:
            duplicate.append(name)
    if duplicate:
        return ("split", sorted(exact_categories),
                sorted(set(duplicate)), sorted(set(variants)),
                exact_count)
    if exact_count:
        return ("exact", sorted(exact_categories), [], sorted(set(variants)),
                exact_count)
    if variants:
        return ("split", [], [], sorted(set(variants)), 0)
    return ("erased", [], [], [], 0)


def _card_check(board_data, final_identity, final_event_id):
    """Return state/detail for the board card of one signed final."""
    cards = []
    if isinstance(board_data, dict):
        raw = board_data.get("cards")
        if isinstance(raw, list):
            cards = [card for card in raw if isinstance(card, dict)]
    card = None
    for candidate in cards:
        cid = str(candidate.get("fixture_id")
                  or candidate.get("eventId")
                  or candidate.get("event_id") or "")
        if cid == final_event_id:
            card = candidate
            break
    if card is None:
        return "erased", "board card is missing for event %s" % (
            final_event_id,)
    if _is_watchlisted(card) or str(
            card.get("card_label") or "").lower().find("watchlist") >= 0:
        return "watchlisted", "board card is marked watchlist for event %s" % (
            final_event_id,)
    if _is_not_slip_eligible(card):
        return "not_slip_eligible", (
            "board card is not slip eligible for event %s" % final_event_id)
    if card.get("arbiter_final") is False:
        return "erased", (
            "board card does not carry the signed final stamp for event %s"
            % final_event_id)
    card_row = dict(card)
    if not card_row.get("eventId") and not card_row.get("event_id"):
        card_row["eventId"] = final_event_id
    card_identity = _identity(card_row)
    if not _identity_match(card_identity, final_identity):
        return "renamed", (
            "board card identity %s %s %s differs from signed final "
            "%s %s %s for event %s" % (
                card_identity[1], card_identity[2] or "",
                card_identity[3], final_identity[1],
                final_identity[2] or "", final_identity[3],
                final_event_id))
    return "exact", ""


def prove_signed_finals(*, verdicts=None, arbiter=None, slips=None,
                        booking=None, codes=None, board_data=None,
                        report_html="", now=None, board_date=None,
                        generation_id=None):
    """Prove every signed Arbiter final is exact and intact on the board.

    Pure: returns one proof record with per-final surface states,
    faults and a deterministic proof_digest. Every surface is
    required: an omitted verdicts, arbiter, slips, booking, card,
    codes or report surface fails closed by name, and zero signed
    finals is a missing Arbiter record, never a proven board. The
    board date and generation are bound into the digest.
    """
    finals = _signed_finals(arbiter, verdicts)
    verdict_rows = _rows(verdicts)
    rows_by_id = {}
    for row in verdict_rows:
        if isinstance(row, dict):
            event_id = str(row.get("eventId")
                           or row.get("event_id") or "").strip()
            rows_by_id.setdefault(event_id, row)
    slip_entries = _slip_categories(slips)
    booking_entries = _booking_entries(booking)
    check_verdicts = verdicts is not None
    check_slips = slips is not None
    check_booking = booking is not None
    check_cards = board_data is not None
    faults = []
    out_finals = []

    def fault(event_id, code, detail):
        row = {"code": code, "event_id": _clip(event_id),
               "detail": _clip(detail, 360)}
        if row not in faults:
            faults.append(row)

    surfaces = {
        "verdicts": verdicts is not None,
        "arbiter": arbiter is not None,
        "slips": slips is not None,
        "booking": booking is not None,
        "board_data": board_data is not None,
        "codes": codes not in (None, "", {}, []),
        "report_html": bool(str(report_html or "").strip()),
    }
    for surface in _REQUIRED_SURFACES:
        if not surfaces[surface]:
            fault("", "signed_final_surface_missing",
                  "signed final board proof surface %s is missing; "
                  "an omitted surface proves nothing" % surface)
    if not finals:
        fault("", "signed_finals_missing",
              "no Arbiter signed finals were recorded; a board with "
              "zero signed finals is never proven")

    for final in finals:
        event_id = str(final.get("event_id")
                       or final.get("eventId") or "").strip()
        ident = _identity(final)
        record = {
            "event_id": event_id,
            "identity": _identity_record(final),
            "verdict_state": "not_checked",
            "card_state": "not_checked",
            "slip_state": "not_checked",
            "booking_state": "not_checked",
            "slip_categories": [],
            "booking_categories": [],
            "slip_exact_count": 0,
            "booking_exact_count": 0,
            "variants": [],
            "watchlisted": False,
            "lawful_exception": None,
            "exact_identity_proven": False,
            "proven": False,
        }
        if not _complete_identity(final):
            record["verdict_state"] = "incomplete"
            fault(event_id, "signed_final_incomplete_identity",
                  "signed final for event %s carries no complete "
                  "event, market, specifier and outcome identity"
                  % (event_id or "unknown"))
            out_finals.append(record)
            continue
        row = rows_by_id.get(event_id)
        try:
            exception = arbiter_board_verifier._lawful_exact_exception(
                final, row, now=now)
        except Exception:  # noqa: BLE001 - malformed exception fails closed
            exception = None
        if isinstance(exception, dict):
            # Code only. Recorded reason text is never copied into
            # the proof, so artefact text cannot leak through it.
            code = str(exception.get("code") or "").strip().lower()
            record["lawful_exception"] = {
                "code": code if code in _LAWFUL_CODES else "recorded",
            }
        surface_states = []
        # Verdict row surface.
        if check_verdicts:
            if row is None or str(row.get("verdict") or "") != "SELECTION":
                if exception is not None:
                    record["verdict_state"] = "lawful_exception"
                    surface_states.append(record["verdict_state"])
                else:
                    record["verdict_state"] = "erased"
                    surface_states.append("erased")
                    fault(event_id, "signed_final_erased_from_board",
                          "signed final for event %s is absent from the "
                          "final selection rows; a signed final is never "
                          "erased" % event_id)
            else:
                row_ident = _identity(row)
                row_watch = _is_watchlisted(row)
                row_ineligible = _is_not_slip_eligible(row)
                if row_watch:
                    record["watchlisted"] = True
                    record["verdict_state"] = "watchlisted"
                    surface_states.append("watchlisted")
                    fault(event_id, "signed_final_watchlisted",
                          "signed final for event %s is watchlisted on "
                          "the verdict row; a signed final is never "
                          "watchlisted" % event_id)
                elif row_ineligible:
                    record["verdict_state"] = "not_slip_eligible"
                    surface_states.append("not_slip_eligible")
                    fault(event_id, "signed_final_not_slip_eligible",
                          "signed final for event %s is marked not slip "
                          "eligible on the verdict row" % event_id)
                elif not _identity_match(row_ident, ident):
                    record["verdict_state"] = "renamed"
                    surface_states.append("renamed")
                    fault(event_id, "signed_final_renamed",
                          "signed final for event %s reads %s %s %s on "
                          "the verdict row and %s %s %s in the Arbiter "
                          "record; a signed final is never renamed or "
                          "split" % (
                              event_id, row_ident[1], row_ident[2] or "",
                              row_ident[3], ident[1], ident[2] or "",
                              ident[3]))
                else:
                    record["verdict_state"] = "exact"
                    surface_states.append("exact")
        # Board card surface.
        if check_cards:
            card_state, detail = _card_check(
                board_data, ident, event_id)
            if card_state != "exact" and card_state != "watchlisted" \
                    and exception is not None:
                # A lawful exception excuses the absent card exactly
                # as it excuses absent slip and booked legs. A
                # watchlisted card is never excused.
                card_state = "lawful_exception"
            record["card_state"] = card_state
            if card_state not in ("exact", "lawful_exception"):
                if card_state == "watchlisted":
                    record["watchlisted"] = True
                    fault(event_id, "signed_final_watchlisted", detail)
                elif card_state == "renamed":
                    fault(event_id, "signed_final_renamed", detail)
                elif card_state == "not_slip_eligible":
                    fault(event_id, "signed_final_not_slip_eligible",
                          detail)
                else:
                    fault(event_id, "signed_final_erased_from_board",
                          detail)
            surface_states.append(card_state)
        # Slips surface.
        if check_slips:
            state, cats, dupes, variants, exact = _match_surface(
                ident, event_id, slip_entries, "slips")
            record["slip_exact_count"] = exact
            record["slip_categories"] = cats
            record["variants"].extend(variants)
            if state == "exact":
                record["slip_state"] = "exact"
            elif state == "split":
                record["slip_state"] = "split"
                reason = ("duplicate exact signed final inside slip "
                          "categories %s" % ", ".join(dupes)
                          if dupes else
                          "exact identity replaced by same-fixture "
                          "variant legs: %s" % "; ".join(variants))
                fault(event_id, "signed_final_split",
                      "signed final for event %s is split on slips: %s"
                      % (event_id, reason))
            elif exception is not None:
                record["slip_state"] = "lawful_exception"
            else:
                record["slip_state"] = "erased"
                fault(event_id, "signed_final_erased_from_slips",
                      "signed final for event %s %s %s %s appears in no "
                      "slip leg; a signed final is never erased"
                      % (event_id, ident[1], ident[2] or "",
                         ident[3]))
            surface_states.append(record["slip_state"])
        # Booking surface.
        if check_booking:
            state, cats, dupes, variants, exact = _match_surface(
                ident, event_id, booking_entries, "booking")
            record["booking_exact_count"] = exact
            record["booking_categories"] = cats
            for variant in variants:
                if variant not in record["variants"]:
                    record["variants"].append(variant)
            if state == "exact":
                record["booking_state"] = "exact"
            elif state == "split":
                record["booking_state"] = "split"
                reason = ("duplicate exact signed final inside booked "
                          "categories %s" % ", ".join(dupes)
                          if dupes else
                          "exact identity replaced by same-fixture "
                          "booked variants: %s" % "; ".join(variants))
                fault(event_id, "signed_final_split",
                      "signed final for event %s is split on booking: %s"
                      % (event_id, reason))
            elif exception is not None:
                record["booking_state"] = "lawful_exception"
            else:
                record["booking_state"] = "erased"
                fault(event_id, "signed_final_erased_from_booking",
                      "signed final for event %s %s %s %s appears in no "
                      "booked leg; a signed final is never erased"
                      % (event_id, ident[1], ident[2] or "",
                         ident[3]))
            surface_states.append(record["booking_state"])
        record["variants"] = sorted(set(record["variants"]))[:5]
        record["exact_identity_proven"] = bool(surface_states) and all(
            state == "exact" for state in surface_states) \
            and all(surfaces.values())
        event_faults = [item for item in faults
                        if item["event_id"] == event_id]
        record["proven"] = not event_faults and all(surfaces.values())
        out_finals.append(record)

    faults.sort(key=lambda item: (
        item["event_id"], item["code"], item["detail"]))
    unproven = []
    for row in out_finals:
        if not row["proven"] and row["event_id"] not in unproven:
            unproven.append(row["event_id"])
    core = {
        "schema": SCHEMA,
        "board_date": _clip(board_date) or None,
        "generation_id": _clip(generation_id, 120) or None,
        "surfaces": surfaces,
        "signed_finals": len(out_finals),
        "exact_proven": sum(
            1 for row in out_finals if row["exact_identity_proven"]),
        "proven_finals": sum(1 for row in out_finals if row["proven"]),
        "unproven_event_ids": unproven,
        "finals": out_finals,
        "faults": faults,
        "ok": not faults,
    }
    digest_source = json.dumps(core, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"))
    core["proof_digest"] = hashlib.sha256(
        digest_source.encode("utf-8")).hexdigest()
    core["plain"] = (
        "Signed final board proof: %s of %s signed finals proven exact "
        "on every checked board surface, %s fault%s." % (
            core["proven_finals"], core["signed_finals"],
            len(faults), "" if len(faults) == 1 else "s"))
    return core


def require_signed_final_proof(**kwargs):
    """Return the proof when ok, else raise SignedFinalProofError."""
    proof = prove_signed_finals(**kwargs)
    if not proof["ok"]:
        raise SignedFinalProofError(
            "signed final board proof failed: "
            + "; ".join(fault["detail"] for fault in proof["faults"]))
    return proof


def write_signed_final_proof(run_dir, *, verdicts=None, arbiter=None,
                             slips=None, booking=None, codes=None,
                             board_data=None, report_html="", now=None,
                             filename=PROOF_FILENAME):
    """Write the proof atomically beside board_data.json."""
    generation_id = None
    docs = [slips, booking, verdicts, arbiter]
    for name in ("slips.json", "verdicts.json"):
        try:
            with open(os.path.join(run_dir, name),
                      encoding="utf-8") as fh:
                docs.append(json.load(fh))
        except (OSError, ValueError):
            pass
    for doc in docs:
        if isinstance(doc, dict):
            for key in ("generation_id", "board_generation_id",
                        "artefact_generation_id",
                        "artifact_generation_id"):
                if doc.get(key):
                    generation_id = doc[key]
                    break
        if generation_id:
            break
    proof = prove_signed_finals(
        verdicts=verdicts, arbiter=arbiter, slips=slips, booking=booking,
        codes=codes, board_data=board_data, report_html=report_html,
        now=now,
        board_date=os.path.basename(os.path.abspath(run_dir)),
        generation_id=generation_id)
    record = dict(proof)
    path = os.path.join(run_dir, filename)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, sort_keys=True, ensure_ascii=False)
    os.replace(tmp, path)
    return path
