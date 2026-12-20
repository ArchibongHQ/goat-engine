"""Slice 5 consumption ledger (20 Dec 2026).

Acquired data must be wired in, consumed, traced and measured. This
ledger traces four shadow candidates by AST scan of the engine
source: ht conversion, referee, travel and altitude. Each reader is
classified display only or pricing. A pricing reader with no dated
promotion bar is unexplained and fails the test. Registering a bar
is not promotion: promoted stays False until the bar result clears
promotion_bars.evaluate and the owner approves.

Fail closed guards: a candidate key in a file that is neither a
known display file nor a known pricing file is unexplained, and a
file that does not parse is unexplained. Batch drivers are excluded
by name, as in the rating tripwire, because they are dated run
scripts, not the engine surface.
"""
import ast
import os

HERE = os.path.dirname(os.path.abspath(__file__))

CANDIDATES = {
    "ht_conversion": {
        "bar_id": "slice5-ht-conversion",
        "keys": ("ht_win", "ht_draw", "ht_loss", "ht_conversion",
                 "conversion_rate", "half_time_conversion"),
    },
    "referee": {
        "bar_id": "slice5-referee",
        "keys": ("referee", "referee_averages", "referee_avg",
                 "cards_per_game"),
    },
    "travel": {
        "bar_id": "slice5-travel",
        "keys": ("travel_distance", "travel_km"),
    },
    "altitude": {
        "bar_id": "slice5-altitude",
        "keys": ("altitude_m", "elevation_m"),
    },
}

# Files whose reads can move a price, a rank or a pick.
PRICING_FILES = {
    "story_selector.py", "one_engine.py", "slip_builder.py",
    "model_core.py", "goat_scoring.py", "goat_merge.py",
    "ne2_packet_adapter.py", "learning.py", "corners_pricing.py",
    "arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
    "arbiter_booking.py", "arbiter_live.py", "arbiter_producer.py",
    "arbiter_producers.py",
}
# Files whose reads only acquire, enrich, display or record.
DISPLAY_FILES = {
    "enrich_v2.py", "early_enrich_v2.py", "build_report.py",
    "build_fixtures_file.py", "reader_evidence.py",
    "livescore_referee.py", "livescore_join.py", "livescore_fetch.py",
    "livescore_phaseb.py", "football_data_loader.py",
    "football_data_refresh.py", "preview_search.py",
    "accel_dedup_stage.py", "acquire.py", "early_acquire_stats.py",
    "book_signals.py", "coverage_honesty.py", "history_lookup.py",
    "consumption_ledger.py", "promotion_bars.py", "rating_rules.py",
    # Record only derivations: traced here so a merge in either
    # order stays classified, never pricing.
    "sportybet_stats_shadow.py", "karpathy_audit.py",
    "gismo_missing_fields.py", "weather_openmeteo.py",
    "weather_metnorway.py",
}
EXCLUDED_PREFIXES = ("analyze_batch", "analyse_batch", "build_batch",
                     "build_early_analysis")


def _readers_in_file(path, name):
    """AST string constant readers, grouped by candidate."""
    with open(path, encoding="utf-8", errors="ignore") as f:
        tree = ast.parse(f.read(), filename=name)
    key_to_cand = {}
    for cand, spec in CANDIDATES.items():
        for key in spec["keys"]:
            key_to_cand[key] = cand
    out = {cand: [] for cand in CANDIDATES}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            cand = key_to_cand.get(node.value)
            if cand:
                out[cand].append({"file": name, "line": node.lineno,
                                  "key": node.value})
    return out


_CACHE = {}


def build_ledger(root=None):
    """Scan top level engine modules and classify every reader."""
    root = root or HERE
    if root in _CACHE:
        return _CACHE[root]
    import promotion_bars as pb
    bar_ids = {b["id"] for b in pb.load()["bars"]}
    candidates = {}
    for cand, spec in CANDIDATES.items():
        candidates[cand] = {
            "bar_id": spec["bar_id"] if spec["bar_id"] in bar_ids else None,
            "promoted": False,
            "display_only_readers": [],
            "pricing_readers": [],
            "unclassified_readers": [],
        }
    parse_failures = []
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py"):
            continue
        if name.startswith(EXCLUDED_PREFIXES):
            continue
        try:
            found = _readers_in_file(os.path.join(root, name), name)
        except (SyntaxError, ValueError) as exc:
            parse_failures.append({"file": name, "error": str(exc)[:160]})
            continue
        for cand, readers in found.items():
            if not readers:
                continue
            if name in PRICING_FILES:
                bucket = "pricing_readers"
            elif name in DISPLAY_FILES:
                bucket = "display_only_readers"
            else:
                bucket = "unclassified_readers"
            candidates[cand][bucket].extend(readers)
    ledger = {"candidates": candidates, "parse_failures": parse_failures}
    _CACHE[root] = ledger
    return ledger


def unexplained(ledger):
    """Pricing or unclassified readers with no bar, plus parse fails.

    A pricing reader with a registered bar is explained and traced,
    never promoted by registration alone. Display only readers are
    always explained.
    """
    problems = []
    for cand, entry in (ledger.get("candidates") or {}).items():
        if entry.get("pricing_readers") and not entry.get("bar_id"):
            problems.append(
                "%s: %d pricing reader(s) with no promotion bar"
                % (cand, len(entry["pricing_readers"])))
        if entry.get("unclassified_readers"):
            problems.append(
                "%s: %d unclassified reader(s), classify the file"
                % (cand, len(entry["unclassified_readers"])))
        if entry.get("promoted"):
            problems.append("%s: promoted flag set in ledger" % cand)
    for fail in ledger.get("parse_failures") or []:
        problems.append("parse failure: %s" % fail["file"])
    return problems
