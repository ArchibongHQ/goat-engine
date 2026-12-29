"""Automatic cloud shard dispatch for AI Mode gap queries.

Purpose: lane 4561 found the cloud answers seam exists but nobody
dispatches shards automatically, so a board can run with evidence
files zero and expected goals consumed zero. This module is the
dispatcher half. It takes the existing cloud query pack tiers and
an injected shard runner, sends expected goals first in small
exact batches, and returns answers verbatim keyed by exact query
for the existing cloud_raw_text_ask ingest seam.

Inputs: pack tiers as build_cloud_query_pack returns them, and a
runner callable taking a list of exact query strings and returning
a dict of exact query to raw answer text. A runner may raise
ShardBlocked, or return a captcha or usage limit answer, to stop
its shard.

Outputs: a census dict with the verbatim answers map, per tier
answered, blocked and pending counts, and named refusals. Nothing
here edits, summarises or repairs an answer. Parser validation
downstream judges what arrived.
"""

TIER_ORDER = ("xg_all_fixtures", "referee_injuries_shared",
              "stats_gap_thin", "rate_fields")
BLOCK_MARKERS = ("captcha", "usage limit", "usage_limit",
                 "unusual traffic")


class ShardBlocked(Exception):
    """One shard hit a block or limit and stops. Later shards run."""


def _is_block_answer(text):
    if not isinstance(text, str):
        return False
    low = text.lower()
    return any(marker in low for marker in BLOCK_MARKERS)


def ordered_entries(tiers):
    """Flatten pack tiers expected goals first, unknown tiers last."""
    by_name = {}
    for tier in tiers or []:
        if isinstance(tier, dict):
            by_name.setdefault(str(tier.get("tier") or ""), tier)
    names = [n for n in TIER_ORDER if n in by_name]
    names += [n for n in by_name if n not in TIER_ORDER]
    entries = []
    for name in names:
        for entry in by_name[name].get("entries") or []:
            if isinstance(entry, dict) and entry.get("query"):
                entries.append((name, entry))
    return entries


def dispatch_cloud_shards(tiers, runner, shard_size=8):
    """Dispatch exact queries to cloud shards, expected goals first.

    Each shard is one runner call with at most shard_size exact
    queries. A blocked shard stops and its unanswered queries stay
    pending by name; later shards still run. Answers keyed by a
    query nobody asked refuse by name and never enter the map.
    Queries a shard drops silently stay pending by name.
    """
    if shard_size < 1:
        raise ValueError("shard_size must be at least 1")
    entries = ordered_entries(tiers)
    answers = {}
    census = {}
    pending, refused, blocked_shards = [], [], 0
    for name, _entry in entries:
        census.setdefault(name, {"queued": 0, "answered": 0,
                                 "blocked": 0, "pending": 0})
        census[name]["queued"] += 1
    for start in range(0, len(entries), shard_size):
        shard = entries[start:start + shard_size]
        queries = [str(entry["query"]) for _name, entry in shard]
        try:
            returned = runner(list(queries)) or {}
        except ShardBlocked:
            returned = {}
            blocked_shards += 1
            for name, entry in shard:
                census[name]["blocked"] += 1
                pending.append(str(entry["query"]))
            continue
        if not isinstance(returned, dict):
            returned = {}
        asked = set(queries)
        for query in returned:
            if query not in asked:
                refused.append(str(query))
        shard_blocked = any(_is_block_answer(returned.get(q))
                            for q in queries)
        if shard_blocked:
            blocked_shards += 1
        for name, entry in shard:
            query = str(entry["query"])
            text = returned.get(query)
            if isinstance(text, str) and text.strip() \
                    and not _is_block_answer(text):
                answers[query] = text
                census[name]["answered"] += 1
            elif shard_blocked:
                census[name]["blocked"] += 1
                pending.append(query)
            else:
                census[name]["pending"] += 1
                pending.append(query)
    return {"answers": answers, "tiers": census,
            "pending_queries": pending,
            "refused_unknown_queries": refused,
            "blocked_shards": blocked_shards,
            "queued": len(entries), "answered": len(answers)}
