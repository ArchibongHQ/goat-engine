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
folder into the restored endpoint record shape. Under the consensus
fence of 28 December 2026 the Perplexity and Gemini records are audit
only at weight zero, stamped audit_only, while the voting families use
their named weights in decision_sources to move probability, market
selection, confidence, and slip ranking.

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


def records_from_copied_outputs(work_dir, events, retrieved_at):
    """Decision records from output files the copied tools wrote.

    Each output file maps a Sportradar event identifier to the value
    record the copied tool produced. Records for fixtures outside
    the SportyBet Nigeria event list are dropped, because SportyBet
    Nigeria is the only fixture universe. A missing output file
    yields no record for that family and changes nothing.
    """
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
            continue
        rows = []
        items = payload.items() if isinstance(payload, dict) else []
        for event_id, value in items:
            event = by_id.get(event_id)
            if event is None or not isinstance(value, dict):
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
