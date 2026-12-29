"""Final-artefact acceptance gate for a board that claims to be proper.

The older acceptance runner proves the suite, validator, mutants and
checklist can run. It treats booking, codes, report and delivery as
optional or advisory, so the failures of 23 and 24 Dec 2026 could pass
around it: a report built before booking, a trimmed Lottery code,
unknown booking categories, a below-half named slip, three-odds legs
removed by booking backfill, and no exact-head suite binding.

This gate judges only final artefacts. It never changes a pick, pads a
slip, weakens a floor or invents missing evidence. A missing required
artefact is a failure at the stage that claims it exists.
"""
import argparse
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone

import arbiter_signed_final_proof
import empty_majority_gate
import market_register

# Below-half suppression is Peter's named-slip rule only. It must
# never widen to 3 odds, Double Pick, Steady 5 or Enhanced.
BELOW_HALF_TARGETS = {"bold_10": 10.0, "bold_20": 20.0,
                      "long_50": 50.0, "long_100": 100.0}
CHOSEN_ENGINES = ("goat", "oracle")
ODDS_PROVENANCE_KEYS = ("odds_retrieved_at", "odds_snapshot_id",
                        "snapshot_id", "odds_source",
                        "odds_provenance")
SUPPORT_LABELS = (
    "audit_not_supported", "audit_weakly_supported",
    "weakly_supported", "unverifiable", "audit_unverifiable",
)


def _find_generation_conflict(value, path="document"):
    """First truthy generation_conflict anywhere inside a record."""
    stack = [(value, path)]
    while stack:
        current, current_path = stack.pop()
        if isinstance(current, dict):
            conflict = current.get("generation_conflict")
            if conflict:
                return "%s.generation_conflict: %s" % (
                    current_path, conflict)
            for key in sorted(current, key=str, reverse=True):
                stack.append((current[key],
                              "%s.%s" % (current_path, key)))
        elif isinstance(current, (list, tuple)):
            for index in range(len(current) - 1, -1, -1):
                stack.append((current[index],
                              "%s[%d]" % (current_path, index)))
    return None


def _rows(doc, key):
    value = (doc or {}).get(key) or []
    if isinstance(value, dict):
        return [dict(v or {}, category=k) for k, v in value.items()]
    return [v for v in value if isinstance(v, dict)]


_NON_CODE_FIELDS = {
    "category", "display_name", "reason", "status", "eventid",
    "event_id", "market", "outcome", "specifier", "bound_market",
    "bound_specifier", "bound_outcome", "name", "note", "text",
    "reissued_code", "new_code", "verified", "legs", "booked_legs"}


def _split_code_value(value):
    """Codes from one value in any stored shape.

    Plain and comma joined strings, list values and dictionary
    values carrying a code field split to the same parts, matching
    slip_builder.code_parts.
    """
    if isinstance(value, dict):
        return _split_code_value(value.get("code"))
    if isinstance(value, (list, tuple)):
        found = []
        for item in value:
            found.extend(_split_code_value(item))
        return found
    return [part.strip().upper()
            for part in str(value or "").split(",") if part.strip()]


def _declared_codes(value):
    """Code strings from a cancelled-code declaration, precise only.

    Plain and comma joined strings, structured rows with a code or
    old_code field, category-to-code map values, and code-as-key
    rows whose value says cancelled in any shape count. Nested leg
    fields and other named data are never codes.
    """
    found = []

    def add(code):
        for part in _split_code_value(code):
            if part not in found:
                found.append(part)

    def walk(item, depth=0):
        if depth > 12:
            return
        if isinstance(item, str):
            add(item)
        elif isinstance(item, dict):
            if item.get("code") or item.get("old_code"):
                add(item.get("code") or item.get("old_code"))
                return
            for key, nested in item.items():
                key_text = str(key)
                if re.fullmatch(r"[A-Za-z0-9]{5,10}", key_text) and (
                        nested is True
                        or (isinstance(nested, str) and nested.strip(
                        ).lower() in ("cancelled", "canceled",
                                      "superseded"))
                        or (isinstance(nested, dict) and (
                            nested.get("cancelled")
                            or str(nested.get("status") or ""
                                   ).strip().lower() in (
                                       "cancelled", "canceled",
                                       "superseded")))):
                    add(key_text)
                elif isinstance(nested, str):
                    if key_text.lower() not in _NON_CODE_FIELDS and all(
                            re.fullmatch(r"[A-Za-z0-9]{5,10}", part)
                            for part in _split_code_value(nested)):
                        add(nested)
                elif isinstance(nested, (dict, list, tuple)):
                    if key_text.lower() not in _NON_CODE_FIELDS:
                        walk(nested, depth + 1)
        elif isinstance(item, (list, tuple)):
            for nested in item:
                walk(nested, depth + 1)

    walk(value)
    return found


def _cancelled_declared(delivery, codes, booking):
    """Every cancelled code declared anywhere in the artefacts."""
    found = []

    def add_all(codes_found):
        for code in codes_found:
            if code not in found:
                found.append(code)

    for doc in (delivery, codes, booking):
        if not isinstance(doc, dict):
            continue
        for key in ("cancelled_codes", "superseded_codes"):
            add_all(_declared_codes(doc.get(key)))
        supersedes = doc.get("supersedes")
        if isinstance(supersedes, str):
            add_all(re.findall(r"\b[A-Z0-9]{6}\b", supersedes))
        elif supersedes is not None:
            add_all(_declared_codes(supersedes))
    for doc in (codes, booking):
        if not isinstance(doc, dict):
            continue
        slips = doc.get("slips") or []
        if isinstance(slips, dict):
            slips = [v for v in slips.values() if isinstance(v, dict)]
        for entry in slips:
            if not isinstance(entry, dict):
                continue
            for key in ("cancelled_codes", "superseded",
                        "superseded_entry", "superseded_entries"):
                add_all(_declared_codes(entry.get(key)))
            if entry.get("cancelled") or str(
                    entry.get("status") or "").strip().lower() in (
                    "cancelled", "canceled", "superseded"):
                add_all(_split_code_value(entry.get("code")))
    return found


def _cancelled_legs(delivery, codes, booking):
    """Leg sets declared with cancelled codes, by folded code."""
    legs_by_code = {}

    def scan(value, depth=0):
        if depth > 12:
            return
        if isinstance(value, dict):
            code = value.get("code") or value.get("old_code")
            legs = value.get("legs") or value.get("booked_legs")
            if code and isinstance(legs, list) and legs:
                for part in _split_code_value(code):
                    legs_by_code.setdefault(part.upper(), legs)
            for key, nested in value.items():
                if str(key).lower() not in ("legs", "booked_legs"):
                    scan(nested, depth + 1)
        elif isinstance(value, (list, tuple)):
            for nested in value:
                scan(nested, depth + 1)

    for doc in (delivery, codes, booking):
        scan(doc)
    return legs_by_code


def _cancelled_categories(delivery, codes, booking):
    """Declared category by folded cancelled code."""
    found = {}

    def scan(value, depth=0):
        if depth > 12:
            return
        if isinstance(value, dict):
            code = value.get("code") or value.get("old_code")
            category = value.get("category") or value.get(
                "display_name")
            if code and category:
                for part in _split_code_value(code):
                    found.setdefault(part.upper(), category)
            for key, nested in value.items():
                if str(key).lower() not in ("legs", "booked_legs"):
                    scan(nested, depth + 1)
        elif isinstance(value, (list, tuple)):
            for nested in value:
                scan(nested, depth + 1)

    for doc in (delivery, codes, booking):
        scan(doc)
    return found


def _presented_codes(text):
    """Codes presented for use: load links and copy controls."""
    found = set()
    for pattern in (r"shareCode=([A-Za-z0-9]+)",
                    r"data-(?:copy|code)=[\"']([A-Za-z0-9]+)[\"']",
                    r"copy[^<]{0,40}?\bcode\s+([A-Z0-9]{5,10})\b"):
        for match in re.findall(pattern, str(text or ""), re.I):
            found.add(match.upper())
    return found


def _current_codes(codes, delivery, entries):
    """Every code presented as current, folded, comma parts split."""
    found = set()

    def add(value):
        for part in _split_code_value(value):
            found.add(part.upper())

    for _name, entry in entries:
        add(entry.get("code"))
    if isinstance(codes, dict):
        # Root level map shape: the report falls back to the whole
        # document as the codes map, so string values outside the
        # declaration keys are current code presentations.
        for key, value in codes.items():
            if key in ("cancelled_codes", "superseded_codes",
                       "reissued_codes", "slips", "codes",
                       "supersedes"):
                continue
            if isinstance(value, str):
                add(value)
        codes_map = codes.get("codes")
        if isinstance(codes_map, dict):
            for value in codes_map.values():
                if isinstance(value, dict):
                    if str(value.get("status") or "").strip(
                    ).lower() not in ("cancelled", "canceled",
                                      "superseded"):
                        add(value.get("code"))
                else:
                    add(value)
        slips = codes.get("slips") or []
        if isinstance(slips, dict):
            slips = [v for v in slips.values() if isinstance(v, dict)]
        for entry in slips:
            if isinstance(entry, dict) and not entry.get(
                    "cancelled") and str(
                    entry.get("status") or "").strip().lower() not in (
                    "cancelled", "canceled", "superseded"):
                add(entry.get("code"))
    if isinstance(delivery, dict):
        for receipt in delivery.get("receipts") or []:
            if isinstance(receipt, dict):
                add(receipt.get("code"))
    return found


def _booking_entries(doc):
    slips = (doc or {}).get("slips") or {}
    if isinstance(slips, dict):
        return [(str(k), v) for k, v in slips.items()
                if isinstance(v, dict)]
    return [(str(v.get("name") or i), v)
            for i, v in enumerate(slips) if isinstance(v, dict)]


def _category(name, entry):
    category = str((entry or {}).get("category") or "").strip()
    if not category:
        category = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    category = re.sub(r"_part\d+$", "", category)
    indexed = re.sub(r"_\d+$", "", category)
    if indexed in empty_majority_gate.ACTIVE_CATEGORIES:
        return indexed
    return category


def _product_category(name, entry):
    """Product identity for duplicate code detection.

    Family counting collapses singles_basket_01 and
    singles_basket_02 to singles_basket. Duplicate detection must
    not: each numbered single is its own product and its own
    category claim. An explicit numbered category wins, then a
    numeric singles_index, then slip_id, name and display number.
    """
    entry = entry or {}
    category = str(entry.get("category") or "").strip()
    explicit = re.fullmatch(r"singles_basket_(\d+)", category)
    if explicit:
        return "singles_basket_%02d" % int(explicit.group(1))
    values = (category, name, entry.get("display_name"))
    normalised = [
        re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")
        for value in values]
    if category and not normalised[0].startswith("singles_basket"):
        return _category(name, entry)
    if category == "singles_basket" or any(
            value.startswith("singles_basket") for value in normalised):
        index = entry.get("singles_index")
        if isinstance(index, str) and index.strip().isdigit():
            index = int(index.strip())
        if not isinstance(index, int) or isinstance(index, bool):
            index = None
            for value in (entry.get("slip_id"), name,
                          entry.get("display_name"), category):
                match = re.search(r"(\d+)\s*$", str(value or ""))
                if match:
                    index = int(match.group(1))
                    break
        if index:
            return "singles_basket_%02d" % index
        return "singles_basket"
    return _category(name, entry)


def _leg_identity(leg):
    return (
        str(leg.get("eventId") or leg.get("event_id") or ""),
        str(leg.get("bound_market") or leg.get("market") or ""),
        leg.get("bound_specifier", leg.get("specifier")),
        str(leg.get("bound_outcome") or leg.get("outcome") or ""),
    )


def _canonical_specifier(specifier):
    """Canonical specifier: pair order and numeric spelling folded.

    total=2.50 and total=2.5 are one identity. A missing specifier
    stays None so absence is never read as an empty specifier."""
    if specifier is None:
        return None
    text = str(specifier).strip()
    if not text:
        return ""
    pairs = []
    for part in re.split(r"[&;]", text):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            value = value.strip()
            try:
                number = float(value)
            except ValueError:
                pass
            else:
                value = ("%g" % number)
            pairs.append("%s=%s" % (key.strip().lower(), value))
        else:
            pairs.append(part.lower())
    return "&".join(sorted(pairs))


def _canonical_market(market, specifier):
    """Display-canonical market name for identity comparison.

    The raw template Both Halves Under X.5 with specifier total=1.5
    is the same market as Both Halves Under 1.5. The line comes
    only from the specifier, never invented."""
    name = " ".join(str(market or "").split())
    match = re.search(r"total=([0-9]+(?:\.[0-9]+)?)",
                      str(specifier or ""))
    if match and "x.5" in name.lower():
        line = "%g" % float(match.group(1))
        name = re.sub(r"X\.5", line, name, flags=re.I)
    return name.lower()


def _canonical_identity(leg):
    _event, market, specifier, outcome = _leg_identity(leg)
    return (_canonical_market(market, specifier),
            _canonical_specifier(specifier),
            str(outcome or "").strip().lower())


def _banned_leg(leg):
    """Shared classifier only, no local copy to drift.

    Both Halves Under 1.5 Yes is banned and No is allowed (Peter,
    24 Dec 2026). GG-No and Under direction stay banned."""
    _event, market, _specifier, outcome = _leg_identity(leg)
    family = leg.get("family") or leg.get("market_family")
    if market_register.is_under_direction(market, outcome, family):
        return "banned direction (%s %s)" % (market, outcome)
    return None


def _support_counts(slips_doc):
    counts = Counter()
    total = 0
    for slip in _rows(slips_doc, "slips"):
        for leg in slip.get("legs") or []:
            if not isinstance(leg, dict):
                continue
            total += 1
            labels = []
            for key in ("gate_labels", "labels", "speculative_labels"):
                value = leg.get(key) or []
                labels.extend(value if isinstance(value, list) else [value])
            for key in ("evidence_verdict",
                        "evidence_audit_accepted_verdict"):
                if leg.get(key):
                    labels.append(leg[key])
            text = " ".join(str(x).lower() for x in labels)
            for label in SUPPORT_LABELS:
                if label in text:
                    counts[label] += 1
    return total, dict(counts)


GENERATION_KEYS = ("generation_id", "board_generation_id",
                   "artefact_generation_id", "artifact_generation_id")
TIME_KEYS = ("generated_at_wat", "generated_at_utc", "generated_at",
             "recorded_at_utc", "recorded_at", "created_at")


def _generation_id(doc):
    if not isinstance(doc, dict):
        return None
    values = []
    for key in GENERATION_KEYS:
        value = doc.get(key)
        if value not in (None, ""):
            values.append(str(value))
    if len(set(values)) > 1:
        return "conflicting:" + ",".join(sorted(set(values)))
    return values[0] if values else None


def _report_generation_id(report_html):
    """Machine readable generation identity from report HTML."""
    text = str(report_html or "")
    patterns = (
        r'<meta[^>]+name=["\']board-generation-id["\'][^>]+'
        r'content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+'
        r'name=["\']board-generation-id["\']',
        r'data-board-generation-id=["\']([^"\']+)["\']',
    )
    values = []
    for pattern in patterns:
        values.extend(re.findall(pattern, text, flags=re.I))
    values = [value.strip() for value in values if value.strip()]
    if len(set(values)) > 1:
        return "conflicting:" + ",".join(sorted(set(values)))
    return values[0] if values else None


def _artefact_time(doc):
    if not isinstance(doc, dict):
        return None
    for key in TIME_KEYS:
        value = doc.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            parsed = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    return None


def _leg_set_key(legs):
    rows = [leg for leg in legs or [] if isinstance(leg, dict)]
    if not rows or len(rows) != len(legs or []):
        return None
    return Counter((_leg_identity(leg)[0],) + _canonical_identity(leg)
                   for leg in rows)


def assess_final_board(*, verdicts=None, slips=None, booking=None,
                       codes=None, report_html="", checklist=None,
                       release_gate=None, arbiter=None, suite=None,
                       enrichment=None, delivery=None, scoring=None,
                       stage="pre_delivery", file_times=None,
                       expected_head=None, signed_final_proof=None,
                       require_signed_final_proof=False, board_data=None,
                       expected_board_date=None,
                       expected_generation_id=None,
                       executing_dirty_diff_sha256=None):
    """Return passed, failures, warnings, metrics and stage matrix.

    stage is pre_delivery, delivered or scored. Later stages require
    every earlier proof plus their own receipts or settlement record.
    """
    failures, warnings = [], []
    matrix = {}

    def fail(stage_name, message):
        failures.append("%s: %s" % (stage_name, message))
        matrix[stage_name] = "FAIL"

    def ok(stage_name):
        matrix.setdefault(stage_name, "PASS")

    for artefact_name, artefact in (
            ("booking", booking), ("codes", codes),
            ("delivery", delivery)):
        if artefact is not None and not isinstance(artefact, dict):
            fail("artefacts",
                 "%s artefact is a %s, not an object; its codes "
                 "cannot be proven" % (artefact_name,
                                       type(artefact).__name__))
    if not isinstance(booking, dict):
        booking = {}
    if not isinstance(codes, dict):
        codes = {}
    if not isinstance(delivery, dict):
        delivery = {}

    required = {
        "acquisition": verdicts, "arbiter": arbiter, "slips": slips,
        "validator_checklist": checklist, "release": release_gate,
        "booking_reload": booking, "codes": codes,
        "report": report_html, "suite": suite,
    }
    for name, value in required.items():
        if value in (None, "", {}, []):
            fail(name, "required final artefact is missing")
        else:
            ok(name)
    if failures and verdicts is None:
        return {"passed": False, "failures": failures,
                "warnings": warnings, "metrics": {}, "matrix": matrix}

    artefact_docs = {
        "verdicts": verdicts, "arbiter": arbiter, "slips": slips,
        "booking": booking, "codes": codes, "checklist": checklist,
        "release": release_gate, "suite": suite, "delivery": delivery,
        "enrichment": enrichment, "scoring": scoring,
    }
    generation_ids = {}
    generation_conflicts = []
    for name, doc in artefact_docs.items():
        if _find_generation_conflict(doc, name):
            generation_conflicts.append(name)
        value = _generation_id(doc)
        if value:
            generation_ids[name] = value
    if generation_conflicts:
        fail("artefacts",
             "generation conflict is recorded in %s; a conflicted "
             "artefact cannot prove one board generation"
             % ", ".join(sorted(generation_conflicts)))
    report_generation = _report_generation_id(report_html)
    if report_generation:
        generation_ids["report"] = report_generation
    generation_required = [
        "verdicts", "arbiter", "slips", "booking", "codes",
        "checklist", "release", "report", "suite", "enrichment"]
    if stage in ("delivered", "scored") or (
            isinstance(delivery, dict) and delivery.get("receipts")):
        generation_required.append("delivery")
    if len(set(generation_ids.values())) > 1:
        fail("artefacts",
             "generation identity mismatch across final artefacts: %s; "
             "refresh every artefact from one board generation"
             % ", ".join("%s=%s" % item
                         for item in sorted(generation_ids.items())))
    elif not generation_ids:
        warnings.append(
            "generation identity is absent from final artefacts; "
            "freshness is time evidence only and generation "
            "identity is not proven")
    elif generation_ids:
        missing_generation = [name for name in generation_required
                              if name not in generation_ids]
        if missing_generation:
            fail("artefacts",
                 "generation identity is absent from %s beside "
                 "stamped final artefacts; a partly stamped board "
                 "cannot prove one board generation"
                 % ", ".join(missing_generation))
    artefact_times = {}
    for name, doc in artefact_docs.items():
        candidates = []
        file_value = (file_times or {}).get(name)
        if isinstance(file_value, (int, float)):
            candidates.append(float(file_value))
        embedded_value = _artefact_time(doc)
        if isinstance(embedded_value, (int, float)):
            candidates.append(float(embedded_value))
        if candidates:
            # A copied stale artefact must not look fresh from its
            # new file time. Freshness uses the earlier evidence.
            artefact_times[name] = min(candidates)
    if (file_times or {}).get("report") is not None:
        artefact_times["report"] = float(file_times["report"])
    delivery_times = []
    for receipt in (delivery or {}).get("receipts") or []:
        if isinstance(receipt, dict) and receipt.get("sent_at"):
            value = _artefact_time({"generated_at": receipt["sent_at"]})
            if value is not None:
                delivery_times.append(value)
    if delivery_times:
        # Receipt sent times are the delivery evidence. A copied
        # receipts file with a fresh file time cannot make an old
        # delivery look like the latest generation.
        artefact_times["delivery"] = max(delivery_times)

    def older_than(name, later_names):
        value = artefact_times.get(name)
        if value is None:
            return []
        return [later for later in later_names
                if artefact_times.get(later) is not None
                and artefact_times[later] > value + 1]

    arbiter_later = older_than(
        "arbiter", ("booking", "codes", "checklist", "report",
                    "delivery"))
    release_later = older_than(
        "release", ("booking", "codes", "checklist", "report",
                    "delivery"))
    if artefact_times.get("slips") is not None and \
            artefact_times.get("arbiter") is not None and \
            artefact_times["slips"] + 1 < artefact_times["arbiter"] and \
            len(set(generation_ids.values())) != 1:
        fail("slips",
             "stale slips artefact predates the Arbiter record; "
             "rebuild slips from the current Arbiter generation")
    if (release_gate or {}).get("passed") is True and older_than(
            "release", ("slips", "booking", "codes", "checklist")):
        fail("release",
             "stale passed release gate predates %s; rerun the "
             "release gate for the current board generation"
             % ", ".join(older_than(
                 "release", ("slips", "booking", "codes",
                             "checklist"))))
    if older_than("checklist", ("booking", "codes")):
        fail("validator_checklist",
             "stale checklist predates %s; rerun validator and "
             "checklist for the current board generation"
             % ", ".join(older_than("checklist",
                                    ("booking", "codes"))))

    verdict_rows = _rows(verdicts, "verdicts")
    universe = [str(x) for x in
                (verdicts or {}).get("fixture_universe_event_ids") or []]
    verdict_ids = [str(r.get("eventId") or r.get("event_id") or "")
                   for r in verdict_rows]
    selections = [r for r in verdict_rows
                  if str(r.get("verdict") or "").upper() == "SELECTION"]
    no_bets = [r for r in verdict_rows
               if str(r.get("verdict") or "").upper() != "SELECTION"]
    if len(verdict_ids) != len(set(verdict_ids)) or "" in verdict_ids:
        fail("acquisition", "verdict fixture identities are missing or duplicated")
    if universe and set(universe) != set(verdict_ids):
        fail("acquisition",
             "fixture universe count %d does not reconcile with %d verdicts"
             % (len(universe), len(verdict_rows)))
    if len(selections) + len(no_bets) != len(verdict_rows):
        fail("acquisition", "selection and No bet counts do not reconcile")

    summary = (arbiter or {}).get("summary") or {}
    final_picks = _rows(arbiter, "final_picks")
    chosen = summary.get("chosen")
    if chosen is not None and chosen != len(final_picks):
        fail("arbiter", "chosen count %r does not equal %d final picks"
             % (chosen, len(final_picks)))
    engine_sum = (summary.get("chosen_goat") or 0) + \
        (summary.get("chosen_oracle") or 0)
    if chosen is not None and engine_sum != chosen:
        fail("arbiter", "GOAT plus Oracle choices do not equal chosen count")
    if summary.get("reject_both"):
        fail("arbiter", "Arbiter rejected both engines on %s fixture(s)"
             % summary["reject_both"])
    summary_withheld = summary.get("withheld")
    if isinstance(summary_withheld, bool) and \
            summary_withheld != bool((arbiter or {}).get("withheld")):
        fail("arbiter",
             "Arbiter withheld state is inconsistent: record says "
             "%r and summary says %r"
             % ((arbiter or {}).get("withheld"), summary_withheld))
    if (arbiter or {}).get("withheld") or \
            (arbiter or {}).get("booking_allowed") is not True:
        if arbiter_later:
            fail("arbiter",
                 "stale withheld Arbiter record predates %s; "
                 "refresh the Arbiter record for the current board "
                 "generation before acceptance"
                 % ", ".join(arbiter_later))
        else:
            fail("arbiter",
                 "Arbiter record is withheld or booking is not allowed")
    if not (verdicts or {}).get("arbiter_promoted"):
        fail("arbiter", "canonical verdicts do not carry Arbiter promotion")
    final_by_event = {}
    for pick in final_picks:
        event = str(pick.get("event_id") or pick.get("eventId") or "")
        if event in final_by_event:
            fail("arbiter", "duplicate Arbiter final for %s" % event)
        final_by_event[event] = pick
        if not event or not str(pick.get("market") or "").strip() \
                or not str(pick.get("outcome") or "").strip():
            fail("arbiter",
                 "Arbiter final for %s lacks event, market or outcome"
                 % (event or "unknown fixture"))
        if "specifier" not in pick and "bound_specifier" not in pick:
            fail("arbiter",
                 "Arbiter final for %s carries no specifier; market "
                 "identity is incomplete" % event)
        elif "x.5" in str(pick.get("market") or "").lower() and \
                "total=" not in str(pick.get("specifier") or ""):
            fail("arbiter",
                 "Arbiter final for %s is an X.5 template with no "
                 "total line in its specifier" % event)
        if str(pick.get("chosen_engine") or "").lower() \
                not in CHOSEN_ENGINES:
            fail("arbiter",
                 "Arbiter final for %s names no lawful chosen engine "
                 "(GOAT or Oracle)" % event)
        pick_odds = pick.get("odds", pick.get("bound_odds"))
        if not isinstance(pick_odds, (int, float)) or pick_odds <= 1:
            fail("arbiter",
                 "Arbiter final for %s carries no lawful odds" % event)
        provenance = [pick.get(k) for k in ODDS_PROVENANCE_KEYS]
        record_provenance = [(arbiter or {}).get(k)
                             for k in ODDS_PROVENANCE_KEYS]
        record_provenance += [summary.get(k)
                              for k in ODDS_PROVENANCE_KEYS]
        if not any(provenance) and not any(record_provenance):
            fail("arbiter",
                 "Arbiter final for %s carries no odds provenance "
                 "(retrieval time or snapshot)" % event)
        banned = _banned_leg(pick)
        if banned:
            fail("arbiter", "banned final leg (%s) for %s" % (banned, event))
    for row in selections:
        event = str(row.get("eventId") or row.get("event_id") or "")
        pick = final_by_event.get(event)
        if pick and _canonical_identity(pick) != _canonical_identity(row):
            fail("verifier",
                 "shipped selection differs from locked Arbiter final for %s"
                 % event)
    verifier = (checklist or {}).get("verifier_result")
    if verifier and "PASS" not in str(verifier):
        fail("verifier", "verifier result is %r, not a labelled pass" % verifier)
    if summary.get("deterministic_fallbacks"):
        disclosure = str(report_html or "").lower()
        if "deterministic fallback" not in disclosure \
                and "judge unavailable" not in disclosure:
            fail("arbiter",
                 "deterministic fallback ran but the report does not disclose it")
        else:
            warnings.append(
                "Arbiter used deterministic fallback on %s fixture(s); "
                "model fact-check proof is not claimed"
                % summary["deterministic_fallbacks"])

    slip_rows = _rows(slips, "slips")
    slip_categories = [_category(r.get("name"), r) for r in slip_rows]
    if len(slip_rows) != len(empty_majority_gate.ACTIVE_CATEGORIES) \
            or set(slip_categories) != set(empty_majority_gate.ACTIVE_CATEGORIES):
        fail("slips",
             "slip categories are not exactly the active twenty-six: %s"
             % sorted(slip_categories))
    if len(slip_categories) != len(set(slip_categories)):
        fail("slips", "duplicate slip category rows are present")
    for slip in slip_rows:
        for leg in slip.get("legs") or []:
            if isinstance(leg, dict) and _banned_leg(leg):
                fail("slips", "banned leg in %s: %s %s"
                     % (_category(slip.get("name"), slip),
                        _leg_identity(leg)[1], _leg_identity(leg)[3]))
        if not slip.get("legs") and not (
                slip.get("empty_reason") or slip.get("note")):
            fail("slips", "empty %s slip has no plain reason"
                 % _category(slip.get("name"), slip))

    if (checklist or {}).get("validator_exit") != 0:
        fail("validator_checklist", "validator exit is not zero")
    final_gate = (checklist or {}).get("final_gate") or {}
    if final_gate.get("blocked"):
        fail("validator_checklist", "final checklist gate is blocked")
    for item in (checklist or {}).get("items") or []:
        if not isinstance(item, dict) or item.get("status") != "FAIL":
            continue
        if item.get("blocking") is True or item.get("id") not in (
                final_gate.get("nonblocking_fails") or []):
            fail("validator_checklist",
                 "blocking checklist failure %s remains" % item.get("id"))
    if (release_gate or {}).get("passed") is not True \
            or (release_gate or {}).get("withheld"):
        if release_later:
            fail("release",
                 "stale failed release gate predates %s; rerun "
                 "the release gate for the current board generation"
                 % ", ".join(release_later))
        else:
            fail("release", "release gate did not pass cleanly")

    if (suite or {}).get("status") != "PASS" \
            or (suite or {}).get("exit_code") != 0:
        fail("suite", "recorded suite is not a clean pass")
    suite_head = (suite or {}).get("repo_head")
    if suite_head is not None:
        suite_head = str(suite_head).strip().lower()
    expected = str(expected_head or "").strip().lower()
    if not suite_head:
        fail("suite",
             "suite record carries no repo_head; suite proof is "
             "not bound to an exact code head")
    elif not re.fullmatch(r"[0-9a-f]{40}", suite_head):
        fail("suite",
             "suite repo_head %s is not a full exact code head"
             % suite_head)
    if not expected:
        fail("suite",
             "expected executing head is absent; suite repo_head "
             "cannot be bound to the executing code")
    elif not re.fullmatch(r"[0-9a-f]{40}", expected):
        fail("suite",
             "expected executing head %s is not a full exact code "
             "head" % expected)
    elif suite_head and suite_head != expected:
        fail("suite",
             "suite head %s does not equal executing head %s"
             % (suite_head, expected))
    if executing_dirty_diff_sha256 and str(
            (suite or {}).get("dirty_diff_sha256") or "") != str(
            executing_dirty_diff_sha256):
        fail("suite",
             "executing tree is dirty and the suite record does "
             "not carry the exact dirty diff hash; suite proof is "
             "bound to the base commit, not the executing code")

    entries = _booking_entries(booking)
    coded_categories = set()
    code_owners = {}
    shared_identical_codes = []
    canonical_alias_codes = []
    duplicate_code_claims = []
    alias_entry_ids = set()
    alias_categories = set()
    unique_booked = set()

    # One code may carry one category claim only. Identical booked
    # leg sets do not create a second claim. The lawful shapes are
    # one canonical category plus explicit alias disclosure, where
    # the alias is not counted as a coded category, or a distinct
    # lawful leg set with its own code. This is the 24 December 2026
    # L5TVY8 and GQBNX4 defect: booking drops made categories
    # converge, the share service returned the same code, and both
    # categories were presented as separate coded proof.
    code_groups = {}
    for name, entry in entries:
        category = _product_category(name, entry)
        legs = [x for x in entry.get("booked_legs") or []
                if isinstance(x, dict)]
        for part in _split_code_value(entry.get("code")):
            code_groups.setdefault(part, []).append({
                "name": name, "entry": entry, "category": category,
                "legs": legs, "leg_key": _leg_set_key(legs),
            })
            code_owners.setdefault(part, (category, _leg_set_key(legs)))
    for part, group in code_groups.items():
        categories = []
        for row in group:
            if row["category"] not in categories:
                categories.append(row["category"])
        if len(categories) < 2:
            continue
        leg_keys = [row["leg_key"] for row in group]
        identical = bool(leg_keys) and leg_keys[0] is not None and all(
            key == leg_keys[0] for key in leg_keys)
        claims = []
        aliases = []
        for row in group:
            alias_of = row["entry"].get("alias_of")
            alias_category = (_product_category(str(alias_of), {})
                              if alias_of else None)
            if alias_category and alias_category != row["category"]:
                row["alias_of_category"] = alias_category
                aliases.append(row)
            else:
                claims.append(row)
        claim_categories = []
        for row in claims:
            if row["category"] not in claim_categories:
                claim_categories.append(row["category"])
        valid_alias = False
        if identical and len(claim_categories) == 1 and aliases:
            canonical = claims[0]
            canonical_category = canonical["category"]
            canonical_entry = canonical["entry"]
            declared_aliases = {
                _product_category(str(value), {})
                for claim in claims
                for value in claim["entry"].get("alias_categories") or []}
            valid_alias = (
                _product_category(str(canonical_entry.get(
                    "canonical_category") or canonical_category), {})
                == canonical_category
                and canonical_entry.get("code_claim") is not False)
            for row in aliases:
                entry = row["entry"]
                disclosure = str(entry.get("alias_disclosure") or "")
                disclosure_lower = disclosure.lower()
                canonical_names = {
                    canonical_category.lower(),
                    str(canonical["name"] or "").lower(),
                    str(canonical_entry.get("display_name") or "").lower(),
                }
                if (row["alias_of_category"] != canonical_category
                        or _product_category(str(entry.get(
                            "canonical_category") or ""), {})
                        != canonical_category
                        or entry.get("code_claim") is not False
                        or row["category"] not in declared_aliases
                        or _split_code_value(entry.get("code")) != [part]
                        or part.lower() not in disclosure_lower
                        or not any(name and name in disclosure_lower
                                   for name in canonical_names)
                        or "not a separate category claim"
                        not in disclosure_lower):
                    valid_alias = False
        if valid_alias:
            canonical = claims[0]
            alias_names = sorted(row["category"] for row in aliases)
            record = {"code": part,
                      "canonical_category": canonical["category"],
                      "alias_categories": alias_names,
                      "categories": sorted(categories)}
            canonical_alias_codes.append(record)
            shared_identical_codes.append(record)
            for row in aliases:
                alias_entry_ids.add(id(row["entry"]))
                alias_categories.add(row["category"])
            warnings.append(
                "code %s has one canonical category claim from %s; "
                "%s is alias disclosure only for the identical leg "
                "set and is not counted as a separate coded category"
                % (part, canonical["category"], ", ".join(alias_names)))
        else:
            duplicate_code_claims.append({
                "code": part, "categories": sorted(categories),
                "identical_leg_sets": identical})
            if identical:
                fail("booking_reload",
                     "duplicate code %s spans %s and %s with "
                     "identical leg sets; never two category claims "
                     "on one code. Keep one canonical category plus "
                     "alias disclosure, or build a distinct lawful "
                     "leg set with its own code"
                     % (part, categories[0], categories[1]))
            else:
                fail("booking_reload",
                     "duplicate code %s spans %s and %s with "
                     "different leg sets; never two category claims "
                     "on one code"
                     % (part, categories[0], categories[1]))
    booking_owner_by_code = {}
    for record in canonical_alias_codes:
        booking_owner_by_code[record["code"]] = (
            record["canonical_category"])
    for part, group in code_groups.items():
        categories = {row["category"] for row in group}
        if part not in booking_owner_by_code and len(categories) == 1:
            booking_owner_by_code[part] = next(iter(categories))

    booked_codes_by_category = {}
    for part, group in code_groups.items():
        for row in group:
            booked_codes_by_category.setdefault(
                row["category"], set()).add(part)
    numbered_booked_codes = set()
    for category, category_codes in booked_codes_by_category.items():
        if category.startswith("singles_basket_"):
            numbered_booked_codes.update(category_codes)
    if numbered_booked_codes:
        booked_codes_by_category["singles_basket"] = (
            numbered_booked_codes)

    def claim_reconciles(part, categories, surface):
        for category in categories:
            booked_codes = booked_codes_by_category.get(category)
            if booked_codes is not None and part not in booked_codes:
                fail("codes",
                     "%s claim for category %s carries code %s, "
                     "not its booked code %s; a stale or extra code "
                     "for a booked category is a second claim"
                     % (surface, category, part,
                        ", ".join(sorted(booked_codes))))
                return False
        owner = booking_owner_by_code.get(part)
        if owner is None:
            return True
        if categories == {owner}:
            return True
        if categories == {"singles_basket"} and owner.startswith(
                "singles_basket_"):
            return True
        fail("codes",
             "%s claim for code %s is %s, not the canonical "
             "booking category %s; never two category claims on "
             "one code across surfaces"
             % (surface, part, ", ".join(sorted(categories)), owner))
        return False

    # The codes map is a presentation claim surface. An alias may
    # be disclosed in booking, report and delivery text, but it
    # must not also sit in the codes map as a second category
    # claim on the canonical code.
    display_to_category = {}
    for row in slip_rows:
        category = _category(row.get("name"), row)
        for key in (row.get("name"), row.get("display_name"),
                    row.get("category")):
            if key:
                display_to_category.setdefault(str(key), category)
    for name, entry in entries:
        category = _product_category(name, entry)
        for key in (name, entry.get("display_name"),
                    entry.get("category")):
            if key:
                display_to_category[str(key)] = category
    codes_slips = (codes or {}).get("slips") or []
    if isinstance(codes_slips, dict):
        codes_slips = list(codes_slips.values())
    for entry in codes_slips:
        if not isinstance(entry, dict):
            continue
        category = _product_category(
            entry.get("display_name") or entry.get("category"), entry)
        for key in (entry.get("display_name"), entry.get("category"),
                    entry.get("name")):
            if key:
                display_to_category[str(key)] = category
    codes_map = (codes or {}).get("codes")
    valid_alias_by_code = {
        record["code"]: record for record in canonical_alias_codes}
    if isinstance(codes_map, dict):
        map_claims = {}
        for display, value in codes_map.items():
            category = display_to_category.get(str(display)) or \
                _product_category(str(display), {})
            def _flatten(item):
                if isinstance(item, (list, tuple)):
                    leaves = []
                    for child in item:
                        leaves.extend(_flatten(child))
                    return leaves
                return [item]

            for value in _flatten(value):
                if isinstance(value, dict):
                    status = str(value.get("status") or "").strip().lower()
                    if status in ("cancelled", "canceled", "superseded"):
                        continue
                    code_value = value.get("code")
                    if status == "alias" or value.get("code_claim") is False:
                        if value.get("code_claim") is True:
                            fail("codes",
                                 "codes map alias %s carries code_claim "
                                 "true; an alias disclosure is not a "
                                 "category claim" % category)
                        for part in _split_code_value(code_value):
                            record = valid_alias_by_code.get(part) or {}
                            disclosure = str(
                                value.get("alias_disclosure") or "").lower()
                            alias_fields = [
                                _product_category(
                                    str(value.get(field)), {})
                                for field in ("alias_of",
                                              "canonical_category")
                                if value.get(field)]
                            if (category not in (
                                    record.get("alias_categories") or [])
                                    or value.get("code_claim") is not False
                                    or not isinstance(
                                        value.get("alias_disclosure"), str)
                                    or not (
                                        value.get("status") in (None, "")
                                        or (isinstance(
                                                value.get("status"), str)
                                            and value.get(
                                                "status").strip().lower()
                                            == "alias"))
                                    or not alias_fields
                                    or any(field != record.get(
                                        "canonical_category")
                                           for field in alias_fields)
                                    or part.lower() not in disclosure
                                    or "not a separate category claim"
                                    not in disclosure):
                                fail("codes",
                                     "codes map alias %s for code %s does "
                                     "not match a proven booking alias "
                                     "disclosure" % (category, part))
                        continue
                    value = code_value
                for part in _split_code_value(value):
                    map_claims.setdefault(part, set()).add(category)
        for part, categories in sorted(map_claims.items()):
            claim_reconciles(part, categories, "codes map")
            if len(categories) > 1:
                duplicate_code_claims.append({
                    "code": part, "categories": sorted(categories),
                    "identical_leg_sets": None,
                    "surface": "codes_map"})
                fail("codes",
                     "duplicate code %s spans %s in the codes map; "
                     "never two category claims on one code. Keep "
                     "the canonical category in the codes map and "
                     "the alias as disclosure only"
                     % (part, " and ".join(sorted(categories))))
    # The codes slips list is also a claim surface. A clean codes
    # map cannot hide two booked category claims in that list.
    codes_slip_claims = {}
    for entry in codes_slips:
        if not isinstance(entry, dict):
            continue
        status = str(entry.get("status") or "").strip().lower()
        if status in ("cancelled", "canceled", "superseded"):
            continue
        category = _product_category(
            entry.get("display_name") or entry.get("category")
            or entry.get("name"), entry)
        for part in _split_code_value(entry.get("code")):
            if entry.get("code_claim") is False or status == "alias":
                if entry.get("code_claim") is True:
                    fail("codes",
                         "codes slips alias %s carries code_claim "
                         "true; an alias disclosure is not a "
                         "category claim" % category)
                record = valid_alias_by_code.get(part) or {}
                disclosure = str(
                    entry.get("alias_disclosure") or "").lower()
                alias_fields = [
                    _product_category(str(entry.get(field)), {})
                    for field in ("alias_of", "canonical_category")
                    if entry.get(field)]
                if (category not in (record.get("alias_categories")
                                     or [])
                        or entry.get("code_claim") is not False
                        or not isinstance(
                            entry.get("alias_disclosure"), str)
                        or not (
                            entry.get("status") in (None, "")
                            or (isinstance(entry.get("status"), str)
                                and entry.get("status").strip().lower()
                                == "alias"))
                        or not alias_fields
                        or any(field != record.get("canonical_category")
                               for field in alias_fields)
                        or part.lower() not in disclosure
                        or "not a separate category claim"
                        not in disclosure):
                    fail("codes",
                         "codes slips alias %s for code %s does not "
                         "match a proven booking alias disclosure"
                         % (category, part))
                continue
            # Every non-cancelled entry carrying a code is a
            # claim unless the proven alias branch above matched.
            # A status word such as verified, confirmed, live or
            # pending cannot hide a second category claim.
            codes_slip_claims.setdefault(part, set()).add(category)
    for part, categories in sorted(codes_slip_claims.items()):
        record = valid_alias_by_code.get(part)
        if len(categories) > 1:
            duplicate_code_claims.append({
                "code": part, "categories": sorted(categories),
                "identical_leg_sets": None,
                "surface": "codes_slips"})
            fail("codes",
                 "duplicate code %s spans %s in the codes slips "
                 "list; never two category claims on one code. "
                 "Keep the canonical category as the only booked "
                 "claim and the alias as disclosure only"
                 % (part, " and ".join(sorted(categories))))
        else:
            claim_reconciles(part, categories, "codes slips list")
    for name, entry in entries:
        category = _category(name, entry)
        if category in empty_majority_gate.RETIRED_CATEGORIES:
            fail("booking_reload", "retired category %s was booked" % category)
        elif category not in empty_majority_gate.ACTIVE_CATEGORIES:
            fail("booking_reload", "unknown category %s was booked" % category)
        legs = [x for x in entry.get("booked_legs") or []
                if isinstance(x, dict)]
        code = str(entry.get("code") or "").strip()
        if not code:
            continue
        if id(entry) not in alias_entry_ids:
            coded_categories.add(category)
        if not legs:
            fail("booking_reload", "%s has a code but no booked legs" % category)
        if entry.get("verified") is not True:
            fail("booking_reload",
                 "%s code is not reload verified" % category)
        detail = " ".join(str(entry.get(k) or "") for k in
                          ("error", "mismatch", "reload_mismatch",
                           "trimmed", "shortfall"))
        if re.search(r"trimmed|mismatch|substitution", detail, re.I):
            fail("booking_reload",
                 "%s reload is trimmed or mismatched: %s" % (category, detail))
        booked_count = entry.get("booked_count", entry.get("booked"))
        if booked_count is not None and booked_count != len(legs):
            fail("booking_reload",
                 "%s booked count %r does not equal %d legs"
                 % (category, booked_count, len(legs)))
        product = 1.0
        for leg in legs:
            event, market, specifier, outcome = _leg_identity(leg)
            if not event or not market or specifier is None or not outcome:
                fail("booking_reload",
                     "%s leg lacks booking identity event/market/specifier/outcome"
                     % category)
            if _banned_leg(leg):
                fail("booking_reload", "banned booked leg in %s" % category)
            unique_booked.add(event)
            odds = leg.get("bound_odds", leg.get("odds"))
            if not isinstance(odds, (int, float)) or odds <= 1:
                fail("booking_reload", "%s leg has no lawful odds" % category)
            else:
                product *= float(odds)
        total = entry.get("totalOdds")
        if not isinstance(total, (int, float)):
            fail("booking_reload", "%s has no numeric total odds" % category)
        else:
            if legs and abs(product - float(total)) > max(0.05, total * 0.02):
                fail("booking_reload",
                     "%s total odds %.2f do not reconcile with leg product %.2f"
                     % (category, total, product))
            target = BELOW_HALF_TARGETS.get(category)
            if (id(entry) not in alias_entry_ids and target
                    and float(total) < target * 0.5):
                fail("postbooking",
                     "%s coded at %.2f, below half its %.0f odds target"
                     % (category, total, target))
    coded_core = coded_categories & set(empty_majority_gate.CORE_CATEGORIES)
    if len(coded_core) < 4:
        fail("postbooking",
             "only %d core categories carry verified codes; floor is four"
             % len(coded_core))
    drops = []
    for doc in (booking, codes):
        drops.extend((doc or {}).get("drops") or [])
    for drop in drops:
        if not isinstance(drop, dict):
            continue
        if str(drop.get("slip") or "").lower() in ("3 odds", "three_odds") \
                and drop.get("reason") == "slip_definition":
            fail("booking_reload",
                 "3 odds legs were removed by booking slip-definition gate; "
                 "bridge-leg handling is not proven")
    three = next((r for r in slip_rows
                  if _category(r.get("name"), r) == "three_odds"), {})
    if "three_odds" not in coded_categories:
        if not (three.get("empty_reason") or three.get("note")):
            fail("slips", "empty 3 odds slip has no honest reason")
        if re.search(r"free trial[^<]{0,80}(code|reveal|available)",
                     str(report_html or ""), re.I):
            fail("report", "empty 3 odds slip still claims Free Trial value")

    times = file_times or {}
    if times.get("report") is not None and times.get("booking") is not None \
            and times["report"] < times["booking"]:
        fail("report", "report was built before booking")
    for code in code_owners:
        if code not in str(report_html or ""):
            fail("report", "booked code %s is absent from the report" % code)
    support_total, support = _support_counts(slips)
    report_l = str(report_html or "").lower()
    if support and "support composition" not in report_l:
        fail("report",
             "support labels exist but support composition is not printed")
    # An explicit negation is the honest disclosure, not the
    # claim. Strip negated mentions before checking, so "this
    # board is not described as verifier-supported" passes and
    # a plain claim still fails (24 Dec 2026).
    report_claims = re.sub(
        r"\bnot\b[^.<]{0,60}?verifier[ -]supported", "", report_l)
    if ("verifier-supported" in report_claims
            or "verifier supported" in report_claims):
        fail("report", "board is described as verifier-supported")

    coverage = (enrichment or {}).get("coverage") or enrichment or {}
    for key, label in (("xg", "expected goals"), ("weather", "weather"),
                       ("football_data", "football-data")):
        value = coverage.get(key)
        if isinstance(value, dict):
            covered, total = value.get("covered"), value.get("total")
        elif isinstance(value, (list, tuple)) and len(value) == 2:
            covered, total = value
        else:
            continue
        if total and covered is not None and covered < total:
            if label not in report_l and "not publicly available" not in report_l \
                    and "goals-only" not in report_l:
                fail("data", "%s coverage %s/%s is not disclosed"
                     % (label, covered, total))
            if key == "xg" and covered == 0 and "xg_10" in coded_categories:
                fail("data", "xG slip coded with zero expected-goals coverage")

    # Cancelled codes are do-not-use, never current, at every stage.
    # A pre-delivery board carrying a cancelled code as current is
    # already wrong; delivery receipts are checked again below.
    cancelled = _cancelled_declared(delivery, codes, booking)
    owners_upper = _current_codes(codes, delivery, entries)
    for code in sorted(set(cancelled)):
        if code.upper() in owners_upper:
            fail("delivery",
                 "cancelled code %s is booked as a current code; "
                 "cancelled codes are do not use" % code)
        if code.lower() not in report_l or "do not use" not in report_l:
            fail("delivery",
                 "cancelled code %s is not labelled do not use "
                 "in the report" % code)
        if code.upper() in _presented_codes(report_html):
            fail("delivery",
                 "cancelled code %s is presented with a load link "
                 "or copy control in the report; cancelled codes "
                 "are do not use" % code)
    # A declared reissue must prove itself against the booking and
    # the cancelled source: new code, cancelled source with its leg
    # set, reload verified, one identical counted leg identity set
    # across cancelled, reissue row and booked legs, same category.
    reissued_rows = codes.get("reissued_codes") or []
    if isinstance(reissued_rows, dict):
        reissued_rows = [dict(v, category=k) if isinstance(v, dict)
                         else {"category": k, "code": v}
                         for k, v in reissued_rows.items()]
    elif isinstance(reissued_rows, str):
        reissued_rows = [reissued_rows]
    booking_by_code = {}
    for entry_name, entry in entries:
        for part in _split_code_value(entry.get("code")):
            booking_by_code[part.upper()] = (entry_name, entry)
    cancelled_upper = {code.upper() for code in cancelled}
    cancelled_legs = _cancelled_legs(delivery, codes, booking)
    cancelled_categories = _cancelled_categories(
        delivery, codes, booking)

    def leg_key(legs):
        rows = [leg for leg in legs or [] if isinstance(leg, dict)]
        if not rows or len(rows) != len(legs or []):
            return None
        return Counter((_leg_identity(leg)[0],)
                       + _canonical_identity(leg) for leg in rows)

    for row in reissued_rows:
        if not isinstance(row, dict):
            fail("delivery",
                 "reissued code declaration %r is malformed; a "
                 "reissue needs code, source, verified flag and "
                 "identical legs" % (row,))
            continue
        new_code = str(row.get("code") or "").strip()
        source = str(row.get("reissued_from")
                     or row.get("reissue_of") or "").strip()
        booked_name, booked = booking_by_code.get(
            new_code.upper(), (None, {}))
        declared_key = leg_key(row.get("legs")
                               or row.get("booked_legs"))
        booked_key = leg_key(booked.get("booked_legs"))
        source_key = leg_key(cancelled_legs.get(source.upper()))
        def folded_category(value, row_):
            folded = _category(str(value or ""), row_).lower()
            folded = re.sub(r"[\s-]+", "_", folded)
            return {"3_odds": "three_odds"}.get(folded, folded)

        row_category = folded_category(
            row.get("category") or row.get("display_name"), row)
        booked_category = folded_category(booked_name, booked)
        if (not new_code or not source
                or new_code.upper() == source.upper()
                or source.upper() not in cancelled_upper
                or row.get("verified") is not True
                or booked.get("verified") is not True
                or declared_key is None
                or declared_key != booked_key
                or source_key is None
                or source_key != declared_key
                or not (row.get("category")
                        or row.get("display_name"))
                or row_category != booked_category
                or not cancelled_categories.get(source.upper())
                or folded_category(
                    cancelled_categories.get(source.upper()), {})
                != booked_category):
            fail("delivery",
                 "reissued code %s is not proven as a reload-verified "
                 "identical reissue of cancelled code %s"
                 % (new_code or "?", source or "?"))

    if stage in ("delivered", "scored"):
        receipts = [r for r in (delivery or {}).get("receipts") or []
                    if isinstance(r, dict)]
        sent = [r for r in receipts if r.get("status") == "sent"]
        by_channel = {}
        for receipt in sent:
            key = (receipt.get("channel"), receipt.get("kind"),
                   receipt.get("correction_id")
                   or receipt.get("board_hash"))
            if key in by_channel:
                fail("delivery", "duplicate sent receipt for %s" % (key,))
            by_channel[key] = receipt
        # Judge the latest correction as one generation. Earlier
        # corrections remain history and cancelled code evidence,
        # but they cannot satisfy or block the latest delivery.
        board_sent = [r for r in sent
                      if r.get("kind") in ("board", "correction")]
        correction_groups = {}
        for receipt in board_sent:
            name = receipt.get("correction_id") or \
                receipt.get("board_hash")
            correction_groups.setdefault(
                str(name) if name else None, []).append(receipt)

        def receipt_order(receipt):
            sent_time = _artefact_time(
                {"generated_at": receipt.get("sent_at")})
            sequence = receipt.get("sequence")
            return (sent_time if sent_time is not None else -1,
                    sequence if isinstance(sequence, int) else -1)

        declarations_list = [
            row for row in (delivery or {}).get("corrections") or []
            if isinstance(row, dict) and row.get("correction_id")]
        declared = None
        if declarations_list:
            # A declared correction with no sends yet is still the
            # latest correction. Earlier sent corrections are
            # history and cannot satisfy delivered acceptance.
            declared = str(declarations_list[-1]["correction_id"])
        elif (delivery or {}).get("correction_id"):
            declared = str((delivery or {})["correction_id"])
        elif correction_groups:
            declared = max(
                correction_groups,
                key=lambda name: max(
                    receipt_order(r) for r in correction_groups[name]))
        if declared is None:
            declared = (delivery or {}).get("board_hash")
            declared = str(declared) if declared else None
        board_receipts = {}
        for channel in ("telegram", "whatsapp", "main"):
            found = [r for r in board_sent
                     if r.get("channel") == channel
                     and str(r.get("correction_id")
                             or r.get("board_hash") or "") ==
                     str(declared or "")]
            if not found:
                fail("delivery",
                     "no sent %s receipt for latest correction %s; "
                     "Telegram, WhatsApp and main do not carry the "
                     "same correction"
                     % (channel, declared or "unknown"))
            else:
                board_receipts[channel] = max(found, key=receipt_order)
        seen_corrections = {str(r.get("correction_id")
                                or r.get("board_hash"))
                            for r in board_receipts.values()
                            if r.get("correction_id")
                            or r.get("board_hash")}
        if len(seen_corrections) > 1 or (
                declared and seen_corrections
                and seen_corrections != {str(declared)}):
            fail("delivery",
                 "Telegram, WhatsApp and main do not carry the "
                 "same latest correction")
        if declared and board_receipts and not seen_corrections:
            fail("delivery",
                 "board receipts carry no correction identity, so "
                 "the same correction on every channel is unproven")
        declarations = {}
        for row in (delivery or {}).get("corrections") or []:
            if isinstance(row, dict) and row.get("correction_id"):
                declarations[str(row["correction_id"])] = row
        declaration = declarations.get(str(declared)) or {}
        prior = declaration.get("prior_withheld_message_id")
        if prior is None and str(declared) == str(
                (delivery or {}).get("correction_id")):
            prior = (delivery or {}).get("prior_withheld_message_id")
        if prior is None:
            prior = (delivery or {}).get("supersede_message_id") \
                if not declarations else None
        if prior is not None or (delivery or {}).get("supersede_required"):
            telegram = board_receipts.get("telegram") or {}
            supersedes = telegram.get("supersedes_message_id",
                                      telegram.get("supersedes"))
            text = str(telegram.get("text")
                       or telegram.get("message") or "")
            in_words = "supersed" in text.lower() and \
                (prior is None or str(prior) in text)
            if not (str(supersedes) == str(prior) or in_words):
                fail("delivery",
                     "Telegram correction does not supersede withheld "
                     "message %s in words" % prior)
            for channel in ("whatsapp", "main"):
                receipt = board_receipts.get(channel) or {}
                channel_text = str(receipt.get("text")
                                   or receipt.get("message") or "")
                if channel_text and "supersed" not in channel_text.lower():
                    fail("delivery",
                         "%s correction does not supersede the withheld "
                         "notice in words" % channel)
        # Cancelled codes in a sent receipt need the label there too.
        for code in cancelled:
            for receipt in sent:
                receipt_text = str(receipt.get("text")
                                   or receipt.get("message") or "")
                if receipt.get("kind") in ("board", "correction",
                                           None) and code.upper() in \
                        _presented_codes(receipt_text):
                    fail("delivery",
                         "cancelled code %s is presented with a "
                         "load link or copy control in the %s "
                         "delivery; cancelled codes are do not use"
                         % (code, receipt.get("channel")))
                if receipt.get("kind") in ("board", "correction", None) \
                        and code.lower() in str(
                            receipt.get("text")
                            or receipt.get("message") or "").lower() \
                        and "do not use" not in str(
                            receipt.get("text")
                            or receipt.get("message") or "").lower():
                    fail("delivery",
                         "cancelled code %s appears in the %s delivery "
                         "without a do not use label"
                         % (code, receipt.get("channel")))
        # Feeling Lucky: WhatsApp only, once, last, code nowhere else.
        lucky = [r for r in sent if r.get("kind") == "feeling_lucky"]
        if len(lucky) > 1:
            fail("delivery",
                 "Feeling Lucky was sent %d times; once only"
                 % len(lucky))
        for receipt in lucky:
            if declared and str(receipt.get("correction_id")
                                or "") != str(declared):
                fail("delivery",
                     "Feeling Lucky receipt does not belong to "
                     "the latest declared correction %s" % declared)
            if receipt.get("channel") != "whatsapp":
                fail("delivery", "Feeling Lucky receipt is not WhatsApp only")
            code = receipt.get("code")
            if code and code in str(report_html or ""):
                fail("delivery", "Feeling Lucky code appears in the report")
            if code:
                for other in sent:
                    if other is receipt:
                        continue
                    if code in str(other.get("text")
                                   or other.get("message") or ""):
                        fail("delivery",
                             "Feeling Lucky code appears in the %s "
                             "delivery" % other.get("channel"))
            order_time = _artefact_time(
                {"generated_at": receipt.get("sent_at")})
            board_times = [_artefact_time(
                {"generated_at": r.get("sent_at")})
                for r in board_receipts.values()]
            if order_time is not None and board_times and all(
                    value is not None for value in board_times):
                proven_last = all(order_time > value
                                  for value in board_times)
            else:
                order = receipt.get("sequence")
                board_orders = [r.get("sequence")
                                for r in board_receipts.values()]
                board_orders = [o for o in board_orders
                                if isinstance(o, int)]
                proven_last = isinstance(order, int) and \
                    bool(board_orders) and all(
                        order > value for value in board_orders)
            if not proven_last:
                fail("delivery",
                     "Feeling Lucky is not proven last after the board "
                     "correction on every channel")
        if by_channel:
            ok("delivery")
    if stage == "scored":
        settled = (scoring or {}).get("settled") or {}
        total = sum(settled.get(k, 0) for k in ("won", "lost", "push"))
        if not scoring or total != scoring.get("headline_legs"):
            fail("scoring", "settled won/lost/push counts do not reconcile")
        else:
            ok("scoring")

    proof_faults = []
    enforce_signed_final_proof = bool(
        require_signed_final_proof or signed_final_proof is not None)
    recomputed_proof = None
    if not enforce_signed_final_proof:
        # A direct partial assessment may opt out explicitly, but it
        # never reports a signed final pass it did not check. The
        # production run folder path always requires the proof.
        matrix["signed_final"] = "NOT_CHECKED"
    if enforce_signed_final_proof:
        artefact = signed_final_proof if isinstance(
            signed_final_proof, dict) else {}
        board_date = expected_board_date or artefact.get("board_date")
        generation_id = (
            expected_generation_id or artefact.get("generation_id")
            or (slips.get("generation_id")
                if isinstance(slips, dict) else None))
        try:
            recomputed_proof = arbiter_signed_final_proof.prove_signed_finals(
                verdicts=verdicts, arbiter=arbiter, slips=slips,
                booking=booking, codes=codes, board_data=board_data,
                report_html=report_html, board_date=board_date,
                generation_id=generation_id)
        except Exception as exc:  # noqa: BLE001 - fail closed by name
            recomputed_proof = None
            fail("signed_final",
                 "signed final board proof could not be recomputed: %s"
                 % str(exc)[:200])
    if recomputed_proof is not None:
        for fault in recomputed_proof.get("faults") or []:
            proof_faults.append(fault)
            fail("signed_final",
                 "recomputed proof found %s: %s"
                 % (fault.get("code"), fault.get("detail")))
        if require_signed_final_proof and not isinstance(
                signed_final_proof, dict):
            fail("signed_final",
                 "signed final board proof artefact is missing")
        if isinstance(signed_final_proof, dict):
            if require_signed_final_proof and not str(
                    signed_final_proof.get("board_date") or "").strip():
                fail("signed_final",
                     "signed final board proof artefact carries no "
                     "board date")
            if expected_board_date and str(
                    signed_final_proof.get("board_date") or "") != str(
                    expected_board_date):
                fail("signed_final",
                     "signed final board proof board date does not "
                     "match the run folder board date; the proof is "
                     "stale or tampered")
            if expected_generation_id and str(
                    signed_final_proof.get("generation_id") or "") != str(
                    expected_generation_id):
                fail("signed_final",
                     "signed final board proof generation does not "
                     "match the board generation; the proof is stale "
                     "or tampered")
            # Whole artefact comparison, not digest alone: a copied
            # digest beside tampered finals, counts, date or
            # generation still fails by the field that differs.
            for field in ("schema", "board_date", "generation_id",
                          "surfaces", "signed_finals", "exact_proven",
                          "proven_finals", "unproven_event_ids",
                          "finals", "faults", "ok", "proof_digest"):
                if signed_final_proof.get(field) != \
                        recomputed_proof.get(field):
                    fail("signed_final",
                         "signed final board proof %s does not match "
                         "the recomputed proof for the final "
                         "artefacts; the proof is stale or tampered"
                         % field)
        if not any(item.startswith("signed_final:")
                   for item in failures):
            ok("signed_final")

    for name in ("acquisition", "arbiter", "verifier", "slips",
                 "validator_checklist", "release", "suite",
                 "booking_reload", "postbooking", "report", "data"):
        ok(name)
    metrics = {
        "fixtures": len(verdict_rows), "selections": len(selections),
        "no_bets": len(no_bets), "arbiter_finals": len(final_picks),
        "slip_categories": len(slip_rows),
        "coded_categories": len(coded_categories),
        "coded_core_categories": len(coded_core),
        "unique_booked_fixtures": len(unique_booked),
        "support_leg_instances": support_total,
        "support_counts": support,
        "shared_identical_codes": shared_identical_codes,
        "canonical_alias_codes": canonical_alias_codes,
        "alias_categories": sorted(alias_categories),
        "duplicate_code_claims": duplicate_code_claims,
        "generation_ids": generation_ids,
        "generation_identity_proven": (
            not generation_conflicts
            and len(set(generation_ids.values())) == 1
            and all(name in generation_ids
                    for name in generation_required)),
        "generation_conflicts": sorted(generation_conflicts),
        "generation_required_artefacts": generation_required,
        "signed_final_proof_ok": (
            recomputed_proof is not None
            and bool(recomputed_proof.get("ok"))
            and not proof_faults),
        "signed_final_proof_digest": (
            recomputed_proof.get("proof_digest")
            if recomputed_proof is not None else None),
    }
    return {"passed": not failures, "failures": failures,
            "warnings": warnings, "metrics": metrics, "matrix": matrix}


def _load(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _load_delivery(path):
    """Receipts through the strict writer schema, never raw JSON.

    A planted or legacy receipts file that the writer would call
    corrupt must fail the gate, not unlock Feeling Lucky proof.
    Corrupt returns an empty record naming the failure, so the
    delivered stage fails on missing receipts."""
    if not path:
        return None
    try:
        import delivery_receipts
        return delivery_receipts.load_delivery_receipts_set(path)
    except Exception as exc:
        return {"schema": "delivery-receipts-v1",
                "correction_id": None,
                "prior_withheld_message_id": None,
                "cancelled_codes": [], "receipts": [],
                "corrupt": str(exc)}


def assess_run_dir(run_dir, stage="pre_delivery", expected_head=None,
                   delivery_path=None, scoring_path=None):
    date = os.path.basename(os.path.abspath(run_dir))
    booking_path = os.path.join(run_dir, "booking_%s.json" % date)
    report_path = os.path.join(run_dir, "report.html")
    report = ""
    if os.path.exists(report_path):
        with open(report_path, encoding="utf-8", errors="replace") as fh:
            report = fh.read()
    artefact_paths = {
        "verdicts": os.path.join(run_dir, "verdicts.json"),
        "slips": os.path.join(run_dir, "slips.json"),
        "booking": booking_path,
        "codes": os.path.join(run_dir, "codes.json"),
        "report": report_path,
        "checklist": os.path.join(run_dir, "checklist.json"),
        "release": os.path.join(run_dir, "release_gate.json"),
        "arbiter": os.path.join(run_dir, "arbiter_record.json"),
        "suite": os.path.join(run_dir, "suite_result.json"),
        "enrichment": os.path.join(run_dir, "enrichment_summary.json"),
        "delivery": delivery_path or os.path.join(
            run_dir, "delivery_receipts.json"),
    }
    times = {}
    for key, path in artefact_paths.items():
        if os.path.exists(path):
            times[key] = os.path.getmtime(path)
    delivery_folder = os.path.dirname(os.path.abspath(
        artefact_paths["delivery"]))
    try:
        for name in os.listdir(delivery_folder):
            if name.startswith("delivery_receipts_correction") and \
                    name.endswith(".json"):
                path = os.path.join(delivery_folder, name)
                times["delivery"] = max(times.get("delivery", 0),
                                        os.path.getmtime(path))
    except OSError:
        pass
    executing_dirty_diff_sha256 = None
    try:
        import hashlib
        import subprocess
        repo_root = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        status = subprocess.run(
            ["git", "-C", repo_root, "status", "--porcelain=v1", "-z",
             "--untracked-files=all"],
            capture_output=True, timeout=10)
        if status.returncode == 0 and status.stdout:
            digest = hashlib.sha256()
            digest.update(status.stdout)
            diff = subprocess.run(
                ["git", "-C", repo_root, "diff", "--binary", "HEAD"],
                capture_output=True, timeout=30)
            digest.update(diff.stdout)
            for raw in status.stdout.split(b"\0"):
                if len(raw) > 3 and raw[:2] == b"??":
                    path = os.path.join(
                        repo_root, raw[3:].decode("utf-8", "replace"))
                    if os.path.isfile(path):
                        digest.update(raw[3:])
                        with open(path, "rb") as fh:
                            digest.update(fh.read())
            executing_dirty_diff_sha256 = digest.hexdigest()
        if not expected_head and not executing_dirty_diff_sha256:
            derived = subprocess.run(
                ["git", "-C", repo_root, "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=5)
            if derived.returncode == 0:
                expected_head = derived.stdout.strip() or None
    except Exception:
        executing_dirty_diff_sha256 = executing_dirty_diff_sha256
    delivery_doc = _load_delivery(delivery_path or os.path.join(
        run_dir, "delivery_receipts.json"))
    slips_doc = _load(os.path.join(run_dir, "slips.json"))
    result = assess_final_board(
        verdicts=_load(os.path.join(run_dir, "verdicts.json")),
        slips=slips_doc,
        booking=_load(booking_path),
        codes=_load(os.path.join(run_dir, "codes.json")),
        report_html=report,
        checklist=_load(os.path.join(run_dir, "checklist.json")),
        release_gate=_load(os.path.join(run_dir, "release_gate.json")),
        arbiter=_load(os.path.join(run_dir, "arbiter_record.json")),
        suite=_load(os.path.join(run_dir, "suite_result.json")),
        enrichment=_load(os.path.join(run_dir, "enrichment_summary.json")),
        delivery=delivery_doc,
        scoring=_load(scoring_path),
        stage=stage, file_times=times, expected_head=expected_head,
        signed_final_proof=_load(os.path.join(
            run_dir, arbiter_signed_final_proof.PROOF_FILENAME)),
        require_signed_final_proof=True,
        board_data=_load(os.path.join(run_dir, "board_data.json")),
        expected_board_date=date,
        expected_generation_id=_generation_id(slips_doc),
        executing_dirty_diff_sha256=executing_dirty_diff_sha256)
    if stage in ("pre_delivery", "delivered"):
        # Cancelled-code tombstone cross-check (lane727 c6):
        # receipts cancellations and journal tombstones must
        # name each other, judged over the three standard
        # journals beside the run folder. A missing standard
        # journal counts as empty, so a receipts cancellation
        # beside no journal fails by name. A custom journal or
        # output directory outside this union is a named limit:
        # the gate prints the journal files checked so the
        # scope is visible in every failure.
        import booking_journal
        import delivery_receipts
        import run_date as _run_date
        journal_paths = [
            os.path.join(run_dir, "early_booking_journal.json"),
            os.path.join(run_dir, "feeling_lucky_journal.json"),
            _run_date.default_journal_path(run_dir)]
        journal_names = [os.path.basename(path)
                         for path in journal_paths]
        journal_docs = []
        cross_failures = []
        for path in journal_paths:
            if not os.path.exists(path):
                journal_docs.append({"slips": {}})
                continue
            try:
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                journal_docs.append(
                    booking_journal.validate_journal(doc))
            except Exception as exc:
                journal_docs.append({"slips": {}})
                cross_failures.append(
                    "journal %s is unreadable or invalid (%s: %s)"
                    % (os.path.basename(path),
                       type(exc).__name__, exc))
        cross_failures.extend(
            delivery_receipts.cross_check_tombstones(
                delivery_doc or {}, journal_docs))
        scope = " (journals checked: %s)" % ", ".join(
            journal_names)
        for failure in cross_failures:
            result["failures"].append(
                "tombstone_cross_check: %s%s" % (failure, scope))
        result["metrics"]["tombstone_journal_files"] = \
            journal_names
        result["metrics"]["tombstone_cross_check_failures"] = \
            len(cross_failures)
        result["matrix"]["tombstone_cross_check"] = (
            "FAIL" if cross_failures else "PASS")
        result["passed"] = not result["failures"]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir")
    parser.add_argument("--stage", default="pre_delivery",
                        choices=("pre_delivery", "delivered", "scored"))
    parser.add_argument("--expected-head")
    parser.add_argument("--delivery")
    parser.add_argument("--scoring")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    result = assess_run_dir(args.run_dir, stage=args.stage,
                            expected_head=args.expected_head,
                            delivery_path=args.delivery,
                            scoring_path=args.scoring)
    _stamp_failed = False
    if args.out:
        try:
            import generation_producers as _gp_quarantine
            _gp_quarantine.quarantine_stale_record(args.out)
        except Exception:
            pass
        # Producer stamping (lane 133): record the acceptance
        # record at source, then bind it when the artefact set
        # in the run folder is already frozen. A refused stamp
        # leaves agreement to fail closed by name.
        try:
            import generation_producers as _generation_producers
            _record = _generation_producers.\
                normalise_acceptance_record(result)
            _generation_producers.atomic_write_json(
                args.out, _record)
            _stamp = _generation_producers.record_gate_file(
                "acceptance", args.out, args.run_dir)
            if _stamp.get("status") == "refused":
                print("board_acceptance_gate: producer stamp "
                      "refused: %s" % _stamp.get("reason"),
                      file=sys.stderr)
                _stamp_failed = True
            _generation_producers.stamp_record_file(
                "acceptance", args.out, args.run_dir,
                code_head=args.expected_head)
        except Exception as _stamp_exc:
            print("board_acceptance_gate: producer stamp "
                  "failed: %s" % _stamp_exc, file=sys.stderr)
            _stamp_failed = True
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] and not _stamp_failed else 1


if __name__ == "__main__":
    sys.exit(main())
