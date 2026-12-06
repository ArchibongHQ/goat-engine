"""ladder.py — ladder-aware de-vig for G.O.A.T. (holistic plan item E5, STAGED).

Status: staged build for coordinator review. NOT wired into the live
pipeline; live files are untouched. The B1 builder consumes this module
through the interface in ``ladder_interface.md`` (same staging dir).

What this module is
-------------------
An adaptation of the CLASSIFICATION in ORACLE's
``tools/oracle_engine/market_ladder.py`` (verified via
``oracle_methodology_pricing_selection.md`` §2.1) — which markets are
ladders and how their booksum behaves — NOT of ORACLE's anchor path.
ORACLE's anchor path serves 0 rungs today (plan correction L5d), so it
is deliberately not copied: G.O.A.T.'s anchored path is built here from
first principles and documented where it differs.

The problem
-----------
A ladder is a set of NESTED outcomes: Over 8.5 corners ⊃ Over 9.5 ⊃
Over 10.5 … — each deeper rung implies every shallower one. Summing
1/odds across the rungs therefore does NOT give a booksum in the usual
sense: on the 1 Dec 2026 SportyBet Nigeria board the Over rungs of one
corners ladder sum to ~2.3–3.3, not ~1.06. Normalising by that sum
(the naive de-vig) understates every rung's fair probability by roughly
a factor of three (e.g. Over 8.5 corners: naive 0.28 vs correct 0.69).
That error corrupts every probability downstream of ``p_fair`` —
confidence, edge, combined score, calibration — which is why this
matters under the accuracy-first objective.

The fix (three layers, in order)
--------------------------------
1. CLASSIFY. A rung set is ``cumulative`` (nested, same side across
   lines), ``partition`` (mutually exclusive outcomes of one market,
   e.g. Corner Range bands — normal de-vig untouched), ``unknown``
   (over-rounds past 1.15 with no nested family — deliberately
   unchanged, per ORACLE) or ``not_a_ladder`` (< 2 rungs).
2. PRICE EACH RUNG FROM ITS OWN TWO-WAY BOOK. On SportyBet Nigeria
   every ladder line carries its own Over/Under pair, and each pair is
   an ordinary two-way book (booksum ~1.06). The correct fair price of
   Over L is the per-line de-vig of that pair, by the default method
   (OO-EPC, P3). The ladder correction is the REFUSAL to normalise
   across rungs — the cross-rung sum is reported for audit, never
   used as a divisor.
3. ANCHOR WHEN A RUNG HAS NO TWO-WAY BOOK. If a rung is listed
   Over-only, its absolute probability is recovered by ratio-chaining
   from an anchored line: ``P(Over L) = P_anchor * pi_L / pi_anchor``
   where ``pi`` is the raw implied probability. This assumes the margin
   is spread proportionally across rungs — the same assumption the
   proportional de-vig makes — and it is stated on the output
   (``margin_source="ladder-ratio-anchored"``). With NO anchor anywhere
   in the ladder, absolute probabilities are REFUSED: only ORACLE's
   conditional shares (``fair_cumulative``) are returned, flagged
   ``absolute_probability: False`` — "an unanchored ladder's shares are
   NOT probabilities" (ORACLE, kept verbatim as a rule).

What is NOT in this module
--------------------------
* No Under-direction selection anywhere. Under rungs are priced (the
  checklist prices them) but nothing here selects anything; selection
  is B1's job under rule 17.
* No staking, no booking, no bet placement. Codes only, downstream.
* No fitted model IN THE DEFAULT PATH. OO-EPC is the DEFAULT de-vig
  (Peter's approval of arXiv proposal P3, 1 Dec 2026 ~19:50 WAT —
  Goto, Takeishi & Yairi 2026, arXiv:2604.17194): it replaces
  proportional de-vig wherever a fair price is computed, because on
  90,014 football matches x 5 bookmakers it beat Multiplicative, Shin
  and Power for the majority of bookmakers — with two honest limits
  carried in the code. (a) The evidence is 1X2 only; corners/totals
  de-vig behaviour is untested, so the per-family log-loss comparison
  (``compare_devig_logloss``) must be run on G.O.A.T.'s own scored
  fixtures and any family where OO-EPC does not win reverts to the
  legacy B1 mapping, with the negative result recorded. (b) OO-EPC is
  NOT universally best even on 1X2: Goto's own Table 1 has Shin/Power
  beating it for Bet365 and Power beating it for William Hill. The
  default is approved-now, the per-family validation is mandatory.
* FL-GLM (Goto et al. Algorithm 6) is DESIGNED here and FITTED ONLY
  AT THE 30-DAY GATE: one power parameter beta per league /
  market-family, fitted from scored data (``fit_fl_glm``), switched on
  per family only when its bootstrap CI excludes 0 (``fl_glm_gate``)
  and n >= 300. The Cardozo & Rivero-Wildemauwe (2026,
  arXiv:2609.12878) caution is enforced in code: beta is never
  imported with an assumed sign — favourite-longshot bias is
  weak-to-absent in sports and sign-unstable by aggregation, so beta
  is fitted on SportyBet Nigeria football per family or not used.
* No SportyBet fetching. Inputs are plain odds dicts / rung lists, so
  the module is pure and testable without network or live files.

ORACLE deviations (deliberate, recorded here and in the interface doc)
-----------------------------------------------------------------------
D-E5-1  ORACLE refuses a ladder with a missing rung. G.O.A.T. does not
        refuse the anchored path on a gap (SportyBet bookings ladders
        skip lines, e.g. Over 1.5/2.5/3.5/5.5): the ratio-chain needs
        no adjacency, and each rung still has its own two-way anchor.
        Exact-level masses are still only computed between adjacent
        listed rungs. The refusal survives for the unanchored
        conditional-share path.
D-E5-2  ORACLE gates the ladder path on booksum > 1.15 (``<= 1.15``
        keeps the existing de-vig untouched). G.O.A.T. classifies a
        nested set as ``cumulative`` whatever its booksum, because the
        per-line anchor price is the same maths either way; the
        ``margin_small`` flag records when the booksum is <= 1.15 so
        callers can see the gate would not have fired in ORACLE.
D-E5-3  ORACLE's ``ladder_levels`` recovers absolute level
        probabilities from the conditional shares plus a two-way
        anchor. G.O.A.T.'s ``ladder_levels`` instead ratio-chains the
        raw implied probabilities from the anchor (see layer 3 above).
        Same inputs, same refusal when unanchored; different arithmetic,
        chosen because it is exact under the proportional-margin
        assumption the rest of the pipeline already makes, and because
        it needs no adjacency.
"""

from __future__ import annotations

import math
import random
import re

__version__ = "0.2.0-e5-staged-p3"
__all__ = [
    "PARTITION_BOOKSUM_MAX",
    "SHIN_Z_MAX",
    "parse_over_under_label",
    "booksum",
    "devig_proportional",
    "devig_power",
    "devig_shin",
    "devig_oo_epc",
    "devig_market",
    "b1_method_for",
    "classify_ladder",
    "fair_cumulative",
    "naive_ladder_fair",
    "anchor_fair_two_way",
    "ladder_levels",
    "devig_ladder_market",
    "detect_ladder_groups",
    # P3 (Goto et al. 2026): FL-GLM fit + log-loss validation harness.
    "fl_glm_probabilities",
    "fit_fl_glm",
    "fl_glm_gate",
    "devig_logloss",
    "compare_devig_logloss",
    "legacy_b1_method_for",
]

# ORACLE market_ladder.py:80 — a partition sums to <= 1.15.
PARTITION_BOOKSUM_MAX = 1.15
# ORACLE core.py:134 — Shin insider-proportion cap.
SHIN_Z_MAX = 0.35
_SHIN_MAX_ITER = 80
_POWER_MAX_ITER = 100


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _check_odds(odds):
    """Validate a sequence of decimal odds; return a list of floats."""
    if not odds:
        raise ValueError("devig: empty odds list")
    out = []
    for o in odds:
        try:
            f = float(o)
        except (TypeError, ValueError):
            raise ValueError("devig: non-numeric odds %r" % (o,))
        if not math.isfinite(f) or f <= 1.0:
            raise ValueError("devig: odds must be finite and > 1.0, got %r" % (o,))
        out.append(f)
    return out


def booksum(odds):
    """Sum of implied probabilities, sum(1/odds). The book's overround + 1."""
    return sum(1.0 / o for o in _check_odds(odds))


_OVER_UNDER_RE = re.compile(r"^\s*(Over|Under)\s+(-?\d+(?:\.\d+)?)\s*$",
                            re.IGNORECASE)


def parse_over_under_label(label):
    """Parse an outcome label such as ``"Over 8.5"``.

    Returns ``{"side": "Over"|"Under", "line": float}`` or ``None`` when
    the label is not a totals line (e.g. "Home", "0-8", "Home (-0.5)").
    """
    if not isinstance(label, str):
        return None
    m = _OVER_UNDER_RE.match(label)
    if not m:
        return None
    return {"side": m.group(1).capitalize(), "line": float(m.group(2))}


# ---------------------------------------------------------------------------
# Standard de-vig methods (B1 step 1 mapping; ORACLE hfpts_devig.py /
# oracle_engine/core.py). All return probabilities summing to k.
# ---------------------------------------------------------------------------

def devig_proportional(odds, k=1):
    """Proportional (multiplicative) de-vig: p_i = pi_i / S * k.

    B1's method for two-way and multi-winner markets. Assumes the margin
    is spread in proportion to implied probability.
    """
    odds = _check_odds(odds)
    inv = [1.0 / o for o in odds]
    s = sum(inv)
    if s <= 0:
        raise ValueError("devig_proportional: non-positive booksum")
    return [v / s * k for v in inv]


def devig_power(odds, k=1):
    """Power de-vig: p_i = pi_i ** e, e solved so sum(p_i) == k.

    B1's method for many-way markets. e > 1 shrinks small probabilities
    proportionally more (favourite-longshot bias correction). Solved by
    bisection; falls back to proportional if no root brackets.
    """
    odds = _check_odds(odds)
    inv = [1.0 / o for o in odds]
    if sum(inv) <= k:
        return devig_proportional(odds, k=k)

    def total(e):
        return sum(v ** e for v in inv)

    lo, hi = 1.0, 2.0
    while total(hi) > k and hi < 64.0:
        hi *= 2.0
    if total(hi) > k:
        return devig_proportional(odds, k=k)
    for _ in range(_POWER_MAX_ITER):
        mid = 0.5 * (lo + hi)
        if total(mid) > k:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    e = 0.5 * (lo + hi)
    out = [v ** e for v in inv]
    s = sum(out)
    return [v / s * k for v in out]


def _shin_probs(inv, s, z):
    """Shin (1992) probabilities for insider share z (single-winner)."""
    if z <= 0.0:
        return [v / math.sqrt(s) for v in inv]
    out = []
    for pi in inv:
        val = math.sqrt(z * z + 4.0 * (1.0 - z) * pi * pi / s) - z
        out.append(val / (2.0 * (1.0 - z)))
    return out


def devig_shin(odds, k=1):
    """Shin de-vig (single-winner only, k == 1).

    Solves for the insider-trading share z (bisection, capped at
    SHIN_Z_MAX = 0.35 per ORACLE core.py) such that the Shin
    probabilities sum to 1. Returns None when k != 1 (ORACLE
    hfpts_devig.py: Shin is single-winner only; the caller falls back
    to proportional) or when the root lies beyond the cap and the
    capped values cannot be normalised sanely.
    """
    if k != 1:
        return None
    odds = _check_odds(odds)
    if len(odds) < 2:
        raise ValueError("devig_shin: need at least 2 outcomes")
    inv = [1.0 / o for o in odds]
    s = sum(inv)
    if s <= 1.0:
        return devig_proportional(odds, k=1)

    def gap(z):
        return sum(_shin_probs(inv, s, z)) - 1.0

    if gap(0.0) <= 0:
        return devig_proportional(odds, k=1)
    if gap(SHIN_Z_MAX) > 0:
        # Root beyond the cap: use the capped z and renormalise (documented
        # fallback; the cap binds only on very heavy overrounds).
        out = _shin_probs(inv, s, SHIN_Z_MAX)
        tot = sum(out)
        return [v / tot for v in out]
    lo, hi = 0.0, SHIN_Z_MAX
    for _ in range(_SHIN_MAX_ITER):
        mid = 0.5 * (lo + hi)
        if gap(mid) > 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return _shin_probs(inv, s, 0.5 * (lo + hi))


def devig_oo_epc(odds, k=1):
    """OO-EPC de-vig (Goto, Takeishi & Yairi 2026, arXiv:2604.17194,
    Algorithm 5). OPT-IN ONLY — not the default.

    sigma_i = sqrt(pi_i * (1 - pi_i) / pi_i) = sqrt(1 - pi_i);
    z = (sum(pi) - k) / sum(sigma);  p_i = pi_i - z * sigma_i.
    If the paper's constraint (z < pi_i / sigma_i for every i) fails,
    falls back to proportional, exactly as the paper prescribes.
    Returns (probabilities, used_fallback: bool).
    """
    odds = _check_odds(odds)
    inv = [1.0 / o for o in odds]
    sigmas = [math.sqrt(max(0.0, 1.0 - v)) for v in inv]
    denom = sum(sigmas)
    if denom <= 0:
        return devig_proportional(odds, k=k), True
    z = (sum(inv) - k) / denom
    if all(z < (v / sg if sg > 0 else float("inf"))
           for v, sg in zip(inv, sigmas)):
        out = [v - z * sg for v, sg in zip(inv, sigmas)]
        if all(v > 0 for v in out):
            return out, False
    return devig_proportional(odds, k=k), True


def b1_method_for(n_outcomes, k=1):
    """B1 step 1 default de-vig method — POWER (D2, approved 3 Dec 2026).

    D2 supersedes P3's OO-EPC default for the LIVE path: power is live,
    OO-EPC is the shadow trial. OO-EPC becomes live only if it wins
    ``goat_pricing.devig_trial_record`` at n >= 300 AND Peter approves.
    The legacy B1 mapping (proportional for two-way / multi-winner,
    Shin for three-way, power for many-way) is kept as
    ``legacy_b1_method_for``: it is the comparison arm of the
    per-family validation and the fallback a family reverts to if
    power does not win on SportyBet Nigeria scored fixtures.
    """
    return "power"


def legacy_b1_method_for(n_outcomes, k=1):
    """Pre-P3 B1 mapping (ORACLE hfpts_stats_story.py p_fair_of):
    proportional for two-way / multi-winner, Shin for three-way,
    power for many-way. Retained as the validation comparison arm and
    the per-family fallback. NOT the default."""
    if n_outcomes == 2 or k != 1:
        return "proportional"
    if n_outcomes == 3:
        return "shin"
    return "power"


def devig_market(odds, method=None, k=1):
    """De-vig one ordinary (non-ladder) book.

    ``method``: "power" (DEFAULT, D2-approved) | "proportional" |
    "oo_epc" | "shin". None -> "power". Shin returns None for k != 1
    and the caller falls back to proportional (ORACLE behaviour); this
    function applies that fallback and records it. OO-EPC falls back
    to proportional when the paper's constraint fails, likewise
    recorded. Returns a dict with probabilities, fair odds, method
    actually used and the booksum — never a bare list, so callers
    cannot mistake a ladder share for a probability.
    """
    odds = _check_odds(odds)
    if method is None:
        method = b1_method_for(len(odds), k=k)
    used = method
    fallback = None
    if method == "shin":
        probs = devig_shin(odds, k=k)
        if probs is None:
            probs = devig_proportional(odds, k=k)
            used = "proportional"
            fallback = "shin-undefined-for-k!=1"
    elif method == "power":
        probs = devig_power(odds, k=k)
    elif method == "oo_epc":
        probs, fb = devig_oo_epc(odds, k=k)
        if fb:
            used = "proportional"
            fallback = "oo-epc-constraint-failed"
    elif method == "proportional":
        probs = devig_proportional(odds, k=k)
    else:
        raise ValueError("devig_market: unknown method %r" % (method,))
    return {
        "probabilities": probs,
        "fair_odds": [1.0 / p if p > 0 else float("inf") for p in probs],
        "method": used,
        "method_requested": method,
        "fallback": fallback,
        "booksum": sum(1.0 / o for o in odds),
        "k": k,
    }


# ---------------------------------------------------------------------------
# Ladder classification (ORACLE market_ladder.py, adapted)
# ---------------------------------------------------------------------------

def _sorted_rungs(rungs):
    """Normalise rung dicts to (line, odds) sorted by line; validate."""
    norm = []
    for r in rungs:
        try:
            line = float(r["line"])
            odds = float(r["odds"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("ladder rung needs numeric 'line' and 'odds': %r" % (r,))
        if not math.isfinite(line) or not math.isfinite(odds) or odds <= 1.0:
            raise ValueError("ladder rung has invalid line/odds: %r" % (r,))
        norm.append((line, odds))
    norm.sort(key=lambda t: t[0])
    if len({ln for ln, _ in norm}) != len(norm):
        raise ValueError("ladder has duplicate lines: %r" % (rungs,))
    return norm


def classify_ladder(rungs, side="Over"):
    """Classify one same-side rung set (all Over, or all Under).

    ``rungs``: list of {"line": float, "odds": float}.
    Returns a dict: kind in {"cumulative", "unknown", "not_a_ladder"},
    booksum, n_rungs, nested, monotonic, margin_small, refused, reason.
    A set is nested when the rungs are strictly ordered by line with
    strictly monotone implied probabilities in the direction the side
    requires (Over: decreasing with line; Under: increasing with line).
    """
    if not rungs or len(rungs) < 2:
        return {"kind": "not_a_ladder", "booksum": None, "n_rungs": len(rungs or []),
                "nested": False, "monotonic": False, "margin_small": False,
                "refused": False, "reason": "fewer than 2 rungs"}
    norm = _sorted_rungs(rungs)
    inv = [1.0 / o for _, o in norm]
    total = sum(inv)
    if side == "Over":
        monotonic = all(inv[i] > inv[i + 1] for i in range(len(inv) - 1))
    elif side == "Under":
        monotonic = all(inv[i] < inv[i + 1] for i in range(len(inv) - 1))
    else:
        raise ValueError("classify_ladder: side must be 'Over' or 'Under'")
    nested = monotonic
    lines = [ln for ln, _ in norm]
    gaps = [round(lines[i + 1] - lines[i], 6) for i in range(len(lines) - 1)]
    if not nested:
        kind = "unknown"
        reason = ("rungs are not nested/monotone: a deeper rung is priced "
                  "shorter than (or equal to) a shallower one — refusing "
                  "the ladder path, leave unchanged (ORACLE unknown)")
        refused = True
    else:
        kind = "cumulative"
        reason = "nested %s rungs; cross-rung booksum %.3f is not a margin" % (side, total)
        refused = False
    return {"kind": kind, "booksum": total, "n_rungs": len(norm),
            "nested": nested, "monotonic": monotonic,
            "margin_small": total <= PARTITION_BOOKSUM_MAX,
            "refused": refused, "reason": reason, "gaps": gaps,
            "lines": lines}


def fair_cumulative(rungs, side="Over"):
    """ORACLE ``fair_cumulative``: conditional shares, NOT probabilities.

    q_i = inv_i / sum(inv_j for j >= i) for Over rungs ordered by line
    (for Under rungs the tail runs the other way: j <= i, since Under L
    is implied by Under of any smaller line — implemented by reversing).
    Refuses (returns {"error": ...}) on < 2 rungs, non-monotone rungs,
    or invalid odds. Callers MUST NOT present shares as probabilities;
    the result carries ``absolute_probability: False``.
    """
    try:
        norm = _sorted_rungs(rungs)
    except ValueError as exc:
        return {"error": str(exc), "absolute_probability": False}
    if len(norm) < 2:
        return {"error": "fewer than 2 rungs", "absolute_probability": False}
    cls = classify_ladder(rungs, side=side)
    if cls["kind"] != "cumulative":
        return {"error": cls["reason"], "absolute_probability": False,
                "classification": cls}
    inv = [1.0 / o for _, o in norm]
    if side == "Under":
        # Under rungs nest downward: P(Under L_i) conditions on the tail
        # of smaller lines. Reverse, apply the same tail-share formula,
        # then reverse back.
        inv = inv[::-1]
        norm = norm[::-1]
    shares = []
    for i in range(len(inv)):
        tail = sum(inv[i:])
        shares.append(inv[i] / tail if tail > 0 else None)
    if side == "Under":
        shares = shares[::-1]
        norm = norm[::-1]
    return {"shares": [{"line": ln, "odds": o, "conditional_share": q}
                       for (ln, o), q in zip(norm, shares)],
            "margin": cls["booksum"] - 1.0,
            "margin_source": "ladder-cumulative",
            "absolute_probability": False,
            "classification": cls}


def naive_ladder_fair(rungs):
    """THE WRONG BASELINE, for measurement and mutation tests only.

    Normalises all same-side rungs by their joint booksum — the mistake
    ladder-aware de-vig exists to prevent. Never use for pricing.
    """
    norm = _sorted_rungs(rungs)
    inv = [1.0 / o for _, o in norm]
    s = sum(inv)
    return [{"line": ln, "odds": o, "p_naive": v / s}
            for (ln, o), v in zip(norm, inv)]


# ---------------------------------------------------------------------------
# Anchored ladder pricing (the G.O.A.T. path; ORACLE's anchor serves 0
# rungs today, so this is a fresh build, not a port)
# ---------------------------------------------------------------------------

def anchor_fair_two_way(over_odds, under_odds, method=None):
    """Fair P(Over L) from that line's own Over/Under pair.

    Each line's pair is an ordinary two-way book; the default de-vig
    is OO-EPC (P3). Returns {"p_over":..., "p_under":...,
    "booksum":..., "method":...}.
    """
    res = devig_market([over_odds, under_odds], method=method, k=1)
    return {"p_over": res["probabilities"][0],
            "p_under": res["probabilities"][1],
            "fair_odds_over": res["fair_odds"][0],
            "fair_odds_under": res["fair_odds"][1],
            "booksum": res["booksum"], "method": res["method"]}


def ladder_levels(rungs, anchor_line, anchor_p_over):
    """Absolute P(Over L) for every rung, ratio-chained from one anchor.

    P(Over L) = anchor_p_over * pi_L / pi_anchor, pi = 1/odds. Exact
    under the proportional-margin assumption. Also returns the exact
    level masses P(L_i < X <= L_{i+1}) between adjacent listed rungs.
    Refuses ({"error": ...}) when the anchor line is not among the
    rungs or the anchor probability is not in (0, 1). A gap between
    listed lines does NOT refuse: the interval mass is simply coarser
    (deviation D-E5-1).
    """
    try:
        norm = _sorted_rungs(rungs)
    except ValueError as exc:
        return {"error": str(exc)}
    lines = [ln for ln, _ in norm]
    if anchor_line not in lines:
        return {"error": "anchor line %r is not among the rungs %r"
                % (anchor_line, lines)}
    if not (0.0 < anchor_p_over < 1.0):
        return {"error": "anchor_p_over must be in (0, 1), got %r"
                % (anchor_p_over,)}
    pi_anchor = 1.0 / dict(norm)[anchor_line]
    levels = []
    for ln, o in norm:
        p = anchor_p_over * (1.0 / o) / pi_anchor
        levels.append({"line": ln, "odds": o, "p_over": p,
                       "fair_odds_over": 1.0 / p if p > 0 else float("inf")})
    masses = []
    for a, b in zip(levels, levels[1:]):
        masses.append({"interval": (a["line"], b["line"]),
                       "p_exact_level": a["p_over"] - b["p_over"]})
    return {"levels": levels, "exact_level_masses": masses,
            "anchor_line": anchor_line, "anchor_p_over": anchor_p_over,
            "margin_source": "ladder-ratio-anchored",
            "absolute_probability": True}


def devig_ladder_market(group, method=None):
    """Price every rung of one ladder market. THE main entry for B1.

    ``method``: de-vig method for the per-line two-way anchors;
    None -> OO-EPC (P3 default). The ladder correction itself (refuse
    cross-rung normalisation) is method-independent.

    ``group``: {"event_id": str, "market_id": str, "market_name": str,
    "lines": [{"line": float, "over_odds": float|None,
               "under_odds": float|None}]} — the SportyBet shape, one
    entry per line, both sides where listed.

    Per line:
    * both sides present -> price from its own two-way book
      (``margin_source="ladder-per-line-anchor"``). This is the
      SportyBet-normal case and the correct fair price.
    * one side only, another line anchored -> ratio-chain from the
      nearest anchored line (``"ladder-ratio-anchored"``).
    * no anchor anywhere -> refuse absolute probabilities; return the
      conditional shares only (``p_fair`` None, ``absolute_probability``
      False).
    The naive cross-rung booksum and naive probability are reported on
    every line for audit (``naive_booksum_over``, ``p_naive_over``) so
    the ~3x error stays visible; they are never used as prices.
    """
    lines = sorted(group.get("lines", []), key=lambda d: d["line"])
    # Odds <= 1.0 are not bookable prices on this feed (0.0 = suspended /
    # void placeholder; 1.00 = stake-returned placeholder). Drop such a
    # side from its line rather than letting it poison the ladder maths;
    # a line left with no usable side is dropped, and the drop is counted.
    n_dropped_sides = 0
    clean_lines = []
    for d in lines:
        row = dict(d)
        for side_key in ("over_odds", "under_odds"):
            o = row.get(side_key)
            if o is not None:
                try:
                    o = float(o)
                except (TypeError, ValueError):
                    o = None
                if o is None or not math.isfinite(o) or o <= 1.0:
                    row[side_key] = None
                    n_dropped_sides += 1
        if row.get("over_odds") is not None or row.get("under_odds") is not None:
            clean_lines.append(row)
    lines = clean_lines
    if len(lines) < 2:
        return {"error": "not a ladder: fewer than 2 lines with usable odds",
                "event_id": group.get("event_id"),
                "market_id": group.get("market_id"),
                "dropped_unusable_sides": n_dropped_sides}
    over_rungs = [{"line": d["line"], "odds": d["over_odds"]}
                  for d in lines if d.get("over_odds")]
    under_rungs = [{"line": d["line"], "odds": d["under_odds"]}
                   for d in lines if d.get("under_odds")]
    cls_over = classify_ladder(over_rungs, side="Over") if len(over_rungs) >= 2 else None
    cls_under = classify_ladder(under_rungs, side="Under") if len(under_rungs) >= 2 else None
    naive = naive_ladder_fair(over_rungs) if len(over_rungs) >= 2 else []
    naive_by_line = {r["line"]: r["p_naive"] for r in naive}
    naive_booksum = cls_over["booksum"] if cls_over else None

    # Anchored lines: those with both sides.
    anchored = {}
    for d in lines:
        if d.get("over_odds") and d.get("under_odds"):
            a = anchor_fair_two_way(d["over_odds"], d["under_odds"], method=method)
            anchored[d["line"]] = a
    # Ratio-chain levels for the Over side from the nearest anchor.
    chained = None
    if anchored and over_rungs:
        anchor_line = min(anchored, key=lambda ln: abs(ln - lines[len(lines) // 2]["line"]))
        chained = ladder_levels(over_rungs, anchor_line,
                                anchored[anchor_line]["p_over"])
        if "error" in chained:
            chained = None
    chained_by_line = {}
    if chained:
        chained_by_line = {lv["line"]: lv for lv in chained["levels"]}

    out_lines = []
    for d in lines:
        ln = d["line"]
        entry = {"line": ln, "over_odds": d.get("over_odds"),
                 "under_odds": d.get("under_odds"),
                 "naive_booksum_over": naive_booksum,
                 "p_naive_over": naive_by_line.get(ln)}
        if ln in anchored:
            a = anchored[ln]
            entry.update({"p_fair_over": a["p_over"],
                          "p_fair_under": a["p_under"],
                          "fair_odds_over": a["fair_odds_over"],
                          "fair_odds_under": a["fair_odds_under"],
                          "per_line_booksum": a["booksum"],
                          "method": a["method"],
                          "margin_source": "ladder-per-line-anchor",
                          "absolute_probability": True})
        elif ln in chained_by_line:
            lv = chained_by_line[ln]
            entry.update({"p_fair_over": lv["p_over"],
                          "p_fair_under": None,
                          "fair_odds_over": lv["fair_odds_over"],
                          "fair_odds_under": None,
                          "per_line_booksum": None,
                          "method": method,
                          "margin_source": "ladder-ratio-anchored",
                          "absolute_probability": True})
        else:
            entry.update({"p_fair_over": None, "p_fair_under": None,
                          "fair_odds_over": None, "fair_odds_under": None,
                          "per_line_booksum": None, "method": method,
                          "margin_source": "ladder-conditional-only",
                          "absolute_probability": False})
        out_lines.append(entry)
    shares = fair_cumulative(over_rungs, side="Over") if len(over_rungs) >= 2 else None
    return {"event_id": group.get("event_id"),
            "market_id": group.get("market_id"),
            "market_name": group.get("market_name"),
            "dropped_unusable_sides": n_dropped_sides,
            "classification_over": cls_over,
            "classification_under": cls_under,
            "conditional_shares_over": shares,
            "lines": out_lines}


# ---------------------------------------------------------------------------
# P3 — FL-GLM fitting pipeline (DESIGN NOW, FIT ONLY AT THE 30-DAY GATE)
# and the per-family log-loss validation harness.
#
# Goto et al. 2026 (arXiv:2604.17194), Algorithm 6: FL-GLM raises the
# inverse odds to one fitted power and normalises,
#     p_i(beta) = pi_i ** beta / sum_j pi_j ** beta,
# with beta = 1 exactly equivalent to multiplicative de-vig (the
# paper's Property 5: beta = 1 assumes no favourite-longshot bias;
# beta > 1 shrinks longshots). ONE parameter per league /
# market-family, fitted by maximum log-likelihood on SCORED fixtures
# (settled outcomes, one row per fixture-book). Nothing here fits on
# live or unscored data: fit_fl_glm takes scored rows as its input,
# and fl_glm_gate refuses to switch a family on until n >= 300
# (the A4 minN) AND the bootstrap CI on delta = beta - 1 excludes 0.
#
# Cardozo & Rivero-Wildemauwe (2026, arXiv:2609.12878) caution, ENFORCED:
# favourite-longshot bias is weak-to-absent in sports specifically and
# sign-unstable by aggregation, so beta is NEVER imported with an
# assumed sign. A family whose CI includes 0 stays on OO-EPC. A fitted
# beta < 1 (reverse bias — longshots UNDER-priced) is accepted if the
# data says so; the code does not constrain the sign.
# ---------------------------------------------------------------------------

FL_GLM_MIN_N = 300  # A4 significance-gate minN; also the switch bar.


def fl_glm_probabilities(odds, beta):
    """FL-GLM probabilities for one book at a fitted beta.

    beta = 1 -> multiplicative de-vig exactly. beta > 1 shrinks
    longshots (classic favourite-longshot bias); beta < 1 does the
    reverse. Raises ValueError on non-positive beta.
    """
    if not isinstance(beta, (int, float)) or beta <= 0:
        raise ValueError("fl_glm_probabilities: beta must be > 0, got %r"
                         % (beta,))
    odds = _check_odds(odds)
    inv = [1.0 / o for o in odds]
    w = [v ** beta for v in inv]
    s = sum(w)
    return [x / s for x in w]


def _fl_glm_loglik(rows, beta):
    """Total log-likelihood of scored rows at beta.

    ``rows``: list of (odds_list, winner_index) for single-winner
    books of ONE family. Probabilities are clipped at 1e-12 so a
    zero never produces -inf silently; a clipped row still counts.
    """
    total = 0.0
    for odds, winner in rows:
        p = fl_glm_probabilities(odds, beta)[winner]
        total += math.log(max(p, 1e-12))
    return total


def _fl_glm_best_beta(rows, lo=0.5, hi=2.0, step=0.01):
    """Grid-search the max-log-likelihood beta (coarse then refined)."""
    best_beta, best_ll = None, None
    b = lo
    while b <= hi + 1e-9:
        ll = _fl_glm_loglik(rows, b)
        if best_ll is None or ll > best_ll:
            best_beta, best_ll = b, ll
        b += step
    # Refine +- one coarse step at 0.001 resolution.
    lo2, hi2 = max(0.05, best_beta - step), best_beta + step
    b = lo2
    while b <= hi2 + 1e-9:
        ll = _fl_glm_loglik(rows, b)
        if ll > best_ll:
            best_beta, best_ll = b, ll
        b += 0.001
    return best_beta, best_ll


def fit_fl_glm(rows, n_bootstrap=100, seed=7, min_n=FL_GLM_MIN_N):
    """Fit FL-GLM's single beta on scored rows of ONE family.

    Returns a dict: beta, delta (= beta - 1; 0 is the no-bias point),
    loglik at beta and at beta = 1, n, bootstrap 95% CI on delta
    (percentile, ``n_bootstrap`` resamples, seeded), and whether the
    CI excludes 0. Does NOT decide the switch — that is fl_glm_gate.
    Raises ValueError when rows is empty. With n < min_n the fit is
    still computed (for inspection) but the gate will refuse it.
    Pure Python: the bootstrap refits on a coarse grid (step 0.05),
    so cost is ~ n_bootstrap * 31 * n log-likelihood evaluations.
    """
    if not rows:
        raise ValueError("fit_fl_glm: no scored rows")
    for odds, winner in rows:
        _check_odds(odds)
        if not (0 <= winner < len(odds)):
            raise ValueError("fit_fl_glm: winner index out of range: %r"
                             % (winner,))
    beta, ll = _fl_glm_best_beta(rows)
    ll1 = _fl_glm_loglik(rows, 1.0)
    n = len(rows)
    rng = random.Random(seed)
    deltas = []
    for _ in range(n_bootstrap):
        sample = [rows[rng.randrange(n)] for _ in range(n)]
        b_b, _ = _fl_glm_best_beta(sample, step=0.05)
        deltas.append(b_b - 1.0)
    deltas.sort()
    lo_i = int(0.025 * len(deltas))
    hi_i = min(len(deltas) - 1, int(0.975 * len(deltas)))
    ci_low, ci_high = deltas[lo_i], deltas[hi_i]
    return {"beta": round(beta, 3), "delta": round(beta - 1.0, 3),
            "loglik": ll, "loglik_beta_1": ll1,
            "loglik_gain_per_row": (ll - ll1) / n,
            "n": n, "n_bootstrap": n_bootstrap,
            "ci_low": round(ci_low, 3), "ci_high": round(ci_high, 3),
            "ci_excludes_zero": bool(ci_low > 0 or ci_high < 0),
            "min_n": min_n}


def fl_glm_gate(fit, min_n=FL_GLM_MIN_N):
    """Decide whether ONE family switches from OO-EPC to its fitted FL-GLM.

    Switch requires BOTH: n >= min_n (default 300, the A4 bar) AND the
    bootstrap CI on delta = beta - 1 excludes 0. Anything else stays
    on OO-EPC. The gate never auto-applies: it returns a decision dict
    for the A4 significance gate / owner review to act on.
    """
    n_ok = fit["n"] >= min_n
    ci_ok = bool(fit.get("ci_excludes_zero"))
    switch = bool(n_ok and ci_ok)
    reasons = []
    if not n_ok:
        reasons.append("n=%d below min_n=%d" % (fit["n"], min_n))
    if not ci_ok:
        reasons.append("CI on delta [%s, %s] includes 0"
                       % (fit.get("ci_low"), fit.get("ci_high")))
    if switch:
        reasons.append("CI excludes 0 at n=%d; switch proposed, not applied"
                       % fit["n"])
    return {"switch": switch, "beta": fit.get("beta"),
            "delta": fit.get("delta"), "n": fit.get("n"),
            "reasons": reasons}


def devig_logloss(odds, winner, method, beta=None):
    """Log-loss of one de-vigged book against its settled outcome.

    Single-winner books only (k = 1): -log p_winner. ``method`` is any
    devig_market method, or "fl_glm" (requires beta). Used by the
    per-family validation harness below.
    """
    if method == "fl_glm":
        if beta is None:
            raise ValueError("devig_logloss: fl_glm needs a beta")
        probs = fl_glm_probabilities(odds, beta)
    else:
        probs = devig_market(odds, method=method, k=1)["probabilities"]
    return -math.log(max(probs[winner], 1e-12))


def compare_devig_logloss(rows, methods=("oo_epc", "proportional",
                                         "shin", "power"), beta=None):
    """Per-family log-loss comparison of de-vig methods on scored rows.

    ``rows``: scored (odds_list, winner_index) rows of ONE family
    (single-winner books, k = 1). Returns mean log-loss per method,
    the winner, and whether OO-EPC wins. THE P3 validation test:
    run this on G.O.A.T.'s own scored fixtures per family; OO-EPC
    must win on 1X2 before it becomes the default anywhere else, and
    any family where it does not win reverts to the legacy B1 method
    for that family, with the negative result recorded. A deliberately
    biased de-vig (e.g. raw multiplicative on a longshot-heavy family,
    or an anti-power) is expected to score measurably worse — see the
    mutation test in test_ladder.py.
    """
    if not rows:
        raise ValueError("compare_devig_logloss: no scored rows")
    out = {"n": len(rows)}
    for method in methods:
        losses = [devig_logloss(odds, winner, method, beta=beta)
                  for odds, winner in rows]
        out[method] = sum(losses) / len(losses)
    present = [m for m in methods if m in out]
    out["winner"] = min(present, key=lambda m: out[m])
    out["oo_epc_wins"] = out["winner"] == "oo_epc"
    return out


def detect_ladder_groups(markets, event_id=None):
    """Group raw SportyBet market dicts into ladder candidates.

    ``markets``: the ``odds.markets`` list of one fixture (dicts with
    id/name/desc/outcomes). Groups by (id, name); a group is a ladder
    candidate when it has >= 2 lines with an Over/Under pair on at
    least one line. Returns a list of ``group`` dicts ready for
    ``devig_ladder_market``. Single-line O/U books are NOT ladders and
    are not returned (plain two-way de-vig applies).
    """
    grouped = {}
    for m in markets or []:
        if not isinstance(m, dict):
            continue
        outcomes = m.get("outcomes") or {}
        for label, odds in outcomes.items():
            parsed = parse_over_under_label(label)
            if parsed is None:
                continue
            key = (str(m.get("id")), str(m.get("name")))
            slot = grouped.setdefault(key, {})
            line = parsed["line"]
            row = slot.setdefault(line, {"line": line, "over_odds": None,
                                         "under_odds": None})
            try:
                o = float(odds)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(o) or o <= 1.0:
                continue  # 0.0 / 1.00 placeholders are not bookable prices
            if parsed["side"] == "Over":
                row["over_odds"] = o
            else:
                row["under_odds"] = o
    groups = []
    for (mid, name), slot in sorted(grouped.items()):
        rows = [slot[ln] for ln in sorted(slot)]
        if len(rows) < 2:
            continue
        groups.append({"event_id": event_id, "market_id": mid,
                       "market_name": name, "lines": rows})
    return groups
