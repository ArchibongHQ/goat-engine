"""Post-backfill slip re-validation gate.

Booking drops and backfill can rewrite a slip after it was built and
validated: on 14 Dec 2026 the Goal Rush slip (Over 1.5 only, by
definition) was backfilled with a Handicap leg, three slips booked
more legs than requested, and Defensible 10 shipped as an exact
subset of three other slips -- with no re-validation of the final
composition. This module is that re-validation. It is pure (no I/O,
no booking calls) so the booker, the checklist and tests all judge
the same final legs by the same rules:

- definition: every leg must belong to the slip's product definition
  (Tier 1 Over-1.5 slips take Over/Under "Over 1.5" only; family
  slips take their family best lines; corners legs only on the
  corners slip; never an Under-direction leg);
- leg count: booked legs never exceed the requested count (backfill
  replaces dropped legs, it never grows the slip past what was
  built -- a band shortfall renames the slip, it does not add legs).
  One narrow exception: a built four-leg Tier 1 band slip may book
  five exact Over 1.5 legs inside [3.00, 4.00) when bound prices
  drifted below the floor and the fifth probability and joint
  floors pass. That is the category cap, not padding;
- family cap: no market family may exceed 35% of a general slip
  (config ``global.family_cap`` / category ``build.family_cap`` may
  tighten it; definition slips whose product IS one family are
  exempt), and handicap families combined are capped at 35% on
  every slip (15 Dec 2026 audit: handicap was 33-46% of shipped
  general slips with no post-backfill cap);
- band ceilings: final combined odds never exceed the band ceiling
  (or the combined-odds cap); excess legs drop, lowest-ranked first;
- band rename + shortfall note: an odds-target slip whose final
  combined odds miss its band floor is renamed to the achieved
  odds, and any short ship carries an explicit shortfall note;
- overlap: exact-selection sharing with other slips is counted
  and printed, and removes nothing (Peter discarded the overlap
  cap as a fence on 24 Dec 2026);
- sanity fences (Option A, Peter, 17 Dec 2026): the Lottery
  fence (odds 1.10-2.50 at the bound price, confidence at least
  50%, story aligned or aligned fall-through, lb_ev at least
  -0.35), coherence quarantine (confidence versus de-vigged
  implied over 25 points, every slip), and bind drift (bound
  versus analysed odds over 25% either way drops unless the edge
  re-evaluated at the bound price passes the slip gate). All
  three live in leg_parity; this gate enforces them on the final
  booked composition and records each removal by reason.
"""
import math
import re
from collections import Counter

try:
    import leg_parity as _parity
except Exception:  # noqa: BLE001 - gate must not crash booking
    _parity = None

OVERLAP_CAP = 0.70
OVERLAP_SLIP = "value_picks"
FAMILY_CAP = 0.35
HANDICAP_CAP = 0.35
HANDICAP_FAMILIES = frozenset({
    "ah", "asian_handicap", "handicap", "handicap_3way",
    "result_handicap", "asian_handicap_3way"})
# Definition slips: the product is one family by design, so the
# general family cap cannot apply (the handicap cap still does).
FAMILY_CAP_EXEMPT = frozenset({
    "three_odds", "goal_rush", "match_result_10", "halves_10",
    "corners_10", "clean_sheet", "lottery_ticket"})
# Rollover guard (Peter, 20 Dec 2026): the 3 odds slip and its
# Enhanced paired trial mint no code with a thin leg, a padded
# filler leg, or a final product below the [3.00, 4.00) band.
ROLLOVER_GUARD_CATEGORIES = frozenset(
    {"three_odds", "three_odds_enhanced"})


def _rollover_build(category, cfg):
    if _norm(category) not in ROLLOVER_GUARD_CATEGORIES:
        return None
    build = (_cat_cfg(category, cfg).get("build") or {})
    if cfg is not None and build and not build.get("rollover_guard"):
        return None
    fifth_min = build.get("fifth_min")
    joint_floor = build.get("joint_floor")
    return {"target": float(build.get("target") or 3.0),
            "ceiling": float(build.get("ceiling") or 4.0),
            "cap": int(build.get("cap") or 5),
            "fifth_min": (float(fifth_min)
                          if isinstance(fifth_min, (int, float))
                          and not isinstance(fifth_min, bool)
                          else 70.0),
            "joint_floor": (float(joint_floor)
                            if isinstance(joint_floor, (int, float))
                            and not isinstance(joint_floor, bool)
                            else 0.25)}


def _norm(category):
    """The leg_parity category rule, one definition: split parts
    and display names judge as the base slip, so a Lottery part
    is fenced and an Overnight part keeps the record exception
    exactly as admission judges them."""
    if _parity is not None:
        return _parity.normalize_category(category)
    if not isinstance(category, str):
        return "?"
    c = category.strip().lower().replace(" ", "_").replace("-", "_")
    c = re.sub(r"_part_?\d+$", "", c)
    return {"lottery": "lottery_ticket"}.get(c, c)


def _coherence_blocks(leg):
    return _parity.coherence_quarantined(leg or {}) or \
        _parity.coherence_unproven(leg or {})


def _cat_cfg(category, cfg):
    want = _norm(category)
    for cat in list((cfg or {}).get("categories") or []) + \
            list((cfg or {}).get("retired_categories") or []):
        if isinstance(cat, dict) and \
                _norm(cat.get("name")) == want:
            return cat
    return {}


def _leg_market(leg):
    return str(leg.get("market") or leg.get("bound_market") or "")


def _parity_required(leg):
    if _parity is not None:
        return _parity.parity_required(leg)
    sourced = str((leg or {}).get("sourced_from") or "")
    return bool(sourced) and sourced != "family_final_selection" \
        or isinstance((leg or {}).get("parity"), dict)


def _family_name(leg):
    # A missing family is one shared "unknown" family for cap
    # purposes: unrecorded legs must not evade the family cap by
    # each counting as no family at all.
    return str((leg or {}).get("market_family") or (leg or {}).get("family") or "unknown").strip().lower()


def _leg_outcome(leg):
    return str(leg.get("outcome") or leg.get("bound_outcome") or "")


def leg_definition_ok(category, leg, cfg=None):
    """True when one leg belongs to the slip's product definition."""
    if not isinstance(leg, dict):
        return False
    outcome = _leg_outcome(leg).strip()
    if outcome.lower().startswith("under"):
        return False
    if outcome == "No" and "Win Either Half" in _leg_market(leg):
        return False
    category = _norm(category)
    cat = _cat_cfg(category, cfg)
    build = cat.get("build") or {}
    family = str(leg.get("market_family") or "")
    if build.get("pool_source") == "tier1_calibrated_pool" or \
            category in ROLLOVER_GUARD_CATEGORIES:
        # Tier 1 definition: match Over/Under, outcome Over 1.5
        # only, with no exception. A bridge stamp is not
        # authority: the Oracle odds3 any-market bridge has no
        # directive register approval, so a stamped any-market
        # leg fails here exactly like an unmarked one. Builder,
        # checklist, backfill and booking share this one
        # definition, so a filled Three Odds slip can never
        # lose every leg at booking again.
        return _leg_market(leg) == "Over/Under" and outcome == "Over 1.5"
    if family == "corners" and category not in (
            "corners_10", "lottery_ticket"):
        return False
    families = build.get("best_line_families")
    if families:
        # Themed definition: a leg with no recorded family cannot
        # prove it belongs to the theme; missing is not a pass.
        return family in families
    return True


def exact_key(leg):
    """Exact-selection identity of a leg (analysis or booked shape)."""
    return (str(leg.get("eventId") or ""),
            str(leg.get("market_id") or leg.get("bound_market_id") or ""),
            str(leg.get("specifier") or leg.get("bound_specifier") or ""),
            _leg_outcome(leg))


def _family_cap_exempt(category, cfg):
    if _norm(category) in FAMILY_CAP_EXEMPT:
        return True
    build = (_cat_cfg(category, cfg).get("build") or {})
    return bool(build.get("best_line_families")
                or build.get("pool_source") == "tier1_calibrated_pool")


def family_cap_for(category, cfg):
    """Family-share cap map for one slip (default 35% general).

    A category ``build.family_cap`` wins, then ``global.family_cap``
    (share or {family: share}); with neither configured the 35%
    audit cap applies to general slips. Definition slips are exempt
    unless a category cap is set explicitly. ``family_cap: false``
    in the category build disables it explicitly, never silently.
    """
    cat = _cat_cfg(category, cfg)
    raw = (cat.get("build") or {}).get("family_cap")
    if raw is False:
        return {}
    if raw is None:
        if _family_cap_exempt(category, cfg):
            return {}
        raw = ((cfg or {}).get("global") or {}).get("family_cap")
        if raw is None:
            raw = FAMILY_CAP
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return {"*": float(raw)}
    if isinstance(raw, dict):
        return {str(k): float(v) for k, v in raw.items()
                if isinstance(v, (int, float))
                and not isinstance(v, bool)}
    return {"*": FAMILY_CAP}


def handicap_cap_for(cfg):
    raw = ((cfg or {}).get("global") or {}).get("handicap_cap")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    return HANDICAP_CAP


def _is_handicap(leg):
    fam = str((leg or {}).get("market_family")
              or (leg or {}).get("family") or "").lower()
    if fam in HANDICAP_FAMILIES:
        return True
    return "handicap" in _leg_market(leg).lower()


def _max_capped_legs(n_legs, cap):
    """Largest count within cap of n_legs; one leg always allowed
    so a tiny slip is trimmed to a leg, never gutted to zero."""
    if n_legs <= 0:
        return 0
    if n_legs < 5:
        # Below 5 legs a 35% share has no integer meaning (1/2, 2/3);
        # caps bite from Top 5 up, where the audit breaches were.
        return n_legs
    return max(1, int(math.floor(cap * n_legs + 1e-9)))


def _band(category, cfg):
    cat = _cat_cfg(category, cfg)
    build = cat.get("build") or {}
    if build.get("kind") in ("first_reach", "composite_first_reach"):
        floor, ceiling = build.get("floor"), build.get("ceiling")
    elif build.get("kind") == "accumulate":
        floor = build.get("product_floor", build.get("target"))
        ceiling = build.get("ceiling")
    else:
        combined = ((cfg or {}).get("global") or {}).get(
            "combined_odds_cap") or {}
        cap = combined.get("cap")
        if _norm(category) not in \
                [_norm(x) for x in combined.get("exempt") or []] \
                and isinstance(cap, (int, float)) \
                and not isinstance(cap, bool):
            return None, float(cap)
        return None
    if not isinstance(floor, (int, float)) or isinstance(floor, bool):
        return None
    ceiling = float(ceiling) if isinstance(ceiling, (int, float)) \
        and not isinstance(ceiling, bool) else None
    return float(floor), ceiling


def _total_odds(pairs):
    total = 1.0
    seen = False
    for leg, sel in pairs:
        odds = None
        if isinstance(sel, dict):
            odds = sel.get("odds", sel.get("bound_odds"))
        if odds is None and isinstance(leg, dict):
            odds = leg.get("odds", leg.get("bound_odds"))
        if isinstance(odds, (int, float)) and not isinstance(odds, bool):
            total *= float(odds)
            seen = True
    return round(total, 2) if seen else None


def _as_pairs(legs):
    pairs = []
    for item in legs or []:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            pairs.append((item[0], item[1]))
        else:
            pairs.append((item, None))
    return pairs


def _tier1_probability_pct(leg):
    for key in ("p_model_pct", "raw_prob"):
        value = (leg or {}).get(key)
        if isinstance(value, (int, float)) \
                and not isinstance(value, bool) \
                and 0.0 < float(value) <= 100.0:
            return float(value)
    return None


def _lawful_tier1_fifth(category, pairs, requested, cfg=None):
    """True only for the lawful five-leg repair of a built four.

    The final composition must be five exact full-time Over 1.5
    legs, inside the band at bound odds, with every leg at or
    above the fifth probability minimum and the joint model
    probability at or above its floor. Missing probability fails
    closed. This mirrors refill_slip and the optimizer five-leg
    rule, so the gate never removes a fifth refill lawfully added
    and never keeps an unlawful one.
    """
    guard = _rollover_build(category, cfg)
    if guard is None or requested != 4 or len(pairs) != 5 \
            or guard["cap"] < 5:
        return False
    total = 1.0
    for leg, sel in pairs:
        odds = None
        if isinstance(sel, dict):
            odds = sel.get("odds", sel.get("bound_odds"))
        if odds is None and isinstance(leg, dict):
            odds = leg.get("odds", leg.get("bound_odds"))
        if not isinstance(odds, (int, float)) \
                or isinstance(odds, bool) or float(odds) <= 1.0:
            return False
        total *= float(odds)
    if not (guard["target"] <= total < guard["ceiling"]):
        return False
    probabilities = []
    for leg, _sel in pairs:
        leg = leg or {}
        book_as = leg.get("bookAs") or {}
        specifier = str(leg.get("specifier")
                        or book_as.get("specifier") or "").strip()
        market_id = str(leg.get("market_id")
                        or book_as.get("market_id") or "").strip()
        if _leg_market(leg) != "Over/Under" \
                or _leg_outcome(leg).strip() != "Over 1.5" \
                or specifier != "total=1.5" \
                or market_id not in ("", "18"):
            return False
        probability = _tier1_probability_pct(leg)
        if probability is None or probability < guard["fifth_min"]:
            return False
        probabilities.append(probability / 100.0)
    joint = 1.0
    for probability in probabilities:
        joint *= probability
    return joint >= guard["joint_floor"]


def validate_post_backfill(category, legs, requested, cfg=None):
    """Judge one slip's FINAL (post-backfill) composition.

    legs: leg dicts or (leg, selection) pairs. requested: the leg
    count the slip was built with. Returns a record with ok,
    violations (strings), total_odds, family_shares and the band
    rename (renamed_name) when the final odds miss the band floor.
    A rename is honest labelling, not a violation.
    """
    pairs = _as_pairs(legs)
    category = _norm(category)
    violations = []
    bound_probes = []
    lawful_fifth = _lawful_tier1_fifth(
        category, pairs, requested, cfg)
    if requested is not None and len(pairs) > requested \
            and not lawful_fifth:
        violations.append(
            f"overfill: {len(pairs)} legs booked vs {requested} "
            f"requested")
    seen = set()
    for leg, _sel in pairs:
        eid = str((leg or {}).get("eventId") or "")
        if eid and eid in seen:
            violations.append(f"duplicate fixture {eid} on one slip")
        seen.add(eid)
        if not leg_definition_ok(category, leg, cfg):
            violations.append(
                f"definition: {_leg_market(leg)} "
                f"{_leg_outcome(leg)!r} is not a {category} leg "
                f"({(leg or {}).get('home')} v {(leg or {}).get('away')})")
        if _rollover_build(category, cfg) is not None:
            if (leg or {}).get("thin_data"):
                violations.append(
                    f"rollover guard: thin-data leg on {category} "
                    f"({(leg or {}).get('home')} v "
                    f"{(leg or {}).get('away')}); no code")
            if (leg or {}).get("slip_eligible") is False or \
                    str((leg or {}).get("evidence_verdict") or "") \
                    == "NOT_SUPPORTED":
                violations.append(
                    f"rollover guard: gate-failed or audit-blocked "
                    f"filler leg on {category} "
                    f"({(leg or {}).get('home')} v "
                    f"{(leg or {}).get('away')}); no code")
        if _parity is not None:
            # R31 parity ok alone never carries an audit
            # fenced leg. The shared audit definition reads
            # stored signed provenance, so a forged or legacy
            # ok record on an unsigned synthetic leg still
            # violates here (lane 447, 25 Dec 2026). The
            # already-booked Overnight record keeps its one
            # named exception.
            if not _parity.overnight_record_exempt(
                    category, leg or {}):
                _audit_reasons = _parity.audit_block_reasons(
                    leg or {}, category)
                if _audit_reasons:
                    violations.append(
                        f"audit: {_leg_market(leg)} "
                        f"{_leg_outcome(leg)!r} is audit blocked "
                        f"({', '.join(_audit_reasons)}) "
                        f"({(leg or {}).get('home')} v "
                        f"{(leg or {}).get('away')})")
            if _parity_required(leg):
                record = (leg or {}).get("parity") or {}
                if not record.get("ok"):
                    violations.append(
                        f"parity: {_leg_market(leg)} "
                        f"{_leg_outcome(leg)!r} lacks a passing parity "
                        f"record ({', '.join(record.get('reasons') or []) or 'parity absent'}) "
                        f"({(leg or {}).get('home')} v {(leg or {}).get('away')})")
            _bound = None
            if isinstance(_sel, dict):
                _bound = _sel.get("odds", _sel.get("bound_odds"))
            if _bound is None:
                _bound = (leg or {}).get("bound_odds") or \
                    ((leg or {}).get("parity") or {}).get(
                        "bound_odds")
            # Label check at the bound price: reprice lb_ev on a
            # copy first, so a leg shortened past the former
            # clean floor carries the negative lb_ev label here
            # exactly as enforce stamps it. Peter discarded that
            # floor as a fence on 24 Dec 2026: below it is a
            # ranking penalty and a printed label, not a
            # violation, so clean_lb_ok never fences here.
            _probe = dict(leg or {})
            if _bound:
                _parity.ensure_lb_fields(
                    _probe, odds=float(_bound))
            _probe["below_clean_floor"] = bool(
                _parity.below_clean_floor(_probe))
            _probe["clean_floor_penalty_pts"] = (
                _parity.clean_floor_penalty_pts(_probe))
            bound_probes.append(_probe)
            if not _parity.clean_lb_ok(category, _probe):
                violations.append(
                    f"cautious value margin / clean gate: "
                    f"{_leg_market(leg)} "
                    f"{_leg_outcome(leg)!r} on clean slip {category} "
                    f"(cautious value margin={_probe.get('lb_ev')}, "
                    f"expected value={_probe.get('ev_value')})")
            if category != "overnight" and \
                    _coherence_blocks(leg or {}):
                violations.append(
                    f"coherence quarantine: {_leg_market(leg)} "
                    f"{_leg_outcome(leg)!r} on {category} "
                    f"(confidence={(leg or {}).get('confidence')}, "
                    f"implied={(leg or {}).get('implied_prob')}) "
                    f"({(leg or {}).get('home')} v "
                    f"{(leg or {}).get('away')})")
            if category == "lottery_ticket":
                _ok, _reasons = _parity.lottery_fence(
                    _probe, odds=_bound)
                if not _ok:
                    violations.append(
                        f"lottery fence: {_leg_market(leg)} "
                        f"{_leg_outcome(leg)!r} ({', '.join(_reasons)}) "
                        f"({(leg or {}).get('home')} v "
                        f"{(leg or {}).get('away')})")
            if _bound and category != "overnight" and \
                    not _parity.drift_admission_ok(
                        category, leg or {}, float(_bound)):
                _drift, _an, _bo = _parity.bind_drift(
                    leg or {}, float(_bound))
                violations.append(
                    f"bind drift: {_leg_market(leg)} "
                    f"{_leg_outcome(leg)!r} analysed {_an} bound "
                    f"{_bo} drift "
                    f"{'unjudgeable' if _drift is None else format(_drift, '.1%')} "
                    f"and bound-price "
                    f"re-evaluation fails the {category} gate "
                    f"({(leg or {}).get('home')} v "
                    f"{(leg or {}).get('away')})")
    shares = {}
    if pairs:
        counts = Counter(_family_name(leg) for leg, _ in pairs)
        shares = {fam: round(n / len(pairs), 4)
                  for fam, n in sorted(counts.items())}
        for fam, cap in family_cap_for(category, cfg).items():
            for name, share in shares.items():
                if fam in ("*", name) and counts[name] > \
                        _max_capped_legs(len(pairs), cap):
                    violations.append(
                        f"family cap: {name} share {share:.0%} "
                        f"exceeds cap {cap:.0%}")
    handicap_n = sum(1 for leg, _ in pairs if _is_handicap(leg))
    hcap = handicap_cap_for(cfg)
    if category != "lottery_ticket" and pairs and \
            handicap_n > _max_capped_legs(len(pairs), hcap):
        violations.append(
            f"handicap cap: {handicap_n}/{len(pairs)} handicap legs "
            f"({handicap_n / len(pairs):.0%}) exceeds cap {hcap:.0%}")
    total = _total_odds(pairs)
    renamed = None
    band = _band(category, cfg)
    guard = _rollover_build(category, cfg)
    if guard is not None and pairs:
        if not (2 <= len(pairs) <= guard["cap"]) or total is None \
                or not (guard["target"] <= total < guard["ceiling"]):
            violations.append(
                f"rollover guard: {len(pairs)} leg(s) at combined "
                f"odds {total} outside the "
                f"[{guard['target']:.2f}, {guard['ceiling']:.2f}) "
                f"band; no slip, no code, never padded")
    if band is not None and total is not None and pairs:
        if guard is None and band[0] is not None and total < band[0]:
            renamed = f"{total:.2f} odds"
            # Strategy bands rename with the target named, exactly
            # as the builder names them.
            try:
                import slip_builder as _sb
                disp, was_renamed, _note = _sb.achieved_display_name(
                    category, total, cfg, n_legs=len(pairs))
                if was_renamed:
                    renamed = disp
            except Exception:  # noqa: BLE001 - gate never crashes
                pass
        if band[1] is not None and total > band[1]:
            violations.append(
                f"band ceiling: combined odds {total:.2f} exceeds "
                f"ceiling {band[1]:g}")
    shortfall = None
    notes = []
    if requested is not None and len(pairs) < requested:
        notes.append(f"ships {len(pairs)}/{requested} legs")
    if renamed:
        notes.append(
            f"combined odds {total:.2f} below band floor {band[0]:g}, "
            f"renamed {renamed!r}")
    if guard is not None and any(
            v.startswith("rollover guard") for v in violations):
        notes.append(
            "rollover guard: no slip, no code, never padded")
    if notes:
        shortfall = "shortfall: " + "; ".join(notes)
    return {"category": category, "ok": not violations,
            "violations": violations, "legs": len(pairs),
            "requested": requested, "lawful_fifth": lawful_fifth,
            "total_odds": total,
            "family_shares": shares, "handicap_legs": handicap_n,
            "renamed_name": renamed, "shortfall": shortfall,
            "lottery_label": (_parity.lottery_label(
                category, bound_probes,
                display_name=renamed or None)
                if _parity is not None else None),
            "band": list(band) if band else None}


def enforce_post_backfill(category, legs, requested, cfg=None):
    """Remove gate-violating legs from a final slip, worst first.

    Definition violators go first, then handicap-cap excess, then
    family-cap excess, then band-ceiling excess, then overfill
    excess, always from the end of the slip (lowest-ranked last).
    Returns (kept_pairs, removed, gate_record) where removed is a
    list of (leg, reason) with reason in slip_definition /
    coherence_quarantine / lottery_fence / bind_drift /
    handicap_cap / family_cap / band_ceiling / overfill_cap, and
    gate_record judges the KEPT legs (with the removals and any
    shortfall named). The slip ships short and renamed rather than
    padded, definition-broken, over a cap, or over its band ceiling.
    """
    pairs = _as_pairs(legs)
    category = _norm(category)
    removed = []
    kept = []
    seen_events = set()
    for pair in pairs:
        leg, sel = pair
        # Reprice lb_ev and ev_value at the bound odds before
        # judging clean: a leg shortened at booking must not ship
        # on analysed EV (point EV or lower bound).
        if _parity is not None and isinstance(leg, dict) and \
                isinstance(sel, dict) and sel.get("odds"):
            _parity.ensure_lb_fields(leg, odds=float(sel["odds"]))
            if isinstance(leg.get("parity"), dict):
                leg["parity"]["bound_odds"] = float(sel["odds"])
                leg["parity"]["lb_ev"] = leg.get("lb_ev")
                leg["parity"]["repriced"] = True
        eid = str((leg or {}).get("eventId") or "")
        if eid and eid in seen_events:
            removed.append((leg, "duplicate_fixture"))
        elif _rollover_build(category, cfg) is not None and \
                (leg or {}).get("thin_data"):
            removed.append((leg, "thin_data"))
        elif _rollover_build(category, cfg) is not None and (
                (leg or {}).get("slip_eligible") is False
                or str((leg or {}).get("evidence_verdict") or "")
                == "NOT_SUPPORTED"):
            removed.append((leg, "audit_blocked"))
        elif not leg_definition_ok(category, leg, cfg):
            removed.append((leg, "slip_definition"))
        elif _parity is not None and not \
                _parity.overnight_record_exempt(
                    category, leg or {}) and \
                _parity.audit_block_reasons(leg or {}, category):
            # Parity ok is not audit proof. Unsigned, legacy
            # synthetic and explicit-false provenance legs
            # drop here even under a passing parity record.
            removed.append((leg, "audit_blocked"))
        elif _parity is not None and _parity_required(leg) and not (
                (leg or {}).get("parity") or {}).get("ok"):
            removed.append((leg, "parity_fail"))
        elif _parity is not None and not _parity.shippable_proof_ok(
                leg or {}):
            removed.append((leg, "parity_fail"))
        elif _parity is not None and category != "overnight" \
                and _coherence_blocks(leg or {}):
            removed.append((leg, "coherence_quarantine"))
        elif _parity is not None and category == "lottery_ticket" \
                and not _parity.lottery_fence(
                    leg or {},
                    odds=(float(sel["odds"])
                          if isinstance(sel, dict)
                          and sel.get("odds") else None))[0]:
            removed.append((leg, "lottery_fence"))
        elif _parity is not None and category != "overnight" \
                and isinstance(sel, dict) and sel.get("odds") \
                and not _parity.drift_admission_ok(
                    category, leg or {}, float(sel["odds"])):
            removed.append((leg, "bind_drift"))
        elif _parity is not None and not _parity.clean_lb_ok(
                category, leg or {}):
            removed.append((leg, "negative_lb_ev"))
        else:
            kept.append(pair)
            if eid:
                seen_events.add(eid)

    def _drop_last(pred, reason):
        for i in range(len(kept) - 1, -1, -1):
            if pred(kept[i][0]):
                removed.append((kept.pop(i)[0], reason))
                return True
        return False

    # Loop to a fixed point: band-ceiling and overfill removals
    # shrink the denominator and can re-break the family/handicap
    # shares the first pass just satisfied (slice B: enforce
    # shipped slips whose own gate record said ok=False).
    hcap = handicap_cap_for(cfg)
    caps = family_cap_for(category, cfg)
    band = _band(category, cfg)
    while kept:
        before = len(kept)
        while category != "lottery_ticket" and kept and sum(
                1 for leg, _ in kept if _is_handicap(leg)) > \
                _max_capped_legs(len(kept), hcap):
            if not _drop_last(_is_handicap, "handicap_cap"):
                break
        changed = True
        while changed and kept:
            changed = False
            counts = Counter(_family_name(leg) for leg, _ in kept)
            for fam, cap in caps.items():
                for name, n in counts.items():
                    if fam in ("*", name) and n > \
                            _max_capped_legs(len(kept), cap):
                        changed = _drop_last(
                            lambda leg, name=name:
                            _family_name(leg) == name, "family_cap")
                    if changed:
                        break
                if changed:
                    break
        if band is not None and band[1] is not None:
            while len(kept) > 1:
                total = _total_odds(kept)
                if total is None or total <= band[1]:
                    break
                removed.append((kept.pop()[0], "band_ceiling"))
        if requested is not None:
            effective_requested = (
                5 if _lawful_tier1_fifth(
                    category, kept, requested, cfg)
                else requested)
            while len(kept) > effective_requested:
                removed.append((kept.pop()[0], "overfill_cap"))
        if len(kept) == before:
            break
    guard = _rollover_build(category, cfg)
    if guard is not None and kept:
        total = _total_odds(kept)
        if not (2 <= len(kept) <= guard["cap"]) or total is None \
                or not (guard["target"] <= total < guard["ceiling"]):
            # Below the band there is no renamed short slip and
            # no filler: every remaining leg drops with the
            # rollover reason and the booker mints no code.
            reason = ("rollover_below_target"
                      if total is not None
                      and total < guard["target"]
                      else "rollover_guard")
            removed.extend((leg, reason) for leg, _sel in kept)
            kept = []
    # Below-half named slips book under their achieved name.
    # Peter discarded below-half suppression on 24 Dec 2026.
    # The legs stay, the record names the achieved odds, and
    # the booker mints under the achieved name. Nothing is
    # padded and no empty code is published silently.
    named_targets = {"bold_10": 10.0, "bold_20": 20.0,
                     "long_50": 50.0, "long_100": 100.0}
    target = named_targets.get(_norm(category))
    below_half = None
    if kept and target is not None:
        total = _total_odds(kept)
        if total is not None and total < target / 2.0:
            below_half = (total, target, len(kept))
    if _parity is not None:
        # Stamp the final kept legs at their bound-repriced
        # lb_ev, so a leg shortened past the former clean floor
        # ships with below_clean_floor, its ranking penalty and
        # the negative lb_ev label in the gate record.
        for leg, _sel in kept:
            if isinstance(leg, dict):
                leg["below_clean_floor"] = bool(
                    _parity.below_clean_floor(leg))
                leg["clean_floor_penalty_pts"] = (
                    _parity.clean_floor_penalty_pts(leg))
    record = validate_post_backfill(category, kept, requested, cfg)
    if below_half is not None:
        record["below_half"] = {
            "achieved_odds": round(below_half[0], 4),
            "target_odds": below_half[1],
            "legs": below_half[2]}
        record["renamed_name"] = "%.2f odds" % below_half[0]
        record["shortfall"] = (
            "shortfall: achieved %.2f odds with %d leg(s) after "
            "booking drops, below half its %.0f odds target; "
            "books under the achieved name %.2f odds, never "
            "padded and never suppressed"
            % (below_half[0], below_half[2], below_half[1],
               below_half[0]))
    if guard is not None and not kept and removed:
        record["ok"] = False
        record["shortfall"] = (
            "shortfall: rollover guard: clean Tier 1 legs cannot "
            "reach the [%.2f, %.2f) band; no slip, no code, "
            "never padded" % (guard["target"], guard["ceiling"]))
    record["removed"] = [
        {"eventId": (leg or {}).get("eventId"), "reason": reason,
         "market": _leg_market(leg), "outcome": _leg_outcome(leg)}
        for leg, reason in removed]
    return kept, removed, record


def overlap_sharing(legs_a, legs_b):
    """Exact-selection sharing: shared / legs on slip A (0..1).

    The denominator is the overlap slip itself (Defensible), not the
    smaller slip: trimming shared legs off Defensible must be able
    to satisfy the cap, which a smaller-slip denominator forbids
    (every kept leg would still be shared)."""
    a = {exact_key(l) for l, _ in _as_pairs(legs_a)}
    b = {exact_key(l) for l, _ in _as_pairs(legs_b)}
    if not a or not b:
        return 0.0, 0
    shared = len(a & b)
    return shared / len(a), shared


def overlap_report(slips_by_category, slip=OVERLAP_SLIP):
    """Shared exact selections between one slip and the others.

    Information only since Peter discarded the overlap cap as
    a fence on 24 Dec 2026. Counts print, nothing is removed
    and no board fails for overlap alone."""
    base = (slips_by_category or {}).get(slip) or []
    base_keys = {exact_key(leg) for leg, _sel in _as_pairs(base)}
    shared_with = {}
    for other, legs in sorted((slips_by_category or {}).items()):
        if other == slip or not legs:
            continue
        keys = {exact_key(leg) for leg, _sel in _as_pairs(legs)}
        shared_with[other] = len(base_keys & keys)
    return {slip: {"legs": len(base_keys),
                   "shared_with": shared_with,
                   "removals": 0, "fence": False}}


def validate_overlap(slips_by_category, cap=OVERLAP_CAP,
                     slip=OVERLAP_SLIP, base_size=None):
    """No overlap violations exist since 24 Dec 2026.

    The overlap cap is report only. Use overlap_report for the
    counts. This function stays so older callers keep working
    and keep receiving the honest answer, which is that
    overlap alone violates nothing."""
    return []


def enforce_overlap(slips_by_category, cap=OVERLAP_CAP,
                    slip=OVERLAP_SLIP, base_size=None):
    """Return the overlap slip unchanged with no removals.

    Peter discarded the overlap cap as a fence on 24 Dec 2026,
    so this pass removes nothing. The name stays for the
    booker call sites, which now record zero removals."""
    return _as_pairs((slips_by_category or {}).get(slip) or []), []
def validate_slip_blocking(category, legs, verdicts_by_id=None, cfg=None):
    """Post-backfill hard-rule fence: no NOT_SUPPORTED, thin,
    banned-direction or simulated leg on any slip. M1,
    story-weak, weak or unverifiable audit, not-in-set and
    missing corners lambda labels print and penalty-rank; they
    do not fence clean slips. Lottery legs with speculative
    labels must carry the speculative label, and clean-sheet
    alternative legs need the printed disclosure fields. Judged by
    slip_builder.slip_admission, the same function that built the
    slip. Returns violation strings; empty means pass. Carried
    Overnight record legs are exempt (already booked)."""
    try:
        import slip_builder as _sb
    except Exception:  # noqa: BLE001 - fail closed below
        return ["slip blocking: slip_builder unavailable, cannot "
                "prove admission for %s" % category]
    cat = _norm(category)
    by_id = verdicts_by_id or {}
    violations = []
    for leg in legs or []:
        if cat == "overnight" and leg.get("early_pass_done"):
            continue
        v = by_id.get(str(leg.get("eventId") or "")) \
            or by_id.get(leg.get("eventId"))
        ok, reasons = _sb.slip_admission(leg, cfg, cat, verdict=v)
        if not ok:
            violations.append(
                "slip blocking: %s leg %s blocked (%s)"
                % (cat, leg.get("eventId"), ", ".join(reasons)))
        elif cat == "lottery_ticket" and _sb.lottery_speculative_labels(
                v or leg, cfg) and not leg.get("speculative"):
            violations.append(
                "slip blocking: lottery leg %s is speculative but "
                "unlabelled" % leg.get("eventId"))
    return violations
