#!/usr/bin/env python3
"""Funnel census alarm (24 Dec 2026, Oracle against GOAT probe).

GOAT analysed 48 selections from 56 fixtures and converted them
into only 19 clean qualified legs and 34 covered fixtures, while
the Oracle card covered 47 of 47 headlined fixtures. Release gate
passed every check because no gate measured conversion health.
This module measures survival at each seam, compares GOAT
category fill against the Oracle card from the same run, and
raises named alarms before booking when a category empties for a
defect reason, clean survival falls below half of eligible, or a
field a rule consumes is zero or constant across the slate.

Alarms are defects, not data gaps. A ship-with-fail data-gap
reason recorded elsewhere never waives a funnel alarm here. The
one lawful escape for a dead defining feed is a suspended
category that prints the feed failure, which downgrades that
field alarm to a recorded warning.
"""
import re

# GOAT category to Oracle family names that prove the day data
# supports the family. Oracle native slip names and plain family
# names both count, so an external Oracle card and the in-run
# Arbiter Oracle picks feed the same comparison.
CATEGORY_ORACLE_FAMILIES = {
    "three_odds": ("goals", "STATS_GOALS", "LADDER_OVER25"),
    "three_odds_enhanced": ("goals", "STATS_GOALS",
                            "LADDER_OVER25"),
    "goal_rush": ("goals", "STATS_GOALS"),
    "corners_10": ("corners", "STATS_CORNERS"),
    "halves_10": ("halves", "STATS_HALVES"),
    "clean_sheet": ("clean_sheet", "STATS_CLEAN_SHEET"),
    "xg_10": ("xg", "STATS_XG"),
    "nonsenior": ("nonsenior", "NONSENIOR"),
    "lottery_ticket": ("lottery", "STATS_ODDS1000",
                       "STATS_BEST"),
    "value_picks": ("best", "STATS_BEST"),
}

# Empty reasons that name a lawful Peter rule or a proven fact.
# Anything else empty is unexplained until a reason is named.
LAWFUL_EMPTY_MARKERS = (
    "below half", "below-half", "no early", "overnight",
    "kicked off", "kickoff buffer", "inside the buffer",
    "no selection", "suspended", "feed failure",
    "not publicly available", "no eligible", "thin data",
    "band unreachable", "no clean", "no candidate",
    "zero candidate", "0 candidate", "no positive-edge",
    "short:", "achieved", "early selection", "no standing",
    "below the", "unreachable", "no code today",
    "identical leg set", "not booked separately",
)

# Reason text that admits a wiring or fence defect. A category
# empty for one of these reasons is defect-empty and alarms even
# when a reason string exists.
DEFECT_EMPTY_MARKERS = (
    "pool cannot see", "cannot see priced", "best line only",
    "best-line only", "not offered without", "prose",
    "invented fence", "supported-only", "supported only fence",
    "audit_blocked", "audit blocked fence", "constant",
    "zero of", "0 of", "no market was offered",
    "classified not offered",
)

# Card fields rules consume. Present means a real value, not a
# none stamp. Judged only when the key rides on at least half
# the cards, so unit fixtures without the field are not judged.
CONSUMED_CARD_FIELDS = (
    ("xg_kind", ("none", "", None)),
    ("xg_source", ("none", "", None)),
    ("attack_rating", (None, "")),
    ("combined_xg", (None, "")),
    ("corner_lambda", (None, "")),
    ("referee", (None, "")),
)


def _is_selection(card):
    return str(card.get("verdict") or "").upper() == "SELECTION" \
        or str(card.get("card_label") or "").strip().lower() in (
            "analysis pick", "slip-eligible", "selection")


def _slip_rows(board):
    slips = board.get("slips") or []
    if isinstance(slips, dict):
        return [dict(v or {}, category=k)
                for k, v in slips.items()]
    return [s for s in slips if isinstance(s, dict)]


def _qualified(slip):
    counts = slip.get("pool_counts") or {}
    for value in (slip.get("qualified"), counts.get("qualified")):
        if isinstance(value, (int, float)):
            return int(value)
    return None


def _oracle_families(board, cards):
    """Family fill counts from the Oracle card in the same run.

    An explicit oracle_card input wins. Otherwise the Arbiter
    stamps carry the Oracle pick per fixture, and its market
    family is the same-run reference. No Oracle data means no
    comparison, never an invented zero.
    """
    oracle = board.get("oracle_card") or {}
    families = {}
    if isinstance(oracle, dict):
        for source in (oracle.get("families"),
                       oracle.get("slip_memberships"),
                       oracle.get("family_fill")):
            if isinstance(source, dict):
                for name, count in source.items():
                    if isinstance(count, (int, float)):
                        families[str(name)] = int(count)
        if families:
            return families, "oracle_card input"
    for card in cards:
        arbiter = card.get("arbiter") or {}
        pick = arbiter.get("oracle_pick") or {}
        market = str(pick.get("market_name")
                     or pick.get("market") or "").lower()
        if not market:
            continue
        family = _market_family(market)
        if family:
            families[family] = families.get(family, 0) + 1
    if families:
        return families, "arbiter oracle picks in run"
    return {}, "no oracle card in run"


def _market_family(market):
    if "corner" in market:
        return "corners"
    if "half" in market or "halves" in market:
        return "halves"
    if "clean sheet" in market or "win to nil" in market:
        return "clean_sheet"
    if any(word in market for word in (
            "over/under", "goal bounds", "excluded goals",
            "both teams", "gg", "team total", "total goals")):
        return "goals"
    return None


def _field_census(board, cards):
    """Present, total and unique count per consumed field."""
    fields = {}
    explicit = board.get("consumed_fields") or {}
    if isinstance(explicit, dict):
        for name, rec in explicit.items():
            if isinstance(rec, dict):
                fields[str(name)] = {
                    "present": int(rec.get("present") or 0),
                    "total": int(rec.get("total") or len(cards)),
                    "unique": rec.get("unique"),
                    "source": rec.get("source") or "board input",
                }
    for name, absent in CONSUMED_CARD_FIELDS:
        if name in fields or not cards:
            continue
        carried = [c for c in cards if name in c]
        if len(carried) * 2 < len(cards):
            continue
        values = [c.get(name) for c in carried
                  if c.get(name) not in absent]
        fields[name] = {
            "present": len(values),
            "total": len(cards),
            "unique": len({str(v) for v in values}),
            "source": "verdict cards",
        }
    return fields


def _suspended_categories(rows):
    suspended = set()
    for slip in rows:
        text = " ".join(str(slip.get(k) or "") for k in (
            "empty_reason", "shortfall", "note")).lower()
        if slip.get("suspended") or "suspended" in text \
                or "feed failure" in text:
            suspended.add(str(slip.get("category") or ""))
    return suspended


def build_funnel_census(board):
    """Census dict with seams, categories, fields and alarms.

    Small boards under ten cards are measured but never alarmed,
    the same quiet-day exemption board completeness uses. Every
    alarm names its seam, category or field and the numbers.
    """
    board = board or {}
    cards = board.get("cards") or board.get("verdicts") or []
    rows = _slip_rows(board)
    selections = [c for c in cards if _is_selection(c)]
    eligible = [c for c in selections
                if c.get("slip_eligible") is True]
    qualified_values = [
        _qualified(s) for s in rows
        if str(s.get("category") or "") not in (
            "lottery_ticket", "lottery")
        and _qualified(s) is not None]
    clean = board.get("clean_qualified")
    if not isinstance(clean, (int, float)):
        clean = max(qualified_values) if qualified_values else None
    covered = {
        str(leg.get("eventId") or leg.get("event_id"))
        for slip in rows for leg in (slip.get("legs") or [])
        if isinstance(leg, dict)
        and (leg.get("eventId") or leg.get("event_id"))}
    selected_ids = {str(c.get("eventId")) for c in selections
                    if c.get("eventId")}
    # Slip pool counts carry the bookable eligible denominator
    # after the kickoff buffer. Card stamps alone overcount it.
    pool_eligible = [
        (s.get("pool_counts") or {}).get("eligible")
        for s in rows]
    pool_eligible = [int(v) for v in pool_eligible
                     if isinstance(v, (int, float))]
    seams = {
        "fixtures": len(cards),
        "selections": len(selections),
        "eligible": (max(pool_eligible) if pool_eligible
                     else len(eligible)),
        "clean_qualified": clean,
        "covered_fixtures": len(covered),
        "covered_selected": len(covered & selected_ids),
    }
    if seams["eligible"]:
        seams["clean_survival"] = (
            None if clean is None
            else round(clean / seams["eligible"], 4))
    oracle_families, oracle_source = _oracle_families(board, cards)
    fields = _field_census(board, cards)
    suspended = _suspended_categories(rows)
    categories = []
    alarms = []
    warnings = []
    judged = len(cards) >= 10

    def alarm(code, message, category=None, field=None):
        entry = {"code": code, "message": message}
        if category:
            entry["category"] = category
        if field:
            entry["field"] = field
        (alarms if judged else warnings).append(entry)

    for slip in rows:
        category = str(slip.get("category")
                       or slip.get("name") or "")
        legs = slip.get("legs") or []
        reason = str(slip.get("empty_reason")
                     or slip.get("shortfall") or "")
        note = str(slip.get("note") or "")
        positive = slip.get("positive_edge_best_lines")
        if not isinstance(positive, (int, float)):
            match = re.search(
                r"(\d+) positive-edge best line", note)
            positive = int(match.group(1)) if match else None
        candidates = slip.get("candidates")
        if not isinstance(candidates, (int, float)):
            match = re.search(r"(\d+) candidate", note)
            candidates = int(match.group(1)) if match else None
        oracle_fill = max(
            (oracle_families.get(name, 0) for name in
             CATEGORY_ORACLE_FAMILIES.get(category, ())),
            default=0)
        categories.append({
            "category": category,
            "legs": len(legs),
            "qualified": _qualified(slip),
            "candidates": candidates,
            "positive_edge_best_lines": positive,
            "oracle_family_fill": oracle_fill,
            "empty_reason": reason or None,
            "suspended": category in suspended,
        })
        if legs:
            if positive is not None and candidates is not None \
                    and positive > candidates:
                alarm(
                    "pool_blind_to_priced_legs",
                    "%s pool records %d candidate(s) while its "
                    "own note records %d positive-edge best "
                    "line(s); priced evaluated legs are "
                    "invisible to the family pool"
                    % (category, candidates, positive),
                    category=category)
            continue
        if not seams["eligible"]:
            # No eligible fixture exists to ship, so an empty
            # category is lawful, not a funnel collapse. The
            # frozen replay board reads eligible zero after the
            # kickoff cutoff, and its goal rush and clean sheet
            # reasons say zero candidate legs among zero senior
            # eligible fixtures. Judging that wording as a
            # defect marker withheld an honest empty board.
            # Other gates still judge completeness and
            # freshness on such a board.
            continue
        text = (reason + " " + note).lower()
        # Defect markers judge the empty reason itself. Slip
        # notes carry config history and exclusion counts, and
        # reading them as the reason false-alarms lawful
        # below-half and band-unreachable empties.
        defect_text = reason.lower()
        lawful = any(marker in text
                     for marker in LAWFUL_EMPTY_MARKERS)
        # An identical leg set already booked under another
        # category is a duplicate, not a funnel collapse: the
        # legs shipped. Every other lawful reason still alarms
        # when Oracle fills the family, because band
        # unreachable with qualified legs was the 24 Dec defect.
        duplicate = "identical leg set" in text
        if oracle_fill > 0 and not duplicate:
            alarm(
                "oracle_fills_goat_empty",
                "%s ships empty while the Oracle card fills "
                "its family with %d fixture(s) in the same run"
                % (category, oracle_fill),
                category=category)
        if any(marker in defect_text
               for marker in DEFECT_EMPTY_MARKERS) \
                and category not in suspended:
            alarm(
                "defect_empty_category",
                "%s ships empty for a defect reason: %s"
                % (category, reason or "named in slip note"),
                category=category)
        elif not lawful:
            alarm(
                "empty_without_lawful_reason",
                "%s ships empty with no named lawful reason"
                % category,
                category=category)
        if positive and not candidates:
            alarm(
                "pool_blind_to_priced_legs",
                "%s pool records zero candidates while %d "
                "positive-edge best line(s) exist"
                % (category, positive),
                category=category)

    # An empty category whose defining field is dead or
    # constant is defect-empty, unless suspended with the
    # feed failure printed. The field alarm below names the
    # field. This alarm names the category it emptied.
    category_fields = {
        "xg_10": ("xg_kind", "xg_source"),
        "corners_10": ("corner_lambda", "corner_markets"),
        "three_odds": ("attack_rating", "combined_xg"),
        "three_odds_enhanced": ("attack_rating", "combined_xg"),
    }
    for slip in rows:
        category = str(slip.get("category") or "")
        if slip.get("legs") or category in suspended:
            continue
        for name in category_fields.get(category, ()):
            rec = fields.get(name) or {}
            if rec.get("total", 0) >= 10 and (
                    rec.get("present") == 0
                    or (rec.get("present", 0) > 0
                        and rec.get("unique") == 1)):
                alarm(
                    "defect_empty_category",
                    "%s ships empty while its defining field "
                    "%s is zero or constant across the slate"
                    % (category, name),
                    category=category)
                break

    if judged and clean is not None and seams["eligible"] >= 10 \
            and clean * 2 < seams["eligible"]:
        alarm(
            "clean_survival_below_half",
            "clean qualified pool is %d of %d eligible "
            "selection(s), below half; fences are compounding "
            "faster than analysis is selecting"
            % (clean, seams["eligible"]))

    # A dead defining field alarms unless its category is
    # suspended with the feed failure printed. Suspension is
    # the lawful path. Silence is the defect.
    field_category = {"xg_kind": "xg_10", "xg_source": "xg_10",
                      "corner_lambda": "corners_10"}
    for name, rec in sorted(fields.items()):
        total = rec["total"] or 0
        if not judged or total < 10:
            continue
        dead = rec["present"] == 0
        constant = rec["present"] > 0 and rec["unique"] == 1
        if not (dead or constant):
            continue
        state = "zero" if dead else "constant"
        message = (
            "consumed field %s is %s across the slate: present "
            "%d of %d, unique %s, source %s"
            % (name, state, rec["present"], total,
               rec["unique"], rec["source"]))
        if field_category.get(name) in suspended:
            warnings.append({
                "code": "defining_field_" + state,
                "message": message + "; category suspended "
                "with feed failure printed",
                "field": name})
        else:
            alarm("defining_field_" + state, message, field=name)

    return {
        "seams": seams,
        "categories": categories,
        "consumed_fields": fields,
        "oracle_families": oracle_families,
        "oracle_source": oracle_source,
        "alarms": alarms,
        "warnings": warnings,
        "passed": not alarms,
    }


def format_funnel_census(census):
    """Plain report lines for the board face and checklist."""
    seams = census.get("seams") or {}
    lines = [
        "Funnel census: %d fixture(s), %d selection(s), %d "
        "eligible, %s clean qualified, %d covered fixture(s), "
        "%d of %d selected fixture(s) covered."
        % (seams.get("fixtures", 0), seams.get("selections", 0),
           seams.get("eligible", 0),
           seams.get("clean_qualified"),
           seams.get("covered_fixtures", 0),
           seams.get("covered_selected", 0),
           seams.get("selections", 0))]
    for entry in census.get("alarms") or []:
        lines.append("FUNNEL ALARM " + entry["code"] + ": "
                     + entry["message"])
    for entry in census.get("warnings") or []:
        lines.append("Funnel warning " + entry["code"] + ": "
                     + entry["message"])
    if not census.get("alarms"):
        lines.append("Funnel census: no alarm.")
    return lines
