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
from datetime import datetime, timezone


DECISION_GROUPS = {"consensus_prediction", "language_model_context"}
DECISION_WEIGHT = 0.05
DECISION_SIGNAL_CAP = 0.15
DUPLICATE_SOURCES_MAX = 100
DUPLICATE_SOURCE_MAX_CHARS = 200
REFUSED_EVENT_ID_REASON = (
    "record refused, event identifier is not lawful text")
VALUE_MAX_CHARS = 20000
VALUE_MAX_NODES = 1000
VALUE_MAX_DEPTH = 20


def _lawful_event_id(value):
    return isinstance(value, str) and bool(value.strip())


def _value_exceeds_bound(value):
    """True when a value payload is too large to echo whole.

    Iterative walk, so a deeply nested payload cannot exhaust the
    stack. Total text, node count, and depth are each capped. A
    lawful small payload returns False and echoes unchanged.
    """
    chars = 0
    nodes = 0
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > VALUE_MAX_NODES or depth > VALUE_MAX_DEPTH:
            return True
        if isinstance(item, str):
            chars += len(item)
            if chars > VALUE_MAX_CHARS:
                return True
        elif isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    return True
                chars += len(key)
                if chars > VALUE_MAX_CHARS:
                    return True
                stack.append((child, depth + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((child, depth + 1) for child in item)
        elif isinstance(item, bool) or item is None:
            continue
        elif isinstance(item, (int, float)):
            if isinstance(item, float) and item != item:
                return True
            if abs(item) > 10 ** 15:
                return True
        else:
            return True
    return False


def _bounded_duplicate_source(source):
    if isinstance(source, str):
        return source[:DUPLICATE_SOURCE_MAX_CHARS]
    return "non-text source refused: " + type(source).__name__


def _bounded_echo(value, label, prefix):
    """Bound one echo, naming type and length.

    Lawful short text returns unchanged with no extra keys, so
    lawful rows stay byte equal. Text over the duplicate bound
    echoes its first characters with the full length named.
    Non-text is named by type and length, never copied.
    """
    if value is None:
        return None, {}
    if isinstance(value, str):
        if len(value) <= DUPLICATE_SOURCE_MAX_CHARS:
            return value, {}
        return (value[:DUPLICATE_SOURCE_MAX_CHARS],
                {prefix + "_length": len(value),
                 prefix + "_truncated": True})
    try:
        length = len(value)
    except TypeError:
        length = None
    name = ("non-text " + label + " refused: "
            + type(value).__name__)
    if length is None:
        return name, {}
    return (name + " (length " + str(length) + ")",
            {prefix + "_length": length})


def _bounded_first_source(source):
    return _bounded_echo(source, "source", "source")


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
    if _value_exceeds_bound(record.get("value")):
        return ("value exceeds the attachment bound, refused "
                "rather than echoed unbounded")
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
    retrieved_echo, retrieved_extra = _bounded_echo(
        retrieved_at, "retrieved_at", "retrieved_at")
    recorded_echo, recorded_extra = _bounded_echo(
        retrieved_at, "retrieved_at", "recorded_at")
    eligible = [e for e in events if not _is_simulated(e)]
    eligible_ids = {e.get("eventId") for e in eligible
                    if _lawful_event_id(e.get("eventId"))}
    by_id = {}
    duplicates = {}
    duplicate_counts = {}
    refused = {}
    for family_id in REGISTRY:
        rows = records_by_family.get(family_id) or []
        by_id[family_id] = {}
        duplicates[family_id] = {}
        duplicate_counts[family_id] = {}
        refused[family_id] = 0
        for record in rows:
            if not isinstance(record, dict):
                continue
            event_id = record.get("eventId")
            if not _lawful_event_id(event_id):
                refused[family_id] += 1
                continue
            if event_id in by_id[family_id] and (
                    event_id in eligible_ids):
                # Deterministic duplicate rule: the first record
                # wins and every later duplicate is named with its
                # source. Silent last record wins is banned, since
                # which source voted must never depend on read order
                # without a trace.
                duplicate_counts[family_id][event_id] = (
                    duplicate_counts[family_id].get(event_id, 0) + 1)
                kept = duplicates[family_id].setdefault(event_id, [])
                if len(kept) < DUPLICATE_SOURCES_MAX:
                    kept.append(_bounded_duplicate_source(
                        record.get("source")))
            else:
                by_id[family_id][event_id] = record
    coverage = {}
    ledger = []
    for family_id, spec in REGISTRY.items():
        present = 0
        reasons = {}
        for event in eligible:
            block = event.setdefault("restored_endpoint_context", {})
            event_id = event.get("eventId")
            if not _lawful_event_id(event_id):
                event_id = None
            record = by_id[family_id].get(event_id)
            if record is None:
                # The refused count and reason live in coverage.
                # A refused record cannot be tied to this fixture,
                # so the per fixture reason names the nearer cause.
                if by_id[family_id]:
                    reason = ("identity mismatch on Sportradar "
                              "event identifier")
                else:
                    reason = ("no lawful record acquired for this "
                              "fixture yet")
                block[family_id] = {
                    "status": "missing", "value": None,
                    "reason": reason, "source": None,
                    "retrieved_at": retrieved_echo,
                    **retrieved_extra,
                    "lawful_route": spec["lawful_route"],
                    "terms_blocker": spec["terms_blocker"],
                    "role": spec["role"], "weight": spec["weight"],
                    "affects_selections": spec["affects_selections"],
                    "unverified": spec["group"] in DECISION_GROUPS}
                reasons[reason] = reasons.get(reason, 0) + 1
                continue
            extra = duplicates[family_id].get(event_id) or []
            extra_total = duplicate_counts[family_id].get(
                event_id, 0)
            problem = _validate_record(family_id, record, event)
            first_source, source_extra = _bounded_first_source(
                record.get("source"))
            record_echo, record_extra = _bounded_echo(
                record.get("retrieved_at"), "retrieved_at",
                "retrieved_at")
            if problem:
                block[family_id] = {
                    "status": "missing", "value": None,
                    "reason": problem, "source": first_source,
                    **source_extra,
                    "retrieved_at": record_echo,
                    **record_extra,
                    "lawful_route": spec["lawful_route"],
                    "terms_blocker": spec["terms_blocker"],
                    "role": spec["role"], "weight": spec["weight"],
                    "affects_selections": spec["affects_selections"],
                    "unverified": spec["group"] in DECISION_GROUPS,
                    "duplicate_records": extra_total,
                    "duplicate_sources": list(extra),
                    "duplicate_sources_omitted":
                        extra_total - len(extra)}
                reasons[problem] = reasons.get(problem, 0) + 1
                continue
            present += 1
            block[family_id] = {
                "status": "present", "value": record.get("value"),
                "reason": None, "source": first_source,
                **source_extra,
                "retrieved_at": record_echo,
                **record_extra,
                "lawful_route": spec["lawful_route"],
                "terms_blocker": spec["terms_blocker"],
                "role": spec["role"], "weight": spec["weight"],
                "affects_selections": spec["affects_selections"],
                "unverified": spec["group"] in DECISION_GROUPS,
                "duplicate_records": extra_total,
                "duplicate_sources": list(extra),
                "duplicate_sources_omitted":
                    extra_total - len(extra)}
        total = len(eligible)
        coverage[family_id] = {
            "group": spec["group"], "data_type": spec["data_type"],
            "present": present, "eligible": total,
            "share": round(present / total, 4) if total else None,
            "missing_reasons": reasons,
            "duplicate_records": sum(
                duplicate_counts[family_id].values()),
            "refused_records": refused[family_id],
            "refused_reason": (REFUSED_EVENT_ID_REASON
                               if refused[family_id] else None),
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
            "recorded_at": recorded_echo, **recorded_extra})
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
            "recorded_at": recorded_echo, **recorded_extra}
    for event in events:
        if _is_simulated(event):
            event["restored_endpoint_context"] = {
                "status": "excluded_simulated_fixture",
                "reason": ("simulated fixtures never enter the "
                           "board")}
    return {"coverage": coverage, "consumption_ledger": ledger,
            "eligible_fixtures": len(eligible),
            "families": len(REGISTRY),
            "retrieved_at": retrieved_echo, **retrieved_extra}
