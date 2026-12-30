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
must be named in the row scope or exact words, with the pass
message naming which one carried it. Generic words such as market,
odds, rule, directive, decision, category, population and
selection and select are outside the vocabulary: a shared generic
word between
effect and scope is not relevance. An effect the row does not name
is a relevance block in the Peter decision packet, never a silent
pass. A reviewer acceptance of an irrelevant effect is a warn,
never a mapped pass, the reviewer must carry an answerable
identity such as lane317, and anyone, team, agent or peter names
nobody checkable. A Peter acceptance belongs in the registry with
exact words, never in an annotation claim:

    # rule-map: D05 effect=finality
    # rule-map: D09 effect=rank lines=2

Detection is structural as well as verbal. Slice caps with a
numeric or arithmetic bound expression, nested islice, selection
helper calls carrying a numeric count such as keep_best(legs, 2)
or head(sorted(legs, key=rank), 2), selection helpers naming a
count in the function name such as trim_to_two, first_two,
take_two, choose_two, best_two, pick_top_two, grab_two,
shortlist_two, first_eleven, trim_eleven, grab_twentyone,
top2, or the camel case forms trimEleven and grabLegs2, where
the count ends the name or carries a selection
noun, singular or plural, such as top2_legs, top2_leg or
take_3_legs, or follows the noun as in grab_legs2, while the
same helpers with no count in name or
argument do not judge and a digit naming something else, such
as top2_report, first2chars or take2_minutes, does not judge,
numeric
comparison fences whose block continues, breaks, returns, raises,
drops, collects, empties a collection, filters by assignment or
by slice assign filter comprehension, assigns from a removal
helper, deletes an item, or writes an eligibility flag by
assignment, setattr, dict update, setdefault, dict merge
assignment or in-place dict union, such as
leg.bookable = False, setattr(leg, 'bookable', False),
leg.update(bookable=False),
leg.update({'label': 'x', 'eligible': False}),
leg.setdefault('eligible', False),
leg = leg | {'eligible': False} or
leg |= {'eligible': False}. Flag writes judge on the logical
statement by syntax tree, not on one physical line, so a
multiline dict, keyword or pair body, list pairs, a comma
inside an earlier label value, a label built by a call with
two arguments, a dict or pair sequence beside an eligible
keyword, an unpacked dict beside the flag key, a tuple or list
assignment target unpacked beside its values, and an augmented
assignment to a flag attribute or subscript all judge in every
ordinary spelling, a dict literal, a star dict, a dict() call
or a pair sequence, at a literal value of either truthiness,
such as eligible 1, yes or a one item list beside eligible
False, 0 or None. Writing the flag inside a rule condition is
the fence shape, so the literal spelling does not decide it.
Key order, spelling and line breaks cannot hide it,
while a label or seen flag write does not judge, boolean assignment
and conditional expressions carrying a numeric comparison,
eligibility names in conditions, discard and remove calls, ban
and disallow calls, comprehension filters, config numeric limits
whose key segments name a cap, limit, quota, ceiling, floor,
threshold, cutoff, maximum or minimum anywhere in the key, or a
per unit segment beside a league, team, fixture, match, day, slip,
category, market, bookmaker or competition segment, in snake
case, camel case or hyphen keys, and a per_ key with a numeric
value, per_page included, quota, ban, reject, cutoff and the
other rule words all judge. A slice with a bare variable bound
and no cap word, a page size key and a capacity key do not judge;
those are named detector limits, and a rule written that way
answers through the annotation programme, not silence.
Computed spellings judge by constant folding, lane740
coordinator repair of the earlier named detector limit. A
dynamic flag key built from literal concatenation, format, an
f-string or a constant variable, zip built pairs with literal
keys, a flag value bound to a literal earlier in the scope, a
mapping built earlier and passed as update(mapping), an
aliased update or setdefault method including alias chains, a
merge done inside a same-file helper returning a literal or
folded patch, a dynamic setattr name built from literal parts,
object.__setattr__, a write through leg.__dict__ or vars(leg),
and a setattr alias all judge exactly as the literal spelling
judges. A shape that cannot be judged, a runtime key, value,
mapping, method or helper result in a flag write position,
blocks as unjudged_computed_rule instead of passing clean: map
it to a registry row carrying Peter exact words, or rewrite it
in a literal shape the audit can judge. Unknown shapes judge
unjudged only in a flag write position, or on a receiver whose
dotted name carries a rule container hint segment, leg, row,
pick, selection, fixture, candidate, entry, bet, slip, team,
match or final. Ordinary zip, setattr, alias and helper use outside
those positions does not judge, plain dict data holding a flag
key does not judge until it flows into a flag write position,
and a rule-map annotation binding the statement judges a
computed shape through the registry like any other rule.
Statements walk in source order with last assignment winning,
so cross-file helpers and imported mappings, reflection beyond
a folded getattr name, eval and exec strings, mutation through
containers of containers, branch-sensitive dataflow where both
arms assign different shapes, loop-carried reassignment, a
runtime mapping written into a receiver with no container hint,
and deliberate obfuscation beyond constant folding stay named
detector limits for human review and the merge record, never a
silent pass. A pass from this checker is never proof that a
diff carries no invented rule. A condition
with a rule word or numeric comparison is judged with its following
block, including a condition spanning lines, and an added enforcing
body under existing context conditions judges the enclosing rule
condition, walking outward past a nested non-rule condition, so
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
rows, are also accepted under a closed key set, so authority
aliases such as enforces or rule_power refuse by name in the
contract registry as they do in the decision log. Kind is required
and must be known. A duplicate identifier, an unknown registry
shape, an empty registry, a Peter row below the meaningful floors
for scope and exact words, a date with any suffix, and a future
date all refuse. Diff, base and path gate modes require the
registry sha256 pin: the checker prints the hash it judged against
and refuses a mismatch or a missing pin, so a hand-made row set
cannot stand in for the pinned registry. An unpinned run is
possible only with the census flag, printed CENSUS ONLY, and that
output is not a gate verdict and cannot clear a merge. Removing a
rule-map annotation in a diff rejudges every code line it bound,
carried across every hunk of the same file by new-file line
number, so provenance cannot be deleted while the rule stays, even
when the bound lines sit in a later hunk beyond the context
window. Lines the diff does not show cannot be counted, so known
code lines after the removal are counted in order.

A line that is not a rule declares itself only with a checkable
reason of at least three words and a named reviewer acceptance.
Without the reviewer it blocks pending review. It is listed in the
packet, never silently dropped:

    # rule-map: none-not-a-rule effect=log reviewer=lane256 reason=counts printed rows only

A lane choice effect vocabulary is closed: rank, ranking, log,
logging, print, printing, label, labelling and labeling warn.
Every other effect word, known or unknown, blocks for a lane
choice. Warnings fail the merge gate by default. The allow-warn
and allow-empty-diff flags exist for census reporting only: the
checker itself refuses either flag outside an unpinned census
run, exit 2 naming census, so a pinned gate line carrying one
never exits 0 on a warn or an empty diff. The merge caller line
carries neither flag.

Run it on a diff before merge and on named code surfaces at ship.
The registry and its sha256 pin are required in diff, base and
path gate modes. An empty diff is named no change judged and
refused in gate mode; allow-empty-diff accepts it only in an
unpinned census run, printed CENSUS ONLY, never as a gate
verdict. Missing or malformed files exit 2 with the path
named, never a traceback:

    python3 files/orphan_rule_audit.py --registry <registry.json> \
        --registry-sha256 <pinned hash> --diff <change.diff>
    python3 files/orphan_rule_audit.py --registry <registry.json> \
        --census --path files/slip_builder.py

Pre-merge caller mode generates the diff itself from merge base to
exact head, refuses when git cannot produce the diff, supplies the
S1 validated registry, fails on warns, and prints the packet as
the Peter decision packet, keep, narrow or remove per block with
recommendation and downside named by the coordinator. Clearing a
block takes a recorded Peter decision with exact words, date and
scope, or removal. The local gate step in scripts/local-ci-gate.sh
beside weaken-scan is one run line, landed stacked in lane723 with
the pin set to the S1 registry blob hash recorded at the S1
candidate head cd28acb7:

    run orphan-rule-audit python3 files/orphan_rule_audit.py \
        --registry docs/directive-registry.json \
        --registry-sha256 399fd2387f7285eca876e90bd1674aebfc6c80e04211aa550fd8b819edfe85da \
        --base "$BASE" --head HEAD

Serial order puts the S1 registry slot before the S4 slot, so at
the S4 merge the registry is on main and the pin must match the
merged registry bytes. Until then this caller fails closed by
name: an absent registry file or a pin mismatch exits 2 and fails
the gate, never passes silently. A registry change after merge is
a new serial slot that updates this pin in the same commit, with
fresh review. Checker built and caller built are not checker
consumed until the S4 slot merges this step with the registry
present, the gate refuses a real invented rule diff, and a mapped
rule passes the same caller; cause 4 is not closed before that
proof. Manifest truth follows the real caller: the gate script
executes this module as a coordinator tool, and no shipping
pipeline module imports it, so it stays out of
files/gate_modules_manifest.json under the coordinator tool
classification. Recounted by name on the lane723 restacked tree:
51 core modules plus 341 import closure, union 392, added and
removed name sets empty. If a shipping module ever imports it,
classification flips in that slot, the importer is named, and the
recount is done again from the integrated tree, never forced to a
remembered total.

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
structural repair the same recount is 512 detector findings, and
after the lane 326 repair it is 515, the widened body, slice,
helper and config shapes naming three more lines. After the lane
353 repair the recount is still 515: the setattr, dict update,
slice assign and count in name shapes name no new slip builder
line. After the lane 410 structural repair the recount is
still 515, first lines 273, 329, 330, 331 and 348: judging
flag writes on the logical statement names no new slip
builder line and drops none. That count is
detector findings, never 515 proven invented rules: it mixes real
legacy rules with naming noise the annotation programme must judge
line by line. It is the annotation programme owed before the
surface scan can gate shipping, and it is named here so nobody
quotes the diff gate as whole tree proof. The surface scan stays
census only until the annotation programme maps or removes the
legacy lines. It must not gate shipping at 515 unjudged lines.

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

Declaration limits, named plainly: a none-not-a-rule reviewer
name, a relevance reviewer acceptance and a lane choice effect
word are declarations. The checker validates the reviewer identity
shape, an answerable lane number or dotted handle, and refuses
generic names, but the shape is not identity proof: anyone.smith,
peter.archibong and lane999 pass the shape and land as a warn,
never a pass. It does not verify that the named reviewer
actually accepted, and the effect word is trusted over code shape.
All three only ever warn, warnings fail the merge gate by default,
and allow-warn is census reporting only and refused in gate mode,
so none merges through a correct caller. The coordinator verifies
the named reviewer actually accepted before clearing a warn.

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
and the registry hash pin. Lane 317 re-review probes stay in the
gate beside them: nested added body under a context condition,
rule condition body shapes, arithmetic slice and helper and config
rewordings, removed annotation across hunks, generic effect and
reviewer relevance, and the pin required in gate modes with
contract registry keys closed. A change that lets any replay case
pass without a recorded Peter decision is a regression, not a
relaxation.
