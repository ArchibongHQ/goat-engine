"""Fresh Arbiter coverage census with second-reader recount (G).

Purpose: build one fresh census over hashed artefacts for one generation
with per-final rows, booking_allowed and canonical_promoted booleans,
five separate zero-count checks (uncovered, unstamped, mismatched,
synthetic only, no lawful home), closed-list exceptions only, and a
recount helper that recomputes every count from the per-final rows.
Either boolean false withholds.

Exact identity, 1 Jan 2027: every row carries market, specifier,
outcome, identity hash, claiming categories, exact claim count and
variant identities, derived from the signed finals source and the
slips artefact, never from producer flags alone. Duplicate finals
fault by name and stay in the denominator. A forged exact_covered
flag cannot recount clean: the recount checks the claim against
the row identity and, when sources are supplied, re-derives every
row from those artefacts.

Public API:
  fresh_census(...) -> census document.
  derive_rows(signed_finals, slips) -> per-final identity rows.
  identity_tuple(row), identity_hash(row) -> exact identity.
  recount_census(document, signed_finals=None, slips=None).
  withholding_reasons(document) -> list of named reasons.
  CLOSED_EXCEPTIONS, SCHEMA constants.

Failures: never raises on malformed input; malformed rows become named
counts or faults instead of silent passes.
"""
import hashlib
import json
import math

SCHEMA = "all-issues-arbiter-fresh-census-v2"
CLOSED_EXCEPTIONS = ("signed_final_lottery_fence_exception",
                     "signed_final_lottery_capacity_exception")
REQUIRED_FINAL_FIELDS = (
    "event_id", "market", "specifier", "outcome", "identity_hash",
    "claiming_categories", "exact_claim_count", "variant_identities",
    "covered", "exact_covered", "unstamped", "mismatched",
    "synthetic_only", "no_lawful_home", "exception",
    "exception_record",
)
# Separate named artefact hashes, never one combined blob.
ARTEFACT_HASH_KEYS = ("verdicts", "slips", "signed_finals")
# A non-finite specifier is never a signed line identity. It
# keeps a distinct marker so it can never collapse to blank
# and claim exact coverage against a blank specifier final.
NONFINITE_SPECIFIER = "\x00nonfinite-specifier"
LOTTERY_FENCE_REASONS = frozenset({
    "lottery_odds_out_of_band", "lottery_confidence_below_50",
    "lottery_lb_ev_below_floor", "lottery_thin_data"})


def artefact_hash(value):
    """sha256 of canonical JSON for one named artefact."""
    return "sha256:" + _sha(value)


def slips_artefact_hash(slips):
    """Hash of the slips artefact without generation stamps.

    The producer stamps generation_id onto repository_slips
    after the census is built and the record is then written.
    Binding the stamp would make every lawful persisted
    record fail its own gate, so the stamp fields are the
    one named exclusion from the slips hash.
    """
    if isinstance(slips, dict):
        slips = {key: value for key, value in slips.items()
                 if key not in ("generation_id",
                                "generation_conflict")}
    return artefact_hash(slips)


def valid_artefact_hashes(hashes):
    """Exactly the named hashes, each a real sha256 value."""
    if not isinstance(hashes, dict) \
            or set(hashes) != set(ARTEFACT_HASH_KEYS):
        return False
    for value in hashes.values():
        if not isinstance(value, str) \
                or not value.startswith("sha256:") \
                or len(value) != 71 \
                or any(c not in "0123456789abcdef"
                       for c in value[7:]):
            return False
    return True


def alias_disagreement(row):
    """Named fault when eventId and event_id differ."""
    if not isinstance(row, dict):
        return None
    first, second = row.get("eventId"), row.get("event_id")
    for value in (first, second):
        if value is not None and not (
                isinstance(value, str) and value.strip()):
            return "event_identity_disagreement:%s,%s" % (
                first, second)
    if isinstance(first, str) and isinstance(second, str) \
            and first.strip() != second.strip():
        return "event_identity_disagreement:%s,%s" % (
            first.strip(), second.strip())
    return None


def _event_id(row):
    """Event identifier from either spelling, blank when absent.

    Disagreement between spellings is judged by the caller;
    this reader only picks a present value for identity.
    """
    row = row if isinstance(row, dict) else {}
    for key in ("eventId", "event_id"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def identity_tuple(row):
    """Exact booking identity: event, market, specifier, outcome.

    Reuses leg_parity.signed_leg_identity, the signed final
    proof discipline: canonical market, specifier value with
    decimal spelling normalised, outcome whitespace collapsed
    and lowered. Odds are never identity. Market_id alone is
    never identity. Failure: malformed rows return blank parts,
    which match nothing exact.
    """
    row = row if isinstance(row, dict) else {}
    try:
        import leg_parity
        probe = dict(row)
        if not probe.get("eventId"):
            probe["eventId"] = _event_id(row)
        return tuple(NONFINITE_SPECIFIER if part is None
                     else str(part)
                     for part in leg_parity.signed_leg_identity(probe))
    except Exception:  # noqa: BLE001 - local spelling stands
        book = row.get("bookAs") if isinstance(
            row.get("bookAs"), dict) else {}
        specifier = row.get("specifier")
        if specifier is None:
            specifier = book.get("specifier")
        specifier = str(specifier or "").strip().lower()
        if "=" in specifier:
            specifier = specifier.rsplit("=", 1)[1].strip()
        return (
            _event_id(row),
            " ".join(str(row.get("market") or book.get("market")
                         or "").split()).lower(),
            specifier,
            " ".join(str(row.get("outcome") or book.get("outcome")
                         or "").split()).lower(),
        )


def identity_hash(row):
    """Hash of the exact identity tuple, odds excluded.

    Serialisation: sha256 over canonical JSON of the four
    identity parts, prefixed sha256:, beside the booking
    journal leg_set_hash spelling and never a second form for
    the same leg. Input: leg or final mapping. Output: string.
    """
    return "sha256:" + _sha(list(identity_tuple(row)))


def identity_record(row):
    """Identity as recorded on a census row, spellings kept."""
    row = row if isinstance(row, dict) else {}
    book = row.get("bookAs") if isinstance(
        row.get("bookAs"), dict) else {}
    # A blank top-level value is absent, not a shadow: every
    # identity field falls through to bookAs, matching the
    # leg_parity reader the hash binds.
    def pick(key):
        value = row.get(key)
        if value is None or not str(value).strip():
            value = book.get(key)
        return value
    specifier = pick("specifier")
    return {
        "event_id": _event_id(row),
        "market": pick("market"),
        "specifier": "" if specifier is None else str(specifier),
        "outcome": pick("outcome"),
        "identity_hash": identity_hash(row),
    }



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


def _slip_legs(slips):
    """Yield (claiming identifier, leg) from a slips artefact.

    Accepts the categories mapping name to {legs: [...]}, a
    slips document carrying categories, or a flat leg list.
    The claiming identifier is the leg row_id or source_key
    when the builder stamped one, else the category name, so
    basket sub-entries keep their own identifier. Oracle
    native claim and alias rows from the 63 row emit claim
    exact coverage beside the GOAT categories, 2 Jan 2027:
    native slips book through their own caller with exact
    reload, so a signed final carried exactly there is
    covered, while named exception and lawful empty native
    rows claim nothing and player shots never claims.
    """
    if isinstance(slips, dict):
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
                    or row.get("source_key") \
                    == "STATS_PLAYER_SHOTS" \
                    or str(row.get("source_key") or "") \
                    not in _known \
                    or _row_counts.get(
                        str(row.get("source_key") or ""),
                        0) > 1 \
                    or row.get("named_exception") \
                    or row.get("census_only") \
                    or row.get("print_only") \
                    or ("primary_state" in row and row.get(
                        "primary_state") not in (
                            "bookable", "alias", "claim")) \
                    or (str(row.get("status") or "")
                        .strip().lower() in (
                        "named_exception", "print_only",
                        "census_only", "exception", "held",
                        "mapped", "lawful_empty")) \
                    or ("chance_provenance" in row
                        and row.get("chance_provenance")
                        != _native_provenance()) \
                    or (_booking_eligible_refused(
                    row.get("booking_eligible"))
                        and row.get("state") == "claim"):
                # Player shots never claims on any path,
                # 2 Jan 2027 security review.
                continue
            row_legs = _native_row_legs(
                row.get("legs"),
                str(row.get("source_key") or ""))
            if row_legs is None:
                continue
            for leg in row_legs:
                yield str(row.get("source_key") or ""), leg
        if rows is None:
            # Security review, 2 Jan 2027: the fallback
            # serves only artefacts with no emit document
            # at all. An emit that judged the native rows
            # to claim nothing is final, never resurrected
            # from native_categories.
            _entries = slips.get("native_categories")
            _entries = _entries if isinstance(
                _entries, (list, tuple)) else []
            _entry_counts = {}
            for e in _entries:
                if isinstance(e, dict):
                    _k = str(e.get("category")
                             or e.get("key") or "")
                    _entry_counts[_k] = \
                        _entry_counts.get(_k, 0) + 1
            for entry in _entries:
                if not isinstance(entry, dict) \
                        or entry.get("state") not in (
                            "bookable", "alias") \
                        or entry.get("named_exception") \
                        or entry.get("census_only") \
                        or entry.get("print_only") \
                        or ("primary_state" in entry
                            and entry.get("primary_state")
                            not in ("bookable", "alias",
                                    "claim")) \
                        or str(entry.get("status")
                               or "").strip().lower() in (
                                   "named_exception",
                                   "print_only",
                                   "census_only", "exception",
                                   "held", "mapped",
                                   "lawful_empty"):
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
                            NATIVE_CHANCE_PROVENANCE
                            as _native_prov)
                    except Exception:
                        continue
                    if entry.get("chance_provenance") \
                            != _native_prov:
                        continue
                _legs = _native_row_legs(
                    entry.get("legs"), key)
                if _legs is None:
                    continue
                for leg in _legs:
                    yield key, leg
    categories = slips
    if isinstance(slips, dict) and isinstance(
            slips.get("categories"), dict):
        categories = slips["categories"]
    elif isinstance(slips, dict) and isinstance(
            slips.get("slips"), list):
        # Canonical slips document: entries carry category and
        # legs. Basket singles repeat the same legs, so only
        # the entry legs count, never both.
        for entry in slips["slips"]:
            if not isinstance(entry, dict):
                continue
            name = entry.get("category") or entry.get("name") or ""
            for leg in entry.get("legs") or []:
                if isinstance(leg, dict):
                    claim = (leg.get("row_id")
                             or leg.get("source_key")
                             or leg.get("sub_entry_id") or name)
                    yield str(claim), leg
        return
    if isinstance(categories, dict):
        for name, info in categories.items():
            legs = info.get("legs") if isinstance(info, dict) else info
            for leg in legs if isinstance(legs, list) else []:
                if isinstance(leg, dict):
                    claim = (leg.get("row_id") or leg.get("source_key")
                             or leg.get("sub_entry_id") or name)
                    yield str(claim), leg
    elif isinstance(categories, (list, tuple)):
        for leg in categories:
            if isinstance(leg, dict):
                claim = (leg.get("row_id") or leg.get("source_key")
                         or leg.get("category") or "")
                yield str(claim), leg


def derive_rows(signed_finals, slips):
    """Derive per-final identity rows from source artefacts.

    Inputs: signed final mappings and the slips artefact.
    Outputs: one row per signed final, duplicates kept, each
    carrying identity fields, claiming categories, exact claim
    count, variant identities and derived covered flags.
    Failure: malformed entries derive blank identity and claim
    nothing; nothing is invented.
    """
    legs = list(_slip_legs(slips))
    rows = []
    finals = signed_finals if isinstance(
        signed_finals, (list, tuple)) else []
    for final in finals:
        final = final if isinstance(final, dict) else {}
        record = identity_record(final)
        target = identity_tuple(final)
        claiming = []
        variants = []
        seen_variants = set()
        exact_claims = 0
        fixture_covered = False
        for claim, leg in legs:
            if alias_disagreement(leg):
                # An ambiguous leg claims nothing exact and
                # covers nothing; the producer faults it by name.
                continue
            if _event_id(leg) != record["event_id"] \
                    or not record["event_id"]:
                continue
            fixture_covered = True
            if identity_tuple(leg) == target and target[1] \
                    and target[3] \
                    and target[2] != NONFINITE_SPECIFIER:
                exact_claims += 1
                if claim and claim not in claiming:
                    claiming.append(claim)
            else:
                variant = identity_record(leg)
                if variant["identity_hash"] not in seen_variants:
                    seen_variants.add(variant["identity_hash"])
                    variants.append(variant)
        row = dict(record)
        row.update({
            "claiming_categories": sorted(claiming),
            "exact_claim_count": exact_claims,
            "variant_identities": variants,
            "covered": bool(fixture_covered),
            "exact_covered": bool(exact_claims),
        })
        rows.append(row)
    return rows


def census_hash(document):
    """Hash binding rows, generation, booleans and reasons.

    Inputs: census document mapping. Output: sha256 hex.
    Failure: malformed fields hash as their recorded values,
    so any later edit to a bound field breaks the hash.
    """
    document = document if isinstance(document, dict) else {}
    return _sha({
        "rows": document.get("rows"),
        "hashes": document.get("artefact_hashes") or {},
        "generation_id": document.get("generation_id"),
        "booking_allowed": document.get("booking_allowed"),
        "canonical_promoted": document.get("canonical_promoted"),
        "withheld": document.get("withheld"),
        "withholding_reasons": document.get("withholding_reasons"),
        "duplicate_final_event_ids":
            document.get("duplicate_final_event_ids"),
        "skipped_no_bet_event_ids":
            document.get("skipped_no_bet_event_ids"),
        "skipped_buffer_event_ids":
            document.get("skipped_buffer_event_ids"),
        "skipped_no_bet_finals": document.get("skipped_no_bet_finals"),
        "skipped_buffer_finals": document.get("skipped_buffer_finals"),
        "skipped_no_bet_proof": document.get("skipped_no_bet_proof"),
    })


def _sha(value):
    """Return sha256 hex of canonical JSON for an artefact mapping."""
    blob = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _normalise_row(item):
    """One census row with identity fields, flags kept honest.

    Identity hash is recomputed from the recorded identity, so
    a supplied hash that disagrees marks the row mismatched
    instead of standing as proof.
    """
    item = item if isinstance(item, dict) else {}
    record = identity_record(item)
    event_id = record["event_id"]
    exception = item.get("exception")
    exception_code = None
    if isinstance(exception, dict):
        code = exception.get("exception_code")
        if code in CLOSED_EXCEPTIONS and \
                str(exception.get("event_id") or "") == event_id \
                and event_id:
            exception_code = code
    claiming = item.get("claiming_categories")
    claiming = sorted({str(c) for c in claiming if str(c).strip()}) \
        if isinstance(claiming, (list, tuple)) else []
    variants = item.get("variant_identities")
    variants = [identity_record(v) for v in variants
                if isinstance(v, dict)] \
        if isinstance(variants, (list, tuple)) else []
    claim_count = item.get("exact_claim_count")
    claim_count = claim_count if isinstance(claim_count, int) \
        and not isinstance(claim_count, bool) and claim_count >= 0 else 0
    row = dict(record)
    row.update({
        "claiming_categories": claiming,
        "exact_claim_count": claim_count,
        "variant_identities": variants,
        "covered": bool(item.get("covered") is True),
        "exact_covered": bool(item.get("exact_covered") is True),
        "unstamped": bool(item.get("unstamped") is True),
        "mismatched": bool(item.get("mismatched") is True),
        "synthetic_only": bool(item.get("synthetic_only") is True),
        "no_lawful_home": bool(item.get("no_lawful_home") is True),
        "exception": exception_code,
        "exception_record": exception if exception_code else None,
    })
    if item.get("exception") is not None and exception_code is None:
        row["mismatched"] = True
    for supplied, recorded in zip(
            item.get("variant_identities") or [], variants):
        if isinstance(supplied, dict) \
                and supplied.get("identity_hash") is not None \
                and supplied.get("identity_hash") \
                != recorded["identity_hash"]:
            row["mismatched"] = True
    supplied_hash = item.get("identity_hash")
    if supplied_hash is not None and supplied_hash != row["identity_hash"]:
        row["mismatched"] = True
    if not event_id:
        row["mismatched"] = True
    return row


def _duplicate_finals(rows):
    """Duplicate signed final event identifiers with counts."""
    seen = {}
    for row in rows:
        event_id = row.get("event_id") if isinstance(row, dict) else ""
        event_id = event_id.strip() if isinstance(event_id, str) else ""
        if event_id:
            seen[event_id] = seen.get(event_id, 0) + 1
    return {event_id: count for event_id, count in seen.items()
            if count > 1}


def fresh_census(final_rows, generation_id, artefact_hashes,
                 booking_allowed, canonical_promoted, now=None):
    """Build one fresh per-final coverage census.

    Inputs: final_rows per-final mappings carrying identity and
    coverage fields (see derive_rows); generation_id string;
    artefact_hashes separate named hashes; booking_allowed and
    canonical_promoted booleans; optional now epoch.
    Outputs: census document with rows, counts, hashes and flags.
    Failures: never raises; duplicate finals fault by name and
    stay in the denominator, malformed booleans become false
    and unknown exceptions become mismatched rows.
    """
    hashes = artefact_hashes if isinstance(artefact_hashes, dict) else {}
    rows = [_normalise_row(item) for item in
            final_rows if isinstance(final_rows, (list, tuple))]
    counts = _counts(rows)
    document = {
        "schema": SCHEMA,
        "generation_id": generation_id if isinstance(generation_id, str)
        else None,
        "artefact_hashes": dict(hashes),
        "generated_at": (now.isoformat()
                         if hasattr(now, "isoformat") else now),
        "booking_allowed": booking_allowed is True,
        "canonical_promoted": canonical_promoted is True,
        "rows": rows,
        "counts": counts,
        "exceptions": [r["exception"] for r in rows if r["exception"]],
        "duplicate_final_event_ids": sorted(_duplicate_finals(rows)),
        "skipped_no_bet_event_ids": [],
        "skipped_buffer_event_ids": [],
        "skipped_no_bet_finals": 0,
        "skipped_buffer_finals": 0,
        "skipped_no_bet_proof": [],
        "withheld": False,
        "faults": _faults(counts, rows),
    }
    document["withheld"] = _expected_withheld(document, counts)
    document["withholding_reasons"] = _reasons(document, counts)
    document["census_hash"] = census_hash(document)
    return document


def _counts(rows):
    """Compute all per-final counts from rows only."""
    counts = {
        "finals": len(rows),
        "covered": 0,
        "exact_covered": 0,
        "uncovered": 0,
        "unstamped": 0,
        "mismatched": 0,
        "synthetic_only": 0,
        "no_lawful_home": 0,
        "exceptions": 0,
        "duplicate_finals": sum(
            count - 1 for count in _duplicate_finals(rows).values()),
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("covered"):
            counts["covered"] += 1
        elif row.get("exception") not in CLOSED_EXCEPTIONS:
            # A valid closed exception is named, not uncovered.
            # The covered flag itself stays honest, and a made-up
            # exception string excuses nothing.
            counts["uncovered"] += 1
        if row.get("exact_covered"):
            counts["exact_covered"] += 1
        for key in ("unstamped", "mismatched", "synthetic_only",
                    "no_lawful_home"):
            if row.get(key):
                counts[key] += 1
        if row.get("exception"):
            counts["exceptions"] += 1
    return counts


def _faults(counts, rows=None):
    """Name each non-zero blocking count separately."""
    faults = []
    for key in ("uncovered", "unstamped", "mismatched", "synthetic_only",
                "no_lawful_home"):
        if counts.get(key):
            faults.append("%s=%s" % (key, counts[key]))
    for event_id, count in sorted(_duplicate_finals(rows or []).items()):
        faults.append("duplicate_signed_final:%sx%s" % (event_id, count))
    if rows is not None and not rows:
        faults.append("empty_census")
    return faults


def _row_identity_mismatches(row):
    """Internal claim consistency for one recorded row.

    Exact coverage must be backed by claiming categories, a
    positive exact claim count and a complete identity whose
    hash recomputes. A flipped flag alone therefore refuses.
    """
    out = []
    if not isinstance(row, dict):
        return ["row"]
    event_id = row.get("event_id") or ""
    for field in REQUIRED_FINAL_FIELDS:
        if field not in row:
            out.append("missing_field:%s:%s" % (field, event_id))
    if row.get("identity_hash") != identity_hash(row):
        out.append("identity_hash:%s" % event_id)
    claiming = row.get("claiming_categories")
    if not isinstance(claiming, list):
        out.append("claiming_categories:%s" % event_id)
        claiming = []
    for flag in ("covered", "exact_covered", "unstamped",
                 "mismatched", "synthetic_only", "no_lawful_home"):
        if not isinstance(row.get(flag), bool):
            out.append("%s:%s" % (flag, event_id))
    claim_count = row.get("exact_claim_count")
    claim_count = claim_count if isinstance(claim_count, int) \
        and not isinstance(claim_count, bool) else -1
    variants = row.get("variant_identities")
    if not isinstance(variants, list):
        out.append("variant_identities:%s" % event_id)
        variants = []
    if row.get("exact_covered"):
        if not claiming or claim_count < 1 \
                or not str(row.get("market") or "").strip() \
                or not str(row.get("outcome") or "").strip():
            out.append("exact_covered:%s" % event_id)
    elif claim_count != 0 or claiming:
        out.append("exact_covered:%s" % event_id)
    if not row.get("covered") and (claim_count > 0 or variants) \
            and row.get("exception") not in CLOSED_EXCEPTIONS:
        out.append("covered:%s" % event_id)
    if isinstance(event_id, str) and event_id != event_id.strip():
        out.append("event_id_padded:%s" % event_id.strip())
    if alias_disagreement(row):
        out.append("event_identity_disagreement:%s" % event_id)
    if claiming != sorted(set(claiming)) \
            or any(not isinstance(c, str) or not c.strip()
                   for c in claiming) \
            or (row.get("exact_covered")
                and claim_count < len(claiming)):
        out.append("claiming_categories:%s" % event_id)
    # Variant-only coverage is synthetic-only by definition,
    # and exact coverage is never synthetic-only. Those two
    # directions are re-derived here, never trusted. A
    # synthetic flag beside no derived coverage is producer
    # judgement from the population census and stands.
    if row.get("covered") and not row.get("exact_covered") \
            and row.get("exception") not in CLOSED_EXCEPTIONS \
            and not row.get("synthetic_only"):
        out.append("synthetic_only:%s" % event_id)
    if row.get("exact_covered") and row.get("synthetic_only"):
        out.append("synthetic_only:%s" % event_id)
    variant_hashes = []
    for variant in variants:
        if not isinstance(variant, dict):
            out.append("variant_identities:%s" % event_id)
            continue
        variant_hashes.append(variant.get("identity_hash"))
        if variant.get("event_id") != event_id \
                or variant.get("identity_hash") \
                != identity_hash(variant) \
                or variant.get("identity_hash") \
                == row.get("identity_hash"):
            out.append("variant_identities:%s" % event_id)
    if len(variant_hashes) != len(set(variant_hashes)):
        out.append("variant_identities:%s" % event_id)
    # An exception code alone proves nothing. The recorded
    # exception must bind this exact identity with closed
    # reasons; D37 recomputation at build stays the proof.
    # Each closed code carries its own reason set, the same
    # split the producer and board verifier apply. Judging
    # the capacity reason against the fence set withheld
    # every lawful capacity record in replay2, 2 Jan 2027.
    if row.get("exception") in CLOSED_EXCEPTIONS:
        record = row.get("exception_record")
        ident = record.get("exact_identity") \
            if isinstance(record, dict) else None
        reasons = record.get("reasons") \
            if isinstance(record, dict) else None
        if row.get("exception") == \
                "signed_final_lottery_capacity_exception":
            reasons_ok = bool(
                isinstance(record, dict)
                and reasons == ["lottery_capacity_full_sole_exact"]
                and record.get("lottery_leg_count") == 50
                and record.get(
                    "lottery_sole_exact_leg_count") == 50)
        else:
            reasons_ok = bool(
                isinstance(reasons, list) and reasons
                and all(isinstance(reason, str)
                        for reason in reasons)
                and set(reasons) <= LOTTERY_FENCE_REASONS)
        if not isinstance(record, dict) \
                or record.get("exception_code") != row.get("exception") \
                or str(record.get("event_id") or "") != event_id \
                or not isinstance(ident, dict) \
                or identity_hash(ident) != row.get("identity_hash") \
                or not reasons_ok:
            out.append("exception_record:%s" % event_id)
    elif row.get("exception_record") is not None:
        out.append("exception_record:%s" % event_id)
    return out


def recount_census(document, signed_finals=None, slips=None):
    """Second reader recount of the fresh census.

    Inputs: census document mapping, optionally the signed
    finals source and slips artefact to re-derive rows from.
    Outputs: {"ok", "mismatches", "counts"}.
    Failures: never raises; malformed documents, forged flags
    and rows disagreeing with the source artefacts report
    named mismatches instead of recounting clean.
    """
    mismatches = []
    if not isinstance(document, dict):
        return {"ok": False, "mismatches": ["not_a_mapping"],
                "counts": {}}
    if document.get("schema") != SCHEMA:
        mismatches.append("schema")
    rows = document.get("rows")
    if not isinstance(rows, list):
        mismatches.append("rows")
        return {"ok": False, "mismatches": mismatches, "counts": {}}
    counts = _counts(rows)
    stated = document.get("counts")
    if not isinstance(stated, dict):
        mismatches.append("counts")
    else:
        for key, value in counts.items():
            stated_value = stated.get(key)
            if not isinstance(stated_value, int) \
                    or isinstance(stated_value, bool) \
                    or stated_value != value:
                mismatches.append(key)
    for row in rows:
        if isinstance(row, dict) and row.get("exception") \
                and row.get("exception") not in CLOSED_EXCEPTIONS:
            mismatches.append("exception")
            break
    for row in rows:
        mismatches.extend(_row_identity_mismatches(row))
    if signed_finals is not None or slips is not None:
        derived = derive_rows(signed_finals or [], slips or {})
        if len(derived) != len(rows):
            mismatches.append("derived_finals")
        for recorded, expected in zip(rows, derived):
            if not isinstance(recorded, dict):
                continue
            for field in ("event_id", "identity_hash",
                          "claiming_categories", "exact_claim_count",
                          "covered", "exact_covered"):
                if recorded.get(field) != expected.get(field):
                    mismatches.append("%s:%s" % (
                        field, expected.get("event_id") or ""))
            recorded_variants = {
                v.get("identity_hash") for v in
                recorded.get("variant_identities") or []
                if isinstance(v, dict)}
            expected_variants = {
                v["identity_hash"]
                for v in expected["variant_identities"]}
            if recorded_variants != expected_variants:
                mismatches.append("variant_identities:%s"
                                  % (expected.get("event_id") or ""))
    expected_hash = census_hash(document)
    if document.get("census_hash") != expected_hash:
        mismatches.append("census_hash")
    if document.get("faults") != _faults(counts, rows):
        mismatches.append("faults")
    expected_exceptions = [
        r.get("exception") for r in rows if isinstance(r, dict)
        and r.get("exception")]
    if document.get("exceptions") != expected_exceptions:
        mismatches.append("exceptions")
    if document.get("duplicate_final_event_ids") != \
            sorted(_duplicate_finals(rows)):
        mismatches.append("duplicate_final_event_ids")
    hashes = document.get("artefact_hashes")
    if not valid_artefact_hashes(hashes):
        mismatches.append("artefact_hashes")
    elif signed_finals is not None or slips is not None:
        if slips is not None \
                and hashes.get("slips") != slips_artefact_hash(slips):
            mismatches.append("artefact_hashes:slips")
        if signed_finals is not None and hashes.get("signed_finals") \
                != artefact_hash(list(signed_finals)):
            mismatches.append("artefact_hashes:signed_finals")
    row_ids = {r.get("event_id") for r in rows if isinstance(r, dict)}
    for list_key, count_key in (
            ("skipped_no_bet_event_ids", "skipped_no_bet_finals"),
            ("skipped_buffer_event_ids", "skipped_buffer_finals")):
        listed = document.get(list_key)
        if not isinstance(listed, list) \
                or any(not isinstance(x, str) or not x.strip()
                       for x in listed) \
                or len(listed) != len(set(listed)) \
                or document.get(count_key) != len(listed) \
                or row_ids.intersection(listed):
            mismatches.append(list_key)
    if document.get("withheld") is not _expected_withheld(document, counts):
        mismatches.append("withheld")
    # Stable order, duplicates named once.
    mismatches = list(dict.fromkeys(mismatches))
    return {"ok": not mismatches, "mismatches": mismatches, "counts": counts}


def _expected_withheld(document, counts):
    generation = document.get("generation_id")
    return bool(
        not isinstance(generation, str) or not generation.strip()
        or document.get("booking_allowed") is not True
        or document.get("canonical_promoted") is not True
        or counts.get("duplicate_finals")
        or not counts.get("finals")
        or any(_row_identity_mismatches(row)
               for row in document.get("rows") or [])
        or any(counts[key] for key in (
            "uncovered", "unstamped", "mismatched", "synthetic_only",
            "no_lawful_home")))


def _reasons(document, counts):
    reasons = []
    generation = document.get("generation_id")
    if not isinstance(generation, str) or not generation.strip():
        reasons.append("generation_missing")
    if document.get("booking_allowed") is not True:
        reasons.append("booking_allowed_false")
    if document.get("canonical_promoted") is not True:
        reasons.append("canonical_promoted_false")
    reasons.extend(_faults(counts, document.get("rows") or []))
    for row in document.get("rows") or []:
        for mismatch in _row_identity_mismatches(row):
            reason = "census_recount_mismatch:%s" % mismatch
            if reason not in reasons:
                reasons.append(reason)
    return reasons


def withholding_reasons(document):
    """Return every named reason this census withholds or blocks promotion.

    Inputs: census document mapping.
    Outputs: list of strings; empty only when lawful and recounted.
    Failures: never raises; malformed documents return a block reason.
    """
    check = recount_census(document)
    if not check["ok"]:
        return ["census_recount_mismatch:%s" % m
                for m in check["mismatches"]]
    reasons = _reasons(document, check["counts"])
    recorded = document.get("withholding_reasons")
    if isinstance(recorded, list):
        for reason in recorded:
            if isinstance(reason, str) and reason \
                    and reason not in reasons:
                reasons.append(reason)
    return reasons



def _capacity_exception_recomputes(record, leg, verdict):
    """True only for a proven Lottery capacity exception.

    Gen1217 replay, 2 Jan 2027: the record must carry the
    capacity proof, fifty Lottery legs and fifty sole exact,
    the exact reason, and recompute through leg_parity from
    the canonical leg. The slips level proof stands in the
    fresh census gate, which recounts the ticket itself.
    """
    if record.get("exception_code") != \
            "signed_final_lottery_capacity_exception":
        return False
    if record.get("reasons") != [
            "lottery_capacity_full_sole_exact"]:
        return False
    if record.get("lottery_leg_count") != 50 \
            or record.get("lottery_sole_exact_leg_count") != 50:
        return False
    import leg_parity
    recomputed = leg_parity \
        .signed_final_lottery_capacity_exception(
            leg, verdict, lottery_leg_count=50,
            lottery_sole_exact_leg_count=50)
    return recomputed is not None


def _d37_recomputes(row, final, applied=None):
    """True only when the D37 fence recomputes from the final.

    Inputs: census row with exception record, fixture final,
    and the hash bound applied verdict row when the gate
    holds one. Output: bool. Failure: missing odds,
    probability or lower-bound value, or reasons that do not
    recompute exactly through leg_parity, returns False.

    With an applied row the probe mirrors the producer and
    board verifier probe exactly, 2 Jan 2027: the applied
    hybrid row carries stale confidence and lower bound
    claims beside the signed final, and exact_final_leg
    restamps from those claims, so a clean synthetic probe
    recomputed two fence reasons where the producer lawfully
    recorded three and the gate withheld on
    exception_unproven. One probe everywhere, exact reason
    set equality, closed code and exact identity still
    required, so a forged exception still refuses.
    """
    record = row.get("exception_record") \
        if isinstance(row, dict) else None
    if not isinstance(record, dict) or not isinstance(final, dict):
        return False
    odds = final.get("odds")
    probability = final.get("probability")
    lb_ev = final.get("lower_bound_ev")
    if lb_ev is None:
        lb_ev = final.get("lb_ev")
    if not isinstance(odds, (int, float)) or isinstance(odds, bool) \
            or not isinstance(probability, (int, float)) \
            or isinstance(probability, bool) \
            or not isinstance(lb_ev, (int, float)) \
            or isinstance(lb_ev, bool) \
            or not all(math.isfinite(float(v))
                       for v in (odds, probability, lb_ev)) \
            or odds <= 1.0 or not 0.0 <= probability <= 1.0:
        return False
    fence_inputs = {key: final[key] for key in (
        "lb_basis", "p_push", "p_push_pct", "thin_data",
        "lb_chance", "lb_sd") if key in final}
    if isinstance(applied, dict):
        # Mirror the producer probe: start from the applied
        # row, force the signed identity from the final,
        # refuse a stamp that disagrees with the final, then
        # judge the canonical builder leg.
        if record.get("exception_code") not in CLOSED_EXCEPTIONS:
            return False
        event_id = str(row.get("event_id") or "")
        probe_event = str(applied.get("eventId")
                          or applied.get("event_id") or "").strip()
        if not event_id or (probe_event
                            and probe_event != event_id):
            return False
        signed = {
            "eventId": event_id,
            "market": final.get("market") or row.get("market"),
            "specifier": final.get("specifier")
            if final.get("specifier") is not None
            else row.get("specifier") or "",
            "outcome": final.get("outcome") or row.get("outcome"),
        }
        if not str(signed["market"] or "").strip() \
                or not str(signed["outcome"] or "").strip():
            return False
        ident = record.get("exact_identity")
        if isinstance(ident, dict) and ident:
            recorded = (
                str(ident.get("event_id")
                    or ident.get("eventId") or ""),
                str(ident.get("market") or ""),
                str(ident.get("specifier") or ""),
                str(ident.get("outcome") or ""))
            if recorded != (event_id, str(signed["market"]),
                            str(signed["specifier"] or ""),
                            str(signed["outcome"])):
                return False
        verdict = dict(applied)
        verdict.update(signed)
        arbiter = verdict.get("arbiter") \
            if isinstance(verdict.get("arbiter"), dict) else {}
        stamp = arbiter.get("final_pick") \
            if isinstance(arbiter.get("final_pick"), dict) else {}
        try:
            import leg_parity
            if stamp and leg_parity.final_stamp_disagrees(
                    stamp, final):
                return False
            if not stamp:
                stamp = dict(final, event_id=event_id)
            verdict["arbiter"] = dict(arbiter, final_pick=stamp)
            verdict["arbiter_final"] = True
            leg = leg_parity.exact_final_leg(verdict)
            if record.get("exception_code") == \
                    "signed_final_lottery_capacity_exception":
                return _capacity_exception_recomputes(
                    record, leg, verdict)
            recomputed = \
                leg_parity.signed_final_lottery_fence_exception(
                    leg, verdict)
        except Exception:  # noqa: BLE001 - fail closed
            return False
        return bool(recomputed
                    and set(recomputed.get("reasons") or [])
                    == set(record.get("reasons") or []))
    verdict = {
        "eventId": row.get("event_id"),
        "market": final.get("market") or row.get("market"),
        "specifier": final.get("specifier")
        if final.get("specifier") is not None
        else row.get("specifier") or "",
        "outcome": final.get("outcome") or row.get("outcome"),
        "odds": odds,
        "confidence": probability * 100.0,
        "lb_ev": lb_ev,
        "lower_bound_ev": lb_ev,
        **fence_inputs,
        "arbiter_final": True,
        "arbiter": {"final_pick": {
            "event_id": row.get("event_id"),
            "market": final.get("market") or row.get("market"),
            "specifier": final.get("specifier")
            if final.get("specifier") is not None
            else row.get("specifier") or "",
            "outcome": final.get("outcome") or row.get("outcome"),
            "probability": probability,
            "odds": odds,
            "lower_bound_ev": lb_ev,
            **fence_inputs,
        }},
    }
    try:
        import leg_parity
        leg = leg_parity.exact_final_leg(verdict)
        if record.get("exception_code") == \
                "signed_final_lottery_capacity_exception":
            return _capacity_exception_recomputes(
                record, leg, verdict)
        recomputed = leg_parity.signed_final_lottery_fence_exception(
            leg, verdict)
    except Exception:  # noqa: BLE001 - fail closed
        return False
    return bool(recomputed
                and set(recomputed.get("reasons") or [])
                == set(record.get("reasons") or []))


def fresh_census_result_reasons(result,
                                require_result_generation=True):
    """Named reasons for the fresh census slot on a result mapping.

    Absent key -> arbiter_fresh_census_missing; None ->
    arbiter_fresh_census_null; non-dictionary ->
    arbiter_fresh_census_invalid_type; dictionary ->
    withholding_reasons(document). Never raises; malformed input
    defaults to denying by name.
    """
    if not isinstance(result, dict) \
            or "arbiter_fresh_census" not in result:
        return ["arbiter_fresh_census_missing"]
    census = result.get("arbiter_fresh_census")
    if census is None:
        return ["arbiter_fresh_census_null"]
    if not isinstance(census, dict):
        return ["arbiter_fresh_census_invalid_type"]
    try:
        reasons = withholding_reasons(census)
    except Exception:
        return ["census_recount_mismatch:malformed"]
    # Gate re-derivation: the booking, release and promotion
    # records carry the signed finals and slips artefacts
    # beside the census. The census must agree with those
    # artefacts row by row, the denominator must reconcile
    # rows plus proven skips against every fixture final, and
    # a D37 exception must recompute from the final itself.
    # A consistent forgery of rows, counts and hash therefore
    # refuses at the gate. Absent source artefacts beside a
    # non-empty census fail closed by name.
    def add(reason):
        if reason not in reasons:
            reasons.append(reason)
    fixtures = result.get("fixtures")
    all_finals = []
    finals_by_id = {}
    if isinstance(fixtures, list):
        for fixture in fixtures:
            if not isinstance(fixture, dict):
                continue
            final = fixture.get("final_pick")
            if not isinstance(final, dict):
                continue
            for source in (fixture, final):
                disagreement = alias_disagreement(source)
                if disagreement:
                    add(disagreement)
            fixture_id = str(fixture.get("event_id")
                             or fixture.get("eventId") or "").strip()
            final_id = str(final.get("event_id")
                           or final.get("eventId") or "").strip()
            if fixture_id and final_id and fixture_id != final_id:
                add("event_identity_disagreement:%s,%s"
                    % (fixture_id, final_id))
            event_id = fixture_id or final_id
            if event_id:
                all_finals.append(dict(final, event_id=event_id))
                finals_by_id.setdefault(event_id, final)
    rows = census.get("rows") if isinstance(
        census.get("rows"), list) else []
    skipped_no_bet = census.get("skipped_no_bet_event_ids") or []
    skipped_buffer = census.get("skipped_buffer_event_ids") or []
    if rows and not all_finals:
        add("census_source_missing")
    if all_finals:
        if len(rows) + len(skipped_no_bet) + len(skipped_buffer) \
                != len(all_finals):
            add("census_denominator_mismatch")
        final_ids = [f["event_id"] for f in all_finals]
        for event_id in list(skipped_no_bet) + list(skipped_buffer):
            if event_id not in final_ids:
                add("skipped_exclusion_unproven:%s" % event_id)
        # Buffer skips prove against the record buffer proof.
        buffer_proof = set()
        for key in ("buffer_excluded_event_ids",):
            value = result.get(key)
            if isinstance(value, list):
                buffer_proof.update(str(x) for x in value)
        entries = result.get("buffer_exclusions")
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and entry.get("event_id"):
                    buffer_proof.add(str(entry["event_id"]))
        reconciliation = result.get("reconciliation")
        if isinstance(reconciliation, dict):
            value = reconciliation.get("buffer_excluded_event_ids")
            if isinstance(value, list):
                buffer_proof.update(str(x) for x in value)
        for event_id in skipped_buffer:
            if event_id not in buffer_proof:
                add("skipped_exclusion_unproven:%s" % event_id)
        # No bet skips prove against a source outside the
        # census: the applied verdicts travelling in the
        # record, hash bound below, or the reconciliation
        # choice to selection exclusions beside the signed
        # selection list. The census self proof never stands
        # alone, and removing the verdicts source fails
        # closed instead of selecting a weaker proof.
        applied = None
        for key in ("applied", "verdicts", "applied_verdicts"):
            if isinstance(result.get(key), list):
                applied = result[key]
                break
        if rows and applied is None:
            add("census_source_missing")
        verdicts = {}
        if applied is not None:
            seen_applied = set()
            for row in applied:
                if not isinstance(row, dict):
                    continue
                disagreement = alias_disagreement(row)
                if disagreement:
                    add(disagreement)
                applied_id = _event_id(row)
                if applied_id in seen_applied:
                    add("duplicate_applied_row:%s" % applied_id)
                seen_applied.add(applied_id)
                verdicts.setdefault(applied_id, row)
            hashes = census.get("artefact_hashes") or {}
            if hashes.get("verdicts") != artefact_hash(applied):
                add("census_recount_mismatch:artefact_hashes:verdicts")
        reconciliation = result.get("reconciliation")
        reconciliation = reconciliation \
            if isinstance(reconciliation, dict) else {}
        exclusions = {}
        for entry in reconciliation.get(
                "choice_to_selection_exclusions") or []:
            if isinstance(entry, dict) and entry.get("event_id"):
                exclusions[str(entry["event_id"])] = str(
                    entry.get("reason") or "")
        signed_ids = {str(x) for x in reconciliation.get(
            "signed_selection_event_ids") or []}
        for event_id in skipped_no_bet:
            applied_row = verdicts.get(event_id)
            if applied_row is not None:
                if applied_row.get("verdict") != "NO_BET":
                    add("skipped_exclusion_unproven:%s" % event_id)
            elif event_id in signed_ids \
                    or "No bet" not in exclusions.get(event_id, ""):
                add("skipped_exclusion_unproven:%s" % event_id)
        skipped = set(skipped_no_bet) | set(skipped_buffer)
        finals = [f for f in all_finals
                  if f["event_id"] not in skipped]
        slips = result.get("repository_slips")
        if not isinstance(slips, dict) \
                or not isinstance(slips.get("categories"), dict):
            add("census_source_missing")
        else:
            for _claim, leg in _slip_legs(slips):
                disagreement = alias_disagreement(leg)
                if disagreement:
                    add(disagreement)
            check = recount_census(census, signed_finals=finals,
                                   slips=slips)
            for mismatch in check["mismatches"]:
                add("census_recount_mismatch:%s" % mismatch)
            # Producer judgement flags rederive from the record
            # sources, never stand self attested at the gate.
            population = reconciliation.get("category_population")
            population = population \
                if isinstance(population, dict) else {}
            synthetic_ids = {str(x) for x in population.get(
                "synthetic_only_event_ids") or []}
            derived = derive_rows(finals, slips)
            for row, expected, final in zip(rows, derived, finals):
                if not isinstance(row, dict):
                    continue
                event_id = row.get("event_id")
                signed_fields = (
                    isinstance(final.get("chosen_engine"), str)
                    and bool(final["chosen_engine"].strip())
                    and isinstance(final.get("market"), str)
                    and bool(final["market"].strip())
                    and isinstance(final.get("outcome"), str)
                    and bool(final["outcome"].strip())
                    and isinstance(final.get("odds"), (int, float))
                    and not isinstance(final.get("odds"), bool))
                valid_exception = row.get("exception") \
                    in CLOSED_EXCEPTIONS
                synthetic = bool(
                    event_id in synthetic_ids
                    or (expected["covered"]
                        and not expected["exact_covered"]
                        and not valid_exception))
                if valid_exception:
                    synthetic = False
                exclusion = str((verdicts.get(event_id) or {}).get(
                    "exclusion_reason") or "").lower()
                expected_flags = {
                    "unstamped": not signed_fields,
                    "mismatched": bool(
                        finals_by_id.get(event_id) is not None
                        and str(finals_by_id[event_id].get(
                            "event_id")
                            or finals_by_id[event_id].get(
                                "eventId") or "").strip()
                        not in ("", event_id)),
                    "synthetic_only": synthetic,
                    "no_lawful_home": bool(
                        not expected["covered"] and any(
                            marker in exclusion for marker in (
                                "market gone", "kickoff", "buffer",
                                "no lawful home", "kicked off"))),
                }
                for flag, expected_value in expected_flags.items():
                    if row.get(flag) is not expected_value:
                        add("census_recount_mismatch:%s:%s"
                            % (flag, event_id))
        # D37 exception rows recompute from the final itself.
        for row in rows:
            if not isinstance(row, dict) \
                    or row.get("exception") not in CLOSED_EXCEPTIONS:
                continue
            final = finals_by_id.get(row.get("event_id")) or {}
            if not _d37_recomputes(
                    row, final,
                    applied=verdicts.get(row.get("event_id"))):
                add("exception_unproven:%s" % row.get("event_id"))
        # Lottery capacity exceptions prove against the ticket
        # itself: fifty legs, every leg stamped exact final
        # identity matching itself, backed by a signed final
        # identity from the finals source, each signed final
        # counted once, and appearing nowhere else. A leg that
        # stamps its own identity with no signed final behind
        # it proves nothing.
        if any(isinstance(row, dict) and row.get("exception")
               == "signed_final_lottery_capacity_exception"
               for row in rows):
            slips_doc = result.get("repository_slips")
            categories = slips_doc.get("categories") \
                if isinstance(slips_doc, dict) else None
            lottery_legs = []
            appearances = {}
            if isinstance(categories, dict):
                for cat_name, info in categories.items():
                    info = info if isinstance(info, dict) else {}
                    # Singles Basket sub-entries and alias legs
                    # are exact coverage homes too: a seated
                    # Lottery leg carried there is not sole
                    # exact, lane C recount proof 2 Jan 2027.
                    category_legs = list(info.get("legs") or [])
                    for single in info.get("singles") or []:
                        if isinstance(single, dict):
                            category_legs.extend(
                                single.get("legs") or [])
                    for aliased in info.get("aliased_legs") or []:
                        if isinstance(aliased, dict) and isinstance(
                                aliased.get("leg"), dict):
                            category_legs.append(aliased["leg"])
                    seated_count = len(info.get("legs") or [])
                    for index, leg in enumerate(category_legs):
                        if not isinstance(leg, dict):
                            continue
                        key = identity_tuple(leg)
                        appearances.setdefault(key, []).append(
                            cat_name)
                        if cat_name == "lottery_ticket" \
                                and index < seated_count:
                            lottery_legs.append(leg)
            signed_final_identities = {
                identity_tuple(final) for final in finals}
            sole = 0
            counted = set()
            for leg in lottery_legs:
                ident = leg.get("exact_final_identity")
                leg_key = identity_tuple(leg)
                if isinstance(ident, dict) \
                        and identity_tuple(ident) == leg_key \
                        and leg_key in signed_final_identities \
                        and leg_key not in counted \
                        and len(appearances.get(
                            leg_key) or []) == 1:
                    counted.add(leg_key)
                    sole += 1
            if (len(lottery_legs), sole) != (50, 50):
                for row in rows:
                    if isinstance(row, dict) and row.get(
                            "exception") == \
                            "signed_final_lottery_capacity_exception":
                        add("exception_unproven:%s"
                            % row.get("event_id"))
    census_generation = census.get("generation_id")
    if not isinstance(census_generation, str) \
            or not census_generation.strip():
        if not any(str(r).startswith("generation_missing")
                   for r in reasons):
            reasons.append("generation_missing")
    result_generation = result.get("generation_id")
    if require_result_generation and (
            not isinstance(result_generation, str)
            or not result_generation.strip()):
        if not any(str(r).startswith("generation_missing")
                   for r in reasons):
            reasons.append("generation_missing")
    if isinstance(result_generation, str) \
            and result_generation.strip() \
            and census_generation != result_generation.strip():
        reasons.append(
            "generation_mismatch:%s,%s"
            % (census_generation, result_generation.strip()))
    return reasons
