"""run_checklist.py — execute the GOAT AI run checklist (plan §16).

Usage:
  python3 run_checklist.py <run_dir> [--verdicts f] [--slips f] [--booking f]
      [--codes f] [--report f] [--delivered "evidence"] [--final]

Reads the checklist template (run_checklist.json, same directory as this
script), verifies each item from the run folder's files, runs
validate_board.py for the machine-asserted rules, and writes:
  <run_dir>/checklist.json   — per-item status + evidence + board fingerprint
  <run_dir>/checklist.html   — the HTML fragment build_report.py appends
Exit 0 when no blocking item FAILs; exit 1 otherwise (a FAIL on a blocking
item stops the run — no booking, no delivery of that part).
With --final, a blocking item left PENDING also stops the run (the
pre-delivery gate: nothing may ship with an unchecked blocking item) —
except rep-deliver and wa-deliver, which are PENDING by design at checklist time (the
checklist runs after booking, before delivery) and close when the
checklist is re-run with --delivered at delivery time. wa-deliver closes
only when both WhatsApp runonce jobs exist on disk (standing fix, 9 Dec
2026 — the 9 Dec corrected board reached Telegram + main chat but never
WhatsApp because the recovery path had no WhatsApp step). A blocking FAIL
anywhere, and any other blocking PENDING, still stops a --final run.
In --final mode a missing --verifier FAILs an-verifier (M2, 2 Dec 2026):
null verifier_exit / verifier_result in checklist.json is a wiring
failure, never a pass — so a cron edit that drops the --verifier flag
cannot silently produce a "passing" checklist.
Statuses: PASS, FAIL, WARN, PENDING, N/A.

Fail-closed design (every hole the 1 Dec review found, closed):
  - A corrupt input file is a FAIL on the items that depend on it, never a
    silent N/A and never an empty default (B17). load() returns its default
    only on FileNotFoundError and raises ValueError on a parse error; a
    corrupt template is a clear error and exit 2.
  - The validator runs whenever verdicts exist, with or without a slips
    file, and its stderr is captured into the evidence. val_status() returns
    FAIL (never PASS) when the validator errored or produced no RESULT line
    (B3). A checklist that says PASS when the validator never ran is the
    hole that let the v6 board through unvalidated.
  - is_srl is case-insensitive (A1). acq-count reconciles the sweep total
    and the missing-inventory check independently — a missing inventory is a
    FAIL even when the count reconciles (A2). acq-identity actually checks
    the level label on every verdict instead of claiming it in the evidence
    (A3). acq-enrich requires the coverage keys (no default-to-1) and
    spot-checks the claimed shares against events.json statscoverage (A4).
  - an-checklist compares each verdict's evaluated_families against the
    families the event's inventory actually offers (B14). an-halves-data
    covers Win Either Half selections too and asserts a >=5-meeting H2H
    sample (B15). an-previews enforces the full 10-source treatment (>=10
    previews) for the top 20, the near-gate fixtures (|raw_edge| <= 3) and
    the thin-data fixtures — the template used to say >=5 with no decision
    behind it (B16).
  - slip-build checks the category names against the approved 26,
    FAILs on banned category names, and verifies each slip's legs are
    ranked by the category's effective rank_key from slips_config.json
    (Phase 4: edge / story_conviction / calibrated_p c_hat; flag OFF:
    rank_key_legacy), with slip_builder's exact tuple/tie handling.
    an-checklist reads the canonical family register from goat_merge.py
    (WHITELIST_FAMILIES + CUT_FAMILIES), never a hardcoded copy.
    wa-deliver PASSes only on WhatsApp jobs created for THIS board
    (after booking, or carrying this board's codes), so a replacement
    board cannot close on the morning jobs. The OddsPapi spend cap
    WARNs on rep-calib; spend control never withholds a board.
  - A booking file without a 'slips' dict fails every book item (the flat
    booking_v5.json shape passed vacuously before) (C2). book-verify FAILs
    when a slip has an error, no code, or no totalOdds; when the ticket
    legs differ from the booked legs; when the shortfall is unaccounted for;
    when a booked slip has no codes.json entry; and when a code in
    codes.json has no matching booking slip or is a superseded code (C1,
    C3, C10, C12). A faithful drop (F-245: booked 0, the whole shortfall
    accounted in unmatched under allowed reasons, no code, no totalOdds)
    is exempt from the no-code / no-codes.json-entry problems — a code
    with zero legs is never created, so the missing code is the correct
    record. It compares each booked leg's (marketId, specifier,
    outcome) triple against the slip leg, allowing only the documented
    outcome-prefix fallback (C9). The drop-reason allowlist matches the
    binder's real vocabulary (C11).
  - rep-build counts the fixture cards and the Selection/No-bet badges in
    report.html and compares them with the verdicts tally (D4).
  - checklist.json and checklist.html are written atomically (temp file +
    os.replace) so a crash cannot leave a half-written file (D2), and
    checklist.json records a fingerprint (file hashes + counts) of the
    verdicts/slips files it verified, so build_report.py can refuse a stale
    checklist (D3). The HTML fragment escapes every field (D1).

Fail-closed fixes from the focused review (1 Dec 2026, findings 1/2/5/6/8):
  - --final exempts rep-deliver and wa-deliver from the PENDING check
    (finding 1): both are PENDING by design at checklist time, so the
    gate as wired exited 1 on a clean board. Any other blocking PENDING
    still stops a --final run.
  - A wrong-shaped board FAILs its item instead of crashing the gate
    (finding 2): a non-dict evaluated_families FAILs an-checklist, and
    combined_score / raw_edge / previews_found go through a numeric guard
    before any sort or comparison, so a None/str value cannot kill the run.
  - A verdicts file that is present but yields no verdicts (wrong shape or
    empty) FAILs the analysis items and slip-validate instead of going
    N/A with exit 0 (finding 5). A missing file still goes N/A.
  - The C9 triple check is skipped only for pre-fix booking files (dated
    1 Dec 2026 or earlier, which predate bound-marketId recording); a later
    booking file whose legs record no bound ids FAILs book-verify (finding 6).
  - an-rule21 FAILs on a no-bet without a structured no_bet_reason_code
    (finding 8, plan §6 rule 21 — the code is required from the 2 Dec run);
    the checklist checks it directly, so the item cannot pass on a
    validator WARN.
"""
import ast
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone, date, timedelta

# ORACLE import item 2: the run manifest (machine-readable contract of
# the run, written beside checklist.json). Same dir; stdlib only.
from run_manifest import build_manifest, write_manifest_atomic, CostCapExceededError
import board_presentation  # dash guard for the checklist fragment
import run_date as _run_date  # one calendar date from any run label
import postbooking_quality  # booked and rendered board quality gate
import booking_links  # one proven market alias table
import empty_majority_gate
import board_generation
import delivery_deadline as dd

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "run_checklist.json")
VALIDATOR = os.path.join(HERE, "validate_board.py")
VERIFY_FIXTURES = os.path.join(HERE, "verify_fixtures_file.py")


def post_backfill_gate_problem(name, entry):
    """Book-verify problem from a booking entry's gate record.

    A below-half suppression with no code minted is an explained
    shortfall, not a gate violation: the gate record carries
    ok False, an empty violations list, and the below_half record
    naming achieved odds, target, and legs (24 Dec 2026 Bold 20).
    Real violations always fail. A gate failure with neither
    violations nor a below-half record fails closed, because an
    unexplained gate failure must never read as a pass. A
    below-half record beside a minted code also fails: suppression
    means no code may exist for that slip.
    """
    gate = (entry or {}).get("post_backfill_gate")
    if not isinstance(gate, dict) or gate.get("ok", True):
        return None
    violations = [str(v) for v in (gate.get("violations") or []) if v]
    if violations:
        return (f"{name}: post-backfill gate violations: "
                f"{'; '.join(violations)}")
    if gate.get("below_half") and (entry or {}).get("code"):
        # Below half books under its achieved name since
        # 24 Dec 2026, so a code beside the record is the
        # expected shape, not a violation.
        return None
    if gate.get("below_half"):
        return (f"{name}: below-half slip has no code, which is "
                f"the discarded suppression shape; it must book "
                f"under its achieved name or name a real "
                f"booking failure")
    return (f"{name}: post-backfill gate failed with no violation "
            f"or shortfall recorded")


def report_fixture_card_count(html_text):
    """Fixture cards printed in the report page.

    The current report renders one article with class fixture
    reveal per fixture. The older report rendered one section
    with class card per fixture. Count the current markup
    first and fall back to the older markup, never both, so a
    page carrying both shapes is not double counted. On
    22 Dec 2026 the checklist counted zero with only the older
    selector while the design checker counted sixty five,
    withholding a sound board at the final checklist.
    """
    current = html_text.count("class='fixture reveal'")
    if current:
        return current
    return (html_text.count("<section class='card'")
            or html_text.count("class='card'"))

def _family_register():
    """The canonical family register, read from its single source:
    goat_merge.py's WHITELIST_FAMILIES + CUT_FAMILIES (Phase 1 register,
    21 whitelist + 1 cut = 22 keys). Parsed with ast, never imported —
    importing goat_merge would drag the merge engine (and its side
    effects) into the checklist, and a hardcoded copy here is exactly
    what staled: the old 19-key literal lacked anytime_goalscorer,
    draw_or_btts and shots_on_target, so an-checklist FAILed every
    Phase-1 board by construction (11 Dec 2026). Returns None when the
    register cannot be read; an-checklist then FAILs loudly instead of
    guessing a family set."""
    path = os.path.join(HERE, "goat_merge.py")
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=path)
    except (OSError, SyntaxError):
        return None
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if target.id not in ("WHITELIST_FAMILIES", "CUT_FAMILIES"):
            continue
        call = node.value
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id in ("frozenset", "set") and len(call.args) == 1
                and isinstance(call.args[0], (ast.Set, ast.List, ast.Tuple))):
            return None
        keys = set()
        for elt in call.args[0].elts:
            if not (isinstance(elt, ast.Constant) and isinstance(elt.value, str)):
                return None
            keys.add(elt.value)
        found[target.id] = keys
    if set(found) != {"WHITELIST_FAMILIES", "CUT_FAMILIES"} or not found["WHITELIST_FAMILIES"]:
        return None
    return frozenset(found["WHITELIST_FAMILIES"] | found["CUT_FAMILIES"])


CANONICAL = _family_register()
BADGE = {"PASS": "#1a7f37", "FAIL": "#cf222e", "WARN": "#9a6700",
         "PENDING": "#57606a", "N/A": "#57606a"}
# Strategy slips (17 Dec 2026): 12 categories plus Lottery,
# xG 10 and NONSENIOR shadow, Overnight early-pass only.
# Earlier structure (plan §14, 2 Dec 2026 slip structure
# as approved by Peter ~08:47 WAT, plus xg_10, Peter-ordered 5 Dec 2026,
# plus nonsenior, D-17, Peter, 10 Dec 2026, plus Top 5, Phase 4 adopted
# slip list, Peter, 10 Dec 2026 ~19:50 WAT;
# display names from slips_config.json).
APPROVED_CATEGORIES = {
    # Twenty-six active categories, Peter decision 23 Dec 2026
    # extended 28 Dec 2026 Best 40 five: thirteen core and
    # thirteen optional. Six retired
    # categories stay in the display map below only so historical
    # boards resolve; they are not approved for a new board.
    "3 odds", "3.0 Odds Enhanced", "Double Pick", "Steady 5",
    "Bold 10", "Bold 20", "Long 50", "Long 100+", "Goal Rush",
    "Corners Rush 10", "Halves 10", "Value Picks",
    "Banker Treble", "Clean Sheet", "EV+ Six", "Single Pick",
    "Singles Basket (separate codes)", "Lottery ticket", "xG 10",
    "NONSENIOR", "Overnight",
    # Best 40 five, Peter 28 Dec 2026, optional class.
    "Oracle only Best 40", "GOAT only Best 40",
    "Oracle and GOAT Best 40", "Oracle and GOAT Agreement 40",
    "Arbiter Best 40",
}
# Re-run slips from 1 Dec, which are not daily categories but are legitimate.
RERUN_CATEGORIES = {"top_10", "top_40", "over15_3odds"}
# Display name -> normalized (config) name. The map covers the
# approved 26 slips plus retired names, so old boards still resolve.
# slips_config.json is the source of truth (categories[].display /
# categories[].name); this map mirrors it so the book items can resolve
# DISPLAY names (slips.json slip names, codes.json "codes" dict) against
# NORMALIZED names (booking file "slips" keys). NE23, 2 Dec 2026: the
# regen final gate failed slip-merge + book-verify on this keying mismatch
# alone — the slips were in the booking file under their normalized names.
SLIP_DISPLAY_TO_NORMALIZED = {
    "3 odds": "three_odds",
    "3.0 Odds Enhanced": "three_odds_enhanced",
    "Goal Rush": "goal_rush",
    "Top 5": "top_5",
    "100 odds": "hundred_odds",
    "1000 odds": "thousand_odds",
    "Lottery ticket": "lottery_ticket",
    "20,000 odds": "twenty_thousand_odds",
    "Defensible 10": "defensible_10",
    "Match result 10": "match_result_10",
    "Halves 10": "halves_10",
    "Corners 10": "corners_10",
    "Corners Rush 10": "corners_10",
    "xG 10": "xg_10",
    "NONSENIOR": "nonsenior",
    "Overnight": "overnight",
    "Steady 2": "steady_2", "Double Pick": "steady_2",
    "Single Pick": "single_pick",
    "Oracle only Best 40": "oracle_best_40",
    "GOAT only Best 40": "goat_best_40",
    "Oracle and GOAT Best 40": "oracle_goat_best_40",
    "Oracle and GOAT Agreement 40": "agreement_best_40",
    "Arbiter Best 40": "arbiter_best_40",
    # Historical aliases only, so a retired row on a new board
    # resolves and is rejected. They are not approved categories.
    "Top 3 by Slip Score (provisional)": "top_3_slip_score",
    "Short 5 by Slip Score (provisional)": "top_5_slip_score",
    "Top 8 by Slip Score (provisional, step-up only)": "top_8_slip_score",
    "Non-Under Three": "non_under_three",
    "Singles Basket (separate codes)": "singles_basket",
    "Steady 5": "steady_5",
    "Bold 10": "bold_10", "Bold 20": "bold_20",
    "Long 50": "long_50", "Long 100+": "long_100",
    "Value Picks": "value_picks", "Banker Treble": "banker_treble",
    "Clean Sheet": "clean_sheet",
    "EV+ Six": "ev_plus_six", "Verified Three": "verified_three",
    "Plus-Line Away Five": "plus_line_away_five",
}
SLIP_NORMALIZED_TO_DISPLAY = {v: k for k, v in SLIP_DISPLAY_TO_NORMALIZED.items()}
# D-21 (10 Dec 2026): the internal (normalized) names are approved
# too — slips.json now keys slips by "category", so a renamed slip
# ("99.59 odds") arrives at the slip-build check under its internal
# name, not its display name.
# Derived from APPROVED_CATEGORIES, never from the whole display map:
# the map keeps retired names for resolving old boards, and deriving
# from it would silently re-approve them. One list, no drift.
APPROVED_INTERNAL = {SLIP_DISPLAY_TO_NORMALIZED[d]
                     for d in APPROVED_CATEGORIES}


def slip_canonical(name):
    """A slip name resolved to its normalized (config) key, so DISPLAY and
    NORMALIZED spellings of the same slip compare equal. Unknown names
    pass through unchanged (1 Dec re-run categories, test fixtures)."""
    if isinstance(name, str) and name in SLIP_DISPLAY_TO_NORMALIZED:
        return SLIP_DISPLAY_TO_NORMALIZED[name]
    return name


def slip_product_category(name, entry=None):
    """Product identity, preserving numbered Singles Basket rows.

    singles_basket_01, the full display name with its number, a
    string singles_index and slip_id all resolve through the one
    shared derivation in slip_builder. The family name alone is
    not a product identity for duplicate code detection.
    """
    entry = entry or {}
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import slip_builder
        category = slip_builder.canonical_product_category(entry, name)
    except Exception:
        category = entry.get("category") or slip_canonical(name)
        if category == "singles_basket":
            match = re.search(r"(\d+)\s*$", str(
                entry.get("slip_id") or name
                or entry.get("display_name") or ""))
            if match:
                category = "singles_basket_%02d" % int(match.group(1))
    return slip_canonical(category)


def code_parts(value):
    """Code strings from a stored value in any shape.

    Plain and comma joined strings, list values and dictionary
    values carrying a code field split to the same parts, matching
    slip_builder.code_parts.
    """
    if isinstance(value, dict):
        return code_parts(value.get("code"))
    if isinstance(value, (list, tuple)):
        found = []
        for item in value:
            found.extend(code_parts(item))
        return found
    return [part.strip() for part in str(value or "").split(",")
            if part.strip()]


def slip_legs_for(slip_legs, name):
    """The legs of one slip from a {name: legs} mapping, accepting either
    the DISPLAY or the NORMALIZED spelling of the name."""
    if name in slip_legs:
        return slip_legs[name]
    if isinstance(name, str):
        if name in SLIP_NORMALIZED_TO_DISPLAY:
            return slip_legs.get(SLIP_NORMALIZED_TO_DISPLAY[name], [])
        if name in SLIP_DISPLAY_TO_NORMALIZED:
            return slip_legs.get(SLIP_DISPLAY_TO_NORMALIZED[name], [])
    return []


def _env_flag(name):
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


# Flags whose value changes how a built board must be judged: slip
# rank order (Phase 4) and combined_score weights (Phase 7).
BOARD_FLAG_NAMES = ("GOAT_PHASE4_PRICE_BLIND_RANKING",
                    "GOAT_PHASE7_OBJECTIVE")


def apply_board_flags(sdata):
    """Apply the board's stamped build_flags over the shell env.

    16 Dec 2026: the replacement board was built with the rollout
    flags ON, the final checklist ran without them, and a correct
    board FAILed an-score (R22 LowVar weight), slip-build (lottery
    rank order) and slip-validate. The stamp in slips.json is the
    board's own record; it wins over the checker shell for both
    this process (rank checks) and the validator subprocess
    (inherited env). No stamp (legacy board) changes nothing, so
    the flag-OFF rollback path keeps shell behaviour. Returns True
    when a stamp was applied."""
    flags = sdata.get("build_flags") if isinstance(sdata, dict) else None
    if not isinstance(flags, dict):
        return False
    applied = False
    for name in BOARD_FLAG_NAMES:
        if isinstance(flags.get(name), bool):
            os.environ[name] = "1" if flags[name] else "0"
            applied = True
    return applied


def load_slip_categories():
    """{normalized name: category} from slips_config.json beside this
    script — the source of truth for slip definitions, rank keys
    included. Returns (categories, error). A hardcoded rank table here
    is what staled: Phase 4 slips rank by edge / story_conviction /
    calibrated_p, and the old combined-score-only check FAILed a
    correctly built thousand_odds by construction (11 Dec 2026)."""
    path = os.path.join(HERE, "slips_config.json")
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        return None, f"slips_config.json unreadable: {e}"
    cats = {}
    for cat in cfg.get("categories") or []:
        if isinstance(cat, dict) and cat.get("name"):
            cats[cat["name"]] = cat
    if not cats:
        return None, "slips_config.json has no categories"
    return cats, None


def effective_rank_key(cat, phase4=None):
    """The rank key a category builds with under the current flags,
    mirroring slip_builder._effective_rank_key: Phase 4 flag ON reads
    rank_key; OFF reads rank_key_legacy (the old combined_score) when
    the category names one, else rank_key. phase4 is the flag
    stamped into slips.json at build time when present (16 Dec
    2026: builder ON, checklist env OFF, correct slips FAILed);
    None falls back to this process's environment for old boards."""
    if _env_flag("GOAT_PHASE4_PRICE_BLIND_RANKING") \
            if phase4 is None else phase4:
        return cat.get("rank_key") or "combined_score"
    return cat.get("rank_key_legacy") or cat.get("rank_key") or "combined_score"


def _rank_num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def leg_rank_key(rank_key, leg, verdict=None):
    """The ascending sort key slip_builder ranks this leg by, or None
    when the leg does not carry the fields to verify it (the caller
    WARNs — unverifiable is never a silent pass, and a non-numeric
    field must never crash the gate). Leg fields win; the verdict
    fills gaps the slips projection drops (score_breakdown, value_edge,
    c_hat). Tie handling mirrors slip_builder's RANKERS exactly,
    including the Phase 7 tie-break change and the story-conviction
    fallback for legs without a conviction."""
    if not isinstance(leg, dict):
        return None
    x = dict(verdict) if isinstance(verdict, dict) else {}
    x.update(leg)
    kickoff = x.get("kickoff_wat") or ""
    if not isinstance(kickoff, str):
        kickoff = str(kickoff)
    combined = _rank_num(x.get("combined_score"))
    raw_prob = _rank_num(x.get("raw_prob"))
    if rank_key == "combined_score":
        if combined is None:
            return None
        return (-combined, -(raw_prob or 0.0), kickoff)
    if rank_key == "corrected_score":
        corrected = _rank_num(x.get("corrected_score"))
        if corrected is None:
            return None
        return (-corrected, -(raw_prob or 0.0), kickoff)
    if rank_key in ("edge", "edge_winsorized"):
        sb = x.get("score_breakdown") if isinstance(x.get("score_breakdown"), dict) else {}
        # Family best-line / final-selection legs rank by calibrated
        # edge (value_edge) in slip_builder — verify that order.
        if str(x.get("sourced_from") or "").startswith("family_"):
            # Alternative-market leg: only the LEG's own value_edge
            # ranks it; the verdict's is the final selection's edge.
            edge = _rank_num(leg.get("value_edge"))
            if edge is None:
                return None
        elif _rank_num(leg.get("ranking_edge")) is not None:
            edge = _rank_num(leg.get("ranking_edge"))
        else:
            edge = _rank_num(sb.get("edge"))
        if edge is None:
            edge = _rank_num(x.get("value_edge"))
        if edge is None:
            return None
        if _env_flag("GOAT_PHASE7_OBJECTIVE"):
            return (-edge, -(raw_prob or 0.0), kickoff)
        return (-edge, -(combined or 0.0), kickoff)
    if rank_key == "calibrated_p":
        # c_hat; the delivered Tier 1 leg carries c_hat as confidence.
        c_hat = _rank_num(x.get("c_hat"))
        if c_hat is None and x.get("sourced_from") == "tier1_calibrated_pool":
            c_hat = _rank_num(x.get("confidence"))
        if c_hat is None:
            return None
        return (-c_hat, kickoff)
    if rank_key == "story_conviction":
        conv = x.get("story_conviction")
        if (isinstance(conv, (list, tuple)) and len(conv) == 4
                and all(_rank_num(c) is not None for c in conv)):
            return (0, -float(conv[0]), -float(conv[1]), -float(conv[2]),
                    -float(conv[3]), kickoff)
        if _env_flag("GOAT_PHASE7_OBJECTIVE"):
            return (1, 0.0, 0.0, 0.0, 0.0, -(raw_prob or 0.0), kickoff)
        return (1, 0.0, 0.0, 0.0, 0.0, -(combined or 0.0),
                -(raw_prob or 0.0), kickoff)
    return None


def cplus_rank_key(leg, verdict=None):
    """C-plus slip rank key (F-350/F-351): penalty tier first
    (clean before labelled), then haircut ranking edge descending.

    The pre-C-plus checker verified printed value_edge /
    story_conviction order and FAILed a correctly built C-plus
    board (12 Dec slip-build). Leg fields win; the verdict fills
    gaps the slips projection drops (gate_labels, ranking_edge).
    Delegates to slip_builder.cplus_rank_key so checker and
    builder can never drift; a local fallback keeps the checklist
    runnable if the builder is absent."""
    if not isinstance(leg, dict):
        return None
    x = dict(verdict) if isinstance(verdict, dict) else {}
    for k, v in leg.items():
        if v is not None:
            x[k] = v
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import slip_builder as _sb
        return _sb.cplus_rank_key(x)
    except Exception:
        penalty = _rank_num(x.get("ranking_penalty_pts"))
        if penalty is None:
            penalty = 25.0 * len(x.get("gate_labels") or [])
        edge = _rank_num(x.get("value_edge")) or 0.0
        return (penalty, -edge, str(x.get("kickoff_wat") or ""),
                str(x.get("eventId") or ""))


def category_rank_key(cat, leg, verdict=None, phase4=None):
    """Order key for one leg in its category (F-354).

    Delegates to slip_builder.category_rank_key -- the builder's
    own final-sort key -- so checker and builder cannot drift.
    Leg fields win; the verdict fills projection gaps, except a
    family best-line leg never inherits the final selection's
    score_breakdown (that polluted its edge on 13 Dec)."""
    if not isinstance(leg, dict):
        return None
    x = dict(verdict) if isinstance(verdict, dict) else {}
    if str(leg.get("sourced_from") or "").startswith("best40:"):
        # A Best 40 leg is one engine's own leg. The verdict row
        # is the Arbiter final selection for the fixture, often
        # the other engine's market, with its own gate labels,
        # penalty and score. Borrowing any of it ranked the leg
        # on numbers it never carried and failed four correctly
        # built Best 40 rows on 2 Jan 2027 replay2. The leg's
        # own rank fields ride into slips.json, so judge those.
        x = {}
    if str(leg.get("sourced_from") or "").startswith(
            ("family_", "tier1_")):
        # Alternative-market leg: no selection-specific verdict field
        # may fill its gaps. implied_prob/p_push/gate_labels from
        # the final selection changed the EV lower bound and FAILed
        # 9 correctly ranked slips (16 Dec slip-build); its
        # goal_verifier labels likewise inflated the leg penalty
        # tier past the builder's own leg penalty and FAILed
        # thousand/match/halves/corners rank order the same day.
        # Story and audit fields are selection-specific too: on
        # 24 Dec 2026 the final selection's story_disagrees joined
        # a family leg's own weak parity audit, added a story-weak
        # penalty the builder never applied, and FAILed correctly
        # ordered Goal Rush and Halves 10 slips.
        for _k in ("score_breakdown", "ranking_edge", "implied_prob",
                   "p_push", "p_push_pct", "p_draw", "gate_labels",
                   "p_fair_live", "p_win_pct", "p_lose_pct",
                   "ev_value", "value_edge", "c_hat", "lb_ev",
                   "goal_verifier", "ranking_penalty_pts",
                   "combined_score_labelled", "story_conviction",
                   "story_disagrees", "story_exact_match",
                   "story_aligned_fallthrough", "story_data_100",
                   "story_pick", "engine_selfcheck",
                   "evidence_verdict",
                   "evidence_audit_accepted_verdict",
                   "evidence_audit_stale", "flag_for_review",
                   "flag_reasons", "speculative",
                   "speculative_labels"):
            x.pop(_k, None)
    for k, v in leg.items():
        if v is not None:
            x[k] = v
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import slip_builder as _sb
    return _sb.category_rank_key(cat, x, phase4=phase4)


def slip_rank_keys(cat, key, legs, verdict_by_id, phase4=None):
    """Rank keys for every leg of one slip, in slip order.

    A configured category is ALWAYS verified with the builder's own
    category_rank_key, whatever its effective rank_key. The legacy
    combined_score categories (Phase 4 flag OFF) build in
    penalty-labelled score order (combined_score_labelled =
    combined_score - ranking penalty, C-plus clean-before-labelled),
    so verifying them against the RAW combined_score FAILed a
    correctly built board (14 Dec 2026: lottery_ticket,
    defensible_10, match_result_10, halves_10). Only unconfigured
    re-run categories fall back to leg_rank_key."""
    if cat is not None:
        return [category_rank_key(cat, x,
                                  verdict_by_id.get(x.get("eventId")),
                                  phase4=phase4)
                for x in legs]
    return [leg_rank_key(key, x, verdict_by_id.get(x.get("eventId")))
            for x in legs]


_XG_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_XG_JOIN_FILE_RE = re.compile(r"^xg_join_(\d{4}-\d{2}-\d{2})\.json$")


def resolve_xg_join(run):
    """Find the xG join report for a run folder. Returns
    (report, error, xg_date).

    The day folder is named by date (2026-12-15) but revised and
    final boards live in subfolders (final-1710, revised-1254).
    Deriving the date from the folder basename alone looked for
    xg_join_final-1710.json, which never exists, and FAILed
    acq-xg-fresh on every final board even when the real report
    sat in the same folder (15 Dec 2026). Resolution order:
    folder basename if it is a date, else parent folder basename
    if it is a date, else the single dated xg_join report in the
    folder. The report is read from the run folder first, then
    the parent day folder. A report whose own date field does
    not match the file date is an error, never a pass, so a
    stale copied report cannot satisfy the check."""
    run = os.path.normpath(run)
    base = os.path.basename(run)
    parent = os.path.dirname(run)
    # A suffixed folder (2026-12-23-fresh) carries its date as a
    # prefix. Reading only an exact date name looked for
    # xg_join_2026-12-23-fresh.json, which never exists.
    xg_date = (_run_date.calendar_date(base)
               or _run_date.calendar_date(os.path.basename(parent)))
    if xg_date is None:
        found = []
        try:
            found = sorted(m.group(1) for m in
                           (_XG_JOIN_FILE_RE.match(f)
                            for f in os.listdir(run)) if m)
        except OSError:
            found = []
        if len(found) == 1:
            xg_date = found[0]
    if xg_date is None:
        return None, None, base
    for folder in (run, parent):
        path = os.path.join(folder, f"xg_join_{xg_date}.json")
        if os.path.exists(path):
            xj, xj_err = safe_load(path)
            if isinstance(xj, dict) and xj.get("date") not in (None, xg_date):
                return None, (f"report date {xj.get('date')!r} does not "
                              f"match file date {xg_date!r}"), xg_date
            return xj, xj_err, xg_date
    return None, None, xg_date


def _valid_count(found, total):
    """True only for plain int counts with 0 <= found <= total and
    a positive total. Booleans, floats (even whole ones), NaN and
    strings are not counts and are never quoted as a rate."""
    return (type(found) is int and type(total) is int
            and total > 0 and 0 <= found <= total)


def _xg_found_rate_evidence(cov):
    """Per-board xG found-rate for checklist evidence (Gap 3).

    Real xG found N/M fixtures + percent, from the union count
    (either source, once per fixture) xg_join writes, so a
    FotMob-only board never quotes 0% real. Legacy coverage with
    no union is quoted source-labelled per source, never pooled
    and never as a real total it cannot prove. APWin shadow is
    quoted beside it over its own fixture denominator, under its
    own label, never pooled into real (16 Dec 2026: real 0/152,
    APWin shadow 20/152). Any count that is not a plain int inside
    its denominator omits that quote only.
    """
    cov = cov if isinstance(cov, dict) else {}
    total = cov.get("verdicts")
    parts = []
    if "verdicts_with_real_xg" in cov:
        union = cov.get("verdicts_with_real_xg")
        if _valid_count(union, total):
            parts.append(f"xG found {union}/{total} fixtures "
                         f"({union / total:.1%}) real")
    else:
        footy = cov.get("verdicts_with_xg")
        fotmob_block = cov.get("fotmob")
        fotmob = fotmob_block.get("verdicts_with_xg") \
            if isinstance(fotmob_block, dict) else None
        if fotmob_block is None:
            if _valid_count(footy, total):
                parts.append(f"xG found {footy}/{total} fixtures "
                             f"({footy / total:.1%}) real")
        elif _valid_count(footy, total) and _valid_count(fotmob, total):
            if footy == 0 or fotmob == 0:
                union = footy + fotmob
                parts.append(f"xG found {union}/{total} fixtures "
                             f"({union / total:.1%}) real")
            else:
                # No union recorded and both sources found some:
                # the overlap is unknown, so label each source.
                parts.append(
                    f"FootyStats xG found {footy}/{total} fixtures "
                    f"({footy / total:.1%}); FotMob xG found "
                    f"{fotmob}/{total} fixtures ({fotmob / total:.1%})")
    shadow = cov.get("apwin_shadow") or {}
    if isinstance(shadow, dict):
        both = shadow.get("fixtures_both_teams")
        fixtures = shadow.get("fixtures")
        if _valid_count(both, fixtures):
            parts.append(f"APWin shadow {both}/{fixtures} full "
                         f"fixtures ({both / fixtures:.1%}, shadow "
                         "only, not pooled into real xG)")
            rec = shadow.get("reconciliation")
            if isinstance(rec, dict):
                vb = rec.get("verdict_both_teams")
                vf = rec.get("verdict_fixtures")
                if _valid_count(vb, vf):
                    parts.append(
                        f"APWin shadow on verdict population "
                        f"{vb}/{vf} fixtures (unique eventIds; "
                        f"{rec.get('both_not_in_verdicts')} both-teams "
                        f"full fixture(s) not in verdicts)")
    return ("; " + "; ".join(parts)) if parts else ""


PREBOOKING_PENDING = frozenset({
    "book-live", "book-buffer", "book-verify",
    "postbook-quality", "rep-deliver", "wa-deliver"})


def force_prebooking_pending(items):
    """Force the six post-booking items pending before booking.

    Stale booking, codes or delivery records from an earlier
    board must never pass these items for the board now being
    judged. The pre-booking pass therefore overwrites whatever
    those side records made the items read, before summary
    counts and the final gate are computed. The post-booking
    final and closeout passes judge the same six items from
    real booking and delivery evidence.
    """
    for item_id in PREBOOKING_PENDING:
        item = items.get(item_id)
        if isinstance(item, dict):
            item["blocking"] = True
            item["status"] = "PENDING"
            item["evidence"] = (
                "pre-booking pass: this item is judged after "
                "booking or delivery, so stale booking, codes "
                "or delivery evidence cannot pass it before "
                "this board books")
    return items


def prebooking_slip_merge_status(verdicts, slips_doc,
                                 slips_error=None):
    """Judge slips against verdict selections before booking.

    The post-booking slip-merge item reconciles slips with
    the booking file. Before booking there is no booking
    file for this board, and a stale one must never be read.
    The pre-booking question is narrower and real: every leg
    in every slip, singles included, must reconcile to a
    selection verdict, with no duplicate fixture inside one
    slip and at least one leg in total. Anything else fails
    by name instead of reading pending forever.
    """
    if slips_error:
        return ("FAIL",
                "slips file is corrupt, so the pre-booking "
                "slip merge cannot be verified: %s"
                % slips_error)
    selection_ids = {
        row.get("eventId") for row in verdicts or []
        if isinstance(row, dict)
        and row.get("verdict") == "SELECTION"
        and row.get("eventId")}
    if isinstance(slips_doc, dict) \
            and isinstance(slips_doc.get("slips"), list):
        entries = slips_doc["slips"]
    elif isinstance(slips_doc, list):
        entries = slips_doc
    elif isinstance(slips_doc, dict):
        entries = []
        for name, entry in slips_doc.items():
            if isinstance(entry, dict) \
                    and isinstance(entry.get("legs"), list):
                entries.append(dict(entry, category=name))
            elif isinstance(entry, list):
                entries.append({"category": name,
                                "legs": entry})
    else:
        entries = []
    if not entries:
        return ("FAIL",
                "no slips exist to reconcile with the "
                "selection verdicts before booking")
    problems = []
    total_legs = 0
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append("a slip entry is not a record")
            continue
        name = entry.get("category") or entry.get("name") \
            or "unnamed slip"
        legs = entry.get("legs")
        if not isinstance(legs, list):
            problems.append(
                "%s carries no leg list" % name)
            continue
        groups = [legs]
        singles = entry.get("singles") or []
        if not isinstance(singles, list):
            problems.append(
                "%s carries a malformed singles list" % name)
            singles = []
        for single in singles:
            if isinstance(single, dict) \
                    and isinstance(single.get("legs"), list):
                groups.append(single["legs"])
            else:
                groups.append([single])
        for group in groups:
            seen = set()
            for leg in group:
                event_id = leg if isinstance(leg, str) else (
                    leg.get("eventId")
                    if isinstance(leg, dict) else None)
                if not event_id:
                    problems.append(
                        "%s carries a leg with no fixture "
                        "identity" % name)
                    continue
                total_legs += 1
                if event_id in seen:
                    problems.append(
                        "%s repeats fixture %s inside one "
                        "slip" % (name, event_id))
                seen.add(event_id)
                if event_id not in selection_ids:
                    problems.append(
                        "%s leg fixture %s is not a "
                        "selection verdict on this board"
                        % (name, event_id))
    if total_legs < 1:
        problems.append(
            "every slip is empty, so there is no board to book")
    if problems:
        return "FAIL", "; ".join(problems)
    return ("PASS",
            "%d slip leg(s) across %d slip entries reconcile "
            "to selection verdicts before booking; the "
            "booking file is judged after booking, never "
            "from stale side records"
            % (total_legs, len(entries)))


def final_gate(out_items, final, closeout=False,
               ship_with_fail_reason=None, prebooking=False):
    """(blocked, nonblocking_fail_ids) for the checklist exit code.

    Peter rule (18 Dec 2026 audit): a checklist FAIL must not ship
    silently. Before this, --final exited 0 with a FAIL on any
    non-blocking item (football-data use6 shipped that way). Now any
    FAIL blocks --final. The one honest escape is an explicit
    ship-with-fail reason, recorded in checklist.json and the HTML
    banner; it can only override non-blocking FAILs, never a
    blocking one. Non-final runs keep the old semantics so interim
    checklist passes during the build do not stop the pipeline.
    """
    nonblocking_fails = [x["id"] for x in out_items
                         if x["status"] == "FAIL" and not x["blocking"]]
    # Lane 112 named pre-booking pass: exactly the six booking,
    # post-booking and delivery items may stay pending before
    # codes exist. Every other blocking pending item blocks.
    # The post-booking final gate keeps its own exemptions and
    # the closeout pass exempts nothing.
    pending_exempt = PREBOOKING_PENDING if prebooking else \
        frozenset({"rep-deliver", "wa-deliver"})
    if prebooking and final:
        # Exactly the six named items may wait. A seventh
        # pending item blocks even when the template marks it
        # non-blocking, because the pre-booking record must
        # judge every other item before codes exist.
        extra_pending = [x["id"] for x in out_items
                         if x["status"] == "PENDING"
                         and x["id"] not in PREBOOKING_PENDING]
        if extra_pending:
            return True, nonblocking_fails
    blocking_bad = any(
        x["blocking"] and (x["status"] == "FAIL"
                           or (final and x["status"] == "PENDING"
                               and (closeout or x["id"] not in
                                    pending_exempt)))
        for x in out_items)
    if blocking_bad:
        return True, nonblocking_fails
    # House rule: the all-fixtures file must never block the board.
    # Its FAIL ships only with the disclosure banner and the
    # final_gate record naming it; every other non-blocking FAIL
    # blocks --final unless a ship-with-fail reason is recorded.
    # The bundle-publish item is the same shape (slice DD, 19 Dec
    # 2026): an unsigned bundle fails closed for bundle proof, but
    # the board itself may still ship labelled ungated, so its FAIL
    # is disclosed here and never silently passed.
    blocking_fails = [i for i in nonblocking_fails
                      if i not in ("rep-fixtures", "bundle-publish")]
    # Funnel alarms are defects, not data gaps (24 Dec 2026).
    # A ship-with-fail reason written for missing data must
    # never waive a defect-empty category or a collapsed
    # funnel, whatever blocking flag the item carries.
    funnel_fails = [i for i in nonblocking_fails
                    if i.startswith("funnel")]
    if final and (funnel_fails or (blocking_fails and not (
            ship_with_fail_reason or "").strip())):
        return True, nonblocking_fails
    return False, nonblocking_fails


def _pick_carries_missing_data(verdicts):
    """True when a selection consumed expected goals or pi data.

    The degraded disclosure below may only ship a board whose
    picks never touched the missing inputs. A real, proxy or
    mirrored expected goals stamp, a numeric expected goals
    value, a positive expected goals weight, or a covered
    pi-ratings value on a selection means the missing data
    was consumed after all, and the disclosure must fail
    closed instead of describing a goals-only board.
    """
    numeric_fields = (
        "xg_home", "xg_away", "xg_total", "combined_xg",
        "expected_goals_home", "expected_goals_away",
        "home_xg", "away_xg", "pi_home", "pi_away",
        "pi_rating_home", "pi_rating_away")
    for row in verdicts or []:
        if not isinstance(row, dict) \
                or row.get("verdict") != "SELECTION":
            continue
        kind = str(row.get("xg_kind") or "none").strip().lower()
        source = str(
            row.get("xg_source") or "none").strip().lower()
        if kind in ("real", "measured", "proxy", "proxy_shots",
                    "shots-proxy", "mirrored", "copied"):
            return True
        if source not in ("", "none", "apwin"):
            return True
        for field in numeric_fields + ("xg_w_home", "xg_w_away"):
            value = row.get(field)
            if isinstance(value, (int, float)) \
                    and not isinstance(value, bool) and value:
                return True
        pi = row.get("pi_ratings")
        if isinstance(pi, dict) and pi.get("covered"):
            return True
        football = row.get("football_data")
        if isinstance(football, dict) and football.get("covered") \
                and isinstance(football.get("xg"), dict) \
                and football["xg"]:
            return True
    return False


def degraded_data_disclosure(items, verdicts, fd_proof=None,
                             aimode_census=None):
    """Lawful ship-with-fail disclosure from the degraded census.

    Peter ruling, 25 Dec 2026: Google AI Mode expected goals
    consumed zero is stated plainly, expected goals missing
    for every team is printed as a data gap and never as
    coverage, and structured analysis may proceed when the
    hard gates are lawful. Producer health detection does
    not move: a dead producer stays a FAIL on the checklist
    face. This contract only supplies the recorded
    ship-with-fail reason automatically, and only when the
    governing census proves every part of the disclosure:
    the dead or named unavailable producer is expected goals
    alone, every fixture gap is named, the expected goals
    step failed loudly with no stale reuse, Google consumed
    zero with no defect missing, football-data and pi-ratings
    fixtures are named ineligible with no eligible failure,
    and no pick carries an expected goals or pi input. An
    undisclosed gap, stale or proxy reuse, a consumed
    missing input, or any other non-blocking failure returns
    None and the final gate blocks exactly as before.
    """
    if isinstance(items, dict):
        by_id = items
    else:
        by_id = {item.get("id"): item for item in items or []
                 if isinstance(item, dict)}
    nonblocking_fails = [
        item_id for item_id, item in by_id.items()
        if isinstance(item, dict)
        and item.get("status") == "FAIL"
        and not item.get("blocking")]
    covered = [item_id for item_id in
               ("acq-enrich", "acq-fd-proof")
               if item_id in nonblocking_fails]
    if not covered or any(
            item_id not in ("acq-enrich", "acq-fd-proof",
                            "rep-fixtures")
            for item_id in nonblocking_fails):
        return None
    enrich = by_id.get("acq-enrich") or {}
    report = enrich.get("producer_health")
    if not isinstance(report, dict):
        return None
    sources = {source.get("name"): source
               for source in report.get("sources") or []
               if isinstance(source, dict)}
    xg = sources.get("Real expected goals") or {}
    football = sources.get("Football data")
    total = report.get("fixtures_total")
    if not isinstance(total, int) or total <= 0:
        return None
    if set(report.get("dead_sources") or []) - {
            "Real expected goals"}:
        return None
    if xg.get("fixtures_covered") != 0 \
            or xg.get("fixtures_total") != total \
            or (xg.get("unavailable_named") or 0) < total \
            or not str(xg.get("unavailable_reason") or "").strip():
        return None
    # The printed reason claims football-data covered 0 of
    # the board total, so the Football data row itself must
    # prove that exact count, with no eligible fixture and
    # every fixture named unavailable. A missing row, any
    # covered fixture, or a partial named count fails closed
    # and only an explicit operator reason can ship it.
    if not isinstance(football, dict) \
            or football.get("status") == "dead" \
            or football.get("fixtures_covered") != 0 \
            or football.get("fixtures_total") != total \
            or football.get("eligible_total") != 0 \
            or football.get("unavailable_named") != total:
        return None
    proof = report.get("consumption_proof") or {}
    if proof.get("missing_verdict_rows") \
            or proof.get("missing_event_rows") \
            or proof.get("verdicts_proxy_or_mirrored_xg") \
            or proof.get("football_data_eligible_failed"):
        return None
    xg_sources = proof.get("verdicts_xg_source") or {}
    if any(str(name).strip().lower() not in ("", "none")
           and count for name, count in xg_sources.items()):
        return None
    consumption = report.get("data_consumption") or {}
    expected = consumption.get("expected_goals") or {}
    pi = consumption.get("pi_ratings") or {}
    if expected.get("measured") != 0 \
            or expected.get("unavailable") != total \
            or pi.get("covered") != 0 \
            or pi.get("total") != total:
        return None
    fresh = by_id.get("acq-xg-fresh") or {}
    fresh_evidence = str(fresh.get("evidence") or "")
    if fresh.get("status") != "WARN" \
            or "no stale reuse" not in fresh_evidence \
            or "goals-only" not in fresh_evidence:
        return None
    funnel = by_id.get("funnel-aimode-consumption") or {}
    if funnel.get("status") == "FAIL" \
            or not isinstance(aimode_census, dict) \
            or aimode_census.get("alarms"):
        return None
    google = None
    for field in aimode_census.get("fields") or []:
        if isinstance(field, dict) and field.get(
                "field") == "expected_goals":
            google = field
            break
    # The printed reason states the missing count as teams
    # for the whole board, so the census denominator must
    # be counted in teams or sides and must equal twice
    # the board fixture total, with every one still
    # missing and none consumed. A smaller denominator or
    # one counted in fixtures understates the gap and
    # fails closed.
    if google is None or google.get("consumed") != 0 \
            or google.get("defect_missing") \
            or str(google.get("denominator_type") or ""
                   ).strip().lower() not in ("teams", "sides") \
            or google.get("denominator") != 2 * total \
            or google.get("still_missing") != google.get(
                "denominator"):
        return None
    missing_teams = google["still_missing"]
    if _pick_carries_missing_data(verdicts):
        return None
    fd_item = by_id.get("acq-fd-proof") or {}
    if fd_item.get("status") == "FAIL" or fd_proof is not None:
        uses = (fd_proof or {}).get("uses")
        if not isinstance(uses, dict):
            return None
        for number in range(1, 6):
            use = uses.get("use%d" % number) or {}
            counts = use.get("counts") or {}
            if use.get("status") == "UNAVAILABLE":
                if counts.get("eligible") \
                        or counts.get("eligible_failed") \
                        or counts.get("unnamed") \
                        or not counts.get("named_ineligible"):
                    return None
            elif use.get("status") not in ("PASS", "TIME_GATED"):
                return None
        use6 = uses.get("use6") or {}
        if use6.get("status") not in (
                "PASS", "TIME_GATED", "UNAVAILABLE"):
            return None
        use7 = uses.get("use7") or {}
        counts7 = use7.get("counts") or {}
        if use7.get("status") not in ("FAIL", "UNAVAILABLE") \
                or counts7.get("fixtures_covered") != 0 \
                or counts7.get("events_pi_covered") != 0 \
                or counts7.get("fixtures_total") != total:
            return None
        if use7.get("status") == "FAIL":
            # An existing proof file written before the
            # named ineligible contract reconciles only on
            # the same evidence: no covered fixture, an
            # incomplete historical corpus, and every
            # football-data fixture named ineligible above.
            load_stats = counts7.get("load_stats") or {}
            replayed = counts7.get("matches_replayed")
            if not load_stats.get("files_missing") and not (
                    isinstance(replayed, (int, float))
                    and replayed < 10000):
                return None
    ineligible = proof.get("football_data_ineligible_named")
    if not isinstance(ineligible, int) or ineligible != total:
        return None
    reason = (
        "Degraded data disclosed from the governing census. "
        "Real expected goals covered 0 of %d fixtures and "
        "the producer health failure stays recorded as a "
        "failure. Google AI Mode expected goals consumed 0. "
        "Expected goals are missing for %d teams; that is a "
        "printed data gap, never coverage. Football-data "
        "covered 0 of %d fixtures with %d named ineligible "
        "and no eligible failure. Pi-ratings covered 0 of "
        "%d fixtures, named ineligible or uncovered, and "
        "are not proved live. The expected goals step "
        "failed loudly, the board shipped goals-only with "
        "no stale reuse, and no pick carries an expected "
        "goals or pi-ratings input. Structured analysis "
        "proceeds only because the hard gates are lawful."
        % (total, missing_teams, total, ineligible, total))
    return {
        "kind": "degraded_data_disclosure",
        "covered_nonblocking_fails": covered,
        "fixtures_total": total,
        "real_expected_goals_covered": 0,
        "google_expected_goals_consumed": 0,
        "expected_goals_missing_teams": missing_teams,
        "football_data_named_ineligible": ineligible,
        "pi_ratings_covered": 0,
        "no_stale_reuse": True,
        "no_pick_carries_missing_input": True,
        "ship_with_fail_reason": reason,
    }


def proven_empty_inventory(run, vs):
    """{eventId: proof} for board fixtures whose empty market
    inventory was fetched and proven empty, not merely missing.

    20 Dec 2026 sr:match:73258938: the listing claimed 14
    markets, the detail payload returned markets [], and the
    inventory widening refetch returned none again. Rule 21
    allows that fixture a no-markets no-bet, so acq-count
    FAILing it as a missing inventory withheld the board for
    a proven fact. Proof is either the widening refetch record
    (refetched_no_new_markets, detail_after 0) in
    inventory_coverage.json, or a fresh-payload no_markets_proof
    stamped on a NO_BET verdict. Anything else stays a FAIL.
    """
    by_id = {v.get("eventId"): v for v in vs or []
             if isinstance(v, dict) and v.get("eventId")}
    proof = {}
    cov, _err = safe_load(os.path.join(run,
                                       "inventory_coverage.json"))
    results = (((cov or {}).get("widening") or {}).get("results")
               if isinstance(cov, dict) else None) or []
    for rec in results:
        if not isinstance(rec, dict):
            continue
        eid = rec.get("eventId")
        if rec.get("outcome") == "refetched_no_new_markets" \
                and rec.get("detail_after") == 0 \
                and (by_id.get(eid) or {}).get("verdict") == "NO_BET":
            proof[eid] = ("inventory widening refetch returned "
                          "no markets")
    for eid, v in by_id.items():
        stamp = v.get("no_markets_proof")
        if v.get("verdict") == "NO_BET" \
                and isinstance(stamp, dict) \
                and stamp.get("checked_at"):
            proof.setdefault(
                eid, "fresh payload proof checked %s"
                % stamp["checked_at"])
    return proof


def run_date_for(run):
    """Run date for a folder: itself, else parent, else basename.

    Fresh and revised boards live in subfolders under the date
    folder. Deriving the date from the basename alone looked for
    all_fixtures_fresh-1104.html and reported the file missing
    under the fresh folder name (23 Dec 2026). Same resolution
    order as resolve_xg_join.
    """
    return _run_date.run_date(run)


def scored_share_for_run(run, board_fixtures=None, verdicts=None,
                         events=None, early=False):
    """Scored share status, deriving the census when missing.

    The census was written only by the report render, so a
    slips-only build left the checklist failing on a missing
    scored_share.json (23 Dec 2026). Derive and write it here
    from the same inputs, never a guessed figure.
    """
    census, err = safe_load(os.path.join(run, "scored_share.json"),
                            None)
    if err:
        return ("FAIL", "scored_share.json corrupt (%s): the board "
                "header carries no scored-share figure" % err)
    analysed = census.get("fixtures_analysed") \
        if isinstance(census, dict) else None
    stale = (board_fixtures is not None
             and isinstance(analysed, int)
             and analysed != board_fixtures)
    if not isinstance(census, dict) or census.get("unavailable") \
            or stale:
        # Rederive an unavailable census and never write one: an
        # early derivation before candidate files exist must not
        # poison every later checklist run. A stale census is the
        # same defect with numbers attached: the 24 Dec 2026 early
        # census covered 2 fixtures and was quoted against the 56
        # fixture main board because only a missing census was
        # rederived. Regenerate it for this board; if the fresh
        # census still covers a different total, the status check
        # below fails it as stale with the fresh counts.
        try:
            import scored_share as _ss
            if early:
                # An early board carries early file names and its
                # priced lines in early_candidates.json. Deriving
                # with main board names failed the 29 Dec 2026
                # early board on a missing events.json.
                import early_artifacts as _ea
                census = _ss.compute_scored_share(
                    run, events=events, verdicts=verdicts,
                    verdicts_name="early_verdicts.json",
                    events_name="early_events.json",
                    scored_lines=_ea._priced_lines(run))
            else:
                census = _ss.compute_scored_share(
                    run, events=events, verdicts=verdicts)
            if not census.get("unavailable"):
                _ss.write_scored_share(run, census)
        except Exception as exc:  # noqa: BLE001
            return ("FAIL", "scored-share census could not be "
                    "derived: %s" % exc)
    return scored_share_status(census, board_fixtures=board_fixtures)


def bundle_publish_status(run):
    """(status, evidence) for bundle-publish from the run folder.

    Slice DD, 19 Dec 2026. Reads bundle_publish_record.json beside
    bundle_envelope.json. PASS only on a published record with a
    key ID, a sequence and a fingerprint matching a signed Ed25519
    envelope under the same key ID. Missing, rejected, unsigned or
    no key ID fails closed for bundle proof. Evidence never carries
    a booking code or key material.
    """
    record, rec_err = safe_load(
        os.path.join(run, "bundle_publish_record.json"))
    if rec_err or not isinstance(record, dict):
        return "FAIL", ("bundle_publish_record.json missing or unreadable; "
                        "bundle ungated, no signed proof")
    if record.get("gate_result") != "published":
        reasons = record.get("reasons") or ["no reason recorded"]
        return "FAIL", ("bundle publish rejected: %s; board ships "
                        "labelled ungated, no signed proof"
                        % "; ".join(str(r) for r in reasons))
    key_id = record.get("key_id")
    if not isinstance(key_id, str) or not key_id.strip():
        return "FAIL", ("published record carries no key ID; "
                        "unsigned for proof, failing closed")
    sequence = record.get("sequence")
    if type(sequence) is not int or sequence < 1:
        return "FAIL", "published record carries no valid sequence"
    envelope, env_err = safe_load(
        os.path.join(run, "bundle_envelope.json"))
    if env_err or not isinstance(envelope, dict):
        return "FAIL", "bundle_envelope.json missing or unreadable"
    if envelope.get("algorithm") != "Ed25519" \
            or not str(envelope.get("signature") or "").strip():
        return "FAIL", "envelope unsigned; failing closed"
    if envelope.get("keyId") != key_id:
        return "FAIL", "envelope key ID does not match publish record"
    if envelope.get("sequence") != sequence:
        return "FAIL", "envelope sequence does not match publish record"
    if not record.get("fingerprint") \
            or envelope.get("fingerprint") != record.get("fingerprint"):
        return "FAIL", "envelope fingerprint does not match publish record"
    cats = (envelope.get("payload") or {}).get("categories")
    if not isinstance(cats, list) or len(cats) != 13:
        return "FAIL", "envelope payload is not legacy Q43 13 categories"
    # Cryptographic verification via Node consumer (canonical JSON
    # differs in Python). Missing key or verifier fails closed.
    verify_cli = os.path.join(os.path.dirname(HERE), "app",
                              "board-product", "src", "verify-cli.js")
    try:
        proc = subprocess.run(["node", verify_cli, run],
                              capture_output=True, text=True, timeout=30)
    except Exception:
        return "FAIL", "signature not verified: verifier unavailable"
    if proc.returncode != 0:
        return "FAIL", "signature not verified by bundle consumer"
    return "PASS", ("signed bundle cryptographically verified "
                    "(legacy Q43 13 categories plus early Overnight; "
                    "featured 12 and 51 not in signed bundle): "
                    "key %s, sequence %d, expires %s, empty categories %s"
                    % (key_id, sequence, record.get("expires_at"),
                       record.get("empty_categories") or []))


def scored_share_status(census, board_fixtures=None):
    """(status, evidence) for an-scored-share from the census alone.

    Single denominator: markets scored / markets offered, recomputed
    here, never the stored share quoted on trust. A census from an
    earlier pass (18 Dec: the early-pass 5-of-10 census quoted
    against the 158-fixture board as 50.0%) FAILs as stale instead
    of publishing a second, wrong denominator beside the header.
    """
    if not isinstance(census, dict):
        return ("FAIL", "scored_share.json missing or corrupt: the "
                "board header carries no scored-share figure")
    if census.get("unavailable") is not None:
        return ("FAIL", "scored-share census unavailable: %s"
                % census["unavailable"])
    scored = census.get("markets_scored")
    offered = census.get("markets_offered")
    logged = census.get("markets_logged_only")
    floor = census.get("floor", 0.95)
    if not (_valid_count(scored, offered) and offered > 0):
        return ("FAIL", "scored-share census inconsistent: markets "
                "scored %r of markets offered %r is not a count "
                "inside its denominator" % (scored, offered))
    if logged is not None and logged != offered - scored:
        return ("FAIL", "scored-share census inconsistent: logged "
                "only %r != markets offered %d - markets scored %d"
                % (logged, offered, scored))
    share = scored / offered
    stored = census.get("scored_share")
    if isinstance(stored, (int, float)) and abs(stored - share) > 0.001:
        return ("FAIL", "scored-share census inconsistent: stored "
                "share %.3f != %d/%d = %.3f (markets scored / "
                "markets offered)" % (stored, scored, offered, share))
    analysed = census.get("fixtures_analysed")
    if (board_fixtures is not None and isinstance(analysed, int)
            and analysed != board_fixtures):
        return ("FAIL", "scored-share census stale: census covers "
                "%d fixtures but the board has %d; regenerate the "
                "census for this board instead of quoting %d of %d "
                "markets scored (%.1f%%) from an earlier pass"
                % (analysed, board_fixtures, scored, offered,
                   100.0 * share))
    residue = census.get("residue") or []
    top = "; ".join("%s %d" % (r.get("market") or "(unnamed)",
                               r.get("logged_only", 0))
                    for r in residue[:5] if isinstance(r, dict))
    ev = ("%d of %d markets scored (%.1f%%, floor %.0f%%; "
          "denominator: markets scored / markets offered); "
          "logged only %d; largest gaps: %s"
          % (scored, offered, 100.0 * share, 100.0 * floor,
             offered - scored, top or "none"))
    if share >= floor:
        return "PASS", ev
    return ("WARN", ev + ": below floor, published in board header "
            "(D-20 flag, not a gate)")


def macro_floor_evidence(census):
    """Checklist lines for macro floor breaches, soft surface.

    A breach opens a fix item and prints here as an alarm. It
    never withholds by itself and never changes a pick; the
    slip-funnel-census item stays WARN, never FAIL, on macro
    evidence alone.
    """
    macro = (census or {}).get("macro_floors") or {}
    if not macro.get("judged"):
        return []
    lines = []
    for breach in macro.get("breaches") or []:
        lines.append(
            "MACRO FLOOR ALARM %s: %s; %s; never withholds "
            "by itself"
            % (breach.get("code"), breach.get("message"),
               breach.get("fix_item")))
    if "markets_scored" in (macro.get("unproven") or []):
        lines.append(
            "MACRO FLOOR UNPROVEN markets_scored: no "
            "consistent scored-share census reached the macro "
            "record; fix item: compute the census fresh for "
            "this board and stamp it into the slips census; "
            "never withholds by itself")
    return lines


_LOG_ENTRY_RE = re.compile(
    r"^#{1,6}\s+Update at (\d{1,2}):(\d{2})"
    r"(?::(\d{2}))?\s*(am|pm)?\s+"
    r"(?:West Africa Time|WAT|Nigerian time|Africa/Lagos) on "
    r"(\d{1,2})(?:st|nd|rd|th)? ([A-Za-z]+) (\d{4})\b",
    re.MULTILINE | re.IGNORECASE)
_LOG_MONTHS = {}
for _index, _name in enumerate((
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November",
        "December")):
    _LOG_MONTHS[_name.lower()] = _index + 1
    _LOG_MONTHS[_name[:3].lower()] = _index + 1
_WAT = timezone(timedelta(hours=1))


def _parse_head_time(value):
    """Head time with an explicit zone, or None.

    A naive time is unproven, never silently assumed Nigerian
    time, because the caller binds this to a git commit time
    and git always carries the zone.
    """
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(_WAT)


def _log_entries(log_text):
    """Dated entry times in document order, fenced text ignored.

    The last entry in the document is the log position. A
    later-dated heading quoted inside a code fence, or an
    out-of-order example, must not make a stale log read fresh.
    """
    entries = []
    in_fence = False
    for line in (log_text or "").splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = _LOG_ENTRY_RE.match(line)
        if not match:
            continue
        hour, minute, second, meridiem, day, month, year = \
            match.groups()
        month_number = _LOG_MONTHS.get(month.lower())
        if not month_number:
            continue
        hour = int(hour)
        if meridiem:
            if meridiem.lower() == "pm" and hour < 12:
                hour += 12
            elif meridiem.lower() == "am" and hour == 12:
                hour = 0
        try:
            entries.append(datetime(
                int(year), month_number, int(day), hour,
                int(minute), int(second or 0), tzinfo=_WAT))
        except ValueError:
            continue
    return entries


def closeout_log_freshness(log_text, final_head_time):
    """Closeout log freshness against the final merge head time.

    The implementation log last dated entry, in document
    order, must sit at or after the final head time. An older
    entry is named stale with both times in Nigerian time,
    because a closeout claim resting on a log that stopped
    before the merge proves nothing about that merge. A log
    with no dated entry, or a head time without a zone, is
    unproven and stale. Timestamp freshness alone does not
    prove the entry covers the merge; the closeout reader
    still checks the entry names the head.
    """
    head = _parse_head_time(final_head_time)
    entries = _log_entries(log_text)
    last = entries[-1] if entries else None
    result = {
        "fresh": False, "stale": True,
        "log_last_entry_wat": (
            last.strftime("%Y-%m-%d %H:%M WAT") if last else None),
        "final_head_wat": (
            head.strftime("%Y-%m-%d %H:%M WAT") if head else None),
    }
    if head is None:
        result["evidence"] = (
            "closeout log freshness unproven and stale: final "
            "head time %r does not parse with a timezone"
            % (final_head_time,))
        return result
    if last is None:
        result["evidence"] = (
            "closeout log stale: no dated entry found in the "
            "implementation log, final head %s"
            % result["final_head_wat"])
        return result
    if last >= head:
        result["fresh"] = True
        result["stale"] = False
        result["evidence"] = (
            "closeout log fresh: last entry %s is at or after "
            "final head %s"
            % (result["log_last_entry_wat"],
               result["final_head_wat"]))
        return result
    result["evidence"] = (
        "closeout log stale: last entry %s predates final "
        "head %s; catch the log up through the merge before "
        "claiming closeout"
        % (result["log_last_entry_wat"],
           result["final_head_wat"]))
    return result


def closeout_log_file_freshness(log_path, final_head_time):
    """Freshness for a log file on disk; missing file is stale."""
    try:
        with open(log_path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return {"fresh": False, "stale": True,
                "log_last_entry_wat": None,
                "final_head_wat": None,
                "evidence": (
                    "closeout log stale: cannot read %s (%s)"
                    % (log_path, exc))}
    return closeout_log_freshness(text, final_head_time)


def rebuild_stale_all_fixtures(run, fx_date, board_fixtures,
                               builder_path=None):
    """Rebuild a stale all-fixtures file; return (rebuilt, note).

    The early pass builds all_fixtures_<date>.html from the early
    inputs under the same name the main board uses. When the main
    build step never reran, the checklist verified the early file
    (2 fixtures on 24 Dec 2026) against the main inputs (56
    fixtures) and checks 1, 2, 4, 5 and 9 failed on a file that
    was never this board's. The builder proof manifest counts the
    fixtures rendered, so a manifest total that differs from the
    board is proof of staleness: rebuild from the main inputs
    once, then verify as usual. A matching or missing manifest is
    left alone; missing-manifest files keep failing check 9 by
    name instead of being silently rebuilt over.
    """
    if not board_fixtures:
        return False, "no board fixture total to compare"
    manifest_path = os.path.join(
        run, "all_fixtures_%s.manifest.json" % fx_date)
    manifest, err = safe_load(manifest_path, None)
    if err or not isinstance(manifest, dict):
        return False, "no readable proof manifest"
    rendered = manifest.get("fixtures")
    if not isinstance(rendered, int) or rendered == board_fixtures:
        return False, "manifest fixtures %r matches board" % rendered
    builder = builder_path or os.path.join(
        HERE, "build_fixtures_file.py")
    try:
        r = subprocess.run(
            [sys.executable, builder, "--run-dir", run,
             "--date", fx_date],
            capture_output=True, text=True, timeout=600)
    except Exception as exc:  # named, never silent
        return False, ("stale all-fixtures file (%d fixtures in "
                       "manifest, board has %d) and rebuild failed: "
                       "%s" % (rendered, board_fixtures, exc))
    if r.returncode != 0:
        return False, ("stale all-fixtures file (%d fixtures in "
                       "manifest, board has %d) and rebuild exit "
                       "%d: %s" % (rendered, board_fixtures,
                                   r.returncode,
                                   (r.stderr or r.stdout or "")
                                   .strip()[-300:]))
    # State the count after the rebuild beside the stale
    # count that triggered it. Reporting the stale count
    # alone read as the rebuilt manifest still disagreeing
    # with the board on 25 December 2026, when the rebuilt
    # manifest already counted every fixture.
    fresh, fresh_err = safe_load(manifest_path, None)
    now = fresh.get("fixtures") if isinstance(fresh, dict) \
        else None
    if isinstance(now, int) and now == board_fixtures:
        return True, ("rebuilt stale all-fixtures file: "
                      "manifest counted %d fixtures, board "
                      "has %d, manifest now counts %d"
                      % (rendered, board_fixtures, now))
    return True, ("rebuilt stale all-fixtures file: manifest "
                  "counted %d fixtures, board has %d, "
                  "manifest now counts %r and still disagrees "
                  "with the board; verification judges the file"
                  % (rendered, board_fixtures, now))


def preview_retry_note(vs):
    """(owed_count, evidence) from preview_search.retry_queue.

    One source for the owed count: the checklist used to recompute
    its own union beside preview_search.retry_queue, so the two
    could drift. The note splits the count honestly: fixtures with
    no proven search at all, and fixtures searched but below the
    10-source treatment (18 Dec: max recorded 5, so the treatment
    was unreachable in one pass and 120 owed read as 120 failures).
    """
    import preview_search as _ps
    queue = _ps.retry_queue(vs)
    below10 = sum(1 for q in queue if "below 10" in q["reason"])
    unproven = sum(1 for q in queue
                   if "below 10" not in q["reason"])
    counts = [v.get("previews_found") for v in vs
              if isinstance(v.get("previews_found"), (int, float))]
    max_rec = max(counts) if counts else 0
    note = ("preview retry owed on %d fixture(s) (%d with no proven "
            "search, %d searched but below the 10-source treatment; "
            "max recorded %s sources), no preview invented; "
            % (len(queue), unproven, below10,
               int(max_rec) if float(max_rec).is_integer() else max_rec))
    return len(queue), note


_YOUTH_RE = re.compile(r"\b(U1[789]|U2[13]|Reserves?)\b", re.IGNORECASE)


ALLOWED_NO_BET_CODES = ("kicked_off", "buffer", "no_markets",
                        "no_data", "srl", "data_void",
                        "nonsenior_thin")


def bad_no_bet_ids(vs):
    """NO_BET eventIds outside the lawful no-bet classes.

    The phantom placeholder exclusion is lawful only in its
    exact named shape on a sr:match:11111111 id, the same shape
    board_presentation.is_named_phantom_no_bet proves: code and
    reason prefix phantom_11111111, no market, no confidence,
    never slip eligible. Replay2, 2 Jan 2027: the eight lawful
    phantom rows failed an-rule21 because the allowed list never
    named that class. A real fixture carrying the phantom code,
    or a placeholder row in any other shape, stays a failure, so
    the reason can never be borrowed to drop a real fixture.
    """
    bad = []
    for x in vs or []:
        if not isinstance(x, dict) or x.get("verdict") != "NO_BET":
            continue
        code = x.get("no_bet_reason_code") or ""
        if code in ALLOWED_NO_BET_CODES:
            continue
        if code == "phantom_11111111" and \
                board_presentation.is_named_phantom_no_bet(x):
            continue
        bad.append(x.get("eventId"))
    return bad


def no_bet_breakdown(vs):
    """Honest no-bet classes for an-rule21 evidence (audit D2/D3).

    Names the reason-code split, the youth/reserve share, and any
    fixture that kicked off before the 06:00 WAT delivery, so the
    structural coverage gap is stated instead of buried.
    """
    no_bets = [v for v in vs if v.get("verdict") == "NO_BET"]
    if not no_bets:
        return "no-bet breakdown: none"
    by_code = {}
    youth = 0
    pre_delivery = 0
    for v in no_bets:
        code = (v.get("no_bet_reason_code") or "missing").strip()
        by_code[code] = by_code.get(code, 0) + 1
        label = " ".join(str(v.get(k) or "") for k in
                         ("level", "home", "away", "league"))
        if _YOUTH_RE.search(label):
            youth += 1
        kickoff = str(v.get("kickoff_wat") or "")
        m = re.search(r"[T ](\d{2}):(\d{2})", kickoff)
        if m and int(m.group(1)) < 6:
            pre_delivery += 1
    codes = ", ".join("%s %d" % (k, by_code[k]) for k in sorted(by_code))
    return ("no-bet breakdown: %s; youth/reserve no-bets %d of %d; "
            "kicked off before 06:00 WAT: %d"
            % (codes, youth, len(no_bets), pre_delivery))


def xg_fresh_status(xj, xj_err, xg_date, board_fixtures=None):
    """(status, evidence) for acq-xg-fresh (F-354).

    A disclosed xG failure (join ran, freshness gate refused,
    board shipped goals-only with the failure logged) is WARN:
    the item is non-blocking by design and the degradation is
    exactly the designed behaviour. FAIL stays for wiring
    failures -- join never ran, report corrupt, or a join that
    claims ok while landing xG on zero verdicts. Stale reuse is
    still impossible: the freshness gate refuses it upstream."""
    _cov = xj.get("coverage") if isinstance(xj, dict) else None
    _cov = _cov if isinstance(_cov, dict) else {}
    _total = _cov.get("verdicts")
    _found = [c for c in (_cov.get("verdicts_with_real_xg"),
                          _cov.get("verdicts_with_xg"),
                          ((_cov.get("fotmob") or {})
                           .get("verdicts_with_xg")
                           if isinstance(_cov.get("fotmob"), dict)
                           else None))
              if _valid_count(c, _total)]
    if isinstance(xj, dict) and xj.get("status") == "ok" and not (
            _found and max(_found) > 0):
        return ("FAIL",
                "xG join reported ok but 0 verdicts carry xG "
                "(FootyStats + FotMob); board shipped goals-only")
    if isinstance(xj, dict) and xj.get("status") == "ok":
        cov = xj.get("coverage") or {}
        return ("PASS",
                f"xG joined fresh for {xg_date}: "
                f"{cov.get('verdicts_with_xg', '?')}/"
                f"{cov.get('verdicts', '?')} verdicts with xG "
                f"({cov.get('selections_with_xg', '?')}/"
                f"{cov.get('selections', '?')} selections); "
                f"teams {cov.get('teams_with_rows', '?')}/"
                f"{cov.get('teams_requested', '?')}"
                + _xg_found_rate_evidence(cov))
    if isinstance(xj, dict) and xj.get("status") == "failed":
        fails = ((xj.get("freshness") or {}).get("failures") or [])
        denom_note = ""
        if (board_fixtures is not None and isinstance(_total, int)
                and _total != board_fixtures):
            denom_note = ("; xG coverage denominator is the %d "
                          "verdicts at join time, the board has %d "
                          "fixtures" % (_total, board_fixtures))
        return ("WARN",
                "xG unavailable, disclosed: step failed loudly and "
                "the board shipped goals-only (no stale reuse, no "
                "pick carries an xG input): "
                + "; ".join(fails)
                + _xg_found_rate_evidence(xj.get("coverage"))
                + denom_note)
    if xj_err:
        return ("FAIL",
                f"xg_join_{xg_date}.json corrupt, cannot verify: "
                f"{xj_err}")
    return ("FAIL",
            f"xg_join_{xg_date}.json missing — the xG join never ran")



def football_data_proof_status(proof, proof_err=None):
    """Return checklist status and evidence for football-data proof.

    Uses 1 to 6 are required. Use 7 is the pi-ratings proof and is
    included whenever the producer wrote it. UNAVAILABLE means the
    source was checked and every fixture fell outside its lawful
    coverage universe, or its historical corpus was incomplete.
    That is a named warning, not a pass and not a producer failure.
    A failed, missing required, corrupt or unknown use still fails.
    """
    if proof_err:
        return ("FAIL", "football_data_proof.json corrupt, cannot "
                        "verify: %s" % proof_err)
    if not isinstance(proof, dict) or not isinstance(
            proof.get("uses"), dict):
        return ("WARN", "football_data_proof.json missing; Stage 5 "
                        "proof did not run")
    uses = proof["uses"]
    names = ["use%d" % n for n in range(1, 7)]
    if "use7" in uses:
        names.append("use7")
    statuses = {}
    for name in names:
        row = uses.get(name)
        statuses[name] = row.get("status") if isinstance(row, dict) else None
    failed = [name for name, status in statuses.items()
              if status == "FAIL"]
    invalid = [name for name, status in statuses.items()
               if status not in ("PASS", "FAIL", "TIME_GATED",
                                 "UNAVAILABLE")]
    unavailable = [name for name, status in statuses.items()
                   if status == "UNAVAILABLE"]
    gated = [name for name, status in statuses.items()
             if status == "TIME_GATED"]
    run_date = proof.get("run_date")
    if failed or invalid:
        parts = []
        if failed:
            parts.append("failed: " + ", ".join(failed))
        if invalid:
            parts.append("missing or unknown: " + ", ".join(invalid))
        return ("FAIL", "football-data proof " + "; ".join(parts) +
                " (proof run_date %s)" % run_date)
    if unavailable:
        detail = "; ".join(
            "%s: %s" % (name, (uses.get(name) or {}).get("detail") or
                        "named unavailable")
            for name in unavailable)
        gated_note = ("; time-gated: " + ", ".join(gated)) if gated else ""
        return ("WARN",
                "football-data proof checked %d uses; unavailable "
                "with a named reason, not proved live: %s%s "
                "(proof run_date %s)"
                % (len(names), detail, gated_note, run_date))
    if gated:
        return ("PASS",
                "football-data proof checked %d uses; the rest proved "
                "live and %s are time-gated with a named go-live date "
                "(proof run_date %s)"
                % (len(names), ", ".join(gated), run_date))
    return ("PASS", "all %d football-data uses proved live "
                    "(proof run_date %s)" % (len(names), run_date))



def _parseable_time(value):
    """True only for a real recorded timestamp: ISO text or epoch ms.
    Placeholder strings ("None", "null", garbage) are not evidence."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value > 0
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if text.replace(".", "", 1).isdigit():
        return float(text) > 0
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


_NOT_STARTED = ("", "none", "null", "not start", "not started")


def drop_evidence_exempt(u):
    """Item 7 (16 Dec board review): a drop is exempt from the hard
    drop-rate FAIL only when it is kickoff or market-gone WITH
    evidence on the record. Kickoff needs a parseable recorded start
    time, and recorded minutes-to-kickoff inside the buffer when the
    booker stamped them; market-gone needs the normalised re-check
    to have also missed, so a specifier dialect miss can never dress
    up as market-gone. Placeholder statuses ("None", "Not start")
    are not live evidence. kickoff_unknown is never exempt."""
    if not isinstance(u, dict):
        return False
    reason = str(u.get("reason") or "")
    if reason == "kickoff_too_close":
        if not any(_parseable_time(u.get(k)) for k in (
                "live_estimate_start_time",
                "live_estimate_start_time_ms",
                "analysed_kickoff_wat", "kickoff_wat")):
            return False
        minutes = u.get("minutes_to_kickoff")
        if isinstance(minutes, (int, float)) \
                and not isinstance(minutes, bool):
            buffer_min = u.get("kickoff_buffer_min")
            if not isinstance(buffer_min, (int, float)) \
                    or isinstance(buffer_min, bool):
                buffer_min = 30
            return minutes < buffer_min
        return True
    if reason.startswith("already_started:"):
        status = str(u.get("match_status")
                     or reason.split(":", 1)[1]).strip()
        return status.lower() not in _NOT_STARTED
    if reason == "BOOK_AS_NOT_OFFERED":
        return u.get("not_offered_rechecked") is True
    if reason == "slip_admission_bound":
        # Booker-side admission definition drop, not a live
        # market failure. Exempt from the drop-rate FAIL only
        # with the admission reasons evidenced on the record;
        # the drops still print and still count as unmatched.
        reasons = u.get("admission_reasons")
        return isinstance(reasons, list) and bool(reasons)
    return False


def counted_bind_drops(unmatched, counted_ids=()):
    """Drops that count toward the bind drop rate for one slip:
    counted leg instances dropped at bind (or legacy stage-less) or
    at mint. Backfill candidates never count, including a candidate
    dropped at mint (stage=mint, event in neither the slip legs nor
    backfill_added, the F-362 split); post-backfill gate removals
    are definition drops, not booking drops. An unknown counted set
    fails closed: mint drops still count."""
    counted = {str(x) for x in counted_ids or () if x}
    out = []
    for u in unmatched or []:
        if not isinstance(u, dict):
            continue
        stage = u.get("stage")
        if stage in (None, "bind"):
            out.append(u)
        elif stage == "mint" and (not counted
                                  or str(u.get("eventId") or "")
                                  in counted):
            out.append(u)
    return out


def drop_rate_status(dropped, booked, exempt=0):
    """Booking drop-rate gate (15 Dec audit, item 7): WARN over 10
    percent of attempted leg instances dropped, hard FAIL when the
    NON-EXEMPT share is over 25 percent. Evidenced kickoff /
    market-gone drops still WARN and print; they never hard-fail.
    15 Dec dropped 85 of 218 attempted (39 percent) and shipped.
    Under 10 attempted instances the rate is not meaningful, so
    drops WARN only."""
    attempted = (dropped or 0) + (booked or 0)
    if not dropped:
        return "PASS"
    if attempted < 10:
        return "WARN"
    exempt = min(max(0, exempt or 0), dropped)
    non_exempt = dropped - exempt
    if non_exempt / attempted > 0.25:
        return "FAIL"
    if dropped / attempted > 0.10:
        return "WARN"
    return "PASS"


def drop_rate_note(dropped, booked, exempt=0):
    """The drop rate as printed on the board (checklist book-live):
    counted bind/mint drops over attempted, never all unmatched
    (backfill candidates were never attempted slip legs). The scope
    stamp says so on the board, so the rate cannot be read as a
    share of every unmatched record."""
    attempted = (dropped or 0) + (booked or 0)
    if not attempted:
        return ""
    exempt = min(max(0, exempt or 0), dropped or 0)
    note = (f"; bind drop rate {dropped}/{attempted} = "
            f"{100.0 * dropped / attempted:.1f}% "
            f"(WARN over 10%, FAIL over 25% non-exempt; "
            f"scope: counted bind/mint leg instances; "
            f"backfill candidates excluded)")
    if exempt:
        non_exempt = dropped - exempt
        note += (f"; {exempt} evidenced kickoff/market-gone exempt, "
                 f"non-exempt {non_exempt}/{attempted} = "
                 f"{100.0 * non_exempt / attempted:.1f}%")
    return note


def drop_counts(unmatched):
    """(unique_tuples, instances, fixtures) for booking drops --
    the three numbers the 12 Dec delivery conflated (28 claimed;
    29 unique / 46 instances / 24 fixtures, mint drop omitted)."""
    tuples, fixtures = set(), set()
    for _name, u in unmatched or []:
        if not isinstance(u, dict):
            continue
        tuples.add((str(u.get("eventId") or ""),
                    str(u.get("market_id") or u.get("market") or ""),
                    str(u.get("specifier") or ""),
                    str(u.get("outcome") or "")))
        if u.get("eventId"):
            fixtures.add(str(u["eventId"]))
    return len(tuples), len(unmatched or []), len(fixtures)


def booking_accounting_problem(name, entry, original_n, cand_n):
    """None when every attempted leg is booked or unmatched.

    Attempted legs are the original slip legs presented to
    the booker plus backfill legs added from the pool plus
    backfill candidates dropped. The requested count is the
    target leg count, not an attempted count. Adding
    requested and backfill together double counts places
    the pool filled for a slip whose record carried fewer
    legs than the target, which failed the final checklist
    on 22 Dec 2026 for a pool filled Double Pick.
    """
    booked = entry.get("booked") or 0
    added_n = len(entry.get("backfill_added") or [])
    unmatched_n = len(entry.get("unmatched") or [])
    attempted = original_n + added_n + cand_n
    if attempted - booked == unmatched_n:
        return None
    return (f"{name}: unaccounted shortfall: original "
            f"{original_n} + backfilled {added_n} + backfill "
            f"candidates dropped {cand_n} - booked {booked} "
            f"= {attempted - booked} but {unmatched_n} "
            f"unmatched legs recorded")


def backfill_candidates_dropped(entry, counted_ids=()):
    """(recorded, derived) backfill-candidate drop counts (F-362).

    unmatched carries three kinds of drop: original slip legs
    dropped at bind, counted legs (original or successfully
    backfilled) dropped at mint, and backfill CANDIDATES tried and
    dropped before they could be added. Only the first two balance
    requested + backfill_added - booked; candidates are in neither
    term, so book-verify's identity is requested + backfill_added
    + backfill_candidates_dropped - booked == len(unmatched)
    (14 Dec 2026: 100 odds 14+5-15=4 against 5 unmatched, the
    fifth a stage=backfill candidate; Defensible 10 10+3-10=3
    against 5, two candidates).

    recorded is the booker's explicit backfill_candidates_dropped
    (None on pre-F-362 booking files). derived recounts the
    candidate drops from the recorded stages: stage=backfill is
    always a candidate; stage=mint is a candidate only when its
    event is in neither the slip legs nor backfill_added
    (counted_ids), since a mint drop of a counted leg balances
    the identity on its own. Legacy files reconcile from derived
    alone — the stage was recorded at booking time, so no history
    is rewritten."""
    recorded = (entry or {}).get("backfill_candidates_dropped")
    if not isinstance(recorded, int) or isinstance(recorded, bool):
        recorded = None
    counted = {str(x) for x in counted_ids or () if x}
    derived = 0
    for u in (entry or {}).get("unmatched") or []:
        if not isinstance(u, dict):
            continue
        if u.get("stage") == "backfill":
            derived += 1
        elif (u.get("stage") == "mint"
              and str(u.get("eventId") or "") not in counted):
            derived += 1
    return recorded, derived


def load(path, default=None):
    """Read a JSON file. Returns the default ONLY when the file is absent;
    a corrupt file raises ValueError (a corrupt file must never be treated
    as an absent file — that is how a truncated verdicts file passed as
    'no verdicts' and the analysis items went N/A)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, OSError, ValueError) as e:
        raise ValueError(f"corrupt or unreadable JSON in {path}: {e}")


def safe_load(path, default=None):
    """load() that returns (value, error) instead of raising."""
    try:
        return load(path, default), None
    except ValueError as e:
        return default, str(e)


def count_reconciliation(run, fixtures, verdicts, coverage):
    """Listed = reported + excluded, named reasons, or FAIL.

    Returns (status, evidence, record), or None when there is
    no listed fixture list to reconcile (early board, re-run
    folder without fixtures.json). A present but corrupt or
    row-less fixtures.json cannot reconcile and FAILs: the
    20 Dec 2026 board listed 535, reported 526, and the 9
    placeholder fixtures dropped with priced markets had no
    exclusion surface at all. Exclusion records come from
    excluded_fixtures.json and coverage.json; a listed row
    missing from both verdicts and records is classified by
    the shared probe, so a dropped real fixture FAILs even
    when nobody recorded the drop.
    """
    fx_path = os.path.join(run, "fixtures.json")
    if not os.path.exists(fx_path):
        return None
    if isinstance(fixtures, list):
        listed = fixtures
    elif isinstance(fixtures, dict) and isinstance(
            fixtures.get("fixtures") or fixtures.get("events"),
            list):
        listed = fixtures.get("fixtures") or fixtures.get("events")
    else:
        return ("FAIL",
                "fixtures.json holds no listed fixture rows, so "
                "listed = reported + excluded cannot reconcile",
                {"ok": False, "problems": [
                    "fixtures.json holds no listed fixture rows"]})
    excluded = []
    seen = set()
    doc, doc_err = safe_load(
        os.path.join(run, "excluded_fixtures.json"), {})
    if doc_err:
        return ("FAIL",
                "excluded_fixtures.json is corrupt, cannot "
                "reconcile counts: %s" % doc_err,
                {"ok": False, "problems": [doc_err]})
    sources = []
    if isinstance(doc, dict):
        sources.append(doc.get("excluded_fixtures"))
    elif isinstance(doc, list):
        sources.append(doc)
    if isinstance(coverage, dict):
        sources.append(coverage.get("excluded_fixtures"))
    for source in sources:
        for rec in source or []:
            if isinstance(rec, dict) and rec.get("eventId") \
                    and rec["eventId"] not in seen:
                seen.add(rec["eventId"])
                excluded.append(rec)
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import board_presentation as _bp
    except ImportError as exc:
        return ("FAIL",
                "board_presentation.py unavailable, count "
                "reconciliation cannot run: %s" % exc,
                {"ok": False, "problems": [str(exc)]})
    record = _bp.reconcile_fixture_counts(listed, verdicts, excluded)
    counts = record["counts"]
    by_reason = ", ".join(
        "%s: %d" % kv for kv in
        sorted(record["excluded_by_reason"].items())) or "none"
    names = "; ".join(
        "%s %s v %s [%s]" % (r.get("eventId"), r.get("home"),
                             r.get("away"), r.get("reason_code"))
        for r in record["excluded"][:12])
    evidence = (
        "listed %d %s reported %d + excluded %d (%s)%s"
        % (counts["listed"], "=" if record["ok"] else "!=",
           counts["reported"],
           counts["excluded"], by_reason,
           ("; excluded: " + names) if names else ""))
    if record["ok"]:
        return "PASS", evidence, record
    return ("FAIL",
            evidence + "; " + "; ".join(record["problems"][:8]),
            record)


def is_early_board(verdicts_path):
    """True when the verdicts file is the early-pass board."""
    return bool(verdicts_path
                and os.path.basename(verdicts_path).startswith("early_"))


def checklist_name_for(early, prebooking):
    """Checklist filename one pass writes and readers must use.

    Inputs are the early-pass and pre-booking booleans. The final
    pass always writes checklist.json, early board included, so the
    withheld emitter reads that name for a judged board. Only the
    pre-booking pass writes its own early or main variant name, so
    it can never overwrite the final proof.
    """
    if prebooking:
        return ("early_checklist_prebooking.json" if early
                else "checklist_prebooking.json")
    return "checklist.json"


SLIPS_STATES = ("present", "empty", "absent", "corrupt")


def _slips_shape_ok(sdata):
    """True when a parsed document is a slips document shape.

    The daily shape carries a slips list whose entries hold legs
    or singles lists. The re-run shape maps category names to
    entries with legs, beside scalar metadata. A bare list of
    slip entries is the third shape. Anything else, a stray
    object, a legs field that is not a list, a list of numbers,
    is corrupt, never honestly empty.
    """
    def entry_ok(entry):
        if not isinstance(entry, dict):
            return False
        seen = False
        for key in ("legs", "singles"):
            if key in entry:
                seen = True
                if not isinstance(entry[key], list) or not all(
                        isinstance(leg, (dict, str))
                        for leg in entry[key]):
                    return False
        return seen
    if isinstance(sdata, list):
        return all(entry_ok(entry) for entry in sdata)
    if not isinstance(sdata, dict):
        return False
    if "slips" in sdata:
        return isinstance(sdata.get("slips"), list) and all(
            entry_ok(entry) for entry in sdata["slips"])
    if not sdata:
        return True
    categories = 0
    for entry in sdata.values():
        if entry_ok(entry):
            categories += 1
        elif isinstance(entry, list) and all(
                isinstance(leg, (dict, str)) for leg in entry):
            categories += 1
        elif isinstance(entry, (str, int, float, bool)) \
                or entry is None:
            continue
        else:
            return False
    return categories > 0


def slips_state_for(path, sdata=None, slips_error=None):
    """Explicit slips state: present, empty, absent or corrupt.

    Purpose: a null slips hash alone cannot tell an absent file
    from an honestly empty one, and missing must never read as
    empty. Inputs are the slips path, the parsed slips document
    when the caller already loaded it, and the load error when the
    caller recorded one. Output is one state word. A file that
    exists but does not parse, or parses to a shape that is not a
    slips document, is corrupt by name, never absent. A parsed
    document with no legs and no singles is empty. Any leg or
    single makes it present.
    """
    if not path or not os.path.exists(path):
        return "absent"
    if slips_error:
        return "corrupt"
    if sdata is None:
        try:
            with open(path, encoding="utf-8") as handle:
                sdata = json.load(handle)
        except (OSError, ValueError):
            return "corrupt"
    if not _slips_shape_ok(sdata):
        return "corrupt"
    legs = sum(len(v) for v in slip_legs_by_name(sdata).values())
    slips = sdata.get("slips") if isinstance(sdata, dict) else sdata
    if isinstance(slips, list):
        legs += sum(len(s["singles"]) for s in slips
                    if isinstance(s, dict)
                    and isinstance(s.get("singles"), list))
    return "present" if legs else "empty"


def discover_verifier_file(run, verdicts_path):
    """Verifier result file already written in the run folder.

    The merged verifier writes engine_selfcheck_result_<date>.json
    (early pass: early_engine_selfcheck_result_<date>.json), with
    verifier_result_<date>.json accepted on the flag-off path. The
    checklist wires that file itself when the caller omitted
    --verifier, so a dropped flag cannot false-fail a board whose
    verifier did run (31 Dec 2026). A date folder accepts only its
    own date, so a stale result can never wire itself in. A folder
    whose name carries no date accepts a single candidate only;
    several candidates are ambiguous and wire nothing, leaving the
    missing-verifier failure to stop the run.
    """
    prefix = "early_" if is_early_board(verdicts_path) else ""
    stems = (prefix + "engine_selfcheck_result_",
             prefix + "verifier_result_")
    run_date = run_date_for(run)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date or ""):
        for stem in stems:
            name = stem + run_date + ".json"
            if os.path.isfile(os.path.join(run, name)):
                return name
        return None
    found = []
    try:
        names = os.listdir(run)
    except OSError:
        return None
    for stem in stems:
        found += [n for n in names
                  if n.startswith(stem) and n.endswith(".json")]
    return found[0] if len(found) == 1 else None


def validator_result_date(run):
    """Date label for the dated validator result file."""
    rd = run_date_for(run)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", rd or ""):
        return rd
    try:
        names = os.listdir(run)
    except OSError:
        names = []
    for name in sorted(names):
        m = re.search(r"(20\d{2}-\d{2}-\d{2})", name)
        if m:
            return m.group(1)
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def validator_result_name(run, date_label=None):
    """Dated validator result filename beside checklist.json."""
    return "validator_result_%s.json" % (
        date_label or validator_result_date(run))


def load_validator_result(run, date_label=None, generation_id=None):
    """Read the dated validator result; stale generation never wires.

    Returns (document_or_None, refusal_reason_or_None). A result
    stamped with another generation is refused by name so a stale
    validator pass can never report itself as the current exit.
    """
    path = os.path.join(run, validator_result_name(run, date_label))
    try:
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError) as exc:
        return None, "validator result unreadable: %s" % exc
    if not isinstance(doc, dict):
        return None, "validator result is not an object"
    doc_gen = doc.get("generation_id")
    if doc_gen is not None and str(doc_gen) != str(generation_id):
        return None, ("validator result generation %r does not equal "
                      "current generation %r; stale result refused"
                      % (doc_gen, generation_id))
    return doc, None


def write_validator_result(run, *, generation_id, val_exit, complete,
                           by_rule, verdicts_path=None, slips_path=None,
                           date_label=None, slips_state=None):
    """Write the dated validator result in the checklist atomic pass.

    Purpose: give watch lanes and consumers a dated validator proof
    beside checklist.json carrying generation, verdicts and slips
    hashes, exit, complete flag and findings by rule. The slips
    state word sits beside the slips hash, so an absent file, an
    honestly empty file and a corrupt file never blend behind one
    null hash. A timeout or missing RESULT line records complete
    false and exit 2. Returns the written document.
    """
    def _sha(path):
        try:
            with open(path, "rb") as handle:
                return hashlib.sha256(handle.read()).hexdigest()
        except (OSError, TypeError):
            return None
    name = validator_result_name(run, date_label)
    effective_exit = val_exit if complete else 2
    document = {
        "date": date_label or validator_result_date(run),
        "generation_id": generation_id,
        "verdicts_sha256": _sha(verdicts_path),
        "slips_file": (os.path.basename(slips_path)
                       if slips_path else None),
        "slips_state": (slips_state if slips_state in SLIPS_STATES
                        else slips_state_for(slips_path)),
        "slips_sha256": _sha(slips_path),
        "validator_exit": effective_exit,
        "reported_exit": val_exit,
        "complete": bool(complete),
        "findings_by_rule": by_rule or {},
        "timestamp_wat": datetime.now(
            timezone(timedelta(hours=1))).isoformat(timespec="seconds"),
    }
    atomic_write_json(os.path.join(run, name), document)
    return document


def choose_events_path(run, verdicts_path):
    """Events file the checklist must verify against.

    Early pass writes early_events.json; the main events.json may
    not exist yet, or may be an empty placeholder while the main
    acquisition is still running (19 Dec 2026: events.json was []
    and four acq items FAILed corrupt on a sound early board).
    An early verdicts file therefore pairs with early_events.json
    only, present or not: falling back to the main events would
    verify the wrong universe (a false PASS once the main board
    exists). A missing early_events.json FAILs in main() naming
    that file. Main boards keep events.json exactly as before.
    """
    if is_early_board(verdicts_path):
        return os.path.join(run, "early_events.json")
    return os.path.join(run, "events.json")


def early_sweep_total(early_coverage):
    """Early-window fixture count from early_coverage.json.

    The full sweep total (sweep.totalNum, 594 on 19 Dec 2026) counts
    the whole day, so comparing it with the 13 early events made
    acq-count WARN on a sound board. The window count is the only
    total an early board may be reconciled against; anything else
    is unknown (None), never the full sweep.
    """
    if not isinstance(early_coverage, dict):
        return None
    for key in ("events_in_window", "early_events_count"):
        value = early_coverage.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def is_srl(e):
    league = (e.get("league") or "").lower()
    home = (e.get("home") or "").lower()
    away = (e.get("away") or "").lower()
    return "srl" in league or home.endswith("srl") or away.endswith("srl")


def market_families(name):
    """Canonical families (plan §6 rule 23) a live market name belongs to.
    A name can belong to several families (combos). Names outside the 16
    canonical families (Correct Score, Odd/Even, Next Goal, player props,
    ...) return an empty set — the analysis is not required to price them."""
    n = (name or "")
    if n.startswith("H2H") or n.startswith("Player"):
        return set()  # player props, outside the 17 canonical families
    fams = set()
    if "Corner" in n:
        fams.add("corners")
    nl = n.lower()
    if any(k in nl for k in ("card", "booking", "sending off", "shot", "foul", "offside")):
        fams.add("cards_shots_fouls_offsides")
    if "Goal Bounds" in n:
        fams.add("goal_bounds")
    if "To Qualify" in n:
        fams.add("to_qualify")
    if "Both Halves" in n or "To Score In Both Halves" in n:
        fams.add("both_halves")
    if "Win Either Half" in n or "Win Both Halves" in n:
        fams.add("halves")
    if "Double Chance" in n or re.search(r"\bDC\b", n):
        fams.add("double_chance")
    if "Draw No Bet" in n or "No Bet" in n:
        fams.add("draw_no_bet")
    if "Handicap" in n:
        if "3Way" in n or "3 Way" in n:
            fams.add("handicap_3way")
        else:
            fams.add("asian_handicap")
    if "1X2" in n:
        fams.add("1x2")
    if "GG/NG" in n or "BTTS" in n or "Both Teams Score" in n or "Both Teams To Score" in n:
        fams.add("btts")
    # Phase 1 families (10 Dec 2026). Draw-or-BTTS is the "Draw Or
    # GG/NG" market (draw OR both teams score) — it also files under
    # btts above, which is fine: combos belong to several families.
    if "draw or gg/ng" in nl or "draw or both teams" in nl or "draw or btts" in nl:
        fams.add("draw_or_btts")
    # Team/match Shots on Target (player SoT returned empty above).
    if "shots on target" in nl:
        fams.add("shots_on_target")
    if "anytime goalscorer" in nl or "anytime goal scorer" in nl:
        fams.add("anytime_goalscorer")
    # D-27: Clean Sheet / Win to Nil shapes file under the new family.
    if "Clean Sheet" in n or "Win to Nil" in n or "Win To Nil" in n:
        fams.add("clean_sheet")
    # Totals families. 'Total Corners' is corners, not totals.
    if "Corner" not in n and not any(k in nl for k in ("card", "booking", "sending off", "shot", "foul", "offside")):
        if ("Over/Under" in n or "O/U" in n or "Total" in n or "Multigoal" in n
                or "Goal Range" in n or "Exact Goals" in n or "Or Over" in n or "Or Under" in n):
            fams.add("totals")
        if "Asian Total" in n:
            fams.add("asian_totals")
        if "Team Total" in n or "Home O/U" in n or "Away O/U" in n:
            fams.add("team_totals")
    if (("1X2" in n or "Halftime/Fulltime" in n or "HT/FT" in n) and "Total" in n) \
            or ("Result" in n and "Total" in n):
        fams.add("result_and_totals")
    return fams


def _num(v, default=0):
    """A numeric field, or the default. A None/str value in a numeric field
    must never crash a sort or a comparison (finding 2b: two selections
    with combined_score=None killed the run with a TypeError and no
    checklist file). Booleans are not numbers here."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def drop_reason_allowed(reason):
    """The binder's real drop vocabulary (C11). 'market_gone' is NOT in it —
    the binder never emits it. 'kickoff_unknown' is the C15 fail-closed
    reason for a missing kickoff time."""
    if reason in ("kickoff_too_close", "kickoff_unknown", "BOOK_AS_NOT_OFFERED",
                  "ambiguous",
                  "band_ceiling", "slip_definition", "overfill_cap",
                  "family_cap", "handicap_cap", "overlap_cap",
                  "duplicate_fixture", "negative_lb_ev",
                  "negative_lb_ev_bound", "parity_fail",
                  "bind_drift", "coherence_quarantine",
                  "lottery_fence", "thin_data", "audit_blocked",
                  "rollover_below_target", "rollover_guard",
                  "below_half_target", "slip_admission_bound",
                  "mint_gate_not_ok"):
        return True
    if isinstance(reason, str) and (reason.startswith("fetch_failed:")
                                    or reason.startswith("already_started:")
                                    or reason.startswith("release_gate:")
                                    or reason.startswith("slip_contract:")
                                    or reason.startswith("bind_error:")):
        return True
    return False

def bound_triple_matches(bl, sl_leg):
    """Bound leg matches slip leg by exact identity triple:
    market name + specifier + outcome (Oracle resolveBookAs).
    market_id is not identity: SportyBet reassigns it between
    analysis inventory and booking (Handicap 20/29/14 analysed,
    16 bound), so an id mismatch with an exact triple is the
    same product, and an id match with a different triple is a
    different product (C9 stays able to fail on the triple)."""
    book_as = sl_leg.get("bookAs") if isinstance(
        sl_leg.get("bookAs"), dict) else {}
    want_name = sl_leg.get("market") or book_as.get("market_name")
    want_spec = sl_leg.get("specifier", book_as.get("specifier"))
    want_out = sl_leg.get("outcome") or book_as.get("selection_desc")
    bo, wo = str(bl.get("bound_outcome") or ""), str(want_out or "")
    home = bl.get("home") or sl_leg.get("home") or ""
    away = bl.get("away") or sl_leg.get("away") or ""
    bound_name = booking_links.canonical_market_name(
        bl.get("bound_market"), specifier=bl.get("bound_specifier"),
        home=home, away=away)
    slip_name = booking_links.canonical_market_name(
        want_name, specifier=want_spec, home=home, away=away)
    # Template and display spellings are one identity too:
    # "Both Halves Under X.5" at total=1.5 is the bound
    # "Both Halves Under 1.5" at total=1.5 (Peter, 24 Dec 2026).
    from market_register import display_market_name
    display_match = (
        display_market_name(bl.get("bound_market"),
                            bl.get("bound_specifier"))
        == display_market_name(want_name, want_spec))
    return ((bound_name == slip_name or display_match)
            and _specifier_equivalent(bl.get("bound_specifier"), want_spec)
            and (bo == wo or bo.startswith(wo + " ")
                 or bo.startswith(wo + " (")))


def _specifier_equivalent(a, b):
    """Exact specifier, or the hcp dialect pair (hcp=-1 == hcp=0:1,
    hcp=1 == hcp=1:0): same line, different spelling. Nothing else
    is normalised."""
    a, b = str(a or ""), str(b or "")
    if a == b:
        return True
    def line(s):
        if not s.startswith("hcp="):
            return None
        v = s[4:]
        try:
            if ":" in v:
                h, aw = v.split(":", 1)
                return float(h) - float(aw)
            return float(v)
        except ValueError:
            return None
    la, lb = line(a), line(b)
    return la is not None and la == lb


def leg_event_id(leg):
    return leg if isinstance(leg, str) else (leg or {}).get("eventId")


def slip_legs_by_name(sdata):
    """Slip legs by category name, for every slips-file shape: the daily
    {date, slips: [{name, legs}]}, the re-run {name: {legs}}, and a bare
    list [{name, legs}]. Legs may be leg dicts or bare eventId strings."""
    out = {}
    if isinstance(sdata, dict) and isinstance(sdata.get("slips"), list):
        for s in sdata["slips"]:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                # D-21: slips.json carries "category" (internal name)
                # beside "name" (display name, possibly renamed to
                # the achieved odds) — key by the internal name so a
                # rename never breaks the join to the booking file.
                out[s.get("category") or s.get("name") or "?"] = s["legs"]
    elif isinstance(sdata, dict):
        for name, s in sdata.items():
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                out[name] = s["legs"]
            elif isinstance(s, list) and all(
                    isinstance(item, dict) or (isinstance(item, str)
                                               and item.startswith("sr:match:"))
                    for item in s):
                out[name] = s
    elif isinstance(sdata, list):
        for s in sdata:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                # D-21: prefer "category" (internal name) over "name".
                out[s.get("category") or s.get("name") or "?"] = s["legs"]
    return out


def empty_slip_audit(sdata, slip_legs):
    """Empty-slip rate plus silent empties (20 Dec 2026).

    Returns (empty_names, empty_rate, silent_names). A silent
    empty shipped 0 legs while qualified legs existed and gave
    no empty_reason: that is a builder defect, not a thin day.
    Legacy slips files without a qualified count cannot prove
    silence, so they only count toward the rate."""
    meta = {}
    slips = sdata.get("slips") if isinstance(sdata, dict) else sdata
    if isinstance(slips, list):
        for entry in slips:
            if isinstance(entry, dict):
                meta[entry.get("category") or entry.get("name")] = entry
    elif isinstance(sdata, dict):
        for name, entry in sdata.items():
            if isinstance(entry, dict):
                meta[name] = entry
    empty, silent = [], []
    for name, legs in (slip_legs or {}).items():
        # Singles Basket ships separate 1-leg codes; an empty
        # combined legs list with singles present is not empty.
        entry = meta.get(name) or {}
        if legs or entry.get("singles"):
            continue
        empty.append(name)
        qualified = entry.get("qualified")
        if isinstance(qualified, (int, float)) \
                and not isinstance(qualified, bool) \
                and qualified > 0 \
                and not str(entry.get("empty_reason") or "").strip():
            silent.append(name)
    rate = len(empty) / len(slip_legs) if slip_legs else 0.0
    return empty, rate, silent
def empty_slip_check(sdata):
    """(status, evidence) from the shared feasible-core gate.

    Peter decision, 23 Dec 2026 18:22 WAT: empty majority judges
    feasible core categories only. Optional empties need reasons
    but never dilute or trigger the count. Retired rows on a new
    board are record defects. Historical boards without the
    current frozen record remain readable and their retired rows
    are named but not counted.
    """
    slips = []
    if isinstance(sdata, dict) and isinstance(sdata.get("slips"), list):
        slips = [s for s in sdata["slips"] if isinstance(s, dict)]
    elif isinstance(sdata, list):
        slips = [s for s in sdata if isinstance(s, dict)]
    elif isinstance(sdata, dict):
        slips = [dict(s, category=name)
                 for name, s in sdata.items()
                 if isinstance(s, dict)
                 and isinstance(s.get("legs"), list)]
    if not slips:
        return "N/A", "no slips to judge for empty categories"
    categories = {
        slip_canonical(s.get("category") or s.get("name"))
        for s in slips}
    board_type = None
    if not (isinstance(sdata, dict)
            and (sdata.get("empty_majority_gate")
                 or sdata.get("board_type"))):
        # Historical early files carried only Overnight and
        # Nonsenior and no board type record. They stay readable
        # as early boards. A new early board stamps its type.
        if categories and categories <= {"overnight", "nonsenior"}:
            board_type = "early"
    try:
        with open(os.path.join(HERE, "slips_config.json"),
                  encoding="utf-8") as fh:
            config = json.load(fh)
    except (OSError, ValueError):
        config = None
    result = empty_majority_gate.assess(
        sdata, stage="prebooking", board_type=board_type,
        config=config)
    evidence = " ".join(result["evidence"])
    if result["failures"]:
        return "FAIL", evidence + " Failures: " + "; ".join(
            result["failures"])
    return "PASS", evidence

def fixture_coverage_check(sdata):
    """(status, evidence) for the selected fixture census.

    Every selected fixture makes a slip or carries a named
    reason: kickoff inside the buffer, thin data, audit bar,
    clean floor, lottery fence, share cap, nonsenior routing
    or a full forty. A record whose covered plus uncovered
    counts do not reach the selected count, or an uncovered
    fixture with no reason, is a silent drop and fails. A
    missing record warns by name, because run folders built
    before the census cannot prove coverage either way."""
    record = (sdata or {}).get("fixture_coverage") \
        if isinstance(sdata, dict) else None
    if not isinstance(record, dict) and isinstance(sdata, dict):
        # The census is computed on the lottery row and the
        # report writer copies it to the top level. A slips
        # document built without that copy still carries the
        # same census on the row, so read it there and judge it
        # with the same silent drop rules below. Replay3
        # gen1217 failed slip-build on the missing copy alone
        # while the row census accounted for every fixture.
        for _row in sdata.get("slips") or []:
            if isinstance(_row, dict) and isinstance(
                    _row.get("fixture_coverage"), dict):
                record = _row["fixture_coverage"]
                break
    if not isinstance(record, dict) and isinstance(sdata, dict) \
            and not isinstance(sdata.get("slips"), list):
        # Legacy partial record shape has nowhere to carry the
        # census. It stays readable and is not a new board.
        return ("N/A", "partial historical record carries no "
                "fixture coverage census")
    if not isinstance(record, dict):
        gate = (sdata or {}).get("empty_majority_gate") or {}
        categories = {
            row.get("category") for row in
            (sdata or {}).get("slips") or []
            if isinstance(row, dict)}
        current = (
            gate.get("config_version")
            == empty_majority_gate.CONFIG_VERSION
            or set(empty_majority_gate.ACTIVE_CATEGORIES)
            <= categories)
        if current:
            return ("FAIL", "no fixture coverage census recorded "
                    "on a current twenty-six category board; "
                    "selected fixtures cannot be proven covered "
                    "or named")
        return ("WARN", "no fixture coverage census recorded; "
                "selected fixtures cannot be proven covered "
                "or named")
    selected = record.get("selected")
    covered = record.get("covered")
    uncovered = record.get("uncovered") or []
    if not isinstance(selected, int) \
            or not isinstance(covered, int):
        return ("FAIL", "fixture coverage census has no "
                "selected and covered counts")
    unnamed = [str(row.get("eventId") or "?")
               for row in uncovered
               if not str((row or {}).get("reason")
                          or "").strip()]
    evidence = ("%d selected fixture(s), %d covered by a "
                "slip, %d uncovered with named reasons"
                % (selected, covered, len(uncovered)))
    if unnamed:
        return ("FAIL", evidence + "; silent drop, no reason "
                "for: " + ", ".join(unnamed))
    if covered + len(uncovered) != selected:
        return ("FAIL", evidence + "; census does not account "
                "for every selected fixture, silent drop")
    return "PASS", evidence


def _checklist_parse_time(value):
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def booked_coverage_check(verdicts, booking):
    """(status, evidence) for booked unique fixture coverage.

    The release gate judges slip coverage before booking, but
    booking drops and backfill concentration can collapse it
    afterwards: the fresh board of 23 Dec 2026 passed with
    fifteen unique slip fixtures, then seventeen kickoff drop
    instances and backfill into the same later fixtures left
    nine unique booked fixtures, and delivery proceeded on a
    warning. This check applies the same floor after booking:
    unique booked fixtures must reach one quarter of the
    selections that were slip eligible and still bookable
    outside the thirty minute kickoff buffer at booking time.
    A thin day below ten eligible selections is not judged.
    An unparseable kickoff stays counted, failing closed, the
    same rule the release gate uses."""
    if not isinstance(booking, dict) \
            or not isinstance(booking.get("slips"), dict):
        return "N/A", "no booking record to judge booked coverage"
    booked_ids = set()
    for slip in booking["slips"].values():
        if not isinstance(slip, dict) or not slip.get("code"):
            continue
        for leg in slip.get("booked_legs") or []:
            if isinstance(leg, dict) and leg.get("eventId"):
                booked_ids.add(str(leg["eventId"]))
    booked_at = _checklist_parse_time(
        booking.get("booked_at_utc")
        or booking.get("generated_at_utc"))
    eligible = 0
    for row in verdicts or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("verdict") or "").upper() != "SELECTION":
            continue
        if row.get("slip_eligible") is not True:
            continue
        kickoff = _checklist_parse_time(
            row.get("kickoff_wat") or row.get("kickoff_utc"))
        if booked_at is not None and kickoff is not None \
                and kickoff <= booked_at + timedelta(
                    minutes=board_presentation.BOOKABLE_BUFFER_MINUTES):
            continue
        eligible += 1
    if eligible < 10:
        return ("N/A",
                "booked coverage not judged: %d bookable slip "
                "eligible selection(s), below the ten selection "
                "floor for judging" % eligible)
    floor = -(-eligible // 4)
    evidence = (
        "%d unique booked fixture(s) from %d bookable slip "
        "eligible selection(s), floor %d unique fixture(s)"
        % (len(booked_ids), eligible, floor))
    if len(booked_ids) < floor:
        return ("FAIL", "booked coverage collapse: " + evidence
                + "; booking drops collapsed coverage after "
                "the pre booking gate, board withheld and "
                "rebuilt, never padded")
    return "PASS", "booked coverage holds: " + evidence


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_json(path, obj):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".checklist-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_text(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".checklist-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise



def paired_feed_status(sdata, run):
    """(status, evidence) for the paired-feed-recorded item.

    Promoted goals-rich three_odds/goal_rush slips must have live
    pending pairs recorded at build. Synthetic/test rows never
    count as live (15 Dec 2026: 8 synthetic rows labelled live sat
    in the feed and this item PASSed). Evidence always states the
    harm truth: settled live paired units against the 30 needed,
    INSUFFICIENT below it. WARN, never FAIL: record-only feed."""
    promoted, not_recorded = [], []
    slips = (sdata.get("slips") if isinstance(sdata, dict) else None)
    for slip in slips or []:
        if not isinstance(slip, dict):
            continue
        cat = slip_canonical(slip.get("category") or slip.get("name"))
        note = str(slip.get("note") or "")
        if cat in ("three_odds", "goal_rush") and \
                "goals-rich promoted" in note:
            promoted.append(cat)
            if "paired feed NOT recorded" in note or \
                    "paired feed FAILED" in note:
                not_recorded.append(cat)
    if not promoted:
        return ("N/A", "no promoted goals-rich three_odds/goal_rush "
                       "slip on this board (shadow/off day)")

    def _synthetic(row):
        try:
            import goals_rich_harm_monitor as _harm
            return _harm.is_synthetic_row(row)
        except Exception:
            return False

    def _live_settled_units():
        total = 0
        for name in ("goals_rich_paired.jsonl",
                     "goals_rich_harm_rows.jsonl"):
            path = os.path.join(run, name)
            if not os.path.exists(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            row = json.loads(line)
                            if not _synthetic(row) and str(
                                    row.get("source") or "live") == "live":
                                total += 1
            except (OSError, ValueError):
                pass
            break
        return total

    settled = _live_settled_units()
    harm_truth = ("harm monitor INSUFFICIENT %d/30 live paired "
                  "units" % settled if settled < 30 else
                  "harm monitor %d/30 live paired units" % settled)
    if not_recorded:
        return ("WARN", "paired feed NOT recorded for %s (slip note "
                        "says so): harm monitor gets no live pairs "
                        "from this build; %s; record-only, board not "
                        "withheld" % (", ".join(sorted(set(not_recorded))),
                                      harm_truth))
    path = os.path.join(run, "goals_rich_paired_pending.jsonl")
    counts, synthetic = {}, 0
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    if _synthetic(row):
                        synthetic += 1
                        continue
                    counts[row.get("category")] = \
                        counts.get(row.get("category"), 0) + 1
    except (OSError, ValueError) as e:
        return ("WARN", "promoted %s but goals_rich_paired_pending"
                        ".jsonl unreadable/missing (%s): harm monitor "
                        "gets no live pairs from this build; %s; "
                        "record-only, board not withheld"
                % (", ".join(sorted(set(promoted))), e, harm_truth))
    missing = [c for c in sorted(set(promoted)) if not counts.get(c)]
    if missing:
        return ("WARN", "goals_rich_paired_pending.jsonl has no live "
                        "rows for promoted %s (live counts %s, %d "
                        "synthetic row(s) quarantined, never counted "
                        "as live); %s; record-only, board not withheld"
                % (", ".join(missing), counts, synthetic, harm_truth))
    if synthetic:
        return ("WARN", "live paired pending rows recorded per "
                        "promoted category: %s, but %d synthetic "
                        "row(s) quarantined from the feed; %s; "
                        "record-only, board not withheld"
                % (counts, synthetic, harm_truth))
    return ("PASS", "live paired pending rows recorded per promoted "
                    "category: %s; %s" % (counts, harm_truth))


# Empty reasons that prove a guardrail emptied the slip. Qualified
# is the pool before the guardrails, so these empties are designed
# outcomes: the slip ships empty and is never padded. Any other
# empty with qualified legs is unproven and fails, including a
# wiring fault and a reason that contradicts the qualified count.
PROVEN_EMPTY_MARKERS = (
    "band unreachable",
    "book test failed",
    "overlap cap",
    "slip contract excluded every leg",
    "slip blocking fence removed every leg",
    "combined-odds cap excluded every leg",
    "combined odds cap excluded every leg",
    "rollover guard:",
    "identical leg set to",
    "not booked separately",
    "clean gate removed every leg",
    "books short:",
    "eligible leg(s) in the pool",
    "eligible non-senior leg(s)",
    "no code today, short:",
    "below half its",
)


def empty_slip_gate(slip_rows):
    """(fail_problems, warn_problems, proven_notes) for empty slips."""
    rows = [r for r in (slip_rows or []) if isinstance(r, dict)]
    empty_rows = [r for r in rows if not (r.get("legs") or [])
                  and not (slip_canonical(
                      r.get("category") or r.get("name"))
                      == "singles_basket" and any(
                          (single or {}).get("legs")
                          for single in r.get("singles") or []))]
    fail_problems, warn_problems, proven_notes = [], [], []
    for row in empty_rows:
        name = row.get("category") or row.get("name")
        qualified = row.get("qualified")
        if qualified is None:
            qualified = (row.get("pool_counts") or {}).get("qualified")
        reason = row.get("empty_reason") or row.get("note")
        reason_text = str(reason or "")
        proven = bool(reason_text) and any(
            marker in reason_text.lower()
            for marker in PROVEN_EMPTY_MARKERS)
        # Overlap emptiness is not a proven guardrail empty.
        # The legs qualified and earlier categories spent
        # their fixture appearances first, which is allocation
        # starvation (fresh board, 23 Dec 2026). Fair
        # allocation reserves a floor per category, so this
        # shape now means allocation regressed and the board
        # withholds for a rebuild, never padded.
        overlap_emptied = (
            "overlap cap" in reason_text.lower()
            and "removed every leg" in reason_text.lower())
        if overlap_emptied:
            proven = False
        canonical = slip_canonical(name)
        if canonical in empty_majority_gate.RETIRED_CATEGORIES:
            # Historical retired row. It stays readable and warns
            # here. On a new board the shared gate separately
            # fails it as a record defect, so this warning cannot
            # let a retired category ship.
            warn_problems.append(
                "retired historical empty slip %s: qualified %s, %s"
                % (name, qualified, reason_text or "no reason"))
        elif isinstance(qualified, (int, float)) and qualified > 0:
            if proven:
                proven_notes.append(
                    "empty slip %s proven empty: qualified %s, %s"
                    % (name, qualified, reason_text))
            elif overlap_emptied:
                fail_problems.append(
                    "empty slip %s has qualified %s but 0 legs: "
                    "allocation starvation, %s"
                    % (name, qualified, reason_text))
            else:
                fail_problems.append(
                    "empty slip %s has qualified %s but 0 legs: %s"
                    % (name, qualified,
                       reason_text or "no exact reason recorded"))
        elif not reason_text:
            warn_problems.append(
                "empty slip %s has no exact reason" % name)
    return fail_problems, warn_problems, proven_notes


def _main_inner():
    args = sys.argv[1:]
    if not args:
        print("usage: run_checklist.py <run_dir> [--verdicts f] [--slips f] [--booking f] "
              "[--codes f] [--report f] [--delivered evidence] [--final] "
              "[--closeout] "
              "[--verifier f] [--verifier-blocking] "
              "[--timeout-seconds N]")
        print("  --verifier f: engine self-check result file "
              "(engine_selfcheck_result_<date>.json; "
              "verifier_result_<date>.json is accepted for the flag-OFF "
              "path); stage-B items consume it and slip-validate "
              "requires it")
        print("  --verifier-blocking: WITHHELD / an-verifier FAIL blocks --final "
              "(default OFF: report-only, OD9/OD10)")
        print("  --ship-with-fail REASON: ship despite non-blocking FAILs; "
              "the reason is recorded in checklist.json and the HTML. "
              "Without it, any FAIL blocks --final.")
        return 2
    run = os.path.abspath(args[0])
    opt = {"verdicts": "verdicts.json", "slips": "slips.json", "booking": None,
           "codes": "codes.json", "report": "report.html", "delivered": None,
           "verifier": None}
    final = False
    prebooking = False
    closeout = False
    verifier_blocking = False
    ship_with_fail_reason = None
    i = 1
    while i < len(args):
        if args[i] == "--final":
            final = True
            i += 1
        elif args[i] == "--pre-booking":
            # Named pre-booking checklist pass (lane 112): final
            # gate semantics before booking, with only the six
            # booking, post-booking and delivery items allowed
            # pending. The post-booking --final and --closeout
            # passes still judge those items after booking.
            prebooking = True
            final = True
            i += 1
        elif args[i] == "--closeout":
            # F-351 close-out re-run: after report rebuild +
            # delivery. Implies --final; rep-deliver/wa-deliver
            # PENDINGs are no longer exempt -- they must close.
            closeout = True
            final = True
            i += 1
        elif args[i] == "--verifier-blocking":
            verifier_blocking = True
            i += 1
        elif args[i] == "--ship-with-fail" and i + 1 < len(args):
            ship_with_fail_reason = args[i + 1]
            i += 2
        elif args[i].startswith("--") and i + 1 < len(args):
            opt[args[i][2:]] = args[i + 1]
            i += 2
        else:
            i += 1

    if not opt["verifier"]:
        # Wire the verifier result the run already produced. An
        # explicit --verifier always wins; absence still fails
        # closed in --final mode below.
        opt["verifier"] = discover_verifier_file(run, opt["verdicts"])

    def p(name):
        return os.path.join(run, name) if name else None

    try:
        tpl = load(TEMPLATE)
    except ValueError as e:
        print(f"run_checklist: template is corrupt, cannot verify anything: {e}")
        return 2
    if not tpl or not isinstance(tpl.get("items"), list):
        print("run_checklist: template has no items")
        return 2
    items = {}
    for it in tpl["items"]:
        if isinstance(it, dict) and it.get("id"):
            items[it["id"]] = dict(it, status="PENDING", evidence="")

    def set_(iid, status, evidence, extra=None):
        if iid in items:
            items[iid]["status"] = status
            items[iid]["evidence"] = evidence
            if extra:
                items[iid].update(extra)

    # --- load every input, recording corruption instead of treating it as absence ---
    # Tomorrow-close (lines 42/46/340): this gate stays read-only.
    # Pivot and preview fields are normalised by the verdict
    # writers (board_gate, p0_live, preview_search) before the
    # all-fixtures manifest hashes verdicts.json; the blocks below
    # read the shipped shape and report any gap honestly.
    vdata, v_err = safe_load(p(opt["verdicts"]))
    vs = vdata if isinstance(vdata, list) else (vdata.get("verdicts", []) if isinstance(vdata, dict) else [])
    # Finding 5: a verdicts file that EXISTS but yields no verdicts (wrong
    # shape, e.g. {"foo": 1}, or an empty list) is a FAIL, not an N/A — a
    # missing file is the only case that goes N/A. Track existence
    # separately from the parsed content (a file containing JSON null
    # parses to None, which must not be mistaken for "absent").
    verdicts_path = p(opt["verdicts"])
    verdicts_exists = bool(verdicts_path and os.path.exists(verdicts_path))
    sdata, s_err = safe_load(p(opt["slips"]))
    # Judge the board under its own stamped build flags, not the
    # checker shell (16 Dec 2026 false FAILs). Must run before the
    # validator subprocess and every rank check below.
    apply_board_flags(sdata)
    # F-339: events.json is ~774MB of market inventory; whole-loading it
    # here AND in the validator subprocess OOM-killed the validator
    # (exit -9, 12 Dec checklist 8 FAIL cascade). Stream slim gate rows.
    # F-341: prefer the sha256-bound slim index acquire.py writes beside
    # events.json; on any miss stream-parse and refresh the index so the
    # validator subprocess below (and checklist re-runs) hit the index
    # instead of re-parsing 41-68s against the 120s validator timeout.
    # Fallback-safe: a stale/corrupt index can never serve rows.
    _early_board = is_early_board(opt["verdicts"])
    _ev_path = choose_events_path(run, opt["verdicts"])
    _ev_name = os.path.basename(_ev_path)
    if os.path.exists(_ev_path):
        sys.path.insert(0, HERE)
        import fixture_stream
        events, _ev_source = fixture_stream.load_gate_events_cached(
            _ev_path, refresh_index=True)
        ev_err = None if events else ("%s unreadable or empty (streamed)"
                                      % _ev_name)
        if not events:
            events = []
    elif _early_board:
        # No main-events fallback and no N/A: the early acquisition
        # record is missing, so the acq items cannot verify and FAIL.
        events, ev_err = [], "early_events.json missing"
    else:
        events, ev_err = [], None
    if _early_board:
        # Pair only early acquisition records. fixtures.json holds the
        # full-day sweep total and coverage.json the main-board shares;
        # either one checked against the early window is stale
        # reporting (19 Dec 2026). early_coverage.json carries the
        # window count; it carries no enrichment shares, so
        # acq-enrich WARNs honestly instead of borrowing main shares.
        _early_cov, _early_cov_err = safe_load(
            os.path.join(run, "early_coverage.json"), {})
        fixtures, fx_err = {}, _early_cov_err
        excluded_doc, excluded_err = {}, None
        sweep_total = early_sweep_total(_early_cov)
        coverage, cov_err = {}, None
    else:
        fixtures, fx_err = safe_load(os.path.join(run, "fixtures.json"), {})
        sweep_total = (fixtures.get("totalNum")
                       if isinstance(fixtures, dict) else None)
        excluded_doc, excluded_err = safe_load(
            os.path.join(run, "excluded_fixtures.json"), {})
        coverage, cov_err = safe_load(os.path.join(run, "coverage.json"), {})
    if prebooking:
        # The pre-booking pass judges this board before any
        # code exists for it. Stale booking, codes or delivery
        # evidence from an earlier board must not pass, fail
        # or otherwise colour the six post-booking items, the
        # report item or the generation identity, so those
        # side records are not loaded at all in this pass.
        booking, bk_err = None, None
        codes, cd_err = {}, None
        opt["delivered"] = None
    else:
        if not opt["booking"]:
            # No caller named the booking file. Discover the
            # name the booker writes for this folder, plain
            # calendar date first, legacy suffixed name
            # second, instead of leaving every booking item
            # pending on a file that exists.
            opt["booking"] = os.path.basename(
                _run_date.discover_booking_file(run))
        booking, bk_err = safe_load(p(opt["booking"]))
        codes, cd_err = safe_load(p(opt["codes"]), {})
        if not isinstance(codes, dict):
            codes, cd_err = {}, "codes.json is not an object"

    # --- validator (rules 13/17/21/22/25/26) ---
    # Runs whenever verdicts exist, with or without a slips file, and with
    # the events file when it is present (the R21 packet cross-check).
    val_lines, val_exit, val_stderr = [], None, ""
    val_complete = False
    if vs:
        try:
            cmd = [sys.executable, VALIDATOR, p(opt["verdicts"])]
            if sdata:
                cmd += ["--slips", p(opt["slips"])]
            if events:
                cmd += ["--events", _ev_path]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            val_lines = r.stdout.splitlines()
            val_stderr = r.stderr
            val_exit = r.returncode
            val_complete = any(ln.startswith("RESULT:") for ln in val_lines)
        except Exception as e:
            val_lines = [f"validator error: {e}"]
            val_exit = 2
            val_complete = False
    by_rule = {}
    for ln in val_lines:
        m = re.match(r"\s*(FAIL|WARN) (R\d+)", ln)
        if m:
            by_rule.setdefault(m.group(2), []).append(ln.strip())

    # --- merged verifier (C1): stage-B items + slip-validate consume the
    # verdict file. The verifier is the consumer of record for P2
    # re-derivation; this checklist only asserts the gate ran, reviewed
    # 100% of slip legs, and left a complete, schema-valid swap log.
    # Semantics (Phase 5 redesign, 11 Dec 2026): the verifier blocks
    # only on HARD-INTEGRITY failure — a WITHHELD verdict carrying a
    # hard code (missing inputs, SRL, identity, crash, timeout,
    # coverage, no-drop, invalid swap log, systemic D2/D3/D7/D8), a
    # corrupt/schema-invalid result file, incomplete leg coverage, or
    # an invalid swap log. Model disagreement is a LABEL, never a
    # withhold: PASS_LABELLED / PASS_WITH_SWAPS, the ENGINE_MISMATCH /
    # METHOD_DISAGREEMENT reporting labels, and D1/D4/D5/D6/D9/D10
    # label counts surface as WARN/info on slip-validate and in the
    # an-verifier evidence — they must not FAIL either item, or a
    # labelled-but-passing board withholds at the checklist after the
    # verifier shipped it. verifier_problems therefore holds HARD
    # problems only; labels go to verifier_label_notes.
    VERIFIER_PASS_RESULTS = ("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED")
    VERIFIER_HARD_CODES = (
        "MISSING_INPUTS", "EMPTY_BOARD", "SRL_IN_UNIVERSE",
        "IDENTITY_FAILURE", "VERIFIER_TIMEOUT", "VERIFIER_CRASH",
        "VERIFIER_COVERAGE", "CANNOT_DERIVE_CAP",
        "SWAP_LOOP_NONTERMINATION", "VERIFIER_LOG_INVALID",
        "HARD_INTEGRITY_SYSTEMIC", "VERIFIER_NO_VERDICT",
        "P3_MISMATCH")
    VERIFIER_MODEL_LABEL_CODES = ("D1", "D4", "D5", "D6", "D9", "D10")
    verifier, ver_err = (safe_load(p(opt["verifier"])) if opt["verifier"] else (None, None))
    verifier_exit = None
    verifier_problems = []       # hard-integrity problems only (blocking)
    verifier_label_notes = []    # model-disagreement labels (never blocking)
    verifier_note = ""
    # M2: set in the no-verifier branch below when --final turns the
    # missing verifier into a blocking FAIL; the OD9/OD10 override must
    # not clear it.
    verifier_missing_final = False
    if opt["verifier"]:
        if ver_err:
            verifier_problems.append(f"verifier file is corrupt, cannot verify: {ver_err}")
        elif not isinstance(verifier, dict):
            verifier_problems.append("verifier file is not an object")
        else:
            # NE5 (engine self-check, Phase 5): a result file with
            # neither "verdict" nor "exit_code" is a SCHEMA mismatch,
            # not an absent result. The 2 Dec run recorded
            # verifier_exit/verifier_result null because the only
            # verifier artifact was verify_board_report.json
            # ("result": METHOD_DISAGREEMENT, no exit_code/verdict) and no
            # --verifier was passed at all. Fail loudly here instead of
            # recording nulls: the pipeline must pass the engine
            # self-check's engine_selfcheck_result_<date>.json (or
            # verifier_result_<date>.json on the flag-OFF path).
            if "verdict" not in verifier and "exit_code" not in verifier:
                verifier_problems.append(
                    "verifier file has no 'verdict'/'exit_code' — expected the engine "
                    "self-check's engine_selfcheck_result_<date>.json, not verify_board_report.json "
                    "(pass 2's report uses 'result', not 'verdict')")
            verifier_exit = verifier.get("exit_code")
            # The verdict file's top-level outcome key is "verdict"
            # (PASS / PASS_WITH_SWAPS / PASS_LABELLED / WITHHELD).
            # Hard codes ride in hard_failures / failing_checks
            # (_withheld_result); a PASS-family file carrying one is
            # internally inconsistent and fails closed.
            vresult = verifier.get("verdict")
            hard_codes = [c for c in (verifier.get("hard_failures")
                                      or verifier.get("failing_checks") or [])
                          if isinstance(c, str)]
            if vresult not in VERIFIER_PASS_RESULTS:
                code_note = (f" [{', '.join(hard_codes)}]" if hard_codes else "")
                reason = verifier.get("reason")
                verifier_problems.append(
                    f"verifier result is {vresult!r} (not a PASS family result)"
                    f"{code_note}" + (f": {reason}" if reason else ""))
                # A WITHHELD file legitimately has no legs and no swap
                # log: it withholds before reviewing. Nothing further
                # to check — the result itself is the problem.
                vlegs = None
            else:
                if hard_codes:
                    verifier_problems.append(
                        f"verifier result {vresult} carries hard failure "
                        f"code(s) {hard_codes} — inconsistent result file")
                if verifier_exit not in (0, None):
                    verifier_problems.append(
                        f"verifier result {vresult} carries exit_code "
                        f"{verifier_exit!r} — inconsistent result file")
                # Model-disagreement labels: recorded, never blocking.
                vlabel = verifier.get("label")
                if vresult in ("PASS_LABELLED", "PASS_WITH_SWAPS") or vlabel:
                    verifier_label_notes.append(
                        f"verifier {vresult}"
                        + (f" label {vlabel}" if vlabel else "")
                        + " (model disagreement labelled, not withheld)")
                integrity = ((verifier.get("engine_selfcheck") or {})
                             .get("integrity") or {})
                label_counts = integrity.get("model_label_counts") or {}
                labelled = {c: label_counts.get(c, 0)
                            for c in VERIFIER_MODEL_LABEL_CODES
                            if label_counts.get(c)}
                if labelled:
                    verifier_label_notes.append(
                        "model-label counts " + ", ".join(
                            f"{c}={n}" for c, n in labelled.items()))
                shipping_hard = integrity.get("shipping_hard_legs") or []
                if shipping_hard:
                    # PR #145 contract: a hard-failing leg that would
                    # ship unlabelled withholds the board; a PASS file
                    # recording one is a hard inconsistency.
                    verifier_problems.append(
                        f"{len(shipping_hard)} hard-integrity leg(s) would "
                        f"ship unlabelled: {shipping_hard[:3]}")
                unrepaired = integrity.get("unrepaired_hard_legs") or []
                if unrepaired and not shipping_hard:
                    verifier_label_notes.append(
                        f"{len(unrepaired)} unrepaired hard-integrity leg(s) "
                        "labelled and excluded from slips")
                vlegs = verifier.get("legs")
            if vlegs is None:
                pass  # WITHHELD: no legs to check (see above)
            elif not isinstance(vlegs, list):
                verifier_problems.append("verifier file has no 'legs' list")
            else:
                # 100% of slip legs reviewed: every leg in every slip
                # category appears exactly once in the verdict legs.
                wanted_legs = []
                if sdata:
                    for _name, _legs in slip_legs_by_name(sdata).items():
                        wanted_legs.extend(leg_event_id(x) for x in _legs)
                seen_legs = [x.get("eventId") for x in vlegs
                             if isinstance(x, dict)]
                missing = sorted(set(wanted_legs) - set(seen_legs))
                extra = sorted(set(seen_legs) - set(wanted_legs))
                if missing:
                    verifier_problems.append(
                        f"{len(missing)} slip leg(s) not reviewed by the verifier: {missing[:5]}")
                if extra:
                    # NE5 (engine self-check, all-legs scope): the engine
                    # reviews EVERY board verdict, and only a subset sit
                    # in a slip (147 of 184 on 2 Dec) — extras that ARE
                    # board verdicts are the scope working, not an error.
                    # Extras in NEITHER any slip NOR the verdicts are
                    # still a problem (a foreign leg).
                    verdict_ids = {x.get("eventId") for x in vs
                                   if isinstance(x, dict)}
                    foreign = sorted(set(extra) - verdict_ids)
                    if foreign:
                        verifier_problems.append(
                            f"{len(foreign)} verifier leg(s) in neither any slip "
                            f"nor the verdicts: {foreign[:5]}")
                vswap = [x for x in vlegs if isinstance(x, dict)
                         and x.get("verdict") in ("MISMATCH", "SWAPPED")]
                # NE5: the swap count lives in summary.swaps (the merged
                # verifier never emitted a top-level "swaps" list, so the
                # old read always printed 0).
                n_swaps = (verifier.get("summary") or {}).get("swaps")
                if not isinstance(n_swaps, int):
                    n_swaps = len(verifier.get("swaps") or [])
                verifier_note = (f"Engine self-check {vresult}: {len(vlegs)} legs re-derived, "
                                 f"{len(vswap)} mismatch/swapped, "
                                 f"{n_swaps} swap(s)")
                n_labels = (verifier.get("summary") or {}).get("labels")
                if isinstance(n_labels, int) and n_labels:
                    verifier_label_notes.append(f"{n_labels} label record(s)")
            # Swap log: complete and schema-valid (§7.1). The verdict
            # file carries the log path; the log is {"records": [...]}.
            slog = verifier.get("swap_log")
            if isinstance(slog, str) and slog:
                ldata, l_err = safe_load(slog if os.path.isabs(slog)
                                         else os.path.join(run, os.path.basename(slog)))
                if l_err:
                    verifier_problems.append(f"swap log unreadable: {l_err}")
                else:
                    recs = ldata.get("records") if isinstance(ldata, dict) else None
                    if not isinstance(recs, list):
                        verifier_problems.append("swap log has no 'records' list")
                    else:
                        for rec in recs:
                            if not isinstance(rec, dict):
                                verifier_problems.append("swap log record is not an object")
                                break
                            kind = rec.get("kind")
                            need = {"swap": ("swap_id", "date", "event_id", "trigger",
                                             "original", "swapped", "delta", "evidence",
                                             "verifier_version", "timestamp"),
                                    "correction": ("swap_id", "date", "event_id", "trigger",
                                                   "original", "corrected", "delta", "evidence",
                                                   "verifier_version", "timestamp"),
                                    "label": ("swap_id", "date", "event_id", "trigger",
                                              "original", "label", "evidence",
                                              "verifier_version", "timestamp")}.get(kind)
                            if need is None:
                                verifier_problems.append(
                                    f"swap log record kind {kind!r} is not swap/correction/label")
                                break
                            miss = [f for f in need if f not in rec or rec[f] is None]
                            if miss:
                                verifier_problems.append(
                                    f"swap log record {rec.get('swap_id')}: missing {miss}")
                                break
            elif verifier.get("swaps"):
                verifier_problems.append("verifier made swaps but records no swap_log path")

    def val_status(rule):
        if not val_complete:
            detail = "; stderr: " + val_stderr[:200] if val_stderr else ""
            return ("FAIL", "validate_board.py did not complete (no RESULT line)" + detail)
        if rule in by_rule:
            return ("FAIL" if any(l.startswith("FAIL") for l in by_rule[rule]) else "WARN",
                    "; ".join(by_rule[rule])[:400])
        return ("PASS", "validate_board.py: no findings")

    # --- A. Acquisition & identity ---
    # Count reconciliation (20 Dec 2026): listed fixtures must
    # equal reported verdicts plus named exclusions. Main board
    # only; the early board pairs against its own window.
    _recon = None
    if not _early_board:
        _recon = count_reconciliation(run, fixtures, vs, coverage)
    if ev_err:
        for iid in ("acq-srl", "acq-count", "acq-identity", "acq-enrich"):
            set_(iid, "FAIL", f"{_ev_name} cannot verify: {ev_err}")
        if _recon is not None:
            set_("acq-count", "FAIL",
                 f"{_ev_name} cannot verify: {ev_err}; "
                 + _recon[1],
                 extra={"count_reconciliation": _recon[2]})
    elif events:
        srl_ev = [e for e in events if is_srl(e)]
        srl_v = [x for x in vs if is_srl({"league": x.get("league") or "",
                                          "home": x.get("home") or "", "away": x.get("away") or ""})]
        if srl_v:
            set_("acq-srl", "FAIL", f"{len(srl_v)} SRL fixtures in the verdicts (analysis universe)")
        elif srl_ev:
            set_("acq-srl", "PASS", f"0 SRL in the {len(vs)} verdicts; {len(srl_ev)} SRL record(s) remain in the raw "
                 f"{_ev_name} (acquired before the guard), excluded from analysis, in no slip")
        else:
            set_("acq-srl", "PASS", f"0 SRL in {len(events)} events")
        total = sweep_total
        missing = [e for e in events if not (e.get("odds") or {}).get("markets")]
        count_ok = total is None or total == len(events)
        # An empty inventory only blocks when the fixture reached the
        # board (a verdict exists): kicked-off / excluded fixtures
        # legitimately return no markets on a same-day regeneration
        # re-acquire (11 Dec fresh board: 8 such, none in verdicts).
        # Board fixtures without inventory still FAIL at full strength.
        verdict_ids = {x.get("eventId") for x in vs}
        missing_board = [e for e in missing if e.get("eventId") in verdict_ids]
        # Proven-empty is not missing: a detail fetch (plus
        # widening refetch, or a fresh-payload stamp) that
        # returned zero markets is the rule 21 no-markets case.
        # It WARNs by name; unproven empty still FAILs below.
        proven = proven_empty_inventory(run, vs)
        proven_board = [e for e in missing_board
                        if e.get("eventId") in proven]
        unproven_board = [e for e in missing_board
                          if e.get("eventId") not in proven]
        _recon_extra = ({"count_reconciliation": _recon[2]}
                        if _recon is not None else None)
        _recon_note = ("; " + _recon[1]) if _recon is not None else (
            "; listed fixtures not recorded (no fixtures.json), "
            "count reconciliation cannot run"
            if not _early_board else "")
        if _recon is not None and _recon[0] == "FAIL":
            set_("acq-count", "FAIL", _recon[1], extra=_recon_extra)
        elif unproven_board:
            set_("acq-count", "FAIL",
                 f"{len(unproven_board)} board events without a market inventory: "
                 + ", ".join(str(e.get("eventId")) for e in unproven_board[:8])
                 + (f"; sweep total {total} != {_ev_name} {len(events)}" if not count_ok else
                    f"; sweep {total or len(events)} = {_ev_name} {len(events)}")
                 + _recon_note, extra=_recon_extra)
        elif proven_board:
            set_("acq-count", "WARN",
                 f"{len(proven_board)} board event(s) with proven empty "
                 f"market inventory (no markets offered, rule 21 "
                 f"no-bet): "
                 + ", ".join(
                     f"{e.get('eventId')} ({proven[e.get('eventId')]})"
                     for e in proven_board[:8])
                 + f"; sweep {total or len(events)} = {_ev_name} {len(events)}"
                 + _recon_note, extra=_recon_extra)
        elif missing:
            set_("acq-count", "WARN",
                 f"{len(missing)} non-board events without a market inventory "
                 f"(kicked off / excluded before analysis, none in verdicts): "
                 + ", ".join(str(e.get("eventId")) for e in missing[:8])
                 + f"; sweep {total or len(events)} = {_ev_name} {len(events)}"
                 + _recon_note, extra=_recon_extra)
        elif not count_ok:
            set_("acq-count", "WARN",
                 f"sweep total {total} != {_ev_name} {len(events)}"
                 + _recon_note, extra=_recon_extra)
        elif _recon is None and not _early_board:
            set_("acq-count", "WARN",
                 f"sweep {total or len(events)} = {_ev_name} "
                 f"{len(events)}; odds+inventory on all"
                 + _recon_note)
        else:
            set_("acq-count", "PASS",
                 f"sweep {total or len(events)} = {_ev_name} "
                 f"{len(events)}; odds+inventory on all"
                 + _recon_note, extra=_recon_extra)
        ids = [e.get("eventId") for e in events]
        no_level = [x for x in vs if not (x.get("level") or "").strip()]
        if len(ids) != len(set(ids)):
            set_("acq-identity", "FAIL", f"{len(ids)} events, {len(set(ids))} unique eventIds")
        elif no_level:
            set_("acq-identity", "FAIL", f"{len(no_level)} verdicts without a level label")
        else:
            set_("acq-identity", "PASS",
                 f"{len(ids)} events, {len(set(ids))} unique eventIds; level labelled on all {len(vs)} verdicts")
        if cov_err:
            set_("acq-enrich", "FAIL", f"coverage.json is corrupt, cannot verify: {cov_err}")
        elif coverage:
            required = ("odds_present_share", "stats_present_share", "xg_share",
                        "weather_share", "elo_share")
            missing_keys = [k for k in required if k not in coverage]
            bad_shapes = [k for k in required
                          if k in coverage and (not isinstance(coverage[k], (int, float))
                                                or isinstance(coverage[k], bool)
                                                or not (0 <= coverage[k] <= 1))]
            if missing_keys or bad_shapes:
                set_("acq-enrich", "WARN",
                     f"coverage.json missing/invalid keys: {missing_keys + bad_shapes}")
            else:
                n = len(events)
                mismatches = []
                for key, cov_key in (("xg_present", "xg_share"), ("weather_present", "weather_share"),
                                     ("elo_present", "elo_share"), ("odds_present", "odds_present_share")):
                    actual = (sum(1 for e in events if (e.get("statscoverage") or {}).get(key)) / n) if n else 0
                    if abs(actual - coverage[cov_key]) > 0.02:
                        mismatches.append(f"{cov_key} claimed {coverage[cov_key]:.3f} vs actual {actual:.3f}")
                # Audit fix 8 (13 Dec 2026): present/file-count shares
                # overstate usable coverage — most gismo families
                # arrive as empty shells on a large share of slots
                # (averagesquad 911/1250 empty on 13 Dec). PASS now
                # also requires payload_coverage (non-empty payload
                # share per family, written by acquire.py via
                # coverage_honesty) and quotes the worst families'
                # usable share. Missing/inconsistent payload coverage
                # WARNs (non-blocking item; the odds gate is
                # unchanged) instead of passing on file counts alone.
                payload = coverage.get("payload_coverage")
                payload_problem = None
                worst_payload = []
                if not isinstance(payload, dict) or not payload:
                    payload_problem = (
                        "payload_coverage missing from coverage.json: "
                        "usable non-empty payload share per family "
                        "unverified (present/file-count shares "
                        "overstate coverage)")
                else:
                    for fam, row in payload.items():
                        if not isinstance(row, dict) or not all(
                                isinstance(row.get(k), (int, float))
                                and not isinstance(row.get(k), bool)
                                for k in ("total", "present", "nonempty",
                                          "nonempty_share")) or not (
                                0 <= row["nonempty"] <= row["present"]
                                <= row["total"]) or not (
                                0 <= row["nonempty_share"] <= 1):
                            payload_problem = (
                                f"payload_coverage[{fam}] inconsistent: "
                                f"{row!r}")
                            break
                    else:
                        worst_payload = sorted(
                            payload.items(),
                            key=lambda kv: kv[1]["nonempty_share"])[:3]
                if mismatches:
                    set_("acq-enrich", "WARN", "coverage share mismatch: " + "; ".join(mismatches))
                elif payload_problem:
                    set_("acq-enrich", "WARN", payload_problem)
                elif coverage["xg_share"] == 0:
                    set_("acq-enrich", "WARN",
                         "thin input set: xG 0.0% (goals-only board), "
                         f"weather {coverage['weather_share'] * 100:.1f}%, "
                         f"Elo {coverage['elo_share'] * 100:.1f}%; value "
                         "claims carry no xG input")
                else:
                    set_("acq-enrich", "PASS",
                         f"odds {coverage['odds_present_share'] * 100:.0f}% · stats {coverage['stats_present_share'] * 100:.0f}% · "
                         f"xG {coverage['xg_share'] * 100:.1f}% · weather {coverage['weather_share'] * 100:.1f}% · "
                         f"Elo {coverage['elo_share'] * 100:.1f}% · {coverage.get('leagues_total', '?')} leagues "
                         f"(spot-checked against {_ev_name} statscoverage) · "
                         f"non-empty payload share, worst families: "
                         + ", ".join(
                             f"{fam} {row['nonempty']}/{row['total']} "
                             f"({row['nonempty_share'] * 100:.0f}% usable, "
                             f"{row['present_share'] * 100:.0f}% present)"
                             if isinstance(row.get("present_share"),
                                           (int, float))
                             else f"{fam} {row['nonempty']}/{row['total']} "
                                  f"({row['nonempty_share'] * 100:.0f}% usable)"
                             for fam, row in worst_payload))
        else:
            set_("acq-enrich", "WARN",
                 "early coverage shares not recorded; main coverage.json "
                 "not paired with the early board" if _early_board
                 else "coverage.json missing")
    else:
        for iid in ("acq-srl", "acq-count", "acq-identity", "acq-enrich"):
            set_(iid, "N/A", f"{_ev_name} not in this run folder (re-run reusing an earlier acquisition)")
        if _recon is not None:
            # Listed fixtures exist even when events do not: the
            # count gate still runs and still fails closed.
            set_("acq-count", _recon[0], _recon[1],
                 extra={"count_reconciliation": _recon[2]})

    # --- A4a. Producer health gate (23 Dec 2026) ---
    # Producer health derived the counts but nothing consumed it, so
    # weather could read zero, expected goals could read one of
    # eighty six, and football data seven of eighty six while the
    # checklist still passed enrichment. The gate now derives the
    # same report from the slim events already loaded: a dead
    # producer FAILs this item, a lawful ceiling with every missing
    # fixture named WARNs with counts and reasons, and only full
    # coverage can PASS. Early boards pair early artifacts, so they
    # keep their honest early warning instead of borrowing main rows.
    if not _early_board and events and vs:
        try:
            sys.path.insert(0, HERE)
            import producer_health
            _fixture_rows = fixtures if isinstance(fixtures, list) else (
                fixtures.get("fixtures") or fixtures.get("events") or []
                if isinstance(fixtures, dict) else [])
            _producer_report = producer_health.build_report(
                run, run_date_for(run),
                fixtures=_fixture_rows, verdicts=vs, events=events)
            _producer_status, _producer_evidence = (
                producer_health.checklist_status(_producer_report))
            _current = items.get("acq-enrich") or {}
            if _producer_status == "FAIL":
                set_("acq-enrich", "FAIL", _producer_evidence,
                     extra={"producer_health": _producer_report})
            elif _producer_status == "WARN" and _current.get(
                    "status") != "FAIL":
                set_("acq-enrich", "WARN",
                     ((_current.get("evidence") + " | ")
                      if _current.get("evidence") else "")
                     + _producer_evidence,
                     extra={"producer_health": _producer_report})
            elif _producer_status == "PASS":
                set_("acq-enrich", _current.get("status") or "PASS",
                     ((_current.get("evidence") + " | ")
                      if _current.get("evidence") else "")
                     + _producer_evidence,
                     extra={"producer_health": _producer_report})
        except Exception as _producer_exc:
            set_("acq-enrich", "FAIL",
                 "producer health gate failed: %r" % (_producer_exc,))

    # --- A4b. xG freshness (F12, 8 Dec 2026; non-blocking by design) ---
    # Reads xg_join_<date>.json written by xg_join.py (pipeline step 6a,
    # after merge, before the story selector). PASS means today's prep
    # fetch passed the freshness gate and joined into verdicts.json.
    # FAIL means the xG step failed loudly (stale/missing manifest,
    # stopped-early fetch, no rows) and the board shipped goals-only —
    # recorded here so the failure is visible on the board checklist,
    # never a silent reuse of yesterday's values. Non-blocking: xG
    # coverage is partial by construction (top leagues only, free tier),
    # so a failed xG step must not stop the board. A missing report is
    # also FAIL: the join never ran at all, which is a wiring failure.
    if "acq-xg-fresh" in items:
        _xj, _xj_err, _xg_date = resolve_xg_join(run)
        _st, _ev = xg_fresh_status(_xj, _xj_err, _xg_date,
                                   board_fixtures=len(vs) or None)
        set_("acq-xg-fresh", _st, _ev)

    # --- A5. Football-data uses (E1 proof; non-blocking on first runs) ---
    # Reads football_data_proof.json written by verify_football_data_uses.py
    # (Stage 5 emits it). Use 7, the pi-ratings proof, is judged when
    # present. UNAVAILABLE is a named warning: the source was checked,
    # but no fixture was eligible or its historical corpus was short.
    # It must never be reported as proved live. A failed use still
    # fails this item. A missing proof file is WARN, not FAIL.
    _proof, _proof_err = safe_load(os.path.join(run, "football_data_proof.json"))
    _fd_status, _fd_evidence = football_data_proof_status(
        _proof, _proof_err)
    set_("acq-fd-proof", _fd_status, _fd_evidence)

    # --- B. Analysis correctness ---
    if v_err:
        for iid in ("an-checklist", "an-no-under", "an-dnb", "an-halves", "an-halves-data",
                    "an-rule21", "an-score", "an-previews"):
            set_(iid, "FAIL", f"verdicts file is corrupt, cannot verify: {v_err}")
    elif vs:
        bad_fam, no_fam, missing_cov, bad_shape = [], [], [], []
        ev_by_id = {e.get("eventId"): e for e in events}
        for x in vs:
            ef = x.get("evaluated_families") or {}
            if not ef:
                no_fam.append(x.get("eventId"))
            elif not isinstance(ef, dict):
                # Finding 2a: the 1 Dec batches recorded evaluated_families
                # as a LIST of dicts, not the dict-of-16-keys shape. set()
                # on a list of dicts raises TypeError and kills the run
                # with no checklist file — a wrong shape must FAIL the
                # item, never crash the gate.
                bad_shape.append(x.get("eventId"))
            else:
                extra = set(ef) - CANONICAL if CANONICAL else set()
                if extra:
                    bad_fam.append((x.get("eventId"), sorted(extra)))
                e = ev_by_id.get(x.get("eventId")) or {}
                offered = set()
                for m in (e.get("odds") or {}).get("markets") or []:
                    offered |= market_families(m.get("name"))
                gap = offered - set(ef)
                if gap:
                    missing_cov.append((x.get("eventId"), sorted(gap)))
        if CANONICAL is None:
            set_("an-checklist", "FAIL",
                 "family register unreadable (goat_merge.py WHITELIST_FAMILIES/"
                 "CUT_FAMILIES) — cannot verify evaluated_families keys")
        elif bad_shape:
            set_("an-checklist", "FAIL",
                 f"evaluated_families is not a dict of canonical keys on {len(bad_shape)} "
                 f"verdict(s): {bad_shape[:3]} (list-form families from the batch must be "
                 f"converted to the dict shape)")
        elif bad_fam:
            set_("an-checklist", "FAIL", f"non-canonical family keys: {bad_fam[:3]}")
        elif missing_cov:
            set_("an-checklist", "FAIL",
                 f"families offered but never priced: {missing_cov[:3]}")
        else:
            # Coverage-API wiring (P2-4, 14 Dec 2026): key presence is
            # not pricing. market_coverage.checklist_coverage_check
            # re-derives the offered->priced->candidate->selectable
            # funnel and FAILs on ledger contradictions (priced in a
            # not-priced family, selected with no candidate, selected
            # shadow family). No "every offered family priced" claim is
            # passed: offered-not-priced families are honest labelled
            # coverage, and the PASS evidence quotes the funnel instead
            # of claiming pricing the ledger does not show.
            try:
                import market_coverage as _mc
                _fixtures = []
                for x in vs:
                    _e = ev_by_id.get(x.get("eventId")) or {}
                    _fixtures.append({
                        "markets_offered": [
                            m.get("name") for m in
                            (_e.get("odds") or {}).get("markets") or []
                            if m.get("status") == 0],
                        "evaluated_families": x.get("evaluated_families") or {},
                        "selected_family": (x.get("market_family")
                                            if x.get("verdict") == "SELECTION"
                                            else None),
                        "selected_market": (x.get("market")
                                            if x.get("verdict") == "SELECTION"
                                            else None),
                    })
                _cov_status, _cov_evidence = _mc.checklist_coverage_check(_fixtures)
            except Exception as _cov_exc:  # fail closed, never silent PASS
                _cov_status, _cov_evidence = (
                    "FAIL", f"coverage API unavailable: {_cov_exc!r}")
            if _cov_status == "FAIL":
                set_("an-checklist", "FAIL",
                     f"candidate-coverage contradictions: {_cov_evidence}")
            elif no_fam:
                set_("an-checklist", "WARN",
                     f"{len(no_fam)} verdicts without evaluated_families; "
                     f"{_cov_evidence}")
            else:
                set_("an-checklist", "PASS",
                     f"evaluated_families on all {len(vs)} verdicts; canonical "
                     f"keys only; {_cov_evidence}")
        # F-337 corners pricing collapse: 12 Dec corners offered on
        # 123 fixtures, priced on 2, board shipped with an empty
        # Corners slip and a false "no corner data/market" reason.
        # Offered>=20 with priced==0 is a FAIL, never silence.
        _corn_offered = 0
        for _e in events:
            if any("corner" in (m.get("name") or "").lower()
                   for m in ((_e.get("odds") or {}).get("markets") or [])):
                _corn_offered += 1
        def _corners_priced(x):
            ef = x.get("evaluated_families")
            info = ef.get("corners") if isinstance(ef, dict) else None
            return isinstance(info, dict) and bool(
                info.get("best_line")
                or (info.get("combined_score") or 0) > 0)
        _corn_priced = sum(1 for x in vs if _corners_priced(x))
        if _corn_offered >= 20 and _corn_priced == 0:
            set_("an-corners-priced", "FAIL",
                 f"corners offered on {_corn_offered} fixtures but priced on 0 "
                 f"(F-337: pricing collapse, see corners reason split)")
        elif _corn_offered >= 20:
            set_("an-corners-priced", "PASS",
                 f"corners offered {_corn_offered}, priced {_corn_priced}")
        else:
            set_("an-corners-priced", "N/A",
                 f"corners offered on {_corn_offered} fixtures (<20)")
        for iid, rule in (("an-dnb", "R25"), ("an-halves", "R13"),
                          ("an-score", "R22")):
            st, ev = val_status(rule)
            set_(iid, st, ev)
        # an-no-under, rule 17 HARD (preserved 14 Dec 2026): any
        # Under selection FAILs (R17); PASS evidence names 0 Unders
        # and how many Under argmaxes pivoted to best non-Under.
        _st17, _ev17 = val_status("R17")
        _piv17 = sum(1 for x in vs if isinstance(x, dict)
                     and (x.get("p0_live") or {}).get("pivoted_from_under"))
        # Line 42 reconciliation block, computed from the final
        # shipped verdicts. PASS needs reconciled true. A record
        # gap is WARN, not a new blocking FAIL: R17 stays the hard
        # gate on Under selections, and line 42 stays BUILT until
        # capture reads reconciled true on a shipped run.
        try:
            import tomorrow_close as _tc42
            _recon = _tc42.pivot_reconciliation(vs)
        except Exception as _recon_exc:
            _recon = {"reconciled": False,
                      "error": repr(_recon_exc)}
        _recon_ev = ("pivot reconciliation: %s" % _recon)
        if _st17 == "FAIL" or _recon.get(
                "under_or_gg_no_selections"):
            set_("an-no-under", "FAIL",
                 _ev17 + "; " + _recon_ev,
                 extra={"reconciliation": _recon})
        elif _recon.get("reconciled"):
            set_("an-no-under", "PASS",
                 f"0 Under or GG-No selections (R17 HARD); "
                 f"{_recon['pivoted_true_count']} pivot(s), every "
                 f"pivot recorded with its original market and "
                 f"landing on the best dominant-team market; "
                 + _recon_ev + "; " + _ev17,
                 extra={"reconciliation": _recon})
        else:
            set_("an-no-under", "WARN",
                 f"0 Under-direction selections (R17 HARD); "
                 f"{_piv17} Under argmax(es) pivoted; pivot "
                 f"records do not reconcile yet, line 42 stays "
                 f"BUILT; " + _recon_ev + "; " + _ev17,
                 extra={"reconciliation": _recon})
        # R21 (finding 8): a no-bet without a structured no_bet_reason_code
        # is a FAIL (plan §6 rule 21 — the code is required from the 2 Dec
        # run). The validator enforces the same; the checklist checks it
        # directly so the item cannot pass on a validator WARN.
        st21, ev21 = val_status("R21")
        missing_code = [x.get("eventId") for x in vs
                        if x.get("verdict") == "NO_BET"
                        and not (x.get("no_bet_reason_code") or "").strip()]
        # F-348/F-349 (Peter, 12 Dec 2026, option A): every analysed
        # fixture carries a market. Gate failures are labels
        # (gate_labels) with slip eligibility separate
        # (slip_eligible=false, board-only, scored separately, never
        # headline) -- never a No bet and never a slip leg. Only
        # kicked-off / no-markets / no-data / SRL may remain NO_BET.
        # nonsenior_thin is the D-42 hard gate (thin non-senior
        # fixtures must stay NO_BET; validator R21 cross-checks
        # level/Data and R32 FAILs them shipped). A lawful
        # phantom placeholder named no-bet is allowed only in
        # its exact named shape, see bad_no_bet_ids.
        _sel = [x for x in vs if x.get("verdict") == "SELECTION"]
        _lab = [x for x in _sel if x.get("gate_labels")]
        _problems21 = []
        _no_market = [x.get("eventId") for x in _sel
                      if not (x.get("market") or "").strip()
                      or not (x.get("outcome") or "").strip()]
        if _no_market:
            _problems21.append(
                f"{len(_no_market)} selection(s) without market/outcome: "
                f"{_no_market[:3]}")
        _bad_nobet = bad_no_bet_ids(vs)
        if _bad_nobet:
            _problems21.append(
                f"{len(_bad_nobet)} NO_BET(s) outside kicked-off/"
                f"no-markets/no-data/SRL/D-42/phantom-placeholder "
                f"(gate failures must ship labelled with a market; "
                f"the phantom reason binds only to a placeholder id "
                f"in its exact named shape): {_bad_nobet[:3]}")
        # Edge suppressed selections must stay slip ineligible:
        # the validator fails an edge suppressed pick stamped
        # slip eligible, because its edge claim is unpriced.
        _unlabelled_ineligible = [
            x.get("eventId") for x in _sel
            if x.get("slip_eligible") is False
            and not x.get("edge_suppressed")]  # C-plus: never fenced
        if _unlabelled_ineligible:
            _problems21.append(
                f"{len(_unlabelled_ineligible)} slip-ineligible "
                f"selection(s) (C-plus labels penalty only): "
                f"{_unlabelled_ineligible[:3]}")
        _unstamped = [x.get("eventId") for x in _sel
                      if "slip_eligible" not in x
                      or "gate_labels" not in x]
        if _unstamped:
            _problems21.append(
                f"{len(_unstamped)} selection(s) without "
                f"gate_labels/slip_eligible stamps: {_unstamped[:3]}")
        if missing_code:
            _problems21.append(
                f"no-bet(s) without a structured no_bet_reason_code: "
                f"{missing_code[:3]}")
        if _problems21:
            ev21 = ("; ".join(_problems21)
                    + (f"; R21: {ev21}" if ev21 else ""))[:400]
            st21 = "FAIL"
        elif st21 == "PASS":
            ev21 = (f"{len(_sel)} selections carry a market "
                    f"({len(_lab)} gate-labelled, penalty-ranked, "
                    f"may ship in slips); "
                    f"{len(vs) - len(_sel)} NO_BET in allowed classes; "
                    + ev21)[:400]
        set_("an-rule21", st21,
             (ev21 + "; " + no_bet_breakdown(vs))[:700])
        # Half-level data: Both Halves AND Win Either Half selections, plus
        # the H2H sample for Win Either Half.
        ev_by_id = {e.get("eventId"): e for e in events}

        def h2h_meetings(e):
            total = 0
            for rec in ((e.get("stats") or {}).get("h2h") or []):
                if isinstance(rec, dict):
                    ms = (rec.get("data") or {}).get("matches")
                    if isinstance(ms, list):
                        total += len(ms)
                elif isinstance(rec, list):
                    total += len(rec)
            return total

        bh = [x for x in vs if x.get("verdict") == "SELECTION" and x.get("market_family") == "both_halves"]
        wh = [x for x in vs if x.get("verdict") == "SELECTION" and "Win Either Half" in (x.get("market") or "")]
        no_half = []
        for x in bh + wh:
            e = ev_by_id.get(x.get("eventId")) or {}
            st = e.get("stats") or {}
            if not (st.get("stats_season_goals") or st.get("stats_season_fixtures")):
                no_half.append(x.get("eventId"))
        thin_h2h = [x.get("eventId") for x in wh
                    if h2h_meetings(ev_by_id.get(x.get("eventId")) or {}) < 5]
        if no_half or thin_h2h:
            set_("an-halves-data", "WARN",
                 f"{len(bh)} Both Halves + {len(wh)} Win Either Half selections; "
                 f"{len(no_half)} without half-level data in the packet; "
                 f"{len(thin_h2h)} Win Either Half with <5 H2H meetings")
        else:
            set_("an-halves-data", "PASS",
                 f"{len(bh)} Both Halves + {len(wh)} Win Either Half selections; "
                 f"half-level data present; H2H >=5 meetings on every Win Either Half")
        # Rule 16 previews: the full 10-source treatment for the top 20, the
        # near-gate fixtures (|raw_edge| <= 3) and the thin-data fixtures.
        # Numeric fields go through _num (finding 2b): a combined_score,
        # raw_edge or previews_found recorded as None/str must not crash
        # the sort or the comparisons.
        _seen_pv, _uniq_vs = set(), []
        for _i, _x in enumerate(vs):
            _k = _x.get("eventId") or ("row", _i)
            if _k not in _seen_pv:
                _seen_pv.add(_k)
                _uniq_vs.append(_x)
        _dup_pv = len(vs) - len(_uniq_vs)
        _raw_vs, vs = vs, _uniq_vs
        missing_prev = [x for x in vs if x.get("previews_found") is None]
        top = sorted([x for x in vs if x.get("verdict") == "SELECTION"],
                     key=lambda x: _num(x.get("combined_score")), reverse=True)[:20]
        # Line 46: proven depth exhaustion is the treatment when
        # no further previews exist, so an exhausted row below 10
        # (or at zero) is treated, never a WARN on its own. The
        # proof test is preview_search.depth_exhausted_proven, the
        # same one retry_queue uses, so the two cannot drift.
        try:
            import preview_search as _ps_depth
            _exhausted = _ps_depth.depth_exhausted_proven
        except Exception:
            def _exhausted(x):
                return False
        exhausted = [x for x in vs if _exhausted(x)]
        top_thin = [x for x in top if _num(x.get("previews_found")) < 10
                    and not _exhausted(x)]
        near_gate = [x for x in vs if x.get("verdict") == "SELECTION"
                     and abs(_num(x.get("raw_edge"))) <= 3]
        near_thin = [x for x in near_gate if _num(x.get("previews_found")) < 10
                     and not _exhausted(x)]
        uncertain = [x for x in vs if x.get("verdict") == "SELECTION" and x.get("thin_data")]
        unc_thin = [x for x in uncertain if _num(x.get("previews_found")) < 10
                    and not _exhausted(x)]
        # Headline first (14 Dec audit): the subset counts understated
        # 92/107 fixtures with zero previews. Every fixture is owed at
        # least one preview search, so any zero is a WARN.
        # Census counts stay true: an exhausted zero is still a
        # zero in the headline, named in the exhausted count
        # below. Only an untreated zero warns.
        zero_prev = [x for x in vs
                     if x.get("previews_found") is not None
                     and _num(x.get("previews_found")) == 0]
        zero_untreated = [x for x in zero_prev if not _exhausted(x)]
        sel_vs = [x for x in vs if x.get("verdict") == "SELECTION"]
        zero_sel = [x for x in zero_prev
                    if x.get("verdict") == "SELECTION"]
        ge10 = [x for x in vs if _num(x.get("previews_found")) >= 10]
        status_unknown = [x for x in vs if not x.get("preview_status")]
        try:
            retry_owed, retry_note = preview_retry_note(vs)
        except Exception as _retry_exc:
            retry_owed, retry_note = None, (
                "preview retry owed count unknown (%s), not invented; "
                % type(_retry_exc).__name__)
        try:
            import preview_search as _ps_ms
            _ms = _ps_ms.missing_stat_coverage(vs)
            ms_note = (f"missing-stat searches attempted {_ms['attempted']}, "
                       f"found {_ms['found']}, unavailable "
                       f"{_ms['unavailable']} (Not publicly available, "
                       f"attempt recorded); ")
        except Exception as _ms_exc:
            ms_note = ("missing-stat coverage unknown (%s); "
                       % type(_ms_exc).__name__)
        zero_note = ms_note + (f"{len(zero_prev)}/{len(vs)} fixtures have 0 "
                     f"previews ({len(zero_sel)}/{len(sel_vs)} "
                     f"selections); {len(ge10)}/{len(vs)} reached "
                     f"10 sources; preview_status unknown on "
                     f"{len(status_unknown)}/{len(vs)} (a zero there "
                     f"is not a proven searched absence); "
                     + retry_note
                     + f"{len(exhausted)}/{len(vs)} depth-exhausted "
                     f"(no further previews exist, counted as "
                     f"treated); "
                     + f"denominator unique eventIds ({_dup_pv} "
                     f"duplicate verdict row(s) excluded); ")
        # Status unknown blocks PASS only where it hides whether a
        # search happened at all (zero/missing count). A recorded
        # count at/above the treatment bar is itself evidence.
        status_blocking = [x for x in status_unknown
                           if not _num(x.get("previews_found"))]
        # Line 46 four-condition block. searched_ok is read from
        # the persisted preview search file, independent of the
        # verdicts, so agreement is a real cross-check. PASS needs
        # all four conditions on top of the treatment counts above.
        _searched_ok = None
        try:
            import glob as _glob
            for _pv_path in sorted(_glob.glob(os.path.join(
                    run, "preview_search_*.json"))):
                _pv_doc, _pv_err = safe_load(_pv_path, {})
                if isinstance(_pv_doc, dict) and isinstance(
                        _pv_doc.get("searched_ok"), dict):
                    _searched_ok = _pv_doc["searched_ok"]
        except Exception:
            _searched_ok = None
        _below10_ids = {x.get("eventId") for x in
                        top_thin + near_thin + unc_thin}
        try:
            import tomorrow_close as _tc46
            _four = _tc46.preview_four_conditions(
                vs, searched_ok=_searched_ok,
                retry_owed_count=retry_owed,
                top_uncertain_below_10_without_note_count=len(
                    _below10_ids))
        except Exception as _four_exc:
            _four = {"all_four_met": False, "error": repr(_four_exc)}
        _four_ev = "preview four conditions: %s; " % _four
        if len(missing_prev) > len(vs) * 0.05 or status_blocking:
            set_("an-previews", "WARN", zero_note + _four_ev + f"{len(missing_prev)}/{len(vs)} verdicts without a recorded preview count",
                 extra={"four_conditions": _four})
        elif zero_untreated or top_thin or near_thin or unc_thin:
            set_("an-previews", "WARN", zero_note + _four_ev +
                 f"{len(top_thin)} of the top 20, {len(near_thin)} of {len(near_gate)} near-gate "
                 f"(|edge| <= 3) and {len(unc_thin)} of {len(uncertain)} thin-data selections "
                 f"have <10 previews recorded",
                 extra={"four_conditions": _four})
        elif not _four.get("all_four_met"):
            set_("an-previews", "WARN", zero_note + _four_ev +
                 "treatment counts met but the four conditions are "
                 "not all met, line 46 stays BUILT",
                 extra={"four_conditions": _four})
        else:
            set_("an-previews", "PASS", zero_note + _four_ev +
                 f"preview count recorded on {len(vs) - len(missing_prev)}/{len(vs)} verdicts; "
                 f"top 20, near-gate and thin-data selections all "
                 f">=10 or depth-exhausted; preview_status known on "
                 f"every fixture, retry owed 0, previews_found "
                 f"agrees with searched_ok",
                 extra={"four_conditions": _four})
        vs = _raw_vs

        # D-20 (10 Dec 2026): 95% scored-share floor. Non-blocking by
        # design: at landing the share is ~10%, so a blocking gate would
        # withhold every board. The share is published in the board header
        # instead; this item records the figure and the residue so the
        # shortfall stays visible. The census lives in scored_share.json,
        # written by build_report.py; the floor is read from the census
        # itself (scored_share.SCORED_SHARE_FLOOR is the single source).
        _ss_status, _ss_ev = scored_share_for_run(
            run, board_fixtures=len(vs) or None, verdicts=vs,
            early=_early_board)
        set_("an-scored-share", _ss_status, _ss_ev)
    else:
        if verdicts_exists:
            # Finding 5: the verdicts file is present but yields no verdicts
            # (wrong shape, e.g. {"foo": 1}, or an empty list). The board
            # cannot be verified, so the analysis items FAIL — they must
            # not go N/A with a passing exit.
            for iid in ("an-checklist", "an-no-under", "an-dnb", "an-halves", "an-halves-data",
                        "an-rule21", "an-score", "an-previews", "an-scored-share"):
                set_(iid, "FAIL",
                     "verdicts file is present but yields no verdicts (wrong shape or empty) — "
                     "the board cannot be verified")
        else:
            for iid in ("an-checklist", "an-no-under", "an-dnb", "an-halves", "an-halves-data",
                        "an-rule21", "an-score", "an-previews"):
                set_(iid, "N/A", "no verdicts file in this run folder")

    # --- B. Analysis correctness, verifier consumer (C1) ---
    # Stage-B items keep their P1-derived statuses (validate_board.py);
    # the verifier's P2 re-derivation is appended as evidence so a
    # reader can see both gates agreed. an-verifier FAILs only on
    # hard-integrity problems (verifier_problems); model-disagreement
    # labels ride in the evidence of a PASS. The OD9/OD10 demotion
    # below must not clear a hard FAIL (same exception class as M2):
    # slip-validate blocks on the same hard set, so the two items
    # cannot disagree about whether the board ships.
    if opt["verifier"]:
        if verifier_problems:
            set_("an-verifier", "FAIL", "; ".join(verifier_problems)[:400])
        elif verifier is None:
            set_("an-verifier", "FAIL", "verifier file not found: %s" % opt["verifier"])
        else:
            set_("an-verifier", "PASS",
                 (verifier_note or "verifier ran") + "; swap log schema-valid"
                 + (("; " + "; ".join(verifier_label_notes))
                    if verifier_label_notes else ""))
        if verifier_note:
            for iid in ("an-checklist", "an-no-under", "an-dnb", "an-halves",
                        "an-halves-data", "an-rule21", "an-score", "an-previews"):
                if iid in items and items[iid]["evidence"]:
                    items[iid]["evidence"] += "; " + verifier_note
    else:
        # M2 (review, 2 Dec 2026): a missing --verifier is a wiring
        # failure, never a pass. In --final mode it FAILs an-verifier
        # (and stays blocking — see the OD9/OD10 override below, which
        # must not clear it); without --final it stays N/A, report-only
        # as before. Null verifier_exit / verifier_result in
        # checklist.json mean the gate never ran.
        if final:
            set_("an-verifier", "FAIL",
                 "verifier not wired for this run (no --verifier) — "
                 "null verifier fields are a wiring failure, never a pass")
            verifier_missing_final = True
        else:
            set_("an-verifier", "N/A", "verifier not wired for this run (no --verifier)")

    # --- C. Slips & booking ---
    slip_legs = slip_legs_by_name(sdata) if sdata else {}
    # Funnel census alarm (24 Dec 2026): print only. WARN names
    # every alarm; the item is non-blocking and withholds
    # nothing by itself.
    _census = sdata.get("funnel_census") if isinstance(
        sdata, dict) else None
    if isinstance(_census, dict):
        _alarms = [str(a) for a in _census.get("alarms") or []]
        _evidence = (
            "fixtures %s, selections %s, eligible %s, clean "
            "qualified %s, fixtures covered %s"
            % (_census.get("fixtures"), _census.get("selections"),
               _census.get("eligible"),
               _census.get("clean_qualified"),
               _census.get("fixtures_covered")))
        # Post-booking, recompute macro floors from the booking
        # document so distinct judges verified coded categories
        # on the real path, not the pre-booking filled proxy.
        # The scored census stamped by the release gate rides
        # in the slips census macro record and is carried over.
        if isinstance(booking, dict) and booking.get("slips"):
            try:
                sys.path.insert(0, HERE)
                import funnel_census as _fc_macro
                _prior_macro = _census.get("macro_floors") or {}
                _recomputed = _fc_macro.macro_floors({
                    "board_type": (sdata or {}).get("board_type"),
                    "slips": (sdata or {}).get("slips"),
                    "booking": booking,
                    "scored_share": {
                        "markets_scored": None,
                        "markets_offered": None},
                })
                if _prior_macro.get(
                        "markets_scored_share") is not None:
                    _recomputed["markets_scored_share"] = \
                        _prior_macro["markets_scored_share"]
                    _recomputed["unproven"] = [
                        u for u in _recomputed["unproven"]
                        if u != "markets_scored"]
                    _recomputed["breaches"] = [
                        b for b in _recomputed["breaches"]
                        if b.get("code")
                        != "macro_floor_markets_scored"] + [
                        b for b in _prior_macro.get("breaches")
                        or []
                        if b.get("code")
                        == "macro_floor_markets_scored"]
                _census = dict(_census)
                _census["macro_floors"] = _recomputed
            except Exception as _macro_exc:  # noqa: BLE001
                _alarms.append(
                    "macro floor recompute failed: %s"
                    % _macro_exc)
        _macro_lines = macro_floor_evidence(_census)
        if _macro_lines:
            # Slip-builder alarm strings carry the same macro
            # breaches; print each breach once, from the macro
            # record with its fix item.
            _alarms = [a for a in _alarms
                       if not a.startswith("MACRO FLOOR")]
        if _alarms or _macro_lines:
            # Macro breaches join the WARN evidence with their
            # fix items. WARN is the ceiling here: a macro
            # breach never withholds by itself.
            set_("slip-funnel-census", "WARN",
                 _evidence + "; "
                 + "; ".join(_alarms + _macro_lines))
        else:
            set_("slip-funnel-census", "PASS",
                 _evidence + "; no funnel alarm")
    elif slip_legs:
        set_("slip-funnel-census", "WARN",
             "slips.json carries no funnel_census; conversion "
             "health is unproven for this board")
    # AI Mode backfill consumption (24 Dec 2026, Peter rule):
    # accepted values are used as data, no source tag and no
    # confidence penalty downstream. Answered but consumed zero,
    # accepted but joined zero, or constant consumed values FAIL
    # under a funnel id, so a data-gap ship-with-fail reason can
    # never waive the defect. No backfill record is WARN, never
    # a claimed pass.
    _aimode_summary, _aimode_err = safe_load(
        os.path.join(run, "google_ai_mode.json"))
    try:
        sys.path.insert(0, HERE)
        import aimode_consumption_census as _acc
        _aimode_census = _acc.build_aimode_consumption_census(
            records=(sdata or {}).get(
                "aimode_consumption_records")
            if isinstance(sdata, dict) else None,
            verdicts=vs, events=events, slips=sdata,
            summary=_aimode_summary)
        _aimode_lines = _acc.format_aimode_consumption_census(
            _aimode_census)
        if _aimode_err:
            set_("funnel-aimode-consumption", "FAIL",
                 "google_ai_mode.json exists but cannot be read, "
                 "so AI Mode consumption is unproven: %s"
                 % _aimode_err)
        elif _aimode_summary and not _aimode_census["fields"]:
            set_("funnel-aimode-consumption", "FAIL",
                 "google_ai_mode.json exists but carries no "
                 "census fields, so AI Mode consumption is "
                 "unproven")
        elif _aimode_census["alarms"]:
            set_("funnel-aimode-consumption", "FAIL",
                 "; ".join(_aimode_lines))
        elif _aimode_census["fields"]:
            set_("funnel-aimode-consumption", "PASS",
                 "; ".join(_aimode_lines))
        elif slip_legs:
            set_("funnel-aimode-consumption", "WARN",
                 "no google_ai_mode.json backfill record in "
                 "this run; AI Mode consumption is unproven "
                 "and no count is claimed")
    except Exception as _aimode_exc:
        set_("funnel-aimode-consumption", "FAIL",
             "AI Mode consumption census failed to build: %s"
             % _aimode_exc)
    if s_err:
        set_("slip-build", "FAIL", f"slips file is corrupt, cannot verify: {s_err}")
    elif slip_legs:
        fail_problems, warn_problems = [], []
        over = [(n, len(l)) for n, l in slip_legs.items() if len(l) > 50]
        if over:
            fail_problems.append(f"slips over the 50-leg cap: {over}")
        dup = [(n, len(l) - len({leg_event_id(x) for x in l})) for n, l in slip_legs.items()
               if len({leg_event_id(x) for x in l}) != len(l)]
        if dup:
            fail_problems.append(f"duplicate eventIds in a slip: {dup}")
        # Exact approved names are exempt: Oracle and GOAT
        # Agreement 40, Peter 28 Dec 2026, carries the word
        # Agreement and is an approved category, not a banned
        # agree label. Unknown agree or modify names still fail.
        banned = [n for n in slip_legs
                  if n not in APPROVED_CATEGORIES
                  and n not in APPROVED_INTERNAL
                  and ("agree" in n.lower() or "modify" in n.lower()
                       or "all selections" in n.lower()
                       or "ladder" in n.lower())]
        if banned:
            fail_problems.append(f"banned category names (agree/modify/all-selections/ladder): {banned}")
        # Corners 10 is the pre-23-Dec-2026 display name of the
        # same corners_10 category, now Corners Rush 10. The old
        # spelling stays readable on historical boards; it is
        # not a twenty-second category.
        unknown = [n for n in slip_legs if n not in APPROVED_CATEGORIES and n not in APPROVED_INTERNAL and n not in RERUN_CATEGORIES and n != "Corners 10"]
        if unknown:
            fail_problems.append(f"category names not in the approved {len(APPROVED_CATEGORIES)}: {unknown}")
        # Empty-rate audit: rate always in evidence; a silent
        # empty (qualified legs, 0 shipped, no reason) FAILs.
        _empty, _empty_rate, _silent = empty_slip_audit(
            sdata, slip_legs)
        _empty_note = (f"empty slips {_empty} "
                       f"({len(_empty)}/{len(slip_legs)}, "
                       f"empty-rate {_empty_rate:.0%})")
        if _silent:
            fail_problems.append(
                f"silent empty slip(s) with qualified legs and "
                f"no empty_reason: {_silent}; {_empty_note}")
        _slip_rows = (sdata.get("slips")
                      if isinstance(sdata, dict) else None) or []
        for _r in _slip_rows:
            if isinstance(_r, dict) and not (_r.get("legs") or []) \
                    and not (_r.get("empty_reason") or _r.get("note")):
                warn_problems.append(
                    "empty slip %s has no exact reason"
                    % (_r.get("category") or _r.get("name")))
        # Empty-slip gate: qualified is the pool before the
        # guardrails. A proven guardrail empty ships empty and is
        # never padded. An unproven empty with qualified legs
        # fails. A high empty rate warns with every empty
        # category named.
        _slip_rows = (sdata.get("slips")
                      if isinstance(sdata, dict) else None) or []
        _empty_fails, _empty_warns, _proven_empty = \
            empty_slip_gate(_slip_rows)
        fail_problems.extend(_empty_fails)
        warn_problems.extend(_empty_warns)
        # Ranking: each category's effective rank_key from
        # slips_config.json (source of truth), verified with the exact
        # tuple/tie handling slip_builder ranks by (leg_rank_key).
        # Phase 4: edge for top-N, story_conviction for odds-target,
        # calibrated_p (c_hat) for three_odds — the D-05 exemption is
        # config-driven now, not a special case. Flag OFF reads
        # rank_key_legacy. Re-run categories (not in the config) keep
        # the corrected_score / combined_score check.
        categories, cfg_err = load_slip_categories()
        if cfg_err:
            fail_problems.append(f"cannot verify slip ranking: {cfg_err}")
            categories = {}
        verdict_by_id = {x.get("eventId"): x for x in vs if isinstance(x, dict)}
        _stamp = (sdata.get("ranking_flags")
                  if isinstance(sdata, dict) else None)
        _phase4 = (_stamp.get("phase4_price_blind")
                   if isinstance(_stamp, dict) else None)
        rank_keys = {}
        for n, legs in slip_legs.items():
            if not legs or not all(isinstance(x, dict) for x in legs):
                continue
            cat = categories.get(slip_canonical(n))
            # F-354: verify the order the category actually builds
            # in (builder's category_rank_key), not one key for all.
            key = effective_rank_key(cat, _phase4) \
                if cat is not None else (
                "corrected_score" if all(
                    x.get("corrected_score") is not None for x in legs)
                else "combined_score")
            # No calibrated_p -> combined_score fallback: the
            # builder's category key already falls back to
            # p_model/raw_prob when c_hat is absent, and that is
            # the order to verify (14 Dec 2026 fix loop).
            label = ("calibrated_p (c_hat)" if key == "calibrated_p"
                     else "story_conviction" if key == "story_conviction"
                     else "cplus penalty/haircut-edge"
                     if key == "edge"
                     else "combined_score (penalty-labelled)"
                     if key == "combined_score" and cat is not None
                     else key)
            rank_keys[n] = label
            keys = slip_rank_keys(cat, key, legs, verdict_by_id,
                                  phase4=_phase4)
            if any(k is None for k in keys):
                warn_problems.append(
                    f"slip {n}: cannot verify ranking by {label} "
                    f"(legs have missing or non-numeric {key} fields)")
            elif keys != sorted(keys):
                fail_problems.append(
                    f"slip {n} is not ranked by {label} descending")
        # F-349: slip eligibility is separate from board selection;
        # a gate-labelled / slip-ineligible verdict in any slip is a
        # hard checklist failure, whatever the builder claimed.
        _vby = {x.get("eventId"): x for x in vs if isinstance(x, dict)}
        for _n, _legs in slip_legs.items():
            for _leg in _legs:
                _v = _vby.get(leg_event_id(_leg)) or {}
                if _v.get("slip_eligible") is False:  # C-plus labelled legs may ship
                    fail_problems.append(
                        f"slip {_n} contains gate-labelled board-only "
                        f"leg {leg_event_id(_leg)} "
                        f"({_v.get('gate_labels') or 'slip_eligible=false'})")
        _empty_status, _empty_evidence = empty_slip_check(sdata)
        if _empty_status == "FAIL":
            fail_problems.append("empty slips: " + _empty_evidence)
        elif _empty_status == "WARN":
            warn_problems.append("empty slips: " + _empty_evidence)
        _cov_status, _cov_evidence = fixture_coverage_check(
            sdata)
        if _cov_status == "FAIL":
            fail_problems.append(
                "fixture coverage: " + _cov_evidence)
        elif _cov_status == "WARN":
            warn_problems.append(
                "fixture coverage: " + _cov_evidence)
        st19, ev19 = val_status("R19")
        _proven_note = ("; " + "; ".join(_proven_empty)
                        if _proven_empty else "")
        if fail_problems:
            ev = "; ".join(fail_problems)
            if st19 != "PASS":
                ev += f"; R19: {ev19}"
            set_("slip-build", "FAIL", ev + _proven_note)
        elif st19 != "PASS":
            set_("slip-build", st19, ev19 + _proven_note)
        elif warn_problems:
            set_("slip-build", "WARN",
                 "; ".join(warn_problems) + _proven_note)
        else:
            rank_note = "ranked by " + ", ".join(
                f"{n}={k}" for n, k in rank_keys.items())
            set_("slip-build", "PASS",
                 f"{len(slip_legs)} slip(s), max {max(len(l) for l in slip_legs.values())} legs, "
                 f"one leg per match, {rank_note}; {_empty_note}; "
                 f"categories match the approved list"
                 + _proven_note)
    else:
        set_("slip-build", "N/A", "no slips file in this run folder")
    _pf_status, _pf_evidence = paired_feed_status(sdata, run)
    set_("paired-feed-recorded", _pf_status, _pf_evidence)

    booking_schema_ok = isinstance(booking, dict) and isinstance(booking.get("slips"), dict)
    if prebooking:
        _merge_status, _merge_evidence = \
            prebooking_slip_merge_status(
                vs, sdata, slips_error=s_err)
        set_("slip-merge", _merge_status, _merge_evidence)
    elif bk_err:
        for iid in ("slip-merge", "book-live", "book-buffer", "book-verify"):
            set_(iid, "FAIL", f"booking file is corrupt, cannot verify: {bk_err}")
    elif booking and not booking_schema_ok:
        for iid in ("slip-merge", "book-live", "book-buffer", "book-verify"):
            set_(iid, "FAIL", "booking file has no 'slips' dict (flat/legacy schema, e.g. booking_v5.json) — "
                 "the book items cannot be verified against it")
    elif s_err:
        set_("slip-merge", "FAIL", f"slips file is corrupt, cannot verify the merge: {s_err}")
    elif booking and slip_legs:
        bslips = booking.get("slips", {})
        mismatch = []
        notes = []
        changed = []
        for name, legs in slip_legs.items():
            want = {leg_event_id(x) for x in legs}
            if not want:
                # No selection qualified in this category: nothing to book.
                notes.append(f"{name}: 0 legs (no selection qualified)")
                continue
            # Category-stamped entries are authoritative (D-21
            # achieved-odds rename: key "1.83 odds", category
            # three_odds). A stale canonical placeholder can sit
            # beside the renamed entry (16 Dec 2026: "3 odds"
            # requested 0 beside "1.83 odds" requested 3);
            # resolving the placeholder first reported the slip
            # legs vs unmatched [] and masked the actual entry.
            # Judge the entry that attempted booking (largest
            # requested, then most legs accounted); the duplicate
            # is named and WARNs, never silently passed.
            _cat_matches = [v for v in bslips.values()
                            if isinstance(v, dict)
                            and v.get("category")
                            == slip_canonical(name)]
            if len(_cat_matches) > 1:
                notes.append(
                    f"{name}: {len(_cat_matches)} booking entries "
                    "share this category (stale placeholder beside "
                    "the renamed entry); judged on the entry that "
                    "attempted booking")
                changed.append(name)
            b = (max(_cat_matches,
                     key=lambda v: (v.get("requested") or 0,
                                    len(v.get("booked_legs") or [])
                                    + len(v.get("unmatched") or [])))
                 if _cat_matches else
                 # Legacy entries without a category stamp: the
                 # booking file keys by NORMALIZED name while
                 # slips.json uses DISPLAY names (NE23).
                 (bslips.get(name)
                  or bslips.get(slip_canonical(name))
                  or bslips.get(
                      SLIP_NORMALIZED_TO_DISPLAY.get(name, name))))
            if not b:
                mismatch.append(f"{name}: not in booking file")
                continue
            got = {x.get("eventId") for x in b.get("booked_legs", [])}
            dropped = {u.get("eventId") for u in b.get("unmatched", [])}
            # Stage-separated accounting (14 Dec audit): original-leg
            # drops, failed backfill attempts and gate removals are
            # different facts; conflating them broke the arithmetic.
            _unm = b.get("unmatched", []) or []
            _orig_drops = [u for u in _unm
                           if u.get("stage") in (None, "bind", "mint")]
            _bf_drops = [u for u in _unm
                         if u.get("stage") == "backfill"]
            _gate_drops = [u for u in _unm
                           if u.get("stage") == "post_backfill_gate"]
            # F-351: backfilled legs are booking-time additions,
            # recorded on the entry -- they are not foreign legs.
            backfill_ids = {
                (x.get("eventId") if isinstance(x, dict) else x)
                for x in b.get("backfill_added") or []}
            _foreign = got - want - backfill_ids
            _verdict_ids = {v.get("eventId") for v in vs
                            if isinstance(v, dict)
                            and v.get("verdict") == "SELECTION"}
            if _foreign and not _foreign <= _verdict_ids:
                mismatch.append(f"{name}: booking has legs not in the slips file: "
                                f"{sorted(_foreign - _verdict_ids)[:3]}")
            elif _foreign:
                notes.append(f"{name}: {len(_foreign)} booking-time "
                             "replacement leg(s) from verdict selections, "
                             "accounted")
                changed.append(name)
            elif not (want - got) <= dropped:
                # Post-booking slips rebuilds drift composition
                # (15 Dec final board); booking arithmetic itself
                # accounts requested = booked + unmatched, so drift
                # is disclosed WARN, unaccounted arithmetic FAILs.
                _req = b.get("requested") or 0
                if _req and _req + len(backfill_ids) == len(got) + len(_orig_drops) + len(_gate_drops):
                    notes.append(f"{name}: slips composition drifted "
                                 "since booking; booking arithmetic "
                                 "accounts requested legs")
                    changed.append(name)
                else:
                    mismatch.append(f"{name}: shortfall not accounted: slip legs "
                                    f"{sorted(want - got)[:3]} vs unmatched "
                                    f"{sorted(dropped)[:3]}")
            else:
                # Every slip is named, clean ones included (Match
                # result 10 was omitted on 14 Dec).
                notes.append(
                    f"{name}: {len(_orig_drops)} original drop(s), "
                    f"{len(_bf_drops)} failed backfill attempt(s), "
                    f"{len(backfill_ids)} backfilled, "
                    f"{len(_gate_drops)} gate removal(s) "
                    f"({len(got)}/{len(want)} booked)")
                if len(got) != len(want) or backfill_ids or dropped:
                    changed.append(name)
        if mismatch:
            set_("slip-merge", "FAIL", "; ".join(mismatch))
        elif changed:
            set_("slip-merge", "WARN",
                 f"booking rewrote {len(set(changed))} slip(s) "
                 f"({', '.join(dict.fromkeys(changed))}); "
                 "final composition is "
                 f"accounted per slip: " + "; ".join(notes))
        else:
            set_("slip-merge", "PASS",
                 "every slip booked exactly as built: "
                 + "; ".join(notes))
    else:
        set_("slip-merge", "PENDING", "no booking file yet — check after booking")

    if vs:
        # C1: slip-validate is a consumer of the verdict file as well as
        # of validate_board.py. Slice C item 4 (16 Dec 2026): every
        # validator failure is hard, R32 snapshot included; no check
        # is named cosmetic in advance, so none downgrades to WARN.
        # It FAILs on validator failure or HARD
        # verifier problems only; model-disagreement labels WARN with
        # counts and never withhold a labelled-but-passing board.
        if val_exit == 0 and val_complete and not verifier_problems and opt["verifier"]:
            if verifier_label_notes:
                set_("slip-validate", "WARN",
                     f"validate_board.py exit 0; "
                     + (verifier_note or "verifier ran")
                     + "; labels (non-blocking): "
                     + "; ".join(verifier_label_notes)
                     + "; " + (val_lines[-1] if val_lines else "no output"))
            else:
                set_("slip-validate", "PASS",
                     f"validate_board.py exit 0; " + (verifier_note or "verifier ran")
                     + "; " + (val_lines[-1] if val_lines else "no output"))
        elif val_exit == 0 and val_complete and not opt["verifier"]:
            set_("slip-validate", "PASS",
                 f"validate_board.py exit 0; verifier not wired (pre-C1 run); "
                 + (val_lines[-1] if val_lines else "no output"))
        elif val_exit is not None:
            problems = []
            if val_exit != 0 or not val_complete:
                # Name the failing rules and their counts. The final
                # RESULT line alone hid every root cause on the
                # 31 Dec 2026 withheld board, so the withheld page
                # could not say what to fix.
                rule_counts = {}
                for ln in val_lines:
                    m = re.match(r"\s*FAIL (R\d+)\b", ln)
                    if m:
                        rule_counts[m.group(1)] = \
                            rule_counts.get(m.group(1), 0) + 1
                rules_note = ("; failing rules: " + ", ".join(
                    f"{rule} x{rule_counts[rule]}"
                    for rule in sorted(rule_counts,
                                       key=lambda r: int(r[1:])) )
                    if rule_counts else "")
                problems.append(f"validate_board.py exit {val_exit}; "
                                + (val_lines[-1] if val_lines else "not run")
                                + rules_note
                                + (f"; stderr: {val_stderr[:200]}" if val_stderr else ""))
            problems.extend(verifier_problems)
            set_("slip-validate", "FAIL", "; ".join(problems)[:400])
        else:
            set_("slip-validate", "FAIL", "validate_board.py did not run")
    elif verdicts_exists:
        # Finding 5: present but no verdicts — the board cannot be validated.
        set_("slip-validate", "FAIL",
             "verdicts file is present but yields no verdicts (wrong shape or empty) — "
             "the board cannot be validated")
    else:
        set_("slip-validate", "N/A", "no verdicts file in this run folder")

    if bk_err:
        pass  # book items already set to FAIL above
    elif booking and not booking_schema_ok:
        pass  # book items already set to FAIL above (flat/legacy schema)
    elif booking:
        unmatched = []
        fallbacks = []
        for name, b in (booking.get("slips", {}) or {}).items():
            unmatched += [(name, u) for u in b.get("unmatched", [])]
            fallbacks += [(name, f) for f in b.get("fallbacks", [])]
        bad_reasons = [u for _, u in unmatched if not drop_reason_allowed(u.get("reason"))]
        # F-351: book-live counts reconcile -- unique tuples /
        # instances / fixtures, checked against the booking file's
        # own drop_summary when the booker recorded one.
        _uniq, _inst, _fix = drop_counts(unmatched)
        _summary = booking.get("drop_summary") or {}
        _reconcile_fail = None
        if _summary and _summary.get("instances") != _inst:
            _reconcile_fail = (
                f"drop counts do not reconcile: booking drop_summary "
                f"says {_summary.get('instances')} instance(s), "
                f"unmatched records {_inst}")
        _booked_inst = sum(
            (b.get("booked") or 0)
            for b in (booking.get("slips", {}) or {}).values()
            if isinstance(b, dict))
        _bind_drops = []
        for _name, _b in (booking.get("slips", {}) or {}).items():
            if not isinstance(_b, dict):
                continue
            _counted = {leg_event_id(_l) for _l in
                        slip_legs_for(slip_legs, _name)}
            _counted |= {leg_event_id(_l) for _l in
                         slip_legs_for(slip_legs,
                                       _b.get("category") or "")}
            _counted |= {_x.get("eventId")
                         for _x in _b.get("backfill_added") or []
                         if isinstance(_x, dict)}
            _bind_drops += counted_bind_drops(
                _b.get("unmatched") or [], _counted)
        _bind_inst = len(_bind_drops)
        _exempt_inst = sum(1 for _u in _bind_drops
                           if drop_evidence_exempt(_u))
        _drop_status = drop_rate_status(_bind_inst, _booked_inst,
                                        exempt=_exempt_inst)
        _rate_note = drop_rate_note(_bind_inst, _booked_inst,
                                    exempt=_exempt_inst)
        set_("book-live",
             "FAIL" if (bad_reasons or _reconcile_fail
                        or _drop_status == "FAIL") else
             ("WARN" if unmatched else "PASS"),
             (_reconcile_fail + "; " if _reconcile_fail else "")
             + (f"{_inst} leg instance(s) dropped ({_uniq} unique "
                f"tuple(s) / {_fix} fixture(s); {len(fallbacks)} "
                f"market-id fallbacks used){_rate_note}"
                if unmatched else
                f"0 legs dropped; {len(fallbacks)} market-id fallbacks used"))
        set_("book-buffer", "PASS" if not bad_reasons else "FAIL",
             "all drops have an allowed reason (kickoff_too_close / kickoff_unknown / "
             "fetch_failed:* / already_started:* / bind_error:* / BOOK_AS_NOT_OFFERED)"
             if not bad_reasons and unmatched
             else ("no drops" if not unmatched else f"unexplained drop reasons: {bad_reasons[:3]}"))
        # totals + codes + triple comparison
        problems = []
        count_mismatches = []  # requested != booked, recomputed
        triple_skipped = False
        # Finding 6: bound marketId/specifier were only recorded from the
        # fix round (1 Dec 2026). A booking file dated 1 Dec 2026 or
        # earlier predates them, so the C9 triple check is skipped for it
        # with a note. A later file whose legs record no bound ids FAILs
        # book-verify — the booked legs cannot be verified against the
        # slip legs, and a silent skip would let an unverified booking
        # pass. A file with no date cannot be proven pre-fix: fail closed.
        booking_date = booking.get("date") if isinstance(booking, dict) else None
        prefixed = isinstance(booking_date, str) and booking_date <= "2026-12-01"
        if s_err:
            problems.append(f"slips file is corrupt, the booked legs cannot be verified against it: {s_err}")
        if cd_err:
            problems.append(f"codes.json is corrupt, cannot verify: {cd_err}")
        codes_list = codes.get("slips", []) if isinstance(codes, dict) else []
        # Key the codes map by canonical (normalized) slip name so both
        # codes.json shapes resolve against the booking file's normalized
        # keys: the "slips" list (morning shape, one entry per slip) and
        # the display-keyed "codes" dict (regen shape, no "slips" list).
        # Entries in the "codes" dict that map to no known slip are other
        # deliveries' codes carried in the same file (early-pass codes);
        # they are not orphans of this board and are skipped here. An
        # empty-string code means "no code for this slip" and is skipped
        # too, so it cannot read as a codes.json/booking mismatch (""
        # vs None) for a slip that genuinely has no code.
        # D-21: resolve codes.json keys to internal names through
        # slips.json's own display -> category map first — a renamed
        # slip's key ("99.59 odds") is not in the config display map,
        # so slip_canonical alone would pass it through unchanged and
        # the slip would false-mismatch as "no codes.json entry".
        # The config map is the fallback for boards whose slips.json
        # carries no "category" (pre-D-21 files).
        disp_to_cat = {}
        if isinstance(sdata, dict) and isinstance(sdata.get("slips"), list):
            for s in sdata["slips"]:
                if (isinstance(s, dict) and s.get("name")
                        and s.get("category")):
                    disp_to_cat[s["name"]] = s["category"]
        code_by_cat = {}
        for c in codes_list:
            if isinstance(c, dict) and c.get("category") is not None:
                # D-21: a codes.json slips[] entry's "category" is
                # the internal name from this change on; pre-D-21
                # entries carry the display name there, which
                # slip_canonical still resolves.
                code_by_cat.setdefault(
                    slip_product_category(
                        c.get("display_name") or c.get("category"), c), c)
        codes_dict = codes.get("codes", {}) if isinstance(codes, dict) else {}
        map_claims = []
        if isinstance(codes_dict, dict):
            for disp, value in codes_dict.items():
                canon = slip_product_category(
                    disp, {"category": disp_to_cat.get(disp)})
                def _flatten(item):
                    if isinstance(item, (list, tuple)):
                        leaves = []
                        for child in item:
                            leaves.extend(_flatten(child))
                        return leaves
                    return [item]

                for value in _flatten(value):
                    if isinstance(value, dict):
                        status = str(value.get("status") or "").strip().lower()
                        if status in ("cancelled", "canceled", "superseded"):
                            continue
                        code_value = value.get("code")
                        entry = dict(value, category=canon,
                                     display_name=disp, code=code_value)
                        if status == "alias" or value.get("code_claim") is False:
                            code_by_cat.setdefault(canon, entry)
                            for part in code_parts(code_value):
                                map_claims.append((disp, canon, part, entry))
                            continue
                        value = code_value
                    for part in code_parts(value):
                        map_claims.append((disp, canon, part, None))
                        if canon in SLIP_NORMALIZED_TO_DISPLAY or \
                                canon.startswith("singles_basket"):
                            code_by_cat.setdefault(
                                canon, {"category": canon, "code": part})
        # Reconcile every map and slips claim against the booking
        # owner. A sole wrong category claim, a plain numbered
        # alias claim and a stale joined aggregate are second
        # category claims across surfaces, even when each surface
        # looks clean alone. The joined aggregate is lawful only
        # as the sole basket presentation of canonical numbered
        # singles. Early pass codes with no booking owner stand.
        booking_claims_by_code = {}
        booking_aliases_by_code = {}
        for _name, _entry in (booking.get("slips", {}) or {}).items():
            if not isinstance(_entry, dict) or not _entry.get("code"):
                continue
            _category = slip_product_category(_name, _entry)
            for _part in code_parts(_entry["code"]):
                _code = _part.strip().upper()
                if _entry.get("code_claim") is False or _entry.get("alias_of"):
                    booking_aliases_by_code.setdefault(_code, {})[
                        _category] = _entry
                else:
                    booking_claims_by_code.setdefault(_code, set()).add(
                        _category)
        booking_owner_by_code = {
            code: next(iter(categories))
            for code, categories in booking_claims_by_code.items()
            if len(categories) == 1}
        booked_codes_by_category = {}
        for _code, _categories in booking_claims_by_code.items():
            for _category in _categories:
                booked_codes_by_category.setdefault(
                    _category, set()).add(_code)
        for _code, _aliases in booking_aliases_by_code.items():
            for _category in _aliases:
                booked_codes_by_category.setdefault(
                    _category, set()).add(_code)
        _numbered_booked_codes = set()
        for _category, _codes in booked_codes_by_category.items():
            if _category.startswith("singles_basket_"):
                _numbered_booked_codes.update(_codes)
        if _numbered_booked_codes:
            booked_codes_by_category["singles_basket"] = (
                _numbered_booked_codes)
        numbered_map_codes = {
            str(code).strip().upper()
            for _disp, category, code, _value in map_claims
            if category.startswith("singles_basket_") and code}
        for disp, category, code, value in map_claims:
            if not code:
                continue
            code_key = str(code).strip().upper()
            booked_codes = booked_codes_by_category.get(category)
            if booked_codes is not None and code_key not in booked_codes:
                problems.append(
                    f"codes map claim {category} carries code {code}, "
                    f"not its booked code "
                    f"{', '.join(sorted(booked_codes))}; a stale or "
                    f"extra code for a booked category is a second "
                    f"claim")
                continue
            owner = booking_owner_by_code.get(code_key)
            if owner is None:
                continue
            aliases = booking_aliases_by_code.get(code_key, {})
            if value is not None and (
                    str(value.get("status") or "").strip().lower()
                    == "alias" or value.get("code_claim") is False):
                if value.get("code_claim") is True:
                    problems.append(
                        f"codes map alias {category} carries "
                        f"code_claim true; an alias disclosure is "
                        f"not a category claim")
                disclosure = str(
                    value.get("alias_disclosure") or "").lower()
                alias_fields = [
                    slip_product_category(value.get(field), {})
                    for field in ("alias_of", "canonical_category")
                    if value.get(field)]
                if (category not in aliases
                        or value.get("code_claim") is not False
                        or not isinstance(
                            value.get("alias_disclosure"), str)
                        or not (
                            value.get("status") in (None, "")
                            or (isinstance(value.get("status"), str)
                                and value.get("status").strip().lower()
                                == "alias"))
                        or not alias_fields
                        or any(field != owner for field in alias_fields)
                        or code_key.lower() not in disclosure
                        or "not a separate category claim"
                        not in disclosure):
                    problems.append(
                        f"codes map alias {category} for code {code} "
                        f"does not match a proven booking alias "
                        f"disclosure")
                continue
            lawful_aggregate = (
                category == "singles_basket"
                and owner.startswith("singles_basket_")
                and code_key not in numbered_map_codes)
            if category != owner and not lawful_aggregate:
                problems.append(
                    f"codes map claim {category} for code {code} is "
                    f"not the canonical booking category {owner}; "
                    f"never two category claims on one code")
        for _entry in codes_list:
            if not isinstance(_entry, dict) or not _entry.get("code"):
                continue
            _category = slip_product_category(
                _entry.get("display_name") or _entry.get("category"),
                _entry)
            _parts = code_parts(_entry.get("code"))
            for _part in _parts:
                _code = _part.strip().upper()
                _booked_codes = booked_codes_by_category.get(_category)
                if _booked_codes is not None and \
                        _code not in _booked_codes:
                    problems.append(
                        f"codes slips claim {_category} carries code "
                        f"{_part}, not its booked code "
                        f"{', '.join(sorted(_booked_codes))}; a stale "
                        f"or extra code for a booked category is a "
                        f"second claim")
                    continue
                _owner = booking_owner_by_code.get(_code)
                if _owner is None:
                    continue
                _aliases = booking_aliases_by_code.get(_code, {})
                if _entry.get("code_claim") is False or \
                        str(_entry.get("status") or "").strip().lower() \
                        == "alias":
                    if _entry.get("code_claim") is True:
                        problems.append(
                            f"codes slips alias {_category} carries "
                            f"code_claim true; an alias disclosure "
                            f"is not a category claim")
                    _disclosure = str(
                        _entry.get("alias_disclosure") or "").lower()
                    _alias_fields = [
                        slip_product_category(_entry.get(field), {})
                        for field in ("alias_of", "canonical_category")
                        if _entry.get(field)]
                    if (_category not in _aliases
                            or _entry.get("code_claim") is not False
                            or not isinstance(
                                _entry.get("alias_disclosure"), str)
                            or not (
                                _entry.get("status") in (None, "")
                                or (isinstance(
                                        _entry.get("status"), str)
                                    and _entry.get(
                                        "status").strip().lower()
                                    == "alias"))
                            or not _alias_fields
                            or any(field != _owner
                                   for field in _alias_fields)
                            or _part.lower() not in _disclosure
                            or "not a separate category claim"
                            not in _disclosure):
                        problems.append(
                            f"codes slips alias {_category} for code "
                            f"{_part} does not match a proven "
                            f"booking alias disclosure")
                elif _category != _owner and not (
                        _category == "singles_basket"
                        and _owner.startswith("singles_basket_")):
                    problems.append(
                        f"codes slips claim {_category} for code "
                        f"{_part} is not the canonical booking "
                        f"category {_owner}; never two category "
                        f"claims on one code")
        code_to_cats = {}
        for cat, c in code_by_cat.items():
            if isinstance(c, dict):
                for part in code_parts(c.get("code")):
                    code_to_cats.setdefault(
                        part.strip().upper(), set()).add(cat)
        for code, cats in sorted(code_to_cats.items()):
            if len(cats) <= 1:
                continue
            booking_rows = []
            for _n, _b in (booking.get("slips", {}) or {}).items():
                if not isinstance(_b, dict) or code not in {
                        part.strip().upper()
                        for part in code_parts(_b.get("code"))}:
                    continue
                _cat = slip_product_category(_n, _b)
                _leg_set = frozenset(
                    (l.get("eventId"),
                     str(l.get("bound_market")
                         or l.get("bound_market_id") or ""),
                     str(l.get("bound_specifier") or ""),
                     str(l.get("bound_outcome") or ""))
                    for l in _b.get("booked_legs", [])
                    if isinstance(l, dict))
                booking_rows.append((_cat, _n, _b, _leg_set))
            claims = [row for row in booking_rows
                      if row[2].get("code_claim") is not False
                      and not row[2].get("alias_of")]
            aliases = [row for row in booking_rows
                       if row[2].get("code_claim") is False
                       or row[2].get("alias_of")]
            claim_categories = {row[0] for row in claims}
            valid_alias = bool(
                booking_rows and len(claim_categories) == 1 and aliases
                and len({row[3] for row in booking_rows}) == 1
                and booking_rows[0][3])
            if valid_alias:
                canonical_cat, _canonical_name, canonical, _set = claims[0]
                declared = {
                    slip_product_category(value, {})
                    for _cat, _name, _entry, _set in claims
                    for value in _entry.get("alias_categories") or []}
                for alias_cat, _alias_name, alias, _alias_set in aliases:
                    codes_entry = code_by_cat.get(alias_cat) or {}
                    disclosure = str(alias.get("alias_disclosure") or "")
                    codes_disclosure = str(
                        codes_entry.get("alias_disclosure") or "")
                    if (slip_product_category(alias.get("alias_of"), {})
                            != canonical_cat
                            or slip_product_category(
                                alias.get("canonical_category"), {})
                            != canonical_cat
                            or alias.get("code_claim") is not False
                            or alias_cat not in declared
                            or code.lower() not in disclosure.lower()
                            or "not a separate category claim"
                            not in disclosure.lower()
                            or codes_entry.get("code_claim") is not False
                            or slip_product_category(
                                codes_entry.get("alias_of"), {})
                            != canonical_cat
                            or code.lower()
                            not in codes_disclosure.lower()
                            or "not a separate category claim"
                            not in codes_disclosure.lower()):
                        valid_alias = False
            if not valid_alias:
                problems.append(
                    f"code {code} serves two products in codes.json: "
                    f"{sorted(cats)}; never two category claims on "
                    f"one code, keep one canonical category plus "
                    f"alias disclosure or build a distinct lawful "
                    f"leg set")
        booking_names = set(booking.get("slips", {}).keys())
        booking_names_canon = {slip_canonical(n) for n in booking_names}
        booking_names_canon |= {
            v.get("category") for v in booking.get("slips", {}).values()
            if isinstance(v, dict) and v.get("category")}
        for _bn, _bv in (booking.get("slips", {}) or {}).items():
            if isinstance(_bv, dict):
                booking_names_canon.add(
                    slip_product_category(_bn, _bv))
        for c in codes_list:
            if isinstance(c, dict) and slip_product_category(
                    c.get("display_name") or c.get("category"), c) \
                    not in booking_names_canon:
                problems.append(f"codes.json has {c.get('category')} with no matching booking slip (orphan code)")
        superseded = set()
        sup = booking.get("supersedes") or ""
        if isinstance(sup, str):
            superseded = set(re.findall(r"\b[A-Z0-9]{6}\b", sup))
        delivered_codes = {
            part.strip().upper()
            for c in code_by_cat.values() if isinstance(c, dict)
            for part in code_parts(c.get("code"))}
        bad_sup = delivered_codes & {
            str(code).strip().upper() for code in superseded}
        if bad_sup:
            problems.append(f"superseded code(s) delivered: {sorted(bad_sup)}")
        for name, b in (booking.get("slips", {}) or {}).items():
            # F-245: a faithful drop — booked 0 with the whole shortfall
            # accounted in unmatched under allowed reasons and no code —
            # carries no code by rule (a code with zero legs is never
            # created), so the missing code / codes.json entry is the
            # correct record, not a verification failure.
            _f_req = b.get("requested") or 0
            _f_bkd = b.get("booked") or 0
            _f_unm = b.get("unmatched") or []
            # F-362: candidate drops balance neither requested nor
            # backfill_added; counted_ids separates a mint drop of
            # a counted leg from a mint-dropped candidate.
            _counted_ids = {leg_event_id(l)
                            for l in slip_legs_for(slip_legs, name)}
            # Achieved-odds rename: the booking key is the achieved
            # name, the entry category is the config key (D-21).
            _counted_ids |= {leg_event_id(l) for l in
                             slip_legs_for(slip_legs,
                                           b.get("category") or "")}
            _counted_ids |= {
                x.get("eventId") for x in b.get("backfill_added") or []
                if isinstance(x, dict)}
            _cand_recorded, _cand_derived = \
                backfill_candidates_dropped(b, _counted_ids)
            _cand_n = (_cand_recorded if _cand_recorded is not None
                       else _cand_derived)
            if (b.get("category") or "") == "singles_basket":
                _original_n = _f_req
            else:
                _original_n = max(
                    len(slip_legs_for(slip_legs, name)),
                    len(slip_legs_for(
                        slip_legs, b.get("category") or "")))
                # slips.json can be regenerated after booking by
                # a report rebuild, so its leg count may no
                # longer be the booking basis. The booker
                # recorded the attempted original count as
                # requested at bind time. Reconcile on that
                # recorded basis only when it accounts for
                # every leg and the regenerated file does not.
                _req_n = b.get("requested") or 0
                if _req_n != _original_n and \
                        booking_accounting_problem(
                            name, b, _original_n, _cand_n) and \
                        not booking_accounting_problem(
                            name, b, _req_n, _cand_n):
                    _original_n = _req_n
            faithful_drop = (_f_bkd == 0
                             and _original_n
                             + len(b.get("backfill_added") or [])
                             + _cand_n - _f_bkd == len(_f_unm)
                             and all(drop_reason_allowed((u or {}).get("reason"))
                                     for u in _f_unm)
                             and not b.get("code")
                             and b.get("totalOdds") is None)
            # F-261 (10 Dec 2026): an error on a faithful drop is the
            # REASON for the drop, recorded loudly — nothing is claimed
            # booked, so there is nothing unverified to catch. A slip
            # with a code, booked legs, or an unaccounted shortfall
            # still fails on its error (faithful_drop is False there).
            if b.get("error") and not faithful_drop:
                problems.append(f"{name}: booking error recorded: {b.get('error')}")
            if not b.get("code") and not faithful_drop:
                problems.append(f"{name}: no booking code (code is None)")
            if b.get("totalOdds") is None and b.get("booked"):
                problems.append(f"{name}: totalOdds is None for a booked slip")
            try:
                prod = 1.0
                for l in b.get("booked_legs", []):
                    prod *= float(l.get("bound_odds", 1))
                if b.get("totalOdds") is not None and abs(round(prod, 2) - float(b["totalOdds"])) > 0.02:
                    problems.append(f"{name}: recomputed {round(prod, 2)} != recorded {b['totalOdds']}")
            except (TypeError, ValueError):
                problems.append(f"{name}: cannot recompute the total (bad bound_odds)")
            if b.get("ticket_legs") is not None and b.get("ticket_legs") != b.get("booked"):
                problems.append(f"{name}: ticket legs {b.get('ticket_legs')} != booked {b.get('booked')}")
            requested = b.get("requested") or 0
            booked = b.get("booked") or 0
            if requested != booked:
                count_mismatches.append(
                    f"{name} {requested}->{booked}")
            if booked > requested:
                problems.append(
                    f"{name}: over-filled {booked} booked vs "
                    f"{requested} requested (post-backfill gate "
                    f"breach)")
            _gate_problem = post_backfill_gate_problem(name, b)
            if _gate_problem:
                problems.append(_gate_problem)
            # Slice 3 recompute on the BOOKED legs themselves, so a
            # gate record that lies (or a booking made ungated)
            # still FAILs book-verify: family 35, handicap 35, band
            # ceilings, and a shortfall note on every short ship.
            try:
                import slip_gate as _sg
                _cfg_path = os.path.join(HERE, "slips_config.json")
                _cfg = json.load(open(_cfg_path)) \
                    if os.path.exists(_cfg_path) else None
                _cat_g = b.get("category") or slip_canonical(name)
                _fam_by_id = {}
                for _src in (slip_legs_for(slip_legs, name),
                             slip_legs_for(slip_legs, _cat_g),
                             b.get("backfill_added") or []):
                    for _l in _src or []:
                        if isinstance(_l, dict) and _l.get("eventId"):
                            _fam_by_id[_l["eventId"]] = \
                                _l.get("market_family")
                _booked = []
                for _bl in b.get("booked_legs", []):
                    _booked.append({
                        "eventId": _bl.get("eventId"),
                        "market": _bl.get("bound_market"),
                        "outcome": _bl.get("bound_outcome"),
                        "market_family": _bl.get("market_family")
                        or _fam_by_id.get(_bl.get("eventId")),
                        "specifier": _bl.get("bound_specifier"),
                        "home": _bl.get("home"),
                        "away": _bl.get("away"),
                        "sourced_from": _bl.get("sourced_from"),
                        "gate_labels": _bl.get("gate_labels") or [],
                        "odds": _bl.get("bound_odds")})
                if _booked:
                    _rec = _sg.validate_post_backfill(
                        _cat_g, _booked, requested, _cfg)
                    for _v in _rec["violations"]:
                        if _v.startswith(("family cap", "handicap cap",
                                          "band ceiling")):
                            problems.append(
                                f"{name}: booked composition {_v}")
                    _gate = b.get("post_backfill_gate")
                    if booked < requested and not (
                            b.get("shortfall")
                            or (isinstance(_gate, dict)
                                and _gate.get("shortfall"))):
                        problems.append(
                            f"{name}: ships {booked}/{requested} legs "
                            "with no shortfall note")
            except Exception as _e:  # gate absent: fail closed
                problems.append(
                    f"{name}: slip_gate recompute failed ({_e}); "
                    "booked composition unverified")
            # Definition recomputed from booked legs. Tier 1 is
            # Over 1.5 only in Three Odds and Enhanced alike.
            # A source stamp never widens the definition.
            _cat0 = b.get("category") or slip_canonical(name)
            if _cat0 in ("three_odds", "three_odds_enhanced"):
                for _bl in b.get("booked_legs", []):
                    _tier1 = (
                        _bl.get("bound_market") == "Over/Under"
                        and _bl.get("bound_outcome") == "Over 1.5")
                    if not _tier1:
                        problems.append(
                            f"{name}: booked leg "
                            f"{_bl.get('bound_market')} "
                            f"{_bl.get('bound_outcome')!r} breaks the "
                            f"Over-1.5-only Tier 1 definition")
            unmatched_n = len(b.get("unmatched", []))
            _added_n = len(b.get("backfill_added") or [])
            if (_cand_recorded is not None
                    and _cand_recorded != _cand_derived):
                problems.append(
                    f"{name}: backfill_candidates_dropped "
                    f"{_cand_recorded} != {_cand_derived} candidate "
                    f"drop(s) recorded in unmatched")
            _acct = booking_accounting_problem(
                name, b, _original_n, _cand_n)
            if _acct:
                problems.append(_acct)
            _cat = slip_product_category(name, b)
            c = code_by_cat.get(_cat)
            if c and {part.strip().upper()
                      for part in code_parts(b.get("code"))} - {
                    part.strip().upper()
                    for part in code_parts(c.get("code"))}:
                problems.append(f"{name}: codes.json {c.get('code')} != booking {b.get('code')}")
            if _cat not in code_by_cat and not faithful_drop:
                problems.append(f"{name}: booked slip has no codes.json entry")
            evs = {l.get("eventId") for l in b.get("booked_legs", [])}
            if len(evs) != len(b.get("booked_legs", [])):
                problems.append(f"{name}: duplicate events in booked legs")
            slip_by_id = {leg_event_id(l): l for l in slip_legs_for(slip_legs, name)}
            for _bl in b.get("backfill_added") or []:
                if isinstance(_bl, dict) and _bl.get("eventId"):
                    slip_by_id.setdefault(_bl["eventId"], _bl)
            missing_ids = []
            for bl in b.get("booked_legs", []):
                if bl.get("bound_market_id") is None and bl.get("bound_specifier") is None:
                    if prefixed:
                        triple_skipped = True
                        continue
                    missing_ids.append(bl.get("eventId"))
                    continue
                sl_leg = slip_by_id.get(bl.get("eventId"))
                if not sl_leg or isinstance(sl_leg, str):
                    continue
                if not bound_triple_matches(bl, sl_leg):
                    # bound_triple_matches judges market name +
                    # specifier + outcome; market_id is not identity
                    # (Oracle rule), so name the triple that failed.
                    problems.append(f"{name}: booked leg {bl.get('eventId')} bound "
                                    f"market/specifier/outcome triple "
                                    f"differs from the slip leg")
                bo, so = str(bl.get("bound_outcome") or ""), str(sl_leg.get("outcome") or "")
                if bo != so and not (bo.startswith(so + " ") or bo.startswith(so + " (")):
                    problems.append(f"{name}: booked leg {bl.get('eventId')} outcome {bo!r} "
                                    f"!= slip outcome {so!r}")
            if missing_ids:
                problems.append(f"{name}: {len(missing_ids)} booked leg(s) record no bound "
                                f"marketId/specifier (e.g. {missing_ids[:3]}) — the C9 triple "
                                f"check cannot be performed; post-fix booking files must "
                                f"record bound ids")
        # Defensible overlap cap recomputed on exact booked
        # selections, denominator = Defensible requested count.
        _by_cat = {}
        for _n, _b in (booking.get("slips", {}) or {}).items():
            _c = _b.get("category") or slip_canonical(_n)
            _by_cat[_c] = _b
        _def = _by_cat.get("value_picks") or _by_cat.get("defensible_10")
        if _def and _def.get("booked_legs"):
            def _exact(_l):
                return (_l.get("eventId"),
                        str(_l.get("bound_market_id") or ""),
                        str(_l.get("bound_specifier") or ""),
                        str(_l.get("bound_outcome") or ""))
            _def_keys = {_exact(_l) for _l in _def["booked_legs"]}
            _denom = _def.get("requested") or len(_def_keys)
            for _c, _b in sorted(_by_cat.items()):
                if _c in ("value_picks", "defensible_10") or not _b.get("booked_legs"):
                    continue
                _shared = len(_def_keys & {
                    _exact(_l) for _l in _b["booked_legs"]})
                if _denom and _shared / _denom > 0.70:
                    # Overlap is report only since Peter
                    # discarded the overlap cap as a fence on
                    # 24 Dec 2026. The count prints in the
                    # overlap report and fails nothing here.
                    pass
        # Post booking completeness: the same coverage floor
        # the release gate applied before booking, judged on
        # the fixtures that actually booked. A collapse here
        # fails book-verify, so delivery withholds instead of
        # shipping nine games as a warning (23 Dec 2026).
        _cov_status, _cov_evidence = booked_coverage_check(
            vs, booking)
        if _cov_status == "FAIL":
            problems.append(_cov_evidence)
        coded = sum(1 for b in booking.get("slips", {}).values() if b.get("code"))
        total_slips = len(booking.get("slips", {}))
        if problems:
            set_("book-verify", "FAIL", "; ".join(problems))
        elif count_mismatches:
            # Wording recomputed (14 Dec audit): PASS claimed
            # "requested = booked" while 5/9 slips differed.
            note = (f"coded {coded}/{total_slips}; totals recompute; "
                    f"codes match; no superseded code delivered; "
                    f"but requested != booked on "
                    f"{len(count_mismatches)} slip(s): "
                    f"{', '.join(count_mismatches)}")
            if triple_skipped:
                note += "; triple check skipped: booking file predates bound-marketId recording"
            set_("book-verify", "WARN", note)
        else:
            note = (f"coded {coded}/{total_slips}; totals recompute; requested = booked on every slip; codes match; "
                    f"no superseded code delivered")
            if triple_skipped:
                note += "; triple check skipped: booking file predates bound-marketId recording"
            set_("book-verify", "PASS", note)
    else:
        for iid in ("book-live", "book-buffer", "book-verify"):
            set_(iid, "PENDING", "no booking file yet — check after booking")

    # --- D. Report & delivery ---
    rep = p(opt["report"])
    if rep and os.path.exists(rep):
        html_text = open(rep, encoding="utf-8", errors="ignore").read()
        n_cards = report_fixture_card_count(html_text)
        n_sel_badges = html_text.count("class='badge pick'")
        n_nobet_badges = html_text.count("class='badge nobet'")
        n_sel = sum(1 for x in vs if x.get("verdict") == "SELECTION")
        n_nobet = sum(1 for x in vs if x.get("verdict") == "NO_BET")
        rep_problems = []
        if vs and n_cards != len(vs):
            rep_problems.append(f"report lists {n_cards} fixture cards but the board has {len(vs)} verdicts")
        if vs and n_sel_badges != n_sel:
            rep_problems.append(f"report shows {n_sel_badges} Selection badges but the board has {n_sel} selections")
        if vs and n_nobet_badges != n_nobet:
            rep_problems.append(f"report shows {n_nobet_badges} No-bet badges but the board has {n_nobet} no-bets")
        # F-333: honesty/eligibility section + every booked code must
        # be in the rendered report (render-after-booking). The 11 Dec
        # fresh report missed both and no checklist item noticed.
        if "Board honesty, eligibility and coverage" not in html_text:
            rep_problems.append("report is missing the 'Board honesty, "
                                "eligibility and coverage' section")
        _booked_codes = [
            entry.get("code") for entry in
            ((booking or {}).get("slips") or {}).values()
            if isinstance(entry, dict) and entry.get("code")
            and entry.get("verified") is not False]
        if _booked_codes and "Support composition:" not in html_text:
            rep_problems.append(
                "report built after booking is missing the plain "
                "support composition line")
        for _code in _booked_codes:
            if ("shareCode=%s" % _code) not in html_text:
                rep_problems.append(
                    "booked code %s has no SportyBet load link "
                    "in report" % _code)
        _codes_path = p(opt.get("codes"))
        rep_warns = []
        # The pre-booking report carries no codes for this
        # board yet, so stale codes from an earlier board
        # must never fail or pass the report item here.
        if not prebooking and _codes_path \
                and os.path.exists(_codes_path):
            try:
                _codes_doc = json.load(open(_codes_path,
                                            encoding="utf-8"))
                _codes = _codes_doc.get("codes") or {}
                _superseded = _codes_doc.get("superseded_codes") or {}
            except Exception:
                _codes, _superseded = {}, {}
            for _name, _code in sorted(_codes.items()):
                if _code and _code not in html_text:
                    # Rebook after report render (17 Dec 2026): the
                    # report honestly predates the revised code.
                    # When codes.json records the supersede and the
                    # old code is in the report, this is disclosed
                    # drift, WARN, not a broken report. No record
                    # still FAILs.
                    if _superseded.get(_name) and _superseded[_name] in html_text:
                        rep_warns.append(
                            f"revised code {_code} ({_name}) absent "
                            f"from report; report carries superseded "
                            f"{_superseded[_name]}, revised code "
                            f"delivered separately")
                    else:
                        rep_problems.append(
                            f"booked code {_code} ({_name}) absent "
                            f"from report")
        if rep_problems:
            set_("rep-build", "FAIL", "; ".join(rep_problems))
        elif rep_warns:
            set_("rep-build", "WARN", "; ".join(rep_warns))
        else:
            set_("rep-build", "PASS", f"report.html present ({os.path.getsize(rep) / 1024 / 1024:.1f} MB); "
                 f"{n_cards} fixture cards = {len(vs)} verdicts; Selection/No-bet badges match the tally")
    else:
        set_("rep-build", "N/A", "no report.html for this run (re-run / booking-only board); the checklist section ships in the next full report")
    # --- C2. Post-booking quality (Peter user-eye QA, 23 Dec
    # 2026): pre-booking gates passed 15 unique slip fixtures,
    # booking drops left 9 unique booked fixtures, 13 of 27
    # categories empty, Long 50 one leg at 1.31, Bold 20 under a
    # stale achieved name, and internal notes printed as long
    # visible report text. Judge the booked and rendered result
    # here, after booking and before delivery. A FAIL is hard:
    # correct the board or withhold it, never pad a slip.
    if bk_err or s_err:
        set_("postbook-quality", "FAIL",
             "cannot judge booked quality: %s"
             % (bk_err or s_err))
    elif not booking:
        set_("postbook-quality", "PENDING",
             "no booking file yet, check after booking")
    else:
        _postbook_html = html_text if rep and os.path.exists(rep) else ""
        _postbook = postbooking_quality.assess_postbooking(
            sdata, booking, vs, _postbook_html)
        _metrics = _postbook["metrics"]
        _evidence = (
            "%d unique booked fixture(s) from %d eligible "
            "selection(s); %d of %d categories empty after "
            "booking; %d coded booking entr%s"
            % (_metrics["unique_booked"],
               _metrics["eligible_selections"],
               _metrics["empty_categories"],
               _metrics["categories"],
               _metrics["coded_entries"],
               "y" if _metrics["coded_entries"] == 1 else "ies"))
        if _postbook["failures"]:
            set_("postbook-quality", "FAIL",
                 _evidence + "; " + "; ".join(_postbook["failures"]),
                 {"postbooking_quality": _postbook})
        elif _postbook["warnings"]:
            set_("postbook-quality", "WARN",
                 _evidence + "; " + "; ".join(_postbook["warnings"]),
                 {"postbooking_quality": _postbook})
        else:
            set_("postbook-quality", "PASS", _evidence,
                 {"postbooking_quality": _postbook})

    # --- D. Report & delivery, step 9B: the all-fixtures file ---
    # (fixtures plan §6; pipeline step 9B, Peter 2 Dec 2026). The file
    # must never block the board, so this item is NON-blocking in the
    # template: a missing file or a failing verifier check FAILs the
    # item — visible in the checklist summary, and the fixtures file is
    # sent as WITHHELD naming the failing check — but the failure never
    # stops the run (a FAIL on a non-blocking item exits 0 in --final
    # mode too, exactly like a WARN on blocking book-live, which
    # legitimately WARNs on dropped legs).
    # verify_fixtures_file.py check 9 (determinism) is proven by the
    # builder's proof manifest (F-337: input/builder/output hashes, no
    # second build -- that rebuild OOM-killed 12 Dec). 9/9 required.
    fx_date = run_date_for(run)
    fx_expected = "all_fixtures_%s.html" % fx_date
    fx_candidates = sorted(f for f in os.listdir(run)
                           if f.startswith("all_fixtures_") and f.endswith(".html")) \
        if os.path.isdir(run) else []
    if fx_expected in fx_candidates:
        fx_name = fx_expected
    elif len(fx_candidates) == 1:
        fx_name = fx_candidates[0]
    else:
        fx_name = None
    if fx_name is None:
        if fx_candidates:
            set_("rep-fixtures", "FAIL",
                 "several all-fixtures files in the run folder and none is "
                 f"{fx_expected}: {fx_candidates[:3]}")
        else:
            set_("rep-fixtures", "FAIL",
                 f"{fx_expected} missing from the run folder — fixtures file "
                 "WITHHELD (step 9B failure rule: board unaffected)")
    else:
        fx_path = os.path.join(run, fx_name)
        _fx_prefix = ""
        if not os.path.basename(opt["verdicts"]).startswith("early_"):
            # A stale early file under the main name is rebuilt
            # from the main inputs before verification (24 Dec
            # 2026). The note rides in the evidence either way.
            _fx_rebuilt, _fx_note = rebuild_stale_all_fixtures(
                run, fx_date, len(vs) or None)
            if _fx_rebuilt or "rebuild" in _fx_note:
                print("rep-fixtures: %s" % _fx_note)
                _fx_prefix = _fx_note + "; "
        fx_lines, fx_exit, fx_stderr = [], None, ""
        try:
            # Early board: verify against the early_* inputs the
            # file was built from (17 Dec 2026), same 9 checks.
            _fx_cmd = [sys.executable, VERIFY_FIXTURES, "--run-dir", run,
                       "--html", fx_path]
            if os.path.basename(opt["verdicts"]).startswith("early_"):
                _fx_cmd.append("--early")
            r = subprocess.run(_fx_cmd,
                               capture_output=True, text=True, timeout=300)
            fx_lines = r.stdout.splitlines()
            fx_stderr = r.stderr
            fx_exit = r.returncode
        except Exception as e:
            fx_lines = [f"verifier error: {e}"]
            fx_exit = 2
        fx_checks = {}
        for ln in fx_lines:
            m = re.match(r"CHECK (\d+) \[.*\]: (PASS|FAIL)", ln)
            if m:
                fx_checks[int(m.group(1))] = m.group(2)
        if not fx_checks:
            detail = "; stderr: " + fx_stderr[:200] if fx_stderr else ""
            set_("rep-fixtures", "FAIL",
                 "verify_fixtures_file.py did not complete (no CHECK lines)" + detail)
        else:
            fx_failed = sorted(n for n, s in fx_checks.items() if s == "FAIL")
            fx_18_failed = [n for n in fx_failed if n != 9]
            if fx_18_failed:
                failed_line = next((ln for ln in fx_lines if ln.startswith("FAILED:")), "")
                ev = (_fx_prefix
                      + f"{fx_name}: verify_fixtures_file.py checks "
                      f"{fx_18_failed} FAILED"
                      + (f"; {failed_line}" if failed_line else ""))
                set_("rep-fixtures", "FAIL", ev[:400])
            elif 9 in fx_failed:
                # F-337: check 9 is proven by the builder's determinism
                # proof manifest (hashes, no rebuild -- the 12 Dec
                # second build OOM-killed). No manifest / mismatch is
                # a real FAIL naming determinism unproven; the old
                # "8/9, proven elsewhere" claim is retired.
                _fx_detail = next(
                    (ln.strip() for ln in fx_lines
                     if "manifest problems:" in ln), "")
                set_("rep-fixtures", "FAIL",
                     f"{fx_name}: checks 1-8 PASS but check 9 "
                     "(determinism proof manifest) FAILED, fixtures "
                     "file WITHHELD until rebuilt with manifest"
                     + (f"; {_fx_detail}" if _fx_detail else ""))
            else:
                set_("rep-fixtures", "PASS",
                     _fx_prefix
                     + f"{fx_name} ({os.path.getsize(fx_path) / 1024 / 1024:.1f} MB): "
                     "verify_fixtures_file.py checks 1-9 PASS "
                     "(determinism by proof manifest, F-337)")
    # results / calibration: yesterday's run folder
    run_date = run_date_for(run)
    try:
        y, m, d = map(int, run_date.split("-"))
        yday = (date(y, m, d) - timedelta(days=1)).isoformat()
        _day_dir = run.rstrip("/")
        while os.path.basename(_day_dir) != run_date and os.path.dirname(_day_dir) != _day_dir:
            _day_dir = os.path.dirname(_day_dir)
        yres = os.path.join(os.path.dirname(_day_dir), yday, "results.json")
        set_("rep-calib", "PASS" if os.path.exists(yres) else "N/A",
             f"results.json for {yday} present" if os.path.exists(yres)
             else f"no results.json for {yday} yet (day 1, or results not fetched)")
    except Exception:
        set_("rep-calib", "N/A", "run folder name is not a date")
    set_("rep-deliver", "PASS" if opt["delivered"] else "PENDING",
         opt["delivered"] or "confirmed on delivery")
    # wa-deliver (standing fix, 9 Dec 2026): the 9 Dec corrected board
    # reached Telegram + main chat but never WhatsApp — the recovery path
    # had no WhatsApp step. The delivery is not complete until the two
    # WhatsApp runonce jobs exist for the run date. PENDING at build time
    # (the jobs are created immediately after Telegram delivery by
    # create_whatsapp_jobs.py, wired into the delivery step itself); the
    # --delivered close re-run PASSes only when both job files exist on
    # disk, so a forgotten WhatsApp step FAILs the close instead of
    # silently closing. GOAT_WA_CRONS_DIR, when set, names the runonce
    # directory to check (and only that directory) — the test hook, so
    # the check is verifiable without touching live state; unset, the
    # live goal crons/runonce/ directory is checked, as before.
    wa_env = os.environ.get("GOAT_WA_CRONS_DIR")
    wa_dirs = ([wa_env] if wa_env else
               [os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "..", "crons", "runonce"),
                os.path.expanduser("~/workspace/goals/daily-oracle-report-pipeline/crons/runonce")])
    # Bind PASS to jobs created for THIS board (11 Dec 2026): on a
    # replacement-board day the morning jobs exist already, so mere
    # existence PASSed a replacement that forgot WhatsApp. A job
    # counts only when it was created at/after this board was booked
    # (codes file mtime, else slips mtime; 120s tolerance), or — board
    # job only — its content carries one of this board's codes.
    # Supersession-named jobs (goat-replacement-*-whatsapp-<date>)
    # count too. With no codes/slips anchor on disk, existence is the
    # only evidence available and the old behaviour stands.
    wa_anchor = None
    for _anchor_name in (opt["codes"], opt["slips"]):
        _anchor_path = p(_anchor_name)
        if _anchor_path and os.path.exists(_anchor_path):
            wa_anchor = os.path.getmtime(_anchor_path)
            break
    wa_codes = set()
    if isinstance(codes, dict):
        for _entry in codes.get("slips") or []:
            if isinstance(_entry, dict) and _entry.get("code"):
                wa_codes.add(str(_entry["code"]))
        for _code in (codes.get("codes") or {}).values():
            if isinstance(_code, str) and _code:
                wa_codes.add(_code)

    def wa_jobs_for(prefixes, check_codes=False):
        found, stale = [], []
        for _d in wa_dirs:
            try:
                names = os.listdir(_d)
            except OSError:
                continue
            for n in names:
                if not any(n.startswith(f"{pre}-{run_date}__runonce@")
                           or (n.startswith(f"{pre}-{run_date}-")
                               and "__runonce@" in n)  # supersession suffix e.g. -f351
                           for pre in prefixes):
                    continue
                path = os.path.join(_d, n)
                if wa_anchor is None:
                    found.append(n)
                    continue
                try:
                    fresh = os.path.getmtime(path) >= wa_anchor - 120
                except OSError:
                    fresh = False
                if not fresh and check_codes and wa_codes:
                    try:
                        with open(path, encoding="utf-8", errors="replace") as f:
                            body = f.read()
                        fresh = any(code in body for code in wa_codes)
                    except OSError:
                        fresh = False
                (found if fresh else stale).append(n)
        return found, stale

    wa_board, wa_board_stale = wa_jobs_for(
        ("goat-board-whatsapp", "goat-replacement-board-whatsapp",
         "goat-early-whatsapp"),
        check_codes=True)
    wa_fx, wa_fx_stale = wa_jobs_for(
        ("goat-all-fixtures-whatsapp",
         "goat-replacement-all-fixtures-whatsapp",
         "goat-early-fixtures-whatsapp"))
    if wa_board and wa_fx:
        set_("wa-deliver", "PASS",
             f"WhatsApp runonce jobs for this board ({run_date}): "
             f"{wa_board[0]}, {wa_fx[0]}")
    elif opt["delivered"]:
        missing = [n for n, g in (("board", wa_board), ("all-fixtures", wa_fx)) if not g]
        stale = wa_board_stale + wa_fx_stale
        set_("wa-deliver", "FAIL",
             f"delivery close re-run but WhatsApp job(s) for THIS board "
             f"missing for {run_date}: {', '.join(missing)}"
             + (f" (only stale job(s) from an earlier board exist: "
                f"{', '.join(stale)})" if stale else "")
             + " — create goat-board-whatsapp-<date> and "
             "goat-all-fixtures-whatsapp-<date> runonce jobs before closing")
    else:
        set_("wa-deliver", "PENDING",
             "WhatsApp runonce jobs for this board not yet created "
             "(created immediately after Telegram delivery)")

    # --- B1 story items (st-story-rules / st-shadow / st-promotion /
    # st-story-line) — rebased at landing: the staged diff did not match
    # the live template schema, and it passed slips=None (no `slips`
    # variable exists in main()); the live slips dict is `slip_legs`.
    # All four are N/A (not FAIL) when the B1 files are absent, so a
    # v3-only run is unaffected; all four are non-blocking (shadow is
    # advisory on the 2 Dec run).
    sv_path = os.path.join(run, "story_verdicts.json")
    sb_path = os.path.join(run, "story_benchmark.json")
    sv = load(sv_path, None) if os.path.exists(sv_path) else None
    if sv is None:
        for iid in ("st-story-rules", "st-shadow", "st-promotion",
                    "st-story-line"):
            set_(iid, "N/A", "no story_verdicts.json for this run (B1 not run)")
    else:
        s_vs = sv.get("verdicts") or []
        # st-story-rules: story rules (V-S1..V-C1) via the validator.
        try:
            from story_validator import check_story_rules
            # F-351: scope to THIS board's fixtures. Story verdicts
            # cover the full day; morning-board defects are reported
            # separately (off-board), never against the evening board.
            board_ids = {x.get("eventId") for x in vs
                         if isinstance(x, dict) and x.get("eventId")}
            s_fails, s_warns = check_story_rules(
                s_vs, slips=slip_legs,
                benchmark=(load(sb_path, None)
                           if os.path.exists(sb_path) else None),
                board_ids=board_ids or None)
            off_board = [w for w in s_warns if "[off-board" in w]
            board_warns = [w for w in s_warns if "[off-board" not in w]
            if s_fails:
                set_("st-story-rules", "FAIL", "; ".join(s_fails[:5]))
            elif board_warns:
                set_("st-story-rules", "WARN",
                     "; ".join(board_warns[:5])
                     + (f"; off-board (not this board): "
                        f"{len(off_board)}" if off_board else ""))
            else:
                set_("st-story-rules", "PASS",
                     f"{len(board_ids)} board fixture(s) scoped, "
                     f"V-S1..V-C1 green"
                     + (f"; off-board defects reported separately: "
                        + "; ".join(off_board[:3]) if off_board else ""))
        except Exception as e:
            set_("st-story-rules", "FAIL",
                 f"story validator error ({type(e).__name__}: {e})")
        # st-shadow: story picks recorded, never booked by the story
        # engine. INTEGRATION (NE2 live, Peter 2 Dec 2026 ~07:39 WAT):
        # mode "live" is the approved live second-engine mode and
        # passes here; any other mode still fails.
        shadow_bad = []
        if sv.get("mode") not in ("shadow", "live"):
            shadow_bad.append(f"story_verdicts mode is {sv.get('mode')!r}, not 'shadow'/'live'")
        if os.path.exists(sb_path):
            bench = load(sb_path, {}) or {}
            if bench.get("code"):
                shadow_bad.append("benchmark carries a booking code")
        if shadow_bad:
            set_("st-shadow", "FAIL", "; ".join(shadow_bad))
        else:
            set_("st-shadow", "PASS",
                 f"{len(s_vs)} story verdicts, mode={sv.get('mode')}, benchmark code-free")
        # st-promotion: promotion gate state (score_shadow output, if present).
        score_path = os.path.join(run, "story_shadow_scores.json")
        if os.path.exists(score_path):
            sc = load(score_path, {}) or {}
            killed = [k for k, r in (sc.get("per_story") or {}).items()
                      if isinstance(r, dict) and r.get("kill_switch")]
            if killed:
                set_("st-promotion", "FAIL",
                     f"kill-switch tripped for: {', '.join(killed)}")
            else:
                set_("st-promotion", "PASS",
                     "promotion gate state recorded, no kill-switch")
        else:
            set_("st-promotion", "N/A",
                 "no story_shadow_scores.json yet (first scored morning: 3 Dec 2026)")
        # st-story-line: story line on every fixture card in report.html.
        # Denominator is the RENDERED board (verdicts.json, len(vs)), not
        # all story verdicts (B13 fix, 2 Dec 2026): kicked-off fixtures
        # have story verdicts but no card, so the old len(s_vs)
        # denominator could never match. The renderer emits an explicit
        # "Story: no bet" line for story no-bet fixtures, so the count
        # is exact iff every rendered fixture has a story verdict.
        rep = os.path.join(run, "report.html")
        if os.path.exists(rep):
            with open(rep, encoding="utf-8") as f:
                html_text = f.read()
            n_lines = html_text.count("class='story-line'")
            if n_lines != len(vs):
                set_("st-story-line", "FAIL",
                     f"report has {n_lines} story lines but the board has {len(vs)} verdicts")
            else:
                set_("st-story-line", "PASS",
                     f"{n_lines} story lines = {len(vs)} verdicts")
        else:
            set_("st-story-line", "N/A", "no report.html for this run")

    # Manifest (ORACLE import item 2): the machine-readable contract of
    # this run, written beside checklist.json, never instead of it.
    # Placed BEFORE out_items is built (not after the atomic writes, as
    # first drafted) so the cap state is counted in the summary and
    # lands in checklist.json. A manifest failure must never break the
    # checklist itself. OddsPapi spend is NOT board correctness
    # (11 Dec 2026, Peter: nothing blocking the daily board): a cap
    # breach WARNs, never FAILs — December quota is exhausted and a
    # projected-spend cap must not withhold a correct board. The
    # results.json PASS/N/A above stands; the cap note is appended.
    # The cost feed is the per-run cost.json the OddsPapi counting feed
    # maintains (contract: builds/holistic/A2/
    # oddspapi_counting_feed_contract.md — E2's job to write, A2's job
    # to read). Absent feed: cost=None and the manifest honestly
    # reports not_available, exactly as before. A present-but-unreadable
    # cost.json WARNs (never FAILs, never invents a zero).
    cost_path = p("cost.json")
    cost = None
    if cost_path and os.path.exists(cost_path):
        try:
            with open(cost_path, encoding="utf-8") as f:
                cost = json.load(f)
        except Exception as e:
            _prev = items.get("rep-calib", {}).get("evidence", "")
            set_("rep-calib", "WARN",
                 (_prev + "; " if _prev else "")
                 + f"cost.json unreadable ({e}); cost block not_available")
    try:
        manifest = build_manifest(
            run, vdata, sdata, booking,
            cost=cost,
            calibration="interim-backtest-v1",
            on_cap_breach="record")
        write_manifest_atomic(os.path.join(run, "manifest.json"), manifest)
        if manifest["cost"]["oddspapi"]["status"] == "over_cap":
            _prev = items.get("rep-calib", {}).get("evidence", "")
            set_("rep-calib", "WARN",
                 (_prev + "; " if _prev else "")
                 + "OddsPapi cap breach (non-blocking spend control, "
                 "not board correctness): "
                 f"{manifest['cost']['oddspapi']['projected_month_total']} "
                 f"projected > {manifest['cost']['oddspapi']['monthly_cap']} "
                 "cap; manifest.json records the breach")
    except CostCapExceededError as e:
        # Unreachable with on_cap_breach="record"; kept as a belt under
        # the braces so a breach is always recorded — as a WARN: spend
        # control never withholds the board.
        _prev = items.get("rep-calib", {}).get("evidence", "")
        set_("rep-calib", "WARN",
             (_prev + "; " if _prev else "")
             + f"OddsPapi cap breach (non-blocking): {e}")
    except Exception as e:
        _prev = items.get("rep-calib", {}).get("evidence", "")
        set_("rep-calib", "WARN",
             (_prev + "; " if _prev else "") + f"manifest not written: {e}")

    # Bundle publish gate record (slice DD, 19 Dec 2026): the shipped
    # run reads the publish record here. Unsigned or no key ID FAILs
    # closed for bundle proof; the board may still ship labelled
    # ungated, disclosed through final_gate.
    _bundle_status, _bundle_evidence = bundle_publish_status(run)
    set_("bundle-publish", _bundle_status, _bundle_evidence)

    # OD9/OD10 demotion, narrowed 11 Dec 2026: report-only applies to
    # a PASS (labels included). A hard-integrity FAIL — WITHHELD
    # verdict, hard code, corrupt/incomplete result, invalid swap
    # log — stays blocking whether or not --verifier-blocking was
    # passed, exactly like the M2 missing---verifier FAIL: the
    # wiring/integrity failure must stop the run, and slip-validate
    # blocks on the same hard set.
    if "an-verifier" in items and not verifier_blocking \
            and not verifier_missing_final and not verifier_problems:
        items["an-verifier"]["blocking"] = False

    if prebooking:
        # The pre-booking record is judged by composition
        # against the checklist template itself, so it must
        # carry the template blocking flags exactly, with no
        # runtime demotion, and exactly the six booking,
        # post-booking and delivery items pending. Forcing
        # both here, before summary counts and the final
        # gate, keeps the record internally reconciled.
        for _tpl_item in tpl["items"]:
            if _tpl_item["id"] in items:
                items[_tpl_item["id"]]["blocking"] = \
                    _tpl_item["blocking"]
        force_prebooking_pending(items)

    out_items = []
    for it in tpl["items"]:
        if it["id"] not in items:
            continue
        cur = items[it["id"]]
        # blocking comes from the runtime item (the --verifier-blocking
        # override mutates it), falling back to the template.
        _out = {"id": it["id"], "stage": it["stage"], "title": it["title"],
                "rule": it["rule"], "blocking": cur.get("blocking", it["blocking"]),
                "status": cur["status"], "evidence": cur["evidence"]}
        for _extra_key in ("reconciliation", "four_conditions",
                           "count_reconciliation", "producer_health"):
            if _extra_key in cur:
                _out[_extra_key] = cur[_extra_key]
        out_items.append(_out)
    n_pass = sum(1 for x in out_items if x["status"] == "PASS")
    n_fail = sum(1 for x in out_items if x["status"] == "FAIL")
    n_warn = sum(1 for x in out_items if x["status"] == "WARN")
    n_na = sum(1 for x in out_items if x["status"] == "N/A")
    n_pend = sum(1 for x in out_items if x["status"] == "PENDING")
    fp = {}
    _verdicts_path = p(opt["verdicts"])
    if _verdicts_path and os.path.exists(_verdicts_path):
        try:
            fp["verdicts"] = {"file": os.path.basename(_verdicts_path),
                              "sha256": file_sha256(_verdicts_path)}
        except OSError:
            pass
    # The slips fingerprint always records its state word beside
    # the hash. Absent carries a null hash and the absent word, so
    # no reader has to guess whether missing meant empty.
    _slips_path = p(opt["slips"])
    _slips_state = slips_state_for(_slips_path, sdata, s_err)
    _slips_sha = None
    if _slips_path and os.path.exists(_slips_path):
        try:
            _slips_sha = file_sha256(_slips_path)
        except OSError:
            _slips_state = "corrupt"
    fp["slips"] = {"file": (os.path.basename(_slips_path)
                            if _slips_path else "slips.json"),
                   "sha256": _slips_sha,
                   "slips_state": _slips_state}
    fp["slips_state"] = _slips_state
    # Lawful degraded disclosure, wired automatically from
    # the governing census. An explicit operator reason
    # stands as written. With no explicit reason, the
    # disclosure contract supplies the recorded reason only
    # when every gap is named, Google consumed zero, no
    # stale data was reused and no pick consumed the
    # missing input. Anything else leaves the reason empty
    # and the final gate blocks.
    _degraded_disclosure = None
    if final and not ship_with_fail_reason:
        _degraded_disclosure = degraded_data_disclosure(
            items, vs,
            fd_proof=locals().get("_proof"),
            aimode_census=locals().get("_aimode_census"))
        if _degraded_disclosure:
            ship_with_fail_reason = _degraded_disclosure[
                "ship_with_fail_reason"]
    blocked_bad, nonblocking_fails = final_gate(
        out_items, final, closeout=closeout,
        ship_with_fail_reason=ship_with_fail_reason,
        prebooking=prebooking)
    # The checklist carries the one generation its loaded final
    # artefacts prove. A conflict is recorded and blocks the final
    # gate. It is never resolved by silently choosing one side.
    generation_id = None
    generation_conflict = None
    try:
        if isinstance(verifier, dict) \
                and verifier.get("generation_conflict"):
            raise board_generation.GenerationConflict(
                "verifier generation identity conflicts: %s"
                % verifier["generation_conflict"])
        # The pre-booking pass takes its generation from the
        # board artefacts and the verifier only. Booking and
        # codes records do not exist yet for this board, so a
        # stale side record must never supply the identity.
        _generation_sources = (vdata, sdata) if prebooking else \
            (vdata, sdata, booking, codes)
        generation_id = board_generation.resolve_generation(
            *_generation_sources,
            verifier if isinstance(verifier, dict) else None,
            run_dir=run, early=_early_board)
    except board_generation.GenerationConflict as exc:
        generation_conflict = str(exc)
        # Record the conflict on every run. Block only a final
        # run, so an interim checklist beside stale codes does
        # not stop the build pipeline. Servy and acceptance still
        # refuse the conflicted checklist as final proof.
        if final:
            blocked_bad = True
    if final and _slips_state in ("absent", "corrupt"):
        # No slips file, or a corrupt one, can never pass a final
        # gate, whatever the item rows say. The state word in the
        # fingerprint and gate record names which one it was.
        blocked_bad = True
    gate_record = {
        "final": final,
        "slips_state": _slips_state,
        "pass": ("pre-booking" if prebooking else
                 "closeout" if closeout else
                 "final" if final else "interim"),
        "blocked": blocked_bad,
        "nonblocking_fails": nonblocking_fails,
        "ship_with_fail_reason": ship_with_fail_reason,
        "shipped_with_fail_disclosure": bool(
            final and nonblocking_fails and not blocked_bad),
    }
    if _degraded_disclosure:
        gate_record["degraded_data_disclosure"] = (
            _degraded_disclosure)
    if generation_conflict:
        gate_record["generation_conflict"] = generation_conflict
    fp["verdicts_count"] = len(vs)
    fp["slips_count"] = len(slip_legs)
    result = {"run_dir": run, "version": tpl.get("version"),
              "generated_at_utc": datetime.now(timezone.utc).isoformat(),
              "validator_exit": val_exit,
              "verifier_exit": verifier_exit,
              "verifier_result": (verifier.get("verdict") if isinstance(verifier, dict) else None),
              "verifier_blocking": verifier_blocking,
              "final_gate": gate_record,
              "summary": {"PASS": n_pass, "FAIL": n_fail, "WARN": n_warn, "N/A": n_na, "PENDING": n_pend},
              "board_fingerprint": fp,
              "slips_state": _slips_state,
              "badge_colours": BADGE,
              "items": out_items}
    result["checklist_pass"] = gate_record["pass"]
    # Lane 112: content fingerprint beside the raw byte
    # fingerprint, so composition can bind every governing
    # record to the same selections even after a producer
    # rewrites board bytes without changing selections.
    _content_fingerprint = \
        board_generation.board_content_fingerprint(vdata, sdata)
    result["board_content_fingerprint"] = _content_fingerprint
    if generation_id:
        result["generation_id"] = generation_id
    if generation_conflict:
        result["generation_conflict"] = generation_conflict
    # The pre-booking pass writes its own record name, so the
    # post-booking final checklist can never overwrite the
    # proof that judged the board before booking, and the
    # early and main passes never overwrite each other.
    _checklist_name = checklist_name_for(_early_board, prebooking)
    # D1 dated validator result beside checklist.json in the same
    # atomic pass; a pre-existing stale generation file is refused
    # by name and overwritten with the current run result only.
    _vr_date = validator_result_date(run)
    _stale_vr, _stale_vr_reason = load_validator_result(
        run, _vr_date, generation_id)
    if _stale_vr_reason and os.path.exists(os.path.join(
            run, validator_result_name(run, _vr_date))):
        result["stale_validator_result_refused"] = _stale_vr_reason
    # A validator result write failure must not destroy the judged
    # checklist. The failure is recorded inside the checklist by
    # name, the final gate blocks, and the checklist still lands.
    _validator_write_failed = False
    try:
        write_validator_result(
            run, generation_id=generation_id, val_exit=val_exit,
            complete=val_complete, by_rule=by_rule,
            verdicts_path=(p(opt["verdicts"])
                           if opt.get("verdicts") else None),
            slips_path=p(opt["slips"]) if opt.get("slips") else None,
            date_label=_vr_date, slips_state=_slips_state)
    except Exception as _vr_exc:  # noqa: BLE001 - named in checklist
        _validator_write_failed = True
        result["validator_result_write_failure"] = str(_vr_exc)
        result["final_gate"]["blocked"] = True
        print("run_checklist: validator result write failed: %s"
              % _vr_exc)
    atomic_write_json(os.path.join(run, _checklist_name), result)
    # Clear a refresh transition marker only when checklist and
    # report are rebuilt on the same generation (D4). A marker with
    # another generation stays in place for fail closed readers.
    _transition_path = os.path.join(run, "refresh_transition.json")
    if os.path.exists(_transition_path) and generation_id:
        try:
            with open(_transition_path, encoding="utf-8") as _tf:
                _marker = json.load(_tf)
            _report_ok = bool(opt.get("report")
                              and os.path.isfile(p(opt["report"])))
            if (_report_ok
                    and _marker.get("rebuilt_generation_id")
                    in (None, generation_id)
                    and _marker.get("generation_id")
                    in (None, generation_id)):
                _marker["rebuilt_generation_id"] = generation_id
                os.remove(_transition_path)
        except Exception:
            pass
    # Producer stamping phase one (lane 133): record the exact
    # checklist record this producer wrote. Binding later
    # refuses a checklist with no gate entry.
    _stamp_failed = False
    try:
        import generation_producers as _generation_producers
        _stamp = _generation_producers.record_gate_file(
            "checklist", os.path.join(run, _checklist_name), run,
            generation_id=generation_id,
            variant=("prebooking" if prebooking else "final"))
        if _stamp.get("status") == "refused":
            print("run_checklist: producer stamp refused: %s"
                  % _stamp.get("reason"))
            _stamp_failed = bool(generation_id)
    except Exception as _stamp_exc:
        print("run_checklist: producer stamp failed: %s"
              % _stamp_exc)
        _stamp_failed = bool(generation_id)
    # HTML fragment (every field escaped — evidence can contain team names,
    # market names and quotes that must never become markup).
    rows = "".join(
        f"<tr><td>{i}</td><td><b>{html.escape(str(x.get('title', '')), quote=True)}</b>"
        f"<br><span class='meta'>{html.escape(str(x.get('rule', '')), quote=True)}</span></td>"
        f"<td><span class='badge' style='background:{BADGE.get(x.get('status'), '#57606a')};color:#fff'>"
        f"{html.escape(str(x.get('status', '?')), quote=True)}</span></td>"
        f"<td>{html.escape(str(x.get('evidence') or '—'), quote=True)}</td></tr>"
        for i, x in enumerate(out_items, 1))
    fail_banner = ""
    if nonblocking_fails:
        fail_banner = (
            "<p class=\"sub\"><b>Checklist FAIL shipped with "
            "disclosure:</b> " + html.escape(
                ", ".join(nonblocking_fails), quote=True)
            + (". Reason recorded: " + html.escape(
                ship_with_fail_reason, quote=True)
               if ship_with_fail_reason else
               ". House rule: the fixtures file never blocks the "
               "board; it ships as withheld naming the failing check."
               if nonblocking_fails == ["rep-fixtures"] and not blocked_bad
               else ". No ship-with-fail reason recorded; the final "
               "gate blocks this run.")
            + "</p>\n")
    frag = (f"<h2 id=\"checklist\">Run checklist</h2>\n" + fail_banner
            + f"<p class=\"sub\">The run's todo list, checked off as the work was done: {n_pass} pass, {n_fail} fail, "
            f"{n_warn} warn, {n_na} not applicable, {n_pend} pending. Any fail blocks the final gate "
            f"unless a ship-with-fail reason is recorded here. "
            f"Generated {result['generated_at_utc'][:19]}Z.</p>\n"
            f"<table><tr><th>#</th><th>Check</th><th>Status</th><th>Evidence</th></tr>{rows}</table>\n")
    _checklist_html = _checklist_name.replace(".json", ".html")
    atomic_write_text(os.path.join(run, _checklist_html),
                      board_presentation.clean_dashes(frag))
    print(f"checklist: {n_pass} PASS, {n_fail} FAIL, {n_warn} WARN, {n_na} N/A, {n_pend} PENDING "
          f"(validator exit {val_exit})")
    for x in out_items:
        if x["status"] in ("FAIL", "WARN"):
            print(f"  {x['status']} {x['id']}: {x['evidence'][:160]}")
    print("wrote %s and %s in %s"
          % (_checklist_name, _checklist_html, run))
    if nonblocking_fails:
        if final and not blocked_bad and nonblocking_fails == ["rep-fixtures"]:
            note = " (shipped with disclosure: fixtures file withheld)"
        elif ship_with_fail_reason and final and not blocked_bad:
            note = (" (shipped with disclosed reason: %s)"
                    % ship_with_fail_reason)
        elif final:
            note = " (final gate blocks: no ship-with-fail reason)"
        else:
            note = ""
        print("  NON-BLOCKING FAIL(S): " + ", ".join(nonblocking_fails)
              + note)
    return 1 if blocked_bad or _stamp_failed \
        or _validator_write_failed else 0



def main():
    """Checklist under one named deadline (2 Jan 2027).

    A checklist restart hung with an empty log and no outcome.
    The start line flushes at once, so a log is never empty, and
    expiry exits 124 naming the deadline instead of hanging
    until an outside caller kills the process. The default
    budget covers the bounded subprocesses inside (validator,
    fixtures verifier, all-fixtures rebuild); a caller with a
    shorter budget passes --timeout-seconds. No checklist file
    is written on expiry, so a stale checklist can never read
    as this run passing.
    """
    budget = 1800.0
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--timeout-seconds" and i + 1 < len(argv):
            try:
                budget = float(argv[i + 1])
            except ValueError:
                print("run_checklist: --timeout-seconds %r is "
                      "not a number" % argv[i + 1],
                      file=sys.stderr, flush=True)
                return 2
    print("run_checklist: start (deadline %.3gs)" % budget,
          flush=True)
    try:
        with dd.deadline(budget, "run_checklist"):
            return _main_inner()
    except dd.DeliveryTimeout as exc:
        print("run_checklist: %s; no checklist written by this "
              "run, restart it rather than reading a stale one"
              % exc, file=sys.stderr, flush=True)
        return 124


if __name__ == "__main__":
    raise SystemExit(main())
