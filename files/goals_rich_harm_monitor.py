#!/usr/bin/env python3
"""P0-6 goals-rich harm monitor (14 Dec 2026, amended P0 approval).

Goals-rich went live on three_odds + goal_rush ahead of its >=14-day
shadow bar, so it gets an always-valid sequential monitor instead of
a fixed-horizon test that peeking would invalidate. The monitor
tracks the paired profit difference (with goals-rich minus without,
per unit stake, same fixtures/pool) and raises HARM the same day the
confidence sequence excludes material harm. It NEVER flips the kill
switch: kill_switch in slips_config global.goals_rich already exists,
flipping it is a human decision, and this module only recommends.

Method: betting confidence sequence (Waudby-Smith & Ramdas) on the
paired differences rescaled to [0,1] by a declared bound R
(|diff| <= R, validated, never clipped silently). Capital
K_t(mu) = prod(1 + lambda_i (x_i - mu)) with predictable GRAPA-style
lambda_i from past observations only; the (1-alpha) confidence
sequence is {mu : K_t(mu) < 1/alpha}, valid at every stopping time,
so daily checking does not inflate the false-alarm rate.

Pre-registered bars (R12, written before monitoring starts): see
PREREG. Primary = pooled three_odds+goal_rush; per-category is
secondary/descriptive. ROI is the monitored quantity here because
the question is harm from a ranking change, not promotion; any
promotion/doctrine decision still needs the R12 bar (paired
Brier/log-loss day-clustered CI, >=7 scored days, >=3,000 paired picks).
"""
import hashlib
import json
import math
import re
import sys

PREREG = {
    "slice": "P0-6 goals-rich harm monitor",
    "registered_wat": "2026-12-14",
    "categories": ["three_odds", "goal_rush"],
    "primary": "pooled paired profit diff (with - without), per unit stake",
    "alpha": 0.05,
    "delta_harm_per_unit": 0.02,
    "bound_R_per_unit": 3.0,
    "min_paired_units_for_harm_flag": 30,
    "harm_rule": "CS upper bound < -delta_harm => HARM, flag same day "
                 "with recommendation; kill switch flip is human-only",
    "promotion_bar_R12": "paired Brier/log-loss day-clustered CI upper "
                         "< 0 AND >=7 scored days AND >=3000 paired "
                         "picks AND family share <=35%; ROI never the gate",
}
PREREG_HASH = hashlib.sha256(
    json.dumps(PREREG, sort_keys=True).encode()).hexdigest()[:16]

ALPHA = PREREG["alpha"]
DELTA_HARM = PREREG["delta_harm_per_unit"]
BOUND_R = PREREG["bound_R_per_unit"]
MIN_N = PREREG["min_paired_units_for_harm_flag"]
CATEGORIES = tuple(PREREG["categories"])



_SYNTHETIC_SOURCES = ("synthetic", "test", "fake", "simulated",
                      "fixture", "mock")


def is_synthetic_event_id(event_id):
    """Test-fixture event ids never settle as live pairs.

    15 Dec 2026: sr:match:90000001.. rows labelled source=live sat
    in the live pending feed. Real Sportradar ids are 7-8 digits;
    the 900000xx block and 11111111 are the test-fixture convention
    across the suite, and short ids are not real matches."""
    text = str(event_id or "")
    digits = text.rsplit(":", 1)[-1]
    if not digits.isdigit():
        return bool(text) and not text.startswith("sr:match:")
    return (len(digits) < 7 or digits.startswith("1111")
            or re.fullmatch(r"900000\d\d", digits) is not None)


def is_synthetic_row(row):
    if not isinstance(row, dict):
        return False
    if row.get("synthetic") is True:
        return True
    if str(row.get("source") or "").strip().lower() in _SYNTHETIC_SOURCES:
        return True
    for side in ("with", "without"):
        leg = row.get(side)
        if isinstance(leg, dict) and is_synthetic_event_id(
                leg.get("eventId")):
            return True
    return is_synthetic_event_id(row.get("eventId")) \
        if row.get("eventId") else False

def pair_profit(odds, result):
    """Profit per unit stake: win -> odds-1, lose -> -1, push -> 0."""
    if result == "push":
        return 0.0
    if result == "win":
        o = float(odds)
        if not math.isfinite(o) or o <= 1.0:
            raise ValueError("odds must be >1, got %r" % (odds,))
        return o - 1.0
    if result == "lose":
        return -1.0
    raise ValueError("result must be win/lose/push, got %r" % (result,))


def paired_diff(row):
    """Paired diff from a row: explicit profits, or with/without legs.

    Row forms: {profit_with, profit_without} or
    {with: {odds, result}, without: {odds, result}}.
    """
    if "profit_with" in row and "profit_without" in row:
        return float(row["profit_with"]) - float(row["profit_without"])
    w, wo = row.get("with") or {}, row.get("without") or {}
    return (pair_profit(w.get("odds"), w.get("result"))
            - pair_profit(wo.get("odds"), wo.get("result")))


def _prefix_stats(xs):
    """Predictable mean/var before each obs (pseudo-obs x=0.5 seed)."""
    stats = []
    s, sq, n = 0.5, 0.25, 1
    for x in xs:
        mean = s / n
        var = max(sq / n - mean * mean, 1e-6)
        stats.append((mean, var))
        s += x
        sq += x * x
        n += 1
    return stats


def _log_capital(xs, stats, mu):
    if mu <= 0.0 or mu >= 1.0:
        return float("inf")
    lo = -0.9 / (1.0 - mu)   # keep 1+lambda(x-mu) > 0 for x in [0,1]
    hi = 0.9 / mu
    total = 0.0
    for x, (mean, var) in zip(xs, stats):
        lam = (mean - mu) / (var + (mean - mu) ** 2)
        lam = min(max(lam, lo), hi)
        total += math.log1p(lam * (x - mu))
    return total


def confidence_sequence(diffs, alpha=ALPHA, bound=BOUND_R):
    """Always-valid CS for the mean paired diff. Returns (lo, hi)."""
    if not diffs:
        return (None, None)
    for d in diffs:
        if not math.isfinite(d) or abs(d) > bound:
            raise ValueError(
                "paired diff %r outside declared bound +/-%s; declare "
                "a larger bound, do not clip" % (d, bound))
    xs = [(d + bound) / (2.0 * bound) for d in diffs]
    stats = _prefix_stats(xs)
    thresh = math.log(1.0 / alpha)
    grid = [i / 500.0 for i in range(1, 500)]
    inside = [mu for mu in grid
              if _log_capital(xs, stats, mu) < thresh]
    if not inside:
        # capital rejects every grid point (extreme data): CS is the
        # neighbourhood of the point estimate; report it as such.
        m = sum(xs) / len(xs)
        inside = [min(max(m, grid[0]), grid[-1])]
    lo_x, hi_x = inside[0], inside[-1]

    def refine(edge, step):
        # bisection outward from last inside grid point
        a = edge                    # inside
        b = edge + step             # maybe outside
        if b <= 0.0 or b >= 1.0:
            return min(max(b, 0.0), 1.0)
        if _log_capital(xs, stats, b) < thresh:
            return b
        for _ in range(40):
            mid = 0.5 * (a + b)
            if _log_capital(xs, stats, mid) < thresh:
                a = mid
            else:
                b = mid
        return a

    lo_x = refine(lo_x, -0.002)
    hi_x = refine(hi_x, 0.002)
    return (lo_x * 2.0 * bound - bound, hi_x * 2.0 * bound - bound)


def monitor(rows, kill_switch=None, alpha=ALPHA, delta=DELTA_HARM,
            bound=BOUND_R, min_n=MIN_N):
    """Harm report over paired rows.

    Row: {category, date?, profit_with/profit_without or with/without
    legs}. Rows outside three_odds/goal_rush are counted and ignored
    (goals-rich is not promoted there). kill_switch is the current
    config value if known; it is reported, never changed.

    Source separation (14 Dec 2026): rows labelled
    source="reconstructed" (backfilled from slips notes/candidate
    log, not recorded live at build) NEVER enter the primary pooled
    verdict or its min-n count; they are summarised separately under
    report["reconstructed"] so a backfill can inform but cannot
    manufacture or dilute a HARM/OK verdict. Unlabelled rows are
    live (the paired feed writes source="live").
    """
    by_cat = {c: [] for c in CATEGORIES}
    recon_by_cat = {c: [] for c in CATEGORIES}
    ignored = invalid = quarantined_synthetic = 0
    excluded_identical = excluded_duplicate = 0
    seen_pairs = set()
    days = set()
    for row in rows or []:
        cat = str((row or {}).get("category") or "")
        if cat not in by_cat:
            ignored += 1
            continue
        if is_synthetic_row(row):
            # Quarantined, never primary: synthetic rows labelled
            # live must not manufacture or dilute a harm verdict.
            quarantined_synthetic += 1
            continue
        _w, _wo = row.get("with") or {}, row.get("without") or {}
        def _key(leg):
            return (str(leg.get("eventId")), str(leg.get("market")),
                    str(leg.get("outcome")),
                    str(leg.get("specifier")))
        _recon = str(row.get("source") or "live") == "reconstructed"
        if not _recon and (row.get("informative") is False or (
                _w.get("eventId") and _wo.get("eventId")
                and _key(_w) == _key(_wo))):
            excluded_identical += 1
            continue
        if not _recon and _w.get("eventId") and _wo.get("eventId"):
            pair_key = (str(row.get("date")), _key(_w), _key(_wo))
            if pair_key in seen_pairs:
                excluded_duplicate += 1
                continue
            seen_pairs.add(pair_key)
        try:
            diff = paired_diff(row)
        except (TypeError, ValueError, KeyError):
            invalid += 1
            continue
        if str(row.get("source") or "live") == "reconstructed":
            recon_by_cat[cat].append(diff)
            continue
        by_cat[cat].append(diff)
        if row.get("date"):
            days.add(str(row["date"]))

    def summarise(diffs):
        if not diffs:
            return {"n": 0, "status": "INSUFFICIENT"}
        lo, hi = confidence_sequence(diffs, alpha=alpha, bound=bound)
        mean = sum(diffs) / len(diffs)
        if len(diffs) < min_n:
            status = "INSUFFICIENT"
        elif hi < -delta:
            status = "HARM"
        elif hi < 0.0 or mean < -delta:
            status = "WATCH"
        else:
            status = "OK"
        return {"n": len(diffs), "mean_diff_per_unit": round(mean, 6),
                "cs_lo": round(lo, 6), "cs_hi": round(hi, 6),
                "status": status}

    pooled = by_cat["three_odds"] + by_cat["goal_rush"]
    primary = summarise(pooled)
    recon_pooled = recon_by_cat["three_odds"] + recon_by_cat["goal_rush"]
    report = {
        "slice": "P0-6", "decides": False,
        "status": primary["status"],
        "primary_pooled": primary,
        "n_live_paired_units": len(pooled),
        "n_reconstructed_paired_units": len(recon_pooled),
        "reconstructed": {
            "pooled": summarise(recon_pooled),
            "by_category": {c: summarise(recon_by_cat[c])
                            for c in CATEGORIES},
            "note": "reconstructed backfill only; excluded from the "
                    "primary verdict and its min-n gate, never mixed "
                    "silently with live pairs",
        },
        "by_category": {c: summarise(by_cat[c]) for c in CATEGORIES},
        "scored_days": len(days),
        "n_quarantined_synthetic": quarantined_synthetic,
        "n_excluded_identical_pairs": excluded_identical,
        "n_excluded_duplicate_pairs": excluded_duplicate,
        "rows_ignored_other_category": ignored,
        "rows_invalid": invalid,
        "alpha": alpha, "delta_harm_per_unit": delta, "bound_R": bound,
        "kill_switch_current": kill_switch,
        "prereg": PREREG, "prereg_hash": PREREG_HASH,
    }
    if primary["status"] == "HARM":
        report["recommendation"] = (
            "HARM: goals-rich paired profit is below -%.3f/unit with "
            "always-valid %.0f%% confidence (n=%d). Flag to the owner "
            "SAME DAY. Recommendation: flip slips_config "
            "global.goals_rich.kill_switch=true (human decision; this "
            "monitor never flips it) pending review."
            % (delta, (1 - alpha) * 100, primary["n"]))
    elif primary["status"] == "WATCH":
        report["recommendation"] = (
            "WATCH: point estimate or CS suggests possible harm but "
            "material harm (-%.3f/unit) is not established. Keep "
            "monitoring daily; no config change." % delta)
    elif primary["status"] == "INSUFFICIENT":
        report["recommendation"] = (
            "INSUFFICIENT paired units (n=%d < %d) to flag harm; "
            "keep collecting paired with/without settlements."
            % (primary["n"], min_n))
    else:
        report["recommendation"] = (
            "OK: no material harm established. Keep monitoring; "
            "promotion/doctrine decisions still need the R12 bar.")
    return report


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--paired", required=True,
                    help="JSONL of paired with/without rows")
    ap.add_argument("--kill-switch", choices=("true", "false"),
                    help="current config value, reported only")
    ap.add_argument("--exit-on-harm", action="store_true",
                    help="exit 2 on HARM (for cron alerting)")
    args = ap.parse_args(argv)
    rows = []
    with open(args.paired, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    ks = {"true": True, "false": False}.get(args.kill_switch)
    report = monitor(rows, kill_switch=ks)
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.exit_on_harm and report["status"] == "HARM":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
