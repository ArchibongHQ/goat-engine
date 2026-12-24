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
    """Codes from one value, comma joined parts split."""
    if isinstance(value, (list, tuple)):
        found = []
        for item in value:
            found.extend(_split_code_value(item))
        return found
    return [part.strip() for part in str(value or "").split(",")
            if part.strip()]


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


def assess_final_board(*, verdicts=None, slips=None, booking=None,
                       codes=None, report_html="", checklist=None,
                       release_gate=None, arbiter=None, suite=None,
                       enrichment=None, delivery=None, scoring=None,
                       stage="pre_delivery", file_times=None,
                       expected_head=None):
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
    if (arbiter or {}).get("withheld") or \
            (arbiter or {}).get("booking_allowed") is not True:
        fail("arbiter", "Arbiter record is withheld or booking is not allowed")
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
             "slip categories are not exactly the active twenty-one: %s"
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
        fail("release", "release gate did not pass cleanly")

    if (suite or {}).get("status") != "PASS" \
            or (suite or {}).get("exit_code") != 0:
        fail("suite", "recorded suite is not a clean pass")
    suite_head = (suite or {}).get("head") or (suite or {}).get("git_head") \
        or (suite or {}).get("commit")
    if not suite_head:
        fail("suite", "suite record is not bound to an exact code head")
    elif expected_head and suite_head != expected_head:
        fail("suite", "suite head %s does not equal executing head %s"
             % (suite_head, expected_head))

    entries = _booking_entries(booking)
    coded_categories = set()
    code_owners = {}
    unique_booked = set()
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
        coded_categories.add(category)
        for part in _split_code_value(code):
            if part in code_owners and {code_owners[part], category} != {
                    "single_pick", "singles_basket"}:
                fail("booking_reload",
                     "duplicate code %s spans %s and %s"
                     % (part, code_owners[part], category))
            code_owners.setdefault(part, category)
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
            if target and float(total) < target * 0.5:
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
            key = (receipt.get("channel"), receipt.get("kind"))
            if key in by_channel and not (
                    receipt.get("supersedes")
                    or receipt.get("supersedes_message_id")):
                fail("delivery", "duplicate sent receipt for %s" % (key,))
            by_channel[key] = receipt
        board_receipts = {}
        for channel in ("telegram", "whatsapp", "main"):
            found = [r for r in sent if r.get("channel") == channel
                     and r.get("kind") in ("board", "correction")]
            if not found:
                fail("delivery", "no sent %s receipt" % channel)
            else:
                board_receipts[channel] = found[-1]
        # One correction on every channel. A declared correction
        # identity must match on Telegram, WhatsApp and main, and
        # receipts must not disagree with each other.
        declared = (delivery or {}).get("correction_id") or \
            (delivery or {}).get("board_hash")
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
                 "same correction")
        if declared and board_receipts and not seen_corrections:
            fail("delivery",
                 "board receipts carry no correction identity, so "
                 "the same correction on every channel is unproven")
        # A correction supersedes the withheld notice in words.
        # On 24 Dec 2026 that is Telegram withheld message 205,
        # declared by the delivery record as the prior message.
        prior = (delivery or {}).get("prior_withheld_message_id")
        if prior is None:
            prior = (delivery or {}).get("supersede_message_id")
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
            order = receipt.get("sequence", receipt.get("sent_at"))
            board_orders = [r.get("sequence", r.get("sent_at"))
                            for r in board_receipts.values()]
            board_orders = [o for o in board_orders if o is not None]
            def _after(a, b):
                try:
                    return float(a) > float(b)
                except (TypeError, ValueError):
                    return str(a) > str(b)
            if order is None or not board_orders \
                    or not all(_after(order, o) for o in board_orders):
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
    if not path or not os.path.exists(path):
        return None
    try:
        import delivery_receipts
        return delivery_receipts.load_delivery_receipts(path)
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
    times = {}
    for key, path in (("report", report_path), ("booking", booking_path)):
        if os.path.exists(path):
            times[key] = os.path.getmtime(path)
    return assess_final_board(
        verdicts=_load(os.path.join(run_dir, "verdicts.json")),
        slips=_load(os.path.join(run_dir, "slips.json")),
        booking=_load(booking_path),
        codes=_load(os.path.join(run_dir, "codes.json")),
        report_html=report,
        checklist=_load(os.path.join(run_dir, "checklist.json")),
        release_gate=_load(os.path.join(run_dir, "release_gate.json")),
        arbiter=_load(os.path.join(run_dir, "arbiter_record.json")),
        suite=_load(os.path.join(run_dir, "suite_result.json")),
        enrichment=_load(os.path.join(run_dir, "enrichment_summary.json")),
        delivery=_load_delivery(delivery_path or os.path.join(
            run_dir, "delivery_receipts.json")),
        scoring=_load(scoring_path),
        stage=stage, file_times=times, expected_head=expected_head)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir")
    parser.add_argument("--stage", default="pre_delivery",
                        choices=("pre_delivery", "delivered", "scored"))
    parser.add_argument("--expected-head")
    parser.add_argument("--delivery")
    parser.add_argument("--scoring")
    args = parser.parse_args(argv)
    result = assess_run_dir(args.run_dir, stage=args.stage,
                            expected_head=args.expected_head,
                            delivery_path=args.delivery,
                            scoring_path=args.scoring)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
