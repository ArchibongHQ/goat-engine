#!/usr/bin/env python3
"""Versioned gate config, release gates and calibration metrics.

One place for the approved thresholds (gate_config.json beside
this file), exact leg reconciliation across card, verifier audit
and slip, audit disposition, implausible-claim quarantine, the
release gate that produces a WITHHELD page naming failing
checks, and the calibration metrics artifact the board can read.

Rules carried here, all approved standing values:
- Bookable only when kickoff is more than 10 minutes after
  booking. Slip legs with odds over 4 hours old need a reprice.
- Clean slips admit lower-bound EV to minus 21.8 percent.
  Below that, Lottery only and labelled.
- Bind drift over 25 percent and coherence gap over 25 points
  block a slip leg. Maximum 50 legs. Never Under or GG-No.
- Exact leg identity is market name plus specifier plus
  outcome. Card, verifier and slip must match on identity,
  odds and probability, or the card is withheld.
- Stale audit and NOT_SUPPORTED hard-block everywhere, Lottery
  included. UNVERIFIABLE is watchlist only, never a slip. A
  fresh audit on the exact final leg is mandatory for slips.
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


def load_config(path=None):
    with open(path or DEFAULT_CONFIG) as fh:
        cfg = json.load(fh)
    if not cfg.get("version") or not cfg.get("changelog"):
        raise ValueError("gate config needs version and changelog")
    return cfg


def config_hash(cfg=None):
    cfg = cfg or load_config()
    canon = json.dumps({"version": cfg["version"],
                        "thresholds": cfg["thresholds"],
                        "provisional": cfg.get("provisional"),
                        "slip_score": cfg.get("slip_score")},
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


def bind_drift_flag(leg, cfg=None):
    """Flag record when bind drift reaches the fence. Exactly
    25.0 percent passes and is flagged here."""
    t = (cfg or load_config())["thresholds"]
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


def audit_fields(v, now=None):
    """Structured audit status and age for cards and legs."""
    disp = audit_disposition(v)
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
    cfg = cfg or load_config()
    return "Gate config v%s sha256:%s" % (cfg["version"],
                                          config_hash(cfg)[:12])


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
    pa, pb = _leg_probability(card), _leg_probability(other)
    if pa is None or pb is None or abs(pa - pb) > 1e-9:
        out.append("probability_mismatch")
    return out


def _audit_labels(v):
    labels = []
    for src in (v,):
        if not isinstance(src, dict):
            continue
        if src.get("evidence_verdict"):
            labels.append(str(src["evidence_verdict"]))
        for block in ("goal_verifier", "engine_selfcheck"):
            audits = src.get(block) or {}
            for name in ("evidence_audit", "swap_target_audit"):
                audit = audits.get(name) or {}
                if audit.get("verdict"):
                    labels.append(str(audit["verdict"]))
    return labels


def _audit_stale(v):
    try:
        import coherence_gate
        return coherence_gate.audit_stale(v)[0]
    except Exception:
        pass
    gv = (v or {}).get("goal_verifier") or {}
    audit = gv.get("evidence_audit") or {}
    if not audit:
        return False
    stamp = (str(v.get("eventId") or ""),
             str(audit.get("audited_market") or "").strip(),
             str(audit.get("audited_specifier") or "").strip(),
             str(audit.get("audited_outcome") or "").strip())
    if stamp[1:] != leg_identity(v)[1:]:
        return True
    audited = _num(audit.get("audited_odds"))
    return audited is None or audited != _num(v.get("odds"))


def audit_disposition(v):
    """ok, watchlist or hard_block for one card or leg."""
    labels = _audit_labels(v)
    if "NOT_SUPPORTED" in labels:
        return {"status": "hard_block",
                "reasons": ["audit_not_supported"]}
    if labels and _audit_stale(v):
        return {"status": "hard_block", "reasons": ["audit_stale"]}
    if not labels:
        return {"status": "watchlist", "reasons": ["audit_missing"]}
    if "UNVERIFIABLE" in labels:
        return {"status": "watchlist",
                "reasons": ["audit_unverifiable"]}
    return {"status": "ok", "reasons": []}


def quarantine_check(v, cfg=None):
    """Implausible-claim quarantine. Diagnostics only when set."""
    t = (cfg or load_config())["thresholds"]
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
        if ev > t["quarantine_max_headline_ev_fraction"]:
            reasons.append("implausible_ev")
        tol = t["probability_consistency_tolerance_points"]
        for key in ("value_edge", "raw_edge"):
            recorded = _num(v.get(key))
            if recorded is not None and abs(recorded - edge_pts) > tol:
                reasons.append("edge_inconsistent")
                break
        recorded_ev = _num(v.get("ev_value"))
        if recorded_ev is not None and \
                abs(recorded_ev - ev * 100.0) > tol:
            reasons.append("ev_inconsistent")
    recomputed = _prob(v.get("recomputed_prob"))
    if recomputed is not None and p is not None and abs(
            recomputed - p) * 100.0 > \
            t["quarantine_rederivation_tolerance_points"]:
        reasons.append("rederivation_mismatch")
    quarantined = bool(reasons)
    publishable = (not quarantined) or (
        audit_disposition(v)["status"] == "ok"
        and v.get("manual_review_approved") is True)
    return {"quarantined": quarantined, "reasons": reasons,
            "publishable": publishable,
            "requires": ["fresh_audit", "manual_review"]
            if quarantined else []}


def _is_under_or_gg_no(leg):
    # Outcome based, not market name based: an Over leg in an
    # Over/Under market is allowed. The text classifier in
    # safety_gates flags the market name itself, so it cannot
    # judge legs here.
    outcome = str(leg.get("outcome") or "").strip().lower()
    market = str(leg.get("market") or "").strip().lower()
    if outcome.startswith("under"):
        return True
    gg_market = "gg" in market or "both teams" in market or \
        "btts" in market
    return outcome in ("gg no", "btts no") or \
        (gg_market and outcome == "no")


def _lb_ev(leg):
    try:
        import leg_parity
        value = leg_parity.push_corrected_lb_ev(leg)
        if value is not None:
            return value
    except Exception:
        pass
    lb = _num(leg.get("lb_ev"))
    if lb is None:
        return None
    return lb + (_prob(leg.get("p_push")) or 0.0)


def slip_leg_violations(category, leg, verdict=None, cfg=None):
    """Threshold violations for one slip leg. Empty means clean
    for that category. Lottery admits below-floor legs, never
    audit, quarantine, Under or GG-No failures."""
    t = (cfg or load_config())["thresholds"]
    out = []
    source = leg if _audit_labels(leg) else (verdict or leg)
    disp = audit_disposition(source)
    if disp["status"] != "ok":
        out.extend(disp["reasons"])
    if not quarantine_check(leg, cfg)["publishable"]:
        out.append("quarantined")
    if _is_under_or_gg_no(leg):
        out.append("under_or_gg_no")
    conf = _leg_probability(leg)
    implied = _prob(leg.get("implied_prob"))
    if conf is not None and implied is not None and abs(
            conf - implied) * 100.0 > t["coherence_max_points"]:
        out.append("coherence_gap")
    bound = _num(leg.get("bound_odds"))
    odds = _num(leg.get("odds"))
    if bound is not None and odds:
        drift = abs(bound - odds) / odds
        # Exactly 25.0 percent passes flagged. Above drops,
        # unless drift is favourable (bound odds higher) and
        # the category band still passes at the bound price.
        if drift > t["bind_drift_max_fraction"] + 1e-12:
            favourable = bound > odds
            band_ok = False
            if favourable:
                probe = dict(leg)
                try:
                    import leg_parity
                    leg_parity.ensure_lb_fields(probe, odds=bound)
                except Exception:
                    pass
                lb = _lb_ev(probe)
                band_ok = str(category or "").lower() in \
                    LOTTERY_CATEGORIES or (
                        lb is not None
                        and lb >= t["clean_lb_ev_floor"])
            if not band_ok:
                out.append("bind_drift")
    if str(category or "").lower() not in LOTTERY_CATEGORIES:
        lb = _lb_ev(leg)
        if lb is None or lb < t["clean_lb_ev_floor"]:
            out.append("below_clean_lb_ev_floor")
    return list(dict.fromkeys(out))


def _parse_time(value):
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(
        tzinfo=timezone.utc)


def _slips(board):
    slips = board.get("slips") or {}
    if isinstance(slips, dict):
        return [(name, (slip or {}).get("legs") or [])
                for name, slip in slips.items()]
    return [(str(slip.get("category") or slip.get("name") or i),
             slip.get("legs") or [])
            for i, slip in enumerate(slips)]


def release_gate(board, cfg=None):
    """Run every release check. On failure the result carries a
    WITHHELD page naming each failing check and its failures."""
    cfg = cfg or load_config()
    t = cfg["thresholds"]
    cards = board.get("cards") or board.get("verdicts") or []
    by_id = {str(c.get("eventId") or ""): c for c in cards}
    booking = _parse_time(board.get("booking_time")
                          or board.get("generated_at"))
    checks = {name: [] for name in (
        "reconciliation", "cutoff", "freshness",
        "audit_completeness",
        "zero_threshold_violating_slip_legs")}
    drift_flags, quarantined = [], []
    for category, legs in _slips(board):
        cap = (t.get("category_max_legs") or {}).get(
            str(category).lower())
        if cap is not None and len(legs) > cap:
            checks["zero_threshold_violating_slip_legs"].append(
                "%s has %d legs, category maximum is %d"
                % (category, len(legs), cap))
        if len(legs) > t["max_legs_per_slip"]:
            checks["zero_threshold_violating_slip_legs"].append(
                "%s has %d legs, maximum is %d"
                % (category, len(legs), t["max_legs_per_slip"]))
        for leg in legs:
            card = by_id.get(str(leg.get("eventId") or ""))
            label = "%s %s" % (category, leg_identity(leg)[3])
            if card is None:
                checks["reconciliation"].append(
                    label + ": no matching card")
            else:
                for reason in reconcile_leg(card, leg):
                    checks["reconciliation"].append(
                        label + ": " + reason)
                if _audit_labels(card) and _audit_stale(card):
                    checks["reconciliation"].append(
                        label + ": verifier audit is stale")
            kickoff = _parse_time(leg.get("kickoff_wat")
                                  or leg.get("kickoff_utc")
                                  or (card or {}).get("kickoff_wat"))
            if booking is None or kickoff is None or kickoff <= \
                    booking + timedelta(
                        minutes=t["bookable_buffer_minutes"]):
                checks["cutoff"].append(
                    label + ": kickoff inside bookable buffer")
            age = _num(leg.get("odds_age_hours"))
            if age is None and card is not None:
                age = _num(card.get("odds_age_hours"))
            repriced = leg.get("repriced_at_booking") or \
                leg.get("repriced")
            if age is not None and age > \
                    t["odds_age_slip_reprice_hours"] and not repriced:
                checks["freshness"].append(
                    label + ": odds over 4 hours old, no reprice")
            disp = audit_disposition(
                leg if _audit_labels(leg) else (card or leg))
            if disp["status"] != "ok":
                checks["audit_completeness"].append(
                    label + ": " + ", ".join(disp["reasons"]))
            for reason in slip_leg_violations(
                    category, leg, verdict=card, cfg=cfg):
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
        if str(card.get("verdict") or "").upper() == "SELECTION" \
                and audit_disposition(card)["status"] == "hard_block":
            checks["audit_completeness"].append(
                "%s: hard-blocked selection on board"
                % leg_identity(card)[3])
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
                "reconciliation":
                    result_checks["reconciliation"]["passed"],
                "cutoff": result_checks["cutoff"]["passed"],
                "freshness": result_checks["freshness"]["passed"],
                "audit_completeness":
                    result_checks["audit_completeness"]["passed"],
                "threshold_violations": result_checks[
                    "zero_threshold_violating_slip_legs"]["passed"]},
            "diagnostics": {
                "quarantined": quarantined,
                "bind_drift_flags": drift_flags,
                "exclusions": [f for c in result_checks.values()
                               for f in c["failures"]],
                "counts": {"cards": len(cards),
                           "slips": len(_slips(board)),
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
                       **audit_fields(c, now)) for c in cards],
        "diagnostics": gate["diagnostics"],
        "metrics": calibration_metrics(picks) if picks else None,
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
    try:
        import calibration_gate
        brier, log_loss = calibration_gate.mean_scores(
            [p for p, _y in pairs], [y for _p, y in pairs])
    except Exception:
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


def calibration_metrics(picks):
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
    return {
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


def write_metrics_artifact(picks, path):
    metrics = calibration_metrics(picks)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(metrics, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    return metrics
