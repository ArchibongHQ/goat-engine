"""Backfill / themed-leg parity gate (15 Dec 2026 board audit, slice 2).

Root cause class on the 15 Dec board: themed-slip family_best_line
legs and booking backfill legs bypassed the verdict gates. A themed
leg bet the opposite side from the engine verdict on the same
fixture (Alvechurch), a DNB leg carried no lower-bound or
calibration fields and was never repriced after shortening
(Peterborough), and a c_hat 0.0 pick shipped as Lottery backfill
(Real Zaragoza). Backfill legs carried no EV fields at all, so the
shipped clean status was unverifiable.

Parity rule: a shipped leg that is not the fixture's verdict
selection must carry a parity record proving, for THAT leg:
- direction agrees with the verdict and the story pick (side sets
  must nest; Draw-or-Away against Home-or-Draw disagrees);
- lb_ev and calibration fields are present, computed for the leg
  (never inherited from the verdict pick);
- lb_ev / EV are repriced at the bound odds when booking binds a
  different price than analysed;
- c_hat clears the floor (a 0 percent confidence leg never ships);
- evidence clears the floor (SUPPORTED or WEAKLY_SUPPORTED;
  UNVERIFIABLE / NOT_SUPPORTED / missing fails parity).

Clean-slip rule (Peter, 15 Dec 2026; floor set 16 Dec 2026
09:15 WAT, superseding the same-morning option 2): a leg may
sit on a clean slip when its push-corrected lower-bound EV is
at least -0.218, the full range of the 15 Dec winning
Defensible 10 legs (-3.5% to -21.8%), ranked cleanest-first by
the existing ranking keys. Below -0.218 a leg is Lottery-only
and labelled. There is no point-EV requirement in the clean
test: the slip builder is a filler, not a second engine, and
point EV stays a ranking and label input only. Push-corrected
means stamped lb_ev + p_push, the same basis as ev_value,
because the stamped lb_ev omits the push (refund) probability;
where no push chance is recorded the stamped lb_ev stands.
The boundary is exact on the corrected value: -0.218 admitted,
below excluded. On the 16 Dec verdicts the raw floor admits
44 of 125 selections and the push-corrected floor admits 78;
the corrected basis is used because the push omission is a
basis bug, not caution. It is not recomputed as
lb_chance * odds + p_push - 1: on some legs the recorded
lb_chance is inconsistent with the stamped lb_ev, and that
formula would double count (evidence slice E, 16 Dec). A
missing lb_ev is excluded (unverifiable is not clean). The
lb_ev stamp itself and all ranking keys are unchanged. The
Lottery ticket alone keeps excluded legs, labelled on its
face as negative lb_ev with no edge claimed. The one other
exception is the Overnight slip when it is the already-booked
early-pass record: its legs cannot be unbooked, so they ship
labelled, never as clean. A face label on any other slip does
not make an excluded leg acceptable.

Lottery sanity fence (Option A, Peter, 17 Dec 2026 09:49 WAT):
the Lottery admits only odds 1.10 to 2.50, confidence at least
50 percent, story aligned or aligned fall-through (the one
story_gate definition), and push-corrected lb_ev at least
-0.35. Its quota is a ceiling: it ships short, never pads, and
the face label stays. Two fences ride every slip: bind drift
(bound versus analysed odds differing by more than 25 percent
either way drops with backfill, unless the edge re-evaluated at
the bound price passes the slip gate) and coherence quarantine
(confidence versus the recorded de-vigged implied probability
differing by more than 25 points never books that day). The
already-booked Overnight record is the one exception, as with
the clean gate: its legs cannot be unbooked. Admission scopes
that exception to legs carrying early_pass_done, so a fresh
Overnight leg gets no exemption. A missing implied_prob leaves
coherence unproven and admission fails closed; a missing
analysed or bound price leaves drift unjudgeable and bound
admission fails closed. Boundaries are
exact and admit: 1.10, 2.50, 50 percent, -0.35, 25 percent
drift, 25-point coherence.

Pure module, no I/O: slip_builder, book_slips_api, slip_gate and
validate_board all judge the same legs by the same rules.
"""
import math
import re
from decimal import Decimal, InvalidOperation

LOTTERY_CATEGORIES = frozenset({"lottery_ticket"})
# Label-only slips keep legs failing the clean gate under a face
# label, never as clean: the Lottery ticket, and Overnight as the
# already-booked early-pass record (its legs cannot be unbooked
# at build time; they still face the shipped audit as labelled).
# Every other approved slip is clean and excludes such legs
# outright, accumulator, band, Tier 1 and NONSENIOR slips
# included. An unknown or custom category is judged clean too:
# only the two named exceptions may carry an excluded leg, so a
# new slip cannot become label-only by omission.
LABEL_ONLY_CATEGORIES = frozenset({"lottery_ticket", "overnight"})


def arbiter_final(leg):
    """True when this row is the Arbiter final selection.

    Peter ruling, 17:50 West Africa Time on 21 December 2026:
    ranking labels on an Arbiter final rank it behind cleaner
    legs. They do not fence it from clean category consideration.
    Hard blocks still fence it. This one definition is read by
    the board cards, the clean pool and the slip builder, so the
    three surfaces cannot split again.

    Lane 229, 25 December 2026: detection reads the explicit
    stamp only. The producer stamps arbiter_final true on a
    signed selection row and false on a No bet row that keeps
    the live Arbiter record for scoring, and on a row whose
    final record was refused as malformed. Mode live alone
    therefore never proves a signed final, and an explicit
    false stamp wins over a copied source label. A final pick
    leg itself carries source arbiter_final with no row stamp,
    and that leg stamp still counts.
    """
    leg = leg or {}
    if leg.get("arbiter_final") is True:
        return True
    if leg.get("arbiter_final") is False:
        return False
    return leg.get("source") == "arbiter_final"


def _identity_field(row, *keys):
    row = row if isinstance(row, dict) else {}
    book = row.get("bookAs") if isinstance(
        row.get("bookAs"), dict) else {}
    # Lane 411, 25 Dec 2026: a blank top-level value is
    # absent, not a shadow. It must fall through to the
    # same key in bookAs, then to alias keys, or parity
    # stores an empty signed field and downstream audit
    # and admission judge a different identity.
    for key in keys:
        for source in (row, book):
            value = source.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
    return ""


def _specifier_value(value):
    text = " ".join(str(value or "").split()).lower()
    if "=" in text:
        text = text.rsplit("=", 1)[1].strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        return text
    # Lane 386, 25 Dec 2026: total=2.50 and total=2.5 name
    # one line. Numeric formatting never splits the exact
    # signed leg from its signed identity. Lane 411: exact
    # decimal comparison, so 2.50000000001 stays a different
    # line from 2.5, and nan or an infinity is refused as
    # an identity (None, judged in exact_signed_leg).
    if not number.is_finite():
        return None
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def _canonical_market(market, specifier=""):
    """Canonical market identity, alias spellings one market.

    Lane 350, 25 Dec 2026: a market alias string counted
    cross-market against its own signed market, so the A1
    own-market fence could be walked around by spelling.
    The register canonical identity resolves template and
    display spellings to one form; unknown names stand as
    their collapsed lower-case text.
    """
    name = " ".join(str(market or "").split())
    if not name:
        return ""
    try:
        from market_register import canonical_market_identity
        return canonical_market_identity(name, specifier)[0]
    except Exception:  # noqa: BLE001 - name stands as written
        return name.lower()


def signed_leg_identity(row):
    """Booking identity of a leg: event, canonical market,
    specifier value and outcome, all as comparable text."""
    specifier = _identity_field(row, "specifier")
    return (
        _identity_field(row, "eventId", "event_id"),
        _canonical_market(
            _identity_field(row, "market", "market_name"),
            specifier),
        _specifier_value(specifier),
        # Lane 386: outcome whitespace collapses, so a
        # double-spaced copy of the signed outcome stays
        # the exact leg on every surface.
        " ".join(_identity_field(
            row, "outcome", "selection_desc").split()).lower(),
    )


def _outcome_line(outcome):
    match = re.findall(r"[0-9]+(?:\.[0-9]+)?", outcome or "")
    return match[-1] if match else ""


def _identity_matches(leg, verdict, require_event=True):
    """Exact booking identity, with the signed line proof rule.

    An absent leg specifier proves the signed line only when
    the signed specifier is absent and the outcome itself
    carries the line number. A generic outcome beside an
    absent specifier against a signed total is an unknown
    line and fails closed. A stored verdict event always
    binds. Only a legacy parity record with no stored event
    may omit the event check, and only for the exact identity
    named limit in exact_signed_leg.
    """
    leg_id = signed_leg_identity(leg)
    verdict_id = signed_leg_identity(verdict)
    if leg_id[2] is None or verdict_id[2] is None:
        # Lane 411: a non-finite specifier value, nan or
        # an infinity, is never a signed line identity.
        return False
    if verdict_id[0]:
        if leg_id[0] != verdict_id[0]:
            return False
    elif require_event:
        return False
    if not leg_id[1] or leg_id[1] != verdict_id[1]:
        return False
    if not leg_id[3] or leg_id[3] != verdict_id[3]:
        return False
    if leg_id[2] and verdict_id[2]:
        return leg_id[2] == verdict_id[2]
    if verdict_id[2]:
        # Signed line recorded, leg line absent: unproven.
        return False
    line = _outcome_line(leg_id[3])
    if not line:
        # No line anywhere: exact only when neither side
        # records a specifier, a market with no line to prove.
        return not leg_id[2]
    return not leg_id[2] or leg_id[2] == line


def _parity_verdict(leg):
    """Reconstruct the verdict a parity record names.

    Returns (verdict, legacy_exact_allowed). Provenance is
    read from the record, never invented from the presence
    of a verdict market, and the event is the stored verdict
    event, never borrowed from the leg (lane 447, 25 Dec
    2026). A record with no identity fields at all returns
    (None, False): the copied-stamp named limit in
    exact_signed_leg governs it, and parity_required plus
    the slip gate still fence a record without ok. A legacy
    record with identity but no provenance field may prove
    only the exact identity beside the leg own signed stamp.
    A synthetic leg on missing, false or unreadable
    provenance fails closed.
    """
    parity = leg.get("parity") \
        if isinstance(leg, dict) and isinstance(
            leg.get("parity"), dict) else {}
    def _text(key):
        value = parity.get(key)
        return "" if value is None else str(value).strip()

    market = _text("verdict_market")
    specifier = _text("verdict_specifier")
    outcome = _text("verdict_outcome")
    event = _text("verdict_event_id")
    has_provenance = "verdict_arbiter_final" in parity
    if not market:
        if specifier or outcome or event or has_provenance:
            # A broken signed identity. Fail closed; never
            # fall back to a copied stamp on the leg.
            return ({
                "eventId": event,
                "market": "",
                "specifier": specifier,
                "outcome": outcome,
                "arbiter_final": False,
            }, False)
        return None, False
    provenance = parity.get("verdict_arbiter_final")
    verdict = {
        "eventId": event,
        "market": market,
        "specifier": specifier,
        "outcome": outcome,
        "arbiter_final": provenance is True,
    }
    return verdict, not has_provenance


def exact_signed_leg(leg, verdict=None):
    """True only when this leg is the exact signed Arbiter leg.

    One definition for parity, slip admission and oracle
    views, so the surfaces cannot split again (lane 350,
    25 Dec 2026). Identity is event, canonical market,
    specifier and outcome. A copied signed stamp on a
    different market, outcome or line is synthetic. Beside a
    real verdict, the verdict itself must be signed; a
    copied stamp on the leg never substitutes for it
    (lane 447, 25 Dec 2026).

    With no verdict beside it, a leg carrying a parity
    record is judged against the stored verdict identity,
    stored event and stored signed provenance. Missing
    legacy provenance proves only the exact identity beside
    the leg own signed stamp, a named limit. Explicit false
    or unreadable provenance, a missing stored event on a
    signed record, and a synthetic identity all fail closed.

    Named limit: a copied-stamp thin or NOT_SUPPORTED leg
    with no parity record, or a parity record naming no
    identity, and no verdict beside it reads as the final
    row itself. Identity cannot be proven from the stamp
    alone. Family admission passes the verdict and booking
    legs carry the persisted parity record with parity-ok
    checks; the merge record must name this limit.
    """
    leg = leg if isinstance(leg, dict) else {}
    if verdict is None:
        parity_verdict, legacy_exact = _parity_verdict(leg)
        if parity_verdict is None:
            return arbiter_final(leg)
        if legacy_exact:
            return bool(
                arbiter_final(leg)
                and _identity_matches(
                    leg, parity_verdict, require_event=False))
        verdict = parity_verdict
    verdict = verdict if isinstance(verdict, dict) else {}
    if not arbiter_final(verdict):
        return False
    if leg is verdict:
        return True
    return _identity_matches(leg, verdict)


def cross_market_synthetic(leg, verdict):
    """True for a leg on the signed fixture in a different
    canonical market than the signed verdict. An unsigned
    verdict, an unknown market or a different fixture fails
    closed as not cross-market, so the audit fence stands
    (A1, lane 350; signed guard lane 447, 25 Dec 2026)."""
    if not isinstance(leg, dict) or not isinstance(verdict, dict):
        return False
    if not arbiter_final(verdict):
        return False
    leg_id = signed_leg_identity(leg)
    verdict_id = signed_leg_identity(verdict)
    return bool(leg_id[0] and leg_id[0] == verdict_id[0]
                and leg_id[1] and verdict_id[1]
                and leg_id[1] != verdict_id[1])


def gate_label_list(value):
    """Gate labels as a list, one definition for stampers.

    Lane 386, 25 Dec 2026: a string value is one label.
    list(value) char-split it, corrupting the printed
    label list while the penalty still read 25. Lane 411:
    a non-iterable value such as an integer is no labels,
    never a TypeError inside either stamper.
    """
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    try:
        return list(value or [])
    except TypeError:
        return []


def stamp_audit_label_penalty(leg):
    """Printed audit label plus the A1 ranking penalty of 25.

    Lane 350, 25 Dec 2026: idempotence keyed on the label
    being present, so a leg arriving pre-labelled with
    penalty 0.0 shipped at 0.0. The penalty applied is the
    key now: a marker records it, a pre-labelled leg is
    raised to 25, a higher penalty from other labels is
    kept, and a second stamp adds nothing.
    """
    gate = leg["gate_labels"] = gate_label_list(
        leg.get("gate_labels"))
    if "audit_not_supported" not in gate:
        gate.append("audit_not_supported")
    base = _num(leg.get("ranking_penalty_pts"))
    leg["ranking_penalty_pts"] = max(base or 0.0, 25.0)
    leg["audit_penalty_pts_applied"] = 25.0
    if isinstance(leg.get("combined_score"), (int, float)):
        leg["combined_score_labelled"] = round(
            leg["combined_score"]
            - leg["ranking_penalty_pts"], 2)
    return leg


CLEAN_CATEGORIES = frozenset({
    # Strategy slips, 17 Dec 2026 (12 categories, clean floor).
    "steady_2", "steady_5", "bold_10", "bold_20", "long_50",
    "long_100", "goal_rush", "corners_10", "halves_10",
    "value_picks", "banker_treble", "clean_sheet",
    # Audit slips, 18 Dec 2026: clean floor in slips_config.json,
    # so they partition with the other clean categories.
    "ev_plus_six", "verified_three", "plus_line_away_five",
    # P categories, 19 Dec 2026: clean floor, never label-only.
    # Only lottery_ticket and overnight stay label-only.
    "single_pick", "top_3_slip_score", "top_5_slip_score",
    "top_8_slip_score", "non_under_three", "singles_basket",
    # Shadow slips stay clean; retired names stay listed so
    # historical boards are judged by the same floor.
    "xg_10", "nonsenior",
    # Best 40 categories, Peter 28 Dec 2026: clean floor like
    # every other active category, never label-only. Only
    # lottery_ticket and overnight stay label-only.
    "oracle_best_40", "goat_best_40", "oracle_goat_best_40",
    "agreement_best_40", "arbiter_best_40",
    "three_odds", "three_odds_enhanced", "top_5", "hundred_odds", "thousand_odds",
    "twenty_thousand_odds", "defensible_10", "match_result_10"})
C_HAT_FLOOR = 0.0  # exclusive: c_hat must exceed this to ship
EVIDENCE_FLOOR = frozenset({"SUPPORTED", "WEAKLY_SUPPORTED"})


def _num(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, str):
        try: x=float(x.strip())
        except Exception: return None
    if not isinstance(x,(int,float)) or not math.isfinite(float(x)):
        return None
    return float(x)

def _cat(category):
    if not isinstance(category,str): return "?"
    c=category.strip().lower().replace(" ","_").replace("-","_")
    c=re.sub(r"_part_?\d+$","",c); c=re.sub(r"_part\d+$","",c)
    return {"lottery":"lottery_ticket"}.get(c,c)


# One category normalisation for every judge (slip_gate, refill,
# bookers): split parts and display names judge as the base slip.
normalize_category = _cat


def overnight_record_exempt(category, leg):
    """True only for the already-booked early-pass record: the
    Overnight category AND a leg carrying early_pass_done. A
    fresh Overnight leg, or a lookalike name, is not exempt."""
    return _cat(category) == "overnight" and isinstance(leg, dict) \
        and leg.get("early_pass_done") is True


def _pct(x):
    """Percent-or-fraction probability as a fraction, or None."""
    n = _num(x)
    if n is None:
        return None
    return n / 100.0 if n > 1.0 else n


def direction_sides(market, outcome):
    """Side set {home, away, draw} a market/outcome backs.

    Goals/BTTS/totals outcomes carry no side (empty set): they cannot
    disagree with a side verdict. Double-chance sets keep both sides
    so Home-or-Draw vs Draw-or-Away is a disagreement, not an
    overlap pass."""
    text = "%s %s" % (market or "", outcome or "")
    low = text.lower()
    sides = set()
    if re.search(r"\bhome\b", low):
        sides.add("home")
    if re.search(r"\baway\b", low):
        sides.add("away")
    if re.search(r"\bdraw\b", low):
        sides.add("draw")
    out = str(outcome or "").strip()
    if out in ("1", "X", "2", "1X", "X2", "12"):
        sides |= {"1": {"home"}, "X": {"draw"}, "2": {"away"},
                  "1X": {"home", "draw"}, "X2": {"draw", "away"},
                  "12": {"home", "away"}}[out]
    return sides


def _sides_agree(a, b):
    if not a or not b:
        return True
    return a <= b or b <= a


def direction_agrees(leg, verdict):
    """(agree, detail) for a leg against verdict + story direction."""
    leg_sides = direction_sides(leg.get("market"), leg.get("outcome"))
    verdict_sides = direction_sides(
        (verdict or {}).get("market"), (verdict or {}).get("outcome"))
    story = (verdict or {}).get("story_pick") or {}
    story_sides = direction_sides(story.get("market"),
                                  story.get("outcome"))
    reasons = []
    if not _sides_agree(leg_sides, verdict_sides):
        reasons.append("direction_disagrees_verdict")
    if not _sides_agree(leg_sides, story_sides):
        reasons.append("direction_disagrees_story")
    return (not reasons), {
        "leg_sides": sorted(leg_sides),
        "verdict_sides": sorted(verdict_sides),
        "story_sides": sorted(story_sides),
        "reasons": reasons,
    }


LB_BASIS = "push_included_v2"
XG_SD_MULT = {"xg_real": 1.0, "xg_proxy": 1.15, "xg_mirrored": 1.15,
              "xg_fallback": 1.25}


def compute_lb(leg, odds=None):
    """The one lower-bound EV definition (issue 454).

    Used at verdict stamp, slip build, themed/backfill stamping and
    booking reprice, so the gate number cannot change between board
    and booking. chance is c_hat (else confidence), shrunk toward
    the de-vigged implied probability with weight 0.7 when a fair
    probability is recorded. sd = sqrt(chance(1-chance)/30) times
    the xG bucket multiplier (missing bucket defaults 1.25, the
    board-wide default the audit measured). lb_chance is the shrunk
    chance minus one sd. lb_ev = lb_chance * odds + p_push - 1:
    push included, the same basis as ev_value. lb_basis stamps the
    basis so legacy legs (push omitted) are corrected once, never
    double-counted. Returns {} when unpriceable: a missing lb_ev is
    a parity failure, never a silent zero."""
    chance = _pct(leg.get("c_hat"))
    if chance is None:
        chance = _pct(leg.get("confidence"))
    price = _num(odds) if odds is not None else _num(leg.get("odds"))
    if chance is None or not (0 < chance <= 1) or not price or price <= 1.0:
        return {}
    fair = _pct(leg.get("implied_prob"))
    if fair is not None:
        p_shrunk = 0.7 * chance + 0.3 * fair
        weight = 0.7
    else:
        p_shrunk, weight = chance, 1.0
    sd_mult = XG_SD_MULT.get(leg.get("xg_bucket"), 1.25)
    sd = math.sqrt(max(chance * (1.0 - chance), 0.0) / 30.0) * sd_mult
    lb = max(0.0, p_shrunk - sd)
    push = _push_frac(leg) or 0.0
    return {"lb_chance": round(lb, 4),
            "lb_ev": round(lb * price + push - 1.0, 4),
            "lb_sd": round(sd, 4),
            "lb_shrink_weight": weight,
            "lb_rank_score": round(lb, 4),
            "lb_basis": LB_BASIS}


def ensure_lb_fields(leg, odds=None):
    """Stamp lb fields on a leg when missing or repricing.

    An existing lb_ev at the analysed odds is kept when no bound
    odds are given; a bound price always reprices, because a leg
    shortened at booking (Peterborough 2.25 analysed, 2.10 bound)
    must not ship on the analysed number. ev_value reprices at
    the same price in the same place (16 Dec soften): the clean
    ranking reads point EV, so a stale analysed ev_value at bound
    odds would ship on a point EV the bound price has already
    turned negative (ranking and labels read ev_value)."""
    if odds is None and _num(leg.get("lb_ev")) is not None:
        # Repair a stamp whose arithmetic omits the push refund
        # under a push included label (gen1217 replay, 2 Jan
        # 2027), so the shipped leg carries the same number
        # push_corrected_lb_ev judges. Both spellings move
        # together; a consistent stamp is untouched.
        corrected = push_corrected_lb_ev(leg)
        if corrected is not None \
                and abs(corrected - float(leg["lb_ev"])) > 0.0011:
            leg["lb_ev"] = corrected
            leg["lower_bound_ev"] = corrected
            leg["lb_basis"] = LB_BASIS
        return leg
    if odds is None and _num(leg.get("lower_bound_ev")) \
            is not None:
        # Engine legs persist the same proof as lower_bound_ev,
        # 30 Dec 2026. Mirror it to lb_ev and keep the basis
        # and push snapshot atomic, instead of recomputing from
        # a chance this leg may not carry and clearing a sound
        # stamp to missing.
        leg["lb_ev"] = float(leg["lower_bound_ev"])
        return leg
    scored = compute_lb(leg, odds=odds)
    if not scored:
        # Failed reprice (no usable chance/price): clear the stale
        # stamps. A kept positive lb_ev would pass the clean gate
        # on a number nothing can still prove (Slice A, 16 Dec).
        # A failed bound reprice clears ev_value too, for the same
        # reason: the analysed point EV no longer prices the leg.
        for key in ("lb_chance", "lb_ev", "lb_sd",
                    "lb_shrink_weight", "lb_rank_score", "lb_basis"):
            leg[key] = None
        if odds is not None:
            leg["ev_value"] = None
        return leg
    for key, value in scored.items():
        leg[key] = value
    price = _num(odds) if odds is not None else _num(leg.get("odds"))
    chance = _pct(leg.get("c_hat"))
    if chance is None:
        chance = _pct(leg.get("confidence"))
    if leg.get("push_split_known") is False or chance is None \
            or not price:
        # Point EV is unprovable on this basis; ev_value stays
        # missing rather than assumed, and probability-truth
        # checks judge the shipped leg on it.
        leg["ev_value"] = None
    else:
        leg["ev_value"] = round(
            chance * 100.0 * price + _push_pct(leg) - 100.0, 1)
    return leg


def stamp_lb_proof(leg):
    """Stamp the atomic lower bound proof on one exact leg.

    Producer proof stamp, 30 Dec 2026: Oracle chosen and engine
    legs reached the arbiter record with no lb_ev, so every
    Best 40 category emptied as lb_proof_missing. This is the
    one producer stamp. It reads only this leg: its identity,
    its probability (c_hat or confidence where the leg carries
    no probability field), its odds, its fair implied chance
    and its recorded push snapshot. Another leg number is
    never borrowed, and point EV is never relabelled.

    A complete recorded triple, one value in both spellings
    with basis and push snapshot together, is kept as
    recorded. Anything partial or inconsistent is recomputed
    by compute_lb, the one lower bound definition, and both
    spellings, lb_ev and lower_bound_ev, travel with lb_basis
    and the push snapshot as one atomic stamp. Missing
    identity, probability or odds fails closed: the whole
    triple clears to None together, never a partial proof,
    and lb_proof_fault names the missing input. Returns the
    fault text, or None when the leg carries proof.
    """
    if not isinstance(leg, dict):
        return "lb_proof_missing: leg record missing"
    market = leg.get("market") or leg.get("market_name")
    outcome = leg.get("outcome") or leg.get("selection_desc")
    identity = "%s %s %s" % (
        market, leg.get("specifier") or "", outcome)

    def fail(reason):
        fault = "lb_proof_missing: %s for exact leg %s" % (
            reason, identity.strip())
        for key in ("lb_ev", "lower_bound_ev", "lb_basis",
                    "p_push", "p_push_pct", "lb_chance", "lb_sd",
                    "lb_shrink_weight", "lb_rank_score"):
            leg[key] = None
        leg["lb_proof_fault"] = fault
        return fault

    if not (isinstance(market, str) and market.strip()
            and isinstance(outcome, str) and outcome.strip()):
        return fail("identity missing")
    price = _num(leg.get("odds"))
    if price is None or price <= 1.0:
        return fail("odds missing or not above 1.0")
    if leg.get("probability") is not None:
        chance = _num(leg.get("probability"))
        if chance is None or not 0.0 < chance <= 1.0:
            return fail("probability missing or outside 0 to 1")
    else:
        chance = _pct(leg.get("c_hat"))
        if chance is None:
            chance = _pct(leg.get("confidence"))
        if chance is None or not 0.0 < chance <= 1.0:
            return fail("probability missing")
    push = _push_frac(leg)
    # A recorded push snapshot the market cannot pay means
    # the recorded lower bound priced a stale refund. That
    # triple is not proof and recomputes below with the
    # gated push, never kept beside a zeroed snapshot.
    _raw_push = _num(leg.get("p_push"))
    if _raw_push is not None and _raw_push > 1.0:
        _raw_push = _raw_push / 100.0
    if _raw_push is None:
        _raw_pct = _num(leg.get("p_push_pct"))
        _raw_push = None if _raw_pct is None else _raw_pct / 100.0
    _stale_push = (_raw_push is not None and push is not None
                   and abs(_raw_push - push) > 0.0001)
    recorded = [_num(leg.get("lb_ev")),
                _num(leg.get("lower_bound_ev"))]
    recorded = [value for value in recorded if value is not None]
    basis = leg.get("lb_basis")
    if recorded and len(set(recorded)) == 1 \
            and -1.0 <= recorded[0] <= price \
            and isinstance(basis, str) and basis.strip() \
            and not _stale_push \
            and push is not None and 0.0 <= push <= 1.0:
        value = float(recorded[0])
        # Atomic proof needs the lower bound chance beside
        # the value. Engine and final legs carried the value
        # alone in gen1217 replay2, so Best 40 legs shipped
        # proof missing or borrowed a verdict chance on a
        # different basis. Recover the chance the recorded
        # value implies on its stated basis, the same
        # recovery Oracle slipPolicy applies to push share
        # from a shipped probability and EV pair. A chance
        # outside the leg probability is inconsistent proof
        # and recomputes below instead of standing.
        _push_id = float(push) if basis.strip() == LB_BASIS \
            else 0.0
        _chance = _num(leg.get("lb_chance"))
        if _chance is None or abs(
                value - (_chance * price + _push_id - 1.0)) > 0.001:
            _chance = (value - _push_id + 1.0) / price
        if 0.0 <= _chance <= 1.0 \
                and _chance <= chance + 0.001:
            leg["lb_ev"] = value
            leg["lower_bound_ev"] = value
            leg["lb_basis"] = basis.strip()
            leg["p_push"] = float(push)
            leg["p_push_pct"] = round(float(push) * 100.0, 4)
            leg["lb_chance"] = round(float(_chance), 6)
            if _num(leg.get("lb_rank_score")) is None:
                leg["lb_rank_score"] = leg["lb_chance"]
            leg.pop("lb_proof_fault", None)
            return None
    probe = {"market": market, "c_hat": chance, "odds": price,
             "market_family": leg.get("market_family"),
             "family": leg.get("family"),
             "outcome": outcome,
             "specifier": leg.get("specifier"),
             "p_push": push if push is not None else 0.0}
    if _num(leg.get("implied_prob")) is not None:
        probe["implied_prob"] = leg["implied_prob"]
    if leg.get("xg_bucket") in XG_SD_MULT:
        probe["xg_bucket"] = leg["xg_bucket"]
    scored = compute_lb(probe)
    if not scored:
        return fail("probability or odds unpriceable")
    snapshot = float(push) if push is not None else 0.0
    leg["lb_ev"] = float(scored["lb_ev"])
    leg["lower_bound_ev"] = float(scored["lb_ev"])
    leg["lb_basis"] = scored["lb_basis"]
    leg["p_push"] = snapshot
    leg["p_push_pct"] = round(snapshot * 100.0, 4)
    for key in ("lb_chance", "lb_sd", "lb_shrink_weight",
                "lb_rank_score"):
        leg[key] = scored[key]
    leg.pop("lb_proof_fault", None)
    return None
def _real_number(value):
    """A real recorded number, never a boolean or numeric text."""
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def claimed_pct(row):
    """Signed claimed confidence percent for this exact row.

    The claimed probability object is the one signed claim.
    A verdict c_hat beside it can still carry the other
    engine number when both engines picked the same leg at
    the same odds, gen1217 replay3 Braintree: verdict 86.9
    GOAT beside the signed Oracle 85.5428. Binding parity
    and slip legs to the verdict number split the agreement
    Best 40 leg from its engine record and release
    reconciliation failed best40_probability_mismatch.
    Identity must match the row exactly, engine must match
    the stamp, and the object must validate. Anything else
    returns None and the caller keeps its recorded claim.
    """
    if not isinstance(row, dict):
        return None
    stamp = row.get("arbiter") \
        if isinstance(row.get("arbiter"), dict) else {}
    obj = row.get("claimed_probability")
    if not isinstance(obj, dict):
        obj = stamp.get("claimed_probability")
    if not isinstance(obj, dict):
        return None
    identity = {
        "event_id": row.get("eventId") or row.get("event_id"),
        "market": row.get("market"),
        "specifier": row.get("specifier") or "",
        "outcome": row.get("outcome"),
    }
    try:
        import claimed_probability as _claimed
        status, _reason = _claimed.validate_claimed_probability(
            obj, identity, stamp.get("chosen_engine"))
    except Exception:
        return None
    if status != "present":
        return None
    pct = _real_number(obj.get("confidence_pct"))
    if pct is None or not 0.0 < pct < 100.0:
        return None
    return pct


def signed_final_pick(row):
    """The signed final pick bound to this exact row, or None.

    The Arbiter stamp final pick counts only when its event,
    canonical market, specifier and outcome match the row
    itself. A copied stamp naming another leg, another line
    or another fixture proves nothing and returns None.
    """
    if not isinstance(row, dict):
        return None
    arbiter = row.get("arbiter") \
        if isinstance(row.get("arbiter"), dict) else {}
    final = arbiter.get("final_pick") \
        if isinstance(arbiter.get("final_pick"), dict) else None
    if final is None:
        return None
    bound = dict(final)
    if not bound.get("event_id") and not bound.get("eventId"):
        bound["event_id"] = row.get("eventId") \
            or row.get("event_id")
    return final if _identity_matches(row, bound) else None


def restamp_signed_final_claims(leg, final,
                                fair_probability=None):
    """Restamp one exact signed leg from the signed final odds.

    One definition for the producer row, slip legs, parity
    and the repository projection, so the surfaces cannot
    split again. The St Johnstone against Hearts Lottery leg
    carried odds 2.88 from another priced line beside the
    signed final odds 2.94 on 30 December 2026, and the board
    verifier withheld the board for the mismatch. When the
    leg identity is the exact signed identity and its odds
    differ from the signed final odds, the odds and every
    odds-derived claim field move together: implied chance,
    value and raw edges, expected value, printed expected
    value and the lower-bound triple, all priced at the
    signed odds from the leg probability claim. A missing
    probability claim is filled from the signed final
    probability. No priced line, best line or evaluated
    family record is ever read here. A suppressed edge claim
    stays suppressed and an unknown push split stays
    unknown, so no claim is revived by a price move.

    The de-vigged implied chance scales with the odds move,
    preserving the margin share the exact leg already
    carried, unless a fair probability bound to the signed
    final is supplied and sits in the lawful band beside
    the raw implied chance. Outside that band the plain
    implied chance prices the leg, never an invented margin.

    Idempotent: a leg already at the signed odds is returned
    unchanged, gated probability claim and all, so applying
    the restamp again changes nothing. Returns True only
    when the leg was restamped.
    """
    if not isinstance(leg, dict) \
            or not isinstance(final, dict):
        return False
    bound = dict(final)
    if not bound.get("event_id") and not bound.get("eventId"):
        bound["event_id"] = leg.get("eventId") \
            or leg.get("event_id")
    if not _identity_matches(leg, bound):
        return False
    odds = _real_number(final.get("odds"))
    if odds is None or odds <= 1.0:
        return False
    old_odds = _real_number(leg.get("odds"))
    if old_odds is not None and old_odds == odds:
        return False
    signed_probability = _real_number(final.get("probability"))
    if signed_probability is not None and not (
            0.0 < signed_probability < 1.0):
        signed_probability = None
    chance = _pct(leg.get("c_hat"))
    if chance is None:
        chance = _pct(leg.get("confidence"))
    if chance is None:
        chance = signed_probability
    if chance is None or not 0.0 < chance < 1.0:
        return False
    probability_pct = round(chance * 100.0, 4)
    raw = _pct(leg.get("raw_prob"))
    raw_pct = round(raw * 100.0, 4) if raw is not None \
        else probability_pct
    raw_implied = 100.0 / odds
    fair = _pct(fair_probability)
    if fair is not None and 0.5 * raw_implied \
            <= fair * 100.0 <= 1.02 * raw_implied:
        implied = fair * 100.0
    else:
        old_implied = _pct(leg.get("implied_prob"))
        old_implied_pct = old_implied * 100.0 \
            if old_implied is not None else None
        if old_odds is not None and old_odds > 1.0 \
                and old_implied_pct is not None \
                and 0.5 * (100.0 / old_odds) <= old_implied_pct \
                <= 1.02 * (100.0 / old_odds):
            implied = old_implied_pct * old_odds / odds
        else:
            implied = raw_implied
    implied = round(min(99.9, implied), 4)
    push_known = leg.get("push_split_known") is not False
    push_pct = _push_pct(leg) if push_known else None
    suppressed = bool(leg.get("edge_suppressed")) \
        or not push_known
    if not push_known:
        leg["edge_suppressed"] = True
        if not leg.get("edge_suppressed_reason"):
            leg["edge_suppressed_reason"] = \
                "push_split_unknown"
    leg["odds"] = odds
    leg["implied_prob"] = implied
    leg["p_fair_live"] = round(implied / 100.0, 6)
    leg["confidence"] = probability_pct
    leg["c_hat"] = probability_pct
    leg["confidence_calibrated"] = probability_pct
    if leg.get("p_model_pct") is not None:
        leg["p_model_pct"] = probability_pct
    leg["p_win_pct"] = probability_pct
    if push_known:
        # Fraction and percent spellings move together, so a
        # reader of either one prices the same push. A Draw
        # No Bet leg carrying only p_push, with no p_draw,
        # restamps both from that one recorded chance.
        leg["p_push"] = round(push_pct / 100.0, 6)
        leg["p_push_pct"] = round(push_pct, 4)
        leg["p_lose_pct"] = round(
            100.0 - probability_pct - push_pct, 4)
    else:
        leg["p_push"] = None
        leg["p_push_pct"] = None
        leg["p_lose_pct"] = None
    if suppressed:
        if leg.get("lb_ev") is not None:
            leg.setdefault("lb_ev_presuppression", leg["lb_ev"])
        for field in ("raw_edge", "value_edge", "edge_live_pts",
                      "claimed_raw_edge_pts", "ev_value",
                      "ev_printed_pts"):
            leg[field] = None
        leg["negative_ev"] = None
    else:
        ev = probability_pct * odds + push_pct - 100.0
        leg["ev_value"] = round(ev, 4)
        leg["ev_printed_pts"] = round(ev, 1)
        leg["negative_ev"] = bool(ev < 0)
        leg["value_edge"] = round(
            probability_pct + 0.5 * push_pct - implied, 4)
        leg["raw_edge"] = round(raw_pct - implied, 4)
        leg["claimed_raw_edge_pts"] = leg["raw_edge"]
        leg["edge_live_pts"] = leg["raw_edge"]
    scored = compute_lb(leg, odds=odds)
    if scored:
        for key, value in scored.items():
            leg[key] = value
        leg["live_rank_score"] = scored.get("lb_rank_score")
    else:
        for key in ("lb_chance", "lb_sd", "lb_shrink_weight",
                    "lb_basis", "lb_rank_score",
                    "live_rank_score"):
            leg[key] = None
    if suppressed:
        leg["lb_ev"] = None
        leg["lower_bound_ev"] = None
    else:
        leg["lower_bound_ev"] = leg.get("lb_ev")
    if leg.get("dc_basis") is not None:
        # The printed basis carries an expected value claim,
        # so it moves with the signed price or it describes
        # a superseded price.
        if suppressed:
            leg["dc_basis"] = (
                "edge suppressed (%s): no EV or edge claim "
                "is printed for this pick"
                % (leg.get("edge_suppressed_reason")
                   or "edge_suppressed"))
        else:
            leg["dc_basis"] = (
                "unconditional EV: P(win)=%.1f%% "
                "P(push)=%.1f%% P(lose)=%.1f%% "
                "confidence=%.1f%% EV=%+.1f pts"
                % (probability_pct, push_pct,
                   leg["p_lose_pct"], probability_pct,
                   leg["ev_value"]))
    for field in ("odds_age_hours", "odds_retrieved_at",
                  "odds_snapshot_id", "odds_source"):
        if final.get(field) is not None:
            leg[field] = final[field]
    for nested_key in ("slip_leg", "board_pick"):
        nested = leg.get(nested_key)
        if isinstance(nested, dict) \
                and _identity_matches(
                    dict(nested,
                         event_id=leg.get("eventId")
                         or leg.get("event_id")), bound):
            nested["odds"] = odds
    if isinstance(leg.get("odds_binding"), dict):
        leg["odds_binding"] = {
            "source": "arbiter_signed_final",
            "odds": odds,
            "implied_prob": implied,
            "odds_age_hours": leg.get("odds_age_hours"),
            "odds_retrieved_at": leg.get("odds_retrieved_at"),
            "odds_snapshot_id": leg.get("odds_snapshot_id"),
            "audited_odds": leg.get("audited_odds"),
        }
    leg["signed_final_odds_restamped"] = {
        "source": "arbiter_signed_final",
        "previous_odds": old_odds,
        "odds": odds,
        "probability": signed_probability,
    }
    return True


def evidence_verdict_of(leg, verdict=None):
    # B3 closeout 18 Dec 2026: read every label location, direct
    # stamp, engine_selfcheck and goal_verifier, on leg and
    # verdict. NOT_SUPPORTED anywhere wins, fail closed, so the
    # booking backfill gate cannot miss the label the builder saw.
    labels = []
    for src in (leg, verdict):
        if not isinstance(src, dict):
            continue
        if src.get("evidence_verdict"):
            labels.append(str(src["evidence_verdict"]))
        for block in ("engine_selfcheck", "goal_verifier"):
            audit = ((src.get(block) or {})
                     .get("evidence_audit") or {})
            if audit.get("verdict"):
                labels.append(str(audit["verdict"]))
    if "NOT_SUPPORTED" in labels:
        return "NOT_SUPPORTED"
    if "UNVERIFIABLE" in labels:
        return "UNVERIFIABLE"
    return labels[0] if labels else None


def parity_required(leg):
    """True when a leg must carry a PASSING parity record to ship.

    Any sourced_from other than family_final_selection (which is
    the verdict selection itself, copied into a themed pool) marks
    a non-verdict leg: family best lines, Tier 1 / totals pool
    legs, booking backfill, and any future source (runner-up,
    mint refill) by default, never by whitelist. A leg carrying a
    parity record must also pass it, whatever its sourcing: a
    recorded parity failure is never ignored because the source
    label was absent or unexpected (slice B, 16 Dec 2026)."""
    if not isinstance(leg, dict):
        return True
    if isinstance(leg.get("parity"), dict):
        return True
    sourced = str(leg.get("sourced_from") or "")
    return bool(sourced) and sourced != "family_final_selection"


def is_verdict_leg(leg, verdict):
    """True when the leg IS the fixture's verdict selection."""
    if not isinstance(leg, dict) or not isinstance(verdict, dict):
        return False
    sourced = str(leg.get("sourced_from") or "")
    if sourced and sourced not in (
            "family_final_selection",
            "slip_contract_short_refill"):
        return False
    if str(leg.get("market_id") or "") or \
            str(verdict.get("market_id") or ""):
        # Exact triple only: same market+outcome text on a
        # different specifier is a different selection (a
        # different handicap/total line), never the verdict leg.
        return (str(leg.get("market_id") or "") ==
                str(verdict.get("market_id") or "")
                and str(leg.get("specifier") or "") ==
                str(verdict.get("specifier") or "")
                and str(leg.get("outcome") or "") ==
                str(verdict.get("outcome") or ""))
    return (leg.get("market") == verdict.get("market")
            and str(leg.get("specifier") or "") ==
            str(verdict.get("specifier") or "")
            and leg.get("outcome") == verdict.get("outcome"))


def _push_pct(leg):
    """Recorded push chance in percent, zero when unrecorded.

    The one push definition is _push_frac, in percent here:
    Double Chance has no push, Draw No Bet reads p_draw and
    falls back to p_push then p_push_pct, and every other
    market reads p_push then p_push_pct. Reading p_draw
    alone priced a Draw No Bet leg carrying only p_push at
    a push of zero while the lower bound priced its real
    refund chance, splitting the two claims on one leg.
    """
    push = _push_frac(leg)
    return 0.0 if push is None else push * 100.0

def stamp_parity(leg, verdict, bound_odds=None):
    """Stamp calibration + lb fields and the parity record on a leg.

    Returns the record. The leg ships only when record["ok"] (or on
    the labelled Lottery, where a parity failure still never ships:
    Zaragoza's c_hat 0 leg was Lottery backfill, and the floor is
    the point)."""
    reasons = []
    if not isinstance(verdict, dict) or \
            verdict.get("verdict") != "SELECTION":
        reasons.append("verdict_absent")
        verdict = verdict if isinstance(verdict, dict) else {}
    # Exact signed identity: calibration claim binds to the
    # refreshed signed row before any repricing reads it.
    if exact_signed_leg(leg, verdict):
        # The signed claimed probability outranks the verdict
        # c_hat mirror, which can lag the signed engine on a
        # same leg same odds final. See claimed_pct.
        _claim = claimed_pct(verdict)
        if _claim is None:
            _claim = _num(verdict.get("c_hat"))
        if _claim is None:
            _claim = _num(verdict.get("confidence"))
        if _claim is not None:
            leg["c_hat"] = _claim
            leg["confidence"] = _claim
    # Calibration fields, leg-specific: c_hat is the leg's own
    # calibrated confidence; confidence_calibrated is the same
    # number (one probability truth), never a second claim.
    c_hat = _num(leg.get("c_hat"))
    if c_hat is None:
        c_hat = _num(leg.get("confidence"))
    if c_hat is None:
        reasons.append("calibration_missing")
    else:
        leg["c_hat"] = c_hat
        leg["confidence"] = c_hat
        leg["confidence_calibrated"] = c_hat
        leg.setdefault("calibration_basis", "leg_parity_c_hat")
        for key in ("cal_rung", "cal_family", "cal_family_n",
                    "cal_applied"):
            if leg.get(key) is None and verdict.get(key) is not None:
                leg[key] = verdict[key]
        if c_hat <= C_HAT_FLOOR:
            reasons.append("c_hat_floor")
    analysed_odds = _num(leg.get("odds"))
    price = _num(bound_odds) if bound_odds is not None else analysed_odds
    # Lane616 commit 6: an exact-identity leg binds parity to
    # the refreshed signed verdict row price, never the stale
    # evaluated line copy the constructor started from. A
    # synthetic leg on any other identity keeps its own price,
    # and reviewer limits below do not weaken.
    exact_signed = exact_signed_leg(leg, verdict)
    signed_odds = _num(verdict.get("odds")) if exact_signed else None
    restamped_from_final = False
    if exact_signed:
        # The signed final odds bind the exact leg itself,
        # beside the verdict row. A row priced from another
        # line at 2.88 never covers the signed final at 2.94
        # (St Johnstone against Hearts, 30 December 2026):
        # restamp the leg claim fields from the signed final
        # and never copy the stale row claim fields over it.
        final = signed_final_pick(verdict)
        final_odds = _real_number(final.get("odds")) \
            if final else None
        if final_odds is not None and final_odds > 1.0 \
                and final_odds != signed_odds:
            restamp_signed_final_claims(leg, final)
            # The final binds beside the row whether this
            # call moved the leg or it already stood at the
            # signed price: stale row claim fields never
            # copy over an exact leg at the signed odds.
            restamped_from_final = True
            signed_odds = final_odds
            analysed_odds = signed_odds
            price = signed_odds
            c_hat = _num(leg.get("c_hat"))
            if c_hat is None:
                c_hat = _num(leg.get("confidence"))
    if signed_odds is not None and not restamped_from_final:
        analysed_odds = signed_odds
        price = signed_odds
        leg["odds"] = signed_odds
        for _field in ("implied_prob", "value_edge", "raw_edge",
                       "claimed_raw_edge_pts", "ev_value",
                       "odds_age_hours", "odds_retrieved_at",
                       "odds_snapshot_id"):
            if verdict.get(_field) is not None:
                leg[_field] = verdict[_field]
    elif signed_odds is not None:
        analysed_odds = signed_odds
        price = signed_odds
    if c_hat is not None and price:
        _ev=_num(leg.get("ev_value"))
        _conf_pct=c_hat*100 if c_hat<=1 else c_hat
        _wants=[_conf_pct*price+_push_pct(leg)-100]
        if analysed_odds and analysed_odds != price:
            # A bound reprice starts from the analysed ev_value.
            # Judging that stamp only at bound odds would fail
            # every shortened leg before ensure_lb_fields reprices
            # it below. Accept either exact basis, then reprice.
            _wants.append(_conf_pct*analysed_odds+_push_pct(leg)-100)
        if _ev is None or all(abs(_ev-_want)>0.2 for _want in _wants):
            reasons.append("ev_basis_mismatch")
    ensure_lb_fields(leg, odds=price)
    if _num(leg.get("lb_ev")) is None:
        reasons.append("lb_ev_missing")
    # Parity ok must mean probability proof ok. A leg whose
    # win chance plus push chance passes 100 percent mixes
    # bases, and a missing proof field shipped Best 40 legs
    # the validator then failed R31 in gen1217 replay2.
    for _viol in leg_probability_truth_violations(leg):
        if _viol not in reasons:
            reasons.append(_viol)
    agree, detail = direction_agrees(leg, verdict)
    # Direction against the fixture verdict or story is a printed
    # ranking label for a family alternative leg, not a parity
    # fence. Overlapping slips are views of one ranked pool; a
    # clean-sheet away leg can sit beside a home-win board pick
    # when its own price, calibration and lower-bound value pass.
    # Proof failures below still fence: missing calibration,
    # missing lower-bound value, value basis mismatch, absent
    # verdict, zero calibrated chance and NOT_SUPPORTED evidence.
    labels = list(detail["reasons"])
    evidence = evidence_verdict_of(leg, verdict)
    leg["evidence_verdict"] = evidence
    if evidence == "NOT_SUPPORTED":
        # A1 adopted 25 December 2026 under Peter delegated
        # approval: the synthetic audit fence narrows to its
        # own market. A cross-market synthetic leg carries
        # the audit label printed and penalty-ranked through
        # slip admission gate labels and does not fence here.
        # An own-market synthetic leg, or a leg whose market
        # cannot be proven different, keeps evidence_floor.
        # The exact signed leg itself is not judged here:
        # slip admission admits it with the label printed
        # and penalty ranked.
        # Lane 350: the exact signed leg itself is parity ok
        # with the label printed, agreeing with slip
        # admission and the final fence. Only an own-market
        # synthetic leg, or a leg whose market cannot be
        # proven different, keeps evidence_floor.
        if exact_signed_leg(leg, verdict) \
                or cross_market_synthetic(leg, verdict):
            labels.append("audit_not_supported")
        else:
            reasons.append("evidence_floor")
    elif evidence == "UNVERIFIABLE":
        labels.append("audit_unverifiable")
    elif evidence == "WEAKLY_SUPPORTED":
        labels.append("audit_weakly_supported")
    elif evidence is None:
        labels.append("audit_missing")
    leg["evidence_labels"] = labels
    record = {
        "ok": not reasons,
        "reasons": reasons,
        "direction_agree": agree,
        "leg_sides": detail["leg_sides"],
        "verdict_sides": detail["verdict_sides"],
        "story_sides": detail["story_sides"],
        # Lane 386, 25 Dec 2026: store the signed identity
        # through the same bookAs-aware reader
        # exact_signed_leg judges by. Top-level-only storage
        # split parity from audit block and admission when
        # a signed field lived only in bookAs: the exact leg
        # fenced downstream, and an own-market synthetic
        # leg parity refused shipped at booking parity.
        "verdict_market": _identity_field(
            verdict, "market", "market_name"),
        "verdict_specifier": _identity_field(
            verdict, "specifier"),
        "verdict_outcome": _identity_field(
            verdict, "outcome", "selection_desc"),
        # Lane 447, 25 Dec 2026: store the real verdict
        # event and signed provenance beside the identity.
        # Booking readback must never invent signed
        # provenance from a verdict market or borrow the
        # leg event to make the match tautological.
        "verdict_event_id": _identity_field(
            verdict, "eventId", "event_id"),
        "verdict_arbiter_final": arbiter_final(verdict),
        "story_outcome": (verdict.get("story_pick") or {}).get(
            "outcome"),
        "c_hat": c_hat,
        "lb_ev": _num(leg.get("lb_ev")),
        "evidence_verdict": evidence,
        "labels": labels,
        "analysed_odds": analysed_odds,
        "bound_odds": price,
        "odds_binding_source": (
            "refreshed_signed_verdict_row"
            if signed_odds is not None else None),
        "odds_retrieved_at": (
            verdict.get("odds_retrieved_at")
            if signed_odds is not None
            else leg.get("odds_retrieved_at")),
        "odds_snapshot_id": (
            verdict.get("odds_snapshot_id")
            if signed_odds is not None
            else leg.get("odds_snapshot_id")),
        "audited_odds": (
            _num(((verdict.get("goal_verifier") or {})
                  .get("evidence_audit") or {}).get("audited_odds"))
            if signed_odds is not None
            else _num(leg.get("audited_odds"))),
        "repriced": bool(bound_odds is not None and analysed_odds
                         and abs(float(bound_odds) - analysed_odds)
                         > 1e-9),
        "sourced_from": leg.get("sourced_from"),
    }
    leg["parity"] = record
    return record


CLEAN_LB_FLOOR = -0.218  # push-corrected lb_ev floor (Peter, 16 Dec 09:15 WAT)


def _push_frac(leg):
    """Recorded push (refund) probability as a fraction, or None.

    Verdicts stamp p_push as a fraction and p_push_pct in percent;
    DNB legs may carry the refund chance as p_draw. A missing push
    field is None, not zero: the caller then judges the stamped
    lb_ev as recorded."""
    leg = leg or {}
    market = str(leg.get("market") or "").lower()
    if "double chance" in market:
        return 0.0
    # A recorded push on a market that cannot push is a stale
    # snapshot from the other engine leg, never a refund
    # chance (31 Dec 2026: GG/NG Yes carried p_push 0.201, so
    # its signed lower bound priced a refund Both Teams To
    # Score cannot pay and split builder from verifier).
    # Only Draw No Bet, whole-line handicap and whole-line
    # totals push; every other market reads push zero.
    try:
        import metric_definitions as _md
        if not _md.is_push_capable(leg):
            return 0.0
    except Exception:  # noqa: BLE001 recorded push stands
        pass
    if "draw no bet" in market or "dnb" in market:
        raw = leg.get("p_draw")
        if _num(raw) is None:
            raw = leg.get("p_push")
    else:
        raw = leg.get("p_push")
    n = _num(raw)
    if n is not None:
        return n / 100.0 if n > 1.0 else n
    n = _num(leg.get("p_push_pct"))
    if n is not None:
        return n / 100.0
    return None


def push_corrected_lb_ev(leg):
    """lb_ev on the ev_value basis, or None when lb_ev is missing.

    Stamped lb_ev + p_push where a push chance is recorded, else
    the stamped lb_ev. Not lb_chance * odds + p_push - 1: the
    recorded lb_chance is inconsistent with the stamped lb_ev on
    some legs (that formula double counts), and after a bound
    reprice leg odds may still hold the analysed price while the
    stamp prices the bound odds, so the sum stays bound-correct.
    Verified on the 16 Dec verdicts: the raw -0.218 floor admits
    44 of 125 selections, the push-corrected floor admits 78."""
    lb_ev = _num((leg or {}).get("lb_ev"))
    if lb_ev is None:
        # Engine legs persist the same value as lower_bound_ev.
        # Reading only lb_ev made every generic Best 40 leg read
        # missing and refuse clean admission under the 29 Dec
        # 2026 floor, however sound its recorded value.
        lb_ev = _num((leg or {}).get("lower_bound_ev"))
    if lb_ev is None:
        return None
    push = _push_frac(leg)
    # Gen1217 replay, 2 Jan 2027: six Draw No Bet and Handicap
    # verdicts carried lb_basis push_included_v2 while lb_ev
    # equalled lb_chance times odds minus one, the push refund
    # omitted. The eligibility pool judged the label and
    # excluded them; the signed final record priced the push
    # and the builder seated them clean, six disagreements.
    # Where the recorded arithmetic proves which basis the
    # stamp is on, arithmetic wins over the label, in both
    # directions, so no surface splits on a lying stamp and
    # a true push included stamp never double counts.
    lb_chance = _num((leg or {}).get("lb_chance"))
    price = _num((leg or {}).get("odds"))
    if push and lb_chance is not None and price:
        omitted = lb_chance * price - 1.0
        included = omitted + push
        if abs(lb_ev - omitted) <= 0.0011 \
                and abs(lb_ev - included) > 0.0011:
            return round(lb_ev + push, 4)
        if abs(lb_ev - included) <= 0.0011:
            return lb_ev
    if (leg or {}).get("lb_basis") == LB_BASIS:
        return lb_ev  # push already in the stamp (issue 454)
    return round(lb_ev + push, 4) if push is not None else lb_ev


def below_clean_floor(leg):
    """True when push-corrected lb_ev is below minus 21.8 percent
    or missing. Clean categories refuse such a leg; Lottery and
    the already-booked Overnight record keep it labelled and
    penalty-ranked (Peter, 29 Dec 2026)."""
    lb_pc = push_corrected_lb_ev(leg)
    return lb_pc is None or lb_pc < CLEAN_LB_FLOOR


def clean_floor_penalty_pts(leg):
    """Ranking penalty points for a leg below the clean floor.

    The penalty ranks Lottery and already-booked Overnight legs,
    the only slips that may carry a below-floor leg. It is one
    point for each percentage point of lower-bound expected
    value below minus 21.8
    percent, capped at fifty points. A missing lower-bound
    value carries a fixed twenty five points, because the leg
    is unproven on this measure but proof fences elsewhere
    still judge whether it may ship at all."""
    lb_pc = push_corrected_lb_ev(leg)
    if lb_pc is None:
        return 25.0
    if lb_pc >= CLEAN_LB_FLOOR:
        return 0.0
    return round(min(50.0, (CLEAN_LB_FLOOR - lb_pc) * 100.0), 4)


def _card_probability_coherent(row):
    """True when card probability fields price one basis.

    Missing fields are unproven, not incoherent. A coherent
    gated card is the basis the category pool judged, so
    exact completion must judge that basis beside the signed
    final probability basis. An incoherent card is repaired
    from the exact leg instead and never governs admission.
    """
    if not isinstance(row, dict):
        return False
    fields = [_num(row.get(field)) for field in (
        "confidence", "c_hat", "confidence_calibrated")]
    present = [value for value in fields if value is not None]
    if any(value <= 0 or value > 100 for value in present):
        return False
    if len(present) > 1 and max(present) - min(present) > 1.0:
        return False
    c_hat = _num(row.get("c_hat"))
    odds = _num(row.get("odds"))
    push_pct = _push_pct(row)
    ev = _num(row.get("ev_value"))
    if ev is not None and c_hat is not None and odds:
        if row.get("push_split_known") is False or abs(
                ev - (c_hat * odds + push_pct - 100.0)) > 0.2:
            return False
    implied = _num(row.get("implied_prob"))
    if implied is not None and implied <= 1.0:
        implied = implied * 100.0
    raw = _num(row.get("raw_prob"))
    raw_edge = _num(row.get("raw_edge"))
    if None not in (raw, implied, raw_edge) and abs(
            raw_edge - (raw - implied)) > 0.2:
        return False
    value_edge = _num(row.get("value_edge"))
    if None not in (c_hat, implied, value_edge) and abs(
            value_edge
            - (c_hat + 0.5 * push_pct - implied)) > 0.2:
        return False
    lb_ev = _num(row.get("lb_ev"))
    if lb_ev is None:
        lb_ev = _num(row.get("lower_bound_ev"))
    lb_chance = _num(row.get("lb_chance"))
    if None not in (lb_ev, lb_chance, odds):
        push_fraction = push_pct / 100.0 \
            if row.get("lb_basis") == LB_BASIS else 0.0
        if abs(lb_ev - (lb_chance * odds
                        + push_fraction - 1.0)) > 0.0011:
            return False
    return True


def pool_basis_probe(leg, verdict):
    """Exact leg priced on the gated card probability basis.

    Returns None when there is no coherent gated card for
    this exact identity. The signed market, specifier,
    outcome and odds stay on the leg. Probability, push and
    lower bound fields come from the card the category pool
    judged, recomputed at the signed odds when the card
    price or lower bound cannot price that basis.
    """
    if not isinstance(leg, dict) or not isinstance(verdict, dict):
        return None
    if verdict is leg:
        return None
    if not _identity_matches(leg, verdict):
        return None
    if not _card_probability_coherent(verdict):
        return None
    probe = dict(leg)
    for field in (
            "raw_prob", "confidence", "c_hat",
            "confidence_calibrated", "ev_value", "raw_edge",
            "value_edge", "claimed_raw_edge_pts",
            "implied_prob", "lb_chance", "lb_ev",
            "lower_bound_ev", "lb_basis", "lb_sd",
            "lb_shrink_weight", "lb_rank_score", "p_win_pct",
            "p_push_pct", "p_lose_pct", "p_push", "thin_data"):
        if verdict.get(field) is not None:
            probe[field] = verdict[field]
    if _num(probe.get("c_hat")) is None \
            and _num(probe.get("confidence")) is not None:
        probe["c_hat"] = probe["confidence"]
    if _num(probe.get("confidence")) is None \
            and _num(probe.get("c_hat")) is not None:
        probe["confidence"] = probe["c_hat"]
    leg_odds = _num(leg.get("odds"))
    verdict_odds = _num(verdict.get("odds"))
    if leg_odds is not None and (
            _num(probe.get("lb_ev")) is None
            and _num(probe.get("lower_bound_ev")) is None
            or verdict_odds != leg_odds):
        scored = compute_lb(probe, odds=leg_odds)
        if scored:
            probe.update(scored)
            probe["lower_bound_ev"] = probe["lb_ev"]
        else:
            probe["lb_ev"] = None
            probe["lower_bound_ev"] = None
    return probe


def exact_final_leg(verdict):
    """The signed final as itself, with its own probability.

    Lane 1820, 26 Dec 2026: Ramtha SC against Al Wehdat, Oracle
    Multiscores 1:0, 2:0 or 3:0 at 4.57, interim chance 17.4
    percent, still carried the GOAT clean sheet raw_prob_unshrunk
    64.2 on the frozen row. Coherence normalise derives from the
    unshrunk claim, so 64.2 stood beside implied 16.6 and the
    47.6 point gap quarantined the signed final in every
    category. Exact coverage stopped at 26 of 27 and alternative
    legs stood in its place. The Arbiter final record is the
    authority for the signed probability: when its identity
    matches this row and the row probability fields disagree
    with it by more than one point, restamp from the final
    record, clear the stale unshrunk and halves claims, and
    renormalise. No fence is lowered and no probability is
    invented. A row already coherent with its final record
    probability still restamps its odds and odds-derived
    claim fields from the signed final odds when its price
    came from another priced line: the St Johnstone against
    Hearts leg at 2.88 beside the signed final at 2.94
    withheld the board on 30 December 2026 although its
    probability was coherent. At the signed odds already,
    the row is returned unchanged, so restamping again
    changes nothing.
    """
    leg = dict(verdict)
    arbiter = verdict.get("arbiter") \
        if isinstance(verdict.get("arbiter"), dict) else {}
    final = arbiter.get("final_pick") \
        if isinstance(arbiter.get("final_pick"), dict) else {}

    def plain(value):
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)):
            return None
        try:
            number = float(value)
        except OverflowError:
            return None
        return number if math.isfinite(number) else None

    final_event = final.get("event_id", final.get("eventId"))
    row_event = verdict.get("eventId", verdict.get("event_id"))
    if final_event is not None \
            and str(final_event) != str(row_event or ""):
        return leg
    if str(final.get("market") or "") != str(verdict.get("market")
                                             or "") \
            or str(final.get("specifier") or "") != str(
                verdict.get("specifier") or "") \
            or str(final.get("outcome") or "") != str(
                verdict.get("outcome") or ""):
        return leg
    probability = plain(final.get("probability"))
    if probability is None or not 0 < probability < 1:
        return leg
    probability_pct = probability * 100.0
    # A stored uniform 1X2 placeholder suppression never
    # priced this signed market when the pick is neither
    # 1X2 nor Double Chance: the placeholder triple sat in
    # evaluated families for a not-offered 1X2 while the
    # signed handicap carried its own implied chance, and
    # the suppression fenced the final everywhere
    # (31 Dec 2026, The New Saints). Clear only that named
    # stale reason, restore eligibility it removed, and
    # recompute the priced claim from the signed record.
    _fam = str(leg.get("market_family") or "").strip().lower()
    _mkt = str(leg.get("market") or "").strip().lower()
    _cleared_suppression = bool(
        leg.get("edge_suppressed")
        and "uniform_implied_placeholder" in str(
            leg.get("edge_suppressed_reason") or "")
        and _fam not in ("1x2", "double_chance")
        and _mkt not in ("1x2", "double chance"))
    if _cleared_suppression:
        leg["edge_suppressed"] = False
        leg["edge_suppressed_reason"] = None
        leg["exact_final_suppression_cleared"] = \
            "uniform_implied_placeholder"
        if str(leg.get("slip_ineligible_reason") or "").startswith(
                "edge suppressed"):
            leg["slip_eligible"] = True
            leg["slip_ineligible_reason"] = None
    # Lane 5996a: raw_prob and raw_prob_unshrunk are the
    # unshrunk claim basis and lawfully differ from the signed
    # confidence basis. Judging them against the signed
    # probability restamped coherent cards and split the leg
    # from the gated verdict. Confidence, c_hat and
    # confidence_calibrated are one probability truth within
    # one point, and lb_ev is the signed final lower bound:
    # a hybrid row whose confidence already carries the
    # signed probability while its calibrated fields or
    # lower bound still describe the other engine leg is the
    # same stale row (31 Dec 2026, twelve of fourteen
    # uncovered or exception finals). The builder routed
    # those finals on the stale lower bound and the board
    # verifier recomputed exceptions on the signed lower
    # bound, so the surfaces split and the board withheld.
    _confidence = plain(verdict.get("confidence"))
    stale = (_confidence is None
             or abs(_confidence - probability_pct) > 1.0)
    if not stale:
        for _key in ("c_hat", "confidence_calibrated"):
            _claim = plain(verdict.get(_key))
            if _claim is not None \
                    and abs(_claim - probability_pct) > 1.0:
                stale = True
                break
    if not stale:
        _final_lb_claim = plain(final.get("lower_bound_ev"))
        if _final_lb_claim is None:
            _final_lb_claim = plain(final.get("lb_ev"))
        _row_lb = plain(verdict.get("lb_ev"))
        if _row_lb is None:
            _row_lb = plain(verdict.get("lower_bound_ev"))
        if _final_lb_claim is not None and (
                _row_lb is None
                or abs(_row_lb - _final_lb_claim) > 0.001):
            stale = True
    if not stale:
        if True:
            restamp_signed_final_claims(leg, final)
        if _cleared_suppression and leg.get("ev_value") is None:
            _odds = plain(leg.get("odds"))
            _implied = plain(leg.get("implied_prob"))
            _push = plain(leg.get("p_push")) or 0.0
            if True and not _push_frac(leg):
                _push = 0.0
            if _odds is not None and _odds > 1.0:
                leg["ev_value"] = round(
                    probability_pct * _odds + _push * 100.0
                    - 100.0, 4)
                leg["ev_printed_pts"] = round(leg["ev_value"], 1)
                leg["negative_ev"] = bool(leg["ev_value"] < 0)
                if _implied is not None:
                    _implied_pct = (_implied * 100.0
                                    if _implied <= 1.0 else _implied)
                    leg["value_edge"] = round(
                        probability_pct + 0.5 * _push * 100.0
                        - _implied_pct, 4)
                    leg["raw_edge"] = round(
                        probability_pct - _implied_pct, 4)
                    leg["claimed_raw_edge_pts"] = leg["raw_edge"]
        return leg
    for key in ("raw_prob_unshrunk", "halves_shrunk_prob",
                "both_halves_shrunk_prob", "lb_chance", "lb_ev",
                "lb_sd", "lb_shrink_weight", "lb_basis",
                "lb_rank_score", "claimed_raw_edge_pts",
                "raw_edge", "value_edge", "ev_value",
                "ev_printed_pts", "p_push", "p_push_pct",
                "p_draw", "lower_bound_ev"):
        leg.pop(key, None)
    # The signed final carries its own lower bound ev. Restamp
    # it instead of leaving the leg missing: under the 29 Dec
    # 2026 clean floor a missing value refuses every clean
    # home, so an exact signed final could never ship.
    _final_lb = plain(final.get("lower_bound_ev"))
    if _final_lb is None:
        _final_lb = plain(final.get("lb_ev"))
    if _final_lb is not None:
        leg["lb_ev"] = _final_lb
        leg["lower_bound_ev"] = _final_lb
        # Basis and push travel atomically with the exact
        # final value, never from the stale verdict row.
        for _key in ("lb_basis", "p_push", "p_push_pct",
                     "p_draw"):
            if final.get(_key) is not None:
                leg[_key] = final[_key]
    final_odds = plain(final.get("odds"))
    if final_odds is None or final_odds <= 1.0:
        final_odds = plain(verdict.get("odds"))
    if final_odds is not None and final_odds > 1.0:
        # The signed odds themselves, never the row price
        # from another priced line, price the restamped leg
        # through coherence normalise below.
        leg["odds"] = final_odds
        raw_implied = 100.0 / final_odds
        implied = plain(verdict.get("implied_prob"))
        implied_pct = None if implied is None else (
            implied * 100.0 if implied <= 1.0 else implied)
        if implied_pct is None or implied_pct <= 0 \
                or implied_pct < 0.75 * raw_implied \
                or implied_pct > raw_implied + 1.0:
            leg["implied_prob"] = raw_implied
    leg["confidence"] = probability_pct
    leg["c_hat"] = probability_pct
    leg["confidence_calibrated"] = probability_pct
    leg["raw_prob"] = probability_pct
    leg["p_model_pct"] = probability_pct
    leg_odds = plain(leg.get("odds"))
    leg_implied = plain(leg.get("implied_prob"))
    try:
        import coherence_gate as _coherence_gate
    except Exception:  # noqa: BLE001
        _coherence_gate = None
    if _coherence_gate is not None \
            and leg_odds is not None and leg_odds > 1.0 \
            and (leg.get("implied_prob") is None
                 or (leg_implied is not None and leg_implied > 0)):
        _coherence_gate.normalise(leg)
    # Coherence normalise discounts raw_prob into c_hat.
    # The signed probability is already the calibrated
    # claim, so discounting it again split the leg from
    # the signed record and from its own lower bound
    # (31 Dec 2026 GG/NG: signed 39.7 became 34.7 beside
    # lb_ev -0.4591 while the signed stamp said -0.1867
    # on an impossible push). Restore the signed claim
    # fields, zero a push this market cannot pay, and
    # recompute ev and lb_ev on that one basis.
    leg["confidence"] = probability_pct
    leg["c_hat"] = probability_pct
    leg["confidence_calibrated"] = probability_pct
    leg["raw_prob"] = probability_pct
    leg["p_model_pct"] = probability_pct
    if True:
        _push = _push_frac(leg) or 0.0
        leg["p_push"] = _push
        leg["p_push_pct"] = round(_push * 100.0, 4)
        _odds = plain(leg.get("odds"))
        if _odds is not None and _odds > 1.0 \
                and not leg.get("edge_suppressed"):
            leg["ev_value"] = round(
                probability_pct * _odds + _push * 100.0
                - 100.0, 4)
            leg["ev_printed_pts"] = round(leg["ev_value"], 1)
            leg["negative_ev"] = bool(leg["ev_value"] < 0)
            _implied = plain(leg.get("implied_prob"))
            if _implied is not None:
                _implied_pct = (_implied * 100.0
                                if _implied <= 1.0 else _implied)
                leg["value_edge"] = round(
                    probability_pct + 0.5 * _push * 100.0
                    - _implied_pct, 4)
                leg["raw_edge"] = round(
                    probability_pct - _implied_pct, 4)
                leg["claimed_raw_edge_pts"] = leg["raw_edge"]
        if plain(leg.get("odds")) is not None:
            _scored = compute_lb(leg)
            if _scored:
                leg.update(_scored)
    # One leg, one lb number: both spellings agree after
    # any coherence recompute, including a suppressed
    # claim nulled by normalise. A surviving lower_bound_ev
    # would resurrect the withdrawn claim downstream.
    leg["lower_bound_ev"] = leg.get("lb_ev")
    leg["exact_final_probability_restamped"] = {
        "source": "arbiter_final_record",
        "probability_pct": probability_pct,
    }
    return leg



def final_stamp_disagrees(stamp, final):
    """True when two copies of the signed final disagree.

    Inputs: arbiter stamp and final record mappings. Output:
    bool. Identity, probability, odds and lower bound must
    agree where both copies carry them; disagreement faults
    by name on every surface instead of each picking its own.
    """
    if not isinstance(stamp, dict) or not stamp \
            or not isinstance(final, dict) or not final:
        return False
    for key in ("market", "specifier", "outcome"):
        left = str(stamp.get(key) or "")
        right = str(final.get(key) or "")
        if left and right and left != right:
            return True
    for keys, tolerance in (
            (("probability",), 1e-9),
            (("odds",), 1e-9),
            (("lower_bound_ev", "lb_ev"), 1e-9)):
        values = []
        for doc in (stamp, final):
            value = None
            for key in keys:
                if isinstance(doc.get(key), (int, float)) \
                        and not isinstance(doc.get(key), bool):
                    value = float(doc[key])
                    break
            values.append(value)
        if values[0] is not None and values[1] is not None \
                and abs(values[0] - values[1]) > tolerance:
            return True
    return False


def signed_final_lottery_only(leg, verdict=None):
    """True for an exact Arbiter signed final below the clean
    floor. Peter, 30 Dec 2026 10:15 WAT: "Signed final below
    clean floor goes Lottery only, labelled". Peter, 30 Dec
    2026 11:02pm WAT, approved the recommendation for the
    edge case: a signed final also failing the Lottery fence
    is a named exception, never forced into Lottery. Such a
    final reaches the Lottery ticket as itself only when it
    passes the Lottery fence. It never sits on a clean slip.
    Identity is the exact signed leg definition, so a copied
    stamp on a different market, outcome or line gains
    nothing. Banned direction, kickoff, market gone,
    coherence, audit and contract fences still refuse by
    their own names in their own homes."""
    if not exact_signed_leg(leg, verdict):
        return False
    if (leg or {}).get("signed_final_lottery_only") is True:
        stamped = (leg or {}).get(
            "signed_final_lottery_only_identity")
        if not isinstance(stamped, (list, tuple)) or \
                tuple(stamped) != signed_leg_identity(leg):
            return False
    if below_clean_floor(leg):
        return True
    # Exact completion recomputes lower bound from the signed
    # final probability. The category pool judged the gated
    # card calibrated chance. Judge the same basis here, so
    # that recomputation cannot walk a below floor final
    # onto a clean slip.
    probe = pool_basis_probe(leg, verdict)
    if probe is not None and below_clean_floor(probe):
        return True
    # Bound-price reprice must not switch the exception off:
    # favourable drift raising lb_ev above the floor at
    # booking still books the signed final on Lottery,
    # labelled. The stamp binds the analysed lb_ev that was
    # below the floor; exact identity above stops a copied
    # stamp on another leg switching it on.
    analysed = _num((leg or {}).get(
        "signed_final_lottery_only_analysed_lb_ev"))
    stamped_identity = (leg or {}).get(
        "signed_final_lottery_only_identity")
    # The stamp is atomic: analysed push-corrected lb_ev,
    # its basis and push snapshot, and the exact signed
    # identity travel together. A copied stamp on another
    # identity, or a legacy stamp with no identity, fails
    # closed on the drift path.
    return bool((leg or {}).get("signed_final_lottery_only")
                is True and analysed is not None
                and analysed < CLEAN_LB_FLOOR
                and isinstance(stamped_identity, (list, tuple))
                and tuple(stamped_identity)
                == signed_leg_identity(leg))


def stamp_signed_final_lottery_only(leg, verdict=None):
    """Stamp the Lottery-only label fields on a signed final
    below the clean floor. Returns True when stamped."""
    if not isinstance(leg, dict):
        return False
    if not signed_final_lottery_only(leg, verdict):
        # Legacy stamp repair: a pre-identity stamp on an
        # exact signed final currently below floor may be
        # rebound to this identity. Drift path stays closed.
        if not (leg.get("signed_final_lottery_only") is True
                and exact_signed_leg(leg, verdict)
                and below_clean_floor(leg)):
            return False
    # Point EV is never lb_ev: analysed stays None when the
    # lower bound is missing, so the drift path fails closed
    # while the Lottery-only label still prints.
    identity = list(signed_leg_identity(leg))
    prior = _num(leg.get(
        "signed_final_lottery_only_analysed_lb_ev"))
    if leg.get("signed_final_lottery_only") is True and \
            leg.get("signed_final_lottery_only_identity") == \
            identity and prior is not None:
        # Restamp after favourable drift preserves the
        # analysed snapshot; overwriting it would switch
        # the Lottery exception off on its own label refresh.
        leg["below_clean_floor"] = True
        leg["clean_floor_penalty_pts"] = \
            clean_floor_penalty_pts(leg)
        return True
    analysed = push_corrected_lb_ev(leg)
    basis_row = leg
    probe = pool_basis_probe(leg, verdict)
    if probe is not None:
        probe_lb = push_corrected_lb_ev(probe)
        if probe_lb is not None and (
                analysed is None or probe_lb < analysed):
            analysed = probe_lb
            basis_row = probe
    leg["signed_final_lottery_only"] = True
    leg["signed_final_lottery_only_analysed_lb_ev"] = analysed
    leg["signed_final_lottery_only_identity"] = identity
    leg["signed_final_lottery_only_lb_basis"] = basis_row.get(
        "lb_basis")
    leg["signed_final_lottery_only_p_push"] = _push_frac(basis_row)
    leg["below_clean_floor"] = True
    leg["clean_floor_penalty_pts"] = clean_floor_penalty_pts(
        basis_row)
    return True


def clean_lb_ok(category, leg):
    """True when a leg may sit on this category under the clean
    floor (Peter, 29 Dec 2026): clean slips admit lower-bound
    expected value down to minus 21.8 percent inclusive; below
    that, or with the value missing, the leg routes to Lottery
    only, subject to the Lottery fence. The already-booked
    Overnight record keeps its label-only exception because it
    cannot be unbooked. Label and penalty still print through
    below_clean_floor and clean_floor_penalty_pts wherever a
    below-floor leg lawfully ships."""
    if overnight_record_exempt(category, leg):
        return True
    if _cat(category) in LOTTERY_CATEGORIES:
        return True
    return not below_clean_floor(leg)


LOTTERY_ODDS_MIN = 1.10
LOTTERY_ODDS_MAX = 2.50
LOTTERY_CONF_MIN = 50.0
LOTTERY_LB_FLOOR = -0.35
BIND_DRIFT_MAX = 0.25
COHERENCE_MAX_PTS = 25.0


def _conf_pct(leg):
    chance = _pct((leg or {}).get("confidence"))
    if chance is None:
        chance = _pct((leg or {}).get("c_hat"))
    return None if chance is None else chance * 100.0


def story_aligned(leg):
    """Story aligned or aligned fall-through, the one definition
    (story_gate.is_aligned). A missing story module fails closed
    to the recorded flags, never to aligned-by-default."""
    if not isinstance(leg, dict):
        return False
    # Slip legs strip the story_fallthrough record, so the
    # recomputed definition cannot see a chosen fall-through.
    # The recorded aligned fall-through flag with no story
    # disagreement is the proof that travelled with the leg.
    # Without this, a story aligned lottery leg false failed
    # parity on the 23 Dec 2026 board.
    _sp = leg.get("story_pick") or {}
    if leg.get("story_aligned_fallthrough") is True and \
            leg.get("story_disagrees") is False and \
            str(leg.get("market") or "").strip().lower() == \
            str(_sp.get("market") or "").strip().lower() and \
            str(_sp.get("outcome") or "").strip():
        return True
    try:
        import story_gate
        return bool(story_gate.is_aligned(leg))
    except Exception:  # noqa: BLE001 - recorded flags stand
        if leg.get("story_aligned_fallthrough") is True:
            return True
        sp = leg.get("story_pick") or {}
        return bool(sp.get("market")) and \
            leg.get("story_disagrees") is False and \
            str(leg.get("market") or "").strip().lower() == \
            str(sp.get("market") or "").strip().lower() and \
            str(leg.get("outcome") or "").strip().lower() == \
            str(sp.get("outcome") or "").strip().lower()


def lottery_fence(leg, odds=None, verdict=None):
    """(ok, reasons) for the Lottery sanity fence at one price.

    odds defaults to the leg's analysed odds; at booking the
    bound price is judged, with lb_ev already repriced at that
    price by the caller. Missing odds, confidence, story or
    lb_ev fails closed: the fence admits only proven legs.
    Peter 30 Dec 2026 11:02pm WAT: an exact Arbiter signed
    final below the clean floor that also fails this fence is
    a named exception, never forced into Lottery; see
    signed_final_lottery_fence_exception."""
    reasons = []
    price = _num(odds) if odds is not None else _num(
        (leg or {}).get("odds"))
    if price is None or not (LOTTERY_ODDS_MIN <= price
                             <= LOTTERY_ODDS_MAX):
        reasons.append("lottery_odds_out_of_band")
    # Judge the gated card basis beside the signed final
    # basis. The pool read the card calibrated chance, so a
    # final probability recomputation cannot pass a fence
    # the card basis fails.
    probe = pool_basis_probe(leg, verdict)
    conf_values = [_conf_pct(leg)]
    lb_values = [push_corrected_lb_ev(leg)]
    if probe is not None:
        conf_values.append(_conf_pct(probe))
        lb_values.append(push_corrected_lb_ev(probe))
    conf = min(conf_values) \
        if all(value is not None for value in conf_values) else None
    if conf is None or conf < LOTTERY_CONF_MIN:
        reasons.append("lottery_confidence_below_50")
    # Story disagreement is a printed speculative label on the
    # Lottery (Peter, 23 Dec 2026), not a pool drain: the ticket
    # fills toward forty eligible selections second, after
    # 3 odds, and ranking already puts aligned legs first.
    lb_pc = min(lb_values) \
        if all(value is not None for value in lb_values) else None
    if lb_pc is None or lb_pc < LOTTERY_LB_FLOOR:
        reasons.append("lottery_lb_ev_below_floor")
    # Thin data excluded like every clean category (17 Dec 2026:
    # Lottery build lacked exclude_thin_data, so thin legs entered
    # by rank while better thin legs were cut elsewhere).
    if (leg or {}).get("thin_data") is not False \
            and not signed_final_lottery_only(leg, verdict):
        reasons.append("lottery_thin_data")
    return (not reasons), reasons


# rule-map: D37 effect=exclusion
def signed_final_lottery_fence_exception(leg, verdict=None,
                                         odds=None):
    """Named exception record, or None.

    Peter, 30 Dec 2026 11:02pm WAT, approved the
    recommendation: a signed final below the clean floor
    that also fails the Lottery fence is recorded as a
    named exception, never forced into Lottery and never
    placed clean, the Arbiter record is preserved, and the
    board ships if every other gate passes. Returns the
    exception record with the fence reasons that fired."""
    if not signed_final_lottery_only(leg, verdict):
        return None
    # rule-map: D37 effect=exclusion
    ok, reasons = lottery_fence(leg, odds=odds, verdict=verdict)
    if ok:
        return None
    return {
        # rule-map: D37 effect=exclusion
        "exception_code": "signed_final_lottery_fence_exception",
        "event_id": str((leg or {}).get("eventId")
                        or (leg or {}).get("event_id") or ""),
        "exact_identity": {
            "event_id": str((leg or {}).get("eventId")
                            or (leg or {}).get("event_id") or ""),
            "market": (leg or {}).get("market"),
            "specifier": (leg or {}).get("specifier") or "",
            "outcome": (leg or {}).get("outcome"),
        },
        "reasons": list(reasons),
        "arbiter_record_preserved": True,
        # rule-map: D37 effect=exclusion
        "board_ships_if_other_gates_pass": True,
    }


LOTTERY_LEG_CAP = 50


def signed_final_lottery_capacity_exception(
        leg, verdict=None, lottery_leg_count=None,
        lottery_sole_exact_leg_count=None):
    """Named exception record, or None.

    Gen1217 replay, 2 Jan 2027: sixty signed finals below the
    clean floor passed the Lottery fence and the Lottery
    ticket caps at fifty legs, every seated leg sole exact
    coverage. Ten finals had no lawful home: seating one
    would erase another signed final, break the fifty leg
    cap, or sit below floor on a clean slip, and a signed
    pick is never dropped or swapped. The overflow stands as
    this named exception with the capacity proof recorded,
    the Arbiter record preserved, and the board ships if
    every other gate passes. The proof is strict: the final
    is below the clean floor, passes the Lottery fence, and
    the ticket stands full at the cap with every leg sole
    exact coverage, so a final with any lawful seat, swap or
    displacement never takes this exception.
    """
    if not signed_final_lottery_only(leg, verdict):
        return None
    ok, _reasons = lottery_fence(leg, verdict=verdict)
    if not ok:
        return None
    if lottery_leg_count != LOTTERY_LEG_CAP \
            or lottery_sole_exact_leg_count != LOTTERY_LEG_CAP:
        return None
    event_id = str((leg or {}).get("eventId")
                   or (leg or {}).get("event_id") or "")
    return {
        "exception_code":
            "signed_final_lottery_capacity_exception",
        "event_id": event_id,
        "exact_identity": {
            "event_id": event_id,
            "market": (leg or {}).get("market"),
            "specifier": (leg or {}).get("specifier") or "",
            "outcome": (leg or {}).get("outcome"),
        },
        "reasons": ["lottery_capacity_full_sole_exact"],
        "lottery_leg_count": lottery_leg_count,
        "lottery_sole_exact_leg_count":
            lottery_sole_exact_leg_count,
        "arbiter_record_preserved": True,
        "board_ships_if_other_gates_pass": True,
    }


def coherence_gap_pts(leg):
    """Confidence minus recorded de-vigged implied, in points,
    or None when either number is unrecorded (unjudged here;
    missing proof is owned by the proof gates, not invented)."""
    conf = _conf_pct(leg)
    implied = _pct((leg or {}).get("implied_prob"))
    if conf is None or implied is None:
        return None
    return conf - implied * 100.0


def coherence_quarantined(leg):
    """True when confidence and de-vigged implied differ by more
    than 25 points either way: the leg never books that day."""
    gap = coherence_gap_pts(leg)
    return gap is not None and abs(gap) > COHERENCE_MAX_PTS + 1e-9


def coherence_unproven(leg):
    """True when no de-vigged implied probability is recorded, so
    coherence cannot be judged. Admission fails closed on it:
    deleting the field must not evade the quarantine."""
    return _pct((leg or {}).get("implied_prob")) is None


def _coherence_blocks(leg):
    return coherence_quarantined(leg) or coherence_unproven(leg)


def audit_block_reasons(leg, category=None, verdict=None):
    """Audit bars on every slip, Lottery included.

    Only NOT_SUPPORTED fences. WEAKLY_SUPPORTED, UNVERIFIABLE,
    missing and stale audit labels print and penalty-rank through
    gate and verifier labels; they are not supported-only fences.
    A suppressed edge claim still fences because the leg has no
    usable priced claim to rank or book.
    """
    reasons = []
    if (leg or {}).get("edge_suppressed"):
        reasons.append("edge_suppressed")
    # Lane 213, 25 Dec 2026: a signed Arbiter final carrying
    # NOT_SUPPORTED ranks behind cleaner legs with the label
    # printed. Booking parity never erases the final. Unsigned
    # rows keep the fence.
    # A distinct real verdict beside the leg is row
    # authority: forged parity provenance beside an unsigned
    # verdict still fences. A leg passed as its own verdict
    # is no verdict at all, so stored parity provenance
    # decides (lane 447, 25 Dec 2026).
    real_verdict = verdict if isinstance(verdict, dict) \
        and verdict is not leg else None
    if evidence_verdict_of(leg, real_verdict) == "NOT_SUPPORTED":
        # A1, lane 350: one exact identity definition. The
        # exact signed leg and a cross-market synthetic leg
        # are labelled and penalty-ranked, never audit
        # fenced at booking. An own-market synthetic leg,
        # including a copied stamp on a different outcome
        # or an unproven line, keeps the fence. The parity
        # record names the signed identity it is judged
        # against; alias spellings canonicalise to one
        # market, so spelling cannot walk around the fence.
        parity = (leg or {}).get("parity") \
            if isinstance((leg or {}).get("parity"), dict) else {}
        parity_verdict, _legacy_exact = _parity_verdict(leg or {})
        if real_verdict is not None:
            exact = exact_signed_leg(leg, real_verdict)
            cross_market = cross_market_synthetic(
                leg, real_verdict)
            if cross_market and parity_verdict is not None:
                # A parity record riding a signed cross-market
                # leg must agree with the real verdict: passing
                # record, stored signed provenance, stored
                # event and stored identity all bound to it.
                cross_market = bool(
                    parity.get("ok") is True
                    and arbiter_final(parity_verdict)
                    and _identity_matches(
                        parity_verdict, real_verdict))
        else:
            exact = exact_signed_leg(leg)
            # Cross-market exemption at booking readback needs
            # stored signed provenance, the stored verdict
            # event and a passing parity record. A legacy ok
            # record without provenance is never trusted for a
            # synthetic leg (lane 447, 25 Dec 2026).
            cross_market = bool(
                parity_verdict and parity.get("ok") is True
                and cross_market_synthetic(leg, parity_verdict))
        if not cross_market and not exact:
            reasons.append("audit_not_supported")
    return reasons


def _thin_fences(leg):
    """Thin data fences every leg except the exact signed
    final, judged by identity and never by a copied stamp
    alone (lane 350: a thin cross-market synthetic leg with
    a copied arbiter_final stamp passed booking parity
    while slip admission fenced it, so clean categories
    disagreed with the Lottery fence)."""
    return bool((leg or {}).get("thin_data")) \
        and not exact_signed_leg(leg)


def slip_admission_ok(category, leg, odds=None, verdict=None):
    """True when a leg may sit on this slip at this price: the
    clean lb_ev gate, the coherence quarantine on every slip,
    and the Lottery fence on the Lottery. The already-booked
    Overnight record keeps its label-only exception."""
    if overnight_record_exempt(category, leg):
        return True
    # Audit bars at booking: NOT_SUPPORTED fences an unsigned
    # leg on every slip, Lottery included, and ranks a signed
    # Arbiter final behind cleaner legs with the label printed
    # (lane 213, 25 December 2026). Thin data follows the same
    # signed scope below. The carried Overnight record above
    # is already booked and cannot be unbooked. Synthetic legs
    # from a signed fixture still fence through parity
    # evidence_floor only in its own market (A1 adopted
    # 25 December 2026); cross-market legs are labelled
    # and penalty-ranked, never audit-fenced.
    if audit_block_reasons(leg, category):
        return False
    if _thin_fences(leg):
        return False
    if _coherence_blocks(leg):
        return False
    probe = pool_basis_probe(leg, verdict)
    if probe is not None and _coherence_blocks(probe):
        return False
    if _cat(category) in LOTTERY_CATEGORIES:
        return lottery_fence(
            leg, odds=odds, verdict=verdict)[0]
    # Peter, 29 Dec 2026: below minus 21.8 percent routes to
    # Lottery only. Fresh Overnight is a clean category here;
    # only the already-booked record above is exempt. The
    # gated card basis the pool judged must clear the same
    # floor beside the signed final basis.
    return clean_lb_ok(category, leg) and (
        probe is None or clean_lb_ok(category, probe))


def admission_reasons(category, leg, odds=None, verdict=None):
    """Named admission failures for reports and drop records."""
    if overnight_record_exempt(category, leg):
        return []
    reasons = list(audit_block_reasons(leg, category))
    if _thin_fences(leg):
        reasons.append("thin_data")
    probe = pool_basis_probe(leg, verdict)
    if _coherence_blocks(leg) or (
            probe is not None and _coherence_blocks(probe)):
        reasons.append("coherence_quarantine")
    if _cat(category) in LOTTERY_CATEGORIES:
        reasons.extend(lottery_fence(
            leg, odds=odds, verdict=verdict)[1])
    elif not clean_lb_ok(category, leg) or (
            probe is not None
            and not clean_lb_ok(category, probe)):
        # Named so drop records say where the leg may go instead
        # of silently vanishing from the clean pool.
        reasons.append("below_clean_floor_lottery_only")
    return reasons


def proof_admission_reasons(category, leg, odds=None):
    """Admission reasons with missing proof named as proof.

    A leg removed because its lower bound value or its
    de-vigged implied probability never arrived is not a
    lawful fence removal, 30 Dec 2026: the Best 40 pools
    emptied that way while the shortfall read as a lawful
    short slip. The fence verdict is unchanged; only the
    named reason separates missing proof, a defect, from a
    truly below floor or truly quarantined leg."""
    reasons = admission_reasons(category, leg, odds=odds)
    if push_corrected_lb_ev(leg) is None:
        reasons = ["lb_proof_missing" if reason ==
                   "below_clean_floor_lottery_only" else reason
                   for reason in reasons]
        if "lb_proof_missing" not in reasons and \
                _cat(category) not in LOTTERY_CATEGORIES:
            reasons.append("lb_proof_missing")
    if coherence_unproven(leg):
        reasons = ["implied_proof_missing" if reason ==
                   "coherence_quarantine" else reason
                   for reason in reasons]
    return reasons


def bind_drift(leg, bound_odds):
    """(drift fraction, analysed odds, bound odds). Drift is
    |bound - analysed| / analysed; None when unpriceable."""
    analysed = _num((leg or {}).get("odds"))
    if analysed is None:
        analysed = _num(((leg or {}).get("parity") or {})
                        .get("analysed_odds"))
    bound = _num(bound_odds)
    if not analysed or analysed <= 0 or bound is None:
        return None, analysed, bound
    return abs(bound - analysed) / analysed, analysed, bound


def drift_flag(leg, bound_odds):
    """Flag name for drift at or above the flagging threshold.

    Peter, 24 Dec 2026: drift alone never drops an open selected
    market. The 0.25 threshold only names the flag: exactly
    25.0 percent is bind_drift_25pct, longer bound price is
    favourable, shorter bound price is adverse. All are kept."""
    drift, analysed, bound = bind_drift(leg, bound_odds)
    if drift is None:
        return None
    if abs(drift - BIND_DRIFT_MAX) <= 1e-9:
        return "bind_drift_25pct"
    if drift > BIND_DRIFT_MAX and bound > analysed:
        return "favourable_bind_drift"
    if drift > BIND_DRIFT_MAX and bound < analysed:
        return "adverse_bind_drift"
    return None


def drift_admission_ok(category, leg, bound_odds):
    """True when a bound price exists; drift magnitude never bars.

    Peter, 24 Dec 2026: an open selected market books at the
    current price however far it moved, with drift recorded and
    flagged. Only a missing analysed or bound price fails here,
    because there is no price to book at. Category is kept in
    the signature for callers; it no longer changes the answer."""
    drift, analysed, bound = bind_drift(leg, bound_odds)
    return drift is not None


def bound_admission_reason(category, leg, bound_odds):
    """Drop reason for a bound leg, or None when it may book.

    One judgement for the original bind and backfill binds.
    Drift magnitude is never a reason (Peter, 24 Dec 2026), and
    admission is judged at the analysed price so a moved price
    cannot rebuild the fence through band re-evaluation. A
    missing bound price, audit bars, coherence quarantine, thin
    data and the Lottery sanity fence at the bound price still refuse
    by their own names."""
    if overnight_record_exempt(category, leg):
        return None
    if _num(bound_odds) is None or _num((leg or {}).get("odds")) is None:
        return "bound_odds_missing"
    audit_reasons = audit_block_reasons(leg, category)
    if audit_reasons:
        return audit_reasons[0]
    if _coherence_blocks(leg):
        return "coherence_quarantine"
    probe = dict(leg or {})
    analysed = _num(probe.get("odds"))
    if _cat(category) in LOTTERY_CATEGORIES:
        # Lottery sanity fence is separate from drift and still
        # judges the bound price; drift alone never refuses.
        ensure_lb_fields(probe, odds=_num(bound_odds))
        if not lottery_fence(probe, odds=_num(bound_odds))[0]:
            return "lottery_fence"
        return None
    if slip_admission_ok(category, probe, odds=analysed):
        return None
    if "below_clean_floor_lottery_only" in admission_reasons(
            category, probe, odds=analysed):
        return "below_clean_floor_lottery_only"
    return "slip_admission_bound"



# Reader display names for canonical category keys. Lane 113:
# the below floor label prints the reader name the slip face
# carries, never the internal category key alone.
CATEGORY_DISPLAY_NAMES = {
    "single_pick": "Single Pick",
    "steady_2": "Double Pick",
    "double_pick": "Double Pick",
    "banker_treble": "Banker Treble",
    "singles_basket": "Singles Basket",
    "three_odds": "3 odds",
    "steady_5": "Steady 5",
    "bold_10": "Bold 10",
    "bold_20": "Bold 20",
    "long_50": "Long 50",
    "long_100": "Long 100+",
    "goal_rush": "Goal Rush",
    "corners_10": "Corners Rush 10",
    "lottery_ticket": "Lottery ticket",
    "three_odds_enhanced": "3.0 Odds Enhanced",
    "halves_10": "Halves 10",
    "clean_sheet": "Clean Sheet",
    "value_picks": "Value Picks",
    "ev_plus_six": "EV+ Six",
    "nonsenior": "NONSENIOR",
    "overnight": "Overnight",
    "xg_10": "xG 10",
    "feeling_lucky": "Feeling Lucky",
}


def reader_display_name(category):
    """Reader name for a category key or an already reader name."""
    key = _cat(category)
    if key in CATEGORY_DISPLAY_NAMES:
        return CATEGORY_DISPLAY_NAMES[key]
    return str(category)


def lottery_label(category, legs, display_name=None):
    """Face label when a slip carries legs below the former
    clean floor. Counts only those legs: a leg inside the
    minus 21.8 percent floor is not counted. The count is
    recomputed from the final legs; when the recomputation
    finds none but the shipped leg stamps still count some,
    the stamped count stands, because the audit judges both
    definitions and a label that vanishes while a stamp says
    below floor fails it. The label binds to display_name,
    the reader name the slip face actually prints, suffix
    included: on 25 December 2026 Halves 10 (6 legs), Singles
    Basket (separate codes) and Lottery ticket (21 legs)
    carried labels bound to the base name and failed the
    parity audit although the counts were right. Without a
    display name the category reader name binds. The
    full-words cautious value margin text stays: the shipped
    audit checks the label carries it, and the board writing
    scan bans the shorthand form."""
    legs = list(legs or [])
    negative = [l for l in legs if below_clean_floor(l)]
    count = len(negative)
    if not count:
        count = sum(1 for leg in legs
                    if isinstance(leg, dict)
                    and leg.get("below_clean_floor") is True)
    if not count:
        return None
    name = str(display_name or "").strip() \
        or reader_display_name(category)
    return ("%s: %d of %d leg(s) below the former clean floor "
            "(cautious value margin below minus 21.8 points per 100 staked, or cautious value margin missing), "
            "labelled with a ranking penalty, no edge claimed"
            % (name, count, len(legs)))


# One exact below floor label, whoever it names. A restamp
# removes every match before appending the current label, so
# an old name, an old count or a duplicate can never stand
# beside the exact label. A reshaped phrase that is not this
# exact form is left in place and fails the audit by name.
_FLOOR_LABEL_RE = re.compile(
    r"(?:[^.;]|\.(?=\d))*?: \d+ of \d+ leg\(s\) below the "
    r"former clean "
    r"floor \(cautious value margin below minus 21\.8 points "
    r"per 100 staked, or cautious value margin missing\), "
    r"labelled with a ranking penalty, no edge claimed")


def restamp_below_floor_note(note, category, display_name, legs):
    """One note string with exactly one exact below floor label.

    The label binds to display_name and its counts recompute
    from the final legs, so a rename, a split part or a leg
    change after the first stamp cannot leave a label naming
    another slip or counting other legs. Other note text is
    preserved. When no leg sits below the floor the label is
    removed and the rest of the note stands.
    """
    text = _FLOOR_LABEL_RE.sub("", str(note or ""))
    text = re.sub(r";\s*;", "; ", text)
    text = re.sub(r"\s+", " ", text).strip(" ;")
    label = lottery_label(category, legs,
                          display_name=display_name)
    if not label:
        return text
    if not text:
        return label
    joiner = " " if text.endswith((".", ";")) else "; "
    return text + joiner + label


def restamp_below_floor_notes(notes, category, display_name,
                              legs):
    """Notes list form of restamp_below_floor_note.

    Each entry keeps its boundary, entries emptied by removing
    an old label drop out, and the exact label appends once.
    """
    out = []
    for note in notes or []:
        cleaned = _FLOOR_LABEL_RE.sub("", str(note or ""))
        cleaned = re.sub(r";\s*;", "; ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ;")
        if cleaned:
            out.append(cleaned)
    label = lottery_label(category, legs,
                          display_name=display_name)
    if label:
        out.append(label)
    return out


def exact_floor_label_present(notes, category, name, legs):
    """True only for exactly one exact below floor label.

    Lane 110: the shipped audit used to accept the opening
    phrase alone, so a label with wrong counts, wrong
    threshold wording or wrong missing value wording passed
    while naming a different slip. Lane 113, after the lane
    111 review and its second review: exactly one exact
    label may stand in the notes, bound to the reader name
    the slip actually prints or that name before an achieved
    odds suffix, starting at a sentence boundary so ordinary
    notes before it neither swallow it nor hide inside its
    name. Any second sentence carrying the below former
    clean floor phrase, exact, contradictory or reshaped,
    fails, as does a stale label when no leg sits below the
    floor. Notes may arrive as a list of note strings or one
    joined string; list entries keep their boundaries. The
    below floor count is recomputed from the shipped legs,
    never read from a stamp the label writer also wrote.
    """
    legs = list(legs or [])
    below = sum(1 for leg in legs if below_clean_floor(leg))
    stamped = sum(1 for leg in legs
                  if isinstance(leg, dict)
                  and leg.get("below_clean_floor") is True)
    if isinstance(notes, (list, tuple)):
        text = ". ".join(
            str(note).strip().rstrip(".")
            for note in notes if str(note or "").strip())
    else:
        text = str(notes or "")
    phrase_count = len(re.findall(
        r"below the former clean floor", text))
    if not below and not stamped:
        return phrase_count == 0
    if phrase_count != 1:
        return False
    reader = str(name or "") or reader_display_name(category)
    # A slip record that still carries the internal key as
    # its name prints under the reader display name for that
    # key, so resolve the key before binding the label.
    reader = CATEGORY_DISPLAY_NAMES.get(_cat(reader), reader)
    names = {reader,
             re.sub(r" \(achieved [^)]*\)$", "", reader)}
    # The writers count below floor legs by two stamp
    # definitions beside this recomputation. A label whose
    # count matches either the recomputed count or the
    # stamped count on the shipped legs is exact in every
    # other part. Unifying the writers on one count
    # definition is named as a follow-up in the lane report,
    # and a count matching neither definition still fails.
    counts = {below, stamped} - {0}
    exact = (
        r"(?:^|[.;]\s+)(?:%s): (?:%s) of %d leg\(s\) below "
        r"the former clean floor \(cautious value margin "
        r"below minus 21\.8 points per 100 staked, or "
        r"cautious value margin missing\), labelled with a "
        r"ranking penalty, no edge claimed"
        r"(?=$|[.;]\s|[.;]$)"
        % ("|".join(re.escape(item) for item in names if item),
           "|".join(str(count) for count in sorted(counts)),
           len(legs)))
    return len(re.findall(exact, text)) == 1


def apply_clean_lb_filter(category, legs):
    """(kept, removed, label): legs failing slip admission drop
    (clean gate on clean slips; Lottery fence on the Lottery;
    coherence quarantine on every slip). Kept Lottery legs below
    the clean floor stay under the face label. The already-booked
    Overnight record is untouched."""
    legs = list(legs or [])
    # No blanket Overnight pass: slip_admission_ok exempts only
    # the already-booked record leg by leg, and a fresh Overnight
    # leg below the floor routes to Lottery only like any clean
    # category (Peter, 29 Dec 2026).
    kept = [l for l in legs if slip_admission_ok(category, l)]
    removed = [l for l in legs
               if not slip_admission_ok(category, l)]
    label = lottery_label(category, kept)
    return kept, removed, label


def leg_probability_truth_violations(leg):
    """One-probability-truth defects on a shipped slip leg.

    Verdicts were judged by coherence_gate; leg copies in slips
    were not, so a diverged confidence, a c_hat 0, a raw-basis EV
    or a stale lb_ev stamp shipped unproven (Slice A, 16 Dec).
    Same tolerances as coherence_gate: confidence fields within
    1 point, EV within 0.2 points of c_hat*odds + P(push) - 100.
    """
    out = []
    required=("confidence","c_hat","confidence_calibrated","ev_value","odds","lb_ev","lb_chance")
    vals={k:_num(leg.get(k)) for k in required}
    if any(v is None for v in vals.values()):
        out.append("proof_fields_missing_or_nonfinite")
    # Confidence fields are percent, including a true value at
    # or below 1 percent. A legacy fraction stamp is named from
    # its EV below, never silently converted.
    fields=[vals[k] for k in ("confidence","c_hat","confidence_calibrated") if vals[k] is not None]
    if any(x<=0 or x>100 for x in fields): out.append("probability_out_of_range")
    if len(fields)>1 and max(fields)-min(fields)>1.0: out.append("confidence_field_mismatch")
    c_hat=vals["c_hat"]
    if c_hat is not None and c_hat<=0: out.append("c_hat_zero_shipped")
    ev,odds=vals["ev_value"],vals["odds"]
    push=_push_pct(leg)
    if push<0 or push>100 or (c_hat is not None and c_hat+push>100.2): out.append("push_out_of_range")
    if ev is not None and c_hat is not None and odds:
        if leg.get("push_split_known") is False or abs(ev-(c_hat*odds+push-100))>0.2:
            out.append("ev_basis_mismatch")
            if 0<c_hat<=1 and abs(ev-(c_hat*100*odds+push-100))<=0.2:
                out.append("confidence_fraction_scale_legacy")
    lb_ev,lb_chance=vals["lb_ev"],vals["lb_chance"]
    if lb_chance is not None and not (0<=lb_chance<=1): out.append("lb_chance_out_of_range")
    if lb_ev is not None and lb_chance is not None and odds:
        _push_id = (_push_pct(leg) / 100.0
                    if leg.get("lb_basis") == LB_BASIS else 0.0)
        if abs(lb_ev-(lb_chance*odds+_push_id-1))>0.001: out.append("lb_ev_identity_mismatch")
    return out


def shippable_proof_ok(leg):
    """True when a leg carries complete probability proof (R31).

    A verdict leg with ev_value missing / push split unknown
    shipped on NONSENIOR at the 16 Dec rebuild and FAILed R31:
    the parity gate judged non-verdict legs only. Proof-missing
    legs ship on no slip, Lottery included (audit applies to
    every slip); the builder fills from the next admitted leg."""
    if not isinstance(leg, dict):
        return False
    if leg.get("push_split_known") is False:
        return False
    if _num(leg.get("ev_value")) is None:
        return False
    chance = _num(leg.get("c_hat"))
    if chance is None:
        chance = _num(leg.get("confidence"))
    return chance is None or chance > 0


def verdict_r25_ok(verdict):
    """True when a DNB/Double Chance verdict carries p_win/p_draw.

    Validator R25 FAILs (not WARNs) once the fixture ships on any
    slip, whatever market the slip leg bets: a DC verdict without
    structured probabilities shipped via Tier 1 Over 1.5 at the
    16 Dec rebuild. Such a fixture ships on no slip."""
    market = str((verdict or {}).get("market") or "").lower()
    if "double chance" not in market and "draw no bet" not in market \
            and market.strip() != "dnb":
        return True
    if _num((verdict or {}).get("p_win")) is not None \
            and _num((verdict or {}).get("p_draw")) is not None:
        return True
    if "double chance" not in market:
        return False
    if _num((verdict or {}).get("p_win")) is not None \
            or _num((verdict or {}).get("p_draw")) is not None:
        # A partial split never ships. It is a contradiction,
        # not a combined cover case.
        return False
    # Lane 110: the one combined cover route is the bound
    # stamp the validator checks, on an Arbiter final chosen
    # from the Oracle pick with both split fields absent. The
    # same definition judges slip admission and validation,
    # so the two fences cannot split. Any doubt fails closed.
    try:
        import validate_board
        errors, _cover = validate_board._dc_bound_cover_errors(
            verdict or {})
    except Exception:
        return False
    return not errors


def audit_shipped_legs(slips, verdicts):
    """Violations for shipped slips: no shipped leg absent from the
    verdicts without a passing parity record, no leg failing the
    clean gate on a clean slip (labelled or not), and Lottery /
    already-booked Overnight excluded legs only under their face
    label."""
    by_id = {}
    for v in verdicts or []:
        if isinstance(v, dict) and v.get("eventId"):
            by_id[str(v["eventId"])] = v
    violations = []
    for slip in slips or []:
        if not isinstance(slip, dict):
            continue
        # The Arbiter slip record carries key and display
        # fields beside the category and name fields other
        # writers use. Both shapes name the same slip, and
        # the audit must judge the label under its real name,
        # never under a placeholder.
        category = slip.get("category") or slip.get("key") \
            or slip.get("name") or "?"
        name = slip.get("name") or slip.get("display_name") \
            or slip.get("display") or category
        legs = slip.get("legs") or []
        # slips.json carries the face label in the singular "note"
        # string (build_report); the builder's internal form is a
        # "notes" list. Read both, or every labelled Lottery slip
        # false-fails R31 parity (15 Dec final board).
        notes = [str(n) for n in slip.get("notes") or []
                 if str(n or "").strip()]
        singular = str(slip.get("note") or "").strip()
        if singular and singular not in [
                note.strip() for note in notes]:
            notes.append(singular)
        label = lottery_label(category, legs, display_name=name)
        if not exact_floor_label_present(
                notes, category, name, legs):
            # Lane 110: the opening phrase alone proved
            # nothing. A label with wrong below floor counts,
            # a wrong total, wrong threshold wording or wrong
            # missing value wording passed while naming a
            # different slip. The exact generated label binds
            # the slip name, both counts, the threshold and
            # the missing value wording together.
            violations.append(
                "%s: legs below the former clean floor shipped "
                "without exactly one exact below clean "
                "floor label bound to its reader name. "
                "Expected label: %s" % (
                    name, label or "no label, because no leg "
                    "sits below the former clean floor"))
        for leg in legs:
            if not isinstance(leg, dict):
                continue
            match = "%s v %s" % (leg.get("home"), leg.get("away"))
            verdict = by_id.get(str(leg.get("eventId") or ""))
            if verdict is None:
                violations.append(
                    "%s: shipped leg %s has no verdict" % (name, match))
                continue
            # R31 parity ok alone never carries an audit
            # fenced shipped leg. The real verdict beside the
            # leg is row authority, so forged signed parity
            # beside an unsigned verdict violates here too.
            # The already-booked Overnight record keeps its
            # one named exception (lane 447, 25 Dec 2026).
            if not overnight_record_exempt(category, leg):
                for _audit_reason in audit_block_reasons(
                        leg, category, verdict=verdict):
                    violations.append(
                        "%s: shipped leg %s %s %r is audit "
                        "blocked (%s)"
                        % (name, match, leg.get("market"),
                           leg.get("outcome"), _audit_reason))
            if not is_verdict_leg(leg, verdict):
                record = leg.get("parity") or {}
                if not record.get("ok"):
                    violations.append(
                        "%s: shipped non-verdict leg %s %s %r lacks a "
                        "passing parity record (%s)"
                        % (name, match, leg.get("market"),
                           leg.get("outcome"),
                           ", ".join(record.get("reasons") or [])
                           or "parity absent"))
            for _viol in leg_probability_truth_violations(leg):
                violations.append(
                    "%s: shipped leg %s probability truth: %s"
                    % (name, match, _viol))
            # Judge the price that shipped: reprice lb_ev at the
            # bound odds on a copy, so an analysed-price stamp
            # cannot pass a bound price that breaks the gate.
            _bound = _num(leg.get("bound_odds"))
            if _bound is None:
                _bound = _num((leg.get("parity") or {})
                              .get("bound_odds"))
            _probe = dict(leg)
            if _bound is not None:
                ensure_lb_fields(_probe, odds=_bound)
            # Below the former clean floor ships labelled with
            # a ranking penalty since 24 Dec 2026. The label
            # check above is the remaining requirement.
            if _cat(category) != "overnight" and \
                    _coherence_blocks(leg):
                violations.append(
                    "%s: coherence quarantine leg shipped %s "
                    "(confidence %s, implied %s, gap %.1f pts)"
                    % (name, match, leg.get("confidence"),
                       leg.get("implied_prob"),
                       coherence_gap_pts(leg) or 0.0))
            if _cat(category) in LOTTERY_CATEGORIES:
                _ok, _reasons = lottery_fence(_probe, odds=_bound)
                if not _ok:
                    violations.append(
                        "%s: lottery fence leg shipped %s (%s)"
                        % (name, match, ", ".join(_reasons)))
    return violations
