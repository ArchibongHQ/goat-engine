#!/usr/bin/env python3
"""Calibration diagnostics for the 06:30 review — the TRIPTYCH (P5, staged).

Approved by Peter 1 Dec 2026 ~19:50 WAT (arXiv proposal P5, diagnostics stage).
DIAGNOSTICS ONLY: no fitted model, no temperature map, no weight moves.
The fitted 1-parameter temperature scaling on logit(p) belongs to A8 at the
30-day gate; this module only *measures* calibration so the gate has
something honest to judge. Nothing here changes any exit code, any pick,
or any slip.

What it is (Dimitriadis, Gneiting, Jordan & Vogel 2023, arXiv:2301.10803 —
"The Triptych"): for every market family, three views of the same scored
picks, plus the Murphy decomposition of the mean (Brier) score:

  1. RELIABILITY DIAGRAM (CORP / PAV-binned). The forecast probabilities
     are recalibrated by isotonic regression (pool adjacent violators —
     the CORP approach: consistent, optimally binned, reproducible).
     The diagram plots, per PAV block, the mean forecast against the
     empirical frequency. Fixed 10%-bin ECE is NOT used: with ~180
     picks/day the bin counts are thin and noisy, and fixed bins are
     arbitrary (Błasiok & Nakkiran 2023, arXiv:2309.12236).
  2. ROC CURVE (+ AUC) on the decisive picks — discrimination, i.e.
     whether the forecasts rank winners above losers at all.
  3. MURPHY DIAGRAM: mean elementary score against the market reference
     across cost-loss thresholds theta. Elementary score (Ehm et al.
     2016, as used in the triptych), normalised so its theta-integral
     reproduces the Brier score exactly:
         S_theta(p, y) = 2*theta       if theta <  p and y = 0
                       = 2*(1-theta)   if theta >= p and y = 1
                       = 0             otherwise
     (a threshold decision at cost-loss ratio theta). The plotted
     difference is ours minus the market reference (1/odds); negative
     means our forecasts beat the market at that threshold.
  4. MCB / DSC / UNC decomposition of the mean Brier score (Murphy):
         Brier = MCB - DSC + UNC
     with UNC = ybar*(1-ybar) (the base-rate score), DSC = UNC - Brier(xhat)
     (discrimination: what the PAV-recalibrated forecast earns over the
     base rate), MCB = Brier(p) - Brier(xhat) (miscalibration: what the
     raw forecasts lose to their own recalibration). The identity holds
     exactly by construction and is asserted in the tests. A systematic
     shift of all confidences (e.g. +10pts) shows up as MCB, not DSC:
     the shift is monotone, so the PAV recalibration (hence DSC) barely
     moves while the raw Brier worsens — that is the P5 acceptance test.

Population (same as panel.py Brier, documented, not silently widened):
  - Decisive picks only: grade W -> y=1, L -> y=0. Pushes (P) and half
    results (V/U) are EXCLUDED — they are not binary outcomes, and
    scoring them at 0.5 would be a modelling choice, not a measurement.
    Counts of excluded rows are reported, never hidden.
  - Forecast p = raw_prob/100 (the board's stated chance BEFORE the band
    discount — the fit input), falling back to confidence/100. Rows with
    neither, or with p outside (0, 1), are skipped and counted.
  - Reference q = 1/odds (raw implied probability of the price taken —
    the same reference panel.py uses; NOT de-vigged, and flagged as such
    wherever it is printed).
  - Minimum n: fewer than 10 decisive picks -> status "insufficient_data",
    no AUC / decomposition (a number from 6 picks is noise, not a
    diagnostic). 10-29 decisive -> computed but flagged "thin".

SmoothECE (Błasiok & Nakkiran 2023): kernel-smoothed calibration error,
  smECE = mean_i | c_hat(p_i) - p_i |, where c_hat is the Nadaraya-Watson
  kernel regression of y on p with a Gaussian kernel and a Silverman
  bandwidth (floored at 0.02, capped at 0.15). It replaces the fixed-bin
  ECE everywhere in this report. No bin edges, no bin-count noise.

Stdlib only. Pure functions; the 06:30 review path (learning_health_check)
imports triptych_for_picks() and prints render_text(). See the staged
patch_05 for the wiring.
"""

import math

MIN_N = 10
THIN_N = 30

# --------------------------------------------------------------------------
# Population
# --------------------------------------------------------------------------

def decisive_pairs(picks, p_field="raw_prob"):
    """(pairs, skipped) for one family's pick rows.

    pairs: list of {"p": float, "y": int, "q": float|None, "eventId": str}.
    A row is decisive when grade is W (y=1) or L (y=0). Pushes and half
    results are excluded (counted in skipped, with the reason).
    """
    pairs, skipped = [], {"push_or_half": 0, "no_probability": 0,
                          "bad_probability": 0, "no_grade": 0}
    for row in picks or []:
        grade = (row.get("grade") or {}).get("outcome")
        if grade in ("P", "V", "U"):
            skipped["push_or_half"] += 1
            continue
        if grade == "W":
            y = 1
        elif grade == "L":
            y = 0
        else:
            skipped["no_grade"] += 1
            continue
        p = row.get(p_field)
        if p is None:
            p = row.get("confidence")
        if p is None:
            skipped["no_probability"] += 1
            continue
        try:
            p = float(p)
        except (TypeError, ValueError):
            skipped["bad_probability"] += 1
            continue
        if p > 1.0:  # raw_prob / confidence are recorded 0-100
            p = p / 100.0
        if not (0.0 < p < 1.0):
            skipped["bad_probability"] += 1
            continue
        odds = row.get("odds")
        try:
            q = 1.0 / float(odds) if odds else None
        except (TypeError, ValueError):
            q = None
        if q is not None and not (0.0 < q < 1.0):
            q = None
        pairs.append({"p": p, "y": y, "q": q, "eventId": row.get("eventId")})
    return pairs, skipped


# --------------------------------------------------------------------------
# PAV (pool adjacent violators) — isotonic regression of y on p
# --------------------------------------------------------------------------

def pav_fit(pairs):
    """Isotonic (non-decreasing) fit of y on p, aligned to input order.

    Returns (fitted, blocks): fitted[i] is the recalibrated value for
    pairs[i]; blocks is a list of {"p_mean","p_min","p_max","y_mean","n"}
    in increasing-p order (the CORP reliability bins). Equal-p rows are
    grouped before pooling so the result does not depend on input order.
    """
    if not pairs:
        return [], []
    order = sorted(range(len(pairs)), key=lambda i: pairs[i]["p"])
    # Group equal p values (within 1e-12) into single blocks first.
    groups = []  # [p, sum_y, n, [indices]]
    for i in order:
        p, y = pairs[i]["p"], pairs[i]["y"]
        if groups and abs(groups[-1][0] - p) < 1e-12:
            groups[-1][1] += y
            groups[-1][2] += 1
            groups[-1][3].append(i)
        else:
            groups.append([p, y, 1, [i]])
    # Pool adjacent violators on block means (weighted by n).
    stack = []  # each: [sum_y, n, p_sum, [indices]]
    for p, sum_y, n, idxs in groups:
        stack.append([sum_y, n, p * n, list(idxs)])
        while len(stack) >= 2 and (stack[-2][0] / stack[-2][1]
                                   > stack[-1][0] / stack[-1][1] + 1e-12):
            b = stack.pop()
            a = stack.pop()
            stack.append([a[0] + b[0], a[1] + b[1], a[2] + b[2],
                          a[3] + b[3]])
    fitted = [None] * len(pairs)
    blocks = []
    for sum_y, n, p_sum, idxs in stack:
        y_mean = sum_y / n
        for i in idxs:
            fitted[i] = y_mean
        ps = [pairs[i]["p"] for i in idxs]
        blocks.append({"p_mean": round(p_sum / n, 4),
                       "p_min": round(min(ps), 4), "p_max": round(max(ps), 4),
                       "y_mean": round(y_mean, 4), "n": n})
    return fitted, blocks


def brier_score(pairs, key="p"):
    """Mean (p - y)^2 over pairs (key "p" for the forecast, "q" for the ref)."""
    vals = [(r[key] - r["y"]) ** 2 for r in pairs
            if r.get(key) is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


# --------------------------------------------------------------------------
# MCB / DSC / UNC decomposition (Murphy) of the mean Brier score
# --------------------------------------------------------------------------

def mcb_dsc_unc(pairs):
    """{"brier","brier_recal","mcb","dsc","unc","identity_residual"}.

    Brier = MCB - DSC + UNC, exactly by construction (residual ~1e-12).
    MCB >= 0 up to numerical error: the PAV fit is the L2-optimal
    monotone recalibration, so it cannot score worse than the raw p.
    """
    n = len(pairs)
    if n == 0:
        return {"brier": None, "brier_recal": None, "mcb": None,
                "dsc": None, "unc": None, "identity_residual": None}
    fitted, _ = pav_fit(pairs)
    brier = sum((r["p"] - r["y"]) ** 2 for r in pairs) / n
    brier_recal = sum((f - r["y"]) ** 2 for f, r in zip(fitted, pairs)) / n
    ybar = sum(r["y"] for r in pairs) / n
    unc = ybar * (1.0 - ybar)
    mcb = brier - brier_recal
    dsc = unc - brier_recal
    if mcb < 0 and mcb > -1e-9:  # numerical dust only
        mcb = 0.0
    return {"brier": round(brier, 4), "brier_recal": round(brier_recal, 4),
            "mcb": round(mcb, 4), "dsc": round(dsc, 4), "unc": round(unc, 4),
            "identity_residual": round(
                brier - (mcb - dsc + unc), 9)}


# --------------------------------------------------------------------------
# SmoothECE (kernel-smoothed calibration error)
# --------------------------------------------------------------------------

def _silverman_bandwidth(ps):
    n = len(ps)
    if n < 2:
        return 0.05
    mean = sum(ps) / n
    sd = math.sqrt(sum((p - mean) ** 2 for p in ps) / (n - 1))
    srt = sorted(ps)
    q1 = srt[n // 4]
    q3 = srt[(3 * n) // 4]
    iqr = q3 - q1
    scale = min(sd, iqr / 1.34) if iqr > 0 else sd
    if scale <= 0:
        return 0.05
    h = 0.9 * scale * n ** (-0.2)
    return min(0.15, max(0.02, h))


def smooth_ece(pairs, bandwidth=None):
    """Kernel-smoothed ECE: mean |c_hat(p_i) - p_i|.

    c_hat is Nadaraya-Watson with a Gaussian kernel. Returns None when
    there are no pairs. The bandwidth is Silverman (floored 0.02, capped
    0.15) unless given; the bandwidth used is reported beside the value
    by smooth_ece_report().
    """
    if not pairs:
        return None
    h = bandwidth if bandwidth is not None else _silverman_bandwidth(
        [r["p"] for r in pairs])
    if h <= 0:
        return None
    total = 0.0
    for r in pairs:
        num = den = 0.0
        for s in pairs:
            w = math.exp(-0.5 * ((r["p"] - s["p"]) / h) ** 2)
            num += w * s["y"]
            den += w
        c_hat = num / den if den > 0 else r["y"]
        total += abs(c_hat - r["p"])
    return total / len(pairs)


def smooth_ece_report(pairs):
    """{"smooth_ece", "bandwidth", "n"} — the value with its bandwidth."""
    if not pairs:
        return {"smooth_ece": None, "bandwidth": None, "n": 0}
    h = _silverman_bandwidth([r["p"] for r in pairs])
    return {"smooth_ece": round(smooth_ece(pairs, bandwidth=h), 4),
            "bandwidth": round(h, 4), "n": len(pairs)}


# --------------------------------------------------------------------------
# ROC curve + AUC (decisive pairs only)
# --------------------------------------------------------------------------

def roc_curve(pairs):
    """{"auc", "points": [{"threshold","fpr","tpr"}], "n_pos", "n_neg"}.

    AUC is None (with the reason in "auc_note") when the sample is
    single-class — a ROC curve does not exist then, and 0.5 would be a
    lie. Thresholds are the distinct forecast values, descending.
    """
    pos = sum(1 for r in pairs if r["y"] == 1)
    neg = len(pairs) - pos
    if pos == 0 or neg == 0:
        return {"auc": None, "auc_note": "single-class sample (all %s)"
                % ("wins" if pos else "losses"),
                "points": [], "n_pos": pos, "n_neg": neg}
    thresholds = sorted({r["p"] for r in pairs}, reverse=True)
    points = []
    for t in thresholds:
        tp = sum(1 for r in pairs if r["y"] == 1 and r["p"] >= t)
        fp = sum(1 for r in pairs if r["y"] == 0 and r["p"] >= t)
        points.append({"threshold": round(t, 4),
                       "fpr": round(fp / neg, 4), "tpr": round(tp / pos, 4)})
    # AUC by the trapezoid rule over (0,0) -> points (sorted by fpr) -> (1,1).
    pts = sorted([(p["fpr"], p["tpr"]) for p in points])
    pts = [(0.0, 0.0)] + pts + [(1.0, 1.0)]
    auc = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        auc += (x1 - x0) * (y0 + y1) / 2.0
    return {"auc": round(auc, 4), "auc_note": None, "points": points,
            "n_pos": pos, "n_neg": neg}


# --------------------------------------------------------------------------
# Murphy diagram (mean elementary score vs the market reference)
# --------------------------------------------------------------------------

def elementary_score(p, y, theta):
    """S_theta(p, y) for a binary outcome (see module docstring).

    Integral over theta in [0, 1] reproduces the Brier score exactly:
    int S_theta d theta = (p - y)^2. Verified numerically in the tests.
    """
    if y == 1:
        return 2.0 * (1.0 - theta) if theta >= p else 0.0
    return 2.0 * theta if theta < p else 0.0


def murphy_diagram(pairs, thetas=None):
    """[{"theta","ours","market","diff"}] over the theta grid.

    "ours" is the mean elementary score of the board forecasts;
    "market" the same for the reference q = 1/odds (rows without a q
    are excluded from BOTH columns, so the comparison is like-for-like);
    "diff" = ours - market (negative = we beat the market at theta).
    """
    if thetas is None:
        thetas = [round(0.05 * i, 2) for i in range(1, 20)]
    rows = [r for r in pairs if r.get("q") is not None]
    out = []
    for theta in thetas:
        ours = ([elementary_score(r["p"], r["y"], theta) for r in pairs]
                if pairs else [])
        mkt = ([elementary_score(r["q"], r["y"], theta) for r in rows]
               if rows else [])
        out.append({
            "theta": theta,
            "ours": round(sum(ours) / len(ours), 4) if ours else None,
            "market": round(sum(mkt) / len(mkt), 4) if mkt else None,
            "diff": (round(sum(ours) / len(ours) - sum(mkt) / len(mkt), 4)
                     if ours and mkt else None),
            "n": len(pairs), "n_market": len(rows),
        })
    return out


# --------------------------------------------------------------------------
# Per-family triptych (the 06:30 review report)
# --------------------------------------------------------------------------

def triptych_for_family(picks, p_field="raw_prob"):
    """The full triptych for one family's pick rows (or one day's).

    p_field: which probability the triptych is computed on — "raw_prob"
    (the model's probability, the default) or "confidence" (the board's
    band-discounted stated confidence). Recorded in the report as
    "p_field" so a reader can tell which number the triptych tests.
    """
    pairs, skipped = decisive_pairs(picks, p_field=p_field)
    n = len(pairs)
    report = {"n_picks": len(picks or []), "n_decisive": n,
              "p_field": p_field,
              "skipped": skipped, "status": "ok" if n >= MIN_N
              else "insufficient_data"}
    if n < MIN_N:
        # Fewer than 10 decisive picks: a number from this few picks is
        # noise, not a diagnostic. Publish the counts only — no Brier,
        # no AUC, no decomposition — so the review cannot quote them.
        report.update({"brier": None, "brier_market": None,
                       "smooth_ece": None, "mcb": None, "dsc": None,
                       "unc": None, "roc_auc": None, "reliability_bins": [],
                       "murphy": []})
        return report
    dec = mcb_dsc_unc(pairs)
    sm = smooth_ece_report(pairs)
    roc = roc_curve(pairs)
    _, bins = pav_fit(pairs)
    report.update({
        "brier": dec["brier"],
        "brier_market": (round(brier_score(pairs, key="q"), 4)
                         if any(r.get("q") is not None for r in pairs)
                         else None),
        "brier_market_note": ("reference q = 1/odds, raw implied, not "
                              "de-vigged"),
        "smooth_ece": sm["smooth_ece"], "smooth_ece_bandwidth": sm["bandwidth"],
        "mcb": dec["mcb"], "dsc": dec["dsc"], "unc": dec["unc"],
        "identity_residual": dec["identity_residual"],
        "roc_auc": roc["auc"], "roc_note": roc.get("auc_note"),
        "reliability_bins": bins,
        "murphy": murphy_diagram(pairs),
    })
    if MIN_N <= n < THIN_N:
        report["status"] = "thin"
        report["status_note"] = ("n=%d decisive: diagnostics computed but "
                                 "thin — indicative only" % n)
    return report


def triptych_for_picks(picks, p_field="raw_prob"):
    """{"families": {family: triptych}, "ALL": triptych} for pick rows.

    Families come from row["market_family"] (missing -> "unknown").
    "ALL" is the whole board, computed on the same population rules.
    p_field is threaded to every family triptych (see
    triptych_for_family).
    """
    by_family = {}
    for row in picks or []:
        by_family.setdefault(row.get("market_family") or "unknown",
                             []).append(row)
    out = {"families": {fam: triptych_for_family(rows, p_field=p_field)
                        for fam, rows in sorted(by_family.items())},
           "ALL": triptych_for_family(picks, p_field=p_field)}
    return out


def render_text(report, date=None):
    """Plain-text triptych summary for the 06:30 review printout."""
    lines = []
    head = "calibration triptych (P5 diagnostics — no fitted model)"
    if date:
        head += " — %s" % date
    lines.append(head)
    for name in ["ALL"] + sorted(report["families"]):
        rep = report["ALL"] if name == "ALL" else report["families"][name]
        if rep["n_decisive"] == 0:
            lines.append("  %-22s no decisive picks" % name)
            continue
        if rep.get("status") == "insufficient_data":
            lines.append("  %-22s n=%d decisive — insufficient data "
                         "(no diagnostics published)" % (name, rep["n_decisive"]))
            continue
        thin = " [thin]" if rep.get("status") == "thin" else ""
        lines.append(
            "  %-22s n=%d%s Brier %.3f (mkt %.3f) smECE %.3f "
            "MCB %.3f DSC %.3f UNC %.3f ROC %.3f"
            % (name, rep["n_decisive"], thin,
               rep["brier"] if rep["brier"] is not None else float("nan"),
               rep["brier_market"] if rep["brier_market"] is not None
               else float("nan"),
               rep["smooth_ece"] if rep["smooth_ece"] is not None
               else float("nan"),
               rep["mcb"] if rep["mcb"] is not None else float("nan"),
               rep["dsc"] if rep["dsc"] is not None else float("nan"),
               rep["unc"] if rep["unc"] is not None else float("nan"),
               rep["roc_auc"] if rep["roc_auc"] is not None
               else float("nan")))
    lines.append("  (Brier = MCB - DSC + UNC; MCB is miscalibration, DSC "
                 "discrimination, UNC base rate. Reference q = 1/odds, "
                 "raw implied, not de-vigged. Pushes/halves excluded.)")
    return "\n".join(lines)


# ── D7 provisional band labels (Phase 1, 3 Dec 2026) ─────────────────
# The interim band-discount map (Peter-approved 1 Dec 2026, backtest
# bands as the interim calibration map, effective from the 2 Dec run) is
# PROVISIONAL: it is replaced by the fitted temperature/beta map at the
# 30-day gate (NE29, D10). These labels are MEASUREMENT ONLY — they name
# the band a pick falls in and the discount the interim map applies, so
# the review can report calibration per band while the fitted map does
# not exist yet. They never fit, ship or change a map, and they never
# decide a pick.
#
# The table below mirrors goat_scoring.PLAN_BANDS (the single definition
# of the interim map, in percent units). It is duplicated here rather
# than imported so this diagnostics module stays stdlib-only and
# importable without the pipeline; test_provisional_band_labels asserts
# the two tables agree whenever goat_scoring is importable, so drift is
# caught, not silently absorbed. The 80%+ band is the documented
# extension: no row above 80% exists in the interim map, so the highest
# defined discount (12) is applied and flagged.

PROVISIONAL_BANDS = [
    (0.00, 0.10, "0-10%", 33),
    (0.10, 0.20, "10-20%", 23),
    (0.20, 0.30, "20-30%", 18),
    (0.30, 0.40, "30-40%", 15),
    (0.40, 0.50, "40-50%", 11),
    (0.50, 0.60, "50-60%", 11),
    (0.60, 0.70, "60-70%", 9),
    (0.70, 0.80, "70-80%", 12),
    (0.80, 1.0001, "80%+", 12),
]
PROVISIONAL_BAND_STATUS = "provisional"


def provisional_band_label(p, basis="margin-removed implied"):
    """Provisional band label for one claimed/implied probability (D7).

    ``p``: a probability as a fraction (0..1) or percent (0..100) — the
    same percent-unit convention as goat_scoring.band_gap (a fraction
    passed by mistake lands in the 0-10% band; the tests pin the
    boundaries). Returns {"band", "discount_pts", "status":
    "provisional", "basis", "note"}. ``basis`` names the probability
    the label was keyed on (default "margin-removed implied", the
    interim map's own key; callers keying on the raw implied 1/odds
    must say so). The note states the label is provisional and the
    fitted map is gated — the review prints it wherever the labels
    appear, so a provisional band is never quoted as a fitted result.
    """
    try:
        v = float(p)
    except (TypeError, ValueError):
        return None
    if not (0.0 <= v <= 100.0):
        return None
    pct = v if v > 1.0 else v * 100.0
    for low, high, label, discount in PROVISIONAL_BANDS:
        if low * 100 <= pct < high * 100:
            note = ("PROVISIONAL band label (interim band map, "
                    "Peter-approved 1 Dec 2026). The fitted "
                    "calibration map is gated at the 30-day gate "
                    "(NE29/D10); this label measures, it never "
                    "fits or ships a map.")
            if label == "80%+":
                note = ("PROVISIONAL band label — 80%+ extension: no row "
                        "above 80% exists in the interim map; the highest "
                        "defined discount (12) is applied and flagged. "
                        "The fitted calibration map is gated at the "
                        "30-day gate (NE29/D10).")
            return {"band": label, "discount_pts": discount,
                    "status": PROVISIONAL_BAND_STATUS, "basis": basis,
                    "note": note}
    last = PROVISIONAL_BANDS[-1]
    return {"band": last[2], "discount_pts": last[3],
            "status": PROVISIONAL_BAND_STATUS, "basis": basis,
            "note": ("PROVISIONAL band label — 80%+ extension: no row "
                     "above 80% exists in the interim map; the highest "
                     "defined discount (12) is applied and flagged.")}


def band_labels_for_picks(picks):
    """Provisional band labels for a list of pick rows (D7).

    Each row is labelled from its raw implied probability (1/odds) —
    the basis is recorded as such on every label, because the interim
    map is keyed on the margin-removed implied prob and a pick row
    carries only its own odds. Returns {"labels": [{eventId, band,
    discount_pts, status, basis, ...}], "counts": {band: n}, "n",
    "n_unlabelled", "status": "provisional", "note": ...}. Rows without
    usable odds are counted as unlabelled, never silently dropped.
    Measurement only — no fitted model, no map change.
    """
    labels, counts = [], {}
    unlabelled = 0
    for row in picks or []:
        odds = (row or {}).get("odds")
        try:
            q = 1.0 / float(odds) if odds else None
        except (TypeError, ValueError):
            q = None
        if q is None or not (0.0 < q < 1.0):
            unlabelled += 1
            continue
        lab = provisional_band_label(q, basis="raw implied (1/odds)")
        lab = dict(lab)
        lab["eventId"] = (row or {}).get("eventId")
        labels.append(lab)
        counts[lab["band"]] = counts.get(lab["band"], 0) + 1
    return {
        "labels": labels,
        "counts": counts,
        "n": len(labels),
        "n_unlabelled": unlabelled,
        "status": PROVISIONAL_BAND_STATUS,
        "note": ("Band labels are PROVISIONAL (interim band map). Basis "
                 "is the raw implied probability 1/odds — a pick row "
                 "carries only its own odds, not the margin-removed "
                 "implied prob the interim map is keyed on. The fitted "
                 "calibration map is gated at the 30-day gate (NE29)."),
    }
