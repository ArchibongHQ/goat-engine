#!/usr/bin/env python3
"""H5 — Context-completeness assertion for the Karpathy Loop evaluator.

Decision H5 (approved by Peter 3 Dec 2026 ~13:41 WAT): assert context
completeness for the evaluator — FAIL LOUDLY on truncation and never
silently truncate; treat confident judgements from a partial view as
suspect. Source: Hermes 12-cycle experiment finding F3 — a `skill_md[:1500]`
cut hid earlier cycles' notes and the evaluator then wrote confident, wrong
analysis from a partial view.

This is a COMPLETENESS ASSERTION ONLY. It never changes scoring arithmetic,
the gate (n>=300), the metric (log-loss primary), or the provisional-keeps
rule. It runs BEFORE scoring: if the evaluator's input is incomplete, it
raises IncompleteInputError and no score is produced at all. A partial view
must never produce a confident verdict.

Design note (grounded in the real data): the snapshot carries 253 picks
(129 on 1 Dec, 124 on 2 Dec). The 1 Dec picks legitimately have no p_raw
(raw_prob null on the 1 Dec board), so they contribute 0 decisive rows by
design — that is NOT truncation and must not trip the check. The
decisive-coverage check therefore runs on the HELD-OUT subset only, where
every pick with a decisive outcome is expected to carry its model
probability and fair price. A held-out pick with outcome 1/0 but a missing
probability or price is a data-completeness failure, not a design feature.

Status: STAGED. This module is implemented and tested here, in
~/workspace/scratch/hermes-import-phase1-2026-12-03/. It is NOT yet wired
into evaluator.py. Integration is blocked on the AH landing's evaluator
re-pin (see H5_INTEGRATION.md): evaluator.py is currently v1.0.0 and the
AH landing will re-pin it to v1.0.1 (changing EVALUATOR_VERSION + docstring
and adding the evidence module as a 12th component). Wire this module into
evaluator.py v1.0.1 AFTER that re-pin lands, then re-pin the evaluator for
the H5 change itself (a code change to the harness requires a re-pin — a
separate verification step).
"""


class IncompleteInputError(Exception):
    """The evaluator's input is incomplete or truncated.

    Raised instead of producing a score. The message names what is missing
    and what was expected, so the failure is diagnosable, not silent.
    """


def assert_snapshot_complete(picks, manifest, source):
    """The loaded pick list must match the manifest that shipped with it.

    picks: the loaded list. manifest: the dict that accompanied the source
    (for the snapshot, the top-level JSON object carrying n_picks).
    source: a human-readable source label for the error message.
    Raises IncompleteInputError on any mismatch. Returns the verified count.
    """
    if picks is None:
        raise IncompleteInputError(
            f"{source}: picks is None — no input loaded at all")
    expected = manifest.get("n_picks") if isinstance(manifest, dict) else None
    if expected is None:
        raise IncompleteInputError(
            f"{source}: manifest carries no n_picks — cannot verify "
            f"completeness; refusing to score an unverifiable input")
    if len(picks) == 0:
        raise IncompleteInputError(
            f"{source}: 0 picks loaded, manifest expects {expected} — "
            f"input is empty")
    if len(picks) != expected:
        raise IncompleteInputError(
            f"{source}: loaded {len(picks)} picks, manifest expects "
            f"{expected} — input is truncated or partial "
            f"({expected - len(picks)} missing)")
    return len(picks)


def assert_heldout_date(picks, expected_heldout_date):
    """The most recent date in the input must be the expected held-out day.

    If the most recent scored day is missing from the input, heldout_split
    would silently promote an earlier day to held-out and the window would
    optimise toward the wrong target. Raises IncompleteInputError on any
    mismatch. Returns the observed most-recent date.
    """
    dates = sorted({p.get("date") for p in picks if p.get("date")})
    if not dates:
        raise IncompleteInputError(
            "held-out date: no pick carries a date — cannot determine "
            "the held-out day")
    observed = dates[-1]
    if observed != expected_heldout_date:
        raise IncompleteInputError(
            f"held-out date: most recent date in input is {observed}, "
            f"expected {expected_heldout_date} — the held-out day is "
            f"missing or the input is stale")
    return observed


def assert_heldout_decisive(held_picks, expected_decisive_n):
    """The held-out subset must be fully scoreable and match the baseline.

    held_picks: the picks for the held-out day only (after heldout_split).
    expected_decisive_n: the decisive count the pinned baseline records
    for that day (2 Dec: 96). Raises IncompleteInputError when:
      - the held-out list is empty;
      - any pick with a decisive outcome (1/0) is missing its model
        probability or its fair price (data missing, not design);
      - the decisive count does not equal expected_decisive_n (the
        held-out day is incomplete).
    Returns the decisive count on success.
    """
    if not held_picks:
        raise IncompleteInputError(
            "held-out decisive: held-out list is empty — nothing to score")
    missing = [
        p.get("eventId") for p in held_picks
        if p.get("outcome") in (1, 0)
        and (p.get("p_raw") is None or p.get("fair") is None)
    ]
    if missing:
        raise IncompleteInputError(
            f"held-out decisive: {len(missing)} held-out pick(s) with a "
            f"decisive outcome are missing a model probability or fair "
            f"price (e.g. {missing[:3]}) — the held-out data is "
            f"incomplete; refusing to score a partial view")
    decisive_n = sum(
        1 for p in held_picks
        if p.get("outcome") in (1, 0)
        and p.get("p_raw") is not None and p.get("fair") is not None
    )
    if decisive_n == 0:
        raise IncompleteInputError(
            f"held-out decisive: 0 of {len(held_picks)} held-out picks "
            f"are decisive — the evaluator would score nothing")
    if decisive_n != expected_decisive_n:
        raise IncompleteInputError(
            f"held-out decisive: {decisive_n} decisive held-out picks, "
            f"baseline expects {expected_decisive_n} — the held-out day "
            f"is incomplete ({expected_decisive_n - decisive_n} missing)")
    return decisive_n


def assert_evaluator_input_complete(picks, source, expected):
    """Run the full-list completeness checks on the evaluator's input.

    picks: the loaded pick list. source: human-readable source label.
    expected: dict with keys:
      - "n_picks": the manifest's expected pick count (required)
      - "heldout_date": the expected most-recent scored day (required)
    Raises IncompleteInputError on the first failure. Returns a dict of
    the verified facts on success. The held-out decisive check is separate
    (assert_heldout_decisive) because it runs on the held-out split, after
    heldout_split — call it on the held-out list with the baseline's
    expected decisive count.
    """
    if "n_picks" not in expected:
        raise IncompleteInputError(
            "assert_evaluator_input_complete: expected['n_picks'] is "
            "required — refusing to score without an expected count")
    if "heldout_date" not in expected:
        raise IncompleteInputError(
            "assert_evaluator_input_complete: expected['heldout_date'] is "
            "required — refusing to score without an expected held-out day")
    manifest = {"n_picks": expected["n_picks"]}
    n = assert_snapshot_complete(picks, manifest, source)
    observed_date = assert_heldout_date(picks, expected["heldout_date"])
    return {"n_picks": n, "heldout_date": observed_date, "source": source}
