# Context rehydration after compaction: proposal

Status: proposal only, written 25 December 2026 Nigerian time under the
all-eight halt, repaired after the lane 246 review and again after the
lane 270 re-review found the doctored-pack class only half closed.
This file changes no standing rule. Adoption comes only after the
lane 278 repair is independently re-reviewed: the coordinator records
adoption, or Peter rules, before any agent is bound by it. Adopting text the
checker does not enforce would repeat recorded-versus-reflected. The
checker it describes is `files/context_rehydration.py`, with tests in
`files/tests/test_context_rehydration.py`.

Manifest truth: the checker is a coordinator tool and stays out of
the gate modules manifest while no run-folder caller imports it. If
gate wiring enters the release path, it joins core modules and the
manifest is recounted by name from the integrated tree, expected core
52 plus import closure 341 equals 393 unique names, never forced.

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
supplies that expected pack hash, or supplies expected heads, matrix
hash, artefact paths, recorded owners and coordinator identities
independently of the pack. Without one of those bindings the checker
proves pack internal consistency plus byte freshness, not coordinator
provenance, because the embedded pack hash can be recomputed by
anyone who edits the pack.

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
artefact paths, recorded owners or coordinator identities do not
match the coordinator-supplied values, when the plan basis is the
summary, when a violated, unproven or unknown-status row is neither
cited nor really deferred, when any string value in a plan item
states a restriction tracing to no registry row, or when a checked
artefact is missing or its current bytes do not match the pack.
A real deferral names the derived row owner or a coordinator-recorded
owner, the dependency, gate, decision or proof it waits on in a
phrase, and a review point date. That reason check is shape only and
never proves the dependency is real. Deferring every required row
and citing none needs a countersign from a recorded coordinator
identity at a Nigerian time that is not future and not before the
pack. Restriction words in ordinary narrative can false-positive;
the escape is tracing the item to a registry row, never a waiver
flag. Tracing proves a row was named, never that the row is relevant;
relevance stays human review, and structural invented-rule detection
belongs to the S4 detector. A failed check is reported with the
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
Expected pack hash: <hash the coordinator recorded outside agent-writable files>
Expected heads, artefact paths, recorded owners, coordinator identities: <coordinator-supplied values, or the expected pack hash above>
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

Incident cases from the lane 246 review and lane 270 re-review sit in
the same test file and must stay in the gate: deferring every required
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
by a deliberate editor, so gate wiring must supply the expected pack
hash from outside agent-writable files, or the independent expected
heads, matrix hash, artefact paths, recorded owners and coordinator
identities. The pack is only as fresh as its build time and the check
refuses a pack older than the named age limit, 24 hours by default,
so the coordinator rebuilds it at every compaction handoff and at
every generation change, then runs the check before continuation and
blocks on named rows. The S1 brief lint refuses a continuation brief
with no pack path. Registry rows come from the compliance matrix
until the S1 registry lands, at which point the pack takes the
registry file as an added input, records its path and hash, and a
real exact quote enriches an unknown matrix side only. A conflicting
real quote, or an unknown registry marker over a real matrix quote,
is flagged for a human to settle and never overwrites silently.
Permanent is claimed only when these incident cases sit in the merge
and ship gate and a real handoff runs the wired path.
