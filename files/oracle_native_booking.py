"""Oracle native booking journal and reload resolver.

Lane 4788, 28 Dec 2026, slice B of the 51 category order. Every
Oracle native entry prints held today because journal and reload
evidence has not been resolved per family. This module is that
resolver. It is pure plumbing around the imported native entries:
it mints nothing, calls no bookmaker, and holds no credential. The
mint seam stays with deterministic booking code at the slot, which
hands a minted code to journal_record_for and reload legs back to
resolve_native_booking.

Rules enforced here, in one place:

- Twenty four native kinds are booking eligible in shape.
  Peter ruled 1 Jan 2027 that NONSENIOR and TOP39_PRICE_ONLY
  book with exact reload like every other row; no print-only
  native row remains. Player shots is the one named exception,
  census-only until the player model is built after board
  proof, and never books. A code and SportyBet link still require
  journal hash match and exact reload proof.
- A journal code is claimed only when the journal leg set hash
  matches the current entry legs exactly and the booked count
  matches. A hash mismatch, a cancelled code tombstone, or a
  corrupt journal entry resolves held, never a second mint.
- Reload legs must match the entry identity set exactly, order
  free. Odds drift on reload is recorded and never drops a leg.
- An identical leg set under a second eligible name aliases to
  the first code, never a second code, TOP39_PRICE_ONLY
  included.
- Specials keep exact identity. A shots on target leg resolves
  as that market, specifier and outcome, never renamed into a
  near market and never dropped silently.
- The SportyBet link is rebuilt from the validated code through
  booking_links. A recorded link is never trusted.
- Verified means exact reload identity in this call. A journal
  verified flag alone never verifies, because the flag is a claim
  and reload legs are the proof.
- Hostile shapes hold by name, never crash and never invent an
  identity: a non-text category, market, outcome or event
  identity, a non-scalar or unbounded specifier, unbounded odds,
  a corrupt journal or slips container, and a non-list entries
  value. Exact plain type is checked before any equality, length
  or truthiness test, so a hostile value cannot raise through
  the guard itself, and the key fallback obeys the same identity
  bound as book_as. The key fallback fills a wholly missing
  identity or agrees with every part already present, never
  splicing parts from two identities, and a hostile journal
  record category holds by name. A ready row never mints beside
  a held identical row whose journal record is corrupt, carries
  no code, or matches the leg set hash while its counts or
  category mismatch.
- Work and output are bounded by the product rules: at most
  50 legs in one native category, at most 25 entries resolved
  in one call, one entry per native kind, and reload legs
  under the same leg cap. Entries past the bound are never
  iterated for leg work and never return one row each: one
  held row names the excess count, so a duplicate flood
  cannot scale row building or output memory. Combined odds
  must stay finite, so the journal builder never writes a
  record its own validator rejects. An empty reason carrying
  control, format or default ignorable characters, including
  bidi overrides, unicode line separators and invisible
  combining shapes, falls back to the honest default instead
  of printing display spoofing text. Honest combining accents
  stay lawful. An empty reason carrying six or more uppercase
  letters or digits in order, however split, also falls back:
  a codeless row never prints a readable code in its reason.
- The journal leg identity hash binds booked odds, so it cannot
  be rechecked against current legs at drifted prices. The leg
  set hash, booked count, requested count and record category
  govern the claim here. That limit is named, not hidden.
"""
import math
import re
import unicodedata

import booking_journal
import booking_links
from market_register import is_simulated_fixture
from oracle_native_slips import (
    DISPLAY, _basis_ok, _identity_allowlisted, _norm, _num,
    NATIVE_CHANCE_PROVENANCE, banned_direction,
    restrictive_native_state)

# Peter, 1 Jan 2027: no print-only native rows. The table stays
# as an empty named contract so importers and census readers
# state the count honestly as zero instead of guessing.
PRINT_ONLY = {}

# Peter, 1 Jan 2027: player shots is census-only named
# exception now, model after board proof. It emits printed in
# the 63 with no code and no link and never books.
NAMED_EXCEPTION = {
    "STATS_PLAYER_SHOTS": (
        "census-only named exception: no player model; model "
        "built after board proof"),
}

BOOKING_ELIGIBLE = tuple(
    kind for kind in DISPLAY
    if kind not in PRINT_ONLY and kind not in NAMED_EXCEPTION)

# Product bounds, lane 4903: no native slip lawfully carries
# more than 50 legs, and the resolver contract is the 25 native
# kinds in DISPLAY, one entry per kind.
MAX_NATIVE_LEGS = 50
MAX_NATIVE_ENTRIES = len(DISPLAY)

# Default ignorable code points (Unicode DerivedCoreProperties):
# assigned shapes that render as nothing, so a printed reason
# holding one can hide or reorder text around it. Named as
# ranges so the whole set is refused at once (lane 4916), not
# shape by shape as each review finds the next one. The same
# set the revised board guard refuses in slip names. Unassigned,
# private use and surrogate code points are refused by category
# in _safe_reason beside this table.
_DEFAULT_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C),
    (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D182),
    (0xE0000, 0xE0FFF),
)


def _is_default_ignorable(char):
    """True when char renders as nothing by default."""
    return any(lo <= ord(char) <= hi
               for lo, hi in _DEFAULT_IGNORABLE_RANGES)


def _text(value):
    """Whitespace-normalised exact text; callers check type."""
    return " ".join(value.split())


def _first(*values):
    """First present field value, skipping absent and empty text.

    A falsy hostile container is present, not absent: it must
    reach the identity reader and hold by name instead of
    masking the honest field behind it. No equality or
    truthiness test runs on the value itself.
    """
    for value in values:
        if value is not None and not (
                type(value) is str and value == ""):
            return value
    return None


def _identity_text(value, name):
    """Bounded plain identity text, or raise naming the part.

    A container, boolean or number is never stringified into an
    invented market or outcome identity.
    """
    if value is None:
        return ""
    if type(value) is not str or len(value) > 256:
        raise ValueError(
            "native leg %s is not plain bounded text" % name)
    return _text(value)


def _event_text(value):
    """Bounded event identity text, or raise naming the part.

    Text and a bounded integer are the lawful shapes. The bound
    is checked before any text conversion, so a huge integer
    holds by name instead of raising on conversion.
    """
    if value is None:
        return ""
    if type(value) is int:
        if abs(value) > 10 ** 18:
            raise ValueError(
                "native leg eventId is not plain bounded text")
        return str(value)
    if type(value) is not str or len(value) > 256:
        raise ValueError(
            "native leg eventId is not plain bounded text")
    return _text(value)


def _safe_reason(value, fallback):
    """Bounded plain reason text, never raw markup or a scheme.

    Control, format and default ignorable characters refuse
    the whole reason: bidi overrides, zero width and soft
    hyphen shapes, unicode line or paragraph separators, and
    invisible combining shapes such as U+034F and U+FE0F can
    visually reorder or hide printed text on the report or
    dashboard. Ordinary whitespace and honest combining
    accents stay lawful and are normalised below. A reason
    carrying six or more uppercase letters or digits in
    order, however split by spaces or filler words, also
    refuses whole: the reason is the printed field on a
    codeless row, so it must never carry a readable code
    with no link beside it. Honest reasons below that count
    stay printed.
    """
    if type(value) is not str or len(value) > 1024:
        return fallback
    if sum(1 for char in value
           if "A" <= char <= "Z" or "0" <= char <= "9") >= 6:
        return fallback
    if "<" in value or ">" in value or re.search(
            r"(?i)\b(?:javascript|data|vbscript)\s*:", value):
        return fallback
    for char in value:
        if char in "\t\n\r":
            continue
        if unicodedata.category(char) in (
                "Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") \
                or _is_default_ignorable(char):
            return fallback
    text = value
    text = " ".join(text.split())[:160].strip()
    return text or fallback


def journal_leg(leg):
    """One native leg in the booking journal leg shape.

    Identity is eventId, market, specifier and outcome, read from
    book_as when present and from plain market fields otherwise.
    Raises ValueError naming the missing part, never guessing a
    market from a fixture label.
    """
    if type(leg) is not dict:
        raise ValueError("native leg is not a record")
    book = leg.get("book_as")
    book = book if type(book) is dict else {}
    market = _identity_text(_first(
        book.get("market_name"), leg.get("market"),
        leg.get("_market")), "market")
    outcome = _identity_text(_first(
        book.get("selection_desc"), leg.get("outcome"),
        leg.get("_outcome")), "outcome")
    specifier = book.get("specifier")
    if specifier is None:
        specifier = leg.get("specifier")
    if (not market or not outcome) and type(leg.get("key")) is str:
        # The key fallback is the same identity as book_as, so
        # every part obeys the same bound. An unbounded part
        # holds by name instead of reaching the journal hash.
        # The key fills a wholly missing identity or agrees with
        # every part already present. A disagreeing present part
        # holds by name: parts from two identities never splice
        # into an identity no source stated.
        if len(leg["key"]) > 3 * 256 + 2:
            raise ValueError(
                "native leg key is not plain bounded text")
        parts = leg["key"].split("|")
        if len(parts) == 3:
            key_market = _identity_text(parts[0], "market")
            key_specifier = _identity_text(parts[1], "specifier")
            key_outcome = _identity_text(parts[2], "outcome")
            if specifier is not None and (
                    type(specifier) not in (str, int, float)
                    or (type(specifier) is str
                        and len(specifier) > 256)
                    or (type(specifier) is int
                        and abs(specifier) > 10 ** 18)
                    or (type(specifier) is float
                        and not math.isfinite(specifier))):
                raise ValueError(
                    "native leg specifier is not a plain value")
            present_specifier = "" if specifier is None else (
                _text(specifier) if type(specifier) is str
                else str(specifier))
            if (market and market != key_market) or (
                    outcome and outcome != key_outcome) or (
                    present_specifier
                    and present_specifier != key_specifier):
                raise ValueError(
                    "native leg key identity disagrees with the "
                    "identity parts already present")
            market = market or key_market
            if not present_specifier:
                specifier = key_specifier
            outcome = outcome or key_outcome
    if specifier is not None and (
            type(specifier) not in (str, int, float)
            or (type(specifier) is str
                and len(specifier) > 256)
            or (type(specifier) is int
                and abs(specifier) > 10 ** 18)
            or (type(specifier) is float
                and not math.isfinite(specifier))):
        raise ValueError(
            "native leg specifier is not a plain value")
    event_id = _event_text(_first(
        leg.get("eventId"), leg.get("event_id")))
    missing = [name for name, value in (
        ("eventId", event_id), ("market", market),
        ("outcome", outcome)) if not value]
    if missing:
        raise ValueError(
            "native leg identity is missing %s" % ", ".join(missing))
    odds = leg.get("odds")
    if type(odds) not in (str, int, float) or (
            type(odds) is int and abs(odds) > 10 ** 6) or (
            type(odds) is str and len(odds) > 32):
        odds = None
    try:
        odds = float(odds)
    except (TypeError, ValueError, OverflowError):
        odds = None
    if odds is None or not math.isfinite(odds) \
            or odds <= 1.0 or odds > 10 ** 6:
        raise ValueError("native leg odds are unpriced")
    return {
        "eventId": event_id,
        "market": market,
        "specifier": "" if specifier is None else str(specifier),
        "outcome": outcome,
        "odds": odds,
        "home": _text(leg.get("home")) if type(
            leg.get("home")) is str
            and len(leg.get("home")) <= 256 else "",
        "away": _text(leg.get("away")) if type(
            leg.get("away")) is str
            and len(leg.get("away")) <= 256 else "",
    }


def _identity(leg):
    return (leg["eventId"],
            booking_links.canonical_market_name(
                leg["market"], specifier=leg["specifier"],
                home=leg["home"], away=leg["away"]),
            leg["specifier"], leg["outcome"])


def _native_state(entry):
    """Most restrictive stamped native label, or None.

    Security review, 2 Jan 2027: conflicting labels and
    exception flags are judged together, so state
    bookable beside a non claim primary state, census
    only flag or held status never mints.
    """
    return restrictive_native_state(entry)


def _native_leg_refused(raw):
    """True when a native leg fails the builder recheck parts
    that judge identity integrity on the raw leg.

    Fresh review, 2 Jan 2027: a refused leg in a stored
    artefact resolved ready to book because the resolver
    never ran the recheck. The parts applied here are the
    ones that hold for every native leg shape the resolver
    accepts: a gate failure stamp, a duplicate identity
    field disagreeing with book_as, an invalid chance
    where chance fields or native provenance are present,
    and the canonical identity allowlist where a story is
    stamped. Banned direction is judged separately below.
    A journal shaped leg with none of those markers keeps
    the existing checks, which already judge it.
    """
    if type(raw) is not dict:
        return True
    try:
        return _native_leg_refused_checked(raw)
    except Exception:
        # A hostile shape that raises on inspection is
        # refused by name upstream, never a crash here.
        return True


def _native_leg_refused_checked(raw):
    if raw.get("gate_fail"):
        return True
    book = raw.get("book_as")
    if type(book) is dict:
        market = book.get("market_name")
        outcome = book.get("selection_desc")
        specifier = book.get("specifier")
        if specifier is None:
            specifier = ""
        if type(specifier) is not str:
            return True
        if type(market) is str and type(outcome) is str \
                and market.strip() and outcome.strip():
            for field, identity in (
                    ("market", market), ("outcome", outcome),
                    ("specifier", specifier)):
                duplicate = raw.get(field)
                if duplicate is None or duplicate == "":
                    continue
                if type(duplicate) is not str \
                        or _norm(duplicate) != _norm(identity):
                    return True
            story = raw.get("story")
            if type(story) is str and story \
                    and not _identity_allowlisted(
                        market.strip(), outcome.strip(),
                        specifier.strip(), story):
                return True
    # Canonical identity whenever native origin evidence
    # is present, 2 Jan 2027 security review: a story
    # stamped leg with book_as removed, a malformed blank
    # book_as, or a book_as identity with the story
    # removed escaped the allowlist and booked a banned
    # identity the narrower rule misses.
    _story = raw.get("story")
    _has_story = type(_story) is str and bool(_story.strip())
    if _has_story or "chance_provenance" in raw or type(
            raw.get("book_as")) is dict:
        if type(book) is dict and not (
                type(book.get("market_name")) is str
                and book.get("market_name").strip()
                and type(book.get("selection_desc")) is str
                and book.get("selection_desc").strip()):
            return True
        if type(book) is dict:
            _market = book["market_name"].strip()
            _outcome = book["selection_desc"].strip()
            _spec = str(book.get("specifier") or "").strip()
        else:
            _market = str(raw.get("market") or "").strip()
            _outcome = str(raw.get("outcome") or "").strip()
            _spec = str(raw.get("specifier") or "").strip()
        if _has_story:
            if not _identity_allowlisted(
                    _market, _outcome, _spec, _story):
                return True
        else:
            from oracle_native_slips import STORIES
            if not any(_identity_allowlisted(
                    _market, _outcome, _spec, _candidate)
                    for _candidate in STORIES):
                return True
    if "chance_provenance" in raw and raw.get(
            "chance_provenance") != NATIVE_CHANCE_PROVENANCE:
        return True
    if "chance_provenance" in raw or "p_stats" in raw \
            or "p_stats_win" in raw:
        chance = _num(raw.get("p_stats"))
        win = _num(raw.get("p_stats_win"))
        if chance is None or not 0.0 < chance <= 1.0 \
                or win is None or not 0.0 < win <= 1.0:
            return True
    return False


def _checked_legs(entry, native=False):
    """Journal legs for one entry, or raise with the reason.

    Native entries also pass the identity, chance and
    banned direction recheck the builder applies, judged
    on the raw leg. Fresh review, 2 Jan 2027: the resolver
    never ran that recheck, so a refused leg in a stored
    artefact resolved ready to book. The recheck is scoped
    to native entries because GOAT legs, which reuse this
    shared check, do not carry the native chance and
    book_as shape. Inside native entries the recheck
    parts in _native_leg_refused apply, because the
    resolver also accepts journal shaped legs with no
    chance fields, which the existing checks already
    judge. A stored artefact leg always carries the
    markers those parts judge, so the refused population
    is fully covered.
    """
    raw_legs = entry.get("legs")
    if raw_legs is None:
        raw_legs = []
    if type(raw_legs) not in (list, tuple):
        raise ValueError("native legs are not a list")
    if len(raw_legs) > MAX_NATIVE_LEGS:
        raise ValueError(
            "native category carries more than %d legs; held, "
            "never booked" % MAX_NATIVE_LEGS)
    legs = []
    seen = set()
    for raw in raw_legs:
        try:
            simulated = type(raw) is dict and \
                is_simulated_fixture(raw)
        except Exception:
            raise ValueError(
                "native leg fixture shape is unreadable")
        if simulated:
            raise ValueError(
                "simulated fixture banned; never slipped or booked")
        if native and _native_leg_refused(raw):
            raise ValueError(
                "native leg fails identity, chance or banned "
                "direction recheck; held, never booked")
        leg = journal_leg(raw)
        # Identity line consistency, 2 Jan 2027 security
        # review: a specifier line and an outcome line
        # that disagree name two different selections, so
        # the leg refuses however its markers were
        # stripped. Journal shaped legs carry both fields,
        # so this check needs no native marker.
        _total = re.search(
            r"total=([0-9]+(?:\.[0-9]+)?)",
            leg["specifier"] or "")
        _line = re.search(
            r"\b(?:Over|Under)\s+([0-9]+(?:\.[0-9]+)?)\b",
            leg["outcome"] or "")
        if _total and _line and float(_total.group(1)) \
                != float(_line.group(1)):
            raise ValueError(
                "native leg identity line disagrees with "
                "its specifier; held, never booked")
        raw_story = str(raw.get("story") or "").strip().upper() \
            if type(raw) is dict else ""
        if raw_story == "PLAYER_SHOTS" \
                or "player" in leg["market"].lower():
            raise ValueError(
                "player shots census-only named exception; "
                "never booked under any category")
        kind_story = {"STATS_CARDS": "CARDS",
                      "STATS_FOULS": "FOULS",
                      "STATS_OFFSIDES": "OFFSIDES"}.get(
                          entry.get("category"))
        market_story = None
        for name in ("CARDS", "FOULS", "OFFSIDES"):
            if name.lower().rstrip("s") in leg["market"].lower():
                market_story = name
        if "booking" in leg["market"].lower():
            market_story = "CARDS"
        basis_story = raw_story if raw_story in (
            "CARDS", "FOULS", "OFFSIDES") else (
                market_story or kind_story)
        if basis_story and not _basis_ok(raw, basis_story):
            raise ValueError(
                "pricing basis not proven first for %s; held, "
                "never booked" % basis_story.lower())
        if banned_direction(leg["market"], leg["outcome"],
                            leg["specifier"]):
            raise ValueError(
                "banned direction on a native leg; pivot owed "
                "upstream")
        identity = _identity(leg)
        if identity in seen:
            raise ValueError(
                "duplicate leg identity in one native category")
        seen.add(identity)
        legs.append(leg)
    _combined_odds(legs)
    return legs


def _combined_odds(legs):
    """Combined odds, refusing a non-finite product by name.

    The leg cap and the per leg odds bound keep the product
    finite today. This guard is the shared root if either
    bound ever moves, so the journal builder can never write
    a totalOdds its own validator rejects.
    """
    combined = 1.0
    for leg in legs:
        combined *= leg["odds"]
        if not math.isfinite(combined):
            raise ValueError(
                "native combined odds overflow; held, never "
                "booked")
    return combined


def journal_record_for(entry, code, reload_verified=False):
    """Journal entry for one minted native code.

    The caller seam mints the code. This builder refuses
    empty legs, unlawful legs and a code that fails shape, and writes the existing booking
    journal schema so validate_journal_entry accepts it as is.
    """
    if type(entry) is not dict:
        raise ValueError("native entry is not a record")
    kind = entry.get("category")
    if type(kind) is str and kind in PRINT_ONLY:
        raise ValueError(PRINT_ONLY[kind])
    if type(kind) is not str:
        raise ValueError("native category is not text")
    if kind not in BOOKING_ELIGIBLE:
        raise ValueError(
            "unknown native category (%s)"
            % booking_journal.safe_category_label(kind))
    state = _native_state(entry)
    if state not in ("bookable", "alias"):
        raise ValueError(
            "native state %s may not book; only a bookable "
            "or alias entry mints"
            % _safe_reason(state, "missing")[:64])
    legs = _checked_legs(entry, native=True)
    if not legs:
        raise ValueError("empty native category never books")
    if type(code) is not str:
        raise ValueError("not a booking code (shape only)")
    code = booking_links.validate_share_code(code)
    combined = _combined_odds(legs)
    return {
        "category": kind,
        "name": DISPLAY[kind],
        "status": "booked",
        "verified": bool(reload_verified),
        "code": code,
        "loadUrl": booking_links.load_url(code),
        "booked": len(legs),
        "requested": len(legs),
        "totalOdds": round(combined, 4),
        "leg_identity_hash": booking_journal.leg_identity_hash(
            legs, kind),
        "leg_set_hash": booking_journal.leg_set_hash(legs, kind),
    }


def _bounded_num(value, low, high):
    if isinstance(value, bool) or not isinstance(
            value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and low <= number <= high \
        else None


def _bounded_int(value, low, high):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if low <= value <= high else None


_NATIVE_ROW = {
    "STATS_BEST": 1, "STATS_BEST_TOP5": 2, "STATS_BEST_TOP10": 3,
    "STATS_GOALS": 4, "STATS_BTTS": 5, "STATS_TEAM_GOALS": 6,
    "STATS_RESULT_HANDICAP": 7, "STATS_HALVES": 8,
    "STATS_CORRECT_SCORE": 9, "STATS_CORNERS": 10,
    "STATS_CARDS": 11, "STATS_SHOTS": 12, "STATS_FOULS": 13,
    "STATS_OFFSIDES": 14, "STATS_PLAYER_SHOTS": 15,
    "LADDER_OVER15": 16, "LADDER_OVER25": 17, "LADDER_WEH": 18,
    "STATS_TOP20": 19, "STATS_ODDS100": 20,
    "STATS_ODDS1000": 21, "MORNING_KO": 22, "EVENING_KO": 23,
    "NONSENIOR": 24, "TOP39_PRICE_ONLY": 25}


def _safe_census(value, known=None, legs=None):
    if type(value) is not dict:
        return None
    bookable = _bounded_int(value.get("bookable"), 0, 100000)
    if known in NAMED_EXCEPTION or not legs:
        bookable = 0
    if not legs:
        # Empty row census is derived, never caller asserted.
        return {"selected": _bounded_int(
                    value.get("selected"), 0, 100000)
                if known in NAMED_EXCEPTION else 0,
                "bookable": 0}
    return {
        "selected": _bounded_int(value.get("selected"), 0, 100000),
        "bookable": bookable,
    }


def _figure(entry, key, legs, high=100000000.0, low=0.0):
    """Honesty figure only beside legs shown. An empty row
    prints None, never a caller asserted figure."""
    if not legs:
        return None
    return _bounded_num(entry.get(key), low, high)


def _derived_name(entry, known, legs=None):
    name = entry.get("name")
    if known in ("STATS_ODDS100", "STATS_ODDS1000") \
            and legs and type(name) is str:
        match = re.fullmatch(
            r"(\d+\.\d{2}) odds achieved \(target "
            r"(100|1000), shortfall (\d+\.\d{2})\)", name)
        target = 100 if known == "STATS_ODDS100" else 1000
        achieved = _bounded_num(
            entry.get("achieved_odds"), 0.0, 100000000.0)
        if match and int(match.group(2)) == target \
                and achieved is not None \
                and abs(float(match.group(1)) - achieved) < 0.01 \
                and abs(float(match.group(3))
                        - (target - achieved)) < 0.01 \
                and achieved < target:
            return name
    return DISPLAY.get(known)


def _derived_primary(entry, known, state):
    if known in NAMED_EXCEPTION:
        return "named_exception"
    return {"booked_verified": "bookable",
            "booked_unverified": "bookable",
            "ready_to_book": "bookable",
            "alias": "alias",
            "empty": "lawful_empty"}.get(state, "lawful_empty"
                                         if state == "empty"
                                         else state)


def _row(entry, state, reason, legs=None, code=None,
         reload_verified=False, reload_drift=None, alias_of=None):
    if type(entry) is not dict:
        raise ValueError("native entry is not a record")
    kind = entry.get("category")
    known = kind if type(kind) is str and kind in DISPLAY \
        else None
    return {
        "category": known,
        "name": _derived_name(entry, known, legs),
        "primary_state": _derived_primary(entry, known, state),
        "native_row": _NATIVE_ROW.get(known),
        "board_position": (12 + _NATIVE_ROW[known]
                           if known in _NATIVE_ROW else None),
        "census": _safe_census(entry.get("census"), known, legs),
        "target_odds": {"STATS_ODDS100": 100,
                        "STATS_ODDS1000": 1000}.get(known),
        "achieved_odds": _figure(entry, "achieved_odds", legs),
        "combined_odds": _figure(entry, "combined_odds", legs),
        "joint_probability": _figure(
            entry, "joint_probability", legs, 1.0),
        "one_in_n": _figure(entry, "one_in_n", legs, 1e12),
        "implied_probability": _figure(
            entry, "implied_probability", legs, 1.0),
        "expected_value": _figure(
            entry, "expected_value", legs, 1000000.0, -1.0),
        "state": state,
        "reason": reason,
        "code": code,
        "sportybet_link": (booking_links.load_url(code)
                           if code else None),
        "bookmaker": booking_links.BOOKMAKER if code else None,
        "legs": len(legs or []),
        "leg_identities": [list(_identity(leg))
                           for leg in legs or []],
        "reload_verified": bool(reload_verified),
        "reload_drift": reload_drift or [],
        "alias_of": alias_of,
    }


def _reload_check(kind, legs, code, reload_legs):
    """(verified, reason, drift) for one claimed code."""
    if type(reload_legs) is not dict:
        return False, "reload proof missing for the journal code", []
    supplied = reload_legs.get(code)
    if supplied is None:
        return False, "reload proof missing for the journal code", []
    if type(supplied) not in (list, tuple):
        return False, "reload legs are not a list", []
    if len(supplied) > MAX_NATIVE_LEGS:
        return False, ("reload legs carry more than %d legs; "
                       "reload proof refused"
                       % MAX_NATIVE_LEGS), []
    try:
        reloaded = [journal_leg(leg) for leg in supplied]
    except ValueError as exc:
        return False, "reload legs unreadable: %s" % exc, []
    except Exception:
        return False, "reload legs unreadable", []
    if len(reloaded) != len(legs) or \
            booking_journal.leg_set_hash(reloaded, kind) != \
            booking_journal.leg_set_hash(legs, kind):
        return False, ("reload leg set does not match the journal "
                       "leg identity exactly"), []
    by_identity = {_identity(leg): leg for leg in reloaded}
    drift = []
    for leg in legs:
        live = by_identity.get(_identity(leg))
        if live and live["odds"] != leg["odds"]:
            drift.append({
                "eventId": leg["eventId"],
                "identity": list(_identity(leg)),
                "analysed_odds": leg["odds"],
                "reload_odds": live["odds"],
            })
    return True, "reload leg set matches journal identity exactly", drift


def resolve_native_booking(entries, journal, reload_legs=None,
                           generation_id=None):
    """Resolve every native entry against journal and reload.

    Returns one row per entry up to the 25 native kinds bound,
    in entry order, plus one held row naming the excess count
    when more entries are supplied. States: ready_to_book,
    booked_verified, booked_unverified, alias, empty,
    held. Only booked and alias rows carry a code and a rebuilt
    SportyBet link. Nothing here mints, so a ready row is an
    instruction to the booking seam, never a booking claim.

    Alias handling runs after every row resolves on its own
    evidence, so a held first row never hides an honest second
    code, a ready first row aliases to a booked second row, and a
    tombstoned row keeps its held reason instead of hiding behind
    an alias. Two different minted codes for one identical set
    hold the later row by name, never silently orphan a code.
    """
    container_corrupt = None
    if type(journal) is not dict:
        container_corrupt = "journal container is corrupt"
        journal = {}
    slips = journal.get("slips", {})
    if type(slips) is not dict:
        container_corrupt = "journal slips container is corrupt"
        slips = {}
    if type(entries) not in (list, tuple):
        return [_row(
            {}, "held",
            "native entries are not a list; held, never booked")]
    rows = []
    identity_sets = []
    tombstoned = set()
    journal_blocked = set()
    seen_kinds = set()
    # Slice before iterating: entries past the bound do no leg
    # work and build no row each. One held row after the loop
    # names the excess count, so output stays bounded however
    # large the supplied flood is.
    excess = len(entries) - MAX_NATIVE_ENTRIES
    for entry in entries[:MAX_NATIVE_ENTRIES]:
        entry = entry if type(entry) is dict else {}
        kind = entry.get("category")
        if type(kind) is str:
            if kind in seen_kinds:
                rows.append(_row(
                    entry, "held",
                    "duplicate native category entry; held, "
                    "never booked"))
                identity_sets.append(None)
                continue
            seen_kinds.add(kind)
        if type(kind) is not str:
            rows.append(_row(
                entry, "held",
                "native category is not text; held, never "
                "booked"))
            identity_sets.append(None)
            continue
        if kind in PRINT_ONLY:
            rows.append(_row(entry, "print_only", PRINT_ONLY[kind]))
            identity_sets.append(None)
            continue
        if kind in NAMED_EXCEPTION:
            rows.append(_row(
                entry, "named_exception", NAMED_EXCEPTION[kind]))
            identity_sets.append(None)
            continue
        if kind not in BOOKING_ELIGIBLE:
            rows.append(_row(
                entry, "held",
                "unknown native category (%s); held, never booked"
                % booking_journal.safe_category_label(kind)))
            identity_sets.append(None)
            continue
        # Fresh review, 2 Jan 2027: honour the state label
        # beside its legs. Only a bookable or alias entry
        # may book. A lawful empty, held, mapped, blank or
        # named exception entry carrying legs in a stored
        # artefact holds by name and mints nothing.
        state = _native_state(entry)
        if state not in ("bookable", "alias"):
            raw = entry.get("legs")
            if state == "named_exception":
                rows.append(_row(
                    entry, "named_exception",
                    _safe_reason(
                        entry.get("empty_reason")
                        or entry.get("reason"),
                        "named exception; never booked")))
            elif state == "lawful_empty" and not raw:
                rows.append(_row(
                    entry, "empty",
                    _safe_reason(
                        entry.get("empty_reason"),
                        "no qualified legs; short and honest, "
                        "no code")))
            else:
                rows.append(_row(
                    entry, "held",
                    "native state %s may not book; only a "
                    "bookable or alias entry mints, held, "
                    "never booked"
                    % _safe_reason(state, "blank")[:64]))
            identity_sets.append(None)
            continue
        raw_legs = entry.get("legs")
        if raw_legs is None or (
                type(raw_legs) in (list, tuple)
                and len(raw_legs) == 0):
            rows.append(_row(
                entry, "empty",
                _safe_reason(
                    entry.get("empty_reason"),
                    "no qualified legs; short and honest, no code")))
            identity_sets.append(None)
            continue
        try:
            legs = _checked_legs(entry, native=True)
        except ValueError as exc:
            rows.append(_row(entry, "held", str(exc)))
            identity_sets.append(None)
            continue
        except Exception:
            rows.append(_row(
                entry, "held",
                "native legs are unreadable; held, never booked"))
            identity_sets.append(None)
            continue
        identity_sets.append(
            frozenset(_identity(leg) for leg in legs))
        if container_corrupt is not None:
            rows.append(_row(
                entry, "held",
                "%s; booking blocked, never re-minted beside it"
                % container_corrupt, legs=legs))
            continue
        leg_set = booking_journal.leg_set_hash(legs, kind)
        record = slips.get(kind)
        recorded_code = (record.get("code")
                         if type(record) is dict else None)
        if type(recorded_code) is not str:
            recorded_code = None
        try:
            tombstone = booking_journal.tombstone_match(
                journal, kind, generation_id, leg_set,
                recorded_code=recorded_code)
        except ValueError as exc:
            rows.append(_row(
                entry, "held",
                "journal tombstones corrupt: %s" % exc, legs=legs))
            continue
        except Exception:
            rows.append(_row(
                entry, "held",
                "journal tombstones corrupt", legs=legs))
            continue
        if tombstone is not None:
            tombstoned.add(len(rows))
            rows.append(_row(
                entry, "held",
                "cancelled code tombstone match; the same leg set "
                "never re-mints", legs=legs))
            continue
        if record is None:
            rows.append(_row(
                entry, "ready_to_book",
                "eligible native legs with exact identity; no "
                "journal entry yet", legs=legs))
            continue
        try:
            checked = booking_journal.validate_journal_entry(
                kind, dict(record) if type(record) is dict
                else record)
        except ValueError as exc:
            journal_blocked.add(len(rows))
            rows.append(_row(
                entry, "held",
                "journal entry corrupt, booking blocked: %s" % exc,
                legs=legs))
            continue
        except Exception:
            journal_blocked.add(len(rows))
            rows.append(_row(
                entry, "held",
                "journal entry corrupt, booking blocked",
                legs=legs))
            continue
        code = checked.get("code")
        if not code:
            if checked.get("status") in ("failed", "not_booked"):
                # A sound failed record proves no code was
                # minted: bind refusal happens before mint and a
                # failed mint returns no code. Retry is lawful
                # and must not be trapped as ambiguous.
                rows.append(_row(
                    entry, "ready_to_book",
                    "sound failed journal record proves no code "
                    "was minted; retryable", legs=legs))
                continue
            journal_blocked.add(len(rows))
            rows.append(_row(
                entry, "held",
                "journal entry carries no code; identity unproven, "
                "never re-minted beside it", legs=legs))
            continue
        # Exact plain type before any equality test: a hostile
        # record category holds by name, never raises through a
        # membership test validation never checked.
        record_category = checked.get("category")
        if (record_category is not None and (
                type(record_category) is not str
                or record_category != kind)) \
                or checked.get("leg_set_hash") != leg_set \
                or checked.get("booked") != len(legs) \
                or checked.get("requested") not in (None, len(legs)):
            if checked.get("leg_set_hash") == leg_set:
                # The record is journal evidence for this exact
                # leg set, so an identical ready twin must not
                # mint beside it. A hash mismatch is a different
                # set and stays lawful.
                journal_blocked.add(len(rows))
            rows.append(_row(
                entry, "held",
                "journal leg identity does not match the current "
                "native legs; code not claimed", legs=legs))
            continue
        verified, reason, drift = _reload_check(
            kind, legs, code, reload_legs)
        row = _row(
            entry,
            "booked_verified" if verified else "booked_unverified",
            reason, legs=legs, code=code,
            reload_verified=verified, reload_drift=drift)
        if drift and kind in ("STATS_ODDS100", "STATS_ODDS1000"):
            # Name and achieved odds regenerate from bound
            # reload prices, never the analysed figure.
            bound = {_identity(leg): leg["odds"] for leg in legs}
            for item in drift:
                key = tuple(item.get("identity") or [])
                if key in bound:
                    bound[key] = item["reload_odds"]
            combined = 1.0
            for odds in bound.values():
                combined *= odds
            target = 100 if kind == "STATS_ODDS100" else 1000
            row["combined_odds"] = round(combined, 2)
            row["achieved_odds"] = round(combined, 2)
            row["implied_probability"] = round(
                1.0 / combined, 6) if combined else None
            joint = row.get("joint_probability")
            row["expected_value"] = (
                round(joint * combined - 1.0, 6)
                if isinstance(joint, (int, float)) else None)
            row["target_odds"] = target
            if combined < target:
                row["name"] = (
                    "%.2f odds achieved (target %d, shortfall %.2f)"
                    % (combined, target, target - combined))
            else:
                row["name"] = DISPLAY.get(kind)
        rows.append(row)
    if excess > 0:
        rows.append(_row(
            {}, "held",
            "native entries exceed the %d native kinds; "
            "%d excess %s held, never booked"
            % (MAX_NATIVE_ENTRIES, excess,
               "entry" if excess == 1 else "entries")))
        identity_sets.append(None)
    _apply_aliases(rows, identity_sets, tombstoned, journal_blocked)
    return rows


def _apply_aliases(rows, identity_sets, tombstoned,
                   journal_blocked=()):
    """One code per identical leg set, held rows untouched.

    A ready row beside a tombstoned identical row holds, and so
    does a ready row beside a held identical row whose journal
    record is corrupt, carries no code, or matches the leg set
    hash while its counts or category mismatch: minting there
    would book beside journal evidence for the same leg set. An honestly
    booked identical row still aliases, because its code is the
    one code for the set.
    """
    groups = {}
    for index, identity_set in enumerate(identity_sets):
        if identity_set is not None:
            groups.setdefault(identity_set, []).append(index)
    for indexes in groups.values():
        if len(indexes) < 2:
            continue
        booked = [i for i in indexes if rows[i]["state"] in (
            "booked_verified", "booked_unverified")]
        canonical = None
        if booked:
            canonical = booked[0]
            for index in booked[1:]:
                if rows[index]["code"] != rows[canonical]["code"]:
                    rows[index] = dict(
                        rows[index], state="held", code=None,
                        sportybet_link=None, bookmaker=None,
                        reload_verified=False, reload_drift=[],
                        reason="identical leg set already booked "
                               "under %s with a different code; "
                               "duplicate code held, never "
                               "orphaned" % rows[canonical]["category"])
                else:
                    _alias_row(rows, index, canonical)
        ready = [i for i in indexes
                 if rows[i]["state"] == "ready_to_book"]
        if canonical is None and ready:
            canonical = ready[0]
        blocked = [i for i in indexes if i in journal_blocked]
        for index in ready:
            if rows[canonical]["code"] and index != canonical:
                _alias_row(rows, index, canonical)
            elif any(i in tombstoned for i in indexes):
                rows[index] = dict(
                    rows[index], state="held",
                    reason="identical leg set is tombstoned under "
                           "another native category; never "
                           "re-mints under this name")
            elif blocked:
                rows[index] = dict(
                    rows[index], state="held",
                    reason="identical leg set has a corrupt, "
                           "codeless or mismatched journal record "
                           "under %s; never mints beside it"
                           % rows[blocked[0]]["category"])
            elif index != canonical:
                _alias_row(rows, index, canonical)


def _alias_row(rows, index, canonical):
    """Rewrite one row as an alias of the canonical row."""
    first = rows[canonical]
    rows[index] = dict(
        rows[index], state="alias",
        reason="identical leg set to %s; one code, not booked "
               "separately" % first["category"],
        code=first["code"],
        sportybet_link=first["sportybet_link"],
        bookmaker=first["bookmaker"],
        reload_verified=first["reload_verified"],
        reload_drift=list(first["reload_drift"]),
        alias_of=first["category"])
