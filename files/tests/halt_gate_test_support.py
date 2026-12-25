"""Test-only evaluator for alternate halt records.

This module lives under tests and is not in the synced gate
manifest, so production run folders never carry it. Production
uses halt_gate.require_allowed and the literal wrappers only.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_gate as _h

EXPECTED_HEAD = "2337c32b" + "0" * 32
EXPECTED_GENERATION = "2026-12-26-main-held-proof"


def evaluate(action, record, now, expected=None):
    if expected is None:
        expected = {"head": EXPECTED_HEAD,
                    "generation": EXPECTED_GENERATION}
    return _h._evaluate(action, record, now, expected)
