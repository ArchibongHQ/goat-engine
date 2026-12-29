"""One engine: story, analysis and market selection in one pipeline.

Q8/Q9 approved package, 19 Dec 2026. The standalone story selector
path is deprecated in favour of this entry point. The story maths
itself already lives in story_selector.py (central estimate, story
scores, arbitration with a 0.10 lead, line by distance from the
central estimate, never Under or GG-No pivot recorded there). This
module is the one coherent surface over it:

  central estimate -> story scores -> arbitration -> line by
  distance from central -> blend arms -> one published score.
  Ranking by that score inside slip eligibility is built
  (rank_slip_eligible) but is not live in slip building yet; the
  exact C merge step that wires it is named in
  docs/one-engine-model-inventory.md.

It adds what was missing, and nothing else:

  * both blend arms built (20/80 and 35/65 model/market), the live
    arm chosen on the best evidence at build time, the other arm
    logged on every leg for scoring;
  * one published score with formula version and components. It
    ranks inside slip eligibility only. It never selects a market
    and never admits a gate-failed leg to a slip;
  * a coverage vector with missingness, for card use (Q9/Q15);
  * the layered model record and a fitted blend weight where scored
    data allows, prior weight kept and flagged where it does not.

Free data only. No booking, no stakes, codes load only elsewhere.
"""
import hashlib
import math
import os
import sys

ONE_ENGINE_VERSION = "one-engine-v1-2026-12-19"
PUBLISHED_SCORE_VERSION = "published-score-v1"

# Blend arms: model weight. Live arm chosen 19 Dec 2026 on the best
# available evidence: market-rated legs at 80 percent or more hit
# 88.3 percent while legs where the model beat the market by over
# 5 points hit 73.0 percent (18 Dec 3-odds analysis), and the
# Oracle fortnight hit 69.2 percent at minus 5.1 percent return
# with the 20/80 blend. The 35/65 evidence is a simulated lift on
# the narrower 3-odds pool only, so 35/65 is built and logged for
# scoring, not live, until scored rows fit it better (fit_blend_weight).
BLEND_ARMS = {"20/80": 0.20, "35/65": 0.35}
LIVE_BLEND_ARM = "20/80"
LOGGED_BLEND_ARM = "35/65"
LIVE_BLEND_REASON = (
    "20/80 live: market-rated 80 percent plus legs hit 88.3 percent "
    "vs 73.0 percent where the model beat the market by over 5 points "
    "(18 Dec analysis); 35/65 evidence is simulated on the 3-odds "
    "pool only, so it is logged for scoring until fitted on scored rows."
)

# Layered model (Q9). Each layer names its inputs and its weight
# source. Weights are priors from the existing engine unless fitted
# on scored rows; a layer with missing inputs contributes nothing
# and says so through the coverage vector, never an invented number.
LAYERS = [
    {"layer": "market", "inputs": ["odds", "devigged_fair_price"],
     "weight": 0.80, "weight_source": "prior, live blend arm 20/80"},
    {"layer": "venue_form", "inputs": ["venue_split_rates", "last5",
                                       "league_base_rates"],
     "weight": 0.8, "weight_source": "prior, central estimate model"},
    {"layer": "xg", "inputs": ["xg_for", "xg_against"],
     "weight": 1.0, "weight_source": "prior, central estimate model"},
    {"layer": "elo", "inputs": ["elo_home", "elo_away"],
     "weight": None, "weight_source": "gated by rating uncertainty"},
    {"layer": "context", "inputs": ["rest", "injuries", "h2h",
                                    "goal_timing_halves"],
     "weight": None, "weight_source": "bounded logged adjustments"},
    {"layer": "story", "inputs": ["central_estimate", "story_scores",
                                  "arbitration"],
     "weight": None, "weight_source": "arbitration lead 0.10"},
]

def _alias_name(stem, path):
    """Registry name tied to one exact file, never the plain name.

    Plain names (one_engine, story_selector) can already hold another
    tree's module in a shared process. Registering or trusting them
    mixes trees silently, so both modules register only under a
    path-derived alias and loaders reuse a module only when its
    __file__ is the sibling file they asked for."""
    digest = hashlib.sha1(
        os.path.realpath(path).encode("utf-8")).hexdigest()[:12]
    return "%s__%s" % (stem, digest)


def _register_self_alias():
    # Isolated loaders may exec this file without registering it in
    # sys.modules first; then there is no module object to alias and
    # skipping beats a KeyError at import.
    self_mod = sys.modules.get(__name__)
    if self_mod is None:
        return
    alias = _alias_name("one_engine", __file__)
    existing = sys.modules.get(alias)
    if existing is None or os.path.realpath(
            getattr(existing, "__file__", "")) != os.path.realpath(
            __file__):
        sys.modules[alias] = self_mod


_register_self_alias()

_SS = None


def _ss():
    """Internal maths library from this tree, by explicit file path,
    so a poisoned sys.path cannot swap in another tree's copy."""
    global _SS
    if _SS is not None:
        return _SS
    here = os.path.realpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "story_selector.py"))
    for name in (_alias_name("story_selector", here), "story_selector"):
        mod = sys.modules.get(name)
        if mod is not None and os.path.realpath(
                getattr(mod, "__file__", "")) == here:
            _SS = mod
            return mod
    import importlib.util
    alias = _alias_name("story_selector", here)
    spec = importlib.util.spec_from_file_location(alias, here)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        if sys.modules.get(alias) is mod:
            del sys.modules[alias]
        raise
    _SS = mod
    return mod


_COVERAGE_KEYS = [
    ("xg", "xg_present"), ("football_data", "fd_covered"),
    ("last5", "last5_present"), ("stats", "stats_present"),
    ("elo", "elo_present"), ("corners_rates", "corners_rates_verified"),
]


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def blend_arms(p_stats, p_fair):
    """Both blend arms for one leg. Live arm is the published chance;
    the other arm is logged so scoring can settle the choice."""
    arms = {name: round(_clip(w * p_stats + (1.0 - w) * p_fair), 6)
            for name, w in BLEND_ARMS.items()}
    return {"arms": arms, "live_arm": LIVE_BLEND_ARM,
            "live_p": arms[LIVE_BLEND_ARM],
            "logged_arm": LOGGED_BLEND_ARM,
            "logged_p": arms[LOGGED_BLEND_ARM],
            "live_reason": LIVE_BLEND_REASON,
            "version": ONE_ENGINE_VERSION}


def coverage_vector(feats, odds_age_hours=None):
    """Coverage and missingness for card use. Present means the input
    was in the packet; missing is recorded, never filled."""
    # No feature packet at all (early record merged from an older
    # folder) is missing coverage, not thin coverage: thin is a
    # measured low tier, missing means nobody measured it here.
    if feats is None:
        present = {name: False for name, _key in _COVERAGE_KEYS}
        present.update({"venue": False, "h2h": False, "weather": False,
                        "news": False, "availability": False})
        return {"present": present, "missing": sorted(present),
                "tier": "missing", "feats_present": False,
                "odds_age_hours": odds_age_hours,
                "present_count": 0, "total": len(present)}
    # Present rule: a truthy flag or value counts present.
    # Availability is the one exception: the key being present at
    # all (even an empty injuries list) means it was checked.
    present = {name: bool(feats.get(key)) for name, key in _COVERAGE_KEYS}
    present["venue"] = (feats.get("venue_n") or 0) >= 5
    present["h2h"] = bool(feats.get("h2h"))
    present["weather"] = bool((feats.get("weather") or {}).get("present"))
    present["news"] = bool(feats.get("previews")
                           or (feats.get("previews_found") or 0) > 0)
    present["availability"] = feats.get("injuries") is not None
    missing = sorted(k for k, v in present.items() if not v)
    core = ["xg", "football_data", "venue", "stats"]
    core_present = sum(1 for k in core if present[k])
    tier = "full" if core_present == len(core) else (
        "partial" if core_present >= 2 else "thin")
    return {"present": present, "missing": missing, "tier": tier,
            "feats_present": True,
            "odds_age_hours": odds_age_hours,
            "present_count": sum(present.values()),
            "total": len(present)}


def published_score(leg, story_strength=0.0, coverage_tier="thin",
                    odds_age_hours=None):
    """The one published score, 0 to 100, components shown.

    Formula v1: chance 40, headline EV 25 (capped), story strength
    20, coverage 10, odds freshness 5. Reporting and ranking inside
    slip eligibility only; it does not select and does not gate.
    """
    leg = leg or {}
    chance = 40.0 * _clip(leg.get("final_p") or 0.0)
    ev = 25.0 * _clip(((leg.get("ev") or 0.0) + 0.10) / 0.30)
    story = 20.0 * _clip(story_strength or 0.0)
    # Missing coverage scores a neutral midpoint, not the thin
    # value: unmeasured must not read as measured-low in ranking.
    coverage = {"full": 10.0, "partial": 6.0, "thin": 2.0,
                "missing": 5.0}.get(coverage_tier, 5.0)
    if odds_age_hours is None:
        freshness = 2.5
    else:
        freshness = 5.0 * _clip(1.0 - max(0.0, odds_age_hours) / 8.0)
    components = {"chance": round(chance, 2), "ev": round(ev, 2),
                  "story": round(story, 2),
                  "coverage": round(coverage, 2),
                  "odds_age": round(freshness, 2)}
    return {"score": round(sum(components.values()), 2),
            "components": components,
            "version": PUBLISHED_SCORE_VERSION,
            "role": "rank inside slip eligibility only"}


def _gate_eligibility(record):
    """Gate truth for one record: the top-level flag the later gates
    set wins over the stamp; unknown (None) is not eligible."""
    top = (record or {}).get("slip_eligible")
    if isinstance(top, bool):
        return top
    nested = ((record or {}).get("one_engine") or {}).get(
        "slip_eligible")
    return nested if isinstance(nested, bool) else None


def set_slip_eligible(record, value, basis="gate"):
    """Record a gate decision on both the record and its stamp, so
    the nested chain never disagrees with the gate that decided."""
    record["slip_eligible"] = bool(value)
    block = record.get("one_engine")
    if isinstance(block, dict):
        block["slip_eligible"] = bool(value)
        block["slip_eligible_state"] = "gate_set"
        block["slip_eligible_basis"] = basis
    return record


def rank_slip_eligible(records):
    """Rank by the one published score, inside slip eligibility only.
    A gate-failed or not-yet-gated record never enters, whatever its
    score. Built and tested here; not yet called by live slip
    building. The C merge step in the inventory doc wires the call
    after the board gates have set eligibility."""
    eligible = [r for r in records or []
                if _gate_eligibility(r) is True]
    return sorted(
        eligible,
        key=lambda r: -((r.get("published_score") or {}).get("score")
                        if isinstance(r.get("published_score"), dict)
                        else ((r.get("one_engine") or {})
                              .get("published_score") or {}).get("score")
                        or 0.0))


def fit_blend_weight(scored_rows, min_n=300):
    """Fit the model blend weight on scored rows where data allows.

    Rows carry p_stats, p_fair and won. Grid search 0.00 to 0.60 by
    Brier score. Below min_n the prior live weight stands, flagged
    unfitted; no fitted claim is made on thin data.
    """
    rows = [r for r in scored_rows or []
            if r.get("p_stats") is not None
            and r.get("p_fair") is not None and r.get("won") is not None]
    prior = BLEND_ARMS[LIVE_BLEND_ARM]
    if len(rows) < min_n:
        return {"fitted": False, "n": len(rows), "weight": prior,
                "reason": "below %d scored rows, prior stands" % min_n}

    def brier(w):
        return sum((w * r["p_stats"] + (1.0 - w) * r["p_fair"]
                    - (1.0 if r["won"] else 0.0)) ** 2
                   for r in rows) / len(rows)

    grid = [i / 100.0 for i in range(0, 61, 5)]
    best = min(grid, key=brier)
    return {"fitted": True, "n": len(rows), "weight": best,
            "brier": round(brier(best), 6),
            "brier_market": round(brier(0.0), 6),
            "brier_prior": round(brier(prior), 6),
            "brier_logged_arm": round(
                brier(BLEND_ARMS[LOGGED_BLEND_ARM]), 6)}


_MANIFEST = None
_IDENTITY = None


def _identity_module():
    global _IDENTITY
    if _IDENTITY is None:
        import importlib.util
        here = os.path.realpath(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "selector_market_mapping.py"))
        alias = _alias_name("selector_market_mapping", here)
        mod = sys.modules.get(alias)
        if mod is None or os.path.realpath(
                getattr(mod, "__file__", "")) != here:
            spec = importlib.util.spec_from_file_location(alias, here)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[alias] = mod
            try:
                spec.loader.exec_module(mod)
            except BaseException:
                if sys.modules.get(alias) is mod:
                    del sys.modules[alias]
                raise
        _IDENTITY = mod
    return _IDENTITY


def _market_manifest_summary(event, verdict):
    """Raw disposition reconciliation for one fixture, by explicit
    sibling path. Every raw outcome gets one disposition; unmodeled
    rows are named in full. Register or reconciliation failure is a
    problem list, never clean coverage."""
    global _MANIFEST
    try:
        if _MANIFEST is None:
            import importlib.util
            here = os.path.realpath(os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "market_manifest.py"))
            alias = _alias_name("market_manifest", here)
            mod = sys.modules.get(alias)
            if mod is None or os.path.realpath(
                    getattr(mod, "__file__", "")) != here:
                spec = importlib.util.spec_from_file_location(alias, here)
                mod = importlib.util.module_from_spec(spec)
                sys.modules[alias] = mod
                try:
                    spec.loader.exec_module(mod)
                except BaseException:
                    if sys.modules.get(alias) is mod:
                        del sys.modules[alias]
                    raise
            _MANIFEST = mod
        stamp = _identity_module().stamp_exact_identity
        priced = [stamp(dict(leg)) for leg in
                  (verdict.get("legs") or []) if isinstance(leg, dict)]
        if isinstance(verdict.get("selection"), dict):
            priced.append(stamp(dict(verdict["selection"])))
        evaluated = [stamp(dict(leg)) for leg in
                     (verdict.get("evaluated_not_selected") or [])
                     if isinstance(leg, dict)]
        # Shadow families have one canonical pricing source, the
        # verdict shadow rows. Priced shadow rows join the priced
        # set so the manifest reads priced_shadow, never
        # market_unmodeled, for exact goals and odd or even. The
        # manifest banned check runs first, so a priced banned
        # shadow outcome still reads banned_direction.
        priced.extend(
            stamp(dict(row)) for row in
            (verdict.get("shadow_market_rows") or [])
            if isinstance(row, dict) and row.get("p") is not None)
        manifest = _MANIFEST.build_manifest(
            event, priced_legs=priced, evaluated_legs=evaluated)
        return _MANIFEST.manifest_summary(manifest)
    except Exception as exc:
        return _manifest_problem_summary(
            (event or {}).get("eventId"),
            "market manifest failed: %s: %s"
            % (type(exc).__name__, exc))


def _manifest_problem_summary(event_id, problem):
    """Manifest summary shape for a fixture that cannot reconcile.

    Raw counts stay None, never zero: zero would claim the fixture
    offered no markets. The problem is named, so proof and the
    eligibility gate fail in the open with a reason."""
    return {"eventId": event_id, "raw_markets": None,
            "raw_outcomes": None, "counts": None, "sha256": None,
            "unmodeled": [], "problems": [problem]}


def stamp_one_engine(verdict, feats=None, slip_eligible=None,
                     odds_age_hours=None, market_manifest=None):
    """Stamp the one-engine record on a verdict, in place.

    The verdict comes from the engine pipeline (story_selector
    internals, now reached through analyse_fixture). This stamp is
    the single chain a card answers with: central estimate, story,
    arbitration, line distance, pivot, blend arms, coverage, layers
    and the one published score. No second score is published.
    """
    sel = verdict.get("selection") or {}
    central = verdict.get("central") or {}
    scores = verdict.get("story_scores") or {}
    story_strength = 0.0
    if isinstance(scores, dict):
        entry = scores.get(verdict.get("story"))
        if isinstance(entry, dict):
            story_strength = entry.get("score") or 0.0
        elif isinstance(entry, (int, float)):
            story_strength = entry
    coverage = coverage_vector(feats, odds_age_hours=odds_age_hours)
    blend = None
    if sel.get("p_stats") is not None and sel.get("p_fair") is not None:
        blend = blend_arms(sel["p_stats"], sel["p_fair"])
    # Eligibility is gate truth, not a stamp-time guess. A known
    # failure (no bet, or the selection itself ineligible) stamps
    # False. Anything else is unknown (None) until the later board
    # and pricing gates decide; they update it through
    # set_slip_eligible or the top-level flag rank reads first.
    # An explicit bool from a caller who ran the gates stands, and
    # a gate value already on the verdict is never overwritten.
    if market_manifest is None:
        market_manifest = verdict.get("market_manifest")
    manifest_problems = ((market_manifest or {}).get("problems")
                         if isinstance(market_manifest, dict) else None)
    existing = verdict.get("slip_eligible")
    if manifest_problems:
        # Fail closed: unreconciled raw markets or a broken register
        # withhold eligibility. Unmodeled rows alone do not; they
        # are named in the summary beside the pick.
        slip_eligible, elig_state = False, "manifest_gate_failed"
    elif isinstance(existing, bool):
        slip_eligible, elig_state = existing, "gate_set"
    elif isinstance(slip_eligible, bool):
        elig_state = "gate_set"
    elif verdict.get("no_bet") or sel.get("eligible") is False:
        slip_eligible, elig_state = False, "known_ineligible"
    else:
        slip_eligible, elig_state = None, "unknown_until_gates"
    line = sel.get("line")
    mu_total = central.get("mu_total")
    # Distance from the central total only means something for a
    # full-match goal-total line. An Asian Handicap or corners line
    # against expected total goals is a nonsense number, so those
    # record not applicable instead of a figure.
    market = str(sel.get("market") or "")
    goal_total = market == "Over/Under" or (
        "over/under" in market.lower()
        and not any(t in market.lower() for t in
                    ("half", "team", "corner", "card", "&")))
    distance, distance_basis = None, "not_applicable"
    if goal_total and isinstance(line, (int, float)) and isinstance(
            mu_total, (int, float)):
        distance = round(abs(mu_total - line), 4)
        distance_basis = "mu_total"
    pivot = {"pivoted": bool(verdict.get("pivoted"))}
    if pivot["pivoted"]:
        record = verdict.get("pivot_record") or {}
        pivot["from"] = (record.get("original_market")
                         or record.get("original_story"))
        pivot["to"] = ("%s %s" % (sel.get("market"), sel.get("outcome"))
                       ).strip()
        pivot["record"] = record or None
    verdict["one_engine"] = {
        "version": ONE_ENGINE_VERSION,
        "central": central or None,
        "story": verdict.get("story"),
        "story_scores": scores,
        "arbitration_order": verdict.get("arbitration_order"),
        "line_distance_from_central": distance,
        "line_distance_basis": distance_basis,
        "pivot": pivot,
        "blend": blend,
        "coverage": coverage,
        "market_manifest": market_manifest,
        "layers": LAYERS,
        "published_score": published_score(
            sel, story_strength=story_strength,
            coverage_tier=coverage["tier"],
            odds_age_hours=odds_age_hours),
        "slip_eligible": slip_eligible,
        "slip_eligible_state": elig_state,
    }
    verdict["published_score"] = verdict["one_engine"]["published_score"]
    verdict["slip_eligible"] = slip_eligible
    if market_manifest is not None:
        verdict["market_manifest"] = market_manifest
    return verdict


def _mint_gate_proof(run_dir, board_date, generation_id, proof):
    """Valid proof, or run the hard gate and mint one.

    A caller supplied boolean is gone. Only a proof object
    minted by a ready hard gate check and bound to the
    supplied run folder, board date and generation, or a
    ready gate check here against expected identity, lets
    analysis proceed.
    """
    from aimode_enrichment_owner import (
        HardGateProof, require_hard_gate)
    if HardGateProof.is_valid(proof):
        proof.verify(run_dir=run_dir, board_date=board_date,
                     generation_id=generation_id)
        return proof
    if proof is not None:
        raise ValueError(
            "hard AI Mode enrichment gate blocks analysis: "
            "invalid_gate_proof count 1")
    if not run_dir:
        raise ValueError(
            "hard AI Mode enrichment gate blocks analysis: "
            "missing_run_folder count 1")
    gate = require_hard_gate(
        run_dir, "analysis", expected_board_date=board_date,
        expected_generation_id=generation_id)
    return gate["proof"]


def analyse_fixture(event, fd_row=None, last5=None, enrichment=None,
                    slip_eligible=None, odds_age_hours=None,
                    run_dir=None, board_date=None,
                    generation_id=None, _gate_proof=None, **kwargs):
    """One-engine entry point for one fixture.

    Hard gate: a run folder with ready AI Mode enrichment for
    the expected board date and generation is required, or a
    gate proof object minted by a board entry that already
    checked the whole board. Missing run folder and missing
    expected identity fail closed. No degraded proceed.
    """
    _mint_gate_proof(run_dir, board_date, generation_id, _gate_proof)
    verdict = _ss()._select_fixture_impl(
        event, fd_row=fd_row, last5=last5,
        enrichment=enrichment, **kwargs)
    feats = _ss().build_features(event, fd_row, last5, enrichment)
    return stamp_one_engine(
        verdict, feats=feats, slip_eligible=slip_eligible,
        odds_age_hours=odds_age_hours,
        market_manifest=_market_manifest_summary(event, verdict))


def analyse_board(events, fd_by_id=None, last5_by_id=None,
                  enrichment_by_id=None, run_dir=None,
                  board_date=None, generation_id=None,
                  _gate_proof=None, **kwargs):
    """One-engine board entry point. Returns stamped verdicts.

    Hard gate first against expected identity. The minted
    proof object, never a boolean, carries the check to each
    fixture.
    """
    proof = _mint_gate_proof(
        run_dir, board_date, generation_id, _gate_proof)
    fd_by_id, last5_by_id = fd_by_id or {}, last5_by_id or {}
    enrichment_by_id = enrichment_by_id or {}
    return [analyse_fixture(
        event, fd_row=fd_by_id.get(event.get("eventId")),
        last5=last5_by_id.get(event.get("eventId")),
        enrichment=enrichment_by_id.get(event.get("eventId")),
        _gate_proof=proof, **kwargs)
        for event in events or []]

_HANDOFF_KEYS = (
    "market", "outcome", "confidence", "findings", "disagrees",
    "disagrees_basis", "story_market", "line", "final_p", "odds",
    "book_odds", "odds_source", "story_markets", "ev_value",
    "arbitration_score", "data_citations", "elo_w", "elo_w_basis",
    "previews_found", "preview_status", "preview_note",
    "livescore_form_present",
    # Emitted by emit_story_verdict; a handoff-only record must not
    # lose them in promotion.
    "story", "eventId", "odds_check",
)


def board_record(verdict):
    """One-engine board record for story_verdicts.json.

    The file name stays because verifier, merge, checklist and report
    consumers read it by that name. The record itself is the
    one-engine record: handoff fields promoted to the top level, the
    one_engine stamp and published score present, and no legacy
    story_verdict field. Consumers that read the inner handoff fall
    back to the outer record, which now carries the same fields.
    Idempotent on records already in this shape, including early
    records merged in from an older run folder. A record merged
    without its raw markets has no manifest to reconcile, so it
    carries a named problem summary at both levels and fails
    closed. It never carries a silent None: proof would read that
    as an absent summary with no reason, and an unreconciled
    fixture must not enter a slip.
    """
    rec = dict(verdict or {})
    handoff = rec.pop("story_verdict", None)
    if isinstance(handoff, dict):
        for key in _HANDOFF_KEYS:
            if rec.get(key) is None and handoff.get(key) is not None:
                rec[key] = handoff[key]
        if rec.get("runner_up") is None and handoff.get("runner_up"):
            rec["runner_up"] = handoff["runner_up"]
    nested = rec.get("one_engine")
    manifest = rec.get("market_manifest")
    if not isinstance(manifest, dict) and isinstance(nested, dict):
        manifest = nested.get("market_manifest")
    if not isinstance(manifest, dict):
        manifest = _manifest_problem_summary(
            rec.get("eventId"),
            "market manifest absent: record merged without raw "
            "markets, raw outcomes cannot be reconciled")
    if not isinstance(nested, dict):
        # No feats at merge time: coverage stamps missing, not thin.
        # Eligibility stays unknown unless a gate already set it,
        # and a problem manifest fails closed inside the stamp.
        eligible = rec.get("slip_eligible")
        stamp_one_engine(
            rec, slip_eligible=eligible
            if isinstance(eligible, bool) else None,
            market_manifest=manifest)
    else:
        rec["market_manifest"] = manifest
        nested["market_manifest"] = manifest
        if manifest.get("problems"):
            rec["slip_eligible"] = False
            nested["slip_eligible"] = False
            nested["slip_eligible_state"] = "manifest_gate_failed"
    if isinstance(rec.get("one_engine"), dict) and isinstance(
            rec.get("slip_eligible"), bool) and (
            rec["one_engine"].get("slip_eligible")
            is not rec["slip_eligible"]):
        # A later gate set the top-level flag after stamping; sync
        # the nested chain to that gate truth. Already in sync
        # stays untouched, so board_record is idempotent.
        set_slip_eligible(rec, rec["slip_eligible"],
                          basis="gate_top_level")
    return rec


def pick_from_record(event_id, verdict):
    """Verifier pick from a one-engine board record."""
    return _ss().leg_to_pick(event_id, board_record(verdict))


def get_pick(event_id, fixture_data, **kwargs):
    """Verifier live pick through the one-engine entry. Never raises:
    a failure returns the no-bet pick shape, as before."""
    try:
        if isinstance(fixture_data, dict) and "event" in fixture_data:
            event = fixture_data.get("event") or {}
            kwargs.setdefault("fd_row", fixture_data.get("fd_row"))
            kwargs.setdefault("last5", fixture_data.get("last5"))
            kwargs.setdefault("enrichment",
                              fixture_data.get("enrichment"))
            kwargs.setdefault("run_dir",
                              fixture_data.get("run_dir"))
        else:
            event = fixture_data or {}
        verdict = analyse_fixture(event, **kwargs)
        return _ss().leg_to_pick(event_id or event.get("eventId"),
                               verdict)
    except Exception as exc:
        return {"eventId": event_id, "market": None, "outcome": None,
                "odds": None, "specifier": "", "story_scores": {},
                "confidence": 0.0,
                "evidence": "One engine error (%s: %s) -- no pick."
                % (type(exc).__name__, exc),
                "story": None, "story_market": None, "line": None,
                "final_p": None, "mode": "shadow", "fallback": False,
                "one_engine": None, "published_score": None,
                "slip_eligible": False,
                "no_bet": True, "no_bet_reason_code": "data_void"}


def main(argv=None):
    """Live board CLI. Same arguments, inputs, outputs and failure
    behaviour as the standalone selector CLI it replaces: events
    file in, story_picks, story_verdicts, benchmark and shadow rows
    out, early merge after, non-zero exit on merge failure. The
    difference is the path: every fixture goes through
    analyse_fixture, so story, analysis and selection are one
    pipeline and every written record carries the one-engine stamp,
    both blend arms and the one published score.

    Hard gate first, Peter 29 Dec 2026 1:54am Nigerian time:
    no analysis without AI Mode enrichment for all acquired
    fixtures. The run folder is the --out folder, or the
    events file folder. Pending, captcha, malformed, expired
    or absent census returns exit 2 with blockers named and
    writes no verdicts. No degraded proceed."""
    import os
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    run_dir = None
    events_path = None
    board_date = None
    generation_id = None
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("--out", "--date", "--generation") \
                and index + 1 < len(args):
            if arg == "--out":
                run_dir = args[index + 1]
            elif arg == "--date":
                board_date = args[index + 1]
            else:
                generation_id = args[index + 1]
            index += 2
            continue
        if arg.startswith("--out="):
            run_dir = arg.split("=", 1)[1]
        elif arg.startswith("--date="):
            board_date = arg.split("=", 1)[1]
        elif arg.startswith("--generation="):
            generation_id = arg.split("=", 1)[1]
        elif not arg.startswith("-") and events_path is None:
            events_path = arg
        index += 1
    if run_dir is None and events_path:
        run_dir = os.path.dirname(os.path.abspath(events_path))
    if run_dir is None:
        print("WITHHELD: hard AI Mode enrichment gate blocks "
              "analysis: missing_run_folder count 1")
        return 2
    from aimode_enrichment_owner import hard_gate
    gate = hard_gate(
        run_dir, expected_board_date=board_date,
        expected_generation_id=generation_id)
    if not gate["ready"]:
        print("WITHHELD: hard AI Mode enrichment gate "
              "blocks analysis: %s"
              % "; ".join(gate["blockers"][:20]))
        return 2
    return _ss().main(argv)


if __name__ == "__main__":
    import sys
    sys.exit(main())
