"""Shadow books: No-Under counterfactual + global-argmax (P0-4).

Approved 14 Dec 2026 (amended P0, FINAL-PLAN.md P0-4 + section 8 R12).
LIVE since 14 Dec 2026 (owner override, p0_live.py): the
global-argmax book is the live selection path and Under-direction
is allowed live. The pre-registration below is the historical record;
paired rows keep being written for settlement comparison. Per fixture it records two
shadow picks paired against the live pick:

  no_under       best Under-direction candidate the No-Under pivot
                 displaced (direction under/no, priced for the record
                 by story_selector with eligible=False);
  global_argmax  unrestricted argmax over every candidate, ignoring
                 story assignment, eligibility and direction.

Both settle at closing odds alongside the live pick. Comparison is
paired per fixture: hit, ROI at closing, CLV, Brier and log-loss of the
model probability vs the live pick's and vs the devigged market.

Pre-registered promotion bar (R12, hashed below, dated 2026-12-14):
>=7 scored days AND >=3,000 paired settled rows AND no family above
35% of paired rows; primary = paired Brier and log-loss difference
(shadow minus devigged market, and shadow minus live) with the
day-clustered bootstrap CI upper bound < 0; CLV is secondary (reported
with coverage, never sufficient alone); ROI is reported with its CI
and is NEVER the gate. Clearing the bar changes nothing by itself:
any doctrine relaxation still needs explicit owner approval.

Flag / kill switch: GOAT_SHADOW_BOOKS defaults ON (record-only, zero
live risk); set it to 0/off/false/no to kill all recording. The CLI
then writes nothing and exits 0, so a killed shadow can never block
board delivery.
"""

import argparse
import copy
import hashlib
import json
import math
import os
import random
import re
import sys

__all__ = [
    "FLAG_ENV", "BOOKS", "PREREGISTRATION", "PREREGISTRATION_SHA256",
    "enabled", "is_under_direction", "rank_key", "normalise_candidate",
    "build_shadow_rows", "settle_rows", "evaluate", "doctrine_ready",
    "write_jsonl", "read_jsonl", "main",
]

FLAG_ENV = "GOAT_SHADOW_BOOKS"
BOOKS = ("no_under", "global_argmax")
LOG_NAME = "shadow_books.jsonl"

PREREGISTRATION = {
    "id": "P0-4-shadow-books",
    "registered": "2026-12-15",
    "books": list(BOOKS),
    "live_doctrine_unchanged": ["story_first", "no_under"],
    "min_scored_days": 7,
    "min_paired_rows": 3000,
    "max_family_share": 0.35,
    "primary": ("paired Brier and log-loss difference vs devigged market "
                "and vs live pick, day-clustered bootstrap 95% CI "
                "upper bound < 0"),
    "secondary": "CLV (coverage reported; never sufficient alone)",
    "roi": "reported with CI; never the gate",
    "doctrine_change": "explicit owner approval required even if bar clears",
}
# sha256 of json.dumps(PREREGISTRATION, sort_keys=True).encode()
PREREGISTRATION_SHA256 = (
    "3df4653d6f40ac16cb2c94f639d01ad27b661d49f8ded9f3f8e4c077a159f068")


def _preregistration_hash():
    blob = json.dumps(PREREGISTRATION, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


def enabled(env=None):
    """Record-only flag, default ON; 0/off/false/no is the kill switch."""
    val = (os.environ if env is None else env).get(FLAG_ENV)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


_UNDER_OUTCOME = re.compile(r"(?i)(^|\b)under\s*\d|both halves under")


def is_under_direction(cand):
    """True for Under-direction candidates in either candidate
    shape. One fence, one home:
    market_register.is_under_direction. The local copy banned
    any market name matching "both halves under", including
    the allowed Both Halves Under 1.5 - No (Peter,
    24 Dec 2026), and any direction stamp of "no" whatever
    the market. A direction stamp of "under" still bans when
    the market and outcome pair alone would not, because the
    selector stamps it only on record-only Under legs."""
    if not isinstance(cand, dict):
        return False
    from market_register import is_under_direction as _shared
    market = cand.get("market") or cand.get("market_name")
    if _shared(market, cand.get("outcome"),
               cand.get("family") or cand.get("market_family")):
        return True
    direction = str(cand.get("direction") or "").strip().lower()
    return direction == "under"

def _num(cand, *keys):
    for key in keys:
        val = cand.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    return None


def _prob(cand):
    """Model win probability as a 0-1 fraction, or None. Accepts story
    legs (p_win/p_stats fractions) and engine candidates (raw_prob /
    confidence on the 0-100 scale). Push probability is carried
    separately; Brier/log-loss exclude pushes at settlement."""
    p = _num(cand, "p_win", "p_stats", "p_model", "model_p")
    if p is not None:
        return min(max(p, 0.0), 1.0)
    p = _num(cand, "raw_prob", "confidence", "final_p")
    if p is not None:
        return min(max(p / 100.0, 0.0), 1.0)
    return None


def _market_p(cand):
    p = _num(cand, "p_fair", "market_p", "devigged_p")
    if p is not None:
        return min(max(p, 0.0), 1.0)
    p = _num(cand, "implied_prob")
    if p is not None:
        return min(max(p / 100.0, 0.0), 1.0)
    return None


def rank_key(cand):
    """Ranking score for argmax: combined_score, else nested score
    total, else value/calibrated edge, else model-minus-market edge in
    points. None when the candidate carries no rankable signal."""
    score = _num(cand, "combined_score")
    if score is not None:
        return score
    nested = cand.get("score")
    if isinstance(nested, dict) and isinstance(
            nested.get("total"), (int, float)):
        return float(nested["total"])
    edge = _num(cand, "value_edge", "calibrated_edge", "edge")
    if edge is not None:
        return edge
    p, mp = _prob(cand), _market_p(cand)
    if p is not None and mp is not None:
        return (p - mp) * 100.0
    return None


def normalise_candidate(cand):
    """One candidate in the shadow-row shape, or None if unusable.
    Odds may be None (evaluated-not-selected Under legs are priced for
    the record without odds in some paths): the row is still recorded,
    flagged settleable=False, and never counted as paired."""
    if not isinstance(cand, dict):
        return None
    market = cand.get("market") or cand.get("market_name") \
        or cand.get("bookAs")
    outcome = cand.get("outcome")
    if outcome is None and cand.get("line") is not None:
        direction = str(cand.get("direction") or "").strip().title()
        outcome = ("%s %g" % (direction, cand["line"])).strip()
    if not market or not outcome:
        return None
    odds = _num(cand, "odds", "price")
    return {
        "market": str(market),
        "outcome": str(outcome),
        "specifier": cand.get("specifier") or "",
        "family": cand.get("family") or cand.get("story") or "unknown",
        "direction": ("under" if is_under_direction(cand) else "over"),
        "odds": odds if (odds is not None and odds > 1.0) else None,
        "model_p": _prob(cand),
        "market_p": _market_p(cand),
        "p_push": _num(cand, "p_push") or 0.0,
        "rank": rank_key(cand),
        "eligible": cand.get("eligible"),
    }


def _identity(pick):
    return (pick["market"], pick["outcome"], pick.get("specifier") or "")


def _best(candidates):
    """Argmax by rank with a deterministic tie-break; unrankable
    candidates (rank None) can never win a shadow book."""
    ranked = [c for c in candidates if c is not None and c["rank"] is not None]
    if not ranked:
        return None
    return sorted(ranked, key=lambda c: (
        -c["rank"], c["market"], c["outcome"], c["specifier"]))[0]


def build_shadow_rows(fixture_id, date, candidates, live_pick, env=None):
    """Two record-only rows for one fixture, paired with the live pick.

    Pure: inputs (candidates, live_pick, and any board the caller holds)
    are deep-copied into the rows, never mutated. Returns [] when the
    kill switch is set. A book with no candidate still emits a row with
    status no_candidate so coverage gaps are visible, not silent."""
    if not enabled(env):
        return []
    norm = [normalise_candidate(c) for c in (candidates or [])]
    norm = [c for c in norm if c is not None]
    live = normalise_candidate(copy.deepcopy(live_pick)) \
        if live_pick else None
    picks = {
        "no_under": _best([c for c in norm if c["direction"] == "under"]),
        "global_argmax": _best(norm),
    }
    rows = []
    for book in BOOKS:
        pick = picks[book]
        rows.append({
            "book": book,
            "fixture_id": str(fixture_id),
            "date": str(date),
            "status": "recorded" if pick else "no_candidate",
            "shadow": copy.deepcopy(pick),
            "live": copy.deepcopy(live),
            "same_as_live": bool(pick and live
                                 and _identity(pick) == _identity(live)),
            "settleable": bool(pick and pick["odds"] is not None),
            "preregistration_sha256": PREREGISTRATION_SHA256,
        })
    return rows


def _settlement_for(pick, fixture_id, results):
    if not pick:
        return None
    for key in ((fixture_id, pick["market"], pick["outcome"],
                 pick.get("specifier") or ""),
                (fixture_id, pick["market"], pick["outcome"]),
                "%s|%s|%s" % (fixture_id, pick["market"], pick["outcome"])):
        if key in results:
            return results[key]
    return None


def _settle_pick(pick, settlement):
    """Settlement dict for one pick: result win/lose/push/void, profit
    at closing odds (unit stake), CLV of taken vs closing odds."""
    if not pick or not settlement:
        return None
    result = str(settlement.get("result") or "").strip().lower()
    if result not in ("win", "lose", "push", "void"):
        return None
    closing = settlement.get("closing_odds")
    closing = float(closing) if isinstance(closing, (int, float)) \
        and closing > 1.0 else None
    taken = pick.get("odds")
    profit = None
    if result == "win" and closing:
        profit = closing - 1.0
    elif result == "lose":
        profit = -1.0
    elif result in ("push", "void"):
        profit = 0.0
    market_p_close = settlement.get("market_p_close")
    if not (isinstance(market_p_close, (int, float))
            and 0.0 < market_p_close < 1.0):
        # Raw implied from closing odds, labelled as such: devigged is
        # preferred and the caller should supply market_p_close.
        market_p_close = (1.0 / closing) if closing else None
    return {
        "result": result,
        "closing_odds": closing,
        "profit_closing": profit,
        "clv": (taken / closing - 1.0) if (taken and closing) else None,
        "market_p_close": market_p_close,
        "market_p_close_devigged": bool(
            settlement.get("market_p_close") is not None),
    }


def settle_rows(rows, results):
    """Settle shadow and live picks side by side. `results` maps
    (fixture_id, market, outcome[, specifier]) or "fid|market|outcome"
    to {result, closing_odds, market_p_close?}. Returns new rows;
    inputs are not mutated. Unsettled rows keep status recorded."""
    out = []
    for row in rows or []:
        new = copy.deepcopy(row)
        fid = new.get("fixture_id")
        shadow_s = _settle_pick(
            new.get("shadow"),
            _settlement_for(new.get("shadow"), fid, results or {}))
        live_s = _settle_pick(
            new.get("live"),
            _settlement_for(new.get("live"), fid, results or {}))
        if shadow_s:
            new["shadow_settlement"] = shadow_s
        if live_s:
            new["live_settlement"] = live_s
        if shadow_s and live_s:
            new["status"] = "settled_paired"
        elif shadow_s or live_s:
            new["status"] = "settled_unpaired"
        out.append(new)
    return out


def _brier(p, y):
    return (p - y) ** 2


def _logloss(p, y):
    p = min(max(p, 1e-9), 1.0 - 1e-9)
    return -(y * math.log(p) + (1.0 - y) * math.log(1.0 - p))


def _clustered_ci(day_values, seed=20261214, reps=1000):
    """Day-clustered bootstrap 95% CI for the mean of paired diffs.
    day_values: {date: [diff, ...]}. Deterministic for a given input."""
    days = sorted(day_values)
    flat = [v for d in days for v in day_values[d]]
    if not flat or len(days) < 2:
        return (None, None)
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        sample = []
        for _ in days:
            sample.extend(day_values[rng.choice(days)])
        means.append(sum(sample) / len(sample))
    means.sort()
    return (means[int(0.025 * reps)], means[min(reps - 1, int(0.975 * reps))])


def _paired_diffs(rows, book):
    """Per-day paired diffs and tallies for one book. A row pairs only
    when shadow and live both settled; Brier/log-loss use decisive
    results only (push/void excluded, counted separately)."""
    diffs = {"brier_vs_market": {}, "logloss_vs_market": {},
              "brier_vs_live": {}, "logloss_vs_live": {}, "roi": {}}
    tally = {"paired": 0, "decisive": 0, "push_void": 0,
             "shadow_hits": 0, "live_hits": 0, "clv": [], "clv_live": [],
             "families": {}, "days": set(), "roi_shadow": [],
             "roi_live": []}
    for row in rows or []:
        if row.get("book") != book or row.get("status") != "settled_paired":
            continue
        ss, ls = row["shadow_settlement"], row["live_settlement"]
        tally["paired"] += 1
        tally["days"].add(row["date"])
        fam = (row.get("shadow") or {}).get("family") or "unknown"
        tally["families"][fam] = tally["families"].get(fam, 0) + 1
        if ss["profit_closing"] is not None:
            tally["roi_shadow"].append(ss["profit_closing"])
        if ls["profit_closing"] is not None:
            tally["roi_live"].append(ls["profit_closing"])
        if ss["clv"] is not None:
            tally["clv"].append(ss["clv"])
        if ls["clv"] is not None:
            tally["clv_live"].append(ls["clv"])
        if ss["result"] in ("push", "void") or ls["result"] in ("push", "void"):
            tally["push_void"] += 1
            continue
        y_s = 1.0 if ss["result"] == "win" else 0.0
        y_l = 1.0 if ls["result"] == "win" else 0.0
        tally["decisive"] += 1
        tally["shadow_hits"] += int(y_s)
        tally["live_hits"] += int(y_l)
        p_s = (row.get("shadow") or {}).get("model_p")
        p_l = (row.get("live") or {}).get("model_p")
        p_m = ss.get("market_p_close")
        day = row["date"]
        if p_s is not None and p_m is not None:
            diffs["brier_vs_market"].setdefault(day, []).append(
                _brier(p_s, y_s) - _brier(p_m, y_s))
            diffs["logloss_vs_market"].setdefault(day, []).append(
                _logloss(p_s, y_s) - _logloss(p_m, y_s))
        if p_s is not None and p_l is not None:
            diffs["brier_vs_live"].setdefault(day, []).append(
                _brier(p_s, y_s) - _brier(p_l, y_l))
            diffs["logloss_vs_live"].setdefault(day, []).append(
                _logloss(p_s, y_s) - _logloss(p_l, y_l))
    return diffs, tally


def _mean(vals):
    return sum(vals) / len(vals) if vals else None


def evaluate(rows):
    """Paired report per book against the pre-registered bar. Pure
    measurement: this never promotes anything (see doctrine_ready)."""
    report = {"preregistration": PREREGISTRATION,
              "preregistration_sha256": PREREGISTRATION_SHA256,
              "hash_valid": _preregistration_hash() == PREREGISTRATION_SHA256,
              "books": {}}
    for book in BOOKS:
        diffs, tally = _paired_diffs(rows, book)
        paired = tally["paired"]
        fam_share = (max(tally["families"].values()) / paired
                     if paired and tally["families"] else None)
        entry = {
            "paired_rows": paired,
            "scored_days": len(tally["days"]),
            "decisive": tally["decisive"],
            "push_void": tally["push_void"],
            "shadow_hit_rate": (tally["shadow_hits"] / tally["decisive"]
                                if tally["decisive"] else None),
            "live_hit_rate": (tally["live_hits"] / tally["decisive"]
                              if tally["decisive"] else None),
            "roi_closing_shadow": _mean(tally["roi_shadow"]),
            "roi_closing_live": _mean(tally["roi_live"]),
            "clv_shadow": _mean(tally["clv"]),
            "clv_live": _mean(tally["clv_live"]),
            "clv_coverage": (len(tally["clv"]) / paired if paired else None),
            "max_family_share": fam_share,
            "diffs": {},
        }
        for name, by_day in diffs.items():
            if name == "roi":
                continue
            flat = [v for vals in by_day.values() for v in vals]
            lo, hi = _clustered_ci(by_day)
            entry["diffs"][name] = {"mean": _mean(flat), "n": len(flat),
                                    "ci95": [lo, hi]}
        report["books"][book] = entry
    return report


def doctrine_ready(report, book):
    """Whether one book clears the pre-registered bar. Even True only
    means 'eligible to ask': doctrine change needs owner approval."""
    entry = (report.get("books") or {}).get(book) or {}
    reasons = []
    if not report.get("hash_valid"):
        reasons.append("preregistration hash mismatch")
    if entry.get("scored_days", 0) < PREREGISTRATION["min_scored_days"]:
        reasons.append("scored_days %s < %d" % (
            entry.get("scored_days"), PREREGISTRATION["min_scored_days"]))
    if entry.get("paired_rows", 0) < PREREGISTRATION["min_paired_rows"]:
        reasons.append("paired_rows %s < %d" % (
            entry.get("paired_rows"), PREREGISTRATION["min_paired_rows"]))
    share = entry.get("max_family_share")
    if share is None or share > PREREGISTRATION["max_family_share"]:
        reasons.append("max_family_share %s > %.2f" % (
            share, PREREGISTRATION["max_family_share"]))
    for name in ("brier_vs_market", "logloss_vs_market",
                 "brier_vs_live", "logloss_vs_live"):
        ci = ((entry.get("diffs") or {}).get(name) or {}).get("ci95") or []
        if len(ci) != 2 or ci[1] is None or ci[1] >= 0:
            reasons.append("%s CI upper bound not < 0 (%s)" % (name, ci))
    return {"book": book, "bar_cleared": not reasons, "reasons": reasons,
            "owner_approval_required": True,
            "roi_is_gate": False, "clv_is_gate": False}


def write_jsonl(rows, path):
    with open(path, "a", encoding="utf-8") as fh:
        for row in rows or []:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    return len(rows or [])


def read_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record-only shadow books (P0-4). Never selects live.")
    parser.add_argument("--input", help="JSON: [{fixture_id, date, "
                        "candidates, live_pick}] or {fixtures: [...]}")
    parser.add_argument("--out", default=LOG_NAME)
    parser.add_argument("--evaluate", metavar="JSONL",
                        help="print paired report for settled rows")
    args = parser.parse_args(argv)
    if args.evaluate:
        report = evaluate(read_jsonl(args.evaluate))
        report["doctrine"] = {b: doctrine_ready(report, b) for b in BOOKS}
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    if not enabled():
        print("shadow books killed (%s); nothing recorded" % FLAG_ENV)
        return 0
    if not args.input:
        parser.error("--input or --evaluate required")
    with open(args.input, encoding="utf-8") as fh:
        payload = json.load(fh)
    fixtures = payload.get("fixtures") if isinstance(payload, dict) else payload
    rows = []
    for fx in fixtures or []:
        rows.extend(build_shadow_rows(
            fx.get("fixture_id"), fx.get("date"),
            fx.get("candidates"), fx.get("live_pick")))
    write_jsonl(rows, args.out)
    print("recorded %d shadow rows -> %s" % (len(rows), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
