"""Post-booking board quality gate.

The pre-booking gates judge the slips as built. Booking can then
drop and backfill legs until the booked board is a different,
smaller product, and the report can render stale names and raw
internal notes beside it. On 23 Dec 2026 every pre-booking gate
passed 15 unique slip fixtures from 47 eligible selections, then
booking left 9 unique booked fixtures, 13 of 27 categories empty,
Long 50 as one leg at 1.31 and Bold 20 at 7.47 under a stale
achieved 3.26 name. This gate judges the booked and rendered
result, after booking and before delivery. A failure withholds
delivery for correction. It never pads a slip and never lowers
an existing floor.
"""
import html
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone

try:
    import board_presentation as _board_presentation
except Exception:  # noqa: BLE001 - fallback literal below
    _board_presentation = None
import empty_majority_gate
# Allocation denominator buffer: the shared definition in
# board_presentation, matching the booker thirty minutes, so
# the coverage floor counts only selections that could still
# reach a slip when booking ran.
BOOKABLE_BUFFER_MINUTES = (
    _board_presentation.BOOKABLE_BUFFER_MINUTES
    if _board_presentation is not None else 30)

# Existing completeness floor, now applied to booked fixtures
# instead of only to pre-booking slip fixtures.
COVERAGE_FLOOR_SHARE = 0.25
# A coded slip below half its named odds target is no longer the
# product its heading promises, even with achieved odds printed.
TARGET_FLOOR_SHARE = 0.5
TARGET_ODDS = {
    "three_odds": 3.0,
    "three_odds_enhanced": 3.0,
    "steady_2": 2.0,
    "steady_5": 5.0,
    "bold_10": 10.0,
    "bold_20": 20.0,
    "long_50": 50.0,
    "long_100": 100.0,
}
# One visible prose block longer than this is scattered internal
# text, not a reader note. Full detail belongs in a closed
# details element, which this checker does not count as visible.
MAX_VISIBLE_TEXT_BLOCK = 900
# Lane 110: the old short field name phrases stay as markers
# so legacy board text is still caught, and the new full
# words gate phrases join them, because a gate explanation is
# internal text on a reader surface whatever words it uses.
INTERNAL_MARKERS = (
    "strategy slips option", "clean-slip lb_ev", "lb_ev gate",
    "clean slip cautious value margin gate",
    "cautious value margin gate excluded",
    "pool_source", "parity pool", "audit_blocked=",
    "gate_false_slip_ineligible", "compiler/slip_builder",
)


def _slip_rows(slips_doc):
    rows = (slips_doc or {}).get("slips") or []
    if isinstance(rows, dict):
        return [dict(v or {}, category=k) for k, v in rows.items()]
    return [r for r in rows if isinstance(r, dict)]


def _booking_entries(booking_doc):
    slips = (booking_doc or {}).get("slips") or {}
    if isinstance(slips, dict):
        return [(str(k), v) for k, v in slips.items()
                if isinstance(v, dict)]
    return [(str((v or {}).get("name") or i), v)
            for i, v in enumerate(slips) if isinstance(v, dict)]


def _category(name, entry):
    return empty_majority_gate.canonical_category(name, entry)


def _legs(entry):
    return [leg for leg in ((entry or {}).get("booked_legs") or [])
            if isinstance(leg, dict)]


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(
            str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _eligible_count(verdicts, booking_doc=None, slips_doc=None):
    """Eligible selections still bookable at booking time.

    A selection already kicked off, or inside the thirty minute
    buffer when booking ran, cannot reach a slip and must not
    raise the coverage floor. An unparseable kickoff stays
    counted, so the gate fails closed on missing time truth.
    """
    rows = verdicts or []
    if isinstance(rows, dict):
        rows = rows.get("verdicts") or []
    booked_at = _parse_time(
        (booking_doc or {}).get("booked_at_utc")
        or (booking_doc or {}).get("booked_at"))
    count = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("verdict") or "").upper() != "SELECTION":
            continue
        if row.get("slip_eligible") is not True:
            continue
        if booked_at is not None:
            kickoff = _parse_time(
                row.get("kickoff_wat") or row.get("kickoff_utc")
                or row.get("kickoff"))
            if kickoff is not None and kickoff <= booked_at + timedelta(
                    minutes=BOOKABLE_BUFFER_MINUTES):
                continue
        count += 1
    return count


def _visible_text_blocks(report_html):
    text = str(report_html or "")
    text = re.sub(r"(?is)<(script|style|details)\b.*?</\1>", " ", text)
    blocks = []
    for raw in re.findall(r">([^<]+)<", text):
        block = html.unescape(re.sub(r"\s+", " ", raw)).strip()
        if block:
            blocks.append(block)
    return blocks


def assess_postbooking(slips_doc, booking_doc, verdicts,
                       report_html=""):
    """Return passed, failures, warnings and metrics.

    Categories come from the slips record, never from expanded
    booking entries, so ten Singles Basket entries cannot dilute
    an empty majority. Coverage uses unique fixtures on coded
    booked legs, the product a subscriber can actually load.
    """
    failures = []
    warnings = []
    slip_rows = _slip_rows(slips_doc)
    categories = []
    for row in slip_rows:
        category = _category(row.get("name"), row)
        if category and category not in categories:
            categories.append(category)

    by_category = {}
    unique_booked = set()
    coded_entries = 0
    for name, entry in _booking_entries(booking_doc):
        category = _category(name, entry)
        legs = _legs(entry)
        # Current booker entries always stamp verified true or
        # false. Explicit false or any error never counts.
        # Historical entries without the field stay readable.
        alias = (entry.get("code_claim") is False
                 or bool(entry.get("alias_of")))
        coded = (bool(entry.get("code")) and bool(legs) and not alias
                 and entry.get("verified") is not False
                 and not entry.get("error")
                 and empty_majority_gate.booking_entry_verified(entry))
        if entry.get("code") and legs and not coded and not alias:
            failures.append(
                "%s has an unverified booking code; reload did "
                "not prove the booked legs, so it does not count "
                "as coded or covered" % category)
        coded_entries += 1 if coded else 0
        slot = by_category.setdefault(
            category, {"coded": False, "entries": []})
        slot["coded"] = slot["coded"] or coded
        slot["entries"].append((name, entry))
        if coded:
            for leg in legs:
                event_id = leg.get("eventId") or leg.get("event_id")
                if event_id:
                    unique_booked.add(str(event_id))

    if not categories:
        categories = sorted(by_category)
    empty_categories = [
        c for c in categories
        if not (by_category.get(c) or {}).get("coded")]
    eligible = _eligible_count(verdicts, booking_doc, slips_doc)
    prebook_unique = {
        str(leg.get("eventId") or leg.get("event_id"))
        for row in slip_rows for leg in (row.get("legs") or [])
        if isinstance(leg, dict)
        and (leg.get("eventId") or leg.get("event_id"))}
    try:
        with open(os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "slips_config.json"), encoding="utf-8") as fh:
            gate_config = json.load(fh)
    except (OSError, ValueError):
        gate_config = None
    gate_result = empty_majority_gate.assess(
        slips_doc, stage="postbooking", eligible_count=eligible,
        booking_doc=booking_doc, config=gate_config)
    empty_categories = (gate_result["empty_core"]
                        + gate_result["optional_empty"])
    metrics = {
        "categories": gate_result["active_category_count"],
        "empty_categories": len(empty_categories),
        "feasible_core_categories": len(
            gate_result["feasible_core"]),
        "empty_core_categories": len(gate_result["empty_core"]),
        "coded_core_categories": len(gate_result["coded_core"]),
        "empty_optional_categories": len(
            gate_result["optional_empty"]),
        "historical_retired_rows": gate_result[
            "historical_retired_rows"],
        "eligible_selections": eligible,
        "unique_booked": len(unique_booked),
        "coded_entries": coded_entries,
        "prebook_unique": len(prebook_unique),
    }
    failures.extend(gate_result["failures"])
    warnings.extend(gate_result.get("warnings") or [])
    # A retired or unknown booking entry on a board carrying
    # the current frozen record is a record defect. Historical
    # booking files remain readable and are not counted.
    frozen = (slips_doc or {}).get("empty_majority_gate") or {}
    if frozen.get("config_version") == \
            empty_majority_gate.CONFIG_VERSION:
        for category in sorted(by_category):
            # Strip only a part or basket index suffix. A plain
            # numeric suffix is part of active category names
            # such as bold_10, corners_10 and long_100; stripping
            # it reported every one as unknown on 24 Dec 2026.
            base = re.sub(r"_part\d+$", "", category)
            indexed = re.sub(r"_\d+$", "", base)
            if indexed in empty_majority_gate.ACTIVE_CATEGORIES \
                    or indexed in \
                    empty_majority_gate.RETIRED_CATEGORIES:
                base = indexed
            if base in empty_majority_gate.RETIRED_CATEGORIES:
                failures.append(
                    "retired category %s appears in the booking "
                    "record for a new board" % category)
            elif base not in empty_majority_gate.ACTIVE_CATEGORIES:
                failures.append(
                    "unknown category %s appears in the booking "
                    "record for a new board" % category)

    if eligible >= 10:
        floor = math.ceil(eligible * COVERAGE_FLOOR_SHARE)
        if len(unique_booked) < floor:
            failures.append(
                "booked coverage collapse: %d unique booked "
                "fixture(s) from %d eligible selection(s), floor "
                "is %d unique fixture(s); booking drops shrank "
                "the board after the pre-booking gates passed"
                % (len(unique_booked), eligible, floor))

    # Retention: a late or dropping booking must not shrink
    # its own denominator and hide the collapse. Losing more
    # than a quarter of the unique fixtures the built slips
    # carried means the booked board is a different product.
    if len(prebook_unique) >= 10 and len(unique_booked) < math.ceil(
            len(prebook_unique) * 0.75):
        failures.append(
            "booked coverage collapse: %d unique booked "
            "fixture(s) retained from %d unique fixture(s) on "
            "the built slips; booking drops shrank the board "
            "after the pre-booking gates passed"
            % (len(unique_booked), len(prebook_unique)))

    # A minted code is not a coded slip until reload identity is
    # proven. The 24 Dec 2026 Lottery entry carried a code,
    # verified false and a trimmed reload, but no booked_legs, so
    # the coded checks below skipped it and this gate never named
    # the trim. Judge verification before legs or totals.
    for name, entry in _booking_entries(booking_doc):
        if not entry.get("code"):
            continue
        category = _category(name, entry)
        reload_detail = entry.get("reload") or {}
        if entry.get("verified") is False or entry.get("error") or \
                reload_detail.get("mismatch"):
            failures.append(
                "%s code %s is unverified or trimmed on reload (%s); "
                "unproven codes never ship as verified"
                % (category, entry.get("code"),
                   entry.get("error")
                   or reload_detail.get("mismatch")
                   or "verified is false"))
        legs = _legs(entry)
        booked = entry.get("booked")
        if not legs:
            failures.append(
                "%s code %s has no booked_legs record; reload "
                "identity and slip accounting cannot be proven"
                % (category, entry.get("code")))
        elif isinstance(booked, int) and booked != len(legs):
            failures.append(
                "%s code %s records %d booked leg(s) but carries "
                "%d booked_legs record(s); reload identity and slip "
                "accounting cannot be proven"
                % (category, entry.get("code"), booked, len(legs)))
        reload_legs = reload_detail.get("reload_legs")
        if isinstance(booked, int) and isinstance(reload_legs, int) \
                and reload_legs != booked:
            failures.append(
                "%s code %s reload has %d leg(s) against %d booked "
                "leg(s); trimmed codes never ship as verified"
                % (category, entry.get("code"), reload_legs, booked))

    for name, entry in _booking_entries(booking_doc):
        if not entry.get("code") or not _legs(entry) or not \
                empty_majority_gate.booking_entry_verified(entry):
            continue
        category = _category(name, entry)
        total = entry.get("totalOdds")
        if not isinstance(total, (int, float)) or isinstance(total, bool):
            failures.append(
                "%s is coded with no numeric booked total odds" % category)
            continue
        # Judge the display name, not the internal booking key.
        # The key keeps the pre-booking name by design; the
        # rendered report is checked separately below for stale
        # achieved headings the reader actually meets.
        for display in {str(entry.get("display_name") or "")}:
            match = re.search(
                r"achieved\s+([0-9]+(?:\.[0-9]+)?)\s+odds",
                display, re.I)
            if match and abs(float(match.group(1)) - float(total)) > 0.05:
                failures.append(
                    "%s carries stale achieved odds %s in its name "
                    "beside booked total %.2f; rebuild the report "
                    "from the booking record"
                    % (category, match.group(1), float(total)))
        target = TARGET_ODDS.get(category)
        if target and float(total) < target * TARGET_FLOOR_SHARE:
            # Peter discarded below-half suppression on
            # 24 Dec 2026. Below half books under its achieved
            # name. The only failure left is a display name
            # that still promises the target with no achieved
            # odds beside it, because that name misleads.
            display = str(entry.get("display_name") or "")
            achieved_named = bool(re.search(
                r"achieved\s+[0-9]+(?:\.[0-9]+)?\s+odds",
                display, re.I)) or bool(re.match(
                r"^\s*[0-9]+(?:\.[0-9]+)?\s+odds\s*$",
                display, re.I))
            if not achieved_named:
                failures.append(
                    "%s category name integrity failed: coded at "
                    "%.2f odds with %d leg(s), below half its %.0f "
                    "odds target, under a name that does not "
                    "state the achieved odds; rename it to the "
                    "achieved odds, never pad it and never "
                    "suppress it"
                    % (category, float(total), len(_legs(entry)),
                       target))

    # Stale achieved headings in the rendered report. The
    # booking display name was correct on 23 Dec 2026 while
    # other report sections still printed the pre-booking
    # achieved odds beside the booked total.
    _labels = {
        "steady_2": "Double Pick", "steady_5": "Steady 5",
        "bold_10": "Bold 10", "bold_20": "Bold 20",
        "long_50": "Long 50", "long_100": "Long 100+",
        "three_odds": "3 odds",
        "three_odds_enhanced": "3.0 Odds Enhanced",
    }
    # Headings only: superseded-code history elsewhere in the
    # report may honestly carry an older achieved name.
    _visible = " ".join(
        html.unescape(re.sub(r"<[^>]+>", " ", h))
        for h in re.findall(r"(?is)<h[1-6]\b[^>]*>(.*?)</h[1-6]>",
                            str(report_html or "")))
    for _cat, _label in _labels.items():
        _entries = (by_category.get(_cat) or {}).get("entries") or []
        _totals = [e.get("totalOdds") for _n, e in _entries
                   if e.get("code") and _legs(e)
                   and isinstance(e.get("totalOdds"), (int, float))]
        if not _totals:
            continue
        for _m in re.finditer(
                re.escape(_label)
                + r" \(achieved ([0-9]+(?:\.[0-9]+)?) odds\)",
                _visible):
            if abs(float(_m.group(1)) - float(_totals[0])) > 0.05:
                failures.append(
                    "%s carries stale achieved odds %s in the "
                    "report beside booked total %.2f; rebuild "
                    "the report from the booking record"
                    % (_cat, _m.group(1), float(_totals[0])))
                break

    blocks = _visible_text_blocks(report_html)
    for block in blocks:
        lowered = block.lower()
        markers = [m for m in INTERNAL_MARKERS if m in lowered]
        if len(block) > MAX_VISIBLE_TEXT_BLOCK or markers:
            failures.append(
                "visible report text is scattered internal "
                "detail: one visible block carries %d characters"
                "%s; print a short reader note and keep full "
                "detail in a closed details element"
                % (len(block),
                   " with internal marker(s) " + ", ".join(markers)
                   if markers else ""))
            break

    if empty_categories and not failures:
        warnings.append(
            "%d active categories empty after booking, made of "
            "%d empty feasible core categories and %d empty "
            "optional categories, every one named on the board "
            "face" % (len(empty_categories),
                      len(gate_result["empty_core"]),
                      len(gate_result["optional_empty"])))
    return {
        "passed": not failures,
        "failures": failures,
        "warnings": warnings,
        "metrics": metrics,
        "empty_category_names": empty_categories,
        "empty_majority_gate": {
            "passed": gate_result["passed"],
            "failures": gate_result["failures"],
            "evidence": gate_result["evidence"],
            "board_type": gate_result["board_type"],
            "config_version": gate_result["config_version"],
        },
    }
