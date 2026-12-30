#!/usr/bin/env python3
"""Versioned gate config, release gates and calibration metrics.

One place for the gate thresholds (gate_config.json beside this
file), exact leg reconciliation across card, verifier audit and
slip, audit disposition, implausible-claim quarantine, the
release gate that produces a WITHHELD page naming failing
checks, and the calibration metrics artifact the board can read.
Standing values below are approved. Peter approved
FINAL-GOAT-V2-PLAN D1A to D34A with D13B on 19 Dec 2026 at
21:13 WAT: D6 outlier bounds, D7 surface tolerances, D8
checker as release gate on those values, and D9 Slip Score
weights are confirmed and no longer provisional. D1 keeps
the Slip Score provisional label, explained, everywhere it
is shown until the trial record supports a stronger claim.
Values still listed under provisional in the config are
coordinator defaults no D decision confirms.

Rules carried here:
- Bookable only when kickoff is more than 30 minutes after
  booking. Slip legs with odds over 4 hours old need a reprice.
- Clean slips admit lower-bound EV to minus 21.8 percent.
  Below that, Lottery only and labelled.
- Bind drift over 25 percent and coherence gap over 25 points
  block a slip leg. Maximum 50 legs. Never Under or GG-No.
- Exact leg identity is market name plus specifier plus
  outcome. Card, verifier and slip must match on identity,
  odds and probability, or the card is withheld.
- Stale audit hard-blocks everywhere, Lottery included.
  NOT_SUPPORTED hard-blocks an unsigned row everywhere and
  ranks the exact signed Arbiter final behind cleaner legs
  with the label printed, never erasing it downstream (lane
  213 and lane 229, 25 December 2026). Synthetic legs from
  a signed fixture keep their parity fence pending Peter's
  ruling, named in leg_parity. UNVERIFIABLE on its own is a
  printed label and a
  ranking penalty on every slip, three odds and Enhanced
  included, never a fence (Peter standing rule; lane 197,
  25 Dec 2026, after the label alone emptied both three odds
  slips). When a hard reason rides with it, the hard reason
  still blocks and is named.
- Implausible edge, EV or probability claims quarantine to
  diagnostics. No odds ceiling: a consistent long price is
  fine. Publishing a quarantined pick needs a fresh audit and
  a manual review flag.
- Every graded pick persists raw and interim probability.
  Metrics publish rolling Brier, log-loss, reliability by band
  and market, and CLV, with sample sizes. Interim confidence
  is not fitted calibration until the dated evaluation exists.
"""
import hashlib
import json
import math
import os
from datetime import datetime, timedelta, timezone

import funnel_census  # conversion-health alarm, 24 Dec 2026
import aimode_consumption_census  # backfill consumption proof, 24 Dec 2026

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(_HERE, "gate_config.json")
LOTTERY_CATEGORIES = frozenset({"lottery_ticket", "lottery"})


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def _prob(x):
    """Probability as a fraction. Values over 1 read as percent."""
    n = _num(x)
    if n is None:
        return None
    return n / 100.0 if n > 1.0 else n


_NUM = (int, float)
_THRESHOLD_TYPES = {
    "audit_ineligible_verdicts": list, "audit_stale_ineligible": bool,
    "bind_drift_max_fraction": _NUM, "bookable_buffer_minutes": _NUM,
    "category_max_legs": dict, "clean_lb_ev_floor": _NUM,
    "coherence_max_points": _NUM,
    "combined_odds_cap_p3_p6": _NUM,
    "lottery_below_clean_floor": bool,
    "lottery_confidence_min_points": _NUM,
    "lottery_lb_ev_floor": _NUM, "lottery_odds_max": _NUM,
    "lottery_odds_min": _NUM, "max_legs_per_slip": _NUM,
    "never_gg_no": bool, "never_under": bool,
    "odds_age_slip_reprice_hours": _NUM,
    "probability_consistency_tolerance_points": _NUM,
    "quarantine_max_headline_ev_fraction": _NUM,
    "quarantine_max_raw_edge_points": _NUM,
    "quarantine_rederivation_tolerance_points": _NUM,
    "surface_ev_tolerance_points": _NUM,
    "surface_joint_probability_tolerance_points": _NUM,
    "surface_joint_relative_tolerance": _NUM,
    "surface_odds_decimal_places": _NUM,
    "surface_probability_tolerance_points": _NUM,
    "swap_pmm_gain_fraction": _NUM,
    "swap_probability_gain_points": _NUM,
    "swap_score_gain_points": _NUM}
_SLIP_SCORE_TYPES = {
    "data_tier_values": dict, "headline_ev_floor": _NUM,
    "headline_ev_span": _NUM, "odds_freshness_span_hours": _NUM,
    "probability_floor": _NUM, "probability_span": _NUM,
    "provisional": bool, "story_values": dict, "tie_breaks": list,
    "version": str, "weights": dict}
_CHECKER_TYPES = {
    "audit_fresh_hours": _NUM, "approved_reason_codes": list,
    "legacy_strings": list, "doctrine_sentence": str,
    "slip_criteria": dict, "one_in_n_rel_tol": _NUM,
    "allow_stale_date_copy": bool}


def _check_section(cfg, name, types):
    section = cfg.get(name)
    if not isinstance(section, dict):
        raise ValueError("gate config key %s missing or not an "
                         "object" % name)
    for key, kind in types.items():
        value = section.get(key)
        if key not in section or value is None or \
                isinstance(value, bool) and kind is not bool or \
                not isinstance(value, kind):
            raise ValueError(
                "gate config key %s.%s missing or mistyped"
                % (name, key))


def validate_config(cfg):
    """Strict schema. A missing or mistyped key raises naming
    the key. No default is ever substituted for a config key."""
    if not isinstance(cfg, dict):
        raise ValueError("gate config missing or not an object")
    if not isinstance(cfg.get("version"), str) or not cfg["version"]:
        raise ValueError("gate config key version missing or mistyped")
    if not isinstance(cfg.get("changelog"), list) or \
            not cfg["changelog"]:
        raise ValueError("gate config key changelog missing or mistyped")
    if not isinstance(cfg.get("provisional"), list) or not all(
            isinstance(x, str) for x in cfg["provisional"]):
        raise ValueError(
            "gate config key provisional missing or mistyped")
    _check_section(cfg, "thresholds", _THRESHOLD_TYPES)
    _check_section(cfg, "slip_score", _SLIP_SCORE_TYPES)
    _check_section(cfg, "checker", _CHECKER_TYPES)
    t = cfg["thresholds"]
    if not all(isinstance(x, str)
               for x in t["audit_ineligible_verdicts"]):
        raise ValueError("gate config key "
                         "thresholds.audit_ineligible_verdicts "
                         "missing or mistyped")
    if not all(isinstance(v, _NUM) and not isinstance(v, bool)
               for v in t["category_max_legs"].values()):
        raise ValueError("gate config key "
                         "thresholds.category_max_legs "
                         "missing or mistyped")
    c = cfg["checker"]
    for key in ("approved_reason_codes", "legacy_strings"):
        if not all(isinstance(x, str) for x in c[key]):
            raise ValueError("gate config key checker.%s "
                             "missing or mistyped" % key)
    if not all(isinstance(v, dict)
               for v in c["slip_criteria"].values()):
        raise ValueError("gate config key checker.slip_criteria "
                         "missing or mistyped")
    known = set(_THRESHOLD_TYPES) | {"slip_score"} | {
        "checker." + k for k in _CHECKER_TYPES}
    unknown = [x for x in cfg["provisional"] if x not in known]
    if unknown:
        raise ValueError("gate config provisional names unknown "
                         "keys: %s" % ", ".join(sorted(unknown)))
    return cfg


def load_config(path=None):
    with open(path or DEFAULT_CONFIG) as fh:
        cfg = json.load(fh)
    return validate_config(cfg)


def config_hash(cfg=None):
    cfg = validate_config(cfg) if cfg is not None else load_config()
    canon = json.dumps({"version": cfg["version"],
                        "thresholds": cfg["thresholds"],
                        "provisional": cfg["provisional"],
                        "slip_score": cfg["slip_score"],
                        "checker": cfg["checker"]},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


def load_config_strict(path):
    """Replay path: an explicit config file is mandatory.
    Missing config is a hard stop, never a silent fallback
    to the default config."""
    if not path or not os.path.exists(path):
        raise FileNotFoundError(
            "gate config missing, replay cannot run: %r" % (path,))
    return load_config(path)


def _cfg(cfg):
    return validate_config(cfg) if cfg is not None else load_config()


def bind_drift_flag(leg, cfg=None):
    """Flag record when bind drift reaches the flagging threshold.
    Flag only: drift never violates or drops (Peter, 24 Dec 2026)."""
    t = _cfg(cfg)["thresholds"]
    bound, odds = _num(leg.get("bound_odds")), _num(leg.get("odds"))
    if bound is None or not odds:
        return None
    drift = abs(bound - odds) / odds
    if drift < t["bind_drift_max_fraction"] - 1e-12:
        return None
    return {"drift_fraction": round(drift, 6),
            "analysed_odds": odds, "bound_odds": bound,
            "favourable": bound > odds,
            "at_boundary": abs(
                drift - t["bind_drift_max_fraction"]) <= 1e-12}


def audit_fields(v, now=None, cfg=None):
    """Structured audit status and age for cards and legs."""
    disp = audit_disposition(v, cfg)
    labels = _audit_labels(v)
    stamp = None
    for block in ("goal_verifier", "engine_selfcheck"):
        audits = (v or {}).get(block) or {}
        for name in ("evidence_audit", "swap_target_audit"):
            audit = audits.get(name) or {}
            stamp = stamp or audit.get("audited_at") or \
                audit.get("timestamp") or audit.get("created_at")
    age = None
    audited, current = _parse_time(stamp), _parse_time(now)
    if audited is not None and current is not None:
        age = round((current - audited).total_seconds() / 3600.0, 3)
    return {"audit_status": labels[0] if labels else None,
            "audit_disposition": disp["status"],
            "audit_reasons": disp["reasons"],
            "audit_age_hours": age}


def board_config_line(cfg=None):
    cfg = _cfg(cfg)
    line = "Gate config v%s sha256:%s" % (cfg["version"],
                                          config_hash(cfg)[:12])
    if cfg["provisional"]:
        line += " provisional values not Peter approved"
    return line


def leg_identity(leg):
    leg = leg if isinstance(leg, dict) else {}
    return (str(leg.get("eventId") or ""),
            str(leg.get("market") or "").strip(),
            str(leg.get("specifier") or "").strip(),
            str(leg.get("outcome") or "").strip())


def _leg_probability(leg):
    for key in ("interim_probability", "confidence", "c_hat",
                "probability"):
        p = _prob((leg or {}).get(key))
        if p is not None:
            return p
    return None


def reconcile_leg(card, other):
    """Mismatch reasons between a card and a verifier or slip
    copy of the same leg. Empty list means exact match."""
    out = []
    if leg_identity(card) != leg_identity(other):
        out.append("leg_identity_mismatch")
    a, b = _num(card.get("odds")), _num(other.get("odds"))
    if a is None or b is None or abs(a - b) > 1e-9:
        out.append("odds_mismatch")
    # Compare every probability field present on both sides, so
    # agreement on one field cannot mask a printed difference on
    # another. Fields on one side must also agree with each
    # other, and at least one field must be shared.
    shared = False
    for key in ("interim_probability", "confidence", "c_hat",
                "probability"):
        pa, pb = _prob(card.get(key)), _prob(other.get(key))
        if pa is not None and pb is not None:
            shared = True
            if abs(pa - pb) > 1e-9:
                out.append("probability_mismatch")
                break
    if not shared:
        out.append("probability_mismatch")
    else:
        for side in (card, other):
            values = [_prob(side.get(k)) for k in (
                "interim_probability", "confidence", "c_hat",
                "probability")]
            values = [v for v in values if v is not None]
            if values and max(values) - min(values) > 1e-9:
                if "probability_mismatch" not in out:
                    out.append("probability_mismatch")
                break
    return out


def _audit_labels(v):
    """The one audit truth: the label bound to the shipped leg.

    22 Dec 2026 this collected every recorded audit, so a stamped
    audit of a different leg withheld eight slip eligible picks
    whose bound audit was supported. board_presentation owns the
    bound audit definition; every reader shares it.
    """
    try:
        import board_presentation
        label = board_presentation.accepted_audit_label(v)
        return [str(label)] if label else []
    except Exception:
        labels = []
        if isinstance(v, dict):
            if v.get("evidence_verdict"):
                labels.append(str(v["evidence_verdict"]))
            for block in ("goal_verifier", "engine_selfcheck"):
                audits = v.get(block) or {}
                for name in ("evidence_audit", "swap_target_audit"):
                    audit = audits.get(name) or {}
                    if audit.get("verdict"):
                        labels.append(str(audit["verdict"]))
        return labels


def _audit_stale(v):
    """True unless a fresh audit on the exact final leg, market
    name plus specifier plus outcome plus odds, is present. An
    evidence_verdict stamp alone cannot prove that, so it is
    stale here. No import fallback: this check is local and
    deterministic."""
    v = v or {}
    if v.get("evidence_audit_stale") is True or \
            v.get("audit_stale") is True:
        # Card-level stale stamp agrees with board_presentation:
        # a bound audit recorded later must re-normalise the card
        # before it can read fresh here.
        return True
    audits = []
    for block in ("goal_verifier", "engine_selfcheck"):
        holder = (v or {}).get(block) or {}
        for name in ("evidence_audit", "swap_target_audit"):
            audit = holder.get(name)
            if isinstance(audit, dict) and audit:
                audits.append(audit)
    # One bound audit truth: a fresh audit stamped on the exact
    # shipped leg judges it, even when an older audit of the
    # pre-swap leg at old odds also rides on the card. Judging
    # every audit on the card withheld Qalali on 24 Dec 2026,
    # where the swap-target audit was fresh and exact and only
    # the superseded audit was stale. No bound fresh audit
    # means stale, whatever stamps claim.
    for audit in audits:
        if audit.get("evidence_stale") is True or \
                audit.get("stale") is True:
            continue
        stamp = (str(audit.get("audited_market") or "").strip(),
                 str(audit.get("audited_specifier") or "").strip(),
                 str(audit.get("audited_outcome") or "").strip())
        if stamp != leg_identity(v)[1:]:
            continue
        audited = _num(audit.get("audited_odds"))
        if audited is not None and audited == _num(v.get("odds")):
            return False
    return True


def _is_synthetic_leg(leg):
    """True for a Tier 1 calibrated-pool synthetic leg.

    Such a leg books Over 1.5 at the live price on a fixture
    whose verdict selected something else, so it reconciles
    internally against its own exact-leg audit. Reconciling
    it against the fixture card judges the wrong market,
    probability and audit."""
    return isinstance(leg, dict) and \
        leg.get("sourced_from") == "tier1_calibrated_pool"


def _family_best_line_family(leg):
    """The recorded family for a best-line leg, else None.

    A family best-line leg books an evaluated line that is not
    the board pick, for example a Goal Rush Over 1.5 leg on a
    fixture whose pick is Draw No Bet. Card identity lookup
    therefore finds no matching card by construction. The
    validator already reconciles such a leg against the
    verdict recorded best line. This gate must do the same,
    plus the exact-leg audit, and fail closed on any drift.
    """
    if not isinstance(leg, dict):
        return None
    sourced = str(leg.get("sourced_from") or "")
    if sourced == "totals_best_line":
        return "totals"
    if sourced.startswith(("family_best_line:",
                            "family_priced_line:")):
        return sourced.split(":", 1)[1] or None
    return None


def _is_exact_leg(leg):
    """True for a leg judged on its own exact identity."""
    return _is_synthetic_leg(leg) or \
        _family_best_line_family(leg) is not None


def _best40_engine(leg):
    """The Best 40 engine named on the leg, else None."""
    if not isinstance(leg, dict):
        return None
    sourced = str(leg.get("sourced_from") or "")
    if sourced.startswith("best40:"):
        return sourced.split(":", 1)[1] or None
    return None


def _best40_claim(leg):
    """True when sourced_from carries the best40 prefix.

    Lane 6032, 29 Dec 2026: the prefix is itself a sourcing
    claim. An empty or malformed suffix names no engine, so
    the leg must fail closed in reconciliation instead of
    passing as an ordinary core leg.
    """
    if not isinstance(leg, dict):
        return False
    sourced = leg.get("sourced_from")
    return isinstance(sourced, str) and \
        sourced.startswith("best40")


# Lane 6026, 29 Dec 2026: a Best 40 category name binds the
# engine source its legs may carry. Combined legs keep the
# oracle or goat source of their own half. Every other
# category binds to exactly one source, and a Best 40 leg in
# any other category is a mismatch. Display names bind the
# same way as category keys.
_BEST40_CATEGORY_ENGINES = {
    "oracle_best_40": ("oracle",),
    "oracle only best 40": ("oracle",),
    "goat_best_40": ("goat",),
    "goat only best 40": ("goat",),
    "oracle_goat_best_40": ("oracle", "goat"),
    "oracle and goat best 40": ("oracle", "goat"),
    "agreement_best_40": ("agreement",),
    "oracle and goat agreement 40": ("agreement",),
    "arbiter_best_40": ("arbiter",),
    "arbiter best 40": ("arbiter",),
}


def _best40_category_engines(category):
    """Lawful Best 40 engines for a category, else None."""
    if category is None:
        return None
    return _BEST40_CATEGORY_ENGINES.get(
        str(category).strip().lower())


def best40_leg_reconciliation(leg, card, category=None):
    """Mismatch reasons for one Best 40 engine leg.

    Lane 5996a, 29 Dec 2026: a Best 40 leg books the persisted
    engine leg, whose identity and probability may differ from
    the signed final on the verdict card. Reconcile against
    that exact engine record and fail closed when it is
    missing or differs. Nothing is borrowed from the card
    probability, which answers a different question.
    """
    engine = _best40_engine(leg)
    out = []
    if category is not None:
        allowed = _best40_category_engines(category)
        if allowed is None or engine not in allowed:
            out.append("best40_category_engine_mismatch")
    origin = leg.get("engine_origin") if isinstance(
        leg, dict) else None
    if _best40_claim(leg) and origin != engine:
        out.append("best40_category_engine_mismatch")
    if engine is None:
        return list(dict.fromkeys(
            out + ["best40_engine_missing"]))
    if not isinstance(card, dict):
        return list(dict.fromkeys(
            out + ["best40_card_missing"]))
    stamp = card.get("arbiter") if isinstance(
        card.get("arbiter"), dict) else {}
    legs = stamp.get("engine_legs") if isinstance(
        stamp.get("engine_legs"), dict) else {}
    # Agreement legs carry the Oracle leg identity and
    # probability, with both engine probabilities printed.
    # Arbiter legs carry the chosen engine leg. Lane 6026:
    # the stamp chosen_engine is the authority, never the
    # leg copy. A leg copy that differs fails by name and
    # cannot select the other engine record.
    record_key = engine
    if engine == "agreement":
        record_key = "oracle"
        if not isinstance(legs.get("goat"), dict):
            return list(dict.fromkeys(
                out + ["best40_engine_leg_missing"]))
    elif engine == "arbiter":
        record_key = stamp.get("chosen_engine")
        if record_key not in ("goat", "oracle"):
            out.append("best40_chosen_engine_mismatch")
            record_key = None
        elif leg.get("chosen_engine") != record_key:
            out.append("best40_chosen_engine_mismatch")
    record = legs.get(record_key) if record_key else None
    if not isinstance(record, dict):
        return list(dict.fromkeys(
            out + ["best40_engine_leg_missing"]))
    recorded = (str(record.get("market") or "").strip(),
                str(record.get("specifier") or "").strip(),
                str(record.get("outcome") or "").strip())
    if recorded != leg_identity(leg)[1:]:
        out.append("best40_identity_mismatch")
    if str(record.get("market_id") or "") != str(
            leg.get("market_id") or ""):
        out.append("best40_market_id_mismatch")
    recorded_odds = _num(record.get("odds"))
    if recorded_odds is None or recorded_odds != _num(
            leg.get("odds")):
        out.append("best40_odds_mismatch")
    _raw_probability = _num(record.get("probability"))
    probability = (_raw_probability if _raw_probability is not None
                   and 0 < _raw_probability < 1 else None)
    if probability is None:
        out.append("best40_probability_missing")
    else:
        for key in ("raw_prob", "confidence", "c_hat",
                    "confidence_calibrated"):
            value = _prob(leg.get(key))
            if value is None or abs(value - probability) > 0.0001:
                out.append("best40_probability_mismatch")
                break
        if engine == "agreement":
            goat = legs["goat"]
            goat_identity = (
                str(goat.get("market") or "").strip(),
                str(goat.get("specifier") or "").strip(),
                str(goat.get("outcome") or "").strip())
            if goat_identity != recorded:
                out.append("best40_identity_mismatch")
            for key, expected in (
                    ("goat_probability", goat.get("probability")),
                    ("oracle_probability", probability)):
                value = _prob(leg.get(key))
                expected = _num(expected)
                if value is None or expected is None or abs(
                        value - expected) > 0.0001:
                    out.append("best40_probability_mismatch")
                    break
    return list(dict.fromkeys(out))


def family_leg_reconciliation(leg, card):
    """Mismatch reasons for one family best-line leg.

    Fail closed: the fixture card must exist, it must record
    a best line for the claimed family, and the leg must match
    that recorded line on market, market identifier, specifier,
    outcome, odds and recorded raw probability. The leg must
    also pass the internal exact-leg audit checks. Nothing is
    borrowed from the board pick, which is a different leg.
    """
    out = list(synthetic_leg_reconciliation(leg))
    family = _family_best_line_family(leg)
    if not isinstance(card, dict):
        return out + ["family_leg_card_missing"]
    entry = ((card.get("evaluated_families") or {})
             .get(family) or {})
    best_line = entry.get("best_line")
    # A priced evaluated leg reconciles against the recorded
    # priced line of the same exact identity, never against a
    # different best line (24 Dec 2026).
    if str(leg.get("sourced_from") or "").startswith(
            "family_priced_line:"):
        best_line = None
        for slot in ("lines", "priced_lines", "evaluated_lines",
                     "candidates"):
            for row in entry.get(slot) or []:
                if isinstance(row, dict) and (
                        str(row.get("market") or "").strip(),
                        str(row.get("specifier") or "").strip(),
                        str(row.get("outcome") or "").strip()) \
                        == leg_identity(leg)[1:]:
                    best_line = row
                    break
            if best_line is not None:
                break
    if not isinstance(best_line, dict):
        return out + ["family_best_line_missing"]
    recorded = (str(best_line.get("market") or "").strip(),
                str(best_line.get("specifier") or "").strip(),
                str(best_line.get("outcome") or "").strip())
    if recorded != leg_identity(leg)[1:]:
        out.append("family_best_line_identity_mismatch")
    if str(best_line.get("market_id") or "") != \
            str(leg.get("market_id") or ""):
        out.append("family_best_line_market_id_mismatch")
    recorded_odds = _num(best_line.get("odds"))
    if recorded_odds is None or \
            recorded_odds != _num(leg.get("odds")):
        out.append("family_best_line_odds_mismatch")
    recorded_raw = _num(best_line.get("raw_prob"))
    leg_raw = _num(leg.get("raw_prob"))
    if recorded_raw is None or leg_raw is None or \
            abs(recorded_raw - leg_raw) > 0.11:
        out.append("family_best_line_probability_mismatch")
    return list(dict.fromkeys(out))


def synthetic_leg_reconciliation(leg):
    """Mismatch reasons for one synthetic leg, judged internally.

    Fail closed: a missing exact-leg audit, an audit stamped on
    a different market/specifier/outcome/odds, a missing odds
    age, a missing synthetic marker or a missing confidence
    basis each withhold the board. Nothing is borrowed from
    the fixture verdict, whose audit judged a different leg."""
    out = []
    if leg.get("evaluated_not_selected") is not True:
        out.append("synthetic_leg_marker_missing")
    gv = leg.get("goal_verifier") or {}
    audit = gv.get("evidence_audit") or {} \
        if isinstance(gv, dict) else {}
    if not audit:
        out.append("synthetic_leg_audit_missing")
    else:
        stamp = (str(audit.get("audited_market") or "").strip(),
                 str(audit.get("audited_specifier") or "").strip(),
                 str(audit.get("audited_outcome") or "").strip())
        audited_odds = _num(audit.get("audited_odds"))
        if stamp != leg_identity(leg)[1:] or \
                audited_odds is None or \
                audited_odds != _num(leg.get("odds")):
            out.append("synthetic_leg_audit_mismatch")
    if _num(leg.get("odds_age_hours")) is None:
        out.append("synthetic_leg_odds_age_missing")
    if not str(leg.get("confidence_basis") or "").strip():
        out.append("synthetic_leg_confidence_basis_missing")
    if not _is_exact_leg(leg):
        return out
    # Internal probability truth for an exact leg: the printed
    # confidence is c_hat, and value_edge is that confidence
    # minus the de-vigged implied probability, the one edge
    # definition the quarantine check below also judges. The
    # earlier raw 100 over odds basis disagreed with the
    # quarantine basis by the book margin, so a coherent Tier 1
    # leg failed one check or the other. A leg whose numbers
    # disagree with each other withholds, whatever the
    # fixture card says.
    odds = _num(leg.get("odds"))
    if odds is None or odds <= 1.0:
        out.append("synthetic_leg_odds_missing")
    conf = _num(leg.get("confidence"))
    c_hat = _num(leg.get("c_hat"))
    if conf is None or c_hat is None or abs(conf - c_hat) > 0.11:
        out.append("synthetic_leg_confidence_mismatch")
    implied = _num(leg.get("implied_prob"))
    value_edge = _num(leg.get("value_edge"))
    implied = _num(leg.get("implied_prob"))
    if implied is None and odds and odds > 1.0:
        implied = 100.0 / odds
    if value_edge is None or conf is None or implied is None or \
            abs(value_edge - (conf - implied)) > 0.11:
        out.append("synthetic_leg_value_edge_incoherent")
    raw_edge = _num(leg.get("raw_edge"))
    raw_prob = _num(leg.get("raw_prob"))
    if raw_edge is not None and raw_prob is not None and \
            implied is not None and abs(
                raw_edge - (raw_prob - implied)) > 0.11:
        out.append("synthetic_leg_raw_edge_incoherent")
    return out


_KNOWN_OK_VERDICTS = frozenset(
    {"SUPPORTED", "WEAKLY_SUPPORTED", "UNVERIFIABLE"})


def audit_disposition(v, cfg=None, verdict=None):
    """ok, watchlist or hard_block for one card or leg, judged
    by audit_ineligible_verdicts and audit_stale_ineligible in
    the config. Unknown verdicts fail closed to watchlist.

    UNVERIFIABLE on its own is ok with the audit_unverifiable
    label kept in reasons, so the label prints and penalty
    ranks without fencing (Peter standing rule; lane 197,
    25 Dec 2026). A config copy that still lists UNVERIFIABLE
    as ineligible cannot bring the fence back. Hard reasons
    are unchanged for unsigned rows: NOT_SUPPORTED, a stale
    audit under config, a missing audit and an unknown
    verdict still block, and
    when one rides with the label the hard reason is named
    first and the label follows it. On the exact Arbiter
    signed final, audit staleness is the same printed ranking
    label as NOT_SUPPORTED and never erases, watchlists or
    splits what Arbiter signed (30 Dec 2026 board blockers:
    stale audit refused every lawful slip home). Identity is
    the exact signed leg definition, so a synthetic leg with
    a copied stamp keeps the hard block."""
    t = _cfg(cfg)["thresholds"]
    labels = [x.upper() for x in _audit_labels(v)]
    # Lane 213, 25 Dec 2026: NOT_SUPPORTED on a signed Arbiter
    # final is a printed ranking label, never a hard block
    # that withholds the board and erases the final downstream.
    # Lane 229: explicit stamp only. Mode live alone rides
    # No bet rows and refused finals, so it never proves a
    # signed final here, and an explicit false stamp wins
    # over a copied source label. One definition with
    # leg_parity.arbiter_final.
    _signed = False
    if isinstance(v, dict):
        if v.get("arbiter_final") is True:
            _signed = True
        elif v.get("arbiter_final") is not False:
            _signed = v.get("source") == "arbiter_final"
    # A distinct card beside the leg is row authority. An
    # unsigned card removes a copied stamp or forged parity
    # provenance exemption; a signed card still needs the
    # exact or lawful cross-market identity below. A leg
    # passed as its own verdict is no context (lane 447,
    # 25 Dec 2026).
    _context = verdict if isinstance(verdict, dict) \
        and verdict is not v else None
    if _context is not None:
        try:
            import leg_parity as _context_parity
            _signed = _context_parity.arbiter_final(_context)
        except Exception:  # noqa: BLE001 - fail closed
            _signed = False
    if _signed and labels and all(
            label in _KNOWN_OK_VERDICTS
            or label == "NOT_SUPPORTED" for label in labels):
        # A stamp alone does not prove this leg is the exact
        # signed final or a lawful signed cross-market leg.
        # When a parity record names the verdict identity,
        # the shared audit definition judges stored signed
        # provenance and event; unsigned, legacy synthetic
        # and explicit-false records hard-block here too
        # (lane 447, 25 Dec 2026). No parity identity keeps
        # the named copied-stamp limit in leg_parity. The
        # exact final keeps every audit label printed,
        # stale included, and ships to a lawful slip home;
        # a cross-market synthetic leg keeps only the
        # NOT_SUPPORTED label route below and still hard
        # blocks on a stale audit of its own leg.
        try:
            import leg_parity as _leg_parity
            _stale = bool(t["audit_stale_ineligible"]
                          and _audit_stale(v))
            if _leg_parity.exact_signed_leg(v, _context):
                reasons = []
                if "NOT_SUPPORTED" in labels:
                    reasons.append("audit_not_supported")
                if _stale:
                    reasons.append("audit_stale")
                if "UNVERIFIABLE" in labels:
                    reasons.append("audit_unverifiable")
                return {"status": "ok", "reasons": reasons}
            if labels == ["NOT_SUPPORTED"] and not _stale:
                _probe = dict(v)
                _probe["evidence_verdict"] = "NOT_SUPPORTED"
                if not _leg_parity.audit_block_reasons(
                        _probe, verdict=_context):
                    return {"status": "ok",
                            "reasons": ["audit_not_supported"]}
        except Exception:  # noqa: BLE001 - fail closed below
            pass
    label_reasons = (["audit_unverifiable"]
                     if "UNVERIFIABLE" in labels else [])
    ineligible = [str(x).upper()
                  for x in t["audit_ineligible_verdicts"]
                  if str(x).upper() != "UNVERIFIABLE"]
    for label in labels:
        if label in ineligible:
            reason = ("audit_not_supported"
                      if label == "NOT_SUPPORTED"
                      else "audit_ineligible_" + label.lower())
            return {"status": "hard_block",
                    "reasons": [reason] + label_reasons}
    if labels and t["audit_stale_ineligible"] and _audit_stale(v):
        return {"status": "hard_block",
                "reasons": ["audit_stale"] + label_reasons}
    if not labels:
        return {"status": "watchlist", "reasons": ["audit_missing"]}
    if any(x not in _KNOWN_OK_VERDICTS for x in labels):
        return {"status": "watchlist",
                "reasons": ["audit_unknown_verdict"]
                + label_reasons}
    return {"status": "ok", "reasons": label_reasons}


def quarantine_check(v, cfg=None):
    """Implausible-claim quarantine. Diagnostics only when set."""
    t = _cfg(cfg)["thresholds"]
    reasons = []
    odds = _num(v.get("odds"))
    p = _leg_probability(v)
    if odds is None or odds <= 1.0:
        reasons.append("odds_not_above_one")
    if p is None or not 0.0 < p < 1.0:
        reasons.append("probability_out_of_range")
    if odds and odds > 1.0 and p is not None:
        edge_pts = p * 100.0 - 100.0 / odds
        ev = p * odds - 1.0
        if edge_pts > t["quarantine_max_raw_edge_points"]:
            reasons.append("implausible_edge")
        # Judge the claim that was made too: a Tier 1 synthetic
        # leg prints a c_hat edge here, while its claimed raw
        # edge is p_model minus p_market.
        claimed = _num(v.get("claimed_raw_edge_pts"))
        if claimed is not None and \
                claimed > t["quarantine_max_raw_edge_points"] and \
                "implausible_edge" not in reasons:
            reasons.append("implausible_edge")
        if ev > t["quarantine_max_headline_ev_fraction"]:
            reasons.append("implausible_ev")
        tol = t["probability_consistency_tolerance_points"]
        # Edge fields have distinct definitions: value_edge is
        # confidence minus de-vigged fair implied, raw_edge is raw
        # probability minus de-vigged fair implied. Comparing both
        # to confidence minus raw 1/odds quarantined coherent legs
        # (20 Dec 2026 release gate, 65 of 97 selections).
        implied = _num(v.get("implied_prob"))
        raw_prob = _num(v.get("raw_prob"))
        push_pct = _num(v.get("p_push_pct")) or 0.0
        checks = []
        # One frozen edge definition judges every leg, Tier 1
        # synthetic legs included. A leg recorded on the old
        # raw one hundred over odds basis quarantines until it
        # is rebuilt, never passes on a declared exception.
        if implied is not None:
            # One canonical value edge definition everywhere,
            # Draw No Bet included: win plus half push minus
            # implied, the goat_pricing and validator basis.
            # A conditional Draw No Bet basis in coherence
            # normalise disagreed with that definition and
            # withheld the 23 Dec 2026 board twice.
            checks.append(("value_edge",
                           p * 100.0 + push_pct / 2.0 - implied))
            if raw_prob is not None:
                checks.append(("raw_edge", raw_prob - implied))
        for key, expected in checks:
            recorded = _num(v.get(key))
            if recorded is not None and abs(recorded - expected) > tol:
                reasons.append("edge_inconsistent")
                break
        recorded_ev = _num(v.get("ev_value"))
        c_hat = _num(v.get("c_hat"))
        push = _num(v.get("p_push_pct")) or 0.0
        expected_ev = (c_hat * odds + push - 100.0
                       if c_hat is not None else ev * 100.0)
        if recorded_ev is not None and \
                abs(recorded_ev - expected_ev) > tol:
            reasons.append("ev_inconsistent")
    recomputed = _prob(v.get("recomputed_prob"))
    if recomputed is not None and p is not None and abs(
            recomputed - p) * 100.0 > \
            t["quarantine_rederivation_tolerance_points"]:
        reasons.append("rederivation_mismatch")
    quarantined = bool(reasons)
    publishable = (not quarantined) or (
        audit_disposition(v, cfg)["status"] == "ok"
        and v.get("manual_review_approved") is True)
    return {"quarantined": quarantined, "reasons": reasons,
            "publishable": publishable,
            "requires": ["fresh_audit", "manual_review"]
            if quarantined else []}


def _is_under(leg):
    outcome = str(leg.get("outcome") or "").strip().lower()
    return outcome.startswith("under")


def _is_gg_no(leg):
    outcome = str(leg.get("outcome") or "").strip().lower()
    market = str(leg.get("market") or "").strip().lower()
    gg_market = "gg" in market or "both teams" in market or \
        "btts" in market
    return outcome in ("gg no", "btts no") or \
        (gg_market and outcome == "no")


def _is_under_or_gg_no(leg):
    # One fence, one home: market_register.is_under_direction.
    # The local copy missed Both Halves Under Yes, Both Halves
    # Over No and Or Under combos, so a banned leg could read
    # publishable here while the validator banned it. An Over
    # leg in an Over/Under market stays allowed, and Both
    # Halves Under 1.5 - No stays allowed (Peter, 24 Dec 2026).
    from market_register import is_under_direction as _shared
    return _shared(leg.get("market"), leg.get("outcome"),
                   leg.get("market_family") or leg.get("family"))


def _lb_ev(leg):
    """Lower-bound EV from the leg record. Local and
    deterministic, no import fallback."""
    lb = _num(leg.get("lb_ev"))
    if lb is None:
        return None
    return lb + (_prob(leg.get("p_push")) or 0.0)


def _band_violations(category, leg, t, lb=None, odds=None,
                     verdict=None):
    """Category band from config. Clean floor minus 21.8
    percent. Lottery below that only when
    lottery_below_clean_floor is set, and then only inside the
    Lottery floor, confidence minimum and odds band. One
    exception, Peter 30 Dec 2026: an exact Arbiter signed
    final below the clean floor goes Lottery only, labelled,
    so the band never drops it."""
    lb = _lb_ev(leg) if lb is None else lb
    odds = _num(leg.get("odds")) if odds is None else odds
    if str(category or "").lower() in LOTTERY_CATEGORIES:
        try:
            import leg_parity as _parity
            if _parity.signed_final_lottery_only(leg, verdict):
                return []
        except Exception:  # noqa: BLE001 - fence stands
            pass
    if str(category or "").lower() not in LOTTERY_CATEGORIES:
        # Peter discarded the clean floor as a fence on
        # 24 Dec 2026. Below minus 21.8 percent is a ranking
        # penalty and a printed label, never a release
        # violation on a clean category.
        return []
    if not t["lottery_below_clean_floor"]:
        return []
    out = []
    if lb is None or lb < t["lottery_lb_ev_floor"]:
        out.append("below_lottery_lb_ev_floor")
    conf = _leg_probability(leg)
    if conf is None or conf * 100.0 < \
            t["lottery_confidence_min_points"]:
        out.append("lottery_confidence_below_min")
    if odds is None or not t["lottery_odds_min"] <= odds <= \
            t["lottery_odds_max"]:
        out.append("lottery_odds_out_of_band")
    return out


def slip_leg_violations(category, leg, verdict=None, cfg=None):
    """Threshold violations for one slip leg. Empty means clean
    for that category. Lottery admits below-clean-floor legs
    inside its config band, never audit, quarantine, freshness,
    Under or GG-No failures."""
    cfg = _cfg(cfg)
    t = cfg["thresholds"]
    out = []
    synthetic = _is_exact_leg(leg)
    if synthetic:
        out.extend(synthetic_leg_reconciliation(leg))
    source = leg if synthetic or _audit_labels(leg) \
        else (verdict or leg)
    disp = audit_disposition(source, cfg, verdict=verdict)
    if disp["status"] != "ok":
        # The audit_unverifiable label is never a violation on
        # any category, three odds and Enhanced included. When
        # a hard reason rides with it, only the hard reason is
        # named here (lane 197, 25 Dec 2026).
        reasons = [r for r in disp["reasons"]
                   if r != "audit_unverifiable"]
        out.extend(reasons)
    if not quarantine_check(leg, cfg)["publishable"]:
        out.append("quarantined")
    if (t["never_under"] and _is_under(leg)) or \
            (t["never_gg_no"] and _is_gg_no(leg)):
        out.append("under_or_gg_no")
    age = _num(leg.get("odds_age_hours"))
    if age is None and verdict is not None and not synthetic:
        age = _num(verdict.get("odds_age_hours"))
    repriced = leg.get("repriced_at_booking") or leg.get("repriced")
    if age is None and not repriced:
        out.append("odds_age_missing")
    elif age is not None and age > \
            t["odds_age_slip_reprice_hours"] and not repriced:
        out.append("odds_stale_no_reprice")
    conf = _leg_probability(leg)
    implied = _prob(leg.get("implied_prob"))
    if conf is not None and implied is not None and abs(
            conf - implied) * 100.0 > t["coherence_max_points"]:
        out.append("coherence_gap")
    # Drift is flag-only (Peter, 24 Dec 2026): bind_drift_flag
    # records it, no violation is raised for its magnitude.
    out.extend(_band_violations(category, leg, t, verdict=verdict))
    return list(dict.fromkeys(out))


def _parse_time(value):
    """Offset-aware times only. A naive datetime is rejected,
    never read as UTC, because a naive WAT kickoff read as UTC
    shifts the bookable buffer in the unsafe direction. A
    date-only value reads as that UTC date, for metrics."""
    if isinstance(value, datetime):
        return value if value.tzinfo else None
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo:
        return parsed
    if "T" not in text and " " not in text:
        return parsed.replace(tzinfo=timezone.utc)
    return None


def _slips(board):
    slips = board.get("slips") or {}
    if isinstance(slips, dict):
        return [(name, (slip or {}).get("legs") or [])
                for name, slip in slips.items()]
    return [(str(slip.get("category") or slip.get("name") or i),
             slip.get("legs") or [])
            for i, slip in enumerate(slips)]


def _card_label(card):
    return str(card.get("card_label") or card.get("pick_label")
               or card.get("label") or "").strip().lower()


def _is_selection_card(card):
    # slip_eligible alone is not a selection: NO_BET cards can carry
    # the stamp from an earlier gate stage. Judging them as picks
    # withheld the 20 Dec 2026 board with 427 audit failures on
    # 97 selections.
    return str(card.get("verdict") or "").upper() == "SELECTION" \
        or _card_label(card) in ("analysis pick", "slip-eligible",
                                 "selection")


def release_gate(board, cfg=None):
    """Run every release check. On failure the result carries a
    WITHHELD page naming each failing check and its failures.
    An empty board fails. A quarantined card fails unless it is
    diagnostics only. An UNVERIFIABLE card or slip leg passes
    with its printed label and ranking penalty; only a hard
    audit reason beside the label fails this gate."""
    cfg = _cfg(cfg)
    t = cfg["thresholds"]
    cards = board.get("cards") or board.get("verdicts") or []
    # Exact leg identity, market name plus specifier plus
    # outcome, so two picks on one fixture both reconcile.
    by_identity = {leg_identity(c): c for c in cards}
    by_event = {str(c.get("eventId") or ""): c for c in cards
                if c.get("eventId")}
    booking = _parse_time(board.get("booking_time")
                          or board.get("generated_at"))
    checks = {name: [] for name in (
        "board_content", "board_completeness", "reconciliation",
        "cutoff", "freshness", "audit_completeness",
        "zero_threshold_violating_slip_legs", "arbiter_promotion",
        "funnel_census", "aimode_consumption_census")}
    # Arbiter promotion (23 Dec 2026): finals lived in sidecars
    # while slips, report and booking read the pre-Arbiter board,
    # and the automatic pipeline body never ran the producer at
    # all. A canonical board that was never promoted withholds
    # here and names the step, instead of shipping GOAT-only
    # picks as the Arbiter final board. Boards built without the
    # envelope flag (unit fixtures, historical diagnostics) are
    # not judged by this check; the report builder always passes
    # the flag from verdicts.json.
    if "arbiter_promoted" in board:
        stamped = sum(
            1 for c in cards if isinstance(c.get("arbiter"), dict))
        if not board.get("arbiter_promoted"):
            checks["arbiter_promotion"].append(
                "canonical verdicts were never promoted by "
                "arbiter_producer.py, so slips and booking would "
                "read the pre-Arbiter board; run the producer "
                "stage after merge and before report build")
        elif cards and stamped == 0:
            checks["arbiter_promotion"].append(
                "verdicts envelope claims Arbiter promotion but "
                "no card carries an Arbiter stamp; rerun "
                "arbiter_producer.py from the pre-Arbiter source")
        elif board.get("arbiter_promoted"):
            # Identity invariant (24 Dec 2026): flag and stamps
            # were present while a downstream board gate replaced
            # 45 of 52 signed finals with fallthrough markets.
            # Every shipped selection must be the exact market,
            # specifier and outcome Arbiter signed. A selection
            # with no signed final is downstream meddling and
            # withholds by name. A no bet with empty market
            # fields may carry the final for the record and for
            # scoring only, which is the shape the producer
            # writes for an excluded fixture. A no bet that
            # still carries market fields beside the final is
            # a stripped pick and withholds by name.
            for card in cards:
                arbiter = card.get("arbiter")
                if not isinstance(arbiter, dict) \
                        or arbiter.get("mode") != "live":
                    continue
                final = arbiter.get("final_pick")
                is_selection = _is_selection_card(card)
                if is_selection and not (
                        isinstance(final, dict)
                        and final.get("market")):
                    checks["arbiter_promotion"].append(
                        "%s selection has no signed Arbiter final; "
                        "a downstream stage assigned or replaced "
                        "the pick" % card.get("eventId"))
                elif is_selection and (
                        card.get("market"),
                        str(card.get("specifier") or ""),
                        card.get("outcome")) != (
                        final.get("market"),
                        str(final.get("specifier") or ""),
                        final.get("outcome")):
                    checks["arbiter_promotion"].append(
                        "%s shipped %s %s %s differs from Arbiter "
                        "final %s %s %s; downstream gates may label "
                        "the signed pick, never replace it"
                        % (card.get("eventId"), card.get("market"),
                           card.get("specifier"), card.get("outcome"),
                           final.get("market"),
                           final.get("specifier"),
                           final.get("outcome")))
                elif not is_selection and isinstance(final, dict) \
                        and final.get("market") and (
                        card.get("market") or card.get("outcome")):
                    checks["arbiter_promotion"].append(
                        "%s is no bet but carries market fields "
                        "beside a signed Arbiter final; a "
                        "downstream stage stripped the pick"
                        % card.get("eventId"))
    # Board completeness (21 Dec 2026): twenty nine fixtures were
    # still to kick off and only four unique fixtures reached the
    # slips, while every other check passed. Eligible selections
    # existed, the Lottery ticket and the long slips shipped
    # empty, and no per fixture reason explained the collapse.
    # A board in that state withholds loudly. Thin slips still
    # ship short and are never padded; this gate only refuses to
    # call a collapsed board complete. A small board is not
    # judged, because a quiet day can honestly carry few picks.
    def _bookable_at_booking(card):
        # Kicked off and inside-buffer selections cannot reach a
        # slip at rebuild time, so they must not raise the floor.
        # An unparseable kickoff stays counted: fail closed.
        if booking is None:
            return True
        kickoff = _parse_time(card.get("kickoff_wat")
                              or card.get("kickoff_utc"))
        if kickoff is None:
            return True
        return kickoff > booking + timedelta(
            minutes=t["bookable_buffer_minutes"])

    eligible_cards = [
        c for c in cards if _is_selection_card(c)
        and c.get("slip_eligible") is True
        and _bookable_at_booking(c)]
    slip_fixture_ids = {
        str(leg.get("eventId") or leg.get("event_id"))
        for _name, legs in _slips(board) for leg in legs
        if leg.get("eventId") or leg.get("event_id")}
    if len(eligible_cards) >= 10:
        floor = -(-len(eligible_cards) // 4)
        if len(slip_fixture_ids) < floor:
            checks["board_completeness"].append(
                "slip coverage collapse: %d unique fixture(s) on "
                "slips from %d slip eligible selection(s), floor "
                "is %d unique fixture(s); name a reason per "
                "excluded fixture or fix the collapse"
                % (len(slip_fixture_ids), len(eligible_cards),
                   floor))
        raw_slips = board.get("slips") or []
        if isinstance(raw_slips, dict):
            raw_slips = [dict(v or {}, category=k)
                         for k, v in raw_slips.items()]
        below_clean = [
            c for c in eligible_cards
            if (_lb_ev(c) is not None
                and _lb_ev(c) < t["clean_lb_ev_floor"])]
        reasons = board.get("completeness_reasons") or {}
        unexplained = [
            c for c in below_clean
            if str(c.get("eventId")) not in reasons]
        for slip in raw_slips:
            if not isinstance(slip, dict) or slip.get("legs"):
                continue
            category = str(slip.get("category")
                           or slip.get("name") or "").lower()
            if category in LOTTERY_CATEGORIES \
                    and len(unexplained) >= 3:
                checks["board_completeness"].append(
                    "lottery ticket empty while %d eligible "
                    "selection(s) sit below the clean floor with "
                    "no named reason per fixture"
                    % len(unexplained))
            if category in ("long_50", "long_100", "bold_10",
                            "bold_20") \
                    and len(slip_fixture_ids) < floor:
                checks["board_completeness"].append(
                    "%s empty during a slip coverage collapse: "
                    "%d unique fixture(s) on slips from %d "
                    "eligible selection(s)"
                    % (category, len(slip_fixture_ids),
                       len(eligible_cards)))
    if not cards:
        checks["board_content"].append(
            "empty board: no cards, nothing to release")
    drift_flags, quarantined = [], []
    for category, legs in _slips(board):
        name = str(category).lower()
        caps = t["category_max_legs"]
        cap = caps.get(name)
        if cap is None and name in LOTTERY_CATEGORIES:
            cap = caps.get("lottery_ticket")
        if cap is not None and len(legs) > cap:
            checks["zero_threshold_violating_slip_legs"].append(
                "%s has %d legs, category maximum is %d"
                % (category, len(legs), cap))
        if len(legs) > t["max_legs_per_slip"]:
            checks["zero_threshold_violating_slip_legs"].append(
                "%s has %d legs, maximum is %d"
                % (category, len(legs), t["max_legs_per_slip"]))
        for leg in legs:
            synthetic = _is_exact_leg(leg)
            family = _family_best_line_family(leg)
            best40_claim = _best40_claim(leg)
            best40_category = _best40_category_engines(
                category) is not None
            if family is not None or best40_claim \
                    or best40_category:
                card = by_event.get(str(leg.get("eventId") or ""))
            elif synthetic:
                card = None
            else:
                card = by_identity.get(leg_identity(leg))
            label = "%s %s" % (category, leg_identity(leg)[3])
            if best40_claim or best40_category:
                # Persisted engine leg record, fail closed. The
                # signed final card never substitutes for the
                # engine leg this category books.
                for reason in best40_leg_reconciliation(
                        leg, card, category):
                    checks["reconciliation"].append(
                        label + ": " + reason)
            elif family is not None:
                # Recorded best line plus exact-leg audit, fail
                # closed. The board pick is a different leg and
                # never substitutes for this one.
                for reason in family_leg_reconciliation(leg, card):
                    checks["reconciliation"].append(
                        label + ": " + reason)
            elif synthetic:
                # Internal exact-leg reconciliation, fail closed:
                # missing or mismatched audit withholds, and the
                # fixture card never substitutes for this leg.
                for reason in synthetic_leg_reconciliation(leg):
                    checks["reconciliation"].append(
                        label + ": " + reason)
            elif card is None:
                checks["reconciliation"].append(
                    label + ": no matching card")
            else:
                for reason in reconcile_leg(card, leg):
                    checks["reconciliation"].append(
                        label + ": " + reason)
                if _audit_labels(card) and _audit_stale(card):
                    # Audit staleness labels the exact signed
                    # final and never erases it (30 Dec 2026);
                    # every other leg keeps the stale failure.
                    try:
                        import leg_parity as _stale_parity
                        _exact_final = _stale_parity.exact_signed_leg(
                            leg, card)
                    except Exception:  # noqa: BLE001
                        _exact_final = False
                    if not _exact_final:
                        checks["reconciliation"].append(
                            label + ": verifier audit is stale")
            kickoff = _parse_time(
                leg.get("kickoff_wat") or leg.get("kickoff_utc")
                or (card or {}).get("kickoff_wat")
                or (card or {}).get("kickoff_utc"))
            if booking is None or kickoff is None or kickoff <= \
                    booking + timedelta(
                        minutes=t["bookable_buffer_minutes"]):
                checks["cutoff"].append(
                    label + ": kickoff inside bookable buffer")
            age = _num(leg.get("odds_age_hours"))
            if age is None and card is not None and not synthetic:
                age = _num(card.get("odds_age_hours"))
            repriced = leg.get("repriced_at_booking") or \
                leg.get("repriced")
            if age is None and not repriced:
                checks["freshness"].append(
                    label + ": odds age missing, freshness "
                    "cannot be proven")
            elif age is not None and age > \
                    t["odds_age_slip_reprice_hours"] and not repriced:
                checks["freshness"].append(
                    label + ": odds over 4 hours old, no reprice")
            # Provenance context always reads the fixture
            # card, including a tier-one synthetic leg whose
            # reconciliation card stays None above. The card
            # never substitutes for the leg audit identity;
            # it only proves or removes signed provenance.
            provenance_card = card if card is not None else \
                by_event.get(str(leg.get("eventId") or ""))
            disp = audit_disposition(
                leg if synthetic or _audit_labels(leg)
                else (card or leg), cfg,
                verdict=provenance_card)
            if disp["status"] != "ok":
                # Label only on every category, not Lottery
                # alone. A hard reason beside the label still
                # fails here and is named without the label.
                reasons = [r for r in disp["reasons"]
                           if r != "audit_unverifiable"]
                if reasons:
                    checks["audit_completeness"].append(
                        label + ": " + ", ".join(reasons))
            for reason in slip_leg_violations(
                    category, leg, verdict=provenance_card,
                    cfg=cfg):
                checks["zero_threshold_violating_slip_legs"].append(
                    label + ": " + reason)
            flag = bind_drift_flag(leg, cfg)
            if flag:
                drift_flags.append(dict(flag, slip=category,
                                        leg=label))
            q = quarantine_check(leg, cfg)
            if q["quarantined"]:
                quarantined.append({"slip": category, "leg": label,
                                    "reasons": q["reasons"]})
    for card in cards:
        label = leg_identity(card)[3]
        disp = audit_disposition(card, cfg)
        q = quarantine_check(card, cfg)
        label_text = _card_label(card)
        is_watchlist = "watchlist" in label_text or \
            "started, not bookable" in label_text or \
            str(card.get("verdict") or "").upper() == "WATCHLIST"
        is_pick = _is_selection_card(card) or is_watchlist
        if is_pick and not is_watchlist and q["quarantined"] and \
                not q["publishable"] and \
                card.get("diagnostics_only") is not True:
            checks["audit_completeness"].append(
                "%s: quarantined selection on board, "
                "diagnostics only" % label)
            quarantined.append({"slip": None, "leg": label,
                                "reasons": q["reasons"]})
        if disp["status"] == "hard_block" and \
                _is_selection_card(card) and not is_watchlist:
            hard = [r for r in disp["reasons"]
                    if r != "audit_unverifiable"]
            checks["audit_completeness"].append(
                "%s: hard-blocked selection on board (%s)"
                % (label, ", ".join(hard)))
        # An UNVERIFIABLE selection with no hard reason is a
        # labelled selection, not a watchlist failure. The
        # label and its ranking penalty print on the card and
        # the slip leg; this gate does not fence it.
    # Funnel census (24 Dec 2026): release passed every check
    # while 3 odds, corners and xG emptied for defect reasons,
    # because no gate measured conversion health. Alarms here
    # are defects. A data-gap ship-with-fail reason recorded
    # on the checklist never waives them, so this check reads
    # no waiver field from the board.
    census = funnel_census.build_funnel_census(board)
    for entry in census["alarms"]:
        checks["funnel_census"].append(
            entry["code"] + ": " + entry["message"])
    # AI Mode backfill consumption (24 Dec 2026, Peter rule):
    # accepted values are used as data with no source tag and no
    # confidence penalty downstream. Answered but never consumed,
    # accepted but never joined, and constant consumed values are
    # funnel defects. No backfill record means no claim and no
    # alarm on legacy boards.
    aimode_census = aimode_consumption_census.build_aimode_consumption_census(
        records=board.get("aimode_consumption_records"),
        verdicts=cards, events=board.get("events"),
        slips=board.get("slips"),
        summary=board.get("google_ai_mode")
        or board.get("aimode_summary"))
    if board.get("aimode_summary_error"):
        checks["aimode_consumption_census"].append(
            "aimode_summary_unreadable: "
            + str(board["aimode_summary_error"]))
    if (board.get("google_ai_mode") or board.get("aimode_summary")) \
            and not aimode_census["fields"]:
        checks["aimode_consumption_census"].append(
            "aimode_summary_without_census_fields: backfill "
            "summary exists but the census has no fields, so "
            "consumption is unproven")
    for entry in aimode_census["alarms"]:
        checks["aimode_consumption_census"].append(
            entry["code"] + ": " + entry["message"])
    result_checks = {name: {"passed": not failures,
                            "failures": failures}
                     for name, failures in checks.items()}
    passed = all(c["passed"] for c in result_checks.values())
    withheld = None
    if not passed:
        lines = ["WITHHELD", board_config_line(cfg),
                 "Release gate failed. Failing checks:"]
        for name, check in result_checks.items():
            if not check["passed"]:
                lines.append("- " + name)
                lines.extend("  " + f for f in check["failures"])
        withheld = "\n".join(lines)
    return {"passed": passed, "withheld": not passed,
            "checks": result_checks,
            "release_gates": {
                "board_content":
                    result_checks["board_content"]["passed"],
                "board_completeness":
                    result_checks["board_completeness"]["passed"],
                "reconciliation":
                    result_checks["reconciliation"]["passed"],
                "cutoff": result_checks["cutoff"]["passed"],
                "freshness": result_checks["freshness"]["passed"],
                "audit_completeness":
                    result_checks["audit_completeness"]["passed"],
                "threshold_violations": result_checks[
                    "zero_threshold_violating_slip_legs"]["passed"]},
            "diagnostics": {
                "funnel_census": census,
                "funnel_report": funnel_census.format_funnel_census(
                    census),
                "aimode_consumption_census": aimode_census,
                "aimode_consumption_report":
                    aimode_consumption_census.format_aimode_consumption_census(
                        aimode_census),
                "quarantined": quarantined,
                "bind_drift_flags": drift_flags,
                "exclusions": [f for c in result_checks.values()
                               for f in c["failures"]],
                "counts": {"cards": len(cards),
                           "slips": len(_slips(board)),
                           "eligible_selections":
                               len(eligible_cards),
                           "unique_slip_fixtures":
                               len(slip_fixture_ids),
                           "quarantined": len(quarantined)}},
            "config_version": cfg["version"],
            "config_hash": config_hash(cfg),
            "withheld_page": withheld}


def structured_artefact(board, cfg, picks=None):
    """Checker-facing structured artefact. Config is a
    required argument: a real replay never falls back to
    the default config."""
    if cfg is None:
        raise ValueError("structured artefact needs the "
                         "versioned config, no default fallback")
    cfg = validate_config(cfg)
    gate = release_gate(board, cfg)
    now = board.get("booking_time") or board.get("generated_at")
    cards = board.get("cards") or board.get("verdicts") or []
    return {
        "header": {"config_version": cfg["version"],
                   "config_hash": config_hash(cfg),
                   "config_line": board_config_line(cfg),
                   "slip_score_version":
                       (cfg.get("slip_score") or {}).get("version")},
        "cards": [dict({"eventId": c.get("eventId"),
                        "identity": leg_identity(c)},
                       **audit_fields(c, now, cfg)) for c in cards],
        "diagnostics": gate["diagnostics"],
        "metrics": calibration_metrics(picks, cfg) if picks else None,
        "release_gates": gate["release_gates"],
        "withheld": gate["withheld"],
        "withheld_page": gate["withheld_page"],
    }


def graded_pick_record(pick):
    """Persisted form of one graded pick. Raw and interim
    probability both stay on the record, always."""
    outcome = pick.get("grade")
    if isinstance(outcome, dict):
        outcome = outcome.get("outcome")
    if outcome not in ("W", "L", "P", "V", "U"):
        outcome = pick.get("outcome") if pick.get("outcome") in (
            "W", "L", "P", "V", "U") else None
    clv = _num(pick.get("clv_log"))
    if clv is None and isinstance(pick.get("clv"), dict):
        clv = _num(pick["clv"].get("clv_log"))
    odds, closing = _num(pick.get("odds")), \
        _num(pick.get("closing_odds"))
    if clv is None and odds and closing and odds > 1 < closing:
        clv = math.log(odds / closing)
    return {
        "date": pick.get("date"),
        "eventId": pick.get("eventId"),
        "market": pick.get("market"),
        "specifier": pick.get("specifier"),
        "selection_outcome": pick.get("selection_outcome")
        or (None if pick.get("outcome") in ("W", "L", "P", "V", "U")
            else pick.get("outcome")),
        "grade": outcome,
        "raw_probability": _prob(pick.get("raw_probability",
                                          pick.get("raw_prob"))),
        "interim_probability": _leg_probability(pick),
        "odds": odds, "closing_odds": closing, "clv_log": clv,
    }


def _scores(rows):
    pairs = [(r["interim_probability"], 1.0 if r["grade"] == "W"
              else 0.0) for r in rows
             if r["grade"] in ("W", "L")
             and r["interim_probability"] is not None]
    if not pairs:
        return {"n": 0, "brier": None, "log_loss": None,
                "hit_rate": None, "mean_interim_probability": None}
    brier = sum((p - y) ** 2 for p, y in pairs) / len(pairs)
    log_loss = -sum(math.log(min(max(p, 1e-15), 1 - 1e-15))
                    if y else math.log(
                        min(max(1 - p, 1e-15), 1 - 1e-15))
                    for p, y in pairs) / len(pairs)
    return {"n": len(pairs), "brier": round(brier, 4),
            "log_loss": round(log_loss, 4),
            "hit_rate": round(sum(y for _p, y in pairs)
                              / len(pairs), 4),
            "mean_interim_probability": round(
                sum(p for p, _y in pairs) / len(pairs), 4)}


def calibration_metrics(picks, cfg=None):
    rows = [graded_pick_record(p) for p in picks]
    graded = [r for r in rows if r["grade"] in ("W", "L")]
    bands = {}
    for lo in (0, 50, 60, 70, 80, 90):
        hi = 50 if lo == 0 else lo + 10
        name = "%d-%d" % (lo, hi)
        bands[name] = _scores([
            r for r in rows
            if r["interim_probability"] is not None
            and (lo / 100.0 <= r["interim_probability"] < hi / 100.0
                 or (hi == 100 and r["interim_probability"] == 1.0))])
    by_market = {}
    for market in sorted({str(r["market"]) for r in rows}):
        by_market[market] = _scores(
            [r for r in rows if str(r["market"]) == market])
    clv_rows = [r["clv_log"] for r in rows
                if r["clv_log"] is not None]
    dates = sorted({str(r["date"]) for r in rows if r["date"]})
    rolling = {}
    if dates:
        latest = _parse_time(dates[-1])
        for days in (7, 30):
            start = latest - timedelta(days=days - 1)
            rolling["%dd" % days] = _scores([
                r for r in rows if r["date"] and
                start <= _parse_time(r["date"]) <= latest])
    overall = _scores(rows)
    cfg = _cfg(cfg)
    return {
        "config_version": cfg["version"],
        "config_hash": config_hash(cfg),
        "basis": "interim confidence, not yet fitted calibration",
        "n_graded": len(graded),
        "n_push_or_void": len(rows) - len(graded),
        "scored_days": len(dates),
        "brier": overall["brier"], "log_loss": overall["log_loss"],
        "hit_rate": overall["hit_rate"],
        "mean_interim_probability":
            overall["mean_interim_probability"],
        "rolling": rolling,
        "reliability_by_band": bands,
        "by_market": by_market,
        "clv": {"n": len(clv_rows),
                "mean_clv_log": round(sum(clv_rows) / len(clv_rows), 4)
                if clv_rows else None,
                "mean_clv_pct": round(
                    100.0 * sum(clv_rows) / len(clv_rows), 2)
                if clv_rows else None},
        "sample_sizes": {"graded": len(graded),
                         "clv": len(clv_rows),
                         "scored_days": len(dates)},
        "picks": rows,
    }


def write_metrics_artifact(picks, path, cfg=None):
    metrics = calibration_metrics(picks, cfg)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(metrics, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    return metrics
