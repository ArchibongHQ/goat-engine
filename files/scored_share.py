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

- Offered: every distinct market entry SportyBet offered for a fixture
  the board analysed. One entry is one row in the acquired payload's
  markets list, identified by (fixture, market name, outcome names).
  Entries listed twice with the same name and outcomes count once.
- Scored: an offered entry counts as scored when the engine priced at
  least one of its outcomes — that is, at least one persisted scored
  candidate (analysis_results/batch_N_candidates.json) names that
  fixture, that market and one of its outcomes. Matching is by market
  name + outcome, which is exact: on 9 Dec all 6,456 persisted
  candidates matched an offered line, zero unmatched.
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
from collections import defaultdict
from datetime import datetime, timezone

try:
    from market_register import classify_market
except Exception:  # census must still report counts if register moves
    def classify_market(name, desc=""):
        return {"family": "unmapped", "stage": "record_only",
                "reason": "market register unavailable",
                "analysable": False}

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
    where entries is keyed by (eventId, market name, specifier,
    tuple(sorted outcome names)). Specifier is part of identity:
    Handicap hcp=0:1 and hcp=1:0 are different offered lines even
    when outcome names repeat. The value carries name and desc for
    family-stage classification.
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
            if not isinstance(m, dict):
                continue
            outcomes = m.get("outcomes") or {}
            if not isinstance(outcomes, dict) or not outcomes:
                continue
            key = (eid, m.get("name") or "",
                   str(m.get("specifier") or ""),
                   tuple(sorted(outcomes)))
            entries[key] = {"name": m.get("name") or "",
                            "desc": m.get("desc") or "",
                            "specifier": str(m.get("specifier") or "")}
    return entries, with_payload, without_payload


def _scored_lines(run_dir):
    """Distinct priced (eventId, market name, specifier, outcome) lines.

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
            for cand in rec.get("cands") or rec.get("candidates") or []:
                if not isinstance(cand, dict):
                    continue
                market = cand.get("market")
                outcome = cand.get("outcome")
                if eid and market and outcome:
                    lines.add((eid, market,
                               str(cand.get("specifier") or ""),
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
        # Total outcome lines offered (each outcome is one bettable side).
        total_outcomes = sum(len(key[3]) for key in entries)
        census["total_outcome_lines"] = total_outcomes
        # Candidate identity includes specifier. Older persisted
        # candidates sometimes leave specifier blank while the
        # outcome itself encodes the line; those match only when
        # event, market and outcome identify one offered entry.
        # A blank-specifier line matching several entries is
        # ambiguous and never counted as scored.
        entries_by_line = defaultdict(set)
        for key in entries:
            eid, name, _spec, outcomes = key
            for outcome in outcomes:
                entries_by_line[(eid, name, outcome)].add(key)
        scored_entry_keys = set()
        scored_outcome_keys = set()
        ambiguous = unmatched = 0
        for line in scored:
            if len(line) == 3:
                eid, name, outcome = line
                spec = ""
            elif len(line) == 4:
                eid, name, spec, outcome = line
                spec = str(spec or "")
            else:
                unmatched += 1
                continue
            candidates = entries_by_line.get((eid, name, outcome), set())
            exact = {key for key in candidates if key[2] == spec}
            if exact:
                scored_entry_keys.update(exact)
                scored_outcome_keys.add((eid, name, spec, outcome))
            elif not spec and len(candidates) == 1:
                key = next(iter(candidates))
                scored_entry_keys.add(key)
                scored_outcome_keys.add((eid, name, key[2], outcome))
            elif not spec and len(candidates) > 1:
                ambiguous += 1
            else:
                unmatched += 1
        census["ambiguous_candidate_lines"] = ambiguous
        census["unmatched_candidate_lines"] = unmatched
        census["scored_outcome_lines"] = len(scored_outcome_keys)
        scored_entries = len(scored_entry_keys)
        logged_only_by_name = {}
        offered_by_name = {}
        by_stage = {}
        for key, meta in entries.items():
            name = meta["name"]
            offered_by_name[name] = offered_by_name.get(name, 0) + 1
            classification = classify_market(name, meta.get("desc"))
            stage = classification["stage"]
            row = by_stage.setdefault(stage, {
                "offered": 0, "scored": 0, "logged_only": 0,
                "scored_share": None,
                "families": {}})
            row["offered"] += 1
            family_row = row["families"].setdefault(
                classification["family"], {
                    "offered": 0, "scored": 0, "logged_only": 0,
                    "reason": classification["reason"]})
            family_row["offered"] += 1
            if key in scored_entry_keys:
                row["scored"] += 1
                family_row["scored"] += 1
            else:
                row["logged_only"] += 1
                family_row["logged_only"] += 1
                logged_only_by_name[name] = \
                    logged_only_by_name.get(name, 0) + 1
        for row in by_stage.values():
            if row["offered"]:
                row["scored_share"] = row["scored"] / row["offered"]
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
                "family": classification["family"],
                "stage": classification["stage"],
                "reason": classification["reason"],
            })
        census["residue"] = residue
    except (OSError, ValueError, FileNotFoundError) as exc:
        census["unavailable"] = "%s: %s" % (type(exc).__name__, exc)
    return census


def write_scored_share(run_dir, census=None):
    """Compute (unless given) and atomically write scored_share.json."""
    if census is None:
        census = compute_scored_share(run_dir)
    path = os.path.join(os.path.abspath(run_dir), "scored_share.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(census, f, indent=2)
    os.replace(tmp, path)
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
    stages = census.get("by_stage") or {}
    stage_txt = "; ".join(
        "%s %d of %d checked" % (
            stage.replace("_", " "), row.get("scored", 0),
            row.get("offered", 0))
        for stage, row in sorted(stages.items()))
    if stage_txt:
        stage_txt = " By market stage: " + stage_txt + "."
    return ('<p class="note"><b>Markets checked: %d of %d (%s).</b> %s '
            'Not checked: %d markets.%s Biggest gaps: %s.</p>%s'
            % (census.get("markets_scored", 0),
               census.get("markets_offered", 0), _pct(share), flag,
               census.get("markets_logged_only", 0), _esc(stage_txt),
               _esc(top_txt) if top_txt else "none", table))
