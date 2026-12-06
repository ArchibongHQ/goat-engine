"""LLM reader — shared constants and exact phrases.

The reader is a SECOND READER for the merged verifier (design
``goat_verifier_merge_design.md`` §2–§3, OD13). It reads a finished
board (verdicts + slips + evidence trail + the deterministic P2
outcomes) and may only VETO or DOWNGRADE a leg. It never adds a leg,
never selects a market, never swaps, never removes, and never
overrides a deterministic code threshold. The deterministic verifier
stays the decider: the reader's outputs attach as annotations and a
vetoed leg ships LABELLED, never dropped (never-remove rule).

Environment variables (see reader_model.py):
  GOAT_LLM_API_KEY  — the only way a live model is reached (env only,
                      never hardcoded, never invented, never logged).
  GOAT_READER_ENABLED — "1" enables the reader pass; anything else
                      (including unset) means the pass is skipped,
                      fail-closed, board unaffected.
"""
from __future__ import annotations

# Decisions the reader may return. No other decision string is valid.
DECISION_KEEP = "KEEP"
DECISION_DOWNGRADE = "DOWNGRADE"
DECISION_VETO = "VETO"
VALID_DECISIONS = (DECISION_KEEP, DECISION_DOWNGRADE, DECISION_VETO)

# Confidence haircuts the reader may apply, in points. A downgrade
# applies to the DISPLAYED confidence as a labelled annotation; the
# deterministic combined score and slip membership are unchanged.
# A veto carries no haircut (it is a label, not a number).
HAIRCUT_LADDER = (0, 5, 10, 15)
MAX_HAIRCUT = 15

# A veto must cite at least one line from the EVIDENCE section of the
# leg's evidence block — the enrichment lines (E) or the P2
# re-derivation lines (P) — never only the verdict's own rationale
# (V). A veto grounded only in the analysis's own claims is not a
# second opinion. (Decided 1 Dec 2026, review fix: the code counted
# E only while the docs said "enrichment / re-derivation / previews";
# E or P is the rule.)
VETO_MIN_EVIDENCE_CITATIONS = 1

# A DOWNGRADE or VETO reason must contain at least one checkable
# fact verified against the evidence block (an odd, a percentage, a
# date, a code, or a team/fixture phrase). A bare assertion with no
# verifiable fact in it is not an auditable judgement and is
# rejected (the correction turn may add one).
MIN_GROUNDED_FACTS = 1

# If vetoes exceed this share of legs read, the pass records
# reader_veto_rate_exceeded (monitoring flag for the 06:30 review);
# the vetoes still attach as labels.
VETO_RATE_ALERT = 0.10

# The model gets exactly one correction turn after a grounding or
# validation failure (C2 pattern), then the leg keeps its
# deterministic verdict.
MAX_CORRECTION_TURNS = 1

# Reader label written onto a vetoed leg in the annotations sidecar.
READER_VETO_LABEL = "READER_VETO"

# Reader version recorded in every result file.
READER_VERSION = "goat-reader 1.0.0"

# Model tiers. The reader uses mid only (judgement over evidence);
# cheap is classification, top is never used anywhere.
TIER_CHEAP = "cheap"
TIER_MID = "mid"
TIER_TOP = "top"

# Environment variables.
ENV_LLM_API_KEY = "GOAT_LLM_API_KEY"
ENV_LLM_BASE_URL = "GOAT_LLM_BASE_URL"
ENV_LLM_MID_MODEL = "GOAT_LLM_MID_MODEL"
ENV_READER_ENABLED = "GOAT_READER_ENABLED"

# Exact abstention text the reader records when it cannot judge a
# leg (no usable evidence, or grounding failed after the correction
# turn). The leg keeps its deterministic verdict.
ABSTENTION = (
    "Reader abstained — deterministic verdict stands."
)
