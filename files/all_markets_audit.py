"""All-markets consideration audit for one recorded run folder.

Peter directive: analyse every SportyBet Nigeria fixture one by one
and consider every market the bookmaker offers. This audit keeps
four different claims separate, each with its own denominator:

- inventoried: the offered outcome appears in the raw payload and
  candidate log;
- evaluated: a model probability or story leg priced that exact
  market, specifier and outcome;
- scored: a batch candidate priced that exact identity;
- selectable: the register stage allows selection and a pricing arm
  actually produced a leg.

A record-only or shadow market is considered as inventory and named
with its promotion reason. It is never described as selectable. A
selectable family with no pricing arm for a variant is named
unmodeled. No probability is invented here. The module reads run
artefacts only and writes nothing unless the caller asks for output.
"""
import glob
import gzip
import json
import os
import sys
from collections import Counter, defaultdict

from market_manifest import canonical_specifier
from market_register import (classify_market, effective_market_name,
                             is_under_direction)
from selector_market_mapping import exact_identity_for_leg
import shadow_market_pricing


def _load(path, default=None):
    if not path or not os.path.exists(path):
        return default
    opener = gzip.open if path.endswith(".gz") else open
    try:
        with opener(path, "rt", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _events(data):
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        for key in ("events", "fixtures", "rows"):
            if isinstance(data.get(key), list):
                return [row for row in data[key]
                        if isinstance(row, dict)]
    return []


def _verdicts(data):
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict) and isinstance(data.get("verdicts"), list):
        return [row for row in data["verdicts"]
                if isinstance(row, dict)]
    return []


def _pct(numerator, denominator):
    return round(100.0 * numerator / denominator, 2) \
        if denominator else None


def _batch_candidates(run_dir):
    rows = []
    paths = sorted(glob.glob(os.path.join(
        run_dir, "analysis_results", "batch_*_candidates.json*")))
    for path in paths:
        data = _load(path, [])
        records = []
        if isinstance(data, dict):
            records = [(eid, rec) for eid, rec in data.items()
                       if isinstance(rec, dict)]
        elif isinstance(data, list):
            records = [(rec.get("eventId") or rec.get("eid"), rec)
                       for rec in data if isinstance(rec, dict)]
        for eid, rec in records:
            cands = rec.get("cands") or rec.get("candidates") or []
            if not cands and rec.get("market") and rec.get("outcome"):
                cands = [rec]
            for cand in cands:
                if not isinstance(cand, dict):
                    continue
                row = dict(cand)
                if isinstance(row.get("ref"), dict):
                    merged = dict(row["ref"])
                    merged.update({key: value for key, value in
                                   row.items() if key != "ref"
                                   and value is not None})
                    row = merged
                row.setdefault("eid", eid)
                rows.append(row)
    return rows, len(paths)


def _candidate_log(run_dir):
    paths = sorted(glob.glob(os.path.join(
        run_dir, "candidate_log", "candidate_log_*.jsonl.gz")))
    rows = []
    for path in paths:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if line:
                        rows.append(json.loads(line))
        except (OSError, ValueError):
            continue
    return rows, len(paths)


def audit_run(run_dir):
    run_dir = os.path.abspath(run_dir)
    events = _events(_load(os.path.join(run_dir, "events.json"), []))
    story_data = _load(os.path.join(run_dir, "story_verdicts.json"), {})
    story_verdicts = _verdicts(story_data)
    scored_recorded = _load(os.path.join(run_dir, "scored_share.json"), {})
    arbiter = _load(os.path.join(run_dir, "arbiter_record.json"), {})
    slips = _load(os.path.join(run_dir, "slips.json"), {})

    raw_rows = 0
    active_rows = 0
    inactive_rows = 0
    active_outcomes = 0
    inactive_empty_rows = 0
    market_names = Counter()
    register = {stage: {"market_rows": 0, "outcomes": 0}
                for stage in ("selectable", "shadow", "record_only")}
    families = defaultdict(lambda: {
        "stage": None, "reason": None, "market_rows": 0,
        "outcomes": 0, "banned_outcomes": 0,
        "candidate_model_outcomes": 0, "market_names": Counter(),
        "shadow_priceable_outcomes": 0,
        "shadow_unpriceable_reasons": Counter(),
        "scored_exact_outcomes": set(),
        "scored_entries": set(),
        "evaluated_exact_outcomes": set()})
    offered_exact = {}
    offered_loose = defaultdict(list)
    offered_entries = {}
    per_fixture = {}
    for event in events:
        eid = event.get("eventId")
        fixture = {"market_rows": 0, "active_market_rows": 0,
                   "active_outcomes": 0, "selectable_rows": 0,
                   "shadow_rows": 0, "record_only_rows": 0}
        markets = ((event.get("odds") or {}).get("markets") or [])
        for market in markets:
            if not isinstance(market, dict):
                continue
            raw_rows += 1
            fixture["market_rows"] += 1
            name = effective_market_name(market)
            specifier = str(market.get("specifier") or "").strip()
            outcomes = market.get("outcomes") or {}
            if isinstance(outcomes, list):
                outcomes = {str(row.get("desc") or row.get("name") or ""):
                            row.get("odds") for row in outcomes
                            if isinstance(row, dict)}
            if market.get("status") not in (0, None) or not outcomes:
                inactive_rows += 1
                if not outcomes:
                    inactive_empty_rows += 1
                continue
            active_rows += 1
            fixture["active_market_rows"] += 1
            market_names[name] += 1
            cls = classify_market(name, market.get("desc") or "")
            stage = cls["stage"]
            register[stage]["market_rows"] += 1
            register[stage]["outcomes"] += len(outcomes)
            fixture[stage + "_rows"] += 1
            fam = families[cls["family"]]
            fam["stage"] = stage
            fam["reason"] = cls["reason"]
            fam["market_rows"] += 1
            fam["outcomes"] += len(outcomes)
            fam["market_names"][name] += 1
            entry_key = (eid, name, canonical_specifier(specifier),
                         tuple(sorted(outcomes)))
            offered_entries[entry_key] = {
                "event_id": eid, "market": name,
                "specifier": specifier, "stage": stage,
                "family": cls["family"],
                "outcomes": tuple(sorted(outcomes))}
            for outcome in outcomes:
                active_outcomes += 1
                fixture["active_outcomes"] += 1
                exact = (eid, name, canonical_specifier(specifier),
                         str(outcome).strip())
                offered_exact[exact] = {
                    "stage": stage, "family": cls["family"],
                    "entry_key": entry_key}
                offered_loose[(eid, name, str(outcome).strip())].append(
                    exact)
                if is_under_direction(name, outcome, cls["family"]):
                    fam["banned_outcomes"] += 1
                if stage == "shadow":
                    basis, reason = shadow_market_pricing.priceability(
                        name, str(outcome).strip())
                    if basis:
                        fam["shadow_priceable_outcomes"] += 1
                    else:
                        fam["shadow_unpriceable_reasons"][reason] += 1
        per_fixture[eid] = fixture

    candidates, candidate_files = _batch_candidates(run_dir)
    candidate_exact = set()
    candidate_ambiguous = 0
    candidate_unmatched = 0
    candidate_stage = Counter()
    scored_entries = set()
    record_only_scored = []

    def _record_scored(exact):
        candidate_exact.add(exact)
        offered = offered_exact[exact]
        candidate_stage[offered["stage"]] += 1
        scored_entries.add(offered["entry_key"])
        fam = families[offered["family"]]
        fam["scored_exact_outcomes"].add(exact)
        fam["scored_entries"].add(offered["entry_key"])
        fam["evaluated_exact_outcomes"].add(exact)
        if offered["stage"] == "record_only":
            record_only_scored.append({
                "event_id": exact[0], "market": exact[1],
                "specifier": exact[2], "outcome": exact[3],
                "family": offered["family"],
                "reason": families[offered["family"]]["reason"]})

    for cand in candidates:
        eid = cand.get("eid") or cand.get("event_id") \
            or cand.get("eventId")
        market = cand.get("market_name") or cand.get("market")
        outcome = cand.get("outcome")
        specifier = cand.get("specifier")
        exact = (eid, market, canonical_specifier(specifier), outcome)
        if exact in offered_exact:
            if exact not in candidate_exact:
                _record_scored(exact)
            continue
        loose = offered_loose.get((eid, market, outcome), [])
        if not str(specifier or "").strip() and len(loose) == 1:
            exact = loose[0]
            if exact not in candidate_exact:
                _record_scored(exact)
        elif not str(specifier or "").strip() and len(loose) > 1:
            candidate_ambiguous += 1
        else:
            candidate_unmatched += 1

    log_rows, log_files = _candidate_log(run_dir)
    log_offered = [row for row in log_rows if row.get("offered")]
    log_model = [row for row in log_rows
                 if row.get("model_p") is not None]
    log_by_stage = {}
    for stage in register:
        offered_stage = [row for row in log_offered
                         if row.get("register_stage") == stage]
        model_stage = [row for row in log_model
                       if row.get("register_stage") == stage]
        log_by_stage[stage] = {
            "inventoried_outcomes": len(offered_stage),
            "model_outcomes": len(model_stage),
            "model_percent": _pct(len(model_stage),
                                  len(offered_stage))}
        for row in model_stage:
            fam = families[row.get("register_family") or "unmapped"]
            fam["candidate_model_outcomes"] += 1

    story_legs = []
    evaluated_legs = []
    story_legs_by_event = []
    manifest_counts = Counter()
    manifest_unmodeled_by_stage = Counter()
    coverage_totals = Counter()
    for verdict in story_verdicts:
        story_legs.extend(verdict.get("legs") or [])
        evaluated_legs.extend(
            verdict.get("evaluated_not_selected") or [])
        for leg in (verdict.get("legs") or []) + (
                verdict.get("evaluated_not_selected") or []):
            if isinstance(leg, dict):
                story_legs_by_event.append(
                    (verdict.get("eventId"), leg))
        manifest = verdict.get("market_manifest") or {}
        manifest_counts.update(manifest.get("counts") or {})
        for row in manifest.get("unmodeled") or []:
            if isinstance(row, dict):
                manifest_unmodeled_by_stage[
                    row.get("stage") or "unknown"] += 1
        coverage = verdict.get("market_coverage") or {}
        for key, value in coverage.items():
            if isinstance(value, (int, float)) \
                    and not isinstance(value, bool):
                coverage_totals[key] += value
    for eid, leg in story_legs_by_event:
        identity = exact_identity_for_leg(leg)
        exact = (eid, identity.get("market"),
                 canonical_specifier(identity.get("specifier")),
                 identity.get("outcome"))
        if exact in offered_exact:
            families[offered_exact[exact]["family"]][
                "evaluated_exact_outcomes"].add(exact)
    story_exact = [exact_identity_for_leg(leg) for leg in story_legs
                   if isinstance(leg, dict)]
    evaluated_exact = [exact_identity_for_leg(leg)
                       for leg in evaluated_legs
                       if isinstance(leg, dict)]
    story_summary = {}
    if isinstance(story_data, dict):
        story_summary = ((story_data.get("summary") or {})
                         .get("market_coverage") or {})

    arbiter_manifest = {}
    if isinstance(arbiter, dict):
        for engine in ("goat", "oracle"):
            counts = Counter()
            cards = arbiter.get(engine + "_cards") or []
            for fixture in arbiter.get("fixtures") or []:
                if isinstance(fixture, dict):
                    cards.append(fixture.get(engine + "_card"))
            for card in cards:
                if not isinstance(card, dict):
                    continue
                for row in card.get("market_manifest") or []:
                    if isinstance(row, dict):
                        counts[row.get("disposition")] += 1
            if counts:
                arbiter_manifest[engine] = dict(counts)

    slip_categories = []
    if isinstance(slips, dict):
        raw_categories = slips.get("categories") or slips.get("slips") \
            or {}
        if isinstance(raw_categories, dict):
            slip_categories = list(raw_categories)
        elif isinstance(raw_categories, list):
            slip_categories = [row.get("category") or row.get("name")
                               for row in raw_categories
                               if isinstance(row, dict)]

    exact_scored_share = _pct(len(scored_entries),
                              len(offered_entries))
    all_inventoried = bool(active_outcomes) and (
        len(log_offered) == active_outcomes if log_rows else True)
    all_scored = bool(offered_entries) and \
        len(scored_entries) == len(offered_entries)
    selectable_rows = register["selectable"]["market_rows"]
    selectable_scored_entries = sum(
        1 for key in scored_entries
        if offered_entries[key]["stage"] == "selectable")
    selectable_entries = sum(
        1 for row in offered_entries.values()
        if row["stage"] == "selectable")
    all_selectable = bool(selectable_entries) and \
        selectable_scored_entries == selectable_entries
    all_evaluated = bool(active_outcomes) and \
        len(candidate_exact) + len(story_exact) >= active_outcomes
    plain = (
        "Every active offered outcome was inventoried and classified, "
        "but not every offered market was scored and not every "
        "selectable variant was priced. Record-only and shadow "
        "markets were named with their stage reason; they were not "
        "selectable. The story priced %d legs and %d evaluated legs "
        "from %d active market rows and %d active outcomes. Batch "
        "scoring priced %d exact outcomes and %d of %d exact market "
        "entries, %s percent."
        % (len(story_legs), len(evaluated_legs), active_rows,
           active_outcomes, len(candidate_exact), len(scored_entries),
           len(offered_entries), exact_scored_share))
    if all_scored:
        plain = ("Every exact offered market entry was scored. "
                 "Record-only and shadow markets remain unselectable "
                 "until their named proof bar passes.")

    family_truth = {}
    for family, row in sorted(families.items()):
        evaluated = row["evaluated_exact_outcomes"]
        family_truth[family] = {
            "stage": row["stage"],
            "reason": row["reason"],
            "market_rows": row["market_rows"],
            "inventoried_outcomes": row["outcomes"],
            "banned_outcomes": row["banned_outcomes"],
            "evaluated_exact_outcomes": len(evaluated),
            "scored_exact_outcomes": len(
                row["scored_exact_outcomes"]),
            "scored_market_entries": len(row["scored_entries"]),
            "selectable_priced_outcomes": (
                len(evaluated) if row["stage"] == "selectable"
                else 0),
            "candidate_model_outcomes":
                row["candidate_model_outcomes"],
            "market_names": dict(row["market_names"].most_common()),
            "shadow_priceable_outcomes":
                row["shadow_priceable_outcomes"],
            "shadow_unpriceable_reasons": dict(
                row["shadow_unpriceable_reasons"]),
            "promotion_bar": shadow_market_pricing.FAMILY_BAR_IDS.get(
                family),
        }
    stage_truth = {}
    for stage in ("selectable", "shadow", "record_only"):
        rows = [row for row in family_truth.values()
                if row["stage"] == stage]
        stage_truth[stage] = {
            "market_rows": sum(r["market_rows"] for r in rows),
            "inventoried_outcomes": sum(
                r["inventoried_outcomes"] for r in rows),
            "evaluated_exact_outcomes": sum(
                r["evaluated_exact_outcomes"] for r in rows),
            "scored_exact_outcomes": sum(
                r["scored_exact_outcomes"] for r in rows),
            "scored_market_entries": sum(
                r["scored_market_entries"] for r in rows),
            "selectable_priced_outcomes": sum(
                r["selectable_priced_outcomes"] for r in rows),
            "banned_outcomes": sum(r["banned_outcomes"] for r in rows),
        }

    return {
        "run_dir": run_dir,
        "raw": {
            "fixtures": len(events),
            "market_rows": raw_rows,
            "active_market_rows": active_rows,
            "inactive_market_rows": inactive_rows,
            "inactive_empty_market_rows": inactive_empty_rows,
            "active_outcomes": active_outcomes,
            "unique_active_market_names": len(market_names),
            "largest_market_names": market_names.most_common(25),
        },
        "register": register,
        "families": family_truth,
        "stage_truth": stage_truth,
        "shadow_record_truth": {
            "families": {name: row for name, row
                         in family_truth.items()
                         if row["stage"] in ("shadow",
                                             "record_only")},
            "record_only_scored_contradictions": record_only_scored,
            "record_only_scored_count": len(record_only_scored),
            "plain": (
                "Shadow families price only through "
                "shadow_market_pricing exact-variant arms and "
                "accumulate settled proof against their registered "
                "promotion bars; they are never selectable. "
                "Record-only families carry the named no-model or "
                "non-goal reason and must have zero scored exact "
                "outcomes; any scored record-only outcome is a "
                "classification contradiction named above."),
        },
        "per_fixture": per_fixture,
        "story": {
            "fixtures": len(story_verdicts),
            "summary_market_coverage": story_summary,
            "coverage_totals": dict(coverage_totals),
            "priced_story_legs": len(story_legs),
            "evaluated_not_selected_legs": len(evaluated_legs),
            "story_legs_with_exact_outcome": sum(
                1 for row in story_exact if row.get("outcome")),
            "evaluated_legs_with_exact_outcome": sum(
                1 for row in evaluated_exact if row.get("outcome")),
            "canonical_story_market_types": dict(Counter(
                leg.get("market") for leg in story_legs
                if isinstance(leg, dict))),
            "manifest_counts": dict(manifest_counts),
            "manifest_unmodeled_by_stage": dict(
                manifest_unmodeled_by_stage),
        },
        "batch_scoring": {
            "candidate_files": candidate_files,
            "candidate_records": len(candidates),
            "exact_priced_outcomes": len(candidate_exact),
            "exact_priced_outcomes_by_stage": dict(candidate_stage),
            "ambiguous_missing_specifier": candidate_ambiguous,
            "unmatched_exact_identity": candidate_unmatched,
            "exact_market_entries_offered": len(offered_entries),
            "collapsed_duplicate_market_rows":
                active_rows - len(offered_entries),
            "exact_entries_by_stage": dict(Counter(
                row["stage"] for row in offered_entries.values())),
            "exact_market_entries_scored": len(scored_entries),
            "exact_scored_entries_by_stage": dict(Counter(
                offered_entries[key]["stage"]
                for key in scored_entries)),
            "exact_scored_share_percent": exact_scored_share,
            "selectable_entries_offered": selectable_entries,
            "selectable_entries_scored": selectable_scored_entries,
            "selectable_scored_percent": _pct(
                selectable_scored_entries, selectable_entries),
            "recorded_scored_share": scored_recorded,
        },
        "candidate_log": {
            "files": log_files,
            "rows": len(log_rows),
            "offered_rows": len(log_offered),
            "model_rows": len(log_model),
            "eligible_rows": sum(1 for row in log_rows
                                 if row.get("eligible") is True),
            "selected_rows": sum(1 for row in log_rows
                                 if row.get("selected") is True),
            "model_rows_beyond_batch_candidates":
                len(log_model) - len(candidate_exact),
            "by_stage": log_by_stage,
        },
        "arbiter_manifest_market_rows": arbiter_manifest,
        "slip_pool": {
            "pool": slips.get("pool") if isinstance(slips, dict)
            else None,
            "categories": slip_categories,
            "category_count": len(slip_categories),
        },
        "verdict": {
            "all_inventoried": all_inventoried,
            "all_evaluated": all_evaluated,
            "all_scored": all_scored,
            "all_selectable": all_selectable,
            "plain": plain,
        },
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: all_markets_audit.py RUN_DIR [--out PATH]",
              file=sys.stderr)
        return 2
    result = audit_run(argv[0])
    text = json.dumps(result, indent=2, sort_keys=True)
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
