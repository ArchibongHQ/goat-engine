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

Pure and deterministic: no file, network or clock reads. A leg
whose origin is unknown, whose identity is incomplete, or
whose booking identity fault is named is excluded and counted
in the census, never dressed as another engine and never
invented. Oracle No bet contributes no Oracle leg and no
agreement leg.
"""
import copy
import math

CAP = 40
HALF = 20

CATEGORIES = ("oracle_best_40", "goat_best_40",
              "oracle_goat_best_40", "agreement_best_40",
              "arbiter_best_40")


def _num(value):
    """Finite number or None. Booleans are never numbers here."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def _identity(leg):
    return (str(leg.get("event_id")), leg.get("market"),
            leg.get("specifier") or "", leg.get("outcome"))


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
    value = leg.get("kickoff")
    return str(value) if value else "9999"


def _clean_leg(leg, engine, census):
    """One usable leg copy, or None with the exclusion counted.

    Origin must read exactly the pool engine, identity must be
    complete, odds and probability must be real numbers, and a
    named booking identity fault fails closed. Nothing is
    repaired by guessing.
    """
    if not isinstance(leg, dict):
        census["malformed"] += 1
        return None
    if leg.get("engine") != engine:
        census["unknown_origin"] += 1
        return None
    if not leg.get("event_id") or not leg.get("market") \
            or not leg.get("outcome"):
        census["malformed"] += 1
        return None
    if leg.get("booking_identity_fault"):
        census["identity_fault"] += 1
        return None
    odds, p = _num(leg.get("odds")), _num(leg.get("probability"))
    if odds is None or odds <= 1.0 or p is None \
            or not 0.0 < p < 1.0:
        census["malformed"] += 1
        return None
    out = copy.deepcopy(leg)
    out["event_id"] = str(leg["event_id"])
    out["specifier"] = leg.get("specifier") or ""
    out["odds"], out["probability"] = odds, p
    out["engine"] = engine
    return out


def _probability_key(leg):
    return (-leg["probability"], -_edge(leg), _kickoff(leg),
            leg["event_id"], _identity(leg))


def _ranked_probability(legs):
    return sorted(legs, key=_probability_key)


def _ranked_oracle(legs, census):
    """Oracle rank method exactly, unrankable excluded named."""
    rankable = []
    for leg in legs:
        missing = [name for name in
                   ("data_tier", "story_family", "p_stats", "delta_p")
                   if leg.get(name) is None
                   or (name != "story_family"
                       and _num(leg.get(name)) is None)]
        if leg.get("rankable") is False or missing:
            census["unrankable"] += 1
            continue
        rankable.append(leg)
    families = {}
    for leg in rankable:
        strength = _num(leg.get("story_strength"))
        if strength is not None:
            families.setdefault(leg["story_family"], []).append(strength)
    for values in families.values():
        values.sort()

    def percentile(leg):
        values = families.get(leg["story_family"]) or []
        strength = _num(leg.get("story_strength"))
        if strength is None or not values:
            return None
        below_or_equal = sum(1 for v in values if v <= strength)
        return below_or_equal / len(values)

    def key(leg):
        pct = percentile(leg)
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


def _row(legs, qualified, census, shortfall, notes):
    return {"legs": legs, "qualified": qualified,
            "census": census, "shortfall": shortfall,
            "notes": notes,
            "leg_identities": [_identity(leg) for leg in legs]}


def _shortfall(name, legs, pool_label, pool_count):
    if len(legs) >= CAP:
        return None
    return ("%s short: %d leg(s) from %s %d, cap %d is never "
            "a quota, none padded"
            % (name, len(legs), pool_label, pool_count, CAP))


def build_best40(engine_legs_by_fixture, final_picks):
    """Build the five Best 40 rows.

    Inputs: per fixture engine leg records in the slice 1
    persisted shape, each a dict with goat, oracle and
    agreement keys, and Arbiter final signed picks. Returns a
    dict keyed by category with legs, qualified pool count,
    census, shortfall reason or None, notes, and the leg
    identity set slice 4 alias binding reads.
    """
    fixtures = [row for row in (engine_legs_by_fixture or [])
                if isinstance(row, dict)]
    goat_census = {"unknown_origin": 0, "identity_fault": 0,
                   "malformed": 0, "no_bet": 0}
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
    ranked_goat = _ranked_probability(goat_legs)
    ranked_oracle = _ranked_oracle(oracle_legs, oracle_census)

    out = {}
    legs = ranked_oracle[:CAP]
    notes = []
    if oracle_census["unrankable"]:
        notes.append("%d Oracle leg(s) unrankable, excluded with "
                     "the reason named, never ranked on probability"
                     % oracle_census["unrankable"])
    out["oracle_best_40"] = _row(
        legs, len(ranked_oracle), dict(oracle_census),
        _shortfall("Oracle only Best 40", legs, "oracle pool",
                   len(ranked_oracle)), notes)

    legs = ranked_goat[:CAP]
    out["goat_best_40"] = _row(
        legs, len(ranked_goat), dict(goat_census),
        _shortfall("GOAT only Best 40", legs, "goat pool",
                   len(ranked_goat)), [])

    out["oracle_goat_best_40"] = _combined(ranked_oracle, ranked_goat,
                                           oracle_census, goat_census)
    out["agreement_best_40"] = _agreement(fixtures)
    out["arbiter_best_40"] = _arbiter(final_picks)
    return out


def _combined(ranked_oracle, ranked_goat, oracle_census, goat_census):
    """Oracle best 20 plus GOAT best 20, one leg per fixture.

    A shared fixture stays with the half where it ranks higher
    inside its own half. The losing half refills with its next
    best candidate that does not collide with a fixture already
    in the slip. No cross engine number is ever compared: rank
    position inside each half is the only comparison.
    """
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
    for event in shared:
        if oracle_rank[event] < HALF and goat_rank[event] < HALF:
            if oracle_rank[event] <= goat_rank[event]:
                oracle_keeps.add(event)
            else:
                goat_keeps.add(event)

    def fill(ranked, keeps, taken):
        legs = []
        for leg in ranked:
            if len(legs) >= HALF:
                break
            event = leg["event_id"]
            if event in taken:
                continue
            if event in (oracle_keeps | goat_keeps) \
                    and event not in keeps:
                continue
            legs.append(leg)
            taken.add(event)
        return legs

    taken = set()
    oracle_half = fill(ranked_oracle, oracle_keeps, taken)
    goat_half = fill(ranked_goat, goat_keeps, taken)
    legs = oracle_half + goat_half
    census = {"oracle_pool": len(ranked_oracle),
              "goat_pool": len(ranked_goat),
              "oracle_half": len(oracle_half),
              "goat_half": len(goat_half),
              "shared_fixtures": len(oracle_keeps | goat_keeps),
              "oracle_unrankable": oracle_census["unrankable"]}
    short_parts = []
    if len(oracle_half) < HALF:
        short_parts.append(
            "oracle half short: %d of %d from oracle pool %d"
            % (len(oracle_half), HALF, len(ranked_oracle)))
    if len(goat_half) < HALF:
        short_parts.append(
            "goat half short: %d of %d from goat pool %d"
            % (len(goat_half), HALF, len(ranked_goat)))
    shortfall = ("Oracle and GOAT Best 40 short: "
                 + "; ".join(short_parts)
                 + ", none padded across engines"
                 if short_parts else None)
    return _row(legs, len(ranked_oracle) + len(ranked_goat),
                census, shortfall, [])


def _agreement(fixtures):
    """Exact agreement only, weaker probability first."""
    census = {"exact": 0, "near_excluded": 0, "oracle_no_bet": 0,
              "goat_no_bet": 0, "unknown_origin": 0,
              "identity_fault": 0, "malformed": 0}
    legs = []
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
            continue
        census["exact"] += 1
        detail = row.get("agreement") or {}
        leg = dict(oracle)
        leg["engine"] = "agreement"
        leg["goat_probability"] = goat["probability"]
        leg["oracle_probability"] = oracle["probability"]
        leg["agreement_gap"] = abs(goat["probability"]
                                   - oracle["probability"])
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

    legs = sorted(legs, key=key)[:CAP]
    notes = []
    if census["near_excluded"]:
        notes.append("%d near agreement fixture(s) excluded, "
                     "exact identity only, never padded"
                     % census["near_excluded"])
    return _row(legs, census["exact"], census,
                _shortfall("Oracle and GOAT Agreement 40", legs,
                           "exact agreement pool from oracle pool",
                           census["exact"]),
                notes)


def _arbiter(final_picks):
    """Arbiter final signed selections only, probability first."""
    census = {"unknown_origin": 0, "identity_fault": 0,
              "malformed": 0,
              "chosen_engine_split": {"goat": 0, "oracle": 0}}
    legs = []
    for pick in final_picks or []:
        if not isinstance(pick, dict) \
                or pick.get("source") != "arbiter_final":
            census["unknown_origin"] += 1
            continue
        leg = dict(pick)
        leg["engine"] = "arbiter"
        clean = _clean_leg(leg, "arbiter", census)
        if clean:
            legs.append(clean)
    pool = len(legs)
    legs = _ranked_probability(legs)[:CAP]
    for leg in legs:
        chosen = leg.get("chosen_engine")
        if chosen in census["chosen_engine_split"]:
            census["chosen_engine_split"][chosen] += 1
    return _row(legs, pool, census,
                _shortfall("Arbiter Best 40", legs,
                           "arbiter final pool", pool), [])
