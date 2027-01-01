"""Deterministic producer of the AI Mode cloud query pack file.

Purpose: lane 4642 round 3 found no code writes
aimode_cloud_query_pack.json, the pack file both cron owner steps
name as caller input, so acquisition depended on an agent
remembering to build it by hand. This module is that producer. The
cron owner step runs it after acquisition and enrichment and
before the owner caller, for every fixture acquired today and
every missing field the pack carries, expected goals first in the
pack tiers, never expected goals alone.

Inputs: run folder, board date, generation, and the events packet
in the run folder (events.json unless named). Outputs: the pack
file in the run folder, stamped with producer provenance: board
date, generation, events file name and digest, fixture count,
per tier query counts, total queries, owner task count, and
proven_empty, true only when fixtures were seen and no query
remains. A zero fixture universe refuses by name and writes
nothing, so an empty pack can never again mean a builder that
silently produced nothing. The pack itself comes from
build_cloud_query_pack unchanged; this module is plumbing around
supplied code, never a rewrite of it. No agent product or model
name is baked in.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile

from aimode_owner_pipeline import tasks_from_tiers

PACK_NAME = "aimode_cloud_query_pack.json"
EVENTS_NAME = "events.json"


def _write_json_atomic(path, payload):
    """Write JSON through an exclusive temp inode plus replace.

    A planted hardlink or symlink at the target is never written
    through, and a failure keeps the old pack intact.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".aimode-pack-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
        if os.path.exists(path) and not os.path.islink(path):
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load_events(events_path):
    """Events list and file digest from the run folder packet.

    Accepts a bare list or a dict holding an events or fixtures
    list. Missing, malformed, or zero fixture packets raise by
    name, because a pack built on no universe proves nothing.
    """
    if not os.path.exists(events_path):
        raise ValueError(
            "events packet missing: %r" % (events_path,))
    with open(events_path, "rb") as handle:
        raw = handle.read()
    try:
        packet = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(
            "events packet malformed: %r (%s)"
            % (events_path, error)) from error
    if isinstance(packet, dict):
        events = packet.get("events")
        if events is None:
            events = packet.get("fixtures")
    else:
        events = packet
    if not isinstance(events, list):
        raise ValueError(
            "events packet holds no events list: %r"
            % (events_path,))
    # Lane 4742: unique event ids, never rows, matching the
    # caller proven empty recount. A duplicate packet is honest
    # and still passes; five copies of one fixture count once.
    fixture_ids = {str(event.get("eventId")
                       or event.get("event_id"))
                   for event in events
                   if isinstance(event, dict)
                   and (event.get("eventId")
                        or event.get("event_id"))}
    if not fixture_ids:
        raise ValueError(
            "events packet holds zero fixtures: %r, refusing to "
            "write a pack on an empty universe" % (events_path,))
    return events, hashlib.sha256(raw).hexdigest(), \
        sorted(fixture_ids)


def _default_builder_inner(events, board_date, run_dir):
    """Real pack from the supplied builder, imported lazily.

    Lazy so importing this producer never drags the full backfill
    module into a gate or test that only checks provenance.
    """
    import google_ai_mode
    import oracle_full_plumbing
    import oracle_xg_plumbing
    oracle_full_plumbing.install_import_roots()

    # Oracle funnel first: structured table covers teams, bundle
    # xG only residual. Plumbing only, Oracle tools verbatim.
    oracle_xg_plumbing.write_teams_file(events, run_dir)
    # Football-data first in Oracle order: fetch stale catch-up, features join.
    if os.environ.get("ORACLE_FOOTBALL_DATA") != "0":
        fd_results, fd_payload = oracle_xg_plumbing.run_football_data(events, run_dir, board_date)
        fd_counts = oracle_xg_plumbing.apply_football_data(events, fd_payload)
        _write_json_atomic(os.path.join(run_dir, "football_data_chain.json"),
                           {"results": fd_results, "counts": fd_counts,
                            "matched": fd_payload.get("matched") if isinstance(fd_payload, dict) else None,
                            "covered": fd_payload.get("covered") if isinstance(fd_payload, dict) else None,
                            "refused_covered": fd_payload.get("refused_covered") if isinstance(fd_payload, dict) else None,
                            "reconciliation": fd_counts.get("reconciliation"),
                            "refusals": fd_payload.get("refusals") if isinstance(fd_payload, dict) else None})
    chain_results = None
    chain_status = None
    _table_path = os.path.join(run_dir, ".tmp", "xg", "team_xg_table.json")
    _table_mtime_before = (os.path.getmtime(_table_path)
                           if os.path.exists(_table_path) else None)
    if os.environ.get("ORACLE_XG_CHAIN") != "0":
        chain_results = oracle_xg_plumbing.run_oracle_chain(
            run_dir, board_date=board_date)
        chain_status = oracle_xg_plumbing.chain_status(chain_results)
        _write_json_atomic(os.path.join(run_dir, "oracle_xg_chain.json"),
                           chain_results)
        _write_json_atomic(
            os.path.join(run_dir, "oracle_xg_chain_status.json"),
            chain_status)
    # Exit 1 is never success in status, but a table whose final
    # build succeeded is loaded even when an optional tier failed;
    # the failed tier stays named in chain status and in the pack.
    _table_mtime_after = (os.path.getmtime(_table_path)
                          if os.path.exists(_table_path) else None)
    _builds = [r for r in (chain_results or [])
               if isinstance(r, dict) and r.get("cmd") == "build_xg_table.py"]
    _build_ok = bool(_builds) and _builds[-1].get("returncode") == 0
    _table_fresh = (chain_results is not None
                    and _table_mtime_after is not None and _build_ok)
    table = (oracle_xg_plumbing.load_table(run_dir)
             if _table_fresh else {})
    counts = oracle_xg_plumbing.apply_table(events, table) if table else {}
    # Wire hfpts inputs: xG pair plus football-data block, src kept.
    wired, hfpts_census = oracle_full_plumbing.wire_hfpts_inputs(events)
    events[:] = wired
    _write_json_atomic(os.path.join(run_dir, "hfpts_inputs.json"),
                       {"census": hfpts_census, "xg_counts": counts})
    if table or any(isinstance(e, dict) and e.get("oracle_football_data")
                    for e in events):
        _write_json_atomic(
            os.path.join(run_dir, "events_oracle_xg_applied.json"),
            events)
    valid = {k: v for k, v in table.items() if isinstance(v, dict)
             and isinstance(v.get("xgf"), (int, float)) and not isinstance(v.get("xgf"), bool)
             and isinstance(v.get("xga"), (int, float)) and not isinstance(v.get("xga"), bool)
             and 0.05 <= v["xgf"] <= 3.75 and 0.05 <= v["xga"] <= 3.75}
    for e in events:
        for side in ("home", "away"):
            x = (e.get("xg") or {}).get(side) or {}
            if x.get("src") == "football-data" and e.get(side):
                valid.setdefault(e[side], {"xgf": x["xgf"], "xga": x["xga"], "src": "football-data"})
    pack = google_ai_mode.build_cloud_query_pack(
        events, board_date, run_dir, structured_xg=valid or None)
    # One AI Mode owner at a time. Oracle fallback queries first;
    # residual teams it did not cover, or every residual when it
    # failed or matched zero, fall to the pack gapfill owner under
    # the real 60 query cap. No residual is left with no owner.
    if isinstance(pack, dict):
        fallback = [r for r in (chain_results or [])
                    if isinstance(r, dict)
                    and r.get("cmd") == "fetch_xg_fallback.py"]
        fallback_ok = bool(fallback and fallback[-1].get("ok")
                           and (not fallback[-1].get("residual_teams")
                                or fallback[-1].get("fallback_matched")))
        oracle_ran = chain_results is not None
        covered_keys = set()
        for team in valid:
            covered_keys.add(oracle_xg_plumbing._key(team))
            norm_key = oracle_xg_plumbing._key(
                oracle_xg_plumbing._norm(team) or "")
            if norm_key:
                covered_keys.add(norm_key)
        pack["oracle_xg_chain_status"] = chain_status
        for tier in pack.get("tiers") or []:
            if not (isinstance(tier, dict)
                    and tier.get("tier") == "xg_all_fixtures"):
                continue
            entries = list(tier.get("entries") or [])
            if oracle_ran and oracle_xg_plumbing.oracle_chain_owns_xg_ai_mode():
                entries = [
                    entry for entry in entries
                    if not (isinstance(entry, dict) and entry.get("team")
                            and (oracle_xg_plumbing._key(entry["team"])
                                 in covered_keys
                                 or oracle_xg_plumbing._key(
                                     oracle_xg_plumbing._norm(
                                         entry["team"]) or "")
                                 in covered_keys))]
            if (oracle_ran and fallback_ok
                    and oracle_xg_plumbing.oracle_chain_owns_xg_ai_mode()
                    and not entries):
                tier["delegated_entries"] = len(tier.get("entries") or [])
                tier["entries"] = []
                tier["queries"] = 0
                tier["teams"] = 0; tier["gap"] = 0; tier["residual"] = 0
                tier["delegated_to"] = oracle_xg_plumbing.ORACLE_AI_MODE_OWNER
                tier["note"] = ("xG AI Mode queries owned by the "
                                "Oracle fallback chain (single owner); "
                                "no duplicate pack queries")
                pack["xg_ai_mode_owner"] = (
                    oracle_xg_plumbing.ORACLE_AI_MODE_OWNER)
            else:
                kept, deferred = oracle_xg_plumbing.enforce_gapfill_cap(
                    entries)
                tier["entries"] = kept
                tier["queries"] = len(kept)
                tier["gapfill_cap"] = oracle_xg_plumbing._env_cap(
                    oracle_xg_plumbing.GAPFILL_CAP_ENV,
                    oracle_xg_plumbing.GAPFILL_CAP)
                tier["gapfill_deferred"] = deferred
                tier["gap"] = len(kept) + deferred
                tier["residual"] = len(kept) + deferred
                tier["deferred"] = deferred
                tier["delegated_to"] = oracle_xg_plumbing.ODDXG_AI_MODE_OWNER
                tier["note"] = (
                    "residual xG gapfill owned by the pack owner "
                    "under the 60 query cap; Oracle fallback "
                    + ("covered the rest" if fallback_ok
                       else "failed, matched zero, or did not run"))
                pack["xg_ai_mode_owner"] = (
                    oracle_xg_plumbing.ODDXG_AI_MODE_OWNER)
    return pack



def _default_builder(events, board_date, run_dir):
    """Default builder with import roots scoped to the call.

    Main installs the anti-shadow import roots (oracle_imported
    first, then oracle_xg and oracle_full) so hfpts wiring resolves
    the authoritative copies. PR 1220 private staging requires the
    writable oracle_xg tree never stay on sys.path afterwards, so
    the caller's sys.path is restored exactly on return or error.
    """
    before_path = list(sys.path)
    try:
        return _default_builder_inner(events, board_date, run_dir)
    finally:
        sys.path[:] = before_path


def produce_pack(run_dir, board_date, generation, events_path=None,
                 out_path=None, pack_builder=None):
    """Build, validate, stamp and write the pack file.

    Returns the provenance record plus exit_code 0. Every refusal
    raises ValueError naming the fault and writes nothing, so the
    cron step stops by name instead of analysing on a missing or
    unproven pack.
    """
    if not board_date or not generation:
        raise ValueError("board date and generation are required")
    events_path = events_path or os.path.join(run_dir, EVENTS_NAME)
    out_path = out_path or os.path.join(run_dir, PACK_NAME)
    events, digest, fixture_ids = _load_events(events_path)
    fixture_count = len(fixture_ids)
    builder = pack_builder or _default_builder
    pack = builder(events, board_date, run_dir)
    if not isinstance(pack, dict):
        raise ValueError(
            "cloud query pack must be a dict, got %r"
            % (type(pack).__name__,))
    # Validate through the owner task reader before writing, so a
    # malformed pack raises here and never reaches the caller.
    tasks = tasks_from_tiers(pack)
    tier_counts = {}
    for tier in pack["tiers"]:
        name = str(tier.get("tier") or "unknown")
        tier_counts[name] = tier_counts.get(name, 0) + len(
            tier.get("entries") or [])
    total = sum(tier_counts.values())
    stamp = {
        "board_date": board_date,
        "generation": generation,
        "events_file": os.path.basename(events_path),
        "events_sha256": digest,
        "fixture_count": fixture_count,
        "fixture_ids": fixture_ids,
        "tier_queries": tier_counts,
        "total_queries": total,
        "task_count": len(tasks),
        # Empty is proven only against a seen universe: fixtures
        # above zero and no remaining query. Anything else empty
        # already refused above.
        "proven_empty": fixture_count > 0 and total == 0,
    }
    pack = dict(pack, producer=stamp)
    _write_json_atomic(out_path, pack)
    return dict(stamp, exit_code=0, pack_path=out_path)


def main(argv=None):
    """Command line entry the cron owner step invokes first."""
    parser = argparse.ArgumentParser(
        description="Produce the AI Mode cloud query pack file.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--events")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        result = produce_pack(
            args.run_dir, args.date, args.generation,
            events_path=args.events, out_path=args.out)
    except ValueError as error:
        print("pack producer refused: %s" % (error,))
        return 2
    print(
        "pack produced: fixtures=%d total_queries=%d tasks=%d "
        "proven_empty=%s tiers=%s" % (
            result["fixture_count"], result["total_queries"],
            result["task_count"], result["proven_empty"],
            " ".join("%s=%d" % (name, result["tier_queries"][name])
                     for name in sorted(result["tier_queries"]))))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
