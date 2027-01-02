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
field alarm to a recorded warning. A three odds empty whose
structured Tier 1 pool proof shows the ranked prefix the
optimizer searched cannot reach the 3.00 band floor, with
every parity exclusion named, is a named lawful warning,
never an alarm, because padding or widening the standing
prefix to reach the band would break Peter rules. Reason
text alone never earns that warning.
"""
import math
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
    "weak day skipped:", "identical leg set", "not booked separately",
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
    "classified not offered", "odds_stale_no_reprice",
    "stale odds", "odds stale", "odds age missing",
    "missing odds age", "needs odds refresh",
    "needs_odds_refresh", "no reprice",
    # Best 40, 30 Dec 2026: a pool that never arrived and a
    # pool emptied by missing proof are defects, never lawful
    # empties, however the category note reads.
    "no engine legs supplied", "pool absent",
    "lb_proof_missing", "implied_proof_missing",
    "proof_missing",
    # Best 40 defect exclusions, fresh review block 2,
    # 30 Dec 2026: a pool emptied because its legs carried a
    # booking identity fault, a malformed shape, an unknown
    # origin or missing Oracle rank proof, or because
    # admission removed legs with no named fence reason, is
    # defect-empty in all five categories. The count forms
    # match the builder shortfall, so a zero count named in
    # prose never alarms.
    "defect exclusions", "booking_identity_fault",
    "identity_fault=", "unknown_origin=", "unknown origin",
    "malformed=", "unrankable=", "admission_unproven",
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

# Macro floors (Peter, 23 Dec 2026, wired 24 Dec 2026). Main
# boards only. Fill and empty judge the thirteen core
# categories as an absolute denominator, named as such; the
# feasible-core gate removes proven-impossible categories for
# its own withholding verdict, and this alarm does not borrow
# that denominator. Distinct judges every coded category,
# core and optional, because repetition collapse hides in
# optional codes too. A breach opens a named fix item and
# prints as an alarm on soft surfaces. It never changes a pick
# and never withholds a board by itself, so breaches ride in
# census warnings, never in census alarms, because the release
# gate turns alarms into withholding failures. Existing hard
# gates keep their own verdicts.
MACRO_FLOORS = {
    "core_fill_share": 0.70,
    "core_empty_share": 0.30,
    "distinct_fixtures_per_coded_category": 0.80,
    "three_odds_empty": 0,
    "markets_scored_share": 0.95,
}


def _macro_gate():
    import empty_majority_gate
    return empty_majority_gate


def _macro_category(row):
    gate = _macro_gate()
    return gate.canonical_category(
        (row or {}).get("category") or (row or {}).get("name"),
        row)


def _macro_legs(row):
    legs = [leg for leg in (row.get("legs") or [])
            if isinstance(leg, dict)]
    for single in row.get("singles") or []:
        if isinstance(single, dict):
            nested = single.get("legs")
            if isinstance(nested, list):
                legs.extend(leg for leg in nested
                            if isinstance(leg, dict))
            elif single.get("eventId") or single.get("event_id"):
                legs.append(single)
    return legs


def _macro_row_coded(row):
    # Explicit verification only. A code with no verification
    # stamp is an unverified code, never a verified one.
    code = row.get("code") or row.get("booking_code")
    return bool(code) and row.get("code_verified") is True


def _macro_booking_coded(board):
    """Verified coded categories from booking entries, or None.

    Post-booking surfaces pass booking_entries (list) or a
    booking document with a slips dict. Verification follows
    the shared booking_entry_verified semantics: explicit
    verified false, reload mismatch, unproven alias or trimmed
    reload never counts. No booking record means None, and the
    caller names the pre-booking proxy basis instead.
    """
    entries = board.get("booking_entries")
    if entries is None and isinstance(board.get("booking"), dict):
        slips = board["booking"].get("slips")
        if isinstance(slips, dict):
            entries = [dict(entry or {}, category=name)
                       for name, entry in slips.items()
                       if isinstance(entry, dict)]
        elif isinstance(slips, list):
            entries = slips
    if not isinstance(entries, list):
        return None
    gate = _macro_gate()
    coded = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        code = entry.get("code") or entry.get("booking_code")
        if not code or not gate.booking_entry_verified(entry):
            continue
        if entry.get("verified") is not True and \
                entry.get("code_verified") is not True:
            # Historical entries without a verified field stay
            # readable in the shared gate; for this floor a
            # code counts only with explicit verification.
            continue
        name = _macro_category(entry)
        legs = _macro_legs(entry)
        coded.setdefault(name, []).extend(legs)
    return coded


def macro_floors(board, core_categories=None):
    """Macro floor census for one board, breaches as fix items.

    Distinct ratio means distinct fixture identifiers across
    coded categories divided by the number of coded categories,
    core and optional together, so a board repeating a handful
    of fixtures across many codes collapses below 0.80 however
    full each slip looks. The 23 Dec 2026 revised board
    repeated nine games across fourteen codes, a ratio of
    0.64. Before booking no codes exist, so filled active
    categories are the named proxy basis; once a booking
    record or explicit verified codes ride on the board, only
    verified coded categories count and the basis says so.
    Markets scored is judged only from a consistent
    scored-share census carried on the board; absent,
    unavailable or inconsistent counts are named unproven,
    never invented and never a breach. Comparisons use
    unrounded shares; rounding is display only.
    """
    board = board or {}
    gate = _macro_gate()
    core = tuple(core_categories or gate.CORE_CATEGORIES)
    active = tuple(dict.fromkeys(
        core + tuple(gate.OPTIONAL_CATEGORIES)))
    board_type = board.get("board_type")
    result = {
        "judged": board_type == "main",
        "board_type": board_type,
        "floors": dict(MACRO_FLOORS),
        "core_total": len(core),
        "core_filled": 0,
        "core_empty": [],
        "fill_share": None,
        "empty_share": None,
        "distinct_ratio": None,
        "distinct_fixtures": 0,
        "coded_legs": 0,
        "coded_categories": 0,
        "distinct_basis": None,
        "three_odds_legs": 0,
        "markets_scored_share": None,
        "unproven": [],
        "breaches": [],
        "withholds": False,
    }
    if not result["judged"]:
        result["reason"] = (
            "macro floors judge main boards only; this board "
            "type is %r" % (board_type,))
        return result
    rows = {}
    for row in _slip_rows(board):
        name = _macro_category(row)
        if name in active:
            rows.setdefault(name, []).append(row)
    filled = {}
    for name in active:
        legs = [leg for row in rows.get(name, [])
                for leg in _macro_legs(row)]
        if legs:
            filled[name] = legs
    core_filled = [name for name in core if name in filled]
    result["core_empty"] = [name for name in core
                            if name not in filled]
    result["core_filled"] = len(core_filled)
    fill_share = len(core_filled) / len(core) if core else None
    empty_share = (len(result["core_empty"]) / len(core)
                   if core else None)
    if fill_share is not None:
        result["fill_share"] = round(fill_share, 4)
        result["empty_share"] = round(empty_share, 4)
    result["three_odds_legs"] = len(filled.get("three_odds") or [])

    booking_coded = _macro_booking_coded(board)
    row_coded = {}
    for name, group in rows.items():
        legs = [leg for row in group if _macro_row_coded(row)
                for leg in _macro_legs(row)]
        if legs or any(_macro_row_coded(row) for row in group):
            row_coded[name] = legs
    if booking_coded is not None:
        result["distinct_basis"] = "verified_booking_code"
        coded = {}
        for name, legs in booking_coded.items():
            # Booking legs win; a coded category whose booking
            # entry carries no legs falls back to its slip legs
            # for fixture identity, never to uncoded rows of a
            # different category.
            coded[name] = legs or filled.get(name) or []
    elif row_coded:
        result["distinct_basis"] = "verified_code"
        coded = row_coded
    else:
        result["distinct_basis"] = "filled_active_prebooking"
        coded = filled
    coded_legs = [leg for legs in coded.values() for leg in legs]
    distinct = {str(leg.get("eventId") or leg.get("event_id"))
                for leg in coded_legs
                if leg.get("eventId") or leg.get("event_id")}
    result["coded_categories"] = len(coded)
    result["coded_legs"] = len(coded_legs)
    result["distinct_fixtures"] = len(distinct)
    distinct_ratio = (len(distinct) / len(coded)) if coded else None
    if distinct_ratio is not None:
        result["distinct_ratio"] = round(distinct_ratio, 4)
    else:
        result["unproven"].append("distinct_fixtures")

    census = board.get("scored_share")
    if not isinstance(census, dict):
        census = {"markets_scored": board.get("markets_scored"),
                  "markets_offered": board.get("markets_offered")}
    scored = census.get("markets_scored")
    offered = census.get("markets_offered")
    logged = census.get("markets_logged_only")
    markets_share = None
    if (not census.get("unavailable")
            and isinstance(scored, (int, float))
            and not isinstance(scored, bool)
            and isinstance(offered, (int, float))
            and not isinstance(offered, bool)
            and offered > 0 and 0 <= scored <= offered
            and (logged is None or logged == offered - scored)):
        markets_share = scored / offered
        result["markets_scored_share"] = round(markets_share, 4)
    else:
        result["unproven"].append("markets_scored")

    def breach(code, message, fix_item, value, floor):
        result["breaches"].append({
            "code": code, "message": message,
            "fix_item": fix_item, "value": value, "floor": floor,
            "withholds": False})

    if fill_share is not None and \
            fill_share < MACRO_FLOORS["core_fill_share"]:
        breach(
            "macro_floor_core_fill",
            "core fill is %d of %d categories (%.1f%%, "
            "absolute core denominator), below the 70%% "
            "main-board floor; empty core: %s"
            % (len(core_filled), len(core), 100.0 * fill_share,
               ", ".join(result["core_empty"]) or "none"),
            "fix item: name why each empty core category failed "
            "to fill and repair the funnel seam, never pad a slip",
            result["fill_share"], MACRO_FLOORS["core_fill_share"])
    if empty_share is not None and \
            empty_share > MACRO_FLOORS["core_empty_share"]:
        breach(
            "macro_floor_core_empty",
            "core empty is %d of %d categories (%.1f%%, "
            "absolute core denominator), above the 30%% "
            "main-board ceiling; empty core: %s"
            % (len(result["core_empty"]), len(core),
               100.0 * empty_share,
               ", ".join(result["core_empty"]) or "none"),
            "fix item: trace each empty core category to its "
            "pool, fence or data seam and fix that seam",
            result["empty_share"],
            MACRO_FLOORS["core_empty_share"])
    if not result["three_odds_legs"]:
        breach(
            "macro_floor_three_odds_empty",
            "3 odds ships empty on a main board; the floor is "
            "zero empty 3 odds slips",
            "fix item: probe the Tier 1 Over 1.5 funnel fixture "
            "by fixture and fix the seam that emptied it",
            0, MACRO_FLOORS["three_odds_empty"])
    elif result["distinct_basis"] != "filled_active_prebooking" \
            and "three_odds" not in coded:
        breach(
            "macro_floor_three_odds_uncoded",
            "3 odds has legs but no verified code on a coded "
            "main board; the free trial code is missing",
            "fix item: fix the booking seam that left 3 odds "
            "uncoded, then rebook once through the journal",
            0, MACRO_FLOORS["three_odds_empty"])
    if distinct_ratio is not None and distinct_ratio < MACRO_FLOORS[
            "distinct_fixtures_per_coded_category"]:
        breach(
            "macro_floor_distinct_fixtures",
            "distinct fixtures are %d across %d coded "
            "categories (%.2f per coded category, basis %s), "
            "below the 0.80 floor; the board repeats too few "
            "fixtures"
            % (len(distinct), len(coded), distinct_ratio,
               result["distinct_basis"]),
            "fix item: widen the lawful pool or allocation so "
            "coded categories cover more distinct fixtures, "
            "never force a pick to raise the ratio",
            result["distinct_ratio"],
            MACRO_FLOORS[
                "distinct_fixtures_per_coded_category"])
    if markets_share is not None and markets_share < MACRO_FLOORS[
            "markets_scored_share"]:
        breach(
            "macro_floor_markets_scored",
            "markets scored share is %.2f%% (%s of %s), below "
            "the 95%% floor"
            % (100.0 * markets_share, scored, offered),
            "fix item: price or honestly classify the unscored "
            "market families until the census reaches 95%%",
            result["markets_scored_share"],
            MACRO_FLOORS["markets_scored_share"])
    return result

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


def _max_two_to_five_product(prices):
    """Best product over two to five of the given prices.

    With positive prices that maximum is a prefix product of
    the prices sorted descending, so it recomputes exactly.
    Fewer than two prices returns None.
    """
    if len(prices) < 2:
        return None
    running = 1.0
    maximum = None
    for index, price in enumerate(sorted(prices, reverse=True)[:5]):
        running *= price
        if index >= 1:
            maximum = running if maximum is None \
                else max(maximum, running)
    return maximum


def _valid_rank_key(key):
    """Optimizer rank key shape, recomputed before it is judged.

    Two numbers, a priority class, five identity strings and
    the negated price. The shape check only rejects malformed
    keys early; the lawful judgement compares the stamped key
    with the key recomputed from the carried ranking inputs.
    """
    return (
        isinstance(key, list) and len(key) == 9
        and all(isinstance(key[i], (int, float))
                and not isinstance(key[i], bool)
                and math.isfinite(float(key[i]))
                for i in (0, 1, 8))
        and type(key[2]) is int
        and all(isinstance(key[i], str) for i in range(3, 8)))


# The standing configured ranked prefix for both three odds
# categories (Peter confirmed Option A, 30 Dec 2026). A searched
# pool proof is lawful only at exactly this prefix size.
CONFIGURED_SEARCH_POOL = 24

# Standing optimizer ranking configuration for both three odds
# categories. A searched proof carrying different ranking
# numbers is not the standing ranking and keeps the alarm.
_RANKING_AGREEMENT_BONUS_PTS = 2.0
_RANKING_COMBINED_BONUS_CAP_PTS = 2.0
_RANKING_PRICE_GAP_MAX_PTS = 25.0

_REJECT_REASONS = frozenset({
    "no_identity", "thin_data", "gate_blocked", "audit_blocked",
    "no_odds", "no_probability", "invalid_probability",
    "price_gap_quarantine", "signed_final_alternative"})

_PROOF_NUMERIC_FIELDS = (
    "odds", "c_hat", "confidence", "p_model_pct", "p_model",
    "raw_prob", "p_market_pct", "p_implied", "implied_prob",
    "tier1_penalty_pts", "home_over15_rate",
    "away_over15_rate", "team_over15_rate",
    "recent_goals_per_match", "shadow_score",
    "btts_implied", "fh_over05_implied")
_PROOF_TEXT_FIELDS = (
    "market", "specifier", "outcome", "kickoff_wat", "league",
    "competition", "country", "country_name", "league_country",
    "category_name", "level", "audit_verdict")
_PROOF_BOOL_FIELDS = (
    "thin_data", "gate_blocked", "audit_blocked", "signed_final")


def _proof_number(value):
    """A carried proof number as a float, None, or invalid.

    Returns (True, float or None) for a lawful carried value
    and (False, None) for anything else. Strings that look
    numeric are invalid here: the honest producer stamps real
    numbers or None.
    """
    if value is None:
        return True, None
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        return False, None
    return True, float(value)


def _proof_leg_core(entry):
    """Validated identity and guard inputs of one proof leg.

    Returns a hashable core tuple for multiset accounting
    against the admitted record, or None when the entry is
    malformed. The core covers every field stamped at
    admission, so a ranking or guard input changed after
    admission no longer matches the admitted leg it claims
    to be.
    """
    if not isinstance(entry, dict):
        return None
    event_id = entry.get("eventId")
    if not isinstance(event_id, str) or not event_id:
        return None
    core = [event_id]
    for field in _PROOF_TEXT_FIELDS:
        value = entry.get(field)
        if value is not None and not isinstance(value, str):
            return None
        core.append(value or "")
    for field in _PROOF_NUMERIC_FIELDS:
        valid, value = _proof_number(entry.get(field))
        if not valid:
            return None
        if field == "tier1_penalty_pts" and value is not None \
                and value < 0:
            return None
        core.append(value)
    labels = entry.get("tier1_labels")
    if not isinstance(labels, list) or any(
            not isinstance(label, str) for label in labels):
        return None
    core.append(tuple(labels))
    for field in _PROOF_BOOL_FIELDS:
        if not isinstance(entry.get(field), bool):
            return None
        core.append(entry[field])
    for field in ("slip_eligible", "board_slip_eligible"):
        value = entry.get(field)
        if value is not None and not isinstance(value, bool):
            return None
        core.append(value)
    return tuple(core)


def _proof_probability(entry, *fields):
    """First carried probability field, mirroring the guard.

    Returns (value or None, invalid). A carried value outside
    zero to one hundred percent is invalid and never falls
    through to an alias field.
    """
    for field in fields:
        value = entry.get(field)
        if value is not None:
            valid, number = _proof_number(value)
            if not valid or not 0.0 < number <= 100.0:
                return None, True
            return number, False
    return None, False


def _proof_reject_reason(entry):
    """Optimizer guard verdict recomputed from carried inputs.

    Mirrors three_odds_optimizer.leg_reject_reason on the
    proof entry fields. The signed-final alternative verdict
    is judged by the caller, because it depends on the other
    admitted legs for the fixture.
    """
    if entry.get("thin_data"):
        return "thin_data"
    if entry.get("slip_eligible") is False \
            or entry.get("board_slip_eligible") is False \
            or entry.get("gate_blocked"):
        return "gate_blocked"
    if str(entry.get("audit_verdict") or "").upper() \
            == "NOT_SUPPORTED" or entry.get("audit_blocked"):
        return "audit_blocked"
    valid, odds = _proof_number(entry.get("odds"))
    if not valid or odds is None or odds <= 1.0:
        return "no_odds"
    c_hat, bad = _proof_probability(entry, "c_hat", "confidence")
    if bad or c_hat is None or not 0 < c_hat < 100:
        return "no_probability"
    _p_model, bad = _proof_probability(
        entry, "p_model_pct", "p_model", "raw_prob")
    if bad:
        return "invalid_probability"
    p_market, bad = _proof_probability(
        entry, "p_market_pct", "p_implied", "implied_prob")
    if bad:
        return "invalid_probability"
    if p_market is not None \
            and c_hat - p_market > _RANKING_PRICE_GAP_MAX_PTS:
        return "price_gap_quarantine"
    return None


def _proof_split_form_bonus(entry):
    """Split and form ranking bonus recomputed from inputs."""
    bonus = 0.0
    for field in ("home_over15_rate", "away_over15_rate",
                  "team_over15_rate"):
        valid, rate = _proof_number(entry.get(field))
        if valid and rate is not None and 0 < rate <= 100.0:
            rate = rate * 100.0 if rate <= 1 else rate
            if rate >= 75.0:
                bonus += 1.0
            elif rate >= 65.0:
                bonus += 0.5
    valid, form = _proof_number(
        entry.get("recent_goals_per_match"))
    if valid and form is not None and form >= 3.0:
        bonus += 1.0
    elif valid and form is not None and form >= 2.7:
        bonus += 0.5
    return min(bonus, 2.0)


def _proof_label_penalty(entry):
    """Label ranking penalty recomputed from carried inputs."""
    valid, stamped = _proof_number(
        entry.get("tier1_penalty_pts"))
    if valid and stamped is not None:
        return stamped
    labels = entry.get("tier1_labels") or []
    penalty = 25.0 * len(labels)
    if not labels and str(
            entry.get("audit_verdict") or "").upper() in (
            "WEAKLY_SUPPORTED", "UNVERIFIABLE"):
        penalty += 25.0
    return penalty


def _proof_shadow_score(entry):
    """Enhanced shadow score recomputed from carried inputs.

    Mirrors three_odds_enhanced.shadow_score: a market and
    model blend, soft boosts for the two implied rates, and
    demotion when the model runs more than five points above
    the market. Returns None when the blend cannot be
    computed from the carried fields.
    """
    valid_pm, p_market = _proof_number(entry.get("p_market_pct"))
    valid_ch, c_hat = _proof_number(entry.get("c_hat"))
    if not valid_pm or not valid_ch or p_market is None \
            or c_hat is None or not 0 < p_market <= 100 \
            or not 0 < c_hat < 100:
        return None
    blend = 0.65 * p_market + 0.35 * c_hat
    boost = 0.0
    for field, floor in (("btts_implied", 50.0),
                         ("fh_over05_implied", 65.0)):
        valid, implied = _proof_number(entry.get(field))
        if not valid or (implied is not None
                         and not 0.0 <= implied <= 100.0):
            return False
        if (implied or 0.0) >= floor:
            boost += 2.0
    valid_pm_model, p_model = _proof_number(
        entry.get("p_model_pct"))
    if not valid_pm_model:
        return False
    excess = (p_model - p_market) if p_model is not None else 0.0
    demoted = excess > 5.0
    score = blend + boost - (excess - 5.0 if demoted else 0.0)
    return round(score, 2)


def _proof_rank_key(entry, category):
    """Ranking key recomputed from carried inputs, or None.

    Mirrors the optimizer ranking exactly: objective and
    score descending, then priority class, kickoff, identity,
    market, outcome, specifier and price descending. The
    objective is the estimated chance for three odds and the
    recomputed shadow score for three odds enhanced, falling
    back to the estimated chance when no shadow score can be
    computed. An entry whose carried shadow score disagrees
    with the recomputed one returns None.
    """
    c_hat, bad = _proof_probability(entry, "c_hat", "confidence")
    if bad or c_hat is None:
        return None
    p_market, bad = _proof_probability(
        entry, "p_market_pct", "p_implied", "implied_prob")
    if bad:
        return None
    valid, odds = _proof_number(entry.get("odds"))
    if not valid or odds is None:
        return None
    valid, bonus_pts = _proof_number(entry.get("bonus_pts"))
    priority = entry.get("priority_class")
    if not valid or bonus_pts is None \
            or type(priority) is not int:
        return None
    # The external bonus and priority class are recomputed
    # from the carried league identity, never trusted as
    # stamped: an invented named-tier bonus on a neutral
    # league, or a demoted priority class on a named league,
    # keeps the alarm. Without the league reader beside the
    # census the ranking cannot be recomputed, so the proof
    # is not lawful here.
    try:
        import goals_rich
    except Exception:  # noqa: BLE001 fail closed on proof
        return None
    probe = {
        "league": entry.get("league"),
        "competition": entry.get("competition"),
        "country": entry.get("country"),
        "country_name": entry.get("country_name"),
        "league_country": entry.get("league_country"),
        "level": entry.get("level"),
        "category": {"name": entry.get("category_name")},
    }
    try:
        expected_bonus = goals_rich.bonus("three_odds", probe)
        expected_priority = goals_rich.priority(probe)[0]
    except Exception:  # noqa: BLE001 fail closed on proof
        return None
    if bonus_pts != expected_bonus \
            or priority != expected_priority:
        return None
    if category == "three_odds_enhanced":
        expected_shadow = _proof_shadow_score(entry)
        if expected_shadow is False:
            return None
        valid, shadow = _proof_number(entry.get("shadow_score"))
        if not valid:
            return None
        if expected_shadow is None:
            if shadow is not None:
                return None
            objective = c_hat
        else:
            if shadow is None \
                    or abs(shadow - expected_shadow) > 1e-9:
                return None
            objective = min(100.0, max(0.01, shadow))
    else:
        objective = c_hat
    rank_bonus = _proof_split_form_bonus(entry)
    if entry.get("agreement") is True:
        rank_bonus += _RANKING_AGREEMENT_BONUS_PTS
    rank_bonus = min(rank_bonus, _RANKING_COMBINED_BONUS_CAP_PTS)
    score = c_hat + rank_bonus - _proof_label_penalty(entry)
    score += bonus_pts
    if p_market is not None:
        excess = c_hat - p_market
        if excess > 5.0:
            score -= excess - 5.0
    return [-objective, -score, priority,
            str(entry.get("kickoff_wat") or ""),
            str(entry.get("eventId") or ""),
            str(entry.get("market") or ""),
            str(entry.get("outcome") or ""),
            str(entry.get("specifier") or ""),
            -odds]


def _lawful_band_unreachable(slip, category, reason):
    """Structured proof for a lawful three odds band empty.

    Returns the warning message when the slip builder proof
    shows the empty is mathematically lawful, else None and
    the oracle alarm stands. Every field is required and
    cross-checked, so neither reason text nor a stamped
    maximum is trusted on its own.

    Two proof shapes are lawful. The searched pool shape
    (2 Jan 2027) judges the ranked prefix the optimizer
    actually searched: the prefix must match the configured
    24, the recomputed best two to five leg product inside
    the searched prices must sit below 3.00, and every
    parity exclusion after qualification must be named, with
    qualified exactly admitted plus excluded. Every admitted
    leg is accounted by identity as searched, beyond the
    prefix, or rejected by the optimizer guard with a named
    reason, and the census recomputes the guard verdict and
    the ranking from the carried inputs, so an invented rank
    key, a swapped searched leg, or an admitted leg missing
    from the account keeps the alarm. Legs beyond
    the prefix reaching the band do not make the empty a
    defect, because the standing prefix is never widened
    here. The older whole pool shape stays lawful when every
    qualified leg was admitted with no exclusion and even the
    full admitted maximum is below 3.00, which also bounds
    any searched subset. Missing or inconsistent proof, a
    reachable searched pool, a prefix that does not match
    the configuration, or an unnamed exclusion keeps the
    alarm. Calibrated pool exclusions are the standing
    Tier 1 gates applied before qualification; they ride in
    the proof for audit and are never widened here.
    """
    if category not in ("three_odds", "three_odds_enhanced"):
        return None
    if "band unreachable" not in str(reason or "").lower():
        return None
    proof = slip.get("tier1_pool_proof")
    if not isinstance(proof, dict):
        return None
    counts = {}
    for field in ("qualified_count", "admitted_count",
                  "excluded_count"):
        value = proof.get(field)
        if type(value) is not int or value < 0:
            return None
        counts[field] = value
    qualified = counts["qualified_count"]
    admitted = counts["admitted_count"]
    excluded = counts["excluded_count"]
    slip_qualified = _qualified(slip)
    if slip_qualified is not None \
            and slip_qualified != qualified:
        return None
    if admitted < 2:
        return None
    calibrated = proof.get("calibrated_pool_exclusions")
    if not isinstance(calibrated, dict) or any(
            type(amount) is not int or amount <= 0
            for amount in calibrated.values()):
        return None
    if proof.get("parity_checked") is not True:
        return None
    if proof.get("min_legs") != 2 or proof.get("max_legs") != 5:
        return None
    band_floor = proof.get("band_floor")
    if isinstance(band_floor, bool) \
            or not isinstance(band_floor, (int, float)) \
            or float(band_floor) != 3.0:
        return None
    odds = proof.get("admitted_leg_odds")
    if not isinstance(odds, list) or len(odds) != admitted:
        return None
    prices = []
    for price in odds:
        valid, number = _proof_number(price)
        if not valid:
            return None
        prices.append(number)

    if "searched_pool_proof" in proof:
        # A rejected admitted leg may carry no usable price;
        # the searched account judges each admitted leg, so a
        # missing price is lawful only on a leg the guard
        # rejected for that reason.
        return _lawful_searched_pool(
            proof, category, qualified, admitted, excluded,
            prices)
    if any(price is None or price <= 1.0 for price in prices):
        return None

    if admitted != qualified or excluded != 0:
        return None
    if proof.get("exclusion_reasons") != {}:
        return None
    maximum = _max_two_to_five_product(prices)
    stamped = proof.get("max_reachable_combined_odds")
    if isinstance(stamped, bool) \
            or not isinstance(stamped, (int, float)) \
            or not math.isfinite(float(stamped)):
        return None
    stamped = float(stamped)
    if maximum is None or maximum >= 3.0 or stamped >= 3.0 \
            or abs(stamped - maximum) > 0.0001:
        return None
    basis = ("all_admitted_legs_product" if admitted < 5
             else "best_2_to_5_leg_combination")
    if proof.get("max_reachable_basis") != basis:
        return None
    printed = ("%.4f" % stamped).rstrip("0").rstrip(".")
    return (
        "%s ships empty and is unavailable today: lawful band "
        "unreachable with %d qualified leg(s), %d admitted, "
        "%d excluded after qualification, maximum reachable "
        "combined odds %s below the 3.00 band floor; every "
        "qualified Tier 1 leg reached the pool the optimizer "
        "searched, so no lawful two to five leg combination "
        "reaches the band without padding or widening the "
        "standing Tier 1 fences; no slip, no code, never "
        "padded" % (category, qualified, admitted, excluded,
                    printed))


def _lawful_searched_pool(proof, category, qualified, admitted,
                          excluded, admitted_prices):
    """Lawful warning from the optimizer searched pool proof.

    Any missing, inconsistent or reachable field returns None
    and the oracle alarm stands.
    """
    searched = proof.get("searched_pool_proof")
    if not isinstance(searched, dict):
        return None
    if proof.get("configured_search_pool") \
            != CONFIGURED_SEARCH_POOL:
        return None
    if qualified != admitted + excluded:
        return None
    reasons = proof.get("exclusion_reasons")
    if not isinstance(reasons, dict):
        return None
    if excluded == 0:
        if reasons != {}:
            return None
    elif not reasons or any(
            not isinstance(name, str) or not name.strip()
            or type(amount) is not int or amount <= 0
            for name, amount in reasons.items()) \
            or sum(reasons.values()) < excluded:
        # An unnamed parity exclusion is never lawful: every
        # excluded leg must carry at least one named reason.
        return None
    for field in ("search_pool", "clean_count", "searched_count",
                  "excluded_beyond_prefix_count",
                  "rejected_count"):
        if type(searched.get(field)) is not int \
                or searched[field] < 0:
            return None
    if searched["search_pool"] != CONFIGURED_SEARCH_POOL:
        return None
    clean = searched["clean_count"]
    searched_count = searched["searched_count"]
    beyond = searched["excluded_beyond_prefix_count"]
    rejected_count = searched["rejected_count"]
    if searched_count < 2 \
            or searched_count != min(
                CONFIGURED_SEARCH_POOL, clean) \
            or beyond != clean - searched_count \
            or clean + rejected_count != admitted:
        # Every admitted leg is clean or rejected. A clean
        # count below the admitted count with the difference
        # accounted nowhere is exactly the hiding shape this
        # proof exists to refuse.
        return None
    ranking = searched.get("ranking")
    if not isinstance(ranking, dict):
        return None
    expected_objective = (
        "shadow_score" if category == "three_odds_enhanced"
        else None)
    if ranking.get("objective_key") != expected_objective:
        return None
    for field, expected in (
            ("agreement_bonus_pts",
             _RANKING_AGREEMENT_BONUS_PTS),
            ("combined_rank_bonus_cap_pts",
             _RANKING_COMBINED_BONUS_CAP_PTS),
            ("price_gap_max_pts",
             _RANKING_PRICE_GAP_MAX_PTS)):
        valid, value = _proof_number(ranking.get(field))
        if not valid or value != expected:
            return None
    agreement_ids = proof.get("agreement_event_ids")
    if not isinstance(agreement_ids, list) or any(
            not isinstance(event_id, str) or not event_id
            for event_id in agreement_ids):
        return None
    agreement_set = set(agreement_ids)
    admitted_legs = proof.get("admitted_legs")
    searched_legs = searched.get("searched_legs")
    beyond_legs = searched.get("beyond_prefix_legs")
    rejected_legs = searched.get("rejected_legs")
    if not isinstance(admitted_legs, list) \
            or len(admitted_legs) != admitted \
            or not isinstance(searched_legs, list) \
            or len(searched_legs) != searched_count \
            or not isinstance(beyond_legs, list) \
            or len(beyond_legs) != beyond \
            or not isinstance(rejected_legs, list) \
            or len(rejected_legs) != rejected_count:
        return None
    admitted_cores = []
    for entry, price in zip(admitted_legs, admitted_prices):
        core = _proof_leg_core(entry)
        if core is None:
            return None
        valid, entry_price = _proof_number(entry.get("odds"))
        if not valid or entry_price != price:
            return None
        admitted_cores.append(core)
    partition = searched_legs + beyond_legs + rejected_legs
    partition_cores = [_proof_leg_core(entry)
                       for entry in partition]
    if any(core is None for core in partition_cores):
        return None
    # Multiset accounting against the admitted record stamped
    # before the optimizer ran: each admitted leg appears
    # exactly once as searched, beyond the prefix, or
    # rejected, with the same identity and inputs. A missing,
    # duplicated, unknown or altered leg breaks the account.
    remaining = {}
    for core in admitted_cores:
        remaining[core] = remaining.get(core, 0) + 1
    for core in partition_cores:
        if remaining.get(core, 0) <= 0:
            return None
        remaining[core] -= 1
    if any(remaining.values()):
        return None
    signed_fixtures = {
        entry["eventId"] for entry in partition
        if entry.get("signed_final") is True}
    for entry in partition:
        if not isinstance(entry.get("agreement"), bool) \
                or entry["agreement"] != (
                    entry["eventId"] in agreement_set):
            return None
    clean_legs = searched_legs + beyond_legs
    clean_keys = []
    for entry in clean_legs:
        if entry.get("reject_reason") is not None:
            return None
        if _proof_reject_reason(entry) is not None:
            return None
        if entry["eventId"] in signed_fixtures \
                and entry.get("signed_final") is not True:
            return None
        key = _proof_rank_key(entry, category)
        if key is None:
            return None
        clean_keys.append(key)
    # The searched legs must be exactly the first legs of the
    # ranking recomputed from the carried inputs, in order.
    ranked_order = sorted(
        range(len(clean_legs)),
        key=lambda index: clean_keys[index])
    if ranked_order != list(range(len(clean_legs))):
        return None
    rejected_reasons = {}
    for entry in rejected_legs:
        reason = entry.get("reject_reason")
        if reason not in _REJECT_REASONS \
                or entry.get("bonus_pts") is not None \
                or entry.get("priority_class") is not None:
            return None
        guard_reason = _proof_reject_reason(entry)
        if guard_reason is not None:
            if reason != guard_reason:
                return None
        elif reason != "signed_final_alternative" \
                or entry["eventId"] not in signed_fixtures \
                or entry.get("signed_final") is True:
            return None
        rejected_reasons[reason] = \
            rejected_reasons.get(reason, 0) + 1
    searched_odds = searched.get("searched_leg_odds")
    if not isinstance(searched_odds, list) \
            or len(searched_odds) != searched_count:
        return None
    searched_prices = []
    for price, entry in zip(searched_odds, searched_legs):
        valid, number = _proof_number(price)
        valid_entry, entry_price = _proof_number(
            entry.get("odds"))
        if not valid or not valid_entry or number is None \
                or number <= 1.0 or number != entry_price:
            return None
        searched_prices.append(number)
    maximum = _max_two_to_five_product(searched_prices)
    stamped = searched.get("searched_max_product")
    if isinstance(stamped, bool) \
            or not isinstance(stamped, (int, float)) \
            or not math.isfinite(float(stamped)):
        return None
    stamped = float(stamped)
    if maximum is None or maximum >= 3.0 or stamped >= 3.0 \
            or abs(stamped - maximum) > 0.0001:
        return None
    if searched.get("no_excluded_outranked_prefix_tail") \
            is not True:
        return None
    tail_key = searched.get("prefix_tail_rank_key")
    if not _valid_rank_key(tail_key) \
            or tail_key != clean_keys[searched_count - 1]:
        # The stamped tail key must be the recomputed key of
        # the last searched leg, never an invented key that
        # merely sits below the best excluded key.
        return None
    best_excluded_key = searched.get("best_excluded_rank_key")
    if beyond == 0:
        if best_excluded_key is not None:
            return None
    elif not _valid_rank_key(best_excluded_key) \
            or best_excluded_key != clean_keys[searched_count] \
            or best_excluded_key < tail_key:
        return None
    printed = ("%.4f" % stamped).rstrip("0").rstrip(".")
    named = ", ".join(
        "%s=%d" % (name, reasons[name])
        for name in sorted(reasons)) or "none"
    rejected_named = ", ".join(
        "%s=%d" % (name, rejected_reasons[name])
        for name in sorted(rejected_reasons)) or "none"
    return (
        "%s ships empty and is unavailable today: lawful band "
        "unreachable with %d qualified leg(s), %d admitted, "
        "%d excluded after qualification with named parity "
        "reasons (%s); every admitted leg is accounted as "
        "%d searched, %d beyond the ranked prefix and %d "
        "rejected by the optimizer guard with named reasons "
        "(%s); the optimizer searched its configured ranked "
        "prefix of %d from %d clean leg(s), no clean leg "
        "beyond the prefix outranked the prefix tail, and "
        "the maximum searched combined odds %s is below the "
        "3.00 band floor, so no lawful two to five leg "
        "combination inside the searched prefix reaches the "
        "band without padding or widening the standing "
        "prefix; no slip, no code, never padded"
        % (category, qualified, admitted, excluded, named,
           searched_count, beyond, rejected_count,
           rejected_named, searched_count, clean, printed))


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
        # Exclusion records are part of the true empty reason.
        # Lane 183 read nonsenior empty with two qualified legs
        # excluded as odds_stale_no_reprice in slips.json,
        # while the funnel reported no named lawful reason
        # because the exclusions list never reached the
        # category reason. Stale odds with no reprice is a
        # named defect, never a lawful escape, so the counts
        # ride into the reason and the defect alarm below
        # still fires.
        exclusion_counts = {}
        malformed_exclusions = set()

        def positive_count(amount):
            # Only a positive whole count is evidence that a
            # leg was excluded. Zero, negative, boolean,
            # fractional and string amounts are malformed:
            # named on the category record, never rendered
            # into the empty reason as defect evidence for an
            # exclusion that did not happen (lane 186
            # finding 6).
            if isinstance(amount, bool):
                return None
            if isinstance(amount, int):
                return amount if amount > 0 else None
            if isinstance(amount, float) \
                    and amount.is_integer() and amount > 0:
                return int(amount)
            return None

        raw_exclusions = slip.get("exclusions")
        if isinstance(raw_exclusions, dict):
            for name, amount in raw_exclusions.items():
                if isinstance(amount, (list, tuple)):
                    amount = len(amount)
                count = positive_count(amount)
                if count is None:
                    malformed_exclusions.add(str(name))
                else:
                    exclusion_counts[str(name)] = count
        elif isinstance(raw_exclusions, (list, tuple)):
            for entry in raw_exclusions:
                if isinstance(entry, dict):
                    name = (entry.get("reason")
                            or entry.get("code")
                            or entry.get("exclusion_reason")
                            or entry.get("name"))
                else:
                    name = entry
                if name:
                    exclusion_counts[str(name)] = (
                        exclusion_counts.get(str(name), 0) + 1)
        raw_counts = slip.get("exclusion_counts")
        if isinstance(raw_counts, dict):
            for name, amount in raw_counts.items():
                count = positive_count(amount)
                if count is None:
                    malformed_exclusions.add(str(name))
                else:
                    exclusion_counts[str(name)] = max(
                        exclusion_counts.get(str(name), 0),
                        count)
        malformed_exclusions -= set(exclusion_counts)
        if exclusion_counts:
            rendered = ", ".join(
                "%s=%d" % (name, exclusion_counts[name])
                for name in sorted(exclusion_counts)
                if "%s=%d" % (name, exclusion_counts[name])
                not in reason)
            if rendered:
                reason = ((reason.rstrip() + " ") if reason
                          else "") + "Exclusions: " + rendered + "."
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
            "exclusion_counts": exclusion_counts,
            "malformed_exclusion_counts": sorted(
                malformed_exclusions),
            "suspended": category in suspended,
            "tier1_pool_proof": slip.get("tier1_pool_proof"),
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
        # unreachable with a fenced qualified leg was the
        # 24 Dec 2026 defect. The one exception is a three
        # odds empty whose structured Tier 1 pool proof shows
        # the searched ranked prefix cannot reach the 3.00
        # band floor and every parity exclusion is named, as
        # on 25 Dec 2026 and 2 Jan 2027: that empty is
        # mathematically lawful, so it records a named
        # warning and the board prints the category
        # unavailable with no code. Missing or inconsistent
        # proof keeps the alarm.
        duplicate = "identical leg set" in text
        lawful_band = None
        if not duplicate:
            lawful_band = _lawful_band_unreachable(
                slip, category, reason)
        if lawful_band is not None:
            message = lawful_band
            if oracle_fill > 0:
                message += ("; the Oracle card fills its "
                            "family with %d fixture(s) in "
                            "the same run" % oracle_fill)
            warnings.append({
                "code": "lawful_band_unreachable",
                "message": message,
                "category": category})
        elif oracle_fill > 0 and not duplicate:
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
                    or (name in ("attack_rating", "combined_xg",
                                 "corner_lambda")
                        and rec.get("present", 0) > 0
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
    # Constant judges numeric signal fields only. Categorical
    # provenance such as xg_kind real and xg_source backfill_xg
    # is constant by construction on a healthy slate where every
    # landed value came through one path, and alarming on it
    # withholds the board for succeeding. Dead still judges
    # every field: zero present is a feed failure either way.
    constant_fields = {"attack_rating", "combined_xg",
                       "corner_lambda"}
    for name, rec in sorted(fields.items()):
        total = rec["total"] or 0
        if not judged or total < 10:
            continue
        dead = rec["present"] == 0
        constant = (name in constant_fields
                    and rec["present"] > 0
                    and rec["unique"] == 1)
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

    # Macro floors: breaches are warnings with fix items, never
    # alarms, because the release gate withholds on alarms and
    # Peter rule is breach opens a fix item, never withholds
    # alone and never changes a pick.
    macro = macro_floors(board)
    for breach in macro["breaches"]:
        warnings.append({
            "code": "macro_floor_breach",
            "message": breach["message"] + "; "
                       + breach["fix_item"]
                       + "; never withholds by itself",
            "macro_code": breach["code"],
            "fix_item": breach["fix_item"]})

    return {
        "seams": seams,
        "categories": categories,
        "consumed_fields": fields,
        "oracle_families": oracle_families,
        "oracle_source": oracle_source,
        "macro_floors": macro,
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
        if entry.get("code") == "macro_floor_breach":
            continue  # printed once in the macro section below
        lines.append("Funnel warning " + entry["code"] + ": "
                     + entry["message"])
    macro = census.get("macro_floors") or {}
    if macro.get("judged"):
        lines.append(
            "Macro floors (main board, core denominator %d): "
            "fill %s, empty %s, distinct %s per coded category "
            "(basis %s), 3 odds legs %s, markets scored %s; "
            "unproven %s."
            % (macro.get("core_total"), macro.get("fill_share"),
               macro.get("empty_share"),
               macro.get("distinct_ratio"),
               macro.get("distinct_basis"),
               macro.get("three_odds_legs"),
               macro.get("markets_scored_share"),
               ", ".join(macro.get("unproven") or []) or "none"))
        for breach in macro.get("breaches") or []:
            lines.append(
                "MACRO FLOOR ALARM " + breach["code"] + ": "
                + breach["message"] + "; " + breach["fix_item"]
                + "; never withholds by itself.")
    if not census.get("alarms") and not macro.get("breaches"):
        lines.append("Funnel census: no alarm.")
    elif not census.get("alarms"):
        lines.append(
            "Funnel census: no withholding alarm; macro "
            "breaches above are fix items only.")
    return lines
