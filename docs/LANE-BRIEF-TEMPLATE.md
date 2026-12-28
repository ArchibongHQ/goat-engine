# Lane Brief Template

Every lane brief starts from the directive registry, not from a summary.
Copy this shape, replace the example rows with the rows your lane serves,
and run the lint before dispatch:

    python3 scripts/brief_lint.py path/to/brief.md

The lint fails a brief with no registry rows, a paraphrased quote, a
fabricated quote for a verbatim unknown row, an unknown row without its
recorded substance line, a partial row without what the fragment does
not cover, any Peter mention in any case outside an exact validated
quote line, exact recorded substance line or exact artefact field
line, structural field values included, a cap,
ceiling, floor, limit or quota invented in the summary in digits or
spelled numbers, a self-signed S4 clearance with no exact cap text,
record path and hash, a missing artefact field, a
summary that is not labelled non-authoritative, or missing S7 plan
path and Gstack proof fields. A brief that fails does not dispatch.
Fix the brief, never weaken the lint.

Dispatch wiring: the coordinator writes each brief to a file in the
lane plan folder before spawn, runs the lint, records the pass line
plus brief and registry hashes with Nigerian time in the plan
check-in, and the spawn message carries the brief path and hashes.
The lane verifies both hashes first. A failing lint means no spawn
and the refusal is recorded in the plan. Follow-up and replacement
briefs use the same step. The repository lint checks field shape;
the coordinator checks plan file existence and hashes. Until that
wiring lands in the same merge train with a live refusal proof, the
lint is an isolated checker: a merge record for it must say dispatch
proof is not claimed, and a lint pass is never a dispatch gate.

## Example brief that passes

Registry rows: D04, D01
Plan-first status: new
Plan: ~/workspace/plans/2026-12-25-example/PLAN.md
Gstack router start: office-hours
Gstack session identifier: example-session
Gstack agents digest read: yes, digest read before dispatch
Gstack review before finishing: independent review named
Gstack closing telemetry: recorded at closeout
> [D04 partial] "it is extremely important that we fix 3 odds because new user signs up depends on it" Quote covers: the 3 odds priority emphasis only; the Free Trial one-code rule in this row is recorded substance, not covered by the quote
Recorded substance (D04, not Peter words): Exact fragment recorded. The rest of this row is recorded substance, not Peter words.
> [D01 verbatim unknown] Unknown verbatim. Recorded substance only, not Peter words.
Recorded substance (D01, not Peter words): Unknown verbatim in records read. Standing rule recorded in memory and lane 210 programme. Do not reconstruct wording.
Artefact field (D04): slips.json three_odds legs and code, Free Trial reveal record
Artefact field (D01): slips.json native_invocation_stamp
Summary (non-authoritative): Lane owner, purpose in plain words, starting
truth with artefact evidence, work scope, what must never happen, proof
owed, merge and heavy gate serialisation, skills with paths, report shape.
The summary explains the work. The quoted registry rows and recorded
substance lines govern it. Where the two disagree, the quote wins and
the disagreement is reported, never silently resolved in favour of
the summary.

## Rules the template carries

One, quote each cited row character for character from
docs/directive-registry.json. Exact rows quote the whole recorded
directive. Partial rows quote the exact fragment and name what it
does not cover, with the recorded substance line for the rest.
Unknown rows declare verbatim unknown and copy the recorded
substance line labelled not Peter words, so the summary can never
become the directive. Two, never attribute words to Peter outside an
exact validated quote line, in any case and in structural fields
too; attribution is the quote line or nothing. Three, a
numeric cap, ceiling, floor, limit or quota stated outside an exact
quote line routes to the S4 invented-rule detector and refuses
until one clearance line per distinct cap binds that exact cap
text, in the shape: S4 invented-rule detector: cleared, rule traces
to Dxx, cap: "<exact cap text>", record: <path>, sha256: <64 hex>.
The lint checks that shape only; dispatch verifies the record
exists, its hash matches and its content clears the stated cap, or
the brief is not cleared. Cap detection is a word list, so novel
wording for the same rule stays with S4 diff review. Four, name the artefact field for each row as an exact whole
line copied from the registry, so done means reflected in that
field and not merely present in code. Five, label every summary
non-authoritative. Six, cite the superseding row beside any
superseded row. Seven, carry the S7 plan path, plan-first status and
five Gstack proof fields; new tasks fail on missing Gstack fields,
backfilled lanes keep historical missing marked as missing. The plan
path and Gstack fields are shape only in this lint: fake values and
a nonexistent plan path pass here. Dispatch wiring in the same merge
train must verify the plan file exists, record brief, registry and
plan hashes, and check Gstack evidence pointers against the plan
check-in, or the S7 fields are decoration and dispatch must not
claim them as proof. Eight, coordinator verifies the artefact
field after the lane reports, never the lane claim alone. Nine, the
lint cannot judge a summary that contradicts the quote under it;
coordinator artefact verification and the S3 directive matrix gate
own that semantic check, and where summary and quote disagree the
quote wins and the disagreement is reported.
