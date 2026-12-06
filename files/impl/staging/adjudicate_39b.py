"""39Billion adjudication layer — Rules 0-7 of ADJUDICATION-METHODOLOGY.md.

New engine module (overnight close-out, item B, 5 Dec 2026). It answers a
different question from ``decide_pick``: given a *specific pick* (market +
price), a frozen odds record and a web cross-check record, is the pick KEEP or
MODIFY — and if MODIFY, to which market on the same fixture?

Design notes (all honest limits are recorded here, not hidden):
- The layer is pure stdlib and imports nothing from the batch drivers, so it
  can be imported without triggering their module-level I/O.
- The independent model probability (Rule 6) comes from the web record's
  transcribed model fields (preview/model sites), NOT from the engine's own
  grid — the engine's grid is the same model being checked, so it cannot be
  the independent check (scope Q1).
- The modal scoreline (Rule 5) comes from the web record's preview consensus
  — the source the adjudication itself used (scope Q6). An engine-grid modal
  (argmax of ``dc_grid``) is NOT wired here; the module accepts a modal from
  either source, but the replay feeds it the preview modal.
- AH model probabilities are NOT computed from a Poisson grid here (the
  arithmetic is not reliable enough to stand on); Rule 6 for AH relies on a
  stated fair price or a stated pick model probability in the web record.
- Tolerances are fixed constants below, set from the methodology's own worked
  examples (see each constant's comment), not tuned per fixture.

Rule order (first firing rule decides; Rule 0 is the default):
  Rule 2 (whitelist) -> Rule 4 (wrong side) -> Rule 5 (push/modal) ->
  Rule 1 (price too short for the line) -> Rule 3 (dominance) ->
  Rule 6 (value vs independent model) -> Rule 0 (KEEP).
"""

import math

# --- Tolerances (fixed; see module docstring) --------------------------------
# Rule 6: a pick is "clearly below break-even" when the independent model
# probability is more than 5 pts under the price's implied probability.
# Methodology examples: #31 model 76% vs implied 78% (2 pts) is "close enough
# to fair" -> KEEP; #39 model ~45% vs 54% needed (9 pts) is no value -> MODIFY.
RULE6_TOL_PTS = 5.0
# Rule 1: a line is "too short" when the book price is more than 0.05 below
# the model fair price for that line. #22 fair ~1.35-1.40 vs 1.27 (short by
# 0.08+) -> MODIFY; #23 book 1.39 vs fair ~1.34 (book pays MORE) -> KEEP;
# #14 book 1.59 vs fair ~1.62 (short by 0.03) -> KEEP.
RULE1_MARGIN = 0.05
# Rule 3: a dominating substitute at a price within 0.03 of the incumbent
# counts as "the same price". #12 team Over 1.5 @1.36 vs AH -1.0 @1.38.
SAME_PRICE_TOL = 0.03
# Rule 4: the models favour the other side when the favoured side's win %
# exceeds the backed side's by at least 10 pts. #20: home 43% vs away 32%
# (gap 11) -> MODIFY.
SIDE_GAP_PTS = 10.0
# Rule 5: a whole-number line is stepped down only when the outright-win
# probability P(goals >= N+1) is below 50% — i.e. the line needs the push to
# be more likely than not. #14 Over 3.5 is 51.5% -> KEEP; #4 P(>=4) ~37% ->
# MODIFY.
PUSH_WIN_THRESHOLD_PTS = 50.0

# --- Whitelist (methodology section 3: 17 families -> 16 canonical keys) ----
WHITELIST_FAMILIES = {
    "1x2", "double_chance", "draw_no_bet", "asian_handicap",
    "handicap_3way", "totals", "team_totals", "btts", "both_halves",
    "halves", "result_totals", "goal_bounds", "to_qualify", "corners",
    "second_half_goals", "excluded_number_of_goals",
}

# Rule 2: non-whitelisted family -> closest whitelisted market, same idea.
NON_WHITELIST_SUBSTITUTE = {
    "draw_or_gg": ("btts", "yes", None),  # Draw-or-GG -> plain BTTS Yes
}

# Win-requiring side markets for Rule 4. AH "+" lines are cushion markets
# (they win on a draw / narrow loss) and are NOT side-backing picks.
RULE4_FAMILIES = {"halves", "1x2"}

# --- Small numeric helpers ---------------------------------------------------

def mid(v):
    """Midpoint of a [lo, hi] range, or the value itself."""
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        return (float(v[0]) + float(v[1])) / 2.0
    return float(v)


def poisson_pmf(lam, k):
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def poisson_sf(lam, k):
    """P(X >= k) for Poisson(lam)."""
    return 1.0 - sum(poisson_pmf(lam, i) for i in range(k))


def lambda_for_over25(p):
    """Invert P(goals >= 3) = p to a Poisson lambda (binary search)."""
    lo, hi = 0.05, 12.0
    for _ in range(60):
        m = (lo + hi) / 2.0
        if poisson_sf(m, 3) < p:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2.0


def implied_pct(odds):
    return 100.0 / float(odds)


# --- Pick parsing ------------------------------------------------------------

def parse_pick(pick_39b, home, away):
    """Parse a SportyBet pick string into (family, side, line, identity).

    Identity is (family, side-or-outcome, line) — market name + outcome, never
    the sign in the description (methodology section 4.3).
    """
    market, _, outcome = pick_39b.partition(" | ")
    market = market.strip()
    outcome = outcome.strip()
    if market.startswith("Asian Handicap"):
        # outcome like "Away (+1.5)", "Home (-1.0)", "Away (-1.0)"
        side = "home" if outcome.startswith("Home") else "away"
        line = float(outcome[outcome.index("(") + 1:outcome.index(")")])
        return {"family": "asian_handicap", "side": side, "line": line,
                "identity": ["asian_handicap", side, line]}
    if market == "Over/Under":
        line = float(outcome.split()[1])
        return {"family": "totals", "side": "over", "line": line,
                "identity": ["totals", "over", line]}
    if market in ("Away or Over 2.5", "Home Team or Over 2.5"):
        side = "away" if market.startswith("Away") else "home"
        return {"family": "result_totals", "side": side + "_or_over25",
                "line": None,
                "identity": ["result_totals", side + "_or_over25", None]}
    if market == "Home Team to Win Either Half":
        return {"family": "halves", "side": "home", "line": None,
                "identity": ["halves", "home_win_either_half", None]}
    if market == "Away Team to Win Either Half":
        return {"family": "halves", "side": "away", "line": None,
                "identity": ["halves", "away_win_either_half", None]}
    if market == "Draw or GG":
        return {"family": "draw_or_gg", "side": "yes", "line": None,
                "identity": ["draw_or_gg", "yes", None]}
    if market == "Corners - Over/Under":
        line = float(outcome.split()[1])
        return {"family": "corners", "side": "over", "line": line,
                "identity": ["corners", "over", line]}
    if market.endswith(" Over/Under"):
        team = market[: -len(" Over/Under")]
        side = "home" if team == home else "away"
        line = float(outcome.split()[1])
        return {"family": "team_totals", "side": side, "line": line,
                "identity": ["team_totals", side, line]}
    if market == "Double Chance":
        return {"family": "double_chance", "side": "home_or_away",
                "line": None,
                "identity": ["double_chance", "home_or_away", None]}
    if market == "Both Halves Under 1.5":
        return {"family": "both_halves", "side": "no", "line": None,
                "identity": ["both_halves", "under15_no", None]}
    if market == "1X2":
        side = outcome.lower()
        return {"family": "1x2", "side": side, "line": None,
                "identity": ["1x2", side, None]}
    raise ValueError("unparseable pick: %r" % pick_39b)


# --- Prices ------------------------------------------------------------------

def ref_price(ref_odds, identity):
    """SportyBet price for a market identity from the frozen ref_odds map."""
    if not ref_odds:
        return None
    fam, side, line = identity
    if fam == "totals":
        return ref_odds.get("Over %s" % _fmt_line(line))
    if fam == "btts":
        return ref_odds.get("BTTS_Yes")
    if fam == "team_totals":
        return ref_odds.get("HomeOU15" if side == "home" else "AwayOU15")
    if fam == "corners":
        return ref_odds.get("CornersOver95")
    if fam == "both_halves":
        return ref_odds.get("BothHalvesU15_No")
    if fam == "double_chance":
        return ref_odds.get("DC_HomeAway")
    if fam == "1x2":
        return (ref_odds.get("1x2") or {}).get(
            {"home": "Home", "draw": "Draw", "away": "Away"}[side])
    if fam == "halves":
        return ref_odds.get("HomeWinEitherHalf_Yes" if side == "home_win_either_half"
                            else "AwayWinEitherHalf_Yes")
    if fam == "asian_handicap":
        return None  # AH prices are looked up by the caller via sportybet_exact
    return None


def _fmt_line(line):
    return ("%g" % line) if float(line) == int(line) else str(line)


def consensus_price(web, identity):
    """Web-consensus price for a market identity, if the web record has one."""
    for sub in (web.get("consensus_odds") or {}).get("substitutes", []):
        key = {"totals_over_2.5": ["totals", "over", 2.5],
               "totals_over_3.5": ["totals", "over", 3.5],
               "btts_yes": ["btts", "yes", None]}.get(sub.get("market"))
        if key == list(identity):
            return sub.get("odds") or mid([sub.get("low"), sub.get("high")])
    return None


def price_for(pick_rec, web, identity):
    """Best available price for a market: SportyBet ref odds, else consensus."""
    p = ref_price(pick_rec.get("ref_odds"), identity)
    if p is not None:
        return float(p), "sportybet"
    p = consensus_price(web, identity)
    if p is not None:
        return float(p), "web_consensus"
    return None, None


# --- Independent model probability for the pick's market (Rule 6 input) -----

def model_prob_pick(pick, web, pick_rec):
    """Independent model probability (%) for the pick's market, or None.

    Returns None when no independent model probability exists for this
    market — the rule then cannot fire and the pick stands (Rule 0). A
    missing model probability is NEVER treated as a zero.
    """
    m = web.get("model") or {}
    fam, side, line = pick["identity"]
    if fam == "totals":
        over25 = mid(m.get("over25_pct"))
        over35 = mid(m.get("over35_pct"))
        lam = mid(m.get("expected_total_goals"))
        if line == 2.5:
            return over25
        if line == 3.5:
            return over35
        if line == 3.0:
            # Refund-aware: P(>=4) + 0.5 * P(=3).
            if over25 is not None and over35 is not None:
                return over35 + 0.5 * (over25 - over35)
            return None
        if line == 2.0:
            # Refund-aware: P(>=3) + 0.5 * P(=2).
            if over25 is None:
                return None
            if lam is None:
                lam = lambda_for_over25(over25 / 100.0)
            return over25 + 50.0 * poisson_pmf(lam, 2)
        return None
    if fam == "btts":
        return mid(m.get("btts_pct"))
    if fam == "corners":
        # Empirical hit rate is the adjudication's primary corners evidence;
        # fall back to the model % range when no hit rate is recorded.
        hr = m.get("corners_hit_rate_pct")
        return float(hr) if hr is not None else mid(m.get("corners_over95_pct"))
    if fam == "both_halves":
        return mid(m.get("both_halves_no_pct"))
    if fam == "1x2":
        return mid(m.get("win_home_pct" if side == "home" else "win_away_pct"))
    if fam == "double_chance":
        d = mid(m.get("draw_pct"))
        return 100.0 - d if d is not None else None
    if fam == "result_totals":
        over25 = mid(m.get("over25_pct"))
        win = mid(m.get("win_home_pct" if side.startswith("home")
                        else "win_away_pct"))
        if over25 is None or win is None:
            return None
        # P(A or B) under independence.
        return win + over25 - win * over25 / 100.0
    if fam == "team_totals":
        lam = mid(m.get("exp_goals_home" if side == "home"
                        else "exp_goals_away"))
        if lam is None or line is None:
            return None
        # P(side scores > line): for a 1.5 line that is P(>= 2).
        return 100.0 * poisson_sf(lam, int(line) + 1)
    if fam == "asian_handicap":
        fp = m.get("fair_price_pick")
        if fp is not None:
            return 100.0 / float(fp)
        return mid(m.get("pick_model_pct"))
    return None


# --- Rule 1 / Rule 5 helpers (whole-number totals) ---------------------------

def _lambda_for(pick_rec, web):
    m = web.get("model") or {}
    lam = mid(m.get("expected_total_goals"))
    if lam is not None:
        return lam
    over25 = mid(m.get("over25_pct"))
    if over25 is not None:
        return lambda_for_over25(over25 / 100.0)
    return None


def outright_win_pct_totals(line, web, lam):
    """P(goals >= N+1) for a whole-number Over N line, in percent."""
    m = web.get("model") or {}
    over25 = mid(m.get("over25_pct"))
    over35 = mid(m.get("over35_pct"))
    if line == 2.0:
        if over25 is not None:
            return over25
        return 100.0 * poisson_sf(lam, 3) if lam else None
    if line == 3.0:
        if over35 is not None:
            return over35
        if over25 is not None and lam is not None:
            return over25 - 100.0 * poisson_pmf(lam, 3)
        return 100.0 * poisson_sf(lam, 4) if lam else None
    return None


def fair_price_over_line(line, web, lam):
    """Model fair price for a whole-number Over N line.

    fair = 1 / (P(win outright) + 0.5 * P(push)), with the push mass from a
    Poisson at the model expected total. Returns None if not computable.
    """
    m = web.get("model") or {}
    over25 = mid(m.get("over25_pct"))
    if over25 is None or lam is None:
        return None
    if line == 2.0:
        p_win = over25 / 100.0
    elif line == 3.0:
        over35 = mid(m.get("over35_pct"))
        if over35 is not None:
            p_win = over35 / 100.0
        else:
            p_win = over25 / 100.0 - poisson_pmf(lam, 3)
    else:
        return None
    p_push = poisson_pmf(lam, int(line))
    return 1.0 / (p_win + 0.5 * p_push)


# --- Rule 3 dominance ---------------------------------------------------------

def team_total_dominates_ah_minus1():
    """Scoreline-set check: team Over 1.5 wins on a strict superset of the
    scorelines where AH -1.0 pays in full (margin >= 2 implies the side
    scored >= 2; 2-1 wins the team total and only pushes the handicap)."""
    ah_full, tt_win = set(), set()
    for h in range(0, 6):
        for a in range(0, 6):
            if h - a >= 2:
                ah_full.add((h, a))
            if h >= 2:
                tt_win.add((h, a))
    return ah_full < tt_win  # strict subset: team total wins on strictly more


# --- Main adjudication ---------------------------------------------------------

def adjudicate(pick_rec, web):
    """Adjudicate one pick. Returns a dict with verdict, market, evidence.

    pick_rec: {n, eventId, home, away, pick_39b, quoted_odds,
               sportybet_odds (or None), ref_odds}
    web: one record from web_inputs.json.
    """
    pick = parse_pick(pick_rec["pick_39b"], pick_rec["home"], pick_rec["away"])
    trace = []
    # Price verification (section 1b): SportyBet's own odds first, else the
    # quoted price web-checked. The verified price is the one judged.
    verified = pick_rec.get("sportybet_odds")
    price = float(verified) if verified is not None else float(pick_rec["quoted_odds"])
    price_status = "sportybet_verified" if verified is not None else "web_checked"
    if verified is not None and abs(float(verified) - float(pick_rec["quoted_odds"])) >= 0.02:
        trace.append("price_drift: quoted %s vs SportyBet %s"
                     % (pick_rec["quoted_odds"], verified))
    base = {"n": pick_rec["n"], "eventId": pick_rec["eventId"],
            "home": pick_rec["home"], "away": pick_rec["away"],
            "pick_identity": pick["identity"], "price": price,
            "price_status": price_status,
            "missing": list(web.get("missing") or []),
            "conflicts": list(web.get("conflicts") or [])}

    def modify(rule, market_identity, odds, why):
        out = dict(base)
        out.update({"verdict": "MODIFY", "market": list(market_identity),
                    "odds": odds, "rule": rule, "reason": why,
                    "rule_trace": trace + [why]})
        return out

    def keep(rule, why):
        out = dict(base)
        out.update({"verdict": "KEEP", "market": list(pick["identity"]),
                    "odds": price, "rule": rule, "reason": why,
                    "rule_trace": trace + [why]})
        return out

    fam, side, line = pick["identity"]
    modal = web.get("modal_preview_score")
    m = web.get("model") or {}

    # Rule 2 — market not whitelisted: replace with closest whitelisted
    # market capturing the same idea; the game stays the same (Rule 7).
    if fam not in WHITELIST_FAMILIES:
        sub = NON_WHITELIST_SUBSTITUTE.get(fam)
        if sub is None:
            return modify("rule2_no_substitute", pick["identity"], price,
                          "Rule 2: market %s not whitelisted and no mapped "
                          "substitute exists" % fam)
        odds, _src = price_for(pick_rec, web, sub)
        return modify("rule2", sub, odds,
                      "Rule 2: %s is not whitelisted; closest whitelisted "
                      "market is %s at %s" % (fam, sub, odds))

    # Rule 4 — the models favour the other side: do not back the weaker side.
    win_h = mid(m.get("win_home_pct"))
    win_a = mid(m.get("win_away_pct"))
    if (fam in RULE4_FAMILIES or (fam == "asian_handicap" and line < 0)) \
            and win_h is not None and win_a is not None:
        favoured = "home" if win_h >= win_a else "away"
        gap = abs(win_h - win_a)
        if side != favoured and gap >= SIDE_GAP_PTS:
            if modal and modal[0] == modal[1] and modal[0] > 0:
                sub = ["btts", "yes", None]
                odds, _src = price_for(pick_rec, web, sub)
                return modify("rule4", sub, odds,
                              "Rule 4: models favour %s (%.0f%% vs %.0f%%) "
                              "but the pick backs %s; modal score %s fits "
                              "BTTS Yes" % (favoured, max(win_h, win_a),
                                            min(win_h, win_a), side, modal))
            return modify("rule4_no_substitute", pick["identity"], price,
                          "Rule 4: models favour %s by %.0f pts but no "
                          "fitting substitute market was found"
                          % (favoured, gap))

    # Rule 5 — push logic for whole-number lines (totals).
    lam = _lambda_for(pick_rec, web)
    if fam == "totals" and line is not None and float(line) % 1 == 0 \
            and modal is not None:
        modal_total = modal[0] + modal[1]
        if modal_total == int(line):
            p_out = outright_win_pct_totals(line, web, lam)
            if p_out is not None and p_out < PUSH_WIN_THRESHOLD_PTS:
                sub = ["totals", "over", line - 0.5]
                odds, _src = price_for(pick_rec, web, sub)
                return modify("rule5", sub, odds,
                              "Rule 5: modal score %s sits exactly on Over "
                              "%s and P(>=%s goals) is only %.1f%%; the "
                              "lower line turns the push into a win"
                              % (modal, _fmt_line(line), int(line) + 1, p_out))
            trace.append("Rule 5: modal total %s sits on Over %s but "
                         "P(>=%s goals) is %.1f%% (>= 50%%), so the push "
                         "is priced in — line stands"
                         % (modal_total, _fmt_line(line), int(line) + 1,
                            p_out if p_out is not None else -1))
    # Rule 5 (AH): a modal margin exactly on the line means the leg voids
    # rather than loses — recorded, not a verdict by itself.
    if fam == "asian_handicap" and modal is not None and line is not None:
        margin = (modal[0] - modal[1]) if side == "home" else (modal[1] - modal[0])
        # Push when the side's margin equals the handicap it must overcome:
        # line -1.0 pushes on a 1-goal win (margin 1 == -line); line +1.0
        # pushes on a 1-goal loss (margin -1 == -line).
        if margin == -line:
            trace.append("Rule 5 (AH): modal %s sits exactly on the %s line "
                         "— the leg pushes rather than loses" % (modal, line))

    # Rule 1 — price too short for the line (whole-number totals only, and
    # only when the modal scoreline sits on the line: that is where the push
    # mass makes the line's fair price bite. When the modal clears the line
    # the story, not the line price, decides — see #9.)
    if fam == "totals" and line is not None and float(line) % 1 == 0 \
            and modal is not None and (modal[0] + modal[1]) == int(line):
        fair = fair_price_over_line(line, web, lam)
        if fair is not None and price < fair - RULE1_MARGIN:
            sub = ["totals", "over", line + 0.5]
            odds, _src = price_for(pick_rec, web, sub)
            return modify("rule1", sub, odds,
                          "Rule 1: %s pays too little for Over %s "
                          "(fair ~%.2f); the next line up pays %s"
                          % (price, _fmt_line(line), fair, odds))
        if fair is not None:
            trace.append("Rule 1: price %s is fair for Over %s "
                         "(fair ~%.2f)" % (price, _fmt_line(line), fair))

    # Rule 3 — a better whitelisted substitute wins on strictly more
    # outcomes at the same (or better) price: AH -1.0 vs team Over 1.5.
    if fam == "asian_handicap" and line == -1.0:
        sub = ["team_totals", side, 1.5]
        sub_price, _src = price_for(pick_rec, web, sub)
        exp_goals = mid(m.get("exp_goals_home" if side == "home"
                              else "exp_goals_away"))
        if sub_price is not None and sub_price >= price - SAME_PRICE_TOL \
                and exp_goals is not None and exp_goals >= 2.0 \
                and team_total_dominates_ah_minus1():
            return modify("rule3", sub, sub_price,
                          "Rule 3: team Over 1.5 at %s wins on strictly more "
                          "scorelines than AH -1.0 at %s (2-1/3-2 win it "
                          "outright; the handicap only pushes there) and the "
                          "side is expected to score %.1f"
                          % (sub_price, price, exp_goals))

    # Rule 6 — value: independent model probability vs implied probability.
    model_pct = model_prob_pick(pick, web, pick_rec)
    if model_pct is not None:
        imp = implied_pct(price)
        if model_pct < imp - RULE6_TOL_PTS:
            sub = best_value_substitute(pick_rec, web, pick)
            if sub is not None:
                sub_id, sub_odds, sub_model, sub_imp = sub
                return modify("rule6", sub_id, sub_odds,
                              "Rule 6: model %.1f%% vs %.1f%% implied by %s "
                              "— no value; best-value whitelisted market is "
                              "%s (model %.1f%% vs %.1f%% implied at %s)"
                              % (model_pct, imp, price, sub_id, sub_model,
                                 sub_imp, sub_odds))
            return modify("rule6_no_substitute", pick["identity"], price,
                          "Rule 6: model %.1f%% vs %.1f%% implied — no "
                          "value, and no substitute market was found"
                          % (model_pct, imp))
        trace.append("Rule 6: model %.1f%% vs %.1f%% implied — fair"
                     % (model_pct, imp))
    else:
        trace.append("Rule 6: no independent model probability for this "
                     "market — cannot judge value, pick stands")

    # Rule 0 — KEEP (the default): whitelisted, price fair, story supports.
    return keep("rule0", "Rule 0: no modify rule fired — whitelisted, price "
                         "fair against the verified/web-checked price, "
                         "story supports the direction")


def best_value_substitute(pick_rec, web, pick):
    """Best whitelisted candidate by (model_prob - implied_prob) margin.

    Only candidates with BOTH an independent model probability and a price
    (SportyBet ref odds or web consensus) are considered. Returns
    (identity, odds, model_pct, implied_pct) or None.
    """
    m = web.get("model") or {}
    cands = []

    def add(identity, model_pct):
        if model_pct is None:
            return
        odds, _src = price_for(pick_rec, web, identity)
        if odds is None:
            return
        cands.append((identity, float(odds), float(model_pct),
                      implied_pct(odds)))

    over25 = mid(m.get("over25_pct"))
    over35 = mid(m.get("over35_pct"))
    add(["totals", "over", 2.5], over25)
    add(["totals", "over", 3.5], over35)
    add(["btts", "yes", None], mid(m.get("btts_pct")))
    add(["team_totals", "home", 1.5],
        100.0 * poisson_sf(mid(m.get("exp_goals_home")), 2)
        if mid(m.get("exp_goals_home")) is not None else None)
    add(["team_totals", "away", 1.5],
        100.0 * poisson_sf(mid(m.get("exp_goals_away")), 2)
        if mid(m.get("exp_goals_away")) is not None else None)
    add(["corners", "over", 9.5],
        m.get("corners_hit_rate_pct") or mid(m.get("corners_over95_pct")))
    add(["both_halves", "under15_no", None], mid(m.get("both_halves_no_pct")))
    add(["1x2", "home", None], mid(m.get("win_home_pct")))
    add(["1x2", "away", None], mid(m.get("win_away_pct")))
    d = mid(m.get("draw_pct"))
    add(["double_chance", "home_or_away", None],
        100.0 - d if d is not None else None)
    if not cands:
        return None
    # Best margin; never return the pick's own market.
    cands = [c for c in cands if list(c[0]) != list(pick["identity"])]
    if not cands:
        return None
    return max(cands, key=lambda c: c[2] - c[3])
