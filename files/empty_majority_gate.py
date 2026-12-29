"""Shared feasible-core empty-majority gate.

Peter decision, 23 Dec 2026 18:22 WAT, extended 28 Dec 2026:
twenty-six active slip categories. Thirteen core categories
carry the daily product promise and form the only empty-majority
denominator. Thirteen optional categories, including the five
Best 40 categories, still build and book when lawful, need a
plain reason when empty, and never dilute or trigger the
majority count. Oracle thin alone never blocks the board.
Six categories are retired for new boards. Historical rows stay
readable when the board record predates this config version.

A core category leaves the denominator only when this module
recomputes impossibility from the frozen lawful pool record.
Builder reason text is evidence to read, never proof by itself.
When no recomputable pool record exists, every core category stays
in the denominator.
"""
import itertools
import math
import re

import three_odds_optimizer as _three_odds_opt


CONFIG_VERSION = "empty-majority-core-2026-12-28-v2"
BAND_CATEGORIES = ("three_odds", "three_odds_enhanced")
CORE_CATEGORIES = (
    "three_odds", "lottery_ticket", "steady_2", "steady_5",
    "bold_10", "bold_20", "long_50", "long_100",
    "banker_treble", "single_pick", "singles_basket",
    "goal_rush", "corners_10",
)
OPTIONAL_CATEGORIES = (
    "three_odds_enhanced", "halves_10", "value_picks",
    "clean_sheet", "ev_plus_six", "xg_10", "nonsenior",
    "overnight",
    # Best 40 five, Peter 28 Dec 2026. Optional gate class:
    # short or empty with the reason named, never withhold.
    "oracle_best_40", "goat_best_40", "oracle_goat_best_40",
    "agreement_best_40", "arbiter_best_40",
)
BEST40_CATEGORIES = (
    "oracle_best_40", "goat_best_40", "oracle_goat_best_40",
    "agreement_best_40", "arbiter_best_40",
)
RETIRED_CATEGORIES = (
    "top_3_slip_score", "top_5_slip_score", "top_8_slip_score",
    "non_under_three", "verified_three", "plus_line_away_five",
)
ACTIVE_CATEGORIES = CORE_CATEGORIES + OPTIONAL_CATEGORIES
OVERLAP_EXEMPT_CATEGORIES = frozenset(
    OPTIONAL_CATEGORIES + ("lottery_ticket", "singles_basket"))

TARGET_ODDS = {
    "three_odds": 3.0, "steady_2": 2.0, "steady_5": 5.0,
    "bold_10": 10.0, "bold_20": 20.0, "long_50": 50.0,
    "long_100": 100.0,
}
MINIMUM_LEGS = {
    "three_odds": 2, "lottery_ticket": 1, "steady_2": 2,
    "steady_5": 5, "bold_10": 8, "bold_20": 10,
    "long_50": 14, "long_100": 18, "banker_treble": 3,
    "single_pick": 1, "singles_basket": 1,
    # Goal Rush and Corners Rush 10 have no minimum in the
    # existing config. One lawful category leg is the policy
    # minimum. No higher bar is invented here.
    "goal_rush": 1, "corners_10": 1,
}
MAXIMUM_LEGS = {
    "three_odds": 5, "lottery_ticket": 50, "steady_2": 2,
    "steady_5": 8, "bold_10": 12, "bold_20": 16,
    "long_50": 20, "long_100": 30, "banker_treble": 3,
    "single_pick": 1, "singles_basket": 10,
    "goal_rush": 8, "corners_10": 10,
}
BOARD_TYPES = ("main", "remaining-fixtures", "early")
DISPLAY_ALIASES = {
    "3_odds": "three_odds",
    "3_0_odds_enhanced": "three_odds_enhanced",
    "double_pick": "steady_2",
    "steady_2": "steady_2",
    "corners_10": "corners_10",
    "corners_rush_10": "corners_10",
    "singles_basket_separate_codes": "singles_basket",
    "ev_6": "ev_plus_six",
    "ev_six": "ev_plus_six",
    "ev_plus_6": "ev_plus_six",
    "top_3_by_slip_score": "top_3_slip_score",
    "top_3_by_slip_score_provisional": "top_3_slip_score",
    "short_5_by_slip_score": "top_5_slip_score",
    "short_5_by_slip_score_provisional": "top_5_slip_score",
    "top_8_by_slip_score": "top_8_slip_score",
    "top_8_by_slip_score_provisional": "top_8_slip_score",
    "top_8_by_slip_score_provisional_step_up_only":
        "top_8_slip_score",
    "non_under_three": "non_under_three",
    "verified_three": "verified_three",
    "plus_line_away_five": "plus_line_away_five",
    "lottery_ticket": "lottery_ticket",
    "steady_5": "steady_5", "bold_10": "bold_10",
    "bold_20": "bold_20", "long_50": "long_50",
    "long_100": "long_100", "long_100_plus": "long_100",
    "banker_treble": "banker_treble",
    "single_pick": "single_pick",
    "singles_basket": "singles_basket",
    "goal_rush": "goal_rush", "halves_10": "halves_10",
    "value_picks": "value_picks", "clean_sheet": "clean_sheet",
    "xg_10": "xg_10", "nonsenior": "nonsenior",
    "overnight": "overnight",
    "oracle_best_40": "oracle_best_40",
    "oracle_only_best_40": "oracle_best_40",
    "goat_best_40": "goat_best_40",
    "goat_only_best_40": "goat_best_40",
    "oracle_goat_best_40": "oracle_goat_best_40",
    "oracle_and_goat_best_40": "oracle_goat_best_40",
    "agreement_best_40": "agreement_best_40",
    "oracle_and_goat_agreement_40": "agreement_best_40",
    "arbiter_best_40": "arbiter_best_40",
}
# Legacy rerun categories are historical records, not daily
# board categories. They stay readable in partial old files and
# never enter the active category denominator.
HISTORICAL_RERUN_CATEGORIES = frozenset({
    "top_10", "top_40", "over15_3odds", "top_5", "hundred_odds",
    "thousand_odds", "twenty_thousand_odds", "defensible_10",
    "match_result_10"})


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _spec(config):
    spec = ((config or {}).get("global") or {}).get(
        "empty_majority_gate") or {}
    core = tuple(spec.get("core") or CORE_CATEGORIES)
    optional = tuple(spec.get("optional") or OPTIONAL_CATEGORIES)
    retired = tuple(spec.get("retired") or RETIRED_CATEGORIES)
    # Category gate_class fields are the explicit config record.
    # They must agree with the global lists when both are present;
    # disagreement is returned as a defect by assess().
    class_core = tuple(
        c.get("name") for c in (config or {}).get("categories") or []
        if isinstance(c, dict) and c.get("gate_class") == "core")
    class_optional = tuple(
        c.get("name") for c in (config or {}).get("categories") or []
        if isinstance(c, dict) and c.get("gate_class") == "optional")
    return {
        "version": spec.get("version") or CONFIG_VERSION,
        "core": core, "optional": optional, "retired": retired,
        "class_core": class_core, "class_optional": class_optional,
        "coded_core_floor": int(spec.get("coded_core_floor") or 4),
        "main_collapse_eligible_minimum": int(
            spec.get("main_collapse_eligible_minimum") or 20),
        "main_collapse_impossible_minimum": int(
            spec.get("main_collapse_impossible_minimum") or 7),
    }


def _rows(slips_doc):
    if isinstance(slips_doc, dict) and isinstance(
            slips_doc.get("slips"), list):
        return [r for r in slips_doc["slips"] if isinstance(r, dict)]
    if isinstance(slips_doc, dict) and isinstance(
            slips_doc.get("slips"), dict):
        return [dict(v or {}, category=k)
                for k, v in slips_doc["slips"].items()
                if isinstance(v, dict)]
    if isinstance(slips_doc, dict):
        return [dict(v or {}, category=k)
                for k, v in slips_doc.items()
                if isinstance(v, dict) and (
                    "legs" in v or "singles" in v)]
    if isinstance(slips_doc, list):
        return [r for r in slips_doc if isinstance(r, dict)]
    return []


def _category(row):
    category = str((row or {}).get("category") or "").strip()
    if not category:
        category = re.sub(
            r"[^a-z0-9]+", "_",
            str((row or {}).get("name") or "").lower()).strip("_")
    else:
        category = re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_")
    # Achieved-odds display names and separate-code indexes are
    # presentation, not new categories. Strip only those exact
    # suffix shapes; plain numeric category names stay intact.
    category = re.sub(
        r"_achieved_[0-9]+(?:_[0-9]+)?_odds$", "", category)
    category = re.sub(
        r"^singles_basket_separate_codes_\d+$",
        "singles_basket", category)
    category = DISPLAY_ALIASES.get(category, category)
    category = re.sub(r"_part\d+$", "", category)
    if re.fullmatch(r"singles_basket_\d+", category):
        category = "singles_basket"
    return category


def canonical_category(name, entry=None):
    """One category identity for slips, booking and postbooking."""
    row = dict(entry or {})
    if not row.get("category"):
        row["name"] = name
    return _category(row)


def booking_entry_verified(entry):
    """A minted code counts only when reload did not fail.

    Historical entries without a verified field stay readable.
    An explicit verified false, reload mismatch, unproven alias
    or trimmed reload never counts as coded, even when booked
    legs are recorded as evidence.
    """
    entry = entry or {}
    if entry.get("verified") is False:
        return False
    error = str(entry.get("error") or "").lower()
    return not any(marker in error for marker in (
        "reload mismatch", "alias unproven", "still trimmed",
        "trimmed on reload"))


def _legs(row):
    legs = (row or {}).get("legs") or (row or {}).get("selections") or []
    return [leg for leg in legs if isinstance(leg, dict)]


def _combined(row, legs):
    value = _num((row or {}).get("combined_odds"))
    if value is not None:
        return value
    if not legs:
        return None
    product = 1.0
    for leg in legs:
        odds = _num(leg.get("odds"))
        if odds is None or odds <= 1.0:
            return None
        product *= odds
    return product


def _row_filled(category, row):
    if category == "singles_basket":
        singles = (row or {}).get("singles") or []
        if any(isinstance(s, dict) and (s.get("legs") or [])
               for s in singles):
            return True
    legs = _legs(row)
    if not legs:
        return False
    # Below half its target is filled under its achieved name
    # since Peter discarded below-half suppression on
    # 24 Dec 2026. It never counts as empty here.
    return True


def _reason(row):
    return str((row or {}).get("empty_reason")
               or (row or {}).get("shortfall")
               or (row or {}).get("note") or "").strip()


def _qualified(row):
    value = (row or {}).get("qualified")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        value = ((row or {}).get("pool_counts") or {}).get("qualified")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    match = re.search(r"(\d+)\s+qualified", _reason(row))
    return int(match.group(1)) if match else None


def _pool_legs(raw):
    legs = []
    seen = set()
    for item in raw or []:
        if isinstance(item, dict):
            leg = dict(item)
        else:
            odds = _num(item)
            if odds is None:
                continue
            leg = {"odds": odds}
        odds = _num(leg.get("odds"))
        if odds is None or odds <= 1.0:
            continue
        key = (str(leg.get("eventId") or leg.get("event_id") or ""),
               odds, _num(leg.get("c_hat")),
               _num(leg.get("confidence")),
               _num(leg.get("p_model_pct")), _num(leg.get("p_model")),
               _num(leg.get("p_market_pct")),
               _num(leg.get("p_implied")),
               str(leg.get("market") or ""),
               str(leg.get("specifier") or ""),
               str(leg.get("outcome") or ""),
               leg.get("arbiter_final"), str(leg.get("source") or ""),
               bool(leg.get("thin_data")),
               leg.get("slip_eligible"), leg.get("board_slip_eligible"),
               # rule-map: D25 effect=eligibility
               leg.get("gate_blocked"), leg.get("audit_blocked"),
               str(leg.get("audit_verdict") or ""),
               _num(leg.get("blend")), _num(leg.get("shadow_score")))
        if key in seen:
            continue
        seen.add(key)
        legs.append(leg)
    return legs

def _best_product(legs, minimum, maximum):
    best_by_fixture = {}
    anonymous = []
    for leg in legs:
        odds = _num(leg.get("odds"))
        event_id = str(leg.get("eventId") or leg.get("event_id") or "")
        if event_id:
            if odds > best_by_fixture.get(event_id, 0):
                best_by_fixture[event_id] = odds
        else:
            anonymous.append(odds)
    odds_list = sorted(list(best_by_fixture.values()) + anonymous,
                       reverse=True)
    if len(odds_list) < minimum:
        return None
    best = None
    product = 1.0
    for index, value in enumerate(odds_list[:maximum], 1):
        product *= value
        if index >= minimum:
            best = product if best is None else max(best, product)
    return best

def _three_odds_feasible(legs, build=None):
    """Mirror the optimizer contract for the three-to-below-four band.

    Feasibility uses the same clean pool construction as the
    optimizer: every priced option per fixture stays visible,
    options for one fixture never combine with themselves, no
    fixed 2.10 cap, and a combination counts only when its joint
    meets the joint floor and any fifth leg meets the fifth floor.
    """
    rows = []
    for leg in legs or []:
        odds = _num(leg.get("odds"))
        if odds is None:
            odds = _num(leg.get("ft_over15_odds"))
        # rule-map: D25 effect=eligibility
        if odds is None or odds <= 1.0:
            continue
        # Carry the frozen fields exactly as recorded: c_hat,
        # p_model and p_implied keep their own values and a
        # missing probability stays missing. Copying one
        # probability into another field would let the gate judge
        # a pool the builder never had.
        row = dict(leg)
        row["ft_over15_odds"] = odds
        rows.append(row)
    result = _three_odds_opt.optimize(rows, build or {})
    if result.get("book") and result.get("product") is not None:
        return True, result.get("product")
    build = build or {}
    opt_cfg = build.get("optimizer") or {}
    # rule-map: D25 effect=eligibility
    minimum = int(opt_cfg.get("min_legs") or build.get("min_legs") or 2)
    # rule-map: D25 effect=eligibility
    maximum = int(build.get("cap") or opt_cfg.get("cap") or 5)
    # rule-map: D25 effect=eligibility
    return False, _best_product(legs, minimum, maximum)

def _feasibility(category, raw_pool, config):
    """(feasible, proof sentence). No pool record means feasible."""
    if raw_pool is None:
        return True, "no frozen lawful pool record, so the category stays in the denominator"
    legs = _pool_legs(raw_pool)
    cat = next((c for c in (config or {}).get("categories") or []
                if isinstance(c, dict) and c.get("name") == category),
               {})
    build = cat.get("build") or {}
    minimum = int(build.get("min_legs") or MINIMUM_LEGS.get(category, 1))
    maximum = int(cat.get("max_legs") or MAXIMUM_LEGS.get(category, 50))
    if category in BAND_CATEGORIES:
        feasible, proof = _three_odds_feasible(legs, build)
        if feasible:
            return True, "a lawful two to five leg combination reaches %.4f odds inside the three to below four band" % proof
        return False, "best lawful subset proof number is %s odds from %d lawful leg(s), with no combination inside the three to below four band" % (
            ("%.4f" % proof) if proof is not None else "none", len(legs))
    fixture_count = len({
        str(leg.get("eventId") or leg.get("event_id") or index)
        for index, leg in enumerate(legs)})
    if fixture_count < minimum:
        return False, "%d lawful leg(s) cannot meet the minimum of %d leg(s)" % (
            fixture_count, minimum)
    target = _num(build.get("target")) or TARGET_ODDS.get(category)
    if target:
        best = _best_product(legs, minimum, maximum)
        # Peter discarded below-half suppression on 24 Dec
        # 2026. A slip below half its target books under its
        # achieved name, so it is feasible whenever the leg
        # minimum can be met.
        return True, "best lawful subset proof number is %s odds against a %.0f odds target, and below half books under the achieved name" % (
            ("%.4f" % best) if best is not None else "none", target)
    return True, "%d lawful leg(s) meet the minimum of %d leg(s)" % (
        fixture_count, minimum)


def _booking_coded(booking_doc):
    coded = {}
    entries = []
    slips = (booking_doc or {}).get("slips") or {}
    if isinstance(slips, dict):
        entries = [(str(k), v) for k, v in slips.items()
                   if isinstance(v, dict)]
    elif isinstance(slips, list):
        entries = [(str(v.get("name") or i), v)
                   for i, v in enumerate(slips) if isinstance(v, dict)]
    # Booking manifests use legs instead of booked_legs.
    manifest = ((booking_doc or {}).get("booking_manifest") or {})
    for entry in manifest.get("slips") or []:
        if isinstance(entry, dict):
            entries.append((str(entry.get("category")
                                or entry.get("display_name") or ""),
                            entry))
    for name, entry in entries:
        category = _category(dict(entry, category=(
            entry.get("category") or name)))
        legs = entry.get("booked_legs") or entry.get("legs") or []
        total = _num(entry.get("totalOdds"))
        if total is None:
            total = _num(entry.get("total_odds"))
        target = TARGET_ODDS.get(category)
        is_coded = (bool(entry.get("code")) and bool(legs)
                    and entry.get("code_claim") is not False
                    and not entry.get("alias_of")
                    and booking_entry_verified(entry))
        # Below half its target still counts as coded since
        # 24 Dec 2026, because it books under its achieved
        # name. The target and total stay read above so the
        # record can name them, and neither suppresses it.
        coded[category] = coded.get(category, False) or is_coded
    return coded


def assess(slips_doc, stage="prebooking", board_type=None,
           eligible_count=None, lawful_pool=None, booking_doc=None,
           config=None, historical=False):
    """Judge one board through the shared feasible-core rule."""
    spec = _spec(config)
    core = list(spec["core"])
    optional = list(spec["optional"])
    retired = list(spec["retired"])
    frozen = {}
    if isinstance(slips_doc, dict):
        frozen = slips_doc.get("empty_majority_gate") or {}
    frozen_type = frozen.get("board_type") or (
        slips_doc.get("board_type") if isinstance(slips_doc, dict)
        else None)
    declared_type = board_type or frozen_type or "main"
    if declared_type not in BOARD_TYPES:
        declared_type = "main"
    failures = []
    warnings = []
    record_defects = []
    if board_type and frozen_type and board_type != frozen_type:
        failures.append(
            "board type changed after the prebuild record froze it "
            "as %s, so the later %s label cannot be used"
            % (frozen_type, board_type))
    if isinstance(slips_doc, dict) and slips_doc.get("board_type") \
            and frozen.get("board_type") \
            and slips_doc["board_type"] != frozen["board_type"]:
        failures.append(
            "board type changed after the prebuild record froze it "
            "as %s, so the later %s label cannot be used"
            % (frozen["board_type"], slips_doc["board_type"]))
    if spec["class_core"] and set(spec["class_core"]) != set(core):
        record_defects.append(
            "config gate_class core list disagrees with the global "
            "empty-majority core list")
    if spec["class_optional"] and \
            set(spec["class_optional"]) != set(optional):
        record_defects.append(
            "config gate_class optional list disagrees with the "
            "global empty-majority optional list")
    frozen_version = frozen.get("config_version")
    is_historical = bool(historical or (
        frozen_version and frozen_version != spec["version"]) or (
        not frozen and stage in ("prebooking", "completeness",
                                 "postbooking")))
    # A board with the current frozen record is a new board even
    # when a caller asks for historical replay. Retired rows then
    # remain defects. Old files without the record stay readable.
    if frozen_version == spec["version"]:
        is_historical = False

    rows = _rows(slips_doc)
    legacy_shape = isinstance(slips_doc, dict) and not isinstance(
        slips_doc.get("slips"), (list, dict))
    by_category = {}
    historical_retired = []
    historical_rerun = []
    for row in rows:
        category = _category(row)
        if not category:
            record_defects.append("one slip row has no category name")
            continue
        if category in retired:
            if is_historical:
                if category not in historical_retired:
                    historical_retired.append(category)
                continue
            record_defects.append(
                "retired category %s appears on a new board" % category)
            continue
        if category not in core and category not in optional:
            if is_historical and category in \
                    HISTORICAL_RERUN_CATEGORIES:
                if category not in historical_rerun:
                    historical_rerun.append(category)
                continue
            record_defects.append(
                "unknown category %s appears on the board" % category)
            continue
        if category in by_category:
            record_defects.append(
                "duplicate category row for %s" % category)
            continue
        by_category[category] = row

    # A partial legacy record is not a daily board. It stays
    # readable, silent and starvation defects still fail below,
    # but missing daily categories are not invented into an
    # empty-majority verdict. A current frozen board is never
    # partial. A full historical board with all twenty-one
    # active rows is judged with the fixed core denominator.
    partial_historical = bool(
        is_historical
        and frozen_version != spec["version"]
        and len(by_category) < len(core) + len(optional)
        and (legacy_shape or historical_rerun or historical))
    if partial_historical:
        warnings.append(
            "partial historical record with %d active categories "
            "is readable and is not judged as a new main board"
            % len(by_category))
    pool_record = lawful_pool
    if pool_record is None:
        pool_record = frozen.get("lawful_pool")
    if not isinstance(pool_record, dict):
        pool_record = None
    eligible = frozen.get("eligible_selection_count")
    if eligible is None:
        eligible = eligible_count
    eligible = int(eligible) if isinstance(eligible, (int, float)) \
        and not isinstance(eligible, bool) else 0
    lawful_clean_pool_size = frozen.get("lawful_clean_pool_size")
    if not isinstance(lawful_clean_pool_size, (int, float)):
        if pool_record:
            lawful_clean_pool_size = len({
                str(leg.get("eventId") or leg.get("event_id"))
                for legs in pool_record.values()
                for leg in _pool_legs(legs)
                if leg.get("eventId") or leg.get("event_id")})
        else:
            lawful_clean_pool_size = eligible

    feasible = []
    impossible = {}
    for category in core:
        raw = pool_record.get(category) if pool_record is not None \
            else None
        ok, proof = _feasibility(category, raw, config)
        if ok:
            feasible.append(category)
        else:
            impossible[category] = proof

    coded_map = _booking_coded(booking_doc) \
        if stage == "postbooking" else {}
    coded_core = []
    empty_core = []
    for category in feasible:
        row = by_category.get(category)
        if stage == "postbooking":
            filled = bool(coded_map.get(category))
        else:
            filled = bool(row) and _row_filled(category, row)
        if filled:
            coded_core.append(category)
        else:
            empty_core.append(category)

    optional_empty = []
    optional_filled = []
    for category in optional:
        row = by_category.get(category)
        if stage == "postbooking":
            filled = bool(coded_map.get(category))
        else:
            filled = bool(row) and _row_filled(category, row)
        if filled:
            optional_filled.append(category)
        else:
            optional_empty.append(category)

    # Silent empties and allocation starvation fail in both
    # classes. Exact duplicate empties are named duplicates, not
    # starvation, and never mint a second code.
    for category in core + optional:
        row = by_category.get(category)
        if row is None:
            continue
        if _row_filled(category, row):
            continue
        reason = _reason(row)
        if not reason:
            if partial_historical:
                warnings.append(
                    "partial historical empty slip %s has no "
                    "named reason" % category)
            else:
                failures.append(
                    "empty slip %s has no named reason" % category)
            continue
        qualified = _qualified(row)
        if qualified and qualified > 0 \
                and "qualified" not in reason.lower():
            failures.append(
                "empty slip %s has %d qualified leg(s) but its "
                "reason does not name the qualified count"
                % (category, qualified))
        if qualified and qualified > 0 \
                and "overlap cap" in reason.lower() \
                and "removed every leg" in reason.lower():
            failures.append(
                "empty slip %s has %d qualified leg(s) but zero "
                "shipped legs because fixture reuse allocation "
                "removed every leg, which is allocation starvation"
                % (category, qualified))

    if declared_type != "early" and not partial_historical:
        # Peter authorised discarding empty-majority
        # withholding on 24 Dec 2026. The counts print as
        # warnings and the funnel census is the alarm that
        # owns conversion health. A silent empty or an
        # allocation-starved empty still fails above, because
        # those are defects in the record itself. The fewer
        # than four verified core codes rule below stays: it
        # is a booking proof floor, not empty-majority.
        if feasible and len(empty_core) * 2 > len(feasible):
            warnings.append(
                "empty majority of feasible core categories: %d of "
                "%d feasible core categories are empty (%s), which "
                "is over half. This is information only since "
                "24 Dec 2026 and withholds nothing. The funnel "
                "census alarm owns conversion health and no slip "
                "is padded"
                % (len(empty_core), len(feasible),
                   ", ".join(empty_core)))
        if declared_type == "main" \
                and eligible >= spec["main_collapse_eligible_minimum"] \
                and len(impossible) >= \
                spec["main_collapse_impossible_minimum"]:
            warnings.append(
                "main board thinness: %d of %d core categories "
                "were impossible before allocation while %d "
                "selections were eligible. This is information "
                "only since 24 Dec 2026 and withholds nothing"
                % (len(impossible), len(core), eligible))
        if stage == "postbooking" \
                and len(coded_core) < spec["coded_core_floor"]:
            failures.append(
                "only %d coded core categories remain after "
                "booking, below the floor of four coded core "
                "categories, so the board is withheld"
                % len(coded_core))
    else:
        warnings.append(
            "early board empty categories are named honestly and "
            "are not judged as a main board")

    failures.extend(record_defects)
    optional_reasons = {
        name: (_reason(by_category.get(name)) or
               "row absent, named as empty")
        for name in optional_empty}
    evidence = [
        "This is a %s board, declared before building and frozen "
        "in the board record." % declared_type,
        "The eligible selection count is %d, which counts selections "
        "that could reach a slip." % eligible,
        "The lawful clean pool size is %d, which counts distinct "
        "fixtures in the frozen lawful pool record."
        % int(lawful_clean_pool_size),
        "The feasible core count is %d of %d core categories: %s."
        % (len(feasible), len(core), ", ".join(feasible) or "none"),
        "The impossible core count is %d: %s."
        % (len(impossible),
           "; ".join("%s, %s" % (name, proof)
                     for name, proof in impossible.items())
           or "none"),
        "The coded core count is %d: %s."
        % (len(coded_core), ", ".join(coded_core) or "none"),
        "The empty core count is %d: %s."
        % (len(empty_core), ", ".join(empty_core) or "none"),
        "The optional empty count is %d: %s."
        % (len(optional_empty),
           "; ".join("%s, %s" % (name, optional_reasons[name])
                     for name in optional_empty) or "none"),
        "The retired categories are absent from the active board%s."
        % (", and historical retired rows were read but not "
           "counted: " + ", ".join(sorted(historical_retired))
           if historical_retired else ""),
        ("This is a partial historical record, so missing daily "
         "categories are named as absent rows and are not judged "
         "as a new main board." if partial_historical else
         "This record carries the full active category set or "
         "the current frozen board record."),
        "The gate result is %s."
        % ("withhold" if failures else "pass"),
    ]
    return {
        "passed": not failures,
        "failures": failures,
        "warnings": warnings,
        "evidence": evidence,
        "board_type": declared_type,
        "config_version": spec["version"],
        "eligible_selection_count": eligible,
        "lawful_clean_pool_size": int(lawful_clean_pool_size),
        "core_categories": core,
        "optional_categories": optional,
        "retired_categories": retired,
        "feasible_core": feasible,
        "impossible_core": impossible,
        "coded_core": coded_core,
        "empty_core": empty_core,
        "optional_filled": optional_filled,
        "optional_empty": optional_empty,
        "optional_empty_reasons": optional_reasons,
        "record_defects": record_defects,
        "historical_retired_rows": sorted(historical_retired),
        "historical_rerun_rows": sorted(historical_rerun),
        "partial_historical": partial_historical,
        "active_category_count": len(core) + len(optional),
        "empty_active_category_count":
            len(empty_core) + len(optional_empty)
            + len(impossible),
    }


def frozen_record(board_type, eligible_count, lawful_pool,
                  lawful_clean_pool_size=None):
    """The prebuild record stamped into slips.json."""
    if board_type not in BOARD_TYPES:
        raise ValueError("unknown board type %r" % (board_type,))
    pool = {}
    fixtures = set()
    frozen_categories = tuple(dict.fromkeys(
        CORE_CATEGORIES + BAND_CATEGORIES))
    for category in frozen_categories:
        raw_pool = (lawful_pool or {}).get(category)
        if raw_pool is None:
            # No recomputable proof was captured. The category
            # stays in the denominator when the gate judges it.
            pool[category] = None
            continue
        legs = _pool_legs(raw_pool)
        rows = []
        for leg in legs:
            row = {
                "eventId": leg.get("eventId") or leg.get("event_id"),
                "odds": _num(leg.get("odds")),
                "p_model_pct": _num(leg.get("p_model_pct")),
                "confidence": _num(leg.get("confidence")),
            }
            # Carry every field the builder pool recorded that
            # the optimizer guard or objective reads, so the
            # frozen record recomputes the builder pool exactly.
            # Fields absent from the leg stay absent.
            for field in (
                    "c_hat", "p_model", "p_implied", "p_market_pct",
                    "thin_data", "slip_eligible",
                    # rule-map: D25 effect=eligibility
                    "board_slip_eligible", "gate_blocked",
                    "audit_verdict", "audit_blocked",
                    "tier1_penalty_pts", "tier1_labels",
                    "kickoff_wat", "league", "market", "specifier",
                    "outcome", "arbiter_final", "source", "blend",
                    "shadow_score"):
                if field in leg:
                    row[field] = leg.get(field)
            rows.append(row)
        pool[category] = rows
        fixtures.update(str(leg.get("eventId") or leg.get("event_id"))
                        for leg in legs
                        if leg.get("eventId") or leg.get("event_id"))
    return {
        "board_type": board_type,
        "config_version": CONFIG_VERSION,
        "eligible_selection_count": int(eligible_count or 0),
        "lawful_clean_pool_size": int(
            lawful_clean_pool_size
            if lawful_clean_pool_size is not None else len(fixtures)),
        "lawful_pool": pool,
        "core_categories": list(CORE_CATEGORIES),
        "optional_categories": list(OPTIONAL_CATEGORIES),
        "retired_categories": list(RETIRED_CATEGORIES),
    }
