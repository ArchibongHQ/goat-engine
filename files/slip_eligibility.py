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
   eligibility and non-negative calibrated value edge — accumulator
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

import slip_builder

try:
    import coherence_gate
except Exception:  # pragma: no cover
    coherence_gate = None

HARD_CODES = ("D2", "D3", "D7", "D8")  # Phase 5 HARD_ARITHMETIC_CODES
DATA_RICH_MIN = 80
HIGH_CONF_MIN = 75.0
ROUTE_CATEGORY = "defensible_10"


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


def eligibility_v2(v, cfg):
    """(eligible, reason) with scoped flags. Identical to
    slip_builder.eligibility except that a model-disagreement label
    no longer excludes: the leg must still pass the audit gate and
    every post-audit veto. A hard-integrity flag excludes with
    reason ``verifier_flag_hard:<codes|M1>``."""
    # F-305 (11 Dec): base eligibility already implements scoped
    # flags (model labels eligible, hard M1 excluded); v2 adds the
    # hard D-code exclusion and the Batch B reason vocabulary.
    # F-326: evidence recomputation contradicting the claimed
    # probability by >5 pts blocks slip eligibility (board-only,
    # labelled); >10 already blocked the selection at board gate.
    if coherence_gate is not None:
        _delta = coherence_gate.evidence_delta(v)
        if _delta is not None and _delta > coherence_gate.EVIDENCE_SLIP_MAX:
            return False, "evidence_delta_gt_5:%.1f" % _delta
        _ev = _num(v.get("ev_value"))
        if _ev is not None and _ev < 0:
            return False, "negative_ev"
        _raw = _num(v.get("raw_edge"))
        if _raw is not None and _raw <= 0:
            return False, "raw_edge_nonpositive"
    info = classify_flag(v)
    if info["hard_codes"]:
        return False, "verifier_flag_hard:%s" % ",".join(info["hard_codes"])
    ok, reason = slip_builder.eligibility(v, cfg)
    if ok:
        if info["scope"] == "model_disagreement":
            return True, "eligible_model_label"
        return ok, reason
    if reason.startswith("hard_trigger:"):
        return False, "verifier_flag_hard:%s" % reason.split(":", 1)[1]
    if reason in _LABEL_REASONS or reason.startswith("keep_labelled:"):
        info = classify_flag(v)
        if info["scope"] == "hard_integrity":
            return False, "verifier_flag_hard:%s" % (
                ",".join(info["hard_codes"]) or "M1")
        ok2, reason2 = slip_builder.eligibility(_normalised_copy(v),
                                                cfg)
        if ok2:
            return True, "eligible_model_label"
        return False, reason2
    return False, reason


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
        if regen is not None and slip_builder.kickoff_dt(v) <= regen:
            ineligible.append((v, "kicked_off"))
            continue
        ok, reason = eligibility_v2(v, cfg)
        # F-325 dose-response: claimed raw edge >10pts quarantined
        # from slip ranking (15pts+ halves ROI -31.2%, non-halves
        # -36.2%); selection itself untouched, slip pool only.
        if ok and (_num(v.get("raw_edge")) or 0) > 10.0:
            ineligible.append((v, "raw_edge_quarantine_gt10"))
            continue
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
            pool = slip_builder._filtered_pool(cat, eligible, cfg)
        else:
            # Derived categories (100/1000 odds) build from other
            # slips; report the senior main-run eligible pool.
            pool = [v for v in eligible
                    if not v.get("early_pass_done")
                    and slip_builder.senior_eligible(v)[0]]
        pool_ids = {id(v) for v in pool}
        reasons = Counter()
        for v in verdicts:
            # eligible legs may be normalised copies; match by eventId
            match = next((e for e in eligible
                          if e.get("eventId") == v.get("eventId")),
                         None)
            if match is not None and id(match) in pool_ids:
                continue
            if id(v) in inelig_reason:
                reasons[inelig_reason[id(v)].split(":")[0]
                        if not inelig_reason[id(v)].startswith(
                            "verifier_flag_hard")
                        else inelig_reason[id(v)]] += 1
            elif match is not None:
                r = _pool_filter_reason(cat, match, cfg)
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
    return {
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
            "Verifier labels split (F-325): hard-integrity flags "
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


def apply_data_rich_route(built, verdicts, cfg, eligible=None):
    """Route data-rich high-confidence legs onto a slip, or record
    why not. Mutates ``built`` (the slip_builder output dict) only
    in the Defensible category; returns the route entries list.

    A leg already on any slip is recorded as routed. Otherwise, if
    it is eligible, senior-routed and non-negative value, it swaps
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
        if (_num(v.get("value_edge")) or 0) < 0:
            entry["exclusion_reason"] = (
                "negative calibrated value edge %.1f — route-in "
                "would pad negative value" % v["value_edge"])
            continue
        leg = elig_by_id.get(v.get("eventId"), v)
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

# F-325: halves super-family concentration guard. Fresh board 11 Dec:
# halves+both_halves 36/51 selections (70.6%), Top 5 5/5, Defensible
# 9/10. Correlated-theme exposure: many legs driven by one model
# basis behave as one oversized position when that basis is wrong.
# Interim cap 35% on generic slips (family-specific Halves slip and
# the labelled Lottery exempt; band composites inherit Lottery).
# Excess halves legs swap for the best eligible non-halves leg with
# non-negative value, else drop — never pad with negative value and
# never force a diversity quota into selections themselves.
HALVES_SUPERFAMILY = ("halves", "both_halves", "second_half_goals")
HALVES_MAX_SHARE = 0.35
# Every non-lottery slip except the family-specific Halves slip
# itself (100% halves by definition, named as such).
HALVES_GUARD_EXEMPT = ("lottery_ticket", "halves_10")
RAW_EDGE_QUARANTINE_PTS = 10.0
# Family calibration haircuts (pts), partial pooling gap*n/(n+100)
# from the 11 Dec family audit (comparable sample, raw-hit gap):
# halves_super 8.5*253/353, corners 32.9*62/162, team_totals
# 8.8*139/239, totals 4.3*95/195, asian_handicap 4.0*81/181,
# 1x2 5.0*44/144, btts 4.2*33/133, draw_no_bet 7.5*22/122,
# double_chance 0.9*145/245. Negative gaps floor at 0 (no bonus).
# Relax bar: >=7 scored days halves ROI>=0, realised edge>=0,
# usable CLV>=0 on n>=100, Brier<=market; recompute nightly.
FAMILY_HAIRCUT_PTS = {
    "halves": 6.1, "both_halves": 6.1, "second_half_goals": 6.1,
    "corners": 12.6, "team_totals": 5.1, "totals": 2.1,
    "asian_handicap": 1.8, "1x2": 1.5, "btts": 1.0,
    "draw_no_bet": 1.4, "double_chance": 0.5,
}


def family_haircut_pts(v):
    fam = v.get("market_family") or v.get("family")
    if fam in FAMILY_HAIRCUT_PTS:
        return FAMILY_HAIRCUT_PTS[fam]
    if _is_halves_leg(v):
        return FAMILY_HAIRCUT_PTS["halves"]
    return 0.0


def haircut_copy(v):
    """Copy with family haircut applied to ranking/gate edges.
    Originals preserved under family_haircut; verdict untouched."""
    h = family_haircut_pts(v)
    if not h:
        return v
    c = copy.deepcopy(v)
    c["family_haircut"] = {"pts": h,
                           "value_edge_before": _num(v.get("value_edge")),
                           "raw_prob_before": _num(v.get("raw_prob"))}
    if _num(c.get("value_edge")) is not None:
        c["value_edge"] = round(c["value_edge"] - h, 2)
    if _num(c.get("raw_prob")) is not None:
        c["raw_prob"] = round(c["raw_prob"] - h, 2)
    sb = c.get("score_breakdown")
    if isinstance(sb, dict) and _num(sb.get("edge")) is not None:
        sb["edge"] = round(sb["edge"] - h, 2)
    return c


def _is_halves_leg(leg):
    if (leg.get("market_family") in HALVES_SUPERFAMILY
            or leg.get("family") in HALVES_SUPERFAMILY):
        return True
    market = str(leg.get("market") or "")
    return ("Half" in market or "Halves" in market)


def halves_share(legs):
    legs = legs or []
    if not legs:
        return 0.0
    return sum(1 for l in legs if _is_halves_leg(l)) / len(legs)


def apply_halves_guard(built, eligible, cfg=None):
    """Cap halves+both_halves at HALVES_MAX_SHARE on generic slips.
    Mutates built; returns action/warning lines for the board face."""
    lines = []
    pool = sorted(
        [haircut_copy(v) for v in eligible or []
         if not _is_halves_leg(v)
         and (_num(v.get("raw_edge")) or 0) <= RAW_EDGE_QUARANTINE_PTS
         and (_num(haircut_copy(v).get("value_edge")) or 0) >= 0],
        key=lambda v: -(_num(v.get("value_edge")) or 0))
    # Raw-edge quarantine also for legs that reached a slip via
    # family/Tier-1 pools bypassing eligible_legs_v2.
    for name in [n for n in built if n != "lottery_ticket"]:
        slip = built.get(name)
        if not slip or not slip.get("legs"):
            continue
        bad = [l for l in slip["legs"]
               if (_num(l.get("raw_edge")) or 0)
               > RAW_EDGE_QUARANTINE_PTS]
        for leg in bad:
            slip["legs"].remove(leg)
        if bad:
            slip["combined_odds"] = slip_builder.combined_odds(
                slip["legs"])
            note = ("raw-edge quarantine (F-325): %s dropped %d "
                    "leg(s) with claimed raw edge >%.0fpts, ships "
                    "short with counted reason"
                    % (name, len(bad), RAW_EDGE_QUARANTINE_PTS))
            slip.setdefault("notes", []).append(note)
            lines.append(note)
    for name in [n for n in built if n not in HALVES_GUARD_EXEMPT]:
        slip = built.get(name)
        if not slip or not slip.get("legs"):
            continue
        legs = slip["legs"]
        import math as _math
        cap = max(1, _math.ceil(HALVES_MAX_SHARE * len(legs)))
        halves = [l for l in legs if _is_halves_leg(l)]
        if len(halves) <= cap:
            continue
        excess = sorted(halves,
                        key=lambda l: (_num(l.get("value_edge")) or 0))
        excess = excess[:len(halves) - cap]
        on_ids = {l.get("eventId") for l in legs}
        swapped = dropped = 0
        for leg in excess:
            repl = next((v for v in pool
                         if v.get("eventId") not in on_ids), None)
            idx = legs.index(leg)
            if repl is not None:
                legs[idx] = repl
                on_ids.discard(leg.get("eventId"))
                on_ids.add(repl.get("eventId"))
                swapped += 1
            else:
                legs.pop(idx)
                on_ids.discard(leg.get("eventId"))
                dropped += 1
        slip["combined_odds"] = slip_builder.combined_odds(legs)
        note = ("halves guard (F-325): %s halves+both_halves capped "
                "at %.0f%% (%d swapped for non-halves, %d dropped, "
                "no negative-value pad)"
                % (name, 100 * HALVES_MAX_SHARE, swapped, dropped))
        slip.setdefault("notes", []).append(note)
        lines.append(note)
    for name, slip in built.items():
        legs = (slip or {}).get("legs") or []
        if len(legs) >= 4 and halves_share(legs) > HALVES_MAX_SHARE:
            lines.append(
                "Concentration warning: %s is %.0f%% halves+both_halves "
                "(%d/%d legs), over the %.0f%% guard — one model basis "
                "drives this slip" % (name, 100 * halves_share(legs),
                                      sum(1 for l in legs
                                          if _is_halves_leg(l)),
                                      len(legs), 100 * HALVES_MAX_SHARE))
    return lines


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
            feed.append(haircut_copy(_normalised_copy(v)))
        elif v.get("eventId") in elig_ids:
            feed.append(haircut_copy(v))
        else:
            feed.append(v)
    built = slip_builder.build_slips(feed, board_lists, cfg, **kwargs)
    report = eligibility_report(verdicts, cfg, regen_time=regen_time,
                                exclude_event_ids=exclude)
    report["data_rich_route"] = apply_data_rich_route(
        built, verdicts, cfg, eligible=eligible)
    report["halves_guard"] = apply_halves_guard(built, eligible, cfg)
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
