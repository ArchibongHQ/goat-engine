#!/usr/bin/env python3
"""Results-tally panel for GOAT AI boards (ORACLE import item 5b).

Thin adapter over ORACLE `tools/settlement/panel.py`, copied VERBATIM
into oracle_panel.py in this directory (HEAD 184ce80d). The ORACLE module
is DISPLAY ONLY: nothing in it changes a weight, a gate or a threshold.
This adapter converts GOAT AI scoring rows (from scoring.py) into the
ledger vocabulary oracle_panel reads and re-exports its Brier / log-loss
/ Brier-skill arithmetic.

PRIMARY GATE METRIC (D15, Phase 1, 3 Dec 2026 — Wheatcroft 2019,
arXiv:1908.08980, Q1): LOG-LOSS (the ignorance score). Log-loss decides
whether a candidate model beats the market, whether a calibration map
ships, and whether a weight changes. Brier stays as the co-required
check for calibration-map shipping (calibration_gate.dual_score_gate
requires BOTH Brier and log-loss to improve — Foster & Hart 2026:
a Brier-only win does not guarantee a log-loss win). RPS is demoted to
a REPORTING SECONDARY, kept for cross-paper comparison only (the
literature reports it; the P4 benchmark band is stated in RPS) — it
decides nothing. ``headline_metrics`` below prints log-loss first.

RPS TARGETS KEPT (D15 rule): no RPS target is deleted until a backtest
on GOAT AI's own picks confirms log-loss separates the engine from a
placebo better than RPS does (Q1's "What it needs"). Only 1 scored day
exists, so that backtest CANNOT run yet — ``discrimination_backtest``
returns "insufficient_data" with the TODO below min_n=300, and the RPS
targets in significance_gate.py stay, with the TODO recorded. See
PATCHES.md.

GOAT AI ADAPTATIONS:
  * `fair` is the raw implied probability of the price actually taken
    (1/odds), NOT a de-vigged fair -- a pick row carries only its own
    odds, not the full 1X2 ladder, so the market bar is "the price we
    took". Beating it is the honest bar. (ORACLE's panel uses the
    de-vigged fair; the difference is documented here and in the
    evidence doc, and the calibration loop never mixes the two.)
  * `p` is the signed claimed probability fraction only, present,
    valid, unconditional-win, engine-claimed, exact identity. Raw
    probability, verdict confidence, band midpoint, fair price, and
    p_ship never substitute. Pushes and half results (P/V/U) are
    excluded from the
    probability scores exactly as in ORACLE (p is the NO-PUSH
    conditional win probability); ROI uses every settled row.
  * MIN_SHOW_N stays 20 (a per-family hit rate below n=20 shows "too
    few"). MIN_REWEIGHT_N is 300 for GOAT AI -- the significance gate
    from the ORACLE import review (minN 300 blocks any weight move;
    ~263 scored rows at the 2 Dec 06:30 review are measurement-only).
    The panel still never acts on it; it is a flag a human reads.
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_panel as op
import claimed_probability as _claimed_probability

# D15 gate-metric constants (Q1, Wheatcroft 2019, arXiv:1908.08980).
PRIMARY_GATE_METRIC = "log_loss"
PRIMARY_GATE_METRIC_NAME = "log-loss (ignorance score)"
SECONDARY_GATE_METRIC = "brier"
SECONDARY_GATE_METRIC_NAME = "Brier score (co-required for map shipping)"
REPORTING_METRIC = "rps"
REPORTING_METRIC_NAME = "RPS (reporting secondary only — decides nothing)"
GATE_METRIC_MIN_N = 300  # same bar as MIN_REWEIGHT_N / the RPS gate
GATE_METRIC_SEED = 7

# Re-export ORACLE's verbatim arithmetic (single source of truth).
brier = op.brier
log_loss = op.log_loss
hit_rate_label = op.hit_rate_label
calibration_block = op.calibration_block
clv_block = op.clv_block
weekly_headline = op.weekly_headline
counts = op.counts
singles_phrase = op.singles_phrase

MIN_SHOW_N = 20
#: Below this many decisive rows no weight may ever be changed on the
#: evidence (GOAT AI significance gate, import review minN 300).
MIN_REWEIGHT_N = 300


def _pick_claimed_state(pick):
    identity = {
        "event_id": pick.get("eventId") or pick.get("event_id"),
        "market": pick.get("market"),
        "outcome": pick.get("outcome"),
    }
    if "specifier" in pick:
        identity["specifier"] = pick.get("specifier")
    engine = pick.get("chosen_engine")
    if engine is None and isinstance(pick.get("arbiter"), dict):
        engine = pick["arbiter"].get("chosen_engine")
    label = _claimed_probability.stale_reason_label(
        pick.get("claimed_probability_stale_reason"))
    if label is not None:
        # Stale wins over top and stamp claims alike, falsy corrupt
        # shapes included. No claim object travels, so p and
        # p_ship print null and no claim metadata echoes.
        return None, identity, engine, "missing", label
    obj = pick.get("claimed_probability")
    if not isinstance(obj, dict):
        stamp = pick.get("arbiter")
        if isinstance(stamp, dict):
            obj = stamp.get("claimed_probability")
    status, reason = _claimed_probability.validate_claimed_probability(
        obj if isinstance(obj, dict) else None, identity, engine)
    return obj, identity, engine, status, reason


def _market_odds_state(odds):
    """Classify a taken price for the market denominator.

    Only a finite int or float price strictly above 1, boolean
    excluded, is a usable market price. None (absent or
    explicit) is missing. Everything else stated, including
    zero, 1.0, below 1, negative, boolean, string, Decimal,
    Fraction, and non-finite shapes, is invalid and refused by
    name. A huge integer beyond float range is invalid by the
    same name. This never raises and never coerces a string
    price into a number.
    """
    if odds is None:
        return "missing"
    if isinstance(odds, bool) or not isinstance(odds, (int, float)):
        return "invalid"
    try:
        finite = math.isfinite(odds)
    except OverflowError:
        # Huge integer price: converting it to float overflows.
        # It is a corrupt stated price, invalid by name, and the
        # fair conversion below never sees it.
        return "invalid"
    if not finite or odds <= 1.0:
        return "invalid"
    return "valid"


def ledger_row_for_pick(pick):
    """One oracle_panel ledger row from one scoring pick row.

    p comes only from a present, valid, unconditional-win,
    engine-claimed signed fraction on exact identity. No p_ship
    key is ever set, so imported arithmetic cannot fall back to
    a substitute. fair stays raw implied 1/odds, labelled as
    such in the block, never de-vigged and never the claim.
    """
    grade = pick.get("grade") or {}
    letter = grade.get("outcome")
    odds = pick.get("odds")
    clv = pick.get("clv") or {}
    obj, identity, engine, status, reason = _pick_claimed_state(pick)
    present = status == "present"
    market_state = _market_odds_state(odds)
    return {
        "date": pick.get("date"),
        "eventId": pick.get("eventId"),
        "result": letter if letter in ("W", "L", "P", "V", "U") else None,
        "p": float(obj["probability_fraction"]) if present else None,
        # fair exists only for a valid taken price. A missing or
        # invalid price prints fair None and its named state, so
        # imported arithmetic can never score a nonsense market
        # value and a string price can never raise here.
        "fair": (1.0 / float(odds)) if market_state == "valid" else None,
        "odds": odds,
        "market_odds_state": market_state,
        "pnl": grade.get("profit_units"),
        "closing_odds": clv.get("closing_odds") if clv.get("clv") == "available" else None,
        "clv": clv.get("clv_linear") if clv.get("clv") == "available" else None,
        "clv_suspect": (clv.get("clv") == "available" and not clv.get("usable", True)),
        "family": pick.get("market_family"),
        "claimed_probability_status": status,
        "claimed_probability_reason": reason,
        "claimed_probability_scale": obj.get("scale")
        if isinstance(obj, dict) else None,
        "claimed_probability_basis": obj.get("basis")
        if isinstance(obj, dict) else None,
        "claimed_probability_source": obj.get("probability_source")
        if isinstance(obj, dict) else None,
        "claimed_probability_sha256": obj.get(
            "claimed_probability_sha256")
        if isinstance(obj, dict) else None,
        "claimed_identity": identity,
        "chosen_engine": engine,
        "claimed_denominator_included": letter in ("W", "L"),
    }


def _claimed_summary_for_picks(picks):
    rows = []
    for pick in picks or []:
        letter = (pick.get("grade") or {}).get("outcome")
        result = {"W": "won", "L": "lost"}.get(letter, "pending")
        obj, identity, engine, status, reason = _pick_claimed_state(
            pick)
        row = dict(identity)
        row["event_id"] = identity["event_id"] or ""
        row.update({
            "chosen_engine": engine,
            "result": result,
            "verdict_confidence_pct": pick.get(
                "goat_coherence_confidence_pct",
                pick.get("verdict_confidence_pct")),
        })
        if isinstance(obj, dict):
            row["claimed_probability"] = obj
        rows.append(row)
    try:
        return _claimed_probability.summarise_claimed(rows)
    except ValueError as exc:
        # Duplicate identity stops the headline. Counts say what
        # was seen, recomputed row by row. No subset mean prints
        # from an ambiguous join.
        denominator = present = missing = invalid = conflicts = 0
        for r in rows:
            if r["result"] not in ("won", "lost"):
                continue
            denominator += 1
            obj = r.get("claimed_probability")
            status, _reason = (
                _claimed_probability.validate_claimed_probability(
                    obj if isinstance(obj, dict) else None, r,
                    r.get("chosen_engine")))
            if status == "present":
                present += 1
                verdict_pct = r.get("verdict_confidence_pct")
                if isinstance(verdict_pct, (int, float)) and \
                        _claimed_probability.conflict_disclosure(
                            obj["confidence_pct"], verdict_pct)["conflict"]:
                    conflicts += 1
            elif status == "missing":
                missing += 1
            else:
                invalid += 1
        return {"denominator": denominator, "present": present,
                "missing": missing, "invalid": invalid,
                "excluded": len(rows) - denominator,
                "conflict_count": conflicts,
                "scale": "fraction_0_to_1" if present else None,
                "substitutes_refused": [],
                "mean_claimed_fraction": None,
                "mean_claimed_present_subset_fraction": None,
                "mean_claimed_present_subset_n": 0,
                "mean_claimed_present_subset_label":
                    "stopped duplicate identity, no subset mean",
                "gap": None,
                "brier": None, "brier_status": "stopped",
                "log_loss": None, "log_loss_status": "stopped",
                "stopped_reason": str(exc)}


def calibration_block_for_picks(picks):
    """Brier / log-loss of signed claimed p vs the taken price.

    The denominator is pre-counted before imported arithmetic
    runs, because that arithmetic drops unusable rows silently.
    Partial or stopped claimed state prints headline Brier and
    log loss null, and so does a partial market denominator: a
    decisive present-claim row whose taken price is missing or
    not a finite number above 1 nulls the headline by name with
    market valid, missing, and invalid counts. The present and
    valid-price subset may print only in labelled diagnostic
    fields beside its own count and the denominator. A complete
    denominator names itself complete with no subset mean.
    Empty denominator prints null, never zero. Imported Oracle
    arithmetic in oracle_panel.py is untouched.
    """
    picks = list(picks or [])
    claimed = _claimed_summary_for_picks(picks)
    # Card corroboration is wired, not shadow proof. A printed
    # card pair must match the signed claim. No card pair prints
    # the named card_absent limit beside the headline.
    _card_checked = _card_absent = 0
    _card_status, _card_reason = "absent", "card_absent"
    for _pick in picks:
        if (_pick.get("grade") or {}).get("outcome") not in ("W", "L"):
            continue
        _obj, _identity, _engine, _status, _reason = \
            _pick_claimed_state(_pick)
        if _status != "present":
            continue
        _card = None
        if "confidence_pct" in _pick or "confidence_fraction" in _pick:
            _card = {"confidence_pct": _pick.get("confidence_pct"),
                     "confidence_fraction":
                         _pick.get("confidence_fraction")}
        _cstatus, _creason = _claimed_probability.card_corroboration(
            _obj, _card)
        if _cstatus == "present":
            _card_checked += 1
        elif _cstatus == "absent":
            _card_absent += 1
        else:
            _card_status, _card_reason = "invalid", _creason
            break
    else:
        if _card_checked and not _card_absent:
            _card_status, _card_reason = "present", None
    card_corroboration = {
        "status": _card_status, "reason": _card_reason,
        "checked": _card_checked, "absent": _card_absent,
        "limit": "card_absent" if _card_status == "absent" else None}
    if _card_status == "invalid" and \
            claimed.get("brier_status") == "complete":
        claimed = dict(claimed)
        claimed["brier"] = None
        claimed["log_loss"] = None
        claimed["gap"] = None
        claimed["brier_status"] = "stopped"
        claimed["log_loss_status"] = "stopped"
        claimed["stopped_reason"] = _card_reason
    rows = [ledger_row_for_pick(p) for p in picks]
    present_rows = [r for r in rows
                    if r["claimed_denominator_included"]
                    and r["claimed_probability_status"] == "present"]
    # The market price is part of the headline denominator, pre-
    # counted over the decisive present-claim rows the headline
    # would score. Imported arithmetic drops fair-None rows
    # silently, so without this count one missing price in four
    # printed a three-row subset as a complete headline over
    # four. Equations: market valid + missing + invalid equals
    # claimed present; claimed present + missing + invalid equals
    # the claimed denominator, which is n. Excluded push, void,
    # and half rows never enter either count.
    market_valid = sum(1 for r in present_rows
                       if r["market_odds_state"] == "valid")
    market_missing = sum(1 for r in present_rows
                         if r["market_odds_state"] == "missing")
    market_invalid = sum(1 for r in present_rows
                         if r["market_odds_state"] == "invalid")
    if not present_rows:
        market_status, market_reason = "not_applicable", None
    elif market_valid == len(present_rows):
        market_status, market_reason = "complete", None
    else:
        market_status = "partial"
        market_reason = (
            "market_odds_missing_or_invalid"
            if market_missing and market_invalid
            else "market_odds_missing" if market_missing
            else "market_odds_invalid")
    # The diagnostic subset is exactly the rows imported
    # arithmetic can score: present claim and valid taken price.
    # Its count is its own, never the claimed present count.
    subset_rows = [r for r in present_rows
                   if r["market_odds_state"] == "valid"]
    subset = op.calibration_block(subset_rows) if subset_rows else {
        "brier_oracle": None, "brier_market": None,
        "brier_skill": None, "logloss_oracle": None,
        "logloss_market": None, "logloss_skill": None,
        "claimed_edge": None, "realised_edge": None,
        "edge_gap": None, "verdict": "no settled rows"}
    headline_complete = (
        claimed["brier_status"] == "complete"
        and market_status == "complete")
    # Outer statuses are truthful about the headline, not only
    # about the claim: claimed complete beside a partial market
    # denominator is partial. The nested claimed summary keeps
    # its own claimed-only status.
    outer_status = (
        claimed["brier_status"]
        if claimed["brier_status"] != "complete"
        else "complete" if headline_complete else "partial")
    block = dict(subset)
    if headline_complete:
        block["brier_present_subset_mean"] = None
        block["logloss_present_subset_mean"] = None
        block["brier_market_present_subset_mean"] = None
        block["present_subset_n"] = 0
        block["present_subset_label"] = (
            "complete denominator, no subset mean")
    else:
        for key in ("brier_oracle", "brier_market", "brier_skill",
                    "logloss_oracle", "logloss_market",
                    "logloss_skill", "claimed_edge", "realised_edge",
                    "edge_gap"):
            if key in block:
                block[key] = None
        if claimed.get("stopped_reason") == \
                "claimed_probability_duplicate_identity":
            block["brier_present_subset_mean"] = None
            block["logloss_present_subset_mean"] = None
            block["brier_market_present_subset_mean"] = None
            block["present_subset_n"] = 0
            block["present_subset_label"] = (
                "stopped duplicate identity, no subset mean")
        else:
            block["brier_present_subset_mean"] = subset.get(
                "brier_oracle")
            block["logloss_present_subset_mean"] = subset.get(
                "logloss_oracle")
            block["brier_market_present_subset_mean"] = subset.get(
                "brier_market")
            block["present_subset_n"] = len(subset_rows)
            # The diagnostic label names the state that nulled
            # the headline, claimed state first, then the market
            # denominator. An empty denominator is not a partial
            # subset, and a stopped state is not partial.
            block["present_subset_label"] = (
                "empty denominator, no subset mean"
                if claimed["brier_status"] == "not_applicable"
                else "stopped claimed state, subset diagnostic "
                     "only, not headline"
                if claimed["brier_status"] == "stopped"
                else "partial subset diagnostic only, not headline"
                if claimed["brier_status"] == "partial"
                else "market odds incomplete, subset diagnostic "
                     "only, not headline")
    block["n"] = claimed["denominator"]
    block["card_corroboration"] = card_corroboration
    block["claimed"] = claimed
    block["claimed_denominator"] = claimed["denominator"]
    block["claimed_present"] = claimed["present"]
    block["claimed_missing"] = claimed["missing"]
    block["claimed_invalid"] = claimed["invalid"]
    block["claimed_excluded"] = claimed["excluded"]
    block["claimed_conflict_count"] = claimed["conflict_count"]
    block["market_denominator"] = len(present_rows)
    block["market_valid"] = market_valid
    block["market_missing"] = market_missing
    block["market_invalid"] = market_invalid
    block["market_status"] = market_status
    block["market_reason"] = market_reason
    block["brier_status"] = outer_status
    block["log_loss_status"] = outer_status
    block["thresholds"] = {"min_show_n": MIN_SHOW_N,
                           "min_reweight_n": MIN_REWEIGHT_N,
                           "note": "display only - nothing is re-weighted automatically; "
                                   "weight moves need n >= 300 decisive rows"}
    block["fair_definition"] = ("raw implied probability of the price taken "
                                "(1/odds), not a de-vigged fair -- a pick row "
                                "carries only its own odds")
    if block.get("verdict"):
        block["verdict"] = block["verdict"].replace("ORACLE", "GOAT AI")
    if outer_status != "complete":
        block["verdict"] = (
            "calibration %s: claimed present %s of denominator %s, "
            "missing %s, invalid %s, excluded %s; market odds "
            "valid %s of present %s, missing %s, invalid %s. "
            "Headline Brier and log loss are null, never a "
            "subset mean."
            % (outer_status, claimed["present"],
               claimed["denominator"], claimed["missing"],
               claimed["invalid"], claimed["excluded"],
               market_valid, len(present_rows), market_missing,
               market_invalid))
    return block


def brier_skill_for_picks(picks):
    """(brier, brier_market, brier_skill, n) for a list of pick rows."""
    block = calibration_block_for_picks(picks)
    return (block.get("brier_oracle"), block.get("brier_market"),
            block.get("brier_skill"), block.get("n"))


# ── D15: log-loss as the primary gate metric (Q1) ────────────────────
# Wheatcroft 2019 (arXiv:1908.08980): in two football-forecasting
# simulation experiments the ignorance (log) score outperforms both RPS
# and Brier at identifying the better forecaster; RPS's
# distance-sensitivity adds nothing to the aims of using a scoring rule.
# The P1 pool-weight test already uses log-loss, so D15 aligns the gate,
# the calibration fit and the model comparison on one metric instead of
# three. Discrimination is not calibration: the reliability term (the P5
# triptych) still needs its own report, and a model can win on log-loss
# while being badly calibrated.

def rps_1x2(probs, outcome):
    """Ranked Probability Score for one 1X2 forecast — REPORTING ONLY.

    ``probs``: (p_home, p_draw, p_away); ``outcome``: "home"/"draw"/
    "away". RPS = mean over the two cumulative thresholds of (cum_p -
    cum_actual)^2. Lower is better. Kept for cross-paper comparison
    (the literature reports RPS; the P4 band 0.1925–0.21 is stated in
    RPS). It DECIDES nothing under D15 — do not gate on it. (Same
    arithmetic as significance_gate.rps; duplicated here so this module
    stays independent of the gate module.)
    """
    outcomes = ("home", "draw", "away")
    if outcome not in outcomes:
        raise ValueError("rps_1x2: unknown outcome %r" % (outcome,))
    p = [float(x) for x in probs]
    if len(p) != 3 or abs(sum(p) - 1.0) > 0.02:
        raise ValueError("rps_1x2: probs must be a 1X2 triple, got %r" % (probs,))
    actual = [1.0 if o == outcome else 0.0 for o in outcomes]
    cum_p = [sum(p[:i + 1]) for i in range(3)]
    cum_a = [sum(actual[:i + 1]) for i in range(3)]
    return sum((cp - ca) ** 2 for cp, ca in zip(cum_p, cum_a)) / 2.0


def _clip(p, eps=1e-12):
    return min(max(float(p), eps), 1.0 - eps)


def logloss_1x2(probs, outcome):
    """Log-loss (ignorance score, nats) for one 1X2 forecast — PRIMARY.

    ``probs``: (p_home, p_draw, p_away); ``outcome``: "home"/"draw"/
    "away". Lower is better. The primary gate metric (D15/Q1).
    """
    outcomes = ("home", "draw", "away")
    if outcome not in outcomes:
        raise ValueError("logloss_1x2: unknown outcome %r" % (outcome,))
    p = [float(x) for x in probs]
    if len(p) != 3:
        raise ValueError("logloss_1x2: probs must be a 1X2 triple, got %r" % (probs,))
    return -math.log(_clip(p[outcomes.index(outcome)]))


def headline_metrics(picks):
    """06:30 review headline numbers, log-loss first (D15).

    Wraps ``calibration_block_for_picks`` and re-orders the headline:
    log-loss (ours vs market) is the PRIMARY gate metric; Brier is the
    co-required secondary; RPS is not computable from pick rows (no 1X2
    triple on a pick row) and is reported as None with the reason.
    Returns the calibration block plus {"primary_metric": "log_loss",
    "headline": {"logloss_ours", "logloss_market", "logloss_skill",
    "brier_ours", "brier_market", "brier_skill", "rps": None,
    "rps_note": ...}, "n"}. Display only — nothing here changes a
    weight, a gate or a threshold.
    """
    block = calibration_block_for_picks(picks)
    l_o, l_m = block.get("logloss_oracle"), block.get("logloss_market")
    b_o, b_m = block.get("brier_oracle"), block.get("brier_market")
    logloss_skill = (1.0 - l_o / l_m) if (l_o is not None and l_m) else None
    block["primary_metric"] = PRIMARY_GATE_METRIC
    block["primary_metric_name"] = PRIMARY_GATE_METRIC_NAME
    block["secondary_metric"] = SECONDARY_GATE_METRIC
    block["reporting_metric"] = REPORTING_METRIC
    block["headline"] = {
        "logloss_ours": l_o, "logloss_market": l_m,
        "logloss_skill": (round(logloss_skill, 4)
                          if logloss_skill is not None else None),
        "brier_ours": b_o, "brier_market": b_m,
        "brier_skill": block.get("brier_skill"),
        "rps": None,
        "rps_note": ("RPS is a reporting secondary (D15): it is not "
                     "computable from pick rows (no 1X2 triple on a pick "
                     "row) and it decides nothing. Use rps_1x2 on scored "
                     "1X2 rows for cross-paper comparison."),
    }
    return block


def logloss_skill_for_picks(picks):
    """(logloss_ours, logloss_market, logloss_skill, n) for pick rows.

    The D15 mirror of ``brier_skill_for_picks`` — log-loss is now the
    primary headline, so it gets the same one-line accessor.
    """
    block = headline_metrics(picks)
    h = block["headline"]
    return (h["logloss_ours"], h["logloss_market"],
            h["logloss_skill"], block.get("n"))


def discrimination_backtest(model_probs, market_probs, placebo_probs,
                            outcomes, min_n=GATE_METRIC_MIN_N,
                            n_bootstrap=1000, seed=GATE_METRIC_SEED):
    """Backtest: does log-loss separate the engine from a placebo better
    than RPS does, on GOAT AI's own picks? (D15/Q1 "What it needs".)

    ``model_probs`` / ``market_probs`` / ``placebo_probs``: parallel
    lists of 1X2 triples; ``outcomes``: parallel "home"/"draw"/"away".
    The placebo is a model known to add nothing (e.g. last season's
    ratings, or the market triple itself). For each metric (log-loss,
    RPS) the separation is the mean score difference (placebo minus
    model — positive = the model beats the placebo), with a paired 95%
    bootstrap CI, standardised by the bootstrap SE so the two metrics
    (different scales) can be compared. Returns {"status", "n",
    "min_n", "logloss": {...}, "rps": {...}, "verdict", "todo"}.

    Below min_n the backtest CANNOT run — status "insufficient_data",
    no separation is claimed, and the TODO is explicit: RPS targets
    MUST NOT be deleted until this backtest runs at n >= min_n. Only 1
    scored day exists today, so "insufficient_data" is the expected
    live outcome, recorded honestly — not a failure.
    """
    n = len(outcomes)
    result = {"backtest": ("D15 discrimination backtest — log-loss vs RPS "
                           "(Wheatcroft 2019, arXiv:1908.08980)"),
              "status": "ok", "n": n, "min_n": min_n,
              "logloss": {}, "rps": {}, "verdict": "",
              "todo": None}
    if n < min_n:
        result["status"] = "insufficient_data"
        result["verdict"] = (
            "Backtest cannot run yet: n=%d < min_n=%d scored 1X2 rows. "
            "No claim is made about log-loss vs RPS on GOAT AI's own "
            "picks." % (n, min_n))
        result["todo"] = (
            "TODO (D15): do NOT delete any RPS target until this backtest "
            "runs at n >= %d and confirms log-loss separates the engine "
            "from a placebo better than RPS does. RPS targets in "
            "significance_gate.py stay until then (see PATCHES.md)." % min_n)
        return result
    if not (len(model_probs) == len(market_probs) == len(placebo_probs) == n):
        result["status"] = "refused"
        result["verdict"] = "REFUSED — model/market/placebo/outcome lists mismatch."
        return result

    def _sep(score_fn):
        diffs = [score_fn(pb, o) - score_fn(mo, o)
                 for mo, pb, o in zip(model_probs, placebo_probs, outcomes)]
        mean = sum(diffs) / n
        rng = random.Random(seed)
        means = []
        for _ in range(n_bootstrap):
            means.append(sum(diffs[rng.randrange(n)] for _ in range(n)) / n)
        means.sort()
        lo = means[int(n_bootstrap * 0.025)]
        hi = means[min(int(n_bootstrap * 0.975), n_bootstrap - 1)]
        var = sum((d - mean) ** 2 for d in diffs) / (n - 1) if n > 1 else 0.0
        se = math.sqrt(var / n) if var > 0 else 0.0
        return {"mean_separation": round(mean, 6),
                "ci95": [round(lo, 6), round(hi, 6)],
                "ci_excludes_zero": bool(lo > 0),
                "standardised_separation": (round(mean / se, 4)
                                            if se > 0 else None)}

    result["logloss"] = _sep(logloss_1x2)
    result["rps"] = _sep(rps_1x2)
    ll, rp = result["logloss"], result["rps"]
    if ll["standardised_separation"] is not None and rp["standardised_separation"] is not None:
        if ll["standardised_separation"] > rp["standardised_separation"]:
            result["verdict"] = (
                "CONFIRMED on GOAT AI's own picks (n=%d): log-loss "
                "separates the engine from the placebo better than RPS "
                "(standardised separation %.2f vs %.2f). RPS targets may "
                "now be deleted, by human decision." % (
                    n, ll["standardised_separation"],
                    rp["standardised_separation"]))
        else:
            result["verdict"] = (
                "NOT CONFIRMED on GOAT AI's own picks (n=%d): RPS "
                "separates at least as well as log-loss (standardised "
                "%.2f vs %.2f). RPS targets STAY; Wheatcroft's claim "
                "does not reproduce here — record the negative result." % (
                    n, rp["standardised_separation"],
                    ll["standardised_separation"]))
    else:
        result["verdict"] = (
            "Inconclusive: zero bootstrap SE on at least one metric "
            "(degenerate separation). RPS targets stay.")
    return result


# ── D21: predictability trend (Q12) ───────────────────────────────────
# Maimone & Yasseri 2019 (arXiv:1908.08991): over 26 years in 11 major
# leagues, football has become more predictable — games more predictable,
# inequality between teams up, home advantage vanishing. The review
# therefore reports a ROLLING predictability trend (Q12's "What it would
# change"): the hit rate of the market-implied favourite over a trailing
# window, beside the market's own mean log-loss on the same window.
# Two caveats, printed on every report: (1) "more predictable" is NOT
# "more edge" — predictability rising means strong teams win more, which
# the market already prices; if anything it means LESS edge is available.
# (2) The paper covers 11 MAJOR leagues only — do not extrapolate the
# trend to Bookie's lower leagues. The trend is a regime-drift
# premise for the rolling re-fit (learning.rolling_windows), not a
# selection input: it never changes a pick.

def predictability_trend(triple_rows, window_days=30, step_days=7,
                         min_n=100):
    """Rolling predictability trend over scored 1X2 rows (D21/Q12).

    ``triple_rows``: dicts with "date" (ISO), "market_probs"
    (p_home, p_draw, p_away — the de-vigged market fair triple) and
    "outcome" ("home"/"draw"/"away"). Windows are the trailing windows
    from learning.rolling_windows (imported lazily so this module stays
    importable without learning.py). Per window: n, the market-favourite
    hit rate (fraction of rows where the highest-probability market
    outcome was the realised one; ties count as no favourite and are
    reported), the market mean log-loss, and the mean favourite
    probability (how strong the favourites were). Windows below min_n
    report "measurement_only". Returns {"windows": [...],
    "trend": {"first_window_favourite_hit_rate",
    "last_window_favourite_hit_rate", "delta_pts", "direction",
    "note": ...}, "caveats": [...]}. Rows without a usable triple or
    outcome are counted as skipped, never scored.
    """
    try:
        import learning as _learning
        _windows = _learning.rolling_windows
    except Exception:
        _windows = None
    dates = [str((r or {}).get("date") or "")[:10] for r in (triple_rows or [])
             if (r or {}).get("date")]
    if _windows is None:
        # Fallback: a single window over the whole span (no learning.py).
        windows = ([{"window_start": min(dates), "window_end": max(dates),
                     "window_days": window_days, "label": "current"}]
                   if dates else [])
    else:
        windows = _windows(dates, window_days=window_days, step_days=step_days)
    out = []
    skipped = 0
    for w in windows:
        fav_hits = fav_n = tie_n = 0
        ll_total = ll_n = 0
        fav_p_sum = 0.0
        n = 0
        for r in triple_rows or []:
            d = str((r or {}).get("date") or "")[:10]
            if not (w["window_start"] <= d <= w["window_end"]):
                continue
            probs = (r or {}).get("market_probs")
            outcome = (r or {}).get("outcome")
            try:
                p = [float(x) for x in probs]
                if len(p) != 3 or abs(sum(p) - 1.0) > 0.02:
                    raise ValueError("bad triple")
                oi = ("home", "draw", "away").index(outcome)
            except (TypeError, ValueError):
                skipped += 1
                continue
            n += 1
            fav = max(range(3), key=lambda i: p[i])
            if sum(1 for x in p if x == p[fav]) > 1:
                tie_n += 1
            else:
                fav_n += 1
                if fav == oi:
                    fav_hits += 1
            fav_p_sum += p[fav]
            ll_total += logloss_1x2(p, outcome)
            ll_n += 1
        out.append({
            "window_start": w["window_start"], "window_end": w["window_end"],
            "label": w.get("label", ""),
            "n": n,
            "favourite_hit_rate": (round(fav_hits / fav_n, 4)
                                   if fav_n else None),
            "favourite_n": fav_n, "favourite_hits": fav_hits,
            "favourite_ties": tie_n,
            "mean_favourite_probability": (round(fav_p_sum / n, 4)
                                           if n else None),
            "market_mean_logloss": (round(ll_total / ll_n, 4)
                                    if ll_n else None),
            "status": "ok" if n >= min_n else "measurement_only",
        })
    trend = {"first_window_favourite_hit_rate": None,
             "last_window_favourite_hit_rate": None,
             "delta_pts": None, "direction": "not measurable"}
    rated = [w for w in out if w["favourite_hit_rate"] is not None]
    # Windows list newest-first ("current" first); a trend runs oldest
    # -> newest, so the FIRST window is the oldest rated one.
    if len(rated) >= 2:
        first, last = rated[-1]["favourite_hit_rate"], rated[0]["favourite_hit_rate"]
        trend.update({
            "first_window_favourite_hit_rate": first,
            "last_window_favourite_hit_rate": last,
            "delta_pts": round((last - first) * 100.0, 2),
            "direction": ("rising" if last > first else
                          "falling" if last < first else "flat"),
        })
    elif len(rated) == 1:
        trend["first_window_favourite_hit_rate"] = rated[0]["favourite_hit_rate"]
        trend["last_window_favourite_hit_rate"] = rated[0]["favourite_hit_rate"]
        trend["delta_pts"] = 0.0
        trend["direction"] = "single window — no trend yet"
    return {
        "windows": out,
        "rows_skipped": skipped,
        "trend": trend,
        "min_n": min_n,
        "caveats": [
            "Rising predictability is NOT rising edge: strong teams "
            "winning more is already priced by the market; if anything "
            "it means LESS edge is available (Q12).",
            "Maimone & Yasseri cover 11 MAJOR leagues over 26 years — "
            "do not extrapolate this trend to Bookie's lower leagues.",
            "This trend is a regime-drift premise for the rolling re-fit "
            "(D21); it never changes a pick.",
        ],
    }
