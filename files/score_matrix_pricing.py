"""DF-1 score-matrix pricing, record-only (19 Dec 2026).

Twelve full-match market names were logged only on the 19 Dec shipped
board: 4,089 market instances, 5.14 points of the 79,498 offered.
Every one is a plain function of the final score, so the existing
home/away Poisson lambdas price it with no new data.

Plain words: the lambdas say how many goals each team is expected to
score. From those two numbers the chance of every scoreline follows,
and each market below is just a named set of scorelines. Odd/Even is
the scorelines whose total is odd or even. Correct Score is one
scoreline. Winning Margin groups scorelines by goal difference.

Record-only first, per the DF spec: candidates built here carry
record_only=True, in_set=False and eligible=False, so nothing here can
become a pick, a slip leg or a booking. They exist so the scored-share
census counts a market the engine genuinely priced, and so the prices
accumulate proof before any family is made selectable. The GG/NG 2+
"No" direction is priced for the partition check but never built as a
candidate, keeping the GG-No ban intact in the candidate files.

No odds-derived prices: the model probability comes from the lambdas
alone. Book odds are recorded beside it, never used to make it. An
outcome this module cannot parse is left unpriced and named in the
enrich summary, never guessed. Missing or invalid lambdas price
nothing for that fixture.

Wiring: enrich_candidate_files() appends the record-only candidates to
the persisted batch candidate files (the files the census reads),
using the lambdas already stored in each fixture snapshot. It runs
from build_report after verdicts exist, so selection is already done
and cannot be changed by these rows. It is idempotent.

Stdlib only.
"""

import glob
import gzip
import json
import math
import os
import re

# The DF-1 batch: market name -> register family. Families match
# market_register.py stages (shadow or record_only), except GG/NG 2+,
# which the register files under selectable btts by substring; the
# candidate family here is its own shadow name so no selectable family
# ever carries these rows.
MARKET_FAMILIES = {
    "Odd/Even": "odd_even",
    "Correct Score": "correct_score",
    "Correct score [x:y]": "correct_score",
    "Exact Goals": "exact_goals",
    "Goal Range": "exact_goals",
    "Home Team Exact Goals": "exact_goals",
    "Away Team Exact Goals": "exact_goals",
    "Which Team To Score": "which_team_to_score",
    "GG/NG 2+": "gg_ng_2plus",
    "Multigoals": "exact_goals",
    "Multiscores": "correct_score",
    "Winning Margin": "winning_margin",
}

# Outcomes priced for partition honesty but never built as candidates.
_NEVER_CANDIDATE = {("GG/NG 2+", "No")}

_SCORE = re.compile(r"^(\d{1,2}):(\d{1,2})$")
_RANGE = re.compile(r"^(\d{1,2})-(\d{1,2})$")
_PLUS = re.compile(r"^(\d{1,2})\+$")
_EXACT = re.compile(r"^(\d{1,2})$")
_MARGIN = re.compile(r"^(Home|Away) by (\d{1,2})(\+)?$")


def _valid_lambdas(lh, la):
    for v in (lh, la):
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return False
        if not math.isfinite(v) or v <= 0 or v > 6:
            return False
    return lh + la <= 10


def _pois(lam, k):
    if k < 0 or k > 60:
        return 0.0
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _pois_range(lam, lo, hi):
    """P(lo <= X <= hi); hi None means lo or more."""
    if hi is None:
        return max(0.0, 1.0 - sum(_pois(lam, k) for k in range(lo)))
    return sum(_pois(lam, k) for k in range(lo, hi + 1))


def _grid(lh, la):
    """Scoreline probabilities {(home, away): p} with a negligible tail."""
    top_h = max(20, int(lh + 12 * math.sqrt(lh)) + 2)
    top_a = max(20, int(la + 12 * math.sqrt(la)) + 2)
    ph = [_pois(lh, h) for h in range(top_h + 1)]
    pa = [_pois(la, a) for a in range(top_a + 1)]
    return {(h, a): ph[h] * pa[a]
            for h in range(top_h + 1) for a in range(top_a + 1)}


def _total_band(outcome, lam_total):
    """Probability for a total-goals outcome name, or None."""
    if outcome == "No goal":
        return _pois(lam_total, 0)
    m = _RANGE.match(outcome)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return _pois_range(lam_total, lo, hi) if lo <= hi else None
    m = _PLUS.match(outcome)
    if m:
        return _pois_range(lam_total, int(m.group(1)), None)
    m = _EXACT.match(outcome)
    if m:
        return _pois(lam_total, int(m.group(1)))
    return None


def price_market(name, outcomes, lh, la):
    """Model probabilities for one offered market entry.

    outcomes is the offered {outcome name: odds} dict. Returns
    {outcome name: probability} for every outcome this module can
    price honestly. Unknown names are omitted, never invented.
    Invalid lambdas return {}.
    """
    if name not in MARKET_FAMILIES or not _valid_lambdas(lh, la):
        return {}
    if not isinstance(outcomes, dict) or not outcomes or len(outcomes) > 200:
        return {}
    lam_total = lh + la
    priced = {}

    if name == "Odd/Even":
        for outcome in outcomes:
            if outcome in ("Odd", "Even"):
                want = 1 if outcome == "Odd" else 0
                priced[outcome] = sum(
                    _pois(lam_total, k) for k in range(60)
                    if k % 2 == want)
        return priced

    if name in ("Exact Goals", "Goal Range", "Multigoals"):
        for outcome in outcomes:
            p = _total_band(outcome, lam_total)
            if p is not None:
                priced[outcome] = p
        return priced

    if name in ("Home Team Exact Goals", "Away Team Exact Goals"):
        lam = lh if name.startswith("Home") else la
        for outcome in outcomes:
            p = _total_band(outcome, lam)
            if p is not None:
                priced[outcome] = p
        return priced

    if name == "Which Team To Score":
        p_h0, p_a0 = _pois(lh, 0), _pois(la, 0)
        known = {
            "None": p_h0 * p_a0,
            "Only Home": (1 - p_h0) * p_a0,
            "Only Away": p_h0 * (1 - p_a0),
            "Both teams": (1 - p_h0) * (1 - p_a0),
        }
        return {o: known[o] for o in outcomes if o in known}

    if name == "GG/NG 2+":
        yes = _pois_range(lh, 2, None) * _pois_range(la, 2, None)
        known = {"Yes": yes, "No": 1.0 - yes}
        return {o: known[o] for o in outcomes if o in known}

    if name in ("Correct Score", "Correct score [x:y]"):
        listed = 0.0
        for outcome in outcomes:
            m = _SCORE.match(outcome)
            if m:
                p = _pois(lh, int(m.group(1))) * _pois(la, int(m.group(2)))
                priced[outcome] = p
                listed += p
        if "Other" in outcomes:
            priced["Other"] = max(0.0, 1.0 - listed)
        return priced

    if name == "Winning Margin":
        grid = _grid(lh, la)
        for outcome in outcomes:
            if outcome == "Draw":
                priced[outcome] = sum(p for (h, a), p in grid.items()
                                      if h == a)
                continue
            m = _MARGIN.match(outcome)
            if not m:
                continue
            side, n, plus = m.group(1), int(m.group(2)), bool(m.group(3))
            def _margin(h, a, side=side):
                return (h - a) if side == "Home" else (a - h)
            if plus:
                priced[outcome] = sum(p for (h, a), p in grid.items()
                                      if _margin(h, a) >= n)
            else:
                priced[outcome] = sum(p for (h, a), p in grid.items()
                                      if _margin(h, a) == n)
        return priced

    if name == "Multiscores":
        grid = _grid(lh, la)
        listed_home, listed_away = set(), set()
        for outcome in outcomes:
            scores = []
            ok = len(outcome) <= 200
            parts = re.split(r",| or ", outcome) if ok else []
            if len(parts) > 20:
                ok = False
            for part in parts:
                m = _SCORE.match(part.strip())
                if not m:
                    ok = False
                    break
                scores.append((int(m.group(1)), int(m.group(2))))
            if ok and scores:
                scores = list(dict.fromkeys(scores))
                priced[outcome] = sum(_pois(lh, h) * _pois(la, a)
                                      for h, a in scores)
                for h, a in scores:
                    if h > a:
                        listed_home.add((h, a))
                    elif a > h:
                        listed_away.add((h, a))
        for outcome in outcomes:
            if outcome == "Draw":
                priced[outcome] = sum(p for (h, a), p in grid.items()
                                      if h == a)
            elif outcome == "Other Homewin":
                priced[outcome] = sum(
                    p for (h, a), p in grid.items()
                    if h > a and (h, a) not in listed_home)
            elif outcome == "Other Awaywin":
                priced[outcome] = sum(
                    p for (h, a), p in grid.items()
                    if a > h and (h, a) not in listed_away)
        return priced

    return priced


def build_record_only_candidates(eid, markets, lh, la):
    """Record-only candidate rows for one fixture's offered markets.

    markets is the payload markets list. Only DF-1 names price. A
    candidate needs a live book price (odds above 1.0) to record
    against; dead odds are skipped. Duplicate (market, outcome) pairs
    across specifier variants keep the first.
    """
    if not _valid_lambdas(lh, la):
        return []
    cands = []
    seen = set()
    for m in (markets or [])[:500] if isinstance(markets, list) else []:
        if not isinstance(m, dict):
            continue
        name = m.get("name") or ""
        if name not in MARKET_FAMILIES:
            continue
        outcomes = m.get("outcomes") or {}
        priced = price_market(name, outcomes, lh, la)
        for outcome, raw in priced.items():
            if (name, outcome) in _NEVER_CANDIDATE:
                continue
            if (name, outcome) in seen:
                continue
            odds = outcomes.get(outcome)
            if not isinstance(odds, (int, float)) or isinstance(odds, bool) or not math.isfinite(odds) or odds <= 1.0:
                continue
            if not (0.0 < raw < 1.0):
                continue
            seen.add((name, outcome))
            imp = 1.0 / odds
            cands.append(dict(
                label="%s %s" % (name, outcome),
                family=MARKET_FAMILIES[name],
                market=name,
                market_name=name,
                specifier=str(m.get("specifier") or "")[:100],
                outcome=outcome,
                raw=raw,
                not_lose=raw,
                odds=odds,
                imp=imp,
                imp_basis="raw_inverse_odds_record_only",
                edge=(raw - imp) * 100.0,
                ev=False,
                conf_extra=0,
                in_set=False,
                eligible=False,
                record_only=True,
                pricing_basis="df1_score_matrix",
                eid=str(eid)[:100],
            ))
    return cands


def _lambdas_from_record(rec):
    """(lh, la) from a batch candidate snapshot, or (None, None).

    Batches 1 to 5 store model {lh, la}. Batch 6 stores lam as the
    [lh, la] pair. Anything else is missing, never guessed.
    """
    if not isinstance(rec, dict):
        return None, None
    model = rec.get("model")
    if isinstance(model, dict) and _valid_lambdas(model.get("lh"),
                                                  model.get("la")):
        return model["lh"], model["la"]
    lam = rec.get("lam")
    if isinstance(lam, (list, tuple)) and len(lam) == 2 and \
            _valid_lambdas(lam[0], lam[1]):
        return lam[0], lam[1]
    return None, None


def _load_json_or_gz(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rb") as f:
        raw = f.read(50_000_001)
    if len(raw) > 50_000_000:
        raise ValueError("candidate file decompressed size over cap")
    return json.loads(raw.decode("utf-8"))


def _write_json_or_gz(path, data):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    if path.endswith(".gz"):
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
    else:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
    os.replace(tmp, path)


def enrich_candidate_files(run_dir, events):
    """Append DF-1 record-only candidates to the batch candidate files.

    events is the acquired payload list. Returns a summary dict with
    added row count, priced market instances per name, fixtures with
    no usable lambdas, and offered DF-1 outcomes left unpriced by name.
    Idempotent: rows already present are not added twice. Files with
    no new rows are not rewritten.
    """
    summary = {"added": 0, "skipped_files": [], "priced_markets": {}, "unpriced_outcomes": {},
               "fixtures_without_lambdas": 0, "candidate_files": 0}
    markets_by_id = {}
    for ev in (events or [])[:2000] if isinstance(events, list) else []:
        if isinstance(ev, dict) and isinstance(ev.get("eventId"), (str, int)):
            odds = ev.get("odds") if isinstance(ev.get("odds"), dict) else {}
            markets_by_id[ev["eventId"]] = odds.get("markets") or []
    paths = sorted(glob.glob(os.path.join(
        run_dir, "analysis_results", "batch_*_candidates.json*")))
    paths = paths[:100]
    summary["candidate_files"] = len(paths)
    for path in paths:
        try:
            if os.path.getsize(path) > 50_000_000:
                continue
        except OSError:
            continue
        try:
            data = _load_json_or_gz(path)
        except (OSError, ValueError) as exc:
            summary["skipped_files"].append(
                {"file": os.path.basename(path), "reason": str(exc)[:200]})
            continue
        if not isinstance(data, dict):
            continue
        changed = False
        for eid, rec in list(data.items())[:2000]:
            if not isinstance(rec, dict):
                continue
            markets = markets_by_id.get(eid)
            if markets is None:
                continue
            lh, la = _lambdas_from_record(rec)
            offered = [m for m in markets[:500] if isinstance(m, dict)
                       and (m.get("name") or "") in MARKET_FAMILIES]
            if lh is None:
                if offered:
                    summary["fixtures_without_lambdas"] += 1
                continue
            existing = {(c.get("market"), c.get("outcome"))
                        for c in (rec.get("cands") or [])[:5000] if isinstance(rec.get("cands"), list)
                        if isinstance(c, dict)}
            new = [c for c in build_record_only_candidates(
                       eid, markets, lh, la)
                   if (c["market"], c["outcome"]) not in existing]
            if new:
                rec.setdefault("cands", []).extend(new)
                changed = True
                summary["added"] += len(new)
                for name in {c["market"] for c in new}:
                    summary["priced_markets"][name] = \
                        summary["priced_markets"].get(name, 0) + 1
            # Name what stayed unpriced, per offered entry outcome.
            priced_keys = existing | {(c["market"], c["outcome"])
                                      for c in new}
            for m in offered:
                name = m.get("name") or ""
                for outcome in list((m.get("outcomes") or {}).keys())[:200] if isinstance(m.get("outcomes"), dict) else []:
                    if (name, outcome) in _NEVER_CANDIDATE:
                        continue
                    if (name, outcome) not in priced_keys:
                        key = ("%s | %s" % (name, outcome))[:200]
                        summary["unpriced_outcomes"][key] = \
                            summary["unpriced_outcomes"].get(key, 0) + 1
        if changed:
            _write_json_or_gz(path, data)
    return summary
