"""Live Arbiter producer from one frozen GOAT run bucket.

Peter order 20 Dec 2026: Arbiter is live, not shadow. For every
future fixture it must choose the GOAT pick or the Oracle pick. It
never rejects both as No bet, never invents a third pick, and never
swaps to another market.

GOAT card: the verdict selection when present, else the story pick,
else the best evaluated family line. That is GOAT analysis pick for
every fixture, even when slip gates fail.

Oracle card: the imported Oracle run supplies its own pick and its
own evidence through oracle_evidence on the verdict row. Until that
faithful import supplies it, the fallback card in this module is a
copied producer card and is labelled plainly as not Oracle as
imported, with Oracle evidence named missing. The joining layer
never copies GOAT coverage, honesty, story, coherence, or audit
values onto the Oracle card, and no audit is forced supported.

Slips fill through the repository slip builder from the Arbiter
final picks only, under the approved slip rules, with no padding
and no run folder sorting.

Output: arbiter_record.json plus verdicts_arbiter.json. The second
file keeps the verdict shape slips and report already read, with an
arbiter stamp naming both engine picks and the chosen engine. The
Arbiter record chooses one engine pick for every fixture, but the
board verdict keeps its own gates. A no bet verdict stays no bet
with its reason, because a story pick behind a no bet gate is not a
board selection. A selection keeps the board slip eligibility and
gate labels the engine gates decided for that exact leg. The
Arbiter record eligibility is its own audit gate and is stamped
under its own name. It never overwrites board slip eligibility.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arbiter_card
import arbiter_live

WAT = timezone(timedelta(hours=1))


def _rows(data, key):
    if isinstance(data, dict):
        return data.get(key) or data.get("rows") or []
    return data or []


def _kickoff(row):
    value = row.get("kickoff_wat") or row.get("kickoff")
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    return parsed


def _prob(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 1:
        number /= 100.0
    return min(0.99, max(0.01, number))


def _banned(market, outcome):
    return arbiter_card.is_banned_leg(
        {"market_name": market or "", "specifier": "", "outcome": outcome or ""})


def candidates(row):
    out = []
    for family, item in (row.get("evaluated_families") or {}).items():
        if not isinstance(item, dict):
            continue
        line = item.get("best_line")
        if not isinstance(line, dict):
            continue
        market, outcome = line.get("market"), line.get("outcome")
        odds, prob = line.get("odds"), _prob(line.get("confidence") or line.get("raw_prob"))
        if not market or not outcome or not odds or not prob:
            continue
        if _banned(market, outcome):
            continue
        out.append({
            "family": family, "market": market,
            "specifier": str(line.get("specifier") or ""),
            "outcome": str(outcome), "odds": float(odds),
            "probability": prob,
            "combined_score": float(line.get("combined_score") or 0),
            "implied_prob": _prob(line.get("implied_prob")) or min(0.99, 1 / float(odds)),
            "reason": item.get("reason") or "",
        })
    return out


def _exact(candidate, offered):
    key = (candidate["market"], candidate["specifier"], candidate["outcome"])
    if key in offered:
        candidate = dict(candidate, odds=offered[key])
        return candidate
    # Story pick may omit specifier. Match exact market and outcome
    # only when one offered row carries that pair. Never guess a line.
    matches = [(spec, odds) for (market, spec, outcome), odds in offered.items()
               if market == candidate["market"] and outcome == candidate["outcome"]]
    if len(matches) == 1:
        return dict(candidate, specifier=matches[0][0], odds=matches[0][1])
    return None


def goat_pick(row, cands, offered):
    picks = []
    if row.get("market") and row.get("outcome") and row.get("odds"):
        picks.append({"family": row.get("market_family") or "goat",
                      "market": row["market"],
                      "specifier": str(row.get("specifier") or ""),
                      "outcome": str(row["outcome"]),
                      "odds": float(row["odds"]),
                      "probability": _prob(row.get("confidence")) or 0.5,
                      "combined_score": 100.0,
                      "implied_prob": _prob(row.get("implied_prob")) or min(0.99, 1 / float(row["odds"])),
                      "reason": row.get("decision_reason") or "GOAT final selection."})
    story = row.get("story_pick") or {}
    if story.get("market") and story.get("outcome") and story.get("odds"):
        picks.append({"family": story.get("family") or "story",
                      "market": story["market"], "specifier": "",
                      "outcome": str(story["outcome"]),
                      "odds": float(story["odds"]),
                      "probability": _prob(story.get("confidence")) or 0.5,
                      "combined_score": float(story.get("arbitration_score") or 0),
                      "implied_prob": min(0.99, 1 / float(story["odds"])),
                      "reason": "GOAT story pick %s." % (story.get("story") or "")})
    picks.extend(sorted(cands, key=lambda c: -c["combined_score"]))
    for pick in picks:
        exact = _exact(pick, offered)
        if exact:
            return exact
    return None


def oracle_pick(row, cands, offered):
    """Oracle stats-v1 ranking: story, central line, coherence, blend."""
    story_family = (row.get("story_pick") or {}).get("family")
    scored = []
    for cand in cands:
        exact = _exact(cand, offered)
        if not exact:
            continue
        fair = exact["implied_prob"]
        blend = 0.2 * exact["probability"] + 0.8 * fair
        # Central estimate: Oracle prefers a line near its central
        # chance, not the shortest price. 0.62 is the stats-v1 centre.
        line_distance = abs(blend - 0.62)
        coherence = 1 - min(1.0, abs(exact["probability"] - fair) * 2)
        story_bonus = 0.18 if exact["family"] == story_family else 0.0
        score = story_bonus + 0.45 * blend + 0.25 * coherence - 0.35 * line_distance
        scored.append((score, dict(exact, probability=min(0.99, max(0.01, blend)),
                                   oracle_score=round(score, 4),
                                   reason="Oracle story %s, central line distance %.3f, "
                                          "chance 20 percent model plus 80 percent fair price."
                                          % (exact["family"], line_distance))))
    if not scored:
        return None
    return max(scored, key=lambda item: item[0])[1]


def _raw_markets(event, cands):
    markets = []
    source = ((event.get("odds") or {}).get("markets")
              or event.get("listing_markets") or [])
    for market in source:
        outcomes = market.get("outcomes") or {}
        rows = []
        if isinstance(outcomes, dict):
            rows = [{"outcome": str(k), "odds": float(v)}
                    for k, v in outcomes.items()
                    if isinstance(v, (int, float)) and v > 1]
        elif isinstance(outcomes, list):
            rows = [{"outcome": str(o.get("outcome") or o.get("name")),
                     "odds": float(o["odds"])} for o in outcomes
                    if isinstance(o, dict) and isinstance(o.get("odds"), (int, float))
                    and o["odds"] > 1]
        if market.get("name") and rows:
            markets.append({"market_name": str(market["name"]),
                            "specifier": str(market.get("specifier") or ""),
                            "outcomes": rows})
    if markets:
        return markets
    # Slim bucket fallback: exact candidate legs only, named as such.
    by_market = {}
    for cand in cands:
        by_market.setdefault((cand["market"], cand["specifier"]), []).append(
            {"outcome": cand["outcome"], "odds": cand["odds"]})
    return [{"market_name": k[0], "specifier": k[1], "outcomes": v}
            for k, v in by_market.items()]


def _manifest(raw_markets, pick, cands):
    priced = {(c["market"], c["specifier"]) for c in cands}
    chosen = (pick["market"], pick["specifier"]) if pick else None
    rows = []
    for market in raw_markets:
        key = (market["market_name"], market["specifier"])
        if key == chosen:
            disposition, reason = "priced_selectable", "engine pick from this market"
        elif key in priced:
            disposition, reason = "priced_not_selected", "evaluated family, weaker fit"
        elif any(_banned(market["market_name"], o["outcome"])
                 for o in market["outcomes"]):
            disposition, reason = "record_only", "offered, not selected; banned direction never picked"
        else:
            disposition, reason = "market_unmodeled", "offered in bucket, no priced family line"
        rows.append({"market_name": key[0], "specifier": key[1],
                     "disposition": disposition, "reason": reason})
    return rows


def _coverage(row):
    """GOAT coverage from the GOAT verdict row only."""
    data = row.get("data_score_published") or row.get("data_score") or 50
    base = min(1.0, max(0.0, float(data) / 100.0))
    families = row.get("evaluated_families") or {}
    priced = sum(1 for v in families.values()
                 if isinstance(v, dict) and v.get("best_line"))
    return {
        "form": base,
        "markets": min(1.0, priced / 12.0) if families else 0.0,
        "xg": 1.0 if row.get("xg_present") else 0.0,
        "weather": 1.0 if row.get("weather_present") else 0.0,
        "elo": 1.0 if row.get("elo_present") else base / 2,
        "news": 1.0 if row.get("news_rows_verified") else 0.0,
    }


def _engine_evidence(row, engine):
    """Evidence supplied by that engine itself, never by the other.

    The faithful Oracle import lane supplies oracle_evidence from the
    imported Oracle run. Until it does, Oracle evidence is missing
    and named missing. The joining layer must not copy GOAT coverage,
    honesty, story, or audit values onto the Oracle card.
    """
    value = row.get("%s_evidence" % engine)
    return value if isinstance(value, dict) else {}


def _numeric_coverage(value):
    out = {}
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, bool):
                out[str(key)] = 1.0 if item else 0.0
            elif isinstance(item, (int, float)):
                out[str(key)] = min(1.0, max(0.0, float(item)))
            elif str(item).lower() in ("fresh", "present"):
                out[str(key)] = 1.0
            elif str(item).lower() == "proxy":
                out[str(key)] = 0.5
            elif str(item).lower() == "missing":
                out[str(key)] = 0.0
    return out


def _thin(row, event, coverage):
    if row.get("thin_data") or row.get("listing_only"):
        return True
    if row.get("stats_enriched") is False:
        return True
    if event is not None and not event.get("stats") and \
            not row.get("evaluated_families"):
        return True
    if coverage and sum(coverage.values()) / len(coverage) < 0.4:
        return True
    return False


def _odds_age(row, evidence, now_ts):
    for value in (evidence.get("odds_age_s"), row.get("odds_age_s")):
        if isinstance(value, (int, float)):
            return max(0.0, float(value))
    stamp = evidence.get("odds_retrieved_at") or row.get("odds_retrieved_at")
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    return max(0.0, now_ts - parsed.timestamp())


def _bound_audit(row, engine, pick, evidence):
    """Real audit of the exact leg, or an honest unverifiable stamp.

    A supported stamp is carried only when an audit record names the
    exact market, specifier, outcome, and odds of this pick. No audit
    is forced supported by the joining layer.
    """
    leg = {"market": pick["market"], "specifier": pick["specifier"],
           "outcome": pick["outcome"]}
    candidates = []
    supplied = evidence.get("audit")
    if isinstance(supplied, dict):
        candidates.append(supplied)
    if engine == "goat":
        verifier = row.get("goal_verifier") or {}
        for name in ("evidence_audit", "swap_target_audit"):
            audit = verifier.get(name)
            if isinstance(audit, dict):
                candidates.append(audit)
    for audit in candidates:
        key = audit.get("evidence_key") if isinstance(
            audit.get("evidence_key"), dict) else {}
        audited_leg = audit.get("leg") if isinstance(audit.get("leg"), dict) else {}
        market = (audited_leg.get("market") or audited_leg.get("market_name")
                  or key.get("market") or audit.get("audited_market"))
        specifier = (audited_leg.get("specifier") or key.get("specifier")
                     or audit.get("audited_specifier") or "")
        outcome = (audited_leg.get("outcome") or key.get("outcome")
                   or audit.get("audited_outcome"))
        odds = audit.get("odds") or key.get("odds") or audit.get("audited_odds")
        status = str(audit.get("accepted_verdict") or audit.get("verdict")
                     or audit.get("status") or "").upper()
        if (str(market or "") == pick["market"]
                and str(specifier or "") == pick["specifier"]
                and str(outcome or "") == pick["outcome"]
                and isinstance(odds, (int, float))
                and abs(float(odds) - float(pick["odds"])) < 1e-9
                and status in ("SUPPORTED", "WEAKLY_SUPPORTED",
                               "NOT_SUPPORTED", "UNVERIFIABLE")):
            ts = audit.get("ts") or audit.get("audited_at_ts")
            return {"status": status, "leg": leg, "odds": pick["odds"],
                    "ts": ts if isinstance(ts, (int, float)) else None,
                    "evidence_ids": list(audit.get("evidence_ids") or []),
                    "method": audit.get("method") or "engine_evidence_audit"}
    return {"status": "UNVERIFIABLE", "leg": leg, "odds": pick["odds"],
            "ts": None, "evidence_ids": [],
            "method": "no_bound_audit_for_exact_leg"}


def _card(engine, row, pick, packet, raw_markets, cands, now_ts, event=None):
    evidence = _engine_evidence(row, engine)
    supplied_coverage = _numeric_coverage(evidence.get("coverage"))
    if supplied_coverage:
        coverage = supplied_coverage
    elif engine == "goat":
        coverage = _coverage(row)
    else:
        coverage = {"oracle_evidence": 0.0}
    coverage_mean = sum(coverage.values()) / len(coverage) if coverage else 0.0
    thin = _thin(row, event, coverage if engine == "goat" else
                 _coverage(row))
    honesty = evidence.get("honesty_prior")
    if not isinstance(honesty, (int, float)):
        honesty = round(coverage_mean, 4) if engine == "goat" else None
    story_alignment = evidence.get("story_alignment")
    if not isinstance(story_alignment, (int, float)):
        story_alignment = (
            0.9 if pick["family"] == (row.get("story_pick") or {}).get("family")
            else 0.6) if engine == "goat" else None
    coherence = evidence.get("coherence")
    if not isinstance(coherence, (int, float)):
        coherence = max(0.0, 1 - abs(
            pick["probability"] - pick["implied_prob"]) * 2) \
            if engine == "goat" else None
    evidence_ids = [str(x) for x in (evidence.get("evidence_ids") or [])]
    if not evidence_ids and engine == "goat":
        evidence_ids = ["verdict:%s" % row["eventId"]]
    version = evidence.get("engine_version")
    copied = engine == "oracle" and not version
    if not version:
        version = ("goat-live-20261220" if engine == "goat"
                   else "copied-producer-not-oracle-import")
    rationale = pick.get("reason") or ""
    if len(str(rationale)) < 20:
        rationale = ("%s pick from the same frozen bucket, exact offered "
                     "leg, chosen by its own method." % engine)
    if copied:
        rationale = ("Copied producer card, not Oracle as imported. "
                     + str(rationale))
    if thin:
        rationale = (str(rationale) + " Thin data: no statistics "
                     "enrichment before ranking.")
    return {
        "engine": engine, "event_id": str(row["eventId"]),
        "bucket_hash": packet["bucket_hash"], "decision": "pick",
        "leg": {"market_name": pick["market"], "specifier": pick["specifier"],
                "outcome": pick["outcome"]},
        "odds": pick["odds"], "probability": pick["probability"],
        "rationale": str(rationale)[:500],
        "coverage": coverage,
        "gates": {"identity": True, "exact_leg": True, "not_banned": True},
        "market_manifest": _manifest(raw_markets, pick, cands),
        "core": {
            "engine_version": version,
            "odds_age_s": _odds_age(row, evidence, now_ts),
            "raw_probability": evidence.get("raw_probability")
                               if isinstance(evidence.get("raw_probability"),
                                             (int, float))
                               else pick["probability"],
            "fair_probability": pick["implied_prob"],
            "story_code": evidence.get("story_code") or pick["family"],
            "story_alignment": story_alignment,
            "coherence": coherence,
            "honesty_prior": honesty,
            "pick_stable": evidence.get("pick_stable")
                           if isinstance(evidence.get("pick_stable"), bool)
                           else None,
            "evidence_ids": evidence_ids,
            "audit": _bound_audit(row, engine, pick, evidence),
            "lower_bound_ev": evidence.get("lower_bound_ev")
                              if isinstance(evidence.get("lower_bound_ev"),
                                            (int, float))
                              else row.get("lb_ev") if engine == "goat"
                              else None,
            "slip_score": evidence.get("slip_score")
                          if isinstance(evidence.get("slip_score"),
                                        (int, float))
                          else row.get("combined_score")
                          or pick.get("combined_score")
                          if engine == "goat" else None,
            "tags": list(evidence.get("tags") or [])
                    + (["copied_producer_not_oracle_import"] if copied else []),
            "thin_data": thin,
            "data_tier": "thin" if thin else "full",
            "evidence_source": evidence.get("source") or (
                "goat_verdict" if engine == "goat" else "missing"),
        },
    }

def build(run_dir, now=None, future_only=True, checker=None):
    now = now or datetime.now(WAT)
    with open(os.path.join(run_dir, "verdicts.json"), encoding="utf-8") as fh:
        verdicts = json.load(fh)
    rows = _rows(verdicts, "verdicts")
    events = {}
    events_path = os.path.join(run_dir, "events.json")
    if os.path.exists(events_path):
        with open(events_path, encoding="utf-8") as fh:
            for event in _rows(json.load(fh), "events"):
                events[str(event.get("eventId"))] = event
    selected = []
    for row in rows:
        kickoff = _kickoff(row)
        if future_only and (kickoff is None or kickoff <= now):
            continue
        selected.append(row)
    selected.sort(key=lambda r: _kickoff(r) or now)
    fixtures, prepared = [], []
    for row in selected:
        cands = candidates(row)
        event = events.get(str(row["eventId"]), {})
        raw = _raw_markets(event, cands)
        if not raw:
            continue
        offered = {(m["market_name"], m["specifier"], o["outcome"]): o["odds"]
                   for m in raw for o in m["outcomes"]}
        goat = goat_pick(row, cands, offered)
        oracle = oracle_pick(row, cands, offered)
        if not goat and not oracle:
            continue
        # Must-pick contract: both cards carry a pick. If one engine
        # has no exact candidate, the other exact pick is mirrored as
        # that engine card only with an honest missing stamp in core
        # tags, so Arbiter still chooses one of the two cards and
        # never invents a third leg.
        goat_missing = goat is None
        oracle_missing = oracle is None
        goat = goat or dict(oracle, reason="GOAT exact candidate missing; Oracle exact pick stands for Arbiter choice.")
        oracle = oracle or dict(goat, reason="Oracle exact candidate missing; GOAT exact pick stands for Arbiter choice.")
        evidence_ids = ["verdict:%s" % row["eventId"]]
        for engine in ("goat", "oracle"):
            for item in (_engine_evidence(row, engine).get("evidence_ids")
                         or []):
                if str(item) not in evidence_ids:
                    evidence_ids.append(str(item))
        fixtures.append({
            "event_id": str(row["eventId"]),
            "kickoff": (_kickoff(row) or now).isoformat(),
            "home": row.get("home") or event.get("home") or "Home",
            "away": row.get("away") or event.get("away") or "Away",
            "evidence_ids": evidence_ids,
            "raw_markets": raw,
        })
        prepared.append((row, event, raw, cands, goat, oracle,
                         goat_missing, oracle_missing))
    if not fixtures:
        raise ValueError("no future fixture with an exact GOAT or Oracle pick")
    packet = arbiter_card.make_bucket_packet(fixtures, now.isoformat())
    goat_cards, oracle_cards = [], []
    for row, event, raw, cands, goat, oracle, goat_missing, oracle_missing in prepared:
        g = _card("goat", row, goat, packet, raw, cands, now.timestamp(),
                  event=event)
        o = _card("oracle", row, oracle, packet, raw, cands, now.timestamp(),
                  event=event)
        if goat_missing:
            g["core"]["honesty_prior"] = 0.1
            g["core"]["tags"] = list(g["core"].get("tags") or []) + [
                "goat_exact_candidate_missing"]
        if oracle_missing:
            o["core"]["honesty_prior"] = 0.1
            o["core"]["tags"] = list(o["core"].get("tags") or []) + [
                "oracle_exact_candidate_missing"]
        goat_cards.append(g)
        oracle_cards.append(o)
    bundle = {"packet": packet, "goat_cards": goat_cards,
              "oracle_cards": oracle_cards, "now_ts": now.timestamp(),
              "booking_ts": now.timestamp(),
              "board_id": "arbiter-live-%s" % now.strftime("%Y-%m-%d")}
    result = arbiter_live.run_live(bundle, checker=checker)
    result["future_fixtures"] = len(fixtures)
    result["generated_at_wat"] = now.isoformat()
    applied = apply_to_verdicts(result, rows)
    result["repository_slips"] = repository_slips(
        result, applied, now, run_dir=run_dir)
    result["slips_source"] = "repository_slip_builder"
    return result, rows, selected


def apply_to_verdicts(result, rows):
    by_id = {f["event_id"]: f for f in result["fixtures"]}
    out = []
    for row in rows:
        new = copy.deepcopy(row)
        fixture = by_id.get(str(row.get("eventId")))
        if fixture and fixture.get("final_pick"):
            final = fixture["final_pick"]
            record = fixture["record"]
            chosen_card = (fixture["goat_card"]
                           if final["chosen_engine"] == "goat"
                           else fixture["oracle_card"])
            # The Arbiter stamp always records the fact check and the
            # choice between the GOAT pick and the Oracle pick. The
            # record eligibility keeps its own name so it can never
            # be read as board slip eligibility.
            new["arbiter"] = {
                "mode": "live", "chosen_engine": final["chosen_engine"],
                "path": record.get("path"), "reason": record.get("reason"),
                "agreement": final.get("agreement"),
                "goat_pick": fixture["goat_card"].get("leg"),
                "oracle_pick": fixture["oracle_card"].get("leg"),
                "final_pick": {
                    "market": final["market"],
                    "specifier": final["specifier"],
                    "outcome": final["outcome"],
                    "odds": final["odds"],
                },
                "presentation": fixture.get("presentation"),
                "record_slip_eligible": bool(record.get("slip_eligible")),
                "gate_failures": record.get("gate_failures"),
            }
            new["arbiter_agreement"] = bool(final.get("agreement"))
            if row.get("verdict") == "SELECTION":
                if not new.get("data_tier"):
                    new["data_tier"] = (
                        "thin" if row.get("thin_data") else "full")
                same_leg = (
                    str(row.get("market") or "") == str(final["market"])
                    and str(row.get("specifier") or "")
                    == str(final["specifier"] or "")
                    and str(row.get("outcome") or "")
                    == str(final["outcome"]))
                if same_leg:
                    # The Arbiter chose the board selection itself.
                    # Every board field was decided for this exact
                    # leg, so keep the row exactly as written. The
                    # de-vigged implied chance, the push aware value,
                    # the thin data flag, the gate labels, and the
                    # slip eligibility must never be recomputed from
                    # the Arbiter card, whose coverage and audit
                    # fields answer a different question.
                    pass
                else:
                    new["market"] = final["market"]
                    new["specifier"] = final["specifier"]
                    new["outcome"] = final["outcome"]
                    new["odds"] = final["odds"]
                    new["confidence"] = round(
                        final["probability"] * 100, 1)
                    new["implied_prob"] = round(100 / final["odds"], 2)
                    new["ev_value"] = round(
                        (final["probability"] * final["odds"] - 1) * 100, 2)
                    # The Arbiter chose a different exact leg than
                    # the board selection. That leg has not passed
                    # the board gates, so eligibility is undecided
                    # and the slip builder must gate it itself. A
                    # stale true or false from the other leg must
                    # never carry across.
                    new["slip_eligible"] = None
                    new["slip_ineligible_reason"] = None
                    labels = list(new.get("gate_labels") or [])
                    if "arbiter_chosen_leg_regate" not in labels:
                        labels.append("arbiter_chosen_leg_regate")
                    new["gate_labels"] = labels
                audit_status = ((chosen_card.get("core") or {}).get("audit")
                                or {}).get("status")
                if audit_status and not same_leg:
                    verifier = dict(new.get("goal_verifier") or {})
                    verifier["evidence_audit"] = {
                        "verdict": audit_status,
                        "audited_market": final["market"],
                        "audited_specifier": final["specifier"],
                        "audited_outcome": final["outcome"],
                        "audited_odds": final["odds"],
                    }
                    new["goal_verifier"] = verifier
                new["no_bet_reason"] = None
                new["no_bet_reason_code"] = None
            # A no bet verdict keeps its verdict, its empty market
            # fields, its reason, its gate labels, and its slip
            # eligibility exactly as written. Only the Arbiter stamp
            # above is added, for the record and for scoring.
        out.append(new)
    # Future fixtures first, then started, each by kickoff.
    now = datetime.now(WAT)
    out.sort(key=lambda r: (0 if (_kickoff(r) or now) > now else 1,
                            _kickoff(r) or now))
    return out


def repository_slips(result, applied, now, run_dir=None):
    """Fill slips through the repository slip builder only.

    The pool is the Arbiter final picks and nothing else. Each final
    pick row carries the Arbiter stamp, the thin data flag, and the
    chosen engine audit verdict, so the repository builder applies
    the approved slip rules, fences thin and unsupported legs, ships
    short slips short, and never pads. There is no run folder sort
    and no hand built category fill in this path. A builder failure
    is named and fails closed with empty categories.
    """
    finals = [copy.deepcopy(row) for row in applied
              if isinstance(row.get("arbiter"), dict)
              and row.get("verdict") == "SELECTION"]
    try:
        import slip_builder
        cfg = slip_builder.load_config()
        events = enrichment = None
        if run_dir:
            for name, target in (("events.json", "events"),
                                 ("enrichment_v2.json", "enrichment")):
                path = os.path.join(run_dir, name)
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if target == "events":
                        events = loaded
                    else:
                        enrichment = loaded
        built = slip_builder.build_slips(
            finals, cfg=cfg, regen_time=now, events=events,
            enrichment=enrichment, run_dir=run_dir)
    except Exception as exc:
        return {"source": "repository_slip_builder",
                "pool": "arbiter_final_picks_only",
                "status": "failed_closed",
                "failure": "%s: %s" % (type(exc).__name__, exc),
                "categories": {}}
    categories = {}
    for name, info in built.items():
        legs = []
        for leg in info.get("legs") or []:
            legs.append({
                "event_id": str(leg.get("eventId")),
                "market": leg.get("market"),
                "specifier": leg.get("specifier") or "",
                "outcome": leg.get("outcome"),
                "odds": leg.get("odds"),
                "thin_data": bool(leg.get("thin_data")),
            })
        categories[name] = {
            "legs": legs,
            "empty_reason": info.get("empty_reason"),
            "notes": info.get("notes"),
        }
    return {"source": "repository_slip_builder",
            "pool": "arbiter_final_picks_only",
            "status": "built",
            "final_picks_in_pool": len(finals),
            "categories": categories}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--all-fixtures", action="store_true")
    args = parser.parse_args(argv)
    result, rows, selected = build(args.run_dir, future_only=not args.all_fixtures)
    record_path = os.path.join(args.run_dir, "arbiter_record.json")
    verdicts_path = os.path.join(args.run_dir, "verdicts_arbiter.json")
    with open(record_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False)
    applied = apply_to_verdicts(result, rows)
    with open(verdicts_path, "w", encoding="utf-8") as fh:
        json.dump({"verdicts": applied}, fh, ensure_ascii=False)
    slips_path = os.path.join(args.run_dir, "slips_arbiter.json")
    with open(slips_path, "w", encoding="utf-8") as fh:
        json.dump(result.get("repository_slips") or {}, fh,
                  ensure_ascii=False)
    print(json.dumps({"mode": "live", "future_fixtures": result["future_fixtures"],
                      "chosen": result["summary"]["chosen"],
                      "producer_faults": result["summary"]["producer_faults"],
                      "agreements": result["summary"]["agreements"],
                      "booking_allowed": result["booking_allowed"],
                      "record": record_path, "verdicts": verdicts_path}, indent=1))
    return 0 if result["summary"]["producer_faults"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
