# Context rehydration after compaction: proposal

Status: proposal only, written 25 December 2026 Nigerian time under the
all-eight halt. This file changes no standing rule. The coordinator
records adoption, or Peter rules, before any agent is bound by it. The
checker it describes is `files/context_rehydration.py`, with tests in
`files/tests/test_context_rehydration.py`.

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
artefact field checked by hash, and the Nigerian time. The continuation
plan is drift-checked with `files/context_rehydration.py check` before
work resumes. The check fails, and work does not resume, when the plan
basis is the summary, when a violated or unproven row is neither cited
nor deferred to a named owner with a reason, when a rule traces to no
registry row, or when a checked artefact hash does not match the pack.
A failed check is reported with the named rows. It is never waived by
the agent that failed it.
<!-- proposed-agents-text-end -->

## Lane brief snippet

Every lane brief for work that continues across a compaction, or that a
replacement agent may inherit, carries this block filled in:

```text
Rehydration pack: <path to pack json>
Matrix generation checked: <generation id from the pack>
Registry rows this lane owns: <row ids, quoted from the pack>
Rows deferred, owner and reason: <row id, owner, reason, or none>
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
by hash passes with zero findings. A deferred row passes only with a
named owner and reason. A stale artefact hash fails. An acknowledgement
with a tampered hash fails verification.

## Limits, stated plainly

The checker proves the plan cites the rows, traces its rules and read
current bytes. It does not prove the cited directive is satisfied in
the board artefact. That proof belongs to the compliance matrix gate
in solution S3. The pack is only as fresh as its build time, so the
coordinator rebuilds it at every compaction handoff and at every
generation change. Registry rows come from the compliance matrix until
the S1 registry lands, at which point the pack takes the registry file
as an added input and the exact quote enriches each row.
