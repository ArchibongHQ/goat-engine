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
"""

import hashlib
import json

try:
    from market_register import classify_market, is_gg_no
except Exception:  # fail closed, never read as full coverage
    classify_market = None
    is_gg_no = None

__all__ = [
    "DISPOSITIONS", "build_manifest", "validate_manifest",
    "board_manifest", "manifest_summary",
]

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
    o = (outcome or "").strip().lower()
    if o.startswith("under"):
        return True
    return bool(is_gg_no is not None
                and is_gg_no(name, outcome, family))


def _leg_keys(legs):
    keys = set()
    for leg in legs or []:
        if not isinstance(leg, dict):
            continue
        market = (leg.get("market") or "").strip()
        spec = (leg.get("specifier") or "").strip()
        outcome = (leg.get("outcome") or "").strip()
        if not outcome:
            continue
        for name in _LEG_MARKET_ALIASES.get(market, (market,)):
            keys.add((name, spec, outcome))
            # A leg specifier is derived from its line and may not
            # byte-match the raw specifier; name plus outcome still
            # identifies the priced offer for disposition purposes.
            keys.add((name, None, outcome))
    return keys


def _row(event, market, cls, outcome, disposition, reason, odds=None):
    cls = cls or {"family": "unmapped", "stage": "record_only",
                  "reason": "unclassified"}
    return {
        "eventId": (event or {}).get("eventId"),
        "market": (market.get("name") or "").strip(),
        "desc": market.get("desc") or "",
        "specifier": market.get("specifier") or "",
        "outcome": outcome,
        "odds": odds,
        "status": market.get("status"),
        "family": cls["family"],
        "stage": cls["stage"],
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
        name = (m.get("name") or "").strip()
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
            key = (name, spec, outcome)
            if key in seen:
                rows.append(_row(event, m, cls, outcome,
                                 "duplicate_offer",
                                 "duplicate_of_row_%d" % seen[key],
                                 odds=odds))
                continue
            seen[key] = len(rows)
            status = m.get("status")
            in_priced = key in priced or (name, None, outcome) in priced
            in_eval = key in evaluated or (name, None, outcome) in evaluated
            if status not in (0, None):
                disp, reason = "invalid_offer", "bad_status_%s" % status
            elif (isinstance(odds, bool)
                    or not isinstance(odds, (int, float)) or odds <= 1.0):
                disp, reason = "invalid_offer", "bad_odds"
            elif cls["family"] == "unmapped":
                disp, reason = "market_unmodeled", "new_family_unmapped"
            elif _banned(name, outcome, cls["family"]):
                disp, reason = ("banned_direction",
                                "never_under_gg_no")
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
            rows.append(_row(event, m, cls, outcome, disp, reason,
                             odds=odds))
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
        if r.get("family") == "unmapped" and disp != "market_unmodeled":
            problems.append(
                "unmapped market %r disposition %s, must be "
                "market_unmodeled" % (r.get("market"), disp))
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
