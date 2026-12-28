"""Full candidate log (P0-3, 14 Dec 2026).

PR #243's coverage ledger is a per-family funnel (offered -> priced ->
candidate -> selectable counts). It does NOT log every offered
(fixture, market, line) with price / model p / market p / selected --
so shadow comparisons and learning are censored by the selector's
blind spots. This module fills that gap, LIVE in the pipeline
(Peter override 14 Dec 2026 02:16 WAT: don't shadow, go live):
build_report.py builds the log on every board build, writes it into
the run folder and prints the H3 edge distribution on the board.
Kill switch: GOAT_CANDIDATE_LOG=0 disables the write. It never
changes any selection, score or slip -- measurement only.

One row per offered outcome: every market entry with status 0 in
events.json, every outcome in it. Row count therefore equals the
SportyBet offered count by construction, and validate_rows() proves
it against an independent recount.

Fields per row: run_date, event_id, market, market_id, specifier
(candidate's, when priced), outcome (the line lives in the label,
e.g. "Over 2.5"), odds (price), market_p (book outcomes_probability
when present, else proportional devig of the market's outcomes --
method labelled in market_p_method, never silently mixed), model_p /
family / raw_edge_pts / value_edge_pts / edge_comp / combined /
eligible / in_set (from the batch candidate snapshots; None when the
selector never priced that line -- recorded, never invented),
priced, selected (the verdict's pick), offered.

Storage design (rolling 90d full log, candidate table permanent):
- Full offered log: one gzip JSONL per run date,
  <out>/candidate_log_<date>.jsonl.gz. prune_full_log() deletes
  files older than 90 days. At ~1.3k market entries/fixture this is
  the bulky tier, hence rolling.
- Candidate table: SQLite <out>/candidate_table.db, table
  candidate_rows, priced rows only, PRIMARY KEY
  (run_date, event_id, market, specifier, outcome), upserted, never
  pruned. This is the permanent learning/shadow-comparison record.

CLI (read-only over a recorded run folder; writes only with --out):
    python3 candidate_log.py <run-dir> [--sample N] [--out DIR]
prints a JSON summary; --sample N restricts to the first N fixtures
(the 50-fixture row-count test) and still proves rows == offered.
"""
import glob
import gzip
import json
import os
import sqlite3
import stat
import sys
import tempfile
from datetime import date, timedelta

try:
    from market_register import classify_market as _classify_market
    from market_register import effective_market_name as _market_name
except Exception:  # pragma: no cover
    _classify_market = None
    _market_name = lambda market: str(
        (market or {}).get("name") or "").strip()
try:
    from market_manifest import canonical_specifier as _canon_spec
except Exception:  # pragma: no cover
    def _canon_spec(specifier):
        return str(specifier or "").strip()

__all__ = ["enabled", "enumerate_offered", "build_rows", "validate_rows",
           "write_log", "prune_full_log", "load_run", "load_candidates",
           "summarise"]

FLAG = "GOAT_CANDIDATE_LOG"
FULL_LOG_RETENTION_DAYS = 90


def enabled(env=None):
    """Live by default (14 Dec override); GOAT_CANDIDATE_LOG=0 is
    the kill switch."""
    return (env or os.environ).get(FLAG, "").strip().lower() not in (
        "0", "false", "no", "off")


def _market_p(market, outcome, odds):
    """(market_p, method). Book probability first; proportional
    devig fallback over this market entry's outcomes."""
    probs = market.get("outcomes_probability") or {}
    p = probs.get(outcome)
    if isinstance(p, (int, float)) and 0 < p < 1:
        return round(float(p), 6), "book_outcomes_probability"
    outs = market.get("outcomes") or {}
    inv = {k: 1.0 / v for k, v in outs.items()
           if isinstance(v, (int, float)) and v > 1}
    if outcome in inv and sum(inv.values()) > 0:
        return round(inv[outcome] / sum(inv.values()), 6), \
            "proportional_devig"
    if isinstance(odds, (int, float)) and odds > 1:
        return round(1.0 / odds, 6), "raw_implied_no_devig"
    return None, "unavailable"


def enumerate_offered(events):
    """Every offered (fixture, market, line): one skeleton row per
    outcome of every status-0 market entry."""
    rows = []
    for ev in events or []:
        eid = ev.get("eventId")
        for m in ((ev.get("odds") or {}).get("markets") or []):
            if m.get("status") not in (0, None):
                continue
            _name = _market_name(m)
            _cls = (_classify_market(_name, m.get("desc") or "")
                    if _classify_market else
                    {"family": None, "stage": None, "reason": None})
            for outcome, odds in (m.get("outcomes") or {}).items():
                mp, method = _market_p(m, outcome, odds)
                rows.append({
                    "event_id": eid, "market": _name,
                    "market_id": str(m.get("id")) if m.get("id") is not None else None,
                    "specifier": str(m.get("specifier") or "").strip(),
                    "outcome": outcome,
                    "odds": odds, "market_p": mp,
                    "market_p_method": method,
                    "model_p": None, "family": None,
                    "raw_edge_pts": None, "value_edge_pts": None,
                    "edge_comp": None, "combined": None,
                    "eligible": None, "in_set": None,
                    "priced": False, "selected": False, "offered": True,
                    "register_family": _cls["family"],
                    "register_stage": _cls["stage"],
                    "record_reason": (_cls["reason"]
                                      if _cls["stage"] == "record_only"
                                      else None),
                    "story_candidate": False,
                    # Delta slice C: price timestamps, recorded so
                    # odds-age per candidate/pick can be measured.
                    # Record only — no stale-odds gate reads these.
                    "odds_acquired_at": (ev.get("odds") or {}).get(
                        "retrieved_at"),
                    "odds_last_change_at": (ev.get("odds") or {}).get(
                        "lastOddsChangeTime"),
                    "odds_age_min": None,
                })
    return rows


def _cand_key(eid, market, outcome):
    return (eid, market, outcome)


def _exact_key(eid, market, specifier, outcome):
    return (eid, market, _canon_spec(specifier), outcome)


def build_rows(events, candidates, verdicts, run_date=None, used_at=None):
    """Offered rows joined with priced candidates and the selection.

    candidates: iterable of candidate dicts (batch snapshots; each
    carries eid/market_name|market/specifier/outcome/not_lose|raw/
    imp/edge/score{value_edge,edge_comp,total}/eligible/in_set).
    verdicts: verdict dicts; SELECTION rows mark selected=True.
    Candidates matching no offered row are appended with
    offered=False (a contradiction validate_rows reports, never
    silently dropped). Duplicate offered keys keep every row; the
    candidate joins the first unmatched one.
    """
    rows = enumerate_offered(events)
    index = {}
    loose_index = {}
    for r in rows:
        index.setdefault(_exact_key(r["event_id"], r["market"],
                                    r.get("specifier"),
                                    r["outcome"]), []).append(r)
        loose_index.setdefault(_cand_key(r["event_id"], r["market"],
                                         r["outcome"]), []).append(r)
    unmatched_cands = []
    ambiguous_cands = []
    for c in candidates or []:
        # Batch shapes differ (13 Dec): batches 1-3 nest score{};
        # batch 4 wraps the full candidate in ref{}; batch 5 carries
        # raw_edge/value_edge/combined_score/score_breakdown at top
        # level; batch 6 raw is a percent and in_set is inset.
        if isinstance(c.get("ref"), dict):
            merged = dict(c["ref"])
            # top-level edge there is the calibrated value_edge;
            # ref.edge is the raw edge -- never overwrite it
            merged.update({k: v for k, v in c.items()
                           if k not in ("ref", "edge") and v is not None})
            c = merged
        key = _cand_key(c.get("eid") or c.get("event_id"),
                        c.get("market_name") or c.get("market"),
                        c.get("outcome"))
        exact = _exact_key(key[0], key[1], c.get("specifier"), key[2])
        target = None
        join_reason = None
        exact_rows = [r for r in index.get(exact, [])
                      if not r["priced"]]
        if exact_rows:
            target = exact_rows[0]
        else:
            loose_rows = [r for r in loose_index.get(key, [])
                          if not r["priced"]]
            # Missing or empty specifier may join only when the
            # offered identity is unambiguous. The same applies
            # when the offered row itself carries no specifier and
            # the candidate specifier was derived from its line.
            # Crediting the first of several lines would falsely
            # price a sibling line.
            if len(loose_rows) == 1 and (
                    not str(c.get("specifier") or "").strip()
                    or not str(loose_rows[0].get("specifier")
                               or "").strip()):
                target = loose_rows[0]
            elif not str(c.get("specifier") or "").strip() \
                    and len(loose_rows) > 1:
                join_reason = "ambiguous_missing_specifier"
                ambiguous_cands.append(c)
            else:
                join_reason = "no_offered_exact_identity"
        score = c.get("score") or {}
        breakdown = score.get("breakdown") or c.get("score_breakdown") or {}
        model_p = c.get("not_lose", c.get("raw"))
        if model_p is None and c.get("raw_prob") is not None:
            model_p = c["raw_prob"] / 100.0
        elif model_p is not None and model_p > 1:
            model_p = model_p / 100.0
        raw_edge = c.get("raw_edge", c.get("edge"))
        fields = {
            "candidate_specifier": c.get("specifier") or "",
            "model_p": (round(float(model_p), 6)
                        if model_p is not None else None),
            "family": c.get("family"),
            "raw_edge_pts": (round(float(raw_edge), 3)
                             if raw_edge is not None else None),
            "value_edge_pts": score.get("value_edge",
                                        c.get("value_edge")),
            "edge_comp": score.get("edge_comp", breakdown.get("edge")),
            "combined": score.get("total", c.get(
                "combined", c.get("combined_score"))),
            "eligible": c.get("eligible"),
            "in_set": c.get("in_set", c.get("inset")),
            "priced": True,
        }
        if target is None:
            unmatched_cands.append(c)
            _cls = (_classify_market(key[1] or "")
                    if _classify_market else
                    {"family": None, "stage": None, "reason": None})
            rows.append(dict(
                event_id=key[0], market=key[1], market_id=None,
                specifier=c.get("specifier") or "",
                join_reason=join_reason,
                register_family=_cls["family"],
                register_stage=_cls["stage"],
                record_reason=(_cls["reason"]
                               if _cls["stage"] == "record_only"
                               else None),
                outcome=key[2], odds=c.get("odds"),
                market_p=(round(float(c["imp"]), 6)
                          if c.get("imp") is not None else None),
                market_p_method="candidate_imp",
                selected=False, offered=False,
                story_candidate=False, **fields))
        else:
            target.update(fields)
    selected_keys = set()
    for v in verdicts or []:
        if isinstance(v, dict) and v.get("verdict") == "SELECTION":
            selected_keys.add(_exact_key(
                v.get("eventId"),
                v.get("market_name") or v.get("market"),
                v.get("specifier"), v.get("outcome")))
    for r in rows:
        r.setdefault("story_candidate", False)
    for key in list(selected_keys):
        exact_rows = [r for r in rows if r["offered"] and _exact_key(
            r["event_id"], r["market"], r.get("specifier"),
            r["outcome"]) == key]
        if not exact_rows:
            loose_rows = [r for r in rows if r["offered"]
                          and _cand_key(r["event_id"], r["market"],
                                        r["outcome"])
                          == (key[0], key[1], key[3])]
            exact_rows = loose_rows if len(loose_rows) == 1 else []
        if exact_rows:
            exact_rows[0]["selected"] = True
            selected_keys.discard(key)
    # Story candidate log complete (15 Dec 2026 audit Phase 1):
    # batch snapshots miss story candidates (the story pick is
    # usually not its family's best line), so the selected row and
    # the story row are completed from the verdict itself. Values
    # are the verdict's own fields, never invented; a story pick
    # with no offered row is appended offered=False so validation
    # names it instead of silently dropping it.
    def _find(eid, market, specifier, outcome):
        exact = [r for r in rows if _exact_key(
            r["event_id"], r["market"], r.get("specifier"),
            r["outcome"]) == _exact_key(eid, market, specifier,
                                        outcome)]
        if exact:
            return exact[0]
        loose = [r for r in rows
                 if _cand_key(r["event_id"], r["market"],
                              r["outcome"])
                 == _cand_key(eid, market, outcome)]
        return loose[0] if len(loose) == 1 else None

    def _prob(v, *keys):
        for k in keys:
            x = v.get(k)
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                return round(x / 100.0 if x > 1 else float(x), 6)
        return None

    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        eid = v.get("eventId")
        sel_row = _find(eid, v.get("market_name") or v.get("market"),
                        v.get("specifier"), v.get("outcome"))
        if sel_row is None:
            sel_row = dict(
                event_id=eid, market=v.get("market"), market_id=None,
                specifier=v.get("specifier") or "",
                outcome=v.get("outcome"), odds=v.get("odds"),
                market_p=None, market_p_method="unavailable",
                model_p=None, family=v.get("market_family"),
                raw_edge_pts=None, value_edge_pts=None,
                edge_comp=None, combined=None, eligible=None,
                in_set=None, priced=False, selected=True,
                offered=False, story_candidate=False)
            rows.append(sel_row)
        sel_row["selected"] = True
        if sel_row.get("model_p") is None:
            sel_row["model_p"] = _prob(v, "confidence", "raw_prob")
        if sel_row.get("combined") is None:
            sel_row["combined"] = v.get("combined_score")
        if not sel_row.get("family"):
            sel_row["family"] = v.get("market_family")
        if sel_row.get("model_p") is not None:
            sel_row["priced"] = True
        sp = v.get("story_pick") or {}
        if isinstance(sp, dict) and sp.get("market"):
            story_row = _find(
                eid, sp.get("market_name") or sp.get("market"),
                sp.get("specifier"), sp.get("outcome"))
            if story_row is None:
                story_row = dict(
                    event_id=eid, market=sp.get("market"),
                    market_id=None, specifier=sp.get("specifier") or "",
                    outcome=sp.get("outcome"), odds=sp.get("odds"),
                    market_p=None, market_p_method="unavailable",
                    model_p=_prob(sp, "confidence", "prob",
                                  "raw_prob"),
                    family=sp.get("family") or sp.get("market_family"),
                    raw_edge_pts=None, value_edge_pts=None,
                    edge_comp=None,
                    combined=sp.get("combined_score"),
                    eligible=None, in_set=None, priced=False,
                    selected=False, offered=False,
                    story_candidate=True)
                story_row["priced"] = \
                    story_row["model_p"] is not None
                rows.append(story_row)
            story_row["story_candidate"] = True
    if run_date:
        for r in rows:
            r["run_date"] = run_date
    # Delta slice C: stamp odds_age_min per candidate/pick row
    # (record-only, GOAT_DELTA_MEASUREMENT=0 leaves rows untouched).
    odds_age = {"status": "not_available"}
    try:
        import delta_measurement
        from datetime import datetime, timezone
        for r in rows:
            r["odds_used_at"] = used_at or datetime.now(
                timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        odds_age = delta_measurement.annotate_odds_age(rows)
    except Exception as exc:  # measurement never breaks the log
        odds_age = {"status": "not_available", "error": type(exc).__name__}
    # Learning integrity stamps (Claude recommendations fourteen and
    # sixteen, 20 December 2026): every row carries when its features
    # were known, which model version and parameters produced it, its
    # identity confidence when one exists, and an uncertainty value
    # that widens for a fuzzy identity match and for stale odds.
    # Measurement only: no pick, rank, or slip reads these stamps to
    # change a selection, and a missing identity confidence stays null
    # and is named as missing in the morning report, never invented.
    learning = {"status": "not_available"}
    try:
        import learning_integrity as _li
        from datetime import datetime, timezone
        _here = os.path.dirname(os.path.abspath(__file__))
        _params = {}
        _version = None
        for _name in ("story_params.json", "gate_config.json"):
            try:
                with open(os.path.join(_here, _name),
                          encoding="utf-8") as _handle:
                    _doc = json.load(_handle)
                _params[_name] = _doc
                if _version is None and isinstance(_doc, dict):
                    _version = _doc.get("version") or _doc.get(
                        "model_version")
            except (OSError, ValueError):
                pass
        _as_of = used_at or datetime.now(
            timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        _stamped = []
        for r in rows:
            _row = _li.stamp_as_of(r, _as_of, _version, _params)
            _row["identity_confidence"] = r.get("identity_confidence")
            _row["uncertainty_sd"] = _li.widened_sd(
                0.04, identity_confidence=r.get("identity_confidence"),
                odds_age_min=r.get("odds_age_min"))
            _stamped.append(_row)
        rows = _stamped
        learning = {"status": "stamped", "rows": len(rows),
                    "model_version": _version}
    except Exception as exc:  # measurement never breaks the log
        learning = {"status": "not_available",
                    "error": type(exc).__name__}
    return rows, {"unmatched_candidates": len(unmatched_cands),
                  "ambiguous_candidates": len(ambiguous_cands),
                  "unmatched_selections": len(selected_keys),
                  "odds_age": odds_age,
                  "learning_integrity": learning}


def validate_rows(rows, events, verdicts=None):
    """Independent recount: offered rows must equal the offered
    outcome count in events. With verdicts, also proves the story
    candidate log complete: every SELECTION has a selected row and
    every story pick a story_candidate row. Returns problems."""
    offered = 0
    for ev in events or []:
        for m in ((ev.get("odds") or {}).get("markets") or []):
            if m.get("status") in (0, None):
                offered += len(m.get("outcomes") or {})
    logged = sum(1 for r in rows if r.get("offered"))
    problems = []
    if logged != offered:
        problems.append("offered rows %d != SportyBet offered %d"
                        % (logged, offered))
    for r in rows:
        if r.get("priced") and r.get("model_p") is None:
            problems.append("priced row without model_p: %s %s %s"
                            % (r["event_id"], r["market"], r["outcome"]))
            break
        if r.get("selected") and not r.get("offered"):
            problems.append("selected row not offered: %s %s %s"
                            % (r["event_id"], r["market"], r["outcome"]))
            break
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        eid = v.get("eventId")
        if not any(r.get("selected") and r["event_id"] == eid
                   and r["market"] == v.get("market")
                   and r["outcome"] == v.get("outcome")
                   for r in rows):
            problems.append("selected candidate missing from log: "
                            "%s %s %s" % (eid, v.get("market"),
                                          v.get("outcome")))
        sp = v.get("story_pick") or {}
        if isinstance(sp, dict) and sp.get("market") and not any(
                r.get("story_candidate") and r["event_id"] == eid
                and r["market"] == sp.get("market")
                and r["outcome"] == sp.get("outcome") for r in rows):
            problems.append("story candidate missing from log: "
                            "%s %s %s" % (eid, sp.get("market"),
                                          sp.get("outcome")))
    return problems


def _row_banned(r):
    # One fence, one home: market_register.is_under_direction.
    # The local copy banned every outcome No, including the
    # allowed Both Halves Under 1.5 - No (Peter, 24 Dec 2026).
    try:
        from market_register import is_under_direction as _shared
        return _shared(r.get("market") or r.get("market_name"),
                       r.get("outcome"),
                       r.get("register_family") or r.get("family")
                       or r.get("market_family"))
    except Exception:
        outcome = str(r.get("outcome") or "").strip().lower()
        return outcome.startswith("under")


def summarise(rows, extra=None):
    priced = [r for r in rows if r["priced"]]
    out = {
        "rows": len(rows),
        "offered_rows": sum(1 for r in rows if r["offered"]),
        "priced_rows": len(priced),
        "priced_share_of_offered": (
            round(len(priced) / max(1, sum(1 for r in rows
                                           if r["offered"])), 4)),
        "selected_rows": sum(1 for r in rows if r["selected"]),
        "selected_logged": sum(1 for r in rows if r["selected"]),
        "story_candidates_logged": sum(
            1 for r in rows if r.get("story_candidate")),
        "record_only_rows": sum(
            1 for r in rows if r.get("register_stage") == "record_only"),
        "shadow_rows": sum(
            1 for r in rows if r.get("register_stage") == "shadow"),
        "selectable_rows": sum(
            1 for r in rows if r["priced"] and r.get("offered")
            and r.get("register_stage") == "selectable"
            and r.get("eligible") is True
            and not _row_banned(r)),
        "story_aligned_rows": sum(
            1 for r in rows if r.get("story_candidate")),
        "fixtures": len({r["event_id"] for r in rows}),
        "market_p_methods": {},
    }
    for r in rows:
        out["market_p_methods"][r["market_p_method"]] = \
            out["market_p_methods"].get(r["market_p_method"], 0) + 1
    if extra:
        out.update(extra)
    return out


_CANDIDATE_TABLE = """
CREATE TABLE IF NOT EXISTS candidate_rows (
    run_date TEXT, event_id TEXT, market TEXT, specifier TEXT,
    outcome TEXT, market_id TEXT, odds REAL, market_p REAL,
    market_p_method TEXT, model_p REAL, family TEXT,
    raw_edge_pts REAL, value_edge_pts REAL, edge_comp REAL,
    combined REAL, eligible INTEGER, in_set INTEGER,
    selected INTEGER, offered INTEGER,
    PRIMARY KEY (run_date, event_id, market, specifier, outcome))
"""


def _atomic_write_gzip_jsonl(path, rows):
    """Atomic gzip JSONL write: readers never see a half written log.

    Inputs: target path and the row dicts, written one json.dumps
    row plus newline per row exactly as the full log write did
    before. Outputs: none. Failure behaviour: the temp is an
    exclusive mkstemp inode in the target folder, so a planted
    link at the fixed temp name or at the target is never written
    through. Existing permission bits are preserved with special
    bits masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".candidate-log-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb",
                               fileobj=raw) as f:
                for r in rows:
                    f.write((json.dumps(r) + "\n").encode("utf-8"))
            raw.flush()
            os.fsync(raw.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_log(rows, out_dir, run_date, env=None, force=False):
    """Live write: full gzip JSONL (rolling) + permanent priced
    candidate table. No-op returning None only under the kill
    switch (force=True is the explicit CLI path)."""
    if not force and not enabled(env):
        return None
    _parent = os.path.dirname(os.path.normpath(out_dir))
    if os.path.basename(_parent) == "files" and os.path.exists(
            os.path.join(_parent, "slip_builder.py")):
        return None  # never write measurement logs into the repo tree
    os.makedirs(out_dir, exist_ok=True)
    full_path = os.path.join(
        out_dir, "candidate_log_%s.jsonl.gz" % run_date)
    _atomic_write_gzip_jsonl(full_path, rows)
    db_path = os.path.join(out_dir, "candidate_table.db")
    con = sqlite3.connect(db_path)
    try:
        con.execute(_CANDIDATE_TABLE)
        # Delta slice C: odds_age_min joins the permanent table.
        # Additive column on existing DBs; old rows keep NULL
        # (not measured then — never backfilled with a guess).
        cols = {row[1] for row in
                con.execute("PRAGMA table_info(candidate_rows)")}
        if "odds_age_min" not in cols:
            con.execute("ALTER TABLE candidate_rows "
                        "ADD COLUMN odds_age_min REAL")
        con.executemany(
            "INSERT OR REPLACE INTO candidate_rows (run_date, event_id,"
            " market, specifier, outcome, market_id, odds, market_p,"
            " market_p_method, model_p, family, raw_edge_pts,"
            " value_edge_pts, edge_comp, combined, eligible, in_set,"
            " selected, offered, odds_age_min) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(run_date, r["event_id"], r["market"], r["specifier"] or "",
              r["outcome"], r["market_id"], r["odds"], r["market_p"],
              r["market_p_method"], r["model_p"], r["family"],
              r["raw_edge_pts"], r["value_edge_pts"], r["edge_comp"],
              r["combined"],
              None if r["eligible"] is None else int(bool(r["eligible"])),
              None if r["in_set"] is None else int(bool(r["in_set"])),
              int(bool(r["selected"])), int(bool(r["offered"])),
              r.get("odds_age_min"))
             for r in rows if r["priced"]])
        con.commit()
        n = con.execute("SELECT COUNT(*) FROM candidate_rows").fetchone()[0]
    finally:
        con.close()
    return {"full_log": full_path, "candidate_table": db_path,
            "candidate_table_rows": n}


def prune_full_log(out_dir, today=None,
                   retention_days=FULL_LOG_RETENTION_DAYS):
    """Delete full-log files older than retention. The candidate
    table is permanent and never touched. Returns deleted paths."""
    today = today or date.today()
    cutoff = today - timedelta(days=retention_days)
    deleted = []
    for path in glob.glob(os.path.join(out_dir,
                                       "candidate_log_*.jsonl.gz")):
        stamp = os.path.basename(path)[len("candidate_log_"):-len(".jsonl.gz")]
        try:
            d = date.fromisoformat(stamp)
        except ValueError:
            continue
        if d < cutoff:
            os.remove(path)
            deleted.append(path)
    return deleted


def load_candidates(run_dir, ids=None):
    """All batch candidate snapshots under <run_dir>/analysis_results."""
    candidates = []
    for path in sorted(glob.glob(os.path.join(
            run_dir, "analysis_results", "batch_*_candidates.json"))):
        with open(path) as f:
            snap = json.load(f)
        for eid, payload in snap.items():
            if ids is not None and eid not in ids:
                continue
            for c in payload.get("cands") or []:
                c.setdefault("eid", eid)
                candidates.append(c)
    return candidates


def load_run(run_dir, sample=None):
    """(events, candidates, verdicts, run_date) from a run folder."""
    with open(os.path.join(run_dir, "events.json")) as f:
        events = json.load(f)
    verdicts = []
    vpath = os.path.join(run_dir, "verdicts.json")
    if os.path.exists(vpath):
        with open(vpath) as f:
            data = json.load(f)
        verdicts = data["verdicts"] if isinstance(data, dict) else data
    if sample:
        events = events[:sample]
        ids = {e.get("eventId") for e in events}
        verdicts = [v for v in verdicts if v.get("eventId") in ids]
    else:
        ids = None
    candidates = load_candidates(run_dir, ids)
    run_date = os.path.basename(os.path.abspath(run_dir))
    return events, candidates, verdicts, run_date


if __name__ == "__main__":
    args = sys.argv[1:]
    sample = out_dir = None
    if "--sample" in args:
        i = args.index("--sample")
        sample = int(args[i + 1])
        del args[i:i + 2]
    if "--out" in args:
        i = args.index("--out")
        out_dir = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        sys.exit("usage: candidate_log.py <run-dir> [--sample N] [--out DIR]")
    events, candidates, verdicts, run_date = load_run(args[0], sample)
    rows, extra = build_rows(events, candidates, verdicts, run_date)
    problems = validate_rows(rows, events, verdicts)
    summary = summarise(rows, extra)
    summary["run_date"] = run_date
    summary["validation"] = problems or "PASS rows == offered"
    if out_dir:
        summary["written"] = write_log(rows, out_dir, run_date,
                                       force=True)
        summary["pruned"] = prune_full_log(out_dir)
    print(json.dumps(summary, indent=1))
    sys.exit(1 if problems else 0)
