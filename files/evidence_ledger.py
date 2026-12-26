"""Evidence row ledger for launch proof findings.

Purpose: one record per audit finding, so a finding can only read
closed when frozen generation evidence backs it. A synthetic ledger
validates shape only and closes zero rows. Landing this module
closes zero rows by itself.

Inputs are plain dictionaries. Outputs are lists of refusal strings;
an empty list means the ledger shape is valid, never that a finding
is proven. Failure behaviour is refusal by name, never a silent pass.
"""

# Wave sizes for the board-blocking subset, plus launch-only rows.
WAVE_SIZES = {1: 10, 2: 30, 3: 25}
BOARD_BLOCKING_TOTAL = 65
LAUNCH_ONLY_TOTAL = 68
FINDING_TOTAL = 133

# Evidence kinds that can never close a row on their own.
NON_CLOSING_KINDS = frozenset({"blank", "carried", "synthetic", "branch", "cheap_gate"})

REQUIRED_FIELDS = (
    "identity", "wave", "landed_head", "landed_tree", "live_surface",
    "artefact_path", "artefact_hash", "generation_identity",
    "proof_time_wat", "producer", "evaluator", "method", "expiry",
    "verdict", "evidence_kind",
)

VERDICTS = frozenset({"open", "closed", "waived"})


def _blank(value):
    """Return True when a field carries no usable value."""
    return value is None or (isinstance(value, str) and not value.strip())


def validate_row(row, frozen_generation=None):
    """Validate one evidence row.

    Inputs: a row dictionary and, when known, the frozen generation
    identity every board-related row must match.
    Output: refusal strings naming each defect. Empty means shape
    valid only. A closed verdict needs non-blank proof fields,
    closing evidence kind, and an evaluator different from producer.
    A waived verdict needs Peter exact words naming the identity.
    """
    refusals = []
    if not isinstance(row, dict):
        return ["row_not_a_record"]
    identity = row.get("identity") or "unknown"
    for field in REQUIRED_FIELDS:
        if _blank(row.get(field)):
            refusals.append(f"{identity}:blank_{field}")
    verdict = row.get("verdict")
    if verdict not in VERDICTS:
        refusals.append(f"{identity}:verdict_not_open_closed_or_waived")
    if row.get("wave") not in WAVE_SIZES and row.get("wave") != 0:
        refusals.append(f"{identity}:wave_not_0_1_2_or_3")
    if not _blank(row.get("producer")) and row.get("producer") == row.get("evaluator"):
        refusals.append(f"{identity}:producer_equals_evaluator")
    if "percentage" in row and (_blank(row.get("numerator")) or _blank(row.get("denominator"))):
        refusals.append(f"{identity}:percentage_without_counts")
    if frozen_generation and row.get("generation_identity") != frozen_generation:
        refusals.append(f"{identity}:generation_mismatch")
    if verdict == "closed" and row.get("evidence_kind") in NON_CLOSING_KINDS:
        refusals.append(f"{identity}:non_closing_evidence_kind_{row.get('evidence_kind')}")
    if verdict == "waived":
        words = row.get("waiver_exact_words") or ""
        if _blank(words) or str(identity) not in words:
            refusals.append(f"{identity}:waiver_without_exact_words_naming_identity")
        for field in ("waiver_reason", "waiver_compensating_control"):
            if _blank(row.get(field)):
                refusals.append(f"{identity}:blank_{field}")
    return refusals


def validate_ledger(rows, expected_identities, frozen_generation=None):
    """Validate a whole ledger against the expected finding list.

    Inputs: row dictionaries, the expected identities in order, and
    the frozen generation identity when known.
    Output: refusal strings. Duplicate, missing, or unexpected rows
    fail whole. Wave counts must sum to 65 board-blocking plus 68
    launch-only equals 133 when the full register is supplied.
    """
    refusals = []
    seen = []
    for row in rows:
        refusals.extend(validate_row(row, frozen_generation))
        seen.append(row.get("identity") if isinstance(row, dict) else None)
    for identity in expected_identities:
        if seen.count(identity) == 0:
            refusals.append(f"{identity}:missing_row")
        elif seen.count(identity) > 1:
            refusals.append(f"{identity}:duplicate_row")
    for identity in seen:
        if identity not in expected_identities:
            refusals.append(f"{identity}:unexpected_row")
    if len(expected_identities) == FINDING_TOTAL:
        for wave, size in WAVE_SIZES.items():
            count = sum(1 for row in rows if isinstance(row, dict) and row.get("wave") == wave)
            if count != size:
                refusals.append(f"wave{wave}:count_{count}_not_{size}")
        launch_only = sum(1 for row in rows if isinstance(row, dict) and row.get("wave") == 0)
        if launch_only != LAUNCH_ONLY_TOTAL:
            refusals.append(f"launch_only:count_{launch_only}_not_{LAUNCH_ONLY_TOTAL}")
    return refusals


def subset_open_count(rows):
    """Count board-blocking rows not closed or waived.

    Input: row dictionaries. Output: the open count. The proof spin
    bar is this count at zero with Peter confirmation of the 65.
    """
    return sum(
        1 for row in rows
        if isinstance(row, dict) and row.get("wave") in WAVE_SIZES
        and row.get("verdict") not in ("closed", "waived")
    )
