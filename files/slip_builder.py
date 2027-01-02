#!/usr/bin/env python3
"""Config-driven slip construction for the GOAT Neural Engine (NE14).

Builds the APPROVED 14-slip structure — the 10 slips (Peter, 2 Dec 2026
~08:47 WAT, "Yes, build it as defined"), which replace plan section 14's
22 categories, plus the 11th slip, xg_10 (Peter-ordered 5 Dec 2026
~23:58 WAT, issue #12: the top 10 legs by combined score among legs
whose fixture carries xG data), plus the 12th slip, NONSENIOR (D-17,
Peter 10 Dec 2026: junior / reserve / youth / women's fixtures get
their own slip instead of mixing into the senior slips), plus the 13th
slip, top_5 (Phase 4 adopted slip list, Peter 10 Dec 2026 19:50 WAT),
plus the 14th slip, goal_rush (Peter 13 Dec 2026 21:43 WAT: the
three_odds duplicate, same Tier 1 calibrated Over 1.5 pool and ranking,
max 50 legs, no [3,4) band stop). While the Phase 4 flag is OFF the
board is 13 slips: top_5 (the only phase4_only category) drops out,
goal_rush stays (see the Phase 4 gating section below). All
slip-construction parameters live in slips_config.json — tiers, caps,
bands, the Tier 4 quota rule, family definitions, eligibility
thresholds, pools, build order and board order.
This module contains NO category lists, market lists, time windows, leg
caps or odds bands of its own; it reads them from the config.

Slip-eligibility contract (C-plus, Peter 12 Dec 2026; F-350/F-351):
every assigned selection is slip-eligible. Labels -- negative
EV/value/confidence, thin data, story disagreement, M1, a weak or
absent evidence/swap-target audit, a missing verifier block -- are
a ranking penalty (25 pts per label, clean legs first), never
exclusion. Only product/integrity definitions remain: SELECTION
verdict, non-Under direction (rule 17 pivot upstream), and the
cut-family whitelist. Precedence for all of this:
DIRECTIVE_REGISTER.md.

Family categories (match_result_10, halves_10, corners_10) draw
candidate legs from each eligible fixture's evaluated_families
best_line for the family's source families (config
build.best_line_families), positive calibrated edge only, plus the
fixture's final selection when it is itself in the family — one leg
per fixture, ranked by calibrated edge, cap 10, thin days book short.

Build order (config global.build_order): 3 odds first, Lottery
second and complete forty when its sanity fence allows (Peter
23 Dec 2026), then the short accuracy and strategy slips, Bold
and Long bands, and the shadow and early slips. The
NONSENIOR slip (tier 6) builds with the Tier 5 group; it is NOT tier 5,
so its legs never enter the thousand_odds composite rest pool (which
is the Tier 5 union).
Board order (config global.board_order): 3 odds, Goal Rush, Top 5,
100 odds, 1000 odds, Lottery ticket, 20,000 odds, Defensible 10,
Match result 10, Halves 10, Corners 10, xG 10, NONSENIOR (tier 6),
Overnight.

D8 slip honesty (3 Dec 2026): every built slip carries an "honesty"
diagnostics dict (see slip_honesty.py) — the acca gap (claimed vs
honest hit rate), the outlier-robust edge summary, and the
slip-level Kaunitz consensus-outlier flag (reusing the live S6
screen). All three checks are REPORT-ONLY: no leg is removed and no
ranking changes. build_slips()/build_board() take an optional
``consensus`` argument (a loaded consensus dict, a path to a
consensus file, or None); with None the consensus check reports
"no_consensus" and the other two checks still run.

No nesting cap (7 Dec 2026, Peter's decision): a fixture may appear in
any number of slips — the 3 Dec 2026 cap of 5 slips per fixture is
removed, not raised. A leg is never removed from the board. Exposure
is still counted and reported (see build_board). The old standalone
exposure_cap.py rebalancer is still never imported or called.

Tier 1 calibrated pool (4 Dec 2026, Peter-approved plan, C2/C5
decision 4 Dec 2026 ~11:28 WAT): the three_odds slip (Tier 1) sources
from the calibrated pool — every main-run fixture rated by
tier1_ratings.rate_fixture (Dixon-Coles attack x defence lambda,
separate home/away ratings, shrunk to the league mean; home term
+0.2/-0.2; rho correction; book-implied lambda as cross-check only),
gated by the §2.1/§2.2 support test (Over 2.5 price Tier A < 1.50,
Tier B 1.50-1.69 or Tier C 1.70-2.10; combined expected goals >= 2.5,
strong >= 3.0; league prior passes; not thin-data; no
youth/reserve/U21/U23/friendlies/no-data competitions; no relegation
six-pointers; dead rubbers eligible with confirmed line-ups) and
ranked c_hat-first (the band-discounted calibrated P(Over 1.5), no
band preference). It books as FT Over 1.5 at the live book odds
(strict market id-18 lookup in the events inventory). The builder
takes optional ``events`` (loaded events.json list, a path to it, or
None), ``enrichment`` (keyed by eventId), ``league_table`` (the B2
table) and stakes labels (tier1_stakes.label_board output, or the
parsed path + as_of to label the board here); it never reads
events.json itself. Accumulate to target 2.50, hard ceiling 3.50
(try later legs that fit before stopping); 4 legs preferred, a 5th
only to reach 2.50 and only if p_model >= 75%; never 6. Book iff
legs >= 3, product >= 2.00 and joint hit rate (prod p_model) >= 25%;
otherwise no slip. The slip prints the joint hit rate, the
market-implied joint and break-even 1/odds (see slip_joint_rates).
See _build_tier1_calibrated_pool(). The 3 Dec 2026 W pool
(_build_over25_edge_pool, ranked by the Over 2.5 edge) is retired
and removed, not kept as a fallback.

The old 5-slip exposure cap (exposure_cap.py, MAX_SLIPS_PER_FIXTURE = 5)
is NOT applied as a standalone rebalancer: this module never imports
or calls it, and no rebalancing step runs over its output. There is no
nesting ceiling any more (removed 7 Dec 2026, Peter's decision): a
fixture may appear in any number of slips. Exposure is counted and
reported (see build_board) so nesting stays visible.

NE25 (2 Dec 2026): the three_odds slip (Tier 1) no longer sources from
the board's selected legs. Its build carries pool_source
"totals_best_line": the pool is every fixture whose evaluated totals
best line — evaluated_families.totals.best_line, emitted by the
analysis stage as the totals family's best line by combined score — IS
Over/Under Over 1.5, not thin_data, with the story engine's pick on
that same line, and the line's raw probability >= 65%. The legs are
synthetic verdict-shaped dicts built from the line (marked
sourced_from="totals_best_line", evaluated_not_selected=True,
h2h_check="unavailable"); they carry no goal_verifier block, because
that block describes the selected pick, not the line. The line has no
evidence-audit verdict and no H2H Over 1.5 rate exists in the archive,
so both are recorded unavailable, never invented. See
_build_totals_best_line(). Superseded 4 Dec 2026 (C2/C5 decision):
three_odds now sources from tier1_calibrated_pool; the totals-line
builder is retained but no live category uses it.

Backward-compatible surface (kept for the regen / booking / report
drivers): load_config, category_names, display_map, singles_categories,
never_rebook_categories, global_caps, kickoff_dt, split_by_kickoff,
split_for_site_cap, build_slips(verdicts, board_lists, cfg,
exclude_event_ids, regen_time, consensus, events). build_slips()
ignores board_lists (the old merge board lists no longer exist — pools
are computed here among eligible legs only) but keeps the parameter so
existing callers (build_report.build_slips, book_main_slips.categories)
keep working. build_board() is the full entry point: it also returns
pools, eligibility counts and exposure. ``events`` (optional) is the
events inventory for the three_odds calibrated pool — a loaded
events.json list, a path to it, or None (no inventory: three_odds
builds empty with the reason recorded). ``enrichment`` (optional) is
the enrichment dict keyed by eventId (a path, a dict, or None);
``league_table`` (optional) is the B2 league base-rate table (a path,
a dict, or None — None tries the default league_base_rates.json
beside this module); ``stakes_labels`` (optional) is the
tier1_stakes.label_board output, or the board is labelled here from
``stakes_parsed_path`` + ``stakes_as_of`` (+ ``team_mapping``). With
neither, the stakes gates fail open and the notes say so.
"""
import hashlib
import itertools
import json
import copy
import math
import os
import re
from datetime import datetime, timedelta, timezone

from market_register import is_gg_no, is_simulated_fixture, is_under_direction as _register_under_direction  # noqa: E402
from engine.goal_verifier_story import picks_agree  # NE25: story agreement on a
# best-line (not the selected pick) for the three_odds totals pool.
# goal_verifier_story lives in this same directory; its own import
# resolves goat_verifier_rederive from there too, so this import works
# wherever slip_builder is imported from (the live files dir is on
# sys.path as a fallback in every driver).
# Phase 5 (10 Dec 2026): slip eligibility consults the engine
# self-check block through the facade's accessor (engine_selfcheck
# block first, goal_verifier fallback). Guarded: slip_builder runs in
# run folders where the facade sits beside it; if it is ever absent
# the direct read stands, so eligibility never crashes on this.
try:
    from engine_selfcheck import verdict_check_block as _check_block
except Exception:  # noqa: BLE001 — eligibility must never crash on this
    def _check_block(v):
        if isinstance(v, dict):
            return v.get("engine_selfcheck") or v.get("goal_verifier")
        return None

try:
    import goals_rich as _goals_rich  # Peter named goal-rich list, slip builder only
except Exception:  # noqa: BLE001 — ranking bonus must never crash slips
    _goals_rich = None
try:
    import coherence_gate as _coherence_gate
except Exception:  # noqa: BLE001
    _coherence_gate = None
try:
    import board_presentation as _board_presentation
except Exception:  # noqa: BLE001
    _board_presentation = None
try:
    import family_calibration as _family_calibration  # F-358
except Exception:  # noqa: BLE001 -- haircuts must never crash slips
    _family_calibration = None
try:
    import story_gate as _story_gate
except Exception:  # noqa: BLE001
    _story_gate = None
try:
    # D8 slip honesty checks. The import is defensive: if
    # slip_honesty.py is not beside this module (e.g. a partial
    # landing), slips still build and each slip records
    # honesty {"status": "unavailable"} instead of crashing the run.
    import slip_honesty
    _HONESTY_AVAILABLE = True
except ImportError:  # pragma: no cover - missing sibling module
    slip_honesty = None
    _HONESTY_AVAILABLE = False
try:
    import p2_joint_xg as _p2  # P2 joint honesty + xG-fallback labels
except Exception:  # noqa: BLE001 - labels must never crash slips
    _p2 = None
try:
    import doctrine as _doctrine  # 14 Dec audit: EV rank + handicap cap
except Exception:  # noqa: BLE001 -- doctrine must never crash slips
    _doctrine = None
try:
    import leg_parity as _parity  # slice 2: themed/backfill parity
except Exception:  # noqa: BLE001
    _parity = None
try:
    import exposure_cap as _exposure_cap  # B5 per-fixture appearances
except Exception:  # noqa: BLE001
    _exposure_cap = None
try:
    import direction_caps as _direction  # Slice 6: direction caps
except Exception:  # noqa: BLE001 -- caps must never crash slips
    _direction = None
try:
    import slip_contract as _contract  # Q11/Q12/Q17, P1-P8
except Exception:  # noqa: BLE001 - final pass records unavailable
    _contract = None
# Slice A merged second in the D, A, B, C sequence, so the
# published-score ranking module is mandatory: absence is a
# broken run folder and fails loud, never a silent unranked pool.
import claimed_probability as _claimed_probability
import one_engine  # Slice A: published score ranking
import best40_builder as _best40
try:
    import featured12_builder as _featured12
except Exception:  # featured view never takes down adopted 51
    _featured12 = None
import board_emit63 as _emit63
import empty_majority_gate as _empty_gate

# Doctrine category context: rankers do not receive the category, so
# build_slips sets this before each category build (lottery exempt
# from EV ranking, labelled). Single-threaded builder; reset after.
_DOCTRINE_CATEGORY = [None]
# B34: strategy Goal Rush without-goals-rich take, stashed by
# _build_top_n and consumed at the end of build_slips, where the
# final shipped legs are known. Record-only harm feed input.
_GOAL_RUSH_WITHOUT = [None]


def _ev_prefix(v, category=None):
    """Doctrine EV rank prefix (neg-EV tier, unpriceable, -EV lower
    bound) or neutral zeros when killed/exempt. Inside the penalty
    tier: a negative-EV leg never fills a clean slip ahead of a
    non-negative-EV leg; ranking only, nothing blocks."""
    cat = category if category is not None else _DOCTRINE_CATEGORY[0]
    if _doctrine is None or not _doctrine.ev_rank_on():
        return (0, 0, 0, 0.0)
    if cat in _doctrine.LOTTERY_CATEGORIES:
        return (0, 0, 0, 0.0)
    return _doctrine.ev_rank_key(v)

try:
    # F5b sharp edge (Week 2): sharp_edge.py annotates legs with the
    # Pinnacle sharp edge + the report-only flag. Defensive like
    # slip_honesty: if the module is not beside this one (a partial
    # landing), slips still build -- sharp_closes are ignored and each
    # slip records that the sharp edge was unavailable instead of
    # crashing the run. D-13 (10 Dec 2026): the "sharp_edge" rank key
    # is LOCKED OUT -- it is not in VALID_RANK_KEYS, so no config can
    # name it and the sharp price can never choose a pick. The
    # ranker below stays only for the direct unit test; it is
    # unreachable from any config.
    import sharp_edge
    _SHARP_EDGE_AVAILABLE = True
except ImportError:  # pragma: no cover - missing sibling module
    sharp_edge = None
    _SHARP_EDGE_AVAILABLE = False

# Phase 4 (10 Dec 2026): the honest gap record when no Pinnacle
# close exists on disk. December 2026 OddsPapi quota is exhausted
# (250/250 used), so the 9 Dec sharp_closing.json holds 0 closes and
# 10 Dec has none at all -- the gap path is the live path today.
SHARP_GAP_REASON = ("Pinnacle close unavailable -- December quota "
                    "exhausted")


def _phase4_flag_on():
    """True when the Phase 4 sharp-reference rules are live.

    One flag, one reader: delegates to _phase4_enabled() below, which
    reads goat_scoring.phase4_price_blind_ranking() lazily via the
    sibling loader (explicit file path beside this module, immune to
    the sys.path shadowing that a bare ``import goat_scoring`` would
    hit). Default OFF: base behaviour exactly. (An earlier draft of
    this helper fell back to the env var directly when the import
    failed; that fallback is gone — the helper in goat_scoring.py IS
    the env reader, following the Phase 3 pattern, so there is exactly
    one source of truth for the flag.)
    """
    return _phase4_enabled()

try:
    # Tier 1 calibrated pool (4 Dec 2026, C2/C5): the ratings module
    # (Dixon-Coles attack x defence lambda + calibrated P(Over 1.5))
    # and the stakes module (six-pointer / dead-rubber labels +
    # line-up check). Defensive like slip_honesty: if the modules are
    # not beside this module (e.g. a partial landing), Tier 1 builds
    # empty with the reason recorded instead of crashing the run.
    # Both modules must sit beside slip_builder.py at landing.
    import tier1_ratings as _TIER1_RATINGS
    import tier1_stakes as _TIER1_STAKES
    _TIER1_MODULES_AVAILABLE = True
except ImportError:  # pragma: no cover - missing sibling modules
    _TIER1_RATINGS = None
    _TIER1_STAKES = None
    _TIER1_MODULES_AVAILABLE = False

DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "slips_config.json")

# Default B2 league base-rate table for the Tier 1 calibrated pool
# (used only when no league_table is passed in — see
# _tier1_rate_board). The table must sit beside slip_builder.py at
# landing (~/workspace/goals/daily-oracle-report-pipeline/files/
# league_base_rates.json).
DEFAULT_LEAGUE_TABLE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "league_base_rates.json")

VALID_BUILD_KINDS = ("top_n", "pool_union", "first_reach",
                     "composite_first_reach", "accumulate",
                     "best40")
# Best 40 engine pools, Peter 28 Dec 2026. Slice 2 defined
# and validated them; the slice 3 builder builds the legs.
VALID_BEST40_POOLS = ("oracle", "goat", "oracle_goat",
                      "agreement", "arbiter_final")
VALID_POOL_SOURCES = ("selected", "totals_best_line",
                      "tier1_calibrated_pool")
VALID_RANK_KEYS = ("combined_score", "edge", "edge_winsorized",
                   "calibrated_p", "story_conviction", "confidence",
                   "ev", "slip_score",
                   # Best 40 settled rankings, Peter 28 Dec 2026.
                   "oracle_rank", "probability",
                   "hybrid_oracle_goat", "weaker_probability")
# Audit section 5 (18 Dec 2026): generic per-category leg filters,
# named in build.filters. Unknown keys fail config validation, so a
# typo can never silently widen a pool. See _leg_filters_ok.
VALID_FILTER_KEYS = ("min_ev_exclusive", "audit_in", "story_exact",
                     "plus_line", "side", "exclude_gate_labels",
                     "min_data_score")
# D-13 (10 Dec 2026): "sharp_edge" is deliberately NOT a valid rank
# key. The Pinnacle sharp price is a closing-line-value REFERENCE
# only -- it is recorded on the pick, never used to choose one. Any
# config naming "sharp_edge" fails validation with SlipConfigError,
# so no slip can ever rank by it (see
# tests/test_d13_sharp_reference_only.py).
VALID_POOLS = ("eligible", "eligible_early")

# 5 Dec 2026 value fix (FIX_PLAN §5/§9, Peter-approved D-a A2 / D-b B2 /
# D-d Dd1). The floor and cut list are read from the config when present
# (global.eligibility.value_floor / .cut_families); the defaults below
# are the approved values, used when the config does not name them.
# Phase 1 (10 Dec 2026): asian_totals moved CUT -> WHITELIST, so the
# default is now the one remaining cut family only. A stale default
# here would veto asian_totals legs at slip time even though the
# register, the drivers and the merge all treat it as selectable.
VALUE_FLOOR_DEFAULT = -5.0
CUT_FAMILIES = frozenset((
    "cards_shots_fouls_offsides",))
# H1 Over 0.5 under the market-level whitelist (D-b B2, Amendment A2):
# the cut is the first-half MATCH-total market ONLY ("1st Half -
# Over/Under" / "1st Half - Total"). First-half TEAM-total Over 0.5
# ("1st Half - Home O/U" / "1st Half - Away O/U", family team_totals)
# and first-half corners Over 0.5 are KEPT families — the old cut
# (any "1st Half"-prefixed market with outcome "Over 0.5") vetoed
# them too, disagreeing with the merge (goat_merge._infer_family maps
# those to team_totals, kept). FIX (review F9, 5 Dec 2026).
# 16 Dec 2026 (Peter 09:29 WAT): the H1 Over 0.5 cut is LIFTED.
# First-half match-total Over 0.5 competes on merit like every other
# half-total line; no market/outcome veto remains here.
# Story-disagreement resolutions that release the D-d booking block.
STORY_RESOLUTION_STANDS_PREFIX = "engine_stands:"
STORY_RESOLUTION_MOVED = "moved_to_story"
# FIX (fix round 3, C9, 5 Dec 2026): the merge records
# "story_abstains:corners_no_view" when a corners pick disagrees with
# a story pick that is not a corners pick — the story has no view on
# corners (its single pick is a goals-model pick; see
# goat_merge._resolve_story), so there is no disagreement to resolve
# and the abstention releases the block exactly like a re-pick does.
# Scoped to the "story_abstains:" prefix: only the merge writes it,
# only for corners picks, and only when the story pick on record is
# not a corners pick. Any other resolution still fails closed.
STORY_RESOLUTION_ABSTAINS_PREFIX = "story_abstains:"
# FIX (review F6, 5 Dec 2026): the merge (goat_merge._resolve_story)
# records "unresolved" when a story disagreement has no recorded
# reason. That is now one shared vocabulary word: the builder
# recognises it explicitly as blocked-with-reason, instead of failing
# closed as "story_resolution_unrecognised:unresolved" (43 re-run legs
# carried the wrong reason; the blocking outcome is unchanged).
STORY_RESOLUTION_UNRESOLVED = "unresolved"
VALID_CLAUSE_KEYS = ("market_exact", "market_contains", "market_startswith",
                     "outcome_exact", "outcome_contains",
                     "outcome_startswith")


class SlipConfigError(ValueError):
    """Raised when a slips config is malformed or violates a hard cap."""


# ---------------------------------------------------------------- config

def load_config(path=None):
    """Load and validate a slips config (v2.6, 14-slip structure; 13
    while the Phase 4 flag is OFF, top_5 dropped).

    Validation is fail-closed: the category list must be exactly the
    approved slips in board order, no category may be a retired name,
    build recipes must reference slips / pools / families that exist,
    and every max_legs must sit under the global 40-leg ceiling and the
    50-leg site cap.
    """
    path = path or DEFAULT_CONFIG_PATH
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise SlipConfigError(f"{path}: config must be a JSON object")
    glob = cfg.get("global") or {}
    ceiling = glob.get("max_legs_per_slip")
    site_max = glob.get("site_max_legs")
    if not isinstance(ceiling, int) or ceiling <= 0:
        raise SlipConfigError(f"{path}: global.max_legs_per_slip must be a "
                              "positive integer")
    if not isinstance(site_max, int) or site_max <= 0:
        raise SlipConfigError(f"{path}: global.site_max_legs must be a "
                              "positive integer")
    approved = cfg.get("approved_slips")
    if not isinstance(approved, list) or not approved:
        raise SlipConfigError(f"{path}: approved_slips must be a "
                              "non-empty list")
    retired = set(cfg.get("retired") or [])
    if set(approved) & retired:
        raise SlipConfigError(
            f"{path}: approved slip(s) also listed retired: "
            f"{sorted(set(approved) & retired)}")
    board_order = (glob.get("board_order") or [])
    if board_order != approved:
        raise SlipConfigError(
            f"{path}: global.board_order must equal approved_slips in "
            "board order (Tier 1, Tier 2, Tier 3, Tier 4, Tier 5)")
    build_order = glob.get("build_order") or []
    if sorted(build_order) != sorted(approved):
        raise SlipConfigError(
            f"{path}: global.build_order must list exactly the approved "
            "slips (Tier 5 pools + Tier 4 first, then Tier 2, then Tier 3)")
    fams = (glob.get("families") or {})
    if not isinstance(fams, dict):
        raise SlipConfigError(f"{path}: global.families must be an object")
    for fam_name, fam in fams.items():
        if not isinstance(fam, dict):
            continue  # documentation keys such as "note"
        for clause in fam.get("clauses") or []:
            for key in clause:
                if key not in VALID_CLAUSE_KEYS:
                    raise SlipConfigError(
                        f"{path}: family {fam_name!r} has unknown clause "
                        f"key {key!r}")
    pools = (glob.get("pools") or {})
    for pool_name, pool in pools.items():
        if not isinstance(pool, dict):
            continue  # documentation keys such as "note"
        if pool.get("rank_key") not in VALID_RANK_KEYS:
            raise SlipConfigError(
                f"{path}: pool {pool_name!r} has unknown rank_key "
                f"{pool.get('rank_key')!r}")
        if not isinstance(pool.get("n"), int) or pool["n"] <= 0:
            raise SlipConfigError(
                f"{path}: pool {pool_name!r} n must be a positive integer")
    cats = cfg.get("categories")
    if not isinstance(cats, list) or not cats:
        raise SlipConfigError(f"{path}: categories must be a non-empty list")
    names = [c.get("name") for c in cats if isinstance(c, dict)]
    if names != approved:
        raise SlipConfigError(
            f"{path}: categories must be exactly the approved slips in "
            f"board order; got {names}")
    gate_spec = glob.get("empty_majority_gate") or {}
    if gate_spec:
        if gate_spec.get("version") != _empty_gate.CONFIG_VERSION:
            raise SlipConfigError(
                f"{path}: empty-majority gate version must be "
                f"{_empty_gate.CONFIG_VERSION}")
        if list(gate_spec.get("core") or []) != list(
                _empty_gate.CORE_CATEGORIES):
            raise SlipConfigError(
                f"{path}: empty-majority core list does not match "
                "the approved thirteen core categories")
        if list(gate_spec.get("optional") or []) != list(
                _empty_gate.OPTIONAL_CATEGORIES):
            raise SlipConfigError(
                f"{path}: empty-majority optional list does not "
                "match the approved thirteen optional categories")
        if list(gate_spec.get("retired") or []) != list(
                _empty_gate.RETIRED_CATEGORIES):
            raise SlipConfigError(
                f"{path}: empty-majority retired list does not "
                "match the six categories retired 23 Dec 2026")
        if set(approved) != set(_empty_gate.ACTIVE_CATEGORIES):
            raise SlipConfigError(
                f"{path}: approved slips must be exactly the "
                "twenty-six active categories")
        retired_defs = {
            c.get("name"): c
            for c in cfg.get("retired_categories") or []
            if isinstance(c, dict)}
        for retired_name in _empty_gate.RETIRED_CATEGORIES:
            definition = retired_defs.get(retired_name) or {}
            if definition.get("gate_class") != "retired" or not str(
                    definition.get("retired_reason") or "").strip():
                raise SlipConfigError(
                    f"{path}: retired category {retired_name!r} "
                    "needs a retired definition with a dated reason")
        overlap_exempt = set(
            (glob.get("overlap_cap") or {}).get("exempt") or [])
        if overlap_exempt != set(_empty_gate.OVERLAP_EXEMPT_CATEGORIES):
            raise SlipConfigError(
                f"{path}: overlap exemption must be the thirteen "
                "optional categories plus Lottery and Singles Basket")
    for cat in cats:
        name = cat["name"]
        if gate_spec:
            expected_class = (
                "core" if name in _empty_gate.CORE_CATEGORIES
                else "optional")
            if cat.get("gate_class") != expected_class:
                raise SlipConfigError(
                    f"{path}: category {name!r} gate_class must be "
                    f"{expected_class!r}")
        if name in retired:
            raise SlipConfigError(
                f"{path}: category {name!r} is RETIRED and must not be built")
        if not cat.get("display"):
            raise SlipConfigError(f"{path}: category {name!r} has no display name")
        if cat.get("rank_key") not in VALID_RANK_KEYS:
            raise SlipConfigError(
                f"{path}: category {name!r} has unknown rank_key "
                f"{cat.get('rank_key')!r}")
        if (cat.get("rank_key_legacy") is not None
                and cat["rank_key_legacy"] not in VALID_RANK_KEYS):
            raise SlipConfigError(
                f"{path}: category {name!r} has unknown rank_key_legacy "
                f"{cat.get('rank_key_legacy')!r}")
        max_legs = cat.get("max_legs")
        if not isinstance(max_legs, int) or max_legs <= 0:
            raise SlipConfigError(
                f"{path}: category {name!r} max_legs must be a positive integer")
        if max_legs > ceiling:
            raise SlipConfigError(
                f"{path}: category {name!r} max_legs {max_legs} exceeds the "
                f"global {ceiling}-leg ceiling")
        if max_legs > site_max:
            raise SlipConfigError(
                f"{path}: category {name!r} max_legs {max_legs} exceeds the "
                f"Bookie site cap of {site_max} legs")
        build = cat.get("build") or {}
        filters = build.get("filters")
        if filters is not None:
            if not isinstance(filters, dict) or not filters:
                raise SlipConfigError(
                    f"{path}: category {name!r} build.filters must "
                    f"be a non-empty object")
            unknown = sorted(set(filters) - set(VALID_FILTER_KEYS))
            if unknown:
                raise SlipConfigError(
                    f"{path}: category {name!r} build.filters has "
                    f"unknown key(s) {unknown}")
        kind = build.get("kind")
        if kind not in VALID_BUILD_KINDS:
            raise SlipConfigError(
                f"{path}: category {name!r} has unknown build kind "
                f"{kind!r} (want one of {sorted(VALID_BUILD_KINDS)})")
        if kind == "top_n":
            if build.get("pool") not in VALID_POOLS:
                raise SlipConfigError(
                    f"{path}: category {name!r} top_n needs pool in "
                    f"{sorted(VALID_POOLS)}")
            if not isinstance(build.get("n"), int) or build["n"] <= 0:
                raise SlipConfigError(
                    f"{path}: category {name!r} top_n needs a positive n")
            if build["n"] > max_legs:
                raise SlipConfigError(
                    f"{path}: category {name!r} top_n n {build['n']} "
                    f"exceeds max_legs {max_legs}")
            if (build.get("n_legacy") is not None
                    and (not isinstance(build["n_legacy"], int)
                         or build["n_legacy"] <= 0)):
                raise SlipConfigError(
                    f"{path}: category {name!r} top_n needs a positive "
                    f"n_legacy")
            fam = build.get("family")
            if fam is not None and fam not in fams:
                raise SlipConfigError(
                    f"{path}: category {name!r} references unknown family "
                    f"{fam!r}")
        elif kind == "best40":
            # Best 40 definitions, Peter 28 Dec 2026. Engine pool
            # and cap are the definition; the builder is slice 3.
            if build.get("engine_pool") not in VALID_BEST40_POOLS:
                raise SlipConfigError(
                    f"{path}: category {name!r} best40 needs "
                    f"engine_pool in {sorted(VALID_BEST40_POOLS)}")
            if build.get("n") != 40 or max_legs != 40:
                raise SlipConfigError(
                    f"{path}: category {name!r} best40 cap is "
                    f"forty legs, a cap and never a quota")
        elif kind == "accumulate":
            # NE24: an accumulate build accumulates eligible legs until
            # the running product first reaches the config target.
            # Same pool/filter keys as top_n, plus target and cap; the
            # take rule lives in _build_accumulate.
            # NE25: pool_source "totals_best_line" sources the pool from
            # every fixture's evaluated totals best line instead of from
            # the selected legs; "selected" (default) keeps NE24.
            if build.get("pool") not in VALID_POOLS:
                raise SlipConfigError(
                    f"{path}: category {name!r} accumulate needs pool in "
                    f"{sorted(VALID_POOLS)}")
            if build.get("pool_source", "selected") not in VALID_POOL_SOURCES:
                raise SlipConfigError(
                    f"{path}: category {name!r} accumulate needs "
                    f"pool_source in {sorted(VALID_POOL_SOURCES)}")
            if not (isinstance(build.get("target"), (int, float)) and
                    build["target"] > 0):
                raise SlipConfigError(
                    f"{path}: category {name!r} accumulate needs a "
                    "positive target")
            # 3 Dec 2026: an accumulate build may carry a ceiling (the
            # take stops BEFORE any leg that would push the running
            # product to >= the ceiling). When present it must sit above
            # the target, or the target could never be reached.
            acc_ceiling = build.get("ceiling")
            if acc_ceiling is not None and not (
                    isinstance(acc_ceiling, (int, float)) and
                    acc_ceiling > build["target"]):
                raise SlipConfigError(
                    f"{path}: category {name!r} accumulate ceiling must "
                    f"be a number above the target {build['target']}")
            # The Tier 1 calibrated pool ranks by c_hat — the
            # band-discounted calibrated P(Over 1.5) carried on the
            # synthetic leg — so its rank_key must be "calibrated_p",
            # and its joint input / floors must be the decided C2/C5
            # values (joint on p_model, floor 25%, product floor 2.00,
            # band cap 2.10, 5th-leg gate p_model >= 75%).
            if build.get("pool_source") == "tier1_calibrated_pool":
                if cat.get("rank_key") != "calibrated_p":
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool ranks by c_hat, so "
                        "rank_key must be 'calibrated_p'")
                if build.get("joint_input") not in (
                        "p_model", "c_hat", "p_market"):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool joint_input must be "
                        "'p_model', 'c_hat' or 'p_market'")
                _jf = build.get("joint_floor")
                if not (isinstance(_jf, (int, float)) and 0 < _jf < 1):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool joint_floor must be a "
                        "number in (0, 1)")
                _pf = build.get("product_floor")
                if not (isinstance(_pf, (int, float)) and 1 < _pf < 10):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool product_floor must be "
                        "a number in (1, 10)")
                # No band_cap requirement since Peter discarded
                # the Tier 1 cap of 2.10 on 24 Dec 2026.
                if "admit_band_c" in build and not isinstance(
                        build["admit_band_c"], bool):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool admit_band_c must be a "
                        "boolean")
                if build.get("fifth_key") not in ("p_model_pct", "c_hat"):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool fifth_key must be "
                        "'p_model_pct' or 'c_hat'")
                if not (isinstance(build.get("fifth_min"),
                                   (int, float)) and
                        0 < build["fifth_min"] <= 100):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool fifth_min must be a "
                        "number in (0, 100]")
                if "strict_tier" in build and not isinstance(
                        build["strict_tier"], bool):
                    raise SlipConfigError(
                        f"{path}: category {name!r} "
                        "tier1_calibrated_pool strict_tier must be a "
                        "boolean")
            if not isinstance(build.get("cap"), int) or build["cap"] <= 0:
                raise SlipConfigError(
                    f"{path}: category {name!r} accumulate needs a "
                    "positive integer cap")
            if build["cap"] > max_legs:
                raise SlipConfigError(
                    f"{path}: category {name!r} accumulate cap "
                    f"{build['cap']} exceeds max_legs {max_legs}")
            fam = build.get("family")
            if fam is not None and fam not in fams:
                raise SlipConfigError(
                    f"{path}: category {name!r} references unknown family "
                    f"{fam!r}")
        elif kind == "pool_union":
            for pool_name in build.get("pools") or []:
                if pool_name not in pools:
                    raise SlipConfigError(
                        f"{path}: category {name!r} references unknown pool "
                        f"{pool_name!r}")
            if sum(pools[p]["n"] for p in build.get("pools") or []) > max_legs:
                raise SlipConfigError(
                    f"{path}: category {name!r} pool_union nominal size "
                    f"exceeds max_legs {max_legs}")
        elif kind == "first_reach":
            if build.get("source_slip") not in names:
                raise SlipConfigError(
                    f"{path}: category {name!r} first_reach references "
                    f"unknown source slip {build.get('source_slip')!r}")
            if build.get("cap", 0) > max_legs:
                raise SlipConfigError(
                    f"{path}: category {name!r} first_reach cap exceeds "
                    f"max_legs {max_legs}")
            if not (isinstance(build.get("floor"), (int, float)) and
                    isinstance(build.get("ceiling"), (int, float)) and
                    0 < build["floor"] < build["ceiling"]):
                raise SlipConfigError(
                    f"{path}: category {name!r} first_reach needs "
                    "0 < floor < ceiling")
        elif kind == "composite_first_reach":
            for base in build.get("base_slips") or []:
                if base not in names:
                    raise SlipConfigError(
                        f"{path}: category {name!r} composite references "
                        f"unknown base slip {base!r}")
            if build.get("rest_pool") != "tier5_union":
                raise SlipConfigError(
                    f"{path}: category {name!r} composite rest_pool must "
                    "be 'tier5_union'")
            if build.get("cap", 0) > max_legs:
                raise SlipConfigError(
                    f"{path}: category {name!r} composite cap exceeds "
                    f"max_legs {max_legs}")
            if not (isinstance(build.get("floor"), (int, float)) and
                    isinstance(build.get("ceiling"), (int, float)) and
                    0 < build["floor"] < build["ceiling"]):
                raise SlipConfigError(
                    f"{path}: category {name!r} composite needs "
                    "0 < floor < ceiling")
    cfg["_path"] = path
    return cfg


def category_names(cfg):
    return [c["name"] for c in cfg["categories"]]


def all_categories(cfg):
    """Approved categories plus retired definitions. Retired
    definitions stay in the config so historical boards still
    resolve display names and odds bands; they are never built."""
    return list((cfg or {}).get("categories") or []) + \
        list((cfg or {}).get("retired_categories") or [])


def display_map(cfg):
    return {c["name"]: c["display"] for c in all_categories(cfg)}


# ------------------------------------------- D-21 product identity (10 Dec 2026)
#
# One name, one definition, one code per product (ORACLE vs GOAT AI
# decisions report D-21; ORACLE-AUDIT.md §6 item 15, A6 item 14).
# The audit's evidence: on the 30 Nov board one code (TBH3MK) served
# two different products (Top 20 and "1000 odds", both 19 legs at
# 835.00), three different products were all called "Top 40", and the
# two board files disagreed on basic counts. GOAT AI had its own
# instance on 5 Dec: twenty_thousand_odds and defensible_10 held the
# same 10 legs and were booked twice under shared code YZ36X0
# (hundred_odds / lottery_ticket shared Y1W4XM) — the Opp-1
# exact-duplicate dedup stops that shape at build time. What was
# still open: an odds-target slip that falls short keeps its target
# name — the 9 Dec "20,000 odds" slip booked 12 legs at 99.59 and was
# delivered as "20,000 odds". The rule: a slip's name, definition and
# code are one-to-one, and an odds-target slip that falls short is
# renamed to what it actually achieved.
#
# The internal name (config "name", e.g. "twenty_thousand_odds") is
# the stable key through the whole pipeline. The display name is what
# the user sees — slips.json "name", the report table, codes.json
# keys, the delivered message. The two must never be re-derived from
# each other by a second map: slips.json carries BOTH ("name" is the
# display name, "category" is the internal name) so every downstream
# consumer reads the identity off the file instead of reconstructing
# it from the config display map.

def odds_target_band(cat):
    """The odds-target band of one category, or None.

    Returns (floor, ceiling) — the accepted landing zone for the
    slip's combined odds. first_reach / composite_first_reach
    categories carry an explicit floor/ceiling band in the config
    (100 odds: 80–125; 1000 odds: 800–1250). accumulate categories
    carry a target and an optional product_floor / ceiling (3 odds:
    target 2.50, floor 2.00, ceiling 3.50; 20,000 odds: target
    20,000, no floor or ceiling, so the floor IS the target). top_n
    and pool_union categories have no odds target and return None —
    their name never renames.
    """
    if not isinstance(cat, dict):
        return None
    build = cat.get("build") or {}
    kind = build.get("kind")
    if kind in ("first_reach", "composite_first_reach"):
        floor = build.get("floor")
        ceiling = build.get("ceiling")
        if (isinstance(floor, (int, float))
                and isinstance(ceiling, (int, float))):
            return (float(floor), float(ceiling))
        return None
    if kind == "accumulate":
        target = build.get("target")
        if not isinstance(target, (int, float)):
            return None
        floor = build.get("product_floor", target)
        ceiling = build.get("ceiling")
        if not isinstance(floor, (int, float)):
            floor = target
        return (float(floor),
                float(ceiling) if isinstance(ceiling, (int, float)) else None)
    return None


def _fmt_achieved_odds(odds):
    """An achieved combined odds as a display name ("99.59 odds").

    Two decimals, thousands-separated at 1,000 and above — so an
    achieved name can never collide with a config display name
    ("100 odds", "20,000 odds" carry no decimals) and two slips
    landing on the same figure to the penny are the only collision
    left, which ensure_unique_display_names disambiguates.
    """
    return f"{float(odds):,.2f} odds"


def achieved_display_name(internal_name, combined_odds, cfg,
                          n_legs=None):
    """The user-facing name for one built slip (D-21).

    Returns (display_name, renamed, note): the config display name
    when the slip is not an odds-target slip, when it has no combined
    odds (empty slip — no product, nothing is sold), or when the
    achieved odds land inside the band; the achieved-odds name when
    an odds-target slip falls short of its band floor. Overshoot
    above the ceiling keeps the target name — the user gets MORE than
    the label promises, which is not the deception the audit targets
    (the builder already records the overshoot in the shortfall
    text). ``note`` is the rename record for the slip notes, or None.
    """
    cats = {c["name"]: c for c in all_categories(cfg)}
    cat = cats.get(internal_name)
    display = (cat or {}).get("display") or internal_name
    build = (cat or {}).get("build") or {}
    # Strategy slips (17 Dec 2026): a short top_n slip names its
    # achieved leg count, so "Corners 10" shipping 4 reads
    # "Corners 10 (4 legs)", never the full-size name.
    if build.get("rename_short") and isinstance(n_legs, int) \
            and 0 < n_legs < (build.get("n") or 0):
        achieved = "%s (%d legs)" % (display, n_legs)
        return achieved, True, (
            "renamed from '%s': shipped %d of %d legs, sold as '%s'"
            % (display, n_legs, build["n"], achieved))
    band = odds_target_band(cat)
    odds = None
    if (isinstance(combined_odds, (int, float))
            and not isinstance(combined_odds, bool)):
        odds = float(combined_odds)
    if band is None or odds is None:
        return display, False, None
    floor, _ceiling = band
    if odds >= floor:
        # Band reached but leg range missed (ceiling blocked the
        # fill): name the achieved leg count too.
        if build.get("rename_achieved") and isinstance(n_legs, int) \
                and 0 < n_legs < (build.get("min_legs") or 0):
            achieved = "%s (%d legs)" % (display, n_legs)
            return achieved, True, (
                "renamed from '%s': %d legs, below the %d-leg "
                "minimum, sold as '%s'"
                % (display, n_legs, build["min_legs"], achieved))
        return display, False, None
    if build.get("rename_achieved"):
        achieved = "%s (achieved %s)" % (display,
                                         _fmt_achieved_odds(odds))
        note = (f"renamed from '{display}': achieved {odds:.2f}, "
                f"below the {floor:g} floor, sold as '{achieved}'")
        return achieved, True, note
    achieved = _fmt_achieved_odds(odds)
    note = (f"renamed from '{display}': achieved {odds:.2f}, below "
            f"the {floor:g} floor, sold as '{achieved}'")
    return achieved, True, note


def ensure_unique_display_names(built):
    """Disambiguate display names across one built board (D-21).

    Two products must never share one user-facing name. A rename
    collision — two odds-target slips landing on the same achieved
    figure to the penny — renames the LATER slip (board order) to
    "<achieved> (target <config display>)", so the name stays honest
    about the achieved odds and unique on the board. Mutates
    ``built`` in place and returns the list of (category, old, new)
    renames it made.
    """
    seen = {}
    made = []
    for name, info in (built or {}).items():
        disp = info.get("display_name")
        if disp is None:
            continue
        if disp in seen:
            cat = (info.get("category") or {})
            target = cat.get("display") or name
            new = f"{disp} (target {target})"
            info["display_name"] = new
            info["renamed"] = True
            note = (f"display name collided with '{seen[disp]}', "
                    f"disambiguated to '{new}'")
            info.setdefault("notes", []).append(note)
            made.append((name, disp, new))
        else:
            seen[disp] = name
    return made


def canonical_product_category(entry, fallback=None):
    """One internal category identity for booking products.

    Singles Basket entries are separate products by numbered index.
    The second booker keys them by full display name, for example
    Singles Basket (separate codes) 01, while acceptance and the
    checklist use singles_basket_01. An explicit numbered category
    wins over every display number. A string singles_index is
    coerced. Otherwise derive the index from slip_id or the
    trailing number in the fallback or display name.
    """
    entry = entry or {}
    category = str(entry.get("category") or fallback or "").strip()
    explicit = re.fullmatch(r"singles_basket_(\d+)", category)
    if explicit:
        return "singles_basket_%02d" % int(explicit.group(1))
    fallback_text = str(fallback or "").strip()
    normalised_fallback = re.sub(
        r"[^a-z0-9]+", "_", fallback_text.lower()).strip("_")
    normalised_category = re.sub(
        r"[^a-z0-9]+", "_", category.lower()).strip("_")
    if category and not normalised_category.startswith("singles_basket"):
        return category
    if category == "singles_basket" or normalised_fallback.startswith(
            "singles_basket") or normalised_category.startswith(
            "singles_basket"):
        index = entry.get("singles_index")
        if isinstance(index, str) and index.strip().isdigit():
            index = int(index.strip())
        if not isinstance(index, int) or isinstance(index, bool):
            index = None
            for value in (entry.get("slip_id"), fallback_text,
                          entry.get("display_name"), category):
                match = re.search(r"(\d+)[\s\W]*$", str(value or ""))
                if match:
                    index = int(match.group(1))
                    break
        if index:
            return "singles_basket_%02d" % index
        return "singles_basket"
    return category


def _product_category(entry, fallback=None):
    return canonical_product_category(entry, fallback)


def _canonical_booked_specifier(specifier):
    if specifier is None:
        return None
    text = str(specifier).strip()
    if not text:
        return ""
    pairs = []
    for part in re.split(r"[&;]", text):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            value = value.strip()
            try:
                value = "%g" % float(value)
            except ValueError:
                pass
            pairs.append("%s=%s" % (key.strip().lower(), value))
        else:
            pairs.append(part.lower())
    return "&".join(sorted(pairs))


def booked_leg_key(leg):
    """Booked leg identity: event, market, specifier and outcome.

    The specifier is part of identity. Two legs on one event and
    market with the same outcome word and different lines are
    different selections and must never canonicalise as identical.
    Market display spelling and specifier numeric spelling are
    canonicalised the same way acceptance canonicalises them.
    """
    leg = leg or {}
    market = " ".join(str(
        leg.get("bound_market") or leg.get("market") or "").split())
    specifier = leg.get("bound_specifier", leg.get("specifier"))
    match = re.search(r"total=([0-9]+(?:\.[0-9]+)?)",
                      str(specifier or ""))
    if match and "x.5" in market.lower():
        market = re.sub(r"X\.5", "%g" % float(match.group(1)),
                        market, flags=re.I)
    return (
        str(leg.get("eventId") or leg.get("event_id") or ""),
        market.lower(),
        _canonical_booked_specifier(specifier),
        str(leg.get("bound_outcome") or leg.get("outcome") or "")
        .strip().lower(),
    )


def code_parts(value):
    """Code strings from a codes map value in any stored shape.

    Plain and comma joined strings, list values and dictionary
    values carrying a code field all split to the same parts.
    """
    if isinstance(value, dict):
        return code_parts(value.get("code"))
    if isinstance(value, (list, tuple)):
        found = []
        for item in value:
            found.extend(code_parts(item))
        return found
    return [part.strip() for part in str(value or "").split(",")
            if part.strip()]


def canonicalise_identical_code_claims(entries, leg_key=None):
    """Turn identical booked leg sets into one claim plus aliases.

    Booking drops and backfill can make two categories converge after
    slip construction has already removed exact duplicates. The share
    service then returns one code for the identical leg set. That code
    may be claimed by one canonical category only. Every other
    category is marked as an alias disclosure, with code_claim false,
    so presentation and counts cannot present it as a second coded
    category. A distinct lawful leg set keeps its own code and claim.

    The canonical category is the one whose requested leg count still
    matches its booked leg count. Ties keep the earliest entry order.
    Entries are mutated in place. The returned rows name each alias.
    """
    key_fn = leg_key or _booking_leg_key
    rows = []
    for index, item in enumerate(entries or []):
        if isinstance(item, tuple) and len(item) == 2:
            name, entry = item
        else:
            name, entry = None, item
        if not isinstance(entry, dict):
            continue
        # Alias state is recomputed from the current code and leg
        # set. A rebooked distinct lawful set must not keep stale
        # alias fields from an earlier identical set.
        for field in ("alias_of", "canonical_category",
                      "alias_categories", "alias_disclosure",
                      "code_claim", "shared_identical_leg_set"):
            entry.pop(field, None)
        code = str(entry.get("code") or "").strip()
        legs = entry.get("booked_legs") or entry.get("legs") or []
        if not code or not legs:
            continue
        try:
            leg_set = tuple(sorted(repr(key_fn(leg)) for leg in legs))
        except Exception:
            continue
        rows.append({
            "index": index, "name": name, "entry": entry,
            "category": _product_category(entry, name),
            "code": code, "legs": legs, "leg_set": leg_set,
        })
    groups = {}
    for row in rows:
        groups.setdefault(
            (row["code"].upper(), row["leg_set"]), []).append(row)
    aliases = []
    for (_code_key, _leg_set), group in groups.items():
        code = group[0]["code"]
        categories = []
        for row in group:
            if row["category"] not in categories:
                categories.append(row["category"])
        if len(categories) < 2:
            continue

        def canonical_rank(row):
            entry = row["entry"]
            requested = entry.get("requested_count",
                                  entry.get("requested"))
            booked = entry.get("booked_count", entry.get("booked"))
            if not isinstance(booked, int):
                booked = len(row["legs"])
            if isinstance(requested, int):
                return (0 if requested == booked else 1,
                        abs(requested - booked), row["index"])
            return (1, 0, row["index"])

        canonical = min(group, key=canonical_rank)
        canonical_entry = canonical["entry"]
        canonical_name = (canonical_entry.get("display_name")
                          or canonical["name"] or canonical["category"])
        alias_categories = []
        for row in group:
            if row["category"] == canonical["category"]:
                row["entry"]["canonical_category"] = canonical["category"]
                row["entry"]["code_claim"] = True
                row["entry"]["shared_identical_leg_set"] = True
                continue
            entry = row["entry"]
            entry["alias_of"] = canonical["category"]
            entry["canonical_category"] = canonical["category"]
            entry["code_claim"] = False
            entry["shared_identical_leg_set"] = True
            entry["alias_disclosure"] = (
                "Alias of %s: identical leg set and same code %s. "
                "This is not a separate category claim."
                % (canonical_name, code))
            alias_categories.append(row["category"])
            aliases.append({
                "code": code,
                "canonical_category": canonical["category"],
                "alias_category": row["category"],
                "alias_name": row["name"],
                "alias_display_name": entry.get("display_name"),
                "canonical_display_name": canonical_name,
            })
        canonical_entry["canonical_category"] = canonical["category"]
        canonical_entry["code_claim"] = True
        canonical_entry["shared_identical_leg_set"] = True
        existing = canonical_entry.get("alias_categories") or []
        canonical_entry["alias_categories"] = sorted(
            set(existing) | set(alias_categories))
    return aliases


def validate_product_identity(products, leg_key=None):
    """The one-to-one check for a board's products (D-21).

    ``products`` is an iterable of dicts with keys ``category``
    (internal name), ``name`` (display or achieved name), ``code`` and
    ``legs``. ``leg_key`` is the leg identity function. The booker
    passes its booked-leg key.

    Two categories must never claim one code. Identical leg sets may
    appear under one code only as one canonical category claim plus
    explicit alias disclosures. An alias must name the canonical
    category in alias_of and canonical_category, carry code_claim
    false, and carry a disclosure naming the canonical product, the
    code and that it is not a separate category claim. The older
    shared_identical_leg_set flag alone is not a disclosure and does
    not allow two claims. A distinct lawful leg set must carry its
    own code.
    """
    key_fn = leg_key or _booking_leg_key
    problems = []
    by_name = {}
    by_cat_code = {}
    groups = {}
    for product in products or []:
        if not isinstance(product, dict):
            continue
        category = product.get("category")
        name = product.get("name")
        code = product.get("code") or ""
        if isinstance(code, str):
            code = code.strip()
        if name and category and product.get("code_claim") is not False:
            # A disclosed alias shares the canonical display
            # name and code; it is not a second product claim.
            if name in by_name and by_name[name] != category:
                problems.append(
                    "display name %r serves two products: %s and %s"
                    % (name, by_name[name], category))
            else:
                by_name[name] = category
        if not category or not code:
            continue
        if category in by_cat_code and \
                by_cat_code[category].upper() != code.upper():
            problems.append(
                "product %s carries two codes: %s and %s"
                % (category, by_cat_code[category], code))
        else:
            by_cat_code[category] = code
        legs = product.get("legs")
        leg_set = None
        if legs:
            leg_set = tuple(sorted(repr(key_fn(leg)) for leg in legs))
        groups.setdefault(code.upper(), []).append(
            (category, name, product, leg_set))
    for code, group in groups.items():
        categories = []
        for category, _name, _product, _leg_set in group:
            if category not in categories:
                categories.append(category)
        if len(categories) < 2:
            continue
        leg_sets = {row[3] for row in group}
        if len(leg_sets) != 1 or None in leg_sets:
            problems.append(
                "code %s serves two products: %s; one code cannot "
                "name different or unproven leg sets"
                % (code, " and ".join(categories)))
            continue
        claims = []
        aliases = []
        for category, name, product, _leg_set in group:
            alias_of = product.get("alias_of")
            if alias_of and alias_of != category:
                aliases.append((category, name, product))
            else:
                claims.append((category, name, product))
        claim_categories = []
        for category, _name, _product in claims:
            if category not in claim_categories:
                claim_categories.append(category)
        if len(claim_categories) != 1:
            problems.append(
                "code %s serves two products: %s; never two category "
                "claims on one code. Keep one canonical category plus "
                "alias disclosure, or build a distinct lawful leg set"
                % (code, " and ".join(categories)))
            continue
        canonical_category, canonical_name, canonical = claims[0]
        declared_aliases = set()
        for _category, _name, _product in claims:
            declared_aliases.update(
                _product.get("alias_categories") or [])
        for category, _name, product in aliases:
            disclosure = str(product.get("alias_disclosure") or "")
            disclosure_lower = disclosure.lower()
            canonical_named = (
                canonical_category.lower() in disclosure_lower
                or str(canonical_name or "").lower() in disclosure_lower)
            if (product.get("alias_of") != canonical_category
                    or product.get("canonical_category")
                    != canonical_category
                    or product.get("code_claim") is not False
                    or category not in declared_aliases
                    or code.lower() not in disclosure_lower
                    or not canonical_named
                    or "not a separate category claim"
                    not in disclosure_lower):
                problems.append(
                    "code %s alias %s is not a proven alias disclosure "
                    "of canonical category %s; never two category "
                    "claims on one code"
                    % (code, category, canonical_category))
    return problems


def singles_categories(cfg):
    # The 14-slip structure has no singles categories (Top 10 singles is
    # a pool inside the 20,000-odds slip, not separate codes). Kept so the
    # booking driver keeps working unchanged.
    return [c["name"] for c in cfg["categories"] if c.get("singles")]


def never_rebook_categories(cfg):
    return [c["name"] for c in cfg["categories"] if c.get("never_rebook")]


def global_caps(cfg):
    glob = cfg.get("global") or {}
    return glob.get("max_legs_per_slip"), glob.get("site_max_legs")


# ---------------------------------------------------------------- helpers

def kickoff_dt(x):
    return datetime.fromisoformat(x["kickoff_wat"].replace("Z", "+00:00"))


def _hhmm(x):
    return kickoff_dt(x).strftime("%H:%M")


# Naive pipeline times are Nigerian time, never UTC. This
# matches the slip contract parser, which pins the same rule,
# so a command line regen time written without an offset and
# a kickoff written with one compare on one clock.
_WAT = timezone(timedelta(hours=1), "WAT")


def _parse_time(value):
    """Parse a regen or booking time once, at this boundary.

    The booking command line supplies the regen time as text,
    while other callers pass a datetime or None. Every consumer
    in this module goes through here, so text, a datetime and
    None all mean the same thing everywhere. Text that does
    not parse fails closed with a named error. It never falls
    back to a default time, because a wrong regen time would
    quietly admit fixtures that have already kicked off.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(
                str(value).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                "invalid regen_time: %r" % (value,)) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_WAT)
    return parsed


def combined_odds(legs):
    prod = 1.0
    for v in legs:
        prod *= float(v["odds"])
    return prod


def split_for_site_cap(legs, site_max):
    """Split a leg list into sequential parts of <= site_max legs."""
    if len(legs) <= site_max:
        return [("", list(legs))]
    parts = []
    for i in range(0, len(legs), site_max):
        chunk = legs[i:i + site_max]
        parts.append((f"_part{(i // site_max) + 1}", chunk))
    return parts


# Shared definition in board_presentation, matching the booker
# thirty minutes (F-324). The literal fallback only covers a run
# folder missing that module, and the seam test pins equality.
BOOKABLE_BUFFER_MIN = (
    _board_presentation.BOOKABLE_BUFFER_MINUTES
    if _board_presentation is not None else 30)


def kickoff_cutoff_reason(item, regen_time):
    """None when bookable at regen_time, else the named reason.

    Bookable means kickoff is more than thirty minutes after
    the rebuild time, matching the booker and release gate. A leg
    at the boundary is inside the buffer and excluded at selection,
    so a stale board rebuilt near kickoff fills from later legs
    instead of withholding at booking (23 Dec 2026).
    """
    regen = _parse_time(regen_time)
    if regen is None:
        return None
    kickoff = kickoff_dt(item)
    if kickoff <= regen:
        return "kicked_off"
    if kickoff <= regen + timedelta(minutes=BOOKABLE_BUFFER_MIN):
        return "kickoff_inside_buffer"
    return None


def split_by_kickoff(items, regen_time_wat):
    """Split fixtures/verdicts by bookable cutoff at rebuild time.

    Included holds only kickoffs more than thirty minutes after
    regen_time_wat. Past kickoffs and the buffer are excluded.
    """
    included, excluded = [], []
    for item in items:
        reason = kickoff_cutoff_reason(item, regen_time_wat)
        (excluded if reason else included).append(item)
    return included, excluded


# ---------------------------------------------------------------- ranking

def _phase7_on():
    """True when the Phase 7 flag (GOAT_PHASE7_OBJECTIVE) is ON.
    Reads the sibling goat_scoring by path (never sys.path, so a
    staging run cannot pick up the live pre-Phase-7 module). A
    missing sibling or a pre-Phase-7 module (no phase7_objective)
    means OFF — the old behaviour, never a crash."""
    gs = _goat_scoring_sibling()
    fn = getattr(gs, "phase7_objective", None) if gs is not None else None
    return bool(fn and fn())


def build_flags():
    """The rollout flags this board is being built under.

    Stamped into slips.json (16 Dec 2026): the checklist must judge
    rank order and R22 under the flags the board was built with,
    not whatever shell happens to run the checklist. A bare shell
    without the flags FAILed a correct board on lottery rank order
    and combined_score recompute that day."""
    return {"GOAT_PHASE4_PRICE_BLIND_RANKING": _phase4_enabled(),
            "GOAT_PHASE7_OBJECTIVE": _phase7_on()}


_AUDIT_LABELS = {"NOT_SUPPORTED": "audit_not_supported",
                 "WEAKLY_SUPPORTED": "audit_weakly_supported",
                 "UNVERIFIABLE": "audit_unverifiable"}


# --------------------------------------- slip blocking (audit B2-B5, C5)
# Build rules section 5, staged 18 Dec 2026. This replaces the
# C-plus labels-only rule for the named cases; the board pick is
# unchanged (F-351), only slip admission changes:
# - NOT_SUPPORTED audit: fences an unsigned row from every
#   slip, Lottery included. On the exact signed Arbiter final
#   it prints and penalty-ranks behind cleaner legs and never
#   fences, because downstream code must not erase what
#   Arbiter signed (lane 213 and lane 229, 25 Dec 2026).
#   Synthetic legs keep the audit fence only in the signed
#   leg own market (A1 adopted 25 Dec 2026 under Peter
#   delegated approval); cross-market synthetic legs carry
#   the label printed and penalty-ranked in slip_admission,
#   leg_parity.stamp_parity and oracle_views. Do not rebuild
#   the signed fence from this comment block.
# - M1 hard trigger: no clean slip; Lottery only, labelled
#   speculative on the leg and the slip.
# - thin_data: no slip at all (was config-flag-only; xG, NONSENIOR
#   and Overnight had no flag, so eligibility itself now blocks).
# - story disagreement that is weak or unverifiable (audit
#   WEAKLY_SUPPORTED/UNVERIFIABLE, or story data tier under 50):
#   no clean slip, extra ranking penalty; Lottery labelled.
# - corners leg: fixture audit SUPPORTED and a sourced corners
#   lambda on record, else the slip ships short with no code for
#   that leg. Clean-sheet leg: audit SUPPORTED, and an alternative
#   (non-board) leg only with board_pick/slip_leg/alt_reason
#   printed, else short.
# Clean means every category except lottery_ticket. Tier 1
# exception (24 Dec 2026): on the two rollover categories
# (three_odds, three_odds_enhanced) M1 and story-weak labels
# penalty-rank inside the Tier 1 pool and print in the notes;
# they do not fence. The Tier 1 spec makes story agreement a
# tie-break, not a gate, and the rollover guard Peter approved
# fences only NOT_SUPPORTED, thin data and padded filler. Every
# other clean category keeps the fence above. The carried
# Overnight record is already booked and is fenced by label only
# in the final fence (it cannot be unbooked).
LOTTERY_CATEGORY = "lottery_ticket"
# Peter, 20 Dec 2026: the 3 odds rollover slip and its Enhanced
# paired trial accept no thin leg and no padded filler. Only
# slip-eligible Tier 1 Over 1.5 legs, max 5, may ship, and only
# inside the [3.00, 4.00) band. Below the band the slip publishes
# empty with the reason and mints no code, never a renamed short
# slip and never a filler leg added to reach 3.00.
ROLLOVER_GUARD_CATEGORIES = frozenset(
    {"three_odds", "three_odds_enhanced"})


def rollover_guard_build(name, cfg=None):
    """Build config when `name` carries the rollover guard, else
    None. The config flag and the category name must agree, so a
    renamed or copied category cannot silently lose the guard."""
    if name not in ROLLOVER_GUARD_CATEGORIES:
        return None
    for cat in (cfg or {}).get("categories") or []:
        if isinstance(cat, dict) and cat.get("name") == name:
            build = cat.get("build") or {}
            return build if build.get("rollover_guard") else None
    # No config supplied: the named categories are guarded by
    # definition at the shipped band.
    # rule-map: D31 effect=floor lines=2
    return {"target": 3.0, "ceiling": 4.0, "cap": 5,
            "optimizer": {"booked_min_legs": 3}}
STORY_WEAK_DATA_TIER = 50.0
STORY_WEAK_EXTRA_PENALTY_PTS = 25.0


def _gate_false(v):
    """True when an earlier gate marked this leg slip-ineligible.

    False wins over every pool, refill and alternative route:
    ranked_eligible drops such a leg, so totals, Tier 1, family,
    extension and refill pools reading verdicts directly must drop
    it too. A false this builder stamped itself (basis
    "slip_builder", the contract-ineligible stamp) is not an
    earlier gate's verdict and does not count here, or a leg could
    never become eligible again on a rebuild and the deliberately
    broader totals/Tier 1 sourcing would collapse to the selected
    pool. Top-level and nested one_engine marks both count."""
    if not isinstance(v, dict):
        return False
    nested = v.get("one_engine") if isinstance(
        v.get("one_engine"), dict) else {}
    if nested.get("slip_eligible_basis") == "slip_builder":
        return False
    return (v.get("slip_eligible") is False
            or nested.get("slip_eligible") is False)


def audit_verdict(v):
    """Evidence-audit verdict judging the shipped leg. A SWAP leg is
    judged on its target audit, never the original pick.

    B3 closeout 18 Dec 2026: one NOT_SUPPORTED leg booked on the
    Lottery because the label sat where this reader never looked.
    The label can live in the direct evidence_verdict stamp or in
    engine_selfcheck.evidence_audit, not only goal_verifier.
    NOT_SUPPORTED in any of them wins, fail closed.

    One label truth (20 Dec 2026): the slip pool reads the same
    accepted label as the header and the cards. A stale audit
    (audited at 1.45, shipped at 1.46) reads UNVERIFIABLE here
    too, never SUPPORTED, so a watchlist card cannot enter a
    slip through a second reader. The cure for a stale audit
    is a fresh audit at the final price, wired in build_report
    before slips build."""
    if not isinstance(v, dict):
        return None
    if _board_presentation is not None:
        return _board_presentation.accepted_audit_label(v)
    labels = []
    if v.get("evidence_verdict"):
        labels.append(str(v["evidence_verdict"]))
    esc = v.get("engine_selfcheck") or {}
    if isinstance(esc, dict):
        labels.append(
            (esc.get("evidence_audit") or {}).get("verdict"))
    gv = v.get("goal_verifier") or {}
    if isinstance(gv, dict):
        if gv.get("action") == "SWAP":
            labels.append(
                (gv.get("swap_target_audit") or {}).get("verdict"))
        else:
            labels.append(
                (gv.get("evidence_audit") or {}).get("verdict"))
    if "NOT_SUPPORTED" in labels:
        return "NOT_SUPPORTED"
    for label in labels:
        if label:
            return label
    return None


def is_m1(v):
    gv = (v or {}).get("goal_verifier") or {}
    return isinstance(gv, dict) and _trigger_of(gv) == "M1"


def story_weak_disagreement(v):
    """Story disagrees and the disagreement is weak/unverifiable:
    audit not SUPPORTED, or story data tier under 50."""
    if not isinstance(v, dict) or v.get("story_disagrees") is not True:
        return False
    if audit_verdict(v) in ("WEAKLY_SUPPORTED", "UNVERIFIABLE"):
        return True
    tier = _num(v.get("story_data_100"))
    return tier is not None and tier < STORY_WEAK_DATA_TIER


def _arbiter_final(v):
    """Arbiter final selection, one definition in leg_parity."""
    if _parity is not None:
        return _parity.arbiter_final(v)
    # Explicit stamp only, lane 229: mode live alone rides
    # No bet rows and refused finals and never proves a
    # signed final. An explicit false stamp wins.
    v = v or {}
    if v.get("arbiter_final") is True:
        return True
    if v.get("arbiter_final") is False:
        return False
    return v.get("source") == "arbiter_final"


def speculative_labels(v, cfg=None):
    """Printed ranking labels for M1 and story-weak disagreement.

    These labels penalty-rank on every slip. They do not fence a
    clean slip and they do not need a Lottery exception."""
    out = []
    if is_m1(v):
        out.append("m1_hard_trigger")
    if story_weak_disagreement(v):
        out.append("story_weak_disagreement")
    return out


def tier1_labels(v):
    """Labels that penalty-rank a leg inside the Tier 1 pool.

    M1 and story-weak disagreement (speculative_labels) plus a
    weakly supported or unverifiable audit. NOT_SUPPORTED is not
    a label here: it fences the Tier 1 pool outright, with thin
    data and padded filler, under the rollover guard. Each label
    carries the house 25 point ranking penalty."""
    out = list(speculative_labels(v))
    audit = audit_verdict(v)
    if audit == "WEAKLY_SUPPORTED":
        out.append("audit_weakly_supported")
    elif audit == "UNVERIFIABLE":
        out.append("audit_unverifiable")
    return out


def lottery_speculative_labels(v, cfg=None):
    """Printed labels on the Lottery coverage ticket.

    Wider than speculative_labels: story disagreement and audit
    weakness label a Lottery leg without changing clean-slip
    admission, where those labels already rank or fence by
    their own rules. Keeping one list for both jobs emptied
    clean family pools on 23 Dec 2026.
    """
    out = speculative_labels(v, cfg)
    if isinstance(v, dict) and v.get("story_disagrees") is True \
            and "story_weak_disagreement" not in out:
        out.append("story_unaligned")
    if audit_verdict(v) == "UNVERIFIABLE":
        out.append("audit_unverifiable")
    elif audit_verdict(v) == "WEAKLY_SUPPORTED":
        out.append("audit_weakly_supported")
    return out


def _corners_lambda(v, leg=None):
    """Sourced corners lambda record, or None. Sources, in order:
    a structured corners_lambda with a named source on the leg or
    verdict, else the evaluated corners family reason text, which
    records lambdas with their sample basis."""
    for src_ in (leg or {}, v or {}):
        rec = src_.get("corners_lambda")
        if isinstance(rec, dict) and rec.get("source") and (
                _num(rec.get("total")) is not None
                or _num(rec.get("home")) is not None):
            return rec
    fam = ((v or {}).get("evaluated_families") or {}).get("corners") or {}
    reason = fam.get("reason") or ""
    m = re.search(r"Corner lambdas H ([\d.]+) / A ([\d.]+) / total "
                  r"([\d.]+) \(([^)]+)\)", reason)
    if m:
        return {"home": float(m.group(1)), "away": float(m.group(2)),
                "total": float(m.group(3)), "source": m.group(4)}
    return None


def _stamp_corners_labels(leg, verdict=None):
    """Exact-leg corners labels, penalty-ranked, never a fence.

    24 Dec 2026 funnel fix: the supported-only corners fence
    (corners_audit_not_supported, 18 Dec 2026) was audit-staged,
    absent from the directive register, and judged the fixture
    pick in another market, not this leg. It conflicts with the
    C-plus rule that weak support is a printed label and ranking
    penalty, and with the 16 Dec 2026 decision to activate
    corners and book them. So a corners leg whose audit is weak,
    unverifiable or missing carries that label and ranks behind
    cleaner legs. An unsourced lambda record labels the same way:
    the priced leg is itself evidence a lambda existed upstream,
    and a missing stamp is a record gap, not proof of no data.
    What still blocks a corners leg is unchanged: gate-false,
    NOT_SUPPORTED audit, thin data, the speculative labels, the
    parity evidence floor, the clean lower-bound floor, and the
    never-Under rule. Idempotent: admission may judge a leg more
    than once and the penalty must not stack per call."""
    if not isinstance(leg, dict) or not is_corners_leg(leg):
        return []
    v = verdict if isinstance(verdict, dict) else leg
    labels = []
    audit = audit_verdict(leg) or audit_verdict(v)
    if audit == "WEAKLY_SUPPORTED":
        labels.extend(["corners_audit_weakly_supported",
                       "audit_weakly_supported"])
    elif audit == "UNVERIFIABLE":
        labels.extend(["corners_audit_unverifiable",
                       "audit_unverifiable"])
    elif audit is None:
        labels.append("corners_audit_missing")
    if _corners_lambda(v, leg) is None:
        labels.append("corners_lambda_unsourced")
    # Lane 386: a string gate_labels value is one label,
    # never char-split. One helper in leg_parity.
    if _parity is not None:
        gate = leg["gate_labels"] = _parity.gate_label_list(
            leg.get("gate_labels"))
    else:
        # Lane 411: mirror the helper fallback exactly. A
        # non-iterable value such as an integer is no
        # labels, never a TypeError in this stamper.
        raw = leg.get("gate_labels")
        if isinstance(raw, str):
            gate = leg["gate_labels"] = (
                [raw.strip()] if raw.strip() else [])
        elif isinstance(raw, (list, tuple, set, frozenset, dict)):
            gate = leg["gate_labels"] = list(raw)
        else:
            gate = leg["gate_labels"] = []
    added = [lbl for lbl in labels if lbl not in gate]
    gate.extend(added)
    base = _num(leg.get("ranking_penalty_pts"))
    if added and base is not None:
        leg["ranking_penalty_pts"] = base + 25.0 * len(added)
        if isinstance(leg.get("combined_score"), (int, float)):
            leg["combined_score_labelled"] = round(
                leg["combined_score"] - leg["ranking_penalty_pts"], 2)
    leg["corners_labels"] = labels
    return labels


def is_clean_sheet_leg(v):
    if not isinstance(v, dict):
        return False
    fam = (v.get("market_family") or v.get("family") or "").lower()
    market = (v.get("market") or "").lower()
    return fam == "clean_sheet" or "clean sheet" in market \
        or "win to nil" in market


def slip_ranking_labels(leg, cfg=None, category=None, verdict=None):
    """Labels that print and penalty-rank, never fence by themselves.

    Verifier, audit, support, M1, story-weak, not-in-set and
    missing corners lambda evidence all belong here. The hard
    fences live in slip_admission and leg_parity: banned
    direction, simulated fixture, gate-false, NOT_SUPPORTED,
    thin data where the category excludes it, clean floor with
    Lottery labelled below it, kickoff buffer upstream, maximum
    legs in the builder, Tier 1 Over 1.5 and cap in its pool,
    below-half suppression on the named long slips, and no
    padding in every take rule.
    """
    v = verdict if isinstance(verdict, dict) else leg
    out = []
    for label in speculative_labels(v, cfg) + speculative_labels(leg, cfg):
        if label not in out:
            out.append(label)
    audits = {audit_verdict(leg), audit_verdict(v)}
    if "NOT_SUPPORTED" in audits:
        # Printed label in every case (A1, 25 Dec 2026): on
        # the exact signed final and on a cross-market
        # synthetic leg it penalty-ranks; own-market and
        # unsigned legs also fence in slip_admission.
        out.append("audit_not_supported")
    if "WEAKLY_SUPPORTED" in audits:
        out.append("audit_weakly_supported")
    if "UNVERIFIABLE" in audits:
        out.append("audit_unverifiable")
    if audits == {None}:
        out.append("audit_missing")
    if isinstance(leg, dict) and leg.get("in_set") is False:
        out.append("not_in_set")
    if _parity is not None and isinstance(leg, dict):
        _probe = dict(leg)
        _parity.ensure_lb_fields(_probe)
        if _parity.below_clean_floor(_probe):
            out.append("below_clean_floor")
    if is_corners_leg(leg) and _corners_lambda(v, leg) is None:
        out.append("corners_lambda_unsourced")
    return out


def _leg_identity(row):
    """Booking identity of a leg or verdict row: event, market,
    specifier and outcome, normalised for comparison.

    Lane 386, 25 Dec 2026: one definition in leg_parity.
    This reader missed bookAs market and outcome keys and
    numeric or whitespace formatting, the same split class
    lane 367 found in the parity record, so it delegates
    to signed_leg_identity instead of rebuilding identity.
    """
    if _parity is not None:
        return _parity.signed_leg_identity(row)
    row = row if isinstance(row, dict) else {}
    book = row.get("bookAs") if isinstance(
        row.get("bookAs"), dict) else {}
    specifier = row.get("specifier")
    if specifier is None:
        specifier = book.get("specifier")
    specifier = str(specifier or "").strip().lower()
    if "=" in specifier:
        specifier = specifier.rsplit("=", 1)[1].strip()
    return (
        str(row.get("eventId") or row.get("event_id")
            or "").strip(),
        " ".join(str(row.get("market") or book.get("market")
                     or book.get("market_name")
                     or "").split()).lower(),
        specifier,
        " ".join(str(row.get("outcome") or book.get("outcome")
                     or book.get("selection_desc")
                     or "").split()).lower(),
    )


def _is_exact_signed_leg(leg, verdict):
    """True only when this leg is the exact signed Arbiter leg.

    Lane 350, 25 Dec 2026: one definition in leg_parity,
    shared by parity, slip admission and oracle views, so
    the surfaces cannot split again. Identity is event,
    canonical market, specifier and outcome. A copied
    signed stamp on a different market is still synthetic.
    An absent specifier proves the signed line only when
    the signed specifier is absent and the outcome carries
    the line; a generic outcome against a signed total is
    an unknown line and fences in its own market. A1
    narrows the synthetic audit fence to its own market;
    cross-market legs are labelled and penalty ranked.
    """
    if _parity is None:
        return False
    return _parity.exact_signed_leg(
        leg, verdict if isinstance(verdict, dict) else None)


_SIGNED_ODDS_FIELDS = (
    "odds", "implied_prob", "value_edge", "raw_edge",
    "claimed_raw_edge_pts", "ev_value", "odds_age_hours",
    "odds_retrieved_at", "odds_snapshot_id")


def _odds_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 1 else None


def _bind_exact_signed_odds(leg, verdict):
    """Bind one exact-identity leg to the refreshed signed row.

    Lane616 commit 6, 25 Dec 2026. The five held mismatches
    carried slip odds from an evaluated family line, a priced
    line, a totals best line, or a synthetic constructor while
    the refreshed signed verdict row held the current price on
    the exact same identity. Whenever an emitted leg identity
    equals an exact signed final, the refreshed signed row is
    the single source for odds, implied probability, edge
    fields, expected value, odds age, retrieved time, snapshot
    identity, and audit audited odds. A synthetic leg on any
    other identity keeps its own line numbers untouched, and a
    copied signed stamp never counts as exact coverage. Odds
    drift still never drops, swaps, refills, or withholds an
    open exact leg; this binds the one truthful built price.

    The signed final odds bind beside the row. A verdict row
    priced from another priced line at 2.88 beside the signed
    final at 2.94 shipped the St Johnstone against Hearts
    Lottery leg at the wrong price on 30 December 2026, so
    when the final odds differ from the row odds the leg
    claim fields restamp from the signed final in the one
    shared definition, priced from the gated verdict card
    probability claim, and the stale row claim fields never
    copy over it. Restamping again changes nothing.
    """
    if not isinstance(leg, dict) or not isinstance(verdict, dict):
        return leg
    if not _is_exact_signed_leg(leg, verdict):
        return leg
    odds = _odds_number(verdict.get("odds"))
    final = _parity.signed_final_pick(verdict) \
        if _parity is not None else None
    final_odds = _odds_number(final.get("odds")) \
        if final else None
    binding_source = "refreshed_signed_verdict_row"
    if final_odds is not None and final_odds != odds:
        if _odds_number(leg.get("odds")) != final_odds:
            for field in ("raw_prob", "c_hat", "confidence",
                          "confidence_calibrated",
                          "implied_prob", "p_push", "p_push_pct",
                          "push_split_known"):
                if verdict.get(field) is not None:
                    leg[field] = copy.deepcopy(verdict[field])
            _parity.restamp_signed_final_claims(leg, final)
        odds = final_odds
        binding_source = "arbiter_signed_final"
    elif odds is None:
        return leg
    else:
        for field in _SIGNED_ODDS_FIELDS:
            if verdict.get(field) is not None:
                leg[field] = copy.deepcopy(verdict[field])
        leg["odds"] = odds
    # Signed claimed probability first: the verdict c_hat
    # mirror can carry the other engine number on a same
    # leg same odds final, gen1217 replay3 agreement Best
    # 40. One claim binds the leg.
    claim = _parity.claimed_pct(verdict) \
        if _parity is not None else None
    if claim is None:
        claim = verdict.get("c_hat")
    if isinstance(claim, bool) or not isinstance(
            claim, (int, float)):
        claim = verdict.get("confidence")
    if isinstance(claim, bool) or not isinstance(
            claim, (int, float)):
        claim = None
    elif claim <= 1:
        claim = claim * 100.0
    if claim is not None:
        leg["c_hat"] = claim
        leg["confidence"] = claim
        leg["confidence_calibrated"] = claim
    audit = ((verdict.get("goal_verifier") or {})
             .get("evidence_audit") or {})
    audited = _odds_number(
        audit.get("audited_odds")) if isinstance(audit, dict) else None
    if audited is not None:
        leg["audited_odds"] = audited
        leg_audit = ((leg.get("goal_verifier") or {})
                     .get("evidence_audit") or {})
        if isinstance(leg_audit, dict) and leg_audit:
            leg_audit["audited_odds"] = audited
    if isinstance(leg.get("slip_leg"), dict):
        leg["slip_leg"]["odds"] = odds
    if isinstance(leg.get("board_pick"), dict):
        leg["board_pick"]["odds"] = odds
    leg["odds_binding"] = {
        "source": binding_source,
        "odds": odds,
        "implied_prob": leg.get("implied_prob"),
        "odds_age_hours": leg.get("odds_age_hours"),
        "odds_retrieved_at": leg.get("odds_retrieved_at"),
        "odds_snapshot_id": leg.get("odds_snapshot_id"),
        "audited_odds": leg.get("audited_odds"),
    }
    return leg


def _prefer_signed_row_copies(options, verdict):
    """Exact-identity dedupe keeping the signed row copy.

    Options are leg dicts or (leg, kind) pairs. When a synthetic
    copy and the signed row copy share one exact identity, the
    signed row copy survives regardless of rank, because rank
    was computed on the stale line price. Other identities keep
    their first copy and their order.
    """
    def leg_of(item):
        return item[0] if isinstance(item, tuple) else item

    def signed_copy(item):
        leg = leg_of(item)
        return bool(
            isinstance(leg, dict)
            and _is_exact_signed_leg(leg, verdict)
            and not leg.get("evaluated_not_selected"))

    kept = {}
    order = []
    for item in options or []:
        leg = leg_of(item)
        if not isinstance(leg, dict):
            order.append((False, item))
            continue
        key = _leg_identity_key(leg)
        if key not in kept:
            kept[key] = item
            order.append((True, key))
        elif signed_copy(item) and not signed_copy(kept[key]):
            kept[key] = item
    return [kept[value] if is_key else value
            for is_key, value in order]


_EXACT_CARD_PROBABILITY_FIELDS = (
    "raw_prob", "confidence", "c_hat", "confidence_calibrated",
    "ev_value", "raw_edge", "value_edge", "claimed_raw_edge_pts",
    "implied_prob", "lb_chance", "lb_ev", "lb_basis", "lb_sd",
    "lb_shrink_weight", "lb_rank_score", "p_win_pct",
    "p_push_pct", "p_lose_pct")


def _probability_incoherence(row):
    """Internal probability mismatches on one card or leg.

    Missing fields are unproven, not incoherent, and other
    proof gates judge them. A mismatch here means fields on
    the same row price different probabilities, so copying
    the row over another row would ship two truths.
    """
    if not isinstance(row, dict):
        return ["probability_row_not_a_record"]
    reasons = []
    confidence_fields = [
        _num(row.get(field)) for field in (
            "confidence", "c_hat", "confidence_calibrated")]
    present = [value for value in confidence_fields
               if value is not None]
    if any(value <= 0 or value > 100 for value in present):
        reasons.append("probability_out_of_range")
    if len(present) > 1 and max(present) - min(present) > 1.0:
        reasons.append("confidence_field_mismatch")
    c_hat = _num(row.get("c_hat"))
    if c_hat is not None and c_hat <= 0:
        reasons.append("c_hat_zero_shipped")
    odds = _num(row.get("odds"))
    push_pct = _parity._push_pct(row) if _parity is not None else (
        _num(row.get("p_push_pct")) or 0.0)
    ev = _num(row.get("ev_value"))
    if ev is not None and c_hat is not None and odds:
        if row.get("push_split_known") is False or abs(
                ev - (c_hat * odds + push_pct - 100.0)) > 0.2:
            reasons.append("ev_basis_mismatch")
    implied = _num(row.get("implied_prob"))
    if implied is not None and implied <= 1.0:
        implied = implied * 100.0
    raw = _num(row.get("raw_prob"))
    raw_edge = _num(row.get("raw_edge"))
    if None not in (raw, implied, raw_edge) and abs(
            raw_edge - (raw - implied)) > 0.2:
        reasons.append("raw_edge_mismatch")
    value_edge = _num(row.get("value_edge"))
    if None not in (c_hat, implied, value_edge) and abs(
            value_edge
            - (c_hat + 0.5 * push_pct - implied)) > 0.2:
        reasons.append("value_edge_mismatch")
    lb_ev = _num(row.get("lb_ev"))
    if lb_ev is None:
        lb_ev = _num(row.get("lower_bound_ev"))
    lb_chance = _num(row.get("lb_chance"))
    if None not in (lb_ev, lb_chance, odds):
        push_fraction = push_pct / 100.0 \
            if row.get("lb_basis") == "push_included_v2" else 0.0
        if abs(lb_ev - (lb_chance * odds
                        + push_fraction - 1.0)) > 0.0011:
            reasons.append("lb_ev_identity_mismatch")
    p_win_pct = _num(row.get("p_win_pct"))
    if None not in (p_win_pct, c_hat) \
            and abs(p_win_pct - c_hat) > 1.0:
        reasons.append("p_win_pct_mismatch")
    split = [_num(row.get(field)) for field in (
        "p_win_pct", "p_push_pct", "p_lose_pct")]
    if all(value is not None for value in split) \
            and abs(sum(split) - 100.0) > 0.6:
        reasons.append("probability_split_mismatch")
    return reasons


def _recompute_odds_derived_claims(row, odds, force=False):
    """Reprice the odds-derived claims on one row in place.

    Inputs are the row, whose probability fields already
    carry the basis to price, and the odds to price at.
    Expected value, raw and value edges, the claimed edge
    mirrors and the lower-bound fields move together from
    that one basis. Fields the row does not carry stay
    absent unless force is set, so a missing claim is still
    judged by its own proof gate. A suppressed claim stays
    suppressed. Returns False when no chance or no lawful
    odds can price the row, and the caller faults by name.
    """
    chance = _num(row.get("c_hat"))
    if chance is None:
        chance = _num(row.get("confidence"))
    if chance is None or not 0.0 < chance <= 100.0 \
            or odds is None or odds <= 1.0:
        return False
    raw = _num(row.get("raw_prob"))
    if raw is None:
        raw = chance
    implied = _num(row.get("implied_prob"))
    if implied is not None and implied <= 1.0:
        implied = implied * 100.0
    if implied is None or implied <= 0.0:
        implied = 100.0 / odds
        if force or row.get("implied_prob") is not None:
            row["implied_prob"] = round(implied, 4)
    # The percent push spelling is the one the probability
    # subset binds, so the fraction spellings move with it
    # before any claim reads the push chance.
    push_pct_field = _num(row.get("p_push_pct"))
    if push_pct_field is not None:
        row["p_push"] = round(push_pct_field / 100.0, 6)
        if row.get("p_draw") is not None:
            row["p_draw"] = row["p_push"]
    push_pct = _parity._push_pct(row) if _parity is not None \
        else (push_pct_field or 0.0)
    if row.get("p_model_pct") is not None:
        row["p_model_pct"] = chance

    def put(field, value):
        if force or row.get(field) is not None:
            row[field] = value

    if row.get("edge_suppressed") \
            or row.get("push_split_known") is False:
        for field in ("ev_value", "raw_edge", "value_edge",
                      "claimed_raw_edge_pts", "edge_live_pts",
                      "ev_printed_pts", "lb_ev",
                      "lower_bound_ev"):
            put(field, None)
        put("negative_ev", None)
        return True
    ev = round(chance * odds + push_pct - 100.0, 4)
    raw_edge = round(raw - implied, 4)
    put("ev_value", ev)
    put("ev_printed_pts", round(ev, 1))
    put("negative_ev", bool(ev < 0.0))
    put("raw_edge", raw_edge)
    put("claimed_raw_edge_pts", raw_edge)
    put("edge_live_pts", raw_edge)
    put("value_edge", round(
        chance + 0.5 * push_pct - implied, 4))
    if _parity is not None and (force or any(
            row.get(field) is not None for field in (
                "lb_chance", "lb_ev", "lower_bound_ev",
                "lb_basis", "lb_sd", "lb_shrink_weight",
                "lb_rank_score"))):
        scored = _parity.compute_lb(row, odds=odds)
        if scored:
            for field, value in scored.items():
                put(field, value)
            put("lower_bound_ev", scored.get("lb_ev"))
            put("live_rank_score", scored.get("lb_rank_score"))
    if _parity is not None:
        put("below_clean_floor",
            bool(_parity.below_clean_floor(row)))
        put("clean_floor_penalty_pts",
            _parity.clean_floor_penalty_pts(row))
    return True


def _signed_final_repair_provenance(leg, final):
    """Provenance for restamping an incoherent card.

    Returns the signed probability in percent, the signed
    odds, and the reasons the repair cannot proceed. The
    signed final record must carry a lawful probability
    and odds, the leg must already stand at the signed
    odds, and the leg must carry a repair stamp bound to
    that same signed record. A coherent leg with no such
    stamp proves nothing about where its probability came
    from, so it can never rewrite the card.
    """
    reasons = []
    if not isinstance(final, dict) or not final:
        return None, None, ["signed_final_record_missing"]
    probability = _num(final.get("probability"))
    if probability is None or not 0.0 < probability < 1.0:
        reasons.append("signed_probability_missing")
        probability_pct = None
    else:
        probability_pct = round(probability * 100.0, 4)
    odds = _odds_number(final.get("odds"))
    if odds is None:
        reasons.append("signed_odds_missing")
    elif _odds_number(leg.get("odds")) != odds:
        reasons.append("signed_odds_mismatch")
    stamped = False
    exact_stamp = leg.get("exact_final_probability_restamped")
    if isinstance(exact_stamp, dict) \
            and exact_stamp.get("source") == \
            "arbiter_final_record" \
            and probability_pct is not None:
        stamped_pct = _num(exact_stamp.get("probability_pct"))
        stamped = stamped_pct is not None and abs(
            stamped_pct - probability_pct) <= 0.1
    odds_stamp = leg.get("signed_final_odds_restamped")
    if not stamped and isinstance(odds_stamp, dict) \
            and odds_stamp.get("source") == \
            "arbiter_signed_final" and odds is not None \
            and probability is not None:
        stamped_probability = _num(odds_stamp.get("probability"))
        stamped = (
            _odds_number(odds_stamp.get("odds")) == odds
            and stamped_probability is not None
            and abs(stamped_probability - probability) <= 0.001)
    if not stamped and probability_pct is not None:
        # Hybrid category leg, gen1217 steady_5: the leg was
        # built from the verdict row, not exact_final_leg, so
        # it carries no repair stamp. Its confidence already
        # equals the signed probability while c_hat still
        # describes the other basis. That split is itself
        # provenance bound to the signed record, and the
        # restamp reads only the signed record, never the
        # leg fields. A coherent invented leg fails this
        # check because its confidence differs from signed.
        leg_confidence = _num(leg.get("confidence"))
        hybrid = leg_confidence is not None and abs(
            leg_confidence - probability_pct) <= 0.1 and any(
            _num(leg.get(key)) is not None and abs(
                _num(leg.get(key)) - probability_pct) > 1.0
            for key in ("c_hat", "confidence_calibrated"))
        stamped = bool(hybrid and _probability_incoherence(leg))
    if not stamped:
        reasons.append("repair_provenance_missing")
    return probability_pct, odds, reasons


def _restamp_from_signed_final(verdict, leg, final,
                               probability_pct, odds,
                               card_incoherence):
    """Restamp card and leg from the signed final record.

    The leg fields are never echoed. The repaired basis is
    rebuilt from the signed probability and signed odds,
    with coherence recomputed on a copy first. Only a
    coherent repaired basis binds back to the card and the
    leg, so a fault here leaves both rows untouched. The
    signed market, specifier and outcome never change.
    """
    if _parity is not None:
        # Deep copy first: exact final restamping can touch
        # nested records, and a fault here must leave the
        # verdict exactly as it arrived.
        repaired = _parity.exact_final_leg(
            copy.deepcopy(verdict))
    else:
        repaired = copy.deepcopy(verdict)
    row_odds = _odds_number(verdict.get("odds"))
    implied = _num(repaired.get("implied_prob"))
    if implied is not None and implied <= 1.0:
        implied = implied * 100.0
    restamped = bool(
        repaired.get("exact_final_probability_restamped")
        or repaired.get("signed_final_odds_restamped"))
    if not restamped and row_odds is not None \
            and row_odds != odds and implied is not None:
        # The copy still prices the row line. Scale its
        # implied chance to the signed odds, preserving the
        # margin share, or fall back to the plain implied
        # chance when the row claim sits outside its band.
        if 0.5 * (100.0 / row_odds) <= implied \
                <= 1.02 * (100.0 / row_odds):
            implied = implied * row_odds / odds
        else:
            implied = 100.0 / odds
    if implied is None or implied <= 0.0:
        implied = 100.0 / odds
    repaired["odds"] = odds
    repaired["implied_prob"] = round(min(99.9, implied), 4)
    for field in ("raw_prob", "confidence", "c_hat",
                  "confidence_calibrated", "p_win_pct"):
        repaired[field] = probability_pct
    if repaired.get("p_model_pct") is not None:
        repaired["p_model_pct"] = probability_pct
    push_pct = _num(repaired.get("p_push_pct"))
    if push_pct is None:
        push_pct = _num(final.get("p_push_pct"))
    if push_pct is None and _num(final.get("p_push")) is not None:
        push_pct = _num(final.get("p_push")) * 100.0
    if push_pct is None:
        push_pct = _num(verdict.get("p_push_pct")) or 0.0
    repaired["p_push_pct"] = round(push_pct, 4)
    repaired["p_lose_pct"] = round(
        100.0 - probability_pct - push_pct, 4)
    if not _recompute_odds_derived_claims(
            repaired, odds, force=True):
        return ["signed_final_unpriceable"]
    repaired["below_clean_floor"] = bool(
        _parity.below_clean_floor(repaired)) \
        if _parity is not None else repaired.get(
            "below_clean_floor")
    if _parity is not None:
        repaired["clean_floor_penalty_pts"] = \
            _parity.clean_floor_penalty_pts(repaired)
    incoherence = _probability_incoherence(repaired)
    if incoherence:
        return incoherence
    for field in _EXACT_CARD_PROBABILITY_FIELDS + (
            "lower_bound_ev", "p_push", "below_clean_floor",
            "clean_floor_penalty_pts", "ev_printed_pts",
            "negative_ev", "edge_live_pts", "p_model_pct"):
        if repaired.get(field) is not None:
            verdict[field] = copy.deepcopy(repaired[field])
            leg[field] = copy.deepcopy(repaired[field])
    verdict["odds"] = odds
    leg["odds"] = odds
    leg["exact_final_probability_restamped"] = {
        "source": "arbiter_final_record",
        "probability_pct": probability_pct,
    }
    repair = {
        "source": "arbiter_signed_final",
        "card_incoherence": card_incoherence,
        "probability_pct": probability_pct,
        "odds": odds,
    }
    leg["exact_card_probability_repaired"] = dict(repair)
    verdict["exact_card_probability_repaired"] = dict(repair)
    return []


def _assert_exact_signed_odds(built, verdicts):
    """Builder defence: exact legs carry the signed row odds.

    Constructors bind at build time. This final check faults by
    identity when any other path, a carried slip, a bridge leg,
    or a contract refill, emits an exact-identity leg at a
    different price, so the mismatch withholds loudly instead
    of shipping two truths for one selection.

    Lane 5996a, 29 Dec 2026: the same final pass binds the
    probability fields of an exact leg to the gated verdict
    card, which is the record validator R19 and the release
    gate reconcile against. Exact completion had stamped legs
    from the signed Arbiter probability while the gated card
    carried the coherence probability, so one selection shipped
    with two probabilities. A Best 40 engine leg is excluded:
    its probability record is the persisted engine leg, even
    when its triple matches the signed final.

    The signed final odds judge the leg beside the row. A
    row priced from another priced line at 2.88 beside the
    signed final at 2.94 never covers an exact leg at 2.88,
    and its stale claim fields never copy over a leg already
    restamped to 2.94 (St Johnstone against Hearts,
    30 December 2026). Only the gated probability subset
    binds from such a row, and every odds-derived claim on
    the leg is then recomputed from that subset at the
    signed odds. Leaving the leg expected value and edges
    on the leg basis faulted an honest coherent card at
    52 percent and odds 1.8 beside a leg at 65 percent and
    signed odds 1.9 (PR 1341 review, 2 January 2027).

    An incoherent gated card never overwrites a coherent
    exact leg after the fences, and the leg fields are
    never echoed back over the card either. A coherent leg
    with no repair provenance bound to the signed final
    record could carry an invented probability, so the
    signed odds and provenance are checked before any
    mutation and a missing provenance faults with both
    rows untouched. With provenance proven, card and leg
    restamp only from the signed final record, with
    coherence recomputed on a copy before either row
    moves, and the signed market, specifier and outcome
    unchanged. When both rows are incoherent, or the final
    leg is still incoherent after binding, the fault is
    named and the board withholds. The signed pick is
    never dropped or swapped here.
    """
    finals = {str(v.get("eventId") or ""): v
              for v in _signed_final_rows(verdicts)}
    for name, leg in _built_leg_rows(built):
        verdict = finals.get(str(leg.get("eventId") or ""))
        if verdict is None or not _is_exact_signed_leg(leg, verdict):
            continue
        final = _parity.signed_final_pick(verdict) \
            if _parity is not None else None
        final_odds = _odds_number(final.get("odds")) \
            if final else None
        row_odds = _odds_number(verdict.get("odds"))
        sourced = str(leg.get("sourced_from") or "")
        # Signed odds judge the leg before any binding
        # mutation, so an odds fault can never leave a
        # half-rewritten card behind it.
        signed = final_odds if final_odds is not None \
            else row_odds
        carried = _odds_number(leg.get("odds"))
        if signed is not None and carried != signed:
            raise ValueError(
                "exact_identity_odds_mismatch: %s %s %s %s in %s "
                "carries odds %s beside refreshed signed final "
                "odds %s" % (
                    leg.get("eventId"), leg.get("market"),
                    leg.get("specifier") or "",
                    leg.get("outcome"), name,
                    ("%.2f" % carried) if carried is not None
                    else "missing",
                    "%.2f" % signed))
        if not sourced.startswith("best40:"):
            card_incoherence = _probability_incoherence(verdict)
            leg_incoherence = _probability_incoherence(leg)
            if card_incoherence:
                # Both rows incoherent still repairs here when
                # provenance proves the signed final record:
                # gen1217 steady_5 card and leg both carried
                # confidence 57.2 beside c_hat 60.4, while the
                # signed probability was 0.572. Faulting before
                # the restamp withheld a repairable board.
                # Never echo the leg over the card. Provenance
                # and signed odds are proven first, then both
                # rows restamp from the signed final record.
                probability_pct, repair_odds, reasons = \
                    _signed_final_repair_provenance(leg, final)
                if reasons:
                    raise ValueError(
                        "exact_signed_probability_"
                        "provenance_missing: %s %s %s %s in %s "
                        "card %s provenance %s" % (
                            leg.get("eventId"), leg.get("market"),
                            leg.get("specifier") or "",
                            leg.get("outcome"), name,
                            ",".join(card_incoherence),
                            ",".join(reasons)))
                faults = _restamp_from_signed_final(
                    verdict, leg, final, probability_pct,
                    repair_odds, card_incoherence)
                if faults:
                    raise ValueError(
                        "exact_signed_probability_incoherent: "
                        "%s %s %s %s in %s card %s restamped %s"
                        % (
                            leg.get("eventId"), leg.get("market"),
                            leg.get("specifier") or "",
                            leg.get("outcome"), name,
                            ",".join(card_incoherence),
                            ",".join(faults)))
            else:
                fields = _EXACT_CARD_PROBABILITY_FIELDS
                subset = final_odds is not None \
                    and final_odds != row_odds
                if subset:
                    fields = ("raw_prob", "confidence", "c_hat",
                              "confidence_calibrated", "p_win_pct",
                              "p_push_pct", "p_lose_pct")
                for field in fields:
                    if verdict.get(field) is not None:
                        leg[field] = copy.deepcopy(verdict[field])
                if subset:
                    # The subset moved the probability basis
                    # onto a leg priced at the signed odds, so
                    # expected value, edges and the lower
                    # bound reprice from that one basis.
                    _recompute_odds_derived_claims(
                        leg, final_odds)
        if not sourced.startswith("best40:"):
            final_incoherence = _probability_incoherence(leg)
            if final_incoherence:
                raise ValueError(
                    "exact_signed_probability_incoherent: %s %s "
                    "%s %s in %s final leg %s" % (
                        leg.get("eventId"), leg.get("market"),
                        leg.get("specifier") or "",
                        leg.get("outcome"), name,
                        ",".join(final_incoherence)))
    return True


def _cross_market_synthetic(leg, verdict):
    """True for a synthetic leg in a different canonical
    market than the signed verdict on the same fixture.
    Alias spellings canonicalise to one market in
    leg_parity, so spelling cannot turn an own-market leg
    cross-market. Unknown market or a different fixture
    fails closed as not cross-market."""
    if _parity is None:
        return False
    return _parity.cross_market_synthetic(leg, verdict)


def _stamp_cross_market_audit_label(leg):
    """Printed audit label plus the A1 penalty of 25,
    enforced whether or not the label arrived first and
    idempotent on the penalty applied (lane 350)."""
    if _parity is not None:
        _parity.stamp_audit_label_penalty(leg)


def slip_admission(leg, cfg, category, verdict=None):
    """(ok, [blocking reasons]) for one leg on one category.

    The single admission function for pools, the final fence, the
    eligibility table and the gate, so table and slip cannot
    disagree. ``verdict`` is the fixture verdict when ``leg`` is a
    family alternative.

    Only hard rules fence here. Verifier, audit weakness,
    UNVERIFIABLE support, M1, story-weak disagreement, not-in-set
    state and missing corners lambda print and penalty-rank
    through slip_ranking_labels and penalty_pts. Corners and
    clean-sheet legs have no supported-only fence. A synthetic
    clean-sheet alternative still needs its board pick, slip leg
    and alternative reason printed, because that disclosure is
    the transparency proof for a leg that differs from the board
    pick.
    """
    v = verdict if isinstance(verdict, dict) else leg
    reasons = []
    # The exact signed leg may carry a cleared stale uniform
    # 1X2 placeholder suppression (see _exact_final_leg).
    # The verdict row still records the old gate false, so
    # reading it beside the cleared exact leg would fence
    # the final on a reason already proven not to price
    # its market. Any other gate false still fences.
    _cleared_exact = bool(
        leg.get("exact_final_suppression_cleared")
        and not _gate_false(leg)
        and _is_exact_signed_leg(
            leg, verdict if isinstance(verdict, dict) else None))
    if (_gate_false(v) or _gate_false(leg)) \
            and not _cleared_exact:
        reasons.append("gate_false_slip_ineligible")
    if is_simulated_fixture(v) or is_simulated_fixture(leg):
        reasons.append("srl_simulated")
    if is_under_direction(leg):
        # Covers Under, GG-No and Both Halves Under 1.5 Yes.
        # Both Halves Under 1.5 No is lawful and passes.
        reasons.append("under_direction")
    # Lane 213, 25 Dec 2026: the audit label ranks a signed
    # Arbiter final behind cleaner legs and prints on the card.
    # It never fences the final out of a slip, because
    # downstream code must not erase what Arbiter signed.
    # Manama Club and USM Blida reached no slip leg that day
    # through this fence. Unsigned rows keep the fence, and
    # lane 284 scopes the exemption to the exact signed leg
    # by identity. A1 adopted 25 Dec 2026 under Peter
    # delegated approval narrows the synthetic audit fence
    # to its own market: a cross-market synthetic leg keeps
    # the audit label printed and penalty-ranked and does
    # not fence on it, an own-market synthetic leg keeps
    # the audit fence, and thin data fences either way.
    exact_final = _is_exact_signed_leg(
        leg, verdict if isinstance(verdict, dict) else None)
    cross_market = (not exact_final and _cross_market_synthetic(
        leg, verdict if isinstance(verdict, dict) else None))
    if (audit_verdict(v) == "NOT_SUPPORTED" or
            audit_verdict(leg) == "NOT_SUPPORTED"):
        if cross_market:
            _stamp_cross_market_audit_label(leg)
        elif not exact_final:
            reasons.append("audit_not_supported")
    if (v.get("thin_data") or leg.get("thin_data")) \
            and not exact_final:
        reasons.append("thin_data")
    # Judgement labels penalty-rank everywhere (Peter 24 Dec
    # 2026 discard authorisation; directive register rules 3
    # and 4): M1 and story-weak disagreement stamp gate_labels
    # and ranking penalty through slip_ranking_labels, and
    # never fence a clean category. Hard fences that stay:
    # under direction, NOT_SUPPORTED and thin data above.
    if is_corners_leg(leg):
        # Label and penalty-rank weak exact-leg support (C-plus).
        # No corners-only fence: see _stamp_corners_labels for what
        # still blocks and why the supported-only fence went.
        _stamp_corners_labels(leg, v)
    if (is_clean_sheet_leg(leg) or category == "clean_sheet") \
            and category != LOTTERY_CATEGORY:
        # Supported-only nowhere (24 Dec 2026): a weakly
        # supported clean sheet leg ranks with its label and
        # penalty. NOT_SUPPORTED still fences an unsigned leg
        # above, for every category, and ranks a signed final.
        # The alt disclosure below still binds.
        is_alt = bool(leg.get("is_alt")) or str(
            leg.get("sourced_from") or "").startswith(
                ("family_best_line", "family_priced_line"))
        if is_alt and not (leg.get("board_pick") and leg.get("slip_leg")
                           and leg.get("alt_reason")):
            reasons.append("clean_sheet_alt_undisclosed")
    return (not reasons), reasons


def category_pool(cat, eligible, verdicts, cfg):
    """The candidate pool for one category: the same function the
    builder takes from and the eligibility table counts."""
    if _family_sources(cat):
        pool, _counts = _family_candidates(cat, eligible, verdicts, cfg)
        return pool
    return _filtered_pool(cat, eligible, cfg)


def concentration_report(name, legs, cfg=None):
    """Visible concentration caps for one slip: halves share and
    the largest market-family share against the 35% cap."""
    legs = legs or []
    cap = 0.35
    spec = ((cfg or {}).get("global") or {}).get("family_cap")
    if isinstance(spec, (int, float)) and spec:
        cap = float(spec)
    fams = {}
    for leg in legs:
        fam = (leg.get("market_family") or leg.get("family")
               or "unknown")
        fams[fam] = fams.get(fam, 0) + 1
    top_fam, top_n = (max(fams.items(), key=lambda kv: kv[1])
                      if fams else (None, 0))
    hs = halves_share(legs)
    fam_share = (top_n / len(legs)) if legs else 0.0
    return {"cap": cap, "halves_share": round(hs, 3),
            "top_family": top_fam,
            "top_family_share": round(fam_share, 3),
            "family_counts": fams,
            "over_cap": bool(legs) and (hs > cap or fam_share > cap)}


_BOOKING_HANDICAP_FAMILIES = frozenset({
    "ah", "asian_handicap", "handicap", "handicap_3way",
    "result_handicap", "asian_handicap_3way"})
_BOOKING_FAMILY_CAP_EXEMPT = frozenset({
    "three_odds", "goal_rush", "match_result_10", "halves_10",
    "corners_10", "clean_sheet"})


def _booking_family_name(leg):
    return str((leg or {}).get("market_family")
               or (leg or {}).get("family")
               or "unknown").strip().lower()


def _booking_is_handicap(leg):
    if _booking_family_name(leg) in _BOOKING_HANDICAP_FAMILIES:
        return True
    return "handicap" in str(
        (leg or {}).get("market") or "").lower()


def _booking_max_capped(n_legs, cap):
    if n_legs <= 0:
        return 0
    if n_legs < 5:
        return n_legs
    return max(1, int(math.floor(cap * n_legs + 1e-9)))


def apply_booking_cap_reserve(name, legs, pool, cfg=None):
    """Ship the cap-clean slip the booking gate will keep.

    23 Dec 2026: Long 100+ built 16 legs (7 handicap, 5 of one
    family) from a 17-leg admitted pool and Lottery built 21
    legs (12 handicap) from a 21-leg pool. The booking gate
    trimmed the cap excess and backfill had no reserve left, so
    Long booked 13/16 and Lottery 12/21. Trimming to clean at a
    shrinking denominator also overshoots: a 15-leg cap-clean
    Long subset existed. So take the largest cap-clean subset
    judged at its final size, built legs first and pool legs
    after, and leave every excess pool leg outside the slip as
    booking backfill reserve. Returns (legs, notes); the slip
    ships short and cap-clean, never padded past a cap.
    """
    legs = _one_leg_per_fixture(list(legs or []))
    if not legs or name in ("singles_basket", "lottery_ticket"):
        # Lottery fills toward forty eligible fixtures and is
        # exempt from concentration caps (Peter, 23 Dec 2026);
        # trimming it here shipped six legs from an eight-leg
        # pool on the fresh board.
        # Singles Basket is ten separate one-leg codes, never
        # one combined slip, so set caps must not trim it.
        return legs, []
    cat = next((c for c in (cfg or {}).get("categories") or []
                if c.get("name") == name), {})
    build = cat.get("build") or {}
    raw_family = build.get("family_cap")
    if raw_family is False or name in _BOOKING_FAMILY_CAP_EXEMPT \
            or build.get("best_line_families") \
            or build.get("pool_source") == "tier1_calibrated_pool":
        family_caps = {}
    elif isinstance(raw_family, dict):
        family_caps = {str(k): float(v)
                       for k, v in raw_family.items()
                       if isinstance(v, (int, float))
                       and not isinstance(v, bool)}
    elif isinstance(raw_family, (int, float)) \
            and not isinstance(raw_family, bool):
        family_caps = {"*": float(raw_family)}
    else:
        raw_global = ((cfg or {}).get("global") or {}).get(
            "family_cap")
        family_caps = {"*": float(raw_global)
                       if isinstance(raw_global, (int, float))
                       and not isinstance(raw_global, bool)
                       else 0.35}
    raw_handicap = ((cfg or {}).get("global") or {}).get(
        "handicap_cap")
    handicap_cap = float(raw_handicap) \
        if isinstance(raw_handicap, (int, float)) \
        and not isinstance(raw_handicap, bool) else 0.35
    in_legs = {str(l.get("eventId") or "") for l in legs}
    extras = [l for l in _one_leg_per_fixture(list(pool or []))
              if str(l.get("eventId") or "") not in in_legs]
    extras.sort(key=lambda v: cplus_rank_key(v, name))
    candidates = legs + extras
    target = len(legs)

    def take(n):
        kept, fam_n, handicap_n = [], {}, 0
        for leg in candidates:
            if len(kept) >= n:
                break
            fam = _booking_family_name(leg)
            caps = [cap for key, cap in family_caps.items()
                    if key in ("*", fam)]
            if any(fam_n.get(fam, 0) + 1
                   > _booking_max_capped(n, cap) for cap in caps):
                continue
            if _booking_is_handicap(leg) and handicap_n + 1 \
                    > _booking_max_capped(n, handicap_cap):
                continue
            kept.append(leg)
            fam_n[fam] = fam_n.get(fam, 0) + 1
            handicap_n += 1 if _booking_is_handicap(leg) else 0
        return kept

    for n in range(min(target, len(candidates)), 0, -1):
        kept = take(n)
        if len(kept) == n:
            break
    else:
        kept = legs
    if [l.get("eventId") for l in kept] == \
            [l.get("eventId") for l in legs]:
        return legs, []
    reserve = len(candidates) - len(kept)
    return kept, [
        "booking cap reserve: built %d cap-clean leg(s) from a "
        "%d-leg take so the booking gate trims nothing; %d pool "
        "leg(s) left outside as backfill reserve"
        % (len(kept), target, reserve)]


def apply_slip_blocking_fence(out, verdicts, cfg=None):
    """Final fence over every built slip, whatever path assembled
    it: drop legs failing slip_admission for their category (the
    slip ships short, never padded), stamp Lottery speculative
    labels, and stamp the concentration report on every slip.
    Carried Overnight legs are already booked: labelled, not
    dropped. Returns {category: dropped count}."""
    by_id = {str(v.get("eventId")): v for v in verdicts or []
             if isinstance(v, dict)}
    dropped = {}
    for name, info in (out or {}).items():
        legs = info.get("legs") or []
        kept, n_drop = [], 0
        for leg in legs:
            v = by_id.get(str(leg.get("eventId") or ""))
            ok, reasons = slip_admission(leg, cfg, name, verdict=v)
            carried = (name == "overnight"
                       and leg.get("early_pass_done"))
            if not ok and not carried:
                n_drop += 1
                continue
            labels = lottery_speculative_labels(v or leg, cfg)
            if name == LOTTERY_CATEGORY and labels:
                leg["speculative"] = True
                leg["speculative_labels"] = labels
            if carried and not ok:
                leg["carried_record_blocking_reasons"] = reasons
            kept.append(leg)
        if n_drop:
            dropped[name] = n_drop
            info["legs"] = kept
            info["combined_odds"] = (combined_odds(kept)
                                     if kept else None)
            info.setdefault("notes", []).append(
                "slip blocking fence: %d leg(s) dropped "
                "(NOT_SUPPORTED, thin, M1/story-weak on clean, "
                "corners/clean-sheet proof); ships short, never "
                "padded" % n_drop)
            if not kept and not info.get("empty_reason"):
                info["empty_reason"] = (
                    "slip blocking fence removed every leg; ships "
                    "empty, no code")
        guard = rollover_guard_build(name, cfg)
        if guard is not None and kept:
            target = float(guard.get("target") or 3.0)
            ceiling = float(guard.get("ceiling") or 4.0)
            cap = int(guard.get("cap") or 5)
            total = combined_odds(kept)
            # Tier 1 is Over 1.5 only. A source stamp is
            # evidence, never authority to widen the slip.
            bad = [l for l in kept
                   if l.get("thin_data")
                   or l.get("market") != "Over/Under"
                   or l.get("outcome") != "Over 1.5"]
            # rule-map: D31 effect=floor
            booked_min = int((guard.get("optimizer") or {}).get(
                "booked_min_legs") or 3)
            # rule-map: D31 effect=floor
            if bad or not (booked_min <= len(kept) <= cap) \
                    or total is None or not (target <= total < ceiling):
                why = ("thin or non-Tier-1 filler leg present"
                       if bad else
                       "combined odds %s below the %.2f band floor"
                       % (("%.2f" % total) if total else "unavailable",
                          target)
                       if total is not None and total < target else
                       "leg count or band ceiling outside the "
                       "rollover definition")
                dropped[name] = dropped.get(name, 0) + len(kept)
                info["legs"] = []
                info["combined_odds"] = None
                info["empty_reason"] = (
                    "rollover guard: %s; no slip, no code, never "
                    "padded" % why)
                info.setdefault("notes", []).append(
                    "rollover guard: %s; clean Tier 1 legs cannot "
                    "reach the [%.2f, %.2f) band, so the slip "
                    "publishes empty and mints no code, never "
                    "padded with a thin or filler leg"
                    % (why, target, ceiling))
                kept = []
        spec_legs = [l for l in kept if l.get("speculative")]
        info["speculative"] = bool(spec_legs)
        if spec_legs and not any("speculative:" in n for n in
                                 info.get("notes") or []):
            info.setdefault("notes", []).append(
                "speculative: %d Lottery leg(s) labelled (%s); "
                "M1/story-weak legs never enter clean slips"
                % (len(spec_legs), ", ".join(sorted({
                    x for l in spec_legs
                    for x in l.get("speculative_labels") or []}))))
        info["concentration"] = concentration_report(
            name, kept, cfg)
        if info["concentration"]["over_cap"] and len(kept) >= 4 \
                and not any("Concentration warning:" in n for n in
                            info.get("notes") or []):
            info.setdefault("notes", []).append(
                "Concentration warning: %s halves %.0f%%, top "
                "family %s %.0f%%, cap %.0f%%"
                % (name, 100 * info["concentration"]["halves_share"],
                   info["concentration"]["top_family"],
                   100 * info["concentration"]["top_family_share"],
                   100 * info["concentration"]["cap"]))
    return dropped


def verifier_labels(v):
    """F-351 C-plus verifier labels on one selection.

    Every label here ranks (25 pts each) and never blocks: a
    missing verifier block, an M1 trigger, a KEEP_LABELLED action,
    a weak/absent evidence audit, and a weak/absent swap-target
    audit. A SWAP leg is judged on its target audit only -- the
    original pick's audit never labels the shipped leg. Mirrored
    by board_gate.selection_violations (except the missing-block
    label: the board gate also runs before the verifier, where an
    absent block is not yet a label; slip building runs after it).
    """
    if not isinstance(v, dict):
        return []
    gv = v.get("goal_verifier")
    if not isinstance(gv, dict):
        return ["no_goal_verifier"]
    out = []
    if _trigger_of(gv) == "M1":
        out.append("m1_hard_trigger")
    elif gv.get("action") == "KEEP_LABELLED":
        out.append("verifier_labelled")
    if gv.get("action") == "SWAP":
        target = gv.get("swap_target_audit")
        if not isinstance(target, dict):
            out.append("swap_no_target_audit")
        elif target.get("verdict") in _AUDIT_LABELS:
            out.append("swap_target_" + _AUDIT_LABELS[
                target["verdict"]][len("audit_"):])
    else:
        audit = (gv.get("evidence_audit") or {}).get("verdict")
        if audit in _AUDIT_LABELS:
            out.append(_AUDIT_LABELS[audit])
    return out


def penalty_pts(v):
    """C-plus ranking penalty: gate labels + verifier labels.

    ranking_penalty_pts (stamped by the board gate from
    gate_labels) is the base; verifier labels not already in
    gate_labels add 25 pts each, so a leg labelled after gating
    (or never gated, e.g. legacy boards) still ranks below clean
    legs. A missing verifier block only adds when no penalty was
    stamped: synthetic family/Tier 1 legs carry their own leg
    labels and penalty, and are not verdicts awaiting a verifier.
    """
    if not isinstance(v, dict):
        return 0.0
    base = _num(v.get("ranking_penalty_pts"))
    gate = list(v.get("gate_labels") or [])
    if base is None:
        base = 25.0 * len(gate)
        extra = [label for label in verifier_labels(v)
                 if label not in gate]
    else:
        extra = [label for label in verifier_labels(v)
                 if label not in gate and label != "no_goal_verifier"]
    extra_pts = (STORY_WEAK_EXTRA_PENALTY_PTS
                 if story_weak_disagreement(v) else 0.0)
    clean_pts = 0.0
    if _parity is not None:
        # Peter, 24 Dec 2026: below the former clean floor is a
        # proportional ranking penalty, never a fence. The
        # label alone adds no flat twenty five points on top.
        _probe = dict(v)
        _parity.ensure_lb_fields(_probe)
        clean_pts = _parity.clean_floor_penalty_pts(_probe)
    return base + 25.0 * len(extra) + extra_pts + clean_pts


_PLAIN_MARKET_WORDS = (
    "draw no bet", "double chance", "1x2", "match result",
    "both halves under", "both teams to score", "gg - yes",
    "over/under", "handicap")
_EXOTIC_MARKET_WORDS = (
    "goal bounds", "excluded goals", "exact score", "multigoals",
    "multi goals", "odd/even", "clean sheet", "win to nil",
    "to score in both halves", "highest scoring half",
    "first team to score", "last team to score")
_SEMI_EXOTIC_MARKET_WORDS = (
    "team total", "2nd half", "second half", "1st half",
    "first half", "corners", "cards", "offsides", "fouls",
    "shots")


def market_plainness_penalty_pts(v):
    """Ranking penalty points for exotic market shapes.

    Plain story markets rank first at equal evidence: result,
    draw no bet, double chance, handicap, full-time Over lines,
    both teams to score Yes and Both Halves Under 1.5 No. Exotic
    variants such as goal bounds, excluded goals, clean-sheet
    variants and second-half team totals carry a small edge
    penalty. The penalty is measured in edge points and applied
    inside ranking only. It never fences a leg out of a pool, so
    a stronger exotic leg can still outrank a weaker plain leg.
    """
    if not isinstance(v, dict):
        return 0.0
    fam = str(v.get("market_family") or v.get("family") or "").lower()
    market = str(v.get("market") or "").lower()
    outcome = str(v.get("outcome") or "").lower()
    text = market + " " + outcome
    if fam in ("goal_bounds", "clean_sheet", "exact_score",
               "multigoals") or any(w in text for w in _EXOTIC_MARKET_WORDS):
        return 2.0
    if "both halves under" in market and outcome == "no":
        return 0.0
    if fam in ("1x2", "draw_no_bet", "double_chance", "totals",
               "btts", "both_halves", "handicap",
               "asian_handicap", "result_handicap") or \
            any(w in market for w in _PLAIN_MARKET_WORDS):
        return 0.0
    if fam in ("team_totals", "halves", "second_half_goals",
               "corners", "cards_shots_fouls_offsides") or \
            any(w in text for w in _SEMI_EXOTIC_MARKET_WORDS):
        return 1.0
    return 0.5


def _plain_adjusted_edge(v, edge=None):
    base = _num(edge) if edge is not None else _num(v.get("value_edge"))
    return (base or 0.0) - market_plainness_penalty_pts(v)


def _goals_rich_cfg(cfg):
    g = ((cfg or {}).get("global") or {}).get("goals_rich") or {}
    if _goals_rich is None or not g.get("enabled") or g.get("kill_switch"):
        return None
    return g


def _goals_rich_promoted(g, cat_name):
    """Peter 13 Dec 2026: active only on promoted_categories
    (three_odds/goal_rush); other categories stay shadow even
    when shadow=false. No list = legacy shadow flag governs."""
    cats = (g or {}).get("promoted_categories")
    if cats is not None:
        return cat_name in cats
    return not (g or {}).get("shadow", True)


def _goals_rich_shadow(cat_name, ranked, cfg, notes, take):
    """Named-list goal-rich order for Goal Rush; shadow logs, promoted applies.

    ranked: current penalty-ranked pool. take(ranked)->legs applies
    the category's own selection (top-n / accumulate) so shadow and
    shipped differ only by ranking. Returns legs to ship. Bonus is
    inside the penalty tier and pool is already eligible, so no
    gated/labelled leg is rescued past a clean leg; probability,
    EV, confidence and labels are untouched and printed as before."""
    g = _goals_rich_cfg(cfg)
    if g is None or cat_name not in ("goal_rush",):
        return take(ranked)
    weights = g.get("weights") or None
    shadow_ranked = _goals_rich.shadow_rank(
        cat_name, ranked, penalty_fn=penalty_pts, edge_fn=_edge_of,
        weights=weights)
    # No league cap: Peter correction 24 Dec 2026 removed
    # the maximum two legs per league proposal detail. Goal
    # rich priority ranks only, three lawful same-league legs
    # may ship subject to the other gates.
    shadow_legs = take(shadow_ranked)
    promoted = _goals_rich_promoted(g, cat_name)
    shipped = shadow_legs if promoted else take(ranked)
    for v in shipped:
        _goals_rich.annotate(cat_name, v, weights=weights)
    reg = _goals_rich.load_registry()
    mode = "promoted" if promoted else "shadow"
    notes.append(
        "goals-rich %s (Peter named list only, registry %s/%s): pool %d, bonused %d; "
        "would-be legs %s; shipped legs %s; ranking-only bonus "
        "inside penalty tier, no league cap, "
        "labels/probability/EV unchanged"
        % (mode, reg["version"], reg["hash"], len(ranked),
           sum(1 for v in ranked
               if _goals_rich.bonus(cat_name, v, weights=weights)),
           [v.get("eventId") for v in shadow_legs],
           [v.get("eventId") for v in shipped]))
    for v in shipped:
        line = _goals_rich.rationale_line(
            cat_name, v, bonus_applied=(mode == "promoted"))
        if line:
            notes.append(line)
    return shipped


def labelled_score(v):
    ls = _num(v.get("combined_score_labelled"))
    if ls is not None:
        # combined_score_labelled was stamped against the gate-label
        # penalty only; subtract any verifier-label penalty on top.
        base = _num(v.get("ranking_penalty_pts"))
        if base is None:
            base = 25.0 * len(v.get("gate_labels") or [])
        return ls - max(0.0, penalty_pts(v) - base)
    return (_num(v.get("combined_score")) or 0) - penalty_pts(v)


def _rank_combined(legs):
    return sorted(legs, key=lambda x: (penalty_pts(x), *_ev_prefix(x),
                                        -(labelled_score(x)
                                          - market_plainness_penalty_pts(x)),
                                        -(x.get("raw_prob") or 0),
                                        x["kickoff_wat"]))


def _edge_of(v):
    if v.get("ranking_edge") is not None:
        # ranking_edge may already be penalty-adjusted (board gate /
        # haircut copy); subtract penalty only when it is a raw edge.
        if v.get("combined_score_labelled") is not None and v["ranking_edge"]==v.get("combined_score_labelled"):
            return v["ranking_edge"]
        return v["ranking_edge"]-penalty_pts(v)
    sb = v.get("score_breakdown") or {}
    if isinstance(sb, dict) and sb.get("edge") is not None:
        return sb["edge"]
    return v.get("value_edge") or 0


def _rank_edge(legs):
    # Phase 7 (10 Dec 2026): with the flag ON the combined-score
    # tie-break is gone — equal-edge legs break the tie on raw
    # probability, then kickoff. The score decides nothing about
    # slip order. Flag OFF keeps the old tie-break byte-identically.
    # C-plus: penalty tier first (clean before labelled) on the
    # edge rank too; _edge_of stays the unpenalised base because
    # haircut_copy builds ranking_edge from it.
    if _phase7_on():
        return sorted(legs, key=lambda x: (penalty_pts(x), *_ev_prefix(x),
                                            -(_edge_of(x)
                                              - market_plainness_penalty_pts(x)),
                                            -(x.get("raw_prob") or 0),
                                            x["kickoff_wat"]))
    return sorted(legs, key=lambda x: (penalty_pts(x), *_ev_prefix(x),
                                        -(_edge_of(x)
                                          - market_plainness_penalty_pts(x)),
                                        -(x.get("combined_score") or 0),
                                        x["kickoff_wat"]))


def _rank_slip_score(legs):
    """Rank by Slip Score v1.0 (40P 25E 15D 10F 10S, weights
    provisional pending Peter approval). Ranking only inside
    eligibility: ineligible or missing-input legs score null
    and never rank, so they cannot fill a Slip Score slip.
    The one formula lives in slip_contract.compute_slip_score."""
    if _contract is None:
        return []
    return _contract.rank_by_slip_score(list(legs or []))


RANKERS = {"combined_score": _rank_combined, "edge": _rank_edge,
           "slip_score": _rank_slip_score}


def _rank_edge_winsorized(legs):
    """D8 opt-in rank key: rank by winsorized edge (slip_honesty).
    Falls back to the plain edge rank when slip_honesty is
    unavailable, so a config naming this key still builds."""
    if _HONESTY_AVAILABLE:
        return slip_honesty.rank_edge_winsorized(legs)
    return _rank_edge(legs)


RANKERS["edge_winsorized"] = _rank_edge_winsorized


def _rank_calibrated_p(legs):
    """Rank by c_hat descending (Tier 1 calibrated pool). Legs without
    a c_hat sort last. The pool builder itself ranks rated dicts via
    tier1_ratings.rank_pool; this entry exists so the rank key is real
    wherever a RANKERS lookup happens (e.g. a future builder)."""
    return sorted(legs, key=lambda x: (-(x.get("c_hat") if x.get("c_hat")
                                          is not None else -1),
                                        x["kickoff_wat"]))


RANKERS["calibrated_p"] = _rank_calibrated_p


def _confidence_of(v):
    c = _num(v.get("c_hat"))
    if c is None:
        c = _num(v.get("confidence"))
    return c if c is not None else -1.0


def _rank_confidence(legs):
    """Highest confidence first, clean before labelled (Steady bands
    and Banker Treble, 17 Dec 2026)."""
    return sorted(legs, key=lambda x: (penalty_pts(x),
                                       *_ev_prefix(x),
                                       -_confidence_of(x),
                                       -_edge_of(x),
                                       str(x.get("kickoff_wat") or ""),
                                       str(x.get("eventId") or "")))


RANKERS["confidence"] = _rank_confidence


def _rank_ev(legs):
    """Highest ev_value first (EV+ Six, audit section 5, 18 Dec
    2026). Penalty tier first, so a labelled leg never outranks a
    clean leg on raw EV alone; confidence breaks EV ties."""
    return sorted(legs, key=lambda x: (penalty_pts(x),
                                       -(_num(x.get("ev_value"))
                                         if _num(x.get("ev_value"))
                                         is not None else -1e9),
                                       -_confidence_of(x),
                                       str(x.get("kickoff_wat") or ""),
                                       str(x.get("eventId") or "")))


RANKERS["ev"] = _rank_ev


def _sharp_edge_pct(v):
    """A leg's sharp-edge percent, or None when it has none.

    The record is attached by sharp_edge.attach_sharp_edges(); a leg
    without one (no Pinnacle close, or an unmapped family) has no
    sharp edge -- missing is never zero, so it sorts last, never
    first. Reads only the leg dict, so the ranker works whether or
    not sharp_edge.py is importable."""
    rec = v.get("sharp_edge") or {}
    if not isinstance(rec, dict):
        return None
    if rec.get("sharp_edge") != "available":
        return None
    pct = rec.get("sharp_edge_pct")
    try:
        return float(pct) if pct is not None else None
    except (TypeError, ValueError):
        return None


def _rank_sharp_edge(legs):
    """F5b rank key: rank by sharp edge descending (best sharp price
    first), tiebreak combined_score, then kickoff. Legs without a
    sharp edge sort last (never zero-filled). D-13 (10 Dec 2026):
    LOCKED OUT -- "sharp_edge" is not in VALID_RANK_KEYS, so no
    config can name this key and the sharp price can never choose a
    pick. The function stays only for the direct unit test
    (tests/test_sharp_edge.py::TestRanker); it is unreachable from
    any config."""
    def key(x):
        pct = _sharp_edge_pct(x)
        if pct is None:
            return (1, 0.0, -(x.get("combined_score") or 0),
                    x["kickoff_wat"])
        return (0, -pct, -(x.get("combined_score") or 0),
                x["kickoff_wat"])
    return sorted(legs, key=key)


RANKERS["sharp_edge"] = _rank_sharp_edge


# ------------------------------------------- story conviction (D-23)
#
# 10 Dec 2026, D-23 (adopted): the 100-odds and 1000-odds slips are
# built greedily by story conviction, not by combined score. Story
# conviction is a four-part tuple, in this order:
#   (data tier, story strength, stats chance, edge)
# - data tier: the story verdict's data_100 (0-100) for the fixture.
# - story strength: the winning story's "strength" (0-1) from the
#   story verdict's story_scores — the strength of the dominant
#   pattern on that fixture. It is a fixture-level number: it does
#   not depend on which market was picked.
# - stats chance: the FINAL pick's raw_prob (0-1) from the leg
#   itself — the stats-model chance of the selection being ranked,
#   not the story's pick (the two can differ when the engine stands
#   on a disagreement; the conviction must describe the leg).
# - edge: the FINAL pick's calibrated edge from the leg's
#   score_breakdown["edge"] (0-100 scale), falling back to
#   value_edge when the breakdown is absent.
# The tuple contains no price term: two legs with the same conviction
# but different odds rank the same. A leg whose fixture has no story
# verdict — or whose story verdict lacks a data tier or a winning
# strength — carries NO conviction and sorts AFTER every convicted
# leg (missing is never zero, never first — the same convention as
# the sharp-edge ranker); among themselves those legs keep
# combined-score order. The annotation rides on the leg dict into
# slips.json, like the sharp-edge flag, so the board shows why the
# order is what it is.


def _load_story_verdicts(story_verdicts):
    """story_verdicts input -> {eventId: story-verdict record}.

    Accepts the shapes the selector and the merge accept: a
    {"verdicts": [...]} doc, a bare list of records, a mapping
    eventId -> record, or a path to a story_verdicts.json file in any
    of those shapes. None (or a missing/unparseable path) means no
    story data: {} — a fail-open no-op upstream, never an exception.
    Unlike goat_merge.load_story_verdicts, the FULL record is kept,
    not the "story_verdict" sub-dict: the sub-dict carries no
    data_100, story_scores or selection, which is where the
    conviction lives. A record that carries none of those falls back
    to its "story_verdict" sub-dict when that is a dict.
    """
    if story_verdicts is None:
        return {}
    if isinstance(story_verdicts, (str, os.PathLike)):
        try:
            with open(story_verdicts, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            return {}
        return _load_story_verdicts(doc)
    records = []
    if isinstance(story_verdicts, dict) and isinstance(
            story_verdicts.get("verdicts"), list):
        records = story_verdicts["verdicts"]
    elif isinstance(story_verdicts, list):
        records = story_verdicts
    elif isinstance(story_verdicts, dict):
        by_eid = {}
        for eid, rec in story_verdicts.items():
            if not isinstance(rec, dict):
                continue
            by_eid[eid] = _story_record(rec)
        return by_eid
    else:
        return {}
    by_eid = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        eid = rec.get("eventId")
        if not eid:
            continue
        by_eid[eid] = _story_record(rec)
    return by_eid


def _story_record(rec):
    """One story-verdict record, as the conviction reader needs it.

    The full record carries data_100, story, story_scores and
    selection; the "story_verdict" sub-dict carries none of those,
    so the full record wins whenever it has any of them."""
    if any(k in rec for k in ("data_100", "story_scores", "selection",
                              "story")):
        return rec
    sv = rec.get("story_verdict")
    return sv if isinstance(sv, dict) else rec


def _story_conviction_of_leg(v, story_by_eid):
    """(data_tier, story_strength, stats_chance, edge) for one leg,
    or None when the conviction cannot be formed honestly.

    data_tier and story_strength come from the fixture's story
    verdict; stats_chance and edge come from the leg itself (the
    final pick). Any component missing or non-numeric means no
    conviction — never a zero-filled guess."""
    if not isinstance(v, dict):
        return None
    eid = v.get("eventId")
    sv = (story_by_eid or {}).get(eid) if eid else None
    if not isinstance(sv, dict):
        return None
    data_tier = sv.get("data_100")
    if data_tier is None:
        sel = sv.get("selection") or {}
        data_tier = (sel.get("score") or {}).get("data_100") \
            if isinstance(sel.get("score"), dict) else None
    story = sv.get("story")
    scores = sv.get("story_scores") or {}
    strength = None
    if isinstance(story, str) and isinstance(scores, dict):
        entry = scores.get(story)
        if isinstance(entry, dict):
            strength = entry.get("strength")
    raw_prob = v.get("raw_prob")
    stats_chance = (raw_prob / 100.0
                    if isinstance(raw_prob, (int, float)) else None)
    sb = v.get("score_breakdown") or {}
    edge = sb.get("edge") if isinstance(sb, dict) else None
    if edge is None:
        edge = v.get("value_edge")
    try:
        data_tier = float(data_tier)
        strength = float(strength)
        stats_chance = float(stats_chance)
        edge = float(edge)
    except (TypeError, ValueError):
        return None
    return (data_tier, strength, stats_chance, edge)


def attach_story_conviction(legs, story_verdicts):
    """Annotate legs with their story conviction, in place.

    ``story_verdicts`` is anything _load_story_verdicts accepts
    (None, a dict, a list, or a path). Every leg that forms a
    conviction gets v["story_conviction"] = (data_tier,
    story_strength, stats_chance, edge); a leg that cannot form one
    keeps no key. Returns (n_with, n_total) so the caller can report
    the coverage honestly instead of silently ranking the rest by
    the fallback.
    """
    story_by_eid = _load_story_verdicts(story_verdicts)
    n_with = 0
    for v in legs or []:
        conv = _story_conviction_of_leg(v, story_by_eid)
        if conv is not None:
            v["story_conviction"] = conv
            n_with += 1
    return n_with, len(legs or [])


def _story_conviction_key(v):
    """A leg's stored conviction tuple, or None. Reads only the leg
    dict, so the ranker works whether or not the annotation ran."""
    conv = v.get("story_conviction")
    if (isinstance(conv, (list, tuple)) and len(conv) == 4
            and all(isinstance(x, (int, float)) for x in conv)):
        return tuple(conv)
    return None


def _rank_story_conviction(legs):
    """D-23 rank key: rank by story conviction descending
    (data tier, story strength, stats chance, edge), kickoff as the
    final tiebreak. Legs without a conviction sort AFTER every
    convicted leg, ordered among themselves by combined score with
    the flag OFF and by raw probability with the flag ON (Phase 7,
    10 Dec 2026) — the fallback is visible in the slip notes, never
    silent."""
    def key(x):
        conv = _story_conviction_key(x)
        pen = penalty_pts(x)
        if conv is None:
            # Phase 7 (10 Dec 2026): with the flag ON the fallback
            # order of unconvicted legs is raw probability, then
            # kickoff — the combined score decides nothing about
            # slip order. Flag OFF keeps the old fallback.
            if _phase7_on():
                return (pen, *_ev_prefix(x), 1, 0.0, 0.0, 0.0, 0.0,
                        -(x.get("raw_prob") or 0), x["kickoff_wat"])
            return (pen, *_ev_prefix(x), 1, 0.0, 0.0, 0.0, 0.0,
                    -labelled_score(x),
                    -(x.get("raw_prob") or 0), x["kickoff_wat"])
        # Live strength first ranking, approved by Peter on
        # 21 December 2026. Story strength leads, then stats chance
        # discounted by data tier, then edge, then data tier only as
        # a tiebreak. Tier first remains scored daily beside it and
        # neither order rests in shadow.
        tier_discount = max(0.70, min(1.0, 0.70 + 0.30 * (conv[0] / 100.0)))
        x["ranking_order_live"] = "strength_first"
        x["tier_first_rank_key"] = (conv[0], conv[1], conv[2], conv[3])
        return (pen, *_ev_prefix(x), 0, -conv[1],
                -(conv[2] * tier_discount), -conv[3], -conv[0],
                x["kickoff_wat"])
    return sorted(legs, key=key)


RANKERS["story_conviction"] = _rank_story_conviction


# ------------------------------------------------------- family matching

def _matches_clause(v, clause):
    market = v.get("market") or ""
    outcome = v.get("outcome") or ""
    if "market_exact" in clause:
        if market not in (clause["market_exact"] or []):
            return False
    if "market_contains" in clause:
        if clause["market_contains"] not in market:
            return False
    if "market_startswith" in clause:
        if not market.startswith(clause["market_startswith"]):
            return False
    if "outcome_exact" in clause:
        if outcome != clause["outcome_exact"]:
            return False
    if "outcome_contains" in clause:
        if clause["outcome_contains"] not in outcome:
            return False
    if "outcome_startswith" in clause:
        if not outcome.startswith(clause["outcome_startswith"]):
            return False
    return True


def in_family(v, family_name, cfg):
    """True when a verdict's FINAL market+outcome is in the family.

    Families are views, not a partition: a leg may belong to several.
    """
    fam = ((cfg.get("global") or {}).get("families") or {}).get(family_name)
    if fam is None:
        return False
    return any(_matches_clause(v, clause)
               for clause in fam.get("clauses") or [])


# NE31 (2 Dec 2026, Peter: remove ALL odds bounds + the 65% bar): the
# old is_low_variance() lived here — raw_prob >= 65 AND odds <= 1.55.
# Both halves are removed entirely, so the function has no content
# left: the rule-19 low-variance FAMILY SET survives elsewhere (the
# builders' in_set flag and the slip_builder family pools), but no
# odds ceiling, no odds floor and no probability bar gates a leg any
# more. The three call sites below now take every eligible leg.


def is_over_1_5(v, cfg):
    """Tier 1 'Over 1.5 goals only' (config global.over_1_5)."""
    rule = ((cfg.get("global") or {}).get("over_1_5") or {})
    market = v.get("market") or ""
    if "market_exact" in rule and market not in (rule["market_exact"] or []):
        return False
    if "outcome_exact" in rule and v.get("outcome") != rule["outcome_exact"]:
        return False
    return True


# ------------------------------------------------- value-fix vetoes (5 Dec 2026)
#
# FIX_PLAN §5/§9 (Peter-approved D-a A2, D-b B2, D-d Dd1). These run in
# eligibility() AFTER the audit dispatch: a leg that fails Q2/Q1 keeps
# its existing audit reason, and only an audit-passing leg can be
# vetoed here. The same helpers are reused by book_main_slips.py's
# pre-E3 re-check, so the builder and the booker can never drift apart
# on what the floor or the whitelist means.

def _value_floor_of(cfg):
    """The approved calibrated-edge floor (D-a A2): config
    global.eligibility.value_floor when present, else -5.0."""
    elig_cfg = ((cfg or {}).get("global") or {}).get("eligibility") or {}
    floor = _num(elig_cfg.get("value_floor"))
    return VALUE_FLOOR_DEFAULT if floor is None else floor


def _cut_families_of(cfg):
    """The cut families (D-b B2, Amendment A2): config global.eligibility.cut_families
    when present, else the approved cut set (one key since Phase 1 moved
    asian_totals CUT -> WHITELIST)."""
    elig_cfg = ((cfg or {}).get("global") or {}).get("eligibility") or {}
    cut = elig_cfg.get("cut_families")
    if isinstance(cut, (list, tuple, set)) and cut:
        return frozenset(str(k).strip().lower() for k in cut)
    return CUT_FAMILIES


def _goat_scoring_sibling():
    """goat_scoring loaded by explicit file path from beside this module.

    FIX (review F14, 5 Dec 2026): calibrated_edge_of used to do a bare
    ``import goat_scoring`` as a fallback. tier1_ratings puts the LIVE
    files dir first on sys.path, so in a staging run that bare import
    could resolve to the live (pre-fix) goat_scoring. This loader reads
    the sibling file directly (the same staging-first pattern the proof
    used) and verifies by __file__; a missing sibling fails closed
    (None) instead of importing a wrong copy. The module is stdlib-only
    and pure, so loading it under its own name here is side-effect
    free. Cached after the first load.
    """
    cached = getattr(_goat_scoring_sibling, "_mod", None)
    if cached is not None:
        return cached
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "goat_scoring.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location(
        "goat_scoring_sibling", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if os.path.dirname(os.path.abspath(mod.__file__)) != here:
        return None
    _goat_scoring_sibling._mod = mod
    return mod


# ------------------------------------------- Phase 4 gating (10 Dec 2026)
#
# Phase 4 (story-first rebuild) — the ADOPTED slip list (Peter,
# 10 Dec 2026 19:50 WAT, "Adopt the 13-slip list as proposed", all 10
# questions yes as proposed):
#   - top-N slips rank by calibrated edge ("edge"); odds-target slips
#     (100/1000 odds) keep story conviction (D-23); three_odds keeps
#     calibrated_p. NO family quota, NO line cap, NO 25% cap anywhere.
#   - Top 5 is a NEW provisional slip (top 5 by edge, any family).
#     Trial rule, recorded in its config note (a rule, not a timer):
#     14 scored days; keep if it wins as a slip at least twice or its
#     legs hit at least 75%; retire otherwise. The verdict comes at
#     the weekly review.
#   - Opp-1 exact-duplicate dedup STAYS (re-affirmed 11 Dec 2026):
#     identical leg sets across slips emit one slip; later duplicates
#     are emptied with a recorded reason (D-21, one code per product).
#     The 11 Dec second board's twenty-thousand pool was identical to
#     Lottery and minted the same code, removed by hand.
#   - 1000-odds cap is 40 (the config already said 40; the stale "25"
#     note was fixed earlier — see _build_composite).
#   - Overnight is uncapped: all supported early selections (n=40,
#     the pipeline ceiling).
#   - VERIFIER_FLAG legs stay out of slips.
#   - The old Top-40 product name retires (one name: "Lottery
#     ticket"); Top 20 stays a board list, never a slip.
#   - Thin day ships short with a reason, never pads. Top-40
#     exact-40: the Lottery ticket holds exactly 40 legs when 40
#     eligible legs exist.
#
# GATING DESIGN — one flag, one config file, no second config. The
# config carries the ADOPTED (flag-ON) values as the primary keys
# (rank_key "edge", overnight n=40) plus the old values under
# *_legacy keys (rank_key_legacy "combined_score", overnight
# n_legacy 6); categories that exist only under Phase 4 carry
# "phase4_only": true (top_5). The builder resolves the effective
# value through _effective_rank_key() / _effective_top_n() /
# _effective_approved() below: flag ON reads the primary keys, flag
# OFF reads the legacy keys (and drops phase4_only categories), so a
# flag-OFF board was byte-identical to the 12-slip base as adopted on
# 10 Dec — same slips, same order, same legs, same dedup. Counts
# since: goal_rush (14th slip, Peter 13 Dec 2026) is NOT phase4_only,
# so today flag ON builds 14 slips and flag OFF builds 13 (top_5
# dropped). The flag itself is
# goat_scoring.phase4_price_blind_ranking() (worker A, following the
# Phase 3 pattern), read LAZILY through _goat_scoring_sibling() —
# never a top-level import (import cycle). Until that helper lands,
# _phase4_enabled() reads as OFF: the new behaviour cannot leak into
# a board before the flag exists.


def _phase4_enabled():
    """True when the Phase 4 adopted slip list is live.

    Reads goat_scoring.phase4_price_blind_ranking() lazily via the
    sibling loader (same pattern as calibrated_edge_of). A missing
    sibling, a missing helper, or any error reads as OFF — the
    adopted list never activates by accident, and flag-OFF boards
    stay byte-identical to base."""
    _gs = _goat_scoring_sibling()
    if _gs is None:
        return False
    fn = getattr(_gs, "phase4_price_blind_ranking", None)
    if fn is None:
        return False
    try:
        return bool(fn())
    except Exception:  # pragma: no cover - defensive
        return False


def ranking_flags():
    """The ranking flags this process builds with, for stamping
    into slips.json. The checklist verifies against the stamp,
    never its own environment (16 Dec 2026: builder Phase 4 ON,
    checklist OFF, correctly built slips FAILed slip-build)."""
    return {"phase4_price_blind": _phase4_enabled(),
            "phase7_objective": _phase7_on()}


def _effective_rank_key(cat, phase4=None):
    """The rank key a category builds with under the current flag.

    Flag ON: the config rank_key (the adopted key — "edge" for the
    top-N slips, story_conviction for the odds-target slips,
    calibrated_p for three_odds). Flag OFF: rank_key_legacy when the
    category names one (the old combined_score), else the rank_key.
    """
    if _phase4_enabled() if phase4 is None else phase4:
        return cat.get("rank_key") or "combined_score"
    return cat.get("rank_key_legacy") or cat.get("rank_key") \
        or "combined_score"


def _effective_top_n(cat):
    """The take count a top_n category builds with under the current
    flag. Flag ON: build.n (Overnight 40, uncapped). Flag OFF:
    build.n_legacy when the category names one (Overnight 6, the old
    behaviour), else build.n."""
    build = cat["build"]
    if _phase4_enabled():
        return build["n"]
    return build.get("n_legacy", build["n"])


def _effective_approved(cfg):
    """The slip list build_slips() outputs under the current flag.

    Flag ON: every approved slip (14, including top_5). Flag OFF:
    the approved slips minus the phase4_only categories (13 — top_5
    dropped, goal_rush kept). Board order is preserved either way.
    """
    approved = list(cfg["approved_slips"])
    if _phase4_enabled():
        return approved
    cats = {c["name"]: c for c in cfg["categories"]}
    return [name for name in approved
            if not (cats.get(name) or {}).get("phase4_only")]


def calibrated_edge_of(v):
    """The leg's calibrated edge in points, or None when it cannot be
    determined. The verdict's recorded ``value_edge`` IS the calibrated
    edge (the engine stores the band-discounted calibrated edge there;
    QUANT_AUDIT.md §8; goat_merge Fix 2 maintains it as the FINAL
    pick's edge). Fallback: recompute from the recorded fields via
    goat_scoring.recorded_calibrated_edge() (same definition), loaded
    from the sibling file by explicit path (see _goat_scoring_sibling);
    a leg with neither is unmeasurable, never assumed to pass."""
    edge = _num(v.get("value_edge"))
    if edge is not None:
        return edge
    _gs = _goat_scoring_sibling()
    if _gs is None:
        return None
    try:
        return _gs.recorded_calibrated_edge(
            v, (v.get("market_family") or "").strip().lower())
    except Exception:  # pragma: no cover - defensive
        return None


def value_floor_check(v, cfg):
    """(V1) D-a A2 floor: calibrated edge >= floor. Returns
    (True, None) or (False, reason). A leg with no determinable
    calibrated edge fails closed — it cannot be shown to clear the
    floor. Raw edge is never consulted: it is miscalibrated on short
    prices, which is why the old F7 raw-edge gate was removed."""
    floor = _value_floor_of(cfg)
    # F-333 haircut is a ranking demotion, not a gate: the floor
    # reads the pre-haircut calibrated edge when present.
    fh = v.get("family_haircut") or {}
    edge = _num(fh.get("value_edge_before"))
    if edge is None:
        edge = calibrated_edge_of(v)
    if edge is None:
        return False, "no_calibrated_edge"
    if edge < floor:
        return False, "value_floor:%.1f<%.1f" % (edge, floor)
    return True, None


def whitelist_check(v, cfg=None):
    """(V2) D-b B2 market-level whitelist (Amendment A2): cut families and H1
    Over 0.5 are ineligible. Returns (True, None) or (False, reason).
    A leg with no recorded family is NOT vetoed here — the null-family
    defect belongs to the merge/validator (QUANT_AUDIT.md §7), and a
    missing label is not a cut family. The H1 rule needs no family:
    it reads market + outcome, so it still catches a null-family
    half-total leg."""
    if is_gg_no(v.get("market"), v.get("outcome"),
                v.get("market_family")):
        return False, "gg_no_banned"
    fam = (v.get("market_family") or "").strip().lower()
    if fam and fam in _cut_families_of(cfg):
        return False, "cut_family:%s" % fam
    return True, None


def story_check(v):
    """(V3) D-d Dd1 flag-only block: a pick carrying
    ``story_disagrees: true`` with no ``story_resolution`` cannot be
    booked until a re-pick is recorded. ``engine_stands:<reason>`` or
    ``moved_to_story`` releases it; ``story_abstains:<scope>`` releases
    it too (fix round 3, C9: the story has no view on the pick's
    family — corners only — so the flag records an abstention, not a
    disagreement); ``unresolved`` (the merge's word for a disagreement
    with no recorded reason) blocks with the honest reason
    ``story_disagrees_unresolved``. Any other recorded resolution is
    unrecognised and fails closed. Returns (True, None) or
    (False, reason)."""
    if v.get("story_disagrees") is not True:
        return True, None
    res = v.get("story_resolution")
    if res is None:
        return False, "story_disagrees_unresolved"
    if res == STORY_RESOLUTION_UNRESOLVED:
        return False, "story_disagrees_unresolved"
    if isinstance(res, str) and (
            res == STORY_RESOLUTION_MOVED
            or res.startswith(STORY_RESOLUTION_STANDS_PREFIX)
            or res.startswith(STORY_RESOLUTION_ABSTAINS_PREFIX)):
        return True, None
    return False, "story_resolution_unrecognised:%s" % (res,)


def is_under_direction(v):
    """True when the selected side is Under direction.

    One shape set in market_register, validator parity. This
    copy drifted and let Home To Score In Both Halves No
    reach a Bold 20 slip on 24 December 2026. Delegating
    keeps slip admission, board presentation and the
    validator judging the same shapes, lawful GG Yes, mixed
    half outcomes and Goal Bounds 0-3 included.
    """
    return _register_under_direction(
        v.get("market"), v.get("outcome"),
        v.get("market_family") or v.get("family"))


def corners_flag_on():
    """Corners slip gate: corners_pricing.slip_allowed is the one
    definition (flag ON and recorded proof bar passing; env flag
    alone slips nothing). Missing sibling fails closed."""
    try:
        import corners_pricing
        return corners_pricing.slip_allowed()
    except Exception:  # noqa: BLE001 gate fails closed
        return False


def is_corners_leg(v):
    """True for a corners-family leg (family label or market name)."""
    if not isinstance(v, dict):
        return False
    fam = (v.get("market_family") or v.get("family") or "").lower()
    return fam == "corners" or "corner" in (v.get("market") or "").lower()


def _post_audit_vetoes(v, cfg):
    """The hard vetoes on an audit-passing leg, in order:
    Under-direction, whitelist (cut families). C-plus (F-350/F-351):
    story disagreement, unsupported-evidence labels
    (quarantine_reasons) and the value floor are labels + ranking
    penalty only, never vetoes. Returns (True, "eligible") or
    (False, reason)."""
    if is_under_direction(v):
        return False, "under_direction"  # rule 17: Under never slips
    ok, reason = whitelist_check(v, cfg)
    if not ok:
        return False, reason
    return True, "eligible"


# ------------------------------------------------------------ eligibility

def _trigger_of(gv):
    """The engine self-check trigger: the explicit ``trigger`` field on the
    block when present (m7 — the engine self-check stores it since the
    2 Dec 2026 review fix), else the prefix of reason before the first
    ':' (legacy blocks without the field)."""
    if isinstance(gv, dict) and isinstance(gv.get("trigger"), str) \
            and gv["trigger"].strip():
        return gv["trigger"].strip()
    reason = (gv or {}).get("reason") or ""
    return reason.split(":")[0].strip()


HARD_TRIGGERS_DEFAULT = ("M1",)
LABELLED_AUDITS = ("SUPPORTED", "WEAKLY_SUPPORTED", "UNVERIFIABLE")


def _hard_trigger_of(v, cfg=None):
    """The leg's hard-integrity trigger, or None. Hard triggers are
    config global.eligibility.hard_triggers (default ["M1"]). Model
    triggers (GOAL_STORY / GOAL_BOTH) are labels, never hard."""
    gv = v.get("goal_verifier") if isinstance(v, dict) else None
    if not isinstance(gv, dict):
        return None
    elig_cfg = ((cfg or {}).get("global") or {}).get("eligibility") or {}
    hard = set(elig_cfg.get("hard_triggers") or HARD_TRIGGERS_DEFAULT)
    trigger = _trigger_of(gv)
    return trigger if trigger in hard else None


# ------------------------------------------------- unsupported labels
# C-plus (F-350/F-351, DIRECTIVE_REGISTER rules 3-4): a selection
# the evidence does not support is labelled and penalty-ranked
# behind cleaner legs; it is NEVER board-only and never excluded
# from slips. (The Slice 2 P0 board-only quarantine fence of
# 13 Dec 2026 contradicted the register, which it never updated,
# and is removed; the triggers below remain as labels/diagnostics
# via quarantine_reasons.) Label triggers:
#   conf_below_40        confidence < 40%
#   edge_nonpos_neg_ev   value_edge <= 0 AND EV < 0 (both: one alone
#                        is a ranking penalty, not unsupported)
#   unsupported_audit    evidence audit NOT_SUPPORTED or UNVERIFIABLE
#                        (incl. a SWAP target audit)
#   lambda_below_line    Over line above the model's expected total
#                        (lambda < line: the model itself expects the
#                        Over to miss)
#   equal_lambda         lambda H == lambda A (model knows nothing)
#   longshot_cap         odds above the cap (default 4.00, implied
#                        25%; favourite-longshot bias loads margin on
#                        longshots). Override:
#                        global.eligibility.longshot_odds_cap.
# Missing numbers never label on their own (absence is labelled
# upstream); a present number that fails does.
CONFIDENCE_FLOOR = 40.0
LONGSHOT_ODDS_CAP_DEFAULT = 4.0
_UNSUPPORTED_AUDITS = ("NOT_SUPPORTED", "UNVERIFIABLE")


def _lambda_pair(v):
    """(lh, la) from structured fields, else the rationale record."""
    for src in (v.get("model") or {}, v.get("xg") or {}):
        if isinstance(src, dict):
            lh = _num(src.get("lh", src.get("home")))
            la = _num(src.get("la", src.get("away")))
            if lh is not None and la is not None:
                return lh, la
    m = re.search(r"lambda H (\d+(?:\.\d+)?) / A (\d+(?:\.\d+)?)",
                  v.get("rationale") or "")
    if m:
        return float(m.group(1)), float(m.group(2))
    return None, None


def quarantine_reasons(v, cfg=None):
    """Unsupported-evidence label reasons for one selection
    ([] = clean). Labels + ranking penalty only (C-plus F-350/
    F-351); never a slip-eligibility fence."""
    if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
        return []
    reasons = []
    conf = _num(v.get("confidence"))
    if conf is not None and conf < CONFIDENCE_FLOOR:
        reasons.append("conf_below_40")
    edge = _num(v.get("value_edge"))
    ev = _num(v.get("ev_value"))
    if edge is not None and ev is not None and edge <= 0 and ev < 0:
        reasons.append("edge_nonpos_neg_ev")
    gv = v.get("goal_verifier") or {}
    if isinstance(gv, dict):
        target = gv.get("swap_target_audit")
        if gv.get("action") == "SWAP" and isinstance(target, dict):
            # The shipped leg is the swap target; its audit decides,
            # never the original pick's.
            audits = [target.get("verdict")]
        else:
            audits = [(gv.get("evidence_audit") or {}).get("verdict")]
        if any(a in _UNSUPPORTED_AUDITS for a in audits):
            reasons.append("unsupported_audit")
    lh, la = _lambda_pair(v)
    if lh is not None and la is not None:
        if abs(lh - la) <= 0.01:
            reasons.append("equal_lambda")
        outcome = (v.get("outcome") or "").strip()
        m = re.match(r"(?i)over\s+(\d+(?:\.\d+)?)$", outcome)
        market = (v.get("market") or "").lower()
        if m and "corner" not in market:
            line = float(m.group(1))
            if "home" in market:
                lam = lh
            elif "away" in market:
                lam = la
            else:
                lam = lh + la
            if lam < line:
                reasons.append("lambda_below_line")
    cap = LONGSHOT_ODDS_CAP_DEFAULT
    elig_cfg = ((cfg or {}).get("global") or {}).get("eligibility") or {}
    if isinstance(elig_cfg, dict):
        cap = _num(elig_cfg.get("longshot_odds_cap")) or cap
    odds = _num(v.get("odds"))
    if odds is not None and odds > cap:
        reasons.append("longshot_cap")
    return reasons


def board_only(v, cfg=None):
    """True when the pick carries an unsupported-evidence label
    (quarantine_reasons non-empty). Historical name: under C-plus
    the pick still ships on slips, penalty-ranked; it is not
    board-only."""
    return bool(quarantine_reasons(v, cfg))


def eligibility(v, cfg):
    """C-plus (Peter 12 Dec 2026): every assigned selection may make
    slips. Negative EV, value, confidence, data-thin, story labels,
    evidence delta, raw edge, M1, NOT_SUPPORTED audit, missing
    verifier and value floor are labels + ranking penalty only,
    never exclusion. Only product/integrity definitions remain:
    SELECTION verdict, non-Under direction (rule 17 pivot upstream),
    cut-family whitelist, and the corners family while the
    corners flag is OFF (14 Dec 2026 product rule). Unsupported
    picks (quarantine_reasons: conf<40, edge<=0 with negative EV,
    NOT_SUPPORTED/UNVERIFIABLE audit, lambda<line, equal lambda,
    odds above the longshot cap) stay slip-eligible, labelled and
    penalty-ranked cleanest-first."""
    if v.get("verdict") != "SELECTION":
        return False, f"not_selection:{v.get('verdict')}"
    if audit_verdict(v) == "NOT_SUPPORTED" and not _arbiter_final(v):
        # Signed final: label and penalty rank only, never the
        # fence above. See slip_admission, lane 213.
        return False, "audit_not_supported"
    if v.get("thin_data") and not _arbiter_final(v):
        return False, "thin_data"
    if is_under_direction(v):
        return False, "under_direction"  # rule 17: Under never slips
    if is_corners_leg(v) and not corners_flag_on():
        # Corners flag OFF (14 Dec 2026): no corners-family leg on
        # any slip. The board selection stands labelled; slips
        # backfill penalty-ranked cleanest-first from the remaining
        # eligible pool, and Corners 10 builds empty with the
        # flag-OFF reason instead of shipping corners legs.
        return False, "corners_flag_off"
    ok, reason = whitelist_check(v, cfg)
    if not ok:
        return False, reason
    return True, "eligible"

def eligible_legs(verdicts, cfg, regen_time=None, exclude_event_ids=None):
    """Split verdicts into (eligible, ineligible) under the contract.

    regen_time (optional): legs kicked off or inside the thirty minute
    bookable buffer after it are excluded from every slip, including
    Overnight. exclude_event_ids: legs dropped
    from every slip (e.g. the ARNETT_ID guard in the report driver).
    Returns (eligible, ineligible) where ineligible is a list of
    (verdict, reason) pairs.
    """
    regen = _parse_time(regen_time)
    excluded = set(exclude_event_ids or ())
    eligible, ineligible = [], []
    for v in verdicts:
        if is_simulated_fixture(v):
            # Peter: Simulated Reality fixtures are not real and
            # are banned. Named exclusion, never slip eligible.
            ineligible.append((v, "srl_simulated"))
            continue
        if v.get("eventId") in excluded:
            ineligible.append((v, "excluded_event_id"))
            continue
        cutoff_reason = kickoff_cutoff_reason(v, regen)
        if cutoff_reason:
            ineligible.append((v, cutoff_reason))
            continue
        ok, reason = eligibility(v, cfg)
        (eligible if ok else ineligible).append(
            v if ok else (v, reason))
    return eligible, ineligible


def _ranked_eligible(eligible, ineligible):
    """Stamp the gate decision and rank inside eligibility.

    eligible_legs is the gate decision here, so stamp it where
    one_engine.rank_slip_eligible reads it. A leg an earlier
    gate already marked slip_eligible False keeps that mark and
    drops out of the ranked pool: false wins, ranking never
    re-admits it. Returns (ranked, gate_false_dropped) so the
    drop count is recorded, never silent. Ranking orders the
    pool input and tie order only; category rankers still order
    inside each category."""
    dropped = 0
    for v in eligible:
        if _gate_false(v):
            # An earlier gate said false: false wins. A false
            # this builder stamped on an earlier rebuild does
            # not, or a leg could never become eligible again.
            dropped += 1
        else:
            one_engine.set_slip_eligible(v, True, basis="slip_builder")
    for v, _reason in ineligible:
        one_engine.set_slip_eligible(v, False, basis="slip_builder")
    return one_engine.rank_slip_eligible(eligible), dropped


def compute_pools(eligible, cfg):
    """The four 20,000-odds pools, ranked among eligible legs only.

    Early-pass legs are excluded: they belong to the Overnight slip.
    Returns {pool_name: [legs]} in config pools order.
    """
    pool_defs = ((cfg.get("global") or {}).get("pools") or {})
    main_pool = [v for v in eligible
                 if not v.get("early_pass_done")
                 and not _gate_false(v)]
    pools = {}
    for name, spec in pool_defs.items():
        if not isinstance(spec, dict):
            continue  # documentation keys such as "note"
        ranked = RANKERS[spec["rank_key"]](main_pool)
        pools[name] = ranked[:spec["n"]]
    return pools


def pool_lists(eligible, cfg):
    """Pool eventIds ({pool_name: [eventId, ...]}) for the regen driver.

    The regen driver writes these into the regen verdicts file after the
    verifier step so the report dashboard's Strongest 5 table resolves.
    """
    return {name: [v["eventId"] for v in legs]
            for name, legs in compute_pools(eligible, cfg).items()}


# ------------------------------------------------------------ slip builds

def _one_leg_per_fixture(legs):
    seen, out = set(), []
    for v in legs:
        if v["eventId"] in seen:
            continue
        seen.add(v["eventId"])
        out.append(v)
    return out


def _dedup_key(v):
    return (v["eventId"], v.get("market") or "")


# Allowlist aligned with xg_provenance real sources, plus the
# two legacy measured labels already on verdict rows. Anything
# else, including league prior, proxy, mirrored, shadow and
# invented labels, is untrusted for the measured xG slip.
_XG_TRUSTED_SOURCES = frozenset({
    "fotmob", "fotmob.com", "footystats", "footystats.org",
    "understat", "understat.com", "fbref", "fbref.com",
    "football-data", "football_data", "football-data.co.uk",
    "gismo", "gapfill", "backfill", "backfill_xg",
    "prev_xg", "football charts", "football_charts",
})


def _xg_value_ok(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and 0.05 <= float(value) <= 3.75)


def _xg_sample_ok(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and float(value).is_integer()
            and 3 <= int(value) <= 80)


def _xg_source_ok(source):
    if not isinstance(source, str) or not source.strip():
        return False
    parts = []
    for part in source.split("+"):
        part = part.strip().lower()
        if "://" in part:
            part = part.split("://", 1)[1].split("/", 1)[0]
        if part.startswith("www."):
            part = part[4:]
        parts.append(part)
    return bool(parts) and all(
        part in _XG_TRUSTED_SOURCES for part in parts)


def _xg_side_block_ok(side, fallback_source=None):
    if not isinstance(side, dict):
        return False
    xgf, xga = side.get("xgf"), side.get("xga")
    source = side.get("src") or side.get("source") \
        or fallback_source
    return (_xg_value_ok(xgf) and _xg_value_ok(xga)
            and 0.5 <= float(xgf) + float(xga) <= 6.5
            and _xg_sample_ok(side.get("n"))
            and _xg_source_ok(source))


def has_xg(v):
    """True iff the verdict carries measured xG for both teams.

    Every shape uses the same trust rules. Values must be finite
    per-match rates in the validator range, block and stamp
    samples must cover at least three matches, and a league
    prior, none, proxy, mirrored or otherwise untrusted source
    never counts. A verdict stamp must still carry its numeric
    pair, samples and per-side sources, so a stale stamp left by
    a superseded pick cannot fill the xG slip by itself.
    """
    if not isinstance(v, dict):
        return False
    # FootyStats joins under "xg", FotMob under "xg_fotmob"
    # (xg_join.py, no-mix rule). Either field counts for presence;
    # the numbers are never blended. F-351: checking only "xg"
    # made every FotMob-only fixture invisible to the xG slip.
    for field in ("xg", "xg_fotmob"):
        xg = v.get(field)
        if not isinstance(xg, dict):
            continue
        home, away = xg.get("home"), xg.get("away")
        top_source = xg.get("source") or xg.get("src")
        if isinstance(home, dict) or isinstance(away, dict):
            if top_source is not None and \
                    not _xg_source_ok(top_source):
                continue
            if (_xg_side_block_ok(home, top_source)
                    and _xg_side_block_ok(away, top_source)):
                return True
            continue
        home_n = xg.get("home_n", xg.get("home_sample"))
        away_n = xg.get("away_n", xg.get("away_sample"))
        if (_xg_value_ok(home) and _xg_value_ok(away)
                and _xg_sample_ok(home_n)
                and _xg_sample_ok(away_n)
                and _xg_source_ok(top_source)):
            return True
    # Verdict stamp shape: analysis consumed a measured pair and
    # stamped the numeric pair with it. Pair-complete, kind and
    # source alone are not proof after a pick changes.
    if v.get("xg_pair_complete") is not True:
        return False
    if str(v.get("xg_kind") or "").strip().lower() != "real":
        return False
    if not _xg_source_ok(v.get("xg_src") or v.get("xg_source")):
        return False
    if not (_xg_value_ok(v.get("xg_home_pg"))
            and _xg_value_ok(v.get("xg_away_pg"))
            and _xg_sample_ok(v.get("xg_home_sample"))
            and _xg_sample_ok(v.get("xg_away_sample"))
            and _xg_source_ok(v.get("xg_home_source"))
            and _xg_source_ok(v.get("xg_away_source"))):
        return False
    conc_home = v.get("xg_home_conc_pg")
    conc_away = v.get("xg_away_conc_pg")
    if (conc_home is None) != (conc_away is None):
        return False
    if conc_home is not None and not (
            _xg_value_ok(conc_home) and _xg_value_ok(conc_away)
            and 0.5 <= float(v["xg_home_pg"]) + float(conc_home) <= 6.5
            and 0.5 <= float(v["xg_away_pg"]) + float(conc_away) <= 6.5):
        return False
    return True


# Minimum eligible xG legs before the xG slip may book (F-351).
# Below this the slip is empty with a disclosed coverage reason
# rather than a 1-2 leg slip sold as "xG 10".
XG_10_MIN_ELIGIBLE = 3


def xg_coverage_gate(verdicts, eligible):
    """(ok, empty_reason_or_None, pool_counts) for the xG slip."""
    with_xg = sum(1 for v in verdicts if isinstance(v, dict) and has_xg(v))
    elig_xg = sum(1 for v in eligible if has_xg(v))
    counts = {"fixtures_with_xg": with_xg, "eligible_with_xg": elig_xg,
              "xg_min_eligible_threshold": XG_10_MIN_ELIGIBLE}
    if elig_xg >= XG_10_MIN_ELIGIBLE:
        return True, None, counts
    reason = (
        "%d/%d fixtures with xG values; %d eligible leg(s) with xG "
        "data, below the %d-leg coverage threshold, xG slip empty "
        "rather than padding or booking a token slip"
        % (with_xg, len(verdicts), elig_xg, XG_10_MIN_ELIGIBLE))
    if with_xg == 0:
        # A dead defining feed suspends the category with the
        # failure printed and named as a gap. The funnel alarm
        # downgrades to a warning on exactly this wording, so
        # silence stays the defect and a named gap ships.
        reason += ("; category suspended with feed failure "
                   "printed, expected goals unavailable named gap")
    return False, reason, counts


# ------------------------------------------------- non-senior routing (D-17)
# D-17 (Peter, 10 Dec 2026): junior / reserve / youth / women's fixtures
# get their own slip (NONSENIOR) instead of mixing into the senior slips
# or being dropped silently. The classifier mirrors
# story_selector.classify_fixture + slip_routing (design C5 / OD2) — the
# story selector is the canonical copy; this one is a local mirror
# because slip_builder is standalone and must not import the analysis
# modules (the same reason book_main_slips.py keeps a local copy of the
# verifier's specifier matcher). tests/test_nonsenior_slip.py pins the
# two in agreement on a shared fixture table, so a drift in either
# marker set fails loudly instead of silently re-routing legs.
#
# Classes: "senior" | "development" | "women_senior" | "women_club".
# Routing: senior -> every slip; development / women_club -> NONSENIOR
# only; women_senior with Data >= 40 -> senior slips (OD2, the
# deliberate GOAT AI deviation from ORACLE); women_senior with Data
# < 40 (or Data unknown) -> NONSENIOR only. One selection per fixture
# is unchanged.
#
# League id: no league/tournament id is carried on a verdict or an
# event at build time (events carry eventId + league NAME only; the
# SportyBet sportList tournament ids are never joined to events), so
# the competition NAME (+ team names) is the operative key. The
# markers below are the same whole-word rules as story_selector
# (F-227: a substring check misclassified "Boca Juniors" as
# development — "junior" inside "juniors").
_NONSENIOR_WOMEN_INTL_MARKERS = (
    "international", "world cup", "euro", "euros", "nations",
    "olympic", "friendly", "championship", "qualif")
_NONSENIOR_DEV_MARKERS = (
    "u21", "u23", "u19", "u20", "u18", "u17", "u16", "u15",
    "reserve", "reserves", "youth", "academy", "junior", "juvenil",
    "development", "premier league 2",
    "efl trophy")


def _nonsenior_data_100(v):
    """Data score 0-100 for one verdict: verdict["data_100"] when the
    story selector wrote it, else score_breakdown["data"] (the same
    0-100 number the merge carries), else None (unknown)."""
    d = v.get("data_100")
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return d
    sb = v.get("score_breakdown") or {}
    d = sb.get("data")
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return d
    return None


def classify_nonsenior(v):
    """Class of one verdict's fixture: "senior" | "development" |
    "women_senior" | "women_club". Competition name first, team names
    when the competition carries no marker — the same rules as
    story_selector.classify_fixture. Returns (class, reason)."""
    league = (v.get("league") or "")
    home = (v.get("home") or "")
    away = (v.get("away") or "")
    low_league = league.lower()
    text = low_league + " " + home.lower() + " " + away.lower()
    women = any(k in low_league
                for k in ("women", "wom", "female", "ladies"))
    if women:
        intl = any(k in low_league
                   for k in _NONSENIOR_WOMEN_INTL_MARKERS)
        return ("women_senior" if intl else "women_club",
                "women's %s competition"
                % ("senior international" if intl else "club"))
    if any(re.search(r"\b" + re.escape(m) + r"\b", text)
           for m in _NONSENIOR_DEV_MARKERS):
        return ("development",
                "development/reserve/youth marker in competition "
                "or team name")
    # An explicit non-senior level marker is honoured after the
    # name checks and before the senior return, so a senior
    # sounding competition name can never override it.
    level = str(v.get("level") or "").strip().lower()
    if level and level != "senior":
        if any(k in level for k in ("women", "wom", "female", "ladies")):
            intl = "international" in level or any(
                k in low_league for k in _NONSENIOR_WOMEN_INTL_MARKERS)
            return ("women_senior" if intl else "women_club",
                    "explicit non-senior level marker: %s" % level)
        return ("development",
                "explicit non-senior level marker: %s" % level)
    return "senior", "senior competition"


def senior_eligible(v):
    """True iff this verdict's leg may sit on a senior slip (D-17).

    Development and women's-club legs never may. A women's senior
    international may iff Data >= 40 (OD2); Data unknown fails closed
    to NONSENIOR only — the leg still gets a slip, just the NONSENIOR
    one, never silently dropped. Returns
    (eligible, class, reason)."""
    cls, why = classify_nonsenior(v)
    if cls == "senior":
        return True, cls, "senior fixture"
    if cls == "women_senior":
        d = _nonsenior_data_100(v)
        if d is not None and d >= 40:
            return (True, cls,
                    "women's senior international with Data >= 40 (OD2)")
        return (False, cls,
                "women's senior international with Data %s (< 40) -> "
                "Non-senior only" % ("unknown" if d is None else d))
    return False, cls, "%s fixture -> Non-senior slip only" % cls


def is_nonsenior_leg(v):
    """True when a leg belongs on NONSENIOR, never a senior slip:
    level != Senior (Women's / U21 / ...), or the D-17 classifier
    routes it non-senior. A missing level falls back to the
    classifier alone."""
    level = (v.get("level") or "").strip()
    if level and level.lower() != "senior":
        return True
    return not senior_eligible(v)[0]


_CLEAN_EXCLUSIONS = {}


def _clean_pool(cat_name, legs, verdicts=None):
    """Admitted legs only, judged before the take (Peter 16 Dec
    2026: the slip builder fills each slip to its name from the
    best admitted picks; it is a filler, not a second engine).
    Slip admission lives in leg_parity.slip_admission_ok alone
    (clean lb_ev gate, coherence quarantine, Lottery sanity
    fence); this only moves it ahead of selection so inadmissible
    legs ranked in the top N are replaced by the next admitted
    legs instead of leaving the slip short. The Lottery quota is
    a ceiling under its fence: it ships short, never pads, and
    kept below-floor legs stay labelled. Carried Overnight keeps
    its already-booked record."""
    by_id = {str(v.get("eventId")): v for v in verdicts or []
             if isinstance(v, dict)}
    out = []
    for leg in legs:
        ok, _reasons = slip_admission(
            leg, None, cat_name,
            verdict=by_id.get(str(leg.get("eventId") or "")))
        if not ok:
            continue
        if _parity is None:
            out.append(leg)
            continue
        _parity.ensure_lb_fields(leg)
        if _parity.slip_admission_ok(cat_name, leg) and \
                _parity.shippable_proof_ok(leg):
            # Peter, 24 Dec 2026: a leg below the former clean
            # floor stays in the pool, stamped so the slip face
            # and the ranking penalty both name it.
            leg["below_clean_floor"] = _parity.below_clean_floor(leg)
            leg["clean_floor_penalty_pts"] = (
                _parity.clean_floor_penalty_pts(leg))
            _parity.stamp_signed_final_lottery_only(leg)
            out.append(leg)
    excluded = len(legs) - len(out)
    if excluded:
        _CLEAN_EXCLUSIONS[cat_name] = max(
            excluded, _CLEAN_EXCLUSIONS.get(cat_name, 0))
    return out


def _shipped_audit_verdict(v):
    """Evidence audit verdict for the shipped leg. A swap target
    audit decides only when the shipped leg is that target; the
    original pick audit never verifies a different leg."""
    gv = v.get("goal_verifier") if isinstance(v, dict) else None
    if not isinstance(gv, dict):
        return None
    target = gv.get("swap_target_audit")
    if gv.get("action") == "SWAP" and isinstance(target, dict):
        return target.get("verdict")
    return (gv.get("evidence_audit") or {}).get("verdict")


def _leg_filters_ok(v, filters):
    """Generic build.filters gate (audit section 5, 18 Dec 2026).
    Every named field must hold on the leg itself; a missing field
    fails closed. No board label is read here: audit, story, data,
    gate, EV, side and plus-line fields decide."""
    if not filters:
        return True
    if "min_ev_exclusive" in filters:
        ev = _num(v.get("ev_value"))
        if ev is None or ev <= float(filters["min_ev_exclusive"]):
            return False
    if "audit_in" in filters:
        if _shipped_audit_verdict(v) not in filters["audit_in"]:
            return False
    if filters.get("story_exact"):
        if v.get("story_exact_match") is not True:
            return False
        if v.get("story_disagrees"):
            return False
    if "plus_line" in filters:
        if bool(v.get("plus_line")) is not bool(filters["plus_line"]):
            return False
    if "side" in filters:
        if v.get("side") != filters["side"]:
            return False
    if "exclude_gate_labels" in filters:
        if set(v.get("gate_labels") or []) & set(
                filters["exclude_gate_labels"]):
            return False
    if "min_data_score" in filters:
        score = _num(v.get("data_score_published"))
        if score is None or score < float(filters["min_data_score"]):
            return False
    return True


def _filtered_pool(cat, eligible, cfg):
    """The shared pool filter for top_n and accumulate: pool split,
    family, low-variance, Over 1.5-only, story agreement, thin-data
    exclusion — in exactly the order _build_top_n always applied them.
    Eligibility itself is unchanged; only the take rule differs.

    D-17 non-senior routing: every slip except "nonsenior" draws its
    pool from senior-eligible legs only; the "nonsenior" slip draws
    from the non-senior eligible legs of the main run. Early-pass legs
    never enter a main-run pool: senior early legs belong to Overnight
    and non-senior early legs are booked by the early pass on its own
    NONSENIOR slip (merge_early.py) — the main NONSENIOR slip must not
    re-book them."""
    build = cat["build"]
    if cat["name"] == "nonsenior":
        pool = [v for v in eligible
                if not v.get("early_pass_done") and is_nonsenior_leg(v)]
    elif build["pool"] == "eligible_early":
        # Overnight is exempt from senior routing: early fixtures
        # belong to the early pass whatever their level.
        pool = [v for v in eligible if v.get("early_pass_done")]
    else:
        # Main-run senior pools exclude early-pass legs (Overnight)
        # and non-senior legs (NONSENIOR, D-17 no mixing).
        pool = [v for v in eligible
                if not v.get("early_pass_done")
                and not is_nonsenior_leg(v)]
    # 5 Dec 2026 value fix (D-b B2): defence in depth — eligibility()
    # already vetoes cut-family / H1 Over 0.5 legs, so no such leg
    # can reach a pool; drop any that does anyway (e.g. a caller that
    # passed a pre-built list instead of eligible_legs() output). No
    # cut-family pool is built (none exists after corners-in — Corners
    # 10 stays, D-f).
    pool = [v for v in pool if not _gate_false(v)
            and whitelist_check(v, cfg)[0]]
    if not corners_flag_on():
        pool = [v for v in pool if not is_corners_leg(v)]
    if build.get("family"):
        pool = [v for v in pool if in_family(v, build["family"], cfg)]
    # NE31: the low_variance pool filter is gone with is_low_variance
    # (rule-19 odds ceiling + 65% bar removed). Family filters above
    # still apply; nothing here filters on odds or probability.
    if build.get("over_1_5_only"):
        pool = [v for v in pool if is_over_1_5(v, cfg)]
    # Strategy slips (17 Dec 2026): thin data is excluded from clean
    # categories that name exclude_thin_data. Categories without the
    # flag keep the C-plus label-and-penalty rule.
    if build.get("exclude_thin_data"):
        pool = [v for v in pool if not v.get("thin_data")
                or _arbiter_final(v)]
    if build.get("require_xg"):
        # xG slip (5 Dec 2026, Peter-ordered, issue #12): only legs
        # whose fixture carries xG data (any source — PREV_XG,
        # Football Charts, APWin).
        pool = [v for v in pool if has_xg(v)]
    expanded = cat.get("name") in EVALUATED_POOL_CATEGORIES
    if expanded:
        # EV+, Lottery and Value Picks draw priced evaluated
        # legs from every family, not only final selections
        # (24 Dec 2026). Options are fenced below and the best
        # surviving leg per fixture is kept.
        pool = _evaluated_options(cat, pool, cfg)
    if build.get("priced_legs_pool"):
        # One ranked pool per fixture: final selection plus every
        # priced evaluated leg recorded for that fixture, so
        # overlapping slips are views of the same pool.
        pool = _priced_leg_pool(cat, pool, eligible, cfg)
        expanded = True
    if build.get("filters"):
        pool = [v for v in pool
                if _leg_filters_ok(v, build["filters"])]
    # Fill to the name: clean slips take from admitted legs only.
    pool = _clean_pool(cat.get("name") or "clean", pool,
                       verdicts=eligible)
    if expanded:
        ranked = RANKERS[_effective_rank_key(cat)](pool)
        pool = _one_leg_per_fixture(ranked)
    return pool


# --------------------------------------- family best-line pools (11 Dec)
# A family category pool that only sees each fixture's single final
# pick can almost never fill: on 11 Dec 2026 zero final selections
# were corners while 19 fixtures carried a corners best_line (16 with
# positive edge). Family pools therefore draw candidate legs from
# evaluated_families.<family>.best_line per eligible fixture, plus the
# final selection when it is itself in the family. Corners also draw
# priced evaluated lines (24 Dec 2026): best-line only made priced
# legs that failed in_set invisible to the pool.

FAMILY_BEST_LINE_SOURCES = {
    "corners": ("corners",),
    "match_result": ("1x2", "draw_no_bet", "double_chance"),
    "halves": ("halves", "both_halves", "second_half_goals"),
}


def _family_sources(cat):
    build = cat.get("build") or {}
    src = build.get("best_line_families")
    if isinstance(src, (list, tuple)) and src:
        return tuple(str(s) for s in src)
    return FAMILY_BEST_LINE_SOURCES.get(build.get("family") or "", ())


def _valid_best_line(line):
    """A best_line dict validated fail-closed for booking, or None."""
    if not isinstance(line, dict):
        return None
    market, outcome = line.get("market"), line.get("outcome")
    specifier, market_id = line.get("specifier"), line.get("market_id")
    if not isinstance(market, str) or not market.strip():
        return None
    if not isinstance(outcome, str) or not outcome.strip():
        return None
    if not isinstance(specifier, str):
        return None
    if market_id is None or str(market_id).strip() == "":
        return None
    odds, edge = _num(line.get("odds")), _num(line.get("value_edge"))
    if odds is None or odds <= 1.0:
        return None
    # C-plus: value/confidence never fence family legs; penalty ranks.
    if is_under_direction({"market": market, "outcome": outcome}):
        return None
    return line


# Priced evaluated line slots beside best_line, in read order. A
# packet may record every priced line it evaluated for a family
# under one of these names; each entry must carry the exact
# booking identity (market, market_id, specifier, outcome, odds)
# or _valid_best_line refuses it. Prose in the family reason is
# never parsed for a price.
PRICED_LINE_SLOTS = ("lines", "priced_lines", "priced_legs",
                     "evaluated_lines", "candidates")


def _leg_identity_key(leg):
    """Exact leg identity: event, market, specifier, outcome."""
    return (str((leg or {}).get("eventId") or ""),
            str((leg or {}).get("market_id") or ""),
            str((leg or {}).get("market") or "").strip(),
            str((leg or {}).get("specifier") or "").strip(),
            str((leg or {}).get("outcome") or "").strip())


def _priced_evaluated_lines(v, fam):
    """[(line, is_best_line)] for one evaluated family.

    Every priced evaluated leg the packet recorded for the
    family, not only the in-set best line (24 Dec 2026: Halves
    reported 8 candidates against 22 positive best lines and
    Clean Sheet 1 against 19, because each fixture collapsed to
    one option before the fences ran). Deduplicated on exact
    identity, best line first, banned directions excluded by
    _valid_best_line."""
    entry = ((v or {}).get("evaluated_families") or {}).get(fam)
    if not isinstance(entry, dict):
        return []
    out, seen = [], set()
    raw = [(entry.get("best_line"), True)]
    for slot in PRICED_LINE_SLOTS:
        rows = entry.get(slot)
        if isinstance(rows, list):
            raw.extend((row, False) for row in rows)
    for row, is_best in raw:
        line = _valid_best_line(row)
        if line is None:
            continue
        key = (str(line.get("market_id") or ""),
               str(line.get("market") or "").strip(),
               str(line.get("specifier") or "").strip(),
               str(line.get("outcome") or "").strip())
        if key in seen:
            continue
        seen.add(key)
        out.append((line, is_best))
    return out


def _carry_claimed_probability(leg, v):
    """Copy the signed claim onto a leg only on exact identity.

    Exact means event, market, specifier, outcome, and chosen
    engine where carried. Alternative, family, best-line,
    evaluated, and synthetic legs with a different identity print
    claimed status missing with the reason named. The copy is
    deep, so leg mutation never reaches the signed verdict.
    """
    label = _claimed_probability.stale_reason_label(
        (v or {}).get("claimed_probability_stale_reason"))
    if label is None:
        # A stale value carried on the leg itself, as a final copy
        # dict(v) carries it, wins the same way.
        label = _claimed_probability.stale_reason_label(
            leg.get("claimed_probability_stale_reason"))
    if label is not None:
        # Stale wins over the verdict claim, the stamp copy, and a
        # precarried exact leg claim alike, falsy corrupt shapes
        # included. The producer clears verdict and final together,
        # so any of them beside a stale value is contradictory.
        leg.pop("claimed_probability", None)
        leg["claimed_probability_status"] = "missing"
        leg["claimed_probability_reason"] = label
        return leg
    source = (v or {}).get("claimed_probability")
    if not isinstance(source, dict):
        stamp = (v or {}).get("arbiter")
        if isinstance(stamp, dict):
            source = stamp.get("claimed_probability")
    if not isinstance(source, dict):
        # A leg may already carry the claim from a final copy.
        source = leg.get("claimed_probability")
    identity = {
        "event_id": leg.get("eventId") or leg.get("event_id"),
        "market": leg.get("market"),
        "outcome": leg.get("outcome"),
    }
    if "specifier" in leg:
        identity["specifier"] = leg.get("specifier")
    engine = leg.get("chosen_engine") or (v or {}).get(
        "chosen_engine")
    if engine is None and isinstance((v or {}).get("arbiter"), dict):
        engine = v["arbiter"].get("chosen_engine")
    if not isinstance(source, dict):
        leg.pop("claimed_probability", None)
        leg["claimed_probability_status"] = "missing"
        leg["claimed_probability_reason"] = \
            "claimed_probability_absent"
        return leg
    copied, reason = _claimed_probability.copy_claimed_for_identity(
        source, identity, engine)
    if copied is None:
        leg.pop("claimed_probability", None)
        leg["claimed_probability_status"] = "missing"
        leg["claimed_probability_reason"] = reason
        return leg
    status, status_reason = (
        _claimed_probability.validate_claimed_probability(
            copied, identity, engine))
    leg["claimed_probability"] = copied
    leg["claimed_probability_status"] = status
    leg["claimed_probability_reason"] = status_reason
    if engine is not None:
        leg.setdefault("chosen_engine", engine)
    return leg


def _carry_exact_leg_gate_fields(leg, v):
    """Carry odds age and the exact-leg audit onto a synthetic leg.

    The release gate (Q4/Q17) fails closed without a fresh audit
    on the exact final leg and a known odds age. A synthetic leg
    must not inherit the selected pick audit when it is a
    different market, specifier, outcome or price: that audit
    never judged this leg. It carries the audit only when the
    stamp matches this leg exactly, and odds age only as
    recorded on the source verdict or line. Nothing is invented:
    a leg with no exact audit stays audit-missing and the gate
    drops it."""
    _carry_claimed_probability(leg, v)
    if leg.get("odds_age_hours") is None and \
            (v or {}).get("odds_age_hours") is not None:
        leg["odds_age_hours"] = v["odds_age_hours"]
    if leg.get("goal_verifier"):
        return leg
    gv = (v or {}).get("goal_verifier") or {}
    audit = gv.get("evidence_audit") or {}
    stamp = (str(audit.get("audited_market") or "").strip(),
             str(audit.get("audited_specifier") or "").strip(),
             str(audit.get("audited_outcome") or "").strip())
    identity = (str(leg.get("market") or "").strip(),
                str(leg.get("specifier") or "").strip(),
                str(leg.get("outcome") or "").strip())
    if audit and stamp == identity and \
            _num(audit.get("audited_odds")) is not None and \
            _num(audit.get("audited_odds")) == _num(leg.get("odds")):
        # Deep copy: leg normalise rebinds audits in place at
        # the leg price, and a shared goal_verifier let an alt
        # leg at old odds corrupt the verdict audits, which
        # then read stale at release (Qalali, 24 Dec 2026).
        leg["goal_verifier"] = copy.deepcopy(gv)
    return leg


def _leg_truth(leg, v, normalise=True):
    """F-351: a non-verdict leg carries labels, penalty and
    rationale computed for THAT leg, never inherited from the
    fixture verdict (26/61 booked legs inherited both)."""
    _carry_exact_leg_gate_fields(leg, v)
    leg.setdefault("odds_retrieved_at", v.get("odds_retrieved_at"))
    if _coherence_gate is not None:
        if normalise and leg.get("raw_prob") is not None \
                and leg.get("implied_prob") is not None:
            _coherence_gate.normalise(leg)
        elif leg.get("ev_value") is None:
            leg["ev_value"] = _coherence_gate.candidate_ev(leg)
        aligned = None
        _sp = _story_gate.story_pick_of(v) if _story_gate else None
        if _sp:
            probe = dict(leg)
            probe["story_pick"] = _sp
            probe["story_fallthrough"] = v.get("story_fallthrough")
            aligned = _story_gate.is_aligned(probe)
        labels = _coherence_gate.leg_labels(leg, aligned=aligned)
        leg["gate_labels"] = labels
        leg["ranking_penalty_pts"] = 25.0 * len(labels)
        if isinstance(leg.get("combined_score"), (int, float)):
            leg["combined_score_labelled"] = round(
                leg["combined_score"] - leg["ranking_penalty_pts"], 2)
        leg["rationale"] = _coherence_gate.regenerate_rationale(
            leg, labels)
        leg["rationale_basis"] = "regenerated_leg_fields_f351"
    return leg


def _restore_recorded_best_line_raw_prob(leg, line):
    """R19 (14 Dec 2026): a best-line leg's raw_prob is an exact copy
    of the recorded best_line raw_prob -- that is the validator's
    contract. A best_line that was never normalised at merge (family
    not selected; the P0 global-argmax swap does not normalise
    evaluated_families) records the unshrunk claim, so _leg_truth's
    coherence normalise shrank the leg copy only (Halves 10:
    Chrobry Glogow 56.3 vs recorded 70.1, Psim Yogyakarta 50.8 vs
    60.5) and R19 failed a truthful leg. Restore the recorded value;
    the shrink stays disclosed in halves_shrunk_prob /
    raw_prob_unshrunk and in confidence/value_edge, which remain on
    the shrunk basis. An already-normalised best_line records the
    shrunk value, so this is a no-op there -- never a double shrink,
    and the gate is not weakened: the leg must still match the
    recorded source exactly."""
    recorded = _num(line.get("raw_prob"))
    if recorded is not None:
        leg["raw_prob"] = recorded
        implied = _num(leg.get("implied_prob"))
        if implied is not None:
            # Frozen edge definition: raw edge is the raw
            # probability minus the implied probability, on the
            # restored recorded basis, never the shrunk basis.
            leg["raw_edge"] = round(recorded - implied, 2)
    return leg


def _family_synthetic_leg(v, fam, line, source_kind="best_line"):
    """A verdict-shaped leg for a family best line, or for a priced
    evaluated corners line (source_kind="priced_line", 24 Dec 2026
    funnel fix). Carries the exact bookAs triple (market_id /
    market_name / specifier / selection_desc) the booker binds on.
    A best-line leg is sourced_from "family_best_line:<family>" so
    the validator checks it against the recorded best_line, never
    the final selection. A priced-line leg is sourced_from
    "family_priced_line:<family>" and carries its in_set state
    named on the leg, so a priced leg that failed selectability is
    visible and labelled instead of invisible."""    # A recorded best_line may omit value_edge/implied_prob (older
    # packets); derive them from raw_prob and odds instead of
    # crashing the whole build on a KeyError.
    _odds = float(line["odds"])
    _implied = _num(line.get("implied_prob"))
    if _implied is None:
        _implied = 100.0 / _odds
    _edge = _num(line.get("value_edge"))
    if _edge is None:
        _raw = _num(line.get("raw_prob"))
        _edge = (_raw - _implied) if _raw is not None else (
            _num(line.get("raw_edge")) or 0.0)
    leg = {
        "eventId": v["eventId"], "home": v.get("home"),
        "away": v.get("away"), "league": v.get("league"),
        "level": v.get("level"), "kickoff_wat": v.get("kickoff_wat"),
        "verdict": "SELECTION", "market": line["market"],
        "market_family": fam, "market_id": str(line["market_id"]),
        "specifier": line["specifier"], "outcome": line["outcome"],
        "odds": float(line["odds"]),
        "raw_prob": _num(line.get("raw_prob")),
        "combined_score": _num(line.get("combined_score")) or 0,
        "confidence": _num(line.get("confidence")) or 0,
        "value_edge": _edge,
        "raw_edge": _num(line.get("raw_edge")),
        "implied_prob": _implied,
        "score_breakdown": line.get("score_breakdown"),
        "thin_data": bool(v.get("thin_data")),
        "early_pass_done": False, "pivoted": False,
        "original_under_market": None,
        "bookAs": {"market_id": str(line["market_id"]),
                   "market_name": line["market"],
                   "specifier": line["specifier"],
                   "selection_desc": line["outcome"]},
        "sourced_from": ("family_priced_line:%s" % fam
                         if source_kind in ("priced_line", "priced_leg")
                         else "family_best_line:%s" % fam),
        "evaluated_not_selected": True,
        "confidence_basis": ("recorded_priced_line"
                             if source_kind in ("priced_line", "priced_leg")
                             else "recorded_best_line"),
    }
    # F-351: carry unshrunk claim so leg normalise is idempotent
    # (no double halves shrink, R19). Six literal assignments, not
    # a loop over field names, so each carry judges on its own
    # spelling in the orphan rule audit (lane872).
    if line.get("p_push") is not None:
        leg["p_push"] = line["p_push"]
    if line.get("p_win") is not None:
        leg["p_win"] = line["p_win"]
    if line.get("p_draw") is not None:
        leg["p_draw"] = line["p_draw"]
    if line.get("raw_prob_unshrunk") is not None:
        leg["raw_prob_unshrunk"] = line["raw_prob_unshrunk"]
    if line.get("corners_lambda") is not None:
        leg["corners_lambda"] = line["corners_lambda"]
    if line.get("evidence_verdict") is not None:
        leg["evidence_verdict"] = line["evidence_verdict"]
    if leg.get("raw_edge") is None and leg.get("raw_prob") is not None:
        leg["raw_edge"] = round(leg["raw_prob"] - _implied, 2)
    leg["gate_labels"]=list(v.get("gate_labels") or [])
    leg["ranking_penalty_pts"]=penalty_pts(v)
    leg["combined_score_labelled"]=round(
        leg["combined_score"]-leg["ranking_penalty_pts"], 2)
    leg["ev_value"]=_num(line.get("ev_value"))
    leg["rationale"]=v.get("rationale")
    leg["story_pick"]=v.get("story_pick")
    _board = {"market": v.get("market"), "outcome": v.get("outcome"),
              "specifier": v.get("specifier") or "",
              "odds": _num(v.get("odds"))}
    leg["board_pick"] = _board
    leg["slip_leg"] = {"market": line["market"],
                       "outcome": line["outcome"],
                       "specifier": line["specifier"],
                       "odds": float(line["odds"])}
    leg["is_alt"] = (_board["market"] != line["market"]
                     or _board["outcome"] != line["outcome"]
                     or _board["specifier"] != line["specifier"])
    _kind_words = ("priced evaluated line" if source_kind in ("priced_line", "priced_leg")
                   else "best line")
    leg["alt_reason"] = (
        "family %s for %s; board pick is %s %s, slip leg is "
        "%s %s" % (_kind_words, fam, _board["market"],
                   _board["outcome"], line["market"], line["outcome"])
        if leg["is_alt"] else
        "family %s matches the board pick" % _kind_words)
    # A best line audited on its exact identity carries that
    # audit and its odds age onto the leg; without them the
    # release gate fails closed on this leg (Q4/Q17).
    if line.get("goal_verifier"):
        leg["goal_verifier"] = copy.deepcopy(line["goal_verifier"])
    if line.get("odds_age_hours") is not None:
        leg["odds_age_hours"] = line["odds_age_hours"]
    _cl = _corners_lambda(v, leg)
    if _cl is not None:
        leg["corners_lambda"] = _cl
    _bind_exact_signed_odds(leg, v)
    _leg_truth(leg, v)
    _restore_recorded_best_line_raw_prob(leg, line)
    _bind_exact_signed_odds(leg, v)
    if _parity is not None:
        _parity.stamp_parity(leg, v)
    # Print and penalty-rank the judgement labels on this exact
    # leg. Story-weak already has its extra penalty in
    # penalty_pts, so it is not added to the base a second time.
    _labels = list(leg.get("gate_labels") or [])
    _added = 0
    for _label in slip_ranking_labels(leg, None, None, verdict=v):
        if _label in ("story_weak_disagreement",
                      "below_clean_floor"):
            # Both already carry their own penalty in
            # penalty_pts. A flat charge here would count the
            # same weakness twice.
            if _label not in _labels:
                _labels.append(_label)
            continue
        if _label not in _labels:
            _labels.append(_label)
            _added += 1
    if _added:
        leg["gate_labels"] = _labels
        leg["ranking_penalty_pts"] = (
            (_num(leg.get("ranking_penalty_pts")) or 0.0)
            + 25.0 * _added)
        leg["combined_score_labelled"] = round(
            leg["combined_score"] - leg["ranking_penalty_pts"], 2)
    if not leg.get("goal_verifier") and \
            (leg.get("parity") or {}).get("ok"):
        # Exact-leg audit producer: analysis audits the selected
        # pick only, while the slip contract excludes synthetic
        # legs without an audit bound to this exact leg. The
        # deterministic parity record is that audit:
        # direction, evidence floor, calibration and lb_ev all
        # judged on this leg itself. Stamp it bound
        # to market, specifier, outcome and odds, with its basis
        # named. A parity failure stamps nothing and ships never.
        leg["goal_verifier"] = {"evidence_audit": {
            "verdict": leg.get("evidence_verdict"),
            "audited_market": leg["market"],
            "audited_specifier": leg["specifier"],
            "audited_outcome": leg["outcome"],
            "audited_odds": leg.get("odds"),
            "basis": "parity_exact_leg",
            "evidence": (
                "Parity exact-leg audit: proof fields judged on "
                "this leg, evidence %s, estimated chance %s percent, "
                "cautious value margin %s"
                % (leg.get("evidence_verdict"), leg.get("c_hat"),
                   leg.get("lb_ev"))),
        }}
    if fam == "corners" or is_corners_leg(leg):
        # Name the selectability state on the leg itself. A priced
        # leg that is not in_set stays in the pool, labelled and
        # penalty-ranked (C-plus); it is never silently dropped for
        # failing a gate the discounts made near-impossible, and
        # never silently presented as selectable either.
        _in_set = line.get("in_set")
        if _in_set is not None:
            leg["in_set"] = bool(_in_set)
        leg["corners_in_set_state"] = (
            "in_set" if _in_set is True else
            "not_in_set" if _in_set is False else "not_recorded")
        leg["corners_priced_line"] = source_kind in ("priced_line", "priced_leg")
        if _in_set is False:
            _gate = leg.setdefault("gate_labels", [])
            for _lbl in ("corners_priced_not_in_set", "not_in_set"):
                if _lbl not in _gate:
                    _gate.append(_lbl)
                _base = _num(leg.get("ranking_penalty_pts"))
                if _base is not None:
                    leg["ranking_penalty_pts"] = _base + 25.0
                    if isinstance(leg.get("combined_score"),
                                  (int, float)):
                        leg["combined_score_labelled"] = round(
                            leg["combined_score"]
                            - leg["ranking_penalty_pts"], 2)
        _stamp_corners_labels(leg, v)
    if v.get("track") is not None:
        leg["track"] = v["track"]
    return leg


def _family_edge(x):
    """Ranking edge for a family leg.

    Corners selectability reads raw edge before confidence
    discounts. The discount stack still prints through labels
    and penalty, but it no longer makes a positive raw-edge
    corners line invisible. Other families read value edge.
    Plain story markets get the small plainness advantage.
    """
    edge = None
    if is_corners_leg(x):
        edge = _num(x.get("raw_edge"))
    if edge is None:
        edge = _num(x.get("value_edge")) or 0.0
    return edge - market_plainness_penalty_pts(x)


def _family_rank_key(x):
    """Plain category rank for family candidates (no goals-rich)."""
    if _phase7_on():
        return (penalty_pts(x), *_ev_prefix(x),
                -_family_edge(x),
                -(x.get("raw_prob") or 0),
                x.get("kickoff_wat") or "", str(x["eventId"]))
    return (penalty_pts(x), *_ev_prefix(x),
            -_family_edge(x),
            -(labelled_score(x) - market_plainness_penalty_pts(x)),
            x.get("kickoff_wat") or "", str(x["eventId"]))


def _priced_lines_for_verdict(v, sources=None):
    """Yield (family, line, kind) for every recorded priced line.

    Sources are evaluated_families.<family>.best_line, the same
    record's priced_legs list under any of its recorded names,
    and a verdict-level priced_legs list carrying its family.
    Reason text is never parsed for a price or a leg.
    """
    wanted = set(sources) if sources is not None else None
    fams = v.get("evaluated_families") or {}
    if isinstance(fams, dict):
        for fam, record in fams.items():
            if wanted is not None and fam not in wanted:
                continue
            if not isinstance(record, dict):
                continue
            line = _valid_best_line(record.get("best_line"))
            if line is not None:
                yield fam, line, "best_line"
            for key in ("priced_legs", "priced_lines",
                        "evaluated_lines", "lines"):
                rows = record.get(key)
                if not isinstance(rows, list):
                    continue
                for row in rows:
                    line = _valid_best_line(row)
                    if line is not None:
                        yield fam, line, "priced_leg"
    rows = v.get("priced_legs")
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            fam = row.get("market_family") or row.get("family")
            if not fam or (wanted is not None and fam not in wanted):
                continue
            line = _valid_best_line(row)
            if line is not None:
                yield str(fam), line, "priced_leg"


def _option_admitted(cat_name, leg, verdict, cfg=None):
    """True when one pool option passes admission and proof.

    Used only to choose the best option for a fixture before the
    clean pool runs. A priced leg that passes the clean floor
    must not lose its fixture slot to a best line that fails the
    floor, which is how Halves and Clean Sheet starved while
    positive priced legs sat in the same family record.
    """
    ok, _reasons = slip_admission(leg, cfg, cat_name, verdict=verdict)
    if not ok:
        return False
    if _parity is None:
        return True
    _parity.ensure_lb_fields(leg)
    return bool(_parity.slip_admission_ok(cat_name, leg)
                and _parity.shippable_proof_ok(leg))


def _option_sort_key(cat, leg, verdict, cfg=None):
    build = (cat or {}).get("build") or {}
    admitted = _option_admitted(cat.get("name") or "clean", leg,
                                 verdict, cfg)
    filter_ok = _leg_filters_ok(leg, build.get("filters"))
    return (0 if admitted else 1,
            0 if filter_ok else 1,
            penalty_pts(leg), *_ev_prefix(leg),
            -_family_edge(leg),
            -(labelled_score(leg)
              - market_plainness_penalty_pts(leg)),
            leg.get("kickoff_wat") or "", str(leg.get("eventId")))


def _synthetic_options(cat, v, cfg, sources=None):
    """Priced evaluated options for one fixture, deduped by identity."""
    build = cat.get("build") or {}
    family = build.get("family")
    options, seen = [], set()
    counts = {"best_line": 0, "priced_leg": 0}
    for fam, line, kind in _priced_lines_for_verdict(v, sources):
        identity = (str(line.get("market_id")),
                    str(line.get("specifier") or ""),
                    str(line.get("outcome") or ""))
        if identity in seen:
            continue
        seen.add(identity)
        leg = _family_synthetic_leg(v, fam, line, source_kind=kind)
        if sources is not None and build.get("family_filter_best_lines") \
                and family and not in_family(leg, family, cfg):
            continue
        if is_under_direction(leg):
            continue
        if is_corners_leg(leg) and not corners_flag_on():
            continue
        if not whitelist_check(leg, cfg)[0]:
            continue
        if _parity is not None and not (leg.get("parity") or {}).get("ok"):
            # Proof failure only: missing calibration, missing
            # lower-bound value, value basis mismatch, absent
            # verdict, zero chance or NOT_SUPPORTED evidence.
            # Direction, weak audit, unverifiable audit, M1,
            # story-weak and not-in-set are labels in parity.
            continue
        counts[kind] += 1
        options.append((leg, kind))
    return options, counts


def _final_option(v):
    leg = dict(v)
    if not leg.get("sourced_from"):
        leg["sourced_from"] = "family_final_selection"
    if not leg.get("bookAs"):
        leg["bookAs"] = {
            "market_id": str(v.get("market_id") or ""),
            "market_name": v.get("market"),
            "specifier": v.get("specifier") or "",
            "selection_desc": v.get("outcome")}
    # dict(v) shallow-copies the signed claim. Replace it with a
    # deep exact-identity copy, or missing status where the final
    # identity moved after signing.
    _carry_claimed_probability(leg, v)
    return leg


def _priced_leg_pool(cat, base_pool, eligible, cfg):
    """One admitted-first leg per fixture from finals plus priced legs.

    Lottery and EV+ Six use this pool. Lottery can therefore
    reach toward forty distinct eligible fixtures when a priced
    evaluated leg passes its labelled sanity fence and the final
    pick does not. EV+ Six can reach six positive-value legs
    without an audit or M1 fence. No fixture is added beyond the
    eligible senior main-run selections, and no leg is padded.
    """
    build = cat.get("build") or {}
    base_by_id = {}
    for leg in base_pool or []:
        base_by_id.setdefault(str(leg.get("eventId")), leg)
    out = []
    for v in eligible or []:
        if not isinstance(v, dict) or _gate_false(v) \
                or v.get("early_pass_done") or is_nonsenior_leg(v) \
                or is_simulated_fixture(v):
            continue
        if build.get("exclude_thin_data") and v.get("thin_data") \
                and not _arbiter_final(v):
            continue
        options = []
        final = base_by_id.get(str(v.get("eventId")))
        if final is not None and not is_under_direction(final) \
                and whitelist_check(final, cfg)[0]:
            options.append((_final_option(final), "final"))
        priced, _counts = _synthetic_options(cat, v, cfg, sources=None)
        options.extend(priced)
        options = _prefer_signed_row_copies(options, v)
        if not options:
            continue
        options.sort(key=lambda item: _option_sort_key(
            cat, item[0], v, cfg))
        out.append(options[0][0])
    return out


def _family_candidates(cat, eligible, verdicts, cfg):
    """Candidate legs for a family category: one per fixture.

    Every priced evaluated leg in the source families is an
    option, beside the final selection when it is in the family.
    Options are fenced first and the best surviving option per
    fixture is kept, ranked with its labels and penalties. The
    old shape collapsed each fixture to one option before the
    fences ran, so a fenced top option emptied the fixture
    although another priced leg passed (24 Dec 2026). Fixtures
    must be slip-eligible senior main-run selections. A hard
    leg's evaluated lines never enter. The clean floor still
    binds clean slips through _clean_pool, and banned
    directions never enter."""
    sources = _family_sources(cat)
    family = (cat.get("build") or {}).get("family")
    if not corners_flag_on() and (family == "corners"
                                  or "corners" in sources):
        return [], {"best_line_candidates": 0,
                    "priced_evaluated_candidates": 0,
                    "priced_line_candidates": 0,
                    "final_selection_candidates": 0,
                    "best_line_options": 0,
                    "priced_leg_options": 0,
                    "admitted_pool": 0,
                    "senior_eligible_fixtures": 0,
                    "corners_flag_off": True}
    build = cat.get("build") or {}
    eligible_ids = {v["eventId"] for v in eligible
                    if not _gate_false(v)
                    and not v.get("early_pass_done")
                    and not is_nonsenior_leg(v)
                    and not is_simulated_fixture(v)
                    and not (build.get("exclude_thin_data")
                             and v.get("thin_data")
                             and not _arbiter_final(v))}
    by_id = {}
    for v in (verdicts if verdicts is not None else eligible):
        if isinstance(v, dict) and not _gate_false(v) \
                and v.get("eventId") in eligible_ids:
            by_id[v["eventId"]] = v
    candidates = []
    _seen_options = {"best_line": 0, "priced_leg": 0}
    # Counted drops, one per fixture (19 Dec 2026, slice CZ): a
    # fixture with a family signal but no candidate option is
    # attributed once, to the first gate that dropped it, in
    # check order. The empty reason names these counts instead
    # of claiming no signal existed.
    drop_reasons = {}
    for eid, v in by_id.items():
        options = []
        fixture_drops = []
        if family and in_family(v, family, cfg) \
                and not is_under_direction(v) \
                and whitelist_check(v, cfg)[0]:
            final_leg = dict(v)
            if not final_leg.get("sourced_from"):
                final_leg["sourced_from"] = "family_final_selection"
            if not final_leg.get("bookAs"):
                final_leg["bookAs"] = {
                    "market_id": str(v.get("market_id") or ""),
                    "market_name": v.get("market"),
                    "specifier": v.get("specifier") or "",
                    "selection_desc": v.get("outcome")}
            options.append(final_leg)
        for fam in sources:
            _entry = (v.get("evaluated_families") or {}).get(fam)
            if isinstance(_entry, dict) and _entry.get("best_line") \
                    and _valid_best_line(_entry.get("best_line")) is None:
                fixture_drops.append("invalid_best_line")
            for line, is_best in _priced_evaluated_lines(v, fam):
                leg = _family_synthetic_leg(
                    v, fam, line,
                    source_kind=("best_line" if is_best
                                 else "priced_line"))
                if build.get("family_filter_best_lines") and family \
                        and not in_family(leg, family, cfg):
                    fixture_drops.append("family_filter")
                    continue  # e.g. Goal Rush: Over/GG-Yes only
                if is_under_direction(leg):
                    fixture_drops.append("under_direction")
                    continue  # never Under, never GG-No
                if _parity is not None and not (
                        leg.get("parity") or {}).get("ok"):
                    _pr = (leg.get("parity") or {}).get("reasons") or []
                    fixture_drops.append(_pr[0] if _pr and all(ch.isalnum() or ch in "_-" for ch in str(_pr[0])) else "parity")
                    continue  # themed parity: direction/lb/cal
                if is_corners_leg(leg) and not corners_flag_on():
                    fixture_drops.append("corners_flag_off")
                    continue
                if not whitelist_check(leg, cfg)[0]:
                    fixture_drops.append("whitelist")
                    continue
                # Rank on the leg's post-normalise edge, never
                # the stale claimed best_line edge (14 Dec:
                # claimed 16.6 vs shrunk 7.5 on the Chrobry
                # halves line). _family_rank_key reads the leg.
                _seen_options["best_line" if is_best
                              else "priced_leg"] += 1
                options.append(leg)
        if not options:
            if fixture_drops:
                _r = fixture_drops[0]
                drop_reasons[_r] = drop_reasons.get(_r, 0) + 1
            continue
        # Exact-identity dedupe, best ranked copy kept, except
        # the signed row copy always survives its synthetic
        # exact-identity twin: rank was computed on the stale
        # line price. A priced line identical to the final
        # selection is one leg at the refreshed signed odds.
        options.sort(key=_family_rank_key)
        candidates.extend(_prefer_signed_row_copies(options, v))
    # Gate drops after options exist are counted per fixture:
    # a fixture counts once, only when the gate removes its
    # last option. Leg counts would mix units with the
    # per-fixture counts above and overstate the reason.
    def _count_fixture_drops(before, after, reason):
        lost = ({c.get("eventId") for c in before}
                - {c.get("eventId") for c in after})
        if lost:
            drop_reasons[reason] = (
                drop_reasons.get(reason, 0) + len(lost))
    if build.get("exclude_thin_data"):
        _before = candidates
        candidates = [c for c in candidates
                      if not c.get("thin_data")
                      or _arbiter_final(c)]
        _count_fixture_drops(_before, candidates, "thin_data")
    if build.get("filters"):
        _before = candidates
        candidates = [c for c in candidates
                      if _leg_filters_ok(c, build["filters"])]
        _count_fixture_drops(_before, candidates, "filters")
    _before = candidates
    candidates = _clean_pool(cat.get("name") or "clean", candidates,
                             verdicts=list(by_id.values()))
    _count_fixture_drops(_before, candidates, "clean_gate")
    # Best surviving option per fixture, in category rank order.
    candidates.sort(key=_family_rank_key)
    candidates = _one_leg_per_fixture(candidates)
    # Goal Rush (17 Dec 2026): goals-rich leagues first when the
    # goals-rich promotion is on; membership only, printed order
    # stays the category rank order.
    if cat.get("name") == "goal_rush":
        g = _goals_rich_cfg(cfg)
        if g is not None and _goals_rich_promoted(g, "goal_rush"):
            candidates = _goals_rich.shadow_rank(
                "goal_rush", candidates, penalty_fn=penalty_pts,
                edge_fn=lambda v: _num(v.get("value_edge")) or 0.0,
                weights=g.get("weights") or None)
            for v in candidates:
                _goals_rich.annotate("goal_rush", v,
                                     weights=g.get("weights") or None)
    def _kind(leg):
        sourced = str(leg.get("sourced_from") or "")
        if sourced.startswith("family_priced_line"):
            return "priced"
        if sourced.startswith("family_best_line"):
            return "best"
        return "final"
    return candidates, {
        "best_line_candidates": sum(
            1 for c in candidates if _kind(c) == "best"),
        "priced_evaluated_candidates": sum(
            1 for c in candidates if _kind(c) == "priced"),
        # Corners lane count name, same number, one truth.
        "priced_line_candidates": sum(
            1 for c in candidates if _kind(c) == "priced"),
        "priced_leg_candidates": sum(
            1 for c in candidates if _kind(c) == "priced"),
        "best_line_options": _seen_options["best_line"],
        "priced_leg_options": _seen_options["priced_leg"],
        "admitted_pool": len(candidates),
        "final_selection_candidates": sum(
            1 for c in candidates if _kind(c) == "final"),
        "senior_eligible_fixtures": len(eligible_ids),
        "drop_reasons": drop_reasons}


# Categories whose pool is every priced evaluated leg, not only
# final selections (24 Dec 2026). Family categories get the same
# treatment inside _family_candidates, scoped to their families.
EVALUATED_POOL_CATEGORIES = frozenset(
    {"ev_plus_six", "lottery_ticket", "value_picks"})


def _evaluated_options(cat, finals, cfg):
    """Final selections plus every priced evaluated leg on the
    same fixtures, exact-identity deduplicated.

    The caller fences the options (category filters, clean
    floor or Lottery fence) and keeps the best surviving leg
    per fixture. Banned directions never enter, a synthetic leg
    must carry a passing parity record, and labels and
    penalties ride on the leg for ranking."""
    options = list(finals)
    seen = {_leg_identity_key(v) for v in finals}
    for v in finals:
        fams = v.get("evaluated_families") or {}
        for fam in sorted(fams):
            for line, is_best in _priced_evaluated_lines(v, fam):
                leg = _family_synthetic_leg(
                    v, fam, line,
                    source_kind=("best_line" if is_best
                                 else "priced_line"))
                key = _leg_identity_key(leg)
                if key in seen:
                    continue
                if is_under_direction(leg):
                    continue
                if _parity is not None and not (
                        leg.get("parity") or {}).get("ok"):
                    continue
                if is_corners_leg(leg) and not corners_flag_on():
                    continue
                if not whitelist_check(leg, cfg)[0]:
                    continue
                seen.add(key)
                options.append(leg)
    return options


def _apply_combined_odds_cap(cat, legs, cfg, notes):
    """Peter 11 Dec 2026: cap Match/non-lottery top_n slips at ~1000
    combined (config global.combined_odds_cap). Band slips and the
    Lottery quota are exempt. Drops lowest-ranked legs, counted."""
    spec = ((cfg or {}).get("global") or {}).get("combined_odds_cap") or {}
    cap = spec.get("cap")
    if not cap or cat.get("name") in (spec.get("exempt") or []):
        return legs
    if (cat.get("build") or {}).get("quota"):
        return legs
    legs = list(legs); dropped = 0
    while len(legs) > 1 and combined_odds(legs) > float(cap):
        legs.pop(); dropped += 1
    if dropped:
        notes.append(
            f"combined-odds cap {float(cap):g}: dropped {dropped} "
            f"lowest-ranked leg(s); combined {combined_odds(legs):.2f}")
    return legs


def _build_top_n(cat, eligible, cfg, verdicts=None):
    build = cat["build"]
    if _family_sources(cat):
        pool, counts = _family_candidates(cat, eligible, verdicts, cfg)
        ranked = _one_leg_per_fixture(pool)
        n = _effective_top_n(cat)
        legs = ranked[:n]
        if cat.get("name") == "goal_rush":
            _g = _goals_rich_cfg(cfg)
            if _g is not None and _goals_rich_promoted(
                    _g, "goal_rush"):
                # B34: pool is goals-rich ranked; the plain rank
                # of the same pool is the without counterfactual.
                # Stashed for build_slips to pair against the
                # final shipped legs (guards/overlap included).
                _GOAL_RUSH_WITHOUT[0] = _one_leg_per_fixture(
                    sorted(pool, key=_family_rank_key))[:n]
        if cat["name"] == "goal_rush" and ranked:
            # Peter 18 Dec 2026: enhanced A-D ordering on Goal Rush
            # pool, shape unchanged. Previous-method legs recorded
            # paired beside enhanced legs for scoring. Peter
            # 24 Dec 2026: enhanced ordering stays inside the
            # named-list priority class, so it can never undo
            # named Tier A or Tier B membership, and neutral legs
            # are never demoted below one another by league.
            try:
                import three_odds_enhanced as _tos_g
                _prev = list(legs)
                ranked = _tos_g.rank_eligible(ranked)
                _g2 = _goals_rich_cfg(cfg)
                if _g2 is not None and _goals_rich_promoted(
                        _g2, "goal_rush"):
                    ranked = sorted(
                        ranked,
                        key=lambda v: _goals_rich.priority(v)[0])
                legs = ranked[:n]
                _run_dir = os.environ.get("GOAT_RUN_DIR")
                if _run_dir:
                    import json as _json_g
                    from datetime import datetime as _dt_g
                    from zoneinfo import ZoneInfo as _ZI_g
                    _date_g = _dt_g.now(_ZI_g("Africa/Lagos")).strftime(
                        "%Y-%m-%d")
                    with open(os.path.join(
                            _run_dir,
                            "goal_rush_enhanced_paired.jsonl"),
                            "a", encoding="utf-8") as _f:
                        _f.write(_json_g.dumps({
                            "date": _date_g, "category": "goal_rush",
                            "previous_legs": [l.get("eventId")
                                              for l in _prev],
                            "enhanced_legs": [l.get("eventId")
                                              for l in legs],
                            "shape": "unchanged top_n %d" % n}) + "\n")
            except Exception:
                pass
        shortfall = None
        if len(legs) < n:
            _drops = counts.get("drop_reasons") or {}
            _drop_text = ("; dropped: " + ", ".join(
                "%s=%d" % kv for kv in sorted(_drops.items()))
                if _drops else "")
            shortfall = (
                f"books short: {len(legs)} of {n}, only {len(pool)} "
                f"candidate leg(s) ({counts['best_line_candidates']} "
                f"best line(s), "
                f"{counts.get('priced_evaluated_candidates', 0)} "
                f"priced evaluated leg(s), "
                f"{counts['final_selection_candidates']} final "
                f"selection(s)) among "
                f"{counts['senior_eligible_fixtures']} senior eligible "
                f"fixture(s){_drop_text}; books short, never pads")
        notes = ["family pool: %s candidate(s) from priced "
                 "evaluated legs in the family plus final "
                 "selections, ranked with labels and penalties"
                 % len(pool)]
        if cat["name"] == "goal_rush":
            notes.append(
                "Goal Rush enhanced ordering (18 Dec 2026): blend "
                "65 percent market chance and 35 percent estimated "
                "chance, both teams to score and first half "
                "boosts when carried, "
                "disagreement demotion; shape unchanged, previous "
                "method paired in goal_rush_enhanced_paired.jsonl")
            _g3 = _goals_rich_cfg(cfg)
            if _g3 is not None:
                _promoted = _goals_rich_promoted(_g3, "goal_rush")
                _would = _goals_rich.shadow_rank(
                    "goal_rush", ranked, penalty_fn=penalty_pts,
                    edge_fn=_edge_of,
                    weights=_g3.get("weights") or None)[:n]
                for _v in legs:
                    _goals_rich.annotate(
                        "goal_rush", _v,
                        weights=_g3.get("weights") or None)
                _classes = {}
                for _v in legs:
                    _lbl = _goals_rich.priority(_v)[1]
                    _classes[_lbl] = _classes.get(_lbl, 0) + 1
                notes.append(
                    "goals-rich %s (Peter named list only): "
                    "would-be legs %s; shipped legs %s; classes "
                    "%s; every other league neutral with no "
                    "penalty; no league cap, no quota"
                    % ("promoted" if _promoted else "shadow",
                       [v.get("eventId") for v in _would],
                       [v.get("eventId") for v in legs], _classes))
        legs = _apply_combined_odds_cap(cat, legs, cfg, notes)
        return legs, len(pool), shortfall, notes
    pool = _filtered_pool(cat, eligible, cfg)
    ranked = _one_leg_per_fixture(RANKERS[_effective_rank_key(cat)](pool))
    n = _effective_top_n(cat)
    notes = []
    legs = _goals_rich_shadow(cat["name"], ranked, cfg, notes,
                              lambda r: r[:n])
    qualified = len(pool)
    shortfall = None
    if build.get("quota") and len(legs) < n:
        shortfall = (f"books short: {len(legs)} of {n}, only "
                     f"{qualified} eligible leg(s) in the pool; "
                     f"supported-only wins, never pads with a weak leg")
    elif build.get("require_xg") and len(legs) < XG_10_MIN_ELIGIBLE:
        # F-351 coverage threshold: below the minimum eligible xG
        # legs the slip is empty with the disclosed reason from
        # _empty_reason_and_counts, never a token 1-2 leg slip.
        shortfall = (f"empty: {qualified} eligible leg(s) with xG "
                     f"data, below the {XG_10_MIN_ELIGIBLE}-leg "
                     f"coverage threshold")
        legs = []
    elif build.get("require_xg") and 0 < len(legs) < n:
        shortfall = (f"books short: {len(legs)} of {n}, only "
                     f"{qualified} eligible leg(s) with xG data; "
                     f"books short, never pads")
    elif build.get("shortfall_when_short") and 0 < len(legs) < n:
        if cat["name"] == "lottery_ticket":
            shortfall = (
                f"pool shortfall: {len(legs)} of {n} fixtures; "
                f"only {qualified} eligible selected fixture(s) "
                f"passed the Lottery sanity fence in the pool; "
                f"ships short, never pads. Any later shortfall "
                f"is named kickoff or not offered at booking.")
        else:
            shortfall = (f"books short: {len(legs)} of {n}, only "
                         f"{qualified} eligible leg(s) in the pool; "
                         f"books short, never pads")
    elif not legs:
        shortfall = ("empty: no eligible leg in the pool"
                     + (" (early fixtures kicked off)" if build["pool"] ==
                        "eligible_early" else ""))
    legs = _apply_combined_odds_cap(cat, legs, cfg, notes)
    return legs, qualified, shortfall, notes


def _accumulate_take(ranked, target, cap, ceiling=None, min_legs=0):
    """The NE24 take rule, shared by the selected-legs and totals-line
    accumulate builds: keep adding in rank order while the running
    product is below target; stop at the first product >= target, at
    the cap, or when the pool exhausts. With a ceiling (e.g. 3.50 for
    three_odds): stop BEFORE any leg that would push the running
    product to >= ceiling — that leg is not taken, and the slip books
    with the honest product below the ceiling rather than overshooting
    it. Returns (legs, product,
    ceiling_stopped, ceiling_next_prod): ceiling_stopped is True when
    the ceiling blocked the next leg, and ceiling_next_prod is the
    product that leg would have produced."""
    legs, prod = [], 1.0
    ceiling_stopped, ceiling_next = False, None
    for v in ranked:
        if len(legs) >= cap:
            break
        nxt = prod * float(v["odds"])
        if ceiling is not None and nxt >= ceiling:
            # Odds band (Peter, 11 Dec 2026): never exceed the
            # ceiling, but try later legs that fit inside the band
            # before stopping short below the floor.
            ceiling_stopped, ceiling_next = True, nxt
            continue
        legs.append(v)
        prod = nxt
        if prod >= target and len(legs) >= min_legs:
            break
    return legs, prod, ceiling_stopped, ceiling_next


def _accumulate_shortfall(legs, prod, target, cap, qualified, empty_text,
                          ceiling=None, ceiling_stopped=False,
                          ceiling_next=None):
    """The honest shortfall text for an accumulate build: an empty pool,
    or the target not reached (cap-bound vs pool-exhausted vs
    ceiling-blocked). None when the target was reached."""
    if not legs:
        return empty_text
    if prod < target:
        if ceiling_stopped:
            return (f"target not reached: combined odds {prod:.2f} < "
                    f"{target}, band ceiling {ceiling:.2f} (exclusive): "
                    f"no later leg fits inside the band (next would "
                    f"reach {ceiling_next:.2f}); ships closest below "
                    f"the floor with this reason")
        if len(legs) >= cap:
            why = f"after {len(legs)} leg(s) (cap {cap})"
        else:
            why = (f"after {len(legs)} leg(s), the eligible pool is "
                   f"exhausted (only {qualified} leg(s) in it)")
        return (f"target not reached: combined odds {prod:.2f} < "
                f"{target} {why}; books short and reports it")
    return None


def _extension_candidates(verdicts, legs, cfg):
    """Remaining positive-edge selections for the 20,000-odds reach:
    senior main-run SELECTIONs not already taken, not hard-excluded
    (full eligibility must pass), ranked by calibrated edge then
    odds. Hard legs are never resurrected by the reach."""
    taken = {v["eventId"] for v in legs}
    out = []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("eventId") in taken:
            continue
        if v.get("verdict") != "SELECTION" or v.get("early_pass_done"):
            continue
        if _gate_false(v):
            continue
        if is_nonsenior_leg(v):
            continue
        if (_num(v.get("odds")) or 0) <= 1:
            continue  # C-plus: value never fences extension
        if not eligibility(v, cfg)[0]:
            continue
        out.append(v)
    out = _clean_pool("twenty_thousand_odds", out)
    out.sort(key=lambda x: (-(_num(x.get("value_edge")) or 0.0),
                            -float(x["odds"]), x["eventId"]))
    return out


def _exact_band_take(ranked, target, cap, ceiling=None):
    """Best exact-leg combination inside an odds band, or None.

    Double Pick is exactly two legs for a combined price from
    2.00 to below 3.00. Taking the two highest-confidence legs
    first shipped 1.13 on 24 December 2026 although the admitted
    pool of nineteen held lawful pairs inside the band. An exact
    band slip therefore searches combinations from the admitted
    ranked pool. Inside the band it prefers lower total penalty,
    higher joint confidence, plainer markets and higher edge.
    Below the band it ships the closest lawful product under the
    ceiling and renames to the achieved shape. It never pads,
    never repeats a fixture because ranked is one leg per
    fixture, and never crosses the ceiling when a below-ceiling
    exact combination exists.
    """
    exact = int(cap or 0)
    if exact <= 0 or exact > 3 or len(ranked) < exact:
        return None
    pool = list(ranked[:40])
    best = None
    for combo in itertools.combinations(pool, exact):
        prod = 1.0
        for leg in combo:
            prod *= float(leg["odds"])
        if ceiling is not None and prod >= ceiling:
            continue
        joint = 1.0
        for leg in combo:
            conf = _num(leg.get("confidence"))
            if conf is None:
                conf = _num(leg.get("raw_prob")) or 0.0
            joint *= max(0.0, min(100.0, conf)) / 100.0
        in_band = prod >= target
        key = (
            0 if in_band else 1,
            # Below band, closest product first. Inside band,
            # penalty and joint confidence decide before product.
            0.0 if in_band else -prod,
            sum(penalty_pts(leg) for leg in combo),
            -joint,
            sum(market_plainness_penalty_pts(leg) for leg in combo),
            -sum(_family_edge(leg) for leg in combo),
            abs(prod - target),
            tuple(str(leg.get("eventId")) for leg in combo),
        )
        if best is None or key < best[0]:
            best = (key, list(combo), prod)
    if best is None:
        return None
    return best[1], best[2], False, None


def _build_accumulate(cat, eligible, cfg, verdicts=None):
    """Accumulate filtered-pool legs in rank_key order until the
    running product first reaches the config target; book short on
    exhaustion, never pad. The 20,000-odds slip additionally: when
    the eligible pool exhausts (or the 40 cap binds) below target it
    extends into remaining positive-edge selections (edge, then
    odds) / swaps in higher-odds remaining legs, and it must never
    hold a leg set identical to the Lottery ticket — an identical
    set swaps its lowest-odds leg for the next best distinct
    candidate, recorded in the notes."""
    build = cat["build"]
    target, cap = build["target"], build["cap"]
    ceiling = build.get("ceiling")
    pool = _filtered_pool(cat, eligible, cfg)
    ranked = _one_leg_per_fixture(RANKERS[_effective_rank_key(cat)](pool))
    exact_take = None
    if build.get("exact_legs") and int(build["exact_legs"]) == int(cap) \
            and not build.get("rollover_guard"):
        exact_take = _exact_band_take(ranked, target, cap, ceiling)
    if exact_take is not None:
        legs, prod, stopped, nxt = exact_take
    else:
        legs, prod, stopped, nxt = _accumulate_take(
            ranked, target, cap, ceiling,
            min_legs=int(build.get("min_legs") or 0))
    notes = []
    if cat.get("name") == "steady_2" and len(ranked) >= 2:
        # Double Pick promises a target of 2 from two legs.
        # Accumulating in confidence order took the shortest
        # legs first and shipped 1.13 from a pool of 19 on
        # 24 Dec 2026. Choose the pair with the best joint
        # probability that reaches the target inside the
        # ceiling. When no pair reaches it, choose the pair
        # whose product comes closest below the target, joint
        # probability breaking the tie. Never pad: the achieved
        # odds rename the slip and the shortfall names the gap.
        def _joint(leg):
            conf = _num(leg.get("confidence"))
            if conf is None:
                conf = _num(leg.get("raw_prob"))
            if conf is None:
                odds = _num(leg.get("odds")) or 0.0
                return 1.0 / odds if odds > 1.0 else 0.0
            return conf / 100.0 if conf > 1.0 else conf
        def _pair_survives_fences(leg):
            # A two-leg slip holds no halves leg and no
            # handicap leg under the existing 35 percent caps.
            # A pair breaking them is trimmed after the build
            # and refilled short, which is how the first pair
            # choice shipped 1.41 on 24 Dec 2026 replay.
            if _is_halves_leg(leg):
                return False
            if _doctrine is not None and _doctrine.is_handicap(leg):
                return False
            return "handicap" not in str(
                leg.get("market") or "").lower()
        pairs = []
        for i, a in enumerate(ranked):
            for b in ranked[i + 1:]:
                prod_pair = float(a["odds"]) * float(b["odds"])
                if ceiling is not None and prod_pair >= ceiling:
                    continue
                pairs.append((prod_pair, _joint(a) * _joint(b),
                              a, b))
        fenced_pairs = [p for p in pairs
                        if _pair_survives_fences(p[2])
                        and _pair_survives_fences(p[3])]
        if fenced_pairs:
            pairs = fenced_pairs
        reaching = [p for p in pairs if p[0] >= target]
        if reaching:
            prod, _joint_p, a, b = max(
                reaching, key=lambda p: (p[1], -p[0]))
        elif pairs:
            prod, _joint_p, a, b = max(
                pairs, key=lambda p: (p[0], p[1]))
        else:
            prod, a, b = None, None, None
        if a is not None:
            legs = [a, b]
            stopped, nxt = False, None
            notes.append(
                "Double Pick pair chosen by best joint "
                "probability reaching %.2f inside the ceiling "
                "from %d candidate leg(s); achieved %.2f"
                % (target, len(ranked), prod))
        else:
            legs, prod, stopped, nxt = _accumulate_take(
                ranked, target, cap, ceiling,
                min_legs=int(build.get("min_legs") or 0))
    else:
        legs, prod, stopped, nxt = _accumulate_take(
            ranked, target, cap, ceiling,
            min_legs=int(build.get("min_legs") or 0))
    is_20k = cat["name"] == "twenty_thousand_odds"
    if is_20k and legs and prod < target:
        if len(legs) >= cap:
            # Cap-bound: swap lowest-odds legs for remaining
            # positive-edge legs with higher odds until target.
            remaining = [v for v in ranked if v not in legs
                         ]  # C-plus ungated
            remaining.sort(key=lambda x: (-float(x["odds"]),
                                          -(_num(x.get("value_edge"))
                                            or 0.0)))
            swapped = 0
            for cand in remaining:
                if prod >= target:
                    break
                lowest = min(legs, key=lambda x: float(x["odds"]))
                if float(cand["odds"]) <= float(lowest["odds"]):
                    break
                prod = prod / float(lowest["odds"]) * float(cand["odds"])
                legs[legs.index(lowest)] = cand
                swapped += 1
            if swapped:
                notes.append(
                    "20,000 odds cap-bound reach: swapped %d lowest-odds "
                    "leg(s) for higher-odds remaining positive-edge "
                    "selection(s)" % swapped)
        else:
            ext = _extension_candidates(verdicts, legs, cfg)
            added = 0
            for cand in ext:
                if prod >= target or len(legs) >= cap:
                    break
                if ceiling is not None and prod * float(
                        cand["odds"]) >= ceiling:
                    continue  # band ceiling is exclusive
                legs.append(cand)
                prod *= float(cand["odds"])
                added += 1
            if added:
                notes.append(
                    "20,000 odds pool exhausted below target, extended "
                    "into %d remaining positive-edge selection(s) "
                    "(ranked edge, then odds)" % added)
    if is_20k and legs and prod < target:
        # Band-fit swap: accumulation/extension skipped legs that
        # would breach the ceiling and stalled below the floor;
        # swap lowest-odds legs for higher-odds remaining legs
        # that land inside the band.
        remaining = [v for v in ranked if v not in legs]
        remaining += [v for v in _extension_candidates(
            verdicts, legs, cfg) if v not in remaining]
        remaining.sort(key=lambda x: -float(x["odds"]))
        swapped = 0
        for cand in remaining:
            if prod >= target:
                break
            lowest = min(legs, key=lambda x: float(x["odds"]))
            new_prod = prod / float(lowest["odds"]) * float(cand["odds"])
            if new_prod <= prod:
                continue
            if ceiling is not None and new_prod >= ceiling:
                continue
            prod = new_prod
            legs[legs.index(lowest)] = cand
            swapped += 1
        if swapped:
            notes.append(
                "20,000 odds band-fit: swapped %d lowest-odds leg(s) "
                "for higher-odds remaining leg(s) inside the band"
                % swapped)
    if is_20k and legs:
        lottery_set = {v["eventId"] for v in ranked[:40]}
        if {v["eventId"] for v in legs} == lottery_set:
            distinct = [v for v in ranked if v not in legs]
            distinct += [v for v in _extension_candidates(
                verdicts, legs, cfg) if v not in distinct]
            distinct.sort(key=lambda x: (-(_num(x.get("value_edge"))
                                           or 0.0), -float(x["odds"])))
            if distinct:
                lowest = min(legs, key=lambda x: (
                    float(x["odds"]), _num(x.get("value_edge")) or 0.0))
                pick = None
                for cand in distinct:
                    if prod / float(lowest["odds"]) * float(
                            cand["odds"]) >= target:
                        pick = cand
                        break
                if pick is None:
                    pick = max(distinct, key=lambda x: float(x["odds"]))
                prod = prod / float(lowest["odds"]) * float(pick["odds"])
                legs[legs.index(lowest)] = pick
                notes.append(
                    "identical to Lottery ticket leg set, swapped "
                    "lowest-odds leg %s for next distinct candidate %s "
                    "to keep 20,000 odds distinct (combined odds %.2f)"
                    % (lowest["eventId"], pick["eventId"], prod))
            else:
                notes.append(
                    "identical to Lottery ticket leg set and no distinct "
                    "candidate exists, duplicate removal will empty it")
    qualified = len(pool)
    # Rank-order presentation (see Tier 1 note): band-fit swaps may
    # disturb accumulation order; the slip contract is rank order.
    legs = RANKERS[_effective_rank_key(cat)](legs)
    shortfall = _accumulate_shortfall(
        legs, prod, target, cap, qualified,
        "empty: no eligible leg in the pool",
        ceiling=ceiling, ceiling_stopped=stopped, ceiling_next=nxt)
    min_legs = int(build.get("min_legs") or 0)
    if legs and min_legs and len(legs) < min_legs:
        extra = ("leg range not met: %d of %d minimum legs; ships "
                 "short, never padded" % (len(legs), min_legs))
        shortfall = (shortfall + "; " + extra) if shortfall else extra
    return legs, qualified, shortfall, notes


def _num(value):
    """A JSON number as a float, else None (bools are never numbers)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _best_line_of(v):
    """The verdict's evaluated totals best line, validated fail-closed.

    Returns (line, None) when evaluated_families.totals.best_line is a
    well-formed line dict, else (None, reason). Well-formed means the
    market/outcome/odds/specifier/raw_prob/combined_score/market_id/
    confidence fields are present with the right types (specifier must
    be present — None is a failure; an empty string is valid only for a
    line-free market, and Over/Under always carries one; market_id must
    be non-empty, or the leg could never be booked or validated). Any
    malformed, missing, or absent totals line is ineligible, never
    guessed — which is also how fixtures from analysis batches whose
    producers do not emit best_line (batches 1-3 have no surviving
    builder) are treated. Optional numeric fields (implied_prob,
    value_edge, raw_edge) and score_breakdown are carried through only
    when well-formed."""
    fams = v.get("evaluated_families")
    if not isinstance(fams, dict):
        return None, "no evaluated_families"
    totals = fams.get("totals")
    if not isinstance(totals, dict):
        return None, "no totals family"
    line = totals.get("best_line")
    if not isinstance(line, dict):
        return None, "no totals best_line recorded"
    market = line.get("market")
    outcome = line.get("outcome")
    specifier = line.get("specifier")
    if not isinstance(market, str) or not market.strip():
        return None, "best_line market missing"
    if not isinstance(outcome, str) or not outcome.strip():
        return None, "best_line outcome missing"
    if not isinstance(specifier, str):
        return None, "best_line specifier missing (must be present)"
    market_id = line.get("market_id")
    if market_id is None or str(market_id).strip() == "":
        return None, "best_line market_id missing"
    odds = _num(line.get("odds"))
    raw_prob = _num(line.get("raw_prob"))
    combined = _num(line.get("combined_score"))
    confidence = _num(line.get("confidence"))
    if odds is None or odds <= 1.0:
        return None, "best_line odds missing or <= 1.0"
    if raw_prob is None:
        return None, "best_line raw_prob missing"
    if combined is None:
        return None, "best_line combined_score missing"
    if confidence is None:
        return None, "best_line confidence missing"
    if float(line["confidence"]) < BEST_LINE_CONFIDENCE_FLOOR:
        return None, "best_line confidence below 40% floor (F-324)"
    clean = {
        "market": market, "market_id": str(market_id),
        "specifier": specifier, "outcome": outcome,
        "odds": odds, "raw_prob": raw_prob,
        "combined_score": combined, "confidence": confidence,
    }
    for key in ("implied_prob", "value_edge", "raw_edge",
                "odds_age_hours"):
        num = _num(line.get(key))
        if num is not None:
            clean[key] = num
    if isinstance(line.get("goal_verifier"), dict):
        clean["goal_verifier"] = copy.deepcopy(line["goal_verifier"])
    sb = line.get("score_breakdown")
    if isinstance(sb, dict):
        clean["score_breakdown"] = sb
    return clean, None


def _synthetic_leg(v, line, sharp_closes=None, sharp_missing_reason=None,
                   sharp_include_raw_close=False):
    """A verdict-shaped leg for a totals best line (NE25).

    The leg is NOT the verdict's selection: its market fields come from
    the line, its numbers are the line's, and it carries markers saying
    so (sourced_from, evaluated_not_selected, h2h_check,
    story_agree_on_line). It carries a goal_verifier block only
    when the line itself was audited on this exact identity: the
    selected pick block describes a different leg and never
    rides along (Q4/Q17 fail closed without an exact audit). The
    booking driver binds on bookAs (which describes the line), the
    validator checks the leg against the recorded best_line (the R26 /
    R19 best-line exception), and the verifier's _update_slip_leg
    skips legs carrying the sourced_from marker, so a swap on the
    selected pick never rewrites the line. The source verdict's track
    flag (if any) is copied so the shadow guard keeps judging the leg
    by its fixture's track."""
    leg = {
        "eventId": v["eventId"],
        "home": v.get("home"), "away": v.get("away"),
        "league": v.get("league"), "level": v.get("level"),
        "kickoff_wat": v.get("kickoff_wat"),
        "verdict": "SELECTION",
        "market": line["market"], "market_id": line["market_id"],
        "specifier": line["specifier"], "outcome": line["outcome"],
        "odds": line["odds"], "raw_prob": line["raw_prob"],
        "combined_score": line["combined_score"],
        "confidence": line["confidence"],
        "value_edge": line.get("value_edge"),
        "score_breakdown": line.get("score_breakdown"),
        "thin_data": False,
        "early_pass_done": bool(v.get("early_pass_done")),
        "pivoted": False, "original_under_market": None,
        "bookAs": {"market_name": line["market"],
                   "specifier": line["specifier"],
                   "selection_desc": line["outcome"],
                   "market_id": line["market_id"]},
        "sourced_from": "totals_best_line",
        "evaluated_not_selected": True,
        "confidence_basis": "recorded_best_line",
        "h2h_check": "unavailable",
        "story_agree_on_line": True,
    }
    if line.get("implied_prob") is not None:
        leg["implied_prob"] = line["implied_prob"]
    if line.get("raw_edge") is not None:
        leg["raw_edge"] = line["raw_edge"]
    if line.get("goal_verifier"):
        leg["goal_verifier"] = copy.deepcopy(line["goal_verifier"])
    if line.get("odds_age_hours") is not None:
        leg["odds_age_hours"] = line["odds_age_hours"]
    if v.get("track") is not None:
        leg["track"] = v["track"]
    _bind_exact_signed_odds(leg, v)
    _leg_truth(leg, v)
    _restore_recorded_best_line_raw_prob(leg, line)
    _bind_exact_signed_odds(leg, v)
    if _parity is not None:
        _parity.stamp_parity(leg, v)
    # F5b: a synthetic totals leg gets its sharp edge + report-only
    # flag exactly like a selected leg (the line is an Over 1.5
    # totals leg, so the Pinnacle 1X2 mapping covers it). With
    # sharp_closes None the feature is inert and nothing is attached.
    # Phase 4: the gap reason / raw-close flag thread through from
    # build_slips, so a synthetic leg records the same gap as a
    # selected leg when no closes exist on disk.
    if sharp_closes is not None and _SHARP_EDGE_AVAILABLE:
        sharp_edge.attach_sharp_edges(
            [leg], sharp_closes, missing_reason=sharp_missing_reason,
            include_raw_close=sharp_include_raw_close)
    return leg


def _build_totals_best_line(cat, verdicts, cfg, regen_time=None,
                            exclude_event_ids=None, sharp_closes=None,
                            sharp_missing_reason=None,
                            sharp_include_raw_close=False):
    """NE25: build three_odds from the WHOLE day's fixtures — every
    fixture whose evaluated totals line is Over 1.5 — instead of only
    from the board's selected legs.

    The pool is every SELECTION verdict whose evaluated totals best
    line (evaluated_families.totals.best_line, emitted by the analysis
    stage) IS Over/Under Over 1.5, the fixture is not thin_data, the
    story engine's pick is that same Over 1.5 line (picks_agree on the
    line, not on the selected pick — a fixture whose story pick is a
    different market does NOT qualify even if its totals line is Over
    1.5), and the line's raw probability is >= the rule-19 floor (the
    validator's R19 requires it on every non-pivot slip leg). Main-run
    fixtures only (early-pass legs belong to Overnight); kicked-off and
    excluded fixtures are out, as in eligible_legs. The line has no
    evidence-audit verdict — the Goal Verifier audits the selected pick
    only — so the pool does NOT require the selected pick to be
    slip-eligible (Q1+Q2): that would re-impose selected-only sourcing
    through the back door. Line support is the engine's combined score
    + story agreement + not-thin, a weaker standard than a selected
    leg's Q1+Q2, and the leg says so (h2h_check unavailable: no H2H
    Over 1.5 rate exists in the archive). Qualifying lines rank by the
    LINE's combined score (desc), then raw probability — the same
    _rank_combined order — and accumulate per NE24 (first-reach the
    target, book short on exhaustion, cap 40).

    Returns (legs, qualified, shortfall, notes): qualified is the pool
    size; notes carry the exclusion counts so a thin pool is explained,
    not silent."""
    build = cat["build"]
    target, cap = build["target"], build["cap"]
    # NE31: the line's 65% raw-probability bar is gone (it was read from
    # global.low_variance.min_raw_prob). A qualifying Over 1.5 line is
    # admitted at whatever probability the data gives it.
    regen = _parse_time(regen_time)
    excluded = set(exclude_event_ids or ())
    require_agree = build.get("require_agree", True)
    exclude_thin = build.get("exclude_thin_data", True)
    pool, reasons = [], {}
    for v in verdicts:
        if v.get("eventId") in excluded:
            reasons["excluded_event_id"] = reasons.get(
                "excluded_event_id", 0) + 1
            continue
        cutoff_reason = kickoff_cutoff_reason(v, regen)
        if cutoff_reason:
            reasons[cutoff_reason] = reasons.get(cutoff_reason, 0) + 1
            continue
        if v.get("verdict") != "SELECTION":
            reasons["not_selection"] = reasons.get("not_selection", 0) + 1
            continue
        if _gate_false(v):
            # Reads verdicts directly, bypassing ranked_eligible:
            # a gate-set false still wins here.
            reasons["gate_false_slip_ineligible"] = reasons.get(
                "gate_false_slip_ineligible", 0) + 1
            continue
        if v.get("early_pass_done"):
            reasons["early_pass"] = reasons.get("early_pass", 0) + 1
            continue
        if exclude_thin and v.get("thin_data"):
            reasons["thin_data"] = reasons.get("thin_data", 0) + 1
            continue
        line, why = _best_line_of(v)
        if line is None:
            reasons[f"best_line:{why}"] = reasons.get(
                f"best_line:{why}", 0) + 1
            continue
        if not is_over_1_5(line, cfg):
            reasons["best_line_not_over_1_5"] = reasons.get(
                "best_line_not_over_1_5", 0) + 1
            continue
        # NE31: no raw-probability bar on the line (was line_raw_below_65).
        if require_agree:
            story_pick = ((v.get("goal_verifier") or {}).get("agreement")
                          or {}).get("story_pick")
            agree, _unmapped = picks_agree(line, story_pick)
            if not agree:
                reasons["story_disagrees_on_line"] = reasons.get(
                    "story_disagrees_on_line", 0) + 1
                continue
        pool.append(_synthetic_leg(v, line, sharp_closes=sharp_closes,
                                   sharp_missing_reason=sharp_missing_reason,
                                   sharp_include_raw_close=sharp_include_raw_close))
    ranked = _one_leg_per_fixture(RANKERS[_effective_rank_key(cat)](pool))
    legs, prod, stopped, nxt = _accumulate_take(
        ranked, target, cap, build.get("ceiling"))
    qualified = len(pool)
    # Rank-order presentation (see Tier 1 note): band-fit swaps may
    # disturb accumulation order; the slip contract is rank order.
    legs = RANKERS[_effective_rank_key(cat)](legs)
    shortfall = _accumulate_shortfall(
        legs, prod, target, cap, qualified,
        "empty: no evaluated Over 1.5 line in the pool",
        ceiling=build.get("ceiling"), ceiling_stopped=stopped,
        ceiling_next=nxt)
    notes = []
    if reasons:
        notes.append("three_odds pool exclusions: " + ", ".join(
            f"{k}={n}" for k, n in sorted(reasons.items())))
    if legs:
        notes.append(
            f"three_odds sourced from evaluated totals best lines "
            f"(NE25): {len(legs)} leg(s), combined odds {prod:.2f}; "
            f"line support is engine score + story agreement + "
            f"not-thin (no evidence audit on the line; H2H check "
            f"unavailable)")
    return legs, qualified, shortfall, notes


# ------------------------------------------------- Tier 1 calibrated pool
# 4 Dec 2026 (Peter-approved plan, C2/C5 decision 4 Dec 2026 ~11:28 WAT):
# the three_odds slip (Tier 1) sources from the calibrated pool — every
# main-run fixture rated by tier1_ratings.rate_fixture (Dixon-Coles
# attack x defence lambda, separate home/away ratings, time-decayed,
# shrunk to the league mean; home term +0.2/-0.2; rho correction;
# book-implied lambda as cross-check only), gated by the §2.1/§2.2
# support test and ranked c_hat-first. It replaces the 3 Dec 2026 W
# pool (_build_over25_edge_pool, retired — see below) and the NE25
# totals-best-line pool. The W pool ranked by the Over 2.5 edge and
# booked as FT Over 1.5; the calibrated pool ranks by c_hat — the
# band-discounted calibrated P(Over 1.5) — with the Over 2.5 price as
# a band gate only (Tier A < 1.50, Tier B 1.50-1.69, Tier C 1.70-2.10),
# and books as FT Over 1.5 at the live book odds.
#
# RETIRED: _build_over25_edge_pool and _synthetic_over25_leg were
# removed in this change (4 Dec 2026, C2/C5). They are NOT kept as a
# fallback: the W pool is superseded by decision, and keeping it would
# let a stale config silently rebuild the old slip. The generic
# helpers _events_by_id and ft_over_1_5_odds are retained (the
# inventory lookup is still needed by the calibrated pool's rating
# step, via tier1_ratings). _parse_over_line and the _OVER25_RE /
# _OVER15_RE patterns were removed with the W pool — totals-reason
# parsing now lives in tier1_ratings.parse_over_line, which the
# compiler reuses rather than re-implementing. The only reason regex
# kept here is the 1 Dec adapter (list-format verdicts, whose totals
# reason has no P/imp pattern).
#
# The pool, gates, ranking and accumulation mirror the §5 validation
# reference (validation/backtest.py widened_gates + rate_day and
# validation/candidates.py accumulate_cand) exactly, so the staging
# compiler reproduces the C2/C5 candidate slips on 1-4 Dec. The gates
# the reference did NOT compute — competition exclusion, relegation
# six-pointer exclusion, kickoff gate, dead-rubber line-up demotion —
# are implemented here and verified non-binding on 1-4 Dec by the
# reproduction test (compiler/test_tier1_compiler.py); a binding gate
# is a reported deviation, never a silent fix. The strict-tier clause
# (§2.2c: an unmeasured league needs Tier A + strong xG) is an
# explicit default-OFF flag — the reference does not enforce it, and
# enforcing it changes the slips (see REPORT.md, open decision #1).

_TIER1_BOOKING_BUFFER_MIN = 30  # F-324: delivered-board 30-min kickoff buffer
BEST_LINE_CONFIDENCE_FLOOR = 40.0  # F-324: same floor as selections
_OVER25_SIMPLE_RE = re.compile(r"Over 2\.5 @([\d.]+)")


def _events_by_id(events):
    """The events inventory as {eventId: event}.

    ``events`` is the loaded events.json list, a path to it, a dict
    with an "events" key, or None (no inventory supplied). Returns {}
    when no inventory is supplied. The builder never reads events.json
    itself — the caller passes the inventory in."""
    if events is None:
        return {}
    if isinstance(events, str):
        with open(events, encoding="utf-8") as f:
            events = json.load(f)
    if isinstance(events, dict):
        events = events.get("events") or []
    return {e["eventId"]: e for e in events
            if isinstance(e, dict) and e.get("eventId")}


def ft_over_1_5_odds(event):
    """The live full-time Over 1.5 price for one event (strict lookup).

    Market id "18" (Over/Under) only, outcome "Over 1.5" only — team
    totals (id 19) and half totals are not the FT total. Returns the
    odds as a float, or None when the book does not offer FT Over 1.5
    on the fixture."""
    if not isinstance(event, dict):
        return None
    for m in ((event.get("odds") or {}).get("markets") or []):
        if m.get("id") == "18" and m.get("name") == "Over/Under" \
                and "Over 1.5" in (m.get("outcomes") or {}):
            return float(m["outcomes"]["Over 1.5"])
    return None


# ------------------------------------------------------- joint-rate printing
# Shared §9.1 helper (plan §2.5 / §9.1): every slip prints the same three
# numbers, labelled. Applied to Tier 1 now; the all-slips rollout is a
# follow-on — other slips' legs do not yet carry the joint inputs, so
# their joint fields come back None and only break_even is populated,
# never invented.

_TIER1_JOINT_PCT_KEY = {"c_hat": "c_hat", "p_model": "p_model_pct",
                        "p_market": "p_market_pct"}


def _tier1_joint_value(leg, key):
    """One leg's joint-input value as a fraction (0..1).

    Mirrors validation/candidates.py joint_value. Works on rated dicts
    and on Tier 1 synthetic legs — both carry c_hat / p_model_pct /
    p_market_pct as percents. Returns None when the leg lacks the
    input, so a joint over such legs is None, never guessed."""
    if key == "c_hat":
        return (leg["c_hat"] / 100.0) if leg.get("c_hat") is not None else None
    pct_key = _TIER1_JOINT_PCT_KEY.get(key)
    if pct_key is None:
        return None
    return (leg[pct_key] / 100.0
            if leg.get(pct_key) is not None else None)


def slip_joint_rates(legs, joint_input=None):
    """The three numbers every slip prints (§2.5 / §9.1), labelled.

    legs: leg dicts with "odds" and, where the leg carries them,
    "c_hat" / "p_model_pct" / "p_market_pct" (percents). Returns:
      joint_hit_rate: product of the joint_input values over the legs
        (None when joint_input is None or any leg lacks it);
      joint_c_hat: product of c_hat over the legs (None when any leg
        lacks c_hat) — the comparison figure on a Tier 1 slip;
      market_implied_joint: product of the margin-removed implied
        probabilities (p_market_pct) over the legs (None when any leg
        lacks it);
      break_even: 1 / combined odds (None when there are no legs);
      joint_input: the input name used (None when not computed).
    Legs from different matches are treated as independent (Karlis &
    Ntzoufras 2003). Tier 1's joint input is p_model (the C2/C5
    decision) — the joint hit rate is prod(p_model), NOT prod(c_hat)."""
    out = {"joint_input": joint_input, "joint_hit_rate": None,
           "joint_c_hat": None, "market_implied_joint": None,
           "break_even": None, "implied": None, "one_in_n": None,
           "ev": None, "leg_count": len(legs or [])}
    if not legs:
        return out
    prod = 1.0
    for leg in legs:
        prod *= float(leg["odds"])
    out["break_even"] = round(1.0 / prod, 4) if prod > 0 else None
    out["implied"] = out["break_even"]
    if joint_input is not None:
        jv = [_tier1_joint_value(leg, joint_input) for leg in legs]
        if all(v is not None for v in jv):
            joint = 1.0
            for v in jv:
                joint *= v
            out["joint_hit_rate"] = round(joint, 4)
            out["one_in_n"] = round(1.0 / joint, 2) if joint else None
            out["ev"] = round(joint * prod - 1.0, 4)
    jv_ch = [_tier1_joint_value(leg, "c_hat") for leg in legs]
    if all(v is not None for v in jv_ch):
        joint_ch = 1.0
        for v in jv_ch:
            joint_ch *= v
        out["joint_c_hat"] = round(joint_ch, 4)
    jv_m = [_tier1_joint_value(leg, "p_market") for leg in legs]
    if all(v is not None for v in jv_m):
        mj = 1.0
        for v in jv_m:
            mj *= v
        out["market_implied_joint"] = round(mj, 4)
    return out


def _tier1_normalize_verdict(v):
    """Normalise a verdict's evaluated_families to the dict form
    tier1_ratings.rate_fixture expects.

    1 Dec verdicts carry a LIST (family "goals_totals"); later days
    carry a dict. Mirrors validation/backtest.py
    normalize_1dec_verdict. Returns (normalised_verdict,
    was_list_format). Thin_data / early_pass_done keys do not exist on
    1 Dec — .get() defaults them to False."""
    ef = v.get("evaluated_families")
    if isinstance(ef, list):
        d = {}
        for f in ef:
            fam = f.get("family")
            if fam == "goals_totals":
                fam = "totals"
            d[fam] = f
        nv = dict(v)
        nv["evaluated_families"] = d
        return nv, True
    return v, False


# ------------------------------------------------- competition exclusion (§2.1.5)
_COMPETITION_NAME_MARKERS = ("u19", "u20", "u21", "u23", "youth",
                             "reserve", "reserves", "friendly",
                             "friendlies")


def _tier1_competition_excluded(league_name, league_table):
    """The §2.1.5 competition exclusion for one league name.

    Two sources, either excludes: (a) the B2 league table's
    board_leagues row for this league name, when its status is
    "excluded_competition" (the table classified the 4 Dec board's
    league names; a name it covers stays excluded on any day); (b) a
    name-pattern match on youth / reserve / U21 / U23 / friendly
    markers (the fallback for league names the table does not cover).
    Women's senior leagues are NOT excluded by name alone — only the
    youth / friendly markers above exclude. Returns
    (excluded, reason)."""
    name = league_name or ""
    bl = None
    if isinstance(league_table, dict):
        board = league_table.get("board_leagues") or {}
        if isinstance(board, dict):
            bl = board.get(name)
        elif isinstance(board, list):
            # B2 table shape: board_leagues is a LIST of row dicts
            # with a "league" key (94 rows on the 4 Dec board), not a
            # dict keyed by name.
            for row in board:
                if isinstance(row, dict) and row.get("league") == name:
                    bl = row
                    break
    if isinstance(bl, dict) and bl.get("status") == "excluded_competition":
        return True, "excluded_competition:%s" % (
            bl.get("reason") or "B2 table")
    low = name.lower()
    for marker in _COMPETITION_NAME_MARKERS:
        if marker in low:
            return True, "excluded_competition:name:%s" % marker
    return False, ""


def _tier1_synthetic_leg(v, r, sharp_closes=None,
                         sharp_missing_reason=None,
                         sharp_include_raw_close=False):
    """A verdict-shaped leg for a Tier 1 calibrated-pool fixture.

    The leg is NOT the verdict's selection: it books full-time
    Over 1.5 at the LIVE book odds (ft_over15_odds from the events
    inventory, via tier1_ratings), on a fixture that passed the §2.1 /
    §2.2 support test. Markers say so
    (sourced_from="tier1_calibrated_pool", evaluated_not_selected=True,
    h2h_check="unavailable"); it carries a goal_verifier block
    only when that audit stamps this exact leg (that block
    otherwise describes the selected pick, not the line). The leg's printed
    confidence is c_hat — the band-discounted calibrated P(Over 1.5) —
    never the raw model P (raw_prob carries the undiscounted p_model
    for reference); confidence_basis says so. value_edge is the
    printed c_hat minus the implied probability and raw_edge is
    p_model minus p_market, the frozen edge definition. The Dixon-Coles
    lambdas, combined-xG band, market band, disagreement flag and
    league status ride on the leg top-level for B8 scoring. The
    booking driver binds on bookAs (which describes the line)."""
    totals = (v.get("evaluated_families") or {}).get("totals") or {}
    p_model = r.get("p_model_pct")
    p_market = r.get("p_market_pct")
    leg = {
        "eventId": r["eventId"],
        "home": r.get("home"), "away": r.get("away"),
        "league": r.get("league"), "country": r.get("country"),
        "level": v.get("level"),
        "kickoff_wat": v.get("kickoff_wat"),
        "verdict": "SELECTION",
        "market": "Over/Under", "market_id": "18",
        # F-254 (10 Dec 2026): the synthetic leg IS a totals leg
        # (full-time Over 1.5, market 18, specifier total=1.5), so it
        # carries market_family "totals" — without it the grader fell
        # through to not_gradeable, the 3-odds slip stayed "pending"
        # on the 9 Dec board although every result was known, and the
        # same legs copied into 1000 odds stayed unsettled there.
        "market_family": "totals",
        "specifier": "total=1.5", "outcome": "Over 1.5",
        "odds": r.get("ft_over15_odds"),
        "raw_prob": p_model,
        "combined_score": totals.get("combined_score"),
        "confidence": r.get("c_hat"),
        "confidence_basis": "calibrated_p_over15",
        "implied_prob": p_market,
        # Frozen edge definition: value edge is the calibrated
        # confidence minus the implied probability, and raw
        # edge is the raw probability minus the implied
        # probability. The implied probability here is the
        # de-vigged market figure, never one hundred divided
        # by the odds.
        "value_edge": (round(r["c_hat"] - p_market, 2)
                       if r.get("c_hat") is not None
                       and isinstance(p_market, (int, float))
                       and not isinstance(p_market, bool) else None),
        "score_breakdown": {
            "c_hat": r.get("c_hat"),
            "p_model_pct": p_model,
            "p_market_pct": p_market,
            "band_gap": r.get("band_gap"),
            "band_label": r.get("band_label"),
            "lam_h": r.get("lam_h"), "lam_a": r.get("lam_a"),
            "lam_book": r.get("lam_book"),
            "combined_xg": r.get("combined_xg"),
            "xg_band": r.get("xg_band"),
            "xg_source": r.get("xg_source"),
            "market_band": r.get("market_band"),
            "band_unknown": bool(r.get("band_unknown")
                                 or r.get("over25_odds") is None),
            "market_band_label": (r.get("market_band_label")
                                  or ("band unknown"
                                      if r.get("over25_odds") is None
                                      else r.get("market_band"))),
            "over25_odds": r.get("over25_odds"),
            "over25_odds_source": r.get("over25_odds_source"),
            "attack_home": r.get("attack_home"),
            "attack_home_source": r.get("attack_home_source"),
            "attack_away": r.get("attack_away"),
            "attack_away_source": r.get("attack_away_source"),
            "defence_home_source": r.get("defence_home_source"),
            "defence_away_source": r.get("defence_away_source"),
            "tier1_labels": list(r.get("tier1_labels") or []),
            "tier1_penalty_pts": r.get("tier1_penalty_pts") or 0.0,
            "disagree": r.get("disagree"),
            "disagree_pts": r.get("disagree_pts"),
            "shape_pass": r.get("shape_pass"),
            "league_status": r.get("league_status"),
            "league_over15_prior": r.get("league_over15_prior"),
            "value_edge_basis": "c_hat - implied_prob (percent points)",
        },
        "c_hat": r.get("c_hat"),
        "p_model_pct": p_model,
        "p_market_pct": p_market,
        "lam_h": r.get("lam_h"), "lam_a": r.get("lam_a"),
        "combined_xg": r.get("combined_xg"),
        "xg_band": r.get("xg_band"),
        "market_band": r.get("market_band"),
        "band_unknown": bool(r.get("band_unknown")
                                 or r.get("over25_odds") is None),
        "market_band_label": (r.get("market_band_label")
                                  or ("band unknown"
                                      if r.get("over25_odds") is None
                                      else r.get("market_band"))),
        "over25_odds": r.get("over25_odds"),
        "over25_odds_source": r.get("over25_odds_source"),
        "attack_home": r.get("attack_home"),
        "attack_home_source": r.get("attack_home_source"),
        "attack_away": r.get("attack_away"),
        "attack_away_source": r.get("attack_away_source"),
        "defence_home_source": r.get("defence_home_source"),
        "defence_away_source": r.get("defence_away_source"),
        "tier1_labels": list(r.get("tier1_labels") or []),
        "tier1_penalty_pts": r.get("tier1_penalty_pts") or 0.0,
        "disagree": r.get("disagree"),
        "shape_pass": r.get("shape_pass"),
        "league_status": r.get("league_status"),
        "thin_data": False,
        "early_pass_done": bool(v.get("early_pass_done")),
        "pivoted": False, "original_under_market": None,
        "bookAs": {"market_name": "Over/Under",
                   "specifier": "total=1.5",
                   "selection_desc": "Over 1.5",
                   "market_id": "18"},
        "sourced_from": "tier1_calibrated_pool",
        "evaluated_not_selected": True,
        "h2h_check": "unavailable",
        # F-348: carry the board label state on the leg so scoring
        # can separate labelled from clean without re-joining
        # verdicts. Gate-labelled fixtures never reach this leg
        # (excluded in _tier1_rate_board), so this is [] / True on
        # every shipped Tier 1 leg; anything else is a defect the
        # scorer can see, not silently absorb.
        "gate_labels": [],
        "board_slip_eligible": v.get("slip_eligible"),
    }
    leg["raw_edge"] = (
        round(p_model - p_market, 2)
        if isinstance(p_model, (int, float))
        and not isinstance(p_model, bool)
        and isinstance(p_market, (int, float))
        and not isinstance(p_market, bool) else None)
    # Claimed raw edge is the same model claim, p_model minus
    # p_market, stamped for coherence, haircut and quarantine.
    leg["claimed_raw_edge_pts"] = (
        round(p_model - p_market, 1)
        if isinstance(p_model, (int, float))
        and not isinstance(p_model, bool)
        and isinstance(p_market, (int, float))
        and not isinstance(p_market, bool) else None)
    _bind_exact_signed_odds(leg, v)
    _leg_truth(leg, v, normalise=False)
    _bind_exact_signed_odds(leg, v)
    if not leg.get("goal_verifier"):
        # The totals best line may carry its own exact-leg audit
        # (the verdict block audits the selected pick, a
        # different leg). Carry the line audit only when its
        # stamp matches this leg exactly (Q4/Q17 fail closed).
        line = totals.get("best_line") or {}
        gv = line.get("goal_verifier") or {}
        audit = gv.get("evidence_audit") or {}
        stamp = (str(audit.get("audited_market") or "").strip(),
                 str(audit.get("audited_specifier") or "").strip(),
                 str(audit.get("audited_outcome") or "").strip())
        identity = (leg["market"], leg["specifier"], leg["outcome"])
        if audit and stamp == identity and \
                _num(audit.get("audited_odds")) is not None and \
                _num(audit.get("audited_odds")) == _num(leg.get("odds")):
            leg["goal_verifier"] = copy.deepcopy(gv)
            if leg.get("odds_age_hours") is None and \
                    line.get("odds_age_hours") is not None:
                leg["odds_age_hours"] = line["odds_age_hours"]
    if _parity is not None:
        _parity.stamp_parity(leg, v)
    if not leg.get("goal_verifier") and \
            (leg.get("parity") or {}).get("ok"):
        # Exact-leg audit producer, as in _family_synthetic_leg:
        # stamp the deterministic parity record bound to this
        # Over 1.5 leg. A parity failure stamps nothing.
        leg["goal_verifier"] = {"evidence_audit": {
            "verdict": leg.get("evidence_verdict"),
            "audited_market": leg["market"],
            "audited_specifier": leg["specifier"],
            "audited_outcome": leg["outcome"],
            "audited_odds": leg.get("odds"),
            "basis": "parity_exact_leg",
            "evidence": (
                "Parity exact-leg audit: direction agrees, "
                "evidence %s, estimated chance %s percent, "
                "cautious value margin %s"
                % (leg.get("evidence_verdict"), leg.get("c_hat"),
                   leg.get("lb_ev"))),
        }}
    if v.get("track") is not None:
        leg["track"] = v["track"]
    # F5b: a Tier 1 synthetic leg is an Over 1.5 totals leg, so the
    # Pinnacle 1X2 mapping covers it -- same attach as every other
    # leg (sharp_closes None keeps the feature inert). Phase 4: the
    # gap reason / raw-close flag thread through from build_slips.
    if sharp_closes is not None and _SHARP_EDGE_AVAILABLE:
        sharp_edge.attach_sharp_edges(
            [leg], sharp_closes, missing_reason=sharp_missing_reason,
            include_raw_close=sharp_include_raw_close)
    return leg


def _tier1_parity_admitted(ranked, verdict_by_id, cat_name):
    """Pool legs whose synthetic Over 1.5 leg can actually ship.

    The parity gate judges non-verdict legs at record time, after
    the optimizer has chosen. On 23 Dec 2026 it removed one leg
    from a 4 leg 3.03 slip, leaving 2.33, and the rollover guard
    emptied both three odds slips although clean legs remained.
    Judging the same synthetic leg here, before any accumulation
    or optimization, means selection only ever searches shippable
    legs. Returns (admitted, {eventId: [reason, ...]}).
    """
    if _parity is None:
        return list(ranked or []), {}
    admitted, excluded = [], {}
    for r in ranked or []:
        eid = str(r.get("eventId") or "")
        verdict = (verdict_by_id or {}).get(eid) or \
            (verdict_by_id or {}).get(r.get("eventId"))
        if not isinstance(verdict, dict):
            excluded[eid] = ["verdict_absent"]
            continue
        leg = _tier1_synthetic_leg(verdict, r)
        reasons = list((leg.get("parity") or {}).get("reasons")
                       or [])
        if not _parity.shippable_proof_ok(leg):
            reasons.append("proof_missing")
        if not _parity.verdict_r25_ok(verdict):
            reasons.append("verdict_r25")
        _parity.ensure_lb_fields(leg)
        if not _parity.slip_admission_ok(cat_name, leg):
            reasons.extend(_parity.admission_reasons(cat_name, leg)
                           or ["slip_admission"])
        # The slip contract judges the same synthetic leg after
        # selection. On 24 Dec 2026 it excluded the Karbalaa leg
        # for audit_unverifiable after the optimizer chose it,
        # dropping 3 odds from 3.03 to 2.09 and emptying the
        # slip while admitted legs remained. Judge contract
        # here too, so selection only searches shippable legs.
        if _contract is not None:
            contract_reason = _contract.leg_contract_reason(
                cat_name, leg)
            # Audit fences are the contract reasons selection
            # cannot see in the pool labels alone. Kickoff, thin
            # and direction already gate the pool, and stamp
            # completeness is judged at record time. The release
            # gate joins every violation with commas, so an audit
            # fence can sit second or later in the string. Match
            # any joined part, never only the first. The one
            # part that never fences is audit_unverifiable: it
            # is a printed label with a ranking penalty, and on
            # 25 Dec 2026 it alone excluded the fifth qualified
            # leg and emptied both three odds slips (lane 197).
            # A hard audit part beside it still excludes here,
            # with the hard reason named in the joined string.
            if contract_reason and contract_reason.startswith(
                    "release_gate:") and any(
                        part.strip().startswith("audit_")
                        and part.strip() != "audit_unverifiable"
                        for part in contract_reason.removeprefix(
                            "release_gate:").split(",")):
                reasons.append("slip_contract:%s" % contract_reason)
        if reasons:
            excluded[eid] = sorted(set(reasons))
        else:
            admitted.append(r)
    return admitted, excluded


def _tier1_gates(r, build, thin, early, stakes_label, league_table,
                 enforce_strict_tier=False):
    """The Tier 1 pool gates on one rated fixture (plan §2.1 + §2.2,
    C2/C5 decision). r is a tier1_ratings.rate_fixture dict. Returns
    (passes, reason). The order mirrors the §5 reference gates
    (backtest.widened_gates) with the specified gates added after
    them, so a reference-gate failure keeps the reference reason:
    thin_data, early_pass, band (C admitted only to band_cap when
    admit_band_c, else all C out), xg_reject (a league base rate
    below the floor penalty-ranks with a printed label, lane 211,
    and never fences; a missing Over 2.5 price likewise labels
    and penalty-ranks with band unknown printed, decision A2
    25 Dec 2026, and never fences alone),
    shape_fail, over15_unpriced (FT Over 1.5 unpriced in the
    inventory — plan §2.1.3 priced-inventory gate; a leg with no live
    Over 1.5 price cannot be booked, so it never reaches the pool) —
    then competition exclusion, six-pointer exclusion,
    dead-rubber line-up demotion, and the strict-tier clause.

    The dead-rubber line-up check DEMOTES, it does not exclude (B5:
    an unavailable line-up check does not exclude the leg — it ranks
    below all line-up-confirmed legs). The demotion is recorded on the
    rated dict (r["dead_rubber_demoted"]) and applied by the caller
    when it partitions the ranked pool; a dead rubber WITH confirmed
    line-ups is not demoted. stakes_label None (no stakes labels
    supplied) fails open: unknown labels never exclude.

    The strict-tier clause (§2.2c: an unmeasured league needs Tier A +
    strong xG) is default-OFF — the §5 reference does not enforce it,
    and enforcing it changes the slips (open decision #1, REPORT.md).
    It is a gate, not a demotion, when switched on."""
    if thin:
        return False, "thin_data"
    if early:
        return False, "early_pass"
    admit_c = build.get("admit_band_c", True)
    # Peter authorised discarding the Tier 1 cap of 2.10 on
    # 24 Dec 2026. A band C fixture at any Over 2.5 price is
    # admitted and ranked. The Over 1.5 pool definition, the
    # three to below four combined band and the five leg cap
    # are unchanged. A stale band_cap key in an old config is
    # read by nobody and fences nothing.
    if r.get("over25_odds") is None:
        # Decision A2, 25 Dec 2026: no Over 2.5 price in the
        # odds packet and none in the labelled reason-text
        # fallback labels and penalty-ranks the Over 1.5 leg
        # and prints band unknown. The missing price in the
        # different Over 2.5 market never fences the leg out
        # alone, the same label shape as a league below the
        # floor. Green-flag evidence, thin data, shape and a
        # priced Over 1.5 leg still gate exactly as before.
        r["band_unknown"] = True
        r["market_band_label"] = "band unknown"
        if not r.get("over25_unpriced_label"):
            r["over25_unpriced_label"] = True
            r["tier1_penalty_pts"] = (
                r.get("tier1_penalty_pts") or 0.0) + 25.0
        labels = r.get("tier1_labels")
        if isinstance(labels, list) and \
                "over25_unpriced_band_unknown" not in labels:
            labels.append("over25_unpriced_band_unknown")
    else:
        if r.get("over25_unpriced_label"):
            # A price arrived after an unpriced pass: the band
            # is known again, so the label and its penalty clear
            # instead of ranking a priced leg as unknown
            # (lane 361).
            r["over25_unpriced_label"] = False
            r["band_unknown"] = False
            r["market_band_label"] = r.get("market_band")
            r["tier1_penalty_pts"] = max(
                0.0, (r.get("tier1_penalty_pts") or 0.0) - 25.0)
            labels = r.get("tier1_labels")
            if isinstance(labels, list):
                r["tier1_labels"] = [
                    label for label in labels
                    if label != "over25_unpriced_band_unknown"]
        else:
            r.setdefault("band_unknown", False)
            r.setdefault("market_band_label", r.get("market_band"))
    if r["market_band"] == "C" and not admit_c:
        return False, "market_band_C"
    if r["xg_band"] == "reject":
        return False, "xg_reject"
    if r["league_status"] == "excluded_below_floor":
        # Lane 211, 25 Dec 2026: a league base rate below the
        # 70 percent floor penalty-ranks the leg and prints as a
        # label. It never fences. Named Tier A and Tier B leagues
        # are slip-builder priority only, every other league is
        # neutral, and no league is demoted or excluded without
        # goal-rich research and Peter approval. The fence
        # excluded every Algeria Ligue 2 fixture today, including
        # two green-evidence legs that complete the 3.00 band,
        # and emptied 3 odds and the Free Trial code with it.
        # rule-map: D31 effect=label
        if not r.get("league_below_floor_label"):
            r["league_below_floor_label"] = True
            r["tier1_penalty_pts"] = (
                r.get("tier1_penalty_pts") or 0.0) + 25.0
        # The printed label re-adds if a caller rebuilds the
        # label list; the penalty charges once (lane 361).
        labels = r.get("tier1_labels")
        if isinstance(labels, list) and \
                "league_below_floor" not in labels:
            labels.append("league_below_floor")
    if not r["shape_pass"]:
        return False, "shape_fail"
    if r.get("ft_over15_odds") is None:
        return False, "over15_unpriced"
    comp_excl, comp_why = _tier1_competition_excluded(
        r.get("league"), league_table)
    if comp_excl:
        return False, comp_why
    label = (stakes_label or {}).get("label")
    if label == "six-pointer":
        return False, "six_pointer"
    if label == "dead-rubber":
        lineup = (stakes_label or {}).get("lineup_check") or {}
        if lineup.get("status") != "confirmed":
            r["dead_rubber_demoted"] = True
    if enforce_strict_tier and \
            r.get("league_status") == "no_rate_strict_tier":
        # "no_rate_strict_tier" IS the unmeasured status: league_lookup
        # returns it when no division code and no board-league row carry
        # a sourced multi-season rate (the B2 table has no "unmeasured"
        # status string — an earlier draft compared against that literal
        # and never fired; fixed 4 Dec 2026, see REPORT.md).
        if not (r["market_band"] == "A" and r["xg_band"] == "strong"):
            return False, "strict_tier_unmeasured"
    return True, "pass"


def _tier1_rank_pool(pool):
    """Rank a gate-passing pool: label penalty tier first, then
    c_hat-first via tier1_ratings.rank_pool inside the tier,
    with the dead-rubber demotion partition (demoted legs — dead
    rubbers without confirmed line-ups — below all other legs,
    preserving rank_pool order within each group). No-op when no leg
    is demoted. Shared by _tier1_rate_board and by callers that
    re-filter an already-rated board (variants, tests)."""
    ranked = _TIER1_RATINGS.rank_pool(
        [r for r in pool if r.get("c_hat") is not None])
    # Labels penalty-rank inside the pool (24 Dec 2026): clean
    # legs first, then labelled legs by penalty points, keeping
    # rank_pool order inside each tier. Dead-rubber demotion
    # stays last overall, as before. The optimizer still searches
    # the whole pool by joint chance, so a labelled leg can
    # complete the band when no clean combination reaches it;
    # it never outranks a clean leg for a pool place.
    ranked = sorted(
        ranked,
        key=lambda r: (bool(r.get("dead_rubber_demoted")),
                       r.get("tier1_penalty_pts") or 0.0))
    return ranked


def _tier1_rate_board(verdicts, events, enrichment, league_table,
                      stakes_labels, build, regen_time=None,
                      exclude_event_ids=None, enforce_strict_tier=False):
    """Rate every verdict for Tier 1 and apply the pool gates.

    verdicts: the day's verdict dicts (any format — 1 Dec list-format
    verdicts are normalised here). events: the events inventory
    (list, path, dict, or None). enrichment: the enrichment dict
    keyed by eventId (a path to it, a dict, or None). league_table:
    the B2 table dict (a path to it, a dict, or None — None tries the
    default path beside this module, then falls back to the global
    prior / league mean inside tier1_ratings). stakes_labels: the
    {eventId: label-dict} from tier1_stakes.label_board, or None (all
    labels unknown — the stakes gates fail open, recorded in notes).
    build: the category build config (band_cap, admit_band_c).
    regen_time: the regen time for the kickoff gate (None disables
    it — the reproduction test passes None, mirroring the §5
    reference, which computed no kickoff gate).

    Returns (rated, ranked_pool, reasons, notes, verdict_by_id):
    rated is every fixture rate_fixture returned (with kickoff_wat /
    thin_data / early_pass_done attached); ranked_pool is the
    gate-passing pool in rank order (c_hat-first via
    tier1_ratings.rank_pool, dead-rubber-demoted legs last);
    reasons counts every exclusion by reason; verdict_by_id maps
    eventId to the NORMALISED verdict (for the synthetic leg)."""
    notes = []
    reasons = {}
    if _TIER1_RATINGS is None:
        notes.append("tier1 modules unavailable: tier1_ratings.py / "
                     "tier1_stakes.py not importable beside "
                     "slip_builder.py; Tier 1 builds empty")
        return [], [], {"tier1_modules_unavailable": 1}, notes, {}
    if isinstance(enrichment, str):
        with open(enrichment, encoding="utf-8") as f:
            enrichment = json.load(f)
    if not isinstance(enrichment, dict):
        enrichment = {}
    if isinstance(league_table, str):
        with open(league_table, encoding="utf-8") as f:
            league_table = json.load(f)
    elif league_table is None:
        if os.path.exists(DEFAULT_LEAGUE_TABLE_PATH):
            with open(DEFAULT_LEAGUE_TABLE_PATH,
                      encoding="utf-8") as f:
                league_table = json.load(f)
            notes.append("league table loaded from the default path "
                         "beside slip_builder.py")
        else:
            league_table = None
            notes.append("no league table supplied and no default at "
                         "league_base_rates.json beside slip_builder.py "
                         "so league priors fall back to the global prior "
                         "/ league mean inside tier1_ratings")
    if stakes_labels is None:
        notes.append("no stakes labels supplied, so six-pointer / "
                     "dead-rubber gates fail open (every label unknown)")
    regen = _parse_time(regen_time)
    buffer_until = None
    if regen is not None:
        buffer_until = regen + timedelta(
            minutes=_TIER1_BOOKING_BUFFER_MIN)
    inventory = _events_by_id(events)
    excluded = set(exclude_event_ids or ())
    rated, ranked, verdict_by_id = [], [], {}
    for v in verdicts:
        eid = v.get("eventId")
        if is_simulated_fixture(v):
            reasons["srl_simulated"] = reasons.get(
                "srl_simulated", 0) + 1
            continue
        if eid in excluded:
            reasons["excluded_event_id"] = reasons.get(
                "excluded_event_id", 0) + 1
            continue
        # F-324: Tier 1 never resurrects a NO_BET/longshot_watch
        # fixture (Academico shipped on 3 odds while board said No bet).
        if v.get("verdict") != "SELECTION":
            why = ("longshot_watch" if "longshot_watch" in
                   str(v.get("no_bet_reason") or "") else "no_bet_verdict")
            reasons[why] = reasons.get(why, 0) + 1
            continue
        # F-348 consolidation (12 Dec 2026): gate-labelled selections
        # are board-only on EVERY slip, Tier 1 included. The Tier 1
        # calibrated-pool gates are additional to slip eligibility,
        # never an alternative route around it — before this check
        # 4 of the 5 three_odds legs on the 12 Dec board were
        # gate-labelled fixtures no other slip would admit. Model-
        # disagreement labels (KEEP_LABELLED etc.) are not gate
        # labels and stay eligible here as elsewhere.
        if False:  # C-plus: labels penalty-rank Tier1, never fence
            why = "gate_labelled_board_only"
            reasons[why] = reasons.get(why, 0) + 1
            continue
        if _gate_false(v):
            # Labels rank, but a gate-set slip_eligible false wins:
            # Tier 1 reads verdicts directly, bypassing
            # ranked_eligible, and must not re-admit the leg.
            reasons["gate_false_slip_ineligible"] = reasons.get(
                "gate_false_slip_ineligible", 0) + 1
            continue
        if build.get("rollover_guard") and \
                audit_verdict(v) == "NOT_SUPPORTED":
            # Rollover guard, narrowed 24 Dec 2026 to what Peter
            # approved on 20 Dec: NOT_SUPPORTED blocked, thin
            # blocked (the thin gate below), no padded filler
            # (band and Over 1.5 definition in the final fence).
            # Story-weak disagreement, M1 and a weakly supported
            # or unverifiable audit are labels: they penalty-rank
            # inside the pool and print in the notes, they do not
            # fence. The old fence kept 21 to 23 fixtures out on
            # 24 Dec and emptied 3 odds although lawful legs
            # existed inside the 2.10 cap.
            reasons["audit_blocked"] = reasons.get(
                "audit_blocked", 0) + 1
            continue
        nv, was_list = _tier1_normalize_verdict(v)
        verdict_by_id[eid] = nv
        ev = inventory.get(eid)
        if ev is None:
            reasons["no_event_packet"] = reasons.get(
                "no_event_packet", 0) + 1
            continue
        if buffer_until is not None and kickoff_dt(nv) <= buffer_until:
            reasons["kicked_off"] = reasons.get("kicked_off", 0) + 1
            continue
        r = _TIER1_RATINGS.rate_fixture(
            ev, nv, enrichment.get(eid), league_table)
        r["kickoff_wat"] = nv.get("kickoff_wat")
        r["tier1_labels"] = tier1_labels(v)
        r["tier1_penalty_pts"] = 25.0 * len(r["tier1_labels"])
        r["thin_data"] = bool(nv.get("thin_data"))
        r["early_pass_done"] = bool(nv.get("early_pass_done"))
        if was_list:
            # 1 Dec: the totals reason has no P/imp pattern, so the
            # module's parser cannot set the market band — take it
            # from the analysis-time Over 2.5 price in the reason
            # (backtest.OVER25_RE_1DEC), labelled by source.
            reason = ((nv.get("evaluated_families") or {}).get("totals")
                      or {}).get("reason") or ""
            m = _OVER25_SIMPLE_RE.search(reason)
            if m and r.get("over25_odds") is None:
                # Packet price wins when present (24 Dec 2026);
                # the 1 Dec reason price is a labelled fallback
                # for an unpriced packet only.
                o25 = float(m.group(1))
                r["over25_odds"] = o25
                r["over25_odds_source"] = "reason_over25_1dec"
                r["market_band"] = ("A" if o25 < 1.50 else
                                    "B" if o25 < 1.70 else "C")
                r["band_source"] = "reason_over25_1dec"
        rated.append(r)
        ok, why = _tier1_gates(
            r, build, r["thin_data"], r["early_pass_done"],
            (stakes_labels or {}).get(eid), league_table,
            enforce_strict_tier=enforce_strict_tier)
        if not ok:
            reasons[why] = reasons.get(why, 0) + 1
            continue
        # D-17: Tier 1 is a senior slip — a non-senior fixture never
        # enters the three_odds pool, even when the competition
        # exclusion above lets it through (it does not exclude women's
        # club fixtures by name, and it cannot apply the OD2 Data>=40
        # rule for women's senior internationals). The reason is
        # counted in `reasons` and printed in the notes, like every
        # other exclusion.
        ok, _cls, _why = senior_eligible(nv)
        if not ok:
            why = "nonsenior_routing:%s" % _cls
            reasons[why] = reasons.get(why, 0) + 1
            continue
        ranked.append(r)
    ranked = _tier1_rank_pool(ranked)
    n_no_c_hat = sum(1 for r in rated if r.get("c_hat") is None)
    if n_no_c_hat:
        reasons["no_c_hat"] = n_no_c_hat
    if any(r.get("dead_rubber_demoted") for r in ranked):
        n_dem = sum(1 for r in ranked if r.get("dead_rubber_demoted"))
        notes.append("dead-rubber demotion: %d leg(s) without confirmed "
                     "line-ups ranked below all other legs" % n_dem)
    labelled = [r for r in ranked if r.get("tier1_labels")]
    if labelled:
        notes.append(
            "Tier 1 labels rank, never fence: %d pool leg(s) carry "
            "labels and are penalty-ranked inside the pool (%s); "
            "NOT_SUPPORTED, thin data and padded filler still "
            "block" % (
                len(labelled),
                "; ".join("%s %s penalty %.0f" % (
                    r.get("eventId"),
                    "+".join(r["tier1_labels"]),
                    r.get("tier1_penalty_pts") or 0.0)
                    for r in labelled)))
    if rated and all(r.get("xg_source") == "league_prior"
                     for r in rated):
        notes.append(
            "Tier 1 combined expected goals was the league prior "
            "for every rated fixture (%d fixture(s), prior %.2f); "
            "no team expected-goals or goals total was measured, "
            "so that number is a prior, not a measurement. "
            "Attack and defence ratings still read enrichment "
            "goals scored and conceded per match where present, "
            "with the source stamped per leg" % (
                len(rated), rated[0].get("combined_xg") or 0.0))
    if reasons:
        notes.append("three_odds calibrated-pool exclusions: " + ", ".join(
            f"{k}={n}" for k, n in sorted(reasons.items())))
    return rated, ranked, reasons, notes, verdict_by_id


def _tier1_accumulate(ranked, build):
    """The Tier 1 accumulation (plan §2.4, C2/C5 decision) — a faithful
    port of validation/candidates.py accumulate_cand, with parameters
    from the category build config. ranked: rank_pool-ordered rated
    dicts (ft_over15_odds is the booked price). 4 legs preferred
    (stop at 4 once the product reaches the acceptable-landing floor:
    min(2.80, target) — 2.80 for a 3.00 target, the target itself when
    the target is lower, C4/C5); a 5th leg only to reach the target
    and only if it passes the quality gate (fifth_key >= fifth_min);
    never 6. Ceiling: if the next leg would push the product above
    the ceiling, try later legs for one that fits (a leg landing
    exactly on the ceiling IS taken — the reference uses >, not >=).
    Book iff legs >= 3 AND product >= product_floor AND the joint
    (product of the joint_input values) >= joint_floor. Returns a
    dict: legs (rated dicts), product, book, joint, joint_c_hat,
    market_joint, break_even, failed_tests (the book-test failures,
    empty when the slip books), notes (accumulation decisions worth
    recording, e.g. a 5th-leg stop).

    5th-leg prefix rule (review critical #3, 4 Dec 2026): a 5th leg
    is taken only if the current prefix fails the book test, or the
    joint after taking it stays >= joint_floor — otherwise the
    accumulation stops at the prefix and the decision is recorded in
    the returned "notes". The plan (§2.4) says a 5th leg "may" be
    taken, so stopping is inside the recipe's latitude; the 5th-leg
    quality gate (fifth_key >= fifth_min) still applies. cap comes
    from build["cap"] — the loop bound is the config cap, never a
    hardcoded leg count. When no legs accumulate, product is None,
    not 1.0 — the multiplicative identity is not a real product."""
    target = build["target"]
    ceiling = build.get("ceiling")
    joint_key = build.get("joint_input", "p_model")
    joint_floor = build.get("joint_floor", 0.25)
    product_floor = build.get("product_floor", 2.00)
    stop4_floor = target  # band floor (Peter 11 Dec: aim into [3,4))
    fifth_key = build.get("fifth_key", "p_model_pct")
    fifth_min = build.get("fifth_min", 70.0)
    cap = build["cap"]
    no_band = bool(build.get("no_band_stop"))  # Goal Rush (Peter 13 Dec)
    if no_band:
        # Goal Rush fills past the 3-odds band to its cap / pool:
        # no band ceiling and no 5th-leg quality gate (both are
        # 3-odds band rules; applied here they capped Goal Rush
        # at 4 legs under 4 odds on 16 Dec despite cap 50).
        ceiling = None
    legs, prod = [], 1.0
    acc_notes = []
    i = 0
    while i < len(ranked) and len(legs) < cap:
        if not no_band and len(legs) >= 4 and prod >= stop4_floor:
            break
        cand = ranked[i]
        i += 1
        odds = cand.get("ft_over15_odds")
        if not odds:
            continue
        if not no_band and len(legs) == 4 and (
                cand.get(fifth_key) or 0) < fifth_min:
            continue  # 5th leg needs the quality gate
        if ceiling is not None and prod * odds >= ceiling:
            # try later legs for one that fits under the ceiling
            fitted = None
            for j in range(i, len(ranked)):
                o2 = ranked[j].get("ft_over15_odds")
                if o2 and prod * o2 < ceiling and (
                        len(legs) < 4
                        or (ranked[j].get(fifth_key) or 0) >= fifth_min):
                    fitted, i = ranked[j], j + 1
                    break
            if fitted is None:
                break
            cand, odds = fitted, fitted["ft_over15_odds"]
        if not no_band and len(legs) == 4:
            # 5th-leg prefix check (review critical #3, 4 Dec 2026):
            # take the 5th leg only if the 4-leg prefix fails the
            # book test, or the joint after taking it stays >= the
            # joint floor. Otherwise stop at the prefix — the 5th
            # leg multiplies the joint ~0.78-0.81x and can un-book
            # a bookable slip (2 Dec C5: prefix 2.17 / 32.0%
            # booked, the 5th leg dropped the joint to 24.58%).
            prefix_joint = None
            _pj = [_tier1_joint_value(lg, joint_key) for lg in legs]
            if all(v is not None for v in _pj):
                prefix_joint = 1.0
                for v in _pj:
                    prefix_joint *= v
            prefix_passes = (len(legs) >= 3 and prod >= product_floor
                             and prefix_joint is not None
                             and prefix_joint >= joint_floor)
            cand_joint = _tier1_joint_value(cand, joint_key)
            joint_after = (None if prefix_joint is None
                           or cand_joint is None
                           else prefix_joint * cand_joint)
            if prefix_passes and joint_after is not None \
                    and joint_after < joint_floor:
                acc_notes.append(
                    "stopped at %d legs: 5th leg %s would drop joint "
                    "prod(%s) from %.1f%% to %.1f%%, below the %.0f%% "
                    "floor (prefix %d legs @%.2f)"
                    % (len(legs), cand.get("eventId"), joint_key,
                       prefix_joint * 100.0, joint_after * 100.0,
                       joint_floor * 100.0, len(legs), prod))
                break
        legs.append(cand)
        prod *= odds
        if not no_band and prod >= target and len(legs) >= 3:
            break
    if legs and prod < target and not no_band:
        # Band-fit swap (Peter 11 Dec, leading-digit band [3,4)):
        # safest-first accumulation can stall below the floor at
        # the cap; swap lowest-odds legs for higher-odds supported
        # legs from the ranked pool that land inside the band.
        unused = [c for c in ranked if c not in legs
                  and c.get("ft_over15_odds")]
        unused.sort(key=lambda c: -float(c["ft_over15_odds"]))
        for cand in unused:
            if prod >= target:
                break
            if len(legs) >= 5 and (cand.get(fifth_key) or 0) < fifth_min:
                continue
            lowest = min(legs, key=lambda c: float(c["ft_over15_odds"]))
            new_prod = (prod / float(lowest["ft_over15_odds"])
                        * float(cand["ft_over15_odds"]))
            if new_prod <= prod:
                continue
            if ceiling is not None and new_prod >= ceiling:
                continue
            legs[legs.index(lowest)] = cand
            prod = new_prod
            acc_notes.append(
                "band-fit swap: %s @%.2f in for %s @%.2f to reach "
                "the [%.2f,%.2f) band (product %.2f)"
                % (cand.get("eventId"), float(cand["ft_over15_odds"]),
                   lowest.get("eventId"),
                   float(lowest["ft_over15_odds"]),
                   target, ceiling or 0.0, prod))
    if not legs:
        return {"legs": [], "product": None, "book": False,
                "joint": None, "joint_c_hat": None,
                "market_joint": None, "break_even": None,
                "failed_tests": ["no legs accumulated"],
                "notes": acc_notes}
    jv = [_tier1_joint_value(leg, joint_key) for leg in legs]
    joint = None
    if all(v is not None for v in jv):
        joint = 1.0
        for v in jv:
            joint *= v
    jv_ch = [_tier1_joint_value(leg, "c_hat") for leg in legs]
    joint_ch = None
    if all(v is not None for v in jv_ch):
        joint_ch = 1.0
        for v in jv_ch:
            joint_ch *= v
    jv_m = [_tier1_joint_value(leg, "p_market") for leg in legs]
    mj = None
    if all(v is not None for v in jv_m):
        mj = 1.0
        for v in jv_m:
            mj *= v
    be = round(1.0 / prod, 4) if prod > 0 else None
    failed = []
    if len(legs) < 3:
        failed.append("legs %d < 3" % len(legs))
    if build.get("rollover_guard"):
        # Rollover guard (Peter, 20 Dec 2026): below the band
        # floor there is no slip and no code. A renamed short
        # slip is padding by another name on a rollover product.
        if prod < target:
            failed.append(
                "rollover guard: product %.2f below the %.2f band "
                "floor; no slip, no code, never padded"
                % (prod, target))
        if ceiling is not None and prod >= ceiling:
            failed.append(
                "rollover guard: product %.2f at or above the "
                "%.2f band ceiling; no slip, no code"
                % (prod, ceiling))
    elif prod < min(product_floor, 2.00):
        # Band rule (Peter 11 Dec) for non-rollover Tier 1 slips:
        # aim into [target, ceiling); closest below the floor
        # ships renamed. The hard minimum stays the legacy 2.00.
        failed.append("product %.2f < %.2f" % (prod, min(product_floor, 2.00)))
    elif prod < product_floor:
        acc_notes.append(
            "band floor %.2f not reached: product %.2f ships closest "
            "below the floor, renamed to achieved odds"
            % (product_floor, prod))
    if joint is None:
        failed.append("joint unavailable (a leg lacks %s)" % joint_key)
    elif joint < joint_floor:
        failed.append("joint %.1f%% < %.0f%%" % (
            joint * 100.0, joint_floor * 100.0))
    book = not failed
    return {"legs": legs, "product": prod, "book": book,
            "joint": (round(joint, 4) if joint is not None else None),
            "joint_c_hat": (round(joint_ch, 4)
                            if joint_ch is not None else None),
            "market_joint": round(mj, 4) if mj is not None else None,
            "break_even": be, "failed_tests": failed,
            "notes": acc_notes}


def _apply_direction_caps(name, legs, alternatives, preserve_count,
                          notes, run_dir=None,
                          definition_exempt=False):
    """Slice 6 direction caps at slip build (printed, enforced).

    Opposite-favourite <=50% of classifiable, plus-line <=35% and
    any family <=35% of legs (themed family exempt, printed).
    With/without pairs are recorded pending for harm settlement
    when a run folder is known; identical/duplicate pairs are
    excluded by the recorder and counted in the note. Fail-open:
    a cap error leaves legs unchanged and says so on the slip."""
    if definition_exempt:
        notes.append(
            "direction caps: definition-exempt slip, every leg "
            "matches the slip definition; shares printed in the "
            "category note, no leg swapped out")
        return legs
    if _direction is None or not legs:
        return legs
    try:
        before = list(legs)
        exempt = _direction.THEMED_FAMILY_EXEMPT.get(name, set())
        alternatives = [a for a in alternatives or []
                        if not _gate_false(a)]
        legs, record = _direction.apply_direction_caps(
            legs, alternatives, preserve_count=preserve_count,
            exempt_families=exempt)
        notes.append(_direction.caps_note(name, record))
        _run_dir = run_dir or os.environ.get("GOAT_RUN_DIR")
        if not _run_dir:
            _cwd = os.getcwd()
            _base = os.path.basename(os.path.normpath(_cwd))
            if (len(_base) == 10 and _base[4] == "-"
                    and os.path.exists(os.path.join(
                        _cwd, "verdicts.json"))):
                _run_dir = _cwd
        if _run_dir and (record.get("replaced")
                         or record.get("dropped")):
            _base = os.path.basename(os.path.normpath(_run_dir))
            _date = (_base if len(_base) == 10 and _base[4] == "-"
                     else None)
            if _date is None:
                from datetime import datetime as _dt
                from zoneinfo import ZoneInfo as _ZI
                _date = _dt.now(_ZI("Africa/Lagos")).strftime(
                    "%Y-%m-%d")
            _rec = _direction.record_direction_paired(
                _run_dir, _date, name, legs, before)
            if _rec:
                notes.append(
                    "direction caps harm paired recording: %d "
                    "informative with/without pair(s) recorded to "
                    "direction_caps_paired_pending.jsonl "
                    "(%d identical, %d duplicate excluded; "
                    "record-only, never booked)"
                    % (_rec["paired"], _rec["identical_excluded"],
                       _rec["duplicates_excluded"]))
        return legs
    except Exception as _exc:  # noqa: BLE001 caps never crash slips
        notes.append("direction caps FAILED to apply (%r); legs "
                     "unchanged, shares uncapped on this slip"
                     % (_exc,))
        return legs


def _record_goals_rich_paired(cat_name, shadow_legs, make_without, notes,
                              run_dir=None):
    """P0-6 harm feed writer (record-only, fail-open, LOUD).

    Pairs shipped (with goals-rich) legs against the without
    counterfactual and records pending pairs + the OFF counterfactual slip.
    ``run_dir`` is explicit (build_slips caller); GOAT_RUN_DIR is the
    fallback for cron shells. When neither is set the feed cannot be
    recorded -- that used to skip silently (14 Dec 2026 revised board:
    no pending file, no note, harm monitor starved), so it now leaves
    a greppable NOT-recorded note. Never raises; slip unaffected.
    """
    if cat_name not in ("three_odds", "goal_rush"):
        return
    _run_dir = run_dir or os.environ.get("GOAT_RUN_DIR")
    if not _run_dir:
        # 14 Dec audit: board built without the export and the paired
        # feed silently never wrote. Fall back to a date-named cwd
        # holding verdicts.json (the run-folder shape other builders
        # already assume).
        _cwd = os.getcwd()
        _base = os.path.basename(os.path.normpath(_cwd))
        if (len(_base) == 10 and _base[4] == "-"
                and os.path.exists(os.path.join(_cwd, "verdicts.json"))):
            _run_dir = _cwd
    if not _run_dir:
        notes.append(
            "goals-rich paired feed NOT recorded: GOAT_RUN_DIR unset, "
            "no run_dir passed and cwd is not a date-named run folder "
            "with verdicts.json -- harm monitor gets no ON/OFF pairs "
            "from this board (loud skip, 14 Dec audit)")
        return
    try:
        import paired_settlement as _paired
        _base = os.path.basename(os.path.normpath(_run_dir))
        _date = (_base if len(_base) == 10 and _base[4] == "-"
                 else None)
        if _date is None:
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo as _ZI
            _date = _dt.now(_ZI("Africa/Lagos")).strftime("%Y-%m-%d")
        _without = make_without()
        _rec = _paired.record_pending(
            _run_dir, _date, cat_name, shadow_legs, _without)
        # Goals-rich OFF counterfactual slip beside the live slip (same
        # pool/gates/accumulate, pre-bonus ranking): record-only,
        # never booked, no code.
        _shadow = _paired.record_shadow_slip(
            _run_dir, _date, cat_name, shadow_legs, _without)
        if _rec:
            notes.append(
                "goals-rich paired feed (P0-6): %d paired with/without "
                "leg(s) recorded to goals_rich_paired_pending.jsonl "
                "in %s for %s (unpaired with %d, without %d); harm "
                "monitor settles nightly + at morning scoring"
                % (_rec["paired"], _run_dir, _date,
                   _rec["unpaired_with"], _rec["unpaired_without"]))
        else:
            notes.append(
                "goals-rich paired feed NOT recorded: record_pending "
                "returned None (kill switch GOAT_PAIRED_SETTLEMENT "
                "off?) -- harm monitor gets no ON/OFF pairs from this "
                "board (loud skip, 14 Dec audit)")
        if _shadow:
            notes.append(
                "goals-rich OFF counterfactual slip (P0-6): %d counterfactual leg(s) "
                "beside %d live leg(s) recorded to "
                "goals_rich_counterfactual_slips.jsonl (measurement only, never "
                "booked, no code; same legs as live: %s)"
                % (_shadow["shadow_legs"], _shadow["live_legs"],
                   _shadow["same_legs"]))
    except Exception as _exc:  # noqa: BLE001 record-only
        notes.append(
            "goals-rich paired feed FAILED to record (%r); slip "
            "unaffected, harm monitor will report insufficient rows"
            % (_exc,))


def _tier1_pool_proof(admitted, excluded, calibrated_reasons,
                      build, qualified, parity_checked):
    """Structured Tier 1 pool proof for one three odds record.

    Computed from the actual admitted pool legs the optimizer
    searches, never from note text, so the funnel census can
    tell a mathematically lawful band-unreachable empty from
    a defect empty. Qualified counts the calibrated pool
    before the parity admission step; admitted counts the
    legs that reached the optimizer; excluded counts the
    qualified legs fenced at that step, with their reasons.
    Calibrated pool exclusions are the standing Tier 1 gates
    applied before qualification and ride along for audit.
    The maximum reachable combined odds is the best product
    over lawful two to five leg combinations of the admitted
    full time Over 1.5 prices, named as the product of all
    admitted legs when fewer than five legs were admitted.
    A missing price stamps a null maximum, which the census
    treats as missing proof and keeps alarming. Every admitted
    leg also rides by identity with the inputs the optimizer
    guard and ranking read, stamped before the optimizer runs,
    so the census can account for each admitted leg as
    searched, beyond the ranked prefix, or rejected with a
    named reason, and can spot a ranking input invented after
    admission.
    """
    build = build or {}
    odds = []
    for row in admitted or []:
        # The price the optimizer reads, with the same fallback.
        price = _num(row.get("ft_over15_odds")) \
            or _num(row.get("odds"))
        odds.append(price)
    import three_odds_optimizer as _opt
    admitted_legs = [_opt.pool_proof_leg(row)
                     for row in admitted or []]
    maximum = None
    if odds and all(price is not None for price in odds):
        running = 1.0
        for index, price in enumerate(
                sorted(odds, reverse=True)[:5]):
            running *= price
            if index >= 1:
                maximum = running if maximum is None \
                    else max(maximum, running)
        if len(odds) == 1:
            maximum = running
        maximum = round(maximum, 4)
    exclusion_reasons = {}
    for reasons in (excluded or {}).values():
        for reason in reasons or []:
            exclusion_reasons[str(reason)] = \
                exclusion_reasons.get(str(reason), 0) + 1
    optimizer = build.get("optimizer") or {}
    return {
        "qualified_count": int(qualified),
        "admitted_count": len(admitted or []),
        "excluded_count": len(excluded or {}),
        "exclusion_reasons": dict(sorted(
            exclusion_reasons.items())),
        "calibrated_pool_exclusions": {
            str(name): int(amount)
            for name, amount in sorted(
                (calibrated_reasons or {}).items())
            if isinstance(amount, (int, float))
            and not isinstance(amount, bool) and amount > 0},
        "admitted_leg_odds": odds,
        "admitted_legs": admitted_legs,
        "max_reachable_combined_odds": maximum,
        "max_reachable_basis": (
            "all_admitted_legs_product" if len(odds) < 5
            else "best_2_to_5_leg_combination"),
        "band_floor": _num(build.get("product_floor"))
                      or _num(build.get("target")) or 3.0,
        "min_legs": int(optimizer.get("min_legs") or 2),
        "max_legs": min(int(build.get("cap") or 5), 5),
        "parity_checked": bool(parity_checked),
        # The configured ranked prefix the optimizer searches.
        # The census accepts a searched pool proof only when
        # this matches the standing configured prefix, so a
        # narrowed or widened search can never pass as lawful.
        "configured_search_pool": int(
            optimizer.get("search_pool") or 24),
    }


def _build_tier1_calibrated_pool(cat, verdicts, cfg, events=None,
                                 enrichment=None, league_table=None,
                                 stakes_labels=None,
                                 stakes_parsed_path=None,
                                 stakes_as_of=None, team_mapping=None,
                                 regen_time=None,
                                 exclude_event_ids=None,
                                 enforce_strict_tier=None,
                                 sharp_closes=None,
                                 sharp_missing_reason=None,
                                 sharp_include_raw_close=False,
                                 run_dir=None, lawful_pool_sink=None,
                                 tier1_proof_sink=None):
    """Build three_odds from the Tier 1 calibrated pool (plan §2,
    C2/C5 decision 4 Dec 2026).

    Pool: all main-run fixtures analysed today, kickoff after regen
    time (+30-min booking buffer), FT Over 1.5 offered (market 18)
    and priced, not thin-data, not youth/reserve/U21/U23/friendlies/
    no-data competitions, not leagues with a multi-season Over 1.5
    base rate below 70% penalty-ranked with a printed label and
    never excluded (lane 211, 25 Dec 2026), not relegation
    six-pointers.
    Dead rubbers are eligible with confirmed line-ups (without them
    they are demoted in ranking, not excluded). Supported = Over 2.5
    price Tier A (< 1.50), Tier B (1.50-1.69) or Tier C (1.70-2.10)
    AND combined expected goals >= 2.5 (strong >= 3.0) AND the league
    prior passes. Rank by c_hat, c_hat-first with no band preference.
    Accumulate to target 2.50, hard ceiling 3.50; 4 legs preferred, a
    5th only to reach 2.50 and only if p_model >= 75%; never 6. Book
    iff legs >= 3, product >= 2.00 and joint hit rate (prod p_model)
    >= 25%; otherwise NO slip — the legs are empty and the would-be
    accumulation is recorded in the notes, never booked short.

    ``events`` is the events inventory (loaded events.json list, a
    path to it, or None). With None the pool is empty — the FT Over
    1.5 price cannot be sourced — and the shortfall says so plainly.
    ``enrichment`` is the enrichment dict keyed by eventId (a path,
    a dict, or None). ``league_table`` is the B2 table (a path, a
    dict, or None — None tries the default path beside this module).
    Stakes labels come from ``stakes_labels`` (the
    tier1_stakes.label_board output) when given; otherwise from
    ``stakes_parsed_path`` + ``stakes_as_of`` (+ ``team_mapping``),
    which label the board here; with neither, the stakes gates fail
    open (every label unknown) and the notes say so.
    ``enforce_strict_tier`` overrides the config "strict_tier" flag
    (default False — see _tier1_gates).

    Returns (legs, qualified, shortfall, notes): qualified is the
    pool size; notes carry the exclusion counts, the would-be
    accumulation and the book-test outcome, so a no-slip day is
    explained, not silent."""
    build = cat["build"]
    if enforce_strict_tier is None:
        enforce_strict_tier = bool(build.get("strict_tier", False))
    if stakes_labels is None and stakes_parsed_path is not None \
            and _TIER1_STAKES is not None:
        stakes_labels = _TIER1_STAKES.label_board(
            verdicts, stakes_parsed_path, stakes_as_of or "",
            enrichment_by_id=(enrichment if isinstance(enrichment, dict)
                              else None),
            team_mapping=team_mapping)
    rated, ranked, reasons, notes, verdict_by_id = _tier1_rate_board(
        verdicts, events, enrichment, league_table, stakes_labels,
        build, regen_time=regen_time,
        exclude_event_ids=exclude_event_ids,
        enforce_strict_tier=enforce_strict_tier)
    qualified = len(ranked)
    # Fill to the name: accumulate from admitted Tier 1 legs only,
    # judged on the synthetic Over 1.5 leg itself (parity, proof,
    # R25 and the clean lb_ev floor), so a leg the record-time
    # parity gate would remove never enters selection and leaves
    # 3 odds / Goal Rush short while admitted legs sit in the pool.
    _excluded = {}
    if _parity is not None and ranked:
        _admitted, _excluded = _tier1_parity_admitted(
            ranked, verdict_by_id, cat["name"])
        if _excluded:
            notes.append(
                "parity pool fill: %d of %d Tier 1 pool leg(s) "
                "excluded before selection (%s); slip fills from "
                "the %d admitted leg(s)"
                % (len(_excluded), len(ranked),
                   "; ".join("%s: %s" % (eid, ",".join(why))
                             for eid, why in sorted(
                                 _excluded.items())),
                   len(_admitted)))
        ranked = _admitted
    if tier1_proof_sink is not None:
        # Stamp the structured pool proof from the admitted
        # legs the optimizer is about to search, before any
        # ranking choice reorders them. The funnel census
        # judges a band-unreachable empty from this record,
        # never from the empty reason text alone.
        tier1_proof_sink.clear()
        tier1_proof_sink.update(_tier1_pool_proof(
            ranked, _excluded, reasons, build,
            qualified=qualified,
            parity_checked=_parity is not None))
    if lawful_pool_sink is not None and cat["name"] in (
            "three_odds", "three_odds_enhanced"):
        # Freeze the admitted Tier 1 pool before ranking choices
        # or allocation. The empty-majority gate
        # recomputes Three Odds feasibility from this record and
        # the lawful selected-leg fallback pool, never from the
        # builder reason text.
        # Carry c_hat, p_model and p_implied as their own percent
        # fields, plus every guard and identity field the
        # optimizer reads. No probability is copied into another
        # probability field and no fraction is rescaled, so the
        # gate recomputes the same pool the builder searched.
        lawful_pool_sink[:] = [{
            "eventId": row.get("eventId"),
            "odds": _num(row.get("ft_over15_odds")),
            "c_hat": _num(row.get("c_hat")),
            "confidence": _num(row.get("confidence")),
            "p_model": _num(row.get("p_model_pct")),
            "p_model_pct": _num(row.get("p_model_pct")),
            "p_implied": (_num(row.get("p_market_pct"))
                          if _num(row.get("p_market_pct")) is not None
                          else _num(row.get("implied_prob"))),
            "p_market_pct": _num(row.get("p_market_pct")),
            "thin_data": row.get("thin_data"),
            "slip_eligible": row.get("slip_eligible"),
            "board_slip_eligible": row.get("board_slip_eligible"),
            # rule-map: D27 effect=fence
            "gate_blocked": row.get("gate_blocked"),
            "audit_verdict": audit_verdict(row),
            "audit_blocked": row.get("audit_blocked"),
            "tier1_penalty_pts": row.get("tier1_penalty_pts"),
            "tier1_labels": list(row.get("tier1_labels") or []),
            "kickoff_wat": row.get("kickoff_wat"),
            "league": row.get("league"),
            "market": row.get("market"),
            "specifier": row.get("specifier"),
            "outcome": row.get("outcome"),
            "arbiter_final": row.get("arbiter_final"),
            "source": row.get("source"),
            "blend": _num(row.get("blend")),
            "shadow_score": _num(row.get("shadow_score")),
        } for row in ranked]
    # Named-list goal-rich: shadow logs would-be accumulate, shipped
    # ranking unchanged; promoted (shadow=false, post-proof + Peter
    # decision) accumulates from the bonus order. Dead-rubber
    # demotion stays a penalty tier the bonus cannot cross.
    _gr = _goals_rich_cfg(cfg)
    if _gr is not None and ranked and cat["name"] != "three_odds_enhanced":
        _shadow_ranked = _goals_rich.shadow_rank(
            "three_odds", ranked,
            penalty_fn=lambda r: 25.0 if r.get(
                "dead_rubber_demoted") else 0.0,
            weights=_gr.get("weights") or None)
        # Peter 24 Dec 2026: no league is demoted or excluded
        # by measured goals rates. Named Tier A, then Tier B,
        # then every other league neutral with no penalty.
        _shadow_legs = _tier1_accumulate(_shadow_ranked, build)["legs"]
        _mode = ("promoted" if _goals_rich_promoted(
            _gr, cat["name"]) else "shadow")
        _prio = {}
        for r in ranked:
            _lbl = _goals_rich.priority(r)[1]
            _prio[_lbl] = _prio.get(_lbl, 0) + 1
        notes.append(
            "goals-rich %s (F-352): pool %d, bonused %d; would-be "
            "%s legs %s; priority classes %s (Peter named Tier A, "
            "then Tier B, then every other league neutral with no "
            "penalty, reason stamped per leg); no league cap, "
            "estimated chance, probability and expected value "
            "unchanged"
            % (_mode, len(ranked),
               sum(1 for r in ranked
                   if _goals_rich.bonus("three_odds", r,
                                        weights=_gr.get("weights"))),
               cat["name"],
               [r.get("eventId") for r in _shadow_legs],
               _prio))
        if _mode == "promoted":
            # P0-6 harm feed: pair shipped (with goals-rich) legs
            # against the without counterfactual (same pool/gates/
            # accumulate on the pre-bonus ranking). Record-only,
            # fail-open, LOUD when no run_dir (see helper). Kill
            # switch: GOAT_PAIRED_SETTLEMENT=0.
            _record_goals_rich_paired(
                cat["name"], _shadow_legs,
                lambda: _tier1_accumulate(ranked, build)["legs"],
                notes, run_dir=run_dir)
            ranked = _shadow_ranked

    def _optimizer_acc(pool_ranked, label, objective_key=None):
        """Hit-rate optimizer acc for three_odds / Enhanced.

        Same clean pool and guard for both. Enhanced maximises
        the product of the A-D shadow score (blend, boosts and
        demotion) instead of c_hat, so the blend really chooses
        the combination while the band, joint floor and guard
        stay identical and the paired comparison stays honest.
        Arbiter agreement is read shadow-safe from verdict stamps
        when present; absent stamps change nothing.
        """
        import three_odds_optimizer as _opt
        agreement = set()
        for _eid, _v in (verdict_by_id or {}).items():
            if isinstance(_v, dict) and (
                    _v.get("arbiter_agreement")
                    or _v.get("oracle_agreement")
                    or (_v.get("arbiter") or {}).get("agreement")):
                agreement.add(str(_eid))
        _build = build
        if objective_key:
            _build = dict(build)
            _optimizer_cfg = dict(build.get("optimizer") or {})
            _optimizer_cfg["objective_key"] = objective_key
            _build["optimizer"] = _optimizer_cfg
        acc = _opt.optimize(
            pool_ranked, _build, agreement_ids=agreement or None,
            priority_fn=(_goals_rich.priority
                         if _goals_rich is not None else None),
            bonus_fn=(lambda r: _goals_rich.bonus("three_odds", r)
                      if _goals_rich is not None else 0.0))
        acc["notes"] = [label] + list(acc.get("notes") or [])
        if tier1_proof_sink is not None and isinstance(
                acc.get("searched_pool_proof"), dict):
            # Stamp the pool the optimizer actually searched
            # onto the Tier 1 proof record. The census judges a
            # band unreachable empty from this searched prefix,
            # never from the whole admitted pool beyond it. The
            # agreement identities ride beside it, so an
            # agreement ranking input invented in the searched
            # proof alone cannot pass the census recompute.
            tier1_proof_sink["searched_pool_proof"] = \
                acc["searched_pool_proof"]
            tier1_proof_sink["agreement_event_ids"] = \
                sorted(agreement)
        return acc

    if cat["name"] == "three_odds_enhanced" and ranked:
        # Peter 18 Dec 2026: 3.0 Odds Enhanced ships daily beside
        # live three_odds, booked with code. Same pool and gates,
        # enhanced A-D ranking and accumulation. Rollover guard:
        # below the band no slip and no code, never padded.
        import three_odds_enhanced as _tos_e
        _eranked = _tos_e.rank_shadow(_tos_e.enrich_pool(
            ranked, _events_by_id(events),
            enrichment if isinstance(enrichment, dict) else None))
        if tier1_proof_sink is not None and build.get(
                "optimizer"):
            # The admitted record was stamped before this
            # enrichment attached the implied rates and shadow
            # score the optimizer ranking reads. Carry those
            # three inputs onto the admitted legs from the
            # enriched pool the optimizer is about to search,
            # in the admitted order the prices were stamped
            # in, so the census core match judges the real
            # ranking inputs and a tampered implied rate in
            # the searched proof cannot pass.
            _enriched = {}
            for _row in _eranked:
                _key = (str(_row.get("eventId") or ""),
                        str(_row.get("market") or ""),
                        str(_row.get("specifier") or ""),
                        str(_row.get("outcome") or ""))
                _enriched.setdefault(_key, []).append(_row)
            for _entry in tier1_proof_sink.get(
                    "admitted_legs") or []:
                _key = (str(_entry.get("eventId") or ""),
                        str(_entry.get("market") or ""),
                        str(_entry.get("specifier") or ""),
                        str(_entry.get("outcome") or ""))
                _queue = _enriched.get(_key) or []
                if not _queue:
                    continue
                _row = _queue.pop(0)
                for _field in ("shadow_score", "btts_implied",
                               "fh_over05_implied"):
                    _entry[_field] = _num(_row.get(_field))
        if build.get("optimizer"):
            acc = _optimizer_acc(
                _eranked,
                "3.0 Odds Enhanced: blend rank A-D, then hit-rate "
                "optimizer on the blend objective, same guard as "
                "3 odds, paired comparison",
                objective_key="shadow_score")
            ranked = _eranked
            _eacc = None
        else:
            _eacc = _tos_e.accumulate_shadow(_eranked, build)
        if _eacc:
            _legs_e = _eacc["legs"] if _eacc else []
            _joint_ch = 1.0
            _mjoint = 1.0
            for _l in _legs_e:
                _joint_ch *= (_l.get("c_hat") or 0) / 100.0
                _mjoint *= (_l.get("p_market_pct") or 0) / 100.0
            _failed = []
            if len(_legs_e) < 3:
                _failed.append("legs %d below 3" % len(_legs_e))
            if (_eacc["joint"] or 0) < build.get("joint_floor", 0.25):
                _failed.append("joint below floor")
            if (_eacc["product"] or 0) < build.get("product_floor", 3.0):
                _failed.append(
                    "rollover guard: product %.2f below the %.2f band "
                    "floor; no slip, no code, never padded"
                    % (_eacc["product"] or 0,
                       build.get("product_floor", 3.0)))
            if _eacc:
                acc = {"legs": _legs_e, "product": _eacc["product"],
                       "joint": _eacc["joint"], "joint_c_hat": _joint_ch,
                       "market_joint": _mjoint,
                       "break_even": (1.0 / _eacc["product"]
                                      if _eacc["product"] else None),
                       "book": not _failed, "failed_tests": _failed,
                       "notes": ["3.0 Odds Enhanced: blend rank A-D, "
                                 "band reached %s, ships short %s"
                                 % (_eacc["band_reached"],
                                    _eacc["ships_short"])]}
        ranked = _eranked
    elif build.get("optimizer") and ranked:
        acc = _optimizer_acc(
            ranked,
            "3 odds hit-rate optimizer (20 Dec 2026): clean 2 to "
            "5 leg search, highest joint inside the band wins")
    else:
        acc = _tier1_accumulate(ranked, build)
    notes.extend(acc.get("notes") or [])
    # 18 Dec 2026 (Peter): enhanced-method A-D paired measurement
    # beside live three_odds. The enhanced method itself ships
    # live and booked as 3.0 Odds Enhanced; these paired rows only
    # score it against the plain slip. Fail-open, loud note.
    if cat["name"] == "three_odds" and ranked:
        try:
            import three_odds_enhanced as _tos
            _run_dir = run_dir or os.environ.get("GOAT_RUN_DIR")
            if _run_dir:
                _base = os.path.basename(os.path.normpath(_run_dir))
                _date = (_base if len(_base) == 10 and _base[4] == "-"
                         else None)
                if _date is None:
                    from datetime import datetime as _dt2
                    from zoneinfo import ZoneInfo as _ZI2
                    _date = _dt2.now(_ZI2("Africa/Lagos")).strftime(
                        "%Y-%m-%d")
                _rec = _tos.record_shadow(
                    _run_dir, _date, ranked, acc["legs"], build=build,
                    events_by_id=_events_by_id(events),
                    enrichment=enrichment if isinstance(
                        enrichment, dict) else None)
                notes.append(
                    "three_odds enhanced paired measurement (A-D): "
                    "pool %d, enhanced %d leg(s) @%s beside live %d, "
                    "band reached %s; paired rows in %s; live "
                    "parameters unchanged; keep both vs replace on proof bar"
                    % (_rec["pool"], _rec["shadow_legs"],
                       _rec["product"], _rec["live_legs"],
                       _rec["band_reached"],
                       "three_odds_enhanced_paired_pending.jsonl"))
            else:
                notes.append(
                    "three_odds enhanced paired rows NOT recorded: "
                    "GOAT_RUN_DIR unset and no run_dir passed")
        except Exception as _exc:  # noqa: BLE001 record-only
            notes.append(
                "three_odds enhanced paired rows FAILED to record (%r); "
                "live slip unaffected" % (_exc,))
    would_be = acc.get("would_be") or acc["legs"]
    joint_key = build.get("joint_input", "p_model")
    if acc["joint"] is not None:
        joint_txt = "joint chance from the %s basis %.1f percent" % (
            "estimated chance" if joint_key == "c_hat"
            else "model probability", acc["joint"] * 100.0)
    else:
        joint_txt = ("joint chance from the %s basis unavailable"
                     % ("estimated chance"
                        if joint_key == "c_hat"
                        else "model probability"))
    if would_be:
        notes.append(
            "three_odds calibrated pool: accumulated %d leg(s) @%.2f, "
            "%s, joint estimated chance %s; book %s" % (
                len(would_be), acc["product"], joint_txt,
                ("%.1f%%" % (acc["joint_c_hat"] * 100.0)
                 if acc["joint_c_hat"] is not None else "unavailable"),
                "YES" if acc["book"] else "NO"))
    if enforce_strict_tier:
        notes.append("strict-tier clause ON (unmeasured leagues need "
                     "Tier A + strong xG), non-default; see REPORT.md "
                     "open decision #1")
    if not inventory_present(events) and not rated:
        shortfall = ("empty: no events inventory supplied, so full "
                     "time Over 1.5 "
                     "odds cannot be sourced (pass events= to "
                     "build_slips)")
        return [], qualified, shortfall, notes
    if not ranked and not would_be:
        if not rated:
            shortfall = ("empty: no fixture could be rated for Tier 1 "
                         "(see exclusion reasons)")
        elif qualified:
            shortfall = ("empty: the clean slip cautious value "
                         "margin gate excluded all "
                         "%d Tier 1 pool leg(s) before the take; no "
                         "admitted leg to fill from" % qualified)
        else:
            shortfall = "empty: no fixture in the Tier 1 calibrated pool"
        return [], qualified, shortfall, notes
    if not acc["book"]:
        if would_be:
            acc_txt = ("accumulated %d leg(s) @%.2f, %s"
                       % (len(would_be), acc["product"], joint_txt))
        else:
            # product is None when no legs accumulate — the @product
            # figure is omitted, not printed as 1.00 (review
            # informational, slip_builder.py:1739).
            acc_txt = "accumulated 0 leg(s), %s" % joint_txt
        shortfall = ("no slip: book test failed: "
                     + "; ".join(acc["failed_tests"]) + "; " + acc_txt)
        return [], qualified, shortfall, notes
    # Present in c_hat rank order: ceiling-fit accumulation may take
    # a later leg before an earlier one, but slips.json legs are
    # rank-ordered by contract (checklist slip-build verifies it).
    would_be = sorted(would_be, key=lambda r: (-(r.get("c_hat") or 0),
                                               r.get("kickoff_wat") or ""))
    legs = [_tier1_synthetic_leg(verdict_by_id[r["eventId"]], r,
                                 sharp_closes=sharp_closes,
                                 sharp_missing_reason=sharp_missing_reason,
                                 sharp_include_raw_close=sharp_include_raw_close)
            for r in would_be]
    if _goals_rich_cfg(cfg) is not None:
        for _leg in legs:
            _goals_rich.annotate("three_odds", _leg)
            _line = _goals_rich.rationale_line("three_odds", _leg)
            if _line:
                notes.append(_line)
    notes.append(
        "three_odds sourced from the Tier 1 calibrated pool: "
        "%d leg(s), combined odds %.2f; pool %d fixture(s), ranked by "
        "estimated chance, meaning the band discounted "
        "calibrated chance of Over 1.5 goals, booked as full "
        "time Over 1.5 at live book odds; joint model "
        "probability %.1f percent, "
        "market-implied joint %s, break-even %.1f%%" % (
            len(legs), acc["product"], qualified,
            acc["joint"] * 100.0,
            ("%.1f%%" % (acc["market_joint"] * 100.0)
             if acc["market_joint"] is not None else "unavailable"),
            acc["break_even"] * 100.0
            if acc["break_even"] is not None else 0.0))
    return legs, qualified, None, notes


def inventory_present(events):
    """True when an events inventory was supplied (list, path or dict
    with at least one event). Used only for the Tier 1 empty-pool
    shortfall wording."""
    if events is None:
        return False
    if isinstance(events, str):
        try:
            with open(events, encoding="utf-8") as f:
                events = json.load(f)
        except (OSError, ValueError):
            return False
    if isinstance(events, dict):
        events = events.get("events") or []
    return bool(events)

def _build_pool_union(cat, pools):
    legs, seen_keys, seen_events = [], set(), set()
    for pool_name in cat["build"]["pools"]:
        for v in pools.get(pool_name) or []:
            key = _dedup_key(v)
            if key in seen_keys or v["eventId"] in seen_events:
                continue
            seen_keys.add(key)
            seen_events.add(v["eventId"])
            legs.append(v)
    legs = _rank_combined(legs)
    nominal = sum(len(pools.get(p) or [])
                  for p in cat["build"]["pools"])
    shortfall = None
    if len(legs) < nominal:
        shortfall = (f"union {len(legs)} of nominal {nominal} legs, the "
                     f"pools overlap by construction (Top 3 ⊆ Strongest 5 "
                     f"⊆ Top 10 singles, all ranked by combined score); "
                     f"the slip holds literally the deduplicated union, "
                     f"never padded")
    notes = []
    return legs, nominal, shortfall, notes


def _build_first_reach(cat, source_legs):
    """Accumulate source legs in the category's rank-key order until
    the running product first reaches the band floor. Report the
    actual product honestly even if it overshoots the band ceiling.
    Never padded: when the pool exhausts below the floor the slip
    books short and the shortfall says so (D-23)."""
    build = cat["build"]
    floor, ceiling, cap = build["floor"], build["ceiling"], build["cap"]
    ranker = RANKERS[_effective_rank_key(cat)]
    # Source may be label-only (Lottery): fill from admitted legs.
    ranked = ranker(_clean_pool(cat.get("name") or "clean", source_legs))
    legs, prod = [], 1.0
    for v in ranked:
        if len(legs) >= cap or prod >= floor:
            break
        if ceiling is not None and prod * float(v["odds"]) >= ceiling:
            continue  # band: try later legs that fit (Peter 11 Dec)
        legs.append(v)
        prod *= float(v["odds"])
    shortfall = None
    if not legs:
        shortfall = "empty: the source slip has no legs"
    elif prod < floor:
        if len(legs) >= cap:
            why = f"after {len(legs)} leg(s) (cap {cap})"
        else:
            why = (f"after {len(legs)} leg(s), the source pool is "
                   f"exhausted (only {len(source_legs)} leg(s) in it)")
        shortfall = (f"band floor not reached: combined odds "
                     f"{prod:.2f} < {floor} {why}; books short and "
                     f"reports it")
    elif prod >= ceiling:
        shortfall = (f"band ceiling reached: combined odds {prod:.2f} >= "
                     f"{ceiling}, reported honestly, not trimmed")
    notes = []
    return legs, len(source_legs), shortfall, notes


def _build_composite(cat, built, tier5_legs, cfg):
    """Tier 3: base (Tier 1 + Tier 2 legs) + rest from the Tier 5 union.

    Rest legs are deduplicated by eventId+market against the base,
    added in the category's rank-key order until the running product
    first reaches the band floor. Hard cap 40 legs (the "25" in the
    old note was stale — the config cap has always been 40 here).
    There is no nesting cap (removed 7 Dec 2026): a fixture may
    appear in any number of slips, so a base or rest leg is never
    skipped for nesting."""
    build = cat["build"]
    floor, ceiling, cap = build["floor"], build["ceiling"], build["cap"]
    base, seen_keys, seen_events = [], set(), set()
    excluded_notes = []
    for base_name in build["base_slips"]:
        for v in (built.get(base_name) or {}).get("legs") or []:
            # NE31: the low-variance exclusion is gone (rule-19 odds
            # ceiling + 65% bar removed). Base-slip legs enter as built.
            key = _dedup_key(v)
            if key in seen_keys or v["eventId"] in seen_events:
                continue
            seen_keys.add(key)
            seen_events.add(v["eventId"])
            base.append(v)
    prod = combined_odds(base)
    # The Tier 5 union lists the same leg once per Tier 5 slip it is in
    # (e.g. a top leg is in both the 20,000-odds pool and Defensible 10),
    # so the rest pool must be deduplicated by eventId+market BEFORE
    # ranking and accumulating — otherwise the same leg is added several
    # times and the running product is inflated.
    rest_pool, seen_rest = [], set()
    for v in tier5_legs:
        key = _dedup_key(v)
        if (key in seen_keys or v["eventId"] in seen_events or
                key in seen_rest or v.get("early_pass_done")):
            continue  # already in the base, already seen, or Overnight:
            # Overnight legs never enter the composite; they belong to
            # the early pass
        # NE31: the low-variance filter is gone (rule-19 odds ceiling +
        # 65% bar removed). The rest pool takes every Tier 5 leg.
        seen_rest.add(key)
        rest_pool.append(v)
    rest_pool = RANKERS[_effective_rank_key(cat)](
        _clean_pool(cat.get("name") or "clean", rest_pool))
    base = _clean_pool(cat.get("name") or "clean", base)
    prod = combined_odds(base)
    legs = list(base)
    for v in rest_pool:
        if len(legs) >= cap or prod >= floor:
            break
        if ceiling is not None and prod * float(v["odds"]) >= ceiling:
            continue  # band: try later legs that fit (Peter 11 Dec)
        legs.append(v)
        seen_keys.add(_dedup_key(v))
        seen_events.add(v["eventId"])
        prod *= float(v["odds"])
    # R3 Opp-2 (5 Dec 2026): the composite was base-first then
    # rest-by-rank, so the highest-ranked rest legs sat at the END of
    # the list (5 Dec: three legs scoring 81.3/80.7/75.7 sat at
    # positions 38-40 behind base legs scoring ~60). The floor logic
    # has already run and the set and product are fixed by now, so
    # re-rank for display/bind order: strongest first, matching every
    # other slip. The booker binds in listed order, so any truncation
    # or partial bind now keeps the best legs instead of the weakest.
    # D-23: "strongest" is the category's rank key, not combined
    # score (a category without one keeps combined-score order).
    legs = RANKERS[_effective_rank_key(cat)](legs)
    shortfall = None
    notes = list(excluded_notes)
    if not legs:
        shortfall = "empty: no base or rest leg qualified"
    elif prod < floor:
        if len(legs) >= cap:
            why = f"after {len(legs)} leg(s) (cap {cap})"
        else:
            why = (f"after {len(legs)} leg(s), the Tier 5 rest pool is "
                   f"exhausted (only {len(rest_pool)} rest leg(s) outside "
                   f"the base)")
        shortfall = (f"band floor not reached: combined odds "
                     f"{prod:.2f} < {floor} {why}; books short and "
                     f"reports it")
    elif prod > ceiling:
        shortfall = (f"band ceiling overshot: combined odds {prod:.2f} > "
                     f"{ceiling}, reported honestly, not trimmed")
    qualified = len(base) + len(rest_pool)
    return legs, qualified, shortfall, notes


# ------------------------------------------- Opp-1 exact-duplicate dedup
#
# 5 Dec 2026, decided (option b): when two
# slips hold the same leg set, book only one — the first in slip order
# — and mark the other "identical to <slip>, not booked separately".
# Root cause (research R3 Opp-1, proven): the big slips all draw from
# the same ranked eligible pool, so when the pool is thin they take
# the same legs — on the recorded 5 Dec board twenty_thousand_odds
# and defensible_10 held the same 10 legs and were booked twice
# (shared code YZ36X0; the same duplication showed on hundred_odds /
# lottery_ticket, shared code Y1W4XM). Under the current rules the
# pair moves with the pool: on the 2 Dec verdicts thousand_odds,
# lottery_ticket and twenty_thousand_odds hold the same 15 legs, and
# on the 7 Dec verdicts hundred_odds == defensible_10 (10 legs). The
# dedup changes no pool, no ranker and no slip definition: it only
# stops a duplicate code being booked. It runs here, at the end of
# build_slips(), so every downstream consumer (slips.json, the
# booker, the report) sees the same board — the booker's rebuild
# must reproduce slips.json leg-for-leg, so the dedup cannot live
# in the document writer alone.


def _booking_leg_key(v):
    """One leg's booking identity: the fixture plus the selection.

    Identical to book_main_slips._leg_key (and the (market_id,
    specifier, outcome) triple the validator's R26 checks): the
    fixture plus the market being booked. Two legs are the same
    selection when they bind to the same SportyBet market line —
    odds are NOT part of the identity (the same selection at a
    refreshed price is still the same selection). The slip
    builder's own _dedup_key (eventId + market) is deliberately NOT
    used here: it is too coarse — two different selections on one
    fixture+market (Over 2.5 vs Over 3.5) would collide."""
    return (v["eventId"], str(v.get("market_id") or ""),
            str(v.get("specifier") or ""), str(v.get("outcome") or ""))


def _slip_leg_set(legs):
    """A slip's leg set as a frozenset of booking identities.

    Order-insensitive: two slips are identical when they hold the
    same selections, whatever order the builder listed them in."""
    return frozenset(_booking_leg_key(v) for v in legs)


# Core family products that keep their legs when their leg set
# is identical to an earlier core slip: family products defined
# by their market family (F-342), plus Single Pick and Singles
# Basket as separate-code products. Optional categories are not
# exempt from exact-duplicate dedup after Peter decision on
# 23 Dec 2026: an optional duplicate empties as a named
# duplicate and mints no second code. Retired categories are
# absent because they never build on a new board.
KEEP_LEGS_CATEGORIES = frozenset({
    "match_result_10", "halves_10", "corners_10", "xg_10",
    "defensible_10", "single_pick", "singles_basket",
    "three_odds_enhanced"})


def apply_exact_duplicate_dedup(built):
    """Drop exact-duplicate slips from a built board (Opp-1, option b).

    Runs unconditionally (re-affirmed 11 Dec 2026, D-21): identical
    leg sets across categories emit one slip plus a recorded reason,
    never a duplicate code — the 11 Dec twenty-thousand/Lottery pair
    minted the same code and had to be removed by hand.

    ``built`` is the ordered dict build_slips() returns (name ->
    {"legs": [...], ...}), in board order. When two slips hold the
    same leg set (same selections, order-insensitive), the first in
    slip order keeps its legs and every later one is marked as a
    duplicate: its legs are emptied (an empty slip mints no code —
    _book_one with no legs records code None, as today for an empty
    slip), its combined_odds and joint_rates become the empty-slip
    values, and its notes record "Identical to <kept slip> — not
    booked separately". The original legs are kept under
    "duplicate_legs" and the kept slip under "duplicate_of", so the
    audit trail survives. Empty slips are never duplicates of each
    other (two empty slips are both just empty), and a slip that is
    only a subset of another is not a duplicate. Mutates ``built``
    in place and returns the list of (duplicate, kept) pairs found.

    Family-product exception (F-342, narrowed by Peter on
    23 Dec 2026): a core family slip identical to an earlier
    core slip keeps its legs and books under its own category,
    with the identity recorded in its notes. Optional categories
    are exempt only from the three-appearance overlap cap. Exact
    duplicate dedup still binds them, so an optional duplicate
    empties with a named duplicate reason and mints no second
    code. Retired categories never build on a new board.
    """
    family_products = KEEP_LEGS_CATEGORIES
    for _name, _info in built.items():
        if _name == "singles_basket" or not isinstance(_info, dict):
            continue
        _legs = _info.get("legs") or []
        if len(_legs) < 2:
            continue
        _verdict = next(
            (leg for leg in _legs
             if isinstance(leg, dict) and _arbiter_final(leg)
             and not leg.get("evaluated_not_selected")), None)
        _deduped = _prefer_signed_row_copies(_legs, _verdict)
        if len(_deduped) != len(_legs):
            _info["legs"] = _deduped
            _info["combined_odds"] = combined_odds(_deduped)
    seen = {}
    dups = []
    # Allocation priority (Peter, 23 Dec 2026): 3 odds first,
    # Lottery second, every other slip after. An exact duplicate
    # therefore empties the later generic slip, never Lottery.
    _order = [n for n in ("three_odds", "lottery_ticket")
              if n in built]
    _order += [n for n in _empty_gate.CORE_CATEGORIES
               if n in built and n not in _order]
    _order += [n for n in built if n not in _order]
    def _mark_alias(info, kept, legs):
        # Identical actual code claims alias the kept code:
        # one canonical claim, every other category a named
        # alias disclosure with no code claim of its own.
        info["duplicate_legs"] = list(legs)
        info["duplicate_of"] = kept
        info["alias_of"] = kept
        info["canonical_category"] = kept
        info["code_claim"] = False
        info["shared_identical_leg_set"] = True
        info["alias_disclosure"] = (
            "Alias of %s: identical leg set, same code as the "
            "kept slip. This is not a separate category claim."
            % kept)
        kept_info = built.get(kept)
        if isinstance(kept_info, dict):
            kept_info["canonical_category"] = kept
            kept_info["code_claim"] = True
            kept_info["shared_identical_leg_set"] = True
            existing = kept_info.get("alias_categories") or []
            # The alias category is filled by the caller, which
            # knows its own name; keep the list present here.
            kept_info["alias_categories"] = list(existing)

    for name in _order:
        info = built[name]
        if not isinstance(info, dict):
            continue
        if name == "singles_basket":
            # Separate one-leg codes, never one combined code:
            # a multi-leg basket set cannot duplicate a combined
            # slip, and that overlap stays disclosed. But each
            # basket leg is its own one-leg code claim, so a
            # basket leg identical to a kept one-leg combined
            # claim (Single Pick, Lottery) is the same code
            # under two names. The leg stays in the basket as
            # a named alias of the kept code, code_claim false
            # for that leg, so the basket keeps its singles
            # and no second code is claimed for the alias.
            legs = info.get("legs") or []
            if not legs:
                continue
            info["aliased_legs"] = []
            for leg in legs:
                key = frozenset({_booking_leg_key(leg)})
                if key in seen and seen[key] != name:
                    kept = seen[key]
                    info["aliased_legs"].append(
                        {"leg": leg, "alias_of": kept,
                         "canonical_category": kept,
                         "code_claim": False,
                         "alias_disclosure": (
                             "Alias of %s: identical leg set, "
                             "same code as the kept slip. This "
                             "is not a separate category claim."
                             % kept)})
                    kept_info = built.get(kept)
                    if isinstance(kept_info, dict):
                        kept_info["canonical_category"] = kept
                        kept_info["code_claim"] = True
                        kept_info["shared_identical_leg_set"] = True
                        cats = kept_info.get(
                            "alias_categories") or []
                        if name not in cats:
                            kept_info["alias_categories"] = (
                                list(cats) + [name])
                    _note = (
                        f"Identical to {kept}, alias of the kept "
                        "code, not booked separately")
                    if _note not in info.setdefault("notes", []):
                        info["notes"].append(_note)
                    if (name, kept) not in dups:
                        dups.append((name, kept))
                elif key not in seen:
                    seen[key] = name
            if not info["aliased_legs"]:
                info.pop("aliased_legs", None)
            continue
        legs = info.get("legs") or []
        if not legs:
            continue
        # A slip emptied as a duplicate can refill from its own
        # pool before the next dedup pass. Its old duplicate
        # markers describe the emptied slip, not the refilled
        # one, so clear them before judging the current legs.
        # This pass re-marks the slip below if the refilled set
        # is still an exact duplicate.
        if info.get("duplicate_of"):
            info["duplicate_of"] = None
            info.pop("duplicate_legs", None)
            for _field in ("alias_of", "canonical_category",
                           "alias_disclosure", "code_claim",
                           "shared_identical_leg_set"):
                info.pop(_field, None)
            if str(info.get("empty_reason") or "").startswith(
                    "identical leg set to "):
                info["empty_reason"] = None
            info["notes"] = [
                note for note in info.get("notes") or []
                if not (isinstance(note, str)
                        and note.startswith("Identical to ")
                        and note.endswith("not booked separately"))]
        key = _slip_leg_set(legs)
        if key in seen and name == "single_pick":
            # Single Pick identical to an earlier kept claim is
            # the same one-leg code under two names, never a
            # family exception: it stays as a named alias of
            # the kept code (Lottery by allocation priority),
            # code_claim false, minting no second code.
            kept = seen[key]
            _mark_alias(info, kept, legs)
            kept_info = built.get(kept)
            if isinstance(kept_info, dict):
                cats = kept_info.get("alias_categories") or []
                if name not in cats:
                    kept_info["alias_categories"] = (
                        list(cats) + [name])
            _note = (
                f"Identical to {kept}, alias of the kept code, "
                "not booked separately")
            if _note not in info.setdefault("notes", []):
                info["notes"].append(_note)
            dups.append((name, kept))
            continue
        if key in seen and name in family_products \
                and name in _empty_gate.CORE_CATEGORIES:
            _note = (
                f"Identical leg set to {seen[key]}, family product, "
                "booked separately under its own category (F-342)")
            if _note not in info.setdefault("notes", []):
                info["notes"].append(_note)
            continue
        if key in seen:
            kept = seen[key]
            _mark_alias(info, kept, legs)
            kept_info = built.get(kept)
            if isinstance(kept_info, dict):
                cats = kept_info.get("alias_categories") or []
                if name not in cats:
                    kept_info["alias_categories"] = (
                        list(cats) + [name])
            info["legs"] = []
            info["combined_odds"] = None
            info["joint_rates"] = slip_joint_rates(
                [], (info.get("category") or {}).get("build", {}).get(
                    "joint_input"))
            info.setdefault("notes", []).append(
                f"Identical to {kept}, not booked separately")
            info["empty_reason"] = (
                f"identical leg set to {kept}, not booked separately")
            dups.append((name, kept))
        else:
            seen[key] = name
    return dups


def _early_overnight_legs(verdicts=None):
    """The early-pass Overnight slip's legs, carried verbatim (F-260).

    Reads early_slips.json from the run folder (GOAT_RUN_DIR, falling
    back to the working directory — the daily cron runs
    build_report.py --slips-only with cwd=run_dir). Returns a list of
    leg dicts (copies, with early_pass_done=True set so the composite
    still excludes them — they belong to the early pass), or None when
    no early slip exists (the caller then falls back to the pool
    build). The legs are the early pass's own leg objects; the
    builder's _record computes combined odds from them.
    """
    for base in (os.environ.get("GOAT_RUN_DIR"), os.getcwd()):
        if not base:
            continue
        path = os.path.join(base, "early_slips.json")
        if not os.path.exists(path):
            continue
        try:
            with open(path) as f:
                doc = json.load(f)
        except (OSError, ValueError):
            return None
        for s in doc.get("slips") or []:
            if (s.get("category") or s.get("name")) == "Overnight":
                legs = s.get("legs") or []
                if not legs:
                    return None
                # Dead-leg conversion (14 Dec 2026): early legs
                # converted to NO_BET kicked_off on a revised
                # board must not ride the carried Overnight slip
                # into validator R26 / booking. Already booked
                # under the standing early code; never re-booked.
                no_bet_ids = {v.get("eventId") for v in verdicts or []
                              if isinstance(v, dict)
                              and (v.get("verdict") == "NO_BET"
                                   or _gate_false(v))}
                carried = []
                for leg in legs:
                    if leg.get("eventId") in no_bet_ids \
                            or _gate_false(leg):
                        continue
                    leg = dict(leg)
                    leg["early_pass_done"] = True
                    carried.append(leg)
                return carried
        return None
    return None


def _early_overnight_code():
    """The already-booked Overnight code from early_codes.json in the
    run folder, or None. Used only to reference the standing code in
    the Overnight empty/short reason — never to book."""
    for base in (os.environ.get("GOAT_RUN_DIR"), os.getcwd()):
        if not base:
            continue
        path = os.path.join(base, "early_codes.json")
        if not os.path.exists(path):
            continue
        try:
            with open(path) as f:
                doc = json.load(f)
        except (OSError, ValueError):
            return None
        for s in doc.get("slips") or []:
            if isinstance(s, dict) and (s.get("category") or s.get(
                    "name")) in ("Overnight", "overnight") and s.get("code"):
                return s["code"]
        codes = doc.get("codes") or {}
        return codes.get("Overnight") or codes.get("overnight")
    return None


def _empty_reason_and_counts(name, info, verdicts, eligible, ineligible):
    """(empty_reason, pool_counts) for one built category. Every
    category carries pool counts; an empty category carries a real
    reason with counts, never a generic placeholder when the cause
    is known."""
    selections = [v for v in verdicts
                  if isinstance(v, dict)
                  and v.get("verdict") == "SELECTION"]
    counts = {"fixtures": len(verdicts), "selections": len(selections),
              "eligible": len(eligible),
              "qualified": info.get("qualified"),
              "legs": len(info.get("legs") or [])}
    if info.get("legs"):
        return None, counts
    if name == "xg_10":
        _ok, _reason, _counts = xg_coverage_gate(verdicts, eligible)
        counts.update(_counts)
        return _reason, counts
    if name == "overnight":
        early = [v for v in verdicts if isinstance(v, dict)
                 and v.get("early_pass_done")]
        early_sel = [v for v in early if v.get("verdict") == "SELECTION"]
        counts.update({"early_fixtures": len(early),
                       "early_selections": len(early_sel)})
        code = _early_overnight_code()
        if code:
            return ("%d early fixture(s), %d early selection(s); "
                    "already booked under standing code %s, never "
                    "re-booked" % (len(early), len(early_sel), code)), counts
        reasons = {}
        early_ids = {v.get("eventId") for v in early}
        for v, reason in ineligible:
            if v.get("eventId") in early_ids:
                reasons[reason] = reasons.get(reason, 0) + 1
        detail = ("; early ineligible: " + ", ".join(
            "%s=%d" % kv for kv in sorted(reasons.items()))) if reasons \
            else ""
        return ("%d early fixture(s), %d early selection(s) on the "
                "main board; no standing Overnight code recorded, so "
                "early slip empty%s"
                % (len(early), len(early_sel), detail)), counts
    if name == "corners_10" and not corners_flag_on():
        counts["corners_flag"] = "OFF"
        return ("corners flag OFF or proof bar unrecorded/unmet: "
                "Corners Rush 10 not built, 0 legs; no corners-family "
                "leg on any slip until both clear"), counts
    if name in ("corners_10", "match_result_10", "halves_10"):
        senior = sum(1 for v in eligible if not v.get("early_pass_done")
                     and not is_nonsenior_leg(v))
        counts["senior_eligible"] = senior
        # The build shortfall carries the counted drop reasons.
        # Prefer it: the generic text below once claimed no
        # positive-edge best line on a board with 62 corners
        # best lines, 32 positive edge (19 Dec 2026).
        if info.get("shortfall"):
            return info["shortfall"], counts
        return ("0 candidate leg(s): no %s best line or "
                "final selection among %d senior eligible fixture(s)"
                % (name.replace("_10", "").replace("_", " "), senior)), counts
    if name == "nonsenior":
        ns = sum(1 for v in selections if is_nonsenior_leg(v))
        counts["nonsenior_selections"] = ns
        return ("0 eligible non-senior leg(s) from %d non-senior "
                "selection(s)" % ns), counts
    qualified = info.get("qualified")
    if isinstance(qualified, int) and qualified > 0:
        # Qualified legs existed but none shipped: say so and
        # name why (overlap, contract, fence), never claim an
        # empty pool that was not empty (20 Dec 2026).
        detail = info.get("shortfall") or "; ".join(
            str(n) for n in (info.get("notes") or []))
        reasons = {}
        for exc in info.get("exclusions") or []:
            key = str((exc or {}).get("reason") or "unknown")
            reasons[key] = reasons.get(key, 0) + 1
        if reasons:
            detail = (detail + "; " if detail else "") + \
                "exclusions: " + ", ".join(
                    "%s=%d" % kv for kv in sorted(reasons.items()))
        return ("%d qualified leg(s) but 0 shipped%s; ships "
                "empty, never padded"
                % (qualified,
                   (": " + detail) if detail else "")), counts
    shortfall = info.get("shortfall")
    qualified = info.get("qualified")
    if isinstance(qualified, (int, float)) and qualified > 0:
        detail = shortfall or (
            "every qualified leg was excluded after ranking by "
            "the slip contract, overlap cap or a later fence")
        return ("%d qualified leg(s) but 0 shipped: %s"
                % (qualified, detail)), counts
    if shortfall:
        return shortfall, counts
    return ("0 qualified leg(s) from %d eligible selection(s)"
            % len(eligible)), counts


def empty_slip_summary(built):
    """Board-level empty-slip count, rate and warning.

    Empty is honest when the gates fail and slips are never
    padded to fill. What must never happen is a mostly empty
    board passing silently (20 Dec 2026: 17 of 27 categories
    empty, found by Peter, not by the gate). The summary names
    the rate and every empty category; run_checklist fails
    unnamed empties and warns loudly over half empty."""
    built = built or {}
    empty = [name for name, info in built.items()
             if not (info or {}).get("legs") and not (
                 name == "singles_basket"
                 and any((single or {}).get("legs")
                         for single in (info or {}).get(
                             "singles") or []))]
    unnamed = [name for name in empty
               if not str((built[name] or {}).get(
                   "empty_reason") or "").strip()]
    total = len(built)
    rate = (len(empty) / total) if total else 0.0
    warning = None
    if empty:
        warning = ("%d of %d slip categories empty (%.0f%%): %s. "
                   "Empty slips ship with their named reason and "
                   "no code; they are never padded."
                   % (len(empty), total, rate * 100.0,
                      ", ".join(empty)))
    return {"total": total, "empty": len(empty),
            "empty_rate": round(rate, 4),
            "empty_categories": empty,
            "empty_core_categories": [
                name for name in empty
                if name in _empty_gate.CORE_CATEGORIES],
            "empty_optional_categories": [
                name for name in empty
                if name in _empty_gate.OPTIONAL_CATEGORIES],
            "unnamed_empty": unnamed,
            "warning": warning}


# F-333: halves super-family concentration guard. Fresh board 11 Dec:
# halves+both_halves 36/51 selections (70.6%), Top 5 5/5, Defensible
# 9/10. Correlated-theme exposure: many legs driven by one model
# basis behave as one oversized position when that basis is wrong.
# Interim cap 35% on generic slips (family-specific Halves slip and
# the labelled Lottery exempt; band composites inherit Lottery).
# Excess halves legs swap for the best eligible non-halves leg with
# non-negative value, else drop — never pad with negative value and
# never force a diversity quota into selections themselves.
HALVES_SUPERFAMILY = ("halves", "both_halves", "second_half_goals")
HALVES_MAX_SHARE = 0.35
# Every non-lottery slip except the family-specific Halves slip
# itself (100% halves by definition, named as such).
HALVES_GUARD_EXEMPT = ("lottery_ticket", "halves_10", "overnight",
                       "singles_basket",
                       "xg_10", "corners_10", "match_result_10",
                       "goal_rush", "clean_sheet")
RAW_EDGE_QUARANTINE_PTS = 10.0
# Family calibration haircuts (pts) live in family_calibration.py
# (F-358 Slice 5 P1): partial pooling gap*n/(n+100), 11 Dec prior
# folded with the 13 Dec scored board, no-relax on one day, plus
# sub-market surcharges (Away team totals, Both Halves measured-
# data requirement, weak-evidence DC/DNB, Draw Or Over
# overconfidence). Ranking-only; see that module for evidence.
# Fallback table = F-358 base values, used only if the sibling
# module is absent (partial landing); surcharges then read 0.
FAMILY_HAIRCUT_PTS = (
    dict(_family_calibration.FAMILY_HAIRCUT_PTS)
    if _family_calibration is not None else {
        "halves": 6.1, "both_halves": 6.1, "second_half_goals": 6.1,
        "corners": 12.6, "team_totals": 5.3, "totals": 2.1,
        "asian_handicap": 1.8, "1x2": 1.5, "btts": 1.0,
        "draw_no_bet": 1.4, "double_chance": 1.1,
    })


def family_haircut_pts(v):
    if _family_calibration is not None:
        return _family_calibration.family_haircut_pts(
            v, is_halves_leg=_is_halves_leg(v))
    fam = v.get("market_family") or v.get("family")
    if fam in FAMILY_HAIRCUT_PTS:
        return FAMILY_HAIRCUT_PTS[fam]
    if _is_halves_leg(v):
        return FAMILY_HAIRCUT_PTS["halves"]
    return 0.0


def _claimed_edge_pts(v):
    """Raw edge for haircut/quarantine judging, in points.

    The larger of raw_edge and claimed_raw_edge_pts: on a
    Tier 1 synthetic leg raw_edge is the c_hat value edge,
    while the claim that was made is p_model minus p_market,
    and neither number may hide the other past the line."""
    values = [x for x in (_num(v.get("raw_edge")),
                          _num(v.get("claimed_raw_edge_pts")))
              if x is not None]
    return max(values) if values else None


def haircut_copy(v):
    """Copy with family haircut applied to ranking/gate edges.
    Originals preserved under family_haircut; verdict untouched."""
    h = family_haircut_pts(v)
    # F-333 quarantine as ranking demotion: claimed raw edge past
    # 10pts is penalised point-for-point (dose-response ROI
    # -31.2% halves / -36.2% non-halves at 15pts+), not hard
    # exclusion, which emptied band slips on replay boards.
    excess = max(0.0, (_claimed_edge_pts(v) or 0)
                 - RAW_EDGE_QUARANTINE_PTS)
    h = h + excess
    if not h:
        return v
    c = copy.deepcopy(v)
    c["family_haircut"] = {"pts": h,
                           "value_edge_before": _num(v.get("value_edge")),
                           "raw_prob_before": _num(v.get("raw_prob"))}
    if _family_calibration is not None:
        # F-358: component breakdown so slips.json alone shows
        # which surcharge (away/both-halves-data/weak/draw-or-over)
        # demoted the leg.
        c["family_haircut"]["breakdown"] = (
            _family_calibration.haircut_breakdown(
                v, is_halves_leg=_is_halves_leg(v)))
    # F-339: haircut demotes RANKING edge only. Mutating raw_prob
    # broke R19, mutating score_breakdown.edge broke R22 combined
    # recomputation, mutating value_edge falsified the claimed edge.
    base = _edge_of(v)
    c["ranking_edge"] = round(base - h, 2) if _num(base) is not None else None
    return c


def haircut_pts(v):
    """Family haircut + claimed-edge-over-10 excess (F-333/F-351)."""
    excess = max(0.0, (_claimed_edge_pts(v) or 0)
                 - RAW_EDGE_QUARANTINE_PTS)
    return family_haircut_pts(v) + excess


def haircut_ranking_edge(v):
    """The C-plus ranking edge: base ranking edge minus haircut.

    Generic legs rank on ranking_edge / combined_score_labelled
    (board_gate sets both to the labelled score); family best-line
    and Tier 1 synthetic legs rank on their own value_edge, which
    differs from the verdict selection's. A leg already carrying a
    family_haircut record has the haircut inside ranking_edge, so
    it is never subtracted twice. None when no base edge exists.
    """
    if not isinstance(v, dict):
        return None
    ranking_edge = _num(v.get("ranking_edge"))
    if isinstance(v.get("family_haircut"), dict) and ranking_edge is not None:
        return ranking_edge
    sourced = str(v.get("sourced_from") or "")
    if sourced.startswith("family_") or sourced == "tier1_calibrated_pool":
        base = _num(v.get("value_edge"))
        if base is None:
            base = ranking_edge
    elif ranking_edge is not None:
        base = ranking_edge
    else:
        # F-354: the base is the edge the pool actually ranked by
        # (_edge_of: score_breakdown.edge / value_edge), NOT
        # combined_score_labelled. The labelled-score base made the
        # checklist recompute a different order than the builder
        # built and FAIL 8 correctly built slips on 13 Dec.
        base = _edge_of(v)
    if base is None:
        return None
    return round(base - haircut_pts(v), 4)


def cplus_rank_key(v, category=None):
    """C-plus slip rank (F-350/F-351): penalty tier first (clean
    before labelled, 25 pts per gate label), then doctrine EV
    lower-bound (14 Dec audit; lottery exempt), then haircut
    ranking edge descending, then stamped lower-bound EV descending
    (audit live 14 Dec 2026: the bound breaks edge ties; a leg with
    no bound stamped ranks as the worst bound, -1; kill switch
    GOAT_AUDIT_LB_RANKING=0 stops the stamp upstream, so every leg
    ties at -1 here), then labelled score, kickoff, eventId.
    Labels rank, never block."""
    edge = haircut_ranking_edge(v)
    lb_ev = _num(v.get("lb_ev"))
    return (penalty_pts(v), *_ev_prefix(v, category),
            -(edge if edge is not None else -999.0),
            -(lb_ev if lb_ev is not None else -1.0),
            -labelled_score(v),
            str(v.get("kickoff_wat") or ""),
            str(v.get("eventId") or ""))


def _best40_probability_key(v):
    """GOAT and Arbiter Best 40 order, as best40_builder ranks.

    Probability first, ties by recorded edge, kickoff, event
    identity. A leg with no probability ranks last, never on a
    borrowed score.
    """
    prob = _num(v.get("probability"))
    if prob is None:
        confidence = _num(v.get("confidence"))
        prob = confidence / 100.0 if confidence is not None else None
    edge = _num(v.get("edge"))
    if edge is None:
        odds = _num(v.get("odds"))
        edge = prob * odds - 1.0 \
            if prob is not None and odds is not None else 0.0
    kickoff = v.get("kickoff_wat") or v.get("kickoff") or ""
    return (-(prob if prob is not None else -1.0), -edge,
            str(kickoff), str(v.get("eventId")
                               or v.get("event_id") or ""),
            str(v.get("market") or ""),
            str(v.get("specifier") or ""),
            str(v.get("outcome") or ""))


def _best40_oracle_key(v):
    """Oracle Best 40 order, as best40_builder ranks.

    Data tier, story strength percentile inside its family,
    stats chance, event identity; fallback data tier, stats
    chance, delta. Probability is never substituted. The
    percentile is the stamp best40_builder writes when it
    ranks the pool, because it depends on the whole family.
    A leg missing rank fields ranks last in its tier shape,
    so a checklist order check fails it in place instead of
    dressing it in the final selection score.
    """
    tier = _num(v.get("data_tier"))
    pct = _num(v.get("story_strength_percentile"))
    p_stats = _num(v.get("p_stats"))
    delta = _num(v.get("delta_p"))
    identity = (str(v.get("eventId") or v.get("event_id") or ""),
                str(v.get("market") or ""),
                str(v.get("specifier") or ""),
                str(v.get("outcome") or ""))
    tier = int(tier) if tier is not None else 10 ** 9
    if pct is not None:
        return (tier, 0, -pct,
                -(p_stats if p_stats is not None else -1.0),
                0.0, *identity)
    return (tier, 1, 0.0,
            -(p_stats if p_stats is not None else -1.0),
            -(delta if delta is not None else -2.0),
            *identity)


def category_rank_key(cat, v, phase4=None):
    """The exact order a category's legs are built in (F-354).

    Single home for builder final sort AND checklist slip-build:
    three_odds calibrated_p, 100/1000 story_conviction, family
    best-line penalty-then-value-edge, Best 40 rows in the order
    best40_builder ranks them, everything else C-plus
    penalty-then-haircut-edge. The checklist previously verified
    every category against the C-plus key alone, which the
    story_conviction and family slips never claimed to follow.
    Best 40 rank keys fell into the legacy labelled-score branch
    until 2 Jan 2027, so the final sort destroyed the Oracle
    rank and probability orders the builder had just built, and
    replay2 slip-build failed all four populated Best 40 rows.
    """
    if not isinstance(v, dict):
        return None
    build = (cat or {}).get("build") or {}
    rk = _effective_rank_key(cat, phase4) if cat else "edge"
    if rk == "oracle_rank":
        return _best40_oracle_key(v)
    if rk == "probability":
        return _best40_probability_key(v)
    if rk == "hybrid_oracle_goat":
        # Oracle best 20 in Oracle rank order, then GOAT best
        # 20 by probability. No cross engine number compares.
        engine = str(v.get("engine_origin") or v.get("engine")
                     or "")
        if engine == "oracle":
            return (0, _best40_oracle_key(v))
        return (1, _best40_probability_key(v))
    if rk == "weaker_probability":
        goat = _num(v.get("goat_probability"))
        oracle = _num(v.get("oracle_probability"))
        weaker = _num(v.get("weaker_probability"))
        if weaker is None and goat is not None \
                and oracle is not None:
            weaker = min(goat, oracle)
        mean = _num(v.get("mean_probability"))
        if mean is None and goat is not None \
                and oracle is not None:
            mean = (goat + oracle) / 2.0
        edge = _num(v.get("edge"))
        if edge is None:
            prob, odds = _num(v.get("probability")), \
                _num(v.get("odds"))
            edge = prob * odds - 1.0 \
                if prob is not None and odds is not None else 0.0
        return (-(weaker if weaker is not None else -1.0),
                -(mean if mean is not None else -1.0), -edge,
                str(v.get("kickoff_wat") or v.get("kickoff")
                    or ""),
                str(v.get("eventId") or v.get("event_id") or ""),
                str(v.get("market") or ""),
                str(v.get("specifier") or ""),
                str(v.get("outcome") or ""))
    if rk == "calibrated_p":
        # Delivered Tier 1 legs carry c_hat as confidence.
        _chat = _num(v.get("c_hat"))
        if _chat is None and v.get("sourced_from") == "tier1_calibrated_pool":
            _chat = _num(v.get("confidence"))
        return (-(_chat or _num(v.get("p_model_pct"))
                  or _num(v.get("raw_prob")) or 0.0),
                str(v.get("kickoff_wat") or ""),
                str(v.get("eventId") or ""))
    if rk == "confidence":
        return (penalty_pts(v), *_ev_prefix(v, (cat or {}).get("name")),
                -_confidence_of(v), -_edge_of(v),
                str(v.get("kickoff_wat") or ""),
                str(v.get("eventId") or ""))
    if rk == "story_conviction":
        conv = _story_conviction_key(v)
        pen = penalty_pts(v)
        ev = _ev_prefix(v, (cat or {}).get("name"))
        if conv is None:
            return (pen, *ev, 1, 0.0, 0.0, 0.0, 0.0,
                    -(_num(v.get("raw_prob")) or 0.0),
                    str(v.get("kickoff_wat") or ""),
                    str(v.get("eventId") or ""))
        return (pen, *ev, 0, -conv[0], -conv[1], -conv[2], -conv[3],
                str(v.get("kickoff_wat") or ""),
                str(v.get("eventId") or ""))
    if rk not in ("edge", "story_conviction", "calibrated_p",
                  "confidence"):
        # Legacy combined_score (flag OFF) and any locked-out key
        # (sharp_edge, D-13): the builder fill ranker _rank_combined
        # is penalty tier first, then doctrine EV prefix, then
        # labelled score (5509dbb, 14 Dec 2026; C-plus cleanest-
        # first). The final-sort/checklist key must be that exact
        # order -- labelled-score alone re-sorted labelled legs
        # ahead of clean legs the fill had ranked first (F-354).
        return (penalty_pts(v),
                *_ev_prefix(v, (cat or {}).get("name")),
                -labelled_score(v),
                -(_num(v.get("raw_prob")) or 0.0),
                str(v.get("kickoff_wat") or ""),
                str(v.get("eventId") or ""))
    if build.get("best_line_families") and rk == "edge":
        return (penalty_pts(v), *_ev_prefix(v, (cat or {}).get("name")),
                -(_num(v.get("value_edge")) or 0.0),
                -labelled_score(v),
                str(v.get("kickoff_wat") or ""),
                str(v.get("eventId") or ""))
    return cplus_rank_key(v, (cat or {}).get("name"))


def sort_slip_legs(name, legs, cfg=None):
    """Legs in the category's rank order (presentation contract)."""
    if cfg is None:
        cfg = load_config()
    cat = next((c for c in cfg.get("categories") or []
                if c.get("name") == name), None)
    _DOCTRINE_CATEGORY[0] = name
    try:
        return sorted(legs or [], key=lambda v: category_rank_key(cat, v))
    finally:
        _DOCTRINE_CATEGORY[0] = None


def _is_halves_leg(leg):
    if (leg.get("market_family") in HALVES_SUPERFAMILY
            or leg.get("family") in HALVES_SUPERFAMILY):
        return True
    market = str(leg.get("market") or "")
    return ("Half" in market or "Halves" in market)


def halves_share(legs):
    legs = legs or []
    if not legs:
        return 0.0
    return sum(1 for l in legs if _is_halves_leg(l)) / len(legs)


def apply_halves_guard(built, eligible, cfg=None):
    """Cap halves+both_halves at HALVES_MAX_SHARE on generic slips.
    Mutates built; returns action/warning lines for the board face."""
    lines = []
    pool = sorted(
        [haircut_copy(v) for v in eligible or []
         # D-17: guard replacements obey senior routing too; the
         # unfiltered pool swapped non-senior legs onto generic
         # slips (7 Dec replay: U21 leg on hundred_odds).
         if not _gate_false(v)
         and not _is_halves_leg(v) and not is_nonsenior_leg(v)
         and not v.get("early_pass_done")
         and slip_admission(v, cfg, None)[0]],
        key=lambda v: (penalty_pts(v),
                       -(_num(v.get("ranking_edge")) or 0)))
    # Raw-edge quarantine applies at ranking/eligibility (pool
    # above and eligible_legs_v2), never by dropping built legs:
    # post-build removal breaks band floors and dedup identity.
    for name in [n for n in built if n not in HALVES_GUARD_EXEMPT]:
        slip = built.get(name)
        if not slip or not slip.get("legs"):
            continue
        legs = slip["legs"]
        cap = max(1, math.ceil(HALVES_MAX_SHARE * len(legs)))
        halves = [l for l in legs if _is_halves_leg(l)]
        if len(halves) <= cap:
            continue
        excess = sorted(halves,
                        key=lambda l: (_num(l.get("value_edge")) or 0))
        excess = excess[:len(halves) - cap]
        on_ids = {l.get("eventId") for l in legs}
        swapped = dropped = kept_for_band = 0
        _cat = next((c for c in (cfg or {}).get("categories") or []
                     if c.get("name") == name), None)
        _band = odds_target_band(_cat)
        band_floor = _band[0] if _band else None
        for leg in excess:
            # Clean gate (16 Dec soften): a guard replacement must
            # pass the same clean test as the leg it replaces;
            # admission gate: a guard replacement must pass slip
            # admission (clean gate, coherence, Lottery fence).
            repl = next((v for v in pool
                         if v.get("eventId") not in on_ids
                         and _leg_filters_ok(
                             v, ((_cat or {}).get("build") or {}
                                 ).get("filters"))
                         and (_parity is None
                              or _parity.slip_admission_ok(name, v))), None)
            idx = legs.index(leg)
            trial = list(legs)
            if repl is not None:
                trial[idx] = repl
            else:
                kept_for_band += 1
                continue  # C-plus: slips fill; guard never empties a leg with no replacement
            # Guard never breaks a reached band floor: keep the
            # leg (concentration warning below still fires).
            if (band_floor and combined_odds(legs) >= band_floor
                    and combined_odds(trial) < band_floor):
                kept_for_band += 1
                continue
            legs[:] = trial
            on_ids.discard(leg.get("eventId"))
            if repl is not None:
                on_ids.add(repl.get("eventId"))
                swapped += 1
            else:
                dropped += 1
        # F-339: re-sort by the category's configured rank_key after
        # guard swaps (checklist slip-build FAIL 12 Dec: edge-ranked
        # slips were re-sorted by story_conviction tuples).
        _rank = None
        if isinstance(cfg, dict):
            for _cat in cfg.get("categories") or []:
                if isinstance(_cat, dict) and _cat.get("name") == name:
                    _rank = _cat.get("rank_key")
                    break
        if _rank == "calibrated_p":
            legs.sort(key=lambda l: -(_num(l.get("c_hat"))
                                      or _num(l.get("raw_prob")) or 0))
        else:
            # F-351: C-plus rank keys (penalty tier, then haircut
            # ranking edge) -- the pre-C-plus story_conviction /
            # printed-edge resort broke cleanest-first order.
            legs.sort(key=cplus_rank_key)
        slip["combined_odds"] = combined_odds(legs)
        note = ("halves guard (F-333): %s halves+both_halves capped "
                "at %.0f%% (%d swapped for non-halves, %d dropped, "
                "%d kept to hold band floor, no negative-value pad)"
                % (name, 100 * HALVES_MAX_SHARE, swapped, dropped,
                   kept_for_band))
        slip.setdefault("notes", []).append(note)
        lines.append(note)
    for name, slip in built.items():
        legs = (slip or {}).get("legs") or []
        if len(legs) >= 4 and halves_share(legs) > HALVES_MAX_SHARE:
            lines.append(
                "Concentration warning: %s is %.0f%% halves+both_halves "
                "(%d/%d legs), over the %.0f%% guard — one model basis "
                "drives this slip" % (name, 100 * halves_share(legs),
                                      sum(1 for l in legs
                                          if _is_halves_leg(l)),
                                      len(legs), 100 * HALVES_MAX_SHARE))
    return lines




def drop_unshippable_legs(out, verdicts, cfg=None):
    """Final proof/R25 fence (16 Dec 2026 rebuild).

    Guard swaps (halves, handicap cap, direction caps) run after the
    record gate and reintroduced Double Chance verdicts without
    structured p_win/p_draw onto Lottery/twenty slips (validator R25
    FAIL). No slip ships a proof-missing leg (ev_value missing or
    push split unknown, R31) or a leg whose verdict is
    R25-unstructured, whatever path assembled it. Drops are noted;
    the slip ships short, never padded here.

    One exemption, the same as the record gate: the carried
    Overnight record (early_pass_done legs) is already booked by
    the early pass and cannot be unbooked, so it ships verbatim
    as the labelled record (F-260). Fencing it emptied the slip
    whenever an early DNB leg carried no p_win/p_draw. Fresh
    Overnight pool legs carry no early_pass_done and stay fenced.
    """
    if _parity is None:
        return out
    by_id = {v.get("eventId"): v for v in verdicts or []
             if isinstance(v, dict)}
    for name, info in (out or {}).items():
        legs = info.get("legs") or []
        if not legs:
            continue
        kept = []
        dropped = 0
        for leg in legs:
            if name == "overnight" and leg.get("early_pass_done"):
                kept.append(leg)
                continue
            verdict = by_id.get(leg.get("eventId")) or leg
            if name == "overnight" and leg.get("early_pass_done"):
                # Carried early-pass record: already booked, cannot
                # be unbooked, ships labelled (same exception as
                # the record gate).
                kept.append(leg)
            elif _parity.shippable_proof_ok(leg) and \
                    _parity.verdict_r25_ok(verdict):
                kept.append(leg)
            else:
                dropped += 1
        if not dropped:
            continue
        info["legs"] = kept
        info["combined_odds"] = combined_odds(kept) if kept else None
        if cfg is not None:
            disp, renamed, rnote = achieved_display_name(
                name, info["combined_odds"], cfg, n_legs=len(kept))
            info["display_name"] = disp
            info["renamed"] = renamed
            if renamed and rnote:
                info.setdefault("notes", []).append(rnote)
        info.setdefault("notes", []).append(
            "proof/R25 final fence: %d leg(s) dropped "
            "(proof-missing or R25-unstructured verdict)" % dropped)
    return out



def funnel_census(verdicts, eligible, built, cfg=None,
                  board_type="main"):
    """Survival census across every seam, with named alarms.

    Fixtures, selections, eligible, clean qualified, then per
    category candidates, legs shipped and fixtures covered.
    Alarms print in the census and on the checklist. An alarm
    withholds nothing by itself. Existing gates keep their own
    verdicts. The census exists because on 24 Dec 2026 the
    board passed release while clean survival was 19 of 46
    eligible, expected goals was zero on every fixture, corner
    markets existed on one kicked-off fixture, and family
    categories shipped empty or short beside positive priced
    family legs. Nobody owned the product of the survival
    rates. This counts it on every build."""
    rows = [v for v in verdicts or [] if isinstance(v, dict)]
    selections = [v for v in rows if v.get("verdict") == "SELECTION"]
    eligible = [v for v in eligible or [] if isinstance(v, dict)]
    built = built or {}
    cats = {c["name"]: c for c in (cfg or {}).get("categories") or []}

    def _clean_qualified(leg):
        if _parity is None:
            return not leg.get("thin_data")
        _parity.ensure_lb_fields(leg)
        # Clean qualified here means at or above the former
        # clean floor. Since 24 Dec 2026 below the floor still
        # ships labelled, and this count is the funnel alarm
        # that shows how much of the pool needed the label.
        return bool(_parity.slip_admission_ok("banker_treble", leg)
                    and _parity.shippable_proof_ok(leg)
                    and not _parity.below_clean_floor(leg))

    # Clean survival is measured on the senior main-run
    # universe the clean categories draw from. Counting
    # non-senior and early legs in the numerator hid the
    # 24 Dec 2026 collapse behind a one-half share.
    senior_eligible = [v for v in eligible
                       if not v.get("early_pass_done")
                       and not is_nonsenior_leg(v)]
    clean_qualified = sum(
        1 for v in senior_eligible if _clean_qualified(v))

    def _positive_priced(name):
        cat = cats.get(name) or {}
        sources = _family_sources(cat)
        if not sources and name in EVALUATED_POOL_CATEGORIES:
            sources = None  # every evaluated family
        elif not sources:
            return None
        count, seen = 0, set()
        for v in selections:
            fams = sources or sorted(
                (v.get("evaluated_families") or {}).keys())
            for fam in fams:
                for line, _best in _priced_evaluated_lines(v, fam):
                    if (_num(line.get("value_edge")) or 0.0) <= 0:
                        continue
                    key = (str(v.get("eventId") or ""), fam,
                           str(line.get("market_id") or ""),
                           str(line.get("specifier") or ""),
                           str(line.get("outcome") or ""))
                    if key in seen:
                        continue
                    seen.add(key)
                    count += 1
        return count

    per_category = {}
    covered = set()
    for name, info in built.items():
        legs = (info or {}).get("legs") or []
        fixtures = {str(l.get("eventId") or "") for l in legs
                    if isinstance(l, dict) and l.get("eventId")}
        covered |= fixtures
        per_category[name] = {
            "candidates": (info or {}).get("qualified"),
            "legs_shipped": len(legs),
            "fixtures_covered": len(fixtures),
            "combined_odds": (info or {}).get("combined_odds"),
            "empty_reason": (info or {}).get("empty_reason"),
            "tier1_pool_proof": (info or {}).get(
                "tier1_pool_proof"),
            "positive_priced_family_legs": _positive_priced(name),
        }

    def _xg_value(v):
        if str(v.get("xg_kind") or "").lower() in ("", "none"):
            return None
        home, away = _num(v.get("xg_w_home")), _num(v.get("xg_w_away"))
        if home is None or away is None or home + away <= 0:
            return None
        return round(home + away, 4)

    built_legs = [l for info in built.values()
                  for l in (info or {}).get("legs") or []
                  if isinstance(l, dict)]

    def _field(values):
        present = [x for x in values if x is not None]
        return {"present": len(present),
                "distinct": len(set(present)),
                "total": len(rows)}

    defining = {
        "xg": _field([_xg_value(v) for v in rows]),
        "combined_xg": _field(
            [_num(v.get("combined_xg")) or _xg_value(v)
             for v in rows]
            + [_num(l.get("combined_xg")) for l in built_legs]),
        "attack_rating": _field(
            [_num(v.get("attack_rating"))
             if _num(v.get("attack_rating")) is not None
             else _num(v.get("attack")) for v in rows]
            + [_num(l.get("attack_rating")) for l in built_legs]),
        "corner_markets": _field([
            1 if _priced_evaluated_lines(v, "corners") else None
            for v in rows]),
    }

    alarms = []
    if senior_eligible and clean_qualified * 2 < len(
            senior_eligible):
        alarms.append(
            "FUNNEL ALARM clean survival: %d clean qualified of "
            "%d senior eligible, under half. The fences between "
            "eligibility and clean slips are eating the board."
            % (clean_qualified, len(senior_eligible)))
    for field in ("xg", "corner_markets"):
        rec = defining[field]
        if rows and rec["present"] == 0:
            alarms.append(
                "FUNNEL ALARM defining field %s is zero or "
                "absent on all %d fixtures. A category defined "
                "on it cannot fill." % (field, len(rows)))
    for field, rec in defining.items():
        if rec["present"] >= 8 and rec["distinct"] <= 1:
            alarms.append(
                "FUNNEL ALARM defining field %s is constant "
                "across %d fixtures. The feed is dead or the "
                "value is a prior, not a measurement."
                % (field, rec["present"]))
    for name, rec in per_category.items():
        positive = rec["positive_priced_family_legs"]
        if rec["legs_shipped"] == 0 and positive:
            alarms.append(
                "FUNNEL ALARM category %s shipped empty while "
                "%d positive priced family leg(s) exist in the "
                "evaluated families. Empty reason: %s"
                % (name, positive,
                   rec["empty_reason"] or "none recorded"))
    # Macro floors (Peter, 23 Dec 2026): main-board fill,
    # empty, distinct, 3 odds and markets-scored floors ride
    # in this census so slips.json and the soft checklist item
    # print every breach with its fix item. Markets scored is
    # unproven here because the scored-share census is built
    # at report time; the release census judges it from that
    # record. A breach never withholds by itself.
    import funnel_census as _macro_census
    macro = _macro_census.macro_floors({
        "board_type": board_type,
        "slips": [{"category": name,
                   "legs": (info or {}).get("legs") or [],
                   "singles": (info or {}).get("singles") or [],
                   "code": (info or {}).get("code"),
                   "code_verified": (info or {}).get(
                       "code_verified")}
                  for name, info in built.items()]})
    for breach in macro["breaches"]:
        alarms.append(
            "MACRO FLOOR ALARM %s: %s; %s; never withholds "
            "by itself"
            % (breach["code"], breach["message"],
               breach["fix_item"]))
    return {
        "fixtures": len(rows),
        "selections": len(selections),
        "eligible": len(eligible),
        "senior_eligible": len(senior_eligible),
        "clean_qualified": clean_qualified,
        "clean_survival_share": (
            round(clean_qualified / len(senior_eligible), 3)
            if senior_eligible else None),
        "fixtures_covered": len(covered),
        "per_category": per_category,
        "defining_fields": defining,
        "macro_floors": macro,
        "alarms": alarms,
        "withholds": False,
    }


def board_coverage(built, eligible_count=0):
    """Count unique fixtures, total legs, repetition ratio and
    identical leg set groups across built slips.

    Collapse is judged on core slips alone: optional categories,
    Lottery and Singles Basket are overlap-exempt, and counting their
    unique fixtures masked the 23 Dec 2026 collapse (28 unique
    overall, 17 clean, repetition above two). Collapse is true
    when at least ten eligible selections exist and clean unique
    coverage falls below one third of eligible selections, or
    clean legs repeat each fixture more than twice on average.
    """
    fixtures=set(); total=0; seen={}; identical=[]
    clean_fixtures=set(); clean_total=0; empty=[]
    for name,info in (built or {}).items():
        legs=info.get("legs") or []
        total+=len(legs)
        if not legs:
            empty.append(name)
        if name not in OVERLAP_EXEMPT:
            clean_total+=len(legs)
            clean_fixtures.update(
                str(leg.get("eventId") or "") for leg in legs)
        for leg in legs:
            fixtures.add(str(leg.get("eventId") or ""))
        if legs:
            key=_slip_leg_set(legs)
            if key in seen: identical.append([seen[key],name])
            else: seen[key]=name
    unique=len([f for f in fixtures if f])
    clean_unique=len([f for f in clean_fixtures if f])
    clean_ratio=(clean_total/clean_unique if clean_unique else 0.0)
    return {"unique_fixtures":unique,"total_legs":total,
            "repetition_ratio":(total/unique if unique else 0.0),
            "clean_unique_fixtures":clean_unique,
            "clean_total_legs":clean_total,
            "clean_repetition_ratio":clean_ratio,
            "empty_categories":empty,
            "identical_leg_sets":identical,
            "eligible_count":eligible_count,
            "collapse":bool(eligible_count>=10 and (
                clean_unique<eligible_count/3
                or (clean_total>=10 and clean_ratio>2.0)))}


# Overlap cap priority, coverage first (Peter order 17:10 WAT
# 21 December 2026): largest categories keep their legs before
# small slips spend fixture appearances, so a thin day does not
# read as the same few games repeated. Cap three unchanged.
# Larger slips ship short and are never padded.
OVERLAP_PRIORITY = ("long_100", "long_50", "bold_20", "bold_10",
                    "corners_10", "goal_rush", "steady_5",
                    "single_pick", "steady_2", "banker_treble",
                    "three_odds")
# Peter decision, 23 Dec 2026 18:22 WAT, extended 28 Dec 2026
# with the Best 40 five: the thirteen optional
# categories are exempt only from the three-appearance overlap
# cap. Lottery and Singles Basket keep their existing exemption.
# Exempt slips do not spend core appearances. Every other fence,
# including concentration caps and exact-duplicate dedup, binds.
OVERLAP_EXEMPT = _empty_gate.OVERLAP_EXEMPT_CATEGORIES


def apply_overlap_cap(built, cfg=None, eligible=None, verdicts=None):
    """Report fixture appearances across slips. Remove nothing.

    Peter authorised discarding the overlap cap as a fence on
    24 Dec 2026. Overlapping slips are views of one ranked
    pool, so a fixture may appear on more than three slips.
    This pass counts appearances, stamps an overlap report on
    every slip, prints the count in the notes, sorts each slip
    into category rank order, and returns an empty removal
    record for every category. Refilling short slips belongs
    to the Oracle distribution bridge later in the build,
    under every remaining fence. Exact duplicate slips are
    still named by the duplicate pass, which is a product
    identity rule and not an overlap cap."""
    counts = {}
    for info in (built or {}).values():
        for leg in (info or {}).get("legs") or []:
            event_id = str((leg or {}).get("eventId") or "")
            if event_id:
                counts[event_id] = counts.get(event_id, 0) + 1
    over_three = {event_id: count for event_id, count
                  in sorted(counts.items()) if count > 3}
    for name, info in (built or {}).items():
        legs = list((info or {}).get("legs") or [])
        if legs:
            try:
                info["legs"] = sort_slip_legs(name, legs, cfg)
            except Exception:  # noqa: BLE001 - report never breaks build
                info["legs"] = legs
        report = {
            "fence": False,
            "removals": 0,
            "max_appearances": max(counts.values()) if counts else 0,
            "fixtures_over_three": over_three,
            "appearances": {
                str(leg.get("eventId") or ""): counts.get(
                    str(leg.get("eventId") or ""), 0)
                for leg in legs if leg.get("eventId")},
        }
        info["overlap_report"] = report
        note = (
            "overlap report: the most repeated fixture appears "
            "on %d slip(s), %d fixture(s) appear on more than "
            "three slips, and no leg was removed for overlap"
            % (report["max_appearances"], len(over_three)))
        notes = info.setdefault("notes", [])
        # This pass runs more than once in a build. Replace the
        # earlier overlap line so the printed count always
        # describes the composition at the latest pass and the
        # note never duplicates with a stale count.
        notes[:] = [n for n in notes
                    if not str(n).startswith("overlap report:")]
        notes.append(note)
    # The old removal record shape stands: a category appears
    # only when legs were removed, with the count. Nothing is
    # ever removed now, so the record is empty.
    return {}
def restamp_final_honesty(built, cfg=None, consensus=None):
    """Honesty describes the final shipped composition.

    Honesty was stamped at build time, then overlap refill,
    dedup and contract exclusions changed leg counts, so the
    diagnostics could describe four legs on a six leg slip
    (23 Dec 2026). Restamp once after every composition change.
    """
    for name, info in (built or {}).items():
        if not isinstance(info, dict):
            continue
        legs = info.get("legs") or []
        if name == "singles_basket":
            # Printed order is the category rank order, as on
            # every other slip. Refill and contract passes
            # after the final sort disturb it, and this restamp
            # is the last composition pass, so sort here too.
            # Skipping singles failed the checklist rank check
            # on 25 December 2026.
            legs = sort_slip_legs(name, legs, cfg)
            info["legs"] = legs
            # Ten separate codes: no accumulator honesty figure
            # over the set may ever be quoted. The standard
            # honesty keys still ride on the slip, with the
            # accumulator fields named singles and empty, and
            # consensus screened per leg as on every slip.
            if _HONESTY_AVAILABLE:
                honesty = slip_honesty.honesty_for_slip(
                    name, legs, combined_odds=None,
                    consensus=consensus)
                honesty["acca_gap"] = {
                    "status": "singles", "n_legs": len(legs),
                    "claimed": None, "honest": None,
                    "implied_prob": None, "flag": False}
                honesty["robust_edge"] = {
                    "status": "singles", "dominated": False}
                honesty["flags"] = [
                    f for f in honesty.get("flags") or []
                    if f != "acca_gap"]
            else:
                honesty = {"slip": name, "status": "unavailable",
                           "acca_gap": {"status": "singles"},
                           "robust_edge": {"status": "singles"},
                           "consensus": {"status": "no_consensus",
                                         "legs": []},
                           "flags": []}
            honesty["status"] = "singles"
            honesty["n_legs"] = len(legs)
            info["honesty"] = honesty
            continue
        if _HONESTY_AVAILABLE:
            honesty = slip_honesty.honesty_for_slip(
                name, legs,
                combined_odds=info.get("combined_odds"),
                consensus=consensus)
        else:
            honesty = {"slip": name, "status": "unavailable"}
        honesty["n_legs"] = len(legs)
        info["honesty"] = honesty
        if legs:
            info["legs"] = sort_slip_legs(name, legs, cfg)
    return built


def _restamp_shortfall_notes(built):
    """Restamp shortfall counts from the final leg count.

    A contract or fence change after the shortfall note was
    written must never leave a stale leg count on the board.
    The wording and the reason stay exactly as recorded; only
    the shipped count is brought up to date."""
    import re as _re
    for info in (built or {}).values():
        if not isinstance(info, dict):
            continue
        final = len(info.get("legs") or [])
        for field in ("shortfall", "empty_reason"):
            text = info.get(field)
            if isinstance(text, str) and text:
                info[field] = _re.sub(
                    r"\b(books short|ships short): \d+ of",
                    r"\1: %d of" % final, text)
        notes = info.get("notes")
        if isinstance(notes, list):
            info["notes"] = [
                _re.sub(r"\b(books short|ships short): \d+ of",
                        r"\1: %d of" % final, note)
                if isinstance(note, str) else note
                for note in notes]


def apply_slip_contract(built, cfg=None, eligible=None,
                        verdicts=None, regen_time=None):
    """Q11/Q12 final pass on every built slip.

    Hard assertions shorten a slip and log exclusions with
    replacement quality; nothing pads. Single Pick and Singles
    Basket then refill from the contract short-family pool, which
    is already contract-clean and ranked, so a builder take full
    of quarantined legs cannot empty the basket while lawful
    singles exist. Every slip then stamps
    joint hit probability, 1-in-N, implied probability and EV
    plus its label class, and the printed line joins the notes.
    The carried Overnight record is already booked, so its legs
    are stamped and labelled, never dropped here."""
    if _contract is None:
        # Fail closed, same as the bookers: a sync miss must
        # withhold the board, never publish uncontracted slips.
        raise RuntimeError(
            "slip_contract module absent, Q11/Q12 final pass "
            "cannot run; sync modules first, board withheld")
    # The contract short family builds on the live path too: its
    # exclusions and per-single entries stamp the built slips.
    short_built = {}
    if verdicts and any(name in (built or {})
                        for name in _contract.SHORT_SLIP_NAMES):
        short_built = _contract.build_short_slips(
            verdicts, booking_time=_parse_time(regen_time), cfg=cfg)
    cats = {c["name"]: c for c in (cfg or {}).get("categories") or []}
    booking_time = _parse_time(regen_time)
    for name, info in (built or {}).items():
        legs = list(info.get("legs") or [])
        cat = cats.get(name) or info.get("category") or {}
        build = cat.get("build") or {}
        requested = build.get("n") or len(legs)
        carried = name == "overnight" and any(
            l.get("early_pass_done") for l in legs)
        exclusions = []
        if legs and not carried:
            kept, exclusions = _contract.enforce_slip_contract(
                name, legs, pool=eligible or [],
                requested=requested, booking_time=booking_time)
            if len(kept) != len(legs):
                info["legs"] = kept
                legs = kept
                info["combined_odds"] = (
                    combined_odds(kept) if kept else None)
                disp, renamed, rnote = achieved_display_name(
                    name, info["combined_odds"], cfg,
                    n_legs=len(kept))
                info["display_name"] = disp
                info["renamed"] = renamed
                notes = info.setdefault("notes", [])
                notes.append(
                    "slip contract (Q12): %d leg(s) excluded, "
                    "slip ships short, never padded: %s"
                    % (len(exclusions), "; ".join(
                        "%s (%s)" % (e["match"], e["reason"])
                        for e in exclusions)))
                if rnote:
                    notes.append(rnote)
                if not info.get("shortfall"):
                    info["shortfall"] = (
                        "shortfall: ships %d/%d legs after slip "
                        "contract exclusions; see exclusions"
                        % (len(kept), requested))
                if not kept:
                    _reasons = {}
                    for _e in exclusions:
                        _k = str(_e.get("reason") or "unknown")
                        _reasons[_k] = _reasons.get(_k, 0) + 1
                    info["empty_reason"] = (
                        "slip contract excluded every leg "
                        "(%s); ships empty, never padded"
                        % ", ".join("%s=%d" % kv for kv in
                                    sorted(_reasons.items())))
        if not carried and name in short_built \
                and isinstance(requested, int) \
                and len(legs) < requested:
            # Refill the short family from its own contract pool.
            # The builder take ranks the eligible pool, which can
            # surface quarantined legs that this pass then drops
            # whole. The short-family pool already passed every
            # contract reason (quarantine, audit, thin data,
            # kickoff, banned direction), so taking its next
            # ranked legs is fill when honestly possible, never
            # padding and never a gate bypass. Below the former
            # clean floor ships labelled with its ranking
            # penalty, as Peter directed on 24 Dec 2026.
            if name == "singles_basket":
                _cands = [one["legs"][0] for one in
                          short_built[name].get("singles") or []
                          if one.get("legs")]
            else:
                _cands = list(short_built[name].get("legs") or [])
            _have = {str(l.get("eventId") or "") for l in legs}
            _verdict_by_id = {
                str(v.get("eventId")): v for v in verdicts or []
                if isinstance(v, dict) and v.get("eventId")}
            _added = []
            for _cand in _cands:
                if len(legs) + len(_added) >= requested:
                    break
                _eid = str(_cand.get("eventId") or "")
                if not _eid or _eid in _have:
                    continue
                if _contract.leg_contract_reason(
                        name, _cand, booking_time=booking_time):
                    continue
                # A non-verdict family leg needs a passing parity
                # record to ship (R31). The short pool ranks
                # family alternatives without one, so refill
                # takes verdict legs or parity-passed legs only.
                _verdict = _verdict_by_id.get(_eid) or {}
                # Senior slips never take women, youth or reserve
                # fixtures; those route to NONSENIOR. The short
                # pool ranks every lawful single, so refill must
                # apply the seniority rule itself.
                if is_nonsenior_leg(_verdict or _cand):
                    continue
                # Early-pass legs belong to the early board and
                # never leak into main slips through refill.
                if _cand.get("early_pass_done") or _verdict.get(
                        "early_pass_done"):
                    continue
                _is_verdict_leg = (
                    str(_cand.get("market") or "")
                    == str(_verdict.get("market") or "")
                    and str(_cand.get("outcome") or "")
                    == str(_verdict.get("outcome") or "")
                    and str(_cand.get("specifier") or "")
                    == str(_verdict.get("specifier") or ""))
                if not _is_verdict_leg and not (
                        (_cand.get("parity") or {}).get("ok")):
                    continue
                _cand = dict(_cand)
                _cand["sourced_from"] = "slip_contract_short_refill"
                _added.append(_cand)
                _have.add(_eid)
            if _added:
                legs = legs + _added
                info["legs"] = legs
                info["combined_odds"] = (
                    None if name == "singles_basket"
                    else combined_odds(legs))
                disp, renamed, rnote = achieved_display_name(
                    name, info["combined_odds"], cfg,
                    n_legs=len(legs))
                info["display_name"] = disp
                info["renamed"] = renamed
                notes = info.setdefault("notes", [])
                notes.append(
                    "slip contract refill: %d contract-clean "
                    "short-family leg(s) added after exclusions; "
                    "ships %d of %d legs, never padded"
                    % (len(_added), len(legs), requested))
                if rnote and rnote not in notes:
                    notes.append(rnote)
                info["empty_reason"] = None
                info["shortfall"] = (
                    None if len(legs) >= requested else
                    "shortfall: ships %d/%d legs after slip "
                    "contract exclusions and short-family refill; "
                    "see exclusions" % (len(legs), requested))
        if legs and not carried and name != "singles_basket":
            kept, cap_dropped = _contract.apply_combined_odds_cap(
                name, legs, cfg)
            if cap_dropped:
                exclusions = exclusions + cap_dropped
                info["legs"] = kept
                legs = kept
                info["combined_odds"] = (
                    combined_odds(kept) if kept else None)
                disp, renamed, rnote = achieved_display_name(
                    name, info["combined_odds"], cfg,
                    n_legs=len(kept))
                info["display_name"] = disp
                info["renamed"] = renamed
                info.setdefault("notes", []).append(
                    "combined-odds cap 1000 (D12): dropped %d "
                    "lowest-ranked leg(s)" % len(cap_dropped))
                if rnote:
                    info["notes"].append(rnote)
                if not kept and not info.get("empty_reason"):
                    info["empty_reason"] = (
                        "combined-odds cap excluded every leg; "
                        "ships empty, never padded")
        info["exclusions"] = exclusions
        if name in short_built:
            info["contract_short_slip"] = {
                "requested_legs":
                    short_built[name]["requested_legs"],
                "display_name": short_built[name]["display_name"],
                "qualified": short_built[name].get("qualified"),
                "empty_reason":
                    short_built[name].get("empty_reason"),
                "exclusions": short_built[name]["exclusions"]}
            if not legs and not info.get("empty_reason"):
                info["empty_reason"] = \
                    short_built[name].get("empty_reason")
        if legs and not carried:
            # Hard assertion on the shipped composition. Short
            # slips already renamed above; requested is judged
            # in build_short_slips and the rename pass. The
            # basket asserts per single: its combined legs list
            # is only the booker expansion source, and the
            # contract refuses a combined basket slip.
            if name == "singles_basket":
                for _leg in legs:
                    _contract.assert_slip_contract(
                        name, [_leg], booking_time=booking_time,
                        display_name=info.get("display_name"),
                        cfg=cfg)
            else:
                _contract.assert_slip_contract(
                    name, legs, booking_time=booking_time,
                    display_name=info.get("display_name"), cfg=cfg)
        metrics = _contract.slip_metrics(legs)
        info["label_class"] = _contract.label_class(name, legs, cfg)
        if name == "singles_basket":
            # No combined metrics, odds or joint rate upstream:
            # the basket is separate 1-leg codes, and a joint
            # figure over ten legs must never be quoted. The
            # legs list stays only as the expansion source for
            # the bookers, beside the per-single entries.
            metrics = None
            info["combined_odds"] = None
            kept_ids = {str(l.get("eventId")) for l in legs}
            singles = [one for one in
                       (short_built.get(name) or {}).get("singles")
                       or []
                       if str(one["legs"][0].get("eventId"))
                       in kept_ids]
            if len(singles) != len(legs):
                singles = []
                for leg in legs:
                    m = _contract.slip_metrics([leg])
                    singles.append({
                        "legs": [leg], "metrics": m,
                        "metrics_line": _contract.metrics_line(
                            name, [leg], m, cfg),
                        "label_class": "clean"})
            info["singles"] = singles
        info["slip_metrics"] = metrics
        if name == "singles_basket":
            line = ("Singles Basket: %d separate 1-leg code(s); "
                    "each code prints its own joint hit "
                    "probability and 1-in-N; scored as wins "
                    "out of %d; trial slip, 14 scored days, kill "
                    "below -7 units, not approved permanent"
                    % (len(singles), len(singles)))
        else:
            line = _contract.metrics_line(name, legs, metrics, cfg)
        info["metrics_line"] = line
        if line not in (info.get("notes") or []):
            info.setdefault("notes", []).append(line)
        rates = dict(info.get("joint_rates") or {})
        if metrics is None:
            rates.update({
                "joint_hit_probability": None, "one_in_n": None,
                "implied_probability": None, "ev": None,
                "label_class": info["label_class"]})
        else:
            rates.update({
                "joint_hit_probability":
                    metrics["joint_hit_probability"],
                "one_in_n": metrics["one_in_n"],
                "implied_probability":
                    metrics["implied_probability"],
                "ev": metrics["ev"],
                "label_class": info["label_class"]})
        info["joint_rates"] = rates
        if cat.get("step_up_only"):
            info["step_up_only"] = True
            info["default"] = False
    return built



def _finalize_empty_reasons(built):
    """Final no-silent-empty pass, after overlap, dedup, fences
    and the slip contract have had their chance to empty a slip.

    empty_reason is first stamped mid-build; a slip emptied
    later (overlap cap, exact duplicate, contract exclusions,
    blocking fence) must still publish a true reason, and a
    slip with qualified legs must never claim an empty pool."""
    for name, info in (built or {}).items():
        legs = info.get("legs") or []
        counts = info.get("pool_counts")
        if isinstance(counts, dict):
            counts["legs"] = len(legs)
            if info.get("qualified") is not None:
                counts["qualified"] = info.get("qualified")
        if legs or (name == "singles_basket"
                    and info.get("singles")):
            info["empty_reason"] = None
            continue
        qualified = info.get("qualified")
        reason = info.get("empty_reason")
        stale = (not reason or (
            isinstance(qualified, int) and qualified > 0 and (
                reason.startswith("0 qualified")
                or reason.startswith("0 candidate")
                or "no qualifying" in reason.lower())))
        if stale:
            detail = "; ".join(
                str(n) for n in (info.get("notes") or [])
                if "overlap" in str(n).lower()
                or "contract" in str(n).lower()
                or "identical" in str(n).lower()
                or "fence" in str(n).lower())
            reasons = {}
            for exc in info.get("exclusions") or []:
                key = str((exc or {}).get("reason") or "unknown")
                reasons[key] = reasons.get(key, 0) + 1
            if reasons:
                detail = (detail + "; " if detail else "") + \
                    "exclusions: " + ", ".join(
                        "%s=%d" % kv
                        for kv in sorted(reasons.items()))
            if isinstance(qualified, int) and qualified > 0:
                info["empty_reason"] = (
                    "%d qualified leg(s) but 0 shipped%s; ships "
                    "empty, never padded"
                    % (qualified,
                       (": " + detail) if detail else
                       ": removed by overlap/contract/fence pass"))
            else:
                info["empty_reason"] = reason or (
                    "0 qualified leg(s)%s; ships empty, never "
                    "padded" % ((": " + detail) if detail else ""))
    return built


def apply_oracle_distribution_bridge(built, cfg=None, eligible=None,
                                     verdicts=None,
                                     booking_time=None):
    """Final Oracle-style distribution pass over the shipped slips.

    Oracle scans the whole candidate pool while accepting legs,
    gives fixtures no other slip took a coverage home, and adds
    standing-pool legs until a planned odds target is first reached.
    This builder instead applies several fence passes after slips
    are built. Those passes can leave a category below its planned
    odds or leg count, or leave an eligible fixture on no slip,
    although its own category pool still has a lawful leg.

    This pass revisits only each category's own admitted pool. It
    tops planned-odds slips up to target, refills top-N slips,
    then rescues uncovered eligible fixtures into a lawful slip
    with room, swapping only a fixture that remains covered
    elsewhere. Overlap cap, ceilings, leg caps, admission, parity,
    contract, halves and handicap fences all still bind. Nothing
    is padded: a fixture with no lawful home is reported uncovered.
    Three-odds keeps its specialist guard and Singles Basket keeps
    its separate-code contract, so neither is rebuilt here.
    """
    cfg = cfg or {}
    cats = {c.get("name"): c for c in cfg.get("categories") or []
            if isinstance(c, dict) and c.get("name")}
    by_id = {str(v.get("eventId")): v for v in verdicts or []
             if isinstance(v, dict) and v.get("eventId")}
    cap_spec = ((cfg.get("global") or {}).get("overlap_cap") or {})
    overlap_cap = cap_spec.get("cap")
    if not isinstance(overlap_cap, int) or overlap_cap <= 0:
        overlap_cap = 3
    combined_cap = ((cfg.get("global") or {}).get(
        "combined_odds_cap") or {})
    combined_exempt = set(combined_cap.get("exempt") or [])
    pools = {}
    actions = {}

    def eid(leg):
        return str((leg or {}).get("eventId") or "")

    def coverage_counts():
        counts = {}
        for info in (built or {}).values():
            for leg in info.get("legs") or []:
                if eid(leg):
                    counts[eid(leg)] = counts.get(eid(leg), 0) + 1
        return counts

    def clean_counts():
        counts = {}
        for name, info in (built or {}).items():
            if name in OVERLAP_EXEMPT:
                continue
            for leg in info.get("legs") or []:
                if eid(leg):
                    counts[eid(leg)] = counts.get(eid(leg), 0) + 1
        return counts

    eligible_ids = []
    for leg in eligible or []:
        if eid(leg) and eid(leg) not in eligible_ids:
            eligible_ids.append(eid(leg))
    initially_uncovered = [item for item in eligible_ids
                           if item not in coverage_counts()]

    def pool_for(name):
        if name in pools:
            return pools[name]
        cat = cats.get(name)
        if cat is None or eligible is None:
            pools[name] = []
            return pools[name]
        try:
            pool = category_pool(cat, eligible, verdicts, cfg)
            ranked = RANKERS[_effective_rank_key(cat)](pool)
            pools[name] = _one_leg_per_fixture(ranked)
        except Exception:  # noqa: BLE001 - rescue never crashes build
            pools[name] = []
        return pools[name]

    def room(name):
        cat = cats.get(name) or {}
        build = cat.get("build") or {}
        kind = build.get("kind")
        if name in ("three_odds", "three_odds_enhanced",
                    "singles_basket"):
            return 0
        if kind == "accumulate":
            return int(build.get("cap") or cat.get("max_legs") or 0)
        if kind == "top_n":
            return int(build.get("n") or cat.get("max_legs") or 0)
        return 0

    def trial_ok(name, trial, cand, before=None):
        cat = cats.get(name) or {}
        build = cat.get("build") or {}
        odds = _num(cand.get("odds")) or 0.0
        if odds <= 1.0 or _gate_false(cand) or is_under_direction(cand):
            return False
        verdict = by_id.get(eid(cand))
        if _gate_false(verdict):
            return False
        if not slip_admission(cand, cfg, name, verdict=verdict)[0]:
            return False
        if build.get("exclude_thin_data") and cand.get("thin_data") \
                and not _arbiter_final(cand):
            return False
        if _parity is not None:
            if verdict is None:
                return False
            _parity.ensure_lb_fields(cand)
            if not _parity.slip_admission_ok(name, cand) \
                    or not _parity.shippable_proof_ok(cand) \
                    or not _parity.verdict_r25_ok(verdict):
                return False
        if _contract is not None and _contract.leg_contract_reason(
                name, cand, booking_time=booking_time):
            return False
        ceiling = build.get("ceiling")
        product = combined_odds(trial)
        if ceiling is not None and product >= float(ceiling):
            return False
        cap_value = _num(combined_cap.get("cap"))
        if build.get("kind") == "top_n" and cap_value \
                and name not in combined_exempt \
                and product > cap_value:
            return False
        if name not in HALVES_GUARD_EXEMPT \
                and halves_share(trial) > 0.35 \
                and halves_share(trial) >= halves_share(
                    before if before is not None else trial[:-1]):
            return False
        if _doctrine is not None and _doctrine.ah_cap_on() \
                and sum(1 for leg in trial
                        if _doctrine.is_handicap(leg)) > \
                _doctrine.max_handicap_legs(len(trial)):
            return False
        trial_set = {eid(leg) for leg in trial}
        if (name in KEEP_LEGS_CATEGORIES
                and name in _empty_gate.CORE_CATEGORIES):
            return True
        # Optional names in KEEP_LEGS_CATEGORIES do not take
        # the shortcut. They are exempt only from the overlap
        # cap, so a refill that would exactly duplicate an
        # earlier slip is judged below and the bridge takes
        # the next lawful leg instead of building a set that
        # final dedup would empty whole.
        # An intermediate refill set that happens to equal a
        # smaller slip is not yet a duplicate code: Banker Treble
        # refilling 00 then 01 equals Steady 2 at two legs, but
        # its final three-leg set cannot duplicate Steady 2.
        # Rejecting the intermediate step forced a lower ranked
        # second leg. Only a set that can be final for this
        # category is judged against exact-duplicate dedup.
        if build.get("kind") == "top_n":
            final_possible = len(trial) >= room(name)
        elif build.get("kind") == "accumulate":
            # At or above the leg minimum the set can ship short
            # as final, even below its odds target, so an exact
            # duplicate at that size must be refused here rather
            # than rebuilt and then dedup-emptied.
            final_possible = len(trial) >= room(name) or len(
                trial) >= int(build.get("min_legs") or 0)
        else:
            final_possible = True
        if not final_possible:
            return True
        for other_name, info in (built or {}).items():
            if other_name == name or other_name == "singles_basket":
                # Singles Basket is separate one-leg codes,
                # never one combined code, so matching its set
                # is not a duplicate and must not force a
                # weaker leg into a combined slip.
                continue
            other = {eid(leg) for leg in info.get("legs") or []}
            if other and other == trial_set:
                return False
        return True

    def can_add(name, cand):
        info = built.get(name) or {}
        legs = list(info.get("legs") or [])
        if not room(name) or len(legs) >= room(name):
            return False
        if eid(cand) in {eid(leg) for leg in legs}:
            return False
        # Overlap is report only since 24 Dec 2026. Appearance
        # counts print in the overlap report and remove and
        # refuse nothing here.
        return trial_ok(name, legs + [cand], cand, before=legs)

    def stamp(name, note):
        info = built[name]
        legs = sort_slip_legs(name, info.get("legs") or [], cfg)
        info["legs"] = legs
        info["combined_odds"] = combined_odds(legs) if legs else None
        if legs:
            info["empty_reason"] = None
        disp, renamed, rename_note = achieved_display_name(
            name, info["combined_odds"], cfg, n_legs=len(legs))
        info["display_name"] = disp
        info["renamed"] = renamed
        notes = info.setdefault("notes", [])
        if note not in notes:
            notes.append(note)
        if renamed and rename_note and rename_note not in notes:
            notes.append(rename_note)
        actions[name] = actions.get(name, 0) + 1

    def add(name, cand, why):
        built[name].setdefault("legs", []).append(cand)
        stamp(name, "Oracle distribution bridge: %s fixture %s "
              "from the category pool; no padding" % (why, eid(cand)))

    # Planned odds first. Add in category rank order until target
    # and minimum legs are met, exactly as a standing target slip
    # accumulates. A cap-bound slip may swap a lower-odds leg for
    # a higher-odds pool leg only when coverage cannot be lost.
    for name, cat in cats.items():
        if name not in built:
            continue
        build = cat.get("build") or {}
        if build.get("kind") != "accumulate" \
                or name in ("three_odds", "three_odds_enhanced"):
            continue
        target = _num(build.get("target"))
        if not target:
            continue
        min_legs = int(build.get("min_legs") or 0)
        while True:
            legs = built[name].get("legs") or []
            if len(legs) >= min_legs \
                    and combined_odds(legs) >= target:
                break
            if len(legs) >= room(name):
                break
            pool = [cand for cand in pool_for(name)
                    if eid(cand) not in {eid(leg) for leg in legs}]
            # Target-aware standing pool: when one lawful leg can
            # first reach the planned odds, take the highest ranked
            # such leg instead of spending the last room on a low
            # price and leaving the slip short. This is fill when
            # possible, never a quota and never padding.
            reaching = [
                cand for cand in pool
                if len(legs) + 1 >= min_legs
                and combined_odds(legs) * (_num(cand.get("odds"))
                                           or 0.0) >= target]
            added = False
            for cand in reaching + [cand for cand in pool
                                    if cand not in reaching]:
                if can_add(name, cand):
                    add(name, cand, "topped planned odds up with")
                    added = True
                    break
            if not added:
                break
        while combined_odds(built[name].get("legs") or []) < target:
            legs = list(built[name].get("legs") or [])
            if len(legs) < room(name):
                break
            coverage = coverage_counts()
            best = None
            for cand in pool_for(name):
                if eid(cand) in {eid(leg) for leg in legs}:
                    continue
                # Overlap counts are report only, never a
                # reason to skip a lawful refill leg.
                for victim in sorted(
                        legs, key=lambda leg: _num(leg.get("odds")) or 0):
                    if coverage.get(eid(victim), 0) <= 1:
                        continue
                    if (_num(cand.get("odds")) or 0) <= \
                            (_num(victim.get("odds")) or 0):
                        continue
                    trial = [cand if leg is victim else leg
                             for leg in legs]
                    if trial_ok(name, trial, cand, before=legs):
                        gain = combined_odds(trial)
                        if best is None or gain > best[0]:
                            best = (gain, victim, cand, trial)
                        break
            if best is None:
                break
            _gain, victim, cand, trial = best
            built[name]["legs"] = trial
            stamp(name, "Oracle distribution bridge: swapped fixture "
                  "%s for higher-odds pool fixture %s to reach "
                  "planned odds; swapped fixture remains covered "
                  "elsewhere" % (eid(victim), eid(cand)))

    # Top-N refill, Lottery first so its complete forty is settled
    # before other top-N categories spend pool legs. Uncovered
    # fixtures go first, then category rank.
    top_names = [name for name, cat in cats.items()
                 if name in built
                 and (cat.get("build") or {}).get("kind") == "top_n"
                 and name != "singles_basket"]
    _config_order = {name: index for index, name in enumerate(cats)}
    top_names.sort(key=lambda name: (
        0 if name == "lottery_ticket"
        else 1 if name in _empty_gate.CORE_CATEGORIES else 2,
        _config_order.get(name, 999)))
    for name in top_names:
        while len(built[name].get("legs") or []) < room(name):
            coverage = coverage_counts()
            candidates = sorted(
                enumerate(pool_for(name)),
                key=lambda item: (bool(coverage.get(eid(item[1]))),
                                  item[0]))
            added = False
            for _index, cand in candidates:
                if can_add(name, cand):
                    add(name, cand, "refilled with")
                    added = True
                    break
            if not added:
                break

    # Coverage rescue. A full Lottery or top-N slip may swap a
    # fixture covered elsewhere for an uncovered pool fixture.
    # This is the coverage-floor idea without inventing a new
    # lower-confidence product or weakening any fence.
    for fixture_id in list(initially_uncovered):
        if fixture_id in coverage_counts():
            continue
        rescued = False
        for name in top_names:
            cand = next((leg for leg in pool_for(name)
                         if eid(leg) == fixture_id), None)
            if cand is None:
                continue
            if can_add(name, cand):
                add(name, cand, "rescued uncovered")
                rescued = True
                break
            legs = list(built[name].get("legs") or [])
            if len(legs) < room(name):
                continue
            coverage = coverage_counts()
            # Overlap counts are report only, never a reason
            # to skip a coverage rescue.
            for victim in reversed(legs):
                if coverage.get(eid(victim), 0) <= 1:
                    continue
                trial = [cand if leg is victim else leg
                         for leg in legs]
                if trial_ok(name, trial, cand, before=legs):
                    built[name]["legs"] = trial
                    stamp(name, "Oracle distribution bridge: rescued "
                          "uncovered fixture %s by swapping fixture "
                          "%s, which remains covered elsewhere"
                          % (fixture_id, eid(victim)))
                    rescued = True
                    break
            if rescued:
                break

    final_coverage = coverage_counts()
    report = {
        "initially_uncovered": initially_uncovered,
        "rescued": [item for item in initially_uncovered
                    if item in final_coverage],
        "uncovered": [item for item in eligible_ids
                      if item not in final_coverage],
        "actions": actions,
    }
    anchor = built.get("lottery_ticket") or next(
        iter((built or {}).values()), None)
    if isinstance(anchor, dict):
        anchor["oracle_distribution_bridge"] = report
        if report["uncovered"]:
            note = ("Oracle distribution bridge: %d eligible "
                    "fixture(s) have no lawful slip home after "
                    "every category pool and fence; named in the "
                    "bridge record, never padded"
                    % len(report["uncovered"]))
            notes = anchor.setdefault("notes", [])
            if note not in notes:
                notes.append(note)
    return report


def _exact_identity_record(row):
    row = row if isinstance(row, dict) else {}
    return {
        "event_id": str(row.get("eventId") or row.get("event_id")
                        or ""),
        "market": row.get("market"),
        "specifier": row.get("specifier") or "",
        "outcome": row.get("outcome"),
    }


def _signed_final_rows(verdicts):
    return [v for v in verdicts or []
            if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and _arbiter_final(v)]


def _built_leg_rows(built):
    for name, info in (built or {}).items():
        if not isinstance(info, dict):
            continue
        for leg in info.get("legs") or []:
            if isinstance(leg, dict):
                yield name, leg
        for single in info.get("singles") or []:
            for leg in (single or {}).get("legs") or []:
                if isinstance(leg, dict):
                    yield name, leg


def _exact_coverage_state(built, finals):
    fixture_covered = set()
    exact_covered = set()
    exact_categories = {}
    by_id = {str(v.get("eventId") or ""): v for v in finals}
    for name, leg in _built_leg_rows(built):
        event_id = str(leg.get("eventId")
                       or leg.get("event_id") or "")
        verdict = by_id.get(event_id)
        if verdict is None:
            continue
        fixture_covered.add(event_id)
        if _is_exact_signed_leg(leg, verdict):
            exact_covered.add(event_id)
            exact_categories.setdefault(event_id, []).append(name)
    return fixture_covered, exact_covered, exact_categories


def _exact_coverage_record(built, finals, actions,
                           refusals_by_event):
    fixture_covered, exact_covered, _cats = \
        _exact_coverage_state(built, finals)
    # Lottery capacity proof, gen1217 replay 2 Jan 2027: the
    # ticket leg count and how many of those legs are sole
    # exact coverage, the only state where a below floor
    # final passing the Lottery fence has no lawful seat.
    _lottery_legs = [
        leg for name, leg in _built_leg_rows(built)
        if name == LOTTERY_CATEGORY]
    _lottery_sole_exact = len([
        leg for leg in _lottery_legs
        if _cats.get(str(leg.get("eventId")
                         or leg.get("event_id") or ""))
        == [LOTTERY_CATEGORY]])
    signed_ids = [str(v.get("eventId") or "") for v in finals]
    uncovered = []
    named_exceptions = []
    for verdict in finals:
        event_id = str(verdict.get("eventId") or "")
        if event_id in exact_covered:
            continue
        # Peter 30 Dec 2026 11:02pm WAT: signed final also
        # failing the Lottery fence is a named exception,
        # never forced, board ships if other gates pass.
        _exc = None
        if _parity is not None:
            try:
                # rule-map: D37 effect=exclusion
                _exc = _parity.signed_final_lottery_fence_exception(
                    _exact_final_leg(verdict), verdict)
                if _exc is None:
                    _exc = _parity \
                        .signed_final_lottery_capacity_exception(
                            _exact_final_leg(verdict), verdict,
                            lottery_leg_count=len(_lottery_legs),
                            lottery_sole_exact_leg_count=
                            _lottery_sole_exact)
            except Exception:  # noqa: BLE001 - fault stands
                _exc = None
        if _exc is not None:
            named_exceptions.append(_exc)
            continue
        refusals = refusals_by_event.get(event_id) or {}
        uncovered.append({
            "fault": "exact_final_uncovered",
            "event_id": event_id,
            "exact_identity": _exact_identity_record(verdict),
            "category_refusals": refusals,
            "reasons": sorted({
                reason for rows in refusals.values()
                for reason in rows}),
        })
    # Peter D37: a valid named exception is not synthetic-only.
    _exception_ids = {str(row.get("event_id") or "")
                      for row in named_exceptions}
    synthetic_only = [event_id for event_id in signed_ids
                      if event_id in fixture_covered
                      and event_id not in exact_covered
                      and event_id not in _exception_ids]
    by_id = {str(v.get("eventId") or ""): v for v in finals}
    return {
        "signed_finals": len(finals),
        "fixture_covered": len(
            [e for e in signed_ids if e in fixture_covered]),
        "exact_covered": len(
            [e for e in signed_ids if e in exact_covered]),
        "fixture_covered_event_ids": [
            e for e in signed_ids if e in fixture_covered],
        "exact_covered_event_ids": [
            e for e in signed_ids if e in exact_covered],
        "synthetic_only_event_ids": synthetic_only,
        "synthetic_only": [
            _exact_identity_record(by_id[e]) for e in synthetic_only],
        "exact_uncovered_event_ids": [
            row["event_id"] for row in uncovered],
        "exact_uncovered": uncovered,
        "exact_named_exceptions": named_exceptions,
        "exact_named_exception_event_ids": [
            row["event_id"] for row in named_exceptions],
        "faults": uncovered,
        "actions": list(actions or []),
    }


def _stamp_exact_coverage_record(built, record):
    if not built:
        return record
    target = built.get(LOTTERY_CATEGORY)
    if not isinstance(target, dict):
        target = next((info for info in built.values()
                       if isinstance(info, dict)), None)
    if isinstance(target, dict):
        target["exact_final_coverage"] = record
    return record


def _exact_category_order(built, cfg):
    order = []
    build_order = ((cfg or {}).get("global") or {}).get(
        "build_order") or []
    for name in list(build_order) + list((built or {}).keys()):
        if name in (built or {}) and name not in order:
            order.append(name)
    return order


def _exact_leg_refusals(name, cat, leg, verdict, cfg, regen_time):
    """Category refusals for the exact leg itself, before shape.

    Every fence here already exists elsewhere in the builder:
    admission, parity, contract with its release gate, family,
    filters, seniority routing, direction ban, kickoff buffer.
    Completion reuses them and never lowers one to place a final.
    """
    reasons = []

    def add(reason):
        if reason and reason not in reasons:
            reasons.append(reason)

    build = (cat or {}).get("build") or {}
    if build.get("kind") == "best40":
        # Lane 5996a, 29 Dec 2026: Best 40 categories build only
        # from their persisted engine pool. Exact completion
        # filled Oracle only Best 40 with signed finals, most of
        # them GOAT picks with no Oracle leg at all, so the
        # category name and the leg probability record split.
        add("category_shape:best40_engine_pool_only")
    if name in ("overnight", "singles_basket"):
        # Overnight is the carried early record and Singles Basket
        # books separate one-leg codes. Completion never rebuilds
        # either record in this commit; the refusal is named.
        add("category_shape:carried_or_separate_code_record")
    if name == "nonsenior":
        if not is_nonsenior_leg(verdict):
            add("category_shape:seniority_routing")
    elif is_nonsenior_leg(verdict) and not (
            name == LOTTERY_CATEGORY and _parity is not None
            and _parity.signed_final_lottery_only(leg, verdict)):
        # A nonsenior signed final below the clean floor is
        # Lottery only, and the nonsenior category is clean,
        # so seniority routing deadlocked it out of every
        # home although the Lottery fence itself passed
        # (31 Dec 2026, Central Coast Mariners women). The
        # Lottery fence still judges the leg in full.
        add("category_shape:seniority_routing")
    if name in ("three_odds", "three_odds_enhanced") \
            and not is_over_1_5(leg, cfg):
        add("category_shape:tier1_over_1_5_only")
    family = build.get("family")
    if family and not in_family(leg, family, cfg):
        add("category_shape:family_%s" % family)
    if not _leg_filters_ok(leg, build.get("filters")):
        add("category_shape:build_filters")
    if not leg.get("market") or not leg.get("outcome"):
        add("market_gone")
    odds = _num(leg.get("odds"))
    if odds is None or odds <= 1.0:
        add("missing_priced_exact_leg")
    if is_under_direction(leg):
        add("banned_direction")
    regen = _parse_time(regen_time)
    if regen is not None:
        kickoff = _parse_time(
            leg.get("kickoff_wat") or leg.get("kickoff_utc"))
        if kickoff is not None:
            from datetime import timedelta as _td
            buffer_minutes = (
                _board_presentation.BOOKABLE_BUFFER_MINUTES
                if _board_presentation is not None else 30)
            if kickoff <= regen:
                add("kickoff_passed")
            elif kickoff <= regen + _td(minutes=buffer_minutes):
                add("kickoff_buffer")
    _ok, admission = slip_admission(leg, cfg, name, verdict=verdict)
    for reason in admission:
        if reason == "under_direction":
            add("banned_direction")
        elif reason == "srl_simulated":
            add("contract_fence:srl_simulated")
        else:
            add("contract_fence:%s" % reason)
    if _parity is not None:
        _parity.ensure_lb_fields(leg)
        for reason in _parity.admission_reasons(
                name, leg, verdict=verdict):
            if "odds_out_of_band" in reason:
                add("combined_odds_shape:%s" % reason)
            elif "audit_stale" in reason:
                add("stale_audit")
            else:
                add("contract_fence:%s" % reason)
        if not _parity.shippable_proof_ok(leg):
            add("contract_fence:shippable_proof")
    else:
        add("contract_fence:parity_unavailable")
    if _contract is not None:
        reason = _contract.leg_contract_reason(
            name, leg, booking_time=regen)
        if reason:
            if "audit_stale" in reason:
                add("stale_audit")
            elif "kickoff" in reason:
                add("kickoff_buffer")
            elif "under_direction" in reason:
                add("banned_direction")
            else:
                add("contract_fence:%s" % reason)
    else:
        add("contract_fence:contract_unavailable")
    return reasons


def _exact_shape_refusals(name, cat, current, proposed, action, cfg):
    reasons = []

    def add(reason):
        if reason not in reasons:
            reasons.append(reason)

    build = (cat or {}).get("build") or {}
    event_ids = [str(leg.get("eventId") or leg.get("event_id") or "")
                 for leg in proposed]
    if len(event_ids) != len(set(event_ids)):
        add("category_shape:duplicate_fixture")
    cap = build.get("cap") or build.get("n") \
        or (cat or {}).get("max_legs") or 50
    max_legs = (cat or {}).get("max_legs") or 50
    if name == LOTTERY_CATEGORY:
        # Forty is the Lottery fill target, never its leg cap:
        # the category maximum is fifty legs (slips config
        # max_legs and the gate config category maximum).
        # Reading the fill target as a cap stranded signed
        # finals past forty with leg_cap although a lawful
        # Lottery home stood open (30 Dec 2026).
        cap = max_legs
    limit = min(int(cap), int(max_legs), 50)
    if len(proposed) > limit:
        add("leg_cap")
    if action == "add_headroom" and len(current) >= limit:
        add("leg_cap")
    odds_values = [_num(leg.get("odds")) for leg in proposed]
    current_values = [_num(leg.get("odds")) for leg in current]
    if any(v is None or v <= 1.0 for v in odds_values):
        return reasons
    proposed_odds = combined_odds(proposed) if proposed else None
    current_odds = combined_odds(current) if current and all(
        v is not None and v > 1.0 for v in current_values) else None
    # A combined-odds target is a fill target, never a leg
    # cap and never a placement refusal for a signed final
    # (2 Jan 2027: accumulate categories carried leg-cap
    # headroom past their targets while 20 to 22 signed
    # finals stood uncovered). Oracle records target_reached
    # as metadata and an honest note in hfpts_engine_v6, not
    # a refusal, and overshoot keeps the target name while a
    # shortfall renames to the achieved odds. Leg cap,
    # ceiling, family and contract fences still bind here.
    ceiling = _num(build.get("ceiling"))
    if ceiling is not None and proposed_odds is not None:
        if name in ("three_odds", "three_odds_enhanced"):
            if proposed_odds >= ceiling:
                add("combined_odds_shape:ceiling")
        elif proposed_odds > ceiling:
            add("combined_odds_shape:ceiling")
    combined_cap = ((cfg or {}).get("global") or {}).get(
        "combined_odds_cap") or {}
    cap_value = _num(combined_cap.get("cap"))
    if cap_value is not None and proposed_odds is not None \
            and name not in (combined_cap.get("exempt") or []) \
            and build.get("kind") == "top_n" \
            and proposed_odds > cap_value:
        add("combined_odds_shape:combined_cap")
    return reasons


def _exact_final_leg(verdict):
    """Canonical signed-final leg, one definition in leg_parity.

    Builder, population census, fresh census and board verifier
    all recompute the D37 exception from this same leg, so a
    stale hybrid row cannot split the surfaces.
    """
    if _parity is None:
        return dict(verdict)
    return _parity.exact_final_leg(verdict)

def _complete_exact_final_coverage(built, verdicts, cfg,
                                   regen_time=None):
    """Every signed final reaches slips as itself, or faults named.

    Lane616 commit 3, 25 Dec 2026. Runs inside allocation after
    the Oracle distribution bridge and before slip contract, exact
    duplicate removal, and the blocking fence, because the old
    fixture completion ran after those passes and read a synthetic
    same-fixture leg as covered while eleven exact signed finals
    were missing as themselves. It runs again after those fences
    and fixture coverage (30 Dec 2026: twenty-four exact finals
    stood uncovered after the fences removed legs, and the
    refresh only named the fault), re-adding an exact leg
    lawfully wherever headroom or a swap opened. Search order is
    deterministic: same-fixture synthetic replacement first, then
    add where leg cap headroom allows, then swap the
    lowest-ranked leg that is not sole exact coverage, whether
    unsigned, synthetic, or an exact leg already covered
    elsewhere. Sole exact coverage is never
    swapped out, and passes repeat until no final moves, so a
    synthetic leg swapped out for one final never strands its
    own final. A sole exact leg in a full category can also
    chain displace by swapping into a full destination,
    freeing its slot for a final whose only lawful home is
    that category. No slip is padded, no category definition is
    forced, and a signed final is never watchlisted, split,
    renamed, or erased. Baish at odds 1.09 refuses Lottery on
    its band and searches lawful non-Lottery homes. Audit
    staleness labels the exact final and never refuses a home.
    A final below the clean floor goes Lottery only, labelled,
    past the forty fill target up to the fifty leg maximum,
    and never sits on a clean slip.
    """
    finals = _signed_final_rows(verdicts)
    cats = {c["name"]: c for c in (cfg or {}).get("categories") or []}
    order = _exact_category_order(built, cfg)
    # A post-fence re-run keeps the earlier placement record:
    # the sequence placed, removed by a fence, re-added is the
    # truthful audit trail, never overwritten to look direct.
    _previous = next(
        (info.get("exact_final_coverage")
         for info in (built or {}).values()
         if isinstance(info, dict)
         and isinstance(info.get("exact_final_coverage"), dict)),
        None) or {}
    actions = list(_previous.get("actions") or [])
    refusals_by_event = {}
    leg_refusal_cache = {}
    checks = ["category_identity", "family", "band", "leg_cap",
              "combined_odds_shape", "seniority", "buffer",
              "banned_direction", "parity", "contract", "release"]

    def proposal_refusals(name, current, proposed, action,
                          exact_leg, verdict):
        key = (str(verdict.get("eventId") or ""), name)
        if key not in leg_refusal_cache:
            leg_refusal_cache[key] = _exact_leg_refusals(
                name, cats.get(name) or {}, exact_leg, verdict,
                cfg, regen_time)
        reasons = list(leg_refusal_cache[key])
        for reason in _exact_shape_refusals(
                name, cats.get(name) or {}, current, proposed,
                action, cfg):
            if reason not in reasons:
                reasons.append(reason)
        return reasons

    def place(name, proposed, action, verdict, replaced, refusals):
        info = built[name]
        exact_leg = proposed[-1] if action == "add_headroom" else None
        if exact_leg is None:
            exact_leg = next(
                leg for leg in proposed
                if str(leg.get("eventId") or "")
                == str(verdict.get("eventId") or "")
                and _is_exact_signed_leg(leg, verdict))
        exact_leg["exact_final_identity"] = \
            _exact_identity_record(verdict)
        if _parity is not None:
            _parity.ensure_lb_fields(exact_leg)
            _parity.stamp_signed_final_lottery_only(
                exact_leg, verdict)
        exact_leg["exact_completion"] = {
            "category": name, "action": action}
        info["legs"] = proposed
        info["combined_odds"] = combined_odds(proposed)
        disp, renamed, _rnote = achieved_display_name(
            name, info["combined_odds"], cfg, n_legs=len(proposed))
        info["display_name"] = disp
        info["renamed"] = renamed
        info["empty_reason"] = None
        if _contract is not None and name != "singles_basket":
            # A post-fence placement lands after the contract
            # pass stamped metrics, so restamp them here: the
            # shipped slip never quotes the pre-placement
            # composition.
            _metrics = _contract.slip_metrics(proposed)
            info["slip_metrics"] = _metrics
            info["label_class"] = _contract.label_class(
                name, proposed, cfg)
            _rates = dict(info.get("joint_rates") or {})
            _rates.update({
                "joint_hit_probability":
                    _metrics["joint_hit_probability"],
                "one_in_n": _metrics["one_in_n"],
                "implied_probability":
                    _metrics["implied_probability"],
                "ev": _metrics["ev"],
                "label_class": info["label_class"]})
            info["joint_rates"] = _rates
            _line = _contract.metrics_line(
                name, proposed, _metrics, cfg)
            info["metrics_line"] = _line
            _notes = info.setdefault("notes", [])
            if _line not in _notes:
                _notes.append(_line)
        info.setdefault("notes", []).append(
            "exact-final completion: signed final %s placed as "
            "itself in %s by %s, never synthetic fixture coverage"
            % (verdict.get("eventId"), name, action))
        actions.append({
            "event_id": str(verdict.get("eventId") or ""),
            "exact_identity": _exact_identity_record(verdict),
            "category": name,
            "action": action,
            "replaced_leg_identity": (
                _exact_identity_record(replaced)
                if replaced is not None else None),
            "rule_checks_passed": list(checks),
            "category_refusals_before_action": {
                key: list(rows) for key, rows in refusals.items()
                if rows},
        })

    # Passes repeat until no final moves: swapping a
    # synthetic leg out for one final can open the lawful
    # home its own final needed, and that final retries in
    # the same completion run instead of standing uncovered.
    while True:
        _actions_before = len(actions)
        refusals_by_event = {}
        for verdict in finals:
            event_id = str(verdict.get("eventId") or "")
            _fixture, exact_covered, _cats = _exact_coverage_state(
                built, finals)
            if event_id in exact_covered:
                continue
            refusals = {name: [] for name in order}
            placed = False

            def merge_refusals(name, rows):
                for reason in rows:
                    if reason not in refusals[name]:
                        refusals[name].append(reason)

            # Phase 1: replace a same-fixture synthetic leg.
            for name in order:
                if placed:
                    break
                legs = list((built[name] or {}).get("legs") or [])
                for index, leg in enumerate(legs):
                    if str(leg.get("eventId") or "") != event_id:
                        continue
                    if _is_exact_signed_leg(leg, verdict):
                        continue
                    exact_leg = _exact_final_leg(verdict)
                    proposed = legs[:index] + [exact_leg] \
                        + legs[index + 1:]
                    rows = proposal_refusals(
                        name, legs, proposed, "replace_same_fixture",
                        exact_leg, verdict)
                    if rows:
                        merge_refusals(name, rows)
                        continue
                    place(name, proposed, "replace_same_fixture",
                          verdict, leg, refusals)
                    placed = True
                    break
            # Phase 2: add only where leg cap headroom allows. A
            # combined odds target never refuses placement.
            if not placed:
                for name in order:
                    legs = list((built[name] or {}).get("legs") or [])
                    if any(str(leg.get("eventId") or "") == event_id
                           for leg in legs):
                        merge_refusals(
                            name, ["category_shape:duplicate_fixture"])
                        continue
                    exact_leg = _exact_final_leg(verdict)
                    proposed = legs + [exact_leg]
                    rows = proposal_refusals(
                        name, legs, proposed, "add_headroom",
                        exact_leg, verdict)
                    if rows:
                        merge_refusals(name, rows)
                        continue
                    place(name, proposed, "add_headroom", verdict,
                          None, refusals)
                    placed = True
                    break
            # Phase 3: swap the lowest-ranked leg that is not
            # sole exact coverage: an unsigned leg, a synthetic
            # leg (its exact final covered elsewhere before one
            # still uncovered, which the retry pass then
            # re-homes), or an exact leg already covered in
            # another category. Sole exact
            # coverage is never swapped out, so one signed
            # final is never erased to place another. Reading
            # only synthetic-covered-elsewhere legs as swap
            # candidates stranded finals behind full slips of
            # unsigned legs with leg_cap (30 Dec 2026).
            if not placed:
                _fixture, exact_now, exact_cats = \
                    _exact_coverage_state(built, finals)
                by_id = {str(v.get("eventId") or ""): v
                         for v in finals}
                for name in order:
                    if placed:
                        break
                    legs = list((built[name] or {}).get("legs") or [])
                    candidates = []
                    for index, leg in enumerate(legs):
                        leg_event = str(leg.get("eventId") or "")
                        if leg_event == event_id:
                            continue
                        own = by_id.get(leg_event)
                        if own is None:
                            swap_class = 0
                        elif _is_exact_signed_leg(leg, own):
                            if not any(
                                    cat != name for cat in
                                    exact_cats.get(leg_event)
                                    or []):
                                continue
                            swap_class = 3
                        elif leg_event in exact_now:
                            swap_class = 1
                        else:
                            swap_class = 2
                        candidates.append(
                            (swap_class, index, leg))
                    # Lowest ranked lawful candidate goes
                    # first; swap class only breaks rank ties,
                    # so a high-ranked unsigned leg never leaves
                    # ahead of a low-ranked synthetic leg.
                    candidates.sort(key=lambda item: item[0])
                    candidates.sort(
                        key=lambda item: cplus_rank_key(
                            item[2], name),
                        reverse=True)
                    candidates = [(index, leg) for _class, index,
                                  leg in candidates]
                    if not candidates:
                        merge_refusals(
                            name, ["leg_cap:no_lawful_swap_candidate"])
                        continue
                    for index, leg in candidates:
                        exact_leg = _exact_final_leg(verdict)
                        proposed = legs[:index] + [exact_leg] \
                            + legs[index + 1:]
                        rows = proposal_refusals(
                            name, legs, proposed, "swap_non_exact",
                            exact_leg, verdict)
                        if rows:
                            merge_refusals(name, rows)
                            continue
                        place(name, proposed, "swap_non_exact",
                              verdict, leg, refusals)
                        placed = True
                        break
            # Phase 4: displace a sole exact leg to its own
            # lawful headroom home, freeing a full category
            # for this final (2 Jan 2027: the Lottery stood
            # full of clean legs with lawful clean homes
            # while below clean floor finals, Lottery only,
            # stood uncovered). Neither final is erased:
            # the displaced final places first in its new
            # home under every refusal check, then this
            # final takes the freed slot under every check.
            if not placed:
                by_id = {str(v.get("eventId") or ""): v
                         for v in finals}
                for name in order:
                    if placed:
                        break
                    legs = list(
                        (built[name] or {}).get("legs") or [])
                    if any(str(leg.get("eventId") or "")
                           == event_id for leg in legs):
                        continue
                    exact_leg = _exact_final_leg(verdict)
                    rows = proposal_refusals(
                        name, legs, legs + [exact_leg],
                        "add_headroom", exact_leg, verdict)
                    # The hypothetical addition on top is not
                    # the displacement: adding multiplies the
                    # combined odds past a ceiling the real
                    # swap stays under. Ceiling and combined
                    # cap refusals from that test never refuse
                    # the displacement, because the swapped
                    # proposal below is rechecked in full.
                    if set(rows) - {
                            "leg_cap",
                            "combined_odds_shape:ceiling",
                            "combined_odds_shape:combined_cap"}:
                        continue
                    for index, leg in enumerate(legs):
                        if placed:
                            break
                        leg_event = str(
                            leg.get("eventId") or "")
                        own = by_id.get(leg_event)
                        if own is None or not _is_exact_signed_leg(
                                leg, own):
                            continue
                        proposed = legs[:index] + [exact_leg] \
                            + legs[index + 1:]
                        if proposal_refusals(
                                name, legs, proposed,
                                "displace_to_headroom",
                                exact_leg, verdict):
                            continue
                        for dest in order:
                            if dest == name:
                                continue
                            dlegs = list(
                                (built[dest] or {}).get("legs")
                                or [])
                            if any(str(d.get("eventId") or "")
                                   == leg_event
                                   for d in dlegs):
                                continue
                            d_exact = _exact_final_leg(own)
                            d_proposed = dlegs + [d_exact]
                            if proposal_refusals(
                                    dest, dlegs, d_proposed,
                                    "add_headroom", d_exact, own):
                                continue
                            place(dest, d_proposed,
                                  "displace_to_headroom", own,
                                  None, refusals)
                            place(name, proposed,
                                  "displace_to_headroom",
                                  verdict, leg, refusals)
                            placed = True
                            break
            # Phase 5: chain displacement. A sole exact leg in
            # the full target category moves to a destination
            # by swapping out a leg that is not sole exact
            # coverage there, freeing the target slot for this
            # final (2 Jan 2027: the Lottery stood full of
            # clean sole exact legs, every clean destination
            # stood full or ceiling bound for an addition, and
            # below clean floor finals, Lottery only, stood
            # uncovered although a destination swap was lawful).
            # Phase 4 only adds into headroom. Here both swaps
            # pass every refusal check, the displaced final
            # places first, and no signed final is erased: the
            # destination leg swapped out is unsigned, synthetic
            # with its final covered elsewhere or retrying in
            # the next pass, or exact covered elsewhere.
            if not placed:
                _fixture, exact_now, exact_cats = \
                    _exact_coverage_state(built, finals)
                by_id = {str(v.get("eventId") or ""): v
                         for v in finals}
                for name in order:
                    if placed:
                        break
                    legs = list(
                        (built[name] or {}).get("legs") or [])
                    if any(str(leg.get("eventId") or "")
                           == event_id for leg in legs):
                        continue
                    exact_leg = _exact_final_leg(verdict)
                    rows = proposal_refusals(
                        name, legs, legs + [exact_leg],
                        "add_headroom", exact_leg, verdict)
                    if set(rows) - {
                            "leg_cap",
                            "combined_odds_shape:ceiling",
                            "combined_odds_shape:combined_cap"}:
                        continue
                    for index, leg in enumerate(legs):
                        if placed:
                            break
                        leg_event = str(
                            leg.get("eventId") or "")
                        own = by_id.get(leg_event)
                        if own is None or not _is_exact_signed_leg(
                                leg, own):
                            continue
                        if any(cat != name for cat in
                               exact_cats.get(leg_event) or []):
                            continue
                        proposed = legs[:index] + [exact_leg] \
                            + legs[index + 1:]
                        if proposal_refusals(
                                name, legs, proposed,
                                "chain_displace_swap",
                                exact_leg, verdict):
                            continue
                        for dest in order:
                            if placed or dest == name:
                                continue
                            dlegs = list(
                                (built[dest] or {}).get("legs")
                                or [])
                            if any(str(d.get("eventId") or "")
                                   == leg_event
                                   for d in dlegs):
                                continue
                            d_exact = _exact_final_leg(own)
                            # A leg level refusal ends this
                            # destination before any candidate
                            # scan. Shape refusals do not: a
                            # swap can cure cap and ceiling
                            # where an addition could not.
                            if (leg_event, dest) not in \
                                    leg_refusal_cache:
                                proposal_refusals(
                                    dest, dlegs,
                                    dlegs + [d_exact],
                                    "add_headroom", d_exact, own)
                            if leg_refusal_cache.get(
                                    (leg_event, dest)):
                                continue
                            candidates = []
                            for d_index, d_leg in enumerate(
                                    dlegs):
                                d_event = str(
                                    d_leg.get("eventId") or "")
                                if d_event in (event_id,
                                               leg_event):
                                    continue
                                d_own = by_id.get(d_event)
                                if d_own is None:
                                    swap_class = 0
                                elif _is_exact_signed_leg(
                                        d_leg, d_own):
                                    if not any(
                                            cat != dest
                                            for cat in
                                            exact_cats.get(
                                                d_event) or []):
                                        continue
                                    swap_class = 3
                                elif d_event in exact_now:
                                    swap_class = 1
                                else:
                                    swap_class = 2
                                candidates.append(
                                    (swap_class, d_index, d_leg))
                            candidates.sort(
                                key=lambda item: item[0])
                            candidates.sort(
                                key=lambda item: cplus_rank_key(
                                    item[2], dest),
                                reverse=True)
                            for d_index, d_leg in [
                                    (i, leg_) for _c, i, leg_
                                    in candidates]:
                                d_proposed = (
                                    dlegs[:d_index] + [d_exact]
                                    + dlegs[d_index + 1:])
                                if proposal_refusals(
                                        dest, dlegs, d_proposed,
                                        "chain_displace_swap",
                                        d_exact, own):
                                    continue
                                place(dest, d_proposed,
                                      "chain_displace_swap",
                                      own, d_leg, refusals)
                                place(name, proposed,
                                      "chain_displace_swap",
                                      verdict, leg, refusals)
                                placed = True
                                break
            if not placed:
                for name in order:
                    if not refusals[name]:
                        refusals[name] = [
                            "category_shape:no_lawful_home"]
                refusals_by_event[event_id] = refusals
        if len(actions) == _actions_before:
            break
    # Stamp exact identity on every exact-covered leg so the leg
    # projection and the document record cannot disagree silently.
    by_id = {str(v.get("eventId") or ""): v for v in finals}
    for _name, leg in _built_leg_rows(built):
        verdict = by_id.get(str(leg.get("eventId") or ""))
        if verdict is not None and _is_exact_signed_leg(leg, verdict):
            leg.setdefault("exact_final_identity",
                           _exact_identity_record(verdict))
    record = _exact_coverage_record(
        built, finals, actions, refusals_by_event)
    return _stamp_exact_coverage_record(built, record)


def _refresh_exact_final_coverage(built, verdicts, cfg=None):
    """Recompute exact coverage after later allocation passes.

    Contract, duplicate removal, fence, and fixture completion run
    after exact completion. They must preserve exact coverage or
    leave the fault standing named for the verifier. A synthetic
    same-fixture leg left behind never cures exact absence.
    """
    finals = _signed_final_rows(verdicts)
    previous = next(
        (info.get("exact_final_coverage")
         for info in (built or {}).values()
         if isinstance(info, dict)
         and isinstance(info.get("exact_final_coverage"), dict)),
        None) or {}
    actions = list(previous.get("actions") or [])
    previous_uncovered = {
        row.get("event_id"): row.get("category_refusals") or {}
        for row in previous.get("exact_uncovered") or []
        if isinstance(row, dict)}
    previous_exact = set(previous.get("exact_covered_event_ids")
                         or [])
    _fixture, exact_covered, exact_categories = \
        _exact_coverage_state(built, finals)
    refusals_by_event = {}
    for verdict in finals:
        event_id = str(verdict.get("eventId") or "")
        if event_id in exact_covered:
            if event_id in previous_uncovered:
                actions.append({
                    "event_id": event_id,
                    "exact_identity": _exact_identity_record(verdict),
                    "category": (exact_categories.get(event_id)
                                 or [None])[0],
                    "action": "covered_by_later_pass",
                    "replaced_leg_identity": None,
                    "rule_checks_passed": [
                        "later_pass_exact_leg_present"],
                    "category_refusals_before_action":
                        previous_uncovered[event_id],
                })
            continue
        if event_id in previous_uncovered:
            refusals_by_event[event_id] = \
                previous_uncovered[event_id]
        elif event_id in previous_exact:
            refusals_by_event[event_id] = {
                "post_completion_pass": [
                    "exact_leg_removed_after_completion"]}
        else:
            refusals_by_event[event_id] = {
                "post_completion_pass": [
                    "exact_final_uncovered_after_later_pass"]}
    by_id = {str(v.get("eventId") or ""): v for v in finals}
    for _name, leg in _built_leg_rows(built):
        verdict = by_id.get(str(leg.get("eventId") or ""))
        if verdict is not None and _is_exact_signed_leg(leg, verdict):
            leg.setdefault("exact_final_identity",
                           _exact_identity_record(verdict))
    record = _exact_coverage_record(
        built, finals, actions, refusals_by_event)
    return _stamp_exact_coverage_record(built, record)


def _complete_exact_final_coverage_after_fences(
        built, verdicts, cfg, regen_time=None):
    """Exact completion after every fence that removes legs.

    Slip contract, duplicate removal, the blocking fence and
    fixture coverage all run after the first completion and
    can remove an exact leg or open headroom the first run
    never saw. Refreshing the record alone left the fault
    standing named with no lawful home attempted (30 Dec
    2026, twenty-four exact finals uncovered). This re-run
    places each uncovered signed final as itself under the
    same category shape, leg cap, parity, contract and
    release checks, so a synthetic same-fixture leg never
    cures exact absence and no fence is lowered. A final
    with no lawful home keeps its named refusals.
    """
    record = _complete_exact_final_coverage(
        built, verdicts, cfg, regen_time=regen_time)
    # Fixture coverage ran before this placement, so its
    # uncovered list can name a fixture the exact leg now
    # covers. Sync the record to the shipped legs.
    lottery = (built or {}).get(LOTTERY_CATEGORY) or {}
    fixture_record = lottery.get("fixture_coverage")
    if isinstance(fixture_record, dict) \
            and isinstance(fixture_record.get("uncovered"), list):
        covered_ids = {
            str(leg.get("eventId") or leg.get("event_id") or "")
            for _name, leg in _built_leg_rows(built)}
        uncovered = [
            row for row in fixture_record["uncovered"]
            if str((row or {}).get("eventId") or "")
            not in covered_ids]
        if len(uncovered) != len(fixture_record["uncovered"]):
            fixture_record["uncovered"] = uncovered
            selected = fixture_record.get("selected")
            if isinstance(selected, int):
                fixture_record["covered"] = \
                    selected - len(uncovered)
            reason_counts = {}
            for row in uncovered:
                reason = (row or {}).get("reason")
                reason_counts[reason] = \
                    reason_counts.get(reason, 0) + 1
            fixture_record["uncovered_reasons"] = reason_counts
            fixture_record["lottery_legs"] = len(
                lottery.get("legs") or [])
    return record


def _complete_fixture_coverage(built, verdicts, eligible,
                               ineligible, cfg, regen_time=None):
    """Every selected fixture makes a slip or carries a reason.

    Peter 23 Dec 2026: all selected fixtures make slips, no
    fixture dropped. Oracle distribution is one leg per
    fixture with fallthrough to the next qualifying market;
    GOAT verdicts carry one final pick per fixture, so the
    bridge is coverage completion into the overlap exempt
    Lottery ticket, complete forty when its sanity fence
    allows, plus a named reason for every fixture no slip can
    take: kickoff inside the buffer, thin data, audit bar,
    Under direction, clean floor, lottery fence, family or
    handicap share cap, nonsenior routing, or a full forty.
    The record rides on the lottery slip and the slips
    document envelope, so a silent drop fails the checklist.
    No fence is lowered and no slip is padded."""
    # The booking command line supplies regen_time as text.
    # Parse it once here, like every other consumer in this
    # module, before the buffer arithmetic below adds a
    # timedelta to it. An unparseable value fails closed.
    regen_time = _parse_time(regen_time)
    lottery = built.get("lottery_ticket")
    if lottery is None:
        return
    covered = set()
    for info in built.values():
        for leg in info.get("legs") or []:
            if leg.get("eventId"):
                covered.add(str(leg["eventId"]))
    ineligible_reason = {}
    for verdict, reason in ineligible or []:
        if isinstance(verdict, dict) and verdict.get("eventId"):
            ineligible_reason[str(verdict["eventId"])] = reason
    selected = [v for v in verdicts or []
                if isinstance(v, dict)
                and v.get("verdict") == "SELECTION"]
    no_bet = sum(1 for v in verdicts or []
                 if isinstance(v, dict)
                 and v.get("verdict") != "SELECTION")
    eligible_ids = {str(v["eventId"]) for v in eligible or []
                    if v.get("eventId")}
    legs = list(lottery.get("legs") or [])
    added = 0
    uncovered = []
    candidates = sorted(
        (v for v in selected
         if str(v.get("eventId")) not in covered
         and str(v.get("eventId")) in eligible_ids),
        key=lambda v: cplus_rank_key(v, "lottery_ticket"))
    for verdict in candidates:
        if len(legs) >= 40:
            break
        if is_nonsenior_leg(verdict) \
                or verdict.get("early_pass_done"):
            continue
        if not slip_admission(verdict, cfg, "lottery_ticket",
                              verdict=verdict)[0]:
            continue
        if _parity is not None and not (
                _parity.slip_admission_ok(
                    "lottery_ticket", verdict)
                and _parity.shippable_proof_ok(verdict)):
            continue
        if _contract is not None and _contract.leg_contract_reason(
                "lottery_ticket", verdict,
                booking_time=regen_time):
            # Coverage completion runs after the contract pass.
            # Re-adding a contract-excluded leg here bypassed audit
            # stale, quarantine and odds-age fences although this
            # function promises no fence is lowered. The approved
            # booking-safety fallback below keeps its own labelled
            # fences and forty-selected condition.
            continue
        # Lottery is exempt from overlap and concentration caps
        # (Peter, 23 Dec 2026); concentration is printed, and
        # the sanity fence in slip_admission still binds.
        legs = legs + [verdict]
        covered.add(str(verdict["eventId"]))
        added += 1
    if len(legs) < 40 and len(selected) >= 40:
        # Peter approved 23 Dec 2026: when the sanity fence
        # cannot reach forty although forty bookable selected
        # fixtures exist, Lottery alone falls back to booking
        # safety fences, labelled speculative. The forty selected
        # condition is binding: on a short remaining-fixtures
        # board the fallback added a quarantined leg and failed
        # the release gate instead of shipping Lottery short.
        # Clean slips keep
        # every accuracy fence. Booking safety means a real
        # priced market and outcome, no Under direction, senior
        # routing kept, thin data and NOT_SUPPORTED audit
        # still block, and kickoff outside the shared thirty
        # minute buffer. A stale gate false on an Arbiter
        # final does not block this labelled tier. The tier
        # relaxes pool membership and contract labels only: the
        # parity fences validator R31 judges on the shipped
        # ticket never relax. On 24 Dec 2026 this fallback
        # admitted a coherence quarantine leg (confidence 96.5
        # against implied 64.66) and a leg under the Lottery
        # confidence fence (49.9) because it judged confidence
        # against 20 and the coherence gap against 40, while
        # the slip note and R31 keep confidence at least 50
        # and the 25 point quarantine blocking on every slip.
        # A leg the parity audit would fail ships on no tier;
        # the ticket ships short with the uncovered reason
        # named instead.
        from datetime import datetime as _dt, timedelta as _td
        safety_added = 0
        for verdict in sorted(
                (v for v in selected
                 if str(v.get("eventId")) not in covered),
                key=lambda v: cplus_rank_key(v, "lottery_ticket")):
            if len(legs) >= 40:
                break
            if is_nonsenior_leg(verdict) \
                    or verdict.get("early_pass_done"):
                continue
            if verdict.get("thin_data") \
                    or audit_verdict(verdict) == "NOT_SUPPORTED" \
                    or is_under_direction(verdict):
                continue
            if verdict.get("synthetic") or not verdict.get("market") \
                    or not verdict.get("outcome"):
                continue
            # Parity admission is the one fence set for every
            # tier: coherence quarantine, the Lottery sanity
            # fence (odds band, confidence at least 50,
            # lower-bound floor, thin data), audit bars and
            # probability proof. Missing parity module fails
            # closed; an unjudged leg never enters on a label.
            if _parity is None or not (
                    _parity.slip_admission_ok(
                        "lottery_ticket", verdict)
                    and _parity.shippable_proof_ok(verdict)):
                continue
            if regen_time is not None:
                kickoff = verdict.get("kickoff_wat") or \
                    verdict.get("kickoff_utc")
                try:
                    ko = _parse_time(kickoff)
                except (TypeError, ValueError):
                    continue
                if ko is None:
                    continue
                buffer_minutes = (
                    _board_presentation.BOOKABLE_BUFFER_MINUTES
                    if _board_presentation is not None else 30)
                if ko <= regen_time + _td(
                        minutes=buffer_minutes):
                    continue
            leg = dict(verdict)
            leg["lottery_booking_safety_only"] = True
            labels = list(leg.get("speculative_labels") or [])
            if "booking_safety_only" not in labels:
                labels.append("booking_safety_only")
            leg["speculative_labels"] = labels
            legs = legs + [leg]
            covered.add(str(verdict["eventId"]))
            safety_added += 1
        if safety_added:
            added += safety_added
            lottery.setdefault("notes", []).append(
                "Lottery booking safety fallback: %d labelled "
                "speculative leg(s) added outside the clean "
                "pool and contract labels, under every parity "
                "fence the validator judges (coherence "
                "quarantine and the Lottery sanity fence "
                "included), because forty bookable selected "
                "fixtures exist; clean slips unchanged"
                % safety_added)
    if added:
        legs = sort_slip_legs("lottery_ticket", legs, cfg)
        lottery["legs"] = legs
        lottery["combined_odds"] = combined_odds(legs)
        disp, renamed, _rnote = achieved_display_name(
            "lottery_ticket", lottery["combined_odds"], cfg,
            n_legs=len(legs))
        lottery["display_name"] = disp
        lottery["renamed"] = renamed
        lottery.setdefault("notes", []).append(
            "fixture coverage completion: %d uncovered "
            "selected fixture(s) added to the overlap exempt "
            "Lottery ticket, complete forty when the sanity "
            "fence allows, never padded" % added)
    for verdict in selected:
        eid = str(verdict.get("eventId") or "")
        if eid in covered:
            continue
        if eid in ineligible_reason:
            reason = ineligible_reason[eid]
        elif is_nonsenior_leg(verdict):
            reason = "nonsenior_routing_not_in_nonsenior_slip"
        elif _contract is not None and _contract.leg_contract_reason(
                "lottery_ticket", verdict,
                booking_time=regen_time):
            reason = "slip_contract:" + str(
                _contract.leg_contract_reason(
                    "lottery_ticket", verdict,
                    booking_time=regen_time))
        elif _parity is not None:
            reasons = _parity.admission_reasons(
                "lottery_ticket", verdict)
            if reasons:
                reason = ";".join(reasons)
            elif len(legs) >= 40:
                reason = "lottery_full_40"
            else:
                reason = ("family_or_handicap_share_cap_or_"
                          "clean_capacity")
        elif len(legs) >= 40:
            reason = "lottery_full_40"
        else:
            reason = "clean_capacity"
        uncovered.append({"eventId": eid, "reason": reason})
    reason_counts = {}
    for row in uncovered:
        reason_counts[row["reason"]] = \
            reason_counts.get(row["reason"], 0) + 1
    lottery["fixture_coverage"] = {
        "selected": len(selected),
        "covered": len(selected) - len(uncovered),
        "no_bet": no_bet,
        "lottery_legs": len(legs),
        "coverage_added": added,
        "uncovered": uncovered,
        "uncovered_reasons": reason_counts,
    }


def _best40_rows_from_verdicts(verdicts):
    """Best 40 rows from verdict Arbiter stamps, or (None, {}).

    Slice 1 persists full engine legs on the stamp. Arbiter
    finals are the chosen engine leg of each signed selection
    verdict, exact identity, never an unsigned engine leg.
    """
    engine_legs, finals, by_event = [], [], {}
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        by_event[str(v.get("eventId"))] = v
        stamp = v.get("arbiter") or {}
        legs = stamp.get("engine_legs")
        if isinstance(legs, dict):
            # Copy before any proof carry, 30 Dec 2026: the
            # stamp record is never mutated. A verdict lower
            # bound triple rides onto an engine leg only where
            # the exact identity matches, market, specifier
            # and outcome, so a different leg never borrows
            # another leg number.
            legs = {name: (dict(value)
                           if isinstance(value, dict) else value)
                    for name, value in legs.items()}
            _verdict_id = (str(v.get("eventId")
                               or v.get("event_id") or ""),
                           v.get("market")
                           or v.get("market_name"),
                           v.get("specifier") or "",
                           v.get("outcome")
                           or v.get("selection_desc"))
            for _name in ("goat", "oracle"):
                _leg = legs.get(_name)
                if not isinstance(_leg, dict):
                    continue
                _leg_id = (str(_leg.get("event_id") or ""),
                           _leg.get("market"),
                           _leg.get("specifier") or "",
                           _leg.get("outcome"))
                _lb = v.get("lb_ev")
                if _lb is None:
                    _lb = v.get("lower_bound_ev")
                if _leg_id == _verdict_id and isinstance(
                        _lb, (int, float)) and not isinstance(
                        _lb, bool) and not isinstance(
                        _leg.get("lower_bound_ev"),
                        (int, float)):
                    _leg["lower_bound_ev"] = float(_lb)
                    _leg["lb_ev"] = float(_lb)
                    for _key in ("lb_basis", "p_push",
                                 "p_push_pct", "p_draw"):
                        if v.get(_key) is not None:
                            _leg[_key] = v[_key]
            engine_legs.append(legs)
            chosen = stamp.get("chosen_engine")
            if chosen in ("goat", "oracle") \
                    and v.get("verdict") == "SELECTION" \
                    and isinstance(legs.get(chosen), dict):
                final = dict(legs[chosen])
                final["source"] = "arbiter_final"
                final["chosen_engine"] = chosen
                finals.append(final)
    if not engine_legs:
        return None, {}
    # Admission judged before the take, lane 5996 child B:
    # the same parity admission the final guard in _record
    # applies to the generic leg, judged here on the ranked
    # pool so lawful removals refill in rank order instead of
    # shipping empty. The gate itself is unchanged.
    admit = None
    if _parity is not None:
        def admit(category, leg):
            probe = _best40_generic_leg(leg, by_event)
            allowed = _parity.slip_admission_ok(category, probe)
            reasons = [] if allowed else \
                _parity.proof_admission_reasons(category, probe)
            return allowed, reasons
    return _best40.build_best40(
        engine_legs, finals, admit=admit), by_event


def _best40_generic_leg(leg, by_event):
    """One Best 40 leg in the generic builder leg shape.

    Engine origin stamps on the leg and prints on the report card.
    Identity, odds and probability carry exactly as persisted.
    The de-vigged implied probability carries as a percent, the
    verdict leg convention, so slip admission can judge
    coherence. Without it coherence read unproven and every
    Best 40 leg failed admission on 29 Dec 2026.
    """
    v = by_event.get(str(leg["event_id"])) or {}
    out = {
        "eventId": leg["event_id"], "event_id": leg["event_id"],
        "home": v.get("home"),
        "away": v.get("away"), "league": v.get("league"),
        "kickoff_wat": v.get("kickoff_wat") or leg.get("kickoff"),
        "verdict": "SELECTION", "market": leg["market"],
        "specifier": leg.get("specifier") or "",
        "outcome": leg["outcome"], "odds": float(leg["odds"]),
        "raw_prob": round(float(leg["probability"]) * 100.0, 4),
        "confidence": round(float(leg["probability"]) * 100.0, 4),
        "c_hat": round(float(leg["probability"]) * 100.0, 4),
        "confidence_calibrated": round(
            float(leg["probability"]) * 100.0, 4),
        "engine_origin": leg["engine"],
        "engine": leg["engine"],
        # Probability and source in their own names, 30 Dec
        # 2026, beside the percent confidence spellings, so
        # admission, booking and report consumers never read
        # a missing proof field off a leg that held it.
        "probability": float(leg["probability"]),
        "source": leg.get("source") or leg["engine"],
        "sourced_from": "best40:%s" % leg["engine"],
        "early_pass_done": False,
    }
    if isinstance(leg.get("implied_prob"), (int, float)) \
            and not isinstance(leg.get("implied_prob"), bool):
        out["implied_prob"] = round(
            float(leg["implied_prob"]) * 100.0, 4)
    # Lower bound ev carries for the 29 Dec 2026 clean floor:
    # admission refuses a clean leg whose value is missing, so
    # dropping it here emptied Best 40 exactly as dropping
    # implied probability did. Engine legs spell it
    # lower_bound_ev, verdicts spell it lb_ev; the generic leg
    # carries both spellings from whichever record holds it.
    # Atomic lb identity: value, basis and push come from
    # one source only, and the verdict source counts only
    # when its exact identity matches this leg. Inheriting
    # a verdict lb_ev onto a different market or outcome
    # would judge this leg on another leg's number.
    _verdict_identity = {
        "eventId": v.get("eventId", v.get("event_id")),
        "market": v.get("market", v.get("market_name")),
        "specifier": v.get("specifier"),
        "outcome": v.get("outcome", v.get("selection_desc")),
    }
    _sources = [leg]
    if _parity is not None and \
            _parity.signed_leg_identity(out) == \
            _parity.signed_leg_identity(_verdict_identity):
        _sources.append(v)
    _lb_source = None
    for _src in _sources:
        _lb = _src.get("lb_ev")
        if _lb is None:
            _lb = _src.get("lower_bound_ev")
        if isinstance(_lb, (int, float)) \
                and not isinstance(_lb, bool):
            out["lb_ev"] = float(_lb)
            out["lower_bound_ev"] = float(_lb)
            for _key in ("lb_basis", "p_push", "p_push_pct",
                         "p_draw"):
                if _src.get(_key) is not None:
                    out[_key] = _src[_key]
            _lb_source = _src
            break
    # Market family, lower bound chance and the parity record
    # carry on the same terms as the lower bound value above:
    # from this engine leg itself, or from the verdict only
    # where the exact identity matches. Dropping them left
    # the shipped leg with no family for grading to resolve,
    # no lower bound chance for the proof identity check,
    # and no parity record for the fences that read it. A
    # different leg on the same fixture lends none of them,
    # and a missing field stays missing, never invented.
    # Security review, slice G: the same verified rebuild
    # the Best 40 cleaner applies, never a copied stamp. A
    # family the market identity does not prove drops, and
    # the next exact source may still supply a proven one.
    for _src in _sources:
        _family = _best40.verified_market_family(
            _src.get("market_family") or _src.get("family"),
            out["market"], out["outcome"])
        if _family is not None:
            out["market_family"] = _family
            break
    # The chance travels only when it proves the lower
    # bound value beside it. Borrowing a verdict chance
    # beside an engine leg value mixed two bases and broke
    # the identity on 56 gen1217 replay2 Best 40 legs. An
    # exact identity verdict chance that satisfies the
    # identity at the shipped odds may carry. A missing or
    # inconsistent chance is stamped by parity repricing.
    for _src in _sources:
        _raw_chance = _src.get("lb_chance")
        if not (isinstance(_raw_chance, (int, float))
                and not isinstance(_raw_chance, bool)
                and 0.0 <= _raw_chance <= 1.0):
            continue
        _lb_value = out.get("lb_ev")
        if isinstance(_lb_value, (int, float)):
            _push_id = out.get("p_push") or 0.0
            if out.get("lb_basis") != "push_included_v2":
                _push_id = 0.0
            if abs(float(_lb_value) - (
                    float(_raw_chance) * out["odds"]
                    + float(_push_id) - 1.0)) > 0.001:
                continue
        out["lb_chance"] = float(_raw_chance)
        break
    for _src in _sources:
        _parity_record = _best40.rebuild_parity_record(
            _src.get("parity"), out["event_id"], out["market"],
            out["specifier"], out["outcome"])
        if _parity_record is not None:
            out["parity"] = _parity_record
            break
    # GP Fix 3: every Best 40 generic leg carries its own ev_value
    # from its own probability, odds and push fraction, on the same
    # basis as the signed final restamp. A missing ev_value dropped
    # the leg at the proof fence on shape alone (31 Dec 2026).
    _own_odds = float(leg["odds"])
    _own_prob_pct = round(float(leg["probability"]) * 100.0, 4)
    _own_push = 0.0
    if _parity is not None:
        try:
            _own_push = _parity._push_frac(out) or 0.0
        except Exception:
            _own_push = 0.0
    if _own_odds > 1.0:
        out["ev_value"] = round(
            _own_prob_pct * _own_odds + _own_push * 100.0 - 100.0, 4)
        out["ev_printed_pts"] = round(out["ev_value"], 1)
        out["negative_ev"] = bool(out["ev_value"] < 0)
        _own_implied = _num(out.get("implied_prob"))
        if _own_implied is not None:
            _own_implied_pct = (_own_implied * 100.0
                                if _own_implied <= 1.0 else _own_implied)
            out["value_edge"] = round(
                _own_prob_pct + 0.5 * _own_push * 100.0
                - _own_implied_pct, 4)
            out["raw_edge"] = round(
                _own_prob_pct - _own_implied_pct, 4)
            out["claimed_raw_edge_pts"] = out["raw_edge"]
    # Freshness rides from the engine leg itself, or from the verdict
    # only on exact identity (market, specifier, outcome). A leg never
    # borrows another leg's age or retrieval stamp.
    _age_exact = False
    if _parity is not None:
        try:
            _age_exact = (
                _parity.signed_leg_identity(out)
                == _parity.signed_leg_identity(_verdict_identity))
        except Exception:
            _age_exact = False
    else:
        _age_exact = (
            str(out["eventId"]) == str(_verdict_identity.get("eventId"))
            and str(out.get("market") or "").strip()
            == str(_verdict_identity.get("market") or "").strip()
            and str(out.get("specifier") or "").strip()
            == str(_verdict_identity.get("specifier") or "").strip()
            and str(out.get("outcome") or "").strip()
            == str(_verdict_identity.get("outcome") or "").strip())
    for _key in ("odds_age_hours", "odds_retrieved_at",
                 "odds_snapshot_id"):
        _val = leg.get(_key)
        if _val is None and _age_exact:
            _val = v.get(_key)
        if _val is not None:
            out[_key] = _val
    if leg.get("market_id"):
        out["market_id"] = str(leg["market_id"])
        out["bookAs"] = {"market_id": str(leg["market_id"]),
                         "market_name": leg["market"],
                         "specifier": leg.get("specifier") or "",
                         "selection_desc": leg["outcome"]}
    for key in ("goat_probability", "oracle_probability",
                "agreement_gap", "agreement_stamped",
                "agreement_strong", "chosen_engine",
                # Best 40 rank proof, 2 Jan 2027: the fields
                # the category rank order is built from ride on
                # the generic leg, or the final sort and the
                # checklist judge a different order than the
                # Best 40 builder built.
                "data_tier", "story_family", "story_strength",
                "story_strength_percentile", "p_stats",
                "delta_p", "edge", "weaker_probability",
                "mean_probability"):
        if key in leg:
            out[key] = leg[key]
    # Exact-leg audit carries from the engine leg itself,
    # 2 Jan 2027, never from the verdict row: the signed
    # final audit judged a different leg whenever Arbiter
    # chose the other engine, and borrowing it would dress
    # this leg in evidence it never earned. Without the
    # carry the slip contract excluded every Best 40 leg as
    # audit_missing. A leg with no stamp stays unstamped
    # and the contract names that honestly.
    holder = leg.get("goal_verifier")
    if isinstance(holder, dict) and isinstance(
            holder.get("evidence_audit"), dict):
        # Bounded field copy, 2 Jan 2027 security review:
        # the same field list the Best 40 cleaner allows,
        # so a leg that reaches here without the cleaner
        # cannot echo hostile extra audit fields.
        _audit = holder["evidence_audit"]
        def _audit_text(name):
            value = _audit.get(name)
            return value[:256] if type(value) is str else None
        _verdict = _audit_text("verdict")
        _downgrade = _audit.get("verdict_before_downgrade")
        if _downgrade in ("WEAKLY_SUPPORTED", "UNVERIFIABLE",
                          "NOT_SUPPORTED"):
            _verdict = _downgrade
        _raw_faults = _audit.get("faults")
        _fault_list = [f[:128] for f in _raw_faults
                       if type(f) is str and len(f) <= 128
                       and all(32 <= ord(c) < 127
                               for c in f)][:20] \
            if isinstance(_raw_faults, (list, tuple)) else []
        # Malformed restrictive labels fail closed, 2 Jan
        # 2027 security review, same rule as the cleaner.
        if "verdict_before_downgrade" in _audit \
                and _downgrade not in (
                    None, "", "SUPPORTED",
                    "WEAKLY_SUPPORTED", "UNVERIFIABLE",
                    "NOT_SUPPORTED"):
            _verdict = "NOT_SUPPORTED"
            _fault_list = _fault_list + [
                "downgrade_label_unreadable"]
        if "faults" in _audit and (
                not isinstance(_raw_faults, (list, tuple))
                or len(_fault_list) != len(_raw_faults or [])):
            _verdict = "NOT_SUPPORTED"
            _fault_list = _fault_list + ["faults_unreadable"]
        _selfcheck = leg.get("engine_selfcheck")
        _self_audit = _selfcheck.get("evidence_audit") \
            if isinstance(_selfcheck, dict) else None
        if (str(leg.get("evidence_verdict") or "")
                .strip().upper() in (
                    "NOT_SUPPORTED", "UNVERIFIABLE",
                    "WEAKLY_SUPPORTED") \
                or leg.get("evidence_audit_stale") \
                or (isinstance(_self_audit, dict)
                    and str(_self_audit.get("verdict") or "")
                    .strip().upper() in (
                        "NOT_SUPPORTED", "UNVERIFIABLE",
                        "WEAKLY_SUPPORTED"))):
            _verdict = "NOT_SUPPORTED"
            _fault_list = _fault_list + [
                "restrictive_label_on_leg"]
        if _fault_list and _verdict in ("SUPPORTED",
                                        "WEAKLY_SUPPORTED"):
            _verdict = "NOT_SUPPORTED"
        if _audit.get("stale") \
                or _audit.get("evidence_stale"):
            _verdict = "NOT_SUPPORTED"
            if "audit_stale" not in _fault_list:
                _fault_list = _fault_list + ["audit_stale"]
        _stamp = {
            "verdict": _verdict,
            "faults": _fault_list,
            "audited_eventId": _audit_text("audited_eventId"),
            "audited_market": _audit_text("audited_market"),
            "audited_specifier":
                _audit_text("audited_specifier") or "",
            "audited_outcome": _audit_text("audited_outcome"),
            "audited_odds": _num(_audit.get("audited_odds")),
            "method": _audit_text("method"),
        }
        _stamp["evidence_key"] = {
            "eventId": _stamp["audited_eventId"],
            "market": _stamp["audited_market"],
            "specifier": _stamp["audited_specifier"],
            "outcome": _stamp["audited_outcome"],
            "odds": _stamp["audited_odds"]}
        out["goal_verifier"] = {"evidence_audit": _stamp}
    # Alternative leg proof, 2 Jan 2027: a Best 40 leg from
    # the engine Arbiter did not choose sits beside a
    # different signed final by design, and the board
    # verifier refused every such leg as
    # booked_leg_alt_proof_missing once Best 40 shipped.
    # Stamp the same proof triple the family categories
    # carry: board pick from the verdict row, slip leg from
    # this exact leg, reason naming the Best 40 engine pool.
    # The signed final itself is never moved or renamed.
    _board = {"market": v.get("market")
              or v.get("market_name"),
              "specifier": v.get("specifier") or "",
              "outcome": v.get("outcome")
              or v.get("selection_desc"),
              "odds": _num(v.get("odds"))}
    out["board_pick"] = _board
    out["slip_leg"] = {"market": out["market"],
                       "specifier": out["specifier"],
                       "outcome": out["outcome"],
                       "odds": out["odds"]}
    out["is_alt"] = (
        str(_board["market"] or "") != str(out["market"])
        or str(_board["specifier"] or "")
        != str(out["specifier"])
        or str(_board["outcome"] or "") != str(out["outcome"]))
    out["alt_reason"] = (
        "Best 40 %s engine pool leg; board pick is %s %s, "
        "slip leg is %s %s"
        % (leg["engine"], _board["market"], _board["outcome"],
           out["market"], out["outcome"])
        if out["is_alt"] else
        "Best 40 %s engine pool leg matches the board pick"
        % leg["engine"])
    return out


def build_slips(verdicts, board_lists=None, cfg=None, exclude_event_ids=None,
                regen_time=None, consensus=None, events=None,
                enrichment=None, league_table=None, stakes_labels=None,
                stakes_parsed_path=None, stakes_as_of=None,
                team_mapping=None, enforce_strict_tier=None,
                sharp_closes=None, story_verdicts=None,
                day_effect=None, run_dir=None, board_type="main"):
    """Build the approved slips from verdicts carrying goal_verifier
    blocks (14 with the Phase 4 flag ON — the adopted slip list,
    including Top 5 and Goal Rush — 13 with it OFF, top_5 dropped).
    board_lists is accepted and IGNORED (the old merge board
    lists no longer exist; pools are computed here among eligible legs
    only) — kept so existing callers keep working.

    ``sharp_closes`` (optional, F5b): {eventId: sharp_close} in the
    scoring.py sharp_history shape. When given, every SELECTION
    verdict is annotated with its sharp edge + the report-only flag
    (sharp_edge.attach_sharp_edges) BEFORE eligibility and ranking,
    so the "sharp_edge" rank key can order on it and the flag rides
    on the leg into slips.json and the report. With None (the
    default) the feature is inert: no leg is annotated, no ranking
    changes, no flag is set. The flag never changes membership --
    eligibility() does not read sharp_edge, and a flagged leg stays
    eligible. The sharp closes at selection time are the F5a live
    samples (at most 7 fixtures/day within quota); legs without a
    close carry sharp_edge "not_available", never zero.

    Phase 4 (10 Dec 2026, flag ON only): when sharp_closes is None
    or {} -- no Pinnacle closes exist on disk at all (the December
    quota-exhausted case) -- every SELECTION verdict still gets its
    sharp_edge record, as "not_available" with the honest gap
    reason (SHARP_GAP_REASON), and every slip's notes record the
    gap, instead of no record at all. When closes DO exist, flag ON
    also carries the raw quoted Pinnacle closing odds on each
    available record ("closing_odds", beside "fair_odds"). Flag OFF
    keeps the base behaviour above exactly.

    ``story_verdicts`` (optional, D-23): the story selector's
    verdicts for the day — a loaded {eventId: story-verdict} dict,
    a {"verdicts": [...]} doc, a bare list, or a path to
    story_verdicts.json. When given, every SELECTION verdict is
    annotated with its story conviction (data tier, story strength,
    stats chance, edge) BEFORE eligibility and ranking, so the
    "story_conviction" rank key can order on it and the annotation
    rides on the leg into slips.json and the report. With None (the
    default) no leg is annotated and a category ranked by
    story_conviction falls back to combined-score order, recorded
    on the slip — never silent. The conviction never changes
    membership: eligibility() does not read story_conviction, and a
    leg without one stays eligible.

    ``consensus`` (optional): a loaded consensus dict, a path to a
    consensus file, or None — passed to the D8 slip-level consensus
    check only; None means that check reports "no_consensus" and the
    other two honesty checks still run.

    ``events`` (optional): the events inventory for the three_odds
    calibrated pool — a loaded events.json list, a path to it, or
    None. With None the pool is empty (the FT Over 1.5 price cannot be
    sourced) and three_odds books empty with the reason recorded.
    ``enrichment`` (optional): the enrichment dict keyed by eventId
    (a path, a dict, or None). ``league_table`` (optional): the B2
    league base-rate table (a path, a dict, or None — None tries the
    default league_base_rates.json beside this module).
    ``stakes_labels`` (optional): the tier1_stakes.label_board output
    ({eventId: label-dict}); when None and ``stakes_parsed_path`` is
    given, the board is labelled here from that path + ``stakes_as_of``
    (+ ``team_mapping``). With neither, the stakes gates fail open.
    ``enforce_strict_tier`` (optional): overrides the config
    "strict_tier" flag for three_odds (default False — see
    _tier1_gates). All Tier 1 inputs are keyword-only and
    backward-compatible: existing callers that pass none of them get
    the degraded-but-honest Tier 1 behaviour (global prior / league
    mean, stakes fail-open), recorded in the slip notes.

    No nesting cap (removed 7 Dec 2026, Peter's decision): a fixture may
    appear in any number of slips.

    Returns an ordered dict in board order: name -> {"legs": [...],
    "qualified": int, "category": <config entry>, "combined_odds": float,
    "shortfall": str | None, "notes": [str, ...], "honesty": {...},
    "joint_rates": {...}}.
    "qualified" is the pool size. The output slip list is
    asserted to be exactly the approved slips (14 flag ON, 13 flag
    OFF); no retired category can be built. "honesty" is the D8 diagnostics dict (report-only:
    it never removes or re-orders a leg). "joint_rates" is the §9.1
    shared printing (joint hit rate, joint c_hat, market-implied
    joint, break-even) — populated for Tier 1, break-even only for
    slips whose legs do not yet carry the joint inputs."""
    if board_type not in _empty_gate.BOARD_TYPES:
        raise ValueError(
            "board_type must be declared before building as main, "
            "remaining-fixtures or early")
    if cfg is None:
        cfg = load_config()
    elif isinstance(cfg, str):
        cfg = load_config(cfg)
    # F-333 family haircut on copies: ranking/gate edges shrunk by
    # partial-pooling family gap; original verdicts untouched. Runs
    # here so report and booker build identical slips.
    verdicts = [haircut_copy(v) if isinstance(v, dict) else v
                for v in verdicts]
    # Phase 4: flag ON builds all 14 approved slips; flag OFF builds
    # 13 (phase4_only categories — top_5 — are dropped).
    approved = _effective_approved(cfg)
    retired = set(cfg.get("retired") or [])
    build_order = (cfg.get("global") or {}).get("build_order") or approved
    cats = {c["name"]: c for c in cfg["categories"]}
    # F5b: annotate SELECTION verdicts with their sharp edge + the
    # report-only flag BEFORE eligibility and ranking (the legs ARE
    # these dicts, so the annotation rides into the pools, the slips,
    # and -- via build_report -- slips.json and the report). The flag
    # never changes membership: eligibility() does not read it.
    # Phase 4 (flag ON only): no closes on disk (None, or {} -- the
    # December quota-exhausted case) still annotates every leg, as
    # not_available with the honest gap reason, instead of leaving
    # no record at all; closes that DO exist also carry the raw
    # quoted Pinnacle close on the record. Flag OFF is base exactly.
    phase4 = _phase4_flag_on()
    sharp_missing_reason = None
    sharp_include_raw_close = False
    effective_closes = sharp_closes
    if phase4 and _SHARP_EDGE_AVAILABLE:
        sharp_include_raw_close = True
        if not sharp_closes:
            effective_closes = {}
            sharp_missing_reason = SHARP_GAP_REASON
    sharp_summary = None
    if effective_closes is not None:
        if _SHARP_EDGE_AVAILABLE:
            sharp_summary = sharp_edge.attach_sharp_edges(
                [v for v in verdicts
                 if isinstance(v, dict) and v.get("verdict") == "SELECTION"],
                effective_closes,
                missing_reason=sharp_missing_reason,
                include_raw_close=sharp_include_raw_close)
        else:
            sharp_summary = {"sharp_edge_unavailable": True}
    # D-23: annotate SELECTION verdicts with their story conviction
    # BEFORE eligibility and ranking (same pattern as the sharp edge:
    # the legs ARE these dicts, so the annotation rides into the
    # pools, the slips, and -- via build_report -- slips.json and the
    # report). The conviction never changes membership: eligibility()
    # does not read story_conviction.
    attach_story_conviction(
        [v for v in verdicts
         if isinstance(v, dict) and v.get("verdict") == "SELECTION"],
        story_verdicts)
    eligible, ineligible = eligible_legs(
        verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude_event_ids)
    # Slice A ranking inside eligibility (19 Dec 2026 wiring).
    # Counts and coverage denominators stay on the original
    # eligible list; every pool, refill and alternative input
    # below reads ranked_eligible so a gate-false leg cannot
    # re-enter through a backfill path.
    ranked_eligible, _gate_false_dropped = _ranked_eligible(
        eligible, ineligible)
    pools = compute_pools(ranked_eligible, cfg)
    # D-23 coverage, over the legs that can actually enter a slip:
    # how many eligible legs carry a conviction. The odds slips
    # report this (see below); a silent fallback is not allowed.
    _cov_with = sum(1 for v in eligible
                    if _story_conviction_key(v) is not None)
    _cov_total = len(eligible)
    built = {}
    # Freeze lawful core pools before category building choices
    # and before every allocation pass. Three Odds adds its
    # admitted Tier 1 pool during its build, before allocation.
    _lawful_core_pool = {}
    for _core_name in _empty_gate.CORE_CATEGORIES:
        if _core_name == "three_odds":
            # Filled from the admitted Tier 1 pool during the
            # Three Odds build below. Any-market selected legs
            # never count toward Tier 1 feasibility.
            _lawful_core_pool[_core_name] = []
            continue
        _core_cat = cats.get(_core_name)
        if _core_cat is None:
            _lawful_core_pool[_core_name] = []
            continue
        try:
            _pool = category_pool(
                _core_cat, ranked_eligible, verdicts, cfg)
        except Exception:  # noqa: BLE001 - no proof, stays feasible
            _pool = None
        _lawful_core_pool[_core_name] = None if _pool is None else [
            {"eventId": leg.get("eventId"),
             "odds": _num(leg.get("odds")),
             "p_model_pct": _num(leg.get("p_model_pct")),
             "confidence": _num(leg.get("confidence"))}
            for leg in _pool if isinstance(leg, dict)]
    _tier1_lawful_pool = []
    _tier1_lawful_pool_enhanced = []

    # F-260 (10 Dec 2026): the Overnight slip is a RECORD of the
    # already-booked early-pass code, not a fresh build — resolve the
    # early slip's legs here so the category loop can carry them
    # verbatim. None when no early slip exists (pool build fallback).
    early_overnight_legs = _early_overnight_legs(verdicts)

    def _record(name, legs, qualified, shortfall=None, notes=None):
        legs = _one_leg_per_fixture(list(legs))
        # Doctrine (14 Dec audit): handicap family cap <=35% of legs
        # per slip, replaced by story-aligned non-handicap
        # alternatives from the category's own pool where the build
        # kind has one; quota/band slips preserve count and label
        # the cap unmet rather than break their definition. The
        # carried Overnight slip is already booked -- never rebuilt.
        _cat = cats[name]
        _build = _cat.get("build") or {}
        _pre_excluded = _CLEAN_EXCLUSIONS.pop(name, 0)
        if _pre_excluded:
            notes = list(notes or []) + [
                ("Lottery sanity fence: %d leg(s) excluded "
                 "before the take; ticket filled from the "
                 "eligible selected pool" % _pre_excluded
                 if name == "lottery_ticket" else
                 "clean slip cautious value margin gate: %d "
                 "below-floor leg(s) "
                 "excluded before the take; slip filled from "
                 "the admitted pool" % _pre_excluded)]
        # Slice 2, softened 16 Dec: clean slips exclude legs
        # failing the clean gate (push-corrected lb_ev below
        # -0.218, or lb_ev missing; Peter, 16 Dec 09:15 WAT);
        # Lottery (and the already-booked Overnight record) keep
        # them labelled on the slip face. Non-verdict legs without
        # a passing parity record never ship on any slip.
        # Best 40 legs pass the same parity and proof gate.
        # Exempting the kind shipped all 146 Best 40 legs
        # parity absent in gen1217 replay2, with proof fields
        # missing or on a borrowed basis, R31 board wide.
        # Admission refill already judged the ranked pool, so
        # a parity failure here ships the category short with
        # the removal named, never padded.
        if _parity is not None and legs:
            _by_id = {str(v.get("eventId")): v for v in verdicts
                      if isinstance(v, dict)}
            _kept = []
            _parity_removed = 0
            for _leg in legs:
                _v = _by_id.get(str(_leg.get("eventId") or ""))
                if _v is None and name == "overnight" and \
                        _leg.get("early_pass_done"):
                    # F-260 carried record: already booked by the
                    # early pass, its fixtures are gone from the
                    # main verdicts, and it cannot be unbooked.
                    # It ships as the labelled record (leg_parity
                    # label-only exception), never rebuilt; the
                    # orphan rule below is for fresh slips.
                    _parity.ensure_lb_fields(_leg)
                    _kept.append(_leg)
                    continue
                if _v is None:
                    # Orphan leg: no verdict to judge parity
                    # against, so it never ships (slice B).
                    _parity_removed += 1
                    continue
                if not _parity.is_verdict_leg(_leg, _v) or \
                        _parity.parity_required(_leg):
                    if not (_leg.get("parity") or {}).get("ok"):
                        _parity.stamp_parity(_leg, _v)
                    if not (_leg.get("parity") or {}).get("ok"):
                        _parity_removed += 1
                        continue
                _parity.ensure_lb_fields(_leg)
                if not _parity.shippable_proof_ok(_leg) or \
                        not _parity.verdict_r25_ok(_v):
                    _parity_removed += 1
                    continue
                _kept.append(_leg)
            legs = _kept
            legs, _lb_removed, _label = \
                _parity.apply_clean_lb_filter(name, legs)
            notes = list(notes or [])
            if _parity_removed:
                notes.append(
                    "parity gate: %d non-verdict leg(s) removed "
                    "(direction, cautious value margin, calibration, "
                    "estimated chance and evidence "
                    "parity failed); ships short, never padded"
                    % _parity_removed)
            if _lb_removed:
                notes.append(
                    "clean-slip gate: %d leg(s) excluded "
                    "(push corrected cautious value margin below "
                    "minus 0.218, or cautious value margin "
                    "missing); ships short, never padded"
                    % len(_lb_removed))
            if _label:
                notes.append(_label)
            # Removing lb_ev legs can push halves share over the
            # cap; trim lowest-ranked halves legs back under it.
            if name in _parity.CLEAN_CATEGORIES and \
                    name not in ("halves_10", "singles_basket"):
                _trimmed = 0
                while len(legs) > 1 and halves_share(legs) > 0.35:
                    for _i in range(len(legs) - 1, -1, -1):
                        if _is_halves_leg(legs[_i]):
                            legs.pop(_i)
                            _trimmed += 1
                            break
                    else:
                        break
                if _trimmed:
                    notes.append(
                        "halves cap after clean gate: %d halves "
                        "leg(s) trimmed to hold share <=35%%"
                        % _trimmed)
        if _doctrine is not None and legs and name not in (
                "singles_basket", "lottery_ticket") and \
                _build.get("kind") != "best40" and not _build.get(
                "definition_caps_exempt") and not (
                name == "overnight" and any(
                    v.get("early_pass_done") for v in legs)):
            _alts = []
            if _build.get("kind") in ("top_n", "accumulate") and not \
                    _build.get("pool_source"):
                try:
                    _pool = _filtered_pool(_cat, ranked_eligible, cfg)
                except Exception:  # noqa: BLE001 -- cap never crashes
                    _pool = []
                _alts = sorted(
                    (v for v in _pool
                     if not _doctrine.is_handicap(v)
                     and _doctrine.leg_story_aligned(v)
                     and (_parity is None
                          or _parity.slip_admission_ok(name, v))),
                    key=lambda v: cplus_rank_key(v, name))
            _preserve = bool(_build.get("quota")
                             or _build.get("target")
                             or _build.get("kind") in (
                                 "first_reach", "composite_first_reach")
                             or name in _doctrine.LOTTERY_CATEGORIES)
            legs, _cap = _doctrine.apply_handicap_cap(
                legs, _alts, preserve_count=_preserve)
            _note = _doctrine.cap_note(name, _cap)
            notes = list(notes or [])
            if _note:
                notes.append(_note)
            if name in _doctrine.LOTTERY_CATEGORIES and \
                    _doctrine.ev_rank_on():
                notes.append(
                    "doctrine EV ranking exempt: Lottery ticket is a "
                    "labelled lottery (w-hat=0, no edge claimed)")
            elif _doctrine.ev_rank_on() and legs:
                _neg = sum(1 for v in legs
                           if (_doctrine.point_ev(v) or 0) < 0)
                notes.append(
                    "doctrine EV ranking: lower-bound EV inside "
                    "penalty tier; %d/%d legs negative-EV on own "
                    "numbers (w-hat=0, no edge claimed)"
                    % (_neg, len(legs)))
        # Slice 6 direction caps (15 Dec audit): printed on every
        # slip, enforced here with story-aligned alternatives from
        # the eligible pool; quota/band slips preserve count and
        # label UNMET. Carried Overnight is already booked.
        if legs and _build.get("kind") != "best40" and not (
                name == "overnight" and any(
                    v.get("early_pass_done") for v in legs)):
            notes = list(notes or [])
            # Story-aligned alternatives first, then the rest of
            # the eligible pool: restricting to story-aligned only
            # starved small slips (6/87 eligible on 10 Dec) and
            # dropped Top 5 to zero legs instead of replacing.
            _pool = []
            if _direction is not None and _build.get("kind") in (
                    "top_n", "accumulate") and not _build.get(
                    "pool_source"):
                try:
                    _pool = _filtered_pool(_cat, ranked_eligible, cfg)
                except Exception:  # noqa: BLE001 -- cap never crashes
                    _pool = []
            _alts = sorted(
                _pool,
                key=lambda v: (
                    0 if (_doctrine is not None
                          and _doctrine.leg_story_aligned(v)) else 1,
                    cplus_rank_key(v, name)))
            _preserve_dc = bool(_build.get("quota")
                                or _build.get("target")
                                or _build.get("kind") in (
                                    "first_reach",
                                    "composite_first_reach")
                                or name in (
                                    _doctrine.LOTTERY_CATEGORIES
                                    if _doctrine else ()))
            legs = _one_leg_per_fixture(_apply_direction_caps(
                name, legs, _alts, _preserve_dc, notes,
                run_dir=run_dir,
                definition_exempt=bool(_build.get(
                    "definition_caps_exempt"))
                or name == "singles_basket"))
        # Final admission guard: doctrine/direction swaps must not
        # reintroduce legs failing slip admission (clean gate,
        # coherence quarantine, Lottery fence), or excess halves
        # legs, after the parity gate. Removals are recorded.
        if _parity is not None and name != "overnight":
            legs, _removed, _label = _parity.apply_clean_lb_filter(
                name, legs)
            if _removed:
                notes = list(notes or [])
                notes.append(
                    "slip admission gate: %d leg(s) removed (%s); "
                    "ships short, never padded"
                    % (len(_removed), "; ".join(
                        "%s v %s: %s" % (
                            l.get("home"), l.get("away"),
                            ",".join(_parity.admission_reasons(
                                name, l)) or "inadmissible")
                        for l in _removed)))
            if _label and _label not in (notes or []):
                notes = list(notes or []) + [_label]
            if name in _parity.CLEAN_CATEGORIES and \
                    name not in ("halves_10", "singles_basket"):
                while len(legs) > 1 and halves_share(legs) > 0.35:
                    for _i in range(len(legs) - 1, -1, -1):
                        if _is_halves_leg(legs[_i]):
                            legs.pop(_i)
                            break
                    else:
                        break
        # Booking cap reserve (23 Dec 2026): generic accumulate
        # and top_n slips must ship the family/handicap cap-clean
        # composition the booking gate keeps, with excess pool
        # legs left outside as backfill reserve. Building cap
        # excess consumed the whole admitted pool on Long 100+
        # and Lottery, so gate trims at booking could not refill.
        if legs and name != "overnight" and _build.get("kind") in (
                "accumulate", "top_n") and not _build.get(
                "pool_source") and not _build.get(
                "definition_caps_exempt"):
            try:
                _reserve_pool = _filtered_pool(
                    _cat, ranked_eligible, cfg)
            except Exception:  # noqa: BLE001 - cap pass never crashes
                _reserve_pool = []
            legs, _reserve_notes = apply_booking_cap_reserve(
                name, legs, _reserve_pool, cfg)
            if _reserve_notes:
                notes = list(notes or []) + _reserve_notes
        assert len({v["eventId"] for v in legs}) == len(legs), (
            f"{name}: a fixture appears twice in one slip")
        combined = combined_odds(legs) if legs else None
        notes = list(notes or [])
        # D-21: rename an odds-target slip that fell short to what it
        # actually achieved. The internal name stays the stable key;
        # display_name is what slips.json, the report, the booker and
        # the delivered message show.
        disp_name, renamed, rename_note = achieved_display_name(
            name, combined, cfg, n_legs=len(legs))
        if renamed:
            notes.append(rename_note)
        # F5b: one board-visible line per slip when sharp closes were
        # supplied (or when the module was missing, saying so).
        if sharp_summary is not None:
            if sharp_summary.get("sharp_edge_unavailable"):
                notes.append(
                    "sharp edge unavailable (sharp_edge.py not beside "
                    "slip_builder.py -- legs built without it)")
            else:
                notes.append(
                    "sharp edge: %d/%d legs with a Pinnacle close, "
                    "%d flagged strongly negative (< %.1f%%)"
                    % (sharp_summary["n_available"],
                       sharp_summary["n_legs"],
                       sharp_summary["n_flagged"],
                       sharp_edge.SHARP_EDGE_FLAG_THRESHOLD_PCT))
                # Phase 4 (flag ON only): when no leg has a close,
                # say why on the board instead of silently building
                # without a sharp reference.
                if phase4 and sharp_summary["n_available"] == 0:
                    notes.append(
                        "Pinnacle close unavailable -- December quota "
                        "exhausted (no sharp_closing.json closes on "
                        "disk)")
        # D8: honesty diagnostics are report-only and attached here so
        # every slip carries them whatever its build kind was.
        if _HONESTY_AVAILABLE:
            honesty = slip_honesty.honesty_for_slip(
                name, legs, combined_odds=combined, consensus=consensus)
        else:
            honesty = {"slip": name, "status": "unavailable",
                       "note": "slip_honesty.py not importable — "
                               "D8 checks skipped, slips built as usual"}
        # §9.1: the shared joint-rate printing. joint_input comes from
        # the category build config (Tier 1: "p_model"); categories
        # without one get None joints and only break_even — the
        # all-slips rollout is a follow-on.
        joint_rates = slip_joint_rates(
            legs, cat["build"].get("joint_input"))
        # P2-1: naive / dependence-adjusted / conservative lower-bound
        # joint + lottery label, printed and recorded per slip.
        # Label-only: never rebuilds, removes or re-ranks a leg.
        joint_honesty = None
        if _p2 is not None:
            try:
                joint_honesty = _p2.joint_honesty(
                    name, legs, combined_odds=combined,
                    day_effect=day_effect)
                _jl = _p2.joint_line(joint_honesty)
                if _jl:
                    notes.append(_jl)
            except Exception:  # noqa: BLE001 - honesty never blocks
                joint_honesty = {"slip": name, "status": "unavailable"}
        built[name] = {
            "legs": legs,
            "qualified": qualified,
            "category": cats[name],
            "combined_odds": combined,
            "display_name": disp_name,
            "renamed": renamed,
            "shortfall": shortfall,
            "notes": list(notes or []),
            "honesty": honesty,
            "joint_rates": joint_rates,
            "joint_honesty": joint_honesty,
        }

    _GOAL_RUSH_WITHOUT[0] = None  # B34: no stale stash across boards
    _best40_cache = []
    for name in build_order:
        if name not in approved:
            # Phase 4: a phase4_only category (top_5) is not built
            # while the flag is OFF — the build order lists all 14.
            continue
        cat = cats[name]
        kind = cat["build"]["kind"]
        _DOCTRINE_CATEGORY[0] = name
        # F-260 (10 Dec 2026): the config carries "source": "early_pass"
        # at the CATEGORY level (not inside build) — check both so a
        # category-level source is honoured (F-266: the first carry
        # never triggered because the check looked only inside build).
        if ((cat.get("source") == "early_pass"
             or cat["build"].get("source") == "early_pass")
                and early_overnight_legs is not None):
            # F-260: carry the early-pass Overnight slip verbatim.
            # The kickoff-filtered pool cannot produce it (the early
            # legs have kicked off by slip-build time), and a fixed
            # top_n cannot either (the early slip's leg count varies
            # by day). The carried legs keep early_pass_done=True so
            # the composite still excludes them; the config's n /
            # max_legs do not truncate a carried slip.
            _record(name, list(early_overnight_legs),
                    len(early_overnight_legs), None,
                    ["Carried verbatim from the early pass "
                     "(early_slips.json), already booked, never "
                     "re-booked."])
        elif kind == "best40":
            # Best 40 builder, slice 3, Peter 28 Dec 2026.
            # Engine legs ride the Arbiter stamp slice 1
            # persists on each verdict. The settled ranking,
            # refill and exact agreement build the row; booking
            # and SportyBet links landed in slice 4 downstream.
            # No stamp records empty with the reason named,
            # never filled from the eligible pool, never padded.
            # Optional class: never withholds the board.
            if not _best40_cache:
                _best40_cache.append(
                    _best40_rows_from_verdicts(verdicts))
            _rows, _by_event = _best40_cache[0]
            if _rows is None:
                _record(name, [], 0,
                        "no engine legs supplied: Best 40 pool "
                        "absent, empty with reason named",
                        ["no engine legs supplied, never padded"])
            else:
                _row = _rows[name]
                _legs = [_best40_generic_leg(leg, _by_event)
                         for leg in _row["legs"]]
                _record(name, _legs, _row["qualified"],
                        _row["shortfall"], list(_row["notes"]))
        elif kind == "top_n":
            legs, qualified, shortfall, notes = _build_top_n(
                cat, ranked_eligible, cfg, verdicts=verdicts)
            _record(name, legs, qualified, shortfall, notes)
        elif kind == "accumulate":
            if cat["build"].get("pool_source") == "totals_best_line":
                # NE25: three_odds sources from the whole day's evaluated
                # totals best lines, not from the selected legs — so it
                # reads the full verdicts (not the Q1+Q2-eligible list)
                # and carries its own exclusion reasons as notes.
                legs, qualified, shortfall, notes = _build_totals_best_line(
                    cat, verdicts, cfg, regen_time=regen_time,
                    exclude_event_ids=exclude_event_ids,
                    sharp_closes=effective_closes,
                    sharp_missing_reason=sharp_missing_reason,
                    sharp_include_raw_close=sharp_include_raw_close)
                _record(name, legs, qualified, shortfall, notes)
            elif cat["build"].get("pool_source") == "tier1_calibrated_pool":
                # Tier 1 calibrated pool (4 Dec 2026, C2/C5): every
                # main-run fixture rated by tier1_ratings, gated by
                # the §2.1/§2.2 support test, ranked c_hat-first,
                # booked as FT Over 1.5 at live book odds from the
                # events inventory. Reads the full verdicts, like
                # NE25. The Tier 1 inputs (enrichment, league table,
                # stakes labels/paths) are passed through from
                # build_slips; with none supplied the pool degrades
                # gracefully (see _build_tier1_calibrated_pool).
                _tier1_proof = {}
                legs, qualified, shortfall, notes = _build_tier1_calibrated_pool(
                    cat, verdicts, cfg, events=events,
                    enrichment=enrichment, league_table=league_table,
                    stakes_labels=stakes_labels,
                    stakes_parsed_path=stakes_parsed_path,
                    stakes_as_of=stakes_as_of,
                    team_mapping=team_mapping,
                    regen_time=regen_time,
                    exclude_event_ids=exclude_event_ids,
                    enforce_strict_tier=enforce_strict_tier,
                    sharp_closes=effective_closes,
                    sharp_missing_reason=sharp_missing_reason,
                    sharp_include_raw_close=sharp_include_raw_close,
                    run_dir=run_dir,
                    lawful_pool_sink=(
                        _tier1_lawful_pool
                        if name == "three_odds"
                        else (_tier1_lawful_pool_enhanced
                              if name == "three_odds_enhanced"
                              else None)),
                    tier1_proof_sink=_tier1_proof)
                _record(name, legs, qualified, shortfall, notes)
                if _tier1_proof:
                    built[name]["tier1_pool_proof"] = _tier1_proof
            else:
                legs, qualified, shortfall, notes = _build_accumulate(
                    cat, ranked_eligible, cfg, verdicts=verdicts)
                _record(name, legs, qualified, shortfall, notes)
        elif kind == "pool_union":
            legs, qualified, shortfall, notes = _build_pool_union(
                cat, pools)
            _record(name, legs, qualified, shortfall, notes)
        elif kind == "first_reach":
            source = built[cat["build"]["source_slip"]]["legs"]
            legs, qualified, shortfall, notes = _build_first_reach(
                cat, source)
            _record(name, legs, qualified, shortfall, notes)
        elif kind == "composite_first_reach":
            # The rest pool is the union of the Tier 5 slips' legs —
            # Tier 5 membership comes from the config (tier == 5), not
            # from a hardcoded list. Only slips actually built this
            # run count (flag OFF: top_5 is not built, so it cannot
            # contribute legs).
            tier5_names = [c["name"] for c in cfg["categories"]
                           if c.get("tier") == 5
                           and c["name"] in approved]
            tier5_legs = []
            for t5 in tier5_names:
                tier5_legs.extend(built[t5]["legs"])
            legs, qualified, shortfall, notes = _build_composite(
                cat, built, tier5_legs, cfg)
            _record(name, legs, qualified, shortfall, notes)
        else:  # pragma: no cover - load_config rejects unknown kinds
            raise SlipConfigError(f"unknown build kind {kind!r}")
    _DOCTRINE_CATEGORY[0] = None
    # D-23: when an odds-target slip is ranked by story conviction,
    # say on the slip how many of its pool legs actually carried one.
    # A slip ranked with no conviction at all (no story verdicts
    # supplied) says so too — the combined-score fallback is
    # recorded, never silent. A fully-covered board carries no note.
    _odds_conviction = [name for name in ("hundred_odds",
                                          "thousand_odds")
                        if (cats.get(name) or {}).get("rank_key")
                        == "story_conviction"]
    if _odds_conviction:
        if story_verdicts is None:
            _cov_note = ("story conviction unavailable (no story "
                         "verdicts supplied), ranked by combined score")
        elif _cov_with < _cov_total:
            _cov_note = ("story conviction on %d/%d eligible legs; "
                         "%d leg(s) without a story verdict ranked by "
                         "combined score" % (_cov_with, _cov_total,
                                            _cov_total - _cov_with))
        else:
            _cov_note = None
        if _cov_note:
            for _name in _odds_conviction:
                if _name in built:
                    built[_name]["notes"].append(_cov_note)
    for _name, _info in built.items():
        _reason, _counts = _empty_reason_and_counts(
            _name, _info, verdicts, eligible, ineligible)
        _info["empty_reason"] = _reason
        _info["pool_counts"] = _counts
    out = {name: built[name] for name in approved}
    # The output slip list is exactly the approved slips, in board
    # order; no retired category may be built.
    assert list(out) == approved, (
        f"slip list {list(out)} != approved {approved}")
    assert not (set(out) & retired), (
        f"retired categor(ies) built: {sorted(set(out) & retired)}")
    _lawful_core_pool["three_odds"] = list(_tier1_lawful_pool)
    _lawful_core_pool["three_odds_enhanced"] = list(
        _tier1_lawful_pool_enhanced)
    _gate_record = _empty_gate.frozen_record(
        board_type, len(eligible), _lawful_core_pool)
    for _info in out.values():
        _info["board_type"] = board_type
        _info["empty_majority_gate"] = _gate_record
    # Opp-1 (5 Dec 2026, option b; re-affirmed 11 Dec 2026, D-21):
    # exact-duplicate slips book once, flag ON or OFF. Runs here so
    # every downstream consumer (slips.json, the booker, the report)
    # sees the same board; later duplicates are emptied with the
    # recorded reason, so no duplicate code can be minted.
    apply_halves_guard(out, ranked_eligible, cfg)
    # Doctrine final cap pass: the halves guard can swap a handicap
    # leg back onto a capped slip (14 Dec replay: defensible_10
    # 3/10 -> 4/10). Re-apply the cap after it, with alternatives
    # that are neither handicap nor halves, so the guards do not
    # fight. Band/quota slips preserve count and label unmet.
    if _doctrine is not None and _doctrine.ah_cap_on():
        for _name, _info in out.items():
            _legs = _info.get("legs") or []
            if not _legs or (_name == "overnight" and any(
                    v.get("early_pass_done") for v in _legs)):
                continue
            if _name == "singles_basket" or (cats[_name].get("build") or {}).get(
                    "definition_caps_exempt"):
                continue
            if sum(1 for v in _legs if _doctrine.is_handicap(v)) <= \
                    _doctrine.max_handicap_legs(len(_legs)):
                continue
            _cat = cats[_name]
            _build = _cat.get("build") or {}
            _alts = sorted(
                (v for v in ranked_eligible
                 if _leg_filters_ok(v, _build.get("filters"))
                 and not _doctrine.is_handicap(v)
                 and not _is_halves_leg(v)
                 and _doctrine.leg_story_aligned(v)
                 and not v.get("early_pass_done")
                 and (_parity is None
                      or _parity.slip_admission_ok(_name, v))
                 and (is_nonsenior_leg(v) == (_name == "nonsenior"))),
                key=lambda v: cplus_rank_key(v, _name))
            _preserve = bool(_build.get("quota")
                             or _build.get("target")
                             or _build.get("kind") in (
                                 "first_reach", "composite_first_reach")
                             or _name in _doctrine.LOTTERY_CATEGORIES)
            _legs, _cap = _doctrine.apply_handicap_cap(
                _legs, _alts, preserve_count=_preserve)
            _info["legs"] = _one_leg_per_fixture(_legs)
            _info["combined_odds"] = combined_odds(_info["legs"]) \
                if _info["legs"] else None
            _disp, _renamed, _rnote = achieved_display_name(
                _name, _info["combined_odds"], cfg,
                n_legs=len(_info["legs"]))
            _info["display_name"] = _disp
            _info["renamed"] = _renamed
            _note = _doctrine.cap_note(_name, _cap)
            if _note:
                _info["notes"].append("final pass after halves guard: "
                                      + _note)
            if _renamed and _rnote:
                _info["notes"].append(_rnote)
    # Slice 6 final pass: halves guard / handicap cap swaps can
    # reintroduce a direction-cap breach; re-apply and print.
    if _direction is not None:
        for _name, _info in out.items():
            _legs = _info.get("legs") or []
            if not _legs or (_name == "overnight" and any(
                    v.get("early_pass_done") for v in _legs)):
                continue
            _cat = cats[_name]
            _build = _cat.get("build") or {}
            _pool = []
            if _build.get("kind") in ("top_n", "accumulate") \
                    and not _build.get("pool_source"):
                try:
                    _pool = _filtered_pool(_cat, ranked_eligible, cfg)
                except Exception:  # noqa: BLE001 -- cap never crashes
                    _pool = []
            _alts = sorted(
                (v for v in _pool
                 if not _is_halves_leg(v)
                 and not v.get("early_pass_done")
                 and (_parity is None
                      or _parity.slip_admission_ok(_name, v))),
                key=lambda v: (
                    0 if (_doctrine is not None
                          and _doctrine.leg_story_aligned(v)) else 1,
                    cplus_rank_key(v, _name)))
            _preserve = bool(_build.get("quota")
                             or _build.get("target")
                             or _build.get("kind") in (
                                 "first_reach",
                                 "composite_first_reach")
                             or _name in (
                                 _doctrine.LOTTERY_CATEGORIES
                                 if _doctrine else ()))
            _notes = []
            _new = _one_leg_per_fixture(_apply_direction_caps(
                _name, _legs, _alts, _preserve, _notes,
                run_dir=run_dir,
                definition_exempt=bool(_build.get(
                    "definition_caps_exempt"))
                or _name == "singles_basket"))
            if [v.get("eventId") for v in _new] != \
                    [v.get("eventId") for v in _legs]:
                _info["legs"] = _new
                _info["combined_odds"] = combined_odds(_new) \
                    if _new else None
                _disp, _renamed, _rnote = achieved_display_name(
                    _name, _info["combined_odds"], cfg,
                    n_legs=len(_info["legs"]))
                _info["display_name"] = _disp
                _info["renamed"] = _renamed
                _info["notes"].extend(
                    "final pass after halves guard: " + _n
                    for _n in _notes)
                if _renamed and _rnote:
                    _info["notes"].append(_rnote)
    drop_unshippable_legs(out, verdicts, cfg)
    apply_slip_blocking_fence(out, verdicts, cfg)
    # F-354: printed leg order is the category rank order, whatever
    # take/guard path assembled the slip (accumulate skips, guard
    # swaps and the overnight pool all disturbed it on 13 Dec).
    for _name, _info in out.items():
        if _info.get("legs"):
            _info["legs"] = sort_slip_legs(_name, _info["legs"], cfg)
    for _name, _info in out.items():
        if not _info.get("legs") and not _info.get("empty_reason"):
            _info["empty_reason"] = (
                "no qualifying selections after family haircut / "
                "raw-edge quarantine / halves guard (F-333)")
    # Three Odds and Enhanced are Tier 1 Over 1.5 only under
    # the Peter-approved config directive. The Oracle odds3
    # any-market bridge added 23 Dec 2026 has no directive
    # register approval and is not called: when the Tier 1
    # pool cannot fill the band the slip ships empty with
    # its reason named, never filled from other markets.
    # The bridge function stays for audit replay only.
    apply_overlap_cap(out, cfg, eligible=ranked_eligible,
                      verdicts=verdicts)
    apply_exact_duplicate_dedup(out)
    # A slip emptied as an exact duplicate refills from its own
    # pool under the cap, with counts taken from shipped legs
    # only, then the duplicate pass runs again so a refill can
    # never recreate a duplicate code. Thin slips ship short
    # and are never padded.
    apply_overlap_cap(out, cfg, eligible=ranked_eligible,
                      verdicts=verdicts)
    apply_exact_duplicate_dedup(out)
    # Restamp after overlap refill/dedup so speculative labels and
    # concentration describe the final composition, and any refill
    # leg that slipped a fence is dropped here.
    apply_slip_blocking_fence(out, verdicts, cfg)
    # P2-1/R18: Goal Rush vs 3-odds overlap audit (Jaccard +
    # <=70% leg-sharing cap). Warn-only: Goal Rush is a sanctioned
    # duplicate, so a cap warning records the decision and never
    # silently rebuilds either slip.
    if _p2 is not None and "goal_rush" in out and "three_odds" in out:
        try:
            _ov = _p2.slip_overlap(out["goal_rush"]["legs"],
                                   out["three_odds"]["legs"])
            for _n in ("goal_rush", "three_odds"):
                out[_n]["overlap"] = _ov
                _ol = _p2.overlap_line(_ov)
                if _ol:
                    out[_n]["notes"].append(_ol)
        except Exception:  # noqa: BLE001
            pass
    # B34: pair the final shipped Goal Rush legs against the
    # without-goals-rich take from the same family pool. The
    # strategy slip bypassed the paired feed before this, so the
    # harm monitor got no goal_rush pairs at all (3/30 live,
    # goal_rush 0, 18 Dec 2026). Record-only, loud when no
    # run_dir, identical legs marked non-informative downstream.
    if _GOAL_RUSH_WITHOUT[0] is not None and "goal_rush" in out:
        _without = _GOAL_RUSH_WITHOUT[0]
        _record_goals_rich_paired(
            "goal_rush", out["goal_rush"].get("legs") or [],
            lambda: _without,
            out["goal_rush"].setdefault("notes", []),
            run_dir=run_dir)
    _GOAL_RUSH_WITHOUT[0] = None
    # D-21: display names must be unique across the board (a rename
    # collision is disambiguated, never silently shared).
    ensure_unique_display_names(out)
    # Oracle distribution bridge (23 Dec 2026): fence passes after
    # allocation can leave planned odds unfilled, top-N slips short
    # and eligible fixtures on no slip although a category pool has
    # a lawful leg. Revisit those pools once, under every fence,
    # before the contract pass stamps metrics and asserts the final
    # composition, so bridge legs carry fresh metrics and can never
    # ship uncontracted, duplicated or blocked.
    apply_oracle_distribution_bridge(
        out, cfg, eligible=ranked_eligible, verdicts=verdicts,
        booking_time=regen_time)
    # Exact-final completion inside allocation, lane616 commit 3:
    # after the bridge, before contract, duplicate removal, and
    # the blocking fence, so a synthetic same-fixture leg never
    # reads as a signed final covered as itself.
    _complete_exact_final_coverage(
        out, verdicts, cfg, regen_time=regen_time)
    apply_slip_contract(out, cfg, eligible=ranked_eligible,
                        verdicts=verdicts, regen_time=regen_time)
    # Identical sets rebuilt by the contract short family are
    # named as the same slip, never separate value.
    apply_exact_duplicate_dedup(out)
    # Contract exclusions can drop a rollover slip below its
    # band after the earlier fence passed it. Judge the final
    # composition once more: below band publishes empty, no code.
    apply_slip_blocking_fence(out, verdicts, cfg)
    # Later passes preserve exact coverage or the fault stands
    # named in the refreshed record for the verifier.
    _refresh_exact_final_coverage(out, verdicts, cfg)
    # Below-half named slips book under their achieved name.
    # Peter discarded below-half suppression on 24 Dec 2026:
    # achieved renaming only, no suppression, and never an
    # empty code silently. The legs stay, the display name
    # states the achieved odds, and the shortfall names the
    # target it fell short of. Nothing is padded.
    for _name, _info in out.items():
        _build = (cats.get(_name) or {}).get("build") or {}
        _target = _num(_build.get("target"))
        _legs = _info.get("legs") or []
        if not _legs or _target is None or _target < 10:
            continue
        _achieved = combined_odds(_legs)
        if _achieved < _target / 2.0:
            _info["below_half"] = {
                "target_odds": _target,
                "achieved_odds": round(_achieved, 4),
                "legs": len(_legs)}
            _disp, _renamed, _rnote = achieved_display_name(
                _name, _achieved, cfg, n_legs=len(_legs))
            _info["display_name"] = _disp
            _info["renamed"] = True
            _note = (
                "below half its %.0f odds target at %.2f odds "
                "with %d leg(s); books under the achieved name "
                "%s, never padded and never suppressed"
                % (_target, _achieved, len(_legs), _disp))
            _info.setdefault("notes", []).append(_note)
            if _rnote and _rnote not in _info["notes"]:
                _info["notes"].append(_rnote)
            _info["shortfall"] = _note
            _info["empty_reason"] = None
    _complete_fixture_coverage(out, verdicts, eligible,
                               ineligible, cfg,
                               regen_time=regen_time)
    _refresh_exact_final_coverage(out, verdicts, cfg)
    # Exact completion after the fences (30 Dec 2026): contract,
    # duplicate removal, the blocking fence and fixture
    # coverage removed legs after the first completion and
    # twenty-four signed finals stood uncovered with only the
    # fault named. Re-run completion now, under every fence,
    # so each exact final reaches a lawful slip claim or keeps
    # its named refusals. The label, empty-reason and honesty
    # passes below judge the final composition.
    _complete_exact_final_coverage_after_fences(
        out, verdicts, cfg, regen_time=regen_time)
    ensure_unique_display_names(out)
    restamp_final_honesty(out, cfg, consensus=consensus)
    _restamp_shortfall_notes(out)
    _finalize_empty_reasons(out)
    # Final empty stamp, after every fence: an empty category
    # always carries a named reason, and a qualified-but-empty
    # category names its qualified count. No silent empties,
    # no padding to hide them.
    for _name, _info in out.items():
        if _info.get("legs"):
            _info["empty_reason"] = None
            continue
        _qualified = _info.get("qualified")
        if isinstance(_qualified, (int, float)) and _qualified > 0 \
                and "%d qualified" % _qualified not in str(
                    _info.get("empty_reason") or ""):
            _detail = _info.get("empty_reason") or _info.get(
                "shortfall") or (
                "every qualified leg was excluded after ranking")
            _info["empty_reason"] = (
                "%d qualified leg(s) but 0 shipped: %s"
                % (_qualified, _detail))
        elif not str(_info.get("empty_reason") or "").strip():
            _info["empty_reason"] = (
                _info.get("shortfall")
                or "0 qualified leg(s) after every slip gate; "
                   "ships empty, never padded")
        if isinstance(_info.get("pool_counts"), dict):
            _info["pool_counts"]["legs"] = 0
    # Pool counts were stamped before the guardrails. Sync the leg
    # count to the final slip so an empty slip never claims legs
    # in its counts. Qualified stays the pool before guardrails.
    for _info in out.values():
        if isinstance(_info.get("pool_counts"), dict):
            _info["pool_counts"]["legs"] = len(
                _info.get("legs") or [])
    # Final below-floor label refresh. Bridge, contract and
    # coverage passes can add or remove legs after the first
    # label was stamped, so the printed label and the leg
    # stamps are rebuilt from the final composition here.
    # Peter discarded the clean floor as a fence on 24 Dec
    # 2026: below-floor legs ship labelled with a ranking
    # penalty on every category, Lottery included.
    if _parity is not None:
        for _name, _info in out.items():
            _legs = _info.get("legs") or [
                single["legs"][0]
                for single in _info.get("singles") or []
                if single.get("legs")]
            for _leg in _legs:
                _parity.ensure_lb_fields(_leg)
                _leg["below_clean_floor"] = bool(
                    _parity.below_clean_floor(_leg))
                _leg["clean_floor_penalty_pts"] = (
                    _parity.clean_floor_penalty_pts(_leg))
                _parity.stamp_signed_final_lottery_only(_leg)
            # Bind the label to the reader name the slip face
            # prints, suffix included. Binding the base name
            # failed Halves 10 (6 legs), Singles Basket
            # (separate codes) and Lottery ticket (21 legs) on
            # 25 December 2026 although every count was right.
            _info["notes"] = _parity.restamp_below_floor_notes(
                _info.get("notes") or [], _name,
                _info.get("display_name")
                or (cats.get(_name) or {}).get("display"),
                _legs)
    # An empty slip sells nothing, so it carries its plain
    # category name. A fence pass can empty a slip after an
    # achieved name was stamped from legs that no longer ship,
    # and that stale achieved name must not survive.
    for _name, _info in out.items():
        if not (_info.get("legs") or []):
            _info["display_name"] = (
                (cats.get(_name) or {}).get("display") or _name)
            _info["renamed"] = False
            _info["combined_odds"] = None
    # Coverage and honesty passes can rebuild identical
    # short-family claims after the contract dedup. Judge
    # identical actual claims once more on the final
    # composition so alias marks survive to the verifier
    # and booker: one kept code, aliases named.
    apply_exact_duplicate_dedup(out)
    # The coverage record judges the shipped composition, not
    # the pre-dedup one: an exact leg emptied as an alias
    # still claims through the kept identical slip, and any
    # other loss stands named.
    _refresh_exact_final_coverage(out, verdicts, cfg)
    # Final rank order, 2 Jan 2027 replay2: the F-354 sort runs
    # before the overlap refill, distribution bridge, contract,
    # fixture coverage and exact completion passes, and those
    # passes add and remove legs after it. Lottery ticket
    # shipped with its last two legs inverted, and slip-build
    # failed it honestly. Sort once more on the final
    # composition, by the same category key the checklist
    # verifies. Composition does not change here, only order.
    # The exact signed odds assert restamps probability and EV
    # fields on exact legs, and those fields are rank inputs.
    # Running it after the final sort shipped ev_plus_six and
    # lottery_ticket with their last legs inverted on replay3
    # gen1217, and slip-build failed both honestly. Assert
    # first, then sort on the final stamped composition.
    _assert_exact_signed_odds(out, verdicts)
    for _name, _info in out.items():
        if _info.get("legs"):
            _info["legs"] = sort_slip_legs(_name, _info["legs"],
                                           cfg)
    _coverage = board_coverage(out, len(ranked_eligible or []))
    _census = funnel_census(verdicts, eligible, out, cfg,
                            board_type=board_type)
    for _info in out.values():
        _info["coverage"] = _coverage
        _info["funnel_census"] = _census
    return out


def _featured12_safe(verdicts, regen_time=None):
    """Featured failure isolated from adopted 51 board."""
    if _featured12 is None:
        return {"slips": [], "status": "UNAVAILABLE", "error": "featured12_import_failed"}
    try:
        return _featured12.build_featured12(verdicts, now=_parse_time(regen_time))
    except Exception as exc:
        return {"slips": [], "status": "UNAVAILABLE", "error": type(exc).__name__}


def emit63_board(featured_board, adopted_slips, board_date=None,
                 generation_id=None, settled_head=None, hashes=None,
                 booking=None, native_slips=None):
    """Exactly 63 ordered rows for every board build.

    Peter, 1 Jan 2027: all slips emit as built when the board
    goes out. Featured slips come from the Featured builder,
    adopted slips from build_slips, native slips from their
    family wiring when present. A missing row emits as a named
    exception with its reason, never a silent absence.
    """
    featured = (featured_board or {}).get("slips") \
        if isinstance(featured_board, dict) else featured_board
    return _emit63.emit_board(
        featured_slips=featured, native_slips=native_slips,
        adopted_slips=adopted_slips, booking=booking,
        board_date=board_date, generation_id=generation_id,
        settled_head=settled_head, hashes=hashes)


def build_board(verdicts, cfg=None, exclude_event_ids=None, regen_time=None,
                consensus=None, events=None, enrichment=None,
                league_table=None, stakes_labels=None,
                stakes_parsed_path=None, stakes_as_of=None,
                team_mapping=None, enforce_strict_tier=None,
                sharp_closes=None, story_verdicts=None, run_dir=None,
                board_type="main"):
    """Full build with pools, eligibility funnel and exposure.

    Returns {"slips": <build_slips() output>, "pools": {pool_name:
    [eventId, ...]}, "eligibility": {"eligible": n, "ineligible": n,
    "by_reason": {reason: n}}, "exposure": {"max_slips_per_fixture": n,
    "counts": {eventId: slips}}, "swap_fallback": bool,
    "honesty": {"flagged_slips": {slip: [flags]}, "n_flagged": n}}
    where swap_fallback is True when NO verdict carried a
    swap_target_audit (every SWAP leg was judged ineligible by the
    fallback path), and "honesty" summarises the D8 flags across the
    board (per-slip detail lives on each slip's "honesty" dict).
    ``consensus`` is passed through to build_slips (see there).
    ``events`` is the events inventory for the three_odds calibrated
    pool (see build_slips); with None three_odds builds empty. The
    Tier 1 inputs (``enrichment``, ``league_table``,
    ``stakes_labels`` / ``stakes_parsed_path`` + ``stakes_as_of`` +
    ``team_mapping``, ``enforce_strict_tier``) are passed through to
    build_slips unchanged (see there). The exposure
    counts are report-only: there is no nesting ceiling (removed
    7 Dec 2026, Peter's decision), so max_slips_per_fixture may exceed
    5 and "counts" records every fixture's slip count.
    """
    if cfg is None:
        cfg = load_config()
    elif isinstance(cfg, str):
        cfg = load_config(cfg)
    slips = build_slips(verdicts, None, cfg,
                        exclude_event_ids=exclude_event_ids,
                        regen_time=regen_time, consensus=consensus,
                        events=events, enrichment=enrichment,
                        league_table=league_table,
                        stakes_labels=stakes_labels,
                        stakes_parsed_path=stakes_parsed_path,
                        stakes_as_of=stakes_as_of,
                        team_mapping=team_mapping,
                        enforce_strict_tier=enforce_strict_tier,
                        sharp_closes=sharp_closes,
                        story_verdicts=story_verdicts,
                        run_dir=run_dir, board_type=board_type)
    eligible, ineligible = eligible_legs(
        verdicts, cfg, regen_time=regen_time,
        exclude_event_ids=exclude_event_ids)
    ranked_eligible, gate_false_dropped = _ranked_eligible(
        eligible, ineligible)
    by_reason = {}
    for _v, reason in ineligible:
        by_reason[reason] = by_reason.get(reason, 0) + 1
    counts = {}
    for info in slips.values():
        for v in info["legs"]:
            counts[v["eventId"]] = counts.get(v["eventId"], 0) + 1
    swap_fallback = not any(
        isinstance((v.get("goal_verifier") or {}).get(
            ((cfg.get("global") or {}).get("eligibility") or {}).get(
                "swap_target_audit_field", "swap_target_audit")), dict)
        for v in verdicts)
    # D8 board-level flag summary (per-slip detail is on each slip).
    flagged_slips = {}
    for name, info in slips.items():
        flags = (info.get("honesty") or {}).get("flags") or []
        if flags:
            flagged_slips[name] = list(flags)
    featured_board = _featured12_safe(verdicts, regen_time)
    return {
        # Featured 12 view first; adopted slips remain unchanged below.
        "featured12": featured_board,
        # Exactly 63 ordered rows, one primary state each. A
        # missing row is a named exception, never an absence.
        "emit63": emit63_board(featured_board, slips),
        # D3 (19 Dec 2026): config hash printed with the board
        # record, so the recorded orders are checkable.
        "config_hash": hashlib.sha256(json.dumps(
            cfg, sort_keys=True, separators=(",", ":"),
            default=str).encode("utf-8")).hexdigest(),
        "slips": slips,
        "pools": pool_lists(ranked_eligible, cfg),
        "eligibility": {
            "eligible": len(eligible),
            "gate_false_dropped": gate_false_dropped,
            "ineligible": len(ineligible),
            "by_reason": dict(sorted(by_reason.items(),
                                     key=lambda kv: -kv[1])),
        },
        "exposure": {
            "max_slips_per_fixture": max(counts.values()) if counts else 0,
            "counts": dict(counts),
            "fixture_appearances": (
                _exposure_cap.fixture_appearances(slips)
                if _exposure_cap else {}),
        },
        "swap_fallback": swap_fallback,
        "honesty": {"flagged_slips": flagged_slips,
                    "n_flagged": len(flagged_slips)},
        "empty_slips": empty_slip_summary(slips),
        "funnel_census": next(
            (info.get("funnel_census") for info in slips.values()
             if isinstance(info, dict)
             and info.get("funnel_census")), None),
        "board_type": board_type,
        "empty_majority_gate": next(
            (info.get("empty_majority_gate")
             for info in slips.values()
             if info.get("empty_majority_gate")), None),
        # P8 presentation: not slip-eligible, with reasons.
        "no_bet_list": _contract.no_bet_list(
            verdicts, booking_time=_parse_time(regen_time)),
    }


# ------------------------------------------- slips.json leg shape (defect 2)
#
# 4 Dec 2026 defect: slips.json carried full leg objects on Overnight
# only; the other 9 slips carried bare eventId strings. Root cause was
# the display-layer writer (build_report.py:427 in the live file, which
# stripped legs to [v["eventId"] for v in legs]). The Design Taste
# Phase 4 defect-2 fix (~/workspace/scratch/peters-taste-2026-12-04/
# report-revamp/phase4/defects/, DEFECTS-REPORT.md "Defect 2") fixed
# that writer to emit full leg objects via _leg_object() over the
# Overnight-shape field list — that fix is already present in this
# staging dir's build_report.py. The builder owns the same shape here
# so the contract lives in one place and no writer can strip it again:
# leg_object() is the Phase 4 projection, applied verbatim, and
# slips_document() serialises build_slips()/build_board() output to
# the slips.json document with full leg objects on EVERY slip.
# The slips.json writer (build_report.main) should call
# slips_document() instead of projecting legs itself; the booker
# (book_main_slips.verify_against_slips) refuses a slips.json that
# still carries a bare eventId string, so a stripped file can never
# be booked from again.

# The full-leg object shape for slips.json, taken from the Overnight
# slip's legs (the 22:00 early pass preserved them as objects). Fields
# are read off the leg dict itself (verdict or synthetic leg); a field
# the leg does not carry reads None and is never invented — that is
# the case for exactly one field on the synthetic three_odds legs:
# raw_edge does not exist for a synthetic Over 1.5 line (the leg is
# a line, not a selection). (F-254, 10 Dec 2026: market_family used
# to be the second such field; the synthetic leg now carries
# market_family "totals" from _tier1_synthetic_leg, so the grader
# can grade it.) Copied verbatim from the Phase 4 fix
# (build_report._LEG_FIELDS) so the two can never drift.
LEG_FIELDS = (
    "away", "bookAs", "combined_score", "confidence", "eventId", "home",
    "kickoff_wat", "league", "level", "market", "market_family",
    "market_id", "odds", "outcome", "p_model_pct", "pivoted",
    "raw_edge", "raw_prob", "score_breakdown", "sourced_from",
    "specifier", "thin_data", "value_edge", "c_hat",
    "confidence_calibrated", "ev_value", "p_push", "p_draw",
    # F-351: penalty ranking must be auditable from slips.json alone.
    "ranking_penalty_pts", "combined_score_labelled",
    # F-354: the haircut ranking edge rides too, so the checklist
    # verifies the order the builder built without re-deriving it
    # from a different base.
    "ranking_edge", "family_haircut",
    "story_conviction",
    # F-352: goals-rich tier/bonus audit (None outside 3 odds/Top 5).
    "goals_rich",
    # P2-2: xG basis travels with the leg for separate calibration.
    "xg_kind", "xg_bucket",
    # Audit live (14 Dec 2026): lower-bound ranking input + ladder
    # rung ride on the leg so slip order is auditable from slips.json.
    "lb_chance", "lb_ev", "lb_rank_score", "live_rank_score",
    # lb_basis names the lb_ev basis (push included, issue 454);
    # dropping it failed R31 on every shipped push leg and
    # double-counted push in the clean gate (17 Dec 2026).
    "lb_sd", "lb_shrink_weight", "lb_basis",
    "cal_rung", "cal_family_n", "cal_applied",
    # Slice 6: direction classification + market-shrunk printed
    # claim ride on the leg so caps/claims audit from slips.json.
    "side", "favourite_side", "opposite_favourite", "plus_line",
    "confidence_market_shrunk_pct", "calibration_effective_w",
    # R31 parity record rides into slips.json (15 Dec Torquay).
    "parity",
    "calibration_claim", "calibration_printed",
    # 16 Dec 2026 slip-build FAIL: the doctrine EV rank inputs
    # and the leg's own gate labels ride into slips.json, or the
    # built order cannot be recomputed from the file alone and
    # the checklist backfills a different market's numbers from
    # the fixture verdict.
    "implied_prob", "p_fair_live", "p_win_pct", "p_lose_pct",
    "p_push_pct", "gate_labels",
    # Option A fence (17 Dec 2026): story proof rides on the leg,
    # or the booker fence fails every projected leg closed.
    "story_exact_match", "story_aligned_fallthrough",
    "story_pick", "story_disagrees",
    # B3/B4/C5: alternative-leg disclosure, speculative label and
    # sourced corners lambda ride into slips.json.
    "board_pick", "slip_leg", "alt_reason", "is_alt",
    "speculative", "speculative_labels", "corners_lambda",
    # NE27 reconciliation: a synthetic Tier 1/family leg is judged
    # internally on its exact-leg audit, so the audit, odds age,
    # synthetic marker, confidence basis and claimed edge must
    # survive projection or the release gate cannot tell a
    # truthful synthetic leg from a missing-audit defect.
    "goal_verifier", "odds_age_hours", "evaluated_not_selected",
    "confidence_basis", "claimed_raw_edge_pts",
    # Lane 5996a: a Best 40 leg reconciles against its persisted
    # engine leg record, so engine origin and the engine
    # probability stamps must survive projection beside
    # sourced_from, mirroring build_report._LEG_FIELDS.
    "engine_origin", "goat_probability", "oracle_probability",
    "agreement_gap", "agreement_stamped", "agreement_strong",
    "chosen_engine",
    # Best 40 rank proof rides into slips.json, 2 Jan 2027, so
    # slip-build verifies the named rank order from the file
    # alone, mirroring build_report._LEG_FIELDS.
    "probability", "data_tier", "story_family", "story_strength",
    "story_strength_percentile", "p_stats", "delta_p", "edge",
    "weaker_probability", "mean_probability",
    # Signed-final Lottery stamp rides into slips.json or
    # booking loads the leg without its drift proof.
    "arbiter_final", "lower_bound_ev",
    "signed_final_lottery_only",
    "signed_final_lottery_only_analysed_lb_ev",
    "signed_final_lottery_only_identity",
    "signed_final_lottery_only_lb_basis",
    "signed_final_lottery_only_p_push",
)


def leg_object(v):
    """One slip leg as a full object in the Overnight shape.

    F-351: ranking_penalty_pts / combined_score_labelled are always
    populated (computed from gate_labels / combined_score when the
    leg does not carry them) so penalty order can be audited from
    slips.json without re-joining verdicts."""
    out = {k: v.get(k) for k in LEG_FIELDS}
    out["exact_final_identity"] = v.get("exact_final_identity")
    out["exact_completion"] = v.get("exact_completion")
    out["odds_binding"] = copy.deepcopy(v.get("odds_binding"))
    out["odds_retrieved_at"] = v.get("odds_retrieved_at")
    out["odds_snapshot_id"] = v.get("odds_snapshot_id")
    out["audited_odds"] = v.get("audited_odds")
    if out.get("xg_bucket") is None and _p2 is not None:
        out["xg_bucket"] = _p2.xg_bucket(v)
    # Always the FINAL haircut edge: an inherited ranking_edge may
    # be pre-haircut (board gate stamps labelled score there).
    out["ranking_edge"] = haircut_ranking_edge(v)
    if not isinstance(out.get("family_haircut"), dict):
        # ranking_edge above already has the haircut inside; stamp
        # the record so no consumer subtracts it a second time.
        out["family_haircut"] = {"pts": haircut_pts(v)}
    if _parity is not None:
        _probe = dict(v)
        _parity.ensure_lb_fields(_probe)
        out["below_clean_floor"] = bool(
            _parity.below_clean_floor(_probe))
        out["clean_floor_penalty_pts"] = (
            _parity.clean_floor_penalty_pts(_probe))
    if out.get("ranking_penalty_pts") is None:
        out["ranking_penalty_pts"] = penalty_pts(v)
    if out.get("combined_score_labelled") is None:
        combined = _num(v.get("combined_score"))
        out["combined_score_labelled"] = (
            round(combined - out["ranking_penalty_pts"], 2)
            if combined is not None else None)
    return out


def slips_document(built, display=None):
    """Serialise build_slips() output to the slips.json document.

    ``built`` is the ordered dict build_slips() returns (name ->
    {"legs": [...], "combined_odds": ..., ...}); ``display`` is the
    optional internal-name -> display-name map (slip_builder
    .display_map). Every slip carries full leg objects — never bare
    eventId strings. hit_rate is the joint confidence product, as the
    report writer computes it; None for an empty slip. The envelope
    (date / generated_at / note) is the writer's, not the builder's.
    D-21: "name" is the user-facing (possibly renamed) display name
    and "category" is the stable internal name, so downstream
    consumers never re-derive the mapping from the config display
    map.
    """
    slips = []
    for name, info in built.items():
        legs = [leg_object(v) for v in info["legs"]]
        hit = None
        if legs and name != "singles_basket":
            hit = 1.0
            for v in legs:
                hit *= float(v.get("confidence") or 0) / 100.0
        shipped_name = info.get("display_name") \
            or (display or {}).get(name, name)
        note = "; ".join(
            [s for s in (list(info.get("notes") or [])
                         + ([info["shortfall"]]
                           if info.get("shortfall") else []))
             if s])
        if _parity is not None:
            # The document is a shipped surface of its own: the
            # label restamps here from the projected legs and
            # binds to the shipped name, so a rename or a
            # projection change after the builder stamp cannot
            # leave a label naming another slip.
            label_legs = legs or [
                leg_object(single["legs"][0])
                for single in info.get("singles") or []
                if single.get("legs")]
            note = _parity.restamp_below_floor_note(
                note, name, shipped_name, label_legs)
        slips.append({
            "name": shipped_name,
            "category": name,
            "note": note,
            "legs": legs,
            "combined_odds": (None if name == "singles_basket"
                              else info.get("combined_odds")),
            "hit_rate": hit,
            "empty_reason": info.get("empty_reason"),
            "pool_counts": info.get("pool_counts"),
            "qualified": info.get("qualified"),
            "tier1_pool_proof": info.get("tier1_pool_proof"),
            "fixture_coverage": info.get("fixture_coverage"),
            "exact_final_coverage": info.get(
                "exact_final_coverage"),
            "shortfall": info.get("shortfall"),
            "honesty": info.get("honesty"),
            "joint_rates": info.get("joint_rates"),
            "joint_honesty": info.get("joint_honesty"),
            "overlap": info.get("overlap"),
            "concentration": info.get("concentration"),
            "speculative": bool(info.get("speculative")),
            "slip_metrics": info.get("slip_metrics"),
            "metrics_line": info.get("metrics_line"),
            "label_class": info.get("label_class"),
            "exclusions": info.get("exclusions") or [],
            "step_up_only": bool(info.get("step_up_only")),
            "singles": [
                {"legs": [leg_object(s["legs"][0])],
                 "metrics": s.get("metrics"),
                 "metrics_line": s.get("metrics_line")}
                for s in info.get("singles") or []],
        })
    gate_record = next(
        (info.get("empty_majority_gate") for info in built.values()
         if isinstance(info, dict)
         and info.get("empty_majority_gate")), None)
    return {"build_flags": build_flags(),
            "ranking_flags": ranking_flags(), "slips": slips,
            "board_type": (gate_record or {}).get("board_type"),
            "empty_majority_gate": gate_record,
            "fixture_coverage": (
                (built.get("lottery_ticket") or {}).get(
                    "fixture_coverage")),
            "exact_final_coverage": next(
                (info.get("exact_final_coverage")
                 for info in built.values()
                 if isinstance(info, dict)
                 and info.get("exact_final_coverage")), None),
            "empty_slips": empty_slip_summary(built),
            "funnel_census": next(
                (info.get("funnel_census")
                 for info in built.values()
                 if isinstance(info, dict)
                 and info.get("funnel_census")), None),
            "fixture_appearances": (
                _exposure_cap.fixture_appearances(built)
                if _exposure_cap else {})}
