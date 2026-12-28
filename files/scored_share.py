"""Scored-share census for the daily board (D-20, 10 Dec 2026).

Decision D-20 (ORACLE vs GOAT AI decisions report, ORACLE-AUDIT.md
section 6 item 14 / A6 item 13): publish the share of markets actually
scored in the board header, with a 95% floor, and list any "logged only"
residue. The audit found only 29.9% of markets scored on ORACLE's
8 and 9 Dec boards (8 Dec: 5,471 scored of 18,287; 9 Dec: 4,925 of
16,453, as printed in ORACLE's Top39 census) — most ingested data was
never used. The GOAT AI equivalent, computed from GOAT AI run files
with the definitions below, was 10.3% on 9 Dec 2026 (3,206 of 31,089
entries) and 3.3% on 8 Dec — the 8 Dec figure is a lower bound, because
only batch 6 persisted its scored-candidate list that day.

Definitions (plain words: a "market" here is one market at one line,
for example Over/Under at 2.5 goals — not one side of the bet):

- Offered: every distinct active market entry SportyBet offered for
  a fixture the board analysed. One entry is one row in the acquired
  payload markets list, identified by fixture, effective market name,
  canonical specifier and outcome names. Effective name uses desc
  only when name is blank, because consecutive-goals markets carry
  their exact name there. Exact duplicate rows count once; different
  specifiers or blank-name desc identities never collapse.
- Scored: an offered entry counts as scored when the engine priced at
  least one exact outcome in that entry. Matching is by fixture,
  market name, canonical specifier and outcome. A candidate with no
  specifier joins only when exactly one offered row matches.
- Logged only: an offered entry with no priced outcome. Itemised by
  market name in the census, so the biggest gaps are visible.
- Fixtures: only fixtures with a verdict in verdicts.json count. A
  verdict fixture missing from events.json is listed under
  fixtures_without_payload and contributes nothing to the denominator
  (its offered markets are unknown, not zero).

The floor is a published target with a visible flag, not a gate: the
board still ships when the share is below 95% — the shortfall is
printed in the header instead of hidden. That is deliberate: at the
time this landed the share was ~10%, so a blocking gate would have
withheld every board. The checklist item (an-scored-share, non-blocking)
records the same figure.

Failure handling (same rule as the ORACLE coverage line): a census
that cannot be computed is reported as unavailable with the reason,
never as a flattering zero. No candidate files at all means
unavailable, because lines may have been scored but not persisted.

Stdlib only.
"""

import glob
import json
import os
import gzip
import stat
import tempfile
from datetime import datetime, timezone

from market_manifest import canonical_specifier
from market_register import classify_market, effective_market_name

# D-20: the floor. A board below it says so plainly in its header.
SCORED_SHARE_FLOOR = 0.95

# Batches 1-6 each persist a scored-candidate list.
CANDIDATE_GLOB = os.path.join("analysis_results", "batch_*_candidates.json*")


def _load_json_or_gz(path):
    """Load a .json or .json.gz file. Raises OSError / ValueError."""
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _find(path_no_ext):
    """Return the existing path for a run file, plain or gzipped, or None."""
    if os.path.exists(path_no_ext):
        return path_no_ext
    if os.path.exists(path_no_ext + ".gz"):
        return path_no_ext + ".gz"
    return None


def _verdicts_list(verdicts_data):
    """Normalise the verdicts file shape to a list of verdict dicts."""
    if isinstance(verdicts_data, list):
        return verdicts_data
    if isinstance(verdicts_data, dict):
        vs = verdicts_data.get("verdicts")
        if isinstance(vs, list):
            return vs
    return []


def _offered_entries(events, verdict_ids):
    """Distinct offered market entries for the analysed fixtures.

    Returns (entries, fixtures_with_payload, fixtures_without_payload)
    where entries is keyed by eventId, effective market name,
    canonical specifier and sorted outcome names. Values carry name,
    specifier, family and register stage.
    """
    by_id = {}
    for e in events or []:
        if isinstance(e, dict) and e.get("eventId"):
            by_id[e["eventId"]] = e
    entries = {}
    with_payload = []
    without_payload = []
    for eid in sorted(verdict_ids):
        ev = by_id.get(eid)
        if ev is None:
            without_payload.append(eid)
            continue
        with_payload.append(eid)
        markets = (ev.get("odds") or {}).get("markets") or []
        for m in markets:
            if not isinstance(m, dict) \
                    or m.get("status") not in (0, None):
                continue
            outcomes = m.get("outcomes") or {}
            if isinstance(outcomes, list):
                outcomes = {str(row.get("desc") or row.get("name")
                                or ""): row.get("odds")
                            for row in outcomes
                            if isinstance(row, dict)}
            if not isinstance(outcomes, dict) or not outcomes:
                continue
            name = effective_market_name(m)
            specifier = canonical_specifier(m.get("specifier"))
            cls = classify_market(name, m.get("desc") or "")
            key = (eid, name, specifier, tuple(sorted(outcomes)))
            entries[key] = {"market": name, "specifier": specifier,
                            "family": cls["family"],
                            "stage": cls["stage"]}
    return entries, with_payload, without_payload


def _scored_lines(run_dir):
    """Distinct priced eventId, market, specifier, outcome lines.

    Read from the persisted scored-candidate lists
    (analysis_results/batch_N_candidates.json). Returns
    (lines, candidate_files) where lines is a set. Raises
    FileNotFoundError when no candidate file exists at all.
    """
    paths = sorted(glob.glob(os.path.join(run_dir, CANDIDATE_GLOB)))
    if not paths:
        raise FileNotFoundError(
            "no batch candidate files in analysis_results "
            "(candidates were not persisted for this run)")
    lines = set()
    for path in paths:
        data = _load_json_or_gz(path)
        if isinstance(data, dict):
            items = data.items()
        elif isinstance(data, list):
            items = [(rec.get("eventId"), rec) for rec in data
                     if isinstance(rec, dict)]
        else:
            continue
        for eid, rec in items:
            if not isinstance(rec, dict):
                continue
            cands = rec.get("cands") or rec.get("candidates") or []
            if not cands and rec.get("market") and rec.get("outcome"):
                cands = [rec]
            for cand in cands:
                if not isinstance(cand, dict):
                    continue
                if isinstance(cand.get("ref"), dict):
                    merged = dict(cand["ref"])
                    merged.update({key: value for key, value in
                                   cand.items() if key != "ref"
                                   and value is not None})
                    cand = merged
                cand_eid = cand.get("eid") or cand.get("event_id") \
                    or cand.get("eventId") or eid
                market = cand.get("market_name") or cand.get("market")
                outcome = cand.get("outcome")
                if cand_eid and market and outcome:
                    lines.add((cand_eid, market,
                               canonical_specifier(
                                   cand.get("specifier")),
                               outcome))
    return lines, len(paths)


def compute_scored_share(run_dir, events=None, verdicts=None,
                         verdicts_name="verdicts.json",
                         events_name="events.json", scored_lines=None):
    """Compute the scored-share census for one run folder.

    ``events`` / ``verdicts`` may be passed pre-loaded (build_report.py
    already holds them) to avoid re-reading the large payload files;
    otherwise they are loaded from the run folder. Returns a
    JSON-serialisable dict. On any missing input the census reports
    ``unavailable`` with the reason and ``scored_share`` None — never
    a zero.
    """
    run_dir = os.path.abspath(run_dir)
    census = {
        "decision": "D-20",
        "floor": SCORED_SHARE_FLOOR,
        "generated_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "run_dir": run_dir,
        "unavailable": None,
        "fixtures_analysed": 0,
        "fixtures_with_payload": 0,
        "fixtures_without_payload": [],
        "candidate_files": 0,
        "markets_offered": 0,
        "markets_scored": 0,
        "markets_logged_only": 0,
        "scored_share": None,
        "below_floor": None,
        "scored_outcome_lines": 0,
        "total_outcome_lines": 0,
        "ambiguous_scored_lines": 0,
        "unmatched_scored_lines": 0,
        # Same counts under the candidate-line names the data
        # coverage census reads (24 Dec 2026 integration union).
        "ambiguous_candidate_lines": 0,
        "unmatched_candidate_lines": 0,
        "by_stage": {},
        "residue": [],
    }
    try:
        if verdicts is None:
            vpath = _find(os.path.join(run_dir, verdicts_name))
            if vpath is None:
                raise FileNotFoundError("%s missing" % verdicts_name)
            verdicts = _load_json_or_gz(vpath)
        vs = _verdicts_list(verdicts)
        if not vs:
            raise ValueError("verdicts file holds no verdicts")
        census["fixtures_analysed"] = len(vs)
        verdict_ids = {v.get("eventId") for v in vs if v.get("eventId")}
        if events is None:
            epath = _find(os.path.join(run_dir, events_name))
            if epath is None:
                raise FileNotFoundError("%s missing" % events_name)
            events = _load_json_or_gz(epath)
        entries, with_payload, without_payload = _offered_entries(
            events, verdict_ids)
        census["fixtures_with_payload"] = len(with_payload)
        census["fixtures_without_payload"] = without_payload
        if scored_lines is not None:
            # Caller-priced lines (early pass: candidates mapped to
            # market/outcome by early_artifacts). Same census math.
            scored, n_files = set(scored_lines), 1
        else:
            scored, n_files = _scored_lines(run_dir)
        census["candidate_files"] = n_files
        total_outcomes = sum(len(key[3]) for key in entries)
        census["total_outcome_lines"] = total_outcomes
        offered_lines = {(eid, name, specifier, outcome)
                         for (eid, name, specifier, outcomes)
                         in entries for outcome in outcomes}
        loose_lines = {}
        for line in offered_lines:
            loose_lines.setdefault((line[0], line[1], line[3]),
                                   []).append(line)
        exact_scored = set()
        ambiguous = 0
        unmatched = 0
        for line in scored:
            if len(line) == 4:
                exact = (line[0], line[1],
                         canonical_specifier(line[2]), line[3])
                if exact in offered_lines:
                    exact_scored.add(exact)
                elif not str(line[2] or "").strip():
                    loose = loose_lines.get(
                        (line[0], line[1], line[3]), [])
                    if len(loose) == 1:
                        exact_scored.add(loose[0])
                    elif len(loose) > 1:
                        ambiguous += 1
                    else:
                        unmatched += 1
                else:
                    unmatched += 1
            elif len(line) == 3:
                loose = loose_lines.get(tuple(line), [])
                if len(loose) == 1:
                    exact_scored.add(loose[0])
                elif len(loose) > 1:
                    ambiguous += 1
                else:
                    unmatched += 1
            else:
                unmatched += 1
        census["ambiguous_scored_lines"] = ambiguous
        census["unmatched_scored_lines"] = unmatched
        census["ambiguous_candidate_lines"] = ambiguous
        census["unmatched_candidate_lines"] = unmatched
        census["scored_outcome_lines"] = len(exact_scored)
        scored_entries = 0
        logged_only_by_name = {}
        offered_by_name = {}
        by_stage = {stage: {"offered": 0, "scored": 0,
                            "logged_only": 0}
                    for stage in ("selectable", "shadow",
                                  "record_only")}
        for (eid, name, specifier, outcomes), meta in entries.items():
            offered_by_name[name] = offered_by_name.get(name, 0) + 1
            stage = meta.get("stage") or "record_only"
            by_stage.setdefault(stage, {"offered": 0, "scored": 0,
                                        "logged_only": 0})
            by_stage[stage]["offered"] += 1
            if any((eid, name, specifier, outcome) in exact_scored
                   for outcome in outcomes):
                scored_entries += 1
                by_stage[stage]["scored"] += 1
            else:
                logged_only_by_name[name] = \
                    logged_only_by_name.get(name, 0) + 1
                by_stage[stage]["logged_only"] += 1
        for row in by_stage.values():
            row["scored_share"] = (row["scored"] / row["offered"]
                                   if row["offered"] else None)
        census["by_stage"] = by_stage
        census["markets_offered"] = len(entries)
        census["markets_scored"] = scored_entries
        census["markets_logged_only"] = len(entries) - scored_entries
        if entries:
            census["scored_share"] = scored_entries / len(entries)
            census["below_floor"] = \
                census["scored_share"] < SCORED_SHARE_FLOOR
        residue = []
        for name in sorted(logged_only_by_name,
                           key=lambda n: (-logged_only_by_name[n], n)):
            classification = classify_market(name)
            residue.append({
                "market": name,
                "offered": offered_by_name.get(name, 0),
                "logged_only": logged_only_by_name[name],
                "family": classification.get("family"),
                "stage": classification.get("stage"),
                "reason": classification.get("reason"),
            })
        census["residue"] = residue
    except (OSError, ValueError, FileNotFoundError) as exc:
        census["unavailable"] = "%s: %s" % (type(exc).__name__, exc)
    return census


def write_scored_share(run_dir, census=None):
    """Compute (unless given) and atomically write scored_share.json.

    The write goes through an exclusive temp inode in the run folder,
    moved onto the target with os.replace, so a name planted at the
    old fixed temp path is never written through. Inputs: run folder
    and an optional precomputed census. Output: the census written.
    Failure: any write or replace error propagates, the old target is
    kept, and only this call's own temp file is removed.
    """
    if census is None:
        census = compute_scored_share(run_dir)
    folder = os.path.abspath(run_dir)
    path = os.path.join(folder, "scored_share.json")
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".scored-share-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(census, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    return census


def _pct(share):
    return "%.1f%%" % (100.0 * share) if share is not None else "n/a"


def header_stat_html(census):
    """One statgrid cell for the board header."""
    if census.get("unavailable") is not None:
        return ('<div class="stat"><b>n/a</b>Markets checked '
                '(count unavailable)</div>')
    return ('<div class="stat"><b>%s</b>Markets checked '
            '(target 95%%)</div>' % _pct(census.get("scored_share")))


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def header_note_html(census):
    """Header paragraph: the share, the floor flag, and the residue.

    Below the floor the shortfall is printed in plain words; the full
    residue table sits in a details block so the header stays short.
    """
    if census.get("unavailable") is not None:
        return ('<p class="note"><b>Markets checked: count unavailable.</b> '
                '%s — the share is not printed rather than guessed.</p>'
                % _esc(census["unavailable"]))
    share = census.get("scored_share")
    flag = ('<b>Below the 95% target.</b>' if census.get("below_floor")
            else '<b>At or above the 95% target.</b>')
    top = census.get("residue", [])[:8]
    top_txt = "; ".join("%s %d" % (r["market"] or "(unnamed)",
                                   r["logged_only"]) for r in top)
    rows = "".join(
        "<tr><td>%s</td><td>%d</td><td>%d</td></tr>"
        % (_esc(r["market"] or "(unnamed)"), r["offered"],
           r["logged_only"])
        for r in census.get("residue", []))
    table = ""
    if rows:
        table = ('<details><summary>Markets not checked, by market '
                 '(%d markets, %d lines)</summary>'
                 '<table><tr><th>Market</th><th>Offered</th>'
                 '<th>Not checked</th></tr>%s</table></details>'
                 % (len(census.get("residue", [])),
                    census.get("markets_logged_only", 0), rows))
    return ('<p class="note"><b>Markets checked: %d of %d (%s).</b> %s '
            'Not checked: %d markets. Biggest gaps: %s.</p>%s'
            % (census.get("markets_scored", 0),
               census.get("markets_offered", 0), _pct(share), flag,
               census.get("markets_logged_only", 0),
               _esc(top_txt) if top_txt else "none", table))
