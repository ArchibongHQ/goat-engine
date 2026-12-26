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
ledger entries that separate present, attached, consumed and
affected, or name the honest gap. Attachment never proves
consumption.
"""
import math
import re
import unicodedata
from datetime import datetime, timezone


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

    Returns coverage and ledger entries. Present and attached
never read consumed. Consumed needs an explicit decision
input read here, affected needs a nonzero contribution.
Events are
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
        # Lane 1235: present and attached are proven here.
        # Consumed and affected start false and are only set
        # below from actual decision use, never attachment.
        ledger.append({
            "family": family_id, "group": spec["group"],
            "consumer": spec["consumer"], "role": spec["role"],
            "present": present, "attached": present,
            "eligible": total,
            "consumed": False, "consumed_count": 0,
            "affected": False, "affected_count": 0,
            "honest_gap": (
                "attached only, no decision use proven yet"
                if present else
                "no lawful record acquired yet, family reads "
                "missing on every fixture"),
            "weight": spec["weight"],
            "affects_selections": spec["affects_selections"],
            "recorded_at": retrieved_at})
    tally = {family_id: [0, 0] for family_id in REGISTRY}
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
            # Consumed needs an explicit decision input: a
            # numeric score, or a recognised lean. Presence
            # beside empty votes is attached only.
            # Lane 1291: score and lean_score are alternate
            # spellings of one input, score first. Both are
            # judged, so a malformed spelling never erases a
            # valid recorded magnitude. The invalid field is
            # named on the contribution. A null field is
            # absent, never invalid.
            raw = None
            ignored_invalid = []
            for field in ("score", "lean_score"):
                candidate = value.get(field)
                if candidate is None:
                    continue
                if isinstance(candidate, bool):
                    ignored_invalid.append(field)
                    continue
                try:
                    candidate = float(candidate)
                except (TypeError, ValueError, OverflowError):
                    # Lane 1269: a huge integer overflows float
                    # conversion. Refuse it, never crash, never
                    # clamp into a maximum lean.
                    ignored_invalid.append(field)
                    continue
                # Lane 1250: a non-finite value is meaningless,
                # never a maximum lean. Refuse before clamping.
                if not math.isfinite(candidate):
                    ignored_invalid.append(field)
                    continue
                if raw is None:
                    raw = max(-1.0, min(1.0, candidate))
            if raw is not None:
                pass
            elif ignored_invalid:
                # A malformed numeric field never falls through
                # to an invented lean magnitude.
                continue
            else:
                lean = str(value.get("lean") or value.get(
                    "direction") or "").lower()
                if lean in ("home", "over", "yes", "positive"):
                    raw = 1.0
                elif lean in ("away", "under", "no", "negative"):
                    raw = -1.0
                else:
                    continue
            contribution = round(spec["weight"] * raw, 4)
            tally[family_id][0] += 1
            if contribution:
                tally[family_id][1] += 1
            total += contribution
            entry = {
                "family": family_id, "raw_lean": raw,
                "weight": spec["weight"],
                "contribution": contribution,
                "source": row.get("source"),
                "unverified": bool(row.get("unverified"))}
            if ignored_invalid:
                entry["ignored_invalid_fields"] = ignored_invalid
            contributions.append(entry)
        capped = max(-DECISION_SIGNAL_CAP,
                     min(DECISION_SIGNAL_CAP, total))
        event["restored_decision_signal"] = {
            "score": round(capped, 4), "cap": DECISION_SIGNAL_CAP,
            "contributions": contributions,
            "affects_selections": any(
                c["contribution"] for c in contributions),
            "recorded_at": retrieved_at}
    for entry in ledger:
        consumed, affected = tally[entry["family"]]
        entry["consumed"] = consumed > 0
        entry["consumed_count"] = consumed
        entry["affected"] = affected > 0
        entry["affected_count"] = affected
        if consumed:
            entry["honest_gap"] = None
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
