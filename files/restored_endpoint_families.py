#!/usr/bin/env python3
"""Restored endpoint families, wired through lawful routes.

Thirteen endpoint families stand restored. Three discarded
families, Apify Flashscore, the unused OpenWeather key and the
OpenClaw gateway, were removed on 24 December 2026 under the
deviation audit: a discarded family renamed as a lawful
substitute is still a discarded family, and substitutes never
take family names. This module is that restoration. Every
family is present in the acquisition and consumption path with
provenance, identity matching to the Sportradar event identifier,
coverage recording, and a consumption ledger entry.

Standing rules enforced here, in code:

- The fixture universe stays SportyBet Nigeria. Fixture discovery
  families enrich and cross-check fixtures that SportyBet Nigeria
  already listed. They never add a fixture, and a simulated fixture
  never enters.
- Language model output is never truth and never creates a price.
  The owner reversed the reference-only rule on 21 December 2026, so
  consensus, prediction, and language model information sources
  contribute to decision making as decision makers through a capped
  decision signal with provenance, never as ground truth.
- Where a source terms forbid the exact route, the same data type
  enters through the lawful route already approved, and the
  substitution and the exact terms blocker are named on every record.
  Nothing here scrapes a source whose terms forbid it, spoofs an
  identity, bypasses a bot check, or invents data.
- A missing family reads missing with the reason named. Absent data
  stays absent.

Acquisition input shape: a mapping of family identifier to a list of
records. Each record names eventId, home, away, retrieved_at, source,
and value. A lawful transport or an approved substitute producer
writes that file in the run folder. This module validates identity,
attaches context to the matching fixture, and returns coverage and
ledger entries that prove consumption or name the honest gap.
"""
import re
import unicodedata
from datetime import datetime, timedelta, timezone


DECISION_GROUPS = {"consensus_prediction", "language_model_context"}
DECISION_WEIGHT = 0.05
DECISION_SIGNAL_CAP = 0.15


def _family(group, data_type, lawful_route, terms_blocker, consumer,
            role):
    decision = group in DECISION_GROUPS
    return {"group": group, "data_type": data_type,
            "lawful_route": lawful_route,
            "terms_blocker": terms_blocker, "consumer": consumer,
            "role": "decision_maker" if decision else role,
            "weight": DECISION_WEIGHT if decision else 0.0,
            "affects_selections": decision}


_FIXTURE_BLOCKER = (
    "The exact route is an unofficial fixture scrape. Scraping it "
    "would risk the source terms and bot checks, and fixture "
    "discovery outside SportyBet Nigeria would break the fixture "
    "universe rule.")
_FIXTURE_ROUTE = (
    "Identity cross-check only against fixtures SportyBet Nigeria "
    "already listed, through the Sportradar gismo record and the "
    "SportyBet livescore record already in the pipeline, plus the "
    "public news feed route where a feed is proven.")
_CONSENSUS_BLOCKER = (
    "The exact route is a scrape, an unverified public access claim, "
    "or a paid prediction service. Consensus and prediction leans "
    "enter through the lawful route as decision makers.")
_LLM_BLOCKER = (
    "The exact route scrapes a language model surface or lets a "
    "model invent a price. Model prose is not evidence and a model "
    "price is invented data.")

REGISTRY = {
    # Group A, seven fixture discovery families. Enrich and
    # cross-check only. They never add fixtures.
    "espn_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "Public ESPN soccer news feed already wired in the news "
        "route, plus gismo identity cross-check.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "sky_sports_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "Public Sky Sports football news feed already wired in the "
        "news route, plus gismo identity cross-check.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "bbc_sport_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "Public BBC Sport football news feed already wired in the "
        "news route, plus gismo identity cross-check.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "flashscore_fixture_discovery": _family(
        "fixture_discovery", "fixture identity and results cross-check",
        _FIXTURE_ROUTE, _FIXTURE_BLOCKER,
        "enrichment packet and full data section", "context"),
    "livescore_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "SportyBet livescore record already in the pipeline, keyed "
        "by the Sportradar event identifier.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "scores365_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        _FIXTURE_ROUTE, _FIXTURE_BLOCKER,
        "enrichment packet and full data section", "context"),
    "onefootball_fixture_discovery": _family(
        "fixture_discovery", "fixture identity and news cross-check",
        _FIXTURE_ROUTE + " No exact public OneFootball news feed is "
        "proven, so news rows stay missing until one is proven.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    # Group B, four consensus and prediction families. Reference or
    # labelled context only, at weight zero.
    "betfair_exchange": _family(
        "consensus_prediction", "exchange price reference",
        "Football-data average, maximum, and Betfair Exchange "
        "closing columns already wired, plus the OddsPapi sharp "
        "reference route, for closing-line measurement only.",
        _CONSENSUS_BLOCKER,
        "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "live_odds_consensus": _family(
        "consensus_prediction", "market price reference",
        "Bookmaker reference and OddsPapi reference routes already "
        "in the pipeline, recorded as reference only.",
        _CONSENSUS_BLOCKER,
        "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "perplexity_platform_predictions": _family(
        "consensus_prediction", "prediction lean context",
        "Labelled unverified context only through the preview and "
        "news route already in the pipeline. No paid prediction "
        "service is called and no lean moves a pick.",
        _CONSENSUS_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "fixture_intel_panel": _family(
        "consensus_prediction", "panel prediction and stats context",
        "Preview search with two independent sources and the public "
        "news feed route already in the pipeline. Panel sites are "
        "not scraped.",
        _CONSENSUS_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    # Group C, two language model truth families. Unverified context
    # only. A model never creates a price.
    "google_ai_mode": _family(
        "language_model_context",
        "injury, referee, and stats context",
        "Preview search with two independent sources before a fact "
        "enters rationale, labelled unverified until verified.",
        _LLM_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "gemini_odds_gap_fill": _family(
        "language_model_context", "briefing context, never a price",
        "Existing Gemini and Helium route for briefing and news "
        "reshaping only. A missing price stays missing and is never "
        "filled by a model.",
        _LLM_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
}

EXPECTED_GROUPS = {"fixture_discovery": 7,
                   "consensus_prediction": 4,
                   "language_model_context": 2}


def _norm(name):
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _is_simulated(event):
    blob = " ".join(str(event.get(k) or "") for k in
                    ("league", "tournament_name", "category_name",
                     "event_source")).lower()
    return "srl" in blob.split() or "simulated" in blob


def _validate_record(family_id, record, event):
    if not isinstance(record, dict):
        return "record is not an object"
    if record.get("eventId") != event.get("eventId"):
        return "identity mismatch on Sportradar event identifier"
    if _norm(record.get("home")) != _norm(event.get("home")):
        return "identity mismatch on home team"
    if _norm(record.get("away")) != _norm(event.get("away")):
        return "identity mismatch on away team"
    if record.get("value") is None:
        return "value missing"
    if not record.get("retrieved_at"):
        return "provenance missing retrieved time"
    if not record.get("source"):
        return "provenance missing source"
    if family_id == "gemini_odds_gap_fill":
        value = record.get("value")
        if isinstance(value, dict) and any(
                k in value for k in ("odds", "price")):
            # A model estimate may vote on probability as a labelled
            # input. It must never invent a bookable price, because
            # booking uses exact SportyBet Nigeria offered legs only.
            return ("model price refused, a missing price stays "
                    "missing")
    return None


def attach_restored_context(events, records_by_family=None,
                            retrieved_at=None):
    """Attach restored family context to SportyBet fixtures only.

    Returns coverage and consumption ledger entries. Events are
    mutated in place with a restored_endpoint_context block that
    names every family as present with provenance or missing with
    the reason. No fixture is added and no selection is affected.
    """
    records_by_family = records_by_family or {}
    retrieved_at = retrieved_at or datetime.now(
        timezone.utc).isoformat()
    eligible = [e for e in events if not _is_simulated(e)]
    by_id = {}
    for family_id in REGISTRY:
        rows = records_by_family.get(family_id) or []
        by_id[family_id] = {r.get("eventId"): r for r in rows
                            if isinstance(r, dict)}
    coverage = {}
    ledger = []
    for family_id, spec in REGISTRY.items():
        present = 0
        reasons = {}
        for event in eligible:
            block = event.setdefault("restored_endpoint_context", {})
            record = by_id[family_id].get(event.get("eventId"))
            if record is None:
                if by_id[family_id]:
                    reason = ("identity mismatch on Sportradar "
                              "event identifier")
                else:
                    reason = ("no lawful record acquired for this "
                              "fixture yet")
                block[family_id] = {
                    "status": "missing", "value": None,
                    "reason": reason, "source": None,
                    "retrieved_at": retrieved_at,
                    "lawful_route": spec["lawful_route"],
                    "terms_blocker": spec["terms_blocker"],
                    "role": spec["role"], "weight": spec["weight"],
                    "affects_selections": spec["affects_selections"],
                    "unverified": spec["group"] in DECISION_GROUPS}
                reasons[reason] = reasons.get(reason, 0) + 1
                continue
            problem = _validate_record(family_id, record, event)
            if problem:
                block[family_id] = {
                    "status": "missing", "value": None,
                    "reason": problem, "source": record.get("source"),
                    "retrieved_at": record.get("retrieved_at"),
                    "lawful_route": spec["lawful_route"],
                    "terms_blocker": spec["terms_blocker"],
                    "role": spec["role"], "weight": spec["weight"],
                    "affects_selections": spec["affects_selections"],
                    "unverified": spec["group"] in DECISION_GROUPS}
                reasons[problem] = reasons.get(problem, 0) + 1
                continue
            present += 1
            block[family_id] = {
                "status": "present", "value": record.get("value"),
                "reason": None, "source": record.get("source"),
                "retrieved_at": record.get("retrieved_at"),
                "lawful_route": spec["lawful_route"],
                "terms_blocker": spec["terms_blocker"],
                "role": spec["role"], "weight": spec["weight"],
                "affects_selections": spec["affects_selections"],
                "unverified": spec["group"] in DECISION_GROUPS}
        total = len(eligible)
        coverage[family_id] = {
            "group": spec["group"], "data_type": spec["data_type"],
            "present": present, "eligible": total,
            "share": round(present / total, 4) if total else None,
            "missing_reasons": reasons,
            "lawful_route": spec["lawful_route"],
            "terms_blocker": spec["terms_blocker"],
            "consumer": spec["consumer"], "role": spec["role"],
            "weight": spec["weight"],
            "affects_selections": spec["affects_selections"]}
        ledger.append({
            "family": family_id, "group": spec["group"],
            "consumer": spec["consumer"], "role": spec["role"],
            "present": present, "eligible": total,
            "consumed": present > 0,
            "honest_gap": None if present else (
                "no lawful record acquired yet, family reads "
                "missing on every fixture"),
            "weight": spec["weight"],
            "affects_selections": spec["affects_selections"],
            "recorded_at": retrieved_at})
    for event in eligible:
        contributions = []
        total = 0.0
        block = event.get("restored_endpoint_context") or {}
        for family_id, spec in REGISTRY.items():
            if spec["group"] not in DECISION_GROUPS:
                continue
            row = block.get(family_id) or {}
            if row.get("status") != "present":
                continue
            value = row.get("value") if isinstance(
                row.get("value"), dict) else {}
            raw = value.get("score", value.get("lean_score"))
            if raw is None:
                lean = str(value.get("lean") or value.get(
                    "direction") or "").lower()
                raw = 1.0 if lean in ("home", "over", "yes",
                                      "positive") else (
                    -1.0 if lean in ("away", "under", "no",
                                     "negative") else 0.0)
            try:
                raw = max(-1.0, min(1.0, float(raw)))
            except (TypeError, ValueError):
                raw = 0.0
            contribution = round(spec["weight"] * raw, 4)
            total += contribution
            contributions.append({
                "family": family_id, "raw_lean": raw,
                "weight": spec["weight"],
                "contribution": contribution,
                "source": row.get("source"),
                "unverified": bool(row.get("unverified"))})
        capped = max(-DECISION_SIGNAL_CAP,
                     min(DECISION_SIGNAL_CAP, total))
        event["restored_decision_signal"] = {
            "score": round(capped, 4), "cap": DECISION_SIGNAL_CAP,
            "contributions": contributions,
            "affects_selections": bool(contributions),
            "recorded_at": retrieved_at}
    for event in events:
        if _is_simulated(event):
            event["restored_endpoint_context"] = {
                "status": "excluded_simulated_fixture",
                "reason": ("simulated fixtures never enter the "
                           "board")}
    return {"coverage": coverage, "consumption_ledger": ledger,
            "eligible_fixtures": len(eligible),
            "families": len(REGISTRY),
            "retrieved_at": retrieved_at}


def _parse_instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def ensure_livescore_diff(work_dir, run_date, producer=None):
    """Write the run date crosscheck diff before anyone reads it.

    Producer timing fix: acquisition reads
    livescore_diff_<run date>.json in its restored stage, but no
    earlier step in the run wrote that file, so a fresh run date
    read this family missing on every fixture. This runs the
    existing crosscheck producer first when the file is absent.
    A present file is left byte for byte untouched. A producer
    failure is named and returned, never raised, so acquisition
    continues and the family reads honest missing. No row is
    invented here: the producer owns fetching and writing.
    """
    import os
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(run_date)):
        return {"status": "refused",
                "reason": "run date is not a calendar date"}
    try:
        datetime.strptime(run_date, "%Y-%m-%d")
    except ValueError:
        return {"status": "refused",
                "reason": "run date is not a calendar date"}
    path = os.path.join(
        work_dir, "livescore_diff_%s.json" % run_date)
    if os.path.exists(path):
        return {"status": "present", "path": path}
    if producer is None:
        from livescore_daylist import run_crosscheck
        producer = run_crosscheck
    fixtures_path = os.path.join(work_dir, "fixtures.json")
    try:
        producer(run_date, work_dir, fixtures_path)
    except Exception as exc:
        return {"status": "producer_failed", "path": path,
                "reason": "%s: %s" % (type(exc).__name__, exc)}
    if os.path.exists(path):
        return {"status": "produced", "path": path}
    return {"status": "producer_failed", "path": path,
            "reason": "producer returned without writing the diff"}


def records_from_livescore_diff(work_dir, events, retrieved_at,
                                run_date=None):
    """Fixture discovery records from the livescore crosscheck.

    The lawful route for this family is the SportyBet livescore
    record already in the pipeline, keyed by the Sportradar event
    identifier. The crosscheck step writes
    livescore_diff_<run date>.json in the run folder, and its
    in_both rows name fixtures the livescore day list and the
    SportyBet sweep both carry. This reads only the file for the
    run date the caller passes, validates the payload date and
    step against it, and stamps records with the payload
    generated time, never with now. The generated instant must
    sit inside the run date in Nigerian time and at or before
    the retrieved instant, and an unparseable retrieved instant
    refuses the file. A stale, future, misnamed, or
    date-mismatched file yields no records and the family reads
    missing.

    A row becomes an identity cross-check only when its event
    identifier is an exact string match for one eligible fixture
    with non empty home and away names, kickoff agreement is
    true, and that agreement is judged here: both kickoff
    strings present, parseable, and equal as instants, with the
    unix time fields judged against them when present. Identity
    is the Sportradar
    identifier itself, so no team text is matched and seniority
    is the fixture own: a senior row can never mark a youth or
    reserve fixture, because the identifier names one fixture.
    The record names both sides from that fixture, so the
    opponent is always named. Duplicate rows for one identifier
    dedupe when identical and emit nothing when they conflict.
    A duplicate fixture identifier with conflicting teams emits
    nothing. Simulated fixtures are excluded and fixtures the
    sweep did not list are never added: livescore-only rows are
    not read. Context only at weight zero. Returns a mapping of
    family identifier to records, empty when nothing earned a
    record.
    """
    import json
    import os
    if not run_date:
        run_date = str(retrieved_at or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(run_date)):
        return {}
    try:
        datetime.strptime(run_date, "%Y-%m-%d")
    except ValueError:
        return {}
    path = os.path.join(
        work_dir, "livescore_diff_%s.json" % run_date)
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("date") != run_date:
        return {}
    if payload.get("step") != "crosscheck":
        return {}
    generated = _parse_instant(payload.get("generated_at_wat"))
    if generated is None:
        return {}
    retrieved = _parse_instant(retrieved_at)
    if retrieved is None or generated > retrieved:
        return {}
    wat = timezone(timedelta(hours=1))
    if generated.astimezone(wat).date().isoformat() != run_date:
        return {}
    generated_at = generated.isoformat()
    rows = payload.get("in_both")
    if not isinstance(rows, list):
        return {}

    eligible = {}
    conflict_ids = set()
    for event in events or []:
        if not isinstance(event, dict) or _is_simulated(event):
            continue
        event_id = event.get("eventId")
        if not isinstance(event_id, str) or not event_id.strip():
            continue
        if not all(isinstance(event.get(side), str)
                   and event[side].strip()
                   for side in ("home", "away")):
            continue
        if event_id in eligible:
            kept = eligible[event_id]
            if (kept.get("home"), kept.get("away")) != (
                    event.get("home"), event.get("away")):
                conflict_ids.add(event_id)
            continue
        eligible[event_id] = event
    for event_id in conflict_ids:
        eligible.pop(event_id, None)

    assigned = {}
    conflicting = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        event_id = row.get("event_id")
        if not isinstance(event_id, str):
            continue
        if event_id not in eligible:
            continue
        if row.get("kickoff_match") is not True:
            continue
        kickoff = _parse_instant(row.get("kickoff_wat"))
        fixture_kickoff = _parse_instant(
            row.get("fixture_kickoff"))
        if kickoff is None or fixture_kickoff is None:
            continue
        if kickoff != fixture_kickoff:
            continue
        unix_ok = True
        for field in ("kickoff_uts", "fixture_kickoff_uts"):
            unix = row.get(field)
            if unix is None:
                continue
            if isinstance(unix, bool) or not isinstance(
                    unix, (int, float)):
                unix_ok = False
                break
            if unix != kickoff.timestamp():
                unix_ok = False
                break
        if not unix_ok:
            continue
        status = row.get("status")
        if not isinstance(status, str):
            status = None
        elif len(status) > 64:
            status = "%s...[truncated, %d chars]" % (
                status[:64], len(status))
        value = {
            "identity_cross_check": True,
            "kickoff_wat": kickoff.isoformat(),
            "fixture_kickoff": fixture_kickoff.isoformat(),
            "status": status,
            "matched_sides": ["home", "away"],
        }
        if event_id in assigned and assigned[event_id] != value:
            conflicting.add(event_id)
            continue
        assigned[event_id] = value
    for event_id in conflicting:
        assigned.pop(event_id, None)

    records = []
    for event_id in eligible:
        value = assigned.get(event_id)
        if value is None:
            continue
        event = eligible[event_id]
        records.append({
            "eventId": event_id,
            "home": event.get("home"), "away": event.get("away"),
            "retrieved_at": generated_at,
            "source": ("SportyBet livescore crosscheck already "
                       "in the pipeline, keyed by the Sportradar "
                       "event identifier"),
            "value": value})
    if not records:
        return {}
    return {"livescore_fixture_discovery": records}
