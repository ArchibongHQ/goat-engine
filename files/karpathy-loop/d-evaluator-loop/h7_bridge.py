#!/usr/bin/env python3
"""H7 bridge: research candidate -> CONTRACTS.md proposal (emission point).

Live: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/d-evaluator-loop/ (landed 4 Dec 2026; staging copy at ~/workspace/scratch/loop-research-trigger-2026-12-04/)
Part of the targeted research trigger build (Peter, 4 Dec 2026).

What this module does
---------------------
Takes a VALIDATED research candidate (from research_trigger.py) and
turns it into a full CONTRACTS.md proposal — the same schema H6 and H7
emit, consumed by the weekly review. It is the SINGLE emission point
for research-derived candidates: no research candidate reaches the
proposal store except through here, so the guards below are enforced
exactly once, in exactly one place.

What it does, in order:
  1. Re-validates the candidate (research_trigger.validate_candidate).
     A candidate that fails validation here is NOT emitted; the
     rejection is returned (never raised past the caller) so the slice
     log can record it.
  2. Re-runs the H1 blocklist + H4 evaluator-touch guard on the
     proposal text (defense in depth — the candidate was already
     validated, but H7 re-checks before emission, as the choke point).
  3. Assigns the H2 ladder action (patch_umbrella for a mechanism
     change, new_class_level for a genuinely new family, patch_loaded
     for a refinement of a tested hypothesis, add_support for a drop /
     defer note).
  4. Builds the proposal dict per CONTRACTS.md: id H7-RTnn, source
     "h7_gepa_proposer" (origin "research_trigger" in provenance),
     evaluation_spec (the REAL evaluator, passed in — never hardcoded
     as a claim about the live evaluator), status STAGED_FOR_REVIEW.

What this module NEVER does (H4 separation lock, program.md §1.5.1)
---------------------------------------------------------------------
* It never scores, keeps, discards, or grades. It never imports the
  evaluator, the checker, or the DB. It imports ONLY the standard
  library plus research_trigger (for the candidate schema and its
  guards). The import audit in test_research_trigger.py proves this.
* It never writes to live files. It returns the proposal dict; the
  caller decides where it is written (proposals/ in staging).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone, timedelta

import research_trigger as rt

VALID_FAMILIES = (
    "temperature", "shrink", "band_shift", "corners",
    "calibration", "selection", "verifier_adjacent", "other",
    # The research trigger reasons about transform families; the
    # CONTRACTS.md family set is the reporting vocabulary, so the
    # transform families map onto it here (band_temperature and
    # temp_shrink report under the family they refine).
)
FAMILY_MAP = {
    "temperature": "temperature",
    "band_temperature": "temperature",
    "temp_shrink": "calibration",
    "shrink_to_fair": "shrink",
    "band_shift": "band_shift",
    "corner_shift": "corners",
    # Decision 7 (Peter approved 6 Dec 2026): engine-weight proposals
    # (a band discount or the corner discount) are calibration changes,
    # so they report under the calibration family.
    "engine_weight": "calibration",
}

LADDER_ACTIONS = ("patch_loaded", "patch_umbrella", "add_support", "new_class_level")

WAT = timezone(timedelta(hours=1))  # Africa/Lagos, UTC+1, no DST


def now_wat_iso() -> str:
    """Current time as an ISO timestamp in WAT (Africa/Lagos)."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Africa/Lagos")).isoformat()
    except Exception:
        return datetime.now(WAT).isoformat()


def ladder_action_for(candidate: dict) -> str:
    """Assign the H2 ladder step for a research candidate.

    transform + new mechanism  -> patch_umbrella (refines the family)
    transform + new family     -> new_class_level
    drop / defer               -> add_support (a note under the governing
                                  hypothesis: stop this direction, or wait)
    """
    kind = candidate.get("kind")
    if kind in ("drop", "defer"):
        return "add_support"
    transform = candidate.get("transform", {})
    if transform.get("allow_listed") is False:
        # A new transform (not in the allow-list) is a genuinely new
        # mechanism for the family.
        return "new_class_level"
    return "patch_umbrella"


def propose_from_research(
    candidate: dict,
    proposal_id: str,
    window_id: str,
    evaluator_version: str,
    gate_min_n: int = 300,
) -> tuple[dict | None, dict | None]:
    """Convert a validated research candidate into a CONTRACTS.md proposal.

    Returns (proposal, rejection). Exactly one is not None. A rejection
    means the candidate was NOT emitted (validation or guard failure);
    the rejection dict records the reason for the slice log.
    """
    # 1. Re-validate the candidate (the research step's own validation
    #    already ran, but H7 re-checks as the emission choke point).
    try:
        rt.validate_candidate(candidate)
    except ValueError as exc:
        return None, {
            "id": proposal_id, "reason": "validation_failed",
            "detail": str(exc),
            "candidate_id": candidate.get("id"),
        }

    family = FAMILY_MAP.get(candidate["family"])
    if family is None or family not in VALID_FAMILIES:
        return None, {
            "id": proposal_id, "reason": "unknown_family",
            "detail": f"family {candidate['family']!r} has no CONTRACTS.md mapping",
            "candidate_id": candidate.get("id"),
        }

    # 2. Re-run the guards on the proposal text (defense in depth).
    title = f"Research-derived candidate for {candidate['family']}: " \
            f"{candidate['transform']['name']}"
    change = candidate["transform"]["definition"]
    why = (
        f"Research trigger {candidate['trigger']['condition']} fired for "
        f"{candidate['family']} (parents "
        f"{', '.join(candidate['trigger'].get('parent_experiment_ids', []))}). "
        f"Research question: the component is stuck on a method question, "
        f"not on thin data. Sources: "
        + "; ".join(
            f"{s['paper']} — {s['claim']}" for s in candidate["sources"])
    )
    passed, item_key, item_title = rt.check_blocklist(title, change, why)
    if not passed:
        return None, {
            "id": proposal_id, "reason": "blocklist",
            "detail": f"H1 {item_key}: {item_title}",
            "candidate_id": candidate.get("id"),
        }
    if rt.touches_evaluator(title, change, why):
        return None, {
            "id": proposal_id, "reason": "evaluator_touch_violation",
            "detail": "proposal text names an evaluator/gate/DB/verifier target",
            "candidate_id": candidate.get("id"),
        }
    # Titles must be class-level, never session/task/experiment-named.
    if re.search(r"\b(EXP-|MACH-|session|task)\b", title, re.IGNORECASE):
        return None, {
            "id": proposal_id, "reason": "title_not_class_level",
            "detail": f"title names a session/task/experiment: {title!r}",
            "candidate_id": candidate.get("id"),
        }

    # 3-4. Build the CONTRACTS.md proposal.
    proposal = {
        "id": proposal_id,
        "source": "h7_gepa_proposer",
        "window_id": window_id,
        "created_at": now_wat_iso(),
        "title": title,
        "change": change,
        "why": why,
        "expected": candidate["expectation"],
        "mechanism": (
            "Research-derived mechanism (see candidate transform "
            f"{candidate['transform']['name']}). Falsifier: "
            f"{candidate['falsifier']}"
        ),
        "family": family,
        "parent_experiment_ids": list(
            candidate["trigger"].get("parent_experiment_ids", [])),
        "evidence": {
            "trigger_condition": candidate["trigger"]["condition"],
            "trigger_evidence": candidate["trigger"].get("evidence", {}),
            "research_sources": [
                {"paper": s["paper"], "identifier": s.get("identifier", "")}
                for s in candidate["sources"]
            ],
        },
        "blocklist_check": "pass",
        "ladder_action": ladder_action_for(candidate),
        "evaluation_spec": {
            "evaluator_version": evaluator_version,
            "metric": "log_loss",
            "gate_minN": gate_min_n,
        },
        "status": "STAGED_FOR_REVIEW",
        "provenance": {
            "origin": "research_trigger",
            "window_id": window_id,
            "created_at": now_wat_iso(),
            "author": "autonomous-pass",
            "pinned": False,
            "lifecycle": "active",
        },
        "research_candidate_id": candidate["id"],
    }
    return proposal, None
