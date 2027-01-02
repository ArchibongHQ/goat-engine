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

Oracle card: Oracle exactly as imported, run through the adapter
in oracle_adapter.py. Peter corrected on 20 Dec 2026 that Oracle
must work the way it was imported, with no modifications and
nothing changed. The adapter feeds Oracle its native inputs from
the frozen bucket and reads Oracle's own chosen leg back. It does
not score, select, price, rank, pivot, or swap anything, and it
never reads the GOAT verdict. If Oracle returns no pick, the card
is a no bet card carrying Oracle's own reason, and the Arbiter
chooses the GOAT pick and records why. Missing Oracle features are
named honestly as missing data rather than invented.

The Arbiter fact-checks and verifies both cards and chooses
whichever pick aligns best with the data, at whatever odds GOAT or
Oracle chose. The Arbiter does not meddle. The standing fence
never Under and never GG-No still binds what may be booked: if
Oracle as imported chooses a banned direction, that choice is
recorded verbatim on a no bet card and cannot be booked.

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
import leg_parity
import oracle_adapter
import oracle_bucket_stats
import oracle_native_plumbing
from market_manifest import canonical_specifier
from market_register import (classify_market, display_market_name,
                             effective_market_name)
from selector_market_mapping import stamp_exact_identity

SCHEMA = "arbiter-producers-v1"
GOAT_VERSION = "goat-verdict-producer-v1"
ORACLE_VERSION = oracle_adapter.ORACLE_VERSION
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
    "story_pick", "story_runner_up", "story_exact_match",
    "story_aligned_fallthrough", "story_disagrees",
    "story_data_100", "data_score_published",
    "evaluated_families", "lambda_home", "lambda_away", "lh", "la",
    "p_win", "p_draw", "p_lose", "p_push", "odds_retrieved_at",
    "xg_present", "weather_present", "elo_present",
    "news_rows_verified", "gate_labels",
    "central", "pivoted", "pivot_record", "pivot_from", "no_bet",
    "no_bet_reason_code", "no_bet_reason", "slip_eligible", "rationale",
    "reason", "evidence", "findings", "coverage", "one_engine",
    "market_manifest", "published_score", "lower_bound_ev", "ev",
    "odds_age_s", "odds_retrieved_at", "odds_snapshot_id",
    "odds_source", "evidence_ids", "engine_version", "tags",
    "honesty_prior",
    "decision_source_contributions", "restored_decision_signal",
    # Endpoint reader markers survive the slim verdict as one
    # record: the marker list, the read rows it names (bounded by
    # the thirteen named families), the identity cross-checks and
    # the read basis. Dropping them here would erase the read
    # claim before the census or any later reader can count it.
    "endpoint_family_reads", "restored_endpoint_context",
    "endpoint_identity_cross_checks", "endpoint_read_basis",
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
    evaluated = out.get("evaluated_families")
    if isinstance(evaluated, dict):
        # Keep the family verdict and its best line, not an
        # unbounded candidate dump. Arbiter needs the common
        # story and family record, and the manifest needs the
        # markets GOAT actually priced.
        slim_evaluated = {}
        for family, row in list(evaluated.items())[:40]:
            if not isinstance(row, dict):
                continue
            slim_evaluated[str(family)[:80]] = {
                key: row[key] for key in (
                    "best_line", "selected", "combined_score",
                    "status", "reason", "score",
                    "confidence", "probability")
                if key in row}
        out["evaluated_families"] = slim_evaluated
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
        name = effective_market_name(market)
        specifier = market.get("specifier")
        specifier = "" if specifier is None else str(specifier).strip()
        if "X.5" in name and not specifier:
            # Template market, no specifier in the payload: the
            # description carries the line ("Both Halves Under
            # X.5" described as "Both Halves Under 1.5" is
            # total=1.5), so the exact leg identity resolves.
            _desc = str(market.get("desc") or "")
            _tail = _desc.rsplit(" ", 1)[-1] if _desc else ""
            try:
                float(_tail)
            except ValueError:
                pass
            else:
                specifier = "total=%s" % _tail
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
            merged[key] = {"id": str(market.get("id")
                                     or market.get("market_id") or ""),
                           "market_name": name, "specifier": specifier,
                           "desc": str(market.get("desc") or "")[:160],
                           "status": market.get("status"),
                           "outcomes": [], "invalid_outcomes": [],
                           "duplicate_rows": 0}
            order.append(key)
        else:
            merged[key]["duplicate_rows"] += 1
            # Carry the exact market identifier through a duplicate
            # row. Two different identifiers for one exact market
            # bind nothing, so the identity fails closed by name
            # downstream instead of booking a guessed market.
            incoming_id = str(market.get("id")
                              or market.get("market_id") or "")
            if incoming_id and not merged[key]["id"]:
                merged[key]["id"] = incoming_id
            elif incoming_id and incoming_id != merged[key]["id"]:
                merged[key]["id"] = ""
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


def usable_bucket_events(events):
    """Split events into bucket usable rows and named skips.

    Inputs: raw event rows. Outputs: (usable events, skipped
    records with event_id and reason). An event with no usable
    raw markets, for example a kicked off data void fixture
    the Arbiter never signed, cannot enter a bucket, and
    build_bucket rightly refuses it by name. Callers that
    assemble a population from a whole run folder, the Oracle
    native projection first, must skip and name such a fixture
    instead of letting it kill every usable fixture beside it
    (2 Jan 2027: one data void fixture emptied all 25 native
    rows). Malformed rows with no event identity stay in the
    usable list so build_bucket still refuses them by name.
    """
    usable, skipped = [], []
    for event in events or []:
        if not isinstance(event, dict) or not _event_id(event):
            usable.append(event)
            continue
        markets, _invalid = _normalise_markets(event)
        if markets:
            usable.append(event)
        else:
            skipped.append({
                "event_id": _event_id(event),
                "reason": "no usable raw markets; fixture "
                          "skipped by name, never invented"})
    return usable, skipped


def build_bucket(events, verdicts, created_at, require_verdict=True):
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
        supplied = list(event.get("evidence_ids") or []) \
            + list(verdict.get("evidence_ids") or [])
        if isinstance(event.get("evidence"), list):
            supplied.extend(event["evidence"][:40])
        # Oracle native statistics acquisition, joining work only:
        # translate the statistics GOAT already acquired for this
        # fixture into the native blocks Oracle as imported reads,
        # so both engines read one frozen bucket from one
        # acquisition. Missing blocks are named, never invented.
        oracle_stats, oracle_missing, oracle_sources = \
            oracle_bucket_stats.derive_oracle_stats(event)
        oracle_xg, xg_missing = \
            oracle_bucket_stats.derive_oracle_xg(event)
        oracle_missing = list(oracle_missing) + list(xg_missing)
        if not isinstance(event.get("oracle_fd_row"), dict):
            oracle_missing.append(
                "Oracle football-data row is missing because the "
                "frozen bucket holds no football-data features row "
                "for this fixture, so Oracle reads its native "
                "statistics without that blend.")
        evidence = _evidence_records(
            event_id,
            [("identity", [event_id, home, away, str(kickoff)]),
             ("markets", markets), ("stats", stats),
             ("oracle_stats", oracle_stats),
             ("verdict", verdict)],
            supplied)
        # Native event carried unchanged through plumbing: weather,
        # referee, liveInjuries, expected goals, football-data row
        # and allMarkets with no truncation. The old path required
        # odds.allMarkets, dropped every other native block, and
        # then cut lists at 200 and strings at 1000, so Oracle read
        # a starved event and the board called it Oracle disagreeing.
        oracle_native, oracle_native_proof = \
            oracle_native_plumbing.carry_native_event(
                event, oracle_stats=oracle_stats,
                oracle_xg=oracle_xg)
        if not (oracle_native.get("odds") or {}).get("allMarkets"):
            oracle_missing.append(
                "Oracle allMarkets are missing because the acquired "
                "event carries no odds.allMarkets or odds.markets "
                "list for this fixture.")
        # Odds provenance travels with the frozen fixture so the
        # Arbiter final can name where its odds came from. The
        # event odds block is acquisition truth. The verdict row
        # is the fallback. Nothing is invented when both are
        # silent: the final pick then names the bucket snapshot.
        _odds_block = event.get("odds") \
            if isinstance(event.get("odds"), dict) else {}
        _provenance = {}
        for _key, _value in (
                ("odds_retrieved_at",
                 _odds_block.get("retrieved_at")
                 or event.get("odds_retrieved_at")
                 or verdict.get("odds_retrieved_at")),
                ("odds_snapshot_id",
                 event.get("odds_snapshot_id")
                 or verdict.get("odds_snapshot_id")),
                ("odds_source",
                 _odds_block.get("source")
                 or event.get("odds_source")
                 or verdict.get("odds_source"))):
            if _value:
                _provenance[_key] = str(_value)
        fixtures.append(dict({
            "event_id": event_id, "home": home, "away": away,
            "kickoff": kickoff,
            "league": str(event.get("league")
                          or event.get("competition") or "")[:160],
            "raw_markets": markets, "invalid_markets": invalid,
            "oracle_native_event": oracle_native
            if oracle_native else None,
            "oracle_native_proof": oracle_native_proof,
            "oracle_stats": oracle_native_plumbing.strip_secret_keys(
                oracle_stats) if oracle_stats else None,
            "oracle_stats_sources": oracle_sources,
            "oracle_missing_features": oracle_missing,
            "oracle_fd_row":
                oracle_native_plumbing.strip_secret_keys(
                    event.get("oracle_fd_row"))
                if isinstance(event.get("oracle_fd_row"), dict)
                else None,
            "oracle_xg": oracle_native_plumbing.strip_secret_keys(
                oracle_xg) if oracle_xg else None,
            "stats": stats, "statscoverage": statscoverage,
            "restored_endpoint_context": _strip_secrets(
                event.get("restored_endpoint_context"))
            if isinstance(event.get("restored_endpoint_context"),
                          dict) else None,
            "restored_decision_signal": _strip_secrets(
                event.get("restored_decision_signal"))
            if isinstance(event.get("restored_decision_signal"),
                          dict) else None,
            "verdict": verdict,
            "evidence": evidence,
            "evidence_ids": [row["id"] for row in evidence],
        }, **_provenance))
    if not fixtures:
        raise ProducerError("bucket needs at least one fixture")
    packet = arbiter_card.make_bucket_packet(fixtures, str(created_at))
    packet["producer_schema"] = SCHEMA
    packet["producer_meta"] = {
        "fixtures": len(fixtures), "skipped_event_ids": skipped,
        "must_pick_one": True, "reject_both_allowed": False,
        "oracle_native_block_census":
            oracle_native_plumbing.native_block_census(fixtures),
    }
    return packet


def _with_snapshot(packet, verified, run):
    """Run one produce step on a verified snapshot packet.

    The entry point that creates the snapshot verifies the packet
    once at the start and once at the end. The closing check means
    mutation inside the run still refuses with the same CardError
    as today, and no card or pair is returned. Steps inside the
    run receive the snapshot and never re-hash the whole packet
    for each fixture.
    """
    owner = verified is None
    if owner:
        verified = arbiter_card.verified_bucket_snapshot(packet)
    else:
        arbiter_card.check_verified_snapshot(packet, verified)
    result = run(verified)
    if owner:
        arbiter_card.verify_bucket_packet(verified.packet)
    return result


def _fixture(packet, event_id, verified=None):
    if verified is None:
        arbiter_card.verify_bucket_packet(packet)
    else:
        arbiter_card.check_verified_snapshot(packet, verified)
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
    """One fair-price definition, in arbiter_card.

    Overlapping outcomes are never normalised as a partition.
    See arbiter_card.fair_probability for the 24 Dec 2026
    Goal Bounds and Excluded Goals failure this prevents.
    """
    return arbiter_card.fair_probability(fixture, leg)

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


def fresh_audit_stamp(packet, event_id, leg, odds, evidence_ids, now_ts,
                      verified=None):
    """Stamp SUPPORTED only when re-derived from bucket evidence now."""
    fixture = _fixture(packet, event_id, verified)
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
                       max_age_s=AUDIT_MAX_AGE_S, verified=None):
    """Name a stamp SUPPORTED, STALE, MISMATCH or UNSUPPORTED.

    A stamp is supported only when it is fresh, its exact leg and
    odds match the card and the bucket, and its evidence is in the
    bucket. Anything else is named, never silently supported.
    """
    fixture = _fixture(packet, event_id, verified)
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
    priced = {(name, canonical_specifier(spec))
              for name, spec in (priced_keys or set())}
    selected_key = None
    if selected_leg:
        selected_key = (selected_leg["market_name"],
                        canonical_specifier(
                            selected_leg.get("specifier")))
    for market in fixture["raw_markets"]:
        key = (market["market_name"], market["specifier"])
        canon_key = (key[0], canonical_specifier(key[1]))
        legs = [_leg(key[0], key[1], o["outcome"])
                for o in market["outcomes"]]
        cls = classify_market(key[0], market.get("desc") or "")
        if selected_key and canon_key == selected_key:
            disposition = "priced_selectable"
            reason = "%s selected this exact market from the bucket" \
                % engine_label
        elif legs and all(is_banned(leg) for leg in legs):
            disposition = "banned_direction"
            reason = ("every outcome in this market row is a banned "
                      "direction; Both Halves Under 1.5 Yes is banned, "
                      "No is lawful")
        elif canon_key in priced:
            disposition = "priced_not_selected"
            reason = "%s priced this market and did not select it" \
                % engine_label
            if cls["stage"] == "shadow":
                reason += ("; shadow family %s stays unselectable "
                           "until its proof bar passes: %s"
                           % (cls["family"], cls["reason"]))
            elif cls["stage"] == "record_only":
                reason += ("; record-only family %s: %s"
                           % (cls["family"], cls["reason"]))
        elif cls["stage"] == "record_only" \
                and cls["family"] != "unmapped":
            disposition = "record_only"
            reason = "record-only family %s: %s" % (
                cls["family"], cls["reason"])
        elif cls["family"] == "unmapped":
            disposition = "market_unmodeled"
            reason = ("unmapped market name; counted and named, "
                      "never priced or selected")
        else:
            disposition = "market_unmodeled"
            reason = ("%s did not price this %s family market row; "
                      "register stage %s: %s"
                      % (engine_label, cls["family"], cls["stage"],
                         cls["reason"]))
        if market.get("invalid_outcomes"):
            reason += "; invalid outcomes named: %s" % ", ".join(
                market["invalid_outcomes"][:5])
        if market.get("duplicate_rows"):
            reason += "; duplicate raw rows merged: %d" \
                % market["duplicate_rows"]
        rows.append({"market_name": key[0], "specifier": key[1],
                     "family": cls["family"], "stage": cls["stage"],
                     "outcomes": len(legs),
                     "banned_outcomes": sum(
                         1 for leg in legs if is_banned(leg)),
                     "disposition": disposition, "reason": reason})
    return rows


def _odds_age_s(packet, now_ts, fallback=None, fixture=None):
    # Freshness is a bucket property. Both engines read the same
    # frozen packet, so the oldest frozen evidence time is the
    # common definition and an engine-side age must not separate
    # the cards. Packet creation time alone is not odds time: a
    # packet rebuilt at evaluation time would make old odds look
    # fresh. Verdict odds retrieval and stats retrieval times in
    # the frozen fixture therefore count beside packet time.
    ages = []
    stamps = [packet.get("created_at")]
    if isinstance(fixture, dict):
        verdict = fixture.get("verdict") or {}
        stamps.extend([
            verdict.get("odds_retrieved_at"),
            (fixture.get("stats") or {}).get("retrieved_at"),
        ])
    for created in stamps:
        try:
            parsed = datetime.fromisoformat(
                str(created).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        ages.append(max(0.0, float(now_ts) - parsed.timestamp()))
    if _is_number(fallback):
        ages.append(max(0.0, float(fallback)))
    return max(ages) if ages else None


def _finish_card(packet, fixture, engine, version, leg, probability,
                 rationale, coverage, manifest, core, now_ts,
                 pivot_from=None, verified=None):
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
                              evidence_ids, now_ts, verified=verified)
    # A failed re-derivation is stamped with its faults and named by
    # the Arbiter gate. It is never forced supported, and the final
    # pick still exists for the Arbiter to choose or pass over.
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
    # Producer lower bound proof stamp, 30 Dec 2026: Oracle
    # chosen legs carry no lower bound of their own, and a
    # recorded pivot clears the GOAT stamp, so both cards
    # reached the record with no lb_ev and Best 40 emptied
    # as lb_proof_missing. Stamp the atomic triple here, at
    # card production, from this exact leg identity, the
    # card probability and the frozen bucket odds only. A
    # complete recorded triple is kept. Missing probability
    # or odds fails closed in the core with the fault named,
    # never a number borrowed from the other engine.
    _proof_leg = {
        "market": leg.get("market_name"),
        "specifier": leg.get("specifier") or "",
        "outcome": leg.get("outcome"),
        "odds": odds, "probability": _clip(probability),
        "implied_prob": core.get("fair_probability"),
        "lower_bound_ev": core.get("lower_bound_ev"),
        "lb_ev": core.get("lb_ev"),
        "lb_basis": core.get("lb_basis"),
        "p_push": core.get("p_push"),
    }
    _proof_fault = leg_parity.stamp_lb_proof(_proof_leg)
    for _key in ("lower_bound_ev", "lb_ev", "lb_basis", "p_push",
                 "p_push_pct", "lb_chance", "lb_sd",
                 "lb_shrink_weight", "lb_rank_score"):
        core[_key] = _proof_leg.get(_key)
    if _proof_fault:
        core["lb_proof_fault"] = _proof_fault
    else:
        core.pop("lb_proof_fault", None)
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
            "fresh_audit_rederived": stamp["status"] == "SUPPORTED",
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
    arbiter_card.validate_card(card, packet, engine, verified=verified)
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
    # Template and display spellings are one identity: a pick
    # recorded as "Both Halves Under X.5" at total=1.5 is the
    # offered "Both Halves Under 1.5" at total=1.5, and the
    # reverse spelling resolves the same way. Specifier and
    # outcome still match exactly below.
    _display = display_market_name(market, specifier or "")
    if _display not in names:
        names = tuple(names) + (_display,)
    if "X.5" not in market and specifier:
        _template = market
        for _num in _line_numbers(specifier):
            _template = _template.replace(
                ("%g" % _num), "X.5", 1)
        if _template != market and _template not in names:
            names = tuple(names) + (_template,)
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


def _priced_keys_from_story_legs(fixture, legs):
    """Exact priced market rows from GOAT story and evaluated legs.

    Story legs use canonical names such as Team Over and often carry
    no outcome field. Exact identity derivation turns each leg into
    offered market name, specifier and outcome before resolution.
    Unresolvable legs are skipped here because the manifest must
    then name that market unmodeled; the selected pick path still
    fails closed in _resolve_goat_leg.
    """
    keys = set()
    for row in legs or []:
        if not isinstance(row, dict):
            continue
        try:
            priced = _resolve_goat_leg(
                fixture, stamp_exact_identity(dict(row)))
        except ProducerError:
            continue
        keys.add((priced["market_name"], priced["specifier"]))
    return keys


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


def produce_goat_card(packet, event_id, now_ts, verified=None):
    """GOAT pick card from the verdict in the frozen bucket."""
    return _with_snapshot(
        packet, verified,
        lambda snap: _produce_goat_card(snap.packet, event_id,
                                        now_ts, snap))


def _produce_goat_card(packet, event_id, now_ts, verified):
    fixture = _fixture(packet, event_id, verified)
    verdict = fixture.get("verdict") or {}
    pick = stamp_exact_identity(dict(_goat_pick_record(verdict)))
    leg = _resolve_goat_leg(fixture, pick)
    pivot_from = None
    if is_banned(leg):
        pivot_from = leg
        leg = _pivot_leg(fixture, _dominant_side(fixture, verdict))
    # A banned read already pivoted upstream, inside the GOAT
    # producer, arrives as a lawful leg with the pivot named on
    # the pick record. Carry that record onto the card so the
    # pivot is recorded in one place either way. The chosen leg
    # keeps its own probability: only a pivot made here, from a
    # banned leg whose chance must not transfer, resets it below.
    recorded_pivot = pivot_from
    upstream = pick.get("pivot_from")
    if recorded_pivot is None and isinstance(upstream, dict) and \
            upstream.get("market_name") and upstream.get("outcome") \
            and is_banned(upstream):
        recorded_pivot = {
            "market_name": str(upstream["market_name"]),
            "specifier": str(upstream.get("specifier") or ""),
            "outcome": str(upstream["outcome"])}
    probability = None
    for source in (pick.get("final_p"), pick.get("probability"),
                   verdict.get("final_p"), verdict.get("probability"),
                   pick.get("confidence"), verdict.get("confidence")):
        probability = _probability(source)
        if probability is not None:
            break
    fair = _fair_probability(fixture, leg)
    # A carried implied fallback stamp must never relabel as
    # measured verdict; only a pivot made here outranks it.
    probability_source = pick.get("probability_source") or "verdict"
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
    # No story score means unmeasured, never a constant half.
    # A constant on this card against a measured strength on
    # the Oracle card separated picks on an invented number
    # on 24 Dec 2026. The core neutralises a component that
    # is missing on exactly one card.
    story_alignment = None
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
    if recorded_pivot is not None:
        base += (" The first read was a banned direction, so it pivoted "
                 "to this offered allowed leg and the pivot is recorded.")
    rationale = " ".join([base] + rationale_parts)[:1500]
    evaluated_rows = []
    evaluated = verdict.get("evaluated_families") or {}
    if isinstance(evaluated, dict):
        for family_row in evaluated.values():
            if isinstance(family_row, dict) and isinstance(
                    family_row.get("best_line"), dict):
                evaluated_rows.append(family_row["best_line"])
    priced_keys = _priced_keys_from_story_legs(
        fixture, (verdict.get("legs") or [])
        + (verdict.get("evaluated_not_selected") or [])
        + evaluated_rows)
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
                                  verdict.get("odds_age_s"),
                                  fixture=fixture),
        "raw_probability": _clip(raw_probability),
        "story_code": story or "goat_analysis",
        "story_alignment": story_alignment,
        "coherence": story_alignment,
        "honesty_prior": verdict.get("honesty_prior")
        if _is_number(verdict.get("honesty_prior")) else None,
        "pick_stable": True,
        "evidence_ids": evidence_ids,
        # Point EV is never lb_ev: only an explicit lower
        # bound travels, otherwise missing fails closed.
        "lower_bound_ev": None if recorded_pivot is not None else
        verdict.get("lower_bound_ev")
        if _is_number(verdict.get("lower_bound_ev"))
        else verdict.get("lb_ev")
        if _is_number(verdict.get("lb_ev")) else None,
        "lb_basis": None if recorded_pivot is not None else
        verdict.get("lb_basis")
        if isinstance(verdict.get("lb_basis"), str) else None,
        "slip_score": slip_score if _is_number(slip_score) else None,
        "tags": verdict.get("tags") or [],
        "analysis_pick_always": True,
        "no_bet_label": bool(verdict.get("no_bet")),
        "no_bet_reason_code": verdict.get("no_bet_reason_code"),
        "slip_eligible": slip_eligible,
        "probability_source": probability_source,
        "p_push": None if recorded_pivot is not None else
        verdict.get("p_push")
        if _is_number(verdict.get("p_push")) else None,
        "verdict_odds": pick.get("odds"),
        "central": verdict.get("central") or (
            verdict.get("one_engine") or {}).get("central"),
        "market_manifest_summary": verdict.get("market_manifest"),
    }
    ev = pick.get("ev")
    if _is_number(ev):
        core["ev_pct"] = float(ev) * 100.0 if abs(float(ev)) <= 1.5 \
            else float(ev)
    else:
        # The verdict rationale carries the expected value claim
        # in words. Carry that exact claim into the core block
        # so Arbiter honesty can recompute it. Leaving it only
        # in prose made GOAT expected value adapter-unmeasured
        # while Oracle carried a structured value.
        match = re.search(
            r"\bEV\s+([+-]?[0-9]+(?:\.[0-9]+)?)\s+pts\b",
            rationale)
        if match:
            core["ev_pct"] = float(match.group(1))
    return _finish_card(packet, fixture, "goat", GOAT_VERSION, leg,
                        probability, rationale, coverage, manifest,
                        core, now_ts, pivot_from=recorded_pivot,
                        verified=verified)


# ------------------------------------------------------------------
# Oracle producer: Oracle exactly as imported, through the adapter
# ------------------------------------------------------------------

def _oracle_no_bet_card(packet, fixture, reason_code, rationale,
                        coverage, manifest, core, verified=None):
    """A no bet Oracle card. Oracle returned no pick, or its pick
    cannot be booked under the standing fence, or imported Oracle
    could not run. The reason is named in plain words and Oracle's
    own words travel in the core block unchanged."""
    core = dict(core)
    core.update({
        "engine_version": ORACLE_VERSION,
        "must_pick_one": True,
        "reject_both_allowed": False,
        "invalid_markets": fixture.get("invalid_markets") or [],
    })
    card = {
        "schema": arbiter_card.SCHEMA,
        "engine": "oracle",
        "event_id": str(fixture["event_id"]),
        "bucket_hash": packet["bucket_hash"],
        "decision": "no_bet",
        "leg": None,
        "odds": None,
        "probability": None,
        "rationale": rationale.strip()[:1500],
        "coverage": coverage,
        "gates": {
            "exact_leg_in_bucket": False,
            "allowed_direction": False,
            "fresh_audit_rederived": False,
            "manifest_complete": True,
            "probability_present": False,
        },
        "market_manifest": manifest,
        "no_bet_reason": reason_code,
        "pivot_from": None,
        "core": core,
    }
    arbiter_card.validate_card(card, packet, "oracle",
                               verified=verified)
    return card


def _resolve_oracle_leg(fixture, chosen):
    """Map Oracle's chosen leg to the exact bucket leg, or return
    None. The market name and specifier must match exactly. The
    outcome must match an offered outcome exactly, or be the exact
    ending of Oracle's selection text for that market. Nothing is
    swapped to a different market or line."""
    book_as = chosen.get("book_as") or {}
    market_name = str(book_as.get("market_name") or "")
    specifier = str(book_as.get("specifier") or "")
    selection = str(book_as.get("selection_desc")
                    or chosen.get("selection") or "")
    for market in fixture["raw_markets"]:
        if (market["market_name"], market["specifier"]) != (
                market_name, specifier):
            continue
        outcomes = [row["outcome"] for row in market["outcomes"]]
        if selection in outcomes:
            return _leg(market_name, specifier, selection)
        endings = [outcome for outcome in outcomes
                   if selection.endswith(" " + outcome)
                   or selection == outcome]
        if len(endings) == 1:
            return _leg(market_name, specifier, endings[0])
        return None
    return None


def produce_oracle_card(packet, event_id, now_ts, verified=None):
    return _with_snapshot(
        packet, verified,
        lambda snap: _produce_oracle_card(snap.packet, event_id,
                                          now_ts, snap))


def _produce_oracle_card(packet, event_id, now_ts, verified):
    """Oracle card from Oracle exactly as imported.

    The adapter runs the imported Oracle engine on this fixture
    from the frozen bucket and reads its own chosen leg back. This
    producer only puts that leg, or Oracle's own no pick reason,
    into the shared card format. It never reads the GOAT verdict.
    """
    fixture = _fixture(packet, event_id, verified)
    cache_key = (packet["bucket_hash"], str(event_id), now_ts)
    result = _ORACLE_RESULT_CACHE.pop(cache_key, None)
    if result is None:
        result = oracle_adapter.run_oracle(fixture, now_ts)
    priced_keys = set()
    for row in result.get("priced_market_keys") or []:
        if isinstance(row, (list, tuple)) and len(row) == 2:
            priced_keys.add((str(row[0]), str(row[1] or "")))
    coverage_raw = result.get("coverage") or {}
    coverage = {}
    if isinstance(coverage_raw, dict):
        for key, value in coverage_raw.items():
            if _is_number(value):
                coverage[str(key)] = max(0.0, min(1.0, float(value)))
    if not coverage:
        coverage = {
            "markets": 1.0,
            "oracle_stats": 1.0 if fixture.get("oracle_native_event")
            or fixture.get("oracle_stats") else 0.0,
        }
    event_key = str(fixture["event_id"])
    evidence_ids = ["ev:%s:markets" % event_key,
                    "ev:%s:stats" % event_key]
    core = {
        "odds_age_s": _odds_age_s(packet, now_ts, fixture=fixture),
        "evidence_ids": evidence_ids,
        "oracle_imported_revision": "40ddf8a",
        "oracle_status": result.get("status"),
        "oracle_stats_src": result.get("stats_src"),
        "oracle_fixture_class": result.get("fixture_class"),
        "oracle_story_scores": result.get("story_scores") or {},
        "oracle_story_unscored": result.get("story_unscored") or {},
        "oracle_missing_features": result.get("missing_features")
        or [],
        "oracle_warnings": result.get("warnings") or [],
        "raw_probability": None,
        "story_code": None,
        "story_alignment": None,
        "coherence": None,
        "honesty_prior": result.get("honesty_prior")
        if _is_number(result.get("honesty_prior"))
        else (fixture.get("oracle_evidence") or {}).get(
            "honesty_prior")
        if _is_number((fixture.get("oracle_evidence") or {}).get(
            "honesty_prior")) else None,
        "pick_stable": True,
        "slip_score": None,
        "tags": [],
    }
    chosen = result.get("chosen")
    if not chosen:
        reason = str(result.get("reason")
                     or result.get("no_bet_reason")
                     or "Oracle returned no pick for this fixture.")
        rationale = (
            "Oracle exactly as imported returned no pick for %s v %s. "
            "Its own reason was: %s The Arbiter therefore chooses "
            "the GOAT pick for this fixture and records why."
            % (fixture["home"], fixture["away"], reason))
        manifest = _manifest(fixture, None, priced_keys, "Oracle")
        core["oracle_no_bet_reason"] = result.get("no_bet_reason")
        return _oracle_no_bet_card(
            packet, fixture,
            str(result.get("no_bet_reason") or "oracle_no_pick"),
            rationale, coverage, manifest, core, verified=verified)
    leg = _resolve_oracle_leg(fixture, chosen)
    core["oracle_chosen_verbatim"] = chosen
    if leg is None:
        rationale = (
            "Oracle exactly as imported chose a leg for %s v %s that "
            "is not an exact offered leg in the frozen bucket, so it "
            "cannot be booked and nothing was swapped in its place. "
            "Oracle's chosen leg is recorded verbatim on this card. "
            "The Arbiter therefore chooses the GOAT pick for this "
            "fixture and records why."
            % (fixture["home"], fixture["away"]))
        manifest = _manifest(fixture, None, priced_keys, "Oracle")
        return _oracle_no_bet_card(
            packet, fixture, "oracle_leg_not_exact_in_bucket",
            rationale, coverage, manifest, core, verified=verified)
    if is_banned(leg):
        rationale = (
            "Oracle exactly as imported chose %s %s %s for %s v %s. "
            "That is a banned direction under the standing fence, "
            "never Under and never GG-No, so it cannot be booked. "
            "Oracle itself was not changed and its choice is "
            "recorded verbatim on this card. The Arbiter therefore "
            "chooses the GOAT pick for this fixture and records why."
            % (leg["market_name"], leg["specifier"], leg["outcome"],
               fixture["home"], fixture["away"]))
        manifest = _manifest(fixture, None, priced_keys, "Oracle")
        return _oracle_no_bet_card(
            packet, fixture, "oracle_pick_banned_direction",
            rationale, coverage, manifest, core, verified=verified)
    probability = _probability(chosen.get("p_stats"))
    probability_source = "oracle_p_stats"
    if probability is None:
        probability = _fair_probability(fixture, leg)
        probability_source = "bucket_fair_fallback_named"
    if probability is None:
        raise ProducerError(
            "Oracle pick has no probability and no fair price in "
            "the bucket for event %s" % event_id)
    story = chosen.get("story") or chosen.get("story_name")
    strength = chosen.get("story_strength")
    if not _is_number(strength):
        scores = result.get("story_scores") or {}
        strength = scores.get(story) if isinstance(scores, dict) \
            else None
    # Unmeasured strength stays missing, never a constant
    # half. See the GOAT producer note above.
    alignment = max(0.0, min(1.0, float(strength))) \
        if _is_number(strength) else None
    rationale_parts = []
    if isinstance(chosen.get("rationale"), str) and chosen[
            "rationale"].strip():
        rationale_parts.append(chosen["rationale"].strip())
    for line in chosen.get("evidence_lines") or []:
        if line:
            rationale_parts.append(str(line))
    base = ("Oracle exactly as imported chose %s %s %s at odds %s "
            "for %s v %s. The adapter changed nothing in Oracle. "
            "It fed Oracle the frozen bucket and read this leg back."
            % (leg["market_name"], leg["specifier"], leg["outcome"],
               chosen.get("odds"), fixture["home"], fixture["away"]))
    if story:
        base += " Oracle story: %s." % story
    if chosen.get("chosen_by"):
        base += " Oracle chose it by: %s." % chosen["chosen_by"]
    rationale = " ".join([base] + rationale_parts)[:1500]
    manifest = _manifest(fixture, leg, priced_keys, "Oracle")
    core.update({
        "raw_probability": _clip(probability),
        "story_code": story or "oracle_imported",
        "story_alignment": alignment,
        "coherence": alignment,
        # Point EV is never lb_ev: only an explicit lower
        # bound travels, otherwise missing fails closed.
        "lower_bound_ev": chosen.get("lower_bound_ev")
        if _is_number(chosen.get("lower_bound_ev"))
        else chosen.get("lb_ev")
        if _is_number(chosen.get("lb_ev")) else None,
        "lb_basis": chosen.get("lb_basis")
        if isinstance(chosen.get("lb_basis"), str) else None,
        "probability_source": probability_source,
        "p_push": chosen.get("p_push")
        if _is_number(chosen.get("p_push")) else chosen.get("push")
        if _is_number(chosen.get("push")) else None,
        "oracle_odds": chosen.get("odds"),
        "oracle_chosen_by": chosen.get("chosen_by"),
        # Best 40 slice 1: Oracle rank fields travel as named
        # core fields, read from Oracle's chosen record exactly
        # as supplied. Missing or malformed values stay None so
        # the persisted leg can name itself unrankable instead
        # of ranking on an invented number.
        "oracle_data_tier": chosen.get("data_tier")
        if isinstance(chosen.get("data_tier"), int)
        and not isinstance(chosen.get("data_tier"), bool) else None,
        "oracle_story_family": story if isinstance(story, str)
        and story.strip() else None,
        "oracle_story_strength": float(strength)
        if _is_number(strength) else None,
        "oracle_p_stats": _probability(chosen.get("p_stats")),
        "oracle_delta_p": float(chosen["delta_p"])
        if _is_number(chosen.get("delta_p")) else None,
        "oracle_caveats": chosen.get("caveats") or [],
    })
    if _is_number(chosen.get("ev")):
        core["ev_pct"] = float(chosen["ev"]) * 100.0
    return _finish_card(packet, fixture, "oracle", ORACLE_VERSION,
                        leg, probability, rationale, coverage,
                        manifest, core, now_ts, verified=verified)


def produce_pair(packet, event_id, now_ts, verified=None):
    return _with_snapshot(
        packet, verified,
        lambda snap: _produce_pair(snap.packet, event_id, now_ts,
                                   snap))


def _produce_pair(packet, event_id, now_ts, verified):
    """One GOAT pick and one Oracle pick from the same bucket.

    Arbiter then chooses one of these two. This pair is the proof
    that reject both, invent and swap have no room at producer level:
    both cards are picks, both legs are exact bucket legs, and a
    failure raises with the engine and event named.
    """
    goat = produce_goat_card(packet, event_id, now_ts,
                             verified=verified)
    oracle = produce_oracle_card(packet, event_id, now_ts,
                                 verified=verified)
    if goat["decision"] != "pick" or goat["leg"] is None:
        raise ProducerError(
            "goat producer emitted a non pick card for event %s"
            % event_id)
    # Oracle exactly as imported may return no pick. That is its
    # own decision and it travels unchanged. The Arbiter then
    # chooses the GOAT pick and records why. Reject both still has
    # no room, because the GOAT analysis pick always stands.
    return {
        "schema": SCHEMA,
        "event_id": str(event_id),
        "bucket_hash": packet["bucket_hash"],
        "must_pick_one": True,
        "reject_both_allowed": False,
        "goat_card": goat,
        "oracle_card": oracle,
    }


_ORACLE_RESULT_CACHE = {}


def produce_board(packet, now_ts, verified=None):
    return _with_snapshot(
        packet, verified,
        lambda snap: _produce_board(snap.packet, now_ts, snap))


def _produce_board(packet, now_ts, verified):
    """Pairs for every fixture in the frozen bucket, in bucket order.

    Imported Oracle runs once for the whole board in one process,
    fixture by fixture through its own imported sequence. Each
    result is then read back unchanged into its card.
    """
    results = oracle_adapter.run_oracle_many(
        packet["fixtures"], now_ts)
    for fixture, result in zip(packet["fixtures"], results):
        _ORACLE_RESULT_CACHE[(packet["bucket_hash"],
                              str(fixture["event_id"]),
                              now_ts)] = result
    return [produce_pair(packet, fixture["event_id"], now_ts,
                         verified=verified)
            for fixture in packet["fixtures"]]


def build_live_bundle(packet, now_ts, booking_ts=None, board_id=None):
    """Bundle for the live Arbiter runner, one pair per fixture.

    Every fixture contributes a GOAT pick card and an Oracle card
    from the same frozen bucket. Oracle exactly as imported may
    return no pick on a fixture. The Arbiter fact-checks both
    cards and chooses whichever pick aligns best with the data.
    There is no reject both path in this bundle, because the GOAT
    analysis pick always stands.
    """
    verified = arbiter_card.verified_bucket_snapshot(packet)
    pairs = produce_board(verified.packet, now_ts, verified=verified)
    arbiter_card.verify_bucket_packet(verified.packet)
    return {
        "schema": SCHEMA,
        "mode": "live",
        "must_pick_one": True,
        "reject_both_allowed": False,
        "packet": verified.packet,
        "goat_cards": [p["goat_card"] for p in pairs],
        "oracle_cards": [p["oracle_card"] for p in pairs],
        "now_ts": now_ts,
        "booking_ts": now_ts if booking_ts is None else booking_ts,
        "board_id": board_id or packet["bucket_hash"],
    }
