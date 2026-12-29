#!/usr/bin/env python3
"""Endpoint re-attach stage: late producer records reach the bucket.

Why this exists: the first attach runs inside acquire.py, before
several producer stages write their files. On the withheld
28 December 2026 board the attach coverage was written at
1:14am Nigerian time, the MSport comparison at 1:26am and the
consensus file at 1:42am, so every one of the thirteen restored
endpoint families read present 0 of 82 fixtures and consumed
false, with no alarm. Arrival after attach was the same as
never arriving.

This stage runs after the last producer and before slim,
preflight, batch split and analysis. It reloads events.json,
collects producer records from the run folder in the same
precedence acquire.py uses, calls the existing
attach_restored_context, then refreshes enrichment_v2.json:
the batch drivers and story selector read the restored context
and decision signal from that packet, not from events.json, so
re-attaching events alone would leave the reader marking a
stale packet. Identity, validation, simulated refusal and the decision signal keep one
implementation in restored_endpoint_families. Nothing here adds
a fixture, edits supplied Oracle code, opens a network route,
or books anything. A family still at zero after re-attach is
named in the stage result with its missing reasons, never
silent. The census gate decides whether a named zero may ship.
"""
import copy
import json
import os
import sys
from datetime import datetime, timezone

import restored_endpoint_families as _ref

# Discarded families stay discarded. A producer record carrying
# one of these names is refused by name and never counted in
# the thirteen restored families.
DISCARDED_FAMILIES = frozenset({
    "apify_flashscore_actor", "apify_flashscore",
    "openweather_dead_config", "openweather",
    "openclaw_gateway", "openclaw",
})


def _present_counts(events):
    """Present count per restored family on the events as they stand.

    Inputs: event dicts, with or without a restored context block.
    Output: mapping of family identifier to present count.
    """
    counts = {family_id: 0 for family_id in _ref.REGISTRY}
    for event in events:
        if not isinstance(event, dict):
            continue
        block = event.get("restored_endpoint_context") or {}
        if not isinstance(block, dict):
            continue
        for family_id in counts:
            row = block.get(family_id) or {}
            if isinstance(row, dict) and row.get("status") == "present":
                counts[family_id] += 1
    return counts


def _merge_records(target, rows_by_family, refused):
    """Merge producer rows into target, first writer wins per family.

    A family already carrying rows is never overwritten, which
    keeps the records file ahead of later producers exactly as
    acquire.py orders them. An empty row list never blocks a
    later producer from filling the family. Discarded family
    names are collected in refused and dropped.
    """
    for family_id, rows in (rows_by_family or {}).items():
        if family_id in DISCARDED_FAMILIES:
            refused.add(family_id)
            continue
        if family_id not in _ref.REGISTRY:
            refused.add(family_id)
            continue
        if rows and not target.get(family_id):
            target[family_id] = rows
    return target


def collect_records(work_dir, events, retrieved_at, run_date=None):
    """Collect producer records from a run folder, acquire order.

    Precedence: restored_endpoint_records.json, then copied
    Oracle outputs, then decision_sources run files, then rss
    news conversion. A producer that fails is named in faults
    and the remaining producers still run, so one broken route
    cannot silently zero every family.

    Returns (records_by_family, faults, refused_family_names).
    """
    records = {}
    faults = []
    refused = set()
    records_path = os.path.join(
        work_dir, "restored_endpoint_records.json")
    if os.path.exists(records_path):
        try:
            with open(records_path, encoding="utf-8") as handle:
                _merge_records(records, json.load(handle), refused)
        except Exception as error:  # named, never hidden
            faults.append("restored_endpoint_records.json: %s" % error)
    producers = []
    try:
        import oracle_copy_joining
        producers.append((
            "oracle_copy_joining",
            lambda: oracle_copy_joining.records_from_copied_outputs(
                work_dir, events, retrieved_at)))
    except Exception as error:
        faults.append("oracle_copy_joining import: %s" % error)
    try:
        import decision_sources
        producers.append((
            "decision_sources",
            lambda: decision_sources.records_from_run_files(
                work_dir, events, retrieved_at)))
    except Exception as error:
        faults.append("decision_sources import: %s" % error)
    producers.append((
        "rss_news",
        lambda: _ref.records_from_rss_news(
            work_dir, events, retrieved_at, run_date=run_date)))
    for name, produce in producers:
        try:
            _merge_records(records, produce(), refused)
        except Exception as error:  # named, never hidden
            faults.append("%s: %s" % (name, error))
    return records, faults, sorted(refused)


def reattach(events, records_by_family, retrieved_at=None):
    """Re-attach restored context after late producers have run.

    Inputs: the event list from events.json and producer records
    by family. Events are mutated in place by the existing
    attach function. Output: the attach summary plus a reattach
    stamp with present counts before and after per family, the
    families still at zero named with missing reasons, and any
    discarded or unknown family names refused.
    """
    retrieved_at = retrieved_at or datetime.now(
        timezone.utc).isoformat()
    before = _present_counts(events)
    records = {}
    refused = set()
    _merge_records(records, records_by_family, refused)
    summary = _ref.attach_restored_context(
        events, records, retrieved_at=retrieved_at)
    after = _present_counts(events)
    zero_named = {}
    for family_id in _ref.REGISTRY:
        if after[family_id] == 0:
            zero_named[family_id] = summary["coverage"][family_id][
                "missing_reasons"]
    summary["reattach"] = {
        "stage": "endpoint_reattach",
        "retrieved_at": retrieved_at,
        "present_before": before,
        "present_after": after,
        "zero_families_named": zero_named,
        "refused_family_names": sorted(refused),
    }
    return summary


def sync_enrichment_packet(events, enrichment):
    """Copy restored reader fields from events into the packet.

    Inputs: re-attached event dicts and the enrichment_v2.json
    mapping keyed by eventId. Each packet entry keeps every
    other field and gains the event restored_endpoint_context
    and restored_decision_signal, with the same missing and
    zero defaults enrich_v2.py writes when an event carries
    neither. Output: a stamp naming how many fixtures synced.
    Failure: ValueError naming the defect when the packet is
    not a mapping, an event identity is missing or duplicated,
    a packet entry is missing, extra or not a mapping. The
    reader must never mark consumption from a packet that does
    not cover exactly the events being analysed, so a partial
    sync is refused whole rather than written.
    """
    if not isinstance(events, list):
        raise ValueError(
            "enrichment refresh refused: events.json is not a list")
    if not isinstance(enrichment, dict):
        raise ValueError(
            "enrichment refresh refused: enrichment_v2.json is "
            "not a mapping keyed by eventId")
    event_ids = []
    for event in events:
        event_id = event.get("eventId") if isinstance(
            event, dict) else None
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError(
                "enrichment refresh refused: event without an "
                "eventId cannot sync to the reader packet")
        event_ids.append(event_id)
    duplicates = sorted({event_id for event_id in event_ids
                         if event_ids.count(event_id) > 1})
    if duplicates:
        raise ValueError(
            "enrichment refresh refused: duplicate eventId "
            "values %s" % ", ".join(duplicates))
    missing = sorted(set(event_ids) - set(enrichment))
    extra = sorted(set(enrichment) - set(event_ids))
    if missing or extra:
        raise ValueError(
            "enrichment refresh refused: enrichment_v2.json "
            "does not cover exactly events.json (missing %s; "
            "extra %s)" % (", ".join(missing) or "none",
                           ", ".join(extra) or "none"))
    for event in events:
        entry = enrichment[event["eventId"]]
        if not isinstance(entry, dict):
            raise ValueError(
                "enrichment refresh refused: enrichment entry "
                "for %s is not a mapping" % event["eventId"])
        entry["restored_endpoint_context"] = copy.deepcopy(
            event.get("restored_endpoint_context") or {
                "status": "missing",
                "reason": ("acquisition restored endpoint stage "
                           "did not run")})
        entry["restored_decision_signal"] = copy.deepcopy(
            event.get("restored_decision_signal") or {
                "score": 0.0, "contributions": [],
                "affects_selections": False})
    return {"path": "enrichment_v2.json",
            "fixtures_synced": len(event_ids),
            "fields": ["restored_endpoint_context",
                       "restored_decision_signal"]}


def _atomic_write(path, payload):
    """Write JSON through a temp file in the same folder.

    The temp file is flushed and synced before the rename, so
    a crash cannot leave a renamed but empty packet behind.
    """
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp_path, path)


def run_stage(work_dir, run_date=None, retrieved_at=None):
    """Run the stage over one run folder and write results back.

    Reads events.json and enrichment_v2.json, collects producer
    records, re-attaches, refreshes the reader packet from the
    re-attached events, then writes enrichment_v2.json,
    events.json and restored_endpoint_coverage.json back, each
    through an atomic rename, coverage last so its stamp only
    stands once both reader inputs are written. Returns the
    summary. A missing events.json or enrichment_v2.json is a
    hard error, because re-attaching nothing, or leaving the
    reader on a stale packet, would read as a quiet zero. A
    failure between renames exits nonzero and the stage is
    idempotent, so the rerun reconciles both files before any
    driver may start.
    """
    retrieved_at = retrieved_at or datetime.now(
        timezone.utc).isoformat()
    events_path = os.path.join(work_dir, "events.json")
    with open(events_path, encoding="utf-8") as handle:
        events = json.load(handle)
    enrichment_path = os.path.join(work_dir, "enrichment_v2.json")
    with open(enrichment_path, encoding="utf-8") as handle:
        enrichment = json.load(handle)
    records, faults, refused = collect_records(
        work_dir, events, retrieved_at, run_date=run_date)
    summary = reattach(events, records, retrieved_at=retrieved_at)
    summary["reattach"]["producer_faults"] = faults
    summary["reattach"]["refused_family_names"] = sorted(
        set(summary["reattach"]["refused_family_names"]) | set(refused))
    summary["reattach"]["enrichment_refresh"] = \
        sync_enrichment_packet(events, enrichment)
    _atomic_write(enrichment_path, enrichment)
    _atomic_write(events_path, events)
    _atomic_write(os.path.join(
        work_dir, "restored_endpoint_coverage.json"), summary)
    return summary


def main(argv=None):
    """Stage entry point: endpoint_reattach.py RUN_FOLDER [RUN_DATE].

    Prints the reattach stamp as JSON. Exit 0 when the stage ran,
    even with named zero families, because the census gate owns
    the ship decision. Exit 2 on a usage or input error.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: endpoint_reattach.py RUN_FOLDER [RUN_DATE]",
              file=sys.stderr)
        return 2
    try:
        summary = run_stage(
            argv[0], run_date=argv[1] if len(argv) > 1 else None)
    except Exception as error:
        print("endpoint_reattach failed: %s" % error, file=sys.stderr)
        return 2
    print(json.dumps(summary["reattach"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
