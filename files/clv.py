#!/usr/bin/env python3
"""Closing-line value (ORACLE import item 5a).

The CLV arithmetic is ORACLE's `tools/settlement/clv.py`, copied VERBATIM
into oracle_clv.py in this directory (HEAD 184ce80d). This module is the
GOAT AI adapter: it resolves a closing price for a GOAT AI pick (Bookie
re-read first, football-data consensus second) and reports CLV in ORACLE's
forms.

PRIMARY METRIC (ORACLE, verbatim): clv_log = log(odds_taken / odds_close).
Positive = we took a better price than the close. The log form is symmetric
around "no value" and additive across picks; settle_daily.py publishes the
ratio form (clv_linear = odds_taken/odds_close - 1) on its `clv` field, and
this module publishes BOTH, never overwriting one with the other.
clv_pp (implied-probability move in points) is kept as a secondary,
human-readable field only -- it is NOT the headline metric.

THE KICKOFF WINDOW (ORACLE, verbatim): closing = the LAST snapshot
STRICTLY before kickoff. At/after-kickoff (in-play) and undated snapshots
are DROPPED. See oracle_clv.snapshots_before_kickoff.

CORROBORATION (ORACLE settle_daily.closing_quote_for, adapted in
closing_odds.py): a quote is usable only if the partner leg is present AND
the pair implies positive overround (1/ours + 1/theirs > 1). An unusable
quote is still published with usable=False and excluded from the CLV mean.

MISSING IS NEVER ZERO: a pick with no closing price records
{"clv": "not_available", ...}; mean CLV reports n (measurable) beside rows
(considered), so an absent close is a counted gap, never a silent zero.

REFERENCE PRECEDENCE (Peter's standing order for this build):
  1. Bookie's own close (closing_prices.json / closing_odds capture).
  2. football-data closing consensus (covered fixtures only).
Where both exist, the Bookie close wins; the consensus is never pooled
with it silently -- mean_clv breaks down by_reference.

FOOTBALL-DATA CONSENSUS (Use 5): where a fixture is covered by
football-data (21 divisions: E0 E1 E2 E3 SC0 SC1 SC2 SC3 D1 D2 SP1 SP2 I1
I2 F1 F2 N1 B1 P1 T1 G1), the CLV reference is the market consensus from
the division CSVs (AvgCH/AvgCD/AvgCA, MaxC, BFECH/BFECD/BFECA,
AvgC>2.5/AvgC<2.5), read from football_data/parsed.json via the per-fixture
block in football_data/dryrun_<date>.json. Supported: 1X2 (direct), Over/
Under 2.5 (direct), DC/DNB (DERIVED fair from the de-vigged AvgC 1X2,
flagged derived_from_closing_1x2_fair). Everything else: not_available.
HONEST LIMIT (state it everywhere this reference is used): NO Pinnacle
columns exist in the 2026/27 files (verified live 1 Dec 2026: the live
E2.csv has zero PS* columns), so there is NO sharp closing line --
consensus from average / best / Betfair Exchange closing prices instead.
Coverage honesty: 26/180 fixtures (14%) on 1 Dec -- cups, U21s and
internationals are never covered.
TIME-GATING: football-data publishes a fixture's closing row only AFTER
the match is played, in the next daily CSV refresh (verified live 1 Dec
2026 ~17:35 WAT: E2.csv has 191 rows, max date 28 Nov, zero 1 Dec rows).
A 1 Dec fixture's football-data CLV goes live at the 2 Dec morning
scoring run (step 5), after refresh.py republishes parsed.json -- never
before. Until then it is not_available with the reason recorded.
"""

import gzip
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grading
import oracle_clv as oclv
import sharp_closing as sharp

# D7 (Phase 1, 3 Dec 2026): CLV vs the NO-VIG close (``clv_vs_no_vig_close``).
# The existing CLV above is vs the RAW close (the price the book actually
# offered at the end). The no-vig close is the de-vigged fair close — the
# honest benchmark, because the raw close flatters every bet by the
# margin. The no-vig CLV is reported BESIDE the raw-close CLV, never
# instead of it, and missing is never zero. The de-vig used is the LIVE
# one (power, D2); the method is recorded on every record.
try:
    import goat_pricing as _pricing
except Exception:  # pragma: no cover - live dir always carries it
    _pricing = None

NOT_AVAILABLE = "not_available"

# Re-export ORACLE's verbatim entry points (single source of truth).
clv_log = oclv.clv_log
clv_linear = oclv.clv_linear
clv_pct = oclv.clv_pct
parse_utc = oclv.parse_utc
snapshots_before_kickoff = oclv.snapshots_before_kickoff
oracle_mean_clv = oclv.mean_clv

# football-data: 21 divisions (CORRECTION: 21, not 22 -- see the module README).
FD_DIVISIONS = ("E0", "E1", "E2", "E3", "SC0", "SC1", "SC2", "SC3",
                "D1", "D2", "SP1", "SP2", "I1", "I2", "F1", "F2",
                "N1", "B1", "P1", "T1", "G1")
FD_HONEST_LIMIT = ("NO Pinnacle columns exist in the 2026/27 files -- "
                   "consensus from average/best/Betfair Exchange closing "
                   "prices (AvgC/MaxC/BFEC), not a sharp closing line.")


# E3 (11 Dec 2026): closing source quality tiers. A recovered close
# from a softer source is a different measurement from the shipped
# book's own close or a sharp close; pooling tiers in one headline
# CLV mixes instruments and hides coverage bias. Every pick row
# records its tier, mean_clv reports by_source_tier, and the headline
# mean is the SportyBet tier only (the book the picks were taken at).
TIER_SHARP = "sharp"
TIER_SOFT = "soft"
TIER_SPORTYBET = "sportybet"
TIER_UNKNOWN = "unknown"
HEADLINE_TIER = TIER_SPORTYBET


def closing_source_tier(entry):
    """Classify a closing entry (or CLV row) into sharp/soft/sportybet.

    sharp: Pinnacle / sharp-tier reference. soft: consensus/average
    closing prices (football-data AvgC/MaxC/BFEC and similar).
    sportybet: the shipped book's own close (bookie_close /
    bookie:close) -- also the default for a row with no reference,
    which is how legacy bookie rows were written. Anything else is
    unknown and is never pooled into the headline."""
    entry = entry or {}
    tier = entry.get("closing_source_tier")
    if tier in (TIER_SHARP, TIER_SOFT, TIER_SPORTYBET, TIER_UNKNOWN):
        return tier
    reference = str(entry.get("reference") or "").lower()
    source = str(entry.get("source") or entry.get("closing_source")
                 or "").lower()
    bookmaker = str(entry.get("bookmaker") or "").lower()
    text = " ".join((reference, source, bookmaker))
    if "pinnacle" in text or "sharp" in text:
        return TIER_SHARP
    if ("football" in text or "consensus" in text or "average" in text
            or "avgc" in text or "exchange" in text):
        return TIER_SOFT
    if not reference and not source:
        return TIER_SPORTYBET
    if "bookie" in text or "sportybet" in text:
        return TIER_SPORTYBET
    return TIER_UNKNOWN


# R13 (Claude audit, 14 Dec 2026): closing line value under degraded
# capture. Three reporting completions, all additive and none of them
# a selection, pricing, booking, or delivery input:
#   * chance-space CLV for refund-bearing markets, where raw odds
#     compare the wrong quantity because a push refunds the stake;
#   * capture-time buckets, so a close captured long before kickoff
#     is never silently pooled with a close captured at the last
#     tick, and a missed late tick is counted rather than imputed;
#   * a sample-size-aware confidence interval beside the headline
#     mean in mean_clv below.
# The Oracle arithmetic in oracle_clv.py is untouched.


def _prob(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and 0.0 <= value <= 1.0 else None


def chance_space_clv(pick_win, pick_push, close_win, close_push):
    """Push-adjusted chance-space CLV for a refund-bearing market.

    Each side is a win probability and a push probability from the
    same de-vigging method, at pick time and at close. The compared
    quantity is the conditional chance of winning given no push,
    win / (win + lose), where lose is one minus win minus push.
    Returns the conditional chances, their difference in percentage
    points, and the log ratio of the closing conditional chance to
    the pick-time conditional chance, so a positive value means the
    market moved toward the pick. Impossible inputs return
    not_available with the reason named; nothing is invented."""
    parts = [_prob(v) for v in (pick_win, pick_push,
                                close_win, close_push)]
    if any(v is None for v in parts):
        return {"clv_chance_space": NOT_AVAILABLE,
                "reason": "win and push probabilities must be finite "
                          "numbers between zero and one"}
    pick_win, pick_push, close_win, close_push = parts
    if pick_win + pick_push > 1.0 or close_win + close_push > 1.0:
        return {"clv_chance_space": NOT_AVAILABLE,
                "reason": "win plus push probability exceeds one"}
    pick_decided = 1.0 - pick_push
    close_decided = 1.0 - close_push
    if pick_decided <= 0.0 or close_decided <= 0.0:
        return {"clv_chance_space": NOT_AVAILABLE,
                "reason": "push probability of one leaves no decided "
                          "outcome to compare"}
    pick_chance = pick_win / pick_decided
    close_chance = close_win / close_decided
    if pick_chance <= 0.0 or close_chance <= 0.0:
        return {"clv_chance_space": NOT_AVAILABLE,
                "reason": "conditional chance of zero has no log ratio"}
    return {
        "clv_chance_space": "available",
        "pick_conditional_chance": round(pick_chance, 6),
        "close_conditional_chance": round(close_chance, 6),
        "chance_space_clv_pp": round(
            100.0 * (close_chance - pick_chance), 4),
        "chance_space_clv_log": round(
            math.log(close_chance / pick_chance), 6),
        "note": ("Push-adjusted conditional chance at close minus "
                 "the same quantity at pick time, both de-vigged "
                 "with the same method. Reported per leg only."),
    }


def capture_bucket(minutes_before_kickoff):
    """Name the capture-time bucket for a closing snapshot.

    The last tick the audit names is thirty to twenty minutes before
    kickoff, so that window is its own bucket. A capture at or after
    kickoff is not a close at all and is named as such. An unknown
    capture time stays unknown and is counted, never imputed."""
    if isinstance(minutes_before_kickoff, bool) or not isinstance(
            minutes_before_kickoff, (int, float)):
        return "unknown"
    minutes = float(minutes_before_kickoff)
    if not math.isfinite(minutes):
        return "unknown"
    if minutes <= 0:
        return "at_or_after_kickoff"
    if minutes < 20:
        return "under_20_minutes"
    if minutes <= 30:
        return "20_to_30_minutes"
    if minutes <= 60:
        return "30_to_60_minutes"
    if minutes <= 180:
        return "1_to_3_hours"
    return "over_3_hours"


def _capture_stamp(pick, closing_entry):
    """Minutes between capture and kickoff, and its bucket.

    Kickoff comes from the pick row and capture time from the
    closing entry. Either side missing or unparseable returns an
    unknown bucket with no minutes, so the row is counted in
    coverage and never silently treated as a last-tick close."""
    kickoff = oclv.parse_utc((pick or {}).get("kickoff_wat")
                             or (pick or {}).get("kickoff"))
    captured = oclv.parse_utc((closing_entry or {}).get("retrieved_at")
                              or (closing_entry or {}).get("seen_at"))
    if kickoff is None or captured is None:
        return None, "unknown"
    minutes = (kickoff - captured).total_seconds() / 60.0
    return round(minutes, 2), capture_bucket(minutes)


def match_closing_price(closing_prices, pick):
    """Find the closing price for one pick.

    Matches on eventId + market_id + specifier + outcome. The outcome
    comparison is exact after stripping whitespace; market_id/specifier
    must match exactly. Returns the entry dict or None.

    KICKOFF WINDOW (ORACLE clv rule, verbatim -- previously enforced
    only on the closing_odds jsonl path, not here): the closing price is
    the latest snapshot STRICTLY before kickoff. An entry whose timestamp
    (retrieved_at / seen_at) is missing is DROPPED, never assumed
    pre-kickoff, and an entry at/after kickoff is an in-play price --
    pasting it in as the close would manufacture CLV out of a price the
    book never offered pre-match. The pick's kickoff comes from
    kickoff_wat (verdicts) or kickoff_utc (snapshots); without it the
    entry cannot be placed on the timeline and is dropped.
    """
    if not closing_prices:
        return None
    event_id = pick.get("eventId")
    entries = closing_prices.get(event_id) if isinstance(closing_prices, dict) else None
    if entries is None:
        return None
    if isinstance(entries, dict):
        entries = [entries]
    want_market = str(pick.get("market_id") or "")
    want_spec = str(pick.get("specifier") or "")
    want_outcome = str(pick.get("outcome") or "").strip()
    kickoff = oclv.parse_utc(pick.get("kickoff_wat") or pick.get("kickoff_utc"))
    for entry in entries:
        if str(entry.get("market_id") or "") != want_market:
            continue
        if str(entry.get("specifier") or "") != want_spec:
            continue
        if str(entry.get("outcome") or "").strip() != want_outcome:
            continue
        seen = oclv.parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        if seen is None or kickoff is None or seen >= kickoff:
            continue
        return entry
    return None


def clv_for_pick(pick, closing_entry):
    """CLV for one pick, ORACLE log form as primary. Never raises on missing data."""
    analysis_odds = pick.get("odds")
    if closing_entry is None:
        return {"clv": NOT_AVAILABLE,
                "reason": "no closing price recorded for this pick "
                          "(closing_prices.json missing or no matching entry)"}
    closing_odds = closing_entry.get("odds")
    if analysis_odds is None or closing_odds is None:
        return {"clv": NOT_AVAILABLE,
                "reason": "odds missing (analysis or closing)"}
    log = oclv.clv_log(analysis_odds, closing_odds)
    if log is None:
        return {"clv": NOT_AVAILABLE,
                "reason": f"odds out of range: analysis={analysis_odds} closing={closing_odds}"}
    linear = oclv.clv_linear(analysis_odds, closing_odds)
    try:
        clv_pp = 100.0 * (1.0 / float(closing_odds) - 1.0 / float(analysis_odds))
    except (TypeError, ValueError):
        clv_pp = None
    out = {
        "clv": "available",
        "reference": closing_entry.get("reference", "bookie_close"),
        "analysis_odds": float(analysis_odds),
        "closing_odds": float(closing_odds),
        "closing_source": closing_entry.get("source"),
        "closing_source_tier": closing_source_tier(closing_entry),
        "closing_retrieved_at": closing_entry.get("retrieved_at"),
        "clv_log": round(log, 4),
        "clv_linear": round(linear, 4) if linear is not None else None,
        "clv_pct": round(log * 100.0, 2),
        "clv_pp": round(clv_pp, 2) if clv_pp is not None else None,
        "usable": bool(closing_entry.get("usable", True)),
        "usable_why": closing_entry.get("usable_why"),
    }
    minutes, bucket = _capture_stamp(pick, closing_entry)
    out["capture_minutes_before_kickoff"] = minutes
    out["capture_bucket"] = bucket
    if closing_entry.get("derived_from_closing_1x2_fair"):
        out["derived_from_closing_1x2_fair"] = True
        out["derivation_note"] = ("DC/DNB closing price is a FAIR price derived "
                                  "from the de-vigged AvgC 1X2 consensus, not a "
                                  "quoted DC/DNB close.")
    if closing_entry.get("consensus") is not None:
        out["consensus"] = closing_entry["consensus"]
    if closing_entry.get("honest_limit"):
        out["honest_limit"] = closing_entry["honest_limit"]
    return out


# ------------------------------------------------------- sharp (Pinnacle) CLV
def sharp_clv_for_pick(pick, sharp_close):
    """Sharp CLV for one pick, log form, as a SEPARATE field.

    `sharp_close` is sharp_closing.fetch_sharp_close() output (or None).
    Returns {"sharp_clv": "available"|"not_available", ...} with
    "clvSourceQuality": "KICKOFF_PROXY" (a Pinnacle price near kickoff,
    not a tick-level Bookie snapshot -- the Bookie-own CLV carries
    "TICK_LEVEL" and is never replaced by this). 1X2 picks only; every
    other family is not_available with the reason. Missing is never zero.
    CLV is measured on the FAIR (de-vigged) close when fair_odds is
    present ("clv_basis": "fair"); the raw close is kept as
    "closing_odds" for audit and is the basis only when fair_odds is
    absent ("clv_basis": "raw (fair unavailable)").
    """
    if sharp_close is None:
        return {"sharp_clv": NOT_AVAILABLE,
                "reason": "no sharp (Pinnacle) closing price for this pick "
                          "(provider not configured, or the fixture is not "
                          "covered by the sharp tier)"}
    outcome = str(pick.get("outcome") or "").strip()
    close = sharp.sharp_price_for_outcome(sharp_close, outcome)
    analysis_odds = pick.get("odds")
    if close is None:
        return {"sharp_clv": NOT_AVAILABLE,
                "reason": f"sharp tier has no Pinnacle price for outcome {outcome!r}"}
    # CLV is measured against the FAIR (de-vigged) close when the sharp
    # close carries one (the staged parsers always set fair_odds); the
    # raw close is kept for audit. The raw close flatters every bet by
    # the margin (2.7% Serie A to 11.2% Vietnam V-League 2, measured
    # E2). Fall back to raw only when fair_odds is absent (old
    # sharp_closing.json files), flagged in the output -- never silently.
    fair_close = (sharp_close.get("fair_odds") or {}).get(outcome)
    basis = fair_close if fair_close is not None else close
    log = oclv.clv_log(analysis_odds, basis)
    if log is None:
        return {"sharp_clv": NOT_AVAILABLE,
                "reason": f"odds out of range: analysis={analysis_odds} sharp_close={basis}"}
    return {
        "sharp_clv": "available",
        "reference": "sharp_pinnacle",
        "closing_source_tier": TIER_SHARP,
        "provider": sharp_close.get("provider"),
        "bookmaker": sharp_close.get("bookmaker", "pinnacle"),
        "clvSourceQuality": sharp.QUALITY_KICKOFF_PROXY,
        "source": sharp_close.get("source"),
        # D-13 (10 Dec 2026): the reference row carries the close's
        # timestamp too, so a scored pick's sharp CLV is auditable
        # without opening sharp_closing.json. Old close files without
        # created_at simply leave the field out.
        "closing_created_at": (sharp_close.get("created_at") or {}).get(outcome)
        if isinstance(sharp_close.get("created_at"), dict) else None,
        "analysis_odds": float(analysis_odds),
        "closing_odds": float(close),
        "closing_odds_fair": float(basis),
        "clv_basis": "fair" if fair_close is not None else "raw (fair unavailable)",
        "sharp_clv_log": round(log, 4),
        "sharp_clv_linear": round(oclv.clv_linear(analysis_odds, basis), 4),
        "sharp_clv_pct": round(log * 100.0, 2),
    }


def mean_sharp_clv(sharp_rows):
    """Mean sharp CLV over rows that have one (log form, ORACLE arithmetic)."""
    available = [r for r in sharp_rows
                 if r.get("sharp_clv") == "available"
                 and r.get("sharp_clv_log") is not None]
    n = len(sharp_rows)
    logs = [r["sharp_clv_log"] for r in available]
    mean_log = (sum(logs) / len(logs)) if logs else None
    return {
        "n_picks": n,
        "n_with_sharp_price": len(available),
        "sharp_price_coverage": round(len(available) / n, 4) if n else 0.0,
        "mean_sharp_clv_log": round(mean_log, 4) if mean_log is not None else None,
        "mean_sharp_clv_pct": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "note": ("Sharp CLV is a separate field beside the Bookie-own CLV, "
                 "never a replacement. Quality KICKOFF_PROXY: a Pinnacle price "
                 "near kickoff, not a tick-level snapshot."),
    }


def fair_close_odds(closing_1x2_odds, outcome, method="power"):
    """Fair (no-vig) closing odds for one 1X2 outcome (D7).

    ``closing_1x2_odds``: [home, draw, away] closing odds (the raw
    close). ``outcome``: "Home" / "Draw" / "Away" (case-insensitive,
    "home"/"draw"/"away" also accepted). The triple is de-vigged with
    the LIVE method (power, D2) and the fair odds 1/p_fair for the
    outcome returned. Returns None when the triple is unusable or the
    live de-vig is unavailable — a missing no-vig close is recorded as
    not_available downstream, never guessed. ``method`` may be
    "proportional" for the legacy comparison arm only; the live default
    is "power".
    """
    try:
        odds = [float(o) for o in closing_1x2_odds]
    except (TypeError, ValueError):
        return None
    if len(odds) != 3 or any(not (o > 1.0) for o in odds):
        return None
    idx = {"home": 0, "draw": 1, "away": 2}.get(str(outcome).strip().lower())
    if idx is None:
        return None
    if method == "power":
        if _pricing is None:
            return None
        try:
            probs = _pricing.power_devig_1x2(*odds)
        except Exception:
            return None
    elif method == "proportional":
        booksum = sum(1.0 / o for o in odds)
        probs = tuple((1.0 / o) / booksum for o in odds)
    else:
        return None
    p = probs[idx]
    if not (0.0 < p < 1.0):
        return None
    return 1.0 / p


def clv_vs_no_vig_close(pick, closing_1x2_odds, method="power"):
    """CLV vs the NO-VIG close for one pick (D7, primary CLV form).

    ``pick``: {"odds": taken price, "outcome": ...} (1X2 outcomes
    only — other families carry no 1X2 closing triple). ``closing_1x2_odds``:
    [home, draw, away] raw closing odds. Returns a record with
    "clv_no_vig" ("available" | "not_available"), "clv_log_no_vig"
    = log(odds_taken / fair_close_odds) (ORACLE log form, primary),
    "clv_linear_no_vig", "closing_odds_fair", "closing_odds_raw" and
    "basis": "no-vig close (power de-vig)" (or the method used).
    Positive = we took a better price than the FAIR close — a stricter
    bar than the raw close, which flatters every bet by the margin.
    This is reported BESIDE clv_for_pick's raw-close CLV, never instead
    of it. Missing is never zero.
    """
    taken = pick.get("odds") if isinstance(pick, dict) else None
    outcome = pick.get("outcome") if isinstance(pick, dict) else None
    fair = fair_close_odds(closing_1x2_odds, outcome, method=method)
    if taken is None or fair is None:
        reason = ("no fair (no-vig) closing price for this pick"
                  if fair is None else "taken odds missing")
        if closing_1x2_odds is None:
            reason = ("no 1X2 closing triple recorded for this fixture "
                      "(no-vig close needs the full 1X2 book)")
        return {"clv_no_vig": NOT_AVAILABLE, "reason": reason,
                "basis": "no-vig close (%s de-vig)" % method}
    try:
        taken_f = float(taken)
    except (TypeError, ValueError):
        return {"clv_no_vig": NOT_AVAILABLE,
                "reason": "taken odds out of range: %r" % (taken,),
                "basis": "no-vig close (%s de-vig)" % method}
    log = oclv.clv_log(taken_f, fair)
    if log is None:
        return {"clv_no_vig": NOT_AVAILABLE,
                "reason": "odds out of range: taken=%r fair_close=%r"
                          % (taken, fair),
                "basis": "no-vig close (%s de-vig)" % method}
    return {
        "clv_no_vig": "available",
        "basis": "no-vig close (%s de-vig)" % method,
        "devig_method": method,
        "analysis_odds": taken_f,
        "closing_odds_raw": (float(closing_1x2_odds[
            {"home": 0, "draw": 1, "away": 2}[str(outcome).strip().lower()]])
            if isinstance(closing_1x2_odds, (list, tuple)) else None),
        "closing_odds_fair": round(fair, 4),
        "clv_log_no_vig": round(log, 4),
        "clv_linear_no_vig": round(oclv.clv_linear(taken_f, fair), 4),
        "clv_pct_no_vig": round(log * 100.0, 2),
    }


def mean_clv_no_vig(clv_rows):
    """Mean no-vig CLV over rows that have one (log form, D7).

    ``clv_rows``: clv_vs_no_vig_close records. Reports n (measurable)
    beside rows (considered) — an absent no-vig close is a counted gap,
    never a silent zero. Split by devig method so a power no-vig CLV
    and a proportional one are never silently pooled.
    """
    available = [r for r in clv_rows
                 if r.get("clv_no_vig") == "available"
                 and r.get("clv_log_no_vig") is not None]
    n = len(clv_rows)
    logs = [r["clv_log_no_vig"] for r in available]
    by_method = {}
    for m in sorted({r.get("devig_method", "power") for r in available}):
        vals = [r["clv_log_no_vig"] for r in available
                if r.get("devig_method", "power") == m]
        by_method[m] = {
            "n": len(vals),
            "mean_clv_log_no_vig": round(sum(vals) / len(vals), 4) if vals else None,
            "mean_clv_pct_no_vig": round(100.0 * sum(vals) / len(vals), 2) if vals else None,
        }
    mean_log = (sum(logs) / len(logs)) if logs else None
    return {
        "n_picks": n,
        "n_with_no_vig_close": len(available),
        "no_vig_close_coverage": round(len(available) / n, 4) if n else 0.0,
        "mean_clv_log_no_vig": round(mean_log, 4) if mean_log is not None else None,
        "mean_clv_pct_no_vig": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "by_devig_method": by_method,
        "note": ("No-vig CLV is the stricter bar (taken price vs the "
                 "de-vigged fair close). Reported beside the raw-close "
                 "CLV, never instead of it."),
    }


def load_closing_prices(run_dir):
    """Load <run-dir>/closing_prices.json if it exists, else {}.

    File shape: {"date": ..., "source": ..., "prices": {eventId: [entries]}}.
    A missing file is normal (no close yet) -- returns {}.
    """
    path = os.path.join(run_dir, "closing_prices.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        doc = json.load(f)
    if isinstance(doc, dict):
        return doc.get("prices") or {}
    return {}


def mean_clv(clv_rows):
    """Mean CLV over rows that have a usable price, ORACLE log form.

    Reports n (measurable) beside rows (considered) and splits by
    reference and by closing source tier (E3). The headline
    mean_clv_log / mean_clv_pct is the SportyBet tier ONLY: sharp and
    soft closes are reported in by_source_tier and never pooled into
    the headline. When no SportyBet-tier close exists the headline is
    None (missing is never substituted with another tier). Coverage
    fields count every usable close; headline_n / headline_coverage
    count the headline tier. Unusable (uncorroborated) rows are
    excluded from the means and counted as a gap, per oracle_clv.mean_clv.
    """
    available = [r for r in clv_rows
                 if r.get("clv") == "available" and r.get("usable", True)
                 and r.get("clv_log") is not None]
    # Fix round 3 slice C: count separately the picks that HAVE a closing
    # price but are excluded from the mean as uncorroborated. The old
    # summary reported only n_with_closing_price, so "0 of 110" read as
    # "no closing price exists" when 5 of 110 had a price and 0 were
    # usable -- the two gaps need different fixes, so they are counted
    # apart. This key is additive; the mean itself is unchanged.
    n_available_but_unusable = sum(
        1 for r in clv_rows
        if r.get("clv") == "available" and not r.get("usable", True)
        and r.get("clv_log") is not None)
    n = len(clv_rows)
    by_reference = {}
    for ref in sorted({r.get("reference", "bookie_close") for r in available}):
        vals = [r["clv_log"] for r in available
                if r.get("reference", "bookie_close") == ref]
        by_reference[ref] = {
            "n": len(vals),
            "mean_clv_log": round(sum(vals) / len(vals), 4) if vals else None,
            "mean_clv_pct": round(100.0 * sum(vals) / len(vals), 2) if vals else None,
        }
    by_source_tier = {}
    for tier in sorted({closing_source_tier(r) for r in available}):
        vals = [r["clv_log"] for r in available
                if closing_source_tier(r) == tier]
        by_source_tier[tier] = {
            "n": len(vals),
            "coverage": round(len(vals) / n, 4) if n else 0.0,
            "mean_clv_log": round(sum(vals) / len(vals), 4) if vals else None,
            "mean_clv_pct": round(100.0 * sum(vals) / len(vals), 2) if vals else None,
        }
    headline = [r for r in available
                if closing_source_tier(r) == HEADLINE_TIER]
    logs = [r["clv_log"] for r in headline]
    mean_log = (sum(logs) / len(logs)) if logs else None
    # R13: capture quality is reported, never pooled away. Every
    # usable row lands in exactly one bucket, the unknown bucket is
    # counted rather than dropped, and rows with no close at all are
    # counted beside coverage instead of being imputed.
    by_capture_bucket = {}
    for bucket in sorted({capture_bucket(
            r.get("capture_minutes_before_kickoff"))
            if r.get("capture_bucket") is None
            else r.get("capture_bucket") for r in available}):
        vals = [r["clv_log"] for r in available
                if (r.get("capture_bucket") or capture_bucket(
                    r.get("capture_minutes_before_kickoff"))) == bucket]
        by_capture_bucket[bucket] = {
            "n": len(vals),
            "coverage": round(len(vals) / n, 4) if n else 0.0,
            "mean_clv_log": round(sum(vals) / len(vals), 4) if vals else None,
            "mean_clv_pct": round(100.0 * sum(vals) / len(vals), 2)
            if vals else None,
        }
    # R13: a sample-size-aware interval beside the headline mean.
    # The standard error uses the sample standard deviation, so a
    # mean built on few legs carries a wide interval and cannot be
    # read as a precise claim. One leg has no interval.
    headline_se = None
    headline_ci95 = None
    if mean_log is not None and len(logs) >= 2:
        variance = sum((v - mean_log) ** 2 for v in logs) / (len(logs) - 1)
        headline_se = math.sqrt(variance / len(logs))
        headline_ci95 = [round(mean_log - 1.96 * headline_se, 4),
                         round(mean_log + 1.96 * headline_se, 4)]
    return {
        "n_picks": n,
        "n_with_closing_price": len(available),
        "n_available_but_unusable": n_available_but_unusable,
        "closing_price_coverage": round(len(available) / n, 4) if n else 0.0,
        "headline_tier": HEADLINE_TIER,
        "headline_n": len(headline),
        "headline_coverage": round(len(headline) / n, 4) if n else 0.0,
        "mean_clv_log": round(mean_log, 4) if mean_log is not None else None,
        "mean_clv_pct": round(100.0 * mean_log, 2) if mean_log is not None else None,
        # Back-compat alias: the old pp-difference mean (secondary only),
        # headline tier only, like the headline above.
        "mean_clv_pp": round(sum(r["clv_pp"] for r in headline
                                 if r.get("clv_pp") is not None) / len(headline), 2)
        if headline and any(r.get("clv_pp") is not None for r in headline)
        else None,
        "by_reference": by_reference,
        "by_source_tier": by_source_tier,
        "by_capture_bucket": by_capture_bucket,
        "n_without_close": n - len(available) - n_available_but_unusable,
        "headline_standard_error": (round(headline_se, 6)
                                    if headline_se is not None else None),
        "headline_ci95_log": headline_ci95,
        "note": ("Headline CLV is the SportyBet closing tier only; "
                 "sharp/soft tiers are in by_source_tier and are never "
                 "pooled into the headline."),
    }


# ------------------------------------------------------- football-data consensus
def load_fd_dryrun(fd_dir, date):
    """Load football_data/dryrun_<date>.json -> {eventId: block}.

    The block carries the division code and the football-data team names
    for the fixture, as mapped by refresh.py. Returns {} if absent.
    """
    path = os.path.join(fd_dir, f"dryrun_{date}.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        doc = json.load(f)
    blocks = doc.get("blocks") or []
    return {b.get("eventId"): b for b in blocks if b.get("eventId")}


def load_fd_consensus_index(parsed_path):
    """Index football_data/parsed.json closing rows by
    (division, home_fd_name, away_fd_name, date_iso).

    Row dates in parsed.json are ISO (YYYY-MM-DD). Only rows that carry
    closing columns (AvgCH etc.) are indexed. Returns (index, meta) where
    meta records generated_at and the latest date per division, so a
    missing row can report exactly how stale the data is.
    """
    # The acquired feed is often stored gzipped only (parsed.json.gz,
    # 2-11 Dec 2026 run folders): reading plain parsed.json alone made
    # the consensus index silently empty for those days. Accept either.
    actual = parsed_path
    if not os.path.exists(actual) and os.path.exists(actual + ".gz"):
        actual = actual + ".gz"
    if not os.path.exists(actual):
        return {}, {"parsed_json": parsed_path, "exists": False}
    opener = gzip.open if actual.endswith(".gz") else open
    with opener(actual, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    index, latest = {}, {}
    for div, block in (doc.get("divisions") or {}).items():
        for row in block.get("rows") or []:
            date = row.get("Date")
            if date:
                latest[div] = max(latest.get(div, ""), str(date))
            if row.get("AvgCH") is None and row.get("AvgC>2.5") is None:
                continue
            key = (div, row.get("HomeTeam"), row.get("AwayTeam"), str(date))
            index[key] = row
    meta = {"parsed_json": actual, "exists": True,
            "generated_at": doc.get("generated_at"),
            "latest_date_by_division": latest,
            "n_closing_rows": len(index)}
    return index, meta


def _fd_number(row, col):
    try:
        value = row.get(col)
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def closing_price_from_football_data(pick, fd_index, fd_meta, fd_block, date_iso,
                                     devig_method="power"):
    """Closing price for one pick from the football-data consensus.

    Returns (entry_or_None, reason_or_None). The entry is compatible with
    clv_for_pick (reference="football_data_consensus"). See the module
    docstring for the supported markets and the HONEST LIMIT.
    """
    if not fd_block or not fd_block.get("covered"):
        reason = (fd_block or {}).get("reason") or \
            "fixture not covered by football-data (not one of the 21 divisions)"
        return None, f"football-data: {reason} -- cups, U21s and internationals are never covered"
    division = fd_block.get("division")
    home_fd = (fd_block.get("home_team") or {}).get("football_data_name")
    away_fd = (fd_block.get("away_team") or {}).get("football_data_name")
    if not division or not home_fd or not away_fd:
        return None, "football-data: fixture covered but division/team names missing from dryrun block"
    key = (division, home_fd, away_fd, date_iso)
    row = fd_index.get(key)
    if row is None:
        latest = (fd_meta.get("latest_date_by_division") or {}).get(division, "unknown")
        return None, (
            f"football-data: fixture not yet in the {division} CSVs "
            f"(latest data through {fd_block.get('data_through') or latest}); "
            f"the closing row appears only after the next daily refresh -- "
            f"time-gated, never guessed")
    fam = pick.get("market_family")
    outcome = str(pick.get("outcome") or "").strip()
    spec = str(pick.get("specifier") or "")
    consensus = {}
    closing_odds = None
    derived = False
    if fam == "1x2":
        col = {"Home": "AvgCH", "Draw": "AvgCD", "Away": "AvgCA"}.get(outcome)
        if col is None:
            return None, f"football-data: unparseable 1X2 outcome {outcome!r}"
        closing_odds = _fd_number(row, col)
        consensus = {"AvgCH": _fd_number(row, "AvgCH"), "AvgCD": _fd_number(row, "AvgCD"),
                     "AvgCA": _fd_number(row, "AvgCA"),
                     "MaxCH": _fd_number(row, "MaxCH"), "MaxCD": _fd_number(row, "MaxCD"),
                     "MaxCA": _fd_number(row, "MaxCA"),
                     "BFECH": _fd_number(row, "BFECH"), "BFECD": _fd_number(row, "BFECD"),
                     "BFECA": _fd_number(row, "BFECA")}
    elif fam in ("totals", "asian_totals"):
        m = re.search(r"total=(-?[\d.]+)", spec)
        if not m or float(m.group(1)) != 2.5:
            return None, ("football-data: closing columns cover Over/Under 2.5 "
                          f"only (this pick is total={m.group(1) if m else spec!r})")
        col = "AvgC>2.5" if outcome.startswith("Over") else ("AvgC<2.5" if outcome.startswith("Under") else None)
        if col is None:
            return None, f"football-data: unparseable totals outcome {outcome!r}"
        closing_odds = _fd_number(row, col)
        consensus = {"AvgC>2.5": _fd_number(row, "AvgC>2.5"),
                     "AvgC<2.5": _fd_number(row, "AvgC<2.5"),
                     "MaxC>2.5": _fd_number(row, "MaxC>2.5"),
                     "MaxC<2.5": _fd_number(row, "MaxC<2.5"),
                     "BFEC>2.5": _fd_number(row, "BFEC>2.5"),
                     "BFEC<2.5": _fd_number(row, "BFEC<2.5")}
    elif fam in ("double_chance", "draw_no_bet"):
        # No quoted DC/DNB close exists: derive the FAIR price from the
        # de-vigged AvgC 1X2 consensus. Flagged, never presented as quoted.
        # devig_method: "power" (default, the LIVE de-vig, D2 — power
        # de-vig via goat_pricing, which delegates to ladder.devig_power),
        # "proportional" (legacy) or "oo_epc" (P3, Goto et al. 2026 via
        # grading.devig_1x2_method); the method actually used is recorded
        # in the consensus block. A power path that is unavailable falls
        # back to proportional, saying so — never silently.
        avg_h, avg_d, avg_a = (_fd_number(row, c) for c in ("AvgCH", "AvgCD", "AvgCA"))
        if None in (avg_h, avg_d, avg_a):
            return None, "football-data: closing 1X2 consensus missing, cannot derive DC/DNB close"
        if devig_method == "power":
            if _pricing is None:
                p_home, p_draw, p_away, devig_used, devig_fallback = grading.devig_1x2_method(
                    avg_h, avg_d, avg_a, method="proportional")
                devig_fallback = "power-unavailable (goat_pricing not importable); proportional used"
            else:
                try:
                    p_home, p_draw, p_away = _pricing.power_devig_1x2(avg_h, avg_d, avg_a)
                    devig_used, devig_fallback = "power", None
                except Exception as exc:
                    p_home, p_draw, p_away, devig_used, devig_fallback = grading.devig_1x2_method(
                        avg_h, avg_d, avg_a, method="proportional")
                    devig_fallback = "power-error (%s); proportional used" % type(exc).__name__
        else:
            p_home, p_draw, p_away, devig_used, devig_fallback = grading.devig_1x2_method(
                avg_h, avg_d, avg_a, method=devig_method)
        consensus = {"AvgCH": avg_h, "AvgCD": avg_d, "AvgCA": avg_a,
                     "devigged_p_home": round(p_home, 4),
                     "devigged_p_draw": round(p_draw, 4),
                     "devigged_p_away": round(p_away, 4),
                     "devig_method": devig_used,
                     "devig_fallback": devig_fallback}
        derived = True
        if fam == "double_chance":
            dc = {"Home or Draw": "1X", "Home or Away": "12", "Draw or Away": "X2"}.get(outcome)
            if dc is None:
                return None, f"football-data: unparseable DC outcome {outcome!r}"
            closing_odds = grading.dc_fair_odds_from_1x2(p_home, p_draw, p_away)[dc]
        else:
            side = "home" if outcome.startswith("Home") else ("away" if outcome.startswith("Away") else None)
            if side is None:
                return None, f"football-data: unparseable DNB outcome {outcome!r}"
            p_win = p_home if side == "home" else p_away
            closing_odds = grading.dnb_fair_odds(p_win, p_draw)
    else:
        return None, (f"football-data: market family {fam!r} has no closing "
                      "columns in the division CSVs (1X2, Over/Under 2.5, and "
                      "DC/DNB derived from the 1X2 consensus only)")
    if closing_odds is None or closing_odds <= 1.0:
        return None, f"football-data: closing consensus value missing/invalid for {fam} {outcome!r}"
    return {
        "odds": closing_odds,
        "reference": "football_data_consensus",
        "source": f"football-data:closing_consensus:{division}",
        "retrieved_at": fd_meta.get("generated_at"),
        "consensus": consensus,
        "derived_from_closing_1x2_fair": derived,
        "honest_limit": FD_HONEST_LIMIT,
        "usable": True,
        "usable_why": "football-data consensus (average closing prices; no sharp line)",
    }, None


# ------------------------------------------- per-pick consensus recorder
def consensus_clv_for_pick(pick, fd_entry, fd_reason=None):
    """Per-pick football-data consensus CLV as its OWN field.

    Recorded beside the headline CLV (like sharp_clv), never instead of
    it: previously the consensus was only a fallback when no SportyBet
    close existed, so a pick with a bookie close carried no consensus
    row at all and the CLV hierarchy read football_data_consensus /
    soft_close as zero even where the feed had the fixture. Reference-
    only by standing rule -- consensus never becomes a pick, ranking or
    pricing input. Missing is never zero: no entry records
    not_available with the exact reason (uncovered fixture, unsupported
    family, or the closing row not yet in the acquired feed)."""
    if fd_entry is None:
        return {"consensus_clv": NOT_AVAILABLE,
                "reference": "football_data_consensus",
                "closing_source_tier": TIER_SOFT,
                "reference_only": True,
                "reason": fd_reason or "football-data consensus "
                          "unavailable for this pick"}
    row = clv_for_pick(pick, fd_entry)
    row["consensus_clv"] = row.pop("clv")
    row["consensus_clv_log"] = row.pop("clv_log", None)
    row["consensus_clv_linear"] = row.pop("clv_linear", None)
    row["consensus_clv_pct"] = row.pop("clv_pct", None)
    row["reference_only"] = True
    return row


def mean_consensus_clv(consensus_rows):
    """Mean per-pick consensus CLV (log form) + coverage.

    Reference-only coverage measurement: reported beside the headline
    SportyBet-tier CLV, never pooled into it. n (measurable) is always
    printed beside rows (considered)."""
    available = [r for r in consensus_rows
                 if r.get("consensus_clv") == "available"
                 and r.get("usable", True)
                 and r.get("consensus_clv_log") is not None]
    n = len(consensus_rows)
    logs = [r["consensus_clv_log"] for r in available]
    mean_log = (sum(logs) / len(logs)) if logs else None
    return {
        "n_picks": n,
        "n_with_consensus_close": len(available),
        "consensus_coverage": round(len(available) / n, 4) if n else 0.0,
        "mean_consensus_clv_log": round(mean_log, 4) if mean_log is not None else None,
        "mean_consensus_clv_pct": round(100.0 * mean_log, 2) if mean_log is not None else None,
        "reference": "football_data_consensus",
        "reference_only": True,
        "note": ("Football-data closing consensus (AvgC/MaxC/BFEC), "
                 "recorded per pick beside the headline CLV. Coverage "
                 "only -- never pooled, never a pick input."),
    }


# ------------------------------------------- denominator-consistent record
def _is_labelled_pick(pick):
    if pick.get("labelled") is True or pick.get("slip_eligible") is False:
        return True
    labels = pick.get("gate_labels")
    return isinstance(labels, (list, tuple)) and len(labels) > 0


def headline_picks(picks):
    """Headline picks as shipped, the one CLV denominator.

    Mirrors scoring.headline_rows: slip legs when in_slip is stamped,
    else the legacy F-349 basis (unlabelled rows). Kept here so every
    CLV surface (feed, rolling reader, scorecard) divides by the same
    picks instead of each inventing its own denominator."""
    rows = [p for p in (picks or []) if isinstance(p, dict)]
    if any(p.get("in_slip") is not None for p in rows):
        return [p for p in rows if p.get("in_slip")]
    return [p for p in rows if not _is_labelled_pick(p)]


def _tier_block(logs, denominator, recorded, absent_reason):
    n = len(logs)
    mean_log = (sum(logs) / n) if n else None
    if n:
        status, reason = "available", None
    elif not recorded:
        status, reason = NOT_AVAILABLE, absent_reason
    else:
        status = NOT_AVAILABLE
        reason = "no usable close recorded for this tier"
    return {
        "status": status,
        "reason": reason,
        "n": n,
        "denominator": denominator,
        "coverage_pct": (round(100.0 * n / denominator, 1)
                         if denominator else None),
        "mean_clv_log": round(mean_log, 4) if mean_log is not None else None,
        "mean_clv_pct": (round(100.0 * mean_log, 2)
                         if mean_log is not None else None),
    }


def clv_record(picks, prefiltered=False):
    """One CLV record over headline picks, tiers reported apart.

    Denominator: headline picks as shipped (headline_picks), the same
    for every tier, so coverage figures can be compared and pooled
    across days. SportyBet is the headline tier; consensus (football-
    data, reference only) and sharp (Pinnacle) sit beside it, never
    pooled in. A tier with no measured close is not_available with a
    null mean: an unmeasured tier must never read as a measured 0.
    Coverage 0.0% with n=0 over a real denominator is a counted gap,
    stated as such by status and reason. Pooling days: filter each
    day through headline_picks first and pass prefiltered=True, or a
    pooled in_slip stamp would silently drop every legacy day."""
    head = ([p for p in (picks or []) if isinstance(p, dict)]
            if prefiltered else headline_picks(picks))
    denominator = len(head)
    sportybet, consensus, sharp = [], [], []
    consensus_recorded = sharp_recorded = 0
    for p in head:
        row = p.get("clv")
        if (isinstance(row, dict) and row.get("clv") == "available"
                and row.get("usable", True)
                and isinstance(row.get("clv_log"), (int, float))
                and closing_source_tier(row) == TIER_SPORTYBET):
            sportybet.append(float(row["clv_log"]))
        row = p.get("consensus_clv")
        if isinstance(row, dict):
            consensus_recorded += 1
            if (row.get("consensus_clv") == "available"
                    and row.get("usable", True)
                    and isinstance(row.get("consensus_clv_log"),
                                   (int, float))):
                consensus.append(float(row["consensus_clv_log"]))
        row = p.get("sharp_clv")
        if isinstance(row, dict):
            sharp_recorded += 1
            if (row.get("sharp_clv") == "available"
                    and isinstance(row.get("sharp_clv_log"), (int, float))):
                sharp.append(float(row["sharp_clv_log"]))
    return {
        "denominator": denominator,
        "denominator_basis": "headline picks as shipped",
        "sportybet": _tier_block(
            sportybet, denominator, denominator,
            "no headline picks"),
        "consensus": _tier_block(
            consensus, denominator, consensus_recorded,
            "consensus CLV not recorded for these picks"),
        "sharp": _tier_block(
            sharp, denominator, sharp_recorded,
            "sharp CLV not recorded for these picks"),
    }
