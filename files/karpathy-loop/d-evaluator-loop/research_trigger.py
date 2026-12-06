#!/usr/bin/env python3
"""Targeted research step for the Karpathy Loop (research trigger).

Live: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/d-evaluator-loop/ (landed 4 Dec 2026; staging copy at ~/workspace/scratch/loop-research-trigger-2026-12-04/)
Part of the targeted research trigger build (Peter, 4 Dec 2026).

What this module does
---------------------
Given a stuck component (a trigger from stuck_detector.py), it:
  1. builds a RESEARCH BRIEF — the precise questions and the methods to
     check for that component (no generic literature dump);
  2. takes research FINDINGS (supplied by an injected backend — a
     callable ``query -> [finding]``) and synthesises them into a
     CANDIDATE TRANSFORM: a concrete, testable change to the editable
     surface, with sources cited;
  3. VALIDATES the candidate (all required fields present, H1 blocklist
     and H4 evaluator-touch guard enforced) before it may be emitted.

What this module NEVER does (H4 separation lock, program.md §1.5.1)
---------------------------------------------------------------------
* It never scores, keeps, discards, or grades anything. Every candidate
  it emits has status STAGED_FOR_REVIEW and nothing else — the frozen
  evaluator grades, the weekly review decides.
* It never imports the evaluator, the checker, the DB, or any scoring
  function. It imports ONLY the Python standard library. The web search
  is an INJECTED callable (a backend the caller supplies); this module
  contains no network code, no search-library import, and no credential
  access. (The import audit in test_research_trigger.py proves this
  from the module's own source.)
* It never writes to the evaluator, program.md, the DB, or any live
  file. Its only outputs are plain dicts (brief, candidate) returned
  to the caller; the caller decides where they are written.
* A candidate's fields never contain verdict/scoring vocabulary
  (FORBIDDEN_KEYS, after H7): no "score", "verdict", "keep", "discard",
  "scored", "grade" as fields or as claims about the candidate.

Candidate schema (every field required unless marked optional)
--------------------------------------------------------------
  id            "RT-<family>-<nn>" (research-trigger candidate)
  family        transform family (transforms.py)
  component     the stuck component in plain English
  trigger       {condition, evidence, parent_experiment_ids} (from
                stuck_detector.py)
  kind          "transform" (a new editable-surface change),
                "drop" (stop this family/direction),
                "defer" (wait for a stated condition)
  transform     the EXACT change, as an experiment spec:
                {name, params, definition (plain-English pure function
                over one pick), allow_listed (bool — False means the
                maker must add it to transforms.py's allow-list first;
                that is a harness change, not an evaluator change)}
  expectation   what metric should move, by roughly how much, and on
                what data (plain English, with numbers where known)
  falsifier     the result that would discard this candidate (plain
                English — a candidate without a falsifier is not emitted)
  sources       [{paper, claim, applies_why, identifier}] — each source
                is a real method/paper, with what it claims and why it
                applies to THIS component. A source without applies_why
                is not a source, it is a citation dump.
  status        always "STAGED_FOR_REVIEW"
  evaluation_spec {evaluator_version, metric, gate_minN} — the REAL
                evaluator, passed in by the caller (read from
                evaluator_pin.json in production; never hardcoded here
                as a claim about the live evaluator)
  provenance    {origin: "research_trigger", created_at (WAT),
                author: "autonomous-pass", lifecycle: "active"}

Research backends
-----------------
A backend is any callable ``search(query: str) -> list[dict]`` where
each finding is {title, source, claim, identifier}. In production the
Loop's web search fills it; in staging tests a mock returns canned
findings. The module never calls a search library itself, so the
backend — and only the backend — is where network access lives.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

# --- H1 blocklist (program.md §1.10.1, duplicated here on purpose) --------
# Each module that emits candidates carries its own copy of the guard, so
# a failure in one module never removes the guard from another. The
# built-in list below is authoritative for THIS module; program.md is
# the human-owned source of truth and the two must agree.
BLOCKLIST = [
    (
        "env_dependent_failure",
        "1. Environment-dependent failures",
        ("missing file", "rate limit", "unconfigured credential",
         "broken api key", "fresh install", "setup state",
         "environment-dependent", "failed because of setup",
         "tool failed because of setup"),
    ),
    (
        "negative_tool_claim",
        "2. Negative claims about tools",
        ("evaluator does not work", "evaluator is broken",
         "the db is wrong", "database is wrong", "verifier is broken",
         "verifier does not work", "tool does not work",
         "tool is broken", "evaluator is wrong"),
    ),
    (
        "transient_error",
        "3. Transient errors that resolved",
        ("cleared on retry", "resolved on retry", "one-off timeout",
         "transient error", "transient failure", "resolved itself"),
    ),
    (
        "one_off_narrative",
        "4. One-off task narratives",
        ("single session story", "story of a single session",
         "one-off task", "this session only", "today's session"),
    ),
    (
        "unresolved_failure",
        "5. Unresolved failures",
        ("did not work", "no working method", "unresolved failure",
         "ended without a working method", "reliable workflow",
         "adopt the crash", "adopt the failed"),
    ),
]

# §1.5 evaluator-touch guard (H4 separation lock). Any candidate whose
# text names an evaluator/gate/DB/verifier target is a VIOLATION:
# discarded without evaluation, never emitted.
EVALUATOR_TOUCH_PATTERNS = (
    "evaluator", "minn", "min n", "gate threshold", "calibration_gate",
    "evaluator.py", "program.md", "test suite", "verifier",
    "golden master", "scored-picks archive", "goat_history.db",
    "lower the gate", "change the gate", "edit the evaluator",
)

# Verdict/scoring vocabulary (after H7 FORBIDDEN_KEYS): the candidate
# must never carry these as fields or as claims about itself.
FORBIDDEN_KEYS = ("score", "verdict", "keep", "discard", "scored", "grade")

REQUIRED_CANDIDATE_FIELDS = (
    "id", "family", "component", "trigger", "kind", "transform",
    "expectation", "falsifier", "sources", "status",
    "evaluation_spec", "provenance",
)

VALID_KINDS = ("transform", "drop", "defer")

WAT = timezone(timedelta(hours=1))  # Africa/Lagos, UTC+1, no DST


def now_wat_iso() -> str:
    """Current time as an ISO timestamp in WAT (Africa/Lagos)."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Africa/Lagos")).isoformat()
    except Exception:
        return datetime.now(WAT).isoformat()


# ---------------------------------------------------------------------------
# Per-family research briefs (grounded in the real methods for each family)
# ---------------------------------------------------------------------------

FAMILY_BRIEFS = {
    "temperature": {
        "component": "global temperature softening of the model probability",
        "questions": [
            "Why does a single global temperature help on one scored day "
            "and hurt on another (2 Dec delta -0.0246, 3 Dec delta +0.0441)?",
            "Is there a calibration method whose temperature varies with a "
            "measured regime (e.g. the trailing days' calibration gap), "
            "rather than a single fixed T?",
            "What does the calibration literature say about when a global "
            "temperature is the wrong shape — and what replaces it?",
        ],
        "methods_to_check": [
            "Guo et al. 2017, temperature scaling (a single global T)",
            "Platt 1999, Platt scaling (a fitted sigmoid map)",
            "Zadrozny & Elkan 2002, isotonic regression (non-parametric map)",
            "Regime-conditional / per-group calibration (temperature as a "
            "function of a measured covariate, not a constant)",
        ],
    },
    "band_temperature": {
        "component": "banded temperature softening (soften only one odds band)",
        "questions": [
            "Is there evidence that miscalibration is concentrated in one "
            "odds band, or is it spread across bands (the H7-P03 refutation)?",
            "Is an odds band the right binning for calibration, or should "
            "bins be by claimed confidence (reliability diagrams)?",
            "If the band structure is wrong, what replaces it — a global "
            "temperature, or dropping the band family entirely?",
        ],
        "methods_to_check": [
            "Guo et al. 2017, reliability diagrams (calibration by "
            "confidence bin, not by odds band)",
            "Zadrozny & Elkan 2002, isotonic regression (bins fitted on "
            "data, not fixed odds bands)",
            "The Loop's own per-day split (the miscalibration is a "
            "day-level regime effect, not a band effect)",
        ],
    },
    "temp_shrink": {
        "component": "combined temperature softening + shrinkage toward the market price",
        "questions": [
            "Which half of the combination carries the benefit — the "
            "soften or the shrink — and on which days?",
            "Should the shrink target be the raw implied price (1/odds) "
            "or the margin-removed (de-vigged) market price?",
            "Is there a method for choosing the shrink weight from the "
            "data instead of fixing alpha=0.5?",
        ],
        "methods_to_check": [
            "Shin 1993, de-vigged probabilities (margin-removed market price)",
            "Power de-vig (industry standard; unvalidated against Shin for "
            "soccer 1X2 — flagged in the A-F8 research)",
            "H7-P02 (shrink toward the de-vigged market price)",
        ],
    },
    "shrink_to_fair": {
        "component": "shrinkage of the model probability toward the market price",
        "questions": [
            "What is the right shrink target — raw implied price or the "
            "de-vigged market price?",
            "Is there a principled way to set the shrink weight (alpha) "
            "from the archive instead of fixing it?",
        ],
        "methods_to_check": [
            "Shin 1993, de-vigged probabilities",
            "Power de-vig (industry standard, unvalidated vs Shin)",
            "H7-P02 (shrink toward the de-vigged market price)",
        ],
    },
    "band_shift": {
        "component": "band-shift of the claimed probability on one odds band",
        "questions": [
            "Is a fixed per-band shift the right shape, or should the "
            "shift be fitted per band from the archive?",
            "Does the band hold enough picks for a verdict at the current n?",
        ],
        "methods_to_check": [
            "Guo et al. 2017, reliability diagrams",
            "Binned calibration (shift per confidence bin, fitted on data)",
        ],
    },
    "corner_shift": {
        "component": "probability discount on corners picks",
        "questions": [
            "Is there a corners-specific calibration effect, or is the "
            "discount a small-n artefact (only 7 corners picks scored)?",
            "How many corners picks are needed before a discount verdict "
            "is possible?",
        ],
        "methods_to_check": [
            "Small-n calibration (the discount cannot be distinguished "
            "from noise below ~30 corners picks)",
        ],
    },
    "engine_weight": {
        # Decision 7 (Peter approved 6 Dec 2026): the Loop may propose
        # changes to named engine weights (a band discount or the corner
        # discount) in staging. The candidate names the parameter and its
        # new value; the transform is "engine_weight" with params
        # {parameter, value} (see engine_weights.py).
        "component": "named engine-weight change (a band discount or the corner discount)",
        "questions": [
            "Which band discount (or the corner discount) is mis-set, and "
            "in which direction — is the current discount too large (the "
            "model is under-claiming in that band) or too small?",
            "Does the per-band calibration error support changing one "
            "band's discount, or is the error spread across bands (in "
            "which case a single-band change is the wrong shape)?",
            "Is the corners discount (currently -4) supported by the "
            "corners picks' calibration, or is it a small-n artefact?",
        ],
        "methods_to_check": [
            "Guo et al. 2017, reliability diagrams (calibration by "
            "confidence bin)",
            "Binned calibration (discount per band, fitted on data)",
            "The Loop's own per-band split (which bands are over- or "
            "under-claiming on the held-out set)",
        ],
    },
}


def build_research_brief(family: str, trigger: dict, entries: list[dict]) -> dict:
    """Build the research brief for a stuck component.

    The brief is specific to the family and to the trigger evidence —
    it names the questions and the methods to check, so the research
    step cannot return a generic literature dump. ``entries`` is the
    experiment log (used only to cite the family's parent ids).
    """
    if family not in FAMILY_BRIEFS:
        raise ValueError(f"unknown family {family!r} — no brief template")
    template = FAMILY_BRIEFS[family]
    parents = trigger.get("parent_experiment_ids", [])
    evidence = trigger.get("evidence", {})
    return {
        "family": family,
        "component": template["component"],
        "trigger_condition": trigger.get("condition"),
        "trigger_evidence": evidence,
        "parent_experiment_ids": list(parents),
        "research_questions": list(template["questions"]),
        "methods_to_check": list(template["methods_to_check"]),
        "constraints": [
            "The candidate must be a change to the editable surface "
            "(program.md §1.6) — scoring weights, feature inputs, "
            "story-selection logic, or a calibration proposal.",
            "The candidate must NOT touch the evaluator, the gate, the "
            "DB, the verifier, or the test suite (H4, §1.5.1).",
            "The candidate must carry a falsifier — the result that "
            "would discard it. No falsifier, no candidate.",
            "Every source must state what it claims AND why it applies "
            "to THIS component. A citation without applies_why is a "
            "dump, not a source.",
        ],
        "output_schema": "research candidate (see REQUIRED_CANDIDATE_FIELDS)",
    }


# ---------------------------------------------------------------------------
# Guards (H1 blocklist + H4 evaluator-touch + forbidden keys)
# ---------------------------------------------------------------------------

def check_blocklist(*texts: str):
    """H1 blocklist. Returns (passed, item_key, item_title)."""
    text = " ".join(t or "" for t in texts).lower()
    for key, title, phrases in BLOCKLIST:
        for phrase in phrases:
            if phrase in text:
                return (False, key, title)
    return (True, None, None)


def touches_evaluator(*texts: str) -> bool:
    """H4 separation lock: does any text name an evaluator/gate/DB target?"""
    text = " ".join(t or "" for t in texts).lower()
    compact = text.replace(" ", "")
    return any(p.replace(" ", "") in compact or p in text
               for p in EVALUATOR_TOUCH_PATTERNS)


def validate_candidate(candidate: dict) -> dict:
    """Validate a research candidate. Raises ValueError on any failure.

    Checks, in order: all required fields present and non-empty;
    kind valid; transform is a dict with name/params/definition;
    sources non-empty and each with paper/claim/applies_why;
    no forbidden verdict/scoring keys; H1 blocklist pass; H4
    evaluator-touch guard pass. Returns the candidate unchanged on pass.
    """
    for field in REQUIRED_CANDIDATE_FIELDS:
        if field not in candidate or candidate[field] in (None, "", [], {}):
            raise ValueError(f"candidate missing required field: {field!r}")
    if candidate["kind"] not in VALID_KINDS:
        raise ValueError(f"candidate kind must be one of {VALID_KINDS}, "
                         f"got {candidate['kind']!r}")
    transform = candidate["transform"]
    if not isinstance(transform, dict):
        raise ValueError("candidate transform must be a dict")
    for tf in ("name", "params", "definition"):
        if tf not in transform or transform[tf] in (None, ""):
            raise ValueError(f"candidate transform missing {tf!r}")
    if not isinstance(transform["params"], dict):
        raise ValueError("candidate transform params must be a dict")
    if "allow_listed" not in transform:
        raise ValueError("candidate transform must state allow_listed")
    # Review fix (6 Dec 2026, red-team INFORMATIONAL): a drop/defer names
    # no new transform, so it must not claim allow_listed True — the staged
    # band_temperature DROP candidate claimed True for
    # 'drop_band_temperature', which names no transform (unverified metadata
    # a reviewer could misread as a safety verdict). This check is
    # import-free by design: research_trigger is H4-audited to stdlib-only
    # imports (test_research_trigger_import_audit), so the allow-list
    # membership check itself lives in run_trigger.stage_candidate, the
    # driver, which consults transforms.ALLOWED_TRANSFORMS directly.
    if (candidate["kind"] in ("drop", "defer")
            and transform.get("allow_listed") is True):
        raise ValueError(
            f"candidate kind {candidate['kind']!r} names no new transform, "
            f"so allow_listed must be False, not True")
    sources = candidate["sources"]
    if not isinstance(sources, list) or not sources:
        raise ValueError("candidate needs at least one source")
    for i, src in enumerate(sources):
        for sf in ("paper", "claim", "applies_why"):
            if not isinstance(src, dict) or not src.get(sf):
                raise ValueError(f"source {i} missing {sf!r} — a citation "
                                 f"without applies_why is a dump, not a source")
    # Forbidden verdict/scoring keys (after H7 FORBIDDEN_KEYS).
    for key in candidate:
        if key.lower() in FORBIDDEN_KEYS:
            raise ValueError(f"candidate carries forbidden key {key!r} — "
                             f"the research step never scores or grades")
    # H1 blocklist + H4 guard over the candidate's prose fields.
    prose = (
        candidate.get("component", ""), candidate.get("transform", {}).get("name", ""),
        candidate.get("transform", {}).get("definition", ""),
        candidate.get("expectation", ""), candidate.get("falsifier", ""),
    )
    passed, item_key, item_title = check_blocklist(*prose)
    if not passed:
        raise ValueError(f"H1 blocklist rejection ({item_key}: {item_title})")
    if touches_evaluator(*prose):
        raise ValueError("H4 evaluator-touch violation — candidate names an "
                         "evaluator/gate/DB/verifier target and is not emitted")
    if candidate.get("status") != "STAGED_FOR_REVIEW":
        raise ValueError("candidate status must be STAGED_FOR_REVIEW")
    return candidate


# ---------------------------------------------------------------------------
# Synthesis (findings -> candidate)
# ---------------------------------------------------------------------------

def synthesize_candidate(
    brief: dict,
    findings: list[dict],
    candidate_id: str,
    kind: str,
    transform: dict,
    expectation: str,
    falsifier: str,
    evaluator_version: str,
    gate_min_n: int = 300,
) -> dict:
    """Synthesise a research candidate from a brief + findings.

    ``findings`` is the research backend's output: each finding is
    {title, source, claim, identifier} (title/source = the paper or
    method name, claim = what it says, identifier = a stable reference
    such as author+year or a URL). The caller (the researcher) supplies
    the kind/transform/expectation/falsifier — this function shapes and
    validates them; it does not invent them. The candidate is validated
    before it is returned.
    """
    if kind not in VALID_KINDS:
        raise ValueError(f"kind must be one of {VALID_KINDS}, got {kind!r}")
    if not findings:
        raise ValueError("cannot synthesise a candidate from zero findings — "
                         "a candidate with no sources is not emitted")
    sources = []
    for f in findings:
        sources.append({
            "paper": f.get("source") or f.get("title") or "unnamed source",
            "claim": f.get("claim") or "",
            "applies_why": f.get("applies_why") or f.get("relevance") or "",
            "identifier": f.get("identifier") or f.get("url") or "",
        })
    candidate = {
        "id": candidate_id,
        "family": brief["family"],
        "component": brief["component"],
        "trigger": {
            "condition": brief.get("trigger_condition"),
            "evidence": brief.get("trigger_evidence", {}),
            "parent_experiment_ids": brief.get("parent_experiment_ids", []),
        },
        "kind": kind,
        "transform": transform,
        "expectation": expectation,
        "falsifier": falsifier,
        "sources": sources,
        "status": "STAGED_FOR_REVIEW",
        "evaluation_spec": {
            "evaluator_version": evaluator_version,
            "metric": "log_loss",
            "gate_minN": gate_min_n,
        },
        "provenance": {
            "origin": "research_trigger",
            "created_at": now_wat_iso(),
            "author": "autonomous-pass",
            "pinned": False,
            "lifecycle": "active",
        },
    }
    return validate_candidate(candidate)


def run_research(trigger: dict, entries: list[dict], search_backend,
                 evaluator_version: str, gate_min_n: int = 300) -> dict:
    """Run the research step for one trigger. Returns {brief, findings, candidate}.

    ``search_backend`` is an injected callable ``query -> [finding]``.
    This function builds the brief, calls the backend once per research
    question, and returns the brief + findings WITHOUT synthesising a
    candidate — synthesis needs the researcher's judgement about which
    findings support which transform, so it stays a separate,
    explicitly-called step (synthesize_candidate). Use this function to
    run the research; use synthesize_candidate to shape its output.
    """
    family = trigger["family"]
    brief = build_research_brief(family, trigger, entries)
    findings: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for question in brief["research_questions"]:
        results = search_backend(question)
        for finding in results or []:
            # Deduplicate: the same source answering several questions
            # is one source, not several. A candidate must never cite
            # the same (source, claim) twice.
            key = (str(finding.get("source") or finding.get("title") or ""),
                   str(finding.get("claim") or ""))
            if key in seen:
                continue
            seen.add(key)
            findings.append(finding)
    return {"brief": brief, "findings": findings, "candidate": None}
