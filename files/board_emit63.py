"""Exactly 63 ordered board rows, one primary state each.

Peter, 1 Jan 2027: all slips emit today as built when the punter
report board goes out. Featured 12 first, then Oracle native 25,
core 13, optional 8 and Best 40 five. A row that cannot run is a
named exception with its reason printed, never a silent absence
and never padded. Feeling Lucky is WhatsApp only and never a row.
Code and link print only after exact reload. Identical non-empty
sets alias the earliest claim with one shared code and zero extra
booking calls. Empty rows never alias.
"""
import hashlib
import json
import re
from copy import deepcopy

STATES = ("claim", "alias", "lawful_empty", "named_exception")

_FEATURED = [
    ("single_pick", "Single Pick (Anchor)"),
    ("singles_basket", "Singles Basket"),
    ("3_odds", "3 Odds (Priority)"),
    ("double_pick", "Double Pick"),
    ("steady_5", "Steady 5"),
    ("consensus_8", "Consensus 8"),
    ("value_six", "Value Six (EV+)"),
    ("goal_rush", "Goal Rush"),
    ("xg_edge_6", "xG Edge 6"),
    ("halves_tempo_6", "Halves & Tempo 6"),
    ("lottery_ticket", "Lottery Ticket (Priority)"),
    ("signed_final_4", "Signed Final 4"),
]
# Exact keys and display names from oracle_native_slips.DISPLAY,
# the registry other modules import. Order is board order.
_NATIVE = [
    ("STATS_BEST", "Stats Best 40"),
    ("STATS_BEST_TOP5", "Stats Best 40 (Top 5)"),
    ("STATS_BEST_TOP10", "Stats Best 40 (Top 10)"),
    ("STATS_GOALS", "Stats: Goals"),
    ("STATS_BTTS", "Both teams to score (BTTS)"),
    ("STATS_TEAM_GOALS", "Stats: Team goals"),
    ("STATS_RESULT_HANDICAP", "Stats: Result & handicap"),
    ("STATS_HALVES", "Stats: Halves"),
    ("STATS_CORRECT_SCORE", "Stats: Correct score"),
    ("STATS_CORNERS", "Stats: Corners"),
    ("STATS_CARDS", "Stats: Cards"),
    ("STATS_SHOTS", "Stats: Shots"),
    ("STATS_FOULS", "Stats: Fouls"),
    ("STATS_OFFSIDES", "Stats: Offsides"),
    ("STATS_PLAYER_SHOTS", "Stats: Player shots"),
    ("LADDER_OVER15", "Ladder: Over 1.5 goals"),
    ("LADDER_OVER25", "Ladder: Over 2.5 goals"),
    ("LADDER_WEH", "Ladder: Either team to win a half"),
    ("STATS_TOP20", "Top 20"),
    ("STATS_ODDS100", "100 odds target"),
    ("STATS_ODDS1000", "1,000 odds target"),
    ("MORNING_KO", "Morning kickoffs"),
    ("EVENING_KO", "Evening kickoffs"),
    ("NONSENIOR", "Women's, youth & reserve"),
    ("TOP39_PRICE_ONLY", "Top best 40 (price only)"),
]
_CORE = [
    ("three_odds", "3 odds"), ("lottery_ticket", "Lottery ticket"),
    ("steady_2", "Double Pick"), ("steady_5", "Steady 5"),
    ("bold_10", "Bold 10"), ("bold_20", "Bold 20"),
    ("long_50", "Long 50"), ("long_100", "Long 100+"),
    ("goal_rush", "Goal Rush"), ("corners_10", "Corners Rush 10"),
    ("banker_treble", "Banker Treble"),
    ("single_pick", "Single Pick"),
    ("singles_basket", "Singles Basket"),
]
_OPTIONAL = [
    ("three_odds_enhanced", "3.0 Odds Enhanced"),
    ("halves_10", "Halves 10"), ("value_picks", "Value Picks"),
    ("clean_sheet", "Clean Sheet"), ("ev_plus_six", "EV+ Six"),
    ("xg_10", "xG 10"), ("nonsenior", "NONSENIOR"),
    ("overnight", "Overnight"),
]
_BEST40 = [
    ("oracle_best_40", "Oracle only Best 40"),
    ("goat_best_40", "GOAT only Best 40"),
    ("oracle_goat_best_40", "Oracle and GOAT Best 40"),
    ("agreement_best_40", "Oracle and GOAT Agreement 40"),
    ("arbiter_best_40", "Arbiter Best 40"),
]


def _registry():
    rows = []
    for section, items in (("featured12", _FEATURED),
                           ("oracle_native", _NATIVE),
                           ("core", _CORE), ("optional", _OPTIONAL),
                           ("best_40", _BEST40)):
        for slot, (key, display) in enumerate(items, 1):
            row_id = ("featured12_" + key if section == "featured12"
                      else key)
            rows.append({
                "position": len(rows) + 1, "row_id": row_id,
                "section": section,
                "slot": slot if section == "featured12" else None,
                "source_key": key, "display": display})
    assert len(rows) == 63
    assert len({r["row_id"] for r in rows}) == 63
    return tuple(rows)


REGISTRY = _registry()


def leg_identity(leg):
    """Exact booking identity, never a market id alone."""
    if not isinstance(leg, dict):
        return None
    event = leg.get("eventId") or leg.get("event_id")
    market = leg.get("market")
    outcome = leg.get("outcome")
    if not event or not market or not outcome:
        return None
    specifier = leg.get("specifier")
    return (str(event), str(market),
            "" if specifier is None else str(specifier),
            str(outcome))


def _index(slips):
    """Index slips by exact source key. Case stays exact, so
    native NONSENIOR and optional nonsenior never collide."""
    out = {}
    if isinstance(slips, dict):
        items = slips.items()
    else:
        items = ((s.get("key") or s.get("category") or
                  s.get("source_key"), s)
                 for s in (slips or []) if isinstance(s, dict))
    for key, slip in items:
        if key and isinstance(slip, dict):
            prior = out.get(str(key))
            if prior is None or (not prior.get("legs")
                                 and slip.get("legs")):
                out[str(key)] = slip
    return out


def _reason(slip, default):
    for field in ("empty_reason", "shortfall_reason", "shortfall",
                  "reason", "note"):
        value = (slip or {}).get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()[:500]
    notes = (slip or {}).get("notes")
    if isinstance(notes, list):
        text = "; ".join(str(n) for n in notes if n)
        if text:
            return text[:500]
    return default


def _exception_reason(reg, slip):
    if reg["row_id"] == "featured12_signed_final_4":
        return ("slot12_pending_category: Signed Final 4 not "
                "built yet, zero legs, never padded")
    if reg["source_key"] == "STATS_PLAYER_SHOTS":
        return ("player_shots_census_only: named exception now, "
                "model after board proof")
    if reg["section"] == "oracle_native":
        return ("native_not_wired: Oracle native family wiring "
                "pending, row emitted as named exception")
    if reg["section"] == "featured12":
        return ("featured_builder_absent: no Featured slip "
                "supplied for this row")
    return "adopted_row_missing: builder emitted no slip for this row"


def _is_exception_slip(slip):
    status = str((slip or {}).get("status") or "").lower()
    return bool((slip or {}).get("named_exception")
                or (slip or {}).get("census_only")
                or (slip or {}).get("print_only")
                or status in ("named_exception", "print_only",
                              "census_only", "exception"))


def _native_state_guard(reg, slip):
    """Honour the native state label beside its legs.

    Security review, 2 Jan 2027: the emit judged legs, not
    labels, so a native slip labelled lawful empty, held,
    mapped or blank while carrying a banned leg emitted as
    a claim and counted exact coverage. Only a bookable or
    alias native slip may claim. A lawful empty label emits
    lawful empty with its legs dropped. Any other label
    with legs is a named exception. A slip with no state
    field at all keeps the older legs-only behaviour, so
    callers that never stamped a state are unchanged.
    """
    if reg["section"] != "oracle_native" or not slip:
        return slip
    # Most restrictive label wins, 2 Jan 2027 security
    # review: state bookable beside primary_state lawful
    # empty or named exception, or beside census_only,
    # print_only or a held status, must not claim. This
    # mirrors oracle_native_slips.restrictive_native_state;
    # the emit stays a standalone module, so the small
    # rule is stated here rather than imported.
    labels = []
    for field in ("state", "primary_state"):
        if field in slip:
            value = slip.get(field)
            labels.append(
                value if isinstance(value, str) else "")
    status = slip.get("status")
    status = status.strip().lower() \
        if isinstance(status, str) else ""
    exception_flag = bool(
        slip.get("named_exception")
        or slip.get("census_only")
        or slip.get("print_only")
        or status in ("named_exception", "print_only",
                      "census_only", "exception")
        or ("chance_provenance" in slip and slip.get(
            "chance_provenance") != (
                "native stats story chance from imported "
                "hfpts_stats_story.analyse_fixture via "
                "oracle_adapter; not mapped Arbiter "
                "confidence"))
        or ((slip.get("booking_eligible") is False
             or (type(slip.get("booking_eligible"))
                 in (int, float)
                 and slip.get("booking_eligible") == 0)
             or (type(slip.get("booking_eligible")) is str
                 and slip.get("booking_eligible")
                 .strip().lower() in ("false", "no", "0")))
            and any(label in ("bookable", "claim")
                    for label in labels)
            and "alias" not in labels))
    if not labels and not exception_flag \
            and status not in ("held", "mapped"):
        # A genuine native entry always carries a state,
        # 2 Jan 2027 security review: an unlabelled native
        # slip fails closed as a named exception instead
        # of claiming on legs alone.
        guarded = dict(slip)
        guarded["legs"] = []
        guarded["named_exception"] = True
        if not guarded.get("reason") \
                and not guarded.get("empty_reason"):
            guarded["reason"] = (
                "native_state_missing: native entry carries "
                "no state label, row held as named "
                "exception")
        return guarded
    if exception_flag or "named_exception" in labels:
        state = "named_exception"
    elif "lawful_empty" in labels \
            or status == "lawful_empty":
        state = "lawful_empty"
    else:
        state = next(
            (label for label in labels
             if label not in ("bookable", "alias", "claim")),
            status if status in ("held", "mapped")
            else "alias" if "alias" in labels
            else "bookable")
    if state in ("bookable", "alias", "claim"):
        return slip
    guarded = dict(slip)
    guarded["legs"] = []
    if state != "lawful_empty":
        guarded["named_exception"] = True
        if not guarded.get("reason") \
                and not guarded.get("empty_reason"):
            guarded["reason"] = (
                "native_state_not_claimable: state %r may "
                "not claim legs, row held as named "
                "exception" % (state or "blank"))
    return guarded


def _subentries(reg, slip, booking, claims):
    raw = (slip or {}).get("singles") or (slip or {}).get(
        "subentries") or []
    if not isinstance(raw, list):
        raw = []
    out = []
    for index, sub in enumerate(raw):
        if not isinstance(sub, dict):
            continue
        legs = sub.get("legs") or []
        sub_id = "%s#%d" % (reg["row_id"], index)
        entry = {"subentry_id": sub_id, "index": index,
                 "legs": deepcopy(legs), "leg_count": len(legs),
                 "state": "lawful_empty", "alias_of": None,
                 "code": None, "link": None,
                 "booking_outcome": None,
                 "reason": _reason(sub, "qualified nothing")}
        identities = [leg_identity(leg) for leg in legs]
        if legs and (None in identities
                     or len(set(identities)) != len(identities)):
            entry["state"] = "named_exception"
            entry["reason"] = ("duplicate_leg_identity: sub-entry "
                               "legs do not key exactly")
            entry["legs"] = []
            entry["leg_count"] = 0
        elif legs:
            key = tuple(sorted(identities))
            if key in claims:
                entry["state"] = "alias"
                entry["alias_of"] = claims[key]
                entry["reason"] = None
            else:
                entry["state"] = "claim"
                entry["reason"] = None
                claims[key] = sub_id
                _apply_booking(entry, sub_id, booking, identities)
        out.append(entry)
    # Alias sub-entry codes resolve after the full emit, only
    # from the claim entry itself, never from a raw booking
    # record. That keeps the bound exact reload check the only
    # door a code can enter through.
    return out


_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _apply_booking(entry, entry_id, booking, identities=()):
    """Expose code and link only on a bound exact reload.

    The record must carry the exact leg identity set it booked,
    a plain code and an https link. A caller assertion alone
    never exposes a code.
    """
    record = (booking or {}).get(entry_id) \
        if isinstance(booking, dict) else None
    if not isinstance(record, dict) or not record.get("code"):
        entry["booking_outcome"] = "not_booked"
        return
    bound = record.get("leg_identity_set")
    if bound is None and isinstance(record.get("legs"), list):
        bound = [leg_identity(leg) for leg in record["legs"]]
    try:
        bound_set = {tuple(str(part) for part in item)
                     for item in bound or []}
    except TypeError:
        bound_set = set()
    link = record.get("link")
    if (record.get("reload_exact") is not True
            or bound_set != {tuple(item) for item in identities}
            or not _CODE_RE.fullmatch(str(record["code"]))
            or (link is not None and not re.fullmatch(
                r"https://[A-Za-z0-9._~:/?#@!$&*+,;=%-]+",
                str(link)))):
        entry["booking_outcome"] = "reload_failed"
        return
    entry["code"] = record["code"]
    entry["link"] = link
    entry["booking_outcome"] = "booked_exact_reload"


def emit_board(featured_slips=None, native_slips=None,
               adopted_slips=None, booking=None, board_date=None,
               generation_id=None, settled_head=None, hashes=None):
    """Emit exactly 63 ordered rows with one primary state each.

    Inputs are slip lists or key-to-slip maps from the builders.
    Missing rows emit as named exceptions, never absences.
    Booking records key by row_id, or row_id#index for basket
    sub-entries, and expose code and link only on exact reload.
    """
    featured = _index(featured_slips)
    # Live code before pull request 1305 still carries Feeling
    # Lucky in slot 12. It converts to the slot 12 named
    # exception here, legs and code dropped, never a board row.
    featured.pop("feeling_lucky_whatsapp", None)
    featured.pop("feeling_lucky", None)
    native = _index(native_slips)
    adopted = _index(adopted_slips)
    sources = {"featured12": featured, "oracle_native": native,
               "core": adopted, "optional": adopted,
               "best_40": adopted}
    rows, claims = [], {}
    for reg in REGISTRY:
        slip = _native_state_guard(
            reg, sources[reg["section"]].get(reg["source_key"]))
        row = dict(reg)
        row.update({"state": None, "alias_of": None, "code": None,
                    "link": None, "booking_outcome": None,
                    "reason": None, "legs": [], "leg_count": 0,
                    "leg_identity_set": [], "subentries": []})
        if slip is None or _is_exception_slip(slip) or (
                reg["source_key"] == "STATS_PLAYER_SHOTS") or (
                reg["row_id"] == "featured12_signed_final_4"
                and not (slip or {}).get("legs")):
            row["state"] = "named_exception"
            row["reason"] = _reason(slip, _exception_reason(reg, slip)) \
                if slip and _is_exception_slip(slip) else \
                _exception_reason(reg, slip)
            rows.append(row)
            continue
        legs = slip.get("legs") or []
        identities = [leg_identity(leg) for leg in legs]
        if legs and (None in identities
                     or len(set(identities)) != len(identities)):
            row["state"] = "named_exception"
            row["reason"] = ("duplicate_leg_identity: legs do not "
                             "key exactly by event, market, "
                             "specifier and outcome")
            rows.append(row)
            continue
        row["legs"] = deepcopy(legs)
        row["leg_count"] = len(legs)
        row["leg_identity_set"] = sorted(
            list(item) for item in identities)
        prior_claim = claims.get(tuple(sorted(identities)))
        if reg["source_key"] == "singles_basket" and legs:
            supplied = slip.get("singles") or slip.get(
                "subentries")
            covered = []
            per_leg = isinstance(supplied, list) and len(
                supplied) == len(legs)
            if isinstance(supplied, list):
                for sub in supplied:
                    sub_legs = sub.get("legs") if isinstance(
                        sub, dict) else None
                    if not isinstance(sub_legs, list) or len(
                            sub_legs) != 1:
                        per_leg = False
                        continue
                    covered.append(leg_identity(sub_legs[0]))
            if not per_leg or None in covered or sorted(
                    covered) != sorted(identities):
                # Hostile, partial or absent singles never mint
                # one aggregate basket code and never drop a
                # leg silently. Each leg is its own sub-entry,
                # which is how both baskets book.
                slip = dict(slip, singles=[{"legs": [leg]}
                                           for leg in legs])
        row["subentries"] = _subentries(reg, slip, booking, claims) \
            if legs and reg["source_key"] == "singles_basket" \
            else []
        if not legs:
            row["state"] = "lawful_empty"
            row["reason"] = _reason(
                slip, "qualified nothing, never padded")
        else:
            key = tuple(sorted(identities))
            # Basket rows book per sub-entry, so the row set
            # itself never claims or aliases a single code.
            if row["subentries"] and prior_claim:
                row["state"] = "alias"
                row["alias_of"] = prior_claim
                row["booking_outcome"] = "alias_basket_aggregate"
            elif row["subentries"]:
                row["state"] = "claim"
                row["booking_outcome"] = "basket_subentries"
                claims.setdefault(key, reg["row_id"])
            elif key in claims:
                row["state"] = "alias"
                row["alias_of"] = claims[key]
            else:
                row["state"] = "claim"
                claims[key] = reg["row_id"]
                _apply_booking(row, reg["row_id"], booking, identities)
        rows.append(row)
    by_id = {r["row_id"]: r for r in rows}
    sub_by_id = {s["subentry_id"]: s for r in rows
                 for s in r["subentries"]}
    for row in rows:
        if row["state"] == "alias":
            target = by_id.get(row["alias_of"]) \
                or sub_by_id.get(row["alias_of"]) or {}
            row["code"] = target.get("code")
            row["link"] = target.get("link")
            row["booking_outcome"] = target.get("booking_outcome")
            if target.get("subentries") and not row.get(
                    "subentries"):
                row["booking_outcome"] = "alias_basket_aggregate"
        for sub in row["subentries"]:
            if sub["state"] == "alias":
                target = by_id.get(sub["alias_of"]) \
                    or sub_by_id.get(sub["alias_of"]) or {}
                sub["code"] = target.get("code")
                sub["link"] = target.get("link")
                sub["booking_outcome"] = target.get(
                    "booking_outcome")
    codes = [{"position": r["position"], "row_id": r["row_id"],
              "section": r["section"], "source_key": r["source_key"],
              "display": r["display"], "state": r["state"],
              "alias_of": r["alias_of"], "code": r["code"],
              "link": r["link"], "reason": r["reason"],
              "leg_count": r["leg_count"],
              "subentries": [{"subentry_id": s["subentry_id"],
                              "state": s["state"],
                              "alias_of": s["alias_of"],
                              "code": s["code"], "link": s["link"],
                              "reason": s["reason"]}
                             for s in r["subentries"]]}
             for r in rows]
    counts = {state: sum(1 for r in rows if r["state"] == state)
              for state in STATES}
    claim_ids = [r["row_id"] for r in rows if r["state"] == "claim"
                 and not r["subentries"]]
    sub_claims = [s for r in rows for s in r["subentries"]
                  if s["state"] == "claim"]
    unique_codes = {r["code"] for r in rows if r["code"]}
    unique_codes |= {s["code"] for r in rows
                     for s in r["subentries"] if s["code"]}
    census = {
        "schema": "board-emit63-census-v1",
        "board_date": board_date, "generation_id": generation_id,
        "settled_head": settled_head,
        "hashes": deepcopy(hashes) if isinstance(hashes, dict) else {},
        "row_count": len(rows), "counts": counts,
        "planned_booking_calls": len(claim_ids) + len(sub_claims),
        "unique_codes": len(unique_codes),
        "link_instances": sum(
            1 for r in rows if r["link"]) + sum(
            1 for r in rows for s in r["subentries"] if s["link"]),
        "codes_sha256": hashlib.sha256(json.dumps(
            codes, sort_keys=True, separators=(",", ":"),
            default=str).encode("utf-8")).hexdigest(),
    }
    out = {"schema": "board-emit63-v1", "rows": rows,
           "codes": codes, "census": census}
    validate_emit(out)
    return out


def validate_emit(out):
    """Second-reader equations. Any disagreement refuses by name."""
    rows = (out or {}).get("rows") or []
    codes = (out or {}).get("codes")
    census = (out or {}).get("census") or {}
    if len(rows) != 63:
        raise ValueError("emit63_row_count:%d" % len(rows))
    if [r.get("position") for r in rows] != list(range(1, 64)):
        raise ValueError("emit63_positions_not_1_to_63")
    if len({r.get("row_id") for r in rows}) != 63:
        raise ValueError("emit63_duplicate_row_id")
    if [r.get("row_id") for r in rows] != [r["row_id"]
                                           for r in REGISTRY]:
        raise ValueError("emit63_registry_order_mismatch")
    if not isinstance(codes, list) or len(codes) != 63:
        raise ValueError("emit63_codes_not_63_list")
    if [c.get("row_id") for c in codes] != [r["row_id"]
                                            for r in rows]:
        raise ValueError("emit63_codes_order_mismatch")
    counts = {state: 0 for state in STATES}
    seen_claims = {}
    entries = {}
    for reg, row, code in zip(REGISTRY, rows, codes):
        for field in ("row_id", "section", "slot", "source_key",
                      "display", "position"):
            if row.get(field) != reg[field] or code.get(
                    field, reg[field]) != reg[field]:
                raise ValueError(
                    "emit63_registry_field_disagree:%s:%s"
                    % (reg["row_id"], field))
        state = row.get("state")
        if state not in STATES:
            raise ValueError("emit63_row_stateless:%s"
                             % row.get("row_id"))
        counts[state] += 1
        if (code.get("state") != state
                or code.get("code") != row.get("code")
                or code.get("link") != row.get("link")
                or code.get("alias_of") != row.get("alias_of")
                or code.get("leg_count") != row.get("leg_count")
                or code.get("reason") != row.get("reason")):
            raise ValueError("emit63_codes_row_disagree:%s"
                             % row["row_id"])
        if [s.get("subentry_id") for s in code.get("subentries")
                or []] != [s.get("subentry_id") for s in
                           row.get("subentries") or []]:
            raise ValueError("emit63_codes_subentries_disagree:%s"
                             % row["row_id"])
        for sub, sub_code in zip(row.get("subentries") or [],
                                 code.get("subentries") or []):
            if (sub.get("state") not in STATES
                    or sub_code.get("state") != sub.get("state")
                    or sub_code.get("code") != sub.get("code")
                    or sub_code.get("link") != sub.get("link")
                    or sub_code.get("alias_of") != sub.get(
                        "alias_of")
                    or sub_code.get("reason") != sub.get(
                        "reason")):
                raise ValueError(
                    "emit63_subentry_disagree:%s"
                    % sub.get("subentry_id"))
            if sub.get("state") in ("lawful_empty",
                                    "named_exception") and (
                    sub.get("code") or sub.get("link")):
                raise ValueError(
                    "emit63_empty_subentry_carries_code:%s"
                    % sub.get("subentry_id"))
            if sub.get("code") and sub.get(
                    "booking_outcome") != "booked_exact_reload":
                raise ValueError(
                    "emit63_subentry_code_without_reload:%s"
                    % sub.get("subentry_id"))
            if sub.get("state") == "claim":
                sub_key = tuple(sorted(
                    leg_identity(leg) for leg in
                    sub.get("legs") or []))
                if not sub_key or None in sub_key:
                    raise ValueError(
                        "emit63_subentry_claim_without_legs:%s"
                        % sub.get("subentry_id"))
                if sub_key in seen_claims:
                    raise ValueError(
                        "emit63_identical_set_two_claims:%s"
                        % sub.get("subentry_id"))
                seen_claims[sub_key] = sub["subentry_id"]
            sub_key_all = tuple(sorted(
                leg_identity(leg) for leg in sub.get("legs") or []))
            if (None in sub_key_all
                    or sub.get("leg_count") != len(
                        sub.get("legs") or [])):
                raise ValueError("emit63_subentry_legs_disagree:%s"
                                 % sub.get("subentry_id"))
            if sub.get("state") == "alias":
                target = entries.get(sub.get("alias_of"))
                if target is None or sub.get("code") != target.get(
                        "code") or sub.get("link") != target.get(
                        "link"):
                    raise ValueError(
                        "emit63_subentry_alias_disagree:%s"
                        % sub.get("subentry_id"))
                target_key = [k for k, v in seen_claims.items()
                              if v == sub.get("alias_of")]
                if not target_key or target_key[0] != tuple(
                        sorted(leg_identity(leg) for leg in
                               sub.get("legs") or [])):
                    raise ValueError(
                        "emit63_subentry_alias_legs_disagree:%s"
                        % sub.get("subentry_id"))
            aggregate = {tuple(x) for x in
                         row.get("leg_identity_set") or []}
            sub_legs = {leg_identity(leg) for leg in
                        sub.get("legs") or []}
            if sub_legs and not sub_legs <= aggregate:
                raise ValueError(
                    "emit63_subentry_outside_row:%s"
                    % sub.get("subentry_id"))
            entries[sub["subentry_id"]] = sub
        if reg["source_key"] == "singles_basket" and row.get(
                "legs"):
            if not row.get("subentries") or any(
                    sub.get("leg_count") != 1 for sub in
                    row["subentries"]):
                raise ValueError(
                    "emit63_basket_subentries_disagree:%s"
                    % row["row_id"])
            if state == "claim" and (row.get("code")
                                     or row.get("link")):
                raise ValueError(
                    "emit63_basket_row_carries_code:%s"
                    % row["row_id"])
        if row.get("subentries"):
            covered = sorted(
                leg_identity(leg) for sub in row["subentries"]
                for leg in sub.get("legs") or [])
            if covered != sorted(
                    tuple(x) for x in
                    row.get("leg_identity_set") or []):
                raise ValueError(
                    "emit63_basket_coverage_disagree:%s"
                    % row["row_id"])
        if state in ("lawful_empty", "named_exception"):
            if row.get("code") or row.get("link"):
                raise ValueError("emit63_empty_row_carries_code:%s"
                                 % row["row_id"])
            if row.get("legs") or row.get("leg_count"):
                raise ValueError("emit63_empty_row_carries_legs:%s"
                                 % row["row_id"])
            if row.get("subentries"):
                raise ValueError(
                    "emit63_empty_row_carries_subentries:%s"
                    % row["row_id"])
            if not row.get("reason"):
                raise ValueError("emit63_empty_row_no_reason:%s"
                                 % row["row_id"])
        if row.get("code") and row.get(
                "booking_outcome") != "booked_exact_reload":
            raise ValueError("emit63_code_without_reload:%s"
                             % row["row_id"])
        key = tuple(tuple(x) for x in
                    row.get("leg_identity_set") or [])
        recomputed = tuple(sorted(
            leg_identity(leg) for leg in row.get("legs") or []))
        if (None in recomputed or recomputed != key
                or row.get("leg_count") != len(row.get("legs")
                                               or [])):
            raise ValueError("emit63_legs_disagree:%s"
                             % row["row_id"])
        if state == "claim":
            if not key:
                raise ValueError("emit63_claim_without_legs:%s"
                                 % row["row_id"])
            if key in seen_claims and seen_claims[key] != row[
                    "row_id"] and not seen_claims[key].startswith(
                    row["row_id"] + "#"):
                raise ValueError("emit63_identical_set_two_claims:%s"
                                 % row["row_id"])
            seen_claims.setdefault(key, row["row_id"])
        if state == "alias":
            target = entries.get(row.get("alias_of"))
            if target is None or row.get("alias_of") not in (
                    seen_claims.values()):
                raise ValueError(
                    "emit63_alias_target_not_earlier_claim:%s"
                    % row["row_id"])
            if row.get("code") != target.get("code") or row.get(
                    "link") != target.get("link"):
                raise ValueError("emit63_alias_code_disagree:%s"
                                 % row["row_id"])
            target_key = [k for k, v in seen_claims.items()
                          if v == row.get("alias_of")]
            if not target_key or target_key[0] != key:
                raise ValueError("emit63_alias_legs_disagree:%s"
                                 % row["row_id"])
        entries[row["row_id"]] = row
    if sum(counts.values()) != 63:
        raise ValueError("emit63_state_sum_not_63")
    if census.get("counts") != counts:
        raise ValueError("emit63_census_counts_disagree")
    if census.get("row_count") != 63:
        raise ValueError("emit63_census_row_count")
    unique_codes = {r["code"] for r in rows if r.get("code")}
    unique_codes |= {s["code"] for r in rows
                     for s in r.get("subentries") or []
                     if s.get("code")}
    planned = sum(1 for r in rows if r.get("state") == "claim"
                  and not r.get("subentries")) + sum(
        1 for r in rows for s in r.get("subentries") or []
        if s.get("state") == "claim")
    links = sum(1 for r in rows if r.get("link")) + sum(
        1 for r in rows for s in r.get("subentries") or []
        if s.get("link"))
    if census.get("unique_codes") != len(unique_codes):
        raise ValueError("emit63_census_unique_codes_disagree")
    if census.get("planned_booking_calls") != planned:
        raise ValueError("emit63_census_planned_calls_disagree")
    if census.get("link_instances") != links:
        raise ValueError("emit63_census_link_instances_disagree")
    digest = hashlib.sha256(json.dumps(
        codes, sort_keys=True, separators=(",", ":"),
        default=str).encode("utf-8")).hexdigest()
    if census.get("codes_sha256") != digest:
        raise ValueError("emit63_census_codes_hash_disagree")
    return True
