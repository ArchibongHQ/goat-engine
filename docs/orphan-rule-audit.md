# Orphan rule audit and coordinator fidelity

Date: 25 December 2026, Nigerian time. Solution S4 from Peter's
14:42 directive: "Proffer Solutions and Fix all these 6 issues and
other issues permanently." Cause 4 was parallel lanes drifting into
invented rules with no single accountable owner.

## The rule

Every enforced cap, filter, demotion, watchlist move, gate, fence,
threshold and exclusion reason in shipped code traces to a directive
registry row that is a Peter directive or a Peter decision, carrying
his exact words, date and scope. A lane choice may explain ranking,
logging, printing or labelling. It never authorises a rule, and it
never becomes a rule by surviving in code. A provisional value is
not a Peter approved gate. An unmapped rule blocks merge and goes to
Peter as one decision packet per rule: keep, narrow, or remove, with
the effect of each and a recommendation. The coordinator never
clears a block by relabelling it.

Annotation, on the rule line or within three lines above it:

    # rule-map: D05 effect=finality
    # rule-map: D09 effect=rank

A line that is not a rule declares itself with a checkable reason and
is listed in the packet for review, never silently dropped:

    # rule-map: none-not-a-rule effect=log reason=counts printed rows

Run it on a diff before merge and on named code surfaces at ship:

    python3 files/orphan_rule_audit.py --registry <registry.json> \
        --diff <change.diff>
    python3 files/orphan_rule_audit.py --registry <registry.json> \
        --path files/slip_builder.py --path files/leg_parity.py

The diff scan is the merge gate: only added lines are judged, so a
lane answers for the rules it introduces. The named surface scan is
a census of legacy rules still owing a mapping. On 25 December 2026
it counted 557 unmapped rule bearing lines in the slip builder
alone, docstring and constant lines included. That count is the annotation programme owed before
the surface scan can gate shipping, and it is named here so nobody
quotes the diff gate as whole tree proof.

Exit 1 means merge is blocked. The packet names each block with file,
line, reason and the exact decision Peter owes. Clearing a block
takes a recorded Peter decision in the decision log, or removal of
the rule. Nothing else clears it.

## Decision log schema

One log, two kinds of entry, never mixed. Peter entries and lane
choices sit in the same file with different kinds, so a reader can
always tell whose word a rule rests on.

Peter directive or Peter decision entry: id, kind, date_wat, scope,
exact_words, and superseded_by or supersedes where a later ruling
replaces an earlier one. A summary never substitutes for exact
words. An entry without exact words fails validation.

Lane choice entry: id, kind lane_choice, date_wat, scope, owner,
review_date. It must not claim rule authority. Validation rejects a
lane choice with authorises_rule set, an unknown superseded target,
and a superseded chain that cycles.

Provisional entries may exist in the registry to name a value under
test. A rule mapped to a provisional row blocks. Promotion of a
provisional value to a gate takes a Peter decision entry, not a
rename.

## Coordinator fidelity checklist

The coordinator owns fidelity of the whole. Lanes own slices. Before
reporting any lane result to Peter, the coordinator checks the
artefact, not the lane claim:

1. The brief quoted the registry row verbatim. A summary in the
   brief is labelled non-authoritative and never decides scope.
2. The diff passed the orphan rule audit, or every block sits in a
   Peter decision packet with keep, narrow, remove and a
   recommendation.
3. Done means caller trace, artefact field and board reflection.
   Present, merged and shadow are named as those stages only.
4. Counts in the report were recounted from the artefact by the
   coordinator or an independent reviewer, with the file named.
5. Recorded, built, merged, live, delivered and proven are stated
   separately. Fixed, permanent and live each carry an evidence
   link or are not claimed.
6. Any cap, filter, demotion, watchlist move or gate in the diff
   that the registry does not name is an invented rule until Peter
   rules. Sensible is not a source.
7. A finished lane is replaced only by work that closes a matrix
   row, reviews a row fix, or unblocks a named dependency.
8. After compaction or restart, the coordinator rereads the saved
   plan, the registry rows and the compliance matrix, checks done
   work against artefacts, then continues. The summary is an
   interpretation, never the directive.

## Eight issue ownership, 25 December 2026 halt

One accountable coordinator owns the gate across all eight. Each
issue has one named lane owner. No issue closes on a lane claim: it
closes when the fix is merged, live where applicable, reflected on
the board artefact where board visible, replayed against the bad
day, and recorded. Peter lift is required before anything ships.

| Issue | Owner lane | Closeout proof owed |
| --- | --- | --- |
| 1. Three odds and Enhanced, signup depends on it | Lane 212 | Lawful pool reaches the slip, Free Trial code path, replay of 23, 24 and 25 December candidate sets |
| 2. Arbiter reconciliation and finality | Lane 213, repair lane 229 | Every choice traced to selection or named exclusion, signed final reaches slips, reader surface agrees |
| 3. Judge transport | Lane 214 | Routed judgement on trigger fixtures, verdict in Arbiter record, fallback named degraded only |
| 4. Suite gate, booking and delivery held | Lane 207 | Exact head suite green, booking path proven without sending, codes stay zero until Peter lift |
| 5. Expected goals and rate field consumption | Lane 215, repair lane 230 | Accepted, joined and consumed above zero with mutation control, or exact unavailable per side |
| 6. Push and live sync | Lane 216 packet, coordinator executes | Origin equals local head, live sync hash proof, health output shown |
| 7. Twenty-four December scoring and settlement | Lane 217 | Grading merged through gates, one tracker row, settlement after settled legs, idempotency |
| 8. Launch proof | Lane 218 packet, lane 219 nightly | Nightly both modes, three automatic boards, buy packets at exact checkout, no purchase without Peter word |

## Replay cases that stay in the gate

These invented rules shipped or nearly shipped. Each is a test in
files/tests/test_orphan_rule_audit.py and must keep blocking:
league below floor fence excluding Algeria Ligue 2 legs, audit
NOT_SUPPORTED label fencing signed Arbiter finals, maximum two legs
per league, captcha stop rule, funnel census provisional gate.
Mapped Arbiter finality must keep passing. A change that lets any
replay case pass without a recorded Peter decision is a regression,
not a relaxation.
