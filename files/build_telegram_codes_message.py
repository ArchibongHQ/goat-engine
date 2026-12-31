#!/usr/bin/env python3
"""Build the Telegram codes-text companion message for a GOAT AI run.

Reads a run folder (codes.json, slips.json, verdicts.json, optionally
booking_<date>.json) and writes <run folder>/telegram_codes_message.txt
in the compact one-line-per-category format measured on 1 Dec 2026
(full 22-category day: 1,882 chars, 39 lines — one sendMessage).

This file is STAGED (E4 patch 02). It does not exist in the live pipeline
yet: the draft cron amendment's step 10 tells the 06:00 run to write this
file first, but no script did it — the 1 Dec measurement was a one-off
/tmp script. Until this lands in the live files dir, step 10 cannot run.

Rules, all deliberate:
  * Plain text, no parse mode. No markup, so nothing counts toward the
    4,096 UTF-16-unit limit except the visible text.
  * Strongest 5 draws from the headline pool only: positive gate
    proof (board_presentation.headline_pass at build time, so started
    and stale-odds picks are out), same pool as the report.
  * NEVER an Under-direction selection in the Strongest 5 (plan rule 17).
    The run folder's own strongest_5 list is the ranking, but any
    Under-direction leg in it is filtered out and refilled from the
    next-best selections. The 1 Dec measurement doc records why: the v3
    Strongest 5 contains a pre-rule-17 Under 1.5 pick that must never be
    delivered under the current rules.
  * A slip with legs but no code is an ERROR (exit 1) — a missing code is
    never silently dropped and never invented. A slip with no legs and no
    code renders its recorded empty_reason (slips.json) verbatim;
    "no qualifying selections" is only the fallback when no reason
    was recorded. The one exception is
    an explicitly unbooked slip (F-267): a codes.json entry with status
    "unbooked" + reason renders as "unbooked — no code (reason)".
  * Lottery flag: a slip whose slips.json hit_rate is below 1% is marked
    "lottery ticket", matching the report's rule.
  * Length is reported in UTF-16 code units (the unit Telegram counts).
    Over 4,096 prints a warning but still writes the file — the sender
    splits on line boundaries if a day ever exceeds the limit.
  * Every non-empty code in codes.json must appear verbatim in the
    output; the build fails if one is lost.

Stdlib only. No network, no token, no bets. Every booked code is
labelled SportyBet with its load link beside it (Peter, 15 Dec 2026;
the word SportyBet is allowed on delivered boards where its codes
appear, nowhere else). The file carries share codes, never stakes.
"""
import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_presentation
import booking_links
import reader_wording
import tomorrow_close

MAX_TEXT_UTF16 = 4096
LOTTERY_HIT_RATE = 0.01

# The twenty-six active slips (Peter classification 23 Dec
# 2026, Best 40 five added 28 Dec 2026: thirteen core and
# thirteen optional,
# six retired), in board order, by current display name.
# Display names are the keys of codes.json and the name of
# each slip in slips.json on a new board. Historical names
# such as Steady 2 and Corners 10 still resolve through
# BOOKING_KEYS and the plain heading map, so an old board
# stays readable. This list is the canonical fallback for
# names a run folder does not have, so an absent active slip
# prints as a named empty slip instead of vanishing. The
# emitted order still derives from the run folder slips and
# codes, with booked slips first and empty slips grouped.
# Absent names group under one plain reason line, so naming
# all twenty-six does not push old boards past the 4096
# UTF-16 send limit; compaction below is the second guard.
CATEGORY_ORDER = [
    "3 odds", "3.0 Odds Enhanced", "Double Pick", "Steady 5",
    "Bold 10", "Bold 20", "Long 50", "Long 100+",
    "Goal Rush", "Corners Rush 10", "Halves 10", "Value Picks",
    "Banker Treble", "Clean Sheet", "Single Pick",
    "Singles Basket (separate codes)", "EV+ Six",
    "Lottery ticket", "xG 10", "NONSENIOR", "Overnight",
    # Best 40 five, Peter 28 Dec 2026, optional class.
    "Oracle only Best 40", "GOAT only Best 40",
    "Oracle and GOAT Best 40", "Oracle and GOAT Agreement 40",
    "Arbiter Best 40",
]

# booking_<date>.json keys slips by word-form name, not by the display
# name: "3 odds" -> "three_odds", "100 odds" -> "hundred_odds",
# "1000 odds" -> "thousand_odds", "20,000 odds" ->
# "twenty_thousand_odds". _norm_key() cannot derive those (it would
# give "3_odds" / "100_odds" / "1000_odds" / "20_000_odds"), so the
# map is explicit. Unknown names still fall back to _norm_key().
BOOKING_KEYS = {
    "3 odds": "three_odds",
    "3.0 Odds Enhanced": "three_odds_enhanced",
    "Goal Rush": "goal_rush",
    "100 odds": "hundred_odds",
    "1000 odds": "thousand_odds",
    "20,000 odds": "twenty_thousand_odds",
    "Lottery ticket": "lottery_ticket",
    "Defensible 10": "defensible_10",
    "Match result 10": "match_result_10",
    "Halves 10": "halves_10",
    "Corners 10": "corners_10",
    "Corners Rush 10": "corners_10",
    "Double Pick": "steady_2",
    "EV+ Six": "ev_plus_six",
    "NONSENIOR": "nonsenior",
    "xG 10": "xg_10",
    "Overnight": "overnight",
    "Steady 2": "steady_2", "Steady 5": "steady_5",
    "Bold 10": "bold_10", "Bold 20": "bold_20",
    "Long 50": "long_50", "Long 100+": "long_100",
    "Value Picks": "value_picks", "Banker Treble": "banker_treble",
    "Clean Sheet": "clean_sheet",
    # Historical aliases only for retired categories, so an old
    # booking record resolves. New boards must not present them.
    "Single Pick": "single_pick",
    "Top 3 by Slip Score (provisional)": "top_3_slip_score",
    "Short 5 by Slip Score (provisional)": "top_5_slip_score",
    "Top 8 by Slip Score (provisional, step-up only)":
        "top_8_slip_score",
    "Non-Under Three": "non_under_three",
    "Singles Basket (separate codes)": "singles_basket",
}


def codes_leg_count(entry):
    """Booked leg count from a codes entry in either shape.

    New entries carry leg detail in legs and leg_detail, with the
    count in leg_count and booked_legs. Legacy entries carry the
    count in legs and may have no count fields. Order: leg_count
    int, booked_legs int, legs int, then the length of leg_detail
    or legs when either is an array. Booleans are not ints. The
    detail itself is never returned, so it cannot leak into a
    message, a scorecard cell or a log line. Local copy in each
    script: these files also run copied into a run folder, where
    a new shared import could be missing.
    """
    if not isinstance(entry, dict):
        return None
    for key in ("leg_count", "booked_legs", "legs"):
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    for key in ("leg_detail", "legs"):
        value = entry.get(key)
        if isinstance(value, list) and value:
            return len(value)
    if isinstance(entry.get("leg_detail"), list) \
            or isinstance(entry.get("legs"), list):
        return 0
    return None


def utf16_len(text):
    return len(text.encode("utf-16-le")) // 2


# A recorded category name or alias disclosure is data, not a
# heading or a disclosure to trust at any length: a huge value
# echoed verbatim bloats the one telegram message past its
# limit (lanes 4983 and 5011), and a short hostile value can
# forge a second line or carry a tappable evil URL beside the
# real code and link (lane 5063). Honest names and the
# producer alias disclosure sentence sit at or under 120
# characters and carry none of the refused shapes below, so
# anything longer, empty, not text, or not clean reads as the
# shape-only fallback and the code still survives beside it.
_RECORDED_TEXT_LIMIT = 120
_ALIAS_DISCLOSURE_FALLBACK = (
    "Alias disclosure only. This category has the identical "
    "leg set as the canonical category and is not a separate "
    "category claim.")
# Categories that never print as honest recorded text: control,
# format (zero width, bidi controls), surrogate, private use,
# unassigned, and line or paragraph separators. Combining
# marks stay lawful, so a decomposed accented name is honest.
_REFUSED_TEXT_CATEGORIES = frozenset(
    ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
# Default ignorable code points outside the format category,
# such as the soft hyphen and variation selectors, print as
# nothing and only serve to hide or split recorded text.
_DEFAULT_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C),
    (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF))
# A recorded name or disclosure never needs a URL: a scheme,
# a www host, a bare host, or markup brackets in recorded
# text only serve to plant a tappable link or fake markup
# beside the real one. Telegram clients auto-link bare
# domains, so a label dot label token whose final label is
# alphabetic and at least two characters reads as a host
# (lane 5087), with or without a port, path, query, or
# fragment, protocol-relative, or after a user at sign, and
# wherever the token starts, so one prefix character cannot
# hide the host from this check while a client linkifier
# still finds it (lane 5122). A decimal such as 3.0, a
# period and space, and a thousands comma carry no such
# token, so honest dotted names stay.
_RECORDED_URL_RE = re.compile(
    r"(?i)(?:\b[a-z][a-z0-9+.-]*://"
    r"|\b(?:https?|ftp|file|javascript|data|mailto|tel|tg|"
    r"whatsapp):|\bwww\."
    r"|(?:[^\W_](?:[\w-]*[^\W_])?\.)+"
    r"[^\W\d_]{2,}(?![\w-])"
    r"|\d{1,3}(?:\.\d{1,3}){3}(?![\w.-]))")


def _is_clean_recorded_text(value):
    """True when recorded text prints as itself, nothing hidden.

    Input: text already known to be a string. Output: False
    for markup brackets, a URL shape, or any character in a
    refused category or default ignorable range, else True.
    """
    if "<" in value or ">" in value:
        return False
    if _RECORDED_URL_RE.search(value):
        return False
    for ch in value:
        if unicodedata.category(ch) in _REFUSED_TEXT_CATEGORIES:
            return False
        code = ord(ch)
        for low, high in _DEFAULT_IGNORABLE_RANGES:
            if low <= code <= high:
                return False
    return True


def _bounded_recorded_text(value, fallback):
    """Clean recorded text at honest length, else the fallback.

    Inputs: a recorded value of any shape and the fixed
    fallback text. Output: the value unchanged when it is
    non-empty clean text of at most 120 characters, else the
    fallback. Never raises on a corrupt recorded shape.
    """
    if isinstance(value, str) and value.strip() \
            and len(value) <= _RECORDED_TEXT_LIMIT \
            and _is_clean_recorded_text(value):
        return value
    return fallback


def _norm_key(name):
    """Display name -> booking-file key ('Handicap & DNB' -> 'handicap_dnb')."""
    out = []
    for ch in name.lower():
        out.append(ch if ch.isalnum() else "_")
    key = "".join(out)
    while "__" in key:
        key = key.replace("__", "_")
    return key.strip("_")


def is_under_direction(verdict):
    """True if this verdict's selected market is Under-direction (rule 17).

    Checked on the market + outcome + specifier text: an outcome of
    "Under ..." on any totals/half market, BTTS/GG "No", or a Both Halves
    Under 1.5 "Yes". "Over/Under" as a MARKET name is not Under-direction
    — only the selected side is.
    """
    # One fence, one home: market_register.is_under_direction.
    # The local copy looked for "under 1.5" in the text, so the
    # template spelling "Both Halves Under X.5" with specifier
    # total=1.5 and outcome Yes slipped past this filter.
    from market_register import is_under_direction as _shared
    return _shared(verdict.get("market"), verdict.get("outcome"),
                   verdict.get("market_family"))


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def verdicts_list(raw):
    """verdicts.json is either a list (v6 corrected) or a dict with a
    'verdicts' list (v1/v2 schema)."""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("verdicts"), list):
        return raw["verdicts"]
    raise ValueError("verdicts file has no verdict list")


def _audit_not_supported(v):
    """NOT_SUPPORTED in any label location wins, fail closed."""
    labels = [str(v.get("evidence_verdict") or "").upper(),
              str(v.get("evidence_audit_verdict") or "").upper()]
    esc = v.get("engine_selfcheck") or {}
    if isinstance(esc, dict):
        labels.append(str((esc.get("evidence_audit") or {})
                          .get("verdict") or "").upper())
    gv = v.get("goal_verifier") or {}
    if isinstance(gv, dict):
        for name in ("evidence_audit", "swap_target_audit"):
            audit = gv.get(name) or {}
            if isinstance(audit, dict):
                labels.append(str(audit.get("verdict_before_downgrade")
                                  or audit.get("verdict") or "").upper())
    return "NOT_SUPPORTED" in labels


def _is_thin(v):
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return True
    for key in ("data_score_published", "story_data_100", "data_score"):
        score = v.get(key)
        if isinstance(score, (int, float)) \
                and not isinstance(score, bool):
            return score < 40
    return False


def headline_pool(verdicts, now=None):
    """Selections fit to headline: positive gate proof only
    (board_presentation.headline_pass, a stricter subset of the
    slip-eligible clean pool), and never Under-direction
    (rule 17). Slice AZ parity with build_report.headline_pool:
    a watchlist pick, stamped or not, never headlines Strongest 5
    here while the report excludes it. With now given, started,
    inside-buffer and stale-odds picks drop out in headline_pass."""
    return [v for v in verdicts or []
            if isinstance(v, dict)
            and board_presentation.headline_pass(v, now)
            and not is_under_direction(v)]


def _excluded_reason(v, now):
    """One headline exclusion bucket per selection, in this order,
    so the printed counts sum to every selection outside the pool
    exactly once. Classification only: headline_pass decides the pool."""
    if _is_thin(v):
        return "thin"
    if _audit_not_supported(v):
        return "not_supported"
    if v.get("slip_eligible") is False:
        return "slip_ineligible"
    if is_under_direction(v):
        return "under"
    if now is not None and (
            not board_presentation.bookable(v, now)
            or (board_presentation.leg_odds_age(v, now)["over_4h"]
                and not v.get("repriced_at_booking"))):
        return "not_bookable_or_stale"
    return "watchlist"


def headline_pool_line(verdicts, now=None):
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    pool = headline_pool(sels, now)
    pool_ids = {id(v) for v in pool}
    excluded = {"thin": 0, "not_supported": 0, "slip_ineligible": 0,
                "under": 0, "not_bookable_or_stale": 0,
                "watchlist": 0}
    for v in sels:
        if id(v) not in pool_ids:
            excluded[_excluded_reason(v, now)] += 1
    # Cap printed names: the full pool list pushed the codes message
    # past the 4096 UTF-16 send limit on real boards. Counts stay
    # exact and the report carries the full pool list.
    names = ", ".join("%s v %s" % (v.get("home", "?"),
                                   v.get("away", "?")) for v in pool[:3])
    if len(pool) > 3:
        names += ", and %d more" % (len(pool) - 3)
    return ("headline pool: %d of %d selections (positive gate "
            "proof only); excluded %d thin, %d audit NOT_SUPPORTED, "
            "%d slip-ineligible, %d Under-direction, %d not bookable "
            "at build or stale odds, %d watchlist with no positive "
            "gate proof. Pool: %s"
            % (len(pool), len(sels), excluded["thin"],
               excluded["not_supported"], excluded["slip_ineligible"],
               excluded["under"], excluded["not_bookable_or_stale"],
               excluded["watchlist"], names or "none"))


def strongest_five(verdicts_data, verdicts, now=None):
    """Strongest 5 from the headline pool only. The run folder's own
    list is honoured in order where its picks are pool members; any
    other slot refills by combined_score from the pool. Pool lists
    absent never widens the ranking to every selection."""
    pool = headline_pool(verdicts, now)
    by_id = {v.get("eventId"): v for v in pool}
    ranked = sorted(pool, key=lambda v: (
        v.get("combined_score") if isinstance(
            v.get("combined_score"), (int, float))
        else v.get("confidence", 0)), reverse=True)
    chosen = []
    if isinstance(verdicts_data, dict):
        for event_id in verdicts_data.get("strongest_5") or []:
            v = by_id.get(event_id)
            if v is not None and v not in chosen:
                chosen.append(v)
    for v in ranked:
        if len(chosen) >= 5:
            break
        if v not in chosen:
            chosen.append(v)
    return chosen[:5]


def fmt_odds(odds):
    try:
        return f"{float(odds):,.2f}"
    except (TypeError, ValueError):
        return str(odds)


def _revised(old_code_specs, date_label, new_codes):
    """REVISED note or None. Lazy import: a run folder without
    revised_board.py still builds the normal board; --revised
    without it fails loud, never ships unlabelled."""
    if old_code_specs is None:
        return None, []
    try:
        import revised_board
    except ImportError as exc:
        raise SystemExit(
            "--revised needs revised_board.py beside this script "
            f"(sync it into the run folder): {exc}")
    try:
        pairs = revised_board.require_old_codes(
            revised_board.parse_old_codes(old_code_specs))
        revised_board.assert_disjoint(pairs, new_codes)
    except ValueError as exc:
        raise SystemExit(str(exc))
    # The cancelled morning codes are named exact beside
    # the note, so a code spelled like a shorthand word
    # still prints exactly as cancelled.
    return (revised_board.revised_note(date_label, pairs),
            [code for _name, code in pairs])


def build(run_dir, date, old_code_specs=None, now=None):
    # Build time judges started and stale odds, as in build_report:
    # a message built now never headlines a pick that has kicked
    # off or whose odds are over 4h old without a live reprice.
    build_time = now if now is not None else datetime.now(timezone.utc)
    codes_path = os.path.join(run_dir, "codes.json")
    slips_path = os.path.join(run_dir, "slips.json")
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    booking_path = os.path.join(run_dir, "booking_%s.json" % date)
    for path in (codes_path, slips_path, verdicts_path):
        if not os.path.exists(path):
            raise SystemExit("missing input: %s" % path)
    codes_raw = load_json(codes_path)
    # Slice G (16 Dec 2026): codes.json names its own date. A build
    # for another date would head the message with the wrong day
    # and read booking_<wrong date>.json, silently falling back to
    # intended leg counts. Refuse instead.
    codes_date = codes_raw.get("date") if isinstance(
        codes_raw, dict) else None
    if codes_date and str(codes_date) != str(date):
        raise SystemExit(
            "codes.json is dated %s but the build date is %s; "
            "refusing to build against the wrong booking file"
            % (codes_date, date))
    codes = codes_raw.get("codes") if isinstance(codes_raw, dict) else None
    if not isinstance(codes, dict):
        # codes_v6_corrected.json shape: {"slips": [{category, code, ...}]}
        slips_list = codes_raw.get("slips", []) if isinstance(
            codes_raw, dict) else []
        codes = {s.get("category"): s.get("code") for s in slips_list}
    # F-267: an explicitly unbooked slip — a codes.json entry with
    # status "unbooked" + reason — is a deliberate record, not a
    # missing code. It renders as "unbooked — no code (reason)"
    # instead of refusing the message. The marker lives either in the
    # "slips" list (status + reason beside category/code) or as a
    # dict value in the "codes" map. A slip with no code and no marker
    # still refuses, exactly as before.
    unbooked = {}
    codes_slips = codes_raw.get("slips", []) \
        if isinstance(codes_raw, dict) else []
    for s in codes_slips:
        if isinstance(s, dict) and s.get("status") == "unbooked" \
                and s.get("category"):
            unbooked[s["category"]] = s.get("reason") \
                or "no reason recorded"
    for disp, val in codes.items():
        if isinstance(val, dict) and val.get("status") == "unbooked":
            unbooked.setdefault(disp, val.get("reason")
                                or "no reason recorded")
    def _refuse_stale_date(label, doc):
        # Adversarial review (16 Dec 2026): codes.json was bound
        # to the build date but slips, verdicts and the booking
        # file were not, so a stale slips/verdicts pair under a
        # fresh header printed yesterday's selections as today's.
        doc_date = doc.get("date") if isinstance(doc, dict) else None
        if doc_date and str(doc_date) != str(date):
            raise SystemExit(
                "%s is dated %s but the build date is %s; refusing "
                "to build a mixed-date message"
                % (label, doc_date, date))
    slips_raw = load_json(slips_path)
    _refuse_stale_date("slips.json", slips_raw)
    slips_list = slips_raw.get("slips", []) if isinstance(
        slips_raw, dict) else slips_raw
    slips_by_name = {}
    for s in slips_list:
        if isinstance(s, dict) and s.get("name"):
            slips_by_name[s["name"]] = s
    # D-21: the internal names this board actually carries. A
    # canonical target name the board does not carry (e.g. "100
    # odds" when the slip was renamed to its achieved odds) must
    # not inherit that slip's booking through the BOOKING_KEYS
    # fallback below.
    cats_in_slips = {s.get("category") for s in slips_list
                     if isinstance(s, dict) and s.get("category")}
    booking = {}
    if os.path.exists(booking_path):
        booking_raw = load_json(booking_path)
        _refuse_stale_date(os.path.basename(booking_path), booking_raw)
        if isinstance(booking_raw, dict):
            booking = booking_raw.get("slips", {}) or {}
    verdicts_data = load_json(verdicts_path)
    _refuse_stale_date("verdicts.json", verdicts_data)
    verdicts = verdicts_list(verdicts_data)

    selections = [v for v in verdicts if v.get("verdict") == "SELECTION"]
    no_bets = [v for v in verdicts if v.get("verdict") != "SELECTION"]
    # Fresh run labels carry a suffix after the calendar date.
    day = datetime.strptime(str(date)[:10], "%Y-%m-%d")
    weekday = day.strftime("%A")
    header_date = "%s %d %s %d" % (weekday, day.day,
                                   day.strftime("%b"), day.year)

    note, revised_old_codes = _revised(
        old_code_specs, header_date,
                    [part for c in codes.values()
                     if isinstance(c, str)
                     for part in booking_links.split_codes(c)]
                    + [s.get("code") for s in codes_slips
                       if isinstance(s, dict)])
    top5 = strongest_five(verdicts_data, verdicts, build_time)
    strongest_lines = [
        board_presentation.strongest_heading(len(top5)),
        "Only %d of %d selections passed every headline check."
        % (len(headline_pool(verdicts, build_time)), len(selections)),
    ]
    if not top5:
        strongest_lines.append("No pick passed every headline check.")
    for i, v in enumerate(top5, 1):
        _split = ""
        if v.get("p_push_pct"):
            _split = ("; win %s%%, push %s%%, lose %s%%"
                      % (v.get("p_win_pct"), v.get("p_push_pct"),
                         v.get("p_lose_pct")))
        strongest_lines.append(
            "%d. %s v %s - %s %s at %s odds "
            "(estimated chance %s%%%s)"
            % (i, v.get("home", "?"), v.get("away", "?"),
               v.get("market", "?"), v.get("outcome", ""),
               fmt_odds(v.get("odds")), v.get("confidence", "?"),
               _split))
        import xg_label as _xl
        strongest_lines.append("   " + _xl.verdict_label(v))
    booked_entries = []
    empty_entries = []
    trial_names = []

    lottery_names = []
    seen_slip_score = False
    # Category order (defect 1 fix, re-point 4 Dec 2026): the run
    # folder's own slips drive which slips are emitted, in board order
    # — the hardcoded list can never go stale again. Order is: the
    # canonical board names present in this run (in canonical order, so
    # the 4 Dec board prints Overnight last, as delivered); then any
    # other slip in slips.json (an old board's names, in file order);
    # then canonical names this run does not have at all (printed as
    # "no qualifying selections", so the message always names the
    # current board); then any code whose name is in neither (a future
    # board's name — its code must still survive). The safety check
    # below still requires every code in codes.json to appear.
    present = set(slips_by_name) | {
        n for n, c in codes.items()
        if isinstance(c, str) and c.strip()}
    # Real slips first (canonical order among them, then file order):
    # a code-only canonical name is an alias of a renamed slip when
    # the slip's achieved name differs from the codes target name
    # (14 Dec 2026: slips "800.17 odds" / codes "1000 odds", same
    # code) — ordering the alias first emitted a bogus "0 legs @?"
    # line and then the real line again (duplicate-line defect).
    order = [n for n in CATEGORY_ORDER if n in slips_by_name]
    order += [s["name"] for s in slips_list
              if isinstance(s, dict) and s.get("name")
              and s["name"] not in order]
    order += [n for n in CATEGORY_ORDER
              if n in present and n not in order]
    order += [n for n in CATEGORY_ORDER if n not in order
              and BOOKING_KEYS.get(n) not in cats_in_slips]
    order += [n for n, c in codes.items()
              if n not in order and isinstance(c, str) and c.strip()]
    # An unbooked slip is present even when it has no code string.
    order += [n for n in unbooked if n not in order]
    # Achieved-name codes (2.72 odds) key by category in slips list;
    # slip names are targets (3 odds). Resolve via category too.
    booked_entry_by_cat = {}
    alias_by_cat = {}
    for _s in codes_slips:
        if isinstance(_s, dict) and _s.get("category") and _s.get("code"):
            booked_entry_by_cat[_s["category"]] = _s
            if _s.get("code_claim") is False or _s.get("alias_of"):
                alias_by_cat[_s["category"]] = _s
            else:
                codes.setdefault(_s["category"], _s["code"])
    for _name, _entry in (booking or {}).items():
        if isinstance(_entry, dict) and (
                _entry.get("code_claim") is False
                or _entry.get("alias_of")):
            _category = _entry.get("category") or _name
            if str(_name).startswith("singles_basket"):
                _category = _name
            alias_by_cat.setdefault(_category, _entry)
    # BG-02 (line 340): labelled full slip win chance on every
    # coded slip, trim warning where viewSlip maths suggests one,
    # Trim check on the longest coded slip when none qualifies.
    _coded_for_bg02 = []
    for _s in slips_list:
        if not isinstance(_s, dict) or not _s.get("legs"):
            continue
        _code = codes.get(_s.get("name")) or codes.get(
            _s.get("category"))
        if (_s.get("category") not in alias_by_cat
                and isinstance(_code, str) and _code.strip()):
            _coded_for_bg02.append(_s)
    _bg02_fields = {id(_s): tomorrow_close.bg02_fields(_s)
                    for _s in _coded_for_bg02}
    _bg02_any_trim = any(_f.get("trim_warning")
                         for _f in _bg02_fields.values())
    _bg02_longest = max(_coded_for_bg02,
                        key=lambda _s: len(_s.get("legs") or []),
                        default=None)
    _emitted_codes = set()
    _emitted_heading_codes = set()
    for name in order:
        raw_code = codes.get(name)
        if not raw_code:
            _sl = slips_by_name.get(name) or {}
            if _sl.get("category") == "singles_basket":
                raw_code = ", ".join(
                    str(value) for value in
                    booking_links.numbered_basket_values(codes))
            elif _sl.get("category"):
                raw_code = codes.get(_sl["category"])
        code = raw_code.strip() if isinstance(raw_code, str) else ""
        slip = slips_by_name.get(name) or {}
        legs = slip.get("legs", [])
        n_intended = len(legs) if isinstance(legs, list) else 0
        # D-21: resolve the booking-file key from slips.json
        # "category" (internal name) first — a renamed slip's display
        # name ("99.59 odds") is not in BOOKING_KEYS and _norm_key
        # would derive a wrong key ("99_59_odds"). And when the name
        # is a canonical target this board does not carry ("100
        # odds"), the BOOKING_KEYS fallback must NOT attach the
        # renamed slip's booking to it — the booking belongs to the
        # achieved name, and attaching it here would make the build
        # refuse ("2 legs but no code") on a board that is fine.
        slip_cat = slip.get("category")
        _basket_aliases = [
            entry for category, entry in alias_by_cat.items()
            if slip_cat == "singles_basket"
            and str(category).startswith("singles_basket")]
        if _basket_aliases and not code:
            _heading = board_presentation.plain_slip_heading(
                board_presentation.slip_display_name(
                    slip_cat, _bounded_recorded_text(
                        name,
                        "Recorded alias, corrupt "
                        "category name")))
            empty_entries.append((
                board_presentation.slip_order_key(
                    slip_cat, _heading, has_code=False, is_empty=True),
                _heading,
                " ".join(_bounded_recorded_text(
                    entry.get("alias_disclosure"),
                    _ALIAS_DISCLOSURE_FALLBACK)
                    for entry in _basket_aliases)))
            continue
        if slip_cat in alias_by_cat:
            _alias = alias_by_cat[slip_cat]
            _heading = board_presentation.plain_slip_heading(
                board_presentation.slip_display_name(
                    slip_cat, _bounded_recorded_text(
                        _alias.get("display_name"),
                        _bounded_recorded_text(
                            name,
                            "Recorded alias, corrupt "
                            "category name"))))
            empty_entries.append((
                board_presentation.slip_order_key(
                    slip_cat, _heading, has_code=False, is_empty=True),
                _heading,
                _bounded_recorded_text(
                    _alias.get("alias_disclosure"),
                    _ALIAS_DISCLOSURE_FALLBACK)))
            continue
        booked_key = (slip_cat if isinstance(slip_cat, str) and slip_cat
                      else BOOKING_KEYS.get(name) or _norm_key(name))
        booked = booking.get(booked_key) or booking.get(name) or {}
        if not slip_cat and booked_key in cats_in_slips:
            booked = {}
        # Slice G (16 Dec 2026): the booked leg count has two
        # sources, the booking file and the codes.json slip entry.
        # Either may be absent; both present and disagreeing, a
        # stale booking code, or an impossible count refuses the
        # build rather than printing a leg count that is not true.
        _entry_early = booked_entry_by_cat.get(slip_cat) or {}
        _sources = []
        if isinstance(booked, dict) and booked.get("booked") is not None:
            _sources.append(("booking file", booked.get("booked")))
            _booked_code = booked.get("code")
            if code and isinstance(_booked_code, str) \
                    and _booked_code.strip() \
                    and _booked_code.strip().upper() not in [
                        c.upper()
                        for c in booking_links.split_codes(code)]:
                raise SystemExit(
                    "%s booking file code %s does not match codes.json "
                    "code %s; refusing a stale leg count"
                    % (name, _booked_code.strip(), code))
        _codes_count = codes_leg_count(_entry_early)
        if _codes_count is not None:
            _sources.append(("codes.json", _codes_count))
        n_legs = n_intended
        if _sources:
            _values = set()
            for _src, _val in _sources:
                if isinstance(_val, bool) \
                        or not isinstance(_val, int) or _val < 0 \
                        or _val > 50 or (code and _val == 0):
                    raise SystemExit(
                        "%s booked leg count from %s is not a "
                        "valid count for a coded slip (1 to 50 "
                        "legs); refusing" % (name, _src))
                _values.add(_val)
            if len(_values) > 1:
                raise SystemExit(
                    "%s booked leg count disagrees between sources "
                    "%s; refusing"
                    % (name, ", ".join(s for s, _v in _sources)))
            # Booked above intended can follow a backfill or a
            # regenerated slip; both sources agreeing makes it a
            # visible anomaly (5/2 legs), not a delivery blocker.
            n_legs = _values.pop()
        odds = None
        if isinstance(booked, dict) and booked.get("totalOdds") is not None:
            odds = booked.get("totalOdds")
        elif slip.get("combined_odds") is not None:
            odds = slip.get("combined_odds")
        # Overnight carries estimated_hit_rate, not hit_rate.
        hit_rate = slip.get("hit_rate")
        if hit_rate is None:
            hit_rate = slip.get("estimated_hit_rate")
        is_lottery = isinstance(hit_rate, (int, float)) \
            and hit_rate < LOTTERY_HIT_RATE
        # F-351: heading is the booked achieved-odds name, never
        # the target name over a sub-band slip.
        _entry = booked_entry_by_cat.get(slip_cat) or {}
        # D1/D4: a stale booked name never drops the provisional
        # label, and P4 prints as Short 5, never Top 5.
        # A corrupt recorded category name is data, not a
        # heading: a huge name echoed verbatim bloats the one
        # telegram message past its limit (lane 4983). The code
        # still survives below, under a shape-only heading.
        _raw_heading = _bounded_recorded_text(
            _entry.get("display_name") or name,
            "Recorded code, corrupt category name")
        heading = board_presentation.slip_display_name(
            slip_cat, _raw_heading)
        if "Slip Score" in heading:
            seen_slip_score = True
        # One name, one code, one line: a code already emitted is
        # never emitted again, whatever name carries it second. A
        # renamed slip keeps its achieved name in slips.json while
        # codes.json still carries the target name, so the alias
        # line must drop even though its heading differs.
        # split_codes dedupes case insensitively (lane 4743);
        # the emitted set holds upper-case keys so a second
        # category carrying the same code in another case is
        # suppressed as the same code (lane 4751). A category
        # sharing only some emitted codes keeps its new parts
        # and drops the emitted ones, first spelling and order
        # kept, so no code renders twice (lane 4773).
        # Recorded code parts partition valid from corrupt
        # (lane 4956): valid parts keep exact links, corrupt
        # parts count for a shape-only note in the block and
        # never crash code_text or echo into the message.
        _all_code_parts, _invalid_code_count = \
            booking_links.partition_code_parts(code)
        _code_parts = [c for c in _all_code_parts
                       if c.upper() not in _emitted_codes]
        if code and _all_code_parts and not _code_parts \
                and not _invalid_code_count:
            continue
        if code and (heading, tuple(
                c.upper() for c in _code_parts)) \
                in _emitted_heading_codes:
            continue
        if is_lottery and heading not in lottery_names:
            lottery_names.append(heading)
        if code:
            _emitted_codes.update(c.upper() for c in _code_parts)
            _emitted_heading_codes.add((heading, tuple(
                c.upper() for c in _code_parts)))
        plain_heading = board_presentation.plain_slip_heading(
            heading, legs=n_legs, odds=odds)
        if board_presentation.slip_label_lines(slip_cat, heading):
            if any(_l.startswith("Trial slip") for _l in
                   board_presentation.slip_label_lines(slip_cat, heading)):
                if plain_heading not in trial_names:
                    trial_names.append(plain_heading)
        if not _code_parts and _invalid_code_count:
            _heading = board_presentation.plain_slip_heading(
                heading, legs=n_legs, odds=odds)
            empty_entries.append((
                board_presentation.slip_order_key(
                    slip_cat or BOOKING_KEYS.get(name)
                    or _norm_key(name),
                    _heading, has_code=False, is_empty=True),
                _heading,
                "No code. %d recorded code%s not a valid booking "
                "code shape and not linked."
                % (_invalid_code_count,
                   "s are" if _invalid_code_count != 1 else " is")))
            continue
        if not code:
            # F-267: an explicitly unbooked slip renders its reason
            # instead of refusing. Empty slips are grouped at the
            # end with one plain reason, never scattered between
            # booked codes in builder language.
            if name in unbooked:
                reason = board_presentation.plain_empty_reason(
                    unbooked[name], slip_cat, heading)
                if reason == ("No code. No pick passed the checks "
                              "for this slip."):
                    reason = "No code. This slip was not booked: %s." % (
                        str(unbooked[name]).strip().rstrip("."))
            elif n_legs == 0:
                reason = board_presentation.plain_empty_reason(
                    slip.get("empty_reason") or slip.get("note"),
                    slip_cat, heading)
            else:
                raise SystemExit(
                    "%s has %d legs but no code in codes.json; refusing "
                    "to write a message with a missing code"
                    % (name, n_legs))
            empty_entries.append((
                board_presentation.slip_order_key(
                    slip_cat or BOOKING_KEYS.get(name) or _norm_key(name),
                    plain_heading, has_code=False, is_empty=True),
                plain_heading, reason))
            continue
        # Booked legs are the truth; intended legs are context.
        if slip_cat == "singles_basket":
            legs_text = "%d separate codes" % len(_code_parts)
            odds_text = "one leg in each code"
        else:
            if n_intended and n_legs != n_intended:
                legs_text = "%d of %d intended legs" % (n_legs, n_intended)
            else:
                legs_text = "%d leg%s" % (n_legs, "" if n_legs == 1 else "s")
            odds_text = "%s odds" % (fmt_odds(odds)
                                     if odds is not None else "odds not recorded")
        heading_line = "%s - %s" % (plain_heading, legs_text)
        if plain_heading != odds_text:
            heading_line += " - %s" % odds_text
        block = [heading_line]
        recorded_url = ((_entry or {}).get("loadUrl")
                        or (booked.get("loadUrl")
                            if isinstance(booked, dict) else None))
        if len(_code_parts) == 1:
            block.append(booking_links.code_text(_code_parts[0], recorded_url))
        else:
            for _index, _part in enumerate(_code_parts, 1):
                block.append("%d. %s" % (
                    _index, booking_links.code_text(_part)))
        if _invalid_code_count:
            block.append(
                "%d recorded code%s not a valid booking code "
                "shape and not linked."
                % (_invalid_code_count,
                   "s are" if _invalid_code_count != 1 else " is"))
        for _basket_alias in _basket_aliases:
            if _basket_alias.get("alias_disclosure"):
                block.append(_bounded_recorded_text(
                    _basket_alias["alias_disclosure"],
                    _ALIAS_DISCLOSURE_FALLBACK))
        _alias_categories = _entry.get("alias_categories")
        if not isinstance(_alias_categories, (list, tuple)):
            _alias_categories = []
        for _alias_category in _alias_categories:
            if not isinstance(_alias_category, str):
                continue
            _alias = alias_by_cat.get(_alias_category) or {}
            _alias_name = _bounded_recorded_text(
                _alias.get("display_name"),
                _bounded_recorded_text(
                    _alias_category,
                    "Recorded alias, corrupt category name"))
            block.append(
                "Alias disclosure: %s has the identical leg set and "
                "same code %s. It is not a separate category claim."
                % (_alias_name, ", ".join(_code_parts)))
        if slip_cat == "singles_basket" and n_intended and len(_code_parts) != n_intended:
            block.append(
                "Count check: %d codes are listed. The slip record "
                "held %d intended singles, so use the %d codes above."
                % (len(_code_parts), n_intended, len(_code_parts)))
        if is_lottery:
            block.append("High risk ticket: estimated chance below 1%.")
        _short = _entry.get("shortfall") or (
            booked.get("shortfall") if isinstance(booked, dict)
            else None)
        if _short:
            block.append(board_presentation.plain_shortfall_line(_short))
        if slip and id(slip) in _bg02_fields:
            for _bg_line in tomorrow_close.bg02_lines(
                    slip, _bg02_fields[id(slip)],
                    longest_no_trim=(not _bg02_any_trim
                                     and slip is _bg02_longest)):
                block.append(_bg_line.replace(
                    "Full slip win chance:",
                    "Estimated chance all legs win:"))
        booked_entries.append((
            board_presentation.slip_order_key(
                slip_cat or BOOKING_KEYS.get(name) or _norm_key(name),
                plain_heading, has_code=True, is_empty=False),
            block))

    booked_entries.sort(key=lambda item: item[0])
    empty_entries.sort(key=lambda item: item[0])
    lines = []
    if note:
        lines.append(note)
        lines.append("")
    lines.append("GOAT AI - %s" % header_date)
    lines.append("Summary")
    lines.append(
        "%d fixtures analysed. %d selections. %d no bet. "
        "%d booked slips with %d codes. %d slips have no code."
        % (len(verdicts), len(selections), len(no_bets),
           len(booked_entries), len(_emitted_codes),
           len(empty_entries)))
    lines.append("Booked slips come first. Empty slips are grouped "
                 "at the end with plain reasons.")
    lines.append("")
    lines.extend(strongest_lines)
    lines.append("")
    lines.append("Booked slips (%d) - SportyBet load link beside each code"
                 % len(booked_entries))
    for _key, block in booked_entries:
        lines.extend(block)
        lines.append("")
    if empty_entries:
        lines.append("No code today (%d slips)" % len(empty_entries))
        grouped = {}
        group_order = []
        for _key, heading_text, reason in empty_entries:
            short_reason = reason
            if short_reason.startswith("No code. "):
                short_reason = short_reason[len("No code. "):]
            if short_reason not in grouped:
                grouped[short_reason] = []
                group_order.append(short_reason)
            grouped[short_reason].append(heading_text)
        for reason in group_order:
            lines.append("- %s: %s" % (", ".join(grouped[reason]), reason))
        lines.append("")
    lines.append("Notes")
    if seen_slip_score:
        lines.append("- Slip Score is still being measured. Its "
                     "ranking is not proven yet.")
    if trial_names:
        lines.append("- Trial slips still being measured, not "
                     "approved permanent: %s."
                     % ", ".join(trial_names))
    if lottery_names:
        lines.append("- High risk tickets, estimated chance below "
                     "1%%: %s." % ", ".join(
                         board_presentation.plain_slip_heading(name)
                         for name in lottery_names))
    if not note:
        lines.append("- Fixtures that kicked off before 06:00 are not in "
                     "this board.")
    lines.append("- Simulated fixtures are never analysed or booked.")
    lines.append("- Full board with every fixture and reason: "
                 "attached report.")
    text = "\n".join(lines) + "\n"
    # Whole channel wording proof (lane 119): recorded reason
    # text is rewritten into full words before the length
    # check, because full words are longer and the one
    # message limit must judge the exact text that sends.
    # The producer names its exact codes, because a code shape
    # alone cannot tell a lower case code from a shorthand
    # word, and load links keep their exact bytes.
    exact_codes = []
    for code in list(codes.values()) + revised_old_codes:
        if isinstance(code, str) and code:
            for part in booking_links.split_codes(code):
                try:
                    exact_codes.append(
                        booking_links.validate_share_code(part))
                except ValueError:
                    continue
    text = reader_wording.clean_and_scan_channel(
        text, "telegram", exact_values=exact_codes)
    if utf16_len(text) > MAX_TEXT_UTF16:
        # One Telegram message is the contract. Compact the code
        # label (code and load link stay beside each other) and
        # drop the boilerplate notes before any code is touched.
        import re as _re
        # Code lines use a plain hyphen since 23 Dec 2026.
        # The old pattern only matched the banned dash, so
        # compaction silently stopped and a long board stayed
        # over the one-message limit. Match both separators;
        # the compacted output carries neither label.
        text = _re.sub(
            r"SportyBet code: ([A-Za-z0-9_-]+) [-\u2014] Load: ",
            r"\1 ", text)
        text = text.replace(
            "Booked slips", "Booked slips", 1)
        keep = []
        for _line in text.splitlines():
            if _line.startswith("- Simulated fixtures") or \
                    _line.startswith("- Full board with every") or \
                    _line.startswith("- Fixtures that kicked off"):
                continue
            keep.append(_line)
        text = "\n".join(keep) + "\n"

    # Safety: every code in codes.json must survive into the message.
    # Unbooked markers are dicts, not codes — they carry no code to
    # survive, so only string codes are checked.
    missing = []
    # One code in two cases across categories is one code,
    # emitted once under its first spelling (lane 4751): the
    # safety check judges each distinct code once, first
    # spelling in codes order, or a suppressed alias variant
    # would read as a lost code.
    _safety_parts = []
    _safety_seen = set()
    for name, code in codes.items():
        if not isinstance(code, str) or not code:
            continue
        for part in booking_links.split_codes(code):
            if part.upper() not in _safety_seen:
                _safety_seen.add(part.upper())
                _safety_parts.append(part)
    # Peter, 15 Dec 2026: a code without its SportyBet load link
    # beside it is a lost delivery element, same class as a lost code.
    _safety_valid, _safety_invalid = \
        booking_links.partition_code_parts(
            ", ".join(_safety_parts))
    for part in _safety_valid:
        if booking_links.code_text(part) not in text and \
                ("%s %s" % (part, booking_links.load_url(part))) \
                not in text:
            missing.append(part + " (SportyBet load link)")
    for part in _safety_valid:
        if part not in text:
            missing.append(part)
    # Corrupt recorded parts are accounted by the shape-only
    # note in the message (lane 4956), never by echoing the
    # corrupt value. No note means the part was lost silently.
    if _safety_invalid and \
            "not a valid booking code shape" not in text:
        missing.append(
            "%d recorded code(s) not a valid booking code shape"
            % _safety_invalid)
    if missing:
        raise SystemExit("codes lost while building the message: %s"
                         % ", ".join(missing))
    # Final byte proof on the exact message that sends, after
    # any compaction. Cleaning is stable, so this only refuses
    # if compaction ever reintroduced a banned form.
    return reader_wording.clean_and_scan_channel(
        text, "telegram", exact_values=exact_codes)


def main(argv):
    parser = argparse.ArgumentParser(
        description="Build telegram_codes_message.txt for a GOAT AI run "
                    "folder (staged E4 patch 02).")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date", default=None,
                        help="run date YYYY-MM-DD (default: the run-dir "
                             "name, else today in Africa/Lagos)")
    parser.add_argument("--revised", action="store_true",
                        help="REVISED / FRESH board superseding this "
                             "morning's board (not --corrected / "
                             "WITHHELD recovery)")
    parser.add_argument("--old-code", action="append", default=[],
                        metavar="'Name=CODE'",
                        help="a superseded morning code, repeatable; "
                             "required with --revised; never the "
                             "Feeling Lucky code")
    parser.add_argument("--out", default=None,
                        help="output path (default: "
                             "<run-dir>/telegram_codes_message.txt)")
    args = parser.parse_args(argv)
    date = args.date
    if not date:
        base = os.path.basename(os.path.abspath(args.run_dir))
        try:
            datetime.strptime(base, "%Y-%m-%d")
            date = base
        except ValueError:
            date = datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")
    if args.old_code and not args.revised:
        parser.error("--old-code only makes sense with --revised")
    text = build(args.run_dir, date,
                 old_code_specs=args.old_code if args.revised else None)
    out = args.out or os.path.join(args.run_dir,
                                   "telegram_codes_message.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    n = utf16_len(text)
    print("wrote %s (%d UTF-16 units, %d lines)"
          % (out, n, text.count("\n")))
    if n > MAX_TEXT_UTF16:
        print("WARNING: %d UTF-16 units exceeds one sendMessage (%d); "
              "the sender will split on line boundaries"
              % (n, MAX_TEXT_UTF16), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
