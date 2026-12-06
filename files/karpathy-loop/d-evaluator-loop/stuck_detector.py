#!/usr/bin/env python3
"""Stuck-component detector for the Karpathy Loop targeted research trigger.

Live: ~/workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/d-evaluator-loop/ (landed 4 Dec 2026; staging copy at ~/workspace/scratch/loop-research-trigger-2026-12-04/)
Part of the targeted research trigger build (Peter, 4 Dec 2026): research
fires ONLY where the Loop is stuck on a METHOD question, never where it is
stuck on thin data.

What "stuck" means here (precise, testable — see DESIGN.md §1)
--------------------------------------------------------------
A family (a transform family from transforms.py) is STUCK when any of
three conditions holds on the real experiment log:

  T1 — Direction refuted: the family's most recent experiment on the
       LARGEST-n held-out set made log-loss WORSE (delta_logloss > 0).
       The direction is wrong on fresh data, not merely unproven.
  T2 — Exhausted without signal: the family has >= 3 DISTINCT attempts
       (distinct = different (spec, snapshot) pair; a re-run of the same
       spec on the same snapshot is a reproduction, not a new attempt),
       ALL discarded, AND the best delta among them is > -0.005 (even the
       best attempt improved log-loss by less than 0.005 — negligible).
  T3 — Hypothesis refuted as stated: the family's governing hypothesis is
       recorded as refuted in refutations.json (id + reason + evidence).
       (E.g. H7-P03 banded softening: refuted in Window 1 — overconfidence
       is spread across odds bands, not concentrated under 1.30.)

Gate condition
--------------
A trigger fires only when the gate is met (n >= 300 on the current
held-out set) OR the component is blocked on a METHOD question. T1/T2/T3
are method questions BY CONSTRUCTION (a wrong direction, no signal after
repeated tries, a refuted diagnosis), so a firing trigger satisfies the
gate condition by definition. The thin-data case — every discard a
noise-improvement at n < 300 — does NOT fire: that is what H6's
"hold for re-test at n>=300" rule already covers, and more ideas cannot
fix a thin archive.

What this module NEVER does (H4 separation lock, program.md §1.5.1)
---------------------------------------------------------------------
Pure stdlib. No import of the evaluator, the checker, the DB, or any
scoring function. It reads the experiment log (JSONL) and a refutations
file, and returns trigger dicts. It never scores, keeps, or discards.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# N for T2 (exhausted without signal). 3 is the smallest count that
# separates a pattern from a fluke (1 = a single data point, 2 = a
# coincidence, 3 = a pattern), and it is earlier than H10's window-stop
# at 5 repeats — the research step is meant to intervene BEFORE the
# window wastes its budget on a 4th and 5th blind re-dose.
EXHAUSTION_N = 3

# T2 effect floor: the best delta among the family's attempts must be
# better (more negative) than this to count as a real signal. An
# improvement smaller than 0.005 log-loss is negligible at the n the
# Loop works at (the bootstrap SE at n=183 is ~0.01-0.02).
NEGLIGIBLE_DELTA = -0.005

GATE_MIN_N = 300

# Statuses run_experiment.py can write (decide() + run_one). Anything else
# in the log is not a known outcome — load_experiment_log warns loudly on
# it (review fix 6 Dec 2026). Keep this in sync with run_experiment.py.
KNOWN_STATUSES = {
    "KEEP", "KEEP — PROVISIONAL",
    "DISCARD", "DISCARD — noise", "DISCARD — checker dispute",
    "HELD — unexplained",
    "VIOLATION — DISCARDED",
    "CRASH", "CRASH — budget exceeded",
}

# Families (transform families from transforms.py). A family is the unit
# the trigger reasons about, because a transform is the unit the Loop
# can change.
FAMILIES = (
    "temperature",
    "band_temperature",
    "temp_shrink",
    "shrink_to_fair",
    "band_shift",
    "corner_shift",
)

# Log entries that are machinery / controls, not real experiments.
# They carry no evidence about a family and must never count toward a
# trigger. (P2-000 is a machinery check for temperature, not a
# temperature experiment.)
CONTROL_MARKERS = (
    "machinery check",
    "deliberately bad",
    "jitter",
    "noise control",
    "violation test",
    "crash test",
    "budget test",
)


def is_control(entry: dict) -> bool:
    """True if the entry is a machinery/control test, not a real experiment."""
    change = (entry.get("change") or "").lower()
    status = (entry.get("status") or "").lower()
    if any(m in change for m in CONTROL_MARKERS):
        return True
    if "violation" in status or "crash" in status:
        return True
    return False


def classify_transform(change: str) -> str:
    """Map an experiment's change text to a transform family.

    Order matters: the combined transform (temp_shrink) and the banded
    temperature (band_temperature) both contain the word "temperature",
    so they are checked BEFORE the pure temperature family. A substring
    match on "temperature" alone would conflate them — the combined
    change is a different mechanism from a pure soften.
    """
    text = (change or "").lower()
    if "combined" in text or "temp_shrink" in text or "temp + shrink" in text:
        return "temp_shrink"
    if "band" in text and "temperature" in text:
        return "band_temperature"
    if "temperature" in text or re.search(r"\bt\s*=\s*[\d.]+", text):
        return "temperature"
    if "shrink" in text:
        return "shrink_to_fair"
    if "band shift" in text:
        return "band_shift"
    if "corner" in text:
        return "corner_shift"
    return "other"


def spec_key(entry: dict) -> str:
    """A normalised spec signature for one experiment, for de-duplication.

    Two entries are the SAME attempt (a reproduction) when they share a
    spec key AND the same held-out snapshot (n_decisive). A different
    dose, or the same dose on a larger snapshot, is a distinct attempt.
    The key is built from the change text: the transform family plus the
    dose parameters named in it (T value, alpha, band, delta).
    """
    change = entry.get("change") or ""
    fam = classify_transform(change)
    params = []
    for m in re.finditer(r"\bT\s*=\s*([\d.]+)", change):
        params.append(f"T={m.group(1)}")
    for m in re.finditer(r"alpha\s*=\s*([\d.]+)", change):
        params.append(f"alpha={m.group(1)}")
    for m in re.finditer(r"under-([\d.]+)", change):
        params.append(f"band<{m.group(1)}")
    for m in re.finditer(r"delta\s*([+-]?[\d.]+)", change):
        params.append(f"delta={m.group(1)}")
    return f"{fam}|{','.join(sorted(set(params)))}"


def distinct_attempts(entries: list[dict], family: str) -> list[dict]:
    """The family's distinct (spec, snapshot) attempts, newest first.

    Deduplicates reproductions: same spec key on the same n_decisive
    counts once (the first occurrence). Returns the representative entry
    per distinct attempt, sorted by n_decisive descending, then by log
    order descending.
    """
    seen: dict[tuple[str, int | None], dict] = {}
    order: list[tuple[str, int | None]] = []
    for entry in entries:
        if is_control(entry):
            continue
        if classify_transform(entry.get("change", "")) != family:
            continue
        key = (spec_key(entry), entry.get("n_decisive"))
        if key not in seen:
            seen[key] = entry
            order.append(key)
    attempts = [seen[k] for k in order]
    attempts.sort(
        key=lambda e: (
            e.get("n_decisive") if isinstance(e.get("n_decisive"), int) else -1,
        ),
        reverse=True,
    )
    return attempts


def load_experiment_log(path: str | Path) -> list[dict]:
    """Load an experiment log (JSONL). No truncation, no silent skips."""
    entries: list[dict] = []
    with open(path, encoding="utf-8") as fh:
        for i, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path} line {i}: invalid JSON: {exc}") from exc
            # Review fix (6 Dec 2026, red-team INFORMATIONAL): the log was
            # trusted input with no shape validation — a well-formed but
            # bogus entry (inflated n_decisive, fabricated KEEP) was silently
            # trusted. Structurally unusable entries still fail loudly (the
            # detector cannot use them); unknown values warn loudly and the
            # entry is kept (detection reads status/n_decisive defensively).
            if not isinstance(entry, dict) or "id" not in entry or "status" not in entry:
                raise ValueError(f"{path} line {i}: entry lacks id/status")
            if entry["status"] not in KNOWN_STATUSES:
                print(f"warning: {path} line {i}: unknown status "
                      f"{entry['status']!r} (entry {entry.get('id')})",
                      file=sys.stderr)
            n = entry.get("n_decisive")
            if n is not None and not isinstance(n, int):
                print(f"warning: {path} line {i}: n_decisive {n!r} is not "
                      f"an integer (entry {entry.get('id')})",
                      file=sys.stderr)
            entries.append(entry)
    return entries


def load_refutations(path: str | Path | None) -> dict:
    """Load refutations.json: {family: {hypothesis_id, reason, evidence}}.

    A missing file means no refutation is recorded (empty dict), never
    an error — refutations are recorded by the review fork / weekly
    review, and their absence is the normal case.
    """
    if path is None:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: refutations file must be a JSON object")
    return data


def _largest_n_attempt(attempts: list[dict]) -> dict | None:
    """The attempt on the largest-n held-out set (ties: the most recent)."""
    if not attempts:
        return None
    return max(
        attempts,
        key=lambda e: (
            e.get("n_decisive") if isinstance(e.get("n_decisive"), int) else -1,
        ),
    )


def detect_stuck_components(
    entries: list[dict],
    refutations: dict | None = None,
    n_current: int | None = None,
) -> list[dict]:
    """Detect stuck components in the experiment log.

    Returns a list of trigger dicts, one per stuck family, each with:
      family, condition (T1/T2/T3), evidence (numbers + parent ids),
      parent_experiment_ids, n_current, gate_met, method_blocked.
    A family fires only when a T-condition holds AND (gate_met OR
    method_blocked). T1/T2/T3 are method-blocked by construction, so a
    firing trigger always satisfies the gate condition — the fields are
    recorded for auditability, not as a second filter.
    """
    refutations = refutations or {}
    if n_current is None:
        ns = [e.get("n_decisive") for e in entries
              if isinstance(e.get("n_decisive"), int)]
        n_current = max(ns) if ns else 0
    gate_met = n_current >= GATE_MIN_N

    triggers: list[dict] = []
    for family in FAMILIES:
        attempts = distinct_attempts(entries, family)
        if not attempts:
            continue
        parents = [e.get("id") for e in attempts if e.get("id")]
        largest = _largest_n_attempt(attempts)
        largest_delta = largest.get("delta_logloss") if largest else None

        condition = None
        evidence: dict = {
            "distinct_attempts": len(attempts),
            "n_current": n_current,
            "largest_n_delta": largest_delta,
            "largest_n_id": largest.get("id") if largest else None,
        }

        # T1 — direction refuted: worst on the largest-n set.
        if isinstance(largest_delta, (int, float)) and largest_delta > 0:
            condition = "T1_direction_refuted"
            evidence["reason"] = (
                f"{largest.get('id')} worsened log-loss by "
                f"{largest_delta:+.6f} on the largest held-out set "
                f"(n={largest.get('n_decisive')}); the direction is wrong "
                f"on fresh data, not merely unproven."
            )
        # T3 — hypothesis refuted as stated (recorded by review/weekly).
        elif family in refutations:
            ref = refutations[family]
            condition = "T3_hypothesis_refuted"
            evidence["hypothesis_id"] = ref.get("hypothesis_id")
            evidence["reason"] = ref.get("reason", "")
            evidence["refutation_evidence"] = ref.get("evidence", "")
        # T2 — exhausted without signal: >=3 distinct attempts, all
        # discarded, best effect negligible.
        elif len(attempts) >= EXHAUSTION_N:
            deltas = [e.get("delta_logloss") for e in attempts
                      if isinstance(e.get("delta_logloss"), (int, float))]
            statuses = [str(e.get("status", "")).lower() for e in attempts]
            all_discarded = all("discard" in s for s in statuses)
            best = min(deltas) if deltas else None
            if all_discarded and best is not None and best > NEGLIGIBLE_DELTA:
                condition = "T2_exhausted_without_signal"
                evidence["best_delta"] = best
                evidence["reason"] = (
                    f"{len(attempts)} distinct attempts, all discarded, "
                    f"best delta {best:+.6f} (above the negligible floor "
                    f"{NEGLIGIBLE_DELTA}): the family has been tried "
                    f"repeatedly with no meaningful effect."
                )

        if condition is None:
            continue
        triggers.append({
            "family": family,
            "condition": condition,
            "evidence": evidence,
            "parent_experiment_ids": parents,
            "n_current": n_current,
            "gate_met": gate_met,
            # T1/T2/T3 are method questions by construction (a wrong
            # direction, no signal after repeated tries, a refuted
            # diagnosis) — so method_blocked is True for every firing
            # trigger, and the gate condition (gate_met OR
            # method_blocked) is satisfied by definition. Recorded
            # explicitly so the trigger record is auditable.
            "method_blocked": True,
            "gate_condition": "gate_met_or_method_blocked",
        })
    return triggers
