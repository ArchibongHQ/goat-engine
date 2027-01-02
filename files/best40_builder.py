"""Best 40 builder, slice 3, Peter 28 Dec 2026.

Builds the five Best 40 categories from the engine legs slice 1
persists per fixture and from Arbiter final signed selections.
Settled rules, lane 4659 and lane 4681: forty is a cap, never a
quota, none padded from another engine, short or empty rows
print the reason named, optional gate class so a thin day never
withholds the board, and Oracle thin alone never blocks through
the core gate. Booking, report naming and SportyBet links are
slice 4, so rows built here carry no code and no link.

Ranking is exactly the settled hybrid. Oracle legs rank by the
Oracle rank method: data tier first, lower tier better, then
story strength percentile inside its own story family, then
stats chance, then event identity, with the data tier, stats
chance, delta fallback where story strength is absent.
Probability is never substituted for the Oracle rank. GOAT and
Arbiter legs rank by probability, ties by edge, kickoff, event
identity. The combined category takes Oracle best 20 plus GOAT
best 20 with one leg per fixture and refill. Agreement takes
exact identity only, ranked by the weaker engine probability.

Hybrid fix, lane 4816: dedupe is cycle safe and prefers a
usable duplicate over a malformed copy, one leg event per
engine pool with repeats counted, and agreement near reasons
name an event mismatch first. Hybrid fix 2, lane 4831:
canonical form is depth bounded with a safe repr fallback, so
deep or hostile extra fields never raise, and identity parts
must be bounded text in leg cleaning, so a non text market,
outcome or specifier counts malformed and never coerces into
an exact agreement. Hybrid fix 3, lane 4850: event identity
keeps the settled frozen record shape, a bounded integer
event and its text form are the same event normalised once
by magnitude bound before any text conversion, kickoff reads
through a safe text bound, and canonical dict order includes
the value form so deep key collisions order deterministically
under shuffle. Hybrid fix 4, lane 4873: only plain int,
float, str and dict shapes read as lawful values, so a
hostile subclass whose text, magnitude, comparison or hash
raises or lies counts malformed or unrankable instead of
raising out of the builder or inventing identity.
Security fix 4, lane 4876: known fields data tier, story
family and kickoff clean in leg cleaning, so an unclean
value drops at the shared root instead of echoing into
agreement, Arbiter or GOAT legs. Hybrid fix 5, lane 4887:
plain shape checks run before any truthiness test on
supplied data, so a value whose bool raises fails closed
as a named fault or an empty container instead of raising
out of the builder. Security fix 5, lane 4894: rankable
travels only as a plain boolean and chosen_engine only as
exact goat or oracle text, cleaned in leg cleaning like
the other known fields, so an unclean value drops at the
shared root instead of echoing into Oracle, agreement or
Arbiter legs. Output allowlist, lane 4913, Option A from
lanes 4906 and 4910: leg cleaning rebuilds each leg field
by field from the exact allowlist a named consumer reads,
so no unnamed field travels and cleaning known fields one
by one is no longer the closure proof. A present
market_id travels only as bounded text or None, and any
other shape excludes the leg counted identity_fault,
because booking identity that cannot bind exactly fails
closed. Honest shape change: a direct supplied integer or
oversized market_id excludes the leg, and Arbiter row
legs lose core final fields such as claimed_probability,
slip_score and tags. Core slips, finals, verdicts and the
persisted engine leg record keep every field. Only Best
40 builder output legs change, and scoring reads claimed
probability from the board record final, never a slip leg.
Allowlist security fix, lane 4936: kept text fields refuse
control, format and default ignorable characters at the
shared cleaning root, so a bidi override, zero width shape
or newline in identity, market_id, kickoff or story family
never echoes into a category row, and every kept numeric
field carries a named sane range, so odds, edge, rank
numbers and lower bound ev cannot echo huge or overflow
combined odds to infinity. Honest accented and decomposed
text stays lawful.

Hybrid extraction, lane 4789: DeepSeek PR 1150 parts adopted
into this builder are the midrank story percentile, Oracle rank
field validation recomputed from leg fields with invalid fields
named, deterministic duplicate fixture and final dedupe, rank
rule and gate class printed on every row, agreement near reason
classification with odds mismatch named, and combined refill
census detail. Slice 1 input shape, wiring and expected return
edge stay Muse. PR 1150 stays unmerged extraction source.

Admission refill, lane 5996 child B, 29 Dec 2026: the caller
may supply an admit predicate that judges slip admission on a
cleaned leg before the take. Lawful removals then refill in
rank order until forty admitted legs or the pool runs out,
combined halves refill from their own pool, and the census
names how many legs admission removed. The de-vigged implied
probability travels in the allowlist so coherence can be
judged at all. Without a predicate the ranked pool passes
untouched, so replay of a recorded row stays exact.

Proof carry, 30 Dec 2026 board blockers: every output leg
carries its exact identity, probability, odds, source and the
atomic lower bound triple in both spellings, lb_ev and
lower_bound_ev with lb_basis and the push snapshot, so no
consumer reads a missing proof where the pool leg held one.
Admission may return named reasons beside its verdict; the
census counts them and an empty row names them, lawful only
when truly no eligible leg remains after the fences. Missing
proof reasons stay named as proof missing, never dressed as a
lawful fence removal. Defect empty wording, fresh review
block 2, 30 Dec 2026: an empty row reads lawful only when
every admission removal carries a named standing fence
reason, or the pool is truly empty with no defect exclusion.
A leg excluded for an unknown origin, a booking identity
fault, a malformed shape or missing Oracle rank proof is a
defect exclusion, named with its count in the shortfall of
all five categories, so the funnel census alarms it as a
defect empty and never as a lawful fence empty. An admission
removal with no named fence reason is admission unproven,
named the same way.

Pure and deterministic: no file, network or clock reads. A leg
whose origin is unknown, whose identity is incomplete, or
whose booking identity fault is named is excluded and counted
in the census, never dressed as another engine and never
invented. Oracle No bet contributes no Oracle leg and no
agreement leg.
"""
import math
import unicodedata

CAP = 40
HALF = 20

CATEGORIES = ("oracle_best_40", "goat_best_40",
              "oracle_goat_best_40", "agreement_best_40",
              "arbiter_best_40")

GATE_CLASS = "optional"

# Rank rule printed on every row so no reader guesses the order.
RANK_RULES = {
    "oracle_best_40": "oracle rank: data tier, story strength "
                      "percentile inside its own story family, "
                      "stats chance, event identity; fallback "
                      "without strength: data tier, stats chance, "
                      "delta, event identity",
    "goat_best_40": "goat probability, then edge, kickoff, "
                    "event identity",
    "oracle_goat_best_40": "oracle best 20 by oracle rank plus "
                           "goat best 20 by probability, one leg "
                           "per fixture with refill from the "
                           "same half",
    "agreement_best_40": "weaker engine probability, then mean "
                         "chance, edge, kickoff, event identity; "
                         "exact identity only",
    "arbiter_best_40": "arbiter final probability, then edge, "
                       "kickoff, event identity",
}


def _num(value):
    """Finite number or None. Booleans are never numbers here.

    A huge integer is refused by magnitude first, because the
    finite check converts to float and that conversion raises
    before any bound can refuse the value.
    """
    # Plain shapes only. A subclass can lie about magnitude
    # or raise on comparison, so it is never a number here.
    if type(value) is int:
        if abs(value) >= 10 ** 308:
            return None
        return float(value)
    if type(value) is float and math.isfinite(value):
        return value
    return None


# Longest lawful identity part, same bound replay applies.
MAX_IDENTITY_TEXT = 256

# Named sane numeric ranges, lane 4936. The odds cap keeps
# forty capped legs combined finite, 1e6 to the 40 is 1e240.
# Edge and lower bound ev are expected value fractions, so
# the same cap bounds them. Delta p is a probability
# difference. Story strength ranks by percentile inside its
# family, so a wide named bound keeps honest scores and
# refuses echo shapes. Data tiers are small rank classes.
MAX_ODDS = 1_000_000.0
NUMERIC_RANGES = {
    "edge": (-1.0, MAX_ODDS),
    "implied_prob": (0.0, 1.0),
    "lower_bound_ev": (-1.0, MAX_ODDS),
    "story_strength": (-1_000_000.0, 1_000_000.0),
    "p_stats": (0.0, 1.0),
    "delta_p": (-1.0, 1.0),
}
MAX_DATA_TIER = 1000

# Default ignorable shapes outside the refused unicode
# categories, lane 4936: combining grapheme joiner, Hangul
# fillers, Khmer inherent, Mongolian variation selectors,
# braille blank, Hangul filler letters, variation
# selectors and the variation selector supplement. Honest
# combining accents are not in this set and stay lawful.
_IGNORABLE_RANGES = (
    (0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5),
    (0x180B, 0x180F), (0x2800, 0x2800), (0x3164, 0x3164),
    (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0),
    (0xE0100, 0xE01EF),
)
_REFUSED_CATEGORIES = frozenset(
    ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))


def _clean_text(value):
    """True where plain text carries no spoofing shape.

    Control, format, surrogate, private use, unassigned and
    unicode line or paragraph separator characters refuse,
    with the default ignorable set above. Markup text stays
    data for consumers to escape, as earlier lanes named.
    """
    if type(value) is not str:
        return False
    for char in value:
        if unicodedata.category(char) in _REFUSED_CATEGORIES:
            return False
        code = ord(char)
        if any(low <= code <= high
               for low, high in _IGNORABLE_RANGES):
            return False
    return True


def _event_key(event):
    """Bounded text key for an event identity, or None.

    Settled frozen record shape: event identity arrives as
    text or as an integer, and both forms name the same
    event, so a bounded integer normalises to its text form
    here, once. The integer is refused by magnitude first,
    because converting a huge integer to text raises before
    any length check can run. Bool, empty text, oversized
    text and every other shape read None, malformed.
    """
    if type(event) is str:
        if event and len(event) <= MAX_IDENTITY_TEXT \
                and _clean_text(event):
            return event
        return None
    if type(event) is not int:
        return None
    if abs(event) >= 10 ** MAX_IDENTITY_TEXT:
        return None
    return str(event)


def _fault_named(value):
    """True where a booking identity fault is named.

    Plain falsy shapes, None, False, zero and empty text,
    name no fault. Every other shape fails closed as a
    named fault, and truthiness is never tested on supplied
    data, so a value whose bool raises cannot escape.
    """
    if value is None or value is False:
        return False
    if type(value) in (int, float, str) and not value:
        return False
    return True


def _plain_rows(value):
    """Rows from a plain list or tuple container, else empty.

    A hostile container subclass whose bool or iteration
    raises reads empty here instead of raising, because
    truthiness and iteration never run on supplied shapes.
    """
    return value if type(value) in (list, tuple) else []


# Canonical market families, the goat_merge register of
# whitelist families plus the one cut family. A family stamp
# outside this register is never proof, however clean its
# text, because grading resolves the family it is handed.
CANONICAL_MARKET_FAMILIES = frozenset((
    "1x2", "anytime_goalscorer", "asian_handicap",
    "asian_totals", "both_halves", "btts",
    "cards_shots_fouls_offsides", "clean_sheet", "corners",
    "double_chance", "draw_no_bet", "draw_or_btts",
    "excluded_number_of_goals", "goal_bounds", "halves",
    "handicap_3way", "result_and_totals", "second_half_goals",
    "shots_on_target", "team_totals", "to_qualify", "totals"))


def verified_market_family(family, market, outcome):
    """Supplied family only where this leg proves it, else None.

    The family must be a canonical register key and must
    agree with the family the market identity itself derives
    through the one merge inference, where that inference
    knows the market. A totals stamp on a 1X2 leg drops here
    instead of grading as totals. A missing family stays
    missing: nothing is invented for a leg that carried none.
    """
    if type(family) is not str:
        return None
    family = family.strip()
    if family not in CANONICAL_MARKET_FAMILIES:
        return None
    try:
        import goat_merge
        derived = goat_merge._infer_family(market, outcome)
    except Exception:  # noqa: BLE001 register check still stands
        derived = None
    if derived is not None and derived != family:
        return None
    return family


def _parity_identity(parity, event_id, market, specifier,
                     outcome):
    """(identity named, identity exact) for a parity record.

    The signed identity in the record must name this leg:
    same event, market, specifier and outcome, judged
    through the one signed leg identity so alias spellings
    and specifier formatting cannot split or fake a match.
    """
    named = any(
        parity.get(key) is not None
        and not (type(parity.get(key)) is str
                 and not parity.get(key).strip())
        for key in ("verdict_event_id", "verdict_market",
                    "verdict_specifier", "verdict_outcome"))
    if not named:
        return False, False
    event = _event_key(parity.get("verdict_event_id"))
    v_market = parity.get("verdict_market")
    v_specifier = parity.get("verdict_specifier")
    v_outcome = parity.get("verdict_outcome")
    if event is None \
            or type(v_market) is not str or not v_market.strip() \
            or len(v_market) > MAX_IDENTITY_TEXT \
            or not _clean_text(v_market) \
            or not (v_specifier is None
                    or type(v_specifier) is str) \
            or len(v_specifier or "") > MAX_IDENTITY_TEXT \
            or not _clean_text(v_specifier or "") \
            or type(v_outcome) is not str \
            or not v_outcome.strip() \
            or len(v_outcome) > MAX_IDENTITY_TEXT \
            or not _clean_text(v_outcome):
        return True, False
    verdict = {"eventId": event, "market": v_market,
               "specifier": v_specifier or "",
               "outcome": v_outcome}
    leg = {"eventId": event_id, "market": market,
           "specifier": specifier or "", "outcome": outcome}
    try:
        import leg_parity
        return True, (
            leg_parity.signed_leg_identity(verdict)
            == leg_parity.signed_leg_identity(leg))
    except Exception:  # noqa: BLE001 plain text identity stands
        def _norm(value):
            return " ".join(str(value or "").split()).lower()
        return True, (
            event == str(event_id)
            and _norm(v_market) == _norm(market)
            and _norm(v_specifier) == _norm(specifier)
            and _norm(v_outcome) == _norm(outcome))


# Sane ranges for parity numbers. Confidence is a percent,
# lower bound ev an expected value fraction on the same cap
# as the leg stamp, and every odds field a real price.
_PARITY_NUMBER_RANGES = {
    "c_hat": (0.0, 100.0, False),
    "lb_ev": (-1.0, MAX_ODDS, True),
    "analysed_odds": (1.0, MAX_ODDS, False),
    "bound_odds": (1.0, MAX_ODDS, False),
    "audited_odds": (1.0, MAX_ODDS, False),
}


def rebuild_parity_record(parity, event_id, market, specifier,
                          outcome):
    """One parity record rebuilt field by field, or None.

    Shared by leg cleaning here and the generic Best 40 leg
    in slip_builder, so no surface deep copies a supplied
    record. Signed provenance travels only where the stored
    identity names this exact leg. A foreign event, another
    market or outcome, provenance with no identity, a wild
    number or an unreadable field fails the record closed
    with the reason named and drops every provenance field,
    instead of echoing a signed claim no source proved. The
    honest legacy shape, ok and reasons with no identity and
    no provenance claim, still carries.
    """
    if type(parity) is not dict:
        return None
    reasons = []
    raw_reasons = parity.get("reasons")
    if isinstance(raw_reasons, (list, tuple)):
        reasons = [r for r in raw_reasons
                   if type(r) is str and len(r) <= 128
                   and _clean_text(r)][:20]
        if len(reasons) != len(raw_reasons):
            reasons.append("parity_reasons_unreadable")
    elif raw_reasons is not None:
        reasons.append("parity_reasons_unreadable")
    ok = parity.get("ok") is True and not reasons
    if type(parity.get("ok")) is not bool:
        reasons.append("parity_ok_unreadable")
        ok = False

    named, exact = _parity_identity(
        parity, event_id, market, specifier, outcome)
    provenance = parity.get("verdict_arbiter_final")
    if provenance is not None \
            and type(provenance) is not bool:
        reasons.append("parity_provenance_unreadable")
        ok = False
        provenance = None
    if (named and not exact) \
            or (provenance is True and not exact):
        reasons.append("parity_identity_mismatch")
        ok = False
        exact = False

    record = {"ok": ok, "reasons": reasons}
    if exact:
        record["verdict_event_id"] = _event_key(
            parity.get("verdict_event_id"))
        record["verdict_market"] = parity["verdict_market"]
        record["verdict_specifier"] = \
            parity.get("verdict_specifier") or ""
        record["verdict_outcome"] = parity["verdict_outcome"]
        if type(provenance) is bool:
            record["verdict_arbiter_final"] = provenance
    for key in ("direction_agree", "repriced"):
        value = parity.get(key)
        if value is None:
            continue
        if type(value) is bool and (exact or not named):
            record[key] = value
        elif type(value) is not bool:
            reasons.append("parity_field_unreadable")
            record["ok"] = False
    for key, (low, high, low_ok) in \
            _PARITY_NUMBER_RANGES.items():
        if key not in parity or parity[key] is None:
            continue
        value = _num(parity[key])
        inside = value is not None and (
            low <= value <= high if low_ok
            else low < value <= high)
        if inside:
            record[key] = value
        else:
            reasons.append("parity_number_unreadable")
            record["ok"] = False
    for key in ("story_outcome", "evidence_verdict",
                "odds_retrieved_at", "odds_snapshot_id",
                "sourced_from", "odds_binding_source"):
        value = parity.get(key)
        if value is None:
            continue
        if type(value) is not str \
                or len(value) > MAX_IDENTITY_TEXT \
                or not _clean_text(value):
            reasons.append("parity_field_unreadable")
            record["ok"] = False
            continue
        if key == "evidence_verdict" and value not in (
                "SUPPORTED", "WEAKLY_SUPPORTED",
                "UNVERIFIABLE", "NOT_SUPPORTED"):
            reasons.append("parity_field_unreadable")
            record["ok"] = False
            continue
        if key in ("odds_retrieved_at", "odds_snapshot_id",
                   "sourced_from", "odds_binding_source") \
                and named and not exact:
            continue
        if key == "odds_binding_source" and (
                value != "refreshed_signed_verdict_row"
                or not exact):
            reasons.append("parity_identity_mismatch")
            record["ok"] = False
            continue
        if key == "sourced_from" and value == "arbiter_final" \
                and not (exact and provenance is True):
            reasons.append("parity_identity_mismatch")
            record["ok"] = False
            continue
        record[key] = value
    for key in ("leg_sides", "verdict_sides", "story_sides",
                "labels"):
        value = parity.get(key)
        if value is None:
            continue
        if not isinstance(value, (list, tuple)):
            reasons.append("parity_field_unreadable")
            record["ok"] = False
            continue
        kept = [v for v in value
                if type(v) is str and len(v) <= 128
                and _clean_text(v)][:20]
        if len(kept) != len(value):
            reasons.append("parity_field_unreadable")
            record["ok"] = False
        record[key] = kept
    if reasons and record["ok"]:
        record["ok"] = False
    # One reason name once, in first named order.
    record["reasons"] = list(dict.fromkeys(reasons))
    return record


def _identity(leg):
    # Cleaned legs only: leg cleaning normalises the event
    # key once and requires exact bounded text for market,
    # specifier and outcome, so nothing coerces here.
    return (leg.get("event_id") or "", leg.get("market") or "",
            leg.get("specifier") or "",
            leg.get("outcome") or "")


def _edge(leg):
    """Recorded edge, else probability times odds minus one."""
    edge = _num(leg.get("edge"))
    if edge is not None:
        return edge
    p, odds = _num(leg.get("probability")), _num(leg.get("odds"))
    if p is None or odds is None:
        return 0.0
    return p * odds - 1.0


def _kickoff(leg):
    """Kickoff sort text, sentinel last for every other shape.

    Only plain bounded text ranks as itself. A hostile or
    non text kickoff never converts, so ranking never raises
    on an extra field, and the leg ranks last on this tie
    break instead of dropping.
    """
    value = leg.get("kickoff")
    if type(value) is str and value and len(value) <= 64:
        return value
    return "9999"


def _fixture_event(row):
    """Event identity of a fixture row from its engine legs."""
    for engine in ("goat", "oracle"):
        leg = row.get(engine)
        if type(leg) is dict:
            key = _event_key(leg.get("event_id"))
            if key is not None:
                return key
    return None


_CANONICAL_DEPTH = 32


def _safe_repr(value):
    """Repr text, or the type name when repr itself raises."""
    try:
        return repr(value)
    except Exception:
        return "<unrepresentable>"


def _canonical(value, seen=(), depth=0):
    """Cycle safe canonical text form, never raises on shape.

    Dict entries sort by key form and value form together,
    so mixed type keys never compare against each other and
    deep keys with one shared truncated form still order
    deterministically under insertion shuffle. A value already on
    the current path renders as a cycle marker instead of
    recursing forever. Nesting past the depth bound renders
    as a deep marker, and a value whose repr raises renders
    by type name, so hostile extra fields never raise out of
    the builder. Used only to choose between duplicates
    deterministically, never printed to a reader.
    """
    if depth > _CANONICAL_DEPTH:
        return "{deep}"
    try:
        if isinstance(value, dict):
            if id(value) in seen:
                return "{cycle}"
            seen = seen + (id(value),)
            items = sorted(
                ((_canonical(key, seen, depth + 1),
                  _canonical(item, seen, depth + 1))
                 for key, item in list(value.items())))
            return "{" + ",".join(
                key + ":" + item for key, item in items) + "}"
        if isinstance(value, (list, tuple)):
            if id(value) in seen:
                return "[cycle]"
            seen = seen + (id(value),)
            return "[" + ",".join(
                _canonical(item, seen, depth + 1)
                for item in value) + "]"
        if isinstance(value, (set, frozenset)):
            return "{" + ",".join(sorted(
                _canonical(item, seen, depth + 1)
                for item in value)) + "}"
    except Exception:
        return type(value).__name__ + ":<unreadable>"
    return type(value).__name__ + ":" + _safe_repr(value)


def _dedupe_rows(rows, event_of, score_of=None):
    """One row per event identity, duplicates counted.

    Duplicate rows would allow one fixture twice in one slip.
    A usable row beats a malformed copy: score_of counts the
    usable legs a row carries, higher wins in either input
    position, and canonical content breaks ties so a shuffled
    input keeps the same row. Rows without an event identity
    stay for the malformed path.
    Returns (kept rows, duplicate count).
    """
    def order(row):
        score = score_of(row) if score_of else 0
        return (event_of(row) or "", -score, _canonical(row))

    kept, seen, duplicates = [], set(), 0
    for row in sorted(rows, key=order):
        event = event_of(row)
        if event is not None:
            if event in seen:
                duplicates += 1
                continue
            seen.add(event)
        kept.append(row)
    return kept, duplicates


def _clean_leg(leg, engine, census):
    """One usable leg copy, or None with the exclusion counted.

    Origin must read exactly the pool engine, identity must be
    complete, odds and probability must be real numbers, and a
    named booking identity fault fails closed. Nothing is
    repaired by guessing.
    """
    if type(leg) is not dict:
        census["malformed"] += 1
        return None
    if type(leg.get("engine")) is not str \
            or leg.get("engine") != engine:
        census["unknown_origin"] += 1
        return None
    # Exact identity means exact market, specifier and
    # outcome text. A non text market, outcome or specifier
    # counts malformed here and never coerces into an exact
    # agreement downstream. The event key normalises the
    # settled integer form once, by magnitude bound. Each
    # part is bounded so identity output stays bounded.
    event_key = _event_key(leg.get("event_id"))
    market, outcome = leg.get("market"), leg.get("outcome")
    specifier = leg.get("specifier")
    if event_key is None \
            or type(market) is not str or not market \
            or len(market) > MAX_IDENTITY_TEXT \
            or not _clean_text(market) \
            or type(outcome) is not str or not outcome \
            or len(outcome) > MAX_IDENTITY_TEXT \
            or not _clean_text(outcome) \
            or not (specifier is None
                    or type(specifier) is str) \
            or len(specifier or "") > MAX_IDENTITY_TEXT \
            or not _clean_text(specifier or ""):
        census["malformed"] += 1
        return None
    if _fault_named(leg.get("booking_identity_fault")):
        census["identity_fault"] += 1
        return None
    # Market identity binds exactly or not at all, lane
    # 4913. A present market_id travels only as bounded
    # non blank text, or None where the producer recorded
    # none. An integer, oversized, blank or hostile shape
    # excludes the leg counted identity_fault, because the
    # generic leg builder would otherwise stringify it
    # into a booking identity no source stated.
    if "market_id" in leg:
        market_id = leg["market_id"]
        if market_id is not None and (
                type(market_id) is not str
                or not market_id.strip()
                or len(market_id) > MAX_IDENTITY_TEXT
                or not _clean_text(market_id)):
            census["identity_fault"] += 1
            return None
    odds, p = _num(leg.get("odds")), _num(leg.get("probability"))
    if odds is None or odds <= 1.0 or odds > MAX_ODDS \
            or p is None \
            or not 0.0 < p < 1.0:
        census["malformed"] += 1
        return None
    # Output allowlist, lane 4913 Option A. The leg is
    # rebuilt field by field from the exact list lanes
    # 4906 and 4910 proved against real consumers. Nothing
    # unnamed travels, so a huge, hostile or markup extra
    # field cannot echo into a category row, and the
    # rankable and chosen_engine cleaning lane 4894 added
    # in place is subsumed here, never cleaned twice.
    # booking_identity_fault and unrankable_reason drop:
    # a named fault already excluded the leg above, and
    # census unrankable_reasons is the named surface.
    out = {"engine": engine, "event_id": event_key,
           "market": market, "specifier": specifier or "",
           "outcome": outcome, "odds": odds, "probability": p}
    if "market_id" in leg:
        out["market_id"] = leg["market_id"]
    # Known numeric fields travel only as finite numbers. A
    # huge integer edge or rank value is dropped here, never
    # echoed into an output leg where serialising it raises,
    # and the rank gate still names a dropped rank field.
    # lower_bound_ev stays finite or dropped, because the
    # clean floor stamp in arbiter_slips reads it and
    # dropping an honest value would stamp the leg below
    # floor.
    # Implied probability is the de-vigged fair chance slip
    # admission judges coherence against, lane 5996 child B.
    # It travels for every engine, strictly inside its range
    # like p_stats. Dropping it made coherence read unproven
    # and emptied three Best 40 categories on 29 Dec 2026.
    # Lower bound ev travels for every engine since the
    # 29 Dec 2026 clean floor: admission refuses a clean leg
    # whose value is missing, so dropping it here emptied
    # every Best 40 category exactly as dropping implied
    # probability did. The lb_ev spelling is the verdict
    # stamp; lower_bound_ev is the engine leg spelling.
    numeric = ("edge", "implied_prob", "lower_bound_ev") + (
        ("story_strength", "p_stats", "delta_p")
        if engine == "oracle" else ())
    if "lower_bound_ev" not in leg and "lb_ev" in leg:
        leg = dict(leg, lower_bound_ev=leg["lb_ev"])
    for name in numeric:
        if name in leg:
            number = _num(leg[name])
            low, high = NUMERIC_RANGES[name]
            # Probability shaped fields sit strictly inside
            # their range, the rank gate rule for p_stats.
            inside = number is not None and (
                low < number < high
                if name in ("p_stats", "implied_prob")
                else low <= number <= high)
            if inside:
                out[name] = number
    if "lower_bound_ev" in out:
        # Atomic lb identity: value, basis and push snapshot
        # travel together from this same leg, or push would
        # be added twice downstream and the floor would
        # judge a different basis than the stamp recorded.
        if type(leg.get("lb_basis")) is str \
                and leg["lb_basis"].strip() \
                and _clean_text(leg["lb_basis"]):
            out["lb_basis"] = leg["lb_basis"].strip()
        for _push_key in ("p_push", "p_push_pct", "p_draw"):
            _push = _num(leg.get(_push_key))
            if _push is not None and 0.0 <= _push <= 100.0:
                out[_push_key] = _push
    # Data tier, story family and kickoff travel only in
    # their clean shape, lane 4876. An unclean value drops
    # here at the shared root and the rank gate still names
    # a dropped rank field, so nothing is repaired by
    # guessing and no category invents the field back. A
    # text data tier on an Arbiter final drops with the
    # other core final fields.
    if engine == "oracle" and "data_tier" in leg:
        tier = leg["data_tier"]
        if (type(tier) is int
                and 0 <= tier <= MAX_DATA_TIER) \
                or (type(tier) is float
                    and math.isfinite(tier)
                    and tier.is_integer()
                    and 0 <= tier <= MAX_DATA_TIER):
            out["data_tier"] = tier
    if engine == "oracle" and "story_family" in leg:
        family = leg["story_family"]
        if type(family) is str and family.strip() \
                and len(family) <= MAX_IDENTITY_TEXT \
                and _clean_text(family):
            out["story_family"] = family
    if "kickoff" in leg:
        kickoff = leg["kickoff"]
        if type(kickoff) is str and kickoff \
                and len(kickoff) <= 64 and _clean_text(kickoff):
            out["kickoff"] = kickoff
    # Rankable travels only as a plain boolean and
    # chosen_engine only as exact goat or oracle text, lane
    # 4894, so the rank gate still names rankable_flag for
    # plain false and census split and the leg agree.
    if engine == "oracle" and "rankable" in leg \
            and type(leg["rankable"]) is bool:
        out["rankable"] = leg["rankable"]
    if engine == "arbiter" and "chosen_engine" in leg:
        chosen = leg["chosen_engine"]
        if type(chosen) is str and chosen in ("goat", "oracle"):
            out["chosen_engine"] = chosen
    # Source travels on every leg, 30 Dec 2026: the engine
    # origin proven by the pool for GOAT and Oracle legs, and
    # signed final provenance on Arbiter legs only, exact
    # text, so no engine leg can dress itself as a signed
    # final on the row. Agreement legs restamp their source
    # where the exact pair is built.
    if engine in ("goat", "oracle"):
        out["source"] = engine
    elif engine == "arbiter" \
            and type(leg.get("source")) is str \
            and leg["source"] == "arbiter_final":
        out["source"] = "arbiter_final"
    # Both lower bound spellings travel together, 30 Dec
    # 2026. Engine legs persist lower_bound_ev and verdict
    # legs read lb_ev; carrying one spelling only made the
    # other consumer read missing proof and refuse or clear
    # the basis. The value is the same recorded number.
    if "lower_bound_ev" in out:
        out["lb_ev"] = out["lower_bound_ev"]
    # Exact-leg audit and odds age travel, 2 Jan 2027: the
    # persisted engine leg now carries its own bound audit,
    # and dropping it here emptied every Best 40 category as
    # audit_missing at the slip contract. Carry only the
    # bounded stamp fields the release gate reads, rebuilt
    # field by field like the rest of this allowlist, so a
    # hostile extra cannot echo into a category row. A stamp
    # whose verdict is not a known audit verdict drops, and
    # the contract then names audit_missing honestly.
    age = _num(leg.get("odds_age_hours"))
    if age is not None and 0.0 <= age <= 24.0 * 365.0:
        out["odds_age_hours"] = age
    holder = leg.get("goal_verifier")
    audit = holder.get("evidence_audit") \
        if isinstance(holder, dict) else None
    # Malformed restrictive labels fail closed, 2 Jan
    # 2027 security review: a stale flag in any truthy
    # shape, a leg level restrictive verdict, or a
    # selfcheck restrictive audit drops the stamp
    # instead of vanishing in the allowlist rebuild.
    _selfcheck = leg.get("engine_selfcheck")
    _self_audit = _selfcheck.get("evidence_audit") \
        if isinstance(_selfcheck, dict) else None
    _restrictive_leg = (
        str(leg.get("evidence_verdict") or "").strip().upper()
        in ("NOT_SUPPORTED", "UNVERIFIABLE",
            "WEAKLY_SUPPORTED")
        or bool(leg.get("evidence_audit_stale"))
        or (isinstance(_self_audit, dict)
            and str(_self_audit.get("verdict") or "")
            .strip().upper() in (
                "NOT_SUPPORTED", "UNVERIFIABLE",
                "WEAKLY_SUPPORTED")))
    if isinstance(audit, dict) and audit.get("verdict") in (
            "SUPPORTED", "WEAKLY_SUPPORTED", "UNVERIFIABLE",
            "NOT_SUPPORTED") and not _restrictive_leg and not (
                audit.get("stale")
                or audit.get("evidence_stale")):
        def _audit_text(name):
            value = audit.get(name)
            if type(value) is str and len(value) \
                    <= MAX_IDENTITY_TEXT and _clean_text(value):
                return value
            return None
        audited_odds = _num(audit.get("audited_odds"))
        raw_faults = audit.get("faults")
        faults = [f for f in raw_faults
                  if type(f) is str and len(f) <= 128
                  and _clean_text(f)][:20] \
            if isinstance(raw_faults, (list, tuple)) else []
        # Faults and an earlier downgrade verdict are
        # restrictive fields, 2 Jan 2027 security review:
        # they travel with the stamp and win over a
        # supported label instead of dropping in the
        # allowlist rebuild.
        verdict = audit["verdict"]
        downgrade = audit.get("verdict_before_downgrade")
        if downgrade in ("WEAKLY_SUPPORTED", "UNVERIFIABLE",
                         "NOT_SUPPORTED"):
            verdict = downgrade
        elif "verdict_before_downgrade" in audit \
                and downgrade not in (None, "", "SUPPORTED"):
            # Unknown or lowercase downgrade label: fail
            # closed by name instead of ignoring it.
            verdict = "NOT_SUPPORTED"
            faults = faults + ["downgrade_label_unreadable"]
        if "faults" in audit and (
                not isinstance(raw_faults, (list, tuple))
                or len(faults) != len(raw_faults or [])):
            # Malformed faults shape: fail closed.
            verdict = "NOT_SUPPORTED"
            faults = faults + ["faults_unreadable"]
        if faults and verdict in ("SUPPORTED",
                                  "WEAKLY_SUPPORTED"):
            verdict = "NOT_SUPPORTED"
        stamp = {
            "verdict": verdict, "faults": faults,
            "audited_eventId": _audit_text("audited_eventId"),
            "audited_market": _audit_text("audited_market"),
            "audited_specifier":
                _audit_text("audited_specifier") or "",
            "audited_outcome": _audit_text("audited_outcome"),
            "audited_odds": audited_odds,
            "method": _audit_text("method"),
        }
        stamp["evidence_key"] = {
            "eventId": stamp["audited_eventId"],
            "market": stamp["audited_market"],
            "specifier": stamp["audited_specifier"],
            "outcome": stamp["audited_outcome"],
            "odds": audited_odds}
        # Security review, 2 Jan 2027: the stamp travels
        # only when it binds exactly to this leg event,
        # market, specifier, outcome and odds. A blank or
        # foreign audited event drops the stamp, and the
        # contract then names audit_missing honestly
        # instead of reading a borrowed stamp supported.
        if stamp["audited_eventId"] == out["event_id"] \
                and stamp["audited_market"] == out["market"] \
                and stamp["audited_specifier"] \
                == out["specifier"] \
                and stamp["audited_outcome"] == out["outcome"] \
                and audited_odds is not None \
                and abs(audited_odds - out["odds"]) <= 1e-9:
            out["goal_verifier"] = {"evidence_audit": stamp}
    # Market family, lower bound chance and parity travel,
    # 2 Jan 2027: validator R31 and grading read them on
    # shipped Best 40 legs, and dropping them here starved
    # the generic leg builder that carries them onward.
    # Security review, slice G: the family travels only as a
    # canonical register key the market identity itself
    # proves, lb_chance as a plain chance, and parity through
    # the shared rebuild, so a totals stamp on a 1X2 leg or a
    # forged signed parity record cannot echo into a row.
    family = verified_market_family(
        leg.get("market_family"), out["market"], out["outcome"])
    if family is not None:
        out["market_family"] = family
    lb_chance = _num(leg.get("lb_chance"))
    if lb_chance is not None and 0.0 <= lb_chance <= 1.0:
        out["lb_chance"] = lb_chance
    parity = rebuild_parity_record(
        leg.get("parity"), out["event_id"], out["market"],
        out["specifier"], out["outcome"])
    if parity is not None:
        out["parity"] = parity
    return out


def _usable(leg, engine):
    """True when a leg cleans usable, census discarded."""
    if leg is None:
        return False
    census = {"unknown_origin": 0, "identity_fault": 0,
              "malformed": 0}
    return _clean_leg(leg, engine, census) is not None


def _fixture_score(row):
    """Usable engine legs in a fixture row, for dedupe choice."""
    return sum(1 for engine in ("goat", "oracle")
               if _usable(row.get(engine), engine))


def _final_score(pick):
    """One when an Arbiter final is signed shape and usable."""
    if type(pick.get("source")) is not str \
            or pick.get("source") != "arbiter_final":
        return 0
    leg = dict(pick)
    leg["engine"] = "arbiter"
    return 1 if _usable(leg, "arbiter") else 0


def _unique_events(legs, census):
    """One leg per event identity in one engine pool.

    The same leg event under two fixture rows is one fixture,
    however the rows named it. First leg in deterministic
    fixture order wins, repeats counted by name.
    """
    kept, seen = [], set()
    for leg in legs:
        if leg["event_id"] in seen:
            census["duplicate_leg_events"] = \
                census.get("duplicate_leg_events", 0) + 1
            continue
        seen.add(leg["event_id"])
        kept.append(leg)
    census.setdefault("duplicate_leg_events", 0)
    return kept


def _probability_key(leg):
    return (-leg["probability"], -_edge(leg), _kickoff(leg),
            leg["event_id"], _identity(leg))


def _ranked_probability(legs):
    return sorted(legs, key=_probability_key)


def _ranked_oracle(legs, census):
    """Oracle rank method exactly, unrankable excluded named."""
    rankable = []
    reasons = census.setdefault("unrankable_reasons", {})
    for leg in legs:
        # Recompute the rank gate from leg fields so a stale
        # rankable flag cannot dress an invalid leg as rankable.
        # Data tier is zero based in the slice 1 persisted shape.
        invalid = []
        tier = leg.get("data_tier")
        # An integral float tier, as JSON numbers can arrive,
        # reads as that tier. Boolean and non integral values
        # stay unrankable with the field named.
        if type(tier) is float and tier.is_integer():
            tier = int(tier)
        if type(tier) is not int \
                or tier < 0 or tier > MAX_DATA_TIER:
            # Magnitude bound before any text conversion or
            # output echo, same bound as identity parts.
            invalid.append("data_tier")
        family = leg.get("story_family")
        if type(family) is not str or not family.strip() \
                or len(family) > MAX_IDENTITY_TEXT:
            invalid.append("story_family")
        p_stats = _num(leg.get("p_stats"))
        if p_stats is None or not 0.0 < p_stats < 1.0:
            invalid.append("p_stats")
        delta = _num(leg.get("delta_p"))
        if delta is None or not -1.0 <= delta <= 1.0:
            invalid.append("delta_p")
        if leg.get("rankable") is False and not invalid:
            invalid.append("rankable_flag")
        if invalid:
            census["unrankable"] += 1
            for name in invalid:
                reasons[name] = reasons.get(name, 0) + 1
            continue
        leg["data_tier"], leg["story_family"] = tier, family
        rankable.append(leg)
    families = {}
    for leg in rankable:
        strength = _num(leg.get("story_strength"))
        if strength is not None:
            families.setdefault(leg["story_family"], []).append(strength)
    for values in families.values():
        values.sort()

    def percentile(leg):
        # Midrank percentile: equal strengths share one value and
        # a family with one measured leg gives it 0.5, so a
        # singleton family never inflates to the top.
        values = families.get(leg["story_family"]) or []
        strength = _num(leg.get("story_strength"))
        if strength is None or not values:
            return None
        below = sum(1 for v in values if v < strength)
        equal = sum(1 for v in values if v == strength)
        return (below + 0.5 * equal) / len(values)

    def key(leg):
        pct = percentile(leg)
        # Stamp the percentile the rank used, 2 Jan 2027: it
        # depends on the whole story family pool, so no later
        # reader can recompute it from the leg alone. The stamp
        # rides into slips.json and the checklist verifies the
        # Oracle rank order from it. The fallback shape stamps
        # None, never an invented percentile.
        leg["story_strength_percentile"] = pct
        if pct is not None:
            return (int(leg["data_tier"]), 0, -pct,
                    -float(leg["p_stats"]), 0.0,
                    leg["event_id"], _identity(leg))
        # Settled fallback where story strength is absent:
        # data tier, stats chance, delta. Never probability.
        return (int(leg["data_tier"]), 1, 0.0,
                -float(leg["p_stats"]), -float(leg["delta_p"]),
                leg["event_id"], _identity(leg))

    return sorted(rankable, key=key)


def _row(category, legs, qualified, census, shortfall, notes):
    return {"legs": legs, "qualified": qualified,
            "census": census, "shortfall": shortfall,
            "notes": notes, "gate_class": GATE_CLASS,
            "cap": CAP, "rank_rule": RANK_RULES[category],
            "leg_identities": [_identity(leg) for leg in legs]}


# Census exclusions that empty a pool by defect, fresh review
# block 2, 30 Dec 2026. No bet, a near agreement and a
# duplicate copy are not defect exclusions: the first two are
# a truly empty pool and a duplicate still leaves its kept
# copy to judge. Unrankable is missing Oracle rank proof, the
# same defect family as missing lower bound proof.
DEFECT_EXCLUSION_KEYS = ("unknown_origin", "identity_fault",
                         "malformed", "unrankable")

# Admission reasons that prove a standing fence removed the
# leg, the leg_parity admission vocabulary. Every other named
# reason, proof missing included, and every removal with no
# named reason at all leaves the empty unproven as lawful.
LAWFUL_ADMISSION_REASONS = frozenset((
    "below_clean_floor_lottery_only", "thin_data",
    "coherence_quarantine", "audit_not_supported",
    "edge_suppressed", "lottery_odds_out_of_band",
    "lottery_confidence_below_50", "lottery_lb_ev_below_floor",
    "lottery_thin_data"))


def _defect_counts(*censuses):
    """Positive defect exclusion counts summed over censuses."""
    counts = {}
    for census in censuses:
        for key in DEFECT_EXCLUSION_KEYS:
            amount = (census or {}).get(key)
            if type(amount) is int and amount > 0:
                counts[key] = counts.get(key, 0) + amount
    return counts


def _defect_admission_reason(reason):
    """True where a named admission reason is itself a defect.

    Missing proof is the named family; a defect exclusion
    name returned by a predicate reads the same way."""
    return reason.endswith("proof_missing") \
        or reason in DEFECT_EXCLUSION_KEYS \
        or reason == "admission_unproven"


def _admitted(category, ranked, admit):
    """Ranked legs admission allows, in rank order, count
    removed, named removal reasons and removals no named
    fence or defect reason proves. Admission is judged
    before the take, lane 5996 child B, so a lawful removal
    refills from the next ranked qualified leg instead of
    shipping short or empty. With no predicate the ranked
    pool passes untouched, which keeps replay of a recorded
    row exact. The predicate owns the gate law and may return
    a plain verdict or a verdict with named reasons; this
    builder never weakens it and never invents a reason. A
    removal judged leg by leg, never from the aggregate
    reason counts, so two fence reasons on one leg cannot
    dress a second unexplained removal as lawful."""
    if admit is None:
        return list(ranked), 0, {}, 0
    kept, reasons, unproven = [], {}, 0
    for leg in ranked:
        verdict = admit(category, leg)
        if isinstance(verdict, tuple):
            allowed = bool(verdict[0])
            named = verdict[1] if len(verdict) > 1 else []
        else:
            allowed, named = bool(verdict), []
        if allowed:
            kept.append(leg)
        else:
            named = [reason for reason in named or []
                     if type(reason) is str and reason]
            for reason in named:
                reasons[reason] = reasons.get(reason, 0) + 1
            if not any(reason in LAWFUL_ADMISSION_REASONS
                       or _defect_admission_reason(reason)
                       for reason in named):
                unproven += 1
    return kept, len(ranked) - len(kept), reasons, unproven


def _reasons_text(reasons):
    """Named admission reasons as reason=count, or empty."""
    if not reasons:
        return ""
    return " (" + ", ".join(
        "%s=%d" % item for item in sorted(reasons.items())) + ")"


def _admission_note(removed, reasons=None):
    return ("%d leg(s) removed by slip admission before the "
            "take%s, refilled in rank order from the qualified "
            "pool, never padded"
            % (removed, _reasons_text(reasons or {})))


def _merged_reasons(reasons, defects, unproven=0):
    """Admission reasons, defect exclusions and unproven
    removals as one named count map for the shortfall."""
    merged = dict(reasons or {})
    for key, amount in (defects or {}).items():
        merged[key] = merged.get(key, 0) + amount
    if unproven:
        merged["admission_unproven"] = \
            merged.get("admission_unproven", 0) + unproven
    return merged


def _empty_is_defect(pool_count, reasons, defects, unproven,
                     removed):
    """True where an empty row must not read lawful.

    Lawful is exactly two shapes, fresh review block 2,
    30 Dec 2026: the pool is truly empty with no defect
    exclusion, or admission removed pool legs and every
    removal carries a named standing fence reason. A defect
    exclusion, a missing proof or other non fence admission
    reason, an unproven removal, or a pool that vanished
    with no admission removal recorded is a defect empty."""
    if defects or unproven:
        return True
    if any(reason not in LAWFUL_ADMISSION_REASONS
           for reason in (reasons or {})):
        return True
    return pool_count > 0 and not removed


def _shortfall(name, legs, pool_label, pool_count, reasons=None,
               defects=None, unproven=0, removed=0):
    """Short or empty reason, lawful only as proven above.

    A lawful empty row states that no eligible leg remains
    after admission fences and names the fence reasons. A
    defect empty row names the defect exclusions and never
    borrows the lawful wording, so a reader and the funnel
    census can tell the two apart in all five categories.
    A short row keeps the cap is never a quota wording and
    names defect exclusions beside the admission reasons."""
    if len(legs) >= CAP:
        return None
    merged = _merged_reasons(reasons, defects, unproven)
    if not legs:
        if _empty_is_defect(pool_count, reasons, defects,
                            unproven, removed):
            return ("%s empty: defect exclusions emptied the "
                    "pool%s; %s %d, none padded"
                    % (name, _reasons_text(merged),
                       pool_label, pool_count))
        return ("%s empty: no eligible leg after admission "
                "fences%s; %s %d, none padded"
                % (name, _reasons_text(merged),
                   pool_label, pool_count))
    return ("%s short: %d leg(s) from %s %d%s, cap %d is never "
            "a quota, none padded"
            % (name, len(legs), pool_label, pool_count,
               _reasons_text(merged), CAP))


def build_best40(engine_legs_by_fixture, final_picks, admit=None):
    """Build the five Best 40 rows.

    Inputs: per fixture engine leg records in the slice 1
    persisted shape, each a dict with goat, oracle and
    agreement keys, and Arbiter final signed picks. The admit
    predicate, when supplied, judges slip admission on a
    cleaned leg before the take, so lawful removals refill in
    rank order until forty admitted legs or the pool runs out,
    lane 5996 child B. Returns a dict keyed by category with
    legs, qualified pool count, census, shortfall reason or
    None, notes, and the leg identity set slice 4 alias
    binding reads.
    """
    fixtures = [row for row in _plain_rows(engine_legs_by_fixture)
                if type(row) is dict]
    fixtures, duplicate_fixtures = _dedupe_rows(
        fixtures, _fixture_event, _fixture_score)
    goat_census = {"unknown_origin": 0, "identity_fault": 0,
                   "malformed": 0, "no_bet": 0,
                   "duplicate_fixtures": duplicate_fixtures}
    oracle_census = dict(goat_census, unrankable=0)
    goat_legs, oracle_legs = [], []
    for row in fixtures:
        if row.get("goat") is None:
            goat_census["no_bet"] += 1
        else:
            leg = _clean_leg(row["goat"], "goat", goat_census)
            if leg:
                goat_legs.append(leg)
        if row.get("oracle") is None:
            oracle_census["no_bet"] += 1
        else:
            leg = _clean_leg(row["oracle"], "oracle", oracle_census)
            if leg:
                oracle_legs.append(leg)
    goat_legs = _unique_events(goat_legs, goat_census)
    oracle_legs = _unique_events(oracle_legs, oracle_census)
    ranked_goat = _ranked_probability(goat_legs)
    ranked_oracle = _ranked_oracle(oracle_legs, oracle_census)

    out = {}
    admitted_oracle, oracle_removed, oracle_reasons, \
        oracle_unproven = _admitted(
            "oracle_best_40", ranked_oracle, admit)
    oracle_census["admission_removed"] = oracle_removed
    oracle_census["admission_reasons"] = oracle_reasons
    oracle_census["defect_exclusions"] = _defect_counts(
        oracle_census)
    legs = admitted_oracle[:CAP]
    notes = []
    if oracle_census["unrankable"]:
        notes.append("%d Oracle leg(s) unrankable, excluded with "
                     "the reason named, never ranked on probability"
                     % oracle_census["unrankable"])
    if oracle_removed:
        notes.append(_admission_note(oracle_removed,
                                     oracle_reasons))
    out["oracle_best_40"] = _row(
        "oracle_best_40",
        legs, len(ranked_oracle), dict(oracle_census),
        _shortfall("Oracle only Best 40", legs, "oracle pool",
                   len(ranked_oracle), oracle_reasons,
                   defects=oracle_census["defect_exclusions"],
                   unproven=oracle_unproven,
                   removed=oracle_removed), notes)

    admitted_goat, goat_removed, goat_reasons, \
        goat_unproven = _admitted(
            "goat_best_40", ranked_goat, admit)
    goat_census["admission_removed"] = goat_removed
    goat_census["admission_reasons"] = goat_reasons
    goat_census["defect_exclusions"] = _defect_counts(goat_census)
    legs = admitted_goat[:CAP]
    out["goat_best_40"] = _row(
        "goat_best_40",
        legs, len(ranked_goat), dict(goat_census),
        _shortfall("GOAT only Best 40", legs, "goat pool",
                   len(ranked_goat), goat_reasons,
                   defects=goat_census["defect_exclusions"],
                   unproven=goat_unproven,
                   removed=goat_removed),
        [_admission_note(goat_removed, goat_reasons)]
        if goat_removed else [])

    out["oracle_goat_best_40"] = _combined(
        ranked_oracle, ranked_goat, oracle_census, goat_census,
        duplicate_fixtures, admit=admit)
    out["agreement_best_40"] = _agreement(
        fixtures, duplicate_fixtures, admit=admit)
    out["arbiter_best_40"] = _arbiter(final_picks, admit=admit)
    return out


def _combined(ranked_oracle, ranked_goat, oracle_census,
              goat_census, duplicate_fixtures=0, admit=None):
    """Oracle best 20 plus GOAT best 20, one leg per fixture.

    A shared fixture stays with the half where it ranks higher
    inside its own half. The losing half refills with its next
    best candidate that does not collide with a fixture already
    in the slip. No cross engine number is ever compared: rank
    position inside each half is the only comparison. Admission
    is judged on each half before the take, lane 5996 child B,
    so each half refills from its own ranked pool and never
    from the other engine.
    """
    oracle_pool, goat_pool = len(ranked_oracle), len(ranked_goat)
    ranked_oracle, oracle_removed, oracle_reasons, \
        oracle_unproven = _admitted(
            "oracle_goat_best_40", ranked_oracle, admit)
    ranked_goat, goat_removed, goat_reasons, \
        goat_unproven = _admitted(
            "oracle_goat_best_40", ranked_goat, admit)
    defects = _defect_counts(oracle_census, goat_census)
    unproven = oracle_unproven + goat_unproven
    combined_reasons = dict(oracle_reasons)
    for _reason, _count in goat_reasons.items():
        combined_reasons[_reason] = \
            combined_reasons.get(_reason, 0) + _count
    oracle_rank = {leg["event_id"]: i
                   for i, leg in enumerate(ranked_oracle)}
    goat_rank = {leg["event_id"]: i
                 for i, leg in enumerate(ranked_goat)}
    shared = {event for event in oracle_rank
              if event in goat_rank
              and oracle_rank[event] < HALF + len(ranked_goat)
              and goat_rank[event] < HALF + len(ranked_oracle)}
    # A fixture only contests when both halves would take it
    # before refill, meaning inside each half best 20 window
    # widened by the collisions ahead of it. The greedy fill
    # below settles the rest by construction.
    oracle_keeps, goat_keeps = set(), set()
    rank_ties = []
    for event in shared:
        if oracle_rank[event] < HALF and goat_rank[event] < HALF:
            if oracle_rank[event] <= goat_rank[event]:
                oracle_keeps.add(event)
                if oracle_rank[event] == goat_rank[event]:
                    rank_ties.append(event)
            else:
                goat_keeps.add(event)

    refills = {"oracle": [], "goat": []}
    collisions = {"oracle": [], "goat": []}

    def fill(ranked, keeps, taken, half):
        legs = []
        for index, leg in enumerate(ranked):
            if len(legs) >= HALF:
                break
            event = leg["event_id"]
            if event in taken or (
                    event in (oracle_keeps | goat_keeps)
                    and event not in keeps):
                collisions[half].append(event)
                continue
            legs.append(leg)
            taken.add(event)
            if index >= HALF:
                refills[half].append(event)
        return legs

    taken = set()
    oracle_half = fill(ranked_oracle, oracle_keeps, taken, "oracle")
    goat_half = fill(ranked_goat, goat_keeps, taken, "goat")
    legs = oracle_half + goat_half
    census = {"oracle_pool": oracle_pool,
              "goat_pool": goat_pool,
              "admission_removed": {"oracle": oracle_removed,
                                    "goat": goat_removed},
              "admission_reasons": combined_reasons,
              "oracle_half": len(oracle_half),
              "goat_half": len(goat_half),
              "shared_fixtures": len(
                  set(oracle_rank) & set(goat_rank)),
              "shared_fixture_ids": sorted(
                  set(oracle_rank) & set(goat_rank)),
              "contested_fixture_ids": sorted(
                  oracle_keeps | goat_keeps),
              "rank_ties_kept_by_oracle": sorted(rank_ties),
              "refills": refills,
              "collisions_skipped": collisions,
              "duplicate_fixtures": duplicate_fixtures,
              "defect_exclusions": defects,
              "oracle_unrankable": oracle_census["unrankable"]}
    short_parts = []
    if len(oracle_half) < HALF:
        short_parts.append(
            "oracle half short: %d of %d from oracle pool %d"
            % (len(oracle_half), HALF, oracle_pool))
    if len(goat_half) < HALF:
        short_parts.append(
            "goat half short: %d of %d from goat pool %d"
            % (len(goat_half), HALF, goat_pool))
    removed = oracle_removed + goat_removed
    if not legs and short_parts:
        # Empty combined row: lawful only as proven for the
        # single pool rows, with both pools named and no
        # half count phrasing the funnel reads as a defect
        # marker on a truly empty lawful row.
        merged = _merged_reasons(combined_reasons, defects,
                                 unproven)
        if _empty_is_defect(oracle_pool + goat_pool,
                            combined_reasons, defects,
                            unproven, removed):
            shortfall = ("Oracle and GOAT Best 40 empty: "
                         "defect exclusions emptied the pool%s; "
                         "oracle pool %d, goat pool %d, none "
                         "padded across engines"
                         % (_reasons_text(merged),
                            oracle_pool, goat_pool))
        else:
            shortfall = ("Oracle and GOAT Best 40 empty: no "
                         "eligible leg after admission fences%s; "
                         "oracle pool %d, goat pool %d, none "
                         "padded across engines"
                         % (_reasons_text(merged),
                            oracle_pool, goat_pool))
    else:
        shortfall = ("Oracle and GOAT Best 40 short: "
                     + "; ".join(short_parts)
                     + _reasons_text(_merged_reasons(
                         combined_reasons, defects, unproven))
                     + ", none padded across engines"
                     if short_parts else None)
    return _row("oracle_goat_best_40", legs,
                oracle_pool + goat_pool,
                census, shortfall,
                [_admission_note(removed, combined_reasons)]
                if removed else [])


def _agreement(fixtures, duplicate_fixtures=0, admit=None):
    """Exact agreement only, weaker probability first."""
    census = {"exact": 0, "near_excluded": 0, "oracle_no_bet": 0,
              "goat_no_bet": 0, "unknown_origin": 0,
              "identity_fault": 0, "malformed": 0,
              "duplicate_fixtures": duplicate_fixtures,
              "near_reasons": {}}
    legs = []
    seen_exact = set()
    census["duplicate_leg_events"] = 0
    for row in fixtures:
        goat_raw, oracle_raw = row.get("goat"), row.get("oracle")
        if oracle_raw is None:
            census["oracle_no_bet"] += 1
            continue
        if goat_raw is None:
            census["goat_no_bet"] += 1
            continue
        goat = _clean_leg(goat_raw, "goat", census)
        oracle = _clean_leg(oracle_raw, "oracle", census)
        if not goat or not oracle:
            continue
        if _identity(goat) != _identity(oracle):
            census["near_excluded"] += 1
            if goat["event_id"] != oracle["event_id"]:
                reason = "different_event"
            elif goat["market"] != oracle["market"]:
                reason = "different_market"
            elif (goat.get("specifier") or "") != \
                    (oracle.get("specifier") or ""):
                reason = "different_line"
            else:
                reason = "different_outcome"
            near = census["near_reasons"]
            near[reason] = near.get(reason, 0) + 1
            continue
        if oracle["event_id"] in seen_exact:
            census["duplicate_leg_events"] = \
                census.get("duplicate_leg_events", 0) + 1
            continue
        seen_exact.add(oracle["event_id"])
        census["exact"] += 1
        detail = row.get("agreement")
        if type(detail) is not dict:
            detail = {}
        leg = dict(oracle)
        leg["engine"] = "agreement"
        leg["source"] = "agreement"
        leg["goat_probability"] = goat["probability"]
        leg["oracle_probability"] = oracle["probability"]
        leg["agreement_gap"] = abs(goat["probability"]
                                   - oracle["probability"])
        leg["weaker_probability"] = min(goat["probability"],
                                        oracle["probability"])
        leg["mean_probability"] = (goat["probability"]
                                   + oracle["probability"]) / 2.0
        # Odds mismatch named with both odds. Oracle odds stay
        # on the leg for booking, never silently replaced.
        leg["odds_mismatch"] = (
            [goat["odds"], oracle["odds"]]
            if goat["odds"] != oracle["odds"] else None)
        leg["agreement_stamped"] = detail.get("stamped") is True
        leg["agreement_strong"] = detail.get("strong") is True
        legs.append(leg)

    def key(leg):
        weaker = min(leg["goat_probability"],
                     leg["oracle_probability"])
        mean = (leg["goat_probability"]
                + leg["oracle_probability"]) / 2.0
        return (-weaker, -mean, -_edge(leg), _kickoff(leg),
                leg["event_id"], _identity(leg))

    admitted, removed, reasons, unproven = _admitted(
        "agreement_best_40", sorted(legs, key=key), admit)
    census["admission_removed"] = removed
    census["admission_reasons"] = reasons
    census["defect_exclusions"] = _defect_counts(census)
    legs = admitted[:CAP]
    notes = []
    if removed:
        notes.append(_admission_note(removed, reasons))
    if census["near_excluded"]:
        notes.append("%d near agreement fixture(s) excluded, "
                     "exact identity only, never padded"
                     % census["near_excluded"])
    return _row("agreement_best_40", legs, census["exact"], census,
                _shortfall("Oracle and GOAT Agreement 40", legs,
                           "exact agreement pool from oracle pool",
                           census["exact"], reasons,
                           defects=census["defect_exclusions"],
                           unproven=unproven, removed=removed),
                notes)


def _arbiter(final_picks, admit=None):
    """Arbiter final signed selections only, probability first.

    Admission removes a signed final from this category only,
    with the count named. The signed final itself is never
    swapped, renamed or erased, and refill walks the remaining
    signed finals in rank order.
    """
    census = {"unknown_origin": 0, "identity_fault": 0,
              "malformed": 0, "duplicate_finals": 0,
              "chosen_engine_split": {"goat": 0, "oracle": 0}}
    picks = [pick for pick in _plain_rows(final_picks)
             if type(pick) is dict]
    picks, census["duplicate_finals"] = _dedupe_rows(
        picks, lambda pick: _event_key(pick.get("event_id")),
        _final_score)
    legs = []
    for pick in picks:
        if type(pick.get("source")) is not str \
                or pick.get("source") != "arbiter_final":
            census["unknown_origin"] += 1
            continue
        leg = dict(pick)
        leg["engine"] = "arbiter"
        clean = _clean_leg(leg, "arbiter", census)
        if clean:
            legs.append(clean)
    pool = len(legs)
    admitted, removed, reasons, unproven = _admitted(
        "arbiter_best_40", _ranked_probability(legs), admit)
    census["admission_removed"] = removed
    census["admission_reasons"] = reasons
    census["defect_exclusions"] = _defect_counts(census)
    legs = admitted[:CAP]
    for leg in legs:
        chosen = leg.get("chosen_engine")
        if type(chosen) is str \
                and chosen in census["chosen_engine_split"]:
            census["chosen_engine_split"][chosen] += 1
    return _row("arbiter_best_40", legs, pool, census,
                _shortfall("Arbiter Best 40", legs,
                           "arbiter final pool", pool, reasons,
                           defects=census["defect_exclusions"],
                           unproven=unproven, removed=removed),
                [_admission_note(removed, reasons)]
                if removed else [])
