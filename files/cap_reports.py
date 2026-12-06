"""Cap-enforcement reporting for the G.O.A.T. daily pipeline (STAGED).

Gap closed
----------
The 8-imports build (findings F-075, and the A3 research note) left cap
enforcement reporting as ``not_available``: the 40-leg internal ceiling
(plan section 14) and the 50-leg SportyBet site cap are enforced at
booking time, but no report ever showed, per slip, the leg count against
the two caps, whether a split was required, or the per-part leg counts.
The 40-leg slip cap had no validator rule at all, so no cap mutant
could be built either.

This module builds that report from the actual slips + booking + codes
files of a run. It never invents data: every figure is counted from the
files given; anything absent is reported as absent (``None`` /
``"unbooked"`` / ``"partial"``), never as zero. The cap figures
themselves are always real — they are computed from the slips file
alone, so a missing booking file can never turn them back into
``not_available``.

Validation principle: every value that comes from a file is validated
at the boundary (in the reader functions and in the booking branch).
Malformed data raises ``ValueError`` with a message naming the
file/shape/field — never a silent drop, never an unhandled
``AttributeError``/``TypeError``. The CLI maps any exception to exit 2
with a message, never a traceback.

Caps (plan section 14, approved 1 Dec 2026)
--------------------------------------------
* ``INTERNAL_CEILING = 40`` — a ceiling, never a quota. Legs are however
  many qualify, up to 40, never padded. 40 sits below SportyBet's 50-leg
  limit, so the platform cap never bites on a compliant board.
* ``SITE_CAP = 50`` — SportyBet does not allow more than 50 legs on a
  slip. The E3 API accepts larger slips, but they cannot be loaded on
  the site, so the cap bites at load time, not at code creation.

Split rule
----------
A slip over the internal ceiling is split into sequential parts of at
most ``INTERNAL_CEILING`` legs each (the binding constraint — a part of
at most 40 legs is also at most 50, so the split cures both caps).
``split_parts(55)`` is ``[40, 15]``; ``split_parts(40)`` is ``[40]``;
``split_parts(120)`` is ``[40, 40, 40]``. The historical pre-rebuild
boards exceeded the site cap outright (v1: ZNWRU7 158 legs, Q0HCD3 124,
JYZA3N 129, ZV0TLB 84, TF66W5 52) — those are the cases this report
exists to make visible.

Booking cross-check (tri-state, honest)
----------------------------------------
The booking file is cross-checked against the slips file on every
field that exists. Each comparison is tri-state — ``True`` / ``False``
/ ``None`` (not comparable) — so an absent field is never read as
agreement:

* leg counts: every present count field (``booked_legs`` length,
  ``booked``, ``ticket_legs``) must agree with the others
  (``booking_counts_agree``) and with the slip's leg count; ``requested``
  must equal the leg count. A present count that is not a non-bool int
  is malformed data and raises ``ValueError`` — it is never coerced to
  ``None`` and read as "ok".
* event IDs: the booked legs' event-ID multiset is compared with the
  slip legs' (``event_ids_match``); ``None`` when either side lacks
  complete event IDs.
* codes: the booking file's code wins; the codes file's code is second.
  ``code_mismatch`` is ``True`` when both are present and differ,
  ``False`` when both are present and agree, ``None`` when either is
  absent. A present code that is not a non-empty string raises
  ``ValueError``.
* ``booking_matches_slips`` is ``True`` only when at least one leg-count
  or event-ID comparison exists and every comparable field agrees;
  ``False`` on any disagreement; ``None`` (``booking_status``:
  ``"partial"``) when the booking entry exists but nothing in it is
  comparable. No booking entry at all reads ``"unbooked"``.
* booking/codes rows for categories absent from the slips file are
  reported as ``unknown_booking_categories`` /
  ``unknown_codes_categories`` — never silently dropped.

Status vocabulary (per slip, and for the whole report)
-------------------------------------------------------
One precedence, in one place (``_STATUS_ORDER``), used for both the
per-slip status and the overall status:

* ``"split_required"`` — leg count over the internal ceiling.
* ``"booking_mismatch"`` — the booking file disagrees with the slips
  file (counts, event IDs, or code).
* ``"empty"`` — the slip has no legs.
* ``"ok"`` — everything else.

Overall status is the worst per-slip status, except ``"empty"``: the
report is ``"empty"`` only when every slip is empty (or there are no
slips at all); a board with one empty slip and one ok slip is ``"ok"``.
``totals["booking_mismatches"]`` counts every slip whose booking
disagrees, whatever its headline status — a split slip with a booking
mismatch counts in both totals.

This module is a REPORT, not a gate: a split requirement is a fact, not
a failure, so building a report never raises on it and the CLI exits 0.
The gate stays where it is — ``run_checklist.py`` FAILs a board with a
slip over 40 legs, and ``validate_board.py`` remains the blocking
validator. Do not wire this module into a gate without a plan change.

Not this module
---------------
The OddsPapi 250/month cost cap (``run_manifest.py`` ``build_cost_block``,
finding F-075's counting feed) is a different cap with its own feed
(E2's ``oddspapi_call_ledger.py``). This module reports slip-leg caps
only; it does not count API calls and does not touch the cost block.

Usage
-----
    python3 cap_reports.py <run_folder> --slips slips.json
        [--booking booking.json] [--codes codes.json]
        [--out cap_enforcement.json] [--run-date 2026-12-01]

Filenames are relative to the run folder: absolute paths and ``..``
components are rejected. ``--out`` must be an existing regular file or
a new path (a non-regular existing destination, e.g. a device node, is
refused). With no ``--out`` the JSON report goes to stdout and the
one-line text summary to stderr. Exit 0: report built (even when
splits are required). Exit 2: input error. Any exception in the CLI
maps to exit 2 with a message, never a traceback.

Stdlib only. No network, no credentials, no bets, no codes minted.
"""

import argparse
import datetime
import json
import os
import sys
import tempfile
from collections import Counter

SCHEMA_VERSION = 1

#: Plan section 14: 40 legs is a ceiling, never a quota.
INTERNAL_CEILING = 40
#: SportyBet cannot load more than 50 legs on a slip (load-time cap).
SITE_CAP = 50

#: Re-run slips files carry these metadata keys beside the slip entries.
#: Anything else that is not a valid slip is malformed data, not metadata.
_SLIPS_METADATA_KEYS = frozenset({
    "date", "version", "generated_at_utc", "ranking",
    "corrections_applied", "schema_version",
})

#: Largest input file accepted (slips/booking/codes). Real run files are
#: kilobytes; anything above this is corrupt input, not a run.
_MAX_INPUT_BYTES = 50 * 1024 * 1024

#: Status precedence, worst first — one order for per-slip and overall.
_STATUS_ORDER = ("split_required", "booking_mismatch", "empty", "ok")


# ---------------------------------------------------------------------------
# Readers — mirror the live archive shapes, strict where the live helpers
# are lenient: malformed data raises ValueError, never silently drops.
# ---------------------------------------------------------------------------
def leg_event_id(leg):
    """Event id of a leg: a bare ``sr:match:`` string, or a leg dict's
    ``eventId``. Returns ``None`` for a dict without an eventId. Legs of
    any other type are rejected upstream by ``_validate_legs``; this
    stays defensive and returns ``None`` for them rather than crashing.
    Mirrors run_checklist.leg_event_id."""
    if isinstance(leg, str):
        return leg
    if isinstance(leg, dict):
        return leg.get("eventId")
    return None


def _validate_legs(name, legs):
    """Every leg must be a bare ``sr:match:`` string or a dict; a dict
    leg's ``eventId``, when present, must be a string or ``None``.
    Anything else is malformed slips data — ValueError naming the
    category and the offending leg."""
    for leg in legs:
        if isinstance(leg, str):
            if not leg.startswith("sr:match:"):
                raise ValueError(
                    "slips entry %r has a bare-string leg that is not an "
                    "event id: %r" % (name, leg[:80]))
        elif isinstance(leg, dict):
            event_id = leg.get("eventId")
            if event_id is not None and not isinstance(event_id, str):
                raise ValueError(
                    "slips entry %r has a leg with a non-string eventId: "
                    "%r" % (name, event_id))
        else:
            raise ValueError(
                "slips entry %r has a leg that is neither a string nor a "
                "dict: %r" % (name, leg))


def _legs_from_value(name, value):
    """Legs list for one re-run-shape dict entry, or ``None`` when the
    value is a known metadata key's value. A dict with a ``legs`` list
    is a slip; a non-empty bare list of leg-shaped items is a slip. A
    dict with a non-list ``legs`` value, a bare list mixing leg and
    non-leg items, or an empty bare list under a non-metadata key is
    malformed data — ValueError, never a silent drop."""
    if name in _SLIPS_METADATA_KEYS:
        return None
    if isinstance(value, dict):
        if "legs" not in value:
            raise ValueError(
                "slips entry %r is a dict without a legs list" % (name,))
        legs = value["legs"]
        if not isinstance(legs, list):
            raise ValueError(
                "slips entry %r has a legs value that is not a list: %r"
                % (name, type(legs).__name__))
        _validate_legs(name, legs)
        return legs
    if isinstance(value, list):
        if not value:
            raise ValueError(
                "slips entry %r is an empty list, not a slip" % (name,))
        if not all(isinstance(item, dict)
                   or (isinstance(item, str)
                       and item.startswith("sr:match:"))
                   for item in value):
            raise ValueError(
                "slips entry %r is a list mixing leg and non-leg items"
                % (name,))
        _validate_legs(name, value)
        return value
    raise ValueError(
        "slips entry %r has an unsupported shape: %s"
        % (name, type(value).__name__))


def _check_name(name):
    """A category/name must be a non-empty string. JSON object keys
    always are; a programmatic caller can pass anything, and an
    unhashable or empty name must fail loudly instead of collapsing
    slips together."""
    if not isinstance(name, str) or not name:
        raise ValueError("category name must be a non-empty string, "
                         "got %r" % (name,))
    return name


def slips_by_name(slips):
    """Slip legs by category name, for every slips-file shape in the
    archive: the daily ``{date, slips: [{name, legs}]}``, the re-run
    ``{name: {legs}}`` (e.g. slips_v6_corrected.json: top_10 / top_40),
    and a bare list ``[{name, legs}]``. Mirrors
    run_checklist.slip_legs_by_name / run_manifest._slips_by_name,
    except malformed data raises ValueError (duplicate names, legs
    that are not strings/dicts, non-``sr:match:`` bare strings,
    non-metadata keys that are not slips) instead of being skipped."""
    if isinstance(slips, dict) and isinstance(slips.get("slips"), list):
        out = {}
        for entry in slips["slips"]:
            if not isinstance(entry, dict):
                raise ValueError(
                    "slips list entry is not a dict: %r" % (entry,))
            if not isinstance(entry.get("legs"), list):
                raise ValueError(
                    "slips list entry has no legs list: %r" % (entry,))
            name = _check_name(entry.get("name"))
            if name in out:
                raise ValueError(
                    "duplicate slip name in slips file: %r" % (name,))
            _validate_legs(name, entry["legs"])
            out[name] = entry["legs"]
        return out
    if isinstance(slips, dict):
        # Re-run shape: slip entries sit beside metadata keys (date,
        # version, ranking, corrections_applied). Metadata is skipped,
        # never counted — the live helpers do the same.
        out = {}
        for name, value in slips.items():
            _check_name(name)
            legs = _legs_from_value(name, value)
            if legs is not None:
                out[name] = legs
        return out
    if isinstance(slips, list):
        out = {}
        for entry in slips:
            if not isinstance(entry, dict):
                raise ValueError(
                    "slips list entry is not a dict: %r" % (entry,))
            if not isinstance(entry.get("legs"), list):
                raise ValueError(
                    "slips list entry has no legs list: %r" % (entry,))
            name = _check_name(entry.get("name"))
            if name in out:
                raise ValueError(
                    "duplicate slip name in slips file: %r" % (name,))
            _validate_legs(name, entry["legs"])
            out[name] = entry["legs"]
        return out
    raise ValueError(
        "slips data has an unsupported shape: %s" % type(slips).__name__)


def _entries_by_name(rows, what):
    """Entries by category name for booking/codes list shapes. Each
    entry must be a dict with a non-empty ``name`` (or ``category``);
    duplicates and non-dict entries raise ValueError."""
    out = {}
    for entry in rows:
        if not isinstance(entry, dict):
            raise ValueError(
                "%s list entry is not a dict: %r" % (what, entry))
        name = _check_name(entry.get("name") or entry.get("category"))
        if name in out:
            raise ValueError(
                "duplicate %s name: %r" % (what, name))
        out[name] = entry
    return out


def booking_by_name(booking):
    """Booking entries by category name. Shapes: ``{"slips": {name:
    {...}}}`` (e.g. booking_v6_corrected.json), ``{"slips":
    [{name|category, ...}]}``, or a bare ``{name: {...}}`` dict.
    Returns ``{}`` for ``None``. Every entry must be a dict."""
    if booking is None:
        return {}
    if isinstance(booking, dict) and isinstance(booking.get("slips"), dict):
        for name, entry in booking["slips"].items():
            _check_name(name)
            if not isinstance(entry, dict):
                raise ValueError(
                    "booking entry %r is not a dict: %r" % (name, entry))
        return dict(booking["slips"])
    if isinstance(booking, dict) and isinstance(booking.get("slips"), list):
        return _entries_by_name(booking["slips"], "booking")
    if isinstance(booking, dict):
        for name, entry in booking.items():
            _check_name(name)
            if not isinstance(entry, dict):
                raise ValueError(
                    "booking entry %r is not a dict: %r" % (name, entry))
        return dict(booking)
    raise ValueError(
        "booking data has an unsupported shape: %s" % type(booking).__name__)


def codes_by_name(codes):
    """Codes entries by category name. Shapes: ``{"slips": [{category,
    code, legs, ...}]}`` (e.g. codes_v6_corrected.json), ``{"slips":
    {name: {...}}}``, a bare ``{name: {...}}`` dict, or a bare list.
    Returns ``{}`` for ``None``. Every entry must be a dict."""
    if codes is None:
        return {}
    if isinstance(codes, dict) and isinstance(codes.get("slips"), list):
        return _entries_by_name(codes["slips"], "codes")
    if isinstance(codes, dict) and isinstance(codes.get("slips"), dict):
        for name, entry in codes["slips"].items():
            _check_name(name)
            if not isinstance(entry, dict):
                raise ValueError(
                    "codes entry %r is not a dict: %r" % (name, entry))
        return dict(codes["slips"])
    if isinstance(codes, dict):
        for name, entry in codes.items():
            _check_name(name)
            if not isinstance(entry, dict):
                raise ValueError(
                    "codes entry %r is not a dict: %r" % (name, entry))
        return dict(codes)
    if isinstance(codes, list):
        return _entries_by_name(codes, "codes")
    raise ValueError(
        "codes data has an unsupported shape: %s" % type(codes).__name__)


# ---------------------------------------------------------------------------
# Splitting
# ---------------------------------------------------------------------------
def split_parts(leg_count, ceiling=INTERNAL_CEILING):
    """Sequential part sizes for a slip of ``leg_count`` legs, each part
    at most ``ceiling`` legs. ``0`` legs splits into no parts (``[]``);
    a negative count or a non-integer is a ValueError."""
    if isinstance(leg_count, bool) or not isinstance(leg_count, int):
        raise ValueError("leg_count must be an int, got %r" % (leg_count,))
    if leg_count < 0:
        raise ValueError("leg_count must not be negative, got %d" % leg_count)
    if isinstance(ceiling, bool) or not isinstance(ceiling, int) or ceiling < 1:
        raise ValueError("ceiling must be a positive int, got %r" % (ceiling,))
    parts = []
    remaining = leg_count
    while remaining > 0:
        take = min(ceiling, remaining)
        parts.append(take)
        remaining -= take
    return parts


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _worst_status(candidates):
    """Worst status among ``candidates`` by _STATUS_ORDER. The order is
    the single precedence for one slip: split_required >
    booking_mismatch > empty > ok."""
    for status in _STATUS_ORDER:
        if status in candidates:
            return status
    return "ok"


def _overall_status(entries):
    """Overall report status: the worst per-slip status, except
    ``"empty"`` — the report is ``"empty"`` only when every slip is
    empty (or there are no slips at all); a board with one empty slip
    and one ok slip is ``"ok"``."""
    if not entries:
        return "empty"
    statuses = [e["status"] for e in entries]
    if "split_required" in statuses:
        return "split_required"
    if "booking_mismatch" in statuses:
        return "booking_mismatch"
    if all(s == "empty" for s in statuses):
        return "empty"
    return "ok"


def _present_event_ids(legs):
    """Truthy event ids of ``legs`` (falsy ids — None, "" — count as
    missing, never as events). Legs were validated upstream."""
    return [e for e in (leg_event_id(leg) for leg in legs) if e]


def _count_field(booked, category, field):
    """A booking count field (``requested`` / ``booked`` /
    ``ticket_legs``). Absent reads ``None``; present but not a
    non-bool int is malformed data and raises ValueError — it is never
    coerced to ``None`` and read as "ok"."""
    if field not in booked:
        return None
    value = booked[field]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            "booking entry %r has a %s that is not an int: %r"
            % (category, field, value))
    return value


def _code_field(row, category, what):
    """A booking/codes ``code``. Absent reads ``None``; present but
    not a non-empty string is malformed data and raises ValueError."""
    if row is None or "code" not in row:
        return None
    code = row["code"]
    if not isinstance(code, str) or not code:
        raise ValueError(
            "%s entry %r has a code that is not a non-empty string: %r"
            % (what, category, code))
    return code


def build_cap_report(slips, booking=None, codes=None, run_date=None):
    """Build the cap-enforcement report for one run.

    ``slips`` is slips data in any archive shape (see ``slips_by_name``).
    ``booking`` / ``codes`` are the run's booking / codes data in any
    archive shape, or ``None`` when the run has not booked (yet) — then
    the booking cross-check reads ``"unbooked"`` and the cap figures are
    still real. ``run_date`` is ``"YYYY-MM-DD"`` or ``None``.

    Never raises on a slip being over a cap: that is what the report is
    for. Raises ValueError on malformed slips/booking/codes data, and
    when the slips data contains no slips at all although it is
    non-empty (a wrong file passed as the slips file) — an empty dict
    or list is a legitimate empty report instead.
    """
    by_name = slips_by_name(slips)
    # No slips at all although the input is non-empty is a wrong file —
    # except when the input is an explicit empty board: an empty dict,
    # an empty list, or a daily file with an empty "slips" list.
    if not by_name and isinstance(slips, dict) \
            and not isinstance(slips.get("slips"), list) and slips:
        raise ValueError(
            "no slips found in slips data — wrong file or shape?")
    bookings = booking_by_name(booking)
    code_rows = codes_by_name(codes)

    entries = []
    for category in sorted(by_name):
        legs = by_name[category]
        leg_count = len(legs)
        present_ids = _present_event_ids(legs)
        parts = split_parts(leg_count)
        split_required = leg_count > INTERNAL_CEILING

        booked = bookings.get(category)
        codes_row = code_rows.get(category)
        if booked is None:
            booked_leg_count = None
            requested_leg_count = None
            legs_dropped = None
            legs_excess = None
            booking_counts_agree = None
            event_ids_match = None
            booking_status = "unbooked"
            booking_matches = None
            code = _code_field(codes_row, category, "codes")
            code_source = "codes" if code is not None else None
            code_mismatch = None
        else:
            booked_legs = booked.get("booked_legs")
            if booked_legs is not None:
                if not isinstance(booked_legs, list):
                    raise ValueError(
                        "booking entry %r has a booked_legs that is not "
                        "a list: %r" % (category, type(booked_legs).__name__))
                _validate_legs(category + "/booked_legs", booked_legs)
            booked_field = _count_field(booked, category, "booked")
            ticket_field = _count_field(booked, category, "ticket_legs")
            requested_leg_count = _count_field(booked, category, "requested")
            booked_counts = []
            if booked_legs is not None:
                booked_counts.append(len(booked_legs))
            if booked_field is not None:
                booked_counts.append(booked_field)
            if ticket_field is not None:
                booked_counts.append(ticket_field)
            booking_counts_agree = None
            if len(booked_counts) >= 2:
                booking_counts_agree = len(set(booked_counts)) == 1
            booked_leg_count = booked_counts[0] if booked_counts else None
            if booked_leg_count is not None \
                    and requested_leg_count is not None:
                legs_dropped = max(0, requested_leg_count - booked_leg_count)
                legs_excess = max(0, booked_leg_count - requested_leg_count)
            else:
                legs_dropped = None
                legs_excess = None
            booked_present_ids = None
            if booked_legs is not None:
                booked_present_ids = _present_event_ids(booked_legs)
            event_ids_match = None
            if booked_present_ids is not None \
                    and len(booked_present_ids) == len(booked_legs) \
                    and len(present_ids) == leg_count:
                event_ids_match = Counter(booked_present_ids) \
                    == Counter(present_ids)
            booking_code = _code_field(booked, category, "booking")
            codes_file_code = _code_field(codes_row, category, "codes")
            code = booking_code if booking_code is not None \
                else codes_file_code
            code_source = None
            if booking_code is not None:
                code_source = "booking"
            elif codes_file_code is not None:
                code_source = "codes"
            if booking_code is not None and codes_file_code is not None:
                code_mismatch = booking_code != codes_file_code
            else:
                code_mismatch = None
            # Mismatch on ANY disagreement among the comparable fields;
            # a match needs at least one leg-count or event-ID
            # comparison, and every comparable field agreeing.
            leg_comparisons = []
            if booked_leg_count is not None:
                leg_comparisons.append(booked_leg_count == leg_count)
            if requested_leg_count is not None:
                leg_comparisons.append(requested_leg_count == leg_count)
            if event_ids_match is not None:
                leg_comparisons.append(event_ids_match)
            disagreements = [c for c in leg_comparisons if c is False]
            if booking_counts_agree is False:
                disagreements.append(False)
            if code_mismatch is True:
                disagreements.append(False)
            if disagreements:
                booking_matches = False
                booking_status = "mismatch"
            elif leg_comparisons and all(leg_comparisons):
                booking_matches = True
                booking_status = "booked"
            else:
                booking_matches = None
                booking_status = "partial"

        candidates = {"ok"}
        if split_required:
            candidates.add("split_required")
        if booking_status == "mismatch":
            candidates.add("booking_mismatch")
        if leg_count == 0:
            candidates.add("empty")
        status = _worst_status(candidates)

        entries.append({
            "category": category,
            "leg_count": leg_count,
            "unique_event_count": len(set(present_ids)),
            "legs_missing_event_id": leg_count - len(present_ids),
            "internal_ceiling": INTERNAL_CEILING,
            "site_cap": SITE_CAP,
            "within_internal_ceiling": leg_count <= INTERNAL_CEILING,
            "within_site_cap": leg_count <= SITE_CAP,
            "split_required": split_required,
            "parts": len(parts),
            "part_leg_counts": parts,
            # No parts to check on an empty slip: None, not a vacuous True.
            "parts_within_site_cap": all(p <= SITE_CAP for p in parts)
            if parts else None,
            "booked_leg_count": booked_leg_count,
            "requested_leg_count": requested_leg_count,
            "legs_dropped_at_booking": legs_dropped,
            "legs_excess_at_booking": legs_excess,
            "booking_counts_agree": booking_counts_agree,
            "event_ids_match": event_ids_match,
            "code": code,
            "code_source": code_source,
            "code_mismatch": code_mismatch,
            "booking_matches_slips": booking_matches,
            "booking_status": booking_status,
            "status": status,
        })

    totals = {
        "slips": len(entries),
        "legs": sum(e["leg_count"] for e in entries),
        "splits_required": sum(1 for e in entries if e["split_required"]),
        "legs_over_internal_ceiling": sum(
            max(0, e["leg_count"] - INTERNAL_CEILING) for e in entries),
        "parts_total": sum(e["parts"] for e in entries),
        # Counted from the cross-check itself, independent of the
        # headline status — a split slip with a booking mismatch counts
        # in both totals.
        "booking_mismatches": sum(
            1 for e in entries if e["booking_matches_slips"] is False),
        "unbooked_slips": sum(
            1 for e in entries if e["booking_status"] == "unbooked"),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "run_date": run_date,
        "internal_ceiling": INTERNAL_CEILING,
        "site_cap": SITE_CAP,
        "status": _overall_status(entries),
        "slips": entries,
        "totals": totals,
        "unknown_booking_categories": sorted(
            set(bookings) - set(by_name)),
        "unknown_codes_categories": sorted(
            set(code_rows) - set(by_name)),
    }


class _DuplicateKeyError(ValueError):
    """A duplicate JSON object key — a distinct ValueError so the
    loader can let it through with its own message."""


def _no_duplicate_keys(pairs):
    """object_pairs_hook: duplicate JSON keys last-win silently, which
    would silently drop a slip. Raise instead."""
    out = {}
    for key, value in pairs:
        if key in out:
            raise _DuplicateKeyError("duplicate JSON key: %r" % (key,))
        out[key] = value
    return out


def _load_json_file(path, what):
    """Load a JSON file, raising a ValueError with a clear message on
    any failure: missing file, oversize file, non-UTF-8 bytes,
    invalid JSON, duplicate keys, or excessive nesting. A scalar JSON
    document (``123``) loads fine here and fails downstream, where the
    shape is checked."""
    try:
        size = os.path.getsize(path)
    except FileNotFoundError:
        raise ValueError("%s file not found: %s" % (what, path))
    except OSError as exc:
        raise ValueError("cannot read %s file %s: %s" % (what, path, exc))
    if size > _MAX_INPUT_BYTES:
        raise ValueError(
            "%s file is too large (%d bytes, limit %d): %s"
            % (what, size, _MAX_INPUT_BYTES, path))
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f, object_pairs_hook=_no_duplicate_keys)
    except FileNotFoundError:
        raise ValueError("%s file not found: %s" % (what, path))
    except UnicodeDecodeError as exc:
        raise ValueError(
            "%s file is not valid UTF-8 (%s): %s" % (what, exc, path))
    except json.JSONDecodeError as exc:
        raise ValueError("%s file is not valid JSON (%s): %s"
                         % (what, exc, path))
    except RecursionError:
        raise ValueError(
            "%s file is nested too deeply to parse: %s" % (what, path))
    except OSError as exc:
        raise ValueError("cannot read %s file %s: %s" % (what, path, exc))


def _contained_path(run_folder, filename, what):
    """A run-folder-relative filename: absolute paths and ``..``
    components are rejected — the loader never reads outside the run
    folder."""
    if os.path.isabs(filename):
        raise ValueError(
            "%s filename must be relative to the run folder, got an "
            "absolute path: %s" % (what, filename))
    parts = filename.replace("\\", "/").split("/")
    if ".." in parts:
        raise ValueError(
            "%s filename must stay inside the run folder, got: %s"
            % (what, filename))
    return os.path.join(run_folder, filename)


def build_cap_report_from_files(run_folder, slips_filename,
                                booking_filename=None, codes_filename=None,
                                run_date=None):
    """Build the report from files in ``run_folder``. ``slips_filename``
    is required; ``booking_filename`` / ``codes_filename`` are optional
    flags — omitting a flag means the run has not booked (the cap
    figures are still real), but naming a file that does not exist is
    an error. ``run_date`` defaults to the run folder's basename when
    it is a valid ``YYYY-MM-DD`` date, else ``None``."""
    slips = _load_json_file(
        _contained_path(run_folder, slips_filename, "slips"), "slips")
    booking = None
    if booking_filename is not None:
        booking = _load_json_file(
            _contained_path(run_folder, booking_filename, "booking"),
            "booking")
    codes = None
    if codes_filename is not None:
        codes = _load_json_file(
            _contained_path(run_folder, codes_filename, "codes"), "codes")
    if run_date is None:
        base = os.path.basename(os.path.abspath(run_folder.rstrip("/")))
        try:
            datetime.date.fromisoformat(base)
            run_date = base
        except ValueError:
            run_date = None
    return build_cap_report(slips, booking=booking, codes=codes,
                            run_date=run_date)


def write_cap_report_atomic(path, report):
    """Write the report as JSON, atomically (temp file + fsync +
    os.replace, the same pattern run_checklist.atomic_write_json
    uses). A non-regular existing destination (e.g. a device node) is
    refused, never replaced. On failure the temp file is removed and
    any pre-existing destination is preserved."""
    if os.path.lexists(path) and not os.path.isfile(path):
        raise ValueError(
            "refusing to replace a non-regular file: %s" % (path,))
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".cap-report-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _count_text(value):
    """A count for the text summary: an int prints as-is, ``None``
    prints as ``?``."""
    return str(value) if value is not None else "?"


def render_cap_report_text(report):
    """Plain-text summary, for the run log or a delivery message. Every
    line is branched on the slip's own status — a mismatched, partial
    or unbooked slip is never labelled "ok". Every figure comes from
    ``report``."""
    lines = [
        "Cap enforcement (internal ceiling %d, site cap %d): %d slips, "
        "%d legs total." % (report["internal_ceiling"], report["site_cap"],
                            report["totals"]["slips"],
                            report["totals"]["legs"]),
    ]
    for entry in report["slips"]:
        code_suffix = (" — %s" % entry["code"]) if entry["code"] else ""
        if entry["status"] == "empty":
            lines.append("%s: 0 legs (empty slip)%s."
                         % (entry["category"], code_suffix))
        elif entry["split_required"]:
            lines.append(
                "%s: %d legs — over the %d-leg ceiling (and %s the %d-leg "
                "site cap as a single code); split into %d parts: %s%s."
                % (entry["category"], entry["leg_count"],
                   report["internal_ceiling"],
                   "over" if not entry["within_site_cap"] else "within",
                   report["site_cap"], entry["parts"],
                   "+".join(str(p) for p in entry["part_leg_counts"]),
                   code_suffix))
        elif entry["status"] == "booking_mismatch":
            lines.append(
                "%s: %d legs — booking mismatch: booked %s, requested %s "
                "against %d slip legs%s."
                % (entry["category"], entry["leg_count"],
                   _count_text(entry["booked_leg_count"]),
                   _count_text(entry["requested_leg_count"]),
                   entry["leg_count"], code_suffix))
        elif entry["booking_status"] == "unbooked":
            lines.append("%s: %d legs, ok — not booked yet%s."
                         % (entry["category"], entry["leg_count"],
                            code_suffix))
        elif entry["booking_status"] == "partial":
            lines.append("%s: %d legs, ok — booking record has no counts "
                         "to check%s."
                         % (entry["category"], entry["leg_count"],
                            code_suffix))
        else:
            at_ceiling = " (at ceiling)" \
                if entry["leg_count"] == report["internal_ceiling"] else ""
            lines.append("%s: %d legs, ok%s%s."
                         % (entry["category"], entry["leg_count"],
                            at_ceiling, code_suffix))
    if report["totals"]["splits_required"]:
        lines.append("%d slip(s) require splitting."
                     % report["totals"]["splits_required"])
    else:
        lines.append("No splits required.")
    if report["totals"]["booking_mismatches"]:
        lines.append("%d slip(s) disagree with the booking file."
                     % report["totals"]["booking_mismatches"])
    if report["totals"]["unbooked_slips"]:
        lines.append("%d slip(s) have no booking record."
                     % report["totals"]["unbooked_slips"])
    if report.get("unknown_booking_categories"):
        lines.append("Booking rows with no matching slip: %s."
                     % ", ".join(report["unknown_booking_categories"]))
    if report.get("unknown_codes_categories"):
        lines.append("Codes rows with no matching slip: %s."
                     % ", ".join(report["unknown_codes_categories"]))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build the slip-cap enforcement report for one run.")
    parser.add_argument("run_folder", help="run folder (e.g. daily-runs/2026-12-01)")
    parser.add_argument("--slips", required=True,
                        help="slips file name inside the run folder")
    parser.add_argument("--booking", default=None,
                        help="booking file name inside the run folder")
    parser.add_argument("--codes", default=None,
                        help="codes file name inside the run folder")
    parser.add_argument("--out", default=None,
                        help="output JSON path (default: stdout)")
    parser.add_argument("--run-date", default=None,
                        help="run date YYYY-MM-DD (default: folder basename)")
    args = parser.parse_args(argv)
    try:
        report = build_cap_report_from_files(
            args.run_folder, args.slips, args.booking, args.codes,
            args.run_date)
    except Exception as exc:  # input errors exit 2, never a traceback
        print("cap_reports: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 2
    if args.out is not None:
        try:
            write_cap_report_atomic(args.out, report)
        except Exception as exc:  # never a traceback for a bad --out
            print("cap_reports: %s: %s" % (type(exc).__name__, exc),
                  file=sys.stderr)
            return 2
    else:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    print(render_cap_report_text(report), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
