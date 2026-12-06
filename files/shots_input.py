"""G.O.A.T. Phase 1 (D18) -- off-target shots carry skill signal.

D18 (approved 3 Dec 2026) / Q7: Baron et al. 2023 (arXiv:2308.01523),
"Miss It Like Messi". All existing shooting-skill metrics assign a value
of zero to off-target shots -- yet off-target shots are almost two-thirds
of all shots. A player-specific generative model for shot trajectories
extracts shooting-skill signal from off-target shots; the resulting
metrics are more stable and more predictive than the state of the art.

What ships in Phase 1 (COUNTS, not trajectories):
  * The shots input stops discarding two-thirds of shots. The attack
    rate is built from ALL goal attempts -- on target + off target +
    blocked (whichever components the packet carries) -- instead of
    from on-target alone. The NE2 packet path already aggregates the
    three components into last5["shots"]; this module makes the split
    explicit, so the on-target and off-target components are recorded
    separately and never silently collapsed.
  * ``attack_shots_rate`` -- the combined per-match shot rate, shrunk
    toward the league mean with the same pseudo-count discipline as
    every other rate (k=6).
  * ``shots_attack_adjustment`` -- the off-target-inclusive shot rate
    enters the attack rate feeding lambda as a small, bounded,
    multiplicative nudge (default weight 0.10, halved to 0.05 where xG
    is present -- xG already encodes shot volume and quality, so the
    shots term must not double-count it). The nudge is clipped so it
    can move lambda by at most ~4% (2% with xG).
  * ``shots_story_signals`` -- the SHOTS story records on-target and
    off-target volume separately instead of one collapsed "shots"
    number (Q7's concrete ask for the story selector).

What does NOT ship (Q7's own limits, recorded here):
  * The full trajectory model (mixture of truncated bivariate Gaussians
    over shot endpoints) -- it needs (x, y) shot endpoints for every
    shot, which no G.O.A.T. feed carries. Counts now; trajectories wait
    on a shot-endpoint feed.
  * Player-level metrics applied directly to teams -- the paper is
    player-level; the team-level aggregation here is a shrunk rate, so
    a few shooters cannot dominate the signal.
  * "Off-target shots predict goals" -- they do not, directly. The
    signal is about the SHOOTER's skill, which feeds lambda; the goals
    still come from the scoreline matrix.

SCOPE GUARDS: shots adjust lambdas (inputs), never odds and never a
selection. A leg is never removed by this module. No odds-derived
criterion is used. Where a component is missing the rate degrades to
the components present, flagged -- never invented.
"""

import math

__all__ = [
    "SHOTS_PRIOR_PROVENANCE",
    "SHOTS_SHRINK_K",
    "SHOTS_ATTACK_WEIGHT",
    "SHOTS_ATTACK_WEIGHT_WITH_XG",
    "split_shots",
    "attack_shots_rate",
    "shots_attack_adjustment",
    "shots_story_signals",
]

SHOTS_PRIOR_PROVENANCE = (
    "Baron et al. 2023 (arXiv:2308.01523) -- off-target shots carry "
    "shooting-skill signal; counts version only (trajectory model needs "
    "shot endpoints G.O.A.T. does not have). Team-level aggregation is "
    "a shrunk rate, not a player metric."
)

# Shrinkage pseudo-count for the combined shot rate (same discipline as
# the other count families in story_selector.count_means: k=6, corners 12).
SHOTS_SHRINK_K = 6
# Weight of the shots term in the attack rate. 0.10 without xG, halved
# to 0.05 with xG (xG already encodes shot volume/quality).
SHOTS_ATTACK_WEIGHT = 0.10
SHOTS_ATTACK_WEIGHT_WITH_XG = 0.05
# Clip on the shots ratio's deviation from the league mean before the
# weight applies: the nudge can move lambda by at most w * 0.40 (4%).
_SHOTS_RATIO_CLIP = (-0.30, 0.40)


def _num(x, default=None):
    try:
        if x is None:
            return default
        v = float(x)
        if math.isnan(v) or math.isinf(v):
            return default
        return v
    except (TypeError, ValueError):
        return default


def split_shots(on_target=None, off_target=None, blocked=None):
    """Split a team's shots into components; never silently collapse.

    Returns {"on_target", "off_target", "blocked", "total",
    "components_present": [...], "split_known": bool}. Missing
    components are None (not zero -- zero would claim the team took no
    off-target shots). ``total`` is the sum of the components present,
    or None when none is present. ``split_known`` is True only when at
    least on-target AND off-target are both present (the Q7 split).
    """
    ot = _num(on_target)
    off = _num(off_target)
    bl = _num(blocked)
    present = []
    total = 0.0
    for name, v in (("on_target", ot), ("off_target", off),
                    ("blocked", bl)):
        if v is not None:
            if v < 0:
                raise ValueError("shot component %s must be >= 0, got %r"
                                 % (name, v))
            present.append(name)
            total += v
    return {"on_target": ot, "off_target": off, "blocked": bl,
            "total": (total if present else None),
            "components_present": present,
            "split_known": ot is not None and off is not None}


def attack_shots_rate(split, n, league_mean, k=SHOTS_SHRINK_K):
    """Combined attack shot rate (all attempts), shrunk to league mean.

    ``split``: a ``split_shots`` dict (per-match rates) or a bare total
    rate (float) when the packet carries no split. ``n``: matches behind
    the rate (0 = full league-mean weight). Returns (rate, info) where
    info records the components used, the shrinkage, and whether the
    off-target component was present -- the audit trail that the
    two-thirds of shots previously discarded are now in the rate.
    """
    if isinstance(split, dict):
        total = split.get("total")
        components = split.get("components_present") or []
        split_known = bool(split.get("split_known"))
    else:
        total = _num(split)
        components = ["total_only"]
        split_known = False
    if total is None:
        return None, {"off_target_included": False,
                      "reason": "no shot data"}
    if league_mean is None or league_mean <= 0:
        raise ValueError("league_mean must be > 0, got %r" % (league_mean,))
    n = _num(n, 0) or 0
    if n < 0:
        raise ValueError("n must be >= 0, got %r" % (n,))
    rate = (n * total + k * league_mean) / (n + k)
    return rate, {"off_target_included": "off_target" in components
                  or "total_only" in components,
                  "split_known": split_known,
                  "components": components,
                  "n": int(n), "k": k, "raw_total": total,
                  "league_mean": league_mean,
                  "provenance": SHOTS_PRIOR_PROVENANCE}


def shots_attack_adjustment(goal_lambda, shots_rate, league_shots_mean,
                            xg_present=False,
                            weight=None):
    """Fold the (off-target-inclusive) shot rate into the attack rate.

    ``goal_lambda``: the goals-based lambda (lh or la).
    ``shots_rate``: the shrunk combined shot rate from
    ``attack_shots_rate``. ``league_shots_mean``: the league's typical
    total shots per team per match. Returns (adjusted_lambda, info).
    The adjustment is multiplicative: lam * (1 + w * clip(ratio - 1)),
    w = 0.10 (0.05 where xG is present), ratio clipped to [0.70, 1.40]
    -- so the shots term can move lambda by at most 4% (2% with xG).
    A team shooting far above the league mean gets a small lift; a team
    shooting far below gets a small cut. With no shot data the lambda
    is returned unchanged with ``applied: False``.
    """
    if goal_lambda is None or goal_lambda <= 0:
        raise ValueError("goal_lambda must be > 0, got %r" % (goal_lambda,))
    if shots_rate is None or league_shots_mean is None \
            or league_shots_mean <= 0:
        return float(goal_lambda), {"applied": False,
                                    "reason": "no shot data"}
    w = SHOTS_ATTACK_WEIGHT_WITH_XG if xg_present else SHOTS_ATTACK_WEIGHT
    if weight is not None:
        w = float(weight)
    ratio = shots_rate / league_shots_mean
    dev = max(_SHOTS_RATIO_CLIP[0], min(_SHOTS_RATIO_CLIP[1], ratio - 1.0))
    adj = float(goal_lambda) * (1.0 + w * dev)
    return max(0.05, adj), {"applied": True, "weight": w,
                            "shots_ratio": round(ratio, 3),
                            "shots_rate": round(shots_rate, 3),
                            "league_shots_mean": league_shots_mean,
                            "xg_present": bool(xg_present),
                            "lambda_before": round(float(goal_lambda), 3),
                            "lambda_after": round(max(0.05, adj), 3),
                            "provenance": SHOTS_PRIOR_PROVENANCE}


def shots_story_signals(split_home, split_away, league_shots_total):
    """SHOTS story signals with on-target / off-target recorded separately.

    ``split_home`` / ``split_away``: ``split_shots`` dicts (per-match
    rates). ``league_shots_total``: typical TOTAL shots per match (both
    teams, e.g. 25.0). Returns {"shot_volume", "on_target_volume",
    "off_target_volume"} as ratios to the league typical -- or {} when
    no shot data exists (the story is then unscored, never imputed).
    The off-target volume is the Q7 addition: the story used to collapse
    everything into one "shots" number.
    """
    if league_shots_total is None or league_shots_total <= 0:
        raise ValueError("league_shots_total must be > 0, got %r"
                         % (league_shots_total,))
    def _tot(split):
        if isinstance(split, dict):
            return split.get("total")
        return _num(split)
    th = _tot(split_home)
    ta = _tot(split_away)
    if th is None or ta is None:
        return {}
    out = {"shot_volume": (th + ta) / league_shots_total}
    ot_h = split_home.get("on_target") if isinstance(split_home, dict) else None
    ot_a = split_away.get("on_target") if isinstance(split_away, dict) else None
    off_h = split_home.get("off_target") if isinstance(split_home, dict) else None
    off_a = split_away.get("off_target") if isinstance(split_away, dict) else None
    # League typical splits: on-target ~4.3 per team (LEAGUE_DEFAULTS
    # "sot"), off-target the remainder of 12.5 total shots per team.
    if ot_h is not None and ot_a is not None:
        out["on_target_volume"] = (ot_h + ot_a) / (2.0 * 4.3)
    if off_h is not None and off_a is not None:
        out["off_target_volume"] = (off_h + off_a) / (2.0 * (12.5 - 4.3))
    return out
