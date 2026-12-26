# Context rehydration after compaction: proposal

Status: proposal only, written 25 December 2026 Nigerian time under the
all-eight halt, repaired the same day after the lane 246 review found
four bypasses. This file changes no standing rule. Adoption comes
only after those fixes are reviewed: the coordinator records adoption,
or Peter rules, before any agent is bound by it. Adopting text the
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

The agent writes an acknowledgement record naming every row read, every
artefact field checked by hash, the pack generation time, the heads,
the generation state and the Nigerian time. The acknowledgement proves
the agent copied the pack fields, not that it read or understood the
rows. The drift check is the real control. The continuation plan is
drift-checked with `files/context_rehydration.py check` before work
resumes. The check fails, and work does not resume, when the pack is
stale, doctored or schema-wrong, when its summary is marked
authoritative, when the matrix or registry file changed after the
pack was built, when heads do not match the expected heads, when the
plan basis is the summary, when a violated, unproven or
unknown-status row is neither cited nor really deferred, when any
plan item states a restriction tracing to no registry row, or when a
checked artefact is missing or its hash does not match the pack.
A real deferral names the row owner or a coordinator-recorded owner,
the dependency, gate, decision or proof it waits on, and a review
point date. Deferring every required row and citing none needs a
coordinator countersign with name and Nigerian time. Restriction
words in ordinary narrative can false-positive; the escape is tracing
the item to a registry row, never a waiver flag. A failed check is
reported with the named rows. It is never waived by the agent that
failed it.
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
Drift check: python3 files/context_rehydration.py check --pack <pack> --plan <plan>
Acknowledgement record: <path the agent writes before continuing>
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

Incident cases from the lane 246 review sit in the same test file and
must stay in the gate: deferring every required row to a placeholder
owner with reason later fails; a real deferral of every required row
passes only with recorded owners, dependency reasons, review points
and a coordinator countersign; a restriction stated as a task item,
with no kind, or with a waiver flag fails as an orphan rule; a
missing artefact refuses the pack build and fails the check by name;
a stale, authoritative-summary, wrong-schema, matrix-changed or
head-mismatched pack fails; a duplicate row id refuses the build and
a status typo keeps the row required; acknowledgement tampering with
heads, generation state, pack time or agent fails; a registry exact
quote conflicting with the matrix quote is flagged with the registry
path and hash recorded, never silently overwritten.

## Limits, stated plainly

The checker proves the plan cites the rows, traces its restrictions
and read current bytes. It does not prove the cited directive is
satisfied in the board artefact. That proof belongs to the compliance
matrix gate in solution S3. The acknowledgement proves copying, not
reading. The pack is only as fresh as its build time and the check
refuses a pack older than the named age limit, 24 hours by default,
so the coordinator rebuilds it at every compaction handoff and at
every generation change. Registry rows come from the compliance
matrix until the S1 registry lands, at which point the pack takes
the registry file as an added input, records its path and hash, and
the exact quote enriches each row unless it conflicts with the
matrix quote, which is flagged for a human to settle. Permanent is
claimed only when these incident cases sit in the merge and ship gate
and a real handoff runs the wired path.
