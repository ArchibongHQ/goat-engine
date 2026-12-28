"""Corners pricing (Batch C, F-313): negative-binomial Over lines.

Why not plain Poisson: corners cluster -- one corner begets another in
the same passage of play -- so the count spread is wider than Poisson
allows (variance locked to the mean). The literature prices corners
with a negative binomial / compound Poisson (Yip, Zou, Hung & Yiu 2021,
arXiv:2112.13001, 20,190 matches: measured corners variance/mean ratio
1.1856; the same ratio the story selector already carries as
COUNT_VARIANCE_RATIO["corners"]). The batch drivers priced corners with
plain Poisson on a fixed line set (team 3.5/4.5, total 7.5/8.5/9.5);
this module prices EVERY offered Over line with the NB law.

Team expectation is multiplicative, per the corner-model literature:
corner-winning rate x opponent corner-conceding rate / league mean,
shrunk toward the per-league mean, then split by the measured home
advantage (+0.95 corners/match, goat_scoring CORNER_HOME_ADVANTAGE;
total unchanged). Mu refit 11 Dec 2026 after the Batch C proof failed
(picks ROI -15.5%, Brier worse than implied, fair CLV -6.54%): last-5
rates blended with the season corner average (longer window), stronger
shrinkage n/(n+15), per-league prior when recorded, expectation blended
85% toward the bookie-implied mu inverted from de-vigged offered lines
(model-vs-market blend; winner's-curse guard), raw edge capped at
8pts for selectability (see selectable). Re-proof on held-out 9-10 Dec:
calibration bins within 5pts (was 16.6), Brier 0.2080 vs implied
0.2070, picks ROI -4.4%, fair CLV -7.2% -- the proof bar still FAILS
and that calibration history stays printed on the board/report.
Peter decision 16 Dec 2026 09:23 WAT supersedes the flag-OFF rule:
"Do not flag off, activate corners. Most fixtures come with corner
data. We have the data, so it should be booked." Corners are ON
permanently (default on, see flag_on) and booking is not blocked by
the unmet proof bar; the bar now governs only the honest
"promoted" label, never selectability. Either team under 3 matches
quarantines the fixture (rule 23,
CORNER_MIN_SAMPLE) -- no candidates, never an invented rate. Game-state
standardisation lives in corners_model.py and applies upstream when
state-mix data exists; it is not re-implemented here.

Over lines only: a corners Under is Under-direction and banned by
rule 17, exactly as the existing drivers treat it. A priced line is
selectable (in_set) when the rates are verified, the line passes the
distance rule, the raw probability clears the 40% floor (Batch A) and
the raw edge is positive, judged before the corner and low-line
discounts. Those discounts still show in confidence and calibrated
edge, where they rank and label the leg. They no longer fence it:
stacked on the 85% bookie blend they made a positive calibrated edge
nearly impossible, so priced lines recorded no best line and the
Corners slip emptied from 17 Dec 2026 (probe 24 Dec 2026: Borneo
away Over 2.5, raw edge +0.7 points, value edge -9.1, in_set false).
Lines failing the gate are still priced and recorded -- coverage
(market_coverage.py) distinguishes priced from selectable.

Rollout is flag-gated (GOAT_BATCHC_CORNERS_NB) like the Phase 1 /
D-27 family rollouts, but the default is ON permanently (Peter
16 Dec 2026 09:23 WAT): unset or 1/true/yes, drivers call
price_corners(); only an explicit 0/false/no/off (kill switch)
restores the old Poisson block byte-identical.
"""

import json
import math
import os
import re

import goat_scoring as gs

__all__ = [
    "VARIANCE_RATIO", "LEAGUE_MEAN_PER_TEAM", "CONFIDENCE_FLOOR",
    "PROOF_BAR", "enabled", "flag_on", "proof_bar_passes",
    "recorded_proof_passes", "slip_allowed", "nb_over_prob",
    "distance_line", "low_line_penalty_pts", "distance_selectable",
    "selectable",
    "team_expectations", "price_corners", "price_all_corner_markets",
]

# Yip et al. 2021 measured corners variance/mean (story_selector
# COUNT_VARIANCE_RATIO["corners"] / CORNERS_VR_START). Starting value,
# re-fit per league on scored corners via the existing A4 gate.
VARIANCE_RATIO = 1.35  # refit grid 11 Dec (was Yip 1.1856)
LEAGUE_MEAN_PER_TEAM = 4.75  # story_selector LEAGUE_DEFAULTS["corners"]
CONFIDENCE_FLOOR = 40.0      # Batch A selection floor
SHRINKAGE_K = 15.0           # mu refit: n/(n+k), was n/(n+5)
SEASON_BLEND = 0.5           # weight on season corner average vs last-5
BOOKIE_MU_BLEND = 0.85       # expectation blend toward bookie-implied mu
EDGE_CAP_PTS = 8.0           # winner's-curse cap, on the raw edge
# Slice 4 P0 (13 Dec board audit): venue rates are partial-pooled
# toward the team's overall rate with weight nv/(nv+K) -- a 5-match
# venue sample moves the rate most of the way, never all of it.
VENUE_POOL_K = 3.0
# Distance/low-line penalty: 4 confidence points per rung the line
# sits below the distance line (largest offered line under mu, the
# story selector's V-L1 convention), capped at 12. Same magnitude as
# the corner -4 by definition, not a fitted parameter; it exists so a
# trivially low team line (Over 2.5 at mu 5.5) cannot win on raw
# probability alone, and it applies even when the Phase 2 story-first
# flag removes the corner -4 / V-L1 exclusion for corners.
LOW_LINE_PENALTY_PER_RUNG = 4.0
LOW_LINE_PENALTY_CAP = 12.0
# Rate plausibility bound (rate_quarantine corners_pg): a per-game
# average above 15 is corruption, quarantined never used.
RATE_MAX_PG = 15.0
# NB promotion proof bar (11 Dec refit failed it: held-out ROI -4.4%,
# fair CLV -7.2%, Brier 0.2080 vs implied 0.2070). Since Peter's
# 16 Dec 2026 09:23 WAT decision the bar no longer gates booking:
# corners are ON and booked, and the bar governs only the honest
# "promoted" label (calibration history printed, claimed edge not
# real until every leg passes on >=7 held days). Shadow rows stay
# record-only regardless of the flag.
PROOF_BAR = {"held_days_min": 7, "brier_lte_implied": True,
             "roi_pct_min": 0.0, "fair_clv_pct_min": 0.0}

_TOTAL_MARKET = "Corners - Over/Under"
_TEAM_MARKETS = (("home", "Home Team Total Corners"),
                 ("away", "Away Team Total Corners"))
_OVER_RE = re.compile(r"^Over\s+(\d+(?:\.\d+)?)$")


def flag_on(env=None):
    """GOAT_BATCHC_CORNERS_NB, default ON permanently (Peter
    16 Dec 2026 09:23 WAT: activate corners, most fixtures carry
    corner data, corners should be booked). Unset, empty or
    1/true/yes/on is ON; only an explicit 0/false/no/off is the
    kill switch. Scheduled runs also export =1 explicitly."""
    src = os.environ if env is None else env
    return str(src.get("GOAT_BATCHC_CORNERS_NB", "")).strip().lower() \
        not in ("0", "false", "no", "off")


def enabled():
    """True when the Batch C NB corners pricing may be used."""
    return flag_on()


def proof_bar_passes(held_days=None, brier=None, brier_implied=None,
                     roi_pct=None, fair_clv_pct=None):
    """True only when every NB promotion leg passes (see PROOF_BAR).
    Missing metrics fail closed -- an unmeasured leg is not a pass."""
    vals = (held_days, brier, brier_implied, roi_pct, fair_clv_pct)
    # Slice F BLOCK fix: bool/str/NaN/inf fail closed; held days is
    # a whole-number count.
    if any(not isinstance(v, (int, float)) or isinstance(v, bool)
           or not math.isfinite(v) for v in vals):
        return False
    if not float(held_days).is_integer():
        return False
    return (held_days >= PROOF_BAR["held_days_min"]
            and brier <= brier_implied
            and roi_pct >= PROOF_BAR["roi_pct_min"]
            and fair_clv_pct >= PROOF_BAR["fair_clv_pct_min"])


# Recorded proof: raw held-out metrics in corners_proof.json beside
# this module (or GOAT_CORNERS_PROOF_FILE), as {"corners_proof":
# {held_days, brier, brier_implied, roi_pct, fair_clv_pct}} or flat.
# No such file exists until the bar is measured passing, so the
# gate fails closed by default. A recorded boolean is never proof:
# the bar is recomputed from the raw metrics every time.
PROOF_FILE_ENV = "GOAT_CORNERS_PROOF_FILE"
_DEFAULT_PROOF_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "corners_proof.json")


def recorded_proof_passes(env=None, proof=None):
    """True only when a recorded proof recomputes as passing
    PROOF_BAR. Missing/corrupt/boolean-only records fail closed.
    Labelling only since 16 Dec 2026: this drives the honest
    "promoted" claim, it never blocks booking (see slip_allowed)."""
    record = proof if isinstance(proof, dict) and proof else None
    if record is None:
        src = os.environ if env is None else env
        path = str(src.get(PROOF_FILE_ENV) or _DEFAULT_PROOF_FILE)
        try:
            with open(path) as fh:
                record = json.load(fh)
        except Exception:  # noqa: BLE001 gate fails closed
            return False
    if isinstance(record, dict) and isinstance(
            record.get("corners_proof"), dict):
        record = record["corners_proof"]
    if not isinstance(record, dict):
        return False
    return proof_bar_passes(
        held_days=record.get("held_days"), brier=record.get("brier"),
        brier_implied=record.get("brier_implied"),
        roi_pct=record.get("roi_pct"),
        fair_clv_pct=record.get("fair_clv_pct"))


def slip_allowed(env=None, proof=None):
    """The one corners slip gate. Peter decision 16 Dec 2026
    09:23 WAT supersedes the flag-OFF / proof-bar gate: corners
    are ON permanently and booked (most fixtures carry corner
    data), so the gate is the flag alone (default ON, explicit
    0/false/no/off kill switch). The proof bar is NOT a booking
    condition any more; `proof` is accepted for callers that also
    compute the honest promotion label via recorded_proof_passes,
    and the failed calibration history (ROI -4.4%, fair CLV -7.2%,
    Brier 0.2080 vs implied 0.2070) stays printed. Every duplicate
    path (board_gate, slip_builder, p0_live, validate_board)
    delegates here."""
    return flag_on(env)


def distance_line(mu, offered_lines):
    """Largest offered line under mu (story V-L1 convention); the
    smallest offered line when none sits under mu; None if no lines."""
    lines = sorted({float(x) for x in (offered_lines or [])
                    if isinstance(x, (int, float))})
    if not lines:
        return None
    under = [x for x in lines if x < float(mu)]
    return max(under) if under else min(lines)


def _rungs_below_distance(mu, line, offered_lines=None):
    lines = sorted({float(x) for x in (offered_lines or [])
                    if isinstance(x, (int, float))})
    dist = distance_line(mu, lines) if lines else None
    if dist is None:
        # No ladder known: one rung per whole corner below mu-1.
        return max(0.0, (float(mu) - 1.0) - float(line))
    if float(line) >= dist:
        return 0.0
    if float(line) in lines:
        return float(lines.index(dist) - lines.index(float(line)))
    return max(0.0, dist - float(line))


def low_line_penalty_pts(mu, line, offered_lines=None):
    """Confidence penalty (points) for a line below the distance
    line. Zero at/above the distance line, growing per rung below."""
    return min(LOW_LINE_PENALTY_CAP,
               LOW_LINE_PENALTY_PER_RUNG
               * _rungs_below_distance(mu, line, offered_lines))


def distance_selectable(mu, line, offered_lines=None):
    """V-L1 distance rule for corners, flag-independent: a line more
    than one rung below the distance line is priced/recorded but
    never selectable (anti-trivial guard)."""
    return _rungs_below_distance(mu, line, offered_lines) <= 1.0


def selectable(rates_verified, distance_ok, raw_prob_pct,
               raw_edge_pts, ev_pts=None):
    """The one corners in_set gate (24 Dec 2026 funnel fix).

    Judged on the raw model probability and raw edge, before the
    corner discount and low-line penalty. Those discounts are a
    ranking and labelling input (confidence, calibrated edge), not
    a second fence: counted in both places they emptied the slip.
    Verified rates and the distance rule still gate, the raw
    probability still clears the 40% floor, a negative raw edge is
    still not selectable, and the winner's-curse cap still applies,
    now on the raw edge. Point expected value is recorded on the
    candidate (ev_pts) and ranked downstream; it is not a fence
    here, because the clean-slip lower-bound floor already judges
    it once, unchanged. ``ev_pts`` is accepted so callers pass the
    full Borneo shape and the basis stays explicit."""
    return bool(rates_verified and distance_ok
                and raw_prob_pct >= CONFIDENCE_FLOOR
                and 0.0 < raw_edge_pts <= EDGE_CAP_PTS)


def nb_over_prob(mu, line, variance_ratio=VARIANCE_RATIO):
    """Negative-binomial (P(count > line), P(count == line)).

    var = mu * variance_ratio, so size r = mu / (VR - 1) and the
    success prob p = 1 / VR. Whole lines carry push mass; half lines
    return push 0.0. VR <= 1 collapses to Poisson.
    """
    mu = float(mu)
    line = float(line)
    if mu <= 0:
        return 0.0, 0.0
    whole = int(math.floor(line))
    if variance_ratio <= 1.0:
        pmf = math.exp(-mu)
        cdf = pmf
        for k in range(1, whole + 1):
            pmf *= mu / k
            cdf += pmf
        push = pmf if line == whole else 0.0
        return max(0.0, 1.0 - cdf), push
    r = mu / (variance_ratio - 1.0)
    p = 1.0 / variance_ratio
    # P(X=0) = p^r; recurrence P(k+1) = P(k) * (k+r)/(k+1) * (1-p).
    pmf = p ** r
    cdf = pmf
    for k in range(0, whole):
        pmf *= (k + r) / (k + 1.0) * (1.0 - p)
        cdf += pmf
    push = pmf if line == whole else 0.0
    return max(0.0, min(1.0, 1.0 - cdf)), push


def _verified_rows(d):
    """Per-match rows that may carry a corners rate: usable, corners
    not excluded for that match, finite for+against counts. Anything
    else is unverified and never averaged in (13 Dec audit: live mu
    came from unverified last-5 rows)."""
    rows = []
    for x in (d or {}).get("per_match") or []:
        if not isinstance(x, dict) or x.get("usable") is False:
            continue
        if "corners" in (x.get("excluded_families") or []):
            continue
        f, a = x.get("corners_for"), x.get("corners_against")
        if not (isinstance(f, (int, float))
                and isinstance(a, (int, float))
                and 0 <= f <= 30 and 0 <= a <= 30):
            continue
        rows.append(x)
    return rows


def _side_rates(ngr, side):
    """Verified (for, against) rates for one side, or None.

    Returns a dict: f/a rates, n = verified row count (never the
    inflated matches_with_data), prior, verified (for AND against
    measured), venue_n, source. Venue rows (team_side == side) are
    partial-pooled toward the overall rate, so a home team's rate is
    mostly its home rate and an away team's mostly its away rate --
    the overall average alone overrated away sides (13 Dec audit).
    Season-average fallback carries no against rate: against stays
    None (league prior downstream), verified=False, never invented
    as against=for."""
    d = (ngr or {}).get(side) or {}
    prior = (d.get("corners") or {}).get("league_mean_prior")
    prior = prior if isinstance(prior, (int, float)) \
        and 2.0 < prior < 8.0 else None
    rows = _verified_rows(d)
    if rows:
        f = sum(x["corners_for"] for x in rows) / len(rows)
        a = sum(x["corners_against"] for x in rows) / len(rows)
        if f <= RATE_MAX_PG and a <= RATE_MAX_PG:
            _saf_block = d.get("season_average_fallback") or {}
            if _saf_block.get("as_of_status") == \
                    "stale_at_or_after_kickoff":
                _saf_block = {}
            saf = _saf_block.get("corner_kicks") or {}
            if isinstance(saf.get("avg"), (int, float)) \
                    and saf["avg"] <= RATE_MAX_PG:
                sn = saf.get("matches") or 9
                f = (f * len(rows) + SEASON_BLEND * sn * saf["avg"]) / \
                    (len(rows) + SEASON_BLEND * sn)
            venue = [x for x in rows if x.get("team_side") == side]
            if venue:
                w = len(venue) / (len(venue) + VENUE_POOL_K)
                f = w * (sum(x["corners_for"] for x in venue)
                         / len(venue)) + (1.0 - w) * f
                a = w * (sum(x["corners_against"] for x in venue)
                         / len(venue)) + (1.0 - w) * a
            return dict(f=f, a=a, n=len(rows), prior=prior,
                        verified=True, venue_n=len(venue),
                        source="per_match_verified")
        # Implausible average: quarantined, fall through to labelled
        # sources rather than pricing on corruption.
    # F-335 fallback: lastxextended -> season labelled (provenance in gs)
    f, a, n, src = gs._ng_side_rates(d, "corners")
    if f is None or f > RATE_MAX_PG \
            or (a is not None and a > RATE_MAX_PG):
        return None
    return dict(f=f, a=a, n=int(n), prior=prior,
                verified=a is not None, venue_n=0, source=src)


def team_expectations(ngr, league_mean=LEAGUE_MEAN_PER_TEAM):
    """Expected corners per team from verified venue+against rates.

    Multiplicative winning x conceding / league mean (against falls
    back to the league prior only when unmeasured, flagged
    rates_verified=False), shrunk n/(n+15) toward the per-league
    mean, then the measured home-advantage venue split. None when
    either team's verified sample is under CORNER_MIN_SAMPLE."""
    home = _side_rates(ngr, "home")
    away = _side_rates(ngr, "away")
    if home is None or away is None:
        return None
    n = min(home["n"], away["n"])
    if n < gs.CORNER_MIN_SAMPLE:
        return None
    priors = [x for x in (home["prior"], away["prior"]) if x]
    if priors:
        league_mean = sum(priors) / len(priors)
    w = n / (n + SHRINKAGE_K)
    raw_h = home["f"] * (away["a"] if away["a"] is not None
                         else league_mean) / league_mean
    raw_a = away["f"] * (home["a"] if home["a"] is not None
                         else league_mean) / league_mean
    lam_h = w * raw_h + (1.0 - w) * league_mean
    lam_a = w * raw_a + (1.0 - w) * league_mean
    lam_h, lam_a = gs.corner_venue_adjust(lam_h, lam_a)
    lam_h = max(0.1, lam_h)
    lam_a = max(0.1, lam_a)
    return {"home": lam_h, "away": lam_a, "total": lam_h + lam_a,
            "n": n,
            "rates_verified": bool(home["verified"]
                                   and away["verified"]),
            "venue_n": {"home": home["venue_n"],
                        "away": away["venue_n"]},
            "rate_sources": {"home": home["source"],
                             "away": away["source"]}}


def _devig_pair(over_odds, under_odds):
    inv_o, inv_u = 1.0 / over_odds, 1.0 / under_odds
    return inv_o / (inv_o + inv_u)


def bookie_implied_mu(book):
    """Invert NB mu from de-vigged Over lines (least squares grid)."""
    pts = []
    for outcome, odds in (book or {}).items():
        m = _OVER_RE.match(outcome)
        under = (book or {}).get("Under %s" % m.group(1)) if m else None
        if m and isinstance(odds, (int, float)) and odds > 1.0 \
                and isinstance(under, (int, float)) and under > 1.0:
            pts.append((float(m.group(1)), _devig_pair(odds, under)))
    if not pts:
        return None
    best, mu = None, 0.5
    while mu < 20.0:
        err = sum((nb_over_prob(mu, ln)[0] - p) ** 2 for ln, p in pts)
        if best is None or err < best[0]:
            best = (err, mu)
        mu += 0.05
    return best[1]


def price_corners(markets, ngr, thin=False):
    """Price every offered corners Over line. Returns candidate dicts
    in the batch-driver shape (label/family/market/specifier/outcome/
    raw/odds/imp/edge/ev/conf_extra/in_set/not_lose/market_name) plus
    confidence/calibrated_edge/model_mu for audit. Empty list when
    there is no corner data or no offered line -- the caller records
    "not priced", never a zero-score silence.
    """
    exp = team_expectations(ngr)
    if exp is None or not markets:
        return []
    plan = [(mname, exp[side], "%s Corners" % side.title())
            for side, mname in _TEAM_MARKETS]
    plan.append((_TOTAL_MARKET, exp["total"], "Total Corners"))
    blended = []
    for mname, mu, tag in plan:
        bmu = bookie_implied_mu(markets.get(mname))
        if bmu:
            mu = (1.0 - BOOKIE_MU_BLEND) * mu + BOOKIE_MU_BLEND * bmu
        blended.append((mname, mu, tag))
    plan = blended
    cands = []
    for mname, mu, tag in plan:
        book = markets.get(mname) or {}
        offered = [float(_OVER_RE.match(o).group(1)) for o in book
                   if _OVER_RE.match(o)]
        for outcome in sorted(book):
            m = _OVER_RE.match(outcome)
            if not m:
                continue  # Over only: Under is rule-17 banned
            line = float(m.group(1))
            under_key = "Under %s" % m.group(1)
            odds, under_odds = book.get(outcome), book.get(under_key)
            if not (isinstance(odds, (int, float)) and odds > 1.0
                    and isinstance(under_odds, (int, float))
                    and under_odds > 1.0):
                continue  # dead leg fails closed
            win, push = nb_over_prob(mu, line)
            raw = win + 0.5 * push
            imp = _devig_pair(odds, under_odds)
            penalty = low_line_penalty_pts(mu, line, offered)
            conf = round(gs.confidence_from_raw(
                raw * 100.0, imp * 100.0,
                extra_discount_pts=gs.CORNER_DISCOUNT + penalty,
                thin=thin), 1)
            cal_edge = round(gs.calibrated_edge(conf, imp * 100.0), 1)
            raw_edge = (raw - imp) * 100.0
            ev_pts = (win * odds + push - 1.0) * 100.0
            cands.append(dict(
                label="%s Over %s" % (tag, m.group(1)),
                family="corners", market=mname,
                specifier="total=%s" % m.group(1), outcome=outcome,
                raw=raw, odds=odds, imp=imp,
                edge=raw_edge, ev=False, ev_pts=round(ev_pts, 2),
                conf_extra=gs.CORNER_DISCOUNT + penalty,
                low_line_penalty_pts=penalty,
                distance_line=distance_line(mu, offered),
                corners_rates_verified=exp["rates_verified"],
                in_set=selectable(
                    exp["rates_verified"],
                    distance_selectable(mu, line, offered),
                    raw * 100.0, raw_edge, ev_pts),
                in_set_basis="raw_edge_pre_discount",
                not_lose=raw, market_name=mname,
                confidence=conf, calibrated_edge=cal_edge,
                model_mu=round(mu, 3), p_win=win, p_push=push))
    return cands


# --- F-328: all offered corner markets, record-only shadow pricing ---
# Audit 6 (11 Dec 2026): only team Over 3.5 ever selected; total lines,
# handicaps, 1X2, ranges, team 2.5/5.5 never priced in the live pool.
# Research: Yip et al. compound-Poisson corners (20,190 matches,
# variance/mean 1.1856) and practitioner NB models (SmartBet set-pieces,
# FootInsights) agree one overdispersed distribution per team prices
# totals, team totals, handicaps and ranges coherently; Poisson
# misprices tail lines most, exactly where the unpriced lines live.
# NB proof bar still FAILS (held-out ROI -4.4%, fair CLV -7.2%), so
# every row here is record_only: no in_set/selectable field, existing
# selectable path unchanged, January retest decides promotion.

def nb_pmf(mu, kmax=40, variance_ratio=VARIANCE_RATIO):
    """NB pmf list P(X=k), k=0..kmax, renormalised."""
    if mu <= 0:
        return [1.0] + [0.0] * kmax
    if variance_ratio <= 1.0:
        pmf, out = math.exp(-mu), []
        for k in range(kmax + 1):
            if k:
                pmf *= mu / k
            out.append(pmf)
    else:
        r = mu / (variance_ratio - 1.0)
        p = 1.0 / variance_ratio
        pmf, out = p ** r, []
        for k in range(kmax + 1):
            if k:
                pmf *= (k - 1 + r) / k * (1.0 - p)
            out.append(pmf)
    tot = sum(out) or 1.0
    return [x / tot for x in out]


def _devig_all(book):
    inv = {k: 1.0 / v for k, v in book.items()
           if isinstance(v, (int, float)) and v > 1.0}
    tot = sum(inv.values())
    return {k: v / tot for k, v in inv.items()} if tot else {}


_RANGE_RE = re.compile(r"^(\d+)-(\d+)$")
_PLUS_RE = re.compile(r"^(\d+)\+$")
_HCP_RE = re.compile(r"^(Home|Away) \(([+-]?\d+(?:\.\d+)?)\)$")


def _range_prob(pmf, label):
    m = _RANGE_RE.match(label)
    if m:
        return sum(pmf[int(m.group(1)):int(m.group(2)) + 1])
    m = _PLUS_RE.match(label)
    if m:
        return sum(pmf[int(m.group(1)):])
    if label.isdigit():
        k = int(label)
        return pmf[k] if k < len(pmf) else 0.0
    return None


def price_all_corner_markets(markets, ngr):
    """Record-only rows pricing EVERY offered full-time corner market
    from the two team NB distributions: total/team Over+Under every
    line, Corner Handicap (difference distribution, push on whole
    lines), Corners 1X2, ranges, odd/even. 1H corner markets recorded
    not-priced (no measured 1H share -- never invented). Rung above mu
    competes in would_select (edge>0 and raw>=40% floor); anti-trivial
    floor kept (line >=2 rungs below mu never would_select)."""
    exp = team_expectations(ngr)
    if exp is None or not markets:
        return []
    # bookie-blend mus exactly as price_corners
    mus = {}
    for side, mname in _TEAM_MARKETS:
        bmu = bookie_implied_mu(markets.get(mname))
        mus[side] = ((1 - BOOKIE_MU_BLEND) * exp[side]
                     + BOOKIE_MU_BLEND * bmu) if bmu else exp[side]
    bmu = bookie_implied_mu(markets.get(_TOTAL_MARKET))
    mus["total"] = ((1 - BOOKIE_MU_BLEND) * exp["total"]
                    + BOOKIE_MU_BLEND * bmu) if bmu else exp["total"]
    pmf = {k: nb_pmf(mus[k]) for k in ("home", "away")}
    # total pmf = convolution; diff pmf for handicap/1X2
    tot = [0.0] * 61
    for i, ph in enumerate(pmf["home"]):
        for j, pa in enumerate(pmf["away"]):
            if i + j < len(tot):
                tot[i + j] += ph * pa
    pmf["total"] = tot
    rows = []

    def add(market, outcome, odds, raw, imp, mu, line=None, push=0.0,
            offered=None):
        edge = (raw - imp) * 100.0 if imp is not None else None
        # push-aware EV: raw carries 0.5*push, so raw-vs-implied
        # flatters both handicap sides; would_select uses EV.
        ev = ((raw - 0.5 * push) * odds + push - 1.0) * 100.0
        rung = None
        if line is not None:
            rung = ("above_mu" if line > mu else
                    "at_mu" if line > mu - 1.0 else "below_mu")
        penalty = (low_line_penalty_pts(mu, line, offered)
                   if line is not None else 0.0)
        rows.append(dict(
            record_only=True, market=market, outcome=outcome, line=line,
            distance_line=(distance_line(mu, offered)
                           if line is not None else None),
            low_line_penalty_pts=penalty,
            corners_rates_verified=exp["rates_verified"],
            odds=odds, raw=round(raw, 6), p_push=round(push, 6),
            imp=round(imp, 6) if imp is not None else None,
            edge_pts=round(edge, 2) if edge is not None else None,
            model_mu=round(mu, 4), rung_vs_mu=rung,
            ev_pts=round(ev, 2),
            would_select=bool(ev > 0
                              and exp["rates_verified"]
                              and raw >= CONFIDENCE_FLOOR / 100.0
                              and not (line is not None
                                       and line < mu - 2.0)
                              and (line is None or distance_selectable(
                                  mu, line, offered))
                              and not outcome.startswith("Under"))))

    for mname, book in sorted((markets or {}).items()):
        if not isinstance(book, dict) or not book:
            continue
        lname = mname.lower()
        if "corner" not in lname:
            continue
        if "1st half" in lname or "first half" in lname:
            rows.append(dict(record_only=True, market=mname,
                             outcome=None, priced=False,
                             reason="not priced — no measured 1H "
                                    "corners share"))
            continue
        imp_all = _devig_all(book)
        if mname in (_TOTAL_MARKET,) or mname in dict(
                (v, k) for k, v in _TEAM_MARKETS):
            key = ("total" if mname == _TOTAL_MARKET else
                   "home" if "Home" in mname else "away")
            for outcome in sorted(book):
                m = re.match(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$", outcome)
                if not m:
                    continue
                line = float(m.group(2))
                win, push = nb_over_prob(mus[key], line)
                raw = win + 0.5 * push
                if m.group(1) == "Under":
                    raw = 1.0 - raw
                add(mname, outcome, book[outcome], raw,
                    imp_all.get(outcome), mus[key], line, push,
                    offered=[float(re.match(
                        r"^(?:Over|Under)\s+(\d+(?:\.\d+)?)$", o
                    ).group(1)) for o in book
                        if re.match(r"^(?:Over|Under)\s+"
                                    r"(\d+(?:\.\d+)?)$", o)])
        elif mname == "Corner Handicap":
            for outcome in sorted(book):
                m = _HCP_RE.match(outcome)
                if not m:
                    continue
                side, hcp = m.group(1).lower(), float(m.group(2))
                other = "away" if side == "home" else "home"
                win = push = 0.0
                for i, p1 in enumerate(pmf[side]):
                    for j, p2 in enumerate(pmf[other]):
                        d = i + hcp - j
                        if d > 0:
                            win += p1 * p2
                        elif d == 0:
                            push += p1 * p2
                add(mname, outcome, book[outcome], win + 0.5 * push,
                    imp_all.get(outcome), mus[side] - mus[other],
                    hcp, push)
        elif mname == "Corners 1X2":
            probs = {"Home": 0.0, "Draw": 0.0, "Away": 0.0}
            for i, ph in enumerate(pmf["home"]):
                for j, pa in enumerate(pmf["away"]):
                    probs["Home" if i > j else
                          "Draw" if i == j else "Away"] += ph * pa
            for outcome in sorted(book):
                if outcome in probs:
                    add(mname, outcome, book[outcome], probs[outcome],
                        imp_all.get(outcome), mus["total"])
        elif "range" in lname or "exact" in lname:
            key = ("home" if "home" in lname else
                   "away" if "away" in lname else "total")
            for outcome in sorted(book):
                raw = _range_prob(pmf[key], outcome)
                if raw is not None:
                    add(mname, outcome, book[outcome], raw,
                        imp_all.get(outcome), mus[key])
        elif "odd/even" in lname:
            odd = sum(p for k, p in enumerate(pmf["total"]) if k % 2)
            for outcome in sorted(book):
                if outcome in ("Odd", "Even"):
                    add(mname, outcome, book[outcome],
                        odd if outcome == "Odd" else 1.0 - odd,
                        imp_all.get(outcome), mus["total"])
        else:
            rows.append(dict(record_only=True, market=mname,
                             outcome=None, priced=False,
                             reason="not priced — no count model "
                                    "(first/last corner)"))
    # Total-vs-team shadow comparison (13 Dec audit): the live pool
    # let team lines win story ranking 70/72 while total value sat
    # uncompared and shadow NB total EV>0 on 0/348. Every fixture now
    # records best total Over vs best team Over on the same NB EV, so
    # the January proof can score which side of the market the model
    # actually prices better. Record-only; never a selection input
    # until the proof bar passes.
    overs = [r for r in rows if (r.get("outcome") or "")
             .startswith("Over")]
    best_total = max((r for r in overs
                      if r["market"] == _TOTAL_MARKET),
                     key=lambda r: r["ev_pts"], default=None)
    best_team = max((r for r in overs
                     if r["market"] in dict(_TEAM_MARKETS).values()),
                    key=lambda r: r["ev_pts"], default=None)

    def _best(r):
        return None if r is None else {
            "market": r["market"], "outcome": r["outcome"],
            "line": r["line"], "odds": r["odds"],
            "ev_pts": r["ev_pts"], "edge_pts": r["edge_pts"],
            "model_mu": r["model_mu"],
            "would_select": r["would_select"]}
    winner = None
    if best_total is not None and best_team is not None:
        winner = ("total" if best_total["ev_pts"]
                  >= best_team["ev_pts"] else "team")
    rows.append(dict(
        record_only=True, kind="corners_total_vs_team",
        market="Corners Total vs Team (shadow)", outcome=None,
        corners_rates_verified=exp["rates_verified"],
        venue_n=exp["venue_n"], rate_sources=exp["rate_sources"],
        best_total=_best(best_total), best_team=_best(best_team),
        shadow_nb_ev_winner=winner,
        ev_margin_pts=(round(best_total["ev_pts"]
                             - best_team["ev_pts"], 2)
                       if winner else None),
        nb_flag_enabled=enabled(),
        proof_bar=PROOF_BAR))
    return rows


def line_exact_violations(selections, tol_pts=1.5):
    """F-328 validator: a shipped corners Over leg carrying model_mu
    must recompute at its exact line (Arbroath Over 4.5 carrying the
    3.5 probability hard-fails). Selections without model_mu/line are
    skipped here (legacy paths); monotonicity across same-market lines
    is checked when several legs share fixture+market."""
    out = []
    for s in selections or []:
        if not isinstance(s, dict):
            continue
        market = str(s.get("market") or s.get("market_name") or "")
        if "corner" not in market.lower():
            continue
        mu, line = s.get("model_mu"), s.get("line")
        if line is None:
            m = re.search(r"Over\s+(\d+(?:\.\d+)?)",
                          str(s.get("outcome") or s.get("label") or ""))
            line = float(m.group(1)) if m else None
        raw = s.get("raw_prob", s.get("raw"))
        if isinstance(raw, (int, float)) and raw > 1.0:
            raw = raw / 100.0
        if not (isinstance(mu, (int, float))
                and isinstance(line, (int, float))
                and isinstance(raw, (int, float))):
            continue
        win, push = nb_over_prob(mu, line)
        expect = win + 0.5 * push
        if abs(raw - expect) * 100.0 > tol_pts:
            out.append(
                "corners line-exact: %s %s line %s raw %.3f != "
                "recomputed %.3f at mu %.2f (probability carried from "
                "another line?)" % (s.get("home"), s.get("away"),
                                    line, raw, expect, mu))
    return out
