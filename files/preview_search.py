#!/usr/bin/env python3
"""Guarded preview-search pass (rule 16) with a credit circuit-break.

Why this module exists (14 Dec 2026): the day's preview pass searched
16/107 fixtures, exhausted the Firecrawl Cloud plan credits, then logged
66 consecutive out-of-credits (402) failures with no circuit-break and
left 25 fixtures unattempted. The 92 fixtures with no completed search
were recorded previews_found=0, which reads as "no previews exist" when
the truth is "not attempted", and the 15 recorded counts of 17-20 were
raw search-result counts at the limit cap, not vetted preview counts.
There was no preview-search code in the repo at all: the pass was an
ad-hoc loop, so none of these guards existed at the origin.

Credit maths: Firecrawl search costs 2 credits per 10 results. One
search per fixture at limit 10 therefore costs 2 credits per fixture
(107 fixtures = 214 credits); at limit 20 it costs 4 per fixture
(107 = 428 credits, 43% of a 1,000-credit month in one day -- that is
how the plan died). DEFAULT_LIMIT is 10 for exactly this reason.

Contract for callers (cron / analysis agent):
  * Inject `search_fn(query, limit) -> list[dict]` (title/url keys) and
    `credit_fn() -> int | None` (remaining credits) from the registered
    connector. This module never reads a key or token itself.
  * Pre-flight: if remaining credits are unknown or zero, NO keyed call
    is made; every fixture goes to the fallback queue instead
    (fail-open to fallback, never burn). If credits cover only part of
    the pass, only the affordable prefix is searched keyed and the
    overflow is queued.
  * Circuit-break: the first 402 / out-of-credits error stops all
    further keyed calls. The failed fixture and everything after it are
    recorded not-attempted-credit and queued for the free fallback
    (browser.search, vetted/deduped count only).
  * Honest recording: a fixture that was not searched gets
    previews_found=None (never 0, which would claim absence),
    preview_status="not-attempted-credit" and
    preview_note="Not publicly available". That is a ranking penalty
    only; it never blocks analysis or selection.
  * previews_found is the VETTED count (deduped by domain, odds /
    live-score / fixture-list pages excluded). The raw result count is
    kept separately as raw_result_count and is never stored as
    previews_found.
"""
import json
import math
import os
from urllib.parse import urlparse

DEFAULT_LIMIT = 10
CREDITS_PER_10_RESULTS = 2
NOT_PUBLICLY_AVAILABLE = "Not publicly available"

# Pages that are never previews, however relevant they look.
_EXCLUDED_MARKERS = ("odds", "livescore", "live-score", "fixtures",
                     "fixture-list", "betting-tips-odds")


def estimate_credits(n_fixtures, limit=DEFAULT_LIMIT):
    """Credits for one search per fixture: 2 per 10 results, rounded up
    per search (limit 10 -> 2/fixture, limit 20 -> 4/fixture)."""
    per_fixture = math.ceil(limit / 10) * CREDITS_PER_10_RESULTS
    return n_fixtures * per_fixture


def is_credit_error(exc):
    """True for a 402 / out-of-credits failure in any common shape."""
    text = str(exc).lower()
    return ("402" in text or "out_of_credits" in text
            or "out of credits" in text or "insufficient credit" in text
            or "no credits" in text)


def vet_results(results):
    """Vetted previews from raw search results: one per domain, with
    odds / live-score / fixture-list pages excluded. Raw count is the
    caller's to record separately; it is never the preview count."""
    seen_domains = set()
    vetted = []
    for r in results or []:
        url = (r.get("url") or "").strip()
        if not url:
            continue
        haystack = (url + " " + (r.get("title") or "")).lower()
        if any(m in haystack for m in _EXCLUDED_MARKERS):
            continue
        domain = urlparse(url).netloc.lower().removeprefix("www.")
        if not domain or domain in seen_domains:
            continue
        seen_domains.add(domain)
        vetted.append({"title": r.get("title"), "url": url,
                       "domain": domain})
    return vetted


def _not_attempted(fixture, reason):
    return {
        "eventId": fixture.get("eventId"),
        "query": fixture.get("query"),
        "preview_status": "not-attempted-credit",
        "previews_found": None,
        "vetted_preview_count": None,
        "raw_result_count": None,
        "previews": [],
        "preview_note": NOT_PUBLICLY_AVAILABLE,
        "fallback_reason": reason,
    }


def run_preview_pass(fixtures, search_fn, credit_fn=None,
                     limit=DEFAULT_LIMIT, fallback_queue_path=None):
    """Run one guarded preview pass. Returns {records, fallback_queue,
    summary}. Never raises for credit failures; a non-credit search
    error is recorded per fixture and that fixture is queued."""
    fixtures = list(fixtures)
    per_fixture = estimate_credits(1, limit)

    # --- pre-flight credit gate: unknown/zero never burns a call ---
    affordable = len(fixtures)
    preflight_reason = None
    if credit_fn is not None:
        try:
            remaining = credit_fn()
        except Exception:
            remaining = None
        if remaining is None:
            affordable, preflight_reason = 0, "preflight-credit-unknown"
        elif remaining <= 0:
            affordable, preflight_reason = 0, "preflight-zero-credits"
        elif remaining < estimate_credits(len(fixtures), limit):
            affordable = int(remaining) // per_fixture
            preflight_reason = "preflight-insufficient-credits"

    records, queue = [], []
    broken = False
    for i, fixture in enumerate(fixtures):
        if broken or i >= affordable:
            reason = ("circuit-break-402" if broken
                      else preflight_reason or "preflight-insufficient-credits")
            rec = _not_attempted(fixture, reason)
            records.append(rec)
            queue.append({"eventId": rec["eventId"], "query": rec["query"],
                          "reason": reason})
            continue
        try:
            results = search_fn(fixture.get("query"), limit)
        except Exception as exc:
            if is_credit_error(exc):
                # First 402 breaks the circuit: no repeat keyed calls.
                broken = True
                rec = _not_attempted(fixture, "circuit-break-402")
            else:
                rec = _not_attempted(fixture, "search-error")
                rec["preview_status"] = "search-error"
                rec["error"] = str(exc)[:200]
            records.append(rec)
            queue.append({"eventId": rec["eventId"], "query": rec["query"],
                          "reason": rec["fallback_reason"]})
            continue
        vetted = vet_results(results)
        records.append({
            "eventId": fixture.get("eventId"),
            "query": fixture.get("query"),
            "preview_status": "searched",
            "previews_found": len(vetted),
            "vetted_preview_count": len(vetted),
            "raw_result_count": len(results or []),
            "previews": vetted,
            "preview_note": (None if vetted else
                             "no further previews exist"),
            "fallback_reason": None,
        })

    if fallback_queue_path:
        tmp = fallback_queue_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(queue, fh, indent=1)
        os.replace(tmp, fallback_queue_path)

    retry = [{"eventId": r["eventId"], "query": r.get("query"),
              "previews_found": r.get("previews_found"),
              "preview_status": r["preview_status"],
              "reason": ("searched, 0 vetted previews; retry owed"
                         if r["preview_status"] == "searched"
                         and not r.get("previews_found")
                         else r.get("fallback_reason")
                         or "preview treatment still owed")}
             for r in records
             if r["preview_status"] != "searched"
             or (r.get("previews_found") or 0) < 10]
    return {
        "records": records,
        "fallback_queue": queue,
        "retry_queue": retry,
        "summary": {
            "fixtures": len(fixtures),
            "searched": sum(1 for r in records
                            if r["preview_status"] == "searched"),
            "not_attempted_credit": sum(
                1 for r in records
                if r["preview_status"] == "not-attempted-credit"),
            "queued_for_fallback": len(queue),
            "limit": limit,
            "estimated_credits": estimate_credits(len(fixtures), limit),
            "circuit_broken": broken,
            "preflight_reason": preflight_reason,
            "zero": sum(1 for r in records
                        if r.get("previews_found") == 0),
            "ge10": sum(1 for r in records
                        if (r.get("previews_found") or 0) >= 10),
            "retry_owed": len(retry),
        },
    }


def _count(v):
    n = v.get("previews_found") if isinstance(v, dict) else None
    return n if isinstance(n, (int, float)) and not isinstance(n, bool) \
        else None


def coverage_summary(verdicts):
    """Preview coverage truth over verdicts (rule 16).

    Zero is only a searched zero when preview_status says searched;
    a zero with no status is unknown, never proof no previews exist.
    ge10 counts fixtures reaching the full 10-source treatment."""
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    counts = [_count(v) for v in vs]
    statuses = [str(v.get("preview_status") or "") for v in vs]
    return {
        "fixtures": len(vs),
        "recorded": sum(1 for c in counts if c is not None),
        "missing": sum(1 for c in counts if c is None),
        "zero": sum(1 for c in counts if c == 0),
        "zero_searched": sum(1 for c, s in zip(counts, statuses)
                             if c == 0 and s == "searched"),
        "zero_status_unknown": sum(1 for c, s in zip(counts, statuses)
                                   if c == 0 and not s),
        "ge10": sum(1 for c in counts if c is not None and c >= 10),
        "max": max([c for c in counts if c is not None], default=None),
        "searched": sum(1 for s in statuses if s == "searched"),
        "not_attempted": sum(1 for s in statuses
                             if s.startswith("not-attempted")),
        "search_error": sum(1 for s in statuses if s == "search-error"),
        "status_unknown": sum(1 for s in statuses if not s),
    }


def retry_queue(verdicts, top_n=20):
    """Fixtures owed another preview search, with the reason.

    Every fixture is owed one search; top selections, near-gate and
    thin-data selections are owed the 10-source treatment. Nothing
    here invents a preview: the queue is the recording that the
    treatment is still owed."""
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    sels = [v for v in vs if v.get("verdict") == "SELECTION"]
    def _score(v):
        n = v.get("combined_score")
        return n if isinstance(n, (int, float)) else 0
    top_ids = {id(v) for v in sorted(sels, key=_score, reverse=True)[:top_n]}
    queue = []
    for v in vs:
        count = _count(v)
        status = str(v.get("preview_status") or "")
        reasons = []
        if count is None:
            reasons.append("preview count not recorded")
        elif count == 0 and status == "searched":
            reasons.append("searched, 0 previews found; retry owed")
        elif count == 0:
            reasons.append("0 previews with no searched status; "
                           "search not proven, retry owed")
        if not status:
            reasons.append("preview_status not recorded; search "
                           "not proven, retry/recording owed")
        if status.startswith("not-attempted") or status == "search-error":
            reasons.append("preview search %s" % status)
        if id(v) in top_ids and (count is None or count < 10):
            reasons.append("top %d selection below 10 sources" % top_n)
        edge = v.get("raw_edge")
        if v.get("verdict") == "SELECTION" and isinstance(
                edge, (int, float)) and abs(edge) <= 3 and (
                count is None or count < 10):
            reasons.append("near-gate selection below 10 sources")
        if v.get("verdict") == "SELECTION" and v.get("thin_data") and (
                count is None or count < 10):
            reasons.append("thin-data selection below 10 sources")
        if reasons:
            queue.append({"eventId": v.get("eventId"),
                          "fixture": "%s v %s" % (v.get("home"),
                                                  v.get("away")),
                          "previews_found": count,
                          "preview_status": status or None,
                          "reason": "; ".join(dict.fromkeys(reasons))})
    return queue


def apply_preview_records(verdicts, records):
    """Stamp preview-search records onto verdicts by eventId.

    A not-attempted record clears previews_found to None: zero would
    claim a searched absence that never happened. Returns the
    coverage summary of the stamped verdicts."""
    by_id = {r.get("eventId"): r for r in records or []
             if isinstance(r, dict)}
    for v in verdicts or []:
        rec = by_id.get(v.get("eventId")) if isinstance(v, dict) else None
        if not rec:
            continue
        v["preview_status"] = rec.get("preview_status")
        v["previews_found"] = rec.get("previews_found")
        v["vetted_preview_count"] = rec.get("vetted_preview_count")
        v["preview_note"] = rec.get("preview_note")
        if rec.get("fallback_reason"):
            v["preview_fallback_reason"] = rec["fallback_reason"]
    return coverage_summary(verdicts)
