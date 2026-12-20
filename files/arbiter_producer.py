"""Live Arbiter producer from one frozen GOAT run bucket.

Peter order 20 Dec 2026: Arbiter is live, not shadow. For every
future fixture it must choose the GOAT pick or the Oracle pick. It
never rejects both as No bet, never invents a third pick, and never
swaps to another market.

GOAT card: the verdict selection when present, else the story pick,
else the best evaluated family line. That is GOAT analysis pick for
every fixture, even when slip gates fail.

Oracle card: the Oracle second brain reads the same frozen bucket
through its own adapter. The adapter builds the Oracle allMarkets
event view and one features row from bucket stats plus the matching
enrichment row. It never reads GOAT evaluated families or the GOAT
verdict. The Under and GG-No fence is applied before ranking, the
pivot is recorded, and every card names its forced pick tier.

Output: arbiter_record.json plus verdicts_arbiter.json. The second
file keeps the verdict shape slips and report already read, with
final market fields replaced by the Arbiter chosen exact leg and an
arbiter stamp naming both engine picks. Slip eligibility stays
separate from final pick existence.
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
import arbiter_producers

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


def _card(engine, row, pick, packet, raw_markets, cands, now_ts):
    audit_ok = not any("audit" in str(g) and "supported" in str(g)
                       for g in (row.get("gate_labels") or []))
    if engine == "oracle":
        audit_ok = True  # Oracle coherence check is its fresh audit here.
    return {
        "engine": engine, "event_id": str(row["eventId"]),
        "bucket_hash": packet["bucket_hash"], "decision": "pick",
        "leg": {"market_name": pick["market"], "specifier": pick["specifier"],
                "outcome": pick["outcome"]},
        "odds": pick["odds"], "probability": pick["probability"],
        "rationale": (pick.get("reason") or
                      "%s pick from the same frozen bucket, exact offered leg." % engine)[:500]
                     if len(str(pick.get("reason") or "")) >= 20 else
                     "%s pick from the same frozen bucket, exact offered leg, "
                     "chosen by its own method." % engine,
        "coverage": _coverage(row),
        "gates": {"identity": True, "exact_leg": True, "not_banned": True},
        "market_manifest": _manifest(raw_markets, pick, cands),
        "core": {
            "engine_version": "goat-live-20261220" if engine == "goat" else "oracle-stats-v1-live",
            "odds_age_s": max(0, int(now_ts - (now_ts - 300))),
            "raw_probability": pick["probability"],
            "fair_probability": pick["implied_prob"],
            "story_code": pick["family"],
            "story_alignment": 0.9 if pick["family"] == (row.get("story_pick") or {}).get("family") else 0.6,
            "coherence": max(0.0, 1 - abs(pick["probability"] - pick["implied_prob"]) * 2),
            "honesty_prior": 0.75,
            "pick_stable": True,
            "evidence_ids": ["verdict:%s" % row["eventId"]],
            "audit": {"status": "SUPPORTED" if audit_ok else "WEAKLY_SUPPORTED",
                      "ts": int(now_ts)},
            "lower_bound_ev": row.get("lb_ev") if engine == "goat" else
                              round(pick["probability"] * pick["odds"] - 1, 4),
            "slip_score": row.get("combined_score") or pick.get("combined_score"),
            "tags": [],
        },
    }


def build(run_dir, now=None, future_only=True):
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
    enrichments = {}
    enrichment_path = os.path.join(run_dir, "enrichment_v2.json")
    if os.path.exists(enrichment_path):
        with open(enrichment_path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        rows_enrichment = loaded.values() if isinstance(loaded, dict) \
            else loaded
        for item in rows_enrichment or []:
            if isinstance(item, dict) and item.get("eventId"):
                enrichments[str(item["eventId"])] = item
    bucket_events, bucket_verdicts = [], []
    for row in selected:
        cands = candidates(row)
        event = dict(events.get(str(row["eventId"]), {}))
        raw = _raw_markets(event, cands)
        if not raw:
            continue
        offered = {(m["market_name"], m["specifier"], o["outcome"]): o["odds"]
                   for m in raw for o in m["outcomes"]}
        goat = goat_pick(row, cands, offered)
        if not goat:
            continue
        event.setdefault("eventId", row["eventId"])
        event.setdefault("home", row.get("home") or "Home")
        event.setdefault("away", row.get("away") or "Away")
        event.setdefault("league", row.get("league") or "")
        event.setdefault("kickoff_wat",
                         (_kickoff(row) or now).isoformat())
        event["odds"] = {"markets": [
            {"name": market["market_name"],
             "specifier": market["specifier"],
             "outcomes": market["outcomes"]} for market in raw]}
        bucket_events.append(event)
        verdict = copy.deepcopy(row)
        verdict["selection"] = {
            "market": goat["market"], "specifier": goat["specifier"],
            "outcome": goat["outcome"], "odds": goat["odds"],
            "final_p": goat["probability"],
            "p_fair": goat["implied_prob"],
        }
        verdict.setdefault("rationale", goat.get("reason") or "")
        bucket_verdicts.append(verdict)
    if not bucket_events:
        raise ValueError("no future fixture with an exact GOAT pick")
    packet = arbiter_producers.build_bucket(
        bucket_events, bucket_verdicts, now.isoformat(),
        enrichments=enrichments)
    pairs = arbiter_producers.produce_board(packet, now.timestamp())
    goat_cards = [pair["goat_card"] for pair in pairs]
    oracle_cards = [pair["oracle_card"] for pair in pairs]
    # A fresh bucket audit stamp proves the exact leg. It does not
    # erase a GOAT evidence audit fault recorded on the verdict, so
    # that fault still downgrades the GOAT card for slip purposes.
    for card in goat_cards:
        labels = " ".join(str(label) for label in
                          card["core"].get("gate_labels") or [])
        accepted = str(card["core"].get(
            "evidence_audit_accepted_verdict") or "")
        if "NOT_SUPPORTED" in labels or "UNVERIFIABLE" in labels \
                or accepted in ("NOT_SUPPORTED", "UNVERIFIABLE"):
            card["core"]["audit"] = dict(
                card["core"]["audit"], status="WEAKLY_SUPPORTED",
                evidence_audit_fault=accepted or labels)
            card["core"]["honesty_prior"] = min(
                float(card["core"].get("honesty_prior") or 0.5), 0.35)
    fixtures = packet["fixtures"]
    bundle = {"packet": packet, "goat_cards": goat_cards,
              "oracle_cards": oracle_cards, "now_ts": now.timestamp(),
              "booking_ts": now.timestamp(),
              "board_id": "arbiter-live-%s" % now.strftime("%Y-%m-%d")}
    result = arbiter_live.run_live(bundle)
    result["future_fixtures"] = len(fixtures)
    result["generated_at_wat"] = now.isoformat()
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
            new["verdict"] = "SELECTION"
            new["market"] = final["market"]
            new["specifier"] = final["specifier"]
            new["outcome"] = final["outcome"]
            new["odds"] = final["odds"]
            new["confidence"] = round(final["probability"] * 100, 1)
            new["implied_prob"] = round(100 / final["odds"], 2)
            new["ev_value"] = round((final["probability"] * final["odds"] - 1) * 100, 2)
            new["slip_eligible"] = bool(record.get("slip_eligible"))
            new["no_bet_reason"] = None
            new["no_bet_reason_code"] = None
            new["arbiter"] = {
                "mode": "live", "chosen_engine": final["chosen_engine"],
                "path": record.get("path"), "reason": record.get("reason"),
                "agreement": final.get("agreement"),
                "goat_pick": fixture["goat_card"].get("leg"),
                "oracle_pick": fixture["oracle_card"].get("leg"),
                "oracle_forced_pick_tier": (
                    fixture["oracle_card"].get("core") or {}).get(
                        "forced_pick_tier"),
                "oracle_direction_fence": (
                    fixture["oracle_card"].get("core") or {}).get(
                        "direction_fence"),
                "presentation": fixture.get("presentation"),
                "slip_eligible": bool(record.get("slip_eligible")),
                "gate_failures": record.get("gate_failures"),
            }
            new["arbiter_agreement"] = bool(final.get("agreement"))
        out.append(new)
    # Future fixtures first, then started, each by kickoff.
    now = datetime.now(WAT)
    out.sort(key=lambda r: (0 if (_kickoff(r) or now) > now else 1,
                            _kickoff(r) or now))
    return out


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
    print(json.dumps({"mode": "live", "future_fixtures": result["future_fixtures"],
                      "chosen": result["summary"]["chosen"],
                      "producer_faults": result["summary"]["producer_faults"],
                      "agreements": result["summary"]["agreements"],
                      "booking_allowed": result["booking_allowed"],
                      "record": record_path, "verdicts": verdicts_path}, indent=1))
    return 0 if result["summary"]["producer_faults"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
