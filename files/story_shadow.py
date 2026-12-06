"""story_shadow.py — STAGED (A7 ratification, B1 readiness).

Per-STORY shadow promotion, suspension and kill switches for B1
(plan §B1 step 7 / §7 "Calibration"), built on shadow.py's family
machinery. shadow.py tracks market FAMILIES only; B1 promotes STORIES
(GOALS, BTTS, TEAM_GOALS, RESULT_HANDICAP, HALVES, CORNERS, CARDS,
SHOTS, FOULS, OFFSIDES — the adapted 12, minus CORRECT_SCORE signal-only
and PLAYER_SHOTS dropped). This module is the per-story layer B1 needs;
it does not change shadow.py.

B1's per-story rules, as written in the plan (quoted, not re-derived):
* Promotion: ">=50 settled legs + log-loss win vs the v3 path" (50, not
  150, because stories are broad — the n>=150 bar stays for new market
  families). No ROI condition is stated for stories; none is imposed
  here. The comparator is the V3 PATH on the SAME fixtures (paired,
  SBS-style — Dutta 2026, arXiv:2607.28577), not the de-vigged fair.
* Suspension: "at >=100 decided legs when ECE > 0.06 or hit rate > 5
  pts below claimed — a suspended story's legs are flagged and excluded
  from the small slips, the fixture still gets its selection from the
  next-best story, never a no-bet".
* Kill switch: "if a promoted story's first-week hit rate falls > 5 pts
  below its claimed final_p". kill_switch_check() takes min_n as an
  explicit parameter (default 20 — Peter's ruling, 1 Dec 2026 ~21:24 WAT,
  ruling 7 on F-130/F-131: keep the staged default 20 as a starting
  value, reviewed after 30 days).

Row schema (extends the shadow.py scored-row schema with story fields):
  {"eventId", "story", "track", "p", "p_v3", "p_claimed",
   "odds", "outcome": "win"|"loss"|"push"|"half_win"|"half_loss",
   "date"}
  * ``p``        — the story selector's final_p for the picked leg.
  * ``p_v3``     — the v3 path's probability for the SAME fixture's
                   v3 pick (paired comparator). Rows without p_v3 are
                   excluded from the promotion log-loss comparison
                   (and from n) but still count for suspension stats.
  * ``p_claimed``— the claimed confidence (band-discounted final_p)
                   used for the hit-rate-vs-claimed checks. Defaults
                   to ``p`` when absent.
  * ``outcome``  — same words as shadow.py; push excluded from
                   log-loss, half outcomes count at y=0.5 (shadow.py
                   _logloss_terms / _profit are reused, not re-implemented).

Every decision here RECOMMENDS only: ``owner_approval_required`` is
always True, nothing flips a flag, nothing enters a slip, nothing is
booked. A suspended story is flagged, never silently deleted — the
fixture keeps a selection from the next-best story (B1 rule).

Stdlib only. No I/O, no network, no booking.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow  # noqa: E402  (staging copy of the live module)

# B1 §7 — per-story promotion bar (plan numbers, not re-derived).
STORY_MIN_N = 50
# B1 §7 — suspension bar (plan numbers).
SUSPENSION_MIN_N = 100
SUSPENSION_MAX_ECE = 0.06
SUSPENSION_MAX_CLAIM_GAP = 0.05   # hit rate > 5 pts below claimed
# First-week kill switch: plan states the 5-pt gap but NO min-n.
# Default is an explicit parameter, not a plan number (see module doc).
KILL_SWITCH_DEFAULT_MIN_N = 20
KILL_SWITCH_WINDOW_DAYS = 7

# B1 adapted story list (ORACLE's 12 minus CORRECT_SCORE signal-only
# and PLAYER_SHOTS dropped).
ADAPTED_STORIES = (
    "GOALS", "BTTS", "TEAM_GOALS", "RESULT_HANDICAP", "HALVES",
    "CORNERS", "CARDS", "SHOTS", "FOULS", "OFFSIDES",
)

_EPS = 1e-9


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _paired_logloss_terms(row):
    """(story_term, v3_term) for one row, or None if the row cannot
    contribute to the paired log-loss comparison (missing p/p_v3, or a
    push — a refund carries no information about p). Reuses shadow.py's
    outcome weights (half outcomes at y=0.5)."""
    if not isinstance(row, dict) or row.get("outcome") == "push":
        return None
    y = shadow._OUTCOME_Y.get(row.get("outcome"))
    if y is None:
        return None
    p = _num(row.get("p"))
    q = _num(row.get("p_v3"))
    if p is None or q is None:
        return None
    if not (0.0 < p < 1.0) or not (0.0 < q < 1.0):
        return None
    p = min(max(p, _EPS), 1.0 - _EPS)
    q = min(max(q, _EPS), 1.0 - _EPS)
    story = -(y * math.log(p) + (1.0 - y) * math.log(1.0 - p))
    v3 = -(y * math.log(q) + (1.0 - y) * math.log(1.0 - q))
    return (story, v3)


def story_stats(rows):
    """Summary statistics for one story's settled rows.

    n = rows usable for the paired log-loss comparison (story p AND v3
    p present, non-push). n_decided = rows with a decided outcome
    (win/loss/half_win/half_loss — pushes excluded). hit_rate and
    mean_claimed are computed over decided rows; ECE is the
    5-bin equal-width expected calibration error of p_claimed vs the
    decided outcomes (half outcomes count 0.5).
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    story_terms, v3_terms = [], []
    decided_y, decided_claimed = [], []
    n_settled = 0
    for r in rows:
        outcome = r.get("outcome")
        if outcome not in ("win", "loss", "push", "half_win", "half_loss"):
            continue
        n_settled += 1
        terms = _paired_logloss_terms(r)
        if terms is not None:
            story_terms.append(terms[0])
            v3_terms.append(terms[1])
        if outcome != "push":
            y = shadow._OUTCOME_Y[outcome]
            claimed = _num(r.get("p_claimed"))
            if claimed is None:
                claimed = _num(r.get("p"))
            if claimed is not None and 0.0 < claimed < 1.0:
                decided_y.append(y)
                decided_claimed.append(claimed)
    n = len(story_terms)
    n_decided = len(decided_y)
    hit_rate = (sum(decided_y) / n_decided) if n_decided else None
    mean_claimed = (sum(decided_claimed) / n_decided) if n_decided else None
    ece = None
    if n_decided:
        bins = {}
        for y, c in zip(decided_y, decided_claimed):
            b = min(4, int(c * 5))
            bins.setdefault(b, []).append((y, c))
        ece = sum(
            (len(v) / n_decided) * abs(
                sum(y for y, _ in v) / len(v)
                - sum(c for _, c in v) / len(v))
            for v in bins.values())
    return {
        "n": n,
        "n_settled": n_settled,
        "n_decided": n_decided,
        "logloss_story": (sum(story_terms) / n) if n else None,
        "logloss_v3": (sum(v3_terms) / n) if n else None,
        "hit_rate": hit_rate,
        "mean_claimed": mean_claimed,
        "claim_gap": ((mean_claimed - hit_rate)
                      if hit_rate is not None and mean_claimed is not None
                      else None),
        "ece": ece,
    }


def promote_story(story, rows):
    """B1 per-story promotion recommendation.

    Promote when ALL hold over the story's settled rows: n >= 50 paired
    rows AND mean story log-loss < mean v3 log-loss on the same
    fixtures. No ROI condition (the plan states none for stories).
    ``decision`` is "promote" or "hold"; owner approval always required.
    """
    stats = story_stats(rows)
    n = stats["n"]
    ll_s, ll_v = stats["logloss_story"], stats["logloss_v3"]
    reasons = []
    ok = True
    if n < STORY_MIN_N:
        reasons.append(f"n={n} < {STORY_MIN_N} paired rows")
        ok = False
    if ll_s is None or ll_v is None:
        reasons.append("paired log-loss not computable (no usable rows)")
        ok = False
    elif not ll_s < ll_v:
        reasons.append(
            f"story log-loss {ll_s:.4f} does not beat v3 {ll_v:.4f}")
        ok = False
    decision = {
        "story": story,
        "n": n,
        "n_settled": stats["n_settled"],
        "n_decided": stats["n_decided"],
        "logloss_story": ll_s,
        "logloss_v3": ll_v,
        "decision": "promote" if ok else "hold",
        "bar": "story-50-vs-v3",
        "owner_approval_required": True,
        "reasons": (["story bar met: n>=50 paired rows, log-loss beats "
                     "the v3 path on the same fixtures"] if ok else reasons),
    }
    return decision


def suspension_check(story, rows):
    """B1 §7 suspension recommendation for a LIVE story.

    Suspend when n_decided >= 100 AND (ECE > 0.06 OR hit rate > 5 pts
    below claimed). A suspended story's legs are flagged and excluded
    from the small slips; the fixture still gets its selection from the
    next-best story, never a no-bet. Owner-gated, like promotion.
    """
    stats = story_stats(rows)
    n_dec = stats["n_decided"]
    reasons = []
    suspend = False
    if n_dec < SUSPENSION_MIN_N:
        reasons.append(f"only {n_dec} decided legs "
                       f"(< {SUSPENSION_MIN_N}) — too little data to suspend")
    else:
        if stats["ece"] is not None and stats["ece"] > SUSPENSION_MAX_ECE:
            suspend = True
            reasons.append(f"ECE {stats['ece']:.3f} > "
                           f"{SUSPENSION_MAX_ECE:.2f} over {n_dec} legs")
        if (stats["claim_gap"] is not None
                and stats["claim_gap"] > SUSPENSION_MAX_CLAIM_GAP):
            suspend = True
            reasons.append(
                f"hit rate {stats['hit_rate']:.1%} is "
                f"{stats['claim_gap']:.1%} below claimed "
                f"{stats['mean_claimed']:.1%} over {n_dec} legs")
    if not suspend and n_dec >= SUSPENSION_MIN_N:
        reasons.append(
            f"no breach over {n_dec} decided legs "
            f"(ECE {stats['ece']:.3f}, hit rate {stats['hit_rate']:.1%} "
            f"vs claimed {stats['mean_claimed']:.1%})")
    return {
        "story": story,
        "n_decided": n_dec,
        "ece": stats["ece"],
        "hit_rate": stats["hit_rate"],
        "mean_claimed": stats["mean_claimed"],
        "claim_gap": stats["claim_gap"],
        "decision": "suspend" if suspend else "keep",
        "owner_approval_required": True,
        "reasons": reasons,
    }


def kill_switch_check(story, rows, window_days=KILL_SWITCH_WINDOW_DAYS,
                      min_n=KILL_SWITCH_DEFAULT_MIN_N,
                      window_start_date=None):
    """B1 first-week kill switch for a PROMOTED story.

    Fires when, inside the first ``window_days`` days of scored rows
    (or from ``window_start_date`` when given), the story's hit rate
    falls more than 5 pts below its claimed final_p. ``min_n`` is an
    explicit parameter because the plan states no minimum-n for this
    check — the default 20 is Peter's ruling (1 Dec 2026 ~21:24 WAT,
    ruling 7 on F-130/F-131: keep the B1 kill-switch minimum at the
    staged default 20 as a starting value, reviewed after 30 days).
    Returns "kill" or "keep"; owner approval always required to
    act on it (the switch recommends; a human applies the flag flip).
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if window_start_date is not None:
        rows = [r for r in rows
                if isinstance(r.get("date"), str)
                and r["date"][:10] >= window_start_date]
    else:
        dates = sorted({r["date"][:10] for r in rows
                        if isinstance(r.get("date"), str)
                        and len(r["date"]) >= 10})
        if dates:
            first = dates[0]
            rows = [r for r in rows
                    if r.get("date", "")[:10] < _add_days(first, window_days)]
    stats = story_stats(rows)
    n_dec = stats["n_decided"]
    reasons = []
    kill = False
    if n_dec < min_n:
        reasons.append(f"only {n_dec} decided legs in the first-week "
                       f"window (< min_n={min_n}) — kill switch cannot "
                       f"fire on this little data")
    elif (stats["claim_gap"] is not None
          and stats["claim_gap"] > SUSPENSION_MAX_CLAIM_GAP):
        kill = True
        reasons.append(
            f"first-week hit rate {stats['hit_rate']:.1%} is "
            f"{stats['claim_gap']:.1%} below claimed "
            f"{stats['mean_claimed']:.1%} over {n_dec} legs")
    if not kill and n_dec >= min_n:
        reasons.append(
            f"first-week hit rate {stats['hit_rate']:.1%} vs claimed "
            f"{stats['mean_claimed']:.1%} over {n_dec} legs — within 5 pts")
    return {
        "story": story,
        "window_days": window_days,
        "min_n": min_n,
        "n_decided": n_dec,
        "hit_rate": stats["hit_rate"],
        "mean_claimed": stats["mean_claimed"],
        "claim_gap": stats["claim_gap"],
        "decision": "kill" if kill else "keep",
        "owner_approval_required": True,
        "reasons": reasons,
    }


def _add_days(iso_date, days):
    from datetime import date, timedelta
    y, m, d = (int(x) for x in iso_date.split("-"))
    return (date(y, m, d) + timedelta(days=days)).isoformat()


def build_story_report(rows, report_date=None):
    """Per-story promotion/suspension/kill-switch report (pure; no I/O).
    Stories are grouped by the row's ``story`` field; rows without a
    story are listed under "unknown" and never promoted."""
    by_story = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        by_story.setdefault(r.get("story") or "unknown", []).append(r)
    entries = []
    for story in sorted(by_story):
        srows = by_story[story]
        stats = story_stats(srows)
        if story == "unknown":
            entries.append({
                "story": story, "n": stats["n"],
                "n_decided": stats["n_decided"],
                "recommendation": "hold",
                "reasons": ["rows carry no story — cannot promote, "
                            "suspend or kill-switch an untracked story"],
            })
            continue
        promo = promote_story(story, srows)
        susp = suspension_check(story, srows)
        kill = kill_switch_check(story, srows)
        entries.append({
            "story": story,
            "n": stats["n"],
            "n_decided": stats["n_decided"],
            "logloss_story": stats["logloss_story"],
            "logloss_v3": stats["logloss_v3"],
            "hit_rate": stats["hit_rate"],
            "mean_claimed": stats["mean_claimed"],
            "ece": stats["ece"],
            "promotion": promo["decision"],
            "promotion_reasons": promo["reasons"],
            "suspension": susp["decision"],
            "suspension_reasons": susp["reasons"],
            "kill_switch": kill["decision"],
            "kill_switch_reasons": kill["reasons"],
            "owner_approval_required": True,
        })
    return {
        "date": report_date,
        "generated_by": "story_shadow.py (B1 per-story shadow layer, staged)",
        "note": ("Recommendations only. No flag was flipped, no slip was "
                 "built, nothing was booked. Owner approval is required "
                 "for every flip."),
        "stories": entries,
    }
