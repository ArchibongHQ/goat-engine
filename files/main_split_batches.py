"""Split today's fixtures into six analysis batches.

Early-pass fixtures already have early verdicts and merge_main adds
them back, so they are excluded here to avoid double analysis. The
remaining fixtures are sorted by kickoff then event identity and
chunked evenly into six batches, matching the batch file shape the
analysis drivers read.

Placeholder fixtures follow canonical acquire, never a second rule:
a sr:match:11111111-prefixed fixture with priced, bindable listing
markets is a real bookable fixture and is batched, using the shared
probe in board_presentation that acquire uses. A placeholder with
no bindable market, and any simulated fixture, is excluded by name
in the printed record with the same reason codes acquire writes,
so batched plus excluded always reconciles to the fixture
universe. The 24 Dec 2026 run-folder copy of this script excluded
every placeholder on the stale assumption that acquire drops them,
which left five priced fixtures with story picks and no analysis
verdict; this repository script is the source of truth and the
gate manifest carries it into every run folder.
"""
import json
import math
import os
import re

try:
    import board_presentation as _bp
except ImportError:  # run folder without the module synced yet
    _bp = None

_PLACEHOLDER_RE = re.compile(r"^sr:match:11111111")


def _odds_num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fallback_bindable_count(row):
    """Mirror of board_presentation.bindable_market_count.

    Used only when board_presentation cannot be imported, so a
    missing module never drops a real fixture silently. The
    regression test pins this mirror to the shared probe on the
    named market shapes; change both together or not at all.
    """
    if not isinstance(row, dict):
        return 0
    counts = []
    sources = [row.get("listing_markets"),
               (row.get("odds") or {}).get("markets")
               if isinstance(row.get("odds"), dict) else None,
               row.get("markets")
               if isinstance(row.get("markets"), list) else None]
    for markets in sources:
        if not isinstance(markets, list):
            continue
        count = 0
        for market in markets:
            if not isinstance(market, dict):
                continue
            outcomes = market.get("outcomes")
            if isinstance(outcomes, dict):
                inactive = {str(x) for x in
                            (market.get("inactive_outcomes")
                             or market.get("outcomes_inactive")
                             or [])}
                if any(str(desc) not in inactive
                       and (_odds_num(odds) or 0) > 1
                       for desc, odds in outcomes.items()):
                    count += 1
            elif isinstance(outcomes, list):
                if any(isinstance(o, dict)
                       and o.get("isActive") not in (0, False, "0")
                       and (_odds_num(o.get("odds")) or 0) > 1
                       for o in outcomes):
                    count += 1
        counts.append(count)
    if row.get("placeholder_markets_bind") is True:
        stamped = _odds_num(row.get("placeholder_bindable_markets"))
        if stamped is not None:
            counts.append(int(stamped))
    return max(counts) if counts else 0


def _is_placeholder(row):
    if _bp is not None:
        return _bp.is_placeholder_id(row.get("eventId"))
    return bool(_PLACEHOLDER_RE.match(str(row.get("eventId") or "")))


def _is_simulated(row):
    if _bp is not None:
        return _bp.is_srl_row(row)
    league = str(row.get("league") or "")
    home = str(row.get("home") or "")
    away = str(row.get("away") or "")
    return ("srl" in league.lower()
            or home.strip().lower().endswith(" srl")
            or away.strip().lower().endswith(" srl"))


def placeholder_bindable(row):
    """True when a placeholder fixture carries bindable markets.

    This is the canonical acquire rule: the shared probe in
    board_presentation decides, and the fallback mirror above only
    stands in when that module is absent.
    """
    if not isinstance(row, dict) or not _is_placeholder(row):
        return False
    if _bp is not None:
        return _bp.placeholder_markets_bind(row)
    return _fallback_bindable_count(row) > 0


def split_batches(fixtures, early_ids=()):
    """Return (six batches, named exclusions) for the universe.

    Every fixture lands in exactly one batch or exactly one named
    exclusion record, so the counts reconcile by construction.
    """
    early_ids = set(early_ids or ())
    main = []
    excluded = []
    for row in fixtures or []:
        if not isinstance(row, dict):
            continue
        if row.get("eventId") in early_ids:
            reason_code = "early_pass"
        elif _is_simulated(row):
            reason_code = "srl_simulated"
        elif _is_placeholder(row) and not placeholder_bindable(row):
            reason_code = "phantom_11111111"
        else:
            main.append(row)
            continue
        excluded.append({"eventId": row.get("eventId"),
                         "home": row.get("home"),
                         "away": row.get("away"),
                         "league": row.get("league"),
                         "kickoff_wat": row.get("ko"),
                         "reason_code": reason_code})
    main.sort(key=lambda f: (str(f.get("ko") or ""),
                             str(f.get("eventId"))))
    size = math.ceil(len(main) / 6) if main else 0
    batches = [main[i * size:(i + 1) * size] for i in range(6)]
    return batches, excluded


def main(run_dir=None):
    run = run_dir or os.environ.get(
        "GOAT_RUN_DIR", os.path.dirname(os.path.abspath(__file__)))
    # Hard gate first: splitting fixtures starts analysis, so
    # pending AI Mode enrichment fails closed here too.
    from aimode_enrichment_owner import require_hard_gate
    require_hard_gate(run, "analysis")
    with open(os.path.join(run, "fixtures.json")) as fh:
        fixtures = json.load(fh)
    if isinstance(fixtures, dict):
        fixtures = fixtures.get("fixtures") or []
    early_ids = set()
    early_path = os.path.join(run, "early_verdicts.json")
    if os.path.exists(early_path):
        with open(early_path) as fh:
            early = json.load(fh)
        rows = early.get("verdicts") if isinstance(early, dict) else early
        early_ids = {r.get("eventId") for r in rows or []
                     if isinstance(r, dict)}
    batches, excluded = split_batches(fixtures, early_ids)
    os.makedirs(os.path.join(run, "analysis_batches"), exist_ok=True)
    os.makedirs(os.path.join(run, "analysis_results"), exist_ok=True)
    for i, chunk in enumerate(batches):
        rows = [{"eventId": f["eventId"], "home": f.get("home"),
                 "away": f.get("away"), "league": f.get("league"),
                 "kickoff_wat": f.get("ko")} for f in chunk]
        payload = {"batch": i + 1,
                   "eventIds": [r["eventId"] for r in rows],
                   "fixtures": rows}
        with open(os.path.join(run, "analysis_batches",
                               "batch_%d.json" % (i + 1)), "w") as fh:
            json.dump(payload, fh, indent=1)
        print("batch", i + 1, len(rows))
    for record in excluded:
        if record["reason_code"] != "early_pass":
            print("excluded named", record["reason_code"],
                  record["eventId"], record["home"], "v",
                  record["away"])
    summary = {
        "fixtures": len(fixtures),
        "early_excluded": sum(
            1 for r in excluded if r["reason_code"] == "early_pass"),
        "main_batched": sum(len(b) for b in batches),
        "excluded_named": sum(
            1 for r in excluded if r["reason_code"] != "early_pass"),
    }
    print("fixtures", summary["fixtures"],
          "early excluded", summary["early_excluded"],
          "main batched", summary["main_batched"],
          "excluded named", summary["excluded_named"])
    return summary


if __name__ == "__main__":
    main()
