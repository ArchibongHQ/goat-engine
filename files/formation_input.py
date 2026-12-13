"""GOAT AI Phase 1 (D17) -- formation as a quantified lambda input.

D17 (approved 3 Dec 2026) / Q4: Ruiz-Menarguez & Badiella 2026
(arXiv:2602.16830), Double Machine Learning on 22,000+ matches from top
European leagues, formations in six representative types. Findings:
offensive formations (4-3-3, 4-2-3-1) offer modest statistical advantages
in possession and corners, but their impact on goals is limited; no
evidence supports the idea that defensive formations ("parking the bus")
increase a team's winning potential; red cards appear unaffected by
formation choice.

What ships in Phase 1 (priors only):
  * ``parse_formation`` / ``classify_formation`` -- a formation string
    ("4-3-3") becomes a category: offensive / balanced / defensive /
    unknown.
  * ``formation_adjustments`` -- per-team lambda terms: a REAL corners
    term (offensive formations generate more corners) and a goals term
    SHRUNK HARD toward zero (the goal impact is limited). Both are small
    interim priors -- the abstract reports DIRECTIONS, not numbers, so
    fitted values wait for the full text and the 30-day gate; that is
    recorded explicitly on every output (``fitted: False``).
  * The parking-the-bus prior: a defensive formation NEVER raises its own
    team's goal lambda (its goals multiplier is capped at <= 1.00) and
    never raises its win probability -- the paper's null is a prior,
    not a ban (a defensive side can still be the pick on other evidence;
    formation alone never makes it one).
  * ``formation_from_lineups`` -- formation comes from the lineups under
    rule 16 (confirmed ~60 min before kick-off, predicted before that).
    Audit fix 6 (13 Dec 2026): the morning run has no confirmed XI, so
    the adapter feeds the gismo avg-squad (season-usual) formation as
    an UNCONFIRMED lineups block -- half prior, present-only (27% of
    teams on 13 Dec), source recorded per side. A confirmed XI always
    wins over the season-usual shape.
    Partial coverage is the norm: a missing formation falls back to the
    league mean (multipliers 1.00) with the thin-data flag set. A
    predicted (unconfirmed) XI gets HALF the prior -- the inventory's
    standing rule that predicted XIs carry lower weight.
  * Formation NEVER touches the red-card expectation (the paper finds no
    formation effect there) and never touches cards/fouls.

SCOPE GUARDS: formation adjusts lambdas (inputs), never odds and never a
selection. A leg is never removed by this module. The corners term is
the one with evidence behind it; the goals term is deliberately ~1% so
that even a wrong prior cannot move a pick.
"""

import re

__all__ = [
    "FORMATION_PRIOR_PROVENANCE",
    "FORMATION_CORNERS_PRIOR",
    "FORMATION_GOALS_PRIOR",
    "parse_formation",
    "classify_formation",
    "formation_adjustments",
    "formation_from_lineups",
]

FORMATION_PRIOR_PROVENANCE = (
    "Ruiz-Menarguez & Badiella 2026 (arXiv:2602.16830) -- abstract "
    "reports DIRECTIONS, not numbers. Corners: offensive formations "
    "generate more corners (real term). Goals: impact limited (term "
    "shrunk hard toward zero). Defensive formations do not increase "
    "winning (prior, not a ban). Fitted values wait for the full text "
    "and the 30-day gate (per-league re-fit). Top-European-league "
    "estimates; Bookie leagues differ."
)

# Corners multipliers by category (interim priors). Offensive +4%,
# defensive -3%: small, directionally per the paper, symmetric-ish.
# The corners term is the REAL one -- this is the directly usable
# finding, so it is the largest formation term in the build.
FORMATION_CORNERS_PRIOR = {
    "offensive": 1.04,
    "balanced": 1.00,
    "defensive": 0.97,
    "unknown": 1.00,
}

# Goals multipliers by category (interim priors, shrunk hard toward
# zero). Offensive +1%, defensive -1%: the paper's goal impact is
# "limited", so the term is barely above noise by design. The defensive
# value is capped at <= 1.00 by construction in formation_adjustments
# (the parking-the-bus prior: defence never raises its own goal lambda).
FORMATION_GOALS_PRIOR = {
    "offensive": 1.01,
    "balanced": 1.00,
    "defensive": 0.99,
    "unknown": 1.00,
}

# Formation strings seen in the wild: "4-3-3", "4-2-3-1", "3-5-2",
# "5-3-2", "4-4-2", "4-1-4-1", "3-4-3", "4-5-1", "5-4-1", "4-2-4".
_FORMATION_RE = re.compile(r"^\s*(\d)\s*-\s*(\d)\s*-\s*(\d)"
                           r"(?:\s*-\s*(\d))?\s*$")


def parse_formation(value):
    """Parse "4-3-3" -> (defenders, midfielders, forwards).

    Accepts 3-part ("4-3-3") and 4-part ("4-2-3-1", midfield split)
    shapes. The goalkeeper is not in the string; the outfield must sum
    to 10 and each line to 1..6. Returns None for anything else
    (missing, "unknown", "4-4-1-1" variants with 5 parts, garbage).
    """
    if not isinstance(value, str):
        return None
    m = _FORMATION_RE.match(value)
    if not m:
        return None
    parts = [int(g) for g in m.groups() if g is not None]
    if len(parts) == 3:
        d, mf, f = parts
    elif len(parts) == 4:
        d, mf1, mf2, f = parts
        mf = mf1 + mf2
    else:  # pragma: no cover - regex admits only 3 or 4 parts
        return None
    if sum((d, mf, f)) != 10:
        return None
    if not (1 <= d <= 6 and 1 <= mf <= 7 and 1 <= f <= 5):
        return None
    return (d, mf, f)


def classify_formation(value):
    """Formation string -> offensive / balanced / defensive / unknown.

    Classification uses the RAW parts, not the collapsed triple: in a
    4-part shape ("4-2-3-1") the third number is the ADVANCED midfield
    line, and those players are attackers for this purpose -- Q4 names
    4-2-3-1 explicitly as offensive although it has only one striker.
    Attacking units = forwards + advanced midfielders (4-part only).
      Offensive: 3+ attacking units (4-3-3, 4-2-3-1, 3-4-3, 4-2-4,
        3-4-1-2, 4-3-1-2). A 4-part shape with a big advanced line
        (e.g. 4-1-4-1) also lands here: the string cannot distinguish
        its flat four from 4-2-3-1's attacking three, and the prior is
        small either way -- recorded judgement, gate fit replaces it.
      Defensive: 5+ defenders (5-3-2, 5-4-1), or the 3-part 4-5-1
        (4 defenders, 1 forward, 5 midfielders).
      Balanced: everything else parseable (4-4-2, 3-5-2, 4-4-1-1).
    Unparseable/missing -> "unknown" (league-mean fallback, flagged by
    the caller -- never an invented category).
    """
    if not isinstance(value, str):
        return "unknown"
    m = _FORMATION_RE.match(value)
    if not m:
        return "unknown"
    parts = [int(g) for g in m.groups() if g is not None]
    if parse_formation(value) is None:
        return "unknown"
    if len(parts) == 3:
        d, mf, f = parts
        attacking = f
    else:
        d, _hold, adv, f = parts
        mf = _hold + adv
        attacking = f + adv
    if attacking >= 3 and d <= 4:
        return "offensive"
    if d >= 5:
        return "defensive"
    if len(parts) == 3 and d == 4 and f == 1 and mf == 5:
        return "defensive"
    return "balanced"


def _team_term(category, confirmed):
    """One team's (corners_mult, goals_mult) for a category.

    ``confirmed``: True = confirmed XI (full prior), False = predicted
    XI (HALF the prior -- predicted XIs carry lower weight per the
    inventory) or missing (multipliers 1.00, handled by the caller).
    The defensive goals multiplier is capped at <= 1.00 here -- the
    parking-the-bus prior is enforced in code, not just in prose.
    """
    w = 1.0 if confirmed else 0.5
    c = FORMATION_CORNERS_PRIOR[category]
    g = FORMATION_GOALS_PRIOR[category]
    corners_mult = 1.0 + w * (c - 1.0)
    goals_mult = 1.0 + w * (g - 1.0)
    if category == "defensive":
        goals_mult = min(goals_mult, 1.0)
    return round(corners_mult, 4), round(goals_mult, 4)


def formation_adjustments(home_formation, away_formation,
                          home_confirmed=True, away_confirmed=True,
                          home_source=None, away_source=None):
    """Per-team lambda terms for a fixture's two formations.

    Inputs are formation strings (or None). Returns
    {"home": {...}, "away": {...}, "provenance": ..., "fitted": False}
    where each side holds {"formation", "category", "corners_mult",
    "goals_mult", "confirmed", "missing"}. Missing formation -> the
    league mean (both multipliers 1.00) with "missing": True so the
    caller can raise the thin-data flag. A leg is never removed and no
    odds are involved: these are lambda inputs only.
    """
    out = {"provenance": FORMATION_PRIOR_PROVENANCE, "fitted": False}
    for side, form, confirmed, source in (
            ("home", home_formation, home_confirmed, home_source),
            ("away", away_formation, away_confirmed, away_source)):
        category = classify_formation(form)
        missing = form is None or category == "unknown"
        if missing:
            out[side] = {"formation": form, "category": "unknown",
                         "corners_mult": 1.00, "goals_mult": 1.00,
                         "confirmed": bool(confirmed), "missing": True,
                         "source": source}
        else:
            cm, gm = _team_term(category, confirmed)
            out[side] = {"formation": form, "category": category,
                         "corners_mult": cm, "goals_mult": gm,
                         "confirmed": bool(confirmed), "missing": False,
                         "source": source}
    return out


def formation_from_lineups(lineups):
    """Extract formations from a rule-16 lineups block.

    ``lineups``: {"home": {"formation": "4-3-3", "confirmed": bool,
    "source": str}, "away": {...}} -- the shape the enrichment layer
    carries (see PATCHES.md for the packet-adapter wiring). Either side
    may be absent, and "formation" may itself be None. Returns the
    ``formation_adjustments`` output for the two sides. When the whole
    block is absent both sides fall back to the league mean with
    "missing": True -- partial coverage is the expected case (minor
    leagues, NPFL, cups), never an error.
    """
    if not isinstance(lineups, dict):
        return formation_adjustments(None, None)
    def _side(key):
        blk = lineups.get(key)
        if not isinstance(blk, dict):
            return None, True, None
        form = blk.get("formation") or blk.get("shape")
        confirmed = blk.get("confirmed")
        if confirmed is None:
            confirmed = blk.get("status") in ("confirmed", "official")
        return form, bool(confirmed), blk.get("source")
    hf, hc, hs = _side("home")
    af, ac, asrc = _side("away")
    return formation_adjustments(hf, af, hc, ac, hs, asrc)
