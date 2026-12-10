#!/usr/bin/env python3
"""Sharp edge as a second edge input (F5b, Week 2).

Per leg, sharp edge = SportyBet odds / Pinnacle fair odds - 1, used
ALONGSIDE (never replacing) the model calibrated edge:

  * a slip-ranking input -- rank key ``sharp_edge`` in slip_builder
    (Loop-tunable weight, program.md hypothesis, editable surface
    item 2); and
  * a REPORT-ONLY board flag -- a leg whose sharp edge is strongly
    negative is flagged (flag_for_review / flag_reasons, the verdict
    flag pattern), never dropped, excluded, or vetoed.

NO VETO. Dropping a leg on sharp edge would be a new selection gate
(program.md section 1.1 no-gate rule, section 1.11 exception 1) --
a separate Peter decision, to be decided together with D1 after F7.
This module never touches eligibility: slip_builder.eligibility()
does not read sharp_edge, and attach_sharp_edges() only annotates.

Computation -- one function shared, never a second copy:
  * 1X2 legs reuse clv.sharp_clv_for_pick() (the frozen evaluator's
    fair-close computation, extended under the approved section 1.11
    exception 2). The sharp edge IS its linear form:
    sharp_clv_linear = odds / fair_close - 1.
  * Every other mapped family goes through fair_odds_for_leg(), which
    derives the fair price from the SAME Pinnacle 1X2 fair close
    (the close record's own fair trio -- this module never re-de-vigs).

Cross-market mapping (no Pinnacle AH / Goal Line market id is
verified anywhere on disk -- the only other Pinnacle market in the
real Oddspapi payloads is market "1010", a single outcome at a flat
2.10 in two unrelated fixtures, i.e. a feed stub, not a market --
so the mapping runs FROM the Pinnacle 1X2 fair close, not from
Pinnacle AH/Goal Line prices). Where the close record DOES carry a
direct close for the leg's family (F5a contract §0.1/§0.5:
sharp_close["markets"][<family>], same inner shape as the 1X2
close, outcome-keyed fair_odds), the direct close is preferred
over the derived mapping; when it is absent the mapping below
applies, never a break:
  * double_chance / draw_no_bet: exact from the de-vigged 1X2
    probabilities (grading.dc_fair_odds_from_1x2 / dnb_fair_odds --
    the same pattern clv.py uses for the football-data close).
  * totals / asian_totals, asian_handicap, btts, team_totals: fit
    (lambda_home, lambda_away) to the Pinnacle 1X2 fair trio with
    model_core.fit_lambdas_from_1x2 (independent Poisson; the fit's
    own converged gate is load-bearing -- an unconverged fit is
    not_available, never used silently), then price the leg off those
    lambdas with goat_pricing (poisson_over/under, ah_cover_prob).
    Totals lines are half lines only; integer/quarter totals are
    not_available (push handling is a different contract).
    AH fair odds use the EV-correct push formula: outright p_win =
    p_cover - 0.5 * p_push, fair = 1 + (1 - p_win - p_push) / p_win
    (a push refunds the stake, so 1 / p_cover overstates the fair
    price whenever pushes exist; the two agree when p_push = 0).

Coverage is partial by design: at selection time a sharp price exists
only where the live sampling (F5a, at most 7 fixtures/day within the
250/month quota) or the history pull has produced a close. A leg with
no close carries sharp_edge "not_available" -- missing is never zero,
and unmapped legs rank last under the sharp_edge key, never first.

The "strongly negative" threshold is a Loop-tunable parameter, not a
gate: SHARP_EDGE_FLAG_THRESHOLD_PCT = -5.0, proposed to align with
the approved calibrated-edge value floor (-5.0, D-a A2) -- the same
"meaningfully negative" notion, applied to the sharp comparison.
The number is stated here and in the PR; it is not hardcoded
silently, and changing it needs no code change beyond the constant
(the Loop tunes it as a program.md hypothesis).
"""

import math
import re

import clv as _clv
import goat_pricing as _pricing
import grading as _grading
import model_core as _model_core
from closing_odds import family_for_pick as _family_for_pick

# Loop-tunable parameter (see module docstring). A leg whose sharp
# edge is below this (percent) is flagged for review on the board.
SHARP_EDGE_FLAG_THRESHOLD_PCT = -5.0

_NOT_AVAILABLE = "not_available"

# Double Chance outcome spellings -> the DC key grading expects.
_DC_KEYS = {"Home or Draw": "1X", "Home or Away": "12",
            "Draw or Away": "X2", "1X": "1X", "12": "12", "X2": "X2"}

_TOTAL_RE = re.compile(r"total=(-?[\d.]+)")
_HCP_RE = re.compile(r"hcp=(-?[\d.]+)")
_AH_PAREN_RE = re.compile(r"\(([+-]?[\d.]+)\)")


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fair_trio(sharp_close):
    """(fair_odds dict, basis) from a sharp-close record.

    Prefers the record's de-vigged fair trio; falls back to the raw
    close trio, flagged in the basis, never silently.
    """
    if not isinstance(sharp_close, dict):
        return None, None
    fair = sharp_close.get("fair_odds")
    if isinstance(fair, dict) and all(
            _num(fair.get(k)) is not None for k in ("Home", "Draw", "Away")):
        return fair, "fair"
    odds = sharp_close.get("odds")
    if isinstance(odds, dict) and all(
            _num(odds.get(k)) is not None for k in ("Home", "Draw", "Away")):
        return odds, "raw (fair unavailable)"
    return None, None


def _fair_probs(fair_trio):
    """De-vigged 1X2 probabilities from a fair-odds trio."""
    try:
        p_home = 1.0 / float(fair_trio["Home"])
        p_draw = 1.0 / float(fair_trio["Draw"])
        p_away = 1.0 / float(fair_trio["Away"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if not (0.0 < p_home < 1.0 and 0.0 <= p_draw < 1.0
            and 0.0 < p_away < 1.0):
        return None
    if abs((p_home + p_draw + p_away) - 1.0) > 0.01:
        return None
    return p_home, p_draw, p_away


def _fit_lambdas(fair_trio, fit_cache):
    """(lambda_home, lambda_away) fitted to the fair trio, or None.

    fit_cache (dict, keyed by the rounded trio) lets one fixture's fit
    serve every leg on that fixture. An unconverged fit returns None:
    callers must not silently price off it (model_core's own rule).
    """
    key = tuple(round(float(fair_trio[k]), 4)
                for k in ("Home", "Draw", "Away"))
    if fit_cache is not None and key in fit_cache:
        return fit_cache[key]
    try:
        fit = _model_core.fit_lambdas_from_1x2(
            float(fair_trio["Home"]), float(fair_trio["Draw"]),
            float(fair_trio["Away"]))
    except Exception:
        fit = None
    out = None
    if isinstance(fit, dict) and fit.get("converged"):
        out = (fit["lambda_home"], fit["lambda_away"])
    if fit_cache is not None:
        fit_cache[key] = out
    return out


def _line_from_spec_or_outcome(leg, pattern, outcome_re=None):
    """A line (float) from the specifier first, else the outcome."""
    spec = str(leg.get("specifier") or "")
    m = pattern.search(spec)
    if m:
        return _num(m.group(1))
    outcome = str(leg.get("outcome") or "")
    if outcome_re is not None:
        m = outcome_re.search(outcome)
        if m:
            return _num(m.group(1))
    m = re.search(r"(-?[\d.]+)\s*$", outcome)
    if m:
        return _num(m.group(1))
    return None


def _direct_market_fair(leg, sharp_close):
    """(fair_odds, derivation) from a direct Pinnacle close for the
    leg's family, or None.

    F5a contract §0.1/§0.5: sharp_close["markets"][<family>] carries a
    non-1X2 close in the same inner shape as the 1X2 close
    (odds / fair_odds keyed by outcome). The fair entry is preferred;
    the raw entry is used only when no fair entry exists for the
    outcome, and the derivation says which ("...:fair" / "...:raw").
    The outcome keying is the assumption: a markets entry whose odds
    are keyed any other way yields nothing here and the caller falls
    back to the 1X2-derived mapping, never breaks. Today markets
    carries no AH/Goal Line entries (market ids unverified), so this
    returns None on every real close and the mapping below applies.
    """
    markets = sharp_close.get("markets")
    if not isinstance(markets, dict):
        return None
    fam = (_family_for_pick(leg) or "").lower()
    entry = markets.get(fam)
    if not isinstance(entry, dict):
        return None
    outcome = str(leg.get("outcome") or "").strip()
    fair = entry.get("fair_odds")
    if isinstance(fair, dict):
        val = _num(fair.get(outcome))
        if val is not None:
            return val, "pinnacle_markets_direct:%s:fair" % fam
    odds = entry.get("odds")
    if isinstance(odds, dict):
        val = _num(odds.get(outcome))
        if val is not None:
            return val, "pinnacle_markets_direct:%s:raw" % fam
    return None


def fair_odds_for_leg(leg, sharp_close, fit_cache=None):
    """Fair (Pinnacle) odds for one leg, or (None, reason).

    The 1X2 fair close is the input; every other family is derived
    from it by the cross-market mapping in the module docstring --
    unless the close record carries a direct close for the family
    under markets[<family>] (F5a §0.1/§0.5), which is preferred.
    Returns (fair_odds, derivation) on success, (None, reason) when
    the leg cannot be mapped -- a missing mapping is a counted gap,
    never a guessed price.
    """
    if not isinstance(leg, dict):
        return None, "leg is not a dict"
    if not isinstance(sharp_close, dict):
        return None, "no Pinnacle close for this fixture"
    fair_trio, _basis = _fair_trio(sharp_close)
    if fair_trio is None:
        return None, "Pinnacle close has no usable 1X2 trio"
    fam = (_family_for_pick(leg) or "").lower()
    outcome = str(leg.get("outcome") or "").strip()
    market = str(leg.get("market") or "").strip()

    if fam == "1x2":
        fair = _num(fair_trio.get(outcome))
        if fair is None:
            return None, ("Pinnacle close has no fair price for 1X2 "
                          f"outcome {outcome!r}")
        return fair, "pinnacle_1x2_fair_direct"

    # Direct close for this family, when the record carries one
    # (F5a §0.1/§0.5). Absent or unusable -> the derived mapping
    # below, never a break.
    direct = _direct_market_fair(leg, sharp_close)
    if direct is not None:
        return direct

    if fam == "double_chance":
        probs = _fair_probs(fair_trio)
        if probs is None:
            return None, "Pinnacle fair trio does not form probabilities"
        key = _DC_KEYS.get(outcome)
        if key is None:
            return None, f"unparseable Double Chance outcome {outcome!r}"
        try:
            table = _grading.dc_fair_odds_from_1x2(*probs)
        except ValueError as exc:
            return None, "DC fair odds failed: %s" % (exc,)
        return table[key], "mapped_from_pinnacle_1x2_fair:double_chance"

    if fam == "draw_no_bet":
        probs = _fair_probs(fair_trio)
        if probs is None:
            return None, "Pinnacle fair trio does not form probabilities"
        p_home, p_draw, p_away = probs
        if outcome.startswith("Home"):
            side_p, side = p_home, "home"
        elif outcome.startswith("Away"):
            side_p, side = p_away, "away"
        else:
            return None, f"unparseable Draw No Bet outcome {outcome!r}"
        try:
            fair = _grading.dnb_fair_odds(side_p, p_draw)
        except ValueError as exc:
            return None, "DNB fair odds failed: %s" % (exc,)
        return fair, ("mapped_from_pinnacle_1x2_fair:draw_no_bet:%s" % side)

    if fam in ("totals", "asian_totals"):
        line = _line_from_spec_or_outcome(leg, _TOTAL_RE)
        if line is None:
            return None, "totals line missing (no total= specifier)"
        if abs(line % 1.0 - 0.5) > 1e-9:
            return None, ("totals line %s is not a half line "
                          "(integer/quarter totals not mapped)" % (line,))
        lambdas = _fit_lambdas(fair_trio, fit_cache)
        if lambdas is None:
            return None, ("lambda fit to the Pinnacle 1X2 fair trio did "
                          "not converge -- totals not priced off it")
        lam_tot = lambdas[0] + lambdas[1]
        if outcome.startswith("Over"):
            p = _pricing.poisson_over(lam_tot, line)
        elif outcome.startswith("Under"):
            p = _pricing.poisson_under(lam_tot, line)
        else:
            return None, f"unparseable totals outcome {outcome!r}"
        if not (0.0 < p < 1.0):
            return None, "totals fair probability out of range"
        return 1.0 / p, "mapped_from_pinnacle_1x2_fair:totals:poisson"

    if fam == "asian_handicap":
        # Line added to the chosen side: the outcome parenthetical
        # ("Home (+0.5)") names the side explicitly; the hcp=
        # specifier is the fallback when the outcome carries none.
        line = None
        m = _AH_PAREN_RE.search(outcome)
        if m:
            line = _num(m.group(1))
        if line is None:
            line = _line_from_spec_or_outcome(leg, _HCP_RE)
        if line is None:
            return None, "asian handicap line missing"
        if outcome.startswith("Home"):
            side = "home"
        elif outcome.startswith("Away"):
            side = "away"
        else:
            return None, f"unparseable Asian Handicap outcome {outcome!r}"
        lambdas = _fit_lambdas(fair_trio, fit_cache)
        if lambdas is None:
            return None, ("lambda fit to the Pinnacle 1X2 fair trio did "
                          "not converge -- asian handicap not priced off it")
        try:
            p_cover, p_push = _pricing.ah_cover_prob(
                lambdas[0], lambdas[1], line, side)
        except ValueError as exc:
            return None, "asian handicap pricing failed: %s" % (exc,)
        # EV-correct fair odds with a push refund: outright win
        # probability is p_cover - 0.5 * p_push (the code's p_cover
        # counts a push at 0.5). 1 / p_cover overstates the fair price
        # whenever pushes exist; the two agree when p_push = 0.
        p_win = p_cover - 0.5 * p_push
        if not (0.0 < p_win < 1.0) or not (0.0 <= p_push < 1.0):
            return None, "asian handicap fair probability out of range"
        fair = 1.0 + (1.0 - p_win - p_push) / p_win
        return fair, "mapped_from_pinnacle_1x2_fair:asian_handicap:skellam"

    if fam == "btts":
        lambdas = _fit_lambdas(fair_trio, fit_cache)
        if lambdas is None:
            return None, ("lambda fit to the Pinnacle 1X2 fair trio did "
                          "not converge -- btts not priced off it")
        p_both = ((1.0 - math.exp(-lambdas[0]))
                  * (1.0 - math.exp(-lambdas[1])))
        if outcome == "Yes":
            p = p_both
        elif outcome == "No":
            p = 1.0 - p_both
        else:
            return None, f"unparseable BTTS outcome {outcome!r}"
        if not (0.0 < p < 1.0):
            return None, "btts fair probability out of range"
        return 1.0 / p, "mapped_from_pinnacle_1x2_fair:btts:poisson"

    if fam == "team_totals":
        line = _line_from_spec_or_outcome(leg, _TOTAL_RE)
        if line is None:
            return None, "team totals line missing (no total= specifier)"
        if abs(line % 1.0 - 0.5) > 1e-9:
            return None, ("team totals line %s is not a half line "
                          "(integer/quarter totals not mapped)" % (line,))
        if market.startswith("Home"):
            side_lam = 0
        elif market.startswith("Away"):
            side_lam = 1
        else:
            return None, ("team totals market %r names neither side"
                          % (market,))
        lambdas = _fit_lambdas(fair_trio, fit_cache)
        if lambdas is None:
            return None, ("lambda fit to the Pinnacle 1X2 fair trio did "
                          "not converge -- team totals not priced off it")
        lam = lambdas[side_lam]
        if outcome.startswith("Over"):
            p = _pricing.poisson_over(lam, line)
        elif outcome.startswith("Under"):
            p = _pricing.poisson_under(lam, line)
        else:
            return None, f"unparseable team totals outcome {outcome!r}"
        if not (0.0 < p < 1.0):
            return None, "team totals fair probability out of range"
        return 1.0 / p, "mapped_from_pinnacle_1x2_fair:team_totals:poisson"

    return None, ("market family %r has no Pinnacle mapping "
                  "(1X2, DC/DNB, totals, AH, BTTS, team totals only)"
                  % (fam or "unknown",))


def sharp_edge_for_leg(leg, sharp_close, fit_cache=None,
                       missing_reason=None, include_raw_close=False):
    """Sharp edge for one leg against its Pinnacle close.

    Returns a record: {"sharp_edge": "available" | "not_available",
    "sharp_edge_linear": odds / fair - 1 | None,
    "sharp_edge_pct": 100 * linear | None, "fair_odds": float | None,
    "basis": "fair" | "raw (fair unavailable)" | None,
    "derivation": str | None, "reason": str | None,
    "source": the close record's source | None}. 1X2 legs reuse
    clv.sharp_clv_for_pick() -- the linear form it returns IS the
    sharp edge, so there is exactly one computation, shared. A missing
    close or an unmapped family is "not_available" with the reason;
    missing is never zero.

    ``missing_reason`` (Phase 4, 10 Dec 2026): when no close exists
    for the fixture at all, this string is recorded as the reason
    instead of the generic "no Pinnacle close for this fixture" --
    the caller (slip_builder, flag ON) uses it to record WHY the
    close is missing (December OddsPapi quota exhausted). It never
    applies to a mapping failure on a leg that HAS a close: that
    keeps its own specific reason. ``include_raw_close`` (Phase 4):
    when True the record also carries "closing_odds" -- the raw
    quoted Pinnacle closing odds for the outcome, beside the fair
    odds -- as the reference field; None where no quoted close
    exists for the leg's market (mapped families have no quoted
    Pinnacle price). Both parameters default off, so existing
    callers get byte-identical records.
    """
    record = {"sharp_edge": _NOT_AVAILABLE, "sharp_edge_linear": None,
              "sharp_edge_pct": None, "fair_odds": None, "basis": None,
              "derivation": None, "reason": None,
              "source": (sharp_close or {}).get("source")
              if isinstance(sharp_close, dict) else None}
    if not isinstance(leg, dict):
        record["reason"] = "leg is not a dict"
        return record
    if not isinstance(sharp_close, dict):
        record["reason"] = (missing_reason
                            or "no Pinnacle close for this fixture")
        return record
    odds = _num(leg.get("odds"))
    if odds is None or odds <= 1.0:
        record["reason"] = "leg odds missing or <= 1.0"
        return record
    fam = (_family_for_pick(leg) or "").lower()
    if fam == "1x2":
        row = _clv.sharp_clv_for_pick(leg, sharp_close)
        if row.get("sharp_clv") != "available":
            record["reason"] = row.get("reason") or \
                "sharp CLV unavailable for this 1X2 leg"
            return record
        linear = row.get("sharp_clv_linear")
        if linear is None:
            record["reason"] = "sharp CLV record has no linear form"
            return record
        record.update({
            "sharp_edge": "available",
            "sharp_edge_linear": round(float(linear), 4),
            "sharp_edge_pct": round(100.0 * float(linear), 2),
            "fair_odds": row.get("closing_odds_fair"),
            "basis": row.get("clv_basis"),
            "derivation": "pinnacle_1x2_fair_direct (clv.sharp_clv_for_pick)",
        })
        if include_raw_close:
            # The raw quoted Pinnacle close beside the fair close.
            record["closing_odds"] = row.get("closing_odds")
        return record
    fair, derivation = fair_odds_for_leg(leg, sharp_close,
                                         fit_cache=fit_cache)
    if fair is None:
        record["reason"] = derivation
        return record
    if fair <= 1.0:
        record["reason"] = "mapped fair odds <= 1.0"
        return record
    # Basis: a direct markets read carries its own basis in the
    # derivation ("...:fair" / "...:raw"); a derived mapping uses
    # the 1X2 trio's basis.
    if derivation.startswith("pinnacle_markets_direct:"):
        basis = ("fair" if derivation.endswith(":fair")
                 else "raw (fair unavailable)")
    else:
        _trio, basis = _fair_trio(sharp_close)
    linear = odds / fair - 1.0
    record.update({
        "sharp_edge": "available",
        "sharp_edge_linear": round(linear, 4),
        "sharp_edge_pct": round(100.0 * linear, 2),
        "fair_odds": round(fair, 4),
        "basis": basis,
        "derivation": derivation,
    })
    if include_raw_close:
        # A mapped family has no quoted Pinnacle price of its own --
        # the fair odds above are derived from the 1X2 trio -- so
        # the raw close is the direct markets entry only when the
        # close record carries one, else None (never a derived
        # number presented as a quote).
        record["closing_odds"] = _direct_market_raw(leg, sharp_close)
    return record


def _direct_market_raw(leg, sharp_close):
    """Raw quoted Pinnacle close for the leg's outcome, or None.

    Reads the same markets[<family>] entry _direct_market_fair
    reads, but the raw "odds" side. A leg whose family has no direct
    close entry has no quoted Pinnacle price -- None, never derived.
    """
    markets = sharp_close.get("markets")
    if not isinstance(markets, dict):
        return None
    fam = (_family_for_pick(leg) or "").lower()
    entry = markets.get(fam)
    if not isinstance(entry, dict):
        return None
    outcome = str(leg.get("outcome") or "").strip()
    odds = entry.get("odds")
    if isinstance(odds, dict):
        return _num(odds.get(outcome))
    return None


def attach_sharp_edges(legs, sharp_closes,
                       threshold_pct=SHARP_EDGE_FLAG_THRESHOLD_PCT,
                       missing_reason=None, include_raw_close=False):
    """Annotate legs with their sharp edge + the report-only flag.

    legs: leg/verdict dicts (mutated in place -- the builder's legs
    ARE the verdict dicts). sharp_closes: {eventId: sharp_close}
    (the scoring.py sharp_history shape; None means the feature is
    inert and nothing is attached). Each leg gets leg["sharp_edge"]
    (the sharp_edge_for_leg record, available or not_available).
    A leg whose sharp edge is below threshold_pct gets
    leg["flag_for_review"] = True and an appended flag_reasons entry
    ("sharp_edge:<pct>% ..."). The flag is report-only: it never
    changes eligibility or slip membership -- eligibility() does not
    read sharp_edge, and this function returns only counts.

    ``missing_reason`` (Phase 4): when a leg has no close at all,
    this string is recorded as the record's reason (see
    sharp_edge_for_leg) -- the honest gap record. ``include_raw_close``
    (Phase 4): when True, available records also carry the raw
    quoted Pinnacle closing odds ("closing_odds"). Both default off,
    so existing callers get byte-identical records.

    Returns {"n_legs", "n_available", "n_flagged",
    "n_not_available", "by_family": {family: {"available": n,
    "flagged": n, "not_available": n}}}.
    """
    summary = {"n_legs": 0, "n_available": 0, "n_flagged": 0,
               "n_not_available": 0, "by_family": {}}
    if sharp_closes is None:
        return summary
    fit_cache = {}
    for leg in legs or []:
        if not isinstance(leg, dict):
            continue
        summary["n_legs"] += 1
        fam = (_family_for_pick(leg) or "unknown").lower()
        fam_summary = summary["by_family"].setdefault(
            fam, {"available": 0, "flagged": 0, "not_available": 0})
        close = (sharp_closes or {}).get(leg.get("eventId"))
        record = sharp_edge_for_leg(
            leg, close, fit_cache=fit_cache,
            missing_reason=missing_reason,
            include_raw_close=include_raw_close)
        leg["sharp_edge"] = record
        if record["sharp_edge"] == "available":
            summary["n_available"] += 1
            fam_summary["available"] += 1
            pct = record["sharp_edge_pct"]
            if pct is not None and pct < threshold_pct:
                leg["flag_for_review"] = True
                reasons = leg.get("flag_reasons")
                if not isinstance(reasons, list):
                    reasons = []
                    leg["flag_reasons"] = reasons
                reason = ("sharp_edge:%+.2f%% below %.1f%% "
                          "(SportyBet %.3f vs Pinnacle fair %.3f)"
                          % (pct, threshold_pct,
                             _num(leg.get("odds")) or 0.0,
                             record["fair_odds"] or 0.0))
                if reason not in reasons:
                    reasons.append(reason)
                summary["n_flagged"] += 1
                fam_summary["flagged"] += 1
        else:
            summary["n_not_available"] += 1
            fam_summary["not_available"] += 1
    return summary
