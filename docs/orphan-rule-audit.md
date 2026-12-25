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

Annotation binds the next statement only, or the next named number
of code lines when lines=N is stated, at most ten code lines. It
never binds by distance across filler code, including a completed
multiline statement, and every identifier in the list is judged
before any warn or pass returns. A Peter row annotation states an
effect from the closed Peter effect vocabulary, and the effect word
must be named in the row scope or exact words, or carry a named
reviewer acceptance on the annotation. An effect the row does not
name is a relevance block in the Peter decision packet, never a
silent pass:

    # rule-map: D05 effect=finality
    # rule-map: D09 effect=rank lines=2

Detection is structural as well as verbal. Slice caps in every
bound shape, nested islice, numeric comparison fences whose block
continues, breaks, returns, raises, drops, collects or empties a
collection, boolean assignment and conditional expressions carrying
a numeric comparison, eligibility names in conditions, discard and
remove calls, ban and disallow calls, comprehension filters, config
numeric limits with snake case, camel case or hyphen keys, quota,
ban, reject, cutoff and the other rule words all judge. A condition
with a rule word or numeric comparison is judged with its following
block, including a condition spanning lines, and an added enforcing
body under an existing context condition judges that condition, so
a fence split across lines or introduced one body line at a time
cannot hide. Ordinary maths on named values, capture and aggregate
names, printing and label assignment do not judge. A label string
assigned to a label name enforces nothing; an exclusion reason in
an append or return still judges. Docstring and comment prose in Python surfaces is
skipped, while string exclusion reasons in code still judge.
Prose files are not judged. Config files are.

The registry input is the S1 directive registry file itself. The
adapter in the checker turns only a verbatim exact row into a Peter
row, carrying exact_peter_words, the structured date_iso and scope.
A partial or unknown row loads as a named non-authorising entry, so
a rule mapped to one blocks as verbatim_not_exact: a fragment or
recorded substance never authorises a rule. Entries already
carrying id, kind, date_wat and scope, plus exact_words for Peter
rows and owner and review_date for lane choice and provisional
rows, are also accepted. Kind is required and must be known. A
duplicate identifier, an unknown registry shape, an empty registry,
a Peter row below the meaningful floors for scope and exact words,
a date with any suffix, and a future date all refuse. The gate line
pins the registry path and its sha256; the checker prints the hash
it judged against and refuses a mismatch, so a hand-made row set
cannot quietly stand in for the pinned registry. Removing a
rule-map annotation in a diff rejudges every code line it bound,
so provenance cannot be deleted while the rule stays.

A line that is not a rule declares itself only with a checkable
reason of at least three words and a named reviewer acceptance.
Without the reviewer it blocks pending review. It is listed in the
packet, never silently dropped:

    # rule-map: none-not-a-rule effect=log reviewer=lane256 reason=counts printed rows only

A lane choice effect vocabulary is closed: rank, ranking, log,
logging, print, printing, label, labelling and labeling warn.
Every other effect word, known or unknown, blocks for a lane
choice. Warnings fail the merge gate by default. The allow-warn
flag exists for census reporting only and the merge caller must
never pass it.

Run it on a diff before merge and on named code surfaces at ship.
The registry is required in diff, base and path modes. An empty
diff is named no change judged and refused unless the caller
explicitly allows it for a branch with no commits. Missing or
malformed files exit 2 with the path named, never a traceback:

    python3 files/orphan_rule_audit.py --registry <registry.json> \
        --diff <change.diff>
    python3 files/orphan_rule_audit.py --registry <registry.json> \
        --path files/slip_builder.py --path files/leg_parity.py

Pre-merge caller mode generates the diff itself from merge base to
exact head, refuses when git cannot produce the diff, supplies the
S1 validated registry, fails on warns, and prints the packet as
the Peter decision packet, keep, narrow or remove per block with
recommendation and downside named by the coordinator. Clearing a
block takes a recorded Peter decision with exact words, date and
scope, or removal. The local gate step to add in the serialised
train, once the S1 registry has landed, is one run line in
scripts/local-ci-gate.sh beside weaken-scan:

    run orphan-rule-audit python3 files/orphan_rule_audit.py \
        --registry docs/directive-registry.json \
        --registry-sha256 <hash recorded when the registry lands> \
        --base "$BASE" --head HEAD

Until that step lands in the gate script and the S1 registry is on
main, no production caller runs this checker. Checker built and
caller mode built are not checker consumed, and cause 4 is not
closed. Manifest truth follows the real caller: the module stays
out of files/gate_modules_manifest.json while no pipeline or gate
caller executes it. When the gate step lands executing it as a
gate script, it joins core modules with a why sentence, expected
52 core plus 341 import closure, 393 unique names, recounted by
name from the integrated tree and never forced to the remembered
total. If a core module imports it instead, it joins import
closure with the importer named, 51 plus 342, same total,
different truth.

The diff scan is the proposed merge gate: added rule statements
are judged, plus a following rule whose mapping was removed, so a
lane answers for the rules it introduces and for provenance it
deletes. Skipped by path are exactly: the audit module itself,
prose files ending md, rst, txt or adoc, and, unless include-tests
is passed, the named replay test file. Include-tests still skips
the audit module and prose. Production helpers under a tests path
and a copied module under another path still judge. The named
surface scan is a census of legacy rules still owing a mapping.
On 25 December 2026 the first count was 557 unmapped rule bearing
lines in the slip builder alone, docstring lines included. After
the lane 264 repair, prose skipping and structural detection
recount the same main slip builder at 488 unmapped findings, all
block, by scan_text with an empty registry. After the lane 295
structural repair the same recount is 512 detector findings. That
count is detector findings, never 512 proven invented rules: it
mixes real legacy rules with naming noise the annotation programme
must judge line by line. It is the annotation programme owed
before the surface scan can gate shipping, and it is named here so
nobody quotes the diff gate as whole tree proof. The surface scan
stays census only until the annotation programme maps or removes
the legacy lines. It must not gate shipping at 512 unjudged lines.

Exit 1 means merge is blocked, on a block or a warn. Exit 2 is a
usage refusal: no registry, empty diff, missing or malformed
file, invalid registry, or a diff the caller cannot produce. The
packet names each block and warn with file, line, reason and the
exact decision Peter owes. Clearing a block takes a recorded
Peter decision in the decision log, or removal of the rule.
Nothing else clears it.

## Decision log schema

One log, two kinds of entry, never mixed. Peter entries and lane
choices sit in the same file with different kinds, so a reader can
always tell whose word a rule rests on.

Peter directive or Peter decision entry: id, kind, date_wat as a
real Nigerian date not in the future, a meaningful scope,
exact_words, and superseded_by or supersedes where a later ruling
replaces an earlier one. A summary never substitutes for exact
words. An entry without exact words fails validation.

Lane choice entry: id, kind lane_choice, date_wat, scope, owner,
review_date that has not passed. Provisional entries carry the
same owner and review date. Neither may claim rule authority
under authorises_rule, authorizes_rule, rule_authority or any
other authority alias. The entry key set is closed, so an unknown
key such as enforces or rule_power refuses by name. An empty
decision log refuses: it records no decision and validates
nothing. Validation rejects an unknown superseded target, a self
reference, a non-reciprocal chain in either direction, and a
supersedes or superseded_by chain that cycles.

Declaration limits, named plainly: a none-not-a-rule reviewer name
and a lane choice effect word are declarations. Reviewer identity
is not verified by the checker and the effect word is trusted over
code shape. Both only ever warn, warnings fail the merge gate by
default, and allow-warn is census reporting only, so neither
merges through a correct caller. The coordinator verifies the
named reviewer actually accepted before clearing a warn.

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
Mapped Arbiter finality must keep passing. Lane 256 review probes
stay in the gate beside them: slice cap, numeric ceiling with
continue, quota and reject wording, config per-league limit,
condition-only fence, annotation across filler code, lane choice
hiding an unknown identifier, lane choice effect synonyms,
none-not-a-rule without reviewer acceptance, registry row with no
kind or proof, duplicate and unknown registry shape, removed
mapping, decision log date and authority aliases, empty diff and
missing registry. Lane 286 re-review probes stay in the gate beside
them: added body under a context condition, removed multi-line
mapping, completed multiline filler, banana effect with a huge
span, irrelevant effect, the structural shape list, registry
floors and strict dates, the S1 adapter exact-only rule, empty
decision log and authority keys, maths and label false positives,
and the registry hash pin. A change that lets any replay case pass without
a recorded Peter decision is a regression, not a relaxation.
