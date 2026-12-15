# QA writing scope: expansion plan (15 Dec 2026 WAT)

## The rule

Prose in scoped surfaces carries no em dash (U+2014) and no en dash
(U+2013). Code, code blocks, inline code, and test fixtures for the
gate itself are exempt. The scan is
`python3 .qa/qa_enforcement.py writing-scan --root .`, configured in
qa.toml [writing], and it runs in CI on every push and pull request.

A surface joins [writing] paths only when it is cleaned to zero. No
new prose file ships outside the scan: it is added to paths in the
same pull request, clean to zero, or the pull request states why it
is exempt. This plan never expands the scan onto a dirty surface,
because a scan that is always red teaches everyone to ignore it.

## En dash coverage proof

Both code points are banned in qa.toml, not only the em dash. The
proof is a test, not a claim:
files/tests/test_qa_gates_slice_c.py writes a prose file with an en
dash range and an em dash, plus both characters inside a code fence
and inline code, and asserts the scan reports exactly the two prose
lines with both patterns. The same test file asserts the configured
paths scan clean, so a future expansion onto a dirty surface fails
CI in the same change that attempts it.

## The legacy count, measured honestly

Measured 15 Dec 2026 at commit b2f1cab. Method: every tracked file
with a prose extension (md, markdown, mdx, txt, text, rst, html,
htm), raw character count. Total 5,454 occurrences: 4,840 em dash
and 614 en dash, across 173 dirty files of 206 prose files. The
5,453 figure recorded earlier the same day in qa.toml and AGENT-QA.md
differs by one, from merges that landed between the two counts.

Two honest caveats. First, the raw count includes characters inside
code blocks and inline code, which the scan exempts. Counting only
prose lines, the way the scan reads them, gives 5,156 occurrences
(4,570 em dash, 586 en dash) in 169 files. The gap is exempt code,
not hidden prose. Second, LICENSE holds one em dash and is not a
prose surface for this scan. It stays out of scope until its owner
decides otherwise, and this plan does not silently include it.

## Surface by surface

Counts are raw occurrences at b2f1cab, em plus en. Order is the
cleaning order: reader-facing and live surfaces first, frozen
history last, because rewriting frozen outputs destroys evidence.

| Order | Surface | Occurrences | Files dirty | Treatment |
| --- | --- | ---: | ---: | --- |
| done | README.md, AGENT-QA.md, pull request template, .qa/templates | 0 | 0 | In scope since 15 Dec 2026 |
| done | Clean app READMEs (app/apps, app/email, app/llm-adapters, clean app/packages) | 0 | 0 | Added to scope 15 Dec 2026, Slice C |
| done | docs/qa-writing-scope-plan.md, docs/qa-gates-slice-c.md | 0 | 0 | Added to scope in the change that created them |
| 1 | app (rest: admin, api, auth, bot, db, legal, support, ui, web-home, payments) | 106 | 28 | Reader-facing product prose. Clean file by file, add each to paths as it reaches zero. app/legal needs owner review before any edit. |
| 2 | docs (top level) | 237 | 15 | Live doctrine and design docs. Clean with the doc owner, one doc per pull request. |
| 3 | crons/daily, crons/hourly, crons/minutely, crons/weekly, crons/RECONCILIATION.md | 501 | 33 | Live cron prompts. Highest care: a wording edit can change pipeline behaviour. Clean only with a board run proving no behaviour change, one cron family per pull request. |
| 4 | skills | 236 | 23 | Agent playbooks. Clean as each skill is next touched. |
| 5 | files (top level) | 2,018 | 23 | Includes files/findings_register.md at 1,311, the single largest surface. Split: live registers first (findings register, directive register), reports and staged-model docs after. The findings register is append-only history, so clean it in dated sections and never rewrite a finding's meaning. |
| 6 | docs/plans | 1,216 | 13 | Historical plans. Clean only if a plan is revived. Otherwise leave, and keep out of scope with this note as the reason. |
| 7 | files/karpathy-loop | 804 | 11 | Experiment logs and loop plans. Same rule as historical plans: clean on revival, not by blind rewrite. |
| 8 | crons/runonce | 172 | 22 | One-shot prompts, most already spent. Do not clean spent prompts. Delete or archive by the retention rule instead, then the surface shrinks honestly. |
| 9 | files/golden_master | 152 | 3 | Frozen corpus outputs. Never rewrite: they are test evidence. Exempt by design, named here so the exemption is a decision, not an oversight. The provenance text files are already clean. |
| 10 | requirements.txt | 1 | 1 | One character in a comment. Clean in the next dependency change. |

## How a surface graduates

1. Clean the surface to zero. Replace the dash with the punctuation
   the sentence actually needs: a colon, a comma, a full stop, or
   the word "to" in a range. Never a blind character swap.
2. Run the scan on that surface alone and keep the output in the
   pull request body.
3. Add the path to qa.toml [writing] paths in the same pull
   request. The Slice C test then proves it stays clean.
4. Update the count in this plan and in qa.toml. The legacy number
   must only ever fall, and every fall must name its surface.

## What this plan does not do

It does not rewrite legacy prose in bulk, does not expand the scan
onto any dirty surface, and does not claim the repo is clean. At
15 Dec 2026 the honest statement is: scoped surfaces are clean and
gated in CI, 5,454 raw legacy occurrences remain outside scope, and
the order above is how they fall.
