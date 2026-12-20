#!/usr/bin/env python3
"""Sample aware calibration ladder for the combined reports work.

Peter ordered on 20 December 2026 that every recommendation in the
DeepSeek engine and story selector audit must be implemented. The
seventh recommendation says that the calibration method must be chosen
by the number of resolved picks in each market family, not by the
number of calendar days that have passed. The reason is plain. A method
that fits many bends in a curve needs many resolved picks, or it will
learn noise and then speak with false confidence in the tails, which
is exactly where the high odds slips live.

The ladder in this module is the live rule, and it is wired into the
daily learning health check so the morning review prints it for every
family. The rungs are these. A family with fewer than three hundred
resolved picks keeps the interim band map, and the report prints the
sample size so nobody mistakes the band map for a fitted result. A
family with at least three hundred and fewer than one thousand
resolved picks fits beta calibration, which is a three parameter map
that bends a stated chance toward the observed rate without needing
thousands of picks. A family with at least one thousand resolved
picks may use isotonic calibration, which is a step shaped map with
many bends, but only when the reliability picture shows a non monotone
pattern that beta calibration cannot capture. In every other case the
family stays on beta calibration.

Fitting is chronological. The earlier part of the sample fits the map
and the later part judges it, because judging a map on the same rows
that fitted it would flatter the map. The promotion bar is registered
here in advance. A fitted map may replace the interim band map for a
family only when its held out log loss is lower than the interim
stated chance log loss, when its calibration slope sits between zero
point eight and one point two, and when no other family got worse
under its own fitted map in the same review. The module reports that
decision. It never changes a pick by itself, because changing a
printed chance is a doctrine change that Peter approves, and the
existing calibration gate already judges candidate maps before they
ship. What this module removes is the old calendar rule. Nobody can
now say that thirty days have passed, therefore the curve is fitted.
The sample size decides, and the sample size is printed.
"""

import math

BETA_MIN_N = 300
ISOTONIC_MIN_N = 1000
HOLDOUT_FRACTION = 0.25
SLOPE_LOW = 0.8
SLOPE_HIGH = 1.2

PROMOTION_BAR = {
    "held_out_log_loss_must_beat_interim": True,
    "calibration_slope_between": [SLOPE_LOW, SLOPE_HIGH],
    "no_family_may_get_worse": True,
    "method_chosen_by": "resolved picks per family, never calendar days",
}


def _clip(p):
    return min(0.999999, max(0.000001, float(p)))


def _logit(p):
    p = _clip(p)
    return math.log(p / (1.0 - p))


def _sigmoid(x):
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def method_for_sample(n_resolved, non_monotone=False):
    """Return the calibration method name for one family sample size.

    The number of resolved picks is the only input that chooses the
    rung. The non monotone flag only matters at one thousand picks or
    more, where it decides between beta and isotonic calibration.
    """
    n = int(n_resolved or 0)
    if n < BETA_MIN_N:
        return "interim_band_map"
    if n < ISOTONIC_MIN_N:
        return "beta"
    return "isotonic" if non_monotone else "beta"


def beta_calibrate(p, a, b, c):
    """Apply the three parameter beta calibration map to one chance.

    The map reads the stated chance through its log odds in both
    directions, which lets it correct a curve that is too confident at
    one end and too timid at the other end with only three numbers.
    """
    p = _clip(p)
    return _sigmoid(a * math.log(p) - b * math.log(1.0 - p) + c)


def _log_loss(pairs, predict):
    total = 0.0
    for p, y in pairs:
        q = _clip(predict(p))
        total += -(y * math.log(q) + (1 - y) * math.log(1.0 - q))
    return total / len(pairs) if pairs else None


def fit_beta(pairs):
    """Fit beta calibration by simple hill climbing on log loss.

    The starting point is the identity map, which changes nothing, and
    the search only accepts a step that lowers the training log loss.
    That keeps the fit honest on a few hundred rows and needs no
    outside library.
    """
    params = [1.0, 1.0, 0.0]
    best = _log_loss(pairs, lambda p: beta_calibrate(p, *params))
    step = 0.5
    while step > 0.0005:
        improved = False
        for i in range(3):
            for sign in (1.0, -1.0):
                trial = list(params)
                trial[i] += sign * step
                loss = _log_loss(
                    pairs, lambda p, t=trial: beta_calibrate(p, *t))
                if loss is not None and loss < best - 1e-12:
                    params, best, improved = trial, loss, True
        if not improved:
            step /= 2.0
    return {"a": params[0], "b": params[1], "c": params[2],
            "train_log_loss": best}


def fit_isotonic(pairs):
    """Fit isotonic calibration with the pool adjacent violators rule.

    The result is a list of blocks. Each block carries the highest
    stated chance in the block and the observed rate in the block, and
    the rates never fall as the stated chance rises.
    """
    ordered = sorted(pairs, key=lambda row: row[0])
    blocks = []
    for p, y in ordered:
        blocks.append([p, float(y), 1])
        while len(blocks) > 1 and (
                blocks[-2][1] / blocks[-2][2]
                > blocks[-1][1] / blocks[-1][2]):
            top = blocks.pop()
            blocks[-1][0] = top[0]
            blocks[-1][1] += top[1]
            blocks[-1][2] += top[2]
    return [{"up_to": round(block[0], 6),
             "rate": round(block[1] / block[2], 6),
             "n": block[2]} for block in blocks]


def isotonic_predict(blocks, p):
    for block in blocks:
        if p <= block["up_to"]:
            return block["rate"]
    return blocks[-1]["rate"] if blocks else p


def looks_non_monotone(pairs, bins=5):
    """Say whether the observed rate falls as the stated chance rises.

    The sample is split into equal count bins by stated chance. If a
    later bin wins less often than an earlier bin by more than five
    points, the pattern is non monotone and beta calibration, which
    can only bend one way, cannot capture it.
    """
    if len(pairs) < bins * 20:
        return False
    ordered = sorted(pairs, key=lambda row: row[0])
    rates = []
    size = len(ordered) // bins
    for i in range(bins):
        chunk = ordered[i * size:(i + 1) * size] if i < bins - 1 \
            else ordered[i * size:]
        rates.append(sum(y for _, y in chunk) / len(chunk))
    return any(rates[i] - rates[i + 1] > 0.05
               for i in range(len(rates) - 1))


def calibration_slope(pairs, predict):
    """Return the slope of observed outcome on predicted log odds.

    A slope near one means the spread of the stated chances matches
    reality. A slope well below one means the chances are too spread
    out, which is the usual shape of overconfidence.
    """
    xs = [_logit(predict(p)) for p, _ in pairs]
    ys = [float(y) for _, y in pairs]
    if len(xs) < 3:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return None
    return sum((x - mean_x) * (y - mean_y)
               for x, y in zip(xs, ys)) / denom


def ladder_for_pairs(pairs):
    """Run the full ladder on one family of resolved picks.

    Each pair is a stated chance between zero and one and an outcome
    of one for a win or zero for a loss, in chronological order. The
    returned record names the method, the sample size in plain
    numbers, the held out log loss of the fitted map and of the
    interim stated chance, the calibration slope, and whether the
    registered promotion bar is met. The record is the evidence. It
    does not change any pick.
    """
    clean = [(_clip(p), int(y)) for p, y in pairs or []
             if p is not None and y in (0, 1)]
    n = len(clean)
    non_monotone = looks_non_monotone(clean)
    method = method_for_sample(n, non_monotone=non_monotone)
    record = {
        "n_resolved": n,
        "method": method,
        "non_monotone": non_monotone,
        "promotion_bar": PROMOTION_BAR,
        "promotable": False,
        "reason": "",
    }
    if method == "interim_band_map":
        record["reason"] = (
            "The family has %d resolved picks, which is below the "
            "three hundred pick rung, so the interim band map stays "
            "and is reported as a prior, not as a fitted result." % n)
        return record
    split = max(1, int(round(n * (1.0 - HOLDOUT_FRACTION))))
    train, held = clean[:split], clean[split:]
    if not held:
        record["reason"] = "No held out rows exist, so no fit is judged."
        return record
    if method == "beta":
        fit = fit_beta(train)
        predict = lambda p: beta_calibrate(  # noqa: E731
            p, fit["a"], fit["b"], fit["c"])
        record["beta_params"] = {key: round(fit[key], 6)
                                 for key in ("a", "b", "c")}
    else:
        blocks = fit_isotonic(train)
        predict = lambda p: isotonic_predict(blocks, p)  # noqa: E731
        record["isotonic_blocks"] = blocks
    record["n_train"] = len(train)
    record["n_held_out"] = len(held)
    record["held_out_log_loss_fitted"] = round(
        _log_loss(held, predict), 6)
    record["held_out_log_loss_interim"] = round(
        _log_loss(held, lambda p: p), 6)
    slope = calibration_slope(held, predict)
    record["calibration_slope"] = round(slope, 6) \
        if slope is not None else None
    beats = (record["held_out_log_loss_fitted"]
             < record["held_out_log_loss_interim"])
    slope_ok = slope is not None and SLOPE_LOW <= slope <= SLOPE_HIGH
    record["promotable"] = bool(beats and slope_ok)
    if record["promotable"]:
        record["reason"] = (
            "The fitted map beat the interim stated chance on held "
            "out rows and the calibration slope sits inside the "
            "registered band, so the map is eligible for the "
            "calibration gate and for owner approval. It does not "
            "ship by itself.")
    else:
        record["reason"] = (
            "The fitted map did not clear the registered promotion "
            "bar on held out rows, so the interim band map stays for "
            "this family and the shortfall is printed, not hidden.")
    return record


def ladder_for_picks(picks):
    """Run the ladder for every market family in scored pick rows.

    Rows follow the same shape the calibration diagnostics already
    read. The family comes from the market family field, the stated
    chance comes from the raw probability field in percent with the
    confidence field as fallback, and only decisive grades count,
    because a push is not a win or a loss.
    """
    by_family = {}
    for row in picks or []:
        grade = (row.get("grade") or {}).get("outcome")
        if grade not in ("W", "L"):
            continue
        p = row.get("raw_prob")
        if p is None:
            p = row.get("confidence")
        if p is None:
            continue
        try:
            p = float(p)
        except (TypeError, ValueError):
            continue
        if p > 1.0:
            p = p / 100.0
        family = row.get("market_family") or "unknown"
        by_family.setdefault(family, []).append(
            (p, 1 if grade == "W" else 0))
    families = {family: ladder_for_pairs(rows)
                for family, rows in sorted(by_family.items())}
    any_worse = any(
        record.get("held_out_log_loss_fitted") is not None
        and record["held_out_log_loss_fitted"]
        > record["held_out_log_loss_interim"]
        for record in families.values())
    if any_worse:
        for record in families.values():
            if record["promotable"]:
                record["promotable"] = False
                record["reason"] = (
                    "Another family got worse under its fitted map "
                    "in this review, and the registered bar says no "
                    "family may get worse, so promotion waits.")
    return {"families": families,
            "promotion_bar": PROMOTION_BAR,
            "any_family_worse": any_worse}


def render_text(report):
    """Render the ladder as plain sentences for the morning review."""
    lines = ["Calibration ladder, chosen by resolved picks per family, "
             "never by calendar days:"]
    families = (report or {}).get("families") or {}
    if not families:
        lines.append("  No decisive scored picks were available, so "
                     "every family stays on the interim band map.")
    for family, record in families.items():
        lines.append(
            "  %s: %d resolved picks, method %s. %s"
            % (family, record["n_resolved"], record["method"],
               record["reason"]))
    return "\n".join(lines)
