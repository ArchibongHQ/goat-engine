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
import json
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
    "story_selector.py", "selector_maths.py", "selector_grid.py",
    "one_engine.py",
    "slip_builder.py",
    "model_core.py", "goat_scoring.py", "goat_merge.py",
    "ne2_packet_adapter.py", "learning.py", "corners_pricing.py",
    "arbiter_core.py", "arbiter_card.py", "arbiter_slips.py",
    "arbiter_booking.py", "arbiter_live.py", "arbiter_producer.py",
    "arbiter_producers.py", "oracle_adapter.py",
    "oracle_bucket_stats.py",
    "v2_blend_live.py", "v2_verifier.py",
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
    # order stays classified, never pricing. Arbiter files are
    # pricing files above, not display files.
    "sportybet_stats_shadow.py", "karpathy_audit.py",
    "gismo_missing_fields.py", "weather_openmeteo.py",
    "weather_metnorway.py", "stats_extras.py",
    "fixture_full_data.py", "context_live.py", "v2_front_desk.py",
    "restored_endpoint_families.py", "decision_sources.py",
    "oracle_copy_joining.py",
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


# Peter zip hybrid broad ledger (20 Dec 2026): every enrichment key
# classified decision, display_only via section (e), shadow_candidate,
# or unexplained dead. Main candidate guard above stays fail closed.
BROAD_DECISION_MODULES = (
    "model_core.py",
    "goat_pricing.py",
    "goat_scoring.py",
    "corners_pricing.py",
    "ladder.py",
    "morning_scoring.py",
    "scoring.py",
    "story_selector.py",
    "selector_maths.py",
    "selector_grid.py",
    "validate_board.py",
    "board_gate.py",
    "gate_enrichment_v2.py",
    "slip_builder.py",
    "run_checklist.py",
    "goat_verify_reader.py",
    "one_engine.py",
    "goat_merge.py",
    "ne2_packet_adapter.py",
    "learning.py",
)

# Report / analysis modules: reads here count as presentation use, not
# decision use.
PRESENTATION_MODULES = (
    "build_report.py",
    "build_fixtures_file.py",
    "fixture_full_data.py",
    "board_presentation.py",
    "build_batch5.py",
    "coverage_honesty.py",
    "slip_honesty.py",
    "board_honesty.py",
    "build_early_analysis.py",
    "build_scorecard.py",
    "arbiter_card.py",
    "arbiter_shadow.py",
    "arbiter_core.py",
    "learning_integrity.py",
)

# Internal HTTP / scraper constants that appear as dict keys in enrich_v2.py
# but are never written to enrichment_v2.json or coverage_v2.json.
NON_OUTPUT_KEYS = frozenset({
    "User-Agent",
})

# Explicit presentation-only allow-list used only when the full-data
# presentation route is unavailable. (With the route present every leaf is
# rendered by fixture_full_data.render_full_fixture_data.)
DISPLAY_ONLY_KEYS = frozenset()


def broad_extract_output_keys(enrich_path):
    """Return the set of string output keys found in enrich_v2.py."""
    with open(enrich_path, encoding="utf-8", errors="replace") as fh:
        tree = ast.parse(fh.read(), filename=enrich_path)
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k in node.keys:
                if isinstance(k, ast.Constant) and isinstance(k.value, str) \
                        and not k.value.startswith("_") \
                        and k.value not in NON_OUTPUT_KEYS:
                    keys.add(k.value)
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            sl = node.slice
            if isinstance(sl, ast.Constant) and isinstance(sl.value, str) \
                    and not sl.value.startswith("_") \
                    and sl.value not in NON_OUTPUT_KEYS:
                keys.add(sl.value)
    return keys


def _broad_dict_reads(source, filename="<module>"):
    """String keys read from dicts: get/pop/setdefault, subscript, `in`."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        raise ValueError("syntax error in %s: %s" % (filename, exc)) from exc
    reads = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("get", "pop", "setdefault") \
                and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            reads.add(node.args[0].value)
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            sl = node.slice
            if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                reads.add(sl.value)
        elif isinstance(node, ast.Compare):
            operands = [node.left] + list(node.comparators)
            ops = node.ops
            for i, op in enumerate(ops):
                if isinstance(op, (ast.In, ast.NotIn)):
                    left = operands[i]
                    if isinstance(left, ast.Constant) and isinstance(left.value, str):
                        reads.add(left.value)
    return reads


def broad_scan_readers(files_dir, modules=None):
    """Map key -> sorted reader module filenames for scanned modules."""
    if modules is None:
        modules = BROAD_DECISION_MODULES + PRESENTATION_MODULES
    readers = {}
    scanned = []
    parse_failures = []
    for name in modules:
        path = os.path.join(files_dir, name)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            source = fh.read()
        scanned.append(name)
        try:
            reads = _broad_dict_reads(source, name)
        except ValueError as exc:
            parse_failures.append(str(exc))
            continue
        for key in reads:
            readers.setdefault(key, set()).add(name)
    return ({k: sorted(v) for k, v in readers.items()}, scanned,
            parse_failures)


def broad_display_route_available(files_dir):
    """True when section (e) full-data renderer is wired in this files dir."""
    ff = os.path.join(files_dir, "fixture_full_data.py")
    bf = os.path.join(files_dir, "build_fixtures_file.py")
    if not (os.path.isfile(ff) and os.path.isfile(bf)):
        return False
    try:
        ffs = open(ff, encoding="utf-8", errors="replace").read()
        bfs = open(bf, encoding="utf-8", errors="replace").read()
    except OSError:
        return False
    return ("def render_full_fixture_data" in ffs
            and "render_full_fixture_data" in bfs
            and "(e) Full data" in bfs
            and "full_payload" in bfs)


def broad_load_shadow_candidates(files_dir):
    """key -> promotion bar id from promotion_bars.json consumption_keys."""
    path = os.path.join(files_dir, "promotion_bars.json")
    out = {}
    bars = []
    try:
        with open(path, encoding="utf-8") as fh:
            reg = json.load(fh)
        bars = reg.get("bars") or []
    except (OSError, ValueError):
        return out, bars
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        bid = bar.get("id")
        keys = bar.get("consumption_keys") or []
        if isinstance(keys, str):
            keys = [keys]
        for key in keys:
            if isinstance(key, str) and key and bid:
                out[key] = bid
    return out, bars


def build_broad_ledger(files_dir=None):
    """Return the ledger payload for files_dir."""
    files_dir = os.path.abspath(files_dir or HERE)
    enrich_path = os.path.join(files_dir, "enrich_v2.py")
    if not os.path.isfile(enrich_path):
        raise FileNotFoundError("enrich_v2.py not found in %s" % files_dir)
    keys = broad_extract_output_keys(enrich_path)
    readers, scanned, parse_failures = broad_scan_readers(files_dir)
    shadow, bars = broad_load_shadow_candidates(files_dir)
    route = broad_display_route_available(files_dir)
    decision_set = set(BROAD_DECISION_MODULES)
    display_only = []
    shadow_candidates = {}
    unexplained_dead = []
    statuses = {}
    for key in sorted(keys):
        rd = readers.get(key, [])
        decis = [m for m in rd if m in decision_set]
        pres = [m for m in rd if m not in decision_set]
        if decis:
            status = "decision"
        elif key in shadow:
            status = "shadow_candidate"
            shadow_candidates[key] = shadow[key]
        elif pres or route or key in DISPLAY_ONLY_KEYS:
            status = "display_only"
            display_only.append(key)
        else:
            status = "dead"
            unexplained_dead.append(key)
        statuses[key] = status
    counts = {}
    for st in statuses.values():
        counts[st] = counts.get(st, 0) + 1
    payload = {
        "_doc": ("Consumption ledger: non-underscore keys map each "
                 "enrich_v2.py output key to its reader modules. "
                 "display_only keys are routed to presentation only; "
                 "shadow_candidate keys are pre-registered bars; "
                 "unexplained_dead must be empty."),
        "_modules": {
            "decision": list(BROAD_DECISION_MODULES),
            "presentation": list(PRESENTATION_MODULES),
            "scanned": scanned,
        },
        "_display_route": bool(route),
        "_status_counts": dict(sorted(counts.items())),
        "_display_only": display_only,
        "_shadow_candidates": shadow_candidates,
        "_unexplained_dead": unexplained_dead,
        "_bars_loaded": len(bars),
        "_parse_failures": parse_failures,
    }
    for key in sorted(keys):
        payload[key] = readers.get(key, [])
    return payload


def validate_broad_ledger(payload, files_dir=None):
    """Return list of problems for a ledger payload."""
    problems = []
    if not isinstance(payload, dict):
        return ["ledger payload is not an object"]
    dead = payload.get("_unexplained_dead") or []
    if dead:
        problems.append("%d unexplained dead enrichment key(s): %s"
                        % (len(dead), ", ".join(map(str, dead[:12]))))
    keys = [k for k in payload if not str(k).startswith("_")]
    if not keys:
        problems.append("no enrichment keys discovered")
    for key in keys:
        if not isinstance(payload.get(key), list):
            problems.append("key %r does not map to a reader list" % key)
    for fail in payload.get("_parse_failures") or []:
        problems.append("parse failure: %s" % fail)
    counts = payload.get("_status_counts") or {}
    if counts.get("dead", 0):
        problems.append("status_counts dead=%s" % counts.get("dead"))
    # shadow candidates must be registered bars in promotion_bars.json
    if files_dir:
        shadow, _bars = broad_load_shadow_candidates(files_dir)
        for key in (payload.get("_shadow_candidates") or {}):
            if key not in shadow:
                problems.append(
                    "shadow candidate %r is not in promotion_bars.json "
                    "consumption_keys" % key)
    return problems


def write_broad_ledger(files_dir=None, out_path=None):
    """Build + write consumption_ledger.json. Returns (payload, problems)."""
    files_dir = os.path.abspath(files_dir or HERE)
    payload = build_broad_ledger(files_dir)
    problems = validate_broad_ledger(payload, files_dir)
    if out_path is None:
        out_path = os.path.join(files_dir, "consumption_ledger.json")
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, out_path)
    return payload, problems


def broad_summary_line(payload, problems=None):
    for fail in payload.get("_parse_failures") or []:
        problems.append("parse failure: %s" % fail)
    counts = payload.get("_status_counts") or {}
    keys = sum(1 for k in payload if not str(k).startswith("_"))
    line = ("consumption ledger: %d keys (%d decision, %d display_only, "
            "%d shadow_candidate, %d dead)"
            % (keys, counts.get("decision", 0), counts.get("display_only", 0),
               counts.get("shadow_candidate", 0), counts.get("dead", 0)))
    if problems:
        line += " - PROBLEMS: " + "; ".join(problems[:3])
    return line


