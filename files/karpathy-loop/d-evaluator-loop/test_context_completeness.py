#!/usr/bin/env python3
"""H5 verification test — context_completeness fails LOUDLY on truncation.

Run: python3 test_context_completeness.py
Exit 0 = all checks behave as specified. Any failure prints the case and
exits non-zero.

The PASS case uses the REAL snapshot (read-only) from the Karpathy staging
dir: scored_picks_snapshot.json, 253 picks (129 on 1 Dec, 124 on 2 Dec),
held-out 2 Dec with 96 decisive picks (the pinned baseline). The FAIL cases
are synthetic truncations of that same real input, so the test proves the
assertion catches exactly the failure modes it is built for.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from context_completeness import (
    IncompleteInputError,
    assert_evaluator_input_complete,
    assert_heldout_decisive,
)

SNAPSHOT = os.path.expanduser(
    "~/workspace/scratch/karpathy-loop-phase1-2026-12-03/"
    "d-evaluator-loop/scored_picks_snapshot.json"
)

PASS = 0
FAIL = 0


def check(name, fn, expect_raise):
    """Run fn(); pass if it raises IncompleteInputError iff expect_raise."""
    global PASS, FAIL
    try:
        result = fn()
    except IncompleteInputError as e:
        if expect_raise:
            print(f"PASS  {name}: raised IncompleteInputError as required")
            print(f"      message: {e}")
            PASS += 1
        else:
            print(f"FAIL  {name}: raised unexpectedly: {e}")
            FAIL += 1
        return
    except Exception as e:  # noqa: BLE001 — any other exception is a failure
        print(f"FAIL  {name}: wrong exception {type(e).__name__}: {e}")
        FAIL += 1
        return
    if expect_raise:
        print(f"FAIL  {name}: did NOT raise (returned {result}) — "
              f"silent truncation NOT caught")
        FAIL += 1
    else:
        print(f"PASS  {name}: passed as required (returned {result})")
        PASS += 1


def main():
    with open(SNAPSHOT) as f:
        snap = json.load(f)
    picks = snap["picks"]
    manifest_n = snap["n_picks"]
    held = [p for p in picks if p["date"] == "2026-12-02"]
    assert manifest_n == len(picks) == 253, (manifest_n, len(picks))
    assert len(held) == 124, len(held)

    # --- PASS cases (complete, real input) ---
    check("complete snapshot (253 picks, held-out 2026-12-02)",
          lambda: assert_evaluator_input_complete(
              picks, "snapshot", {"n_picks": 253,
                                  "heldout_date": "2026-12-02"}),
          expect_raise=False)
    check("held-out decisive (124 held, 96 decisive = baseline)",
          lambda: assert_heldout_decisive(held, 96),
          expect_raise=False)

    # --- FAIL case 1: truncated snapshot (only 100 of 253 picks) ---
    check("truncated snapshot (100 of 253 picks)",
          lambda: assert_evaluator_input_complete(
              picks[:100], "snapshot",
              {"n_picks": 253, "heldout_date": "2026-12-02"}),
          expect_raise=True)

    # --- FAIL case 2: empty input ---
    check("empty input (0 picks)",
          lambda: assert_evaluator_input_complete(
              [], "snapshot",
              {"n_picks": 253, "heldout_date": "2026-12-02"}),
          expect_raise=True)

    # --- FAIL case 3: manifest carries no expected count ---
    check("manifest without n_picks (unverifiable input)",
          lambda: assert_evaluator_input_complete(
              picks, "snapshot", {"heldout_date": "2026-12-02"}),
          expect_raise=True)

    # --- FAIL case 4: wrong / stale held-out date ---
    check("stale held-out date (expects 2026-12-03, has 2026-12-02)",
          lambda: assert_evaluator_input_complete(
              picks, "snapshot",
              {"n_picks": 253, "heldout_date": "2026-12-03"}),
          expect_raise=True)

    # --- FAIL case 5: held-out day missing entirely ---
    only_dec1 = [p for p in picks if p["date"] == "2026-12-01"]
    check("held-out day missing (only 1 Dec present)",
          lambda: assert_evaluator_input_complete(
              only_dec1, "snapshot",
              {"n_picks": 129, "heldout_date": "2026-12-02"}),
          expect_raise=True)

    # --- FAIL case 6: held-out decisive count short (first 114 of 124 held) ---
    check("held-out decisive short (fewer than 96 expected)",
          lambda: assert_heldout_decisive(held[:114], 96),
          expect_raise=True)

    # --- FAIL case 7: held-out pick with a decisive outcome but no p_raw ---
    corrupted = [dict(p) for p in held]
    for p in corrupted:
        if p.get("outcome") in (1, 0):
            p["p_raw"] = None
            break
    check("held-out decisive pick missing p_raw (silent exclusion)",
          lambda: assert_heldout_decisive(corrupted, 96),
          expect_raise=True)

    # --- FAIL case 8: empty held-out list ---
    check("empty held-out list",
          lambda: assert_heldout_decisive([], 96),
          expect_raise=True)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
