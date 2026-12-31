#!/usr/bin/env python3
"""Merge the 3 Dec 2026 early-pass analysis slices and build the Overnight slip.

D-17 (Peter, 10 Dec 2026): the early pass builds TWO slips — Overnight
(senior early fixtures) and NONSENIOR (junior / reserve / youth /
women's early fixtures) — instead of mixing non-senior legs into
Overnight. The NONSENIOR slip is capped at 40 legs (a ceiling, never
a quota) and ranked by the shared category rank key (slip_builder
category_rank_key), like the main board; the main board never re-books early legs.

Modes:
  merge   read early_verdicts_slice_{A,B,C}.json, concatenate, sort by
          kickoff, write the pre-Arbiter early_verdicts.json, then run
          the Arbiter producer bindingly (arbiter_producer.py --early)
          before any slip is written. The producer fact-checks the
          GOAT and Oracle picks and chooses one of the two per fixture;
          it never invents, swaps or rejects both. Only the promoted
          Arbiter finals enter early_slips.json (Overnight + NONSENIOR,
          ranked by the shared category rank key). A producer failure,
          an unpromoted board, a future selection with no Arbiter
          final, or a banned Under / GG-No final withholds the early
          board: nonzero exit and no bookable early_slips.json. This
          step lives in code, not only in cron prose, because on
          23 Dec 2026 the prose step was skipped and the 24 Dec early
          board shipped with no promotion flag and no sidecars.
  rebuild read the POST-self-check early_verdicts.json (Arbiter
          promoted board, verdicts carry goal_verifier blocks) and
          rebuild the
          slips keeping ONLY supported legs under the
          slip-eligibility contract (slip_builder.eligibility):
            KEEP + evidence_audit SUPPORTED -> eligible
            SWAP + swap_target_audit SUPPORTED -> eligible (swapped fields)
            KEEP_LABELLED -> never eligible
          Legs are never removed from the board — only the slip is
          supported-only. Writes the gated early_verdicts.json back
          (same envelope), early_slips.json (same shape) + a
          rebuild report (early_slip_rebuild.json) listing eligible /
          ineligible legs with reasons. Re-run validate_board.py on the
          rebuilt board before booking.
"""
import json, math, os, re, subprocess, sys
from datetime import datetime, timezone
import board_generation

# D-63 (11 Dec 2026): early-pass selections are gated at early-merge
# time, before booking, with the same Batch A rules as the main
# board. The cohort audit found early picks the worst cohort
# (-66.1% ROI) because they shipped exempt and were only recorded
# post-booking. board_gate is stdlib-only; a missing gate fails
# closed (no ungated early board may be booked).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import leg_parity as _parity
except ImportError as _parity_err:  # fail closed, like board_gate
    _parity = None
    _PARITY_ERR = _parity_err
else:
    _PARITY_ERR = None
try:
    import empty_majority_gate as _empty_gate
except ImportError as _empty_gate_err:
    _empty_gate = None
    _EMPTY_GATE_ERR = _empty_gate_err
else:
    _EMPTY_GATE_ERR = None
try:
    from board_gate import gate_early_verdicts
except ImportError as _bg_err:  # pragma: no cover - staged layout
    gate_early_verdicts = None
    _BOARD_GATE_ERR = _bg_err
else:
    _BOARD_GATE_ERR = None


def _gate_early_or_die(verdicts):
    if gate_early_verdicts is None:
        raise SystemExit(
            "board_gate unavailable (%s) -- early board not gated, "
            "do not book" % _BOARD_GATE_ERR)
    # Early candidates (when the driver persisted them) let a
    # violating pick fall through to the next story-aligned market
    # instead of only becoming a no-bet. Missing file = no pool.
    candidates = {}
    cand_path = os.path.join(RUN, "early_candidates.json")
    if os.path.exists(cand_path):
        try:
            doc = load(cand_path)
            if isinstance(doc, dict):
                candidates = doc
        except Exception:
            candidates = {}
    return gate_early_verdicts(verdicts, candidates)

EARLY_ARBITER_SIDECARS = (
    "early_arbiter_record.json",
    "early_verdicts_arbiter.json",
    "early_slips_arbiter.json",
    "early_verdicts_pre_arbiter.json",
)


def _quarantine_early_slips(run_dir):
    """Move a stale or unpromoted early_slips.json out of booking
    reach. A withheld early board must leave no bookable slip file
    standing from an earlier attempt."""
    path = os.path.join(run_dir, "early_slips.json")
    if not os.path.exists(path):
        return None
    stamp = ts().replace(":", "").replace("-", "")
    quarantined = os.path.join(
        run_dir, "early_slips.unpromoted-%s.json.bak" % stamp)
    os.replace(path, quarantined)
    return os.path.basename(quarantined)


def _withhold_early(run_dir, detail):
    quarantined = _quarantine_early_slips(run_dir)
    note = (" Stale early_slips.json quarantined as %s."
            % quarantined) if quarantined else ""
    raise SystemExit(
        "WITHHELD: %s Do not book, do not rebuild early slips or a "
        "report from the pre-Arbiter pool, and do not deliver a "
        "fallback early board.%s" % (detail, note))


def _banned_final_leg(market, outcome):
    """Standing fence on an Arbiter final: never Under, never GG-No.

    One fence, one home: arbiter_card.is_banned_leg, the same
    classifier the producers enforce and the board validator
    mirrors. This copy used to restate the rule and missed shapes
    the validator bans, including Home To Score In Both Halves
    No, which shipped as a main board final on 24 Dec 2026. A
    missing classifier fails closed: no early board books
    ungated.
    """
    try:
        import arbiter_card
    except ImportError:
        _withhold_early(
            RUN,
            "banned direction classifier unavailable, early board "
            "not gated. Do not book.")
    return arbiter_card.is_banned_leg(
        {"market_name": market or "", "specifier": "",
         "outcome": outcome or ""})

def _final_leg(row):
    final = (row.get("arbiter") or {}).get("final_pick") or {}
    if final.get("market") and final.get("outcome"):
        return final["market"], final["outcome"]
    return row.get("market"), row.get("outcome")


def _refuse_banned_finals(run_dir, verdicts):
    for row in verdicts:
        if row.get("verdict") != "SELECTION":
            continue
        market, outcome = _final_leg(row)
        if _banned_final_leg(market, outcome):
            _withhold_early(
                run_dir,
                "banned Arbiter final refused for %s v %s: %s %s. "
                "Never Under or GG-No ships; pivot belongs to the "
                "engines before the Arbiter chooses, never to a "
                "swap after it." % (row.get("home"), row.get("away"),
                                    market, outcome))


def _require_promoted_early_board(run_dir, doc):
    """Fail closed unless the canonical early board is the Arbiter
    promoted board with its sidecars. Sidecars alone never count,
    and a promoted flag without sidecars is not proof either."""
    if not isinstance(doc, dict) or not doc.get("arbiter_promoted"):
        _withhold_early(
            run_dir,
            "early_verdicts.json is unpromoted: it carries no "
            "arbiter_promoted flag, so the Arbiter producer step "
            "did not run or did not promote. Run merge_early.py "
            "merge, which runs arbiter_producer.py --early "
            "bindingly, then verify the flag before any slip "
            "rebuild, validation, verifier or booking step.")
    missing = [name for name in EARLY_ARBITER_SIDECARS
               if not os.path.exists(os.path.join(run_dir, name))]
    if missing:
        _withhold_early(
            run_dir,
            "early board claims arbiter_promoted but producer "
            "sidecars are missing: %s. Promotion without its "
            "record is not proof." % ", ".join(missing))
    verdicts = doc.get("verdicts") or []
    _refuse_banned_finals(run_dir, verdicts)
    for row in verdicts:
        action = (row.get("goal_verifier") or {}).get("action")
        if action == "SWAP" and isinstance(
                row.get("arbiter"), dict):
            _withhold_early(
                run_dir,
                "Goal Verifier swap for %s v %s would ship a leg "
                "the Arbiter did not choose. The Arbiter final "
                "stands or the board withholds; a swapped leg "
                "never ships." % (row.get("home"), row.get("away")))
    return verdicts


def _judge_cli_args_from_env(environ=None):
    """Forward judge route configuration, never a credential value."""
    environ = os.environ if environ is None else environ
    args = []
    pairs = (
        ("GOAT_JUDGE_ROUTE", "--judge-route"),
        ("GOAT_JUDGE_GEMINI_CONNECTOR", "--judge-gemini-connector"),
        ("GOAT_JUDGE_GEMINI_FALLBACK_CONNECTOR",
         "--judge-gemini-fallback-connector"),
        ("GOAT_JUDGE_GEMINI_MODEL", "--judge-gemini-model"),
        ("GOAT_JUDGE_GEMINI_THINKING_LEVEL",
         "--judge-gemini-thinking-level"),
        ("GOAT_JUDGE_CLAUDE_CONNECTOR",
         "--judge-claude-connector"),
        ("GOAT_JUDGE_CLAUDE_MODEL", "--judge-claude-model"),
        ("GOAT_JUDGE_GATEWAY_CONNECTOR",
         "--judge-gateway-connector"),
        ("GOAT_JUDGE_GATEWAY_MODEL", "--judge-gateway-model"),
        ("GOAT_JUDGE_TIMEOUT_S", "--judge-timeout-seconds"),
    )
    for env_name, flag in pairs:
        value = str(environ.get(env_name) or "").strip()
        if value:
            args.append("%s=%s" % (flag, value))
    return args


def _producer_environ(environ=None):
    """Producer subprocess environment, dark-slot flag stripped.

    Lane 747: subprocess.run without an env argument inherits
    the full parent environment, so a stray GOAT_JUDGE_DARK_SLOT
    value, padded or exact, would reach the producer and could
    arm a dark Claude or Vercel judge route beside the route,
    connector, and model names forwarded as command arguments.
    The producer strips it again before the checker; this is
    the first of the two strips. Route, connector, and model
    settings are untouched.
    """
    env = dict(os.environ if environ is None else environ)
    env.pop("GOAT_JUDGE_DARK_SLOT", None)
    return env


def _run_arbiter_producer_or_die(run_dir):
    """Run the Arbiter producer on the early pair, bindingly.

    Proceed only on exit 0, a printed summary recording
    canonical_promoted true with zero producer faults, the
    arbiter_promoted flag on early_verdicts.json, and every
    producer sidecar present. Anything else withholds.
    """
    script = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "arbiter_producer.py")
    if not os.path.exists(script):
        _withhold_early(
            run_dir,
            "Arbiter producer step cannot run: %s is missing "
            "beside merge_early.py, so no early board can be "
            "promoted." % script)
    try:
        command = [sys.executable, script, "--run-dir", run_dir,
                   "--early"]
        command.extend(_judge_cli_args_from_env())
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=1800,
            env=_producer_environ())
    except subprocess.TimeoutExpired:
        _withhold_early(
            run_dir,
            "Arbiter producer step timed out after 1800 seconds "
            "with no promoted early board.")
    summary = None
    stdout = proc.stdout or ""
    start = stdout.find("{")
    if start >= 0:
        try:
            summary = json.loads(stdout[start:])
        except ValueError:
            summary = None
    if proc.returncode != 0 or not isinstance(summary, dict) \
            or summary.get("canonical_promoted") is not True \
            or summary.get("producer_faults") != 0:
        detail = (proc.stderr or stdout or "").strip()[-500:]
        _withhold_early(
            run_dir,
            "Arbiter producer step failed (exit %s, summary %s). "
            "Producer output tail: %s"
            % (proc.returncode,
               json.dumps(summary) if summary else "missing",
               detail or "none"))
    try:
        doc = load(os.path.join(run_dir, "early_verdicts.json"))
    except Exception as exc:
        _withhold_early(
            run_dir,
            "Arbiter producer reported promotion but "
            "early_verdicts.json cannot be read: %s" % exc)
    _require_promoted_early_board(run_dir, doc)
    print("arbiter_producer --early: canonical_promoted true, "
          "producer_faults 0, chosen_goat %s, chosen_oracle %s"
          % (summary.get("chosen_goat"),
             summary.get("chosen_oracle")))
    return doc


def _promoted_selections_or_die(run_dir, verdicts):
    """Selections that may enter early slips: Arbiter finals only.

    A future selection with no Arbiter final means the producer
    skipped a fixture it claimed to promote, so the board
    withholds naming it. A selection whose kickoff has passed is
    not bookable and stays off the slips, named in the log.
    """
    now = datetime.now(timezone.utc)
    selections = []
    for row in verdicts:
        if row.get("verdict") != "SELECTION":
            continue
        final = (row.get("arbiter") or {}).get("final_pick")
        if isinstance(final, dict) and final.get("market"):
            selections.append(row)
            continue
        kickoff = None
        try:
            kickoff = datetime.fromisoformat(
                str(row.get("kickoff_wat")).replace("Z", "+00:00"))
        except ValueError:
            kickoff = None
        if kickoff is not None and kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        if kickoff is not None and kickoff <= now:
            print("early selection %s v %s kicked off at %s with "
                  "no Arbiter final; not bookable, off the slips"
                  % (row.get("home"), row.get("away"),
                     row.get("kickoff_wat")))
            continue
        _withhold_early(
            run_dir,
            "future early selection %s v %s has no Arbiter final, "
            "so it cannot enter the early slips and the board "
            "cannot ship around it."
            % (row.get("home"), row.get("away")))
    return selections


def _run_early_artifacts_or_report(run_dir, date):
    """Deterministic early checklist artifacts (17 Dec 2026):
    xG join report, scored-share census and the all-fixtures file
    are produced here, in the chain, not left to a coordinator
    remembering main-board steps. All three are non-blocking
    checklist items, so a failure is named and returned, never
    fatal to the board and never silent."""
    try:
        import early_artifacts
        return early_artifacts.run_early_artifacts(run_dir, date)
    except Exception as exc:
        print("early_artifacts FAILED to run: %s: %s"
              % (type(exc).__name__, exc))
        return {"error": "%s: %s" % (type(exc).__name__, exc)}


def _run_early_integrity_or_report(run_dir):
    """Owner H integrity shadow (19 Dec 2026): swap-record coherence,
    lambda inconsistency, handicap win/push/lose split and second-half
    game-state records, written to early_integrity_shadow.json beside
    the verdicts. Record-only and fail-open: it never mutates a
    verdict, gates a leg or blocks the board; a failure is named."""
    try:
        import early_integrity_shadow
        summary = early_integrity_shadow.run(run_dir)
        print("early_integrity_shadow: %s" % summary)
        return summary
    except Exception as exc:
        print("early_integrity_shadow FAILED to run: %s: %s"
              % (type(exc).__name__, exc))
        return {"status": "error",
                "error": "%s: %s" % (type(exc).__name__, exc)}


def _run_early_story_measurement_or_report(run_dir):
    """Live measurement for the early story comparison.

    This runs on every early merge and writes its record beside the
    verdicts. It changes no pick, rank, slip or booking. A failure is
    named and returned, because a measurement fault must not block
    the board and must not disappear silently either.
    """
    try:
        import early_story_shadow
        summary = early_story_shadow.run(run_dir)
        print("early_story_measurement: %s" % summary)
        return summary
    except Exception as exc:
        print("early_story_measurement FAILED to run: %s: %s"
              % (type(exc).__name__, exc))
        return {"status": "error",
                "error": "%s: %s" % (type(exc).__name__, exc)}


def resolve_run_dir(env=None, here=None):
    """Run folder and date without a hand patched copy.

    The synced run-folder copy used to carry a date patch that the
    next sync overwrote, pointing the early merge at a stale folder.
    GOAT_RUN_DIR wins, then a date-named script folder, then the
    legacy default for imports in tests.
    """
    env = os.environ if env is None else env
    here = os.path.dirname(os.path.abspath(__file__)) if here is None else here
    run = env.get("GOAT_RUN_DIR") or here
    base = os.path.basename(os.path.abspath(run))
    if len(base) == 10 and base[4] == "-" and base[7] == "-":
        return run, base
    if env.get("GOAT_RUN_DIR"):
        return run, env.get("GOAT_RUN_DATE") or base
    return ("/home/hatch/workspace/daily-runs/2026-12-06",
            "2026-12-06")


RUN, DATE = resolve_run_dir()

def ts():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

# Canonical 17 (5 Dec value fix / goat_merge WHITELIST_FAMILIES, plus
# clean_sheet, D-27, 10 Dec 2026): asian_totals
# and cards_shots_fouls_offsides are CUT; second_half_goals and
# excluded_number_of_goals are live. Order matches build_early_analysis.
# (Live-port, D-17 branch: the live file already has this; the repo
# template still carried the old 17-family list and failed the family
# assertion on current early verdicts. Ported verbatim from live.)
# Phase 1 (10 Dec 2026): 22 keys — 21 whitelist families
# (anytime_goalscorer, shots_on_target, draw_or_btts, clean_sheet added; asian_totals
# moved CUT -> WHITELIST) plus the ONE cut family
# (cards_shots_fouls_offsides). Order still matches build_early_analysis.
# The merge-mode assertion below compares keys exactly, so this list
# must track the early driver's register or the early pass crashes.
# D-27 (10 Dec 2026): 22 keys — clean_sheet joins the whitelist.
FAMILIES = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
            "totals", "team_totals", "btts", "both_halves", "halves",
            "result_and_totals", "goal_bounds", "to_qualify", "corners",
            "second_half_goals", "excluded_number_of_goals", "asian_totals",
            "anytime_goalscorer", "shots_on_target", "draw_or_btts",
            "clean_sheet", "cards_shots_fouls_offsides"]

def leg_family(v):
    """The selected family of a verdict (from evaluated_families)."""
    ef = v.get("evaluated_families") or {}
    if isinstance(ef, dict):
        for k in FAMILIES:
            f = ef.get(k) or {}
            if f.get("selected"):
                return k
    return "unknown"


# ------------------------------------------------- non-senior routing (D-17)
# Local mirror of slip_builder.classify_nonsenior / senior_eligible
# (which mirror story_selector.classify_fixture + slip_routing, design
# C5 / OD2). This script is standalone and must not import the analysis
# modules; tests/test_nonsenior_slip.py pins all three copies in
# agreement on a shared fixture table. League id: no league/tournament
# id is carried on an early verdict, so the competition NAME (+ team
# names) is the operative key, whole-word matched (F-227).
_NONSENIOR_WOMEN_INTL_MARKERS = (
    "international", "world cup", "euro", "euros", "nations",
    "olympic", "friendly", "championship", "qualif")
_NONSENIOR_DEV_MARKERS = (
    "u21", "u23", "u19", "u20", "u18", "u17", "u16", "u15",
    "reserve", "reserves", "youth", "academy", "junior", "juvenil",
    "development", "premier league 2",
    "efl trophy")
NONSENIOR_MAX_LEGS = 40


def _nonsenior_data_100(v):
    """Data score 0-100 for one verdict, else None (unknown)."""
    d = v.get("data_100")
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return d
    sb = v.get("score_breakdown") or {}
    d = sb.get("data")
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return d
    return None


def classify_nonsenior(v):
    """Class of one verdict's fixture: "senior" | "development" |
    "women_senior" | "women_club"."""
    import re
    league = (v.get("league") or "")
    home = (v.get("home") or "")
    away = (v.get("away") or "")
    low_league = league.lower()
    text = low_league + " " + home.lower() + " " + away.lower()
    women = any(k in low_league
                for k in ("women", "wom", "female", "ladies"))
    if women:
        intl = any(k in low_league
                   for k in _NONSENIOR_WOMEN_INTL_MARKERS)
        return ("women_senior" if intl else "women_club",
                "women's %s competition"
                % ("senior international" if intl else "club"))
    if any(re.search(r"\b" + re.escape(m) + r"\b", text)
           for m in _NONSENIOR_DEV_MARKERS):
        return ("development",
                "development/reserve/youth marker in competition "
                "or team name")
    # An explicit non-senior level marker is honoured after the
    # name checks and before the senior return, so a senior
    # sounding competition name can never override it.
    level = str(v.get("level") or "").strip().lower()
    if level and level != "senior":
        if any(k in level for k in ("women", "wom", "female", "ladies")):
            intl = "international" in level or any(
                k in low_league for k in _NONSENIOR_WOMEN_INTL_MARKERS)
            return ("women_senior" if intl else "women_club",
                    "explicit non-senior level marker: %s" % level)
        return ("development",
                "explicit non-senior level marker: %s" % level)
    return "senior", "senior competition"


def senior_eligible(v):
    """True iff this verdict's leg may sit on the senior Overnight slip
    (D-17). A women's senior international may iff Data >= 40 (OD2);
    Data unknown fails closed to NONSENIOR only. Returns
    (eligible, class, reason)."""
    cls, why = classify_nonsenior(v)
    if cls == "senior":
        return True, cls, "senior fixture"
    if cls == "women_senior":
        d = _nonsenior_data_100(v)
        if d is not None and d >= 40:
            return (True, cls,
                    "women's senior international with Data >= 40 (OD2)")
        return (False, cls,
                "women's senior international with Data %s (< 40) -> "
                "Non-senior only" % ("unknown" if d is None else d))
    return False, cls, "%s fixture -> Non-senior slip only" % cls


def split_nonsenior(verdicts):
    """Split verdicts into (senior, nonsenior) by D-17 routing."""
    senior, nonsenior = [], []
    for v in verdicts:
        (senior if senior_eligible(v)[0] else nonsenior).append(v)
    return senior, nonsenior

def ranked_verdicts(cat_name, verdicts):
    """Verdicts in the category's rank order (shared final sort).

    Single home: slip_builder.category_rank_key -- the exact key
    build_slips final-sorts with and run_checklist slip-build
    verifies with (flags ON: C-plus penalty tier, then family-
    haircut ranking edge; flags OFF: labelled combined score).
    Sorting here by plain combined_score disagreed with the
    checker on 13 + 14 Dec 2026 (Overnight/NONSENIOR slip-build
    FAIL, watcher re-sort cleared it: order-only bug). Fail
    closed if slip_builder/config is unavailable: an early slip
    in an unverifiable order must not book. Sort verdicts, not
    leg() projections -- leg() drops gate_labels/ranking_edge,
    which the checker merges back from the verdict."""
    try:
        import slip_builder as _sb
        cfg = _sb.load_config()
    except Exception as e:
        raise SystemExit(
            "slip_builder rank key unavailable (%s) -- early slip "
            "order unverifiable, do not book" % e)
    cat = next((c for c in cfg.get("categories") or []
                if c.get("name") == cat_name), None)
    if cat is None:
        raise SystemExit("slips_config has no category %r -- early "
                         "slip order unverifiable, do not book"
                         % cat_name)
    return sorted(verdicts,
                  key=lambda v: _sb.category_rank_key(cat, v))


def _parity_or_die():
    if _parity is None:
        raise SystemExit(
            "leg_parity unavailable (%s) -- early slip lb_ev "
            "unverifiable, do not book" % _PARITY_ERR)
    return _parity


def _stamp_clean_floor(leg):
    parity = _parity_or_die()
    leg["below_clean_floor"] = bool(parity.below_clean_floor(leg))
    leg["clean_floor_penalty_pts"] = (
        parity.clean_floor_penalty_pts(leg))
    return leg


def clean_early_legs(category, legs):
    """Early slips keep legs below the former clean floor.

    Peter discarded the clean floor as a fence on 24 Dec 2026,
    so NONSENIOR and Overnight alike keep a leg with
    push-corrected lb_ev below -0.218, or lb_ev missing,
    stamped with its ranking penalty and labelled negative
    lb_ev on the slip face. Hard admission fences inside
    apply_clean_lb_filter still drop what they always dropped."""
    kept, _removed, _label = _parity_or_die().apply_clean_lb_filter(
        category, legs)
    return [_stamp_clean_floor(leg) for leg in kept]


def leg(v):
    out = {
        "eventId": v["eventId"],
        "home": v["home"],
        "away": v["away"],
        "league": v["league"],
        "kickoff_wat": v["kickoff_wat"],
        "market": v["bookAs"]["market_name"],
        "market_family": leg_family(v),
        "market_id": v["bookAs"].get("market_id") or v.get("market_id"),
        "specifier": v["bookAs"]["specifier"],
        "outcome": v["bookAs"]["selection_desc"],
        "odds": v["odds"],
        "confidence": v["confidence"],
        "raw_prob": v["raw_prob"],
        "raw_edge": v.get("raw_edge"),
        "combined_score": v["combined_score"],
        "pivoted": bool(v.get("pivoted")),
        "thin_data": bool(v.get("thin_data")),
        "c_hat": v.get("c_hat") if v.get("c_hat") is not None
                 else v.get("confidence"),
        "implied_prob": v.get("implied_prob"),
        # Slice A proof fields ride with the leg, never dropped:
        # a shipped leg without them fails probability truth.
        "confidence_calibrated": v.get("confidence_calibrated")
            if v.get("confidence_calibrated") is not None
            else (v.get("c_hat") if v.get("c_hat") is not None
                  else v.get("confidence")),
        "ev_value": v.get("ev_value"),
        "lb_chance": v.get("lb_chance"),
        "lb_ev": v.get("lb_ev"),
    }
    # 16 Dec 2026 early withheld: leg() dropped lb_ev, so the
    # Overnight slip shipped unlabelled and R31 parity failed it.
    # Stamp the leg's own lb fields (existing lb_ev is kept),
    # then the below-floor stamp and ranking penalty, so the
    # label travels with the leg on every early surface.
    return _stamp_clean_floor(
        _parity_or_die().ensure_lb_fields(out))

def slip_doc(name, display_name, legs, hit_rate_note=None,
             qualified=None, empty_detail=None):
    odds = 1.0
    for lg in legs:
        odds *= lg["odds"]
    hit = 1.0
    by_id = {l["eventId"]: l for l in legs}
    for lg in legs:
        # p_win for DNB legs (raw_prob there is the not-lose probability);
        # raw_prob/100 otherwise (for DC it IS the outcome probability).
        v = VERDICTS_BY_ID.get(lg["eventId"], {})
        if lg["market"] == "Draw No Bet" and v.get("p_win") is not None:
            hit *= float(v["p_win"])
        else:
            hit *= lg["raw_prob"] / 100.0
    category = {"Overnight": "overnight",
                "NONSENIOR": "nonsenior"}.get(name, name)
    for lg in legs:
        _stamp_clean_floor(lg)
    # The below floor label binds to the reader name the slip
    # face prints. A caller passing the category key as the
    # display name would bind the label to the key and fail
    # the parity audit, so the slip name binds instead.
    label_name = name if display_name == category else display_name
    label = _parity_or_die().lottery_label(
        category, legs, display_name=label_name)
    # 23 Dec 2026 withheld recurrence: an honest empty early slip
    # carried only a hit-rate note, so the checklist failed it as
    # empty with no named reason. Stamp the qualified pool count
    # and the exact reason; never pad to clear the gate.
    empty = {}
    if not legs:
        q = len(legs) if qualified is None else int(qualified)
        detail = (empty_detail or
                  "no eligible early selection reached this slip")
        empty = {
            "qualified": q,
            "empty_reason": "%d qualified, 0 legs shipped: %s; "
                            "slip ships empty, never padded"
                            % (q, detail),
        }
    return {
        "name": name,
        "category": category,
        "display_name": display_name,
        "legs": legs,
        **empty,
        **({"notes": [label]} if label else {}),
        "combined_odds": round(odds, 2),
        "estimated_hit_rate": round(hit, 4),
        "mean_combined_score": round(sum(l["combined_score"] for l in legs) / len(legs), 2) if legs else 0,
        **({"hit_rate_note": hit_rate_note} if hit_rate_note else {}),
    }

VERDICTS_BY_ID = {}

def eligible(v):
    """Slip-eligibility contract (mirrors slip_builder.eligibility)."""
    if v.get("verdict") != "SELECTION":
        return False, f"not_selection:{v.get('verdict')}"
    gv = v.get("goal_verifier")
    if not isinstance(gv, dict):
        return False, "no_goal_verifier"
    action = gv.get("action")
    if action == "KEEP":
        audit = (gv.get("evidence_audit") or {}).get("verdict")
        if audit == "SUPPORTED":
            return True, "eligible"
        return False, f"audit_{audit}"
    if action == "KEEP_LABELLED":
        trig = (gv.get("trigger") or (gv.get("reason") or "").split(":")[0].strip())
        return False, f"keep_labelled:{trig}"
    if action == "SWAP":
        target = gv.get("swap_target_audit")
        if not isinstance(target, dict):
            return False, "swap_no_target_audit"
        tv = target.get("verdict")
        if tv == "SUPPORTED":
            return True, "eligible"
        return False, f"swap_target_{tv}"
    return False, f"unknown_action:{action}"

def _fixture_coverage(selections, legs, reasons=None):
    """Fixture coverage census for the early slips document.

    Every selected fixture is covered by a slip leg or named
    uncovered with its reason, so the checklist can prove no
    selected fixture was silently dropped. A selection with no
    recorded reason is named as dropped by the early clean gate
    or cap, never left blank.
    """
    reasons = reasons or {}
    covered_ids = {lg.get("eventId") for lg in legs or []}
    uncovered = []
    covered = 0
    for v in selections or []:
        eid = v.get("eventId")
        if eid in covered_ids:
            covered += 1
        else:
            uncovered.append({
                "eventId": eid,
                "reason": str(reasons.get(eid) or
                              "early clean gate or cap "
                              "removed the leg")})
    return {"selected": len(selections or []),
            "covered": covered,
            "uncovered": uncovered}


def _early_gate_record(eligible_count):
    if _empty_gate is None:
        raise SystemExit(
            "empty_majority_gate unavailable (%s) -- early board "
            "type cannot be frozen, do not book" % _EMPTY_GATE_ERR)
    return _empty_gate.frozen_record(
        "early", eligible_count, {})


def main():
    global VERDICTS_BY_ID
    mode = sys.argv[1] if len(sys.argv) > 1 else "merge"
    if mode == "merge":
        verdicts = []
        for s in ("A", "B", "C"):
            doc = load(os.path.join(RUN, f"early_verdicts_slice_{s}.json"))
            vs = doc["verdicts"] if isinstance(doc, dict) else doc
            print(f"slice {s}: {len(vs)} verdicts")
            verdicts.extend(vs)
        ids = [v["eventId"] for v in verdicts]
        assert len(ids) == len(set(ids)), "duplicate eventIds across slices"
        for v in verdicts:
            assert v.get("verdict") in ("SELECTION", "NO_BET"), v["eventId"]
            keys = list((v.get("evaluated_families") or {}).keys())
            assert keys == FAMILIES, f"{v['eventId']}: family keys {keys}"
            for k in FAMILIES:
                assert (v["evaluated_families"][k].get("combined_score") is not None), \
                    f"{v['eventId']}: family {k} has no combined_score"
            if v.get("verdict") == "SELECTION":
                assert v.get("specifier") is not None, v["eventId"]
                assert v.get("bookAs", {}).get("specifier") is not None, v["eventId"]
        verdicts.sort(key=lambda v: v["kickoff_wat"])
        # D-63: gate BEFORE slips are built or anything is booked.
        gate_report = _gate_early_or_die(verdicts)
        print(f"board_gate (early): {gate_report['counts']}")
        _generation_id = board_generation.begin_generation(
            RUN, early=True, run_date=DATE, reason="early merge",
            rotate_if_promoted=True, universe_ids=ids)
        atomic_write(os.path.join(RUN, "early_verdicts.json"),
                     {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                      "generation_id": _generation_id,
                      "verdicts": verdicts,
                      "longshot_watch": gate_report.get("longshot_watch", []),
                      "quarantined": gate_report.get("quarantined", []),
                      "board_gate": gate_report})
        # Binding Arbiter producer step, in code: promote the
        # finals into early_verdicts.json before any early slip
        # exists. Failure withholds and quarantines stale slips.
        promoted = _run_arbiter_producer_or_die(RUN)
        verdicts = promoted.get("verdicts") or []
        selections = _promoted_selections_or_die(RUN, verdicts)
        VERDICTS_BY_ID = {v["eventId"]: v for v in verdicts}
        senior_v, nonsenior_v = split_nonsenior(selections)
        senior_legs = [leg(v) for v in ranked_verdicts("overnight", senior_v)]
        nonsenior_legs = clean_early_legs(
            "nonsenior",
            [leg(v) for v in ranked_verdicts("nonsenior", nonsenior_v)]
        )[:NONSENIOR_MAX_LEGS]
        s = slip_doc("Overnight", "Overnight", senior_legs,
                     qualified=len(senior_v),
                     empty_detail="no senior early selection reached Overnight",
                     hit_rate_note="All early senior selections as one slip (pre-verifier board); "
                                   "the post-verifier rebuild keeps supported legs only. "
                                   "Non-senior early fixtures are on the NONSENIOR slip (D-17).")
        ns = slip_doc("NONSENIOR", "NONSENIOR", nonsenior_legs,
                      qualified=len(nonsenior_v),
                      empty_detail=("clean gate removed every leg"
                                    if nonsenior_v else
                                    "no non-senior early selection reached NONSENIOR"),
                      hit_rate_note="D-17: non-senior early fixtures (junior / reserve / youth / women's) "
                                    "as their own slip (pre-verifier board); the post-verifier rebuild keeps "
                                    "supported legs only. Cap 40, never a quota.")
        atomic_write(os.path.join(RUN, "early_slips.json"),
                     {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                      "generation_id": board_generation.resolve_generation(
                          promoted, run_dir=RUN, early=True),
                      "board_type": "early",
                      "arbiter_promoted": True,
                      "arbiter_promoted_at_wat": promoted.get(
                          "arbiter_promoted_at_wat"),
                      "arbiter_source": promoted.get("arbiter_source"),
                      "pool": "arbiter_final_picks_only",
                      "empty_majority_gate": _early_gate_record(
                          len(selections)),
                      "fixture_coverage": _fixture_coverage(
                          selections,
                          senior_legs + nonsenior_legs),
                      "hit_rate_method": "product of leg win probabilities (raw_prob/100; p_win for DNB legs, whose raw_prob is the not-lose probability)",
                      "slips": [s, ns]})
        # Lane 112: this write is the final early slips for
        # this pass, so bind the early Arbiter record to the
        # board on disk. Binding requires one shared
        # generation across the record, verdicts and slips;
        # anything else stays untouched and composition
        # refuses it by name.
        board_generation.bind_record_to_final_board(
            RUN, "early_arbiter_record.json", early=True)
        _run_early_artifacts_or_report(RUN, DATE)
        _run_early_integrity_or_report(RUN)
        _run_early_story_measurement_or_report(RUN)
        print(f"merged {len(verdicts)} verdicts; Overnight: {len(senior_legs)} legs, "
              f"combined odds {s['combined_odds']}, est hit rate {s['estimated_hit_rate']:.2%}, "
              f"mean score {s['mean_combined_score']}; "
              f"NONSENIOR: {len(nonsenior_legs)} legs, combined odds {ns['combined_odds']}, "
              f"est hit rate {ns['estimated_hit_rate']:.2%}, mean score {ns['mean_combined_score']}")
        print("Wrote early_verdicts.json and early_slips.json")
        return 0
    if mode == "rebuild":
        doc = load(os.path.join(RUN, "early_verdicts.json"))
        # Fail closed first: an unpromoted early board, a banned
        # final, or a verifier swap away from the Arbiter final
        # withholds here and leaves no bookable slips standing.
        verdicts = _require_promoted_early_board(RUN, doc)
        final_ids = {id(v) for v in
                     _promoted_selections_or_die(RUN, verdicts)}
        # D-63 second line: post-self-check rows are re-gated before
        # the supported-only rebuild that booking consumes.
        gate_report = _gate_early_or_die(verdicts)
        print(f"board_gate (early rebuild): {gate_report['counts']}")
        # Persist the gated verdicts before building slips. This
        # rebuild used to gate in memory and write only the slips,
        # so gate labels stamped here, including the verifier
        # labels on KEEP_LABELLED legs, never reached the canonical
        # early_verdicts.json and the final validator failed the
        # 24 Dec 2026 early board as unlabelled. The envelope is
        # preserved exactly, with only the verdicts replaced.
        _generation_id = board_generation.resolve_generation(
            doc, run_dir=RUN, early=True)
        _envelope = {key: value for key, value in doc.items()
                     if key not in board_generation.GENERATION_KEYS}
        _envelope["generation_id"] = _generation_id
        _envelope["verdicts"] = verdicts
        atomic_write(os.path.join(RUN, "early_verdicts.json"),
                     _envelope)
        VERDICTS_BY_ID = {v["eventId"]: v for v in verdicts}
        elig, inelig = [], []
        for v in verdicts:
            if v.get("verdict") == "SELECTION" \
                    and id(v) not in final_ids:
                inelig.append((v, "no_arbiter_final"))
                continue
            ok, reason = eligible(v)
            (elig if ok else inelig).append((v, reason))
        senior_elig = [(v, r) for v, r in elig if senior_eligible(v)[0]]
        nonsenior_elig = [(v, r) for v, r in elig if not senior_eligible(v)[0]]
        legs = [leg(v) for v in ranked_verdicts("overnight", [v for v, _ in senior_elig])]
        ns_legs = clean_early_legs(
            "nonsenior",
            [leg(v) for v in ranked_verdicts(
                "nonsenior", [v for v, _ in nonsenior_elig])]
        )[:NONSENIOR_MAX_LEGS]
        _inelig_detail = ", ".join(
            "%s x%d" % (r, sum(1 for _v, rr in inelig if rr == r))
            for r in sorted({r for _v, r in inelig})) or "none"
        s = slip_doc("Overnight", "Overnight", legs,
                     qualified=len(senior_elig),
                     empty_detail=("no supported senior early leg was eligible; "
                                   "ineligible: " + _inelig_detail),
                     hit_rate_note="Post-verifier rebuild: supported Arbiter finals only "
                                   "(KEEP+SUPPORTED; a verifier swap away from the "
                                   "Arbiter final withholds the board). "
                                   "Ineligible legs stay on the board, off the slip. "
                                   "Non-senior early fixtures are on the NONSENIOR slip (D-17).")
        ns = slip_doc("NONSENIOR", "NONSENIOR", ns_legs,
                      qualified=len(nonsenior_elig),
                      empty_detail=("clean gate removed every leg"
                                    if nonsenior_elig else
                                    "no supported non-senior early leg was eligible; "
                                    "ineligible: " + _inelig_detail),
                      hit_rate_note="D-17 post-verifier rebuild: supported non-senior legs only. "
                                    "Cap 40, never a quota.")
        atomic_write(os.path.join(RUN, "early_slips.json"),
                     {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                      "generation_id": _generation_id,
                      "board_type": "early",
                      "arbiter_promoted": True,
                      "arbiter_promoted_at_wat": doc.get(
                          "arbiter_promoted_at_wat"),
                      "arbiter_source": doc.get("arbiter_source"),
                      "pool": "arbiter_final_picks_only",
                      "empty_majority_gate": _early_gate_record(
                          len(elig)),
                      "fixture_coverage": _fixture_coverage(
                          [v for v, _r in elig + inelig
                           if v.get("verdict") == "SELECTION"],
                          legs + ns_legs,
                          {v["eventId"]: r for v, r in inelig}),
                      "hit_rate_method": "product of leg win probabilities (raw_prob/100; p_win for DNB legs, whose raw_prob is the not-lose probability)",
                      "slips": [s, ns]})
        report = {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                  "generation_id": _generation_id,
                  "board_gate": gate_report,
                  "eligible": [{"eventId": v["eventId"], "match": f"{v['home']} v {v['away']}",
                                "market": (v.get("bookAs") or {}).get("market_name") or v.get("market"),
                                "outcome": (v.get("bookAs") or {}).get("selection_desc") or v.get("outcome"),
                                "odds": v["odds"], "combined_score": v["combined_score"],
                                "slip": "NONSENIOR" if not senior_eligible(v)[0] else "Overnight",
                                "reason": r} for v, r in elig],
                  "ineligible": [{"eventId": v["eventId"], "match": f"{v['home']} v {v['away']}",
                                  "market": (v.get("bookAs") or {}).get("market_name") or v.get("market"),
                                  "outcome": (v.get("bookAs") or {}).get("selection_desc") or v.get("outcome"),
                                  "odds": v["odds"], "combined_score": v["combined_score"],
                                  "reason": r} for v, r in inelig]}
        # Lane 112: the post-verifier rebuild is the final
        # early slips the booker reads, so bind the early
        # Arbiter record to this board, generation checked.
        board_generation.bind_record_to_final_board(
            RUN, "early_arbiter_record.json", early=True)
        atomic_write(os.path.join(RUN, "early_slip_rebuild.json"), report)
        _run_early_artifacts_or_report(RUN, DATE)
        _run_early_integrity_or_report(RUN)
        _run_early_story_measurement_or_report(RUN)
        print(f"rebuild: {len(elig)} eligible, {len(inelig)} ineligible")
        for v, r in inelig:
            print(f"  INELIGIBLE {v['home']} v {v['away']} — {(v.get('bookAs') or {}).get('market_name') or v.get('market')} "
                  f"{(v.get('bookAs') or {}).get('selection_desc') or v.get('outcome')} @{v['odds']}: {r}")
        print(f"Overnight (supported only): {len(legs)} legs, combined odds "
              f"{s['combined_odds']}, est hit rate {s['estimated_hit_rate']:.2%}, "
              f"mean score {s['mean_combined_score']}")
        print(f"NONSENIOR (supported only): {len(ns_legs)} legs, combined odds "
              f"{ns['combined_odds']}, est hit rate {ns['estimated_hit_rate']:.2%}, "
              f"mean score {ns['mean_combined_score']}")
        print("Wrote early_slips.json and early_slip_rebuild.json")
        return 0
    print("usage: merge_early.py [merge|rebuild]")
    return 2

if __name__ == "__main__":
    sys.exit(main())
