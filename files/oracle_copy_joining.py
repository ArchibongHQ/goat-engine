#!/usr/bin/env python3
"""Joining plumbing around Peter Oracle code copied as is.

The owner ordered on 21 December 2026 that his Oracle code for the
consensus and prediction sources and the language model information
sources be copied verbatim, byte for byte, with no rewrite, and that
new writing is limited to the parts that make the copied code work
properly with the current GOAT plumbing. This module is that joining
work only. It never edits, disables, or reimplements the copied code
in the oracle_imported tree. It verifies every copied file against
the hash manifest, names which copied files serve each decision
family, and reads output records the copied tools wrote in the run
folder into the restored endpoint record shape so the named decision
weights in decision_sources can move probability, market selection,
confidence, and slip ranking.

The language model families are provenance audit only at this
bridge: no model odds estimate enters as a decision input here,
and whether either family should ever vote is the owner rule
decision, not decided in this module. Booking uses exact
SportyBet Nigeria offered legs only,
because a code can only load a leg the bookmaker offers. Any terms
risk found while wiring in is named plainly for the owner with the
exact source and exact risk, and the owner decision governs. The
three discarded plumbing sources stay out: the Apify Flashscore
actor, the OpenWeather configuration key, and the OpenClaw gateway.
"""
import hashlib
import json
import os
import re

COPIED_FILES = {
    "betfair_exchange": ["tools/scrape_live_odds.py"],
    "live_odds_consensus": ["tools/scrape_live_odds.py"],
    "perplexity_platform_predictions": [
        "tools/scrape_platform_predictions.py"],
    "fixture_intel_panel": [
        "tools/fixture_intel/sources.py",
        "tools/fixture_intel/search_llm.py"],
    "google_ai_mode": [
        "tools/scrape_google_ai.py",
        "tools/fetch_injuries_aimode.py",
        "tools/fetch_stats_aimode.py",
        "tools/fetch_xg_fallback.py",
        "tools/fetch_player_rates.py",
        "tools/fetch_referee_aimode.py",
        "tools/verifier_web_evidence.py"],
    "gemini_odds_gap_fill": [
        "packages/llm/src/callGemini.ts",
        "packages/llm/src/callOdds.ts"],
}

# Output files the copied tools write, read back as decision records.
OUTPUT_FILES = {
    "betfair_exchange": "betfair_exchange.json",
    "live_odds_consensus": "live_odds_consensus.json",
    "perplexity_platform_predictions": "platform_predictions.json",
    "fixture_intel_panel": "fixture_intel.json",
    "google_ai_mode": "google_ai_mode.json",
    "gemini_odds_gap_fill": "gemini_odds_estimates.json",
}

TERMS_RISKS = {
    "betfair_exchange": (
        "Betfair exchange route in the copied scrape_live_odds code "
        "claims public access without authentication. That claim was "
        "not verified in the audit, so the exact risk is a terms "
        "breach if authenticated access is required."),
    "live_odds_consensus": (
        "Live odds consensus route in the copied scrape_live_odds "
        "code scrapes Flashscore, BetExplorer, Sofascore, and "
        "OneFootball pages. The exact risk is source terms and bot "
        "checks on each scraped site."),
    "perplexity_platform_predictions": (
        "Platform predictions route in the copied code uses the "
        "paid Perplexity service and names prediction platforms in "
        "its prompt. The exact risk is paid service cost and "
        "platform terms."),
    "fixture_intel_panel": (
        "Fixture intelligence panel route in the copied code reads "
        "prediction and statistics sites through a language model "
        "search route. The exact risk is scrape terms on each panel "
        "site, and one panel site already answered with a forbidden "
        "response in the audit record."),
    "google_ai_mode": (
        "Google AI Mode route in the copied code scrapes a search "
        "surface through a browser session. The exact risk is "
        "search service terms, captcha stops, and language model "
        "prose that may be wrong while sounding exact."),
    "gemini_odds_gap_fill": (
        "Gemini route in the copied code uses the paid or quota "
        "Gemini service and estimates odds where a price is missing. "
        "The exact risk is service cost and an invented estimate "
        "being read as a real price, so booking stays on exact "
        "SportyBet Nigeria offered legs only."),
}


def imported_root(base=None):
    if base:
        return base
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "oracle_imported")


def verify_copied_files(base=None):
    """Return faults where a copied file hash differs from manifest."""
    root = imported_root(base)
    manifest_path = os.path.join(root, "MANIFEST.json")
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except Exception as error:
        return ["manifest unreadable: %s" % error]
    recorded = manifest.get("files") or {}
    faults = []
    for family, names in COPIED_FILES.items():
        for name in names:
            path = os.path.join(root, name)
            if not os.path.exists(path):
                faults.append("%s missing for %s" % (name, family))
                continue
            with open(path, "rb") as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()
            if recorded.get(name) != digest:
                faults.append(
                    "%s hash mismatch for %s" % (name, family))
    return faults


# Lane 1192: the two language model families are provenance audit
# only at this bridge. The copied Perplexity writer caches rows keyed
# "home_slug|away_slug" holding platform prediction lists, a shape
# the event identifier reader never matched, so the family read
# missing on every fixture. The copied Gemini code returns odds in
# memory and writes no file, and a model price must never enter
# here, because odds reach analysis through bookmaker prices and
# expected goals through their own validated path. Both bridges
# refuse odds and expected goals fields by name so nothing is
# counted twice, and no lean, score, or probability is emitted, so
# presence is truthful context and no pick moves on it alone.
_ODDS_KEYS = {"odds", "price", "odds_by_outcome", "book_odds",
              "exchange_odds", "fair_probs", "probabilities",
              "probs", "outcome_probs", "probability", "prob",
              "estimated_probability",
              "odds_estimate_probability", "lean_probability"}
_XG_KEYS = {"xg", "xg_home", "xg_away", "expected_goals",
            "expected_goals_home", "expected_goals_away"}


def _team_slug(team):
    # Interop with the copied writer cache key format only.
    text = re.sub(r"[^\w]|_", "_", str(team or "").lower().strip(),
                  flags=re.UNICODE)
    return re.sub(r"_{2,}", "_", text).strip("_")


def _bounded(value):
    # Refusals are noted verbatim by acquisition, so an echoed
    # key or identifier is bounded with its full length named.
    text = str(value)
    if len(text) <= 64:
        return text
    return "%s... (full length %d)" % (text[:64], len(text))


def _banned_field(value):
    if not isinstance(value, dict):
        return None
    keys = {str(k).lower() for k in value}
    if keys & _XG_KEYS:
        return "expected goals field refused at this bridge"
    if keys & _ODDS_KEYS:
        return "odds field refused at this bridge"
    return None


def _record(family, filename, event, retrieved_at, value):
    return {"eventId": event.get("eventId"),
            "home": event.get("home"), "away": event.get("away"),
            "retrieved_at": retrieved_at,
            "source": "copied Oracle code output, %s" % filename,
            "terms_risk": TERMS_RISKS[family], "value": value}


def _perplexity_rows(payload, events, retrieved_at, filename,
                     refuse):
    family = "perplexity_platform_predictions"
    if isinstance(payload, dict) and "predictions" in payload:
        stamp = str(payload.get("date") or "")[:10]
        if stamp and stamp != str(retrieved_at)[:10]:
            refuse(family, "stale platform predictions dated %s"
                   % stamp)
            return []
        payload = payload.get("predictions")
    if not isinstance(payload, dict):
        refuse(family, "malformed platform predictions payload")
        return []
    by_slug = {}
    for event in events or []:
        key = "%s|%s" % (_team_slug(event.get("home")),
                         _team_slug(event.get("away")))
        by_slug.setdefault(key, []).append(event)
    rows = []
    for key, preds in payload.items():
        matches = by_slug.get(key) or []
        if not matches:
            refuse(family, "outside fixture universe: %s" % _bounded(key))
            continue
        if len(matches) > 1:
            refuse(family, "ambiguous slug fixture: %s" % _bounded(key))
            continue
        if not isinstance(preds, list) or not preds:
            refuse(family, "malformed prediction list: %s" % _bounded(key))
            continue
        counts = {"H": 0, "D": 0, "A": 0}
        ou_counts = {"over": 0, "under": 0}
        btts_counts = {"yes": 0, "no": 0}
        platforms = []
        problem = None
        for pred in preds:
            if not isinstance(pred, dict):
                problem = "malformed prediction row"
                break
            problem = _banned_field(pred)
            if problem:
                break
            platform = pred.get("platform")
            pick = pred.get("pred1x2")
            ou = pred.get("ou25Lean")
            btts = pred.get("bttsLean")
            if (not isinstance(platform, str) or not platform
                    or not isinstance(pick, str) or pick not in counts
                    or ou not in (None, "over", "under")
                    or btts not in (None, "yes", "no")):
                problem = "malformed prediction row"
                break
            platforms.append(platform)
            counts[pick] += 1
            if ou:
                ou_counts[ou] += 1
            if btts:
                btts_counts[btts] += 1
        if problem:
            refuse(family, "%s: %s" % (problem, _bounded(key)))
            continue
        rows.append(_record(family, filename, matches[0],
                            retrieved_at, {
                                "platform_count": len(platforms),
                                "platforms": platforms,
                                "pred1x2_counts": counts,
                                "ou25_counts": ou_counts,
                                "btts_counts": btts_counts}))
    return rows


def _gemini_rows(payload, events, retrieved_at, filename, refuse):
    family = "gemini_odds_gap_fill"
    if not isinstance(payload, dict):
        refuse(family, "malformed gemini estimates payload")
        return []
    by_id = {event.get("eventId"): event for event in events or []}
    rows = []
    for event_id, value in payload.items():
        event = by_id.get(event_id)
        if event is None:
            refuse(family, "outside fixture universe: %s"
                   % _bounded(event_id))
            continue
        if not isinstance(value, dict) or not value:
            refuse(family, "malformed gemini record: %s" % _bounded(event_id))
            continue
        problem = _banned_field(value)
        if problem is None and all(
                isinstance(value.get(k), (int, float))
                and not isinstance(value.get(k), bool)
                for k in ("home", "draw", "away")):
            problem = "odds field refused at this bridge"
        if problem:
            refuse(family, "%s: %s" % (problem, _bounded(event_id)))
            continue
        stamp = str(value.get("date")
                    or value.get("retrieved_at") or "")[:10]
        if stamp and stamp != str(retrieved_at)[:10]:
            refuse(family, "stale gemini record dated %s: %s"
                   % (stamp, _bounded(event_id)))
            continue
        context = {}
        sources = value.get("sources")
        if sources is not None:
            if (not isinstance(sources, list) or not sources
                    or not all(isinstance(s, str) and s
                               for s in sources)):
                refuse(family, "malformed gemini sources: %s"
                       % _bounded(event_id))
                continue
            context["sources"] = sources
        confidence = value.get("confidence")
        if confidence is not None:
            if (isinstance(confidence, bool)
                    or not isinstance(confidence, (int, float))
                    or not 0.0 <= float(confidence) <= 1.0):
                refuse(family, "malformed gemini confidence: %s"
                       % _bounded(event_id))
                continue
            context["confidence"] = float(confidence)
        briefing = value.get("briefing")
        if briefing is not None:
            if not isinstance(briefing, str) or not briefing:
                refuse(family, "malformed gemini briefing: %s"
                       % _bounded(event_id))
                continue
            context["briefing"] = briefing[:300]
        if not context:
            refuse(family, "malformed gemini record, no audit "
                           "context: %s" % _bounded(event_id))
            continue
        rows.append(_record(family, filename, event, retrieved_at,
                            context))
    return rows


def records_from_copied_outputs(work_dir, events, retrieved_at,
                                refusals=None):
    """Decision records from output files the copied tools wrote.

    Each output file maps a Sportradar event identifier to the value
    record the copied tool produced, except the Perplexity cache,
    which keys platform prediction lists by team slug pair and is
    bridged to exact fixtures here. Records for fixtures outside
    the SportyBet Nigeria event list are dropped, because SportyBet
    Nigeria is the only fixture universe. A missing output file
    yields no record for that family and changes nothing. Named
    refusals for the two language model families are appended to
    the refusals list when one is passed.
    """
    def refuse(family, reason):
        if refusals is not None:
            refusals.append("%s: %s" % (family, reason))

    by_id = {event.get("eventId"): event for event in events or []}
    records = {}
    for family, filename in OUTPUT_FILES.items():
        path = os.path.join(work_dir, filename)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            if family in ("perplexity_platform_predictions",
                          "gemini_odds_gap_fill"):
                refuse(family, "unreadable output file %s"
                       % filename)
            continue
        if family == "perplexity_platform_predictions":
            rows = _perplexity_rows(payload, events, retrieved_at,
                                    filename, refuse)
        elif family == "gemini_odds_gap_fill":
            rows = _gemini_rows(payload, events, retrieved_at,
                                filename, refuse)
        else:
            rows = []
            items = payload.items() if isinstance(
                payload, dict) else []
            for event_id, value in items:
                event = by_id.get(event_id)
                if event is None or not isinstance(value, dict):
                    continue
                rows.append(_record(family, filename, event,
                                    retrieved_at, value))
        if rows:
            records[family] = rows
    return records
