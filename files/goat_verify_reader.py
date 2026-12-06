#!/usr/bin/env python3
"""goat_verify_reader.py — LLM-reader hook point for the Goal Verifier (NE8, v1).

No LLM key is required for v1. The verifier agent is a DETERMINISTIC
operator: every decision is made by the deterministic gate
(goat_verifier.py) and re-checked by the agent against the thresholds in
verifier_params.json. This module is the single place a live model
attaches later, and it is deliberately a READ-ONLY second opinion.

What a live reader would be ALLOWED to do (when attached):
- Read the verdict file (verifier_result_<date>.json) and the swap log
  and produce a structured second opinion: per-leg notes on whether the
  cited evidence supports the pick, phrased as advisory text.
- Its opinion is appended to the JSONL audit log as action
  ``reader_opinion`` with outcome ``ADVISORY`` — it is never a verdict,
  never a swap, never a label.

What a live reader would NEVER be allowed to do (enforced by design —
there is no code path from a reader opinion to any of these):
- Select, change, or veto a market. It cannot write verdicts.json,
  slips.json, verifier_result_<date>.json, or verifier_swaps_<date>.json.
- Override, loosen, or rewrite a threshold in verifier_params.json.
- Approve or refuse a swap. Swap approval is the deterministic re-check
  in verifier_agent.approve_swaps + the CLI guardrail in goat_verify;
  a reader opinion is not an input to either.
- Clear a WITHHELD. Only a re-gate can clear a check.

NOTE (INTEGRATION): this module is named goat_verify_reader.py, NOT
reader.py — the pipeline already has a reader.py (the P2R LLM reader,
OD13) and this hook must never overwrite it. goat_verify imports
from here.

How a model attaches (future work, not v1):
1. Implement ``Reader.read_opinion(verdict, swaps, params)`` returning
   the opinion dict documented on the class below.
2. Register the name in ``load_reader`` and pass ``--reader <name>`` to
   goat_verify. The CLI verifies the reader is read-only by construction:
   it receives only the verdict dict, the swap records, and the params
   dict — no file paths, no write handles.
3. The model needs a key only at that point (GOAT_LLM_API_KEY, via the
   Secure Vault — never in a file, never in chat).

v1 ships exactly one reader: ``NullReader``. It returns "no opinion"
for every run, so the CLI behaves identically with or without a model.
"""

READER_VERSION = "goat-verifier-reader 1.0.0"


class Reader:
    """Interface a live model must implement. Read-only by construction:
    the only inputs are in-memory dicts; the only output is an opinion
    dict the CLI logs as ADVISORY."""

    name = "reader"

    def read_opinion(self, verdict, swaps, params):
        """Return {"opinion": ..., "notes": [...]} — advisory only.

        ``verdict``: the parsed verifier_result_<date>.json dict.
        ``swaps``: the parsed verifier_swaps_<date>.json list.
        ``params``: the parsed verifier_params.json dict.
        """
        raise NotImplementedError


class NullReader(Reader):
    """v1 reader: no model attached, no opinion. Deterministic and
    keyless — the verifier runs exactly the same with this reader as
    it would with no reader at all."""

    name = "none"

    def read_opinion(self, verdict, swaps, params):
        return {
            "opinion": "none",
            "reason": ("no model attached (v1) — the deterministic "
                       "operator decides alone"),
            "notes": [],
            "legs_noted": 0,
        }


def load_reader(name):
    """Return the reader for ``name``. v1 accepts only "none" (and the
    empty default). Any other name raises ValueError: a live model is
    not attached yet, and the CLI must fail loudly rather than silently
    run without the reader it was asked for."""
    if name in (None, "", "none"):
        return NullReader()
    raise ValueError(
        "reader %r is not attached in v1 — only 'none' is available "
        "(see reader.py for the hook point a live model attaches to)" % (name,))
