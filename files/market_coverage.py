"""Pricing coverage per family (Batch C, F-312).

Catalogue coverage is not pricing coverage: a fixture can offer a
median of ~89 markets while whole families score zero on every fixture
(11 Dec 2026 audit: anytime goalscorer / cards / clean sheet priced
0/172, corners 23/172). A family that cannot be priced must say
"not priced" -- never zero-score silence.

This module is the published structure: for each of the 24 families
in FAMILY_MARKETS (the verdict evaluated_families keys plus
double_chance_total, priced into result_and_totals, and win_to_nil,
split out of clean_sheet so its funnel proves on its own), per
fixture and
per board, the candidate-coverage funnel

    offered -> priced -> candidate -> selectable

- offered:    the book offered >=1 market name in the family.
- priced:     the engine priced the family (a best_line recorded, a
              positive combined_score, or an explicit priced_families
              override from a candidate builder).
- candidate:  a concrete candidate line exists (non-empty best_line,
              selected, a candidate_families input, the
              priced_families override, whose contract is "a candidate
              was built, selectable or not", or, in a partial stage
              family only, the selected leg itself when its market
              belongs to the stamped family).
- selectable: candidate AND allowed to ship. Register-selectable
              families ship subject to the normal gates; shadow
              families are priced/recorded for proof and never ship,
              with one explicit exception: corners NB total/team Over
              lines are selectable-path (F-313) while every other
              corner market is shadow record-only (F-328), so a
              corners candidate is selectable only when its line is
              one of CORNERS_SELECTABLE_MARKETS.

Two stage axes, both explicit per family, never conflated:
FAMILY_STAGE is the price stage (priced / partial / not priced);
FAMILY_REGISTER_STAGE is the register stage (selectable / shadow /
record_only, mirroring market_register.py). PRICED_FAMILIES,
PARTIAL_PRICED_FAMILIES, NOT_PRICED_FAMILIES, SELECTABLE_FAMILIES,
SHADOW_FAMILIES and RECORD_ONLY_FAMILIES name the sets; a family
that is not priced is record_only, and a shadow family must have a
pricing path. No unproven family ships picks because it appears
here -- staging is a label, not a licence.

Contradictions FAIL, never PASS with false evidence:
validate_coverage_ledger() re-checks any board ledger (funnel
monotonicity, arithmetic, stage rules), board_coverage() collects
per-fixture contradictions (priced/candidate in a not-priced family,
a selected family with no candidate, a selected shadow family with
no selectable path), and checklist_coverage_check() returns
("FAIL", evidence) when a checklist claim such as "every offered
family priced" contradicts the ledger -- the an-checklist PASS that
only checked evaluated_families key presence while its evidence
claimed pricing. Offered-not-priced on its own is honest coverage,
labelled per family; it fails only when a claim denies it.

CLI (read-only dry-run over a recorded run folder):
    python3 market_coverage.py <run-dir> [--check]
reads verdicts.json + events.json and prints the board table;
--check also prints the checklist verdict and exits 1 on FAIL.
"""

import json
import os
import statistics
import sys

__all__ = [
    "FAMILY_MARKETS", "FAMILY_STAGE", "FAMILY_REGISTER_STAGE",
    "PRICED_FAMILIES", "PARTIAL_PRICED_FAMILIES", "NOT_PRICED_FAMILIES",
    "SELECTABLE_FAMILIES", "SHADOW_FAMILIES", "RECORD_ONLY_FAMILIES",
    "SELECTABLE_PATH_FAMILIES", "CORNERS_SELECTABLE_MARKETS",
    "fixture_coverage", "board_coverage", "render_coverage_table",
    "validate_coverage_ledger", "checklist_coverage_check",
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
                    "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
                    "Away Or Any Clean Sheet", "1st Half - Home Clean Sheet",
                    "1st Half - Away Clean Sheet",
                    "2nd Half - Home Clean Sheet",
                    "2nd Half - Away Clean Sheet"],
    # Own row since lane 4420: the register always classified these
    # win_to_nil, selectable; folded into clean_sheet the funnel
    # could not prove the family on its own.
    "win_to_nil": ["Home Team Win To Nil", "Away Team Win To Nil",
                   "HT Home to Win to Nil Yes/No",
                   "HT Away to Win to Nil Yes/No",
                   "2nd Half Home to Win to Nil Y/N",
                   "2nd Half Away to Win to Nil Y/N"],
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
    # Priced into result_and_totals candidates; no evaluated record
    # of its own (live 13 Dec: offered 210/625, priced 0/625 here).
    "double_chance_total": "partial",
    "to_qualify": "partial",
    "corners": "partial",        # NB Over lines selectable-path (F-313); all markets shadow-priced record-only (F-328)
    "team_totals": "partial",    # some half/team variants unpriced
    "asian_handicap": "partial", "handicap_3way": "partial",
    "asian_totals": "partial",   # distinct market rarely offered
    "shots_on_target": "partial",
    "clean_sheet": "partial",    # Yes side only priced (No never built)
    "win_to_nil": "partial",     # Yes side only priced (No never built)
    "anytime_goalscorer": "not priced",   # no player-level model
    "cards_shots_fouls_offsides": "not priced",  # cut family (F-226)
}

# Register stage per family (market_register.py stages), explicit --
# never derived from the family's first market name, which misfiles
# mixed families: cards_shots_fouls_offsides contains Shots names
# (shadow in the register) but is the cut record_only family (F-226);
# clean_sheet and win_to_nil are separate rows, both selectable
# (Peter 16 Dec 2026, split lane 4420);
# double_chance_total classifies into result_and_totals (selectable);
# asian_handicap shares the book name "Handicap" with handicap_3way.
FAMILY_REGISTER_STAGE = {
    "1x2": "selectable", "double_chance": "selectable",
    "draw_no_bet": "selectable", "asian_handicap": "selectable",
    "handicap_3way": "selectable", "totals": "selectable",
    "asian_totals": "selectable", "team_totals": "selectable",
    "btts": "selectable", "both_halves": "selectable",
    "halves": "selectable", "second_half_goals": "selectable",
    "result_and_totals": "selectable", "goal_bounds": "selectable",
    "excluded_number_of_goals": "selectable",
    "to_qualify": "selectable", "draw_or_btts": "selectable",
    "double_chance_total": "selectable",
    "corners": "shadow",        # extended types record-only (F-328)
    "clean_sheet": "selectable",  # grid-priced, on 16 Dec 2026
    "win_to_nil": "selectable",   # grid joint, on 16 Dec 2026
    "shots_on_target": "shadow",  # partial basis, proof pending
    "anytime_goalscorer": "record_only",      # explicit non-goal
    "cards_shots_fouls_offsides": "record_only",  # cut family (F-226)
}

# The two axes as named sets. Price axis partitions FAMILY_MARKETS;
# register axis partitions it too; not-priced == record_only today,
# and shadow families are exactly the priced-but-never-ship set.
PRICED_FAMILIES = frozenset(
    f for f, s in FAMILY_STAGE.items() if s == "priced")
PARTIAL_PRICED_FAMILIES = frozenset(
    f for f, s in FAMILY_STAGE.items() if s == "partial")
NOT_PRICED_FAMILIES = frozenset(
    f for f, s in FAMILY_STAGE.items() if s == "not priced")
SELECTABLE_FAMILIES = frozenset(
    f for f, s in FAMILY_REGISTER_STAGE.items() if s == "selectable")
SHADOW_FAMILIES = frozenset(
    f for f, s in FAMILY_REGISTER_STAGE.items() if s == "shadow")
RECORD_ONLY_FAMILIES = frozenset(
    f for f, s in FAMILY_REGISTER_STAGE.items() if s == "record_only")

# Shadow families with a named selectable path. Corners only: NB
# total/team Over lines ship (F-313); every other corner market is
# shadow-priced record-only until the NB proof passes (F-328). A
# corners candidate whose line is not one of these markets -- or
# whose line is unknown -- is shadow-only, never selectable.
SELECTABLE_PATH_FAMILIES = frozenset({"corners"})
CORNERS_SELECTABLE_MARKETS = frozenset({
    "Corners - Over/Under", "Home Team Total Corners",
    "Away Team Total Corners"})


def _family_priced(info):
    if not isinstance(info, dict):
        return False
    if info.get("best_line"):
        return True
    return (info.get("combined_score") or 0) > 0


def _family_candidate(info):
    """A concrete candidate line exists for this family: a non-empty
    best_line, or the family is the selected pick. A recorded score
    alone is priced, not a candidate -- nothing can ship from it."""
    if not isinstance(info, dict):
        return False
    return bool(info.get("best_line")) or bool(info.get("selected"))


def _selectable(fam, candidate, info, selected_market=None):
    """Candidate AND allowed to ship. Register-selectable families
    ship subject to the normal gates; shadow families never ship,
    except the corners NB Over path, and then only when the
    candidate line is one of CORNERS_SELECTABLE_MARKETS."""
    if not candidate:
        return False
    stage = FAMILY_REGISTER_STAGE[fam]
    if stage == "selectable":
        return True
    if fam in SELECTABLE_PATH_FAMILIES:
        line = (info or {}).get("best_line") or {}
        market = line.get("market") or selected_market
        return market in CORNERS_SELECTABLE_MARKETS
    return False


def fixture_coverage(markets_offered, evaluated_families,
                     priced_families=None, candidate_families=None,
                     selected_family=None, selected_market=None):
    """Per-family funnel for one fixture: offered / priced /
    candidate / selectable, plus shadow_priced and both stages.

    markets_offered: iterable of book market names offered.
    evaluated_families: the verdict's evaluated_families dict.
    priced_families: optional set overriding the priced test (e.g. a
    dry-run candidate builder's families) -- priced means a candidate
    was built, selectable or not, so it also sets candidate.
    candidate_families: optional set of families with a candidate
    record (implies priced).
    """
    offered_names = set(markets_offered or [])
    evaluated = evaluated_families or {}
    cov = {}
    for fam, names in FAMILY_MARKETS.items():
        offered = any(n in offered_names for n in names)
        info = evaluated.get(fam)
        if priced_families is not None:
            priced = fam in priced_families
            candidate = priced
        else:
            priced = _family_priced(info)
            candidate = _family_candidate(info)
        if candidate_families is not None and fam in candidate_families:
            candidate = True
            priced = True
        if (fam == selected_family
                and FAMILY_STAGE[fam] == "partial"
                and selected_market in FAMILY_MARKETS[fam]):
            # In a partial stage family only some lines are priced,
            # so the evaluated record can carry no best_line for the
            # leg the Arbiter chose from the other engine, and that
            # selected leg itself is the concrete candidate line
            # (24 Dec 2026: a selected Handicap leg read as
            # asian_handicap selected with no candidate). A leg
            # whose market is not in the stamped family stays a
            # contradiction: that stamp is wrong, not missing. A
            # fully priced family gets no such credit: its pricing
            # path covers the whole family, so a family scored with
            # no best_line and no selected mark is a contradiction
            # the selection stamp must not paper over (totals scored
            # with no line recorded, selected as Over/Under).
            candidate = True
            priced = True
        if candidate:
            priced = True
        selectable = _selectable(
            fam, candidate, info,
            selected_market if fam == selected_family else None)
        register_stage = FAMILY_REGISTER_STAGE[fam]
        if priced:
            status, label = "priced", "priced"
        elif offered:
            status = "not priced"
            label = ("not priced \u2014 offered by the book, no priced line "
                     "(price stage: %s, register stage: %s)"
                     % (FAMILY_STAGE[fam], register_stage))
        else:
            status, label = "not offered", "not offered by the book"
        cov[fam] = {"offered": offered, "priced": priced,
                    "candidate": candidate, "selectable": selectable,
                    "shadow_priced": bool(
                        priced and register_stage == "shadow"),
                    "status": status, "label": label,
                    "stage": FAMILY_STAGE[fam],
                    "register_stage": register_stage}
    return cov


def _fixture_contradictions(fx, cov):
    """Per-fixture ledger contradictions: claims the funnel or the
    stages cannot both be true. Offered-not-priced is not one -- it
    is honest, labelled coverage."""
    out = []
    for fam, c in cov.items():
        if c["priced"] and fam in NOT_PRICED_FAMILIES:
            out.append(
                "%s priced/candidate but price stage is 'not priced' "
                "and register stage record_only -- no pricing model "
                "exists for this family" % fam)
        if c["selectable"] and not c["candidate"]:
            out.append("%s selectable without a candidate" % fam)
    selected = fx.get("selected_family")
    if selected:
        c = cov.get(selected)
        if c is None:
            out.append("selected family %r is not in the coverage "
                       "register" % selected)
        elif not c["candidate"]:
            out.append(
                "%s selected but no candidate line recorded for the "
                "family (best_line/selected missing)" % selected)
        elif not c["selectable"]:
            out.append(
                "%s selected but register stage is %s with no "
                "selectable path for its line -- shadow/record-only "
                "families never ship" % (selected, c["register_stage"]))
    return out


def board_coverage(fixtures):
    """Aggregate candidate-coverage ledger over a board.

    fixtures: list of dicts with markets_offered (names),
    evaluated_families, and optionally priced_families,
    candidate_families, selected_family.
    Returns per-family funnel counts, the register summary over every
    offered name (denominator published), contradictions, and the
    checklist verdict: FAIL when any contradiction exists.
    """
    fams = {fam: {"offered": 0, "priced": 0, "candidate": 0,
                  "selectable": 0, "shadow_priced": 0,
                  "offered_not_priced": 0, "not_offered": 0,
                  "stage": FAMILY_STAGE[fam],
                  "register_stage": FAMILY_REGISTER_STAGE[fam]}
            for fam in FAMILY_MARKETS}
    counts = []
    contradictions = []
    for fx in fixtures:
        counts.append(len(fx.get("markets_offered") or []))
        cov = fixture_coverage(fx.get("markets_offered"),
                               fx.get("evaluated_families"),
                               fx.get("priced_families"),
                               fx.get("candidate_families"),
                               fx.get("selected_family"),
                               fx.get("selected_market"))
        contradictions.extend(_fixture_contradictions(fx, cov))
        for fam, c in cov.items():
            row = fams[fam]
            row["offered"] += 1 if c["offered"] else 0
            row["priced"] += 1 if c["priced"] else 0
            row["candidate"] += 1 if c["candidate"] else 0
            row["selectable"] += 1 if c["selectable"] else 0
            row["shadow_priced"] += 1 if c["shadow_priced"] else 0
            row["offered_not_priced"] += 1 if c["status"] == "not priced" else 0
            # not_offered counts fixtures where the book did not
            # offer the family, priced or not, so offered +
            # not_offered == fixtures even when a priced line's
            # market name is missing from the offered register.
            row["not_offered"] += 0 if c["offered"] else 1
    all_names = []
    for fx in fixtures:
        all_names.extend(fx.get("markets_offered") or [])
    reg = register_summary(all_names) if register_summary else None
    board = {"fixtures": len(fixtures),
             "median_markets_offered": (statistics.median(counts)
                                        if counts else 0),
             "families": fams, "register": reg,
             "contradictions": contradictions}
    contradictions.extend(validate_coverage_ledger(board))
    # De-duplicate, keep order: the same contradiction on many
    # fixtures is one board-level failure, named once.
    board["contradictions"] = list(dict.fromkeys(contradictions))
    board["checklist"] = _checklist_verdict(board)
    return board


def _checklist_verdict(board):
    problems = board.get("contradictions") or []
    if problems:
        return {"status": "FAIL",
                "evidence": "candidate-coverage contradictions: "
                            + "; ".join(problems[:5])}
    return {"status": "PASS",
            "evidence": "offered->priced->candidate->selectable ledger "
                        "consistent on %d fixtures; shadow families "
                        "%s priced record-only, not-priced families "
                        "%s labelled"
                        % (board.get("fixtures", 0),
                           sorted(SHADOW_FAMILIES),
                           sorted(NOT_PRICED_FAMILIES))}


def validate_coverage_ledger(board):
    """Re-check a board ledger dict for contradictions, independent
    of how it was built: funnel monotonicity (selectable <= candidate
    <= priced), arithmetic (offered = priced-offered +
    offered_not_priced is checked as offered_not_priced <= offered
    and offered + not_offered == fixtures), stage rules (no
    selectable in shadow/record-only except the corners path, no
    priced in not-priced families, shadow_priced only in shadow
    families), and stage labels matching the explicit register."""
    problems = []
    n = board.get("fixtures") or 0
    for fam, row in (board.get("families") or {}).items():
        if fam not in FAMILY_MARKETS:
            problems.append("%s is not in the coverage register" % fam)
            continue
        if row.get("stage") != FAMILY_STAGE[fam]:
            problems.append(
                "%s price stage %r contradicts register %r"
                % (fam, row.get("stage"), FAMILY_STAGE[fam]))
        if row.get("register_stage") != FAMILY_REGISTER_STAGE[fam]:
            problems.append(
                "%s register stage %r contradicts register %r"
                % (fam, row.get("register_stage"),
                   FAMILY_REGISTER_STAGE[fam]))
        for key in ("offered", "priced", "candidate", "selectable",
                    "shadow_priced", "offered_not_priced", "not_offered"):
            v = row.get(key) or 0
            if v < 0 or v > n:
                problems.append("%s %s=%d outside 0..%d fixtures"
                                % (fam, key, v, n))
        if (row.get("selectable") or 0) > (row.get("candidate") or 0):
            problems.append(
                "%s selectable %d > candidate %d -- funnel broken"
                % (fam, row["selectable"], row["candidate"]))
        if (row.get("candidate") or 0) > (row.get("priced") or 0):
            problems.append(
                "%s candidate %d > priced %d -- funnel broken"
                % (fam, row["candidate"], row["priced"]))
        if (row.get("offered") or 0) + (row.get("not_offered") or 0) != n:
            problems.append(
                "%s offered %d + not_offered %d != %d fixtures"
                % (fam, row.get("offered") or 0,
                   row.get("not_offered") or 0, n))
        if (row.get("offered_not_priced") or 0) > (row.get("offered") or 0):
            problems.append(
                "%s offered_not_priced %d > offered %d"
                % (fam, row["offered_not_priced"], row["offered"]))
        if fam in NOT_PRICED_FAMILIES and (row.get("priced") or 0):
            problems.append(
                "%s priced on %d fixtures but price stage is "
                "'not priced' / record_only" % (fam, row["priced"]))
        if (row.get("selectable") or 0) and \
                FAMILY_REGISTER_STAGE[fam] != "selectable" and \
                fam not in SELECTABLE_PATH_FAMILIES:
            problems.append(
                "%s selectable on %d fixtures but register stage is "
                "%s -- shadow/record-only families never ship"
                % (fam, row["selectable"], FAMILY_REGISTER_STAGE[fam]))
        if (row.get("shadow_priced") or 0) and fam not in SHADOW_FAMILIES:
            problems.append(
                "%s shadow_priced on %d fixtures but register stage "
                "is %s, not shadow"
                % (fam, row["shadow_priced"],
                   FAMILY_REGISTER_STAGE[fam]))
    return problems


def checklist_coverage_check(fixtures, claimed=None):
    """Checklist-ready verdict: (status, evidence).

    FAIL on any ledger contradiction. When `claimed` carries the
    checklist item's evidence claim, the claim is verified against
    the ledger: "every offered family priced" FAILs when any family
    was offered-not-priced on any fixture, naming the families --
    a PASS may not claim pricing the ledger does not show. Without
    a claim, offered-not-priced is honest labelled coverage (PASS),
    because not-priced/shadow families are explicit non-goals, not
    silent gaps."""
    board = board_coverage(fixtures)
    problems = list(board["contradictions"])
    if claimed and "every offered family priced" in claimed:
        gaps = sorted(fam for fam, row in board["families"].items()
                      if row["offered_not_priced"])
        if gaps:
            problems.append(
                "checklist claim %r contradicts the ledger: "
                "offered-not-priced families %s"
                % (claimed, ", ".join(
                    "%s (%d/%d)" % (f, board["families"][f]
                                    ["offered_not_priced"],
                                    board["fixtures"]) for f in gaps)))
    if problems:
        return "FAIL", "; ".join(problems[:5])
    return "PASS", board["checklist"]["evidence"]


def render_coverage_table(board):
    """Markdown ledger: offered -> priced -> candidate -> selectable
    per family, both stages explicit, shadow-priced counted."""
    n = board["fixtures"]
    lines = [
        "Candidate coverage \u2014 %d fixtures, median %s markets "
        "offered, %d families; funnel offered->priced->candidate->"
        "selectable; shadow families %s priced record-only "
        "(corners NB Over lines selectable-path); not-priced "
        "families %s labelled, never silent"
        % (n, board["median_markets_offered"], len(board["families"]),
           sorted(SHADOW_FAMILIES), sorted(NOT_PRICED_FAMILIES)),
        "",
        "| family | price stage | register stage | offered | priced "
        "| candidate | selectable | shadow-priced | offered, not "
        "priced | not offered |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for fam in sorted(board["families"],
                      key=lambda f: -board["families"][f]
                      ["offered_not_priced"]):
        r = board["families"][fam]
        lines.append(
            "| %s | %s | %s | %d/%d | %d/%d | %d/%d | %d/%d | %d/%d "
            "| %d | %d |"
            % (fam, r["stage"], r["register_stage"], r["offered"], n,
               r["priced"], n, r["candidate"], n, r["selectable"], n,
               r["shadow_priced"], n, r["offered_not_priced"],
               r["not_offered"]))
    if board.get("contradictions"):
        lines += ["", "CHECKLIST FAIL \u2014 candidate-coverage "
                  "contradictions: "
                  + "; ".join(board["contradictions"][:5])]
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
            "selected_family": (v.get("market_family")
                                if v.get("verdict") == "SELECTION"
                                else None),
            "selected_market": (v.get("market")
                                if v.get("verdict") == "SELECTION"
                                else None),
        })
    return fixtures


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--check"]
    if len(args) != 1:
        sys.exit("usage: market_coverage.py <run-dir> [--check]")
    fixtures = _load_run(args[0])
    board = board_coverage(fixtures)
    print(render_coverage_table(board))
    if "--check" in sys.argv[1:]:
        status, evidence = checklist_coverage_check(fixtures)
        print("checklist candidate-coverage: %s — %s"
              % (status, evidence))
        sys.exit(0 if status == "PASS" else 1)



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
