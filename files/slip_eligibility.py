#!/usr/bin/env python3
"""Slip eligibility, scoped verifier flags, data-rich route (F-311).

Board audit Finding 3 (11 Dec 2026): on the second board 85 of 139
selections carried VERIFIER_FLAG and only 2 reached a slip; 32 of 54
data-rich (Data>=80) selections were on no slip. The flag was applied
at board scale instead of to the isolated bad legs it was designed
for.

This module is the Batch B layer over slip_builder (which it imports;
slip_builder never imports it, so there is no cycle):

1. Flag scope. Only hard-integrity flags exclude a leg from slips:
   a hard arithmetic D-check disagreement (D2/D3/D7/D8, the Phase 5
   HARD_ARITHMETIC_CODES) or an M1-triggered label. Model-disagreement
   labels — GOAL_STORY/GOAL_BOTH KEEP_LABELLED, and a self-check
   CONTRADICTED outcome with no hard code and no M1 trigger — label
   the leg but do not exclude it; the leg is then judged by exactly
   the same audit + vetoes as a KEEP leg (eligibility_v2 re-runs
   slip_builder.eligibility on a normalised copy, so no veto logic is
   duplicated or weakened). Audit gates still bite: a model-labelled
   WEAKLY_SUPPORTED leg stays out, with that reason.

2. Eligibility report per category: eligible / excluded counts with
   reason tallies, machine-readable (eligibility_report) plus a
   printed summary structure the board can render verbatim
   (format_eligibility_report).

3. Data-rich route. A Data>=80, confidence>=75 selection must reach
   at least one slip or carry a written exclusion reason. The route
   is the widened Defensible pool (hit-rate slip: joint win
   probability is the product of leg probabilities, so a routed leg
   displaces the lowest-confidence non-data-rich Defensible leg only
   when its recorded confidence is higher). Route-ins require full
   eligibility, non-negative calibrated value edge, and the same
   slip admission the builder applied. Below the former clean
   floor, or lb_ev missing, is a ranking penalty and a printed
   negative lb_ev label since Peter discarded that fence on
   24 Dec 2026, so a both-negative or missing-lb_ev leg may seat
   stamped and labelled; accumulator
   EV multiplies per-leg return factors, so padding a negative-value
   leg multiplies the whole ticket down. One leg per fixture and the
   category cap are respected; a thin pool books short, never pads.
   Top 5 keeps its edge ranking (its trial rule is unchanged); its
   pool is widened by the flag scope above, and pool membership is
   reported per category.

4. Booking drops. bind_with_one_retry gives a fetch-failed leg one
   retry; booking_drop_note builds the named note structure the
   delivered board renders for a leg dropped at booking.

build_slips_v2 is the integration entry point: it normalises
model-labelled verdict copies (originals untouched, annotation kept
on the leg as ``slip_eligibility``), builds with slip_builder, then
applies the data-rich route and attaches the eligibility report.
"""
import copy
import re
from collections import Counter

import leg_parity
import slip_builder

try:
    import coherence_gate
except Exception:  # pragma: no cover
    coherence_gate = None

HARD_CODES = ("D2", "D3", "D7", "D8")  # Phase 5 HARD_ARITHMETIC_CODES
DATA_RICH_MIN = 80
HIGH_CONF_MIN = 75.0
ROUTE_CATEGORY = "banker_treble"


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def data_score(v):
    """The verdict's Data score (score_breakdown.data), or None."""
    return _num((v.get("score_breakdown") or {}).get("data"))


def hard_codes_of(v):
    """Hard arithmetic D-codes recorded against this leg, if any.

    Read from structured fields when present, else from the M1
    trigger detail text the self-check writes ("hard arithmetic
    disagreement on D2, D7")."""
    m1 = ((v.get("engine_selfcheck") or {}).get("m1_trigger") or {})
    codes = []
    for key in ("hard_codes", "hard_arithmetic_codes", "codes"):
        val = m1.get(key)
        if isinstance(val, (list, tuple)):
            codes.extend(str(c) for c in val)
    detail = m1.get("detail") or ""
    m = re.search(r"hard arithmetic disagreement on ([A-Z0-9, ]+)",
                  detail)
    if m:
        codes.extend(c.strip() for c in m.group(1).split(","))
    return sorted({c for c in codes if c in HARD_CODES})


def classify_flag(v):
    """Scope of this leg's verifier/self-check label.

    Returns {"scope": "none"|"model_disagreement"|"hard_integrity",
    "hard_codes": [...], "trigger": str|None, "labelled": bool}.
    Hard integrity = hard D-code disagreement or M1 trigger. Any
    other label (VERIFIER_FLAG under GOAL_STORY/GOAL_BOTH, KEEP_LABELLED,
    self-check CONTRADICTED with no hard evidence) is a model
    disagreement: information, not exclusion."""
    gv = v.get("goal_verifier") or {}
    trigger = gv.get("trigger")
    codes = hard_codes_of(v)
    labelled = (
        v.get("verifier_label") == "VERIFIER_FLAG"
        or gv.get("action") == "KEEP_LABELLED"
        or (v.get("engine_selfcheck") or {}).get("outcome")
        == "CONTRADICTED")
    if codes or trigger == "M1":
        scope = "hard_integrity"
    elif labelled:
        scope = "model_disagreement"
    else:
        scope = "none"
    return {"scope": scope, "hard_codes": codes, "trigger": trigger,
            "labelled": labelled}


def _normalised_copy(v):
    """Copy of a model-labelled verdict with the label neutralised so
    slip_builder.eligibility judges it as a KEEP leg. The original
    label is preserved on the copy under ``slip_eligibility``."""
    c = copy.deepcopy(v)
    info = classify_flag(v)
    c["slip_eligibility"] = {
        "flag_scope": info["scope"],
        "original_verifier_label": v.get("verifier_label"),
        "trigger": info["trigger"],
        "hard_codes": info["hard_codes"],
    }
    c.pop("verifier_label", None)
    gv = c.get("goal_verifier")
    if isinstance(gv, dict) and gv.get("action") == "KEEP_LABELLED":
        gv["action"] = "KEEP"
    sc = c.get("engine_selfcheck")
    if isinstance(sc, dict) and sc.get("outcome") == "CONTRADICTED":
        sc["outcome"] = "SUPPORTED"
    return c


_LABEL_REASONS = ("verifier_flag", "selfcheck_contradicted")


# Unsupported-evidence labels (single home: slip_builder);
# C-plus F-350/F-351 labels + ranking penalty only, never a
# slip fence. Re-exported here for the eligibility report.
quarantine_reasons = slip_builder.quarantine_reasons
board_only = slip_builder.board_only
CONFIDENCE_FLOOR = slip_builder.CONFIDENCE_FLOOR
LONGSHOT_ODDS_CAP_DEFAULT = slip_builder.LONGSHOT_ODDS_CAP_DEFAULT


def eligibility_v2(v, cfg):
    """Generic slip eligibility (audit B2-B5, C5): NOT_SUPPORTED
    and thin_data block every slip here; M1 and story-weak block
    clean slips at category admission (slip_builder.slip_admission)
    and reach Lottery only, labelled speculative."""
    ok, reason = slip_builder.eligibility(v, cfg)
    if ok and classify_flag(v)["scope"] == "model_disagreement":
        return True, "eligible_model_label"
    return ok, reason

def eligible_legs_v2(verdicts, cfg, regen_time=None,
                     exclude_event_ids=None):
    """eligible_legs with scoped flags. Eligible model-labelled legs
    are returned as normalised copies (annotation attached); every
    other leg is the original dict. Ineligible is [(verdict, reason)]."""
    regen = slip_builder._parse_time(regen_time)
    excluded = set(exclude_event_ids or ())
    eligible, ineligible = [], []
    for v in verdicts:
        if v.get("eventId") in excluded:
            ineligible.append((v, "excluded_event_id"))
            continue
        cutoff_reason = slip_builder.kickoff_cutoff_reason(v, regen)
        if cutoff_reason:
            ineligible.append((v, cutoff_reason))
            continue
        ok, reason = eligibility_v2(v, cfg)
        # F-333 dose-response quarantine is a ranking demotion in
        # slip_builder.haircut_copy (excess raw edge past 10pts
        # penalised point-for-point), not hard exclusion.
        if ok:
            eligible.append(
                _normalised_copy(v)
                if classify_flag(v)["scope"] == "model_disagreement"
                else v)
        else:
            ineligible.append((v, reason))
    return eligible, ineligible


def _pool_filter_reason(cat, v, cfg):
    """Why an eligible leg is outside this category's pool, mirroring
    slip_builder._filtered_pool's order. None when it is inside."""
    build = cat["build"]
    senior = slip_builder.senior_eligible(v)[0]
    if cat["name"] == "nonsenior":
        if v.get("early_pass_done"):
            return "early_pass_leg"
        if senior:
            return "senior_routed_elsewhere"
    elif build.get("pool") == "eligible_early":
        if not v.get("early_pass_done"):
            return "not_early_pass"
        if not senior:
            return "nonsenior_routed"
    else:
        if v.get("early_pass_done"):
            return "early_pass_leg"
        if not senior:
            return "nonsenior_routed"
    if not slip_builder.whitelist_check(v, cfg)[0]:
        return "whitelist"
    if build.get("family") and not slip_builder.in_family(
            v, build["family"], cfg):
        return "family_mismatch:%s" % build["family"]
    if build.get("over_1_5_only") and not slip_builder.is_over_1_5(
            v, cfg):
        return "not_over_1_5"
    if build.get("require_agree") and (
            ((v.get("goal_verifier") or {}).get("agreement") or {})
            .get("agree") is not True):
        return "story_not_agreed"
    if build.get("exclude_thin_data") and v.get("thin_data"):
        return "thin_data"
    if build.get("require_xg") and not slip_builder.has_xg(v):
        return "no_xg"
    return None


def eligibility_report(verdicts, cfg, regen_time=None,
                       exclude_event_ids=None):
    """Machine-readable per-category eligibility report.

    For every approved category: pool-eligible count, excluded count,
    and exclusion-reason tallies over all verdicts. Composite
    categories (100/1000/20k odds) derive from other slips; their
    pool is reported as the senior main-run eligible pool with a
    ``derived`` note. Also carries the flag-scope census."""
    eligible, ineligible = eligible_legs_v2(
        verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude_event_ids)
    inelig_reason = {id(v): r for v, r in ineligible}
    cats = {c["name"]: c for c in cfg["categories"]}
    approved = slip_builder._effective_approved(cfg)
    categories = {}
    for name in approved:
        cat = cats[name]
        if "pool" in cat["build"]:
            # Same function the builder takes from: table and slip
            # cannot disagree (B4).
            pool = slip_builder.category_pool(
                cat, eligible, verdicts, cfg)
        else:
            # Derived categories (100/1000 odds) build from other
            # slips; report the senior main-run eligible pool.
            pool = [v for v in eligible
                    if not v.get("early_pass_done")
                    and slip_builder.senior_eligible(v)[0]]
        pool_ids = {id(v) for v in pool}
        pool_eids = {str(v.get("eventId")) for v in pool}
        reasons = Counter()
        for v in verdicts:
            # eligible legs may be normalised copies; match by eventId
            match = next((e for e in eligible
                          if e.get("eventId") == v.get("eventId")),
                         None)
            if match is not None and (
                    id(match) in pool_ids
                    or str(v.get("eventId")) in pool_eids):
                continue
            if id(v) in inelig_reason:
                reasons[inelig_reason[id(v)].split(":")[0]
                        if not inelig_reason[id(v)].startswith(
                            "verifier_flag_hard")
                        else inelig_reason[id(v)]] += 1
            elif match is not None:
                _ok, _block = slip_builder.slip_admission(
                    match, cfg, name, verdict=v)
                r = (_block[0] if _block
                     else _pool_filter_reason(cat, match, cfg))
                reasons[r or "pool_filter"] += 1
            else:
                reasons["ineligible"] += 1
        entry = {
            "eligible": len(pool),
            "excluded": sum(reasons.values()),
            "exclusion_reasons": dict(reasons.most_common()),
        }
        if cat["build"].get("kind") in ("first_reach",
                                        "composite_first_reach",
                                        "accumulate"):
            entry["derived"] = (
                "pool derived from other slips/accumulation; counts "
                "show the senior main-run eligible pool")
        categories[name] = entry
    scopes = Counter(classify_flag(v)["scope"] for v in verdicts
                     if v.get("verdict") == "SELECTION")
    quarantine = Counter()
    for v in verdicts:
        for reason in quarantine_reasons(v, cfg):
            quarantine[reason] += 1
    return {
        "board_only_quarantine": dict(quarantine.most_common()),
        "categories": categories,
        "eligible_total": len(eligible),
        "ineligible_total": len(ineligible),
        "flag_scope": {
            "hard": scopes.get("hard_integrity", 0),
            "model_disagreement": scopes.get("model_disagreement", 0),
            "none": scopes.get("none", 0),
        },
    }


def format_eligibility_report(report):
    """Printed summary lines the board can render verbatim."""
    lines = []
    fs = report.get("flag_scope") or {}
    lines.append(
        "Slip eligibility: %d eligible, %d ineligible; verifier "
        "flags hard-integrity %d (excluded), model-disagreement %d "
        "(labelled, slip-eligible if audit passes)"
        % (report.get("eligible_total", 0),
           report.get("ineligible_total", 0),
           fs.get("hard", 0), fs.get("model_disagreement", 0)))
    if fs.get("model_disagreement"):
        lines.append(
            "Verifier labels split (F-333): hard-integrity flags "
            "exclude; model-disagreement labels (D4/D5/D6) ship "
            "labelled. Self-check SUPPORTED requires zero model "
            "disagreement, so supported=0 alone is not a hard fail "
            "— read the split, not the headline.")
    for name, entry in (report.get("categories") or {}).items():
        top = ", ".join("%s %d" % (r, n) for r, n in
                        list(entry["exclusion_reasons"].items())[:4])
        lines.append("%s: %d eligible, %d excluded%s"
                     % (name, entry["eligible"], entry["excluded"],
                        (" (%s)" % top) if top else ""))
    for entry in report.get("selection_exclusions") or []:
        lines.append("Selection excluded: %s [%s: %s] — %s"
                     % (entry["match"], entry.get("market"),
                        entry.get("outcome"),
                        entry["exclusion_reason"]))
    for entry in report.get("data_rich_route") or []:
        if entry.get("routed_to"):
            lines.append(
                "Data-rich route: %s (Data %s, conf %s%%) -> %s"
                % (entry["match"], entry["data"], entry["confidence"],
                   entry["routed_to"]))
        elif entry.get("exclusion_reason"):
            lines.append(
                "Data-rich exclusion: %s (Data %s, conf %s%%) — %s"
                % (entry["match"], entry["data"], entry["confidence"],
                   entry["exclusion_reason"]))
    return lines


def _is_data_rich_high_conf(v):
    return (v.get("verdict") == "SELECTION"
            and not v.get("early_pass_done")
            and (data_score(v) or 0) >= DATA_RICH_MIN
            and (_num(v.get("confidence")) or 0) >= HIGH_CONF_MIN)


def _stamp_clean_floor(leg):
    """Stamp the below-floor label fields from the leg as shipped.

    Peter discarded the clean floor as a fence on 24 Dec 2026.
    A routed leg below minus 21.8 percent lower-bound EV, or
    with that value missing, seats with a ranking penalty and a
    printed negative lb_ev label. A missing value is labelled
    missing on this surface, never computed away after the
    builder already ran."""
    leg["below_clean_floor"] = bool(
        leg_parity.below_clean_floor(leg))
    leg["clean_floor_penalty_pts"] = (
        leg_parity.clean_floor_penalty_pts(leg))
    return leg


def apply_data_rich_route(built, verdicts, cfg, eligible=None):
    """Route data-rich high-confidence legs onto a slip, or record
    why not. Mutates ``built`` (the slip_builder output dict) only
    in the Defensible category; returns the route entries list.

    A leg already on any slip is recorded as routed. Otherwise, if
    it is eligible, senior-routed, non-negative value and admitted
    by slip admission, it swaps
    into Defensible displacing the lowest-confidence leg that is not
    itself data-rich/high-confidence and has lower recorded
    confidence (or appends when the slip is short of its cap).
    Every other leg gets a written exclusion reason."""
    if eligible is None:
        eligible, _ = eligible_legs_v2(verdicts, cfg)
    elig_by_id = {v.get("eventId"): v for v in eligible}
    on_slip = {}
    for name, slip in built.items():
        for leg in slip.get("legs") or []:
            on_slip.setdefault(leg.get("eventId"), name)
    entries = []
    defensible = built.get(ROUTE_CATEGORY)
    cap = 10
    if defensible is not None:
        build = (defensible.get("category") or {}).get("build") or {}
        cap = build.get("n") or cap
    for v in verdicts:
        if not _is_data_rich_high_conf(v):
            continue
        entry = {
            "eventId": v.get("eventId"),
            "match": "%s v %s" % (v.get("home"), v.get("away")),
            "data": data_score(v),
            "confidence": _num(v.get("confidence")),
            "value_edge": _num(v.get("value_edge")),
            "routed_to": on_slip.get(v.get("eventId")),
            "exclusion_reason": None,
        }
        entries.append(entry)
        if entry["routed_to"]:
            continue
        ok, reason = eligibility_v2(v, cfg)
        if not ok:
            entry["exclusion_reason"] = "ineligible: %s" % reason
            continue
        _adm_ok, _adm_reasons = slip_builder.slip_admission(
            v, cfg, ROUTE_CATEGORY)
        if not _adm_ok:
            entry["exclusion_reason"] = (
                "slip admission: %s" % ", ".join(_adm_reasons))
            continue
        if (_num(v.get("value_edge")) or 0) < 0:
            entry["exclusion_reason"] = (
                "negative calibrated value edge %.1f — route-in "
                "would pad negative value" % v["value_edge"])
            continue
        leg = elig_by_id.get(v.get("eventId"), v)
        if not leg_parity.slip_admission_ok(ROUTE_CATEGORY, leg):
            entry["exclusion_reason"] = (
                "slip admission gate (%s): lb_ev %s fails "
                "admission for %s: route-in would reintroduce a "
                "leg the builder excluded"
                % (", ".join(leg_parity.admission_reasons(
                    ROUTE_CATEGORY, leg)) or "inadmissible",
                   leg.get("lb_ev"), ROUTE_CATEGORY))
            continue
        _stamp_clean_floor(leg)
        entry["below_clean_floor"] = leg["below_clean_floor"]
        entry["clean_floor_penalty_pts"] = (
            leg["clean_floor_penalty_pts"])
        if not slip_builder.senior_eligible(leg)[0]:
            entry["exclusion_reason"] = (
                "non-senior routing: belongs on the NONSENIOR slip, "
                "not Defensible/Top 5")
            continue
        if defensible is None:
            entry["exclusion_reason"] = "no Defensible category built"
            continue
        legs = defensible.setdefault("legs", [])
        if any(l.get("eventId") == v.get("eventId") for l in legs):
            entry["routed_to"] = ROUTE_CATEGORY
            continue
        if len(legs) < min(cap, 40):
            legs.append(leg)
            entry["routed_to"] = ROUTE_CATEGORY
            entry["route_how"] = "appended (slip short of cap)"
        else:
            candidates = [
                l for l in legs
                if not _is_data_rich_high_conf(l)
                and (_num(l.get("confidence")) or 0)
                < (_num(v.get("confidence")) or 0)]
            if not candidates:
                cut = min((_num(l.get("confidence")) or 0)
                          for l in legs) if legs else None
                entry["exclusion_reason"] = (
                    "Defensible pool full at cap %d and every leg "
                    "has confidence >= %.1f%% (cut %.1f%%) — ranked "
                    "below the cut" % (cap, entry["confidence"], cut))
                continue
            displaced = min(
                candidates,
                key=lambda l: _num(l.get("confidence")) or 0)
            legs[legs.index(displaced)] = leg
            entry["routed_to"] = ROUTE_CATEGORY
            entry["route_how"] = (
                "swapped in over %s v %s (conf %.1f%%)"
                % (displaced.get("home"), displaced.get("away"),
                   _num(displaced.get("confidence")) or 0))
            entry["displaced_eventId"] = displaced.get("eventId")
        on_slip[v.get("eventId")] = ROUTE_CATEGORY
    if defensible is not None and defensible.get("legs"):
        # Route appends/swaps disturb rank order; restore it.
        defensible["legs"] = slip_builder.sort_slip_legs(
            ROUTE_CATEGORY, defensible["legs"], cfg)
        defensible["combined_odds"] = slip_builder.combined_odds(
            defensible["legs"])
        routed = [e for e in entries
                  if e.get("routed_to") == ROUTE_CATEGORY
                  and e.get("route_how")]
        if routed:
            defensible.setdefault("notes", []).append(
                "data-rich route (F-311): %d leg(s) routed in — %s"
                % (len(routed),
                   "; ".join("%s (%s)" % (e["match"], e["route_how"])
                             for e in routed)))
        # A route-in after the builder's final label refresh can
        # change the slip face. Restamp every shipped leg and
        # rebuild the negative lb_ev label from the final legs,
        # so a below-floor or missing-lb route-in never ships
        # unlabelled on this surface.
        for leg in defensible["legs"]:
            _stamp_clean_floor(leg)
        notes = defensible.setdefault("notes", [])
        notes[:] = [n for n in notes
                    if "below the former clean floor" not in str(n)]
        label = leg_parity.lottery_label(
            ROUTE_CATEGORY, defensible["legs"])
        if label:
            notes.append(label)
    return entries


def selection_exclusions(built, verdicts, cfg, regen_time=None,
                         exclude_event_ids=None):
    """F-324: written reason for EVERY selection on no slip.

    Ineligible selections carry their eligibility reason; eligible
    ones ranked below every category cut say so with edge/confidence
    (audit A3: three selections vanished with no reason anywhere).
    """
    on_slip = set()
    for slip in (built or {}).values():
        for leg in slip.get("legs") or []:
            on_slip.add(leg.get("eventId"))
    eligible, ineligible = eligible_legs_v2(
        verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude_event_ids)
    elig_ids = {v.get("eventId") for v in eligible}
    inelig = {v.get("eventId"): r for v, r in ineligible}
    out = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        eid = v.get("eventId")
        if eid in on_slip:
            continue
        if eid in inelig:
            reason = "ineligible: %s" % inelig[eid]
        elif eid in elig_ids:
            reason = ("eligible but ranked below every slip cut "
                      "(value_edge %s, confidence %s%%)"
                      % (_num(v.get("value_edge")),
                         _num(v.get("confidence"))))
        else:
            reason = "ineligible: unrecorded (F-324 guard)"
        out.append({"eventId": eid,
                    "match": "%s v %s" % (v.get("home"), v.get("away")),
                    "market": v.get("market"),
                    "outcome": v.get("outcome"),
                    "exclusion_reason": reason})
    return out

# F-333 guard/haircut/quarantine live in slip_builder so report and
# booker build identical slips; re-exported here for callers/tests.
HALVES_SUPERFAMILY = slip_builder.HALVES_SUPERFAMILY
HALVES_MAX_SHARE = slip_builder.HALVES_MAX_SHARE
HALVES_GUARD_EXEMPT = slip_builder.HALVES_GUARD_EXEMPT
RAW_EDGE_QUARANTINE_PTS = slip_builder.RAW_EDGE_QUARANTINE_PTS
FAMILY_HAIRCUT_PTS = slip_builder.FAMILY_HAIRCUT_PTS
family_haircut_pts = slip_builder.family_haircut_pts
haircut_copy = slip_builder.haircut_copy
_is_halves_leg = slip_builder._is_halves_leg
halves_share = slip_builder.halves_share
apply_halves_guard = slip_builder.apply_halves_guard


def assert_eligibility_agreement(built, verdicts, cfg,
                                 regen_time=None,
                                 exclude_event_ids=None):
    """Fail if a built slip disagrees with the eligibility table.

    Both read slip_builder.category_pool; every non-carried leg on
    a slip must be in that category pool and pass
    slip_builder.slip_admission. Raises ValueError listing every
    disagreement."""
    eligible, _ = eligible_legs_v2(
        verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude_event_ids)
    cats = {c["name"]: c for c in cfg["categories"]}
    by_id = {str(v.get("eventId")): v for v in verdicts or []
             if isinstance(v, dict)}
    problems = []
    for name, info in (built or {}).items():
        cat = cats.get(name)
        if cat is None or "pool" not in cat["build"]:
            continue
        pool_ids = {str(v.get("eventId")) for v in
                    slip_builder.category_pool(
                        cat, eligible, verdicts, cfg)}
        for leg in info.get("legs") or []:
            if name == "overnight" and leg.get("early_pass_done"):
                continue
            eid = str(leg.get("eventId") or "")
            v = by_id.get(eid)
            ok, reasons = slip_builder.slip_admission(
                leg, cfg, name, verdict=v)
            tier1_leg = (
                cat["build"].get("pool_source")
                == "tier1_calibrated_pool"
                and leg.get("sourced_from")
                == "tier1_calibrated_pool")
            lottery_safety_leg = (
                name == "lottery_ticket"
                and (leg.get("lottery_booking_safety_only")
                     or "booking_safety_only" in (
                         leg.get("speculative_labels") or [])))
            short_refill_leg = (
                name in ("single_pick", "singles_basket")
                and leg.get("sourced_from")
                == "slip_contract_short_refill")
            if not ok:
                problems.append("%s leg %s blocked: %s"
                                % (name, eid, ",".join(reasons)))
            elif (eid not in pool_ids and not tier1_leg
                    and not lottery_safety_leg
                    and not short_refill_leg):
                # Lottery booking-safety fallback legs are labelled
                # speculative and deliberately outside the clean
                # eligibility pool (Peter, 23 Dec 2026). Admission
                # above still binds; pool membership does not.
                # Short-family refill legs come from the contract
                # pool, already contract-clean and ranked, after
                # the builder take was dropped whole. Admission
                # above still binds; category pool membership
                # does not, because the short pool ranks lawful
                # singles the category pool band excludes.
                # Tier 1 legs are evaluated Over 1.5 lines from all
                # fixtures, not board selections, so they are not in
                # the eligibility pool by design. Admission above
                # still blocks thin and NOT_SUPPORTED legs.
                problems.append(
                    "%s leg %s not in eligibility pool" % (name, eid))
    if problems:
        raise ValueError("eligibility table/slip disagreement: "
                         + "; ".join(problems))
    return True


def build_slips_v2(verdicts, board_lists=None, cfg=None, **kwargs):
    """Build slips with scoped flags + data-rich route.

    Returns (built, report): built is slip_builder.build_slips'
    output (Defensible possibly adjusted by the route); report is
    the eligibility_report dict plus ``data_rich_route`` entries and
    ``summary_lines`` for the board to render."""
    if cfg is None:
        cfg = slip_builder.load_config()
    elif isinstance(cfg, str):
        cfg = slip_builder.load_config(cfg)
    regen_time = kwargs.get("regen_time")
    exclude = kwargs.get("exclude_event_ids")
    eligible, _ineligible = eligible_legs_v2(
        verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude)
    elig_ids = {v.get("eventId") for v in eligible}
    # Normalised copies for model-labelled legs so the builder's own
    # eligibility admits them; hard-flagged and other legs unchanged.
    feed = []
    for v in verdicts:
        if (v.get("eventId") in elig_ids
                and classify_flag(v)["scope"] == "model_disagreement"):
            feed.append(_normalised_copy(v))
        else:
            feed.append(v)
    built = slip_builder.build_slips(feed, board_lists, cfg, **kwargs)
    assert_eligibility_agreement(
        built, verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude)
    report = eligibility_report(verdicts, cfg, regen_time=regen_time,
                                exclude_event_ids=exclude)
    report["data_rich_route"] = apply_data_rich_route(
        built, verdicts, cfg, eligible=eligible)
    report["halves_guard"] = [
        n for slip in built.values() for n in (slip.get("notes") or [])
        if "halves guard" in n or "raw-edge quarantine" in n
        or "Concentration warning" in n]
    report["selection_exclusions"] = selection_exclusions(
        built, verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude)
    report["summary_lines"] = (format_eligibility_report(report)
                               + report["halves_guard"])
    return built, report


# ------------------------------------------------------- booking drops

def bind_with_one_retry(bind_once):
    """Call bind_once() -> (selection, reason, audit); on a
    fetch_failed drop, retry exactly once. The retry is recorded on
    the returned audit as ``fetch_retry``. Other drops (not offered,
    kickoff, re-price) are decisions, not transients: no retry."""
    sel, reason, audit = bind_once()
    audit = dict(audit or {})
    if sel is not None or not (reason or "").startswith("fetch_failed"):
        return sel, reason, audit
    sel2, reason2, audit2 = bind_once()
    audit2 = dict(audit2 or {})
    audit2["fetch_retry"] = {
        "attempted": True,
        "first_reason": reason,
        "outcome": "bound" if sel2 is not None else reason2,
    }
    return sel2, reason2, audit2


def booking_drop_note(leg, reason, audit=None, slips=None):
    """Named note structure for a leg dropped at booking, for the
    delivered board: which leg, on which slips, why, and whether
    the one fetch retry was attempted."""
    retry = (audit or {}).get("fetch_retry") or {}
    retried = bool(retry.get("attempted"))
    match = "%s v %s" % (leg.get("home"), leg.get("away"))
    note = ("Dropped at booking: %s [%s: %s] — %s%s"
            % (match, leg.get("market"), leg.get("outcome"), reason,
               " (one fetch retry attempted, still failed)"
               if retried else ""))
    return {
        "eventId": leg.get("eventId"),
        "match": match,
        "market": leg.get("market"),
        "outcome": leg.get("outcome"),
        "slips": list(slips or []),
        "reason": reason,
        "retried": retried,
        "note": note,
    }
