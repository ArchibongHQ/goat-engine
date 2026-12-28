# Context rehydration after compaction: proposal

Status: proposal only, written 25 December 2026 Nigerian time under the
all-eight halt, repaired after the lane 246 review, the lane 270
re-review, the lane 289 re-review and the lane 313 re-review. Lane 313
showed the independent binding set never bound pack generation time,
registry identity or artefact hashes, so the lane 320 repair dropped
that shape and kept one binding only: the expected pack hash recorded
outside agent-writable files.
This file changes no standing rule. Adoption comes only after the
lane 320 repair is independently re-reviewed: the coordinator records
adoption, or the owner rules, before any agent is bound by it. Adopting text the
checker does not enforce would repeat recorded-versus-reflected. The
checker it describes is `files/context_rehydration.py`, with tests in
`files/tests/test_context_rehydration.py`.

Manifest truth: the checker is a coordinator tool and stays out of
the gate modules manifest while no run-folder caller imports it. If
gate wiring enters the release path, it joins core modules and the
manifest is recounted by name from the integrated tree, expected core
54 plus import closure 350 equals 404 unique names, never forced.

## The failure this closes

A long conversation is compacted and the agent wakes up holding a
summary. The summary is an interpretation. It drops boundaries. The
agent rebuilds the plan from the summary, a directive falls out, and an
invented rule walks in wearing the summary's confidence. On 25 December
2026 the compliance matrix found 14 violated rows and 4 unproven rows
out of 20. Summary drift is one named cause.

## Proposed AGENTS template text

The text between the markers is the proposed addition to the agent
operating template. It is quoted here for adoption. It is not live.

<!-- proposed-agents-text-start -->
After any context compaction, and before continuing work, the agent
rereads the directive registry rows and the compliance matrix from a
rehydration pack, not from the summary alone. The pack is built by
`files/context_rehydration.py pack` and carries the registry rows, the
matrix hash, the done-so-far artefact hashes, the git heads and the
generation state. The summary inside the pack is labelled
interpretation only and is never authoritative.

The coordinator builds the pack at the handoff and records its pack
hash outside agent-writable files. At check time the coordinator
must supply that expected pack hash, 64 lowercase hex characters.
That is the one binding shape. There is no independent-set
alternative: expected heads, paths and owners supplied beside the
pack never bound pack generation time, registry identity or
artefact hashes, so a refreshed timestamp, invented registry words
or changed artefact bytes with an updated pack hash passed. Without
a well-shaped recorded hash the check refuses pack_binding_missing
and work does not resume, because the embedded pack hash can be
recomputed by anyone who edits the pack. Empty, short, uppercase or
non-text binding values are no binding. Acknowledgement verification
likewise requires the dispatched lane identity as the expected
agent, beside the same recorded pack hash.

The agent writes an acknowledgement record naming every row read, every
artefact field checked by hash, the pack generation time, the heads,
the generation state and the Nigerian time. The acknowledgement proves
the agent copied the pack fields, not that it read or understood the
rows. The drift check is the real control. The continuation plan is
drift-checked with `files/context_rehydration.py check` before work
resumes. Rows are re-derived from the verified matrix and registry
files and compared with the pack copy, so editing pack rows to proven
cannot empty the required set. Artefact files are hashed again from
current bytes in both check and acknowledgement paths. The check
fails, and work does not resume, when the pack is stale, doctored or
schema-wrong, when its summary is marked authoritative, when the
matrix or registry file changed after the pack was built, when heads,
artefact paths, recorded owners, coordinator identities, generation
state, summary text or matrix metadata do not match the
pack the coordinator recorded by hash, when the plan basis is the
summary,
when a violated, unproven or unknown-status row is neither cited
nor really deferred, when any string key or value in a plan item
states a restriction tracing to no registry row, or when a checked
artefact is missing or its current bytes do not match the pack.
Malformed identifiers, paths and pack shapes refuse by name instead
of crashing. A real deferral names an answerable recorded owner:
the owners recorded in the pack, bound by the recorded pack hash,
rule alone. A placeholder owner never counts, whether it stands in
the matrix row or in the recorded list: x, TBD with anything after
it, unknown owner, pending, a lane number alone such as lane 999,
or the bare words owner, lane or team all refuse. Underscore,
hyphen and repeated whitespace spellings judge the same as spaces,
a digit after a listed token does not rescue it, and bounded
assignment synonyms such as awaiting assignment, not yet assigned,
to be named or vacant refuse too. Synonym coverage is a shape
limit: the checker judges identity shape, never truth, and the
coordinator still verifies that a recorded role is real. A person
or a standing role such as catalogue owner passes. The dependency,
gate, decision or proof waited on is named in a phrase with a review
point date that parses in full. That reason check is shape only and
never proves the dependency is real; the recorded owner and review
point carry that accountability. Deferring every required row
and citing none needs a countersign from a recorded coordinator
identity that is itself answerable, never a placeholder such as x,
at a Nigerian time that is not future and not before the pack. Restriction words in ordinary narrative can false-positive;
the escape is tracing the item to a registry row, never a waiver
flag. Tracing proves a row was named, never that the row is relevant;
relevance stays human review. Numeric-only and plain-quantity caps
carry no restriction word and are S4 structural territory until
that detector is wired; the S5 word scan does not claim them, and
structural invented-rule detection belongs to the S4 detector. A failed check is reported with the
named rows. It is never waived by the agent that failed it.
<!-- proposed-agents-text-end -->

## Lane brief snippet

Every lane brief for work that continues across a compaction, or that a
replacement agent may inherit, carries this block filled in:

```text
Rehydration pack: <path to pack json>
Pack generated at: <Nigerian time from the pack, rebuilt at handoff>
Matrix generation checked: <generation id from the pack>
Registry rows this lane owns: <row ids, quoted from the pack>
Rows deferred: <row id, recorded owner, dependency waited on, review point, or none>
Artefact fields checked by hash: <path and sha256, one per line>
Summary status: interpretation only, never authoritative.
Expected pack hash: <hash the coordinator recorded outside agent-writable files, 64 lowercase hex characters; the one binding shape, no alternative>
Drift check: python3 files/context_rehydration.py check --pack <pack> --plan <plan> --expected-pack-sha256 <hash>
Acknowledgement record: <path the agent writes before continuing>
Acknowledgement verify: python3 files/context_rehydration.py verify-ack --pack <pack> --ack <ack> --expected-pack-sha256 <hash> --expected-agent <dispatched lane identity>
```

A brief that quotes a summary where a registry row belongs fails the
brief lint in solution S1. This snippet is the S5 half: the replacement
agent proves it read the rows and the bytes, in that order, before it
touches the work.

## Replay proof

The test file replays today's drift shape. A summary-only plan that
drops the Oracle native slip row and states a league cap with no
registry row fails with four named findings: summary basis, missing
row D02, orphan rule, artefact not checked. A registry-bound plan
citing both required rows, tracing its rule, and checking the artefact
by hash passes with zero findings. A stale artefact hash fails. An
acknowledgement with a tampered hash fails verification.

Incident cases from the lane 246 review, lane 270 re-review, lane 289
re-review and lane 313 re-review sit in the same test file and must
stay in the gate: a rehashed doctored pack with doctored owners,
emptied artefacts, fake heads, generation codes 99, doctored
summary, doctored matrix metadata or a defer-all countersigned by x
refuses pack_binding_missing with no coordinator binding, and
refuses pack_hash_mismatch against the recorded pack hash; the lane
313 shapes refuse the same way, a stale pack with a refreshed
timestamp, a registry enriching a row with invented exact words,
and artefact bytes changed with the pack artefact hash updated;
binding junk, empty, short, uppercase or non-text, is no binding in
check and acknowledgement verify; the dropped independent flags are
unrecognized at the command line and the dropped expected values
are type errors in the API; an empty pack passes with its own
recorded hash; acknowledgement verify without the expected agent
or without a binding refuses; malformed
list identifiers, list paths and list packs refuse by name through
the command line at exit 2 with no traceback; a placeholder matrix
owner cannot take a deferral and a review point with a garbage
suffix refuses; a restriction in an item key and a discard verb
fail as orphan rules, while a numeric-only quantity cap is named
S4 territory and not claimed by the word scan; deferring every required
row to a placeholder owner with reason later fails; a real deferral of
every required row passes only with recorded owners, dependency
reasons, review points and a recorded coordinator countersign at a
time that is not future; a restriction stated as a task item, with no
kind, with a waiver flag, in ordinary synonym words, or in a title
field fails as an orphan rule; a missing artefact refuses the pack
build and fails the check by name; artefact bytes changed or removed
after the pack fail check and acknowledgement even when the plan
repeats the pack hash; a stale, authoritative-summary, wrong-schema,
matrix-changed or head-mismatched pack fails; pack rows edited to
proven, recorded owners edited, the artefacts list emptied, or heads
edited fail against re-derived rows, the pack hash and coordinator
expected values; a duplicate row id refuses the build and a status
typo keeps the row required; acknowledgement tampering with heads,
generation state, pack time, agent identity or a future time fails; a
registry exact quote conflicting with the matrix quote, and a registry
unknown marker over a real matrix quote, are flagged with the registry
path and hash recorded, never silently overwritten; malformed row,
deferred entry and plan shapes refuse by name instead of crashing; a
one-word waiting, after or pending deferral reason fails shape.

## Limits, stated plainly

The checker proves the plan cites the rows re-derived from verified
matrix and registry bytes, traces its restrictions to a named row,
and read current artefact bytes. It does not prove the cited
directive is satisfied in the board artefact. That proof belongs to
the compliance matrix gate in solution S3. It does not prove a traced
row is relevant, a deferral dependency is real, or an acknowledgement
agent read the rows. The acknowledgement proves copying, not reading.
The embedded pack hash catches careless edits and can be recomputed
by a deliberate editor, so the checker itself refuses without a
coordinator binding, one shape only: the expected pack hash from
outside agent-writable files. Gate wiring must still record that
hash outside agent-writable files and supply it at every check; a
hash the pack author also writes proves consistency, not
provenance, and the checker cannot tell where the supplied hash was
recorded. That recording discipline is the coordinator half of the
control and stays human until wiring enforces it. The pack is only as fresh as its build time and the check
refuses a pack older than the named age limit, 24 hours by default,
so the coordinator rebuilds it at every compaction handoff and at
every generation change, then runs the check before continuation with the binding supplied
and blocks on named rows. The S1 brief lint refuses a continuation brief
with no pack path. Registry rows come from the compliance matrix
until the S1 registry lands, at which point the pack takes the
registry file as an added input, records its path and hash, and a
real exact quote enriches an unknown matrix side only. A conflicting
real quote, or an unknown registry marker over a real matrix quote,
is flagged for a human to settle and never overwrites silently.
Permanent is claimed only when these incident cases sit in the merge
and ship gate and a real handoff runs the wired path.
