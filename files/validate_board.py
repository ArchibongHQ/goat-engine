"""validate_board.py — regression tests for a GOAT AI board (plan §6 rules 11/13/17/19/21/22/24/25/26).

Usage:
  python3 validate_board.py verdicts.json [--slips slips.json] [--events events.json]

The slips and events files are optional: with verdicts only, the verdict-level
checks run and the slip checks are skipped. The events file enables the R21
packet cross-check (no-markets / kicked-off / buffer / SRL reasons verified
against the event's inventory and kickoff time).

Severity:
  FAIL (blocking, exit 1) — any failure on a verdict that appears in the slips
  file, plus the structural checks (R11 identity, R21 no-bet reasons, and
  the R22 recompute mismatch). A board with a FAIL must NOT be booked.
  Live doctrine (14 Dec 2026 conflict resolution): constrained
  global-argmax selection goes LIVE (story assignment no longer gates
  the pick), but rule 17 never-Under is preserved -- an Under argmax
  pivots to the best non-Under candidate. R17 is a HARD FAIL on any
  Under selection, labelled or not; R29 story deviations
  WARN only when labelled (the violation itself, or a doctrine marker,
  in gate_labels / doctrine fields) and FAIL when unlabelled, mirroring
  R27 — an unlabelled violation is untruthful board state, whatever the
  doctrine. Every other HARD check is unchanged.
  WARN (non-blocking, exit 0) — a DNB/DC/halves field or edge failure on a
  verdict that is NOT in any slip. It cannot corrupt a booking, but it must
  be fixed before that verdict is ever used in a slip.
  R22's missing-breakdown and out-of-range-component findings are NOT
  structural: they route through report() (FAIL in-slip, WARN out-of-slip),
  like the other per-verdict checks — only the recompute mismatch
  (combined_score != recomputed by more than 0.5) is always a FAIL.

Fail-closed design (every hole the 1 Dec review found, closed):
  - Every slip category in the slips file is gated, not just top_10/top_40
    (B1). The slips file may be {name: {legs}} (re-run), {date, slips:
    [{name, legs}]} (daily), or a bare list [{name, legs}]. Legs may be leg
    dicts or bare eventId strings. A malformed slips entry is a FAIL, not a
    silent skip.
  - A verdict or leg that raises while being checked is a FAIL, never a
    crash and never a silent pass (B2). Corrupt input files print
    "RESULT: FAIL" and exit 1.
  - A verdict with no eventId, a duplicate eventId, a verdict field that is
    neither SELECTION nor NO_BET, or an empty verdicts file is a FAIL (B2/B13).
  - R19 compares the leg against the verdict's raw_prob, and FAILs when
    the verdict records none (the leg's copy cannot be verified against
    anything); a pivoted leg must name the original Under market and that
    market must verify as Under-direction (B10). A Tier 1
    calibrated-pool leg is the exception: its raw_prob IS its
    Dixon-Coles p_model, verified against the leg's own p_model_pct
    (self-consistency, tolerance 0.01), never against the verdict or
    a best_line.
  - R21 requires a structured no_bet_reason_code from a fixed enum. A
    missing code FAILs (from the 2 Dec run; the 1 Dec board predates
    codes); an invalid code FAILs (B11).
  - R22 emits a finding when a SELECTION has no score_breakdown, and
    range-checks every component and the total in [0, 100] before comparing
    (B6).
  - R24 FAILs when the specifier key is absent (None); an empty string is a
    valid specifier for a line-free market. Non-slip verdict-level R24
    failures are WARNs (B9).
  - R26 compares each slip leg's (market_id, specifier, outcome) triple
    against its verdict (B12). A Tier 1 calibrated-pool leg's triple is
    verified against the fixed Tier 1 triple (market 18 / total=1.5 /
    Over 1.5) instead, with no best_line requirement.
  - R25 checks DNB and Double Chance by the EV method. DNB: fair =
    (1 - P(draw)) / P(win), EV = P(win) x (book - fair). DC 12: P = 1 -
    P(draw); DC 1X / X2: P = P(side win) + P(draw); fair = 1 / P, EV =
    P x (book - fair). The old not-lose edge is NOT accepted. Probabilities
    are bounds-checked before any division (B7/B8). A DC edge that implies
    certainty (P = 1) is invalid — the FCSB v Csikszereda DC leg in the
    delivered 1 Dec Top 40 recorded +4.8, which implies P(1X) = 1.00.
  - R13 is one-sided: it FAILs only when the half-win rates imply a match
    win MORE than 10 pts above the 1X2 win probability (a claimed rate that
    is too low is conservative, not wrong). The 1X2 parse is side-aware:
    it returns the selected side's win probability, and returns None when
    the side's number is not in the text (B5).
  - R17 detects Under direction from the market family and the outcome, not
    from a name allowlist: totals-family markets (match, half, team, corner)
    with an Under outcome, Both Halves Over with a No outcome, BTTS/GG No,
    and low Goal Bounds ranges. A Goal Bounds range is Under-direction only
    when its upper bound is <= 2 ("0-3" is NOT Under-direction: 3 goals is
    above the average match total, so the range covers the modal outcome).
    (B4)

Checks:
  R11  every verdict keyed by a unique sr:match eventId.
  R17  no Under-direction selection anywhere (rule 17 HARD FAIL,
       P0 constrained-argmax live included; pivoted picks record the
       original Under market for R19).
  R25  every DNB/DC verdict carries structured p_win / p_draw, and its
       recorded EV edge matches the EV edge within +/-1.5 pts. NE6: the EV
       edge is read from ev_value (raw_edge now follows the single
       confidence/raw definition for every verdict); pre-NE6 boards that
       never recorded ev_value fall back to raw_edge.
  R13  every Win Either Half verdict carries p_win_h1 / p_win_h2, and the
       match-win rate implied by those half-win rates is within 10 pts of
       the verdict's own 1X2 win probability (p_win_match, or parsed from
       evaluated_families['1x2']). Half-win rates from goals-scored alone
       fail this — the Bradford v6 error (claimed H1 34%/H2 55% implied a
       ~41% match win against the 1X2's 28.7%).
  R21  a no-bet is allowed only for kicked-off / kickoff inside the buffer /
       no markets offered / SRL / data void (max 2 per board).
  R22  combined_score recomputes from score_breakdown within +/-0.5.
  R19  a slip leg's raw_prob matches its verdict / totals best_line
       (data integrity), and a pivoted leg records its original Under
       market. NE31: no 65% bar — a sub-65% selection is not an error.
  R24  every slip leg carries market_id + specifier + outcome (bookAs fields).
  R26  every slip leg's eventId is a selection in the verdicts, and its
       bookAs triple matches the verdict.
  R27  Batch A board gate (board_gate.py) plus: a shipped SELECTION
       carrying an odds_check whose book_odds is None (story price
       never verified against the book) FAILs — unverified story odds
       never ship. Selections without an odds_check field (legacy /
       other paths) do not fail on this clause.

  R33  one push-aware EV (A5/C4): stored and printed EV, value_edge,
       raw_edge and claimed edge all recompute from c_hat, P(push),
       odds and implied within 0.15 pts. A uniform 34/34/34 implied
       placeholder blocks every edge claim. A Double Chance pick is
       priced from its actual DC odds triple, margin removed, or its
       edge is suppressed with a flag and it is not slip eligible.
  R28  corners line-exact (F-328): a shipped corners Over leg carrying
       model_mu recomputes at its exact line within 1.5 pts -- a
       probability carried from another line hard-fails.
  R34  grading preflight (lane 115, 25 Dec 2026): every selected pick
       and every slip leg resolves through the grading adapter before
       booking or delivery. An unmapped shape or malformed pick record
       is a hard incident FAIL and the signed pick is never dropped or
       changed to pass. A known shape with no result-feed basis stays
       selected and WARNs with the missing basis named in full words.
Exit 0 = PASS (board may be booked). Exit 1 = FAIL (do not book).

F-348 consolidation (12 Dec 2026, Peter approved A): every analysed
fixture carries a market; gates are labels, slip eligibility is
separate, labelled selections are scored separately. A SELECTION
explicitly marked slip_eligible=False with gate_labels, and not in
any slip, is board-only: gate findings on it (R22 recompute, R27
unverified story odds, R28 corners line) are WARNs naming its labels,
not board FAILs. The same finding on a slip-eligible selection, a
selection with no eligibility record (legacy boards keep the old
severity), or a leg actually in a slip stays FAIL. Eligibility
itself must be coherent (R30): eligible+labelled, in-slip+ineligible,
and ineligible with no label/reason all FAIL — downgrading a gate
finding must never let a labelled leg book.
"""
import json, os, re, sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import goat_scoring  # Phase 7: R22 reads the Rule-22 weights from
    # the single home (goat_scoring.combined_weights), never a local
    # copy — the F-212 desync (validator 30/30 vs engine 40/20) must
    # not recur. goat_scoring is stdlib-only, so no circular import.
except ImportError:  # layout without goat_scoring.py alongside:
    goat_scoring = None  # R22 falls back to the pre-Phase-7 weights
    # and reports it (see _r22_weights) instead of failing silently.

LOW_GOAL_BOUNDS = ("0-1", "0-2", "0", "1-2")
# F-332: the NO_BET enum lives in no_bet_codes.py only. The hand-copied
# literal that used to sit here missed board_gate's "coherence_gate"
# (F-326), so coherence-blocked NO_BETs failed R21 permanently.
from no_bet_codes import NO_BET_CODES  # noqa: E402
from market_register import is_gg_no  # noqa: E402
try:
    import goat_pricing as _gp  # R33 canonical EV; same dir as validator
except ImportError:  # layout without goat_pricing.py alongside
    _gp = None
WAT = ZoneInfo("Africa/Lagos")

# NE6 (GOAT Neural Engine, adjudication fix 8): 11111111-prefixed
# eventIds have no Sportradar record. Refusal is unconditional
# (2 Jan 2027, R11): priced markets on the verdict or the event
# packet and any bindable stamp are ignored for this class. The
# one lawful board shape is a named phantom no-bet exclusion
# carrying no market, no confidence and no slip leg. Anything
# else carrying the id is a structural FAIL.
PHANTOM_RE = re.compile(r"^sr:match:11111111")
try:
    import board_presentation as _bp
except ImportError:  # layout without the presentation module
    _bp = None


def _is_phantom(event_id):
    return bool(event_id) and bool(PHANTOM_RE.match(str(event_id)))


def _is_named_phantom_no_bet(x, in_slip=False):
    """True only for the lawful phantom exclusion shape.

    A placeholder row may sit on the verdict board only as a
    named no-bet: code and reason prefix phantom_11111111, no
    market or confidence carried, never slip eligible and in
    no slip. A selection, an unnamed no-bet or a slip leg in
    this id class fails R11.
    """
    if not isinstance(x, dict) or in_slip:
        return False
    if not _is_phantom(x.get("eventId")):
        return False
    if x.get("verdict") != "NO_BET":
        return False
    if x.get("no_bet_reason_code") != "phantom_11111111":
        return False
    reason = str(x.get("no_bet_reason") or "").strip().lower()
    if not reason.startswith("no bet (phantom_11111111):"):
        return False
    if x.get("market") is not None or x.get("confidence") is not None:
        return False
    if x.get("slip_eligible") is True:
        return False
    return True


def _placeholder_bindable(verdict, event):
    """Whether a placeholder verdict may bind. Always False.

    Kept as the one probe callers already use. Priced markets
    and stamps on the verdict or the event are ignored.
    """
    return False


def gate_labels_of(v):
    labels = v.get("gate_labels") if isinstance(v, dict) else None
    return [str(x) for x in labels] if isinstance(labels, list) else []


DOCTRINE_LABELS = ("global_argmax", "doctrine:global_argmax")


def doctrine_marker_of(v):
    """Live-doctrine marker on a verdict, or None (14 Dec 2026).

    Contract for the selector/pipeline wiring: a constrained
    global-argmax pick stamps ONE of gate_labels containing
    "global_argmax" (or the doctrine:-prefixed form),
    doctrine/selection_doctrine/doctrine_mode/selection_mode naming
    global_argmax, global_argmax=true, or argmax_rank. An
    under_allowed marker is NOT a doctrine marker: rule 17 stands.
    The validator accepts every spelling so a wiring spelling choice
    can never withhold a live board; absence of every marker on a
    story-deviating pick is the unlabelled-violation FAIL (R29)."""
    if not isinstance(v, dict):
        return None
    labels = [str(x).strip().lower() for x in gate_labels_of(v)]
    for lab in labels:
        if lab in DOCTRINE_LABELS:
            return lab
    for field in ("doctrine", "selection_doctrine", "doctrine_mode",
                  "selection_mode"):
        val = str(v.get(field) or "").strip().lower()
        if "global_argmax" in val or "global-argmax" in val:
            return "global_argmax"
    if v.get("global_argmax") is True or v.get("argmax_rank") is not None:
        return "global_argmax"
    # Integration wiring spelling (p0_live.py, merged PR #260):
    # v["p0_live"] = {"selector": "global_argmax", ...}.
    p0 = v.get("p0_live")
    if isinstance(p0, dict) and "global_argmax" in str(
            p0.get("selector") or "").strip().lower():
        return "global_argmax"
    return None


def is_labelled_board_only(v, slip_ids=()):
    """C-plus labelled selection: gate-labelled and not in a slip.

    Labels are penalty-only and labelled legs may ship in slips
    (R30: slip_eligible must be True); this helper only scopes the
    story-validator severity for fixtures NOT in a slip. The old
    docstring demanded slip_eligible=False, which R30 now FAILs as
    incoherent — doc/code drift fixed 14 Dec 2026. A selection with
    no labels recorded keeps FAIL severity: the label record is what
    makes the gate outcome auditable, so an unlabelled failure is
    still a failure."""
    return (isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and bool(gate_labels_of(v))
            and v.get("eventId") not in set(slip_ids or ()))


def labelled_note(v):
    return " [labelled, penalty-ranked: %s]" % (
        ",".join(gate_labels_of(v)),)


def is_under(x):
    """Under-direction for a verdict dict (market + outcome + market_family).

    Detected from the market family and the outcome, not from a name
    allowlist: any totals-family market with an Under outcome is Under
    direction, whatever the market is called (the 1 Dec hole: '2nd Half -
    Total' Under 2.5 and '2nd Half - Away Team Total' Under 1.5 passed
    because their names contain neither 'Over/Under' nor 'O/U').
    """
    m, o = (x.get("market") or ""), str(x.get("outcome") or "")
    # FIX-FIRST (review F10): normalise — a non-canonical family value
    # silently disabled family checks downstream.
    fam = (x.get("market_family") or "").strip().lower()
    if "Both Halves Under" in m and o == "Yes":
        return True
    if "Both Halves Over" in m and o == "No":
        return True
    # F-250 (10 Dec 2026): an "Or Under" combo ("Home Team Or Under
    # X.5" / Yes) wins on the Under leg alone, so it is Under-direction
    # even though the outcome is just "Yes" and no family/outcome arm
    # below sees it. Any market whose name contains "Or Under" counts.
    # D-51 (10 Dec 2026): disallowed until rule 17 is written down
    # plainly, the plan's rule 17 now names these combos explicitly.
    # The totals market named "Over or Under" is not a combo: its
    # Over side is the lawful side, and its Under side still counts
    # here because only the Over outcome pairing is exempt. A combo
    # market stays banned for every outcome, an Over outcome included.
    if "or under" in m.lower() and not (
            "over or under" in m.lower()
            and o.strip().lower().startswith("over")):
        return True
    # BTTS/GG direction is a family semantic, not an exact name: any
    # market whose name carries a BTTS marker ("GG/NG", "BTTS", "Both
    # Teams") with the No side of the outcome is Under-direction. The No
    # side is "No" alone, or the trailing leg of a combo ("Over 2.5 &
    # No", "Home & no"). The 1st/2nd Half GG/NG mixed outcomes "Yes/No"
    # / "No/Yes" are deliberately NOT flagged: one half is NG, so the
    # selection is a judgment call, not a pure No.
    if is_gg_no(m, o, fam):
        return True
    if fam in ("totals", "asian_totals", "team_totals") and o.startswith("Under"):
        return True
    if ("Total" in m or "Over/Under" in m or "O/U" in m) and "Under" in o:
        return True
    if "Goal Bounds" in m and o.replace(" ", "") in LOW_GOAL_BOUNDS:
        return True
    # Exact-count low shapes and tail exclusions are Under by
    # another name, matching market_register.is_under_direction.
    _ml, _ol = m.lower(), o.strip().lower()
    if ("exact goals" in _ml or "multigoals" in _ml
            or "goal range" in _ml) and (
            _ol == "no goal"
            or _ol.replace(" ", "") in LOW_GOAL_BOUNDS):
        return True
    if "excluded" in _ml and _ol.replace(" ", "").endswith("+"):
        return True
    # "To Score In Both Halves No": the team fails to score in at least one
    # half — a low-goals (Under-direction) outcome.
    if "To Score In Both Halves" in m and o == "No":
        return True
    # "Home/Away To Win Either Half No": the team wins neither half --
    # a low-goals (Under-direction) outcome. Batch-6 pivot detection
    # already treats it as the strongest Under-direction candidate
    # (14 Dec 2026: Otelul pivot original failed R19 because this
    # classifier lagged the driver).
    if "To Win Either Half" in m and o == "No":
        return True
    if "Result" in m and "Total Goals" in m and "Under" in o:
        return True
    return False


def is_under_text(s):
    """Under-direction for a recorded original-Under-market string, e.g.
    'Over/Under Under 3.5 @1.48', 'Both Halves Under 1.5 Yes @1.78',
    'GG/NG No @1.46', 'Home Team Total Corners Under 4.5 @2.2'.
    Used by the R19 pivot check (the original market is stored as one
    string, not as a market/outcome pair). The market name itself can
    contain 'Under' ('Over/Under'), so it is masked out before looking
    for an Under outcome."""
    t = str(s or "")
    t = t.replace("Over/Under", "OU").replace("Over / Under", "OU")
    # Strip the odds suffix once ("... @1.78" -> "...") so the endswith
    # checks below see the outcome, not the price. (The Both Halves
    # branches used to test t itself, so "... No @1.78" never matched.)
    core = re.sub(r"\s*@\s*\d.*$", "", t).rstrip()
    # R19 pivot defect (14 Dec 2026): producers annotate the original
    # as "Home To Win Either Half No (Under-direction)"; the trailing
    # parenthetical broke every endswith check below and FAILed a
    # truthful pivot record in every slip carrying the leg. Strip a
    # trailing parenthetical annotation before classifying. The
    # annotation alone never makes a market Under-direction: the
    # market/outcome text before it must still classify.
    core = re.sub(r"\s*\([^()]*\)\s*$", "", core).rstrip()
    if "Both Halves Under" in t and core.endswith("Yes"):
        return True
    if "Both Halves Over" in t and core.endswith("No"):
        return True
    # BTTS/GG originals are a family semantic, not an exact name: any
    # string naming a BTTS marker ("GG/NG", "BTTS", "Both Teams") whose
    # outcome component is the No side is Under-direction. The outcome
    # is the final word of the string once the odds suffix is stripped
    # ("1X2 & GG/NG Home & No @1.90" -> "No"; "Over 2.5 & No" -> "No").
    # The 1st/2nd Half GG/NG mixed outcomes "Yes/No" / "No/Yes" are
    # deliberately NOT flagged: one half is NG, so the original is a
    # judgment call, not a pure No (same call as is_under()).
    m = re.search(r"\bNo\s*$", core, re.IGNORECASE)
    if m and not core[:m.start()].rstrip().endswith("/"):
        if any(marker in core[:m.start()] for marker in ("GG/NG", "BTTS", "Both Teams")):
            return True
    # Goal Bounds low ranges, incl. team variants ("Goal Bounds - Away
    # 0-2", "Goal Bounds - Home 0-1"): the trailing range is the outcome.
    # Goals-happen ranges ("1-3", "2-3+") are deliberately NOT matched.
    if "Goal Bounds" in core:
        rng = core.rsplit(None, 1)[-1].replace(" ", "")
        if rng in LOW_GOAL_BOUNDS:
            return True
    # "To Score In Both Halves No": the team fails to score in at least one
    # half — a low-goals (Under-direction) outcome.
    if "To Score In Both Halves" in core and core.endswith("No"):
        return True
    if "To Win Either Half" in core and core.endswith("No"):
        return True
    if "Under " in t:
        return True
    return False


def parse_1x2_win(x):
    """Margin-removed 1X2 win probability for the SELECTED side, in percent.

    p_win_match is already the selected side's win probability. The text
    fallback is side-aware: for a Home market it returns the Home number,
    for an Away market the Away number, and None when the side's number is
    not in the text (a missing number is 'cannot cross-check', not a guess).
    """
    if x.get("p_win_match") is not None:
        return float(x["p_win_match"]) * 100
    ef = x.get("evaluated_families")
    if not isinstance(ef, dict):
        # List-form evaluated_families (the shape the 1 Dec batches
        # produced) has no '1x2' key to parse — cannot cross-check.
        return None
    txt = ef.get("1x2") or ""
    if not isinstance(txt, str):
        return None
    market = x.get("market") or ""
    side_word = "Away" if "Away" in market else "Home"
    m = re.search(r"\bH\s*(\d+(?:\.\d+)?)\s*/\s*D\s*(\d+(?:\.\d+)?)\s*/\s*A\s*(\d+(?:\.\d+)?)", txt)
    if m:
        return float(m.group(1) if side_word == "Home" else m.group(3))
    i = txt.find(side_word)
    if i >= 0:
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", txt[i + len(side_word):])
        if m:
            return float(m.group(1))
    return None


def implied_match_win_from_halves(p1, p2):
    """Lower-bound match-win rate from per-half win rates: win both halves,
    or win one and draw the other. Draw prob per half ~0.25 (a mid value;
    strong favourites draw fewer halves, underdogs more). The win-one /
    lose-one-by-margin cases only add to this, so a claimed rate whose
    implied match-win EXCEEDS the 1X2 win by >10 pts is certainly wrong."""
    d = 0.25
    return (p1 * p2 + p1 * d + d * p2) * 100


def slip_categories(sl):
    """Every slip category in a slips file, as (name, legs) pairs.

    Handles daily {slips:[{name,legs}]}, Arbiter envelope
    {categories:{name:{legs}}}, re-run {name:{legs}}, bare list.
    Legs may be leg dicts or
    bare eventId strings. A malformed entry yields legs=None so the caller
    can FAIL it (a malformed slips file must never silently drop a category).
    """
    cats = []
    if isinstance(sl, dict) and "categories" in sl and "slips" in sl:
        return [("<malformed:categories+slips>", None)]
    if isinstance(sl, dict) and "categories" in sl:
        categories = sl.get("categories")
        if not isinstance(categories, dict):
            return [("<malformed:categories>", None)]
        for name, entry in categories.items():
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                cats.append((name, entry["legs"]))
            else:
                cats.append((f"<malformed:{name}>", None))
        return cats
    if isinstance(sl, dict):
        if isinstance(sl.get("slips"), list):
            for s in sl["slips"]:
                if isinstance(s, dict) and isinstance(s.get("legs"), list):
                    cats.append((s.get("name") or "?", s["legs"]))
                else:
                    cats.append((f"<malformed:{str(s)[:60]}>", None))
        else:
            for name, s in sl.items():
                if isinstance(s, dict) and isinstance(s.get("legs"), list):
                    cats.append((name, s["legs"]))
                elif isinstance(s, list):
                    # A bare legs list under a category name — but only when
                    # every item is a leg dict or an sr:match eventId. A list
                    # of free-text notes (e.g. corrections_applied) is run
                    # metadata, not a slip.
                    leg_like = [item for item in s
                                if isinstance(item, dict)
                                or (isinstance(item, str) and item.startswith("sr:match:"))]
                    if len(leg_like) == len(s):
                        cats.append((name, s))
                    elif leg_like:
                        # A MIXED list (leg-like items plus other strings)
                        # is a corrupted legs list, not metadata — yield a
                        # malformed entry so the caller FAILs it instead of
                        # silently dropping the category.
                        cats.append((f"<malformed:{name}>", None))
                    # else: no leg-like items at all — a list of free-text
                    # notes (e.g. corrections_applied) is run metadata, skip.
                elif isinstance(s, dict):
                    cats.append((f"<malformed:{name}>", None))
                # Any other value (a string, number, null) is run metadata
                # (date, version, ranking, corrections_applied, ...) — skip.
    elif isinstance(sl, list):
        for s in sl:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                cats.append((s.get("name") or "?", s["legs"]))
            else:
                cats.append((f"<malformed:{str(s)[:60]}>", None))
    return cats


def leg_event_id(leg):
    """Exact event identity from eventId or envelope event_id."""
    if isinstance(leg, str):
        return leg
    leg = leg or {}
    value = leg.get("eventId") or leg.get("event_id")
    return value if isinstance(value, str) and value.startswith("sr:match:") else value


def _num(v):
    """A value as a float, or None when it is not a number."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _r22_weights():
    """(Edge, Confidence, Data, LowVar, News) weights R22 recomputes
    with, plus a flag saying whether they came from the single home.

    Phase 7 (10 Dec 2026): the weights are goat_scoring's
    combined_weights() — 0.40/0.20/0.15/0.15/0.10 with the flag OFF,
    LowVar 0.00 with it ON. The validator runs in the same env as
    the scoring run, so the flag it reads is the flag the board was
    scored under. If goat_scoring cannot be imported (a layout
    without it alongside), returns the pre-Phase-7 weights and
    False — the caller reports that loudly instead of failing
    silently on a stale weight set."""
    if goat_scoring is not None:
        _w = getattr(goat_scoring, "combined_weights", None)
        if _w is not None:
            return _w(), True
    return (0.40, 0.20, 0.15, 0.15, 0.10), False



SNAPSHOT_WINDOW_SECONDS = 3600.0


def snapshot_coherence_violations(vs):
    """R32: one fresh odds snapshot prices the whole board.

    15 Dec 2026 withheld replay: inventory prices stamped 21:02Z
    were spliced with a refresh stamped 01:25Z, so slips priced
    off two snapshots and the gate withheld the board. Slice C
    item 6 (16 Dec 2026): one fresh snapshot reprices every
    selection, then validate, then book. A board fails when any
    selection is unstamped, carried into the snapshot without a
    reprice, stamped differently on the verdict and its odds
    check, missing a readable checked_at, priced outside the
    snapshot window, or still needs its odds refresh. An unstamped
    board is not a legacy pass: without the stamp there is no
    proof one snapshot priced it."""
    from datetime import datetime, timezone
    problems = []
    sels = [v for v in vs if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"]
    pending = [v for v in sels if v.get("needs_odds_refresh")]
    if pending:
        problems.append(
            "snapshot: %d selection(s) still need odds refresh; "
            "reprice in one snapshot, then validate, before slips "
            "or booking" % len(pending))
    carried = [v for v in sels if v.get("odds_snapshot_carried")]
    if carried:
        problems.append(
            "snapshot: %d selection(s) carried into the snapshot "
            "without repricing; one fresh snapshot must reprice "
            "every selection" % len(carried))
    unstamped = [v for v in sels if not v.get("odds_snapshot_id")]
    if unstamped:
        problems.append(
            "snapshot: %d selection(s) have no odds_snapshot_id; "
            "one fresh snapshot must reprice every selection, "
            "then validate, before slips or booking"
            % len(unstamped))
    mismatched = []
    for v in sels:
        check = v.get("odds_check") \
            if isinstance(v.get("odds_check"), dict) else {}
        if v.get("odds_snapshot_id") and \
                check.get("snapshot_id") != v.get("odds_snapshot_id"):
            mismatched.append(v)
    if mismatched:
        problems.append(
            "snapshot: %d selection(s) have an odds_check snapshot "
            "that does not match the verdict snapshot; the price "
            "was not taken from the stamped snapshot"
            % len(mismatched))
    ids = {v.get("odds_snapshot_id") for v in sels
           if v.get("odds_snapshot_id")}
    if len(ids) > 1:
        problems.append(
            "snapshot: mixed odds snapshot ids %s; one fresh "
            "snapshot must price the board" % sorted(ids))
    times = []
    unreadable = 0
    for v in sels:
        checked = (v.get("odds_check") or {}).get("checked_at") \
            if isinstance(v.get("odds_check"), dict) else None
        if not checked:
            unreadable += 1
            continue
        try:
            parsed = datetime.fromisoformat(
                str(checked).replace("Z", "+00:00"))
        except ValueError:
            unreadable += 1
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        times.append(parsed)
    if unreadable:
        problems.append(
            "snapshot: %d selection(s) have no readable "
            "odds_check.checked_at; every repriced selection "
            "must carry its snapshot time" % unreadable)
    if len(times) > 1:
        spread = (max(times) - min(times)).total_seconds()
        if spread > SNAPSHOT_WINDOW_SECONDS:
            problems.append(
                "snapshot: selection odds span %.1f hours "
                "(%s to %s), over the %.0f-minute snapshot window; "
                "take one fresh odds snapshot, reprice every "
                "selection, then validate"
                % (spread / 3600.0, min(times).isoformat(),
                   max(times).isoformat(),
                   SNAPSHOT_WINDOW_SECONDS / 60.0))
    return problems


def evidence_floor_failures(verdicts):
    """R33 evidence floors on the shipped artefact (items 8-9).

    News delta must be zero when verified news rows are zero, and
    any preview count stated in the rationale must equal the
    previews_found field it was generated from. Returns failure
    strings; empty means the floors hold.
    """
    fails = []

    def _finite(x):
        # Finding 7: strings coerce, bool/NaN/inf never pass as
        # numbers (a NaN delta compared False and slipped through).
        n = _num(x)
        return n if n is not None and n == n \
            and abs(n) != float("inf") else None

    for v in verdicts or []:
        # Finding 9: NO_BET rationales ship too, so they floor too.
        if not isinstance(v, dict) \
                or v.get("verdict") not in ("SELECTION", "NO_BET"):
            continue
        who = "%s v %s" % (v.get("home"), v.get("away"))
        raw_delta = v.get("news_delta_pts")
        delta = _finite(raw_delta)
        verified = _finite(v.get("news_rows_verified"))
        if raw_delta is not None and delta is None:
            fails.append(
                "R33 evidence floor: news delta %r is not a "
                "finite number: %s" % (raw_delta, who))
        elif delta is not None and abs(delta) > 1e-9 \
                and not (verified is not None and verified > 0):
            fails.append(
                "R33 evidence floor: news delta %s with zero "
                "verified news rows: %s" % (delta, who))
        rationale = str(v.get("rationale") or "")
        stated = []
        for pattern in (
                r"[Pp]reviews:?\s*\(?\s*(\d+)\s+found",
                r"previews_found\s*=\s*(\d+)",
                r"[Pp]reviews found:?\s*(\d+)",
                r"(\d+)\s+previews found",
                r"[Pp]review count:?\s*(\d+)"):
            stated += [int(x) for x in
                       re.findall(pattern, rationale)]
        field = _finite(v.get("previews_found"))
        # Finding 8: a stated count with no usable field, a
        # non-integer field, or "not available" beside a numeric
        # field all disagree with the one field of truth.
        unavailable = bool(re.search(
            r"[Pp]reviews found:?\s*Not publicly available",
            rationale))
        if stated and (field is None or field != int(field)
                       or any(x != int(field) for x in stated)):
            fails.append(
                "R33 evidence floor: preview count in rationale %s "
                "disagrees with previews_found %s: %s"
                % (stated, v.get("previews_found"), who))
        elif unavailable and field is not None:
            fails.append(
                "R33 evidence floor: preview count in rationale "
                "says Not publicly available but previews_found "
                "is %s: %s" % (v.get("previews_found"), who))
    return fails


def main():
    args = sys.argv[1:]
    # Positional form: verdicts.json [slips.json] [events.json]; flag form:
    # verdicts.json [--slips f] [--events f]. Flags win over positionals.
    # B1: optional [--story-verdicts story_verdicts.json] [--benchmark f].
    pos, slips_path, events_path = [], None, None
    record_out = None
    story_path = benchmark_path = None  # B1: always initialised (a plain
    # v3 board run must never hit an uninitialised-variable NameError).
    i = 0
    while i < len(args):
        if args[i] == "--slips" and i + 1 < len(args):
            slips_path = args[i + 1]
            i += 2
        elif args[i] == "--events" and i + 1 < len(args):
            events_path = args[i + 1]
            i += 2
        elif args[i] == "--story-verdicts" and i + 1 < len(args):
            story_path = args[i + 1]
            i += 2
        elif args[i] == "--benchmark" and i + 1 < len(args):
            benchmark_path = args[i + 1]
            i += 2
        elif args[i] == "--record-out" and i + 1 < len(args):
            record_out = args[i + 1]
            i += 2
        elif args[i].startswith("--"):
            print(f"validate_board: unknown option {args[i]}")
            return 2
        else:
            pos.append(args[i])
            i += 1
    if not pos:
        print("usage: validate_board.py verdicts.json [--slips slips.json] [--events events.json]")
        return 2
    if record_out:
        try:
            import generation_producers as _gp_quarantine
            _gp_quarantine.quarantine_stale_record(record_out)
        except Exception:
            pass
    if slips_path is None and len(pos) > 1:
        slips_path = pos[1]
    if events_path is None and len(pos) > 2:
        events_path = pos[2]

    fails, warns = [], []

    # Phase 7 (10 Dec 2026): R22 recomputes with the live Rule-22
    # weights from the single home. If the home is unavailable the
    # fallback weights apply and the run says so loudly below (a
    # WARN finding, not a silent stale weight set).
    r22_weights, r22_from_home = _r22_weights()
    if not r22_from_home:
        warns.append("R22 weights source unavailable (goat_scoring "
                     "import failed); recomputing with the pre-Phase-7 "
                     "weights 0.40/0.20/0.15/0.15/0.10")

    def fail(msg):
        fails.append(msg)

    try:
        with open(pos[0], encoding="utf-8") as f:
            v = json.load(f)
    except Exception as e:
        print(f"validate_board: cannot read verdicts file {pos[0]}: {e}")
        print("RESULT: FAIL — do not book")
        return 1
    if isinstance(v, list):
        vs = v
    elif isinstance(v, dict) and isinstance(v.get("verdicts"), list):
        vs = v["verdicts"]
    else:
        print("validate_board: verdicts file is not a list and has no 'verdicts' list")
        print("RESULT: FAIL — do not book")
        return 1
    if not vs:
        print("validate_board: no verdicts in the file")
        print("RESULT: FAIL — do not book")
        return 1

    sl = None
    if slips_path:
        try:
            with open(slips_path, encoding="utf-8") as f:
                sl = json.load(f)
        except Exception as e:
            print(f"validate_board: cannot read slips file {slips_path}: {e}")
            print("RESULT: FAIL — do not book")
            return 1

    ev_by_id = {}
    if events_path:
        try:
            # F-339: stream slim rows; whole-loading 774MB events.json
            # OOM-killed this validator under the checklist (exit -9).
            # F-341: prefer the sha256-bound slim index (written by
            # acquire.py / refreshed by run_checklist.py); any index
            # miss falls back to the streaming parse, and supplied-
            # but-unreadable events still fail closed below.
            import fixture_stream
            ev_list, _ev_source = \
                fixture_stream.load_gate_events_cached(events_path)
            if not ev_list:
                raise ValueError("no events streamed from file")
            ev_by_id = {e.get("eventId"): e for e in ev_list
                        if isinstance(e, dict) and e.get("eventId")}
        except Exception as e:
            # Fail closed: supplied-but-unreadable events must never
            # PASS with the R21 packet cross-check silently disabled.
            print(f"validate_board: cannot read events file {events_path}: {e}")
            print("RESULT: FAIL — do not book")
            return 1

    # R11 identity: every verdict keyed by a unique sr:match eventId.
    byid = {}
    for x in vs:
        if not isinstance(x, dict):
            fail("R11: a verdict is not an object")
            continue
        eid = x.get("eventId")
        if not eid:
            fail(f"R11: verdict without an eventId: {x.get('home')} v {x.get('away')}")
        elif eid in byid:
            fail(f"R11: duplicate eventId {eid} in the verdicts file")
        else:
            byid[eid] = x

    slip_ids = set()
    if sl is not None:
        for name, legs in slip_categories(sl):
            if legs is None:
                fail(f"R26: malformed slip entry {name!r} in the slips file")
                continue
            for leg in legs:
                eid = leg_event_id(leg)
                if eid:
                    slip_ids.add(eid)

    # R34 grading preflight (lane 115, 25 Dec 2026): resolve every
    # selected pick and every slip leg through the grading adapter
    # before booking or delivery, so a market with no grading rule
    # stops the board here instead of stopping scoring after the
    # match. Unmapped and malformed shapes FAIL as hard incidents
    # and the signed pick is never dropped, swapped or rewritten
    # to pass. Known shapes with no result-feed basis stay selected
    # and WARN with the missing basis named. A missing preflight
    # module fails closed for the same reason.
    try:
        import grading_preflight as _grading_preflight
        _preflight = _grading_preflight.assess_board(
            verdicts=vs, slips=sl)
        for _line in _grading_preflight.format_lines(_preflight):
            if _line.startswith(
                    "Grading preflight known not gradeable:"):
                warns.append("R34 " + _line)
            elif _line.startswith(
                    "Grading preflight hard incident"):
                fail("R34 " + _line)
            else:
                print("R34 " + _line)
    except Exception as _preflight_error:  # fail closed, named
        fail("R34 grading preflight could not resolve selected "
             "picks through the grading adapter before booking "
             "(%s: %s), so the board must not book"
             % (type(_preflight_error).__name__, _preflight_error))

    # Slice 2 parity gate (15 Dec audit; clean floor set 16 Dec
    # 09:15 WAT, Peter): no shipped leg absent from the verdicts
    # without a passing parity record; clean slips exclude legs
    # failing the clean gate (push-corrected lb_ev below -0.218,
    # or lb_ev missing);
    # Lottery keeps them labelled.
    if sl is not None:
        try:
            import leg_parity as _parity
            _display_to_cat = {
                "Lottery ticket": "lottery_ticket",
                "Top 5": "top_5", "3 odds": "three_odds",
                "Goal Rush": "goal_rush", "100 odds": "hundred_odds",
                "1000 odds": "thousand_odds",
                "20,000 odds": "twenty_thousand_odds",
                "Defensible 10": "defensible_10",
                "Match result 10": "match_result_10",
                "Halves 10": "halves_10", "Corners 10": "corners_10",
                "xG 10": "xg_10", "NONSENIOR": "nonsenior",
                "Steady 2": "steady_2", "Steady 5": "steady_5",
                "Bold 10": "bold_10", "Bold 20": "bold_20",
                "Long 50": "long_50", "Long 100+": "long_100",
                "Value Picks": "value_picks",
                "Banker Treble": "banker_treble",
                "Clean Sheet": "clean_sheet",
                "Overnight": "overnight"}
            _slips = []
            if isinstance(sl, dict) and isinstance(
                    sl.get("slips"), list):
                for _s in sl["slips"]:
                    if isinstance(_s, dict):
                        _slips.append({
                            "name": _s.get("name"),
                            "category": _s.get("category") or
                            _display_to_cat.get(_s.get("name"),
                                                _s.get("name")),
                            "legs": [l for l in _s.get("legs") or []
                                     if isinstance(l, dict)],
                            "notes": _s.get("notes") or [],
                            "note": _s.get("note") or ""})
            else:
                for _name, _legs in slip_categories(sl):
                    if _legs:
                        _slips.append({
                            "name": _name,
                            "category": _display_to_cat.get(
                                _name, _name),
                            "legs": [l for l in _legs
                                     if isinstance(l, dict)],
                            "notes": []})
            # No category filter: split parts (top_5_part1) and
            # unknown/custom slips are judged too, unknown as
            # clean (leg_parity doctrine). Filtering them out let
            # a split or renamed slip escape R31 entirely
            # (Slice A, 16 Dec). A split part inherits its base
            # category, so lottery_part1 stays label-only.
            for _s in _slips:
                _cat = str(_s.get("category") or "")
                _base = re.sub(r"_part\d+$", "", _cat)
                if _base in (_parity.CLEAN_CATEGORIES |
                             _parity.LABEL_ONLY_CATEGORIES):
                    _s["category"] = _base
            for _violation in _parity.audit_shipped_legs(_slips, vs):
                fail("R31 parity: " + _violation)
        except ImportError:
            fail("R31 parity: leg_parity module absent; shipped-leg "
                 "parity cannot be verified")

    data_voids = []

    # R27 Batch A board gate (11 Dec 2026, F-310), structural: no shipped
    # selection below the 40% confidence floor, with negative value edge,
    # with raw edge over the 25-point sanity cap, or against the story
    # lean without a written data-backed reason; reason text names the
    # shipped market/outcome; NO_BET records carry no market/confidence
    # and always carry a written reason. Single home: board_gate.py.
    # D-63 C1: unverified story odds never ship. A SELECTION whose
    # odds_check exists with book_odds None was priced from a story
    # price the book never confirmed; that is a structural FAIL even
    # out of slip. No odds_check field at all (legacy/other paths,
    # where the check was never recorded on the verdict) does not
    # fail here.
    for _v in vs:
        if not isinstance(_v, dict) or _v.get("verdict") != "SELECTION":
            continue
        if "odds_check" not in _v or _v.get("odds_check") is None:
            continue
        _oc = _v.get("odds_check")
        _book = _oc.get("book_odds") if isinstance(_oc, dict) else None
        if _book is None:
            _msg = ("R27 %s v %s (%s): shipped selection has unverified "
                    "story odds (odds_check book_odds is None) — %s %s "
                    "@%s was never verified against the book"
                    % (_v.get("home"), _v.get("away"), _v.get("eventId"),
                       _v.get("market"), _v.get("outcome"), _v.get("odds")))
            # F-348: board-only labelled legs do not ship to slips;
            # unverified odds are part of their label record (WARN).
            if gate_labels_of(_v):
                warns.append(_msg + labelled_note(_v))
            else:
                fail(_msg)
    for _msg in snapshot_coherence_violations(vs):
        fail("R32 " + _msg)
    # R29 snapshot BEFORE R27: board_gate.selection_violations stamps
    # story_disagrees truthfully onto the verdict as a side effect, so
    # reading story violations after R27 could never see
    # story_disagrees_untruthful — the dishonesty check was dead code
    # (root-cause defect, 14 Dec 2026). Snapshot first, judge later.
    _r29_snapshot = None
    try:
        import story_gate as _sg_snapshot
        _r29_snapshot = [(_v, _sg_snapshot.violations(_v)) for _v in vs]
    except ImportError:
        _r29_snapshot = None
    try:
        import board_gate as _board_gate
        # F-351 C-plus: labelled gate violations WARN (penalty-
        # ranked, aligned with R29/R30); unlabelled violations and
        # structural defects FAIL. reason_findings is the single
        # severity home; older board_gate copies fall back to
        # FAIL-only reason_mismatches.
        if hasattr(_board_gate, "reason_findings"):
            _doctrine_ids = {str(_v.get("eventId")): doctrine_marker_of(_v)
                             for _v in vs if isinstance(_v, dict)
                             and doctrine_marker_of(_v)}
            for _severity, _msg in _board_gate.reason_findings(vs):
                if _severity == "WARN":
                    warns.append("R27 " + _msg)
                    continue
                # Live global-argmax doctrine (14 Dec 2026): a story
                # deviation on a doctrine-marked pick is labelled by
                # the marker; board_gate only knows gate_labels, so
                # route it here. Every non-story R27 FAIL is untouched.
                _m = re.search(r"violates (story_unaligned|no_story_pick|"
                               r"odds_implied_only)\b", _msg)
                _marker = next((mk for eid, mk in _doctrine_ids.items()
                                if "(%s)" % eid in _msg), None)
                if _m and _marker:
                    warns.append("R27 " + _msg.replace(
                        " [unlabelled violation]",
                        " [labelled, doctrine:%s]" % _marker))
                else:
                    fail("R27 " + _msg)
        else:
            for _msg in _board_gate.reason_mismatches(vs):
                fail("R27 " + _msg)
    except ImportError:
        fail("R27 board_gate.py unavailable — Batch A gate cannot be "
             "verified, do not book")

    # R28 corners line-exact (F-328). Per-selection so F-348 severity
    # can route: labelled board-only legs WARN, shipping legs FAIL.
    _corners_allowed = False
    try:
        import corners_pricing as _cp
        _corners_allowed = _cp.slip_allowed()
        for _v in vs:
            if not isinstance(_v, dict) or _v.get("verdict") != "SELECTION":
                continue
            for _msg in _cp.line_exact_violations([_v]):
                if gate_labels_of(_v):
                    warns.append("R28 " + _msg + labelled_note(_v))
                else:
                    fail("R28 " + _msg)
    except ImportError:
        fail("R28 corners_pricing unavailable — line-exact check "
             "cannot be verified, do not book")

    # R28b corners gate (15 Dec 2026; proof bar added 16 Dec): no
    # plain corners SELECTION at verdict level unless flag ON and
    # the recorded proof bar passes (corners_pricing.slip_allowed;
    # env flag alone slips nothing). Shadow-labelled corners
    # (corners_shadow + corners_flag_off_shadow gate label) WARN;
    # unlabelled corners FAIL, however clean the rest of the pick.
    if not _corners_allowed:
        for _v in vs:
            if not isinstance(_v, dict) or _v.get("verdict") != "SELECTION":
                continue
            _fam = str(_v.get("market_family") or "").lower()
            if _fam != "corners" and "corner" not in str(
                    _v.get("market") or "").lower():
                continue
            _msg = ("R28b %s v %s (%s): corners selection %s %s while "
                    "corners flag OFF" % (
                        _v.get("home"), _v.get("away"), _v.get("eventId"),
                        _v.get("market"), _v.get("outcome")))
            if _v.get("corners_shadow") and \
                    "corners_flag_off_shadow" in gate_labels_of(_v):
                warns.append(_msg + " [shadow-labelled, never a slip leg]")
            else:
                fail(_msg + " [unlabelled corners verdict leak]")

    # R30 eligibility coherence (C-plus): every SELECTION is
    # slip-eligible; labels are penalty only and may ship in slips
    # with labels printed. slip_eligible=False is incoherent.
    for _v in vs:
        if not isinstance(_v, dict) or _v.get("verdict") != "SELECTION":
            continue
        if "slip_eligible" not in _v:
            continue
        _tag = "%s v %s (%s)" % (_v.get("home"), _v.get("away"),
                                 _v.get("eventId"))
        if _v.get("slip_eligible") is not True and not (
                _v.get("edge_suppressed")
                and _v.get("edge_suppressed_reason")):
            # A suppressed edge claim is the one coherent reason
            # a selection is not slip eligible: R33 requires it,
            # and the suppressed claim bars every slip. 22 Dec
            # 2026 R30 and R33 contradicted each other on this
            # shape and withheld the board either way.
            fail("R30 %s: slip_eligible=%r — C-plus every assigned "
                 "selection may make slips (labels penalty only)"
                 % (_tag, _v.get("slip_eligible")))

    # R29 story gate (F-331) under live global-argmax doctrine
    # (Peter override, 14 Dec 2026): story assignment no longer gates
    # the pick, so a story deviation is a labelled record, not a
    # defect — WHEN it is labelled. Root cause of the 12 unlabelled
    # violations (14 Dec, 6 early fixtures): severity routing WARNed
    # unconditionally and labelled_note printed even with empty
    # labels, so unlabelled deviations shipped silently. Now mirrors
    # R27 exactly: violation in gate_labels, or a doctrine marker
    # (doctrine_marker_of), WARNs labelled; unlabelled FAILs.
    # story_disagrees_untruthful is dishonesty, always FAIL.
    try:
        import story_gate as _story_gate
        _r29_rows = (_r29_snapshot if _r29_snapshot is not None
                     else [(_v, _story_gate.violations(_v)) for _v in vs])
        for _v, _viols in _r29_rows:
            for _viol in _viols:
                _msg=("R29 %s v %s (%s): %s — %s %s (C-plus label)"
                     % (_v.get("home"), _v.get("away"), _v.get("eventId"),
                        _viol, _v.get("market"), _v.get("outcome")))
                if _viol == "story_disagrees_untruthful":
                    fail(_msg)
                elif _viol in gate_labels_of(_v):
                    warns.append(_msg + labelled_note(_v))
                elif doctrine_marker_of(_v):
                    warns.append(_msg + " [labelled, doctrine:%s]"
                                 % doctrine_marker_of(_v))
                else:
                    fail(_msg + " [unlabelled violation]")
        _rates = _story_gate.board_rates(vs)
        print("R29 story rates: exact %s/%s, fallthrough-only %s, "
              "aligned %s/%s, disagrees %s, pivoted %s "
              "(unrecorded %s), self-check agree %s/%s"
              % (_rates["story_exact_match"], _rates["selections"],
                 _rates.get("story_fallthrough_only"),
                 _rates["story_aligned"], _rates["selections"],
                 _rates.get("story_disagrees"), _rates.get("pivoted"),
                 _rates.get("pivoted_unrecorded"),
                 _rates["selfcheck_agree"], _rates["selections"]))
    except ImportError:
        fail("R29 story_gate.py unavailable — story gate cannot be "
             "verified, do not book")

    def report(msg, in_slip):
        (fails if in_slip else warns).append(msg)

    for x in vs:
        if not isinstance(x, dict):
            continue
        tag = f"{x.get('home')} v {x.get('away')} ({x.get('eventId')})"
        in_slip = x.get("eventId") in slip_ids
        # NE6 fix 8 backstop: a placeholder 11111111 verdict is
        # a structural FAIL unless it stands as the named
        # phantom no-bet exclusion, priced markets and bindable
        # stamps notwithstanding. It must never be a selection
        # or a slip leg.
        if _is_phantom(x.get("eventId")) and not \
                _is_named_phantom_no_bet(x, in_slip=in_slip):
            fail(f"R11 {tag}: phantom 11111111 eventId (no Sportradar "
                 f"record) is not a named phantom_11111111 no-bet "
                 f"exclusion - never a selection, do not book")
            continue
        try:
            verdict = x.get("verdict")
            if verdict not in ("SELECTION", "NO_BET"):
                fail(f"R21 {tag}: verdict field is {verdict!r}, not SELECTION or NO_BET")
                continue
            if verdict == "NO_BET":
                code = x.get("no_bet_reason_code")
                reason = (x.get("no_bet_reason") or "").lower()
                if code is not None:
                    _prefix = re.match(
                        r"\s*no bet \(([a-z0-9_]+)\):", reason)
                    if _prefix and _prefix.group(1) != code:
                        fail(f"R21 {tag}: no_bet_reason prefix "
                             f"{_prefix.group(1)!r} does not match "
                             f"no_bet_reason_code {code!r}")
                    if code == "nonsenior_thin":
                        # D-42 hard gate: a thin non-senior fixture
                        # must stay NO_BET (R32 FAILs it shipped),
                        # so the code is a C-plus exception only
                        # when the fixture really is non-senior
                        # with Data < 40 (15 Dec final board: R21
                        # and R32 contradicted each other).
                        _bd = x.get("score_breakdown") or {}
                        _data = _num(_bd.get("data")) if isinstance(
                            _bd, dict) else None
                        if _data is None:
                            _data = _num(x.get("data_score_published"))
                        # One D-42 definition: the competition
                        # class from goat_merge, the same class
                        # the R32 hard gate judges, not the level
                        # label alone. 22 Dec 2026 a development
                        # fixture labelled Senior was failed here
                        # and gated there by two definitions.
                        try:
                            import goat_merge as _gm21
                            _cls21, _why21 = _gm21.d42_classify(x)
                            _nonsenior21 = _cls21 != "senior"
                        except Exception:
                            _nonsenior21 = (
                                x.get("level") or "Senior") != "Senior"
                        # An early pass No bet was gated at early
                        # time on the legacy verdict score. Story
                        # propagation later publishes the higher
                        # core enrichment score, which must not
                        # rewrite the early gate decision into a
                        # validator failure on the main board. The
                        # exemption still needs a non-senior class
                        # and a recorded legacy score under 40. A
                        # legacy score of zero is thin data, not a
                        # missing score, and a senior fixture never
                        # earns this code at any gate time.
                        _legacy21 = _num(
                            x.get("verdict_data_score"))
                        _early_thin = (
                            _nonsenior21
                            and x.get("early_pass_done") is True
                            and _legacy21 is not None
                            and _legacy21 < 40)
                        if _early_thin:
                            pass
                        elif not _nonsenior21 \
                                or _data is None or _data >= 40:
                            fail(f"R21 {tag}: no_bet_reason_code "
                                 f"'nonsenior_thin' but level is "
                                 f"{x.get('level')!r} with Data "
                                 f"{_data} (D-42 needs non-senior "
                                 f"and Data < 40)")
                    elif code == "phantom_11111111" and \
                            _is_phantom(x.get("eventId")):
                        pass  # named phantom exclusion, R11 shape
                    elif code not in {"kicked_off","buffer","no_markets","srl","no_data","data_void"}:
                        fail(f"R21 {tag}: no_bet_reason_code {code!r} not a C-plus exception (kicked-off/no-markets/no-data/SRL/phantom/D-42 nonsenior-thin only)")
                    else:
                        if code == "data_void":
                            data_voids.append(tag)
                        _r21_cross_check(code, x, ev_by_id, tag, fail)
                else:
                    # No structured code. From the 2 Dec run this is a
                    # FAIL (plan §6 rule 21): a free-text reason is not
                    # machine-checkable, so the no-bet cannot be verified
                    # against the packet. The 1 Dec board predates codes
                    # and is the last board the WARN migration path covered.
                    if "data void" in reason:
                        data_voids.append(tag)
                    if not any(k in reason for k in ("kick", "started", "no market", "srl", "buffer", "data void")):
                        fail(f"R21 {tag}: no-bet with no structured code and a reason "
                             f"outside the allowed set: {x.get('no_bet_reason')!r}")
                    else:
                        fail(f"R21 {tag}: no structured no_bet_reason_code (rule 21 requires one)")
                continue

            # --- SELECTION checks ---
            # R17 HARD (rule 17, restored 14 Dec 2026): any Under
            # selection FAILs, labelled or not. The constrained
            # argmax pivots Under argmaxes to the best non-Under
            # candidate; a shipped Under means that pivot was bypassed.
            if is_under(x):
                fail(f"R17 {tag}: Under-direction selection "
                     f"{x.get('market')} {x.get('outcome')} @{x.get('odds')} "
                     f"(rule 17 never-Under HARD FAIL)")

            bd = x.get("score_breakdown") or {}
            if not bd:
                report(f"R22 {tag}: SELECTION has a combined_score but no score_breakdown (cannot verify)", in_slip)
            else:
                bad = [k for k, vv in bd.items() if k != "weights"
                       and (not isinstance(vv, (int, float)) or isinstance(vv, bool) or not (0 <= vv <= 100))]
                cs = _num(x.get("combined_score"))
                if bad:
                    report(f"R22 {tag}: score_breakdown components out of range [0,100]: {bad}", in_slip)
                elif cs is None:
                    report(f"R22 {tag}: SELECTION has a score_breakdown but no combined_score", in_slip)
                elif cs < 0 or cs > 100:
                    report(f"R22 {tag}: combined_score {cs} outside [0,100]", in_slip)
                else:
                    # F-212 (5 Dec 2026): D-c/C1 weights — 0.40 Edge / 0.20
                    # Confidence (landed, Peter-approved); the old 0.30/0.30
                    # Rule 22 weights are superseded. Phase 7 (10 Dec
                    # 2026): the weights come from the single home
                    # (_r22_weights, i.e. goat_scoring.combined_weights)
                    # — LowVar 0.15 with the flag OFF, 0.00 with it ON.
                    # Never a local copy: the F-212 desync must not recur.
                    # F-354: stamped weights win over the shell env.
                    _sw = bd.get("weights") if isinstance(
                        bd.get("weights"), dict) else None
                    if _sw and all(isinstance(_sw.get(k), (int, float))
                                   for k in ("edge", "confidence",
                                             "data", "lowvar", "news")):
                        w_e, w_c, w_d, w_l, w_n = (
                            _sw["edge"], _sw["confidence"], _sw["data"],
                            _sw["lowvar"], _sw["news"])
                    else:
                        w_e, w_c, w_d, w_l, w_n = r22_weights
                    recomputed = (w_e * bd.get("edge", 0) + w_c * bd.get("confidence", 0)
                                  + w_d * bd.get("data", 0) + w_l * bd.get("lowvar", 0)
                                  + w_n * bd.get("news", 0))
                    if abs(recomputed - cs) > 0.5:
                        _msg = (f"R22 {tag}: combined_score {cs} != "
                                f"recomputed {recomputed:.2f}")
                        # F-348: labelled board-only selections are
                        # scored separately (combined_score_labelled);
                        # a stale breakdown there is a WARN record,
                        # not a board withhold. Eligible/in-slip and
                        # legacy (no eligibility record) stay FAIL.
                        if gate_labels_of(x):
                            warns.append(_msg + labelled_note(x))
                        else:
                            fail(_msg)

            # FIX-FIRST (review F10): normalise the family comparison.
            market, fam = (x.get("market") or "",
                           (x.get("market_family") or "").strip().lower())
            # Fix 4 (5 Dec 2026): the market-name fallback is only for
            # verdicts with no market_family (early-pass legs). A verdict
            # with an explicit family is classified by that family alone:
            # the 2H Double Chance family is non-EV (its rule-25 EV edge
            # is undefined — no full-match p_win/p_draw for a half), so
            # it must NOT be fed to the full-match DC EV check below.
            is_dnb = fam == "draw_no_bet" or (not fam and "draw no bet" in market.lower())
            is_dc = fam == "double_chance" or (not fam and "double chance" in market.lower())
            if is_dnb:
                _check_dnb(x, tag, in_slip, report)
            if is_dc:
                _check_dc(x, tag, in_slip, report)
            _check_pricing_ev(x, tag, in_slip, report)

            if "Win Either Half" in market:
                p1, p2 = _num(x.get("p_win_h1")), _num(x.get("p_win_h2"))
                if p1 is None or p2 is None:
                    report(f"R13 {tag}: Win Either Half verdict lacks structured p_win_h1/p_win_h2", in_slip)
                elif not (0 <= p1 <= 1) or not (0 <= p2 <= 1):
                    # A half-win rate outside [0, 1] is a percent recorded
                    # as a probability (or a typo) — the implied match-win
                    # from it is meaningless, so the cross-check cannot run.
                    report(f"R13 {tag}: Win Either Half half-win rates out of range "
                           f"(p_win_h1={p1}, p_win_h2={p2}; need 0 <= p <= 1)", in_slip)
                else:
                    pm = _num(x.get("p_win_match"))
                    if pm is not None and not (0 <= pm <= 1):
                        # Same hole as the half-win rates: p_win_match=28.7
                        # (a percent) would make the 1X2 win 2870%, so the
                        # gap could never exceed 10 pts and the check could
                        # never fail. A value outside [0, 1] is a finding,
                        # same as the R25 probability bounds.
                        report(f"R13 {tag}: p_win_match {pm} out of range [0, 1] — "
                               f"a percent recorded as a probability (cannot cross-check)", in_slip)
                    else:
                        implied = implied_match_win_from_halves(p1, p2)
                        w1x2 = parse_1x2_win(x)
                        if w1x2 is None:
                            report(f"R13 {tag}: half-win rates H1 {p1:.0%}/H2 {p2:.0%} recorded but the "
                                   f"1X2 win probability cannot be parsed (cannot cross-check)", in_slip)
                        elif implied - w1x2 > 10:
                            report(f"R13 {tag}: half-win rates H1 {p1:.0%}/H2 {p2:.0%} imply a ~{implied:.0f}% "
                                   f"match win vs the 1X2's {w1x2:.0f}% (gap {implied - w1x2:.0f} pts) — re-derive", in_slip)

            if (not x.get("market_id") or x.get("outcome") is None
                    or x.get("specifier") is None):
                report(f"R24 {tag}: missing bookAs fields "
                       f"(market_id={x.get('market_id')!r}, specifier={x.get('specifier')!r}, "
                       f"outcome={x.get('outcome')!r}) — a missing specifier key is a failure; "
                       f"an empty string is valid for a line-free market", in_slip)
        except Exception as e:
            # A verdict that raises while being checked is a FAIL, never a
            # crash and never a silent pass.
            fail(f"R26 {tag}: validator error on this verdict ({type(e).__name__}: {e})")

    if len(data_voids) > 2:
        warns.append(f"R21: {len(data_voids)} data-void no-bets disclosed: {data_voids}")

    # --- B1 story rules (V-S1..V-C1, story_validator.py) ----------------
    # Runs only when story verdicts are present: either the verdicts file
    # itself carries "story" fields (merged board), or --story-verdicts
    # points at story_verdicts.json. A v3 board with neither is untouched.
    story_vs = [v for v in vs if isinstance(v, dict) and "story" in v]
    story_doc = None
    if not story_vs and story_path:
        try:
            with open(story_path, encoding="utf-8") as f:
                story_doc = json.load(f)
            if isinstance(story_doc, dict) and isinstance(story_doc.get("verdicts"), list):
                story_vs = story_doc["verdicts"]
        except Exception as e:
            fail(f"V-S0: cannot read story verdicts {story_path}: {e}")
    if story_vs:
        try:
            from story_validator import check_story_rules
        except ImportError:
            check_story_rules = None
        if check_story_rules is None:
            fail("V-S0: story_validator.py not importable (B1 not integrated)")
        else:
            bench = None
            if benchmark_path:
                try:
                    with open(benchmark_path, encoding="utf-8") as f:
                        bench = json.load(f)
                except Exception as e:
                    fail(f"V-B1: cannot read benchmark {benchmark_path}: {e}")
            # F-348: story verdicts cover every analysed fixture,
            # the board only the shipped ones. Gate findings
            # (V-L1/V-L2 etc.) on off-board or labelled board-only
            # fixtures are WARN records; on eligible/in-slip board
            # fixtures they stay FAIL. Slips in story_validator's
            # V-N1 shape are name->legs; the daily slips doc is
            # normalised by slip_categories first.
            _story_slips = None
            if sl is not None:
                _story_slips = {name: legs for name, legs
                                in slip_categories(sl) if legs}
            s_fails, s_warns = check_story_rules(
                story_vs, slips=_story_slips, benchmark=bench,
                board_ids=set(byid),
                labelled_ids={v.get("eventId") for v in vs
                              if is_labelled_board_only(v, slip_ids)})
            fails.extend(s_fails)
            warns.extend(s_warns)

    if sl is not None:
        for name, legs in slip_categories(sl):
            if legs is None:
                continue
            for leg in legs:
                try:
                    _check_slip_leg(name, leg, byid, fail)
                except Exception as e:
                    fail(f"R26 slip {name}: validator error on leg {leg!r} "
                         f"({type(e).__name__}: {e})")

    # R31 slip league audit: Peter named goal-rich leagues first
    # in the slip builder only (24 Dec 2026 correction). Every
    # other league is neutral, never demoted or watchlisted. The
    # validator has no eligible pool, so bypass is not judged here.
    # A shipped goals_rich stamp that disagrees with the named
    # registry FAILs as stale evidence; missing stamps and unknown
    # country for an ambiguous named league WARN. A neutral league
    # not resolving in the named registry is normal, not a finding.
    # The per-slip class summary always prints.
    if sl is not None:
        try:
            import slip_league_audit as _sla
            _audit = _sla.audit_slips(sl, pool=None)
            for _name in sorted(_audit["slips"]):
                _row = _audit["slips"][_name]
                print("R31 %s: %d leg(s), priority classes %s, "
                      "resolved %d, unresolved %d, unknown "
                      "country %d" % (_name, _row["legs"],
                                      _row["priority_classes"],
                                      _row["resolved"],
                                      len(_row["unresolved"]),
                                      len(_row["unknown_country"])))
            for _f in _audit["findings"]:
                _msg = "R31 %s" % _f["message"]
                if _f["severity"] == "FAIL":
                    fail(_msg)
                else:
                    warns.append(_msg)
        except Exception as e:
            fail("R31 slip_league_audit unavailable (%s: %s): "
                 "named-list priority cannot be verified, do not book"
                 % (type(e).__name__, e))

    # R32 D-42 hard gate (15 Dec 2026 audit Phase 1): a shipped
    # SELECTION on a thin non-senior fixture FAILs the board, on
    # every path (merge, early pass, backfill). merge_main converts
    # these to NO_BET; this is the shipped-artefact proof.
    try:
        import goat_merge as _gm32
        for _v in vs:
            if isinstance(_v, dict) and \
                    _gm32.d42_exclusion_code(_v, True):
                fail("R32 D-42 hard gate: thin non-senior selection "
                     "shipped: %s v %s (%s, Data %s < 40)"
                     % (_v.get("home"), _v.get("away"),
                        _v.get("level"),
                        _gm32.d42_data_score(_v)))
    except Exception as e:
        fail("R32 D-42 check unavailable (%s: %s): do not book"
             % (type(e).__name__, e))

    for _msg in evidence_floor_failures(vs):
        fail(_msg)

    # D-19 (10 Dec 2026): calibration freeze — a real board may only be
    # booked from a calibration map frozen before the day's price scrape.
    # Scoped to dated run folders (daily-runs/<YYYY-MM-DD>/): the
    # regression tests run main() on verdicts in temp dirs, which are
    # not boards and carry no freeze file — the check does not apply
    # there. A dated folder with no frozen file, an ambiguous or corrupt
    # one, or a code table that moved after the freeze FAILS the board.
    _run_dir = os.path.dirname(os.path.abspath(pos[0]))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", os.path.basename(_run_dir)):
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import calibration_freeze
            _ok, _reason = calibration_freeze.verify_frozen(_run_dir)
        except Exception as e:
            _ok, _reason = False, ("calibration freeze check error "
                                   "(%s: %s)" % (type(e).__name__, e))
        if not _ok:
            fail("D-19 calibration freeze: %s" % (_reason,))
        else:
            print("validate_board: calibration frozen (%s)" % (_reason,))

    print(f"validate_board: {len(vs)} verdicts checked, {len(fails)} FAIL, {len(warns)} WARN")
    for w in warns:
        print("  WARN " + w)
    for f in fails:
        print("  FAIL " + f)
    print("RESULT: " + ("PASS — board may be booked" if not fails else "FAIL — do not book"))
    if record_out:
        # Producer stamping phase one (lane 133): write the
        # validator record this gate produced and record it in
        # the generation stamp ledger at source. Default
        # behaviour without --record-out is unchanged.
        try:
            import generation_producers as _generation_producers
            _generation = None
            try:
                with open(pos[0], encoding="utf-8") as _handle:
                    _envelope = json.load(_handle)
                if isinstance(_envelope, dict):
                    _generation = _envelope.get("generation_id")
            except Exception:
                _generation = None
            _record = {
                "status": "fail" if fails else "pass",
                "exit_code": 1 if fails else 0,
                "failures": list(fails),
                "warnings": list(warns),
                "withheld": bool(fails),
                "generation_id": _generation,
                "counts": {"verdicts_checked": len(vs)},
            }
            _generation_producers.atomic_write_json(
                record_out, _record)
            _stamp = _generation_producers.record_gate_file(
                "validator", record_out,
                os.path.dirname(os.path.abspath(pos[0])),
                generation_id=_generation)
            if _stamp.get("status") == "refused":
                print("validate_board: producer stamp refused: "
                      "%s" % _stamp.get("reason"))
                return 1
        except Exception as _stamp_exc:
            print("validate_board: producer stamp failed: %s"
                  % _stamp_exc)
            return 1
    return 1 if fails else 0


def _ev_expected(x, raw_ev, push_pct):
    """Expected ev_value on its declared basis.

    ev_value is c_hat*odds + P(push) - 100 (metric_definitions,
    15 Dec 2026 audit); coherence_gate stamps ev_basis
    c_hat_plus_push. Checking it against the raw p_win EV edge
    failed truthful boards whenever the calibration discount
    exceeded the tolerance (16 Dec 2026: three R25 FAILs where
    ev_value exactly matched the c_hat basis). Records without
    the stamp keep the raw rule-25 EV check."""
    c_hat = _num(x.get("c_hat"))
    odds = _num(x.get("odds"))
    if x.get("ev_basis") in ("c_hat_plus_push", "push_aware_c_hat") \
            and c_hat is not None \
            and odds:
        return c_hat * odds + push_pct - 100.0, "c_hat basis"
    return raw_ev, "raw EV edge"


def _check_pricing_ev(x, tag, in_slip, report):
    """R33 (A5/C4): one push-aware EV everywhere printed or stored.

    Canonical: EV pts = c_hat * odds + P(push) - 100, with
    p_win_pct = c_hat. value_edge = c_hat + P(push)/2 - implied,
    raw_edge = raw_prob - implied, claimed/edge_live follow raw_edge.
    Printed EV (ev_printed_pts, or EV=... pts in dc_basis/rationale)
    must match the same formula. A uniform implied placeholder and
    an unpriced Double Chance edge are blocked claims: FAIL even
    out of slip when the pick is slip eligible, because the claim
    itself is what must not ship. Repair path for reused verdicts:
    goat_pricing.repair_verdict_pricing.
    """
    if _gp is None:
        report(f"R33 {tag}: goat_pricing.py unavailable, EV cannot "
               f"be verified", True)
        return
    claims = {f: _num(x.get(f)) for f in
              ("raw_edge", "value_edge", "edge_live_pts",
               "claimed_raw_edge_pts", "ev_value", "ev_printed_pts")}
    has_claim = any(v is not None for v in claims.values())
    blocked = bool(in_slip or x.get("slip_eligible") is True)
    _fam0 = str(x.get("market_family") or "").strip().lower()
    _mkt0 = str(x.get("market") or "").strip().lower()
    _dc0 = _fam0 == "double_chance" or "double chance" in _mkt0
    if _gp._uniform_implied_in_verdict(x) and has_claim and (
            _dc0 or _fam0 == "1x2" or _mkt0 == "1x2"):
        report(f"R33 {tag}: uniform implied placeholder (34/34/34) "
               f"blocks edge claims, but edge/EV fields are set "
               f"{ {k: v for k, v in claims.items() if v is not None} }",
               blocked)
    _key = x.get("devig_pick_key")
    if has_claim and isinstance(_key, (list, tuple)) and len(_key) == 5:
        _want = [str(x.get(k) or "") for k in
                 ("market", "outcome", "market_id", "specifier")] + [x.get("odds")]
        if list(_key) != _want:
            report(f"R33 {tag}: stale devig_pick_key {_key!r} does "
                   f"not match final pick {_want!r}; reprice from "
                   f"final triple or suppress claim", blocked)
    if x.get("edge_suppressed"):
        if has_claim:
            report(f"R33 {tag}: edge_suppressed but edge/EV claim "
                   f"fields are set", blocked)
        if x.get("slip_eligible") is True:
            report(f"R33 {tag}: edge_suppressed pick is slip eligible",
                   True)
        return
    fam = str(x.get("market_family") or "").strip().lower()
    is_dc = fam == "double_chance" or (
        not fam and "double chance" in str(x.get("market") or "").lower())
    odds, c_hat = _num(x.get("odds")), _num(x.get("c_hat"))
    push = _num(x.get("p_push_pct"))
    if is_dc and has_claim:
        triple = x.get("dc_odds")
        priced = x.get("devig_method_live") == "dc_margin_removed"
        if isinstance(triple, dict):
            try:
                fair = _gp.dc_margin_removed_implied(
                    triple["1X"], triple["12"], triple["X2"])
                key = _gp._DC_OUTCOME_KEY.get(
                    str(x.get("outcome") or "").strip().lower())
                implied = _num(x.get("implied_prob"))
                if key and implied is not None and abs(
                        implied - fair[key] * 100.0) > 0.15:
                    report(f"R33 {tag}: DC implied_prob {implied} != "
                           f"margin-removed {fair[key] * 100.0:.2f} "
                           f"from actual DC odds", blocked)
                # The triple must price the shipped pick. A
                # cover priced at other odds proves the fair
                # chance of that price, never of this pick,
                # even when the implied matches its margin
                # removed fair exactly. Half a cent is the
                # odds tolerance a stamped final price is
                # already judged by.
                cover_odds = _num(triple.get({
                    "p_1x": "1X", "p_12": "12",
                    "p_x2": "X2"}.get(key))) if key else None
                if key and odds is not None \
                        and cover_odds is not None and abs(
                            cover_odds - odds) > 0.005:
                    report(f"R33 {tag}: DC triple cover odds "
                           f"{cover_odds} != shipped odds {odds}; "
                           f"margin-removed proof priced another "
                           f"price", blocked)
                priced = priced and key is not None
            except Exception:
                priced = False
        if not priced:
            report(f"R33 {tag}: Double Chance edge claim is not priced "
                   f"from the actual DC odds triple margin-removed "
                   f"(devig_method_live={x.get('devig_method_live')!r}); "
                   f"price it or suppress the edge with a flag", blocked)
    if odds is None or c_hat is None:
        # Legacy verdicts with no pricing stamp at all (no c_hat, no
        # ev_value, no p_push_pct) predate R33; R25 still covers
        # DNB/DC there. A stamped verdict missing odds/c_hat fails.
        stamped = any(x.get(f) is not None for f in
                      ("c_hat", "ev_value", "p_push_pct", "p_win_pct"))
        if has_claim and stamped:
            report(f"R33 {tag}: edge/EV claim with no odds/c_hat to "
                   f"recompute from", in_slip)
        return
    if push is None:
        # Absent p_push_pct means no push, except on push-capable
        # families where the split must be recorded to verify EV.
        if fam in ("draw_no_bet", "asian_handicap", "handicap",
                   "asian_totals") and has_claim:
            report(f"R33 {tag}: edge/EV claim with no p_push_pct; "
                   f"push-aware EV cannot be verified", in_slip)
            return
        push = 0.0
    p_win = _num(x.get("p_win_pct"))
    if p_win is not None and abs(p_win - c_hat) > 0.15:
        report(f"R33 {tag}: p_win_pct {p_win} != c_hat {c_hat}; one "
               f"win probability feeds EV", in_slip)
    try:
        ev = _gp.push_aware_ev_pts(c_hat / 100.0, push / 100.0, odds)
    except ValueError as e:
        report(f"R33 {tag}: canonical EV undefined ({e})", in_slip)
        return
    for field in ("ev_value", "ev_printed_pts"):
        if claims[field] is not None and abs(claims[field] - ev) > 0.15:
            report(f"R33 {tag}: {field} {claims[field]} != push-aware "
                   f"EV {ev:+.1f} (c_hat {c_hat}%, push {push}%, "
                   f"odds {odds})", in_slip)
    for field in ("dc_basis", "rationale"):
        text = str(x.get(field) or "")
        for m in re.finditer(r"EV=([+-]?[0-9]+(?:\.[0-9]+)?) pts", text):
            if abs(float(m.group(1)) - ev) > 0.15:
                report(f"R33 {tag}: printed EV {m.group(1)} pts in "
                       f"{field} != push-aware EV {ev:+.1f}", in_slip)
    implied = _num(x.get("implied_prob"))
    # Verdicts store implied_prob in percent. A value <= 1 is a legacy
    # fraction with no percent edge claim to recompute; EV checks
    # above still run. Repair stamps percent implied on DC picks.
    if implied is not None and implied > 1.0:
        if claims["value_edge"] is not None:
            want = _gp.value_edge_pts(c_hat, push, implied)
            if abs(claims["value_edge"] - want) > 0.15:
                report(f"R33 {tag}: value_edge {claims['value_edge']} "
                       f"!= {want:+.2f} (c_hat + push/2 - implied)",
                       in_slip)
        raw = _num(x.get("raw_prob"))
        if raw is not None:
            want_raw = raw - implied
            for field in ("raw_edge", "claimed_raw_edge_pts",
                          "edge_live_pts"):
                if claims[field] is not None and abs(
                        claims[field] - want_raw) > 0.15:
                    report(f"R33 {tag}: {field} {claims[field]} != "
                           f"raw_edge {want_raw:+.2f} "
                           f"(raw_prob - implied)", in_slip)


def _check_dnb(x, tag, in_slip, report):
    """R25 DNB by the EV method. Probabilities are bounds-checked before any
    division (p_win = 0 used to crash with ZeroDivisionError)."""
    pw, pd = _num(x.get("p_win")), _num(x.get("p_draw"))
    odds = _num(x.get("odds"))
    if pw is None or pd is None:
        report(f"R25 {tag}: DNB verdict lacks structured p_win/p_draw (cannot verify edge)", in_slip)
        return
    if not (0 < pw <= 1) or not (0 <= pd < 1) or pw + pd > 1:
        report(f"R25 {tag}: DNB probabilities out of range (p_win={pw}, p_draw={pd}; "
               f"need 0 < p_win <= 1, 0 <= p_draw < 1, p_win + p_draw <= 1)", in_slip)
        return
    if odds is None:
        report(f"R25 {tag}: DNB verdict has no numeric odds (cannot verify edge)", in_slip)
        return
    fair = (1 - pd) / pw
    ev = pw * (odds - fair) * 100
    # NE6: the rule-25 EV edge lives in ev_value (raw_edge now follows the
    # single confidence/raw definition for every verdict); fall back to
    # raw_edge for pre-NE6 boards that never recorded ev_value.
    field = "ev_value" if x.get("ev_value") is not None else "raw_edge"
    recorded = _num(x.get(field))
    expected, basis = _ev_expected(x, ev, pd * 100.0) \
        if field == "ev_value" else (ev, "raw EV edge")
    if recorded is None or abs(expected - recorded) > 1.5:
        report(f"R25 {tag}: DNB {field} {x.get(field)} != {basis} "
               f"{expected:+.1f} (P(win) {pw:.0%}, P(draw) {pd:.0%}, "
               f"fair {fair:.2f} vs book {odds})", in_slip)


DC_MISSING_SPLIT_NOTE = (
    "The win and draw split is missing for this Double Chance "
    "selection. Only the combined cover chance is recorded, "
    "and the producer repair to record the split is queued.")

# Lane 113: a generic placeholder is not a source. The stamp
# source must equal the source the final pick itself names,
# exactly, and that source must be a real named route.
DC_GENERIC_SOURCES = frozenset({
    "", "oracle_pick", "oracle pick", "oracle", "generic",
    "unknown", "none", "no odds recorded", "unpriced"})

DC_SNAPSHOT_INTERIM_BINDING = \
    "snapshot_interim_no_generation_identity"
DC_GENERATION_BINDING = "board_generation_and_snapshot"


def _dc_bound_cover_errors(x):
    """Why a combined cover stamp cannot verify this row.

    Lane 110 narrowing, 25 December 2026. The merged gate let
    any Double Chance row pass on an unbound combined number
    that matched the claimed chance. A matching number proves
    nothing about where it came from: the coherence gate writes
    that field from a split, and refresh can restamp or clear
    it. Combined cover now verifies only an Arbiter final
    chosen from the Oracle pick, with both split fields absent,
    under a stamp bound to this fixture, this exact market,
    specifier and outcome, the odds snapshot that priced the
    final, the final probability, the final odds and the
    source the final itself names. The exact full match
    Double Chance market and one of its three lawful outcomes
    are required, so a half or combined Double Chance market
    can never take this route. Row odds may drift from the
    stamped final odds under Peter standing rule that odds
    drift alone never blocks booking, and the drift is judged
    by the booking record, not hidden here. The stamp must
    also print the
    missing split limitation in full words and name the queued
    producer repair. Anything else fails closed while Peter
    ruling on the Double Chance route is still pending.

    Lane 113, after the lane 111 review. The row must carry
    the explicit Arbiter final flag and a selection verdict;
    final status is never inferred from a copied record. The
    stamp source must equal the final pick source exactly,
    with no Arbiter record fallback and no generic
    placeholder source. The missing split sentence must stand
    in the reader-facing rationale, which slip legs carry as
    their reader rationale, not only inside the stamp. There
    is no board generation identity on merged main, so the
    odds snapshot binding is an interim limit named on the
    stamp itself, never claimed as generation binding. When
    a row does carry a generation identity, from the lane 64
    generation work once merged, the stamp must bind that
    exact identity beside the snapshot, and a stamp carrying
    a generation the row does not carry fails closed. A
    stamp without a snapshot fails closed either way.
    """
    errors = []
    arbiter = x.get("arbiter") if isinstance(
        x.get("arbiter"), dict) else {}
    final = arbiter.get("final_pick") if isinstance(
        arbiter.get("final_pick"), dict) else {}
    stamp = x.get("double_chance_cover") if isinstance(
        x.get("double_chance_cover"), dict) else {}
    event_id = str(x.get("eventId") or x.get("event_id") or "")
    if str(x.get("market") or "").strip().lower() != \
            "double chance" or str(
                x.get("outcome") or "") not in (
                    "Home or Draw", "Draw or Away",
                    "Home or Away", "1X", "X2", "12",
                    "1 or X", "X or 2", "1 or 2"):
        errors.append(
            "the selection is not the exact full match Double "
            "Chance market with a lawful outcome")
    if arbiter.get("mode") != "live":
        errors.append("the row is not a live Arbiter final")
    if x.get("arbiter_final") is not True:
        errors.append(
            "the row does not carry the explicit Arbiter "
            "final flag")
    if x.get("verdict") != "SELECTION":
        errors.append("the row is not a selection")
    if arbiter.get("chosen_engine") != "oracle" or \
            final.get("chosen_engine") != "oracle" or \
            stamp.get("chosen_engine") != "oracle":
        errors.append(
            "the Arbiter final was not chosen from the Oracle pick")
    for label, record in (("final pick", final),
                          ("cover stamp", stamp)):
        if str(record.get("event_id") or "") != event_id \
                or not event_id:
            errors.append(
                "the %s is not bound to this fixture" % label)
        if str(record.get("market") or "") != \
                str(x.get("market") or ""):
            errors.append(
                "the %s market does not match the row" % label)
        if str(record.get("specifier") or "") != \
                str(x.get("specifier") or ""):
            errors.append(
                "the %s specifier does not match the row" % label)
        if str(record.get("outcome") or "") != \
                str(x.get("outcome") or ""):
            errors.append(
                "the %s outcome does not match the row" % label)
    snapshot = str(arbiter.get("odds_snapshot_id") or "")
    if not snapshot or \
            str(final.get("odds_snapshot_id") or "") != snapshot or \
            str(stamp.get("snapshot_id") or "") != snapshot:
        errors.append(
            "the cover stamp is not bound to the odds snapshot "
            "that priced the Arbiter final")
    named_source = str(final.get("odds_source") or "").strip()
    if named_source.lower() in DC_GENERIC_SOURCES or str(
            stamp.get("source") or "").strip() != named_source:
        errors.append(
            "the cover stamp source does not exactly match a "
            "real source named on the Arbiter final pick")
    # The agreed home for a generation identity is the row
    # itself. The producer resolves an identity recorded on
    # the Arbiter record or the final pick onto the row
    # before stamping. An identity standing in another home
    # with no row identity, or homes that disagree, is a
    # wiring fault and fails closed by name.
    row_generation = str(x.get("generation_id") or "").strip()
    other_generations = {
        str(record.get("generation_id") or "").strip()
        for record in (arbiter, final)} - {""}
    stamp_generation = str(
        stamp.get("generation_id") or "").strip()
    if row_generation or other_generations:
        if not row_generation or other_generations - {
                row_generation} or \
                stamp_generation != row_generation or \
                stamp.get("binding") != DC_GENERATION_BINDING:
            errors.append(
                "the cover stamp is not bound to the board "
                "generation identity on the row")
    elif stamp_generation or \
            stamp.get("binding") != DC_SNAPSHOT_INTERIM_BINDING:
        errors.append(
            "the cover stamp does not name its snapshot "
            "binding as the interim limit while no board "
            "generation identity exists on the row")
    if DC_MISSING_SPLIT_NOTE not in str(x.get("rationale") or ""):
        errors.append(
            "the missing win and draw split sentence is not "
            "printed in the reader-facing rationale")
    final_odds = _num(final.get("odds"))
    stamp_odds = _num(stamp.get("odds"))
    if final_odds is None or final_odds <= 1 or \
            stamp_odds is None or abs(stamp_odds - final_odds) > 0.005:
        errors.append(
            "the cover stamp odds do not match the Arbiter "
            "final odds")
    if stamp.get("split_status") != "missing":
        errors.append(
            "the cover stamp does not record the split as missing")
    if str(stamp.get("missing_split_note") or "") != \
            DC_MISSING_SPLIT_NOTE:
        errors.append(
            "the missing win and draw split is not printed in "
            "full words on the stamp")
    if stamp.get("producer_split_repair") != "queued":
        errors.append(
            "the producer repair to record the split is not "
            "named as queued")
    cover_pct = _num(stamp.get("cover_pct"))
    if cover_pct is None or not (0 < cover_pct < 100):
        errors.append(
            "the bound combined cover chance is missing or "
            "outside zero to one hundred percent")
        return errors, None
    final_probability = _num(final.get("probability"))
    if final_probability is None or not (
            0 < final_probability < 1) or abs(
                cover_pct - final_probability * 100.0) > 0.6:
        errors.append(
            "the bound combined cover chance does not match "
            "the Arbiter final probability")
    claimed_values = [_num(x.get("c_hat")),
                      _num(x.get("confidence"))]
    claimed_values = [value for value in claimed_values
                      if value is not None]
    if not claimed_values or any(
            abs(cover_pct - value) > 0.6
            for value in claimed_values):
        errors.append(
            "the bound combined cover chance does not match "
            "the claimed chance on the row")
    loose = _num(x.get("p_win_dc"))
    if loose is not None and abs(loose - cover_pct) > 0.6:
        errors.append(
            "the loose combined cover number on the row "
            "contradicts the bound cover stamp")
    return errors, cover_pct


def _check_dc(x, tag, in_slip, report):
    """R25 Double Chance by the EV method, mirroring the DNB check.

    DC 12 ('Home or Away'): P = 1 - P(draw). DC 1X ('Home or Draw'):
    P = P(home) + P(draw). DC X2 ('Draw or Away'): P = P(away) + P(draw).
    p_win is the selected side's win probability (home for 1X, away for
    X2). fair = 1 / P, EV = P x (book - fair). A DC probability of 1.00 is
    invalid — it treats the selection as certain.
    """
    outcome = str(x.get("outcome") or "")
    if outcome in ("Home or Away", "12", "1 or 2"):
        kind = "12"
    elif outcome in ("Home or Draw", "1X", "1 or X"):
        kind = "1X"
    elif outcome in ("Draw or Away", "X2", "X or 2"):
        kind = "X2"
    else:
        report(f"R25 {tag}: Double Chance outcome {outcome!r} is not 1X / 12 / X2 (cannot verify edge)", in_slip)
        return
    pw, pd = _num(x.get("p_win")), _num(x.get("p_draw"))
    odds = _num(x.get("odds"))
    if odds is None or odds <= 1:
        report(f"R25 {tag}: Double Chance verdict has no valid odds above 1.00 (cannot verify edge)", in_slip)
        return
    if (pw is None) != (pd is None):
        # A partial split is a contradiction, never a combined
        # cover case. One recorded half beside a missing half
        # means the producer dropped or contradicted evidence,
        # and the bound stamp must not paper over it.
        report(f"R25 {tag}: Double Chance verdict carries a partial win and draw split, one half recorded and one half missing (cannot verify edge)", in_slip)
        return
    if pw is None and pd is None:
        # The expected value of a Double Chance cover depends
        # on the combined cover probability alone, never on
        # the win and draw split inside it. That arithmetic is
        # not a licence to accept any matching number. Only a
        # bound stamp on an Arbiter final chosen from the
        # Oracle pick verifies, as _dc_bound_cover_errors
        # names. Inventing a split the evidence does not
        # contain would prove nothing, and neither does an
        # unbound combined number.
        errors, cover_pct = _dc_bound_cover_errors(x)
        if errors:
            report(f"R25 {tag}: Double Chance verdict has no bound combined cover stamp: "
                   + "; ".join(errors)
                   + " (cannot verify edge)", in_slip)
            return
        p = cover_pct / 100.0
        fair = 1 / p
        ev = p * (odds - fair) * 100
        field = "ev_value" if x.get("ev_value") is not None else "raw_edge"
        recorded = _num(x.get(field))
        if recorded is None and x.get("edge_suppressed") \
                and x.get("edge_suppressed_reason"):
            # The producer suppresses the edge claim when no
            # actual Double Chance triple priced it, and the
            # pricing check already refuses a suppressed pick
            # that is slip eligible or still carries a claim.
            # A bound cover with a named suppressed edge makes
            # no edge claim for this check to verify. The
            # probability claim itself is bound above.
            return
        expected, basis = _ev_expected(x, ev, 0.0) \
            if field == "ev_value" else (ev, "raw EV edge")
        if recorded is None or abs(expected - recorded) > 1.5:
            report(f"R25 {tag}: Double Chance {kind} {field} "
                   f"{x.get(field)} != {basis} {expected:+.1f} "
                   f"(P {p:.0%}, fair {fair:.2f} vs book {odds})",
                   in_slip)
        return
    if not (0 < pw <= 1) or not (0 <= pd < 1) or pw + pd > 1:
        report(f"R25 {tag}: Double Chance probabilities out of range (p_win={pw}, p_draw={pd}; "
               f"need 0 < p_win <= 1, 0 <= p_draw < 1, p_win + p_draw <= 1)", in_slip)
        return
    p = (1 - pd) if kind == "12" else (pw + pd)
    if not (0 < p < 1):
        report(f"R25 {tag}: Double Chance {kind} probability {p:.3f} is not in (0, 1) — "
               f"the selection is being treated as certain", in_slip)
        return
    fair = 1 / p
    ev = p * (odds - fair) * 100
    # NE6: see _check_dnb — the rule-25 EV edge lives in ev_value, with a
    # raw_edge fallback for pre-NE6 boards.
    field = "ev_value" if x.get("ev_value") is not None else "raw_edge"
    recorded = _num(x.get(field))
    expected, basis = _ev_expected(x, ev, 0.0) \
        if field == "ev_value" else (ev, "raw EV edge")
    if recorded is None or abs(expected - recorded) > 1.5:
        report(f"R25 {tag}: Double Chance {kind} {field} "
               f"{x.get(field)} != {basis} {expected:+.1f} "
               f"(P {p:.0%}, fair {fair:.2f} vs book {odds})", in_slip)


def _r21_cross_check(code, x, ev_by_id, tag, fail, now=None):
    """Verify a structured no-bet reason against the event's packet.

    Only runs when the events file was supplied. A reason that contradicts
    the packet is a FAIL. 'data_void' has no packet check (the max-2-per-
    board count is the check).
    """
    e = ev_by_id.get(x.get("eventId"))
    if not e:
        return
    if code == "no_markets":
        if isinstance(x.get("no_markets_proof"), dict) and \
                x["no_markets_proof"].get("checked_at"):
            return  # fresh payload proved every market gone
        markets = (e.get("odds") or {}).get("markets") or []
        if markets or (e.get("marketCount_listing") or 0) > 0:
            fail(f"R21 {tag}: no-bet reason is 'no_markets' but the event offers "
                 f"{len(markets) or e.get('marketCount_listing')} markets")
    elif code == "srl":
        league = (e.get("league") or "").lower()
        home, away = (e.get("home") or "").lower(), (e.get("away") or "").lower()
        if "srl" not in league and not home.endswith("srl") and not away.endswith("srl"):
            fail(f"R21 {tag}: no-bet reason is 'srl' but the event is not an SRL fixture "
                 f"({e.get('league')})")
    elif code in ("kicked_off", "buffer"):
        kw = e.get("kickoff_wat") or x.get("kickoff_wat")
        if not kw:
            return
        try:
            kickoff = datetime.fromisoformat(str(kw))
        except ValueError:
            return
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=WAT)
        # Two clocks, never merged. The wall clock decides
        # kicked_off: a kickoff still in the future has not
        # kicked off, whatever stated regeneration time
        # excluded it. The named regeneration time on the
        # row, or the stated regeneration time in the
        # environment, decides buffer: kickoff at or before
        # that time plus the thirty minute bookable buffer
        # is a lawful buffer exclusion even when the wall
        # clock reading at validation is earlier. A buffer
        # claim outside both the named cutoff and the
        # one hour wall clock tolerance still fails, because
        # it was never in any buffer. Past kickoff is not
        # stale: buffer was true at assembly and the fixture
        # still cannot book.
        wall = now or datetime.now(timezone.utc).astimezone(WAT)
        if wall.tzinfo is None:
            wall = wall.replace(tzinfo=WAT)
        regen = None
        stated = (x.get("excluded_at_regen_time_wat")
                  or os.environ.get("GOAT_REGEN_TIME_WAT"))
        if stated:
            try:
                regen = datetime.fromisoformat(
                    str(stated).replace("Z", "+00:00"))
            except ValueError:
                regen = None
            if regen is not None and regen.tzinfo is None:
                regen = regen.replace(tzinfo=WAT)
        if code == "kicked_off" and kickoff > wall:
            fail(f"R21 {tag}: no-bet reason is 'kicked_off' but the kickoff ({kw}) is in the future at the wall clock ({wall.isoformat()} Nigerian time); a future kickoff inside the regeneration cutoff is buffer, never kicked_off")
        elif code == "buffer" and kickoff > wall and not (
                (kickoff - wall).total_seconds() <= 3600
                or (regen is not None and kickoff <= regen
                    + timedelta(minutes=30))):
            fail(f"R21 {tag}: no-bet reason is 'buffer' but the kickoff ({kw}) is outside the thirty minute buffer after the named regeneration time ({stated}) and more than an hour from the wall clock")


def _check_slip_leg(name, leg, byid, fail):
    """R19 / R24 / R26 for one slip leg (a leg dict or a bare eventId string)."""
    eid = leg_event_id(leg)
    if not eid:
        fail(f"R26 slip {name}: leg with no eventId: {leg!r}")
        return
    # Tier 1 calibrated-pool legs (sourced_from="tier1_calibrated_pool")
    # are synthetic legs: they book Over 1.5 on the independent
    # Dixon-Coles model, not the verdict's selection — so a Tier 1 leg
    # is exempt from the "leg is not a selection" failure and is
    # checked only as a well-formed Tier 1 leg (own R26/R19 branch
    # below). The verdict must still exist (an unknown eventId fails).
    is_tier1_leg = (isinstance(leg, dict)
                    and leg.get("sourced_from") == "tier1_calibrated_pool")
    x = byid.get(eid)
    if x is None:
        fail(f"R26 slip {name}: leg {eid} is not a selection")
        return
    if x.get("verdict") != "SELECTION" and not is_tier1_leg:
        fail(f"R26 slip {name}: leg {eid} is not a selection")
        return
    # NE25: a best-line-sourced leg is NOT the verdict's selection — its
    # market triple is checked against the verdict's recorded totals
    # best_line, not against the selection. A leg claiming the marker
    # without a recorded best_line fails (fail-closed). (The Over 2.5
    # edge-pool leg retired with the W pool: "over25_edge_pool" no
    # longer matches any leg and is not in the tuple below.)
    sourced = leg.get("sourced_from") if isinstance(leg, dict) else None
    # Lane 5996a: a Best 40 leg books the persisted engine leg,
    # which may differ from the signed final in identity and
    # probability. It reconciles against that exact engine
    # record, fail closed when the record is missing, never
    # against the verdict card and never on trust.
    # Lane 6026: the category name binds the engine source a
    # leg may carry, and the Arbiter stamp chosen_engine is
    # the authority. A leg chosen_engine copy that differs
    # fails and cannot select the other engine record.
    # A printed slip name may carry its leg count, as in
    # "Oracle only Best 40 (37 legs)". That trailing count is
    # presentation, never part of the category, so it comes
    # off before the lookup. The binding itself is unchanged:
    # a leg from the wrong engine still fails below.
    _category_name = re.sub(
        r"\s*\(\d+\s+legs?\)\s*$", "",
        str(name).strip().lower())
    _best40_category_engines = {
        "oracle_best_40": ("oracle",),
        "oracle only best 40": ("oracle",),
        "goat_best_40": ("goat",),
        "goat only best 40": ("goat",),
        "oracle_goat_best_40": ("oracle", "goat"),
        "oracle and goat best 40": ("oracle", "goat"),
        "agreement_best_40": ("agreement",),
        "oracle and goat agreement 40": ("agreement",),
        "arbiter_best_40": ("arbiter",),
        "arbiter best 40": ("arbiter",),
    }.get(_category_name)
    best40_engine = None
    best40_record = None
    best40_category_mismatch = False
    best40_chosen_mismatch = False
    # Lane 6032: the best40 prefix is itself a sourcing claim.
    # An empty or malformed suffix names no engine and fails
    # closed, inside and outside the five categories.
    best40_claim = isinstance(sourced, str) and \
        sourced.startswith("best40")
    if isinstance(sourced, str) and sourced.startswith("best40:"):
        best40_engine = sourced.split(":", 1)[1] or None
    if _best40_category_engines is not None or best40_claim:
        _origin = leg.get("engine_origin") if isinstance(
            leg, dict) else None
        if _best40_category_engines is None or \
                best40_engine not in _best40_category_engines or \
                _origin != best40_engine:
            best40_category_mismatch = True
    if best40_engine is not None:
        _stamp = x.get("arbiter") if isinstance(
            x.get("arbiter"), dict) else {}
        _legs = _stamp.get("engine_legs") if isinstance(
            _stamp.get("engine_legs"), dict) else {}
        # Agreement legs carry the Oracle leg identity and
        # probability, with both engine probabilities printed.
        # Arbiter legs carry the chosen engine leg. Both still
        # reconcile against a persisted engine record, and an
        # agreement leg also needs the GOAT record beside it.
        _record_key = best40_engine
        if best40_engine == "agreement":
            _record_key = "oracle"
            if not isinstance(_legs.get("goat"), dict):
                _record_key = None
        elif best40_engine == "arbiter":
            _record_key = _stamp.get("chosen_engine")
            if _record_key not in ("goat", "oracle"):
                best40_chosen_mismatch = True
                _record_key = None
            elif leg.get("chosen_engine") != _record_key:
                best40_chosen_mismatch = True
        _record = _legs.get(_record_key) if _record_key else None
        if isinstance(_record, dict):
            best40_record = _record
    is_best_line_leg = sourced == "totals_best_line" or (
        isinstance(sourced, str)
        and sourced.startswith(("family_best_line:",
                                "family_priced_line:")))
    best_line = None
    best_line_family = "totals"
    if is_best_line_leg:
        if isinstance(sourced, str) and sourced.startswith(
                ("family_best_line:", "family_priced_line:")):
            best_line_family = sourced.split(":", 1)[1]
        entry = ((x.get("evaluated_families") or {})
                 .get(best_line_family) or {})
        if isinstance(sourced, str) and sourced.startswith(
                "family_priced_line:"):
            # Priced evaluated leg: reconcile against the
            # recorded priced line of the same exact identity.
            for slot in ("lines", "priced_lines",
                         "evaluated_lines", "candidates"):
                for row in entry.get(slot) or []:
                    if isinstance(row, dict) and (
                            str(row.get("market_id") or "")
                            == str(leg.get("market_id") or "")
                            and str(row.get("specifier") or "")
                            == str(leg.get("specifier") or "")
                            and str(row.get("outcome") or "")
                            == str(leg.get("outcome") or "")):
                        best_line = row
                        break
                if best_line is not None:
                    break
        else:
            bl = entry.get("best_line")
            if isinstance(bl, dict):
                best_line = bl
    if isinstance(leg, dict):
        if is_tier1_leg:
            # R26 for a Tier 1 leg: the triple is fixed — Over/Under
            # market 18, total=1.5, Over 1.5 — verified against the
            # leg's own recorded fields, never against the verdict's
            # selection and never against a totals best_line (whole
            # days record no totals best_line at all).
            if (str(leg.get("market_id")) != "18"
                    or str(leg.get("specifier") or "") != "total=1.5"
                    or str(leg.get("outcome")) != "Over 1.5"):
                fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} Tier 1 triple "
                     f"(market_id={leg.get('market_id')!r}, specifier={leg.get('specifier')!r}, "
                     f"outcome={leg.get('outcome')!r}) is not the Tier 1 triple "
                     f"(market_id='18', specifier='total=1.5', outcome='Over 1.5')")
        elif best40_claim or \
                _best40_category_engines is not None:
            if best40_category_mismatch:
                fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"category engine mismatch, category {name} "
                     f"does not bind engine {best40_engine} from "
                     f"{leg.get('sourced_from')}")
            if best40_chosen_mismatch:
                fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"chosen_engine {leg.get('chosen_engine')} "
                     f"differs from the Arbiter stamp chosen_engine "
                     f"authority")
            if best40_record is None:
                fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"claims {leg.get('sourced_from')} sourcing but the verdict "
                     f"records no {best40_engine} engine leg")
            elif (str(leg.get("market") or "")
                    != str(best40_record.get("market") or "")
                    or str(leg.get("market_id") or "")
                    != str(best40_record.get("market_id") or "")
                    or str(leg.get("specifier") or "")
                    != str(best40_record.get("specifier") or "")
                    or str(leg.get("outcome") or "")
                    != str(best40_record.get("outcome") or "")):
                fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"best40 triple differs from the recorded "
                     f"{best40_engine} engine leg")
        elif is_best_line_leg:
            if best_line is None:
                fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"claims {leg.get('sourced_from')} sourcing but the verdict "
                     f"records no {best_line_family} best_line")
            else:
                if (str(leg.get("market_id")) != str(best_line.get("market_id"))
                        or str(leg.get("specifier") or "") != str(best_line.get("specifier") or "")
                        or str(leg.get("outcome")) != str(best_line.get("outcome"))):
                    fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} best-line triple "
                         f"(market_id={leg.get('market_id')!r}, specifier={leg.get('specifier')!r}, "
                         f"outcome={leg.get('outcome')!r}) differs from the recorded {best_line_family} best_line "
                         f"(market_id={best_line.get('market_id')!r}, specifier={best_line.get('specifier')!r}, "
                         f"outcome={best_line.get('outcome')!r})")
                if str(leg.get("market") or "") != str(best_line.get("market") or ""):
                    fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} market "
                         f"{leg.get('market')!r} differs from the recorded {best_line_family} best_line market "
                         f"{best_line.get('market')!r}")
        elif (str(leg.get("market_id")) != str(x.get("market_id"))
                or str(leg.get("specifier") or "") != str(x.get("specifier") or "")
                or str(leg.get("outcome")) != str(x.get("outcome"))):
            fail(f"R26 slip {name}: leg {x.get('home')} v {x.get('away')} bookAs triple "
                 f"(market_id={leg.get('market_id')!r}, specifier={leg.get('specifier')!r}, "
                 f"outcome={leg.get('outcome')!r}) differs from the verdict "
                 f"(market_id={x.get('market_id')!r}, specifier={x.get('specifier')!r}, "
                 f"outcome={x.get('outcome')!r})")
        if not leg.get("market_id") or leg.get("outcome") is None or leg.get("specifier") is None:
            fail(f"R24 slip {name}: leg {x.get('home')} v {x.get('away')} lacks bookAs fields "
                 f"(market_id={leg.get('market_id')!r}, specifier={leg.get('specifier')!r}, "
                 f"outcome={leg.get('outcome')!r}) — a missing specifier key is a failure; "
                 f"an empty string is valid for a line-free market")
    pivoted = (leg.get("pivoted") if isinstance(leg, dict) else None) or x.get("pivoted")
    raw_leg = _num(leg.get("raw_prob")) if isinstance(leg, dict) else None
    raw_verdict = _num(x.get("raw_prob"))
    if is_tier1_leg:
        # R19 for a Tier 1 leg: the leg's raw_prob IS its Dixon-Coles
        # p_model — a self-consistency check against the leg's own
        # p_model_pct, within tolerance 0.01. It is never compared to
        # the verdict's selection raw_prob or a totals best_line
        # raw_prob (the two differ by design: 88.0 vs 80.6 on the
        # 4 Dec board).
        p_model = _num(leg.get("p_model_pct")) if isinstance(leg, dict) else None
        if p_model is None:
            fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} has no p_model_pct "
                 f"recorded — the leg's raw_prob cannot be verified")
        elif raw_leg is None:
            fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} has no raw_prob "
                 f"recorded — the leg's copy cannot be verified against p_model_pct")
        elif abs(raw_leg - p_model) > 0.01:
            fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} raw_prob {raw_leg} "
                 f"!= p_model_pct {p_model}")
    elif best40_claim:
        if best40_record is not None:
            _prob = _num(best40_record.get("probability"))
            raw_engine = (_prob * 100.0 if _prob is not None
                          and 0 < _prob < 1 else None)
            if raw_engine is None:
                fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"has no probability recorded on the "
                     f"{best40_engine} engine leg")
            elif raw_leg is None or abs(raw_leg - raw_engine) > 0.01:
                fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} "
                     f"raw_prob {raw_leg} != {best40_engine} engine "
                     f"leg probability {raw_engine}")
    elif is_best_line_leg:
        # NE25: the reference raw_prob is the recorded totals best
        # line's, not the verdict's selection raw_prob. (When no
        # best_line is recorded, R26 above already failed the leg.)
        if best_line is not None:
            raw_line = _num(best_line.get("raw_prob"))
            if raw_line is None:
                fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} has no raw_prob "
                     f"recorded on the {best_line_family} best_line — the leg's copy cannot be verified")
            else:
                if raw_leg is not None and abs(raw_leg - raw_line) > 0.01:
                    fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} raw_prob {raw_leg} "
                         f"!= {best_line_family} best_line raw_prob {raw_line}")
                # NE31: the raw_line < 65 fail is gone with the 65% bar.
    elif raw_verdict is None:
        # The verdict's raw_prob is the reference value: a leg's copy
        # cannot be verified against anything when the verdict is silent,
        # so it is never trusted (a leg claiming 80 with no verdict value
        # used to pass).
        fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} has no raw_prob "
             f"recorded on the verdict — the leg's copy cannot be verified")
    else:
        if raw_leg is not None and abs(raw_leg - raw_verdict) > 0.01:
            fail(f"R19 slip {name}: leg {x.get('home')} v {x.get('away')} raw_prob {raw_leg} "
                 f"!= verdict raw_prob {raw_verdict}")
        # NE31: the raw_verdict < 65 fail is gone with the 65% bar.
    if pivoted:
        # R19 pivot defect (14 Dec 2026): producers also record the
        # original inside pivot_record (original_under_market /
        # original_market) and as pivot_original_market; reading only
        # the top-level field FAILed truthful records as "records no
        # original". Accept every recorded spelling; a record with
        # none of them still FAILs (auditability is HARD).
        _rec = {}
        for _src in (leg if isinstance(leg, dict) else {}, x):
            if isinstance(_src.get("pivot_record"), dict):
                _rec = _src["pivot_record"]
                break
        orig = ((leg.get("original_under_market")
                 or leg.get("pivot_original_market"))
                if isinstance(leg, dict) else None) \
            or x.get("original_under_market") \
            or x.get("pivot_original_market") \
            or _rec.get("original_under_market") \
            or _rec.get("original_market")
        if not orig:
            fail(f"R19 slip {name}: pivoted leg {x.get('home')} v {x.get('away')} "
                 f"records no original Under market")
        elif not is_under_text(str(orig)):
            fail(f"R19 slip {name}: pivoted leg {x.get('home')} v {x.get('away')} "
                 f"original market {orig!r} is not Under-direction")


if __name__ == "__main__":
    raise SystemExit(main())
