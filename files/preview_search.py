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
  * Free search is the default (Peter, 17 Dec 2026): inject
    `free_search_fn(query, limit) -> list[dict]` (title/url keys) and
    every fixture is searched free first. Keyed Firecrawl, injected as
    `keyed_search_fn` (legacy name `search_fn`), is reserved for the
    top 20 fixtures only, ranked by combined_score, then confidence,
    then input order, and only where free search found fewer than 10
    vetted previews. Ranking is a tuple, never a blended score:
    confidence is compared only with confidence and combined_score
    only with combined_score, so the two scales never mix. A missing,
    non-numeric or non-finite value ranks below every recorded value,
    including zero and negatives, so a confidence-only fixture ranks
    below any fixture with a recorded combined_score. Callers must
    still use one confidence scale across the board. Inject
    `credit_fn() -> int | None` (remaining credits) from the
    registered connector. This module never reads a key or token
    itself.
  * Pre-flight: keyed search requires a finite numeric credit count.
    An omitted credit_fn, or a count that is None, NaN, infinite, a
    string, a bool or any other non-number, is unknown: NO keyed call
    is made and nothing raises; the free results stand (fail-open to
    free, never burn). Zero or negative credits also make no keyed
    call. If credits cover only part of the top 20, the highest
    ranked fixtures get the keyed supplement and the rest stay
    free-only. `keyed_top_n` is clamped to [0, 20] and total keyed
    spend is capped at 40 credits whatever `limit` is passed, so a
    larger limit buys fewer keyed searches, never more credits. The
    cron pins limit=10.
  * Circuit-break: the first 402 / 429 / auth error stops all further
    keyed calls. A fixture the free pass already searched keeps its
    free record; a fixture nobody searched is recorded
    not-attempted-credit and queued for the free fallback.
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
import re
from urllib.parse import urlparse

DEFAULT_LIMIT = 10
CREDITS_PER_10_RESULTS = 2
NOT_PUBLICLY_AVAILABLE = "Not publicly available"
KEYED_TOP_N = 20
KEYED_SUPPLEMENT_BELOW = 10  # rule 16: top fixtures owed 10 sources
KEYED_CREDIT_CAP = 40  # 20 keyed searches at limit 10, hard ceiling
# One query at limit 10, vetted by domain with odds pages excluded,
# cannot yield 10 vetted previews (18 Dec 2026: max 5 on 158
# fixtures, 0 at 10). Owed fixtures are deepened with these distinct
# query variants, free search only, until 10 vetted sources or the
# variants run out. Exhaustion is recorded, never filled by invention.
QUERY_VARIANTS = (" team news lineups injuries",
                  " prediction head to head",
                  " match preview analysis",
                  " form guide betting preview")
DEPTH_TARGET = 10

# Pages that are never previews, however relevant they look.
_EXCLUDED_MARKERS = ("odds", "livescore", "live-score", "fixtures",
                     "fixture-list", "betting-tips-odds")


def estimate_credits(n_fixtures, limit=DEFAULT_LIMIT):
    """Credits for one search per fixture: 2 per 10 results, rounded up
    per search (limit 10 -> 2/fixture, limit 20 -> 4/fixture)."""
    per_fixture = math.ceil(limit / 10) * CREDITS_PER_10_RESULTS
    return n_fixtures * per_fixture


def _finite_number(value):
    """Float value, or None unless it is a finite int/float. Bools,
    strings, NaN and infinities are not numbers for our purposes."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) \
            and math.isfinite(value):
        return float(value)
    return None


def _remaining_credits(credit_fn):
    """Finite remaining-credit count, or None when unknown. An omitted
    credit_fn, a raising credit_fn and any non-finite or non-numeric
    return all mean unknown, and unknown never burns a keyed call."""
    if credit_fn is None:
        return None
    try:
        return _finite_number(credit_fn())
    except Exception:
        return None


def _status_code(exc):
    """HTTP status from the exception or its response, when present."""
    try:
        objects = (exc, getattr(exc, "response", None))
    except Exception:
        objects = (exc,)
    for obj in objects:
        for attr in ("status_code", "status"):
            try:
                raw = getattr(obj, attr, None)
            except Exception:
                continue
            if isinstance(raw, str) and raw.strip().isdigit():
                return int(raw.strip())
            value = _finite_number(raw)
            if value is not None and value == int(value):
                return int(value)
    return None


def _error_text(exc):
    try:
        text = str(exc).lower()
    except Exception:
        return ""
    return re.sub(r"[_-]+", " ", text)


def _has_status(text, *codes):
    # Standalone codes only: 4030 and 14290 are not 403 and 429.
    return re.search(r"(?<!\d)(?:%s)(?!\d)" % "|".join(map(str, codes)),
                     text) is not None


def is_credit_error(exc):
    """True for a 402 / out-of-credits failure in any common shape."""
    text = _error_text(exc)
    return (_status_code(exc) == 402 or _has_status(text, 402)
            or "out of credits" in text
            or "insufficient credit" in text
            or "no credits" in text or "payment required" in text)


def is_keyed_break_error(exc):
    """True when a keyed call must break the circuit: out of credits,
    rate limited, or auth refused. Retrying any of these only burns
    calls against a provider that has already said no."""
    text = _error_text(exc)
    return (is_credit_error(exc)
            or _status_code(exc) in (401, 403, 429)
            or _has_status(text, 401, 403, 429)
            or any(phrase in text for phrase in (
                "rate limit", "too many requests", "unauthorized",
                "forbidden", "invalid api key", "api key expired",
                "expired api key", "api key invalid",
                "authentication failed", "authentication error",
                "invalid authentication", "unauthenticated",
                "auth failed")))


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
        host = urlparse(url).netloc.lower().removeprefix("www.")
        parts = host.split(".")
        if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net",
                                             "ac", "gov") \
                and len(parts[-1]) == 2:
            domain = ".".join(parts[-3:])
        elif len(parts) >= 2:
            domain = ".".join(parts[-2:])
        else:
            domain = host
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


def _rank_key(index, fixture):
    """Sort key: combined_score desc, confidence desc, input order.

    Mixed-scale rule: the fields are compared only within themselves,
    never against each other. Missing, non-numeric or non-finite
    values rank below every recorded value, so a confidence-only
    fixture sits below any recorded combined_score."""
    def recorded(key):
        value = fixture.get(key) if isinstance(fixture, dict) else None
        number = _finite_number(value)
        return -number if number is not None else math.inf

    return (recorded("combined_score"), recorded("confidence"), index)


def _clamp_keyed_top_n(value):
    number = _finite_number(value)
    if number is None:
        return 0
    return max(0, min(KEYED_TOP_N, int(number)))


def _normalise_limit(limit):
    number = _finite_number(limit)
    if number is None or number <= 0:
        return DEFAULT_LIMIT
    return max(1, int(number))


def _deepen_record(rec, free_search_fn, limit, target=DEPTH_TARGET):
    """Run variant queries on one record until target vetted sources
    or variants run out. Mutates and returns the record."""
    tried = rec.setdefault("queries_tried", [rec.get("query")])
    vetted = list(rec.get("previews") or [])
    seen = {r.get("domain") for r in vetted}
    base = (rec.get("query") or "").strip()
    # A prior pass's searched status is never this pass's evidence.
    # Only a search call that actually succeeds here marks searched;
    # an attempted but failed retry is named search-error instead.
    searched = False
    attempted = False
    for suffix in QUERY_VARIANTS:
        if len(vetted) >= target:
            break
        query = base + suffix
        if query in tried:
            continue
        tried.append(query)
        attempted = True
        try:
            results = free_search_fn(query, limit)
        except Exception as exc:  # free failure never blocks the board
            rec["deepen_error"] = str(exc)[:200]
            continue
        searched = True
        rec["raw_result_count"] = (rec.get("raw_result_count") or 0) \
            + len(results or [])
        for r in vet_results(results):
            if r["domain"] not in seen:
                seen.add(r["domain"])
                vetted.append(r)
    rec["previews"] = vetted
    rec["depth_exhausted"] = len(vetted) < target and all(
        base + suffix in tried for suffix in QUERY_VARIANTS)
    if searched:
        rec["preview_status"] = "searched"
        rec["previews_found"] = len(vetted)
        rec["vetted_preview_count"] = len(vetted)
        rec["preview_note"] = ("no further previews exist"
                               if rec["depth_exhausted"] else None)
        if rec.get("provider") is None:
            rec["provider"] = "free"
    elif attempted:
        rec["preview_status"] = "search-error"
        rec["previews_found"] = len(vetted)
        rec["vetted_preview_count"] = len(vetted)
        rec["preview_note"] = "retry search failed; treatment still owed"
        if rec.get("provider") is None:
            rec["provider"] = None
    return rec


def run_retry_pass(records, queue, free_search_fn,
                   limit=DEFAULT_LIMIT, target=DEPTH_TARGET):
    """Consume a retry queue (checklist stage): deepen every queued
    fixture with variant queries. Returns updated records and the
    queue that remains, which holds only fixtures still owed and not
    proven exhausted. This is the consumer the queue never had."""
    limit = _normalise_limit(limit)
    queued_ids = {q.get("eventId") for q in queue or []
                  if isinstance(q, dict)}
    out_records, remaining = [], []
    for rec in records or []:
        if rec.get("eventId") in queued_ids and free_search_fn:
            _deepen_record(rec, free_search_fn, limit, target)
        out_records.append(rec)
        count = rec.get("previews_found")
        if rec.get("eventId") in queued_ids and not (
                rec.get("depth_exhausted")
                or (isinstance(count, (int, float)) and count >= target)):
            remaining.append({
                "eventId": rec.get("eventId"),
                "query": rec.get("query"),
                "previews_found": count,
                "preview_status": rec.get("preview_status"),
                "reason": "preview treatment still owed"})
    return {"records": out_records, "retry_queue": remaining,
            "summary": {"queued": len(queued_ids),
                        "remaining": len(remaining),
                        "ge10": sum(1 for r in out_records
                                    if (r.get("previews_found") or 0)
                                    >= target)}}



def _owed_treatment(fixture, index, top_set):
    """True when rule 16 owes this fixture the 10-source treatment.

    Same set retry_queue queues: top-ranked, near-gate selections
    and thin-data selections. One definition for the deepen step
    and the retry list, so the two cannot drift (line 46).
    """
    if index in top_set:
        return True
    if not isinstance(fixture, dict) \
            or fixture.get("verdict") != "SELECTION":
        return False
    edge = fixture.get("raw_edge")
    return bool(fixture.get("thin_data")) or (
        isinstance(edge, (int, float))
        and not isinstance(edge, bool) and abs(edge) <= 3)


def run_preview_pass(fixtures, search_fn=None, credit_fn=None,
                     limit=DEFAULT_LIMIT, fallback_queue_path=None,
                     free_search_fn=None, keyed_search_fn=None,
                     keyed_top_n=KEYED_TOP_N):
    """Run one guarded preview pass. Returns {records, fallback_queue,
    summary}. Free search covers every fixture; keyed search only
    supplements the top `keyed_top_n` ranked fixtures that free search
    left below 10 vetted previews. `search_fn` is the legacy name for
    the keyed search. Never raises for credit failures; a non-credit
    search error is recorded per fixture and that fixture is queued."""
    fixtures = list(fixtures)
    keyed_fn = keyed_search_fn if keyed_search_fn is not None else search_fn
    limit = _normalise_limit(limit)
    keyed_top_n = _clamp_keyed_top_n(keyed_top_n)
    per_fixture = estimate_credits(1, limit)
    ranked = sorted(range(len(fixtures)),
                    key=lambda i: _rank_key(i, fixtures[i]))
    # The top fixtures owed 10 sources exist whether or not keyed
    # search is configured; keyed eligibility is the narrower set.
    top_set = set(ranked[:keyed_top_n])
    eligible = ranked[:keyed_top_n] if keyed_fn is not None else []
    eligible_set = set(eligible)

    # --- pre-flight credit gate: unknown/zero never burns a call ---
    # Sized to the keyed cap, not the whole board: free is the default.
    # Keyed spend is capped at KEYED_CREDIT_CAP whatever the limit.
    affordable = 0
    preflight_reason = None
    if keyed_fn is not None:
        remaining = _remaining_credits(credit_fn)
        if remaining is None:
            preflight_reason = "preflight-credit-unknown"
        elif remaining <= 0:
            preflight_reason = "preflight-zero-credits"
        else:
            budget = min(remaining, KEYED_CREDIT_CAP)
            affordable = min(len(eligible), int(budget) // per_fixture)
            if affordable < len(eligible):
                preflight_reason = (
                    "preflight-insufficient-credits"
                    if remaining < KEYED_CREDIT_CAP
                    else "preflight-keyed-credit-cap")

    # --- phase 1: free search for every fixture ---
    free = {}  # index -> (vetted, raw_count, error)
    if free_search_fn is not None:
        for i, fixture in enumerate(fixtures):
            try:
                results = free_search_fn(fixture.get("query"), limit)
                free[i] = (vet_results(results), len(results or []), None)
            except Exception as exc:  # free failure never blocks the board
                free[i] = ([], 0, str(exc)[:200])

    # --- phase 2: keyed supplement, highest ranked first ---
    keyed = {}  # index -> (vetted, raw_count)
    keyed_error = {}
    keyed_break = set()
    broken = False
    keyed_used = 0
    for i in eligible:
        vetted_so_far = len(free[i][0]) if i in free else 0
        if free_search_fn is not None and i in free \
                and free[i][2] is None \
                and vetted_so_far >= KEYED_SUPPLEMENT_BELOW:
            continue  # free already delivered the 10-source treatment
        if broken or keyed_used >= affordable:
            continue
        keyed_used += 1
        try:
            results = keyed_fn(fixtures[i].get("query"), limit)
            keyed[i] = (vet_results(results), len(results or []))
        except Exception as exc:
            keyed_error[i] = str(exc)[:200]
            if is_keyed_break_error(exc):
                # First 402 / 429 / auth breaks the circuit.
                broken = True
                keyed_break.add(i)

    records, queue = [], []
    for i, fixture in enumerate(fixtures):
        free_vetted, free_raw, free_err = free.get(i, ([], 0, None))
        free_ok = free_search_fn is not None and free_err is None
        if i in keyed:
            seen = {r["domain"] for r in free_vetted}
            vetted = free_vetted + [r for r in keyed[i][0]
                                    if r["domain"] not in seen]
            raw = free_raw + keyed[i][1]
            provider = "free+keyed" if free_ok else "keyed"
        elif free_ok:
            vetted, raw, provider = free_vetted, free_raw, "free"
        else:
            vetted = None
        if vetted is not None:
            rec = {
                "eventId": fixture.get("eventId"),
                "query": fixture.get("query"),
                "preview_status": "searched",
                "previews_found": len(vetted),
                "vetted_preview_count": len(vetted),
                "raw_result_count": raw,
                "previews": vetted,
                "preview_note": (None if vetted else
                                 "no further previews exist"),
                "fallback_reason": None,
                "provider": provider,
                "queries_tried": [fixture.get("query")],
                "depth_exhausted": False,
            }
            if i in keyed_error:
                rec["keyed_error"] = keyed_error[i]
            records.append(rec)
            continue
        # Nobody searched this fixture. Say so; never claim absence.
        if i in keyed_error and i not in keyed_break:
            rec = _not_attempted(fixture, "search-error")
            rec["preview_status"] = "search-error"
            rec["error"] = keyed_error[i]
        elif i not in eligible_set and keyed_fn is not None \
                and keyed_top_n > 0 and free_search_fn is None:
            rec = _not_attempted(fixture, "keyed-reserved-top-%d"
                                 % keyed_top_n)
        elif broken or i in keyed_error:
            rec = _not_attempted(fixture, "circuit-break-keyed")
            if i in keyed_error:
                rec["error"] = keyed_error[i]
        elif free_err is not None and i not in eligible_set:
            rec = _not_attempted(fixture, "search-error")
            rec["preview_status"] = "search-error"
            rec["error"] = free_err
        else:
            rec = _not_attempted(
                fixture, preflight_reason
                or "preflight-insufficient-credits")
            if free_err is not None:
                rec["error"] = free_err
        rec["provider"] = None
        records.append(rec)
        queue.append({"eventId": rec["eventId"], "query": rec["query"],
                      "reason": rec["fallback_reason"]})

    # Deepen owed fixtures now, in this pass, not in a queue nobody
    # consumes: top-ranked fixtures below 10 sources, searched-zero
    # fixtures, and unsearched fixtures when free search exists.
    # Near-gate and thin-data selections are owed the same treatment
    # retry_queue later queues them for (line 46); deepening only
    # the top set left that debt unclearable (19 Dec 2026: retry
    # owed on 367, none depth-exhausted). Everyone else got the
    # one search rule 16 owes them.
    if free_search_fn is not None:
        for i, rec in enumerate(records):
            count = rec.get("previews_found") or 0
            fixture = fixtures[i] if i < len(fixtures) else {}
            owed = (count < DEPTH_TARGET
                    and _owed_treatment(fixture, i, top_set)) \
                or count == 0
            if owed:
                _deepen_record(rec, free_search_fn, limit)
                if rec["preview_status"] == "searched":
                    rec["fallback_reason"] = None
        # A fixture the deepen step searched is no longer fallback.
        unsearched = {r["eventId"] for r in records
                      if r["preview_status"] != "searched"}
        queue = [q for q in queue if q["eventId"] in unsearched]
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
             for i, r in enumerate(records)
             if not r.get("depth_exhausted")
             and (r["preview_status"] != "searched"
                  or not r.get("previews_found")
                  or (_owed_treatment(
                      fixtures[i] if i < len(fixtures) else {},
                      i, top_set)
                      and (r.get("previews_found") or 0)
                      < DEPTH_TARGET))]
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
            "estimated_credits": min(
                KEYED_CREDIT_CAP,
                estimate_credits(len(eligible), limit)),
            "keyed_eligible": len(eligible),
            "keyed_used": keyed_used,
            "free_searched": sum(1 for r in records
                                 if r.get("provider")
                                 in ("free", "free+keyed")),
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


def depth_exhausted_proven(row):
    """True only when exhaustion is proven, not merely claimed.

    Proven means: searched status, a recorded count, the
    depth_exhausted flag set by the deepening pass, and every
    query variant present in queries_tried. A bare flag, a
    not-attempted row or a missing variant proves nothing and
    stays owed (line 46: 10 sources or no further previews
    exist, recorded)."""
    if not isinstance(row, dict):
        return False
    if row.get("depth_exhausted") is not True:
        return False
    if row.get("preview_status") != "searched":
        return False
    if _count(row) is None:
        return False
    tried = row.get("queries_tried")
    if not isinstance(tried, list):
        return False
    queries = [q for q in tried if isinstance(q, str)]
    return all(any(q.endswith(suffix) for q in queries)
               for suffix in QUERY_VARIANTS)


def coverage_summary(verdicts):
    """Preview coverage truth over verdicts (rule 16).

    Zero is only a searched zero when preview_status says searched;
    a zero with no status is unknown, never proof no previews exist.
    ge10 counts fixtures reaching the full 10-source treatment."""
    raw = [v for v in verdicts or [] if isinstance(v, dict)]
    seen, vs = set(), []
    for i, v in enumerate(raw):
        key = v.get("eventId") or ("row", i)
        if key not in seen:
            seen.add(key)
            vs.append(v)
    counts = [_count(v) for v in vs]
    statuses = [str(v.get("preview_status") or "") for v in vs]
    return {
        "fixtures": len(vs),
        "raw_rows": len(raw),
        "duplicate_rows": len(raw) - len(vs),
        "denominator_basis": "unique_event_id",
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
        "missing_stat_attempted": missing_stat_coverage(vs)["attempted"],
        "missing_stat_found": missing_stat_coverage(vs)["found"],
        "missing_stat_unavailable":
            missing_stat_coverage(vs)["unavailable"],
    }


def retry_queue(verdicts, top_n=20):
    """Fixtures owed another preview search, with the reason.

    Every fixture is owed one search; top selections, near-gate and
    thin-data selections are owed the 10-source treatment, or proven
    depth exhaustion (depth_exhausted_proven), which clears the
    debt. Nothing here invents a preview: the queue is the recording that the
    treatment is still owed."""
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    sels = [v for v in vs if v.get("verdict") == "SELECTION"]
    def _score(v):
        n = v.get("combined_score")
        return n if isinstance(n, (int, float)) else 0
    top_ids = {id(v) for v in sorted(sels, key=_score, reverse=True)[:top_n]}
    queue = []
    for v in vs:
        if depth_exhausted_proven(v):
            # Proven end: no further previews exist. Queueing it
            # again would make the debt unclearable.
            continue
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

    Every verdict leaves stamped, matched or not (17 Dec 2026: 83/83
    verdicts shipped with no preview_status, so a zero could not be
    told from a searched absence). A not-attempted record clears
    previews_found to None: zero would claim a searched absence that
    never happened. A verdict the pass never covered is stamped
    not-attempted the same way, unless a recorded count above zero
    already proves a search happened. Returns the coverage summary
    of the stamped verdicts."""
    by_id = {r.get("eventId"): r for r in records or []
             if isinstance(r, dict)}
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        rec = by_id.get(v.get("eventId"))
        # A matched record with no preview_status is malformed: treat
        # it as unmatched so it cannot stamp None over the verdict.
        if not rec or not rec.get("preview_status"):
            if (_count(v) or 0) > 0 or v.get("preview_titles"):
                v["preview_status"] = "searched"
                v.setdefault("preview_note", None)
                # Keep an exhaustion proof already on the verdict;
                # invent none where there was none.
                v["depth_exhausted"] = v.get("depth_exhausted") is True
                tried = v.get("queries_tried")
                v["queries_tried"] = list(tried) \
                    if isinstance(tried, list) else []
            else:
                v["preview_status"] = "not-attempted"
                v["previews_found"] = None
                v["vetted_preview_count"] = None
                v["preview_note"] = NOT_PUBLICLY_AVAILABLE
                v["depth_exhausted"] = False
                v["queries_tried"] = []
            continue
        v["preview_status"] = rec.get("preview_status")
        if str(v["preview_status"]).startswith("not-attempted") \
                or v["preview_status"] == "search-error":
            v["previews_found"] = None
            v["vetted_preview_count"] = None
        else:
            v["previews_found"] = rec.get("previews_found")
            v["vetted_preview_count"] = rec.get("vetted_preview_count")
        v["preview_note"] = rec.get("preview_note")
        # Carry the depth proof through the stamp (line 46):
        # without these two fields a proven-exhausted fixture
        # could never clear retry owed downstream. A record
        # that was not searched proves no exhaustion.
        tried = rec.get("queries_tried")
        v["queries_tried"] = list(tried) \
            if isinstance(tried, list) else []
        v["depth_exhausted"] = (
            rec.get("depth_exhausted") is True
            and v["preview_status"] == "searched")
        if rec.get("fallback_reason"):
            v["preview_fallback_reason"] = rec["fallback_reason"]
    # Line 46 per-fixture fields: searched_ok, retry attempts and
    # the earned no-further-previews note ride the verdict, so
    # capture reads them from the shipped file.
    try:
        import tomorrow_close as _tc_pv
        for v in verdicts or []:
            if isinstance(v, dict):
                _tc_pv._normalize_preview_fields(v)
    except Exception:
        pass
    return coverage_summary(verdicts)


# --- Missing-stats search (Peter, 17 Dec 2026) -------------------------
# Before a stat the story/market choice needs is recorded
# "Not publicly available", run ONE targeted search for that stat.
# Free search first (Firecrawl credits burned on 14 Dec); keyed search
# only behind the same credit pre-flight and circuit-break as previews.
# A fact needs two independent vetted sources before it may enter a
# rationale or selection. One source, or none, stays unavailable with
# the attempt recorded. Nothing here invents a stat.

STAT_LABELS = {
    "xg": "expected goals xG",
    "corners": "corners per match",
    "half_goals": "first half second half goals",
    "clean_sheet": "clean sheet record",
    "btts": "both teams to score record",
    "h2h": "head to head record",
    "referee": "referee",
}
_GOAL_FAMILIES = {"totals", "asian_totals", "team_totals", "result_and_totals", "btts",
                  "clean_sheet", "halves", "second_half_goals",
                  "goal_bounds", "draw_or_btts"}
_FAMILY_STATS = {
    "corners": ["corners"],
    "halves": ["half_goals"],
    "both_halves": ["half_goals"],
    "second_half_goals": ["half_goals"],
    "clean_sheet": ["clean_sheet"],
    "btts": ["btts"],
    "draw_or_btts": ["btts"],
}
MAX_MISSING_STAT_PER_FIXTURE = 2
MAX_MISSING_STAT_PER_BOARD = 40


def missing_stats_for(verdict):
    """Stats this fixture lacks that its market choice needs.

    Explicit `missing_stats` from analysis wins. Otherwise infer only
    from recorded absence: no engine xG on a goal family, the family
    stat on a thin-data fixture, H2H on thin data. Referee is never
    inferred, only explicit."""
    if not isinstance(verdict, dict):
        return []
    explicit = verdict.get("missing_stats")
    if isinstance(explicit, list):
        return list(dict.fromkeys(s for s in explicit if s in STAT_LABELS))
    family = str(verdict.get("market_family") or verdict.get("family")
                 or "")
    stats = []
    xg_src = str(verdict.get("xg_source") or "none").strip().lower()
    if family in _GOAL_FAMILIES and xg_src in (
            "none", "", "apwin", "not publicly available", "shadow"):
        stats.append("xg")
    if verdict.get("thin_data") or verdict.get("story_thin_data"):
        stats += _FAMILY_STATS.get(family, [])
        stats.append("h2h")
    return list(dict.fromkeys(stats))


def plan_missing_stat_searches(verdicts,
                               per_fixture_cap=MAX_MISSING_STAT_PER_FIXTURE,
                               board_cap=MAX_MISSING_STAT_PER_BOARD):
    """Capped, deduped, priority-ordered search plan.

    Priority: top confidence first, near-gate and thin-data boosted.
    Dedupe by home team + stat: repeat teams share one search and the
    record stamps every eventId it covers."""
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    sels = sorted((v for v in vs if v.get("verdict") == "SELECTION"),
                  key=lambda v: -(v.get("combined_score")
                                  if isinstance(v.get("combined_score"),
                                                (int, float)) else 0))
    top_ids = {id(v) for v in sels[:20]}

    def priority(v):
        score = v.get("combined_score")
        score = score if isinstance(score, (int, float)) else 0
        edge = v.get("raw_edge")
        if id(v) in top_ids:
            score += 1000
        if isinstance(edge, (int, float)) and abs(edge) <= 3:
            score += 500
        if v.get("thin_data"):
            score += 250
        return -score

    plan, by_key = [], {}
    for v in sorted(vs, key=priority):
        for stat in missing_stats_for(v)[:per_fixture_cap]:
            home_key = str(v.get("home") or "").strip().lower()
            if stat in ("h2h", "referee"):
                home_key += "|" + str(v.get("away") or "").strip().lower()
            key = (home_key, stat)
            if key in by_key:
                by_key[key]["eventIds"].append(v.get("eventId"))
                continue
            if len(plan) >= board_cap:
                continue
            item = {
                "stat": stat,
                "home": v.get("home"), "away": v.get("away"),
                "league": v.get("league"),
                "eventIds": [v.get("eventId")],
                "query": "%s vs %s %s statistics %s" % (
                    v.get("home"), v.get("away"), STAT_LABELS[stat],
                    v.get("league") or ""),
            }
            by_key[key] = item
            plan.append(item)
    return plan


def run_missing_stat_pass(plan, free_search_fn, keyed_search_fn=None,
                          credit_fn=None, limit=DEFAULT_LIMIT):
    """Run the plan: free search first, keyed only if free found fewer
    than two vetted sources AND credits are known and cover it.
    First keyed 402 breaks the circuit. Returns records + summary."""
    plan = list(plan or [])
    limit = _normalise_limit(limit)
    affordable_keyed = 0
    if keyed_search_fn is not None:
        remaining = _remaining_credits(credit_fn)
        if remaining is not None and remaining > 0:
            affordable_keyed = int(remaining) // estimate_credits(1, limit)
    records, broken, keyed_used = [], False, 0
    for item in plan:
        vetted, provider, error = [], "free", None
        try:
            vetted = vet_results(free_search_fn(item["query"], limit))
        except Exception as exc:  # free failure never blocks the board
            error = str(exc)[:200]
        if len(vetted) < 2 and not broken \
                and keyed_used < affordable_keyed:
            keyed_used += 1
            try:
                kv = vet_results(keyed_search_fn(item["query"], limit))
                seen = {r["domain"] for r in vetted}
                vetted += [r for r in kv if r["domain"] not in seen]
                provider = "keyed" if error else "free+keyed"
            except Exception as exc:
                if is_keyed_break_error(exc):
                    broken = True
                error = str(exc)[:200]
        found = len(vetted) >= 2
        records.append({
            "stat": item["stat"], "query": item["query"],
            "eventIds": item["eventIds"], "attempted": True,
            "status": "found" if found else "unavailable",
            "provider": provider, "vetted_count": len(vetted),
            "sources": vetted, "second_source_ok": found,
            "note": None if found else NOT_PUBLICLY_AVAILABLE,
            "error": error,
        })
    return {"records": records, "summary": {
        "planned": len(plan),
        "attempted": len(records),
        "found": sum(1 for r in records if r["status"] == "found"),
        "unavailable": sum(1 for r in records
                           if r["status"] == "unavailable"),
        "keyed_used": keyed_used, "circuit_broken": broken,
    }}


def missing_stat_coverage(verdicts):
    """Coverage truth for the checklist line."""
    attempted = found = unavailable = 0
    seen = set()
    for v in verdicts or []:
        for r in (v.get("missing_stat_searches") or []) \
                if isinstance(v, dict) else []:
            key = (r.get("stat"), r.get("query"))
            if key in seen:
                continue
            seen.add(key)
            attempted += 1
            if r.get("status") == "found":
                found += 1
            else:
                unavailable += 1
    return {"attempted": attempted, "found": found,
            "unavailable": unavailable}


def apply_missing_stat_records(verdicts, records):
    """Stamp search records onto verdicts by eventId. Unavailable stats
    are listed by name; the stat itself is never filled in here, the
    analysis agent reads the two sources before using any figure."""
    by_id = {}
    for r in records or []:
        for eid in r.get("eventIds") or []:
            by_id.setdefault(eid, []).append(r)
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        recs = by_id.get(v.get("eventId"))
        if not recs:
            continue
        v["missing_stat_searches"] = recs
        v["missing_stats_unavailable"] = [
            r["stat"] for r in recs if r.get("status") != "found"]
    return missing_stat_coverage(verdicts)
