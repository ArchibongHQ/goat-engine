"""Plumbing that invokes imported Oracle slip builders verbatim.

Lane 212, 25 Dec 2026. Peter asked whether GOAT adopted Oracle slip
categories and populates them the way Oracle populates them. The
recorded answer was no: oracle_views.py mirrors the names over the
Arbiter pool by GOAT ranking, and oracle_native_plumbing.
run_native_pipeline has no production caller, so no board has ever
carried a native Oracle slip.

This module is the adoption seam, isolated until the board reflects
it. It imports the imported builders exactly as they sit in
oracle_imported/tools (hfpts_slips_stats, hfpts_slips_v6) and calls
them. It mirrors no population rule. Plumbing here does only what
plumbing may do:

- map Arbiter final verdicts into the chosen-leg shape the imported
  stats builders read, with provenance named on every leg. The
  mapped chance is the Arbiter final confidence, not the native
  stats story chance, because the native chosen population is not
  produced in the run folder today. That gap is named, never
  dressed as native stats evidence.
- enforce GOAT hard rules before any builder sees a leg: no Under,
  no both-teams-to-score No, Both Halves Under 1.5 Yes banned and
  No allowed, simulated fixtures out, Arbiter finals only.
- suppress an identical leg set under a second name, print
  repetition counts as a warning, and keep empty reasons verbatim
  from the imported builders.

GOAT surfaces beside the native layout stay GOAT surfaces: 3 odds
with the Free Trial code and Lottery Stats Best 40 are built by
slip_builder, because the native layout carries neither under
those names. Nothing here books, sends or ships a board.
"""
import math
import os
import re
import sys

FILES_DIR = os.path.dirname(os.path.abspath(__file__))
ORACLE_ROOT = os.path.join(FILES_DIR, "oracle_imported")
if ORACLE_ROOT not in sys.path:
    sys.path.insert(0, ORACLE_ROOT)

from tools import hfpts_slips_stats as _stats  # noqa: E402
from tools import hfpts_slips_v6 as _v6  # noqa: E402
from tools.hfpts_stats_story import (  # noqa: E402
    DEFAULT_BAND, DEFAULT_STATS, STORIES, in_band)
from market_register import is_simulated_fixture  # noqa: E402

# Display names as printed on the external Oracle board of
# 25 Dec 2026, beside the imported kind keys.
DISPLAY = {
    "STATS_BEST": "Stats Best 40",
    "STATS_BEST_TOP5": "Stats Best 40 (Top 5)",
    "STATS_BEST_TOP10": "Stats Best 40 (Top 10)",
    "STATS_GOALS": "Stats: Goals",
    "STATS_BTTS": "Both teams to score (BTTS)",
    "STATS_TEAM_GOALS": "Stats: Team goals",
    "STATS_RESULT_HANDICAP": "Stats: Result & handicap",
    "STATS_HALVES": "Stats: Halves",
    "STATS_CORRECT_SCORE": "Stats: Correct score",
    "STATS_CORNERS": "Stats: Corners",
    "STATS_CARDS": "Stats: Cards",
    "STATS_SHOTS": "Stats: Shots",
    "STATS_FOULS": "Stats: Fouls",
    "STATS_OFFSIDES": "Stats: Offsides",
    "STATS_PLAYER_SHOTS": "Stats: Player shots",
    "LADDER_OVER15": "Ladder: Over 1.5 goals",
    "LADDER_OVER25": "Ladder: Over 2.5 goals",
    "LADDER_WEH": "Ladder: Either team to win a half",
    "STATS_TOP20": "Top 20",
    "STATS_ODDS100": "100 odds target",
    "STATS_ODDS1000": "1,000 odds target",
    "MORNING_KO": "Morning kickoffs",
    "EVENING_KO": "Evening kickoffs",
    "NONSENIOR": "Women's, youth & reserve",
    "TOP39_PRICE_ONLY": "Top best 40 (price only)",
}

_FAMILY_TO_STORY = {
    "totals": "GOALS", "goals": "GOALS", "over_under": "GOALS",
    "goal_bounds": "GOALS",  # v6 THEMES GOALS_ONLY membership
    "btts": "BTTS", "both_teams_to_score": "BTTS",
    "team_goals": "TEAM_GOALS", "team_totals": "TEAM_GOALS",
    "double_chance": "RESULT_HANDICAP",
    "asian_handicap": "RESULT_HANDICAP",
    "handicap": "RESULT_HANDICAP", "1x2": "RESULT_HANDICAP",
    "result": "RESULT_HANDICAP", "draw_no_bet": "RESULT_HANDICAP",
    "clean_sheet": "RESULT_HANDICAP",
    "halves": "HALVES", "half": "HALVES",
    "correct_score": "CORRECT_SCORE", "multiscores": "CORRECT_SCORE", "corners": "CORNERS",
    "cards": "CARDS", "shots": "SHOTS",
    "shots_on_target": "SHOTS", "fouls": "FOULS",
    "offsides": "OFFSIDES", "player_shots": "PLAYER_SHOTS",
}


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        # A huge integer is corrupt data, not a crash: it reads
        # as no number and the final is excluded by name.
        return None
    return number if math.isfinite(number) else None



def _norm(value):
    """Lowercase token form. Punctuation is a separator, never
    part of a direction word, so "No (NG)", "No." and
    "NG - No" judge as the same tokens as "No" and "NG".
    A decimal line such as 1.5 keeps its dot."""
    text = re.sub(r"[^a-z0-9.]+", " ",
                   str(value or "").strip().lower())
    return " ".join(token.strip(".") for token in text.split()
                    if token.strip("."))


def banned_direction(market, outcome, specifier=""):
    """GOAT hard rules judged on market, outcome and specifier.

    Punctuation variants judge by token set, lane 361: a banned
    direction does not become lawful by adding brackets, a full
    stop or a dash. The one named exception is scoped first:
    Both Halves Under 1.5 No is lawful, Yes is banned, in any
    punctuation. Every other Under direction, both-teams-to-
    score No in any spelling, exact zero goals, Correct Score
    0:0 and Win Either Half No are banned. The market name
    alone never bans a lawful Over direction.
    """
    market_n = _norm(market)
    outcome_n = _norm(outcome)
    spec_n = _norm(specifier)
    text = " ".join(x for x in (market_n, outcome_n, spec_n) if x)
    outcome_tokens = outcome_n.split()
    outcome_set = set(outcome_tokens)
    # Separator spellings of a two-letter code judge as the
    # code: "N/G" and "N G" are NG, "G/G" is GG (lane 393).
    if outcome_tokens and all(len(t) == 1 for t in outcome_tokens):
        outcome_set.add("".join(outcome_tokens))
    if "both halves under" in market_n:
        line_15 = "1.5" in text.split() or (
            "x 5" in market_n and "1.5" in spec_n.split())
        if line_15:
            return "yes" in outcome_set
        return "yes" in outcome_set
    if "under" in outcome_set or "under" in spec_n.split():
        return True
    market_tokens = set(market_n.split())
    # An Under proposition affirmed by Yes is Under direction
    # however the market is named, for example market
    # "Under 2.5 Goals" outcome Yes. The No complement is
    # the Over side and stays lawful, as does the Over side
    # of a market naming both Over and Under.
    if "under" in market_tokens and "over" not in market_tokens \
            and "yes" in outcome_set:
        return True
    btts_market = (
        {"both", "teams", "score"} <= market_tokens
        or "btts" in market_tokens
        or {"gg", "ng"} <= market_tokens
        or market_n in ("gg", "ng"))
    if btts_market and outcome_set & {"no", "ng"}:
        return True
    if outcome_tokens in (["no", "goal"], ["no", "goals"],
                          ["0", "goals"], ["zero", "goals"]):
        return True
    # Correct Score exact zero, annotated spellings included:
    # "0:0 draw", "Nil-Nil (no goals)" and "00:00" are exact
    # zero only (lane 425). A "0:0 or 1:1" combo names another
    # score beside zero and stays lawful.
    if {"correct", "score"} <= market_tokens \
            and len(outcome_tokens) >= 2 \
            and (outcome_tokens[:2] == ["nil", "nil"] or all(
                token.isdigit() and int(token) == 0
                for token in outcome_tokens[:2])) \
            and all(token in ("draw", "no", "goal", "goals")
                    for token in outcome_tokens[2:]):
        return True
    if "either half" in market_n and "no" in outcome_set:
        return True
    return False


def _confidence_fraction(v):
    """(fraction, problem). Units are never guessed.

    GOAT verdict confidence is percent. A value at or below one
    is accepted only when the record names fraction units, and
    a percent value must sit above one and at or below 100.
    """
    raw = _num(v.get("confidence_calibrated"))
    if raw is None:
        raw = _num(v.get("confidence"))
    if raw is None:
        return None, "unpriced or no confidence"
    unit_raw = str(v.get("confidence_unit")
                   or v.get("confidence_units") or "").strip().lower()
    unit = "%" if unit_raw == "%" else _norm(unit_raw)
    if unit in ("fraction", "probability", "proportion"):
        if 0.0 < raw <= 1.0:
            return raw, None
        return None, "confidence units fraction but value %r" % raw
    if unit in ("percent", "percentage", "%"):
        if 1.0 < raw <= 100.0:
            return raw / 100.0, None
        return None, "confidence units percent but value %r" % raw
    if unit:
        return None, "confidence units %r are not recognised" % unit
    if 1.0 < raw <= 100.0:
        return raw / 100.0, None
    return None, ("confidence units unproven for value %r; percent "
                  "records carry values above 1, fraction records "
                  "must name confidence_unit fraction" % raw)


def _push_fraction(v):
    """(fraction, problem). Producer p_push is a fraction.

    Absent means no push leg recorded and reads zero. A named
    percent unit follows the confidence unit rule: above one
    and at or below 100, divided by 100. Without a unit, a
    value above one is ambiguous and never guessed as percent.
    """
    if "p_push" not in v or v.get("p_push") is None:
        return 0.0, None
    raw = _num(v.get("p_push"))
    if raw is None:
        return None, "p_push is not a finite number"
    unit_raw = str(v.get("p_push_unit")
                   or v.get("p_push_units") or "").strip().lower()
    unit = "%" if unit_raw == "%" else _norm(unit_raw)
    if unit in ("percent", "percentage", "%"):
        if 1.0 < raw <= 100.0:
            return raw / 100.0, None
        return None, "p_push units percent but value %r" % raw
    if unit and unit not in ("fraction", "probability", "proportion"):
        return None, "p_push units %r are not recognised" % unit
    if 0.0 <= raw <= 1.0:
        return raw, None
    return None, ("p_push %r outside fraction range 0 to 1; "
                  "percent records must name p_push_unit percent"
                  % raw)


def chosen_from_arbiter_finals(verdicts):
    """Map Arbiter finals to the imported chosen-leg shape.

    Returns (chosen, excluded) where excluded names every final
    kept out and why. Chance, data tier and story strength
    provenance are stamped, never implied native. Unknown data
    tier ranks worst, never best. Missing played counts stay
    missing, so the imported min-played rule can refuse them.
    """
    chosen, excluded = [], []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        name = "%s v %s" % (v.get("home"), v.get("away"))
        if not v.get("arbiter_final"):
            excluded.append({"fixture": name,
                             "reason": "not an Arbiter final"})
            continue
        if is_simulated_fixture(v):
            excluded.append({
                "fixture": name,
                "reason": "simulated fixture banned "
                          "(srl_simulated); simulated fixtures "
                          "are never analysed, slipped or booked"})
            continue
        event_id = v.get("eventId") or v.get("event_id")
        if not str(event_id or "").strip():
            excluded.append({
                "fixture": name,
                "reason": "missing eventId; fixture identity is "
                          "unproven and never collapsed to None"})
            continue
        book = v.get("bookAs")
        if not isinstance(book, dict):
            # A non-record bookAs is absent, never a crash: the
            # verdict market and outcome fields stand instead.
            book = {}
        market = book.get("market_name") or v.get("market")
        outcome = book.get("selection_desc") or v.get("outcome")
        specifier = book.get("specifier") or v.get("specifier") or ""
        if banned_direction(market, outcome, specifier):
            excluded.append({"fixture": name,
                             "reason": "banned direction %s %s, "
                                       "pivot owed upstream"
                                       % (market, outcome)})
            continue
        odds = _num(v.get("odds"))
        chance, problem = _confidence_fraction(v)
        if odds is None or odds <= 1.0 or chance is None:
            excluded.append({"fixture": name,
                             "reason": problem if odds is not None
                             and odds > 1.0 else
                             "unpriced or no confidence"})
            continue
        fam = str(v.get("family") or v.get("market_family")
                  or "").lower()
        if not fam:
            fam = str(market or "").lower().replace(" ", "_")
        level = str(v.get("level") or "").strip()
        if not level:
            excluded.append({
                "fixture": name,
                "reason": "level unproven; seniority is never "
                          "assumed for the native pool"})
            continue
        story = _FAMILY_TO_STORY.get(fam)
        if story is None:
            excluded.append({"fixture": name,
                             "reason": "family %r has no story "
                                       "mapping, named not guessed"
                                       % fam})
            continue
        chance = min(0.99, max(0.01, chance))
        push, push_problem = _push_fraction(v)
        if push is None:
            excluded.append({"fixture": name,
                             "reason": push_problem})
            continue
        tier_raw = v.get("data_tier")
        if isinstance(tier_raw, bool) or tier_raw not in (0, 1, 2):
            tier, tier_why = 2, (
                "unknown data tier ranked worst (2), never best")
        else:
            tier, tier_why = int(tier_raw), "recorded data tier"
        strength = _num(v.get("story_strength"))
        played = v.get("played_min")
        if played is None:
            played = v.get("min_played")
        # A fractional played count is unproven, never truncated
        # down to a passing integer (lane 361).
        if isinstance(played, bool):
            played = None
        elif isinstance(played, int):
            pass
        elif isinstance(played, float) and played.is_integer():
            played = int(played)
        else:
            played = None
        chosen.append({
            "eventId": str(event_id),
            "fixture": name,
            "key": "%s|%s|%s" % (market, specifier, outcome),
            "home": v.get("home"), "away": v.get("away"),
            "league": v.get("league"), "ko": v.get("kickoff_wat"),
            "odds": odds, "mid": str(v.get("market_id") or ""),
            "story": story, "p_stats": chance,
            "p_stats_win": chance, "p_stats_push": push,
            "p_fair": None, "delta_p": None,
            "data_tier": tier, "data_tier_provenance": tier_why,
            "story_strength": strength,
            "story_strength_provenance": (
                "recorded" if strength is not None else
                "absent; ranking falls back to mapped chance, "
                "never invented story strength"),
            "played_min": played,
            "senior": _norm(level) == "senior",
            "thin": bool(v.get("thin_data")),
            "book_as": {"market_name": market,
                        "specifier": specifier,
                        "selection_desc": outcome},
            "chance_provenance": "arbiter_final_confidence_mapped, "
                                 "not native stats story chance",
        })
    return chosen, excluded


def _entry(kind, legs, reason, booked=True, population=None):
    combined = 1.0
    for leg in legs:
        combined *= float(leg["odds"])
    return {
        "category": kind,
        "name": DISPLAY.get(kind, kind),
        "legs": legs,
        "combined_odds": round(combined, 4) if legs else None,
        "empty_reason": reason or None,
        "booked_surface": bool(booked and legs),
        "population": population or
        "imported Oracle builder invoked verbatim",
        "repetition_warning": None,
    }


def _pool_exclusion_records(senior, cfg, band):
    """Senior finals the imported guards keep out, by identity.

    Each record carries eventId plus booking key beside the
    printed line, so attribution in the held artefact follows
    the final identity and never the fixture label alone:
    two events can share one label with different reasons
    (lane 393)."""
    out = []
    need = cfg.get("min_played")
    need = DEFAULT_STATS["min_played"] if need is None else int(need)
    for c in senior:
        reasons = []
        if c.get("thin"):
            reasons.append("thin data")
        if not in_band(c, band):
            reasons.append("odds %s outside imported band %s to %s"
                           % (c.get("odds"), band.get("leg_odds_min"),
                              band.get("leg_odds_max")))
        played = c.get("played_min")
        if need > 0 and (played is None or played < need):
            reasons.append(
                "played_min %s below imported min_played %d"
                % ("unknown" if played is None else played, need))
        if reasons:
            fixture = c.get("fixture") or c.get("eventId")
            out.append({
                "eventId": c.get("eventId"),
                "key": c.get("key"),
                "fixture": fixture,
                "reason": "; ".join(reasons),
                "line": "%s: %s" % (fixture, "; ".join(reasons)),
            })
    return out


def _pool_exclusions(senior, cfg, band):
    """Printed pool exclusion lines, identity records beside."""
    return [r["line"]
            for r in _pool_exclusion_records(senior, cfg, band)]


_PLACEHOLDER_TOKENS = frozenset({
    "no", "not", "none", "tbd", "tba", "pending", "unknown",
    "missing", "todo", "placeholder", "x", "xx", "false",
    "na", "n/a", "unproven", "absent", "awaiting"})

_POINTER_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.\-]*"
    r"(?:[:/#][A-Za-z0-9][A-Za-z0-9_.\-/]*)+$")


def _pointer_ok(text):
    """Structured evidence pointer, never a bare claim word.

    A pointer names where the evidence sits, with a separator
    and an identifier, for example
    "journal:2026-12-25/STATS_GOALS" or
    "runs/2026-12-25/journal.json#STATS_GOALS". Negation and
    placeholder segments refuse wherever they sit, so
    "journal:TBD" and "reload:none" are not proof. A forged
    well-shaped pointer remains a shape limit: the coordinator
    verifies the pointed evidence exists before any booking
    claim, and the merge record must say so."""
    if not isinstance(text, str) or not _POINTER_RE.match(
            text.strip()):
        return False
    segments = re.split(r"[:/#\-_.\s]+", text.strip().lower())
    return not any(seg in _PLACEHOLDER_TOKENS for seg in segments)


def _proof_ok(value):
    """Journal or reload proof (decision A4, lane 393).

    True, a structured evidence pointer string, or a pointer
    record carrying a structured path, pointer or ref, or a
    sha256 hex digest. Any other nonempty string, including
    "no", "not done", "TBD", "none", "done" and "yes", is a
    claim, not proof, and refuses."""
    if value is True:
        return True
    if isinstance(value, str):
        return _pointer_ok(value)
    if isinstance(value, dict):
        digest = value.get("sha256")
        if isinstance(digest, str) and re.fullmatch(
                r"[0-9a-fA-F]{64}", digest.strip()):
            return True
        return any(_pointer_ok(value.get(key))
                   for key in ("path", "pointer", "ref"))
    return False


def _source_ok(source):
    """Ruling source: a named record, never a placeholder.

    "recorded ruling" passes. A single placeholder token such
    as "x" or "TBD", or any negation or placeholder token in
    the source, refuses: a story books only on a sourced
    ruling, and the source must be answerable."""
    if not isinstance(source, str) or not source.strip():
        return False
    tokens = re.split(r"[^a-z0-9/]+", source.strip().lower())
    tokens = [t for t in tokens if t]
    if tokens[:2] == ["explicit", "live"]:
        # The live_stories compatibility input stamps this
        # source itself; it is not a recorded ruling and
        # never books, proof pointers beside it included.
        return False
    if not tokens or any(t in _PLACEHOLDER_TOKENS for t in tokens):
        return False
    return len(source.strip()) >= 4


def _proven_stories(ruling, live):
    """Stories that may book: sourced ruling, live, and journal
    plus reload proof recorded per family (decision A4). A live
    list alone, an explicit live_stories input, or a ruling with
    no source books nothing (lane 361)."""
    if not _source_ok(ruling.get("source")):
        return set()
    proof = ruling.get("family_proof")
    if not isinstance(proof, dict):
        return set()
    proven = set()
    for story in live:
        entry = proof.get(story)
        if not isinstance(entry, dict):
            continue
        journal = entry.get("journal", entry.get("journal_proof"))
        reload_ = entry.get("reload", entry.get("reload_proof"))
        if _proof_ok(journal) and _proof_ok(reload_):
            proven.add(story)
    return proven


def _identity(legs):
    return frozenset((str(leg["eventId"]), leg.get("key"))
                     for leg in legs)


def _suppress_identical(entry, other):
    """Identical leg set under a second name ships once (A9)."""
    if entry["legs"] and other["legs"] and \
            _identity(entry["legs"]) == _identity(other["legs"]):
        entry["empty_reason"] = (
            "%d qualified leg(s) but 0 shipped: identical leg "
            "set to %s, not booked separately"
            % (len(entry["legs"]), other["category"]))
        entry["legs"] = []
        entry["combined_odds"] = None
        entry["booked_surface"] = False
        if "achieved_odds" in entry:
            entry["achieved_odds"] = None
        return True
    return False


def build_native_categories(chosen, live_stories=None, cfg=None,
                            legs_all=None, nonsenior_chosen=None,
                            ruling=None):
    """Invoke imported builders in board order. Returns entries.

    Print population and booking permission are separate
    (lane 361, decisions A4 to A7). Every native category
    populates for print from all twelve story families, so the
    held artefact reflects Stats Best, rungs, Top 20, odds
    targets with achieved odds, Morning and Evening, story
    families and the print-only Nonsenior legs even when no
    ruling is recorded. That population is mapped Arbiter
    confidence for population proof, stamped on every entry,
    and is never a booking ruling.

    Booking is narrower. A story entry books only when a
    sourced ruling names the family live and records journal
    plus reload proof for that family. Mapped non-story
    entries never book from mapped confidence until the native
    chosen population runs. Nonsenior never books under A5,
    whatever a caller passes. The price benchmark never books.
    Ladders need the analysed-leg population supplied or stay
    named empty. Band and min-played come from imported
    configuration unless cfg names a mapping decision, and
    explicit overrides are stamped on every entry.
    """
    ruling = dict(ruling or {})
    if live_stories is not None and "live_stories" not in ruling:
        ruling["live_stories"] = list(live_stories)
        ruling.setdefault("source", "explicit live_stories input")
    live = [s for s in (ruling.get("live_stories") or [])
            if s in STORIES]
    proven = _proven_stories(ruling, live)
    populate = list(STORIES)
    cfg = dict(cfg or {})
    cfg_override_keys = sorted(cfg)
    ruling_source = ruling.get("source")
    cfg.setdefault("min_played", DEFAULT_STATS["min_played"])
    band = dict(DEFAULT_BAND, **(cfg.pop("band", None) or {}))
    chosen = list(chosen or [])
    senior_all = [c for c in chosen if c.get("senior")]
    senior = [c for c in senior_all if not c.get("thin")]
    if nonsenior_chosen is None:
        nonsenior_all = [c for c in chosen if not c.get("senior")]
    else:
        nonsenior_all = list(nonsenior_chosen)
    nonsenior = [c for c in nonsenior_all if not c.get("thin")]
    exclusion_records = _pool_exclusion_records(
        senior_all, cfg, band)
    exclusions = [r["line"] for r in exclusion_records]
    entries = []

    best, reason = _stats.build_best(
        senior, populate, cfg=cfg, band=band)
    best_entry = _entry("STATS_BEST", best, reason, booked=False)
    best_entry["pool_exclusions"] = exclusions
    best_entry["pool_exclusion_identities"] = exclusion_records
    entries.append(best_entry)
    for kind, n in (("STATS_BEST_TOP5", 5), ("STATS_BEST_TOP10", 10)):
        rung = best[:n]
        population = ("sliced in plumbing from the imported "
                      "Stats Best ranking; not an imported "
                      "builder output")
        entry = _entry(
            kind, rung,
            "" if rung else "Stats Best empty, rung empty with it",
            booked=False, population=population)
        _suppress_identical(entry, best_entry)
        entries.append(entry)
    for story in STORIES:
        legs, reason = _stats.build_story(
            senior, story, cfg=cfg, band=band)
        entry = _entry("STATS_" + story, legs, reason,
                       booked=story in proven)
        if story in proven:
            entry["booking_proof_reason"] = (
                "sourced ruling names this family live with "
                "journal and reload proof recorded for the family")
        elif story in live:
            entry["booking_proof_reason"] = (
                "family named live but no journal and reload "
                "proof recorded for the family; prints unbooked "
                "under decision A4")
        else:
            entry["booking_proof_reason"] = (
                "family not named live in a sourced ruling with "
                "journal and reload proof; prints unbooked "
                "under decision A4")
        entries.append(entry)
    for kind in _stats.GOALS_LADDER_KINDS:
        if legs_all is None:
            entries.append(_entry(
                kind, [],
                "analysed-leg population not supplied (legs_all "
                "absent); ladder not populated from Arbiter "
                "finals", booked=False))
        else:
            legs, reason = _stats.build_market_ladder(
                legs_all, kind, cfg=cfg, band=band)
            entries.append(_entry(kind, legs, reason, booked=False))
    pool = _stats.standing_pool(
        senior, cfg=cfg, band=band, live=populate)
    legs, reason = _stats.build_top20(pool, cfg=cfg)
    top20 = _entry("STATS_TOP20", legs, reason, booked=False)
    _suppress_identical(top20, best_entry)
    entries.append(top20)
    target_entries = {}
    for kind, target in (("STATS_ODDS100", 100),
                         ("STATS_ODDS1000", 1000)):
        legs, reason = _stats.build_target_odds(pool, kind, cfg=cfg)
        entry = _entry(kind, legs, reason, booked=False)
        entry["target_odds"] = target
        entry["achieved_odds"] = entry["combined_odds"]
        entry["target_odds_explanation"] = (
            "Target %d odds is the slip name. Achieved odds %s "
            "are what the legs shown combine to. Neither number "
            "is a promise." % (target, entry["achieved_odds"]))
        target_entries[kind] = entry
        entries.append(entry)
    _suppress_identical(target_entries["STATS_ODDS1000"],
                        target_entries["STATS_ODDS100"])
    if not target_entries["STATS_ODDS1000"]["legs"]:
        entry = target_entries["STATS_ODDS1000"]
        entry["target_odds_explanation"] = (
            "Target 1000 odds is the slip name. Achieved odds "
            "are none because the leg set is identical to the "
            "100 odds target and ships once. Neither number is "
            "a promise.")
    kickoffs = sorted(c["ko"] for c in senior if c.get("ko"))
    median = kickoffs[len(kickoffs) // 2] if kickoffs else None
    for kind in ("MORNING_KO", "EVENING_KO"):
        legs, reason = _stats.build_ko(
            senior, kind, median, populate, cfg=cfg, band=band)
        entries.append(_entry(kind, legs, reason, booked=False))
    # Decision A5: nonsenior prints only, never books, whatever
    # ruling input a caller passes.
    legs, reason = _stats.build_nonsenior(
        nonsenior, populate, cfg=cfg, band=band)
    ns_entry = _entry("NONSENIOR", legs, reason, booked=False)
    ns_entry["print_only_reason"] = (
        "nonsenior native slip prints only and never books "
        "under decision A5; a future recorded Peter ruling "
        "is required before any nonsenior booking")
    if not legs and nonsenior_all:
        names = ", ".join(
            str(c.get("fixture") or c.get("eventId"))
            for c in nonsenior_all)
        ns_entry["empty_reason"] = (
            "%s; nonsenior final(s) named: %s"
            % (reason or "no usable nonsenior pick", names))
    entries.append(ns_entry)
    price_legs = [dict(c, p_win=c["p_stats_win"],
                       p_hat=c["p_stats"], no_stats=False,
                       dog_or_draw=False)
                  for c in senior if not c.get("thin")]
    legs, reason = _v6.build_top_price_only(price_legs)
    entries.append(_entry("TOP39_PRICE_ONLY", legs, reason,
                          booked=False))

    # Identical leg set under two booked names is one product.
    # The unbooked benchmark is exempt because it never books.
    exempt = {"TOP39_PRICE_ONLY"}
    seen = {}
    for entry in entries:
        if not entry["legs"] or entry["category"] in exempt:
            continue
        if not entry["booked_surface"]:
            continue
        identity = _identity(entry["legs"])
        if identity in seen:
            entry["empty_reason"] = (
                "%d qualified leg(s) but 0 shipped: identical leg "
                "set to %s, not booked separately"
                % (len(entry["legs"]), seen[identity]))
            entry["legs"] = []
            entry["combined_odds"] = None
            entry["booked_surface"] = False
        else:
            seen[identity] = entry["category"]

    counts = {}
    for entry in entries:
        if entry["category"] in exempt:
            continue
        for leg in entry["legs"]:
            counts[str(leg["eventId"])] = \
                counts.get(str(leg["eventId"]), 0) + 1
    for entry in entries:
        if not entry["legs"]:
            entry["repetition_warning"] = None
            continue
        repeated = {str(l["eventId"]) for l in entry["legs"]
                    if counts.get(str(l["eventId"]), 0) > 1}
        entry["repetition_warning"] = (
            "%d fixture(s) in this category repeat across native "
            "categories; repetition is printed, never hidden"
            % len(repeated) if repeated else None)
    for entry in entries:
        entry["ruling_source"] = ruling_source
        entry["cfg_override_keys"] = list(cfg_override_keys)
        entry["print_population"] = True
        entry["print_population_reason"] = (
            "print population from mapped Arbiter finals for "
            "population proof; not a booking ruling and not "
            "native stats chance")
        entry.setdefault("booking_proof_reason", (
            "mapped non-story entry never books from mapped "
            "confidence until the native chosen population "
            "runs; prints unbooked under decision A7"))
    by_kind = {e["category"]: e for e in entries}
    by_kind["NONSENIOR"]["booking_proof_reason"] = (
        "nonsenior prints only and never books under decision A5")
    by_kind["TOP39_PRICE_ONLY"]["booking_proof_reason"] = (
        "price-only benchmark never books")
    return entries


def build_held_artefact(verdicts, generation_id=None, ruling=None,
                        cfg=None, legs_all=None):
    """Held native categories for one generation. Never booked.

    Generation writes this beside slips.json so the board record
    reflects native population, empty reasons and every Arbiter
    final covered or named uncovered. Booked surfaces stay off
    in the held artefact even when a ruling input is supplied;
    booking needs its own journal path and Peter lift.
    """
    chosen, excluded = chosen_from_arbiter_finals(verdicts)
    entries = build_native_categories(
        chosen, cfg=cfg, legs_all=legs_all, ruling=ruling)
    for entry in entries:
        entry["booked_surface"] = False
        entry["held_status"] = (
            "held artefact prints only; booking needs its own "
            "journal path and Peter lift")
    # Coverage is judged per final identity, event plus booking
    # key, never per event alone (lane 361). Duplicate finals
    # collapse to one identity and are counted as duplicates.
    # The price benchmark never counts as coverage: a final it
    # alone carries is uncovered and labelled benchmark only,
    # so pool-excluded finals cannot hide behind it.
    identities = {}
    for c in chosen:
        identities.setdefault((str(c["eventId"]), c.get("key")), c)
    covered_ids = set()
    benchmark_ids = set()
    for entry in entries:
        target = (benchmark_ids
                  if entry["category"] == "TOP39_PRICE_ONLY"
                  else covered_ids)
        for leg in entry["legs"]:
            target.add((str(leg["eventId"]), leg.get("key")))
    covered_ids &= set(identities)
    benchmark_only_ids = (benchmark_ids & set(identities)) - covered_ids
    best = next((e for e in entries
                 if e["category"] == "STATS_BEST"), {})
    # Pool exclusion attribution follows event plus booking
    # key identity from the records, never the fixture label:
    # same-label events keep their own count and reason
    # (lane 393). The label parse remains only as a fallback
    # for an entry built without identity records.
    pool_by_identity = {}
    for record in best.get("pool_exclusion_identities") or []:
        if isinstance(record, dict) and record.get("eventId"):
            pool_by_identity[(str(record["eventId"]),
                              record.get("key"))] = record["line"]
    pool_named = {}
    if not pool_by_identity:
        for line in best.get("pool_exclusions") or []:
            pool_named[line.split(":", 1)[0]] = line
    pool_excluded_ids = {
        identity for identity, c in identities.items()
        if identity in pool_by_identity
        or (c.get("fixture") or c["eventId"]) in pool_named}
    uncovered = []
    for identity, c in identities.items():
        if identity in covered_ids:
            continue
        fixture = c.get("fixture") or c["eventId"]
        parts = []
        if identity in pool_by_identity:
            parts.append(pool_by_identity[identity])
        elif fixture in pool_named:
            parts.append(pool_named[fixture])
        if identity in benchmark_only_ids:
            parts.append(
                "covered only by the unbooked price benchmark, "
                "which never counts as native coverage")
        if not parts and not c.get("senior"):
            parts.append(
                "nonsenior final not carried by the print-only "
                "nonsenior category under decision A5")
        if not parts:
            parts.append(
                "not carried by any native category under the "
                "imported band, min-played and story rules")
        uncovered.append({"fixture": fixture,
                          "eventId": c["eventId"],
                          "key": c.get("key"),
                          "reason": "; ".join(parts)})
    return {
        "generation_id": generation_id,
        "status": ("held native Oracle categories, printed not "
                   "booked; print population is not a booking "
                   "ruling; Issue 1 remains open until merged "
                   "live wiring and a fresh board reflection "
                   "close it"),
        "booked_surface": False,
        "ruling_input": ruling,
        "cfg_override_keys": sorted(cfg or {}),
        "categories": entries,
        "excluded_finals": excluded,
        "uncovered_finals": uncovered,
        "finals_mapped": len(identities),
        "finals_covered": len(covered_ids),
        "finals_uncovered": len(uncovered),
        "finals_pool_excluded": len(pool_excluded_ids),
        "benchmark_only_finals": len(benchmark_only_ids),
        "duplicate_final_identities": len(chosen) - len(identities),
        "coverage_reconciles": (
            len(identities) == len(covered_ids) + len(uncovered)),
    }
