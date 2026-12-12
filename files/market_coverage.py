"""Pricing coverage per family (Batch C, F-312).

Catalogue coverage is not pricing coverage: a fixture can offer a
median of ~89 markets while whole families score zero on every fixture
(11 Dec 2026 audit: anytime goalscorer / cards / clean sheet priced
0/172, corners 23/172). A family that cannot be priced must say
"not priced" -- never zero-score silence.

This module is the published structure: for each of the 22 evaluated
families, per fixture and per board, whether the book offered it,
whether the engine priced it, and the honest label when it did not.
Further families are staged proof-gated: FAMILY_STAGE marks what is
fully priced, partial (some lines/variants priced, e.g. team totals
and handicap variants), or not priced; no unproven family ships picks
because it appears here -- staging is a label, not a licence.

CLI (read-only dry-run over a recorded run folder):
    python3 market_coverage.py <run-dir>
reads verdicts.json + events.json and prints the board table.
"""

import json
import os
import statistics
import sys

__all__ = [
    "FAMILY_MARKETS", "FAMILY_STAGE", "fixture_coverage",
    "board_coverage", "render_coverage_table",
    "corners_coverage_table", "corners_reason_split",
]

try:  # F-327 expanded register; coverage degrades honestly without it
    from market_register import classify_market, register_summary
except Exception:  # pragma: no cover
    classify_market = register_summary = None

# Book market names per evaluated family (the build_batch5 FAM_MARKETS
# register, completed for the families that driver files elsewhere).
FAMILY_MARKETS = {
    "1x2": ["1X2"],
    "double_chance": ["Double Chance"],
    "draw_no_bet": ["Draw No Bet"],
    "asian_handicap": ["Handicap"],
    "handicap_3way": ["Handicap"],
    "totals": ["Over/Under"],
    "asian_totals": ["Asian Total"],
    "team_totals": ["Home O/U", "Away O/U", "1st Half - Home O/U",
                    "1st Half - Away O/U", "2nd Half - Home Team Total",
                    "2nd Half - Away Team Total"],
    "btts": ["GG/NG"],
    "both_halves": ["Both Halves Under X.5", "Both Halves Over X.5",
                    "Both Halves Over 0.5"],
    "halves": ["1st Half - Over/Under", "Home To Win Either Half",
               "Away To Win Either Half", "2nd Half - Double Chance",
               "1st Half - 1X2", "2nd Half - 1X2",
               "1st Half - Double Chance"],
    "second_half_goals": ["2nd Half - Total"],
    "result_and_totals": ["1X2 & Over/Under", "Home Team Or Over X.5",
                          "Home Team Or Under X.5", "Draw Or Over X.5",
                          "Draw Or Under X.5", "Away Team Or Over X.5",
                          "Away Team Or Under X.5"],
    "goal_bounds": ["Goal Bounds"],
    "excluded_number_of_goals": ["Excluded Goals",
                                 "Excluded Number of Goals"],
    "to_qualify": ["To Qualify"],
    "corners": ["Home Team Total Corners", "Away Team Total Corners",
                "Corners - Over/Under", "Corners 1X2", "Corner Handicap",
                "Corner Range", "Home Team Corner Range",
                "Away Team Corner Range", "Odd/Even Corners",
                "1st Half - Total Corners", "1st Half - Corner 1X2",
                "1st Half - Corner Handicap",
                "1st Half - Home Total Corners",
                "1st Half - Away Total Corners",
                "1st Half - Home Exact Corners",
                "1st Half - Away Exact Corners",
                "1st Half - Corner Range",
                "1st Half - Odd/Even Corners", "Xth Corner",
                "Last Corner", "1st Half - Xth Corner",
                "1st Half - Last Corner"],
    "anytime_goalscorer": ["Anytime Goalscorer"],
    "shots_on_target": ["Home Team Shots on Target O/U",
                        "Away Team Shots on Target O/U",
                        "Shots on Target Over/Under"],
    "draw_or_btts": ["Draw Or GG/NG"],
    "double_chance_total": ["Double Chance & Total"],
    "clean_sheet": ["Home Team Clean Sheet", "Away Team Clean Sheet",
                    "Home Team Win To Nil", "Away Team Win To Nil",
                    "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
                    "Away Or Any Clean Sheet", "1st Half - Home Clean Sheet",
                    "1st Half - Away Clean Sheet",
                    "2nd Half - Home Clean Sheet",
                    "2nd Half - Away Clean Sheet"],
    "cards_shots_fouls_offsides": ["Cards Over/Under",
                                   "Total Cards Over/Under",
                                   "Shots Over/Under", "Fouls Over/Under",
                                   "Offsides Over/Under"],
}

# Staging (proof-gated): "priced" = full family priced; "partial" =
# some lines/variants priced, the rest recorded not priced; "not
# priced" = no pricing model ships picks for this family yet.
FAMILY_STAGE = {
    "1x2": "priced", "double_chance": "priced", "draw_no_bet": "priced",
    "totals": "priced", "btts": "priced", "goal_bounds": "priced",
    "excluded_number_of_goals": "priced", "result_and_totals": "priced",
    "both_halves": "priced", "halves": "priced",
    "second_half_goals": "partial", "draw_or_btts": "priced",
    "double_chance_total": "priced",
    "to_qualify": "partial",
    "corners": "partial",        # NB Over lines selectable-path (F-313); all markets shadow-priced record-only (F-328)
    "team_totals": "partial",    # some half/team variants unpriced
    "asian_handicap": "partial", "handicap_3way": "partial",
    "asian_totals": "partial",   # distinct market rarely offered
    "shots_on_target": "partial",
    "clean_sheet": "partial",    # shadow-priced F-327, proof pending
    "anytime_goalscorer": "not priced",   # no player-level model
    "cards_shots_fouls_offsides": "not priced",  # cut family (F-226)
}


def _family_priced(info):
    if not isinstance(info, dict):
        return False
    if info.get("best_line"):
        return True
    return (info.get("combined_score") or 0) > 0


def fixture_coverage(markets_offered, evaluated_families,
                     priced_families=None):
    """Per-family coverage for one fixture.

    markets_offered: iterable of book market names offered.
    evaluated_families: the verdict's evaluated_families dict.
    priced_families: optional set overriding the priced test (e.g. a
    dry-run candidate builder's families) -- priced means a candidate
    was built, selectable or not.
    """
    offered_names = set(markets_offered or [])
    evaluated = evaluated_families or {}
    cov = {}
    for fam, names in FAMILY_MARKETS.items():
        offered = any(n in offered_names for n in names)
        if priced_families is not None:
            priced = fam in priced_families
        else:
            priced = _family_priced(evaluated.get(fam))
        if priced:
            status, label = "priced", "priced"
        elif offered:
            status = "not priced"
            label = ("not priced — offered by the book, no priced line "
                     "(stage: %s)" % FAMILY_STAGE[fam])
        else:
            status, label = "not offered", "not offered by the book"
        cov[fam] = {"offered": offered, "priced": priced,
                    "status": status, "label": label,
                    "stage": FAMILY_STAGE[fam]}
    return cov


def board_coverage(fixtures):
    """Aggregate coverage over a board.

    fixtures: list of dicts with markets_offered (names),
    evaluated_families, and optionally priced_families.
    """
    fams = {fam: {"offered": 0, "priced": 0, "offered_not_priced": 0,
                  "not_offered": 0, "stage": FAMILY_STAGE[fam]}
            for fam in FAMILY_MARKETS}
    counts = []
    for fx in fixtures:
        counts.append(len(fx.get("markets_offered") or []))
        cov = fixture_coverage(fx.get("markets_offered"),
                               fx.get("evaluated_families"),
                               fx.get("priced_families"))
        for fam, c in cov.items():
            row = fams[fam]
            row["offered"] += 1 if c["offered"] else 0
            row["priced"] += 1 if c["priced"] else 0
            row["offered_not_priced"] += 1 if c["status"] == "not priced" else 0
            row["not_offered"] += 1 if c["status"] == "not offered" else 0
    # F-327: selectable = priced AND register stage selectable;
    # register summary over every offered name (denominator published).
    all_names = []
    for fx in fixtures:
        all_names.extend(fx.get("markets_offered") or [])
    reg = register_summary(all_names) if register_summary else None
    for fam, row in fams.items():
        stage = None
        if classify_market:
            names = FAMILY_MARKETS.get(fam) or []
            if names:
                stage = classify_market(names[0])["stage"]
        row["register_stage"] = stage
        row["selectable"] = row["priced"] if stage == "selectable" else 0
        row["shadow_priced"] = row["priced"] if stage == "shadow" else 0
    return {"fixtures": len(fixtures),
            "median_markets_offered": (statistics.median(counts)
                                       if counts else 0),
            "families": fams, "register": reg}


def render_coverage_table(board):
    """Markdown table: offered vs priced vs not-priced per family."""
    n = board["fixtures"]
    lines = [
        "Pricing coverage — %d fixtures, median %s markets offered, "
        "%d families evaluated" % (n, board["median_markets_offered"],
                                   len(board["families"])),
        "",
        "| family | stage | offered | priced | selectable | offered, not priced | not offered |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for fam in sorted(board["families"],
                      key=lambda f: -board["families"][f]["offered_not_priced"]):
        r = board["families"][fam]
        lines.append("| %s | %s | %d/%d | %d/%d | %d | %d |"
                     % (fam, r["stage"], r["offered"], n, r["priced"], n,
                        r["offered_not_priced"], r["not_offered"]))
    return "\n".join(lines)


def _load_run(run_dir):
    with open(os.path.join(run_dir, "verdicts.json")) as f:
        verdicts = json.load(f)["verdicts"]
    with open(os.path.join(run_dir, "events.json")) as f:
        events = {e["eventId"]: e for e in json.load(f)}
    fixtures = []
    for v in verdicts:
        ev = events.get(v["eventId"]) or {}
        markets = (ev.get("odds") or {}).get("markets") or []
        fixtures.append({
            "markets_offered": [m.get("name") for m in markets
                                if m.get("status") == 0],
            "evaluated_families": v.get("evaluated_families") or {},
        })
    return fixtures


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: market_coverage.py <run-dir>")
    print(render_coverage_table(board_coverage(_load_run(sys.argv[1]))))



def corners_reason_split(fixtures):
    """F-337 board-face corners reason split with counts.

    fixtures: dicts with markets_offered, evaluated_families and
    optionally corners_rates_present (bool) / selected_family.
    Buckets sum to len(fixtures): not_offered / offered_no_rates /
    offered_rates_not_priced / offered_priced_not_selected /
    offered_priced_selected. The 12 Dec disease -- offered on 123,
    priced on 2, reason text claiming "no corner data/market" --
    is visible as offered_no_rates/offered_rates_not_priced counts
    instead of one false blanket reason. When rates presence is not
    supplied it is inferred from the driver record: priced implies
    rates; a "no corner data" reason records no-rates."""
    buckets = {"not_offered": 0, "offered_no_rates": 0,
               "offered_rates_not_priced": 0,
               "offered_priced_not_selected": 0,
               "offered_priced_selected": 0}
    for fx in fixtures or []:
        names = fx.get("markets_offered") or []
        offered = any(n in set(names) for n in FAMILY_MARKETS["corners"])
        info = (fx.get("evaluated_families") or {}).get("corners") or {}
        priced = _family_priced(info)
        if not offered and not priced:
            buckets["not_offered"] += 1
            continue
        if priced:
            selected = bool(info.get("selected")) or fx.get("selected_family") == "corners"
            buckets["offered_priced_selected" if selected else "offered_priced_not_selected"] += 1
            continue
        rates = fx.get("corners_rates_present")
        if rates is None:
            reason = (info.get("reason") or "").lower()
            rates = "no corner data" not in reason
        buckets["offered_rates_not_priced" if rates else "offered_no_rates"] += 1
    return buckets


def corners_coverage_table(fixtures_markets):
    """F-328 board-face table: corner markets offered per fixture count,
    so "only team Over 3.5" is visible same-day. fixtures_markets is a
    list of iterables of offered market names."""
    from collections import Counter
    offered = Counter()
    with_corners = 0
    fixture_dicts = [f for f in (fixtures_markets or []) if isinstance(f, dict)]
    name_lists = [(f.get("markets_offered") if isinstance(f, dict) else f) for f in (fixtures_markets or [])]
    for names in name_lists:
        corner = {n for n in (names or []) if n and "corner" in n.lower()}
        if corner:
            with_corners += 1
        offered.update(corner)
    n = len(fixtures_markets or [])
    lines = ["Corners coverage — offered on %d/%d fixtures; new markets "
             "shadow-priced record-only until NB proof passes (F-328)"
             % (with_corners, n), "",
             "| corner market | fixtures offering |", "|---|---:|"]
    for name, count in offered.most_common():
        lines.append("| %s | %d/%d |" % (name, count, n))
    if not offered:
        lines.append("| (none offered) | 0/%d |" % n)
    if fixture_dicts:
        split = corners_reason_split(fixture_dicts)
        lines += ["", "Corners reason split (F-337): not-offered %d, offered-no-rates %d, offered-rates-not-priced %d, offered-priced-not-selected %d, offered-priced-selected %d (of %d fixtures)" % (split["not_offered"], split["offered_no_rates"], split["offered_rates_not_priced"], split["offered_priced_not_selected"], split["offered_priced_selected"], len(fixture_dicts))]
    return "\n".join(lines)
