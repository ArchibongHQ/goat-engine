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

The odds estimate route is approved by the owner as a decision
input. Booking uses exact SportyBet Nigeria offered legs only,
because a code can only load a leg the bookmaker offers. Any terms
risk found while wiring in is named plainly for the owner with the
exact source and exact risk, and the owner decision governs. The
three discarded plumbing sources stay out: the Apify Flashscore
actor, the OpenWeather configuration key, and the OpenClaw gateway.
"""
import hashlib
import json
import os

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


# Fields that must never cross the Google AI Mode bridge. Expected
# goals reach analysis through their own validated path and odds
# through bookmaker prices, so carrying either here would count the
# same evidence twice. The set names every key the decision vote
# reads, in canonical form, so no vote-bearing value enters under a
# pair name, a probability name, or a lean name either.
_BRIDGE_REFUSED_FIELDS = (
    "expected_goals", "xg", "odds", "price", "prices",
    "fair_probs", "probability", "xg_home", "xg_away",
    "expected_goals_home", "expected_goals_away", "xg_for",
    "xg_against", "probabilities", "probs", "outcome_probs",
    "odds_by_outcome", "book_odds", "exchange_odds", "prob",
    "estimated_probability", "odds_estimate_probability",
    "odds_estimate", "lean", "direction", "lean_probability")


def _canonical_field(name):
    """Field name folded for judgement: case, padding, and
    separators never change what a field is."""
    return "".join(ch for ch in str(name).lower()
                   if ch.isalnum())


_BRIDGE_REFUSED_CANONICAL = frozenset(
    _canonical_field(name) for name in _BRIDGE_REFUSED_FIELDS)


def _bounded(value, limit=64):
    """Echoed identifiers stay bounded, with length named."""
    text = str(value)
    if len(text) <= limit:
        return text
    return "%s... (%d characters)" % (text[:limit], len(text))


def _google_ai_mode_summary_rows(payload, by_id, retrieved_at,
                                 refusals):
    """Records from the run summary google_ai_mode.py writes.

    The writer lands a summary object, not a map from event
    identifier to value, so the generic reader yielded zero records
    from it. This bridge reads its consumption_records: one record
    per exact SportyBet Nigeria fixture carrying the accepted
    validated fields, provenance retained in the record source for
    audit. No tag and no penalty ride in the value, and no score or
    lean is invented, so presence is truthful context and nothing
    moves a pick on a count alone. Zero accepted yields no record,
    so the family reads honestly missing, and a well formed zero
    accepted row without a fixture identifier is skipped quietly
    with no refusal, because it accepted nothing and refusal
    noise hides real refusals. A broken shape row, and an
    accepted row without a fixture identifier, refuse by name
    into refusals, as do malformed and stale shapes.
    """
    if not isinstance(payload, dict) or not isinstance(
            payload.get("consumption_records"), list):
        refusals.append(
            "google_ai_mode summary malformed: consumption_records "
            "is not a list")
        return []
    summary_date = str(payload.get("date") or "")
    retrieved_date = str(retrieved_at or "")[:10]
    if summary_date != retrieved_date:
        refusals.append(
            "google_ai_mode summary stale: date %s beside retrieved "
            "%s" % (summary_date or "missing",
                    retrieved_date or "missing"))
        return []
    grouped = {}
    for row in payload["consumption_records"]:
        if not isinstance(row, dict):
            refusals.append(
                "google_ai_mode summary malformed: consumption row "
                "is not an object")
            continue
        event_id = row.get("eventId")
        field = row.get("field")
        accepted = row.get("accepted")
        if not isinstance(field, str) or not field:
            refusals.append(
                "google_ai_mode summary malformed: consumption row "
                "field is %s, it must be a named string"
                % type(field).__name__)
            continue
        if isinstance(accepted, bool) or not isinstance(
                accepted, int) or accepted < 0:
            refusals.append(
                "google_ai_mode summary malformed: accepted count "
                "for %s is not a whole number at or above zero"
                % _bounded(field))
            continue
        counts = {}
        malformed_count = None
        for name in ("answered", "parsed"):
            count = row.get(name)
            if count is not None and (
                    isinstance(count, bool)
                    or not isinstance(count, int) or count < 0):
                malformed_count = name
                break
            counts[name] = count
        if malformed_count is not None:
            refusals.append(
                "google_ai_mode summary malformed: %s count for "
                "%s is not a whole number at or above zero"
                % (malformed_count, _bounded(field)))
            continue
        if event_id is not None \
                and not isinstance(event_id, str):
            refusals.append(
                "google_ai_mode summary malformed: consumption row "
                "event identifier is %s, it must be a named string"
                % type(event_id).__name__)
            continue
        if accepted == 0:
            continue
        if not event_id:
            refusals.append(
                "google_ai_mode summary malformed: consumption row "
                "event identifier is %s and field is %s, both "
                "must be named strings"
                % (type(event_id).__name__,
                   type(field).__name__))
            continue
        if _canonical_field(field) in _BRIDGE_REFUSED_CANONICAL:
            refusals.append(
                "google_ai_mode bridge refused field %s: it reaches "
                "analysis through its own path, never counted twice"
                % _bounded(field))
            continue
        event = by_id.get(event_id)
        if event is None:
            refusals.append(
                "google_ai_mode bridge refused event %s: outside "
                "the SportyBet Nigeria fixture universe"
                % _bounded(event_id))
            continue
        unit_id = row.get("unit_id")
        if not isinstance(unit_id, (str, int)) \
                or isinstance(unit_id, bool):
            unit_id = None
        grouped.setdefault(event_id, []).append({
            "field": field,
            "unit_id": unit_id,
            "accepted": accepted,
            "answered": counts["answered"],
            "parsed": counts["parsed"]})
    rows = []
    for event_id, fields in grouped.items():
        event = by_id[event_id]
        rows.append({
            "eventId": event_id,
            "home": event.get("home"),
            "away": event.get("away"),
            "retrieved_at": retrieved_at,
            "source": ("copied Oracle code output, "
                       "google_ai_mode.json summary dated %s, "
                       "generated %s"
                       % (_bounded(summary_date),
                          _bounded(payload.get("generatedAt")
                                   or "unknown"))),
            "terms_risk": TERMS_RISKS["google_ai_mode"],
            "value": {"fields": fields}})
    return rows


def records_from_copied_outputs(work_dir, events, retrieved_at,
                                refusals=None):
    """Decision records from output files the copied tools wrote.

    Each output file maps a Sportradar event identifier to the value
    record the copied tool produced, except google_ai_mode.json,
    which the writer lands as a run summary and which the summary
    bridge above converts. Records for fixtures outside the
    SportyBet Nigeria event list are dropped, because SportyBet
    Nigeria is the only fixture universe. A missing output file
    yields no record for that family and changes nothing. Named
    refusals are appended to refusals when the caller passes a list.
    """
    if refusals is None:
        refusals = []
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
            if family == "google_ai_mode":
                refusals.append(
                    "google_ai_mode summary malformed: file cannot "
                    "be read as JSON")
            continue
        if family == "google_ai_mode" and isinstance(
                payload, dict) and "consumption_records" in payload:
            rows = _google_ai_mode_summary_rows(
                payload, by_id, retrieved_at, refusals)
            if rows:
                records[family] = rows
            continue
        rows = []
        items = payload.items() if isinstance(payload, dict) else []
        for event_id, value in items:
            event = by_id.get(event_id)
            if event is None or not isinstance(value, dict):
                continue
            if family == "google_ai_mode":
                refused = [k for k in value
                           if _canonical_field(k)
                           in _BRIDGE_REFUSED_CANONICAL]
                if refused:
                    refusals.append(
                        "google_ai_mode bridge refused field %s: "
                        "it reaches analysis through its own path, "
                        "never counted twice"
                        % _bounded(refused[0]))
                    continue
            rows.append({
                "eventId": event_id,
                "home": event.get("home"),
                "away": event.get("away"),
                "retrieved_at": retrieved_at,
                "source": "copied Oracle code output, %s" % filename,
                "terms_risk": TERMS_RISKS[family],
                "value": value})
        if rows:
            records[family] = rows
    return records
