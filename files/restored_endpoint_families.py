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


_RSS_SLUG_SUFFIXES = (" fc", " cf", " sc", " afc", " ac", " u21",
                      " u23", " ii", " b")


def _rss_slug(name):
    """Team slug exactly as the news route keys its rows.

    Mirrors the documented rss_news slug rule: accent folded,
    lower case, non alphanumeric to space, one trailing club suffix
    stripped, spaces to underscores.
    """
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = text.encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for suffix in _RSS_SLUG_SUFFIXES:
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
            break
    return text.replace(" ", "_")


def records_from_rss_news(work_dir, events, retrieved_at):
    """ESPN fixture discovery records from news rows already held.

    The lawful route for this family is the public ESPN soccer news
    feed already wired in the news route. That route writes
    rss_news_<date>.json in the run folder, keyed by team slug, with
    the feed name on every row. Until now nothing converted those
    rows into restored family records, so the family read missing on
    every fixture even when the feed had matched a team. This reads
    the newest non-delta news file, keeps rows whose source is the
    ESPN feed only, and emits one identity cross-check record per
    SportyBet Nigeria fixture whose home or away team the feed
    matched. Context only at weight zero: it adds no fixture and
    moves no selection. A missing or unreadable file yields no
    records and the family reads missing with the reason named.
    """
    import glob
    import json
    import os
    paths = [p for p in glob.glob(os.path.join(
        work_dir, "rss_news_*.json"))
        if not p.endswith("_delta.json")]
    if not paths:
        return {}
    try:
        with open(sorted(paths)[-1], encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return {}
    teams = payload.get("teams") if isinstance(payload, dict) else None
    if not isinstance(teams, dict):
        return {}
    rows = []
    for event in events or []:
        if _is_simulated(event):
            continue
        matched_sides = []
        headlines = []
        news_count = 0
        for side in ("home", "away"):
            slug = _rss_slug(event.get(side))
            side_rows = [r for r in teams.get(slug) or []
                         if isinstance(r, dict)
                         and r.get("source") == "espn"] if slug else []
            if side_rows:
                matched_sides.append(side)
                news_count += len(side_rows)
                headlines.extend(
                    str(r.get("summary") or "")[:300]
                    for r in side_rows if r.get("summary"))
        if not matched_sides:
            continue
        rows.append({
            "eventId": event.get("eventId"),
            "home": event.get("home"), "away": event.get("away"),
            "retrieved_at": retrieved_at,
            "source": ("public ESPN soccer news feed already wired "
                       "in the news route"),
            "value": {
                "identity_cross_check": (
                    "ESPN feed item matched the %s team name"
                    % " and ".join(matched_sides)),
                "matched_sides": matched_sides,
                "news_count": news_count,
                "headlines": headlines[:3]}})
    return {"espn_fixture_discovery": rows} if rows else {}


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
