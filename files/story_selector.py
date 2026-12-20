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
except ImportError:  # pragma: no cover - register lands with this file
    _classify_market = None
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
    from game_state_priors import state_adjusted_half_probs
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
MIN_VENUE_N = 5           # CONTRACT value -- see findings entry B1-F1 below
MIN_PLAYED = 5            # ORACLE min_played -- flag threshold in GOAT AI
SHRINK_K = 6              # shrunk_rate k (hfpts_cs_model.py SHRINK_N)
ELO_MIN_N = 5             # Elo blend needs n >= 5 rated games
H1_SHARE = 0.45           # half_tensor default first-half share
RHO_M0 = -0.13            # M0 Dixon-Coles rho (missing cs_model.json -> M0)
GRID_MAX_GOALS = 10       # 11x11 grid
# NE31 (2 Dec 2026): BAND_FLOOR = 1.01, BAND_CAP = 5.00 and
# TOP_MIN_ODDS = 1.19 are DELETED — dead constants (defined, never
# used anywhere) that were odds bounds on the HFPTS price band and the
# price-only Top-40 listing. PIVOT_MIN_PROB = 0.55 is deleted too
# (dead in this module; story_validator.py keeps its own, live one).
LOWVAR_MAX_ODDS = 1.55    # rule 19 -- feeds lowvar_score ONLY (the
LOWVAR_MIN_PROB = 0.65    # LowVar score component, NE30's scope); no
                          # selection or eligibility use remains after NE31.
ARBITRATION_LEAD = 0.10   # arbitrate: lead < 0.10 -> second story may lead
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

# Interim band-discount map (plan SS15, approved 1 Dec 2026; fitted on the
# mechanical Poisson model, NOT on GOAT AI's own picks -- interim only,
# replaced by a fitted calibration after 30 scored days). Keyed by the band
# of the implied probability; value is the discount in probability points.
BAND_DISCOUNT = [
    (0.10, 0.33), (0.20, 0.23), (0.30, 0.18), (0.40, 0.15),
    (0.50, 0.11), (0.60, 0.11), (0.70, 0.09), (0.80, 0.12),
    (1.01, 0.12),
]

# ORACLE core.py:134 -- the Shin insider-share cap (patch P-E5-B1-4).
SHIN_Z_MAX = 0.35
# the denominator of story-signal ratios (1.0 = typical) and as league-mean
# fallbacks on the thin-data path.
LEAGUE_DEFAULTS = {
    "goals_home": 1.45, "goals_away": 1.20, "corners": 4.75,
    "shots": 12.5, "sot": 4.3, "fouls": 11.5, "cards": 2.1,
    "offsides": 2.0,
}
LEAGUE_TYPICAL_TOTAL = {
    "goals": 2.65, "corners": 9.50, "cards": 4.20, "shots": 25.0,
    "fouls": 23.0, "offsides": 4.0,
}

# Negative-binomial variance ratios (var = mu * VR). Corners 1.1856 is
# measured (Yip et al. 2021, arXiv:2112.13001 -- 20,190 matches, 90 leagues;
# goals 1.0396, i.e. goals are ~Poisson, corners are overdispersed). The
# other families are starting values, tunable only via the A4 gate.
COUNT_VARIANCE_RATIO = {
    "corners": 1.1856, "cards": 1.30, "shots": 1.25,
    "fouls": 1.20, "offsides": 1.15,
}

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
COUNT_MODEL = "nb"  # "nb" (step 1, live) | "geo_poisson" (step 2, scored)
CORNERS_VR_START = 1.1856  # Yip et al. 2021 measured variance/mean
CORNERS_MARKET_BLEND_W = 0.20  # cross-market odds input weight (paper)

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
TIME_DECAY_XI = 0.002  # per day; half-life ln(2)/0.002 ~= 347 days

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

# Combined-score weights (rule 22): Edge 40 / Confidence 20 / Data 15 /
# LowVar 15 / News 10. Edge is a RANKING input, never a filter (rule 21).
W_EDGE, W_CONF, W_DATA, W_LOWVAR, W_NEWS = 40.0, 20.0, 15.0, 15.0, 10.0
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
def norm_cdf(x):
    """Standard normal CDF (ORACLE `percentile` normal approximation)."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def poisson_pmf(k, lam):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam + k * math.log(lam) - math.lgamma(k + 1))


def binom_pmf(k, n, p):
    if n < 0 or k < 0 or k > n:
        return 0.0
    if p <= 0:
        return 1.0 if k == 0 else 0.0
    if p >= 1:
        return 1.0 if k == n else 0.0
    return (math.exp(math.lgamma(n + 1) - math.lgamma(k + 1)
                     - math.lgamma(n - k + 1)
                     + k * math.log(p) + (n - k) * math.log(1 - p)))


def nb_pmf(k, mu, var_ratio):
    """Negative-binomial pmf with mean mu and var = mu * var_ratio.

    ORACLE ``_nb_vec`` (hfpts_stats_story.py:507-510) is the NB pmf with a
    fitted dispersion; here the dispersion is parameterised by the measured
    variance ratio so the research grounding (Yip 2021) is explicit:
    r = mu / (VR - 1), p = r / (r + mu), P(k) = C(k+r-1, k) p^r (1-p)^k.
    A Poisson is the VR -> 1 limit (goals, VR 1.0396, stay near-Poisson).
    """
    if mu <= 0:
        return 1.0 if k == 0 else 0.0
    vr = max(var_ratio, 1.0001)
    r = mu / (vr - 1.0)
    p = r / (r + mu)
    return math.exp(math.lgamma(k + r) - math.lgamma(r) - math.lgamma(k + 1)
                    + r * math.log(p) + k * math.log(1 - p))


def clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def time_weight(days_ago, xi=TIME_DECAY_XI):
    """Exponential time weight w(dt) = exp(-xi * dt), dt in days.

    P1 grid point (Pitcan 2026, confirmed in the full text): xi = 0.002/day
    (half-life ~347 days). Starting grid point for the A8 fit; not wired
    into live rate weighting yet (the packet's last-5 sequences carry no
    dates -- see the TIME_DECAY_XI note above)."""
    if days_ago is None:
        return 1.0
    return math.exp(-xi * max(0.0, float(days_ago)))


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
def devig_proportional(odds):
    """p_i = q_i / sum(q), q_i = 1/odds_i. Assumption-light reference."""
    q = [1.0 / o for o in odds]
    s = sum(q)
    return [x / s for x in q]


def devig_power(odds):
    """p_i = q_i ** k with k solved (bisection) so sum(p) == 1, k > 1.

    Longshots give up more of the vig than favourites -- the
    favourite-longshot-aware correction. Always returns valid probabilities.
    """
    q = [1.0 / o for o in odds]
    if sum(q) <= 1.0:
        return devig_proportional(odds)
    lo, hi = 1.0, 10.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if sum(x ** mid for x in q) > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    return [x ** k for x in q]


def devig_shin(odds):
    """Shin (1992) insider-trading model, solved for z by bisection.

    p_i = (sqrt(z^2 + 4(1-z) q_i^2 / S) - z) / (2(1-z)), z solved so the
    p_i sum to 1. For a two-outcome market Shin == additive. Loads the
    margin onto the longshot (protection against informed money).
    z is CAPPED at SHIN_Z_MAX = 0.35 per ORACLE core.py:134 (patch
    P-E5-B1-4): without the cap, heavy-overround books solve to z -> 1
    and the probabilities collapse onto the longest shot. When the root
    lies beyond the cap, the capped z is used and renormalised (E5's
    documented fallback; the cap binds only on very heavy overrounds).
    """
    q = [1.0 / o for o in odds]
    s = sum(q)
    if s <= 1.0:
        return devig_proportional(odds)

    def probs(z):
        if z >= 1.0:
            return None
        out = []
        for qi in q:
            disc = z * z + 4.0 * (1.0 - z) * qi * qi / s
            out.append((math.sqrt(max(disc, 0.0)) - z) / (2.0 * (1.0 - z)))
        return out

    def gap(z):
        return sum(probs(z)) - 1.0

    if gap(0.0) <= 0:
        return devig_proportional(odds)
    if gap(SHIN_Z_MAX) > 0:
        out = probs(SHIN_Z_MAX)
        tot = sum(out)
        return [x / tot for x in out] if tot > 0 else devig_proportional(odds)
    lo, hi = 0.0, SHIN_Z_MAX
    # sum(probs(z)) decreases as z increases; find z with sum == 1.
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if gap(mid) > 0:
            lo = mid
        else:
            hi = mid
    z = 0.5 * (lo + hi)
    out = probs(z)
    tot = sum(out)
    return [x / tot for x in out] if tot > 0 else devig_proportional(odds)


def legacy_devig_market(odds, market_kind="two_way"):
    """The pre-P3 ORACLE mapping (``hfpts_devig.devig_market``):
    proportional for two-way / multi-winner, Shin for three-way, power
    for many-way. The comparison arm of the per-family validation and
    the fallback a family reverts to if OO-EPC loses on scored GOAT AI
    fixtures (see devig_method_for_family / set_family_devig_method).
    NOT the default."""
    if not odds or any(o is None or o <= 1.0 for o in odds):
        return None
    if len(odds) == 2 or market_kind == "two_way":
        return devig_proportional(odds)
    if len(odds) == 3 or market_kind == "three_way":
        return devig_shin(odds)
    return devig_power(odds)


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


def implied_prob(odds):
    return 1.0 / odds if odds and odds > 0 else None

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
def shrunk_rate(v, n, lg, k=SHRINK_K):
    """(v*n + lg*k) / (n+k) -- shrinkage toward the league mean.

    Research grounding: partial pooling is the standard small-sample fix;
    with n = 5 venue matches and k = 6 the league mean still carries ~55%
    of the weight, which is exactly the protection rule 20 wants against
    raw per-game averages on n = 1 samples.
    """
    return (v * n + lg * k) / (n + k)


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


def count_lambda(att, dfn, league_mean):
    """Goals-model lambda from shrunk attack x shrunk defence / league mean
    (the lam_mult shape of the old method)."""
    return max(0.05, att * dfn / league_mean)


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
    stats = event.get("stats") or {}
    external = event.get("external") or {}
    coverage = event.get("statscoverage") or {}
    fd_row = fd_row or {}
    last5 = last5 or {}
    enrichment = enrichment or {}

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
    feats["xg_present"] = bool(coverage.get("xg_present")) or (
        xg_home is not None or xg_away is not None)
    # D-26 (E9 provenance weighting): FotMob publishes measured (real)
    # xG unless the block records another kind (``xg_kind``). Each
    # side blends at its own weight; the pair counts as real only
    # when BOTH sides are real, so the single reported weight
    # (``xg_w_used``) is the pair weight (the weaker side). An absent
    # side weighs 0.0 and simply does not blend — the goals rate
    # stands. The old hardcoded 0.5 (the legacy ORACLE sidecar
    # weight) is gone: real xG now blends at 1.0.
    _xg_kind = fotmob.get("xg_kind")
    _home_cls = (xg_provenance.classify_xg(source="fotmob", kind=_xg_kind)
                 if xg_home is not None else None)
    _away_cls = (xg_provenance.classify_xg(source="fotmob", kind=_xg_kind)
                 if xg_away is not None else None)
    feats["xg_w_home"] = _home_cls["weight"] if _home_cls else 0.0
    feats["xg_w_away"] = _away_cls["weight"] if _away_cls else 0.0
    feats["xg_home_kind"] = _home_cls["kind"] if _home_cls else "none"
    feats["xg_away_kind"] = _away_cls["kind"] if _away_cls else "none"
    # The single reported weight is the pair weight (the weaker side)
    # when both sides are present; when only one side has xG it is
    # that side's weight, and xg_pair_complete says the pair is
    # partial — the present side still blends at its own weight, the
    # absent side simply does not blend.
    if _home_cls is not None and _away_cls is not None:
        _pair = xg_provenance.classify_xg_pair(_home_cls, _away_cls)
        feats["xg_kind"] = _pair["kind"]
        feats["xg_w_used"] = _pair["weight"]
        feats["xg_pair_complete"] = True
    elif _home_cls is not None or _away_cls is not None:
        _one = _home_cls or _away_cls
        feats["xg_kind"] = _one["kind"]
        feats["xg_w_used"] = _one["weight"]
        feats["xg_pair_complete"] = False
    else:
        feats["xg_kind"] = "none"
        feats["xg_w_used"] = 0.0
        feats["xg_pair_complete"] = False
    feats["xg_source"] = "fotmob" if (_home_cls or _away_cls) else "none"
    # Football-data HxG/AxG fallback (rule 20: FotMob first, then
    # football-data where covered). The packet block carried these
    # season rates for weeks while build_features read xG only from
    # FotMob, so verdicts stamped xg_kind none on every fixture.
    # Season rates are already per-game. Blend weight is capped at
    # 0.5: the goals rates beside them are the same feed's season
    # rates, so full weight would double-count one source. Missing
    # xG stays neutral: weight 0, goals rates stand, board unblocked.
    _fd_xg = None
    if xg_home is None and xg_away is None:
        for _src in (fd_row, event.get("football_data") or {}):
            if isinstance(_src, dict) and isinstance(
                    _src.get("xg"), dict):
                _fd_xg = _src["xg"]
                break
    if _fd_xg:
        _fh = _num(_fd_xg.get("home_season_xg_for"))
        _fhc = _num(_fd_xg.get("home_season_xg_against"))
        _fa = _num(_fd_xg.get("away_season_xg_for"))
        _fac = _num(_fd_xg.get("away_season_xg_against"))
        if _fh is not None or _fa is not None:
            _cls = xg_provenance.classify_xg(
                source=_fd_xg.get("xg_src") or "football-data",
                kind=_fd_xg.get("xg_kind") or "real")
            _w = min(_cls["weight"], 0.5)
            if _fh is not None:
                feats["xg_home_pg"] = _fh
                feats["xg_home_conc_pg"] = _fhc
                feats["xg_w_home"] = _w
                feats["xg_home_kind"] = _cls["kind"]
                played_h = played_h or _num(
                    (fd_row.get("home") or {}).get("venue_n")) or 8
            if _fa is not None:
                feats["xg_away_pg"] = _fa
                feats["xg_away_conc_pg"] = _fac
                feats["xg_w_away"] = _w
                feats["xg_away_kind"] = _cls["kind"]
                played_a = played_a or _num(
                    (fd_row.get("away") or {}).get("venue_n")) or 8
            feats["xg_kind"] = _cls["kind"]
            feats["xg_w_used"] = _w
            feats["xg_pair_complete"] = bool(
                _fh is not None and _fa is not None)
            feats["xg_source"] = "football-data"
            feats["xg_present"] = True
    feats["xg_src"] = feats["xg_source"]
    feats["xg_share"] = (1.0 if feats.get("xg_pair_complete") else
                         0.5 if feats["xg_source"] != "none" else 0.0)
    if xg_home is not None and played_h:
        feats["xg_home_pg"] = xg_home / played_h
        feats["xg_home_conc_pg"] = (xg_home_c or 0.0) / played_h
    if xg_away is not None and played_a:
        feats["xg_away_pg"] = xg_away / played_a
        feats["xg_away_conc_pg"] = (xg_away_c or 0.0) / played_a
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
                      l5_val, l5_n, league, label):
        for key in fd_keys:
            v = _num(fd_block.get(key))
            if v is not None:
                return v, "football-data", int(
                    _num(fd_block.get("n"))
                    or _num(fd_block.get("venue_n"))
                    or _num(fd_block.get("matches")) or 0)
        if xg_val is not None:
            return xg_val, "fotmob-xg", int(xg_n or 0)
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
              league_total=None):
        value, source, n = _resolve_rate(
            fd_block, fd_keys, xg_val, xg_n, gth_val, gth_n,
            l5_val, l5_n, league, label)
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
        lg_h, "home attack", field="goals_for_pg", league_total=lg_total)
    feats["da"], feats["da_src"], feats["n_da"] = _rate(
        fd_away, ("def_away", "defence_away", "goals_against_away", "ga_away"),
        feats.get("xg_away_conc_pg"), played_a,
        _gth_a["goals_against"], _gth_a["matches"],
        _num(l5a.get("goals_against")), _num(l5a.get("n")),
        lg_h, "away defence", field="goals_against_pg", league_total=lg_total)
    feats["aa"], feats["aa_src"], feats["n_aa"] = _rate(
        fd_away, ("att_away", "attack_away", "goals_for_away", "gf_away"),
        feats.get("xg_away_pg"), played_a,
        _gth_a["goals_for"], _gth_a["matches"],
        _num(l5a.get("goals_for")), _num(l5a.get("n")),
        lg_a, "away attack", field="goals_for_pg", league_total=lg_total)
    feats["dh"], feats["dh_src"], feats["n_dh"] = _rate(
        fd_home, ("def_home", "defence_home", "goals_against_home", "ga_home"),
        feats.get("xg_home_conc_pg"), played_h,
        _gth_h["goals_against"], _gth_h["matches"],
        _num(l5h.get("goals_against")), _num(l5h.get("n")),
        lg_a, "home defence", field="goals_against_pg", league_total=lg_total)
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
    _cc = feats["counts"]["corners"]
    if True:
        _ngr = (enrichment or {}).get("non_goal_rates") or {}
        _lx = {}
        for _side in ("home", "away"):
            _blk = ((_ngr.get(_side) or {}).get("corners_lastxextended")
                    or {})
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
                _fb = ((_ngr.get(_side) or {}).get(
                    "season_average_fallback") or {})
                _ck = (_fb.get("corner_kicks") or {}) if isinstance(
                    _fb, dict) else {}
                _season[_side] = _ck
            if all(_num(_season[s].get("avg")) is not None
                   for s in ("home", "away")):
                for _side in ("home", "away"):
                    _raw = _num(_season[_side]["avg"])
                    _n = int(_num(_season[_side].get("matches")) or 0)
                    _cc[_side] = shrunk_rate(_raw, _n, _lg_c, k=15)
                    _cc["n_" + _side] = _n
                    _cc["src_" + _side] = "season_average"
                    _cc["raw_" + _side] = round(_raw, 3)
                feats["corners_mu_source"] = "season_average"
    if feats["corners_mu_source"] is None and min(
            _cc["n_home"], _cc["n_away"]) >= 5:
        feats["corners_mu_source"] = "last5_for_only_unverified"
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
    feats["injuries"] = enrichment.get("injuries") or stats.get(
        "stats_season_injuries") or []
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
def dixon_coles_tau(h, a, lh, la, rho):
    """DC tau correction on the four low scorelines (Dixon & Coles 1997)."""
    if h == 0 and a == 0:
        return 1.0 - lh * la * rho
    if h == 0 and a == 1:
        return 1.0 + lh * rho
    if h == 1 and a == 0:
        return 1.0 + la * rho
    if h == 1 and a == 1:
        return 1.0 - rho
    return 1.0


def dc_grid(lh, la, rho=RHO_M0, p_infl=0.0, max_goals=GRID_MAX_GOALS):
    """Normalised 11x11 Dixon-Coles-type grid G[home][away].

    Returns (grid, version) where version is "M0" (rho only) or "M2" when
    fitted constants were supplied by the caller. Cross-checked against
    GOAT AI ``model_core.scoreline_grid`` in the test suite.
    """
    grid = [[0.0] * (max_goals + 1) for _ in range(max_goals + 1)]
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            grid[h][a] = (poisson_pmf(h, lh) * poisson_pmf(a, la)
                          * dixon_coles_tau(h, a, lh, la, rho))
    if p_infl:
        # Diagonal inflation: theta = (1/3, 1/3, 1/3) over the diagonal
        # cells, then renormalise. p_infl = 0.0 (M0) leaves the grid as
        # plain Dixon-Coles.
        for i in range(max_goals + 1):
            grid[i][i] *= (1.0 + p_infl / 3.0)
    tot = sum(sum(row) for row in grid)
    grid = [[v / tot for v in row] for row in grid]
    return grid, ("M2" if p_infl else "M0")


def half_tensor(grid, h1_share=H1_SHARE):
    """P(h1,a1,h2,a2) = G(h,a) x Binom(h1;h,s1) x Binom(a1;a,s1), renormalised.

    ORACLE ``hfpts_cs_model.py::half_tensor`` (lines 103-113). H1_SHARE is
    0.45 by default, the fitted league value when available, else the row's
    own seasonHalves/league p1-over-ft share when in [0.2, 0.7].
    Returns a dict keyed by (h1, a1, h2, a2) with nonzero entries only.
    """
    s1 = clip(h1_share, 0.05, 0.95)
    n = len(grid) - 1
    tensor = {}
    for h in range(n + 1):
        for a in range(n + 1):
            g = grid[h][a]
            if g <= 0:
                continue
            for h1 in range(h + 1):
                ph1 = binom_pmf(h1, h, s1)
                if ph1 <= 0:
                    continue
                for a1 in range(a + 1):
                    p = g * ph1 * binom_pmf(a1, a, s1)
                    if p > 0:
                        tensor[(h1, a1, h - h1, a - a1)] = p
    tot = sum(tensor.values())
    return {k: v / tot for k, v in tensor.items()}


def half_probs_from_tensor(tensor):
    """Half win/draw/lose probabilities from the half tensor.

    Returns dict with p_h1_win_home/away/draw, p_h2_*, p_weh_home/away
    (Win Either Half: the side wins at least one half), p_1h_over05,
    p_2h_over05, p_bhu15_no (Both Halves Under 1.5 - No).
    """
    out = {"p_h1_home": 0.0, "p_h1_draw": 0.0, "p_h1_away": 0.0,
           "p_h2_home": 0.0, "p_h2_draw": 0.0, "p_h2_away": 0.0,
           "p_weh_home": 0.0, "p_weh_away": 0.0,
           "p_1h_over05": 0.0, "p_2h_over05": 0.0, "p_bhu15_no": 0.0}
    for (h1, a1, h2, a2), p in tensor.items():
        if h1 > a1:
            out["p_h1_home"] += p
        elif h1 == a1:
            out["p_h1_draw"] += p
        else:
            out["p_h1_away"] += p
        if h2 > a2:
            out["p_h2_home"] += p
        elif h2 == a2:
            out["p_h2_draw"] += p
        else:
            out["p_h2_away"] += p
        if h1 > a1 or h2 > a2:
            out["p_weh_home"] += p
        if a1 > h1 or a2 > h2:
            out["p_weh_away"] += p
        if h1 + a1 >= 1:
            out["p_1h_over05"] += p
        if h2 + a2 >= 1:
            out["p_2h_over05"] += p
        if not (h1 + a1 < 1.5 and h2 + a2 < 1.5):
            out["p_bhu15_no"] += p
    return out


def raw_half_rates_from_timeline(half_timeline):
    """Re-derive half-win rates from RAW half-level timeline data.

    This is the Bradford regression input (design SS8.3 / review H3): pass 2
    re-derives half-win rates from goals-by-half over each team's last 10
    played matches -- NEVER from the grid and NEVER from the verdicts'
    recorded p_win_h1 / p_win_h2, which are the comparison target.
    ``half_timeline``: {"home": [{"h1": int, "a1": int, "h2": int, "a2": int},
    ...], "away": [...]} with each entry one past match, goals for the
    SUBJECT team first in each half (h1 = subject goals in half 1, a1 =
    opponent goals in half 1). Returns None when the timeline is absent.
    """
    if not half_timeline:
        return None
    out = {}
    for side in ("home", "away"):
        rows = half_timeline.get(side) or []
        rows = [r for r in rows if isinstance(r, dict)]
        if len(rows) < 5:
            out[side] = None
            continue
        n = len(rows)
        out[side] = {
            "n": n,
            "h1_win_rate": sum(1 for r in rows if r.get("h1", 0) > r.get("a1", 0)) / n,
            "h1_over05_rate": sum(1 for r in rows if r.get("h1", 0) + r.get("a1", 0) >= 1) / n,
            "h2_win_rate": sum(1 for r in rows if r.get("h2", 0) > r.get("a2", 0)) / n,
            "h2_over05_rate": sum(1 for r in rows if r.get("h2", 0) + r.get("a2", 0) >= 1) / n,
            "weh_rate": sum(1 for r in rows if r.get("h1", 0) > r.get("a1", 0)
                            or r.get("h2", 0) > r.get("a2", 0)) / n,
        }
    return out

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
def _split_quarter(line):
    """Split an Asian line into its two half-lines.

    2.25 -> (2.0, 2.5); 2.75 -> (2.5, 3.0); 2.5 -> (2.5, 2.5);
    2.0 -> (2.0, 2.0). Each half-line is priced separately and averaged.
    """
    frac = line - math.floor(line)
    if abs(frac - 0.25) < 1e-9:
        return (float(math.floor(line)), math.floor(line) + 0.5)
    if abs(frac - 0.75) < 1e-9:
        return (math.floor(line) + 0.5, float(math.floor(line) + 1))
    return (float(line), float(line))


def price_total_over_under(grid, line, side="over"):
    """(p_win, p_push) for a total-goals Over/Under line from the grid.

    Integer line: push = P(total == line). Quarter line: each half-line
    priced, then averaged -- the half-win mass lands in p_push as a
    half-refund (see _split_quarter). Under legs are priced for the
    record (evaluated-not-selected, rule 17) and NEVER selected.
    """
    n = len(grid) - 1
    total_p = {}
    for h in range(n + 1):
        for a in range(n + 1):
            total_p[h + a] = total_p.get(h + a, 0.0) + grid[h][a]
    # Tail mass beyond the grid (both teams at 10) is negligible (<1e-6
    # for realistic lambdas) but renormalise the total distribution.
    tot = sum(total_p.values())
    total_p = {k: v / tot for k, v in total_p.items()}

    def _half(l):
        if abs(l - round(l)) < 1e-9:
            li = int(round(l))
            win = sum(p for t, p in total_p.items()
                      if (t > li if side == "over" else t < li))
            push = total_p.get(li, 0.0)
            return win, push
        win = sum(p for t, p in total_p.items()
                  if (t > l if side == "over" else t < l))
        return win, 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    if l1 == l2:
        return w1, p1
    # Quarter line: half the stake on each half-line. A half-line push is
    # a half-refund, so p_push is halved; a half-line win on one half and
    # loss on the other is a half-win -- recorded as 0.5 * (w1 - w2) mass
    # in p_win via the average, with the other half refunded only when the
    # losing half pushes (impossible for .5 lines). The average below is
    # exact for the standard Asian split.
    return 0.5 * (w1 + w2), 0.5 * (p1 + p2)


def price_team_total(grid, line, team="home", side="over"):
    """(p_win, p_push) for a team-goals Over/Under line from the grid."""
    n = len(grid) - 1
    dist = {}
    for h in range(n + 1):
        for a in range(n + 1):
            k = h if team == "home" else a
            dist[k] = dist.get(k, 0.0) + grid[h][a]
    tot = sum(dist.values())
    dist = {k: v / tot for k, v in dist.items()}

    def _half(l):
        if abs(l - round(l)) < 1e-9:
            li = int(round(l))
            win = sum(p for t, p in dist.items()
                      if (t > li if side == "over" else t < li))
            return win, dist.get(li, 0.0)
        return sum(p for t, p in dist.items()
                   if (t > l if side == "over" else t < l)), 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    return (w1, p1) if l1 == l2 else (0.5 * (w1 + w2), 0.5 * (p1 + p2))


def _grid_joint(grid, side, line, over=True):
    """P(side AND total-line) from the scoreline grid (exact joint, no
    independence assumption — the same Fix-1 construction the engine uses
    for Result & Total Goals combos). ``side`` is "Home" / "Draw" / "Away";
    ``over`` selects Over (total > line) vs Under (total < line). Whole
    lines are not offered for these combos (1.5 / 2.5 only), so there is
    no push mass to split."""
    total = 0.0
    for h in range(len(grid)):
        for a in range(len(grid[h])):
            if side == "Home" and not h > a:
                continue
            if side == "Away" and not a > h:
                continue
            if side == "Draw" and not h == a:
                continue
            if over and h + a > line:
                total += grid[h][a]
            elif not over and h + a < line:
                total += grid[h][a]
    return total


def _dc_fair(odds_by_label):
    """Overlap-aware de-vigged fair probabilities for a Double Chance
    market. DC outcomes overlap (1X + 12 + X2 cover each result twice),
    so the three implied probabilities sum to ~2, not 1: each fair
    probability is 2 * q_i / sum(q), q_i = 1/odds_i — the engine's
    construction (analyse_batch4.py DC: ti() then x2). Returns
    {label: p_fair} or None when any odds are missing/invalid."""
    labels = ["Home or Draw", "Home or Away", "Draw or Away"]
    odds = []
    for label in labels:
        o = (odds_by_label or {}).get(label)
        if not isinstance(o, (int, float)) or o <= 1.0:
            return None
        odds.append(o)
    q = [1.0 / o for o in odds]
    tot = sum(q)
    if tot <= 0:
        return None
    return {label: 2.0 * qi / tot for label, qi in zip(labels, q)}


def price_1x2(grid):
    """(p_home, p_draw, p_away) from the goals grid regions."""
    ph = pd_ = pa = 0.0
    n = len(grid) - 1
    for h in range(n + 1):
        for a in range(n + 1):
            if h > a:
                ph += grid[h][a]
            elif h == a:
                pd_ += grid[h][a]
            else:
                pa += grid[h][a]
    return ph, pd_, pa


def price_ah(grid, line, side="home"):
    """(p_win, p_push) for an Asian handicap line from the grid.

    ``line`` is the handicap applied to ``side`` (e.g. home -1.0 means the
    home side must win by > 1; home -0.5 means win outright). The goal
    difference d = home_goals - away_goals (negated for the away side) is
    priced with the same quarter-line split as totals.
    """
    n = len(grid) - 1
    dist = {}
    for h in range(n + 1):
        for a in range(n + 1):
            d = h - a if side == "home" else a - h
            dist[d] = dist.get(d, 0.0) + grid[h][a]
    tot = sum(dist.values())
    dist = {k: v / tot for k, v in dist.items()}

    def _half(l):
        # l is the handicap: a -1.0 line means the side's goals are reduced
        # by 1: win if d + l > 0, i.e. d > 1; push when d + l == 0, d == -l.
        if abs(l - round(l)) < 1e-9:
            win = sum(p for d, p in dist.items() if d + l > 0)
            push = dist.get(int(round(-l)), 0.0)
            return win, push
        return sum(p for d, p in dist.items() if d + l > 0), 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    return (w1, p1) if l1 == l2 else (0.5 * (w1 + w2), 0.5 * (p1 + p2))


def count_means(feats, family):
    """(mu_home, mu_away) for a count family (design step 3).

    ORACLE ``count_means`` (hfpts_stats_story.py:346-361): shrunk
    own-"for" x opponent-"against" / league rate; missing "against" =
    league rate (an average opponent). Corners shrink with n/(n+12),
    others n/(n+6). Here the last-5 rates already carry their shrinkage
    from build_features; this step applies the cross-multiplication.

    P2 SERIAL-CORRELATION TERM (Yip et al. 2021 -- the paper's varying
    shape parameter): when the caller supplies a per-match count sequence
    (``feats["counts"][family]["seq_home"]`` / ``seq_away``), the lag-1
    autocorrelation of the sequence measures clustering. Positive serial
    correlation means the rate was accumulated in bursts -- the effective
    sample size is smaller, so the shrink constant k is inflated and the
    rate is pulled harder toward the league mean. A rate earned evenly
    across matches and a rate accumulated in one or two burst matches
    therefore get DIFFERENT lambdas. This uses ONLY the count sequence,
    never the scoreline/game state -- the P6 game-state adjustment (D4,
    Slice C) happens upstream in build_features, before count_means sees
    the rates, and is recorded on ``feats["counts"][family]`` as
    ``state_adj_home`` / ``state_adj_away``.
    """
    c = feats["counts"][family]
    lg = LEAGUE_DEFAULTS[family]
    # Shrink the "for" rates toward the league mean by sample size.
    k = 12 if family == "corners" else 6

    def _k_for(side):
        seq = c.get("seq_%s" % side)
        rho1 = serial_correlation(seq) if seq else 0.0
        # rho1 in [-1, 1]; positive clustering inflates k (more shrinkage).
        k_eff = k / max(0.25, 1.0 - max(0.0, rho1))
        return k_eff, rho1
    k_h, rho_h = _k_for("home")
    k_a, rho_a = _k_for("away")
    fh = shrunk_rate(c["home"], c["n_home"], lg, k=k_h)
    fa = shrunk_rate(c["away"], c["n_away"], lg, k=k_a)
    # "Against" rates are not in the packet as a separate field; the
    # opponent's conceded count rate is approximated by the opponent's own
    # "for" rate mirrored through the league mean (recorded assumption --
    # see findings B1-F5). When enrichment supplies against-rates, the
    # caller passes them in feats["counts"][family]["against_home"] etc.
    ah_against = c.get("against_home")
    aa_against = c.get("against_away")
    if ah_against is None:
        ah_against = lg
    if aa_against is None:
        aa_against = lg
    mu_home = fh * ah_against / lg
    mu_away = fa * aa_against / lg
    return max(0.05, mu_home), max(0.05, mu_away)


def serial_correlation(seq):
    """Lag-1 autocorrelation of a per-match count sequence.

    The P2 serial-correlation term: corners arrive in batches with serial
    clustering (Yip et al. 2021). Returns 0.0 for sequences shorter than
    3 or with zero variance. Positive values mean burst/clustered counts.
    """
    if not seq or len(seq) < 3:
        return 0.0
    xs = [float(v) for v in seq]
    mean = sum(xs) / len(xs)
    num = sum((xs[i] - mean) * (xs[i - 1] - mean)
              for i in range(1, len(xs)))
    den = sum((x - mean) ** 2 for x in xs)
    if den <= 0:
        return 0.0
    return clip(num / den, -1.0, 1.0)


def fit_variance_ratio(totals):
    """Sample variance/mean of a league's historical count totals.

    P2 first-step diagnostic: the check that overdispersion is real on
    GOAT AI's own leagues. ``totals`` is a list of per-match totals for
    one league (corners, or any count family). Returns the measured VR,
    or None when the sample is too small (< 30 matches -- never fit on
    noise). The fitted VR replaces CORNERS_VR_START per league; the
    paper's 1.1856 is a starting value only, never an imported parameter.
    """
    if not totals or len(totals) < 30:
        return None
    xs = [float(v) for v in totals]
    mean = sum(xs) / len(xs)
    if mean <= 0:
        return None
    var = sum((x - mean) ** 2 for x in xs) / (len(xs) - 1)
    return var / mean


def geometric_poisson_pmf(k, mu, var_ratio):
    """P\u00f3lya-Aeppli (geometric-Poisson) pmf -- P2 step 2.

    Compound Poisson: cluster count M ~ Poisson(lambda_c), cluster size
    S ~ Geometric(theta) on {1, 2, ...}. Mean mu = lambda_c / theta;
    variance ratio VR = (2 - theta) / theta, so theta = 2 / (VR + 1) and
    lambda_c = mu * theta. The pmf is computed by Panjer recursion
    (exact, no simulation): f(0) = exp(-lambda_c);
    f(x) = sum_{y=1..x} (lambda_c * y / x) * g_y * f(x - y), where
    g_y = theta * (1 - theta)^(y-1). For VR -> 1 (theta -> 1) this
    collapses to Poisson. Validated against the NB on scored corners by
    compare_count_models; the Bayesian hierarchical fit of the shape
    parameter is the 30-day-gate refinement.
    """
    if mu <= 0:
        return 1.0 if k == 0 else 0.0
    vr = max(var_ratio, 1.0001)
    theta = 2.0 / (vr + 1.0)
    lam_c = mu * theta
    # Panjer recursion up to k.
    f = [0.0] * (k + 1)
    f[0] = math.exp(-lam_c)
    g = [0.0] * (k + 1)
    for y in range(1, k + 1):
        g[y] = theta * ((1.0 - theta) ** (y - 1))
    for x in range(1, k + 1):
        s = 0.0
        for y in range(1, x + 1):
            s += (lam_c * y / x) * g[y] * f[x - y]
        f[x] = s
    return f[k]


def count_distribution(mu_home, mu_away, family, cap=40, model=None,
                       var_ratio=None):
    """Total-count distribution as the convolution of two count pmfs.

    P2 (approved 1 Dec 2026 ~19:50 WAT): Yip et al. 2021
    (arXiv:2112.13001) -- corners arrive in batches with serial
    clustering; geometric-Poisson / compound Poisson beats Poisson
    (variance/mean 1.1856 vs goals 1.0396). ``model`` selects the count
    law: "nb" (step 1, live default -- the gamma-mixed Poisson with
    Yip's measured variance ratio), "geo_poisson" (step 2, P\u00f3lya-Aeppli
    compound Poisson, validated on scored corners), "poisson" (the
    baseline the comparison must beat). ``var_ratio`` overrides the
    per-family default -- pass the per-league fitted value from
    fit_variance_ratio() when GOAT AI's own data supplies one.
    """
    vr = var_ratio or COUNT_VARIANCE_RATIO[family]
    model = model or COUNT_MODEL
    if model == "poisson":
        pmf = lambda kk, mu: poisson_pmf(kk, mu)
    elif model == "geo_poisson":
        pmf = lambda kk, mu: geometric_poisson_pmf(kk, mu, vr)
    else:
        pmf = lambda kk, mu: nb_pmf(kk, mu, vr)
    ph = [pmf(k, mu_home) for k in range(cap + 1)]
    pa = [pmf(k, mu_away) for k in range(cap + 1)]
    tot = [0.0] * (2 * cap + 1)
    for i, x in enumerate(ph):
        for j, y in enumerate(pa):
            tot[i + j] += x * y
    s = sum(tot)
    return [v / s for v in tot]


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


def blend_corners_with_market(mu_model, mu_market, w=CORNERS_MARKET_BLEND_W):
    """Blend the model corner total toward the market-implied total.

    P2 cross-market input: mu_final = (1-w) * mu_model + w * mu_market,
    w = 0.20. Returns (mu_final, {"mu_model", "mu_market", "w"}).
    When mu_market is None the model value stands unchanged.
    """
    if mu_market is None:
        return mu_model, {"mu_model": mu_model, "mu_market": None, "w": 0.0}
    mu_final = (1.0 - w) * mu_model + w * mu_market
    return mu_final, {"mu_model": mu_model, "mu_market": mu_market, "w": w}


def compare_count_models(scored_legs):
    """P2 test gate: log-loss of NB / geo-Poisson vs plain Poisson on
    scored corner legs, same fixtures.

    ``scored_legs``: iterable of {"mu_home", "mu_away", "line",
    "outcome_total": int, "side": "over"|"under", "var_ratio": float,
    "family": str}. Returns {model: {"logloss": float, "n": int},
    "nb_wins": bool, "geo_wins": bool, "tail_win": {...}} where the tail
    split reports log-loss on high-count legs (total >= 13) separately --
    the paper's win is expected to concentrate in the tails. A model
    wins only on the scored GOAT AI data, never by assertion.
    """
    models = ("poisson", "nb", "geo_poisson")
    acc = {m: [0.0, 0] for m in models}
    tail = {m: [0.0, 0] for m in models}
    for row in scored_legs:
        fam = row.get("family", "corners")
        vr = row.get("var_ratio") or COUNT_VARIANCE_RATIO[fam]
        line = row["line"]
        total = row["outcome_total"]
        won = (total > line) if row.get("side", "over") == "over" else (total < line)
        for m in models:
            dist = count_distribution(row["mu_home"], row["mu_away"], fam,
                                      model=m, var_ratio=vr)
            p_win, _push = price_count_over_under(dist, line, row.get("side", "over"))
            p = p_win if won else (1.0 - p_win)
            ll = -math.log(max(p, 1e-12))
            acc[m][0] += ll
            acc[m][1] += 1
            if total >= 13:
                tail[m][0] += ll
                tail[m][1] += 1
    out = {}
    for m in models:
        tot, n = acc[m]
        ttot, tn = tail[m]
        out[m] = {"logloss": (tot / n if n else None), "n": n,
                  "tail_logloss": (ttot / tn if tn else None), "tail_n": tn}
    losses = {m: out[m]["logloss"] for m in models if out[m]["logloss"] is not None}
    out["nb_wins"] = bool(losses and losses.get("nb") is not None
                          and losses["nb"] == min(losses.values()))
    out["geo_wins"] = bool(losses and losses.get("geo_poisson") is not None
                           and losses["geo_poisson"] == min(losses.values()))
    return out


def price_count_over_under(dist, line, side="over"):
    """(p_win, p_push) for a count Over/Under line from a total distribution."""
    def _half(l):
        if abs(l - round(l)) < 1e-9:
            li = int(round(l))
            win = sum(p for t, p in enumerate(dist)
                      if (t > li if side == "over" else t < li))
            return win, dist[li] if li < len(dist) else 0.0
        return sum(p for t, p in enumerate(dist)
                   if (t > l if side == "over" else t < l)), 0.0
    l1, l2 = _split_quarter(line)
    w1, p1 = _half(l1)
    w2, p2 = _half(l2)
    return (w1, p1) if l1 == l2 else (0.5 * (w1 + w2), 0.5 * (p1 + p2))


# ---------------------------------------------------------------- Elo + availability
# ORACLE ``hfpts_stats_story.py::elo_of`` / ``elo_grid`` (design step 4):
# w = 0.25 * n/(n+10), n = fewer games rated of the two sides, n >= 5.
def elo_weight(n_home, n_away):
    n = min(n_home or 0, n_away or 0)
    if n < ELO_MIN_N:
        return 0.0
    return 0.25 * n / (n + 10.0)


# beyondELO's own official-ranking threshold: a club whose rating
# deviation exceeds 160 is unranked (stated in the source payload's
# unranked_reason). At/above it the rating is too uncertain to blend.
ELO_RD_MAX = 160.0


def elo_weight_rd(rd_home, rd_away):
    """Elo blend weight from rating deviation when no games count
    exists (beyondELO publishes rd, not games). Same 0.25 cap as
    the games-count path; weight falls linearly to 0 at the
    source's own 160 ranking threshold, driven by the LESS certain
    side. Missing rd on either side -> 0 (never guessed)."""
    if rd_home is None or rd_away is None:
        return 0.0
    worst = max(float(rd_home), float(rd_away))
    if worst >= ELO_RD_MAX:
        return 0.0
    return 0.25 * (1.0 - worst / ELO_RD_MAX)


def _youth_reserve_marker(name):
    """'u21'/'u23'/'reserve'/... marker in a team name, else None."""
    text = " %s " % " ".join(str(name or "").lower().split())
    for marker in ("u15", "u16", "u17", "u18", "u19", "u20", "u21",
                   "u23", "reserves", "reserve", "youth", "academy"):
        if " %s " % marker in text or text.rstrip().endswith(
                " " + marker):
            return marker
    if text.rstrip().endswith((" ii", " b")):
        return "reserve"
    return None


def elo_effective_weight(feats):
    """(weight, basis, missing_reason) for the Elo blend.

    Games-count path first (unchanged oracle rule) when both sides
    carry n >= ELO_MIN_N; otherwise the rd path when both ratings
    are present, ranked (is_ranked is not False) and rd < 160.
    Every zero carries the reason it is zero -- dead data must say
    why, in the verdict, not fail silently (audit 14 Dec)."""
    if not feats.get("elo_present"):
        missing = [side for side in ("home", "away")
                   if feats.get("elo_" + side) is None]
        return 0.0, None, ("no beyondELO rating for %s"
                           % " and ".join(missing))
    if feats.get("elo_blocked_reason"):
        return 0.0, None, feats["elo_blocked_reason"]
    w = elo_weight(feats.get("elo_n_home"), feats.get("elo_n_away"))
    if w > 0:
        return w, "games", None
    ranked = (feats.get("elo_ranked_home"),
              feats.get("elo_ranked_away"))
    if any(r is False for r in ranked):
        side = "home" if ranked[0] is False else "away"
        return 0.0, None, ("beyondELO marks the %s rating unranked "
                           "(rd %s) -- not blended"
                           % (side, feats.get("elo_rd_" + side)))
    w = elo_weight_rd(feats.get("elo_rd_home"),
                      feats.get("elo_rd_away"))
    if w > 0:
        return w, "rating_deviation", None
    if feats.get("elo_rd_home") is None or feats.get(
            "elo_rd_away") is None:
        return 0.0, None, ("beyondELO block carries neither a games "
                           "count nor rating deviation -- weight "
                           "cannot be set honestly, Elo not blended")
    return 0.0, None, ("rating deviation %s/%s at or above the 160 "
                       "ranking threshold -- Elo not blended"
                       % (feats.get("elo_rd_home"),
                          feats.get("elo_rd_away")))


def elo_implied_1x2(elo_home, elo_away):
    """Elo-implied 1X2 via the logistic (400-point scale, draw share from
    the league base rate). Only the 1X2 regions are rescaled (elo_grid
    keeps the model's score shape inside each result)."""
    if elo_home is None or elo_away is None:
        return None
    p_home_win = 1.0 / (1.0 + 10.0 ** (-(elo_home - elo_away) / 400.0))
    # Draw share: shrink toward the league typical draw rate (~0.25).
    p_draw = 0.25
    ph = p_home_win * (1.0 - p_draw)
    pa = (1.0 - p_home_win) * (1.0 - p_draw)
    return ph, p_draw, pa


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
def availability_factor(top_scorer_out, missing_usual_starters):
    if top_scorer_out is None and missing_usual_starters is None:
        return 1.0, "no data (neutral)"
    factor = 1.0
    reasons = []
    if top_scorer_out:
        factor *= 0.94
        reasons.append("top scorer out x0.94")
    excess = 0
    if missing_usual_starters is not None:
        excess = max(0, int(missing_usual_starters)
                     - (1 if top_scorer_out else 0) - 1)
    if excess > 0:
        factor *= (0.98 ** excess)
        reasons.append("%d extra starters out x0.98 each" % excess)
    return clip(factor, 0.90, 1.10), "; ".join(reasons) or "no adjustment"


def availability_opponent_factor(missing_usual_starters, top_scorer_out):
    """Opponent attack multiplier from OUR absences (their attack rises)."""
    if missing_usual_starters is None and top_scorer_out is None:
        return 1.0
    excess = 0
    if missing_usual_starters is not None:
        excess = max(0, int(missing_usual_starters)
                     - (1 if top_scorer_out else 0) - 1)
    return clip(1.015 ** excess, 0.90, 1.10)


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


def arbitrate(story_score_map, best_delta_by_story):
    """ORACLE ``arbitrate`` (hfpts_stats_story.py:811-820): stories by
    score; on a close call (lead < 0.10) the second story goes first when
    its best line has the larger delta_p. Returns the ordered story list.
    """
    ranked = sorted(
        ((s, v["score"]) for s, v in story_score_map.items()
         if v.get("score") is not None),
        key=lambda kv: kv[1], reverse=True)
    if len(ranked) >= 2:
        lead = ranked[0][1] - ranked[1][1]
        if lead < ARBITRATION_LEAD:
            d0 = best_delta_by_story.get(ranked[0][0], 0.0)
            d1 = best_delta_by_story.get(ranked[1][0], 0.0)
            if d1 > d0:
                ranked[0], ranked[1] = ranked[1], ranked[0]
    return [s for s, _ in ranked]


# Slice 2 P0 (13 Dec 2026): story arbitration is SCORED, not first-hit.
# Every eligible story leg gets an arbitration score blending its
# combined score (0-100) with its story's strength x consistency
# (0-1); legs rank by that score across ALL stories. The old walk
# took the first gated market in arbitration order, so a weak first
# story beat a strong later one (register: chosen pick within 0.05pts
# of the best story-aligned edge on only 14/139 fixtures).
ARBITRATION_COMBINED_W = 0.75
ARBITRATION_STORY_W = 25.0

STORY_FAMILY = {
    "GOALS": "totals", "BTTS": "btts", "TEAM_GOALS": "team_totals",
    "CORNERS": "corners", "RESULT": "1x2", "DOUBLE_CHANCE": "double_chance",
    "HANDICAP": "ah", "HALVES": "halves", "RESULT_TOTALS": "result_and_totals",
    "RESULT_HANDICAP": "handicap_3way", "CLEAN_SHEET": "clean_sheet",
    "WIN_TO_NIL": "win_to_nil", "TO_QUALIFY": "to_qualify",
    "GOAL_BOUNDS": "goal_bounds", "CORRECT_SCORE": "correct_score",
    "DRAW_OR_BTTS": "draw_or_btts",
}

_MARKET_FAMILY_RULES = (
    ("corner", "corners"), ("both teams to score", "btts"),
    ("btts", "btts"), ("double chance", "double_chance"),
    ("draw no bet", "draw_no_bet"), ("asian handicap", "ah"),
    ("handicap", "handicap_3way"), ("1x2", "1x2"),
    ("match result", "1x2"), ("clean sheet", "clean_sheet"),
    ("win to nil", "win_to_nil"), ("to qualify", "to_qualify"),
    ("goal bounds", "goal_bounds"), ("correct score", "correct_score"),
    ("1st half", "halves"), ("2nd half", "halves"),
    ("half", "halves"), ("home o/u", "team_totals"),
    ("away o/u", "team_totals"), ("team over", "team_totals"),
    ("team total", "team_totals"), ("or over", "result_and_totals"),
    ("over/under", "totals"), ("total goals", "totals"),
    ("total", "totals"),
)


def family_of_market(market, story=None):
    """Market family for exact-by-family matching. Story wins when
    known (the selector knows what it priced); else name inference."""
    name = " ".join(str(market or "").strip().lower().split())
    # Excluded Goals rides the GOAL_BOUNDS story (A3) but is its own
    # register family; the market name wins over the story here so
    # goal_bounds and excluded_number_of_goals stay distinct.
    if "excluded" in name:
        return "excluded_number_of_goals"
    # Asian Total rides the GOALS story but is its own register
    # family; the market name wins over the story here too.
    if name == "asian total":
        return "asian_totals"
    if story and STORY_FAMILY.get(str(story).upper()):
        return STORY_FAMILY[str(story).upper()]
    if not name:
        return None
    # GG/NG is the book name for BTTS; exact names only, so GG
    # compounds (1X2 & GG/NG, GG/NG 2+, half GG/NG) never read as
    # plain BTTS. Draw Or GG/NG is its own family.
    if name in ("gg/ng", "btts", "both teams to score"):
        return "btts"
    if name == "draw or gg/ng":
        return "draw_or_btts"
    for needle, fam in _MARKET_FAMILY_RULES:
        if needle in name:
            return fam
    return name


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


def arbitration_score(leg, story_score_map, order_rank=None):
    """0.75 x combined + 25 x story score + arbitration-order bonus
    (12 - rank, floored at 0): the story order still breaks close
    calls (the old 5-point tie window), but a far stronger later
    story outscores a weak first hit. Missing story score is
    neutral 0.5, never zero (an unscored story is unknown, not bad)."""
    combined = ((leg or {}).get("score") or {}).get("combined")
    try:
        combined = float(combined)
    except (TypeError, ValueError):
        combined = 0.0
    entry = (story_score_map or {}).get((leg or {}).get("story")) or {}
    story_score = entry.get("score")
    try:
        story_score = float(story_score)
    except (TypeError, ValueError):
        story_score = 0.5
    bonus = 0.0
    if order_rank is not None:
        rank = order_rank.get((leg or {}).get("story"), 12)
        bonus = max(0.0, 12.0 - float(rank))
    return round(ARBITRATION_COMBINED_W * combined
                 + ARBITRATION_STORY_W * story_score + bonus, 4)


def rank_story_legs(legs, story_score_map, arbitration_order=None):
    """All legs ranked by arbitration score (desc); arbitration
    order, then combined, break exact ties. Never first-hit."""
    # Clean sheet / win-to-nil are new stories: they must not steal
    # order bonus from established stories by pushing them down the
    # rank ladder. They share the rank of the next established story.
    order_rank = {}
    _rank = 0
    for _s in arbitration_order or []:
        order_rank[_s] = _rank
        if _s not in ("CLEAN_SHEET", "WIN_TO_NIL"):
            _rank += 1
    def _key(leg):
        return (-arbitration_score(leg, story_score_map, order_rank),
                order_rank.get(leg.get("story"), 99),
                -(((leg.get("score") or {}).get("combined")) or 0.0))
    return sorted(legs or [], key=_key)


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
    if leg.get("direction") in ("under", "no"):
        return True
    outcome = str(leg.get("outcome") or "").strip().lower()
    if outcome.startswith("under") or outcome == "no":
        return True
    try:
        from market_register import is_gg_no
        if is_gg_no(leg.get("market"), leg.get("outcome"),
                    leg.get("family")):
            return True
    except Exception:
        pass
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
              "selectable_markets": 0}
    for m in markets:
        if _classify_market is None:
            continue
        c = _classify_market(m.get("name") or "", m.get("desc") or "")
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
               "clean" if lb_ev + p_push >= -0.218 else "lottery_only")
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
           "corners_markets": []}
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
            # §3(a) arm: Result & Total Goals AND-combos.
            idx["rtg"] = clean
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
            idx["dc_total"] = clean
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
                    {"id": mk.get("id"), "name": name, "outcomes": clean})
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
                {"id": mk.get("id"), "name": name, "outcomes": clean})
        elif "2nd half" in lname or "second half" in lname:
            idx["halves"].setdefault("h2", []).append(
                {"id": mk.get("id"), "name": name, "outcomes": clean})
        elif "both halves" in lname:
            idx["halves"].setdefault("bh", []).append(
                {"id": mk.get("id"), "name": name, "outcomes": clean})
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
    if feats.get("xg_present"):
        sources.add("fotmob-xg")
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
def band_discount(prob):
    """Interim band-map discount (probability points) for a claimed
    probability. Fitted on a mechanical Poisson model, NOT on GOAT AI's
    own picks -- interim only, replaced by a fitted calibration after 30
    scored days (P5 temperature scaling is the 30-day target).

    Live monotone form (14 Dec 2026): the same interim table through
    goat_scoring's piecewise-linear PAVA map, clipped [1, 99] -- the
    step form ranked 69.99% above 70.00% (60.99 vs 58.00 adjusted)
    and mapped claims under ~20% to negative probabilities. The kill
    switch GOAT_MONOTONE_BAND_MAP=0 restores the step form."""
    from goat_scoring import (PLAN_BANDS, monotone_band_map_enabled,
                              monotone_calibrated_pct)
    if monotone_band_map_enabled():
        pct = float(prob) * 100.0
        return (pct - monotone_calibrated_pct(pct, PLAN_BANDS)) / 100.0
    for edge, disc in BAND_DISCOUNT:
        if prob < edge:
            return disc
    return 0.12


def data_score_components(feats):
    """Smooth data-score components (F-340).

    12 Dec story_data_100 took only two values (39 on 498 rows, 30
    on 134; story_thin_data True on 632/632): coarse all-or-nothing
    components plus the thin cap destroyed discrimination. Venue
    sample now earns partial credit venue_n/MIN_VENUE_N of its 15
    (monotonic, same maximum), and every component is recorded so
    the score is auditable. Thresholds unchanged: thin cap 39 and
    the V-T1 equivalence thin_data <=> data_100 < 40 still hold."""
    venue_n = feats.get("venue_n", 0) or 0
    return {
        "xg": 25.0 if feats.get("xg_present") else 0.0,
        "fd": 20.0 if feats.get("fd_covered") else 0.0,
        "last5": 20.0 if feats.get("last5_present") else 0.0,
        "venue": round(15.0 * min(1.0, venue_n / float(MIN_VENUE_N)), 1),
        "h2h": 10.0 if feats.get("h2h") else 0.0,
        "stats": 10.0 if feats.get("stats_present") else 0.0,
        # F-338: verified lastxextended corner rates (both sides
        # n>=3) are real data; credit them (thin cap still applies).
        "corners_rates": 10.0 if feats.get(
            "corners_rates_verified") else 0.0,
    }


def data_score_100(feats):
    """Data component on a 0-100 scale. thin_data <=> data_100 < 40
    (validator rule V-T1 checks exactly this equivalence)."""
    score = sum(data_score_components(feats).values())
    # V-T1 invariant (3 Dec 2026): thin_data <=> data_100 < 40. thin_data
    # is set on sample ADEQUACY, not source presence, so a thin fixture
    # can otherwise score 40 (fd 20 + last5 20); cap it at 39.
    return min(score, 39) if feats.get("thin_data") else min(100, score)


def data_citations(feats):
    """Rationale citation lines for the wired data sources (audit
    14 Dec dead-data wiring). One line per source PRESENT in the
    packet, stating whether it moved anything and, when it did
    not, why -- acquired-but-unused data is labelled, never
    silently dropped and never dressed as consumed."""
    out = []
    if feats.get("elo_present") or feats.get("elo_home") is not None \
            or feats.get("elo_away") is not None:
        w = feats.get("elo_w") or 0.0
        if w > 0:
            out.append(
                "Elo (beyondELO, retrieved %s): %s vs %s, blended at "
                "weight %.3f (%s basis)."
                % (feats.get("elo_retrieved_at") or "not recorded",
                   "%g" % feats["elo_home"], "%g" % feats["elo_away"],
                   w,
                   feats.get("elo_w_basis")))
        else:
            _eh, _ea = feats.get("elo_home"), feats.get("elo_away")
            _pair = ("%g vs %g" % (_eh, _ea)) if (
                _eh is not None and _ea is not None) else (
                "home %s, away %s" % (
                    "%g" % _eh if _eh is not None else "no rating",
                    "%g" % _ea if _ea is not None else "no rating"))
            out.append(
                "Elo (beyondELO): %s, NOT blended -- %s."
                % (_pair, feats.get("elo_missing_reason")
                   or "weight is zero"))
    ls = feats.get("livescore") or {}
    if ls.get("present"):
        h, a = ls.get("home") or {}, ls.get("away") or {}
        bits = []
        if h.get("form_rating") is not None and a.get(
                "form_rating") is not None:
            bits.append("form rating %g vs %g (RESULT_HANDICAP "
                        "story signal)" % (h["form_rating"],
                                           a["form_rating"]))
        if h.get("league_position") is not None and a.get(
                "league_position") is not None:
            bits.append("league position %s vs %s"
                        % (h["league_position"],
                           a["league_position"]))
        if ls.get("referee"):
            bits.append("referee %s (identity only; referee "
                        "averages %s, no cards move)"
                        % (ls["referee"],
                           ls.get("referee_avg_coverage")
                           or "not publicly available"))
        if bits:
            out.append("Livescore (retrieved %s): %s."
                       % (ls.get("retrieved_at") or "not recorded",
                          "; ".join(bits)))
        else:
            out.append(
                "Livescore block present (retrieved %s) but carries "
                "no form/position/referee field for this fixture -- "
                "nothing consumed."
                % (ls.get("retrieved_at") or "not recorded"))
    pv_n = feats.get("previews_found") or 0
    pv_rows = feats.get("previews") or []
    if pv_n > 0 or pv_rows:
        titles = [str(r.get("title")) for r in pv_rows
                  if isinstance(r, dict) and r.get("title")]
        if titles:
            out.append("Previews: %d found; cited: %s."
                       % (pv_n or len(titles),
                          "; ".join(titles[:3])))
        else:
            out.append(
                "Previews: %d found (count only -- preview content "
                "was not persisted, so no preview fact is cited; "
                "news component carries the preview bonus)."
                % pv_n)
    wx = feats.get("weather") or {}
    if wx.get("present"):
        out.append(
            "Weather (%s, retrieved %s): %smm rain, %skm/h "
            "wind at kickoff; recorded at zero weight (1 Dec "
            "ruling -- weather never scales expected goals)."
            % (wx.get("source") or "source not recorded",
               wx.get("retrieved_at") or "not recorded",
               wx.get("precipitation_mm"), wx.get("wind_speed_kmh")))
    return out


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
            "source": None, "fetched_at": None, "delta_total": 0.0}
    row = referee_avg if isinstance(referee_avg, dict) else {}
    cpg = _num(row.get("cards_per_game"))
    n = _num(row.get("n_matches"))
    info.update({"cards_per_game": cpg,
                 "n_matches": int(n) if n is not None else None,
                 "source": row.get("source"),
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


def news_score(feats):
    """News component 0-1. Neutral 0.5 with no news; +0.2 when a rule-16
    preview is present; -0.2 when a key injury is flagged. RSS news
    (identity-matched, freshness-gated in the consumer) adds at most
    +0.1 when a side supports with no conflicts, and -0.05 when
    opposed-polarity conflicts exist; stale or missing rows are
    neutral. News is context only, never a prediction input."""
    s = 0.5
    if feats.get("previews") or (feats.get("previews_found") or 0) > 0:
        s += 0.2
    inj = feats.get("injuries")
    if isinstance(inj, dict):
        for side in ("home", "away"):
            block = inj.get(side) or {}
            if isinstance(block, dict) and block.get("top_scorer_out"):
                s -= 0.2
    rss = feats.get("rss_news")
    if isinstance(rss, dict) and rss.get("status") == "has_news":
        adj = 0.0
        for side in ("home", "away"):
            block = rss.get(side) or {}
            if not isinstance(block, dict):
                continue
            if block.get("conflicts"):
                adj -= 0.05
            elif block.get("supports_recommendation"):
                adj += 0.05
        s += max(-0.1, min(0.1, adj))
    return clip(s, 0.0, 1.0)


def lowvar_score(odds, raw_prob):
    """LowVar component 0-15. Full marks in the low-variance set
    (raw_prob >= 65% and odds <= ~1.55); scaled down outside it."""
    if raw_prob >= LOWVAR_MIN_PROB and odds <= LOWVAR_MAX_ODDS:
        return W_LOWVAR
    prob_part = clip(raw_prob / LOWVAR_MIN_PROB, 0.0, 1.0)
    odds_part = min(1.0, LOWVAR_MAX_ODDS / odds) if odds else 0.0
    return W_LOWVAR * prob_part * odds_part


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
def specifier_for(market, line):
    """Book specifier for a leg, per the v3 convention (plan rule 24).

    The ``specifier`` key must be PRESENT on every verdict/selection --
    null/missing is a failure. Lined totals carry ``total=<line>``,
    handicaps carry ``hcp=<line>``, line-less markets carry ``""``.
    Lines render with %g so 1.0 -> "1" (matches the v6 corrected board:
    total=1, total=2.5, hcp=-0.5). The events.json inventory carries no
    specifier field, so it is constructed here from market + line.
    """
    if line is None:
        return ""
    # Goal Bounds lines are range labels ("1-3"), not numbers — they
    # carry no numeric specifier (the engine uses "" for Goal Bounds).
    try:
        line = float(line)
    except (TypeError, ValueError):
        return ""
    name = (market or "").lower()
    # Excluded Goals: the book specifier is "" and the excluded number
    # is the outcome itself, so "total=<k>" would break the exact
    # name + specifier + outcome booking identity.
    if "excluded" in name:
        return ""
    if "handicap" in name or name == "ah":
        return "hcp=%g" % line
    return "total=%g" % line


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


def _is_half_total_market(name):
    """True only for a half-TOTAL goals market ("2nd Half - Total",
    "1st Half - Over/Under", ...).

    Option E (3 Dec 2026): the halves leg builder used to accept any
    market with "2nd half" in the name that also contained "total" --
    including "2nd Half - Home Team Total" / "2nd Half - Away Team
    Total" and count markets ("1st Half - Total Corners"). Each such
    market contributed an "H2 Over 0.5" leg priced at the TEAM (or
    count) total's odds but scored on the MATCH-half probability, so
    the team leg's fatter edge won the selection on 76/124 fixtures
    and the story's "2nd Half - Total" pick carried team-total odds
    (1.59-2.30) against the engine's 1.13-1.33 on the same market.
    Only a true half-total market may express H1/H2 Over 0.5 now.
    """
    n = (name or "").lower()
    if "total" not in n and "over/under" not in n:
        return False
    return not any(tok in n for tok in (
        "team", "home", "away", "corner", "booking", "card", "shot",
        "foul", "offside", "clean sheet", "sending off", "goal kick",
        "substitution", "throw-in"))


def _is_both_halves_under_market(name):
    """True only for the "Both Halves Under X.5" market.

    Same Option E mislabelling class as _is_half_total_market: the
    "both halves" bucket also holds "Home/Away To Score In Both
    Halves" and "Home/Away To Win Both Halves" (Yes/No markets whose
    "No" is a team outcome, not the both-halves-under outcome). Only
    the Under market may express "Both Halves Under 1.5 - No".
    """
    n = (name or "").lower()
    if "both halves" not in n or "under" not in n:
        return False
    return not any(tok in n for tok in (
        "team", "home", "away", "score", "win", "gg"))


def build_legs(event, feats, central, grid, half_probs, idx, pool,
               devig_hook=None, devig_method=None, priced_ladders=None,
               ladder_refusals=None):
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
                                {"team": fav, "p_win": fav_p, "p_draw": pd_}))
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
    # GOAL_BOUNDS: exact-total probabilities from the grid; fair prices
    # de-vigged over the exact-total partition (ranges overlap, so the
    # ranges themselves are never de-vigged as a partition). Every
    # non-Under range the book offers is considered (16 Dec 2026 probe:
    # the book labels open tails "1-5+" / "2-5+" / "3-5+" / "4-5+",
    # never closed "2-5" / "3-5", so the old labels built no leg and
    # the widest ranges were never in the pool). 0-anchored ranges are
    # Under-direction (rule 17) and stay out. Range is (lo, hi); hi
    # None means the open tail (total >= lo).
    if idx.get("goal_bounds"):
        gb = idx["goal_bounds"]
        _exact_keys = ["0", "1", "2", "3", "4", "5+"]
        _exact_fair = None
        if all(k in gb for k in _exact_keys):
            _exact_fair = devig_market(
                [gb[k] for k in _exact_keys], "multi", devig_hook,
                devig_method, family="goal_bounds")
        for _lbl, _rng in (("1-2", (1, 2)), ("1-3", (1, 3)),
                           ("1-4", (1, 4)), ("1-5+", (1, None)),
                           ("2-3", (2, 3)), ("2-4", (2, 4)),
                           ("2-5+", (2, None)), ("3-4", (3, 4)),
                           ("3-5+", (3, None)), ("4-5+", (4, None))):
            if _lbl not in gb:
                continue
            _lo, _hi = _rng
            _p_win = sum(grid[h][a] for h in range(len(grid))
                         for a in range(len(grid[h]))
                         if h + a >= _lo
                         and (_hi is None or h + a <= _hi))
            _p_fair = None
            if _exact_fair:
                _p_fair = sum(
                    _exact_fair[i] for i, k in enumerate(_exact_keys)
                    if (k == "5+" and _hi is None)
                    or (k != "5+" and _lo <= int(k)
                        and (_hi is None or int(k) <= _hi)))
            legs.append(_mk_leg(
                "GOAL_BOUNDS", "Goal Bounds", _lbl, gb[_lbl], _p_win, 0.0,
                _p_fair if _p_fair is not None else _p_win,
                {"outcome": _lbl, "range": _rng,
                 "p_fair_method": "exact-total-partition-devig"
                 if _p_fair is not None else "model-only (exact odds incomplete)"}))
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
    # EXCLUDED GOALS: P(total != k) for offered exact k (k>=1; the
    # k=0 exclusion is Over 0.5 by another name, already priced).
    if idx.get("excluded"):
        _ex = idx["excluded"]
        _ex_keys = [k for k in ("0", "1", "2", "3", "4", "5+") if k in _ex]
        _ex_fair = None
        if len(_ex_keys) == 6:
            _ex_fair = devig_market([_ex[k] for k in _ex_keys], "multi",
                                    devig_hook, devig_method,
                                    family="excluded_number_of_goals")
        for _k in ("1", "2", "3"):
            if _k not in _ex:
                continue
            _kv = int(_k)
            _p_ex = 1.0 - sum(grid[h][a] for h in range(len(grid))
                              for a in range(len(grid[h]))
                              if h + a == _kv)
            _pf_ex = None
            if _ex_fair:
                _pf_ex = 1.0 - _ex_fair[_ex_keys.index(_k)]
            legs.append(_mk_leg(
                "GOAL_BOUNDS", "Excluded Goals", _k, _ex[_k], _p_ex, 0.0,
                _pf_ex if _pf_ex is not None else _p_ex,
                {"outcome": _k,
                 "p_fair_method": "exact-total-partition-devig"
                 if _pf_ex is not None else "model-only"}))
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
                    _fair_dct[_keys_dct.index(_k_dct)]
                    if _fair_dct else _p_dct,
                    {"outcome": _k_dct,
                     "p_fair_method": "six-outcome-devig"
                     if _fair_dct else "model-only"}))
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


# ---------------------------------------------------------------- routing
# Non-senior routing (design C5 / OD2): one selector for all fixtures;
# senior -> all slips; development/reserve/youth -> Non-senior slip only
# (max 40); women's SENIOR INTERNATIONALS with Data >= 40 -> senior-slip
# eligible (deliberate GOAT AI deviation from ORACLE); any non-senior
# fixture with Data < 40 -> Non-senior only. One selection per fixture
# is unchanged.
def classify_fixture(event):
    """Classify a fixture from its competition name (ORACLE
    tools/non_senior_rules.py approach -- competition first, team-name
    markers only when the competition carries none). Returns
    {"class": "senior"|"development"|"women_senior"|"women_club",
     "reason": str}."""
    league = (event.get("league") or "").lower()
    home = (event.get("home") or "").lower()
    away = (event.get("away") or "").lower()
    text = league + " " + home + " " + away
    women = ("women" in league or "wom" in league or "female" in league
             or "ladies" in league)
    if women:
        intl = any(k in league for k in (
            "international", "world cup", "euro", "euros", "nations",
            "olympic", "friendly", "championship", "qualif"))
        return {"class": "women_senior" if intl else "women_club",
                "reason": "women's %s competition"
                % ("senior international" if intl else "club")}
    dev_markers = ("u21", "u23", "u19", "u20", "u18", "u17", "u16",
                   "u15", "reserve", "reserves", "youth", "academy",
                   "junior", "juvenil", "development",
                   "premier league 2", "efl trophy")
    # F-227: whole-word matching only. A substring check misclassified
    # "Boca Juniors" as development ("junior" inside "juniors"); a marker
    # must appear as a whole word in the competition or team name.
    if any(re.search(r"\b" + re.escape(m) + r"\b", text)
           for m in dev_markers):
        return {"class": "development",
                "reason": "development/reserve/youth marker in competition or team name"}
    return {"class": "senior", "reason": "senior competition"}


def slip_routing(classification, data_100):
    """Slip routing for one fixture's single selection. Returns
    {"senior_eligible": bool, "slips": ["Non-senior"] or ["all"],
     "reason": str}."""
    cls = classification["class"]
    if cls == "senior":
        return {"senior_eligible": True, "slips": ["all"],
                "reason": "senior fixture"}
    if cls == "women_senior" and data_100 is not None and data_100 >= 40:
        return {"senior_eligible": True, "slips": ["all"],
                "reason": "women's senior international with Data >= 40 (OD2)"}
    # D-17: Data unknown fails closed to Non-senior only (the old code
    # compared None >= 40 and crashed). The leg still gets a slip,
    # just the Non-senior one, never silently dropped.
    return {"senior_eligible": False, "slips": ["Non-senior"],
            "reason": "%s fixture -> Non-senior slip only (max 40)"
            % classification["class"]}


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
    return pick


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


def select_fixture(event, fd_row=None, last5=None, enrichment=None,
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
    try:
        result = _select_fixture_inner(
            event, verdict, fd_row, last5, enrichment,
            devig_hook, devig_method, m2)
        # §2(g) odds verification + A1 handoff, on every verdict
        # (live, shadow and no-bet alike).
        result["odds_check"] = verify_story_odds(event, result)
        result["story_verdict"] = emit_story_verdict(
            result, engine_candidates, engine_final_pick)
        stamp_story_flags(result)
        if engine_final_pick is not None:
            flag_story_disagreement(result, engine_final_pick)
            stamp_story_flags(result)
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
            verdict["market_coverage"] = market_coverage_counts(
                event, [fb], [])
            verdict.update({"story": fb["story"], "selection": fb,
                            "legs": [fb], "evaluated_not_selected": [],
                            "central": None, "adjustments": [],
                            "story_scores": {}, "arbitration_order": [],
                            "runner_up": None})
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
            verdict["odds_check"] = verify_story_odds(event, verdict)
            verdict["story_verdict"] = emit_story_verdict(
                verdict, engine_candidates, engine_final_pick)
            if engine_final_pick is not None:
                flag_story_disagreement(verdict, engine_final_pick)
            return _stamp_preview_status(verdict, enrichment)


def _select_fixture_inner(event, verdict, fd_row, last5, enrichment,
                          devig_hook, devig_method, m2):
    feats = build_features(event, fd_row, last5, enrichment)
    verdict["thin_data"] = feats["thin_data"]
    verdict["thin_reasons"] = feats["thin_reasons"]
    verdict["fallbacks"] = feats["fallbacks"]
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
        return verdict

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
            _adj_hp, _gs_info = state_adjusted_half_probs(
                tensor, grid, feats.get("red_card_rates"))
            if _adj_hp:
                half_probs = _adj_hp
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
                                  ladder_refusals=ladder_refusals)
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
        key = (leg["story"], leg["market"], leg.get("line"), leg["odds"])
        if key in seen:
            continue
        seen[key] = len(deduped)
        deduped.append(leg)
    legs = deduped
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
        return verdict
    # Slice 2 P0: scored arbitration across all stories (combined +
    # story strength), never first-hit in arbitration order.
    _order_rank = {s: i for i, s in enumerate(order)}
    for leg in eligible:
        leg["arbitration_score"] = arbitration_score(
            leg, scores, _order_rank)
        leg["family"] = family_of_market(leg.get("market"),
                                         leg.get("story"))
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
    if best.get("bh_rate") is not None:
        # D-18: the measured rate rides on the story verdict so the board
        # and the verifier can cite it with its sample size.
        verdict["both_halves_rate"] = best["bh_rate"]
        verdict["both_halves_n_home"] = best["bh_n_home"]
        verdict["both_halves_n_away"] = best["bh_n_away"]
        verdict["both_halves_source"] = best["bh_source"]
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
    return verdict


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
def write_story_verdicts(path, verdicts, run_date=None, mode="shadow",
                         summary=None):
    """Write story_verdicts.json into a run folder. ``summary`` is the
    board runner's summary when given (it carries run-level provenance
    such as the packet-adapter flags); otherwise it is recomputed here."""
    board_record = _one_engine().board_record
    verdicts = [board_record(v) for v in verdicts or []]
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(),
           "selector_version": SELECTOR_VERSION, "mode": mode,
           "run_date": run_date,
           "verdicts": verdicts,
           "summary": summary if summary is not None
                      else summarise_board(verdicts)}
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


# --- Verifier interface -------------------------------------------------
# The Goal Verifier consumes story picks in the SAME market/outcome/odds/
# specifier shape as engine verdicts, so the two picks are directly
# comparable (agree = same market + same outcome). Story legs carry their
# own internal market names ("H2 Over 0.5", "Team Over", "Total Corners");
# the map below normalises them to the engine's Bookie market names,
# attested on the 2 Dec board (verdicts.json). A story market with no
# engine equivalent on the board keeps its own name (BTTS, Total Shots,
# team shots) -- it can never falsely agree with an engine pick.
# FIX PLAN §6 step 5 + §3(a) (5 Dec 2026, market-level whitelist D-b B2)
# as revised by Amendments A2 + A3 (5 Dec ~09:50/09:52 WAT): cut entries
# REMOVED — H1 Over 0.5 (1st Half Total Over 0.5 only), Total/Team
# Cards, Total/Team Shots, Total/Team Fouls, Total/Team Offsides
# (cards_shots_fouls_offsides). BTTS, Team Over (team_totals) and H2
# Over 0.5 (Second Half Goals Over) are RESTORED (A2). Corner story
# types (Total / Team Corners) STAY. New arms ADDED — Double Chance,
# Goal Bounds, To Qualify, Result & Total Goals ("1X2 & Over/Under";
# the "Or Over X.5" markets map to themselves via the fallthrough below,
# since their engine name IS their book name), and 2nd Half Double
# Chance.
ENGINE_MARKET_FOR_STORY = {
    "Over/Under": "Over/Under",
    # FIX (review F5, 5 Dec 2026): the story's "BTTS" maps to the
    # engine's "GG/NG" (Bookie's market name) — the old "BTTS" ->
    # "BTTS" mapping could never match an engine candidate in batches
    # 5/6, so 13 BTTS story picks on the re-run board applied 0 times.
    "BTTS": "GG/NG",
    "Team Over": None,  # home -> "Home O/U", away -> "Away O/U"
    "1X2": "1X2",
    "DNB": "Draw No Bet",
    "AH": "Handicap",
    "Win Either Half": None,  # home -> "Home To Win Either Half", etc.
    "H1 Over 0.5": "1st Half - Over/Under",
    "H2 Over 0.5": "2nd Half - Total",
    "Both Halves Under 1.5 - No": "Both Halves Under X.5",
    # F-309: engine candidates carry the book name "Corners -
    # Over/Under"; mapping to "Total Corners" meant a story
    # corners-total leg could never match an engine candidate.
    "Total Corners": "Corners - Over/Under",
    "Team Home Corners": "Home Team Total Corners",
    "Team Away Corners": "Away Team Total Corners",
    "Double Chance": "Double Chance",
    "Goal Bounds": "Goal Bounds",
    "To Qualify": "To Qualify",
    "1X2 & Over/Under": "1X2 & Over/Under",
    "2nd Half - Double Chance": "2nd Half - Double Chance",
    # Phase 1 (10 Dec 2026): the new families' story labels, so the
    # handoff CAN express them. The story arms that produce these picks
    # land in Phase 2; the map lands now so coverage is expressible.
    "Draw or BTTS": "Draw Or GG/NG",
    "Asian Total": "Asian Total",
    "Handicap": "Handicap",
    "Excluded Goals": "Excluded Goals",
    "Double Chance & Total": "Double Chance & Total",
    "Shots on Target": "Shots on Target Over/Under",
    "Anytime Goalscorer": "Anytime Goalscorer",
    # D-27 (10 Dec 2026): the new families' story labels, so the
    # handoff CAN express them. The story arms that produce these picks
    # land in Phase 2; the map lands now so coverage is expressible.
    "Clean Sheet": None,  # home -> "Home Team Clean Sheet", away -> "Away Team Clean Sheet"
    "Win To Nil": None,  # home -> "Home Team Win To Nil", away -> "Away Team Win To Nil"
    "1st Half - Double Chance": "1st Half - Double Chance",
    "1st Half - 1X2": "1st Half - 1X2",
    "2nd Half - 1X2": "2nd Half - 1X2",
    "1st Half - Home O/U": "1st Half - Home O/U",
    "1st Half - Away O/U": "1st Half - Away O/U",
    "2nd Half - Home Team Total": "2nd Half - Home Team Total",
    "2nd Half - Away Team Total": "2nd Half - Away Team Total",
}

# Amendment A3 (5 Dec 2026): the Excluded Number of Goals family
# (canonical key excluded_number_of_goals; Bookie book names
# "Excluded Goals", "Excluded Goals - Home", "Excluded Goals - Away",
# "Excluded Goals - 1st Half") has NO story arm in Stage 1 — the Goal
# Bounds story covers goals-count reasoning. An engine pick from that
# family therefore counts as AGREEING with a Goal Bounds story in the
# agreement check below, so it never flag-storms as a disagreement.
# Proof caveat: this family wins most of the time, so it is judged on
# value, not hit rate alone.
GOAL_BOUNDS_AGREEING_ENGINE_MARKETS = frozenset((
    "Excluded Goals", "Excluded Goals - Home", "Excluded Goals - Away",
    "Excluded Goals - 1st Half",
))

# Phase 1 (10 Dec 2026): A3-pattern coverage for the new families.
# Draw-or-BTTS agrees with a BTTS story (the BTTS leg is the value
# driver, the draw leg is the hedge); Asian Totals agrees with an
# Over/Under story (same goals-count reasoning, same distribution).
# Shots on Target and Anytime Goalscorer have no covering story yet —
# their arms land in Phase 2 — so they agree only with their own story
# label (ENGINE_MARKET_FOR_STORY above).
BTTS_AGREEING_ENGINE_MARKETS = frozenset((
    "Draw Or GG/NG",
))
TOTALS_AGREEING_ENGINE_MARKETS = frozenset((
    "Asian Total",
))


def markets_agree(story_market, engine_market):
    """Agreement check (A3): True when the two markets are the same
    market, or when the story market is Goal Bounds and the engine
    market is an Excluded Number of Goals variant (the GB story covers
    that family's goals-count reasoning). Every other pair disagrees
    on the market."""
    if story_market is not None and story_market == engine_market:
        return True
    if story_market == "Goal Bounds":
        return engine_market in GOAL_BOUNDS_AGREEING_ENGINE_MARKETS
    # NB: markets_agree receives the story market AFTER
    # engine_market_for_leg maps it to engine spelling, so the BTTS
    # story arrives as "GG/NG" (ENGINE_MARKET_FOR_STORY maps BTTS ->
    # GG/NG), not as "BTTS". Over/Under maps to itself, so that branch
    # keys on the plain label.
    if story_market == "GG/NG":
        return engine_market in BTTS_AGREEING_ENGINE_MARKETS
    if story_market == "Over/Under":
        return engine_market in TOTALS_AGREEING_ENGINE_MARKETS
    return False

_COUNT_FAMILIES = ("Corners", "Cards", "Shots", "Fouls", "Offsides")


def _fmt_line(line):
    """Render a line the way engine outcomes do: 2.5 -> "2.5", 1.0 -> "1".
    A non-numeric line (Goal Bounds range "1-3") renders as itself."""
    if line is None:
        return None
    try:
        return "%g" % float(line)
    except (TypeError, ValueError):
        return str(line)


def engine_market_for_leg(leg):
    """Engine-style market name for a story leg (see the map above)."""
    market = (leg or {}).get("market")
    if market == "Team Over":
        side = (leg.get("team") or "").lower()
        return "Home O/U" if side == "home" else (
            "Away O/U" if side == "away" else "Team Over")
    if market == "Win Either Half":
        side = (leg.get("team") or "").lower()
        return "Home To Win Either Half" if side == "home" else (
            "Away To Win Either Half" if side == "away"
            else "Win Either Half")
    if market == "Clean Sheet":
        side = (leg.get("team") or "").lower()
        return "Home Team Clean Sheet" if side == "home" else (
            "Away Team Clean Sheet" if side == "away" else "Clean Sheet")
    if market == "Win To Nil":
        side = (leg.get("team") or "").lower()
        return "Home Team Win To Nil" if side == "home" else (
            "Away Team Win To Nil" if side == "away" else "Win To Nil")
    if market in ENGINE_MARKET_FOR_STORY:
        mapped = ENGINE_MARKET_FOR_STORY[market]
        return mapped if mapped is not None else market
    return market


def outcome_for_leg(leg):
    """Engine-style outcome string for a story leg, or None when the leg
    carries no derivable outcome (never raises). The leg's direction is
    always "over" for selections (rule 17 bans Under legs), except the
    Both-Halves-No leg whose outcome is "No"."""
    if not isinstance(leg, dict):
        return None
    # §3(a) arms carry their outcome explicitly (Double Chance labels,
    # Goal Bounds ranges, RTG combos, OR "Yes") — it is authoritative.
    if leg.get("outcome"):
        return leg["outcome"]
    market = leg.get("market")
    line = _fmt_line(leg.get("line"))
    team = (leg.get("team") or "").lower()
    if market == "Over/Under":
        return "Over %s" % line if line else None
    if market == "BTTS":
        return "Yes"
    if market == "Team Over":
        return "Over %s" % line if line else None
    if market == "1X2":
        return {"home": "Home", "away": "Away",
                "draw": "Draw"}.get(team)
    if market == "DNB":
        return {"home": "Home", "away": "Away"}.get(team)
    if market == "AH":
        # Fix 6 adaptation (merge, 5 Dec 2026): the leg's line is the
        # HOME-signed line (Away +1.0 -> hcp=-1), but the outcome string
        # is the book label, which carries the SIDE line ("Away (+1.0)",
        # matching the engine's outcome). The builders store that book
        # label as outcome_label — prefer it. Without a stored label
        # the derivation below is live's exact behaviour (line as-is).
        if leg.get("outcome_label"):
            return leg["outcome_label"]
        if team in ("home", "away") and leg.get("line") is not None:
            return "%s (%+g)" % (team.capitalize(), float(leg["line"]))
        return None
    if market == "Win Either Half":
        return "Yes"
    if market in ("Clean Sheet", "Win To Nil"):
        return "Yes"
    if market in ("H1 Over 0.5", "H2 Over 0.5"):
        return "Over 0.5"
    if market == "Both Halves Under 1.5 - No":
        return "No"
    if isinstance(market, str) and (
            market.startswith("Total ") or market.startswith("Team ")):
        return "Over %s" % line if line else None
    return None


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


def _pick_confidence_pct(leg):
    """Calibrated confidence on the engine's 0-100 scale: the leg's
    combined-score confidence_adj (final_p minus the interim band
    discount) * 100 when the score was computed, else final_p * 100.
    The band discount is the approved interim calibration (plan SS15);
    it is NOT re-fitted here."""
    if not isinstance(leg, dict):
        return 0.0
    score = leg.get("score") or {}
    adj = score.get("confidence_adj")
    if adj is not None:
        return round(float(adj) * 100.0, 1)
    return round(float(leg.get("final_p") or 0.0) * 100.0, 1)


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
def _candidate_market(cand):
    """Canonical market string of an engine candidate. Accepted candidate
    shape (grounded in the 4 Dec verdicts.json flat verdicts): {"market",
    "outcome", "value_edge" | "calibrated_edge" (points), "raw_prob"
    (0-100)}. "market_name"/"bookAs" and a nested score.edge are accepted
    as fallbacks; p_stats (0-1 fraction) is accepted for raw_prob."""
    if not isinstance(cand, dict):
        return None
    return (cand.get("market") or cand.get("market_name")
            or cand.get("bookAs"))


def _candidate_edge(cand):
    """Calibrated edge (points) of an engine candidate, or None."""
    if not isinstance(cand, dict):
        return None
    for key in ("calibrated_edge", "value_edge", "edge"):
        v = cand.get(key)
        if isinstance(v, (int, float)):
            return float(v)
    score = cand.get("score")
    if isinstance(score, dict):
        v = score.get("edge")
        if isinstance(v, (int, float)):
            return float(v)
    return None


def _candidate_raw_prob(cand):
    """Raw probability (0-100) of an engine candidate, or None. raw_prob
    is the engine's 0-100 scale (verdicts.json); p_stats is a 0-1
    fraction and is scaled x100."""
    if not isinstance(cand, dict):
        return None
    for key in ("raw_prob", "raw"):
        v = cand.get(key)
        if isinstance(v, (int, float)):
            return float(v)
    p = cand.get("p_stats")
    if isinstance(p, (int, float)):
        return float(p) * 100.0
    return None


def _pre_story_max_edge_candidate(engine_candidates):
    """The engine's pre-story max-EDGE candidate: max calibrated edge
    among candidates with raw_prob >= 50% (extended D-c C1). Returns
    (candidate_or_None, n_eligible)."""
    eligible = []
    for cand in engine_candidates or []:
        raw = _candidate_raw_prob(cand)
        edge = _candidate_edge(cand)
        if raw is None or edge is None:
            continue
        if raw >= 50.0:
            eligible.append((edge, cand))
    if not eligible:
        return None, 0
    eligible.sort(key=lambda t: t[0], reverse=True)
    return eligible[0][1], len(eligible)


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
                    "family": family_of_market(market, leg.get("story")),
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


def _canonical_outcome(outcome):
    """Meaning of an outcome string as a structured tuple (Fix-9,
    D-67): the side / line / set the outcome MEANS, not its wording.
    "Over 2.5", "Over 2.5 goals", "o 2.5" and "Over 2.50" all mean
    ("over", 2.5); "Home", "Home Win" and "1" all mean ("side",
    "home"); "Home or Draw" and "1X" both mean the {home, draw} set;
    "Yes", "GG Yes" and "BTTS Yes" all mean ("yes",); "Away (+1.0)"
    and "Away +1.0" both mean ("ah", "away", 1.0). Anything
    unrecognised canonicalises to its normalised wording (case and
    whitespace folded), so wording-only differences still agree.
    Returns None for a non-string / empty outcome."""
    if not isinstance(outcome, str):
        return None
    s = " ".join(outcome.strip().lower().split())
    if not s:
        return None
    m = re.match(r"^(over|under|o|u)\s+(\d+(?:\.\d+)?)\b", s)
    if m:
        kind = "over" if m.group(1) in ("over", "o") else "under"
        return (kind, float(m.group(2)))
    m = re.match(r"^(home|away)\s*\(?\s*([+-]?\d+(?:\.\d+)?)\s*\)?$", s)
    if m:
        return ("ah", m.group(1), float(m.group(2)))
    if s in ("1x", "12", "x2"):
        return ("dc", frozenset(
            {"1x": ("home", "draw"), "12": ("home", "away"),
             "x2": ("draw", "away")}[s]))
    m = re.match(r"^(home|away|draw)\s*(?:or|/)\s*(home|away|draw)$", s)
    if m and m.group(1) != m.group(2):
        return ("dc", frozenset((m.group(1), m.group(2))))
    side = {"home": "home", "home win": "home", "1": "home",
            "away": "away", "away win": "away", "2": "away",
            "draw": "draw", "x": "draw"}
    if s in side:
        return ("side", side[s])
    if s in ("yes", "gg yes", "btts yes"):
        return ("yes",)
    if s in ("no", "gg no", "btts no"):
        return ("no",)
    if re.match(r"^\d+\s*-\s*\d+$", s):
        return ("range", s.replace(" ", ""))
    if s == "both teams":
        return ("both_teams",)
    return ("text", s)


def _outcomes_agree(a, b):
    """True when two outcome strings mean the same selection (Fix-9,
    D-67): their canonical meanings (see _canonical_outcome) are
    equal. A wording-only difference agrees; a different side, line
    or set does not. False when either side carries no outcome."""
    if a is None or b is None:
        return False
    ca, cb = _canonical_outcome(a), _canonical_outcome(b)
    if ca is None or cb is None:
        return False
    return ca == cb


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


def get_story_pick(event_id, fixture_data, mode=None, config=None,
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
        verdict = select_fixture(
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
                               run_date=None):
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
    main_ids = {v.get("eventId") for v in main_verdicts
                if isinstance(v, dict)}
    added, overlap = [], []
    for v in early_verdicts:
        if not isinstance(v, dict) or not v.get("eventId"):
            continue
        if v["eventId"] in main_ids:
            overlap.append(v["eventId"])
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
        "early_file": os.path.basename(early_path)}
    benchmark = build_price_only_top40(merged)
    summary["benchmark_legs"] = len(benchmark["legs"])
    picks = [leg_to_pick(v.get("eventId"), v) for v in merged]
    summary["n_picks"] = sum(1 for p in picks if not p.get("no_bet"))
    summary["n_no_bet"] = sum(1 for p in picks if p.get("no_bet"))
    _atomic_write_json(
        os.path.join(out, "story_verdicts.json"),
        {"generated_at": datetime.now(timezone.utc).isoformat(),
         "selector_version": SELECTOR_VERSION,
         "mode": main_doc.get("mode"), "run_date": date_tag,
         "verdicts": merged, "summary": summary})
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
    if stash_date and want_date and stash_date != want_date:
        return {"merged": False,
                "reason": "stash run_date %r != run date %r"
                          % (stash_date, want_date),
                "n_main": None, "n_early": 0, "n_added": 0,
                "n_overlap": 0, "added_ids": [], "overlap_ids": [],
                "benchmark_legs": None, "picks_rewritten": False}
    with open(main_path, encoding="utf-8") as f:
        main_doc = json.load(f)
    main_ids = {v.get("eventId") for v in (main_doc.get("verdicts") or [])
                if isinstance(v, dict)}
    early_only = [v for v in (stash_doc.get("verdicts") or [])
                  if isinstance(v, dict) and v.get("eventId")
                  and v["eventId"] not in main_ids]
    if not early_only:
        return None
    return merge_early_story_verdicts(main_path, stash_path,
                                      out_dir=out_dir, run_date=run_date)


def run_board(events, fd_by_id=None, last5_by_id=None,
              enrichment_by_id=None, out_dir=None, run_date=None,
              engine_verdicts_by_id=None, mode=None, config=None,
              config_path=None, env=None, devig_hook=None,
              devig_method=None, fallback_fn=None, m2=None,
              summary_extra=None, engine_candidates_by_id=None,
              engine_final_picks_by_id=None):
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
            engine_final_pick=(engine_final_picks_by_id or {}).get(eid))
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
        write_story_verdicts(os.path.join(out_dir, "story_verdicts.json"),
                             verdicts, run_date=run_date, mode=mode,
                             summary=summary)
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
                     m2=None):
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
            mode="shadow")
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
