"""GOAT mirrored slip views. Not Oracle slips. Claim retired.

Deviation audit, 24 December 2026: this module mirrors Oracle view
names and shapes over the Arbiter final pool by GOAT ranking rules.
It does not invoke imported hfpts_slips_stats, hfpts_slips_v6 or
hfpts_slips_v7, it does not read the native Oracle population, and
it must never be reported, booked or labelled as Oracle slips,
Oracle distribution or Oracle core. Native Oracle slips come only
from imported run_pipeline_v6 read back through
oracle_native_plumbing. Until that path proves a board, these are
extra GOAT views beside the twenty one GOAT categories, nothing
more. Category keys keep their historical oracle_ prefix only so
existing records stay readable; display names and notes state the
GOAT mirrored provenance on every entry.

Banned directions never enter: no Under, no GG-No, and Both
Halves Under 1.5 Yes is banned while No is allowed. Simulated
fixtures stay out. One leg per fixture per view, at most fifty
legs per view, never padded. Below the former clean floor is a
ranking penalty and a label, never an exclusion.
"""
import copy
import math

try:
    from market_register import is_under_direction as _register_banned
except Exception:  # noqa: BLE001 - local fallback below
    _register_banned = None

MAX_LEGS = 50
STATS_BEST_MAX = 40
LADDER_MAX = 20
TOP20_MAX = 20
TARGET_MAX_LEGS = 40
TARGETS = {"oracle_odds100": 100.0, "oracle_odds1000": 1000.0}

VIEW_DISPLAY = {
    "oracle_stats_best": "GOAT View Stats Best",
    "oracle_top20": "GOAT View Top 20",
    "oracle_odds100": "GOAT View Odds 100",
    "oracle_odds1000": "GOAT View Odds 1000",
    "oracle_morning_ko": "GOAT View Morning Kickoff",
    "oracle_evening_ko": "GOAT View Evening Kickoff",
    "oracle_ladder_over15": "GOAT View Ladder Over 1.5",
    "oracle_ladder_over25": "GOAT View Ladder Over 2.5",
    "oracle_ladder_weh": "GOAT View Ladder Win Either Half",
    "oracle_nonsenior": "GOAT View Nonsenior",
}


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _banned(market, outcome, family=None):
    if _register_banned is not None:
        return bool(_register_banned(market, outcome, family))
    text = str(outcome or "").strip().lower()
    market_text = str(market or "").strip().lower()
    if text.startswith("under"):
        return True
    if "gg/ng" in market_text and text == "no":
        return True
    if "both halves under" in market_text and text == "yes":
        return True
    return False


def _simulated(row):
    if row.get("simulated") or row.get("is_srl"):
        return True
    text = " ".join(str(row.get(key) or "") for key in
                    ("league", "competition", "home", "away")).lower()
    return "simulated reality" in text or " srl" in text


def _clean_penalty(row):
    lb = _num(row.get("lb_ev"))
    if lb is None:
        lb = _num(row.get("lower_bound_ev"))
    if lb is None:
        return 25.0
    push = _num(row.get("p_push")) or 0.0
    if push > 1.0:
        push /= 100.0
    return min(50.0, max(0.0, (-0.218 - (lb + push)) * 100.0))


def _rank_key(row):
    confidence = _num(row.get("confidence"))
    if confidence is None:
        confidence = _num(row.get("c_hat"))
    if confidence is not None and confidence <= 1.0:
        confidence *= 100.0
    edge = _num(row.get("value_edge"))
    if edge is None:
        edge = _num(row.get("raw_edge")) or 0.0
    return (_clean_penalty(row), -(confidence or 0.0), -edge,
            str(row.get("kickoff_wat") or ""),
            str(row.get("eventId") or ""))


def _book_as(row):
    book = row.get("bookAs") if isinstance(row.get("bookAs"), dict) \
        else {}
    return {
        "market_id": str(book.get("market_id")
                         or row.get("market_id") or "") or None,
        "market_name": book.get("market_name") or row.get("market"),
        "specifier": book.get("specifier")
        if book.get("specifier") is not None
        else (row.get("specifier") or ""),
        "selection_desc": book.get("selection_desc")
        or row.get("outcome"),
    }


def _leg_entry(verdict, source):
    """One booker-shaped leg, or None when it may not ship."""
    row = dict(source or {})
    market = row.get("market") or (row.get("bookAs") or {}).get(
        "market_name")
    outcome = row.get("outcome") or (row.get("bookAs") or {}).get(
        "selection_desc")
    odds = _num(row.get("odds"))
    event_id = verdict.get("eventId") or row.get("eventId")
    if not event_id or not market or not outcome:
        return None
    if odds is None or odds <= 1.0:
        return None
    family = row.get("market_family") or row.get("family")
    if _banned(market, outcome, family):
        return None
    merged = dict(verdict)
    merged.update({key: value for key, value in row.items()
                   if value is not None})
    if _simulated(merged):
        return None
    if str(merged.get("evidence_verdict") or "") == "NOT_SUPPORTED":
        # A1 adopted 25 Dec 2026 under Peter delegated
        # approval: the synthetic audit fence narrows to its
        # own market. A cross-market priced leg ships with
        # the audit label printed and penalty-ranked; an
        # own-market synthetic leg still drops. The exact
        # signed leg is settled and ships labelled here too,
        # never erased from the view. Thin data drops either
        # way below, unchanged by A1.
        verdict_market = str(verdict.get("market") or (
            verdict.get("bookAs") or {}).get("market_name")
            or "").strip().lower()
        def _norm_spec(value):
            text = str(value or "").strip().lower()
            return text.rsplit("=", 1)[1].strip() \
                if "=" in text else text
        exact_signed = bool(
            merged.get("arbiter_final") is True
            and str(market).strip().lower() == verdict_market
            and str(outcome).strip().lower() == str(
                verdict.get("outcome") or (
                    verdict.get("bookAs") or {}).get(
                        "selection_desc") or "").strip().lower()
            and (not _norm_spec(row.get("specifier"))
                 or not _norm_spec(verdict.get("specifier"))
                 or _norm_spec(row.get("specifier"))
                 == _norm_spec(verdict.get("specifier"))))
        if not exact_signed and (
                not market or not verdict_market or
                str(market).strip().lower() == verdict_market):
            return None
        gate = merged.setdefault("gate_labels", [])
        if not isinstance(gate, list):
            gate = merged["gate_labels"] = list(gate or [])
        if "audit_not_supported" not in gate:
            gate.append("audit_not_supported")
            base = _num(merged.get("ranking_penalty_pts"))
            if base is not None:
                merged["ranking_penalty_pts"] = base + 25.0
    if merged.get("thin_data"):
        return None
    leg = copy.deepcopy(merged)
    leg["eventId"] = event_id
    leg["market"] = market
    leg["outcome"] = outcome
    leg["specifier"] = row.get("specifier") \
        if row.get("specifier") is not None else (
            verdict.get("specifier") or "")
    leg["odds"] = odds
    if row.get("market_id") is not None:
        leg["market_id"] = str(row["market_id"])
    leg["bookAs"] = _book_as(leg)
    leg["below_clean_floor"] = _clean_penalty(leg) > 0
    leg["clean_floor_penalty_pts"] = round(_clean_penalty(leg), 4)
    leg.pop("priced_legs", None)
    leg.pop("evaluated_families", None)
    return leg


def _selection_leg(verdict):
    if not isinstance(verdict, dict):
        return None
    if verdict.get("verdict") not in (None, "SELECTION"):
        return None
    return _leg_entry(verdict, verdict)


def _priced_legs(verdict):
    rows = []
    for row in verdict.get("priced_legs") or []:
        if isinstance(row, dict):
            leg = _leg_entry(verdict, row)
            if leg is not None:
                rows.append(leg)
    families = verdict.get("evaluated_families") or {}
    if isinstance(families, dict):
        for record in families.values():
            if not isinstance(record, dict):
                continue
            for row in record.get("priced_legs") or []:
                if isinstance(row, dict):
                    leg = _leg_entry(verdict, row)
                    if leg is not None:
                        rows.append(leg)
    return rows


def _one_per_fixture(legs):
    best = {}
    for leg in sorted(legs, key=_rank_key):
        event_id = str(leg["eventId"])
        if event_id not in best:
            best[event_id] = leg
    return sorted(best.values(), key=_rank_key)


def _combined(legs):
    product = 1.0
    for leg in legs:
        product *= float(leg["odds"])
    return round(product, 4) if legs else None


def _entry(category, legs, target=None, empty_reason=None):
    legs = list(legs or [])[:MAX_LEGS]
    combined = _combined(legs)
    display = VIEW_DISPLAY.get(category) or category.replace(
        "_", " ").title()
    renamed = False
    notes = ["GOAT mirrored view populated from the Arbiter "
             "final ranked pool. This is not an Oracle native "
             "slip and proves no Oracle distribution. Overlapping "
             "views are views of one pool and no leg was removed "
             "for overlap."]
    # Shared writer: counts stamped and recomputed below
    # floor legs alike, bound to the printed display name.
    import leg_parity
    label = leg_parity.lottery_label(category, legs,
                                     display_name=display)
    if label:
        notes.append(label)
    if target and legs and combined is not None \
            and combined < target:
        renamed = True
        achieved = "%s (achieved %.2f odds)" % (display, combined)
        notes.append(
            "renamed from %s: achieved %.2f odds against a %.0f "
            "odds target%s; books under the achieved name, never "
            "padded and never suppressed"
            % (display, combined, target,
               ", below half the target"
               if combined < target / 2.0 else ""))
        display = achieved
    return {
        "category": category,
        "name": display,
        "display_name": display,
        "renamed": renamed,
        "legs": legs,
        "combined_odds": combined,
        "target_odds": target,
        "empty_reason": None if legs else (
            empty_reason or "no lawful leg in the Arbiter final "
                            "ranked pool for this GOAT view; "
                            "ships empty, never padded"),
        "notes": notes,
        "oracle_view": False,
        "goat_mirrored_view": True,
        "oracle_claim": "retired 2026-12-24, not Oracle slips",
        "overlap_report": {"fence": False, "removals": 0},
    }


def _is_nonsenior(verdict):
    level = str(verdict.get("level") or "").strip().lower()
    if level and level != "senior":
        return True
    text = " ".join(str(verdict.get(key) or "") for key in
                    ("league", "competition")).lower()
    return any(marker in text for marker in
               ("women", "u21", "u20", "u19", "u18", "youth",
                "reserve"))


def _story_of(verdict):
    story = verdict.get("story")
    if not story and isinstance(verdict.get("story_pick"), dict):
        story = verdict["story_pick"].get("story")
    return str(story).strip() if story else None


def _ladder_match(leg, kind):
    market = str(leg.get("market") or "").strip().lower()
    outcome = str(leg.get("outcome") or "").strip().lower()
    specifier = str(leg.get("specifier") or "").strip().lower()
    if kind == "oracle_ladder_over15":
        return outcome == "over 1.5" and (
            specifier == "total=1.5" or "over/under" in market)
    if kind == "oracle_ladder_over25":
        return outcome == "over 2.5" and (
            specifier == "total=2.5" or "over/under" in market)
    if kind == "oracle_ladder_weh":
        return "win either half" in market and outcome == "yes"
    return False


def build_oracle_views(verdicts):
    """Every GOAT mirrored view from the Arbiter final pool.

    Returns {category: slips.json entry}. Story views are
    built for every story present in the pool, named
    oracle_stats_<story>. The fixed views are always present,
    empty with a named reason when the pool cannot fill them.
    """
    rows = [row for row in verdicts or [] if isinstance(row, dict)]
    selections = []
    nonsenior = []
    priced = []
    stories = {}
    for verdict in rows:
        leg = _selection_leg(verdict)
        priced.extend(_priced_legs(verdict))
        if leg is None:
            continue
        if _is_nonsenior(verdict):
            nonsenior.append(leg)
            continue
        selections.append(leg)
        story = _story_of(verdict)
        if story:
            stories.setdefault(story, []).append(leg)
    ranked = _one_per_fixture(selections)
    views = {}
    views["oracle_stats_best"] = _entry(
        "oracle_stats_best", ranked[:STATS_BEST_MAX],
        empty_reason="no lawful senior selection leg in the "
                     "Arbiter final ranked pool; ships empty, "
                     "never padded")
    for story in sorted(stories):
        category = "oracle_stats_%s" % story.lower().replace(
            " ", "_")
        VIEW_DISPLAY.setdefault(
            category, "GOAT View Stats %s" % story.title())
        views[category] = _entry(
            category,
            _one_per_fixture(stories[story])[:STATS_BEST_MAX])
    kickoffs = sorted(str(leg.get("kickoff_wat") or "")
                      for leg in ranked if leg.get("kickoff_wat"))
    median = kickoffs[len(kickoffs) // 2] if kickoffs else None
    morning = [leg for leg in ranked if median and str(
        leg.get("kickoff_wat") or "") <= median]
    evening = [leg for leg in ranked if median and str(
        leg.get("kickoff_wat") or "") > median]
    views["oracle_morning_ko"] = _entry(
        "oracle_morning_ko", morning[:STATS_BEST_MAX])
    views["oracle_evening_ko"] = _entry(
        "oracle_evening_ko", evening[:STATS_BEST_MAX])
    # One leg per fixture per ladder needs the exact market
    # first, so matching runs before the fixture dedup there.
    for kind in ("oracle_ladder_over15", "oracle_ladder_over25",
                 "oracle_ladder_weh"):
        matched = _one_per_fixture(
            [leg for leg in priced + selections
             if _ladder_match(leg, kind)])
        views[kind] = _entry(kind, matched[:LADDER_MAX])
    views["oracle_nonsenior"] = _entry(
        "oracle_nonsenior",
        _one_per_fixture(nonsenior)[:MAX_LEGS])
    views["oracle_top20"] = _entry(
        "oracle_top20", ranked[:TOP20_MAX])
    for category, target in TARGETS.items():
        legs, product = [], 1.0
        for leg in ranked:
            if len(legs) >= TARGET_MAX_LEGS or product >= target:
                break
            legs.append(leg)
            product *= float(leg["odds"])
        views[category] = _entry(category, legs, target=target)
    return views
