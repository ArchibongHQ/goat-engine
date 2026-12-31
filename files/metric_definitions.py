#!/usr/bin/env python3
"""Frozen metric definitions (14 Dec 2026 board audit, slice 2).

One definition per printed number, one denominator per rate. The
audit found denominator drift (story rates quoted over 107 fixtures
in one place and 68 selections in another), mixed conditional /
unconditional probability bases in one rationale sentence, and
de-vig fields describing a pick that had since changed. This module
is the single source those numbers are computed and labelled from;
docs/metric-definitions.md is its human-readable mirror. Changing a
definition here is a doctrine change: update the doc and the tests
in the same commit, never drift a call site.

Frozen definitions
------------------
confidence        Calibrated UNCONDITIONAL P(win), percent. Push is
                  not a win and is never folded into it.
p_win/p_push/     Unconditional payoff split, percent, summing to
p_lose            100. Printed together or not at all: when the
                  split cannot be recovered the split is unknown,
                  never fabricated from the value probability.
conditional win   P(win | no push) = p_win / (p_win + p_lose).
                  Labelled "conditional" wherever printed.
value probability Calibrated probability on the implied basis:
                  win + 0.5*push (whole-line markets) or the
                  conditional win (Draw No Bet). Stored as
                  c_hat_value_prob; this is the number value_edge
                  arithmetic uses, so it is printed beside it.
value_edge        c_hat_value_prob - implied_prob, points.
raw_edge          raw_prob - implied_prob, points. raw_prob is the
                  uncalibrated value probability (conditional for
                  DNB), NOT a hit rate on push markets. One named
                  exception: a Tier 1 synthetic leg prints raw_edge
                  on the c_hat basis, equal to its value_edge, so
                  the printed number agrees with its printed
                  confidence and price.
claimed_raw_edge  The model claim before any printing basis is
                  applied, points. On a Tier 1 synthetic leg this
                  is claimed_raw_edge_pts = p_model - p_market.
                  Quarantine labels and the ranking haircut judge
                  the larger of raw_edge and claimed_raw_edge_pts,
                  so the c_hat print cannot hide a claim past the
                  10 point line.
ev_value          Unconditional EV per unit, points, from c_hat
                  plus the push split (15 Dec 2026 audit):
                  c_hat*odds + p_push - 100 (percents). Unknown
                  (None) when the payoff split is unknown.
implied_prob      De-vigged fair probability, percent, on the same
                  basis as the value probability (conditional for
                  push markets). Shin for 3-way partition books,
                  power otherwise; a non-partition outcome set
                  (overlapping outcomes, booksum far above a real
                  margin) is never Shin/power de-vigged -- the
                  fallback is the raw implied 1/odds, labelled
                  raw_implied_no_devig, margin included.
story exact /     Numerator: shipped SELECTIONs whose market (exact)
aligned rate      or market/family/side fall-through (aligned)
                  matches the recorded story pick. Denominator:
                  shipped SELECTIONs. Never all fixtures, never
                  analysed fixtures. A selection with no story pick
                  recorded counts in the denominator as not exact
                  and not aligned, and is also counted separately
                  as story_pick_missing so the gap is visible.
edge report       Selected subset = candidate rows flagged selected
                  against the FINAL verdicts at render time. A
                  stored edge_report file from an earlier stage is
                  stale by construction and is never quoted.
"""
import re

METRIC_DEFINITIONS_VERSION = "2026-12-15.1"

DEFINITIONS = {
    "confidence": "calibrated unconditional P(win) %; push never folded in",
    "p_win_p_push_p_lose": "unconditional payoff split %, sums to 100, "
                           "printed together or unknown",
    "conditional_win": "P(win | no push) %, labelled conditional",
    "value_probability": "c_hat_value_prob: calibrated win + 0.5*push "
                         "(DNB: calibrated conditional win) %",
    "value_edge": "c_hat_value_prob - implied_prob (pts)",
    "raw_edge": "raw_prob - implied_prob (pts); raw_prob is the "
                "uncalibrated value probability, not a hit rate; "
                "Tier 1 synthetic legs print it on the c_hat basis, "
                "equal to value_edge",
    "claimed_raw_edge_pts": "model claim before printing basis "
                "(pts); Tier 1 synthetic: p_model - p_market; "
                "quarantine and haircut judge max(raw_edge, "
                "claimed_raw_edge_pts)",
    "ev_value": "c_hat*odds + p_push - 100 (pts, unconditional); "
                "None when the payoff split is unknown",
    "implied_prob": "de-vigged fair % on the value-probability basis; "
                    "non-partition sets fall back to raw 1/odds, "
                    "labelled raw_implied_no_devig",
    "story_exact_rate": "exact story matches / shipped SELECTIONs",
    "story_aligned_rate": "story-aligned / shipped SELECTIONs",
    "edge_report_selected": "rows selected against final verdicts at "
                            "render; stored edge reports are stale",
}

# A genuine partition book carries a bookmaker margin: booksum
# (sum of 1/odds) sits just above 1. Overlapping outcome sets
# (double chance, excluded goals, goal bounds, overlapping halves)
# summed to 1.63-9.40 on 14 Dec. Above this line the outcomes do
# not partition the result and Shin/power de-vig is meaningless.
PARTITION_BOOKSUM_MAX = 1.35

PUSH_FAMILIES = ("asian_handicap", "handicap", "draw_no_bet", "dnb")
_WHOLE_LINE_RE = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\)")
_TOTALS_LINE_RE = re.compile(r"\b(?:over|under)\s+(\d+(?:\.\d+)?)\b",
                             re.IGNORECASE)


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def is_push_capable(v):
    """True when the shipped outcome can push (stake refunded).

    Draw No Bet always; Asian Handicap / handicap on a whole line
    (0, +1.0, +2.0 -- quarter/half lines cannot fully push);
    totals / team totals on a whole line (Over 2.0)."""
    if not isinstance(v, dict):
        return False
    fam = str(v.get("market_family") or v.get("family") or "").lower()
    market = str(v.get("market") or "").lower()
    outcome = str(v.get("outcome") or "")
    if fam in ("draw_no_bet", "dnb") or "draw no bet" in market:
        return True
    if fam == "handicap_3way":
        # 3-way handicap: the draw is its own priced outcome,
        # there is no push/refund outcome.
        return False
    if fam in ("asian_handicap", "handicap") or (
            not fam and "handicap" in market):
        m = _WHOLE_LINE_RE.search(outcome)
        if m:
            line = float(m.group(1))
            return line == int(line)
        return False
    if fam in ("totals", "asian_totals", "team_totals",
               "home_team_totals", "away_team_totals") or (
            not fam and ("over/under" in market
                         or "o/u" in market
                         or "total" in market)):
        # Engine legs may carry no family beside a totals
        # market name (Over/Under, Home O/U). The whole line
        # still pushes, so name inference keeps a recorded
        # refund chance on those legs instead of zeroing it.
        m = _TOTALS_LINE_RE.search(outcome)
        if m:
            line = float(m.group(1))
            return line == int(line)
    return False


def conditional_win_pct(win_pct, push_pct):
    """P(win | no push) in percent, or None when undefined."""
    if win_pct is None or push_pct is None or push_pct >= 100.0:
        return None
    return round(win_pct / (100.0 - push_pct) * 100.0, 1)


def is_partition_book(odds):
    """True when the outcome set can partition the result.

    Booksum must sit in a plausible margin band. Overlapping sets
    (booksum >> 1) and broken sets (booksum << 1) are not
    partitions and must take the labelled fallback, never Shin /
    power over the overlapping outcomes."""
    vals = [_num(o) for o in (odds or [])]
    if len(vals) < 2 or any(o is None or o <= 1.0 for o in vals):
        return False
    booksum = sum(1.0 / o for o in vals)
    return 0.98 <= booksum <= PARTITION_BOOKSUM_MAX


def _norm(x):
    return " ".join(str(x or "").strip().lower().split())


def _story_pick_of(v):
    try:
        import story_gate
        return story_gate.story_pick_of(v)
    except Exception:
        sp = v.get("story_pick") or {}
        return sp if isinstance(sp, dict) and sp.get("market") else None


def _exact(v):
    sp = _story_pick_of(v)
    return bool(sp) and _norm(v.get("market")) == _norm(sp.get("market")) \
        and _norm(v.get("outcome")) == _norm(sp.get("outcome"))


def _pivot_original(v):
    rec = v.get("pivot_record") if isinstance(
        v.get("pivot_record"), dict) else {}
    return (v.get("original_under_market") or v.get("pivot_original_market")
            or rec.get("original_under_market")
            or rec.get("original_market") or rec.get("original_story"))


def story_rates(verdicts, aligned_fn=None):
    """Story/pivot counts: the single source every surface reads.

    Denominator is shipped SELECTIONs, never all fixtures. Counts are
    recomputed from the final shipped market/outcome, never summed
    from stored flags: on 15 Dec 2026 the stored flags read exact 88
    and aligned-fallthrough 92 with 13 disagrees on 105 selections,
    which only reconciles as exact + fallthrough-only = aligned and
    aligned + disagrees = selections. fallthrough-only is therefore
    aligned minus exact by construction here, and pivoted is counted
    on the final verdicts with unrecorded originals named apart."""
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    exact_flags = [_exact(v) for v in sels]
    exact = sum(exact_flags)
    if aligned_fn is not None:
        aligned = sum(1 for v, e in zip(sels, exact_flags)
                      if e or aligned_fn(v))
    else:
        try:
            import story_gate
            aligned = sum(1 for v in sels if story_gate.is_aligned(v))
        except Exception:
            aligned = exact
    aligned = max(aligned, exact)
    missing = sum(1 for v in sels if _story_pick_of(v) is None)
    pivoted = [v for v in sels if v.get("pivoted")]
    n = len(sels)
    return {
        "selections": n,
        "denominator": "shipped SELECTIONs",
        "story_exact_match": exact,
        "story_exact_match_rate": round(exact / n, 4) if n else None,
        "story_aligned": aligned,
        "story_aligned_rate": round(aligned / n, 4) if n else None,
        "story_fallthrough_only": aligned - exact,
        "story_disagrees": n - aligned,
        "story_pick_missing": missing,
        "pivoted": len(pivoted),
        "pivoted_unrecorded": sum(1 for v in pivoted
                                  if not _pivot_original(v)),
        "metric_definitions_version": METRIC_DEFINITIONS_VERSION,
    }
