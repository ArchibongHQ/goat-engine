"""Real Arbiter card producers from one frozen bucket.

Peter doctrine, 20 Dec 2026: Arbiter live must pick the GOAT pick or
the Oracle pick. It must never reject both, never invent a pick and
never swap to another market. These producers make that possible:
for every fixture in the bucket they always emit one GOAT pick card
and one Oracle pick card, both read from the same frozen packet.
No producer here emits a no_bet card. If a card cannot be built
honestly from the bucket, the producer raises and names the fault.
It does not fill the gap with a made up leg.

GOAT card: the analysis pick from the verdict record, always, even
when the verdict carries a no_bet label or the pick is not slip
eligible. Slip eligibility is recorded in the core block. It never
turns the analysis pick into No bet.

Oracle card: the Oracle stats-v1 method, reimplemented over the
bucket only. Venue split scoring rates become expected goals for
each team, one Dixon-Coles type score grid prices the offered
markets, story scores arbitrate, the line is picked by distance
from the central estimate, and the final chance is 20 percent model
plus 80 percent fair price. It never reads the GOAT verdict, so it
stays a second read of the same data, not a copy of the first.

Both engines obey the standing fence: never Under, never GG-No.
When the best read is a banned direction, the producer pivots to an
offered allowed leg for the dominant team and records the pivot.

Fresh audit stamp: SUPPORTED only when the exact leg, the exact
odds and the cited evidence are re-derived from the bucket at stamp
time. A stale or mismatched stamp is named as such. It is never
silently treated as supported.

Pure standard library plus the sibling card contract. No network,
no booking, no stakes, no secrets carried across.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import datetime, timezone

import arbiter_card
import oracle_producer_adapter as oracle_adapter

SCHEMA = "arbiter-producers-v1"
GOAT_VERSION = "goat-verdict-producer-v1"
ORACLE_VERSION = "oracle-stats-v1-second-brain-v2"
AUDIT_MAX_AGE_S = 4 * 3600
SECRET_KEY = re.compile(r"(?i)(secret|token|password|api[_-]?key|cookie|credential|auth)")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


class ProducerError(ValueError):
    """Raised with the fault named. Never a silent fallback pick."""


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------

def _is_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _clip(value, lo=0.01, hi=0.99):
    return max(lo, min(hi, float(value)))


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)


def _sha(obj) -> str:
    return hashlib.sha256(_canonical(obj).encode("utf-8")).hexdigest()


def _strip_secrets(obj, depth=0):
    if depth > 6:
        return None
    if isinstance(obj, dict):
        return {str(k): _strip_secrets(v, depth + 1) for k, v in obj.items()
                if not SECRET_KEY.search(str(k))}
    if isinstance(obj, list):
        return [_strip_secrets(v, depth + 1) for v in obj[:200]]
    if isinstance(obj, str):
        return obj[:1000]
    if _is_number(obj) or isinstance(obj, bool) or obj is None:
        return obj
    return str(obj)[:200]


def _bounded_stats(raw):
    """Keep only small plain data. The bucket must stay streamable."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, value in list(raw.items())[:80]:
        if SECRET_KEY.search(str(key)):
            continue
        if _is_number(value) or isinstance(value, bool):
            out[str(key)] = value
        elif isinstance(value, str) and len(value) <= 120:
            out[str(key)] = value
        elif isinstance(value, dict):
            inner = {}
            for k2, v2 in list(value.items())[:40]:
                if SECRET_KEY.search(str(k2)):
                    continue
                if _is_number(v2) or isinstance(v2, bool):
                    inner[str(k2)] = v2
                elif isinstance(v2, str) and len(v2) <= 120:
                    inner[str(k2)] = v2
                elif isinstance(v2, dict):
                    inner[str(k2)] = {
                        str(k3): v3 for k3, v3 in list(v2.items())[:20]
                        if (_is_number(v3) or isinstance(v3, bool))
                        and not SECRET_KEY.search(str(k3))}
            if inner:
                out[str(key)] = inner
    return out


def _probability(value):
    """Accept 0.62 or 62.0. Return a chance in (0, 1) or None."""
    if not _is_number(value):
        return None
    p = float(value)
    if p > 1.0:
        p = p / 100.0
    if 0.0 < p < 1.0:
        return p
    return None


def _leg(market_name, specifier, outcome):
    return {"market_name": market_name, "specifier": specifier or "",
            "outcome": outcome}


def _core_leg(leg):
    return {"market": leg["market_name"], "market_name": leg["market_name"],
            "specifier": leg["specifier"], "outcome": leg["outcome"]}


def is_banned(leg) -> bool:
    return arbiter_card.is_banned_leg(leg)


# ------------------------------------------------------------------
# Bucket builder: events plus verdicts, streamed, slim, frozen
# ------------------------------------------------------------------

_VERDICT_KEYS = (
    "eventId", "event_id", "selection", "analysis_pick", "pick", "legs",
    "evaluated_not_selected", "market", "outcome", "specifier", "line",
    "odds", "confidence", "probability", "final_p", "story", "story_scores",
    "central", "pivoted", "pivot_record", "pivot_from", "no_bet",
    "no_bet_reason_code", "no_bet_reason", "slip_eligible", "rationale",
    "reason", "evidence", "findings", "coverage", "one_engine",
    "market_manifest", "published_score", "lower_bound_ev", "ev",
    "odds_age_s", "evidence_ids", "engine_version", "tags",
    "gate_labels", "evidence_audit_accepted_verdict",
)


def _slim_verdict(verdict):
    out = {}
    for key in _VERDICT_KEYS:
        if key in verdict:
            out[key] = _strip_secrets(copy.deepcopy(verdict[key]))
    if isinstance(out.get("legs"), list):
        out["legs"] = out["legs"][:20]
    if isinstance(out.get("evaluated_not_selected"), list):
        out["evaluated_not_selected"] = out["evaluated_not_selected"][:40]
    one = out.get("one_engine")
    if isinstance(one, dict):
        keep = ("version", "central", "story", "story_scores", "coverage",
                "blend", "pivot", "published_score", "slip_eligible",
                "line_distance_from_central", "market_manifest")
        out["one_engine"] = {k: one[k] for k in keep if k in one}
    manifest = out.get("market_manifest")
    if isinstance(manifest, dict):
        out["market_manifest"] = {
            k: manifest[k] for k in
            ("raw_markets", "raw_outcomes", "counts", "sha256", "problems")
            if k in manifest}
    return out


def _event_id(record):
    return str(record.get("eventId") or record.get("event_id") or "")


def _kickoff(event):
    for key in ("kickoff", "kickoff_wat", "kickoff_utc", "start_time",
                "estimateStartTime"):
        value = event.get(key)
        if value:
            return value
    return None


def _normalise_markets(event):
    """Every raw market, merged by exact name plus specifier.

    Markets with no usable outcome are named in invalid_markets.
    They are never dropped in silence and never given made up odds.
    """
    raw = None
    odds_block = event.get("odds")
    if isinstance(odds_block, dict):
        raw = odds_block.get("markets")
    if raw is None:
        raw = event.get("markets") or event.get("raw_markets") or []
    merged = {}
    order = []
    invalid = []
    for market in raw or []:
        if not isinstance(market, dict):
            invalid.append({"market_name": "", "specifier": "",
                            "reason": "market_row_not_object"})
            continue
        name = str(market.get("name") or market.get("market_name")
                   or market.get("market") or "").strip()
        specifier = market.get("specifier")
        specifier = "" if specifier is None else str(specifier).strip()
        outcomes_raw = market.get("outcomes") or {}
        pairs = []
        if isinstance(outcomes_raw, dict):
            pairs = list(outcomes_raw.items())
        elif isinstance(outcomes_raw, list):
            for row in outcomes_raw:
                if isinstance(row, dict):
                    pairs.append((row.get("desc") or row.get("name")
                                  or row.get("outcome"), row.get("odds")))
        outcomes = []
        bad = []
        for outcome, odds in pairs:
            outcome = str(outcome or "").strip()
            try:
                price = float(odds)
            except (TypeError, ValueError):
                price = None
            if not outcome or price is None or not math.isfinite(price) \
                    or price <= 1.0:
                bad.append(outcome or "?")
                continue
            outcomes.append({"outcome": outcome, "odds": price})
        if not name or not outcomes:
            invalid.append({"market_name": name, "specifier": specifier,
                            "reason": "no_usable_outcomes",
                            "invalid_outcomes": bad[:20]})
            continue
        key = (name, specifier)
        if key not in merged:
            merged[key] = {"market_name": name, "specifier": specifier,
                           "desc": str(market.get("desc") or "")[:160],
                           "status": market.get("status"),
                           "outcomes": [], "invalid_outcomes": [],
                           "duplicate_rows": 0}
            order.append(key)
        else:
            merged[key]["duplicate_rows"] += 1
        seen = {o["outcome"] for o in merged[key]["outcomes"]}
        for outcome in outcomes:
            if outcome["outcome"] not in seen:
                merged[key]["outcomes"].append(outcome)
                seen.add(outcome["outcome"])
        merged[key]["invalid_outcomes"].extend(bad[:20])
    return [merged[key] for key in order], invalid


def _evidence_records(event_id, fixture_parts, supplied):
    records = []
    seen = set()
    for kind, payload in fixture_parts:
        eid = "ev:%s:%s" % (event_id, kind)
        records.append({"id": eid, "kind": kind, "sha256": _sha(payload)})
        seen.add(eid)
    for item in supplied or []:
        if isinstance(item, dict):
            eid = str(item.get("id") or item.get("evidence_id") or "")
            kind = str(item.get("kind") or "supplied")[:60]
            payload = _strip_secrets(item)
        else:
            eid, kind, payload = str(item), "supplied", str(item)
        if eid and eid not in seen and not SECRET_KEY.search(eid):
            records.append({"id": eid, "kind": kind,
                            "sha256": _sha(payload)})
            seen.add(eid)
    return records


def build_bucket(events, verdicts, created_at, require_verdict=True,
                 enrichments=None):
    """Freeze one bucket from streamed events and verdict records.

    events and verdicts may be lists, mappings keyed by event id, or
    generators. Only slim fields are kept, so a huge events file can
    be streamed fixture by fixture. The packet is the arbiter_card
    bucket packet: both producers read this exact frozen data and
    the hash covers every fixture, market, stat and verdict kept.
    """
    if isinstance(verdicts, dict):
        verdict_rows = list(verdicts.values())
    else:
        verdict_rows = list(verdicts or [])
    if isinstance(enrichments, dict):
        enrichment_rows = list(enrichments.values())
    else:
        enrichment_rows = list(enrichments or [])
    enrichment_by_id = {}
    for row in enrichment_rows:
        if isinstance(row, dict) and _event_id(row):
            enrichment_by_id[_event_id(row)] = row
    verdict_by_id = {}
    for verdict in verdict_rows:
        if isinstance(verdict, dict) and _event_id(verdict):
            verdict_by_id[_event_id(verdict)] = _slim_verdict(verdict)
    fixtures = []
    skipped = []
    seen = set()
    for event in events or []:
        if not isinstance(event, dict):
            raise ProducerError("event row is not an object")
        event_id = _event_id(event)
        if not event_id:
            raise ProducerError("event missing Sportradar eventId")
        if event_id in seen:
            raise ProducerError("duplicate eventId in bucket: %s" % event_id)
        seen.add(event_id)
        verdict = verdict_by_id.get(event_id)
        if verdict is None:
            if require_verdict:
                raise ProducerError(
                    "no GOAT verdict for event %s, bucket not built"
                    % event_id)
            skipped.append(event_id)
            continue
        home = str(event.get("home") or "").strip()
        away = str(event.get("away") or "").strip()
        kickoff = _kickoff(event)
        if not home or not away or not kickoff:
            raise ProducerError(
                "event %s missing home, away or kickoff" % event_id)
        markets, invalid = _normalise_markets(event)
        if not markets:
            raise ProducerError(
                "event %s has no usable raw markets" % event_id)
        stats = _bounded_stats(event.get("stats") or event.get("feats")
                               or event.get("features") or {})
        statscoverage = _bounded_stats(event.get("statscoverage") or {})
        oracle_features = oracle_adapter.oracle_features_row(
            event, enrichment_by_id.get(event_id))
        supplied = list(event.get("evidence_ids") or []) \
            + list(verdict.get("evidence_ids") or [])
        if isinstance(event.get("evidence"), list):
            supplied.extend(event["evidence"][:40])
        evidence = _evidence_records(
            event_id,
            [("identity", [event_id, home, away, str(kickoff)]),
             ("markets", markets), ("stats", stats),
             ("oracle_features", oracle_features),
             ("verdict", verdict)],
            supplied)
        fixtures.append({
            "event_id": event_id, "home": home, "away": away,
            "kickoff": kickoff,
            "league": str(event.get("league")
                          or event.get("competition") or "")[:160],
            "raw_markets": markets, "invalid_markets": invalid,
            "stats": stats, "statscoverage": statscoverage,
            "oracle_features": oracle_features,
            "verdict": verdict,
            "evidence": evidence,
            "evidence_ids": [row["id"] for row in evidence],
        })
    if not fixtures:
        raise ProducerError("bucket needs at least one fixture")
    packet = arbiter_card.make_bucket_packet(fixtures, str(created_at))
    packet["producer_schema"] = SCHEMA
    packet["producer_meta"] = {
        "fixtures": len(fixtures), "skipped_event_ids": skipped,
        "must_pick_one": True, "reject_both_allowed": False,
    }
    return packet


def _fixture(packet, event_id):
    arbiter_card.verify_bucket_packet(packet)
    for fixture in packet["fixtures"]:
        if str(fixture["event_id"]) == str(event_id):
            return fixture
    raise ProducerError("event %s is not in the frozen bucket" % event_id)


def _raw_odds(fixture, leg):
    for market in fixture["raw_markets"]:
        if (market["market_name"], market["specifier"]) != (
                leg["market_name"], leg["specifier"]):
            continue
        for outcome in market["outcomes"]:
            if outcome["outcome"] == leg["outcome"]:
                return outcome["odds"]
    return None


def _fair_probability(fixture, leg):
    if "double chance" in leg["market_name"].lower():
        # Double Chance outcomes overlap, so implied prices must not
        # be normalised across them. Derive the fair chance from the
        # de-vigged 1X2 market in the same bucket when it is offered.
        for market in fixture["raw_markets"]:
            if market["market_name"].strip().lower() not in (
                    "1x2", "match winner"):
                continue
            implied = {o["outcome"].strip().lower(): 1.0 / o["odds"]
                       for o in market["outcomes"]}
            total = sum(implied.values())
            if total <= 0:
                continue
            fair = {k: v / total for k, v in implied.items()}
            outcome = leg["outcome"].strip().lower()
            combos = {"1x": ("home", "draw"),
                      "home or draw": ("home", "draw"),
                      "12": ("home", "away"),
                      "home or away": ("home", "away"),
                      "x2": ("draw", "away"),
                      "draw or away": ("draw", "away")}
            if outcome in combos and all(
                    part in fair for part in combos[outcome]):
                return sum(fair[part] for part in combos[outcome])
        raw = _raw_odds(fixture, leg)
        return min(0.99, 1.0 / raw) if raw else None
    for market in fixture["raw_markets"]:
        if (market["market_name"], market["specifier"]) != (
                leg["market_name"], leg["specifier"]):
            continue
        implied = {o["outcome"]: 1.0 / o["odds"]
                   for o in market["outcomes"]}
        total = sum(implied.values())
        if leg["outcome"] in implied and total > 0:
            return implied[leg["outcome"]] / total
    return None


def _all_legs(fixture):
    for market in fixture["raw_markets"]:
        for outcome in market["outcomes"]:
            yield _leg(market["market_name"], market["specifier"],
                       outcome["outcome"]), outcome["odds"]


# ------------------------------------------------------------------
# Fresh audit stamp
# ------------------------------------------------------------------

def _rederive(packet, fixture, leg, odds, evidence_ids):
    """Check the stamp claim against bucket evidence. List faults."""
    faults = []
    if not isinstance(leg, dict):
        return ["leg_missing"]
    exact = _leg(str(leg.get("market_name") or leg.get("market") or ""),
                 str(leg.get("specifier") or ""),
                 str(leg.get("outcome") or ""))
    raw_odds = _raw_odds(fixture, exact)
    if raw_odds is None:
        faults.append("leg_not_in_bucket")
    elif not _is_number(odds) or abs(float(odds) - raw_odds) > 1e-9:
        faults.append("odds_mismatch")
    if is_banned(exact):
        faults.append("banned_direction")
    known = set(fixture.get("evidence_ids") or [])
    cited = set(evidence_ids or [])
    if not cited:
        faults.append("evidence_missing")
    elif not cited <= known:
        faults.append("evidence_not_in_bucket")
    return faults


def fresh_audit_stamp(packet, event_id, leg, odds, evidence_ids, now_ts):
    """Stamp SUPPORTED only when re-derived from bucket evidence now."""
    fixture = _fixture(packet, event_id)
    faults = _rederive(packet, fixture, leg, odds, evidence_ids)
    exact = _leg(str(leg.get("market_name") or leg.get("market") or ""),
                 str(leg.get("specifier") or ""),
                 str(leg.get("outcome") or ""))
    return {
        "status": "SUPPORTED" if not faults else "MISMATCH",
        "faults": faults,
        "leg": _core_leg(exact),
        "odds": odds,
        "ts": now_ts,
        "bucket_hash": packet["bucket_hash"],
        "evidence_ids": sorted(set(evidence_ids or [])),
        "method": "rederived_from_bucket_evidence",
    }


def verify_audit_stamp(packet, event_id, card, now_ts,
                       max_age_s=AUDIT_MAX_AGE_S):
    """Name a stamp SUPPORTED, STALE, MISMATCH or UNSUPPORTED.

    A stamp is supported only when it is fresh, its exact leg and
    odds match the card and the bucket, and its evidence is in the
    bucket. Anything else is named, never silently supported.
    """
    fixture = _fixture(packet, event_id)
    audit = (card or {}).get("core", {}).get("audit") \
        if isinstance((card or {}).get("core"), dict) else None
    if audit is None:
        audit = (card or {}).get("audit")
    if not isinstance(audit, dict):
        return {"status": "UNSUPPORTED", "reasons": ["audit_missing"]}
    reasons = []
    ts = audit.get("ts")
    age = None
    if not _is_number(ts) or not _is_number(now_ts):
        reasons.append("audit_time_missing")
    else:
        age = float(now_ts) - float(ts)
        if age < 0:
            reasons.append("audit_time_in_future")
        elif age > max_age_s:
            reasons.append("audit_stale")
    if audit.get("bucket_hash") not in (None, packet["bucket_hash"]):
        reasons.append("bucket_hash_mismatch")
    card_leg = (card or {}).get("leg") or {}
    audit_leg = audit.get("leg") or {}
    card_key = (card_leg.get("market_name") or card_leg.get("market"),
                card_leg.get("specifier") or "", card_leg.get("outcome"))
    audit_key = (audit_leg.get("market_name") or audit_leg.get("market"),
                 audit_leg.get("specifier") or "", audit_leg.get("outcome"))
    if card_key != audit_key:
        reasons.append("audit_leg_mismatch")
    if _is_number((card or {}).get("odds")) and _is_number(audit.get("odds")) \
            and abs(float(card["odds"]) - float(audit["odds"])) > 1e-9:
        reasons.append("audit_odds_mismatch")
    reasons.extend(_rederive(packet, fixture, audit_leg,
                             audit.get("odds"),
                             audit.get("evidence_ids")))
    if audit.get("status") != "SUPPORTED":
        reasons.append("audit_status_not_supported")
    reasons = sorted(set(reasons))
    if not reasons:
        status = "SUPPORTED"
    elif reasons == ["audit_stale"] or "audit_stale" in reasons and \
            all(r in ("audit_stale",) for r in reasons):
        status = "STALE"
    elif "audit_stale" in reasons:
        status = "STALE"
    elif any("mismatch" in r or "not_in_bucket" in r for r in reasons):
        status = "MISMATCH"
    else:
        status = "UNSUPPORTED"
    return {"status": status, "reasons": reasons, "age_s": age,
            "leg": audit.get("leg"), "odds": audit.get("odds"),
            "ts": ts, "bucket_hash": packet["bucket_hash"]}


# ------------------------------------------------------------------
# Shared card building
# ------------------------------------------------------------------

def _manifest(fixture, selected_leg, priced_keys, engine_label):
    rows = []
    for market in fixture["raw_markets"]:
        key = (market["market_name"], market["specifier"])
        legs = [_leg(key[0], key[1], o["outcome"])
                for o in market["outcomes"]]
        if key == (selected_leg["market_name"],
                   selected_leg["specifier"]):
            disposition = "priced_selectable"
            reason = "%s selected this exact market from the bucket" \
                % engine_label
        elif all(is_banned(leg) for leg in legs):
            disposition = "banned_direction"
            reason = "never Under or GG-No, pivot instead"
        elif key in priced_keys:
            disposition = "priced_not_selected"
            reason = "%s priced this market and did not select it" \
                % engine_label
        else:
            disposition = "market_unmodeled"
            reason = "%s did not price this market from bucket data" \
                % engine_label
        if market.get("invalid_outcomes"):
            reason += "; invalid outcomes named: %s" % ", ".join(
                market["invalid_outcomes"][:5])
        if market.get("duplicate_rows"):
            reason += "; duplicate raw rows merged: %d" \
                % market["duplicate_rows"]
        rows.append({"market_name": key[0], "specifier": key[1],
                     "disposition": disposition, "reason": reason})
    return rows


def _odds_age_s(packet, now_ts, fallback=None):
    if _is_number(fallback):
        return max(0.0, float(fallback))
    created = packet.get("created_at")
    try:
        parsed = datetime.fromisoformat(
            str(created).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return max(0.0, float(now_ts) - parsed.timestamp())
    except (TypeError, ValueError):
        return None


def _finish_card(packet, fixture, engine, version, leg, probability,
                 rationale, coverage, manifest, core, now_ts,
                 pivot_from=None):
    odds = _raw_odds(fixture, leg)
    if odds is None:
        raise ProducerError(
            "%s leg is not an exact offered leg in the bucket: %s"
            % (engine, leg))
    if is_banned(leg):
        raise ProducerError(
            "%s leg is a banned direction, pivot required: %s"
            % (engine, leg))
    evidence_ids = core.get("evidence_ids") or []
    stamp = fresh_audit_stamp(packet, fixture["event_id"], leg, odds,
                              evidence_ids, now_ts)
    if stamp["status"] != "SUPPORTED":
        raise ProducerError(
            "%s audit could not be re-derived from the bucket: %s"
            % (engine, ", ".join(stamp["faults"])))
    if core.get("odds_age_s") is None:
        raise ProducerError(
            "%s odds age is unknown for event %s. Bucket created_at "
            "must be an ISO time or the verdict must carry odds_age_s."
            % (engine, fixture["event_id"]))
    rationale = rationale.replace("\u2014", ", ").replace("\u2013", "-")
    core = dict(core)
    core.update({
        "engine_version": version,
        "audit": stamp,
        "odds_age_s": core.get("odds_age_s"),
        "fair_probability": _fair_probability(fixture, leg),
        "invalid_markets": fixture.get("invalid_markets") or [],
        "must_pick_one": True,
        "reject_both_allowed": False,
    })
    if pivot_from is not None:
        core["pivot_record"] = (
            "Banned direction %s %s %s pivoted to offered allowed leg "
            "%s %s %s." % (pivot_from["market_name"],
                           pivot_from["specifier"],
                           pivot_from["outcome"], leg["market_name"],
                           leg["specifier"], leg["outcome"]))
    card = {
        "schema": arbiter_card.SCHEMA,
        "engine": engine,
        "event_id": str(fixture["event_id"]),
        "bucket_hash": packet["bucket_hash"],
        "decision": "pick",
        "leg": leg,
        "odds": odds,
        "probability": _clip(probability),
        "rationale": rationale.strip(),
        "coverage": coverage,
        "gates": {
            "exact_leg_in_bucket": True,
            "allowed_direction": True,
            "fresh_audit_rederived": True,
            "manifest_complete": True,
            "probability_present": True,
        },
        "market_manifest": manifest,
        "no_bet_reason": None,
        "pivot_from": pivot_from,
        "core": core,
    }
    # Validate against the card contract. The clean copy is checked,
    # the full card with its core block is what producers return.
    arbiter_card.validate_card(card, packet, engine)
    return card


def _dominant_side(fixture, verdict=None, lambdas=None):
    if lambdas:
        return "home" if lambdas[0] >= lambdas[1] else "away"
    central = {}
    if isinstance(verdict, dict):
        central = verdict.get("central") or (
            (verdict.get("one_engine") or {}).get("central") or {})
    mu_home, mu_away = central.get("mu_home"), central.get("mu_away")
    if _is_number(mu_home) and _is_number(mu_away):
        return "home" if mu_home >= mu_away else "away"
    fair = {}
    for leg, odds in _all_legs(fixture):
        if leg["market_name"].strip().lower() in ("1x2", "match winner"):
            fair[leg["outcome"].strip().lower()] = \
                _fair_probability(fixture, leg) or 0.0
    if fair:
        return "home" if fair.get("home", 0) >= fair.get("away", 0) \
            else "away"
    return "home"


def _pivot_leg(fixture, dominant):
    """Best offered allowed leg for the dominant team, else best
    allowed leg by fair chance. Only legs in the bucket qualify."""
    side_words = ("home", "1") if dominant == "home" else ("away", "2")
    ranked = []
    for leg, odds in _all_legs(fixture):
        if is_banned(leg):
            continue
        market = leg["market_name"].lower()
        outcome = leg["outcome"].lower()
        fair = _fair_probability(fixture, leg) or 0.0
        tier = 5
        if any(w in market for w in ("handicap",)) and \
                outcome.startswith(side_words):
            tier = 0
        elif "draw no bet" in market and outcome.startswith(side_words):
            tier = 1
        elif "double chance" in market and (
                outcome in ("1x", "home or draw") if dominant == "home"
                else outcome in ("x2", "draw or away")):
            tier = 2
        elif market.strip() in ("1x2", "match winner") and \
                outcome.startswith(side_words):
            tier = 3
        elif outcome.startswith("over") or outcome in ("yes", "gg"):
            tier = 4
        ranked.append((tier, -fair, leg["market_name"],
                       leg["specifier"], leg["outcome"], leg))
    if not ranked:
        raise ProducerError(
            "no offered allowed leg to pivot to for event %s"
            % fixture["event_id"])
    ranked.sort(key=lambda row: row[:5])
    return ranked[0][5]


# ------------------------------------------------------------------
# GOAT producer: verdict analysis pick, always
# ------------------------------------------------------------------

_MARKET_ALIASES = {
    "btts": ("GG/NG", "BTTS", "Both Teams To Score"),
    "gg/ng": ("GG/NG", "BTTS", "Both Teams To Score"),
    "both teams to score": ("Both Teams To Score", "GG/NG", "BTTS"),
    "ah": ("Handicap", "Asian Handicap"),
    "asian handicap": ("Handicap", "Asian Handicap"),
    "corners": ("Corners - Over/Under", "Corners"),
    "over/under": ("Over/Under",),
    "1x2": ("1X2",),
}


def _line_numbers(text):
    return [float(x) for x in _NUMBER.findall(str(text or ""))]


def _resolve_goat_leg(fixture, pick):
    """Resolve the verdict pick to one exact bucket leg or raise.

    Aliases and outcome labels such as Over 2.5 are resolved only
    when exactly one offered leg fits. Ambiguous or missing means
    the producer stops and names it. It never swaps markets.
    """
    market = str(pick.get("market_name") or pick.get("market") or "").strip()
    outcome = str(pick.get("outcome") or "").strip()
    specifier = pick.get("specifier")
    specifier = None if specifier is None else str(specifier).strip()
    if not market or not outcome:
        raise ProducerError("GOAT verdict pick missing market or outcome")
    names = _MARKET_ALIASES.get(market.lower(), (market,))
    line = pick.get("line")
    line = float(line) if _is_number(line) else None
    outcome_numbers = _line_numbers(outcome)
    candidates = []
    for leg, odds in _all_legs(fixture):
        if leg["market_name"] not in names:
            continue
        if specifier not in (None, "") and leg["specifier"] != specifier:
            # A derived specifier may differ in shape. Keep the leg
            # only when its specifier carries the same line number.
            spec_numbers = _line_numbers(leg["specifier"])
            wanted = _line_numbers(specifier)
            if not wanted or not any(abs(a - b) < 1e-9
                                     for a in spec_numbers
                                     for b in wanted):
                continue
        raw_outcome = leg["outcome"]
        if raw_outcome == outcome:
            score = 0
        elif outcome.lower().startswith(raw_outcome.lower()) and \
                raw_outcome.lower() in ("over", "under", "home", "away"):
            score = 1
        elif outcome.lower() in ("gg", "gg yes", "btts yes") and \
                raw_outcome.lower() in ("yes", "gg"):
            score = 1
        elif outcome.lower() in ("ng", "gg no", "btts no") and \
                raw_outcome.lower() in ("no", "ng"):
            score = 1
        elif outcome == fixture["home"] and raw_outcome.lower() == "home":
            score = 1
        elif outcome == fixture["away"] and raw_outcome.lower() == "away":
            score = 1
        else:
            continue
        if line is not None or outcome_numbers:
            wanted_line = line if line is not None else outcome_numbers[-1]
            spec_numbers = _line_numbers(leg["specifier"])
            if spec_numbers and not any(
                    abs(abs(n) - abs(wanted_line)) < 1e-9
                    for n in spec_numbers):
                continue
        candidates.append((score, leg))
    if not candidates:
        raise ProducerError(
            "GOAT analysis pick %s %s is not an exact offered leg in "
            "the bucket for event %s. Producer stops, no swap."
            % (market, outcome, fixture["event_id"]))
    best_score = min(score for score, _ in candidates)
    best = [leg for score, leg in candidates if score == best_score]
    unique = {(leg["market_name"], leg["specifier"], leg["outcome"]): leg
              for leg in best}
    if len(unique) != 1:
        raise ProducerError(
            "GOAT analysis pick %s %s matches %d bucket legs for event "
            "%s. Producer stops, no guess."
            % (market, outcome, len(unique), fixture["event_id"]))
    return next(iter(unique.values()))


def _goat_pick_record(verdict):
    for key in ("selection", "analysis_pick", "pick"):
        if isinstance(verdict.get(key), dict) and verdict[key]:
            return verdict[key]
    if verdict.get("market") and verdict.get("outcome"):
        return {k: verdict.get(k) for k in
                ("market", "outcome", "specifier", "line", "odds",
                 "final_p", "probability", "confidence", "p_stats",
                 "p_fair", "ev", "eligible")}
    legs = verdict.get("legs") or []
    if legs and isinstance(legs[0], dict):
        return legs[0]
    raise ProducerError(
        "GOAT verdict carries no analysis pick. Arbiter live cannot "
        "use a no_bet label as the GOAT card.")


def _coverage_from_verdict(verdict, fixture):
    one = verdict.get("one_engine") or {}
    coverage = one.get("coverage") or verdict.get("coverage") or {}
    out = {}
    if isinstance(coverage, dict):
        present = coverage.get("present")
        if isinstance(present, dict):
            out = {str(k): 1.0 if v else 0.0 for k, v in present.items()}
        else:
            for key, value in coverage.items():
                if isinstance(value, bool):
                    out[str(key)] = 1.0 if value else 0.0
                elif _is_number(value):
                    out[str(key)] = max(0.0, min(1.0, float(value)))
                elif str(value).lower() in ("fresh", "present"):
                    out[str(key)] = 1.0
                elif str(value).lower() == "proxy":
                    out[str(key)] = 0.5
                elif str(value).lower() == "missing":
                    out[str(key)] = 0.0
    if not out:
        stats = fixture.get("stats") or {}
        out = {"stats": 1.0 if stats else 0.0, "markets": 1.0,
               "verdict": 1.0}
    return out


def produce_goat_card(packet, event_id, now_ts):
    """GOAT pick card from the verdict in the frozen bucket."""
    fixture = _fixture(packet, event_id)
    verdict = fixture.get("verdict") or {}
    pick = _goat_pick_record(verdict)
    leg = _resolve_goat_leg(fixture, pick)
    pivot_from = None
    if is_banned(leg):
        pivot_from = leg
        leg = _pivot_leg(fixture, _dominant_side(fixture, verdict))
    probability = None
    for source in (pick.get("final_p"), pick.get("probability"),
                   verdict.get("final_p"), verdict.get("probability"),
                   pick.get("confidence"), verdict.get("confidence")):
        probability = _probability(source)
        if probability is not None:
            break
    fair = _fair_probability(fixture, leg)
    probability_source = "verdict"
    if probability is None:
        if fair is None:
            raise ProducerError("GOAT pick has no probability and no "
                                "fair price in the bucket")
        probability = fair
        probability_source = "bucket_fair_fallback_named"
    if pivot_from is not None and fair is not None:
        # The banned leg chance does not transfer to the pivot leg.
        probability = fair
        probability_source = "pivot_leg_fair_price"
    coverage = _coverage_from_verdict(verdict, fixture)
    coverage_frac = sum(coverage.values()) / len(coverage) if coverage else 0
    story = verdict.get("story") or (verdict.get("one_engine") or {}).get(
        "story")
    story_scores = verdict.get("story_scores") or (
        verdict.get("one_engine") or {}).get("story_scores") or {}
    story_alignment = 0.5
    if isinstance(story_scores, dict) and story in story_scores:
        entry = story_scores[story]
        value = entry.get("score") if isinstance(entry, dict) else entry
        if _is_number(value):
            story_alignment = max(0.0, min(1.0, float(value)))
    rationale_parts = []
    for key in ("rationale", "reason", "evidence"):
        value = verdict.get(key)
        if isinstance(value, str) and value.strip():
            rationale_parts.append(value.strip())
    findings = verdict.get("findings")
    if isinstance(findings, list):
        rationale_parts.extend(str(f) for f in findings[:3] if f)
    label_bits = []
    if verdict.get("no_bet"):
        label_bits.append("the verdict label said No bet (%s)"
                          % (verdict.get("no_bet_reason_code")
                             or verdict.get("no_bet_reason") or "unlabelled"))
    slip_eligible = verdict.get("slip_eligible")
    if slip_eligible is None:
        slip_eligible = (verdict.get("one_engine") or {}).get(
            "slip_eligible")
    if slip_eligible is False:
        label_bits.append("the pick is not slip eligible")
    base = ("GOAT analysis pick for %s v %s is %s %s %s from the "
            "frozen bucket." % (fixture["home"], fixture["away"],
                                leg["market_name"], leg["specifier"],
                                leg["outcome"]))
    if story:
        base += " Story: %s." % story
    if label_bits:
        base += (" Arbiter still takes the analysis pick even though "
                 + " and ".join(label_bits) + ".")
    if pivot_from is not None:
        base += (" The first read was a banned direction, so it pivoted "
                 "to this offered allowed leg and the pivot is recorded.")
    rationale = " ".join([base] + rationale_parts)[:1500]
    priced_keys = set()
    for row in (verdict.get("legs") or []) + \
            (verdict.get("evaluated_not_selected") or []):
        if isinstance(row, dict):
            try:
                priced = _resolve_goat_leg(fixture, row)
            except ProducerError:
                continue
            priced_keys.add((priced["market_name"], priced["specifier"]))
    manifest = _manifest(fixture, leg, priced_keys, "GOAT")
    event_key = str(fixture["event_id"])
    evidence_ids = ["ev:%s:verdict" % event_key,
                    "ev:%s:markets" % event_key,
                    "ev:%s:stats" % event_key]
    published = verdict.get("published_score") or (
        verdict.get("one_engine") or {}).get("published_score") or {}
    slip_score = published.get("score") if isinstance(published, dict) \
        else None
    raw_probability = _probability(pick.get("p_stats")) or probability
    core = {
        "odds_age_s": _odds_age_s(packet, now_ts,
                                  verdict.get("odds_age_s")),
        "raw_probability": _clip(raw_probability),
        "story_code": story or "goat_analysis",
        "story_alignment": story_alignment,
        "coherence": story_alignment,
        "honesty_prior": round(max(0.05, min(0.95, coverage_frac)), 4),
        "pick_stable": True,
        "evidence_ids": evidence_ids,
        "lower_bound_ev": verdict.get("lower_bound_ev")
        if _is_number(verdict.get("lower_bound_ev"))
        else pick.get("ev") if _is_number(pick.get("ev")) else None,
        "slip_score": slip_score if _is_number(slip_score) else None,
        "tags": verdict.get("tags") or [],
        "analysis_pick_always": True,
        "no_bet_label": bool(verdict.get("no_bet")),
        "no_bet_reason_code": verdict.get("no_bet_reason_code"),
        "slip_eligible": slip_eligible,
        "probability_source": probability_source,
        "verdict_odds": pick.get("odds"),
        "central": verdict.get("central") or (
            verdict.get("one_engine") or {}).get("central"),
        "market_manifest_summary": verdict.get("market_manifest"),
        "gate_labels": verdict.get("gate_labels") or [],
        "evidence_audit_accepted_verdict":
            verdict.get("evidence_audit_accepted_verdict"),
    }
    ev = pick.get("ev")
    if _is_number(ev):
        core["ev_pct"] = float(ev) * 100.0 if abs(float(ev)) <= 1.5 \
            else float(ev)
    return _finish_card(packet, fixture, "goat", GOAT_VERSION, leg,
                        probability, rationale, coverage, manifest,
                        core, now_ts, pivot_from=pivot_from)


# ------------------------------------------------------------------
# Oracle producer: stats-v1 grid over the bucket only
# ------------------------------------------------------------------

def _stat(stats, *paths):
    for path in paths:
        node = stats
        ok = True
        for part in path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                ok = False
                break
        if ok and _is_number(node):
            return float(node)
    return None


def _lambdas_from_stats(stats):
    """Venue split rates to expected goals, shrunk to league mean."""
    league_home = _stat(stats, "league_home_goals", "league.home_goals",
                        "league_avg_home") or 1.45
    league_away = _stat(stats, "league_away_goals", "league.away_goals",
                        "league_avg_away") or 1.15
    mu_home = _stat(stats, "mu_home", "lambda_home", "expected_goals_home",
                    "central.mu_home", "home.expected_goals")
    mu_away = _stat(stats, "mu_away", "lambda_away", "expected_goals_away",
                    "central.mu_away", "away.expected_goals")
    if mu_home and mu_away:
        return (max(0.05, mu_home), max(0.05, mu_away),
                "bucket_expected_goals")
    home_for = _stat(stats, "home.goals_for_home", "home.home_goals_for",
                     "home.xg_for_home", "home.goals_for", "home.xg_for",
                     "home_goals_for", "home_xg_for")
    away_against = _stat(stats, "away.goals_against_away",
                         "away.away_goals_against", "away.xg_against_away",
                         "away.goals_against", "away.xg_against",
                         "away_goals_against", "away_xg_against")
    away_for = _stat(stats, "away.goals_for_away", "away.away_goals_for",
                     "away.xg_for_away", "away.goals_for", "away.xg_for",
                     "away_goals_for", "away_xg_for")
    home_against = _stat(stats, "home.goals_against_home",
                         "home.home_goals_against", "home.xg_against_home",
                         "home.goals_against", "home.xg_against",
                         "home_goals_against", "home_xg_against")
    if None in (home_for, away_against, away_for, home_against):
        return None
    # Attack against defence, then shrink a quarter to league mean.
    raw_home = 0.5 * (home_for + away_against)
    raw_away = 0.5 * (away_for + home_against)
    mu_home = 0.75 * raw_home + 0.25 * league_home
    mu_away = 0.75 * raw_away + 0.25 * league_away
    return (max(0.05, mu_home), max(0.05, mu_away),
            "venue_split_rates_shrunk_to_league")


def _poisson(mu, k):
    return math.exp(-mu) * mu ** k / math.factorial(k)


def _grid(mu_home, mu_away, size=11, rho=-0.08):
    """Dixon-Coles type grid, stats-v1 shape."""
    grid = []
    total = 0.0
    for home in range(size):
        row = []
        for away in range(size):
            p = _poisson(mu_home, home) * _poisson(mu_away, away)
            if home == 0 and away == 0:
                p *= max(0.0, 1.0 - mu_home * mu_away * rho)
            elif home == 0 and away == 1:
                p *= max(0.0, 1.0 + mu_home * rho)
            elif home == 1 and away == 0:
                p *= max(0.0, 1.0 + mu_away * rho)
            elif home == 1 and away == 1:
                p *= max(0.0, 1.0 - rho)
            row.append(p)
            total += p
        grid.append(row)
    return [[p / total for p in row] for row in grid]


def _grid_p(grid, predicate):
    return sum(p for h, row in enumerate(grid)
               for a, p in enumerate(row) if predicate(h, a))


def _lambdas_from_markets(fixture):
    """Fallback when bucket stats carry no scoring rates.

    Fit expected goals to the de-vigged 1X2 and totals prices in the
    bucket by a small deterministic grid search. Named as a market
    implied fallback on the card, never dressed as stats.
    """
    targets = {}
    for leg, odds in _all_legs(fixture):
        market = leg["market_name"].lower()
        outcome = leg["outcome"].lower()
        fair = _fair_probability(fixture, leg)
        if fair is None:
            continue
        if market.strip() in ("1x2", "match winner") and outcome in (
                "home", "draw", "away"):
            targets[outcome] = fair
        if "over/under" in market and outcome == "over":
            numbers = _line_numbers(leg["specifier"])
            if numbers and abs(numbers[-1] - 2.5) < 1e-9:
                targets["over_2_5"] = fair
    if not targets:
        return (1.45, 1.15, "league_prior_no_stats_no_market_fit")
    best = None
    step = 0.1
    mu_home = 0.3
    while mu_home <= 3.51:
        mu_away = 0.3
        while mu_away <= 3.51:
            grid = _grid(mu_home, mu_away, size=9)
            model = {
                "home": _grid_p(grid, lambda h, a: h > a),
                "draw": _grid_p(grid, lambda h, a: h == a),
                "away": _grid_p(grid, lambda h, a: h < a),
                "over_2_5": _grid_p(grid, lambda h, a: h + a > 2.5),
            }
            error = sum((model[k] - v) ** 2 for k, v in targets.items())
            if best is None or error < best[0]:
                best = (error, mu_home, mu_away)
            mu_away += step
        mu_home += step
    return (round(best[1], 3), round(best[2], 3),
            "market_implied_fallback_named")


def _line_from(leg):
    numbers = _line_numbers(leg["specifier"]) or \
        _line_numbers(leg["outcome"])
    return numbers[-1] if numbers else None


def _price_leg(grid, pricing_fixture, leg, mu_home, mu_away):
    """Model chance for one offered leg, or None when unmodeled.

    Push aware where the line can push: the returned chance is the
    outright win chance, matching the card contract.
    """
    market = leg["market_name"].lower()
    outcome = leg["outcome"].lower().strip()
    line = _line_from(leg)
    if market.strip() in ("1x2", "match winner"):
        pred = {"home": lambda h, a: h > a, "draw": lambda h, a: h == a,
                "away": lambda h, a: h < a}.get(outcome)
        return _grid_p(grid, pred) if pred else None
    if "double chance" in market:
        pred = {"1x": lambda h, a: h >= a,
                "home or draw": lambda h, a: h >= a,
                "12": lambda h, a: h != a,
                "home or away": lambda h, a: h != a,
                "x2": lambda h, a: h <= a,
                "draw or away": lambda h, a: h <= a}.get(outcome)
        return _grid_p(grid, pred) if pred else None
    if "draw no bet" in market:
        if outcome == "home":
            return _grid_p(grid, lambda h, a: h > a)
        if outcome == "away":
            return _grid_p(grid, lambda h, a: h < a)
        return None
    if any(w in market for w in ("both teams to score", "btts", "gg/ng")):
        if outcome in ("yes", "gg"):
            return _grid_p(grid, lambda h, a: h > 0 and a > 0)
        if outcome in ("no", "ng"):
            return _grid_p(grid, lambda h, a: h == 0 or a == 0)
        return None
    if "clean sheet" in market:
        if "home" in outcome:
            return _grid_p(grid, lambda h, a: a == 0)
        if "away" in outcome:
            return _grid_p(grid, lambda h, a: h == 0)
        if outcome == "yes":
            return None
        return None
    if "handicap" in market and line is not None:
        # Specifier hcp is the home handicap. Away outcome flips it.
        if outcome.startswith("home"):
            return _grid_p(grid, lambda h, a: h + line > a)
        if outcome.startswith("away"):
            return _grid_p(grid, lambda h, a: a - line > h)
        if outcome == "draw":
            return _grid_p(grid, lambda h, a: h + line == a)
        return None
    if "corner" in market:
        stats = fixture.get("stats") or {}
        home_c = _stat(stats, "home.corners_for", "home_corners_for")
        away_c = _stat(stats, "away.corners_for", "away_corners_for")
        if home_c is None or away_c is None or line is None:
            return None
        mu = max(0.1, home_c + away_c)
        if outcome.startswith("over"):
            return 1.0 - sum(_poisson(mu, k)
                             for k in range(int(math.floor(line)) + 1))
        if outcome.startswith("under"):
            return sum(_poisson(mu, k)
                       for k in range(int(math.floor(line)) + 1))
        return None
    if "half" in market and "over" in outcome and line is not None:
        # First half carries about 45 percent of expected goals.
        share = 0.45 if ("1st" in market or "first" in market) else 0.55
        mu = (mu_home + mu_away) * share
        return 1.0 - sum(_poisson(mu, k)
                         for k in range(int(math.floor(line)) + 1))
    if ("over/under" in market or "total goals" in market) \
            and line is not None:
        team = None
        if "home" in market:
            team = 0
        elif "away" in market:
            team = 1
        if outcome.startswith("over"):
            if team == 0:
                return _grid_p(grid, lambda h, a: h > line)
            if team == 1:
                return _grid_p(grid, lambda h, a: a > line)
            return _grid_p(grid, lambda h, a: h + a > line)
        if outcome.startswith("under"):
            if team == 0:
                return _grid_p(grid, lambda h, a: h < line)
            if team == 1:
                return _grid_p(grid, lambda h, a: a < line)
            return _grid_p(grid, lambda h, a: h + a < line)
        return None
    if "goal bounds" in market or "number of goals" in market:
        label = outcome.split()[0] if outcome.split() else ""
        try:
            if "-" in label:
                lo_s, hi_s = label.split("-", 1)
                lo, hi = int(lo_s), int(hi_s)
                return _grid_p(grid, lambda h, a: lo <= h + a <= hi)
            count = int(label.rstrip("+"))
        except ValueError:
            return None
        if label.endswith("+"):
            return _grid_p(grid, lambda h, a: h + a >= count)
        return _grid_p(grid, lambda h, a: h + a == count)
    if "odd/even" in market or "odd or even" in market:
        if outcome == "odd":
            return _grid_p(grid, lambda h, a: (h + a) % 2 == 1)
        if outcome == "even":
            return _grid_p(grid, lambda h, a: (h + a) % 2 == 0)
    return None


def _story_scores(grid, mu_home, mu_away):
    scores = {
        "home_dominant": _grid_p(grid, lambda h, a: h > a),
        "away_dominant": _grid_p(grid, lambda h, a: a > h),
        "goals_high": _grid_p(grid, lambda h, a: h + a > 2.5),
        "goals_low": _grid_p(grid, lambda h, a: h + a < 2.5),
        "both_score": _grid_p(grid, lambda h, a: h > 0 and a > 0),
        "home_clean_sheet": _grid_p(grid, lambda h, a: a == 0),
        "away_clean_sheet": _grid_p(grid, lambda h, a: h == 0),
        "drawish": _grid_p(grid, lambda h, a: h == a),
        "home_scores": _grid_p(grid, lambda h, a: h > 0),
        "away_scores": _grid_p(grid, lambda h, a: a > 0),
        "home_scores_twice": _grid_p(grid, lambda h, a: h >= 2),
        "away_scores_twice": _grid_p(grid, lambda h, a: a >= 2),
    }
    return {k: round(v, 6) for k, v in scores.items()}


def _story_alignment(leg, scores, dominant):
    market = leg["market_name"].lower()
    outcome = leg["outcome"].lower()
    if outcome.startswith("over"):
        return scores["goals_high"]
    if outcome.startswith("under"):
        return scores["goals_low"]
    if outcome in ("yes", "gg"):
        return scores["both_score"]
    if outcome in ("no", "ng"):
        return 1.0 - scores["both_score"]
    if outcome.startswith("home") or outcome in ("1x", "home or draw"):
        return scores["home_dominant"]
    if outcome.startswith("away") or outcome in ("x2", "draw or away"):
        return scores["away_dominant"]
    if outcome == "draw":
        return scores["drawish"]
    if "clean sheet" in market:
        return scores["home_clean_sheet"] if "home" in outcome \
            else scores["away_clean_sheet"]
    return scores["%s_dominant" % dominant]


def produce_oracle_card(packet, event_id, now_ts):
    """Oracle pick card from bucket stats and raw markets only."""
    fixture = _fixture(packet, event_id)
    oracle_event = oracle_adapter.build_oracle_event(fixture)
    features = fixture.get("oracle_features") or {}
    stats = dict(fixture.get("stats") or {})
    for key, value in features.items():
        if key not in ("schema", "eventId", "source", "missing"):
            stats[key] = value
    found = _lambdas_from_stats(stats)
    if found is None:
        mu_home, mu_away, lambda_source = _lambdas_from_markets(fixture)
    else:
        mu_home, mu_away, lambda_source = found
    grid = _grid(mu_home, mu_away)
    pricing_fixture = dict(fixture, stats=stats)
    scores = _story_scores(grid, mu_home, mu_away)
    story = max(scores, key=lambda k: scores[k])
    dominant = "home" if mu_home >= mu_away else "away"
    mu_total = mu_home + mu_away
    adapter_legs = []
    for market in oracle_event["odds"]["allMarkets"]:
        for outcome in market["outcomes"]:
            adapter_legs.append((_leg(market["market_name"],
                                      market["specifier"],
                                      outcome["outcome"]),
                                 outcome["odds"]))
    allowed_legs, banned_legs = oracle_adapter.fence_partition(
        adapter_legs, is_banned)
    candidates = []
    priced_keys = set()
    for leg, odds in allowed_legs:
        model_p = _price_leg(grid, pricing_fixture, leg, mu_home, mu_away)
        if model_p is None:
            continue
        priced_keys.add((leg["market_name"], leg["specifier"]))
        fair = _fair_probability(fixture, leg)
        if fair is None:
            continue
        final_p = _clip(0.20 * model_p + 0.80 * fair)
        edge = final_p - fair
        alignment = _story_alignment(leg, scores, dominant)
        line = _line_from(leg)
        distance = 0.0
        if line is not None and outcome_is_total(leg):
            distance = abs(mu_total - line)
        elif line is not None and "handicap" in leg["market_name"].lower():
            distance = abs((mu_home - mu_away) + line)
        score = (0.55 * final_p + 0.25 * alignment
                 + 0.20 * max(0.0, min(1.0, edge / 0.10))
                 - 0.03 * min(distance, 3.0))
        candidates.append({
            "leg": leg, "odds": odds, "model_p": model_p, "fair": fair,
            "final_p": final_p, "edge": edge, "alignment": alignment,
            "distance": distance, "score": score,
            "banned": False,
        })
    # Banned legs are priced only as diagnostic evidence for the
    # pivot record. They were fenced out before ranking and never
    # enter the candidate pool above.
    banned_reads = []
    for leg, odds in banned_legs:
        model_p = _price_leg(grid, pricing_fixture, leg, mu_home, mu_away)
        fair = _fair_probability(fixture, leg)
        if model_p is None or fair is None:
            continue
        final_p = _clip(0.20 * model_p + 0.80 * fair)
        alignment = _story_alignment(leg, scores, dominant)
        banned_reads.append({
            "leg": leg, "score": 0.55 * final_p + 0.25 * alignment})
    allowed = candidates
    if not allowed:
        # No priced allowed leg. Pivot to the best offered allowed
        # leg at fair price rather than emit No bet or invent a leg.
        leg = _pivot_leg(fixture, dominant)
        fair = _fair_probability(fixture, leg) or 0.5
        chosen = {"leg": leg, "odds": _raw_odds(fixture, leg),
                  "model_p": fair, "fair": fair, "final_p": _clip(fair),
                  "edge": 0.0, "alignment": scores[story],
                  "distance": 0.0, "score": 0.0, "banned": False}
        pivot_from = None
        if banned_reads:
            pivot_from = max(banned_reads,
                             key=lambda c: c["score"])["leg"]
    else:
        allowed.sort(key=lambda c: (-c["score"], c["leg"]["market_name"],
                                    c["leg"]["specifier"],
                                    c["leg"]["outcome"]))
        chosen = allowed[0]
        pivot_from = None
        if banned_reads:
            best_banned = max(banned_reads, key=lambda c: c["score"])
            if best_banned["score"] > chosen["score"] + 0.02:
                pivot_from = best_banned["leg"]
                pivot = _pivot_leg(fixture, dominant)
                match = [c for c in allowed if c["leg"] == pivot]
                if match:
                    chosen = match[0]
                else:
                    fair = _fair_probability(fixture, pivot) or 0.5
                    chosen = {"leg": pivot,
                              "odds": _raw_odds(fixture, pivot),
                              "model_p": fair, "fair": fair,
                              "final_p": _clip(fair), "edge": 0.0,
                              "alignment": scores[story], "distance": 0.0,
                              "score": 0.0, "banned": False}
    leg = chosen["leg"]
    tier = oracle_adapter.forced_pick_tier(lambda_source, len(allowed))
    if chosen.get("score") == 0.0 and pivot_from is not None:
        tier = oracle_adapter.forced_pick_tier(lambda_source, 0)
    priced_fraction = (len(priced_keys)
                       / max(1, len(fixture["raw_markets"])))
    stats_present = 1.0 if lambda_source != \
        "market_implied_fallback_named" and \
        lambda_source != "league_prior_no_stats_no_market_fit" else 0.0
    coverage = {
        "stats_rates": stats_present,
        "markets_priced": round(priced_fraction, 4),
        "markets_offered": 1.0,
        "grid": 1.0,
        "features_row": 1.0 if features else 0.0,
        "enrichment": 1.0 if features.get("enrichment_present") else 0.0,
    }
    coverage_frac = sum(coverage.values()) / len(coverage)
    rationale = (
        "Oracle stats-v1 read for %s v %s: expected goals %.2f home "
        "and %.2f away from %s. Top story is %s. The grid prices %s "
        "%s %s, line distance from the central estimate %.2f, and the "
        "final chance blends 20 percent model with 80 percent fair "
        "price." % (fixture["home"], fixture["away"], mu_home, mu_away,
                    lambda_source.replace("_", " "), story.replace("_", " "),
                    leg["market_name"], leg["specifier"], leg["outcome"],
                    chosen["distance"]))
    rationale += " Forced pick tier: %s" % tier["label"]
    rationale += (" The Under and GG-No fence was applied before "
                  "ranking, so banned legs never entered the ranked "
                  "pool.")
    if pivot_from is not None:
        rationale += (" The strongest grid read was a banned direction, "
                      "so it pivoted to this offered allowed leg for "
                      "the dominant team and the pivot is recorded.")
    if stats_present == 0.0:
        rationale += (" Bucket stats carried no scoring rates, so the "
                      "expected goals came from the bucket prices and "
                      "that fallback is named, not hidden.")
    manifest = _manifest(fixture, leg, priced_keys, "Oracle")
    event_key = str(fixture["event_id"])
    evidence_ids = ["ev:%s:stats" % event_key,
                    "ev:%s:markets" % event_key,
                    "ev:%s:oracle_features" % event_key]
    uncertainty = 0.03 + 0.05 * (1.0 - coverage_frac)
    lower_bound_ev = chosen["final_p"] * chosen["odds"] - 1.0 - uncertainty
    core = {
        "odds_age_s": _odds_age_s(packet, now_ts),
        "raw_probability": _clip(chosen["model_p"]),
        "story_code": story,
        "story_alignment": round(chosen["alignment"], 6),
        "coherence": round(scores[story], 6),
        "honesty_prior": round(max(0.05, min(0.95, coverage_frac)), 4),
        "pick_stable": True,
        "evidence_ids": evidence_ids,
        "lower_bound_ev": round(lower_bound_ev, 6),
        "slip_score": round(100.0 * (0.6 * chosen["final_p"]
                                     + 0.4 * chosen["alignment"]), 2),
        "tags": [],
        "lambda_home": round(mu_home, 4),
        "lambda_away": round(mu_away, 4),
        "lambda_source": lambda_source,
        "story_scores": scores,
        "line_distance_from_central": round(chosen["distance"], 4),
        "blend": {"model_weight": 0.20, "fair_weight": 0.80,
                  "model_p": round(chosen["model_p"], 6),
                  "fair_p": round(chosen["fair"], 6)},
        "ev_pct": round((chosen["final_p"] * chosen["odds"] - 1.0)
                        * 100.0, 4),
        "forced_pick_tier": tier["tier"],
        "forced_pick_tier_label": tier["label"],
        "oracle_adapter": {
            "schema": oracle_adapter.SCHEMA,
            "all_markets": oracle_event["market_count"],
            "all_outcomes": oracle_event["outcome_count"],
            "event_sha256": oracle_event["sha256"],
            "features_source": features.get("source"),
            "features_missing": features.get("missing") or [],
            "scoring_rates_present":
                bool(features.get("scoring_rates_present")),
            "enrichment_present":
                bool(features.get("enrichment_present")),
            "live_hp_oracle_ran": False,
            "hp_crawl_proven": False,
        },
        "direction_fence": {
            "applied_before_ranking": True,
            "allowed_legs_ranked": len(allowed_legs),
            "banned_legs_excluded": len(banned_legs),
            "banned_reads_recorded": len(banned_reads),
        },
    }
    return _finish_card(packet, fixture, "oracle", ORACLE_VERSION, leg,
                        chosen["final_p"], rationale, coverage, manifest,
                        core, now_ts, pivot_from=pivot_from)


def outcome_is_total(leg):
    market = leg["market_name"].lower()
    return ("over/under" in market or "total goals" in market) \
        and "corner" not in market and "half" not in market


# ------------------------------------------------------------------
# Pair and board: always both picks, never reject both here
# ------------------------------------------------------------------

def produce_pair(packet, event_id, now_ts):
    """One GOAT pick and one Oracle pick from the same bucket.

    Arbiter then chooses one of these two. This pair is the proof
    that reject both, invent and swap have no room at producer level:
    both cards are picks, both legs are exact bucket legs, and a
    failure raises with the engine and event named.
    """
    goat = produce_goat_card(packet, event_id, now_ts)
    oracle = produce_oracle_card(packet, event_id, now_ts)
    for card in (goat, oracle):
        if card["decision"] != "pick" or card["leg"] is None:
            raise ProducerError(
                "%s producer emitted a non pick card for event %s"
                % (card["engine"], event_id))
    return {
        "schema": SCHEMA,
        "event_id": str(event_id),
        "bucket_hash": packet["bucket_hash"],
        "must_pick_one": True,
        "reject_both_allowed": False,
        "goat_card": goat,
        "oracle_card": oracle,
    }


def produce_board(packet, now_ts):
    """Pairs for every fixture in the frozen bucket, in bucket order."""
    arbiter_card.verify_bucket_packet(packet)
    return [produce_pair(packet, fixture["event_id"], now_ts)
            for fixture in packet["fixtures"]]


def build_live_bundle(packet, now_ts, booking_ts=None, board_id=None):
    """Bundle for the live Arbiter runner, one pair per fixture.

    Every fixture contributes a GOAT pick card and an Oracle pick
    card from the same frozen bucket. Arbiter must pick one of the
    two. There is no reject both path in this bundle.
    """
    pairs = produce_board(packet, now_ts)
    return {
        "schema": SCHEMA,
        "mode": "live",
        "must_pick_one": True,
        "reject_both_allowed": False,
        "packet": packet,
        "goat_cards": [p["goat_card"] for p in pairs],
        "oracle_cards": [p["oracle_card"] for p in pairs],
        "now_ts": now_ts,
        "booking_ts": now_ts if booking_ts is None else booking_ts,
        "board_id": board_id or packet["bucket_hash"],
    }
