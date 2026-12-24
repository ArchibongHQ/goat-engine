"""Market manifest: every raw offered outcome gets one disposition.

Seeded from the raw payload before any filter runs, so unknown
markets, parse failures and unpriced variants cannot vanish into a
continue or hide behind a priced sibling in the same family. Raw
outcome count must equal the sum of disposition counts per fixture
and per board. A mismatch is a gate failure, never a warning.

Dispositions, exactly one per raw outcome (plus one row per market
with no usable outcomes):
- priced_selectable: a priced leg consumed this exact outcome and
  the register stage allows it to ship subject to the normal gates.
- priced_shadow: priced and recorded, never ships until proof passes.
- evaluated_not_selected: priced, considered, not chosen.
- banned_direction: Under or GG-No, never selected.
- record_only: no data basis exists, named reason from the register.
- market_unmodeled: selectable or shadow family with no pricing arm
  for this exact outcome, or a new unmapped name. Explicit, counted
  and named, never silent. Shipping a pick beside unmodeled rows is
  allowed; silence about them is not.
- invalid_offer: bad status, empty outcomes, bad odds, bad row.
- duplicate_offer: exact repeat of an earlier row, winner named.

Register failure fails closed: build_manifest raises, because
coverage that cannot be computed must never read as full coverage.

Expressibility, reconciled from the frozen completeness branch:
grid predicates below price the shadow families the register calls
grid priced (exact goals, odd or even, winning margin, which team
to score) plus core families from one score grid, so they cannot
contradict each other. Settlement is a five number vector (win,
half win, push, half loss, loss) summing to 1. Integer lines fill
push. Quarter lines fill the half fields. Pricing here adds no
live caller and promotes no shadow family. A family with no grid
predicate returns None, which means market_unmodeled, never a
guessed price.
"""

import hashlib
import json

try:
    from market_register import (classify_market, effective_market_name,
                                 is_under_direction)
except Exception:  # fail closed, never read as full coverage
    classify_market = None
    effective_market_name = lambda market: ""
    is_under_direction = None

__all__ = [
    "DISPOSITIONS", "build_manifest", "validate_manifest",
    "board_manifest", "manifest_summary", "price_grid_market",
    "settlement_vector", "GRID_PREDICATE_FAMILIES",
]

GRID_PREDICATE_FAMILIES = frozenset({
    "1x2", "btts", "totals", "asian_totals", "exact_goals",
    "odd_even", "winning_margin", "which_team_to_score",
    "goal_bounds", "excluded_number_of_goals", "double_chance",
    "draw_no_bet", "clean_sheet", "win_to_nil",
})

DISPOSITIONS = (
    "priced_selectable", "priced_shadow", "evaluated_not_selected",
    "banned_direction", "record_only", "market_unmodeled",
    "invalid_offer", "duplicate_offer",
)

# Canonical leg market names that price a differently named raw
# market. Exact identity otherwise: market name plus specifier plus
# outcome, never market id.
_LEG_MARKET_ALIASES = {
    "BTTS": ("GG/NG", "BTTS", "Both Teams To Score"),
    "AH": ("Handicap",),
    "Asian Handicap": ("Handicap",),
    "Corners": ("Corners - Over/Under",),
}


def _banned(name, outcome, family):
    """Shared banned-direction truth.

    Both Halves Under 1.5 outcome Yes is banned. Outcome No is
    lawful. GG-No and Under outcomes are banned. One classifier
    owns this rule so manifest, Arbiter and acceptance cannot drift.
    """
    return bool(is_under_direction is not None
                and is_under_direction(name, outcome, family))


def canonical_specifier(specifier):
    """Canonical numeric specifier for exact identity matching.

    total=1.0 and total=1 are the same line. hcp=-1.0 and hcp=-1
    are the same line. Colon handicap forms stay distinct because
    they are three-way markets with different settlement.
    """
    spec = str(specifier or "").strip()
    if "=" not in spec:
        return spec
    key, value = spec.split("=", 1)
    try:
        # float("-0") renders "-0"; the book writes hcp=0 for level
        # ball, so negative zero must canonicalise to plain zero or
        # the Away (0) leg never matches its offered identity.
        return "%s=%g" % (key.strip(), float(value) + 0.0
                          if float(value) else 0.0)
    except (TypeError, ValueError):
        return spec


def _leg_keys(legs):
    keys = set()
    for leg in legs or []:
        if not isinstance(leg, dict):
            continue
        market = (leg.get("market_name") or leg.get("market")
                  or "").strip()
        spec = canonical_specifier(leg.get("specifier"))
        outcome = (leg.get("outcome") or "").strip()
        if not market or not outcome:
            continue
        for name in _LEG_MARKET_ALIASES.get(market, (market,)):
            keys.add((name, spec, outcome))
    return keys


def _row(event, market, cls, outcome, disposition, reason, odds=None,
         banned_direction=False):
    cls = cls or {"family": "unmapped", "stage": "record_only",
                  "reason": "unclassified"}
    return {
        "eventId": (event or {}).get("eventId"),
        "market": effective_market_name(market),
        "desc": market.get("desc") or "",
        "specifier": market.get("specifier") or "",
        "outcome": outcome,
        "odds": odds,
        "status": market.get("status"),
        "family": cls["family"],
        "stage": cls["stage"],
        "banned_direction": bool(banned_direction),
        "disposition": disposition,
        "reason": reason,
    }


def build_manifest(event, priced_legs=None, evaluated_legs=None):
    """One row per raw offered outcome for one fixture.

    event: dict with eventId and odds.markets (raw payload shape).
    priced_legs: legs the engine priced (market, specifier, outcome).
    evaluated_legs: priced but not selected record legs.
    Raises ValueError when the register is missing.
    """
    if classify_market is None:
        raise ValueError(
            "market_register unavailable: coverage cannot be computed, "
            "fixture withheld, never read as full coverage")
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    priced = _leg_keys(priced_legs)
    evaluated = _leg_keys(evaluated_legs)
    rows, seen, raw_outcomes = [], {}, 0
    for m in markets:
        if not isinstance(m, dict):
            rows.append(_row(event, {}, None, None, "invalid_offer",
                             "market_row_not_object"))
            raw_outcomes += 1
            continue
        name = effective_market_name(m)
        spec = m.get("specifier") or ""
        if isinstance(spec, str):
            spec = spec.strip()
        outcomes = m.get("outcomes") or {}
        if isinstance(outcomes, list):
            outcomes = {str(o.get("desc") or o.get("name") or ""):
                        o.get("odds") for o in outcomes
                        if isinstance(o, dict)}
        cls = classify_market(name, m.get("desc") or "")
        if not outcomes:
            raw_outcomes += 1
            rows.append(_row(event, m, cls, None, "invalid_offer",
                             "empty_outcomes"))
            continue
        for outcome, odds in outcomes.items():
            raw_outcomes += 1
            outcome = str(outcome).strip()
            key = (name, canonical_specifier(spec), outcome)
            if key in seen:
                rows.append(_row(event, m, cls, outcome,
                                 "duplicate_offer",
                                 "duplicate_of_row_%d" % seen[key],
                                 odds=odds))
                continue
            seen[key] = len(rows)
            status = m.get("status")
            in_priced = key in priced
            in_eval = key in evaluated
            if status not in (0, None):
                disp, reason = "invalid_offer", "bad_status_%s" % status
            elif (isinstance(odds, bool)
                    or not isinstance(odds, (int, float)) or odds <= 1.0):
                disp, reason = "invalid_offer", "bad_odds"
            elif cls["family"] == "unmapped":
                disp, reason = "market_unmodeled", "new_family_unmapped"
            elif _banned(name, outcome, cls["family"]):
                disp = "banned_direction"
                reason = "never_under_gg_no"
                if cls["stage"] == "record_only":
                    reason += "; record-only family %s: %s" % (
                        cls["family"], cls["reason"])
                elif cls["stage"] == "shadow":
                    reason += "; shadow family %s: %s" % (
                        cls["family"], cls["reason"])
            elif in_priced or in_eval:
                if cls["stage"] == "record_only":
                    disp, reason = ("record_only",
                                    "priced_in_record_only_family: "
                                    + cls["reason"])
                elif in_eval and not in_priced:
                    disp, reason = ("evaluated_not_selected",
                                    "priced_considered_not_chosen")
                elif cls["stage"] == "shadow":
                    disp, reason = "priced_shadow", cls["reason"]
                else:
                    disp, reason = "priced_selectable", cls["reason"]
            elif cls["stage"] == "record_only":
                disp, reason = "record_only", cls["reason"]
            else:
                disp, reason = ("market_unmodeled",
                                "no_pricing_arm_for_%s_%s"
                                % (cls["family"], cls["stage"]))
            rows.append(_row(
                event, m, cls, outcome, disp, reason, odds=odds,
                banned_direction=_banned(name, outcome,
                                         cls["family"])))
    counts = {d: 0 for d in DISPOSITIONS}
    for r in rows:
        counts[r["disposition"]] += 1
    return {"eventId": (event or {}).get("eventId"), "rows": rows,
            "counts": counts, "raw_markets": len(markets),
            "raw_outcomes": raw_outcomes, "register_ok": True}


def validate_manifest(manifest):
    """Gate check. Returns problems; empty means pass.

    A removed row breaks reconciliation, a new family without
    market_unmodeled fails, and a priced selectable row outside a
    selectable stage fails.
    """
    problems = []
    rows = manifest.get("rows") or []
    counts = {d: 0 for d in DISPOSITIONS}
    for r in rows:
        disp = r.get("disposition")
        if disp not in DISPOSITIONS:
            problems.append("row %s/%s has no valid disposition"
                            % (r.get("market"), r.get("outcome")))
            continue
        counts[disp] += 1
        if disp != "priced_selectable" and not r.get("reason"):
            problems.append("row %s/%s disposition %s has no reason"
                            % (r.get("market"), r.get("outcome"), disp))
        if r.get("family") == "unmapped" and disp not in (
                "market_unmodeled", "invalid_offer",
                "duplicate_offer"):
            problems.append(
                "unmapped market %r disposition %s, must be "
                "market_unmodeled when active and usable"
                % (r.get("market"), disp))
        if disp == "banned_direction" and not _banned(
                r.get("market"), r.get("outcome"), r.get("family")):
            problems.append(
                "row %s/%s banned_direction but outcome is not "
                "Under or GG-No" % (r.get("market"), r.get("outcome")))
        if disp == "priced_selectable" and r.get("stage") != "selectable":
            problems.append("row %s priced_selectable but stage %s"
                            % (r.get("market"), r.get("stage")))
    if len(rows) != manifest.get("raw_outcomes"):
        problems.append(
            "reconciliation broken: %d manifest rows against %d raw "
            "outcomes, a market vanished silently"
            % (len(rows), manifest.get("raw_outcomes") or 0))
    if counts != (manifest.get("counts") or {}):
        problems.append("disposition counts do not match rows")
    if not manifest.get("register_ok"):
        problems.append("register unavailable, coverage unproven")
    return problems


def board_manifest(manifests):
    """Board totals that reconcile, unmodeled named by family/market."""
    totals = {d: 0 for d in DISPOSITIONS}
    raw, unmodeled, problems = 0, {}, []
    for mf in manifests or []:
        problems.extend(validate_manifest(mf))
        raw += mf.get("raw_outcomes") or 0
        for d, c in (mf.get("counts") or {}).items():
            totals[d] = totals.get(d, 0) + c
        for r in mf.get("rows") or []:
            if r["disposition"] == "market_unmodeled":
                key = "%s|%s" % (r["family"], r["market"])
                unmodeled[key] = unmodeled.get(key, 0) + 1
    if sum(totals.values()) != raw:
        problems.append("board reconciliation broken: dispositions %d "
                        "against raw outcomes %d"
                        % (sum(totals.values()), raw))
    return {"fixtures": len(manifests or []), "raw_outcomes": raw,
            "counts": totals,
            "unmodeled_by_family_market": dict(sorted(unmodeled.items())),
            "problems": problems,
            "gate": "FAIL" if problems else "PASS"}


def manifest_summary(manifest):
    """Hash plus counts plus unmodeled rows, for the board stamp."""
    payload = json.dumps(manifest.get("rows") or [], sort_keys=True,
                         default=str)
    return {
        "eventId": manifest.get("eventId"),
        "raw_markets": manifest.get("raw_markets"),
        "raw_outcomes": manifest.get("raw_outcomes"),
        "counts": manifest.get("counts"),
        "sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "unmodeled": [r for r in manifest.get("rows") or []
                      if r["disposition"] == "market_unmodeled"],
        "problems": validate_manifest(manifest),
    }


def settlement_vector(p_win, p_push=0.0, p_half_win=0.0,
                      p_half_loss=0.0):
    """Five number settlement vector summing to 1, push aware."""
    p_loss = 1.0 - p_win - p_push - p_half_win - p_half_loss
    if p_loss < -1e-9:
        raise ValueError("settlement probabilities sum above 1")
    return {"p_win": p_win, "p_half_win": p_half_win,
            "p_push": p_push, "p_half_loss": p_half_loss,
            "p_loss": max(p_loss, 0.0)}


def _grid_sum(grid, pred):
    total = 0.0
    for h, row in enumerate(grid):
        for a, p in enumerate(row):
            if pred(h, a):
                total += p
    return total


def _goal_count_probability(grid, family, outcome, market_name,
                            h1_share):
    """Exact-count probability from the shared selector grid helpers.

    Scope comes from the market name: period and side. A half scope
    with no first-half share supplied returns None, because pricing
    a half count from the full-time grid would be a wrong price
    wearing a right label. No market name means the plain full-time
    total scope the older callers priced.
    """
    try:
        from selector_grid import (goal_count_distribution,
                                   goal_count_outcome_probability,
                                   goal_count_scope)
    except Exception:
        return None
    name = market_name or {
        "exact_goals": "Exact Goals",
        "goal_bounds": "Goal Bounds",
        "excluded_number_of_goals": "Excluded Goals",
        "odd_even": "Odd/Even",
    }.get(family, "")
    scope = goal_count_scope(name)
    if scope is None:
        return None
    if scope[0] != "ft" and h1_share is None:
        return None
    dist = goal_count_distribution(grid, name, h1_share=h1_share)
    return goal_count_outcome_probability(dist, family, outcome)


def price_grid_market(grid, family, outcome, line=None,
                      market_name=None, h1_share=None):
    """Price one outcome from one score grid by predicate.

    Returns a settlement vector, or None when this family has no grid
    predicate. None means market_unmodeled, never a guessed price.
    No odds floor or ceiling enters here. Under outcomes price the
    same way and are then recorded banned_direction by the manifest.
    """
    o = (outcome or "").strip().lower()
    if family == "1x2":
        pred = {"home": lambda h, a: h > a,
                "draw": lambda h, a: h == a,
                "away": lambda h, a: h < a}.get(o)
        return settlement_vector(_grid_sum(grid, pred)) if pred else None
    if family == "double_chance":
        pred = {"home or draw": lambda h, a: h >= a,
                "1x": lambda h, a: h >= a,
                "draw or away": lambda h, a: h <= a,
                "x2": lambda h, a: h <= a,
                "home or away": lambda h, a: h != a,
                "12": lambda h, a: h != a}.get(o)
        return settlement_vector(_grid_sum(grid, pred)) if pred else None
    if family == "draw_no_bet":
        if o == "home":
            return settlement_vector(
                _grid_sum(grid, lambda h, a: h > a),
                p_push=_grid_sum(grid, lambda h, a: h == a))
        if o == "away":
            return settlement_vector(
                _grid_sum(grid, lambda h, a: h < a),
                p_push=_grid_sum(grid, lambda h, a: h == a))
        return None
    if family == "btts":
        if o in ("yes", "gg", "gg yes"):
            return settlement_vector(
                _grid_sum(grid, lambda h, a: h > 0 and a > 0))
        if o in ("no", "ng", "gg no"):
            return settlement_vector(
                _grid_sum(grid, lambda h, a: h == 0 or a == 0))
        return None
    if family in ("totals", "asian_totals"):
        if line is None:
            return None
        over = o.startswith("over")
        if not over and not o.startswith("under"):
            return None
        frac = abs(line * 4 - round(line * 4)) < 1e-9 and \
            (round(line * 4) % 2 == 1)
        if frac:  # quarter line: half stakes on the two neighbours
            lo, hi = line - 0.25, line + 0.25
            v_lo = price_grid_market(grid, family, outcome, lo)
            v_hi = price_grid_market(grid, family, outcome, hi)
            out = {k: (v_lo[k] + v_hi[k]) / 2.0 for k in v_lo}
            # The integer neighbour push is half a stake refunded
            # beside a half win (Under) or half loss (Over), so it
            # belongs in the half fields, not in push.
            if out["p_push"]:
                key = "p_half_loss" if over else "p_half_win"
                out[key] += out["p_push"]
                out["p_push"] = 0.0
            return out
        win = _grid_sum(grid, lambda h, a: (h + a > line) == over
                        and h + a != line)
        push = _grid_sum(grid, lambda h, a: h + a == line)
        return settlement_vector(win, p_push=push)
    if family in ("exact_goals", "goal_bounds",
                  "excluded_number_of_goals", "odd_even"):
        p_win = _goal_count_probability(
            grid, family, outcome, market_name, h1_share)
        return settlement_vector(p_win) if p_win is not None else None
    if family == "winning_margin":
        try:
            k = int(o.split()[-1].rstrip("+"))
        except (ValueError, IndexError):
            return None
        at_least = o.rstrip().endswith("+")
        if "home" in o:
            return settlement_vector(_grid_sum(
                grid,
                lambda h, a: h - a >= k if at_least else h - a == k))
        if "away" in o:
            return settlement_vector(_grid_sum(
                grid,
                lambda h, a: a - h >= k if at_least else a - h == k))
        if "draw" in o:
            return settlement_vector(
                _grid_sum(grid, lambda h, a: h == a))
        return None
    if family == "which_team_to_score":
        pred = {"home": lambda h, a: h > 0,
                "away": lambda h, a: a > 0,
                "both": lambda h, a: h > 0 and a > 0,
                "none": lambda h, a: h == 0 and a == 0}.get(o)
        return settlement_vector(_grid_sum(grid, pred)) if pred else None
    if family == "clean_sheet":
        if "home" in o:
            return settlement_vector(_grid_sum(grid, lambda h, a: a == 0))
        if "away" in o:
            return settlement_vector(_grid_sum(grid, lambda h, a: h == 0))
        return None
    if family == "win_to_nil":
        if "home" in o:
            return settlement_vector(
                _grid_sum(grid, lambda h, a: h > a and a == 0))
        if "away" in o:
            return settlement_vector(
                _grid_sum(grid, lambda h, a: a > h and h == 0))
        return None
    return None
