"""B3 feed adapter (14 Dec 2026). Record-only; shadow only.

Builds the settler's two feeds (results, closing) from the shapes the
closing-capture audit verified on disk, with one interface change:
the adapter computes `closing_implied_prob` EXPLICITLY per leg via
the engine's one margin-removal path
(goat_scoring.margin_removed_implied_for_market) and tags it with
method + tier + match provenance. The settler must never partition-
de-vig an overlapping market itself: Double Chance outcomes sum to
~2, Goal Bounds ranges overlap, Excluded Goals sum to K-1 — plain
normalisation roughly halves DC fair probability and fakes a large
CLV loss on every such half.

Safety rules (each pinned by a test):
  * `usable` is NEVER filtered. AH / Excluded blocks are stored
    usable=false by design; filtering them makes every AH shipped
    leg a permanent CLV miss. Validity = block completeness.
  * Completeness is checked BEFORE margin removal, because the
    engine function happily de-vigs a partial set (a 2-outcome DC
    block returns ~97% for a 1.55 shot). Partial / gapped / extra-
    outcome blocks are listed misses, never computed.
  * Unknown family = no method = listed miss. Never guess that an
    unrecognised market partitions.
  * Tier fallback is whole-block, never mixed within a block:
    jsonl (T-20) primary, closing_prices.json (T-25..35) fallback
    only when the primary block is missing/incomplete/invalid.
  * Strictly pre-kickoff rows only (seen_at / retrieved_at <
    kickoff_utc); latest pre-kickoff price per outcome wins, across
    every capture file the caller passes (adjacent run dirs).
  * Exact (event, market_id, specifier, outcome) match first;
    market-name fallback only on a UNIQUE hit. The feed entry is
    keyed by the LEG's market_id/specifier (the settler's join key)
    with the source block's id kept in provenance.
  * Scores: Ended + both scores + not disputed/deferred = finished;
    only an explicit void status maps to void; everything else is
    absent from the feed (settler: pending + listed, retry later).
Fail-open throughout: a bad leg/block/row is a listed miss; every
other leg still resolves. Record-only: decides/books/sends nothing.
"""
import gzip
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone

METHOD_PARTITION = "partition"
METHOD_DC = "double_chance_overlap_sum_div_2"
METHOD_GB = "goal_bounds_exact_partition"
METHOD_EXCLUDED = "excluded_sum_div_k_minus_1"

# family -> (method, expected outcome count or None for structural)
_FAMILY_METHOD = {
    "double_chance": (METHOD_DC, 3),
    "goal_bounds": (METHOD_GB, None),
    "excluded_goals": (METHOD_EXCLUDED, None),
    "draw_no_bet": (METHOD_PARTITION, 2),
    "1x2": (METHOD_PARTITION, 3),
    "match_winner": (METHOD_PARTITION, 3),
    "full_time_result": (METHOD_PARTITION, 3),
    "totals": (METHOD_PARTITION, 2),
    "over_under": (METHOD_PARTITION, 2),
    "goals_over_under": (METHOD_PARTITION, 2),
    "team_totals": (METHOD_PARTITION, 2),
    "corners": (METHOD_PARTITION, 2),
    "btts": (METHOD_PARTITION, 2),
    "both_teams_to_score": (METHOD_PARTITION, 2),
    "both_halves": (METHOD_PARTITION, 2),
    "asian_handicap": (METHOD_PARTITION, 2),
    "handicap": (METHOD_PARTITION, 2),
}
_FAMILY_ALIASES = {"dc": "double_chance", "dnb": "draw_no_bet",
                   "excluded": "excluded_goals", "ah": "asian_handicap"}
_DC_CANON = {"home or draw": "Home or Draw", "1x": "Home or Draw",
             "home/draw": "Home or Draw",
             "draw or away": "Draw or Away", "x2": "Draw or Away",
             "draw/away": "Draw or Away",
             "home or away": "Home or Away", "12": "Home or Away",
             "home/away": "Home or Away"}
_GB_EXACT = ("0", "1", "2", "3", "4", "5+")


def _family(leg):
    fam = str((leg or {}).get("family") or "").strip().lower()
    return _FAMILY_ALIASES.get(fam, fam)


def _spec(leg_or_block):
    return str((leg_or_block or {}).get("specifier") or "").strip()


def _parse_ts(value):
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _valid_odds(odds):
    try:
        odds = float(odds)
    except (TypeError, ValueError):
        return None
    return odds if math.isfinite(odds) and odds > 1.0 else None


def default_margin_fn():
    """Engine margin removal (files/goat_scoring.py), read-only."""
    try:
        import goat_scoring
    except ImportError:
        # Standalone use: files/ is this module's parent directory.
        path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if path not in sys.path:
            sys.path.insert(0, path)
        import goat_scoring
    return goat_scoring.margin_removed_implied_for_market


# ── capture blocks ──────────────────────────────────────────────────

def _new_block(event_id, market_id, specifier, name, tier):
    return {"event_id": str(event_id), "market_id": str(market_id or ""),
            "specifier": str(specifier or "").strip(),
            "market_name": str(name or "").strip(), "tier": tier,
            "outcomes": {}, "usable": {}, "_seen": {}, "sources": set()}


def _add_outcome(block, outcome, odds, usable, seen_dt, source):
    outcome = str(outcome or "").strip()
    if not outcome:
        return
    prev = block["_seen"].get(outcome)
    if prev is not None and seen_dt is not None and seen_dt < prev:
        return  # latest pre-kickoff price wins (dedupe artefact-safe)
    block["outcomes"][outcome] = odds
    block["usable"][outcome] = usable
    block["_seen"][outcome] = seen_dt
    if source:
        block["sources"].add(str(source))


def primary_blocks(capture_rows, report):
    """closing_odds/<date>.jsonl rows -> blocks keyed
    (event_id, market_id, specifier). Caller passes date-1/0/+1 rows
    for adjacent-run kickoffs; `usable` is recorded, never filtered."""
    blocks = {}
    for row in capture_rows or []:
        if not isinstance(row, dict):
            report["capture_rows_rejected"] += 1
            continue
        seen, kickoff = _parse_ts(row.get("seen_at")), \
            _parse_ts(row.get("kickoff_utc"))
        if seen is None or kickoff is None or seen >= kickoff:
            report["post_kickoff_or_bad_ts_rejected"] += 1
            continue
        key = (str(row.get("eventId") or ""), str(row.get("market_id") or ""),
               str(row.get("specifier") or "").strip())
        block = blocks.get(key)
        if block is None:
            block = blocks[key] = _new_block(
                key[0], key[1], key[2], row.get("market"), "jsonl_t20")
        if not block["market_name"]:
            block["market_name"] = str(row.get("market") or "").strip()
        _add_outcome(block, row.get("outcome"), row.get("odds_closing"),
                     row.get("usable"), seen,
                     row.get("_source_file") or row.get("source"))
    return blocks


def fallback_blocks(closing_prices, report):
    """closing_prices.json ({prices: {eventId: [entry]}}) -> blocks.
    Same strictly-pre-kickoff rule on retrieved_at."""
    prices = (closing_prices or {}).get("prices", closing_prices) or {}
    blocks = {}
    for event_id, entries in prices.items():
        for entry in entries or []:
            if not isinstance(entry, dict):
                report["capture_rows_rejected"] += 1
                continue
            seen, kickoff = _parse_ts(entry.get("retrieved_at")), \
                _parse_ts(entry.get("kickoff_utc"))
            if seen is None or kickoff is None or seen >= kickoff:
                report["post_kickoff_or_bad_ts_rejected"] += 1
                continue
            key = (str(event_id), str(entry.get("market_id") or ""),
                   str(entry.get("specifier") or "").strip())
            block = blocks.get(key)
            if block is None:
                block = blocks[key] = _new_block(
                    key[0], key[1], key[2], entry.get("market"),
                    "closing_prices_t25_35")
            _add_outcome(block, entry.get("outcome"), entry.get("odds"),
                         entry.get("usable"), seen, entry.get("source"))
    return blocks


# ── completeness + explicit probability ─────────────────────────────

def _gb_target_ok(outcome):
    """Range label must cover a non-empty slice of the exact
    partition (the engine returns 0.0 for e.g. '9-9' if priced —
    a fake prob this guard exists to refuse)."""
    oc = str(outcome).strip()
    if oc in _GB_EXACT:
        return True
    m = re.fullmatch(r"(\d+)-(\d+)(\+)?", oc)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return 0 <= lo <= hi <= 5
    m = re.fullmatch(r"(\d+)\+", oc)
    return bool(m) and 0 <= int(m.group(1)) <= 5


def _excluded_labels_ok(labels):
    """Contiguous exact-total partition labels {0..n, (n+1)+}:
    match {0,1,2,3,4,5+} (K=6) or a team/half variant {0,1,2,3+}
    (K=4). A gap means a missing sibling and a wrong K-1 divisor."""
    nums = sorted(int(k) for k in labels if str(k).isdigit())
    tails = [k for k in labels if re.fullmatch(r"\d+\+", str(k))]
    if len(tails) != 1 or len(nums) + 1 != len(labels) or not nums:
        return False
    return nums == list(range(len(nums))) and \
        tails[0] == "%d+" % len(nums)


def explicit_prob(leg, block, margin_fn):
    """(prob_points|None, method|None, reason|None) for one leg
    against one whole block. Completeness first, engine margin
    removal second; any doubt is a listed miss, never a guess."""
    fam = _family(leg)
    outcome = str((leg or {}).get("outcome") or "").strip()
    if fam not in _FAMILY_METHOD:
        return None, None, "unknown_family_no_method:%s" % (fam or "?")
    method, expected = _FAMILY_METHOD[fam]
    outcomes = dict(block.get("outcomes") or {})
    name = str(block.get("market_name") or "")

    # Market-name cross-check: an id/name drift must not silently
    # apply the wrong overlap convention to a different market.
    if name:
        low = name.lower()
        if method == METHOD_DC and "double chance" not in low:
            return None, None, "method_name_mismatch"
        if method == METHOD_EXCLUDED and "excluded" not in low:
            return None, None, "method_name_mismatch"
        if method == METHOD_GB and not name.startswith("Goal Bounds"):
            return None, None, "method_name_mismatch"

    if method == METHOD_DC:
        canon = {}
        for key, odds in outcomes.items():
            c = _DC_CANON.get(str(key).strip().lower())
            if c is None or c in canon:
                return None, None, "dc_unexpected_outcome_set"
            canon[c] = odds
        if set(canon) != set(_DC_CANON.values()):
            return None, None, "dc_incomplete_trio"
        target = _DC_CANON.get(outcome.lower())
        if target is None:
            return None, None, "dc_outcome_unrecognised"
        market = {"name": "Double Chance", "outcomes": canon}
        return _finish(margin_fn, market, target, method)

    if method == METHOD_GB:
        if name and name != "Goal Bounds":
            # Team/half variants partition differently (e.g. 0..3+);
            # the engine path hardcodes the match partition, so a
            # variant prob would be fake. Listed miss, consistent
            # with the taken-implied path.
            return None, None, "goal_bounds_variant_unsupported"
        if outcome not in outcomes:
            return None, None, "outcome_absent"
        if not _gb_target_ok(outcome):
            return None, None, "goal_bounds_range_unresolvable"
        if any(k not in outcomes for k in _GB_EXACT):
            return None, None, "goal_bounds_exact_partition_incomplete"
        # Prune to exact partition + target: the prob depends only
        # on those, so a dead irrelevant range price must not poison
        # it (the engine rejects a market with ANY odds <= 1).
        pruned = {k: outcomes[k] for k in _GB_EXACT}
        pruned[outcome] = outcomes[outcome]
        market = {"name": "Goal Bounds", "outcomes": pruned}
        return _finish(margin_fn, market, outcome, method)

    if method == METHOD_EXCLUDED:
        if outcome not in outcomes:
            return None, None, "outcome_absent"
        if not _excluded_labels_ok(list(outcomes)):
            return None, None, "excluded_label_set_incomplete"
        market = {"name": name or "Excluded Goals", "outcomes": outcomes}
        return _finish(margin_fn, market, outcome, method)

    # Partition families: exact outcome count, target present.
    if outcome not in outcomes:
        return None, None, "outcome_absent"
    if len(outcomes) != expected:
        return None, None, "partition_incomplete_or_extra"
    market = {"name": name or fam, "outcomes": outcomes}
    return _finish(margin_fn, market, outcome, method)


def _finish(margin_fn, market, outcome, method):
    for odds in market["outcomes"].values():
        if _valid_odds(odds) is None:
            return None, None, "invalid_or_dead_odds_in_block"
    try:
        frac = margin_fn(market, outcome)
    except Exception as exc:  # engine refuses -> listed miss
        return None, None, "margin_fn_error:%s" % type(exc).__name__
    if frac is None or not math.isfinite(float(frac)) or \
            not 0.0 < float(frac) < 1.0:
        return None, None, "margin_fn_no_prob"
    return round(float(frac) * 100.0, 4), method, None


# ── scores ──────────────────────────────────────────────────────────

def results_feed(results_doc, report):
    """results.json -> settler results_feed. Disputed/deferred/
    missing/other-status events are absent (pending + listed by the
    settler); only an explicit void status maps to void."""
    doc = results_doc or {}
    held = set()
    for field in ("disputed", "deferred"):
        for item in doc.get(field) or []:
            held.add(str(item.get("eventId") if isinstance(item, dict)
                         else item))
    feed = {}
    for fx in doc.get("fixtures") or []:
        if not isinstance(fx, dict):
            continue
        event_id = str(fx.get("eventId") or "")
        status = str(fx.get("status") or "").strip().lower()
        if not event_id or event_id in held:
            report["scores_held_disputed_deferred"] += 1
            continue
        if status in ("void", "voided"):
            feed[event_id] = {"status": "void"}
            report["scores_void"] += 1
        elif status == "ended" and fx.get("home_score") is not None \
                and fx.get("away_score") is not None:
            feed[event_id] = {"status": "finished",
                              "home_goals": int(fx["home_score"]),
                              "away_goals": int(fx["away_score"])}
            report["scores_finished"] += 1
        else:
            report["scores_pending_other_status"] += 1
    return feed


# ── leg resolution ──────────────────────────────────────────────────

def _leg_requests(rows):
    """Unique (event_id, half, leg) for target+shipped of /2 rows."""
    seen, requests = set(), []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("schema") != "b3_shadow/2":
            continue
        for half, field in (("blocked", "target"), ("shipped", "shipped")):
            leg = row.get(field)
            if not isinstance(leg, dict):
                continue
            key = (str(row.get("event_id") or ""), half,
                   str(leg.get("market_id") or ""), _spec(leg),
                   str(leg.get("outcome") or "").strip())
            if key in seen:
                continue
            seen.add(key)
            requests.append((str(row.get("event_id") or ""), half, leg))
    return requests


def _resolve(event_id, leg, primary, fallback, margin_fn):
    """Try exact-primary, exact-fallback, unique-name-primary,
    unique-name-fallback (whole blocks only). Returns
    (block|None, match_type, prob, method, reasons)."""
    outcome = str(leg.get("outcome") or "").strip()
    exact_key = (event_id, str(leg.get("market_id") or ""), _spec(leg))
    reasons = []
    tried = []
    for blocks, match in ((primary, "exact"), (fallback, "exact_fallback_tier")):
        block = blocks.get(exact_key)
        if block is None:
            reasons.append("%s:no_block" % match)
            continue
        tried.append(block)
        prob, method, reason = explicit_prob(leg, block, margin_fn)
        if prob is not None:
            return block, match, prob, method, reasons
        reasons.append("%s:%s" % (match, reason))
    # Name fallback: unique hit only, ambiguity is a miss.
    leg_name = str(leg.get("market") or "").strip().lower()
    if leg_name:
        for blocks, match in ((primary, "name_unique"),
                              (fallback, "name_unique_fallback_tier")):
            hits = [b for b in blocks.values()
                    if b["event_id"] == event_id
                    and b not in tried
                    and b["market_name"].strip().lower() == leg_name
                    and b["specifier"] == _spec(leg)
                    and outcome in b["outcomes"]]
            if len(hits) > 1:
                reasons.append("%s:ambiguous_%d" % (match, len(hits)))
                continue
            if len(hits) == 1:
                prob, method, reason = explicit_prob(leg, hits[0], margin_fn)
                if prob is not None:
                    return hits[0], match, prob, method, reasons
                reasons.append("%s:%s" % (match, reason))
    # No usable block: hand back the exact primary/fallback block if
    # one exists so closing_odds is still recorded with prob None.
    return (tried[0] if tried else None), "unresolved", None, None, reasons


def build_feeds(rows, capture_rows, closing_prices, results_doc,
                margin_fn=None):
    """-> {results_feed, closing_feed, report}. closing_feed entries
    keep the settler's {market_id, specifier, outcomes} shape and add
    `explicit`: {outcome: {closing_odds, closing_implied_prob,
    method, source, tier, match, source_market_id, reason}}."""
    margin_fn = margin_fn or default_margin_fn()
    report = Counter()
    report.update({"leg_requests": 0, "explicit_ok": 0, "explicit_miss": 0,
                   "usable_false_blocks_used": 0,
                   "usable_false_outcomes_in_used_blocks": 0,
                   "fallback_tier_used": 0, "name_fallback_used": 0,
                   "post_kickoff_or_bad_ts_rejected": 0,
                   "capture_rows_rejected": 0, "scores_finished": 0,
                   "scores_void": 0, "scores_held_disputed_deferred": 0,
                   "scores_pending_other_status": 0, "suspects": 0})
    by_method, by_tier, miss_reasons, entries = Counter(), Counter(), \
        Counter(), []
    primary = primary_blocks(capture_rows, report)
    fallback = fallback_blocks(closing_prices, report)
    feed_by_key = {}

    for event_id, half, leg in _leg_requests(rows):
        report["leg_requests"] += 1
        outcome = str(leg.get("outcome") or "").strip()
        block, match, prob, method, reasons = _resolve(
            event_id, leg, primary, fallback, margin_fn)
        closing_odds = None
        if block is not None and outcome in block["outcomes"]:
            closing_odds = _valid_odds(block["outcomes"][outcome])
        entry = {"event_id": event_id, "half": half,
                 "family": _family(leg), "outcome": outcome,
                 "closing_odds": closing_odds,
                 "closing_implied_prob": prob, "method": method,
                 "match": match, "reasons": reasons}
        if prob is not None:
            report["explicit_ok"] += 1
            by_method[method] += 1
            by_tier[block["tier"]] += 1
            if "fallback_tier" in match:
                report["fallback_tier_used"] += 1
            if match.startswith("name_unique"):
                report["name_fallback_used"] += 1
            false_outcomes = [o for o, u in block["usable"].items()
                              if u is False]
            if false_outcomes:
                report["usable_false_blocks_used"] += 1
                report["usable_false_outcomes_in_used_blocks"] += \
                    len(false_outcomes)
            entry["tier"] = block["tier"]
            entry["source_market_id"] = block["market_id"]
            if closing_odds and prob > 100.0 / closing_odds + 1e-4:
                entry["suspect"] = "fair_above_raw_underround_or_error"
                report["suspects"] += 1
        else:
            report["explicit_miss"] += 1
            # Root reason first (e.g. dc_incomplete_trio), not the
            # trailing fallback no_block that hides it.
            root = next((r for r in reasons
                         if not r.endswith(":no_block")),
                        reasons[-1] if reasons else "no_block")
            entry["root_reason"] = root
            miss_reasons[root] += 1
            entry["tier"] = block["tier"] if block else None
            entry["source_market_id"] = block["market_id"] if block else None
        entries.append(entry)

        if block is None:
            continue
        # Feed entry keyed by the LEG's join key, not the source
        # block's (name-fallback ids differ by construction).
        feed_key = (event_id, str(leg.get("market_id") or ""), _spec(leg))
        feed_entry = feed_by_key.get(feed_key)
        if feed_entry is None:
            feed_entry = feed_by_key[feed_key] = {
                "market_id": feed_key[1], "specifier": feed_key[2],
                "market_name": block["market_name"],
                "outcomes": {}, "explicit": {}}
        for name, odds in block["outcomes"].items():
            valid = _valid_odds(odds)
            if valid is not None:
                feed_entry["outcomes"][name] = valid
        if closing_odds is not None:
            feed_entry["outcomes"][outcome] = closing_odds
        prev = feed_entry["explicit"].get(outcome)
        explicit = {"closing_odds": closing_odds,
                    "closing_implied_prob": prob, "method": method,
                    "source": "adapter:margin_removed_implied_for_market"
                              if prob is not None else None,
                    "tier": entry["tier"], "match": match,
                    "source_market_id": entry["source_market_id"],
                    "reason": None if prob is not None else
                    entry.get("root_reason", "no_block")}
        if prev is None or (prev["closing_implied_prob"] is None
                            and prob is not None):
            feed_entry["explicit"][outcome] = explicit

    closing_feed = {}
    for (event_id, _mid, _sp), feed_entry in feed_by_key.items():
        closing_feed.setdefault(event_id, []).append(feed_entry)
    return {"results_feed": results_feed(results_doc, report),
            "closing_feed": closing_feed,
            "report": {**dict(report), "by_method": dict(by_method),
                       "by_tier": dict(by_tier),
                       "miss_reasons": dict(miss_reasons),
                       "entries": entries}}


# ── file loaders (caller picks run dirs / adjacent dates) ───────────

def load_capture_rows(paths):
    """Stream closing_odds jsonl(.gz) files, tagging _source_file so
    adjacent-day provenance survives into the adapter report.
    Malformed lines are skipped (fail-open), never fatal."""
    for path in paths or []:
        opener = gzip.open if str(path).endswith(".gz") else open
        try:
            fh = opener(path, "rt")
        except OSError:
            continue
        with fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    row["_source_file"] = os.path.basename(path)
                    yield row


def load_json(path):
    """closing_prices.json / results.json; missing/bad -> {} (the
    settler then lists pending/misses, fail-open)."""
    try:
        with open(path) as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}
