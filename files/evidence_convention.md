# Evidence convention (G.O.A.T., ORACLE import item 3)

**Date:** 1 Dec 2026 · **Companion files:** `findings_register.md` (the register),
`acceptance.py` (the reviewer-runnable acceptance script).

## Where evidence docs live

- **Per-run evidence:** `<run folder>/evidence/evidence_<topic>_<date>.md` — one doc
  per finding, fix, or check, written in the run folder it belongs to.
- **Code-change evidence:** beside the code, in the goal files dir
  (`~/workspace/goals/daily-oracle-report-pipeline/files/`), e.g. a test-run
  log saved next to the script it verifies — or, if the change ships in a run,
  in that run's `evidence/` folder with the run date in the name.
- **Register-level evidence** (this item's own proof): `evidence_item3.md` in
  the item-3 build dir, until the coordinator moves the register into the plan.

## What each evidence doc contains

1. The finding id it belongs to (e.g. `F-048`), or "no finding — new check"
   for a check added proactively.
2. **The exact commands run, pasted verbatim** — full command lines, working
   directory, and the raw output pasted, not summarised. A summary is not
   evidence; the reviewer must be able to re-run the command and match the
   output.
3. The verdict the output supports (PASS / FAIL / counts), stated next to the
   pasted output, not instead of it.
4. The files the command read and wrote, by path.
5. Anything the check could **not** verify (live calls not made, probes not
   re-run, a second review still pending) — stated plainly, not omitted.

## Naming

`evidence_<topic>_<date>.md` — topic in lowercase with underscores, date as
`YYYY-MM-DD`. Examples: `evidence_final_flag_2026-12-01.md`,
`evidence_gg_ng_variants_2026-12-01.md`, `evidence_item3_2026-12-01.md`.
One topic per doc; if a fix touches two topics, write two docs or one doc
with two clearly headed sections.

## The rule

**A fix ships with its evidence doc or it does not ship.** The findings
register records a fix as `fixed` only when its evidence doc exists and is
named in the entry's Fix or Verifier field; it records `verified` only when
an independent re-check after the fix is itself evidenced the same way.
A claim about what exists on disk needs an `ls`, not a citation — the
import-proposal review caught two false "already exists" claims that a
directory listing would have prevented (register F-057, F-060).

## As-of timestamps (D6, Phase 1 — 3 Dec 2026)

Every feature that enters the scoring path carries an `as_of`
timestamp (ISO-8601 UTC) naming when the feature was computed or
observed, plus `as_of_source` naming where it came from. The rule:

- **A feature without `as_of` is stale by definition** and must not
  enter the scoring path (`feature_discipline.require_as_of()` raises
  rather than guessing). "Stale" here means uncheckable: the
  point-in-time claim (this feature was computable strictly before
  kickoff) cannot be verified without the timestamp.
- **What gets stamped:** every enrichment packet block (pi-ratings
  snapshot, form baseline, rest days, injury list, keeper data,
  referee history, crowd regime), every `fd_row` / `last5` /
  `enrichment` shape the packet adapter returns, and every
  enrichment-style feature cell (`{"value", "as_of", "source"}` —
  the cell shape the enrichment already uses, with the timestamp
  added instead of a parallel structure).
- **What `as_of` means per feature:** pi-ratings — the snapshot was
  computed from results strictly before the fixture's kickoff
  (callers pass the packet build time); form/rest/injuries — the
  observation time of the underlying feed; weather — the forecast
  time at prediction time, never the weather that actually happened
  (leakage). A timestamp is not a formality: it is what lets a
  reviewer re-run the point-in-time check.
- **Evidence docs** for a fix in this area name the `as_of` values
  they verified, as they would name any other input.

## Reviewer workflow (how to use an evidence doc)

1. Read the finding in `findings_register.md` (claim + evidence anchor).
2. Open the evidence doc named in the entry; re-run its exact commands.
3. Compare your output with the pasted output. A mismatch is a new finding
   (new id, same rules) — never edit the old doc to match.
4. For a whole run, run `acceptance.py` (see its header) — it re-runs the
   suite, the validator, the mutant-red check, and the checklist `--final`
   against the run folder and prints PASS/FAIL per step.
