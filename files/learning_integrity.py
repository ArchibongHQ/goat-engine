#!/usr/bin/env python3
"""Learning integrity measurements for audit recommendations fourteen
through twenty-five (20 December 2026).

Plain English purpose. The engine already records every candidate, already
prints honest joint hit rates, already drops midday legs only on
information, already keeps a hypothesis registry, and already chains a
daily bundle ledger. What was missing is the measurement layer that proves
those records are fit to learn from. This module supplies that layer as
pure functions with no side effects, plus one report builder that the
morning scoring programme calls after each scoring run. The report is
live measurement. It changes no pick, no rank, no slip, and no booking,
and every section either reports a measured number or names the exact
missing input in ordinary words. Nothing here is a shadow arm.

Recommendation map, in ordinary words before any label is used.
Fourteen, learning dataset: as-of snapshot stamps, leakage refusal,
disputed and void label counts, and the selected subset versus all
candidates gap. Fifteen, free data value: a ranked value of information
table settled by ablation, never by opinion. Sixteen, identity and stale
odds: precision and recall per league tier, identity confidence widening
uncertainty, odds age widening uncertainty, and the stale odds slope.
Seventeen, previews and news: incremental Brier and log loss with a
day clustered interval, reported for the top twenty fixtures and the
rest, with a weight decision. Eighteen, slip portfolio: residual
correlation, leg sharing between slips, and utility given up to hit a
band. Nineteen, honest joint claims: naive, dependence adjusted, and
conservative numbers, plus slip level calibration by leg count.
Twenty, backfill and midday: a record for every drop with the reason,
the replacement, the utility change, and the band drift, with alerts.
Twenty-one, self improvement: Holm and false discovery rate control, a
weekly hypothesis budget, ridge fitted weights with a capped weekly
change, and research intake memos. Twenty-two, research adoption: a
memo must name a testable hypothesis before it may enter the registry.
Twenty-three, verification: an uncertainty aware swap rule and the nine
board regression checks. Twenty-four, reliability: deterministic
ranking with an explicit tie break, and an audited override that can
never override a hard check. Twenty-five, truthful claims: the slip
joint claim gate and monotonic ledger sequence checking. The claims
policy and the hash chained ledger themselves already live in their own
modules and are not rebuilt here.

Standard library only. No network, no booking, no stake, no secret.
"""

import hashlib
import json
import math
import os
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone

# The kickoff buffer is the number of minutes before kickoff after which
# a feature timestamp counts as leakage, because information that arrives
# inside that window cannot have informed the morning board.
KICKOFF_BUFFER_MINUTES = 10
# The leg sharing cap is the largest share of legs two slips presented as
# different may share before the overlap must be labelled as nested.
LEG_SHARING_CAP = 0.70
# The weekly hypothesis budget is the largest number of new hypotheses
# that may be registered in one week, so testing stays honest.
WEEKLY_HYPOTHESIS_BUDGET = 3
# The joint claim leg limit is the largest leg count whose joint hit
# rate percentage may be shown before slip level calibration exists.
JOINT_CLAIM_LEG_LIMIT = 10


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _prob(value):
    out = _num(value)
    if out is None:
        return None
    if out > 1.0:
        out = out / 100.0
    return out if 0.0 <= out <= 1.0 else None


def _clip_prob(p):
    return min(0.999, max(0.001, p))


def parameters_hash(parameters):
    """Return the hash of the model parameters, in canonical form.

    The hash lets a later reader tell whether two learning rows were
    produced by the same model settings, which is what makes rows
    comparable across days.
    """
    blob = json.dumps(parameters or {}, sort_keys=True,
                      separators=(",", ":"), default=str).encode()
    return hashlib.sha256(blob).hexdigest()


def _parse_time(value):
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        out = datetime.fromisoformat(text)
    except ValueError:
        return None
    if out.tzinfo is None:
        out = out.replace(tzinfo=timezone.utc)
    return out


# ---------------------------------------------------------------------
# Recommendation fourteen: learning dataset bias, leakage, label quality
# ---------------------------------------------------------------------

def stamp_as_of(row, as_of, model_version, parameters,
                news_as_of=None, board_kind="morning"):
    """Stamp one learning row with its as-of snapshot facts.

    The stamp records when the features were known, when the odds were
    taken, when any midday news was known, which model version produced
    the row, and a hash of the parameters. Morning board rows and midday
    reissue rows are labelled separately so their performance is never
    pooled by accident. The original row is not mutated.
    """
    out = dict(row)
    out["as_of_snapshot"] = as_of
    out["odds_timestamp"] = row.get("odds_timestamp") or row.get(
        "odds_acquired_at")
    out["news_as_of"] = news_as_of if news_as_of is not None else row.get(
        "news_as_of")
    out["model_version"] = model_version
    out["parameters_hash"] = parameters_hash(parameters)
    out["board_kind"] = board_kind
    return out


def leakage_violations(row, kickoff=None,
                       buffer_minutes=KICKOFF_BUFFER_MINUTES):
    """Name every leakage fault on one row, or return an empty list.

    Closing odds and anything stamped after kickoff minus the buffer
    must never be a feature. A row that carries them is refused for
    training, and the refusal names the exact field.
    """
    faults = []
    for field in ("closing_odds", "closing_seen_at", "result",
                  "outcome", "grade"):
        if row.get("feature_" + field) is not None:
            faults.append("closing or result field used as a feature: "
                          + field)
    kick = _parse_time(kickoff or row.get("kickoff") or row.get(
        "kickoff_wat"))
    if kick is not None:
        limit = kick.timestamp() - buffer_minutes * 60
        for field in ("as_of_snapshot", "odds_timestamp", "news_as_of"):
            seen = _parse_time(row.get(field))
            if seen is not None and seen.timestamp() > limit:
                faults.append(field + " is after kickoff minus the "
                              "buffer, so it cannot inform the board")
    return faults


def label_quality(rows):
    """Count disputed, void, and postponed labels, overall and by league.

    Disputed results are excluded from scoring and counted. Void and
    postponed fixtures keep their own label. Nothing is dropped
    silently, because a silent drop hides exactly the leagues where
    results are least trustworthy.
    """
    counts = Counter()
    by_league = defaultdict(Counter)
    for row in rows or []:
        label = str(row.get("label") or row.get("grade") or
                    row.get("outcome_label") or "").strip().lower()
        if label in ("disputed",):
            kind = "disputed"
        elif label in ("void", "push", "p"):
            kind = "void"
        elif label in ("postponed", "no_result", "unsettled", ""):
            kind = "postponed_or_unsettled"
        elif label in ("w", "win", "1", "l", "loss", "0",
                       "half_win", "half_loss", "v", "u"):
            kind = "settled"
        else:
            kind = "other"
        counts[kind] += 1
        by_league[str(row.get("league") or "unknown league")][kind] += 1
    total = sum(counts.values())
    return {
        "total_rows": total,
        "counts": dict(counts),
        "excluded_share": (round((counts["disputed"] + counts["void"])
                                 / total, 6) if total else None),
        "by_league": {league: dict(c) for league, c in
                      sorted(by_league.items())},
    }


def subset_vs_all_gap(rows):
    """Report hit rate and Brier for all candidates and for the selected
    subset, and the gap between them.

    Training and calibration use all candidates. The selector is judged
    on the selected subset. The gap is printed every time, because a
    calibration measured only on selected picks flatters the engine.
    """
    def summarise(subset):
        graded = []
        for row in subset:
            p = _prob(row.get("p_cal", row.get("p_raw",
                                               row.get("model_p"))))
            y = row.get("outcome")
            if p is None or y not in (0, 1):
                continue
            graded.append((p, y))
        if not graded:
            return {"n": 0, "hit_rate": None, "brier": None,
                    "mean_claimed": None}
        return {
            "n": len(graded),
            "hit_rate": round(sum(y for _, y in graded) / len(graded), 6),
            "brier": round(sum((p - y) ** 2 for p, y in graded)
                           / len(graded), 6),
            "mean_claimed": round(sum(p for p, _ in graded)
                                  / len(graded), 6),
        }

    rows = list(rows or [])
    all_rows = summarise(rows)
    selected = summarise([r for r in rows
                          if r.get("is_pick") or r.get("selected")
                          or r.get("picked")])
    gap = None
    if all_rows["brier"] is not None and selected["brier"] is not None:
        gap = round(selected["brier"] - all_rows["brier"], 6)
    return {"all_candidates": all_rows, "selected_subset": selected,
            "brier_gap_selected_minus_all": gap}


# ---------------------------------------------------------------------
# Recommendations fifteen and seventeen: free data value, news weight
# ---------------------------------------------------------------------

def _paired_diffs(rows, p_with_key, p_without_key):
    diffs = []
    for row in rows or []:
        y = row.get("outcome")
        p_with = _prob(row.get(p_with_key))
        p_without = _prob(row.get(p_without_key))
        if y not in (0, 1) or p_with is None or p_without is None:
            continue
        brier = (p_with - y) ** 2 - (p_without - y) ** 2
        logloss = (-(y * math.log(_clip_prob(p_with))
                     + (1 - y) * math.log(1 - _clip_prob(p_with)))
                   + (y * math.log(_clip_prob(p_without))
                      + (1 - y) * math.log(1 - _clip_prob(p_without))))
        diffs.append({"date": row.get("date") or "unknown date",
                      "brier_diff": brier, "logloss_diff": logloss,
                      "top20": bool(row.get("top20"))})
    return diffs


def _day_clustered_interval(diffs, key, resamples=500, seed=7):
    """Bootstrap whole days, never single rows.

    Picks on the same day share weather, refereeing, and market mood,
    so resampling rows one by one would claim more certainty than the
    data holds. Resampling days keeps the interval honest.
    """
    by_day = defaultdict(list)
    for diff in diffs:
        by_day[diff["date"]].append(diff[key])
    days = sorted(by_day)
    if not days:
        return None
    flat = [value for day in days for value in by_day[day]]
    mean = sum(flat) / len(flat)
    if len(days) < 2:
        return {"mean": round(mean, 6), "ci95": None,
                "days": len(days), "n": len(flat),
                "note": "one day only, so no day clustered interval "
                        "can be formed yet"}
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        picked = []
        for _day in days:
            picked.extend(by_day[rng.choice(days)])
        means.append(sum(picked) / len(picked))
    means.sort()
    lo = means[int(0.025 * len(means))]
    hi = means[min(len(means) - 1, int(0.975 * len(means)))]
    return {"mean": round(mean, 6),
            "ci95": [round(lo, 6), round(hi, 6)],
            "days": len(days), "n": len(flat)}


def ablation_report(rows, p_with_key="p_with_news",
                    p_without_key="p_without_news"):
    """Settle whether an input earns its weight, by ablation.

    The same settled rows are scored with the input and without it.
    A negative difference means the input helps. If the day clustered
    interval includes zero, the input has not earned a weight and the
    decision is to set the weight to zero and keep the text as
    explanation only. The top twenty fixtures and the rest are reported
    separately, because news coverage is deep for famous fixtures and
    thin for obscure ones.
    """
    diffs = _paired_diffs(rows, p_with_key, p_without_key)
    if not diffs:
        return {"status": "missing_input",
                "missing": "settled rows carrying both probabilities, "
                           "with and without the input, are not present "
                           "yet, so no weight decision can be made",
                "n": 0}
    overall_brier = _day_clustered_interval(diffs, "brier_diff")
    overall_logloss = _day_clustered_interval(diffs, "logloss_diff")
    top = [d for d in diffs if d["top20"]]
    rest = [d for d in diffs if not d["top20"]]
    ci = overall_brier.get("ci95") if overall_brier else None
    if ci is None:
        decision = "undecided, more scored days are needed"
    elif ci[1] < 0:
        decision = "keep the weight, the input earns it"
    elif ci[0] > 0:
        decision = "set the weight to zero, the input harms the score"
    else:
        decision = ("set the weight to zero and keep the text as "
                    "explanation only, because the interval includes "
                    "zero")
    return {
        "status": "measured",
        "n": len(diffs),
        "brier_diff_with_minus_without": overall_brier,
        "logloss_diff_with_minus_without": overall_logloss,
        "top20_brier_diff": _day_clustered_interval(top, "brier_diff"),
        "rest_brier_diff": _day_clustered_interval(rest, "brier_diff"),
        "decision": decision,
    }


# The ranked free data table. The ranking is a hypothesis, and each row
# names the ablation that would settle it, so the table is a work plan
# and never a claim.
FREE_DATA_RANKING = [
    {"rank": 1, "input": "market prices and their movement",
     "route": "already captured, store open to close for every fixture",
     "settled_by": "ablation of movement against price alone"},
    {"rank": 2, "input": "team ratings from a proper model",
     "route": "fit from results already held",
     "settled_by": "rolling origin score against the market price"},
    {"rank": 3, "input": "confirmed line-ups and injuries, top leagues",
     "route": "official club and league feeds where permitted",
     "settled_by": "ablation on covered leagues only"},
    {"rank": 4, "input": "shots, corners, and expected goals",
     "route": "statistics already held, expected goals only where "
              "lawfully available",
     "settled_by": "ablation with a coverage placebo"},
    {"rank": 5, "input": "weather and elevation",
     "route": "Open-Meteo, confidence haircut only",
     "settled_by": "ablation, expected small"},
    {"rank": 6, "input": "preview and news text",
     "route": "feature extraction only, never a probability source",
     "settled_by": "the news ablation in this module"},
]


# ---------------------------------------------------------------------
# Recommendation sixteen: identity matching and stale odds
# ---------------------------------------------------------------------

def identity_accuracy(pairs):
    """Precision and recall of cross source team matching, per tier.

    Each pair is one hand labelled judgement: whether the matcher linked
    the pair, and whether the link is truly the same team. A fuzzy match
    must never flow into a pick without its identity confidence, and
    this table is how that confidence is earned.
    """
    by_tier = defaultdict(Counter)
    for pair in pairs or []:
        tier = str(pair.get("tier") or "unknown tier")
        linked = bool(pair.get("linked"))
        same = bool(pair.get("same_team"))
        if linked and same:
            by_tier[tier]["true_positive"] += 1
        elif linked and not same:
            by_tier[tier]["false_positive"] += 1
        elif not linked and same:
            by_tier[tier]["false_negative"] += 1
        else:
            by_tier[tier]["true_negative"] += 1
    out = {}
    for tier, c in sorted(by_tier.items()):
        tp, fp, fn = (c["true_positive"], c["false_positive"],
                      c["false_negative"])
        out[tier] = {
            "pairs": sum(c.values()),
            "precision": round(tp / (tp + fp), 6) if tp + fp else None,
            "recall": round(tp / (tp + fn), 6) if tp + fn else None,
        }
    total = sum(v["pairs"] for v in out.values())
    return {"labelled_pairs": total, "by_tier": out,
            "target_pairs": 300,
            "status": ("measured" if total >= 300 else
                       "missing_input, hand labelling of about three "
                       "hundred pairs stratified by league tier is "
                       "still owed")}


def widened_sd(base_sd, identity_confidence=None, odds_age_min=None):
    """Widen uncertainty for a fuzzy identity match and for stale odds.

    Removing the stale odds gate was correct, because a penalty is
    better than a blocker. The compensation is honesty: the older the
    price and the weaker the identity match, the wider the uncertainty
    that ranking must respect.
    """
    sd = _num(base_sd)
    if sd is None or sd < 0:
        return None
    extra = 0.0
    confidence = _prob(identity_confidence)
    if confidence is not None:
        extra += (1.0 - confidence) * 0.05
    age = _num(odds_age_min)
    if age is not None and age > 0:
        extra += min(0.05, age / 60.0 * 0.01)
    return round(sd + extra, 6)


def stale_odds_slope(rows):
    """Regress closing minus analysis chance on odds age in minutes.

    A material slope means staleness costs accuracy and an age penalty
    must return. A slope near zero means the penalty can stay light.
    The booking time price change is logged per leg by the booker, and
    this slope is the summary of that cost.
    """
    points = []
    for row in rows or []:
        age = _num(row.get("odds_age_min"))
        analysis = _prob(row.get("analysis_p", row.get("model_p")))
        closing = _prob(row.get("closing_p"))
        if age is None or analysis is None or closing is None:
            continue
        points.append((age, closing - analysis))
    if len(points) < 3:
        return {"status": "missing_input", "n": len(points),
                "missing": "rows carrying odds age, analysis chance, "
                           "and closing chance are not present yet"}
    mean_x = sum(p[0] for p in points) / len(points)
    mean_y = sum(p[1] for p in points) / len(points)
    denom = sum((p[0] - mean_x) ** 2 for p in points)
    slope = (sum((p[0] - mean_x) * (p[1] - mean_y) for p in points)
             / denom if denom else None)
    return {"status": "measured", "n": len(points),
            "slope_per_minute": round(slope, 8) if slope is not None
            else None,
            "slope_per_hour": round(slope * 60, 6) if slope is not None
            else None}


# ---------------------------------------------------------------------
# Recommendations eighteen and nineteen: portfolio and joint claims
# ---------------------------------------------------------------------

def residual_correlation(rows):
    """Estimate same day residual correlation between settled legs.

    The residual is outcome minus claimed chance. Legs that share a day,
    a league, or a kickoff window may rise and fall together, and a
    slip builder that ignores that overstates diversification.
    """
    by_day = defaultdict(list)
    for row in rows or []:
        p = _prob(row.get("p_cal", row.get("p_raw",
                                           row.get("model_p"))))
        y = row.get("outcome")
        if p is None or y not in (0, 1):
            continue
        by_day[row.get("date") or "unknown date"].append(y - p)
    pairs = []
    for residuals in by_day.values():
        for i in range(len(residuals)):
            for j in range(i + 1, len(residuals)):
                pairs.append((residuals[i], residuals[j]))
    if len(pairs) < 3:
        return {"status": "missing_input", "pairs": len(pairs),
                "missing": "settled legs grouped by day are not present "
                           "yet in enough number"}
    mean_x = sum(p[0] for p in pairs) / len(pairs)
    mean_y = sum(p[1] for p in pairs) / len(pairs)
    num = sum((p[0] - mean_x) * (p[1] - mean_y) for p in pairs)
    den = math.sqrt(sum((p[0] - mean_x) ** 2 for p in pairs)
                    * sum((p[1] - mean_y) ** 2 for p in pairs))
    return {"status": "measured", "pairs": len(pairs),
            "correlation": round(num / den, 6) if den else None}


def slip_overlap(slips):
    """Leg sharing and loss correlation between every pair of slips.

    Nested slips mean one bad leg sinks many slips. Two slips shown as
    different may share at most seventy percent of their legs unless
    they are labelled as nested. Goal Rush is a sanctioned duplicate of
    the three odds pool, so its containment is reported and labelled,
    never silently rebuilt.
    """
    named = []
    for name, legs in (slips or {}).items():
        keys = set()
        for leg in legs or []:
            if isinstance(leg, dict):
                keys.add((leg.get("eventId") or leg.get("event_id"),
                          leg.get("market"), leg.get("outcome")))
            else:
                keys.add((str(leg), None, None))
        named.append((str(name), keys))
    pairs = []
    for i in range(len(named)):
        for j in range(i + 1, len(named)):
            a_name, a = named[i]
            b_name, b = named[j]
            if not a or not b:
                continue
            shared = len(a & b)
            share = shared / min(len(a), len(b))
            pairs.append({
                "slips": [a_name, b_name],
                "shared_legs": shared,
                "share_of_smaller": round(share, 6),
                "jaccard": round(shared / len(a | b), 6),
                "label": ("nested, label it as nested"
                          if share > LEG_SHARING_CAP else "different"),
            })
    return {"pairs": pairs,
            "over_cap": [p for p in pairs
                         if p["share_of_smaller"] > LEG_SHARING_CAP]}


def utility_given_up(best_legs, band_legs):
    """Utility surrendered to land a target odds band.

    Band targeting pushes the builder toward legs that land a product,
    not the best legs. The difference is measured and published
    internally so the cost of the product shape is never hidden.
    """
    def total(legs):
        values = [_num(leg.get("utility")) for leg in legs or []
                  if isinstance(leg, dict)]
        values = [v for v in values if v is not None]
        return sum(values) if values else None
    best, band = total(best_legs), total(band_legs)
    if best is None or band is None:
        return {"status": "missing_input",
                "missing": "legs carrying a utility value are not "
                           "present yet"}
    return {"status": "measured", "best_utility": round(best, 6),
            "band_utility": round(band, 6),
            "utility_given_up": round(best - band, 6)}


def slip_claim(legs, rho=0.05, sd_points=4.0):
    """Three honest joint hit rate numbers for one slip.

    The naive number multiplies the leg chances as if independent. The
    dependence adjusted number allows legs to rise together, which
    raises the chance that all win, so independence is not a safe lower
    bound. The conservative number lowers every leg by its uncertainty
    first, and that is the number a subscriber may be shown, beside the
    break-even chance implied by the book price.
    """
    probs, odds_product = [], 1.0
    for leg in legs or []:
        if not isinstance(leg, dict):
            continue
        p = _prob(leg.get("p_cal", leg.get("confidence",
                                           leg.get("raw_prob"))))
        if p is None:
            continue
        probs.append(p)
        odds = _num(leg.get("odds"))
        if odds and odds > 1:
            odds_product *= odds
    if not probs:
        return {"status": "missing_input", "legs": 0,
                "missing": "legs carrying a claimed chance are not "
                           "present yet"}
    naive = 1.0
    for p in probs:
        naive *= p
    # A simple day effect: one shared shift moves every leg together.
    # Integrating over three shift points keeps the arithmetic plain
    # and deterministic, with no random sampling in a printed claim.
    adjusted = 0.0
    for shift, weight in ((-1.0, 0.25), (0.0, 0.5), (1.0, 0.25)):
        joint = 1.0
        for p in probs:
            joint *= _clip_prob(p + shift * rho * 0.2)
        adjusted += weight * joint
    conservative = 1.0
    for p in probs:
        conservative *= max(0.001, p - sd_points / 100.0)
    return {
        "status": "measured",
        "legs": len(probs),
        "naive_independent": round(naive, 6),
        "dependence_adjusted": round(adjusted, 6),
        "conservative": round(conservative, 6),
        "break_even": round(1.0 / odds_product, 6)
        if odds_product > 1 else None,
        "show_to_subscriber": round(conservative, 6),
        "percentage_allowed": len(probs) <= JOINT_CLAIM_LEG_LIMIT,
    }


def slip_calibration(records):
    """Brier score of slip level claims, by leg count bucket.

    A joint percentage beyond ten legs may be shown only after this
    calibration exists for that bucket. Until then the honest print is
    the leg count and the conservative number, or no percentage at all.
    """
    buckets = defaultdict(list)
    for record in records or []:
        claim = _prob(record.get("conservative",
                                 record.get("claimed_joint")))
        won = record.get("won")
        legs = record.get("legs") or record.get("n_legs")
        if claim is None or won not in (0, 1) or not legs:
            continue
        bucket = ("1 to 5 legs" if legs <= 5 else
                  "6 to 10 legs" if legs <= 10 else "over 10 legs")
        buckets[bucket].append((claim, won))
    out = {}
    for bucket, values in sorted(buckets.items()):
        out[bucket] = {
            "n": len(values),
            "brier": round(sum((c - w) ** 2 for c, w in values)
                           / len(values), 6),
            "mean_claimed": round(sum(c for c, _ in values)
                                  / len(values), 6),
            "realised": round(sum(w for _, w in values)
                              / len(values), 6),
        }
    return {"buckets": out,
            "status": "measured" if out else "missing_input",
            "missing": None if out else
            "settled slips carrying a conservative joint claim are "
            "not present yet"}


# ---------------------------------------------------------------------
# Recommendation twenty: backfill and midday policy
# ---------------------------------------------------------------------

def backfill_record(drop):
    """One complete record for one dropped leg.

    Every drop records the reason, what replaced it, the utility change,
    and the band drift, which is the final odds against the target. A
    price move alone is never a drop reason. It is a flag and a closing
    line value datum, because a price move is the market repricing, not
    new evidence about the match.
    """
    reason = str(drop.get("reason") or "").strip()
    price_only = reason.lower() in ("price_move", "price moved",
                                    "odds_drift", "edge_below_gate")
    target = _num(drop.get("target_odds"))
    final = _num(drop.get("final_odds"))
    utility_before = _num(drop.get("utility_before"))
    utility_after = _num(drop.get("utility_after"))
    return {
        "event_id": drop.get("eventId") or drop.get("event_id"),
        "reason": reason or "reason not recorded",
        "replaced_by": drop.get("replaced_by"),
        "utility_delta": (round(utility_after - utility_before, 6)
                          if utility_before is not None
                          and utility_after is not None else None),
        "band_drift": (round(final - target, 6)
                       if final is not None and target is not None
                       else None),
        "action": ("flag only, never drop on price alone"
                   if price_only else "drop on information"),
    }


def backfill_alerts(records, slip_mean_utility=None,
                    band_half_width=None):
    """Alert when backfills are much weaker than the slip, or drift far."""
    alerts = []
    deltas = [r["utility_delta"] for r in records or []
              if r.get("utility_delta") is not None]
    if deltas and slip_mean_utility is not None:
        mean_delta = sum(deltas) / len(deltas)
        if mean_delta < -abs(slip_mean_utility):
            alerts.append("mean backfill utility is more than one slip "
                          "mean below the legs it replaced")
    if band_half_width is not None:
        for record in records or []:
            drift = record.get("band_drift")
            if drift is not None and abs(drift) > band_half_width:
                alerts.append("band drift exceeds the band half width "
                              "for event " + str(record.get("event_id")))
    return alerts


# ---------------------------------------------------------------------
# Recommendations twenty-one and twenty-two: self improvement, research
# ---------------------------------------------------------------------

def holm_adjust(p_values):
    """Holm step down adjustment, so many tests cannot manufacture a win."""
    indexed = sorted(enumerate(p_values or []), key=lambda item: item[1])
    adjusted = [None] * len(indexed)
    running = 0.0
    total = len(indexed)
    for rank, (index, p) in enumerate(indexed):
        value = min(1.0, (total - rank) * float(p))
        running = max(running, value)
        adjusted[index] = round(running, 6)
    return adjusted


def fdr_adjust(p_values):
    """Benjamini and Hochberg false discovery rate adjustment."""
    indexed = sorted(enumerate(p_values or []), key=lambda item: item[1])
    adjusted = [None] * len(indexed)
    running = 1.0
    total = len(indexed)
    for rank in range(total - 1, -1, -1):
        index, p = indexed[rank]
        value = min(1.0, float(p) * total / (rank + 1))
        running = min(running, value)
        adjusted[index] = round(running, 6)
    return adjusted


def weekly_budget_check(registered_dates):
    """At most three new hypotheses in any one week, failures included."""
    weeks = Counter()
    for value in registered_dates or []:
        day = _parse_time(value if "T" in str(value)
                          else str(value) + "T00:00:00+00:00")
        if day is None:
            continue
        iso = day.isocalendar()
        weeks[(iso[0], iso[1])] += 1
    over = {str(week): count for week, count in weeks.items()
            if count > WEEKLY_HYPOTHESIS_BUDGET}
    return {"weeks": {str(k): v for k, v in sorted(weeks.items())},
            "over_budget": over,
            "budget": WEEKLY_HYPOTHESIS_BUDGET,
            "status": "measured" if not over else "budget exceeded"}


def ridge_logistic_stack(rows, feature_keys, prior_weights=None,
                         ridge=10.0, max_weekly_change=0.05,
                         iterations=200):
    """Fit stacking weights by ridge logistic regression, capped weekly.

    Weights are fitted, not nudged by hand. The ridge penalty pulls
    toward the prior weights, and no weight may move more than the cap
    in one week, so a noisy week cannot rewrite the engine. The most
    recent fourteen scored days are a frozen holdout and must be
    excluded by the caller before fitting. Promotions are judged only
    on paired shadow data gathered after registration.
    """
    data = []
    for row in rows or []:
        y = row.get("outcome")
        features = [_num(row.get(key)) for key in feature_keys]
        if y not in (0, 1) or any(v is None for v in features):
            continue
        data.append((features, y))
    if not data:
        return {"status": "missing_input", "n": 0,
                "missing": "settled rows carrying every stacking "
                           "feature are not present yet"}
    prior = list(prior_weights or [0.0] * len(feature_keys))
    weights = list(prior)
    rate = 0.1
    for _ in range(iterations):
        gradient = [ridge * (weights[i] - prior[i])
                    for i in range(len(weights))]
        for features, y in data:
            score = sum(w * x for w, x in zip(weights, features))
            p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, score))))
            for i, x in enumerate(features):
                gradient[i] += (p - y) * x
        for i in range(len(weights)):
            weights[i] -= rate * gradient[i] / max(1, len(data))
    capped = []
    for weight, before in zip(weights, prior):
        change = max(-max_weekly_change,
                     min(max_weekly_change, weight - before))
        capped.append(round(before + change, 6))
    return {"status": "measured", "n": len(data),
            "feature_keys": list(feature_keys),
            "prior_weights": prior, "fitted_weights": capped,
            "max_weekly_change": max_weekly_change}


def research_memo_check(memo):
    """A paper enters only with a testable hypothesis.

    The monthly applicability memo names the claim, the data used, how
    well the population matches ours, the effect size, the replication
    status, and exactly what we would test. Adoption is a hypothesis
    registry entry, never a direct code change. A memo with no testable
    hypothesis does not enter.
    """
    required = ("claim", "data_used", "population_match", "effect_size",
                "replication_status", "testable_hypothesis",
                "primary_metric", "bar")
    missing = [field for field in required
               if not str((memo or {}).get(field) or "").strip()]
    return {"admissible": not missing, "missing_fields": missing,
            "route": ("register as a hypothesis, then shadow, then "
                      "promote or reject on paired data"
                      if not missing else
                      "do not enter, complete the memo first")}


# ---------------------------------------------------------------------
# Recommendations twenty-three and twenty-four: verification, reliability
# ---------------------------------------------------------------------

def swap_decision(selected_chance, target_chance, sd_points=4.0):
    """Allow a swap only when the lower bound of the gain exceeds zero.

    A fixed gain threshold above two points acts inside estimation
    noise. The lower bound rule asks whether the gain survives its own
    uncertainty. Every swap is logged with its paired settled outcome,
    so whether swaps help is itself measured. A second engine counts
    as independent evidence only when it differs in inputs or structure.
    """
    selected = _num(selected_chance)
    target = _num(target_chance)
    if selected is None or target is None:
        return {"allowed": False,
                "reason": "both chances are required"}
    if selected <= 1.0:
        selected *= 100.0
    if target <= 1.0:
        target *= 100.0
    gain = target - selected
    lower = gain - sd_points
    return {"allowed": lower > 0,
            "gain_points": round(gain, 6),
            "lower_bound_points": round(lower, 6),
            "reason": ("lower bound of the gain exceeds zero"
                       if lower > 0 else
                       "gain is inside estimation noise")}


def board_regression_checks(board):
    """The nine board regression checks, one per defect class.

    Each check returns pass, fail, or not run with the missing input
    named. A check that cannot run is never reported as a pass.
    """
    board = board or {}
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name,
                       "status": ("not_run" if ok is None else
                                  "pass" if ok else "fail"),
                       "detail": detail})

    picks = board.get("picks")
    add("rationale numbers recompute within tolerance",
        None if picks is None else all(
            pick.get("rationale_recomputes", True) for pick in picks),
        "every pick rationale must recompute from its cited numbers")
    counts = board.get("candidate_counts")
    add("candidate count equals offered families that met the sample rule",
        None if counts is None else
        counts.get("candidates") == counts.get("offered_families"),
        "per fixture candidate count against offered families")
    draws = board.get("draw_and_over_picks")
    add("draw and over two point five picks beat the price by the margin",
        None if draws is None else all(
            pick.get("blended_chance", 0) >
            pick.get("devigged_price", 1) + pick.get("margin", 0)
            for pick in draws),
        "blended chance above price plus margin")
    shares = board.get("family_line_shares")
    add("no single line holds over sixty percent of a family",
        None if shares is None else
        all(share <= 0.60 for share in shares.values()),
        "family line concentration")
    early, main = board.get("early_ranking"), board.get("main_ranking")
    add("early pass and main pass rank identically on identical inputs",
        None if early is None or main is None else early == main,
        "determinism between pass types")
    add("expected goals missing day sets the degrade flag",
        None if board.get("xg_coverage") is None else
        (board["xg_coverage"] >= 0.20
         or bool(board.get("degrade_flag"))),
        "degrade flag on a low coverage day")
    totals = board.get("totals")
    add("board totals reconcile",
        None if totals is None else
        totals.get("swept") == (totals.get("analysed", 0)
                                + totals.get("permitted_no_bets", 0)),
        "swept equals analysed plus permitted no bets")
    add("slip band integrity after backfill",
        board.get("band_integrity"),
        "final odds inside the target band after every backfill")
    add("goals rich flag state recorded",
        None if board.get("goals_rich_flag") is None else True,
        "the flag state is written on the board record")
    return checks


def deterministic_ranking(candidates):
    """Rank by score, then by event identifier, never by float equality.

    The explicit tie break is the fix for the early pass withhold class:
    two passes over identical inputs must produce identical rankings,
    and a tie must resolve the same way every time.
    """
    def key(candidate):
        score = _num(candidate.get("score")) or 0.0
        return (-round(score, 9),
                str(candidate.get("eventId")
                    or candidate.get("event_id") or ""))
    return sorted(candidates or [], key=key)


def audited_override(check_class, who, why, timestamp):
    """An override record that can never override a hard check.

    Hard checks withhold the board. Soft checks may be overridden only
    with a named person, a reason, and a timestamp, and the override
    count is tracked as a key performance indicator.
    """
    if str(check_class).upper() == "HARD":
        return {"allowed": False,
                "reason": "a hard check cannot be overridden"}
    if not who or not why or not timestamp:
        return {"allowed": False,
                "reason": "who, why, and timestamp are all required"}
    return {"allowed": True, "who": who, "why": why,
            "timestamp": timestamp, "check_class": "SOFT"}


# ---------------------------------------------------------------------
# Recommendation twenty-five: truthful claims and the ledger
# ---------------------------------------------------------------------

def joint_claim_gate(legs, calibrated_buckets):
    """Whether a slip joint percentage may be shown to a subscriber.

    The conservative number and the leg count are shown together. A
    percentage beyond ten legs requires slip level calibration for that
    bucket. Anything about profit is never shown, and that rule lives
    in the claims policy module that already gates board copy.
    """
    count = len(legs or [])
    if count <= JOINT_CLAIM_LEG_LIMIT:
        return {"allowed": True, "legs": count,
                "reason": "inside the calibrated range, show the "
                          "conservative number with the leg count"}
    bucket = (calibrated_buckets or {}).get("over 10 legs") or {}
    if bucket.get("n", 0) >= 300:
        return {"allowed": True, "legs": count,
                "reason": "over ten legs calibration exists"}
    return {"allowed": False, "legs": count,
            "reason": "no percentage beyond ten legs until slip level "
                      "calibration exists for that bucket"}


def ledger_sequence_check(entries):
    """Monotonic sequence and previous hash linkage for the ledger.

    The hash chained ledger itself already lives in its own module.
    This check proves the sequence never rolls back and every entry
    names the entry before it, which is what makes edited history
    visible. Signing needs a key held outside the repository, and that
    key is an owner credential step, never an agent step.
    """
    faults = []
    previous_hash = None
    previous_sequence = None
    for entry in entries or []:
        sequence = entry.get("sequence")
        if previous_sequence is not None and sequence is not None \
                and sequence <= previous_sequence:
            faults.append("sequence does not increase at "
                          + str(sequence))
        if previous_hash is not None \
                and entry.get("prev_hash") not in (previous_hash, None):
            faults.append("previous hash does not link at sequence "
                          + str(sequence))
        previous_hash = entry.get("entry_hash") or previous_hash
        previous_sequence = sequence if sequence is not None \
            else previous_sequence
    return {"entries": len(entries or []), "faults": faults,
            "status": "measured" if not faults else "fault found"}


# ---------------------------------------------------------------------
# The live report the morning scoring programme publishes
# ---------------------------------------------------------------------

def _load_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _load_jsonl(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
    except OSError:
        return rows
    return rows


def build_report(run_dir, files_dir=None):
    """Build the learning integrity report from one scored run folder.

    Every section measures what the folder holds and names what it does
    not hold. The report is written beside the scores by the morning
    scoring programme, so the measurement is live from the next scoring
    run and can never sit as a record only promise.
    """
    run_dir = str(run_dir)
    outcome_doc = _load_json(os.path.join(run_dir, "outcome_rows.json"))
    outcome_rows = (outcome_doc or {}).get("rows") or []
    scores = _load_json(os.path.join(run_dir, "scores.json")) or {}
    slips_doc = _load_json(os.path.join(run_dir, "slips.json")) or {}
    slips = {}
    raw_slips = slips_doc.get("slips")
    if isinstance(raw_slips, dict):
        slips = {name: (value.get("legs") if isinstance(value, dict)
                        else value)
                 for name, value in raw_slips.items()}
    elif isinstance(raw_slips, list):
        for entry in raw_slips:
            if isinstance(entry, dict):
                slips[str(entry.get("name") or entry.get("category")
                          or "unnamed slip")] = entry.get("legs") or []
    identity_pairs = _load_json(
        os.path.join(run_dir, "identity_labelled_pairs.json")) or []
    if isinstance(identity_pairs, dict):
        identity_pairs = identity_pairs.get("pairs") or []
    ledger_entries = _load_jsonl(
        os.path.join(run_dir, "bundle_ledger.jsonl"))
    drops = _load_json(os.path.join(run_dir, "backfill_drops.json")) or []
    if isinstance(drops, dict):
        drops = drops.get("drops") or []
    backfill_records = [backfill_record(drop) for drop in drops
                        if isinstance(drop, dict)]

    settled = []
    for row in outcome_rows:
        grade = str(row.get("grade") or "").lower()
        outcome = 1 if grade in ("w", "win") else \
            0 if grade in ("l", "loss") else None
        settled.append(dict(row, outcome=outcome))

    report = {
        "kind": "learning_integrity_report",
        "run_dir": run_dir,
        "recommendation_fourteen_learning_dataset": {
            "label_quality": label_quality(outcome_rows),
            "subset_vs_all": subset_vs_all_gap(settled),
            "leakage_faults": sum(
                1 for row in outcome_rows if leakage_violations(row)),
            "note": "as-of stamps, model version, and parameters hash "
                    "are stamped on candidate rows at build time by "
                    "the candidate log",
        },
        "recommendation_fifteen_free_data": {
            "ranking": FREE_DATA_RANKING,
            "note": "the ranking is a hypothesis and each row names "
                    "the ablation that settles it",
        },
        "recommendation_sixteen_identity_and_stale_odds": {
            "identity_accuracy": identity_accuracy(identity_pairs),
            "stale_odds": stale_odds_slope(settled),
        },
        "recommendation_seventeen_news_weight": ablation_report(settled),
        "recommendation_eighteen_slip_portfolio": {
            "residual_correlation": residual_correlation(settled),
            "slip_overlap": slip_overlap(slips),
        },
        "recommendation_nineteen_joint_claims": {
            "slip_claims": {name: slip_claim(legs)
                            for name, legs in sorted(slips.items())},
            "slip_calibration": slip_calibration(
                (scores.get("slip_claim_records") or [])),
        },
        "recommendation_twenty_backfill_and_midday": {
            "backfill_records": backfill_records,
            "alerts": backfill_alerts(backfill_records),
            "midday_rule": "drop only on information, flag on price",
        },
        "recommendation_twenty_one_self_improvement": {
            "weekly_budget": weekly_budget_check(
                (scores.get("hypothesis_registered_dates") or [])),
            "note": "the registry, frozen holdout, and multiplicity "
                    "fields already live in the hypothesis registry "
                    "module, and promotions use paired data gathered "
                    "after registration",
        },
        "recommendation_twenty_two_research_adoption": {
            "note": "the reading list section is absent from the "
                    "supplied report file, so no paper is invented "
                    "here, and every future paper enters through the "
                    "applicability memo check in this module",
        },
        "recommendation_twenty_three_verification": {
            "board_regression_checks": board_regression_checks(
                scores.get("board_regression_inputs") or {}),
            "swap_rule": "lower bound of the gain must exceed zero",
        },
        "recommendation_twenty_four_reliability": {
            "note": "hard and soft checklist classes, the immutable "
                    "release check, and the override count already "
                    "live in preflight and the checklist "
                    "classification, and ranking ties break on the "
                    "event identifier in this module",
        },
        "recommendation_twenty_five_claims_and_ledger": {
            "ledger_sequence": ledger_sequence_check(ledger_entries),
            "note": "the claims policy and the hash chained ledger "
                    "already live in their own modules, and signing "
                    "needs an owner held key outside the repository",
        },
    }
    return report


def render_markdown(report):
    """Render the report as plain sentences a reader can act on."""
    lines = ["# Learning integrity report", ""]
    fourteen = report["recommendation_fourteen_learning_dataset"]
    quality = fourteen["label_quality"]
    lines.append(
        "The learning dataset holds %s rows. Settled rows, disputed "
        "rows, void rows, and postponed or unsettled rows are counted "
        "separately, and the excluded share is %s. Leakage faults "
        "found: %s." % (quality["total_rows"],
                        quality["excluded_share"],
                        fourteen["leakage_faults"]))
    lines.append("")
    sixteen = report[
        "recommendation_sixteen_identity_and_stale_odds"]
    lines.append("Identity matching: %s."
                 % sixteen["identity_accuracy"]["status"])
    lines.append("")
    seventeen = report["recommendation_seventeen_news_weight"]
    if seventeen.get("status") == "measured":
        lines.append("News weight decision: %s."
                     % seventeen["decision"])
    else:
        lines.append("News weight: %s." % seventeen.get("missing"))
    lines.append("")
    eighteen = report["recommendation_eighteen_slip_portfolio"]
    lines.append("Slip pairs over the seventy percent leg sharing "
                 "cap: %s. Each such pair must be labelled as nested."
                 % len(eighteen["slip_overlap"]["over_cap"]))
    lines.append("")
    twenty = report["recommendation_twenty_backfill_and_midday"]
    lines.append("Backfill records: %s. Alerts: %s. The midday rule "
                 "is to drop only on information and to flag on price."
                 % (len(twenty["backfill_records"]),
                    len(twenty["alerts"])))
    lines.append("")
    twenty_five = report["recommendation_twenty_five_claims_and_ledger"]
    lines.append("Ledger entries checked: %s. Faults: %s."
                 % (twenty_five["ledger_sequence"]["entries"],
                    len(twenty_five["ledger_sequence"]["faults"])))
    lines.append("")
    return "\n".join(lines)



def _esc(value):
    text = "" if value is None else str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def render_html(report):
    """Render the report as a designed page a reader can scan.

    The page carries the same measured numbers as the plain text
    report. It leads with a top summary, then one card per
    recommendation area, with tables where the data is tabular. Every
    missing input is named in ordinary words on the page, never hidden.
    """
    fourteen = report["recommendation_fourteen_learning_dataset"]
    quality = fourteen["label_quality"]
    sixteen = report["recommendation_sixteen_identity_and_stale_odds"]
    seventeen = report["recommendation_seventeen_news_weight"]
    eighteen = report["recommendation_eighteen_slip_portfolio"]
    twenty = report["recommendation_twenty_backfill_and_midday"]
    twenty_five = report["recommendation_twenty_five_claims_and_ledger"]
    if seventeen.get("status") == "measured":
        news_line = "News weight decision: %s." % _esc(
            seventeen["decision"])
    else:
        news_line = "News weight: %s." % _esc(seventeen.get("missing"))
    cards = [
        ("Learning dataset",
         "The learning dataset holds %s rows. The excluded share, "
         "which is the share of rows set aside as disputed, void, or "
         "unsettled, is %s. Leakage faults found: %s."
         % (_esc(quality["total_rows"]),
            _esc(quality["excluded_share"]),
            _esc(fourteen["leakage_faults"]))),
        ("Identity matching and stale odds",
         "Identity matching: %s. A fuzzy match and an old price both "
         "widen the uncertainty that ranking must respect."
         % _esc(sixteen["identity_accuracy"]["status"])),
        ("Previews and news weight", news_line),
        ("Slip portfolio",
         "Slip pairs over the seventy percent leg sharing cap: %s. "
         "Each such pair must be labelled as nested, because two "
         "slips that share most of their legs are not two different "
         "slips." % _esc(len(eighteen["slip_overlap"]["over_cap"]))),
        ("Backfill and midday",
         "Backfill records: %s. Alerts: %s. The midday rule is to "
         "drop only on information and to flag on price."
         % (_esc(len(twenty["backfill_records"])),
            _esc(len(twenty["alerts"])))),
        ("Claims and ledger",
         "Ledger entries checked: %s. Faults: %s. Signing the ledger "
         "needs a key held outside the repository by the owner."
         % (_esc(twenty_five["ledger_sequence"]["entries"]),
            _esc(len(twenty_five["ledger_sequence"]["faults"])))),
    ]
    card_html = "\n".join(
        '<section class="card"><h2>%s</h2><p>%s</p></section>'
        % (_esc(title), body) for title, body in cards)
    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Learning integrity report</title>
<style>
body{margin:0;font-family:system-ui,-apple-system,sans-serif;
background:#000;color:#fff;line-height:1.55}
header{padding:2rem 1.25rem 1rem;max-width:64rem;margin:0 auto}
h1{margin:0 0 .5rem;font-size:1.9rem}
.accent{color:#2E96FF}
main{max-width:64rem;margin:0 auto;padding:0 1.25rem 2.5rem;
display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(16rem,1fr))}
.card{background:#111;border:1px solid #2E96FF;border-radius:.75rem;
padding:1rem 1.25rem}
.card h2{margin:0 0 .5rem;font-size:1.1rem;color:#2E96FF}
.card p{margin:0}
.summary{max-width:64rem;margin:0 auto;padding:0 1.25rem 1rem}
</style></head><body>
<header><h1>Learning integrity <span class="accent">report</span></h1>
<p>What the engine has measured about the quality of its own learning
data, and what is still missing, in plain words.</p></header>
<p class="summary">Every number below is measured from the scored run
folder. Where an input does not exist yet, the card names the exact
missing input instead of inventing a number.</p>
<main>
%s
</main></body></html>
""" % card_html


def write_report(run_dir, files_dir=None):
    """Write the report beside the scores and return its paths."""
    report = build_report(run_dir, files_dir=files_dir)
    json_path = os.path.join(str(run_dir), "learning_integrity.json")
    md_path = os.path.join(str(run_dir), "learning_integrity.md")
    html_path = os.path.join(str(run_dir), "learning_integrity.html")
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(render_markdown(report))
    with open(html_path, "w", encoding="utf-8") as handle:
        handle.write(render_html(report))
    return report, (json_path, md_path, html_path)


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    _report, _paths = write_report(target)
    print("Learning integrity report written to %s, %s, and %s."
          % _paths)
