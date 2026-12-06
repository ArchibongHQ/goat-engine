#!/usr/bin/env python3
"""feature_discipline.py — D6 feature discipline (Phase 1).

Three overrated/confounded inputs, brought under discipline, plus the
as-of rule. Sources: research_notes/football-match-analysis-methods-
20261202-2326/report.md §2.

  1. Last-5 form — DEMOTED. 86,838 team-matches, 21 leagues, 2017–2026:
     last-5 form correlates 0.144 with next-match points vs 0.209 for
     the season baseline; hot teams (2.60 ppg form) deliver 1.80 next,
     almost exactly their 2.03 baseline; the part of form ABOVE baseline
     correlates -0.005 with the next match — statistically zero.
     Consequence: form enters ONLY as a small nudge anchored on the
     season baseline, never as a standalone rate. The deviation weight
     (0.25) is deliberately ABOVE the measured ~0 — a prior, not a
     measurement — and is fitted at the 30-day gate (D23: fit on
     outcomes, never on past decisions). The cap (±0.10 goals/game)
     bounds how far any 5-match run can move a rate.
  2. Rest / congestion — THRESHOLDED. Real but small (1–2pp) and badly
     confounded raw: short-rest teams earned MORE points in 2025–26 PL
     (1.38 vs 1.26 ppm) because short-rest teams are the strong European
     sides. Bengtsson et al.: muscle-injury rate 32% higher at ≤4 vs
     ≥6 days' recovery, but congestion had "no, or very limited,
     influence on team performance" except ≤3 days (Europa League /
     Scoppa). Consequence: NO effect for 4–5 rest days; only ≤3 days
     (fatigue) and ≥6 days (recovery) move lambda, capped at −2%/+1%.
     This REPLACES story_selector.rest_factor's linear +1%/day up to
     +3% — that shape invents an effect the evidence does not support.
     Never overriding squad quality/depth: the factor is a multiplier
     on lambda, capped, and a tiebreaker only.
  3. Injuries — REPLACEMENT GAP, not headline. Impact = player's
     xG+xA share × replacement-quality gap × system dependency.
     Long-term absences are usually already priced in; NEW news is
     where the edge lives; "doubtful" (50/50) counts at 50%.
     Vendor illustration (treat as illustrative, NOT calibrated):
     losing a 0.50 xG/90 striker cuts lambda ~10% and win prob ~4–7pp.
     The scale below is set so that illustration reproduces: a player
     carrying 1/3 of team xG with no adequate replacement (gap 1.0)
     cuts lambda 10%. Total cut capped at 20%.

  As-of timestamps: every feature block carries "as_of" (ISO-8601 UTC)
  naming when the feature was computed/observed, and "as_of_source".
  A feature without as_of is stale by definition — see
  evidence_convention.md §"As-of timestamps (D6)" and require_as_of().
  Point-in-time discipline is part of the feature, not metadata added
  later: pi-ratings snapshots, form baselines and rest days are all
  pre-kickoff values, and the as_of is what makes that checkable.

These are pure functions over the scoring path's inputs. They do NOT
decide selections and they never touch odds: no odds-derived criterion
may decide a selection, and nothing here reads odds at all.

Stdlib only. No I/O.
"""

from datetime import datetime, timezone

# --- 1. Form demotion -------------------------------------------------
FORM_WEIGHT = 0.25          # weight on (form - baseline); measured ~0
FORM_MAX_SHIFT_GPG = 0.10   # cap on the shift, goals per game


def demote_form(form_rate, baseline_rate, weight=FORM_WEIGHT,
                max_shift=FORM_MAX_SHIFT_GPG):
    """Season-baseline-anchored form rate (goals per game, or any rate).

    Returns baseline + clip(weight * (form - baseline), ±max_shift).
    A 5-match hot run cannot move a rate by more than 0.10 gpg, and
    only a quarter of the deviation survives at all. When form ==
    baseline the function returns the baseline exactly. Raises
    ValueError on non-numeric inputs.
    """
    try:
        form = float(form_rate)
        base = float(baseline_rate)
    except (TypeError, ValueError):
        raise ValueError("demote_form: form_rate/baseline_rate must be "
                         "numbers, got %r / %r" % (form_rate, baseline_rate))
    shift = float(weight) * (form - base)
    shift = max(-float(max_shift), min(float(max_shift), shift))
    return base + shift


# --- 2. Rest, thresholded ----------------------------------------------
# Days of rest since the side's last match. Only the tails matter.
REST_SHORT_DAYS = 3     # <= 3 days: fatigued
REST_RECOVERED_DAYS = 6  # >= 6 days: recovered
REST_SHORT_FACTOR = 0.99       # short rest alone: -1% on lambda
REST_SHORT_CONGESTED_FACTOR = 0.98  # short rest + congestion: -2%
REST_RECOVERED_FACTOR = 1.01   # fully recovered: +1%
REST_CONGESTED_MATCHES_14D = 4  # >= 4 matches in 14 days = congested


def rest_factor_thresholded(rest_days, matches_last_14d=None):
    """Thresholded rest factor (multiplier on lambda).

    rest_days None -> 1.0 (no information, no guess). 4–5 days -> 1.0
    exactly: the evidence gives no effect there. <= 3 days -> 0.99,
    0.98 when the side also played >= 4 matches in the last 14 days.
    >= 6 days -> 1.01. Total range [0.98, 1.01] — the 1–2pp the
    evidence supports, and nothing more.
    """
    if rest_days is None:
        return 1.0
    try:
        days = float(rest_days)
    except (TypeError, ValueError):
        raise ValueError("rest_factor_thresholded: rest_days must be a "
                         "number or None, got %r" % (rest_days,))
    congested = False
    if matches_last_14d is not None:
        try:
            congested = float(matches_last_14d) >= REST_CONGESTED_MATCHES_14D
        except (TypeError, ValueError):
            raise ValueError("rest_factor_thresholded: matches_last_14d "
                             "must be a number or None, got %r"
                             % (matches_last_14d,))
    if days <= REST_SHORT_DAYS:
        return (REST_SHORT_CONGESTED_FACTOR if congested
                else REST_SHORT_FACTOR)
    if days >= REST_RECOVERED_DAYS:
        return REST_RECOVERED_FACTOR
    return 1.0


# --- 3. Injuries via replacement gap ------------------------------------
INJURY_SCALE = 0.30   # set so the vendor illustration reproduces (see header)
INJURY_MAX_CUT = 0.20  # total lambda cut capped at 20%
DOUBTFUL_WEIGHT = 0.5  # "doubtful" counts at 50%
LONG_TERM_WEIGHT = 0.25  # long-term absences mostly priced in already

_STATUS_WEIGHTS = {"confirmed": 1.0, "suspended": 1.0,
                   "doubtful": DOUBTFUL_WEIGHT, "out": 1.0}


def _absence_share(absence, team_xg_pg):
    """Player's xG+xA share of team xG, in [0, 1].

    Absence dicts carry either "share" (already a fraction) or
    "xg_xa_per90" plus team_xg_pg to derive it. Raises ValueError on
    missing/unusable inputs — an injury with no quantified share is
    recorded as unknown, never guessed (see injury_lambda_factor).
    """
    if "share" in absence and absence["share"] is not None:
        share = float(absence["share"])
    elif ("xg_xa_per90" in absence and absence["xg_xa_per90"] is not None
          and team_xg_pg):
        share = float(absence["xg_xa_per90"]) / float(team_xg_pg)
    else:
        raise ValueError("injury absence needs 'share' or "
                         "'xg_xa_per90' + team_xg_pg, got %r" % (absence,))
    if not 0.0 <= share <= 1.0:
        raise ValueError("injury share must be in [0, 1], got %r" % (share,))
    return share


def injury_lambda_factor(absences, team_xg_pg=None):
    """Lambda multiplier for one side from its absences (<= 1.0).

    absences: list of dicts, each {"share" | "xg_xa_per90",
    "replacement_gap" in [0, 1] (0 = equal replacement, 1 = no
    replacement), "status": "confirmed" | "doubtful" | "suspended"
    | "out", "fresh": bool (True = new news; False = long-term,
    mostly priced in)}. Absences with no quantified share raise
    ValueError — the caller must drop or quantify them, never invent
    a share. Empty list -> 1.0. The cut is capped at 20% total.
    Returns {"factor": float, "cut": float, "detail": [...]} with one
    detail entry per absence (name, share, gap, weight, cut).
    """
    total_cut = 0.0
    detail = []
    for absence in (absences or []):
        if not isinstance(absence, dict):
            raise ValueError("injury absence must be a dict, got %r"
                             % (absence,))
        share = _absence_share(absence, team_xg_pg)
        gap = float(absence.get("replacement_gap", 1.0))
        if not 0.0 <= gap <= 1.0:
            raise ValueError("replacement_gap must be in [0, 1], got %r"
                             % (gap,))
        status = str(absence.get("status", "confirmed")).lower()
        if status not in _STATUS_WEIGHTS:
            raise ValueError("injury status must be one of %s, got %r"
                             % (sorted(_STATUS_WEIGHTS), status))
        weight = _STATUS_WEIGHTS[status]
        if not absence.get("fresh", True):
            weight *= LONG_TERM_WEIGHT
        cut = share * gap * weight * INJURY_SCALE
        total_cut += cut
        detail.append({"name": absence.get("name"),
                       "share": round(share, 4), "gap": gap,
                       "weight": round(weight, 4),
                       "cut": round(cut, 4)})
    total_cut = min(total_cut, INJURY_MAX_CUT)
    return {"factor": round(1.0 - total_cut, 4), "cut": round(total_cut, 4),
            "detail": detail}


# --- As-of timestamps ----------------------------------------------------
def utc_now_iso():
    """Current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def stamp_as_of(block, as_of=None, source=None):
    """Return a copy of a feature dict stamped with as_of (ISO-8601
    UTC; now when not supplied) and as_of_source. The original dict
    is not mutated. Raises ValueError on a non-dict block."""
    if not isinstance(block, dict):
        raise ValueError("stamp_as_of: block must be a dict, got %r"
                         % (block,))
    stamped = dict(block)
    stamped["as_of"] = as_of or utc_now_iso()
    if source is not None:
        stamped["as_of_source"] = source
    return stamped


def require_as_of(block, label="feature block"):
    """Return the block's as_of timestamp, or raise ValueError when
    the block carries none. A feature without as_of is stale by
    definition and must not enter the scoring path."""
    if not isinstance(block, dict) or not block.get("as_of"):
        raise ValueError("require_as_of: %s carries no 'as_of' timestamp "
                         "— stale by definition, not usable in scoring"
                         % (label,))
    return block["as_of"]


def feature_cell(value, as_of=None, source=None):
    """One enrichment-style feature cell: {"value", "as_of", "source"}.
    The cell shape the enrichment already uses ({"value": ...}) gains
    the timestamp instead of growing a parallel structure."""
    cell = {"value": value, "as_of": as_of or utc_now_iso()}
    if source is not None:
        cell["source"] = source
    return cell


def discipline_summary(form=None, rest=None, injuries=None):
    """Provenance record of what D6 discipline applied to a fixture's
    features, for the rationale. Each argument is the return of the
    matching function above (or None when not applied). Plain dict,
    JSON-safe."""
    return {
        "form": form,
        "rest": rest,
        "injuries": injuries,
        "rule": ("D6: last-5 form demoted (baseline-anchored, weight "
                 "0.25, cap 0.10 gpg); rest thresholded (only <=3 / "
                 ">=6 days move lambda, max -2%/+1%); injuries via "
                 "replacement gap (xG+xA share x gap, doubtful 50%, "
                 "long-term 25%); every feature carries as_of."),
    }
