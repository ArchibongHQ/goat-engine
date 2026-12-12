"""Corners pressure-index SHADOW logging (record-only, 11 Dec 2026).

Why: the corners NB proof failed twice (Batch C picks ROI -15.5%;
mu refit PR #170 held-out ROI -4.4%, Brier 0.2080 vs implied 0.2070,
fair CLV -7.2%), so GOAT_BATCHC_CORNERS_NB stays OFF. The one in-house
candidate that moved the needle is a pressure index from enrichment
data corners mu never reads -- shots blocked, goal attempts, throw-ins
(last-5 per team, 89% fixture coverage 11 Dec). Held-out 9-10 Dec at
beta=0.5 it improved Brier 0.2082 -> 0.2072 and picks ROI -7.2% ->
-3.8%: direction real, magnitude insufficient against the ~7% corners
margin, and 2 held days is not a proof. January retest needs >=7 held
days, which only exist if the shadow numbers are recorded daily from
now (hunt: scratch/corners-info-gap-2026-12-11/HUNT.md; research:
pressure/blocked shots as corners precursor,
https://11stat.com/en/corner-statistics-analysis ; game-state
clustering, https://arxiv.org/pdf/2508.04008.pdf).

RECORD-ONLY CONTRACT: this module never selects, books, ships or
prices a candidate. Rows carry no in_set/confidence/selectable fields,
nothing in the analysis drivers imports it, and the only output is
corners_pressure_shadow.jsonl in the run folder. Ship bar for January
(unchanged): Brier <= implied AND picks ROI >= 0 AND fair CLV >= 0 on
>=7 held days; until then the NB gate stays OFF and corners selections
must not rely on it alone.

Each row logs everything a January refit needs without re-deriving:
base mu (refit model, bookie-blended exactly as price_corners),
pressure-adjusted mu at BETA, both raw Over probabilities, de-vigged
implied, odds, and the raw pressure inputs per side -- so any beta can
be re-scored from the log alone.
"""

import argparse
import json
import math
import os
import re
import sys

import corners_pricing as cp
import fixture_stream

__all__ = [
    "BETA", "PRESSURE_BASELINE", "LOG_NAME",
    "pressure_index", "shadow_rows", "write_shadow_log", "main",
]

BETA = 0.5            # best held-out beta 9-10 Dec (hunt pressure test)
# Mean pressure index over train days 1-4, 7, 8 Dec enrichment
# (712 team-sides, recomputed 11 Dec 2026). Fixed, not per-board, so
# shadow days stay comparable for the January held-out retest.
PRESSURE_BASELINE = 6.2832
LOG_NAME = "corners_pressure_shadow.jsonl"

_TOTAL_MARKET = "Corners - Over/Under"
_TEAM_MARKETS = (("home", "Home Team Total Corners"),
                 ("away", "Away Team Total Corners"))
_OVER_RE = re.compile(r"^Over\s+(\d+(?:\.\d+)?)$")


def _mean(rows, key):
    vals = [x[key] for x in rows if isinstance(x.get(key), (int, float))]
    return sum(vals) / len(vals) if vals else None


def pressure_index(ngr, side):
    """blocked + 0.25*attempts + 0.10*throw-ins (last-5 means), or
    None when blocked-shots data is absent -- never invented."""
    pm = ((ngr or {}).get(side) or {}).get("per_match") or []
    blocked = _mean(pm, "shots_blocked_for")
    if blocked is None:
        return None
    return (blocked
            + 0.25 * (_mean(pm, "goal_attempts_for") or 0.0)
            + 0.10 * (_mean(pm, "throw_ins_for") or 0.0))


def _blend(mu, book):
    bmu = cp.bookie_implied_mu(book)
    if bmu:
        return (1.0 - cp.BOOKIE_MU_BLEND) * mu + cp.BOOKIE_MU_BLEND * bmu
    return mu


def shadow_rows(event_id, markets, ngr, beta=BETA,
                baseline=PRESSURE_BASELINE):
    """Record-only rows per offered corners Over line. Empty when the
    fixture is quarantined (thin sample), pressure data is missing on
    either side, or no corners line is offered."""
    exp = cp.team_expectations(ngr)
    if exp is None or not markets:
        return []
    press = {side: pressure_index(ngr, side) for side in ("home", "away")}
    if press["home"] is None or press["away"] is None:
        return []
    scaled = {side: exp[side] * math.exp(
        beta * (press[side] - baseline) / baseline)
        for side in ("home", "away")}
    scaled["total"] = scaled["home"] + scaled["away"]
    plan = [(mname, side) for side, mname in _TEAM_MARKETS]
    plan.append((_TOTAL_MARKET, "total"))
    rows = []
    for mname, key in plan:
        book = markets.get(mname) or {}
        base_mu = _blend(exp[key], book)
        press_mu = _blend(scaled[key], book)
        for outcome in sorted(book):
            m = _OVER_RE.match(outcome)
            if not m:
                continue
            line = float(m.group(1))
            odds = book.get(outcome)
            under_odds = book.get("Under %s" % m.group(1))
            if not (isinstance(odds, (int, float)) and odds > 1.0
                    and isinstance(under_odds, (int, float))
                    and under_odds > 1.0):
                continue  # dead leg fails closed, as price_corners
            bw, bp = cp.nb_over_prob(base_mu, line)
            pw, pp = cp.nb_over_prob(press_mu, line)
            rows.append(dict(
                record_only=True,
                eventId=event_id, market=mname, line=line,
                odds=odds, imp=round(cp._devig_pair(odds, under_odds), 6),
                base_mu=round(base_mu, 4),
                pressure_mu=round(press_mu, 4),
                base_raw=round(bw + 0.5 * bp, 6),
                pressure_raw=round(pw + 0.5 * pp, 6),
                pressure_home=round(press["home"], 4),
                pressure_away=round(press["away"], 4),
                beta=beta, baseline=baseline, n=exp["n"]))
    return rows


def write_shadow_log(run_dir, rows, date=None, offered=None,
                     total=None):
    """Write (overwrite) the run folder shadow log with a meta header.
    Returns the path. Overwrite, not append: a re-run of the same day
    replaces its own shadow, never double-counts a held day."""
    path = os.path.join(run_dir, LOG_NAME)
    meta = dict(record_only=True, kind="corners_pressure_shadow",
                date=date, beta=BETA, baseline=PRESSURE_BASELINE,
                rows=len(rows),
                fixtures=len({r["eventId"] for r in rows}),
                corners_offered_fixtures=offered,
                total_fixtures=total,
                failure=("corners_shadow_zero_rows: corners offered "
                         "on %d fixtures but shadow wrote 0 rows"
                         % offered) if offered and not rows else None,
                note="record-only; never select/book/ship; January "
                     "retest bar Brier<=implied, ROI>=0, fair CLV>=0 "
                     "on >=7 held days")
    with open(path, "w") as fh:
        fh.write(json.dumps(meta) + "\n")
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return path


def _corners_markets(event):
    """{market name: {outcome: odds}} for corners markets only, from
    an events.json event (odds.markets list shape)."""
    out = {}
    for market in ((event.get("odds") or {}).get("markets")) or []:
        name = market.get("name") or ""
        if "Corner" not in name:
            continue
        book = out.setdefault(name, {})
        outcomes = market.get("outcomes") or {}
        if isinstance(outcomes, dict):
            # events.json shape: one market entry per line,
            # outcomes = {desc: odds}
            for desc, odds in outcomes.items():
                if isinstance(odds, (int, float)):
                    book[desc] = odds
        else:
            for outcome in outcomes:
                if not isinstance(outcome, dict):
                    continue
                desc = outcome.get("desc") or outcome.get("name")
                odds = outcome.get("odds")
                if desc and isinstance(odds, (int, float)):
                    book[desc] = odds
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Record-only corners pressure shadow log. "
                    "Never selects, books or ships.")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None)
    args = ap.parse_args(argv)
    # F-337: stream both inputs (12 Dec whole-load OOM / 0 rows on a
    # 123-offered day banked no shadow day and said nothing).
    rates = fixture_stream.load_non_goal_rates(
        os.path.join(args.run_dir, "enrichment_v2.json"))
    rows, offered, total = [], 0, 0
    for event in fixture_stream.iter_json_array(
            os.path.join(args.run_dir, "events.json")):
        if not isinstance(event, dict):
            continue
        total += 1
        markets = _corners_markets(event)
        if markets:
            offered += 1
        eid = event.get("eventId")
        rows.extend(shadow_rows(eid, markets, rates.get(eid)))
    path = write_shadow_log(args.run_dir, rows, date=args.date,
                            offered=offered, total=total)
    print("corners pressure shadow: %d rows, %d fixtures, corners "
          "offered %d/%d -> %s"
          % (len(rows), len({r["eventId"] for r in rows}), offered,
             total, path))
    if offered > 0 and not rows:
        print("FAILURE corners_shadow_zero_rows: corners offered on "
              "%d fixtures but shadow wrote 0 rows" % offered,
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
