#!/usr/bin/env python3
"""Slip contract: Q11, Q12, Q17 and the P1-P8 short slips.

DeepSeek audit implementation, 19 Dec 2026, Slice C. Pure module:
no network, no booking calls, no stakes. Codes load only, and this
module never mints one.

Q11. The slip-eligible pool comes from the engine gates only
(leg_parity admission: coherence quarantine, Lottery fence,
audit and thin-data blocks). Below the former clean floor is a
ranking penalty and a printed negative lb_ev label since Peter
discarded that fence on 24 Dec 2026, never an exclusion here. Every slip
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
probability recompute from bound odds. A leg below minus 21.8
percent lower-bound EV at the bound price ships stamped and
labelled negative lb_ev, on clean categories and Lottery alike.
A leg drops outside the Lottery sanity fence or past the 25
point coherence fence. Drift past 25 percent is flagged and
kept at the bound price (Peter, 24 Dec 2026). Analysed versus bound odds
and drop reasons publish in the booking manifest. The manifest
carries a SHA-256 hash of its canonical form. No secret key is
used: the hash catches a copy that was edited or corrupted
without updating the hash. It does not prove who made the record,
and a deliberate edit can recompute it. It is not tamper proof.

Conventions pinned 19 Dec 2026. A naive kickoff_wat or booking
time is WAT (Africa/Lagos, UTC+1, no daylight saving); aware
times keep their own offset. Confidence, c_hat and raw_prob use
the leg_parity percent-or-fraction rule: a value above 1 is a
percent, a value at or below 1 is a fraction. A slip_id is a
within-day join key only: join on date plus slip_id, never on
slip_id alone across days. P2 Double Pick reuses steady_2
(display name only); build_short_slips builds P1 and P3 to P7
plus the P7 basket, and never a second Double Pick.

P1-P8. Single, double, top-3, top-5, top-8 step-up only, non-Under
3-leg (Over legs eligible: the ban is Under outcomes, not the
market name), singles basket of ten 1-leg codes, and the no-bet
list presentation. Shared guardrails: slip-eligible legs only, one
leg per fixture, kickoff more than 30 minutes after booking, live
reprice at binding, joint probability and 1-in-N printed, drop
rather than substitute a non-qualifying leg.
"""
import copy
import hashlib
import hmac
import importlib.util
import json
import math
import re
import os
from datetime import datetime, timedelta, timezone

try:
    import leg_parity as _parity
except Exception:  # noqa: BLE001 - contract must fail closed below
    _parity = None

try:
    from market_register import is_gg_no as _is_gg_no
    from market_register import is_under_direction as _shared_is_under
except Exception:  # noqa: BLE001
    _is_gg_no = None

MAX_LEGS = 50
try:
    import board_presentation as _board_presentation
except Exception:  # noqa: BLE001 - fallback literal below
    _board_presentation = None
# Shared definition in board_presentation, matching the booker.
KICKOFF_BUFFER_MIN = (
    _board_presentation.BOOKABLE_BUFFER_MINUTES
    if _board_presentation is not None else 30)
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

# Active short shapes after Peter retired six categories on
# 23 Dec 2026. Single Pick and Singles Basket remain core.
# Double Pick reuses steady_2 and is built by the config builder.
SHORT_SLIP_SPECS = (
    ("single_pick", "Single Pick", 1),
)
SINGLES_BASKET = ("singles_basket", "Singles Basket (separate codes)", 10)
SHORT_SLIP_NAMES = frozenset(
    [s[0] for s in SHORT_SLIP_SPECS] + [SINGLES_BASKET[0]])

# Active P labels only. Historical P3 to P6 labels stay in a
# separate map so old records can be read without making retired
# categories buildable or bookable on a new board.
P_CATEGORY = {"single_pick": "P1", "steady_2": "P2",
              "singles_basket": "P7"}
HISTORICAL_P_CATEGORY = {
    "top_3_slip_score": "P3", "top_5_slip_score": "P4",
    "top_8_slip_score": "P5", "non_under_three": "P6"}
RETIRED_CATEGORIES = frozenset({
    "top_3_slip_score", "top_5_slip_score", "top_8_slip_score",
    "non_under_three", "verified_three", "plus_line_away_five"})


def p_category_for(category):
    """P label for an active or historical category.

    Retired P3 to P6 categories never build on a new board, but a
    historical booking record or manifest must keep its original
    label instead of losing it to None.
    """
    return (P_CATEGORY.get(category)
            or HISTORICAL_P_CATEGORY.get(category))
WAT = timezone(timedelta(hours=1), "WAT")


def stable_slip_id(category, singles_index=None):
    """Within-day slip id. The same id recurs every day and a
    basket position can hold a different leg on another run, so
    history joins must use date plus slip_id (manifest slip_key
    carries both). A renamed short slip keeps its category id."""
    if singles_index:
        return "singles_basket_%02d" % int(singles_index)
    return str(category or "")


def _singles_index_of(name, entry=None):
    entry = entry or {}
    idx = entry.get("singles_index")
    if idx:
        return int(idx)
    text = str(name or entry.get("slip_id") or "")
    tail = text.replace(" ", "_").rsplit("_", 1)[-1]
    return int(tail) if tail.isdigit() else None


# Slice D release gates, guarded: the call activates when
# release_gates is present (sequence D, A, B, C). It refuses
# slips when the module should be present but is missing: the
# GOAT_RELEASE_GATES_REQUIRED flag, or gate_modules_manifest.json
# beside this module listing release_gates.py after the rebase.
def _load_release_gates():
    try:
        spec = importlib.util.find_spec("release_gates")
    except Exception:  # noqa: BLE001
        spec = None
    if spec is None:
        return None, False
    try:
        import release_gates
        return release_gates, False
    except Exception:  # noqa: BLE001 - present but broken
        return None, True


_release_gates, _release_gates_broken = _load_release_gates()


def _release_gates_is_required():
    if os.environ.get("GOAT_RELEASE_GATES_REQUIRED", "").lower() \
            in ("1", "true", "yes", "on"):
        return True
    manifest = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "gate_modules_manifest.json")
    try:
        with open(manifest, encoding="utf-8") as fh:
            return "release_gates.py" in fh.read()
    except OSError:
        return False


_release_gates_required = _release_gates_is_required()


def release_gate_reason(category, leg):
    """Slice D slip_leg_violations for every category, Lottery
    included, or None. Absent and not required yet: no call.
    Present but broken, or required but missing: fail closed."""
    if _release_gates is None:
        if _release_gates_broken or _release_gates_required:
            return "release_gates_missing"
        return None
    fn = getattr(_release_gates, "slip_leg_violations", None)
    if fn is None:
        return "release_gates_missing"
    # Exact Slice D signature, confirmed in ds19-gates
    # release_gates.py: slip_leg_violations(category, leg,
    # verdict=None, cfg=None). A plain verdict record fills
    # verdict. A synthetic leg never passes itself as its
    # own verdict: sourced, alternative or parity-carrying
    # legs judge by stored parity provenance, so a copied
    # stamp cannot sign itself (lane 447, 25 Dec 2026). No
    # fallback guessing: any exception is a named reason
    # and fails closed.
    _sourced = str((leg or {}).get("sourced_from") or "")
    _parity_record = (leg or {}).get("parity") \
        if isinstance((leg or {}).get("parity"), dict) else {}
    _synthetic = bool(
        (_sourced and _sourced != "family_final_selection")
        or (leg or {}).get("is_alt") is True
        or any(str(_parity_record.get(key) or "").strip()
               for key in ("verdict_market", "verdict_specifier",
                           "verdict_outcome",
                           "verdict_event_id"))
        or "verdict_arbiter_final" in _parity_record)
    try:
        violations = fn(
            category, leg,
            verdict=None if _synthetic else leg)
    except Exception as exc:  # noqa: BLE001 - named, fail closed
        return "release_gate_error:%s" % type(exc).__name__
    if isinstance(violations, str):
        violations = [violations]
    if violations:
        return "release_gate:%s" % ",".join(
            str(v) for v in violations)
    return None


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
        # Naive pipeline times are WAT, never UTC (pinned above).
        dt = dt.replace(tzinfo=WAT)
    return dt


def is_under_direction(leg):
    """Under outcome or GG-No. The market name alone never bans:
    Over/Under with an Over outcome stays eligible (P6)."""
    market = (leg or {}).get("market") or (leg or {}).get("bound_market")
    outcome = (leg or {}).get("outcome") \
        or (leg or {}).get("bound_outcome")
    # One fence, one home: market_register.is_under_direction.
    # The local copy missed low Goal Bounds and the To Score or
    # To Win Either Half No shapes.
    try:
        return bool(_shared_is_under(
            market, outcome, (leg or {}).get("market_family")))
    except Exception:
        low = str(outcome or "").strip().lower()
        name = str(market or "").lower()
        if low.startswith("under"):
            return True
        if "both halves under" in name and low == "yes":
            return True
        if "both halves over" in name and low == "no":
            return True
        return ("gg/ng" in name or "both teams" in name) \
            and low == "no"


def leg_probability(leg):
    """Claimed win probability as a fraction, or None.

    Confidence first (the published claim), then c_hat, then
    raw_prob. A missing claim stays missing: never invented."""
    for key in ("confidence", "c_hat", "raw_prob"):
        pts = _num((leg or {}).get(key))
        if pts is not None and 0.0 < pts <= 100.0:
            # Percent-or-fraction, the leg_parity._pct rule.
            prob = pts / 100.0 if pts > 1.0 else pts
            # Exactly 1.0 (or 100) claims certainty. No leg is
            # certain, and 1.0 is ambiguous with 1 percent, so
            # the claim is unusable rather than a free win.
            return prob if prob < 1.0 else None
    return None


def _bound_map(bound_odds):
    """Bound odds keyed by string eventId at every boundary, so
    integer and string ids judge the same leg the same way."""
    if not isinstance(bound_odds, dict):
        return None
    return {str(k): v for k, v in bound_odds.items()}


def _odds_of(leg, bound_odds=None):
    if bound_odds is not None:
        bound_map = _bound_map(bound_odds)
        if bound_map is not None:
            bound = _num(bound_map.get(
                str((leg or {}).get("eventId"))))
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
    if str(category or "").endswith("_slip_score"):
        line += ("; Slip Score v1.0 weights provisional "
                 "pending owner approval")
    if p_category_for(str(category or "")):
        # D2/D10 (19 Dec 2026): trial label on every P slip,
        # including a historical retired P slip being read back.
        line += ("; trial slip, 14 scored days, kill below "
                 "-7 units, not approved permanent")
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
    # The metrics line itself says "not safe": a negated phrase
    # is the honesty label, never a sales claim.
    for negated in ("not low-variance", "not low variance",
                    "not safe"):
        low = low.replace(negated, "")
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
    start = _parse_time(booking_time)
    if kickoff is None or start is None:
        return False
    return (kickoff - start).total_seconds() \
        > KICKOFF_BUFFER_MIN * 60


def leg_contract_reason(category, leg, booking_time=None):
    """First hard-contract failure for one leg, or None."""
    if not isinstance(leg, dict):
        return "not_a_leg"
    nested = leg.get("one_engine") if isinstance(
        leg.get("one_engine"), dict) else {}
    if nested.get("slip_eligible_basis") != "slip_builder" and (
            leg.get("slip_eligible") is False
            or nested.get("slip_eligible") is False):
        # Gate-set false wins in the short-slip pool, the
        # replacement quality and the final assertion alike. A
        # false the slip builder stamped itself is its contract
        # stamp, not an earlier gate verdict.
        return "gate_false_slip_ineligible"
    if is_under_direction(leg):
        return "under_direction"
    if booking_time is not None and not _kickoff_ok(leg, booking_time):
        return "kickoff_within_30_min"
    gate = release_gate_reason(category, leg)
    if gate:
        return gate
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
    if category == "singles_basket" and len(legs) > 1:
        # One-leg basket assertion (PR #829 re-review High A):
        # both bookers inherit it at mint, so a combined basket
        # slip can never assert clean and book as one code.
        violations.append(
            "singles_basket_combined: %d legs on one basket "
            "slip; the basket books as separate 1-leg codes"
            % len(legs))
    if len(legs) > MAX_LEGS:
        violations.append(
            "over_50_legs: %d legs exceeds the 50 leg cap"
            % len(legs))
    if requested and len(legs) < requested:
        # Short is honest only under a renamed display that says
        # the achieved count. Under the full label it is a breach.
        disp = str(display_name or "")
        renamed = ("(%d legs)" % len(legs)) in disp \
            or "no qualifying" in disp.lower()
        if not renamed:
            violations.append(
                "short_of_requested: ships %d of %d legs under "
                "the full label %r; rename to the achieved count"
                % (len(legs), requested, disp or category))
    seen = set()
    for leg in legs:
        eid = str((leg or {}).get("eventId") or "")
        if not eid:
            violations.append(
                "missing_event_id: a leg with no fixture id "
                "cannot prove one leg per fixture")
        elif eid in seen:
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


def _stamp_clean_floor(leg):
    """Stamp below_clean_floor and clean_floor_penalty_pts.

    Peter discarded the clean floor as a fence on 24 Dec 2026.
    A shipped leg below minus 21.8 percent lower-bound EV, or
    with that value missing, stays on the slip with a ranking
    penalty and a printed negative lb_ev label. The stamp is
    read from the leg as shipped: a missing value is labelled
    missing here, never computed away on this surface. The
    reprice path stamps after the bound-price reprice, so the
    stamp prices the bound odds there."""
    if _parity is None or not isinstance(leg, dict):
        return leg
    leg["below_clean_floor"] = bool(_parity.below_clean_floor(leg))
    leg["clean_floor_penalty_pts"] = (
        _parity.clean_floor_penalty_pts(leg))
    return leg


def _below_floor_notes(category, legs, display_name=None):
    if _parity is None:
        return []
    # Bind to the shipped reader name, suffix included. A
    # base name label failed the parity audit on 25 December
    # 2026 although the count was right.
    label = _parity.lottery_label(category, legs,
                                  display_name=display_name)
    return [label] if label else []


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
        if not eid:
            exclusions.append(_exclusion(leg, "missing_event_id",
                                         replacement()))
            continue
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
        kept.append(_stamp_clean_floor(leg))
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
                    leg, slip_score_null_reason(
                        category, leg, booking_time)))
    for leg in ranked:
        eid = str(leg.get("eventId") or "")
        if not eid:
            exclusions.append(_exclusion(leg, "missing_event_id"))
            continue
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


COMBINED_CAP_CATEGORIES = frozenset({
    "goal_rush", "corners_10", "halves_10", "value_picks",
    "banker_treble", "clean_sheet", "xg_10"})
HISTORICAL_COMBINED_CAP_CATEGORIES = frozenset({
    "top_3_slip_score", "top_5_slip_score", "top_8_slip_score",
    "non_under_three"})


def apply_combined_odds_cap(category, legs, cfg=None):
    """Combined odds cap 1000 for active top_n categories from
    config global.combined_odds_cap.cap. Legs arrive ranked, so
    dropping from the end drops the lowest-ranked legs first.
    Never below 1 leg. Returns (kept, dropped_records)."""
    if category not in COMBINED_CAP_CATEGORIES:
        return list(legs or []), []
    spec = ((cfg or {}).get("global") or {}).get(
        "combined_odds_cap") or {}
    if category in (spec.get("exempt") or []):
        return list(legs or []), []
    cap = _num(spec.get("cap")) or 1000.0
    kept = list(legs or [])
    dropped = []
    while len(kept) > 1:
        combined = 1.0
        for leg in kept:
            combined *= _num((leg or {}).get("odds")) or 1.0
        if combined <= cap:
            break
        dropped.append(_exclusion(kept.pop(),
                                  "combined_odds_cap_1000"))
    return kept, dropped


def _empty_reason(qualified, exclusions):
    """No silent empty: an empty slip names its qualified pool
    and the exclusion reasons that emptied it."""
    reasons = {}
    for exc in exclusions or []:
        key = str((exc or {}).get("reason") or "unknown")
        reasons[key] = reasons.get(key, 0) + 1
    detail = ("; exclusions: " + ", ".join(
        "%s=%d" % kv for kv in sorted(reasons.items()))) \
        if reasons else "; no exclusions recorded"
    return ("0 legs shipped from %d qualified leg(s)%s; "
            "ships empty, never padded" % (qualified, detail))


def build_short_slips(verdicts, booking_time=None, cfg=None):
    """Single Pick and Singles Basket from the slip pool.

    Double Pick reuses steady_2 and is built by the config
    builder, never here, so no second Double Pick can appear.
    Retired short categories are never built. Every slip ships short
    rather than padded, renames when short, asserts its contract
    under its shipped display name, and carries metrics, the
    printed line and exclusions. The singles basket carries no
    combined legs list and no combined metrics: ten separate
    1-leg entries under "singles", never one 10-leg slip."""
    built = {}
    for name, display, n in SHORT_SLIP_SPECS:
        pool, exclusions = _eligible_pool(name, verdicts, booking_time)
        legs = pool[:n]
        kept, dropped = enforce_slip_contract(
            name, legs, pool=pool, requested=n,
            booking_time=booking_time)
        kept, cap_dropped = apply_combined_odds_cap(
            name, kept, cfg)
        dropped = dropped + cap_dropped
        disp, note = honest_display_name(name, display, kept, n)
        assert_slip_contract(name, kept, requested=n,
                             booking_time=booking_time,
                             display_name=disp, cfg=cfg)
        metrics = slip_metrics(kept)
        all_exclusions = exclusions + dropped
        built[name] = {
            "category": name, "display_name": disp,
            "requested_legs": n, "legs": kept,
            "qualified": len(pool),
            "empty_reason": (None if kept else
                             _empty_reason(len(pool),
                                           all_exclusions)),
            "metrics": metrics,
            "joint_p": metrics["joint_hit_probability"],
            "implied_p": metrics["implied_probability"],
            "ev": metrics["ev"],
            "one_in_n": metrics["one_in_n"],
            "metrics_line": metrics_line(name, kept, metrics, cfg),
            "label_class": label_class(name, kept, cfg),
            "notes": _below_floor_notes(name, kept,
                                        display_name=disp),
            "exclusions": all_exclusions,
            "shortfall": note,
            "step_up_only": False,
            "default": True,
        }
    name, display, n = SINGLES_BASKET
    pool, exclusions = _eligible_pool(name, verdicts, booking_time)
    singles = []
    for index, leg in enumerate(pool[:n], 1):
        assert_slip_contract(name, [leg], requested=1,
                             booking_time=booking_time,
                             display_name=display, cfg=cfg)
        _stamp_clean_floor(leg)
        metrics = slip_metrics([leg])
        singles.append({
            "category": name, "row_id": name,
            "subentry_id": "%s:%02d" % (name, index),
            "subentry_index": index, "state": "bookable",
            "code": None, "sportybet_link": None,
            "alias_target": None, "reason": None,
            "legs": [leg], "metrics": metrics,
            "metrics_line": metrics_line(name, [leg], metrics, cfg),
            "label_class": "clean",
            "notes": _below_floor_notes(name, [leg],
                                        display_name=display)})
    disp, note = honest_display_name(name, display, singles, n)
    built[name] = {
        "category": name, "display_name": disp,
        "requested_legs": n, "legs": [], "singles": singles,
        "subentries": singles,
        "qualified": len(pool),
        "empty_reason": (None if singles else
                         _empty_reason(len(pool), exclusions)),
        "metrics": None, "joint_p": None, "implied_p": None,
        "ev": None, "one_in_n": None,
        "metrics_line": (
            "Singles Basket: %d separate 1-leg code(s); each code "
            "prints its own joint hit probability and 1-in-N; "
            "the basket is scored as wins out of %d; trial slip, "
            "14 scored days, kill below -7 units, not approved "
            "permanent"
            % (len(singles), len(singles))),
        "label_class": "clean",
        "notes": _below_floor_notes(
            name, [s["legs"][0] for s in singles],
            display_name=disp),
        "exclusions": exclusions, "shortfall": note,
        "step_up_only": False, "default": True,
    }
    return built


def _numbered_basket_token(obj):
    """Unique normalized singles basket number across identity fields.

    Returns None when no field carries a number, -1 on disagreement.
    """
    if not isinstance(obj, dict):
        return None
    found = set()
    for field in ("category", "key", "slip_key", "slipKey", "row_id", "rowId", "name", "display_name", "displayName", "id", "slip_id", "slipId", "subentry_id", "subentryId"):
        value = obj.get(field)
        if isinstance(value, str):
            norm = re.sub(r"[^a-z0-9]+", "_", value.strip().lower())
            match = re.fullmatch(r"_?(?:featured12_?)?singles_?basket_?(\d+)_?", norm)
            if match:
                found.add(int(match.group(1)))
    if not found:
        return None
    return found.pop() if len(found) == 1 else -1


def expand_singles_basket(slips):
    """Singles Basket books as separate 1-leg codes, never one
    combined slip. Reads the combined legs list or the per-single
    entries, whichever the upstream writer shipped. Each single
    keeps category singles_basket for gate and target rules, with
    its own within-day slip id and P7 label."""
    if slips is not None and not isinstance(slips, (list, tuple)):
        raise ValueError("adopted basket slips must be a list")
    def _leg_ident(leg):
        if not isinstance(leg, dict):
            return None
        def part(*fields):
            values = []
            for field in fields:
                if field not in leg or leg.get(field) in (None, ""):
                    continue
                value = leg.get(field)
                if not isinstance(value, (str, int)) \
                        or isinstance(value, bool):
                    return None
                text = str(value).strip().lower()
                if text:
                    values.append(text)
            if not values:
                return ""
            return values[0] if all(x == values[0] for x in values) else None
        event = part("event_id", "eventId") if ("event_id" in leg or "eventId" in leg) else part("fixture", "game")
        market = part("market", "market_name", "marketName")
        outcome = part("outcome", "selection")
        specifier = part("specifier")
        if not event or not market or not outcome or specifier is None:
            return None
        return (event, market, specifier, outcome)
    out = []
    aggregate = 0
    seen_indexes = set()
    seen_legs = set()
    for slip in slips or []:
        label = "".join(ch for ch in " ".join(
            str(slip.get(f) or "") for f in
            ("category", "key", "name", "display_name", "displayName", "slip_key", "slipKey", "row_id", "rowId", "subentry_id", "subentryId")).lower()
            if ch.isalnum()) if isinstance(slip, dict) else ""
        if not isinstance(slip, dict) or "singlesbasket" not in label:
            out.append(slip)
            continue
        inherited = [field for field in
                     ("code", "booking_code", "bookingCode", "sportybet_link",
                      "sportybetLink", "loadUrl", "load_url", "shareCode",
                      "share_code", "booking_codes", "booking_link",
                      "bookingLink", "sportybet_url", "load_link", "url",
                      "link", "href", "booked_code", "codes", "links",
                      "aliasTarget", "alias_target", "aliasOf", "alias_of")
                     if slip.get(field) is not None]
        if inherited:
            raise ValueError(
                "adopted basket inherited code or link refused: %s"
                % ",".join(inherited))
        if slip.get("singles") and slip.get("subentries") \
                and slip.get("singles") != slip.get("subentries"):
            raise ValueError("adopted basket mixed singles and subentries refused")
        for field in ("singles", "subentries", "legs"):
            if slip.get(field) is not None \
                    and not isinstance(slip.get(field), list):
                raise ValueError(
                    "adopted basket %s must be a list" % field)
        singles = slip.get("singles") or slip.get("subentries") or []
        if singles and slip.get("legs"):
            single_legs = [x.get("legs", [None])[0] if isinstance(x, dict)
                           and isinstance(x.get("legs"), list) and x.get("legs")
                           else None for x in singles]
            def _ident(leg):
                if not isinstance(leg, dict):
                    return None
                def part(*fields):
                    values = []
                    for field in fields:
                        if field not in leg or leg.get(field) in (None, ""):
                            continue
                        value = leg.get(field)
                        if not isinstance(value, (str, int)) \
                                or isinstance(value, bool):
                            return None
                        text = str(value).strip().lower()
                        if text:
                            values.append(text)
                    if not values:
                        return ""
                    return values[0] if all(
                        x == values[0] for x in values) else None
                event = part("event_id", "eventId") if ("event_id" in leg or "eventId" in leg) else part("fixture", "game")
                market = part("market", "market_name", "marketName")
                outcome = part("outcome", "selection")
                specifier = part("specifier")
                if not event or not market or not outcome \
                        or specifier is None:
                    return None
                return (event, market, specifier, outcome)
            if sorted(map(_ident, slip.get("legs"))) != sorted(map(_ident, single_legs)):
                raise ValueError("adopted basket mixed legs and subentries refused")
            slip = {**slip, "legs": []}
        _parent_num = _numbered_basket_token(slip)
        if _parent_num is not None and not (1 <= _parent_num <= 10):
            raise ValueError("adopted basket parent category index refused")
        if _parent_num is not None and (singles or slip.get("legs")):
            _child = None
            if singles and isinstance(singles[0], dict):
                _child = singles[0].get("subentry_index")
                if _child is None:
                    _child = singles[0].get("subentryIndex")
                if _child is None and isinstance(singles[0].get("legs"), list) and singles[0]["legs"] and isinstance(singles[0]["legs"][0], dict):
                    _child = singles[0]["legs"][0].get("subentry_index")
                    if _child is None:
                        _child = singles[0]["legs"][0].get("subentryIndex")
            elif slip.get("legs") and isinstance(slip["legs"][0], dict):
                _child = slip["legs"][0].get("subentry_index")
                if _child is None:
                    _child = slip["legs"][0].get("subentryIndex")
            if _child is not None and _child != _parent_num:
                raise ValueError("adopted basket parent category index refused")
            _eff = slip.get("subentry_index")
            if _eff is None:
                _eff = slip.get("subentryIndex")
            _count = len(singles) if singles else len(slip.get("legs") or [])
            if _count != 1 or not (1 <= _parent_num <= 10) \
                    or (_eff is not None and _eff != _parent_num):
                raise ValueError("adopted basket parent category index refused")
            # Honour parent number as the sole subentry index.
            if singles and isinstance(singles[0], dict) \
                    and singles[0].get("subentry_index") is None \
                    and singles[0].get("subentryIndex") is None:
                singles = [{**singles[0], "subentry_index": _parent_num}]
            elif slip.get("legs") and isinstance(slip["legs"][0], dict) \
                    and slip["legs"][0].get("subentry_index") is None \
                    and slip["legs"][0].get("subentryIndex") is None:
                slip = {**slip, "legs": [{**slip["legs"][0],
                                          "subentry_index": _parent_num}]}
        parent_status = slip.get("status")
        parent_state = slip.get("state")
        def _bad_status(value):
            return value is not None and (
                not isinstance(value, str)
                or value.strip().lower() not in
                ("booked", "short", "short_shipped"))
        def _bad_state(value):
            return value is not None and (
                not isinstance(value, str)
                or value.strip().lower() != "bookable")
        if (_bad_status(parent_status) or _bad_state(parent_state)) \
                and (singles or slip.get("legs")):
            raise ValueError("adopted basket empty status with legs refused")
        for _pos, single in enumerate(singles, 1):
            if not isinstance(single, dict) \
                    or not isinstance(single.get("legs"), list) \
                    or len(single["legs"]) != 1 \
                    or not isinstance(single["legs"][0], dict):
                raise ValueError("adopted basket subentry must carry exactly one leg")
            if single.get("state") not in (None, "bookable"):
                raise ValueError("adopted basket excepted subentry with leg refused")
            _sst = single.get("status")
            if _sst is not None and (not isinstance(_sst, str)
                    or _sst.strip().lower() not in
                    ("booked", "short", "short_shipped")):
                raise ValueError("adopted basket subentry status refused")
            for _a, _b in (("subentry_id", "subentryId"),
                           ("subentry_index", "subentryIndex")):
                if single.get(_a) is not None and single.get(_b) is not None \
                        and single.get(_a) != single.get(_b):
                    raise ValueError("adopted basket dual identity refused")
            _cm_num = _numbered_basket_token(single)
            _cm = _cm_num is not None
            _sidx = single.get("subentry_index")
            if _sidx is None:
                _sidx = single.get("subentryIndex")
            if _sidx is None and isinstance(single.get("legs"), list) and single["legs"] and isinstance(single["legs"][0], dict):
                _sidx = single["legs"][0].get("subentry_index")
                if _sidx is None:
                    _sidx = single["legs"][0].get("subentryIndex")
            if _sidx is None:
                _sidx = _pos
            if _cm and _cm_num != _sidx:
                raise ValueError("adopted basket category index refused")
            if any(single.get(field) is not None for field in
                   ("code", "booking_code", "bookingCode", "sportybet_link",
                    "sportybetLink", "loadUrl", "load_url", "shareCode",
                    "share_code", "aliasTarget", "alias_target",
                    "aliasOf", "alias_of")):
                raise ValueError("adopted basket subentry inherited code refused")
        legs = slip.get("legs") or [
            {**s["legs"][0],
             "subentry_index": s.get("subentry_index")
             if s.get("subentry_index") is not None
             else s.get("subentryIndex")
             if s.get("subentryIndex") is not None
             else s["legs"][0].get("subentry_index")
             if s["legs"][0].get("subentry_index") is not None
             else s["legs"][0].get("subentryIndex")}
            for s in singles if s.get("legs")]
        if any(not isinstance(leg, dict) for leg in legs):
            raise ValueError("adopted basket leg must be an object")
        def _nested_code(value):
            if isinstance(value, dict):
                return any(re.sub(r"[^a-z0-9]", "", str(k).lower()) in
                           ("code", "codes", "bookingcode", "bookingcodes",
                            "sharecode", "loadurl", "loadlink",
                            "sportybetlink", "sportybeturl", "bookinglink",
                            "aliasof", "aliastarget", "link", "links",
                            "url", "href", "status")
                           or _nested_code(v) for k, v in value.items())
            if isinstance(value, list):
                return any(_nested_code(v) for v in value)
            return False
        if any(leg.get(field) is not None for leg in legs for field in
               ("code", "booking_code", "bookingCode", "sportybet_link",
                "sportybetLink", "loadUrl", "load_url", "shareCode",
                "share_code", "booking_codes", "booking_link",
                "bookingLink", "sportybet_url", "load_link", "url",
                "link", "href", "booked_code", "codes", "links", "status",
                "alias_target", "alias_of", "aliasTarget", "aliasOf")) \
                or any(_nested_code(leg) for leg in legs):
            raise ValueError("adopted basket leg inherited code refused")
        aggregate += len(legs)
        if aggregate > 10:
            raise ValueError(
                "adopted basket aggregate cap 10 exceeded: %d subentries"
                % aggregate)
        if len(legs) > 10:
            raise ValueError(
                "adopted basket cap 10 exceeded: %d subentries"
                % len(legs))
        def _allowlisted():
            # Producer expansion rebuilds by allowlist. Malformed or
            # inherited code, link, alias and status fields cannot ride.
            kept = {}
            if isinstance(slip.get("requested_legs"), int) \
                    and not isinstance(slip.get("requested_legs"), bool) \
                    and 0 <= slip["requested_legs"] <= 10:
                kept["requested_legs"] = slip["requested_legs"]
            if isinstance(slip.get("qualified"), int) \
                    and not isinstance(slip.get("qualified"), bool) \
                    and 0 <= slip["qualified"] <= 10000:
                kept["qualified"] = slip["qualified"]
            for field in ("empty_reason", "shortfall"):
                value = slip.get(field)
                if isinstance(value, str) and "http" not in value.lower() \
                        and not any(len(w) == 6 and w.isalnum()
                                    and w.upper() == w
                                    for w in value.replace("/", " ").split()):
                    kept[field] = value[:500]
            kept["label_class"] = "clean"
            kept["step_up_only"] = False
            kept["default"] = True
            return kept
        if not legs:
            empty = _allowlisted()
            empty.update({"category": "singles_basket",
                          "key": "singles_basket",
                          "name": "Singles Basket",
                          "display_name": "Singles Basket",
                          "row_id": "singles_basket", "state": "lawful_empty",
                          "code": None, "sportybet_link": None,
                          "alias_target": None})
            empty["legs"] = []
            empty["slip_id"] = stable_slip_id("singles_basket")
            empty["p_category"] = "P7"
            out.append(empty)
            continue
        for pos, leg in enumerate(legs, 1):
            if leg.get("subentry_index") is not None and leg.get("subentryIndex") is not None and leg.get("subentry_index") != leg.get("subentryIndex"):
                raise ValueError("adopted basket dual identity refused")
            if leg.get("subentry_id") is not None and leg.get("subentryId") is not None and leg.get("subentry_id") != leg.get("subentryId"):
                raise ValueError("adopted basket dual identity refused")
            _lcm_num = _numbered_basket_token(leg)
            _lcm = _lcm_num is not None
            i = leg.get("subentry_index") if leg.get("subentry_index") is not None else leg.get("subentryIndex")
            if _lcm and _lcm_num != (i if i is not None else pos):
                raise ValueError("adopted basket category index refused")
            if i is None:
                i = pos
            if isinstance(i, bool) or not isinstance(i, int) or i < 1 or i > 10:
                raise ValueError("adopted basket subentry index invalid: %r" % (i,))
            if i in seen_indexes:
                raise ValueError("adopted basket duplicate subentry index: %d" % i)
            seen_indexes.add(i)
            leg_key = _leg_ident(leg)
            if leg_key is None:
                raise ValueError("adopted basket leg identity incomplete")
            if leg_key in seen_legs:
                raise ValueError("adopted basket duplicate leg identity")
            seen_legs.add(leg_key)
            one = _allowlisted()
            one["category"] = "singles_basket"
            one["key"] = "singles_basket"
            one["name"] = ("Singles Basket (separate codes) "
                           "%02d" % i)
            one["display_name"] = one["name"]
            _stamp_clean_floor(leg)
            one["legs"] = [leg]
            # The basket label counts every single. Each shipped
            # 1-leg code carries its own label for its own leg.
            one["notes"] = _below_floor_notes(
                "singles_basket", [leg],
                display_name=one["name"])
            one["row_id"] = "singles_basket"
            one["subentry_id"] = "singles_basket:%02d" % i
            one["subentry_index"] = i
            one["state"] = "bookable"
            one["code"] = None
            one["sportybet_link"] = None
            one["alias_target"] = None
            one["reason"] = None
            one["singles_index"] = i
            one["slip_id"] = stable_slip_id("singles_basket", i)
            one["p_category"] = "P7"
            one["is_default"] = True
            out.append(one)
    return out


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
# One source only (19 Dec 2026 wiring): version, weights, tier and
# story values, floors and spans all read from the Slice D gate
# config slip_score section. No fallback constants live here; a
# missing or mistyped config raises, so a config change must move
# ranking or fail loud, never drift silently.
def _slip_score_config(gate_cfg=None):
    """Slip Score settings from the Slice D gate config only."""
    if gate_cfg is None:
        if _release_gates is None:
            raise SlipContractError(
                "release_gates_missing: Slip Score config unreadable")
        gate_cfg = _release_gates.load_config()
    ss = (gate_cfg or {}).get("slip_score") or {}
    weights = ss.get("weights") or {}
    need = {"probability", "headline_ev", "data_tier",
            "odds_freshness", "story_alignment"}
    if set(weights) != need or not all(
            isinstance(weights[k], (int, float))
            and not isinstance(weights[k], bool) for k in need):
        raise SlipContractError(
            "gate config slip_score.weights missing or mistyped")
    if abs(sum(weights.values()) - 100) > 1e-9:
        raise SlipContractError(
            "gate config slip_score.weights must sum to 100")
    for key in ("version", "probability_floor", "probability_span",
                "headline_ev_floor", "headline_ev_span",
                "odds_freshness_span_hours", "data_tier_values",
                "story_values", "provisional"):
        if key not in ss:
            raise SlipContractError(
                "gate config slip_score.%s missing" % key)
    for key in ("probability_span", "headline_ev_span",
                "odds_freshness_span_hours"):
        if not isinstance(ss[key], (int, float)) \
                or isinstance(ss[key], bool) or ss[key] <= 0:
            raise SlipContractError(
                "gate config slip_score.%s must be positive" % key)
    for key in ("data_tier_values", "story_values"):
        if not isinstance(ss[key], dict) or not ss[key] or not all(
                isinstance(v, (int, float))
                and not isinstance(v, bool)
                for v in ss[key].values()):
            raise SlipContractError(
                "gate config slip_score.%s missing or mistyped" % key)
    return ss


def _clamp01(x):
    return min(1.0, max(0.0, x))


# Board coverage tiers (full/partial/thin, Q15) and Slip Score
# tiers (full/standard/sparse, gate config) name the same three
# levels. Without this map every partial/thin leg scored null
# and the Slip Score slips shipped empty (20 Dec 2026).
_TIER_ALIASES = {"partial": "standard", "thin": "sparse"}


def _tier_from_data_100(value, tier_values):
    """data_100 to Slip Score tier: 70+ full, 40+ standard,
    below 40 sparse (the thin_data boundary)."""
    score = _num(value)
    if score is None:
        return None, None
    name = "full" if score >= 70 else \
        "standard" if score >= 40 else "sparse"
    if name in tier_values:
        return tier_values[name], name.title()
    return None, None


def _data_tier_value(leg, tier_values):
    """Board tier names and Slip Score tier names are one truth.

    full stays full, partial means standard, thin means sparse.
    Nested one_engine.coverage.tier is read, then tier is derived
    from the recorded data score at the existing 70 and 40 cuts.
    """
    aliases = {"full": "full", "partial": "standard",
               "standard": "standard", "thin": "sparse",
               "sparse": "sparse"}
    candidates = []
    leg = leg or {}
    raws = [leg.get(key) for key in
            ("data_tier", "coverage_tier", "tier")]
    cov = leg.get("coverage")
    if isinstance(cov, dict):
        raws.append(cov.get("tier"))
    one = leg.get("one_engine")
    if isinstance(one, dict):
        ocov = one.get("coverage")
        if isinstance(ocov, dict):
            raws.append(ocov.get("tier"))
        raws.append(one.get("coverage_tier"))
        raws.append(one.get("tier"))
    for raw in raws:
        if isinstance(raw, str) and raw.strip():
            name = _TIER_ALIASES.get(raw.strip().lower(),
                                     raw.strip().lower())
            if name in tier_values:
                return tier_values[name], name.title()
        elif _num(raw) is not None:
            # Some stamps carry the numeric data_100 in data_tier.
            value, name = _tier_from_data_100(raw, tier_values)
            if value is not None:
                return value, name
    # data_score alone is a different score and never derives
    # a tier; the published 0-100 quality score does.
    for key in ("data_100", "story_data_100",
                "data_score_published"):
        value, name = _tier_from_data_100(leg.get(key), tier_values)
        if value is not None:
            return value, name
    if isinstance(leg.get("score_breakdown"), dict):
        value, name = _tier_from_data_100(
            leg["score_breakdown"].get("data"), tier_values)
        if value is not None:
            return value, name
    for block_key in ("selection", "score"):
        block = leg.get(block_key)
        if isinstance(block, dict):
            inner = block.get("score") if block_key == "selection" \
                else block
            if isinstance(inner, dict):
                value, name = _tier_from_data_100(
                    inner.get("data_100"), tier_values)
                if value is not None:
                    return value, name
    return None, None

def _odds_age_hours(leg, ranking_time=None):
    age = _num((leg or {}).get("odds_age_hours"))
    if age is not None:
        return age
    stamp = None
    for key in ("odds_timestamp", "odds_fetched_at", "odds_at",
                "priced_at", "odds_retrieved_at"):
        stamp = _parse_time((leg or {}).get(key))
        if stamp is not None:
            break
    if stamp is None or ranking_time is None:
        return None
    return (ranking_time - stamp).total_seconds() / 3600.0


def _story_value(leg, story_values):
    leg = leg or {}
    if leg.get("pivoted") or leg.get("story_pivot") or \
            leg.get("approved_pivot"):
        value = story_values.get("approved_pivot")
        return (value, "pivot") if value is not None else (None, None)
    aligned = story_values.get("aligned")
    if aligned is None:
        return None, None
    if leg.get("story_aligned") is True or \
            leg.get("story_exact_match") is True or \
            leg.get("story_aligned_fallthrough") is True or \
            leg.get("story_fallthrough") is True:
        return aligned, "aligned"
    pick = leg.get("story_pick") or {}
    if pick.get("market") and leg.get("story_disagrees") is False and \
            str(leg.get("market") or "").strip().lower() == \
            str(pick.get("market") or "").strip().lower() and \
            str(leg.get("outcome") or "").strip().lower() == \
            str(pick.get("outcome") or "").strip().lower():
        return aligned, "aligned"
    return None, None


def slip_score_null_reason(category, leg, booking_time=None,
                           gate_cfg=None):
    """Why a leg has no Slip Score, named, never a bare null.

    Contract failures keep their contract reason; otherwise the
    first missing score input is named so an empty Slip Score
    slip explains itself instead of shipping silent."""
    reason = leg_contract_reason(category, leg, booking_time)
    if reason:
        return reason
    try:
        ss = _slip_score_config(gate_cfg)
    except SlipContractError as exc:
        return "slip_score_config:%s" % exc
    if leg_probability(leg) is None:
        return "slip_score_null:missing_probability"
    odds = _num((leg or {}).get("odds"))
    if odds is None or odds <= 1.0:
        return "slip_score_null:missing_odds"
    tier_value, _name = _data_tier_value(leg, ss["data_tier_values"])
    if tier_value is None:
        return "slip_score_null:missing_data_tier"
    age = _odds_age_hours(leg, booking_time)
    if age is None or age < 0:
        return "slip_score_null:missing_odds_age"
    story_value, _sname = _story_value(leg, ss["story_values"])
    if story_value is None:
        return "slip_score_null:missing_story_alignment"
    return "slip_score_null:unexplained"


def compute_slip_score(leg, category="single_pick",
                       booking_time=None, ranking_time=None,
                       gate_cfg=None):
    """Slip Score, ranking only inside eligibility.

    Weights, floors and spans come from the gate config
    slip_score section (see _slip_score_config); a config error
    raises SlipContractError and never returns None, because
    None reads as an ineligible leg and would empty a slip
    quietly. Returns None (null, never zero) for an ineligible
    leg or a missing input, so a failed leg can never sit at
    the bottom of a ranked list waiting to fill a slip.
    Nothing is filled in with a default."""
    ss = _slip_score_config(gate_cfg)
    if leg_contract_reason(category, leg, booking_time):
        return None
    p = leg_probability(leg)
    odds = _num((leg or {}).get("odds"))
    tier_value, tier_name = _data_tier_value(
        leg, ss["data_tier_values"])
    age = _odds_age_hours(leg, ranking_time or booking_time)
    story_value, story_name = _story_value(leg, ss["story_values"])
    if p is None or odds is None or odds <= 1.0 or \
            tier_value is None or age is None or age < 0 or \
            story_value is None:
        return None
    ev = p * odds - 1.0
    w = ss["weights"]
    parts = {
        "P": w["probability"] * _clamp01(
            (p - ss["probability_floor"]) / ss["probability_span"]),
        "E": w["headline_ev"] * _clamp01(
            (ev - ss["headline_ev_floor"]) / ss["headline_ev_span"]),
        "D": w["data_tier"] * tier_value,
        "F": w["odds_freshness"] * _clamp01(
            1 - age / ss["odds_freshness_span_hours"]),
        "S": w["story_alignment"] * story_value,
    }
    return {"version": ss["version"],
            "weights_provisional_pending_approval":
                bool(ss["provisional"]),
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


def rank_by_slip_score(legs, category="single_pick",
                       booking_time=None, ranking_time=None,
                       gate_cfg=None):
    """Eligible scored legs, best first. Null scores never rank.
    Stamps slip_score, parts and version on each kept leg. One
    config load judges every leg in the ranking run."""
    if gate_cfg is None:
        gate_cfg = {"slip_score": _slip_score_config()}
    scored = []
    for leg in legs or []:
        result = compute_slip_score(
            leg, category, booking_time, ranking_time,
            gate_cfg=gate_cfg)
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

    bound_odds maps eventId (string or integer keys alike) to the
    live bound price. Kept legs carry analysed_odds, bound_odds
    and lb_ev repriced at the bound price. Dropped legs publish
    analysed versus bound odds, drift and the reason: missing
    price, Under direction, kickoff buffer, Slice D release gate,
    duplicate fixture, missing fixture id, over the 50 leg cap,
    or the bound admission fences (Lottery sanity fence,
    coherence). Drift magnitude never drops. A leg repriced below the
    former clean floor ships stamped and labelled negative
    lb_ev. Metrics recompute from bound odds."""
    kept, dropped = [], []
    bound_map_in = _bound_map(bound_odds)
    bound_map = {}
    seen = set()
    for leg in legs or []:
        eid = (leg or {}).get("eventId")
        analysed = _num((leg or {}).get("odds"))
        if analysed is None:
            analysed = _num((leg or {}).get("analysed_odds"))
        bound = _num(bound_map_in.get(str(eid))) \
            if bound_map_in is not None else _num(bound_odds)
        if bound is None:
            bound = _num((leg or {}).get("bound_odds"))
        drift = (abs(bound - analysed) / analysed
                 if analysed and bound else None)
        record = {"eventId": eid,
                  "match": "%s v %s" % ((leg or {}).get("home"),
                                        (leg or {}).get("away")),
                  "market": (leg or {}).get("market")
                  or (leg or {}).get("bound_market"),
                  "outcome": (leg or {}).get("outcome")
                  or (leg or {}).get("bound_outcome"),
                  "analysed_odds": analysed, "bound_odds": bound,
                  "drift_pct": (round(drift * 100.0, 2)
                                if drift is not None else None)}
        exempt = _parity is not None and \
            _parity.overnight_record_exempt(category, leg)
        reason = None
        if not str(eid or ""):
            reason = "missing_event_id"
        elif str(eid) in seen:
            reason = "duplicate_fixture"
        elif len(kept) >= MAX_LEGS:
            reason = "over_50_legs"
        elif bound is None or bound <= 1.0:
            reason = "bound_odds_missing"
        elif not exempt and is_under_direction(leg):
            reason = "under_direction"
        elif booking_time is not None and not exempt and \
                not _kickoff_ok(leg, booking_time):
            reason = "kickoff_within_30_min"
        elif not exempt and release_gate_reason(category, leg):
            reason = release_gate_reason(category, leg)
        elif _parity is None:
            reason = "gate_unavailable"
        else:
            reason = _parity.bound_admission_reason(
                category, leg, bound)
        seen.add(str(eid or ""))
        if reason:
            dropped.append(dict(record, reason=reason))
            continue
        probe = copy.deepcopy(leg)
        probe["analysed_odds"] = analysed
        probe["bound_odds"] = bound
        probe["drift_flag"] = _parity.drift_flag(leg, bound)
        _parity.ensure_lb_fields(probe, odds=bound)
        kept.append(_stamp_clean_floor(probe))
        bound_map[str(eid)] = bound
    metrics = slip_metrics(kept, bound_odds=bound_map)
    return {"category": category, "legs": kept, "dropped": dropped,
            "metrics": metrics,
            "joint_p": metrics["joint_hit_probability"],
            "implied_p": metrics["implied_probability"],
            "ev": metrics["ev"],
            "one_in_n": metrics["one_in_n"],
            "metrics_line": metrics_line(category, kept, metrics),
            "label_class": label_class(category, kept),
            "notes": _below_floor_notes(category, kept),
            "bound_odds": bound_map}


def _manifest_slip(entry, date=None):
    legs = entry.get("legs") or []
    bound = _bound_map(entry.get("bound_odds")) or {}
    category = entry.get("category")
    idx = _singles_index_of(entry.get("slip_id"), entry) \
        if category == "singles_basket" else None
    slip_id = stable_slip_id(category, idx)
    metrics = entry.get("metrics") or slip_metrics(
        legs, bound_odds=bound or None)
    return {
        "slip_id": slip_id,
        "slip_key": "%s:%s" % (date, slip_id) if date else slip_id,
        "p_category": entry.get("p_category")
        or p_category_for(category),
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
            "match": leg.get("match") or "%s v %s" % (
                leg.get("home"), leg.get("away")),
            "market": leg.get("market")
            or leg.get("bound_market"),
            "outcome": leg.get("outcome")
            or leg.get("bound_outcome"),
            "specifier": leg.get("specifier")
            or leg.get("bound_specifier"),
            "analysed_odds": _num(leg.get("analysed_odds"))
            if leg.get("analysed_odds") is not None
            else _num(leg.get("odds")),
            "bound_odds": _num(bound.get(str(leg.get("eventId"))))
            if bound.get(str(leg.get("eventId"))) is not None
            else _num(leg.get("bound_odds")),
            "confidence": _num(leg.get("confidence")),
            "lb_ev_bound": _num(leg.get("lb_ev")),
            "drift_flag": leg.get("drift_flag"),
        } for leg in legs],
        "dropped": list(entry.get("dropped") or []),
    }


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, default=str)


def booking_manifest(date=None, booker=None, slips=None,
                     generated_at=None, drops=None):
    """Booking manifest (Q17): SHA-256 hash record, no secrets.

    The hash catches a copy edited or corrupted without updating
    the hash. It does not prove who made the record, and a
    deliberate edit can recompute it. Not tamper proof."""
    built = [_manifest_slip(s, date) for s in slips or []]
    seen_ids, basket_codes = set(), set()
    for slip in built:
        if slip["slip_id"] in seen_ids:
            raise SlipContractError(
                "duplicate slip_id %r in booking manifest; one "
                "product, one entry (Steady 2 and Double Pick are "
                "the same steady_2)" % slip["slip_id"])
        seen_ids.add(slip["slip_id"])
        if slip["category"] == "singles_basket":
            if len(slip["legs"]) > 1:
                raise SlipContractError(
                    "combined Singles Basket entry with %d legs "
                    "refused; the basket books as separate 1-leg "
                    "codes, never one combined code"
                    % len(slip["legs"]))
            code = slip.get("code")
            if code and code in basket_codes:
                raise SlipContractError(
                    "Singles Basket code %r repeats; each single "
                    "needs its own distinct code" % code)
            if code:
                basket_codes.add(code)
    manifest = {
        "manifest_version": 2,
        "date": date, "booker": booker,
        "generated_at": generated_at,
        "slips": built,
        "drops": list(drops or []),
        "clean_lb_floor": CLEAN_LB_FLOOR,
        "bind_drift_max": BIND_DRIFT_MAX,
        "coherence_max_pts": COHERENCE_MAX_PTS,
        "hash_algorithm": "sha256",
        "hash_claim": ("catches edits that left the old hash in "
                       "place; not tamper proof, no secret key"),
    }
    manifest["manifest_hash"] = hashlib.sha256(
        _canonical(manifest).encode("utf-8")).hexdigest()
    return manifest


def verify_manifest(manifest):
    """True when the manifest hash matches the manifest body.

    That proves internal consistency only: an edit that left the
    old hash in place fails, a deliberate edit can recompute."""
    if not isinstance(manifest, dict):
        return False
    manifest_hash = manifest.get("manifest_hash")
    if not manifest_hash:
        return False
    body = {k: v for k, v in manifest.items()
            if k != "manifest_hash"}
    expect = hashlib.sha256(
        _canonical(body).encode("utf-8")).hexdigest()
    return hmac.compare_digest(str(manifest_hash), expect)


def manifest_entries_from_log(log, display_to_category=None):
    """One manifest entry shape from either booker log.

    Category resolves from the entry, the display map, or a
    singles_basket_NN log key. A combined Singles Basket entry
    is refused, never split: splitting one combined code into
    per-leg entries would invent separate codes that were never
    booked. p_category is always set
    (None outside P1 to P7) and slip_id is the stable within-day
    id, so the same slip mints the same entry on both paths."""
    display_to_category = display_to_category or {}
    entries = []
    for name, entry in ((log or {}).get("slips") or {}).items():
        if not isinstance(entry, dict):
            continue
        category = entry.get("category") \
            or display_to_category.get(name)
        idx = _singles_index_of(name, entry)
        if category is None and str(name).startswith(
                "singles_basket"):
            category = "singles_basket"
        if category is None:
            category = name
        legs = []
        for leg in entry.get("booked_legs") or []:
            row = dict(leg)
            row.setdefault("market", leg.get("bound_market"))
            row.setdefault("outcome", leg.get("bound_outcome"))
            row.setdefault("specifier",
                           leg.get("bound_specifier"))
            row.setdefault("odds", leg.get("analysed_odds"))
            legs.append(row)
        base = {
            "category": category,
            "display_name": entry.get("display_name") or name,
            "code": entry.get("code"),
            "dropped": entry.get("dropped_legs")
            or entry.get("unmatched") or []}
        if category == "singles_basket" and len(legs) > 1:
            raise SlipContractError(
                "combined Singles Basket log entry %r with %d "
                "booked legs refused; the manifest never splits "
                "one combined code into separate codes"
                % (name, len(legs)))
        if category == "singles_basket" and idx:
            base["display_name"] = (
                "Singles Basket (separate codes) %02d" % idx)
        entries.append(dict(
            base, legs=legs, singles_index=idx,
            slip_id=stable_slip_id(category, idx),
            p_category=p_category_for(category),
            bound_odds={str(l.get("eventId")): l.get("bound_odds")
                        for l in legs if l.get("bound_odds")}))
    return entries


def booking_manifest_for_log(log, date=None, booker=None,
                             display_to_category=None):
    """Hashed per-slip booking manifest from a booker log.

    Shared by both bookers. Verifies its own hash before return;
    a mismatch raises instead of publishing a broken record."""
    manifest = booking_manifest(
        date=date, booker=booker,
        slips=manifest_entries_from_log(log, display_to_category))
    if not verify_manifest(manifest):
        raise SlipContractError(
            "booking manifest hash does not verify; refusing to "
            "publish it")
    return manifest
