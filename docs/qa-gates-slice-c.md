# QA gates, Slice C (15 Dec 2026 WAT)

Two gates, one rule behind both: recorded is not live. A directive,
a register entry, merged code, or a tick proves nothing. The shipped
artefact is the only proof.

## 1. Directive-to-live trace gate

Files: files/directive_trace_gate.py and
files/directive_trace_register.json.

The register names each directive, the date it was given in WAT, its
status (live, shadow, pending, retired), code references for humans,
and the artefact checks that prove it. The gate evaluates the checks
against shipped artefacts supplied by name: slips, pool, board, or
any named report file.

- A live directive with no artefact check FAILs. That is the tick
  path, and it is closed.
- Check kinds that inspect source code or read a tick
  (code_contains, grep, checkbox, pr_merged, and friends) are
  forbidden. Naming one FAILs the gate, so the path cannot be
  reintroduced quietly.
- A missing artefact for a live directive FAILs. Shadow and pending
  directives WARN instead, so work in progress is visible, never
  silently passed.
- Code references are never read by the gate. They exist so a human
  can find the implementation after the artefact proves it works.

Run it against a board run:

    python3 files/directive_trace_gate.py \
        --slips <run>/slips.json --pool <run>/pool.json \
        --board <run>/verdicts.json \
        --artefact writing_scan_report=<scan output file>

Registering a new directive: add it in the same change that lands
its code, with at least one artefact check. If no artefact can prove
it yet, register it as pending with the check it will need. Do not
register it as live on the strength of merged code.

## 2. Board slip league audit gate

File: files/slip_league_audit.py. Wired into files/validate_board.py
as R31, and runnable on its own against any slips artefact.

It audits the priority-first directive of 15 Dec 2026: three_odds
and goal_rush picks come from priority goals-rich leagues first.
Per slip it reports priority class counts (0 Tier A, 1 Tier B or
measured-rich, 2 measured-ok or strong fixture, 3 unmeasured,
4 measured-low), registry resolution, and unknown country, meaning
an ambiguous league name such as Bundesliga or Premier League with
no country hint, where the registry must not guess.

Severity:

- FAIL: an unmeasured or measured-low leg shipped while an
  unexplained priority pool leg was bypassed; a measured-low leg
  shipped while a better pool leg was bypassed; a shipped
  goals_rich stamp that disagrees with the recomputed class.
- WARN: a priority pool leg bypassed for a class 2 leg; unknown
  country; a league that does not resolve in the registry; a
  priority slip leg with no goals_rich stamp; a priority slip
  shipped empty while priority pool legs were available.

A bypass is explained, and is not a finding, when the pool leg
carries a recorded exclusion, sits in a worse penalty tier than
every shipped leg, or its league already fills the per-league cap
on the shipped slip. Measured-low legs are allowed with strong
fixture evidence, or when excluding them would leave fewer than
3 pool legs, matching the builder rule.

Bypass can only be judged with the eligible pool. Without --pool
the gate reports classes, resolution, country, and stamps, and
states plainly that bypass was not judged. It never invents a pool.
The R31 wiring in validate_board.py therefore runs without a pool:
stamp mismatch FAILs the board, the rest WARNs, and the per-slip
class summary prints on every validation. The full bypass judgement
runs where the pool exists, in the trace gate above and in any
board audit that supplies the Tier 1 pool.

## 3. Writing scope

See docs/qa-writing-scope-plan.md. Short version: em dash and en
dash are both banned in scoped prose, code is exempt, the proof is
a test in files/tests/test_qa_gates_slice_c.py, and the scan expands
only onto surfaces cleaned to zero. Slice C added the clean app
READMEs and the two Slice C docs to scope. The 5,454 raw legacy
occurrences stay outside scope under the surface-by-surface plan,
in cleaning order, with frozen evidence exempt by named decision.

## Tests

files/tests/test_qa_gates_slice_c.py, written before the gates.
It covers bypass FAIL and WARN, explained bypass, measured-low
rules, unknown country, stale and missing stamps, the forbidden
tick path, missing artefacts, shadow severity, the seeded register,
and en dash plus em dash coverage with code exempt.

Slice G (16 Dec 2026): the register itself is validated. An
empty register, a duplicate directive id, and an unknown status
FAIL, so a mistyped status cannot downgrade a live directive to
a warning. A check that proves nothing FAILs too: an empty
needle, an empty path, a zero count, a zero leg maximum, and a
slip check with no shipped legs in scope. Under outcomes in
Under_2.5 and under-1.5 form count as Under legs. The gate is
still not called by the pre-delivery pipeline, because live
directives need post-delivery artefacts such as the delivery
completeness record; wiring it before delivery would withhold
every board. It belongs in a post-delivery audit that supplies
those artefacts.

Adversarial review of Slice G (16 Dec 2026) found the gate still
passed shapes it should refuse, and each now FAILs with a test:
a register entry with no id, no status, no directive text, or
malformed checks (the old code defaulted status to pending and
crashed on a string check); a whitespace needle; a checklist
fingerprint path holding null or a non-hash string (the register
now checks verdicts and slips hashes as sha256 values); a
json_path_equals with no equals value; a board artefact whose
verdicts is not a list; a priority audit with the pool artefact
missing or empty, which judged bypass against nothing; and
Under legs carried by the market name (Both Halves Under Yes,
GG/NG No), which the outcome-only check missed while R17 caught
them. D-EVERY-FIXTURE-ANALYSED no longer rests on a count of one:
board_verdicts_sound requires unique eventIds and SELECTION or
NO_BET on every row. It still does not prove coverage against
the fixture universe; that needs the universe artefact named in
the wiring plan below, and the register must not claim more
than the check proves. D-WRITING-SCAN now binds the scan's own
output line, not the bare words prose clean anywhere in a file.

## Post-delivery audit wiring plan

The audit exists: files/post_delivery_audit.py. It assembles
slips, board, checklist and pool from the run folder, computes
delivery completeness fresh from the ledger and the current
artefact fingerprints, runs the writing scan fresh, traces the
register, and writes post_delivery_audit.json into the run
folder. It never reads a saved completeness or scan report, so
a stale file in the run folder cannot pass as proof.

Wiring, in order, with the owner of each step:

1. Slip builder emits pool.json, the eligible priority pool for
   three_odds and goal_rush, beside slips.json. Owner: the
   slip builder change. Until it lands, the audit FAILs the
   goals-rich directive by name, because bypass cannot be
   judged. That FAIL is the honest state, not a reason to
   weaken the check or supply verdicts as a pretend pool.
2. The daily pipeline close-out runs the audit after WhatsApp
   and main-chat recording close and after the 06:05 health
   check, and again after any revised board delivery:
   python3 files/post_delivery_audit.py --run-dir <run>
   --date <date>. Owner: the close-out agent named in the
   daily cron body. The cron body change goes through
   files/sync_saved_crons.py, dry run first, and the saved job
   body is read back after applying; a disk copy alone does
   not prove the scheduler changed.
3. A FAIL alerts Peter in the delivery chat with the finding
   lines and dispatches a fix agent. It never triggers a
   resend, because delivery already happened; the correction
   is a note, and the audit file stays as the record. A WARN
   is reported with the board review, never silently dropped.
4. Live sync copies post_delivery_audit.py,
   directive_trace_gate.py, directive_trace_register.json,
   delivery_ledger.py, pipeline_health.py, send_telegram.py,
   send_document_telegram.py, send_late_added_telegram.py and
   build_telegram_codes_message.py to the live files dir in
   the same round as the merge, then a dry audit runs against
   the latest delivered run folder. Merged is not live, and
   live is not called: the first scheduled audit file in a
   run folder is the proof the wiring fired.
5. Coverage proof for D-EVERY-FIXTURE-ANALYSED joins when the
   run folder carries a slim fixture universe artefact (event
   ids only, streamed from events.json at acquire time). The
   register check then compares verdict eventIds against that
   set. Until then board_verdicts_sound is the named limit.
