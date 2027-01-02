"""Arbiter board level verifier, before booking.

Peter order, 18:10 West Africa Time on 21 December 2026. The
Arbiter was supposed to catch and solve board faults. Instead
the joining layer created them, and a collapsed board shipped:
six unique fixtures on the slips, most of them repeated, false
thin stamps on twenty fixtures, a headline that named a
different market from the final pick, and eligibility stamps
that contradicted the cards.

This verifier is the permanent root cause fix. It reads one
final record and proves, before any code is minted:

- counts reconcile across fixtures, selections, No bet rows,
  the slip pool and booked slips;
- unique fixture coverage does not collapse while eligible
  selections exist, and repetition above its ceiling is a
  printed warning with plain counts, never a withheld board
  by itself (Peter ruling, 04:30 Nigerian time on
  25 December 2026, approved narrowly);
- eligible routing never contradicts watchlist or No bet;
- thin truth agrees with the data score, the data tier and
  the statistics record;
- the headline equals the Arbiter final, Chelsea included;
- every fixture has a selected to booked trace;
- identical leg sets are named as the same slip, never as
  different slips with different codes. Identical comparison
  judges actual code claims: Singles Basket expands into
  separate one-leg codes, every combined category stays one
  combined claim, and a basket set equal to a combined set is
  disclosed diagnostic overlap, never an identical code;
- every signed Arbiter final appears as itself in a slip
  claim, or carries one recorded lawful exception. A
  same-fixture synthetic or alternative leg never cures exact
  absence, and fixture coverage prints apart from exact
  coverage so the drop cannot hide inside a healthy count;
- empty categories carry named reasons;
- gate failures and producer faults are named, and the record
  proves one chosen engine pick for every Arbiter fixture,
  zero producer faults, and every needed fact check ran with
  zero failed fact checks;
- every fixture carries one recorded exclusion reason, and
  thin truth derives from the published story score, the one
  authoritative rubric. The legacy verdict score is preserved
  for audit and never overrides it, because that rubric never
  saw the core enrichment the story score measures. The
  legacy score decides only when no published or story score
  exists at all;
- one board identity per date and channel, so a duplicate
  delivery is caught before it ships twice;
- channel and card text passes the writing scan: no banned
  dash, no shorthand labels, and counts, odds, times and names
  that match the final record.

Any failure withholds the board loudly and names the fix that
must be dispatched. A collapsed board never ships. The Arbiter
still chooses the GOAT pick or the Oracle pick only. It never
invents a third pick, never swaps markets and never rejects
both engines. A No bet board verdict keeps its reason, with
the Arbiter choice standing in the stamp for the record and
for scoring, and its eligibility stamp derives not eligible
in the one stamping place. The board gate, not the Arbiter,
keeps that fixture off the slips. For a No bet row the
verifier therefore checks the final pick against the Arbiter
stamp, and an undecided eligibility value is unstamped
however named its reason stands. Selection rows keep every
strict check.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))

import leg_parity
from empty_majority_gate import (
    CORE_CATEGORIES, OVERLAP_EXEMPT_CATEGORIES,
    canonical_category)

# Display names the board prints for core categories, mapped
# to the canonical category identity. The shared canonical
# reader covers most aliases; these word-number display
# names are the ones it does not carry.
_DISPLAY_ALIASES = {
    "steady five": "steady_5",
    "bold ten": "bold_10",
    "bold twenty": "bold_20",
    "long fifty": "long_50",
    "banker treble": "banker_treble",
    "single pick": "single_pick",
    "singles basket": "singles_basket",
    "goal rush": "goal_rush",
    "corners rush 10": "corners_10",
    "lottery ticket": "lottery_ticket",
}


def _canonical_name(name):
    text = str(name or "").strip().lower()
    if text in _DISPLAY_ALIASES:
        return _DISPLAY_ALIASES[text]
    return canonical_category(name)

BANNED_DASHES = ("\u2014", "\u2013")
SHORTHAND = ("c_hat", "lb_ev", "LB EV", "pts", "WAT",
             "NO_BET", "SELECTION")
COVERAGE_FLOOR_SHARE = 1.0 / 3.0
# Warning ceiling only, under the same narrow ruling. A
# ratio above this prints a warning with plain counts. It
# never withholds a board by itself. Coverage collapse and
# identical leg sets remain hard failures below.
REPETITION_RATIO_WARNING_CEILING = 2.0
DATA_FLOOR = 40.0
CHOSEN_ENGINES = ("goat", "oracle")
# Authoritative score keys, in the F-345 sense: the published
# story core enrichment score and its story aliases. The
# legacy verdict score is an audit record from a rubric that
# omitted the core enrichment, so it is read only when no
# authoritative score exists. Taking the lowest across both
# rubrics failed forty one fixtures on 24 December 2026 whose
# published score was forty five to sixty five.
_SCORE_KEYS = ("data_score_published", "story_data_score",
               "story_data_100", "data_100")
# The generic data_score key alone is a different score and
# never derives the published score, the same rule
# slip_contract.py applies to tiers. It sits in the legacy
# tier beside the verdict score: read only when no
# authoritative score exists, never lowering a published one.
_LEGACY_SCORE_KEYS = ("verdict_data_score", "data_score")
# Categories exempt from the overlap cap are imported above
# from empty_majority_gate, the one shared definition: the
# thirteen optional categories plus Lottery and Singles Basket.
# The repetition warning counts only the categories the
# overlap cap counted, or a lawful optional halves slip
# and the overlap exempt Lottery inflate the warning.
# The categories whose builder stamps a family best line or
# priced evaluated alternative leg: Goal Rush, Corners Rush
# 10, Halves 10, Clean Sheet, and from 24 Dec 2026 EV+ Six,
# Lottery ticket and Value Picks, whose pools draw priced
# evaluated legs from every family. The corners display alias
# maps to corners_10 in empty_majority_gate, so it names the
# same category, never a fifth family one.
FAMILY_ALT_CATEGORIES = frozenset({
    "goal_rush", "corners_10", "corners_rush_10",
    "halves_10", "clean_sheet", "ev_plus_six",
    "lottery_ticket", "value_picks"})
# The five Best 40 rows draw from the persisted engine pools,
# so a leg from the engine Arbiter did not choose is an
# alternative leg beside the signed final by design. It
# proves itself with the same board pick, slip leg and
# reason triple, never by category name alone.
BEST40_ALT_CATEGORIES = frozenset({
    "oracle_best_40", "goat_best_40", "oracle_goat_best_40",
    "agreement_best_40", "arbiter_best_40"})
# Claim fields the shared Lottery admission definition reads.
# The board row is the final record for the same leg identity,
# so a claim field the row carries always wins over the leg
# copy. The leg supplies only a claim field the row does not
# carry, for example a missing implied probability, plus the
# booking safety label itself and the booked odds. A forged
# good leg beside a contradicting row therefore fails the
# fence on the row numbers, never passes on its own numbers.
_ROW_CLAIM_KEYS = (
    "market", "specifier", "outcome", "confidence", "c_hat",
    "confidence_calibrated", "implied_prob", "lb_ev",
    "lb_basis", "lb_chance", "p_push", "p_push_pct", "p_draw",
    "evidence_verdict", "engine_selfcheck", "goal_verifier",
    "gate_labels")
# The three row confidence fields are one claim. Whichever
# fields the row carries, the lowest of them, normalised to
# percent, is the claim the Lottery fence judges. A high
# field never covers a low twin, and the leg copy never
# covers either.
_CONFIDENCE_KEYS = ("confidence", "c_hat",
                    "confidence_calibrated")


def _confidence_percent(value):
    """One confidence field as a percent, or None.

    The shared normalisation convention from leg_parity: a
    value above one is already a percent and a value at or
    below one is a fraction, so 0.499 reads as 49.9 percent
    and 0.005 reads as one half of one percent. A field that
    is present but cannot be read as a finite number returns
    None and fails closed in the caller.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        return None
    number = float(value)
    return number if number > 1.0 else number * 100.0


def _lottery_admission_record(row, leg):
    """One record for the shared Lottery admission fence.

    Row claim fields win wherever the row carries them. Leg
    fields stand only where the row carries nothing, and the
    booking safety label and booked odds always come from
    the leg being booked. Thin data and the blocking audit
    flags fail closed from either record, so neither copy
    can clear a block the other record carries.
    """
    merged = dict(leg)
    row_confidence = [
        row[key] for key in _CONFIDENCE_KEYS
        if row.get(key) not in (None, "", [], {})]
    if row_confidence:
        # Confidence and its calibrated twins are one claim.
        # A row carrying any one of them must not leave the
        # leg copy of another standing beside it.
        for key in _CONFIDENCE_KEYS:
            merged.pop(key, None)
    for key in _ROW_CLAIM_KEYS:
        value = row.get(key)
        if value not in (None, "", [], {}):
            merged[key] = value
    if row_confidence:
        percents = [_confidence_percent(value)
                    for value in row_confidence]
        lowest = min(percents) \
            if all(p is not None for p in percents) else None
        if lowest is None or lowest < 50.0:
            # Fail closed on the lowest row field present.
            # The shared fence reads confidence first and
            # falls back to its twin, so the twins come off
            # the record and confidence carries the lowest
            # claim alone. A lowest claim at or below one
            # percent is written back as a fraction, because
            # the shared convention would otherwise read a
            # written 0.5 as fifty percent. An unreadable
            # field leaves no confidence at all, which the
            # fence names lottery_confidence_below_50.
            for key in _CONFIDENCE_KEYS:
                merged.pop(key, None)
            if lowest is not None:
                merged["confidence"] = (
                    lowest if lowest > 1.0 else lowest / 100.0)
        elif "confidence" not in merged \
                and "c_hat" not in merged:
            # The row claim stands in the calibrated field
            # alone. The shared fence reads confidence and
            # its twin, so the calibrated claim is written
            # where the fence reads it, at its normalised
            # percent. The leg copy stays cleared.
            merged["confidence"] = lowest
    for key in ("edge_suppressed", "evidence_audit_stale",
                "audit_stale"):
        if row.get(key) or leg.get(key):
            merged[key] = True
    if row.get("thin_data") or leg.get("thin_data"):
        merged["thin_data"] = True
    elif row.get("thin_data") is False \
            or leg.get("thin_data") is False:
        merged["thin_data"] = False
    for key in ("speculative_labels",
                "lottery_booking_safety_only", "odds"):
        if key in leg:
            merged[key] = leg[key]
    # Signed provenance is a row claim, never a leg copy.
    # A synthetic leg carrying a copied stamp or a parity
    # record naming signed provenance cannot survive beside
    # an unsigned final row (lane 447, 25 Dec 2026). Beside
    # a signed row, the leg parity record still judges by
    # its stored provenance and event in leg_parity.
    if leg_parity.arbiter_final(row):
        merged["arbiter_final"] = True
        if row.get("source") is not None:
            merged["source"] = row.get("source")
    else:
        merged["arbiter_final"] = False
        if merged.get("source") == "arbiter_final":
            merged.pop("source", None)
        if isinstance(merged.get("parity"), dict):
            merged["parity"] = dict(merged["parity"])
            merged["parity"]["verdict_arbiter_final"] = False
    for key in ("eventId", "event_id"):
        if row.get(key) not in (None, ""):
            merged[key] = row[key]
    return merged


def _rows(data, key="verdicts"):
    if isinstance(data, dict):
        return data.get(key) or data.get("rows") or []
    return data or []


def _categories(slips):
    if isinstance(slips, dict):
        cats = slips.get("categories") or slips
        if isinstance(cats, dict):
            return cats
    return {}


def _legs(info):
    if isinstance(info, dict):
        return info.get("legs") or []
    return []



def _native_leg_refused(leg):
    """Marked unlawful native leg, rederived not trusted.

    Security review, 2 Jan 2027: counters apply the same
    marked refusal rules as projection and booking: the
    real banned direction rule, mapped or unknown chance
    provenance, a gate failure stamp, and player shots
    by story or market. The one lawful exception, Both
    Halves Under 1.5 No, counts.
    """
    if leg.get("gate_fail"):
        return True
    # Bounded identity text and lawful identity, 2 Jan
    # 2027 review: booking bounds identity at 256
    # characters and judges the canonical allowlist for
    # the stamped story.
    for _field in ("market", "specifier", "outcome",
                   "eventId", "event_id"):
        _value = leg.get(_field)
        if type(_value) is str and len(_value) > 256:
            return True
    _odds = leg.get("odds")
    if _odds is not None:
        # Safe numeric judgement, 2 Jan 2027 review: a
        # huge integer odds crashed float conversion and
        # infinite odds claimed while booking refuses.
        if isinstance(_odds, bool) or not isinstance(
                _odds, (int, float)) or (
                type(_odds) is int
                and abs(_odds) > 10 ** 6):
            return True
        import math as _math
        if not _math.isfinite(float(_odds)) or not (
                1.0 < float(_odds) <= 10 ** 6):
            return True
    for _chance_name in ("p_stats", "p_stats_win"):
        if _chance_name in leg:
            _chance = leg.get(_chance_name)
            if isinstance(_chance, bool) or not isinstance(
                    _chance, (int, float)) or (
                    type(_chance) is int
                    and abs(_chance) > 1):
                return True
            import math as _math
            if not _math.isfinite(float(_chance)) or not (
                    0.0 < float(_chance) <= 1.0):
                return True
    if leg.get("story") or "chance_provenance" in leg:
        try:
            from oracle_native_slips import (
                STORIES, _identity_allowlisted)
            if leg.get("story"):
                _lawful = _identity_allowlisted(
                    leg.get("market") or "",
                    leg.get("outcome") or "",
                    leg.get("specifier") or "",
                    leg.get("story"))
            else:
                _lawful = any(_identity_allowlisted(
                    leg.get("market") or "",
                    leg.get("outcome") or "",
                    leg.get("specifier") or "", _candidate)
                    for _candidate in STORIES)
            if not _lawful:
                return True
        except Exception:
            return True
    # Identity line disagreement, 2 Jan 2027 review: a
    # specifier total beside a different outcome line
    # names two selections and booking refuses it.
    import re as _re
    _total = _re.search(
        r"total=([0-9]+(?:\.[0-9]+)?)",
        str(leg.get("specifier") or ""))
    _line = _re.search(
        r"\b(?:Over|Under)\s+([0-9]+(?:\.[0-9]+)?)\b",
        str(leg.get("outcome") or ""))
    if _total and _line and float(_total.group(1)) \
            != float(_line.group(1)):
        return True
    if "chance_provenance" in leg:
        try:
            from oracle_native_slips import (
                NATIVE_CHANCE_PROVENANCE)
        except Exception:
            return True
        if leg.get("chance_provenance") != \
                NATIVE_CHANCE_PROVENANCE:
            return True
    if str(leg.get("story") or "").strip().upper() \
            == "PLAYER_SHOTS":
        return True
    if "player" in str(leg.get("market") or "").lower():
        return True
    try:
        from oracle_native_slips import (
            _bookable_leg, banned_direction)
        if banned_direction(
                leg.get("market") or "",
                leg.get("outcome") or "",
                leg.get("specifier") or ""):
            return True
        # Pricing basis and simulated fixture refusal,
        # 2 Jan 2027 review: the bookable pool gate
        # judges story and market together.
        probe = dict(leg)
        if not probe.get("eventId"):
            probe["eventId"] = probe.get("event_id")
        if not _bookable_leg(probe):
            return True
        # Identity, chance and odds recheck, 2 Jan 2027
        # review: duplicate identity disagreement with
        # book_as or bookAs, invalid chance and invalid
        # odds refuse in projection and booking, so the
        # counters judge the same recheck.
        if not any(name in probe for name in (
                "book_as", "bookAs", "p_stats",
                "p_stats_win")):
            return False
        _camel = probe.get("bookAs")
        if isinstance(_camel, dict):
            for _field, _top in (
                    ("market_name", probe.get("market")),
                    ("specifier", probe.get("specifier") or ""),
                    ("selection_desc", probe.get("outcome"))):
                _value = _camel.get(_field)
                if not isinstance(_value, str) \
                        or _value.strip().lower() != str(
                            _top or "").strip().lower():
                    return True
        from oracle_native_slips import _family_leg_lawful
        if not isinstance(probe.get("book_as"), dict) \
                and isinstance(probe.get("bookAs"), dict):
            probe["book_as"] = probe["bookAs"]
        return not _family_leg_lawful(probe)
    except Exception:
        return True



def _native_row_legs(raw_legs, category):
    """Claim legs of one native row, or None refusing whole.

    Security review, 2 Jan 2027: filtering a refused leg
    and claiming the lawful remainder counted coverage
    for a row booking holds whole. Any refused,
    malformed, over cap or duplicate leg refuses the
    whole row, exactly as projection and booking treat
    it. A category and story mismatch refuses too.
    """
    if not isinstance(raw_legs, (list, tuple)) \
            or len(raw_legs) > 50:
        return None
    kind_story = {"STATS_CARDS": "CARDS",
                  "STATS_FOULS": "FOULS",
                  "STATS_OFFSIDES": "OFFSIDES"}.get(category)
    legs = []
    for leg in raw_legs:
        if not isinstance(leg, dict):
            return None
        if kind_story and str(leg.get("story") or "") \
                .strip().upper() != kind_story:
            return None
        if _native_leg_refused(leg):
            return None
        legs.append(leg)
    identities = [
        (str(leg.get("event_id") or leg.get("eventId") or ""),
         str(leg.get("market") or ""),
         str(leg.get("specifier") or ""),
         str(leg.get("outcome") or "")) for leg in legs]
    if len(set(identities)) != len(identities):
        return None
    import math as _math
    _combined = 1.0
    for leg in legs:
        _value = leg.get("odds")
        if isinstance(_value, (int, float)) and not isinstance(
                _value, bool):
            _combined *= float(_value)
            if not _math.isfinite(_combined):
                return None
    return legs

def _booking_eligible_refused(value):
    if value is False:
        return True
    if type(value) in (int, float) and value == 0:
        return True
    return type(value) is str and value.strip().lower() in (
        "false", "no", "0")


def _native_provenance():
    try:
        from oracle_native_slips import (
            NATIVE_CHANCE_PROVENANCE)
        return NATIVE_CHANCE_PROVENANCE
    except Exception:
        return None

def _native_keys():
    try:
        from oracle_native_slips import DISPLAY
        return set(DISPLAY)
    except Exception:
        return set()


def _native_claim_legs(slips):
    """Exact claim legs from the Oracle native 25 rows.

    Native categories book through their own caller and
    journal from oracle_native_categories.json, never
    through the GOAT slips categories, so their legs never
    join booked_entries here and cannot mint twice. They
    still claim exact coverage: a signed final carried
    exactly by a bookable native row is on a slip that
    books with exact reload, the same standing a GOAT
    category leg has before booking. Only claim and alias
    emit rows, or bookable and alias projected entries,
    count. Named exception and lawful empty rows claim
    nothing, and player shots never claims.
    """
    out = []
    if not isinstance(slips, dict):
        return out
    emit = slips.get("emit63")
    rows = emit.get("rows") if isinstance(emit, dict) else None
    if not isinstance(rows, (list, tuple)):
        rows = [] if emit is not None else None
    _row_counts = {}
    for row in rows or []:
        if isinstance(row, dict) \
                and row.get("section") == "oracle_native":
            _k = str(row.get("source_key") or "")
            _row_counts[_k] = _row_counts.get(_k, 0) + 1
    _known = _native_keys()
    for row in rows or []:
        if not isinstance(row, dict) \
                or row.get("section") != "oracle_native" \
                or row.get("state") not in ("claim", "alias") \
                or row.get("source_key") == "STATS_PLAYER_SHOTS" \
                or str(row.get("source_key") or "") not in _known \
                or _row_counts.get(
                    str(row.get("source_key") or ""), 0) > 1 \
                or row.get("named_exception") \
                or row.get("census_only") \
                or row.get("print_only") \
                or ("primary_state" in row and row.get(
                    "primary_state") not in (
                        "bookable", "alias", "claim")) \
                or str(row.get("status") or "").strip().lower() in (
                    "named_exception", "print_only",
                    "census_only", "exception", "held",
                    "mapped", "lawful_empty") \
                or ("chance_provenance" in row and row.get(
                    "chance_provenance")
                    != _native_provenance()) \
                or (_booking_eligible_refused(
                    row.get("booking_eligible"))
                    and row.get("state") == "claim"):
            # Player shots never claims on any path,
            # 2 Jan 2027 security review, even under a
            # forged claim label in a stored emit.
            continue
        row_legs = _native_row_legs(
            row.get("legs"),
            str(row.get("source_key") or ""))
        if row_legs is None:
            continue
        for leg in row_legs:
            out.append((str(row.get("source_key") or ""), leg))
    if rows is not None:
        # Security review, 2 Jan 2027: an emit document
        # that judged the native rows to claim nothing is
        # final. Falling back to native_categories here
        # resurrected claims the emit had refused. The
        # fallback serves only artefacts with no emit
        # document at all.
        return out
    _entries = slips.get("native_categories")
    _entries = _entries if isinstance(
        _entries, (list, tuple)) else []
    _entry_counts = {}
    for e in _entries:
        if isinstance(e, dict):
            _k = str(e.get("category") or e.get("key") or "")
            _entry_counts[_k] = _entry_counts.get(_k, 0) + 1
    for entry in _entries:
        if not isinstance(entry, dict) \
                or entry.get("state") not in ("bookable", "alias") \
                or entry.get("named_exception") \
                or entry.get("census_only") \
                or entry.get("print_only") \
                or ("primary_state" in entry and entry.get(
                    "primary_state") not in (
                        "bookable", "alias", "claim")) \
                or str(entry.get("status") or "").strip().lower() in (
                    "named_exception", "print_only",
                    "census_only", "exception", "held",
                    "mapped", "lawful_empty"):
            continue
        key = str(entry.get("category") or "")
        if not key or key not in _known \
                or key == "STATS_PLAYER_SHOTS" \
                or _entry_counts.get(key, 0) > 1 \
                or (entry.get("key")
                    and str(entry.get("key")) != key):
            continue
        if _booking_eligible_refused(
                entry.get("booking_eligible")) \
                and entry.get("state") == "bookable":
            continue
        if "chance_provenance" in entry:
            try:
                from oracle_native_slips import (
                    NATIVE_CHANCE_PROVENANCE as _native_prov)
            except Exception:
                continue
            if entry.get("chance_provenance") != _native_prov:
                continue
        _legs = _native_row_legs(entry.get("legs"), key)
        if _legs is None:
            continue
        for leg in _legs:
            out.append((key, leg))
    return out


def _leg_key(leg):
    return (str(leg.get("event_id") or leg.get("eventId") or ""),
            str(leg.get("market") or ""),
            str(leg.get("specifier") or ""),
            str(leg.get("outcome") or ""))


def _numeric_odds(value):
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _claims_for_category(name, info):
    """Actual code claims one category would book.

    Singles Basket books separate one-leg codes, so each basket
    leg is one claim of its own. Every other category books one
    combined claim carrying its whole leg multiset. Identical
    comparison judges these actual claims, never the printed
    category sets, so a basket set equal to a combined set is
    disclosed overlap while a basket single equal to a one-leg
    combined slip is still an identical code under two names.
    """
    legs = [leg for leg in _legs(info) if isinstance(leg, dict)]
    if not legs:
        return []
    # A proven alias disclosure claims no code of its own:
    # identical sets alias the kept code, so the alias is
    # not a second actual code claim. The kept claim still
    # judges identical comparison and exact coverage.
    if isinstance(info, dict) and info.get("code_claim") is False \
            and info.get("alias_of"):
        return []
    canonical = _canonical_name(name)
    if canonical == "singles_basket":
        aliased = set()
        if isinstance(info, dict):
            for row in info.get("aliased_legs") or []:
                if isinstance(row, dict) and row.get("alias_of") \
                        and row.get("code_claim") is False:
                    aliased.add(_leg_key(row.get("leg") or {}))
        return [{
            "category": name, "canonical": canonical,
            "kind": "separate one-leg code",
            "key": (_leg_key(leg),),
            "label": "%s separate one-leg code for event %s"
                     % (name, _leg_key(leg)[0]),
        } for leg in legs if _leg_key(leg) not in aliased]
    return [{
        "category": name, "canonical": canonical,
        "kind": "combined slip",
        "key": tuple(sorted(_leg_key(leg) for leg in legs)),
        "label": "%s combined slip" % name,
    }]


# The only recorded exact exceptions this gate accepts. Thin
# data, stale audit, low odds, negative expected value, story
# disagreement and synthetic fixture coverage are never lawful
# exact exceptions by themselves, so their codes are absent
# here and fail closed. A wider exception needs Peter exact
# words recorded before execution, naming scope and expiry.
_LAWFUL_EXACT_EXCEPTION_CODES = frozenset({
    "market_gone", "no_bet", "kickoff_passed",
    "kickoff_buffer", "peter_ruling",
    # rule-map: D37 effect=exclusion
    "signed_final_lottery_fence_exception",
    "signed_final_lottery_capacity_exception"})


def _exception_time(value):
    """Parse one exception timestamp to Nigerian time, or None."""
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(
                str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    return parsed.astimezone(WAT)


def _peter_ruling_covers(record, final_key, board_time):
    """True only for a recorded Peter ruling to producer standard.

    Same standard as arbiter_producer._ruling_covers, plus the
    exact identity binding this gate exists for: decider reads
    Peter Archibong, scope names the stale audit or this event,
    expiry parses and sits after board time, the record was
    recorded at or before board time, and event, market,
    specifier and outcome are carried explicitly and match the
    signed final exactly. A self-authored record with scope
    anything, an expired or unparseable expiry, or no decider
    covers nothing, so no downstream record erases a signed
    final by naming itself a ruling.
    """
    if str(record.get("decider") or "").strip() \
            != "Peter Archibong":
        return False
    scope = str(record.get("scope") or "").strip()
    if not scope or ("stale audit" not in scope.lower()
                     and final_key[0] not in scope):
        return False
    identity = (
        str(record.get("event_id")
            or record.get("eventId") or ""),
        str(record.get("market") or ""),
        record.get("specifier"),
        str(record.get("outcome") or ""))
    if identity[0] != final_key[0] \
            or identity[1] != final_key[1] \
            or identity[2] is None \
            or str(identity[2]) != final_key[2] \
            or identity[3] != final_key[3]:
        return False
    expiry = _exception_time(
        record.get("expiry_wat") or record.get("expiry")
        or record.get("expires_at"))
    recorded = _exception_time(
        record.get("recorded_at_wat")
        or record.get("recorded_at"))
    if expiry is None or recorded is None \
            or board_time is None:
        return False
    return recorded <= board_time < expiry


# rule-map: D37 effect=exclusion lines=3
_LOTTERY_FENCE_REASONS = frozenset({
    "lottery_odds_out_of_band", "lottery_confidence_below_50",
    "lottery_lb_ev_below_floor", "lottery_thin_data"})


def _valid_lottery_fence_exception(record, final, row):
    """Independently prove Peter D37 exception, never trust
    a self-authored record: exact identity, real fence
    reasons, and recomputed below-clean fence failure."""
    if not isinstance(record, dict):
        return False
    reasons = record.get("reasons") or []
    # rule-map: D37 effect=exclusion
    if not isinstance(reasons, list) or not reasons \
            or not all(isinstance(r, str) for r in reasons) \
            or not set(reasons) <= _LOTTERY_FENCE_REASONS:
        return False
    ident = record.get("exact_identity")
    if not isinstance(ident, dict):
        return False
    final_key = _leg_key(final)
    rec_key = (str(ident.get("event_id") or ident.get("eventId") or ""),
               str(ident.get("market") or ""),
               str(ident.get("specifier") or ""),
               str(ident.get("outcome") or ""))
    if rec_key != final_key:
        return False
    # Recompute from the canonical builder leg, the same probe
    # builder, population and fresh census use.
    verdict = dict(row) if isinstance(row, dict) else {}
    verdict["eventId"] = final_key[0]
    verdict["market"] = final_key[1]
    verdict["specifier"] = final_key[2]
    verdict["outcome"] = final_key[3]
    verdict["arbiter_final"] = True
    arbiter = verdict.get("arbiter") \
        if isinstance(verdict.get("arbiter"), dict) else {}
    if isinstance(final, dict) and final.get("probability") is not None:
        stamp = arbiter.get("final_pick") \
            if isinstance(arbiter.get("final_pick"), dict) else {}
        try:
            import leg_parity as _lp
            if _lp.final_stamp_disagrees(stamp, final):
                return False
        except Exception:  # noqa: BLE001 - fail closed
            return False
        if not stamp:
            verdict["arbiter"] = dict(
                arbiter, final_pick=dict(final))
    try:
        import leg_parity as _parity
        leg = _parity.exact_final_leg(verdict)
        # rule-map: D37 effect=exclusion
        exc = _parity.signed_final_lottery_fence_exception(
            leg, verdict)
    except Exception:  # noqa: BLE001 - fail closed
        return False
    return bool(exc and set(exc.get("reasons") or []) == set(reasons))


def _lottery_capacity_counts(slips,
                             signed_final_identities=None):
    """Lottery leg count and sole exact leg count from slips.

    A Lottery leg is sole exact coverage only when its
    stamped exact final identity matches itself, that
    identity is one of the signed final identities passed
    in, and it appears on no other category leg. Each
    signed final identity counts once. A leg that stamps
    its own identity with no signed final behind it proves
    nothing, so fifty self-stamped legs cannot fake a full
    ticket. Gen1217 replay, 2 Jan 2027: sixty below floor
    finals passed the Lottery fence for fifty seats, every
    seat sole exact.
    """
    signed = {tuple(identity) for identity in
              (signed_final_identities or [])}
    categories = _categories(slips)
    lottery = []
    appearances = {}
    for name, info in categories.items():
        info = info if isinstance(info, dict) else {}
        # Basket singles and alias legs are exact homes too,
        # mirroring the census recount proof, lane C
        # 2 Jan 2027.
        category_legs = list(_legs(info))
        for single in info.get("singles") or []:
            if isinstance(single, dict):
                category_legs.extend(single.get("legs") or [])
        for aliased in info.get("aliased_legs") or []:
            if isinstance(aliased, dict) and isinstance(
                    aliased.get("leg"), dict):
                category_legs.append(aliased["leg"])
        seated_count = len(_legs(info))
        for index, leg in enumerate(category_legs):
            if not isinstance(leg, dict):
                continue
            key = _leg_key(leg)
            appearances.setdefault(key, []).append(name)
            if _canonical_name(name) == "lottery_ticket" \
                    and index < seated_count:
                lottery.append(leg)
    sole = 0
    counted = set()
    for leg in lottery:
        ident = leg.get("exact_final_identity")
        if not isinstance(ident, dict):
            continue
        key = (str(ident.get("event_id")
                   or ident.get("eventId") or ""),
               str(ident.get("market") or ""),
               str(ident.get("specifier") or ""),
               str(ident.get("outcome") or ""))
        if key == _leg_key(leg) and key in signed \
                and key not in counted and len(
                    appearances.get(key) or []) == 1:
            counted.add(key)
            sole += 1
    return len(lottery), sole


def _valid_lottery_capacity_exception(
        record, final, row, slips,
        signed_final_identities=None):
    """Independently prove the Lottery capacity exception.

    Exact identity, the recorded capacity proof, a Lottery
    ticket full at fifty sole exact legs recomputed from
    the slips, and a below clean floor final passing the
    Lottery fence recomputed from the canonical leg. A
    self-authored record beside a ticket with any lawful
    seat, swap or displacement proves nothing.
    """
    if not isinstance(record, dict):
        return False
    if record.get("reasons") != [
            "lottery_capacity_full_sole_exact"]:
        return False
    if record.get("lottery_leg_count") != 50 \
            or record.get("lottery_sole_exact_leg_count") != 50:
        return False
    leg_count, sole_count = _lottery_capacity_counts(
        slips, signed_final_identities)
    if (leg_count, sole_count) != (50, 50):
        return False
    ident = record.get("exact_identity")
    if not isinstance(ident, dict):
        return False
    final_key = _leg_key(final)
    rec_key = (str(ident.get("event_id")
                   or ident.get("eventId") or ""),
               str(ident.get("market") or ""),
               str(ident.get("specifier") or ""),
               str(ident.get("outcome") or ""))
    if rec_key != final_key:
        return False
    verdict = dict(row) if isinstance(row, dict) else {}
    verdict["eventId"] = final_key[0]
    verdict["market"] = final_key[1]
    verdict["specifier"] = final_key[2]
    verdict["outcome"] = final_key[3]
    verdict["arbiter_final"] = True
    arbiter = verdict.get("arbiter") \
        if isinstance(verdict.get("arbiter"), dict) else {}
    if isinstance(final, dict) \
            and final.get("probability") is not None:
        stamp = arbiter.get("final_pick") \
            if isinstance(arbiter.get("final_pick"), dict) else {}
        try:
            import leg_parity as _lp
            if _lp.final_stamp_disagrees(stamp, final):
                return False
        except Exception:  # noqa: BLE001 - fail closed
            return False
        if not stamp:
            verdict["arbiter"] = dict(
                arbiter, final_pick=dict(final))
    try:
        import leg_parity as _parity
        leg = _parity.exact_final_leg(verdict)
        exc = _parity.signed_final_lottery_capacity_exception(
            leg, verdict, lottery_leg_count=leg_count,
            lottery_sole_exact_leg_count=sole_count)
    except Exception:  # noqa: BLE001 - fail closed
        return False
    return exc is not None


def _lawful_exact_exception(final, row, now=None):
    """One recorded lawful exception for a signed final, or None.

    The exception record must name a lawful code and bind to
    the exact final identity wherever it carries identity
    fields. A market gone record must carry its proof stamp,
    checked time, snapshot identity or reason code, because a
    gone market is proven from bound market evidence, never
    assumed. A Peter ruling record must meet the recorded
    ruling standard in _peter_ruling_covers. A No bet row with
    a named reason never enters the slip pool, so it stands as
    its own recorded exception.
    """
    board_time = _exception_time(now) if now is not None \
        else datetime.now(WAT)
    candidates = []
    for source in (final, row):
        if isinstance(source, dict):
            for _row in source.get(
                    "exact_named_exceptions") or []:
                if isinstance(_row, dict):
                    candidates.append(_row)
        if not isinstance(source, dict):
            continue
        for key in ("exact_exception", "lawful_exception",
                    "arbiter_exception"):
            value = source.get(key)
            if isinstance(value, dict):
                candidates.append(value)
    final_key = _leg_key(final)
    for record in candidates:
        code = str(record.get("code") or record.get("exception_code") or "").strip().lower()
        if code not in _LAWFUL_EXACT_EXCEPTION_CODES:
            continue
        identity = (
            str(record.get("event_id")
                or record.get("eventId") or final_key[0]),
            str(record.get("market") or final_key[1]),
            str(record.get("specifier") or final_key[2]),
            str(record.get("outcome") or final_key[3]))
        if identity != final_key:
            continue
        if code == "market_gone" and not (
                record.get("checked_at")
                or record.get("snapshot_id")
                or record.get("reason_code")):
            continue
        if code == "peter_ruling" and not _peter_ruling_covers(
                record, final_key, board_time):
            continue
        if code in ("no_bet", "kickoff_passed",
                    "kickoff_buffer") and not (
                record.get("reason")
                or record.get("reason_code")):
            continue
        # rule-map: D37 effect=exclusion
        if code == "signed_final_lottery_fence_exception" \
                and not _valid_lottery_fence_exception(
                    record, final, row):
            continue
        if code == "signed_final_lottery_capacity_exception":
            # Capacity proves only against the slips ticket,
            # in _builder_named_exception. A record riding
            # the final or row alone proves nothing here.
            continue
        return record
    if isinstance(row, dict) \
            and row.get("verdict") != "SELECTION" \
            and (row.get("no_bet_reason")
                 or row.get("no_bet_reason_code")):
        return {"code": "no_bet",
                "reason": row.get("no_bet_reason")
                or row.get("no_bet_reason_code")}
    return None


def _builder_refusal_reasons(slips, record, event_id):
    """Refusal reasons the builder recorded for one final.

    The exact coverage record rides the slips document at top
    level or stamped on one category, and the producer census
    carries the same uncovered rows. Reasons are read from
    whichever bound record is present and never invented.
    """
    sources = []
    if isinstance(slips, dict):
        sources.append(slips.get("exact_final_coverage"))
        for info in _categories(slips).values():
            if isinstance(info, dict):
                sources.append(info.get("exact_final_coverage"))
    if isinstance(record, dict):
        sources.append(record.get("exact_final_coverage"))
        population = ((record.get("reconciliation") or {})
                      .get("category_population") or {})
        sources.append(population.get("exact_coverage_record"))
        sources.append({"exact_uncovered":
                        population.get("exact_uncovered")})
    reasons = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        for entry in source.get("exact_uncovered") or []:
            if not isinstance(entry, dict) \
                    or str(entry.get("event_id") or "") \
                    != str(event_id):
                continue
            for reason in entry.get("reasons") or []:
                if str(reason) not in reasons:
                    reasons.append(str(reason))
            refusals = entry.get("category_refusals") or {}
            if isinstance(refusals, dict):
                for category in sorted(refusals):
                    for reason in refusals[category] or []:
                        named = "%s: %s" % (category, reason)
                        if named not in reasons \
                                and str(reason) not in reasons:
                            reasons.append(named)
            if entry.get("reason") \
                    and str(entry["reason"]) not in reasons:
                reasons.append(str(entry["reason"]))
    return reasons


def _builder_named_exception(slips, record, event_id, final=None,
                             row=None,
                             signed_final_identities=None):
    """Builder named exception for one final, or None.

    Peter 30 Dec 2026 11:02pm WAT: signed final also
    failing the Lottery fence is a named exception, never
    forced, board ships if every other gate passes."""
    sources = []
    if isinstance(slips, dict):
        sources.append(slips.get("exact_final_coverage"))
        for info in _categories(slips).values():
            if isinstance(info, dict):
                sources.append(info.get("exact_final_coverage"))
    if isinstance(record, dict):
        sources.append(record.get("exact_final_coverage"))
        population = ((record.get("reconciliation") or {})
                      .get("category_population") or {})
        sources.append(population.get("exact_coverage_record"))
        sources.append(population)
    for source in sources:
        if not isinstance(source, dict):
            continue
        for entry in source.get("exact_named_exceptions") or []:
            # rule-map: D37 effect=exclusion lines=8
            if not isinstance(entry, dict) \
                    or str(entry.get("event_id") or "") \
                    != str(event_id):
                continue
            if entry.get("exception_code") == \
                    "signed_final_lottery_fence_exception" \
                    and _valid_lottery_fence_exception(
                        entry, final or {"event_id": event_id},
                        row):
                return entry
            if entry.get("exception_code") == \
                    "signed_final_lottery_capacity_exception" \
                    and _valid_lottery_capacity_exception(
                        entry, final or {"event_id": event_id},
                        row, slips, signed_final_identities):
                return entry
    return None


def _data_score(row):
    for keys in (_SCORE_KEYS, _LEGACY_SCORE_KEYS):
        scores = [float(row[key]) for key in keys
                  if isinstance(row.get(key), (int, float))
                  and not isinstance(row.get(key), bool)]
        if scores:
            return min(scores)
    return None


def _expected_thin(row):
    """Thin truth on the published basis, or None if unknown.

    Thin means the published score is below the floor, or the
    story thin flag stands. The legacy verdict score alone
    never makes a fixture thin beside a published score.
    """
    score = _data_score(row)
    if score is None and row.get("story_thin_data") is not True:
        tier = str(row.get("data_tier") or "").lower()
        if tier in ("thin", "full"):
            return tier == "thin"
        return None
    return bool(row.get("story_thin_data") is True
                or (score is not None and score < DATA_FLOOR))


def reconcile_thin(row):
    """One published data score and a thin label that agrees.

    The published score is the lowest authoritative story
    score present. The legacy verdict score is audit only and
    never lowers it. Thin means the published score is below
    the floor of forty, the story thin flag stands, or named
    statistics are missing. A published score of sixty five
    beside a legacy score of twenty five is never thin. A
    published score of zero is always thin, whatever an older
    flag said.
    """
    published = _data_score(row)
    reasons = row.get("thin_reasons") or \
        row.get("thin_data_reasons") or []
    missing = [str(reason) for reason in reasons if reason]
    thin = bool(missing) or published is None \
        or published < DATA_FLOOR \
        or row.get("story_thin_data") is True
    return {"data_score_published": published,
            "thin_data": thin, "thin_reasons": missing}


def exclusion_reason(row, in_slips):
    """One plain reason for every fixture, before booking."""
    if in_slips:
        return "Booked on at least one slip."
    if row.get("verdict") != "SELECTION":
        return (row.get("no_bet_reason")
                or "No bet, reason recorded on verdict.")
    arbiter = row.get("arbiter") or {}
    failures = arbiter.get("gate_failures") or \
        row.get("gate_failures") or []
    labels = row.get("gate_labels") or row.get("labels") or []
    named = [str(item) for item in list(failures) + list(labels)
             if item]
    if reconcile_thin(row)["thin_data"]:
        named.append("thin_data")
    if named:
        return ("Not on a slip: "
                + ", ".join(sorted(set(named))) + ".")
    return ("Not on a slip: no category admitted this leg "
            "under approved fences.")


def _fix_dispatch(failures, warnings):
    """The dispatch sentence a reader acts on.

    Lane 110: warnings were invisible here. A board with a
    repetition warning and no failure read as a clean board
    with no fix needed, so the warning never reached the
    person dispatching fixes. Warnings now stand in the
    dispatch by code, with failures first. A warning never
    withholds the board by itself, and the sentence says so,
    but it is never hidden either.
    """
    warning_codes = sorted({
        str(warning.get("code") or "unnamed_warning")
        for warning in warnings or []
        if isinstance(warning, dict)})
    if failures:
        dispatch = ("Dispatch a fix for every named failure, "
                    "then rebuild and verify again. Never "
                    "ship a collapsed board.")
        if warning_codes:
            dispatch += (
                " Named warnings also stand and must stay "
                "printed with their fix items: %s."
                % ", ".join(warning_codes))
        return dispatch
    if warning_codes:
        return ("The board verified with named warnings that "
                "must stay printed with their fix items: %s. "
                "A warning does not withhold the board by "
                "itself, and it is not a clean board either."
                % ", ".join(warning_codes))
    return "No fix needed. The board verified."


def writing_scan(texts):
    """Writing scan over every reader text the verifier holds.

    Channel text, card text, slip names, slip notes, empty
    category reasons and leg reader text all reach a reader,
    so all of them are scanned. Internal record keys are not
    reader text and are never passed in here.

    Returns named failures. The banned dash characters and the
    shorthand labels Peter banned in reader text fail the scan.
    Full sentences in plain words pass.
    """
    failures = []
    for name, text in (texts or {}).items():
        text = str(text or "")
        for dash in BANNED_DASHES:
            if dash in text:
                failures.append({
                    "code": "writing_banned_dash",
                    "detail": "%s carries a banned dash character. "
                              "Rewrite with a comma, colon or full "
                              "stop." % name})
                break
        for token in SHORTHAND:
            if re.search(r"\b%s\b" % re.escape(token), text):
                failures.append({
                    "code": "writing_shorthand",
                    "detail": "%s carries shorthand %s. Write the "
                              "full words in a full sentence."
                              % (name, token)})
    return failures


def verify_board(rows, arbiter_record=None, slips=None,
                 board_data=None, codes=None, deliveries=None,
                 channel_text=None, now=None):
    """Verify one board from its final record. Pure, no I/O.

    Returns a dict with ok, withheld, failures and counts.
    Every failure names the fix that must be dispatched.
    """
    rows = [r for r in _rows(rows) if isinstance(r, dict)]
    record = arbiter_record or {}
    categories = _categories(slips)
    failures = []
    warnings = []

    def fail(code, detail):
        failures.append({"code": code, "detail": detail})

    def warn(code, detail):
        warnings.append({"code": code, "detail": detail})

    selections = [r for r in rows if r.get("verdict") == "SELECTION"]
    no_bets = [r for r in rows if r.get("verdict") != "SELECTION"]
    finals = record.get("final_picks") or []
    final_by_id = {str(f.get("event_id")): f for f in finals
                   if isinstance(f, dict)}
    pool = [r for r in selections
            if isinstance(r.get("arbiter"), dict)
            and r["arbiter"].get("mode") == "live"]
    eligible = [r for r in selections
                if r.get("slip_eligible") is True]

    booked_entries = []
    for name, info in categories.items():
        for leg in _legs(info):
            booked_entries.append((name, leg))
    booked_ids = {str(leg.get("event_id") or leg.get("eventId"))
                  for _name, leg in booked_entries}
    unique_booked = len(booked_ids)
    entries = len(booked_entries)
    # The repetition warning counts the categories the
    # overlap cap counted. Optional categories, Lottery and Singles
    # Basket are overlap exempt by Peter decision, so their
    # lawful repetition never inflates the warning. Category
    # identity is canonicalised first: a display name such as
    # Lottery ticket is the same exempt category as its
    # canonical name, and a display name for a core category
    # must not slip out of the scoped count either. Total
    # booked entries and unique fixtures count every
    # category for the standing coverage floor below. The
    # dictionary key is the category identity. An entry
    # category field that disagrees with its key never moves
    # the entry into or out of a scoped count. Repetition
    # binds every category that is not overlap exempt, so
    # retired and unknown category concentration still warns.
    # Core and exempt unique counts are recorded and printed
    # beside the total so concentration stays visible, but
    # neither count judges the floor on its own. Peter
    # ruling of 25 December 2026 named the repetition
    # warning and the Double Chance combined cover route
    # only. It did not name a core only coverage floor, so
    # lane 127c split that stricter floor out for a later
    # named decision instead of merging it as approved.
    canonical = {name: _canonical_name(name)
                 for name in categories}
    # Actual code claims and exact final coverage. The basket
    # expands into separate one-leg claims here, once, and
    # every later identical comparison and coverage count
    # reads this same expansion, so no surface can judge the
    # combined basket set as one code again.
    claims = []
    for claim_name, claim_info in categories.items():
        claims.extend(_claims_for_category(
            claim_name, claim_info))
    basket_sets = []
    combined_sets = []
    for set_name, set_info in categories.items():
        set_legs = [leg for leg in _legs(set_info)
                    if isinstance(leg, dict)]
        if len(set_legs) < 2:
            continue
        set_key = tuple(sorted(
            _leg_key(leg) for leg in set_legs))
        if canonical.get(set_name) == "singles_basket":
            basket_sets.append((set_name, set_key))
        else:
            combined_sets.append((set_name, set_key))
    singles_basket_overlaps = []
    for basket_name, basket_key in basket_sets:
        for combined_name, combined_key in combined_sets:
            if basket_key != combined_key:
                continue
            disclosure = (
                "Singles Basket category %s books %d separate "
                "one-leg codes. Category %s books the same %d "
                "legs as one combined slip. No identical code "
                "is sold under two names, because separate "
                "one-leg codes are a different claim from a "
                "combined slip. The category sets look "
                "duplicated, and that overlap is disclosed "
                "here, never hidden."
                % (basket_name, len(basket_key), combined_name,
                   len(combined_key)))
            singles_basket_overlaps.append({
                "basket_category": basket_name,
                "combined_category": combined_name,
                "leg_count": len(basket_key),
                "disclosure": disclosure})
            warn("singles_basket_overlap_disclosed", disclosure)
    native_claims = _native_claim_legs(slips)
    leg_keys_present = {
        _leg_key(leg) for _name, leg in booked_entries
        if isinstance(leg, dict)}
    leg_keys_present.update(
        _leg_key(leg) for _name, leg in native_claims)
    fixture_categories = {}
    for entry_name, entry_leg in booked_entries + native_claims:
        if not isinstance(entry_leg, dict):
            continue
        entry_event = str(entry_leg.get("event_id")
                          or entry_leg.get("eventId") or "")
        reached = fixture_categories.setdefault(entry_event, [])
        if entry_name not in reached:
            reached.append(entry_name)
    row_by_event = {
        str(r.get("eventId") or r.get("event_id") or ""): r
        for r in rows}
    signed_finals = []
    seen_signed_ids = set()
    for final in finals:
        if not isinstance(final, dict):
            continue
        final_id = str(final.get("event_id")
                       or final.get("eventId") or "")
        if not final_id or final_id in seen_signed_ids \
                or not final.get("market") \
                or not final.get("outcome"):
            continue
        seen_signed_ids.add(final_id)
        signed_finals.append(final)
    exact_covered_ids = []
    fixture_covered_ids = []
    synthetic_only_ids = []
    exact_exception_ids = []
    exact_uncovered = []
    for final in signed_finals:
        final_id = str(final.get("event_id")
                       or final.get("eventId") or "")
        if final_id in fixture_categories:
            fixture_covered_ids.append(final_id)
        if _leg_key(final) in leg_keys_present:
            exact_covered_ids.append(final_id)
            continue
        exception = _lawful_exact_exception(
            final, row_by_event.get(final_id), now=now) \
            or _builder_named_exception(
                slips, record, final_id, final,
                row_by_event.get(final_id),
                signed_final_identities={
                    _leg_key(signed)
                    for signed in signed_finals})
        if exception is not None:
            exact_exception_ids.append(final_id)
            continue
        if final_id in fixture_categories:
            synthetic_only_ids.append(final_id)
        exact_uncovered.append(final)
    exact_coverage = {
        "signed_finals": len(signed_finals),
        "fixture_covered_finals": len(fixture_covered_ids),
        "exact_covered_finals": len(exact_covered_ids),
        "synthetic_only_finals": len(synthetic_only_ids),
        "exact_uncovered_finals": len(exact_uncovered),
        "exact_exception_finals": len(exact_exception_ids),
        "signed_event_ids": [
            str(f.get("event_id") or f.get("eventId") or "")
            for f in signed_finals],
        "fixture_covered_event_ids": fixture_covered_ids,
        "exact_covered_event_ids": exact_covered_ids,
        "synthetic_only_event_ids": synthetic_only_ids,
        "exact_uncovered_event_ids": [
            str(f.get("event_id") or f.get("eventId") or "")
            for f in exact_uncovered],
        "exact_exception_event_ids": exact_exception_ids,
    }
    core_categories = frozenset(CORE_CATEGORIES) - \
        OVERLAP_EXEMPT_CATEGORIES
    scoped_entries = [
        leg for name, leg in booked_entries
        if canonical.get(name, name)
        not in OVERLAP_EXEMPT_CATEGORIES]
    core_entries = [
        leg for name, leg in booked_entries
        if canonical.get(name, name) in core_categories]
    exempt_entries = [
        leg for name, leg in booked_entries
        if canonical.get(name, name)
        in OVERLAP_EXEMPT_CATEGORIES]
    scoped_unique = len({
        str(leg.get("event_id") or leg.get("eventId"))
        for leg in scoped_entries})
    core_unique = len({
        str(leg.get("event_id") or leg.get("eventId"))
        for leg in core_entries})
    exempt_unique = len({
        str(leg.get("event_id") or leg.get("eventId"))
        for leg in exempt_entries})
    ratio = (len(scoped_entries) / scoped_unique
             if scoped_unique else 0.0)

    counts = {
        "fixtures": len(rows), "selections": len(selections),
        "no_bets": len(no_bets), "arbiter_finals": len(finals),
        "pool": len(pool), "eligible": len(eligible),
        "booked_entries": entries, "unique_booked": unique_booked,
        "core_unique_booked": core_unique,
        "exempt_unique_booked": exempt_unique,
        "repetition_entries": len(scoped_entries),
        "repetition_unique": scoped_unique,
        "repetition_ratio": round(ratio, 3),
        "categories": len(categories),
        "empty_categories": sum(
            1 for info in categories.values() if not _legs(info)),
        "signed_finals": exact_coverage["signed_finals"],
        "fixture_covered_finals":
            exact_coverage["fixture_covered_finals"],
        "exact_covered_finals":
            exact_coverage["exact_covered_finals"],
        "synthetic_only_finals":
            exact_coverage["synthetic_only_finals"],
        "exact_uncovered_finals":
            exact_coverage["exact_uncovered_finals"],
        "exact_exception_finals":
            exact_coverage["exact_exception_finals"],
        "actual_code_claims": len(claims),
        "singles_basket_overlaps": len(singles_basket_overlaps),
    }

    if len(selections) + len(no_bets) != len(rows):
        fail("counts_do_not_reconcile",
             "Selections plus No bet rows do not sum to fixtures. "
             "Fix the final record before booking.")
    if board_data:
        header = (board_data.get("header") or {}).get("counts") or {}
        card_sum = sum(int(header.get(k) or 0) for k in (
            "slip_eligible", "watchlist", "no_bets", "started"))
        if header and card_sum != len(rows):
            fail("card_counts_do_not_reconcile",
                 "Board card counts sum to %d beside %d fixtures. "
                 "Rebuild the cards from the same final record."
                 % (card_sum, len(rows)))
        if header and int(header.get("fixtures") or 0) != len(rows):
            fail("card_fixture_count_stale",
                 "Board cards count %s fixtures beside %d final "
                 "rows. The cards are stale. Rebuild them from "
                 "the same final record."
                 % (header.get("fixtures"), len(rows)))

    coverage_base = max(len(eligible), len(pool))
    # Standing merged floor, restored by lane 127c: unique
    # fixtures across every category judge coverage, as
    # they did on main before lane 110. A true collapse
    # under this floor still fails hard. The core and
    # exempt counts print inside the failure sentence so a
    # reader can see where the cover sits, and a future
    # core only floor needs its own named Peter decision.
    if coverage_base >= 10 and unique_booked < math.ceil(
            coverage_base * COVERAGE_FLOOR_SHARE):
        fail("slip_coverage_collapsed",
             "Only %d unique fixtures reached the slips from "
             "%d eligible selections, with %d unique fixtures "
             "in overlap bound core slips and %d unique "
             "fixtures in overlap exempt categories. "
             "The core and exempt counts are diagnostic only "
             "and are not a gate. The standing coverage "
             "floor judges unique fixtures across every "
             "category together. "
             "Coverage collapsed. Fix slip filling before "
             "booking, never pad."
             % (unique_booked, coverage_base, core_unique,
                exempt_unique))
    if scoped_unique and ratio > REPETITION_RATIO_WARNING_CEILING:
        # Peter ruling at 04:30 Nigerian time on
        # 25 December 2026, approved narrowly: discarding the
        # overlap cap includes this Arbiter verifier ceiling,
        # so repetition above the ceiling is a printed
        # warning with plain counts and a fix item, never a
        # withheld board by itself. A true coverage collapse
        # still fails hard under the coverage floor above,
        # and identical leg sets still fail hard below.
        warn("slip_repetition_high",
             "Overlap bound slips carry %d entries over %d "
             "unique fixtures, a repetition ratio of %.2f, "
             "above the %.2f warning ceiling. The same "
             "fixtures repeat instead of covering the board. "
             "Optional, Lottery and Singles Basket repetition "
             "is overlap exempt and is not counted here. Fix "
             "item: widen core slip filling across the "
             "eligible pool. Core slips cover %d unique "
             "fixtures and overlap exempt categories cover "
             "%d unique fixtures. The core and exempt "
             "counts are diagnostic only and are not a "
             "gate. The standing coverage floor judges "
             "unique fixtures across every category "
             "together. This warning never withholds "
             "the board by itself."
             % (len(scoped_entries), scoped_unique, ratio,
                REPETITION_RATIO_WARNING_CEILING, core_unique,
                exempt_unique))

    for row in rows:
        name = "%s against %s" % (row.get("home"), row.get("away"))
        stamp = row.get("slip_eligible")
        arbiter_stamp = row.get("arbiter") \
            if isinstance(row.get("arbiter"), dict) else {}
        # The stamp is derived in one place for selection and
        # No bet rows alike, and a No bet row derives false.
        # An undecided stamp beside a reason and a final pick
        # is still unstamped: Jordan against Lebanon reached
        # this verifier undecided on 30 December 2026 and
        # withheld the board.
        if not isinstance(stamp, bool):
            fail("eligibility_unstamped",
                 "%s has no eligibility stamp. Derive the stamp "
                 "in one place for selection and No bet rows."
                 % name)
        if row.get("verdict") != "SELECTION" and stamp is True:
            fail("no_bet_stamped_eligible",
                 "%s is No bet and stamped slip eligible. A No "
                 "bet row is never slip eligible." % name)
        score = _data_score(row)
        tier = str(row.get("data_tier") or "").lower()
        expected_row_thin = _expected_thin(row)
        if expected_row_thin is not None and isinstance(
                row.get("thin_data"), bool):
            if bool(row["thin_data"]) != expected_row_thin:
                fail("thin_truth_mismatch",
                     "%s has published data score %s out of "
                     "one hundred and thin stamp %s. Thin truth "
                     "comes from the published story score and "
                     "the story thin flag, never the legacy "
                     "verdict score preserved for audit."
                     % (name,
                        ("%.0f" % score) if score is not None
                        else "not recorded",
                        row["thin_data"]))
        if tier in ("thin", "full") and isinstance(
                row.get("thin_data"), bool):
            if bool(row["thin_data"]) != (tier == "thin"):
                fail("thin_tier_mismatch",
                     "%s has data tier %s and thin stamp %s."
                     % (name, tier, row["thin_data"]))
        final = final_by_id.get(str(row.get("eventId")))
        if final is not None and \
                row.get("verdict") == "SELECTION":
            # Thin truth comes from the data score and tier
            # first. A same leg board row keeps its own thin
            # stamp, and the row stamp is checked against the
            # score and tier above. The final pick is checked
            # against that same truth, never against a stale
            # stamp alone.
            expected_thin = _expected_thin(row)
            if expected_thin is None:
                expected_thin = bool(row.get("thin_data"))
            if bool(final.get("thin_data")) != expected_thin:
                fail("final_thin_mismatch",
                     "%s final pick thin stamp %s beside verdict "
                     "thin truth %s. Preserve the verdict thin "
                     "truth into the final."
                     % (name, final.get("thin_data"),
                        expected_thin))
            if (str(final.get("market")) != str(row.get("market"))
                    or str(final.get("outcome"))
                    != str(row.get("outcome"))):
                fail("final_record_mismatch",
                     "%s final pick %s %s beside board row %s %s. "
                     "One final record must feed every surface."
                     % (name, final.get("market"),
                        final.get("outcome"), row.get("market"),
                        row.get("outcome")))
        if final is not None and \
                row.get("verdict") != "SELECTION":
            # The board gate keeps this fixture off the slips,
            # so the row market fields stay empty. The Arbiter
            # choice must still stand in the stamp exactly as
            # recorded, at the odds the chosen engine chose.
            stamped = arbiter_stamp.get("final_pick")
            if isinstance(stamped, dict) and (
                    str(stamped.get("market"))
                    != str(final.get("market"))
                    or str(stamped.get("outcome"))
                    != str(final.get("outcome"))
                    or str(stamped.get("specifier") or "")
                    != str(final.get("specifier") or "")):
                fail("final_record_mismatch",
                     "%s final pick %s %s beside Arbiter stamp "
                     "%s %s. One final record must feed every "
                     "surface."
                     % (name, final.get("market"),
                        final.get("outcome"),
                        stamped.get("market"),
                        stamped.get("outcome")))
        headline_market = row.get("headline_market")
        headline_outcome = row.get("headline_outcome")
        if row.get("verdict") == "SELECTION" \
                and headline_market and (
                str(headline_market) != str(row.get("market"))
                or str(headline_outcome) != str(row.get("outcome"))):
            fail("headline_differs_from_final",
                 "%s headline %s %s differs from the final %s %s. "
                 "The headline equals the Arbiter final, or the "
                 "divergence is named beside it."
                 % (name, headline_market, headline_outcome,
                    row.get("market"), row.get("outcome")))
        rationale = str(row.get("rationale") or "")
        if row.get("verdict") == "SELECTION" \
                and "Analysis pick:" in rationale \
                and final is not None:
            written = rationale.split("Analysis pick:", 1)[1]
            written = written.split(". Confidence")[0].strip()
            final_text = "%s %s" % (row.get("market"),
                                    row.get("outcome"))
            if not written.lower().startswith(
                    final_text.lower()) and \
                    "headline differed" not in rationale:
                fail("written_headline_differs_from_final",
                     "%s written headline %s differs from the "
                     "final %s with no named divergence."
                     % (name, written, final_text))
        if row.get("verdict") == "SELECTION" \
                and arbiter_stamp.get("mode") == "live" and (
                    arbiter_stamp.get("chosen_engine")
                    not in CHOSEN_ENGINES
                    or not isinstance(
                        arbiter_stamp.get("final_pick"), dict)):
            fail("arbiter_record_blank",
                 "%s is a selection whose Arbiter stamp "
                 "names no chosen engine pick. The Arbiter "
                 "choice must feed the slips and the "
                 "report." % name)
        trace = row.get("booking_trace")
        if not isinstance(trace, dict) or not trace.get("state"):
            fail("booking_trace_missing",
                 "%s has no selected to booked trace. Every "
                 "fixture names booked, pool, watchlist, started "
                 "or No bet with a reason." % name)
        elif trace.get("state") == "in_slip_pool" and stamp is False:
            fail("eligible_routing_contradiction",
                 "%s is traced into the slip pool and stamped "
                 "not eligible. Routing and stamp must agree."
                 % name)

    by_id = {str(r.get("eventId")): r for r in rows}
    odds_mismatch_named = set()
    for name, leg in booked_entries:
        row = by_id.get(str(leg.get("event_id")
                            or leg.get("eventId")))
        if row is None:
            fail("booked_leg_unknown_fixture",
                 "Slip %s carries a fixture with no final row."
                 % name)
            continue
        # The labelled Lottery booking safety tier is lawful
        # under the 23 December 2026 fallback: booking safety
        # fences only, clean slips unchanged, thin data and
        # NOT_SUPPORTED audit still blocked by the builder.
        # The label must ride on the leg itself. An unlabelled
        # ineligible leg, or the same label on a clean slip,
        # still fails.
        labels = leg.get("speculative_labels") or []
        labelled_lottery = (
            name == "lottery_ticket"
            and ("booking_safety_only" in labels
                 or leg.get("lottery_booking_safety_only")
                 is True))
        lottery_label = (
            labelled_lottery
            and row.get("verdict") == "SELECTION"
            and not row.get("thin_data"))
        # The label alone never carries a leg. Every labelled
        # Lottery leg is judged against the one shared
        # admission definition for the Lottery ticket,
        # whatever the eligibility stamp says, because this
        # verifier is the fence before booking and no lawful
        # labelled leg breaks the ticket sanity fence. The
        # fence reads the row claim fields wherever the row
        # carries them, with the leg supplying only fields
        # the row does not carry. Missing implied probability
        # or a missing lower bound fails closed inside that
        # definition. A labelled leg that fails it withholds
        # the board until the builder removes the leg and
        # the ticket ships short.
        lottery_safety = False
        admission_failed = False
        safety_reasons = []
        if labelled_lottery:
            merged = _lottery_admission_record(row, leg)
            admission_ok = leg_parity.slip_admission_ok(
                "lottery_ticket", merged)
            lottery_safety = lottery_label and admission_ok
            admission_failed = not admission_ok
            if admission_failed:
                safety_reasons = leg_parity.admission_reasons(
                    "lottery_ticket", merged)
        if ((row.get("verdict") != "SELECTION"
                or row.get("slip_eligible") is not True)
                and not lottery_safety) or admission_failed:
            if admission_failed:
                detail = (
                    "Slip %s books %s against %s under a "
                    "labelled Lottery booking safety stamp, "
                    "and the leg fails the shared Lottery "
                    "admission fence: %s. Remove the leg in "
                    "the builder and ship the ticket short, "
                    "never book it under the label."
                    % (name, row.get("home"), row.get("away"),
                       ", ".join(safety_reasons)
                       or "unrecorded admission failure"))
            else:
                detail = (
                    "Slip %s books %s against %s, which is "
                    "not a stamped eligible selection and "
                    "carries no lawful labelled Lottery "
                    "booking safety stamp."
                    % (name, row.get("home"), row.get("away")))
            fail("booked_leg_not_eligible", detail)
        # Odds equality binds the same leg identity only. A
        # category alternative leg, for example a three odds
        # Over 1.5 leg or a halves family best line beside a
        # different final pick, carries its own odds and its
        # own claim fields. It must prove itself: the
        # alternative stamp with board pick and slip leg
        # identities matching this row and this leg, or the
        # Tier 1 calibrated pool source on a three odds
        # category. A different leg with no proof fails by
        # name, and the same leg at moved odds still fails.
        same_leg = (
            str(leg.get("market") or "")
            == str(row.get("market") or "")
            and str(leg.get("specifier") or "")
            == str(row.get("specifier") or "")
            and str(leg.get("outcome") or "")
            == str(row.get("outcome") or ""))
        if same_leg:
            leg_odds = _numeric_odds(leg.get("odds"))
            row_odds = _numeric_odds(row.get("odds"))
            if leg_odds is not None and row_odds is not None \
                    and abs(leg_odds - row_odds) > 1e-9:
                odds_mismatch_named.add(
                    (name, str(leg.get("event_id")
                               or leg.get("eventId") or "")))
                fail("booked_leg_odds_mismatch",
                     "Slip %s odds %s beside final odds %s for "
                     "the same leg on %s against %s. The claim "
                     "fields must restamp from the final leg "
                     "odds and probability."
                     % (name, leg["odds"], row["odds"],
                        row.get("home"), row.get("away")))
            # The signed final odds bind the exact leg itself,
            # beside the board row. A row restamped to the leg
            # price never covers a leg priced away from the
            # odds the chosen engine signed. Odds drift still
            # never drops, swaps or withholds an open exact
            # leg by itself: the refreshed signed record is
            # the single source, and a leg copy priced from
            # another line fails here by name.
            signed_final = final_by_id.get(str(
                leg.get("event_id") or leg.get("eventId") or ""))
            if isinstance(signed_final, dict) \
                    and _leg_key(leg) == _leg_key(signed_final):
                final_odds = _numeric_odds(
                    signed_final.get("odds"))
                mismatch_key = (
                    name, str(leg.get("event_id")
                              or leg.get("eventId") or ""))
                if leg_odds is not None \
                        and final_odds is not None \
                        and abs(leg_odds - final_odds) > 1e-9 \
                        and mismatch_key \
                        not in odds_mismatch_named:
                    odds_mismatch_named.add(mismatch_key)
                    fail("booked_leg_odds_mismatch",
                         "Slip %s odds %s beside signed final "
                         "odds %s for the exact signed leg on "
                         "%s against %s. The exact leg claim "
                         "fields must restamp from the signed "
                         "final odds and probability, never "
                         "from another priced line."
                         % (name, leg["odds"],
                            signed_final["odds"],
                            row.get("home"), row.get("away")))
        else:
            board_pick = leg.get("board_pick") or {}
            slip_leg = leg.get("slip_leg") or {}
            # Family proof binds only the four family
            # categories, only with the family best line
            # source stamp, and only when the stamped slip
            # leg odds equal the leg odds being booked. A
            # self stamped alternative leg on a clean
            # category, or beside a moved price, is no proof.
            stamped_odds = slip_leg.get("odds")
            odds_match = (
                isinstance(stamped_odds, (int, float))
                and not isinstance(stamped_odds, bool)
                and isinstance(leg.get("odds"), (int, float))
                and not isinstance(leg.get("odds"), bool)
                and abs(float(stamped_odds)
                        - float(leg["odds"])) <= 1e-9)
            # The family source stamp must name a family. An
            # empty name after the colon proves nothing.
            sourced_from = str(leg.get("sourced_from") or "")
            family_source = (
                sourced_from.startswith(("family_best_line:",
                                         "family_priced_line:"))
                and bool(sourced_from.split(":", 1)[1].strip()))
            # Best 40 engine pool legs sit beside a different
            # signed final by design, 2 Jan 2027. The same
            # proof triple judges them: category must be one
            # of the five Best 40 rows, source must name the
            # engine pool, and board pick, slip leg, reason
            # and odds must all bind exactly below. A self
            # stamped leg on any other category proves
            # nothing here.
            best40_source = (
                name in BEST40_ALT_CATEGORIES
                and sourced_from.startswith("best40:")
                and sourced_from.split(":", 1)[1].strip()
                in ("goat", "oracle", "agreement",
                    "arbiter_final"))
            alt_proof = (
                ((name in FAMILY_ALT_CATEGORIES
                  and family_source) or best40_source)
                and odds_match
                and leg.get("is_alt") is True
                and bool(leg.get("alt_reason"))
                and str(board_pick.get("market") or "")
                == str(row.get("market") or "")
                and str(board_pick.get("specifier") or "")
                == str(row.get("specifier") or "")
                and str(board_pick.get("outcome") or "")
                == str(row.get("outcome") or "")
                and str(slip_leg.get("market") or "")
                == str(leg.get("market") or "")
                and str(slip_leg.get("specifier") or "")
                == str(leg.get("specifier") or "")
                and str(slip_leg.get("outcome") or "")
                == str(leg.get("outcome") or ""))
            # Tier 1 proof is the full triple, never the
            # outcome alone: the Over/Under market, the
            # total 1.5 specifier and the Over 1.5 outcome.
            tier1_proof = (
                name in ("three_odds", "three_odds_enhanced")
                and leg.get("sourced_from")
                == "tier1_calibrated_pool"
                and str(leg.get("market") or "") == "Over/Under"
                and str(leg.get("specifier") or "")
                == "total=1.5"
                and str(leg.get("outcome") or "") == "Over 1.5")
            confidence = leg.get("confidence")
            # Confidence must sit above zero and at most one
            # hundred. Exactly zero is no claim at all.
            has_claim = (
                isinstance(confidence, (int, float))
                and not isinstance(confidence, bool)
                and math.isfinite(float(confidence))
                and 0.0 < float(confidence) <= 100.0)
            if not ((alt_proof or tier1_proof) and has_claim):
                fail("booked_leg_alt_proof_missing",
                     "Slip %s books %s %s at odds %s for %s "
                     "against %s, beside final pick %s %s at "
                     "odds %s, with no alternative leg proof "
                     "and claim fields of its own. Stamp the "
                     "board pick, the slip leg, the reason and "
                     "the leg confidence, or book the final "
                     "leg itself."
                     % (name, leg.get("market"),
                        leg.get("outcome"), leg.get("odds"),
                        row.get("home"), row.get("away"),
                        row.get("market"), row.get("outcome"),
                        row.get("odds")))

    for name, info in categories.items():
        if not _legs(info):
            reason = (info or {}).get("empty_reason") \
                if isinstance(info, dict) else None
            if not reason:
                fail("empty_category_no_reason",
                     "Category %s ships empty with no named "
                     "reason." % name)
    # Identical comparison judges actual code claims. The
    # basket already expanded into separate one-leg claims
    # above, so a basket set equal to a combined set was
    # disclosed as overlap and never reaches this failure,
    # while a basket single equal to a one-leg combined slip,
    # two identical combined slips, and Enhanced identical to
    # 3 odds are identical actual code claims under two names
    # and hard fail. No basket exception widens to Enhanced.
    seen_claims = {}
    for claim in claims:
        code = (codes or {}).get(claim["category"]) \
            if isinstance(codes, dict) else None
        if claim["key"] in seen_claims:
            other, other_code = seen_claims[claim["key"]]
            basket_sentence = ""
            if "singles_basket" in (other["canonical"],
                                    claim["canonical"]):
                basket_sentence = (
                    " Singles Basket books separate one-leg "
                    "codes, so each basket leg was compared "
                    "as its own one-leg code claim.")
            enhanced_sentence = ""
            if {other["canonical"], claim["canonical"]} \
                    & {"three_odds_enhanced"}:
                enhanced_sentence = (
                    " Enhanced identical to 3 odds gets no "
                    "Singles Basket exception.")
            fail("identical_leg_sets_named_differently",
                 "Claims %s and %s carry an identical actual "
                 "code claim under different names%s.%s%s "
                 "Identical actual code claims are the same "
                 "code and must be named as the same slip. "
                 "Remove or refill one claim in the builder, "
                 "never sell the identical code under two "
                 "names."
                 % (other["label"], claim["label"],
                    " with codes %s and %s" % (other_code, code)
                    if code or other_code else "",
                    basket_sentence, enhanced_sentence))
        else:
            seen_claims[claim["key"]] = (claim, code)

    # Exact absence hard gate. Downstream code must not erase
    # an Arbiter-signed final: a signed identity in no slip
    # claim, with no recorded lawful exception, withholds the
    # board and names the event, the exact leg, the fixture
    # categories reached, and the builder refusal reasons.
    for final in exact_uncovered:
        final_id = str(final.get("event_id")
                       or final.get("eventId") or "")
        reached = fixture_categories.get(final_id) or []
        reasons = _builder_refusal_reasons(
            slips, record, final_id)
        overnight_sentence = ""
        if any(canonical.get(reached_name) == "overnight"
               for reached_name in reached):
            overnight_sentence = (
                " The already-booked Overnight exception is "
                "one named label exception only. It does not "
                "cure exact absence and does not widen to a "
                "same-fixture carried leg.")
        fail("exact_final_uncovered",
             "Signed Arbiter final for event %s, exact leg "
             "market %s, specifier %s, outcome %s, appears in "
             "no slip claim. Fixture categories reached: %s. "
             "Refusal reasons recorded: %s. A same-fixture "
             "synthetic or alternative leg does not cure "
             "exact absence and is never a lawful exception."
             "%s Downstream code must not watchlist, split or "
             "erase a signed final. Fix exact-final "
             "completion so the exact leg reaches a lawful "
             "slip claim, or record one lawful exception "
             "naming its proof, scope and expiry where a "
             "ruling is the exception."
             % (final_id, final.get("market"),
                final.get("specifier") or "blank specifier",
                final.get("outcome"),
                ", ".join(reached) if reached else
                "no slip category reached this fixture",
                ", ".join(reasons) if reasons else
                "none recorded, which is itself a named gap "
                "because no builder refusal reason was "
                "recorded for this final",
                overnight_sentence))

    # One chosen engine pick for every Arbiter fixture. The
    # Arbiter chooses the GOAT pick or the Oracle pick only,
    # at the odds that engine chose. It never invents a
    # market, never swaps a market and never rejects both.
    seen_final_ids = set()
    for final in finals:
        if not isinstance(final, dict):
            continue
        final_id = str(final.get("event_id") or "")
        if final_id in seen_final_ids:
            fail("duplicate_arbiter_final",
                 "Fixture %s carries more than one Arbiter "
                 "final pick. Exactly one chosen engine pick "
                 "stands for every fixture." % final_id)
        seen_final_ids.add(final_id)
        if final.get("chosen_engine") not in CHOSEN_ENGINES:
            fail("chosen_engine_missing",
                 "Fixture %s final pick names no chosen "
                 "engine. The Arbiter must choose the GOAT "
                 "pick or the Oracle pick." % final_id)
    for fixture in record.get("fixtures") or []:
        if not isinstance(fixture, dict):
            continue
        fixture_final = fixture.get("final_pick")
        if not isinstance(fixture_final, dict) or \
                fixture_final.get("chosen_engine") \
                not in CHOSEN_ENGINES:
            fail("fixture_without_chosen_pick",
                 "Fixture %s has no chosen engine pick. The "
                 "Arbiter must choose the GOAT pick or the "
                 "Oracle pick for every fixture."
                 % fixture.get("event_id"))
    summary = record.get("summary") or {}
    if arbiter_record is not None:
        if summary.get("producer_faults") is None:
            fail("producer_fault_proof_missing",
                 "The Arbiter record carries no producer "
                 "fault count, so zero producer faults is "
                 "not proven. Record the count before "
                 "booking.")
        elif int(summary["producer_faults"]) > 0:
            fail("producer_faults_present",
                 "The Arbiter record names %s producer "
                 "faults. Fix the producer before booking."
                 % summary.get("producer_faults"))
        needed = summary.get("factcheck_needed")
        ran = summary.get("factcheck_ran")
        failed = summary.get("factcheck_failed")
        if needed is None or ran is None or failed is None:
            fail("factcheck_proof_missing",
                 "The Arbiter record does not prove the "
                 "fact checks needed, the fact checks ran "
                 "and zero failed fact checks. Record all "
                 "three counts before booking.")
        elif int(failed) > 0 or int(ran) < int(needed):
            fail("factcheck_incomplete",
                 "Fact checks needed %s, fact checks ran "
                 "%s and failed fact checks %s. Every "
                 "needed fact check must run with zero "
                 "failed fact checks before booking."
                 % (needed, ran, failed))
    for fixture in record.get("fixtures") or []:
        gate_failures = (fixture.get("record") or {}).get(
            "gate_failures")
        if gate_failures and not fixture.get("final_pick"):
            fail("gate_failure_no_final",
                 "Fixture %s has gate failures %s and no final "
                 "pick. The Arbiter must still choose the GOAT "
                 "pick or the Oracle pick."
                 % (fixture.get("event_id"), gate_failures))

    seen_delivery = {}
    for entry in deliveries or []:
        if not isinstance(entry, dict):
            continue
        key = (str(entry.get("date")), str(entry.get("channel")))
        board_id = str(entry.get("board_id") or "")
        if key in seen_delivery and seen_delivery[key] != board_id \
                and not entry.get("supersedes"):
            fail("duplicate_delivery_identity",
                 "Date %s channel %s already carries board %s "
                 "beside board %s with no named supersession. "
                 "One board identity per date and channel."
                 % (key[0], key[1], seen_delivery[key], board_id))
        seen_delivery[key] = board_id

    texts = {}
    if channel_text:
        texts["channel text"] = channel_text
    for card in (board_data or {}).get("cards") or []:
        if isinstance(card, dict) and card.get("card_text"):
            texts["card %s" % card.get("fixture_id")] = \
                card["card_text"]
    # Lane 110: slip notes, empty category reasons and leg
    # reader text reach the same reader as the channel text,
    # and generated notes carried banned short field names
    # past a scan that only read channel text, card text and
    # slip names. Every reader string the verifier holds is
    # scanned under its own surface name. Internal record
    # keys, codes and identifiers are not reader text and
    # stay out of the scan.
    for name, info in categories.items():
        texts["slip name %s" % name] = name
        if not isinstance(info, dict):
            continue
        notes = info.get("notes") or []
        if isinstance(notes, str):
            notes = [notes]
        for index, note in enumerate(notes):
            if note:
                texts["slip note %s %d" % (name, index + 1)] = \
                    str(note)
        if info.get("note"):
            texts["slip note %s" % name] = str(info["note"])
        for field in ("empty_reason", "reason", "shortfall"):
            if info.get(field):
                texts["empty reason %s" % name] = \
                    str(info[field])
        for leg in _legs(info):
            for field in ("alt_reason", "label", "note",
                          "rationale", "reader_text"):
                if leg.get(field):
                    texts["leg text %s %s %s" % (
                        name,
                        leg.get("event_id")
                        or leg.get("eventId"),
                        field)] = str(leg[field])
    failures.extend(writing_scan(texts))

    exclusion_reasons = {
        str(row.get("eventId") or row.get("event_id") or ""):
        exclusion_reason(
            row,
            str(row.get("eventId") or row.get("event_id") or "")
            in booked_ids)
        for row in rows}
    # Identical groups judge actual code claims too, so a
    # disclosed basket overlap never reads as an identical
    # group while a basket single equal to a one-leg combined
    # slip groups under both names.
    seen_group_claims = {}
    for claim in claims:
        names = seen_group_claims.setdefault(claim["key"], [])
        if claim["category"] not in names:
            names.append(claim["category"])
    identical_groups = [names for names in
                        seen_group_claims.values()
                        if len(names) > 1]
    return {
        "exclusion_reasons": exclusion_reasons,
        "unique_fixture_count": unique_booked,
        "eligible_selection_count": len(eligible),
        "identical_leg_set_groups": identical_groups,
        "exact_final_coverage": exact_coverage,
        "singles_basket_overlaps": singles_basket_overlaps,
        "ok": not failures,
        "withheld": bool(failures),
        "booking_allowed": not failures,
        "failures": failures,
        "warnings": warnings,
        "counts": counts,
        "fix_dispatch": _fix_dispatch(failures, warnings),
    }
