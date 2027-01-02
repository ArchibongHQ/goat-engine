"""GOAT AI merged story engine + story-market selector (holistic plan item B1).

DEPRECATED as a standalone entry point, 19 Dec 2026 (Q8 one-engine):
new code calls files/one_engine.py analyse_fixture / analyse_board,
where the engine itself finds the story, analyses and selects in one
pipeline and stamps the one published score. Live cron bodies, the
regen driver and the verifier now call that entry. Running this file
directly refuses and names the one-engine CLI. This module stays as
the internal maths library that pipeline uses, undeleted until the
targeted tests and replay proof named in
docs/one-engine-model-inventory.md pass clean under load control.

Port (not vendored copy) of ORACLE's live stats-v1 story engine + story-market
selector, merged with GOAT AI rules 17-22. Design doc:
``goat_story_selector_merge_design.md`` (design only, 1 Dec 2026); plan item B1
in ``goat_holistic_implementation_plan.md``.

GOVERNING OBJECTIVE (Phase 7, 10 Dec 2026 — the story-first
objective, replacing the 1 Dec 2026 accuracy-first objective):
for each fixture, the story is the pick — the market whose line
best matches the story's central estimate, among allowed markets
with positive calibrated edge. Measure first by hit rate against
claimed confidence, second by closing-line value, third by return.
The selector therefore optimises for the story's pick: the combined
score is reporting-only (it decides nothing — LowVar weighs 0.00)
and EV is a tie-break inside the selector, never the ranking.
The old accuracy-first wording ("produce, every morning, the most
accurate possible assessment ... and select, for each fixture, the
market MOST LIKELY TO WIN at honest odds") is superseded, not kept
alongside.

ORACLE SOURCES (all at HEAD ``184ce80d``, PR #296, 1 Dec 2026) -- every ported
function cites its source file and the adaptation made:
  * ``tools/hfpts_cs_model.py`` -- stats_lambdas, grid_for, half_tensor,
    price_goal, count_lambda (steps 2-3).
  * ``tools/hfpts_stats_story.py`` -- analyse_fixture, story_signals,
    story_scores, arbitrate, best_line, band_of, elo_of, elo_grid (steps 4-7).
  * ``tools/hfpts_story_market.py`` -- central, story_of, match_market,
    apply_to_analysis, pivot_ah, D5 cap (steps 6-7).
  * ``tools/hfpts_pool_v6.py`` -- price_event_v6, p_hat_of, evidence_of
    (step 1); ``tools/hfpts_devig.py`` -- devig_market (step 1).
  * ``tools/hfpts_availability.py`` -- adjustment arithmetic only (step 4).
  * ``tools/settlement/grading.py`` -- win/push indicator vectors; Over 2.25
    at exactly 2 goals grades HALF-LOSS (correction C3), never half-win.
GOAT AI counterparts reused by reference (not duplicated): ``model_core.py``
Dixon-Coles grid / Skellam / AH probabilities -- this module carries its own
small grid implementation so it runs standalone, and ``tests/test_story_selector.py``
cross-checks the two grids agree (see ``test_grid_matches_model_core``).

NON-NEGOTIABLES (plan SS6 rules 17-22, 25):
  * No Under-direction selection EVER (rule 17) -- including count-family
    Unders and Both Halves Under 1.5 - Yes. Unders are priced, recorded
    evaluated-not-selected with reason "Under-direction - banned by rule 17".
  * Codes only -- never stake money, never place a bet. This module books
    nothing; it only selects and records.
  * Every fixture gets a market (rule 21). No-bet only for kicked_off /
    buffer / no_markets / srl / data_void (max 2 data-void per board), each
    with a structured ``no_bet_reason_code``.
  * Bookie Nigeria only as fixture source; SRL never; identity is the
    Sportradar eventId (``sr:match:<digits>``) only.
  * 40-leg ceiling per slip (a ceiling, never a quota).
  * One selection per fixture.

ROLLOUT: shadow first from the 2 Dec run (design SS7). ``run_shadow_board``
records picks as shadow -- never booked, never in slips, never in the
report's selections. Per-story promotion: >=50 settled legs AND log-loss win
vs the v3 path (OD4: 50 for stories, 150 stays for new market families).
Kill switch: a promoted story whose first-week hit rate falls > 5 pts below
its claimed ``final_p`` is suspended (flag + small-slip exclusion, never a
no-bet -- rule 21).

NE2 LIVE (2 Dec 2026, Peter's approval ~07:39 WAT): the selector is now the
independent second engine inside the GOAT Neural Engine. ``run_board`` /
``get_story_pick`` run in LIVE mode by default (mode resolved by
``resolve_story_mode`` from ``story_params.json`` next to this module, or
from an explicit config dict / explicit ``mode=`` argument). LIVE picks are
still never booked and never enter slips by this module -- booking stays
with the pipeline's slip builder; live here means the Goal Verifier
consumes the picks as the second engine's verdicts and the board shows
them alongside the engine's. The shadow machinery is unchanged and still
records in live mode (``run_board`` writes story_verdicts.json,
story_benchmark.json and story_shadow_rows_<date>.json in BOTH modes) so
calibration continues. ``run_shadow_board`` remains the shadow-only entry
point (calibration / backtest); it still forces mode "shadow".
Fail-closed: any bad config value (unknown mode, wrong type) resolves to
"shadow" and is recorded in ``params_problems``. Kill switch: the
``kill_switch`` flag in story_params.json, or the GOAT_STORY_KILL_SWITCH
environment variable ("1"/"true"/"yes"), reverts the run to shadow with no
code change.

STATUS: staged build in ``builds/holistic/B1/``. Live files are NOT touched
by this module; the coordinator integrates only when tested + suite green,
outside the 22:00 / 04:15 live windows.

FIX PLAN §3 STAGE 1 (5 Dec 2026, Peter approved all six §9 decisions as
recommended ~09:20 WAT): market-level whitelist (D-b B2) + flag-only story
teeth (D-d Dd1) + Amendment A1 (5 Dec ~09:28 WAT: the story selector is part
of the ENGINE — it runs BEFORE the engine's final pick, reads the engine's
scored candidates, and hands over a ``story_verdict`` the engine folds into
its final maths; the story market breaks value-near-ties within 5
calibrated-edge points). New story arms for Double Chance, Goal Bounds,
To Qualify, Result & Total Goals and 2nd Half Double Chance (all priced
from the same scoreline distribution in ``central_estimate``); cards /
shots / fouls / offsides legs and story types retired with the cut family
(corner story types stay). Amendments A2 + A3 (5 Dec ~09:50/09:52 WAT)
restore BTTS / Team Over / H2 Over 0.5 — only H1 Over 0.5 stays cut —
and add the Excluded Number of Goals agreement mapping (no new story
arm: the Goal Bounds story covers it).
``story_disagrees`` + ``story_pick`` flag the surviving disagreement and
block booking until ``resolve_story_disagreement()`` records a re-pick;
story odds are verified against the live book price on every pick
(§2(g)); a one-market concentration above 40% of the day's picks is
flagged for review, never capped. Corners investigation (§3(d)):
no arm change — see the note at CORNER_COMBINED_DISCOUNT.
"""

import copy
import json
import math
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone

from goat_scoring import edge_component
try:
    from market_register import classify_market as _classify_market
    from market_register import is_under_direction as _is_under_direction
    from market_register import effective_market_name as \
        _effective_market_name
except ImportError:  # pragma: no cover - register lands with this file
    _classify_market = None
    _is_under_direction = None
    _effective_market_name = None
import xg_provenance
import goat_pricing as gp  # D-18: measured Both Halves rate (never the Poisson tensor)

# One-engine sibling, loaded by explicit path only. A plain
# "from one_engine import ..." can resolve to another tree's copy
# when a shared process has a foreign files dir on sys.path, and
# registering this module under its plain name would let a foreign
# one_engine be kept by setdefault. Both modules therefore register
# only under a path-derived alias, and a cached module is reused
# only when its __file__ is the exact sibling file.
import hashlib as _hashlib


def _path_alias(stem, path):
    digest = _hashlib.sha1(
        os.path.realpath(path).encode("utf-8")).hexdigest()[:12]
    return "%s__%s" % (stem, digest)


def _register_self_alias():
    # Isolated loaders (test collection by explicit path) may exec
    # this file without registering it in sys.modules first. There
    # is then no module object to alias; skipping beats a KeyError
    # at import. Loaders that want alias reuse register first.
    self_mod = sys.modules.get(__name__)
    if self_mod is None:
        return
    alias = _path_alias("story_selector", __file__)
    existing = sys.modules.get(alias)
    if existing is None or os.path.realpath(
            getattr(existing, "__file__", "")) != os.path.realpath(
            __file__):
        sys.modules[alias] = self_mod


_register_self_alias()


def _load_selector_sibling(stem):
    """Load an extracted selector module from this exact tree.

    A plain import can resolve to another checkout when a shared
    process has a foreign files directory on sys.path. The explicit
    sibling path and path-derived alias keep this selector bound to
    the maths module that shipped beside it.
    """
    here = os.path.realpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), stem + ".py"))
    alias = _path_alias(stem, here)
    existing = sys.modules.get(alias)
    if existing is not None and os.path.realpath(
            getattr(existing, "__file__", "")) == here:
        return existing
    import importlib.util
    spec = importlib.util.spec_from_file_location(alias, here)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        if sys.modules.get(alias) is mod:
            del sys.modules[alias]
        raise
    return mod


_selector_maths = _load_selector_sibling("selector_maths")
norm_cdf = _selector_maths.norm_cdf
poisson_pmf = _selector_maths.poisson_pmf
binom_pmf = _selector_maths.binom_pmf
nb_pmf = _selector_maths.nb_pmf
clip = _selector_maths.clip
time_weight = _selector_maths.time_weight
devig_proportional = _selector_maths.devig_proportional
devig_power = _selector_maths.devig_power
devig_shin = _selector_maths.devig_shin
legacy_devig_market = _selector_maths.legacy_devig_market
implied_prob = _selector_maths.implied_prob

_selector_grid = _load_selector_sibling("selector_grid")
shrunk_rate = _selector_grid.shrunk_rate
dixon_coles_tau = _selector_grid.dixon_coles_tau
dc_grid = _selector_grid.dc_grid
half_tensor = _selector_grid.half_tensor
half_probs_from_tensor = _selector_grid.half_probs_from_tensor
raw_half_rates_from_timeline = _selector_grid.raw_half_rates_from_timeline
_split_quarter = _selector_grid._split_quarter
price_total_over_under = _selector_grid.price_total_over_under
price_team_total = _selector_grid.price_team_total
_grid_joint = _selector_grid._grid_joint
_dc_fair = _selector_grid._dc_fair
price_1x2 = _selector_grid.price_1x2
price_ah = _selector_grid.price_ah
count_means = _selector_grid.count_means
serial_correlation = _selector_grid.serial_correlation
fit_variance_ratio = _selector_grid.fit_variance_ratio
geometric_poisson_pmf = _selector_grid.geometric_poisson_pmf
count_distribution = _selector_grid.count_distribution
blend_corners_with_market = _selector_grid.blend_corners_with_market
compare_count_models = _selector_grid.compare_count_models
price_count_over_under = _selector_grid.price_count_over_under
goal_count_scope = _selector_grid.goal_count_scope
goal_count_distribution = _selector_grid.goal_count_distribution
goal_count_outcome_probability = (
    _selector_grid.goal_count_outcome_probability)

_selector_arbitration = _load_selector_sibling("selector_arbitration")
ARBITRATION_LEAD = _selector_arbitration.ARBITRATION_LEAD
ARBITRATION_COMBINED_W = _selector_arbitration.ARBITRATION_COMBINED_W
ARBITRATION_STORY_W = _selector_arbitration.ARBITRATION_STORY_W
STORY_FAMILY = _selector_arbitration.STORY_FAMILY
_MARKET_FAMILY_RULES = _selector_arbitration._MARKET_FAMILY_RULES
arbitrate = _selector_arbitration.arbitrate
family_of_market = _selector_arbitration.family_of_market
arbitration_score = _selector_arbitration.arbitration_score
rank_story_legs = _selector_arbitration.rank_story_legs

_selector_rates = _load_selector_sibling("selector_rates")
count_lambda = _selector_rates.count_lambda
elo_weight = _selector_rates.elo_weight
elo_weight_rd = _selector_rates.elo_weight_rd
_youth_reserve_marker = _selector_rates._youth_reserve_marker
elo_effective_weight = _selector_rates.elo_effective_weight
elo_implied_1x2 = _selector_rates.elo_implied_1x2
availability_factor = _selector_rates.availability_factor
availability_opponent_factor = _selector_rates.availability_opponent_factor
lowvar_score = _selector_rates.lowvar_score

_selector_market_mapping = _load_selector_sibling("selector_market_mapping")
ENGINE_MARKET_FOR_STORY = _selector_market_mapping.ENGINE_MARKET_FOR_STORY
GOAL_BOUNDS_AGREEING_ENGINE_MARKETS = (
    _selector_market_mapping.GOAL_BOUNDS_AGREEING_ENGINE_MARKETS)
BTTS_AGREEING_ENGINE_MARKETS = (
    _selector_market_mapping.BTTS_AGREEING_ENGINE_MARKETS)
TOTALS_AGREEING_ENGINE_MARKETS = (
    _selector_market_mapping.TOTALS_AGREEING_ENGINE_MARKETS)
_COUNT_FAMILIES = _selector_market_mapping._COUNT_FAMILIES
markets_agree = _selector_market_mapping.markets_agree
_fmt_line = _selector_market_mapping._fmt_line
engine_market_for_leg = _selector_market_mapping.engine_market_for_leg
outcome_for_leg = _selector_market_mapping.outcome_for_leg
exact_identity_for_leg = _selector_market_mapping.exact_identity_for_leg
stamp_exact_identity = _selector_market_mapping.stamp_exact_identity

_selector_data_scoring = _load_selector_sibling("selector_data_scoring")
MIN_VENUE_N = _selector_data_scoring.MIN_VENUE_N
BAND_DISCOUNT = _selector_data_scoring.BAND_DISCOUNT
band_discount = _selector_data_scoring.band_discount
data_score_components = _selector_data_scoring.data_score_components
data_score_100 = _selector_data_scoring.data_score_100
data_citations = _selector_data_scoring.data_citations
news_score = _selector_data_scoring.news_score

_selector_routing = _load_selector_sibling("selector_routing")
classify_fixture = _selector_routing.classify_fixture
slip_routing = _selector_routing.slip_routing

_selector_leg_identity = _load_selector_sibling("selector_leg_identity")
specifier_for = _selector_leg_identity.specifier_for
_is_half_total_market = _selector_leg_identity._is_half_total_market
_is_both_halves_under_market = (
    _selector_leg_identity._is_both_halves_under_market)

_selector_candidate_identity = _load_selector_sibling(
    "selector_candidate_identity")
_pick_confidence_pct = _selector_candidate_identity._pick_confidence_pct
_candidate_market = _selector_candidate_identity._candidate_market
_candidate_edge = _selector_candidate_identity._candidate_edge
_candidate_raw_prob = _selector_candidate_identity._candidate_raw_prob
_pre_story_max_edge_candidate = (
    _selector_candidate_identity._pre_story_max_edge_candidate)
_canonical_outcome = _selector_candidate_identity._canonical_outcome
_outcomes_agree = _selector_candidate_identity._outcomes_agree

_market_pricing_arms = _load_selector_sibling("market_pricing_arms")
price_exact_outcome = _market_pricing_arms.price_exact_outcome

_ONE_ENGINE = None


def _one_engine():
    global _ONE_ENGINE
    if _ONE_ENGINE is not None:
        return _ONE_ENGINE
    here = os.path.realpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "one_engine.py"))
    for name in (_path_alias("one_engine", here), "one_engine"):
        mod = sys.modules.get(name)
        if mod is not None and os.path.realpath(
                getattr(mod, "__file__", "")) == here:
            _ONE_ENGINE = mod
            return mod
    import importlib.util
    alias = _path_alias("one_engine", here)
    spec = importlib.util.spec_from_file_location(alias, here)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        if sys.modules.get(alias) is mod:
            del sys.modules[alias]
        raise
    _ONE_ENGINE = mod
    return mod


# --- Phase 1 Slice C (D4/D17/D18/D19, 3 Dec 2026) -------------------------
# New modules land alongside this file; the import is guarded so the
# selector still runs standalone where they are absent (the adjustments
# are then skipped and recorded as unavailable, never faked).
try:
    from corners_model import adjust_count_rate_for_game_state
    from formation_input import formation_from_lineups
    from shots_input import (split_shots, attack_shots_rate,
                             shots_attack_adjustment, shots_story_signals)
    from game_state_priors import (state_adjusted_half_probs,
                                   state_adjusted_half_tensor)
    _SLICE_C_AVAILABLE = True
except ImportError:  # pragma: no cover - new modules land with this file
    _SLICE_C_AVAILABLE = False

# --- Phase 1 Slice D (D5/D6/D20/D24/D25, 3 Dec 2026) ---------------------
# feature_discipline / lineup_shrinkage / home_advantage land alongside
# this file; the import is guarded in the same style as Slice C so the
# selector still runs standalone where they are absent (the D6/D20
# hooks then stay off and the rest factor falls back to the linear
# heuristic, never faked).
try:
    from feature_discipline import (demote_form, injury_lambda_factor,
                                    rest_factor_thresholded)
    from lineup_shrinkage import apply_lineup_news
    from home_advantage import (crowd_regime_for_date,
                                home_advantage_for_fixture,
                                referee_bias_flag)
    _SLICE_D_AVAILABLE = True
except ImportError:  # pragma: no cover - new modules land with this file
    _SLICE_D_AVAILABLE = False

# --- Option E acquisition wiring (3 Dec 2026) ---------------------------
# The NE2 packet adapter (ne2_packet_adapter.py) converts the run's raw
# files into the fd_row / last5 / enrichment shapes build_features
# consumes. The story CLI (main) uses it when available; when it is
# absent the CLI falls back to the raw shapes, which build_features
# now also normalises (see the fd-block normalisation there). The
# adapter is never a hard dependency: the selector still runs
# standalone with whatever packet it is handed.
try:
    from ne2_packet_adapter import (fd_row_for, last5_for,
                                    enrichment_for)
    _PACKET_ADAPTER_AVAILABLE = True
except ImportError:  # pragma: no cover - adapter lands with this file
    _PACKET_ADAPTER_AVAILABLE = False

# --- D-25 (10 Dec 2026): plausibility quarantine for rate fields + H2H --
# rate_quarantine.py holds the bounds, the H2H match-list distillation
# and the quarantine recorder. It is never a hard dependency: the
# selector still runs standalone, but without it the D-25 gates are
# inert, so every call site checks _RATE_QUARANTINE_AVAILABLE first
# and treats a missing module as a loud thin-data flag, never as a
# silent pass.
try:
    import rate_quarantine as _rq
    _RATE_QUARANTINE_AVAILABLE = True
except ImportError:  # pragma: no cover - module lands with this file
    _rq = None
    _RATE_QUARANTINE_AVAILABLE = False

MODULE_VERSION = "2026-12-05.stage1.2"
# MERGE NOTE (Agent S, overnight close-out 5 Dec 2026): merged from
# staging 2026-12-05.stage1.1 (FIX PLAN SS3 Stage 1 + A1/A2/A3) with the
# live 2026-12-03.slice-c.1 file's newer fixes ported in: Fix 6
# home-signed AH line (two sites) + review F12 parenthesised-AH line
# parse. The AH outcome derivation below is adapted for Fix 6 (the
# leg line is home-signed, the outcome string keeps the side line,
# matching the engine's "Away (+1.5)" / specifier "hcp=-1.5"
# convention); live's Fix 6 on its own would have emitted
# "Away (-1.5)" for away legs. No other live content was newer.
SELECTOR_VERSION = "goat-story-selector/1.0"

# ---------------------------------------------------------------- constants
# ORACLE contract values, carried over unchanged (design SS4; tunable only
# via the A4 significance gate after enough scored days).
GOALS_HIGH_MU = 2.90      # hfpts_story_market.py:58-68 -- Over threshold
GOALS_LOW_MU = 2.20       # Under threshold (pivot trigger, never a selection)
DOMINANT_GD = 0.90        # goal difference that makes a team dominant
STRONG_GD = 1.50          # goal difference that makes a team strong
NIL_MU = 0.80             # win-to-nil threshold
CORNERS_MU = 9.50         # corners total threshold
PIVOT_CUSHION = 0.25      # ORACLE PR #291 option B -- owner judgement
PIVOT_MIN_EDGE_PTS = 3.0  # GOAT AI rule 18 -- raw edge >= +3 (points)
BLEND_W = 0.20            # final_p = 0.2 * p_stats + 0.8 * p_fair (OD3: keep)
CAL_MIN_N = 300           # story calibration map applies at >=300 settled legs
COUNT_P_CAP = 0.9         # count-story p_stats cap until a settled map exists
# MIN_VENUE_N is re-exported from selector_data_scoring above. The
# CONTRACT value binds, and the findings entry B1-F1 below records why.
MIN_PLAYED = 5            # ORACLE min_played -- flag threshold in GOAT AI
SHRINK_K = _selector_grid.SHRINK_K
ELO_MIN_N = _selector_rates.ELO_MIN_N  # Elo blend needs n >= 5 rated games
H1_SHARE = _selector_grid.H1_SHARE
RHO_M0 = _selector_grid.RHO_M0
GRID_MAX_GOALS = _selector_grid.GRID_MAX_GOALS
# NE31 (2 Dec 2026): BAND_FLOOR = 1.01, BAND_CAP = 5.00 and
# TOP_MIN_ODDS = 1.19 are DELETED — dead constants (defined, never
# used anywhere) that were odds bounds on the HFPTS price band and the
# price-only Top-40 listing. PIVOT_MIN_PROB = 0.55 is deleted too
# (dead in this module; story_validator.py keeps its own, live one).
LOWVAR_MAX_ODDS = _selector_rates.LOWVAR_MAX_ODDS  # rule 19, lowvar only
LOWVAR_MIN_PROB = _selector_rates.LOWVAR_MIN_PROB  # lowvar only; no
                          # selection or eligibility use remains after NE31.
TIE_WITHIN = 5.0          # combined-score tie-break window (C9)
D5_OVER_CAP = 0.50        # expected total exceeds price-implied by > 0.50
D5_MEDIUM_STRENGTH = 0.7499
SIGNAL_CV = 0.25          # percentile approx Phi((r-1)/0.25)
TOP_CELL_TYPICAL = 0.12   # CORRECT_SCORE signal denominator
MAX_SLIP_LEGS = 40        # GOAT AI ceiling (ORACLE nonsenior_max was 50)
PROMOTION_MIN_N = 50      # per-story promotion bar (OD4)
PROMOTION_MIN_N_FAMILY = 150  # new market families keep the 150 bar
KILL_SWITCH_GAP_PTS = 5.0     # suspend if hit rate > 5 pts below final_p

# min_venue_n -- FINDINGS ENTRY B1-F1 (filed in findings_register_entry.md):
# the ingestion report records min_venue_n = 1 (>=1 venue match per side or
# NO BET; oracle_methodology_ingestion_features.md:431, :801) while the
# current-engine report records min_venue_n = 5, citing the CONTRACT
# (contract/method_params.json, slips.stats;
# oracle_current_engine.md:72). The CONTRACT value binds: MIN_VENUE_N = 5.
# In GOAT AI it is a FLAG threshold, not a filter (design C6): a fixture
# below it takes the thin-data path (league-mean rates, thin_data: true,
# Data < 40 by construction), never a no-bet.

# BAND_DISCOUNT is re-exported from selector_data_scoring above, with
# the interim band-discount map record kept beside the table there.

# ORACLE core.py:134 -- the Shin insider-share cap (patch P-E5-B1-4).
SHIN_Z_MAX = _selector_maths.SHIN_Z_MAX
# the denominator of story-signal ratios (1.0 = typical) and as league-mean
# fallbacks on the thin-data path.
LEAGUE_DEFAULTS = _selector_grid.LEAGUE_DEFAULTS
LEAGUE_TYPICAL_TOTAL = {
    "goals": 2.65, "corners": 9.50, "cards": 4.20, "shots": 25.0,
    "fouls": 23.0, "offsides": 4.0,
}

# Negative-binomial variance ratios (var = mu * VR). Corners 1.1856 is
# measured (Yip et al. 2021, arXiv:2112.13001 -- 20,190 matches, 90 leagues;
# goals 1.0396, i.e. goals are ~Poisson, corners are overdispersed). The
# other families are starting values, tunable only via the A4 gate.
COUNT_VARIANCE_RATIO = _selector_grid.COUNT_VARIANCE_RATIO

# --- P2 (approved 1 Dec 2026 ~19:50 WAT): compound-Poisson corners ------
# Yip et al. 2021 (arXiv:2112.13001). First step (NOW): NB regression with
# the paper's variance/mean diagnostic (1.1856) as the check that
# overdispersion is real on GOAT AI's leagues. Second step (design now,
# validate on scored corners): the Bayesian hierarchical geometric-Poisson
# with a varying shape parameter for serial correlation between matches.
# COUNT_MODEL = "nb" is the live first step; "geo_poisson" is implemented
# and selectable for the scored-corners comparison. The paper's
# parameters are NEVER imported as fitted values (HKJC odds/leagues !=
# Bookie Nigeria leagues): CORNERS_VR_START is a starting value only,
# re-fit per league on GOAT AI's own data via fit_variance_ratio().
# The paper's betting simulation ($5,707 profit / Sharpe 2.762 under its
# own staking) is NOT imported. P6 (game-state adjustment) is built in
# Phase 1 Slice C (D4, 3 Dec 2026) as corners_model.py: the per-match
# count sequences are projected onto the tied, even-men denominator
# (Skripnikov et al. 2025) from the last-5 state mix when the packet
# carries it; with no state data the rates stand unchanged, flagged.
# The serial-correlation term below still uses only the count SEQUENCE,
# never the scoreline state -- the state adjustment happens upstream in
# build_features, before count_means sees the rates.
COUNT_MODEL = _selector_grid.COUNT_MODEL
CORNERS_VR_START = _selector_grid.CORNERS_VR_START
CORNERS_MARKET_BLEND_W = _selector_grid.CORNERS_MARKET_BLEND_W

# --- P1 (Pitcan 2026, arXiv:2608.11505) time-decay grid point -----------
# CONFIRMED in the full text (arXiv HTML, accessed 1 Dec 2026): decay rate
# xi is selected on the validation period by grid search, giving a clean
# interior optimum at xi = 0.002 per day, a half-life of 347 days --
# appreciably slower than the 0.0065 reported by Dixon and Coles (1997).
# TIME_DECAY_XI is the STARTING GRID POINT for time-weighting; it is not
# wired into live rate weighting yet because the packet's last-5 sequences
# carry no dates. The A8 fit grids around it. The log-pool-weight gate
# itself (P1) lives in A4/C1, not here; B1 records the log-loss comparison
# the gate needs (score_shadow, compare_devig_methods).
TIME_DECAY_XI = _selector_maths.TIME_DECAY_XI

# Adapted story list (design SS4). CORRECT_SCORE is signal-only, never a
# selection; PLAYER_SHOTS is dropped (no player-level data in GOAT AI).
# FIX PLAN §3 Stage 1 (5 Dec 2026, market-level whitelist D-b B2) as
# revised by Amendments A2 + A3 (5 Dec ~09:50/09:52 WAT):
# CARDS / SHOTS / FOULS / OFFSIDES are RETIRED — their family
# (cards_shots_fouls_offsides) is cut, so the stories have no expression
# left. BTTS / TEAM_GOALS are KEPT again (A2: btts + team_totals back in
# the whitelist); H2 Over 0.5 is KEPT (A2: Second Half Goals Over,
# canonical key second_half_goals) — only H1 Over 0.5 stays cut.
# "Excluded Number of Goals" (A3) has NO story arm — the Goal Bounds
# story covers goals-count reasoning; see
# GOAL_BOUNDS_AGREEING_ENGINE_MARKETS at ENGINE_MARKET_FOR_STORY.
# New arms (§3(a)): DOUBLE_CHANCE, GOAL_BOUNDS, TO_QUALIFY,
# RESULT_TOTALS, H2_DOUBLE_CHANCE.
SELECTABLE_STORIES = [
    "GOALS", "BTTS", "TEAM_GOALS", "RESULT_HANDICAP", "HALVES",
    "CORNERS",
    "DOUBLE_CHANCE", "GOAL_BOUNDS", "TO_QUALIFY", "RESULT_TOTALS",
    "H2_DOUBLE_CHANCE", "DRAW_OR_BTTS", "CLEAN_SHEET", "WIN_TO_NIL",
]
RETIRED_STORIES_STAGE1 = [
    "CARDS", "SHOTS", "FOULS", "OFFSIDES",
]
SIGNAL_ONLY_STORIES = ["CORRECT_SCORE"]
ALL_STORIES = SELECTABLE_STORIES + SIGNAL_ONLY_STORIES
COUNT_STORIES = ["CORNERS", "CARDS", "SHOTS", "FOULS", "OFFSIDES"]

# Combined score weights, provisional shrunk scheme (combined reports
# work, DeepSeek recommendation two, ordered live 20 Dec 2026). The old
# weights were Edge 40, Confidence 20, Data 15, LowVar 15, News 10,
# which put sixty of the hundred points on Edge and Confidence, and
# both of those are functions of the same estimated chance, so the
# chance was counted twice. Estimated weights overfit a small sample,
# and equal weights are the robust default until the resolved pick
# sample supports learning them. The live weights below are the old
# weights shrunk halfway toward equal weights of twenty each, which
# gives Edge 30, Confidence 20, Data 17.5, LowVar 17.5, News 15. The
# probability derived share falls from sixty points to fifty points.
# This scheme is provisional. Learned weights may replace it only
# after at least one thousand resolved picks per family and a held out
# comparison showing lower log loss than this shrunk scheme, judged
# through the hypothesis registry. Edge is a ranking input, never a
# filter.
COMBINED_WEIGHTS_PROVISIONAL = True
COMBINED_WEIGHTS_LEARNED_MIN_N_PER_FAMILY = 1000
W_EDGE, W_CONF, W_DATA, W_LOWVAR, W_NEWS = 30.0, 20.0, 17.5, 17.5, 15.0
CORNER_COMBINED_DISCOUNT = 4.0  # corner picks -4 (plan SS15).
# Phase 2 story-first (GOAT_PHASE2_STORY_FIRST, default OFF): when the
# flag is ON this discount is NOT applied -- corners compete on the same
# terms as every other family (no bonus is given, only the penalty is
# removed). The constant stays defined so other code referencing it
# keeps working; combined_score() makes it inert under the flag.
# §3(d) corners investigation (5 Dec 2026, measured on the 4 Dec board,
# story_verdicts.json, 229 fixtures — see findings_register.md):
# corner legs exist on exactly the 34 fixtures that offer a corners market
# at status 0 (34/34, no coverage hole); the best corner leg loses to the
# winning leg by a median gap of 0.9 pts (winner-minus-best-corner, min
# -17.7, max 34.6 — recomputed from the 4 Dec story run; the "9.8 pts"
# this comment used to state matches no recomputation and is corrected
# here, review F12). The gap is small because 16 of the 34 best corner
# legs OUTSCORE the winner — but every one of those is a below-distance
# line, correctly excluded by the V-L1 distance-line rule (B15): they
# are the near-certain short-odds pattern this fix exists to kill. The
# selectable at-distance-line corner legs always lose, by a median gap
# of 15.6 pts (min 3.5). The corner model agrees with the market on
# those lines (delta_p ~ 0 or negative, so the Edge component is 0) and
# final_p ~ 0.5-0.6 gives low Confidence. The high-scoring
# far-below-distance corner lines (e.g. Team Away Corners 2.5 at
# combined 66.9) are the near-certain short-odds pattern this fix
# exists to kill. The "corner -4 stacking with thin-data -5"
# hypothesis does NOT hold in this module: there is no thin -5 subtraction
# in combined_score (thin data caps the Data component at 39 for EVERY
# story on the fixture, not corners alone); the -4 is the only
# corner-specific penalty and it is interim calibration (plan SS15,
# Loop-owned — not hand-tuned here, §3(c)(iii)). The arm CAN win: a corner
# leg with delta_p >= +15 scores a full Edge component and wins outright;
# none occurred on 4 Dec. No arm change; the reason is recorded here and
# in the findings register. The validator slice must note: story_validator.py
# keeps its own SELECTABLE_STORIES list (separate file) — it needs the 5 new
# story names added and the 4 retired ones removed when this lands.
STORY_CONCENTRATION_LIMIT = 0.40  # §3(c) tripwire: one market+outcome
# above 40% of the day's story picks flags the run for review — a flag,
# NEVER a block or cap.
STORY_NEAR_TIE_EDGE_PTS = 5.0  # A1 (5 Dec 2026): the story market wins a
# value-near-tie when within 5 calibrated-edge points of the pre-story
# max-EDGE candidate (engine pick rule, extended D-c C1).
# Phase 2 story-first (GOAT_PHASE2_STORY_FIRST, default OFF): when the
# flag is ON this cap is gone -- the story market wins at any gap, so
# apply_story_verdict_to_candidates() returns the story candidate
# outright. The constant stays defined (flag OFF keeps today's
# behaviour exactly); it is inert under the flag.

# E5 (ladder-aware de-vig) interface: BUILT -- ``builds/holistic/E5/ladder.py``
# (staged v0.2.0-e5-staged-p3, 35/35 tests) + ``builds/holistic/B1/
# ladder_interface.md`` (copied there by E5 for the B1 builder). Consumed
# at INVENTORY level via price_ladders_for_event() below (patch P-E5-B1-3):
# detect_ladder_groups + devig_ladder_market, never by normalising across
# rungs. The per-odds-list ``devig_hook`` parameter on devig_market is
# RETAINED for non-ladder method overrides only -- it CANNOT express
# ladder pricing (a ladder needs the whole rung group, not one odds list);
# see the coordinator ruling (1 Dec 2026 ~20:08 WAT) and findings B1-F4.
E5_DEVIG_HOOK_DOC = "devig_hook(odds, market_kind) -> list[float] | None (non-ladder overrides only)"


# Validation-gated per-family de-vig reversion (coordinator ruling on P3,
# 1 Dec 2026 ~20:08 WAT; E5 findings entry F-088): OO-EPC's evidence is
# 1X2-only and not universal -- Shin/power beat it for Bet365, power for
# William Hill (Goto et al. 2026, Table 1). The per-family log-loss
# comparison (compare_devig_methods / validate_devig_default) runs on
# GOAT AI's own scored fixtures; OO-EPC must win on 1X2, and any family
# where it loses REVERTS to the legacy mapping via
# set_family_devig_method(). Until that validation runs (first scored
# morning: 3 Dec 2026), the OO-EPC default is APPROVED-BUT-UNVALIDATED
# on Bookie Nigeria prices -- recorded honestly here and in the
# integration note, not presented as validated.
DEVIG_METHOD_DEFAULT = "oo_epc"
FAMILY_DEVIG_OVERRIDE = {}


def set_family_devig_method(family, method):
    """Revert (or set) one market family's de-vig method after the
    per-family validation. ``method`` is "oo_epc" | "proportional" |
    "shin" | "power" | "legacy" (the ORACLE mapping). Pass None to clear
    the override (family returns to the OO-EPC default)."""
    if method is None:
        FAMILY_DEVIG_OVERRIDE.pop(family, None)
    else:
        FAMILY_DEVIG_OVERRIDE[family] = method


def devig_method_for_family(family):
    """The effective de-vig method for one market family: the validation
    override when one exists, else the OO-EPC default."""
    if family is None:
        return DEVIG_METHOD_DEFAULT
    return FAMILY_DEVIG_OVERRIDE.get(family, DEVIG_METHOD_DEFAULT)


# ---------------------------------------------------------------- maths


# ---------------------------------------------------------------- de-vig
# ORACLE ``tools/hfpts_devig.py::devig_market`` -- proportional for two-way /
# multi-winner, Shin for three-way, power for many-way (design step 1).
# Research grounding (see research_note.md): the method choice matters most
# on lopsided books -- proportional assumes the margin is spread evenly,
# power/Shin load it onto the longshot (favourite-longshot bias). A 122,130-
# match forward test found power and additive level and close to unbiased,
# Shin leaving longshots overrated; Goto et al. 2026 (arXiv:2604.17194)
# found OO-EPC beats Multiplicative/Shin/Power for most books -- OO-EPC is
# an E5 upgrade candidate, NOT silently substituted here (findings B1-F4).


def devig_market(odds, market_kind="two_way", devig_hook=None, method=None,
                 family=None):
    """De-vig one market's odds list into fair probabilities (sum == 1).

    DEFAULT is OO-EPC (P3, approved 1 Dec 2026 ~19:50 WAT; Goto et al.
    2026, arXiv:2604.17194, Algorithm 5; coordinator ruling 1 Dec 2026
    ~20:08 WAT -- patch P-E5-B1-1). E5's ``ladder.py::devig_market`` is
    the same default; the local ``devig_oo_epc`` below is the fallback
    when E5 is not importable. ``family`` selects the per-family method
    (a validation reversion overrides the default for that family --
    see devig_method_for_family). An explicit ``method`` overrides both.
    The legacy ORACLE mapping (proportional two-way / Shin three-way /
    power many-way) is available as ``method="legacy"`` and via
    legacy_devig_market(). FL-GLM (one fitted parameter) waits for the
    30-day gate and a per-family fit on Bookie NG data -- never
    imported with an assumed sign (Cardozo & Rivero-Wildemauwe 2026,
    arXiv:2609.12878: favourite-longshot bias is weak-to-absent in
    sports and sign-unstable).
    Pricing report SS5 #11 records the live divergence the legacy
    mapping came from: the contract says Shin everywhere, directive
    code uses Shin only for 1X2 and power otherwise, live HFPTS uses
    proportional for two-way books -- that divergence is logged in
    findings entry B1-F3; the default is now OO-EPC regardless.
    """
    if devig_hook is not None:
        hooked = devig_hook(odds, market_kind)
        if hooked is not None:
            tot = sum(hooked)
            if tot > 0 and all(0.0 < p < 1.0 for p in hooked):
                return [p / tot for p in hooked]
    if not odds or any(o is None or o <= 1.0 for o in odds):
        return None
    if method is None:
        method = devig_method_for_family(family)
    if method == "oo_epc":
        probs, _fb = devig_oo_epc(odds)
        return probs
    if method == "proportional":
        return devig_proportional(odds)
    if method == "shin":
        return devig_shin(odds)
    if method == "power":
        return devig_power(odds)
    if method == "legacy":
        return legacy_devig_market(odds, market_kind)
    if len(odds) == 2 or market_kind == "two_way":
        return devig_proportional(odds)
    if len(odds) == 3 or market_kind == "three_way":
        return devig_shin(odds)
    return devig_power(odds)


def devig_oo_epc(odds):
    """OO-EPC de-vig (Goto et al. 2026, arXiv:2604.17194, Algorithm 5).

    sigma_i = sqrt(1 - pi_i); z = (sum(pi) - 1) / sum(sigma);
    p_i = pi_i - z * sigma_i. If the paper's constraint
    (z < pi_i / sigma_i for every i) fails, falls back to proportional,
    exactly as the paper prescribes. Returns (probabilities,
    used_fallback: bool). Consumes E5's implementation when importable
    (``builds/holistic/E5/ladder.py::devig_oo_epc``); the local code below
    is the same Algorithm 5 and is the fallback. OO-EPC is the DEFAULT
    (P3 approval; coordinator ruling 1 Dec 2026 ~20:08 WAT, patch
    P-E5-B1-1); the per-family log-loss validation (compare_devig_methods
    / validate_devig_default) can revert a family to the legacy mapping
    if OO-EPC loses on scored GOAT AI fixtures -- see E5 findings entry
    F-E5-1. Until that validation runs, the default is
    approved-but-unvalidated on Bookie Nigeria prices.
    """
    e5 = _load_e5_devig()
    if e5 is not None:
        try:
            return e5(odds)
        except Exception:
            pass
    q = [1.0 / o for o in odds]
    sigmas = [math.sqrt(max(0.0, 1.0 - v)) for v in q]
    denom = sum(sigmas)
    if denom <= 0:
        return devig_proportional(odds), True
    z = (sum(q) - 1.0) / denom
    if all(z < (v / sg if sg > 0 else float("inf"))
           for v, sg in zip(q, sigmas)):
        out = [v - z * sg for v, sg in zip(q, sigmas)]
        if all(v > 0 for v in out):
            return out, False
    return devig_proportional(odds), True


_E5_CACHE = {"devig": None, "tried": False, "ladder": None,
             "ladder_tried": False}


def _load_e5_devig():
    """Load E5's ``devig_oo_epc`` if the staged E5 module is importable.

    Searches (a) the directory holding this file, (b) ../E5/ladder.py
    (the holistic staging layout), (c) the live pipeline files dir.
    Returns the callable or None. The result is cached: the loader
    executes the E5 module once, not once per de-vig call.
    """
    if _E5_CACHE["tried"]:
        return _E5_CACHE["devig"]
    _E5_CACHE["tried"] = True
    mod = _load_e5_ladder()
    fn = getattr(mod, "devig_oo_epc", None) if mod is not None else None
    _E5_CACHE["devig"] = fn
    return fn


def _load_e5_ladder():
    """Load E5's ladder module (``detect_ladder_groups``,
    ``devig_ladder_market``, ``devig_market``, ``compare_devig_logloss``)
    if importable; else None. Same search as _load_e5_devig; cached.
    The interface doc is ``builds/holistic/B1/ladder_interface.md``
    (E5's doc, copied into B1)."""
    if _E5_CACHE["ladder_tried"]:
        return _E5_CACHE["ladder"]
    _E5_CACHE["ladder_tried"] = True
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "ladder.py"),
        os.path.join(here, "..", "E5", "ladder.py"),
        os.path.join(os.path.expanduser("~"), "workspace", "goals",
                     "daily-oracle-report-pipeline", "files", "ladder.py"),
    ]
    for path in candidates:
        path = os.path.normpath(path)
        if not os.path.isfile(path):
            continue
        try:
            spec = importlib.util.spec_from_file_location(
                "_goat_e5_ladder", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "devig_ladder_market") and hasattr(
                    mod, "detect_ladder_groups"):
                _E5_CACHE["ladder"] = mod
                return mod
        except Exception:
            continue
    _E5_CACHE["ladder"] = None
    return None


def e5_devig_hook(odds, market_kind):
    """DEPRECATED (coordinator ruling 1 Dec 2026 ~20:08 WAT, patch
    P-E5-B1-2/3): a per-odds-list hook cannot express ladder pricing --
    a ladder needs the whole rung group, not one odds list. Ladders are
    wired at INVENTORY level via price_ladders_for_event() below. This
    function is retained for backwards compatibility and always returns
    None (no override); non-ladder method overrides use devig_market's
    ``method`` / ``family`` parameters instead."""
    return None


def price_ladders_for_event(event):
    """Classify + price every Over/Under rung set in one fixture's live
    inventory, at inventory level (patch P-E5-B1-3; E5 ladder_interface.md
    SS2-SS3). Returns (by_line, refused_markets, groups) where:
      by_line: {(market_name, line): row} with row carrying p_fair_over,
        p_fair_under, margin_source, absolute_probability, method,
        per_line_booksum, naive_booksum_over (audit only).
      refused_markets: {market_name: reason} for groups E5 refused
        (kind "unknown" -- a deeper rung priced shorter than a shallower
        one: stale/corrupt feed) or errored. Their legs are SKIPPED
        (never priced across rungs); the fixture still gets its
        selection from the next-best story (rule 21).
      groups: the priced group dicts (audit).
    When E5 is not importable, returns ({}, {}, []) and the leg builders
    fall back to per-line two-way de-vig with the Over-only refusal
    (never 0.5). Group sizes outside 2-20 lines are logged on the
    returned dict (interface SS9: assert sane sizes). Real Bookie
    boards carry 11-line Over/Under ladders; the old 2-8 cap refused
    them (Holstein Kiel, 1 Dec) -- the cap is a sanity bound only."""
    markets = (event.get("odds") or {}).get("markets") or []
    e5 = _load_e5_ladder()
    by_line, refused, groups = {}, {}, []
    if e5 is None:
        return by_line, refused, groups
    try:
        detected = e5.detect_ladder_groups(
            markets, event_id=event.get("eventId"))
    except Exception:
        return by_line, refused, groups
    for group in detected:
        name = group.get("market_name")
        n_lines = len(group.get("lines") or [])
        if n_lines < 2 or n_lines > 20:
            refused["%s (group size %d)" % (name, n_lines)] = (
                "ladder group size outside 2-20 lines")
            continue
        try:
            priced = e5.devig_ladder_market(group)
        except Exception as exc:
            refused[name] = "devig_ladder_market raised %s: %s" % (
                type(exc).__name__, exc)
            continue
        if isinstance(priced, dict) and "error" in priced:
            refused[name] = priced["error"]
            continue
        if not isinstance(priced, dict):
            refused[name] = "unexpected ladder result shape"
            continue
        cls_over = (priced.get("classification_over") or {})
        if cls_over.get("kind") == "unknown" or cls_over.get("refused"):
            refused[name] = cls_over.get("reason", "unknown ladder kind")
            continue
        groups.append(priced)
        for row in priced.get("lines") or []:
            by_line[(name, row.get("line"))] = row
    return by_line, refused, groups


def _ladder_p_fair_over(line, sides, priced_row, family=None):
    """Fair P(Over line) for one ladder rung, or None if unpriceable
    (patch P-E5-B1-2, gap G-E5-1). Prefers the E5 per-line anchor /
    ratio-chain row; falls back to the line's own two-way book when
    both sides are present; returns None (never 0.5, never a duplicate
    of the Over odds) when the ladder is unanchored or the Under side
    is missing. Callers use the model probability as p_fair's fallback
    and flag the leg ``market_unpriceable: True``."""
    if priced_row is not None:
        if not priced_row.get("absolute_probability", True):
            return None
        p = priced_row.get("p_fair_over")
        if p is not None:
            return p
        return None
    if "under" in sides and "over" in sides:
        fair = devig_market([sides["over"], sides["under"]], "two_way",
                            family=family)
        return fair[0] if fair else None
    return None


def ladder_group_for(idx, family, market_name=None):
    """Assemble one E5 ladder group ({lines: [{line, over_odds,
    under_odds}]}) for a count/total family from the indexed inventory,
    or None when the family has fewer than 2 rungs. This is the input
    shape E5's ``devig_ladder_market`` consumes. Prefer
    price_ladders_for_event() (which runs E5's own detection); this
    helper exists for direct E5 calls in tests and tooling."""
    if family in ("goals", "total_goals"):
        lines = _ou_lines(idx)
    else:
        lines = _count_lines(idx, family)
    if len(lines) < 2:
        return None
    return {"event_id": idx.get("eventId"),
            "market_id": None,
            "market_name": market_name or family,
            "lines": [{"line": line,
                       "over_odds": sides.get("over"),
                       "under_odds": sides.get("under")}
                      for line, sides in sorted(lines.items())]}


def compare_devig_methods(scored_1x2):
    """P3 test gate: log-loss of OO-EPC vs Multiplicative/Shin/Power
    de-vigged 1X2 prices against outcomes, on scored fixtures.

    ``scored_1x2``: iterable of {"odds": [h, d, a], "outcome": 0|1|2}.
    Returns {method: {"logloss": float, "n": int}} plus "oo_epc_wins":
    True only when OO-EPC beats every other method. OO-EPC must win on
    1X2 before it becomes the default anywhere (proposals doc P3 test).
    Per-family validation is required before switching any other family.
    """
    methods = {"multiplicative": devig_proportional, "shin": devig_shin,
               "power": devig_power,
               "oo_epc": lambda o: devig_oo_epc(o)[0]}
    out = {}
    for name, fn in methods.items():
        tot, n = 0.0, 0
        for row in scored_1x2:
            try:
                probs = fn(row["odds"])
            except Exception:
                continue
            p = probs[row["outcome"]]
            if p is None or p <= 0:
                continue
            tot += -math.log(max(p, 1e-12))
            n += 1
        out[name] = {"logloss": (tot / n if n else None), "n": n}
    losses = {k: v["logloss"] for k, v in out.items()
              if v["logloss"] is not None}
    out["oo_epc_wins"] = bool(
        losses and losses.get("oo_epc") is not None
        and losses["oo_epc"] == min(losses.values()))
    return out


def validate_devig_default(scored_by_family):
    """Per-family validation gate for the OO-EPC default (E5 findings
    entry F-088; ladder_interface.md SS7). ``scored_by_family``:
    {family: [{"odds": [...], "outcome": int}, ...]} of SCORED fixtures,
    one family per list. Runs the per-family log-loss comparison
    (E5's compare_devig_logloss when importable, else
    compare_devig_methods) and returns {family: {"winner": str,
    "oo_epc_wins": bool, "logloss": {...}, "n": int,
    "revert_to": "legacy" | None}}. OO-EPC must win on 1X2; a family
    where it loses REVERTS to the legacy mapping -- but the reversion
    is APPLIED only by apply_family_devig_reversions(), never here, so
    the A4 gate / owner review acts on the decision, not an automatic
    switch. Until this runs on scored GOAT AI fixtures (first scored
    morning: 3 Dec 2026), the default is approved-but-unvalidated.

    Interface notes (fixed 1 Dec 2026): E5's compare_devig_logloss takes
    (odds, winner) TUPLES, not dict rows; the local compare_devig_methods
    keys its proportional method "multiplicative", not "proportional" --
    both are normalised here, so a key mismatch can never surface as a
    KeyError again."""
    e5 = _load_e5_ladder()
    out = {}
    for family, rows in (scored_by_family or {}).items():
        winner, oo_wins, logloss, n = None, False, {}, len(rows)
        tuples = [(r["odds"], r["outcome"]) for r in rows]
        if e5 is not None and hasattr(e5, "compare_devig_logloss"):
            try:
                res = e5.compare_devig_logloss(tuples)
                winner = res.get("winner")
                oo_wins = bool(res.get("oo_epc_wins"))
                logloss = {k: res.get(k) for k in
                           ("oo_epc", "proportional", "shin", "power")}
                n = res.get("n", len(rows))
            except Exception:
                res = None
        if winner is None:
            res = compare_devig_methods(rows)
            # Local keys: "multiplicative" == "proportional".
            logloss = {"oo_epc": res["oo_epc"]["logloss"],
                       "proportional": res["multiplicative"]["logloss"],
                       "shin": res["shin"]["logloss"],
                       "power": res["power"]["logloss"]}
            scored = {k: v for k, v in logloss.items() if v is not None}
            winner = min(scored, key=lambda k: scored[k]) if scored else None
            oo_wins = bool(res.get("oo_epc_wins"))
            n = len(rows)
        out[family] = {"winner": winner, "oo_epc_wins": oo_wins,
                       "logloss": logloss, "n": n,
                       "revert_to": None if oo_wins else "legacy"}
    return out


def apply_family_devig_reversions(decisions):
    """Apply the per-family reversions from validate_devig_default().
    Returns the applied log (family -> method) for the findings
    register. A family where OO-EPC lost reverts to "legacy"; a family
    where it won keeps the default (any prior override is cleared)."""
    applied = {}
    for family, dec in (decisions or {}).items():
        if dec.get("revert_to") == "legacy":
            set_family_devig_method(family, "legacy")
            applied[family] = "legacy"
        else:
            set_family_devig_method(family, None)
            applied[family] = "oo_epc (default kept)"
    return applied


# ---------------------------------------------------------------- features
# ORACLE ``tools/hfpts_cs_model.py::stats_lambdas`` + ``blended`` +
# ``shrunk_rate`` + ``rest_factor`` + ``count_lambda`` (design step 2).
# ADAPTATION: the feature row comes from the GOAT AI packet (Bookie NG
# inventory + gismo + football-data row + FotMob xG + last-5
# match_statistics), not ORACLE's football_data_features.py row. And where
# ORACLE returns None -> NO BET when any of the four rates is missing, the
# GOAT AI thin-data path (design C6) substitutes the league mean, flags
# thin_data: true, and lets the Data component + confidence discount carry
# the weakness -- never a no-bet for thin data (rule 21).


def rest_factor(rest_days, matches_last_14d):
    """Thresholded rest factor (D6, Phase 1).

    Replaces the linear +1%/day heuristic: 4-5 rest days have NO
    effect (1.0 exactly); <= 3 days -> 0.99 (0.98 with >= 4 matches
    in the last 14d); >= 6 days -> 1.01. Total range [0.98, 1.01] —
    the 1-2pp the evidence supports (Bengtsson et al.; Scoppa 2015).
    Falls back to the old linear heuristic only when the Slice D
    modules are absent (standalone use); with them landed (the live
    layout) the thresholded factor is always used.
    """
    if _SLICE_D_AVAILABLE:
        return rest_factor_thresholded(rest_days, matches_last_14d)
    f = 1.0
    if rest_days is not None:
        f += 0.01 * clip(rest_days - 4, 0, 3)
    if matches_last_14d is not None:
        f -= 0.01 * max(0, matches_last_14d - 3)
    return clip(f, 0.95, 1.05)




def _num(x, default=None):
    try:
        if x is None:
            return default
        v = float(x)
        if math.isnan(v) or math.isinf(v):
            return default
        return v
    except (TypeError, ValueError):
        return default


def _first(d, *keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return None


def build_features(event, fd_row=None, last5=None, enrichment=None):
    """Build the venue-split features row from the GOAT AI packet.

    Inputs (all optional except the event itself -- every missing input is
    a recorded fallback, never a crash):
      event: one entry of events.json (odds.markets, stats.* gismo blocks,
        external.fotmob / .elo / .weather, statscoverage).
      fd_row: the football-data features row for this fixture, if covered
        (venue-split blocks, last 10, 18 means, consistency, rest, referee,
        Elo) -- else None.
      last5: {"home": {...rates...}, "away": {...}} from the last-5
        match_statistics rates (rule 13/23: minimum sample 5 per team).
      enrichment: the enrichment_v2 entry for this fixture (injuries/news,
        previews, half-level timeline) if available.
    Returns a features dict with provenance per rate and the thin-data
    flags. ``venue_n`` is the smaller of the two sides' venue-match counts.
    """
    stats = event.get("stats") if isinstance(event.get("stats"), dict) else {}
    external = (event.get("external")
                if isinstance(event.get("external"), dict) else {})
    coverage = (event.get("statscoverage")
                if isinstance(event.get("statscoverage"), dict) else {})
    fd_row = fd_row if isinstance(fd_row, dict) else {}
    last5 = dict(last5) if isinstance(last5, dict) else {}
    enrichment = dict(enrichment) if isinstance(enrichment, dict) else {}
    # Gap-fill shapes land on the event enrichment. Supplied
    # enrichment wins key by key; gap data fills only absent keys
    # so corners and halves readers see the backfill.
    _event_enr = event.get("enrichment")
    if isinstance(_event_enr, dict):
        for _k, _v in _event_enr.items():
            enrichment.setdefault(_k, _v)

    feats = {"eventId": event.get("eventId"), "fallbacks": [],
             "thin_data": False, "thin_reasons": []}

    # --- xG (FotMob first, rule 20) -------------------------------------
    fotmob = external.get("fotmob") or {}
    xg_home = _first(fotmob.get("xg_home") or {}, "xg")
    xg_home_c = _first(fotmob.get("xg_home") or {}, "xg_conceded")
    xg_away = _first(fotmob.get("xg_away") or {}, "xg")
    xg_away_c = _first(fotmob.get("xg_away") or {}, "xg_conceded")
    played_h = _num(_first(fotmob.get("xg_home") or {}, "played"))
    played_a = _num(_first(fotmob.get("xg_away") or {}, "played"))
    # Per-side expected goals. Each side keeps its own source,
    # sample and weight. A total is divided only by that same
    # source sample. FotMob total with no played count is unusable
    # and never borrows a backfill sample.
    _side_source = {"home": "none", "away": "none"}
    _side_sample = {"home": None, "away": None}
    _side_cls = {"home": None, "away": None}
    _xg_kind = fotmob.get("xg_kind")
    for _side, _total, _total_c, _played in (
            ("home", xg_home, xg_home_c, played_h),
            ("away", xg_away, xg_away_c, played_a)):
        if _total is None or not _played:
            continue
        _cls = xg_provenance.classify_xg(
            source="fotmob", kind=_xg_kind)
        feats["xg_%s_pg" % _side] = _total / _played
        feats["xg_%s_conc_pg" % _side] = (_total_c or 0.0) / _played
        _side_source[_side] = "fotmob"
        _side_sample[_side] = _played
        _side_cls[_side] = _cls
    # Football-data fills only a missing side, capped at 0.5 because
    # its goals rates beside it come from the same feed.
    _fd_xg = None
    if feats.get("xg_home_pg") is None or \
            feats.get("xg_away_pg") is None:
        for _src in (fd_row, event.get("football_data") or {}):
            if isinstance(_src, dict) and isinstance(
                    _src.get("xg"), dict):
                _fd_xg = _src["xg"]
                break
    if _fd_xg:
        _cls = xg_provenance.classify_xg(
            source=_fd_xg.get("xg_src") or "football-data",
            kind=_fd_xg.get("xg_kind") or "real")
        _cls = dict(_cls, weight=min(_cls["weight"], 0.5))
        for _side in ("home", "away"):
            if feats.get("xg_%s_pg" % _side) is not None:
                continue
            _value = _num(_fd_xg.get(
                "%s_season_xg_for" % _side))
            if _value is None:
                continue
            feats["xg_%s_pg" % _side] = _value
            feats["xg_%s_conc_pg" % _side] = _num(_fd_xg.get(
                "%s_season_xg_against" % _side))
            _sample = _num(((fd_row.get(_side) or {}).get(
                "venue_n"))) if isinstance(fd_row, dict) else None
            # A missing venue count stays missing. Inventing a
            # sample would clear the slip sample floor on air.
            _side_sample[_side] = _sample
            if _side == "home":
                played_h = played_h or _side_sample[_side]
            else:
                played_a = played_a or _side_sample[_side]
            _side_source[_side] = "football-data"
            _side_cls[_side] = _cls
    # Event xG fills only a missing side. Canonical backfill label
    # is backfill_xg. Legacy gapfill spellings read as that label
    # and are never written back. Structured labels stay truthful.
    _pair = event.get("xg") if isinstance(event.get("xg"), dict) else {}
    for _side in ("home", "away"):
        if feats.get("xg_%s_pg" % _side) is not None:
            continue
        _row = _pair.get(_side) or {}
        if not isinstance(_row, dict):
            continue
        _xgf = _num(_row.get("xgf"))
        _xga = _num(_row.get("xga"))
        if _xgf is None or _xga is None:
            continue
        # No source on the block means no trusted label. The
        # backfill producers stamp backfill_xg explicitly.
        _raw_source = str(_row.get("src") or _row.get("source")
                          or "none").lower()
        _source = (xg_provenance.BACKFILL_XG_LABEL
                   if _raw_source in ("gapfill", "backfill",
                                      "xg_gapfill", "backfill_xg")
                   else _raw_source)
        # Bridge the stored per-side provenance kind/source into
        # xg_provenance instead of forcing kind real on every row.
        # Legacy untagged event blocks (no source, no kind) keep
        # their historical real fallback; explicit google_ai stays
        # low-confidence proxy and never counts as measured.
        _stored_kind = _row.get("kind") or _row.get("xg_kind")
        if _stored_kind:
            _cls = xg_provenance.classify_xg(source=_source,
                                             kind=_stored_kind)
        elif _source in ("none", ""):
            _cls = xg_provenance.classify_xg(source=_source, kind="real")
        else:
            _cls = xg_provenance.classify_xg(source=_source)
        if _source == "football-data":
            _cls = dict(_cls, weight=min(_cls["weight"], 0.5))
        if _row.get("xga_src") == "estimated":
            _cls = dict(_cls, kind="proxy",
                        weight=min(_cls["weight"], 0.5),
                        measured=False, low_confidence=True,
                        reason="estimated xGA (league mean), proxy weight")
        feats["xg_%s_pg" % _side] = _xgf
        feats["xg_%s_conc_pg" % _side] = _xga
        _side_sample[_side] = _num(_row.get("n"))
        if _side == "home":
            played_h = played_h or _side_sample[_side]
        else:
            played_a = played_a or _side_sample[_side]
        _side_source[_side] = _source
        _side_cls[_side] = _cls
    for _side in ("home", "away"):
        _cls = _side_cls[_side]
        feats["xg_%s_source" % _side] = _side_source[_side]
        feats["xg_%s_sample" % _side] = _side_sample[_side]
        feats["xg_w_%s" % _side] = _cls["weight"] if _cls else 0.0
        feats["xg_%s_kind" % _side] = _cls["kind"] if _cls else "none"
        feats["xg_%s_measured" % _side] = bool(
            _cls.get("measured")) if _cls else False
        feats["xg_%s_low_confidence" % _side] = bool(
            _cls.get("low_confidence")) if _cls else False
    _present = [_side for _side in ("home", "away")
                if _side_cls[_side] is not None]
    feats["xg_present"] = bool(_present)
    feats["xg_pair_complete"] = len(_present) == 2
    if len(_present) == 2:
        _pair_cls = xg_provenance.classify_xg_pair(
            _side_cls["home"], _side_cls["away"])
        feats["xg_kind"] = _pair_cls["kind"]
        # Pair weight is the weaker side, never the stronger claim.
        feats["xg_w_used"] = min(feats["xg_w_home"],
                                 feats["xg_w_away"])
        feats["xg_measured_pair"] = bool(_pair_cls.get("measured"))
        feats["xg_low_confidence"] = bool(
            _pair_cls.get("low_confidence"))
    elif _present:
        feats["xg_kind"] = _side_cls[_present[0]]["kind"]
        feats["xg_w_used"] = feats["xg_w_%s" % _present[0]]
        feats["xg_measured_pair"] = False
        feats["xg_low_confidence"] = bool(
            _side_cls[_present[0]].get("low_confidence"))
    else:
        feats["xg_kind"] = "none"
        feats["xg_w_used"] = 0.0
        feats["xg_measured_pair"] = False
        feats["xg_low_confidence"] = False
    _sources = [_side_source[_side] for _side in _present]
    feats["xg_source"] = ("+".join(dict.fromkeys(_sources))
                          if _sources else "none")
    feats["xg_src"] = feats["xg_source"]
    feats["xg_share"] = (1.0 if feats["xg_pair_complete"] else
                         0.5 if _present else 0.0)
    # D-25: quarantine an out-of-bounds xG rate at the point it is
    # computed. Setting it to None is the safe fallback: _blend() in
    # stats_lambdas skips a None xG, _rate() falls through to the next
    # branch, and central_estimate skips the xG model. The fixture's
    # data tier drops (thin_data) until the field is cleared.
    if _RATE_QUARANTINE_AVAILABLE:
        for _key, _field in (
                ("xg_home_pg", "xg_pg"), ("xg_home_conc_pg", "xg_conceded_pg"),
                ("xg_away_pg", "xg_pg"), ("xg_away_conc_pg", "xg_conceded_pg")):
            _v = feats.get(_key)
            if _v is not None:
                _ok, _why = _rq.check_rate(_field, _v)
                if not _ok:
                    _rq.apply_quarantine(feats, _field, _v, _why)
                    feats[_key] = None

    # --- football-data row (venue splits where covered) ------------------
    # Option E (3 Dec 2026): the raw football-data block shape is
    # accepted here, not only the adapter's normalised row. The block
    # carries teams.{home,away}.season_rates (venue-split season
    # rates) + base_rates (league means); the CLI used to pass the
    # whole {"blocks": {...}} document as fd_by_id, so fd_row was
    # None on every fixture and every rate fell back to the league
    # mean. Normalising here (and unwrapping "blocks" in main) is the
    # fix for that half of the fixture-blindness.
    if isinstance(fd_row, dict) and isinstance(fd_row.get("teams"), dict):
        _teams = fd_row.get("teams") or {}
        _norm = {}
        for _side in ("home", "away"):
            _sr = (_teams.get(_side) or {}).get("season_rates") or {}
            if not _sr:
                continue
            _venue_key = ("matches_home" if _side == "home"
                          else "matches_away")
            _n = int(_num(_sr.get(_venue_key), 0) or 0)
            if _side == "home":
                _blk = {"goals_for_home": _sr.get("goals_for_home"),
                        "goals_against_home":
                            _sr.get("goals_against_home"),
                        "att_home": _sr.get("goals_for_home"),
                        "def_home": _sr.get("goals_against_home"),
                        "gf_home": _sr.get("goals_for_home"),
                        "ga_home": _sr.get("goals_against_home")}
            else:
                _blk = {"goals_for_away": _sr.get("goals_for_away"),
                        "goals_against_away":
                            _sr.get("goals_against_away"),
                        "att_away": _sr.get("goals_for_away"),
                        "def_away": _sr.get("goals_against_away"),
                        "gf_away": _sr.get("goals_for_away"),
                        "ga_away": _sr.get("goals_against_away")}
            _blk["n"] = _n
            _blk["venue_n"] = _n
            _blk["matches"] = _n
            _norm[_side] = _blk
        if _norm:
            fd_row = dict(fd_row)
            fd_row.update(_norm)
    # A raw football-data block carries its own "covered" flag; an
    # uncovered block is a non-empty dict with no rates, so bool(fd_row)
    # alone would overstate coverage (and the Data component with it).
    # Adapter rows carry no "covered" key and keep the old rule.
    feats["fd_covered"] = (bool(fd_row.get("covered"))
                           if isinstance(fd_row, dict)
                           and "covered" in fd_row else bool(fd_row))
    fd_home = fd_row.get("home") or fd_row.get("home_block") or {}
    fd_away = fd_row.get("away") or fd_row.get("away_block") or {}
    feats["fd_home"] = fd_home
    feats["fd_away"] = fd_away
    # D-18 (10 Dec 2026): the football-data measured Both Halves block
    # (season half-time scores) — the story's first-choice rate source.
    feats["fd_measured_both_halves"] = (
        fd_row.get("measured_both_halves")
        if isinstance(fd_row, dict) and feats["fd_covered"] else None)
    # League total goals per match behind the fd block (pi-ratings
    # split anchor); None when the block is uncovered.
    feats["fd_league_total"] = _num(
        ((fd_row.get("base_rates") or {}).get("avg_goals_per_match")
         if isinstance(fd_row, dict) else None))

    # --- Option E: goal-timing halves + pi-ratings (fixture-level) ------
    # goal_timing_halves (enrichment, Sportradar gismo last-10): the
    # per-side 1H+2H goals for/against averages ARE the venue-split
    # goals rates over the last 10 matches -- the fixture-level source
    # that exists on (nearly) every fixture even where football-data
    # does not cover the league. A side is usable only with >= 3
    # matches (the engine's NE28 quarantine) and a Verified status;
    # anything else falls through to the next source, never invented.
    # pi_ratings (event, attached by the pi-ratings CLI step): the
    # covered block's expected goal difference, used at the lambda
    # level in stats_lambdas when every goals rate fell back.
    _gth = (enrichment or {}).get("goal_timing_halves") or {}

    def _timing_side(side):
        blk = _gth.get(side) or {}
        n = _num(blk.get("matches")) or 0
        status = blk.get("status")
        usable = bool(n >= 3 and (status is None or status == "Verified"))
        gf = None
        ga = None
        if usable:
            gf1 = _num(blk.get("avg_1h_goals_for"))
            gf2 = _num(blk.get("avg_2h_goals_for"))
            ga1 = _num(blk.get("avg_1h_goals_against"))
            ga2 = _num(blk.get("avg_2h_goals_against"))
            if gf1 is not None and gf2 is not None:
                gf = gf1 + gf2
            if ga1 is not None and ga2 is not None:
                ga = ga1 + ga2
            if gf is None or ga is None:
                usable = False
        return {"goals_for": gf, "goals_against": ga,
                "matches": int(n), "usable": usable,
                # D-18: the counted 2+-goal-half matches behind the
                # measured Both Halves rate (None when the block has none).
                "two_plus_goal_half_matches": _num(blk.get("two_plus_goal_half_matches")),
                "h1_goals_for": _num(blk.get("avg_1h_goals_for")),
                "h2_goals_for": _num(blk.get("avg_2h_goals_for"))}
    _gth_h = _timing_side("home")
    _gth_a = _timing_side("away")
    _h1_share = None
    if _gth_h["usable"] and _gth_a["usable"]:
        _tot1 = (_gth_h["h1_goals_for"] or 0.0) + (
            _gth_a["h1_goals_for"] or 0.0)
        _tot2 = (_gth_h["h2_goals_for"] or 0.0) + (
            _gth_a["h2_goals_for"] or 0.0)
        if _tot1 + _tot2 > 0:
            _h1_share = clip(_tot1 / (_tot1 + _tot2), 0.2, 0.7)
    feats["goal_timing"] = {"home": _gth_h, "away": _gth_a,
                            "h1_share": _h1_share,
                            "h1_share_source": (
                                "goal-timing-halves"
                                if _h1_share is not None else None)}
    _pi = event.get("pi_ratings") or {}
    _pi_feats = (_pi.get("features") or {}) if isinstance(_pi, dict) else {}
    feats["pi_ratings_covered"] = bool(
        isinstance(_pi, dict) and _pi.get("covered"))
    feats["pi_expected_gd"] = _num(
        _pi_feats.get("pi_expected_gd"),
        _num(_pi.get("pi_expected_gd")) if isinstance(_pi, dict) else None)
    feats["pi_league_total"] = feats["fd_league_total"]

    # --- venue match counts (the MIN_VENUE_N flag threshold) -------------
    def _venue_n(block, side_last5):
        for src in (block.get("venue_n"), block.get("n_venue"),
                    block.get("matches"), side_last5.get("n")):
            v = _num(src)
            if v is not None:
                return int(v)
        return 0
    # Backfilled recent-results stats derive last-five goals rates
    # when the adapter supplied no side. Existing last5 data wins.
    # This is the consumption wire for stats.recentGoals and form:
    # central form-goals models read goals_for and goals_against.
    _recent = stats.get("recentGoals")
    _recent = _recent if isinstance(_recent, dict) else {}
    _form_block = stats.get("form")
    _form_block = _form_block if isinstance(_form_block, dict) else {}
    def _valid_rate(value, ceiling):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and _num(value) is not None
                and 0.0 <= float(value) <= ceiling)
    def _valid_sample(value, minimum):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and _num(value) is not None
                and float(value).is_integer()
                and minimum <= int(value) <= 100)
    for _side in ("home", "away"):
        _row = _recent.get(_side)
        if not isinstance(_row, dict):
            continue
        if not (_valid_rate(_row.get("scored_avg"), 6.0)
                and _valid_rate(_row.get("conceded_avg"), 6.0)
                and _valid_sample(_row.get("n"), 3)):
            continue
        _existing = last5.get(_side)
        _existing = dict(_existing) if isinstance(_existing, dict) else {}
        _filled = False
        if _num(_existing.get("goals_for")) is None:
            _existing["goals_for"] = float(_row["scored_avg"])
            _filled = True
        if _num(_existing.get("goals_against")) is None:
            _existing["goals_against"] = float(_row["conceded_avg"])
            _filled = True
        if not _filled:
            continue
        if not _valid_sample(_existing.get("n"), 1):
            _existing["n"] = int(_row["n"])
        _letters = ((_form_block.get(_side) or {}).get("last5")
                    if isinstance(_form_block.get(_side), dict) else None)
        if _letters and not _existing.get("form"):
            _existing["form"] = _letters
        last5[_side] = _existing
    l5h = last5.get("home") or {}
    l5a = last5.get("away") or {}
    feats["venue_n_home"] = _venue_n(fd_home, l5h)
    feats["venue_n_away"] = _venue_n(fd_away, l5a)
    feats["venue_n"] = min(feats["venue_n_home"], feats["venue_n_away"])
    # F-344 shadow: gismo season-table venue splits (played_home for the
    # home team, played_away for the away team) were acquired but never
    # read, so venue_n was 0 on 583/633 fresh-board fixtures. Record the
    # would-be venue_n/thin state only; live gate unchanged until the
    # shadow proves calibration/CLV over scored days.
    def _gismo_played(side, key):
        mp = ((enrichment or {}).get("enrichment") or {}).get(
            "match_performance") or {}
        blk = ((mp.get(side) or {}).get(key) or {})
        return _num(blk.get("value") if isinstance(blk, dict) else blk)
    feats["venue_n_gismo_home"] = int(_gismo_played("home", "played_home") or 0)
    feats["venue_n_gismo_away"] = int(_gismo_played("away", "played_away") or 0)
    feats["venue_n_shadow"] = min(
        max(feats["venue_n_home"], feats["venue_n_gismo_home"]),
        max(feats["venue_n_away"], feats["venue_n_gismo_away"]))
    feats["venue_n_shadow_source"] = (
        "gismo-season-tables" if min(feats["venue_n_gismo_home"],
        feats["venue_n_gismo_away"]) > feats["venue_n"] else "existing")
    feats["story_thin_shadow"] = bool(feats["venue_n_shadow"] < MIN_VENUE_N)
    # F-344 live root fix (Peter: data exists, do not block): the sample
    # behind the rates actually used counts. Goal-timing halves carry
    # matches per side (387/632 both >=5 on 12 Dec) and gismo splits
    # carry venue played counts; either proves sample adequacy.
    _gth_n = min(_gth_h["matches"], _gth_a["matches"]) if (
        _gth_h["usable"] and _gth_a["usable"]) else 0
    feats["sample_n_goal_timing"] = _gth_n
    _mp = ((enrichment or {}).get("enrichment") or {})
    _season_ns = []
    for _side in ("home", "away"):
        _samp = (((_mp.get("match_performance") or {}).get(_side) or {})
                 .get("over_pct_sample") or {})
        _samp = _samp.get("value") if isinstance(_samp, dict) else _samp
        _season_ns.append(int(_num((_samp or {}).get("matches")) or 0)
                          if isinstance(_samp, dict) else 0)
    feats["sample_n_season"] = min(_season_ns) if _season_ns else 0
    feats["venue_n_effective"] = max(feats["venue_n"],
                                     feats["venue_n_shadow"], _gth_n,
                                     feats["sample_n_season"])
    feats["venue_n"] = feats["venue_n_effective"]
    feats["last5_present"] = bool(l5h or l5a)
    feats["last5_home"] = l5h
    feats["last5_away"] = l5a
    if feats["venue_n"] < MIN_VENUE_N:
        feats["thin_data"] = True
        feats["thin_reasons"].append(
            "venue_n %d < %d" % (feats["venue_n"], MIN_VENUE_N))

    # --- venue-split goals rates (attack / defence, home and away) -------
    # Order of preference per rate (Option E, 3 Dec 2026): football-data
    # venue block -> FotMob xG per game -> goal-timing halves (last-10
    # observed goals rates, the fixture-level source present on nearly
    # every fixture) -> last-5 rates (D6-demoted) -> league mean
    # (thin-data fallback, flagged). The goal-timing level sits above
    # last-5 deliberately: a 10-match observed rate is more stable
    # than the 5-match form rate the D6 rule demotes to +/-0.10 gpg.
    # Each branch returns (value, source, n): n is the sample behind
    # the rate, for the shrinkage in stats_lambdas.
    lg_h, lg_a = LEAGUE_DEFAULTS["goals_home"], LEAGUE_DEFAULTS["goals_away"]

    def _season_rate(label):
        mp = ((enrichment or {}).get("enrichment") or {})
        side = "home" if label.startswith("home") else "away"
        sec = "attacking" if "attack" in label else "defensive"
        key = ("goals_scored_per_match" if sec == "attacking"
               else "goals_conceded_per_match")
        blk = ((mp.get(sec) or {}).get(side) or {}).get(key) or {}
        v = _num(blk.get("value") if isinstance(blk, dict) else blk)
        if v is None:
            return None
        samp = (((mp.get("match_performance") or {}).get(side) or {})
                .get("over_pct_sample") or {})
        samp = samp.get("value") if isinstance(samp, dict) else samp
        n = int(_num((samp or {}).get("matches")) or 0) if isinstance(samp, dict) else 0
        return v, n

    def _resolve_rate(fd_block, fd_keys, xg_val, xg_n, gth_val, gth_n,
                      l5_val, l5_n, league, label, xg_source=None):
        for key in fd_keys:
            v = _num(fd_block.get(key))
            if v is not None:
                return v, "football-data", int(
                    _num(fd_block.get("n"))
                    or _num(fd_block.get("venue_n"))
                    or _num(fd_block.get("matches")) or 0)
        if xg_val is not None:
            return xg_val, xg_source or "fotmob", int(xg_n or 0)
        if gth_val is not None:
            return gth_val, "goal-timing-halves", int(gth_n or 0)
        # F-344: season attacking/defensive per-match rates already in
        # enrichment (572/632 fixtures) before league mean.
        _season = _season_rate(label)
        if _season is not None:
            return _season[0], "enrichment-season-rate", _season[1]
        if l5_val is not None:
            if _SLICE_D_AVAILABLE:
                # D6: last-5 demoted — anchored on the baseline with
                # quarter weight on the deviation, capped at 0.10 gpg.
                # Baseline here is the league mean: the fd season rate
                # (the true baseline) was already preferred above and
                # is absent when this branch is reached.
                return demote_form(l5_val, league), "last5-demoted", int(
                    l5_n or 0)
            return l5_val, "last5", int(l5_n or 0)
        feats["fallbacks"].append(label)
        feats["thin_data"] = True
        feats["thin_reasons"].append("%s missing -> league mean" % label)
        return league, "league-mean", 0

    # D-25: the resolved goals rate is checked against its plausibility
    # bound before it is used. A rate outside the bound is quarantined
    # (never silently used): the fixture's data tier drops and the rate
    # falls back to the league mean exactly like a missing rate.
    def _rate(fd_block, fd_keys, xg_val, xg_n, gth_val, gth_n,
              l5_val, l5_n, league, label, field="goals_for_pg",
              league_total=None, xg_source=None):
        value, source, n = _resolve_rate(
            fd_block, fd_keys, xg_val, xg_n, gth_val, gth_n,
            l5_val, l5_n, league, label, xg_source=xg_source)
        if source == "league-mean":
            return value, source, n
        if _RATE_QUARANTINE_AVAILABLE:
            ok, why = _rq.check_rate(field, value, league_total)
            if not ok:
                _rq.apply_quarantine(feats, field, value, why)
                return league, "league-mean", 0
        return value, source, n

    lg_total = feats.get("fd_league_total")

    feats["ah"], feats["ah_src"], feats["n_ah"] = _rate(
        fd_home, ("att_home", "attack_home", "goals_for_home", "gf_home"),
        feats.get("xg_home_pg"), played_h,
        _gth_h["goals_for"], _gth_h["matches"],
        _num(l5h.get("goals_for")), _num(l5h.get("n")),
        lg_h, "home attack", field="goals_for_pg", league_total=lg_total,
        xg_source=feats.get("xg_home_source"))
    feats["da"], feats["da_src"], feats["n_da"] = _rate(
        fd_away, ("def_away", "defence_away", "goals_against_away", "ga_away"),
        feats.get("xg_away_conc_pg"), played_a,
        _gth_a["goals_against"], _gth_a["matches"],
        _num(l5a.get("goals_against")), _num(l5a.get("n")),
        lg_h, "away defence", field="goals_against_pg", league_total=lg_total,
        xg_source=feats.get("xg_away_source"))
    feats["aa"], feats["aa_src"], feats["n_aa"] = _rate(
        fd_away, ("att_away", "attack_away", "goals_for_away", "gf_away"),
        feats.get("xg_away_pg"), played_a,
        _gth_a["goals_for"], _gth_a["matches"],
        _num(l5a.get("goals_for")), _num(l5a.get("n")),
        lg_a, "away attack", field="goals_for_pg", league_total=lg_total,
        xg_source=feats.get("xg_away_source"))
    feats["dh"], feats["dh_src"], feats["n_dh"] = _rate(
        fd_home, ("def_home", "defence_home", "goals_against_home", "ga_home"),
        feats.get("xg_home_conc_pg"), played_h,
        _gth_h["goals_against"], _gth_h["matches"],
        _num(l5h.get("goals_against")), _num(l5h.get("n")),
        lg_a, "home defence", field="goals_against_pg", league_total=lg_total,
        xg_source=feats.get("xg_home_source"))
    if min(feats["n_ah"], feats["n_da"], feats["n_aa"], feats["n_dh"]) < MIN_PLAYED:
        feats["thin_data"] = True
        feats["thin_reasons"].append(
            "a goals rate rests on < %d games" % MIN_PLAYED)

    # --- count rates (last-5 match_statistics; rule 13/23: min sample 5) -
    def _count_rate(side_l5, key, league):
        v = _num(side_l5.get(key))
        n = _num(side_l5.get("n")) or 0
        # D-25: check the RAW rate against its plausibility bound before
        # any shrinkage. A corrupt value shrunk toward the mean still
        # carries corruption, so the field is quarantined and the rate
        # falls back to the league mean exactly like a missing rate.
        if v is not None and _RATE_QUARANTINE_AVAILABLE:
            ok, why = _rq.check_rate(key + "_pg", v)
            if not ok:
                _rq.apply_quarantine(feats, key + "_pg", v, why)
                return league, 0, "league-mean"
        if v is not None and n >= 5:
            return v, int(n), "last5"
        if v is not None and n >= 2:
            # n = 2 is quarantined by rule 13/23: shrink hard to the mean.
            return shrunk_rate(v, n, league, k=12), int(n), "last5-shrunk"
        return league, 0, "league-mean"
    feats["counts"] = {}
    for fam, key in (("corners", "corners"), ("cards", "cards"),
                     ("shots", "shots"), ("fouls", "fouls"),
                     ("offsides", "offsides")):
        lg = LEAGUE_DEFAULTS[fam]
        h, nh, sh = _count_rate(l5h, key, lg)
        a, na, sa = _count_rate(l5a, key, lg)
        feats["counts"][fam] = {"home": h, "away": a, "n_home": nh,
                                "n_away": na, "src_home": sh, "src_away": sa,
                                # Per-match count sequences (P2 serial-
                                # correlation term): the packet carries them
                                # as seq_<family> per side when available.
                                "seq_home": l5h.get("seq_" + fam),
                                "seq_away": l5a.get("seq_" + fam)}

    # --- Referee card rate (computed from acquired season stats) ---
    # referee_avg comes from the livescore prep join (gismo
    # referee_seasonstats: totalcards/matches with sample size). Only a
    # usable row (n>=10) moves the cards count total, shrunk toward
    # the league total and capped; weak or missing rows are neutral
    # and recorded. Cards family is record-only, so this moves the
    # candidate probability on the record, never a selection by itself.
    _ref_avg = ((enrichment.get("livescore_prep") or {})
                .get("referee_avg"))
    if not (isinstance(_ref_avg, dict) and (
            _ref_avg.get("cards_per_game") is not None or
            _ref_avg.get("cards_avg") is not None or
            _ref_avg.get("cards_per_match") is not None)):
        # Backfill referee shape: average, sample and scope travel
        # together. A four match current-season average is named
        # as that scope and cannot satisfy the ten match rule in
        # apply_referee_card_rate.
        _event_referee = event.get("referee") if isinstance(
            event.get("referee"), dict) else {}
        if _event_referee:
            _ref_avg = {
                "cards_avg": _event_referee.get("cards_avg"),
                "cards_per_match":
                    _event_referee.get("cards_per_match"),
                "cards_sample":
                    _event_referee.get("cards_sample"),
                "cards_scope": _event_referee.get("cards_scope"),
                "source": _event_referee.get("source")}
    _cards_adj, _ref_info = apply_referee_card_rate(
        {"home": feats["counts"]["cards"]["home"],
         "away": feats["counts"]["cards"]["away"]}, _ref_avg)
    feats["counts"]["cards"]["home"] = _cards_adj["home"]
    feats["counts"]["cards"]["away"] = _cards_adj["away"]
    feats["referee_cards"] = _ref_info

    # --- Corners mu from reconciled rates (F-338, 12 Dec 2026) ----------
    # 12 Dec probe: mu_corners was the constant 9.5 on all 633 story
    # verdicts because last-5 count rates were absent, while enrichment
    # carried corners_lastxextended for/against on 625 fixtures (122 of
    # 123 corners-offered) that build_features never read. Reconcile in
    # order: lastxextended for/against FIRST (n>=3, mu_side=(for+opp
    # against)/2, shrunk n/(n+5) to the league team mean) -- Slice 4
    # P0 (13 Dec audit): the last-5 rate is for-only and unverified, so
    # it must never outrank verified for+against rates; it stands only
    # when lastx is absent. Then season average (labelled, stronger
    # shrinkage k=15) when last-5 is also thin. The split then carries
    # the measured home advantage (+0.95 corners/match, goat_scoring
    # CORNER_HOME_ADVANTAGE; total unchanged) -- no home split was
    # overrating away sides and skewing picks to Away Over lines.
    # Provenance rides on feats/counts; never a silent constant when a
    # labelled source exists. NB selectable flag stays OFF (proof bar
    # unmet); this only makes the story mu data-backed.
    feats["corners_rates_verified"] = False
    feats["corners_mu_source"] = None
    feats["corners_thin"] = False
    feats["corners_partial"] = False
    feats["corners_sample"] = {"home": 0, "away": 0}
    feats["corners_gap"] = None
    _cc = feats["counts"]["corners"]
    if True:
        _ngr = enrichment.get("non_goal_rates")
        _ngr = _ngr if isinstance(_ngr, dict) else {}
        _lx = {}
        for _side in ("home", "away"):
            _side_rates = _ngr.get(_side)
            _side_rates = _side_rates if isinstance(_side_rates, dict) else {}
            _blk = _side_rates.get("corners_lastxextended") or {}
            _lx[_side] = _blk if isinstance(_blk, dict) else {}
        _lg_c = LEAGUE_DEFAULTS["corners"]
        def _lx_ok(side, opp):
            return (_num(_lx[side].get("for_avg")) is not None
                    and _num(_lx[opp].get("against_avg")) is not None
                    and (_num(_lx[side].get("for_n")) or 0) >= 3
                    and (_num(_lx[opp].get("against_n")) or 0) >= 3)
        if _lx_ok("home", "away") and _lx_ok("away", "home"):
            for _side, _opp in (("home", "away"), ("away", "home")):
                _raw = (_num(_lx[_side]["for_avg"])
                        + _num(_lx[_opp]["against_avg"])) / 2.0
                _n = int(min(_num(_lx[_side]["for_n"]),
                             _num(_lx[_opp]["against_n"])))
                _cc[_side] = shrunk_rate(_raw, _n, _lg_c, k=5)
                _cc["n_" + _side] = _n
                _cc["src_" + _side] = "corners_lastxextended"
                _cc["raw_" + _side] = round(_raw, 3)
            feats["corners_rates_verified"] = True
            feats["corners_mu_source"] = "corners_lastxextended"
        elif min(_cc["n_home"], _cc["n_away"]) < 5:
            _season = {}
            for _side in ("home", "away"):
                _side_rates = _ngr.get(_side)
                _side_rates = (_side_rates if isinstance(_side_rates, dict)
                               else {})
                _fb = _side_rates.get("season_average_fallback") or {}
                _ck = (_fb.get("corner_kicks") or {}) if isinstance(
                    _fb, dict) else {}
                _season[_side] = _ck
            if all(isinstance(_season[s], dict)
                   and _valid_rate(_season[s].get("avg"), 20.0)
                   and _valid_sample(_season[s].get("matches"), 1)
                   for s in ("home", "away")):
                for _side in ("home", "away"):
                    _raw = _num(_season[_side]["avg"])
                    _n = int(_num(_season[_side].get("matches")) or 0)
                    _cc[_side] = shrunk_rate(_raw, _n, _lg_c, k=15)
                    _cc["n_" + _side] = _n
                    _cc["src_" + _side] = "season_average"
                    _cc["raw_" + _side] = round(_raw, 3)
                feats["corners_mu_source"] = "season_average"
    # Gap-filled corners for and against. Verified lastx, season
    # average and structured last-five counts above win. A thin
    # one-row sample is still data: shrink it toward the league team
    # mean, carry the sample, and label it thin. It is never given
    # an acquisition tag or confidence penalty downstream.
    if feats["corners_mu_source"] is None:
        _enrichment_gap = {}
        for _side in ("home", "away"):
            _side_rates = _ngr.get(_side)
            _side_rates = _side_rates if isinstance(_side_rates, dict) else {}
            _blk = _side_rates.get("corners_gapfill")
            if isinstance(_blk, dict):
                _enrichment_gap[_side] = _blk
        def _candidate_blocks():
            _oracle = event.get("oracle_stats")
            _oracle = _oracle if isinstance(_oracle, dict) else {}
            _stats_block = event.get("stats")
            _stats_block = (_stats_block if isinstance(_stats_block, dict)
                            else {})
            for _block in (_oracle.get("recentCorners"),
                           _stats_block.get("recentCorners"),
                           event.get("corners"), _enrichment_gap):
                if isinstance(_block, dict) and _block:
                    yield _block
        _blocks = list(_candidate_blocks())
        def _corner_part(side, kind):
            _value_keys = (("for_avg", "for") if kind == "for"
                           else ("against_avg", "against"))
            _sample_keys = (("for_n", "n") if kind == "for"
                            else ("against_n", "n"))
            for _block in _blocks:
                _row = _block.get(side)
                if not isinstance(_row, dict):
                    continue
                _value = next((_row[key] for key in _value_keys
                               if key in _row), None)
                _sample = next((_row[key] for key in _sample_keys
                                if key in _row), None)
                if (_valid_rate(_value, 20.0)
                        and _valid_sample(_sample, 1)):
                    return float(_value), int(_sample)
            return None
        _filled = {}
        for _side, _opp in (("home", "away"), ("away", "home")):
            _parts = [part for part in (
                _corner_part(_side, "for"),
                _corner_part(_opp, "against")) if part is not None]
            if not _parts:
                continue
            _n = min(part[1] for part in _parts)
            _existing_n = int(_num(_cc.get("n_" + _side)) or 0)
            # Structured counts win. The one exception is a stronger
            # for-and-against sample replacing a shrunk last-five
            # count below the five-match sample floor.
            if _existing_n >= 5 or (_existing_n >= 2 and _n < 5):
                continue
            _raw = sum(part[0] for part in _parts) / len(_parts)
            _partial = len(_parts) < 2
            _cc[_side] = shrunk_rate(_raw, _n, _lg_c, k=5)
            _cc["n_" + _side] = _n
            _cc["src_" + _side] = (
                "corners_gapfill"
                + ("_partial" if _partial else "")
                + ("_thin" if _n < 5 else ""))
            _cc["raw_" + _side] = round(_raw, 3)
            _filled[_side] = {"n": _n, "partial": _partial}
        if _filled:
            _partial = (len(_filled) < 2
                        or any(v["partial"] for v in _filled.values()))
            feats["corners_partial"] = _partial
            _other_sample = min(
                int(_num(_cc.get("n_" + _side)) or 0)
                for _side in ("home", "away"))
            _thin = _other_sample < 5
            if len(_filled) == 1 and _other_sample >= 1:
                _source = "mixed_corners"
            else:
                _source = "corners_gapfill"
            feats["corners_mu_source"] = (
                _source + ("_partial" if _partial else "")
                + ("_thin" if _thin else ""))
    feats["corners_sample"] = {
        "home": int(_num(_cc.get("n_home")) or 0),
        "away": int(_num(_cc.get("n_away")) or 0)}
    if feats["corners_mu_source"] is None and min(
            _cc["n_home"], _cc["n_away"]) >= 5:
        feats["corners_mu_source"] = "last5_for_only_unverified"
    elif feats["corners_mu_source"] is None and min(
            _cc["n_home"], _cc["n_away"]) >= 2:
        feats["corners_mu_source"] = "last5_shrunk_thin"
    feats["corners_thin"] = bool(
        feats["corners_mu_source"]
        and min(feats["corners_sample"].values()) < 5)
    _missing_corners = [
        _side for _side in ("home", "away")
        if feats["corners_sample"][_side] < 1]
    if _missing_corners:
        feats["corners_gap"] = (
            "corners rates not publicly available for "
            + " and ".join(_missing_corners) + " team"
            + ("s" if len(_missing_corners) > 1 else ""))
    elif feats.get("corners_partial"):
        feats["corners_gap"] = (
            "corners for-and-against evidence is partial; "
            "one side of each rate is not publicly available")
    # Venue split: home +HA/2, away -HA/2 (total unchanged). Applies
    # to every source incl. league-mean prior (5.225/4.275, not
    # 4.75/4.75) -- the measured split is the prior, not symmetry.
    _cc["home"] = max(0.1, _cc["home"] + 0.95 / 2.0)
    _cc["away"] = max(0.1, _cc["away"] - 0.95 / 2.0)
    feats["corners_venue_split"] = True

    # --- Slice C: D4 (P6) game-state adjustment + D18 shots split -------
    # P6: a last-5 count rate earned mostly while trailing is pulled
    # toward its tied-game value (and vice versa) when the packet
    # carries the average state mix (last5[side]["state_mix"] -- see
    # PATCHES.md for the packet-adapter contract). League-mean fallback
    # rates are NOT adjusted (there is no state to adjust). With no
    # state data the rate stands unchanged and the info records why --
    # the graceful-degradation path, never an invented adjustment.
    # D18: the shots split (on-target / off-target / blocked) per side,
    # so the story selector records the components separately instead
    # of collapsing them into one "shots" number (Q7).
    feats["shots_split"] = {}
    if _SLICE_C_AVAILABLE:
        for fam in ("corners", "shots"):
            c = feats["counts"][fam]
            for side, l5 in (("home", l5h), ("away", l5a)):
                if c["src_%s" % side].startswith("last5"):
                    mix = l5.get("state_mix") if isinstance(l5, dict) else None
                    adj, info = adjust_count_rate_for_game_state(
                        c[side], mix, fam)
                    c[side] = adj
                    c["state_adj_%s" % side] = info
                else:
                    c["state_adj_%s" % side] = {
                        "game_state_adjusted": False,
                        "reason": "league-mean fallback rate"}
        for side, l5 in (("home", l5h), ("away", l5a)):
            if isinstance(l5, dict) and (
                    l5.get("shots_on_target") is not None
                    or l5.get("shots_off_target") is not None
                    or l5.get("shots_blocked") is not None):
                feats["shots_split"][side] = split_shots(
                    l5.get("shots_on_target"), l5.get("shots_off_target"),
                    l5.get("shots_blocked"))
            else:
                feats["shots_split"][side] = split_shots()

    # --- Slice C: D17 formation (Q4) ------------------------------------
    # Formation comes from the lineups under rule 16 (enrichment
    # "lineups" block, else event external "lineups"). Missing formation
    # falls back to the league mean (multipliers 1.00) with a dedicated
    # thin-data flag. It is deliberately NOT folded into
    # feats["thin_data"]: validator rule V-T1 binds thin_data to
    # data_100 < 40, and formation coverage is a separate completeness
    # dimension (lineups arrive ~60 min before kick-off; the morning run
    # usually has none). The flag lives on feats["formation_thin"].
    feats["formation"] = None
    feats["formation_thin"] = False
    if _SLICE_C_AVAILABLE:
        lineups = (enrichment or {}).get("lineups") or external.get("lineups")
        # Audit fix 6 (13 Dec 2026): packets that bypass the adapter
        # still carry the avg-squad (season-usual) formation in
        # distill_additions / tactical cells. Feed it as UNCONFIRMED
        # (half prior, provenance recorded), present-only; a real
        # lineups block always wins per side.
        _enr = enrichment or {}
        _da_form = (_enr.get("distill_additions") or {}).get(
            "formation") or {}
        _tac = ((_enr.get("enrichment") or {}).get("tactical") or {})
        if _da_form or _tac:
            lineups = dict(lineups) if isinstance(lineups, dict) else {}
            for _side in ("home", "away"):
                _blk = lineups.get(_side)
                if isinstance(_blk, dict) and _blk.get("formation"):
                    continue
                _form = _da_form.get(_side)
                if not _form:
                    _cell = (_tac.get(_side) or {}).get("formation") or {}
                    _form = (_cell.get("value")
                             if isinstance(_cell, dict) else None)
                if _form:
                    lineups[_side] = {
                        "formation": _form, "confirmed": False,
                        "source": "sportradar gismo "
                                  "stats_team_averagesquad "
                                  "(season-usual, unconfirmed)"}
            if not lineups:
                lineups = None
        feats["formation"] = formation_from_lineups(lineups)
        if (feats["formation"]["home"]["missing"]
                or feats["formation"]["away"]["missing"]):
            feats["formation_thin"] = True
            feats["thin_reasons"].append(
                "formation missing -> league mean")

    # --- Slice C: D19 red-card base rates (Q8, pre-match term) ---------
    # Red cards per match per side (last5 "red_cards" -- the adapter
    # exposes the enrichment's red_cards.for_avg; see PATCHES.md).
    # This is the BASE RATE only: the -30% conditional effect enters
    # pre-match solely through this rate (see game_state_priors). When
    # the packet does not carry it, the term is 1.00, flagged.
    feats["red_card_rates"] = None
    if _SLICE_C_AVAILABLE:
        _rc_h = l5h.get("red_cards") if isinstance(l5h, dict) else None
        _rc_a = l5a.get("red_cards") if isinstance(l5a, dict) else None
        if _rc_h is not None or _rc_a is not None:
            feats["red_card_rates"] = {"home": _rc_h, "away": _rc_a}

    # --- Elo (beyondELO) --------------------------------------------------
    # Audit 14 Dec 2026 (dead-data wiring): beyondELO publishes no
    # games count, so the n>=5 gate made elo_w 0 on 107/107 fixtures
    # even where both ratings existed. The source DOES publish rd
    # (rating deviation, its own uncertainty) + is_ranked +
    # last_match_date; acquire.py now carries them and
    # elo_effective_weight() weights by rd when no games count
    # exists. Nothing is invented: no rd and no games -> weight 0
    # with the reason recorded.
    elo = external.get("elo") or {}
    _elo_h = elo.get("home") or {}
    _elo_a = elo.get("away") or {}
    feats["elo_home"] = _num(_first(_elo_h, "elo", "rating"))
    feats["elo_away"] = _num(_first(_elo_a, "elo", "rating"))
    feats["elo_n_home"] = int(_num(_first(_elo_h, "n", "games")) or 0)
    feats["elo_n_away"] = int(_num(_first(_elo_a, "n", "games")) or 0)
    feats["elo_rd_home"] = _num(_elo_h.get("rd"))
    feats["elo_rd_away"] = _num(_elo_a.get("rd"))
    feats["elo_ranked_home"] = _elo_h.get("is_ranked")
    feats["elo_ranked_away"] = _elo_a.get("is_ranked")
    feats["elo_rank_home"] = _elo_h.get("rank")
    feats["elo_rank_away"] = _elo_a.get("rank")
    feats["elo_matched_home"] = _elo_h.get("matched_name")
    feats["elo_matched_away"] = _elo_a.get("matched_name")
    feats["elo_last_match_home"] = _elo_h.get("last_match_date")
    feats["elo_last_match_away"] = _elo_a.get("last_match_date")
    feats["elo_retrieved_at"] = elo.get("retrieved_at")
    feats["elo_present"] = feats["elo_home"] is not None and feats["elo_away"] is not None
    # Youth/reserve guard: acquire.py's name normaliser strips
    # u21/u23/ii/b suffixes, so a U21 fixture can carry the SENIOR
    # team's Elo. That rating does not describe the side playing;
    # block consumption (recorded, never silent) unless the matched
    # beyondELO name itself carries the same youth/reserve marker.
    feats["elo_blocked_reason"] = None
    for _side, _matched in (("home", feats["elo_matched_home"]),
                            ("away", feats["elo_matched_away"])):
        _team = str(event.get(_side) or event.get(_side + "_team")
                    or "")
        _marker = _youth_reserve_marker(_team)
        if _marker and _youth_reserve_marker(str(_matched or "")) != _marker:
            feats["elo_blocked_reason"] = (
                "%s side is %s (%s) but the matched beyondELO rating "
                "is for %s -- senior rating not applied to a "
                "youth/reserve side"
                % (_side, _marker, _team,
                   _matched or "an unmatched senior name"))
            break
    _ew, _ebasis, _ereason = elo_effective_weight(feats)
    feats["elo_w"] = _ew
    feats["elo_w_basis"] = _ebasis
    feats["elo_missing_reason"] = _ereason

    # --- weather / injuries / news / previews ----------------------------
    weather = external.get("weather") or {}
    wv = weather.get("value") or {}
    if not wv:
        # Data-parity fix (24 Dec 2026): enrichment carries MET Norway
        # values at enrichment.match_context.weather.value (19/56
        # fixtures) while external.weather was empty on most of the
        # slate, so verdicts printed weather blocks with null values
        # (54 attached, values on 17). Consume the enrichment block
        # before declaring weather absent; provenance stays stamped.
        _enc_wx = (((enrichment.get("enrichment") or {})
                    .get("match_context") or {}).get("weather") or {})
        if isinstance(_enc_wx, dict) and _enc_wx.get("value"):
            weather = _enc_wx
            wv = _enc_wx.get("value") or {}
    # Weather stays zero-weight for mu (1 Dec ruling, F-072): it is
    # recorded and cited with its REAL retrieved_at, never a
    # hard-coded provenance string (audit 14 Dec: rationales printed
    # a stale 2 Dec timestamp over 14 Dec values).
    feats["weather"] = {
        "precipitation_mm": _num(wv.get("precipitation_mm")),
        "wind_speed_kmh": _num(wv.get("wind_speed_kmh")),
        "temperature_c": _num(wv.get("temperature_c")),
        "venue": wv.get("venue"),
        "retrieved_at": weather.get("retrieved_at"),
        "source": weather.get("source") or "not recorded",
        "weight": 0.0,
        "present": bool(wv),
    }
    feats["rain_flag"] = bool(
        feats["weather"]["precipitation_mm"] is not None
        and feats["weather"]["precipitation_mm"] > 0.5)
    feats["wind_flag"] = bool(
        feats["weather"]["wind_speed_kmh"] is not None
        and feats["weather"]["wind_speed_kmh"] > 30.0)
    # Referee identity (data-parity fix, 24 Dec 2026): verdicts carried
    # no referee field at all while enrichment held referee blocks
    # (gismo identity, livescore join, season averages) and Oracle
    # prints referee with card average. Consume in order livescore
    # prep average row, enrichment referee block, livescore name.
    # Absent stays absent with a plain reason, never invented.
    _enc_ref = ((enrichment.get("enrichment") or {}).get("referee")
                or {})
    def _ref_val(key):
        v = _enc_ref.get(key)
        return v.get("value") if isinstance(v, dict) else v
    _bucket_ref = event.get("referee") or {}
    _ref_name = (_ref_val("referee") or _ref_val("referee_livescore")
                 or _ref_val("referee_gismo")
                 or _bucket_ref.get("name"))
    if isinstance(_ref_name, dict):
        _ref_name = _ref_name.get("name")
    _ref_avg_row = ((enrichment.get("livescore_prep") or {})
                    .get("referee_avg") or {})
    _ref_cards = _num(_ref_avg_row.get("cards_per_match")
                      or _ref_avg_row.get("avg_cards")
                      or _ref_avg_row.get("totalcards_per_match"))
    _event_ref = event.get("referee") if isinstance(
        event.get("referee"), dict) else {}
    if not _ref_name:
        _ref_name = _event_ref.get("name")
    if _ref_cards is None:
        _ref_cards = _num(_event_ref.get("cards_avg")
                          or _event_ref.get("cards_per_match"))
    feats["referee"] = {
        "name": _ref_name or None,
        "cards_per_match": _ref_cards,
        "cards_sample": _num(
            _ref_avg_row.get("n_matches")
            or _ref_avg_row.get("cards_sample")
            or _event_ref.get("cards_sample")),
        "cards_scope": (_ref_avg_row.get("cards_scope")
                        or _ref_avg_row.get("scope")
                        or _event_ref.get("cards_scope")),
        "present": bool(_ref_name or _ref_cards is not None),
        "source": ("enrichment referee block / livescore prep join / "
                   "backfill" if (_ref_name or _ref_cards is not None)
                   else "none"),
        "reason": (None if (_ref_name or _ref_cards is not None)
                   else "referee not publicly available in enrichment, "
                        "gismo, livescore, averages or backfill"),
    }
    feats["injuries"] = enrichment.get("injuries") or event.get(
        "injuries") or stats.get("stats_season_injuries") or []
    # D24: crowd regime from the fixture date (kickoff when present,
    # else the event date); an explicit event["crowd_regime"] wins.
    # The lambda application is guarded (see P-D24-1, not applied
    # here): recording the regime/flag changes no lambda.
    if _SLICE_D_AVAILABLE:
        _kickoff = event.get("kickoff") or event.get("date")
        if event.get("crowd_regime"):
            _regime = event["crowd_regime"]
        elif _kickoff:
            try:
                _regime = crowd_regime_for_date(_kickoff)
            except (TypeError, ValueError):
                _regime = "crowd"
        else:
            _regime = "crowd"
        feats["crowd_regime"] = _regime
        feats["home_advantage"] = home_advantage_for_fixture(
            _regime, league=event.get("league"))
        # D24: referee-bias flag from per-referee history when the
        # packet carries it (event["referee_history"]); absent history
        # -> flag False, never invented. 1X2 lambda adjustment is 0.0
        # by design.
        feats["referee_bias"] = referee_bias_flag(
            event.get("referee_history"),
            event.get("referee_league_baseline"))
    # Previews (rule 16): rows when the preview step persisted them
    # ({title, source, url, summary, retrieved_at}), else the
    # searched count alone. Count-only is labelled as such in the
    # citation -- no preview fact is ever cited from a count.
    _pv_rows = enrichment.get("previews") or []
    feats["previews"] = [r if isinstance(r, dict) else {"title": str(r)}
                         for r in _pv_rows if r]
    _pv_n = _num(enrichment.get("previews_found"))
    feats["previews_found"] = int(_pv_n) if _pv_n is not None else len(
        feats["previews"])
    # Stamp travels with the count (17 Dec 2026: status was dropped
    # here, so 83/83 verdicts shipped with no preview_status).
    feats["preview_status"] = enrichment.get("preview_status")
    # RSS news block joined in enrichment (identity-matched to fixture
    # teams, strict gate in rss_news_consumer). Consumed only by
    # news_score, capped; never a prediction or consensus input.
    feats["rss_news"] = enrichment.get("news")
    feats["restored_decision_signal"] = enrichment.get(
        "restored_decision_signal")
    # Six restored families vote as decision makers (owner order,
    # 21 December 2026). The context block carries each family
    # record with provenance, and the vote helper turns present
    # records into exact leg votes before scoring and ranking.
    feats["restored_endpoint_context"] = enrichment.get(
        "restored_endpoint_context")
    feats["preview_note"] = enrichment.get("preview_note")
    # Livescore overview (audit 14 Dec: fetched 107/107, dropped at
    # the packet adapter, selector never read it). The adapter now
    # passes the block through; form_rating feeds the
    # RESULT_HANDICAP story signal, position/referee/stadium are
    # cited. Referee AVERAGES are still absent upstream
    # (referee_pending_enrich) -- coverage is recorded, no average
    # is invented, and no cards probability moves on identity alone.
    _ls = enrichment.get("livescore") or external.get("livescore") or {}
    _ls_teams = _ls.get("teams") or {}
    def _ls_side(side):
        blk = _ls_teams.get(side) or {}
        pos = blk.get("league_position") or {}
        return {
            "form_rating": _num(blk.get("form_rating")),
            "league_position": pos.get("position"),
            "league_size": pos.get("of"),
            "form_last5": [m.get("result") for m in
                           (blk.get("form_last5") or [])
                           if isinstance(m, dict) and m.get("result")],
        }
    _ls_prep = enrichment.get("livescore_prep") or {}
    _ls_phaseb = enrichment.get("livescore_phaseb") or {}
    feats["livescore"] = {
        "present": bool(_ls),
        "status": _ls.get("status"),
        "retrieved_at": _ls.get("retrieved_at"),
        "source": _ls.get("source"),
        "home": _ls_side("home"),
        "away": _ls_side("away"),
        "referee": (_ls.get("referee") or {}).get("name"),
        "stadium": (_ls.get("stadium") or {}).get("name"),
        "matchday": _ls.get("matchday"),
        "missing_fields": _ls.get("missing_fields") or [],
        "referee_avg_coverage": (
            (_ls_prep.get("referee_avg") or {}).get("coverage")),
        "squads_coverage": (
            (_ls_phaseb.get("squads") or {}).get("coverage")),
    }
    feats["livescore_form_present"] = (
        feats["livescore"]["home"]["form_rating"] is not None
        and feats["livescore"]["away"]["form_rating"] is not None)
    # D-25: head-to-head is stored as a LIST OF MATCHES (dates, scores,
    # competition ids), never a pre-aggregated average. feats["h2h"] is
    # the QUALIFYING subset only -- same-competition meetings within 36
    # months -- so central_estimate can only move the total on meetings
    # that pass the rules; feats["h2h_all_matches"] keeps every played
    # meeting as the audit record the average is recomputed from. A
    # meeting with no date or no competition id cannot be verified and
    # never qualifies (fail closed). When the quarantine module is
    # absent (old run-folder copy), the raw list is kept as-is and the
    # fixture is flagged thin, so the missing gate is loud, never
    # silent.
    _h2h_raw = stats.get("h2h")
    if _RATE_QUARANTINE_AVAILABLE:
        _ko_uts = _rq.fixture_kickoff_uts(event, _h2h_raw)
        _comp_ids = _rq.fixture_competition_ids(event, _h2h_raw)
        _h2h_all, _h2h_qual, _h2h_info = _rq.distill_h2h(
            _h2h_raw, _ko_uts, _comp_ids)
        feats["h2h_all_matches"] = _h2h_all
        feats["h2h"] = _h2h_qual
        feats["h2h_info"] = _h2h_info
        if _h2h_qual:
            _avg = _rq.h2h_average(_h2h_qual)
            _ok, _why = _rq.check_rate(
                "h2h_avg_goals", _avg,
                league_mean_total=feats.get("fd_league_total"))
            if not _ok:
                _rq.apply_quarantine(feats, "h2h_avg_goals", _avg, _why)
                feats["h2h"] = []
    else:
        feats["h2h"] = _h2h_raw or []
        feats["h2h_all_matches"] = []
        feats["h2h_info"] = {"meetings_total": 0, "meetings_qualifying": 0,
                             "most_recent_uts": None, "most_recent_date": None,
                             "kickoff_uts": None}
        feats["thin_data"] = True
        feats["thin_reasons"].append(
            "rate_quarantine module missing: H2H not verified")
    feats["half_timeline"] = enrichment.get("half_timeline")  # raw, or None
    # --- Option E (D19 gate inputs): which half-level state data exists?
    # The D19 tilt's inputs are the fixture's half-time state mix:
    # observed half splits (goal-timing-halves, both sides n>=3), a raw
    # half timeline (the Bradford check), or a last-5 state mix
    # (trailing/close-game minute shares). Red-card base rates are NOT
    # a gate input: game_state_priors treats an absent base rate as
    # 1.00 (flagged), so requiring them would disable the tilt on every
    # fixture the packet does not carry them for -- the tilt's chasing
    # and stoppage terms do not depend on them.
    _d19_inputs = []
    if _gth_h["usable"] and _gth_a["usable"]:
        _d19_inputs.append("goal-timing-halves")
    if feats["half_timeline"]:
        _d19_inputs.append("half-timeline")
    if ((isinstance(l5h, dict) and l5h.get("state_mix"))
            or (isinstance(l5a, dict) and l5a.get("state_mix"))):
        _d19_inputs.append("last5-state-mix")
    feats["d19_state_inputs"] = _d19_inputs
    feats["stats_present"] = bool(stats.get("form") or stats.get(
        "stats_season_goals") or _season_rate("home attack")
        or feats.get("venue_n_effective", 0) >= MIN_VENUE_N)
    feats["fd_row"] = fd_row
    return feats


def odds_implied_lambdas(idx, pool=None):
    """Live-odds-implied (lambda_home, lambda_away) for one fixture.

    Option E (3 Dec 2026): the fixture-level lambda of last resort --
    the market's own estimate, present on (nearly) every fixture. It
    mirrors the engine builders' lam_book (analyse_batch1.build_model):
    the de-vigged Over 2.5 probability gives the Poisson total lambda
    by bisection on [0.5, 6.0], and the total is split to match the
    de-vigged 1X2 by grid search over the Dixon-Coles grid. Returns
    (lh, la, info) or None when 1X2 or Over/Under 2.5 is missing or
    unpriceable. Pure function of the live inventory (idx) and the
    pool's de-vigged 1X2 -- no invented data, no odds ceiling/floor.
    """
    if not isinstance(idx, dict):
        return None
    o1x2 = idx.get("1x2") or {}
    home_o = o1x2.get("Home") or o1x2.get("1")
    draw_o = o1x2.get("Draw") or o1x2.get("X")
    away_o = o1x2.get("Away") or o1x2.get("2")
    if not (home_o and draw_o and away_o):
        return None
    fair1x2 = None
    if isinstance(pool, dict):
        fair1x2 = pool.get("1x2_fair")
    if not fair1x2:
        try:
            fair1x2 = devig_market([home_o, draw_o, away_o], "three_way",
                                   family="1x2")
        except Exception:
            return None
    if not fair1x2:
        return None
    ph0, pd0, pa0 = fair1x2
    lines = _ou_lines(idx)
    sides25 = lines.get(2.5) or {}
    if "over" not in sides25 or "under" not in sides25:
        return None
    try:
        fair_tot = devig_market([sides25["over"], sides25["under"]],
                                "two_way", family="totals")
    except Exception:
        return None
    if not fair_tot:
        return None
    target = fair_tot[0]

    def _p_over25(lam):
        return 1.0 - sum(poisson_pmf(k, lam) for k in (0, 1, 2))
    lo, hi = 0.5, 6.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        if _p_over25(mid) < target:
            lo = mid
        else:
            hi = mid
    lam = (lo + hi) / 2.0
    best = None
    for i in range(1, 200):
        lh = 0.1 + (lam - 0.2) * i / 200.0
        la = lam - lh
        if la < 0.1:
            continue
        grid, _ver = dc_grid(lh, la)
        ph, pd_, pa = price_1x2(grid)
        err = (ph - ph0) ** 2 + (pd_ - pd0) ** 2 + (pa - pa0) ** 2
        if best is None or err < best[0]:
            best = (err, lh, la)
    if best is None:
        return None
    _err, lh, la = best
    info = {"method": "odds-implied (live 1X2 + Over/Under 2.5)",
            "lambda_total": round(lam, 3),
            "p_over25_target": round(target, 4),
            "1x2_fair": [round(v, 4) for v in (ph0, pd0, pa0)]}
    return max(0.05, lh), max(0.05, la), info


def d19_tilt_gate(feats):
    """Option E (3 Dec 2026): when may the D19 2H tilt fire?

    The tilt is a pre-match expectation over half-time states, so it
    is only meaningful where its inputs exist: (a) a fixture-level
    lambda -- with league-mean lambdas the half-time state
    distribution is the league constant and the tilt is the same
    +4.6%/+5.7% uplift on every fixture; (b) observed half-level
    state data (goal-timing halves, a raw half timeline, or a last-5
    state mix -- feats["d19_state_inputs"]). Where either is absent
    the tilt does not fire and the fixture is recorded untilted.
    Returns (applies, reasons). The tilt magnitudes themselves are
    unchanged (game_state_priors caps); only the firing is gated.
    """
    reasons = []
    if (feats or {}).get("lambda_source") == "league-mean":
        reasons.append(
            "fixture-blind lambda (all four goals rates fell back to "
            "the league mean) -- the half-time state distribution "
            "would be the league constant")
    if not (feats or {}).get("d19_state_inputs"):
        reasons.append(
            "no half-level state data (no goal-timing-halves n>=3, no "
            "half timeline, no last-5 state mix)")
    return (not reasons), reasons


def stats_lambdas(feats):
    """Venue-split features -> (lambda_home, lambda_away) with xG blend.

    ORACLE ``hfpts_cs_model.py::stats_lambdas``: lh = count_lambda(shrunk
    (ah), shrunk(da)) x rest_factor(home); la likewise. Blending with hybrid
    xG happens inside the rates (``blended``: g = (1-w)*g + w*x, w = xg_w).
    ADAPTATION: never returns None -- missing rates were already replaced
    by the league mean in build_features (thin-data path, C6); the
    provenance of every fallback is recorded on the features dict.
    Floor lambda at 0.05.
    """
    lg_h, lg_a = LEAGUE_DEFAULTS["goals_home"], LEAGUE_DEFAULTS["goals_away"]
    # D-26: per-side provenance weights (build_features sets
    # xg_w_home / xg_w_away from the xG record's source; the
    # xg_w_used fallback keeps the legacy 0.5 for hand-built feats
    # dicts that carry no provenance).
    w = feats.get("xg_w_used", 0.5)
    w_home = feats.get("xg_w_home", w)
    w_away = feats.get("xg_w_away", w)
    # Blend each venue rate toward its xG per-game value where both exist.
    # The formula is ORACLE blended(): (1 - w) * rate + w * xg, shared
    # with xg_provenance so the two can never drift apart.
    ah = xg_provenance.blend(feats["ah"], feats.get("xg_home_pg"), w_home)
    da = xg_provenance.blend(feats["da"], feats.get("xg_away_conc_pg"), w_away)
    aa = xg_provenance.blend(feats["aa"], feats.get("xg_away_pg"), w_away)
    dh = xg_provenance.blend(feats["dh"], feats.get("xg_home_conc_pg"), w_home)
    lh = count_lambda(shrunk_rate(ah, feats["n_ah"], lg_h),
                      shrunk_rate(da, feats["n_da"], lg_h), lg_h)
    la = count_lambda(shrunk_rate(aa, feats["n_aa"], lg_a),
                      shrunk_rate(dh, feats["n_dh"], lg_a), lg_a)
    # --- Option E: fixture-level lambda + provenance (3 Dec 2026) -------
    # When every goals rate fell back to the league mean, lh/la above
    # are the league constants (1.45/1.20) on every fixture -- the
    # fixture-blindness the probe measured. Before accepting them,
    # try the lambda-level fixture sources in order: the pi-ratings
    # expected goal difference (split around the league total), then
    # the live-odds-implied lambdas stashed on feats by
    # _select_fixture_inner. feats["lambda_source"] records which path
    # produced the lambdas, and lambda_fallback is True ONLY on the
    # genuine league-mean path -- never silent.
    _rate_srcs = [feats.get("ah_src"), feats.get("da_src"),
                  feats.get("aa_src"), feats.get("dh_src")]
    if all(s == "league-mean" for s in _rate_srcs):
        _lambda_source = "league-mean"
        _gd = feats.get("pi_expected_gd")
        if feats.get("pi_ratings_covered") and _gd is not None:
            _mu_total = (feats.get("pi_league_total")
                         or LEAGUE_TYPICAL_TOTAL["goals"])
            _gd_c = max(-3.0, min(3.0, float(_gd)))
            lh = max(0.05, (_mu_total + _gd_c) / 2.0)
            la = max(0.05, (_mu_total - _gd_c) / 2.0)
            _lambda_source = "pi-ratings"
            feats["lambda_pi_gd"] = round(_gd_c, 3)
            feats["lambda_pi_total"] = round(_mu_total, 3)
        elif feats.get("odds_implied_lambdas"):
            _olh, _ola, _oinfo = feats["odds_implied_lambdas"]
            lh, la = max(0.05, _olh), max(0.05, _ola)
            _lambda_source = "odds-implied"
            feats["lambda_odds_info"] = _oinfo
        feats["lambda_source"] = _lambda_source
        feats["lambda_fallback"] = (_lambda_source == "league-mean")
    else:
        _distinct = sorted({s for s in _rate_srcs if s != "league-mean"})
        feats["lambda_source"] = (
            _distinct[0] if len(_distinct) == 1 else "mixed-rates")
        feats["lambda_fallback"] = False
    rest_h = rest_factor(feats.get("fd_home", {}).get("rest_days"),
                         feats.get("fd_home", {}).get("matches_last_14d"))
    rest_a = rest_factor(feats.get("fd_away", {}).get("rest_days"),
                         feats.get("fd_away", {}).get("matches_last_14d"))
    lh = max(0.05, lh * rest_h)
    la = max(0.05, la * rest_a)
    # D24 (P-D24-1): apply the crowd-regime HFA differential ONLY when the
    # rates' estimation window is known to include behind-closed-doors
    # matches (feats["rates_window_includes_bcd"]). Current-season
    # rates are crowd-present throughout, so this is 0.0 for them.
    if feats.get("rates_window_includes_bcd"):
        _hfa = (feats.get("home_advantage") or {}).get(
            "lambda_adjustment_goals", 0.0)
        lh = max(0.05, lh + float(_hfa or 0.0))
    # --- Slice C: D18 (Q7) -- off-target shots enter the attack rate ---
    # The combined shot rate (on-target + off-target + blocked) nudges
    # each lambda by a small bounded factor (w = 0.10, halved to 0.05
    # where xG is present -- xG already encodes shot volume/quality).
    # The rate is shrunk ONCE: from the raw split when the packet
    # carries it, else the already-shrunk counts rate is used as-is
    # (never shrunk twice). League-mean fallback shots carry no signal
    # (ratio 1.00) and are skipped. Provenance lands on feats for
    # central_estimate to log; the lambda change itself is <= ~4%.
    if _SLICE_C_AVAILABLE:
        lg_shots = LEAGUE_DEFAULTS["shots"]
        xg_present = bool(feats.get("xg_present"))
        for side, lam in (("home", lh), ("away", la)):
            c = feats["counts"]["shots"]
            if not c["src_%s" % side].startswith("last5"):
                feats["shots_attack_adj_%s" % side] = {
                    "applied": False, "reason": "league-mean fallback shots"}
                continue
            split = (feats.get("shots_split") or {}).get(side) or {}
            n = c["n_%s" % side]
            if isinstance(split, dict) and split.get("total") is not None:
                rate, _rinfo = attack_shots_rate(split, n, lg_shots)
            else:
                rate = c[side]
            adj, info = shots_attack_adjustment(lam, rate, lg_shots,
                                                xg_present=xg_present)
            if side == "home":
                lh = adj
            else:
                la = adj
            feats["shots_attack_adj_%s" % side] = info
    if _SLICE_D_AVAILABLE:
        # D6 injuries: structured absences only. feats["injuries"]
        # today is a flat list of names (gismo) with no xG share or
        # replacement gap — an absence with no quantified share is
        # recorded as unknown, never guessed, so the factor stays 1.0
        # until the acquisition step publishes
        # feats["injury_absences"] as [{share | xg_xa_per90,
        # replacement_gap, status, fresh, name}].
        inj_h = injury_lambda_factor(
            (feats.get("injury_absences") or {}).get("home") or [])
        inj_a = injury_lambda_factor(
            (feats.get("injury_absences") or {}).get("away") or [])
        lh *= inj_h["factor"]
        la *= inj_a["factor"]
        # D20: any lineup-based lambda shift is shrunk to 10%; keeper
        # quality (the one usable lineup feature) applies at full
        # strength. feats carries no lineup shifts today (team news
        # enters only via the News score component), so this is a
        # guard: a future lineup shift that bypasses apply_lineup_news
        # is a bug.
        lh, la, _lineup_report = apply_lineup_news(
            lh, la,
            lineup_shift_home=(feats.get("lineup_shift") or {}).get("home", 0.0),
            lineup_shift_away=(feats.get("lineup_shift") or {}).get("away", 0.0),
            keeper_shift_home=feats.get("keeper_shift_home"),
            keeper_shift_away=feats.get("keeper_shift_away"))
    return max(0.05, lh), max(0.05, la)


# ---------------------------------------------------------------- grid
# ORACLE ``tools/hfpts_cs_model.py::grid_for`` + ``di_grid`` (design step 3):
# M2-calibrated 11x11 Dixon-Coles-type grid (rho + diagonal inflation).
# M2 calibration constants live in ORACLE's ``.tmp/cs_model.json``, which
# GOAT AI does not have -- so the grid is M0 (rho = -0.13) unless the
# caller supplies fitted constants via ``m2`` (findings entry B1-F2). The
# diagonal-inflation term is implemented with p_infl = 0.0 by default and a
# documented hook: a fitted p_infl spreads (theta = 1/3, 1/3, 1/3) over the
# diagonal cells, renormalised. Research grounding: Pitcan 2026
# (arXiv:2608.11505) shows a tuned Dixon-Coles earns log-pool weight 0.000
# against the margin-free close -- the grid is therefore a STORY-SHAPING
# device here, never a price-beating claim; the 0.2 blend toward the market
# (step 5) is what keeps it honest.


# ---------------------------------------------------------------- leg pricing
# ORACLE ``tools/hfpts_cs_model.py::price_goal`` + ``price_leg`` and
# ``tools/settlement/grading.py`` win/push indicator vectors (design step 3).
# A leg returns (p_win_outright, p_push) where p_push is the REFUND
# fraction (full push = P(exact line); quarter lines split the stake, so a
# quarter-line "push" is a half-refund). Effective win probability for EV
# is p_win_outright + 0.5 * p_half_win where the half-win mass is folded
# in by the caller via ``effective_win``. Correction C3 (verified): Over
# 2.25 at exactly 2 goals is a HALF-LOSS, not a half-win -- the t == 2 mass
# on Over 2.25 is half refunded and half lost, never half won.


def market_implied_corners(idx):
    """Cross-market odds input for the corners story (P2: feed Bookie
    corner prices the way the paper feeds cross-market odds).

    The market-implied total corners: the offered corner Over/Under line
    whose de-vigged Over probability is closest to 0.5 (interpolated
    between the two bracketing lines when available). Returns None when
    no corner market is offered. The model mu is blended toward this
    value (see blend_corners_with_market) -- the market is an input, not
    the decision.
    """
    lines = _count_lines(idx, "corners")
    if not lines:
        return None
    pts = []
    for line, sides in sorted(lines.items()):
        if "over" in sides and "under" in sides:
            fair = devig_market([sides["over"], sides["under"]], "two_way",
                                family="corners")
            if fair:
                pts.append((line, fair[0]))
    if not pts:
        return None
    # Find the line where P(Over) crosses 0.5 and interpolate.
    for (l1, p1), (l2, p2) in zip(pts, pts[1:]):
        if (p1 - 0.5) * (p2 - 0.5) <= 0 and p1 != p2:
            frac = (0.5 - p1) / (p2 - p1)
            return l1 + frac * (l2 - l1)
    # No crossing: nearest line to 0.5.
    return min(pts, key=lambda lp: abs(lp[1] - 0.5))[0]


# ---------------------------------------------------------------- Elo + availability
# ORACLE ``hfpts_stats_story.py::elo_of`` / ``elo_grid`` (design step 4):
# w = 0.25 * n/(n+10), n = fewer games rated of the two sides, n >= 5.


# beyondELO's own official-ranking threshold: a club whose rating
# deviation exceeds 160 is unranked (stated in the source payload's
# unranked_reason). At/above it the rating is too uncertain to blend.
ELO_RD_MAX = _selector_rates.ELO_RD_MAX










def apply_elo_blend(grid, elo_home, elo_away, n_home, n_away,
                    w_override=None):
    """Rescale the grid's 1X2 regions to the Elo-implied 1X2 (result legs
    only). Returns (new_grid, w). w_override carries the effective
    weight (games or rating-deviation basis, elo_effective_weight);
    without it the legacy games-count weight applies."""
    w = elo_weight(n_home, n_away) if w_override is None else w_override
    if w <= 0:
        return grid, 0.0
    elo = elo_implied_1x2(elo_home, elo_away)
    if elo is None:
        return grid, 0.0
    ph, pd_, pa = price_1x2(grid)
    targets = {"H": elo[0], "D": elo[1], "A": elo[2]}
    current = {"H": ph, "D": pd_, "A": pa}
    new = [[0.0] * len(row) for row in grid]
    n = len(grid) - 1
    for h in range(n + 1):
        for a in range(n + 1):
            region = "H" if h > a else ("D" if h == a else "A")
            if current[region] > 0:
                blend = (1.0 - w) + w * targets[region] / current[region]
                new[h][a] = grid[h][a] * blend
            else:
                new[h][a] = grid[h][a]
    tot = sum(sum(row) for row in new)
    return [[v / tot for v in row] for row in new], w


# ORACLE ``tools/hfpts_availability.py`` -- adjustment arithmetic only
# (design step 4). Inputs come from GOAT AI's injury/news enrichment
# (FotMob + team news + rule-16 previews), NOT Kaggle Transfermarkt.
# Top scorer out -> own attack x0.94; each absent usual starter beyond the
# first -> own attack x0.98, opponent attack x1.015; clamped [0.90, 1.10];
# missing data is neutral (1.0), never guessed.




# ---------------------------------------------------------------- probabilities
# ORACLE ``analyse_fixture`` lines ~950-990 (design step 5 / C7):
# p_stats = p_win / (1 - p_push); final_p = 0.2 * p_stats + 0.8 * p_fair;
# delta_p = p_stats - p_fair; ev = odds * p_win + p_push - 1.
# Count-story p_stats capped at 0.9 until a settled map exists (C8).
def leg_probabilities(p_win, p_push, odds, p_fair, story=None):
    """Per-leg probability block. ``p_win`` is the OUTRIGHT win probability
    (stake fully won); ``p_push`` the refund fraction. ``p_stats`` is the
    conditional win probability (given no push)."""
    denom = 1.0 - p_push
    p_stats = p_win / denom if denom > 1e-9 else p_win
    if story in COUNT_STORIES:
        p_stats = min(p_stats, COUNT_P_CAP)
    final_p = BLEND_W * p_stats + (1.0 - BLEND_W) * p_fair
    delta_p = p_stats - p_fair
    ev = odds * p_win + p_push - 1.0
    _blend_arms = _one_engine().blend_arms
    return {
        "blend_arms": _blend_arms(clip(p_stats, 0.0, 1.0), p_fair),
        "p_stats": clip(p_stats, 0.0, 1.0),
        "final_p": clip(final_p, 0.0, 1.0),
        "p_win": clip(p_win, 0.0, 1.0),
        "p_win_outright": clip(p_win, 0.0, 1.0),
        "p_push": clip(p_push, 0.0, 1.0),
        "delta_p": delta_p,
        "ev": ev,
        "raw_edge_pts": (p_stats - p_fair) * 100.0,
    }

# ---------------------------------------------------------------- central estimate
# ORACLE ``tools/hfpts_story_market.py::central`` (design step 6): weighted
# mean of every available goals model -- xG (1.0), form-goals (0.8),
# venue-split (0.8) -- then logged bounded adjustments: availability
# (0.90-1.10), H2H pulled toward the qualifying meetings' average
# (weight n/(n+20), >=3 same-competition meetings within 36 months,
# move capped at 10%, average re-checked against the plausibility
# bound -- D-25), corners (n >= 6), first-half share, expected bookings
# with referee factor, Elo blend on goal difference and W/D/L. D1 price
# blend stays SHADOW (not promoted -- ORACLE's own state). Weather: NO
# x0.97 factor -- dropped per Peter's ruling 3 (1 Dec 2026; rain did NOT
# lower goals in the Kepler data). Weather never scales mu and never
# selects an Under.
def central_estimate(feats, lh, la, mu_corners_total=None):
    """Returns (central, adjustments) where central holds mu_home, mu_away,
    mu_total, mu_corners, goal_diff. Every adjustment is logged with its
    value and source (validator rule V-C1)."""
    adjustments = []

    def _adj(name, value, source):
        adjustments.append({"name": name, "value": value, "source": source})

    # Weighted mean of the available goals models.
    models = []  # (mu_home, mu_away, weight, name)
    xg_h = feats.get("xg_home_pg")
    xg_hc = feats.get("xg_home_conc_pg")
    xg_a = feats.get("xg_away_pg")
    xg_ac = feats.get("xg_away_conc_pg")
    if xg_h is not None and xg_ac is not None:
        models.append((((xg_h + xg_ac) / 2.0), None, 1.0, "xg-home"))
    if xg_a is not None and xg_hc is not None:
        models.append((None, ((xg_a + xg_hc) / 2.0), 1.0, "xg-away"))
    l5h, l5a = feats.get("last5_home") or {}, feats.get("last5_away") or {}
    if _num(l5h.get("goals_for")) is not None and _num(l5a.get("goals_against")) is not None:
        models.append((((_num(l5h.get("goals_for")) + _num(l5a.get("goals_against"))) / 2.0),
                       None, 0.8, "form-goals-home"))
    if _num(l5a.get("goals_for")) is not None and _num(l5h.get("goals_against")) is not None:
        models.append((None, ((_num(l5a.get("goals_for")) + _num(l5h.get("goals_against"))) / 2.0),
                       0.8, "form-goals-away"))
    models.append((lh, None, 0.8, "venue-split-home"))
    models.append((None, la, 0.8, "venue-split-away"))

    def _wmean(which):
        tot_w, tot = 0.0, 0.0
        for entry in models:
            v = entry[0] if which == "home" else entry[1]
            if v is None:
                continue
            w = entry[2]
            tot += w * v
            tot_w += w
        return tot / tot_w if tot_w > 0 else None
    mu_home = _wmean("home")
    mu_away = _wmean("away")
    if mu_home is None:
        mu_home = lh
    if mu_away is None:
        mu_away = la
    _adj("goals-model-mean", {"mu_home": round(mu_home, 3), "mu_away": round(mu_away, 3)},
         "weighted mean of xG(1.0)/form-goals(0.8)/venue-split(0.8)")

    # Slice C: D17 (Q4) -- formation lambda terms. The goals term is
    # shrunk hard (offensive +1%, defensive -1% and capped at <= 1.00
    # for the defensive side -- parking the bus never raises its own
    # goal lambda); the corners term is the real one (offensive +4%,
    # defensive -3%) and applies per team to the corners total below.
    # Both are interim priors (abstract directions only); fitted values
    # wait for the full text + 30-day gate.
    _form = feats.get("formation") if _SLICE_C_AVAILABLE else None
    if _form:
        for side in ("home", "away"):
            term = _form[side]
            # A missing formation is a league-mean fallback, already
            # recorded in thin_reasons -- only a PRESENT formation is
            # logged here as an adjustment (the log records changes).
            if term["missing"]:
                continue
            if term["goals_mult"] != 1.0:
                if side == "home":
                    mu_home *= term["goals_mult"]
                else:
                    mu_away *= term["goals_mult"]
            _adj("formation-%s" % side,
                 {"formation": term["formation"],
                  "category": term["category"],
                  "goals_mult": term["goals_mult"],
                  "corners_mult": term["corners_mult"],
                  "confirmed": term["confirmed"],
                  "missing": term["missing"],
                  "source": term.get("source")},
                 "Q4 formation prior (abstract directions only, "
                 "fitted at gate)")

    # Slice C: D18 (Q7) -- log the shots-attack adjustment applied in
    # stats_lambdas (logging only here: lh/la already carry it, and the
    # venue-split models above use lh/la, so it flows through).
    for side in ("home", "away"):
        _sinfo = feats.get("shots_attack_adj_%s" % side)
        if _sinfo and _sinfo.get("applied"):
            _adj("shots-attack-%s" % side,
                 {"weight": _sinfo["weight"],
                  "shots_ratio": _sinfo["shots_ratio"],
                  "lambda_before": _sinfo["lambda_before"],
                  "lambda_after": _sinfo["lambda_after"]},
                 "Q7 off-target-inclusive shot rate in the attack rate "
                 "(counts, not trajectories)")

    # Availability (0.90-1.10), from GOAT AI injury/news enrichment.
    inj = feats.get("injuries") or {}
    if isinstance(inj, dict):
        for side, key in (("home", "home"), ("away", "away")):
            block = inj.get(key) or inj.get(side) or {}
            if not isinstance(block, dict):
                continue
            f, why = availability_factor(
                block.get("top_scorer_out"),
                block.get("missing_usual_starters"))
            if f != 1.0:
                if side == "home":
                    mu_home *= f
                    mu_away *= availability_opponent_factor(
                        block.get("missing_usual_starters"),
                        block.get("top_scorer_out"))
                else:
                    mu_away *= f
                    mu_home *= availability_opponent_factor(
                        block.get("missing_usual_starters"),
                        block.get("top_scorer_out"))
                _adj("availability-%s" % side, round(f, 4),
                     "injury/news enrichment: %s" % why)

    # Weather: NO x0.97 factor (dropped per Peter's ruling 3, 1 Dec 2026).
    # rain_flag / wind_flag are recorded in the features only; they never
    # scale mu_home / mu_away.

    # H2H (D-25): pull the total toward the qualifying meetings'
    # average, weight n/(n+20), >= 3 meetings, same competition,
    # within 36 months (the list is distilled in build_features, so
    # feats["h2h"] already holds qualifying meetings only). The average
    # is recomputed from the match list, re-checked against the
    # plausibility bound (an out-of-bounds average is quarantined and
    # moves nothing), and the move is capped at 10% of the total.
    h2h = feats.get("h2h") or []
    h2h_goals = None
    if isinstance(h2h, list) and len(h2h) >= 3:
        vals = []
        for m in h2h:
            if isinstance(m, dict):
                g = _num(m.get("total_goals", m.get("goals")))
                if g is not None:
                    vals.append(g)
        if len(vals) >= 3:
            h2h_goals = sum(vals) / len(vals)
    if h2h_goals is not None:
        if not _RATE_QUARANTINE_AVAILABLE:
            # Fail closed: without the quarantine module the H2H move
            # cannot be verified, so it does not fire. build_features
            # already flagged the fixture thin for the missing module.
            _adj("h2h", {"meetings": len(vals),
                         "avg_total": round(h2h_goals, 2),
                         "skipped": True,
                         "reason": "rate_quarantine module missing"},
                 "D-25: H2H move skipped, unverifiable")
        else:
            ok, why = _rq.check_rate(
                "h2h_avg_goals", h2h_goals,
                league_mean_total=feats.get("fd_league_total"))
            if not ok:
                _adj("h2h", {"meetings": len(vals),
                             "avg_total": round(h2h_goals, 2),
                             "quarantined": True, "reason": why},
                     "D-25 plausibility quarantine: H2H average out of "
                     "bounds, total not moved")
            else:
                w = len(vals) / (len(vals) + 20.0)
                mu_total = mu_home + mu_away
                new_total = (1 - w) * mu_total + w * h2h_goals
                scale = new_total / mu_total if mu_total > 0 else 1.0
                capped = scale < 0.90 or scale > 1.10
                scale = min(1.10, max(0.90, scale))
                mu_home *= scale
                mu_away *= scale
                _adj("h2h", {"meetings": len(vals),
                             "avg_total": round(h2h_goals, 2),
                             "weight": round(w, 3),
                             "most_recent": _rq.most_recent_date(h2h),
                             "capped_at_10pct": capped},
                     "gismo h2h meetings (D-25: same competition, "
                     "<=36 months, min 3)")

    # Elo blend on goal difference and W/D/L (effective weight:
    # games-count or rating-deviation basis -- elo_effective_weight).
    w_elo, _elo_basis, _elo_why = elo_effective_weight(feats)
    if w_elo > 0 and feats.get("elo_present"):
        elo = elo_implied_1x2(feats["elo_home"], feats["elo_away"])
        gd_model = mu_home - mu_away
        # Elo-implied goal difference from the logistic win prob, scaled
        # to the league goal scale (approx: gd ~ 2.2 * logit(p_home_win)).
        p_hw = elo[0] / max(elo[0] + elo[2], 1e-9)
        gd_elo = 2.2 * math.log(max(p_hw, 1e-6) / max(1 - p_hw, 1e-6))
        gd_new = (1 - w_elo) * gd_model + w_elo * clip(gd_elo, -3.0, 3.0)
        shift = (gd_new - gd_model) / 2.0
        mu_home = max(0.05, mu_home + shift)
        mu_away = max(0.05, mu_away - shift)
        _adj("elo-blend", {"w": round(w_elo, 3), "basis": _elo_basis,
                           "elo_home": feats.get("elo_home"),
                           "elo_away": feats.get("elo_away"),
                           "rd_home": feats.get("elo_rd_home"),
                           "rd_away": feats.get("elo_rd_away"),
                           "gd_model": round(gd_model, 2),
                           "gd_elo": round(gd_elo, 2)},
             "beyondELO blend on goal difference (%s basis)"
             % _elo_basis)

    mu_total = mu_home + mu_away
    if mu_corners_total is None:
        c = feats["counts"]["corners"]
        if _form:
            # D17 corners term, per team (offensive formations generate
            # more corners; the term is applied to each side's own rate
            # before totalling, never to the total as a lump).
            mu_corners_total = (c["home"] * _form["home"]["corners_mult"]
                                + c["away"] * _form["away"]["corners_mult"])
        else:
            mu_corners_total = c["home"] + c["away"]
    central = {"mu_home": mu_home, "mu_away": mu_away,
               "mu_total": mu_total, "mu_corners": mu_corners_total,
               "goal_diff": mu_home - mu_away}
    return central, adjustments


# ---------------------------------------------------------------- story signals
# ORACLE ``tools/hfpts_stats_story.py::story_signals`` + ``story_scores``
# (design step 6): signals are ratios to the league-typical value
# (1.0 = typical) -> league percentiles Phi((r-1)/0.25) -> strength x
# consistency (equal weights). A story with no data for its signals is
# unscored with a reason (never imputed).
def _percentile(ratio):
    return norm_cdf((ratio - 1.0) / SIGNAL_CV)


def _strength_consistency(signals, consistency_shares):
    """signals: {name: ratio}; returns (strength, consistency, percentiles)."""
    if not signals:
        return None, None, {}
    pcts = {k: _percentile(v) for k, v in signals.items()}
    strength = sum(max(p, 1 - p) for p in pcts.values()) / len(pcts)
    if consistency_shares:
        consistency = sum(max(s, 1 - s) for s in consistency_shares) / len(consistency_shares)
    else:
        consistency = 0.5
    return strength, consistency, pcts


def story_scores(feats, central, grid, half_probs):
    """Per-story scores. Returns {story: {score, strength, consistency,
    signals, percentiles, unscored_reason}}."""
    mu_total = central["mu_total"]
    mu_h, mu_a = central["mu_home"], central["mu_away"]
    lg = LEAGUE_TYPICAL_TOTAL
    counts = feats["counts"]
    out = {}

    def _put(story, signals, shares=None):
        strength, consistency, pcts = _strength_consistency(signals, shares or [])
        if strength is None:
            out[story] = {"score": None, "strength": None, "consistency": None,
                          "signals": signals, "percentiles": {},
                          "unscored_reason": "no signal data"}
            return
        out[story] = {"score": strength * consistency, "strength": strength,
                      "consistency": consistency, "signals": signals,
                      "percentiles": pcts, "unscored_reason": None}

    def _put_directional(story, signals):
        # One-sided stories (clean sheet, win to nil): only a ratio
        # above typical raises the score. The shared strength formula
        # scores distance from 1.0 in either direction, which read a
        # shootout (clean sheet unlikely) as the strongest story.
        pcts = {k: _percentile(v) for k, v in signals.items()}
        strength = sum(pcts.values()) / len(pcts)
        out[story] = {"score": strength * 0.5, "strength": strength,
                      "consistency": 0.5, "signals": signals,
                      "percentiles": pcts, "unscored_reason": None}

    xg_h = feats.get("xg_home_pg")
    xg_a = feats.get("xg_away_pg")
    # GOALS: combined xG, xGA weakness, shot pace (D18: the shot-pace
    # signal is the OFF-TARGET-INCLUSIVE total shot rate -- the comment
    # promised it, the code previously never delivered it).
    sig = {}
    if xg_h is not None and xg_a is not None:
        sig["combined_xg"] = (xg_h + xg_a) / lg["goals"]
    sig["combined_mu"] = mu_total / lg["goals"]
    if feats.get("xg_home_conc_pg") is not None and feats.get("xg_away_conc_pg") is not None:
        sig["xga_weakness"] = ((feats["xg_home_conc_pg"] + feats["xg_away_conc_pg"]) / lg["goals"])
    if _SLICE_C_AVAILABLE:
        def _split_or_total(side):
            sp = (feats.get("shots_split") or {}).get(side)
            if isinstance(sp, dict) and sp.get("total") is not None:
                return sp
            return {"total": counts["shots"][side]}
        _ssig = shots_story_signals(_split_or_total("home"),
                                    _split_or_total("away"), lg["shots"])
        if _ssig.get("shot_volume") is not None:
            sig["shot_pace"] = _ssig["shot_volume"]
    _put("GOALS", sig)
    # BTTS: both sides' xG / concede (min of the two sides' ratios).
    # Restored by Amendment A2 (5 Dec 2026) — btts is a kept family again.
    sig = {}
    if xg_h is not None and feats.get("xg_away_conc_pg") is not None:
        sig["home_scores"] = (xg_h / lg["goals"]) * 2.0
    if xg_a is not None and feats.get("xg_home_conc_pg") is not None:
        sig["away_scores"] = (xg_a / lg["goals"]) * 2.0
    if sig:
        sig = {"both_xg": min(sig.values())}
    else:
        # No xG pair: fall back to the central mu pair, the same
        # min-of-two-sides ratio on modelled goals. Without this the
        # BTTS story was unscored whenever xG was absent (143/143
        # fixtures on 16 Dec 2026), never entered the arbitration
        # order, and its GG/NG leg always took a zero order bonus.
        sig = {"both_mu": min(mu_h, mu_a) / (lg["goals"] / 2.0)}
    _put("BTTS", sig)
    # DRAW_OR_BTTS: P(draw OR both score) from the grid union vs the
    # same union under the league-typical total split evenly (Poisson,
    # mu = lg/2 each side). Without this the story was never scored,
    # never entered the arbitration order, and its Yes leg always took
    # a zero order bonus (45 legs built, chosen 0, 16 Dec 2026).
    _p_dob = sum(grid[h][a] for h in range(len(grid))
                 for a in range(len(grid[h]))
                 if h == a or (h >= 1 and a >= 1))
    _mu_typ = lg["goals"] / 2.0
    _p_dob_typ = sum(poisson_pmf(h, _mu_typ) * poisson_pmf(a, _mu_typ)
                     for h in range(11) for a in range(11)
                     if h == a or (h >= 1 and a >= 1))
    _put("DRAW_OR_BTTS",
         {"draw_or_btts": _p_dob / _p_dob_typ if _p_dob_typ else 1.0})
    # TEAM_GOALS: the stronger side's team total vs typical.
    # Restored by Amendment A2 — team_totals is a kept family again.
    sig = {"team_mu": max(mu_h, mu_a) / (lg["goals"] / 2.0)}
    _put("TEAM_GOALS", sig)
    # §3(a) new arms — each derived from the same scoreline distribution
    # (grid / central estimate), not a new data source.
    ph, pd_, pa = price_1x2(grid)
    # DOUBLE_CHANCE: best DC union vs the typical best union (0.80 is a
    # labelled judgement prior — the best DC union on a typical fixture —
    # Loop-fittable, not a fitted value).
    _dc_unions = (ph + pd_, 1.0 - pd_, pd_ + pa)
    _put("DOUBLE_CHANCE", {"dc_best": max(_dc_unions) / 0.80})
    # GOAL_BOUNDS: P(total in 1-3) and P(total in 2-4) vs the same ranges
    # under the league-typical total (Poisson, mu = 2.65). Only the two
    # ranges the engine prices (1-3, 2-4); low ranges are Under-direction
    # (rule 17) and are never a story.
    _p13 = sum(grid[h][a] for h in range(len(grid))
               for a in range(len(grid[h])) if h + a in (1, 2, 3))
    _p24 = sum(grid[h][a] for h in range(len(grid))
               for a in range(len(grid[h])) if h + a in (2, 3, 4))
    _typ13 = sum(poisson_pmf(k, lg["goals"]) for k in (1, 2, 3))
    _typ24 = sum(poisson_pmf(k, lg["goals"]) for k in (2, 3, 4))
    _put("GOAL_BOUNDS", {"gb_13": _p13 / _typ13 if _typ13 else 1.0,
                         "gb_24": _p24 / _typ24 if _typ24 else 1.0})
    # TO_QUALIFY: a cup-tie / aggregate concept, not a match-shape one —
    # built from the 1X2 / aggregate position (P(qualify) = P(win) +
    # 0.5 * P(draw), the engine's single-leg formula) and LABELLED as
    # such in the leg record ("cup_tie_derived"). 0.70 is a labelled
    # judgement prior (the favourite qualifies ~70% of single-leg ties).
    _qh, _qa = ph + 0.5 * pd_, pa + 0.5 * pd_
    _put("TO_QUALIFY", {"qualify_fav": max(_qh, _qa) / 0.70})
    # RESULT_TOTALS: best AND-joint (side AND Over line) vs the
    # independence baseline (0.5 side x 0.5 over = 0.25), and best
    # OR-combo (side OR Over line) vs its baseline (0.5 + 0.5 - 0.25).
    _rtg_and = max(_grid_joint(grid, s, ln, over=True)
                   for s in ("Home", "Away") for ln in (1.5, 2.5))
    _rtg_or = max(
        (ph if s == "Home" else pa)
        + price_total_over_under(grid, ln, "over")[0]
        - _grid_joint(grid, s, ln, over=True)
        for s in ("Home", "Away") for ln in (1.5, 2.5))
    _put("RESULT_TOTALS", {"rtg_best_and": _rtg_and / 0.25,
                           "rtg_best_or": _rtg_or / 0.75})
    # H2_DOUBLE_CHANCE: best second-half DC union from the half tensor.
    _h2_unions = (half_probs["p_h2_home"] + half_probs["p_h2_draw"],
                  1.0 - half_probs["p_h2_draw"],
                  half_probs["p_h2_draw"] + half_probs["p_h2_away"])
    _put("H2_DOUBLE_CHANCE", {"h2dc_best": max(_h2_unions) / 0.80})
    # RESULT_HANDICAP: xg_diff, home defence, table edge (ppg gap / 3).
    sig = {}
    if xg_h is not None and xg_a is not None:
        sig["xg_diff"] = 1.0 + (xg_h - xg_a) / lg["goals"]
    sig["goal_diff"] = 1.0 + (mu_h - mu_a) / lg["goals"]
    # Livescore form_rating (0-100 per side, audit 14 Dec wiring):
    # a form-difference signal on the result/handicap story. Scale
    # /200 keeps a 50-point form gap at ratio 1.25 -- a signal, not
    # a lambda move, so it cannot double-count the gismo form rates
    # already inside mu. Absent on either side -> no signal.
    _ls = feats.get("livescore") or {}
    _fr_h = (_ls.get("home") or {}).get("form_rating")
    _fr_a = (_ls.get("away") or {}).get("form_rating")
    if _fr_h is not None and _fr_a is not None:
        sig["livescore_form_diff"] = 1.0 + (_fr_h - _fr_a) / 200.0
    _put("RESULT_HANDICAP", sig)
    # HALVES: first-half share + WEH strength from the half tensor.
    sig = {"h1_share": (half_probs["p_1h_over05"] / 0.75) if half_probs else 1.0,
           "weh": max(half_probs["p_weh_home"], half_probs["p_weh_away"]) / 0.75 if half_probs else 1.0}
    _put("HALVES", sig)
    # CORRECT_SCORE: top cell / 0.12 (signal only, never a selection).
    top = max(max(row) for row in grid)
    _put("CORRECT_SCORE", {"top_cell": top / TOP_CELL_TYPICAL})
    # Count stories: CORNERS only (FIX PLAN §3 Stage 1). CARDS / SHOTS /
    # FOULS / OFFSIDES are RETIRED — their family
    # (cards_shots_fouls_offsides) is cut, so the stories have no
    # expression left. NOTE on the :1174/:1201 count-rate computation in
    # build_features: the rates themselves are RETAINED (the shots rates
    # still feed the GOALS shot-pace signal and the CORNERS shot-volume
    # signal above); what is retired here is the count-family leg ladders
    # in build_legs and these story types — no new legs are priced from
    # cards / shots / fouls / offsides rates.
    _put("CORNERS", {"corners_volume": central["mu_corners"] / lg["corners"],
                     "shot_volume": (counts["shots"]["home"] + counts["shots"]["away"]) / lg["shots"]})
    # CLEAN_SHEET: best side P(opponent scores 0) from the grid vs
    # 0.30, a labelled judgement prior for the league-typical best
    # clean sheet. Directional: only above-typical raises the score.
    # Without a story score the leg took
    # neutral 0.5 and zero order bonus and could never lead, even
    # though the register marks the family selectable (Peter on,
    # 16 Dec 2026).
    _p_cs_best = max(
        sum(grid[h][0] for h in range(len(grid))),
        sum(grid[0][a] for a in range(len(grid[0]))))
    _put_directional("CLEAN_SHEET",
                     {"clean_sheet_best": _p_cs_best / 0.30})
    # WIN_TO_NIL: best side P(win and opponent scores 0) vs typical.
    _p_wtn_best = max(
        sum(grid[h][0] for h in range(1, len(grid))),
        sum(grid[0][a] for a in range(1, len(grid[0]))))
    _put_directional("WIN_TO_NIL",
                     {"win_to_nil_best": _p_wtn_best / 0.20})
    return out


def exact_match_by_family(v):
    """Exact story match judged BY FAMILY + outcome meaning: same
    family and canonically equal outcome is exact even when the
    market string differs ("Total Goals" vs "Over/Under", both
    Over 2.5); same family at a different line/side is NOT exact."""
    if not isinstance(v, dict):
        return False
    sp = v.get("story_pick")
    if not isinstance(sp, dict) or not sp.get("market"):
        return False
    fam_v = v.get("market_family") or family_of_market(v.get("market"))
    fam_sp = (sp.get("family") or sp.get("market_family")
              or family_of_market(sp.get("market"), sp.get("story")))
    if not fam_v or fam_v != fam_sp:
        return False
    return _outcomes_agree(v.get("outcome"), sp.get("outcome"))


# Peter directive 16 Dec 2026 19:48 WAT: analyse every fixture one by
# one and select from all offered markets the market the story
# narrative strongly supports. These three helpers make that
# auditable per fixture: every offered market accounted for, the
# pattern behind the story named, and value fall-through measured
# inside the leading story only (shadow until board proof).
_LEG_FAMILY_ALIASES = {"ah": "asian_handicap"}


def _leg_register_family(leg):
    market = str((leg or {}).get("market") or "")
    name = market.lower()
    exact = {"1X2": "1x2", "DNB": "draw_no_bet",
             "Draw No Bet": "draw_no_bet",
             "Double Chance": "double_chance", "AH": "asian_handicap",
             "Handicap": "handicap_3way", "Over/Under": "totals",
             "Asian Total": "asian_totals", "BTTS": "btts",
             "GG/NG": "btts", "Draw or BTTS": "draw_or_btts",
             "Team Over": "team_totals", "Clean Sheet": "clean_sheet",
             "Win To Nil": "win_to_nil", "Goal Bounds": "goal_bounds",
             "Excluded Goals": "excluded_number_of_goals",
             "To Qualify": "to_qualify",
             "Double Chance & Total": "result_and_totals",
             "H2 Over 0.5": "second_half_goals",
             "2nd Half - Double Chance": "halves",
             "Win Either Half": "halves"}
    if market in exact:
        return exact[market]
    if _classify_market is not None:
        _fam = _classify_market(market)["family"]
        if _fam in ("goal_bounds", "excluded_number_of_goals",
                    "exact_goals", "odd_even"):
            return _fam
    if "both halves" in name:
        return "both_halves"
    if "corner" in name:
        return "corners"
    if "or over" in name or "or under" in name:
        return "result_and_totals"
    if "half" in name or name.startswith(("H1 ", "H2 ")):
        return "halves"
    if _classify_market is not None:
        fam = _classify_market(market)["family"]
        if fam != "unmapped":
            return fam
    fam = family_of_market(market, (leg or {}).get("story"))
    return _LEG_FAMILY_ALIASES.get(fam, fam)


def _leg_banned(leg):
    """Under / GG-No / No-direction legs never count selectable and
    never win fall-through, whatever eligible flag they carry."""
    leg = leg or {}
    # One fence, one home: market_register.is_under_direction.
    # The local copy banned every outcome No and every "no"
    # direction stamp, including the allowed Both Halves
    # Under 1.5 - No (Peter, 24 Dec 2026). Direction stamps
    # still ban the record-only No sides the selector stamps
    # (BTTS No, Clean Sheet No, Win To Nil No, Draw or BTTS
    # No) when the market pair alone would not, and an
    # "under" stamp always bans.
    try:
        from market_register import is_under_direction as _shared
        if _shared(leg.get("market_name") or leg.get("market"),
                   leg.get("outcome"),
                   leg.get("family") or leg.get("market_family")):
            return True
    except Exception:
        outcome = str(leg.get("outcome") or "").strip().lower()
        if outcome.startswith("under"):
            return True
    if leg.get("direction") == "under":
        return True
    if leg.get("direction") == "no":
        market = str(leg.get("market_name") or leg.get("market")
                     or "").strip().lower()
        outcome = str(leg.get("outcome") or "").strip().lower()
        # Both Halves Under No is the allowed goals side; a
        # stale "no" stamp must not fence it.
        return not ("both halves under" in market
                    and outcome == "no")
    return False


def _leg_selectable(leg):
    if not (leg or {}).get("eligible", True) or _leg_banned(leg):
        return False
    fam = _leg_register_family(leg)
    if fam == "corners":
        return True  # NB total/team Over selectable path (F-313)
    if _classify_market is None:
        return True
    # Register stage by family name probe: classify a canonical
    # market name is unreliable, so use the family stage table via
    # a name that maps to the family when known, else trust eligible.
    try:
        from market_register import SELECTABLE_FAMILIES
        return fam in SELECTABLE_FAMILIES
    except Exception:
        return _FAMILY_STAGE_PROBE.get(fam) in (None, "selectable")


_FAMILY_STAGE_PROBE = {
    "correct_score": "record_only", "ht_ft": "record_only",
    "player_props": "record_only", "anytime_goalscorer": "record_only",
    "cards_shots_fouls_offsides": "record_only",
    "bookings": "record_only", "timing": "record_only",
    "specials": "record_only", "early_up": "record_only",
    "unmapped": "record_only", "exact_goals": "shadow",
    "winning_margin": "shadow", "odd_even": "shadow",
    "which_team_to_score": "shadow", "shots_on_target": "shadow",
    "combos": "shadow",
}


def attach_shadow_market_rows(verdict, event, grid, tensor):
    """Price shadow families for proof accumulation on the verdict.

    Shadow rows are record only: track shadow, selectable False,
    never a leg, never in a slip, never booked. They exist so the
    exact-goals, odd-even, winning-margin, which-team-to-score and
    combos families accumulate settled proof against their
    registered promotion bars instead of sitting unpriced while
    the register calls them grid-priced. A pricing failure names
    itself on the verdict and never kills selection.
    """
    try:
        import shadow_market_pricing
        rows = shadow_market_pricing.build_shadow_rows(
            event, ft_grid=grid, tensor=tensor,
            date=(event or {}).get("run_date")
            or verdict.get("run_date"))
    except Exception as exc:  # shadow proof never kills the board
        verdict["shadow_market_rows"] = []
        verdict["shadow_market_error"] = "%s: %s" % (
            type(exc).__name__, exc)
        return verdict
    verdict["shadow_market_rows"] = rows
    by_family = {}
    for row in rows:
        fam = by_family.setdefault(row["family"], {
            "rows": 0, "priced": 0, "unpriced": 0,
            "banned_direction": 0,
            "promotion_bar": row.get("promotion_bar")})
        fam["rows"] += 1
        fam["priced" if row.get("p") is not None
            else "unpriced"] += 1
        if row.get("banned_direction"):
            fam["banned_direction"] += 1
    verdict["shadow_market_summary"] = {
        "rows": len(rows),
        "priced": sum(1 for r in rows if r.get("p") is not None),
        "unpriced": sum(1 for r in rows if r.get("p") is None),
        "selectable": 0,
        "by_family": by_family,
        "note": ("Shadow rows are priced and settled for family "
                 "proof only. They never ship, never enter a slip "
                 "and are never booked."),
    }
    return verdict


def market_coverage_counts(event, legs, evaluated_not_selected=None,
                           selectable_legs=None):
    """Offered/priced/selectable/story-aligned counts for one fixture.

    Every status-0 offered market is classified by the register:
    selectable and shadow families must be priced or named as an
    unpriced gap; record-only markets are counted with their reason,
    never silently dropped. Priced legs include evaluated-not-
    selected record legs (Under / GG-No priced, banned, never ship).
    """
    markets = [m for m in ((event or {}).get("odds") or {}).get(
        "markets") or [] if isinstance(m, dict)
        and m.get("status") in (0, None)]
    legs = list(legs or [])
    ens = list(evaluated_not_selected or [])
    offered_families = {}
    record_only_reasons = {}
    counts = {"offered_markets": len(markets),
              "offered_outcomes": sum(
                  len(m.get("outcomes") or {}) for m in markets),
              "priced_legs": len(legs) + len(ens),
              "selectable_legs": sum(
                  1 for l in (legs if selectable_legs is None
                               else selectable_legs)
                  if _leg_selectable(l)),
              "story_aligned_legs": sum(
                  1 for l in (legs if selectable_legs is None
                               else selectable_legs)
                  if _leg_selectable(l) and l.get("story")),
              "record_only_markets": 0, "shadow_markets": 0,
              "selectable_markets": 0,
              "priced_story_legs": len(legs),
              "evaluated_not_selected_legs": len(ens),
              "line_guard_excluded_legs": max(
                  0, sum(1 for l in legs if _leg_selectable(l))
                  - sum(1 for l in (legs if selectable_legs is None
                                    else selectable_legs)
                        if _leg_selectable(l)))}
    for m in markets:
        if _classify_market is None:
            continue
        # Blank-name rows carry the exact market name in desc
        # (consecutive-goals markets); classifying the blank name
        # filed them unmapped instead of record-only.
        _name = (_effective_market_name(m)
                 if _effective_market_name is not None
                 else m.get("name") or "")
        c = _classify_market(_name, m.get("desc") or "")
        offered_families.setdefault(c["family"], c["stage"])
        if c["stage"] == "record_only":
            counts["record_only_markets"] += 1
            record_only_reasons[c["family"]] = c["reason"]
        elif c["stage"] == "shadow":
            counts["shadow_markets"] += 1
        else:
            counts["selectable_markets"] += 1
    priced_families = {_leg_register_family(l) for l in legs + ens}
    counts["record_only_reasons"] = record_only_reasons
    counts["unpriced_selectable_families"] = sorted(
        f for f, s in offered_families.items()
        if s == "selectable" and f not in priced_families)
    counts["unpriced_shadow_families"] = sorted(
        f for f, s in offered_families.items()
        if s == "shadow" and f not in priced_families)
    return counts


def story_pattern_text(story, story_score_map, central):
    """Plain pattern behind the leading story: signals plus central
    expected counts, so the board shows why this story leads."""
    entry = (story_score_map or {}).get(story) or {}
    signals = entry.get("signals") or {}
    sig_txt = ", ".join("%s %.2f" % (k, v) for k, v in
                        sorted(signals.items())
                        if isinstance(v, (int, float))) or "no signals"
    central = central or {}
    return ("%s story from repeated-pattern signals (%s); expected "
            "goals %.2f (home %.2f, away %.2f), expected corners %.2f"
            % (story, sig_txt, central.get("mu_total") or 0.0,
               central.get("mu_home") or 0.0,
               central.get("mu_away") or 0.0,
               central.get("mu_corners") or 0.0))


def value_fallthrough_shadow(legs, arbitration_order, selection):
    """Best value leg inside the leading story only, shadow mode.

    The live pick ranks across stories; this records what pure
    story-first value fall-through would pick (max delta_p, then EV,
    then calibrated confidence) so tomorrow board can prove or kill
    it before it changes any selection. Under and GG-No legs are
    ineligible by construction and never enter. Floor routing uses
    lb_ev when present: below -0.218 is Lottery only, never clean.
    """
    if not arbitration_order:
        return None
    leading = arbitration_order[0]
    pool = [l for l in legs or [] if l.get("eligible", True)
            and l.get("story") == leading and not _leg_banned(l)]
    if not pool:
        return None
    def _num(v):
        return float(v) if isinstance(v, (int, float)) else -9.0
    def _key(l):
        return (_num(l.get("delta_p")), _num(l.get("ev")),
                _num((l.get("score") or {}).get("confidence_adj")))
    best = max(pool, key=_key)
    lb_ev = best.get("lb_ev")
    p_push = best.get("p_push") or 0.0
    # Push-corrected floor, same basis as leg_parity: lb_ev + p_push.
    routing = ("unknown_no_lb_ev" if lb_ev is None else
               "clean" if lb_ev + p_push >= -0.218
               else "below_clean_floor_labelled")
    sel = selection or {}
    return {"mode": "shadow", "story": leading,
            "market": best.get("market"), "line": best.get("line"),
            "team": best.get("team"), "outcome": best.get("outcome"),
            "specifier": best.get("specifier"),
            "odds": best.get("odds"), "delta_p": best.get("delta_p"),
            "ev": best.get("ev"), "lb_ev": lb_ev, "p_push": p_push,
            "routing": routing,
            "calibrated_confidence": (best.get("score") or {}).get(
                "confidence_adj"),
            "differs_from_selection": not (
                best.get("market") == sel.get("market")
                and best.get("line") == sel.get("line")
                and best.get("story") == sel.get("story")
                and best.get("team") == sel.get("team")
                and best.get("outcome") == sel.get("outcome"))}


def stamp_story_flags(verdict):
    """Flag consistency, stamped EARLY (at selection, before merge /
    board gate / slips): story_exact_match (by family),
    story_aligned_fallthrough and story_disagrees always agree with
    each other, and thin_data <=> data_100 < 40 both ways (V-T1
    reverse direction, F-213). Idempotent; returns the verdict."""
    if not isinstance(verdict, dict):
        return verdict
    data100 = verdict.get("data_100")
    if isinstance(data100, (int, float)) and not isinstance(data100, bool):
        if data100 < 40 and not verdict.get("thin_data"):
            verdict["thin_data"] = True
            reasons = verdict.setdefault("thin_reasons", [])
            if isinstance(reasons, list):
                reasons.append(
                    "thin_data stamped early: data_100 %s < 40 (V-T1)"
                    % data100)
    if not verdict.get("market") and isinstance(
            verdict.get("selection"), dict):
        sel = verdict["selection"]
        if not isinstance(verdict.get("story_pick"), dict):
            verdict.pop("story_pick", None)
        verdict.setdefault("story_pick", {
            "market": engine_market_for_leg(sel),
            "specifier": sel.get("specifier"),
            "outcome": outcome_for_leg(sel),
            "story": sel.get("story"),
            "family": family_of_market(sel.get("market"),
                                       sel.get("story"))})
        probe = dict(verdict)
        probe["market"] = engine_market_for_leg(sel)
        probe["outcome"] = outcome_for_leg(sel)
        probe["market_family"] = family_of_market(
            sel.get("market"), sel.get("story"))
        exact = exact_match_by_family(probe)
        verdict["story_exact_match"] = exact
        verdict["story_aligned_fallthrough"] = False
        verdict["story_disagrees"] = not exact
    exact = exact_match_by_family(verdict)
    fallthrough = bool(verdict.get("story_aligned_fallthrough"))
    if verdict.get("market") and isinstance(
            verdict.get("story_pick"), dict):
        verdict["story_exact_match"] = exact
        verdict["story_aligned_fallthrough"] = fallthrough and not exact
        verdict["story_disagrees"] = not (
            exact or verdict["story_aligned_fallthrough"])
    verdict["flag_consistency"] = {
        "consistent": True,
        "story_exact_match": verdict.get("story_exact_match"),
        "story_disagrees": verdict.get("story_disagrees"),
        "thin_data": verdict.get("thin_data"),
        "data_100": verdict.get("data_100"),
        "stamped": "early_slice2",
    }
    return verdict

# ---------------------------------------------------------------- inventory
# The live Bookie NG inventory is matched on the market NAME field
# (rule 25 -- never desc). Lines live in the outcome labels
# ("Over 2.5", "Home (0:1)"). A market with status != 0 is not offered.
def _parse_line_from_label(label):
    """Extract the numeric line from an outcome label, else None.

    FIX-FIRST (review F12): the book emits parenthesised AH lines
    ("Away (+1.0)", "Home (-0.5)") — 2,056/2,056 live AH keys — so the
    parenthesised form is tried first. The bare form ("Away +1.0") is
    kept for the synthetic/test path. Score-format labels ("Home (0:1)")
    still return None: the paren pattern needs a plain number inside.
    """
    if not isinstance(label, str):
        return None
    import re
    label = label.strip()
    m = re.search(r"\(\s*([+-]?\d+(?:\.\d+)?)\s*\)\s*$", label)
    if not m:
        m = re.search(r"(-?\d+(?:\.\d+)?)\s*$", label)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


# Selectable variants priced by the all-markets C arm in build_legs.
# Exact book names only: a similar name is a different market and stays
# unmodeled by name in the manifest until its settlement is proven.
_VARIANT_MARKET_NAMES = frozenset((
    "1st Half - Handicap", "2nd Half - Handicap",
    "1st Half - Handicap X:Y", "2nd Half - Handicap X:Y",
    "1st Half - Home O/U", "1st Half - Away O/U",
    "2nd Half - Home Team Total", "2nd Half - Away Team Total",
    "1st Half - GG/NG", "2nd Half - GG/NG", "1st/2nd Half GG/NG",
    "GG/NG 2+", "No Draw Both Teams To Score Y/N",
    "1st Half - Home Clean Sheet", "1st Half - Away Clean Sheet",
    "2nd Half - Home Clean Sheet", "2nd Half - Away Clean Sheet",
    "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
    "Away Or Any Clean Sheet",
    "HT Home to Win to Nil Yes/No", "HT Away to Win to Nil Yes/No",
    "2nd Half Home to Win to Nil Y/N",
    "2nd Half Away to Win to Nil Y/N",
    "Home To Win Both Halves", "Away To Win Both Halves",
    "Home To Score In Both Halves", "Away To Score In Both Halves",
    "GG in Both Halves Yes/No",
))


def index_inventory(event):
    """Index the live inventory into offers the selector can price.

    Returns {"markets": {name: [market, ...]}, "1x2": {outcome: odds},
    "over_under": [(line, over_odds, under_odds)], "ah": [...],
    "btts": {yes, no}, "dnb": {...}, "weh": {...}, "team_totals": [...],
    "counts": {family: [(line, over, under)]}, "halves": {...},
    "dc": {...}, "goal_bounds": {...}, "to_qualify": {...},
    "rtg": {...}, "or_markets": [...], "h2dc": {...}}.
    Only markets with status 0 and numeric odds > 1.0 are indexed.
    """
    odds = event.get("odds") or {}
    markets = odds.get("markets") or []
    idx = {"markets_by_name": {}, "1x2": None, "over_under": [],
           "ah_euro": [], "ah_asian": [], "btts": None, "dnb": None,
           "weh": None, "team_totals": [], "halves": {},
           "dc": None, "goal_bounds": None, "to_qualify": None,
           "clean_sheet": {}, "win_to_nil": {}, "draw_or_btts": None, "excluded": None,
           "dc_total": None, "asian_total": None,
           "rtg": None, "or_markets": [], "h2dc": None,
           "counts": {**{f.lower(): [] for f in COUNT_STORIES}, "corners_1h": []},
           "corners_markets": [], "variant_markets": []}
    for mk in markets:
        if not isinstance(mk, dict):
            continue
        if mk.get("status") not in (0, None):
            continue
        name = mk.get("name") or ""
        outcomes = mk.get("outcomes") or {}
        if not isinstance(outcomes, dict) or not outcomes:
            continue
        clean = {}
        for label, o in outcomes.items():
            v = _num(o)
            if v is not None and v > 1.0:
                clean[str(label)] = v
        if not clean:
            continue
        idx["markets_by_name"].setdefault(name, []).append(
            {"id": mk.get("id"), "name": name, "desc": mk.get("desc"),
             "specifier": mk.get("specifier") or "",
             "outcomes": clean})
        # All-markets pricing arms C (24 Dec 2026): selectable variants
        # the story arms never indexed keep their exact offered
        # identity here (name, desc, specifier, outcomes) so build_legs
        # can price that exact outcome. The elif chain below still runs
        # for its existing buckets; variant names land in halves or
        # nowhere there, never in a priced arm, so no leg duplicates.
        if name in _VARIANT_MARKET_NAMES or (
                name.startswith("Both Halves Over")):
            idx["variant_markets"].append(
                {"id": mk.get("id"), "name": name,
                 "desc": mk.get("desc"),
                 "specifier": str(mk.get("specifier") or ""),
                 "outcomes": clean})
        lname = name.lower()
        if name == "1X2" and idx["1x2"] is None:
            idx["1x2"] = clean
        elif name == "Over/Under":
            for label, o in clean.items():
                line = _parse_line_from_label(label)
                if line is None:
                    continue
                side = "over" if label.strip().lower().startswith("over") else (
                    "under" if label.strip().lower().startswith("under") else None)
                if side:
                    idx["over_under"].append((line, side, o))
        elif name in ("GG/NG", "BTTS", "Both Teams To Score"):
            # Exact plain market only, mirroring the Draw No Bet
            # Option E tightening below. The old loose match
            # ("both teams to score" in name) captured "No Draw Both
            # Teams To Score Y/N" — a harder market — while the plain
            # "GG/NG" the engine books never matched, so BTTS story
            # legs originated at the No-Draw price (ratios up to
            # 1.36x on 11 Dec 2026) and only the §2(g) guard corrected
            # them. The No-Draw variant is not plain BTTS and must
            # never source the leg; with no plain market offered there
            # is no BTTS source.
            idx["btts"] = clean
        elif name == "Draw No Bet":
            # Option E (3 Dec 2026): exact full-match market only. The
            # old loose match ("draw no bet" in name) let "1st/2nd Half
            # - Draw No Bet" overwrite the full-match market, so DNB
            # legs carried a HALF's DNB price (e.g. 2nd-half Home 1.02
            # for a full-match DNB leg). Halves DNB markets are not
            # full-match DNB and must never source the leg.
            idx["dnb"] = clean
        elif name == "Double Chance":
            # §3(a) arm: full-match Double Chance.
            idx["dc"] = clean
        elif name == "Goal Bounds":
            # §3(a) arm: total-goals Goal Bounds (exact totals + ranges).
            # The "- Home" / "- Away" variants are different markets and
            # are NOT indexed here.
            idx["goal_bounds"] = clean
        elif name == "To Qualify":
            # §3(a) arm: cup-tie qualification.
            idx["to_qualify"] = clean
        elif name == "1X2 & Over/Under":
            # Result & Total Goals arrives as one market row per
            # total line. Merge outcome labels across rows. Keeping
            # only the last row silently dropped every other line.
            idx["rtg"] = {**(idx.get("rtg") or {}), **clean}
        elif name == "2nd Half - Double Chance":
            # §3(a) arm: 2nd Half Double Chance. BEFORE the generic
            # "2nd half" bucket below — this is a DC market, not a
            # half-total market, and must never land in halves["h2"].
            idx["h2dc"] = clean
        elif name in ("Home O/U", "Away O/U"):
            # F-327: the book's team-total names carry no "total goals"
            # string, so the old substring arm never indexed them and
            # TEAM_GOALS legs were never built on real inventory.
            idx["team_totals"].append({"name": name, "outcomes": clean})
        elif name in ("Home Team Clean Sheet", "Away Team Clean Sheet"):
            idx["clean_sheet"]["home" if name.startswith("Home")
                               else "away"] = clean
        elif name in ("Home Team Win To Nil", "Away Team Win To Nil"):
            idx["win_to_nil"]["home" if name.startswith("Home")
                              else "away"] = clean
        elif name == "Draw Or GG/NG":
            idx["draw_or_btts"] = clean
        elif name == "Asian Total":
            # Slice C (16 Dec 2026): the distinct Asian Totals market
            # was never indexed, so no leg could compete when offered.
            idx["asian_total"] = clean
        elif name == "Excluded Goals":
            idx["excluded"] = clean
        elif name == "Double Chance & Total":
            # One market row per total line, as with 1X2 & Over/Under.
            idx["dc_total"] = {**(idx.get("dc_total") or {}), **clean}
        elif "corner" in lname:
            # F-327/audit-06: corner markets (handicap/1X2/range/1H)
            # must never fall into the goals-handicap or halves
            # buckets. Extended corner types are shadow/recorded via
            # market_register; total/team Over lines still reach the
            # count pool below. F-328: every offered corner market
            # indexed in corners_markets; 1H lines separate counts,
            # never pooled with full-time.
            idx["corners_markets"].append(
                {"id": mk.get("id"), "name": name, "desc": mk.get("desc"),
                 "outcomes": clean})
            _fam = "corners_1h" if ("1st half" in lname
                                    or "first half" in lname) else "corners"
            for label, o in clean.items():
                line = _parse_line_from_label(label)
                if line is None:
                    continue
                side = "over" if label.strip().lower().startswith("over") else (
                    "under" if label.strip().lower().startswith("under") else None)
                if side:
                    idx["counts"][_fam].append((line, side, o, name))
        elif " or over " in lname or " or under " in lname:
            # §3(a) arm: result-or-goals OR markets ("Home Team Or Over
            # X.5", "Away Team Or Over X.5", "Draw Or Over X.5"). The
            # line lives in the market DESC, parsed by the RTG arm.
            idx["or_markets"].append({"id": mk.get("id"), "name": name,
                                      "desc": mk.get("desc"),
                                      "specifier": mk.get("specifier") or "",
                                      "outcomes": clean})
        elif "win either half" in lname or "to win either half" in lname:
            # Win Either Half, normalised to {side: {"Yes": o, "No": o}}.
            # The real book offers PER-SIDE markets ("Home/Away To Win
            # Either Half", Yes/No) — the old code overwrote idx["weh"]
            # with the last market seen, so on real inventory one side
            # never got a leg (Stage 1 fix: accumulate per side). The
            # old flat shape ("Win Either Half", Home/Away outcomes,
            # synthetic packets) lands as Yes prices with No unknown.
            if idx.get("weh") is None:
                idx["weh"] = {}
            if "Yes" in clean:
                _side = ("Home" if "home" in lname else
                         "Away" if "away" in lname else None)
                if _side:
                    idx["weh"][_side] = {"Yes": clean["Yes"],
                                         "No": clean.get("No")}
            else:
                for _side in ("Home", "Away"):
                    if _side in clean:
                        idx["weh"][_side] = {"Yes": clean[_side],
                                             "No": None}
        elif "handicap" in lname:
            # F-327: full-match Asian Handicap is name "Handicap" with
            # desc "Asian Handicap -0.5" -- "asian" is in the DESC, not
            # the name, so every AH row landed in ah_euro and no AH
            # story leg was ever built. Half handicaps are not
            # full-match AH and stay out of both pools.
            _desc = str(mk.get("desc") or "")
            if "half" in lname:
                idx["halves"].setdefault(
                    "h1" if "1st" in lname else "h2", []).append(
                    {"id": mk.get("id"), "name": name, "desc": mk.get("desc"),
                     "specifier": mk.get("specifier") or "",
                     "outcomes": clean})
            elif "asian" in lname or "asian" in _desc.lower():
                idx["ah_asian"].append(
                    {"id": mk.get("id"), "desc": mk.get("desc"),
                     "outcomes": clean})
            else:
                idx["ah_euro"].append(
                    {"id": mk.get("id"), "desc": mk.get("desc"),
                     "outcomes": clean})
        elif "total goals" in lname and ("home" in lname or "away" in lname):
            idx["team_totals"].append({"name": name, "outcomes": clean})
        elif "1st half" in lname or "first half" in lname:
            idx["halves"].setdefault("h1", []).append(
                {"id": mk.get("id"), "name": name, "desc": mk.get("desc"),
                     "specifier": mk.get("specifier") or "",
                     "outcomes": clean})
        elif "2nd half" in lname or "second half" in lname:
            idx["halves"].setdefault("h2", []).append(
                {"id": mk.get("id"), "name": name, "desc": mk.get("desc"),
                     "specifier": mk.get("specifier") or "",
                     "outcomes": clean})
        elif "both halves" in lname:
            idx["halves"].setdefault("bh", []).append(
                {"id": mk.get("id"), "name": name, "desc": mk.get("desc"),
                     "specifier": mk.get("specifier") or "",
                     "outcomes": clean})
        else:
            for fam, keys in (("corners", ("corner",)), ("cards", ("card", "booking")),
                              ("shots", ("shot",)), ("fouls", ("foul",)),
                              ("offsides", ("offside",))):
                if any(k in lname for k in keys):
                    for label, o in clean.items():
                        line = _parse_line_from_label(label)
                        if line is None:
                            continue
                        side = "over" if label.strip().lower().startswith("over") else (
                            "under" if label.strip().lower().startswith("under") else None)
                        if side:
                            # Keep the market name: total lines and team
                            # lines must never be pooled (a team-corners
                            # Over 4.5 is not a rung of the total-corners
                            # ladder -- pooling them let the distance rule
                            # pick a trivially low team line as the total
                            # expression on the 1 Dec smoke board).
                            idx["counts"][fam].append((line, side, o, name))
                    break
    return idx


def _ou_lines(idx):
    """{line: {"over": odds, "under": odds}} for match totals."""
    out = {}
    for line, side, o in idx["over_under"]:
        out.setdefault(line, {})[side] = o
    return out


def _count_lines(idx, family):
    """{line: {"over": odds, "under": odds, "markets": [names]}} for TOTAL
    lines of one count family (team lines excluded -- see index_inventory).
    A market counts as a total line when its name carries no team side
    marker ("home"/"away"/"1st team"/"2nd team" or the literal team names
    are not available here, so the marker test is name-based)."""
    out = {}
    for row in idx["counts"][family]:
        line, side, o, name = (row + (None,))[:4] if len(row) == 3 else row
        lname = (name or "").lower()
        if "home" in lname or "away" in lname or "1st" in lname or "2nd" in lname:
            continue
        slot = out.setdefault(line, {})
        slot[side] = o
        slot.setdefault("markets", []).append(name)
    return out


def _team_count_lines(idx, family, side):
    """{line: {"over": odds, "under": odds, "markets": [names]}} for one
    side's TEAM lines."""
    out = {}
    for row in idx["counts"][family]:
        line, s, o, name = (row + (None,))[:4] if len(row) == 3 else row
        lname = (name or "").lower()
        if side not in lname:
            continue
        slot = out.setdefault(line, {})
        slot[s] = o
        slot.setdefault("markets", []).append(name)
    return out


def price_implied_total(idx, grid):
    """The price-implied total: the offered Over/Under line whose
    de-vigged Over probability is closest to 0.5. Used by the D5 cap."""
    lines = _ou_lines(idx)
    if not lines:
        return None
    best, best_gap = None, 1e9
    for line, sides in lines.items():
        if "over" in sides and "under" in sides:
            fair = devig_market([sides["over"], sides["under"]], "two_way",
                                family="totals")
            if fair:
                gap = abs(fair[0] - 0.5)
                if gap < best_gap:
                    best, best_gap = line, gap
    return best

# ---------------------------------------------------------------- pool pricing
# ORACLE ``tools/hfpts_pool_v6.py::price_event_v6`` (design step 1), adapted:
# against the Bookie NG allMarkets inventory, not ORACLE's registry.
# Evidence is a FLAG, not a filter (C6): record evidence_ok and the source
# count; a thin-evidence leg scores low on the Data component (rule 22)
# instead of being dropped.
def pool_price(idx, feats, devig_hook=None, devig_method=None):
    """Price every gradeable market in the inventory.

    Returns {"1x2_fair": [ph, pd, pa] | None, "markets": {key: {...}},
    "evidence_ok": bool, "n_sources": int}. Each market entry carries
    p_fair (de-vigged), p_hat (calibration-map chance -- identity here:
    no settled map exists yet, so p_hat IS the plain de-vigged price, per
    ORACLE owner decision 40), p_push (0.0 unless the leg has a push),
    and the evidence block. LADDER markets (nested Over/Under rungs) are
    priced per-line from their own two-way book via the E5 hook -- the
    cross-rung booksum (~2.3-3.3 on the 1 Dec board) is NEVER used as a
    divisor (E5 ladder.py classification).
    """
    out = {"markets": {}, "evidence_ok": False, "n_sources": 0,
           "1x2_fair": None}
    sources = set()
    for _side in ("home", "away"):
        _source = feats.get("xg_%s_source" % _side)
        if _source and _source != "none":
            sources.add(_source)
    if feats.get("xg_present") and not sources:
        sources.add(feats.get("xg_source") or "xg")
    if feats.get("fd_covered"):
        sources.add("football-data")
    if feats.get("stats_present"):
        sources.add("gismo-form")
    if feats.get("last5_present"):
        sources.add("match_statistics-last5")
    out["n_sources"] = len(sources)
    out["evidence_ok"] = bool(
        len(sources) >= 2
        and ("football-data" in sources or "gismo-form" in sources))
    if idx.get("1x2"):
        o = idx["1x2"]
        try:
            home_o = o.get("Home") or o.get("1")
            draw_o = o.get("Draw") or o.get("X")
            away_o = o.get("Away") or o.get("2")
            if home_o and draw_o and away_o:
                fair = devig_market([home_o, draw_o, away_o], "three_way",
                                    devig_hook=devig_hook,
                                    method=devig_method, family="1x2")
                out["1x2_fair"] = fair
                out["markets"]["1X2"] = {
                    "p_fair": {"Home": fair[0], "Draw": fair[1], "Away": fair[2]},
                    "p_hat": {"Home": fair[0], "Draw": fair[1], "Away": fair[2]},
                    "p_push": 0.0, "odds": dict(o),
                    "evidence_ok": out["evidence_ok"],
                    "n_sources": out["n_sources"]}
        except Exception:
            out["1x2_fair"] = None
    # Totals ladder: per-line two-way books (E5 ladder classification).
    for line, sides in _ou_lines(idx).items():
        if "over" in sides and "under" in sides:
            fair = devig_market([sides["over"], sides["under"]], "two_way",
                                devig_hook=devig_hook,
                                method=devig_method, family="totals")
            if fair:
                out["markets"]["Over/Under %s" % line] = {
                    "p_fair": {"Over": fair[0], "Under": fair[1]},
                    "p_hat": {"Over": fair[0], "Under": fair[1]},
                    "p_push": 0.0, "odds": dict(sides),
                    "evidence_ok": out["evidence_ok"],
                    "n_sources": out["n_sources"]}
    return out


# ---------------------------------------------------------------- combined score
# Rule 22 (Phase 7, 10 Dec 2026): 0.40 Edge + 0.20 Confidence + 0.15 Data + 0.00 LowVar + 0.10 News — reporting-only.
# Edge is from p_stats (C7 -- using the blended probability would shrink
# every edge to ~20% of its true size, final_p being 80% market).
# Confidence is the BAND-DISCOUNTED final_p (interim map, plan SS15).


def apply_referee_card_rate(counts, referee_avg):
    """Adjust home/away cards rates toward a referee's season
    cards-per-game. Returns (counts, info). Neutral unless the row is
    usable (n>=10) with a sane rate; the total move is shrunk by
    n/(n+10) toward the league total and capped at 15 percent of the
    current total and 0.6 cards. Missing data is recorded as not
    publicly available in info, never invented."""
    home = float(counts.get("home") or 0.0)
    away = float(counts.get("away") or 0.0)
    info = {"applied": False, "status": "not publicly available",
            "cards_per_game": None, "n_matches": None,
            "scope": None, "source": None, "fetched_at": None,
            "delta_total": 0.0}
    row = referee_avg if isinstance(referee_avg, dict) else {}
    cpg = _num(row.get("cards_per_game")
               if row.get("cards_per_game") is not None else
               row.get("cards_avg")
               if row.get("cards_avg") is not None else
               row.get("cards_per_match"))
    n = _num(row.get("n_matches")
             if row.get("n_matches") is not None else
             row.get("cards_sample"))
    scope = row.get("cards_scope") or row.get("scope")
    info.update({"cards_per_game": cpg,
                 "n_matches": int(n) if n is not None else None,
                 "scope": scope,
                 "source": row.get("source") or scope,
                 "fetched_at": row.get("fetched_at")})
    if cpg is None or n is None or n < 10 or not row.get("usable", n >= 10):
        info["status"] = ("weak prior only (n<10), no move"
                          if cpg is not None else info["status"])
        return {"home": home, "away": away}, info
    if not (0.5 <= cpg <= 10.0):
        info["status"] = "rate outside sane bounds, rejected"
        return {"home": home, "away": away}, info
    total = home + away
    if total <= 0:
        return {"home": home, "away": away}, info
    league_total = LEAGUE_DEFAULTS["cards"]
    shrunk = (n / (n + 10.0)) * cpg + (10.0 / (n + 10.0)) * league_total
    delta = shrunk - total
    cap = min(0.15 * total, 0.6)
    delta = max(-cap, min(cap, delta))
    info.update({"applied": delta != 0.0, "status": "applied",
                 "delta_total": round(delta, 4),
                 "shrunk_cards_per_game": round(shrunk, 4)})
    return {"home": round(home + delta / 2.0, 4),
            "away": round(away + delta / 2.0, 4)}, info



def combined_score(leg, feats):
    """Rule 22 combined score with a full breakdown. ``leg`` carries
    p_stats, final_p, p_fair, odds, story, and (for the pivot exception)
    pivoted. Returns the breakdown dict; the leg's "combined" is set by
    the caller. Corner picks take a further -4 (plan SS15) -- EXCEPT
    under Phase 2 story-first (GOAT_PHASE2_STORY_FIRST=1/true/yes),
    where the -4 is gone and corners compete on equal terms."""
    edge_pts = (leg["p_stats"] - leg["p_fair"]) * 100.0
    edge = W_EDGE * edge_component(edge_pts) / 100.0
    conf_adj = max(0.0, leg["final_p"] - band_discount(leg["final_p"]))
    data100 = data_score_100(feats)
    from oracle_adopt import market_anchored_cap, data_tier, corroboration_count
    conf_adj = market_anchored_cap(conf_adj, leg.get("p_fair"), data100)
    confidence = W_CONF * conf_adj
    data = W_DATA * data100 / 100.0
    lowvar = lowvar_score(leg["odds"], leg["final_p"])
    news = W_NEWS * news_score(feats)
    combined = edge + confidence + data + lowvar + news
    corner_discount = 0.0
    if leg.get("story") == "CORNERS" and not (
            os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower()
            in ("1", "true", "yes")):
        corner_discount = CORNER_COMBINED_DISCOUNT
        combined -= corner_discount
    return {"edge": round(edge, 2), "confidence": round(confidence, 2),
            "confidence_adj": round(conf_adj, 4),
            "band_discount": band_discount(leg["final_p"]),
            "data": round(data, 2), "data_100": data100,
            "lowvar": round(lowvar, 2), "news": round(news, 2),
            "combined": round(combined, 2),
            "corner_discount": corner_discount,
            "data_tier": data_tier(data100),
            "corroboration_count": corroboration_count(feats)}


# ---------------------------------------------------------------- leg building
# One leg per (story, market, line) offered in the live inventory, priced
# from the grid / NB count models. Under legs are built for the RECORD
# (evaluated-not-selected, rule 17) with eligible=False -- they never enter
# the combined-score ranking.

def _mk_leg(story, market, line, odds, p_win, p_push, p_fair, extra=None):
    probs = leg_probabilities(p_win, p_push, odds, p_fair, story=story)
    leg = {"story": story, "market": market, "line": line, "odds": odds,
           "p_fair": p_fair, "eligible": True, "direction": "over",
           "line_distance": line, "line_selected": line,
           "specifier": specifier_for(market, line),
           "step_down_reason": None, "pivoted": False}
    leg.update(probs)
    if extra:
        leg.update(extra)
    return leg


def _pair_fair(outcomes, label, devig_hook=None, devig_method=None,
               family=None):
    """De-vigged fair probability of ``label`` from its two-way pair.

    Finds the single other outcome in the same outcomes dict (the AH
    counterpart, the WEH other side, the Over/Under other side, the
    Yes/No other side) and de-vigs the pair (OO-EPC default). Returns
    (p_fair, method) or (None, None) when there is no usable counterpart.
    Callers fall back to the model probability and flag p_fair_method --
    they must NEVER pass the model probability as p_fair silently: that
    made final_p == p_stats, delta_p == 0 and the pivot's raw-edge test
    unpassable (fixed 1 Dec 2026 -- the pivot could never fire)."""
    if not isinstance(outcomes, dict):
        return None, None
    others = [(k, v) for k, v in outcomes.items()
              if k != label and isinstance(v, (int, float)) and v > 1.0]
    o = outcomes.get(label)
    if not isinstance(o, (int, float)) or o <= 1.0 or len(others) != 1:
        return None, None
    fair = devig_market([o, others[0][1]], "two_way", devig_hook,
                        devig_method, family=family)
    if not fair:
        return None, None
    return fair[0], "pair-devig (%s)" % (family or "two_way")




def _exact_arm_overlap_factor(name, vectors=None):
    low = str(name or "").lower()
    if "double chance &" in low or "dc and over/under" in low \
            or low.startswith("dc &") or " - dc &" in low \
            or low.endswith("- double chance"):
        # Each result is covered by two double-chance outcomes, so
        # fair probabilities across the book sum to two, not one.
        return 2.0
    if low in ("1st h res or match res",
               "1st half result or match result"):
        # Home, Draw and Away overlap. Half-time draw and
        # full-time home pays both Draw and Home, so fair
        # probabilities sum to the expected number of winning
        # outcomes: one plus the probability that the half-time
        # and full-time results differ. That sum is fixture
        # dependent, between one and two, and the model vectors
        # measure it exactly. A plain de-vig to one would
        # understate every fair probability in this book.
        total = sum(vector["p_win"] for vector in
                    (vectors or {}).values() if vector)
        return total if total > 0 else 1.0
    return 1.0


def _add_exact_pricing_arms(event, legs, ens, tensor, devig_hook,
                            devig_method):
    """Price missing halves, result-and-totals and combo outcomes.

    Raw market rows are the identity source. Name, description,
    specifier, outcome and odds stay together, so a sibling line can
    never supply the price or probability for another line. Existing
    exact legs win. Banned directions go to the evaluated record.
    Combo family legs stay shadow and ineligible. A variant whose
    settlement meaning is unproved returns no price from the arm and
    remains market_unmodeled in the manifest.
    """
    if not tensor or _classify_market is None:
        return
    # Cells below one billionth carry under three ten-millionths of
    # total mass on a normal grid. Dropping them halves exact-arm
    # run time. The pricing module renormalises the kept mass, so
    # every settlement vector still sums to one.
    tensor = {cell: p for cell, p in tensor.items() if p >= 1e-9}
    if not tensor:
        return
    for record in legs + ens:
        stamp_exact_identity(record)
    seen = {(r.get("market_name"), r.get("specifier") or "",
             r.get("outcome")) for r in legs + ens if r.get("outcome")}
    expected = {"ft": 0.0, "1h": 0.0, "2h": 0.0}
    total_p = sum(p for p in tensor.values() if p > 0)
    if total_p <= 0:
        return
    for (h1, a1, h2, a2), p in tensor.items():
        expected["1h"] += p * (h1 + a1) / total_p
        expected["2h"] += p * (h2 + a2) / total_p
        expected["ft"] += p * (h1 + a1 + h2 + a2) / total_p

    def scope_of(name):
        low = str(name or "").lower()
        if low.startswith("ht ") or "1st half" in low:
            return "1h"
        if "2nd half" in low:
            return "2h"
        return "ft"

    offered_lines = {}
    rows = []
    raw_markets = (event or {}).get("markets") or \
        ((event or {}).get("odds") or {}).get("markets") or []
    for mk in raw_markets:
        if mk.get("status") not in (0, None):
            continue
        name = mk.get("name") or mk.get("desc") or ""
        _cls = _classify_market(name, mk.get("desc") or "")
        family, stage = _cls["family"], _cls["stage"]
        if family not in _market_pricing_arms.PRICING_ARM_FAMILIES:
            continue
        outcomes = {}
        for label, odds in (mk.get("outcomes") or {}).items():
            value = _num(odds)
            if value is not None and value > 1.0:
                outcomes[str(label)] = value
        if not outcomes:
            continue
        vectors = {}
        for label in outcomes:
            vector = price_exact_outcome(
                tensor, name, label,
                specifier=mk.get("specifier") or "",
                desc=mk.get("desc") or "")
            vectors[label] = vector
            if vector and vector.get("line") is not None:
                offered_lines.setdefault(
                    (name, scope_of(name)), set()).add(vector["line"])
        rows.append((mk, name, family, stage, outcomes, vectors))

    def distance_line(name, line):
        if line is None:
            return None
        lines = sorted(offered_lines.get((name, scope_of(name))) or [line])
        below = [value for value in lines
                 if value < expected[scope_of(name)]]
        return max(below) if below else min(lines)

    # Existing result-and-total and half-total legs used their own
    # line as the distance line. That let a trivial low line compete
    # as if it were the central line. Apply the same central-line
    # distance rule the plain totals arm already uses.
    for leg in legs:
        family = _classify_market(
            leg.get("market_name") or "")["family"]
        if family in _market_pricing_arms.PRICING_ARM_FAMILIES \
                and leg.get("line") is not None:
            leg["line_distance"] = distance_line(
                leg.get("market_name"), leg.get("line"))

    for mk, name, family, stage, outcomes, vectors in rows:
        specifier = mk.get("specifier") or ""
        desc = mk.get("desc") or ""
        labels = list(outcomes)
        fair = devig_market(
            [outcomes[label] for label in labels],
            "multi" if len(labels) > 2 else "two_way",
            devig_hook, devig_method, family=family)
        factor = _exact_arm_overlap_factor(name, vectors)
        for position, label in enumerate(labels):
            key = (name, specifier, label)
            if key in seen:
                continue
            vector = vectors.get(label)
            if vector is None:
                continue
            seen.add(key)
            banned = bool(_is_under_direction
                          and _is_under_direction(name, label, family))
            p_win = vector["p_win"] + 0.5 * vector["p_half_win"]
            p_push = (vector["p_push"] + 0.5 * vector["p_half_win"]
                      + 0.5 * vector["p_half_loss"])
            if banned:
                ens.append({
                    "story": "HALVES" if family == "halves"
                    else "RESULT_TOTALS",
                    "market": name, "market_name": name,
                    "specifier": specifier, "outcome": label,
                    "line": vector.get("line"), "eligible": False,
                    "family": family, "register_stage": stage,
                    "model_p": p_win,
                    "settlement_vector": {
                        k: vector[k] for k in
                        ("p_win", "p_half_win", "p_push",
                         "p_half_loss", "p_loss")},
                    "reason": "Banned direction - recorded, never "
                              "selected"})
                continue
            if fair and position < len(fair):
                p_fair = min(0.999, factor * fair[position])
                fair_method = (
                    "overlap-aware-devig factor %.0f" % factor
                    if factor != 1.0 else "exact-book-devig")
            else:
                p_fair = p_win
                fair_method = "model-only"
            story = "HALVES" if family == "halves" else "RESULT_TOTALS"
            leg = _mk_leg(
                story, name, vector.get("line"), outcomes[label],
                p_win, p_push, p_fair,
                {"outcome": label, "market_name": name,
                 "specifier": specifier, "family": family,
                 "register_stage": stage,
                 "pricing_arm": "exact-half-tensor",
                 "p_fair_method": fair_method,
                 "settlement_vector": {
                     k: vector[k] for k in
                     ("p_win", "p_half_win", "p_push",
                      "p_half_loss", "p_loss")}})
            leg["line_distance"] = distance_line(name, vector.get("line"))
            if " or over " in name.lower() or \
                    name.lower().endswith(" or gg/ng"):
                leg["or_market"] = True
            if stage == "shadow":
                leg["eligible"] = False
                leg["shadow"] = True
                leg["shadow_reason"] = (
                    "Combo family priced for proof only. It stays "
                    "ineligible until the family promotion bar passes.")
            legs.append(leg)


def _count_cell(label):
    """[lo, hi] count cell for an exact-count outcome label.

    hi None is the open tail. "No goal" is the zero cell. A range
    into the tail ("1-5+") is lo to infinity. Returns None for a
    label that is not a count cell.
    """
    text = " ".join(str(label or "").strip().lower().split())
    if text == "no goal":
        return (0, 0)
    try:
        if "-" in text:
            lo_text, hi_text = text.split("-", 1)
            lo = int(lo_text)
            if hi_text.endswith("+"):
                int(hi_text[:-1])
                return (lo, None)
            hi = int(hi_text)
            return (lo, hi) if hi >= lo else None
        if text.endswith("+"):
            return (int(text[:-1]), None)
        exact = int(text)
        return (exact, exact)
    except ValueError:
        return None


def _count_partition_cells(outcomes):
    """Exact cells that partition the count, or None.

    Only single-count and tail labels count as cells here, so Goal
    Bounds ranges never pose as a partition. The cells must cover
    zero to infinity with no gap and no overlap.
    """
    cells = []
    for label in outcomes or {}:
        text = str(label).strip().lower()
        if "-" in text:
            continue
        cell = _count_cell(label)
        if cell is not None:
            cells.append((label, cell))
    cells.sort(key=lambda row: row[1][0])
    if not cells or cells[0][1][0] != 0:
        return None
    for (_, (_, prev_hi)), (_, (lo, _)) in zip(cells, cells[1:]):
        if prev_hi is None or lo != prev_hi + 1:
            return None
    if cells[-1][1][1] is not None:
        return None
    return cells


def _count_fair_map(family, outcomes, devig_hook=None,
                    devig_method=None):
    """{outcome: (p_fair, method)} for one exact-count market.

    Fair prices come from the book, margin removed, never from the
    model dressed as fair:
    - odd or even: the two-way pair.
    - a market whose outcomes partition the count (Exact Goals,
      Goal Range): de-vig the partition.
    - Goal Bounds: de-vig the exact-cell partition inside the
      market, then sum the cells inside each range. Ranges overlap,
      so the ranges themselves are never de-vigged as a partition.
    - Excluded Goals: each outcome excludes one partition cell, so
      the fair chances sum to cells minus one. The de-vigged share
      is scaled back by that factor.
    Anything else returns an empty map and the caller flags the leg
    model-only. An incomplete partition is not completed by guess.
    """
    outcomes = outcomes or {}
    if family == "odd_even":
        fair = {}
        for label in outcomes:
            p_fair, _method = _pair_fair(
                outcomes, label, devig_hook, devig_method,
                family=family)
            if p_fair is not None:
                fair[label] = (p_fair, "pair-devig (Odd/Even)")
        return fair
    cells = _count_partition_cells(outcomes)
    if cells:
        labels = [label for label, _cell in cells]
        shares = devig_market(
            [outcomes[label] for label in labels], "multi",
            devig_hook, devig_method, family=family)
        if shares:
            if family == "excluded_number_of_goals":
                factor = len(labels) - 1
                return {
                    label: (min(1.0, factor * share),
                            "excluded-overlap-devig "
                            "((cells-1) x de-vigged share)")
                    for label, share in zip(labels, shares)}
            fair = {}
            for label in outcomes:
                cell = _count_cell(label)
                if cell is None:
                    continue
                lo, hi = cell
                fair[label] = (sum(
                    share for (_cell_label, (clo, chi)), share
                    in zip(cells, shares)
                    if clo >= lo and (hi is None
                                      or (chi is not None
                                          and chi <= hi))),
                    "exact-count-partition-devig")
            return fair
    # Goal Range outcomes are disjoint ranges covering the count.
    ranged = [(label, _count_cell(label)) for label in outcomes]
    if ranged and all(cell is not None for _label, cell in ranged):
        ordered = sorted(ranged, key=lambda row: row[1][0])
        covers = ordered[0][1][0] == 0 and ordered[-1][1][1] is None
        for (_, (_, prev_hi)), (_, (lo, _)) in zip(
                ordered, ordered[1:]):
            if prev_hi is None or lo != prev_hi + 1:
                covers = False
        if covers:
            labels = [label for label, _cell in ordered]
            shares = devig_market(
                [outcomes[label] for label in labels], "multi",
                devig_hook, devig_method, family=family)
            if shares:
                return {label: (share, "range-partition-devig")
                        for label, share in zip(labels, shares)}
    return {}


def build_legs(event, feats, central, grid, half_probs, idx, pool,
               devig_hook=None, devig_method=None, priced_ladders=None,
               ladder_refusals=None, half_tensor=None, h1_share=None,
               tensor=None):
    """Price every adapted story leg for one fixture (design step 7).

    ``priced_ladders`` is the ``by_line`` dict from
    price_ladders_for_event() (patch P-E5-B1-3); ``ladder_refusals`` the
    refused markets (their legs are skipped with reason
    "ladder-non-monotone"). Returns (legs, evaluated_not_selected, notes).
    ``legs`` are the eligible Over-direction legs; ``evaluated_not_selected``
    records the Under legs (and Both Halves Under 1.5 - Yes) with reason
    "Under-direction - banned by rule 17". CORRECT_SCORE contributes its
    top cell as a signal only, never a leg.
    """
    if tensor is None and isinstance(half_tensor, dict):
        tensor = half_tensor
    legs, ens = [], []
    notes = []
    mu_total, mu_h, mu_a = central["mu_total"], central["mu_home"], central["mu_away"]
    gd = central["goal_diff"]
    ou = _ou_lines(idx)
    price_imp_total = price_implied_total(idx, grid)
    d5_fires = (price_imp_total is not None
                and (mu_total - price_imp_total) > D5_OVER_CAP)

    # --- GOALS: Over lines, distance line = largest offered line < mu_total
    over_lines = sorted(l for l, s in ou.items() if "over" in s)
    goals_refused = (ladder_refusals or {}).get("Over/Under")
    if goals_refused:
        notes.append({"market_skipped": "Over/Under",
                      "reason": "ladder-non-monotone: %s" % goals_refused})
    if over_lines and not goals_refused:
        dist_line = max([l for l in over_lines if l < mu_total],
                        default=min(over_lines))
        for line in over_lines:
            sides = ou[line]
            p_win, p_push = price_total_over_under(grid, line, "over")
            # G-E5-1 fix (patch P-E5-B1-2): never price [over, over] --
            # an Over-only line gets its p_fair from the E5 ladder row
            # (per-line anchor or ratio-chain) or NOT AT ALL (model-only
            # fallback, flagged market_unpriceable).
            row = (priced_ladders or {}).get(("Over/Under", line))
            p_fair = _ladder_p_fair_over(line, sides, row, family="totals")
            leg_unpriceable = p_fair is None
            if leg_unpriceable:
                p_fair = p_win
            leg = _mk_leg("GOALS", "Over/Under", line, sides["over"],
                          p_win, p_push, p_fair)
            leg["line_distance"] = dist_line
            leg["market_unpriceable"] = leg_unpriceable
            if leg_unpriceable:
                leg["p_fair_method"] = "model-only (ladder unanchored or Under missing)"
            if d5_fires:
                leg["d5_capped"] = True
                leg["d5_note"] = ("expected total %.2f exceeds price-implied "
                                  "%.2f by > %.2f -- at most Medium"
                                  % (mu_total, price_imp_total, D5_OVER_CAP))
            legs.append(leg)
        # Under legs: priced for the record only (both sides required).
        for line in over_lines:
            sides = ou[line]
            if "under" not in sides:
                continue
            p_win_u, p_push_u = price_total_over_under(grid, line, "under")
            ens.append({"story": "GOALS", "market": "Over/Under",
                        "line": line, "direction": "under", "eligible": False,
                        "reason": "Under-direction - banned by rule 17",
                        "p_stats": round(p_win_u / max(1 - p_push_u, 1e-9), 4)})

    # --- BTTS: Yes only.
    # Restored by Amendment A2 (5 Dec 2026) — btts is a kept family again.
    if idx.get("btts"):
        b = idx["btts"]
        yes_o = b.get("Yes") or b.get("YES") or b.get("yes")
        no_o = b.get("No") or b.get("NO") or b.get("no")
        if yes_o and no_o:
            n = len(grid) - 1
            p_yes = sum(grid[h][a] for h in range(1, n + 1)
                        for a in range(1, n + 1))
            fair = devig_market([yes_o, no_o], "two_way", devig_hook,
                                devig_method, family="btts")
            legs.append(_mk_leg("BTTS", "BTTS", None, yes_o, p_yes, 0.0,
                                fair[0] if fair else p_yes))
            ens.append({"story": "BTTS", "market": "BTTS", "line": None,
                        "direction": "no",
                        "reason": "Under-direction - banned by rule 17",
                        "p_stats": round(1 - p_yes, 4)})

    # --- TEAM_GOALS: every offered team Over line (F-327; was
    # 0.5/1.5 only and never indexed on real inventory). Fair price
    # from the real Over/Under pair when offered -- the synthetic
    # [o, o*1.5] devig (F-175) is gone.
    for side, mu in (("home", mu_h), ("away", mu_a)):
        _tt_lines = {}
        for tt in idx["team_totals"]:
            if side not in tt["name"].lower():
                continue
            for label, o in tt["outcomes"].items():
                line = _parse_line_from_label(label)
                if line is None:
                    continue
                _k = "over" if label.strip().lower().startswith("over") else (
                    "under" if label.strip().lower().startswith("under")
                    else None)
                if _k:
                    _tt_lines.setdefault(line, {})[_k] = o
        _over = sorted(l for l, v in _tt_lines.items() if "over" in v)
        _dist = max([l for l in _over if l < mu], default=None)
        for line in _over:
            sides = _tt_lines[line]
            p_win, p_push = price_team_total(grid, line, side, "over")
            if "under" in sides:
                fair = devig_market([sides["over"], sides["under"]],
                                    "two_way", devig_hook, devig_method,
                                    family="team_goals")
                p_fair = fair[0] if fair else p_win
                method = "pair-devig (Over/Under)"
            else:
                p_fair, method = p_win, "model-only (no Under price)"
            leg = _mk_leg("TEAM_GOALS", "Team Over", line, sides["over"],
                          p_win, p_push, p_fair,
                          {"team": side, "p_fair_method": method})
            leg["line_distance"] = _dist if _dist is not None else line
            legs.append(leg)
            if "under" in sides:
                # Under is priced for the record with its exact offered
                # identity, banned by rule 17, never a leg. Without
                # this record the outcome read as unmodeled.
                _p_u, _push_u = price_team_total(grid, line, side,
                                                 "under")
                ens.append({
                    "story": "TEAM_GOALS",
                    "market": "Home O/U" if side == "home" else "Away O/U",
                    "market_name": "Home O/U" if side == "home"
                    else "Away O/U",
                    "line": line, "direction": "under",
                    "eligible": False,
                    "reason": "Under-direction - banned by rule 17",
                    "outcome": "Under %g" % line,
                    "specifier": "total=%g" % line,
                    "p_stats": round(
                        _p_u / max(1 - _push_u, 1e-9), 4)})

    # --- RESULT_HANDICAP: 1X2 favourite / DNB / AH lines.
    ph, pd_, pa = price_1x2(grid)
    if idx.get("1x2"):
        o = idx["1x2"]
        home_o = o.get("Home") or o.get("1")
        draw_o = o.get("Draw") or o.get("X")
        away_o = o.get("Away") or o.get("2")
        fair = pool.get("1x2_fair")
        if home_o and draw_o and away_o and fair:
            fav = "home" if ph >= pa else "away"
            fav_p, fav_o = (ph, home_o) if fav == "home" else (pa, away_o)
            legs.append(_mk_leg("RESULT_HANDICAP", "1X2", None, fav_o,
                                fav_p, 0.0, fair[0] if fav == "home" else fair[2],
                                {"team": fav, "p_win": fav_p, "p_draw": pd_,
                                 "outcome": "Home" if fav == "home"
                                 else "Away",
                                 "market_name": "1X2", "specifier": ""}))
            # Every offered 1X2 outcome is priced from the same grid.
            # The story ships the favourite side as a leg; the other
            # two outcomes are evaluated records with exact identity,
            # never unmodeled and never silently dropped.
            for _label, _p in (("Home", ph), ("Draw", pd_),
                               ("Away", pa)):
                if _label == ("Home" if fav == "home" else "Away"):
                    continue
                ens.append({
                    "story": "RESULT_HANDICAP", "market": "1X2",
                    "market_name": "1X2", "line": None,
                    "direction": "over", "eligible": False,
                    "reason": "priced from score grid, story ships "
                              "favourite side only",
                    "outcome": _label, "specifier": "",
                    "p_stats": round(_p, 4)})
    if idx.get("dnb"):
        d = idx["dnb"]
        for label, o in d.items():
            side = "home" if "home" in label.lower() or label.strip().lower().startswith("1") else (
                "away" if "away" in label.lower() or label.strip().lower().startswith("2") else None)
            if side is None:
                continue
            # DNB: p_win outright = P(side wins), p_push = P(draw); the
            # conditional p_stats = p_win / (1 - p_draw). Structured
            # p_win / p_draw fields are REQUIRED (FCSB regression).
            p_side = ph if side == "home" else pa
            fair_dnb = (p_side / (1 - pd_)) if pd_ < 1 else p_side
            # Fair DNB price from the de-vigged 1X2 (rule 25 arithmetic).
            p_fair = fair_dnb
            leg = _mk_leg("RESULT_HANDICAP", "DNB", None, o,
                          p_side, pd_, p_fair,
                          {"team": side, "p_win": p_side, "p_draw": pd_,
                           "p_win_outright": p_side})
            legs.append(leg)
    # AH lines from the Asian Handicap markets (and European handicap
    # 3-way markets are skipped -- they are 1X2-shaped, not AH).
    for ah in idx["ah_asian"]:
        for label, o in ah["outcomes"].items():
            line = _parse_line_from_label(label)
            if line is None:
                continue
            side = "home" if "home" in label.lower() else (
                "away" if "away" in label.lower() else None)
            if side is None:
                continue
            # Outcome labels carry the line as applied to the side, e.g.
            # "Home -1.0": the side's handicap is the parsed line.
            p_win, p_push = price_ah(grid, line, side)
            # Fair price from the grid-implied AH book is not in the
            # inventory as a two-way pair; use the model-implied fair
            # probability as p_fair and record the method.
            p_fair_ah, fair_method = _pair_fair(
                ah["outcomes"], label, devig_hook, devig_method, family="ah")
            # Outcome labels carry the line as applied to the side, e.g.
            # "Home -1.0": the side's handicap is the parsed line, and
            # price_ah prices that side line. But the leg itself must
            # carry the HOME-signed line (Fix 6, 5 Dec 2026): the book /
            # analysis / binder convention is desc sign = home handicap,
            # so Away +1.0 is hcp=-1, not hcp=1. Convert before _mk_leg;
            # the side line survives in the outcome label (extra).
            hcp_line = line if side == "home" else -line
            legs.append(_mk_leg("RESULT_HANDICAP", "AH", hcp_line, o,
                                p_win, p_push,
                                p_fair_ah if p_fair_ah is not None else p_win,
                                {"team": side, "p_win": p_win,
                                 "p_draw": 0.0, "outcome_label": label,
                                 "p_fair_method": fair_method or (
                                     "grid-implied (no AH counterpart)")}))

    # --- HALVES: Win Either Half + H2 Over 0.5 + BHU15 - No. H1 Over 0.5
    # legs are CUT (Amendment A2, 5 Dec 2026: 1st Half Total Over 0.5
    # only); H2 Over 0.5 legs are KEPT (Second Half Goals Over, canonical
    # key second_half_goals). Win Either Half and Both Halves Under 1.5 -
    # No stay (whitelisted families #7/#8); the _is_half_total_market
    # guard stays as the record of the Option E misattribution fix
    # (§2(g)).
    if idx.get("weh"):
        for _side, _outs in idx["weh"].items():
            if _side not in ("Home", "Away"):
                continue
            if isinstance(_outs, dict):
                _o, _no = _outs.get("Yes"), _outs.get("No")
            else:  # defensive: a bare odds value (old flat shape)
                _o, _no = _outs, None
            if not _o:
                continue
            side = _side.lower()
            p = half_probs["p_weh_home"] if side == "home" else half_probs["p_weh_away"]
            if _no:
                p_fair_weh, _fm = _pair_fair(
                    {"Yes": _o, "No": _no}, "Yes", devig_hook,
                    devig_method, family="weh")
            else:
                # Flat shape (no No price): model-only p_fair, flagged.
                p_fair_weh, _fm = None, None
            legs.append(_mk_leg("HALVES", "Win Either Half", None, _o,
                                p, 0.0,
                                p_fair_weh if p_fair_weh is not None else p,
                                {"team": side,
                                 "p_win_h1": half_probs["p_h1_home"] if side == "home" else half_probs["p_h1_away"],
                                 "p_win_h2": half_probs["p_h2_home"] if side == "home" else half_probs["p_h2_away"],
                                 "p_win_match": ph if side == "home" else pa,
                                 "p_fair_method": "pair-devig (Yes/No)"
                                 if p_fair_weh is not None else
                                 "model-only (no No price)"}))
    # H2 Over 0.5 only (Amendment A2): H1 Over 0.5 is cut, H2 is kept
    # (Second Half Goals Over). The Option E guard still applies — only
    # a true half-TOTAL market may express the leg (see
    # _is_half_total_market); team-total and count halves markets are a
    # different price.
    for half, key in (("h1", "p_1h_over05"), ("h2", "p_2h_over05")):
        for mk in idx["halves"].get(half, []):
            if not _is_half_total_market(mk["name"]):
                continue
            for label, o in mk["outcomes"].items():
                if not label.strip().lower().startswith("over"):
                    continue
                if _parse_line_from_label(label) != 0.5:
                    continue
                p_fair_h, _fm = _pair_fair(
                    mk["outcomes"], label, devig_hook, devig_method,
                    family="halves")
                legs.append(_mk_leg("HALVES", "%s Over 0.5" % half.upper(),
                                    0.5, o, half_probs[key], 0.0,
                                    p_fair_h if p_fair_h is not None
                                    else half_probs[key],
                                    {"source_market": mk["name"],
                                     "source_market_id": mk.get("id")}))
    # D-18 (10 Dec 2026): the Both Halves leg prices ONLY from the
    # measured rate — the mean of the two teams' empirical rates of
    # 2+-goal halves, counted from half-time scores (goal-timing halves
    # last-10 counts, both sides n>=5; football-data season rates first
    # when covered). When no rate exists the leg is NOT built: the No side
    # is recorded evaluated-not-selected with reason "Not publicly
    # available", never priced from the Poisson tensor — which is how 22
    # picks were made on a rate that was never computed. (half_probs'
    # p_bhu15_no stays on the verdict as a diagnostic only; no leg uses
    # it.) The Yes side stays Under-direction, banned by rule 17.
    _bh_gth = {"home": {"two_plus_goal_half_matches": (
        (feats.get("goal_timing") or {}).get("home", {}).get(
            "two_plus_goal_half_matches")),
        "matches": (feats.get("goal_timing") or {}).get("home", {}).get("matches")},
        "away": {"two_plus_goal_half_matches": (
            (feats.get("goal_timing") or {}).get("away", {}).get(
                "two_plus_goal_half_matches")),
            "matches": (feats.get("goal_timing") or {}).get("away", {}).get("matches")}}
    _bh = gp.measured_both_halves_no_rate(
        _bh_gth, feats.get("fd_measured_both_halves"))
    for mk in idx["halves"].get("bh", []):
        # Option E: only the "Both Halves Under X.5" market may express
        # the Both-Halves-No leg (see _is_both_halves_under_market).
        if not _is_both_halves_under_market(mk["name"]):
            continue
        for label, o in mk["outcomes"].items():
            ll = label.strip().lower()
            if ll.startswith("no"):
                if _bh is None:
                    ens.append({"story": "HALVES",
                                "market": "Both Halves Under 1.5 - No",
                                "line": None, "direction": "over",
                                "eligible": False,
                                "reason": "Both Halves unavailable — no half-time rate (Not publicly available)",
                                "p_stats": None})
                    continue
                p_bh, _nh, _na, _src = _bh
                p_fair_bhu, _fm = _pair_fair(
                    mk["outcomes"], label, devig_hook, devig_method,
                    family="bhu15")
                legs.append(_mk_leg("HALVES", "Both Halves Under 1.5 - No",
                                    None, o, p_bh, 0.0,
                                    p_fair_bhu if p_fair_bhu is not None
                                    else p_bh,
                                    {"source_market": mk["name"],
                                     "source_market_id": mk.get("id"),
                                     "bh_rate": round(p_bh, 4),
                                     "bh_n_home": _nh, "bh_n_away": _na,
                                     "bh_source": _src}))
            elif ll.startswith("yes"):
                ens.append({"story": "HALVES",
                            "market": "Both Halves Under 1.5 - Yes",
                            "line": None, "direction": "under",
                            "eligible": False,
                            "reason": "Under-direction - banned by rule 17",
                            "p_stats": round(1 - _bh[0], 4) if _bh is not None else None})

    # --- Count stories: CORNERS only (P2 model). Cards / shots / fouls /
    # offsides ladders are RETIRED (§6 step 5 — the
    # cards_shots_fouls_offsides family is cut). Corner story types
    # (Total / Team Corners) STAY, with the §3(d) investigation recorded
    # at CORNER_COMBINED_DISCOUNT. Phase 2 story-first: under
    # GOAT_PHASE2_STORY_FIRST the -4 and the V-L1 guard no longer apply
    # to these legs (see combined_score / _line_rules_selectable).
    for fam in ("CORNERS",):
        fam_key = fam.lower()
        mu_h_c, mu_a_c = count_means(feats, fam_key)
        mu_total_c = mu_h_c + mu_a_c
        market_mu = None
        blend_info = None
        form_info = None
        if fam == "CORNERS":
            # Slice C, D17 (Q4): formation corners term on the per-team
            # split, BEFORE the market blend (same rescale pattern as
            # the blend below). Offensive formations generate more
            # corners; the term is a small interim prior.
            _form = feats.get("formation") if _SLICE_C_AVAILABLE else None
            if _form:
                mu_h_c *= _form["home"]["corners_mult"]
                mu_a_c *= _form["away"]["corners_mult"]
                mu_total_c = mu_h_c + mu_a_c
                form_info = {"home": _form["home"]["category"],
                             "away": _form["away"]["category"],
                             "corners_mult_home": _form["home"]["corners_mult"],
                             "corners_mult_away": _form["away"]["corners_mult"]}
            market_mu = market_implied_corners(idx)
            mu_total_c, blend_info = blend_corners_with_market(
                mu_total_c, market_mu)
            # Rescale the split proportionally to the blended total.
            raw_total = mu_h_c + mu_a_c
            if raw_total > 0:
                mu_h_c *= mu_total_c / raw_total
                mu_a_c *= mu_total_c / raw_total
        vr = (feats.get("league_vr", {}).get(fam_key)
              or COUNT_VARIANCE_RATIO[fam_key])
        dist = count_distribution(mu_h_c, mu_a_c, fam_key, var_ratio=vr)
        clines = _count_lines(idx, fam_key)
        over_lines = sorted(l for l, s in clines.items() if "over" in s)
        dist_line = None
        if over_lines:
            dist_line = max([l for l in over_lines if l < mu_total_c],
                            default=min(over_lines))
        for line in over_lines:
            sides = clines[line]
            # Skip refused (non-monotone) ladder markets (G-E5-2).
            market_name = (sides.get("markets") or [None])[0]
            if market_name and (ladder_refusals or {}).get(market_name):
                notes.append({"market_skipped": market_name,
                              "reason": "ladder-non-monotone: %s"
                              % ladder_refusals[market_name]})
                continue
            p_win, p_push = price_count_over_under(dist, line, "over")
            # G-E5-1 fix: ladder row first, else per-line pair, else
            # model-only (flagged) -- never [over, over] -> 0.5.
            row = (priced_ladders or {}).get((market_name, line))
            p_fair = _ladder_p_fair_over(line, sides, row, family=fam_key)
            leg_unpriceable = p_fair is None
            if leg_unpriceable:
                p_fair = p_win
            leg = _mk_leg(fam, "Total %s" % fam.capitalize(), line,
                          sides["over"], p_win, p_push, p_fair,
                          {"mu_total": round(mu_total_c, 2),
                           "mu_home": round(mu_h_c, 2),
                           "mu_away": round(mu_a_c, 2),
                           "count_model": COUNT_MODEL,
                           "var_ratio": vr,
                           "market_blend": blend_info,
                           "formation": form_info})
            leg["line_distance"] = dist_line
            leg["market_unpriceable"] = leg_unpriceable
            if leg_unpriceable:
                leg["p_fair_method"] = "model-only (ladder unanchored or Under missing)"
            legs.append(leg)
        # Team lines (e.g. team corners Over 3.5 / 4.5, design SS4) are
        # priced from the SINGLE-TEAM distribution with the team's own
        # distance rule (largest line < mu_team) -- never from the total
        # distribution and never pooled with total rungs.
        for side, mu_team in (("home", mu_h_c), ("away", mu_a_c)):
            tlines = _team_count_lines(idx, fam_key, side)
            tover = sorted(l for l, s in tlines.items() if "over" in s)
            if not tover:
                continue
            team_dist = [nb_pmf(k, mu_team, vr) if COUNT_MODEL == "nb"
                         else geometric_poisson_pmf(k, mu_team, vr)
                         if COUNT_MODEL == "geo_poisson"
                         else poisson_pmf(k, mu_team)
                         for k in range(41)]
            ssum = sum(team_dist)
            team_dist = [v / ssum for v in team_dist]
            t_dist_line = max([l for l in tover if l < mu_team],
                              default=min(tover))
            for line in tover:
                sides = tlines[line]
                # Skip refused (non-monotone) ladder markets (G-E5-2).
                tname = (sides.get("markets") or [None])[0]
                if tname and (ladder_refusals or {}).get(tname):
                    continue
                p_win, p_push = price_count_over_under(team_dist, line, "over")
                # G-E5-1 fix: ladder row first, else per-line pair, else
                # model-only (flagged) -- never [over, over] -> 0.5.
                row = (priced_ladders or {}).get((tname, line))
                p_fair = _ladder_p_fair_over(line, sides, row, family=fam_key)
                leg_unpriceable = p_fair is None
                if leg_unpriceable:
                    p_fair = p_win
                leg = _mk_leg(fam, "Team %s %s" % (side.capitalize(), fam.capitalize()),
                              line, sides["over"], p_win, p_push, p_fair,
                              {"team": side, "mu_team": round(mu_team, 2),
                               "count_model": COUNT_MODEL, "var_ratio": vr})
                leg["line_distance"] = t_dist_line
                leg["market_unpriceable"] = leg_unpriceable
                if leg_unpriceable:
                    leg["p_fair_method"] = "model-only (ladder unanchored or Under missing)"
                legs.append(leg)
        for line in over_lines:
            sides = clines[line]
            p_win_u, p_push_u = price_count_over_under(dist, line, "under")
            ens.append({"story": fam, "market": "Total %s" % fam.capitalize(),
                        "line": line, "direction": "under", "eligible": False,
                        "reason": "Under-direction - banned by rule 17",
                        "p_stats": round(p_win_u / max(1 - p_push_u, 1e-9), 4)})
        if fam == "CORNERS":
            _cnote = {"corners_mu_total": round(mu_total_c, 2),
                      "corners_market_implied": market_mu,
                      "corners_model": COUNT_MODEL, "var_ratio": vr}
            if form_info:
                _cnote["formation"] = form_info
            notes.append(_cnote)
    # --- §3(a) new whitelist arms -------------------------------------
    # Every arm prices from the same scoreline distribution the selector
    # already builds (grid / half_probs / central estimate) — no new data
    # source. Odds on every leg are the live book odds from idx (the
    # §2(g) rule); p_fair is the margin-removed book price, never a
    # modelled price passed off as odds.
    # DOUBLE_CHANCE: union probabilities from the 1X2 grid regions.
    if idx.get("dc"):
        d = idx["dc"]
        _dc_p = {"Home or Draw": ph + pd_, "Home or Away": 1.0 - pd_,
                 "Draw or Away": pd_ + pa}
        _dc_fair_map = _dc_fair(d)
        for _label, _p_union in _dc_p.items():
            _o = d.get(_label)
            if _o is None:
                continue
            legs.append(_mk_leg(
                "DOUBLE_CHANCE", "Double Chance", None, _o, _p_union, 0.0,
                _dc_fair_map[_label] if _dc_fair_map else _p_union,
                {"outcome": _label, "p_win": _p_union, "p_draw": pd_,
                 "p_fair_method": "dc-overlap-devig (2*q/sum(q))"
                 if _dc_fair_map else "model-only (DC odds incomplete)"}))
    # EXACT-COUNT ARMS (24 Dec 2026 all-markets pricing arms B):
    # Goal Bounds and Excluded Goals are selectable and priced here.
    # Exact Goals, Multigoals, Goal Range and Odd/Even are shadow
    # and have exactly one canonical pricing source:
    # shadow_market_pricing.build_shadow_rows, attached to the
    # verdict by attach_shadow_market_rows with promotion bar and
    # settlement. This arm must not also mint shadow legs for them,
    # or two prices for one exact identity compete and the leg pool
    # carries ineligible duplicates. Every variant settles on
    # one count in one scope (period and side from the market
    # name), priced from the grid marginal or the half tensor
    # marginal at the caller's first-half share. No push exists in
    # these shapes: exact, range, excluded and parity outcomes all
    # win or lose outright. Low-count Under shapes and tail
    # exclusions are recorded banned, never legs. An outcome shape
    # with no proven settlement is named unmodeled in notes and
    # left for the manifest, never guessed.
    _count_stories = {"goal_bounds": "GOAL_BOUNDS",
                      "excluded_number_of_goals": "GOAL_BOUNDS"}
    for _name, _rows in (idx.get("markets_by_name") or {}).items():
        if _classify_market is None:
            break
        _cls = _classify_market(_name)
        _family = _cls["family"]
        if _family not in _count_stories:
            continue
        for _row in _rows:
            _outcomes = _row.get("outcomes") or {}
            _dist = goal_count_distribution(
                grid, _name, h1_share=h1_share)
            _scope = goal_count_scope(_name)
            _fair_map = _count_fair_map(
                _family, _outcomes, devig_hook, devig_method)
            for _label, _odds in _outcomes.items():
                _p_win = goal_count_outcome_probability(
                    _dist, _family, _label)
                if _p_win is None:
                    notes.append({
                        "market_unmodeled": _name,
                        "outcome": _label,
                        "reason": "no proven settlement shape for "
                                  "this exact-count outcome"})
                    continue
                _identity = {
                    "market_name": _name,
                    "specifier": _row.get("specifier") or "",
                    "outcome": _label,
                    "family": _family,
                    "register_stage": _cls["stage"],
                    "count_scope": ("%s_%s" % _scope
                                    if _scope else None),
                    "pricing_basis": (
                        "half tensor marginal at first-half share"
                        if _scope and _scope[0] != "ft"
                        else "score grid marginal"),
                }
                if _is_under_direction is not None and \
                        _is_under_direction(_name, _label, _family):
                    ens.append(dict(
                        _identity,
                        story=_count_stories[_family], market=_name,
                        line=_label, direction="under",
                        eligible=False,
                        reason="Under-direction - banned by rule 17",
                        p_stats=round(_p_win, 4)))
                    continue
                _fair = _fair_map.get(_label)
                _shadow = _cls["stage"] == "shadow"
                legs.append(_mk_leg(
                    _count_stories[_family], _name, _label, _odds,
                    _p_win, 0.0,
                    _fair[0] if _fair else _p_win,
                    dict(_identity,
                         eligible=not _shadow,
                         shadow=_shadow,
                         shadow_reason=(_cls["reason"]
                                        if _shadow else None),
                         p_fair_method=(
                             _fair[1] if _fair else
                             "model-only (no complete book "
                             "partition to de-vig)"))))
    # TO_QUALIFY: cup-tie / aggregate concept — built from the 1X2 /
    # aggregate position (P(qualify) = P(win) + 0.5 * P(draw), the
    # engine's single-leg formula) and LABELLED as such
    # ("cup_tie_derived"). Two-legged ties are skipped, mirroring the
    # engine guard (analyse_batch4.py: the DBU Pokalen QF is two-legged).
    if idx.get("to_qualify"):
        tq = idx["to_qualify"]
        _two_legged = "DBU Pokalen" in (event.get("league") or "")
        if _two_legged:
            notes.append({"market_skipped": "To Qualify",
                          "reason": "two-legged tie — single-leg "
                                    "qualification formula does not apply"})
        elif "Home" in tq and "Away" in tq:
            _fair_h, _fm_h = _pair_fair(tq, "Home", devig_hook,
                                        devig_method, family="to_qualify")
            _fair_a, _fm_a = _pair_fair(tq, "Away", devig_hook,
                                        devig_method, family="to_qualify")
            for _side, _q, _o, _fair in (
                    ("home", ph + 0.5 * pd_, tq["Home"], _fair_h),
                    ("away", pa + 0.5 * pd_, tq["Away"], _fair_a)):
                legs.append(_mk_leg(
                    "TO_QUALIFY", "To Qualify", None, _o, _q, 0.0,
                    _fair if _fair is not None else _q,
                    {"team": _side, "outcome":
                     "Home" if _side == "home" else "Away",
                     "p_win": _q, "p_draw": pd_,
                     "cup_tie_derived": True,
                     "derivation": "single-leg cup tie: P(qualify) = "
                                   "P(win) + 0.5*P(draw) from the 1X2 / "
                                   "aggregate position (no separate "
                                   "aggregate data)",
                     "p_fair_method": "pair-devig (Home/Away)"
                     if _fair is not None else "model-only"}))
    # RESULT_TOTALS, AND-combos: "1X2 & Over/Under" — exact grid joint
    # P(side AND Over line), fair price de-vigged over the 6 outcomes of
    # that line's market. Over-side only (Under-side Yes is
    # Under-direction, rule 17 — recorded, never a leg).
    if idx.get("rtg"):
        rt = idx["rtg"]
        for _line in (0.5, 1.5, 2.5, 3.5, 4.5):
            _keys6 = (["%s & Over %s" % (t, _line) for t in
                       ("Home", "Draw", "Away")]
                      + ["%s & Under %s" % (t, _line) for t in
                         ("Home", "Draw", "Away")])
            if not all(k in rt for k in _keys6):
                continue
            _fair6 = devig_market([rt[k] for k in _keys6], "multi",
                                  devig_hook, devig_method,
                                  family="result_and_totals")
            for _side, _pwin in (("Home", ph), ("Away", pa)):
                _k = "%s & Over %s" % (_side, _line)
                _p_joint = _grid_joint(grid, _side, _line, over=True)
                legs.append(_mk_leg(
                    "RESULT_TOTALS", "1X2 & Over/Under", _line, rt[_k],
                    _p_joint, 0.0,
                    _fair6[_keys6.index(_k)] if _fair6 else _p_joint,
                    {"outcome": _k, "team": _side.lower(),
                     "p_fair_method": "six-outcome-devig"
                     if _fair6 else "model-only"}))
            for _side in ("Home", "Draw", "Away"):
                _ku = "%s & Under %s" % (_side, _line)
                ens.append({"story": "RESULT_TOTALS",
                            "market": "1X2 & Over/Under", "line": _line,
                            "direction": "under", "eligible": False,
                            "reason": "Under-direction - banned by rule 17",
                            "outcome": _ku})
    # RESULT_TOTALS, OR-combos: "Home/Away/Draw Team Or Over X.5"
    # (Yes/No) — P(side OR Over line) = P(side) + P(line) - P(joint),
    # all three terms from the same grid. The line is parsed from the
    # market DESC (mirror of the engine's parse). Under-side Yes is
    # Under-direction (rule 17) — recorded, never a leg.
    for _om in idx.get("or_markets") or []:
        import re as _re
        _mm = _re.search(r"(Over|Under)\s+(\d+(?:\.\d+)?)",
                         str(_om.get("desc") or ""))
        if not _mm:
            continue
        _over = _mm.group(1) == "Over"
        _line = float(_mm.group(2))
        _name = _om.get("name") or ""
        if _name.startswith("Home"):
            _side, _p_side = "Home", ph
        elif _name.startswith("Away"):
            _side, _p_side = "Away", pa
        elif _name.startswith("Draw"):
            _side, _p_side = "Draw", pd_
        else:
            continue
        _outs = _om.get("outcomes") or {}
        if "Yes" not in _outs or "No" not in _outs:
            continue
        if not _over:
            ens.append({"story": "RESULT_TOTALS", "market": _name,
                        "line": _line, "direction": "under",
                        "eligible": False,
                        "reason": "Under-direction - banned by rule 17",
                        "outcome": "Yes"})
            continue
        _p_line = price_total_over_under(grid, _line, "over")[0]
        _p_joint = _grid_joint(grid, _side, _line, over=True)
        _p_yes = _p_side + _p_line - _p_joint
        _fair_or, _fm_or = _pair_fair(_outs, "Yes", devig_hook,
                                      devig_method, family="rtg")
        legs.append(_mk_leg(
            "RESULT_TOTALS", _name, _line, _outs["Yes"], _p_yes, 0.0,
            _fair_or if _fair_or is not None else _p_yes,
            {"outcome": "Yes", "team": _side.lower(), "or_market": True,
             "p_fair_method": "pair-devig (Yes/No)"
             if _fair_or is not None else "model-only"}))
    # 2ND HALF DOUBLE CHANCE: second-half DC unions from the half tensor.
    if idx.get("h2dc"):
        d = idx["h2dc"]
        _h2_p = {"Home or Draw": (half_probs["p_h2_home"]
                                  + half_probs["p_h2_draw"]),
                 "Home or Away": 1.0 - half_probs["p_h2_draw"],
                 "Draw or Away": (half_probs["p_h2_draw"]
                                  + half_probs["p_h2_away"])}
        _h2_fair = _dc_fair(d)
        for _label, _p_union in _h2_p.items():
            _o = d.get(_label)
            if _o is None:
                continue
            legs.append(_mk_leg(
                "H2_DOUBLE_CHANCE", "2nd Half - Double Chance", None, _o,
                _p_union, 0.0,
                _h2_fair[_label] if _h2_fair else _p_union,
                {"outcome": _label, "p_win": _p_union,
                 "p_draw": half_probs["p_h2_draw"],
                 "p_fair_method": "dc-overlap-devig (2*q/sum(q))"
                 if _h2_fair else "model-only (H2DC odds incomplete)"}))
    # --- F-327 expanded arms ---------------------------------------
    # HANDICAP 3-WAY: "Handicap X:Y" virtual-score markets, priced
    # from the grid margin. Home (0:1) wins iff home margin >= 2;
    # Draw (0:1) is margin exactly 1 (recorded, not a leg -- it is
    # an exact-margin outcome, shadow via register).
    for _h3 in idx.get("ah_euro") or []:
        import re as _re3
        _m3 = _re3.search(r"(\d+)\s*:\s*(\d+)", str(_h3.get("desc") or ""))
        if not _m3:
            continue
        _hx, _ax = int(_m3.group(1)), int(_m3.group(2))
        _outs3 = _h3.get("outcomes") or {}
        _keys3 = ["Home (%d:%d)" % (_hx, _ax), "Draw (%d:%d)" % (_hx, _ax),
                  "Away (%d:%d)" % (_hx, _ax)]
        if not all(k in _outs3 for k in _keys3):
            continue
        _fair3 = devig_market([_outs3[k] for k in _keys3], "three_way",
                              devig_hook, devig_method,
                              family="handicap_3way")
        _p_h3 = sum(grid[h][a] for h in range(len(grid))
                    for a in range(len(grid[h])) if h + _hx > a + _ax)
        _p_a3 = sum(grid[h][a] for h in range(len(grid))
                    for a in range(len(grid[h])) if h + _hx < a + _ax)
        for _side3, _p3, _k3 in (("home", _p_h3, _keys3[0]),
                                 ("away", _p_a3, _keys3[2])):
            legs.append(_mk_leg(
                "RESULT_HANDICAP", "Handicap", None, _outs3[_k3], _p3,
                0.0, _fair3[_keys3.index(_k3)] if _fair3 else _p3,
                {"team": _side3, "outcome": _k3,
                 "outcome_label": _k3,
                 "specifier": "hcp=%d:%d" % (_hx, _ax),
                 "p_fair_method": "three-way-devig"
                 if _fair3 else "model-only"}))
        # Draw (x:y) is a payable exact-margin outcome, priced for the
        # record. It is not a leg: the story expresses margin through
        # the Home and Away sides, and an exact-margin pick would be a
        # different claim. Recording it keeps the outcome evaluated
        # instead of unmodeled.
        ens.append({
            "story": "RESULT_HANDICAP", "market": "Handicap",
            "market_name": "Handicap", "line": None,
            "direction": "exact-margin", "eligible": False,
            "reason": "exact-margin Draw outcome - evaluated, "
                      "not a story leg",
            "outcome": _keys3[1],
            "specifier": "hcp=%d:%d" % (_hx, _ax),
            "p_stats": round(max(0.0, 1.0 - _p_h3 - _p_a3), 4)})
    # CLEAN SHEET: grid-priced P(opponent scores 0), selectable.
    # Register stage is selectable and Peter turned the family on
    # 16 Dec 2026; the old shadow/eligible=False stamp contradicted
    # both and the leg could never ship.
    for _side_cs, _outs_cs in (idx.get("clean_sheet") or {}).items():
        if "Yes" not in _outs_cs or "No" not in _outs_cs:
            continue
        _p_cs = (sum(grid[h][0] for h in range(len(grid)))
                 if _side_cs == "home"
                 else sum(grid[0][a] for a in range(len(grid[0]))))
        _fair_cs, _fm_cs = _pair_fair(_outs_cs, "Yes", devig_hook,
                                      devig_method, family="clean_sheet")
        _leg_cs = _mk_leg("CLEAN_SHEET", "Clean Sheet", None,
                          _outs_cs["Yes"], _p_cs, 0.0,
                          _fair_cs if _fair_cs is not None else _p_cs,
                          {"team": _side_cs, "outcome": "Yes",
                           "p_fair_method": "pair-devig (Yes/No)"
                           if _fair_cs is not None else "model-only"})
        legs.append(_leg_cs)
        ens.append({"story": "CLEAN_SHEET", "market": "Clean Sheet",
                    "team": _side_cs, "outcome": "No",
                    "line": None, "direction": "no", "eligible": False,
                    "reason": "No-direction - never selected",
                    "p_stats": round(1 - _p_cs, 4)})
    # WIN TO NIL: grid-priced P(win and opponent scores 0), selectable
    # (register stage selectable, Peter on 16 Dec 2026). Yes only;
    # No is recorded banned-direction, never ships.
    for _side_wtn, _outs_wtn in (idx.get("win_to_nil") or {}).items():
        if "Yes" not in _outs_wtn or "No" not in _outs_wtn:
            continue
        _p_wtn = (sum(grid[h][0] for h in range(1, len(grid)))
                  if _side_wtn == "home"
                  else sum(grid[0][a] for a in range(1, len(grid[0]))))
        _fair_wtn, _fm_wtn = _pair_fair(
            _outs_wtn, "Yes", devig_hook, devig_method,
            family="win_to_nil")
        legs.append(_mk_leg(
            "WIN_TO_NIL", "Win To Nil", None, _outs_wtn["Yes"],
            _p_wtn, 0.0,
            _fair_wtn if _fair_wtn is not None else _p_wtn,
            {"team": _side_wtn, "outcome": "Yes",
             "p_fair_method": "pair-devig (Yes/No)"
             if _fair_wtn is not None else "model-only"}))
        ens.append({"story": "WIN_TO_NIL", "market": "Win To Nil",
                    "team": _side_wtn, "outcome": "No",
                    "line": None, "direction": "no", "eligible": False,
                    "reason": "No-direction - never selected",
                    "p_stats": round(1 - _p_wtn, 4)})
    # DRAW OR BTTS: P(draw OR both score) from the grid union.
    if idx.get("draw_or_btts"):
        _dob = idx["draw_or_btts"]
        if "Yes" in _dob and "No" in _dob:
            _p_dob = sum(grid[h][a] for h in range(len(grid))
                         for a in range(len(grid[h]))
                         if h == a or (h >= 1 and a >= 1))
            _fair_dob, _fm_dob = _pair_fair(
                _dob, "Yes", devig_hook, devig_method,
                family="draw_or_btts")
            legs.append(_mk_leg(
                "DRAW_OR_BTTS", "Draw or BTTS", None, _dob["Yes"],
                _p_dob, 0.0,
                _fair_dob if _fair_dob is not None else _p_dob,
                {"outcome": "Yes",
                 "p_fair_method": "pair-devig (Yes/No)"
                 if _fair_dob is not None else "model-only"}))
            # No side recorded banned, like GG-No: never ships, and
            # when it is the stronger expression the story pivots.
            ens.append({"story": "DRAW_OR_BTTS",
                        "market": "Draw or BTTS", "line": None,
                        "direction": "no", "eligible": False,
                        "reason": "No-direction - banned like GG-No "
                                  "(Peter, 16 Dec 2026)",
                        "p_stats": round(1 - _p_dob, 4)})
    # ASIAN TOTALS: Over lines only, push-adjusted from the grid (whole
    # and quarter lines carry push mass). Rides the GOALS story (same
    # goals-count reasoning); family asian_totals. Under lines are
    # recorded banned and pivot like Under, never selected.
    if idx.get("asian_total"):
        _at_lines = {}
        for _label, _o in idx["asian_total"].items():
            _line = _parse_line_from_label(_label)
            if _line is None:
                continue
            _side = ("over" if _label.strip().lower().startswith("over")
                     else "under"
                     if _label.strip().lower().startswith("under")
                     else None)
            if _side:
                _at_lines.setdefault(_line, {})[_side] = _o
        _at_over = sorted(l for l, s in _at_lines.items()
                          if "over" in s and "under" in s)
        _at_dist = max([l for l in _at_over if l < mu_total],
                       default=min(_at_over) if _at_over else None)
        for _line in _at_over:
            _sides = _at_lines[_line]
            _p_win, _p_push = price_total_over_under(grid, _line, "over")
            _fair_at, _fm_at = _pair_fair(
                {"Over %g" % _line: _sides["over"],
                 "Under %g" % _line: _sides["under"]},
                "Over %g" % _line, devig_hook, devig_method,
                family="asian_totals")
            _leg_at = _mk_leg(
                "GOALS", "Asian Total", _line, _sides["over"],
                _p_win, _p_push,
                _fair_at if _fair_at is not None else _p_win,
                {"outcome": "Over %g" % _line,
                 "p_fair_method": "pair-devig (Over/Under)"
                 if _fair_at is not None else "model-only"})
            _leg_at["line_distance"] = _at_dist
            legs.append(_leg_at)
            _p_win_u, _p_push_u = price_total_over_under(
                grid, _line, "under")
            ens.append({"story": "GOALS", "market": "Asian Total",
                        "line": _line, "direction": "under",
                        "eligible": False,
                        "reason": "Under-direction - banned by rule 17",
                        "p_stats": round(
                            _p_win_u / max(1 - _p_push_u, 1e-9), 4)})
    # Excluded Goals variants price in the exact-count arms above,
    # with every other Goal Bounds, Exact Goals and Odd/Even scope.
    # DOUBLE CHANCE & TOTAL: DC union AND Over line, grid joint.
    if idx.get("dc_total"):
        _dct = idx["dc_total"]
        for _line in (0.5, 1.5, 2.5, 3.5, 4.5):
            _keys_dct = (["%s & Over %s" % (t, _line) for t in
                          ("Home/Draw", "Home/Away", "Draw/Away")]
                         + ["%s & Under %s" % (t, _line) for t in
                            ("Home/Draw", "Home/Away", "Draw/Away")])
            if not all(k in _dct for k in _keys_dct):
                continue
            _fair_dct = devig_market([_dct[k] for k in _keys_dct],
                                     "multi", devig_hook, devig_method,
                                     family="result_and_totals")
            _dc_test = {"Home/Draw": lambda h, a: h >= a,
                        "Home/Away": lambda h, a: h != a,
                        "Draw/Away": lambda h, a: a >= h}
            for _lbl_dct, _test in _dc_test.items():
                _k_dct = "%s & Over %s" % (_lbl_dct, _line)
                _p_dct = sum(grid[h][a] for h in range(len(grid))
                             for a in range(len(grid[h]))
                             if _test(h, a) and h + a > _line)
                legs.append(_mk_leg(
                    "RESULT_TOTALS", "Double Chance & Total", _line,
                    _dct[_k_dct], _p_dct, 0.0,
                    min(0.999, 2.0 * _fair_dct[_keys_dct.index(_k_dct)])
                    if _fair_dct else _p_dct,
                    {"outcome": _k_dct,
                     "p_fair_method": "overlap-aware-devig factor 2"
                     if _fair_dct else "model-only"}))
    # --- All-markets pricing arms C (24 Dec 2026) --------------------
    # Selectable variants with no story arm before this change. Every
    # probability is an exact cell sum of the same full-time grid or
    # the same half tensor half_probs came from, so no new model and
    # no invented probability enters. Half markets settle on that
    # half's scoreline. Asian integer lines push and quarter lines
    # split through price_ah / price_team_total. Three-way handicap
    # adds the virtual score, Draw payable and recorded. GG-No and
    # Under outcomes are recorded banned, never legs. Both Halves
    # Over stays evaluated only: the batch engine prices it
    # in_set=False and the register keeps both-halves measured-rate
    # only (D-18), so a tensor price must not promote it to a leg.
    _variants = idx.get("variant_markets") or []
    if _variants:
        _tensor = tensor if tensor is not None else \
            _selector_grid.half_tensor(
                grid, h1_share if h1_share is not None else H1_SHARE)
        _n = len(grid)
        _half_grid = {}
        for _half in ("h1", "h2"):
            _hg = [[0.0] * _n for _ in range(_n)]
            for (_h1, _a1, _h2, _a2), _p in _tensor.items():
                if _half == "h1":
                    _hg[_h1][_a1] += _p
                else:
                    _hg[_h2][_a2] += _p
            _half_grid[_half] = _hg

        def _tensor_p(test):
            return sum(_p for cell, _p in _tensor.items()
                       if test(*cell))

        def _grid_p(test):
            return sum(grid[h][a] for h in range(_n)
                       for a in range(_n) if test(h, a))

        def _fair(outcomes, outcome, family):
            labels = list(outcomes)
            if len(labels) < 2 or outcome not in outcomes:
                return None, None
            fair = devig_market(
                [outcomes[k] for k in labels],
                "two_way" if len(labels) == 2 else "multi",
                devig_hook, devig_method, family=family)
            if not fair:
                return None, None
            return fair[labels.index(outcome)], (
                "pair-devig (%s)" % family if len(labels) == 2
                else "partition-devig (%s)" % family)

        def _vleg(story, mk, outcome, p_win, p_push=0.0, line=None,
                  family=None, extra=None):
            outcomes = mk["outcomes"]
            if outcome not in outcomes:
                return None
            p_fair, method = _fair(outcomes, outcome,
                                   family or story.lower())
            leg = _mk_leg(story, mk["name"], line, outcomes[outcome],
                          p_win, p_push,
                          p_fair if p_fair is not None else p_win,
                          {"outcome": outcome,
                           "market_name": mk["name"],
                           "specifier": mk.get("specifier") or "",
                           "source_market": mk["name"],
                           "source_market_id": mk.get("id"),
                           "pricing_basis": "half-tensor/grid exact "
                                            "cell sum (arms C)",
                           # Exact register family: a half Asian
                           # handicap and a half three-way handicap
                           # share one market name and one story, so
                           # the specifier shape must carry the
                           # family or grading routes by story alone.
                           "family": family or story.lower(),
                           "p_fair_method": method or "model-only"})
            if extra:
                leg.update(extra)
            legs.append(leg)
            return leg

        def _vens(story, mk, outcome, p_stats, reason,
                  direction="no"):
            if outcome not in mk["outcomes"]:
                return
            ens.append({
                "story": story, "market": mk["name"],
                "market_name": mk["name"], "line": None,
                "direction": direction, "eligible": False,
                "reason": reason, "outcome": outcome,
                "specifier": mk.get("specifier") or "",
                "p_stats": (round(p_stats, 4)
                            if isinstance(p_stats, (int, float))
                            else None)})

        # Half team-total distance lines need every offered line of
        # the same market name before any leg is built.
        _tt_offered = {}
        for _mk in _variants:
            if _mk["name"] in ("1st Half - Home O/U",
                               "1st Half - Away O/U",
                               "2nd Half - Home Team Total",
                               "2nd Half - Away Team Total"):
                for _label in _mk["outcomes"]:
                    if _label.strip().lower().startswith("over"):
                        _ln = _parse_line_from_label(_label)
                        if _ln is not None:
                            _tt_offered.setdefault(
                                _mk["name"], set()).add(_ln)

        for _mk in _variants:
            _name = _mk["name"]
            _outs = _mk["outcomes"]
            _spec = _mk.get("specifier") or ""
            _half = ("h1" if _name.startswith(("1st Half", "HT "))
                     else "h2" if _name.startswith("2nd Half")
                     else None)
            _hg = _half_grid.get(_half) if _half else None
            if _name in ("1st Half - Handicap", "2nd Half - Handicap",
                         "1st Half - Handicap X:Y",
                         "2nd Half - Handicap X:Y") and _hg:
                if ":" in _spec:
                    import re as _re_c
                    _m3 = _re_c.search(r"(\d+)\s*:\s*(\d+)", _spec)
                    if not _m3:
                        continue
                    _hx, _ax = int(_m3.group(1)), int(_m3.group(2))
                    _probs = {}
                    for _side, _test in (
                            ("Home", lambda h, a: h + _hx > a + _ax),
                            ("Draw", lambda h, a: h + _hx == a + _ax),
                            ("Away", lambda h, a: h + _hx < a + _ax)):
                        _probs[_side] = sum(
                            _hg[h][a] for h in range(_n)
                            for a in range(_n) if _test(h, a))
                    for _side in ("Home", "Away"):
                        _vleg("RESULT_HANDICAP", _mk,
                              "%s (%d:%d)" % (_side, _hx, _ax),
                              _probs[_side],
                              family="handicap_3way",
                              extra={"team": _side.lower()})
                    _vens("RESULT_HANDICAP", _mk,
                          "Draw (%d:%d)" % (_hx, _ax), _probs["Draw"],
                          "exact-margin Draw outcome - evaluated, "
                          "not a story leg", direction="exact-margin")
                else:
                    for _label in _outs:
                        _side = ("home" if _label.startswith("Home")
                                 else "away"
                                 if _label.startswith("Away") else None)
                        _line = _parse_line_from_label(_label)
                        if _side is None or _line is None:
                            continue
                        _p_win, _p_push = price_ah(_hg, _line, _side)
                        _vleg("RESULT_HANDICAP", _mk, _label, _p_win,
                              _p_push,
                              line=_line if _side == "home" else -_line,
                              family="asian_handicap",
                              extra={"team": _side,
                                     "outcome_label": _label})
            elif _name in _tt_offered and _hg:
                _side = "home" if "Home" in _name else "away"
                _mu_team = sum(
                    (h if _side == "home" else a) * _hg[h][a]
                    for h in range(_n) for a in range(_n))
                _offered = sorted(_tt_offered[_name])
                _dist = max([l for l in _offered if l < _mu_team],
                            default=min(_offered) if _offered else None)
                for _label in _outs:
                    _line = _parse_line_from_label(_label)
                    if _line is None:
                        continue
                    if _label.strip().lower().startswith("over"):
                        _p_win, _p_push = price_team_total(
                            _hg, _line, _side, "over")
                        _leg = _vleg("TEAM_GOALS", _mk, _label,
                                     _p_win, _p_push, line=_line,
                                     family="team_totals",
                                     extra={"team": _side})
                        if _leg is not None and _dist is not None:
                            _leg["line_distance"] = _dist
                    elif _label.strip().lower().startswith("under"):
                        _p_u, _push_u = price_team_total(
                            _hg, _line, _side, "under")
                        _vens("TEAM_GOALS", _mk, _label,
                              _p_u / max(1 - _push_u, 1e-9),
                              "Under-direction - banned by rule 17",
                              direction="under")
            elif _name in ("1st Half - GG/NG", "2nd Half - GG/NG") \
                    and _hg:
                _p_yes = sum(_hg[h][a] for h in range(1, _n)
                             for a in range(1, _n))
                _vleg("BTTS", _mk, "Yes", _p_yes, family="btts")
                _vens("BTTS", _mk, "No", 1 - _p_yes,
                      "GG-No - banned by rule 17")
            elif _name == "1st/2nd Half GG/NG":
                _gg = lambda x, y: x >= 1 and y >= 1
                _combo = {
                    "Yes/Yes": _tensor_p(
                        lambda h1, a1, h2, a2: _gg(h1, a1)
                        and _gg(h2, a2)),
                    "Yes/No": _tensor_p(
                        lambda h1, a1, h2, a2: _gg(h1, a1)
                        and not _gg(h2, a2)),
                    "No/Yes": _tensor_p(
                        lambda h1, a1, h2, a2: not _gg(h1, a1)
                        and _gg(h2, a2)),
                    "No/No": _tensor_p(
                        lambda h1, a1, h2, a2: not _gg(h1, a1)
                        and not _gg(h2, a2)),
                }
                for _outcome in ("Yes/Yes", "Yes/No", "No/Yes"):
                    _vleg("BTTS", _mk, _outcome, _combo[_outcome],
                          family="btts")
                _vens("BTTS", _mk, "No/No", _combo["No/No"],
                      "GG-No in both halves - banned by rule 17")
            elif _name == "GG/NG 2+":
                # Both teams score at least twice. Pricing it as plain
                # BTTS was the 2 Dec verifier swap defect.
                _p_yes = _grid_p(lambda h, a: h >= 2 and a >= 2)
                _vleg("BTTS", _mk, "Yes", _p_yes, family="btts")
                _vens("BTTS", _mk, "No", 1 - _p_yes,
                      "GG-No - banned by rule 17")
            elif _name == "No Draw Both Teams To Score Y/N":
                _p_yes = _grid_p(
                    lambda h, a: h >= 1 and a >= 1 and h != a)
                _vleg("BTTS", _mk, "Yes", _p_yes, family="btts")
                _vens("BTTS", _mk, "No", 1 - _p_yes,
                      "GG-No - banned by rule 17")
            elif "Clean Sheet" in _name and "Or Any" not in _name \
                    and _hg:
                _side = "home" if "Home" in _name else "away"
                _p_yes = (sum(_hg[h][0] for h in range(_n))
                          if _side == "home"
                          else sum(_hg[0][a] for a in range(_n)))
                _vleg("CLEAN_SHEET", _mk, "Yes", _p_yes,
                      family="clean_sheet", extra={"team": _side})
                _vens("CLEAN_SHEET", _mk, "No", 1 - _p_yes,
                      "No-direction - never selected")
            elif "Or Any Clean Sheet" in _name:
                _any_cs = lambda h, a: h == 0 or a == 0
                if _name.startswith("Home"):
                    _side, _test = "home", (
                        lambda h, a: h > a or _any_cs(h, a))
                elif _name.startswith("Away"):
                    _side, _test = "away", (
                        lambda h, a: a > h or _any_cs(h, a))
                else:
                    _side, _test = "draw", (
                        lambda h, a: h == a or _any_cs(h, a))
                _p_yes = _grid_p(_test)
                _vleg("CLEAN_SHEET", _mk, "Yes", _p_yes,
                      family="clean_sheet", extra={"team": _side})
                _vens("CLEAN_SHEET", _mk, "No", 1 - _p_yes,
                      "No-direction - never selected")
            elif "Win to Nil" in _name and _hg:
                _side = "home" if "Home" in _name else "away"
                _p_yes = (sum(_hg[h][0] for h in range(1, _n))
                          if _side == "home"
                          else sum(_hg[0][a] for a in range(1, _n)))
                _vleg("WIN_TO_NIL", _mk, "Yes", _p_yes,
                      family="win_to_nil", extra={"team": _side})
                _vens("WIN_TO_NIL", _mk, "No", 1 - _p_yes,
                      "No-direction - never selected")
            elif _name in ("Home To Win Both Halves",
                           "Away To Win Both Halves"):
                _side = "home" if _name.startswith("Home") else "away"
                if _side == "home":
                    _p_yes = _tensor_p(
                        lambda h1, a1, h2, a2: h1 > a1 and h2 > a2)
                else:
                    _p_yes = _tensor_p(
                        lambda h1, a1, h2, a2: a1 > h1 and a2 > h2)
                _vleg("HALVES", _mk, "Yes", _p_yes, family="halves",
                      extra={"team": _side})
                _vens("HALVES", _mk, "No", 1 - _p_yes,
                      "No-direction - evaluated, never selected")
            elif _name in ("Home To Score In Both Halves",
                           "Away To Score In Both Halves"):
                _side = "home" if _name.startswith("Home") else "away"
                if _side == "home":
                    _p_yes = _tensor_p(
                        lambda h1, a1, h2, a2: h1 >= 1 and h2 >= 1)
                else:
                    _p_yes = _tensor_p(
                        lambda h1, a1, h2, a2: a1 >= 1 and a2 >= 1)
                _vleg("HALVES", _mk, "Yes", _p_yes,
                      family="both_halves", extra={"team": _side})
                _vens("HALVES", _mk, "No", 1 - _p_yes,
                      "Under-direction - banned by rule 17")
            elif _name == "GG in Both Halves Yes/No":
                _p_yes = _tensor_p(
                    lambda h1, a1, h2, a2: h1 >= 1 and a1 >= 1
                    and h2 >= 1 and a2 >= 1)
                _vleg("HALVES", _mk, "Yes", _p_yes, family="both_halves")
                _vens("HALVES", _mk, "No", 1 - _p_yes,
                      "GG-No shape - banned by rule 17")
            elif _name.startswith("Both Halves Over"):
                _line = None
                if _spec.startswith("total="):
                    try:
                        _line = float(_spec.split("=", 1)[1])
                    except ValueError:
                        _line = None
                if _line is None:
                    _line = _parse_line_from_label(
                        str(_mk.get("desc") or ""))
                if _line is None:
                    continue
                _p_yes = _tensor_p(
                    lambda h1, a1, h2, a2: h1 + a1 > _line
                    and h2 + a2 > _line)
                _vens("HALVES", _mk, "Yes", _p_yes,
                      "evaluated only - both-halves measured-rate "
                      "rule (D-18), batch in_set=False",
                      direction="over")
                _vens("HALVES", _mk, "No", 1 - _p_yes,
                      "Under-direction - banned by rule 17")
    # Lane A exact arms run last: existing exact legs from the
    # legacy arms, lane B count arms and lane C variant arms win,
    # and the exact arm fills only missing halves, result-and-total
    # and combo outcomes. One canonical price per exact identity.
    _add_exact_pricing_arms(event, legs, ens, tensor,
                            devig_hook, devig_method)
    for _leg in legs + ens:
        stamp_exact_identity(_leg)
    return legs, ens, notes

# ---------------------------------------------------------------- pivot + step-down
# Unified pivot (design C3): an Under / BTTS-No story pivots to the AH of
# the side the data backs. BOTH tests must pass: (a) ORACLE's 0.25 cushion
# test -- the backed side's expected goal difference must exceed the
# handicap line by >= 0.25; (b) GOAT AI's raw edge >= +3 (rule 18).
# Count-family Unders do NOT pivot (no AH equivalent) -- they fall through
# to the next story. The pivot names the original Under story/market, is
# flagged pivoted: true, and records the cushion result and the edge
# (validator rules V-P1 / V-P2).
def unified_pivot(central, grid, idx, original_story, original_market):
    """Returns (leg | None, pivot_record). The leg is the highest-
    probability qualifying AH line for the dominant team, else None."""
    gd = central["goal_diff"]
    if abs(gd) < DOMINANT_GD:
        return None, {"cushion_pass": False, "edge_pts": None,
                      "reason": "no dominant team (|GD| %.2f < %.2f)"
                      % (abs(gd), DOMINANT_GD),
                      "original_story": original_story,
                      "original_market": original_market}
    side = "home" if gd > 0 else "away"
    expected_gd = abs(gd)
    best, best_rec = None, None
    for ah in idx["ah_asian"]:
        for label, o in ah["outcomes"].items():
            line = _parse_line_from_label(label)
            if line is None:
                continue
            lbl_side = "home" if "home" in label.lower() else (
                "away" if "away" in label.lower() else None)
            if lbl_side != side:
                continue
            # Cushion test: expected GD minus the handicap line >= 0.25.
            # The line as listed is the handicap applied to the side
            # (e.g. -0.5); the cushion is expected_gd + line (line < 0).
            cushion = expected_gd + line
            p_win, p_push = price_ah(grid, line, side)
            # The edge test is market-relative: the AH pair's de-vigged
            # fair probability, NOT the model probability (passing p_win
            # as p_fair made raw_edge_pts identically 0 and the pivot
            # could never fire -- fixed 1 Dec 2026).
            p_fair_piv, _fm = _pair_fair(ah["outcomes"], label,
                                         family="ah")
            if p_fair_piv is None:
                p_fair_piv = 1.0 / o if o and o > 1.0 else p_win
            probs = leg_probabilities(p_win, p_push, o, p_fair_piv,
                                      story="RESULT_HANDICAP")
            edge_pts = probs["raw_edge_pts"]
            rec = {"line": line, "odds": o, "cushion": round(cushion, 3),
                   "cushion_pass": cushion >= PIVOT_CUSHION,
                   "edge_pts": round(edge_pts, 2),
                   "edge_pass": edge_pts >= PIVOT_MIN_EDGE_PTS,
                   "p_stats": round(probs["p_stats"], 4)}
            if rec["cushion_pass"] and rec["edge_pass"]:
                if best is None or probs["p_stats"] > best["p_stats"]:
                    # Fix 6 (5 Dec 2026): same home-signed conversion as
                    # the AH builder above — the pivot record (rec) keeps
                    # the side line (the outcome label), the leg carries
                    # hcp=<home-signed line>.
                    hcp_line = line if side == "home" else -line
                    best = _mk_leg("RESULT_HANDICAP", "AH", hcp_line, o,
                                   p_win, p_push, p_win,
                                   {"team": side, "p_win": p_win, "p_draw": 0.0,
                                    "outcome_label": label})
                    best["pivoted"] = True
                    best["pivot_original_story"] = original_story
                    best["pivot_original_market"] = original_market
                    best_rec = rec
    record = {"original_story": original_story,
              "original_market": original_market,
              "dominant_team": side, "expected_gd": round(expected_gd, 2),
              "cushion_pass": bool(best_rec),
              "edge_pts": best_rec["edge_pts"] if best_rec else None,
              "cushion": best_rec["cushion"] if best_rec else None,
              "line": best_rec["line"] if best_rec else None}
    if best is not None:
        best["pivot_record"] = record
    return best, record


# NE31 (2 Dec 2026, Peter: remove ALL odds bounds + the 65% bar): the
# low_variance_step_down() function lived here — it moved the
# distance-chosen line down one rung to fit the rule-19 odds ceiling
# (1.55) / 65% bar. Both bounds are gone, so the function is DELETED
# ENTIRELY and its caller (below) keeps the distance-chosen leg as-is.


def _line_rules_selectable(leg, legs):
    """Selection guard for lined legs (B15 fix, 2 Dec 2026): a leg is
    selectable only if it satisfies BOTH validator line rules.
    V-L1 -- its selected line sits at most one rung below its distance
    line (the central estimate), rung-counted on the offered lines
    exactly as the validator counts them, with the same numeric
    fallback. V-L2 -- whenever the selected line differs from the
    distance line, a step_down_reason is recorded. In practice a lined
    leg is selectable only as the distance leg itself (line == distance
    line); a plain leg one or more rungs below (or above) the distance
    line is never selectable, however high its combined score -- the
    count model's Edge component prices far-below lines as near-certain
    (p_stats capped at 0.9 vs a market p_fair near 0.6), so without this
    guard a trivially low line wins on Edge alone (2 Dec dry run:
    22 V-L1 + 2 V-L2 failures, 20 of them SHOTS, 2 GOALS Over 0.5
    @ 1.03). (NE31: the old "or as the distance leg's one-rung
    step-down copy" alternative is gone with low_variance_step_down.)
    Line-less legs and legs with no distance line always pass (the
    validator skips them too). Legs that fail here are excluded from
    selection in Step 8; the story then falls to its distance leg,
    or another story wins on combined score.
    Phase 2 story-first (GOAT_PHASE2_STORY_FIRST, default OFF): when
    the flag is ON this rule does NOT apply to corner legs
    (story == "CORNERS") -- they are always selectable, so they
    compete on the same terms as every other family. The rule still
    applies to every non-corner leg, and to corners when the flag is
    OFF. No bonus is given to corners; only the exclusion is removed."""
    if leg.get("story") == "CORNERS" and (
            os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower()
            in ("1", "true", "yes")):
        return True
    ld = leg.get("line_distance")
    ls = leg.get("line_selected")
    if ld is None or ls is None:
        return True
    if ld != ls and not leg.get("step_down_reason"):
        return False
    if ld == ls:
        return True
    offered = sorted({l.get("line") for l in (legs or [])
                      if l.get("story") == leg.get("story")
                      and l.get("market") == leg.get("market")
                      and isinstance(l.get("line"), (int, float))})
    if offered and ld in offered and ls in offered:
        return offered.index(ls) >= offered.index(ld) - 1
    if isinstance(ld, (int, float)) and isinstance(ls, (int, float)):
        return ls >= ld - 1.0
    return True


def _stamp_phase2_corners_exemption(leg):
    """Record the Phase 2 corners V-L1/V-L2 exemption ON the leg.

    14 Dec 2026 defect: the selector exempted corner legs under
    GOAT_PHASE2_STORY_FIRST but recorded nothing, and the validator
    re-derived the exemption from ambient env at check time -- the
    same board was WARN at closeout (flag in env) and FAIL on a
    post-delivery rerun (flag absent). The exemption is a fact about
    selection time, so stamp it there: phase2_corners_exempt plus a
    step_down_reason naming both lines. The validator honours only
    this recorded stamp, never ambient env. No stamp, no exemption.
    Idempotent; non-corner legs and flag-OFF runs are untouched."""
    if not isinstance(leg, dict) or leg.get("story") != "CORNERS":
        return leg
    if os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower() \
            not in ("1", "true", "yes"):
        return leg
    ld, ls = leg.get("line_distance"), leg.get("line_selected")
    if ld is None or ls is None or ld == ls:
        return leg
    leg["phase2_corners_exempt"] = True
    if not leg.get("step_down_reason"):
        leg["step_down_reason"] = (
            "Phase 2 story-first corners exemption "
            "(GOAT_PHASE2_STORY_FIRST on at selection): selected line "
            "%s vs distance line %s; corners compete on calibrated "
            "edge, V-L1/V-L2 WARN not FAIL" % (ls, ld))
    return leg


# ---------------------------------------------------------------- fallback
# Per-fixture fallback to the v3 frequency pricing (design step 9). One
# malformed fixture never kills the run. The fallback leg is flagged
# fallback: true with the error recorded; if the fallback also fails, the
# fixture is a data-void no-bet under rule 21 (counts toward the max-2 cap).
def v3_frequency_fallback(event, idx, pool, error, priced_ladders=None):
    """Minimal v3-style fallback: the highest margin-removed-implied-
    probability eligible low-variance market in the pool (1X2 favourite
    or the shortest Over line), flagged fallback: true. This is the
    in-module default; the pipeline passes its real v3 pricer via
    ``fallback_fn`` when integrating. G-E5-1 fix (patch P-E5-B1-2): an
    Over-only line with no ladder anchor and no model is UNPRICEABLE
    and is SKIPPED -- the old ``0.5`` fallback invented a probability
    and is removed. ``priced_ladders`` is the ``by_line`` dict from
    price_ladders_for_event()."""
    cands = []
    if pool.get("1x2_fair"):
        o = idx.get("1x2") or {}
        for label, key in (("Home", 0), ("Draw", 1), ("Away", 2)):
            odds = o.get(label)
            if odds:
                cands.append({"market": "1X2", "line": None, "odds": odds,
                              "p_fair": pool["1x2_fair"][key],
                              "p_stats": pool["1x2_fair"][key],
                              "final_p": pool["1x2_fair"][key],
                              "p_win": pool["1x2_fair"][key], "p_push": 0.0,
                              "delta_p": 0.0, "ev": 0.0,
                              "raw_edge_pts": 0.0, "story": "RESULT_HANDICAP",
                              # NE2: the picked side, so outcome_for_leg
                              # can derive "Home"/"Draw"/"Away".
                              "team": label.lower(),
                              "outcome_label": label,
                              "specifier": ""})
    for line, sides in sorted(_ou_lines(idx).items()):
        if "over" not in sides:
            continue
        row = (priced_ladders or {}).get(("Over/Under", line))
        p = _ladder_p_fair_over(line, sides, row, family="totals")
        if p is None:
            # Unpriceable from the market and no model in this fallback:
            # skip the line rather than inventing 0.5 (G-E5-1).
            continue
        cands.append({"market": "Over/Under", "line": line,
                      "odds": sides["over"], "p_fair": p, "p_stats": p,
                      "final_p": p, "p_win": p, "p_push": 0.0,
                      "delta_p": 0.0, "ev": 0.0, "raw_edge_pts": 0.0,
                      "story": "GOALS",
                      "specifier": specifier_for("Over/Under", line)})
    # NE31: the lowvar pool is gone (rule-19 odds ceiling + 65% bar
    # removed). The fallback pick is the best candidate by final
    # probability, at whatever odds.
    pick = max(cands, key=lambda c: c["final_p"], default=None)
    if pick is None:
        return None
    pick = dict(pick)
    pick.update({"eligible": True, "direction": "over", "fallback": True,
                 "fallback_error": str(error), "line_distance": pick.get("line"),
                 "line_selected": pick.get("line"), "step_down_reason": None,
                 "pivoted": False})
    return stamp_exact_identity(pick)


# ---------------------------------------------------------------- selection
def _stamp_preview_status(verdict, enrichment):
    """Stamp preview_status/preview_note on a verdict, every path.

    17 Dec 2026: 83/83 verdicts shipped with no preview_status. The
    stamp lives here, on the wrapper every return path passes, not
    deep in the inner flow early returns skip. An explicit status
    from the preview pass wins; a recorded count or preview rows
    prove a search happened; anything else is not attempted and
    says so. No preview is invented."""
    enr = enrichment if isinstance(enrichment, dict) else {}
    if verdict.get("previews_found") is None:
        n = _num(enr.get("previews_found"))
        verdict["previews_found"] = int(n) if n is not None else len(
            enr.get("previews") or [])
    verdict["preview_status"] = enr.get("preview_status") or (
        "searched" if (verdict.get("previews_found") or 0) > 0
        or verdict.get("preview_titles") or enr.get("previews")
        else "not-attempted")
    if str(verdict["preview_status"]).startswith("not-attempted") \
            or verdict["preview_status"] == "search-error":
        # No search ran (or it errored): None, never 0. Zero would
        # claim a searched absence that never happened.
        verdict["previews_found"] = None
    verdict["preview_note"] = enr.get("preview_note") or (
        None if verdict["preview_status"] == "searched"
        else "Not publicly available")
    return verdict


PRICED_LEGS_PER_FAMILY_CAP = 12
PRICED_LEGS_TOTAL_CAP = 160


def _priced_leg_market_id(leg, market, outcome, specifier, event):
    """Exact offered market id for one priced leg, or None.

    The leg record wins when it carries an id. Otherwise the
    event inventory is matched on market name and outcome,
    with the specifier required to agree when the inventory
    records one. Nothing is guessed from prose and a sibling
    line never supplies the identity."""
    for key in ("market_id", "source_market_id"):
        if leg.get(key) is not None and str(leg[key]).strip():
            return str(leg[key])
    book = leg.get("bookAs") if isinstance(leg.get("bookAs"), dict) \
        else {}
    if book.get("market_id") is not None and \
            str(book["market_id"]).strip():
        return str(book["market_id"])
    markets = ((event or {}).get("odds") or {}).get("markets") or \
        (event or {}).get("markets") or []
    for record in markets:
        if not isinstance(record, dict):
            continue
        if record.get("status") not in (0, None):
            continue
        name = record.get("name") or record.get("desc")
        if str(name or "").strip() != str(market or "").strip():
            continue
        outcomes = record.get("outcomes") or {}
        if outcome not in outcomes:
            continue
        offered_specifier = record.get("specifier")
        if offered_specifier is not None and \
                str(offered_specifier).strip() != \
                str(specifier or "").strip():
            continue
        if record.get("id") is not None:
            return str(record["id"])
    return None


def priced_legs_from_legs(legs, event=None):
    """Structured priced legs per evaluated family.

    Every priced leg the story producer evaluated, in the exact
    identity shape the slip pools read: family, market,
    outcome, specifier, market_id, odds, raw_prob, value_edge
    and in_set where known. Pools stop depending on best_line
    only, and no price is ever parsed from prose. Banned
    directions are recorded nowhere here, because a priced
    record that can only fence a pool is noise. The list is
    capped at twelve legs per family, best value edge first,
    and one hundred and sixty legs in total, so one fixture
    record stays a record and never becomes a second board."""
    by_family = {}
    seen = set()
    for leg in legs or []:
        if not isinstance(leg, dict):
            continue
        odds = _num(leg.get("odds"))
        if odds is None or odds <= 1.0:
            continue
        stamp_exact_identity(leg)
        market = leg.get("market_name") or engine_market_for_leg(leg)
        outcome = leg.get("outcome") or outcome_for_leg(leg)
        if not market or not outcome:
            continue
        if _leg_banned(dict(leg, market=market, outcome=outcome)):
            continue
        specifier = leg.get("specifier")
        specifier = "" if specifier is None else str(specifier)
        family = leg.get("market_family") or leg.get("family") or \
            family_of_market(leg.get("market"), leg.get("story"))
        if not family:
            continue
        market_id = _priced_leg_market_id(
            leg, market, outcome, specifier, event)
        key = (str(family), str(market_id or ""), str(market),
               specifier, str(outcome))
        if key in seen:
            continue
        seen.add(key)
        raw_prob = _num(leg.get("raw_prob"))
        if raw_prob is None:
            chance = _num(leg.get("p_stats"))
            if chance is None:
                chance = _num(leg.get("final_p"))
            raw_prob = round(chance * 100.0, 4) \
                if chance is not None else None
        elif raw_prob <= 1.0:
            raw_prob = round(raw_prob * 100.0, 4)
        value_edge = _num(leg.get("value_edge"))
        if value_edge is None:
            delta = _num(leg.get("delta_p"))
            value_edge = round(delta * 100.0, 4) \
                if delta is not None else None
        implied = _num(leg.get("implied_prob"))
        if implied is None:
            fair = _num(leg.get("p_fair"))
            implied = round(fair * 100.0, 4) \
                if fair is not None else round(100.0 / odds, 4)
        row = {
            "family": str(family),
            "market": str(market),
            "outcome": str(outcome),
            "specifier": specifier,
            "market_id": market_id,
            "odds": odds,
            "raw_prob": raw_prob,
            "value_edge": value_edge,
            "in_set": leg.get("in_set")
            if isinstance(leg.get("in_set"), bool) else None,
            "implied_prob": implied,
            "confidence": raw_prob,
            "ev_value": round(_num(leg.get("ev")) * 100.0, 4)
            if _num(leg.get("ev")) is not None else None,
            "story": leg.get("story"),
        }
        by_family.setdefault(str(family), []).append(row)
    rows = []
    for family in sorted(by_family):
        ranked = sorted(
            by_family[family],
            key=lambda row: (-(row["value_edge"]
                               if row["value_edge"] is not None
                               else -1e9),
                             -(row["raw_prob"] or 0.0),
                             row["market"], row["specifier"],
                             row["outcome"]))
        rows.extend(ranked[:PRICED_LEGS_PER_FAMILY_CAP])
    return rows[:PRICED_LEGS_TOTAL_CAP]


def attach_priced_legs(verdict, event=None):
    """Stamp priced_legs on one story verdict and return it.

    The verdict level list carries its family on every row,
    which is the shape slip_builder reads. When the verdict
    already carries evaluated_families, each family record
    also receives its own priced_legs list beside best_line,
    so family pools read every priced line and not only the
    best line."""
    if not isinstance(verdict, dict):
        return verdict
    legs = list(verdict.get("legs") or [])
    legs.extend(
        row for row in verdict.get("evaluated_not_selected") or []
        if isinstance(row, dict) and _num(row.get("odds")))
    rows = priced_legs_from_legs(legs, event)
    verdict["priced_legs"] = rows
    families = verdict.get("evaluated_families")
    if isinstance(families, dict):
        for family, record in families.items():
            if isinstance(record, dict):
                record["priced_legs"] = [
                    row for row in rows if row["family"] == family]
    return verdict


def _select_fixture_impl(event, fd_row=None, last5=None, enrichment=None,
                   devig_hook=None, devig_method=None, fallback_fn=None,
                   m2=None, mode=None, config=None, config_path=None,
                   env=None, engine_candidates=None,
                   engine_final_pick=None):
    """Run the merged per-fixture flow (design SS5 steps 0-9) for one
    fixture. Returns the story verdict dict. Never raises for a single
    fixture: a selector error falls back to v3 pricing (flagged), and a
    fallback failure becomes a data-void no-bet (rule 21). ``mode`` is
    "live"|"shadow" (explicit wins); None resolves it from config
    (story_params.json, default live after landing -- NE2); any bad
    value fails closed to "shadow" (see resolve_story_mode).
    Amendment A1: the story runs BEFORE the engine's final pick.
    ``engine_candidates`` is the engine's scored candidates (no pick yet
    — see _candidate_market for the accepted shape); the verdict carries
    verdict["story_verdict"] for the engine to fold in. When the final
    pick is already known, pass it as ``engine_final_pick`` and the
    Stage 1 STORY_DISAGREES flag is set on the verdict here."""
    event_id = event.get("eventId")
    if mode is None:
        mode, _mode_problems = resolve_story_mode(
            config=config, config_path=config_path, env=env)
    elif mode not in STORY_MODES:
        mode = "shadow"
    verdict = {"eventId": event_id, "home": event.get("home"),
               "away": event.get("away"), "league": event.get("league"),
               "kickoff_wat": event.get("kickoff_wat"),
               "selector_version": SELECTOR_VERSION,
               "mode": mode, "fallback": False, "thin_data": False,
               "pivoted": False, "no_bet": False, "no_bet_reason_code": None}
    if str(event_id or "").startswith("sr:match:11111111"):
        # Unconditional refusal (2 Jan 2027, R11): the id has
        # no Sportradar record. Priced markets and a bindable
        # stamp on the event are ignored, and no selector
        # analysis runs on a phantom fixture.
        verdict.update({
            "no_bet": True,
            "no_bet_reason_code": "phantom_11111111",
            "no_bet_reason": (
                "No bet (phantom_11111111): placeholder "
                "11111111 eventId with no Sportradar record; "
                "excluded from analysis, never booked."),
            "story": None, "selection": None, "legs": [],
            "evaluated_not_selected": [], "central": None,
            "adjustments": [], "story_scores": {},
            "arbitration_order": [], "runner_up": None,
            "placeholder_id": True,
            "placeholder_markets_bind": False})
        verdict["market_coverage"] = market_coverage_counts(
            event, [], [])
        attach_priced_legs(verdict, event)
        verdict["odds_check"] = verify_story_odds(event, verdict)
        verdict["story_verdict"] = emit_story_verdict(
            verdict, engine_candidates, engine_final_pick)
        stamp_story_flags(verdict)
        return _stamp_preview_status(verdict, enrichment)
    try:
        result = _select_fixture_inner(
            event, verdict, fd_row, last5, enrichment,
            devig_hook, devig_method, m2)
        # §2(g) odds verification + A1 handoff, on every verdict
        # (live, shadow and no-bet alike).
        attach_priced_legs(result, event)
        result["odds_check"] = verify_story_odds(event, result)
        result["story_verdict"] = emit_story_verdict(
            result, engine_candidates, engine_final_pick)
        stamp_story_flags(result)
        if engine_final_pick is not None:
            flag_story_disagreement(result, engine_final_pick)
            stamp_story_flags(result)
        try:
            import aimode_gapfill as _gapfill
            _gapfill.stamp_verdict(result, event)
        except Exception:
            pass  # stamp is evidence, never a selection input
        return _stamp_preview_status(result, enrichment)
    except Exception as exc:  # step 9 -- fallback, never kill the run
        verdict["fallback"] = True
        verdict["fallback_error"] = "%s: %s" % (type(exc).__name__, exc)
        try:
            idx = index_inventory(event)
            priced_ladders, _refused, _groups = price_ladders_for_event(event)
            pool = pool_price(idx, build_features(event, fd_row, last5,
                                                  enrichment),
                              devig_hook=devig_hook,
                              devig_method=devig_method)
            fb = (fallback_fn or v3_frequency_fallback)(
                event, idx, pool, exc, priced_ladders=priced_ladders)
            if fb is None:
                raise ValueError("fallback produced no leg")
            fb["score"] = combined_score(fb, build_features(
                event, fd_row, last5, enrichment))
            _stamp_phase2_corners_exemption(fb)
            _stamp_corners_verdict(
                verdict, build_features(event, fd_row, last5, enrichment))
            verdict["market_coverage"] = market_coverage_counts(
                event, [fb], [])
            verdict.update({"story": fb["story"], "selection": fb,
                            "legs": [fb], "evaluated_not_selected": [],
                            "central": None, "adjustments": [],
                            "story_scores": {}, "arbitration_order": [],
                            "runner_up": None})
            attach_priced_legs(verdict, event)
            verdict["odds_check"] = verify_story_odds(event, verdict)
            verdict["story_verdict"] = emit_story_verdict(
                verdict, engine_candidates, engine_final_pick)
            if engine_final_pick is not None:
                flag_story_disagreement(verdict, engine_final_pick)
            return _stamp_preview_status(verdict, enrichment)
        except Exception as exc2:
            verdict["no_bet"] = True
            verdict["no_bet_reason_code"] = "data_void"
            verdict["fallback_error"] = (
                "%s; fallback also failed: %s: %s"
                % (verdict.get("fallback_error"), type(exc2).__name__, exc2))
            verdict["market_coverage"] = market_coverage_counts(
                event, [], [])
            verdict.update({"story": None, "selection": None, "legs": [],
                            "evaluated_not_selected": [],
                            "central": None, "adjustments": [],
                            "story_scores": {}, "arbitration_order": [],
                            "runner_up": None})
            try:
                _stamp_corners_verdict(
                    verdict,
                    build_features(event, fd_row, last5, enrichment))
            except Exception:
                verdict["corners_sample"] = {"home": 0, "away": 0}
                verdict["corners_thin"] = False
                verdict["corners_partial"] = False
                verdict["corners_gap"] = (
                    "corners rates not publicly available for "
                    "home and away teams")
                verdict["corners_mu_source"] = None
                verdict["corners_rates_verified"] = False
            attach_priced_legs(verdict, event)
            verdict["odds_check"] = verify_story_odds(event, verdict)
            verdict["story_verdict"] = emit_story_verdict(
                verdict, engine_candidates, engine_final_pick)
            if engine_final_pick is not None:
                flag_story_disagreement(verdict, engine_final_pick)
            return _stamp_preview_status(verdict, enrichment)


def _stamp_corners_verdict(verdict, feats):
    counts = ((feats.get("counts") or {}).get("corners") or {})
    if counts.get("home") is not None and counts.get("away") is not None:
        verdict["mu_corners"] = round(
            float(counts["home"]) + float(counts["away"]), 3)
        verdict["mu_corners_home"] = round(float(counts["home"]), 3)
        verdict["mu_corners_away"] = round(float(counts["away"]), 3)
    verdict["corners_mu_source"] = feats.get("corners_mu_source") or (
        counts.get("src_home")
        if counts.get("src_home") != "league-mean" else None)
    verdict["corners_rates_verified"] = bool(
        feats.get("corners_rates_verified"))
    verdict["corners_sample"] = feats.get("corners_sample")
    verdict["corners_thin"] = bool(feats.get("corners_thin"))
    verdict["corners_partial"] = bool(feats.get("corners_partial"))
    verdict["corners_gap"] = feats.get("corners_gap")
    return verdict


def _select_fixture_inner(event, verdict, fd_row, last5, enrichment,
                          devig_hook, devig_method, m2):
    feats = build_features(event, fd_row, last5, enrichment)
    verdict["thin_data"] = feats["thin_data"]
    verdict["thin_reasons"] = feats["thin_reasons"]
    verdict["fallbacks"] = feats["fallbacks"]
    # Reader markers (endpoint caller design step 3): this selector
    # path is the reader, so it writes endpoint_family_reads for
    # the families it actually read, context identity cross-checks
    # and extracted decision votes alike, before any early return.
    # Copied context without a marker never counts as consumed.
    # The votes extracted here are the votes applied to legs below,
    # so the read claim and the contribution record cannot drift.
    _endpoint_votes = []
    try:
        import decision_sources as _reader_sources
        _endpoint_votes = _reader_sources.stamp_verdict_reads(
            verdict, feats.get("restored_endpoint_context"),
            home=event.get("home"), away=event.get("away"))
    except Exception as _reader_error:
        verdict["endpoint_family_reads"] = []
        verdict["restored_endpoint_context"] = {}
        verdict["endpoint_identity_cross_checks"] = {}
        verdict["endpoint_read_basis"] = {}
        verdict["endpoint_reader_error"] = str(_reader_error)
    idx = index_inventory(event)
    verdict["inventory_markets"] = sum(
        1 for m in (event.get("odds") or {}).get("markets") or []
        if isinstance(m, dict) and m.get("status") in (0, None))
    if not idx["1x2"] and not idx["over_under"]:
        verdict["no_bet"] = True
        verdict["no_bet_reason_code"] = "no_markets"
        verdict.update({"story": None, "selection": None, "legs": [],
                        "evaluated_not_selected": [], "central": None,
                        "adjustments": [], "story_scores": [],
                        "arbitration_order": [], "runner_up": None,
                        "market_coverage": market_coverage_counts(
                            event, [], [])})
        return _stamp_corners_verdict(verdict, feats)

    # Step 1: pool pricing + E5 ladder pricing (patch P-E5-B1-3).
    # Ladders are priced ONCE per fixture at inventory level; the leg
    # builders take p_fair from the ladder rows, never across rungs.
    priced_ladders, ladder_refusals, ladder_groups = price_ladders_for_event(event)
    verdict["ladder_refusals"] = ladder_refusals
    verdict["ladder_groups_priced"] = len(ladder_groups)
    pool = pool_price(idx, feats, devig_hook=devig_hook,
                      devig_method=devig_method)
    verdict["pool"] = {"evidence_ok": pool["evidence_ok"],
                       "n_sources": pool["n_sources"],
                       "1x2_fair": pool["1x2_fair"]}
    # Step 2: features -> lambdas. The odds-implied lambdas are stashed
    # on feats first: stats_lambdas uses them ONLY when every goals
    # rate fell back to the league mean (Option E lambda-level path).
    _odds_lambdas = odds_implied_lambdas(idx, pool)
    if _odds_lambdas is not None:
        feats["odds_implied_lambdas"] = _odds_lambdas
    lh, la = stats_lambdas(feats)
    verdict["lambda_home"] = round(lh, 3)
    verdict["lambda_away"] = round(la, 3)
    verdict["lambda_source"] = feats.get("lambda_source")
    verdict["lambda_fallback"] = bool(feats.get("lambda_fallback"))
    verdict["xg_w_used"] = feats["xg_w_used"]
    verdict["xg_kind"] = feats.get("xg_kind")
    verdict["xg_source"] = feats.get("xg_source")
    verdict["xg_src"] = feats.get("xg_src") or feats.get("xg_source")
    verdict["xg_share"] = feats.get("xg_share", 0.0)
    verdict["xg_w_home"] = feats.get("xg_w_home")
    verdict["xg_w_away"] = feats.get("xg_w_away")
    verdict["xg_pair_complete"] = bool(feats.get("xg_pair_complete"))
    # The numeric pair travels with the stamp. Slip eligibility
    # must not trust pair-complete alone after a pick changes.
    for _key in ("xg_home_pg", "xg_home_conc_pg", "xg_away_pg",
                 "xg_away_conc_pg", "xg_home_sample",
                 "xg_away_sample", "xg_home_source",
                 "xg_away_source"):
        verdict[_key] = feats.get(_key)
    # Step 3: goals grid + half splits.
    rho = (m2 or {}).get("rho", RHO_M0)
    p_infl = (m2 or {}).get("p_infl", 0.0)
    grid, grid_version = dc_grid(lh, la, rho=rho, p_infl=p_infl)
    verdict["grid_version"] = grid_version
    h1_share = H1_SHARE
    h1_share_source = "default"
    fd = feats.get("fd_row") or {}
    if _num(fd.get("h1_share")) is not None:
        h1_share = clip(_num(fd.get("h1_share")), 0.2, 0.7)
        h1_share_source = "football-data"
    elif feats.get("goal_timing", {}).get("h1_share") is not None:
        # Option E: observed half split from goal-timing halves
        # (last-10), the same fixture-level source as the lambda rates.
        h1_share = clip(feats["goal_timing"]["h1_share"], 0.2, 0.7)
        h1_share_source = "goal-timing-halves"
    tensor = half_tensor(grid, h1_share)
    half_probs = half_probs_from_tensor(tensor)
    verdict["h1_share_used"] = h1_share
    verdict["h1_share_source"] = h1_share_source
    verdict["half_probs"] = {k: round(v, 4) for k, v in half_probs.items()}
    # Raw half-level timeline data (Bradford: pass 2 re-derives from this,
    # never from the grid or the verdict fields).
    raw_halves = raw_half_rates_from_timeline(feats.get("half_timeline"))
    verdict["half_timeline"] = feats.get("half_timeline")
    verdict["half_timeline_available"] = raw_halves is not None
    verdict["raw_half_rates"] = raw_halves
    # Step 4: Elo blend (result legs only) + availability (in central).
    grid, elo_w = apply_elo_blend(grid, feats.get("elo_home"),
                                  feats.get("elo_away"),
                                  feats.get("elo_n_home"),
                                  feats.get("elo_n_away"),
                                  w_override=feats.get("elo_w"))
    verdict["elo_w"] = round(elo_w, 4)
    verdict["elo_w_basis"] = feats.get("elo_w_basis")
    verdict["elo_missing_reason"] = feats.get("elo_missing_reason")
    verdict["elo_home"] = feats.get("elo_home")
    verdict["elo_away"] = feats.get("elo_away")
    verdict["elo_rd_home"] = feats.get("elo_rd_home")
    verdict["elo_rd_away"] = feats.get("elo_rd_away")
    verdict["livescore"] = feats.get("livescore")
    verdict["previews_found"] = feats.get("previews_found") or 0
    verdict["preview_titles"] = [
        str(r.get("title")) for r in (feats.get("previews") or [])
        if isinstance(r, dict) and r.get("title")]
    verdict["weather"] = feats.get("weather")
    verdict["referee"] = feats.get("referee")
    verdict["injuries"] = feats.get("injuries")
    if event.get("gapfill_trace"):
        verdict["gapfill_trace"] = event["gapfill_trace"]
    verdict["news_score"] = round(news_score(feats), 4)
    verdict["data_citations"] = data_citations(feats)
    if elo_w:
        tensor = half_tensor(grid, h1_share)
        half_probs = half_probs_from_tensor(tensor)
        verdict["half_probs"] = {k: round(v, 4)
                                 for k, v in half_probs.items()}
    # Step 4b (Slice C, D19/Q8): game-state priors for the HALVES story.
    # The Maia et al. 2023 state effects (chasing +10%/+20%, close-game
    # stoppage uplift, red-card base-rate term) tilt the SECOND half of
    # the tensor; the full-match grid is untouched (D19's scope is the
    # halves story only). Red-card base rates come from the packet when
    # present (feats["red_card_rates"]); otherwise that term is 1.00,
    # flagged. The raw half timeline above stays the independent
    # Bradford check -- untouched.
    # Option E (3 Dec 2026): the tilt is CONDITIONAL now (d19_tilt_gate)
    # -- it fires only where the state inputs exist (fixture-level
    # lambda + observed half-level state data). Where it does not fire
    # the fixture is recorded untilted (halves_state_priors.applied
    # False + d19_tilt_applied False) and the untilted half
    # probabilities stand. Magnitudes are unchanged (game_state_priors
    # caps); only the firing is gated.
    verdict["halves_state_priors"] = None
    verdict["d19_tilt_applied"] = False
    verdict["d19_tilt_gate"] = {"applied": False,
                                "reasons": ["slice-c unavailable"],
                                "state_inputs": feats.get("d19_state_inputs") or [],
                                "lambda_source": feats.get("lambda_source")}
    if _SLICE_C_AVAILABLE:
        _tilt_ok, _tilt_reasons = d19_tilt_gate(feats)
        verdict["d19_tilt_gate"] = {
            "applied": bool(_tilt_ok), "reasons": list(_tilt_reasons),
            "state_inputs": feats.get("d19_state_inputs") or [],
            "lambda_source": feats.get("lambda_source")}
        if _tilt_ok:
            _adj_hp, _gs_info, _tilted_tensor = \
                state_adjusted_half_tensor(
                    tensor, grid, feats.get("red_card_rates"))
            if _adj_hp:
                half_probs = _adj_hp
                if _tilted_tensor:
                    tensor = _tilted_tensor
                verdict["half_probs"] = {k: round(v, 4)
                                         for k, v in half_probs.items()}
            verdict["halves_state_priors"] = _gs_info
            verdict["d19_tilt_applied"] = bool(
                (_gs_info or {}).get("applied"))
        else:
            verdict["halves_state_priors"] = {
                "applied": False,
                "reason": "; ".join(_tilt_reasons),
                "tilt_applied": False,
                "lambda_source": feats.get("lambda_source"),
                "state_inputs": feats.get("d19_state_inputs") or []}
    # Step 6: central estimate + story scores.
    mu_c = None
    central, adjustments = central_estimate(feats, lh, la, mu_c)
    verdict["central"] = {k: round(v, 3) for k, v in central.items()}
    verdict["adjustments"] = adjustments
    verdict["mu_home"] = round(central["mu_home"], 3)
    verdict["mu_away"] = round(central["mu_away"], 3)
    verdict["mu_total"] = round(central["mu_total"], 3)
    verdict["mu_corners"] = round(central["mu_corners"], 3)
    _cmu = feats["counts"]["corners"]
    verdict["mu_corners_home"] = round(_cmu["home"], 3)
    verdict["mu_corners_away"] = round(_cmu["away"], 3)
    verdict["corners_mu_source"] = feats.get("corners_mu_source") or (
        _cmu.get("src_home") if _cmu.get("src_home") != "league-mean"
        else None)
    verdict["corners_rates_verified"] = bool(
        feats.get("corners_rates_verified"))
    verdict["corners_sample"] = feats.get("corners_sample")
    verdict["corners_thin"] = bool(feats.get("corners_thin"))
    verdict["corners_partial"] = bool(feats.get("corners_partial"))
    verdict["corners_gap"] = feats.get("corners_gap")
    verdict["venue_n"] = feats.get("venue_n")
    verdict["venue_n_home"] = feats.get("venue_n_home")
    verdict["venue_n_away"] = feats.get("venue_n_away")
    verdict["venue_n_gismo_home"] = feats.get("venue_n_gismo_home")
    verdict["venue_n_gismo_away"] = feats.get("venue_n_gismo_away")
    verdict["venue_n_shadow"] = feats.get("venue_n_shadow")
    verdict["venue_n_shadow_source"] = feats.get("venue_n_shadow_source")
    verdict["story_thin_shadow"] = feats.get("story_thin_shadow")
    verdict["goal_diff"] = round(central["goal_diff"], 3)
    scores = story_scores(feats, central, grid, half_probs)
    verdict["story_scores"] = {
        s: {k: (round(v, 4) if isinstance(v, float) else v)
            for k, v in val.items()}
        for s, val in scores.items()}
    # Correct-score top cell (signal only, never a selection).
    top_cell, top_prob = None, -1.0
    for h in range(len(grid)):
        for a in range(len(grid[h])):
            if grid[h][a] > top_prob:
                top_cell, top_prob = (h, a), grid[h][a]
    verdict["correct_score_top_cell"] = {"score": "%d-%d" % top_cell,
                                         "p": round(top_prob, 4)}
    # Step 7: build all story legs; arbitration order; pivot; step-down.
    legs, ens, notes = build_legs(event, feats, central, grid, half_probs,
                                  idx, pool, devig_hook, devig_method,
                                  priced_ladders=priced_ladders,
                                  ladder_refusals=ladder_refusals,
                                  half_tensor=tensor, h1_share=h1_share,
                                  tensor=tensor)
    verdict["notes"] = notes
    # Corners market blend is already inside build_legs (P2 cross-market
    # input); record the serial-correlation diagnostics for the count
    # stories so the weekly review can see them.
    verdict["count_serial_rho"] = {
        fam: {"home": round(serial_correlation(
            (feats["counts"][fam.lower()].get("seq_home") or [])), 3),
              "away": round(serial_correlation(
            (feats["counts"][fam.lower()].get("seq_away") or [])), 3)}
        for fam in COUNT_STORIES}
    best_delta = {}
    for leg in legs:
        s = leg["story"]
        best_delta[s] = max(best_delta.get(s, -1e9), leg["delta_p"])
    order = arbitrate(scores, best_delta)
    verdict["arbitration_order"] = order
    # Unified pivot: if the leading story's expression is an Under /
    # BTTS-No (mu_total <= GOALS_LOW_MU, or the top story is an Under
    # story with no Over leg), pivot to AH. Goal-family only.
    pivot_record = None
    # GG-No ban (Peter, 16 Dec 2026 13:24 WAT): when the BTTS story
    # leads and its No side is the stronger expression, the story
    # pick in substance is GG-No, which never ships. Pivot to the
    # best dominant-team market (Asian Handicap when it is that
    # market) and record the GG-No original; with no qualifying
    # landing the BTTS leg is removed and the
    # next story-aligned market competes, reason recorded.
    _btts_no = next((e for e in ens if e.get("story") == "BTTS"
                     and e.get("direction") == "no"), None)
    _btts_yes = next((l for l in legs if l["story"] == "BTTS"), None)
    if (order and order[0] == "BTTS" and _btts_no is not None
            and _btts_yes is not None
            and (_btts_no.get("p_stats") or 0) > (_btts_yes.get("p_stats") or 0)):
        pivot_leg, pivot_record = unified_pivot(
            central, grid, idx, "BTTS", "GG/NG No")
        verdict["pivot_record"] = pivot_record
        ens.extend({**l, "eligible": False,
                    "reason": "priced, then removed by the "
                              "BTTS No-direction pivot"}
                   for l in legs if l["story"] == "BTTS")
        legs = [l for l in legs if l["story"] != "BTTS"]
        if pivot_leg is not None:
            pivot_leg["score"] = combined_score(pivot_leg, feats)
            verdict["pivoted"] = True
            legs = [pivot_leg] + legs
    # Same ban, Draw-or-BTTS (Slice C, 16 Dec 2026): when that story
    # leads and its No side is stronger, the pick in substance is a
    # No-direction BTTS leg, which never ships. Pivot to the dominant
    # team Asian Handicap and record the No original; with no
    # qualifying AH line the Yes leg is removed and the next story
    # competes, reason recorded in the pivot record.
    _dob_no = next((e for e in ens if e.get("story") == "DRAW_OR_BTTS"
                    and e.get("direction") == "no"), None)
    _dob_yes = next((l for l in legs if l["story"] == "DRAW_OR_BTTS"),
                    None)
    if (order and order[0] == "DRAW_OR_BTTS" and _dob_no is not None
            and _dob_yes is not None
            and (_dob_no.get("p_stats") or 0)
            > (_dob_yes.get("p_stats") or 0)):
        pivot_leg, pivot_record = unified_pivot(
            central, grid, idx, "DRAW_OR_BTTS", "Draw Or GG/NG No")
        verdict["pivot_record"] = pivot_record
        ens.extend({**l, "eligible": False,
                    "reason": "priced, then removed by the "
                              "DRAW_OR_BTTS No-direction pivot"}
                   for l in legs if l["story"] == "DRAW_OR_BTTS")
        legs = [l for l in legs if l["story"] != "DRAW_OR_BTTS"]
        if pivot_leg is not None:
            pivot_leg["score"] = combined_score(pivot_leg, feats)
            verdict["pivoted"] = True
            legs = [pivot_leg] + legs
    if central["mu_total"] <= GOALS_LOW_MU and legs:
        # The GOALS story points Under -- pivot, do not emit the Under.
        pivot_leg, pivot_record = unified_pivot(
            central, grid, idx, "GOALS", "Over/Under Under %.1f" % central["mu_total"])
        if pivot_leg is not None:
            pivot_leg["score"] = combined_score(pivot_leg, feats)
            verdict["pivoted"] = True
            verdict["pivot_record"] = pivot_record
            ens.extend({**l, "eligible": False,
                        "reason": "priced, then removed by the "
                                  "GOALS Under-direction pivot"}
                       for l in legs if l["story"] == "GOALS")
            legs = [pivot_leg] + [l for l in legs
                                  if l["story"] != "GOALS"]
    # NE31: the low-variance step-down is REMOVED ENTIRELY (it moved
    # the distance-chosen line down one rung to fit the rule-19 odds
    # ceiling / 65% bar, both gone). The distance-chosen leg is kept
    # as-is, at whatever odds it comes with.
    stepped = list(legs)
    # De-duplicate: the same (story, market, line, odds) leg must not
    # appear twice (found 1 Dec 2026: GOALS Over 1.5 listed twice at
    # mu 2.81). NE31: the step-down copy no longer exists, so this is
    # plain first-wins duplicate protection.
    deduped, seen = [], {}
    for leg in stepped:
        # Outcome and specifier belong in the key: Home (-1.0) and
        # Away (+1.0) share story, market and home-signed line, and
        # at equal odds the old key silently dropped one priced
        # outcome (24 Dec 2026 replay, sr:match:75174784).
        key = (leg["story"], leg.get("market_name") or leg["market"],
               leg.get("specifier"), leg.get("outcome"),
               leg.get("line"), leg["odds"])
        if key in seen:
            continue
        seen[key] = len(deduped)
        deduped.append(leg)
    legs = deduped
    for _leg in legs + ens:
        stamp_exact_identity(_leg)
    # Six restored families vote before scoring (owner order,
    # 21 December 2026). Each present family record moves matching
    # leg model chances toward its source probability with its named
    # weight, and final chance, expected value, and edge recompute,
    # so probability, selection, confidence, and slip ranking can
    # all change. A missing vote changes nothing.
    try:
        import decision_sources as _decision_sources
        # Votes were extracted by the reader marker stamp above, so
        # a contribution row here always belongs to a family the
        # verdict already names in endpoint_family_reads.
        if _endpoint_votes:
            verdict["decision_source_contributions"] = (
                _decision_sources.apply_votes_to_legs(
                    legs, _endpoint_votes,
                    blend_arms=_one_engine().blend_arms))
    except Exception as _decision_error:
        verdict["decision_source_error"] = str(_decision_error)
    # Step 8: combined score + selection (C9: arbitration is the tie-break
    # within 5 points). Eligibility (rules 17-19) was applied above; the
    # score never sees an Under leg.
    for leg in legs:
        leg["score"] = combined_score(leg, feats)
    eligible = [l for l in legs if l.get("eligible", True)]
    # V-L1/V-L2 selection guard (B15 fix, 2 Dec 2026): exclude legs
    # whose selected line sits more than one rung below their distance
    # line, or differs from it with no step-down reason recorded. The
    # count model's Edge component prices a far-below line as
    # near-certain (p_stats capped at 0.9 vs a market p_fair near 0.6),
    # so without this guard a trivially low line wins on Edge alone.
    # Phase 2 story-first: under GOAT_PHASE2_STORY_FIRST the guard does
    # not apply to corner legs (_line_rules_selectable returns True for
    # them), so they are never in excluded_v_l1; every other leg is
    # still guarded exactly as before.
    # Excluded legs stay in the legs record as evaluated-not-selected;
    # the count is noted for the audit trail. If the filter empties the
    # list, the fixture falls through to the data-void no-bet below.
    excluded_v_l1 = [l for l in eligible
                     if not _line_rules_selectable(l, legs)]
    excluded_ids = {id(l) for l in excluded_v_l1}
    if excluded_v_l1:
        notes.append({"v_l1_excluded": len(excluded_v_l1),
                      "reason": "line fails the V-L1/V-L2 selection "
                                "rules (not the distance leg)"})
        eligible = [l for l in eligible if id(l) not in excluded_ids]
    if not eligible:
        verdict["no_bet"] = True
        verdict["no_bet_reason_code"] = "data_void"
        verdict.update({"story": None, "selection": None, "legs": legs,
                        "evaluated_not_selected": ens,
                        "runner_up": None,
                        "market_coverage": market_coverage_counts(
                            event, legs, ens)})
        return attach_shadow_market_rows(verdict, event, grid, tensor)
    # Slice 2 P0: scored arbitration across all stories (combined +
    # story strength), never first-hit in arbitration order.
    _order_rank = {s: i for i, s in enumerate(order)}
    for leg in eligible:
        leg["arbitration_score"] = arbitration_score(
            leg, scores, _order_rank)
        leg["family"] = leg.get("family") or family_of_market(
            leg.get("market"), leg.get("story"))
    eligible = rank_story_legs(eligible, scores, order)
    best = eligible[0]
    # Slice 8: the runner-up is the next DISTINCT pick (market +
    # outcome), never the same pick at a second price.
    _best_key = (engine_market_for_leg(best), outcome_for_leg(best))
    runner = next(
        (l for l in eligible[1:]
         if (engine_market_for_leg(l), outcome_for_leg(l)) != _best_key),
        None)
    verdict["arbitration_scores"] = [
        {"story": l.get("story"), "market": l.get("market"),
         "family": l.get("family"),
         "arbitration_score": l.get("arbitration_score")}
        for l in eligible]
    _stamp_phase2_corners_exemption(best)
    verdict["market_coverage"] = market_coverage_counts(
        event, legs, ens, selectable_legs=eligible)
    _eligible_stories = {l.get("story") for l in eligible}
    _leading = [s for s in order if s in _eligible_stories]
    verdict["story_pattern"] = story_pattern_text(
        _leading[0] if _leading else best["story"], scores, central)
    verdict["value_fallthrough_shadow"] = value_fallthrough_shadow(
        eligible, _leading, best)
    verdict["story"] = best["story"]
    verdict["selection"] = best
    verdict["runner_up"] = runner
    verdict["legs"] = legs
    verdict["evaluated_not_selected"] = ens
    verdict["pivoted"] = bool(best.get("pivoted"))
    _bh_leg = best if best.get("bh_rate") is not None else next(
        (l for l in legs if l.get("bh_rate") is not None), None)
    if _bh_leg is not None:
        # D-18: the measured rate rides on the story verdict so the board
        # and the verifier can cite it with its sample size. It rides
        # even when another leg is selected, because the board raw-data
        # row reports the measured rate whenever the market is offered
        # and must not say Not publicly available when a rate exists.
        verdict["both_halves_rate"] = _bh_leg["bh_rate"]
        verdict["both_halves_n_home"] = _bh_leg["bh_n_home"]
        verdict["both_halves_n_away"] = _bh_leg["bh_n_away"]
        verdict["both_halves_source"] = _bh_leg["bh_source"]
    if best.get("pivoted"):
        verdict["pivot_record"] = best.get("pivot_record")
    # Routing (C5 / OD2) + Data for the routing decision.
    data100 = data_score_100(feats)
    verdict["data_100"] = data100
    # F-340: components + uncapped score recorded; the capped
    # data_100 alone took two values slate-wide on 12 Dec.
    verdict["data_score_components"] = data_score_components(feats)
    verdict["data_100_uncapped"] = min(
        100, sum(verdict["data_score_components"].values()))
    classification = classify_fixture(event)
    verdict["classification"] = classification
    verdict["routing"] = slip_routing(classification, data100)
    # Thin-data consistency (V-T1): thin_data <=> Data < 40.
    if feats["thin_data"] and data100 >= 40:
        verdict["thin_reasons"].append(
            "thin_data flag set but Data %d >= 40 -- see V-T1" % data100)
    return attach_shadow_market_rows(verdict, event, grid, tensor)


# ---------------------------------------------------------------- benchmark
def build_price_only_top40(verdicts, max_legs=MAX_SLIP_LEGS):
    """Price-only Top 40 benchmark (design C4): per fixture take the
    highest margin-removed-implied-probability eligible low-variance
    market, rank all fixtures by that probability, take the top 40.
    NEVER booked, NEVER coded (validator rule V-B1 refuses it). This is
    the D1-style control series: after 20 scored days the story selector
    must beat it on hit rate and per-leg return, or the honest outcome
    is that the selector adds nothing over the market."""
    ranked = []
    for v in verdicts:
        if v.get("no_bet") or not v.get("legs"):
            continue
        best = None
        for leg in v["legs"]:
            if not leg.get("eligible", True):
                continue
            # NE31: the low-variance price filter is gone (rule-19 odds
            # ceiling + 65% bar removed). The listing ranks by p_fair /
            # story strength, not price.
            if best is None or leg["p_fair"] > best["p_fair"]:
                best = leg
        if best is not None:
            ranked.append({"eventId": v["eventId"], "home": v.get("home"),
                           "away": v.get("away"), "story": best["story"],
                           "market": best["market"], "line": best.get("line"),
                           "odds": best["odds"], "p_fair": best["p_fair"],
                           "final_p": best["final_p"], "source": "price-only"})
    ranked.sort(key=lambda r: -r["p_fair"])
    return {"benchmark": "price-only Top 40", "never_booked": True,
            "never_coded": True, "legs": ranked[:max_legs],
            "grades": [], "graded": False}


# ---------------------------------------------------------------- writers
def _story_provenance(out_dir, run_date, pass_name, ids,
                      generation_id=None):
    """Resolve provenance stamped on a story verdicts document.

    Inputs: run folder, run date, pass name, event ids and optional
    generation id. Output: dict with pass, generation_id and
    universe_fingerprint when they can be proven. Failure behaviour:
    missing manifest or fingerprint metadata leaves the field None,
    never invented.
    """
    generation = generation_id
    if not generation and out_dir:
        try:
            import board_generation
            generation = board_generation.current_generation(
                out_dir, early=(pass_name == "early"))
        except Exception:
            generation = None
    fingerprint = None
    if ids:
        try:
            import board_generation
            fingerprint = board_generation.universe_fingerprint(
                ids, pass_name, run_date)
        except Exception:
            fingerprint = None
    return {"pass": pass_name, "generation_id": generation,
            "universe_fingerprint": fingerprint}


def write_story_verdicts(path, verdicts, run_date=None, mode="shadow",
                         summary=None, pass_name=None, generation_id=None,
                         universe_fingerprint=None):
    """Write story_verdicts.json into a run folder. ``summary`` is the
    board runner's summary when given (it carries run-level provenance
    such as the packet-adapter flags); otherwise it is recomputed here.
    Provenance keys pass, generation_id and universe_fingerprint are
    written when supplied so a later stash merge can refuse a main or
    withheld stash by name instead of merging it as an early pass."""
    board_record = _one_engine().board_record
    for verdict in verdicts or []:
        if isinstance(verdict, dict):
            for row in verdict.get("shadow_market_rows") or []:
                if isinstance(row, dict) and not row.get("date"):
                    row["date"] = run_date
    verdicts = [board_record(v) for v in verdicts or []]
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(),
           "selector_version": SELECTOR_VERSION, "mode": mode,
           "run_date": run_date,
           "verdicts": verdicts,
           "summary": summary if summary is not None
                      else summarise_board(verdicts)}
    if pass_name:
        doc["pass"] = pass_name
    if generation_id:
        doc["generation_id"] = generation_id
    if universe_fingerprint:
        doc["universe_fingerprint"] = universe_fingerprint
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    return doc


def write_story_benchmark(path, benchmark, run_date=None):
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(),
           "selector_version": SELECTOR_VERSION, "run_date": run_date}
    doc.update(benchmark)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    return doc


def check_story_concentration(picks):
    """§3(c) tripwire on the story's own output. ``picks`` are leg_to_pick
    dicts, or verdicts (a dict with a "selection" is read as a verdict).
    Counts picks by (market, outcome); when one market+outcome exceeds
    STORY_CONCENTRATION_LIMIT (40%) of the day's picks, returns the flag
    record for review; otherwise None. A flag, NEVER a block or cap — a
    genuinely one-sided day (e.g. a cup round of mismatches) can trip it
    honestly, and the arms responsible are reviewed before the next run.
    No story threshold is hand-tuned here (Loop's job, §3(c)(iii))."""
    counts = {}
    n = 0
    for p in picks or []:
        if not isinstance(p, dict):
            continue
        if p.get("no_bet"):
            continue
        if "selection" in p:
            sel = p.get("selection") or {}
            if not isinstance(sel, dict):
                continue
            market = engine_market_for_leg(sel)
            outcome = outcome_for_leg(sel)
        else:
            market = p.get("market")
            outcome = p.get("outcome")
        if not market:
            continue
        n += 1
        key = (market, outcome)
        counts[key] = counts.get(key, 0) + 1
    if not n or not counts:
        return None
    (market, outcome), c = max(counts.items(), key=lambda kv: kv[1])
    share = c / n
    if share <= STORY_CONCENTRATION_LIMIT:
        return None
    return {"flagged": True, "market": market, "outcome": outcome,
            "n": c, "total_picks": n, "share": round(share, 4),
            "threshold": STORY_CONCENTRATION_LIMIT,
            "action": "flag for review — not a block or cap"}


def summarise_board(verdicts):
    """First-week measurements (design SS9.2) computed on the board."""
    n = len(verdicts)
    pivoted = sum(1 for v in verdicts if v.get("pivoted"))
    stepped = sum(1 for v in verdicts
                  if v.get("selection") and v["selection"].get("step_down_reason"))
    thin = sum(1 for v in verdicts if v.get("thin_data"))
    fallback = sum(1 for v in verdicts if v.get("fallback"))
    no_bet = sum(1 for v in verdicts if v.get("no_bet"))
    by_story = {}
    for v in verdicts:
        s = v.get("story") or "NO_BET"
        by_story[s] = by_story.get(s, 0) + 1
    _covs = [v["market_coverage"] for v in verdicts
             if isinstance(v.get("market_coverage"), dict)]
    def _median(key):
        vals = sorted(c.get(key) or 0 for c in _covs)
        if not vals:
            return None
        mid = len(vals) // 2
        return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2
    market_coverage = {
        "fixtures_with_coverage": len(_covs),
        "offered_markets_total": sum(c.get("offered_markets") or 0
                                     for c in _covs),
        "offered_outcomes_total": sum(c.get("offered_outcomes") or 0
                                      for c in _covs),
        "priced_legs_total": sum(c.get("priced_legs") or 0
                                 for c in _covs),
        "selectable_legs_total": sum(c.get("selectable_legs") or 0
                                     for c in _covs),
        "story_aligned_legs_total": sum(
            c.get("story_aligned_legs") or 0 for c in _covs),
        "record_only_markets_total": sum(
            c.get("record_only_markets") or 0 for c in _covs),
        "shadow_markets_total": sum(
            c.get("shadow_markets") or 0 for c in _covs),
        "selectable_markets_total": sum(
            c.get("selectable_markets") or 0 for c in _covs),
        "priced_story_legs_total": sum(
            c.get("priced_story_legs") or 0 for c in _covs),
        "evaluated_not_selected_legs_total": sum(
            c.get("evaluated_not_selected_legs") or 0 for c in _covs),
        "line_guard_excluded_legs_total": sum(
            c.get("line_guard_excluded_legs") or 0 for c in _covs),
        "median_offered_markets": _median("offered_markets"),
        "median_offered_outcomes": _median("offered_outcomes"),
        "median_priced_legs": _median("priced_legs"),
    }
    return {"n_fixtures": n, "market_coverage": market_coverage,
            "pivoted": pivoted,
            "pivot_rate": round(pivoted / n, 4) if n else 0.0,
            "step_down": stepped,
            "step_down_rate": round(stepped / n, 4) if n else 0.0,
            "thin_data": thin,
            "thin_data_rate": round(thin / n, 4) if n else 0.0,
            "fallback": fallback,
            "fallback_rate": round(fallback / n, 4) if n else 0.0,
            "no_bet": no_bet, "by_story": by_story,
            # §3(c) concentration tripwire (flag, never a block or cap).
            "story_concentration": check_story_concentration(verdicts)
            or {"flagged": False,
                "threshold": STORY_CONCENTRATION_LIMIT}}


# ---------------------------------------------------------------- NE2 live
# NE2 (2 Dec 2026): the story selector as the GOAT Neural Engine's second
# engine. Config lives in ``story_params.json`` next to this module
# (landing copies it with the module); the resolver below is the ONLY place
# the mode is decided, and it fails closed to "shadow".
STORY_PARAMS_FILENAME = "story_params.json"
STORY_KILL_SWITCH_ENV = "GOAT_STORY_KILL_SWITCH"
STORY_MODES = ("live", "shadow")
DEFAULT_STORY_MODE = "live"  # default live after landing (NE2 decision)


def _kill_switch_env_set(env=None):
    """True when the kill-switch env var is set to a truthy value."""
    env = os.environ if env is None else env
    val = env.get(STORY_KILL_SWITCH_ENV)
    return (isinstance(val, str)
            and val.strip().lower() in ("1", "true", "yes", "on"))


def load_story_params(config_path=None):
    """Load story_params.json (path, or next to this module by default).

    Returns (config_dict_or_None, problems). A missing file is NOT a
    problem -- the default mode applies. An unreadable or non-dict file
    IS a problem (fail-closed to shadow by the resolver)."""
    path = config_path
    if path is None:
        here = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(here, STORY_PARAMS_FILENAME)
    if not os.path.isfile(path):
        return None, []
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as exc:
        return None, ["story_params.json unreadable (%s: %s) -- fail-closed "
                      "to shadow" % (type(exc).__name__, exc)]
    if not isinstance(cfg, dict):
        return None, ["story_params.json is not a JSON object -- "
                      "fail-closed to shadow"]
    return cfg, []


def resolve_story_mode(config=None, config_path=None, env=None):
    """Resolve the run mode: ("live"|"shadow", problems).

    Precedence: kill switch (config flag OR env var) beats everything;
    then an explicit ``config`` dict's "mode"; then story_params.json;
    then the default (live after landing). ANY bad value fails closed to
    "shadow" and is recorded in ``problems`` -- never to live, never a
    crash. ``config`` may be None (read the file) or a dict (tests /
    callers that already hold the config). ``env`` defaults to
    os.environ; pass {} in tests to isolate from the ambient env."""
    problems = []
    cfg = config
    if cfg is None:
        cfg, file_problems = load_story_params(config_path)
        problems.extend(file_problems)
        if cfg is None and file_problems:
            return "shadow", problems
    elif not isinstance(cfg, dict):
        return "shadow", ["story config is not a dict -- fail-closed "
                          "to shadow"]
    cfg = cfg or {}
    kill = cfg.get("kill_switch")
    if kill is True or _kill_switch_env_set(env):
        return "shadow", problems + [
            "kill switch active (config kill_switch=true or %s set) -- "
            "reverted to shadow without a code change"
            % STORY_KILL_SWITCH_ENV]
    if kill is not None and kill is not False:
        return "shadow", problems + [
            "kill_switch must be true/false, got %r -- fail-closed to "
            "shadow" % (kill,)]
    mode = cfg.get("mode", DEFAULT_STORY_MODE)
    if mode not in STORY_MODES:
        return "shadow", problems + [
            "mode must be 'live' or 'shadow', got %r -- fail-closed to "
            "shadow" % (mode,)]
    return mode, problems


# The verifier interface market mapping now lives in
# selector_market_mapping.py, extracted at stage five of the
# selector extraction. The selector re-exports the same names
# near the top of this file, so callers keep the same behaviour.


# --- §2(g) story-odds verification --------------------------------------
# The story pick's odds must always be the live book odds for that market,
# read from the same inventory the engine uses — never a computed,
# modelled or carried-forward price.
_BOOK_ODDS_BOOK_NAME = {
    # Story market name -> Bookie book market name (they differ here).
    # A name may map to several book spellings (BTTS is offered as both
    # "BTTS" and "Both Teams To Score"); book_odds_for_leg tries each.
    # FIX (review F5, 5 Dec 2026): ENGINE_MARKET_FOR_STORY now maps the
    # story's "BTTS" to the engine name "GG/NG", so the book lookup for
    # a BTTS leg tries "GG/NG" first, then the older spellings.
    "GG/NG": ("GG/NG", "BTTS", "Both Teams To Score"),
    "BTTS": ("BTTS", "Both Teams To Score"),
    "Total Corners": "Corners - Over/Under",
    "Team Home Corners": "Home Team Total Corners",
    "Team Away Corners": "Away Team Total Corners",
}


def book_odds_for_leg(event, leg):
    """The single live-book read (§2(g)): the book odds for one story leg,
    read from the same event inventory the engine uses. Returns the odds
    float, or None when the market/outcome is not found in the live
    inventory (the caller records "no odds recorded", never a stale
    price).

    Finding (5 Dec 2026): the 1.38x defect on 2/3 Dec was a STALE /
    MISATTRIBUTED book price, not a model fair price — the H2 Over 0.5
    legs carried team-total odds (1.59-2.00) for a half-total market
    (book 1.12-1.23); the Option E guard (_is_half_total_market) fixed
    the source on 3 Dec and the 4 Dec ratio is 1.00. This function is the
    standing guard: every story pick is re-read against the live book
    (verify_story_odds) and corrected when it differs."""
    if not isinstance(event, dict) or not isinstance(leg, dict):
        return None
    market = engine_market_for_leg(leg)
    outcome = outcome_for_leg(leg)
    if not market or not outcome:
        return None
    book_name = _BOOK_ODDS_BOOK_NAME.get(market, market)
    book_names = (book_name if isinstance(book_name, (list, tuple))
                  else [book_name])
    source_market = leg.get("source_market")
    # AH book labels come in two spellings: "Home (-0.5)" (real
    # Bookie) and "Home -0.5" (older packets). Try both.
    outcome_labels = [outcome]
    if leg.get("outcome_label"):
        outcome_labels.append(leg["outcome_label"])
    if leg.get("market") == "AH" and leg.get("line") is not None:
        try:
            outcome_labels.append("%s %+g" % (
                (leg.get("team") or "").capitalize(),
                float(leg["line"])))
        except (TypeError, ValueError):
            pass
    markets = ((event.get("odds") or {}).get("markets") or [])
    for mk in markets:
        if not isinstance(mk, dict):
            continue
        if mk.get("status") not in (0, None):
            continue
        name = mk.get("name") or ""
        # The leg's recorded source market wins (HALVES legs); the AH
        # leg matches the Asian Handicap market (name "Handicap" with an
        # Asian desc, or name "Asian Handicap").
        if source_market and name != source_market:
            continue
        if market == "Handicap":
            if name not in ("Handicap", "Asian Handicap"):
                continue
            if (name == "Handicap"
                    and "Asian Handicap" not in str(mk.get("desc") or "")):
                continue
        elif name not in book_names:
            continue
        outcomes = mk.get("outcomes") or {}
        if not isinstance(outcomes, dict):
            continue
        for _lbl in outcome_labels:
            o = _num(outcomes.get(_lbl))
            if o is not None and o > 1.0:
                return o
    return None


def verify_story_odds(event, verdict):
    """Verify a verdict's selection odds against the live book (§2(g)).
    Returns {"checked", "story_odds", "book_odds", "odds_source",
    "ratio", "match", "corrected", "story_fair_odds"}. When the live
    book price is found and differs by more than 0.01, the selection's
    odds are CORRECTED to the book price in place and "corrected" is
    True. When no live price is found, book_odds is None and odds_source
    is "no odds recorded" — never a stale price. story_fair_odds
    (1/p_fair, the model's own fair price) is recorded ALONGSIDE
    book_odds and never compared to it."""
    sel = (verdict or {}).get("selection")
    base = {"checked": False, "story_odds": None, "book_odds": None,
            "odds_source": "no odds recorded", "ratio": None,
            "match": False, "corrected": False, "story_fair_odds": None}
    if not isinstance(sel, dict):
        base["reason"] = "no selection"
        return base
    book = book_odds_for_leg(event, sel)
    story_odds = sel.get("odds")
    p_fair = sel.get("p_fair")
    fair_odds = ((1.0 / p_fair) if isinstance(p_fair, (int, float))
                 and p_fair > 0 else None)
    rec = dict(base)
    rec.update({"checked": True, "story_odds": story_odds,
                "book_odds": book,
                "odds_source": "book" if book is not None
                             else "no odds recorded",
                "ratio": ((story_odds / book)
                          if isinstance(story_odds, (int, float)) and book
                          else None),
                "story_fair_odds": fair_odds})
    if book is None:
        return rec
    rec["match"] = (isinstance(story_odds, (int, float))
                    and abs(story_odds - book) <= 0.01)
    if not rec["match"]:
        sel["odds"] = book
        sel["odds_corrected"] = True
        rec["corrected"] = True
        rec["match"] = True
        rec["ratio"] = 1.0
    return rec


# --- Amendment A1 handoff (5 Dec 2026) -----------------------------------
# The story selector is part of the ENGINE, not a sidecar: it runs BEFORE
# the engine's final pick, reads the engine's scored candidates (no pick
# yet), and hands over a story_verdict the engine folds into its final
# maths. The engine's pick rule (extends D-c C1): max-EDGE among
# raw_prob >= 50%, EXCEPT the story market, if within 5 calibrated-edge
# points of the max-EDGE candidate, wins the pick (the story breaks
# value-near-ties). The engine owns the live pick; the helper below is
# the shared reference its final decision function builds to.
#
# EMISSION POINT: emit_story_verdict() — called by select_fixture() for
# every verdict (live, shadow, fallback and no-bet). The verdict carries
# verdict["story_verdict"] in exactly the contract shape below; the
# engine slice consumes it, and the merge slice reads
# verdict["story_disagrees"] / verdict["story_pick"] /
# verdict["story_resolution"].
def _story_findings(verdict):
    """Findings behind a story pick, for the engine's final decision.
    Each finding is {finding, evidence, source} — the engine reads them
    as the story's case for its market, not as a standalone report."""
    sel = (verdict or {}).get("selection") or {}
    findings = []
    central = verdict.get("central") or {}
    scores = verdict.get("story_scores") or {}
    story = sel.get("story")
    sig = {}
    if story and isinstance(scores.get(story), dict):
        sig = scores[story].get("signals") or {}
    score = sel.get("score") or {}
    findings.append({
        "finding": "story pick: %s %s %s @ %s (final_p %.3f, calibrated "
                   "confidence %.1f%%)"
                   % (story, engine_market_for_leg(sel),
                      outcome_for_leg(sel), sel.get("odds"),
                      sel.get("final_p") or 0.0,
                      _pick_confidence_pct(sel)),
        "evidence": "central mu_total %.2f (home %.2f / away %.2f), "
                    "goal_diff %.2f; %s story signals %s; combined "
                    "score %.1f (edge %.1f / confidence %.1f)"
                    % (central.get("mu_total") or 0.0,
                       central.get("mu_home") or 0.0,
                       central.get("mu_away") or 0.0,
                       central.get("goal_diff") or 0.0, story, sig,
                       score.get("combined", 0.0), score.get("edge", 0.0),
                       score.get("confidence", 0.0)),
        "source": "story_selector.central_estimate+story_scores"
                  "+combined_score"})
    if verdict.get("thin_data"):
        findings.append({
            "finding": "thin data — story rates rest on small samples",
            "evidence": "; ".join(verdict.get("thin_reasons") or []),
            "source": "story_selector.build_features"})
    if verdict.get("pivoted"):
        findings.append({
            "finding": "pivoted to AH (low-total story)",
            "evidence": str(verdict.get("pivot_record")),
            "source": "story_selector.unified_pivot"})
    oc = verdict.get("odds_check") or {}
    if oc.get("checked"):
        findings.append({
            "finding": "story odds verified against the live book "
                       "(ratio %s)"
                       % (round(oc["ratio"], 3)
                          if isinstance(oc.get("ratio"), (int, float))
                          else "n/a"),
            "evidence": "story odds %s, book odds %s, source %s"
                        % (oc.get("story_odds"), oc.get("book_odds"),
                           oc.get("odds_source")),
            "source": "story_selector.verify_story_odds (§2(g))"})
    if sel.get("cup_tie_derived"):
        findings.append({
            "finding": "To Qualify arm is cup-tie/aggregate-derived, "
                       "not match-shape",
            "evidence": sel.get("derivation"),
            "source": "story_selector.build_legs (TO_QUALIFY arm)"})
    return findings


def _story_markets_for_verdict(verdict):
    """Ordered story markets for the Phase 3 fall-through (10 Dec 2026).

    One entry per selectable story leg, in arbitration order, best
    leg per story first: [{"story", "market", "outcome"}]. The engine
    walks this list in order and takes the first entry whose market
    is a gated candidate — same-story next line, then next story.
    Selectable means exactly Step 8's set: eligible AND passing the
    V-L1/V-L2 line rules (a leg the story itself excluded never
    re-enters through the fall-through). Legs with no derivable
    engine market/outcome are skipped — they could never match an
    engine candidate. The first entry is the top story's best leg;
    it can differ from the verdict's top-level market/outcome (the
    selection) when a lower-ranked story's leg outscores it by more
    than the 5-point tie window (Step 8)."""
    verdict = verdict or {}
    order = verdict.get("arbitration_order") or []
    legs = verdict.get("legs") or []
    # Slice 2 P0: every selectable leg scored and ranked across all
    # stories; the engine walk then meets the best story market
    # first by score, not by first-hit arbitration order.
    selectable = [l for l in legs
                  if l.get("eligible", True)
                  and _line_rules_selectable(l, legs)]
    ranked = rank_story_legs(selectable,
                             verdict.get("story_scores") or {}, order)
    out = []
    for leg in ranked:
        market = engine_market_for_leg(leg)
        outcome = outcome_for_leg(leg)
        if not market or not outcome:
            continue
        out.append({"story": leg.get("story"), "market": market,
                    "outcome": outcome,
                    "family": leg.get("family") or family_of_market(
                        market, leg.get("story")),
                    "arbitration_score": arbitration_score(
                        leg, verdict.get("story_scores") or {},
                        {s: i for i, s in enumerate(order)})})
    return out


def _leg_pick_record(leg):
    """Slice 8 pick record for one story leg: market, outcome,
    confidence, odds, EV (points) and arbitration score, in engine
    spelling. None when the leg has no derivable market/outcome."""
    if not isinstance(leg, dict):
        return None
    market = engine_market_for_leg(leg)
    outcome = outcome_for_leg(leg)
    if not market or not outcome:
        return None
    ev = leg.get("ev")
    return {"market": market, "outcome": outcome,
            "family": leg.get("family") or family_of_market(
                leg.get("market"), leg.get("story")),
            "story": leg.get("story"), "line": leg.get("line"),
            "specifier": leg.get("specifier") or "",
            "odds": leg.get("odds"),
            "confidence": _pick_confidence_pct(leg),
            "ev_value": (round(float(ev) * 100.0, 1)
                         if isinstance(ev, (int, float)) else None),
            "value_edge": (round(float(leg["delta_p"]) * 100.0, 1)
                           if isinstance(leg.get("delta_p"),
                                         (int, float)) else None),
            "raw_edge": leg.get("raw_edge_pts"),
            "implied_prob": (round(float(leg["p_fair"]) * 100.0, 1)
                             if isinstance(leg.get("p_fair"),
                                           (int, float)) else None),
            "arbitration_score": leg.get("arbitration_score"),
            "direction": leg.get("direction"),
            "story_aligned": True}


def emit_story_verdict(verdict, engine_candidates=None, engine_pick=None):
    """Build the story_verdict handoff (Amendment A1) — the story
    selector's output AS the engine's input, not a standalone report.
    Shape (the engine slice builds to this exact shape):
      {"market", "outcome", "confidence", "findings", "disagrees", ...}
    market: canonical market string (engine spelling); outcome: engine
    outcome string; confidence: ĉ_story, calibrated 0-100; findings:
    [{finding, evidence, source}]; disagrees: bool vs the engine's
    pre-story max-EDGE candidate (True when the story market differs
    from that candidate's market). When no engine candidates are
    supplied, disagrees is False with disagrees_basis
    "no_engine_candidates" (the story ran standalone); when an
    engine_pick is supplied instead, disagrees is vs that pick's market.
    Extra join/audit keys (story, story_market, line, final_p, eventId,
    odds, book_odds, odds_source) travel with it."""
    verdict = verdict or {}
    sel = verdict.get("selection")
    oc = verdict.get("odds_check") or {}
    if verdict.get("no_bet") or not isinstance(sel, dict):
        return {"market": None, "outcome": None, "confidence": 0.0,
                "findings": [{
                    "finding": "no story pick (%s)"
                               % (verdict.get("no_bet_reason_code")
                                  or "no selection"),
                    "evidence": "story selector produced no selection "
                                "for this fixture",
                    "source": "story_selector.select_fixture"}],
                "disagrees": False, "disagrees_basis": "no_pick",
                "story": None, "story_market": None, "line": None,
                "final_p": None, "eventId": verdict.get("eventId"),
                "odds": None, "book_odds": oc.get("book_odds"),
                "odds_source": oc.get("odds_source"),
                "odds_check": oc,
                "data_citations": verdict.get("data_citations") or [],
                "elo_w": verdict.get("elo_w"),
                "elo_w_basis": verdict.get("elo_w_basis"),
                "previews_found": verdict.get("previews_found"),
            "preview_status": verdict.get("preview_status"),
            "preview_note": verdict.get("preview_note"),
                "preview_status": verdict.get("preview_status"),
                "preview_note": verdict.get("preview_note"),
                "livescore_form_present": bool(
                    ((verdict.get("livescore") or {}).get("home")
                     or {}).get("form_rating") is not None
                    and ((verdict.get("livescore") or {}).get("away")
                         or {}).get("form_rating") is not None),
                # Phase 3 (10 Dec 2026): no selection, so no markets
                # to fall through to — the engine No-bets on the
                # story side as well.
                "story_markets": [], "runner_up": None,
                "ev_value": None, "arbitration_score": None}
    market = engine_market_for_leg(sel)
    outcome = outcome_for_leg(sel)
    disagrees, basis = False, "no_engine_candidates"
    if engine_candidates:
        best, _n = _pre_story_max_edge_candidate(engine_candidates)
        if best is not None:
            disagrees = not markets_agree(market, _candidate_market(best))
            basis = "pre_story_max_edge"
        else:
            basis = "no_eligible_engine_candidate"
    elif engine_pick is not None:
        final_market = ((engine_pick or {}).get("market")
                        or (engine_pick or {}).get("market_name"))
        disagrees = bool(final_market) and not markets_agree(
            market, final_market)
        basis = "engine_pick"
    return {"market": market, "outcome": outcome,
            "confidence": _pick_confidence_pct(sel),
            "findings": _story_findings(verdict),
            "disagrees": disagrees, "disagrees_basis": basis,
            "story": sel.get("story"), "story_market": sel.get("market"),
            "line": sel.get("line"), "final_p": sel.get("final_p"),
            "eventId": verdict.get("eventId"), "odds": sel.get("odds"),
            "book_odds": oc.get("book_odds"),
            "odds_source": oc.get("odds_source"),
            "odds_check": oc,
            "data_citations": verdict.get("data_citations") or [],
            "elo_w": verdict.get("elo_w"),
            "elo_w_basis": verdict.get("elo_w_basis"),
            "previews_found": verdict.get("previews_found"),
            # Line 46: status and note ride the selection handoff
            # too, not only the no-selection one. Without them a
            # searched zero ships unknown (11/549 on 19 Dec 2026).
            "preview_status": verdict.get("preview_status"),
            "preview_note": verdict.get("preview_note"),
            "livescore_form_present": bool(
                ((verdict.get("livescore") or {}).get("home")
                 or {}).get("form_rating") is not None
                and ((verdict.get("livescore") or {}).get("away")
                     or {}).get("form_rating") is not None),
            # Phase 3 (10 Dec 2026): ordered story markets for the
            # engine's fall-through — same-story next line, then the
            # next story in arbitration order.
            "story_markets": _story_markets_for_verdict(verdict),
            # Slice 8: first-pick EV/arbitration plus the distinct
            # story-aligned runner-up with its own metrics, so the
            # board can show two picks and why the first won.
            "ev_value": (_leg_pick_record(sel) or {}).get("ev_value"),
            "arbitration_score": sel.get("arbitration_score"),
            "runner_up": _leg_pick_record(verdict.get("runner_up"))}


def apply_story_verdict_to_candidates(engine_candidates, story_verdict):
    """Reference implementation of the extended D-c pick rule (A1):
    max-EDGE among raw_prob >= 50%, EXCEPT the story market, if within
    STORY_NEAR_TIE_EDGE_PTS (5) calibrated-edge points of the max-EDGE
    candidate, wins the pick (the story breaks value-near-ties).
    Phase 2 story-first (GOAT_PHASE2_STORY_FIRST, default OFF): when
    the flag is ON the 5-point cap is gone -- the story market wins at
    ANY gap (rule "story_pick"), so the story's pick is binding.
    Returns (winner_or_None, explanation_dict). The ENGINE owns the live
    pick — this helper is the shared reference its final decision
    function builds to; it changes nothing by itself."""
    best, n_eligible = _pre_story_max_edge_candidate(engine_candidates)
    if best is None:
        return None, {"rule": "no_eligible_candidate", "n_eligible": 0,
                      "story_market": (story_verdict or {}).get("market")}
    best_edge = _candidate_edge(best)
    story_market = (story_verdict or {}).get("market")
    story_outcome = (story_verdict or {}).get("outcome")
    story_cand = None
    if story_market:
        for cand in engine_candidates or []:
            raw = _candidate_raw_prob(cand)
            if raw is None or raw < 50.0:
                continue
            if not markets_agree(story_market, _candidate_market(cand)):
                continue
            cand_outcome = (cand.get("outcome")
                            or cand.get("outcome_label"))
            if story_outcome and cand_outcome:
                # Fix-9 (D-67): eligibility keys off meaning, not
                # wording. Flag ON compares canonical outcomes
                # (_outcomes_agree); flag OFF keeps the exact-string
                # match, so today's behaviour is unchanged.
                if (os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower()
                        in ("1", "true", "yes")):
                    if not _outcomes_agree(story_outcome, cand_outcome):
                        continue
                elif cand_outcome != story_outcome:
                    continue
            story_cand = cand
            break
    expl = {"max_edge": best_edge, "n_eligible": n_eligible,
            "story_market": story_market,
            "story_edge": (_candidate_edge(story_cand)
                           if story_cand is not None else None)}
    if story_cand is None:
        expl["rule"] = "max_edge"
        expl["note"] = "story market has no eligible candidate"
        return best, expl
    if story_cand is best:
        expl["rule"] = "max_edge"
        expl["story_agrees"] = True
        expl["gap_pts"] = 0.0
        return best, expl
    gap = best_edge - _candidate_edge(story_cand)
    expl["gap_pts"] = round(gap, 2)
    if (os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower()
            in ("1", "true", "yes")):
        expl["rule"] = "story_pick"
        expl["note"] = ("Phase 2 story-first: story market wins at any "
                        "gap (%.2f pts behind max-EDGE, cap removed)"
                        % gap)
        return story_cand, expl
    if gap <= STORY_NEAR_TIE_EDGE_PTS:
        expl["rule"] = "story_near_tie"
        return story_cand, expl
    expl["rule"] = "max_edge"
    expl["note"] = "story market %.2f pts behind max-EDGE, outside the "\
                   "5-pt near-tie window" % gap
    return best, expl


def flag_story_disagreement(verdict, engine_final_pick):
    """Stage 1 flag (D-d, as amended by A1): fires when the FINAL pick
    differs from the story market AFTER the engine consumed the story
    input (a surviving disagreement). Sets verdict["story_disagrees"]
    (bool) and verdict["story_pick"] (market string) in place and returns
    the flag record. A flagged pick cannot be booked until
    resolve_story_disagreement() records a re-pick; the flag is a label,
    never a deletion (correction C1)."""
    verdict = verdict or {}
    sv = verdict.get("story_verdict") or {}
    story_market = sv.get("market")
    if not story_market:
        story_market = engine_market_for_leg(verdict.get("selection")
                                             or {})
    final_market = None
    if isinstance(engine_final_pick, dict):
        final_market = (engine_final_pick.get("market")
                        or engine_final_pick.get("market_name")
                        or engine_final_pick.get("bookAs"))
    disagrees = bool(story_market) and bool(final_market) \
        and not markets_agree(story_market, final_market)
    verdict["story_disagrees"] = disagrees
    verdict["story_pick"] = story_market
    verdict["story_disagreement"] = {
        "story_market": story_market, "final_market": final_market,
        "story_disagrees": disagrees, "blocks_booking": disagrees,
        "basis": "final pick vs story market, after the engine "
                 "consumed the story input (A1)"}
    return verdict["story_disagreement"]


def resolve_story_disagreement(verdict, resolution, reason=None):
    """Resolve a flagged story disagreement (Stage 1, D-d). Returns a NEW
    verdict dict (the input is untouched) with story_resolution set:
      "engine_stands" -> story_resolution "engine_stands:<reason>"
        (a written reason is REQUIRED);
      "moved_to_story" -> the verdict's selection moves to the story's
        market (the story leg from the verdict's legs), story_resolution
        exactly "moved_to_story".
    The booking block clears on the returned record (story_disagrees
    False, story_resolved True). The merge slice records story_resolution
    (values "engine_stands:<reason>" or "moved_to_story").
    Raises ValueError on an unknown resolution, a missing reason for
    engine_stands, or moved_to_story with no story leg on the verdict.
    Binding re-pick (Dd2) is NOT implemented — flag-only (Stage 1).
    Fix-9 (D-67, Phase 2 story-first): under GOAT_PHASE2_STORY_FIRST
    the moved_to_story leg lookup keys off meaning -- markets_agree
    for the market and _outcomes_agree for the outcome -- instead of
    exact wording. Flag OFF keeps exact matching."""
    if resolution not in ("engine_stands", "moved_to_story"):
        raise ValueError("resolution must be 'engine_stands' or "
                         "'moved_to_story', got %r" % (resolution,))
    out = copy.deepcopy(verdict or {})
    if resolution == "engine_stands":
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("engine_stands requires a written reason")
        out["story_resolution"] = "engine_stands:%s" % reason.strip()
        out["story_resolution_reason"] = reason.strip()
    else:
        sv = out.get("story_verdict") or {}
        story_market = sv.get("market")
        story_outcome = sv.get("outcome")
        story_leg = None
        # Fix-9 (D-67): the leg lookup keys off meaning under the
        # Phase 2 flag (markets_agree + _outcomes_agree) and off exact
        # wording when the flag is OFF.
        _phase2 = (os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower()
                   in ("1", "true", "yes"))
        for leg in out.get("legs") or []:
            if not isinstance(leg, dict):
                continue
            if _phase2:
                if not markets_agree(story_market,
                                     engine_market_for_leg(leg)):
                    continue
                if (story_outcome and not _outcomes_agree(
                        story_outcome, outcome_for_leg(leg))):
                    continue
            else:
                if engine_market_for_leg(leg) != story_market:
                    continue
                if story_outcome and outcome_for_leg(leg) != story_outcome:
                    continue
            story_leg = leg
            break
        if story_leg is None:
            raise ValueError("moved_to_story: no %s leg on the verdict"
                             % (story_market,))
        _stamp_phase2_corners_exemption(story_leg)
        out["selection"] = story_leg
        out["story"] = story_leg.get("story")
        out["story_resolution"] = "moved_to_story"
        out["story_resolution_reason"] = reason
    out["story_disagrees"] = False
    out["story_resolved"] = True
    return out


def leg_to_pick(event_id, verdict):
    """Convert one story verdict (from select_fixture) to the verifier
    pick shape: {"market", "outcome", "odds", "specifier",
    "story_scores", "confidence", "evidence"} plus the join/audit keys
    eventId, story, story_market, line, final_p, mode, fallback, no_bet.
    No-bet verdicts return a pick-shaped record with market/outcome/
    odds None and no_bet True -- the verifier must not treat it as a
    selection. Never raises for a single verdict."""
    event_id = event_id or (verdict or {}).get("eventId")
    verdict = verdict or {}
    base = {"eventId": event_id, "market": None, "outcome": None,
            "odds": None, "specifier": "",
            "story_scores": verdict.get("story_scores") or {},
            "confidence": 0.0, "evidence": "",
            "story": verdict.get("story"),
            "story_market": None, "line": None, "final_p": None,
            "mode": verdict.get("mode"),
            "fallback": bool(verdict.get("fallback")),
            "no_bet": bool(verdict.get("no_bet")),
            "no_bet_reason_code": verdict.get("no_bet_reason_code"),
            # §2(g): verified live-book odds + the model's own fair price
            # (recorded alongside, never compared). A1: the handoff.
            "book_odds": (verdict.get("odds_check") or {}).get("book_odds"),
            "odds_source": (verdict.get("odds_check") or {}).get(
                "odds_source"),
            "story_fair_odds": (verdict.get("odds_check") or {}).get(
                "story_fair_odds"),
            "one_engine": verdict.get("one_engine"),
            "published_score": verdict.get("published_score")}
    sel = verdict.get("selection")
    if verdict.get("no_bet") or not isinstance(sel, dict):
        reason = verdict.get("no_bet_reason_code") or "no selection"
        base["evidence"] = (
            "Story selector: no pick (%s)%s."
            % (reason, " -- fallback also failed"
               if verdict.get("fallback") else ""))
        return base
    market = engine_market_for_leg(sel)
    outcome = outcome_for_leg(sel)
    conf = _pick_confidence_pct(sel)
    score = sel.get("score") or {}
    ev_parts = [
        "Story %s: %s %s @ %s (final_p %.3f, calibrated confidence "
        "%.1f%% after %.2f band discount)"
        % (sel.get("story"), market, outcome, sel.get("odds"),
           sel.get("final_p") or 0.0, conf,
           score.get("band_discount", 0.0)),
        "combined score %.1f (edge %.1f / confidence %.1f / data %.1f / "
        "lowvar %.1f / news %.1f; data_100 %s)"
        % (score.get("combined", 0.0), score.get("edge", 0.0),
           score.get("confidence", 0.0), score.get("data", 0.0),
           score.get("lowvar", 0.0), score.get("news", 0.0),
           score.get("data_100", "?")),
    ]
    if sel.get("step_down_reason"):
        ev_parts.append("stepped down: %s" % sel["step_down_reason"])
    if verdict.get("pivoted"):
        ev_parts.append("pivoted (see pivot_record)")
    if verdict.get("thin_data"):
        ev_parts.append("thin data: %s"
                        % "; ".join(verdict.get("thin_reasons") or []))
    if verdict.get("fallback"):
        ev_parts.append("FALLBACK leg (%s)"
                        % verdict.get("fallback_error", ""))
    if sel.get("odds_corrected"):
        ev_parts.append("odds corrected to the live book price (§2(g))")
    base.update({"market": market, "outcome": outcome,
                 "odds": sel.get("odds"),
                 "specifier": sel.get("specifier") or "",
                 "confidence": conf,
                 "evidence": " ".join(ev_parts),
                 "story_market": sel.get("market"),
                 "line": sel.get("line"),
                 "final_p": sel.get("final_p")})
    return base


def _require_gate_proof(run_dir, board_date, generation_id,
                        proof):
    """Bound valid proof, or run the hard gate and mint one.

    A supplied proof must match the supplied run folder,
    board date and generation exactly.
    """
    from aimode_enrichment_owner import (
        HardGateProof, require_hard_gate)
    if HardGateProof.is_valid(proof):
        proof.verify(run_dir=run_dir, board_date=board_date,
                     generation_id=generation_id)
        return proof
    if proof is not None or not run_dir:
        raise ValueError(
            "hard AI Mode enrichment gate blocks analysis: "
            "missing_gate_proof count 1")
    gate = require_hard_gate(
        run_dir, "analysis", expected_board_date=board_date,
        expected_generation_id=generation_id)
    return gate["proof"]


def select_fixture(event, fd_row=None, last5=None, enrichment=None,
                   run_dir=None, board_date=None,
                   generation_id=None, _gate_proof=None, **kwargs):
    """Deprecated direct selector entry, hard gate fenced.

    Lane 6035: direct selector analysis fails closed without
    a gate proof object minted by a ready hard gate check, or
    a run folder whose gate is ready for the expected board
    date and generation. Production code calls one_engine.
    """
    _require_gate_proof(run_dir, board_date, generation_id,
                        _gate_proof)
    return _select_fixture_impl(
        event, fd_row=fd_row, last5=last5,
        enrichment=enrichment, **kwargs)


def get_story_pick(event_id, fixture_data, run_dir=None,
                   board_date=None, generation_id=None,
                   _gate_proof=None, **kwargs):
    """Verifier pick entry, hard gate fenced, never raises.

    Without a gate proof or a ready run folder it returns the
    no-bet pick shape with the hard gate named, and no
    selector analysis runs.
    """
    try:
        _require_gate_proof(run_dir, board_date, generation_id,
                            _gate_proof)
    except ValueError as exc:
        return {"eventId": event_id, "market": None,
                "outcome": None, "odds": None, "specifier": "",
                "story_scores": {}, "confidence": 0.0,
                "evidence": "Hard gate withheld (%s) -- no pick."
                            % exc,
                "story": None, "story_market": None, "line": None,
                "final_p": None, "mode": "shadow", "fallback": False,
                "no_bet": True,
                "no_bet_reason_code": "hard_gate_withheld"}
    return _get_story_pick_impl(event_id, fixture_data, **kwargs)


def _get_story_pick_impl(event_id, fixture_data, mode=None, config=None,
                   config_path=None, env=None, engine_candidates=None,
                   engine_final_pick=None, **select_kwargs):
    """The Goal Verifier's per-fixture interface to the second engine.

    ``event_id``: the Sportradar eventId (``sr:match:<digits>``).
    ``fixture_data``: either the event dict itself (has "eventId" and
    "odds") or a bundle {"event":..., "fd_row":..., "last5":...,
    "enrichment":...}. Returns the pick dict documented in leg_to_pick
    (market/outcome/odds/specifier in engine shape, story_scores,
    confidence 0-100, evidence string). ``mode`` overrides the resolved
    config mode for this call ("live"|"shadow"; anything else fails
    closed to "shadow"). Amendment A1: ``engine_candidates`` (the
    engine's scored candidates, no pick yet) and ``engine_final_pick``
    are passed through to select_fixture, and the returned pick carries
    pick["story_verdict"] in the handoff shape. Never raises: on any
    failure it returns a no-bet-shaped pick with the error in the
    evidence string."""
    try:
        if isinstance(fixture_data, dict) and "event" in fixture_data:
            event = fixture_data.get("event") or {}
            fd_row = fixture_data.get("fd_row")
            last5 = fixture_data.get("last5")
            enrichment = fixture_data.get("enrichment")
        else:
            event = fixture_data or {}
            fd_row = select_kwargs.pop("fd_row", None)
            last5 = select_kwargs.pop("last5", None)
            enrichment = select_kwargs.pop("enrichment", None)
        if mode is None:
            mode, problems = resolve_story_mode(
                config=config, config_path=config_path, env=env)
        elif mode not in STORY_MODES:
            mode, problems = "shadow", [
                "explicit mode %r invalid -- fail-closed to shadow"
                % (mode,)]
        else:
            problems = []
        verdict = _select_fixture_impl(
            event, fd_row=fd_row, last5=last5, enrichment=enrichment,
            mode=mode, engine_candidates=engine_candidates,
            engine_final_pick=engine_final_pick, **select_kwargs)
        verdict["mode_problems"] = problems
        return leg_to_pick(event_id or event.get("eventId"), verdict)
    except Exception as exc:  # the verifier must never die on one fixture
        return {"eventId": event_id, "market": None, "outcome": None,
                "odds": None, "specifier": "", "story_scores": {},
                "confidence": 0.0,
                "evidence": "Story selector error (%s: %s) -- no pick."
                % (type(exc).__name__, exc),
                "story": None, "story_market": None, "line": None,
                "final_p": None, "mode": "shadow", "fallback": False,
                "no_bet": True, "no_bet_reason_code": "data_void"}


# --- Board runner + shadow recording ------------------------------------
def build_shadow_rows(picks, engine_verdicts_by_id=None, run_date=None):
    """Per-story shadow rows in story_shadow.py's row schema, for
    calibration (promotion / suspension / kill-switch inputs). One row
    per pick (no-bets included, story None -- they group under
    "unknown" and are never promoted). ``p`` is the story final_p,
    ``p_claimed`` the calibrated confidence (0-1), ``p_v3`` the engine
    verdict's raw_prob on the SAME fixture (the paired comparator;
    None when the engine verdict carries no raw_prob). ``outcome`` is
    None until the fixture is scored -- settlement fills it in
    (win/loss/push/half_win/half_loss). ``track`` is the run mode."""
    engine_verdicts_by_id = engine_verdicts_by_id or {}
    rows = []
    for pick in picks or []:
        eid = pick.get("eventId")
        eng = engine_verdicts_by_id.get(eid) or {}
        raw = eng.get("raw_prob")
        try:
            p_v3 = (float(raw) / 100.0) if raw is not None else None
        except (TypeError, ValueError):
            p_v3 = None
        rows.append({"eventId": eid, "story": pick.get("story"),
                     "track": pick.get("mode") or "shadow",
                     "p": pick.get("final_p"),
                     "p_v3": p_v3,
                     "p_claimed": ((pick.get("confidence") or 0.0) / 100.0
                                   if pick.get("confidence") is not None
                                   else None),
                     "odds": pick.get("odds"),
                     "outcome": None, "date": run_date})
    return rows


def write_story_picks(path, picks, run_date=None, mode=None, summary=None,
                      params_problems=None):
    """Write story_picks_<date>.json -- the verifier/board pick file.
    ``picks`` are the leg_to_pick dicts, in board order."""
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(),
           "selector_version": SELECTOR_VERSION,
           "module_version": MODULE_VERSION, "mode": mode,
           "run_date": run_date, "picks": picks,
           "n_picks": sum(1 for p in picks if not p.get("no_bet")),
           "n_no_bet": sum(1 for p in picks if p.get("no_bet")),
           "summary": summary or {},
           "params_problems": params_problems or []}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    return doc


def _atomic_write_json(path, doc):
    """Write a JSON doc atomically (tmp + replace), so a crash mid-write
    never leaves a half-written board file behind."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def merge_early_story_verdicts(main_path, early_path, out_dir=None,
                               run_date=None, allowed_ids=None):
    """Merge the early pass's story verdicts into the main run's.

    The 22:00 early pass runs this selector in LIVE mode on the
    early events and writes ``early_story/story_verdicts.json``; the
    main run writes ``story_verdicts.json``. When the main run's
    events.json already covers the early fixtures (the sweep re-add
    in merge_early_pass) the merge is a no-op -- every early verdict
    is already present. When it does not (7 Dec 2026: 9 of 11 early
    verdicts missing, merged by hand), the early-only verdicts are
    appended here. Main wins on overlap: an eventId present in both
    files keeps the main verdict, never duplicated (7 Dec: Rosario
    Central, CD Guadalajara).

    The merged board is rewritten, never patched in place:
    ``story_verdicts.json`` with the summary recomputed from the
    merged verdicts (main summary's provenance keys -- packet adapter
    flags, fd/last5 row counts -- are preserved; the counts,
    by-story table and concentration tripwire are recomputed, and an
    ``early_merged`` provenance block records what was added);
    ``story_benchmark.json`` recomputed from the merged verdicts
    (the price-only Top 40 is derived from the verdicts, so a stale
    benchmark would rank the main board only and could miss early
    legs); and ``story_picks_<date>.json`` regenerated from the
    merged verdicts when it exists, so picks and verdicts never
    disagree. ``story_shadow_rows_<date>.json`` is NOT rebuilt --
    it needs the engine verdicts only run_board holds -- so early
    fixtures do not contribute shadow rows; that is a calibration
    gap, not a board gap, and is reported, not hidden.

    A missing early file is a clean no-op (the early pass may not
    have run). A missing main file raises FileNotFoundError -- the
    caller just wrote it, so its absence means something is deeply
    wrong. A corrupt early file raises ValueError -- a half-merged
    board must never be written silently.

    Returns a report dict (counts, added/overlap eventIds, whether
    the picks file was rewritten).
    """
    with open(main_path, encoding="utf-8") as f:
        main_doc = json.load(f)
    main_verdicts = main_doc.get("verdicts") or []
    if not isinstance(main_verdicts, list):
        raise ValueError("main story file %s has no verdicts list"
                         % (main_path,))
    if not os.path.exists(early_path):
        return {"merged": False, "reason": "early story file missing",
                "n_main": len(main_verdicts), "n_early": 0,
                "n_added": 0, "n_overlap": 0, "added_ids": [],
                "overlap_ids": [], "benchmark_legs": None,
                "picks_rewritten": False}
    try:
        with open(early_path, encoding="utf-8") as f:
            early_doc = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError("early story file %s unreadable (%s: %s)"
                         % (early_path, type(exc).__name__, exc))
    early_verdicts = early_doc.get("verdicts") or []
    if not isinstance(early_verdicts, list):
        raise ValueError("early story file %s has no verdicts list"
                         % (early_path,))
    early_pass = early_doc.get("pass")
    if early_pass == "main":
        raise ValueError(
            "early story file %s carries main pass provenance; "
            "refusing to merge it as an early pass" % early_path)
    allowed = None
    if allowed_ids is not None:
        allowed = {str(x) for x in allowed_ids}
    # Unconditional phantom refusal in both passes: a priced,
    # stamped sr:match:11111111 verdict is excluded by name,
    # never merged and never kept from the main file either.
    excluded = [v["eventId"] for v in main_verdicts
                if isinstance(v, dict)
                and str(v.get("eventId") or "").startswith(
                    "sr:match:11111111")]
    main_verdicts = [v for v in main_verdicts
                     if not (isinstance(v, dict)
                             and str(v.get("eventId") or "")
                             .startswith("sr:match:11111111"))]
    main_ids = {v.get("eventId") for v in main_verdicts
                if isinstance(v, dict)}
    added, overlap = [], []
    for v in early_verdicts:
        if not isinstance(v, dict) or not v.get("eventId"):
            continue
        if v["eventId"] in main_ids:
            overlap.append(v["eventId"])
        elif str(v["eventId"]).startswith("sr:match:11111111"):
            # Placeholder fixture: a named exclusion at merge,
            # never a board record, priced market and bindable
            # stamp notwithstanding. It can never enter a slip.
            excluded.append(v["eventId"])
        elif allowed is not None and str(v["eventId"]) not in allowed:
            # An identity outside the lawful early universe is named
            # in excluded_ids with its reason, never appended.
            excluded.append(v["eventId"])
        else:
            added.append(v)
            main_ids.add(v["eventId"])
    board_record = _one_engine().board_record
    merged = [board_record(v) for v in list(main_verdicts) + added]
    date_tag = run_date or main_doc.get("run_date") or "undated"
    out = out_dir or os.path.dirname(os.path.abspath(main_path))
    summary = summarise_board(merged)
    main_summary = main_doc.get("summary") or {}
    for key, value in main_summary.items():
        if key not in summary:
            summary[key] = value
    summary["mode"] = main_doc.get("mode") or main_summary.get("mode")
    summary["early_merged"] = {
        "n": len(added), "eventIds": [v.get("eventId") for v in added],
        "n_overlap": len(overlap), "overlap_ids": sorted(overlap),
        "excluded_ids": excluded,
        "early_file": os.path.basename(early_path)}
    benchmark = build_price_only_top40(merged)
    summary["benchmark_legs"] = len(benchmark["legs"])
    picks = [leg_to_pick(v.get("eventId"), v) for v in merged]
    summary["n_picks"] = sum(1 for p in picks if not p.get("no_bet"))
    summary["n_no_bet"] = sum(1 for p in picks if p.get("no_bet"))
    _prov = _story_provenance(
        out, date_tag, "main",
        [v.get("eventId") for v in merged if isinstance(v, dict)],
        generation_id=main_doc.get("generation_id"))
    merged_doc = {"generated_at": datetime.now(timezone.utc).isoformat(),
                  "selector_version": SELECTOR_VERSION,
                  "mode": main_doc.get("mode"), "run_date": date_tag,
                  "verdicts": merged, "summary": summary,
                  "pass": "main"}
    if _prov.get("generation_id"):
        merged_doc["generation_id"] = _prov["generation_id"]
    if _prov.get("universe_fingerprint"):
        merged_doc["universe_fingerprint"] = _prov[
            "universe_fingerprint"]
    _atomic_write_json(os.path.join(out, "story_verdicts.json"),
                       merged_doc)
    _atomic_write_json(
        os.path.join(out, "story_benchmark.json"),
        {"generated_at": datetime.now(timezone.utc).isoformat(),
         "selector_version": SELECTOR_VERSION, "run_date": date_tag,
         **benchmark})
    picks_path = os.path.join(out, "story_picks_%s.json" % date_tag)
    picks_rewritten = False
    if os.path.exists(picks_path):
        with open(picks_path, encoding="utf-8") as f:
            picks_doc = json.load(f)
        write_story_picks(
            picks_path, picks, run_date=date_tag,
            mode=main_doc.get("mode"), summary=summary,
            params_problems=picks_doc.get("params_problems") or [])
        picks_rewritten = True
    return {"merged": True, "n_main": len(main_verdicts),
            "n_early": len(early_verdicts), "n_added": len(added),
            "n_overlap": len(overlap),
            "added_ids": [v.get("eventId") for v in added],
            "overlap_ids": sorted(overlap),
            "excluded_ids": excluded,
            "benchmark_legs": len(benchmark["legs"]),
            "picks_rewritten": picks_rewritten}


def _merge_stashed_early_story(out_dir, run_date, stash_path):
    """Merge a stashed pre-existing story file back into the main run's.

    D-56 (10 Dec 2026): the early pass writes ``story_verdicts.json``
    into the same run folder the main run later overwrites. Any
    early-only fixture (kicked off before the main sweep — 9 Dec 2026:
    Universitario v Alianza Lima, sr:match:77507664, 00:00 kickoff)
    loses its story verdict in the overwrite, and its report card then
    has no story line (121 lines for 122 verdicts). main() stashes the
    pre-existing file before run_board overwrites it; this helper
    merges its early-only verdicts back in (main wins on overlap)
    through merge_early_story_verdicts.

    Returns the merge report dict, or None when there is nothing to
    merge: no stash file, a stash from a different run_date (stale),
    or no early-only verdicts. A corrupt stash raises ValueError —
    the same contract as the explicit --merge-early-story path: a
    half-merged board must never be written silently.
    """
    main_path = os.path.join(out_dir, "story_verdicts.json")
    if not stash_path or not os.path.exists(stash_path):
        return None
    if not os.path.exists(main_path):
        return None
    with open(stash_path, encoding="utf-8") as f:
        stash_doc = json.load(f)
    if not isinstance(stash_doc, dict):
        raise ValueError("stashed story file %s is not a JSON object"
                         % (stash_path,))
    stash_date = stash_doc.get("run_date")
    want_date = run_date or os.path.basename(os.path.normpath(out_dir))
    refusal = {"merged": False, "n_main": None, "n_early": 0,
               "n_added": 0, "n_overlap": 0, "added_ids": [],
               "overlap_ids": [], "excluded_ids": [],
               "benchmark_legs": None, "picks_rewritten": False}
    if stash_date and want_date and stash_date != want_date:
        return dict(refusal,
                    reason="stash run_date %r != run date %r"
                           % (stash_date, want_date))
    stash_pass = stash_doc.get("pass")
    stash_generation = stash_doc.get("generation_id")
    main_generation = None
    early_generation = None
    try:
        import board_generation
        main_generation = board_generation.current_generation(
            out_dir, early=False)
        early_generation = board_generation.current_generation(
            out_dir, early=True)
    except Exception:
        main_generation = None
        early_generation = None
    if stash_pass == "main" or (
            stash_generation and main_generation
            and str(stash_generation) == str(main_generation)):
        return dict(refusal, reason="stash_refused_main_generation",
                    stash_pass=stash_pass,
                    stash_generation=stash_generation)
    if stash_pass and stash_pass != "early":
        return dict(refusal, reason="stash_refused_unknown_pass",
                    stash_pass=stash_pass)
    if stash_pass == "early" and early_generation \
            and stash_generation \
            and str(stash_generation) != str(early_generation):
        return dict(refusal,
                    reason="stash_refused_generation_mismatch",
                    stash_generation=stash_generation,
                    early_generation=early_generation)
    with open(main_path, encoding="utf-8") as f:
        main_doc = json.load(f)
    main_ids = {v.get("eventId") for v in (main_doc.get("verdicts") or [])
                if isinstance(v, dict)}
    early_only = [v for v in (stash_doc.get("verdicts") or [])
                  if isinstance(v, dict) and v.get("eventId")
                  and v["eventId"] not in main_ids]
    if not early_only:
        return None
    allowed = stash_doc.get("allowed_ids") or stash_doc.get(
        "universe_ids")
    return merge_early_story_verdicts(
        main_path, stash_path, out_dir=out_dir, run_date=run_date,
        allowed_ids=allowed)


def run_board(events, fd_by_id=None, last5_by_id=None,
              enrichment_by_id=None, out_dir=None, run_date=None,
              engine_verdicts_by_id=None, mode=None, config=None,
              config_path=None, env=None, devig_hook=None,
              devig_method=None, fallback_fn=None, m2=None,
              summary_extra=None, engine_candidates_by_id=None,
              engine_final_picks_by_id=None, generation_id=None):
    """LIVE board runner (NE2): the second engine over a whole board.

    Resolves the mode once (explicit ``mode`` beats config; a bad
    explicit mode fails closed to shadow), runs select_fixture per
    event, and writes, into ``out_dir`` when given:
      story_picks_<date>.json -- verifier pick file (this module's
        board-level output; lands next to verdicts.json in the run
        folder at landing time),
      story_verdicts.json + story_benchmark.json -- the shadow
        machinery, recorded in BOTH modes so calibration continues,
      story_shadow_rows_<date>.json -- per-story rows for
        story_shadow.py (promotion / suspension / kill-switch).
    Nothing is booked, no slip is built, no code is generated here.
    Raises nothing for a single bad fixture (select_fixture falls
    back per fixture). Returns {"verdicts", "picks", "rows",
    "benchmark", "summary", "mode", "params_problems"}.
    ``summary_extra`` (a dict, e.g. the CLI's packet-adapter flags)
    is merged into the summary written to every output file, so the
    run's provenance travels with the board, not just with stdout.
    Amendment A1: ``engine_candidates_by_id`` / ``engine_final_picks_by_id``
    are {eventId: candidates} / {eventId: final pick} dicts, passed
    per fixture to select_fixture so each verdict carries its
    story_verdict handoff (and the Stage 1 flag when the final pick is
    known)."""
    # Hard gate first, Peter 29 Dec 2026: no analysis without
    # AI Mode enrichment for all acquired fixtures. Missing
    # out folder fails closed before any fixture is analysed.
    if not out_dir:
        raise ValueError(
            "hard AI Mode enrichment gate blocks analysis: "
            "missing_run_folder count 1")
    from aimode_enrichment_owner import require_hard_gate
    proof = require_hard_gate(
        out_dir, "analysis", expected_board_date=run_date,
        expected_generation_id=generation_id)["proof"]
    fd_by_id = fd_by_id or {}
    last5_by_id = last5_by_id or {}
    enrichment_by_id = enrichment_by_id or {}
    if mode is None:
        mode, problems = resolve_story_mode(
            config=config, config_path=config_path, env=env)
    elif mode not in STORY_MODES:
        mode, problems = "shadow", [
            "explicit mode %r invalid -- fail-closed to shadow" % (mode,)]
    else:
        problems = []
    analyse_fixture = _one_engine().analyse_fixture
    verdicts, picks = [], []
    for event in events or []:
        eid = event.get("eventId")
        v = analyse_fixture(
            event, fd_row=fd_by_id.get(eid), last5=last5_by_id.get(eid),
            enrichment=enrichment_by_id.get(eid), devig_hook=devig_hook,
            devig_method=devig_method, fallback_fn=fallback_fn, m2=m2,
            mode=mode,
            engine_candidates=(engine_candidates_by_id or {}).get(eid),
            engine_final_pick=(engine_final_picks_by_id or {}).get(eid),
            _gate_proof=proof)
        v["mode_problems"] = problems
        verdicts.append(v)
        picks.append(leg_to_pick(eid, v))
    benchmark = build_price_only_top40(verdicts)
    summary = summarise_board(verdicts)
    summary["mode"] = mode
    summary["benchmark_legs"] = len(benchmark["legs"])
    summary["n_picks"] = sum(1 for p in picks if not p.get("no_bet"))
    summary["n_no_bet"] = sum(1 for p in picks if p.get("no_bet"))
    if summary_extra:
        summary.update(summary_extra)
    rows = build_shadow_rows(picks, engine_verdicts_by_id, run_date)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        date_tag = run_date or "undated"
        write_story_picks(
            os.path.join(out_dir, "story_picks_%s.json" % date_tag),
            picks, run_date=run_date, mode=mode, summary=summary,
            params_problems=problems)
        _prov = _story_provenance(
            out_dir, run_date, "main",
            [e.get("eventId") for e in (events or [])
             if isinstance(e, dict) and e.get("eventId")],
            generation_id=generation_id)
        write_story_verdicts(os.path.join(out_dir, "story_verdicts.json"),
                             verdicts, run_date=run_date, mode=mode,
                             summary=summary, pass_name="main",
                             generation_id=_prov["generation_id"],
                             universe_fingerprint=_prov[
                                 "universe_fingerprint"])
        write_story_benchmark(os.path.join(out_dir, "story_benchmark.json"),
                              benchmark, run_date=run_date)
        with open(os.path.join(
                out_dir, "story_shadow_rows_%s.json" % date_tag),
                "w", encoding="utf-8") as f:
            json.dump({"generated_at": datetime.now(timezone.utc).isoformat(),
                       "selector_version": SELECTOR_VERSION,
                       "mode": mode, "run_date": run_date,
                       "rows": rows}, f, indent=1, ensure_ascii=False)
    return {"verdicts": verdicts, "picks": picks, "rows": rows,
            "benchmark": benchmark, "summary": summary, "mode": mode,
            "params_problems": problems}


# ---------------------------------------------------------------- shadow harness
def run_shadow_board(events, fd_by_id=None, last5_by_id=None,
                     enrichment_by_id=None, out_dir=None, run_date=None,
                     devig_hook=None, devig_method=None, fallback_fn=None,
                     m2=None, generation_id=None):
    """Shadow harness (design SS7): run the selector over a whole board
    in parallel with the live v3 analysis. Picks are recorded as SHADOW
    -- never booked, never in slips, never in the report's selections
    (A7 discipline). Writes story_verdicts.json + story_benchmark.json
    into ``out_dir`` (a Shadow section in the run folder only) and
    returns the summary dict. Raises nothing for a single bad fixture
    (select_fixture already falls back per fixture). NE2: this harness
    stays SHADOW-ONLY (calibration / backtest entry point) -- it passes
    mode="shadow" explicitly, so a live config can never leak a shadow
    run into live mode. The live entry point is run_board()."""
    if not out_dir:
        raise ValueError(
            "hard AI Mode enrichment gate blocks analysis: "
            "missing_run_folder count 1")
    from aimode_enrichment_owner import require_hard_gate
    proof = require_hard_gate(
        out_dir, "analysis", expected_board_date=run_date,
        expected_generation_id=generation_id)["proof"]
    fd_by_id = fd_by_id or {}
    last5_by_id = last5_by_id or {}
    enrichment_by_id = enrichment_by_id or {}
    analyse_fixture = _one_engine().analyse_fixture
    verdicts = []
    for event in events:
        eid = event.get("eventId")
        v = analyse_fixture(
            event, fd_row=fd_by_id.get(eid), last5=last5_by_id.get(eid),
            enrichment=enrichment_by_id.get(eid), devig_hook=devig_hook,
            devig_method=devig_method, fallback_fn=fallback_fn, m2=m2,
            mode="shadow", _gate_proof=proof)
        v["mode"] = "shadow"
        verdicts.append(v)
    benchmark = build_price_only_top40(verdicts)
    summary = summarise_board(verdicts)
    summary["benchmark_legs"] = len(benchmark["legs"])
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        write_story_verdicts(os.path.join(out_dir, "story_verdicts.json"),
                             verdicts, run_date=run_date, mode="shadow")
        write_story_benchmark(os.path.join(out_dir, "story_benchmark.json"),
                              benchmark, run_date=run_date)
    return {"verdicts": verdicts, "benchmark": benchmark, "summary": summary}


def score_shadow(story_verdicts, results_by_id, v3_verdicts_by_id=None):
    """Score a shadow board once results exist. Per story: settled legs,
    hit rate vs claimed final_p, log-loss, Brier -- for the story selector
    AND for the live v3 path on the same fixtures (promotion test, SS7
    step 2: >= 50 settled legs AND log-loss win vs v3). Kill-switch
    check: a promoted story whose first-week hit rate falls > 5 pts
    below its claimed final_p is suspended (C8). ``results_by_id``:
    {eventId: {"won": bool}} for the story selection's market -- the
    caller grades via the settlement grader; this function only scores
    the probabilities. Returns the per-story table + promotion verdicts.
    """
    per_story = {}
    v3_ll, v3_n = 0.0, 0
    for v in story_verdicts:
        sel = v.get("selection")
        eid = v.get("eventId")
        res = (results_by_id or {}).get(eid)
        if not sel or res is None or res.get("won") is None:
            continue
        story = v.get("story") or "NO_BET"
        row = per_story.setdefault(
            story, {"n": 0, "won": 0, "final_p_sum": 0.0, "logloss": 0.0,
                    "brier": 0.0})
        p = clip(sel["final_p"], 1e-6, 1 - 1e-6)
        won = bool(res["won"])
        row["n"] += 1
        row["won"] += 1 if won else 0
        row["final_p_sum"] += sel["final_p"]
        row["logloss"] += -math.log(p if won else 1 - p)
        row["brier"] += (sel["final_p"] - (1.0 if won else 0.0)) ** 2
        v3 = (v3_verdicts_by_id or {}).get(eid)
        if v3 and v3.get("selection"):
            pv = clip(v3["selection"].get("final_p", v3["selection"].get(
                "p_win", 0.5)), 1e-6, 1 - 1e-6)
            v3_ll += -math.log(pv if won else 1 - pv)
            v3_n += 1
    out = {}
    for story, row in per_story.items():
        n = row["n"]
        hit = row["won"] / n if n else 0.0
        claimed = row["final_p_sum"] / n if n else 0.0
        ll = row["logloss"] / n if n else None
        out[story] = {
            "n": n, "hit_rate": round(hit, 4), "claimed_final_p": round(claimed, 4),
            "gap_pts": round((hit - claimed) * 100, 2),
            "logloss": round(ll, 4) if ll is not None else None,
            "brier": round(row["brier"] / n, 4) if n else None,
            "promotable": bool(n >= PROMOTION_MIN_N),
            "kill_switch": bool(n >= 20 and (claimed - hit) * 100 > KILL_SWITCH_GAP_PTS),
            "suspended": bool(n >= 100 and (claimed - hit) * 100 > KILL_SWITCH_GAP_PTS),
        }
    v3_avg = v3_ll / v3_n if v3_n else None
    for story, row in out.items():
        # Promotion needs >= 50 settled legs AND a log-loss win vs v3 on
        # the same fixtures (per-story log-loss is not split here -- the
        # board-level comparison is reported alongside; per-story
        # promotion uses the story's own log-loss vs the v3 log-loss on
        # the same story's fixtures when the caller supplies it).
        row["v3_logloss_board"] = round(v3_avg, 4) if v3_avg is not None else None
    return {"per_story": out, "v3_logloss": v3_avg, "v3_n": v3_n,
            "promotion_bar_n": PROMOTION_MIN_N,
            "family_bar_n": PROMOTION_MIN_N_FAMILY}


# ---------------------------------------------------------------- CLI
def load_previews_file(path):
    """preview_search file -> {eventId: {"rows": [...], "count": n}}.

    Accepted shapes (the preview step's file, rule 16):
      {"records": [preview_search record, ...]}    (status + count)
      {"searched_ok": {eventId: count}}            (counts only)
      {"previews": {eventId: [row, ...] | count}}
      {eventId: [row, ...] | count | {"count": n, "rows": [...]}}
    Rows are {title, source, url, summary, retrieved_at} dicts (bare
    strings become {"title": ...}). Count-only fixtures keep
    rows=[] -- the citation labels them count-only; no preview fact
    is invented from a count. The preview_status stamp travels with
    the count: a searched_ok zero is a searched zero, and a
    not-attempted record keeps its status and note (17 Dec 2026:
    the stamp was dropped here and 83/83 verdicts shipped without
    one). Unreadable file -> {} (the run continues; the verdict is
    stamped not-attempted and the checklist WARNs)."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    # Merge per fixture, never overwrite: the cron file carries
    # rows AND searched_ok counts together, and letting the rows
    # dict replace the count read every count-only fixture (rows
    # not persisted) as 0 found -- 4 of the 6 verdict zeros on
    # 17 Dec 2026, named as mismatches on the night board
    # (PR #612). Count priority: searched_ok, then a record/dict
    # count, then the rows actually persisted. Rows: longest list
    # wins. Status/note ride from the record whatever else joins.
    slots = {}

    def _slot(eid):
        return slots.setdefault(str(eid), {
            "rows": [], "count": None, "count_rank": -1,
            "status": None, "note": None})

    def _valid_count(value):
        if isinstance(value, (int, float)) \
                and not isinstance(value, bool) \
                and math.isfinite(value) and value >= 0:
            return int(value)
        return None

    def _rows(value):
        if not isinstance(value, list):
            return []
        return [r if isinstance(r, dict) else {"title": str(r)}
                for r in value if r]

    def _offer(eid, rows=None, count=None, rank=-1, status=None,
               note=None):
        slot = _slot(eid)
        if rows and len(rows) > len(slot["rows"]):
            slot["rows"] = rows
        valid = _valid_count(count)
        if valid is not None and rank > slot["count_rank"]:
            slot["count"], slot["count_rank"] = valid, rank
        if status and not slot["status"]:
            slot["status"] = status
        if note and not slot["note"]:
            slot["note"] = note

    def _offer_value(eid, val, rank):
        if isinstance(val, list):
            _offer(eid, rows=_rows(val))
        elif isinstance(val, dict):
            _offer(eid, rows=_rows(val.get("rows")
                                   or val.get("previews")),
                   count=val.get("count", val.get(
                       "n", val.get("found",
                                    val.get("previews_found")))),
                   rank=rank,
                   status=val.get("preview_status")
                   or val.get("status"),
                   note=val.get("preview_note") or val.get("note"))
        else:
            _offer(eid, count=val, rank=rank)

    if isinstance(doc.get("records"), list):
        for rec in doc["records"]:
            if isinstance(rec, dict) and rec.get("eventId"):
                _offer_value(rec["eventId"], rec, rank=2)
    if isinstance(doc.get("previews"), dict):
        for eid, val in doc["previews"].items():
            _offer_value(eid, val, rank=1)
    if isinstance(doc.get("searched_ok"), dict):
        for eid, val in doc["searched_ok"].items():
            # searched_ok means the search ran: it outranks rows
            # and a stale not-attempted stamp, and its zero is a
            # searched zero.
            if _valid_count(val) is not None:
                slot = _slot(eid)
                slot["status"] = "searched"
                _offer(eid, count=val, rank=3)
    if not slots:
        for eid, val in doc.items():
            if isinstance(val, (int, float, list, dict)):
                _offer_value(eid, val, rank=1)
    out = {}
    for eid, slot in slots.items():
        status, count = slot["status"], slot["count"]
        if str(status or "").startswith("not-attempted") \
                or status == "search-error":
            # Preserve the None count: 0 would claim a searched
            # absence that never happened.
            count = None
        elif count is None:
            count = len(slot["rows"]) if slot["rows"] else None
            if count is None and not status:
                continue
        entry = {"rows": slot["rows"], "count": count}
        if status:
            entry["status"] = status
        if slot["note"]:
            entry["note"] = slot["note"]
        out[eid] = entry
    return out


def main(argv=None):
    """CLI: python3 story_selector.py events.json [--football-data f]
    [--last5 f] [--enrichment f] [--out dir] [--date YYYY-MM-DD]
    [--devig-method default|oo_epc] [--live] [--shadow] [--config f].
    Mode resolves from --live/--shadow, else story_params.json, else the
    default (live after landing -- NE2); a bad mode fails closed to
    shadow. Writes story_picks_<date>.json + story_verdicts.json +
    story_benchmark.json + story_shadow_rows_<date>.json, then merges
    the early pass's story verdicts from
    <out>/early_story/story_verdicts.json when present (main wins on
    overlap; see merge_early_story_verdicts). A pre-existing
    story_verdicts.json in <out> (the early pass's output, same path
    the main run overwrites) is stashed first and its early-only
    verdicts merged back in afterwards (D-56). Never touches
    live files, crons, or the plan doc.
    Option E acquisition wiring: the per-fixture packets are built
    with the NE2 packet adapter (fd rows, last-5, enrichment) when it
    is available; --last5, when given, still wins over the
    adapter-built last-5."""
    import argparse
    ap = argparse.ArgumentParser(description="GOAT AI story selector (B1, NE2 live)")
    ap.add_argument("events")
    ap.add_argument("--football-data", default=None)
    ap.add_argument("--last5", default=None)
    ap.add_argument("--enrichment", default=None)
    ap.add_argument("--previews", default=None,
                    help="preview_search_<date>.json (rule-16 rows "
                         "and/or searched counts per eventId); "
                         "default: preview_search_<date>.json "
                         "beside the events file when it exists")
    ap.add_argument("--out", default=".")
    ap.add_argument("--date", default=None)
    ap.add_argument("--generation", default=None)
    ap.add_argument("--devig-method", default=None,
                    choices=[None, "oo_epc"])
    ap.add_argument("--live", action="store_true",
                    help="run in live mode (second engine)")
    ap.add_argument("--shadow", action="store_true",
                    help="run in shadow mode (calibration only)")
    ap.add_argument("--config", default=None,
                    help="path to story_params.json (default: next to this module)")
    ap.add_argument("--merge-early-story", default=None,
                    help="path to the early pass's story_verdicts.json "
                    "to merge after the main run (default: "
                    "<out>/early_story/story_verdicts.json)")
    ap.add_argument("--no-merge-early", action="store_true",
                    help="skip the early story merge after the main run")
    args = ap.parse_args(argv)
    from aimode_enrichment_owner import hard_gate
    gate = hard_gate(
        args.out, expected_board_date=args.date,
        expected_generation_id=args.generation)
    if not gate["ready"]:
        print("WITHHELD: hard AI Mode enrichment gate blocks "
              "analysis: %s" % "; ".join(gate["blockers"][:20]))
        return 2
    with open(args.events, encoding="utf-8") as f:
        events = json.load(f)
    if isinstance(events, dict):
        events = events.get("events", [])
    def _load(path):
        if not path:
            return {}
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    fd = _load(args.football_data)
    last5 = _load(args.last5)
    enr = _load(args.enrichment)
    # Rule-16 previews (audit 14 Dec wiring): the preview step's
    # file reaches the selector -- rows when persisted, searched
    # counts otherwise -- instead of the adapter's hard-coded [].
    _pv_path = args.previews
    if not _pv_path and args.date:
        _cand = os.path.join(os.path.dirname(
            os.path.abspath(args.events)),
            "preview_search_%s.json" % args.date)
        if os.path.exists(_cand):
            _pv_path = _cand
    _previews_by_eid = load_previews_file(_pv_path) if _pv_path else {}
    if isinstance(fd, list):
        fd = {r.get("eventId"): r for r in fd if isinstance(r, dict)}
    if isinstance(last5, list):
        last5 = {r.get("eventId"): r for r in last5 if isinstance(r, dict)}
    if isinstance(enr, list):
        enr = {r.get("eventId"): r for r in enr if isinstance(r, dict)}
    # --- Option E acquisition wiring (3 Dec 2026) ----------------------
    # The raw run files do not carry the shapes build_features consumes:
    # football_data.json is {"blocks": {eventId: block}} (the old code
    # passed the whole document as fd_by_id, so fd_row was None on
    # every fixture); last5.json is never produced by the pipeline;
    # enrichment_v2.json is keyed by eventId with the packet nested
    # inside. Build the per-fixture packets with the NE2 packet
    # adapter when it is available: fd rows (venue-split season
    # rates), last-5 (goal-timing + count rates), and the enrichment
    # dict (injuries / previews / lineups) with the goal-timing halves
    # carried through for the lambda rates and the D19 gate. An
    # explicit --last5 file still wins when given. Without the adapter
    # the run falls back to the raw shapes (the "blocks" document is
    # unwrapped below; build_features normalises a raw fd block).
    _adapter_problems = []
    if isinstance(fd, dict) and isinstance(fd.get("blocks"), dict):
        fd = fd["blocks"]
    _fd_blocks = fd if isinstance(fd, dict) else {}
    _enr_by_id = enr if isinstance(enr, dict) else {}
    _adapter_used = False
    if _PACKET_ADAPTER_AVAILABLE and (_fd_blocks or _enr_by_id):
        try:
            _event_ids = [e.get("eventId") for e in events
                          if isinstance(e, dict)]
            fd = {eid: fd_row_for(_fd_blocks.get(eid),
                                  _enr_by_id.get(eid))
                  for eid in _event_ids}
            if not args.last5:
                last5 = {eid: last5_for(_enr_by_id.get(eid))
                         for eid in _event_ids}
            _enr_merged = {}
            for eid in _event_ids:
                _raw = _enr_by_id.get(eid) or {}
                _merged = enrichment_for(_raw)
                # Carry the raw half-level data through: build_features
                # reads goal-timing halves for the lambda rates, the
                # h1 share and the D19 state gate.
                if isinstance(_raw, dict):
                    if _raw.get("goal_timing_halves") is not None:
                        _merged["goal_timing_halves"] = _raw.get(
                            "goal_timing_halves")
                    if _raw.get("non_goal_rates") is not None:
                        _merged["non_goal_rates"] = _raw.get(
                            "non_goal_rates")
                _enr_merged[eid] = _merged
            for _eid, _pv in _previews_by_eid.items():
                _slot = _enr_merged.setdefault(_eid, {})
                if isinstance(_slot, dict):
                    _slot["previews"] = _pv["rows"]
                    _slot["previews_found"] = (None if str(
                        _pv.get("status") or "").startswith(
                        "not-attempted") else _pv["count"])
                    if _pv.get("status"):
                        _slot["preview_status"] = _pv["status"]
                    if _pv.get("note"):
                        _slot["preview_note"] = _pv["note"]
            enr = _enr_merged
            _adapter_used = True
        except Exception as exc:  # adapter failure never kills the run
            _adapter_problems.append(
                "packet adapter failed (%s: %s) -- falling back to the "
                "raw file shapes" % (type(exc).__name__, exc))
            fd = _fd_blocks
            enr = _enr_by_id
    if _previews_by_eid and not _adapter_used:
        if not isinstance(enr, dict):
            enr = {}
        for _eid, _pv in _previews_by_eid.items():
            _slot = enr.setdefault(_eid, {})
            if isinstance(_slot, dict):
                _slot["previews"] = _pv["rows"]
                _slot["previews_found"] = (None if str(
                    _pv.get("status") or "").startswith(
                    "not-attempted") else _pv["count"])
                if _pv.get("status"):
                    _slot["preview_status"] = _pv["status"]
                if _pv.get("note"):
                    _slot["preview_note"] = _pv["note"]
    mode = None
    if args.live and args.shadow:
        ap.error("--live and --shadow are mutually exclusive")
    if args.live:
        mode = "live"
    elif args.shadow:
        mode = "shadow"
    # --- Preserve the early pass's story verdicts (D-56, 10 Dec 2026) --
    # The early pass writes story_verdicts.json into the same run
    # folder; the main run overwrites it below. Stash the pre-existing
    # file now, so its early-only verdicts can be merged back in after
    # run_board (see _merge_stashed_early_story). The stash is a temp
    # file outside the run folder and is removed in the finally below,
    # whatever happens next.
    stash_path = None
    main_story_path = os.path.join(args.out, "story_verdicts.json")
    if os.path.exists(main_story_path):
        stash_fd, stash_path = tempfile.mkstemp(
            prefix="story_verdicts_early_", suffix=".json")
        os.close(stash_fd)
        shutil.copyfile(main_story_path, stash_path)
    try:
        result = run_board(events, fd_by_id=fd, last5_by_id=last5,
                           enrichment_by_id=enr, out_dir=args.out,
                           run_date=args.date, mode=mode,
                           generation_id=args.generation,
                           config_path=args.config,
                           devig_method=args.devig_method,
                           summary_extra={
                               "packet_adapter": _adapter_used,
                               "packet_adapter_problems": _adapter_problems,
                               "fd_rows": sum(1 for v in (fd or {}).values()
                                              if v),
                               "last5_rows": sum(
                                   1 for v in (last5 or {}).values() if v),
                               "previews_file": _pv_path,
                               "previews_fixtures": len(
                                   _previews_by_eid)})
        print(json.dumps(result["summary"], indent=1))
        # --- Early-pass story merge (7 Dec 2026 fix) ----------------------
        # The early pass's story verdicts live in
        # <out>/early_story/story_verdicts.json; any verdict the main run
        # did not produce (its events.json missed the fixture) is merged
        # in here, main winning on overlap. A missing early file is a
        # clean no-op; a corrupt one fails the run loudly -- a board
        # missing early verdicts must never be delivered silently.
        if not args.no_merge_early:
            early_path = args.merge_early_story or os.path.join(
                args.out, "early_story", "story_verdicts.json")
            try:
                merge_report = merge_early_story_verdicts(
                    os.path.join(args.out, "story_verdicts.json"),
                    early_path, out_dir=args.out, run_date=args.date)
            except (OSError, ValueError) as exc:
                print("EARLY STORY MERGE FAILED: %s" % (exc,),
                      file=sys.stderr)
                return 1
            print(json.dumps({"early_story_merge": merge_report}, indent=1))
        # --- Stashed early story merge (D-56) ---------------------------
        # The pre-existing file stashed above is the early pass's
        # output (same path the main run just overwrote). Merge its
        # early-only verdicts back in; main wins on overlap.
        if stash_path is not None:
            try:
                stash_report = _merge_stashed_early_story(
                    args.out, args.date, stash_path)
            except (OSError, ValueError) as exc:
                print("EARLY STORY STASH MERGE FAILED: %s" % (exc,),
                      file=sys.stderr)
                return 1
            if stash_report is not None:
                print(json.dumps({"early_story_stash_merge": stash_report},
                                 indent=1))
    finally:
        if stash_path is not None:
            try:
                os.remove(stash_path)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    # Standalone selector entry deleted 19 Dec 2026 (Q8 one-engine).
    # Fail loudly, never silently: a stale cron body must surface.
    print("story_selector.py is internal maths only. "
          "Run files/one_engine.py with the same arguments.",
          file=sys.stderr)
    sys.exit(2)
