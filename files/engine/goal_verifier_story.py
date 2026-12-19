#!/usr/bin/env python3
"""goal_verifier_story.py — story-selector adapter for the Goal Verifier.

INTEGRATION (2 Dec 2026): the NE5 stub is replaced by the real thing.
NE2 owns the canonical story-selector module (story_selector.py, live
since Peter's approval 2 Dec 2026 ~07:39 WAT); this file is the thin
adapter between it and the Goal Verifier driver (goal_verifier.py),
keeping the NE5 interface — get_story_pick(eventId, fixture_data),
canonical_key(), picks_agree() — so the driver and its tests are
unchanged. The conversion of a story verdict to a verifier pick is
NE2's own leg_to_pick() (one implementation, not a second copy), and
the live path is NE2's own get_story_pick().

fixture_data shapes accepted (first match wins):
  {"story_selection": {...}}  — a single selection dict, already extracted.
  {"story_verdicts": {...}}   — the loaded story_verdicts.json doc (dict
                                with a "verdicts" list), or a PATH string.
  {"event": {...}, ...}       — live bundle: delegates to
                                story_selector.get_story_pick.
  {event dict}                 — a bare event dict (has "eventId" and
                                "odds"): same delegation.

Returns {"market", "outcome", "odds", "specifier", "combined_score",
"edge_pts", "story", "final_p", "confidence", ...} (NE2's leg_to_pick
shape plus edge_pts) or None when the story engine made no pick
(no_bet, no selection, ineligible) or no story data is available.

edge_pts is the story pick's CALIBRATED edge:
(confidence/100 * odds - 1) * 100, where confidence is NE2's
calibrated confidence_adj (final_p minus the interim band discount)
on the engine's 0-100 scale. The engine pick's calibrated edge is
(confidence/100 * odds - 1) * 100; the swap rule compares the two in
edge points, so both sides must be calibrated. (The NE5 stub computed
edge_pts from the RAW final_p, which overstated the story edge by the
band discount — roughly 10-20 pts x odds — and is NOT kept.)

canonical_key(market, specifier, outcome) normalises a pick to
(family, side, line, direction, half) so the agreement check compares
markets, not spellings: the story engine writes "H2 Over 0.5" where the
board writes "2nd Half Over/Under" with specifier "total=0.5" and
outcome "Over 0.5" — the same market. Unknown markets fall back to the
raw normalised (market, specifier, outcome) triple and are flagged
"unmapped_market" by the caller.
"""

import hashlib
import importlib.util
import json
import os
import re
import sys

# Phase 5 (10 Dec 2026): this module moved into engine/; its
# sibling data files (validate_board.py, verifier_params.json,
# story_selector.py) still live one level up, in files/.
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from .goat_verifier_rederive import infer_family, parse_line  # noqa: E402


_ONE_ENGINE = None


def _load_one_engine():
    """The one-engine entry from THIS tree, by explicit file path.

    INTEGRATION (sys.path poisoning fix): several unrelated test
    modules put the live pipeline files dir on sys.path, so a plain
    import could resolve to the LIVE module instead of the integrated
    one. The adapter loads the sibling file directly and caches it.
    An already-imported ``one_engine`` is reused only when it IS this
    file. The standalone story selector is never loaded here.
    """
    global _ONE_ENGINE
    if _ONE_ENGINE is not None:
        return _ONE_ENGINE
    here_file = os.path.realpath(os.path.join(HERE, "one_engine.py"))
    # Path-derived alias only, never the plain name: a plain-name
    # setdefault would keep a wrong-tree one_engine for every later
    # plain import in this process. Reuse only on exact file match.
    alias = "one_engine__%s" % hashlib.sha1(
        here_file.encode("utf-8")).hexdigest()[:12]
    for name in (alias, "one_engine"):
        mod = sys.modules.get(name)
        if mod is not None and os.path.realpath(
                getattr(mod, "__file__", "")) == here_file:
            _ONE_ENGINE = mod
            return mod
    spec = importlib.util.spec_from_file_location(alias, here_file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        if sys.modules.get(alias) is mod:
            del sys.modules[alias]
        raise
    _ONE_ENGINE = mod
    return mod


_TEAM_OUTCOME = {"home": "Home", "away": "Away", "draw": "Draw"}
_DC_BY_TEAM = {"home": "Home or Draw", "away": "Draw or Away"}


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _line_str(line):
    if line is None:
        return None
    value = _num(line)
    if value is None:
        return None
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return str(value)


def derive_outcome(selection):
    """The outcome string for a story selection dict, or None.

    Kept from the NE5 stub (the Goal Verifier tests pin it). The live
    conversion uses NE2's outcome_for_leg via leg_to_pick; this helper
    documents the same derivation for a bare selection dict.
    """
    if not isinstance(selection, dict):
        return None
    market = str(selection.get("market") or "")
    direction = str(selection.get("direction") or "").strip().lower()
    team = str(selection.get("team") or "").strip().lower()
    line = selection.get("line_selected")
    if line is None:
        line = selection.get("line")
    line_s = _line_str(line)
    if market.startswith("Both Halves"):
        return "No" if "No" in market else "Yes"
    if market in ("1X2", "DNB"):
        return _TEAM_OUTCOME.get(team)
    if market == "Double Chance":
        return _DC_BY_TEAM.get(team)
    if market == "BTTS":
        if direction == "over":
            return "Yes"
        if direction == "under":
            return "No"
        return None
    if line_s is not None and direction in ("over", "under"):
        return "%s %s" % ("Over" if direction == "over" else "Under", line_s)
    return None


def _with_edge_pts(pick):
    """Add the calibrated edge_pts to an NE2 pick dict, or None.

    edge_pts = (confidence/100 * odds - 1) * 100 with NE2's calibrated
    confidence. A pick with no market (no-bet shape) is not a pick:
    returns None so the driver records "no story pick".
    """
    if not isinstance(pick, dict) or not pick.get("market"):
        return None
    odds = _num(pick.get("odds"))
    conf = _num(pick.get("confidence"))
    if odds is not None and conf is not None and odds > 1.0:
        pick["edge_pts"] = round((conf / 100.0 * odds - 1.0) * 100, 1)
    else:
        pick["edge_pts"] = None
    return pick


def _pick_from_story_verdict(verdict, event_id):
    """One story_verdicts entry as a Goal Verifier pick, or None.

    Conversion is NE2's own leg_to_pick (single implementation). An
    ineligible selection is not a pick (the NE5 stub's guard, kept:
    select_fixture never emits one, but a hand-built doc might).
    """
    if not isinstance(verdict, dict):
        return None
    if verdict.get("no_bet"):
        return None
    selection = verdict.get("selection")
    if not isinstance(selection, dict):
        return None
    if not selection.get("eligible", True):
        return None
    try:
        leg_to_pick = _load_one_engine().pick_from_record
    except Exception:
        return None
    try:
        return _with_edge_pts(leg_to_pick(event_id, verdict))
    except Exception:
        return None


def _lookup_story_verdict(doc, event_id):
    """The story_verdicts entry for event_id, or None."""
    if not isinstance(doc, dict):
        return None
    verdicts = doc.get("verdicts")
    if not isinstance(verdicts, list):
        return None
    for item in verdicts:
        if isinstance(item, dict) and item.get("eventId") == event_id:
            return item
    return None


def _live_story_pick(event_id, fixture_data):
    """Live pick via the one-engine entry (never raises)."""
    try:
        one_engine = _load_one_engine()
    except Exception:
        return None
    try:
        pick = one_engine.get_pick(event_id, fixture_data)
    except Exception:
        return None
    if not isinstance(pick, dict) or pick.get("no_bet"):
        return None
    return _with_edge_pts(pick)


def get_story_pick(eventId, fixture_data):
    """The story engine's pick for one fixture, or None.

    eventId: "sr:match:<digits>". fixture_data: dict (see module
    docstring) — {"story_selection": ...}, {"story_verdicts": doc|path},
    {"event": ...} / a bare event dict for the live path. Never raises:
    no story data, no pick, or a selector failure all return None.
    """
    try:
        if not isinstance(fixture_data, dict):
            return None
        if "story_selection" in fixture_data:
            sel = fixture_data.get("story_selection")
            if not isinstance(sel, dict):
                return None
            return _pick_from_story_verdict(
                {"selection": sel, "no_bet": False}, eventId)
        if "story_verdicts" in fixture_data:
            doc = fixture_data.get("story_verdicts")
            if isinstance(doc, str):
                try:
                    with open(doc, encoding="utf-8") as handle:
                        doc = json.load(handle)
                except Exception:
                    return None
            return _pick_from_story_verdict(
                _lookup_story_verdict(doc, eventId), eventId)
        if "event" in fixture_data or "eventId" in fixture_data:
            return _live_story_pick(eventId, fixture_data)
        return None
    except Exception:
        return None


def canonical_key(market, specifier, outcome):
    """A pick as (family, side, line, direction, half) for agreement.

    family: infer_family() on (market, outcome). side: home/away (or ""
    for match-level markets). line: the totals/AH/corners/shots line as
    a float, or None. direction: "over"/"under" for Over/Under-style
    markets, else the outcome side itself ("Home"/"Away"/"Draw"/"Yes"/
    "No"/"Home or Draw"/...). half: "h1"/"h2" for half markets, else "".
    Story spellings map onto board spellings: "H2 Over 0.5" and
    "2nd Half Over/Under" (total=0.5, Over 0.5) canonicalise identically.
    """
    market = str(market or "")
    outcome = str(outcome or "")
    specifier = str(specifier or "")
    family = infer_family(market, outcome)
    low_market = market.lower()
    low_outcome = outcome.lower()
    # Half detection first: half markets are family "halves" in the
    # canonical keys (rule 23), but infer_family() maps "2nd Half
    # Over/Under" to "totals" (it sees "Over/Under") and does not
    # recognise the story engine's "H1/H2 Over 0.5" spelling at all.
    # Without this, "H2 Over 0.5" vs "2nd Half Over/Under" read as a
    # disagreement between identical markets.
    half = ""
    if "1st half" in low_market or low_market.startswith("h1 "):
        half = "h1"
    elif "2nd half" in low_market or low_market.startswith("h2 "):
        half = "h2"
    if half:
        family = "halves"
    # Story-engine spelling: "H1/H2 Over 0.5" is a half-totals market —
    # infer_family() does not recognise the H1/H2 prefix, so map it
    # here (the board writes "1st/2nd Half Over/Under" for the same
    # market). Without this, every H1/H2 story pick would read as a
    # disagreement against an identical board pick.
    if family is None and re.match(r"^h[12]\s+(over|under)\b", low_market):
        family = "halves"
    side = ""
    if "away" in low_market or low_outcome.startswith("away"):
        side = "away"
    elif "home" in low_market or low_outcome.startswith("home"):
        side = "home"
    line = parse_line(specifier)
    if line is None:
        line = parse_line(outcome)
    if line is None:
        line = parse_line(market)
    direction = ""
    if low_outcome.startswith("over") or low_outcome == "yes":
        direction = "over"
    elif low_outcome.startswith("under") or low_outcome == "no":
        direction = "under"
    else:
        direction = outcome
    return (family, side, line, direction, half)


def picks_agree(engine_pick, story_pick):
    """True when the story pick is the same market as the engine pick.

    engine_pick / story_pick: dicts with market/specifier/outcome.
    Compares canonical keys; a story market the mapper cannot place
    (family None/unknown) falls back to the raw normalised triple and
    is reported via the second return value.
    Returns (agree_bool, unmapped_bool).
    """
    if not story_pick or not engine_pick:
        return False, False
    key_e = canonical_key(engine_pick.get("market"), engine_pick.get("specifier"),
                          engine_pick.get("outcome"))
    key_s = canonical_key(story_pick.get("market"), story_pick.get("specifier"),
                          story_pick.get("outcome"))
    if key_e[0] in (None, "", "unknown") or key_s[0] in (None, "", "unknown"):
        raw_e = (str(engine_pick.get("market") or "").strip().lower(),
                 str(engine_pick.get("specifier") or "").strip().lower(),
                 str(engine_pick.get("outcome") or "").strip().lower())
        raw_s = (str(story_pick.get("market") or "").strip().lower(),
                 str(story_pick.get("specifier") or "").strip().lower(),
                 str(story_pick.get("outcome") or "").strip().lower())
        return raw_e == raw_s, True
    return key_e == key_s, False
