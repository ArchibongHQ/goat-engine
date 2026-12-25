"""Matrix held evidence binder version 3 validator, lane 714.

Coordinator proof tool. It judges one binder, schema
matrix-held-evidence-binder-3, from bytes and named artefact roots.
It derives every row status and disposition, recomputes every hash,
and trusts no recorded claim, summary, or candidate review. A ruling
never moves status. Hard rows D03, D05, D10, and D13 must derive
proven with remainder and ruling null, or present_rulings is false
and no ruling is presented. Decision ready is not a lift, not a
booking permission, and not a board claim. Codes stay zero here:
the verdict never prints a booking code, a credential, or ruling
text beyond what the binder already holds, and failure observed
values carry identifiers and counts only, never artefact values.

Outside the gate manifest. No pipeline, booker, watcher, census,
release gate, or delivery path calls this module. The pure core
reads artefact files only inside the two named roots, reads no
clock, environment, network, or subprocess, and writes nothing.
Only the command line wrapper reads named paths and prints the
verdict. Bytes cannot prove Peter spoke ruling words, that a
reviewer attestation tells the truth about prose scope, or that a
producer artefact tells the truth about the outside world. Those
limits ride every verdict through the failure rules themselves.
"""

import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime
from decimal import Decimal
from pathlib import Path

BINDER_SCHEMA = "matrix-held-evidence-binder-3"
VERDICT_SCHEMA = "matrix-binder-validator-3"
CANONICALISATION = "canonical-json-1"
EXTRACTOR_REGISTRY_VERSION = "matrix-binder-extractor-registry-1"
FROZEN_GENERATION = "2026-12-25-main-134957-470e9ec4"
FROZEN_HEAD_PREFIX = "eff8b67b"
HARD_ROWS = ("D03", "D05", "D10", "D13")
ROW_IDS = tuple("D%02d" % n for n in range(1, 21))
ARTEFACT_ROOTS = ("run_folder", "repository")
CLEAR_PATH = {
    "D01": "split", "D02": "split", "D03": "held", "D04": "split",
    "D05": "held", "D06": "split", "D07": "live", "D08": "held",
    "D09": "controls", "D10": "held", "D11": "live", "D12": "controls",
    "D13": "held", "D14": "controls", "D15": "live", "D16": "split",
    "D17": "proven_narrow", "D18": "live", "D19": "proven_narrow",
    "D20": "split",
}
NARROW_ROWS = ("D06", "D08", "D17", "D19")
TRACEABILITY_KINDS = ("candidate", "review", "narrowing", "summary")
# Source kind eligibility settlement, lane 734. The written rule
# in lane 520, 525, and 543 is matching kind only: held passes in
# a held binder, live and recheck pass only in the matching kind.
# That rule contradicts the binder itself, where the D06 twelve
# mix held, live, and recheck kinds and must pass in one binder,
# hard rows carry held evidence into the live decision binder,
# and D17 and D19 narrow recheck items derive rechecked beside
# the live board. The failing-closed narrowing of the broad lane
# 714 table is therefore: matching kind passes; the D06 fixed
# set kinds pass in every binder kind; held evidence passes in a
# live binder, and in a recheck binder only for hard rows;
# recheck evidence passes in a live binder only for D17 and D19;
# live evidence passes only in a live binder outside the D06
# fixed set. Consequence named: recheck evidence in a held
# binder outside D06 never derives a recheck claim before any
# recheck freeze, the lane 726 D17 shape. Schema text must adopt
# this table or narrow it further before S3 wiring.
def _kind_eligible(row_id, evidence_id, kind, binder_kind):
    fixed = {eid: fixed_kind
             for eid, fixed_kind, _for in D06_REQUIRED}
    if row_id == "D06" and fixed.get(evidence_id) == kind:
        return True
    if kind == binder_kind:
        return True
    if kind == "held" and binder_kind == "live":
        return True
    if kind == "held" and binder_kind == "recheck" \
            and row_id in HARD_ROWS:
        return True
    if kind == "recheck" and binder_kind == "live" \
            and row_id in ("D17", "D19"):
        return True
    return False
D06_REQUIRED = [
    ("D06-E01", "recheck", "status_move"),
    ("D06-E02", "held", "status_move"),
    ("D06-E03", "held", "status_move"),
    ("D06-E04", "live", "status_move"),
    ("D06-E05", "live", "proven_narrow"),
    ("D06-E06", "live", "proven_narrow"),
    ("D06-E07", "live", "proven_narrow"),
    ("D06-E08", "recheck", "proven_narrow"),
    ("D06-E09", "recheck", "proven_narrow"),
    ("D06-E10", "live", "status_move"),
    ("D06-E11", "live", "proven_narrow"),
    ("D06-E12", "recheck", "status_move"),
]
D06_CORE = ("D06-E01", "D06-E02", "D06-E03", "D06-E04",
            "D06-E10", "D06-E12")
D06_CLASSES = ("conflicting_evidence", "disagreement", "low_margin",
               "no_bet_against_pick", "agreement_audit_sample")
AUDIT_DOWNSIDE = (
    "Audit sample invocation is proven by mechanism and synthetic "
    "boundary only, not by a live model decision, so a defect that "
    "only fires on audit-due rows would first show on a live board."
)
AUDIT_LINE_DENOMINATOR_ZERO = (
    "Audit not covered live. Strong agreements 0, audit due 0, "
    "audit denominator 0, audit rate not applicable. Synthetic and "
    "held seed proof are mechanism evidence only."
)
AUDIT_LINE_PREFIXES = (
    "Audit not covered live.",
    "Audit covered live.",
    "Audit present and uncovered.",
)
B3_NOTE = (
    "B3 split: Kimi purchase and live Kimi proof gate launch only. "
    "They do not gate halt lift, tomorrow readiness, or the D06 "
    "Gemini testing route proof. Token Pass purchase pauses at the "
    "exact checkout total and Peter payment approval. Gemini "
    "testing success is not Kimi proof, accuracy proof, quota "
    "proof, launch proof, halt lift, or tomorrow go proof. Claude "
    "and Vercel routes stay dark and named not enabled, with costs "
    "unknown. Intended Kimi stamps are launch intent only."
)

CODE_REGISTRY = {
    "invalid_json": "Binder bytes are strict UTF-8 JSON with no byte order mark and no trailing data.",
    "duplicate_json_key": "No object repeats a key.",
    "non_finite_number": "Every number is finite; NaN and Infinity refuse.",
    "schema_version_unsupported_for_decision": "Only binder schema version 3 decides; older versions refuse before any row is judged.",
    "missing_field": "Every exact field is present; a missing field is a fault, never neutral.",
    "unknown_field": "No field outside the exact schema appears at any level.",
    "field_type_invalid": "Field type, null rule, format, uniqueness, and timestamp offset match the schema table.",
    "enum_value_invalid": "Enum values match the exact snake case list.",
    "board_date_mismatch": "Binder board date equals the expected board date.",
    "row_duplicate": "Rows D01 to D20 appear once each.",
    "row_missing": "Rows D01 to D20 all appear.",
    "row_unknown": "No row outside D01 to D20 appears.",
    "row_order_invalid": "Rows appear in D01 to D20 order.",
    "maker_equals_reviewer": "Maker and reviewer roles differ wherever a pass moves status.",
    "origin_mismatch": "Origin commit from fresh readback equals the merged commit.",
    "supersede_chain_mismatch": "Superseded binder bytes are supplied exactly when named and hash to the named value.",
    "inventory_entry_conflict": "One root and path carries one hash and one byte count everywhere it is named.",
    "inventory_hash_mismatch": "Artefact inventory hash recomputes from the canonical sorted entries.",
    "binder_hash_mismatch": "Binder hash recomputes over canonical JSON with the hash field removed.",
    "row_record_hash_mismatch": "Row record hash recomputes over canonical JSON with the hash field removed.",
    "binder_artefact_missing": "Named artefact exists as a regular file inside its named root.",
    "artefact_root_escape": "Artefact path is relative and its real path stays inside the named root.",
    "artefact_root_mismatch": "Artefact resolves in the root the item names, not the other root.",
    "artefact_hash_mismatch": "Artefact hash and byte count recompute from raw bytes.",
    "extractor_unsupported": "Non-JSON fields name a registered extractor; unknown extractors never pass.",
    "field_value_mismatch": "Extracted field equals observed and expected values exactly, and recorded result agrees.",
    "value_and_hash_both_present": "Exactly one of value and value hash is non-null.",
    "value_and_hash_both_missing": "Exactly one of value and value hash is non-null; true null uses the hash form.",
    "generation_mismatch": "Passing evidence binds the envelope generation.",
    "head_mismatch": "Passing evidence binds the envelope merged commit in full.",
    "frozen_evidence_offered_as_tomorrow_proof": "Frozen 25 December generation and head are status-before source only, never tomorrow proof.",
    "capture_after_freeze": "Evidence capture time is not after the freeze time.",
    "traceability_offered_as_proof": "Candidate, review, narrowing, and summary items never pass.",
    "traceability_marked_required": "Traceability items carry required false.",
    "attestation_on_traceability": "Traceability items carry reviewer attested false.",
    "required_not_judged": "Required evidence records pass or fail, never not judged.",
    "attestation_missing": "Required mechanical pass needs reviewer attestation before status moves.",
    "contradictory_evidence_fail": "An optional pass-eligible failure beside passing required items blocks the move and is named.",
    "status_moved_without_evidence": "Recorded status after equals the derived status; a ruling never moves status.",
    "disposition_mismatch": "Recorded disposition, display mark, and remainder naming equal the derived values.",
    "counts_mismatch": "Recorded status and disposition counts equal the derived counts across twenty rows.",
    "live_pending_not_allowed": "Live proof pending after lift is D18 only; D06 pending derives blocking.",
    "ruling_on_hard_row": "Hard rows D03, D05, D10, and D13 carry no ruling object.",
    "ruling_on_d18": "D18 carries no ruling object; receipts cannot be ruled into existence.",
    "ruling_object_invalid": "Ruling names its own row, Peter Archibong as decider, the row, board date, and expiry in its exact text, and is not redundant.",
    "ruling_text_absent_from_record": "Ruling exact text appears in the decision record bytes character for character.",
    "ruling_text_hash_mismatch": "Ruling exact text hash recomputes from raw UTF-8 bytes with nothing added.",
    "record_file_hash_mismatch": "Decision record whole file hash recomputes from supplied bytes.",
    "readback_not_verified": "Readback verified is true only after character exact comparison and hash recomputation.",
    "expiry_incomplete": "Both expiry parts are present, outside the one D06 audit exception.",
    "ruling_scope_too_wide": "Ruling scope names the named board only or narrower recorded words.",
    "ruling_assent_missing": "Recorded words carry one exact affirmative assent sentence naming decider, verb, row, board date, scope, expiry, and any surface identifier; quoted or discussion scope is not assent.",
    "ruling_assent_negated": "No sentence naming the scope, row, or board date negates or refuses the ruling beside or instead of assent.",
    "ruling_assent_conflicting": "Assent sentences agree on verb, row, board date, scope, expiry, and identifier; assent for another row, date, scope, expiry, or generation refuses.",
    "d04_adoption_missing": "D04 ruling carries the adopted narrowing record beside the adoption sentence.",
    "d04_adopted_narrowing_unlinked": "Adopted narrowing hash is a member of related narrowing hashes and its text is in the record.",
    "d04_print_proof_missing": "D04 adoption beside passing print reflection required evidence in the same binder.",
    "d14_pre_ruling_freeze_missing": "D14 ruling binds a readable pre-ruling freeze supplied as prior binder bytes.",
    "d14_freeze_chain_mismatch": "Pre-ruling freeze binder hash equals the superseded binder hash and its D14 row hash recomputes.",
    "d14_ruling_self_reference": "D14 exact text names the pre-ruling row hash, never the containing row hash.",
    "d14_remainder_changed": "D14 remainder is character identical to the pre-ruling freeze remainder.",
    "d06_uncovered_non_audit_ruled": "Option C rules audit absence only; a wider gap names the standard set aside, every class, and downside per class.",
    "d06_ruling_scope_unattested": "A different reviewer role attests ruling scope inside the bound window against the exact structured fields and text hash.",
    "d06_required_evidence_missing": "D06 required evidence D06-E01 to D06-E12 is present, E11 included.",
    "d06_proven_narrow_without_audit_live": "Proven narrow needs D06-E11 audit live coverage passing; audit absence is ruled or unproven, never proven narrow.",
    "d06_expiry_event_missing": "D06 audit ruling expiry event is exactly first_generation_with_audit_due_row.",
    "d06_ruling_presented_under_failed_hard_gate": "A D06 ruling recorded in a freeze whose hard gate failed is never presented.",
    "d06_overall_words_mismatch": "Overall words rebuild from the exact template for the derived mark, audit line included.",
    "d06_b3_note_missing": "Overall words carry the full B3 split note in every D06 mark.",
    "d06_seed_manipulation": "Audit sample rate, bucket, identifier spelling, exact-leg identity, and chance gap are never loosened to manufacture an audit row.",
}

# Mutation registries. Generic: lane 525 cases 1 to 50, lane 543
# cases 51 and 52, plus the clean control. D06: sixteen sub-cases
# plus clean control C0. Totals print from these lists: 70 entries,
# 65 refusals, 3 no-move assertions, 2 clean controls.
_GENERIC_CODES = [
    "row_duplicate", "row_missing", "row_order_invalid",
    "unknown_field", "duplicate_json_key", "non_finite_number",
    "counts_mismatch", "status_moved_without_evidence",
    "disposition_mismatch", "traceability_offered_as_proof",
    "traceability_offered_as_proof", "ruling_object_invalid",
    "artefact_hash_mismatch", "field_value_mismatch",
    "generation_mismatch", "head_mismatch",
    "frozen_evidence_offered_as_tomorrow_proof",
    "artefact_root_escape", "maker_equals_reviewer",
    "capture_after_freeze", "ruling_on_hard_row", "ruling_on_d18",
    "d04_adoption_missing", "d04_print_proof_missing",
    "d14_ruling_self_reference", "d14_remainder_changed",
    "ruling_text_hash_mismatch", "record_file_hash_mismatch",
    "readback_not_verified", "expiry_incomplete",
    "ruling_scope_too_wide", "live_pending_not_allowed",
    "counts_mismatch", "schema_version_unsupported_for_decision",
    "missing_field", "traceability_marked_required",
    "required_not_judged", "contradictory_evidence_fail",
    "value_and_hash_both_present", "value_and_hash_both_missing",
    "value_and_hash_both_present", "enum_value_invalid",
    "artefact_root_mismatch", "extractor_unsupported",
    "attestation_on_traceability", "attestation_missing",
    "d14_pre_ruling_freeze_missing", "d14_freeze_chain_mismatch",
    "d04_adopted_narrowing_unlinked",
    "ruling_text_absent_from_record",
    "schema_version_unsupported_for_decision", "field_type_invalid",
]
GENERIC_MUTATION_CASES = [
    {"case_id": "G%02d" % (i + 1), "codes": [code],
     "kind": "no_move" if i + 1 in (38, 46) else "refusal"}
    for i, code in enumerate(_GENERIC_CODES)
] + [{"case_id": "G-CLEAN", "codes": [], "kind": "control"}]
D06_MUTATION_CASES = [
    {"case_id": "D06-1", "codes": ["d06_uncovered_non_audit_ruled"], "kind": "refusal"},
    {"case_id": "D06-1b", "codes": ["d06_ruling_scope_unattested"], "kind": "refusal"},
    {"case_id": "D06-2", "codes": ["traceability_offered_as_proof"], "kind": "no_move"},
    {"case_id": "D06-3", "codes": ["d06_required_evidence_missing"], "kind": "refusal"},
    {"case_id": "D06-4", "codes": ["field_value_mismatch"], "kind": "refusal"},
    {"case_id": "D06-5", "codes": ["counts_mismatch"], "kind": "refusal"},
    {"case_id": "D06-6", "codes": ["d06_proven_narrow_without_audit_live",
                                  "status_moved_without_evidence",
                                  "disposition_mismatch"], "kind": "refusal"},
    {"case_id": "D06-7a", "codes": ["d06_expiry_event_missing"], "kind": "refusal"},
    {"case_id": "D06-7b", "codes": ["expiry_incomplete"], "kind": "refusal"},
    {"case_id": "D06-8", "codes": ["d06_uncovered_non_audit_ruled",
                                  "missing_field"], "kind": "refusal"},
    {"case_id": "D06-9", "codes": ["d06_ruling_presented_under_failed_hard_gate"], "kind": "refusal"},
    {"case_id": "D06-10", "codes": ["d06_overall_words_mismatch"], "kind": "refusal"},
    {"case_id": "D06-11", "codes": ["d06_b3_note_missing"], "kind": "refusal"},
    {"case_id": "D06-12", "codes": ["field_value_mismatch",
                                    "d06_seed_manipulation"], "kind": "refusal"},
    {"case_id": "D06-13", "codes": ["d06_required_evidence_missing"], "kind": "refusal"},
    {"case_id": "D06-14", "codes": ["missing_field"], "kind": "refusal"},
    {"case_id": "D06-C0", "codes": [], "kind": "control"},
]

ENVELOPE_FIELDS = {
    "schema_version", "board_date", "generation_id",
    "generation_kind", "frozen_at_wat", "matrix_source", "head",
    "artefact_inventory_sha256", "counts", "rows",
    "supersedes_binder_sha256", "created_by_role", "reviewer_role",
    "binder_sha256",
}
HEAD_FIELDS = {
    "merged_commit", "tree_sha", "origin_commit",
    "origin_readback_at_wat", "live_sync_proof_sha256",
    "exact_suite_record_sha256",
}
ROW_FIELDS = {
    "row_id", "label_only", "label_is_directive", "directive_source",
    "status_before", "status_after", "clear_path", "evidence",
    "remainder", "ruling", "ship_disposition", "decision_reason",
    "d06_extension", "row_record_sha256",
}
EVIDENCE_FIELDS = {
    "evidence_id", "source_kind", "required", "required_for",
    "artefact_root", "artefact_path", "artefact_sha256",
    "artefact_bytes", "generation_id", "head_commit", "field_path",
    "extractor_id", "observed_value", "observed_value_sha256",
    "expected_rule", "expected_value", "expected_value_sha256",
    "result", "reviewer_attested", "captured_at_wat",
    "producer_role", "reviewer_role", "canonicalisation",
}
RULING_FIELDS = {
    "row_id", "exact_text", "exact_text_sha256", "recorded_at_wat",
    "decider", "scope", "expiry_wat", "expiry_event", "gap_named",
    "record_path", "record_file_sha256", "readback_verified",
    "related_narrowing_sha256", "pre_ruling_freeze",
    "adopted_narrowing", "d06_ruling",
}
D06_EXTENSION_FIELDS = {
    "display_mark", "standard_applied", "standard_set_aside",
    "overall_words",
}
D06_RULING_FIELDS = {
    "gap_class", "uncovered_classes", "downside",
    "downside_by_class", "what_ruling_does_not_do",
    "proof_owed_after_expiry", "scope_matches_gap_class_attested",
    "scope_attested_by_role", "scope_attested_at_wat",
    "scope_attestation_binding_sha256",
}
STRUCTURAL_CODES = {
    "invalid_json", "duplicate_json_key", "non_finite_number",
    "schema_version_unsupported_for_decision", "missing_field",
    "unknown_field", "field_type_invalid", "enum_value_invalid",
    "row_duplicate", "row_missing", "row_unknown",
    "row_order_invalid", "binder_hash_mismatch",
    "row_record_hash_mismatch", "inventory_hash_mismatch",
    "inventory_entry_conflict", "supersede_chain_mismatch",
}
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
BARE_LANE_RE = re.compile(r"(?i)^lane[\s_-]?\d+$")
# Closed ruling scope surface vocabulary, lane 756 settlement.
# Lane 543 fixes scope as the named board only, or narrower words
# Peter recorded. A free-text suffix after "for" with a wide
# marker list leaked another board, tomorrow, next, and all, so
# the suffix is now one exact surface from this list and nothing
# else. The surfaces are the named board and its narrower named
# parts: generation, category, slip, and the free trial code.
# Schema text must adopt this list or narrow it further before
# S3 wiring; widening it in code without that settlement is
# forbidden. The full scope string must also appear inside the
# ruling exact text, tying it to the recorded words.
SCOPE_SURFACES = (
    "the named board",
    "the named generation",
    "the named category",
    "the named slip",
    "the free trial code",
)
# Ruling expiry bound, lane 525 design pair: common expiry 23:59
# Nigerian time on 29 December 2026, event the first board after
# the board date, whichever comes first. A ruling read after
# expiry is void. Later board dates need a schema-text bound
# settled before S3 wiring; until then expiry beyond this bound
# refuses, failing closed rather than inventing a wider bound.
EXPIRY_BOUND_WAT = "2026-12-29T23:59:00+01:00"
D06_AUDIT_EXPIRY_EVENT = "first_generation_with_audit_due_row"


def _scope_ok(scope, board_date):
    """Closed scope grammar: the named board only, or narrower.

    Exact shapes: "<board date> board only", the recorded words
    "26 December 2026 board only" for that board date, either
    with one narrower surface suffix " for <surface>" where the
    surface is exactly one entry of SCOPE_SURFACES. Any other
    suffix, another board or date, a later-board or open-ended
    wording, refuses. The caller also requires the full scope
    string inside the ruling exact text.
    """
    if not _nonempty(scope):
        return False
    heads = []
    if board_date:
        heads.append(board_date + " board only")
    if board_date == "2026-12-26":
        heads.append("26 December 2026 board only")
    for head in heads:
        if scope == head:
            return True
        if scope.startswith(head + " for "):
            if scope[len(head) + 5:] in SCOPE_SURFACES:
                return True
    return False


# Assent binding, lane 770 settlement. Substring presence of a
# closed scope inside exact text proved presence, not assent: the
# same words inside a negated sentence, or with a wider tail
# appended after the scope, counted as approval. Assent is now
# one exact affirmative template sentence in the recorded words:
# decider, closed verb, row, board date, scope exactly equal to
# the scope field, closed expiry tokens, closing gap clause.
# Category, slip, and generation surfaces also name their
# identifier in that sentence, generation equal to the envelope
# generation; the named board and free trial code take no
# identifier clause. Free form approval wording outside the
# template refuses failing closed. Schema text must adopt or
# narrow this grammar before S3 wiring; widening it in code
# without that settlement is forbidden.
ASSENT_VERBS = ("rule", "approve", "adopt")
ASSENT_RE = re.compile(
    r"^I, Peter Archibong, (rule|approve|adopt) row (D[0-9]{2}) "
    r"for the ([0-9]{4}-[0-9]{2}-[0-9]{2}|26 December 2026) "
    r"board, scope (.+), expiry (.+), gap named in the binder$")
# Lane 785: revocation synonyms beside a valid template counted
# as approval plus refusal in one record, because the marker
# list held no cancel family verb and the shaped conflict below
# also required naming the decider. Markers now carry the whole
# revocation family, verb, passive, and nominal forms, and the
# shaped conflict drops the decider condition. Cost named: a
# plain discussion or history sentence naming scope and row
# beside a valid assent refuses; the record omits it or moves
# it outside exact text. Distant unnamed shapes, take that
# back, that approval is void, conditional assent, name none
# of scope, row, or board and stay a named limit owned by
# producer, attestation, and S3 record integrity.
NEGATION_RE = re.compile(
    r"\b(not|never|no|refuse|refuses|refused|refusing|reject|"
    r"rejects|rejected|decline|declines|declined|deny|denies|"
    r"denied|veto|vetoes|vetoed|withdraw|withdraws|withdrew|"
    r"withdrawing|withdrawal|revoke|revokes|revoked|revoking|"
    r"revocation|against|cannot|without|"
    r"cancel|cancels|cancelled|canceled|cancelling|canceling|"
    r"cancellation|rescind|rescinds|rescinded|rescinding|"
    r"rescission|retract|retracts|retracted|retracting|"
    r"retraction|annul|annuls|annulled|annulling|annulment|"
    r"void|voids|voided|voiding|supersede|supersedes|"
    r"superseded|superseding|overrule|overrules|overruled|"
    r"overruling|disapprove|disapproves|disapproved|"
    r"disapproving|disapproval|oppose|opposes|opposed|"
    r"opposing|opposition|withhold|withholds|withheld|"
    r"withholding)\b"
    r"|don'?t|won'?t|can'?t", re.IGNORECASE)
WIDER_TAIL_RE = re.compile(
    r"\b(and|plus|also|every|all|later|tomorrow|next|future|"
    r"launch|boards)\b", re.IGNORECASE)
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 +_-]{0,47}$")
IDENTIFIER_WIDER = {
    "every", "all", "later", "tomorrow", "next", "future",
    "launch", "board", "boards",
}
SURFACE_IDENTIFIERS = (
    ("for the named generation", "generation"),
    ("for the named category", "category"),
    ("for the named slip", "slip"),
)


# Lane 798, coordinator Option A: relevance and shaped matching
# read row and scope exact while markers read case insensitively,
# so a revocation naming both in substance with typographic
# variants, lowercase row, title case scope, double or
# non-breaking space, zero width characters, passed beside a
# valid template. Relevance and shaped matching now normalise:
# casefold, collapse whitespace including non-breaking space,
# strip zero width characters. The template itself stays byte
# exact; normalising it would widen assent, which is schema
# settlement, not this fix. Shaped also widens to row plus the
# board date in either spelling, since that names the ruling
# almost as plainly as row plus scope; discussion naming row
# and board date beside assent then conflicts, the same failing
# closed cost already accepted for scope and row. No
# single-naming broadening: free words naming the row alone
# still pass. Single-naming unlisted revocation, scope-partial,
# slash-date, and distant unnamed shapes stay named limits
# owned by producer, attestation, and S3 record integrity.
ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))


def _normalised(text):
    return re.sub(r"\s+", " ",
                  text.translate(ZERO_WIDTH).casefold())


def _assent_code(exact_text, row_id, board_date, scope,
                 expiry_wat, expiry_event, generation_id):
    """None where recorded words assent, else (code, observed).

    Sentences split on full stops. A relevant negated sentence
    refuses first, valid assent beside it included. Template
    sentences are then judged field by field; differing template
    sentences conflict, byte identical repeats do not. With no
    valid assent, an assent shaped sentence carrying a wider
    tail refuses too wide and any other scope mention, quoted,
    discussion, or free form, refuses assent missing.
    """
    sentences = [part.strip() for part in
                 re.split(r"(?<=\.)\s+", exact_text.strip())
                 if part.strip()]
    bodies = [part[:-1] if part.endswith(".") else part
              for part in sentences]
    # Either scope spelling names the same closed scope: the
    # board date form and, for 26 December 2026, the recorded
    # words form. A revocation naming only the scope in the
    # other spelling, or only the row, is still relevant.
    spellings = {scope}
    if board_date == "2026-12-26":
        for head, other in (("2026-12-26 board only",
                             "26 December 2026 board only"),
                            ("26 December 2026 board only",
                             "2026-12-26 board only")):
            if scope.startswith(head):
                spellings.add(other + scope[len(head):])
    norm_row = _normalised(row_id)
    norm_spellings = {_normalised(spelling)
                      for spelling in spellings}
    date_spellings = {board_date} if board_date else set()
    if board_date == "2026-12-26":
        date_spellings.add("26 December 2026")
    norm_dates = {_normalised(spelling)
                  for spelling in date_spellings}
    norm_bodies = [_normalised(body) for body in bodies]
    for norm_body in norm_bodies:
        relevant = norm_row in norm_body or any(
            spelling in norm_body for spelling in norm_spellings)
        if relevant and NEGATION_RE.search(norm_body):
            return ("ruling_assent_negated", "negated sentence")
    template = [sentence for sentence, body
                in zip(sentences, bodies)
                if sentence.endswith(".") and ASSENT_RE.match(body)]
    if len(set(template)) > 1:
        return ("ruling_assent_conflicting",
                "multiple assent sentences")
    valid = []
    shaped = []
    for sentence, body, norm_body in zip(sentences, bodies,
                                         norm_bodies):
        match = ASSENT_RE.match(body) if sentence.endswith(".") \
            else None
        if match is None:
            if norm_row in norm_body and (
                    any(spelling in norm_body
                        for spelling in norm_spellings)
                    or any(spelling in norm_body
                           for spelling in norm_dates)):
                shaped.append(norm_body)
            continue
        verb, assent_row, assent_date, scope_part, expiry_part = \
            match.groups()
        if assent_row != row_id or assent_date not in (
                board_date,
                "26 December 2026" if board_date == "2026-12-26"
                else None):
            return ("ruling_assent_conflicting",
                    "assent row or board date")
        ident_kind = ident = None
        ident_match = re.match(
            r"^(.+), (category|slip|generation) (.+)$", scope_part)
        if scope_part == scope:
            pass
        elif ident_match and ident_match.group(1) == scope:
            ident_kind, ident = ident_match.group(2), \
                ident_match.group(3)
        elif scope_part.startswith(scope):
            return ("ruling_scope_too_wide",
                    "wider tail after scope")
        else:
            return ("ruling_assent_conflicting", "assent scope")
        needed = None
        for suffix, kind in SURFACE_IDENTIFIERS:
            if scope.endswith(suffix):
                needed = kind
        if needed is None and ident_kind is not None:
            return ("ruling_scope_too_wide",
                    "identifier clause on closed surface")
        if needed is not None and ident_kind != needed:
            return ("ruling_assent_missing",
                    needed + " identifier")
        if needed == "generation" and ident != generation_id:
            return ("ruling_assent_conflicting",
                    "generation identifier")
        if needed in ("category", "slip") and (
                not IDENTIFIER_RE.match(ident)
                or "  " in ident or ident.endswith(" ")
                or IDENTIFIER_WIDER & set(
                    ident.lower().split())):
            return ("ruling_assent_missing",
                    needed + " identifier")
        tokens = expiry_part.split(" or ")
        # Closed expiry tokens: the ruling fields, the bound, and
        # the D06 audit event name the fixture shape carries.
        allowed = {value for value in
                   (expiry_event, expiry_wat, EXPIRY_BOUND_WAT,
                    D06_AUDIT_EXPIRY_EVENT)
                   if value}
        present = {value for value in (expiry_event, expiry_wat)
                   if value}
        if (not 1 <= len(tokens) <= 2
                or len(set(tokens)) != len(tokens)
                or any(token not in allowed for token in tokens)
                or not present & set(tokens)):
            return ("ruling_assent_conflicting", "assent expiry")
        valid.append(sentence)
    if valid:
        # Lane 785: no decider condition. Any non-template
        # sentence naming scope and row beside a valid assent
        # conflicts, discussion and history included; the next
        # revocation synonym cannot fall through unnamed.
        # Lane 798: naming is normalised, and row plus board
        # date counts as shaped beside scope and row.
        if shaped:
            return ("ruling_assent_conflicting",
                    "assent shaped sentence beside assent")
        return None
    for norm_body in shaped:
        spelling = next(
            (spelling for spelling in norm_spellings
             if spelling in norm_body), None) or next(
            spelling for spelling in norm_dates
            if spelling in norm_body)
        tail = norm_body.split(spelling, 1)[1]
        if WIDER_TAIL_RE.search(tail):
            return ("ruling_scope_too_wide",
                    "wider tail after scope")
    return ("ruling_assent_missing", "no assent sentence")


def _number_text(value):
    if value == 0:
        return "0"
    if float(value).is_integer() and abs(value) < 1e21:
        return str(int(value))
    if 1e-6 <= abs(value) < 1e21:
        return format(Decimal(repr(value)), "f")
    mantissa, _, exponent = repr(value).partition("e")
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    return "%se%d" % (mantissa, int(exponent))


CANONICAL_MAX_DEPTH = 100


def canonical_json(value, _depth=0):
    """canonical-json-1 bytes: sorted keys, no whitespace, explicit
    nulls, finite numbers only, negative zero as zero.

    Nesting beyond CANONICAL_MAX_DEPTH containers refuses with a
    named ValueError instead of RecursionError, so a direct
    caller at any depth gets a refusal it can name. Binder bytes
    are already depth capped at parse to the same bound, so no
    lawful binder path reaches the guard.
    """
    if _depth > CANONICAL_MAX_DEPTH:
        raise ValueError(
            "nesting too deep has no canonical form")
    if value is None:
        return b"null"
    if value is True:
        return b"true"
    if value is False:
        return b"false"
    if isinstance(value, int):
        return str(value).encode()
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("non finite number has no canonical form")
        return _number_text(value).encode()
    if isinstance(value, str):
        try:
            return json.dumps(
                value, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("lone surrogate has no canonical form")
    if isinstance(value, (list, tuple)):
        return b"[" + b",".join(
            canonical_json(v, _depth + 1) for v in value) + b"]"
    if isinstance(value, dict):
        parts = []
        for key in sorted(value):
            try:
                encoded_key = json.dumps(
                    key, ensure_ascii=False).encode("utf-8")
            except UnicodeEncodeError:
                raise ValueError(
                    "lone surrogate has no canonical form")
            parts.append(
                encoded_key + b":"
                + canonical_json(value[key], _depth + 1))
        return b"{" + b",".join(parts) + b"}"
    raise TypeError("value has no canonical JSON form: %r" % type(value))


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical_sha(value):
    return _sha(canonical_json(value))


class _Failures:
    def __init__(self):
        self.items = []
        self._seen = set()

    def add(self, code, row_id, field_path, observed=None):
        # An unhashable row_id shape must never crash the failure
        # set; it reads as no row, the row_unknown failure names it.
        if not isinstance(row_id, str):
            row_id = None
        key = (code, row_id, field_path)
        if key in self._seen:
            return
        self._seen.add(key)
        self.items.append({
            "code": code,
            "row_id": row_id,
            "field_path": field_path,
            "expected_rule": CODE_REGISTRY[code],
            "observed_value": observed,
            "observed_value_sha256": None,
        })

    def codes_for(self, row_id):
        return sorted({f["code"] for f in self.items
                       if f["row_id"] == row_id})

    def sorted_items(self):
        def key(f):
            row = f["row_id"] or ""
            return (row, f["field_path"], f["code"])
        return sorted(self.items, key=key)


class _ParseRefusal(Exception):
    def __init__(self, code):
        self.code = code


def _strict_parse(raw):
    if raw.startswith(b"\xef\xbb\xbf"):
        raise _ParseRefusal("invalid_json")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _ParseRefusal("invalid_json")

    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise _ParseRefusal("duplicate_json_key")
            obj[key] = value
        return obj

    def constant(_name):
        raise _ParseRefusal("non_finite_number")

    try:
        value = json.loads(
            text, object_pairs_hook=pairs, parse_constant=constant)
    except _ParseRefusal:
        raise
    except (json.JSONDecodeError, ValueError, RecursionError):
        raise _ParseRefusal("invalid_json")

    # Iterative walk: finite numbers, no lone surrogates in any
    # string or key, nesting depth capped. Lawful binder depth is
    # under ten; the cap of 100 is a named settlement, no design
    # packet fixes a depth number, and the margin is wide. A
    # parseable malformed binder refuses by name here instead of
    # crashing the caller on canonical encoding or recursion.
    stack = [(value, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 100:
            raise _ParseRefusal("invalid_json")
        if isinstance(node, float):
            if node != node or node in (float("inf"), float("-inf")):
                raise _ParseRefusal("non_finite_number")
        elif isinstance(node, str):
            if any(0xD800 <= ord(ch) <= 0xDFFF for ch in node):
                raise _ParseRefusal("invalid_json")
        elif isinstance(node, dict):
            for key, item in node.items():
                if any(0xD800 <= ord(ch) <= 0xDFFF for ch in key):
                    raise _ParseRefusal("invalid_json")
                stack.append((item, depth + 1))
        elif isinstance(node, list):
            for item in node:
                stack.append((item, depth + 1))
    return value


def _is_hash(value):
    return isinstance(value, str) and bool(HASH_RE.match(value))


def _is_commit(value):
    return isinstance(value, str) and bool(COMMIT_RE.match(value))


def _timestamp(value):
    """Parsed Nigerian timestamp or None. Offset must be +01:00."""
    if not isinstance(value, str) or not value.endswith("+01:00"):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


# Invisible-only text proves no words: whitespace, format and
# combining characters, control characters, unassigned
# codepoints (category Cn, not characters at all), and named
# blank glyphs carry no visible content. Real wording carrying
# such characters inside visible text still passes byte exact.
# Private-use codepoints stay visible here: font-dependent, they
# can carry a real glyph by private agreement, a named limit.
_INVISIBLE_GLYPHS = {"\u115f", "\u1160", "\u2800", "\u3164",
                     "\uffa0", "\ufffc"}


def _visible_content(value):
    if not isinstance(value, str):
        return False
    for char in value:
        if char.isspace() or char in _INVISIBLE_GLYPHS:
            continue
        if unicodedata.category(char) in (
                "Cf", "Cc", "Cn", "Mn", "Mc", "Me"):
            continue
        return True
    return False


def _nonempty(value):
    return _visible_content(value)


def _role_ok(value):
    return _nonempty(value) and not BARE_LANE_RE.match(value.strip())


def _exact_fields(obj, fields, row_id, path, failures,
                  unknown_code="unknown_field"):
    """Exact field set check. Returns True where obj is a dict."""
    if not isinstance(obj, dict):
        failures.add("field_type_invalid", row_id, path)
        return False
    for field in sorted(fields - set(obj)):
        failures.add("missing_field", row_id, "%s/%s" % (path, field)
                     if path else field)
    for field in sorted(set(obj) - fields):
        failures.add(unknown_code, row_id, "%s/%s" % (path, field)
                     if path else field)
    return True


def _enum(value, allowed, row_id, path, failures):
    if not isinstance(value, str):
        failures.add("field_type_invalid", row_id, path)
        return False
    if value not in allowed:
        failures.add("enum_value_invalid", row_id, path)
        return False
    return True


def _roots_failure_fields(roots):
    """Field paths for every malformed roots entry, at entry.

    Roots are exact caller shape: the two named roots only,
    each a visible string or path value. An unknown root, a
    missing root, or a non-path value names field_type_invalid
    whether or not any artefact resolves, so a malformed other
    root beside present artefacts is never silent.
    """
    if not isinstance(roots, dict):
        return ["roots"]
    fields = []
    for name in ARTEFACT_ROOTS:
        if name not in roots:
            fields.append("roots/" + name)
            continue
        value = roots[name]
        if isinstance(value, str):
            ok = _visible_content(value) and value == value.strip()
        elif isinstance(value, Path):
            ok = str(value) not in ("", ".") and \
                _visible_content(str(value))
        else:
            ok = False
        if not ok:
            fields.append("roots/" + name)
    if any(name not in ARTEFACT_ROOTS for name in roots):
        fields.append("roots")
    return fields


def _resolve_artefact(item, roots, row_id, path, failures):
    """Raw artefact bytes or None, with root containment enforced."""
    root_name = item.get("artefact_root")
    rel = item.get("artefact_path")
    # Roots are caller shape too: a non-record roots value or a
    # non-path root value names field_type_invalid, never a
    # TypeError out of Path construction.
    if not isinstance(roots, dict) \
            or not isinstance(root_name, str) \
            or root_name not in roots \
            or not isinstance(roots[root_name], (str, Path)) \
            or not _nonempty(rel):
        failures.add("field_type_invalid", row_id, path + "/artefact_path")
        return None
    rel_path = Path(rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        failures.add("artefact_root_escape", row_id,
                     path + "/artefact_path")
        return None
    root = Path(roots[root_name]).resolve()
    target = (root / rel_path).resolve()
    if root != target and root not in target.parents:
        failures.add("artefact_root_escape", row_id,
                     path + "/artefact_path")
        return None
    if not target.is_file():
        for other_name, other_root in roots.items():
            if other_name == root_name:
                continue
            if not isinstance(other_root, (str, Path)):
                failures.add("field_type_invalid", row_id,
                             path + "/artefact_root")
                return None
            other = (Path(other_root).resolve() / rel_path).resolve()
            if other.is_file():
                failures.add("artefact_root_mismatch", row_id,
                             path + "/artefact_root")
                return None
        failures.add("binder_artefact_missing", row_id,
                     path + "/artefact_path")
        return None
    return target.read_bytes()


def _extract(data, field_path, extractor_id, extractors, row_id,
             path, failures):
    """Extracted field value, or the _MISSING sentinel."""
    if extractor_id is not None:
        fn = extractors.get(extractor_id) \
            if isinstance(extractor_id, str) \
            and isinstance(extractors, dict) else None
        if fn is None:
            failures.add("extractor_unsupported", row_id,
                         path + "/extractor_id")
            return _MISSING
        try:
            return fn(data, field_path)
        except Exception:
            failures.add("field_value_mismatch", row_id,
                         path + "/field_path")
            return _MISSING
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        failures.add("extractor_unsupported", row_id,
                     path + "/extractor_id")
        return _MISSING
    if not isinstance(field_path, str) or not field_path.startswith("/"):
        failures.add("field_type_invalid", row_id, path + "/field_path")
        return _MISSING
    node = doc
    for part in field_path[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() \
                and int(part) < len(node):
            node = node[int(part)]
        else:
            failures.add("field_value_mismatch", row_id,
                         path + "/field_path")
            return _MISSING
    return node


class _Missing:
    pass


_MISSING = _Missing()


def _value_pair(item, value_field, hash_field, row_id, path, failures):
    """One-of rule. Returns (kind, value) kind raw, hash, or bad."""
    value = item.get(value_field)
    digest = item.get(hash_field)
    if value is not None and digest is not None:
        failures.add("value_and_hash_both_present", row_id,
                     "%s/%s" % (path, hash_field))
        return "bad", None
    if value is None and digest is None:
        failures.add("value_and_hash_both_missing", row_id,
                     "%s/%s" % (path, value_field))
        return "bad", None
    if digest is not None:
        if not _is_hash(digest):
            failures.add("field_type_invalid", row_id,
                         "%s/%s" % (path, hash_field))
            return "bad", None
        return "hash", digest
    return "raw", value


def _matches(extracted, kind, value):
    try:
        if kind == "raw":
            return canonical_json(extracted) == canonical_json(value)
        if kind == "hash":
            return _canonical_sha(extracted) == value
    except (TypeError, ValueError, RecursionError):
        return False
    return False


def _check_evidence(row, envelope, roots, extractors, failures):
    """Per-item verdicts: mechanical pass, accepted, recorded result."""
    row_id = row["row_id"]
    results = {}
    seen_ids = set()
    frozen_at = _timestamp(envelope.get("frozen_at_wat"))
    binder_kind = envelope.get("generation_kind")
    evidence = row.get("evidence")
    if not isinstance(evidence, list):
        failures.add("field_type_invalid", row_id,
                     "rows/%s/evidence" % row_id)
        return results
    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            failures.add("field_type_invalid", row_id,
                         "rows/%s/evidence/%d" % (row_id, index))
            continue
        eid = item.get("evidence_id")
        label = eid if _nonempty(eid) else str(index)
        path = "rows/%s/evidence/%s" % (row_id, label)
        _exact_fields(item, EVIDENCE_FIELDS, row_id, path, failures)
        if not _nonempty(eid):
            failures.add("field_type_invalid", row_id,
                         path + "/evidence_id")
            continue
        if eid in seen_ids:
            failures.add("field_type_invalid", row_id,
                         path + "/evidence_id")
        seen_ids.add(eid)
        kind = item.get("source_kind")
        _enum(kind, ("held", "live", "recheck") + TRACEABILITY_KINDS,
              row_id, path + "/source_kind", failures)
        traceability = kind in TRACEABILITY_KINDS
        required = item.get("required")
        if not isinstance(required, bool):
            failures.add("field_type_invalid", row_id,
                         path + "/required")
            required = False
        if traceability and required:
            failures.add("traceability_marked_required", row_id,
                         path + "/required")
        required_for = item.get("required_for")
        if row_id == "D06" and required and not traceability:
            if required_for is None:
                failures.add("missing_field", row_id,
                             path + "/required_for")
            elif required_for not in ("status_move", "proven_narrow",
                                      "disposition"):
                failures.add("enum_value_invalid", row_id,
                             path + "/required_for")
        elif required_for is not None:
            failures.add("unknown_field", row_id,
                         path + "/required_for")
        _enum(item.get("artefact_root"), ("run_folder", "repository"),
              row_id, path + "/artefact_root", failures)
        if not _is_hash(item.get("artefact_sha256")):
            failures.add("field_type_invalid", row_id,
                         path + "/artefact_sha256")
        byte_count = item.get("artefact_bytes")
        if not isinstance(byte_count, int) or isinstance(byte_count, bool) \
                or byte_count < 0:
            failures.add("field_type_invalid", row_id,
                         path + "/artefact_bytes")
        if not _nonempty(item.get("field_path")):
            failures.add("field_type_invalid", row_id,
                         path + "/field_path")
        if not _nonempty(item.get("expected_rule")):
            failures.add("field_type_invalid", row_id,
                         path + "/expected_rule")
        result = item.get("result")
        _enum(result, ("pass", "fail", "not_judged"), row_id,
              path + "/result", failures)
        attested = item.get("reviewer_attested")
        if not isinstance(attested, bool):
            failures.add("field_type_invalid", row_id,
                         path + "/reviewer_attested")
            attested = False
        if traceability and attested:
            failures.add("attestation_on_traceability", row_id,
                         path + "/reviewer_attested")
        if required and result == "not_judged":
            failures.add("required_not_judged", row_id, path + "/result")
        captured = _timestamp(item.get("captured_at_wat"))
        if captured is None:
            failures.add("field_type_invalid", row_id,
                         path + "/captured_at_wat")
        elif frozen_at is not None and captured > frozen_at:
            failures.add("capture_after_freeze", row_id,
                         path + "/captured_at_wat")
        for role_field in ("producer_role", "reviewer_role"):
            if not _role_ok(item.get(role_field)):
                failures.add("field_type_invalid", row_id,
                             "%s/%s" % (path, role_field))
        if (required or result == "pass") and \
                item.get("producer_role") == item.get("reviewer_role"):
            failures.add("maker_equals_reviewer", row_id,
                         path + "/reviewer_role")
        obs_kind, obs_value = _value_pair(
            item, "observed_value", "observed_value_sha256",
            row_id, path, failures)
        exp_kind, exp_value = _value_pair(
            item, "expected_value", "expected_value_sha256",
            row_id, path, failures)
        canonicalisation = item.get("canonicalisation")
        hash_form = obs_kind == "hash" or exp_kind == "hash"
        if hash_form and canonicalisation != CANONICALISATION:
            failures.add("enum_value_invalid", row_id,
                         path + "/canonicalisation")
        if not hash_form and canonicalisation is not None:
            failures.add("field_type_invalid", row_id,
                         path + "/canonicalisation")
        # Mechanical recomputation from artefact bytes.
        mechanical = False
        extracted = _MISSING
        data = _resolve_artefact(item, roots, row_id, path, failures)
        if data is not None:
            if _sha(data) != item.get("artefact_sha256") or \
                    len(data) != byte_count:
                failures.add("artefact_hash_mismatch", row_id,
                             path + "/artefact_sha256")
            else:
                extracted = _extract(
                    data, item.get("field_path"),
                    item.get("extractor_id"), extractors,
                    row_id, path, failures)
        if extracted is not _MISSING:
            mechanical = (
                _matches(extracted, obs_kind, obs_value)
                and _matches(extracted, exp_kind, exp_value)
            )
            if not mechanical and result == "pass":
                failures.add("field_value_mismatch", row_id,
                             path + "/result")
        if traceability and result == "pass":
            failures.add("traceability_offered_as_proof", row_id,
                         path + "/result")
            mechanical = False
        elif not traceability and result in ("pass", "fail") and \
                extracted is not _MISSING:
            derived_result = "pass" if mechanical else "fail"
            if result != derived_result and not (
                    result == "pass" and not mechanical):
                failures.add("field_value_mismatch", row_id,
                             path + "/result")
        # Binding to envelope generation and head.
        bound = True
        if required or result == "pass":
            if item.get("generation_id") == FROZEN_GENERATION or (
                    isinstance(item.get("head_commit"), str)
                    and item["head_commit"].startswith(FROZEN_HEAD_PREFIX)
                    and item["head_commit"] != envelope.get("head", {})
                    .get("merged_commit")):
                if not traceability:
                    failures.add(
                        "frozen_evidence_offered_as_tomorrow_proof",
                        row_id, path + "/generation_id")
                    bound = False
            if envelope.get("generation_id") is None or \
                    item.get("generation_id") != envelope.get("generation_id"):
                if bound:
                    failures.add("generation_mismatch", row_id,
                                 path + "/generation_id")
                bound = False
            merged = envelope.get("head", {}).get("merged_commit") \
                if isinstance(envelope.get("head"), dict) else None
            if item.get("head_commit") != merged:
                failures.add("head_mismatch", row_id,
                             path + "/head_commit")
                bound = False
        accepted = bool(
            mechanical and bound and attested and not traceability
            and _kind_eligible(row_id, eid, kind, binder_kind)
            and item.get("producer_role") != item.get("reviewer_role")
            and captured is not None
            and (frozen_at is None or captured <= frozen_at)
        )
        if required and mechanical and bound and not attested \
                and not traceability:
            failures.add("attestation_missing", row_id,
                         path + "/reviewer_attested")
        if eid == "D06-E10" and isinstance(extracted, dict):
            rate = extracted.get(
                "sample_rate", extracted.get("audit_sample_rate"))
            banned = extracted.get("banned_move_count", 0)
            if (rate is not None and rate != 0.1) or banned:
                failures.add("d06_seed_manipulation", row_id, path)
                if result == "pass":
                    failures.add("field_value_mismatch", row_id,
                                 path + "/result")
                accepted = False
                mechanical = False
        results[eid] = {
            "item": item,
            "required": required,
            "traceability": traceability,
            "mechanical": mechanical,
            "accepted": accepted,
            "attested": attested,
            "extracted": None if extracted is _MISSING else extracted,
        }
    return results


def _check_d06_ruling(row, ruling, envelope, evidence_results,
                      failures):
    """D06 ruling object checks. Returns True where shape holds."""
    row_id = "D06"
    path = "rows/D06/ruling/d06_ruling"
    d06_ruling = ruling.get("d06_ruling")
    if d06_ruling is None:
        failures.add("missing_field", row_id, path)
        return False
    if not _exact_fields(d06_ruling, D06_RULING_FIELDS, row_id,
                         path, failures):
        return False
    ok = True
    extension = row.get("d06_extension")
    if not isinstance(extension, dict):
        extension = {}
    standard = extension.get("standard_applied")
    set_aside = extension.get("standard_set_aside")
    gap_class = d06_ruling.get("gap_class")
    _enum(gap_class, ("audit_absence_only", "wider_than_audit_absence"),
          row_id, path + "/gap_class", failures)
    uncovered = d06_ruling.get("uncovered_classes")
    if not isinstance(uncovered, list) or not uncovered:
        failures.add("field_type_invalid", row_id,
                     path + "/uncovered_classes")
        uncovered = []
        ok = False
    if any(not isinstance(value, str) for value in uncovered):
        failures.add("field_type_invalid", row_id,
                     path + "/uncovered_classes")
        uncovered = [value for value in uncovered
                     if isinstance(value, str)]
        ok = False
    if len(set(uncovered)) != len(uncovered):
        failures.add("field_type_invalid", row_id,
                     path + "/uncovered_classes")
        ok = False
    for value in uncovered:
        if value not in D06_CLASSES:
            failures.add("enum_value_invalid", row_id,
                         path + "/uncovered_classes")
            ok = False
    # Gap class derives from the uncovered classes, never from the
    # stated value. Audit absence only where the audit class is the
    # sole uncovered class, whatever standard is named. Any
    # non-audit uncovered class is a wider gap and must carry the
    # wider shape: standard other than Option C, the standard set
    # aside named, and downside per class below.
    derived_gap = (
        "audit_absence_only"
        if uncovered == ["agreement_audit_sample"]
        else "wider_than_audit_absence"
    )
    if gap_class != derived_gap:
        failures.add("d06_uncovered_non_audit_ruled", row_id,
                     path + "/gap_class", observed=derived_gap)
        ok = False
    if derived_gap == "audit_absence_only":
        if standard != "option_c_present_class":
            failures.add("d06_uncovered_non_audit_ruled", row_id,
                         "rows/D06/d06_extension/standard_applied")
            ok = False
        if set_aside is not None:
            failures.add("field_type_invalid", row_id,
                         "rows/D06/d06_extension/standard_set_aside")
            ok = False
    else:
        if standard == "option_c_present_class" or \
                not _nonempty(set_aside):
            failures.add("d06_uncovered_non_audit_ruled", row_id,
                         path + "/uncovered_classes")
            ok = False
    downside = d06_ruling.get("downside")
    if not _nonempty(downside):
        failures.add("field_type_invalid", row_id, path + "/downside")
        ok = False
    elif derived_gap == "audit_absence_only" and \
            downside != AUDIT_DOWNSIDE:
        failures.add("d06_overall_words_mismatch", row_id,
                     path + "/downside")
        ok = False
    by_class = d06_ruling.get("downside_by_class")
    if derived_gap == "audit_absence_only":
        if by_class is not None:
            failures.add("field_type_invalid", row_id,
                         path + "/downside_by_class")
            ok = False
    else:
        if not isinstance(by_class, dict):
            failures.add("missing_field", row_id,
                         path + "/downside_by_class")
            ok = False
        else:
            for cls in uncovered:
                if cls not in by_class:
                    failures.add("missing_field", row_id,
                                 path + "/downside_by_class/" + cls)
                    ok = False
                elif not _nonempty(by_class[cls]):
                    failures.add("field_type_invalid", row_id,
                                 path + "/downside_by_class/" + cls)
                    ok = False
            for cls in sorted(set(by_class) - set(uncovered)):
                failures.add("unknown_field", row_id,
                             path + "/downside_by_class/" + cls)
                ok = False
            if set(by_class) == set(uncovered) and all(
                    _nonempty(by_class[cls]) for cls in uncovered):
                # The generic downside is bound to the per-class
                # text by exact template: the join the overall
                # words render, without the closing full stop the
                # render adds. An altered generic field claiming
                # no downside, halt lifted, or launch approved
                # beside truthful per-class text refuses here;
                # the attestation binding fields are fixed by
                # schema and cannot carry it.
                join = "; ".join(
                    "%s: %s" % (cls, by_class[cls])
                    for cls in uncovered)
                if downside != join:
                    failures.add("d06_overall_words_mismatch",
                                 row_id, path + "/downside")
                    ok = False
    for field in ("what_ruling_does_not_do", "proof_owed_after_expiry"):
        if not _nonempty(d06_ruling.get(field)):
            failures.add("field_type_invalid", row_id,
                         "%s/%s" % (path, field))
            ok = False
    # Attestation: absent and false share the one code by design.
    attested = d06_ruling.get("scope_matches_gap_class_attested")
    attester = d06_ruling.get("scope_attested_by_role")
    attested_at = _timestamp(d06_ruling.get("scope_attested_at_wat"))
    recorded_at = _timestamp(ruling.get("recorded_at_wat"))
    frozen_at = _timestamp(envelope.get("frozen_at_wat"))
    producer_roles = {
        r["item"].get("producer_role")
        for eid, r in evidence_results.items()
        if isinstance(r["item"].get("producer_role"), str)
        if eid in dict((e, None) for e in
                       [x[0] for x in D06_REQUIRED])
    }
    binding = {
        "exact_text_sha256": ruling.get("exact_text_sha256"),
        "gap_class": gap_class,
        "uncovered_classes": uncovered,
        "standard_applied": standard,
        "standard_set_aside": set_aside,
    }
    attestation_ok = (
        attested is True
        and _role_ok(attester)
        and attester != envelope.get("created_by_role")
        and attester not in producer_roles
        and attested_at is not None
        and (recorded_at is None or attested_at >= recorded_at)
        and (frozen_at is None or attested_at <= frozen_at)
        and d06_ruling.get("scope_attestation_binding_sha256")
        == _canonical_sha(binding)
    )
    if not attestation_ok:
        failures.add("d06_ruling_scope_unattested", row_id,
                     path + "/scope_matches_gap_class_attested")
        ok = False
    return ok


def _check_ruling(row, envelope, record_bytes, prior_binder,
                  evidence_results, failures):
    """Ruling validity for one row. Returns True only where every
    check holds; one invalid ruling never half counts."""
    row_id = row["row_id"]
    ruling = row.get("ruling")
    if ruling is None:
        return False
    path = "rows/%s/ruling" % row_id
    if row_id in HARD_ROWS:
        failures.add("ruling_on_hard_row", row_id, path)
    if row_id == "D18":
        failures.add("ruling_on_d18", row_id, path)
    if not _exact_fields(ruling, RULING_FIELDS, row_id, path, failures):
        return False
    ok = row_id not in HARD_ROWS and row_id != "D18"
    if ruling.get("row_id") != row_id:
        failures.add("ruling_object_invalid", row_id, path + "/row_id")
        ok = False
    exact_text = ruling.get("exact_text")
    if not _nonempty(exact_text):
        failures.add("field_type_invalid", row_id, path + "/exact_text")
        exact_text = ""
        ok = False
    if ruling.get("exact_text_sha256") != _sha(exact_text.encode()):
        failures.add("ruling_text_hash_mismatch", row_id,
                     path + "/exact_text_sha256")
        ok = False
    board_date = envelope.get("board_date")
    if not isinstance(board_date, str):
        board_date = ""
    for token in (row_id, "Peter Archibong"):
        if token not in exact_text:
            failures.add("ruling_object_invalid", row_id,
                         path + "/exact_text", observed=token)
            ok = False
    if board_date not in exact_text and "26 December 2026" not in exact_text:
        failures.add("ruling_object_invalid", row_id,
                     path + "/exact_text", observed="board date")
        ok = False
    expiry_wat = ruling.get("expiry_wat")
    expiry_event = ruling.get("expiry_event")
    if expiry_wat is not None and _timestamp(expiry_wat) is None:
        failures.add("field_type_invalid", row_id, path + "/expiry_wat")
        ok = False
    if expiry_event is not None and not _nonempty(expiry_event):
        failures.add("field_type_invalid", row_id,
                     path + "/expiry_event")
        ok = False
    if str(expiry_wat) not in exact_text and \
            str(expiry_event) not in exact_text:
        failures.add("ruling_object_invalid", row_id,
                     path + "/exact_text", observed="expiry")
        ok = False
    recorded_at = _timestamp(ruling.get("recorded_at_wat"))
    frozen_at = _timestamp(envelope.get("frozen_at_wat"))
    if recorded_at is None:
        failures.add("field_type_invalid", row_id,
                     path + "/recorded_at_wat")
        ok = False
    elif frozen_at is not None and recorded_at > frozen_at:
        failures.add("field_type_invalid", row_id,
                     path + "/recorded_at_wat")
        ok = False
    if ruling.get("decider") != "Peter Archibong":
        failures.add("ruling_object_invalid", row_id, path + "/decider")
        ok = False
    scope = ruling.get("scope")
    if not _nonempty(scope):
        failures.add("field_type_invalid", row_id, path + "/scope")
        ok = False
    elif not _scope_ok(scope, board_date):
        failures.add("ruling_scope_too_wide", row_id, path + "/scope")
        ok = False
    elif scope not in exact_text:
        # A closed scope the recorded words never carried is not
        # narrower words Peter recorded; it is producer text.
        failures.add("ruling_scope_too_wide", row_id, path + "/scope",
                     observed="scope not in exact_text")
        ok = False
    else:
        # Presence is not assent, lane 770. The recorded words
        # must carry the exact affirmative assent sentence; a
        # negated, wider tailed, quoted, discussion, free form,
        # or conflicting mention refuses by name.
        assent = _assent_code(
            exact_text, row_id, board_date, scope,
            ruling.get("expiry_wat"), ruling.get("expiry_event"),
            envelope.get("generation_id"))
        if assent is not None:
            failures.add(assent[0], row_id,
                         path + "/exact_text", observed=assent[1])
            ok = False
    gap_named = ruling.get("gap_named")
    if not _nonempty(gap_named):
        failures.add("field_type_invalid", row_id, path + "/gap_named")
        ok = False
    # Expiry shape, with the one D06 audit exception.
    d06_ruling = ruling.get("d06_ruling")
    audit_shape = (
        row_id == "D06" and isinstance(d06_ruling, dict)
        and d06_ruling.get("gap_class") == "audit_absence_only"
        and d06_ruling.get("uncovered_classes")
        == ["agreement_audit_sample"]
    )
    if audit_shape:
        if expiry_event != "first_generation_with_audit_due_row":
            if expiry_wat is None and expiry_event is None:
                failures.add("expiry_incomplete", row_id,
                             path + "/expiry_event")
            else:
                failures.add("d06_expiry_event_missing", row_id,
                             path + "/expiry_event")
            ok = False
        elif expiry_wat is None and (
                not isinstance(gap_named, str)
                or "Peter named the event only" not in gap_named):
            failures.add("expiry_incomplete", row_id,
                         path + "/expiry_wat")
            ok = False
    else:
        if expiry_wat is None or expiry_event is None:
            failures.add("expiry_incomplete", row_id,
                         path + "/expiry_event")
            ok = False
        elif expiry_event != "first board after %s" % board_date:
            # Closed expiry event set from the design pair. A vague
            # event the binder cannot check refuses by name.
            failures.add("ruling_object_invalid", row_id,
                         path + "/expiry_event",
                         observed="expiry event")
            ok = False
    if expiry_wat is not None:
        expiry_dt = _timestamp(expiry_wat)
        bound_dt = _timestamp(EXPIRY_BOUND_WAT)
        if expiry_dt is not None and frozen_at is not None \
                and expiry_dt <= frozen_at:
            # Read at or after expiry is void, expiry exactly at
            # the freeze included.
            failures.add("ruling_object_invalid", row_id,
                         path + "/expiry_wat", observed="expiry passed")
            ok = False
        elif expiry_dt is not None and bound_dt is not None \
                and expiry_dt > bound_dt:
            failures.add("ruling_object_invalid", row_id,
                         path + "/expiry_wat",
                         observed="expiry bound")
            ok = False
    record_path = ruling.get("record_path")
    if not _nonempty(record_path):
        failures.add("artefact_root_escape", row_id,
                     path + "/record_path")
        ok = False
    elif Path(record_path).is_absolute() \
            or ".." in Path(record_path).parts:
        failures.add("artefact_root_escape", row_id,
                     path + "/record_path")
        ok = False
    if record_bytes is None:
        failures.add("record_file_hash_mismatch", row_id,
                     path + "/record_file_sha256")
        ok = False
    else:
        if ruling.get("record_file_sha256") != _sha(record_bytes):
            failures.add("record_file_hash_mismatch", row_id,
                         path + "/record_file_sha256")
            ok = False
        if exact_text and exact_text.encode() not in record_bytes:
            failures.add("ruling_text_absent_from_record", row_id,
                         path + "/exact_text")
            ok = False
    if ruling.get("readback_verified") is not True:
        failures.add("readback_not_verified", row_id,
                     path + "/readback_verified")
        ok = False
    related = ruling.get("related_narrowing_sha256")
    if not isinstance(related, list) or \
            any(not _is_hash(h) for h in related) or \
            len(set(related)) != len(related):
        failures.add("field_type_invalid", row_id,
                     path + "/related_narrowing_sha256")
        related = []
        ok = False
    # D14 closure.
    pre = ruling.get("pre_ruling_freeze")
    if row_id == "D14":
        if not isinstance(pre, dict) or set(pre) != {
                "binder_sha256", "row_record_sha256",
                "remainder_sha256"} or not all(
                _is_hash(v) for v in pre.values()):
            failures.add("d14_pre_ruling_freeze_missing", row_id,
                         path + "/pre_ruling_freeze")
            ok = False
        else:
            if pre["binder_sha256"] != envelope.get(
                    "supersedes_binder_sha256"):
                failures.add("d14_freeze_chain_mismatch", row_id,
                             path + "/pre_ruling_freeze/binder_sha256")
                ok = False
            prior_row = None
            if isinstance(prior_binder, dict):
                prior_rows = prior_binder.get("rows")
                if not isinstance(prior_rows, list):
                    prior_rows = []
                for candidate in prior_rows:
                    if isinstance(candidate, dict) and \
                            candidate.get("row_id") == "D14":
                        prior_row = candidate
            if prior_row is None:
                failures.add("d14_pre_ruling_freeze_missing", row_id,
                             path + "/pre_ruling_freeze")
                ok = False
            else:
                body = {k: v for k, v in prior_row.items()
                        if k != "row_record_sha256"}
                if _canonical_sha(body) != pre["row_record_sha256"]:
                    failures.add("d14_freeze_chain_mismatch", row_id,
                                 path + "/pre_ruling_freeze/"
                                        "row_record_sha256")
                    ok = False
                prior_remainder = prior_row.get("remainder")
                if not isinstance(prior_remainder, str):
                    prior_remainder = ""
                row_remainder = row.get("remainder")
                if not isinstance(row_remainder, str):
                    row_remainder = ""
                if _sha(prior_remainder.encode()) != \
                        pre["remainder_sha256"] or \
                        _sha(row_remainder.encode()) != \
                        pre["remainder_sha256"]:
                    failures.add("d14_remainder_changed", row_id,
                                 "rows/D14/remainder")
                    ok = False
            if pre["row_record_sha256"] not in exact_text:
                if row.get("row_record_sha256") in exact_text:
                    failures.add("d14_ruling_self_reference", row_id,
                                 path + "/exact_text")
                else:
                    failures.add("ruling_object_invalid", row_id,
                                 path + "/exact_text",
                                 observed="pre-ruling row hash")
                ok = False
    elif pre is not None:
        failures.add("unknown_field", row_id,
                     path + "/pre_ruling_freeze")
        ok = False
    # D04 closure.
    adopted = ruling.get("adopted_narrowing")
    if row_id == "D04":
        if not isinstance(adopted, dict) or set(adopted) != {
                "exact_text", "exact_text_sha256"}:
            failures.add("d04_adoption_missing", row_id,
                         path + "/adopted_narrowing")
            ok = False
        else:
            adopted_text = adopted.get("exact_text")
            if not isinstance(adopted_text, str):
                adopted_text = ""
            if adopted.get("exact_text_sha256") != \
                    _sha(adopted_text.encode()) or \
                    adopted.get("exact_text_sha256") not in related or \
                    record_bytes is None or \
                    adopted_text.encode() not in record_bytes:
                failures.add("d04_adopted_narrowing_unlinked", row_id,
                             path + "/adopted_narrowing")
                ok = False
            required = [r for r in evidence_results.values()
                        if r["required"]]
            if not required or not all(r["accepted"] for r in required):
                failures.add("d04_print_proof_missing", row_id,
                             "rows/D04/evidence")
                ok = False
    elif adopted is not None:
        failures.add("unknown_field", row_id,
                     path + "/adopted_narrowing")
        ok = False
    # D06 ruling object placement.
    if row_id == "D06":
        if not _check_d06_ruling(row, ruling, envelope,
                                 evidence_results, failures):
            ok = False
    elif d06_ruling is not None:
        failures.add("unknown_field", row_id, path + "/d06_ruling")
        ok = False
    return ok


def _can_close(row_id, binder_kind):
    """Whether this row policy can derive proven in this binder.

    D09 and D14 never close settlement, lane 734. Lane 520 and
    525 carry the lane 506 policy that D09 and D14 cannot close
    in full tonight. Lane 543 says the lane 535 baseline, proven
    16 and ruled 1, stands, which cannot hold beside that policy.
    This validator keeps the stricter row policy, failing closed:
    full proof beside D09 or D14 still derives the prior status
    and needs a ruling or stays blocking, so no version 3 binder
    proves those rows. Schema text must settle which source
    governs and when the policy expires before the S3 fixture
    builder bakes either count set in. That settlement is owed
    at S3 wiring and expires as a question there; loosening this
    in code without the schema settlement is forbidden.
    """
    if row_id in ("D09", "D14"):
        return False
    clear = CLEAR_PATH[row_id]
    if clear in ("held", "controls"):
        return True
    if clear in ("split", "live"):
        return binder_kind in ("live", "recheck")
    return binder_kind == "recheck"


def _derive_generic(row, evidence_results, ruling_valid, binder_kind,
                    failures):
    row_id = row["row_id"]
    required = [r for r in evidence_results.values() if r["required"]]
    optional_fail = [
        eid for eid, r in evidence_results.items()
        if not r["required"] and not r["traceability"]
        and not r["mechanical"]
        and r["item"].get("result") == "fail"
    ]
    contradictory = bool(optional_fail) and bool(required) and all(
        r["accepted"] for r in required)
    if contradictory:
        failures.add("contradictory_evidence_fail", row_id,
                     "rows/%s/evidence/%s" % (row_id, optional_fail[0]))
    all_accepted = bool(required) and all(
        r["accepted"] for r in required) and not contradictory
    before = row.get("status_before")
    if before not in ("violated", "unproven", "proven_narrow"):
        before = "unproven"
    remainder = row.get("remainder")
    if all_accepted and row_id in NARROW_ROWS and (
            before == "proven_narrow" or remainder is not None):
        status = "proven_narrow"
    elif all_accepted and _can_close(row_id, binder_kind):
        status = "proven"
    elif all_accepted and row_id in NARROW_ROWS:
        status = "proven_narrow"
    else:
        status = before
    if status == "proven" and remainder is None:
        disposition = "proven"
    elif status == "proven_narrow":
        recheck_pass = any(
            r["accepted"] and r["item"].get("source_kind") == "recheck"
            for r in required)
        if recheck_pass and remainder is None:
            disposition = "proven_narrow_rechecked"
        elif ruling_valid:
            disposition = "blocking"
        else:
            disposition = "blocking"
    elif ruling_valid and status in ("violated", "unproven") \
            and remainder is not None:
        disposition = "ruled_for_board"
    elif row_id == "D18" and binder_kind != "recheck" \
            and status in ("violated", "unproven"):
        disposition = "live_proof_pending_after_lift"
    else:
        disposition = "blocking"
    return status, disposition


def _derive_d06(row, evidence_results, ruling_valid, binder_kind,
                failures):
    """Lane 543 D06 derivation table. Returns status, disposition,
    display mark."""
    present = {}
    for eid, kind, required_for in D06_REQUIRED:
        result = evidence_results.get(eid)
        if result is None:
            failures.add("d06_required_evidence_missing", "D06",
                         "rows/D06/evidence", observed=eid)
        else:
            present[eid] = result
            item = result["item"]
            if item.get("source_kind") != kind or \
                    item.get("required_for") != required_for or \
                    not result["required"]:
                failures.add("field_type_invalid", "D06",
                             "rows/D06/evidence/%s/required_for" % eid,
                             observed=required_for)
    for eid, result in evidence_results.items():
        if result["required"] and eid not in dict(
                (e, None) for e in [x[0] for x in D06_REQUIRED]):
            failures.add("field_type_invalid", "D06",
                         "rows/D06/evidence/%s/required" % eid)
    accepted = {eid for eid, r in present.items() if r["accepted"]}
    core_ok = all(eid in accepted for eid in D06_CORE)
    e11 = present.get("D06-E11")
    e11_accepted = "D06-E11" in accepted
    ruling = row.get("ruling") or {}
    d06_ruling = ruling.get("d06_ruling") or {}
    wider = d06_ruling.get("gap_class") == "wider_than_audit_absence"
    # Frozen failure shape: routed rows, no model fact checks, and
    # no exact degraded kind, read from the held census judged field
    # where the producer publishes it.
    frozen_failure = False
    census = present.get("D06-E02", {}).get("extracted")
    if isinstance(census, dict):
        routed = census.get("routed_count", 0)
        ran = census.get("model_fact_checks_ran_count")
        kinds = census.get("exact_kind_counts")
        if routed and ran == 0 and not kinds:
            frozen_failure = True
    all_twelve = len(accepted) == 12
    if all_twelve and not frozen_failure:
        status = "proven_narrow"
        if binder_kind == "recheck" and row.get("remainder") is None:
            disposition = "proven_narrow_rechecked"
        else:
            disposition = "blocking"
        mark = "proven_narrow"
    elif frozen_failure or not core_ok:
        # Wider ruling covers class coverage only, where the only
        # failing items are the coverage items themselves.
        failing = {eid for eid in present if eid not in accepted}
        missing = {eid for eid, _, _ in D06_REQUIRED
                   if eid not in present}
        if ruling_valid and wider and not frozen_failure and \
                failing | missing <= {"D06-E05", "D06-E06", "D06-E11"}:
            status = "violated" if not core_ok else "unproven"
            disposition = "ruled_for_board"
            mark = "ruled"
        else:
            status = "violated"
            disposition = "blocking"
            mark = "violated"
    else:
        status = "unproven"
        mid = ("D06-E05", "D06-E06", "D06-E07", "D06-E08", "D06-E09")
        if any(eid not in accepted for eid in mid):
            failing = {eid for eid in present if eid not in accepted}
            missing = {eid for eid, _, _ in D06_REQUIRED
                       if eid not in present}
            if ruling_valid and wider and \
                    failing | missing <= {"D06-E05", "D06-E06",
                                          "D06-E11"}:
                disposition = "ruled_for_board"
                mark = "ruled"
            else:
                disposition = "blocking"
                mark = "unproven"
        elif e11 is None:
            disposition = "blocking"
            mark = "unproven"
        elif not e11_accepted:
            if ruling_valid and not wider:
                disposition = "ruled_for_board"
                mark = "ruled"
            elif ruling_valid and wider:
                disposition = "ruled_for_board"
                mark = "ruled"
            else:
                disposition = "blocking"
                mark = "unproven"
        else:
            status = "proven_narrow"
            disposition = "blocking"
            mark = "proven_narrow"
    # Every failing or missing required item is named in remainder.
    remainder = row.get("remainder")
    if isinstance(remainder, str):
        for eid, _, _ in D06_REQUIRED:
            if eid not in accepted and eid not in remainder:
                failures.add("disposition_mismatch", "D06",
                             "rows/D06/remainder", observed=eid)
    return status, disposition, mark


_INT_SLOT = r"(0|[1-9][0-9]*)"
_KINDS_SLOT = r"(none|unknown named|[a-z][a-z0-9_]*(?:, [a-z][a-z0-9_]*)*)"
_CLASSES_SLOT = (
    r"(none|(?:conflicting_evidence|disagreement|low_margin|"
    r"no_bet_against_pick|agreement_audit_sample)"
    r"(?:, (?:conflicting_evidence|disagreement|low_margin|"
    r"no_bet_against_pick|agreement_audit_sample))*)"
)


def _class_list(text):
    if text == "none":
        return []
    values = text.split(", ")
    if len(set(values)) != len(values):
        return None
    return values


def _audit_line_family(text):
    """Audit line family where the line is exact, else None.

    Count brackets inside the line are producer claims shape
    checked here; recomputing them from per-fixture rows is the
    recompute evaluator work, named as a limit. The family must
    still agree with the derived audit evidence state.
    """
    if text == AUDIT_LINE_DENOMINATOR_ZERO:
        return "not_covered"
    match = re.fullmatch(
        r"Audit not covered live\. Strong agreements " + _INT_SLOT
        + r", audit due 0, audit denominator " + _INT_SLOT
        + r", sampled 0 at rate 0\.10\. Synthetic and held seed "
          r"proof are mechanism evidence only\.", text)
    if match:
        return "not_covered" if match.group(1) == match.group(2) \
            else None
    match = re.fullmatch(
        r"Audit covered live\. Audit due " + _INT_SLOT
        + r", model-decided audit rows " + _INT_SLOT
        + r", event identifiers ([A-Za-z0-9][A-Za-z0-9_-]*"
          r"(?:, [A-Za-z0-9][A-Za-z0-9_-]*)*), seed provenance "
          r"present on each counted row\.", text)
    if match:
        due, decided = int(match.group(1)), int(match.group(2))
        ids = match.group(3).split(", ")
        if due >= 1 and 1 <= decided <= due and len(ids) == decided:
            return "covered"
        return None
    match = re.fullmatch(
        r"Audit present and uncovered\. Audit due " + _INT_SLOT
        + r", model-decided audit rows 0, degraded audit rows "
        + _INT_SLOT + r" with exact kinds " + _KINDS_SLOT + r"\.",
        text)
    if match:
        due, degraded = int(match.group(1)), int(match.group(2))
        if due >= 1 and 1 <= degraded <= due \
                and match.group(3) != "none":
            return "present_uncovered"
        return None
    return None


def _coverage_counts_ok(text):
    """Proven narrow coverage list recomputed, entry by entry.

    Each entry is "<class> <count> <identifier list>". Classes
    are unique, count equals the identifier list length and is
    at least one, and no identifier repeats inside one class.
    The same event may appear under two classes it triggered;
    duplication inside one class is the false claim. Parity
    with the ruled branch, which recomputes its coverage counts
    from the class lists in the line.
    """
    seen_classes = set()
    for entry in text.split("; "):
        match = re.fullmatch(
            r"(conflicting_evidence|disagreement|low_margin|"
            r"no_bet_against_pick|agreement_audit_sample) "
            + _INT_SLOT
            + r" ([A-Za-z0-9][A-Za-z0-9_-]*"
              r"(?:, [A-Za-z0-9][A-Za-z0-9_-]*)*)", entry)
        if not match:
            return False
        cls, count = match.group(1), int(match.group(2))
        identifiers = match.group(3).split(", ")
        if cls in seen_classes:
            return False
        seen_classes.add(cls)
        if count < 1 or count != len(identifiers):
            return False
        if len(set(identifiers)) != len(identifiers):
            return False
    return bool(seen_classes)


def _check_overall_words(row, envelope, derived_status, derived_mark,
                         evidence_results, failures):
    """Exact lane 526 template for the derived mark.

    The words must full-match the template rendering rebuilt from
    row and envelope fields. Any appended, prepended, or altered
    sentence refuses. Coverage counts recompute from the class
    lists in the line and the uncovered list must equal the ruling
    uncovered classes. Routed, decided, and degraded count
    brackets have no binder field to recompute from, so they are
    constrained integer and closed-vocabulary slots only; the
    recompute evaluator owns their truth, named as a limit.
    """
    extension = row.get("d06_extension")
    if not isinstance(extension, dict):
        return
    words = extension.get("overall_words")
    path = "rows/D06/d06_extension/overall_words"
    if not _nonempty(words):
        failures.add("field_type_invalid", "D06", path)
        return
    if B3_NOTE not in words:
        failures.add("d06_b3_note_missing", "D06", path)
        return
    generation = envelope.get("generation_id") or "none yet"
    head = ""
    if isinstance(envelope.get("head"), dict):
        head = envelope["head"].get("merged_commit") or ""
    e11_accepted = evidence_results.get(
        "D06-E11", {}).get("accepted", False)
    audit_slot = r"(Audit .+?\.)"
    ok = False
    if derived_mark == "violated":
        pattern = (
            r"D06 violated\. Judged generation "
            + re.escape(generation)
            + r" routed " + _INT_SLOT
            + r", model fact checks ran " + _INT_SLOT
            + r", model decided " + _INT_SLOT
            + r", degraded " + _INT_SLOT
            + r" with exact kinds " + _KINDS_SLOT
            + r", unavailable " + _INT_SLOT
            + r"\. Classes present and uncovered: "
            + _CLASSES_SLOT + r"\. " + audit_slot
            + r" Degraded fallback is not judge approval\. "
            + re.escape(B3_NOTE)
        )
        match = re.fullmatch(pattern, words)
        if match and _class_list(match.group(7)) is not None:
            family = _audit_line_family(match.group(8))
            ok = family in ("not_covered", "present_uncovered") \
                or (family == "covered" and e11_accepted)
    elif derived_mark == "unproven":
        failing = [eid for eid, _kind, _for in D06_REQUIRED
                   if not evidence_results.get(eid, {}).get("accepted")]
        missing = ", ".join(failing) if failing else "none"
        held = "pass" if evidence_results.get(
            "D06-E02", {}).get("accepted") else "missing named"
        pattern = (
            r"D06 unproven\. Mechanism merged and live synced at "
            r"head " + re.escape(head)
            + r", held census " + held
            + r", proof-run model-decided rows " + _INT_SLOT
            + r" covering " + _CLASSES_SLOT
            + r"\. Judged generation " + re.escape(generation)
            + r" routed " + _INT_SLOT
            + r", model decided " + _INT_SLOT
            + r", degraded " + _INT_SLOT
            + r" with exact kinds " + _KINDS_SLOT
            + r"\. Classes present and uncovered in the judged "
              r"generation: " + _CLASSES_SLOT
            + r"\. Missing for proven narrow: "
            + re.escape(missing) + r"\. " + audit_slot
            + r" Degraded fallback is not judge approval\. "
            + re.escape(B3_NOTE)
        )
        match = re.fullmatch(pattern, words)
        if match and _class_list(match.group(2)) is not None \
                and _class_list(match.group(7)) is not None:
            family = _audit_line_family(match.group(8))
            ok = family in ("not_covered", "present_uncovered") \
                or (family == "covered" and e11_accepted)
    elif derived_mark == "proven_narrow":
        coverage = (
            r"((?:conflicting_evidence|disagreement|low_margin|"
            r"no_bet_against_pick|agreement_audit_sample) "
            + _INT_SLOT
            + r" [A-Za-z0-9][A-Za-z0-9_-]*"
              r"(?:, [A-Za-z0-9][A-Za-z0-9_-]*)*"
              r"(?:; (?:conflicting_evidence|disagreement|"
              r"low_margin|no_bet_against_pick|"
              r"agreement_audit_sample) " + _INT_SLOT
            + r" [A-Za-z0-9][A-Za-z0-9_-]*"
              r"(?:, [A-Za-z0-9][A-Za-z0-9_-]*)*)*)"
        )
        pattern = (
            r"D06 proven narrow on judged generation "
            + re.escape(generation)
            + r" at merged head " + re.escape(head)
            + r"\. Routed " + _INT_SLOT
            + r", model fact checks ran " + _INT_SLOT
            + r", model decided " + _INT_SLOT
            + r", degraded " + _INT_SLOT
            + r" with exact kinds " + _KINDS_SLOT
            + r", unavailable " + _INT_SLOT
            + r"\. Every class present is covered live in this "
              r"generation: " + coverage + r"\. " + audit_slot
            + r" Degraded rows carry exact kinds and no approval "
              r"wording\. This proves judge invocation and "
              r"degraded naming on this generation only, not "
              r"accuracy, quota, cost, Kimi, launch, halt lift, "
              r"or tomorrow go\. " + re.escape(B3_NOTE)
        )
        match = re.fullmatch(pattern, words)
        if match:
            ok = _coverage_counts_ok(match.group(7)) \
                and _audit_line_family(
                    match.group(match.lastindex)) == "covered" \
                and e11_accepted
    elif derived_mark == "ruled":
        ruling = row.get("ruling") or {}
        d06_ruling = ruling.get("d06_ruling") or {}
        uncovered = d06_ruling.get("uncovered_classes") or []
        by_class = d06_ruling.get("downside_by_class")
        if isinstance(by_class, dict):
            downside_render = "; ".join(
                "%s: %s" % (cls, by_class.get(cls, ""))
                for cls in uncovered) + "."
        else:
            downside_render = d06_ruling.get("downside") or ""
        expiry = ruling.get("expiry_event") or ""
        if ruling.get("expiry_wat") is not None:
            expiry = "%s or %s" % (expiry, ruling["expiry_wat"])
        pattern = (
            r"D06 ruled, evidence status "
            + re.escape(derived_status)
            + r"\. Peter ruling recorded "
            + re.escape(ruling.get("recorded_at_wat") or "")
            + r", scope " + re.escape(ruling.get("scope") or "")
            + r", uncovered classes "
            + re.escape(", ".join(uncovered))
            + r", expiry " + re.escape(expiry)
            + r"\. Coverage line: present " + _CLASSES_SLOT
            + r" \(" + _INT_SLOT + r"\), covered "
            + _CLASSES_SLOT + r" \(" + _INT_SLOT
            + r"\), uncovered " + _CLASSES_SLOT
            + r" \(" + _INT_SLOT + r"\)\. " + audit_slot
            + r" Downside accepted: "
            + re.escape(downside_render)
            + r" This ruling does not prove a model ran, does not "
              r"make degraded fallback judge approval, does not "
              r"buy or prove Kimi, and does not lift the halt\. "
              r"Proof owed after expiry: "
            + re.escape(d06_ruling.get("proof_owed_after_expiry")
                        or "")
            + r" " + re.escape(B3_NOTE)
        )
        match = re.fullmatch(pattern, words)
        if match:
            present = _class_list(match.group(1))
            covered = _class_list(match.group(3))
            uncovered_words = _class_list(match.group(5))
            counts_ok = (
                present is not None and covered is not None
                and uncovered_words is not None
                and int(match.group(2)) == len(present)
                and int(match.group(4)) == len(covered)
                and int(match.group(6)) == len(uncovered_words)
                and uncovered_words == list(uncovered)
                and set(present) == set(covered) | set(uncovered)
                and not set(covered) & set(uncovered)
            )
            family = _audit_line_family(match.group(7))
            if uncovered == ["agreement_audit_sample"]:
                family_ok = family == "not_covered"
            else:
                family_ok = family in (
                    "not_covered", "present_uncovered")
            ok = counts_ok and family_ok and not e11_accepted
    if not ok:
        failures.add("d06_overall_words_mismatch", "D06", path)


def _empty_verdict(code, binder_schema, recomputed,
                   extra_fields=()):
    failures = _Failures()
    failures.add(code, None, "schema_version")
    for field in extra_fields:
        failures.add("field_type_invalid", None, field)
    return {
        "schema_version": VERDICT_SCHEMA,
        "binder_schema_version": binder_schema,
        "recomputed_binder_sha256": recomputed,
        "extractor_registry_version": EXTRACTOR_REGISTRY_VERSION,
        "structure_valid": False,
        "decision_ready": False,
        "present_rulings": False,
        "hard_gate_rows": [
            {"row_id": row_id, "pass": False, "failure_codes": [code]}
            for row_id in HARD_ROWS
        ],
        "status_counts": {"violated": 0, "unproven": 0,
                          "proven_narrow": 0, "proven": 0},
        "disposition_counts": {
            "proven": 0, "proven_narrow_rechecked": 0,
            "ruled_for_board": 0,
            "live_proof_pending_after_lift": 0, "blocking": 0},
        "row_verdicts": [],
        "failures": failures.sorted_items(),
    }


def validate_binder(binder_bytes, roots, matrix_source_bytes=None,
                    decision_record_bytes=None,
                    prior_binder_bytes=None,
                    expected_board_date=None, mode="decision",
                    extractors=None):
    """Judge one binder. Inputs are exact bytes and the two named
    roots run_folder and repository, validated at entry whether
    or not artefacts resolve, never a summary. Words, roles, and
    scope need visible content; invisible-only text proves no
    ruling. Returns the exact verdict object. Decision ready is
    not a lift and grants nothing."""
    failures = _Failures()
    roots_fields = _roots_failure_fields(roots)
    if not isinstance(binder_bytes, bytes):
        # Exact bytes only: a bytearray is a mutable copy shape,
        # never the artefact bytes themselves.
        return _empty_verdict("field_type_invalid", None, _sha(b""),
                              roots_fields)
    for field in roots_fields:
        failures.add("field_type_invalid", None, field)
    optional = []
    for name, value in (
            ("matrix_source_bytes", matrix_source_bytes),
            ("decision_record_bytes", decision_record_bytes),
            ("prior_binder_bytes", prior_binder_bytes)):
        if value is not None and not isinstance(value, bytes):
            failures.add("field_type_invalid", None, name)
            value = None
        optional.append(value)
    (matrix_source_bytes, decision_record_bytes,
     prior_binder_bytes) = optional
    try:
        binder = _strict_parse(binder_bytes)
    except _ParseRefusal as refusal:
        return _empty_verdict(refusal.code, None,
                                  _sha(binder_bytes), roots_fields)
    if not isinstance(binder, dict):
        return _empty_verdict("field_type_invalid", None,
                              _sha(binder_bytes), roots_fields)
    body = {k: v for k, v in binder.items() if k != "binder_sha256"}
    try:
        recomputed = _canonical_sha(body)
    except (TypeError, ValueError):
        recomputed = _sha(binder_bytes)
    # Version gate before any row is judged.
    if "schema_version" not in binder:
        return _empty_verdict("missing_field", None, recomputed,
                              roots_fields)
    if not isinstance(binder["schema_version"], str):
        return _empty_verdict("field_type_invalid", None,
                              recomputed, roots_fields)
    if binder["schema_version"] != BINDER_SCHEMA:
        return _empty_verdict(
            "schema_version_unsupported_for_decision",
            binder["schema_version"], recomputed, roots_fields)
    _exact_fields(binder, ENVELOPE_FIELDS, None, "", failures)
    if expected_board_date is not None and \
            binder.get("board_date") != expected_board_date:
        failures.add("board_date_mismatch", None, "board_date",
                     observed=binder.get("board_date"))
    if not isinstance(binder.get("board_date"), str):
        failures.add("field_type_invalid", None, "board_date")
    generation_id = binder.get("generation_id")
    if generation_id is not None and not _nonempty(generation_id):
        failures.add("field_type_invalid", None, "generation_id")
    binder_kind = binder.get("generation_kind")
    _enum(binder_kind, ("held", "live", "recheck"), None,
          "generation_kind", failures)
    frozen_at = _timestamp(binder.get("frozen_at_wat"))
    if frozen_at is None:
        failures.add("field_type_invalid", None, "frozen_at_wat")
    matrix_source = binder.get("matrix_source")
    if _exact_fields(matrix_source, {"path", "sha256"}, None,
                     "matrix_source", failures):
        if not _nonempty(matrix_source.get("path")):
            failures.add("artefact_root_escape", None,
                         "matrix_source/path")
        elif Path(matrix_source["path"]).is_absolute() or \
                ".." in Path(matrix_source["path"]).parts:
            failures.add("artefact_root_escape", None,
                         "matrix_source/path")
        if not _is_hash(matrix_source.get("sha256")):
            failures.add("field_type_invalid", None,
                         "matrix_source/sha256")
        elif matrix_source_bytes is None or \
                _sha(matrix_source_bytes) != matrix_source["sha256"]:
            failures.add("artefact_hash_mismatch", None,
                         "matrix_source/sha256")
    head = binder.get("head")
    if _exact_fields(head, HEAD_FIELDS, None, "head", failures):
        for field in ("merged_commit", "tree_sha", "origin_commit"):
            if not _is_commit(head.get(field)):
                failures.add("field_type_invalid", None,
                             "head/" + field)
        if _is_commit(head.get("merged_commit")) and \
                _is_commit(head.get("origin_commit")) and \
                head["merged_commit"] != head["origin_commit"]:
            failures.add("origin_mismatch", "D13",
                         "head/origin_commit")
        readback = _timestamp(head.get("origin_readback_at_wat"))
        if readback is None or (frozen_at is not None
                                and readback > frozen_at):
            failures.add("field_type_invalid", None,
                         "head/origin_readback_at_wat")
        for field in ("live_sync_proof_sha256",
                      "exact_suite_record_sha256"):
            if not _is_hash(head.get(field)):
                failures.add("field_type_invalid", None,
                             "head/" + field)
    if not _is_hash(binder.get("artefact_inventory_sha256")):
        failures.add("field_type_invalid", None,
                     "artefact_inventory_sha256")
    if not _is_hash(binder.get("binder_sha256")):
        failures.add("field_type_invalid", None, "binder_sha256")
    elif binder["binder_sha256"] != recomputed:
        failures.add("binder_hash_mismatch", None, "binder_sha256")
    for field in ("created_by_role", "reviewer_role"):
        if not _role_ok(binder.get(field)):
            failures.add("field_type_invalid", None, field)
    if binder.get("created_by_role") == binder.get("reviewer_role"):
        failures.add("maker_equals_reviewer", None, "reviewer_role")
    # Supersede chain.
    supersedes = binder.get("supersedes_binder_sha256")
    prior_binder = None
    if supersedes is not None and not _is_hash(supersedes):
        failures.add("field_type_invalid", None,
                     "supersedes_binder_sha256")
    if supersedes is None and prior_binder_bytes is not None:
        failures.add("supersede_chain_mismatch", None,
                     "supersedes_binder_sha256")
    if supersedes is not None and prior_binder_bytes is None:
        failures.add("supersede_chain_mismatch", None,
                     "supersedes_binder_sha256")
    if prior_binder_bytes is not None:
        try:
            prior_binder = _strict_parse(prior_binder_bytes)
        except _ParseRefusal:
            prior_binder = None
        if isinstance(prior_binder, dict):
            prior_body = {k: v for k, v in prior_binder.items()
                          if k != "binder_sha256"}
            if _canonical_sha(prior_body) != supersedes:
                failures.add("supersede_chain_mismatch", None,
                             "supersedes_binder_sha256")
        elif supersedes is not None:
            failures.add("supersede_chain_mismatch", None,
                         "supersedes_binder_sha256")
    # Counts structure.
    counts = binder.get("counts")
    if _exact_fields(counts, {"status", "disposition"}, None,
                     "counts", failures):
        _exact_fields(counts.get("status"),
                      {"violated", "unproven", "proven_narrow",
                       "proven"}, None, "counts/status", failures)
        _exact_fields(counts.get("disposition"),
                      {"proven", "proven_narrow_rechecked",
                       "ruled_for_board",
                       "live_proof_pending_after_lift", "blocking"},
                      None, "counts/disposition", failures)
        for section in ("status", "disposition"):
            values = counts.get(section)
            if isinstance(values, dict):
                for field, value in values.items():
                    if not isinstance(value, int) or \
                            isinstance(value, bool) or value < 0:
                        failures.add(
                            "field_type_invalid", None,
                            "counts/%s/%s" % (section, field))
    # Rows shape and order.
    rows = binder.get("rows")
    if not isinstance(rows, list):
        failures.add("field_type_invalid", None, "rows")
        rows = []
    row_ids = [r.get("row_id") if isinstance(r, dict) else None
               for r in rows]
    for row_id in ROW_IDS:
        if row_ids.count(row_id) == 0:
            failures.add("row_missing", row_id, "rows",
                         observed=row_id)
        elif row_ids.count(row_id) > 1:
            failures.add("row_duplicate", row_id, "rows",
                         observed=row_id)
    for row_id in row_ids:
        if row_id not in ROW_IDS:
            failures.add("row_unknown",
                         row_id if isinstance(row_id, str) else None,
                         "rows", observed=row_id)
    known = [r for r in row_ids if r in ROW_IDS]
    if known != sorted(set(known)) or (
            len(known) == 20 and known != list(ROW_IDS)):
        failures.add("row_order_invalid", None, "rows")
    # Inventory recomputation.
    entries = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        evidence = row.get("evidence")
        if not isinstance(evidence, list):
            continue
        for item in evidence:
            if not isinstance(item, dict):
                continue
            if not isinstance(item.get("artefact_root"), str) or \
                    not isinstance(item.get("artefact_path"), str):
                failures.add("field_type_invalid",
                             row.get("row_id"),
                             "artefact_inventory_sha256")
                continue
            key = (item.get("artefact_root"), item.get("artefact_path"))
            entry = {
                "artefact_root": item.get("artefact_root"),
                "artefact_path": item.get("artefact_path"),
                "artefact_bytes": item.get("artefact_bytes"),
                "artefact_sha256": item.get("artefact_sha256"),
            }
            if key in entries and entries[key] != entry:
                failures.add("inventory_entry_conflict",
                             row.get("row_id"),
                             "artefact_inventory_sha256")
            entries[key] = entry
    if isinstance(matrix_source, dict) and \
            isinstance(matrix_source.get("path"), str) and \
            matrix_source_bytes is not None:
        key = ("run_folder", matrix_source.get("path"))
        entry = {
            "artefact_root": "run_folder",
            "artefact_path": matrix_source.get("path"),
            "artefact_bytes": len(matrix_source_bytes),
            "artefact_sha256": matrix_source.get("sha256"),
        }
        if key in entries and entries[key] != entry:
            failures.add("inventory_entry_conflict", None,
                         "artefact_inventory_sha256")
        entries[key] = entry
    try:
        inventory = [entries[k] for k in sorted(
            entries, key=lambda k: (str(k[0]), str(k[1])))]
        if _canonical_sha(inventory) != binder.get(
                "artefact_inventory_sha256"):
            failures.add("inventory_hash_mismatch", None,
                         "artefact_inventory_sha256")
    except (TypeError, ValueError):
        failures.add("inventory_hash_mismatch", None,
                     "artefact_inventory_sha256")
    # Per-row derivation.
    row_verdicts = []
    derived = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("row_id") not in ROW_IDS:
            continue
        row_id = row["row_id"]
        if row_id in derived:
            continue
        path = "rows/%s" % row_id
        _exact_fields(row, ROW_FIELDS, row_id, path, failures)
        if not _nonempty(row.get("label_only")):
            failures.add("field_type_invalid", row_id,
                         path + "/label_only")
        if row.get("label_is_directive") is not False:
            failures.add("field_type_invalid", row_id,
                         path + "/label_is_directive")
        source = row.get("directive_source")
        if _exact_fields(source, {"registry_ref", "verbatim_status",
                                  "verbatim_text_sha256"}, row_id,
                         path + "/directive_source", failures):
            if not _nonempty(source.get("registry_ref")):
                failures.add("field_type_invalid", row_id,
                             path + "/directive_source/registry_ref")
            verbatim = source.get("verbatim_status")
            _enum(verbatim, ("exact", "partial", "unknown"), row_id,
                  path + "/directive_source/verbatim_status", failures)
            digest = source.get("verbatim_text_sha256")
            if verbatim == "exact" and not _is_hash(digest):
                failures.add("field_type_invalid", row_id,
                             path + "/directive_source/"
                                    "verbatim_text_sha256")
            if verbatim == "unknown" and digest is not None:
                failures.add("field_type_invalid", row_id,
                             path + "/directive_source/"
                                    "verbatim_text_sha256")
            if verbatim == "partial" and digest is not None and \
                    not _is_hash(digest):
                failures.add("field_type_invalid", row_id,
                             path + "/directive_source/"
                                    "verbatim_text_sha256")
        _enum(row.get("status_before"),
              ("violated", "unproven", "proven_narrow"), row_id,
              path + "/status_before", failures)
        _enum(row.get("status_after"),
              ("violated", "unproven", "proven_narrow", "proven"),
              row_id, path + "/status_after", failures)
        if row.get("clear_path") != CLEAR_PATH[row_id]:
            failures.add("field_type_invalid", row_id,
                         path + "/clear_path",
                         observed=CLEAR_PATH[row_id])
        remainder = row.get("remainder")
        if remainder is not None and not _nonempty(remainder):
            failures.add("field_type_invalid", row_id,
                         path + "/remainder")
        _enum(row.get("ship_disposition"),
              ("proven", "proven_narrow_rechecked", "ruled_for_board",
               "live_proof_pending_after_lift", "blocking"),
              row_id, path + "/ship_disposition", failures)
        if not _nonempty(row.get("decision_reason")):
            failures.add("field_type_invalid", row_id,
                         path + "/decision_reason")
        extension = row.get("d06_extension")
        if row_id == "D06":
            if extension is None:
                failures.add("field_type_invalid", row_id,
                             path + "/d06_extension")
            elif _exact_fields(extension, D06_EXTENSION_FIELDS,
                               row_id, path + "/d06_extension",
                               failures):
                _enum(extension.get("display_mark"),
                      ("violated", "unproven", "proven_narrow",
                       "ruled"), row_id,
                      path + "/d06_extension/display_mark", failures)
                _enum(extension.get("standard_applied"),
                      ("option_c_present_class", "lane_227_whole",
                       "lane_459_whole",
                       "peter_ruling_sets_standard_aside"), row_id,
                      path + "/d06_extension/standard_applied",
                      failures)
                if extension.get("standard_applied") == \
                        "option_c_present_class" and \
                        extension.get("standard_set_aside") is not None:
                    failures.add(
                        "field_type_invalid", row_id,
                        path + "/d06_extension/standard_set_aside")
        elif extension is not None:
            failures.add("unknown_field", row_id,
                         path + "/d06_extension")
        row_body = {k: v for k, v in row.items()
                    if k != "row_record_sha256"}
        if not _is_hash(row.get("row_record_sha256")):
            failures.add("field_type_invalid", row_id,
                         path + "/row_record_sha256")
        elif _canonical_sha(row_body) != row["row_record_sha256"]:
            failures.add("row_record_hash_mismatch", row_id,
                         path + "/row_record_sha256")
        evidence_results = _check_evidence(
            row, binder, roots, extractors, failures)
        ruling_valid = _check_ruling(
            row, binder, decision_record_bytes, prior_binder,
            evidence_results, failures)
        if row_id == "D06":
            status, disposition, mark = _derive_d06(
                row, evidence_results, ruling_valid, binder_kind,
                failures)
            e11_accepted = evidence_results.get(
                "D06-E11", {}).get("accepted", False)
            recorded_mark = (extension or {}).get("display_mark") \
                if isinstance(extension, dict) else None
            if (row.get("status_after") == "proven_narrow"
                    or recorded_mark == "proven_narrow") and \
                    not e11_accepted:
                failures.add("d06_proven_narrow_without_audit_live",
                             row_id,
                             path + "/d06_extension/display_mark")
            if recorded_mark is not None and recorded_mark != mark:
                failures.add("disposition_mismatch", row_id,
                             path + "/d06_extension/display_mark",
                             observed=mark)
            _check_overall_words(row, binder, status, mark,
                             evidence_results, failures)
        else:
            status, disposition = _derive_generic(
                row, evidence_results, ruling_valid, binder_kind,
                failures)
            mark = None
        if ruling_valid and disposition in (
                "proven", "proven_narrow_rechecked"):
            failures.add("ruling_object_invalid", row_id,
                         path + "/ruling", observed="redundant ruling")
            disposition = "blocking"
        if row.get("status_after") != status:
            failures.add("status_moved_without_evidence", row_id,
                         path + "/status_after", observed=status)
        if row.get("ship_disposition") != disposition:
            if row.get("ship_disposition") == \
                    "live_proof_pending_after_lift" and row_id != "D18":
                failures.add("live_pending_not_allowed", row_id,
                             path + "/ship_disposition",
                             observed=disposition)
            else:
                failures.add("disposition_mismatch", row_id,
                             path + "/ship_disposition",
                             observed=disposition)
        if remainder is None and disposition not in (
                "proven", "proven_narrow_rechecked"):
            failures.add("field_type_invalid", row_id,
                         path + "/remainder")
        derived[row_id] = (status, disposition)
        row_verdicts.append({
            "row_id": row_id,
            "derived_status_after": status,
            "derived_disposition": disposition,
            "mechanical_pass_evidence_ids": sorted(
                eid for eid, r in evidence_results.items()
                if r["mechanical"]),
            "attested_evidence_ids": sorted(
                eid for eid, r in evidence_results.items()
                if r["attested"] and r["mechanical"]),
            "failure_codes": [],
        })
    row_verdicts.sort(key=lambda r: r["row_id"])
    # Hard gate first in meaning: D06 ruling recorded under a failed
    # hard gate in this same freeze derives blocking and is named.
    hard_gate_rows = []
    hard_pass = {}
    rows_by_id = {r["row_id"]: r for r in rows
                  if isinstance(r, dict) and r.get("row_id") in ROW_IDS}
    for row_id in HARD_ROWS:
        status, disposition = derived.get(row_id, ("unproven",
                                                   "blocking"))
        row = rows_by_id.get(row_id, {})
        passed = (
            status == "proven" and disposition == "proven"
            and row.get("remainder") is None
            and row.get("ruling") is None
            and not failures.codes_for(row_id)
        )
        hard_pass[row_id] = passed
        hard_gate_rows.append({
            "row_id": row_id, "pass": passed,
            "failure_codes": failures.codes_for(row_id),
        })
    hard_gate_passed = all(hard_pass.values())
    if not hard_gate_passed:
        d06_row = rows_by_id.get("D06", {})
        d06_ruling = d06_row.get("ruling")
        if isinstance(d06_ruling, dict):
            recorded = _timestamp(d06_ruling.get("recorded_at_wat"))
            prior_frozen = None
            if isinstance(prior_binder, dict):
                prior_frozen = _timestamp(
                    prior_binder.get("frozen_at_wat"))
            # Recorded in this freeze where no prior freeze precedes
            # the recording, or recording sits after the prior freeze.
            if prior_frozen is None or (
                    recorded is not None and recorded > prior_frozen):
                failures.add(
                    "d06_ruling_presented_under_failed_hard_gate",
                    "D06", "rows/D06/ruling/recorded_at_wat")
        # Any ruled disposition derives blocking under a failed hard
        # gate; recorded claims then mismatch by name.
        for verdict_row in row_verdicts:
            if verdict_row["derived_disposition"] == "ruled_for_board":
                verdict_row["derived_disposition"] = "blocking"
                derived[verdict_row["row_id"]] = (
                    derived[verdict_row["row_id"]][0], "blocking")
                recorded_row = rows_by_id.get(verdict_row["row_id"], {})
                if recorded_row.get("ship_disposition") == \
                        "ruled_for_board":
                    failures.add(
                        "disposition_mismatch", verdict_row["row_id"],
                        "rows/%s/ship_disposition"
                        % verdict_row["row_id"], observed="blocking")
    # Derived counts.
    status_counts = {"violated": 0, "unproven": 0,
                     "proven_narrow": 0, "proven": 0}
    disposition_counts = {
        "proven": 0, "proven_narrow_rechecked": 0,
        "ruled_for_board": 0, "live_proof_pending_after_lift": 0,
        "blocking": 0}
    for status, disposition in derived.values():
        status_counts[status] += 1
        disposition_counts[disposition] += 1
    if isinstance(counts, dict):
        differing = sorted(
            row_id for row_id, (status, disposition) in derived.items()
            if rows_by_id.get(row_id, {}).get("status_after") != status
            or rows_by_id.get(row_id, {}).get("ship_disposition")
            != disposition)
        if counts.get("status") != status_counts or \
                counts.get("disposition") != disposition_counts:
            if not differing and isinstance(
                    counts.get("status"), dict) and (
                    counts["status"].get("proven", 0)
                    > status_counts["proven"]):
                # A ruled row counted as proven names the ruled
                # rows, lane 535 case 5.
                differing = sorted(
                    row_id for row_id, (_s, d) in derived.items()
                    if d == "ruled_for_board")
            failures.add("counts_mismatch", None, "counts",
                         observed=differing)
    for verdict_row in row_verdicts:
        verdict_row["failure_codes"] = failures.codes_for(
            verdict_row["row_id"])
    for gate_row in hard_gate_rows:
        gate_row["failure_codes"] = failures.codes_for(
            gate_row["row_id"])
        if gate_row["failure_codes"]:
            gate_row["pass"] = False
    hard_gate_passed = all(g["pass"] for g in hard_gate_rows)
    structure_valid = not any(
        f["code"] in STRUCTURAL_CODES for f in failures.items)
    allowed = ("proven", "proven_narrow_rechecked", "ruled_for_board")
    decision_ready = bool(
        structure_valid and hard_gate_passed and not failures.items
        and len(derived) == 20
        and all(d in allowed or (
            row_id == "D18"
            and d == "live_proof_pending_after_lift")
            for row_id, (_s, d) in derived.items())
    )
    # present_rulings definition, lane 525 and lane 535 control C0:
    # true only while a row still needs a ruling. The hard gate
    # passes first, no failure stands, and a non-D18 row derives
    # blocking for want of a ruling. A clean binder whose needed
    # rulings are already recorded presents nothing, and any
    # failure, structure fault, or invalid ruling presents nothing.
    needs_ruling = any(
        d == "blocking" and row_id != "D18"
        for row_id, (_s, d) in derived.items())
    present_rulings = bool(
        hard_gate_passed and not failures.items and needs_ruling)
    return {
        "schema_version": VERDICT_SCHEMA,
        "binder_schema_version": binder["schema_version"],
        "recomputed_binder_sha256": recomputed,
        "extractor_registry_version": EXTRACTOR_REGISTRY_VERSION,
        "structure_valid": structure_valid,
        "decision_ready": decision_ready,
        "present_rulings": present_rulings,
        "hard_gate_rows": hard_gate_rows,
        "status_counts": status_counts,
        "disposition_counts": disposition_counts,
        "row_verdicts": row_verdicts,
        "failures": failures.sorted_items(),
    }


def main(argv=None):
    """Wrapper: read named paths, print verdict JSON. Exit 0 where
    decision ready, 1 where judged and not ready, 2 on refusal
    shapes. No exit code is a lift or a permission."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Validate one matrix binder version 3 from bytes.")
    parser.add_argument("binder")
    parser.add_argument("--run-folder", required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--matrix-source")
    parser.add_argument("--decision-record")
    parser.add_argument("--prior-binder")
    parser.add_argument("--expected-board-date")
    parser.add_argument("--mode", default="decision")
    args = parser.parse_args(argv)

    def read(path):
        return Path(path).read_bytes() if path else None

    verdict = validate_binder(
        Path(args.binder).read_bytes(),
        {"run_folder": args.run_folder,
         "repository": args.repository},
        matrix_source_bytes=read(args.matrix_source),
        decision_record_bytes=read(args.decision_record),
        prior_binder_bytes=read(args.prior_binder),
        expected_board_date=args.expected_board_date,
        mode=args.mode,
    )
    print(json.dumps(verdict, indent=2, sort_keys=True))
    if verdict["decision_ready"]:
        return 0
    if not verdict["structure_valid"]:
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
