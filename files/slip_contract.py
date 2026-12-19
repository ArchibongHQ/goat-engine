#!/usr/bin/env python3
"""Slip contract: Q11, Q12, Q17 and the P1-P8 short slips.

DeepSeek audit implementation, 19 Dec 2026, Slice C. Pure module:
no network, no booking calls, no stakes. Codes load only, and this
module never mints one.

Q11. The slip-eligible pool comes from the engine gates only
(leg_parity admission: clean lower-bound EV floor, coherence
quarantine, Lottery fence, audit and thin-data blocks). Every slip
prints joint hit probability, 1-in-N, implied probability and EV.
Long slips carry a Lottery, odds-target or long-shot label, never
low-variance or safe. No padding with gate-failed legs: a clean
slip ships short or empty. Max 50 legs. Never Under or GG-No.

Q12. Every slip criterion is a hard assertion here. A builder
shortens or aborts, never fills with a failing leg. Exclusions log
the reason and the replacement quality. A slip that cannot meet
its label does not ship under that label: it renames to the
achieved leg count.

Q17. At binding, each leg reprices at the bound odds. EV and joint
probability recompute from bound odds. A leg drops outside its
category band (clean to minus 21.8 percent lower-bound EV, Lottery
below that inside its fence), past the 25 percent bind drift fence,
or past the 25 point coherence fence. Analysed versus bound odds
and drop reasons publish in the signed booking manifest. The
signature is a SHA-256 hash of the canonical manifest. No secret
key is used or needed: the hash proves the record was not edited
after signing, nothing more.

P1-P8. Single, double, top-3, top-5, top-8 step-up only, non-Under
3-leg (Over legs eligible: the ban is Under outcomes, not the
market name), singles basket of ten 1-leg codes, and the no-bet
list presentation. Shared guardrails: slip-eligible legs only, one
leg per fixture, kickoff more than 10 minutes after booking, live
reprice at binding, joint probability and 1-in-N printed, drop
rather than substitute a non-qualifying leg.
"""
import copy
import hashlib
import hmac
import json
import math
from datetime import datetime, timezone

try:
    import leg_parity as _parity
except Exception:  # noqa: BLE001 - contract must fail closed below
    _parity = None

try:
    from market_register import is_gg_no as _is_gg_no
except Exception:  # noqa: BLE001
    _is_gg_no = None

MAX_LEGS = 50
KICKOFF_BUFFER_MIN = 10
LONG_SLIP_LEGS = 10
CLEAN_LB_FLOOR = -0.218
BIND_DRIFT_MAX = 0.25
COHERENCE_MAX_PTS = 25.0

LOTTERY_CATEGORIES = frozenset({"lottery_ticket", "lottery"})
ODDS_TARGET_CATEGORIES = frozenset({
    "three_odds", "three_odds_enhanced", "steady_2", "steady_5",
    "bold_10", "bold_20", "long_50", "long_100",
    "hundred_odds", "thousand_odds", "twenty_thousand_odds"})
BANNED_LABEL_PHRASES = ("low-variance", "low variance", "safe",
                        "banker guaranteed", "sure thing")

# P1-P7 shapes. P8 is a presentation list, not a slip.
SHORT_SLIP_SPECS = (
    ("single_pick", "Single Pick", 1),
    # P2 Double Pick reuses steady_2 (display name only, Slice U
    # verdict): no new category here or in the config.
    ("top_3_slip_score", "Top 3 by Slip Score", 3),
    ("top_5_slip_score", "Top 5 by Slip Score", 5),
    ("top_8_slip_score", "Top 8 by Slip Score (step-up only)", 8),
    ("non_under_three", "Non-Under Three", 3),
)
SINGLES_BASKET = ("singles_basket", "Singles Basket (separate codes)", 10)
SHORT_SLIP_NAMES = frozenset(
    [s[0] for s in SHORT_SLIP_SPECS] + [SINGLES_BASKET[0]])


class SlipContractError(ValueError):
    """A slip broke a hard contract assertion (Q12)."""


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _parse_time(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(
                str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def is_under_direction(leg):
    """Under outcome or GG-No. The market name alone never bans:
    Over/Under with an Over outcome stays eligible (P6)."""
    market = str((leg or {}).get("market")
                 or (leg or {}).get("bound_market") or "").lower()
    outcome = str((leg or {}).get("outcome")
                  or (leg or {}).get("bound_outcome") or "").strip()
    low = outcome.lower()
    if low.startswith("under"):
        return True
    if "or under" in market:
        return True
    if "both halves under" in market and low == "yes":
        return True
    if "both halves over" in market and low == "no":
        return True
    if _is_gg_no is not None:
        return bool(_is_gg_no((leg or {}).get("market"),
                              outcome,
                              (leg or {}).get("market_family")))
    return ("gg/ng" in market or "both teams" in market) \
        and low == "no"


def leg_probability(leg):
    """Claimed win probability as a fraction, or None.

    Confidence first (the published claim), then c_hat, then
    raw_prob. A missing claim stays missing: never invented."""
    for key in ("confidence", "c_hat", "raw_prob"):
        pts = _num((leg or {}).get(key))
        if pts is not None and 0.0 < pts <= 100.0:
            return pts / 100.0
    return None


def _odds_of(leg, bound_odds=None):
    if bound_odds is not None:
        if isinstance(bound_odds, dict):
            bound = _num(bound_odds.get((leg or {}).get("eventId")))
            if bound is not None:
                return bound
        else:
            bound = _num(bound_odds)
            if bound is not None:
                return bound
    bound = _num((leg or {}).get("bound_odds"))
    if bound is not None and bound_odds is not None:
        return bound
    return _num((leg or {}).get("odds"))


def slip_metrics(legs, bound_odds=None):
    """Joint hit probability, 1-in-N, implied probability and EV.

    Joint probability is the product of leg claims (independence
    stated, not hidden). EV is joint times combined odds minus 1,
    per unit stake, before any push refund. When a leg claim or a
    price is missing, the fields that need it are None and the leg
    is named. Nothing is guessed."""
    legs = list(legs or [])
    combined = 1.0
    priced = bool(legs)
    for leg in legs:
        odds = _odds_of(leg, bound_odds)
        if odds is None or odds <= 1.0:
            priced = False
            break
        combined *= odds
    joint = 1.0 if legs else None
    missing = []
    for leg in legs:
        p = leg_probability(leg)
        if p is None:
            missing.append((leg or {}).get("eventId"))
        elif joint is not None:
            joint *= p
    if missing:
        joint = None
    return {
        "n_legs": len(legs),
        "combined_odds": round(combined, 6) if priced else None,
        "joint_hit_probability": joint,
        "one_in_n": (1.0 / joint) if joint else None,
        "implied_probability": (1.0 / combined) if priced else None,
        "ev": (joint * combined - 1.0)
        if joint is not None and priced else None,
        "missing_probability_legs": missing,
        "basis": "bound_odds" if bound_odds is not None
        else "analysed_odds",
        "independence_assumed": True,
    }


def label_class(category, legs, cfg=None):
    """Lottery, odds-target, long-shot or clean (Q11)."""
    name = str(category or "").strip().lower()
    if name in LOTTERY_CATEGORIES:
        return "lottery"
    if name == "singles_basket":
        return "clean"  # ten 1-leg codes, not one long slip
    if name in ODDS_TARGET_CATEGORIES:
        return "odds_target"
    if cfg:
        for cat in cfg.get("categories") or []:
            if cat.get("name") == name and \
                    (cat.get("build") or {}).get("target"):
                return "odds_target"
    if len(legs or []) >= LONG_SLIP_LEGS:
        return "long_shot"
    return "clean"


def _fmt_pct(value):
    return "unavailable" if value is None else "%.2f%%" % (value * 100)


def metrics_line(category, legs, metrics=None, cfg=None):
    """The one printed line every slip carries (Q11)."""
    m = metrics or slip_metrics(legs)
    label = label_class(category, legs, cfg)
    one_in = ("1-in-%.1f" % m["one_in_n"]) if m["one_in_n"] \
        else "1-in-N unavailable"
    ev = ("EV %+.1f%%" % (m["ev"] * 100)) if m["ev"] is not None \
        else "EV unavailable"
    combined = ("combined odds %.2f" % m["combined_odds"]) \
        if m["combined_odds"] else "combined odds unavailable"
    line = ("Slip honesty: joint hit probability %s (%s), "
            "implied probability %s, %s, %s, %d leg(s), "
            "label %s"
            % (_fmt_pct(m["joint_hit_probability"]), one_in,
               _fmt_pct(m["implied_probability"]), ev, combined,
               m["n_legs"], label.replace("_", "-")))
    if label == "lottery":
        line += ("; Lottery label: long shot, expect to lose "
                 "this stake, not low-variance, not safe")
    elif label == "odds_target":
        line += ("; odds-target label: the target is a price, "
                 "not a promise, not low-variance, not safe")
    elif label == "long_shot":
        line += ("; long slip label: not low-variance, not safe")
    if m["missing_probability_legs"]:
        line += ("; joint probability unavailable, leg claim "
                 "missing for %s"
                 % ", ".join(str(x) for x in
                             m["missing_probability_legs"]))
    return line


def assert_label_honest(category, legs, display_name=None, cfg=None):
    """No slip is sold as low-variance or safe (Q11, Q12)."""
    display = str(display_name or category or "")
    low = display.lower()
    for phrase in BANNED_LABEL_PHRASES:
        if phrase in low:
            raise SlipContractError(
                "label honesty: %r sells a %s slip as %r"
                % (display, label_class(category, legs, cfg), phrase))
    return True


def honest_display_name(category, display, legs, requested=None):
    """Rename a short slip to its achieved count (Q12)."""
    n = len(legs or [])
    if requested and n < requested:
        if n == 0:
            name = "%s (no qualifying legs)" % display
        else:
            name = "%s (%d legs)" % (display, n)
        return name, ("renamed from %r: shipped %d of %d legs, "
                      "sold as %r, never padded"
                      % (display, n, requested, name))
    return display, None


def _gate_reasons(category, leg):
    """Engine gate failures for one leg, named (Q11 pool rule)."""
    reasons = []
    if (leg or {}).get("verdict") not in (None, "SELECTION"):
        reasons.append("verdict_%s"
                       % str(leg.get("verdict")).lower())
    if _parity is None:
        reasons.append("gate_unavailable")
        return reasons
    probe = dict(leg or {})
    _parity.ensure_lb_fields(probe)
    for reason in _parity.admission_reasons(category, probe):
        reasons.append(reason)
    return reasons


def _kickoff_ok(leg, booking_time):
    if booking_time is None:
        return True
    kickoff = _parse_time((leg or {}).get("kickoff_wat")
                          or (leg or {}).get("kickoff"))
    if kickoff is None:
        return False
    return (kickoff - booking_time).total_seconds() \
        > KICKOFF_BUFFER_MIN * 60


def leg_contract_reason(category, leg, booking_time=None):
    """First hard-contract failure for one leg, or None."""
    if not isinstance(leg, dict):
        return "not_a_leg"
    if is_under_direction(leg):
        return "under_direction"
    if booking_time is not None and not _kickoff_ok(leg, booking_time):
        return "kickoff_within_10_min"
    gate = _gate_reasons(category, leg)
    if gate:
        return "gate_failed:%s" % ",".join(gate)
    return None


def contract_violations(category, legs, requested=None,
                        booking_time=None, display_name=None,
                        cfg=None):
    """Every hard assertion failure on one slip (Q12)."""
    legs = list(legs or [])
    violations = []
    if len(legs) > MAX_LEGS:
        violations.append(
            "over_50_legs: %d legs exceeds the 50 leg cap"
            % len(legs))
    seen = set()
    for leg in legs:
        eid = str((leg or {}).get("eventId") or "")
        if eid and eid in seen:
            violations.append("duplicate fixture %s on one slip" % eid)
        seen.add(eid)
        reason = leg_contract_reason(category, leg, booking_time)
        if reason:
            violations.append("%s: %s [%s: %s]"
                              % (reason, eid, (leg or {}).get("market"),
                                 (leg or {}).get("outcome")))
    try:
        assert_label_honest(category, legs, display_name, cfg)
    except SlipContractError as exc:
        violations.append(str(exc))
    return violations


def assert_slip_contract(category, legs, requested=None,
                         booking_time=None, display_name=None,
                         cfg=None):
    """Raise SlipContractError on any violation. True when clean."""
    violations = contract_violations(
        category, legs, requested, booking_time, display_name, cfg)
    if violations:
        raise SlipContractError(
            "slip contract failed for %s: %s"
            % (category, "; ".join(violations)))
    return True


def _quality(leg):
    if not leg:
        return None
    return {"eventId": leg.get("eventId"),
            "match": "%s v %s" % (leg.get("home"), leg.get("away")),
            "market": leg.get("market"),
            "outcome": leg.get("outcome"),
            "confidence": _num(leg.get("confidence")),
            "value_edge": _num(leg.get("value_edge")),
            "lb_ev": _num(leg.get("lb_ev")),
            "odds": _num(leg.get("odds"))}


def _exclusion(leg, reason, replacement=None):
    return {"eventId": (leg or {}).get("eventId"),
            "match": "%s v %s" % ((leg or {}).get("home"),
                                  (leg or {}).get("away")),
            "market": (leg or {}).get("market"),
            "outcome": (leg or {}).get("outcome"),
            "reason": reason,
            "replacement_quality": _quality(replacement),
            "replacement_note": (
                "next qualifying pool leg named; it ships only "
                "through the builder rank, never as padding"
                if replacement else
                "no qualifying replacement; slip ships short, "
                "never padded")}


def enforce_slip_contract(category, legs, pool=None, requested=None,
                          booking_time=None):
    """Shorten a slip to contract-clean legs (Q12).

    Returns (kept, exclusions). Each exclusion logs the reason and
    the replacement quality: the best qualifying pool leg not kept,
    or None with the ships-short note. Nothing here substitutes a
    leg in; the builder rank owns membership."""
    kept, exclusions = [], []
    seen = set()
    ranked_pool = _rank(pool or [])
    kept_ids = {str(l.get("eventId") or "") for l in legs or []}

    def replacement():
        for cand in ranked_pool:
            eid = str(cand.get("eventId") or "")
            if eid in kept_ids or eid in seen:
                continue
            if leg_contract_reason(category, cand, booking_time):
                continue
            return cand
        return None

    for leg in legs or []:
        eid = str((leg or {}).get("eventId") or "")
        if len(kept) >= MAX_LEGS:
            exclusions.append(_exclusion(leg, "over_50_legs",
                                         replacement()))
            continue
        if eid and eid in seen:
            exclusions.append(_exclusion(leg, "duplicate_fixture",
                                         replacement()))
            continue
        reason = leg_contract_reason(category, leg, booking_time)
        if reason:
            exclusions.append(_exclusion(leg, reason, replacement()))
            continue
        kept.append(leg)
        seen.add(eid)
    return kept, exclusions


def _rank(legs, by_slip_score=False):
    """Accuracy rank. Slip Score is the combined score; the
    Top N by Slip Score slips rank on it first. Other short
    slips rank confidence first, then Slip Score."""
    def key(leg):
        conf = -(_num((leg or {}).get("confidence")) or 0.0)
        score = -(_num((leg or {}).get("slip_score"))
                  if _num((leg or {}).get("slip_score")) is not None
                  else (_num((leg or {}).get("combined_score")) or 0.0))
        first, second = (score, conf) if by_slip_score \
            else (conf, score)
        return (first, second,
                str((leg or {}).get("eventId") or ""))
    return sorted([l for l in legs or [] if isinstance(l, dict)],
                  key=key)


def _eligible_pool(category, verdicts, booking_time=None):
    """Slip-eligible legs only, one per fixture, ranked (Q11)."""
    out, exclusions, seen = [], [], set()
    ranked = (rank_by_slip_score(verdicts, category, booking_time)
              if str(category).endswith("_slip_score")
              else _rank(verdicts))
    # Null-score legs are exclusions, never ranked fillers.
    if str(category).endswith("_slip_score"):
        ranked_ids = {id(l) for l in ranked}
        for leg in verdicts or []:
            if isinstance(leg, dict) and id(leg) not in ranked_ids:
                exclusions.append(_exclusion(
                    leg, leg_contract_reason(category, leg,
                                             booking_time)
                    or "slip_score_null"))
    for leg in ranked:
        eid = str(leg.get("eventId") or "")
        if eid in seen:
            exclusions.append(_exclusion(leg, "duplicate_fixture"))
            continue
        reason = leg_contract_reason(category, leg, booking_time)
        if reason:
            exclusions.append(_exclusion(leg, reason))
            continue
        seen.add(eid)
        out.append(leg)
    return out, exclusions


def build_short_slips(verdicts, booking_time=None, cfg=None):
    """P1-P7 from the slip-eligible pool. P8 is no_bet_list.

    Every slip ships short rather than padded, renames when short,
    and carries metrics, the printed line and exclusions. The
    singles basket is ten separate 1-leg entries under "singles",
    never one 10-leg slip."""
    built = {}
    for name, display, n in SHORT_SLIP_SPECS:
        pool, exclusions = _eligible_pool(name, verdicts, booking_time)
        legs = pool[:n]
        kept, dropped = enforce_slip_contract(
            name, legs, pool=pool, requested=n,
            booking_time=booking_time)
        disp, note = honest_display_name(name, display, kept, n)
        metrics = slip_metrics(kept)
        built[name] = {
            "category": name, "display_name": disp,
            "requested_legs": n, "legs": kept,
            "metrics": metrics,
        "joint_p": metrics.get("joint_hit_probability"),
        "implied_p": metrics.get("implied_probability"),
        "ev": metrics.get("ev"),
        "one_in_n": metrics.get("one_in_n"),
            "joint_p": metrics["joint_hit_probability"],
            "implied_p": metrics["implied_probability"],
            "ev": metrics["ev"],
            "one_in_n": metrics["one_in_n"],
            "metrics_line": metrics_line(name, kept, metrics, cfg),
            "label_class": label_class(name, kept, cfg),
            "exclusions": exclusions + dropped,
            "shortfall": note,
            "step_up_only": name == "top_8_slip_score",
            "default": name != "top_8_slip_score",
        }
    name, display, n = SINGLES_BASKET
    pool, exclusions = _eligible_pool(name, verdicts, booking_time)
    singles = []
    for leg in pool[:n]:
        metrics = slip_metrics([leg])
        singles.append({
            "category": name, "legs": [leg], "metrics": metrics,
            "metrics_line": metrics_line(name, [leg], metrics, cfg),
            "label_class": "clean"})
    disp, note = honest_display_name(name, display, singles, n)
    built[name] = {
        "category": name, "display_name": disp,
        "requested_legs": n, "legs": [s["legs"][0] for s in singles],
        "singles": singles,
        "metrics": slip_metrics([s["legs"][0] for s in singles]),
        "metrics_line": (
            "Singles Basket: %d separate 1-leg code(s); each code "
            "prints its own joint hit probability and 1-in-N; "
            "the basket is scored as wins out of %d"
            % (len(singles), len(singles))),
        "label_class": "clean",
        "exclusions": exclusions, "shortfall": note,
        "step_up_only": False, "default": True,
    }
    return built


def no_bet_list(verdicts, booking_time=None):
    """P8: fixtures that are not slip-eligible, with the reason.

    Presentation of the Q1 and Q7 decisions, not a new slip. The
    reason comes from pipeline state: the recorded no-bet reason
    when present, else the gate that blocks the leg."""
    rows = []
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        if v.get("verdict") == "NO_BET":
            reason = v.get("no_bet_reason") or "no_bet"
        else:
            reason = leg_contract_reason("single_pick", v,
                                         booking_time)
            if reason is None:
                continue
        rows.append({
            "eventId": v.get("eventId"),
            "match": "%s v %s" % (v.get("home"), v.get("away")),
            "league": v.get("league"),
            "kickoff_wat": v.get("kickoff_wat"),
            "market": v.get("market"), "outcome": v.get("outcome"),
            "reason": reason, "label": "No bet"})
    return rows


def format_no_bet_list(rows):
    lines = ["No Bet List: %d fixture(s) not slip-eligible"
             % len(rows or [])]
    for row in rows or []:
        lines.append("No bet: %s [%s: %s] - %s"
                     % (row["match"], row.get("market"),
                        row.get("outcome"), row["reason"]))
    return lines


# ---------------------------------------------------------- Slip Score
SLIP_SCORE_VERSION = "slip_score_v1.0"
# Weights provisional pending Peter approval (19 Dec 2026).
SLIP_SCORE_WEIGHTS = {"P": 40, "E": 25, "D": 15, "F": 10, "S": 10}
_TIER_VALUES = {"full": 1.00, "standard": 0.75, "sparse": 0.45}


def _clamp01(x):
    return min(1.0, max(0.0, x))


def _data_tier_value(leg):
    for key in ("data_tier", "coverage_tier", "tier"):
        raw = (leg or {}).get(key)
        if isinstance(raw, str) and raw.strip().lower() in _TIER_VALUES:
            return _TIER_VALUES[raw.strip().lower()], raw.strip().title()
    cov = (leg or {}).get("coverage") or {}
    if isinstance(cov, dict):
        raw = cov.get("tier")
        if isinstance(raw, str) and raw.strip().lower() in _TIER_VALUES:
            return _TIER_VALUES[raw.strip().lower()], raw.strip().title()
    return None, None


def _odds_age_hours(leg, ranking_time=None):
    age = _num((leg or {}).get("odds_age_hours"))
    if age is not None:
        return age
    stamp = None
    for key in ("odds_timestamp", "odds_fetched_at", "odds_at",
                "priced_at"):
        stamp = _parse_time((leg or {}).get(key))
        if stamp is not None:
            break
    if stamp is None or ranking_time is None:
        return None
    return (ranking_time - stamp).total_seconds() / 3600.0


def _story_value(leg):
    leg = leg or {}
    if leg.get("pivoted") or leg.get("story_pivot") or \
            leg.get("approved_pivot"):
        return 0.60, "pivot"
    if leg.get("story_aligned") is True or \
            leg.get("story_exact_match") is True or \
            leg.get("story_aligned_fallthrough") is True:
        return 1.00, "aligned"
    pick = leg.get("story_pick") or {}
    if pick.get("market") and leg.get("story_disagrees") is False and \
            str(leg.get("market") or "").strip().lower() == \
            str(pick.get("market") or "").strip().lower() and \
            str(leg.get("outcome") or "").strip().lower() == \
            str(pick.get("outcome") or "").strip().lower():
        return 1.00, "aligned"
    return None, None


def compute_slip_score(leg, category="top_3_slip_score",
                       booking_time=None, ranking_time=None):
    """Slip Score v1.0, ranking only inside eligibility.

    40P + 25E + 15D + 10F + 10S, weights provisional pending
    Peter approval. Returns None (null, never zero) for an
    ineligible leg or a missing input, so a failed leg can
    never sit at the bottom of a ranked list waiting to fill
    a slip. Nothing is filled in with a default."""
    if leg_contract_reason(category, leg, booking_time):
        return None
    p = leg_probability(leg)
    odds = _num((leg or {}).get("odds"))
    tier_value, tier_name = _data_tier_value(leg)
    age = _odds_age_hours(leg, ranking_time or booking_time)
    story_value, story_name = _story_value(leg)
    if p is None or odds is None or odds <= 1.0 or \
            tier_value is None or age is None or age < 0 or \
            story_value is None:
        return None
    ev = p * odds - 1.0
    parts = {
        "P": 40 * _clamp01((p - 0.45) / 0.50),
        "E": 25 * _clamp01((ev + 0.218) / 0.318),
        "D": 15 * tier_value,
        "F": 10 * _clamp01(1 - age / 8.0),
        "S": 10 * story_value,
    }
    return {"version": SLIP_SCORE_VERSION,
            "weights_provisional_pending_approval": True,
            "score": sum(parts.values()),
            "score_printed": round(sum(parts.values()), 1),
            "parts": parts, "p": p, "headline_ev": ev,
            "data_tier": tier_name, "odds_age_hours": age,
            "story_status": story_name}


def slip_score_sort_key(leg, scored):
    """Deterministic tie breaks from the design, in order."""
    tier_rank = {"Full": 0, "Standard": 1, "Sparse": 2}
    return (-scored["score"], -scored["p"], -scored["headline_ev"],
            scored["odds_age_hours"],
            tier_rank.get(scored["data_tier"], 3),
            0 if scored["story_status"] == "aligned" else 1,
            str((leg or {}).get("kickoff_wat") or ""),
            str((leg or {}).get("eventId") or ""),
            str((leg or {}).get("market") or ""),
            str((leg or {}).get("specifier") or ""),
            str((leg or {}).get("outcome") or ""))


def rank_by_slip_score(legs, category="top_3_slip_score",
                       booking_time=None, ranking_time=None):
    """Eligible scored legs, best first. Null scores never rank.
    Stamps slip_score, parts and version on each kept leg."""
    scored = []
    for leg in legs or []:
        result = compute_slip_score(
            leg, category, booking_time, ranking_time)
        if result is None:
            continue
        leg["slip_score"] = result["score"]
        leg["slip_score_parts"] = result["parts"]
        leg["slip_score_version"] = result["version"]
        scored.append((slip_score_sort_key(leg, result), leg))
    scored.sort(key=lambda item: item[0])
    return [leg for _key, leg in scored]


# --------------------------------------------------------------- Q17

def reprice_slip(category, legs, bound_odds, booking_time=None):
    """Reprice at binding and drop outside the category band.

    bound_odds maps eventId to the live bound price. Kept legs
    carry analysed_odds, bound_odds and lb_ev repriced at the bound
    price. Dropped legs publish analysed versus bound odds, drift
    and the reason. Metrics recompute from bound odds."""
    kept, dropped = [], []
    bound_map = {}
    for leg in legs or []:
        eid = (leg or {}).get("eventId")
        analysed = _num((leg or {}).get("odds"))
        bound = _num((bound_odds or {}).get(eid)) \
            if isinstance(bound_odds, dict) else _num(bound_odds)
        drift = (abs(bound - analysed) / analysed
                 if analysed and bound else None)
        record = {"eventId": eid,
                  "match": "%s v %s" % ((leg or {}).get("home"),
                                        (leg or {}).get("away")),
                  "market": (leg or {}).get("market"),
                  "outcome": (leg or {}).get("outcome"),
                  "analysed_odds": analysed, "bound_odds": bound,
                  "drift_pct": (round(drift * 100.0, 2)
                                if drift is not None else None)}
        reason = None
        if bound is None or bound <= 1.0:
            reason = "bound_odds_missing"
        elif is_under_direction(leg):
            reason = "under_direction"
        elif booking_time is not None and \
                not _kickoff_ok(leg, booking_time):
            reason = "kickoff_within_10_min"
        elif _parity is None:
            reason = "gate_unavailable"
        else:
            reason = _parity.bound_admission_reason(
                category, leg, bound)
        if reason:
            dropped.append(dict(record, reason=reason))
            continue
        probe = copy.deepcopy(leg)
        probe["analysed_odds"] = analysed
        probe["bound_odds"] = bound
        probe["drift_flag"] = _parity.drift_flag(leg, bound)
        _parity.ensure_lb_fields(probe, odds=bound)
        kept.append(probe)
        bound_map[eid] = bound
    metrics = slip_metrics(kept, bound_odds=bound_map)
    return {"category": category, "legs": kept, "dropped": dropped,
            "metrics": metrics,
        "joint_p": metrics.get("joint_hit_probability"),
        "implied_p": metrics.get("implied_probability"),
        "ev": metrics.get("ev"),
        "one_in_n": metrics.get("one_in_n"),
            "joint_p": metrics["joint_hit_probability"],
            "implied_p": metrics["implied_probability"],
            "ev": metrics["ev"],
            "one_in_n": metrics["one_in_n"],
            "metrics_line": metrics_line(category, kept, metrics),
            "label_class": label_class(category, kept),
            "bound_odds": bound_map}


def _manifest_slip(entry):
    legs = entry.get("legs") or []
    bound = entry.get("bound_odds") or {}
    category = entry.get("category")
    metrics = entry.get("metrics") or slip_metrics(
        legs, bound_odds=bound or None)
    return {
        "slip_id": entry.get("slip_id") or category,
        "p_category": entry.get("p_category"),
        "category": category,
        "display_name": entry.get("display_name"),
        "code": entry.get("code"),
        "label_class": entry.get("label_class")
        or label_class(category, legs),
        "metrics": metrics,
        "joint_p": metrics.get("joint_hit_probability"),
        "implied_p": metrics.get("implied_probability"),
        "ev": metrics.get("ev"),
        "one_in_n": metrics.get("one_in_n"),
        "metrics_line": entry.get("metrics_line")
        or metrics_line(category, legs, metrics),
        "legs": [{
            "eventId": leg.get("eventId"),
            "match": "%s v %s" % (leg.get("home"), leg.get("away")),
            "market": leg.get("market")
            or leg.get("bound_market"),
            "outcome": leg.get("outcome")
            or leg.get("bound_outcome"),
            "specifier": leg.get("specifier")
            or leg.get("bound_specifier"),
            "analysed_odds": _num(leg.get("analysed_odds"))
            if leg.get("analysed_odds") is not None
            else _num(leg.get("odds")),
            "bound_odds": _num(
                bound.get(leg.get("eventId"),
                          bound.get(str(leg.get("eventId")))))
            if isinstance(bound, dict)
            and bound.get(str(leg.get("eventId"))) is not None
            else _num(leg.get("bound_odds")),
            "confidence": _num(leg.get("confidence")),
            "lb_ev_bound": _num(leg.get("lb_ev")),
        } for leg in legs],
        "dropped": list(entry.get("dropped") or []),
    }


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, default=str)


def booking_manifest(date=None, booker=None, slips=None,
                     generated_at=None, drops=None):
    """Signed booking manifest (Q17): hash signature, no secrets."""
    manifest = {
        "manifest_version": 1,
        "date": date, "booker": booker,
        "generated_at": generated_at,
        "slips": [_manifest_slip(s) for s in slips or []],
        "drops": list(drops or []),
        "clean_lb_floor": CLEAN_LB_FLOOR,
        "bind_drift_max": BIND_DRIFT_MAX,
        "coherence_max_pts": COHERENCE_MAX_PTS,
        "signature_algorithm": "sha256",
    }
    manifest["by_slip_id"] = {e["slip_id"]: e
                              for e in manifest["slips"]}
    manifest["signature"] = hashlib.sha256(
        _canonical(manifest).encode("utf-8")).hexdigest()
    return manifest


def verify_manifest(manifest):
    """True when the hash signature matches the manifest body."""
    if not isinstance(manifest, dict):
        return False
    signature = manifest.get("signature")
    if not signature:
        return False
    body = {k: v for k, v in manifest.items() if k != "signature"}
    expect = hashlib.sha256(
        _canonical(body).encode("utf-8")).hexdigest()
    return hmac.compare_digest(str(signature), expect)
