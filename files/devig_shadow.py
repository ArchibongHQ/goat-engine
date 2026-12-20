#!/usr/bin/env python3
"""P0-5 devig shadow (14 Dec 2026, amended P0 approval).

LIVE since 14 Dec 2026 via p0_live/goat_pricing.devig_live (decides
True there; records here keep decides=False unless the live caller
flips it). Recomputes fair probabilities under Shin (3-way) with
power fallback, alongside power and proportional, and logs which
method produced the shadow number. Nothing here decides a price or a
selection; live de-vig stays power (goat_pricing.devig_live, D2).
``decides`` is False by construction on every record.

Solvers are NOT reimplemented: ladder.devig_shin / devig_power /
devig_proportional are the single implementation (goat_pricing D2
rule). If ladder is unavailable this fails loudly rather than
silently substituting proportional and calling it Shin.

Push-aware markets (AH whole/quarter lines, DNB, whole totals): two
prices identify only the conditional win/lose split given no push.
Push probability is NEVER derived from those same two prices. It may
be supplied from an independent source (e.g. a scoreline model) with
its source named; without it the record carries conditional
probabilities only and ``push_prob`` is None.

Calibration slope: on resolved rows, logistic recalibration
y ~ a + b*logit(p) per method. Perfect calibration is a=0, b=1;
b<1 means the method's probabilities are over-dispersed (longshots
too likely / favourites not likely enough), the signature
proportional removal is accused of.

Pre-registered promotion bar (R12, written before the shadow runs):
primary = paired Brier/log-loss vs the incumbent on all candidate
rows, day-clustered CI upper bound < 0; >=7 scored days and >=3,000
paired picks; family share <=35%; ROI reported with CI, never the
gate. Promotion is a human decision, never automatic.
"""
import hashlib
import json
import math
import os
import sys

PREREG = {
    "slice": "P0-5 devig shadow",
    "registered_wat": "2026-12-14",
    "shadow_method": "shin for 3-way books, power fallback; power otherwise",
    "comparators": ["power (live)", "proportional (legacy)"],
    "primary_metric": "paired Brier and log-loss vs incumbent, all candidate rows",
    "promotion_bar": "day-clustered CI upper bound < 0 AND >=7 scored days "
                     "AND >=3000 paired picks AND family share <=35%",
    "roi": "reported with CI, never the gate (R12)",
    "live_change": "none; promotion needs explicit human approval",
}
PREREG_HASH = hashlib.sha256(
    json.dumps(PREREG, sort_keys=True).encode()).hexdigest()[:16]

PUSH_FAMILIES = {"ah", "asian_handicap", "dnb", "draw_no_bet",
                 "whole_totals", "totals_whole"}


def _ladder():
    try:
        import ladder
        if hasattr(ladder, "devig_shin"):
            return ladder
    except Exception:
        pass
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "ladder.py")
    if os.path.exists(path):
        spec = importlib.util.spec_from_file_location("p05_ladder", path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "devig_shin"):
                return mod
    raise RuntimeError("devig_shadow: ladder.py unavailable; refusing "
                       "to substitute another solver and call it Shin")


def _check_odds(odds):
    if isinstance(odds, (str, bytes)) or not hasattr(odds, "__iter__"):
        raise ValueError("odds must be a list, got %r" % (odds,))
    out = [float(o) for o in odds]
    if len(out) < 2:
        raise ValueError("devig needs >=2 outcomes, got %r" % (odds,))
    for o in out:
        if not math.isfinite(o) or o <= 1.0:
            raise ValueError("odds must be finite and >1, got %r" % (o,))
    return out


def _is_push_capable(market):
    if market.get("push_capable") is not None:
        return bool(market["push_capable"])
    fam = str(market.get("family") or "").strip().lower()
    if fam in PUSH_FAMILIES:
        return True
    line = market.get("line")
    if fam in ("totals", "team_totals", "handicap") and line is not None:
        # whole line (2.0, 3.0, 0.0) can push; half/quarter cannot
        # fully push (quarter half-pushes: caller sets push_capable).
        return float(line) == int(float(line))
    return False


def shadow_record(market):
    """One shadow devig record for a market dict.

    market: {odds: [...], family, line?, outcomes?: [labels],
             model_p?: [per-outcome model probabilities],
             push_capable?: bool, push_prob?: float (independent
             source only), push_source?: str, fixture_id?, date?}
    """
    odds = _check_odds(market.get("odds"))
    ladder = _ladder()
    prop = [float(p) for p in ladder.devig_proportional(odds, k=1)]
    power = [float(p) for p in ladder.devig_power(odds, k=1)]

    push_capable = _is_push_capable(market)
    fallback = None
    # Non-partition outcome sets (14 Dec audit: 30/101 records,
    # booksum up to 9.40 -- excluded goals, goal bounds, double
    # chance, overlapping halves): Shin/power assume the outcomes
    # partition the result and produced "fair" prices like 0.15%
    # for a 1.15 shot. Fallback is the raw implied 1/odds, margin
    # included and labelled -- an honest upper bound, never a
    # fabricated fair price (metric_definitions).
    try:
        import metric_definitions as _md
        partition = _md.is_partition_book(odds)
    except Exception:
        partition = sum(1.0 / o for o in odds) <= 1.35
    fam = str(market.get("family") or "").strip().lower()
    if fam == "double_chance" and len(odds) == 3 and not partition:
        # DC covers overlap and sum to 2, so the fair cover is
        # 2q/sum(q) (goat_pricing.dc_margin_removed_implied). Raw
        # 1/odds keeps the full margin in and fails validator R33
        # on every DC pick (20 Dec 2026 board).
        total_q = sum(1.0 / o for o in odds)
        shadow = [2.0 / (o * total_q) for o in odds]
        method = "dc_margin_removed"
        prop, power = shadow, shadow
    elif not partition:
        raw = [1.0 / o for o in odds]
        shadow, method = raw, "raw_implied_no_devig"
        prop, power = raw, raw
        fallback = ("non-partition outcome set (booksum %.2f): "
                    "Shin/power invalid on overlapping outcomes; "
                    "raw implied fallback, margin included"
                    % sum(1.0 / o for o in odds))
    elif len(odds) == 3 and not push_capable:
        shin = ladder.devig_shin(odds, k=1)
        if shin is None:
            shadow, method = power, "power"
            fallback = "shin-undefined"
        else:
            shadow, method = [float(p) for p in shin], "shin"
    else:
        shadow, method = power, "power"
        if len(odds) == 3:
            fallback = "push-capable book: conditional power devig"

    rec = {
        "slice": "P0-5", "decides": False,
        "fixture_id": market.get("fixture_id"),
        "date": market.get("date"),
        "family": market.get("family"),
        "line": market.get("line"),
        "outcomes": market.get("outcomes"),
        "odds": odds,
        "booksum": round(sum(1.0 / o for o in odds), 6),
        "method": method, "fallback": fallback,
        "partition": partition,
        "basis": ("de-vigged fair (partition book)" if partition
                  else "margin-removed DC cover, covers sum to 2"
                  if method == "dc_margin_removed"
                  else "raw implied, margin included "
                       "(non-partition fallback)"),
        "shadow_p": [round(p, 6) for p in shadow],
        "power_p": [round(p, 6) for p in power],
        "proportional_p": [round(p, 6) for p in prop],
        # longshot shrinkage of shadow vs proportional, per outcome:
        # negative on longshots is the expected direction.
        "shadow_minus_proportional": [round(s - p, 6)
                                      for s, p in zip(shadow, prop)],
        "prereg_hash": PREREG_HASH,
    }
    model_p = market.get("model_p")
    if model_p is not None:
        if len(model_p) != len(odds):
            raise ValueError("model_p length != odds length")
        rec["edge_shadow"] = [round(float(m) - s, 6)
                              for m, s in zip(model_p, shadow)]
        rec["edge_proportional"] = [round(float(m) - p, 6)
                                    for m, p in zip(model_p, prop)]

    if push_capable and partition:
        if len(odds) != 2:
            raise ValueError("push-capable shadow expects the two "
                             "priced sides; got %d odds" % len(odds))
        # The two prices identify only the conditional split.
        rec["conditional_p"] = rec["shadow_p"]
        rec["push_capable"] = True
        push_prob = market.get("push_prob")
        source = str(market.get("push_source") or "")
        if push_prob is None:
            rec["push_prob"] = None
            rec["push_status"] = ("unknown: not derivable from the two "
                                  "prices; conditional only")
            rec["unconditional_p"] = None
        else:
            if not source or "price" in source.lower() \
                    or "odds" in source.lower() \
                    or "derived" in source.lower():
                raise ValueError(
                    "push_prob must come from an independent source "
                    "(named in push_source), never derived from the "
                    "same two prices")
            pp = float(push_prob)
            if not (0.0 <= pp < 1.0):
                raise ValueError("push_prob must be in [0,1)")
            rec["push_prob"] = pp
            rec["push_source"] = source
            rec["push_status"] = "external"
            rec["unconditional_p"] = [
                round(shadow[0] * (1.0 - pp), 6), round(pp, 6),
                round(shadow[1] * (1.0 - pp), 6)]  # win, push, lose
    return rec


# ------------------------------------------------------- calibration slope

def _logit(p):
    p = min(max(p, 1e-9), 1.0 - 1e-9)
    return math.log(p / (1.0 - p))


def _fit_recalibration(pairs):
    """Newton fit of y ~ a + b*logit(p). Returns (a, b) or None."""
    xs = [_logit(p) for p, _ in pairs]
    ys = [float(y) for _, y in pairs]
    a, b = 0.0, 1.0
    for _ in range(100):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, y in zip(xs, ys):
            mu = 1.0 / (1.0 + math.exp(-(a + b * x)))
            w = max(mu * (1.0 - mu), 1e-12)
            g0 += y - mu
            g1 += (y - mu) * x
            h00 += w
            h01 += w * x
            h11 += w * x * x
        det = h00 * h11 - h01 * h01
        if abs(det) < 1e-14:
            return None
        da = (h11 * g0 - h01 * g1) / det
        db = (h00 * g1 - h01 * g0) / det
        a += da
        b += db
        if abs(da) < 1e-10 and abs(db) < 1e-10:
            break
    return a, b


def calibration_report(resolved_rows, min_n=300):
    """Per-method calibration slope/Brier/log-loss on resolved rows.

    Row: {odds, outcome: index, date?, family?} — shadow, power and
    proportional probabilities are recomputed from the odds, so the
    comparison is on identical books. Each outcome of each book is a
    binary (p, y) pair. Below min_n books the report records, it
    does not judge (R12 bars are far larger; see PREREG).
    """
    methods = ("shadow", "power", "proportional")
    pairs = {m: [] for m in methods}
    brier_day = {m: {} for m in methods}  # date -> [sum sq err, n]
    n = skipped = 0
    for row in resolved_rows or []:
        try:
            rec = shadow_record(row)
            oi = int(row["outcome"])
            if not 0 <= oi < len(rec["odds"]):
                raise ValueError
        except (TypeError, ValueError, KeyError):
            skipped += 1
            continue
        if rec.get("push_capable") or not rec.get("partition", True):
            skipped += 1  # conditional / fallback probs are not
            continue       # scored as binary fair prices
        date = str(row.get("date") or "undated")
        for m, key in (("shadow", "shadow_p"), ("power", "power_p"),
                       ("proportional", "proportional_p")):
            for i, p in enumerate(rec[key]):
                y = 1 if i == oi else 0
                pairs[m].append((p, y))
                d = brier_day[m].setdefault(date, [0.0, 0])
                d[0] += (p - y) ** 2
                d[1] += 1
        n += 1
    out = {"slice": "P0-5", "n_books": n, "rows_skipped": skipped,
           "min_n": min_n, "prereg": PREREG, "prereg_hash": PREREG_HASH,
           "methods": {}}
    for m in methods:
        ps = pairs[m]
        if not ps:
            out["methods"][m] = None
            continue
        fit = _fit_recalibration(ps)
        out["methods"][m] = {
            "n_pairs": len(ps),
            "intercept": round(fit[0], 4) if fit else None,
            "slope": round(fit[1], 4) if fit else None,
            "brier": round(sum((p - y) ** 2 for p, y in ps) / len(ps), 6),
            "logloss": round(sum(
                -(y * math.log(max(p, 1e-12))
                  + (1 - y) * math.log(max(1 - p, 1e-12)))
                for p, y in ps) / len(ps), 6),
        }
    if n < min_n:
        out["status"] = "insufficient_data"
        out["verdict"] = ("Recorded, not judged: %d books < min_n=%d. "
                          "Live devig unchanged." % (n, min_n))
    else:
        out["status"] = "ok"
        out["verdict"] = ("Slope near 1 / intercept near 0 is "
                          "calibrated. Promotion still needs the R12 "
                          "bar and human approval; see prereg.")
    return out


def _read_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--markets", help="JSONL of markets -> shadow records")
    ap.add_argument("--resolved", help="JSONL of resolved rows -> "
                                       "calibration report")
    args = ap.parse_args(argv)
    if args.markets:
        for row in _read_jsonl(args.markets):
            print(json.dumps(shadow_record(row), sort_keys=True))
    if args.resolved:
        print(json.dumps(calibration_report(_read_jsonl(args.resolved)),
                         indent=2, sort_keys=True))
    if not args.markets and not args.resolved:
        ap.error("give --markets and/or --resolved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
