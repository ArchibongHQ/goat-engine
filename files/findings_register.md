# GOAT AI findings register

**Seeded:** 1 Dec 2026 (ORACLE import item 3) · **Owner:** coordinator (Peter decides fixes) ·
**Location (planned):** plan §16A, adjacent to §16 (run checklist) — see `evidence_item3.md` for the exact proposed section text ·
**Machine-readable shape:** each entry is a `### F-NNN` block with the nine fields below; `acceptance.py --register` parses this file and rejects entries without evidence.

## Rules (binding)

1. **Every new finding gets an id** (`F-NNN`, next free number) the moment it is found — before any fix is discussed.
2. **Every finding has evidence anchored to file:line, probe output, or a command** — a claim without evidence is not a finding. It is a hunch; write it in the run log, not here.
3. **A fix is not "done" until its evidence doc exists** — the evidence doc (see `evidence_convention.md`) records the exact commands run and the raw output pasted, not summarised. No evidence doc, no ship.
4. **Status lifecycle:** `open` → `fixed` (fix landed) → `verified` (an independent re-check after the fix confirmed the hole closed). A fix never marks itself verified.
5. **Severity:** CRITICAL = the gate can pass a bad board/booking or lose a live code. HIGH = a real correctness hole. MEDIUM = an assurance or hygiene hole that weakens a check. LOW = a minor hole or wording defect.
6. **Claims about what exists on disk need an `ls`, not a citation** — the import-proposal review (F-057, F-060) caught two false "already exists" claims that a directory listing would have prevented.
7. **Never tune a test to match a bug.** If a fix changes behaviour, the test changes because the behaviour was wrong and the evidence doc says why — the golden-master warning (F-063).
8. **Line numbers cite the pre-fix file** as named in the source review, unless the entry says otherwise. The 1 Dec gate scripts were rewritten in the fix rounds; a pre-fix line number will not match the current file.

## Counts at seeding

| Severity | Count |
|---|---|
| CRITICAL | 22 |
| HIGH | 14 |
| MEDIUM | 19 |
| LOW | 12 |
| LOW/MEDIUM | 3 |
| **Total** | **70** |

| Status | Count |
| open | 12 |
| fixed | 12 |
| verified | 46 |
| **Total** | **70** |

**Sources seeded from:** the Gstack /review of the 1 Dec gate code (`gstack_review_report_2026-12-01.md`, 45 findings — the report's "46" is a counting slip by one; 45 is the correct count), the focused follow-up review (`fix_review_report_2026-12-01.md`, 11 findings), and the import-proposal review (`oracle_import_proposal_review_2026-12-01.md`, 13 findings: 4 HIGH + 4 MEDIUM + 5 LOW). The 45 Gstack findings were verified closed by the focused review's spot-checks; the item-3 builder did **not** re-probe each one — their status rests on that review, as each entry's Verifier field says. The 11 focused-review findings were fixed in the follow-up round the same afternoon; their Verifier field records the 152-test suite run, not a second independent review. F-070 was added after seeding on the coordinator's instruction (1 Dec 2026, same day): the "22 divisions" claim vs the verified 21.

---

## Entries

### F-001 — is_srl() is case-sensitive, SRL guard evadable by spelling

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §A1
- Claim: The SRL guard matches 'SRL' in the league and names ending 'Srl' only, so a 'srl'/'SRL' spelling evades it.
- Evidence: gstack_review_report_2026-12-01.md §A1; run_checklist.py:39 (pre-fix). Observed data uses 'Srl', so latent.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Case-insensitive SRL match.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-002 — acq-count masks a FAIL with a WARN

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §A2
- Claim: An if/elif chain means a sweep-totalNum mismatch (WARN) hides events with no market inventory (FAIL) when both hold.
- Evidence: gstack_review_report_2026-12-01.md §A2; run_checklist.py:121 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Both conditions evaluated independently.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-003 — acq-identity claims a level check it never performs

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §A3
- Claim: Evidence says 'level labelled per verdict' but the code only checks eventId uniqueness in events.json; a verdict with no level field still passes.
- Evidence: gstack_review_report_2026-12-01.md §A3; run_checklist.py:129 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Verdicts scanned for the Senior/U21/U23/Women's label.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-004 — acq-enrich trusts self-reported coverage

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §A4
- Claim: Missing coverage shares default to 1 (100%), a None share crashes with TypeError, and claimed shares are never spot-checked against the verdicts.
- Evidence: gstack_review_report_2026-12-01.md §A4; run_checklist.py:131 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Keys required, shapes validated, sample spot-checked.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-005 — Validator gates only top_10 / top_40 slips

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B1
- Claim: Slip membership and the R19/R24/R26 loop hardcode the two names, so on the 22-category daily board the other 20 categories' legs are never checked and their DNB/halves failures are downgraded to WARN.
- Evidence: gstack_review_report_2026-12-01.md §B1; validate_board.py:87,145 (pre-fix). Five independent confirmations (core, maintainability CRITICAL, API contract, testing, adversarial F7).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Every slips-dict entry with a legs list is gated.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-006 — Validator crashes instead of FAILing on malformed verdicts

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B2
- Claim: float(x['odds']) with odds None raises TypeError; p_win = 0 raises ZeroDivisionError in the R25 fair-odds computation; missing eventId raises KeyError; raw_prob '72%' raises ValueError; combined_score None raises TypeError. One bad verdict aborts the whole gate with a traceback.
- Evidence: gstack_review_report_2026-12-01.md §B2; validate_board.py (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Per-verdict try/except recording FAIL; corrupt input files print RESULT: FAIL and exit 1.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-007 — Checklist reports PASS when the validator never ran

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B3
- Claim: val_status() returns PASS whenever a rule has no recorded findings; it never distinguishes 'ran, clean' from 'did not run'. If slips.json is missing/empty/corrupt, or the validator crashes (stderr discarded, only stdout read), items an-no-under, an-dnb, an-halves, an-rule21 and an-score all record PASS claiming 'no findings'.
- Evidence: gstack_review_report_2026-12-01.md §B3; run_checklist.py:97 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Validator runs whenever verdicts exist; val_status returns PENDING/FAIL, never PASS, when the validator did not run or errored; stderr captured into evidence.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-008 — R17 Under-ban evaded by totals-family market names

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B4
- Claim: is_under() matches market-name spellings only ('Over/Under', 'O/U', 'Total Goals'). A SELECTION on '2nd Half - Total' outcome 'Under 2.5' and on '2nd Half - Away Team Total' outcome 'Under 1.5' both PASS; 'Double Chance & Total', '1st Half - 1X2 & Total', 'Halftime/Fulltime & Total' and 'Both Halves Over 1.5' with outcome 'No' also escape. Those names exist in the 1 Dec inventory.
- Evidence: gstack_review_report_2026-12-01.md §B4; validate_board.py:40 (pre-fix). Demonstrated by probe; control 'Over/Under' correctly FAILs.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Under direction detected from outcome/specifier semantics, not a name allowlist (totals family only). Residual GG/NG-variant hole is a separate finding, F-048.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code). All five totals-family evasions verified FAIL after the fix; is_under_text masking verified against all 45 real original_under_market values (0 false negatives).

### F-009 — R13 halves cross-check is blind in three ways

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §B5
- Claim: (a) It silently passes when the 1X2 win rate is unparseable — parse_1x2_win's regexes do not match the live batch text format ('Home @1.06 raw 87% vs 89.5%'), so the regex fallback is effectively dead; Almere and NAC on the live board match neither regex. (b) The check is symmetric (abs(...) > 10) while its docstring says only an implied match-win exceeding the 1X2 win by >10 is certainly wrong. (c) The fallback is side-blind: it returns the first H/A number regardless of which side the verdict selected.
- Evidence: gstack_review_report_2026-12-01.md §B5; validate_board.py:133 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). 'Cannot cross-check' reported (FAIL if in a slip, WARN otherwise); check made one-sided as documented; 1X2 parse made side-aware.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-010 — R22 silently skips verdicts with no score breakdown

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §B6
- Claim: if bd: guards the recompute, so a combined_score of 99.0 with no breakdown passes unverified; and there is no range check, so consistently inflated components (confidence 150, edge 999, score 200) pass because the weighted sum still matches.
- Evidence: gstack_review_report_2026-12-01.md §B6; validate_board.py:110 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Missing breakdown on a SELECTION is a finding; components/total range-checked to [0, 100] before recompute.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-011 — No sanity bounds on DNB probabilities

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §B7
- Claim: p_win/p_draw outside [0,1], or p_win + p_draw > 1, produce nonsense EV edges that are compared as if meaningful; p_win = 0 crashes (see F-006).
- Evidence: gstack_review_report_2026-12-01.md §B7; validate_board.py:121 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Validated 0 < p_win <= 1, 0 <= p_draw < 1, p_win + p_draw <= 1 before computing fair; FAIL on violation.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-012 — No Double Chance arithmetic check exists

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §B8
- Claim: The checklist item and plan rule 25 claim 'DNB/DC arithmetic', but only market == 'Draw No Bet' is checked — exact-string, so a DNB under any variant name escapes too, and no DC edge is ever verified.
- Evidence: gstack_review_report_2026-12-01.md §B8; validate_board.py (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). DC branch mirroring the DNB EV check (fair DC odds from the complement win probability); DNB matched by family/name normalisation.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-013 — R24 does not check specifier, and FAILs where the docstring says WARN

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §B9
- Claim: The docstring promises market_id + specifier + outcome, but only market_id and outcome are tested; a leg whose specifier was dropped upstream (None) passes. And the R24 bookAs check appends to fails for every SELECTION verdict, slip or not, while the docstring defines FAIL as slip verdicts plus structural checks only.
- Evidence: gstack_review_report_2026-12-01.md §B9; validate_board.py:136,154 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). FAIL when specifier is None ('' stays valid for line-free markets); non-slip R24 failures route to WARN.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-014 — R19 trusts the slip leg's self-reported fields

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B10
- Claim: A missing raw_prob defaults to 100 and passes the >=65 bar; the check reads the slip's copy of raw_prob, not the verdict's, so a stale or inflated copy passes while the verdict says <65; and the pivot exemption keys on an unverified boolean — any leg can set pivoted=true and dodge the bar with no evidence of a pivot.
- Evidence: gstack_review_report_2026-12-01.md §B10; validate_board.py:151 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Missing raw_prob defaults to 0 (fail closed); compared against the verdict's raw_prob via byid; pivoted legs must carry the original Under market, verified Under-direction via is_under().
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-015 — R21 no-bet reasons are free-text keywords, never verified against the packet

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §B11
- Claim: Allowed reasons are substring matches ('kick', 'started', 'no market', 'srl', 'buffer', 'data void'), so 'fixture postponed' / 'match abandoned' / 'no usable data' FAIL the board while 'no markets offered' passes even when the event has a full inventory and 'kicked off' passes even when kickoff is hours away — the validator never receives events.json.
- Evidence: gstack_review_report_2026-12-01.md §B11; validate_board.py:102 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Structured no_bet_reason_code from a fixed enum, cross-checked against the packet (markets present, kickoff time, data presence).
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-016 — R26 never compares a slip leg's bookAs fields to its verdict

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §B12
- Claim: Each leg is checked only for being a SELECTION, raw_prob >= 65 and market_id/outcome presence. A leg whose market_id, specifier or outcome was corrupted during slip construction passes, and the binder trusts the leg — E3 would book a different market than was analysed.
- Evidence: gstack_review_report_2026-12-01.md §B12; validate_board.py:145 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). FAIL when the leg's (market_id, specifier, outcome) differs from its verdict's.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-017 — Duplicate eventIds in the verdicts file are never checked

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B13
- Claim: byid = {x['eventId']: x for x in vs} silently keeps the last copy, so R26/R19 can validate a slip leg against the wrong verdict copy.
- Evidence: gstack_review_report_2026-12-01.md §B13; validate_board.py:144 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). FAIL on duplicate or missing/null eventIds before building byid.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-018 — an-checklist verifies key names, not coverage

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B14
- Claim: It FAILs only on non-canonical evaluated_families keys and WARNs only when the dict is empty. Demonstrated: a verdict evaluating only 1x2 passes with 'canonical keys only' — the exact failure mode Peter's 1 Dec cross-check exposed. events.json (the offered inventory) is already loaded in the same script.
- Evidence: gstack_review_report_2026-12-01.md §B14; run_checklist.py:152 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Each verdict's evaluated_families compared against the families the event's inventory actually offers; FAIL on missing families.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-019 — an-halves-data checks half the rule

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §B15
- Claim: It checks half-level data presence but never asserts the H2H minimum-5-meetings rule its title requires, and it only covers Both Halves selections — Win Either Half selections depend on half-level data just as much (rule 13) but are never checked.
- Evidence: gstack_review_report_2026-12-01.md §B15; run_checklist.py:171 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Extended to Win Either Half; H2H minimum asserted.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-020 — an-previews enforces half the required bar

- Date: 2026-12-01
- Severity: LOW
- Source: gstack_review_report_2026-12-01.md §B16
- Claim: Code enforces >=5 previews for the top 20; plan rule 16 requires the full 10-source treatment for the top ~20 plus every near-gate and uncertain fixture. Near-gate/uncertain fixtures are never checked at all.
- Evidence: gstack_review_report_2026-12-01.md §B16; run_checklist.py:178 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Enforces >=10 for the top 20; near-gate/uncertain fixtures checked too; template text reconciled with rule 16.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-021 — load() conflates corrupt with absent

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B17
- Claim: It catches every exception and returns the default, so a truncated verdicts.json makes the checklist exit 0 with every analysis item N/A ('no verdicts file') and slip-validate PENDING — the checklist passes a run whose verdicts file is garbage. Same for corrupt slips/booking/codes.
- Evidence: gstack_review_report_2026-12-01.md §B17; run_checklist.py:31 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). 'File absent' distinguished from 'file present but unparsable'; the affected items FAIL with the parse error as evidence.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-022 — The exit gate is fail-open for PENDING

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §B18
- Claim: It returns 1 only when a blocking item is FAIL, so a blocking item left PENDING (validator never ran, booking never happened) does not stop the run. Combined with F-021, a run where validation/booking never ran exits 0.
- Evidence: gstack_review_report_2026-12-01.md §B18; run_checklist.py:327 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). --final mode added: any blocking item not PASS fails the run; PENDING tolerated only for interim runs.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-023 — slip-build evidence is clobbered by the R19 status

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §B19
- Claim: The cap/duplicate checks set slip-build, then line 210 overwrites it with the R19 validator status — when both fail, the cap violation disappears from the output.
- Evidence: gstack_review_report_2026-12-01.md §B19; run_checklist.py:210 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Cap/dup evidence combined with R19 evidence instead of overwritten.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-024 — book-verify passes a slip whose E3 call FAILED and produced no code

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C1
- Claim: It never checks b.get('code') is non-null or b.get('error') is empty. Demonstrated: a booking file with code=None, error='E3 bizCode=50001', requested=10, booked=10, totalOdds=None yields book-verify PASS, book-live PASS, book-buffer PASS, slip-merge PASS, exit 0.
- Evidence: gstack_review_report_2026-12-01.md §C1; run_checklist.py:246 (pre-fix). Probe demonstrated.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). FAIL when any slip has error set or code None; totalOdds None treated as a problem; separate coded count added.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-025 — The book-* checks pass vacuously on a wrong-schema booking file

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C2
- Claim: They iterate booking.get('slips', {}) and treat a missing slips key as 'nothing to check'. Demonstrated with the real booking_v5.json (flat schema, no slips key): book-live PASS '0 legs dropped', book-buffer PASS, book-verify PASS — while that file actually dropped 2 of 40 legs. Only slip-merge FAILs, and only by accident.
- Evidence: gstack_review_report_2026-12-01.md §C2; run_checklist.py:231 (pre-fix). Demonstrated on real booking_v5.json.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Booking file schema validated first; FAIL the book-* items when it lacks the expected {'slips': {...}} shape; one canonical booking schema pinned across all scripts.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-026 — A ticket-legs mismatch is only a printed warning, and the delivered total is then wrong

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C3
- Claim: If the E3 ticket contains fewer selections than were bound (server-side drop), the code prints 'WARNING: ticket legs X != booked Y' and still records the code with totalOdds from all bound legs; book-verify never reads ticket_legs. Peter would be handed a code whose real total differs from the reported total, with fewer legs than listed.
- Evidence: gstack_review_report_2026-12-01.md §C3; book_v6_corrected.py:204, book_over15_3odds.py (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). ticket_legs != booked treated as a slip error (recorded, code not delivered); FAILed in book-verify.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-027 — A crash mid-run loses already-booked codes

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C4
- Claim: Booking results are written only at the end of main(), after both slips are booked. A crash during the second slip leaves the first slip's code live on Bookie with no record anywhere — an orphan code that can never be delivered or audited, and a second run would book the slip again. The run history already records this exact failure (service restart mid-run, unknown orphan codes).
- Evidence: gstack_review_report_2026-12-01.md §C4; book_v6_corrected.py:231, book_over15_3odds.py:237 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Each slip's code journaled to disk immediately after its E3 success (write-through per slip, in a finally), before booking the next.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-028 — The E3 share-code POST is retried up to 5 times although it is not idempotent

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C5
- Claim: post_json retries on any exception, including a lost/truncated response after the server already created the code. No idempotency key is sent and no share-code read endpoint is used. A retry after a successful-but-unseen POST creates a second live code; the run records only the last one. Orphan codes from exactly this mechanism are already a known problem in this run's history.
- Evidence: gstack_review_report_2026-12-01.md §C5; book_v6_corrected.py:40, book_over15_3odds.py:52 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Retry only when no HTTP response was received at all (curl failure with empty stdout); on a received-but-unparseable response, surface the ambiguity instead of re-POSTing.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-029 — Re-running a booking script books the same slips again

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §C6
- Claim: Neither script checks whether its output booking file already holds a code for the slip. A manual re-run (after a crash, or a retry of a 'failed' run) creates fresh codes and orphans the earlier ones. The daily cron's guard (skip if today's report + codes exist) does not protect a direct re-invocation.
- Evidence: gstack_review_report_2026-12-01.md §C6; both book scripts (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Refuse to book a slip that already has a code in the output file unless --force is passed.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-030 — One malformed event aborts the entire booking run

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C7
- Claim: book_slip() calls bind_live() with no try/except, so a non-numeric estimateStartTime, a non-numeric live odd, or an unexpected E2 JSON shape raises out of the leg loop and kills the script mid-run — after earlier slips may already be booked and, per F-027, unrecorded.
- Evidence: gstack_review_report_2026-12-01.md §C7; book_v6_corrected.py:172, book_over15_3odds.py:172 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Each leg's bind wrapped in try/except; leg recorded as unmatched with reason bind_error:<type>; slip continues; slip fails only if zero legs bind.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-031 — The bind_live fallback chain has zero test coverage

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §C8
- Claim: It is the exact logic behind the two booking bugs in this project's own history (v5 bookAs abbreviation bug; v6 market-name bug), and the near-identical chain is duplicated in both scripts.
- Evidence: gstack_review_report_2026-12-01.md §C8; book_v6_corrected.py:72, book_over15_3odds.py:88 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). 22 binder tests with canned E2 payloads (exact, outcome-prefix, market-id, market-id-outcome uniqueness, specifier-tolerant only when the outcome carries the line, name-normalised, BOOK_AS_NOT_OFFERED, kickoff_too_close/kickoff_unknown/already_started, fetch retry).
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-032 — book-verify is circular and slip-merge compares eventIds only

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §C9
- Claim: The total is recomputed from the same bound_odds that produced totalOdds, so the comparison can never disagree on a substitution; slip-merge compares only eventId sets. A booking that bound a different market than the slip specified (e.g. via a fallback) passes both.
- Evidence: gstack_review_report_2026-12-01.md §C9; run_checklist.py:220,250 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Bound marketId + specifier recorded in booked_legs; the (marketId, specifier, outcome) triple compared against the slip leg's triple, FAIL on mismatch; bound_odds vs analysed_odds kept as an informational drift note only.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-033 — book-verify FAILs on any legitimate drop

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C10
- Claim: It FAILs whenever requested != booked, which contradicts book-live/book-buffer in the same checklist: those explicitly allow drops for market_gone/kickoff_too_close, and the v5 run (38/40, two genuinely unbookable legs) was a legitimate delivered outcome. The first future run with one legitimate drop under the standard schema fails a blocking item.
- Evidence: gstack_review_report_2026-12-01.md §C10; run_checklist.py:252 (pre-fix). v5 run 38/40 as the legitimate-drop example.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). requested != booked allowed when every shortfall leg is accounted for in unmatched with an allowed reason; FAIL only on an unaccounted shortfall.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-034 — The book-live/book-buffer allowlist does not match the binder's real vocabulary

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C11
- Claim: Grounded across all 8 booking files in the run folder: the only unmatched reason ever seen is 'BOOK_AS_NOT_OFFERED'; 'market_gone' is never emitted by any booking script, while bind_live() does emit 'fetch_failed:bizCode_X' and 'already_started:<status>' — both legitimate, expected outcomes. The first leg dropped for either reason FAILs two blocking items.
- Evidence: gstack_review_report_2026-12-01.md §C11; run_checklist.py:234 (pre-fix). Grounded across all 8 booking files in ~/workspace/daily-runs/2026-12-01/.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Allowlist aligned with the binder's real vocabulary, including the fetch_failed: / already_started: prefixes; phantom 'market_gone' removed or made emitted by the binder.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-035 — book-verify never checks that a booked slip HAS a codes.json entry

- Date: 2026-12-01
- Severity: HIGH
- Source: gstack_review_report_2026-12-01.md §C12
- Claim: if c and ... means a booked slip with no codes.json entry at all records no problem; extra codes in codes.json (orphans) are never flagged; the superseded-codes list is never verified although the template promises 'superseded codes listed as never-to-use'.
- Evidence: gstack_review_report_2026-12-01.md §C12; run_checklist.py:254 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). FAIL when a booked slip has no codes.json entry; codes.json entries with no matching booking slip flagged; superseded list verified present and no superseded code delivered.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-036 — Over 1.5 legs are selected by home-team substring match, guarded only by an assert

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §C13
- Claim: 'Coventry City' in x['home'] matches the real club, its U21 side and its SRL side alike — the identity hazard plan rule 11 warns against. With a Senior+Junior pair both holding an Over 1.5 selection, the lookup finds 2 hits and the AssertionError aborts the whole booking with no output. And assert is stripped under python3 -O: zero hits then raises IndexError and multiple hits silently take the first match.
- Evidence: gstack_review_report_2026-12-01.md §C13; book_over15_3odds.py:226 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Legs resolved by eventId, with an explicit check (not assert) raising a clear error on zero or multiple matches.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-037 — Transient E2 errors drop legs instead of being retried

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §C14
- Claim: A non-10000 bizCode returns fetch_failed:bizCode_... immediately, while transport/parse failures are retried 3x. A transient server-side error ('system busy') drops the leg outright.
- Evidence: gstack_review_report_2026-12-01.md §C14; bind_live (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). E2 fetch retried once on a non-10000 bizCode.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-038 — Missing kickoff data skips the buffer check entirely

- Date: 2026-12-01
- Severity: LOW
- Source: gstack_review_report_2026-12-01.md §C15
- Claim: When estimateStartTime is absent the kickoff-buffer check is skipped and a null matchStatus is treated as 'not started', so a match whose start data is missing could be bound after kickoff (E3 would most likely reject it, but the local guard is supposed to catch it).
- Evidence: gstack_review_report_2026-12-01.md §C15; both book scripts (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Missing kickoff data treated as unverifiable; leg skipped (kickoff_unknown).
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-039 — slip-build never checks the category list

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §C16
- Claim: It checks only leg counts (<=40) and per-slip eventId uniqueness, although its template verify text promises '22 categories, max 40 legs, ranked by combined score; no Agree/Modify slips, no All-selections slip'. It never checks category names against the approved 22, never verifies legs are ordered by combined score, and never rejects banned slip types.
- Evidence: gstack_review_report_2026-12-01.md §C16; run_checklist.py:203 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Names checked against the approved 22; legs verified sorted by combined_score descending; FAIL on any banned category name.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-040 — checklist.html renders evidence unescaped — stored HTML injection from feed data

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §D1
- Claim: The fragment interpolates {x['evidence']}, {x['title']} and {x['rule']} raw. Evidence carries team names, market names and drop reasons from the Bookie API and agent-written verdicts — external, untrusted data. A <script> or </table> smuggled in a team or market string would execute when the fragment is opened in a browser. build_report.py's renderer escapes the same fields correctly, so the two renderers have already diverged.
- Evidence: gstack_review_report_2026-12-01.md §D1; run_checklist.py:312 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Fragment escaped with html.escape; badge colours shared via checklist.json.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-041 — Non-atomic checklist writes + a crash-on-corrupt-JSON report loader = a killed run kills the delivery

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §D2
- Claim: The checklist is written with a plain open(...,'w') (not atomic), and build_report.py load() does an unguarded json.load. If the run is killed mid-write (a service restart mid-run is already a known event in this environment), checklist.json is left truncated and the report build dies with JSONDecodeError — no report.html, no 06:00 delivery. Same crash class in checklist_section(): the badge-colour lookup {...}[x['status']] raises KeyError on any unexpected status, and x['title']/x['rule'] raise on a missing key.
- Evidence: gstack_review_report_2026-12-01.md §D2; run_checklist.py, build_report.py:28 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Atomic write via temp file + os.replace; tolerant load and .get() with a default colour.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-042 — checklist_section() renders whatever checklist.json is present with no check that it describes this board

- Date: 2026-12-01
- Severity: CRITICAL
- Source: gstack_review_report_2026-12-01.md §D3
- Claim: No version, hash, date or board fingerprint is compared against the verdicts/slips being reported. A stale checklist from an earlier board version (e.g. the v6_corrected checklist appended to a v3 report, or a checklist from before a re-book) is displayed as the current run's verification.
- Evidence: gstack_review_report_2026-12-01.md §D3; build_report.py:670 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Verdicts/slips file hashes (fingerprint) recorded in checklist.json and verified in checklist_section(); mismatched checklist refused or labelled stale.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-043 — rep-build only checks that report.html exists

- Date: 2026-12-01
- Severity: LOW
- Source: gstack_review_report_2026-12-01.md §D4
- Claim: n_cards is computed and never used; a report.html containing zero fixture cards still passes.
- Evidence: gstack_review_report_2026-12-01.md §D4; run_checklist.py:270 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Parsed fixture/card count compared against len(vs); FAIL/WARN on mismatch; Selection/No-bet badge tallies checked.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-044 — Dead code cluster

- Date: 2026-12-01
- Severity: LOW
- Source: gstack_review_report_2026-12-01.md §D5
- Claim: VALIDATOR ternary prefers a nonexistent validate_board.json; unused math import; unused n_cards; unused path in checklist_section(); BADGE colour dict duplicated in both files.
- Evidence: gstack_review_report_2026-12-01.md §D5; run_checklist.py:16,21,270, build_report.py:674 (pre-fix).
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). Dead code deleted; badge map shared.
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-045 — No regression tests exist for the gate code

- Date: 2026-12-01
- Severity: MEDIUM
- Source: gstack_review_report_2026-12-01.md §D6
- Claim: The validator rules, checklist items, booking bind fallbacks and report checklist rendering have no tests; every finding above was verified by ad-hoc probes, not by a suite that would catch a future edit silently breaking a gate.
- Evidence: gstack_review_report_2026-12-01.md §D6; whole candidate set (pre-fix). No test files existed.
- Status: verified
- Fix: Fix-all-45 round, 1 Dec 2026 ~16:03 WAT (gate/booking/report scripts rewritten and hardened; 114-test regression suite added). 114-test regression suite added (tests/run_tests.py, exit non-zero on failure), run in the pipeline before booking. Suite is 152 tests after the follow-up fixes; verified green by the item-3 builder on 1 Dec 2026 (Ran 152 tests in 5.139s, OK).
- Verifier: Focused review 1 Dec 2026 ~16:30 WAT (fix_review_report_2026-12-01.md, 'Verified closed' spot-checks, each re-probed against the fixed code).

### F-046 — --final exits 1 on a clean board: rep-deliver is PENDING by design at checklist time

- Date: 2026-12-01
- Severity: CRITICAL
- Source: fix_review_report_2026-12-01.md finding 1
- Claim: run_checklist.py: rep-deliver is blocking: true in run_checklist.json, and main() sets it PENDING whenever --delivered is not passed. But the pipeline runs the checklist after booking and before the report is built and delivered — delivery has not happened yet, so rep-deliver is necessarily PENDING. The --final gate (any blocking item FAIL or PENDING stops the run) therefore cannot pass a clean run. Both updated crons wire exactly this state, so the 22:00 early pass and the 2 Dec 04:15 pipeline would halt at the checklist step on a clean board.
- Evidence: fix_review_report_2026-12-01.md finding 1; probe1.py probe A: clean synthetic board (1 selection, full booking, code ABC123, ticket_legs = booked = 1, totals recompute) run with --final gives exit 1, zero FAILs, one PENDING item: rep-deliver.
- Status: verified
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). rep-deliver exempted from the --final PENDING check (a WARN on a blocking item still does not stop a run). Both crons gained an explicit close-out step (re-run the checklist with --delivered + --final after delivery).
- Verifier: Coordinator end-to-end verification 1 Dec 2026 ~16:30 WAT: clean board + --final exits 0 with and without --delivered; no-booking board + --final exits 1 (recorded in MEMORY.md).

### F-047 — run_checklist.py crashes instead of FAILing on batch-shaped input

- Date: 2026-12-01
- Severity: HIGH
- Source: fix_review_report_2026-12-01.md finding 2
- Claim: (a) evaluated_families as a list of dicts — the shape the real 1 Dec board records on all 180 verdicts — makes set() raise TypeError: unhashable type: 'dict'; the script dies with a traceback and no checklist.json is written at all. (b) combined_score=None crashes the an-previews sort (TypeError comparing NoneType); a combined_score recorded as a string crashes the same way.
- Evidence: fix_review_report_2026-12-01.md finding 2; (a) reproduced by running the checklist on a copy of the real run folder; (b) probe1.py probe D.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). Every shape assumption in the checklist guarded the way the validator was guarded for F-006: wrong-shaped input FAILs its item, never crashes the gate. Regression tests added for both inputs.
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-048 — R17 still evaded by GG/NG-variant market names

- Date: 2026-12-01
- Severity: HIGH
- Source: fix_review_report_2026-12-01.md finding 3
- Claim: validate_board.py: is_under() flags BTTS/GG only on the exact names m in ('BTTS', 'GG/NG'). Live inventory names offering a bare No outcome escape it: '1st Half - GG/NG', '2nd Half - GG/NG', 'Home Team Or GG/NG', 'Away Team Or GG/NG', 'Draw Or GG/NG', 'GG/NG 2+', 'No Draw Both Teams To Score Y/N', 'Over/Under & GG/NG', '1X2 & GG/NG', 'DC & GG/NG', 'Double Chance & GG/NG', 'DC & 1st Half Both Teams Score'. The totals-family evasions from F-008 are all closed; the GG/NG family was fixed by exact-name match, not by the outcome semantics the review prescribed. The corrected 1 Dec board has no such selection, so this is a future-board hole, not a delivered-board problem.
- Evidence: fix_review_report_2026-12-01.md finding 3; table of 12 escaping market names, all present in the 1 Dec events.json inventory.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). BTTS direction flagged by family semantics: market name contains a BTTS marker (GG/NG, BTTS, Both Teams) and the outcome is the No side (No alone, or ending in '& No' / '& no'). Includes the main-thread one-liner closing a Both Halves endswith hole in is_under_text. The 1st/2nd Half GG/NG mixed outcomes Yes/No / No/Yes are deliberately NOT flagged (one half is NG — a judgment call, noted in the code). Tests added for the variant names.
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-049 — R13 cross-check silently defeated by p_win_match recorded as a percent

- Date: 2026-12-01
- Severity: MEDIUM
- Source: fix_review_report_2026-12-01.md finding 4
- Claim: validate_board.py: parse_1x2_win() returns float(x['p_win_match']) * 100 with no bounds check. A Win Either Half verdict with p_win_h1=0.34, p_win_h2=0.55, p_win_match=28.7 (percent, not probability) gives exit 0, no R13 finding — w1x2 becomes 2870, so implied minus w1x2 can never exceed 10. The control with p_win_match=0.287 correctly FAILs (implied ~41% vs 28.7%, gap 12). The DNB/DC checks got bounds validation (F-011); R13 did not get any.
- Evidence: fix_review_report_2026-12-01.md finding 4; probe3.py.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). All three rates (p_win_h1, p_win_h2, p_win_match) bounds-checked to [0, 1] before use; a value outside [0, 1] is a finding, same as F-011.
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-050 — Wrong-shape or empty verdicts file makes the checklist exit 0, all N/A

- Date: 2026-12-01
- Severity: MEDIUM
- Source: fix_review_report_2026-12-01.md finding 5
- Claim: A verdicts.json that parses but is not a list and has no verdicts key ({'foo': 1}), or an empty list ([]), makes every analysis item N/A and slip-validate N/A, and the checklist exits 0. The validator itself FAILs on both inputs (RESULT: FAIL, exit 1), but run_checklist.py never runs it — if vs: is false, so the validator is skipped and the items go N/A. F-021 closed the corrupt (unparseable) case; the parseable-but-wrong-shape and empty cases are the same hole one step over.
- Evidence: fix_review_report_2026-12-01.md finding 5; probe1.py probes B/C.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). 'Verdicts file present but yields no verdicts' treated as FAIL on the analysis items (and slip-validate), or the validator run regardless with its RESULT: FAIL driving the items.
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-051 — C9 triple check is silently skipped when the booking file records no bound ids

- Date: 2026-12-01
- Severity: MEDIUM
- Source: fix_review_report_2026-12-01.md finding 6
- Claim: run_checklist.py, book-verify: a booked leg with bound_market_id is None and bound_specifier is None is skipped with the note 'triple check skipped: booking file predates bound-marketId recording' — and book-verify still PASSes. Verified: a booking whose legs carry no bound ids gives book-verify: PASS; the same booking with bound ids present and the outcome changed to 'Under 1.5' gives book-verify: FAIL. The skip is necessary for the pre-fix 1 Dec booking file, but it is unconditional: any future binder that drops the bound-id fields — or a hand-edited booking file — bypasses the C9 verification entirely, with only a note in the evidence.
- Evidence: fix_review_report_2026-12-01.md finding 6; probe3.py.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). FAIL (or WARN on a blocking item with a separate flag) when a booking file from a run after the fix lacks bound ids; the skip kept only for files that predate the fix (e.g. by version/date).
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-052 — R19 trusts the slip leg's raw_prob when the verdict is silent

- Date: 2026-12-01
- Severity: LOW/MEDIUM
- Source: fix_review_report_2026-12-01.md finding 7
- Claim: _check_slip_leg uses the leg's value when the verdict has none (raw = raw_leg if raw_leg is not None else raw_verdict) and only FAILs when both are missing. The F-014 fix was 'compare against the verdict's raw_prob' — when the verdict has none, the leg's copy is unverifiable and should not be trusted. The existing test (test_missing_raw_prob_fails_closed) sets raw_prob=None on the verdict and the leg (same dict), so it only covers the both-missing case.
- Evidence: fix_review_report_2026-12-01.md finding 7; probe4.py: leg raw_prob=80, verdict raw_prob missing gives exit 0, no R19 finding.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). FAIL when the verdict has no raw_prob (the leg's copy cannot be verified against anything).
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-053 — R21 missing-code still only WARNs — contradicts the plan as updated

- Date: 2026-12-01
- Severity: LOW/MEDIUM
- Source: fix_review_report_2026-12-01.md finding 8
- Claim: The plan (§6 rule 21, as updated in this fix round) says a missing no_bet_reason_code is a FAIL 'from the 2 Dec run'. The validator (NO_BET branch) still only appends a WARN on a missing code (the migration path for the 1 Dec board, which predates codes). Either the code needs the escalation or the plan needs correcting — as written, code and plan disagree about the 2 Dec run.
- Evidence: fix_review_report_2026-12-01.md finding 8; plan §6 rule 21 vs validate_board.py NO_BET branch.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). Missing code escalated to FAIL (from the 2 Dec run); the 1 Dec board is the last board the WARN migration path covers. Visible in the fixed2 smoke: an-rule21 moved WARN to FAIL on the Morocco v Venezuela Women no-bet (checklist_v6_corrected_fixed2.json: 13 PASS / 3 FAIL / 3 WARN / 2 N/A).
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-054 — Corrupt journal treated as empty — re-books

- Date: 2026-12-01
- Severity: LOW
- Source: fix_review_report_2026-12-01.md finding 9
- Claim: Both book scripts, main(): a corrupt journal file is caught with except Exception: journal = {} and the run proceeds to book slips that may already have live codes. Atomic writes make a corrupt journal unlikely, but fail-closed would refuse to book (or require --force) instead of assuming nothing was booked.
- Evidence: fix_review_report_2026-12-01.md finding 9; both book scripts main().
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). Abort with a clear error on a corrupt journal file.
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-055 — build_report.py main() crashes on confidence=None

- Date: 2026-12-01
- Severity: LOW/MEDIUM
- Source: fix_review_report_2026-12-01.md finding 10
- Claim: build_report.py:867: mean_conf = sum(v['confidence'] for v in verdicts_sorted) — no guard. The v6_corrected board's single NO_BET verdict (Morocco v Venezuela Women, sr:match:76915646) has confidence=None (as do its odds/value_edge), so main() dies with TypeError: unsupported operand type(s) for +: 'float' and 'NoneType' after writing slips.json but before the report. The original 1 Dec verdicts.json has no None confidences, so the 1 Dec delivery was unaffected. This line was not part of the reviewed diff (the review covered only checklist_section()), so it is reported as an observation, not a finding against the fixes — but it is a latent delivery-killer if 2 Dec batches write confidence=None on no-bets (the natural shape for a no-bet).
- Evidence: fix_review_report_2026-12-01.md finding 10; build_report.py:867; verdict sr:match:76915646 in verdicts_v6_corrected.json.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). One-line guard (v.get('confidence') or 0, or skip no-bets in the mean).
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-056 — Minor notes (grouped): R22 docstring/code mismatch; parse_1x2_win on list-form evaluated_families; slip_categories skips a mixed legs list; acq-count self-compares when fixtures.json is absent; acq-identity checks level presence, not membership; slip-build ranking check skipped for string legs; book-verify skips the ticket-legs check when the key is absent

- Date: 2026-12-01
- Severity: LOW
- Source: fix_review_report_2026-12-01.md finding 11
- Claim: Seven small holes: (1) the validate_board.py module docstring lists R22 as a structural (always-FAIL) check, but a missing score_breakdown or an out-of-range component on a non-slip verdict is only a WARN. (2) parse_1x2_win on list-form evaluated_families raises AttributeError ('list' object has no attribute 'get'), caught per-verdict as a misleading R26 'validator error' FAIL. (3) slip_categories silently skips a category whose legs list mixes dicts and non-sr:match: strings. (4) acq-count self-compares when fixtures.json is absent (total=None gives count_ok=True, PASS evidence prints len(events) as the sweep total). (5) acq-identity checks level presence, not membership — a verdict with level='Banana' passes. (6) slip-build ranking check skipped for string legs. (7) book-verify skips the ticket-legs check when the key is absent (ticket_legs is None gives no comparison).
- Evidence: fix_review_report_2026-12-01.md finding 11; seven sub-notes.
- Status: fixed
- Fix: Follow-up fix round, 1 Dec 2026 ~16:14-16:30 WAT (four fix agents + one main-thread one-liner; regression suite grown to 152 tests, all passing). Docstring made to match the code (or vice versa); isinstance(ef, dict) guard in parse_1x2_win; mixed legs lists gated, not skipped; acq-count fails closed when fixtures.json is absent; acq-identity checks level membership in Senior/U21/U23/Women's; string legs get the ranking check or a warning; book-verify treats a missing ticket_legs key as a finding.
- Verifier: Follow-up fix round, 1 Dec 2026; 152-test suite green (verified by the item-3 builder: Ran 152 tests in 5.139s, OK).

### F-057 — Proposal §3 'scoring + CLV already built' is false — no scoring code exists

- Date: 2026-12-01
- Severity: HIGH
- Source: oracle_import_proposal_review_2026-12-01.md §H1
- Claim: The proposal lists 'scoring + CLV' under 'Already built in GOAT AI — do not re-import', but the goal files directory contains only run_checklist.py, run_checklist.json, validate_board.py, send_telegram.py, tests/ and the plan; there is no results-scoring script, no CLV script, and no results.json anywhere in the workspace. The only mention is run_checklist.py:835-843, which checks whether yesterday's results.json exists — it does not write one. The plan itself contradicts the proposal: §13 items 2-3 say automated results fetch/scoring and CLV tracking 'take effect from the 2 Dec run' — i.e. planned, not built.
- Evidence: oracle_import_proposal_review_2026-12-01.md §H1; evidence: goal files directory listing; find over ~/workspace returns no results.json; plan §13 items 2-3.
- Status: open
- Fix: Move 'scoring + CLV' out of 'already built' into a 'planned, not yet built' note. Re-scope entry 5 (or add a 5a): build the results fetch + scoring + CLV plumbing first, then wire grading.py into it — and re-estimate the effort for the combined work. Put 5a before the grading work in the build order.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 5 builder.

### F-058 — Entry 1 imports the single-delivery law without reconciling it with GOAT AI's drafted Telegram delivery

- Date: 2026-12-01
- Severity: HIGH
- Source: oracle_import_proposal_review_2026-12-01.md §H2
- Claim: ORACLE's law (one daily delivery = one HTML document; picks-as-Telegram-TEXT suppressed unless ORACLE_ALLOW_PICKS_TEXT=on) prohibits the codes-text message the pipeline is about to send. GOAT AI's drafted delivery (telegram_cron_amendment_draft.md) does the opposite: 'Telegram carries the same codes + summary text in one sendMessage (1,882 characters for a full 22-category day) and report.html as a document.' Nor can the codes move into the document caption — the caption cap is 1024 chars and the full-day codes text is 1,882.
- Evidence: oracle_import_proposal_review_2026-12-01.md §H2; telegram_cron_amendment_draft.md vs ORACLE process report §2.4.
- Status: open
- Fix: State the adaptation explicitly in entry 1: the HTML document is the canonical delivery; the codes-text message is an allowed companion (the Telegram equivalent of the caption, since the caption cannot hold it); name which artifact is the dedupe key in the ledger. One paragraph.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 1 builder.

### F-059 — Entry 6's first slice, as specified, would not have caught Bradford

- Date: 2026-12-01
- Severity: HIGH
- Source: oracle_import_proposal_review_2026-12-01.md §H3
- Claim: The proposal's effort line says 're-derive only the Top 10 / Top 40 legs from events.json + structured fields, in a separate script', but the Bradford failure was wrong half-win rates recorded in the verdicts' own structured fields (p_win_h1 ~34% / p_win_h2 ~55%, implying a ~48% match win against the 1X2's 28.7%). Re-deriving the arithmetic from those same fields checks the arithmetic — which was never the broken part — and would pass a wrong board. The 'Why' paragraph promises re-derivation from the packet; the effort line specifies the verdicts' structured fields as an input. The two sentences contradict each other, and the effort line is the one a builder would implement.
- Evidence: oracle_import_proposal_review_2026-12-01.md §H3; plan §6 rule 13 extension (Bradford halves rates).
- Status: open
- Fix: Specify the inputs precisely: the first slice re-derives half-win rates from raw half-level data (timeline / match_statistics via events.json + the gismo packet), independent of the verdicts' recorded p_win_h1/p_win_h2; the verdicts' fields are the comparison target, never an input. Same for DNB/DC: re-derive p_win/p_draw from the live 1X2 market, not from the verdicts' p_win/p_draw.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 6 builder.

### F-060 — Entry 4's 'both already exist' is false, and the weekly volume figure is wrong

- Date: 2026-12-01
- Severity: HIGH
- Source: oracle_import_proposal_review_2026-12-01.md §H4
- Claim: The proposal says the backtest harness 'needs the raw-response archive as per-date snapshots + results files (both already exist)' and 'the weekly review moves weights on ~100-180 fixtures a week — mostly noise.' In fact ~/workspace/daily-runs/ contains exactly one date folder (2026-12-01); the only snapshot is 2026-12-01/events.json; there are no results files anywhere (see F-057). And 100-180 is the daily fixture volume (1 Dec: 180) — a week is ~1,000-1,260 scored rows. At the 2 Dec 06:30 review the scored population is v3 (62) + v4 (70) + 93 fallback picks + NU4BPM (38 legs) = ~263 rows over ~180 fixtures with heavy overlap — below the gate's minN 300. So the gate, correctly applied, blocks any weight move at the first review, which contradicts plan rule 26's framing of 2 Dec 06:30 as 'the first weight-fitting point'.
- Evidence: oracle_import_proposal_review_2026-12-01.md §H4; ~/workspace/daily-runs/ listing (one date folder); 1 Dec sweep 180 fixtures.
- Status: open
- Fix: Correct the archive claim (one day deep; grows daily from the 2 Dec run) and the weekly volume (~1,000-1,260 rows/week; the gate's value is in the per-family/per-band slices, not the headline n). State explicitly that 2 Dec 06:30 is a measurement/baseline review under the gate — no weight moves until n>=300 — and update plan rule 26's wording to match, or set a documented interim minN for the first review.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 4 builder.

### F-061 — REVIEW_PASSES = 2 has no defined referent in GOAT AI

- Date: 2026-12-01
- Severity: MEDIUM
- Source: oracle_import_proposal_review_2026-12-01.md §M1
- Claim: ORACLE's two passes are two runs of the LLM analyst review over provisional slips (the rule exists because a review once shipped while the board was rebuilt after it — ~1 leg in 5 had no verdict). GOAT AI has no analyst review pass at all; its review is the validator + the checklist. Entry 6 bundles the constant without saying what pass 1 and pass 2 are in GOAT AI
- Evidence: oracle_import_proposal_review_2026-12-01.md §M1; ORACLE process report §1.
- Status: open
- Fix: Define the two passes (e.g. pass 1 = validate_board.py rule checks, pass 2 = independent verifier re-derivation; or two independent agent reviews of the board) or drop the item from entry 6.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 6 builder.

### F-062 — The WITHHELD page implies a delivery-policy change the proposal doesn't flag

- Date: 2026-12-01
- Severity: MEDIUM
- Source: oracle_import_proposal_review_2026-12-01.md §M2
- Claim: ORACLE delivers a WITHHELD page when validation withholds the board, 'so a blocked morning can never look like a dead worker'. Plan §16 says the opposite for GOAT AI: a FAIL on a blocking item stops the run — 'no booking, no delivery of that part.' Importing the WITHHELD page means delivering something even when the gate fails, and the proposal doesn't say where (this chat? Telegram? both?) or that this changes §16.
- Evidence: oracle_import_proposal_review_2026-12-01.md §M2; plan §16 vs ORACLE process report §2.4.
- Status: open
- Fix: Name it as a decision for Peter (deliver a WITHHELD page naming the failing checks vs deliver nothing on a failed gate) and specify the channel.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 1 builder / Peter.

### F-063 — The golden-master honourable mention would pin buggy outputs if taken literally

- Date: 2026-12-01
- Severity: MEDIUM
- Source: oracle_import_proposal_review_2026-12-01.md §M3
- Claim: 'Freeze 1 Dec's inputs-to-outputs as a behaviour-lock.' 1 Dec's outputs include the v6 board the validator now fails (Bradford halves, DNB not-lose edges) and the corrected board it still fails on 2 items (FCSB DC, Morocco R21). The process report itself warns 'the old suite can ENCODE a defect — headline '12 slips' on a page drawing 9; corrected with the fix, not by changing the test to match the bug.'
- Evidence: oracle_import_proposal_review_2026-12-01.md §M3; validator smoke on the corrected board: 2 FAIL / 24 WARN.
- Status: open
- Fix: Pin the golden master to the corrected board (verdicts_v6_corrected.json + slips_v6_corrected.json) or, better, to the first board that exits the validator clean — and state which files constitute the corpus.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: coordinator / Peter.

### F-064 — Entry 1's deadline is contingent on Peter's Telegram steps, which the build order doesn't acknowledge

- Date: 2026-12-01
- Severity: MEDIUM
- Source: oracle_import_proposal_review_2026-12-01.md §M4
- Claim: Step 1 says entry 1 lands 'before the 2 Dec 06:00 delivery' and 'the ledger must exist before the first send' — but the bot is not created, no token is vaulted, and Peter has not pressed Start. If he hasn't done those by tonight, there is no first Telegram send on 2 Dec and entry 1 cannot be live-tested.
- Evidence: oracle_import_proposal_review_2026-12-01.md §M4.
- Status: open
- Fix: Reframe step 1 as 'before the first Telegram send (target 2 Dec 06:00, contingent on Peter's three setup steps); if Telegram isn't ready, the 2 Dec delivery goes out via chat only and entry 1 lands with the first Telegram send.'
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 1 builder.

### F-065 — Entry 3's acceptance script overlaps the existing suite without a stated delta

- Date: 2026-12-01
- Severity: LOW
- Source: oracle_import_proposal_review_2026-12-01.md §L1
- Claim: run_checklist.py + the 152-test regression suite already are reviewer-runnable scripts with exact expected outputs. The proposal should say in one sentence what the acceptance script adds: evidence anchoring (file/line/probe-output citations per claim) and the F-04 prove-it-can-go-red check. Also, 'one acceptance script per run' over-extends ORACLE's per-phase acceptance script — in GOAT AI it is one script per run folder, which is what run_checklist.py already is. Clarify.
- Evidence: oracle_import_proposal_review_2026-12-01.md §L1.
- Status: fixed
- Fix: Fixed by this item (ORACLE import item 3, 1 Dec 2026). DELTA (stated in acceptance.py header and in evidence_item3.md, one sentence): the suite tests code behaviour; the acceptance script proves a whole RUN's artifacts are present, consistent and reproducible, AND it proves the gate can go red — it builds a deliberately broken copy of the board (one mutated DNB verdict using the banned not-lose edge, one Under-direction selection) and requires the validator to FAIL it (exit 1); if the validator passes the mutant, the acceptance script FAILS.
- Verifier: Item-3 builder, 1 Dec 2026: acceptance.py header carries the delta sentence; tests/test_item3_acceptance.py covers the mutant logic; evidence_item3.md records the full acceptance run against a copy of the 1 Dec run folder.

### F-066 — Entry 5's FH λ-scaling regression test is premature

- Date: 2026-12-01
- Severity: LOW
- Source: oracle_import_proposal_review_2026-12-01.md §L2
- Claim: GOAT AI has no λ code — there is no fitted model until entry 8 — so there is nothing to test yet. The DC de-vig x2 test belongs in entry 5 (validator arithmetic exists today); the FH λ-scaling test belongs with entry 8. Move it.
- Evidence: oracle_import_proposal_review_2026-12-01.md §L2.
- Status: open
- Fix: Move the FH λ-scaling regression test from entry 5 to entry 8; keep the DC de-vig x2 test in entry 5.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 5 builder.

### F-067 — Entry 8 lists P(Under 2.5) as a first-class output without the rule-17 guard in the same breath

- Date: 2026-12-01
- Severity: LOW
- Source: oracle_import_proposal_review_2026-12-01.md §L3
- Claim: Pricing Under 2.5 as a model-internal quantity is consistent with rule 17 (Under markets are priced in the checklist, never selected), but listing it among the outputs that 'fill GOAT AI's biggest gap' reads as a selection candidate unless the proposal says explicitly it is model-internal only — feeding the AH pivot and draw modelling, never a selectable market.
- Evidence: oracle_import_proposal_review_2026-12-01.md §L3; plan §6 rule 17.
- Status: open
- Fix: Say explicitly in entry 8 that P(Under 2.5) is model-internal only — feeding the AH pivot and draw modelling, never a selectable market.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: import item 8 builder.

### F-068 — The shadow bar (n>=150) is kept without engaging the thin-family timing problem

- Date: 2026-12-01
- Severity: LOW
- Source: oracle_import_proposal_review_2026-12-01.md §L4; A7 ratification re-verification
- Claim: (as seeded) The proposal rejects starting lower than n=150 but never quantifies time-to-150 per family; a thin family could take months, stalling the shadow queue.
- Evidence: `shadow.py` module docstring table, re-verified from the live board by the A7 ratifier: `verdicts_v6_corrected.json` (124 fixtures, 123 selections) scaled ×180/124 gives 9 families reaching 150 in <30 days (asian_handicap 3.0d, team_totals 6.5d, double_chance 6.9d, totals 8.6d, draw_no_bet 8.6d, 1x2 9.4d, corners 10.3d, halves 17.2d, btts 25.8d) and 7 thin families (both_halves / to_qualify / goal_bounds 103.3d each; result_and_totals, cards_shots_fouls_offsides, handicap_3way, asian_totals 0 selections). Interim bar implemented: `shadow.py` INTERIM_MIN_N=50, INTERIM_MIN_LOGLOSS_EDGE=0.05, INTERIM_MIN_ROI=0.05, INTERIM_THIN_DAYS=30, with mandatory owner review (`owner_approval_required` always True) and the conditional-promotion tripwire (must clear the full bar by n=150 or demote). Tests: `tests/test_item7_shadow.py::TestPromotionInterimBar` (6 tests).
- Status: fixed
- Fix: Time-to-150 quantified per family (table above) + documented interim bar for thin families, as the seeded fix asked. CLOSE-OUT: this entry replaces the live F-068 block (status `open`); filed from `builds/holistic/A7/findings_entries.md` (A7 ratification, 1 Dec 2026).
- Verifier: A7 ratifier re-computed the table from `verdicts_v6_corrected.json` on 1 Dec 2026 — all 9/7 figures reproduce exactly. Interim-bar tests pass (39/39 item-7 suite).

### F-069 — Citation and wording nits (5 sub-items)

- Date: 2026-12-01
- Severity: LOW
- Source: oracle_import_proposal_review_2026-12-01.md §L5
- Claim: (a) Entry 1 cites workflows/daily_run.md for the WITHHELD page; the process report places it in PIPELINE_MAP.md §4b. (b) §1.2 'an LLM cascade selects under hard gates' is loose — per the code explorer, ORACLE's LLM can only veto/downgrade a leg, never add one or change a number. The proposal's own do-not-import section gets this right; §1.2 should match it. (c) The two explorer reports disagree on whether ORACLE's live method ships any Under-direction pick (product: Under 3.5/4.5 remain, LOW_ENV-gated; process §1: 'Under/BTTS-No never ship'). The proposal follows the product reading without noting the conflict. It doesn't change the decision (don't import either way), but footnote it. (d) The ladder-aware de-vig honourable mention omits the product explorer's caveat that ORACLE's anchor path serves 0 rungs today — adopt the classification, not the anchor. (e) Core/Full slip codes ('Small') understates the surface: it doubles E3 calls, journal entries and codes-table rows (up to 44 codes on a 22-category day), and the <5% Core threshold needs one line reconciling with the plan's sub-1% lottery-ticket labelling.
- Evidence: oracle_import_proposal_review_2026-12-01.md §L5 (a)-(e).
- Status: open
- Fix: Fix the five nits in the proposal: correct the WITHHELD citation; tighten §1.2 to 'LLM vetoes only'; footnote the Under disagreement; adopt the ladder classification, not the anchor; re-estimate Core/Full and reconcile the <5% threshold with the sub-1% lottery-ticket labelling.
- Verifier: Unfixed at register seeding (1 Dec 2026). Owner: coordinator (proposal edit).

### F-070 — "22 divisions" claim vs the verified 21

- Date: 2026-12-01
- Severity: LOW
- Source: Coordinator instruction, 1 Dec 2026 (football-data Phases 1-2 completion: "21 divisions, not 22 as first counted")
- Claim: The football-data module covers 22 divisions. It covers 21: the DIVISIONS list has 21 entries and coverage.json records 21 divisions.
- Evidence: football_data/refresh.py:54-56 — DIVISIONS = ["E0", "E1", "E2", "E3", "SC0", "SC1", "SC2", "SC3", "D1", "D2", "SP1", "SP2", "I1", "I2", "F1", "F2", "N1", "B1", "P1", "T1", "G1"] (parsed with ast: 21 entries, no 22nd); ~/workspace/daily-runs/2026-12-01/football_data/coverage.json — "staleness" has 21 keys (B1, D1, D2, E0, E1, E2, E3, F1, F2, G1, I1, I2, N1, P1, SC0, SC1, SC2, SC3, SP1, SP2, T1). The wrong number is also embedded in code: refresh.py:609 returns the reason string "league not in the 22 divisions (...)" (seen in dryrun_2026-12-01.json for every uncovered league).
- Status: fixed
- Fix: Use 21 in all docs, code and reports — including the refresh.py:609 reason string, which still reads "22 divisions" in the 1 Dec run folder at seeding time. Correction carried in the coordinator's final report.
- Verifier: Item-3 builder verification, 1 Dec 2026: DIVISIONS list parsed from refresh.py (21 entries) and coverage.json staleness keys counted (21). The code-string correction itself is carried in the coordinator's final report, not verified in this file.

### F-071 — min_venue_n: contract says 5, ingestion report says 1

- Date: 2026-12-01
- Severity: LOW/MEDIUM
- Source: E10 build (plan item E10); `builds/holistic/E10/min_venue_n_verdict.md`
- Claim: The two ORACLE methodology reports disagree on `min_venue_n`. The ingestion report (`oracle_methodology_ingestion_features.md`, §3.1 step 9 and §4.5) records `min_venue_n = 1` (≥1 venue match per side or NO BET), quoting an engine message "insufficient stats: venue matches home X, away Y (need 1)". The current-engine report (`oracle_current_engine.md`, §3.1) records `min_venue_n = 5`, citing `contract/method_params.json` `slips.stats` directly.
- Evidence: The two quoted passages (file:line in `builds/holistic/E10/min_venue_n_verdict.md`); grep: `min_venue_n` occurs in `oracle_methodology_ingestion_features.md:431,801` (= 1) and `oracle_current_engine.md:72` (= 5) and `goat_story_selector_merge_design.md:316,325-326` (discrepancy note) and `goat_holistic_implementation_plan.md:154,250` (same note).
- Status: open
- Fix: E10 verdict (binding for the GOAT AI build): 5 binds — the contract value, per the current-engine report's direct contract citation and the B1 design §C6 instruction to read the contract value at implementation time. Full reasoning in `builds/holistic/E10/min_venue_n_verdict.md`. Blast radius small: in GOAT AI it is a thin-data flag threshold, not a filter (rule 21): below-threshold fixtures are flagged `thin_data: true`, shrunk to the league mean, Data < 40, confidence discounted — never no-bet. Follow-up (B1 build): at implementation time, read `slips.stats.min_venue_n` from the contract AND check what the live story-engine code enforces (the "need 1" message). If code enforces 1 while the contract says 5, log that as a further ORACLE contract-vs-code discrepancy here; do not change GOAT AI's value (5) on that basis alone. Confirmed by B1-F1 (F-171).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: B1 builder (E10 carries the same fix). Close criteria: B1 builder records the contract value read + the code behaviour observed, with file/line or command evidence, in this entry; entry moves to fixed, then verified by a second check.

### F-072 — Weather ×0.97 per rain/wind flag — DROPPED entirely (Peter ruling 3, 1 Dec 2026)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E10 build (plan item E10); Peter ruling 3, `builds/holistic/INTEGRATION_RULINGS.md` §3
- Claim: The bad-weather adjustment carried from ORACLE into the B1 design (central estimate: bad weather ×0.97 per rain/wind flag — `goat_story_selector_merge_design.md` §1 step 9 / §5 step 6; holistic plan B1 step 6) is an owner judgement, not a fitted number, and its rain direction is contested by the best-measured evidence found. Kepler Quant measured 6,108 English-league matches (top four divisions, 2022/23–2024/25): rain did NOT lower goals — no rain 2.62 goals/match (n=3,400), light rain <2mm 2.69 (n=1,525); Over 2.5 48.6% dry vs 51.3% light rain; closing prices also did not treat rain as an Under signal. Two other secondary sources disagree with each other (BetsMode: heavy rain 2.41 vs 2.68 dry over 5 PL seasons; FreeSoccerTips: Championship heavy rain ~2.8 vs ~2.5 dry). Wind's effect on the NUMBER of goals is explicitly unclear in the Kepler data (most disruptive to play style, ambiguous on totals). No arXiv paper on weather → goals was found (three searches + the 1 Dec arXiv sweep: no weather paper).
- Evidence: `builds/holistic/E10/research_note.md` (sources S1–S6 with URLs, accessed 1 Dec 2026); Kepler article https://keplerquant.com/blog/weather-in-football-betting. Staged draft filed as `builds/holistic/E10/findings_entries_proposed.md` F-072.
- Status: fixed
- Fix: FIXED BY OWNER RULING — Peter ruling 3 (1 Dec 2026, `builds/holistic/INTEGRATION_RULINGS.md` §3) drops the ×0.97 weather factor entirely: no weather adjustment is applied to expected total goals. The staged draft's proposed action (validate the factor under the A4 significance gate, factor unchanged) is SUPERSEDED and is not filed. Amended plan text (E10 P1/P3/P4): weather only ever drops confidence; it never directly selects an Under-direction market, per rule 17; the ×0.97 per rain/wind flag is dropped entirely. Takes effect from the 2 Dec run. The Kepler evidence is supporting context, not the reason for the drop; the reason is the owner's ruling. Cross-item flag: B1's staged `story_selector.py` still implements the factor (`mu_home *= 0.97` / `mu_away *= 0.97` per rain/wind flag) — the B1 landing owner must remove it there too; and the live pipeline cron's step 6 weather sentence ("shifts totals toward Under") needs a separate cron-body fix.
- Verifier: Peter ruling 3 (1 Dec 2026). No A4-gate validation of a dropped factor is owed.

### F-073 — Proportional de-vig overstates longshot fair probability vs power/Shin — E5 to validate OO-EPC per market family

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E9 build (plan item E9); `builds/holistic/E9/research_note.md` (draft F-071, renumbered F-073)
- Claim: Proportional de-vig overstates longshot fair probability vs power/Shin (122,130-match test: proportional far off, power/additive level-best). E9 reports all three methods + spread. E5 to validate OO-EPC (Goto 2026) per market family on scored data before it becomes any default; FL-GLM parameter fitted per family, never imported with an assumed sign.
- Evidence: `builds/holistic/E9/research_note.md` (sources 11–12, read via the 1 Dec arXiv proposals doc; coordinator re-verified all five load-bearing papers on arxiv.org/abs on 1 Dec 2026); E9 `odds_compare_core.py` reports all three de-vig methods + spread.
- Status: open
- Fix: E5 validates OO-EPC per market family on scored data before it becomes any default (per-family validation gate); FL-GLM parameter fitted per family, never imported with an assumed sign. OO-EPC / FL-GLM NOT adopted as the E9 default — that belongs to E5 (ladder-aware de-vig).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E5 builder (per-family validation).

### F-074 — Secondary-source claim "Shin == additive on two-way markets" is false

- Date: 2026-12-01
- Severity: LOW
- Source: E9 build (plan item E9); `builds/holistic/E9/research_note.md` (draft F-072, renumbered F-074)
- Claim: The secondary-source claim "Shin == additive on two-way markets" is false under the standard Shin inversion (verified: 0.10pp gap on 1.83/1.95). Do not cite it as exact; E9 code + tests record the corrected position.
- Evidence: `builds/holistic/E9/research_note.md`; verified 0.10pp gap on 1.83/1.95; E9 `odds_compare_core.py` + tests record the corrected position.
- Status: open
- Fix: Do not cite "Shin == additive on two-way" as exact. E9 code + tests already record the corrected position.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E9 builder.

### F-075 — Bookmaker margin varies by league

- Date: 2026-12-01
- Severity: LOW
- Source: E9 build (plan item E9); `builds/holistic/E9/research_note.md` (draft F-073, renumbered F-075)
- Claim: Bookmaker margin varies by league (Coventry 1.8% NG / 3.0% MSport vs Arnett Gardens 8.0% / 9.4%). Any "market average margin" quoted in reports must name the leagues it covers; per-fixture margins are the honest unit.
- Evidence: `builds/holistic/E9/research_note.md`; Coventry v Ipswich 1.8% (Bookie NG) / 3.0% (MSport) vs Arnett Gardens 8.0% / 9.4% (measured 1 Dec 2026).
- Status: open
- Fix: Any "market average margin" quoted in reports must name the leagues it covers; per-fixture margins are the honest unit.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: report owner.

### F-076 — Phase 2 AH sign convention unverified

- Date: 2026-12-01
- Severity: MEDIUM
- Source: D1 build (plan item D1); `builds/holistic/D1/INTEGRATION.md` (F-D1-1)
- Claim: Plan A4 says Phase 2 `backtest.py` "grades AH inverted"; inspection shows its AH candidate uses `p_cover = P(gd > ah_line)` while GOAT AI's grader settles on `gd + line > 0`. Whether that is an inversion depends on football-data.co.uk's `AHh` sign convention, which is not stated in the plan. D1 uses the grader convention.
- Evidence: `builds/holistic/D1/INTEGRATION.md` (F-D1-1); Phase 2 `backtest.py` AH candidate `p_cover = P(gd > ah_line)` vs GOAT AI grader `gd + line > 0`.
- Status: open
- Fix: Verify the football-data.co.uk `AHh` sign before citing any Phase 2 AH number; do not reuse the Phase 2 AH branch until verified. D1 uses the grader convention.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D1 builder.

### F-077 — archangel licence unclear — research-only at check (owner decision recorded: proceed per Peter ruling 4)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: D1 build (plan item D1); `builds/holistic/D1/INTEGRATION.md` (F-D1-2); Peter ruling 4, `builds/holistic/INTEGRATION_RULINGS.md`
- Claim: The archangel (archangel0x01 `football-odds-movements-2018-2026`, Kaggle) licence is unclear — the Kaggle page (fetched 1 Dec 2026) carries no licence text at all; the author funnels to a paid bundle (vigarchive.com). Download stopped; outputs must not feed shipped calibration until a permissive licence is recorded verbatim in `LICENCE_VERDICT.json`.
- Evidence: `builds/holistic/D1/LICENCE_VERDICT.json` (`"status": "unclear"`, `"licence_text": null`, Kaggle page checked 1 Dec 2026); `builds/holistic/D1/INTEGRATION.md` (F-D1-2).
- Status: open
- Fix: Owner decision recorded — Peter ruling 4 (1 Dec 2026): "D1 + D3 licences — PROCEED. Use and implement as planned. Peter lifts the research-only restriction; record his call as the licence decision (archangel licence still formally unclear, adamgbor unverified — proceed per owner instruction, note it)." Recorded in `LICENCE_VERDICT.json` as an `owner_decision` object (`{"decision": "proceed", "decided_by": "Peter", "date": "2026-12-01", "source": "builds/holistic/INTEGRATION_RULINGS.md ruling 4", "note": "Licence still formally unclear; proceed per owner instruction. Research-only restriction lifted."}`), in the landed README licence section, in `databases/SOURCES.md`, and here. Landing note: the D1 licence-gate update — `fetch.py` `licence_gate()` now accepts either a permissive licence with licence text OR a recorded owner decision (`owner_decision.decision == "proceed"`); the gate stays as the only check between the module and an unlicensed download. Download stopped until the gate update lands. The licence itself remains formally unclear; no licence text may be invented.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter / coordinator (licence decision); D1 builder (gate update).

### F-078 — De-vigging comparison after E5 lands

- Date: 2026-12-01
- Severity: LOW
- Source: D1 build (plan item D1); `builds/holistic/D1/INTEGRATION.md` (F-D1-3)
- Claim: D1 keeps proportional de-vigging (Goto 2026 gain 0.0002–0.0013 log-loss; SportsLabs: <1.5e-4 nats, not significant). Peter approved P3 (OO-EPC now inside E5, FL-GLM at the 30-day gate) 1 Dec ~19:50 WAT.
- Evidence: `builds/holistic/D1/INTEGRATION.md` (F-D1-3); Goto 2026 gain 0.0002–0.0013 log-loss; SportsLabs <1.5e-4 nats.
- Status: open
- Fix: After the licence gate lands, re-run `clv_reference.py` under OO-EPC vs proportional on archangel closes and report whether reference bands move materially.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D1 builder.

### F-079 — message_id: 0 recorded as SENT

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E4 build (plan item E4); `builds/holistic/E4/findings_register_entries.md` (F-NEW-1)
- Claim: A Bot API reply with `ok: true` and `message_id: 0` is a delivered message. Status: FALSE — corrected by staged patch 01 (not yet applied at drafting).
- Evidence: Official Bot API reference, §Message (Bot API 10.5, read 1 Dec 2026): "`message_id` … 0 for ephemeral messages. In specific instances … the server might automatically schedule a message instead of sending it immediately. In such cases, this field will be 0 and the relevant message will be unusable until it is actually sent." Live verification 1 Dec 2026: `delivery_ledger.classify_outcome(ok=True, message_id=0)` → `SENT` on the unpatched code. Source file: `builds/holistic/E4/findings_register_entries.md`.
- Status: fixed
- Fix: Staged `patch_01_message_id_zero.md` — treat 0 exactly like a missing `message_id` (AMBIGUOUS) in `classify_outcome()` and at the three `send_telegram.py` call sites; sender exits 1 when the ledger outcome is AMBIGUOUS. This also implements ruling A1 (INTEGRATION_RULINGS.md §8): an AMBIGUOUS send returns exit 1. Impact if unpatched: a scheduled (not yet sent) message would be recorded SENT, its dedupe key would block a genuine re-send, and the run would count a delivery that never arrived. Low likelihood on this channel (private 1:1 chat, text + document), but the same class of trap A1 was built to close.
- Verifier: E4 tests `test_e4_telegram.py::TestMessageIdZero` (fail on unpatched code, pass on patched copies; 15/15 OK on patched scratch copies). Status moves fixed → verified only after the coordinator's §7 verification re-check.

### F-080 — No builder exists for telegram_codes_message.txt

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E4 build (plan item E4); `builds/holistic/E4/findings_register_entries.md` (F-NEW-2)
- Claim: Draft cron amendment (1 Dec ~16:20 WAT) step 10 "first write[s] the codes + summary text to `<run folder>/telegram_codes_message.txt` (built from codes.json + the booking files + verdicts…)". Status: FALSE as a description of the live pipeline — no such script exists. Scoped search of the live pipeline files finds no writer of that file; the 1 Dec measurement was a one-off `/tmp/measure_telegram.py`.
- Evidence: `builds/holistic/E4/findings_register_entries.md` (F-NEW-2); scoped search of the live pipeline files (no writer of `telegram_codes_message.txt`); one-off `/tmp/measure_telegram.py`.
- Status: fixed
- Fix: Staged `patch_02_codes_message_builder.md` — new script `build_telegram_codes_message.py` (staged in `builds/holistic/E4/`), with the Under-direction guard on the Strongest 5 and the refuse-to-write rule for a slip with legs but no code. Verified against the real 1 Dec run folder: 1,864 UTF-16 units, 39 lines (measured Message B: 1,882, 39). Impact if unpatched: on the first live Telegram morning, step 10 would fail on a missing file and the Telegram send would not happen.
- Verifier: E4 tests `test_e4_telegram.py::TestCodesMessageBuilder`. Status moves fixed → verified only after the coordinator's §7 verification re-check.

### F-085 — "Up to 44 codes/day" undercounts the E6 per-code ceiling (true max 52)

- Date: 2026-12-01
- Severity: LOW
- Source: E6 build (plan item E6); `builds/holistic/E6/reconciliation.md` (draft F-071, renumbered F-085)
- Claim: Plan §2 correction L5 / item E6: Core/Full "doubles E3 calls, journal entries and codes-table rows (up to 44 codes on a 22-category day)". 44 = 22 categories × 2 variants counts Top 10 singles as one code, but it is ten separate codes. Counted per code, the Full day is 20 category codes + 10 singles + 1 High-odds acca = 31 codes, and Core adds at most one distinct code per non-singles category (21: 20 categories + High-odds acca) = 52 codes maximum. This is a counting correction, not a rule conflict.
- Evidence: `book_slips.py` order list (20 categories) + 10 singles loop + `finalize_run.py` High-odds acca; `codes.json` 1 Dec (22 display rows incl. 10 singles in one row); `builds/holistic/E6/demo_core_1dec_corrected.txt` (7 distinct Cores) and `builds/holistic/E6/journal_codes_design.md` §1.
- Status: open
- Fix: Use 52 as the design ceiling for the journal, codes table and report; keep "44" only as the per-category (not per-code) figure, or correct L5/E6 to 52. The realistic count is lower — a Core identical to its Full books no second code (short slips: Top 3 treble, 3 odds slip, BTTS on 1 Dec), and on the corrected 1 Dec board only 7 of the 20 `book_slips.py` categories produced a distinct Core — but the journal, codes table and report must be built for 52 rows, not 44.
- Verifier: Coordinator check against `book_slips.py` + `finalize_run.py` at integration.

### F-086 — "Free API carries xG for 66 leagues" is WRONG

- Date: 2026-12-01
- Severity: HIGH
- Source: D2 build (plan item D2); `builds/holistic/D2/research_note.md` (F-D2-1)
- Claim: The plan and the design doc both state the free API carries "xG and shot data for 66 leagues". Live sources agree the opposite: xG/stat columns are paid-tier only (Personal €19/mo or €49 All-Seasons Pass). The free key gives results, tables, fixtures with probabilities, goal timing and projections — no xG, no shots, no corners.
- Evidence: `builds/holistic/D2/research_note.md` (F-D2-1, live sources 2, 3 and 4); `builds/holistic/D2/api.py:262-269` (`fetch_xg()` raises `TierError` on a free key or no key, verified in code).
- Status: open
- Fix: Correct plan §D2 + design §2.1/§2.4 to "xG paid-tier only". Impact: xG coverage stays 26.7% after this item; the API xG path is NOT built as a live capability; `api.py` lands as an offline tool and is NOT called from `acquire.py` or any daily path. Even on a paid key the benefit is likely zero for lower leagues (League Two/WSL carry "shots + goal min", not xG). OD13 stays no; no paid key is to be created without the OD13 decision (price + coverage table first).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter (note pending) / D2 builder.

### F-087 — "92 leagues including third/fourth tiers, women's and youth" overstates the youth/women's cover

- Date: 2026-12-01
- Severity: LOW
- Source: D2 build (plan item D2); `builds/holistic/D2/research_note.md` (F-D2-2)
- Claim: True for tiers (National League North/South, 3. Liga, Serie C groups, Segunda B groups are in the 92) but the youth cover is one league (Primavera 1) and the women's cover is four leagues in the static CSV (five via the API incl. WSL). The board's youth fixtures are cups and U21 leagues, none of which are in the 92.
- Evidence: `builds/holistic/D2/research_note.md` (F-D2-2); `builds/holistic/D2/league_list_verification.md` (gate evidence); `builds/holistic/D2/derived_fc.json` (92 leagues, 2,176 league-team rows).
- Status: open
- Fix: Qualify the sentence in plan §D2 (scope-down in the verification report; no code change).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D2 builder.

### F-088 — OO-EPC evidence is 1X2-only, not universal

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E5 build (plan item E5); `builds/holistic/B1/findings_register_entry.md` (F-088 section) + `builds/holistic/E5/research_note.md` §4 (F-E5-1, same content)
- Claim: Goto et al. 2026 (arXiv:2604.17194) validates OO-EPC on 1X2 books; Shin/power beat it for Bet365, power for William Hill. OO-EPC is the B1 default per Peter's P3 approval (1 Dec ~19:50 WAT) and the coordinator ruling (1 Dec ~20:08 WAT), but it is approved-but-unvalidated on Bookie Nigeria prices until `validate_devig_default` runs on GOAT AI's own scored fixtures (first scored morning 3 Dec 2026). There is no evidence for corners/totals/cards/ladders.
- Evidence: Goto et al. 2026, arXiv:2604.17194 (verified by live search 1 Dec 2026 ~19:52 WAT); `builds/holistic/E5/research_note.md` §4; `builds/holistic/B1/story_selector.py:223` (`DEVIG_METHOD_DEFAULT = "oo_epc"`).
- Status: open
- Fix: OO-EPC must win on 1X2; losing families revert to the legacy mapping with the negative result recorded. Reversion is applied only by `apply_family_devig_reversions()`, never automatically. Per-family validation decides the mapping per family on scored data (`validate_devig_default`, first scored morning 3 Dec).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: B1/E5 builder (first scored morning 3 Dec 2026).

### F-089 — HFPTS blend + candidate choice + per-league helpers missing from model_core (P3 + A8 text)

- Date: 2026-12-01
- Severity: HIGH
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-01)
- Claim: Plan A8 (correction P3) requires the HFPTS blend (`p_comb`) to compete with the directive grid on held-out data under the A4 gate, and the A8 technical shape lists "per-league reliability cells, per-league rho". The built `model_core.py` had neither the blend nor a candidate-choice function nor any per-league grouping helper (`hfpts_blend`, `compare_candidates`, `calibration_by_league`, `fit_rho_by_league` all absent — verified by attribute check 1 Dec 2026).
- Evidence: `grep`/`hasattr` audit of live `model_core.py`; blend formula verified verbatim in `oracle_current_engine.md:80`, `oracle_methodology_ingestion_features.md:536`, `oracle_methodology_pricing_selection.md:47`, `hfpts_selection_engine.py:848-875`.
- Status: fixed
- Fix: Staged Patch 1 in `builds/holistic/A8/` (`patch_model_core.diff`, `model_core_patched.py`): `hfpts_reliability`, `hfpts_edge_ceiling`, `hfpts_blend` (A=3.0, W=Σ(w·n/(n+8)), ceiling +0.08 applied first), `compare_candidates` (grid/blend/tie/no-flip/insufficient-data), `calibration_by_league`, `fit_rho_by_league`. 39 new tests in `test_a8_ratification.py` (incl. mutation tests).
- Verifier: `test_a8_ratification.py` (52/52 OK on the staged patched copy). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-090 — Log-pool-weight gate (Pitcan 2026) added to the foundation (P1, approved)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-02)
- Claim: Every future model must report its log-opinion-pool weight vs the market; w ≈ 0 fails however good its accuracy looks (Pitcan 2026, arXiv:2608.11505: tuned Dixon-Coles earns weight 0.000 vs the margin-free close on 7,220 Serie A matches, RPS 0.1972 vs market 0.1905).
- Evidence: Abstract verified on arxiv.org/abs/2608.11505 and via search results 1 Dec 2026 (see `builds/holistic/A8/research_note.md` R7).
- Status: fixed
- Fix: Staged Patch 2: `model_core.log_pool_weight` (geometric pool, grid-searched w in [0,1] on log-loss, ties return the smallest w). Runbook §4 makes w > 0 with the A4 CI excluding zero a required ship condition for Decision A. P1 approved by Peter 1 Dec 2026 ~19:50 WAT.
- Verifier: `test_a8_ratification.py` (52/52 OK on the staged patched copy). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-091 — Fitted calibration map: temperature / Platt / Dirichlet (P5, approved)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-03)
- Claim: At the 30-day gate the interim band discounts are replaced by a fitted 1-parameter temperature scaling on logit(p), with a Platt intercept added ONLY if a base-rate bias is shown; Dirichlet calibration is the correct multiclass successor for 1X2 (Kull et al. 2019, arXiv:1910.12656). The fitted map must beat the band map AND the prior-shift null on held-out Brier AND log-loss. Isotonic last, if ever (Manokhin & Grønhaug 2026: isotonic worsened log-loss +3.22% on average).
- Evidence: Guo et al. 2017, arXiv:1706.04599; proposals doc §(c)5; `builds/holistic/A8/research_note.md`.
- Status: fixed
- Fix: Staged Patch 2/2b: `apply_temperature` / `fit_temperature`, `apply_platt` / `fit_platt`, `apply_dirichlet` / `fit_dirichlet`. Runbook §5 specifies the order of preference and the ship bar. P5 approved by Peter 1 Dec 2026 ~19:50 WAT.
- Verifier: `test_a8_ratification.py` (52/52 OK on the staged patched copy). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-092 — Prior-shift SHIPPED calibration: NOT approved, only the null benchmark built (open decision)

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-04)
- Claim: The question of shipping any prior-shift calibration — including landing it before the 30-day gate as an immediate, no-fitting-required improvement (proposals doc §"Conflicts", open decision) — is NOT approved. P5 requires the fitted map to beat the prior-shift null, which needs the null to be computable.
- Evidence: Proposals doc §(c)5 + §(d) N4; Peter's approval 1 Dec 2026 ~19:50 WAT covered P1–P5 with the prior-shift question explicitly remaining unapproved. Source file: `builds/holistic/A8/findings_register_entries.md`.
- Status: open
- Fix: `apply_prior_shift` / `fit_prior_shift_strength` are built as a benchmark only (labelled BENCHMARK ONLY in code, docstrings, and tests; a test asserts the label). They must never be wired into a live calibration path. The shipped-map decision stays open for Peter.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter (decision).

### F-093 — Negative goal dependence: the fit must test ρ>0; never force λ₃>0

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-05)
- Claim: Goal dependence can be negative (Nolan et al. 2026, arXiv:2608.07168 — EPL). A bivariate-Poisson shared component λ₃ cannot represent negative dependence; the Dixon-Coles τ can (ρ>0 deflates draws).
- Evidence: Verified numerically 1 Dec 2026: ρ=+0.1 → P(draw) 0.235 vs 0.260 at ρ=0 (λh=1.5, λa=1.0); `fit_rho` already searches [−0.50, 0.50] in both directions. Source file: `builds/holistic/A8/findings_register_entries.md`.
- Status: verified
- Fix: Runbook §6 rule (no code change — the code was already correct).
- Verifier: Numerical verification 1 Dec 2026 (see `builds/holistic/A8/research_note.md` §2); `fit_rho` searches [−0.50, 0.50].

### F-094 — Skellam-vs-grid boundary diff is grid truncation, not a Skellam error (informational)

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-06)
- Claim: The build finding "Skellam cross-checked to ~1e-6" holds in the interior: worst abs diff 6.3e-07 for |k| ≤ 5 across 7 (λh, λa) pairs. At the boundary (|k| = 10) the diff reaches 7.8e-05, which is the scoreline grid's truncation (mass beyond max_goals=10), not a Skellam error. AH Skellam-vs-grid worst 6.2e-05, same cause.
- Evidence: Numerical verification script, 1 Dec 2026 (see `builds/holistic/A8/research_note.md` §2).
- Status: verified
- Fix: None needed. Recorded so a future reader does not "fix" the Bessel series on the basis of the boundary number.
- Verifier: Numerical verification 1 Dec 2026 (`builds/holistic/A8/research_note.md` §2).

### F-095 — P4 CatBoost design: E1 pi-ratings schema handshake pending; no ML stack in this VM

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-07)
- Claim: The CatBoost + pi-ratings design (`catboost_pi_ratings_design.md`) is written, but (a) E1 has not published a pi-ratings schema yet (checked 1 Dec 2026 ~19:54 WAT: E1 staging holds football-data wiring only), so the feature-contract handshake is pending; (b) `sklearn`, `catboost`, and `numpy` are all absent from this VM (imports fail, Python 3.12.3), so the fit needs a separate fit environment.
- Evidence: E1 staging-dir listing; import probes 1 Dec 2026. Source file: `builds/holistic/A8/findings_register_entries.md`.
- Status: open
- Fix: Design states the contract E1 must publish (§2.1) and the runtime rule: if CatBoost is unavailable at day 30, the fit does not run (NO-FLIP), never a from-scratch reimplementation. (E1 has since delivered `pi_ratings_feature_schema.md` — coordinator to confirm the schema against A8's staged P4 design at integration; see coordinator log E1 row.)
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E1 (schema) / coordinator (fit environment).

### F-096 — Kaunitz consensus-outlier screen (P8): NOT approved, NOT built

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-08)
- Claim: P8 (Kaunitz et al. 2017, arXiv:1710.02824 — bet only when one book's price stands far above the cross-bookmaker consensus) is the one genuinely new item from the arXiv sweep needing approval as a C1 swap trigger. It was NOT among the five approved proposals.
- Evidence: Proposals doc §(c) P8 + approval record (P1–P5 approved 1 Dec 2026 ~19:50 WAT; P8 remains unapproved). Source file: `builds/holistic/A8/findings_register_entries.md`.
- Status: open
- Fix: None — nothing built. If approved later, it lands in C1, not A8.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter (approval decision).

### F-097 — Full regression suite did not complete in this session (pre-existing, unrelated to A8)

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-09)
- Claim: The full suite (`tests/run_tests.py`, claimed 513 tests OK, skipped=2) did not complete in this session: run 1 exited 120 with the log truncated mid-`test_item4_harness`; a background re-run's log file later vanished from the full /tmp. The visible failures are in `test_item4_harness` football-data loader tests (data-dependent). No live file was touched by this task (staging-dir discipline), so these failures cannot be caused by A8 work.
- Evidence: `/tmp/a8_full_suite.log` (165 lines, truncated); `test_item8_model` standalone: 73 tests OK on live code; staged suite: 125 tests OK (73 existing + 52 new). Source file: `builds/holistic/A8/findings_register_entries.md`.
- Status: open
- Fix: Coordinator to re-run the full suite in a clean environment and confirm the 513 baseline. A8's own modules are green in isolation.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (suite re-run).

### F-098 — /tmp tmpfs full (512M, 100%) during this session (environment note)

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-10)
- Claim: /tmp filled during this session (other agents' test artifacts: item3/item4 dirs, E2 JSONs). A8's mutant scratch was moved to `builds/holistic/A8/.mutants/`; the patch scripts were moved from /tmp into the staging dir. Fit jobs must not assume /tmp capacity.
- Evidence: `df -h /tmp` 1 Dec 2026 ~19:54 WAT. Source file: `builds/holistic/A8/findings_register_entries.md`.
- Status: verified
- Fix: Staging-dir scratch for A8 (done). Wider /tmp hygiene is the coordinator's call — other agents' files were NOT deleted.
- Verifier: `df -h /tmp` 1 Dec 2026 ~19:54 WAT (A8-side mitigation done; environment note stands).

### F-099 — Future draw-model candidates, not built (diagonal inflation, zero-inflated Skellam)

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-11)
- Claim: Karlis & Ntzoufras (2003) propose a diagonal-inflation extension for draws; Karlis & Ntzoufras (2009) propose a zero-inflated Skellam. Both are legitimate future draw-model refinements for a later gate. Neither is in the plan and neither is built here.
- Evidence: `builds/holistic/A8/research_note.md` R2/R3.
- Status: open
- Fix: None now. Propose at a future gate with held-out evidence.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (future gate).

### F-100 — Skellam inversion as a second market-implied-lambda cross-check (proposed, not built)

- Date: 2026-12-01
- Severity: LOW
- Source: A8 build (plan item A8); `builds/holistic/A8/findings_register_entries.md` (F-NEW-A8-12)
- Claim: Feng, Polson & Xu (2016, arXiv:1604.03614) fit a two-parameter Skellam to the full market odds matrix to recover implied scoring rates. That is a second cross-check beside `fit_lambdas_from_1x2` for the day-30 fit's lambda sanity check.
- Evidence: `builds/holistic/A8/research_note.md` R4.
- Status: open
- Fix: None now — proposed as a fit-time cross-check step; needs no new approval to check with, but any use beyond a diagnostic needs a findings entry first.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: A8 builder (day-30 fit).

### F-101 — TOL_FIELD_PTS = 5.0 vs design doc D3 (3 pts for DC probability)

- Date: 2026-12-01
- Severity: LOW
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-01)
- Claim: `TOL_FIELD_PTS = 5.0` in `verify_board.py` vs design doc D3 (3 pts for DC probability). The plan C1 thresholds list only the ±1.5 pp edge tolerance. Measured impact on 1 Dec: nil (all 5 DNB/DC legs already MISMATCH).
- Evidence: `verify_board.py` constants; design doc §D3; plan C1 thresholds list; probe in `builds/holistic/A6/C1_HANDOVER.md` §7 (measured impact nil on 1 Dec).
- Status: open
- Fix: C1 aligns or justifies when calibrating; no patch now (zero scored days — research note §2.2).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder (calibration).

### F-102 — D4-P2 not implementable: Confidence component not invertible from board fields

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-02)
- Claim: D4-P2 is not implementable: the Confidence component is not invertible from board fields (best hypothesis 59%, 70/118). Edge component is exact (123/123).
- Evidence: Probe in this ratification (band-map hypotheses A/B/C; Edge component exact 123/123); `builds/holistic/A6/C1_HANDOVER.md` §7.
- Status: open
- Fix: C1 slice 2: analysis records the applied band per leg, or C1 defines re-derived confidence explicitly.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder (slice 2).

### F-103 — D8 not implementable from events.json: 44% false-positive rate

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-03)
- Claim: D8 is not implementable from `events.json`: one line per market id; 44% false-positive rate measured (22/50 leg-checks).
- Evidence: D8 probe in this ratification (4 examples in the final report); `builds/holistic/A6/C1_HANDOVER.md` §7.
- Status: open
- Fix: C1 slice 2: S4 full-inventory snapshot per fixture as a new verifier input.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder (slice 2).

### F-104 — Pre-flight alias crash: live cron passes --slips top_10,top_40 but slips.json uses display names

- Date: 2026-12-01
- Severity: HIGH
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-04)
- Claim: Live cron bodies invoke pass 2 with `--slips top_10,top_40`, but the daily `slips.json` uses display names (`Top 10 singles`, `40 best`, …); `slip_legs()` raises on an unknown category → exit 2 INPUT_ERROR.
- Evidence: Cron bodies viewed 1 Dec 2026 (pipeline 04:15, early pass 22:00); `slips.json` category list vs `slips_v6_corrected.json` keys; `builds/holistic/A6/C1_HANDOVER.md` §7.
- Status: fixed
- Fix: FIXED BY COORDINATOR 1 Dec 2026 ~20:25 WAT (before the 22:00 early pass): alias map `SLIP_ALIASES` in `verify_board.py` `slip_legs()` (top_10 ↔ "Top 10 singles", top_40 ↔ "40 best"); both spellings resolve to canonical keys, unknown categories still raise. +4 regression tests (test_m–p) in `tests/test_item6_verifier.py`; item-6 tests 16/16 OK. Filed here as a closed record.
- Verifier: Coordinator smoke on the corrected board (canonical path hash matches A6 exactly, 23 AGREE / 14 MISMATCH / 3 UNVERIFIABLE; a display-named equivalent slips file gives identical 23/14/3 with identical per-leg verdicts); full-suite verification of the alias fix 517 OK (skipped=2), 1 Dec ~20:47 WAT.

### F-105 — D12 product check has no recorded combined-odds total to compare against

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-05)
- Claim: D12 product check has no recorded total to compare against (the slips file carries no combined-odds field).
- Evidence: `slips_v6_corrected.json` structure probe; `builds/holistic/A6/C1_HANDOVER.md` §7.
- Status: open
- Fix: C1 slice 2: check the product against `booking_<date>.json` combined odds.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder (slice 2).

### F-106 — mean_combined_score equals mean(corrected) score, not mean(combined)

- Date: 2026-12-01
- Severity: LOW
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-06)
- Claim: `mean_combined_score` on the 1 Dec board equals mean(corrected) score, not mean(combined) (top_40: 69.92 vs 70.47).
- Evidence: Probe in this ratification; the slips file's own `ranking` field documents corrected-score ranking; `builds/holistic/A6/C1_HANDOVER.md` §7.
- Status: open
- Fix: P-A6-01 accepts either basis and records which matched; C1 (or the slips builder) to rename or document the field.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder / slips builder.

### F-107 — n=1 mismatches measured 5, not the eyeballed ~6 / plan's 3

- Date: 2026-12-01
- Severity: LOW
- Source: A6 build (plan item A6); `builds/holistic/A6/C1_HANDOVER.md` §7 (F-A6-07)
- Claim: Review M2's "~6 of 14 mismatches on n=1" was an eyeball count; measured via structured `n`: 5 (plan's "3 on n=1" counted only totals/AH).
- Evidence: P-A6-03 fields on the real board; `builds/holistic/A6/C1_HANDOVER.md` §7.
- Status: open
- Fix: None — recording only; the minimum-n rule (C1) uses the structured field.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder (minimum-n rule).

### F-108 — Connector doc still describes the vault/surrogate flow

- Date: 2026-12-01
- Severity: MEDIUM
- Source: Telegram-agent build; `builds/holistic/telegram-agent/findings_register_entries.md` (F-TA-01)
- Claim: `~/workspace/custom-connectors/custom.telegram/CONNECTOR.md` describes the Telegram connection as a vaulted `custom.telegram` credential reached through the dynamic-credentials surrogate (`url_path_segment:/bot{}/`). Since 1 Dec 2026 ~20:05 WAT (Peter's direction) the token lives in the project `.env` (`TELEGRAM_BOT_TOKEN` via `goat_env.py`) and `send_telegram.py` was rewired; the vault/surrogate code is removed. The connector doc is now wrong about how to connect, verify, and re-vault.
- Evidence: Re-read of the rewired `send_telegram.py` (1 Dec ~20:14 WAT) + `builds/holistic/telegram-agent/research_note.md` §"Credentials update"; `~/workspace/custom-connectors/custom.telegram/CONNECTOR.md` (vault/surrogate flow).
- Status: open
- Fix: Coordinator/owner updates the connector doc to the `.env` flow (canonical file, `goat_env.py` loader, `verify` / `get-chat-id` commands unchanged, re-issue = new token into the `.env`, never paste a value in chat). The Telegram agent build already follows the `.env` flow and must not be changed back.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator / connector-doc owner.

### F-109 — Verifier has no fixed verdict filename, so the G3 gate reads the checklist

- Date: 2026-12-01
- Severity: LOW
- Source: Telegram-agent build; `builds/holistic/telegram-agent/findings_register_entries.md` (F-TA-02)
- Claim: `verify_board.py` writes its report only to a caller-given `--out` path; no fixed `verify_<date>.json` exists in a run folder. The Telegram agent's G3 (verifier verdict) gate therefore checks, in order: `withheld_<date>.json` absent; `checklist.json` present with `book-live` / `book-verify` PASS; any `verify_*.json` present without a WITHHELD/FAIL verdict. That is sufficient and fail-closed, but it is a composite check rather than one verdict file.
- Evidence: `verify_board.py` args (`"out": None`, report written only `if args["out"]`), read 1 Dec 2026.
- Status: open
- Fix: Optional — when the coordinator wires the verifier into the pipeline, give it a fixed output name (`verify_<date>.json`) and record it in the run manifest. The agent needs no change — it already checks any `verify_*.json` present.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (verifier wiring).

### F-110 — Slip alias map duplicated between the agent and E8 recodes

- Date: 2026-12-01
- Severity: LOW
- Source: Telegram-agent build; `builds/holistic/telegram-agent/findings_register_entries.md` (F-TA-03)
- Claim: `safety_gates.SLIP_ALIASES` (display name → slip key) duplicates E8 `recodes.DISPLAY_TO_SLIP`. If the two drift, the agent fails closed (refuses a slip name recodes understands, or routes a re-book to the wrong slip key — the gate's G5 then refuses it as not-missing). No wrong booking can result, but a valid re-book could be refused until the maps are re-synced.
- Evidence: This build's `safety_gates.py` vs `builds/holistic/E8/recodes.py`.
- Status: open
- Fix: Single source of truth — the agent should import `DISPLAY_TO_SLIP` from `recodes.py` when live, with the built-in map as fallback. One-line change at integration time; add a test that the two maps agree on the 1 Dec `codes.json` keys.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: telegram-agent builder (at E8 landing).

### F-111 — Two chat-id sources with defined precedence

- Date: 2026-12-01
- Severity: LOW
- Source: Telegram-agent build; `builds/holistic/telegram-agent/findings_register_entries.md` (F-TA-04)
- Claim: Peter's chat id now has two sources: `TELEGRAM_CHAT_ID` in the project `.env` (read first, via `goat_env`) and `hidden_files/telegram.json` (written by `get-chat-id`). Precedence is defined (env wins) and both are read by `send_telegram.py` and the agent the same way. If Peter ever re-creates the bot or a second account presses Start, the two sources can disagree — the env value wins silently.
- Evidence: Rewired `send_telegram.py::load_chat_id` + this build's `telegram_agent.load_expected_chat_id`.
- Status: open
- Fix: None in code. Operational rule: after any bot re-creation, refresh BOTH (re-run `get-chat-id`, update the `.env` value). If they ever disagree, the agent logs which source it used (add a one-line note to the status output at integration time). Documented, needs no code change.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (operational rule).

### F-112 — /tmp 100% full blocks the full-suite re-run (infrastructure)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: Telegram-agent build; `builds/holistic/telegram-agent/findings_register_entries.md` (F-TA-05)
- Claim: `/tmp` (512 MB tmpfs) has been 100% full since ~19:55 WAT 1 Dec 2026 (largest: two `goat_item4_*` dirs ~169 MB each, one `item3_test_*` dir ~116 MB, plus many small `tmp*` dirs). The full regression suite needs ≥500 MB free in `/tmp`. Any suite run attempted in this state fails on infrastructure, not on gates.
- Evidence: `df -h` + `du -sh /tmp/*`, 1 Dec 2026 ~20:15 WAT. Source file: `builds/holistic/telegram-agent/findings_register_entries.md`.
- Status: open
- Fix: Coordinator clears stale `/tmp` scratch (other builders' temp dirs — confirm none is still in use) before the post-copy suite re-run. This build used workspace scratch instead and deleted it afterwards. Evidence is dated 1 Dec ~20:15 WAT; the coordinator must re-check `/tmp` before the post-landing suite run — do not file stale disk figures without re-measuring.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (environment).

### F-113 — Fix loop's deadline semantics vs the live watchers — handoff unspecified

- Date: 2026-12-01
- Severity: MEDIUM
- Source: Verifier-agent build; `builds/holistic/verifier-agent/research_note.md` §4 (F-VA-01)
- Claim: The design (§8.2) has the watcher checking every 15 minutes during 04:15–06:00 plus 05:30, and the live crons have watchers at 06:25/22:45 (plan OD11: keep the live watchers; add 15-minute in-window checks only if a WITHHELD ever misses its fix window). The agent's fix loop escalates at the 06:00 delivery deadline. The research (R6/R8) supports escalating on deadline, but the handoff between the agent's escalation and the watcher crons (who pages Peter, and does the 06:25 watcher re-trigger a fix the agent already escalated?) is not specified anywhere the agent could read.
- Evidence: `builds/holistic/verifier-agent/research_note.md` §4 (F-VA-01); design §8.2; live watcher crons 06:25/22:45 (plan OD11).
- Status: open
- Fix: The coordinator defines the handoff in the invocation wiring (one owner of the page, one owner of the re-trigger) before the first live WITHHELD.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator / Peter (decision).

### F-114 — Adjudication output needs a stated home for its output

- Date: 2026-12-01
- Severity: LOW
- Source: Verifier-agent build; `builds/holistic/verifier-agent/research_note.md` §4 (F-VA-02)
- Claim: The agent's adjudication records live in the audit log. The design's §8.3 checklist merge and the 06:30 review do not name where adjudication/escalation records surface (report? checklist item? review packet?). An ESCALATED leg could sit unread in a log file.
- Evidence: `builds/holistic/verifier-agent/research_note.md` §4 (F-VA-02); `builds/holistic/verifier-agent/INTEGRATION.md` §3 (checklist wiring); design §8.3.
- Status: open
- Fix: The coordinator adds an `an-verifier-agent` checklist item (or a review-packet section) naming the audit log + sign-off file as its evidence, so an ESCALATED leg cannot sit unread in a log file. No staged patch exists for this item; the coordinator must hand-add it to `run_checklist.json` + `run_checklist.py`.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (checklist wiring).

### F-115 — 1 Dec v3-era verdicts.json contains ONE SRL fixture (Coventry City Srl v Ipswich Town Srl, sr:match:77286138) recorded as NO_BET

- Date: 2026-12-01
- Severity: HIGH
- Source: Coordinator log, 1 Dec 2026 ~20:30 WAT (coordinator-found during verifier-agent smoke verification); `builds/holistic/COORDINATOR_LOG.md`
- Claim: The 1 Dec v3-era `verdicts.json` (180 verdicts) contains ONE SRL fixture — Premier League SRL, Coventry City Srl v Ipswich Town Srl, sr:match:77286138, kickoff 11:00 WAT 1 Dec — recorded as NO_BET (market 1X2, odds 2.3). Contained: never selected, never booked. The corrected v6 board (124 fixtures) is clean (0 SRL). The staged C1 gate's SRL_IN_UNIVERSE on that file is a TRUE POSITIVE on presence.
- Evidence: `builds/holistic/COORDINATOR_LOG.md` (coordinator verification notes, 1 Dec ~20:30 WAT); `~/workspace/daily-runs/2026-12-01/verdicts.json` (180 verdicts, one SRL: sr:match:77286138); corrected v6 board (124 fixtures, 0 SRL).
- Status: open
- Fix: Open check before the 2 Dec 04:15 run: verify the acquisition sweep excludes SRL at the boundary (why did sr:match:77286138 flow into verdicts as a NO_BET instead of being discarded at acquisition?).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (acquisition boundary check before the 2 Dec 04:15 run).

### F-116 — BetExplorer pages fetched for the run date only, not per kickoff day

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E3 build (plan item E3), ORACLE parity check
- Claim: `results_fetch.py::fetch_all` calls `betexplorer_rows([date])`, while ORACLE calls it with one page per distinct kickoff day in the slate (`days = sorted({_record_day(r, date) for r in records} | {date})`, `oracle_fetch_results.py`). A fixture kicking off across the WAT midnight boundary (or a folder holding two dates' fixtures) gets no second-source check or fill, and the ±1-day tolerance in `find_betexplorer_row` can only match rows from pages actually fetched. On 1 Dec all 180 fixtures kicked off 1 Dec, so impact that day was nil.
- Evidence: `results_fetch.py` (live) `fetch_all` second-source block; `oracle_fetch_results.py:679`; E3 test `TestBetExplorerMultiDay` (fails on live, passes patched).
- Status: fixed
- Fix: Staged patch `01-results-fetch-multiday-plus-away-fallback.patch` (fetch `be_days` from the slate).
- Verifier: E3 tests `test_e3_score_path.py::TestBetExplorerMultiDay` (36-test file, patched-tree run 36/36).

### F-117 — match_closing_price accepts in-play and undated closes

- Date: 2026-12-01
- Severity: HIGH
- Source: E3 build (plan item E3), window-rule audit
- Claim: `clv.match_closing_price` (the `closing_prices.json` path that `scoring.py` prefers) performs no timestamp check, so an entry sampled at/after kickoff or with no timestamp at all is accepted as the close. The strict-before-kickoff rule existed only on the jsonl path (`closing_odds.latest_closing`). Latent while no writer exists; an in-play price pasted in as the close would manufacture CLV. Research grounding: Pitcan 2026 (arXiv:2608.11505) — the close is the benchmark precisely because it is pre-kickoff; ORACLE `clv.py` drops undated snapshots verbatim.
- Evidence: `clv.py::match_closing_price` (live, no `parse_utc` call); E3 test `TestClosingPricesWindow` (5 of 6 tests fail on live).
- Status: fixed
- Fix: Staged patch `02-clv-closing-prices-window.patch` + test update `05-test-update-closing-price-window.patch`.
- Verifier: E3 tests `TestClosingPricesWindow` (patched-tree run 36/36).

### F-118 — Verdicts without market_family make every closing capture unusable

- Date: 2026-12-01
- Severity: HIGH
- Source: E3 build (plan item E3), 1 Dec live-data audit
- Claim: The 1 Dec `verdicts.json` (v3 board) carries `market_family: None` on all 180 picks. `closing_odds` corroboration keys off `market_family`, so all 25 closing rows captured on 1 Dec were published unusable (`no partner concept for family None`) and CLV was 0/123. The v6 board populates the family (123/124), so the defect is in the verdict builder path, not in closing capture — but nothing in the gate requires the family, so a family-less board can reach scoring silently.
- Evidence: `daily-runs/2026-12-01/verdicts.json` (180/180 None); `daily-runs/2026-12-01/closing_odds/2026-12-01.jsonl` (25 rows, 0 usable); `verdicts_v6_corrected.json` (123/124 with family).
- Status: open
- Fix: Staged patch `03-closing-odds-family-inference-plus-extra-verdicts.patch` (market-name inference fallback inside `closing_odds.py`, so the closing leg works on a family-less pick) — the upstream fix (verdict builder always populating `market_family` + a gate check) is still OPEN. 2 Dec checklist §1 checks family coverage before 06:00.
- Verifier: E3 tests `TestFamilyInference` incl. the 1 Dec replay shape (patched-tree run 36/36); upstream fix needs its own verification.

### F-119 — T-30m snapshot driver missing; closing_prices.json has no writer

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E3 build (plan item E3); also an E2 known gap and a note in the `goat-closing-sweep` cron body
- Claim: `closing_odds_snapshot.py` is a CLI tool with no driver, and nothing in the pipeline writes `closing_prices.json` — the artifact `scoring.py` prefers for the close. The per-candidate 20-min sweep works, so the close exists, but the T-25..35 + T-30m leg of the plan's closing definition is unwired and the first-preference path is dead code.
- Evidence: `grep -rn closing_prices.json` over the live files dir shows readers only (`scoring.py`, `clv.py`, `learning.py` docstring); no writer; sweep cron body ("the T-30m odds-only re-snapshot has no driver yet").
- Status: fixed
- Fix: Staged `new_files/closing_snapshot_driver.py` (copy to the files dir); cron amendment proposed in `integration_note.md` §5 (driver tick + `--extra-verdicts` on the sweep). Coordinate with E2 — this is E2's listed follow-up; keep one driver, not two (coordinator decision: land E3's driver, drop E2's `t30m_snapshot_driver.py`).
- Verifier: E3 tests `TestSnapshotDriver` incl. the driver→matcher→CLV round-trip (patched-tree run 36/36); live cron wiring still to be verified after the amendment lands.

### F-120 — Sweep never sees early-pass (00:00–06:00) verdicts

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E3 build (plan item E3); noted in the `goat-closing-sweep` cron body
- Claim: The sweep reads only `verdicts.json`. The 22:00 early pass writes its 00:00–06:00 fixtures to `early_verdicts.json`, so those fixtures get no Bookie close and fall back to the football-data consensus (~14% coverage, time-gated to the next refresh).
- Evidence: Sweep cron body; `closing_odds.py::main` (live) loads one verdicts file only.
- Status: fixed
- Fix: Staged patch `03-closing-odds-family-inference-plus-extra-verdicts.patch`; cron amendment proposed in `integration_note.md` §5.
- Verifier: E3 tests `TestExtraVerdicts` (patched-tree run 36/36); live verification needs the amended sweep to run against a real early-pass night.

### F-121 — score_slips cannot read the real slips.json shape; per-slip ROI silently empty

- Date: 2026-12-01
- Severity: HIGH
- Source: E3 build (plan item E3), score-path audit
- Claim: `scoring.score_slips` expects `{name: {legs: [leg-dicts]}}`, but the real `slips.json` is `{"date", …, "slips": [{"name", "legs": ["sr:match:…", …]}]}` — legs are bare eventId strings. The function therefore returns `{}` on the real file and `scores.json["slips"]` is empty: per-slip ROI (promised in `scoring.py`'s docstring) never exists, silently.
- Evidence: `daily-runs/2026-12-01/slips.json` (22 slips, string legs); `scoring.py::score_slips` (live) + `main()` passing the whole doc; E3 test `TestScoreSlipsRealShape` (errors on live, passes patched).
- Status: fixed
- Fix: Staged patch `04-scoring-slips-real-shape.patch` (unwrap all three shapes; resolve string legs via `verdicts_by_id`; unresolvable legs recorded, never guessed).
- Verifier: E3 tests `TestScoreSlipsRealShape` (patched-tree run 36/36).

### F-122 — Home lastxextended failure loses the fixture without trying the away side

- Date: 2026-12-01
- Severity: LOW
- Source: E3 build (plan item E3), chain audit
- Claim: In `results_fetch._fetch_one_gismo`, a `RuntimeError` from the home side's `stats_team_lastxextended` fetch returns `error` immediately; the away side's doc (which carries the same match) is never tried. A single-doc blip therefore loses a resolvable fixture for the run (it is retried next run, and BetExplorer can still fill it, so the impact is one run of delay, not a wrong score).
- Evidence: `results_fetch.py::_fetch_one_gismo` (live); E3 test `TestAwayUidFallback` (fails on live, passes patched).
- Status: fixed
- Fix: Staged patch `01-results-fetch-multiday-plus-away-fallback.patch` (try the other side; error only if no doc could be read).
- Verifier: E3 tests `TestAwayUidFallback` (patched-tree run 36/36).

### F-123 — Unscored slips report verdict "L"

- Date: 2026-12-01
- Severity: LOW
- Source: E3 build (plan item E3), score-path audit (not patched)
- Claim: In `scoring.score_slips`, a slip whose legs are all unsettled (`no_result` — e.g. scored before any result exists) gets `slip_verdict: "L"`, because the verdict logic treats "no settled letters" the same as "a leg lost". On the morning before results that mislabels every slip a loser. No other module consumes `slip_verdict` today, and no existing test pins the behaviour, so the blast radius is the report text only — but the 3 Dec scores.json will carry it.
- Evidence: `scoring.py::score_slips` (live) `if not letters or …: verdict = "L"`; no test or consumer references `slip_verdict` outside `scoring.py`.
- Status: open
- Fix: Proposed — verdict `"unsettled"` (or `"pending"`) when no leg is settled yet; A5 owner to decide and test. Deliberately left out of the E3 patch set — verdict semantics belong to the A5 owner; a one-word change with no test coverage either way is not worth a drive-by.
- Verifier: None yet — needs the A5 owner's test.

### F-124 — Doctrine difference: bookmaker fallback vs GOAT AI hold on conflicting evidence

- Date: 2026-12-01
- Severity: LOW
- Source: E3 research (research_note.md §4.1)
- Claim: NetBet/bet365 settlement rules fall back to their own statistics when independent evidence conflicts; GOAT AI's D7 holds the fixture ungraded instead. This is a genuine doctrine difference, not an error in either: for a calibration ledger a guessed score would silently corrupt every result, while a held fixture costs one row of coverage. Recorded so the difference is a decision, not an accident.
- Evidence: NetBet "All Sports Rules", bet365 "Football Sports Rules" (URLs in `builds/holistic/E3/research_note.md`); plan D7 / `results_fetch.py` `apply_second_source`.
- Status: open
- Fix: None — record the doctrine and the reason.
- Verifier: `builds/holistic/E3/research_note.md` §4.1.

### F-125 — ESPN/TheSportsDB consensus fallback not adopted for the daily path

- Date: 2026-12-01
- Severity: LOW
- Source: E3 research (research_note.md §3.3)
- Claim: ORACLE's manual fallback (`scrape_match_results.py`, min_consensus=2 over ESPN/BetExplorer/TheSportsDB) exists for a days-long gismo outage. It was considered for E3 and NOT adopted: it is a third tier for an outage, not part of the daily path, and adding it now would widen the daily path without a live failure to justify it. If gismo is ever down for days, this is the first thing to reach for.
- Evidence: `oracle_scores_odds_probe_scores.md` §2.3/§7; `builds/holistic/E3/research_note.md` §3.3.
- Status: open
- Fix: None now; adopt only on a proven multi-day gismo outage.
- Verifier: None — future work trigger.

### F-126 — handicap_3way / asian_totals show 0 offered because Bookie NG names those lines "Handicap" / "Over/Under" — unmeasurable by name, not zero

- Date: 2026-12-01
- Severity: LOW
- Source: A7 ratification (build finding in plan §A7, recorded only in the `shadow.py` docstring, never filed in the register)
- Claim: The plan §A7 build finding says `handicap_3way`/`asian_totals` show 0 offered. That zero is a measurement artefact: no market on 1 Dec carried the name "3-Way Handicap" or "Asian Total" — Bookie NG labels those lines "Handicap" and "Over/Under", so the two canonical keys are not separately measurable from market names alone. Their lines live inside the Handicap / Over-Under markets. Treating the offered rate as zero would wrongly classify both families as un-offerable and stall their shadow accrual; treating it as unmeasured is correct.
- Evidence: `shadow.py` docstring (the `*` footnote under the time-to-150 table); `events.json` 1 Dec market inventory (no "3-Way Handicap" / "Asian Total" market names). The two families are in `THIN_FAMILIES_2026_12_01` on the selection-rate projection (0 selections), which is the honest basis — not the offered rate.
- Status: open
- Fix: (1) Record this entry. (2) When the shadow feed is built (P-A7-2), resolve these two families by market-ID/specifier mapping against the Handicap and Over/Under markets, not by market name — or record them explicitly as "offered rate unmeasured" in every promotion report until a mapping exists. (3) Do not let a 0 offered rate feed the days-to-150 projection.
- Verifier: A promotion report that lists handicap_3way / asian_totals with offered-rate "unmeasured" (not 0), or with a market-ID-based mapping and its evidence.

### F-127 — Shadow tagging and the slip guard exist but nothing in the pipeline calls them

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A7 ratification (wiring audit)
- Claim: A7 is "built + integrated, 39/39 tests", but the integration is module-level, not pipeline-level. No live file imports `shadow.py` or `promotion_report.py`: `run_checklist.py` and `validate_board.py` contain no "shadow" reference; `book_slips.py` has no shadow guard before `create_code`; no verdict file carries a `track` field (`verdicts.json`: 0 occurrences; `verdicts_v6_corrected.json`: 0 occurrences); no `flags.json` exists in the run folder; no `scores.json` in `promotion_report.py`'s `{"rows": [...]}` shape exists outside a staging dry-run. All 16 canonical families therefore default to live, no shadow family exists, and the "shadow pick can never enter a slip" property is currently true by vacuity (there are no shadow picks), not by enforcement.
- Evidence: Grep over `~/workspace/goals/daily-oracle-report-pipeline/files/*.py` (no `import shadow` outside `shadow.py`/`promotion_report.py` and their tests); `book_slips.py:259-268` (`book_slip`/`_book_one` call `create_code` with no guard); `grep -c '"track"' verdicts.json` = 0; `find daily-runs -name flags.json` = none; `find daily-runs -name scores.json` = only `builds/item5/dryrun/scores.json` (scoring.py's shape, not promotion_report's).
- Status: fixed
- Fix: Staged patch P-A7-3 (exact old/new text, coordinator applies — shared-file edits are coordinator-only): (1) stamp `track` on verdicts at assembly time (`assemble_verdicts.py` + `shadow.tag_board`, registry seeded from `flags.json`); (2) hard guard in `book_slips.py::_book_one` — `shadow.assert_no_shadow_in_slips` on the slip legs with the verdicts lookup, before `create_code`, failing the slip (not the run) on violation; (3) nightly `promotion_report.py` run over the adapter's scores file (command in P-A7-3; no new cron invented here — the coordinator wires the schedule). Closed by P-A7-3 landing (per the G3 landing plan). Until then, the 2 Dec shadow-first B1 rollout has no enforcement behind it.
- Verifier: A 2 Dec run folder containing verdicts with `track` fields, a `flags.json`, a `promotion_report.json`, and a booking log showing the guard ran; plus a negative test (a synthetic shadow leg in a slip refuses to book).

### F-128 — No feed from A5 settlement scoring to the promotion gate

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A7 ratification (schema audit of `learning.py` / `scoring.py` vs `promotion_report.py`)
- Claim: `promotion_report.py` documents a `scores.json` schema (`family`, `track`, `p`, `fair_prob`, `odds`, `outcome`, `date`) that nothing produces. `learning.py` rows carry `p_raw`/`p_cal`, `fair` (= raw implied 1/odds, NOT de-vigged), `market_type` (family_outcome) and NO `family` / `track` fields; `scoring.py` pick rows carry `market_family` but no `track` and no de-vigged fair probability. The promotion gate therefore cannot run on real scored rows today — only on hand-built synthetic files. The `fair` field is a trap: using raw implied 1/odds as `fair_prob` would make the market look systematically worse than it is (the margin is still in it).
- Evidence: `learning.py:184-200` (row construction — no `family`/`track` keys); `scoring.py:252-271` (pick row — no `track`); `promotion_report.py` module docstring (expected schema); `builds/item5/dryrun/scores.json` (scoring.py shape: `picks`/`slip_legs`, no `rows` key).
- Status: fixed
- Fix: Staged patch P-A7-2: (1) two-line `learning.py` change stamping `family` and `track` onto scored rows; (2) new staged module `shadow_feed.py` mapping learning rows → promotion rows (`p` = `p_raw`, NOT `p_cal` — the gate compares the model's probability, not the band-discounted claimed confidence; `fair_prob` supplied only by a caller-provided de-vigged resolver, never from the row's `fair` field; rows without `fair_prob` count for ROI only and the gate fails closed). The de-vigged `fair_prob` feed itself is B1 step (1) pool pricing / E5's OO-EPC de-vigging (P3, approved 1 Dec ~19:50 WAT) — until it lands, promotion log-loss cannot fire on real rows, by design. Closed by P-A7-2 landing (per the G3 landing plan).
- Verifier: A scored run whose learning rows carry `family`/`track`, an adapter run producing promotion rows, and a `promotion_report.json` built from real (not synthetic) rows.

### F-129 — filter_slips_by_flags silently drops legs whose family cannot be resolved

- Date: 2026-12-01
- Severity: LOW
- Source: A7 ratification (behavioural probe)
- Claim: `shadow.filter_slips_by_flags` drops a slip leg when `flag_for(flags, family)` is shadow/disabled — but for a leg with no `market_family` and no verdict lookup, `family` is None and `flag_for` returns "shadow" (unknown → shadow). The leg is silently removed from the slip. This contradicts the function's own docstring ("Live legs are untouched") and the never-remove discipline, and it disagrees with the sibling functions: `exclude_shadow_legs` keeps unresolvable legs and `find_shadow_legs` does not flag them. A live leg that merely lacks its family annotation would vanish from a slip with no record.
- Evidence: Probe 1 Dec 2026 (staged): a slip with legs `[{"eventId": "sr:match:1"}, {"eventId": "sr:match:2", "market_family": "totals", "track": "live"}]` under default (all-live) flags came back with only `sr:match:2` from `filter_slips_by_flags`, while `exclude_shadow_legs` kept both and `find_shadow_legs` found none. Source file: `builds/holistic/A7/findings_entries.md`.
- Status: fixed
- Fix: Staged patch P-A7-1: `filter_slips_by_flags` keeps legs whose family cannot be resolved (`if fam is None: return False`), matching `exclude_shadow_legs`/`find_shadow_legs`. The hard guard remains `assert_no_shadow_in_slips`, which judges only what it can resolve — so slip legs should always carry their track, copied from their verdict at build time. Closed by P-A7-1 landing (per the G3 landing plan; applied to the STAGING copy of `shadow.py` only at drafting — the live file is untouched pending coordinator approval).
- Verifier: `tests/test_a7_ratify.py::TestPatchA71UnresolvableLeg` (3 tests, incl. the probe above as a regression test and the agreement check) — 24/24 staged tests pass. Live suite unaffected (513 tests re-run green — see integration note).

### F-130 — Promotion gate re-checks a fixed-n threshold nightly: repeated peeking without a sequential-validity correction

- Date: 2026-12-01
- Severity: LOW
- Source: A7 ratification research (Balachandran 2026, arXiv:2609.17560, DISCERN) — see `builds/holistic/A7/research_note.md`
- Claim: `shadow.promote()` is a fixed-n test (n≥150 full bar, n≥50 interim) re-evaluated every night as rows accrue. Re-checking a fixed threshold as n grows inflates the false-promotion probability: the statistically valid form is an anytime-valid confidence sequence, valid at every stopping time (DISCERN: miscoverage 0.0002 at nominal 5% over 14,000+ replayed audit streams). A7's mitigations — tighter interim bars (0.05 nats, +5% ROI), mandatory owner review, conditional interim status with demotion by n=150 — blunt the risk but do not remove it. Separately, n≥150 / n≥50 is thin evidence for a small true edge (A4's own maths: proving a 55% win-rate edge needs ~1,400 bets; SBS's gates rest on a full week of high-frequency observations, Dutta 2026, arXiv:2607.28577). The plan's bars are owner judgements and stand; the honest statement is that they screen against obviously-bad families, not prove an edge — the A4 significance gate remains the proof standard for calibration/weight changes.
- Evidence: `shadow.py::promote` (fixed-n, no CI); DISCERN abstract (arXiv:2609.17560); SBS abstract (arXiv:2607.28577); A4 gate maths in plan §A4.
- Status: open
- Fix: Before the first real promotion decision, add an anytime-valid sequential check on the log-loss edge (or, at minimum, a bootstrap CI on the edge, as A4 already does for weight moves) as an additional promotion condition, and record the choice in this register. Needs Peter/coordinator approval as a threshold-adjacent change. DECIDED: Peter ruling 7 (1 Dec ~21:24 WAT) — the anytime-valid check is REQUIRED before the first promotion. There is no code that enforces this yet: what the landed code does enforce is that `shadow.promote()` / `demote()` always set `owner_approval_required: True` (live `shadow.py:596,677`) and `promotion_report.py` never writes `flags.json` — so no promotion can happen without a human flip. The coordinator must add the anytime-valid sequential check (or bootstrap CI on the log-loss edge) as an additional promotion condition before the first real promotion decision, and record the choice here. Until then the gate is recommend-only and holds. Do NOT silently rewrite n≥150 / n≥50.
- Verifier: A promotion decision accompanied by its sequential/CI evidence, not just the point estimates.

### F-131 — B1 first-week kill switch has no minimum-n in the plan (open decision)

- Date: 2026-12-01
- Severity: LOW
- Source: A7 ratification / B1 shadow-readiness note
- Claim: Plan §B1 states the kill switch as "if a promoted story's first-week hit rate falls > 5 pts below its claimed final_p" with no minimum number of decided legs. A kill switch that can fire on 3 legs is as bad as one that can never fire. The staged `story_shadow.py::kill_switch_check` takes `min_n` as an explicit parameter with a staging default of 20 — that default is a staging choice, NOT a plan number, and must not be read as approved.
- Evidence: Plan §B1 "Timing" paragraph (kill-switch sentence, no min-n); `story_shadow.py::kill_switch_check` (parameterised, default 20).
- Status: open
- Fix: DECIDED: Peter ruling 7 (1 Dec ~21:24 WAT) — B1 kill-switch min-n is 20 (staged default), reviewed after 30 days. Enforced in the landed `story_shadow.py` — `KILL_SWITCH_DEFAULT_MIN_N = 20` (line 66); `kill_switch_check(story, rows, window_days=..., min_n=KILL_SWITCH_DEFAULT_MIN_N)` (line 257); `n_dec < min_n` cannot fire (line 288). Coordinator action on landing: the staged docstring (lines 23–24, 264–268) still says the default "is a staging choice, NOT a plan number" — update that wording to record Peter's ruling (min 20, review after 30 days). The family-level kill switch in `shadow.py` (demote on last-100 window, min 50 rows) is unaffected; the 20 applies to the B1 per-story first-week switch.
- Verifier: A recorded decision (this entry updated) + the armed switch's min-n in code.

### F-132 — Zero Stage 5 outputs in the 1 Dec run folder

- Date: 2026-12-01
- Severity: HIGH
- Source: E1 build (plan item E1); coordinator log E1 row; `builds/holistic/E1/integration_note.md`
- Claim: The 1 Dec run folder contains ZERO Stage 5 outputs — no `football_data.json`, 0/180 blocks in `events.json` — although the record said "live-smoke-verified"; the smoke ran separately and the delivered `events.json` predates it. (A4 calls this "consistent, not a gap" — first live use is the 2 Dec run per plan; E1's F-132 stands as the record correction: the "live-smoke-verified" claim about the delivered folder was false.)
- Evidence: `builds/holistic/E1/integration_note.md` (verifier against the real 1 Dec run folder correctly FAILs: `FD-USE1..5: FAIL` (no `football_data.json`, no blocks in `events.json`), `FD-USE6: PASS`, `FD-OVERALL: FAIL`, exit 1); `builds/holistic/COORDINATOR_LOG.md` (E1 row: F-E1-1 MAJOR, F-132).
- Status: fixed
- Fix: E1 patches E1-1 (Stage 5 proof in `acquire.py` + Stage 5b pi-ratings), E1-2 + E1-3 (`acq-fd-proof` checklist item) land before the 2 Dec 04:15 pipeline; the proof lands before 04:15. Tonight's early pass will also have zero Stage 5 outputs — expected; the fix lands before 04:15.
- Verifier: `verify_football_data_uses.py --write-proof` on the 2 Dec run folder (expect PASS or PASS_WITH_TIME_GATED; Use 5b stays TIME_GATED until the 3 Dec morning scoring); checklist item `acq-fd-proof` present (22 items total). Note: E1 had no standalone draft entry file — this entry is composed from the coordinator log summary + E1 evidence; coordinator to verify wording at filing.

### F-133 — fd CLV soft benchmark (Avg consensus, not a sharp close)

- Date: 2026-12-01
- Severity: LOW
- Source: E1 build (plan item E1); `builds/holistic/E1/artifact_spec.md` (Use 5)
- Claim: The football-data CLV (Use 5) is measured against an independent market consensus (Avg/Max/Betfair Exchange), not against Bookie's own prices — but NO Pinnacle columns exist in the 2026/27 files (verified live 1 Dec: E2.csv has zero PS* columns; 2025/26 had PSCH/PSCD/PSCA), so the consensus is from Avg/Max/Betfair Exchange only, never a sharp line. Research note: beating a no-vig Pinnacle close predicts profit (StatPair, 25,007 matches); the Avg consensus is softer than a Pinnacle close, so positive CLV vs this consensus is a weaker signal than sharp CLV.
- Evidence: `builds/holistic/E1/artifact_spec.md` (Use 5: closing_consensus; honest limit stated); verified live 1 Dec 2026 (E2.csv zero PS* columns).
- Status: open
- Fix: Report fd-consensus CLV separately (`scoring.py` already breaks `mean_clv` down `by_reference`) and never pool it with sharp CLV. Record (benchmark, not a defect). Note: E1 had no standalone draft entry file — this entry is composed from the coordinator log summary + E1 `artifact_spec.md`; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E1 builder.

### F-134 — HT-score method confirmed (vs minute-split)

- Date: 2026-12-01
- Severity: LOW
- Source: E1 build (plan item E1); `builds/holistic/E1/artifact_spec.md` (Use 2)
- Claim: Both Halves rates are measured from real half-time scores (HTHG/HTAG), not the old 50/50 halves split. Research grounding: independent sources put the first-half goal share at 44.2–44.5% (Alberti et al. 2013; football-data.co.uk 39,857-match sample, 44.3%); the backtest measured 44.69% — consistent. Minute-based splits undercount the first half (41.6% naive) because stoppage-time goals are recorded as minute 46+; the HT-score method used here is the correct one.
- Evidence: `builds/holistic/E1/artifact_spec.md` (Use 2: `measured_both_halves`, `measured_from` = "half-time goals (HTHG/HTAG) in this division — measured, never inferred"); backtest first-half share 44.69%.
- Status: open
- Fix: None — record (method confirmation). Note: E1 had no standalone draft entry file — this entry is composed from the coordinator log summary + E1 `artifact_spec.md`; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E1 builder.

### F-135 — No coded consumer until B1 (uses 1–4 packet-level)

- Date: 2026-12-01
- Severity: LOW
- Source: E1 build (plan item E1); `builds/holistic/E1/artifact_spec.md`; `builds/holistic/E1/integration_note.md`
- Claim: Uses 1–4 are proved at packet level. No coded consumer reads those blocks yet; the coded consumer is the B1 story selector (not built). The verification script records `consumer: packet (agent-read; ...)` for uses 1–4 and never claims code consumption.
- Evidence: `builds/holistic/E1/artifact_spec.md` ("What this spec deliberately does NOT claim": uses 1–4 proved at packet level; no coded consumer); `builds/holistic/E1/verify_football_data_uses.py` (records `consumer: packet`).
- Status: open
- Fix: Record; B1 to update `artifact_spec.md` + verifier consumer strings when it starts reading the blocks. Any future claim of code consumption must update the spec and the script together. Note: E1 had no standalone draft entry file — this entry is composed from the coordinator log summary + E1 evidence; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: B1 builder (when it starts reading the blocks).

### F-136 — validate_board.py reads the wall clock (determinism hole)

- Date: 2026-12-01
- Severity: HIGH
- Source: E7 build (plan item E7); `builds/holistic/E7/findings_proposed.md` (F-E7-01)
- Claim: `validate_board.py` `_r21_cross_check` calls `datetime.now(timezone.utc).astimezone(WAT)` for every no-bet with a `kicked_off`/`buffer` code. The same board validated at two different times can give two different verdicts. It does NOT fire on the 1 Dec corrected board (the single NO_BET has no structured code), which is why the frozen validate transcript reproduces byte-for-byte — but the first future board with a `kicked_off`/`buffer` no-bet would break the golden master.
- Evidence: `validate_board.py:612` (live file); staged patch test proves the branch flips with the reference time (synthetic board: `--as-of 09:00` → FAIL, `--as-of 11:00` → PASS on a 10:00 kickoff).
- Status: open
- Fix: Staged `patches/validate_board_asof.patch` — `--as-of` flag injecting the reference time; live behaviour unchanged when the flag is absent. Status: STAGED, not applied (coordinator decision — DEFERRED to the next integration window, with separate review + full-suite re-run + manifest hash rebuild).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (deferred patch decision).

### F-137 — Plan wording: which byte streams the golden master pins

- Date: 2026-12-01
- Severity: LOW
- Source: E7 build (plan item E7); `builds/holistic/E7/findings_proposed.md` (F-E7-02)
- Claim: Plan E7 / C1 §12.3 say "the gate must reproduce the frozen outputs byte-for-byte on re-run" without saying which byte streams count. `verify_board.py` stdout embeds the `--out` path, so it can never be byte-stable across invocations with different paths; only its `--out` JSON is a pure function of the inputs.
- Evidence: Two verify runs to different `--out` paths: JSON sha256 identical (`00d25599…`), stdout differs only in the final "report written to …" line. Source file: `builds/holistic/E7/findings_proposed.md`.
- Status: open
- Fix: Proposed (doc only): one line in C1 §12.3 — "pinned outputs are the verify `--out` JSON bytes and the validate stdout bytes; verify stdout is not pinned." Research grounding: Zylos (2026) decision order, `builds/holistic/E7/research_note.md` R4. Needs a plan-owner call.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: plan owner (C1 §12.3 wording).

### F-138 — Plan wording: the corpus roles have no file names

- Date: 2026-12-01
- Severity: LOW
- Source: E7 build (plan item E7); `builds/holistic/E7/findings_proposed.md` (F-E7-03)
- Claim: E7 names the corpus by role ("events packet, gismo packet, live inventory snapshot, verdict file + swap log") without file names, and "verdict file" is ambiguous (the board's `verdicts_*.json` vs the verifier's `verifier_result_*.json`).
- Evidence: This build resolved the roles to exact files in `corpus/manifest.json` (inputs: events/enrichment/verdicts/slips/sweep/fixtures; outputs: validate stdout + verify `--out` JSON + empty swap log). The resolution is a judgement call, recorded here.
- Status: open
- Fix: Proposed (doc only): adopt the manifest's file list as the canonical corpus definition in E7.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: plan owner (E7 wording).

### F-139 — Buffered validate stdout lost on redirect (observation, unconfirmed)

- Date: 2026-12-01
- Severity: LOW
- Source: E7 build (plan item E7); `builds/holistic/E7/findings_proposed.md` (F-E7-04)
- Claim: In this session, two `python3 validate_board.py … > file` runs on the v6 board exited 1 with a 0-byte transcript; the same command with `python3 -u` (and piped through `tail`) reproduced normally, and a later `python3 -u … > file` run also reproduced normally. The two empty runs are unexplained — possibly an environment buffering/reaping quirk, not a code defect (the code returns normally through `main()`, which flushes on exit).
- Evidence: `/tmp/e7probe/validate_v6.txt`, `validate_v6b.txt` (0 bytes, exit 1) vs `validate_v6c.txt` (17 FAIL / 27 WARN, exit 1, `-u`). Source file: `builds/holistic/E7/findings_proposed.md`.
- Status: open
- Fix: OBSERVATION, not a defect. The golden-master runner mandates `python3 -u` for both passes, which reproduces reliably. If a buffered run loses output again, re-open as a defect with the new evidence.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E7 builder (re-open only with new evidence).

### F-140 — FCSB DC edge is −4.5 pts on market-derived probabilities

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E7 build (plan item E7); `builds/holistic/E7/findings_proposed.md` (F-E7-05)
- Claim: The FCSB Double Chance verdict records `raw_edge: +4.8` with no `p_win`/`p_draw`. Margin-removed live 1X2 (1.21/5.7/10.0 → 0.750/0.159/0.091) gives DC 1X P = 0.909, fair 1.10, book 1.05, EV −4.5 pts. Merely adding the fields would FAIL R25 on the edge line (|−4.5 − 4.8| = 9.3 > 1.5). The v2 fix must re-analyse the leg (recompute edge + combined score + re-rank), not patch one field.
- Evidence: `events.json` FCSB 1X2 market; `_check_dc` in `validate_board.py:537-581`; worked arithmetic in `builds/holistic/E7/upgrade_path.md`.
- Status: open
- Fix: Fixed by the v2 upgrade procedure; the v1 master pins the failing state until then. Owned by the v2 upgrade (re-analysis: recompute edge + score + re-rank, not a one-field patch).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: v2 upgrade owner.

### F-141 — No swap log exists (C1 swap engine unbuilt)

- Date: 2026-12-01
- Severity: LOW
- Source: E7 build (plan item E7); `builds/holistic/E7/findings_proposed.md` (F-E7-06)
- Claim: There is no `verifier_swaps_*.json` anywhere in the 1 Dec run folder. The built slice-1 verifier only labels/drops legs; it has no swap engine, so the 1 Dec board produced no swaps and no swap log.
- Evidence: `ls` of the run folder; `verify_board.py` source (no swap code path).
- Status: open
- Fix: LOGGED (expected; C1 slices 2–3). The frozen swap log is the explicit empty log (`swaps: [], swap_engine: "not_built"`). It is replaced by a real schema-valid C1 §7.1 log at the promotion where the swap engine first runs.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder (slices 2–3).

### F-142 — getUpdates cannot read back an outbound send

- Date: 2026-12-01
- Severity: LOW
- Source: A1 build (plan item A1); `builds/holistic/A1/INTEGRATION_NOTE.md` §4 (F-A1-1)
- Claim: Plan §A1 / C1 §8.2 and the built code told the operator to resolve AMBIGUOUS entries "via getUpdates". The Bot API returns only inbound updates on getUpdates and has no getMessage/read-history method (sources in `builds/holistic/A1/research_note.md` §Change 1); the valid read-back is the message visible in the chat history on Peter's device. No threshold or behaviour is affected.
- Evidence: `builds/holistic/A1/research_note.md` §Change 1 (Bot API: getUpdates returns inbound updates only, no read-history method); plan §A1 / C1 §8.2 wording.
- Status: open
- Fix: The code wording is fixed by the A1 patches; the plan/cron wording ("resolve ... only after read-back") should be aligned the same way when the cron text is next edited — the pipeline cron's M3 resolve procedure must name chat history instead of getUpdates. Open until that wording lands.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (cron wording).

### F-143 — WITHHELD page sent via Telegram would be recorded under the wrong artifact

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A1 build (plan item A1); `builds/holistic/A1/INTEGRATION_NOTE.md` §4 (F-A1-2)
- Claim: The pipeline cron step 6 says a WITHHELD page goes out "via send_telegram.py send-document" once Telegram is wired — but `send-document` hardcodes artifact `report.html`. Sending `withheld.html` that way would write a SENT entry for `report.html` and block the later corrected-board delivery of the real report for that date.
- Evidence: `send_telegram.py` `send-document` (artifact hardcoded `report.html`); pipeline cron step 6 wording; `builds/holistic/A1/INTEGRATION_NOTE.md` §4.
- Status: open
- Fix: When E4 wires Telegram, the WITHHELD send needs its own artifact key (`withheld.html`) in `send_telegram.py` — or the page goes out in chat only and Telegram carries just a text notice. Do NOT apply the cron amendment's step-6 Telegram line verbatim until this is decided.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E4 builder (wiring).

### F-144 — Headline CLV is vs the vigged close (supplementary clv_log_novig field proposed)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-NEW-CLV-NOVIG)
- Claim: `clv.py::clv_for_pick` compares against the quoted Bookie close / vigged football-data consensus; the corroboration check confirms overround > 1 but nothing strips the margin. Research (Pinnodds, TheRundown, Verdecto; Pitcan 2026 — see `builds/holistic/A5/research_note.md` §2) is unanimous: headline CLV must be vs the no-vig/fair close; raw CLV vs a vigged close is "always more flattering" (Verdecto example: raw +6.06% vs no-vig +1.65%).
- Evidence: `clv.py::clv_for_pick`; `builds/holistic/A5/research_note.md` §2 (Pinnodds, TheRundown, Verdecto, Pitcan 2026).
- Status: open
- Fix: Proposed — add a supplementary `clv_log_novig` field (de-vigged from the full closing trio/pair the corroboration step already verifies) alongside the existing raw log CLV; report both in `mean_clv`. The plan's log-form CLV stays the headline for comparability with the 1 Dec dry run. Needs coordinator approval before building; small E2-adjacent change (corroborating legs plumbed through `closing_entry_for_pick`), not an A5 rebuild.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (approval decision).

### F-145 — learning.py fair is raw implied, never de-vigged

- Date: 2026-12-01
- Severity: LOW
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-NEW-FAIR-DEVIG)
- Claim: `learning.py` documents `fair` as 1/odds (raw implied) and `fair_is_raw_implied` is always True; the old docstring promised a de-vigged fair "where derivable" (fixed honestly by patch 03). Deriving the de-vigged fair from the 1X2 ladder (DC/DNB/1X2) is a follow-up, not built here — it should use `grading.devig_1x2_method` (patch 06) so the OO-EPC choice is consistent with the CLV path.
- Evidence: `learning.py` (`fair` = 1/odds, `fair_is_raw_implied` always True); `builds/holistic/A5/findings_register_entries.md` (F-NEW-FAIR-DEVIG).
- Status: open
- Fix: Proposed — build the derivation as a follow-up item; until then the learning rows keep the honest raw-implied definition.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (follow-up item).

### F-146 — closing_prices.json has no producer

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-NEW-CLOSING-PRICES)
- Claim: `closing_prices.json` has readers (`scoring.py`, `clv.py`, `learning.py`) but no producer anywhere in live code; the jsonl capture (`closing_odds/<date>.jsonl`) is the live producer. Either the file is a legacy reference that should be removed from the readers' fallback chain, or a producer should be written. Left as-is by A5 (no behaviour changed).
- Evidence: `grep -rn closing_prices.json` over the live files dir (readers only: `scoring.py`, `clv.py`, `learning.py` docstring; no writer); `builds/holistic/A5/findings_register_entries.md` (F-NEW-CLOSING-PRICES).
- Status: fixed
- Fix: ANSWERED by E3's driver — `closing_snapshot_driver.py` (E3, `builds/holistic/E3/new_files/closing_snapshot_driver.py`) is the writer for `closing_prices.json` (the artifact `scoring.py` prefers, which previously had NO writer). Per the coordinator log, F-146 is answered by E3's driver; the E2/E3 driver reconciliation lands ONE driver (E3's). Live cron wiring (driver tick inside the `goat-closing-sweep` job) still to be verified after the amendment lands.
- Verifier: E3 tests `TestSnapshotDriver` (driver→matcher→CLV round-trip, patched-tree run 36/36); live verification after the amended sweep tick runs.

### F-147 — T-30m snapshot driver missing; early-pass fixtures uncovered

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-NEW-T30M)
- Claim: `closing_odds_snapshot.py` is a stdout-only CLI (no writer, no `--run-dir`/`--window`), so snapshot closes cannot reach `scoring.py`'s CLV path; the closing sweep reads `verdicts.json` only, so 00:00–06:00 WAT early-pass fixtures (`early_*.json`) get no closing capture.
- Evidence: `closing_odds_snapshot.py` (stdout-only CLI); sweep reads `verdicts.json` only; `builds/holistic/A5/t30m_driver_contract.md`.
- Status: fixed
- Fix: ANSWERED by E3's driver — `closing_snapshot_driver.py` (E3) with `--extra-verdicts` (repeatable) covers early-pass verdicts; E3-P3 adds `--extra-verdicts` to the sweep. Per the coordinator log, F-147 is answered by E3's driver, pending the E2/E3 reconciliation (one driver lands — E3's). Until the driver tick lands, the 3 Dec checklist records the gap as expected `unavailable` CLV, not an error.
- Verifier: E3 tests `TestSnapshotDriver` + `TestExtraVerdicts` (patched-tree run 36/36); live verification needs the amended sweep to run against a real early-pass night.

### F-148 — Schema-v2 candidate: record per-stage inputs_hash alongside each idempotency key

- Date: 2026-12-01
- Severity: LOW
- Source: A2 build (plan item A2); `builds/holistic/A2/research_note.md` (FR-A2-1)
- Claim: Record the per-stage `inputs_hash` alongside each idempotency key in the manifest, so a consumer can verify the fingerprint without recomputing it (IETF fingerprint rule, made explicit). The property already holds cryptographically; this is observability, not a fix.
- Evidence: `builds/holistic/A2/research_note.md` (FR-A2-1); `run_manifest.py` (per-stage idempotency keys, no `inputs_hash` recorded).
- Status: open
- Fix: Schema-v2 candidate — NOT a patch; schema v1 is frozen for the 2 Dec run. File as open, do not implement at landing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (schema-v2 item).

### F-149 — Schema-v2 candidate: add run_date to each AgentError dict

- Date: 2026-12-01
- Severity: LOW
- Source: A2 build (plan item A2); `builds/holistic/A2/research_note.md` (FR-A2-2)
- Claim: Add `run_date` to each `AgentError` dict at manifest-build time (RFC 9457 `instance` analogue) so an error copied out of a manifest still names its run.
- Evidence: `builds/holistic/A2/research_note.md` (FR-A2-2); `run_manifest.py` (`AgentError` dicts carry no `run_date`).
- Status: open
- Fix: Schema-v2 candidate — NOT a patch; schema v1 is frozen for the 2 Dec run. File as open, do not implement at landing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (schema-v2 item).

### F-150 — No circuit breaker on repeated source failures (future item, not A2)

- Date: 2026-12-01
- Severity: LOW
- Source: A2 build (plan item A2); `builds/holistic/A2/research_note.md` (FR-A2-3)
- Claim: Paul & Nandy (2026) measured circuit breakers at −89% cascade propagation. GOAT AI retries a failed source up to 3 times with backoff but has no breaker. After the first live weeks, measure whether repeated source failures cascade into the checklist; a breaker is a separate item if the data supports it.
- Evidence: `builds/holistic/A2/research_note.md` (FR-A2-3); Paul & Nandy (2026).
- Status: open
- Fix: Future item, not A2 — no code change. Measure after the first live weeks; a breaker is a separate item if the data supports it.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (future item).

### F-151 — "AH prices populated in 0 of 36,065 rows" is a parser gap, not a data gap

- Date: 2026-12-01
- Severity: CRITICAL
- Source: A4 build (plan item A4); `builds/holistic/A4/findings_entries.md` (draft F-071)
- Claim: The football-data corpus carries no usable AH closing prices (plan §A4; `builds/item4/evidence_item4.md` §7: "AvgAHH/AvgAHA are populated in 0 of 36,065 rows"; "football-data's CSVs carry no usable AH closing prices for these divisions").
- Evidence: Raw CSV headers carry the full AH price set (`AvgCAHH/AvgCAHA`, `B365CAHH/B365CAHA`, `AvgAHH/AvgAHA`, `B365AHH/B365AHA`); re-counted 1 Dec 2026 ~19:50 WAT: 38,675 raw rows, `AvgCAHH` populated in 38,646 (99.9%). `refresh.py::parse_csv`'s odds whitelist keeps the AH LINES (`AHh`, `AHCh`) but drops all eight AH price columns, so parsed rows never carry them. `backtest.py::load_seasons` reads via `parse_csv` (line 129) — that is how the 0-count was produced. `fd_match_to_legs` therefore yields zero `fd_ah` legs; the fd-replay total 180,109 = 108,063 (1X2) + 72,046 (O/U 2.5). The AH sign discrepancy in Phase 2 `backtest.py:440` (`gd > ah_line`, inverted) stands as caught — it never fired only because the parser starved it of prices.
- Status: open
- Fix: Patch_01 (add the eight AH price columns to the `parse_csv` whitelist). Simulated effect on a temp copy: 36,034 AH legs over five seasons (2122: 7,316; 2223: 7,249; 2324: 7,247; 2425: 7,129; 2526: 7,093); fd-replay corpus 180,109 → 216,143 legs. Plan §J's AH row ("0 → ~60,000 (archangel)") should read "0 → ~36,000 (football-data, after the parser patch) → ~60,000 (archangel)"; D1 stays valuable (Pinnacle prices + movements) but is no longer the ONLY AH route. The §A4/§D1 sentences need the matching correction (true of parsed rows, false of raw rows).
- Verifier: `tests/test_a4_ah_parser_patch.py` (3/3 pass) — the live parser drops the columns; the patched copy yields exactly one AH leg per scored match.

### F-152 — The gate's trials count must count every variant tried, including discarded ones

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A4 build (plan item A4); `builds/holistic/A4/findings_entries.md` (draft F-072)
- Claim: The significance gate's trial-count deflation (floor × √trials, Bonferroni CI level) is only as honest as the trial count fed to it.
- Evidence: White (2000), "A Reality Check for Data Snooping", Econometrica — the correction only works on what you record; every variant tried, including discarded ones, must be in the comparison (naive p = 0.0036 → reality-check p = 0.2040 over 3,654 models). Bailey & López de Prado (2014) make the same point the other way: the binding constraint on a multi-candidate search is the NUMBER of trials. The gate mechanism already exists (`trials` parameter); nothing in the review process currently forces an honest count into it. Source file: `builds/holistic/A4/findings_entries.md`.
- Status: open
- Fix: Process, not code. Every 06:30 review records the trial count in the gate report, counting every weight/config variant tried — including discarded ones — and the count is written into the findings register entry for that review. No code change (the mechanism is already there).
- Verifier: Review-template check (each gate report from the 3 Dec review onward carries a `trials` value with a one-line justification).

### F-153 — The 0.002 effect floor is a screen; the bootstrap CI is the test

- Date: 2026-12-01
- Severity: LOW
- Source: A4 build (plan item A4); `builds/holistic/A4/findings_entries.md` (draft F-073)
- Claim: Nothing in the research contradicts minN 300 / floor 0.002 / 95% CI / 1,000 bootstraps — but the floor must not be mistaken for the test itself.
- Evidence: Pitcan 2026 (arXiv:2608.11505) — a REAL, detectable RPS gap (market vs model) was +0.0067 with 95% CI [0.0046, 0.0088] over n = 2,660 test matches, ~3.5× the 0.002 floor. At n = 300 the standard error of a paired RPS diff (sd ≈ 0.05) is ≈ 0.003, so the floor alone sits below one standard error. Consistent with the plan's own caveat ("minN 300 cannot prove a small edge — it only stops the obviously noisy moves"). No threshold rewritten. Source file: `builds/holistic/A4/findings_entries.md`.
- Status: verified
- Fix: None. Recorded so no future builder "tightens" the gate by raising the floor alone, or "loosens" it by citing the floor as proof. The CI does the work; the floor only screens trivial effects before bootstrapping.
- Verifier: `tests/test_a4_gate_mutations.py` (`test_mutation_floor_removed_would_pass_trivial_delta` proves the floor screens a 0.001 delta that the CI alone would accept).

### F-154 — P1 log-pool gate staged (Pitcan 2026); C1 side still to build

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A4 build (plan item A4); `builds/holistic/A4/findings_entries.md` (draft F-074)
- Claim: The P1 log-pool-weight gate is staged for A4 (approved by Peter 1 Dec 2026 ~19:50 WAT). The C1 side (pool-weight check on swap triggers in the verifier's P2) is NOT part of this patch.
- Evidence: `logpool_gate.py` (staged) + `patch_02_logpool_gate.md`; tests `tests/test_a4_logpool.py` (10/10 pass): placebo w = 0, informative w > 0 + accept, competitive-accuracy mutation (60% accuracy matching the market, w = 0 → reject), sub-minN block, market_source refusal, determinism, per-family label. Note recorded in the test: against a CALIBRATED market no model can strictly beat it on argmax accuracy without carrying signal — so the honest form of the proposal's mutation test is the competitive-accuracy one, not a strict-beats one.
- Status: open
- Fix: Land patch_02 (copy in `logpool_gate.py`, apply the four wiring changes to `significance_gate.py`, copy in the tests). C1's builder takes the verifier-P2 side. Note: the C1↔A4 "one-import swap" is NOT a literal one-import swap — A4's `logpool_gate.py` exposes no `load_pool_weights` / `pool_weight_status`; C1's `goat_verifier_poolweight.py` stays the verifier-side consumer until a producer/adapter exists (see the G2 landing plan §A4.3).
- Verifier: `tests/test_a4_logpool.py` + `tests/test_a4_wiring_after_landing.py` (skipped until patch_02 lands, then asserts the wiring).

### F-155 — P5 dual-score gate staged; fitted map itself is A8's at 30 days

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A4 build (plan item A4); `builds/holistic/A4/findings_entries.md` (draft F-075)
- Claim: The P5 dual-score calibration-map gate is staged for A4 (approved by Peter 1 Dec 2026 ~19:50 WAT). The fitted map itself (temperature scaling, Platt intercept, Dirichlet for 1X2) is NOT built here — it is A8's at the 30-day gate.
- Evidence: `calibration_gate.py` (staged) + `patch_03_calibration_gate.md`; tests `tests/test_a4_calibration_gate.py` (12/12 pass): both-scores accept; Brier-only reject (Foster & Hart case); log-loss-only reject (mirror); neither reject; sub-minN block; temperature fit on train → gate accepts on held-out; MCB/DSC/UNC decomposition (miscalibration shows as MCB); SmoothECE sanity; reliability-table counts. Citations verified live 1 Dec 2026: Foster & Hart 2026, arXiv:2605.26703 (calibeating need not imply proper calibeating); Wheatcroft 2019, arXiv:1908.08980 (ignorance score identifies perfect forecasts fastest).
- Status: open
- Fix: Land patch_03 (copy in `calibration_gate.py` + tests; the `significance_gate.py` header pointer is shared with patch_02 — do not apply twice). A8 takes the production fit at the 30-day gate, judged by this gate on held-out rows.
- Verifier: `tests/test_a4_calibration_gate.py`.

### F-156 — Pinnacle coverage of minor leagues likely absent — plan claim WRONG (Jamaica PL has a full history)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-1)
- Claim: "Pinnacle coverage of minor leagues (e.g. Jamaica Premier League) is likely absent" is WRONG. Arnett Gardens v Chapelton Maroons (Jamaica Premier League) has a full Pinnacle market-101 history (148 points/outcome, close 1.625/3.94/4.62). Full-board sweep (measured 1 Dec 2026): 70.6% of all settled fixtures (60/85) and 75.0% of settled 1X2 selections (6/8) have a Pinnacle close.
- Evidence: `builds/holistic/E2/parser_proof.md` §4; Arnett Gardens v Chapelton Maroons market-101 history (148 points/outcome, close 1.625/3.94/4.62).
- Status: verified
- Fix: Plan claim corrected — Jamaica PL has a full 148-pt/outcome history; 70.6% of settled fixtures / 75.0% of settled 1X2 selections have a Pinnacle close. No code change.
- Verifier: `builds/holistic/E2/parser_proof.md` §4 (measured 1 Dec 2026); E2 tests `test_e2_real_shape.py` (44/44 OK).

### F-157 — Built history + fixtures parsers return None on real OddsPapi responses

- Date: 2026-12-01
- Severity: HIGH
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-2)
- Claim: The built history + fixtures parsers return None on real OddsPapi responses (shape mismatch: nested dicts, not top-level arrays; `participant1Name` not `homeTeam`). The "first real response unproven" gap was a real defect, not just unproven.
- Evidence: `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-2); `builds/holistic/E2/sharp_closing_real.py` (staged rewrite); real OddsPapi responses (nested dicts, `participant1Name`).
- Status: fixed
- Fix: Fixed by the staged rewrite (§1 of PATCH_NOTES — streaming parsers + doc parsers in `sharp_closing_real.py`, merged into live `sharp_closing.py` per E2-M1).
- Verifier: E2 tests `test_e2_real_shape.py` (44/44 OK, incl. real trimmed fixtures).

### F-158 — load_scope 1x2 filter matches zero real verdicts

- Date: 2026-12-01
- Severity: HIGH
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-3)
- Claim: `sharp_history_pull.load_scope` filters `market_family == "1x2"`; real verdicts carry `market == "1X2"` and no `market_family` — scope is empty on real data (0 of 53 1X2 verdicts match).
- Evidence: `sharp_history_pull.py::load_scope` (live, line 71); real verdicts carry `market: "1X2"` and no `market_family` key; `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-3).
- Status: fixed
- Fix: Fix §2 of PATCH_NOTES (E2-M2): `load_scope` accepts `market == "1X2"` OR `market_family == "1x2"` and normalises both to family `1x2`. Same root cause, second site (coordinator-added E2-M4): `sharp_closing.py::fetch_sharp_close` gates on `market_family == "1x2"` — apply the same normalisation there.
- Verifier: E2 tests `test_e2_real_shape.py` (asserts the fixed behaviour: `market_family == "1x2"` on rows built from real verdicts).

### F-159 — closing_quote_for gets fam=None (A5/E3-owned, same root as F-118)

- Date: 2026-12-01
- Severity: HIGH
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-4)
- Claim: Real verdicts carry no `market_family`, so `closing_odds.closing_quote_for` receives `fam=None` and marks every sweep row `usable=False`. Same root cause as F-118.
- Evidence: `closing_odds.py::capture_due` passes the pick straight to `closing_quote_for` with `fam=None` (live, line 236); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-4).
- Status: fixed
- Fix: Fixed by E3-P3 (`family_for_pick` inside `closing_quote_for` covers the sweep and every other caller). E2's §4 one-liner is superseded — do not apply both.
- Verifier: E3 tests `TestFamilyInference` (patched-tree run 36/36).

### F-160 — CLV must use the FAIR close, not raw

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-5)
- Claim: `sharp_clv_for_pick` measures CLV on the RAW Pinnacle close; the literature is unanimous for the FAIR (de-vigged) close (raw flatters by the margin: 2.7–11.2% measured).
- Evidence: `clv.py::sharp_clv_for_pick` (live, line 165 — computes on the raw close only, no `fair_odds` reference); margins 2.7–11.2% measured; `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-5).
- Status: fixed
- Fix: Fix §3 of PATCH_NOTES (E2-M3): `sharp_clv_for_pick` computes sharp CLV on the FAIR close when `fair_odds` is present (raw kept for audit); output gains `closing_odds_fair` + `clv_basis` (`"fair"` / `"raw (fair unavailable)"`). Fall back to raw only when `fair_odds` is absent (old files), flagged, never silently.
- Verifier: E2 tests `test_e2_real_shape.py` (44/44 OK).

### F-161 — Cap gates history pulls too

- Date: 2026-12-01
- Severity: MEDIUM
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-6)
- Claim: `/v4/historical-odds` is quota-free BUT "refused once your quota is used up" — the cap gates the history path too.
- Evidence: OddsPapi FAQ (historical-odds refused once quota used up); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-6).
- Status: fixed
- Fix: Ledger `allow()` check before history pulls (§2 of PATCH_NOTES, E2-M2). Note the December baseline: the live `cost_ledger.json` is reconciled at 13 used / 237 left (not the E2 seed 8/242, not the brief's stale 12/238); `oddspapi_call_ledger.py` `SEED_DECEMBER_2026` must be 13 before first use (or the month ledger pre-seeded from the reconciled record).
- Verifier: E2 tests `test_e2_real_shape.py` (44/44 OK); ledger summary must read mtd 13 for 2026-12.

### F-162 — trueStartTime unreliable; Bookie kickoff is the cut

- Date: 2026-12-01
- Severity: LOW
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-7)
- Claim: OddsPapi `trueStartTime` is usually the real kickoff, but is sometimes None and was once 61s BEFORE the scheduled start (Huda Hue 1 Dec). Bookie's kickoff stays the authoritative cut; `trueStartTime` is recorded for audit only.
- Evidence: `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-7); Huda Hue 1 Dec (`trueStartTime` 61s before scheduled start).
- Status: open
- Fix: Record (nuance) — Bookie's kickoff stays the authoritative cut; `trueStartTime` audit-only. No code change.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: E2 builder.

### F-163 — Outcomes objects unordered; live sharp_closing.py needs the fix

- Date: 2026-12-01
- Severity: HIGH
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-8)
- Claim: The outcomes objects in real OddsPapi responses are NOT ordered (live board lists them 103, 102, 101). The staged streaming parsers originally assumed 101/102/103 order and returned None on the re-pulled live board. This defect would also have broken the live `sharp_closing.py` streaming path on real boards — apply the same key-scan fix there.
- Evidence: `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-8); real OddsPapi responses (outcomes 103, 102, 101); live `sharp_closing.py` streaming path (`iter_json_array_elements` + `_history_point`).
- Status: fixed
- Fix: Fixed in `sharp_closing_real.py`: both streaming parsers now scan the outcomes object key-by-key via `_next_key` (+ `_open_outcomes`, `_close_two` for the history parser's brace accounting after per-point streaming). The doc parsers were already order-independent (dict access). The unordered-outcomes fix lands in live `sharp_closing.py` as part of merge E2-M1. Covered by the real trimmed fixtures in `test_e2_real_shape.py` (44 tests, all green). Timestamp format fixed at the same time (`_iso_millis` — millisecond ISO).
- Verifier: E2 tests `test_e2_real_shape.py` (44/44 OK, incl. real trimmed fixtures with out-of-order outcomes).

### F-164 — SportsGameOdds adds nothing

- Date: 2026-12-01
- Severity: LOW
- Source: E2 build (plan item E2); `builds/holistic/E2/PATCH_NOTES.md` §7 (F-E2-9)
- Claim: On this key's Amateur tier SportsGameOdds adds NOTHING for E2 — 2 soccer leagues (UCL, MLS), no Pinnacle, no Championship, no historical prices. Do NOT integrate; do NOT displace the OddsPapi design.
- Evidence: `builds/holistic/E2/measurement/sportsgameodds_eval.json` (5 calls: `/v2/leagues` returns 8 leagues, 2 soccer — UCL, MLS; UCL events carry 8 bookmakers and NO Pinnacle; Coventry v Ipswich NOT FOUND; finalised events return data but 0 bookmakers — no historical prices, no closing line); locked in by `TestSportsGameOddsVerdict` in `test_e2_real_shape.py`.
- Status: verified
- Fix: None — do NOT integrate SportsGameOdds; `sportsgameodds_eval.py` stays in staging (evaluation script only). `SPORTS_GAMEODDS_KEY` stays held in the `.env` for re-evaluation only if the tier changes (e.g. Pro upgrade — then re-check Pinnacle presence + league list).
- Verifier: `builds/holistic/E2/measurement/sportsgameodds_eval.json`; `TestSportsGameOddsVerdict` in `test_e2_real_shape.py`.

### F-165 — Suite step timeout (300s) is shorter than the measured suite runtime (~563s); step 2 always FAILs

- Date: 2026-12-01
- Severity: HIGH
- Source: A3 ratification live acceptance run, 1 Dec 2026 ~20:00 WAT; `builds/holistic/A3/staged_findings_entries.md` (draft F-082)
- Claim: `acceptance.py` step 2 runs the regression suite with timeout=300, written when the suite was 152 tests (~10s). The 513-test suite now takes ~563s, so step 2 is killed at 300s (exit 124, "(no Ran line)") on every run — acceptance can never PASS end-to-end even on a clean board, and the failure looks like a suite failure rather than a timeout.
- Evidence: `builds/holistic/A3/evidence_acceptance_live_2026-12-01.log` step 2 ("exit: 124 / expected: exit 0 and an OK result line / observed: (no Ran line)"); `builds/holistic/A3/evidence_suite_rerun2_2026-12-01.log` ("Ran 513 tests in 563.620s / OK (skipped=2)").
- Status: open
- Fix: Staged patch A3-1 — `SUITE_TIMEOUT_S = 900`. If the suite passes 900s, the timeout itself is the finding, not the suite.
- Verifier: Unfiled at ratification (1 Dec 2026). Owner: A3 builder.

### F-166 — /tmp exhaustion recurred: suite went red on ENOSPC (199 errors)

- Date: 2026-12-01
- Severity: HIGH
- Source: A3 ratification live re-run, 1 Dec 2026 ~19:47 WAT; builds/BUILD_INTEGRATION.md review (same failure at 482 tests); `builds/holistic/A3/staged_findings_entries.md` (draft F-077)
- Claim: /tmp is a 512 MB tmpfs shared by all builders' probes and the suite's temp copies (events.json alone is ~170 MB; the item-3 tests copy it per test). On 1 Dec ~19:47 WAT the full suite failed with 199 errors, all OSError: [Errno 28] No space left on device (two leaked item3_test_* dirs, 337 MB, from crashed runs; /tmp at 100%). The same failure mode already hit the build review at 482 tests ("the suite needs >=500 MB free"). A gate that goes red for environmental reasons teaches the team to ignore red gates — the opposite of the F-04 lesson.
- Evidence: `builds/holistic/A3/evidence_suite_rerun_2026-12-01.log` — "Ran 513 tests in 109.387s / FAILED (failures=1, errors=199, skipped=2)"; `df -h /tmp`: "tmpfs 512M 512M 0 100% /tmp"; `du`: item3_test_wk8czxz0 169M, item3_test_x8a5wara 168M. After removing the two leaked dirs and re-running with TMPDIR on the large filesystem: "Ran 513 tests in 563.620s / OK (skipped=2)".
- Status: open
- Fix: Staged patch A3-4 (`acceptance.py` temp-space pre-flight check with a printed TMPDIR remedy) + invoke the suite and `acceptance.py` with TMPDIR on the large filesystem until /tmp is enlarged or the temp copies are shrunk (the review already shrank one copy: `test_item4_harness` builds a synthetic 3-event events.json instead of copying the 176 MB live file).
- Verifier: Unfiled at ratification (1 Dec 2026). Owner: coordinator (environment) + A3 builder (patch A3-4).

### F-167 — Acceptance step 5 temp dir breaks the manifest write; rep-calib WARNs on every acceptance run

- Date: 2026-12-01
- Severity: LOW/MEDIUM
- Source: A3 ratification live run, 1 Dec 2026; `run_checklist.py:840-842`; `builds/holistic/A3/staged_findings_entries.md` (draft F-081)
- Claim: `run_checklist.py` derives run_date from the run folder basename and refuses to write a manifest for a non-date basename. Acceptance step 5 ran it in `acceptance_checklist_<random>`, so the manifest was never written and rep-calib WARNed ("manifest not written: refusing to write an invalid manifest: run_date is not YYYY-MM-DD") on every acceptance run — the step never exercised the manifest path it is supposed to check.
- Evidence: `builds/holistic/A3/evidence_acceptance_live_2026-12-01.log` step 5 (counts 12 PASS / 4 FAIL / 4 WARN / 1 PENDING, rep-calib WARN); direct probe: same checklist on a 2026-12-01-named copy writes `manifest.json` (3,330 bytes) and rep-calib becomes N/A ("no results.json for 2026-11-30 yet"), counts 12 PASS / 4 FAIL / 3 WARN / 1 N/A / 1 PENDING.
- Status: open
- Fix: Staged patch A3-5 — step 5 runs the checklist in a `<tmp>/<run-date>/` subdir. Verified by the direct probe above and by `tests/test_a3_ratification.py::ChecklistDateDirTest`.
- Verifier: Unfiled at ratification (1 Dec 2026). Owner: A3 builder.

### F-168 — Evidence anchoring unchecked: parser accepts any non-empty Evidence; 29 live entries lack a file:line

- Date: 2026-12-01
- Severity: LOW/MEDIUM
- Source: A3 ratification audit of parse_register + findings_register.md, 1 Dec 2026; plan §A3 delta (L1); `builds/holistic/A3/staged_findings_entries.md` (draft F-079)
- Claim: The plan's L1 delta for A3 is "evidence anchoring (file/line/probe-output citations per claim)", but `parse_register` only checked that Evidence was non-empty — bare prose ("confirmed during review") would pass. Audit: all 70 live entries carry some anchor, but only 41 carry a file:line; 29 carry a file reference without a line (F-006, F-012, F-029, F-037, F-038, F-045–F-069).
- Evidence: A3 ratification anchor audit (`builds/holistic/A3/evidence_acceptance_live_2026-12-01.log` companion run): anchor-class histogram 39 file:line+section, 20 file-only+section, 9 file-only, 2 file:line; 29 entries without file:line listed in full in the audit output.
- Status: open
- Fix: Staged patch A3-2 enforces an anchor (file reference, probe-output citation, evidence doc, or command) — the live register passes 70/70 under it. Follow-up (not imposed): tighten to file:line, which requires upgrading the 29 file-only entries first.
- Verifier: Unfiled at ratification (1 Dec 2026). Owner: A3 builder.

### F-169 — Mutant-red covers only 2 operators; a 40-leg cap mutant cannot be built (no validator cap rule)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A3 ratification, 1 Dec 2026; research: Kahani & Bagherzadeh 2026 (arXiv 2611.09895v1), arXiv 2610.02928; `builds/holistic/A3/staged_findings_entries.md` (draft F-080)
- Claim: Step 4 proved the gate can go red on exactly two fault classes (R25 DNB edge, R17 Under). Restriction-removal is the least detected fault class in the literature (0.19–0.28 kill rate), and GOAT AI's two restriction rules (R21 structured no-bet code, R11 no duplicate eventId) were untested. Separately, the 40-leg slip cap has no validator rule at all (cap enforcement is at booking time and reports not_available per A2/E2), so no cap mutant can be built until a cap rule exists.
- Evidence: `acceptance.py` step 4 (live file — only build_mutant_board, two operators); arXiv 2611.09895v1 §Abstract ("Restriction-removal (Res-Rem) is the least detected fault for the baselines (0.19 to 0.28 vs 1.000)"); plan §A2 (cap enforcement reports not_available).
- Status: open
- Fix: Staged patch A3-3 adds the R11 + R21 restriction mutants (both verified killed live on the 1 Dec board: R11 2→3 FAILs, R21 sel->nobet 2→5 FAILs). The cap mutant stays open until a validator cap rule exists — file it against the cap-rule work, not against `acceptance.py`.
- Verifier: Unfiled at ratification (1 Dec 2026). Owner: A3 builder (patch A3-3); cap rule owner: coordinator.

### F-170 — acceptance.py step-6 docstring stale: "These modules are not built yet"

- Date: 2026-12-01
- Severity: LOW
- Source: A3 ratification read of acceptance.py, 1 Dec 2026; `builds/holistic/A3/staged_findings_entries.md` (draft F-078)
- Claim: The module docstring for step 6 says the delivery ledger (import item 1), RunManifest (item 2) and results.json "are not built yet". Items 1 and 2 were built and integrated 1 Dec 2026 (ledger file present; manifest written by `run_checklist.py`) — the wording misleads a reviewer into thinking the step is a placeholder for unbuilt work.
- Evidence: `acceptance.py` module docstring step 6 (live file, `~/workspace/goals/daily-oracle-report-pipeline/files/acceptance.py`); `builds/holistic/A3/evidence_acceptance_live_2026-12-01.log` step 6 ("delivery ledger (import item 1): present").
- Status: open
- Fix: Staged patch A3-0 (docstring only) — step 6 stays advisory/SKIP by design; promoting it to blocking is a coordinator decision, not taken here.
- Verifier: Unfiled at ratification (1 Dec 2026). Owner: A3 builder.

### F-171 — min_venue_n: 5 binds (contract), not 1 (ingestion report)

- Date: 2026-12-01
- Severity: LOW
- Source: B1 build (plan item B1); `builds/holistic/B1/findings_register_entry.md` (B1-F1)
- Claim: The design notes two values. `oracle_current_engine.md:72` (contract gates for the story path) sets min_venue_n = 5 (with min_played = 5, corner_cap = 0.9). `oracle_methodology_ingestion_features.md` lines 431 and 801 say 1.
- Evidence: `oracle_current_engine.md:72` (contract gates for the story path, min_venue_n = 5); `oracle_methodology_ingestion_features.md:431,801` (= 1); `builds/holistic/B1/findings_register_entry.md` (B1-F1).
- Status: open
- Fix: Decision: 5 binds. In GOAT AI it is a flag threshold (thin-data path), never a filter — a fixture with venue_n < 5 gets thin_data / Data < 40 treatment, not exclusion. File against the ingestion report; the design doc's open decision is closed as 5. Confirms E10's F-071 verdict. Follow-up (B1 build): at implementation time, read `slips.stats.min_venue_n` from the contract AND check what the live story-engine code enforces.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: B1 builder (implementation-time check).

### F-172 — M2 grid constants unavailable; M0 is the default

- Date: 2026-12-01
- Severity: LOW
- Source: B1 build (plan item B1); `builds/holistic/B1/findings_register_entry.md` (B1-F2)
- Claim: The design specifies an "M2-calibrated 11x11 Dixon-Coles-type grid", but the fitted M2 constants (ORACLE's `.tmp/cs_model.json`) are not available in the methodology reports, so there is nothing to port.
- Evidence: `builds/holistic/B1/findings_register_entry.md` (B1-F2); design doc (M2-calibrated grid specified, constants absent from the methodology reports).
- Status: open
- Fix: Decision: grid is M0 (rho = −0.13) by default; M2 activates only if fitted constants are supplied via the `m2` parameter. A8's fit supplies the constants; B1 does not invent them.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: A8 builder (M2 fit at the 30-day gate).

### F-173 — De-vig divergence (pricing report §5 #11)

- Date: 2026-12-01
- Severity: MEDIUM
- Source: B1 build (plan item B1); `builds/holistic/B1/findings_register_entry.md` (B1-F3)
- Claim: Contract says Shin everywhere; directive code says Shin only for 1X2 + power otherwise; live HFPTS uses proportional for two-way.
- Evidence: `builds/holistic/B1/findings_register_entry.md` (B1-F3); pricing report §5 #11; contract / directive code / live HFPTS (`model_core.py`).
- Status: open
- Fix: Decision: none of the three is treated as ground truth. The legacy mapping (proportional two-way / Shin three-way / power many-way) is retained as `legacy_devig_market`, and OO-EPC is the new default per the P3 approval + coordinator ruling (see F-088). Per-family validation decides the mapping per family on scored data.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: B1/E5 builder (per-family validation on scored data).

### F-174 — E5 hook shape superseded by inventory-level ladder wiring

- Date: 2026-12-01
- Severity: LOW
- Source: B1 build (plan item B1); `builds/holistic/B1/findings_register_entry.md` (B1-F4)
- Claim: The design's `devig_hook(odds, market_kind)` cannot express ladder pricing (it needs the whole rung group, not one odds list).
- Evidence: `builds/holistic/B1/findings_register_entry.md` (B1-F4); `builds/holistic/B1/ladder_interface.md` (inventory-level interface); `builds/holistic/B1/story_selector.py` (`price_ladders_for_event`).
- Status: fixed
- Fix: Decision: ladders are wired at inventory level (`price_ladders_for_event` consuming E5's `detect_ladder_groups` + `devig_ladder_market`, per `ladder_interface.md`). The old hook is deprecated (returns None). `ladder_interface.md` exists in B1/ (copied from E5/) — the earlier "missing" note is superseded.
- Verifier: `builds/holistic/B1/tests/test_story_selector.py` (69/69 OK, incl. Holstein Kiel corners ladder tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-175 — "Against" rates approximated by league mean

- Date: 2026-12-01
- Severity: LOW
- Source: B1 build (plan item B1); `builds/holistic/B1/findings_register_entry.md` (B1-F5)
- Claim: Where enrichment lacks a team's "against" rates (goals/corners conceded splits), B1 approximates them from the league mean with the thin-data flag, never inventing team-specific rates. (Also filed here 2 Dec 2026, integration review: story_selector.py's TEAM_GOALS devig invents the Under counterpart as `[o, o*1.5]` — a synthetic pair, not a measured rate; flagged in a code comment at the call site, to be replaced with a measured Under price when the book offers one.)
- Evidence: `builds/holistic/B1/findings_register_entry.md` (B1-F5); `builds/holistic/B1/story_selector.py` (league-mean approximation + thin-data flag).
- Status: open
- Fix: Enrichment to supply true against-rates per team (D-series item); until then the approximation + flag stands.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D-series builder (enrichment against-rates).

### F-176 — "42 leagues" is wrong — the file contains 38 divisions

- Date: 2026-12-01
- Severity: LOW
- Source: D3 build (plan item D3); `builds/holistic/D3/trial_report.md` §9 (F-NEW-1)
- Claim: "42 leagues" is wrong — the file contains 38 divisions. Correct the plan §D3 and design doc §3 to 38.
- Evidence: `builds/holistic/D3/trial_report.md` §9 (F-NEW-1); staged lake: 38 divisions verified (unique division list from lake files across 27 season dirs: ARG, AUT, B1, BRA, CHN, D1, D2, DEN, E0–E3, EC, F1, F2, FIN, G1, I1, I2, IRL, JAP, MEX, N1, NOR, P1, POL, ROM, RUS, SC0–SC3, SP1, SP2, SUI, SWE, T1, USA).
- Status: open
- Fix: Correct plan §D3 and design doc §3 to 38 divisions.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (plan wording).

### F-177 — "~1 GB" is wrong — the dataset is 56.9 MB total

- Date: 2026-12-01
- Severity: LOW
- Source: D3 build (plan item D3); `builds/holistic/D3/trial_report.md` §9 (F-NEW-2)
- Claim: "~1 GB" is wrong — the dataset is 56.9 MB total. Correct the plan/design sizing; no disk concern.
- Evidence: `builds/holistic/D3/trial_report.md` §9 (F-NEW-2); `Matches.csv` 45,600,576 bytes + `EloRatings.csv` 11,302,269 bytes (sha256 verified in `builds/holistic/D3/trial_report.md`).
- Status: open
- Fix: Correct the plan/design sizing to 56.9 MB; no disk concern.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator (plan wording).

### F-178 — adamgbor's "Odd*" columns are NOT Bet365 odds — they are football-data average odds

- Date: 2026-12-01
- Severity: MEDIUM
- Source: D3 build (plan item D3); `builds/holistic/D3/trial_report.md` §9 (F-NEW-3)
- Claim: adamgbor's "Odd*" columns are NOT Bet365 odds — they are football-data average odds (proven 100% exact on settled seasons). Do not cite the dataset's Bet365 description.
- Evidence: `builds/holistic/D3/trial_report.md` §9 (F-NEW-3); Odd* == football-data Avg* at 100.00% on settled seasons (n=28,249); == Bet365 at 5–16%; == any closing column at 1–8%. Max* == fd Max* at 100% every season.
- Status: open
- Fix: Do not cite the dataset's Bet365 description. PRICE-BASED USE FORBIDDEN: Odd* == football-data Avg* — the dataset's own "Bet365 outcome probabilities" description is wrong. All closing columns (`*C`) are EMPTY in the lake by design, so a price replay yields zero legs instead of wrong legs (`PROVENANCE.json`: `price_use_allowed: false`, `closing_columns_populated: []`).
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D3 builder.

### F-179 — Unsettled-season average odds are unreliable (~8.5% match) — re-run the season-aware trial before any refresh

- Date: 2026-12-01
- Severity: MEDIUM
- Source: D3 build (plan item D3); `builds/holistic/D3/trial_report.md` §9 (F-NEW-4)
- Claim: Unsettled-season average odds are unreliable (~8.5% match) — any future refresh must re-run the season-aware trial before ingesting, and ingest must keep emptying unsettled Avg*.
- Evidence: `builds/holistic/D3/trial_report.md` §9 (F-NEW-4); Odd* matches fd Avg at only ~8.5% on 2025/26–2026/27; first trial run returned FAIL until the season-aware rule (settled = season ended ≥90 days before max date) isolated the cause. Ingest rule verified in code (`ingest.py:184-207` `map_row`: `if fd_col.startswith("Avg") and not settled: continue`); staged lake: 612 unsettled-season rows with Avg* emptied.
- Status: open
- Fix: Any future refresh must re-run the season-aware trial before ingesting, and ingest must keep emptying unsettled Avg*. The trial is the gate, not a one-off. Landing note (D3 ingest HF-mirror refusal patch): `ingest.py` as staged does NOT refuse HF-mirror files — it accepts whichever recorded checksum matches (`kaggle-original` OR `hf-mirror`); the HF mirror (230,557 rows) is an older snapshot and must NOT be used for ingest. Required landing patch (after the provenance loop, ~line 275): refuse unless `provenance_label == "kaggle-original"`, and record `source_provenance` in the written `PROVENANCE.json`.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D3 builder (trial gate on every refresh).

### F-180 — adamgbor licence unverified — verify on the Kaggle page before shipped calibration use

- Date: 2026-12-01
- Severity: MEDIUM
- Source: D3 build (plan item D3); `builds/holistic/D3/trial_report.md` §9 (F-NEW-5); Peter ruling 4, `builds/holistic/INTEGRATION_RULINGS.md`
- Claim: adamgbor licence unverified — verify on the Kaggle page before shipped calibration use. Kaggle page unreadable 1 Dec 2026 (browser-service failures, not retried). Corpus is research/training-only until verified; must not feed shipped calibration.
- Evidence: `builds/holistic/D3/trial_report.md` §9 (F-NEW-5); `builds/holistic/D3/lake/PROVENANCE.json` (trial scope limits, licence line).
- Status: open
- Fix: Owner decision recorded — Peter ruling 4 (1 Dec 2026): "D1 + D3 licences — PROCEED. Use and implement as planned. Peter lifts the research-only restriction; record his call as the licence decision (archangel licence still formally unclear, adamgbor unverified — proceed per owner instruction, note it)." Recorded in the landed `lake/PROVENANCE.json` (`licence_decision` field, ruling 4 verbatim; the `trial_scope_limits` licence line amended to state the ruling-4 decision), the landed README licence line, `databases/SOURCES.md`, and here. Do NOT edit the historical `trial_report_kaggle.json` verdict — it is the record of the trial as run. The licence itself remains unverified; no licence text may be invented.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter / coordinator (licence decision).

### F-181 — Corners/cards-history benefit applies only to the 21 football-data divisions, not the 17 extra leagues

- Date: 2026-12-01
- Severity: LOW
- Source: D3 build (plan item D3); `builds/holistic/D3/trial_report.md` §9 (F-NEW-6)
- Claim: The corners/cards-history benefit applies only to the 21 football-data divisions (and only ~51% there), not to the 17 extra leagues (0% stats). The D3 benefit statement should say so.
- Evidence: `builds/holistic/D3/trial_report.md` §9 (F-NEW-6); schema: stats ~51% overall; 0% corners/shots/fouls/cards/HT in all 17 extra divisions.
- Status: open
- Fix: The D3 benefit statement should say the corners/cards-history benefit applies only to the 21 football-data divisions (and only ~51% there), not to the 17 extra leagues.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: D3 builder (benefit statement).

### F-182 — SR 26-2 supersedes SR 11-7 as the model-risk standard cited by the verifier

- Date: 2026-12-01
- Severity: LOW
- Source: C1 build (plan item C1); `builds/holistic/C1/research_note.md` §1 (findings entry (a))
- Claim: SR 11-7 defines independent validation as three parts: conceptual soundness, ongoing monitoring, and outcomes analysis — with "effective challenge" by reviewers independent of the model's developers. The design doc cited SR 11-7; research showed it was superseded on 17 April 2026 by SR 26-2. The verifier cites SR 26-2 as the current standard and SR 11-7 as the design's reference; the principles are unchanged, so no threshold moved.
- Evidence: Board of Governors of the Federal Reserve System & OCC, "Supervisory Guidance on Model Risk Management" (SR 11-7), 4 April 2011, https://www.federalreserve.gov/boarddocs/srletters/2011/sr1107.pdf; SR 26-2 (17 April 2026), https://dualitytech.com/blog/model-risk-management-for-ai/ ; `builds/holistic/C1/research_note.md` §1.
- Status: open
- Fix: The three-part structure maps directly onto C1: P2 re-derivation is the conceptual-soundness check (an independent derivation path, zero shared imports with the analysis), the 06:30 swap scoring is ongoing monitoring, and the calibration/scoring of swapped vs kept legs is outcomes analysis. Record (citation update, not a defect). Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + `builds/holistic/C1/research_note.md` §1; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-183 — Pitcan 0.000 pool weight supports p_mm as check-not-veto

- Date: 2026-12-01
- Severity: LOW
- Source: C1 build (plan item C1); `builds/holistic/C1/research_note.md` §3 (findings entry (b))
- Claim: A tuned Dixon–Coles model on 7,220 Serie A matches earned log-opinion-pool weight 0.000 against the margin-free close despite 53.4% accuracy (RPS 0.1972 vs market 0.1905; paired difference +0.0067, 95% CI [0.0046, 0.0088]). A shots-on-target variant earned 0.35 against the goals model but still 0.000 against the market. The model was better calibrated (slope 0.995 vs market 1.103) but less sharp. The Pitcan result reinforces OD8: p_mm is a check, not a veto — a model can be right on average and still add nothing the market does not already price.
- Evidence: Pitcan, "Tuned Dixon–Coles vs the market" (2026), https://arxiv.org/abs/2608.11505; `builds/holistic/C1/research_note.md` §3.
- Status: open
- Fix: P1 is implemented as approved (Peter, 1 Dec 2026 ~19:50 WAT) — `goat_verifier_poolweight.py` fits the log-pool weight of the model/feature evidence against the de-vigged fair price, and the swap engine (`goat_verifier_swap.py`, `_apply_pool_gate`) requires w > 0 for any swap whose evidence rests on a model/feature. Accuracy alone never justifies a swap: the test suite contains a construction where the model is 100% accurate and the market 80% accurate, yet the pool weight is exactly 0 and the swap is refused. Record (supports check-not-veto). Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + `builds/holistic/C1/research_note.md` §3; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-184 — P8 (Kaunitz consensus-outlier screen) as a potential future C1 swap trigger — needs approval; NOT built

- Date: 2026-12-01
- Severity: LOW
- Source: C1 build (plan item C1); `builds/holistic/C1/research_note.md` §5 (findings entry (c))
- Claim: P8 — Kaunitz consensus-outlier screen (bet only when one book's price stands far above the cross-bookmaker consensus) — is a potential future C1 swap trigger. It was NOT among the five approved proposals (P1–P5 approved 1 Dec 2026 ~19:50 WAT; P8 remains unapproved). NOT approved, NOT built.
- Evidence: Kaunitz et al. 2017, arXiv:1710.02824; proposals doc §(c) P8 + approval record; `builds/holistic/C1/research_note.md` §5.
- Status: open
- Fix: None — nothing built. If approved later, it lands in C1, not A8. Recorded as a future candidate needing Peter's approval. Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + `builds/holistic/C1/research_note.md` §5; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter (approval decision).

### F-185 — D4 delta-method assumption

- Date: 2026-12-01
- Severity: MEDIUM
- Source: C1 build (plan item C1); `builds/holistic/C1/goat_verifier_rederive.py:703` (`rederived_combined_score` docstring)
- Claim: The re-derived combined score is the recorded score plus 0.30 × (re-derived edge − recorded edge) + 0.30 × (re-derived probability − recorded probability, in points). This is a first-order (slope-1) approximation: the analysis's component maps are not published inputs, so only the DELTA is re-derived, never the absolute mapping.
- Evidence: `builds/holistic/C1/goat_verifier_rederive.py:703` (`rederived_combined_score` docstring — D4 delta method, shared by the D4 check and by swap-candidate scoring, so the two can never diverge).
- Status: open
- Fix: Record the assumption (first-order delta approximation; absolute mapping never re-derived). Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + the `goat_verifier_rederive.py` docstring; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-186 — S4/S5 pool-gate exemption for review (safety repairs, not model-evidence swaps)

- Date: 2026-12-01
- Severity: LOW
- Source: C1 build (plan item C1); `builds/holistic/C1/research_note.md` §3 (findings entry (e))
- Claim: The pool-weight gate is three-state (pass / blocked / unknown); S4/S5 are exempt (safety repairs, not model-evidence swaps) — recorded as a scoping decision for review.
- Evidence: `builds/holistic/C1/research_note.md` §3 (P1 implementation: `_apply_pool_gate` requires w > 0 for swaps whose evidence rests on a model/feature; S4/S5 exempt); `builds/holistic/C1/goat_verifier_swap.py` (`_apply_pool_gate`).
- Status: open
- Fix: Record the scoping decision for review — S4/S5 (safety repairs) are exempt from the pool-weight gate; the exemption is a design decision, not an oversight. Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + `builds/holistic/C1/research_note.md` §3; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: coordinator / reviewer (scoping decision).

### F-187 — Pool-weight bootstrap cost ~35 s per fit

- Date: 2026-12-01
- Severity: LOW
- Source: C1 build (plan item C1); `builds/holistic/C1/goat_verifier_poolweight.py` (module docstring)
- Claim: The pool-weight bootstrap costs ~35 s per fit (1,000-resample seeded bootstrap, refitting w per resample). The naive version recomputed logs on every evaluation and took ~40 s for a 200-resample fit; the landed module precomputes log-probabilities once.
- Evidence: `builds/holistic/C1/goat_verifier_poolweight.py:62` (module docstring: naive version ~40 s for a 200-resample fit); `DEFAULT_RESAMPLES = 1000`, `DEFAULT_SEED = 7`.
- Status: open
- Fix: Record (performance note, not a defect). Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + the `goat_verifier_poolweight.py` docstring; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-188 — D1 one-sided 1X2 comparison

- Date: 2026-12-01
- Severity: MEDIUM
- Source: C1 build (plan item C1); `builds/holistic/C1/goat_verifier_rederive.py:870` (D1 check)
- Claim: The 1X2 comparison in the D1 halves check is ONE-SIDED (consistent with R13): the lower-bound formula systematically understates match-win for strong teams (e.g. lambdas 2.5/0.7 give a lower bound of 0.49 against a true 0.72), because a team can win the match while losing one half by fewer goals than it won the other. Only the Bradford direction — halves data claiming MORE than the market — is a disagreement; a lower bound below the 1X2 is the formula being loose, not the data being wrong.
- Evidence: `builds/holistic/C1/goat_verifier_rederive.py:870` (comment: "The 1X2 comparison is ONE-SIDED (findings entry, consistent with R13)").
- Status: open
- Fix: Record the one-sided design decision (consistent with R13). Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + the `goat_verifier_rederive.py` comment; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-189 — D4 family scoping

- Date: 2026-12-01
- Severity: MEDIUM
- Source: C1 build (plan item C1); `builds/holistic/C1/goat_verifier_rederive.py:712` (`rederived_combined_score` docstring)
- Claim: Family scoping (design clarification): for 1X2 legs the re-derived probability IS the market-implied probability, so the probability delta would re-flag the D5 gap at a tighter tolerance — every genuine value pick would become a D4 mismatch. The probability question for 1X2 legs is D5's job (8 pp tolerance, web-fact escape), so prob_delta is 0 there. For DNB/DC the edge delta carries the check (D2/D3's domain); for statistical families (halves/totals/corners/AH/BTTS) both deltas apply.
- Evidence: `builds/holistic/C1/goat_verifier_rederive.py:712` (docstring: "Family scoping (design clarification, filed as a findings entry)").
- Status: open
- Fix: Record the family-scoping design clarification. Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + the `goat_verifier_rederive.py` docstring; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-190 — DNB conditioned win-probability vs per-stake EV

- Date: 2026-12-01
- Severity: MEDIUM
- Source: C1 build (plan item C1); `builds/holistic/C1/goat_verifier_rederive.py:469-474` (DNB win probability)
- Claim: The D2/D3 re-derivation computes the DNB win probability CONDITIONED on no draw (the win probability conditioned on no draw, not the raw win probability), from the live 1X2 margin-removed prices — and the EV edge is then computed per stake on that conditioned probability. The conditioned probability and the per-stake EV are different quantities; the check compares the recorded edge against the conditioned-probability EV, not against a raw-probability EV.
- Evidence: `builds/holistic/C1/goat_verifier_rederive.py:469-474` ("the win probability CONDITIONED on no draw, not the raw win probability"; "live 1X2 margin-removed, conditioned on no draw (DNB win prob)"); `goat_verifier_rederive.py:890` (D2/D3: DNB/DC from the live 1X2).
- Status: open
- Fix: Record the distinction (conditioned win-probability vs per-stake EV) so a future reader does not "fix" the D2/D3 check by substituting the raw win probability. Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + the `goat_verifier_rederive.py` code comments; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: C1 builder.

### F-191 — Score-route swaps can land below 1.25 — floor question for the review gate

- Date: 2026-12-01
- Severity: MEDIUM
- Source: C1 build (plan item C1); `builds/holistic/C1/goat_verifier_swap.py:258-265`; `builds/holistic/C1/integration_note.md` §"Smoke-run findings" item 4
- Claim: The 1.25 floor attaches ONLY to the p_mm route (`swap_min_pmm_odds: 1.25` in `verifier_params.json`). The score route (`score_gain >= 2.0`) has no odds floor at any value — no floor below 1.25 exists on score-route swaps anywhere in the staged code. The smoke run confirms it: score-route swap targets at 1.05/1.12/1.13/1.14/1.15. This matches design §6.2(6) — it is not a deviation.
- Evidence: `builds/holistic/C1/goat_verifier_swap.py:258-265` (the only place the floor is applied); `builds/holistic/C1/verifier_params.json` (`swap_min_pmm_odds: 1.25`, `swap_min_score_gain: 2.0`, `swap_min_pmm_gain: 0.04`); `builds/holistic/C1/integration_note.md` (smoke-run findings item 4: score-route targets at 1.05/1.12/1.13/1.14/1.15).
- Status: open
- Fix: PENDING Peter's approval; recommendation is a 1.25 floor on BOTH swap routes. Do NOT implement until he approves (brief ruling 6). Note: C1 had no standalone draft entry file — this entry is composed from the coordinator log one-liner + the G5 landing plan §3c + the `goat_verifier_swap.py` code; coordinator to verify wording at filing.
- Verifier: Unfiled at drafting (1 Dec 2026). Owner: Peter (approval decision); C1 builder (implementation if approved).

### F-192 — slip-pending verdict had no structured rule code

- Date: 2026-12-01
- Severity: HIGH
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-A5-01)
- Claim: A 1X2 pick whose price had been pushed out of bounds (Bookie odds moved) produced a verdict but no structured code, so downstream rule checks could not classify it. The staged build's check-queue (`builds/holistic/A5/check_queue.py`, 6 rules) flagged it as `slip-pending`.
- Evidence: `builds/holistic/A5/check_queue.py` (6 rules, `slip-pending` flagged); `builds/holistic/A5/findings_register_entries.md` (F-A5-01).
- Status: fixed
- Fix: Fixed by patch 01 (A5 staging): add `rule_code: slip-pending` to verdicts where the price was pushed out of bounds by Bookie odds movement. Closed-with-patch at landing (per the renumbering map, A5 F-A5-01–06 are closed-with-patch entries).
- Verifier: `builds/holistic/A5/tests/test_a5_patch_01.py` (staged A5 tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-193 — stamped odds_open not recorded per pick

- Date: 2026-12-01
- Severity: MEDIUM
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-A5-02)
- Claim: The staged build's check-queue flagged that a stamped `odds_open` was not recorded per pick — the open price each pick was stamped at was not in the verdicts file.
- Evidence: `builds/holistic/A5/check_queue.py`; `builds/holistic/A5/findings_register_entries.md` (F-A5-02).
- Status: fixed
- Fix: Fixed by patch 02 (A5 staging): record a stamped `odds_open` per pick in the verdicts file. Closed-with-patch at landing (per the renumbering map, A5 F-A5-01–06 are closed-with-patch entries).
- Verifier: `builds/holistic/A5/tests/test_a5_patch_02.py` (staged A5 tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-194 — docstring errors in learning.py and scoring.py

- Date: 2026-12-01
- Severity: LOW
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-A5-03)
- Claim: The staged build's check-queue flagged docstring errors in `learning.py` and `scoring.py` — the docstrings contradicted the code's actual behaviour (notably the de-vigged-fair claim in `learning.py`, see F-145).
- Evidence: `learning.py` / `scoring.py` docstrings (live files); `builds/holistic/A5/findings_register_entries.md` (F-A5-03).
- Status: fixed
- Fix: Fixed by patch 03 (A5 staging): docstrings corrected to match actual behaviour (`fair` = raw implied, `fair_is_raw_implied` always True). Closed-with-patch at landing (per the renumbering map, A5 F-A5-01–06 are closed-with-patch entries).
- Verifier: `builds/holistic/A5/tests/test_a5_patch_03.py` (staged A5 tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-195 — Brier-skill None for single-row families

- Date: 2026-12-01
- Severity: LOW
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-A5-04)
- Claim: The staged build's check-queue flagged that Brier skill is None for single-row families — a family with a single scored row has no Brier-skill value, so the learning summary carries a gap for that family.
- Evidence: `builds/holistic/A5/check_queue.py`; `learning.py` (Brier-skill computation); `builds/holistic/A5/findings_register_entries.md` (F-A5-04).
- Status: fixed
- Fix: Fixed by patch 04 (A5 staging): single-row families now carry an explicit Brier-skill treatment (no silent None gap in the learning summary). Closed-with-patch at landing (per the renumbering map, A5 F-A5-01–06 are closed-with-patch entries).
- Verifier: `builds/holistic/A5/tests/test_a5_patch_04.py` (staged A5 tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-196 — P5 triptych (Brier + log loss + reliability) not wired into the learning summary

- Date: 2026-12-01
- Severity: LOW
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-A5-05)
- Claim: The staged build's check-queue flagged that the P5 triptych (Brier score + log loss + reliability table) was not wired into the learning summary — the dual-score gate (see F-155) needs both scores reported, and the summary carried neither.
- Evidence: `builds/holistic/A5/check_queue.py`; `learning.py` (learning summary); `builds/holistic/A5/findings_register_entries.md` (F-A5-05).
- Status: fixed
- Fix: Fixed by patch 05 (A5 staging): P5 triptych wired into the learning summary (Brier + log loss + reliability table). Closed-with-patch at landing (per the renumbering map, A5 F-A5-01–06 are closed-with-patch entries).
- Verifier: `builds/holistic/A5/tests/test_a5_patch_05.py` (staged A5 tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

### F-197 — P3 OO-EPC hook wired unconditionally; should be opt-in only

- Date: 2026-12-01
- Severity: LOW
- Source: A5 build (plan item A5); `builds/holistic/A5/findings_register_entries.md` (F-A5-06)
- Claim: The staged build's check-queue flagged that the P3 OO-EPC hook was wired unconditionally — the OO-EPC (odds-only expected-probability-curve) hook should be opt-in only, so it does not change the default scoring path unless explicitly enabled.
- Evidence: `builds/holistic/A5/check_queue.py`; `scoring.py` / `grading.py` (OO-EPC hook wiring); `builds/holistic/A5/findings_register_entries.md` (F-A5-06).
- Status: fixed
- Fix: Fixed by patch 06 (A5 staging): P3 OO-EPC hook made opt-in only. Closed-with-patch at landing (per the renumbering map, A5 F-A5-01–06 are closed-with-patch entries).
- Verifier: `builds/holistic/A5/tests/test_a5_patch_06.py` (staged A5 tests). Status moves fixed → verified only after the coordinator's independent re-check on the landed file.

---

### F-198 — Booking drops legs on Bookie bizCode 19411 (rate limit): PACE 0.15s + no bind retry

- Date: 2026-12-04
- Severity: HIGH
- Source: 4 Dec 2026 morning board + proper re-book (Peter's order 4 Dec ~11:52 WAT)
- Claim: The booker bound E2 event fetches at PACE = 0.15s with no retry on a 19411 body, so Bookie's rate limit (fires after ~30-40 rapid requests) dropped legs wholesale at the BIND stage. The morning run lost 117 of 163 intended legs to `fetch_failed:bizCode_19411` (45 booked); the morning re-book lost a further 52 the same way. The limit is transient (a 3/3 E2 probe at ~11:53 WAT returned bizCode 10000) and flares under rapid pace — the midday scrape's unpaced ~60/min pace failed 192/254 the same way, and its retry passes kept 19411 hot through the re-book.
- Evidence:
  - `~/workspace/daily-runs/2026-12-04/book_main_slips.py:82` — `PACE = 0.15` (pre-fix operative copy, md5 eb2680736944cb2d9f8ebdbbbd5aa714).
  - `~/workspace/daily-runs/2026-12-04/book_main_slips.py:524-531` (pre-fix) — `bind_live` fetched once via `get_json` and returned `fetch_failed:bizCode_19411` immediately; no retry, no backoff.
  - `~/workspace/daily-runs/2026-12-04/booking_2026-12-04.json` — morning short codes (45/163) with 116 unmatched legs, all `fetch_failed:bizCode_19411`.
  - Re-book attempt 2 log `~/workspace/scratch/daily-2026-12-04-rebook/rebook_live_run3.log` — 16 x 19411 flares, all recovered via 120s escalating backoff max 5x; final bound 143 legs, lost_to_19411 = 0.
  - Midday scrape `~/workspace/daily-runs/2026-12-04/midday/odds/midday_odds.json` — S4 62/254 ok, 192 failures, mostly transient 19411 from its own rapid pace.
  - 19411 probe 12:06:57 WAT: 3/3 bizCode 10000 (sr:match:72284216, 75881484, 75174756).
- Status: fixed
- Fix: Landed in the LIVE booker `~/workspace/goals/daily-oracle-report-pipeline/files/book_main_slips.py` (md5 0020c0161202ff68207e18c5491e61be), rescued as the canonical copy — it did not exist in the live files dir before (GitHub migration §3 rescue gap; the operative copy lived only in run folders). Changes, all in that file: `PACE` 0.15 → 2.0 (`BIND_19411_MAX_RETRIES = 5`, `BIND_19411_BASE_BACKOFF_S = 120`); `bind_live` now retries a 19411 body — evict the cached 19411 body, back off 120s escalating (120/240/360/480/600), re-fetch, max 5 retries; any other non-10000 bizCode returns immediately (no retry). The E3 retry rule is UNCHANGED (curl 6/7 only, max 3; ambiguity never retried) — verified by test. The 4 Dec run-folder operative copy is left untouched as the record of what ran (md5 eb2680736944cb2d9f8ebdbbbd5aa714). STAGING RULE recorded in the file header: future runs sync the booker from the live files dir and re-pin RUN / JOURNAL / SLIPS_JSON_MD5 for the day; never copy it forward from a run folder.
- Verifier: `~/workspace/goals/daily-oracle-report-pipeline/files/tests/test_book_main_slips_pace.py` — 9 tests, all pass (PACE floor, 19411 retry-then-bind, 19411 exhaustion after 5 retries with backoffs [120,240,360,480,600], other-bizCode not retried, cache fast-path preserved, E3 rule unchanged). Existing book tests green: `test_book_scripts` + `test_booking_driver` + `test_ne12_specifier` — 63 tests, 0 failures. Live-copy `--dry-run --run-dir ~/workspace/daily-runs/2026-12-04` exits 0 ("dry-run OK: 9 morning slips match slips.json leg-for-leg; Overnight preserved; nothing written"). Diff live vs 4 Dec operative shows ONLY the F-198 patch (52 changed lines).
- Related facts recorded with this finding (same session, not the same fix):
  - Share-READ response shape: every share-READ outcome carries `odds=None` in this session's responses (systematic, not per-leg) — verification must use count + unavailability, with the product computed from bound selections, never from share-READ odds. The live booker has no share-READ verify step (its `create_code` returns the E3 product and `journal_code` runs immediately after E3 success, before any verification), so it is not exposed to this failure; the 12:10 WAT crash was in the staging re-book script only (`verify_code` read a product from share-READ odds and raised `TypeError: float(None)` after minting a Tier 1 code whose value was never logged or journaled — that code is live on Bookie under an UNKNOWN code and is unrecoverable; never deliverable).
  - Record-after-E3 rule: a minted code must be logged + journaled IMMEDIATELY after E3 returns, before verification — a crash after minting must never again lose a live code's value. The live booker already follows this (`journal_code` immediately after `create_code`); the staging re-book script was fixed the same way before attempt 2.
  - Midday-retry contention: the midday worker's unpaced retry passes (passes 2-4, 0/47 ok) kept 19411 hot through the re-book window; a retry that fails wholesale should stop and back off rather than hammer the endpoint. Out of scope for this fix; noted for the midday worker.
- Evidence doc: `~/workspace/daily-runs/2026-12-04/evidence/evidence_book_main_slips_pacing_2026-12-04.md`

---

### F-199 — verify_fixtures_file check 1 false positive on a 0-market event

- Date: 2026-12-04
- Severity: LOW
- Source: 4 Dec 2026 midday refresh — rebuilt all-fixtures file verification
- Claim: Check 1 (Fixture presence) in `verify_fixtures_file.py` fails on the 4 Dec board even though the built file is complete and correct. It counts blocks containing "Acquisition record unavailable" and requires them to equal the fixtures missing from events.json — but the builder emits the same phrase for a fixture that HAS an events.json record with 0 markets, so the count is 26 blocks vs 25 missing.
- Evidence:
  - `~/workspace/daily-runs/2026-12-04/verify_fixtures_file.py:152` — `no_record_blocks` counts every block containing "Acquisition record unavailable"; `:163` requires `sorted(no_record_blocks) == sorted(missing_ids)`.
  - `~/workspace/daily-runs/2026-12-04/build_fixtures_file.py:599` (`markets_html`) — emits "Acquisition record unavailable — no market inventory for this fixture." when `inv` is empty (event exists, 0 markets). The event-is-None paths at `:670`, `:680`, `:694` are the cases the verifier intends to count.
  - Fixture `sr:match:67912906` (FC Dila Gori v FC Spaeri), events.json record with `market_count: 0`, `markets: []` — a genuine 0-market S4, not a fetch failure.
  - Rebuilt file (264 fixtures incl. 10 late-added): `SUMMARY: 8/9 checks passed`, `FAILED: check 1 (Fixture presence)` — 25 missing vs 26 phrase blocks; checks 2–9 all PASS (markets 38597/38597, outcomes 162409/162409, determinism byte-identical).
  - Morning-only rebuild from the untouched morning inputs (254 fixtures) reproduces the identical failure (25 missing, 26 phrase blocks) — pre-existing, not caused by the late-added staging.
  - Extra-block identification via the verifier's own `section_blocks`: `['sr:match:67912906']`.
- Status: open
- Fix: Not applied in this run (gate scripts are live files; not patched mid-run). Suggested: the verifier should count only the event-is-None rendering (e.g. match the `<b>Acquisition record unavailable</b>` header at `build_fixtures_file.py:670`), or the builder should use a distinct phrase for the 0-market case. Candidate for the Sunday review / report-revamp follow-up.
- Evidence doc: `~/workspace/daily-runs/2026-12-04/evidence/evidence_fixtures_check1_zero_market_2026-12-04.md`
- Addendum 2026-12-05 (~14:00 WAT, midday refresh): recurred at scale. The rebuilt `all_fixtures_2026-12-05.html` (785 fixtures) verified 8/9 with check 1 the only failure: 657 "Acquisition record unavailable" blocks vs 32 fixtures missing from events.json. The 657 decomposes exactly as 625 zero-market events (the F-206 poisoned S4 fixtures, which HAVE event records with 0 markets) + 32 missing (30 phantom `sr:match:11111111*` + 2 kicked-off late-added). Checks 2–9 all pass (markets/outcomes exact 33154/130367; byte-deterministic with a fixed `--generated-at`). The file was delivered with the failure named, per the 4 Dec precedent. The verifier fix (count only the event-is-None rendering, or a distinct builder phrase for 0-market) is still owed to the Sunday review / fix loop.

### F-200 — early_acquire.py accepts an S4 rate-limit JSON as a successful fetch

- Date: 2026-12-04 (early pass for 5 Dec 2026)
- Severity: MEDIUM
- Source: 5 Dec early pass — S4 odds step
- Claim: `early_acquire.py` STEP 3 treats a Bookie rate-limit response (bizCode 19411, HTTP 200, parseable JSON) as a successful fetch, recording the fixture with 0 markets and no retry. 6 of 15 early fixtures were recorded with 0 markets this way; all 6 list 10–81 markets in the sweep and returned real markets on a later re-fetch.
- Evidence:
  - `~/workspace/daily-runs/2026-12-05/raw/early_odds_<id>.json` for sr:match:77474906, sr:match:111111114578208, sr:match:77321692, sr:match:111111114410352, sr:match:111111114387240, sr:match:111111114604190 — all `{"bizCode": 19411, "innerMsg": "Rate Limit Exceeded", ...}` with no `data.markets`.
  - `~/workspace/daily-runs/2026-12-05/early_acquire.log` — "odds 15/15", "S4 failures: 0" despite 6 empty inventories.
  - `~/workspace/daily-runs/2026-12-05/refetch_s4.py` + `refetch_s4.log` — all 6 re-fetched OK after a ~20 min cooldown (10/16/71/16/24/17 markets) and patched into early_events.json.
  - Code: `early_acquire.py` `curl_get` succeeds on HTTP 200 + parseable JSON; the S4 loop never inspects `bizCode` or `data.markets`.
  - Same failure class as F-198 (booker 19411 pacing), fixed in `book_main_slips.py` but not in the acquirer.
- Status: open
- Fix: Not applied mid-run (gate scripts are live files; not patched mid-run). Suggested: in `early_acquire.py` STEP 3 (and check the main `acquire.py` S4 fetch for the same flaw), treat a non-10000 bizCode — or empty `data.markets` where the listing advertises markets — as a fetch failure and retry with backoff, recording a distinct `rate_limited` reason. Workaround used this run: `refetch_s4.py`. Candidate for the Sunday review.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_s4_ratelimit_early_2026-12-05.md`

### F-201 — merge_early.py rebuild crashes on a NO_BET verdict (bookAs None)

- Date: 2026-12-04 (early pass for 5 Dec 2026)
- Severity: LOW
- Source: 5 Dec early pass — post-verifier slip rebuild
- Claim: `merge_early.py rebuild` crashes with `TypeError: 'NoneType' object is not subscriptable` on `v["bookAs"]["market_name"]` (line 193) and `v["bookAs"]["selection_desc"]` (line 201) when the board contains a NO_BET verdict, whose `bookAs` is None. The crash happens after `early_slips.json` and `early_slip_rebuild.json` are written, so the rebuilt slip was on disk; the re-run after the patch completed cleanly (4 eligible, 6 ineligible).
- Evidence:
  - `~/workspace/daily-runs/2026-12-05/merge_early.py` (pre-patch lines 188–201) — report dicts and the ineligible print loop index `v["bookAs"]` unguarded; the Palmeiras NO_BET (`sr:match:77260348`, data_void) has `bookAs: null`.
  - `~/workspace/daily-runs/2026-12-05/early_rebuild.log` — first run traceback; second run after the patch: "rebuild: 4 eligible, 6 ineligible" + "Overnight (supported only): 4 legs, combined odds 2.96".
  - Why it never fired before: the 4 Dec early board had 6 selections and 0 no-bets.
- Status: open
- Fix: Applied in this run's folder only (run-folder script, not a live gate file): both report dicts and the print loop now use `(v.get("bookAs") or {}).get("market_name") or v.get("market")` (same for `selection_desc`/`outcome`). Port the guard to the run-folder template / next early-pass copy.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_early_checklist_fails_2026-12-05.md` (F-201 section)

### F-202 — run_checklist.py book-verify false FAIL on the early Overnight slip

- Date: 2026-12-04 (early pass for 5 Dec 2026)
- Severity: MEDIUM
- Source: 5 Dec early pass — final checklist
- Claim: `run_checklist.py` book-verify FAILs with "Overnight: booked slip has no codes.json entry" even though the booking, the codes file and the journal all agree on code JGH1NP. The checker builds `code_by_cat` keyed by canonical slip name (`slip_canonical("Overnight")` → `"overnight"`) but looks the entry up with the raw booking key (`"Overnight"`), which misses. The checker's comment assumes booking keys are normalized; the main run's booking file is, but the early booker keys its slips by display name.
- Evidence:
  - `~/workspace/goals/daily-oracle-report-pipeline/files/run_checklist.py` — `SLIP_DISPLAY_TO_NORMALIZED["Overnight"] = "overnight"`; `code_by_cat` built at the `slip_canonical(c.get("category"))` loop; booking loop `c = code_by_cat.get(name)` with raw `name` from `booking["slips"]`.
  - `~/workspace/daily-runs/2026-12-05/early_booking.json` (slips keys `['Overnight']`, code JGH1NP, totalOdds 2.98, booked 4), `early_codes.json` (`[{"category": "Overnight", "code": "JGH1NP", ...}]`), `early_booking_journal.json` (code JGH1NP) — all agreeing; all four legs carry bound market/specifier/outcome ids; recomputed product 2.98 matches.
  - Why it never fired before: the 4 Dec early checklist ran in recovery mode with book-verify N/A (validator exit None, 20 N/A) — this is the first early pass to run the full --final checklist with booking + codes + verifier wired.
  - Same failure class as NE23 (2 Dec 2026 regen slip-merge/book-verify keying mismatch), the other direction.
- Status: open
- Fix: Not applied mid-run (live gate file). Suggested: canonicalize the booking key at the lookup — `c = code_by_cat.get(slip_canonical(name))` and `if slip_canonical(name) not in code_by_cat` — or key `code_by_cat` by the raw category as well. Candidate for the Sunday review / gate fix round.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_early_checklist_fails_2026-12-05.md` (F-202 section)

### F-203 — story validator V-T1: story data score vs driver thin_data mismatch

- Date: 2026-12-04 (early pass for 5 Dec 2026)
- Severity: LOW
- Source: 5 Dec early pass — final checklist, st-story-rules (non-blocking, advisory)
- Claim: The story validator's V-T1 rule fires on JEF, Universitario and Guarani — "Data 35 < 40 but thin_data is false". The story engine scores data coverage 35/100 for those fixtures while the driver set `thin_data=false` (its own data score 60, from gismo stats + 8–9 previews). The two engines score "data" on different scales/inputs, so V-T1 fires on a cross-engine mismatch, not a board defect. The Goal Verifier audited all three legs independently and kept them (Guarani KEEP_LABELLED only on the D10 preview-count label; JEF and Universitario KEEP + SUPPORTED, both on the slip).
- Evidence:
  - `~/workspace/daily-runs/2026-12-05/early_checklist_final.log` — st-story-rules FAIL text.
  - `~/workspace/goals/daily-oracle-report-pipeline/files/run_checklist.py:1237-1243` — the four story items are non-blocking ("shadow is advisory on the 2 Dec run").
  - `~/workspace/daily-runs/2026-12-05/early_verifier_result_2026-12-05.json` — JEF and Universitario KEEP/SUPPORTED; Guarani KEEP_LABELLED/NOT_SUPPORTED (D10 only).
- Status: open
- Fix: Not applied mid-run. Suggested: reconcile the two data scores (story engine should use the driver's data/thin flag, or V-T1 should compare like with like) — or document the scale difference. Advisory only; does not block delivery.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_early_checklist_fails_2026-12-05.md` (F-203 section)

### F-204 — acceptance.py FAILs on an early-pass folder (filename + suite-timeout)

- Date: 2026-12-04 (early pass for 5 Dec 2026)
- Severity: LOW
- Source: 5 Dec early pass — acceptance step
- Claim: `acceptance.py` FAILs on an early-pass folder by construction: presence, validator-real, mutant-red and checklist-final all key the main-run filenames (`verdicts.json`, `slips.json`, `events.json`, `booking.json`, `codes.json`, `report.html`), which the early pass does not produce (it uses `early_*` names; the plain `verdicts.json`/`slips.json` were removed after the promote sync). The suite step FAILs separately with exit 124 (timeout, no Ran line) — the standalone suite passed earlier in this run (2572 tests OK, 595.7s); the acceptance suite step ran concurrently with another chat's withheld-evening test suite on the 1.5-CPU box and was CPU-starved (~2:22 CPU over ~7 min wall), so the timeout is contention, not a test failure.
- Evidence:
  - `~/workspace/daily-runs/2026-12-05/early_acceptance.log` — full per-step output (presence lists each missing main-run file; suite exit 124; validator-real/mutant-red cite the missing `verdicts.json`; checklist-final temp-copy counts 2 FAIL / 5 PENDING).
  - `~/workspace/daily-runs/2026-12-05/early_regression.log` — standalone suite PASS, 2572 tests OK.
- Status: open
- Fix: Not applied mid-run. Suggested: teach `acceptance.py` an early mode (accept `--verdicts/--slips/--booking/--codes` paths, or an `--early` flag), and/or raise the suite-step timeout / serialize suite runs when another suite is in flight. Per the task body the acceptance verdict does not block delivery.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_early_checklist_fails_2026-12-05.md` (F-204 section)

### F-205 — acquire.py stalls indefinitely on one hung gismo request (no per-query overall timeout)

- Date: 2026-12-05 (~05:15–05:28 WAT)
- Severity: MEDIUM
- Source: 5 Dec 2026 daily run — acquisition Stage 2 (Sportradar gismo stats)
- Claim: `acquire.py` (PID 5048) stalled for 12+ minutes in Stage 2 with zero new raw files written while the process stayed alive on one open socket. The gismo fetch path (`fetch()` with `requests.Session().get(timeout=25)`, one retry on 429/503 only) has no per-fixture or per-query overall timeout, and `requests` timeout=25 is per-read — a trickling/hung response can hold the call indefinitely. A handled failure returns None and the loop continues, so the stall is a hung request, not a handled failure.
- Evidence:
  - Newest `raw/gismo/` file at the stall check: `stats_team_info_32485.json` 05:15:04 WAT; `find raw -newermt '-3 minutes'` = 0 files; `match_info_*.json` frozen at 181; `acquire_main.log` last write 05:11:48 WAT (`gismo 150/720`).
  - `/proc/5048/status` State `S`, wchan `poll_schedule_timeout.constprop.0`, one open socket (fd 3); CPU ~22 s in 62 min of life.
  - `~/workspace/daily-runs/2026-12-05/acquire.py:44-72` (`fetch`), `:286-299` (`gismo`), `:29` (`PACE = 0.15`).
- Status: open
- Fix: Restart applied mid-run (not a code change): SIGTERM to 5048, restarted detached `python3 acquire.py` (PID 21504) in the run folder; resumes from disk cache (`gismo()`/`curl_get_json` reuse valid cached raw files, `load_raw_json` returns None on corrupt JSON); verified past the stall point in ~1 min (match_info 181 -> 185, fresh files flowing). Suggested code fix: bound each gismo query with an overall timeout (curl -m with retries, as Stage 1 does) and consider a checklist item for acquire liveness. Candidate for the Sunday review / gate fix round.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_acquire_gismo_stall_2026-12-05.md`

### F-206 — Stage 1 caches bizCode 19411 error bodies as successful S4 responses (625/720 fixtures left with no markets)

- Date: 2026-12-05 (~07:36–07:48 WAT)
- Severity: HIGH
- Source: 5 Dec 2026 daily run — acquisition Stage 1 (Bookie event odds) + analysis batches 4/5/6
- Claim: `acquire.py` Stage 1 fires 720 `curl_get_json` calls to the Bookie event endpoint (`factsCenter/event?eventId=...&productId=3`) with no pacing between fixtures and no bizCode check. Bookie rate-limited after ~95 rapid requests; `curl_get_json` treats any HTTP 200 + valid JSON as success, so the 19411 error bodies were saved to `raw/odds/{mno}.json` as if good. Stage 1 then records `market_count: 0` + `error: no usable response (HTTP 200)` for those fixtures, and every restart reuses the poisoned cache (file exists + parses), so the failure is permanent until the cache is repaired. Batches 4/5/6 analysed fixtures with no markets: 49 selections / 305 no-bets across 354 fixtures (batch 4: 11 SEL / 107 `no_markets`; batch 5: 18 SEL / 100 `data_void`; batch 6: 20 SEL / 98 `data_void`), vs 4 Dec's 228 selections / 1 no-bet. No early-pass fixture is affected (0 of the 625 are early fixtures; JGH1NP safe).
- Evidence:
  - `~/workspace/daily-runs/2026-12-05/raw/odds/73555762.json` — literal `{"bizCode":19411,"innerMsg":"Rate Limit Exceeded","message":"Rate limit exceeded. Please try again later. Constantly refreshing will result in a longer timeout."}`; the matching good file `raw/odds/72221458.json` has `bizCode:10000` + `data` with 1266 markets.
  - Count over `raw/odds/` (720 files): 95 good (have `data`), 625 poisoned (no `data`), 0 unreadable.
  - `~/workspace/daily-runs/2026-12-05/events.json`: 625 fixtures `market_count==0`, all with the same error; all 720 `retrieved_at` stamps fall in one second (2026-12-05T05:38:52Z–53Z) — the restart's Stage 1 was reading cache, not fetching live.
  - `~/workspace/daily-runs/2026-12-05/acquire.py:76-103` (`curl_get_json`: returns any HTTP 200 + parseable JSON, no bizCode check; saves body to `out_path` before validating) and `:232-276` (Stage 1 loop: no pacing, `st = 200 if js is not None else None` so a 19411 body is labelled "HTTP 200").
- Status: open
- Fix: Data repair mid-run (not a code change): paced re-fetch of the 625 poisoned S4 responses with 19411 retry + escalating 120s backoff, overwriting a cache file only on a verified-good response (bizCode 10000 + `data` present), then re-run `acquire.py` to re-assemble `events.json` and re-run all 6 batches serialized. Suggested code fix for the fix round: `curl_get_json` must reject non-10000 bizCode bodies (never cache them) and Stage 1 needs pacing between S4 calls (2.0s, as the F-198 booker does); the validator should fail the board if a large share of fixtures have zero markets. Candidate for the Sunday review / gate fix round.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_s4_19411_cache_poisoning_2026-12-05.md`

### F-207 — analyse_batch2/3 crash on None measured_both_halves team (missing null guard; same latent bug in batches 1/4)

- Date: 2026-12-05 (~07:14–07:19 WAT; attempt-2 crashes)
- Severity: MEDIUM
- Source: 5 Dec 2026 daily run — analysis batches 2 and 3, attempt 2 (memory free, OOM ruled out)
- Claim: `build_cands` in the batch scripts subscripts `mbh["home_team"]["under_1_5_no_pct"]` / `mbh["away_team"]["under_1_5_no_pct"]` after only checking that `measured_both_halves` itself is truthy. For some fixtures the football-data attachment has `measured_both_halves` present but `home_team` (batch 2) or `away_team` (batch 3) set to `None`, so the subscript raises `TypeError: 'NoneType' object is not subscriptable` and the script dies with no output (atomic write at the end). Deterministic and data-dependent, not transient. Batch 2 crashed on sr:match:72478758 (Racing Santander v RC Deportivo, index 79/119, 79 processed first); batch 3 on sr:match:72513350 (Bayer Leverkusen v Borussia Mönchengladbach, index 109/118, 109 processed first). The identical unguarded expression exists in analyse_batch1.py:655-657 and analyse_batch4.py:668-670 — batch 4 survived only because none of its market-bearing fixtures hit a None team block; after the F-206 repair far more fixtures will carry markets, so the branch will be reached more often and batches 1/4 are at risk on re-run. `build_batch5.py:771-773` already uses the safe pattern (`(mbh.get("home_team") or {}).get(...)`); `analyze_batch6.py` has no such expression.
- Evidence:
  - Batch 2 attempt 2 stderr: `analyse_batch2.py line 1083 -> build_cands line 665: p_no = 0.5 * (mbh["home_team"]["under_1_5_no_pct"] + mbh["away_team"]["under_1_5_no_pct"]) — TypeError: 'NoneType' object is not subscriptable` (exit 1, 32.8s, 5.8 GB free).
  - Batch 3 attempt 2 stderr: same expression at `analyse_batch3.py line 672` (exit 1, 31.4s, 5.3 GB free).
  - `grep measured_both_halves` over the run-folder batch scripts: the unguarded 3-line pattern in batches 1, 2, 3, 4; the guarded pattern in batch 5 only.
- Status: open
- Fix: Applied mid-run to the run-folder copies of analyse_batch1/2/3/4.py: replace the truthiness guard with a None-safe extraction (mirror the batch-5 pattern — `ht`/`at` via `(mbh.get(team) or {}).get("under_1_5_no_pct")`, measured branch only when both are non-None, else the existing Poisson fallback), then `py_compile` all four. The live `files/analyse_batch4.py` also carries this unguarded expression (plus its two known None bugs, F-registry) — sync at the next live update. The re-run of batches 1–4 after the F-206 repair is the verification.
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_batch_both_halves_none_crash_2026-12-05.md`

### F-208 — analysis records p_win as P(home) always; R25 + evidence audit require the selected side's win probability (DC X2 legs fail validation and audit)

- Date: 2026-12-05 (~13:14–13:25 WAT)
- Severity: MEDIUM
- Source: 5 Dec 2026 midday refresh — late-added board analysis + Goal Verifier evidence audit
- Claim: The midday late-added analysis script records `p_win` as the HOME win probability for every pick (`'p_win': round(ph / 100.0, 3)`), but both checkers require `p_win` to be the SELECTED side's win probability (the NE7 convention). For a Double Chance X2 pick the validator computes P = p_win + p_draw = P(home) + P(draw) = the 1X probability, so the recomputed EV is wildly wrong and the leg fails R25 (`RAW_EDGE_MISMATCH` + false `STRONG_NEGATIVE_EV`), and the evidence audit's `_rule25_ev` does the same via `_oriented_model_probs`. The recorded `raw_edge` on the verdict is correct; the checkers' EV is wrong for X2. The same stale pattern is in the 4 Dec midday script; it never surfaced there because the 4 Dec late-added board had no X2 picks (P1 clean, 7/7 SUPPORTED, code H6F1QW). The live batch builders already carry the D3 fix (3 Dec 2026, `p_win_for_pick` in analyse_batch1.py:856) — only the midday script was stale.
- Evidence:
  - `~/workspace/daily-runs/2026-12-04/midday/midday_analyse_late.py:685` — `'p_win': round(ph / 100.0, 3), 'p_draw': round(pd / 100.0, 3)` (always P(home)).
  - `~/workspace/daily-runs/2026-12-05/validate_board.py:625-670` (`_check_dc` docstring: "p_win is the selected side's win probability (home for 1X, away for X2)"; `:656` `p = (1 - pd) if kind == "12" else (pw + pd)`).
  - `~/workspace/goals/daily-oracle-report-pipeline/files/goal_verifier_evidence.py:701` — `_oriented_model_probs`: "p_win is the selected side's win probability (NE7 convention)"; `:2144-2162` `_rule25_ev` recomputes the rule-25 EV from that orientation; `:2054` `RAW_EDGE_MISMATCH` when the recomputed EV differs from the stated EV by > 3 pts. The same module's DC delta recompute (`:1108-1120`) disambiguates the convention from the record's own raw_prob, so the delta stays correct under either convention — only the EV path is convention-sensitive.
  - CE Mercadal (`sr:match:73584768`), Double Chance X2 @1.23: recorded `p_win 0.185`, `p_draw 0.229`, `raw_prob 81.5`, `raw_edge +0.2`. Correct EV: P = 0.815, fair 1.227, EV = 0.815 × (1.23 − 1.227) = +0.24 pts. Validator/audit EV: P = 0.185 + 0.229 = 0.414, fair 2.42, EV = 0.414 × (1.23 − 2.42) = −49.1 pts — hence `RAW_EDGE_MISMATCH` and a false `STRONG_NEGATIVE_EV` flag and a WEAKLY_SUPPORTED audit.
  - First verifier run on the 5 Dec late-added board (before the fix): P1 exit 1 with 8 R25 FAILs, all Double Chance X2 legs; audits 19 SUPPORTED / 14 WEAKLY_SUPPORTED. True EV edges for the 8 X2 legs (recorded `raw_edge`): Mercadal +0.2, Swedru All Blacks +21.3, Belchite −6.6, Inter Ibiza +0.3, PE Sant Jordi −18.9, Barquereno +9.9, Pueblonuevo −1.4, Lyon La Duchere +3.0 — only PE Sant Jordi is genuinely strong-negative. The other 6 WEAKLY legs (Aep Polemidion, Maccabi Tel Aviv U19, Atzeneta, Aduana, Almazan, Laredo) are 1X/12 DC picks where the validator's P is correct, so their `STRONG_NEGATIVE_EV` is genuine.
  - `~/workspace/daily-runs/2026-12-05/analyse_batch1.py:856-875` (`p_win_for_pick`, D3 fix 3 Dec 2026: "the verdict's p_win is ALWAYS the SELECTED side's 1X2 win probability") and `:1234-1236` (applied) — the live batch builders are already correct; the midday script was the only stale copy.
- Status: open
- Fix: Applied mid-run to the run-folder midday script only (`~/workspace/daily-runs/2026-12-05/midday/midday_analyse_late.py`, before the verdict construction): compute `p_win_sel = pa` for X2 / Away picks (`outcome` in ('Away', 'Draw or Away') or starting 'Away ('), else `ph`, and record `'p_win': round(p_win_sel / 100.0, 3)`. Re-ran the analysis (32 selections; Aep Polemidion became a buffer no-bet at 13:21 WAT), then the verifier: P1 exit 0, 0 findings; audits 26 SUPPORTED / 6 WEAKLY_SUPPORTED — the 7 X2 legs that were artifact-WEAKLY flipped to SUPPORTED; PE Sant Jordi stays WEAKLY (genuine −18.9 edge). The 6 remaining WEAKLY legs are genuine STRONG_NEGATIVE_EV and are not booked. Follow-up for the fix loop / Sunday review: audit every other script that records `p_win` (batch 5 builder, `build_batch5.py`, and any other midday/early copies) for the same stale pattern, and add a regression test asserting `p_win` = selected-side win prob on an X2 fixture. The old book run (19 legs, started before the fix) was killed before minting (SIGTERM, no code minted, no booking file) and re-run fresh against the corrected board (26 SUPPORTED legs).
- Evidence doc: `~/workspace/daily-runs/2026-12-05/evidence/evidence_r25_dc_x2_2026-12-05.md`

### F-209 — §3(d) corners investigation: corner arms suppressed for good reasons — no arm change

- Date: 2026-12-05 (Stage 1 story slice)
- Severity: LOW
- Source: Value audit §3(d) — corner story arms made ZERO corner picks across 533 story picks.
- Claim: The suppression is for good reasons, not a bug. (1) Coverage is complete: corner legs exist on exactly the 34 fixtures offering a corners market at status 0 (34/34 on 4 Dec, no coverage hole). (2) Distance-line corner legs lose fairly on combined score: median winner-minus-best-corner gap 0.9 pts, because the corner model agrees with the market (delta_p ~0/negative, so the Edge component is 0) and final_p ~0.5-0.6 gives a low Confidence component. (3) The high-scoring far-below-distance corner lines (e.g. Team Away Corners 2.5 at combined 66.9) are correctly excluded by the V-L1 distance-line rule (B15) — they are the near-certain short-odds pattern this fix exists to kill; on the 4 Dec re-run 16 fixtures had a corner leg outscoring the winner (max +17.7 pts) and every one was a below-distance line excluded by `_line_rules_selectable`. (4) The "corner -4 stacking with thin-data -5" hypothesis does NOT hold in this module: there is no thin -5 subtraction in `combined_score` (thin data caps the Data component at 39 for EVERY story, not corners alone); the -4 is the only corner-specific penalty and it is interim calibration (plan SS15, Loop-owned — not hand-tuned). (5) The arm CAN win: a corner leg with delta_p >= +15 scores a full Edge component and wins outright; none occurred on 4 Dec.
- Evidence:
  - 4 Dec board re-run (staging, `runs/4dec-stage1/`): fixtures with corner legs 34/229; corner picks 0; best-corner gap median 0.9, min -17.7, max 34.6; corner within 5 pts of winner on 21 fixtures; 16 fixtures where the best corner outscored the winner, all below-distance (e.g. `sr:match:72478746` Team Away Corners 2.5 score 57.22 vs winner 53.28, distance line 4.5, `_line_rules_selectable` False; `sr:match:72513346` Team Away Corners 1.5 score 72.2 vs winner 60.24, distance 4.5).
  - `story_selector.py:CORNER_COMBINED_DISCOUNT` comment records the investigation.
- Status: verified
- Fix: None — no change; recorded here and in the code comment. Do NOT hand-tune the corner discount (Loop's job, plan SS15).

### F-210 — WEH indexing overwrote the per-side markets, so one side never got a leg (Stage 1 fix)

- Date: 2026-12-05 (Stage 1 story slice)
- Severity: MEDIUM
- Source: Stage 1 book-odds verification — `book_odds_for_leg` returned None for Win Either Half legs, traced to the indexer.
- Claim: The real book offers PER-SIDE markets ("Home/Away To Win Either Half", Yes/No outcomes, 112 fixtures each on 4 Dec); the old `index_inventory` did `idx["weh"] = clean` per market, so the last market seen overwrote the first and one side never got a leg (and the Yes/No outcomes carried no side, so `build_legs` skipped them anyway). The whitelisted Win Either Half family (#7) was therefore unproducible by the story on real inventory.
- Evidence:
  - 4 Dec `events.json`: markets "Home To Win Either Half" and "Away To Win Either Half" (Yes/No); no combined "Win Either Half" market. Old code path: `idx["weh"]` ended as the last per-side market only.
  - `story_selector.py:index_inventory` WEH branch + `build_legs` WEH block (Stage 1, `MODULE_VERSION = "2026-12-05.stage1.1"`).
- Status: fixed
- Fix: `index_inventory` normalises WEH to `{side: {"Yes": o, "No": o}}`, accumulating per side (flat synthetic shape kept for the old test packets); `build_legs` de-vigs each side's Yes/No pair for `p_fair` (model-only, flagged, when no No price exists); `book_odds_for_leg` resolves WEH through the per-side engine markets. Verified by `tests.test_story_fix_stage1` (28 tests) and the 4 Dec re-run (HALVES picks 15, incl. WEH legs built for both sides). Live landing pending integration.

### F-211 — grading.py grades half GG/NG picks as full-match BTTS (inflates §4 swap profit 56.48u -> 5.30u)

- Date: 2026-12-05 (~10:30 WAT; §4 run 3 measurement)
- Severity: HIGH
- Source: §4 verifier package, run 3 on the delivered 4 Dec board (measure_4dec.py + grading.grade_goat_pick)
- Claim: `grading.grade_goat_pick` grades ANY pick whose family is `btts` via the `btts_yes`/`btts_no` legs, i.e. FULL-MATCH both-teams-to-score. `goat_verifier_rederive.infer_family` maps "1st Half - GG/NG", "2nd Half - GG/NG" and "1st/2nd Half GG/NG" to family `btts`, so the §4 swap targets (64x 1st Half GG/NG, 9x 1st/2nd Half GG/NG, 1x 2nd Half GG/NG = 74/77 targets) were graded as full-match BTTS. Full-match BTTS is far more likely than first-half BTTS, so wins were overstated: as graded, targets W 33, +56.48u; re-graded against the true half scores (results.json fixtures rows, ht_home/ht_away vs home_score/away_score), targets W 17, +5.30u; 26 of 74 GG/NG grades changed. Sample: Club Aurora v Independiente Petrolero, HT 0-0 FT 1-1 — 1st Half GG/NG Yes @3.6 graded W, truly L. The story-accuracy numbers are UNAFFECTED (0 of 228 story picks are GG/NG markets). The single "1X2 - 1UP" target (MSP Batna, FT 0-0) was verified correct by hand: home never led, so L stands. Measurement only — it does not change any pick; it changes how swap outcomes are scored.
- Status: fixed
- Fix: Fixed in the landing (Slice 4, staging): grading.py gains _grade_btts_pick (1st/2nd Half GG/NG Yes/No from HT scores; combined 1st/2nd Half GG/NG pairs from HT + 2H scores) wired into both the btts and halves branches, plus regression test test_half_btts_grades_on_the_half_score (HT 0-0 FT 1-1 half-GG -> L). Verified per-target against Slice 5's regrade_ggng.py on all 74 GG/NG swap targets — zero mismatches; full 77-target aggregate W 17 / +5.30u matches regrade_ggng_summary.json exactly. Correction script (measurement only): regrade_ggng.py in impl/proof-verifier/.
- Evidence: run-3 `measure_out/measure_4dec_summary.json` (targets W 33, +56.48u as graded); `measure_out/regrade_ggng_summary.json` (W 17, +5.30u corrected); `regrade_ggng.py`.

### F-212 — Combined-score weights desync: goat_scoring.py (D-c/C1) uses 0.40 Edge / 0.20 Confidence; validate_board.py R22 recomputes 0.30 / 0.30 — 6 Dec early board withheld

- Date: 2026-12-05 (~22:43 WAT; 6 Dec early pass)
- Severity: HIGH
- Source: 6 Dec early pass gate run — validate_board.py on early_verdicts.json + early_slips.json
- Claim: The live scoring module and the board validator disagree on the rule-22 combined-score weights. `goat_scoring.combined_score` (live files dir) computes total = 0.40 x Edge + 0.20 x Confidence + 0.15 x Data + 0.15 x LowVar + 0.10 x News (docstring: "Weights (D-c/C1, changed 5 Dec 2026)"); `validate_board.py` R22 recomputes total = 0.30 x Edge + 0.30 x Confidence + 0.15 x Data + 0.15 x LowVar + 0.10 x News and FAILs when the difference exceeds 0.5. The plan (§6 rule 22), AGENTS.md, and the task body all state Edge 30 / Confidence 30 / Data 15 / LowVar 15 / News 10. The scoring change landed 5 Dec 19:04 (goat_scoring.py mtime) AFTER validate_board.py (mtime 5 Dec 16:08) and after the 5 Dec early board was produced, so the validator was never updated to match. The 6 Dec early driver imports the live goat_scoring.py, so all 24 of its combined scores use the new weights and the validator rejects 23 of 24 (the one that passes agrees by coincidence). The picks themselves are ranked under the new weights, so a weights fix changes the board, not just the numbers — it is a scoring-rule decision, not a mechanical fix, and was NOT overridden mid-run.
- Evidence:
  - `goat_scoring.py:677-701` combined_score (0.40/0.20), mtime 2026-12-05 19:04; `validate_board.py:487-491` R22 recompute (0.30/0.30, tolerance +/-0.5), mtime 2026-12-05 16:08.
  - 5 Dec early verdicts match the plan weights exactly (sr:match:77363068 cs 59.6 = w30 59.59, w40 53.52; sr:match:77474902 cs 48.25 = w30 48.25, w40 41.75) — produced before the D-c/C1 change.
  - 6 Dec early verdicts match the new weights exactly (sr:match:77363154 cs 75.63 = w40 75.62, w30 75.07; sr:match:77407190 cs 79.69 = w40 79.69, w30 75.91; sr:match:77389068 cs 88.54 = w40 88.54, w30 86.26).
  - Validator output 5 Dec ~22:43 WAT: "24 verdicts checked, 23 FAIL, 0 WARN" (all R22), "RESULT: FAIL — do not book"; checklist `~/workspace/daily-runs/2026-12-06/checklist.json` (7 PASS, 4 FAIL, 2 WARN, 10 N/A, 5 PENDING, exit 1); WITHHELD event `~/workspace/daily-runs/2026-12-06/withheld_2026-12-06.json` + `withheld.html` (6 checks named: an-score, slip-validate, book-buffer, book-live, book-verify, slip-merge).
- Status: fixed
- Fix: DECIDED and applied 5 Dec ~22:52 WAT by the F-212 fix agent, on the parent's brief: the D-c/C1 weights (0.40 Edge / 0.20 Confidence) are the correct side — approved by Peter 5 Dec ~09:20 WAT (FIX_PLAN.md §9 decision D-c, option C1) and landed in live goat_scoring.py; the validator was stale, never updated after the landing. The fix changes NO scoring weights and NO board content (the 6 Dec early board already uses C1 — the entry's "a weights fix changes the board" is corrected: only the checkers changed): it aligns the checkers to the approved engine weights. (1) validate_board.py:487-491 R22 recomputation 0.30/0.30 → 0.40/0.20. (2) goat_verifier.py:1004-1006 post-swap combined_score recomputation 0.30/0.30 → 0.40/0.20 — same desync in the verifier path; a swapped leg would otherwise carry an old-weight combined_score that R22 then fails. Both py_compile clean. Verification: validate_board.py on the 6 Dec early board now passes — "24 verdicts checked, 0 FAIL, 0 WARN / RESULT: PASS — board may be booked", exit 0 (was 23 FAIL before the fix; the 22:45 watcher independently confirmed all 24 pass under C1). Regression: the 5 Dec board (built pre-landing, old weights) now fails R22 as expected — all 615 SELECTION verdicts match the OLD-weight recomputation within 0.5, proving the validator now enforces C1 and the failures are exactly the weight change (delta = 0.10×(edge−confidence)). Left untouched deliberately: goat_verifier_rederive.py:1150 (rederived_combined_score — its 0.30 factors are a damped first-order approximation on calibrated-edge POINTS, not the Rule 22 weights; whether they should track C1 is a verifier-design decision for the verifier owner) and story_selector.py:3021 (stale Rule 22 comment only; story selector out of scope for this agent). goal_verifier_evidence.py already accepts EITHER weight set (SCORE_WEIGHTS + SCORE_WEIGHTS_NEW, dual-tolerant since the 5 Dec D-c fix) — no change needed. Evidence doc: ~/workspace/daily-runs/2026-12-06/evidence/evidence_f212_weights_2026-12-05.md. The early board still cannot book yet: the suite gate is still red (NE13, 1 error — latest log suite-after-gatefix2.log, 2,695 tests, 590s) and the story merge + verifier run are pending (separate agents). The WITHHELD page is superseded only when those clear and the corrected board is delivered with a note.

- Phase 7 closure (10 Dec 2026, GOAT_PHASE7_OBJECTIVE): the remainder of this disagreement is closed by Phase 7. The plan (§6 rule 22) and family_scores_method.md are corrected to the C1 weights with LowVar 0.00 (0.40 Edge / 0.20 Confidence / 0.15 Data / 0.00 LowVar / 0.10 News), the combined score is reporting-only (it decides nothing — not the pick, not the slip order, not eligibility), and every recomputation (validator R22, verifier post-swap, acceptance rebaseline, merge correction pass) now reads the weights from the single home (goat_scoring.combined_weights) instead of a local copy, so this desync cannot recur. The 50% raw-probability floor is removed in the same phase (the Phase 3 edge gate replaces it), and the governing objective is now the story-first one. Proof: files/phase7_proof.py PROOF: PASS on the 9+10 Dec boards (242 fixtures, 204 comparable; R22 0 findings under flag-ON weights, 242 under flag-OFF weights, 0 on the recorded boards under flag-OFF weights; flag-OFF dump byte-identical to base). Left deliberately: goat_verifier_rederive.py's 0.30 delta factors and the historical 30/30 statements in this register's own claim, the v3 proposal, and the Dec 1-2 board tests (see the proof script's exclusion list).

### F-213 — Story selector V-T1 invariant not enforced in reverse: thin_data False with data_100 < 40 passes the guard

- Date: 2026-12-06 (~00:51 WAT)
- Severity: HIGH
- Source: early-slip completion agent, 6 Dec ~00:51 WAT
- Claim: The story selector's V-T1 invariant (`thin_data <=> data_100 < 40`)
  is enforced one-way only; the reverse direction (thin_data False but
  data_100 < 40) slips through the guard.
- Evidence:
  - story_selector.py:4376 (guard enforces only one direction);
    story_validator.py:178 (V-T1). 4 of 32 story verdicts violated it
    (data_100 35, thin_data False) and failed V-T1. EventIds: 76760650,
    77389068, 77389070, 77357954. Fixed in the run folder only
    (thin_data=true + note on the 4 verdicts; backup
    early_story/story_verdicts.pre-vt1fix.json).
- Status: open
- Fix: add the two-way guard to the live story_selector.py (enforce thin_data <=> data_100 < 40 in both directions); re-run the story selector over the 6 Dec early board to confirm 0 V-T1 failures.
- Verifier: validator V-T1 passes on the early board (24 verdicts, 0 FAIL); the live selector's guard is the two-way check. Owner: story selector owner.

### F-214 — v2 enrichment timed out on the 60-minute Stage 4 cap; nothing stopped analysis proceeding without the v2 data (6 Dec board delayed ~3.5 h)

- Date: 2026-12-06 (~06:03 WAT; run 1 started 05:03)
- Severity: HIGH
- Source: 6 Dec 02:00 pipeline run — `acquire.py` Stage 4 (enrich_v2.py) + `acquire_main.log`
- Claim: `enrich_v2.py` fetches 4,679 match-statistics + 9,019 timelines strictly
  sequentially (no ThreadPool/concurrent/multiprocessing anywhere in the file) inside a
  hard 60-minute Stage 4 cap (`acquire.py` Stage 4: `subprocess.run([sys.executable,
  os.path.join(WORK, "enrich_v2.py")], capture_output=True, text=True, timeout=3600)`).
  On 6 Dec the run started late (05:03, after 4 VM restarts) and the cap killed it at
  ~600/9,019 timelines. The pipeline then carried on toward analysis without the v2
  data — no gate in code stops analysis when `enrichment_v2.json` is missing or
  incomplete. The run was saved only by a one-off hold instruction to the resume
  coordinator (~06:31 WAT), not by any permanent rule.
- Evidence:
  - `acquire_main.log` (6 Dec, verbatim): "STAGE 4 could not run: Command
    '['/usr/bin/python3', '/home/hatch/workspace/daily-runs/2026-12-06/enrich_v2.py']'
    timed out after 3600 seconds; v1 outputs above are unaffected".
  - 6 Dec `enrich_v2.py`: sequential loops `stats_by_id` (~line 838) and
    `timeline_by_id` (~line 851) calling `gismo_cached` per id; grep for
    ThreadPool/concurrent/multiprocessing/`Thread(` returns nothing.
  - Recovery: re-run #1 (06:18) killed by VM restart #6 at 2,700/9,019 timelines;
    re-run #2 "relaunch2" (06:47) finished ~07:58 — `enrichment_v2.json` 79,678,881
    bytes, 9,017/9,019 timelines parsed, `coverage_v2.json` 18,325 bytes.
    Sequential fetch rate ~94–112 timelines/min; full cold sequential wall time ~95 min.
  - Fix plan: `~/workspace/goals/daily-oracle-report-pipeline/files/enrich-v2-fix-plan-2026-12-06.md`
    (four fixes + 01:00 move), approved by Peter 6 Dec ~08:01 WAT.
- Status: open
- Fix: the enrich-v2 fix package (build coordinator staging:
  `~/workspace/scratch/enrich-v2-fix-2026-12-06/`, plan `shared/plan.md`):
  (1) parallel fetcher (4–8 threads, same retries/cache-resume, byte-compatible output);
  (2) v2 pre-fetch in the 22:00 prep (conditional on the fetcher's measured time, per
  CEO review); (3) Stage 4 cap 3600 → 7200 s; (4) hard gate before analysis
  (≥98% parsed + exact fixture count, retry-then-WITHHELD, never a hard stop on first
  failure); (5) pipeline watchdog, alert-only first (auto-restart deferred, per CEO
  review — never touches booking); (6) start 02:00 → 01:00 last. Landing order:
  cap first, then fetcher + gate together, then pre-fetch if justified, then 01:00.
  Gate never lands before the fetcher. Land one piece at a time, suite re-run after each.
- Verifier: staging replay on 6 Dec data completes `enrichment_v2.json` in <30 min;
  gate blocks analysis on missing/truncated/mismatched files; suite green after each
  landing. Owner: enrich-v2 fix build coordinator.

### F-215 — run_checklist.py stale CANONICAL set FAILs the checklist on the canonical keys (will block the 6 Dec re-run)

- Date: 2026-12-06 (~08:55 WAT, found by the board-blocker Slice 3 agent during the taxonomy fix)
- Severity: HIGH
- Source: board-blocker fix, Slice 3 (taxonomy canonicalisation) — test (f) in `test_taxonomy_slice3.py`
- Claim: `run_checklist.py:109`'s `CANONICAL` set is the old 16-key set (has
  `asian_totals`/`cards_shots_fouls_offsides`, lacks `second_half_goals`/
  `excluded_number_of_goals`). Line 694 computes `extra = set(ef) - CANONICAL`;
  lines 709–710 FAIL `an-checklist` on any extra key. After the taxonomy fix,
  batches 1–3 `evaluated_families` carry `excluded_number_of_goals`, so
  `extra = ['excluded_number_of_goals']` → `an-checklist` FAIL. It already fails
  on batch 4–6 verdicts today for the same reason (they emit
  `second_half_goals`/`excluded_number_of_goals`). The fix is syncing the set
  to the 18-key union (16 canonical + the 2 cut families, which batches 1–3
  record as evaluated-not-selected).
- Evidence:
  - `run_checklist.py:109-112` (pre-fix): `CANONICAL = {"1x2", "double_chance",
    "draw_no_bet", "asian_handicap", "handicap_3way", "totals", "asian_totals",
    "team_totals", "btts", "both_halves", "halves", "result_and_totals",
    "goal_bounds", "to_qualify", "corners", "cards_shots_fouls_offsides"}` —
    no `second_half_goals`, no `excluded_number_of_goals`.
  - `run_checklist.py:694`: `extra = set(ef) - CANONICAL`; `:709-710`:
    `set_("an-checklist", "FAIL", f"non-canonical family keys: {bad_fam[:3]}")`.
  - Slice 3 test (f) (`test_taxonomy_slice3.py`, 47/47 pass): post-fix batch
    1–3 `evaluated_families` yield `extra=['excluded_number_of_goals']` →
    `an-checklist` FAIL; the synced 18-key union passes.
- Status: open
- Fix: sync `run_checklist.py:109` `CANONICAL` to the 18-key union (add
  `second_half_goals` + `excluded_number_of_goals`); landed by the
  board-blocker coordinator with the Slice 3 files (run folder + live goal-dir).
- Verifier: suite green + the 6 Dec re-run's `--final` checklist passes
  `an-checklist`. Owner: board-blocker fix coordinator.

### F-216 — batch4 p_win_for_pick returns ph (not pa) for a 2H Double Chance X2 pick, contradicting the D3 convention

- Date: 2026-12-06 (~08:55 WAT, found by the board-blocker Slice 3 agent)
- Severity: MEDIUM
- Source: board-blocker fix, Slice 3 (taxonomy canonicalisation)
- Claim: `analyse_batch4.py`'s `p_win_for_pick` returns `ph` for a 2nd Half
  Double Chance X2 pick, but the D3 docstring convention orients a DC X2
  pick's `p_win` to the away win probability (`pa`). Batches 1–3 were fixed
  (Slice 3) to discriminate on the market name so a 2H DC X2 pick still
  orients `p_win` to `pa`. Batch 4 was not changed (out of Slice 3's scope)
  and still returns `ph` for that case.
- Evidence:
  - Slice 3 report (6 Dec ~08:54 WAT): "batch4 already does that — it returns
    `ph` for a 2H DC X2 pick, contradicting the D3 convention."
  - Slice 3 test (d): `p_win_for_pick` old vs new identical in all three
    drivers (batches 1–3), including 2H DC X2 → `pa` = 0.30.
  - Anchor: `~/workspace/scratch/board-blocker-fix-2026-12-06/slice-taxonomy/test_taxonomy_slice3.py` (test d).
- Status: open
- Fix: align `analyse_batch4.py`'s `p_win_for_pick` with the D3 convention for
  2H DC X2 (orient to `pa`), with a slice test proving it. Owner: whoever owns
  batch4 (not the board-blocker fix — out of scope).
- Verifier: batch4 `p_win_for_pick` returns `pa` for a 2H DC X2 pick; suite green.

### F-217 — Live goal-dir analyse_batch4.py overwritten with the 6 Dec day-specific driver (suite batch-4 test KeyErrors)

- Date: 2026-12-06 (~09:05 WAT, found by the board-blocker fix coordinator during suite run 3 diagnosis)
- Severity: HIGH
- Source: board-blocker fix, suite re-run diagnosis
- Claim: The live goal-dir `analyse_batch4.py` was overwritten with the 6 Dec
  day-specific driver (hardcoded 6 Dec PREV, 101 entries) at 07:35 on 6 Dec,
  replacing the canonical driver. The suite's batch-4 regression test runs the
  live driver against the 2 Dec fixtures (GOAT_RUN_DIR=2026-12-02), and the
  6 Dec PREV does not cover the 2 Dec fixture sr:match:76314460, so
  `build_model` KeyErrors and the suite aborts.
- Evidence:
  - Live file identical to the 6 Dec run-folder driver (`diff -q`: identical;
    both 105,649 bytes; live mtime Dec 6 07:35, run-folder mtime Dec 6 07:13).
  - Live PREV has 0 occurrences of sr:match:76314460; the 2 Dec run-folder
    driver's PREV has it and covers all 30 batch-4 fixtures.
  - Suite run 3 traceback: `analyse_batch4.py:547 pv = PREV[eid]` KeyError:
    'sr:match:76314460'; "instrumented batch_4 driver failed (rc=1)".
  - The 2 Dec run-folder driver (797 lines) is the OLD pre-NE13 code —
    restoring it wholesale would regress NE13 / story-selector /
    goat_scoring, so the fix splices only the 2 Dec PREV into the current
    (6 Dec) code.
- Status: fixed
- Fix: Spliced the 2 Dec PREV dict (30 entries, from
  `~/workspace/daily-runs/2026-12-02/analyse_batch4.py:84-115`) into the live
  driver, replacing its 6 Dec PREV (101 entries). Verified: `py_compile`
  clean; PREV covers all 30 batch-4 fixtures; sr:match:76314460 present.
  Backup of the pre-fix live file:
  `~/workspace/scratch/board-blocker-fix-2026-12-06/analyse_batch4-prev-restore/analyse_batch4.py.before-prev-restore`.
  The 6 Dec run-folder driver is untouched (the 6 Dec pipeline uses it, not
  the live driver). Durable rule: never copy a day-specific (PREV-spliced)
  driver back into the goal dir; the goal dir holds the canonical driver.
- Verifier: suite run 4 (6 Dec ~09:23 WAT) confirmed the batch-4 driver writes
  30 verdicts for the 2 Dec fixtures (rc=0, 30 SELECTION, score_mismatches=0).
  Full-suite green still pending (run 4 had 12 failures + 15 errors from other
  causes); re-verify on the next green run.

### F-218 — NE13 RUN dir missing model_2026-12-06.json + raw/ that build_early_analysis.py needs (suite early driver rc=1)

- Date: 2026-12-06 (~09:05 WAT, found by the board-blocker fix coordinator during suite run 3 diagnosis)
- Severity: HIGH
- Source: board-blocker fix, suite re-run diagnosis
- Claim: The NE13 RUN dir
  (`~/workspace/scratch/neural-engine/ne13-family-scores/run/`) lacks
  `model_2026-12-06.json` and `raw/`, which `build_early_analysis.py` loads
  under GOAT_RUN_DIR=RUN (lines 139, 146). `golden_check.py`'s LINKS list does
  not include them, so `setup_scratch()` never symlinks them, and the suite's
  early driver fails with FileNotFoundError.
- Evidence:
  - Suite run 3 traceback: `build_early_analysis.py:139` FileNotFoundError:
    `.../ne13-family-scores/run/model_2026-12-06.json`.
  - RUN dir listing (6 Dec ~09:05): no `model_2026-12-06.json`, no `raw/`; the
    6 Dec run folder has both (model 91,322 bytes, Dec 5 21:30; `raw/` 108 files).
  - `golden_check.py` LINKS lists 10 files, none of which is
    `model_2026-12-06.json` or `raw/`.
- Status: fixed
- Fix: Symlinked `raw -> .../2026-12-02/raw` into RUN (22 files, matches the
  2 Dec `early_events.json`). CORRECTION 2 (6 Dec ~10:15 WAT): the
  `model_2026-12-06.json` symlink added at ~09:10 was REMOVED — it made the
  driver load the 6 Dec model (6 Dec eventIds) against the 2 Dec
  `early_events.json`, KeyErroring on sr:match:77363154 in suite run 5.
  The early-driver reconstruction (slice 2d34f11b) added an embedded 2 Dec
  MODEL/META/ORDER/PICK_META fallback that triggers exactly when the model
  file is absent, so the correct state is model ABSENT in RUN (fallback
  triggers) + `raw/` present (2 Dec). Verified: model absent, raw -> 2 Dec.
  `build_early_analysis.py` only reads `raw/` (no writes into it), so the
  symlink is safe. Durable fix still needed: add `raw/` to
  `golden_check.py`'s LINKS (or have `setup_scratch` create it) so a fresh
  RUN dir gets it — otherwise the next re-creation of RUN hits this again.
  (The model file needs NO symlink — the fallback covers it.)
- Verifier: suite green (next run after the raw/ correction); specifically
  `build_early_analysis.py` rc=0. Run 4 (before the raw/ correction) still
  failed the early driver on the 6 Dec/2 Dec eventId mismatch.

### F-219 — Storage compression deleted run-folder files the regression suite reads, breaking the suite (12+ tests)

- Date: 2026-12-06 (~09:30 WAT, found by the board-blocker fix coordinator during suite run 4 diagnosis)
- Severity: HIGH
- Source: board-blocker fix, suite re-run diagnosis (run 4: 12 failures + 15 errors)
- Claim: The storage coordinator's live compression pass (6 Dec 08:35–08:45 WAT,
  284 files) deleted originals that the regression suite reads, so the suite
  fails with FileNotFoundError on files that exist only as `.gz`. The audit's
  claim ("no scheduled job reads folders older than 2 days") missed the suite.
- Evidence:
  - Suite run 4 FileNotFoundError list: `2026-12-01/events.json`,
    `2026-12-01/enrichment_v2.json`, `2026-12-01/football_data/parsed.json`,
    `2026-12-03/regen_phase1_v2/enrichment_v2.json`,
    `2026-12-02/builds/neural-engine/ne2-story-live/story_verdicts.json`
    (the last had no `.gz`; it is a copy the README says to make, and it was
    never present in that subdir).
  - Affected tests: golden-master manifest, replay snapshots (4),
    loader, packet-block, real-board patches, verifier Bradford + engine
    mismatch, ladder Kiel corners, verifier F4 import — all FileNotFoundError
    on the above paths.
  - The same pass had already broken the suite once (run 1: `2026-12-02/events.json`
    + `enrichment_v2.json` missing; restored from `.gz` by the coordinator).
  - Manifest: `~/workspace/goals/daily-oracle-report-pipeline/hidden_files/compression_manifest.jsonl`.
- Status: fixed
- Fix: workaround (6 Dec ~09:30 WAT) — restored the four `.gz`-backed files with
  sha256 verification against the manifest (2026-12-01 events.json 176 MB,
  enrichment_v2.json 5.8 MB, football_data/parsed.json 2.6 MB;
  2026-12-03/regen_phase1_v2/enrichment_v2.json 4.0 MB) and restored the
  top-level `2026-12-02/story_verdicts.json` (6.1 MB). CORRECTION
  (6 Dec ~10:40 WAT): the ne2-story-live `story_verdicts.json` was NOT a copy
  of the top-level file — it had its own `.gz` (the storage pass compressed
  it too). The first attempt copied the top-level file (179 verdicts) into
  ne2-story-live, which left the labels test at 30 (5 short). Restored the
  TRUE original from its `.gz` (6,245,988 bytes, sha256 OK, 184 verdicts —
  exactly the 5 missing); the labels test now passes (35). The `.gz` files
  remain in place. DURABLE FIX STILL NEEDED (storage coordinator's policy):
  exclude suite-fixture files from compression, or make the suite read `.gz`;
  otherwise the 10:00 WAT daily compression re-breaks the suite. The restored
  files are exactly the ones the 10:00 run would re-compress (they are dated
  ≤ today−2), so this will recur tomorrow unless the policy changes.
- Verifier: suite green on the next run after the restores; specifically the
  golden-master manifest, replay, loader, and verifier tests pass.
- DURABLE FIX (7 Dec 2026 closeout, coordinator): branch
  `closeout/f219`, commit `fe5e486` (signed), pushed to origin
  (`ArchibongHQ/goat-engine`). `compress_old_runs.py` gains
  `SUITE_FIXTURE_FILES` (the regression suite's fixture list) + a
  drift-guard test (`test_compress_old_runs`, 19/19 pass) that fails
  the run if compression would delete a suite fixture; the policy
  lives in the script, so the cron body needs no change. The guard
  caught 14 uncovered references while landing (2 real gaps added,
  12 STAGE mis-resolutions fixed). Two golden-master tests
  (`test_manifest_hashes_match`, `test_reproduce_byte_for_byte`) fail
  on pristine main too (corpus drift) — pre-existing, not this fix.
  PR spec prepared for browser creation (merge queue); verification
  of the durable policy is pending merge + the next 10:00 WAT
  compression run not re-breaking the suite.

### F-220 — build_report.py has its own _LEG_FIELDS (17 fields) that Slice 1 did not fix — synthetic Tier 1 legs lose sourced_from/p_model_pct, validator R19/R26 fail

- Date: 2026-12-06 (~11:00 WAT, found by the board-blocker fix coordinator during the pipeline re-run, validator step)
- Severity: HIGH
- Source: board-blocker fix, pipeline re-run (merge → slip-build → verifier → validator)
- Claim: Slice 1 (F-212 follow-up) fixed `slip_builder.LEG_FIELDS` to 19 fields
  (added `p_model_pct`, `sourced_from`) but `build_report.py` carries a SECOND,
  independent serialiser — `_LEG_FIELDS` (`build_report.py:387-394`) — still at
  17 fields without those two keys. The slip-build step (`build_report.py
  --slips-only`, the step that actually writes `slips.json`) uses
  `build_report._leg_object`, not `slip_builder.leg_object`, so the synthetic
  Tier 1 legs lose `sourced_from`/`p_model_pct` in `slips.json`. The validator
  detects a Tier 1 calibrated-pool leg only via `sourced_from ==
  "tier1_calibrated_pool"` / `"totals_best_line"` (`validate_board.py:730-737,
  752`), so without the marker it compares the leg against the verdict and
  fails R19/R26 on every synthetic leg (the leg is Over 1.5, the verdict is a
  different market). The two field lists are supposed to never drift
  (`slip_builder.py:2697` comment: "Phase 4 fix (build_report._LEG_FIELDS) so
  the two can never drift") — they did.
- Evidence:
  - `slip_builder.LEG_FIELDS` (`slip_builder.py:2698-2703`, goal dir + run
    folder, identical): 19 fields, includes `p_model_pct`, `sourced_from`.
  - `build_report._LEG_FIELDS` (`build_report.py:387-394`, goal dir + run
    folder, identical): 17 fields, NO `p_model_pct`, NO `sourced_from`.
  - Re-run slips.json legs (after `--slips-only` + verifier `--promote`):
    17 keys only (`away, combined_score, confidence, eventId, home,
    kickoff_wat, league, market, market_family, market_id, odds, outcome,
    pivoted, raw_edge, raw_prob, specifier, thin_data`); `sourced_from`,
    `p_model_pct`, `bookAs`, `evaluated_not_selected` all None.
  - Validator on the promoted board: exit 1, `RESULT: FAIL — do not book`,
    14 R19/R26 failures, all on the "3 odds" + "1000 odds" slips (5 legs
    each, identical), every leg `market_id='18', total=1.5, Over 1.5` vs a
    different verdict market (e.g. Schalke v Dortmund verdict corners
    Over 3.5 `market_id='900300'` raw_prob 73.5 vs leg raw_prob 82.9;
    St. Pauli v Heidenheim verdict Excluded Goals 0 `market_id='450004'`
    raw_prob 95.5 vs leg 78.2). Verifier itself PASSED (`PASS_LABELLED`,
    0 unverifiable, promoted) — the failure is validator-only, caused by
    the missing markers.
- Status: fixed
- Fix: (6 Dec ~11:05 WAT) added `p_model_pct` and `sourced_from` to
  `build_report._LEG_FIELDS` (`build_report.py:387-394`, alphabetical, matching
  `slip_builder.LEG_FIELDS`) in BOTH the goal-dir and run-folder copies.
  Re-ran slip-build → verifier → validator on the restored pre-verifier
  merged board: legs now carry 19 keys incl. `sourced_from:
  "tier1_calibrated_pool"` + `p_model_pct`; validator exit 0, 633 verdicts,
  0 FAIL, 0 WARN, `RESULT: PASS — board may be booked`. Verifier re-run:
  `PASS_LABELLED`, 0 unverifiable, 39 swaps, promoted.
- Verifier: validator exit 0, 0 FAIL, 0 WARN on the re-promoted board
  (6 Dec ~11:05 WAT); full suite re-run still owed before delivery (Rule 26).

### F-221 — Report crashes (KeyError: 'home') when a verdict has no event packet in events.json; 12 verdicts lack packets

- Date: 2026-12-06 (~11:10 WAT, found by the board-blocker fix coordinator during the pipeline re-run, report step)
- Severity: HIGH
- Source: board-blocker fix, pipeline re-run (report step)
- Claim: `build_report.py:1856` sets `event = ev_by_id.get(v["eventId"]) or {}`
  when a verdict's eventId is absent from `events.json`; `raw_rows`
  (`build_report.py:1296`) then reads `event['home']` / `event['away']` with
  bracket notation, raising `KeyError: 'home'` and aborting the report
  (`report.html` never written, exit 1). 12 of the 633 verdicts have no event
  packet in `events.json` (621 packets vs 633 verdicts). The merge notes only
  2 of them ("cannot margin-remove implied_prob: no event packet" — Miramar
  Rangers sr:match:74873514, Wellington Olympic sr:match:74873516) and does
  not fail; the verifier and validator both pass with them present. The
  report is the only step that crashes. The other direct `event[...]` access
  in `raw_rows` is only this one line; everything else uses `event.get(...)`.
- Evidence:
  - `events.json` eventIds: 621 (grep count); verdicts: 633; missing 12:
    sr:match:77363154 (NO_BET), 77407190, 77389068, 77389070, 77369244,
    76244864, 76760650, 77364224, 74873510, 74873518, 74873514, 74873516
    (all SELECTION except the first).
  - Traceback: `build_report.py:1701 fixture_card` → `raw_rows` line 1296
    `event['home']` → `KeyError: 'home'`; report exit 1, no `report.html`.
  - `grep "event\['" build_report.py` → only line 1296 uses bracket access
    on `event` in `raw_rows`.
- Status: fixed
- Fix: (6 Dec ~11:15 WAT) `build_report.py:1296` — changed `event['home']` /
  `event['away']` to `event.get('home') or verdict.get('home') or '—'` /
  `event.get('away') or verdict.get('away') or '—'` (raw_rows already receives
  `verdict`, which always carries home/away); applied to goal-dir + run-folder
  copies. Report re-run: exit 0, `report.html` written (23.00 MB, 633 fixtures,
  10 slips, 92,123 inventory rows).
- Verifier: `build_report.py` exit 0, `report.html` present (6 Dec ~11:15 WAT);
  full suite re-run still owed before booking (Rule 26).

### F-222 — book_main_slips.py never staged/re-pinned for 6 Dec; stale 4 Dec md5 pin refuses to book

- Date: 2026-12-06 (~11:30 WAT, found by the board-blocker fix coordinator during the pipeline re-run, booking dry-run)
- Severity: HIGH
- Source: board-blocker fix, pipeline re-run (booking dry-run)
- Claim: `book_main_slips.py` is a day-specific script whose RUN / JOURNAL /
  SLIPS_JSON_MD5 must be re-pinned for each day's run (staging rule,
  `book_main_slips.py:67-72`: "the run agent copies this file into the day's
  run folder and re-pins RUN / JOURNAL / SLIPS_JSON_MD5 for that day … Never
  copy the booker forward from a run folder — sync from here"). The goal-dir
  canonical copy is still pinned to 4 Dec 2026 (RUN `2026-12-04`,
  JOURNAL `booking_2026-12-04_journal.json`, SLIPS_JSON_MD5
  `56f6e3a99a301cda9938dde97202fed5`), and no `book_main_slips.py` exists in
  the 2026-12-06 run folder at all — the 6 Dec staging never happened. The
  dry-run therefore read the goal-dir copy and refused outright: `FATAL:
  slips.json md5 mismatch — refusing to book from an unverified slips file
  (expected 56f6e3a99a301cda9938dde97202fed5)`. The pin is fail-safe by
  design (a stale md5 refuses rather than booking the wrong board), so no
  wrong booking occurred; the blocker is the missing staging step, not the
  pin itself.
- Evidence:
  - Goal-dir pins (`book_main_slips.py:95,115,121`): RUN `2026-12-04`,
    JOURNAL `booking_2026-12-04_journal.json`, SLIPS_JSON_MD5 `56f6e3a…`.
  - `ls 2026-12-06/book_main_slips.py`: no such file.
  - Dry-run output: `FATAL: slips.json md5 mismatch … (expected
    56f6e3a99a301cda9938dde97202fed5)`, exit 1.
  - Current (verified, report-rebuilt) `slips.json` md5:
    `92aac1613c990329e74c03f1d7eac212` (10 slips, 118 legs).
- Status: open
- Fix: (pending) copy the goal-dir canonical booker into the 2026-12-06 run
  folder and re-pin RUN → `2026-12-06`, JOURNAL →
  `booking_2026-12-06_journal.json`, SLIPS_JSON_MD5 → the current verified
  `slips.json` md5 (`92aac1613c990329e74c03f1d7eac212`); re-run dry-run, then
  `--book`. Do NOT edit the goal-dir canonical copy's pins (it stays the
  4 Dec source; the re-pin lives only in the run-folder copy).
- Verifier: (pending) dry-run exit 0, then `--book` mints codes.

### F-223 — Pipeline step 9B (all-fixtures file) never runs; the file has been built only once in 5 days (5 Dec, withheld). No owner, no enforcement, no follow-up when the checklist flags it missing

- Date: 2026-12-06 (~13:44 WAT, found by the parent agent investigating why the 6 Dec all-fixtures file was missing, at Peter's request)
- Severity: HIGH
- Source: parent investigation (run-folder listing, run log, pipeline cron body, checklist)
- Claim: Step 9B of the daily-oracle-pipeline cron body says to build `all_fixtures_<date>.html` after the report (step 9) and before delivery (step 10), syncing `build_fixtures_file.py` from the live files dir into the run folder, then running the 9 verification checks. The file has been built only once in five days: 5 Dec (30M, 18:41 WAT, WITHHELD for 30 phantom fixtures + a stray "stake" word, never delivered as verified). On 2, 3 and 4 Dec it was never built at all. On 6 Dec it was never built because: (a) the pipeline blocked at verification 08:39–08:40 and the coordinator's "remaining work" handoff listed "slips rebuild, booking, --final checklist, report, delivery" — step 9B was NOT in it; (b) the recovery was manual (parent agent) and skipped step 9B; (c) `build_fixtures_file.py` was never synced into the 6 Dec run folder (it only arrived 13:42 WAT via a manual agent). The checklist DOES flag it (rep-fixtures FAIL, 08:39) but the failure rule says the fixtures file "must never block the board", so the failure is recorded and forgotten — there is no follow-up, no retry, and no cron that builds it after the board delivers. Step 9B has no owner and no enforcement; it only runs if the pipeline coordinator remembers it after the report, and it is dropped whenever the pipeline blocks and recovery is manual.
- Evidence:
  - `ls` run folders: `all_fixtures_2026-12-02.html`, `-12-03`, `-12-04`, `-12-06`: No such file. Only 2026-12-05 has one (30M, Dec 5 18:41).
  - `build_fixtures_file.py` in the 2026-12-06 run folder: timestamp Dec 6 13:42 (synced by manual agent 52377277); live files dir version Dec 5 17:08. It was not in the run folder during the pipeline.
  - Run log `run_log_2026-12-06.md` ends 08:40; "Remaining for after a passing verifier + fixed merge weights: slips rebuild, booking, --final checklist, report, delivery." No step 9B.
  - Checklist (non-final) 08:39: "rep-fixtures FAIL — fixtures file missing, board unaffected per 9B."
  - Pipeline cron body step 9B: build after report, before delivery; failure rule "must never block the board".
- Status: open
- Fix: DONE 6 Dec ~13:49 WAT (Peter approved): separate cron `goat-all-fixtures-builder` created (goal-owned, interval 1h, first run Sun 6 Dec 14:01:54 WAT, timeout 3600s). It runs hourly and, for today's date, builds the file only if report.html + codes.json exist and all_fixtures_<date>.html is missing; it syncs the builder + verifier from the live files dir, builds, runs all 9 checks, delivers to main chat + Telegram + WhatsApp on success, and on failure writes all_fixtures_withheld_<date>.json (marker prevents an hourly retry loop) and reports the failing check. OOM caution (never json.load the 877 MB events.json) is in the job body. The job does NOT fix the pipeline's step 9B itself — step 9B remains in the pipeline body, and this job is the safety net that catches it when step 9B is skipped.
- Verifier: (pending) the job builds and delivers all_fixtures_<date>.html (all 9 checks pass) on a future run; until then the fix is not verified.
- VERDICT 7 Dec 2026 ~15:30 WAT (closeout f219-f223-admin slice, evidence in `~/workspace/scratch/goat-closeout-2026-12-07/f219-f223-admin/F223-VERDICT.md`): NOT CLOSED. The hourly job has NEVER built a file: 26 runs since 6 Dec 14:01, every one guard-exited (10x "file already exists" 6 Dec; 4x "board not ready" early 7 Dec; 12x "file exists" 7 Dec 04:01-15:01). The 6 Dec file was built by manual agent 52377277 (~13:53 WAT, 24,541,306 bytes, sha256 `49edda52…`, 9/9 checks PASS, delivered main chat ~13:53, Telegram msg 8 at 13:54, WhatsApp ~13:57) — 15 minutes BEFORE the job's first run (14:01). The 7 Dec file was built by pipeline step 9B (03:45) and rebuilt by the midday pass (12:07) — not by the job. What the job HAS proved: hourly firing + correct guards (26 runs, 0 errors, 0 false builds). Proposed paths (proposals only, for Peter): A) keep the written condition and wait for a real miss; B) controlled drill against a scratch run folder (recommended); C) reworded close condition for Peter to approve. Do NOT force a fire by deleting a delivered file, and do NOT close on the 6/7 Dec builds.
- DECISION 7 Dec 2026 ~18:12 WAT (Peter): wait for a real miss (option A). No drill, no rewording. F-223 stays open until the hourly job builds and delivers a file on a future run.

### F-224 — book_slips_api.py records bound_market_id but never bound_specifier, so run_checklist.py book-verify FAILs every leg with a non-empty specifier

- Date: 2026-12-07 (~02:37 WAT, found by the 7 Dec withheld-board fix coordinator from checklist.json + booking_2026-12-07.json)
- Severity: HIGH
- Source: 7 Dec withheld-board fix (checklist.json book-verify evidence + booking file inspection)
- Claim: The main-run API booker (`book_slips_api.py`, live files dir) records `bound_market_id`, `bound_market`, `bound_outcome` and `bound_odds` on every booked leg, but never records `bound_specifier`. `run_checklist.py` book-verify (C9 triple check, `run_checklist.py:1093-1104`) compares each booked leg's `(bound_market_id, bound_specifier)` against the slip leg's `(market_id, specifier)`; a missing specifier reads as `""`, so every leg whose slip specifier is non-empty FAILs the comparison. The early-pass booker (`book_early_slips.py`) DOES record `bound_specifier` (see `early_booking_journal.json`: `total=1.5`, `""`, `hcp=0.5` on the 3 Overnight legs), so this is a main-run booker recording gap, not a checklist bug.
- Evidence:
  - `python3 -c` count over `~/workspace/daily-runs/2026-12-07/booking_2026-12-07.json`: 67 booked legs, 67 without `bound_specifier`; `grep -c bound_specifier booking_2026-12-07.json` = 0.
  - Checklist book-verify evidence flags EXACTLY the legs with non-empty slip specifiers (all 5 Tier-1 `total=1.5` legs, all `total=0.5`/`total=2.5` team-total legs, `total=3.5`/`total=2.5`/`total=4.5` corners legs, `hcp=-0.5` Al Sadd leg) and flags NONE of the specifier-`""` legs (Match result 10, Halves 10, the `""`-specifier legs inside 1000/20000/Defensible) — the pattern is a perfect match for a missing-specifier record, not for wrong-market bookings.
  - Live-code proof (share-read of each code vs slips.json) by the fix's book-verify agent (report in `~/workspace/scratch/fix-2026-12-07-board/book-verify/REPORT.md`, ~03:55-04:00 WAT, read-only GETs on all 9 unique codes): ZERO live legs mismatch a slip leg on (marketId, specifier, outcome desc); live combined odds equal the recorded totals exactly on every slip. The 46 flagged pairs are precisely the non-empty-specifier legs — a recording gap, not wrong bookings. The one REAL fault found is separate: the market-14 leg (sr:match:73160524, Handicap 3-way "Home (3:0)") has an empty specifier in verdicts.json bookAs, so the booker correctly recorded BOOK_AS_NOT_OFFERED and dropped it from 1000 odds / 20,000 odds / Defensible 10. That fault is a verdicts-data error (specifier never captured for market 14), not a booker binding error.
- Status: fixed
- Fix: LANDED 7 Dec 2026 (sibling staged-fixes agent): branch `feat/f224-booker-bound-specifier` on origin, 2 signed commits (`8272ba9` test, `8eee95d` fix) — `book_slips_api.py` now records `bound_specifier` and `bound_outcome_id` on every booked leg, mirroring `book_early_slips.py`. MERGED 7 Dec 2026 ~17:30 WAT: PR #34 (Closes #14), merge commit `8c1b9b6`, main now `622c76b`; issue #14 closed (verified via API). Branch deleted.
- Verifier: (pending) checklist `--final` book-verify PASS on the repaired 7 Dec board + a fresh share-read proving live codes match slips.json on (marketId, specifier, outcome).

### F-225 — Al Sadd AH leg edge overstated: claimed raw_edge +94.5, re-check puts true edge around -12 to -14; the Goal Verifier kept it

- Date: 2026-12-07 (~03:42 WAT, flagged by the 7 Dec pipeline run; found by the withheld-board fix from slips.json + the pipeline worker report)
- Severity: HIGH
- Source: 7 Dec pipeline worker report + `slips.json` inspection
- Claim: The Asian Handicap leg on sr:match:73836128 (Al Sadd SC v Al Quwa Al Jawiya, market 16, outcome "Away (+0.5)", specifier `hcp=-0.5`, odds 3.1, raw_prob 62.7, raw_edge 94.5, thin_data true) sits on 3 slips (1000 odds, 20,000 odds, Defensible 10). The claimed edge is arithmetically consistent with raw_prob 62.7% (EV edge = 0.627 x (3.1 - 1/0.627) = +94.4), so the error is in the probability, not the edge formula: the model's 62.7% for the away side at +0.5 is roughly double the book-implied ~32% and the re-checked ~28% (true edge -12 to -14 implies P ≈ 0.28). Proven cause (Al Sadd re-derivation, `~/workspace/scratch/fix-2026-12-07-board/al-sadd/REPORT.md`): NOT a sign flip. Season attack data is absent slate-wide (`goals_scored_per_match` occurs 0 times in enrichment_v2.json), so the model's lambda split came from a 5-match halves sample saying the away team scores more; the AH family is priced off the pure, unblended Poisson grid while the 1X2 uses the 50/50 Poisson/book blend — so the fixture simultaneously claims P(home win) 53.6% and P(away not-lose) 62.7%, summing to 116.3%. The Goal Verifier's evidence audit recomputes the same 62.7% from the rationale's cited lambda pair (delta 0.0, SUPPORTED) and never interrogates the inputs; its market-model pass DID catch it (D5 gap +35.0pp, D6 ev_mm -14.2%, verdict MISMATCH) but only labelled it (PASS_LABELLED, would_block false) — see F-229. The Goal Verifier KEPT the leg (verifier_result_2026-12-07.json PASS_LABELLED, 3 swaps elsewhere), so the verifier's AH re-derivation did not catch this class of error.
- Evidence:
  - `slips.json` 1000 odds / 20,000 odds / Defensible 10 legs: eventId sr:match:73836128, market_id 16, specifier `hcp=-0.5`, outcome "Away (+0.5)", odds 3.1, raw_edge 94.5, raw_prob 62.7, thin_data true.
  - Pipeline worker report 7 Dec 03:42 WAT: "Al Sadd AH leg on 3 slips has true EV ≈ -12 to -14 pts (claimed +94.5) — verifier kept it".
  - Full re-derivation (step-by-step arithmetic + replacement leg) in `~/workspace/scratch/fix-2026-12-07-board/al-sadd/REPORT.md` (fix's Al Sadd agent).
- Status: fixed
- Fix: DECIDED 7 Dec ~04:05 WAT (Al Sadd re-derivation): NO same-fixture replacement exists — every alternative line goes negative once corrected (best of the rest -4 to -7). Remove the leg from all 3 slips; the fixture becomes NO_BET (data_void — season attack data absent, lambda from a 5-match halves sample contradicted by the book and all 5 previews). Rebuild 1000 odds from the Tier-5 pool (removal alone drops it to 394.33, below its 800-1250 band); 20,000 odds books short at 9-10 legs; Defensible 10 takes a 10th leg from the pool. Re-book the 3 slips with --force; old codes ZT8T8Q / HVARAM / Y66BM2 are superseded, never-to-use. Live-code follow-ups (staged for the parent, branch/PR): the AH pricer must use the same blended basis as the 1X2 (invariant P(home win) + P(away not-lose) = 100% per fixture); the verifier's blended-basis check must cover AH, not just DNB/DC/handicap-3way. LANDED + MERGED 7 Dec 2026 ~17:28 WAT: PR #37 (Closes #20, #23), merge commit `ffa3578`, main now `622c76b`; issue #20 closed (verified via API). The blended-basis AH pricer (`goat_pricing.py` `resolve_blended_lambdas`) is now on main; the 7 Dec full-suite verification on the new main shows no new failures.
- Verifier: (pending) replacement legs re-derived with sane edges; checklist --final exit 0; Goal Verifier PASS on the rebuilt board.

### F-226 — Analysis batches 4/5/6 (+ early) never write the cut-family keys, so 13 fixtures offer cards/shots/fouls/offsides but never price it

- Date: 2026-12-07 (~04:05 WAT, found by the withheld-board fix's checklist-items agent re-running run_checklist.py an-checklist logic)
- Severity: HIGH
- Source: 7 Dec withheld-board fix (checklist-items agent REPORT.md + EDITS.json)
- Claim: `analyse_batch4.py` `build_families` FAM_KEYS excludes both cut families and never writes them; same in `build_batch5.py`, `analyze_batch6.py`, `build_early_analysis.py`. Batches 1-3 always write both keys. The 13 affected verdicts (early 2, batch 4: 4, batch 5: 2, batch 6: 5) all have full 5-match `non_goal_rates`, so the correct record is evaluated-not-selected with a reason, exactly as the 48 passing verdicts do. `asian_totals` is not flaggable anywhere (0/98 events offer an Asian Total market).
- Evidence:
  - `run_checklist.py` ~683-726: gap = offered - set(evaluated_families); evidence shows first 3 only (`missing_cov[:3]`). Re-running its exact logic finds 13 gaps: sr:match:77358556, sr:match:77357952, sr:match:72723360, sr:match:72936174, sr:match:71945464, sr:match:72477658, sr:match:71925130, sr:match:72388138, sr:match:71945448, sr:match:72037484, sr:match:72478762, sr:match:75574848, sr:match:72531036.
  - Method validated: recomputing sibling sr:match:70381774 reproduces its recorded reason character-for-character.
  - Exact per-fixture rates + edit spec in `~/workspace/scratch/fix-2026-12-07-board/checklist-items/EDITS.json` (`cards_verdicts`).
- Status: fixed
- Fix: (board) add the evaluated-not-selected entry to all 13 verdicts. (Live code) LANDED 7 Dec 2026 (closeout coordinator, branch `closeout/f226` on origin, 3 signed commits: `68de159` the four drivers, `b601890` golden_check + convert_families canonical 18 keys, `c950249` tests): batch 4/5/6 + early now write both cut-family keys as evaluated-not-selected (selected false, combined_score 0.0, reason recorded), mirroring batches 1-3. PR spec prepared for browser creation (head `closeout/f226`, Closes #15); merges AFTER PR #32 (decisions) — main's `_best_pick` still flags cut families until #32 lands. Targeted tests 31/31 pass (`test_f226_cut_family_keys` 6 new + `test_fix_dec5_engine` 25). Golden check on the 2 Dec folder (log `~/workspace/scratch/goat-closeout-2026-12-07/coordinator/f226-golden.log`): all 4 drivers rc=0, 93 verdicts, 18-key shape passes, score_mismatches=0, fix9_pass=0 — the 93 fix-9 problems are ALL the known F-228 cut-family complaint, which #32 fixes. D-71 (10 Dec 2026) verified the fix on main + live: all four drivers write the cut key (repo: batch4 FAM_KEYS + write, batch5 FAM_KEYS + write, batch6 FAMS + write, early write; live: same in all four files), tests/test_f226_cut_family_keys.py 7/7 on main, and the checklist's own gap logic re-run read-only shows 0 cut-family gaps on the repaired 7 Dec board (110 verdicts; all 13 named fixtures carry the key, selected False, last-5-rates reason) and 0 on the 10 Dec board (100 verdicts). Note: the same re-run shows clean_sheet-only gaps (98 on 7 Dec, 88 on 10 Dec) — the clean_sheet family landed after both boards were built (D-27, merged 10 Dec evening); not an F-226 gap.
- Verifier: VERIFIED 10 Dec 2026 (D-71): the checklist's own gap logic (offered - evaluated_families) re-run read-only gives 0 cut-family gaps on the repaired 7 Dec board (110 verdicts) and 0 on the 10 Dec board (100 verdicts). Full an-checklist PASS is not claimed: clean_sheet gaps remain on both boards because the family landed after they were built.

### F-227 — Story classifier substring-matches "junior" in "Boca Juniors", misclassifying a senior fixture as development

- Date: 2026-12-07 (~04:05 WAT, found by the withheld-board fix's checklist-items agent)
- Severity: MEDIUM
- Source: 7 Dec withheld-board fix (checklist-items agent REPORT.md)
- Claim: `classify_fixture` substring-matches the dev marker "junior" in the team name "Boca Juniors", so sr:match:77358556 (CA Rosario Central v Boca Juniors, Primera LPF) is classified development with routing senior_eligible=false. The fixture is genuinely senior. The fix is a routing correction, not a leg removal.
- Evidence:
  - `story_verdicts.json` /verdicts/18 (sr:match:77358556): classification `{"class": "development", "reason": "development/reserve/youth marker in competition or team name"}`, routing `{"senior_eligible": false, "slips": ["Non-senior"]}`.
  - `story_validator.check_story_rules` V-N1 fails any leg whose story routing.senior_eligible is false in any slip except one literally named "non-senior"; evidence shows first 5 only (`s_fails[:5]`), so this 7th failure was hidden (st-story-rules is 7 failures, not 5).
- Status: fixed
- Fix: LANDED 7 Dec 2026 (sibling staged-fixes agent): branch `feat/f227-classifier-whole-word-level` on origin, 3 signed commits (`3c37a1b` whole-word dev-marker matching, `8ba578e` team-name-aware level derivation, `ef15a5f` regressions incl. Boca Juniors senior + U21 level). MERGED 7 Dec 2026 ~17:21 WAT: PR #35 (Closes #17), merge commit `d63bc46`, main now `622c76b`; issue #17 closed (verified via API). Branch deleted.
- Verifier: (pending) checklist --final st-story-rules PASS on the repaired 7 Dec board.

### F-228 — Checklist and goat_merge contradict each other on cut families

- Date: 2026-12-07 (~04:05 WAT, found by the withheld-board fix's checklist-items agent)
- Severity: MEDIUM
- Source: 7 Dec withheld-board fix (checklist-items agent REPORT.md)
- Claim: The checklist REQUIRES a cut family (cards_shots_fouls_offsides) to be recorded when offered (an-checklist gap = offered - evaluated_families), while `goat_merge.normalise_board` FORBIDS recording it (`merge_main_report.json` already has 48 cut-family problems; merge exits 1 on them). The 7 Dec fix follows the checklist (the delivery-blocking gate). The contradiction needs a ruling: either the merge rule is wrong (the family must be recorded evaluated-not-selected) or the checklist rule is wrong (cut families must not be recorded).
- Evidence:
  - `run_checklist.py` ~683-726 (gap logic) vs `goat_merge.normalise_board` (48 cut-family problems in `merge_main_report.json`, merge exit 1).
- Status: open
- Fix: RULED 7 Dec 2026 (closeout decisions slice, PR #32 `closeout/decisions`, 4 signed commits, branch pushed to origin): CHECKLIST WINS. Cut families must be RECORDED evaluated-not-selected when the book offers them; the whitelist bans only the SELECTION. `goat_merge._best_pick` conflated "may not be selected" with "may not be recorded" — fixed so a cut key in `evaluated_families` (selected false, combined_score 0.0, reason recorded) is accepted, while a cut family as `market_family` stays a problem. Cut-family problems on the 7 Dec verdicts: 64 → 0. The sibling staged-fixes agent's F-226/F-229 work was built on this ruling. Merge pending (browser); PR #32 merges after the run-folder-tests PR (it fixes tests #32 fails on).
- Verifier: (pending) a run where merge and checklist agree on cut-family recording — the decisions slice verified 0 problems over the 7 Dec verdicts on its branch; independent re-check owed after merge.

### F-229 — Goal Verifier market-model MISMATCH never blocks: it caught the Al Sadd leg (D5 +35pp, D6 -14.2%) and only labelled it

- Date: 2026-12-07 (~04:05 WAT, found by the withheld-board fix's Al Sadd agent)
- Severity: HIGH
- Source: 7 Dec withheld-board fix (Al Sadd agent REPORT.md §6)
- Claim: The verifier has two paths that disagreed on the Al Sadd leg. The evidence audit resolved lambdas from the rationale's cited pair (1.50/1.53) and recomputed the same 62.7% (delta 0.0, SUPPORTED), never interrogating the inputs; the blended-basis check covers DNB/DC/handicap-3way only, not AH, and the independence payload was missing (NO_INDEPENDENCE_PAYLOAD). The separate market-model pass returned MISMATCH (D5: analysis probability 62.7% vs p_mm 27.7%, gap +35.0pp > 8pp; D6: ev_mm -14.2% < floor -3.0%; D4: re-derived combined score 54.8 vs recorded 71.6) — but the overall verdict is PASS_LABELLED with would_block false. Mismatches only label legs; nothing swaps or removes them.
- Evidence:
  - `verifier_result_2026-12-07.json` legs[85]: verdict MISMATCH, "disagrees on D10, D4, D5, D6", p_mm 0.2768, ev_mm -0.142, devig "power", p_mm_lambdas (2.64, 1.00); overall PASS_LABELLED, would_block false.
  - `goal_verifier_evidence.py::resolve_lambdas` (rationale pair first), `_parse_1x2_triple` (blended basis for DNB/DC/3-way only).
- Status: open
- Fix: PARTLY LANDED + MERGED 7 Dec 2026 (sibling staged-fixes agent): commits 1+2 on branch `feat/f229-verifier-market-model-blocks` — `b7fce00` resolve_lambdas prefers lambda_total + Skellam inversion of the blended 1X2 over the rationale pair; `7db009f` blended-basis priced-lines check covers Asian Handicap. MERGED 7 Dec 2026 ~17:31 WAT: PR #36 (Closes #19), merge commit `9c63697`, main now `622c76b`; issue #19 closed (verified via API). Branch deleted. The early-pass re-audit stop half of the planned commit 3 was landed separately via PR #37 (merge-early / F-225-F-230: the main-run verifier skips already-booked early-pass legs). COMMIT 3 RULING (coordinator, 7 Dec 2026): the "+35pp force swap/remove" half is NOT IMPLEMENTED. Reasons: (1) commits 1+2 already close the structural gap — the evidence audit now recomputes an Al Sadd-type AH leg off the blended basis, so it audits NOT_SUPPORTED (delta >= 10) and clause (A) of the exact NE32 swap rule fires through the existing path; a separate market-model trigger is redundant. (2) A forced swap would have been wrong on the very case that motivated it: every sibling line on Al Sadd inherits the same inflated inputs, and the Al Sadd report's own recommendation was removal with NO replacement — but the verifier never removes a leg, so a forced swap would have booked a bad leg. (3) A market-model gap is a model disagreement, the same class as C1 MISMATCH, which is explicitly NOT a swap trigger (coordinator rule, 2 Dec 2026, instability); escalating a label to a forced swap would rewrite the NE32 exact swap rule Peter decided 2 Dec 2026. If Peter wants a harder block, the options are his: (a) make a >=35pp D5 gap a WITHHELD trigger at the board level (not a swap), or (b) add a market-model clause-(A) trigger to the NE32 rule — both change Peter-decided behaviour and need his explicit call.
- Verifier: (pending) a re-run where a D5/D6 mismatch of this size blocks or swaps the leg.

### F-230 — Season attack data absent slate-wide: goals_scored_per_match occurs 0 times in enrichment_v2.json

- Date: 2026-12-07 (~04:05 WAT, found by the withheld-board fix's Al Sadd agent)
- Severity: HIGH
- Source: 7 Dec withheld-board fix (Al Sadd agent REPORT.md §3, §8.1)
- Claim: `lam_side()` needs `goals_scored_per_match` from the enrichment `attacking` block. That key occurs 0 times in the whole `enrichment_v2.json` — the season attack input is missing slate-wide, not just for the Al Sadd fixture. So every fixture's season lambda was None and the split fell back to halves-only data (n = 5). Whether the enrich step never wrote the key or the gismo call never returned it is a separate diagnosis; the effect is proven on the Al Sadd fixture (lambda 1.50/1.53 from halves only, contradicted by the book and all 5 previews).
- Evidence:
  - `enrichment_v2.json` grep: 0 occurrences of `goals_scored_per_match`.
  - Al Sadd derivation: halves n=5 (Al Sadd for 0.4/match, against 1.6; Al Quwa for 1.4, against 2.0) -> lambda (1.50, 1.53) after book-total + preview-xG blends; pure Poisson grid gives P(away +0.5) 62.7% vs the book's 28.5%.
- Status: fixed
- Fix: DIAGNOSED + FIXED 7 Dec 2026 (closeout enrich-v2 slice, PR #21 `closeout/enrich-v2`, 6 signed commits, branch pushed to origin): root cause proven — the gismo call was fine; the enrichment WRITER never wrote `goals_scored_per_match` (the attacking block wrote xg/npxg/psxg/big_chances/field_tilt/ppda/set_piece_xg/progressive_passes but not the goals key). Fix mirrors `goals_conceded_per_match` exactly, in `enrich_v2.py` + `early_enrich_v2.py`. Dry run (2 fixtures, staging): exit 0 in 26 s; key present 4/4 team-slots. Gate check 8 `season_attack_coverage` added; gate matrix 10/10 PASS. Pre-existing gap found, not fixed by the slice: the real 7 Dec folder fails the gate even earlier on fixture match (101 enrichment records for 102 events; `sr:match:76911478` missing). MERGED 7 Dec 2026 ~17:28 WAT as part of PR #37 (Closes #20, #23), merge commit `ffa3578`, main now `622c76b`; issue #23 closed (verified via API). Cron edits are NOT in PR #37 by design — the gate step wiring (draft in `docs/enrich-v2-gate-cron-step.md`) and enabling the watchdog cron are coordinator steps after merge.
- Verifier: (pending) a run where `goals_scored_per_match` is present for the fixtures that need it — the slice verified 4/4 team-slots on a staging dry run; independent re-check owed after merge (live enrichment run + gate check 8).

### F-231 — acceptance.py reports FAIL on a good board: three false-FAIL modes (suite known failure, DNB-mutant inapplicability, checklist-final missing booking/verifier)

- Date: 2026-12-07 (~05:13 WAT, found by the parent's acceptance run + repro)
- Severity: MEDIUM
- Source: acceptance.py run on the delivered 7 Dec board (05:02 WAT) + mutant_repro.py
- Claim: acceptance.py FAILs on a board whose own gates are green, in three ways. (1) Suite: requires exit 0 with no exemption for the 1 known pre-existing Livescore failure (test_morning_empty_shell_future_kickoff_is_not_yet_published). (2) Mutant-red: build_mutant_board raises ValueError when the board has no in-slip DNB SELECTION — today's board has 0 DNB selections among 106, so the mutant cannot be built and the step FAILs without the validator ever being tested. (3) Checklist-final: the temp copy is run without --booking (acceptance defaults --booking to booking.json, but the run folder's file is booking_2026-12-07.json, so it is neither copied nor passed) and without --verifier, so book-verify and verifier-dependent checks fail/pend; the live checklist with full inputs is 24 PASS, 0 FAIL.
- Evidence:
  - acceptance.py run 05:02 WAT: ACCEPTANCE: FAIL — suite, mutant-red, checklist-final; temp-copy checklist counts 13 PASS, 2 FAIL, 5 PENDING, 5 N/A.
  - mutant_repro.py (~/workspace/scratch/fix-2026-12-07-board/mutant_repro.py + mutant_repro_2026-12-07.log): ValueError mutant: no in-slip Draw No Bet SELECTION found; independent check: 0 DNB selections on the board, 27 in-slip eventIds.
  - Live checklist.json: 24 PASS, 0 FAIL, 3 WARN, 1 N/A, 0 PENDING (validator exit 0, verifier PASS_LABELLED).
- Status: open
- Fix: LANDED 7 Dec 2026 (coordinator, from the acceptance slice's complete fix design): branch `closeout/acceptance`, 4 signed commits (`8ed5007` suite exemption, `ad5e709` DNB UNCOVERED, `536978c` checklist wiring, `f081070` regression tests), pushed to origin. (1) `KNOWN_SUITE_FAILURES` + `parse_suite_failures` + `suite_step_ok`: step 2 exempts the exact known test id only; a crash/timeout/other failure still FAILs. (2) `build_mutant_board` reports DNB (and Under) as UNCOVERED when the board lacks the shape; raises only when neither exists; step 4 requires each kill only when built. (3) `--verifier` arg + booking/verifier filename resolution (explicit wins, else dated names) + pass-through to the temp-copy checklist. (4) Regression tests (`test_item3_acceptance` 19/19 pass). PR spec prepared for browser creation (merge queue).
- Verifier: (pending) an acceptance run on a good board that passes, or flags only a real defect. HONEST PARTIAL 7 Dec ~16:00 WAT (log `~/workspace/scratch/goat-closeout-2026-12-07/acceptance/verify_2026-12-07.log`, exit 1): mutant-red PASS (DNB UNCOVERED as designed, Under killed R17, R11/R21 killed) and the checklist command now carries `--booking booking_2026-12-07.json --verifier verifier_result_2026-12-07.json` (mode 3 wiring correct). What still FAILs is pre-existing clone-vs-live drift, NOT F-231: suite 14 failures + 17 errors in a bare clone (run-folder gap + golden-master corpus drift) and checklist-final rep-build (stale morning report vs post-midday verdicts) — both addressed by the run-folder-tests PR + live-sync PR. ACCEPTANCE: PASS needs a re-run on the merged tree; do NOT claim it until that re-run passes.

### F-232 — Midday value gate mis-fires DROP on DC / 1UP / Tier 1 non-pick legs (3 false alarms 7 Dec; same defect as 6 Dec Asteras)

- Date: 2026-12-07 (~12:52–13:05 WAT, midday refresh value-gate runs)
- Severity: MEDIUM
- Source: midday/value_gate_7dec.py (adapted from value_gate_6dec.py), first run on the delivered 7 Dec board
- Claim: the v4 gate's live-edge computation is wrong in four ways. (1) Double Chance legs: the EV branch uses the verdict's p_win, which for 2nd-Half DC legs is the underlying half win probability (e.g. 0.485), not the DC outcome probability — so live_edge is hugely negative even when the price has not moved (Mirandes 1.51 → 1.51, gate live_edge −26.8 vs booking +21.8). (2) 1X2-1UP legs (market 60200): the booking edge is implied-basis but the gate applies the EV formula with p_win, contradicting the booking edge even at unchanged odds (Al Qadsiah 1.15 → 1.18, gate −12.0 vs true +13.6). (3) Tier 1 non-pick legs: a leg whose market differs from the verdict's pick (e.g. an Over 1.5 leg on a fixture whose pick is Over 2.5) borrows the pick's raw_edge as its booking edge (Al Wasl Over 1.5 borrowed +6.4; its true booking edge is −4.3). (4) Implied-basis legs: live_edge computed as raw_prob×100 − live_implied although raw_prob is already a percent (Bnei Yehuda live_edge 7976.1; true −3.3). A fifth defect in the same area: margin-removing over the three overlapping DC outcomes gives a meaningless live implied (Sepsi 36.5%); the correct live implied for a DC outcome comes from the 1X2 market (P(X2) = 1 − P(Home 2H)).
- Evidence:
  - First run `midday/value_gate.json.first-run.bak` (drop=3: Mirandes, Karagumruk, Al Qadsiah) + `midday/midday_flags.json.first-run.bak`.
  - Second run `midday/value_gate.json.second-run.bak` (drop=2: Al Wasl, Sepsi — the DC/1UP fixes unmasked the Tier 1 borrowing + DC-implied defects).
  - Final run `midday/value_gate.json` (drop=0, flag=0, below_gate=4, kicked_off=6, pending=0).
  - Re-derivations (all from the morning + midday S4 raw files in the run folder): Mirandes EV with P=raw_prob 80.7% at 1.51 = +21.9; Karagumruk +13.2 at 1.53; Al Qadsiah implied-basis 74.8 − 61.2 = +13.6; Sepsi via 2H 1X2 market 83 (Home prob 0.258063 midday vs 0.276391 morning) → live edge +4.9; Al Wasl Over 1.5 via morning S4 prob 0.8531 → booking edge −4.3 (below gate, no action).
  - Same defect fired on 6 Dec (Asteras Tripolis 2nd Half DC, gate −44.4 vs true ≈ +24, price move only −4.2%) and was recorded in the 6 Dec midday memory entry but never registered — this entry covers both days.
- Evidence doc: `~/workspace/daily-runs/2026-12-07/evidence/evidence_value_gate_false_drops_2026-12-07.md`
- Status: fixed
- Fix: value_gate_7dec.py — (a) DC EV-basis legs use P=raw_prob/100; (b) 1UP legs use the implied basis; (c) implied-basis legs use raw_prob − live_implied (percent, no ×100); (d) DC implied-basis legs derive the live implied from the 1X2 market (83 for 2H DC, 1 for FT DC); (e) booking-edge fallback borrows the verdict's edge only when the leg IS the verdict's pick, else computes it from the morning S4 probability fields (SportyBet's own margin-removed probabilities) or leaves it unknown (booked_below_gate). MERGED 7 Dec 2026 ~17:34 WAT: PR #40 (Closes #28), merge commit `622c76b` (the merge that moved main to `622c76b`); issue #28 closed (verified via API). The canonical fix (`files/midday_value_gate.py`, 23 regression tests) is now in the repo. Live-files follow-up still open: the midday-refresh cron step 4 must be wired to call `midday_value_gate.py` (the live goal-files gate script is the run-folder copy, not the canonical file) — a coordinator step, not a code change.
- Verifier: (pending) a midday gate run on a board with DC/1UP/Tier 1 legs that reports 0 false DROP; regression test with the 7 Dec midday_odds.json fixture set.

### F-233 — Pick-level specifier never captured for some markets: market-14 legs carry specifier "" so the exact bind can never match; same shape on halves/both_halves picks

- Date: 2026-12-08 (~06:40 WAT, found by the 06:25 WITHHELD watcher from the live share-read of all 8 codes + a verdicts.json scan)
- Severity: HIGH
- Source: 8 Dec withheld-board fix (live share-read `~/workspace/scratch/fix-2026-12-08/book-verify/` + verdicts.json scan)
- Claim: The analysis records the specifier in the selected family's `best_line` but drops it at the pick level (top-level `specifier` + `bookAs.specifier`) for some markets. (1) Market 14 (Handicap 3-way): 10 verdicts carry specifier "" — the market has 5 specifier variants (hcp=0:1, 1:0, 2:0, 3:0, 4:0 per the 7 Dec live E2 read), so an exact bind on (market name + "" + outcome) can never match. 2 of the 10 are on slips (Macclesfield FC v Marine FC and Hereford FC v Buxton FC, both Away (0:2)) and were dropped BOOK_AS_NOT_OFFERED on 1000 odds / 20,000 odds / Defensible 10 (9 dropped leg-instances). (2) Halves/both_halves: 7 verdicts carry "" at pick level while the selected family's best_line records the specifier (6x halves total=0.5, 1x both_halves total=1.5). Only the both_halves one is on a slip (Atletico Madrid W v CD Tenerife, market 59) — and the live ticket proves it booked as total=1.5, so the slip/bookAs record was wrong, not the booking. Same root-cause class as the 7 Dec market-14 leg (sr:match:73160524, recorded inside F-224's evidence, never given its own number and never fixed in live code).
- Evidence:
  - Live share-read 8 Dec ~06:50 WAT (`book-verify/verdicts.json` + `comparison_detail.txt`): 74/75 booked legs MATCH live on (marketId, specifier, outcome desc); the 1 mismatch is sr:match:72523578 (live market 59 specifier total=1.5 outcome No vs slip specifier "").
  - verdicts.json scan: 10 market-14 empty-specifier verdicts (77192578 Bradford v Nottm Forest U21 Away (0:3); 72340132 Millwall v Sheffield Utd Away (0:2); 72740910 Aldershot v Altrincham Away (0:1); 72740924 Southend v Boston Away (0:3); 72759564 Bedford v Oxford City Home (2:0); 72759570 Harborough v Kings Lynn Away (0:2); 72759574 Hereford v Buxton Away (0:2); 72759576 Macclesfield v Marine Away (0:2); 72759582 Spalding v Radcliffe Away (0:2); 72759586 Worksop v Darlington Away (0:2)).
  - events.json inventory for 72759574/72759576: market 14 offered in variants (0:1), (0:2), (1:0) with the Away (0:2) outcome present — the outcome exists, the verdict records no specifier for it. The E2 specifier form hcp=0:2 follows the 7 Dec mapping (Home (3:0) -> hcp=3:0, verified by live E2 read then); no live E2 read was done for these two fixtures in this window.
  - booking_2026-12-08.json: 9 dropped leg-instances, all BOOK_AS_NOT_OFFERED (the 3 unique Handicap legs x 3 slips each); slip-merge and book-buffer PASS (drops accounted).
  - Validator R26 catch: after the 72523578 slip-leg + bookAs correction, validate_board.py failed R26 because the verdict TOP-LEVEL specifier was still "" — the validator compares the slip leg triple against the top-level pick fields, not bookAs. Fixed by correcting the top-level specifier too; validator then exit 0.
- Evidence doc: `~/workspace/daily-runs/2026-12-08/evidence/evidence_empty_specifier_2026-12-08.md`
- Status: fixed
- Fix: (board) sr:match:72523578 corrected to total=1.5 in the slip leg + verdict top-level specifier + bookAs + booking bound_specifier (live-verified). The 2 market-14 slip legs NOT corrected: they stay dropped and accounted; correcting without re-booking changes no gate and the watcher may not mint codes — re-book needs Peter's call. (Live code) capture the specifier at pick level for market 14 + halves/both_halves (copy the family best_line specifier into the pick/bookAs); regression test: 0 verdicts with an empty pick-level specifier where the selected family's best_line specifier is non-empty. R26 already enforces slip-leg/verdict consistency — the gap is that the analysis writes "" upstream. D-71 (10 Dec 2026): the candidate-level root cause was a live-only fix — live build_batch5.py already derived f"hcp={hx}:{ax}" (10 Dec recurrence fix); back-ported to the repo (build_batch5.py:855, one line + comment) with regression tests tests/test_d71_f233_specifier.py 4/4 (subprocess stub run of the real 10 Dec batch 5: all 66 handicap_3way candidates carry hcp=X:Y incl. hcp=0:2 and hcp=1:0; 77531726 verdict specifier/bookAs/best_line all hcp=0:1; line-free markets keep ""). The test fails 3/4 with the fix reverted (fail-then-pass proven). The merge-level gated copy (capture_pick_specifier) was already in repo + live with tests (TestF233SpecifierCapture). The delivered 10 Dec verdicts.json carries 77531726 with specifier hcp=0:1 at top level and bookAs (live fix working end to end).
- Verifier: VERIFIED 10 Dec 2026 (D-71): subprocess stub run of the real 10 Dec batch 5 gives 0 handicap_3way candidates with an empty specifier (66/66 carry hcp=X:Y); delivered 10 Dec verdicts.json shows 77531726 with hcp=0:1. The 2 uncorrected 8 Dec market-14 slip legs remain dropped-and-accounted history (re-book needs Peter's call, unchanged).

- Recurrence (10 Dec 2026): sr:match:77531726 (AL Mosul v Ghaz Al-Shamal, Handicap Away (0:1), on the Lottery slip PGVJEZ) — the verdict's top-level specifier, `bookAs.specifier`, AND the handicap_3way `best_line.specifier` are ALL "" (the best_line carries no specifier to copy, so the recorded "copy the best_line specifier" fix does not apply here). Root cause in code: `build_batch5.py:778` hardcodes `""` as the specifier when building the handicap_3way candidate (`add(cand("handicap_3way", "Handicap", "", k, v, ...))`) — the outcome key `k` is "Away (0:1)" and the market desc line (`hx:ax`, already parsed at lines 740-743) is never carried into the candidate. The booker bound the CORRECT market (id 14) using the live specifier "hcp=0:1" (odds 1.44 live vs 1.54 analysed), so the booking is right and the verdict is wrong; the checklist's strict (marketId, specifier, outcome) triple correctly fails. Fix (live code): derive the specifier at candidate construction — `f"hcp={hx}:{ax}"` from the already-parsed desc line — in `build_batch5.py:778`. Only build_batch5 builds handicap_3way candidates (no `cand("handicap_3way", …)` in batches 1-3 or 6), so this is the single fix site. The sibling halves pick sr:match:76638946 (2nd Half - Double Chance, specifier "") is NOT a recurrence: market 85 is line-free, the booker bound "" and the triple matches. (Board) the 10 Dec batch-5 re-run + merge carries "hcp=0:1" into the verdict (top-level + bookAs + best_line) and the slip leg, so book-verify's triple passes.

### F-234 — Grader cannot parse result-and-totals outcomes: 'Yes' and double-chance sides (13 legs unscored on 7 Dec)

- Date: 2026-12-08 (found 8 Dec ~08:10 WAT by the main agent from the 7 Dec morning-scoring strip)
- Severity: HIGH
- Source: 7 Dec morning scoring, `~/workspace/daily-runs/2026-12-07/postmortem_2026-12-07.json` `unscored.not_gradeable_breakdown`
- Claim: The grader's result-and-totals parser only handles a plain side AND total. 13 finished legs stay unscored: 10 with outcome 'Yes' (the parser needs a side and a total and 'Yes' supplies neither), and 3 with double-chance sides — 'Draw/Away & Over 1.5', 'Home/Away & Over 1.5', 'Home/Draw & Over 1.5' (the parser does not recognise a double-chance side combined with a total).
- Evidence: postmortem_2026-12-07.json: not_gradeable 43; the breakdown lists exactly these 13. The 7 Dec board was scored 8 Dec 06:43 WAT (morning scoring, exit 0); the 13 legs stay unscored, never guessed.
- Status: open
- Fix: extend the result-and-totals parser to (a) resolve 'Yes' outcomes against the market's stated combo (from the market name/specifier — investigate first; do not guess the combo), and (b) accept double-chance sides (1X/12/X2) combined with a total. Regression tests: one per outcome shape above, grading against known final scores.
- Verifier: (pending) a re-score of the 7 Dec board in which these 13 legs grade (or are individually shown ungradeable for a stated reason, not a parser gap).

### F-235 — No grading rule for handicap_3way (8 legs unscored on 7 Dec)

- Date: 2026-12-08 (found 8 Dec ~08:10 WAT by the main agent from the 7 Dec morning-scoring strip)
- Severity: HIGH
- Source: 7 Dec morning scoring, `~/workspace/daily-runs/2026-12-07/postmortem_2026-12-07.json` `unscored.not_gradeable_breakdown`
- Claim: The grader has no rule for market_family 'handicap_3way' (3-way handicap, market 14). 8 finished legs stay unscored. (F-126 covers the family's offered-rate measurement, not grading; F-233 covers the missing specifier on the same market — this finding is the missing grading rule itself, which bites even when the specifier is present.)
- Evidence: postmortem_2026-12-07.json: not_gradeable 43; the breakdown lists: "8 unknown market_family: 'handicap_3way'".
- Status: open
- Fix: write the grading rule — apply the handicap to the final scoreline and compare against the outcome side (Home/Draw/Away). Regression tests against known scores, including the hcp variants in the 7 Dec inventory.
- Verifier: (pending) a re-score of the 7 Dec board in which these 8 legs grade.

### F-236 — No grading rule for excluded_number_of_goals (1 leg unscored on 7 Dec)

- Date: 2026-12-08 (found 8 Dec ~08:10 WAT by the main agent from the 7 Dec morning-scoring strip)
- Severity: MEDIUM
- Source: 7 Dec morning scoring, `~/workspace/daily-runs/2026-12-07/postmortem_2026-12-07.json` `unscored.not_gradeable_breakdown`
- Claim: The grader has no rule for market_family 'excluded_number_of_goals' (Excluded Goals family). 1 finished leg stays unscored. (The gates-excluded closeout item covers recognising the family in merge, not grading it.)
- Evidence: postmortem_2026-12-07.json: not_gradeable 43; the breakdown lists: "1 unknown market_family: 'excluded_number_of_goals'".
- Status: open
- Fix: write the grading rule for the family (define won/lost/push from the final score per the family's meaning; read the market definition first, do not guess).
- Verifier: (pending) a re-score of the 7 Dec board in which this leg grades.

### F-237 — No grading rule for sh_over5 / fh_over5 (2 legs unscored on 7 Dec)

- Date: 2026-12-08 (found 8 Dec ~08:10 WAT by the main agent from the 7 Dec morning-scoring strip)
- Severity: MEDIUM
- Source: 7 Dec morning scoring, `~/workspace/daily-runs/2026-12-07/postmortem_2026-12-07.json` `unscored.not_gradeable_breakdown`
- Claim: The grader has no rule for market types 'sh_over5' (second-half over 5) and 'fh_over5' (first-half over 5). 2 finished legs stay unscored.
- Evidence: postmortem_2026-12-07.json: not_gradeable 43; the breakdown lists: "1 market type 'sh_over5' has no grading rule; 1 market type 'fh_over5' has no grading rule".
- Status: open
- Fix: write the grading rules — compare the half's goals against the total. Regression tests against known half-time/full-time scores.
- Verifier: (pending) a re-score of the 7 Dec board in which these 2 legs grade.

### F-238 — Results fetch never covers early-pass fixtures, and no day is ever re-scored (10 no-result legs on 7 Dec stay unscored forever)

- Date: 2026-12-08 (found 8 Dec ~08:25 WAT by the grading-gaps coordinator's no-result investigation; registered by the main agent)
- Severity: HIGH
- Source: 7 Dec morning scoring, `~/workspace/daily-runs/2026-12-07/postmortem_2026-12-07.json` `unscored.no_result` (10) + evidence in `~/workspace/scratch/grading-gaps-2026-12-08/EVIDENCE.md` Part 5
- Claim: The results fetch input is `events.json` only, and the acquisition step drops already-kicked-off fixtures into the early pass — so the 9 early-pass fixtures are never in any fetch input, and no retry can ever reach them. Separately, no past day was ever re-scored, so a leg with no result at scoring time stays unscored forever. This is systematic, not timing: the 9 finished ~28h before the scoring fetch and 6 were already "Ended" in the feed by midday 7 Dec.
- Evidence:
  - `results_fetch.py:760`: `events_path = args.events_file or os.path.join(args.run_dir, "events.json")` — reads only events.json; the 9 exist only in `early_events.json` / `verdicts.json`. `raw/gismo_results/` has zero cache files for any of the 9.
  - `acquire.py:373`: `EARLY_IDS = {r["eventId"] for r in today if r.get("early_pass_done")}`; line 387 excludes them from the fresh sweep.
  - `sweep_summary.json:21` documents the drop verbatim: "-9 already kicked off (all 9 in early-pass verdicts, early-pass owned)".
  - No `*rescored*` files anywhere in `daily-runs/`, no "rescor" in any run log; every day's scoring files written once, never modified. 6 Dec precedent: no_result 24, never revisited. Only scoring jobs are morning scoring (yesterday only) and nightly scorecard (today so far) — nothing revisits an older day.
  - The exception proves the shape: Molynes v Humble Lions was filled by the feed between the 01:07 and 06:42 WAT fetches — a same-morning progressive retry of a fixture *in* the input list. The 9 were never in the list.
  - Mardin 1969 Spor v Sariyer SK (sr:match:72735964) is a different case: attempted 3 times, the feed returned no played result each time; genuinely postponed is NOT established by any file (fetcher VOID RULE) — needs a postponed-vs-feed-gap check, not a re-fetch.
- Status: open
- Fix: (a) fetch from the merged `verdicts.json` list (or `events.json` + `early_events.json` deduped) so early-pass fixtures are in the input; (b) one-off `morning_scoring.py --date 2026-12-07` re-score to settle the 10; (c) a standing late-settlement pass (merged list permanently, or a second-day re-fetch of any day with `no_result > 0`). Note: the planned 7 Dec re-score targets the 43 not_gradeable legs, not these 10 — settling the 10 needs the fetch-input fix first. Regression test: a day with early-pass fixtures scores them (no_result 0 where results exist).
- Verifier: (pending) a 7 Dec re-score in which the 9 early-pass legs carry final results and grade, and a run in which a day with `no_result > 0` is re-fetched the next day.

### F-239 — No grading rule for second_half_goals (8 legs unscored on 8 Dec)

- Date: 2026-12-09 (found 9 Dec ~01:05 WAT by Agent C, 8 Dec morning scoring)
- Severity: MEDIUM
- Source: 8 Dec morning scoring, `~/workspace/daily-runs/2026-12-08/postmortem_2026-12-08.json` `not_gradeable_picks`
- Claim: The grader has no rule for market_family 'second_half_goals' (Second Half Goals family). 8 finished legs stay unscored — a new family class with no grading rule, same shape as F-233–F-238.
- Evidence: postmortem_2026-12-08.json: not_gradeable 51; the breakdown lists: "8 unknown market_family: 'second_half_goals'". Scoring summary: `~/workspace/scratch/goat-2026-12-09/agent-c/summary.md`.
- Status: open
- Fix: write the grading rule for the family (define won/lost/push from the final score per the family's meaning; read the market definition first, do not guess).
- Verifier: (pending) a re-score of the 8 Dec board in which these 8 legs grade.

### F-240 — Post-mortem strip worst-miss #2 contradicts scores.json (DISPUTED leg graded from BetExplorer on its own path)

- Date: 2026-12-09 (found 9 Dec ~01:05 WAT by Agent C, 8 Dec morning scoring)
- Severity: LOW
- Source: 8 Dec morning scoring, `~/workspace/daily-runs/2026-12-08/postmortem_2026-12-08.json` vs `scores.json`
- Claim: The post-mortem strip lists Bayern v Slavia corners @3.10 as worst-miss #2 ("LOSS"), but scores.json records that fixture DISPUTED and the leg as no_result. The strip builder graded it from the BetExplorer score on its own path, bypassing the D7 agree-or-dispute hold. Correct #2 is FC Samtredia v FC Spaeri 1X2 Home @2.45 (2-3).
- Evidence: postmortem_2026-12-08.json worst-miss list vs scores.json DISPUTED status for the Bayern v Slavia fixture; Agent C summary `~/workspace/scratch/goat-2026-12-09/agent-c/summary.md`.
- Status: open
- Fix: make the post-mortem strip consume only graded legs from scores.json (never re-grade from a single source); regression test with a DISPUTED fixture.
- Verifier: (pending) a re-score in which the strip's worst-miss list matches scores.json exactly.
- Correction (9 Dec 2026, see F-249): the claim is REFUTED by evidence. The strip already consumes only scores.json graded legs (`build_postmortem` reads scores picks; `leg_line` only reads `pick["grade"]`; `build_scorecard.py` never grades). The Bayern-Slavia corners LOSS is the SENIOR leg (`sr:match:74166062`, UEFA Champions League 21:00, graded from gismo counts with away corners 1, BE-confirmed); the youth leg (`sr:match:74560736`, UEFA Youth League midday) is correctly held `no_result`. Samtredia is already #3 in the strip's worst_misses, not the correct #2. The real defect was display ambiguity: `leg_line` carried no eventId, so the two same-name fixtures were indistinguishable at a glance. Fix: `leg_line` now carries eventId (JSON + HTML) with a regression test; this entry is corrected, not closed as written.

### F-241 — "Team Or Under X.5 / Yes" result-and-totals selections: rule-17 "Under combos" ambiguity (validator passes, prose bans)

- Date: 2026-12-09 (found 9 Dec ~02:42 WAT, replacement coordinator, 9 Dec merge verification)
- Severity: LOW
- Source: 9 Dec main-run batch verdicts, `~/workspace/daily-runs/2026-12-09/analysis_results/batch_*.json`
- Claim: 4 selections are "X Team Or Under X.5" with outcome Yes (sr:match:77396300 Siarka Tarnobrzeg, sr:match:72304394 OFK Petrovac, sr:match:77600360 Deportivo Mixco, sr:match:77648702 AmaZulu) — the bet wins if the named team wins OR the total is under X.5, so an Under outcome is part of the win condition. Plan §6 rule 17 bans "Under combos" in prose, but `validate_board.py:120-162` `is_under()` returns False for these (outcome "Yes", no Total/O-U marker, family result_and_totals), so the machine gate passes them. Same grey area occurred once on 8 Dec (sr:match:73684664 Bolton U21 v Blackburn Rovers U21, recorded in the 8 Dec run log with no F-number).
- Evidence: batch verdicts (market "Home Team Or Under X.5" / "Draw Or Under X.5" / "Away Team Or Under X.5", outcome "Yes", market_family "result_and_totals"); `validate_board.py:120-162` `is_under()` — no branch matches these; merge log `~/workspace/scratch/goat-2026-12-09/agent-analysis/logs/merge_main.log` records 0 Under-direction selections.
- Status: fixed
- Fix: DECIDED (D-51, Peter 10 Dec 2026): DISALLOW — "Team Or Under X.5" / Yes is Under-direction and may not be selected, until rule 17 is written down plainly. The disallow was already implemented by F-250 (PR #88, merged 10 Dec 2026 as 695421b8): any market whose name contains "Or Under" counts as Under-direction in validate_board.is_under (R17), goat_verifier_rederive.is_under_direction (verifier S5 + swap gates), merge_main.is_under_direction (merge gate) and goat_merge._is_under_candidate (pick eligibility), and analyse_batch4.py excludes the combos from the pick-eligible pool, the family _pick_pool and the NE28 pivot fallback pool; the merge recomputes eligibility for ref-shaped candidates instead of trusting the driver flag. The four F-241 legs (Siarka Tarnobrzeg sr:match:77396300, OFK Petrovac sr:match:72304394, Deportivo Mixco sr:match:77600360, AmaZulu FC sr:match:77648702) are four of the five 9 Dec picks the F-250 fix covers, plus Rs Berkane sr:match:77615754. Rule 17 is now written down plainly: the plan's rule 17 names "Team Or Under X.5" / Yes explicitly (D-51). The 9 Dec legs graded normally under the OR-union rule before the fix (3W/1L among the four, net +0.23u) and stay as a historical record — they are not re-scored, and no new such pick can be made, so no grading change is needed.
- Verifier: tests/test_f250_or_under_ban.py green: all five 9 Dec picks flagged by all three checks (board R17, verifier re-derive, merge gate) and re-picked to non-Under markets on replay; the 10 Dec board carries 0 Or Under picks and passes R17.

### F-242 — Run-folder sync missed extract_batch6.py's hardcoded 2026-12-06 BASE; batch 6 failed until patched

- Date: 2026-12-09 (found 9 Dec ~02:44 WAT, replacement coordinator, 9 Dec batch runs)
- Severity: MEDIUM
- Source: 9 Dec main-run batch 6 run, `~/workspace/daily-runs/2026-12-09/analysis_results/`
- Claim: The 02:2x coordinator sync claimed "Zero 2026-12-06/2026-12-08 refs remain" in the run-folder copies, but `extract_batch6.py:5` still had `BASE = "/home/hatch/workspace/daily-runs/2026-12-06"`. The 8 Dec agent-analysis summary had already noted this file needed GOAT_RUN_DIR-awareness, but the fix lived only in the 8 Dec run-folder copy, never the canonical goal files dir, so the 9 Dec sync (from goal files) reintroduced the stale BASE. `analyze_batch6.py` then failed with FileNotFoundError on `analysis_results/batch_6_packets.json` (never generated for 9 Dec). The replacement coordinator patched the RUN-FOLDER copy only to `os.environ.get("GOAT_RUN_DIR", ".../2026-12-09")`, re-ran extract (20 packets) and batch 6 (exit 0). No other run-folder script has a bare hardcoded BASE (checked: only `season_warm.py:30` PREV, prep-time only).
- Evidence: `extract_batch6.py:5` before the patch; `~/workspace/scratch/goat-2026-12-09/agent-analysis/logs/batch_6.log` first run FileNotFoundError; 8 Dec summary line "extract_batch6.py: BASE hardcoded 2026-12-06 → GOAT_RUN_DIR-aware (default 2026-12-08)".
- Status: open
- Fix: land GOAT_RUN_DIR-awareness in the canonical `extract_batch6.py` in the goal files dir (and audit the other synced scripts for the same drift); add a sync-time check that no run-folder copy carries a stale-date BASE.
- Verifier: (pending) a fresh sync in which `extract_batch6.py` in the run folder is already GOAT_RUN_DIR-aware with the current date as default.

### F-243 — Live slip-build check demands combined-score order for the ĉ-ranked Tier 1 "3 odds" slip (repo has the 7 Dec exemption; live does not)

- Date: 2026-12-09 (found 9 Dec ~07:05 WAT, board re-derivation agent, 9 Dec withheld-board investigation)
- Severity: HIGH
- Source: 9 Dec board, `~/workspace/daily-runs/2026-12-09/slips.json` ("3 odds" legs) vs `~/workspace/goals/daily-oracle-report-pipeline/files/run_checklist.py` slip-build check
- Claim: The live slip-build check requires every slip's legs in combined_score descending order. The Tier 1 "3 odds" slip is ranked by c_hat (the band-discounted calibrated P(Over 1.5)) per the Peter-approved C2/C5 Tier 1 spec — its legs run 87.9/83.0/82.9/80.8/80.5 by p_model_pct and 75.9/71.0/70.9/68.8/68.5 by confidence (= c_hat), both descending, while combined_score runs 64.93/62.56/46.31/62.13/62.88, not descending, because a Tier 1 leg's combined_score is borrowed from the verdict's totals family, not the Over 1.5 line. The repo checklist already carries the 7 Dec slip-ranking ruling exempting Tier 1 (check confidence as c_hat); the live copy does not — live-vs-repo drift. The "1000 odds" half of the same FAIL is a real builder bug already fixed by F10 Opp-2 (global `_rank_combined` in `_build_composite`, synced to live 9 Dec ~06:52 WAT).
- Evidence: live `run_checklist.py:913-925` (no Tier 1 branch); repo `files/run_checklist.py:927-942` (Tier 1 branch) + `:49-60` docstring; `slips.json` "3 odds" leg 1 `{"combined_score": 64.93, "confidence": 75.9, "p_model_pct": 87.9, "sourced_from": "tier1_calibrated_pool"}`; ORACLE audit 9 Dec ~06:57 WAT confirms the slip is built right.
- Status: open
- Fix: port the repo Tier-1 exemption block into live `run_checklist.py` (check `confidence` as c_hat for `three_odds` synthetic legs; fall through to combined_score otherwise). Do NOT re-sort Tier 1 legs by combined_score — that would break the Tier 1 recipe.
- Verifier: (pending) checklist --final on the re-derived 9 Dec board: slip-build PASS with "3 odds by c_hat" in the evidence.

### F-244 — Booker records already-booked slips with booked_legs [] and an "error" (Overnight early-pass + journal-skipped slips)

- Date: 2026-12-09 (found 9 Dec ~07:05 WAT, board re-derivation agent, 9 Dec withheld-board investigation)
- Severity: HIGH
- Source: 9 Dec booking, `~/workspace/daily-runs/2026-12-09/booking_2026-12-09.json` Overnight entry
- Claim: When a slip is already booked — Overnight by the early pass (code KAPKNG, requested 2, booked 2, totalOdds 4.73) or any slip skipped by the journal guard — the booker writes `booked_legs: []`, `unmatched: []` and an `error` string. The checklist then fails slip-merge ("shortfall not accounted: slip legs [...] vs unmatched []") and book-verify ("booking error recorded"; "recomputed 1.0 != recorded 4.73"), even though the booking itself is faithful. The journal holds code/odds only, so the legs must come from the recorded booking: the early-pass legs from `early_booking.json`, journal-skipped legs from the existing booking file.
- Evidence: `booking_2026-12-09.json` Overnight entry (`code KAPKNG, requested 2, booked 2, totalOdds 4.73, booked_legs [], unmatched [], error "already booked by early pass — not re-booked"`); `early_booking.json` Overnight `booked_legs` (2 legs, bound 1X2 id 1, specifier "", odds 2.2/2.15, product 4.73); live `book_slips_api.py:1117-1126` (journal-skip) and `:1286-1294` (NEVER_REBOOK); same branches in `book_main_slips.py:936` / `:1040`.
- Status: open
- Fix: in both bookers, copy the recorded booked legs + unmatched into the entry (early_booking.json for NEVER_REBOOK, existing booking file for journal-skipped), set `error: None` with a `note`. Fall back to the error shape only when no recorded legs exist.
- Verifier: (pending) checklist --final on the re-derived 9 Dec board: slip-merge + book-verify PASS with Overnight legs recorded.

### F-245 — Booker + checklist have no faithful-drop shape for a slip whose every leg vanished at booking

- Date: 2026-12-09 (found 9 Dec ~07:05 WAT, board re-derivation agent, 9 Dec withheld-board investigation)
- Severity: HIGH
- Source: 9 Dec booking, `~/workspace/daily-runs/2026-12-09/booking_2026-12-09.json` Match result 10 entry
- Claim: Match result 10's only leg (PAOK Kristonis 1X2 Home) was no longer offered at booking, so the booker wrote `code: None, booked: 0, booked_legs: null, error: "no picks could be mapped"` with the leg faithfully in `unmatched` (reason BOOK_AS_NOT_OFFERED). Slip-merge passes that shape, but book-verify fails it three ways ("booking error recorded", "no booking code (code is None)", "booked slip has no codes.json entry") — yet the pipeline rule is "never create a code with zero legs", so a code for this slip cannot exist. The booker must record the drop faithfully (booked_legs [], unmatched with allowed reasons, no error) and the check must exempt exactly that shape (booked 0, shortfall fully accounted in unmatched under allowed reasons, no code, no totalOdds).
- Evidence: `booking_2026-12-09.json` Match result 10 entry; `codes.json` `"Match result 10": ""`; live `book_slips_api.py:1141-1147` (zero-mappable branch); live `run_checklist.py:1107-1114` (error/code/codes-entry problems, no faithful-drop exemption).
- Status: open
- Fix: booker writes the faithful-drop entry (no error, booked_legs []); checklist exempts the faithful-drop shape from the no-code / no-codes-entry problems only. The error problem stays unguarded (fail closed).
- Verifier: (pending) checklist --final on the re-derived 9 Dec board: book-verify PASS with Match result 10 recorded as a faithful drop (or booked, if the re-derived slip has bookable legs).

### F-246 — slips.json envelope date hardcoded "2026-12-02" in build_report.py

- Date: 2026-12-09 (found 9 Dec ~07:05 WAT, board re-derivation agent; also flagged by the ORACLE audit 9 Dec ~06:57 WAT)
- Severity: LOW
- Source: 9 Dec board, `~/workspace/daily-runs/2026-12-09/slips.json`
- Claim: `slips.json` for the 9 Dec board carries `"date": "2026-12-02", "generated_at": "2026-12-02"`. Root cause is a hardcoded literal in the slips writer, `build_report.py:1855` (the repo has the same literal at `build_report.py:1966`). The verifier's promote path copies the envelope verbatim, so the stale date flows through promotion.
- Evidence: `slips.json` top-level `date`/`generated_at` fields; live `build_report.py:1849-1850`; `verdicts.json` carries the correct `"date": "2026-12-09"` and `"generated_at_utc": "2026-12-09T01:43:00Z"`.
- Status: open
- Fix: derive the envelope date from `verdicts_data["date"]` and `generated_at` from `verdicts_data["generated_at_utc"]` (fresh timestamp fallback). Repo follow-up owed (same literal at repo `build_report.py:1966`).
- Verifier: (pending) re-derived 9 Dec `slips.json` carries `"date": "2026-12-09"`.

### F-247 — F7 fitted bands carry negative discounts, so band-discounted confidence can exceed 100% (Esperance 101.2)

- Date: 2026-12-09 (found 9 Dec ~07:20 WAT, board re-derivation agent, re-running the merge with F7 ON)
- Severity: HIGH
- Source: re-derived 9 Dec merge (`merge_main.py` PROBLEMS: `sr:match:77107218: score component confidence=101.2 out of range`); verdict Esperance v Hammam Sousse, 2nd Half Double Chance Home or Draw @1.04, raw_prob 97.4, confidence 101.2, combined_score 90.9
- Claim: The F7 fitted table (`goat_scoring.py` F7_INTERIM_BANDS) carries NEGATIVE discounts at 70%+ (-3.8), so `confidence_from_raw` returns raw - gap = 97.4 - (-3.8) = 101.2. The correction itself is legitimate (the engine under-claims at high implied probability), but the corrected value is a probability and must stay in [0, 100]. The interim PLAN_BANDS discounts were all positive, so this could never fire before the flag flip. Tier 1 already clips its c_hat to [1, 99] (`tier1_ratings.py:444`); the batch-driver seam did not clip at all.
- Evidence: live `goat_scoring.py:869-887` (`confidence_from_raw` returned the unclipped sum); re-derived `verdicts.json` Esperance verdict (`confidence: 101.2`, `score_breakdown.confidence: 101.2`); merge log PROBLEMS count rose 58 -> 59 vs the 03:06 run, the only new line being the 101.2 one.
- Status: open
- Fix: clip `confidence_from_raw` to [0, 100] in live `goat_scoring.py` (the ONE place the band gap is subtracted — every batch driver moves through it); same clip on the three inline `cand_conf = prob*100 - gap` sites in live `goat_verifier_swap.py` (DNB / double_chance / else branches). Owed, not fixed: `build_early_analysis.py:306` computes `conf = raw_pct - band_gap(...)` inline for the early pass (already ran for today; same clip belongs there before the next early pass).
- Verifier: (pending) re-derived 9 Dec `verdicts.json`: every verdict confidence in [0, 100]; merge PROBLEMS back to 58 (57 cut-family + 1 Universitario).

### F-248 — F7/F9/F10 live sync leaves 31 suite tests failing on stale expectations (suite gate blocks the board)

- Date: 2026-12-09 (found 9 Dec ~07:35 WAT, board re-derivation agent, full regression suite run on the synced live code)
- Severity: HIGH
- Source: full suite `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/tests/run_tests.py`, 9 Dec ~07:12-07:23 WAT: Ran 3173 tests, FAILED (failures=36, skipped=4). The 03:06 run of the same suite had 1 failure (livescore, known).
- Claim: 31 of the 36 failures are stale test expectations from the approved F7/F9/F10 sync, not defects in the board logic. 29 pin the interim PLAN_BANDS map and fail because band_gap() now returns the fitted F7 values (every numeric diff equals the interim-to-fitted gap delta, 12-20pts: e.g. test_band_table band_gap(5) -1.0 vs 33; test_value_edge_has_one_definition 10.0 vs -2.0; the goal_verifier_ne5 / ne3_p8 / p8 swap decisions flip because calibrated edges shifted past thresholds; the regen e2e and the 184-selection board expect SWAP=2, get 0). 1 is the rating-rules tripwire pinning analyse_batch4.py lines 459/460 for two ppg/league_position reads that the F9 port's added `import draw_rule` line moved to 460/461 (same two reads, no new use). 1 is the acca honesty test on the 12-leg golden board: Opp-1 exact-duplicate dedup empties defensible_10 because its set exactly equals twenty_thousand_odds' union on that degenerate board (verified by probe: F7 ON/OFF identical; on the real 9 Dec board the sets differ — 03:06 Defensible 10 had 10 legs, 20,000 odds 12). The other 5 failures are separate: 2 are this agent's own register severity strings (fixed this run — see F-243-F-247 severity lines, now bare HIGH/LOW; both register tests re-pass), 2 are the known Opp-1 nest-cap replay drift, 1 is the known livescore failure.
- Evidence: `~/workspace/scratch/goat-fix-plan-2026-12-08/week3/phase-c-round2/rederive/logs/regression_suite.log` (36 FAIL lines, Ran 3173 tests, FAILED failures=36 skipped=4); per-failure AssertionError deltas extracted in RESULT.md; toggle probe (F7 ON vs OFF) on the honesty golden board gives identical empty defensible_10; tripwire scan shows the two reads at 460/461 in live analyse_batch4.py.
- Status: open
- Fix: fix team updates the 31 tests to the fitted map / F9 line numbers / Opp-1 golden board (or the repo PRs that landed F7/F9/F10 carry the test updates and the live sync ports them). The re-derivation agent must NOT edit test expectations to pass the gate.
- Verifier: (pending) full suite re-run after the test updates: only the 3 known non-blocking failures remain (2 Opp-1 replay, 1 livescore).

### F-249 — oracle `_grade_full` routes Under unions through the OVER union: an Under-union leg with a losing side and a low total mis-grades as a loss

- Date: 2026-12-09 (~06:45 WAT, found while landing the 8 Dec grading-gap fixes)
- Severity: MEDIUM
- Source: code read of `oracle_grading.py` while verifying the investigation's claim that "the oracle already settles these" (result_and_totals OR markets)
- Claim: `oracle_grading.py` `_grade_full` (line ~1140) routes BOTH `_or_over` and `_or_under` market types through `grade_side_or_total`, which only implemented the OVER union: win iff the side won OR the total cleared the line. For an Under union the correct rule is win iff the side won OR the total FAILED the line. An Under-union leg with a losing side and a low total therefore mis-graded as a loss. The 8 Dec Under-union leg still grades W (its side won), so no 8 Dec grade changes, but any future Under-union leg with a losing side and a low total would be wrong.
- Evidence:
  - `oracle_grading.py:502-516` (pre-fix): `grade_side_or_total` returned `"win" if (side_won or (home + away) > line) else "loss"` with no direction parameter; `_grade_full:1140` called it for both `_or_over` and `_or_under`.
  - Regression test `tests/test_item5_grading.py::TestGradeGoatPickDec2026Gaps::test_result_and_totals_or_under_union_is_not_over`: "Home Team Or Under X.5" Yes, FT 0-1, total 1 < 2.5, side lost -> must be W; pre-fix it graded L.
- Status: open
- Fix: DONE in this PR (branch `fix/grading-gaps-f236-f238-f239-f240`): `grade_side_or_total` takes a `direction` ("over"/"under", default "over" for the single existing caller); `_grade_full` passes the direction parsed from the market type (`parse_total_line` returns it). `grading.py` `result_and_totals` OR handling builds `{side}_or_{direction}{line}` so Under unions reach the oracle with the right direction.
- Verifier: (pending) the new regression test passes in the full suite run; no 8 Dec grade changes (the one 8 Dec Under-union leg grades W either way).
- Register note: F-224 through F-242 were backfilled into this repo copy from the live register in this PR (they had existed live-only since 6-9 Dec; the gap broke test_real_register_parses_clean, which derives the expected count from the id range). F-243 through F-248 were likewise synced from live in this PR. This finding was first filed as F-243 in this branch, then renumbered to F-249: live had filed its own F-243 (slip-build check) plus F-244-F-248 while the branch was in flight, so keeping F-243 would have duplicated the heading and hidden the live HIGH/blocking F-243. F-240's claim in the live register is REFUTED by evidence (see the Correction line on the F-240 entry above); the live F-240 entry should be corrected the same way.

### F-250 — "Or Under" combos ("Home/Away Team Or Under X.5" / Yes) escape every Under-direction check: the 9 Dec board picked five

- Date: 2026-12-10 (~12:37 WAT, spotted by Peter on the 9 Dec board)
- Severity: HIGH
- Source: the 9 Dec board (report.html shows 3x "Away or Under 2.5" + 2x "Home or Under 2.5" as selections); verified against `daily-runs/2026-12-09/verdicts.json` + `analysis_results/batch_4_candidates.json`
- Claim: a result_and_totals "Or Under" combo wins on the Under leg alone (a 1-1 draw wins "Home or Under 2.5"), so it is Under-direction in substance — but no Under-direction check looks at "Or Under" in the MARKET NAME. The outcome is just "Yes" and the family is result_and_totals, so: `validate_board.is_under` has no arm for it; `goat_merge._is_under_candidate` checks "Under" in the OUTCOME only for result_and_totals; `goat_verifier_rederive.is_under_direction` (the verifier S5 trigger + swap gates) has the same blind spot; `merge_main.is_under_direction` likewise; and the batch-4 driver marks the combos eligible because its comment claimed "this driver never creates Under-direction candidates" — true for pure Under lines, false for Or Under combos. The batch-4 NE28 pivot trigger (`p_under25 > pick not_lose + 5`) can never fire while the pick is an Or Under combo, because the union probability is >= P(Under 2.5) by construction. The five picks (Siarka Tarnobrzeg @1.57, OFK Petrovac @1.29, Deportivo Mixco @1.30, AmaZulu @1.37, Rs Berkane @1.19) were shown as selections but were never booked (0 "Or Under" in slips.json). 0 such picks on the 10 Dec board.
- Evidence:
  - `daily-runs/2026-12-09/verdicts.json`: 5 verdicts with market_family=result_and_totals, market="Home/Away Team Or Under X.5", outcome="Yes", pivoted=False; verifier action KEEP, no flag.
  - `daily-runs/2026-12-09/analysis_results/batch_4_candidates.json`: all 5 events are batch-4 fixtures; 27 Or Under Yes candidates across batch 4 are driver-marked eligible; the 5 picks were each the max-edge eligible candidate. A sixth fixture, Holywell Town v Llandudno FC (sr:match:77471098), also had an Or Under combo as its max-edge eligible candidate, but its shipped pick was Goal Bounds 2-4 — the story input at merge time had already selected it, so the hole was masked on the shipped board but present in the eligible pool.
  - Pre-fix replay: removing the Or Under candidates from the eligible pool changes all 5 picks to non-Under markets (Siarka -> Home O/U Over 0.5; Petrovac/Mixco -> Excluded Goals 2; AmaZulu -> 2nd Half Double Chance; Berkane -> Away To Win Either Half; Berkane's NE28 pivot trigger then fires but no AH line clears the +3/60% bars, so it lands on the fallback pool's best non-Under market).
- Status: fixed
- Fix: DONE in this PR (branch `fix/under-ban-or-under-combos`): any market whose name contains "Or Under" counts as Under-direction — added the arm to `validate_board.is_under` (R17), `goat_verifier_rederive.is_under_direction` (verifier S5 + swap gates), `merge_main.is_under_direction` (merge gate), `goat_merge._is_under_candidate` (pick eligibility); `goat_merge.normalise_candidates` now recomputes `eligible` for ref-shaped (batch-4) candidates via `_dp_eligible` instead of trusting the driver flag (verified 0 diffs on the 9 Dec batch-4 file: 997 candidates, the recompute agrees with the driver flag except Under-direction ones); `analyse_batch4.py` excludes Or Under combos from the pick-eligible pool, the family `_pick_pool`, and the NE28 pivot fallback pool, and corrects the three stale "never creates Under-direction candidates" comments. `story_selector.unified_pivot` needs no change: it never sees batch-built Or Under legs (no "Or Under" in story_selector.py); the batch-4 NE28 pivot is the route these take, and with the combos ineligible its trigger compares P(Under 2.5) against the new pick.
- Verifier: regression test `tests/test_f250_or_under_ban.py` (loads the 9 Dec verdicts + batch-4 candidates; the 5 picks are now flagged by all three checks and re-pick to non-Under markets; the 10 Dec board carries 0 Or Under picks); targeted suite green (see PR).

### F-251 — book_main_slips.py records booked legs WITHOUT bound ids (checklist book-verify fails; live pipeline booker is book_slips_api.py)

- Date: 2026-12-09 (found 9 Dec ~08:40 WAT, F-270 fix + delivery agent, booking the corrected board)
- Severity: HIGH
- Source: live `book_main_slips.py` `_book_one` writes journal/booking entries with no `bound_market_id` / `bound_specifier` / `bound_outcome_id` / `reprice` fields and keys the journal by internal snake_case names, while `book_slips_api.py` (the booker the 03:06 run used, `"booker": "book_slips_api.py"`) records full bound ids plus `"verified": true`
- Claim: `book_main_slips.py` is an older parallel implementation. A `--book` run with it exits 0 and mints real codes, but the checklist `book-verify` step then fails on the missing bound ids, and the "3 odds" slip was re-bound instead of journal-skipped (different journal key). The 9 Dec corrected booking was re-done with `book_slips_api.py`, which returned the same 8 codes (content-deterministic) with full bound ids; the wrong-booker duplicate entries were removed from the booking file (backed up to `booking_2026-12-09.json.pre-cleanup.bak`).
- Evidence: live `book_main_slips.py` `_book_one` writes no bound ids (compare `book_slips_api.py`, which records full bound ids plus `"verified": true`); `~/workspace/scratch/goat-fix-plan-2026-12-08/week3/phase-c-round2/rederive/logs/book_run.log` (wrong booker, exit 0, 8 codes minted) vs `book_api_run.log` (correct booker, exit 0, same 8 codes, 47/49 unique legs bound); checklist `--final` exit 1 before the re-book, exit 0 after (`checklist_final.log`, `checklist_final2.log`).
- Status: fixed
- Fix: D-77 (10 Dec 2026): the file is NOT deleted — the regen driver and Feeling Lucky still import its helpers — but it can no longer be used as the booker by mistake. (1) Every live instruction now names `book_slips_api.py` as the booker (plan-final step 1f, PIPELINE_WIRING §1e/§1f, Feeling Lucky plan, API booker test note, daily pipeline cron body, regen driver book step). (2) `book_main_slips.py --book` refuses (exit 2) unless invoked with an explicit `--fallback` flag, whose use is logged; `--dry-run` is not gated. (3) The journal guard in BOTH bookers now matches either name form via one canonical slip key (the internal name), so the "3 odds" / "three_odds" miss cannot recur; a re-book drops the alias entry for the same slip. (4) The 9 stale snake_case journal entries were removed from the live 9 Dec journal with a verified backup (see F-252's Fix for the backup path). Date correction: the incident is 9 Dec, not 10 Dec — the journal timestamps are 2026-12-09T07:26/07:50Z and the D-77 brief's "10 Dec" is wrong.
- Verifier: `files/tests/test_d77_booking_fix.py` (14 tests, all on the real 9 Dec evidence): the guard skips a snake_case-only journal with zero E3 POSTs; the legacy booker refuses without `--fallback` and runs with it. A live run booking via the documented booker only, with `book-verify` PASS, is still owed at the next morning run (the PR proves it in tests, not live).
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-252 — Booking-file merge keeps superseded display-name entries; the checklist reads the display name first

- Date: 2026-12-09 (found 9 Dec ~08:45 WAT, F-270 fix + delivery agent)
- Severity: MEDIUM
- Source: the booking-file merge keeps existing display-name entries verbatim when a slip is re-booked under the same name, so the stale 03:06 entry (old legs, old code) survives beside the new entry and the checklist `slip-merge` / `book-verify` steps read the stale one first
- Claim: On the 9 Dec re-book the merged booking file held both the 03:06 entries and the new ones; the checklist failed `slip-merge` + `book-verify` until the file was corrected as run data (stale display-name entries removed, backup `booking_2026-12-09.json.pre-cleanup.bak`). The merge code itself was NOT edited — re-running the booker after a code fix would have re-minted codes.
- Evidence: checklist `--final` exit 1 (`checklist_final.log`: FAIL slip-merge, FAIL book-verify) then exit 0 after the file correction (`checklist_final2.log`); final booking file has exactly 10 display-name slips, `codes.json` 10 codes + 10-entry slips array.
- Status: fixed
- Fix: D-77 (10 Dec 2026): the merge now REPLACES. In `book_slips_api.py` a re-book drops every existing entry whose canonical slip key matches a re-booked slip's but whose key differs (the superseded alias: "three_odds" beside "3 odds"), so the merged file holds exactly one entry per slip; `book_main_slips.py` `merge_booking_log` gains the same fix, with never_rebook canons protected (its Overnight log entry can be the thin pool-empty entry and must never displace the good early-pass record). The live 9 Dec journal was cleaned with `files/prune_journal_aliases.py`: backup `~/workspace/daily-runs/2026-12-09/booking_2026-12-09_journal.json.pre-d77-prune.bak` (sha256-verified byte-identical to the 18-entry original), 18 -> 9 entries, exactly the 9 stale snake_case aliases removed, the 02:03 "3 odds" entry and the 8 display-name re-book entries kept. A bind audit is now written per run (`bind_audit_<date>_<HHMMSS>Z_<mode>.json`, recorded in the booking file), so the next transient drop is diagnosable from the audit alone.
- Verifier: `files/tests/test_d77_booking_fix.py`: a re-book on the real 20-entry shape merges to exactly 10 entries with new codes and no snake_case survivor; the bind audit distinguishes the Bugesera re-line (market 18 offered at total=2.5 only) from the AC Leon withdrawal (event found, zero markets); the prune removes exactly the 9 stale aliases with a verified backup.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-253 — 10 Dec early pass WITHHELD at the regression-suite gate (4 failing tests; 3207 tests, 3 failures + 1 error)

- Date: 2026-12-09 (found 9 Dec ~22:23 WAT, 10 Dec early-pass fix agent)
- Severity: HIGH
- Source: the 10 Dec 2026 night-before early pass stopped at gate 1 (regression suite) before booking; no Overnight slip booked, no code minted. Overnight fixtures kick off 00:00 WAT 10 Dec 2026.
- Claim: Four tests fail for four separate causes: (1) the 2 Dec Opp-1 dedup replay keeps 12 legs, expects 15 — 3 legs deduped that the recorded expectation keeps; (2) the 7 Dec Opp-1 dedup replay errors because the run folder no longer holds a plain `verdicts.json` (the daily compression job gzipped it — same drift class as the 9 Dec history-loader gz bug); (3) the livescore morning empty-shell test gets coverage `no_coverage`, expects `not_yet_published` for a future-kickoff fixture; (4) the final-mode clean-board checklist test exits 1 because its fixture predates the 9 Dec standing WhatsApp delivery step (the `wa-deliver` item fails when the two WhatsApp runonce jobs are missing). Two further log lines need a verdict, not silence: a Telegram HTTP 429 and a delivery-ledger AMBIGUOUS refusal — both inside the e4 telegram test batch, to be confirmed as simulated test traffic before they are dismissed.
- Evidence: `~/workspace/daily-runs/2026-12-10/withheld_2026-12-10.json` (status withheld, generated 2026-12-09T21:23:45Z, failing check gate-suite, "3207 tests ran in 817 seconds, 3 failures and 1 error, 4 skipped"); `~/workspace/daily-runs/2026-12-10/suite_early_2026-12-10.log` lines 4621 (ERROR test_7dec_pair_dedups), 4633 (FAIL test_2dec_triple_dedups_and_others_untouched), 4641 (FAIL test_morning_empty_shell_future_kickoff_is_not_yet_published), 4652 (FAIL test_final_passes_on_clean_board_with_delivered), 4660–4662 ("Ran 3207 tests in 817.499s / FAILED (failures=3, errors=1, skipped=4)"); live `files/tests/test_f10_opp1_dedup.py:264` (`assertEqual(len(kept["legs"]), 15)` → `AssertionError: 12 != 15`); live `files/tests/test_f10_opp1_dedup.py:310` → `load_day` line 96 (`FileNotFoundError: /home/hatch/workspace/daily-runs/2026-12-07/verdicts.json`) while `~/workspace/daily-runs/2026-12-07/verdicts.json.gz` exists and no plain `verdicts.json` does; live `files/tests/test_livescore_phaseb.py:326` (`assertEqual(sq["coverage"], "not_yet_published")` → `AssertionError: 'no_coverage' != 'not_yet_published'`); live `files/tests/test_run_checklist.py:569` (`assertEqual(code, 0)` → `AssertionError: 1 != 0`); suite log line 953 ("ERROR: delivery ledger refuses send: previous attempt for 2026-12-02|codes_text|123 is AMBIGUOUS") and line 958 ("ERROR: Telegram returned HTTP 429: Too Many Requests").
- Status: open
- Fix: ROOT CAUSES CONFIRMED 9 Dec ~23:00 WAT — all four are live↔repo sync drift, not board defects. (1) 2 Dec replay: live `slip_builder.py` + `slips_config.json` were the pre-7-Dec versions (nesting cap 5 enforced, 10-slip structure, pool-union 20,000-odds, goals-only lottery) while origin/main (df06034) carries the 7 Dec Peter-approved model (no nesting cap, 11 slips incl. xg_10, accumulate-to-first-reach 20,000-odds, any-family lottery); the thin 2 Dec pool hit the cap so later slips built short (thousand_odds 12 not 15, lottery marked duplicate of hundred_odds, defensible_10 0). Fixed by live-syncing `slip_builder.py` + `slips_config.json` from origin/main, plus `tests/test_slip_structure.py` + `tests/test_slip_builder_honesty.py` (they pinned the old 10-slip structure) and `tier1_ratings.py` (live RHO -0.1 → fitted -0.042, F6 re-pin 9 Dec — the Tier-1 p_model drift 74.5 → 73.8 broke two more structure tests once the builder was synced). (2) 7 Dec replay: the daily compression job gzipped 7 Dec `verdicts.json`; live `load_day` opened only the plain path (same drift class as the 9 Dec history-loader gz bug). Main already had the .gz fallback — fixed by live-syncing `tests/test_f10_opp1_dedup.py` + new `tests/ci_skip.py` from origin/main. (3) Livescore empty-shell: the coverage call is relative to the wall clock; the test's 6 Dec kickoff is now in the past, so it classifies `no_coverage` instead of `not_yet_published`. Main's fix pins `now_uts` — fixed by live-syncing `livescore_phaseb.py` + `tests/test_livescore_phaseb.py` from origin/main. (4) Checklist final board: the live-only `wa-deliver` item (standing fix 9 Dec) FAILs a --delivered close when the two WhatsApp runonce jobs are missing; the test fixture predates it. Fixed by updating the LIVE test fixture to create the two job files (temp-basename names, removed in finally) and assert `wa-deliver` PASS — no production code changed; the check still FAILs when the jobs are absent. Live-only files deliberately NOT overwritten by the sync (they are newer than main and would regress): `goat_scoring.py` (F-247 clip), `run_checklist.py` + `run_checklist.json` (wa-deliver + F-245). Full live↔repo comparison 9 Dec ~22:45 WAT: 88 files differ, 22 files missing in live. Backups of every overwritten live file in `~/workspace/scratch/f253-live-sync-2026-12-09/backup-live/`. The Telegram 429 and ledger AMBIGUOUS log lines are SIMULATED test traffic in `tests/test_e4_telegram.py` (`test_429_retries_once_then_succeeds`, `test_429_twice_fails`, `test_404_is_ambiguous_and_second_attempt_refused`, fake transport) — no live Telegram call, no action; the ledger refusal is the designed never-blind-retry behaviour.
- Fix 2: 9 Dec ~23:13 WAT the full-suite re-run finished: 3210 tests in 1548.593s, FAILED (failures=2, errors=1, skipped=4) — the original 4 failures are fixed, but 3 NEW failures appeared, all caused by the 11-slip v2.2 structure sync itself (the synced builder changed which slip keeps a duplicated set; three test expectations still named the old keeper). No production code changed for these three; all three are stale-expectation updates to match the approved 7 Dec model, mechanism verified by rebuilding the affected boards from the failing runs' own artifacts. (5) `test_booking_driver.TestBookingDriverRegenWiring.test_book_skips_empty_overnight_and_uses_regen_journal` — FAIL: booking log slips list has an extra `'xg_10'` (`tests/test_booking_driver.py:119`); the expected list predated the 11-slip model. Fix: added `"xg_10"` to the expected list in live `tests/test_booking_driver.py` (in place, not a sync — main's version tests the canonical booker layout). (6) `test_booking_driver.TestBookingDriverLegKeying.test_each_slip_books_its_own_market` — ERROR: `KeyError: 'booked_legs'` for `twenty_thousand_odds` (`tests/test_booking_driver.py:276`); on the 3-fixture board the any-family lottery_ticket, first-reach hundred_odds, accumulate twenty_thousand_odds and defensible_10 all hold the SAME 3-pick set, so Opp-1 dedup keeps hundred_odds (first in board order) and marks the other three duplicates of it — verified by rebuilding the 3-fixture board with the live builder. Fix: the 1X2/Home keeper assertions moved from twenty_thousand_odds to hundred_odds; twenty_thousand_odds and defensible_10 are now asserted as marked duplicates of hundred_odds. (7) `test_regen_e2e.TestRegenEndToEnd.test_dry_run_promotes_verifies_reports_and_records` — FAIL: report slip list missing `'20,000 odds'` (`tests/test_regen_e2e.py:260`); the eligible pool on the regen proof board is just 5 legs, so lottery_ticket, hundred_odds, twenty_thousand_odds and defensible_10 all hold the same 5-leg set, hundred_odds keeps it and twenty_thousand_odds is a marked duplicate the report omits — verified by rebuilding the slips from the promoted verdicts of the failing run (`ne15-e2e-exjirqvx`). Fix: the expected report list is now 5 slips without '20,000 odds', with the F-253 comment recording the mechanism. The slip is not broken — it is correctly deduped on a degenerate board.
- Verifier: SUITE GREEN 9 Dec ~23:47 WAT — full suite re-run 2 (log `~/workspace/daily-runs/2026-12-10/suite_fix2_2026-12-10.log`): **3210 tests, OK (skipped=4), 818.415s, exit 0**. The 10 Dec early pass then completed: Part 2 verdicts (10 selections, 0 no-bets) → stage (Overnight pre-verifier 10 legs @204.28, est hit 4.60%) → validator PASS (0 FAIL, 0 WARN) → story selector LIVE (10 picks) → Goal Verifier PASS_LABELLED (0 swaps, 3 labels, 7 keep) → **Overnight slip BOOKED 23:48:15 WAT: code KHEXJ6, 10/10 legs, live odds 214.53** (`http://www.sportybet.com/ng/?shareCode=KHEXJ6`, journaled in early_booking_journal.json) — booked before the 23:50 buffer for the 00:00 kickoffs, so NOTHING was lost. Deliveries: Telegram corrected board sent as message 26 (supersedes WITHHELD message 25); WhatsApp runonce job `goat-board-whatsapp-early-2026-12-10` fires 23:54 WAT; main-chat delivery is the parent agent's step. Checklist --final exit 0 (15 PASS, 3 non-blocking FAILs: xG goals-only, all-fixtures file withheld by design, story-rules Data flag; 2 WARN, 2 PENDING). Checklist --delivered re-run exit 1 ONLY on wa-deliver: the check requires the 06:00-board job names (`goat-board-whatsapp-<date>` + `goat-all-fixtures-whatsapp-<date>`); the early pass has no all-fixtures file, so the check cannot pass for an early pass — the early WhatsApp job exists and fires; this is a known check-vs-early-pass gap, not a missed delivery. acceptance.py run 1 (default morning-run args, 00:05:22 WAT): **ACCEPTANCE: FAIL — failing steps: presence, suite, checklist-final** (validator-real PASS, mutant-red PASS, ledger-manifest SKIP, register SKIP). acceptance.py run 2 (00:07–00:19 WAT, with `--verdicts early_verdicts.json --slips early_slips.json --booking early_booking.json --codes early_codes.json`, full log `~/workspace/daily-runs/2026-12-10/acceptance_2026-12-10.log`): **suite PASS — 3210 tests, OK (skipped=4), 711.346s, exit 0**; validator-real PASS; mutant-red PASS; ledger-manifest SKIP; register SKIP; **presence FAIL** (only `events` MISSING — acceptance hardcodes `events.json`, no --events flag; early pass stores `early_events.json` — plus optional `report.html` MISSING, which the early pass never builds); **checklist-final FAIL** (exit 1, counts N/A 10 / FAIL 3 / WARN 2 / PASS 13 / PENDING 2). Run 1's suite FAIL is therefore resolved as environmental: run 1's total time was exactly 900s, the suite step's timeout, under contention; run 2's suite passed with zero code changes since. The checklist-final FAIL is an acceptance wiring gap: its temp-copy checklist command carries no `--verifier` flag, and run_checklist.py's own M2 rule FAILs an-verifier in --final mode when --verifier is missing — the real --final run (with --verifier) exited 0. The temp dir was cleaned, so the temp copy's exact 3 FAIL items could not be re-read (one is certainly an-verifier; the other two are consistent with the known non-blocking xg/rep-fixtures FAILs). Acceptance is non-blocking and recorded; the board was booked and delivered before either acceptance run, so its FAIL does not touch the board. FOLLOW-UP OWED (not blocking the board): port the live-only fixes to the repo (goat_scoring.py F-247 clip; run_checklist.py + run_checklist.json wa-deliver + F-245; the test_run_checklist.py fixture fix; the test_booking_driver.py + test_regen_e2e.py expectation updates from fix 2; the build_rationales_2026-12-10.py stale-table fix is run-folder-only) and complete the full live-sync (88 differing + 22 missing files, incl. goat_pricing.py F-225 which was deliberately left out of this fix). No PR was opened in this session — the fixes were live-file edits to unblock the board; the PR workflow for them is part of the follow-up. Also owed: a wa-deliver variant for early passes (or a documented exemption) so the --delivered close can pass on an early board; and an acceptance early-pass mode (or documented exemption) for the events.json / booking.json / codes.json naming gaps and the missing --verifier flag in its temp-copy checklist command.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-254 — Tier-1 "3 odds" slip (and composite-slip copies of its legs) stay "pending" in scores.json although every result is known — synthetic legs carry market_family null, so the grader returns not_gradeable

- Date: 2026-12-10 (found 10 Dec ~01:10 WAT, Agent C morning scoring of the 9 Dec delivered board)
- Severity: MEDIUM
- Source: `~/workspace/daily-runs/2026-12-09/scores.json` ("3 odds": 5 legs, 0 graded, 5 unsettled, slip_verdict "pending"; "1000 odds": 22 legs, 19 graded, 3 unsettled) vs `~/workspace/daily-runs/2026-12-09/results.json` (all 5 fixtures Ended with final scores) and `slips.json`
- Claim: `scoring.score_slips` grades each slip leg with `grading.grade_goat_pick`, which dispatches on `market_family` and falls through to `_not_gradeable(f"unknown market_family: {fam!r}")` for any family it does not recognise. The Tier-1 synthetic legs carry `market_family: null` (market "Over/Under", outcome "Over 1.5", specifier "total=1.5", market_id "18", `sourced_from: "tier1_calibrated_pool"`) — everything needed to grade them as totals is present, but the null family means they grade `not_gradeable`, count as unsettled, and the slip verdict stays "pending". The same 3 legs copied into "1000 odds" are likewise unsettled there. Headline numbers are NOT affected (overall picks grade from verdicts, 91W/49L), and no slip won, so `slips_won: []` stays correct — but the flagship slip's graded record is wrong and the 1000-odds leg counts are understated.
- Evidence:
  - `slips.json` "3 odds" legs, all five `market_family: null`, specifier `total=1.5`, market_id `18`: sr:match:74166082 Lens v Bodoe/Glimt, sr:match:72340150 Southampton v Burnley, sr:match:75911702 FC Bengaluru United v Shillong Lajong FC, sr:match:73577212 Psim Yogyakarta v PSS Sleman, sr:match:73093216 Palermo FC v US Cremonese.
  - `results.json` final scores for all five: 4-0, 1-1, 1-0, 2-1, 2-2 — so the true Over 1.5 leg outcomes are W, W, L, W, W and the 3-odds acca (code XP2GM9) is a LOSS, not pending. The Bengaluru leg (1-0) is the killer.
  - `scores.json` "1000 odds" unsettled legs are exactly the same three Over 1.5 legs (Lens, Southampton, Bengaluru); their true outcomes are W, W, L, so the true 1000-odds leg tally is 13W/9L of 22 (slip verdict still L).
  - `grading.py:581` — `return _not_gradeable(f"unknown market_family: {fam!r}")` (fall-through of `grade_goat_pick`); `scoring.py:553-604` (`score_slips` grades legs via `grade_pick`, unsettled legs force verdict "pending" unless a settled L exists).
  - Distinct from F-123 (all-unsettled slips mislabelled "L" when no result exists — here results exist and the legs are gradeable) and from the 6 Dec validator R19/R26 failure on the same slips (missing `sourced_from`/`p_model_pct` markers, fixed) — this is the scoring path, not the validator path.
- Status: open
- Fix: give Tier-1 synthetic legs a real `market_family` ("totals") at slip-build time so the existing totals branch grades them, or teach `grade_goat_pick` to fall back to market_id 18 + outcome "Over X.5" when `market_family` is null. Either fix must be proven on a dry run against the 9 Dec board (expected: "3 odds" 4W/1L verdict L; "1000 odds" 22 graded 13W/9L verdict L; overall 91W/49L unchanged).
- Verifier: (pending) a re-score of the 9 Dec board where scores.json shows "3 odds" graded 5/5 with verdict L and "1000 odds" graded 22/22, with headline numbers unchanged.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-255 — sweep.py treats a SportyBet bizCode 19411 rate-limit page as an empty page — silently writes an empty / truncated fixtures.json

- Date: 2026-12-10 (found 10 Dec ~01:05 WAT, Agent A fresh sweep for the 10 Dec main run)
- Severity: HIGH
- Source: `~/workspace/daily-runs/2026-12-10/sweep.py` (run-folder copy, synced 9 Dec 21:06) — the sweep loop never checks bizCode on listing pages.
- Claim: The SportyBet listing rate limit is tight (~1–2 calls per few minutes at 01:00 WAT). sweep.py hit bizCode 19411 (rate limit) twice and, because it never checks bizCode, treated the rate-limit pages as empty pages: attempt 1 wrote an EMPTY fixtures.json (restored immediately from the prep backup), attempt 2 stopped early at 81 fixtures. Agent A recovered by re-fetching pages 2–3 with a paced backoff loop (page 2: 28 events; page 3: 0 events, confirmed bizCode 10000) and rebuilding fixtures.json from the raw pages with a script that replicates sweep.py's filters exactly and refuses any non-10000 page. Final sweep: totalNum 128, seen 128, kept 109, dropped 18 SRL + 1 outside window; after dropping 14 verified phantoms, fixtures.json = 95 unique, 0 SRL, 0 phantoms. No board damage — the empty file was caught and restored before any downstream stage read it — but a silent empty fixtures.json one stage later (e.g. after the merge agent starts) would have produced an empty board.
- Evidence:
  - `~/workspace/daily-runs/2026-12-10/sweep_summary.json` (run "main_sweep_rebuilt", generated 2026-12-10T00:22:46Z): "Rebuilt from raw sweep pages after sweep.py stopped early on bizCode 19411 rate-limit pages (19411 is never an empty page). Phantoms: 14x 11111111-prefixed ids verified individually by event GET (all HTTP 200 bizCode 10000, 16-93 markets) and dropped per NE6 fix-8 standing rule."
  - `~/workspace/scratch/goat-2026-12-10/agent-a/summary.md` + `~/workspace/scratch/goat-2026-12-10/agent-a/phantom_checks_2026-12-10.json` (per-id phantom verification).
  - Verified on disk by the coordinator: fixtures.json 95 unique, 0 SRL eventIds, 0 phantom ids.
- Status: open
- Fix: add a bizCode guard to sweep.py (live files dir + run-folder copies): refuse any listing page whose bizCode is not 10000 — 19411 means retry with growing backoff, never treat as an empty page, never write fixtures.json from a partial/rate-limited read; abort loudly if the guard trips after retries. Provenance: the same 19411 class already appears in the odds path (prep snapshot hit 19411 on 13 fixtures on 8 Dec; all resolved then) — the listing path never got the guard.
- Verifier: (pending) a sweep run against a stubbed 19411 page that exits non-zero (or retries to success) and never writes fixtures.json; plus a full clean sweep that reproduces the 128/109 counts.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-256 — acquire.py Stage 1 ignores the valid early-pass odds cache when fixtures.json marks early_pass_done=false — two 01:30 fixtures end with market_count 0 in events.json

- Date: 2026-12-10 (found 10 Dec ~02:40 WAT, merge+enrich stage of the 10 Dec main run)
- Severity: MEDIUM
- Source: `~/workspace/daily-runs/2026-12-10/acquire.py` Stage 1 (run-folder copy) + `~/workspace/daily-runs/2026-12-10/fixtures.json` (main sweep output).
- Claim: The main sweep writes `early_pass_done: false` for ALL 95 fixtures, including the 6 that the 22:00 early pass already completed. acquire.py Stage 1 therefore live-fetches their odds instead of reusing the valid early-pass cache. For the two 01:30 WAT kickoffs (sr:match:77435264 Independiente Santa Fe v Independiente Medellin, sr:match:77435266 — both Liga DIMAYOR) the live fetch ran at 02:02 WAT, after kickoff, when the event endpoint returns no markets — so events.json carries them with `odds.market_count: 0`, `markets: []`. The early-pass cache held valid bodies for both (223/225 markets, bizCode 10000). No board damage on this run: both fixtures are early-overlap ids, excluded from the main analysis batches, and their early verdicts (built from the early events with valid odds) are appended by the merge as-is — they are already booked in the Overnight slip KHEXJ6. But a non-early fixture hitting the same path (live-fetch after kickoff with a valid cache sitting unused) would lose its odds entirely.
- Evidence:
  - `~/workspace/daily-runs/2026-12-10/events.json`: sr:match:77435264 and sr:match:77435266 both `odds.market_count: 0`, `markets: []`, `odds.retrieved_at: 2026-12-10T01:02:10Z`, `odds.source: bookie:event`; by contrast sr:match:76914536 (also early-overlap) has 186 markets and sr:match:77371716 has 1.
  - `~/workspace/daily-runs/2026-12-10/fixtures.json`: `early_pass_done` is False for all 95 fixtures; `sweep_summary.json` records `early_pass_done_count: 0`.
  - `~/workspace/daily-runs/2026-12-10/raw/early_odds_77435264.json` and `raw/early_odds_77435266.json` exist from the early pass (valid bodies, 223/225 markets).
  - `~/workspace/scratch/goat-2026-12-10/agent-merge-enrich/summary.md` (merge+enrich agent's record of the cause).
- Status: open
- Fix: make the main sweep set `early_pass_done: true` for fixtures present in early_verdicts.json / early_events.json (or make acquire.py Stage 1 fall back to the early-pass cache when a live fetch returns 0 markets for a fixture the early pass completed). Either fix must be proven on a dry run: the two DIMAYOR fixtures must carry their early odds (223/225 markets) in events.json.
- Verifier: (pending) a re-run of acquire.py Stage 1 over the 10 Dec folder where both fixtures show market_count ≥200 in events.json.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-257 — run_checklist.json slip-build approved list is stale (10 slips, no xG 10) vs the Peter-ordered 11-slip structure — every board carrying xG 10 FAILs slip-build; slips_config.json also carries a stale Overnight code literal

- Date: 2026-12-10 (found 10 Dec ~03:45 WAT, gates stage of the 10 Dec main run)
- Severity: MEDIUM
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/run_checklist.json` (checklist template) vs `~/workspace/daily-runs/2026-12-10/slips_config.json` (run-folder copy of the builder config).
- Claim: The checklist's slip-build item approves exactly 10 slip categories and FAILs any board carrying an 11th. But the 11-slip structure is Peter-ordered: xG 10 was ordered 5 Dec 2026 (issue #12) and `slips_config.json` `approved_slips` lists all 11 (three_odds, hundred_odds, thousand_odds, lottery_ticket, twenty_thousand_odds, defensible_10, match_result_10, halves_10, corners_10, xg_10, overnight). `run_checklist.json` contains zero occurrences of "xG 10" — its approved list was never updated when xG 10 landed. So the 10 Dec board, which correctly builds 11 slips, FAILs a blocking checklist item for carrying a Peter-ordered slip. Same drift class, second instance: `slips_config.json`'s overnight note still says "the delivered Overnight code S4J5NU stands" — S4J5NU is a stale literal from an earlier day; today's Overnight code is KHEXJ6 (early_codes.json / booking_2026-12-10.json). A report stage reading that note would print the wrong code.
- Evidence:
  - `~/workspace/daily-runs/2026-12-10/checklist.json` slip-build FAIL: "category names not in the approved 10: ['xG 10']".
  - `grep -c "xG 10" run_checklist.json` = 0 (goal files dir); `slips_config.json` `approved_slips` has 11 entries including "xg_10" (version "slips_config 2.2").
  - `slips_config.json` overnight note: "the delivered Overnight code S4J5NU stands"; `booking_2026-12-10.json` Overnight entry: code "KHEXJ6", 10 legs @ 214.53.
  - The 11-slip model landing is recorded in F-253 (live-sync of slip_builder.py + slips_config.json from origin/main, 9 Dec ~22:45 WAT) — the checklist template was not part of that sync.
- Status: open
- Fix: update the checklist template's slip-build approved list to the 11 approved slips (matching slips_config.json `approved_slips`), and replace the S4J5NU literal in slips_config.json's overnight note with a dynamic reference (or delete the code from the note — the code lives in early_codes.json / the booking journal). Either fix must be proven on a dry run: the 10 Dec board's checklist --final must show slip-build PASS with 11 slips present.
- Verifier: (pending) a checklist --final run over the 10 Dec run folder (or a test board with 11 slips) where slip-build is PASS.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-258 — Booker E3-failure path writes `booked: len(chunk)` with no `booked_legs` and no `unmatched` for the submitted chunk — an unbooked slip reads as booked

- Date: 2026-12-10 (found 10 Dec ~04:00 WAT, gates stage of the 10 Dec main run)
- Severity: HIGH
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/book_slips_api.py` E3-failure path (lines 1203-1215) + `~/workspace/daily-runs/2026-12-10/booking_2026-12-10.json` xG 10 entry.
- Claim: When the E3 share-code POST fails ambiguously, the booker writes `{"code": None, "requested": len(legs), "booked": len(chunk), "totalOdds": None, "unmatched": <bind failures only>, "error": "..."}`. The `unmatched` list only holds legs that failed to BIND; the bound legs in the submitted chunk are neither in `booked_legs` (the key is absent) nor in `unmatched` — they are in limbo. `booked` counts legs SUBMITTED, not legs confirmed booked, so the entry reads as a 5-leg booked slip with no code and no total odds. This is the booker's own bug: the F-245 faithful-drop path (lines 1181-1190) shows the intended shape for an unbooked slip — `booked: 0`, the shortfall fully in `unmatched` with allowed reasons, no code, `totalOdds: None`, `error: None`. The E3-failure path should write that shape (with the error kept as the reason for the drop).
- Evidence:
  - `booking_2026-12-10.json` xG 10 entry: `{code: null, requested: 5, booked: 5, totalOdds: null, unmatched: [], error: "RuntimeError: E3 POST ambiguous: unparseable response — the share-code request may have reached the server; NOT retried"}`. No `booked_legs` key. The 5 legs were submitted in a POST whose outcome is unknowable; no code exists.
  - `book_slips_api.py:1203-1215`: both E3-failure branches (exception + `code_info is None`) write `"booked": len(chunk)` and carry the pre-existing `unmatched` (bind failures only).
  - The checklist's book-verify then reports three problems for xG 10 (error recorded; totalOdds None for a booked slip; no codes.json entry) and slip-merge cannot account the shortfall — all downstream of this one booker shape.
- Status: fixed
- Fix: (repo, branch `feat/f258-e3-faithful-drop`) both E3-failure branches in `book_slips_api.py` now write the faithful-drop shape: `booked: 0`, `booked_legs: []`, `unmatched` = pre-existing bind failures + the submitted chunk's legs with reason `bind_error: E3 POST ambiguous — NOT retried`, `code: None`, `totalOdds: None`, `error` kept. The E3 POST itself is never re-attempted (ambiguity rule unchanged). NOTE — correction to the live hotfix this back-ports: the live code reads the chunk legs' `match` / `bound_market` / `bound_outcome` / `bound_market_id` / `reprice` keys, which do not exist on a bound selection (it carries `_match` / `_market` / `_outcome` / `_market_id` / `_reprice`) — the live branches would raise KeyError on a real E3 failure. This fix uses the underscore keys, matching the `booked_legs` construction in the success path; the live file needs the same correction at its sync. (Board) the 10 Dec xG 10 booking entry correction (booked 5 → 0, the 5 slip legs into `unmatched`) is still owed as a separate data repair, not this PR.
- Verifier: 2 new regression tests in `files/tests/test_book_slips_api.py` (`BookSlipsApiE3Case`: E3 exception branch and E3 `code_info is None` branch both write code None, booked 0, booked_legs [], the 2 chunk legs in unmatched with `bind_error:` reasons naming the bound market/outcome) — both FAIL on pre-fix code (`booked: 2`, the reproduced defect) and PASS after; full `test_book_slips_api` module 10/10 green, including the pre-existing success-path test (a successful booking still records booked: len(chunk) with bound ids). Still pending (needs the board repair + live code): a checklist --final run over the 10 Dec run folder where xG 10 passes slip-merge and book-verify as a faithful drop.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-259 — Booker Overnight carry writes `requested: len(legs)` (1) but `booked: len(eb_legs)` (10) — the entry is internally inconsistent

- Date: 2026-12-10 (found 10 Dec ~04:00 WAT, gates stage of the 10 Dec main run)
- Severity: MEDIUM
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/book_slips_api.py` NEVER_REBOOK carry branch (lines 1340-1352) + `~/workspace/daily-runs/2026-12-10/booking_2026-12-10.json` Overnight entry.
- Claim: When the booker carries an early-pass code (NEVER_REBOOK), it writes `"requested": len(legs)` — the legs of the slips.json Overnight entry it was handed (1 leg, Santa Fe DNB) — but `"booked": len(eb_legs)` — the legs of the early code it actually carried (10 legs, KHEXJ6). The entry therefore claims 1 requested / 10 booked, and book-verify's shortfall line (`requested - booked == unmatched`) fails with -9. The F-244 fix (lines 1330-1340) copied the early legs into `booked_legs` but left `requested` wrong. For a carried slip, `requested` must be the legs of the slip actually booked — `len(eb_legs)`.
- Evidence:
  - `booking_2026-12-10.json` Overnight entry: `requested: 1, booked: 10, code: KHEXJ6, unmatched: []`.
  - `book_slips_api.py:1345`: `"requested": len(legs),` in the `if eb_legs:` branch; `booked: len(eb_legs)` on the next line. The `else` branch (no early legs) already uses `e.get("legs") or len(legs)` — the carried code's leg count — so only the `eb_legs` branch is wrong.
  - `slips.json` Overnight has 1 leg (Santa Fe DNB); `early_codes.json` Overnight has code KHEXJ6, 10 legs @ 214.53.
- Status: open
- Fix: (live code) in the `eb_legs` carry branch, `"requested": len(eb_legs)`. (Board) the 10 Dec Overnight booking entry is corrected to `requested: 10` by the same repair script as F-258 — the correction applies the fixed booker logic retroactively to the journal; it does not change the code, the legs, or the odds.
- Verifier: (pending) a checklist --final run over the 10 Dec run folder where the Overnight shortfall line passes; plus a regression test that a carried slip writes requested == booked == len(early legs).
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-260 — Slip builder rebuilds the Overnight slip from the post-kickoff-filtered main verdicts instead of carrying the early-pass slip verbatim

- Date: 2026-12-10 (found 10 Dec ~04:00 WAT, gates stage of the 10 Dec main run)
- Severity: HIGH
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/slip_builder.py` `_filtered_pool` (line 1116, pool `eligible_early` drawn from the kickoff-filtered `eligible` list) + `slips_config.json` Overnight category (`build: {kind: top_n, n: 6, pool: eligible_early}`, `never_rebook: true`) + `~/workspace/daily-runs/2026-12-10/early_slips.json` (Overnight, 10 legs) vs `slips.json` (Overnight, 1 leg).
- Claim: The Overnight slip is built by `top_n` from the `eligible_early` pool — the early-pass verdicts that survive `eligible_legs()`, which excludes every leg kicking off at or before `regen_time` ("including Overnight", `eligible_legs` docstring line 1014-1015). By slip-build time the 10 early legs (kickoffs 00:00–03:07 WAT) have almost all kicked off, so the pool holds 1 leg (Santa Fe DNB) and slips.json Overnight is built as a 1-leg slip — while the booker carries the early code KHEXJ6 with 10 legs. Slip-merge then FAILs (booking legs 76914536, 77089418, 77097054, … not in the slips file) and book-verify's shortfall line fails (see F-259). The config's `n: 6` / `max_legs: 6` is also stale — the early slip has 10 legs, so no fixed `top_n` can ever carry it. The Overnight slip in the main board is a RECORD of the already-booked early code, not a fresh build: the builder must carry the early-pass slip verbatim from `early_slips.json`.
- Evidence:
  - `slips.json` Overnight: 1 leg (Santa Fe DNB, sr:match:77435264). `early_slips.json` Overnight: 10 legs. `early_codes.json` Overnight: code KHEXJ6, 10 legs @ 214.53. `booking_2026-12-10.json` Overnight: code KHEXJ6, booked 10 legs.
  - All 10 early legs are in `verdicts.json` with `early_pass_done: true` (verified: 77435264, 77616388, 77435266, 77367784, 77608510, 76914536, 77089418, 77097054, 77630014, 77371714) — the data to carry is present; the builder never reads it.
  - `slip_builder.py:1116-1119`: `if build["pool"] == "eligible_early": pool = [v for v in eligible if v.get("early_pass_done")]` — `eligible` is already kickoff-filtered by `eligible_legs()`.
- Status: open
- Fix: (live code) for the Overnight category (`source: early_pass`, `never_rebook: true`), carry the early-pass slip verbatim: read `early_slips.json` from the run folder (GOAT_RUN_DIR, falling back to the working directory) and use its Overnight legs as the slip's legs, with a note recording the carried code; fall back to the current pool build only when no early slip exists. The config's stale `n: 6` / `max_legs: 6` must not truncate a carried slip (the carried leg count is the early slip's, up to the 40-leg pipeline ceiling). (Board) the 10 Dec slip build re-run carries KHEXJ6's 10 legs verbatim into slips.json Overnight.
- Verifier: (pending) a checklist --final run over the 10 Dec run folder where slip-merge Overnight passes (booking legs ⊆ slip legs); plus a regression test that a run folder with an early slip carries its legs verbatim into the Overnight slip.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-261 — Checklist book-verify treats a recorded `error` as a problem even when the slip is a faithful drop (the F-245 shape the booker itself defines)

- Date: 2026-12-10 (found 10 Dec ~04:05 WAT, gates stage of the 10 Dec main run)
- Severity: MEDIUM
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/run_checklist.py` book-verify (line 1154, `if b.get("error"): problems.append(...)`) + `book_slips_api.py` F-245 faithful-drop path (lines 1181-1190).
- Claim: Book-verify exempts the faithful-drop shape (booked 0, shortfall fully in `unmatched` with allowed reasons, no code, `totalOdds` None) from the no-code problem, the no-codes.json-entry problem, and the shortfall problem — but the error problem (`if b.get("error")`) is unconditional, so a faithful drop that records WHY it dropped still fails. The booker's F-245 comment states the drop shape carries "no 'error' … the checklist's book-verify exempts exactly this shape" — but the E3-failure drop (F-258) MUST record its error (an ambiguous POST is the reason for the drop, and hiding it would be a silent failure). An error on a faithful drop is the reason for the drop, recorded loudly; nothing is claimed booked, so there is nothing unverified to catch. The check's error problem must be skipped exactly when the slip is a faithful drop.
- Evidence:
  - `run_checklist.py:1154`: `if b.get("error"): problems.append(f"{name}: booking error recorded: {b.get('error')}")` — no faithful-drop exemption; `faithful_drop` is computed just above it (lines ~1140-1152) and used for the no-code / no-codes-entry / shortfall problems.
  - `booking_2026-12-10.json` xG 10 (after the F-258 correction): `booked: 0, unmatched: 5 (all bind_error: E3 POST ambiguous), code: None, totalOdds: None, error: "RuntimeError: E3 POST ambiguous: …"` — a faithful drop by every field except the error problem.
- Status: open
- Fix: (live code) one line in run_checklist.py book-verify: `if b.get("error") and not faithful_drop:` — the error problem fires only when the slip is NOT a faithful drop. This does not weaken the check for any booked slip: a slip with a code, booked legs, or an unaccounted shortfall still fails on its error. (Board) the 10 Dec checklist --final passes book-verify for xG 10 as a faithful drop.
- Verifier: (pending) a checklist --final run over the 10 Dec run folder where book-verify passes for xG 10; plus a regression test that a faithful drop with a recorded error passes book-verify while a booked slip with a recorded error still fails.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-262 — Live goat_merge.py stale vs main: the F-228 _best_pick fix and F-233 capture_pick_specifier were merged to main but never live-synced

- Date: 2026-12-10 (found 10 Dec ~05:05 WAT, regression-suite re-run during the 10 Dec main fix)
- Severity: HIGH
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/goat_merge.py` vs `origin/main` (`goat-engine` repo). Live `_best_pick` (line ~675) still flags ANY cut family recorded in evaluated_families as a problem; main's version only flags a cut family marked selected. Live also lacks `capture_pick_specifier` (F-233) and its call in normalise.
- Claim: The F-228 ruling (cut families recorded evaluated-not-selected, 18-key union) was merged to main but the live file kept the old 16-key rule, so `golden_check` failed with fix9_problems=93 (every verdict) and the merge flagged the cut-family records as problems. The live file's own docstrings elsewhere already stated the F-228 ruling — the code and the comments disagreed.
- Evidence:
  - Suite re-run 10 Dec: `golden_check` FAIL, `fix9_pass=0`, `fix9_problems=93`, every verdict `FIX9 PROBLEM ... records cut families: asian_totals, cards_shots_fouls_offsides`.
  - `diff main:files/goat_merge.py live/goat_merge.py` (before sync): main has `cut_selected` + `capture_pick_specifier` + F-228 docstrings; live has the old `if cut:` + no capture function. No live-only additions — a pure sync.
  - The run-folder goat_merge.py is identical to the (pre-sync) live file; the 10 Dec merge ran with the old rule (79 problems). The merge was NOT re-run after the sync because re-running it would overwrite the verifier-promoted verdicts.json and undo the 4 swaps.
- Status: open
- Fix: (live code) synced main's goat_merge.py to live (backup `goat_merge.py.pre-f228-sync-2026-12-10`); live now equals main. The run-folder copy was deliberately left at the pre-sync version — it is the version that produced this run's merge output. (Board) the 10 Dec suite re-run's golden_check passes after the sync.
- Verifier: (pending) full suite green on the re-run; plus a live↔repo sync check for goat_merge.py in the next run's sync step so main-ahead-of-live drift is caught before the merge runs.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-263 — Run-folder module sync gaps: seven modules missing from the 10 Dec run folder, blocking verifier, xG join, checklist, and Telegram sends

- Date: 2026-12-10 (found 10 Dec ~04:40–05:15 WAT, during the 10 Dec main fix re-run chain)
- Severity: MEDIUM
- Source: `~/workspace/daily-runs/2026-12-10/` missing `goat_verifier.py`, `verifier_params.json`, `xg_fetcher.py`, `run_manifest.py`, `goat_errors.py`, `story_validator.py`, `goat_env.py` — all present in `~/workspace/goals/daily-oracle-report-pipeline/files/`.
- Claim: The run folder was synced for the batch drivers and booker but not for the gate/verification modules. Each missing module blocked a step with a ModuleNotFoundError: `goal_verifier.py` (no goat_verifier), `xg_join.py` (no xg_fetcher), `run_checklist.py` (no run_manifest → no goat_errors), the story check (no story_validator, so st-story-rules failed as a module error instead of reporting V-N1), and `send_telegram.py` (no goat_env, so the .env token was not found). Same class as the goat_verifier_* gap already noted in the 10 Dec run log.
- Evidence: each failure reproduced on the command line and fixed by copying the live module into the run folder; after the syncs the verifier passed (PASS_LABELLED), the xG join ran (12/99), the checklist --final exited 0, and Telegram verify succeeded (@goat_punter_bot). The missing modules, each raising ModuleNotFoundError from the run folder before the sync: `goal_verifier.py`, `verifier_params.json`, `xg_fetcher.py`, `run_manifest.py`, `goat_errors.py`, `story_validator.py`, `goat_env.py`.
- Status: open
- Fix: (run folder) copied the seven modules from live into the 10 Dec run folder. (Live code) no code change — the gap is in the run folder's sync step, not in any module.
- Verifier: (pending) the next run's sync step must copy the full gate/verification module set (goat_verifier*, verifier_params.json, xg_fetcher.py, run_manifest.py, goat_errors.py, story_validator.py, goat_env.py) before the gates run; a pre-gates import check would catch a missing module before it blocks a step.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-264 — The closeout/f226 branch's test updates were incomplete: three more test files asserted the stale 16-key schema

- Date: 2026-12-10 (found 10 Dec ~05:00 WAT, regression-suite re-run during the 10 Dec main fix)
- Severity: MEDIUM
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/tests/` — `test_fix2_f8.py` (CANONICAL_FAMILIES, line 41), `test_ne13_family_scores.py` (CANONICAL, line 36), `test_rating_rules.py` (EXPECTED_LIVE_HITS build_batch5.py line numbers, line 55).
- Claim: The f226 branch updated test_fix_dec5_engine.py, golden_check.py, and added test_f226_cut_family_keys.py, but left three stale 16-key assertions: test_fix2_f8's `test_verdict_schema_intact_plus_new_fields` (6 fixtures), test_ne13_family_scores' `test_every_verdict_has_all_16_family_scores`, and the rating-rules tripwire (build_batch5.py ppg/league_position reads moved 532/533 → 535/536 when the F-226 FAM_KEYS entries + comment added 3 lines above them). The suite re-run failed 7 tests + 1 error until these were updated.
- Evidence: suite re-run log `/tmp/goat-suite-2026-12-10-fix.log`: 6× test_fix2_f8 FAIL (evaluated_families has 2 extra keys), 1× test_rating_rules FAIL (got [(535, 'ppg'), (536, 'league_position')] vs expected [(532, 'ppg'), (533, 'league_position')]), 1× test_ne13_family_scores FAIL (sorted keys differ by the 2 cut keys), 1× setUpModule ERROR (golden_check failed — F-262). The failing assertions: `tests/test_fix2_f8.py:270` (assertEqual on evaluated_families), `tests/test_rating_rules.py:141` (tripwire assertEqual), `tests/test_ne13_family_scores.py:173` (assertEqual on sorted keys).
- Status: open
- Fix: (tests) updated the three expected lists to the 18-key union (cut keys last, matching driver order) and re-pinned the tripwire lines to 535/536 with an F-226 comment. These are expected-value updates for a schema that changed by design (F-228 ruling) — no assertion was weakened: the tests still assert the exact key list and the exact line numbers. (Board) targeted re-runs of the four affected test files pass; full suite re-run in progress.
- Verifier: (pending) full suite green on the re-run; the f226 branch should be updated with these three test changes before its PR merges so main's suite stays green.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-265 — Telegram delivery ledger's message 25/26 entries are the early-pass deliveries recorded under report.html/codes_text, blocking the main board's sends

- Date: 2026-12-10 (found 10 Dec ~05:20 WAT, Telegram delivery of the corrected 10 Dec board)
- Severity: MEDIUM
- Source: `~/workspace/goals/daily-oracle-report-pipeline/hidden_files/delivery_ledger.json` entries `2026-12-10|report.html|1115144531` (message 25, sent 2026-12-09T21:50:38Z) and `2026-12-10|codes_text|1115144531` (message 26, sent 2026-12-09T22:49:51Z); `send_telegram.py` send-document hardcodes the ledger artifact name as `report.html`.
- Claim: Message 25 was the 22:00 early-pass WITHHELD page (withheld.html, 3,540 bytes) sent through a path that records it as `report.html`; message 26 was the early-pass corrected board's codes_text. Neither is the main board. But the ledger blocks any later send of `report.html` / `codes_text` for 2026-12-10 as "already SENT", so the main board's Telegram delivery required `--ledger-override` with a resolution note. Same pattern as the unresolved message 17 (8 Dec).
- Evidence: ledger timestamps (21:50Z = 22:50 WAT 9 Dec, the early-pass WITHHELD window; 22:49Z = 23:49 WAT 9 Dec, the early-pass corrected board) vs the main report.html built 05:18 WAT 10 Dec and never sent before. The sends succeeded with --ledger-override: WITHHELD text message 28, WITHHELD page message 29, corrected report.html message 30, corrected codes text message 31. The overrides correctly superseded 28/29 (the WITHHELD pair) with 30/31 (the corrected board).
- Status: open
- Fix: (delivery) used --ledger-override with notes resolving message 25/26 as early-pass deliveries; the corrected board is on Telegram as messages 30/31. (Live code) no code change — but send-document should record the actual filename as the ledger artifact instead of hardcoding `report.html`, so a WITHHELD page send does not masquerade as a report send.
- Verifier: (pending) a read-back of Telegram messages 28–31 confirming the WITHHELD pair and the corrected board pair are the documents sent; plus the send-document artifact-name fix so the next WITHHELD send does not block the next board send.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-266 — Slip-builder F-260 carry checked the config source inside `build`, but slips_config.json carries it at the category level

- Date: 2026-12-10 (found 10 Dec ~04:55 WAT, slip rebuild during the 10 Dec main fix)
- Severity: MEDIUM
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/slip_builder.py` line ~2695 (`cat["build"].get("source") == "early_pass"`) vs `slips_config.json` Overnight category (`"source": "early_pass"` at the category level, `build` has only kind/n/pool).
- Claim: The F-260 carry was implemented but never triggered, because the check looked for `source` inside `build` while the config puts it on the category. The first post-verifier slip rebuild produced an Overnight slip of 1 leg (Santa Fe DNB) instead of the 10-leg early slip — the same defect F-260 was filed to fix.
- Evidence: slip rebuild after the verifier promotion: Overnight 1 leg, odds 1.49; `early_slips.json` Overnight has 10 legs. After widening the check to `cat.get("source") == "early_pass" or cat["build"].get("source") == "early_pass"`, the rebuild produced Overnight 10 legs, identical eventIds to early_slips.json, odds 204.28 (analysed odds; the booked code KHEXJ6 is @214.53 on live odds).
- Status: open
- Fix: (live + run folder) widened the carry check to accept the source at either level. (Board) the 10 Dec slips.json Overnight entry is the 10-leg early slip, verbatim.
- Verifier: (pending) a regression test that a config with category-level `"source": "early_pass"` carries the early slip verbatim (and that a build-level source also works).
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-267 — build_telegram_codes_message.py refuses to write a message when a slip has no code, so an intentionally unbooked slip blocks the Telegram text

- Date: 2026-12-10 (found 10 Dec ~05:22 WAT, Telegram delivery of the corrected 10 Dec board)
- Severity: LOW
- Source: `~/workspace/daily-runs/2026-12-10/build_telegram_codes_message.py` — "xG 10 has 5 legs but no code in codes.json; refusing to write a message with a missing code".
- Claim: The builder treats any codeless slip as an error, but xG 10 is intentionally unbooked on 10 Dec (the E3 POST was ambiguous and must never be retried). The safety check has no way to distinguish "code missing by mistake" from "slip deliberately unbooked", so the Telegram codes text had to be written by hand.
- Evidence: `build_telegram_codes_message.py` exits non-zero with "xG 10 has 5 legs but no code in codes.json; refusing to write a message with a missing code"; the hand-written `telegram_codes_message.txt` lists the 9 codes + Overnight and states "xG 10: unbooked — no code (the booking request failed and was not retried)"; it was sent to Telegram as message 31.
- Status: open
- Fix: (delivery) hand-written message used for 10 Dec. (Live code) no change made — the builder should accept an explicit unbooked-slip marker (e.g. a codes.json entry with status "unbooked" + reason) and render it as "unbooked — no code (reason)" instead of refusing.
- Verifier: (pending) the builder change above, with a test that a deliberately unbooked slip renders correctly and a genuinely missing code still refuses.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-268 — Midday value gate's generic EV branch uses verdict p_win for Handicap legs, so a good leg drops on a phantom −67.0 live edge

- Date: 2026-12-10 (found 10 Dec ~12:55 WAT, full-coverage midday gate run, 87/89 S4 events)
- Severity: HIGH
- Source: `~/workspace/goals/daily-oracle-report-pipeline/files/midday_value_gate.py` live_edge(), the `edge_basis == "EV"` branch: `return p_win * (live_odds - 1.0 / p_win) * 100.0, live_implied, False`.
- Claim: For a Handicap leg the verdict's p_win is the OUTRIGHT win probability of the picked side, not the probability the handicap outcome covers. The EV branch feeds p_win against the handicap odds, producing a large negative live edge even when the price barely moved — the same F-232 defect family as fix (a) (DC), but unhandled for Handicap. Getafe v Inter Club de Escaldes, Handicap Away (+1.0) @3.6: p_win 0.099 (away outright win ~10%), raw_prob 44.1 (handicap cover), live odds 3.33 (−7.5%). Gate live edge −67.0; on a consistent basis the leg still clears the gate: implied-basis raw_prob − live de-vigged implied = 44.1 − 28.5 = +15.6; EV with the cover probability implied by the engine's booking edge (42.3 → p ≈ 0.395) = (3.33 × 0.395 − 1) × 100 = +31.6.
- Evidence: `~/workspace/daily-runs/2026-12-10/midday/value_gate.json` Getafe row (booking_edge 42.3, live_edge −67.0, live_implied_pct 28.5, move −7.5%); `verdicts.json` sr:match:74173354 (odds 3.6, raw_prob 44.1, implied_prob 26.5, p_win 0.099, raw_edge 42.3, edge_basis EV); re-derivation: 0.099 × (3.33 − 1/0.099) × 100 = −67.0 (matches the gate exactly); 0.099 × (3.6 − 1/0.099) × 100 = −64.4 at booking odds — the same formula fails the leg at booking too, so the booking/live bases are inconsistent and the DROP is an artifact, not a value collapse. The Zawisza drop in the same run re-derives clean (implied basis, 79.6 − 77.7 = +1.9).
- Status: open
- Fix: (delivery) Getafe excluded from the pass-3 rebook via the script's FALSE_ALARM set; the leg stays on Lottery KBAZJW and 20,000 odds P5N8NG (re-issued as pass-3 codes minus Zawisza only). (Live code) no change made — the EV branch needs the same treatment as fix (a): for Handicap legs use the cover probability (the engine's raw_edge-implied p, or raw_prob on the implied basis), not p_win. The gate header's "Known limitation" already warns the generic EV branch uses p_win and is "correct for pick legs, which is every DNB leg in practice" — a Handicap pick leg is the counterexample.
- Verifier: (pending) the live-code fix above, with a regression test: a Handicap EV-basis leg with p_win far below the cover probability and a <10% price move must keep its live edge on the same basis as its booking edge (or at least not drop while raw_prob − live implied ≥ +3).
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation).

### F-269 — Staged regen layout omitted the Tier-1 chain, so Tier 1 was silently unavailable and three_odds built empty

- Date: 2026-12-09 (found 9 Dec during the PR #83 F7 re-pin work, regen e2e on the 2 Dec board)
- Severity: HIGH
- Source: regen e2e live run ne15-e2e-k554b0rd (md5 ad27e28f) on the 2 Dec board
- Claim: The staged regen layout omitted `goat_scoring.py` / `goat_pricing.py` / `model_core.py`, so `tier1_ratings` could not import `goat_scoring` and the Tier-1 `three_odds` pool built empty in the report rebuild — while the booker rebuilt it with 5 legs and refused the mismatch. The earlier reading of that run (8 slips, no '3 odds', "the fitted labels starve the Tier-1 pool") was wrong; the pool was never starved, it was never staged.
- Evidence: repo `files/tests/test_regen_e2e.py` (F-269 CORRECTION comment, recorded in the F7 re-pin); the staged Tier-1 chain is `goat_scoring` / `goat_pricing` / `model_core` beside `tier1_ratings.py`.
- Status: fixed
- Fix: stage the Tier-1 chain (goat_scoring / goat_pricing / model_core) in the regen layout so three_odds builds 5 legs on the fitted board too. Landed with the PR #83 re-pin commit 923ccf7.
- Verifier: repo regen e2e runs 9 Dec (ne15-e2e-nsp7o68y, ne15-e2e-ub7pxz1i) both rebuild slips with '3 odds' at 5 legs; live regen e2e run ne15-e2e-ozbt__ei likewise builds '3 odds' with 5 legs.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation); originally filed live as F-250 — renumbered because the repo's F-250 is the frozen 'Or Under' finding (PR #88).

### F-270 — Verifier audit prices confidence with the stale interim band table while the engine uses the fitted map (8 slip categories empty)

- Date: 2026-12-09 (found 9 Dec ~08:20 WAT, F-270 fix + delivery agent)
- Severity: HIGH
- Source: live `goal_verifier_evidence.py:192` `BAND_DISCOUNTS = {0: 33, 10: 23, 20: 18, 30: 15, 40: 11, 50: 11, 60: 9, 70: 12, 80: 12, 90: 12}` (old interim map) vs live `goat_scoring.py:106-116` `F7_INTERIM_BANDS` with `band_gap()` at :176 picking the fitted table when `F7_INTERIM_ENABLED` is True (:128)
- Claim: The audit recomputes confidence with the interim discounts, so it disagrees with the recorded fitted confidence on 113 legs (`CONF_FORMULA_MISMATCH` x113; audit tally 4 SUPPORTED / 112 WEAKLY_SUPPORTED / 6 NOT_SUPPORTED). Slip eligibility requires SUPPORTED (`slip_builder.py:963-966`), so 8 of 10 slip categories built empty and the 9 Dec board was WITHHELD. The repo has the same stale table (repo `files/goal_verifier_evidence.py:192`, `_band_discount` at :273).
- Evidence: fix in live `goal_verifier_evidence.py` (`_band_discount` now delegates to `goat_scoring.band_gap`); post-fix verifier `--promote` run (live files dir): audit tally flipped to 80 SUPPORTED / 36 WEAKLY_SUPPORTED / 6 NOT_SUPPORTED, `CONF_FORMULA_MISMATCH` 113 -> 11, verifier PASS_LABELLED; slips rebuild then produced 10 slips with legs (116 legs, all 108 regular legs matching a SUPPORTED audit verdict); corrected board delivered 9 Dec ~08:53 WAT (Telegram messages 21/22/23). Full run record: `RESULT-3.md` in the rederive staging dir. Logs: `~/workspace/scratch/goat-fix-plan-2026-12-08/week3/phase-c-round2/rederive/logs/verifier_main2.log`, `slipbuild3.log`, `checklist_delivered.log`.
- Status: fixed
- Fix: live `_band_discount` now delegates to `goat_scoring.band_gap` (single source of truth — follows the flag and any future flip), with the `BAND_DISCOUNTS` literal kept only as a fallback if the import fails; nothing else in the verifier touched. Residual: 11 legs still carry `CONF_FORMULA_MISMATCH` because their recorded confidence was computed under the interim map by a batch path (batch-side stale confidence, not a verifier bug) — owed to the fix team. Repo back-port on branch `feat/fix-f249-audit-band-table` (same change + re-pinned tests) — PR pending at time of writing.
- Verifier: (pending) repo PR merged and a future live sync confirming the live fix is not clobbered; full live suite re-run after the re-pins shows only the 3 known non-blocking failures.
- Register note: Ported from the live register on 10 Dec 2026 (findings-register reconciliation); originally filed live as F-249 — renumbered because the repo's F-249 is the oracle _grade_full finding.

### F-271 — Only ~10% of offered markets are scored and no board header figure or floor exists (D-20)

- Date: 2026-12-10 (found in the ORACLE audit, ORACLE-AUDIT.md §6 item 14 / A6 item 13; GOAT AI equivalent measured 10 Dec 2026)
- Severity: HIGH
- Source: ORACLE-AUDIT.md §6 item 14, A6 item 13; `~/workspace/scratch/oracle-audit-2026-12-09/v2-probe/boards-2026-12-09.md` (ORACLE Top39 census); GOAT AI run files `~/workspace/daily-runs/2026-12-08/` and `2026-12-09/` (events.json, verdicts.json, analysis_results/batch_*_candidates.json)
- Claim: Most ingested markets are never scored and the board never says so. ORACLE's boards scored 29.9% of markets both days (8 Dec: 5,471 of 18,287; 9 Dec: 4,925 of 16,453, as printed in ORACLE's Top39 census). The GOAT AI equivalent, counted from GOAT AI run files with one market = one market at one line, was 10.3% on 9 Dec 2026 (3,206 of 31,089 offered entries scored) and 3.3% on 8 Dec (1,217 of 37,432) — the 8 Dec figure is a lower bound, because only batch 6 persisted its scored-candidate list that day. No board header published any scored-share figure and no floor existed.
- Evidence: census recomputed from the run files with the D-20 definitions (offered = distinct (fixture, market name, outcome names) entries in events.json for verdict fixtures; scored = an entry with at least one persisted scored candidate naming that fixture, market and outcome — matching is exact: all 6,456 persisted 9 Dec candidates matched an offered line, zero unmatched). Largest 9 Dec residue: Player Fouls Won 952, Player Fouls 889, player shots/offside props 784 each. The 29.9% figures are ORACLE-side (ORACLE's own acquisition and market universe) and are not reproducible on GOAT AI data under any unit — they are the reason for the floor, not the GOAT AI measurement.
- Status: fixed
- Fix: new `files/scored_share.py` (stdlib only) computes the census per run — offered / scored / logged-only entries, share vs the 95% floor, residue itemised by market name, fixtures without an offered payload listed; a census that cannot be computed reports unavailable with the reason, never a zero. `files/build_report.py` publishes the share as a dashboard stat and a header paragraph with a plain BELOW-the-floor flag and the residue table, and writes `scored_share.json` for the checklist. New non-blocking checklist item `an-scored-share` (`files/run_checklist.py`, `files/run_checklist.json`) records the figure; non-blocking by design, because at landing the share is ~10% and a blocking gate would withhold every board. The floor is a published target with a visible flag, not a gate.
- Verifier: 8 new regression tests in `files/tests/test_scored_share.py` (share arithmetic, at-floor pass, below-floor flag + residue in the header, missing events / no candidate files report unavailable not zero, payload-missing fixture listed, duplicate entries counted once, scored_share.json round-trip) — all pass. End-to-end: the 9 Dec board rebuilt in staging renders "Markets scored: 3206 of 31089 (10.3%). BELOW the 95% floor." with the residue table; the checklist sets an-scored-share FAIL (non-blocking) with the figure as evidence. Full suite: did not run to completion — killed twice by the environment, not by a test failure. First attempt SIGTERM after ~19 min (1,587 ok lines, no failures); second attempt died ~46 min in at 2,868 ok lines during test_story_selector, with no summary and no traceback, while the VM ran 18 agents against the 5-agent cap (the same overload killed the D-12/D-16 suites). The only failures in the partial run were the 2 pre-existing test_golden_master_e7 failures (frozen inputs/events.json hash), which fail identically on the clean base aa1f87b. Touched modules: 117 tests OK. Live: new tests 8/8 OK, register-parse module 11/11 OK.
- Register note: Filed as part of decision D-20 (Peter adopted 10 Dec 2026 ~15:03 WAT).

### F-272 — Enrichment steps report nothing by name and a missing step either aborts the run or passes silently (D-28)

- Date: 2026-12-10 (found in the ORACLE audit, ORACLE-AUDIT.md A6 item 23; GOAT AI equivalent verified on disk 10 Dec 2026)
- Severity: MEDIUM
- Source: ORACLE-AUDIT.md A6 item 23; repo `files/enrich_v2.py` (2,836 lines), `files/early_enrich_v2.py`, `files/gate_enrichment_v2.py`; live run folders `~/workspace/daily-runs/2026-12-08/` and `2026-12-09/`
- Claim: The enrichment chain had no per-step status summary and no partial flag. enrich_v2.py kept per-family coverage counts and a `failures` list, but no step reported by name and no file said which step was missing — both days ran PARTIAL with named missing steps on the ORACLE side while GOAT AI's gaps were visible only by digging through coverage counts. Worse, a missing step was either fatal or silent: a second throttle trigger raised SystemExit(3) and killed the whole run, and a slate-wide F-230 absence (season_goals_scored_per_match missing everywhere) raised SystemExit and killed the run too — while the gate that actually protects the board (gate_enrichment_v2.py check 8) was not wired into any live cron, so the failure lived in the wrong place.
- Evidence: 9 Dec `statsGapFill` partial true, 599,023 ms (ORACLE heartbeat, firsthand, per ORACLE-AUDIT.md A6 item 23); enrich_v2.py `_parallel_collect` raised SystemExit(3) on the second throttle trigger (pre-fix line ~254); both enrichers raised SystemExit on the F-230 condition (pinned pre-fix by tests/test_f225_f230_enrichment.py `test_slate_wide_absence_fails_the_run`); no `enrichment_summary` file existed anywhere in repo or live files (verified by search 10 Dec 2026).
- Status: fixed
- Fix: D-28 gap-fill orchestrator pattern (adopt the pattern, not the sources). Both enrichers now wrap every step (match_statistics, match_timeline, lastxextended, livescore, sportlist_validation, enrichment_standard, coverage; the early enricher has five — no lastx/livescore) with _step_begin/_step_end and write enrichment_summary.json / early_enrichment_summary.json via atomic_write: each step with status ok/partial/missing/failed, counts, duration, note; top-level `partial` true when any step is not ok; `missing_steps` naming the steps that produced nothing. The second throttle trigger now records the step as failed (counters["throttle_aborted"], never-attempted ids counted as failed so fetched + cache_hit + failed == needed still holds) and returns the partial results instead of raising SystemExit(3); the retry logic (halve workers, back off 30 s, retry once) is unchanged. The F-230 condition is recorded instead of fatal: enrichment_standard goes partial with missing_inputs ["season_goals_scored_per_match"] and a loud warning, exit 0. The gate reads the summary (load_enrichment_summary) and attaches missing_steps + enrichment_partial to its record on both PASS and BLOCKED; all gate checks stay hard — check 8 still blocks analysis when season attack is absent slate-wide.
- Verifier: 19 new regression tests in files/tests/test_d28_gapfill_orchestrator.py (throttle-abort returns partial out with the invariant intact, clean run unchanged, step-record shape, fetch-status rules, summary builder partial/missing logic, source-structure guards, gate summary loading + record fields) — all pass, plus the 8 updated F-230 tests (test_slate_wide_absence_recorded_not_fatal, test_gate_still_blocks_on_slate_wide_absence) — 27/27 pass. End-to-end (synthetic dry runs 10 Dec 2026, ~/workspace/scratch/d28-gapfill/dryrun/): clean run on 2 real 10 Dec fixtures (AC Omonia Nicosia v Celtic, Alkmaar v Sturm Graz) with 48 pre-seeded gismo cache files — exit 0, enrichment_summary.json partial=false, all 7 steps ok with counts (stats 20/20 cache hits, timelines 24/24, lastx 4/4, livescore 2 fetched live, sportlist Verified). F-230 run on the same fixtures with stats_season_uniqueteamstats stripped — exit 0 (previously SystemExit), F-230 WARNING printed, summary partial=true, enrichment_standard partial with missing_inputs ["season_goals_scored_per_match"]. Gate on the F-230 folder — BLOCKED with the record carrying enrichment_partial=true (missing_steps []); gate_matrix_test.py 10/10 pass, including case (i) season_attack_absent still failing on season_attack_coverage.
- Register note: Filed as part of decision D-28 (Peter adopted 10 Dec 2026 ~15:55 WAT).

### F-273 — coverage_v2.json carries a hardcoded "date": "2026-12-06", so the gate's staleness check fails every later run (found during D-28)

- Date: 2026-12-10 (found 10 Dec 2026 during the D-28 synthetic dry run)
- Severity: MEDIUM
- Source: repo `files/enrich_v2.py:2897` and `files/early_enrich_v2.py:1538` (`"date": "2026-12-06"` in the coverage dict); `files/gate_enrichment_v2.py` staleness check; dry-run folder `~/workspace/scratch/d28-gapfill/dryrun/2026-12-10-d28-f230/`
- Claim: The coverage file's `date` field is a hardcoded literal from the 6 Dec run, never the run date. Any run of the current scripts writes coverage dated 2026-12-06, so the gate's staleness check (coverage date must equal the run date) fails every run after 6 Dec — even a fully complete, fresh enrichment. The D-28 dry run proved it twice: with --date 2026-12-10 the gate blocked on `coverage date='2026-12-06', run date=2026-12-10 (stale file)`; with --date 2026-12-06 it blocked on the generated_at_utc being outside the 6 Dec window. The two staleness inputs (date field and generation time) can never agree for a run after 6 Dec. The gate_matrix_test.py case (f) passes only because its fixture hand-writes the coverage date as 2026-12-06.
- Evidence: enrich_v2.py:2897 and early_enrich_v2.py:1538 `"date": "2026-12-06"`; gate output on the F-230 dry-run folder under both --date values (see Claim); gate_matrix_test.py case (f) fixture.
- Status: fixed
- Fix: (F-273, branch feat/f273-coverage-date) Both enrichers derive the coverage date from the run folder instead of the literal: `"date": os.path.basename(WORK.rstrip(os.sep))` in `enrich_v2.py` (was :2959) and `early_enrich_v2.py` (was :1546). WORK basename, not RUN_TS date: a repair re-run after midnight must still write the run date, and RUN_TS is "now" (UTC) so it could be the next day; the rstrip guards a trailing slash on WORK, matching the gate's own handling. `early_enrich_v2.py` also gains the `GOAT_RUN_DIR` override for WORK that `enrich_v2.py` already had — without it the derived date would still have been 2026-12-06 on a direct (unstaged) early run. Live run-folder copies are unaffected (staging already rewrites the literal to the run date there, which is why live coverage files carry the right date); this fixes the canonical files for direct runs, dry runs and fresh checkouts. Tests: files/tests/test_f273_coverage_date.py (5 tests: no hardcoded literal, derived-expression pin, early WORK override pin, AST-evaluated derivation on two run dates, end-to-end subprocess run of both enrichers on a minimal 1-fixture synthetic folder on two run dates); fail-before confirmed (11 failures on pre-fix code).
- Verifier: (verified 10 Dec 2026) Fresh synthetic dry run: the D-28 F-230 fixture re-run with the fixed enricher writes coverage date 2026-12-10, generated_at_utc 2026-12-10T18:08:17Z; the gate run on it passes staleness (`coverage date=2026-12-10, generated_at_utc=2026-12-10T18:08:17Z (2026-12-10 19:08 WAT, 0.0 h old)`) and BLOCKs only on the real check season_attack_coverage (F-230: goals_scored_per_match absent slate-wide in that fixture, by design). Gate matrix 10/10; neighbours green.
- Register note: Found during decision D-28; deliberately not fixed in the D-28 PR (out of scope — D-28 is the orchestrator pattern, and the gate is not wired into any live cron, so no live run is affected).

### F-274 — xG has no provenance weighting and no FotMob live refresh (D-26)

- Date: 2026-12-10 (found in the ORACLE audit, ORACLE-AUDIT.md A6 item 21; GOAT AI equivalent measured 10 Dec 2026)
- Severity: HIGH
- Source: ORACLE-AUDIT.md A6 item 21; `~/workspace/scratch/oracle-audit-2026-12-09/v2-probe/data-sources.md` §4 (corrected 9 Dec 2026 ~08:17 WAT); GOAT AI run files `~/workspace/daily-runs/2026-12-08/` and `2026-12-10/` (verdicts.json, xg_join_2026-12-10.json, xg_prep_2026-12-10.json)
- Claim: Expected-goals data was used with no weight for where it came from. ORACLE's 8 Dec board: 166 records, side-level real/real 113, proxy_shots/proxy_shots 46, None/None 7, genuine Understat/FotMob pairs rare. GOAT AI had no provenance rule at all: the story selector hardcoded `xg_w_used = 0.5` (the legacy ORACLE sidecar weight) for every fixture regardless of source; `model_core.lambdas_from_team_records` was xG-first all-or-nothing with no down-weighting; `derived.json` team records carried no provenance field; and the 22:00 prep fetched FootyStats only (10 Dec: 40/40 teams, 170 rows, 12/99 verdicts with xG), with no FotMob refresh, so teams outside the top 40 had no live xG at all.
- Evidence: `files/story_selector.py:1032` (pre-fix) `feats["xg_w_used"] = 0.5  # real xG weight (0.25 proxy / 0 mirrored)`; `files/model_core.py` `lambdas_from_team_records` returned pure-xG lambdas whenever all six HxG/AxG values were present; 10 Dec run folder `xg_join_2026-12-10.json` (ok, 12/99 verdicts with xG) and `xg_prep_2026-12-10.json` (sources `["footystats"]`, 719 → 441 credits remaining); live `xg_team_urls.json` (67 teams, 0 with a FotMob URL).
- Status: fixed
- Fix: new `files/xg_provenance.py` (the E9 rule as code: real 1.0, proxy 0.5, mirrored 0.25, none 0.0; `GOAT_PROXY_XG` modes drop/reduce/full, default reduce; a pair's weight is its weaker side; blend `(1 - w) * rate + w * xg`, ORACLE `blended()`). `story_selector.py` derives the weight from the FotMob record's provenance (real → 1.0, per-side weights, pair weight + kind + source + per-side weights on the verdict) — the hardcoded 0.5 is gone, so story lambdas move for FotMob-covered fixtures. `model_core.py` `lambdas_from_team_records` blends `(1 - w) * goals + w * xG` at 0 < w < 1 (loud ValueError when the blend needs split means instead of inventing them) and drops xG to goals-only at w = 0 with the reason recorded. `football_data_loader.py` stamps `xg_src: "football-data"` + `xg_kind: "real"` on the Use-4 xG block. `xg_fetcher.attach_xg` gains a `key` param (default `"xg"`) and `xg_join.py` joins FotMob rows under `verdict["xg_fotmob"]` (own field, never mixed) with a `fotmob` coverage block in the report. New `files/fotmob_xg_refresh.py` (02:00, uncovered teams only, cap 10, budget 150/chunk, discovery 40 credits, appends to the same rows file + manifest, never touches the manifest's `status`/`run_date`/`stopped_early` so it cannot poison the join's freshness gate) plus `crons/daily/goat-fotmob-xg-refresh__daily@02:00:00.md` and a pipeline step 6a wording update. The runtime scheduled job for the 02:00 refresh still needs creating from the cron file (repo file is the definition, not the job itself).
- Verifier: 33 new regression tests in `files/tests/test_d26_xg_provenance.py` (weights, modes, pair rule, blend, model-core proxy/mirrored/drop/full/unknown-kind, story real/proxy/none/one-sided lambdas, loader stamp, join second source) and `files/tests/test_d26_fotmob_refresh.py` (selection, discovery, merge dedupe, append + manifest update, stopped_early never poisons the manifest, refused leaves prep files untouched, missing/stale manifest fails, nothing-to-do is ok) — all pass. Affected modules pass: xg join/prep/fetcher/slip, item8 model, loader, story selector + slices + option E + corners abstention (305 tests across the affected modules, plus 18 + 21 under discovery for the two ci_skip modules). Full suite: CI on the PR is the gate (no local full-suite run — the VM runs parallel agents' suites and full suites OOM-kill there).
- Register note: Filed as part of decision D-26 (Peter adopted 10 Dec 2026 ~15:51 WAT). Renumbered F-273 → F-274 on rebase: D-28 landed F-272 (gap-fill orchestrator) and F-273 (hardcoded coverage date) on main first (PR #101). D-21 still holds F-272 on its unmerged branch, so a F-272 collision is pending when D-21 lands.

### F-275 — One code served two products and odds-target slips kept target names while achieving far less (D-21)

- Date: 2026-12-10 (found 10 Dec, D-21 verification on disk; audit evidence 30 Nov)
- Severity: HIGH
- Source: ORACLE-AUDIT.md §6 item 15, A6 item 14; `slip_builder.py` slips_document(), `book_main_slips.py` merge_codes_doc(), `build_report.py` main(), `run_checklist.py` book-verify, `build_telegram_codes_message.py` BOOKING_KEYS.
- Claim: A slip's name, definition and code were not one-to-one. On the 30 Nov board one code (TBH3MK) served two products (Top 20 and "1000 odds", both 19 legs at 835.00), three products were all called "Top 40", and the two board files disagreed on basic counts (76 vs 75 selections, 46 vs 47 no-bets). GOAT AI had its own instance on 5 Dec: twenty_thousand_odds and defensible_10 held the same 10 legs and were booked twice under shared code YZ36X0 (hundred_odds / lottery_ticket shared Y1W4XM). And an odds-target slip that fell short kept its target name: the 9 Dec "20,000 odds" slip booked 12 legs at 99.59 and was delivered as "20,000 odds"; the 20,000-odds slip achieved 20.81 / 22.48 / 28.96 / 96.00 / 684.32 / 108.39 / 448.18 / 99.59 on 2–9 Dec and only reached its target on 10 Dec. Root causes: slips.json dropped the internal name (only the display name was written), so every downstream consumer re-derived internal↔display from the config display map, a hardcoded BOOKING_KEYS map, or SLIP_DISPLAY_TO_NORMALIZED; the booker had no guard (merge_codes_doc would silently map two names to one code); and no rename-on-shortfall logic existed anywhere. A second, subtler instance: the 10 Dec 100-odds slip was in-band at analysis (88.77) but fell to 56.99 after booking, so a build-time rename alone would still have sold it as "100 odds".
- Evidence: 9 Dec delivered Telegram message ("20,000 odds — WR8NCW — 12 legs @99.59"); 2–9 Dec twenty_thousand_odds achieved odds from codes.json/slips.json; 10 Dec delivered message vs slips.json (100-odds 12 legs @88.77 → 11 legs @56.99; 1000-odds 24 @874.10 → 23 @571.72; Lottery 40 @84,752.94 → 39 @51,245.71; 20,000-odds 31 @22,068.78 → 30 @14,510.38; Defensible 10 @58.98 → 9 @38.22); Opp-1 comment in slip_builder.py (5 Dec YZ36X0/Y1W4XM); repo files/tests/test_d21_one_name_one_code.py (37 tests, incl. the 9 Dec 99.59 case and the YZ36X0/TBH3MK shapes).
- Status: fixed
- Fix: (D-21, branch feat/d21-one-name-one-code) slip_builder.py: achieved_display_name() renames an odds-target slip below its band floor to its achieved odds (2 decimals, thousands-separated; overshoot keeps the target name); _record stores display_name/renamed; slips_document writes "name" = display name + "category" = internal name; ensure_unique_display_names() disambiguates rename collisions; validate_product_identity() enforces the one-to-one rule. book_main_slips.py: the booked display name is re-evaluated from the BOOKED totalOdds in _book_one (incl. journaled-skip and never_rebook paths); merge_codes_doc keys codes.json by the booked display name, writes slips[] entries with "category" = internal name + "display_name", and raises on an identity violation; verify_against_slips matches by "category". build_report.py renders the achieved name, carries "category" into slips.json, and resolves a slip's code across the three codes-map keyings (achieved name, config display name, internal name) via _slip_code() — the full suite caught the missing fallback (a renamed slip's code under its config display name showed a placeholder). run_checklist.py keys slips by "category", accepts internal names, resolves codes.json keys via the slips.json display→category map, and FAILs book-verify on a duplicate code. build_telegram_codes_message.py resolves bookings by "category" and never attaches a renamed slip's booking to its stale target name. Tests: files/tests/test_d21_one_name_one_code.py (37 tests, incl. 4 code-resolution cases across the three keyings).
- Verifier: (pending) PR merged + CI green; live sync when the pipeline is quiet with diff verification; first post-sync morning board shows renamed slips where they fall short and no duplicate code.
- Register note: F-272 was taken by D-28 and F-274 by D-26 (xG provenance) while this branch was in flight, so D-21 takes F-275, the next free number after F-274; filed as part of decision D-21 (Peter adopted 10 Dec 2026 ~15:07 WAT).

### F-276 — Both Halves Under 1.5 "No" priced from the Poisson total, never from a counted half-time rate (22 picks, wrong glossary definition)

- Date: 2026-12-10 (found 30 Nov audit Issue 9; D-18 decided 10 Dec ~14:59 WAT, Peter tapped "Adopt")
- Severity: HIGH
- Source: ORACLE-AUDIT.md §6 item 8, A6 item 11; `oracle-side/30nov-audit.txt` Issue 9; GOAT AI `analyse_batch1-4.py` `build_cands` bh block, `build_batch5.py:881`, `analyze_batch6.py:850`, `build_early_analysis.py:427` (`bhu_no_direct`), `story_selector.py` `build_legs` bh block (`half_probs["p_bhu15_no"]` from `half_probs_from_tensor`).
- Claim: The Both Halves Under 1.5 "No" probability was priced from half lambdas anchored to the match total (Poisson), or blended 50/50 with football-data measured rates where covered — never from a counted rate of 2+-goal halves. 22 picks were made on the 30 Nov story board on a rate that was never computed (29% of 76 selections), and the picks file's glossary misdefined the market: "Both Halves Under 1.5 No — This market wins when each half has 1 goal or more" (that is both-halves-to-score; "No" wins when at least one half has 2+ goals). The adjudication rejected or modified all 5 tested fixtures (0-for-5). The same behaviour was live on the 10 Dec board: 4 Both Halves picks, all priced from the tensor. The board's Method note already claimed "Both Halves rates come from half-level data only" while the code priced from the total.
- Evidence: 10 Dec 2026 live check (`/tmp/d18_check_10dec.py`, recomputed from cached season fixtures): Real CD Espana v Olimpia (shipped 84.2%) and Alajuelense v Saprissa (shipped 80.7%) have NO half-time data at all — the market is unavailable under the new rule; Omonia v Celtic measured 83.3% (home 6/9, away 5/5) vs shipped 74.3%; Hajduk Split v Nordsjaelland measured 56.2% (home 5/8, away 5/10) vs shipped 68.3% (12 points overstated). Football-data covered 1 of 95 fixtures on 10 Dec (1.05%), so it cannot be the primary source. The 30 Nov picks file does not survive, so the 22 picks cannot be reproduced from surviving files — the 10 Dec check is the reproducible evidence.
- Status: fixed
- Fix: D-18 (PR: branch `fix/d18-both-halves-measured-rate`). Shared helper `goat_pricing.measured_both_halves_no_rate` — mean of the two teams' empirical rates of 2+-goal halves; football-data season rates first, else goal-timing halves last-10 counts, both sides n>=5 (H2H/Bradford floor); None when no source yields a rate for both teams. `halves_split` in `enrich_v2.py` + `early_enrich_v2.py` now emits `two_plus_goal_half_matches` per side. Batches 1-4, 5, 6 and the early analysis price the Under 1.5 No ONLY from the measured rate (gate: no candidate when None, family record "Not publicly available"); the Yes side stays Under-direction, banned by rule 17. The story selector builds the leg only from the measured rate (rate + n + source ride on the leg and the story verdict); the merge carries the rate from the batch candidate onto the merged verdict. The board card prints the measured rate with sample sizes and the correct definition; the raw-data dropdown carries a measured-rate row; the Method note states the correct definition. The Both Halves Over 1.5 / Over 0.5 variants stay Poisson-priced (priced-only, never in the rule-19 set) — out of D-18's scope as decided; a follow-up can gate them on per-half 2+ rates. The old `bhu_no_direct` field and the tensor `p_bhu15_no` remain as dead diagnostics only.
- Verifier: new `files/tests/test_d18_both_halves_measured_rate.py`, 22/22 pass (helper incl. the fd 0-1 "pct" trap, story gate incl. leg priced at 83.3% vs tensor 72.2%, board card + raw rows, source pins for all 7 batch files + merge + enrichment writers). Full suite NOT run locally — VM load 9.4 at run time (other agents' suites running; D-16 OOM lesson: serialize heavy suites); CI on the PR is the gate.
- Register note: Filed 10 Dec 2026 with the D-18 fix (decision D-18, ORACLE vs GOAT AI decisions walkthrough). Renumbered F-272 -> F-275 on the rebase onto main dc5c37e (D-28 took F-272 first), then F-275 -> F-276 on the rebase onto main 7ea8051 (D-21 merged F-275 first, PR #107). Note: D-25's open PR #99 also files F-276 — whichever merges second renumbers.

### F-277 — No plausibility gate on rate fields; H2H stored as a pre-aggregated average (D-25)

- Date: 2026-12-10 (found in the ORACLE audit, ORACLE-AUDIT.md §6 item 6 / A6 item 19; 30 Nov audit Issues 4-5)
- Severity: HIGH
- Source: ORACLE-AUDIT.md §6 item 6, A6 item 19; `~/workspace/scratch/oracle-audit-2026-12-09/oracle-side/30nov-audit.txt` (Issues 4-5); GOAT AI code `files/story_selector.py` (H2H block in `central_estimate`, `_rate()` / `_count_rate()` in `build_features`), `files/enrich_v2.py` (H2H block)
- Claim: There was no plausibility gate between ingestion and modelling. The 30 Nov audit found a corrupted head-to-head average of 11 goals per game driving the number-one pick of the day (AFC Chindia Targoviste v SCM Ramnicu Valcea, "Both Halves Under 1.5 — No" @ 1.22, justified by "Head to head averages 11 goals, winning 100% of meetings"); Latina v Grosseto was shown at 5 goals/game and Carshalton v Whyteleafe at a 100% H2H win rate. H2H was a fixed "8 meetings" default appearing 118 times, it moved expected totals by up to ~23% (Septemvri Sofia v Levski 2.15 -> 2.64), and no dates were shown. GOAT AI did not have the live failure mode — in production `stats.h2h` is a 1-element gismo envelope, so the old `len(h2h) >= 4` test never fired and the H2H adjustment was dead code — but the same gaps existed: no bound on any rate field, H2H stored only as aggregates (`meetings`, `avg_goals`) with no meeting list behind the average, and no competition, recency or move cap on the adjustment.
- Evidence: `files/story_selector.py` H2H block pulled the total toward the meetings' average with weight n/(n+20) and no cap, no same-competition check, no 36-month check and no plausibility bound; `_rate()` and `_count_rate()` returned any numeric rate unchecked; `files/enrich_v2.py` stored only `meetings` / `home_wins` / `draws` / `away_wins` / `avg_goals`. Gismo versusrecent shape verified on `~/workspace/daily-runs/2026-12-10/` (96 events, 99 envelopes): each past meeting carries `_id`, `_tid` / `_utid` (competition), `periods.ft` scores and `time.uts` — everything the list needs. Under the D-25 rules the two sampled fixtures with past meetings (Rennes v GNK Dinamo Zagreb, 1 meeting 20/12/07; RSC Anderlecht v Hoffenheim, 1 meeting 30/01/25) both give zero adjustment (too few / too old / cross-competition).
- Status: fixed
- Fix: new `files/rate_quarantine.py` (stdlib only, pure functions): `check_rate()` enforces per-competition bounds on every rate field — goals-family rates (goals for/against, xG, H2H average) capped at max(6.0, 2x league mean total), count-family rates capped at impossibility values (corners 15, cards 10, shots 40, fouls 35, offsides 12 per team per game, all floored at 0.0); `distill_h2h()` normalises the gismo envelope (or flat legacy list) into a match list (match_id, kickoff_uts, date, competition tid/utid, home/away goals, total_goals, uids) plus the qualifying subset (same competition by tid or utid, within 36 months before kickoff); `h2h_average()` recomputes the mean from the list, never trusting a stored average; `apply_quarantine()` records the field, sets thin_data and appends a thin_reason. `files/story_selector.py`: xG rates are gated at computation (a quarantined xG pg becomes None, which `_blend()` and `central_estimate` already handle); `_rate()` / `_count_rate()` check the resolved/raw rate and fall back to the league mean on quarantine; `build_features` distills H2H so `feats["h2h"]` holds qualifying meetings only and `feats["h2h_all_matches"]` keeps the full audit list; `central_estimate` requires >= 3 meetings, re-checks the average against the bound (quarantined averages move nothing), and caps the move at 10% of the total, logging meetings / average / weight / most-recent date / capped flag. `files/enrich_v2.py` now stores the `matches` list (plus `qualifying_meetings` and `most_recent`) alongside the aggregates, via the shared distill function with an inline fallback of the same shape when the module is absent (old run-folder copy). Without the module the selector fails closed: H2H moves nothing and the fixture is flagged thin.
- Verifier: 17 new regression tests in `files/tests/test_d25_h2h_quarantine.py` — the Chindia 11-goals average is quarantined (thin_data, `quarantined_fields` holds h2h_avg_goals, `feats["h2h"]` empty, total unmoved vs the no-H2H control, and the fixture stays thin through `select_fixture` so the slip builder cannot take it); 2 meetings 8 years apart move nothing; fewer than 3 recent meetings move nothing; cross-competition meetings are excluded; old meetings do not qualify but recent ones do; the flat legacy shape does not qualify (deliberate contract change); a 3-meeting 5.0-goals average applies but caps at 10% (most_recent logged); the average recomputes from the stored list; goals / xG / corners rates quarantine to the league mean (or None for xG) and legitimate rates are untouched — all pass. `files/tests/test_story_selector.py` full packet updated to the production envelope shape (4 recent same-competition meetings, totals 3/2/4/2, avg 2.75, preserving the old pull) — 74/74 pass. Enrich smoke check on 3 real 10 Dec versusrecent envelopes (both code paths): record keys identical, stored avg recomputes exactly (2.4, 1.5, 4.67), 2015 meetings correctly qualify 0. Full suite (local, pre-rebase): Ran 3,440, 3,361 ok, 4 failures + 1 error — all pre-existing or environmental, none from this change: 2x test_golden_master_e7 (stale frozen corpus inputs/events.json hash — pre-existing, D-20 note; D-21 proved the same 2 on pristine main), 1x test_regen_e2e dry run (driver gained book/checklist stages the test does not expect — pre-existing on pristine main, D-21 proved), 1x test_ne13 setUpModule JSONDecodeError in a golden dump (scratch corruption from concurrent suites on the shared VM, not code), 1x register count (branch staleness, resolved by this rebase). Targeted re-run on the rebased branch: D-25 17/17 pass.
- Register note: Filed as part of decision D-25 (Peter adopted 10 Dec 2026 ~15:47 WAT). Renumbered F-273 → F-277 on rebase onto main d344c81: D-28 landed F-272 (gap-fill orchestrator) and F-273 (hardcoded coverage date) first (PR #101), D-26 landed F-274 (PR #102), D-21 took F-275 (PR #107), D-18 took F-276 (d344c81).

### F-278 — Half-scoped markets and Clean Sheet / Win to Nil were offered but had no family, no price and no grading rule (D-27)

- Date: 2026-12-10 (found in the ORACLE audit, ORACLE-AUDIT.md A6 item 22; GOAT AI equivalent measured 10 Dec 2026)
- Severity: MEDIUM
- Source: ORACLE-AUDIT.md A6 item 22; GOAT AI run files `~/workspace/daily-runs/2026-12-08/` (scores.json re-scored 9 Dec, 166 picks) and `2026-12-10/` (9+10 Dec offered-market counts from the Phase 1 catalogue audit, `files/market_catalogue.json`, 320 offered markets).
- Claim: Three groups of offered markets had no home in the engine. (1) Half-scoped markets — 1H/2H 1X2 (167 fixtures each), 1H Double Chance (165), 1H Home/Away O/U (149 each), 2nd Half Home/Away Team Total (148 each) — were priced by ORACLE but never picked, and GOAT AI had no builder for them (its 8 Dec board had 46 halves picks — 2nd Half Double Chance 19, Away To Win Either Half 10, 1st Half Over/Under 8, Home To Win Either Half 5, 2nd Half Total 4 — but no 1H 1X2, no 1H DC, no half team totals). (2) Clean Sheet / Win to Nil — 15 offered markets (Home/Away Team Clean Sheet 195 each, Home/Away Team Win To Nil 151 each, Home/Away/Draw Or Any Clean Sheet 150 each, HT Home/Away to Win to Nil Yes/No 165 each, 1st/2nd Half Home/Away Clean Sheet 164 each, 2nd Half Home/Away to Win to Nil Y/N 165/116) — had no family key, no pricing and no grading rule at all, so no pick could ever come from them. (3) Two filing disagreements: the merge filed 1H Double Chance under double_chance while batch 6 filed it under halves, and the merge filed "2nd Half - Home Team Total" under second_half_goals while its Away twin filed under team_totals. A fourth gap was found while wiring batch 6: extract_batch6.py's KEEP set dropped every clean-sheet market, so batch 6 could never have priced the family even with a builder.
- Evidence: 8 Dec scores.json (GOAT AI re-scored, 166 picks): 7 Excluded Goals legs, 5W/2L (odds 1.23–1.56); ORACLE 8 Dec: Excluded Goals 22 legs, 19W/3L, 86%, +9.0% ROI. Half-market offered counts from the 9+10 Dec catalogue audit (148–167 fixtures per market). Clean-sheet offered counts from the same audit (116–195 fixtures per market). The KEEP gap was proved on disk: packets held 0 clean-sheet names while events.json had them on 22 of 27 batch-6 fixtures.
- Status: fixed
- Fix: (D-27, branch feat/d27-half-scoped-clean-sheet) Clean Sheet / Win to Nil joins the whitelist as the 21st family (WHITELIST_FAMILIES in goat_merge.py; the 17th family is Draw-or-BTTS, landed by Phase 1, PR #95 merged 10 Dec 2026). New grading keys and grade branches in grading.py (halves:1x2:fh/sh, team_totals:fh/sh, clean_sheet:team, clean_sheet:team:fh/sh, clean_sheet:win_to_nil, clean_sheet:win_to_nil:fh/sh, clean_sheet:or_any — the Or-Any combos grade directly from the FT score; missing half-time score grades not_gradeable, never a loud failure; an unrecognised clean-sheet spelling has no key and raises NoGradingRuleError per D-12). Candidate builders in batches 1–6 and the early driver, all behind the GOAT_D27_NEW_MARKETS flag (default off, board byte-identical); pricing off the exact Poisson grid (clean sheet) and the half lambdas (half markets). Filing fixes: 1H Double Chance files under halves in the merge (was double_chance); half team totals file under team_totals in the merge and in batch 6's fam_of. extract_batch6.py KEEP gains all 15 clean-sheet names (+ a GOAT_RUN_DIR override for BASE, NE13 pattern). Story map entries in story_selector.py (Clean Sheet / Win To Nil resolve by side; no story arm produces them yet — Phase 2 work). convert_families.py deliberately NOT changed: it is the frozen 2 Dec migration script and stays at 18 keys (Phase 1 ruling). Tests: files/tests/test_d27_half_scoped_clean_sheet.py (15 tests: grading keys/grades, missing-HT not_gradeable, unknown-shape loud failure, register/map/key-list source checks, flag on/off subprocess driver run on a 1-fixture hermetic stub); the four 19-key lists updated to 22 keys (test_f226, test_fix_dec5_engine, test_ne13_family_scores, test_fix2_f8).
- Verifier: (pending) PR merged + CI green; live sync when the pipeline is quiet with diff verification; first post-sync board with GOAT_D27_NEW_MARKETS flipped shows half-scoped and clean-sheet candidates priced and a clean-sheet pick grading.
- Register note: F-275 was taken by D-21 (PR #107 merged 10 Dec 2026), F-276 by D-18 and F-277 by D-25 (PR #99 merged 10 Dec 2026) while this branch was in flight, so D-27 takes F-278, the next free number after F-277; filed as part of decision D-27 (Peter adopted 10 Dec 2026 ~15:53 WAT, "Adopt in order" — Excluded Goals already live, then half-scoped markets, then Clean Sheet / Win to Nil).

### F-279 — Closing-odds sweep covers SELECTION verdicts only, misses the midnight boundary, and never counts missing closes (D-14)

- Date: 2026-12-10 (found while implementing D-14; ORACLE-AUDIT.md A6 item 7)
- Severity: HIGH
- Source: `closing_odds.py` `capture_due` / `due_verdicts` (verdicts only) and `closing_snapshot_driver.py` `run` (verdicts only); the two standing sweep crons `goat-closing-sweep-t20` (T-20 jsonl) and `goat-closing-snapshot-t30` (T-25..35 E3) both select SELECTION verdicts only; `t30m_snapshot_driver.py` exists in repo and live but no cron runs it and `closing_snapshots/` is empty in the 8, 9 and 10 Dec run folders.
- Claim: (1) A fixture analysed but without a shipped pick never becomes due, so it never gets a closing price — the sweep population is the shipped picks, not the scored candidates, so calibration and closing-line value are computed on a biased subset. (2) A 00:00-00:35 WAT kickoff's T-20/T-30 windows fall before midnight, when the sweep cron reads that day's folder, so its close can land nowhere: verified for Universitario de Deportes v Alianza Lima, 9 Dec 00:00 WAT (`sr:match:77507664`) — in 9 Dec `early_verdicts.json` but 0 rows in the 8 Dec jsonl and absent from 8 Dec `closing_prices.json`. (3) No tick or run artifact anywhere records missing closes, so a gap is invisible: `scoring.py`/`clv.py` treat a missing close per-pick as never-zero but there is no per-run sweep coverage report. The audit's "1,637 rows on 8 Dec" is ORACLE's sweep count, not GOAT AI's (GOAT AI 8 Dec `closing_prices.json.gz`: 160 events, 154,492 entries; 8 Dec jsonl: 215,940 rows).
- Evidence: 9 Dec 2026 run folder, computed on disk 10 Dec: 144 acquired fixtures (`events.json` 143 + `early_events.json` 7, 6 overlapping); 142 verdict events, all SELECTION; 2 acquired fixtures with no verdict at all — `sr:match:72597058` Kuching City FC v Borneo Samarinda and `sr:match:73085408` BG Tampines Rovers v Cong an TP Ho Chi Minh (ASEAN Club Championship 12:30 WAT, also absent from `story_verdicts.json`); jsonl 136 distinct events; `closing_prices.json` 129 events (135,725 entries); 4 verdict events with NO close in either artifact — `sr:match:73961800` URA FC v Bul FC 18:00 Over/Under Over 1.5; `sr:match:76769898` AEL Limassol v Enosis Neon Paralimni FC 18:00 1X2 Home; `sr:match:77136654` FC Bravos do Maquis v Wiliete SC 16:00 Excluded Goals 4; `sr:match:77507664` Universitario de Deportes v Alianza Lima 00:00 Both Halves Under X.5 No. Missing count for 9 Dec: 4 of 142 scored candidates (2.8%). Standalone proof run of the new summariser reproduces it exactly: `scored_candidates 142, scored_with_close 138, scored_missing 4, acquired_fixtures 144, acquired_no_verdict 2, final True`.
- Status: fixed
- Fix: branch `feat/d14-closing-odds-sweep`: new `files/closing_sweep_summary.py` (per-tick records in `<run-dir>/closing_sweep_ticks.jsonl`; `finalize()` writes `<run-dir>/closing_sweep_summary.json` with explicit counts including a missing count of zero; consults the previous day's artifacts for events kicking off before 01:00 WAT — the test is in WAT because run folders are WAT dates, a 00:00 WAT kickoff is 23:00 UTC the day before); `closing_odds.py` gains fixture-driven due (`due_fixtures`, `capture_due(fixtures=..., attempted_out=...)`, loads fixtures + next-day early files on late-night ticks); `closing_snapshot_driver.py` gains the same (`run(fixtures_paths=..., tick_summary=...)`, `snapshot_event(ko=...)`); `t30m_snapshot_driver.py` deliberately NOT wired into any cron (out of scope — noted for a follow-up). Regression tests `files/tests/test_closing_sweep_d14.py` (18 tests incl. the WAT-midnight prev-day case). Two pre-existing test doubles updated for the new `capture_due` kwargs: `test_closing_odds_f1.py` (6 stubs forward `**kwargs`) and `test_e3_score_path.py` (explicit `fixtures=`/`attempted_out=` params, keeping its fail-loudly explicit signature).
- Verifier: (pending) PR merged and live sync; the per-run summary file to be confirmed on a live run folder after sync; `t30m_snapshot_driver.py` still unwired (follow-up, not a regression).
- Register note: filed as F-279, the next free number after F-278 (D-27) merged; F-276 (D-18), F-277 (D-25) and F-278 (D-27) merged while this branch was in flight, so the entry was renumbered twice (F-275 at first filing, F-276 after the first rebase, F-279 now). F-271 was the next free number at dispatch time. F-273 is claimed twice in flight (D-28 coverage_v2 stale date, D-25 H2H plausibility gate) — a collision for the reconciler.

### F-280 — xG prep manifest written only at the end, so a killed run left no manifest and the board shipped goals-only (D-56)

- Date: 2026-12-09 (found in the 9 Dec checklist: acq-xg-fresh FAIL)
- Severity: HIGH
- Source: 9 Dec run folder `~/workspace/daily-runs/2026-12-09/` (checklist.json acq-xg-fresh FAIL; `xg_join_2026-12-09.json` status failed; no `xg_prep_2026-12-09.json` in the folder; `prep_2026-12-09.json` xg block status failed); `files/xg_prep.py` (pre-fix).
- Claim: The 22:00 prep's xg_prep.py run was SIGTERM-killed after ~65 min (22:11–23:17 WAT) and left no manifest and no rows file, because run() wrote the manifest ONLY at the end (or on two early failure paths). The join then refused to run ("manifest missing or unparseable: freshness unprovable, refusing to join") and the 9 Dec board shipped goals-only. Structural cause: the 22:00 prep job has timeout_secs 3600 for the whole job, while _run_cli_chunk had timeout=3600 per chunk — one hung chunk could eat the whole job. Chunk 0 (40 teams) produced no CLI output (refused/crashed, chunk file left behind); chunk 1 was written 23:11 WAT and its CLI run was still in progress when the kill landed. The 10 Dec prep worked (status ok, 170 rows, 40/40 teams, credits 719→441), so this was a one-day kill, not broken wiring.
- Evidence: prep_2026-12-09.json xg block (status failed, chunk 0 no output, chunk 1 in flight at kill); 9 Dec folder has football_data_prep_2026-12-09.json (a different file) but no xg_prep_2026-12-09.json; checklist.json acq-xg-fresh FAIL with evidence "xG step failed loudly; board shipped goals-only: manifest missing or unparseable". Two suspect team-URL mappings in the same prep record (Inter mapped to Inter Club d'Escaldes, Slovan Bratislava to FC Slovan Hlohovec) are a separate dormant risk — the 10 Dec rows file (170 rows) contains no Inter/Slovan rows, so no wrong-team xG shipped — and are NOT fixed here.
- Status: fixed
- Fix: (D-56, branch feat/d56-checklist-fixes) xg_prep.py writes the manifest at start (status "started", after team selection) and rewrites it after every chunk (rows/teams_with_rows/chunks_done/refused_chunks); SIGTERM/SIGINT during the chunk loop records the kill (signal, chunks done, rows collected) in the manifest before exiting 1; each CLI chunk is bounded by CHUNK_TIMEOUT_SECS = 1500 s and a timeout is a recorded chunk error so remaining chunks still run; early failure paths set status "failed" explicitly through the same _write_manifest helper. Tests: files/tests/test_d56_checklist_fixes.py (5 xg_prep tests: manifest before chunks run, hung chunk times out and the next still runs, all chunks timeout writes a refused manifest, chunk timeout bounded at 1500 s, SIGTERM handler writes a failed manifest).
- Verifier: (pending) PR merged + CI green; live sync when the pipeline is quiet with diff verification; next prep run after sync leaves a manifest even if killed, and a hung chunk is recorded as a chunk error instead of killing the job.
- Register note: F-279 was taken by D-14 (PR #109 merged 10 Dec 2026) while this branch was in flight, so D-56 takes F-280, the next free number after F-279; F-278 was taken by D-27 (PR #110 merged 10 Dec 2026).

### F-281 — Early-pass story verdicts lost when the main run overwrote story_verdicts.json: 121 story lines for 122 verdicts (D-56)

- Date: 2026-12-09 (found in the 9 Dec checklist: st-story-line FAIL)
- Severity: HIGH
- Source: 9 Dec run folder `~/workspace/daily-runs/2026-12-09/` (checklist.json st-story-line FAIL: "report has 121 story lines but the board has 122 verdicts"; verdicts.json 122 verdicts; story_verdicts.json 121 verdicts; `sr:match:77507664` present in early_events.json and early_analysis.json with a SELECTION verdict but absent from the main run's events.json/fixtures.json); `files/story_selector.py` (pre-fix).
- Claim: The missing card was sr:match:77507664 (Universitario de Deportes v Alianza Lima, Liga 1, kickoff 9 Dec 2026 00:00 WAT), an early-pass fixture. The story selector runs BEFORE the merge (pipeline step 5b) reading only <run>/events.json, so it produced 121 verdicts. The early pass's story verdicts were written to the run-folder root story_verdicts.json and overwritten by the main run at 06:07:27 UTC. The merge_early_story_verdicts mechanism exists and the CLI supports --merge-early-story, but it expects <out>/early_story/story_verdicts.json — a path nothing writes (no early_story/ directory exists in the 9 Dec or 10 Dec folders) — and pipeline step 5b never passes the flag. The same failure happened on 7 Dec ("9 of 11 early verdicts missing, merged by hand" per the merge docstring) and was fixed by hand; the mechanism was built but never wired.
- Evidence: 9 Dec folder file counts and the 77507664 presence/absence above; the early checklist confirms the early story ran (its st-story-rules evaluated, FAILing on V-T1 thin-data flags, not V-N1). Reproduced with live code: main run over a folder holding an early story_verdicts.json drops the early-only verdict.
- Status: fixed
- Fix: (D-56, branch feat/d56-checklist-fixes) story_selector.py main() stashes a pre-existing story_verdicts.json to a temp file (outside the run folder) before run_board overwrites it, then merges its early-only verdicts back in via the new _merge_stashed_early_story helper (main wins on overlap); the stash is removed in a finally (runs even when the existing block returns 1 on failure). No cron change needed — the fix works with the current wiring (early writes the run-folder root, main overwrites the root); the early_story/ path remains supported via --merge-early-story. Tests: files/tests/test_d56_checklist_fixes.py (4 story tests: stash merges early-only verdicts, no stash is a no-op, stale run_date stash not merged, main() end-to-end preserves the early verdict for sr:match:77507664).
- Verifier: (pending) PR merged + CI green; live sync when the pipeline is quiet with diff verification; next board with an early-pass fixture carries its story line (story lines == verdicts).
- Register note: filed as part of decision D-56 (Peter approved 10 Dec 2026 ~17:12 WAT, "FIX THEM").

### F-282 — V-N1 validator exempted only a slip literally named "non-senior", but D-17 ships the slip as "NONSENIOR" (D-56)

- Date: 2026-12-09 (found while verifying D-56 item 2 against the 9 Dec board)
- Severity: MEDIUM
- Source: 9 Dec run folder `~/workspace/daily-runs/2026-12-09/` (checklist.json st-story-rules FAIL: 5 non-senior fixtures in senior slip "100 odds"; full repro with live code gives 19 violations — 8 distinct non-senior fixtures across "100 odds", "1000 odds", "Lottery ticket", "20,000 odds"); `files/story_validator.py` V-N1 loop (pre-fix); `files/slips_config.json` (display "NONSENIOR", name "nonsenior").
- Claim: D-17's routing (story_selector.slip_routing) works — all 8 fixtures route to ["Non-senior"] with senior_eligible False — but the validator's V-N1 exemption compared against the literal "non-senior", so the live "NONSENIOR" slip was treated as a senior slip. Moving the 8 fixtures' 19 legs to a slip named "NONSENIOR" in a copy still tripped V-N1 19 times. The first live board with the NONSENIOR slip (22:00 early pass, 10 Dec 2026) would have false-positived V-N1 on the NONSENIOR slip itself.
- Evidence: 9 Dec run folder ~/workspace/daily-runs/2026-12-09/checklist.json (st-story-rules FAIL) and slips.json: the 8 fixtures — sr:match:73684710 (Gillingham FC Reserve v Swansea City U21, development, Data 55), 72523590 (Sevilla FC v Granada CF, women_club, 55), 72652520 (HB KOEGE W v FC Copenhagen, women_club, 39), 73734908 (West Ham U21 v KRC Genk, development, 39), 72523582 (SD Eibar v Logrono United, women_club, 55), 72652526 (FC Nordsjaelland v Broendby IF, women_club, 39), 77320780 (Hapoel Nir Ramat Hasharon v Hapoel Petah Tikva Nahum, development, 39), 72962422 (FC Felgueiras 1932 U23 v FC Penafiel, development, 55). Reproduced with live code (files/story_validator.py V-N1 loop + files/run_checklist.py slip_legs_by_name): 19 violations before the fix; after the fix, 19 legs moved to NONSENIOR, 0 V-N1 fails, 0 fails total.
- Status: fixed
- Fix: (D-56, branch feat/d56-checklist-fixes) story_validator.py gains _is_nonsenior_slip(name), which ignores hyphens, spaces and underscores when comparing, so "NONSENIOR", "Non-senior" and "non-senior" all match; the V-N1 loop uses it instead of the literal comparison. Senior slips still fail V-N1. Tests: files/tests/test_d56_checklist_fixes.py (2 validator tests: all name variants exempt, senior slip still fails).
- Verifier: (pending) PR merged + CI green; live sync when the pipeline is quiet with diff verification; first live board with the NONSENIOR slip passes V-N1.
- Register note: filed as part of decision D-56 (Peter approved 10 Dec 2026 ~17:12 WAT, "FIX THEM").

### F-283 — Evidence audit recomputed confidence from raw_prob for every family, so DC/DNB legs whose confidence is built from P(win) were false-flagged CONF_FORMULA_MISMATCH (D-75)

- Date: 2026-12-10 (found while re-checking the 11 stale-confidence picks, D-75)
- Severity: MEDIUM
- Source: `files/goal_verifier_evidence.py` `_check_arithmetic` (the two `_confidence_recompute(raw, ...)` call sites); the 9 Dec 2026 board `~/workspace/daily-runs/2026-12-09/verifier_result_2026-12-09.json` (07:18 UTC pre-fix run, 113 mismatch) and `verdicts.json` (142 verdicts); `~/workspace/scratch/goat-fix-plan-2026-12-08/DECISIONS.md:1134` (D-75) and `week3/phase-c-round2/rederive/RESULT-3.md` §2, §10.
- Claim: The audit always re-derived confidence from the not-lose probability (`raw_prob`), but batches 4-6 compute DC/DNB confidence from P(win) of the favoured side (5 Dec 2026 §2(c)), so every such leg was flagged CONF_FORMULA_MISMATCH even though its confidence was exactly right. The 9 Dec board carried 11 such legs: 6 were genuinely stale (their confidence matched the old interim band map, not the fitted one — the 9 Dec batches ran with a stale run-folder `goat_scoring`, before the F7 flip landed; the D-70 run-folder staging fix covers that vector) and 5 were false flags (all Double Chance, batches 5-6, confidence matches the fitted recomputation from P(win) to 0.0-0.4 pts). A family-based P(win) rule in the audit would NOT fix it: the same market gets a different basis depending on which batch built the fixture (batches 1-3 use not-lose for DC/DNB, batches 4-6 use P(win)), and the 10 Dec board proves it — DC leg `sr:match:77097054` "Draw or Away" has its confidence computed from raw, not P(win).
- Evidence: Re-check of all 11 legs with the live `goat_scoring` module (fitted map, `F7_INTERIM_ENABLED = True`): legs 1-6 (1X2 x3, corners x1, handicap x2) match the interim recomputation within 0.0-0.5 pts and should be ~11-12 pts higher under fitted maths (75.1, 75.8, 66.9, 62.3, 57.3, 66.5); legs 7-11 (all Double Chance) match the fitted recomputation from P(win) to 0.0-0.4 pts (32.7, 40.4, 36.2, 31.7, 25.2). Re-price at closing odds (`closing_prices.json`, 129 fixtures): legs 1-6 edge at close +31.6, +29.0, +25.8, +19.4, +14.9, +11.4 (all positive); leg 7 EV edge at close +12.3 (positive); legs 8-11 EV edge at close -16.8, -9.8, -2.7, +0.2 (no value). The DC re-price reproduces the recorded value_edge to 0.1 at recorded odds, so the formula is verified. Verdicts: 7 PASS (legs 1-7), 4 STILL FAIL on value, not staleness (legs 8-11). The staleness itself is cured for all 11 — the interim staleness is dead on the current board: the 10 Dec board (100 verdicts) has 0 interim matches, 97 fitted-from-raw matches, and 3 neither (2 thin-discount inconsistency, 1 2nd-half-DC basis the verdict does not record).
- Status: fixed
- Fix: branch `feat/d75-stale-confidence`: every batch driver records `conf_basis` (points) on each pick — batches 1-3 and the early driver record the not-lose probability (`raw_pct`), batch 4 records `conf_raw_pct` (P(win) for DC/DNB, raw otherwise), batch 5 carries its already-computed `conf_basis` through the pick record, batch 6 records `conf_raw` on the candidate and the pick record; `goat_merge.py` carries `conf_basis` on the normalised candidate dict (all three shapes) and the story-swap path copies it onto the swapped verdict, so a swapped pick keeps its basis; `goal_verifier_evidence.py` `_check_arithmetic` re-derives from `verdict.get("conf_basis", raw_prob)` (fallback to raw for boards before this fix — old behaviour unchanged). No behaviour change to any confidence value: the basis is recorded, not unified (batches 1-3 still use not-lose for DC/DNB while 4-6 use P(win) — unifying that is a separate decision, flagged as a D-75 follow-up).
- Verifier: 13 new regression tests in `files/tests/test_d75_stale_confidence_basis.py` — the 11 real legs (6 cluster-1 pass under fitted+basis=raw with the re-checked confidence, and fail with the stale recorded one; 5 DC pass under fitted+basis=P(win)), a DNB synthetic, a 2nd-half-DC synthetic (basis = 2H win prob), the no-conf_basis fallback (old behaviour), and the merge candidate normalisation carrying conf_basis in all three shapes — all pass. Targeted re-runs: `test_goal_verifier_evidence` and `test_adapter_merge` suites pass.
- Register note: Filed as F-283, the next free number after F-279 (D-14, merged as 5ff74b8) with F-280/F-281/F-282 claimed in flight by D-56 (PR #112, rebase agent renumbering after the F-279 collision); filed as part of decision D-75 (approved 10 Dec 2026 ~17:55 WAT).

### F-284 — Zero-target slate crashes the main enricher with NameError: name 'add' is not defined

- Date: 2026-12-10 (found while probing F-273)
- Severity: MEDIUM
- Source: `files/enrich_v2.py` per-fixture assembly loop (lines 2098-2552 on main c48a305): the binding `add = distill_additions(ev)` sits inside the `if ev["eventId"] in per_fixture_last:` block (line 2126), but `add["pitch_size"]` / `add["travel_distance"]` are read unconditionally in `match_context` (lines 2533-2541), and the re-bind `add = rec["distill_additions"]` comes after that use (line 2552).
- Claim: On a slate with zero target fixtures (no fixture has a played match before kickoff under the FIX2 target rule — e.g. an acquisition that returns nothing), the first fixture never enters the `per_fixture_last` branch, so `add` is unbound when match_context reads it and the run dies in assembly with `NameError: name 'add' is not defined` at enrich_v2.py:2533. On a mixed slate the same shape silently reuses the previous fixture's `add`, so a non-target fixture's pitch_dimensions / travel_distance would carry the previous fixture's values instead of its own.
- Evidence: Reproduced on current main (c48a305) with a synthetic 2-fixture zero-target run folder (`~/workspace/scratch/enricher-zero-target/zero-target/2026-12-11/`): `target fixtures: 0`, traceback `File ".../enrich_v2.py", line 2533, in <module> "pitch_dimensions": val(add["pitch_size"], ...` `NameError: name 'add' is not defined`, exit 1. Post-fix the same folder runs to `DONE enrich_v2`, exit 0, with 2 well-formed records (non_goal_rates honestly "Not acquired", pitch_dimensions / travel_distance None + "Not publicly available", goals_scored_per_match 1.4/1.2 so the F-230 gate passes).
- Status: fixed
- Fix: branch `feat/enricher-zero-target-crash`: one added line — `add = rec["distill_additions"]` right after `rec["distill_additions"] = distill_additions(ev)` (which already runs for every fixture), so `add` is bound before any unconditional use. The inner binding at line 2126 stays (the cross-check loop above it needs it); target fixtures still compute distill_additions twice, as before. No other behaviour change. The early enricher does NOT share the crash: it re-binds `add = rec["distill_additions"]` (line 1297) before its first unconditional use (tactical, line 1302).
- Verifier: 2 new regression tests in `files/tests/test_enrich_v2_zero_target.py` — a structural guard (`add` bound before the first unconditional use) and an end-to-end subprocess run of the enricher on a synthetic zero-target folder (exit 0, "DONE enrich_v2", both records well-formed, coverage target 0, date = run date).
- Register note: Filed as F-284, the next free number after F-283 (D-75, merged as 396ec57).

### F-285 — No pick-level edge gate: a pick with negative calibrated edge can ship

- Date: 2026-12-10 (found while building Phase 3 of the story-first rebuild)
- Severity: HIGH
- Source: `files/goat_scoring.py` `decide_pick` (line 1223 on main c48a305) and the pick logic in `files/analyse_batch1.py`, `files/analyse_batch2.py`, `files/analyse_batch3.py`; the `value_gate_passes` (+3) calls in the batch drivers.
- Claim: No pick path enforced a calibrated-edge floor. Batches 1-3 pick the maximum calibrated `value_edge` among eligible candidates with no floor; `decide_pick` (used by batches 4-6, the early driver and the merge) picks the maximum edge among eligible candidates (raw_prob >= 50%) with no edge gate. A pick whose calibrated edge is at or below 0 — our estimated chance of winning below the chance the odds imply — could ship. The plan's "old live gate (raw edge of at least +3)" premise is imprecise: every `value_gate_passes` call in the batch drivers sits in the rule-18 Asian Handicap pivot qualifier (an Under-direction pick landing on an AH line), not in any pick path, so it never gated a pick.
- Evidence: Read of the pick paths on main c48a305 (no edge floor in any of them) plus the Phase 3 proof re-derivation over the recorded 9 and 10 Dec boards (`files/phase3_proof.py`): on those two boards every recorded batch 1-3 pick already had value_edge > 0 (0 gated picks differ, 0 become No bet), so the missing gate was dormant there — the defect is in the code path, not in those two boards. The pivot hole was live in code: the AH +3 qualifier reads the RAW edge while the band discount (9-33 pts) can push the calibrated edge to 0 or below, and the alternative pivot fallback had no edge check at all, so either landing could ship an ungated pick.
- Status: fixed
- Fix: branch `feat/phase3-edge-gate-fallthrough` (Phase 3 of the story-first rebuild; D-01 edge gate, decided 10 Dec 2026): new rollout flag `GOAT_PHASE3_EDGE_GATE` (default OFF) with `phase3_edge_gate()` helper and pure `edge_gate_passes(edge)` = edge > 0.0 in `goat_scoring.py`; `decide_pick` gates the pool at calibrated edge > 0, the story picks from the survivors, and falls through the ordered story markets (then the next story) until a gated market is found — No bet only when no story-aligned market passes, with `no_bet_reason_code` "no_positive_edge" (new `NO_BET_CODES` entry in `validate_board.py`); batches 1-3 gate their picks and both pivot landings; the merge-time binding re-pick respects the gate; batches 4-6 and the early driver record the gate No-bet reason instead of the misleading `no_markets`/`data_void` codes.
- Verifier: 39 new tests in `files/tests/test_phase3_edge_gate.py` (all pass); proof script `files/phase3_proof.py` re-derives the gate and fall-through over the recorded 9 and 10 Dec boards — PROOF: PASS (242 fixtures, 204 comparable; every flag-ON pick has edge > 0; 16 new No bets, all carrying `no_positive_edge`; 137 flag-ON merge swaps, 126 of them fall-through; flag-OFF re-derivation reproduces the recorded board on 198/204 fixtures with the 6 residuals proven to be Goal Verifier swaps from the verifier's own `swapped_verdicts_<date>.json` records; flag-OFF dump identical to base code on all 204 comparable fixtures).
- Register note: Filed as F-285, the next free number after F-284 (zero-target enricher crash, merged as 037121e).

### F-286 — The API booker still keys codes.json by the analysis name, not the booked display name (D-21 gap)

- Date: 2026-12-10 (found by the D-21 live sync, which synced the rule into book_main_slips.py, build_report.py, build_telegram_codes_message.py, run_checklist.py and slip_builder.py but left book_slips_api.py — the live booker, pipeline step 8 — open)
- Severity: HIGH
- Source: `files/book_slips_api.py` on main bb20faf — the codes merge at lines 1429-1431 (`merged_codes[name] = entry["code"]`, where `name` is the slips.json analysis name), the slips[] entry at line 1436 (`{"category": name, ...}` — the display name conflated into the internal-name field, no `display_name` field at all), the `--verify-codes` map-only check at line 1005 (assumes map keys are internal names), and `journal_code` at line 1126 (no `display_name` in the journal entry).
- Claim: Four D-21 violations in the live booker's codes writing. (1) The codes map was keyed by the slips.json analysis name, so a slip in-band at analysis but short at booking was sold under its target name: on 10 Dec 2026 the 100-odds slip was 88.77 at analysis (inside the 80-125 band) but booked at 56.99 after legs dropped — codes.json would still say "100 odds" while the board said "56.99 odds". The rename must be re-evaluated from the BOOKED odds, not the analysis odds. (2) slips[] entries carried `{"category": <display name>}` with no `display_name` field. (3) Nothing validated the merged codes, so two products sharing one display name or one code (the 5 Dec YZ36X0 shape) were written silently. (4) The `--verify-codes` map-only check assumed codes-map keys were internal names, so a display-named key was re-verified as a second "map only" product.
- Evidence: Read of `files/book_slips_api.py` on main bb20faf — the codes merge at lines 1429-1431 (`merged_codes[name] = entry["code"]`), the slips[] entry at line 1436 (`{"category": name, ...}`), the `--verify-codes` map-only check at line 1005, `journal_code` at line 1126; 0 `display_name` references in the file (verified on the live copy too); the 10 Dec real case (100-odds 88.77 -> 56.99); and the fail-before run of `files/tests/test_d21_booker_keying.py` — 8/8 fail on pre-fix code, including the codes assertion `{'3 odds': 'TEST01', '100 odds': 'TEST02'} != {'3 odds': 'TEST01', '32.00 odds': 'TEST02'}` and `AttributeError: module 'book_slips_api' has no attribute '_display_name_for'`.
- Status: fixed
- Fix: branch `feat/d21-booker-keying`: port of book_main_slips.py's D-21 keying (PR #107) into `files/book_slips_api.py` — guarded `slip_builder` import (fail-open: booking never blocks on naming); module-level `_display_name_for` (re-evaluates from the BOOKED odds via `achieved_display_name` on the internal name, with ` — Part N` for split parts), `_internal_name_for`, `_would_be_total` (for faithful drops with no booked total, the achieved figure is the product of the bound legs actually submitted), `_booked_leg_key` (twin of the sibling's), and `_validate_merged_codes` (port of the sibling's, raising `ValueError` before writing); `--config` flag with the sibling's defaulting; a stamping loop after the booking loop that adds `display_name` + `category` to every log entry (additive only — the F-258 faithful-drop shape from PR #120 is untouched); the codes merge rewritten as a port of `merge_codes_doc` (map keyed by booked display name, slips[] with category + display_name, never_rebook guard preserved, existing entries preserved); the `--verify-codes` map-only check now matches map keys against both `category` and `display_name` and prints the display name; `journal_code` records `display_name`. One deliberate divergence from the sibling, disclosed here: the sibling's `_validate_merged_codes` iterates `for disp_name, cat in display.items()` where display is {internal: config-display}, mapping internal -> display — the wrong way round for a display->category lookup, so a legacy internal-name key for the same product with the same code would raise there. This port maps config-display -> internal, per that function's own docstring; the sibling is left as-is (aligning it is a separate job). No booking behaviour changed: no E3 call changes, no retry changes, no F-258 shape changes.
- Verifier: 8 new tests in `files/tests/test_d21_booker_keying.py` — fail-before 8/8 fail (4 failures + 4 errors) on pre-fix code, 8/8 pass after the fix (rename in codes.json, duplicate display name raises before writing, legacy slips.json without category, verify-codes no double-count, E3 faithful drop still stamps identity, plus direct pins of the three helpers including the legacy internal-name key cases); neighbours 174/174 pass (`test_book_slips_api` 10, `test_d21_one_name_one_code` 37, `test_e3_score_path` 36, `test_run_checklist` 68, `test_build_report` 17, `test_e4_telegram` 6 — the last needs the shared tests-dir path, so it only runs in the combined run; run alone it fails at import on `ci_skip`, a pre-existing quirk unrelated to this change).
- Register note: Filed as F-286, the next free number after F-285 (Phase 3 edge gate, merged as bb20faf).

### F-287 — OddsPapi calls bypassed CallCounter: ~229 December calls went through the helper CLI directly, so the 250/month quota was exhausted without warning (D-13 follow-up)

- Date: 2026-12-10 (found while fixing the D-13 quota exhaustion; the December quota was already exhausted, HTTP 429 REQUEST_LIMIT_EXCEEDED, 250/250 used)
- Severity: HIGH
- Source: `files/sharp_closing.py` `fetch_via_helper` / `open_stream_via_helper` (pre-fix: no counter parameter, never recorded); `files/capture_fixture_ids.py` `fetch_fixtures_window` (its own subprocess to the helper CLI, bypassing sharp_closing entirely); `files/call_counter.py` `CallCounter` (the quota counter — `record_checked()` is check-then-record, `record()` alone performs no gating); `files/scoring.py` `score_board` (passed `sharp_counter` only when `sharp_cfg` was set; when CallCounter creation failed, `sharp_counter=None` and the calls still happened, uncounted). The helper CLI itself is `~/workspace/custom-connectors/custom.oddspapi/bin/oddspapi.py` (one HTTP call per invocation, one endpoint, one `urlopen` to `https://api.oddspapi.io`).
- Claim: Counting was the caller's responsibility, via optional `counter` parameters, and four paths never passed one: (1) the two transports never recorded anything themselves; `record_discovery_call` / `record_live_call` were no-ops when `counter=None`, so any caller that forgot the counter made uncounted calls. (2) `fetch_sharp_history` / `fetch_sharp_history_detailed` had no counter parameter at all, so any caller other than `pull_sharp_history` made uncounted history calls. (3) `capture_fixture_ids.fetch_fixtures_window` shelled out to the helper CLI directly, a duplicate transport, counted only via an optional counter in `capture()`. (4) `fetch_sharp_close` recorded discovery + live only if a counter was passed; with `counter=None` the calls still happened, uncounted. The F5a test header records ~232 unbudgeted, unrecorded quota calls from live-sampling settled picks in `score_board`; the brief counts ~229 December calls through the bypass. The December quota (250/month) was therefore exhausted without warning.
- Evidence: Code read on the branch base `d42ac3a` (origin/main at dispatch): `files/sharp_closing.py` `fetch_via_helper` / `open_stream_via_helper` pre-fix (no `counter` parameter, no `check_before_quota_call`, no `record`); `files/capture_fixture_ids.py` `fetch_fixtures_window` (own `subprocess` call to the helper); `files/call_counter.py` (`record()` performs no gating; `record_checked()` is the only gating path); `files/scoring.py` `score_board` (`sharp_counter=None` fallback). Fail-before proof: `files/tests/test_oddspapi_counting_boundary.py` (16 tests, fake helper serving canned docs per endpoint) — 14 of 16 failed on unmodified code (2 FAIL + 12 ERROR); the 2 assertion failures directly reproduced the bypass (`fetch_sharp_close` with no counter returned a close; `capture` with no counter built a mapping). No live API calls were made in this fix (December quota exhausted; January 2027 reset is the re-run point).
- Status: fixed
- Fix: branch `feat/oddspapi-counting-boundary`: the two transports are the single counting boundary — every call is guarded by `check_before_quota_call` BEFORE the helper runs and recorded on the counter exactly once AFTER (status ok / failed / timeout from the helper outcome; kind/cost auto-derived from the endpoint). No counter means no call: the transport refuses loudly and returns None, so an uncounted call can no longer happen. A quota refusal makes no call and records nothing; a helper that fails to start (missing binary) records nothing (explicit `os.path.exists(helper)` check — a missing script makes Python exit 2, not raise FileNotFoundError); a timeout IS recorded (the call may have consumed quota server-side); a recording failure is loud but never loses the fetched doc. Caller-side recording helpers (`record_discovery_call`, `record_live_call`) deleted — exactly one counting path. `capture()`'s default fetch routes through `sharp.fetch_via_helper` with the counter; `fetch_fixtures_window` and the `HELPER` constant deleted. `pull_sharp_history` keeps its per-matched-fixture pre-call guard (a quota refusal still aborts the pull with named "refused" stats); the pull's after-the-fact `counter.record` block and its `_recordable_*` helpers are deleted (id sanitisation moved into `sharp_closing` as `_recordable_event_id` / `_recordable_fixture_id` + `_record_transport_call`). `fetch_sharp_close` wraps the default fetch as a lambda carrying counter + pick eventId; the default stream call carries counter + eventId + fixtureId. `fetch_sharp_history_detailed` gains `counter` + `event_id`; when the caller passes the real `open_stream_via_helper` by identity it is called with the counter; injected doubles are called as-is (they ARE the transport in tests — no real call, nothing to count). Tests: new `files/tests/test_oddspapi_counting_boundary.py` (16 tests, all green after the fix); 5 existing tests that pinned caller-side counting of doubles rewritten to the real transport + a fake helper (`test_e2_real_shape.py`: `test_capture_offline`, `test_capture_discovery_failure_still_recorded`, `test_fetch_sharp_close_gate_uses_market_name`, `test_history_pull_uses_capture_map_and_records`; `test_f5a_sharp_harden.py`: `test_future_pick_samples_live_and_records_both_calls`); `test_item5_sharp_closing.py`: `test_helper_mode_defaults_to_helper_fetchers` (patched doubles accept `**kwargs`, counter threaded), `test_fetch_via_helper_drops_apikey_and_calls_helper` (counter passed, 1 record asserted). `files/scoring.py` comment updated (F5a note no longer claims the calls are unrecorded). No change to the quota (250/month) or any caller's behaviour — only the counting. Out of scope, noted: `SharpQuotaTracker.record_discovery` has no callers (dead code) and its `monthly_summary` still uses stale `QUOTA_SPENT_DECEMBER = 8` (reconciled truth is 13) — informational only, not the enforcement path; the Odds API branch in `fetch_sharp_close` calls caller-supplied fetch for `api.the-odds-api.com` (different provider, not counted anywhere — fallback-only, inert without a key).
- Verifier: new suite 16/16 green; targeted suites green (`test_call_counter`, `test_f5a_sharp_harden` 13/13, `test_item5_sharp_closing`, `test_item5_sharp_history_pull`, `test_e2_real_shape`, `test_clv`, `test_sharp_edge`, `test_reprice_f5c`, `test_item3_acceptance` incl. `test_real_register_parses_clean`); PR CI is the full-suite gate.
- Register note: Filed as F-287, the next free number after F-286 — F-284 was claimed in flight by the zero-target enricher crash fix (PR #122, merged 10 Dec 2026 as 037121e) while this branch was in flight, so this entry was first renumbered from F-284 to F-285 at rebase time, then to F-286 after Phase 3 (PR #124, merged 10 Dec 2026 as bb20faf) claimed F-285, then to F-287 after the D-21 booker-keying PR (PR #126, merged 10 Dec 2026 as 7f79eb5) claimed F-286. That merge is also why CI failed on the previous head 7aa8dc5: the merge commit held two F-286 headings and the register test refuses duplicates. Filed as the D-13 follow-up (December quota exhaustion, ~229 bypass calls).

### F-288 — The livescore lineup reader looks for `playername`/`name`, but the stored packet carries names only under `player_name_quarantined`, so the F13 livescore lineup path never yields a real XI (D-66)

- Date: 2026-12-10 (found while building the D-66 pre-kickoff lineup re-run, whose first-choice lineup source is this reader)
- Severity: HIGH
- Source: `files/lineup_feed.py` line 374 (`name = player.get("playername") or player.get("name")`) vs `files/livescore_phaseb.py` lines 240/254, which deliberately write player names ONLY under `player_name_quarantined` (the quarantine rule — player names are quarantined data, per `files/livescore_referee.py` line 378: "Player NAMES go under player_name_quarantined only"), and the stored `livescore_packet_<date>.json` files.
- Claim: The F13 reader contradicts the quarantine rule, so every real packet comes back "XI incomplete (home 0, away 0 starters)" even for fixtures with a full XI on file. The stored 7 Dec 2026 packet carries 897 `player_name_quarantined` occurrences and 0 `playername` / 0 `name`; running the reader on it for `sr:match:76760652` (a fixture with a full XI in the packet) returns `{'status': 'not_available', 'reason': 'livescore: squads present but XI incomplete (home 0, away 0 starters)'}`. The test fixture in `files/tests/test_lineup_feed_f13.py` (`LivescorePacketCase.test_ok_squads_parse`) uses `"playername"`, so the suite passed while the real path always failed. The live caller is `files/book_slips_api.py` line 921 (the F5c re-price lineup input), so the F5c lineup input is dead in production too.
- Evidence: Grep of the stored 7 Dec 2026 packet (897 quarantined, 0 `playername`, 0 `name`); live call on the real packet for `sr:match:76760652` before the fix (not_available, 0/0 starters); fail-before run of the new regression test `test_ok_squads_parse_quarantined_names` (fails on pre-fix code, expected `ok`, got `not_available`). Regression test file: `files/tests/test_lineup_feed_f13.py`; reader: `files/lineup_feed.py`.
- Status: fixed
- Fix: branch `feat/d66-lineup-rerun`: the reader now reads `player_name_quarantined` first, keeping `playername`/`name` as fallbacks; names are kept as stored ("Surname, Firstname") and never reformatted — the D-66 baseline and the confirmed XI both come from this reader, so the diff stays consistent in one form (cross-source formats differ: livescore "Surname, Firstname" vs FotMob/API-Football "Firstname Surname", so no name mapping is guessed).
- Verifier: New regression test `test_ok_squads_parse_quarantined_names` in `files/tests/test_lineup_feed_f13.py` using the real stored-packet shape (fail-before confirmed, passes after); live call on the real 7 Dec 2026 packet for `sr:match:76760652` after the fix returns `ok` with 11 home + 11 away names; `test_lineup_feed_f13` and the new `test_lineup_rerun_d66` suites pass 45/45, neighbours `test_reprice_f5c` + `test_midday_value_gate_f232` pass 36/36.
- Register note: Filed as F-288, the next free number after F-286 on main — F-287 is claimed in flight by Phase 4 (PR #125, open, unmerged at filing time), so F-288 is taken to avoid a collision either way.

### F-289 — VERIFIER_FLAG legs were slip-eligible: no slip path ever excluded a flagged leg

- Date: 2026-12-10 (found while building Phase 4 of the story-first rebuild)
- Severity: MEDIUM
- Source: `files/slip_builder.py` `eligibility()` / `eligible_legs()` (no read of `verifier_label` anywhere in the file before this fix); `files/goal_verifier.py:1759-1766` and `files/goat_verifier.py:1041` (where the label is set on the verdict); `files/build_fixtures_file.py:691` (the only other read — display text on the fixtures file).
- Claim: A leg the verifier labelled VERIFIER_FLAG — a mismatch the verifier could not repair, which ships labelled on the board — was fully slip-eligible. Nothing in the slip path read `verifier_label`: not `eligibility()`, not `eligible_legs()`, not the booker (`book_main_slips.py`, `book_slips_api.py`), not the report (`build_report.py`), not the validator (`validate_board.py`), not the merge (`merge_main.py`). The adopted slip list says VERIFIER_FLAG legs stay out of slips (proposal §6.1 item 9, adopted by Peter 10 Dec 2026 19:50 WAT), and the eligibility contract said the same in prose ("the flag is the evidence check; the new rule changes ordering, not eligibility") — but no code enforced it.
- Evidence: Grep over the six slip-path files above: zero reads of `verifier_label` before this fix (the single remaining read, `build_fixtures_file.py:691`, only prints the label). Measured on the recorded boards with the pre-fix builder: 9 Dec 2026 — 26 VERIFIER_FLAG legs of 142 verdicts, of which 2 were slip-eligible under the old rules and both sat on match_result_10; 10 Dec 2026 — 27 flagged legs of 100 verdicts, 0 eligible (all 27 were ineligible for other reasons), so the hole was live on 9 Dec and dormant on 10 Dec.
- Status: fixed
- Fix: branch `feat/phase4-slip-list` (Phase 4 of the story-first rebuild; adopted slip list, Peter 10 Dec 2026 19:50 WAT): `eligibility()` returns `(False, "verifier_flag")` for any verdict carrying `verifier_label == "VERIFIER_FLAG"` while the Phase 4 flag is ON (via `goat_scoring.phase4_price_blind_ranking()`, read lazily by `slip_builder._phase4_enabled()`). Flag OFF keeps the old behaviour, so flag-OFF boards are byte-identical to base. No other file needed the gate: eligibility() is the single gate for every slip.
- Verifier: 2 new tests in `files/tests/test_phase4_slip_list.py` (`TestVerifierFlag`: flagged leg ineligible with reason `verifier_flag` flag ON, eligible flag OFF; no flagged leg on any flag-ON slip) plus the flag-ON real-board tests in the same file (9 and 10 Dec re-runs assert no VERIFIER_FLAG leg on any slip) — all pass. Targeted re-runs: `test_phase4_slip_list` 23/23, `test_f10_opp1_dedup`, `test_slip_structure`, `test_slip_builder_honesty`, `test_nonsenior_slip` green.
- Register note: Filed as F-289 — first filed as F-287, the next free number after F-286 (D-21 booker keying, merged as 7f79eb5), then renumbered to F-289 at rebase time because PR #123 (OddsPapi counting, merged 10 Dec 2026 as 4947086) claimed F-287 and PR #128 (D-66 lineup re-run, merged 10 Dec 2026 as ddcd0f0) claimed F-288.


### F11 (grading-gaps) — CLOSED 2026-12-10

- Date: 2026-12-10 (grading-gaps finding, main-chat grading-gaps agent; NOT register entry F-011, the DNB probability-bounds finding — a different item, untouched by this closure)
- Scope: piece 8 of the F11 grading-gaps proof — the promote path of the Goal Verifier.
- Claim: A verifier swap could reintroduce an empty pick specifier on promotion, and the promoted pick would then score not_gradeable — the F-233 failure mode, on the promote path.
- Evidence: D-65 re-check (10 Dec 2026 ~20:33 WAT), `~/workspace/scratch/d65-f11-recheck/RECHECK.md` — piece 8's coverage fully on main (verified empirically, not by grep; the original branch f1253d1 never merged and must NOT be merged — its content landed piecemeal via the F-236/F-237/F-239 fix, the adversarial-review fix, D-12 and Phase 1). Grading-gaps harness over the 7 Dec board, twice: Run A (original results) 99 graded, 0 not_gradeable, 59W/39L/1P, hit 0.602, −16.58 — exactly the landing record's Stage 3 bar; Run B (late results merged) 107 graded, 65W/41L/1P, 1 no_result (Mardin), 1 not_gradeable (Diriangen, irreducible residual) — exactly the combined end state. Fresh scored days: 8 Dec 0 not_gradeable (157 graded), 9 Dec 0 not_gradeable (140 graded). Live grading.py byte-identical to main. The one gap found: live goal_verifier.py lacked the F-233 promote-path re-capture — the 11-line loop in promote_swapped_board (main ~1225–1234) that re-captures each swapped verdict's specifier from its own family best_line before the promoted board is written.
- Fix: hunks-only live sync (10 Dec 2026 ~20:40 WAT), `~/workspace/scratch/f11-promote-recapture-sync/NOTES.md` — the 11-line re-capture loop applied to live goal_verifier.py lines 1226–1236, byte-identical to main 7f79eb5 lines 1224–1234; backup goal_verifier.py.pre-sync (md5 89cafa5681b8f98c2bc2a870d56ace25); live FIX 1 event threading preserved (everything else byte-identical); the two other main-only additions in the file (load_early_booked_legs, the early_booking_journal key) deliberately NOT synced — not F11 fixes.
- Verifier: behaviour check on a synthetic board — AFTER (hunk applied): promoted specifiers ['hcp=0:1', 'hcp=0:2', ''] (empty specifier re-captured from its own family best_line; non-empty untouched; non-matching best_line gated out and left empty). BEFORE (backup, no hunk): ['', 'hcp=0:2', ''] — the empty specifier stays empty (the F-233 failure mode). Tests live: tests.test_goal_verifier_promote 9/9 pass; neighbours (test_goal_verifier_evidence, test_goal_verifier_independence, test_goal_verifier_ne5, test_f3_verifier_completion) 127/127 pass. No dedicated F-233 regression test exists live (only a mention in the test_rating_rules.py tripwire pins, unrelated).
- Closure verification (live sync 10 Dec 2026 ~23:47 WAT): the re-capture loop is present in live goal_verifier.py lines 1226–1236 and text-identical to main 727d15d; targeted live suite 277 tests OK (including test_goal_verifier_promote 9/9) after the 4-PR live sync.
- Fix-plan doc location: NOT pinned — several FIX_PLAN.md files exist in the workspace and none is identified as F11's; the D-65 RECHECK.md is the evidence doc. Closure recorded on the evidence above, per the live-sync brief.
- Closure: CLOSED 2026-12-10

### F-290 — Nightly settlement universe is events.json only: the 4 early-pass-only fixtures get no settlement rows (F-238 shape, settlement module)

- Date: 2026-12-11 (found 11 Dec ~01:20 WAT by Agent C, 10 Dec morning scoring)
- Severity: MEDIUM
- Source: 10 Dec morning scoring, `~/workspace/daily-runs/2026-12-10/settlement.json` vs `scores.json` / `outcomes.jsonl`
- Claim: `nightly_settlement.py` settles only the fixtures in `events.json`, so the 4 early-pass-only fixtures — in `verdicts.json` via the early merge, graded in `scores.json`, learned in `outcomes.jsonl` — have no settlement rows. Same root-cause class as F-238 (`events.json` drops already-kicked-off fixtures as "early-pass owned") but a different module and artifact: the F-238 fix in `morning_scoring.py` (`results_fetch_argv` merges `early_events.json`) covers the results fetch only, not settlement.
- Evidence: `settlement.json` (fresh run 11 Dec ~01:19 WAT): 96 fixtures, 95 settled / 1 pending / 0 disputed — the 4 early-only eventIds are absent: `sr:match:77097054` Peru v Panama, `sr:match:77616388` CD Antofagasta v San Luis de Quillota, `sr:match:77089418` SC Internacional RS v Gremio FB Porto Alegrense RS, `sr:match:77371714` Red Bull Bragantino SP v Ferroviaria SP. All 4 are graded in `scores.json` (1W/3L: Bragantino Goal Bounds 1-3 W +0.42u; Peru DC L, Antofagasta DNB L, Internacional Over 2.5 L, −1.0u each) and carry candidate rows in `outcomes.jsonl`. `nightly_settlement.py:12` docstring: "one entry per fixture in `events.json`"; `:176` `_event_list` reads `events.json` only. Prior pass (23:13Z) same shape: 96 entries, 94 settled / 2 pending.
- Status: open
- Fix: settlement universe = the merged `verdicts.json` list (or `events.json` + `early_events.json` deduped), same as the F-238 fetch fix; one-off `nightly_settlement.py --run-dir <run> --date 2026-12-10 --write` after the fix to add the 4 rows (first-write-wins merge preserves the 96 existing rows).
- Verifier: (pending) a re-run in which `settlement.json` holds 100 fixtures (96 + 4 early) with the 4 early rows settled.

### F-291 — football-data `division_for_event` never matches "2. Bundesliga": punctuation is not stripped before the map lookup, so 2 fixtures are wrongly "not covered"

- Date: 2026-12-11 (repro 11 Dec ~01:58 WAT; see Evidence)
- Severity: LOW
- Claim: `football_data/refresh.py` `division_for_event` lowercases and de-accents the fixture league name but never strips punctuation, while `COUNTRY_LEAGUE_TO_DIV` keys carry no periods — so `("germany", "2. bundesliga")` never matches the map key `("germany", "2 bundesliga")` and both 2. Bundesliga fixtures are recorded "league not in the 38 divisions (Germany 2. Bundesliga)" although D2 data exists (126 rows, through 2026-12-06).
- Evidence: repro 11 Dec ~01:58 WAT against live `football_data/refresh.py`: `strip_accents("2. bundesliga")` returns `'2. bundesliga'` (period kept); `("germany", "2 bundesliga") in COUNTRY_LEAGUE_TO_DIV` is `True` (refresh.py:97); `division_for_event` on a Germany "2. Bundesliga" event returns `(None, 'league not in the 38 divisions (Germany 2. Bundesliga)')`. Live effect in `football_data/dryrun_2026-12-11.json` (acquire Stage 5, 01:53 WAT): 2 fixtures uncovered with that exact reason; `football_data.json` holds 15 covered instead of 17. `strip_accents` (refresh.py:379) only drops combining marks. It is the only dotted league in the map, so no other division is affected today.
- Status: open
- Fix: strip punctuation in `division_for_event` before the lookup (reuse the punctuation-drop already in `normalize_name`, refresh.py:384), plus a regression test mapping a Germany "2. Bundesliga" event to D2. Do NOT re-run Stage 5 for the 11 Dec board mid-run; the 2 fixtures stand as "football_data: not covered" today and pick the fix up from the 12 Dec run.
- Verifier: (pending) a run in which the 2. Bundesliga fixtures map to D2 and `football_data.json` coverage rises by 2 with no other division changing.

### F-292 — Stale run-folder book_main_slips.py shadows the canonical booker in the live suite (sys.modules): 9 suite items fail on the wrong booker

- Date: 2026-12-11 (found 11 Dec ~01:15–01:45 WAT by Agent G, gates diagnosis, fresh suite run 01:14–01:35 WAT)
- Severity: HIGH
- Source: fresh regression suite `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/tests/run_tests.py`, log `~/workspace/daily-runs/2026-12-11/suite_main_2026-12-11.log`: Ran 3898 tests in 1241.4s, FAILED (failures=7, errors=10, skipped=4)
- Claim: `tests/test_booking_driver.py:21-25` inserts `run-folder/` first on `sys.path` and imports the STALE run-folder `book_main_slips.py` (32,070 B, 3 Dec 2026). `unittest` discovery loads it before `test_d21_one_name_one_code`, so it stays cached in `sys.modules` and `test_d21`'s `import book_main_slips` gets the stale copy, which has no `merge_codes_doc` / `verify_against_slips` — 6 `AttributeError`s. The same stale copy's `--book` path dies on the Phase 4 config (`KeyError: 'top_5'` at `run-folder/book_main_slips.py:653` — the builder builds 12 slips with the flag OFF, the config has 13 categories, and the stale copy has no guard) and its `never_rebook` path FATALs — 3 booking-driver errors. The canonical `files/book_main_slips.py` (65,200 B) HAS both functions and guards the unbuilt category (`book_main_slips.py:1209-1214`: order is restricted to `c["name"] in cats`). The main run's booking uses the canonical copy (run-folder copy md5-verified identical, `8e7758e4b59372c6ef44a32ccbaad7a5`), so the live booking path is unaffected — these 9 failures are a harness artifact, not a gate-code defect.
- Evidence: `suite_main_2026-12-11.log:5727-5808` (3 booking-driver tracebacks ending `KeyError: 'top_5'` at `run-folder/book_main_slips.py:653`, 6 D-21 `AttributeError: module 'book_main_slips' has no attribute 'merge_codes_doc'/'verify_against_slips'`); `md5sum`: run-folder copy `f80450107a8c22e3aac749a1d2ffb268` (32,070 B) vs canonical `8e7758e4b59372c6ef44a32ccbaad7a5` (65,200 B) vs run-folder `book_main_slips.py` `8e7758e4b59372c6ef44a32ccbaad7a5` (canonical); isolation probe: `test_d21_one_name_one_code` alone 37/37 OK, `test_booking_driver` + `test_f10_opp1_dedup` together 3 booking-driver errors / 0 F10 failures; canonical `book_main_slips.py:1209-1214` top_5 guard comment; stale copy returns early in `--dry-run` (`run-folder/book_main_slips.py:484-485`), which is why the regen book step (dry-run) does not hit the `KeyError`.
- Status: open
- Fix: live-sync the tests and remove or refresh the stale `files/run-folder/book_main_slips.py` so the live suite tests the canonical booker (or make the live tests import the canonical copy explicitly); the regen driver's book step invokes the run-folder copy and must follow the same source. Do NOT edit test expectations to pass the gate. Coordinator decides.
- Verifier: (pending) full suite re-run with 0 booking-driver / D-21 errors, with the D-21 tests exercising the canonical booker (`merge_codes_doc` present).

### F-293 — test_e2_real_shape F5a Phase C eviction splits module identity in the live suite: the module itself fails to import, and later tests mock the wrong module object (real network/CLI runs)

- Date: 2026-12-11 (found 11 Dec ~01:30–01:50 WAT by Agent G, gates diagnosis, fresh suite run 01:14–01:35 WAT)
- Severity: HIGH
- Source: fresh regression suite, log `~/workspace/daily-runs/2026-12-11/suite_main_2026-12-11.log`: Ran 3898 tests in 1241.4s, FAILED (failures=7, errors=10, skipped=4)
- Claim: `tests/test_e2_real_shape.py:63-77` evicts every module under `LIVE_DIR` from `sys.modules` and `sys.path` at import time, including the test module itself. Two consequences in the live suite: (1) the module fails to import (`KeyError: 'test_e2_real_shape'`, `unittest.loader._FailedTest`) — its 44 tests never run; (2) engine modules imported before the eviction keep pre-eviction objects while modules imported after it get fresh objects, so tests that import engine modules at RUN time and mock them patch the WRONG object and the code under test calls the real network/CLI — `test_closing_odds_h3`'s mock of `closing_odds.fetch_event` missed, the real fetch ran and was rejected (`bizCode=19000 'Invalid'`, fresh log :766), so the doc held only the absorbed checkpoint entry; `test_d26_fotmob_refresh`'s mock of `xg_prep._run_cli_chunk` missed, the real CLI refused every chunk, exit code 2. All three tests pass in isolation.
- Evidence: `suite_main_2026-12-11.log:5817` (`ERROR: test_e2_real_shape (unittest.loader._FailedTest)`, `KeyError: 'test_e2_real_shape'`); `:5848` (h3 `FAIL`, prices `['sr:match:26']` only); `:766` (`fetch_event sr:match:26: rejected bizCode=19000 msg='Invalid'` — the real fetch ran under a mocked test); `:5863/:5871` (d26 `FAIL`, exit code `2 != 0`); repro `/tmp/repro_h3_e2.py`: loading `test_e2_real_shape` then `test_closing_odds_h3` makes the h3 test error `ModuleNotFoundError: No module named 'closing_odds'`; isolation probes: `test_closing_odds_h3.TestMainDeletesCheckpoint` OK, both d26 `TestRefreshRun` tests OK, `test_e2_real_shape` alone `KeyError`. The 00:16 live-sync note already owes this fix ("fix in the repo (guard the eviction to skip the test module) after the board").
- Status: open
- Fix: guard the eviction to skip the test module itself and to never evict modules other tests already hold references to (or move the eviction into `setUp`/`tearDown` so it cannot split module identity across the suite). Coordinator decides.
- Verifier: (pending) full suite re-run: `test_e2_real_shape` imports cleanly and its tests run, and `test_closing_odds_h3` + both `test_d26_fotmob_refresh` tests pass in-suite with their mocks applied (no live fetch in the log).

### F-294 — xg_prep._write_manifest is not atomic: a concurrent reader can see an empty manifest and fail with JSONDecodeError (D-56 race)

- Date: 2026-12-11 (found 11 Dec ~01:20 WAT by Agent G, gates diagnosis, early suite run 21:39 WAT 10 Dec)
- Severity: LOW
- Source: early regression suite, log `~/workspace/daily-runs/2026-12-11/suite_early_2026-12-11.log`: Ran 3757 tests in 1540.5s, FAILED (failures=5, errors=8, skipped=4)
- Claim: `xg_prep.py:244-247` `_write_manifest` does `open(path, "w")` then `json.dump` — no temp file + rename — so between the open (which creates/truncates the file to empty) and the dump completing, a concurrent reader sees an empty file. `test_d56_checklist_fixes.py:211` polls every 50 ms and reads the manifest as soon as it exists, and caught exactly that window once (`JSONDecodeError: Expecting value: line 1 column 1 (char 0)`). Distinct from F-280 (manifest written only at the end — timing) and from the F-041 class (non-atomic checklist writes): this is the atomicity of the D-56 manifest helper itself.
- Evidence: `suite_early_2026-12-11.log:5653` (`ERROR: test_manifest_written_before_chunks_run`, `json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)` at `test_d56_checklist_fixes.py:211`); `xg_prep.py:244-247` (`with open(manifest_path, "w") as f: json.dump(manifest, f, indent=1)` — no atomic rename; contrast `book_main_slips.py: atomic_write_json` which uses temp + `os.replace`); isolation re-run of the single test passes (flake — the window is microseconds).
- Status: open
- Fix: write the manifest via temp file + `os.replace` (the `atomic_write_json` pattern already used elsewhere in the tree). Coordinator decides.
- Verifier: (pending) the D-56 manifest test passes on repeated full-suite runs, and a reader polling during a manifest write never observes an empty file.

### F-295 — Regen e2e fails: xg_provenance.py is not staged, so Tier 1 silently builds empty; the pinned slip-name list is also stale (pre-D-21 rename, pre-D-17 NONSENIOR)

- Date: 2026-12-11 (found 11 Dec ~01:00–02:05 WAT by Agent G, gates diagnosis, fresh suite run 01:14–01:35 WAT + isolation runs)
- Severity: HIGH
- Source: fresh regression suite `python3 ~/workspace/goals/daily-oracle-report-pipeline/files/tests/run_tests.py`, log `~/workspace/daily-runs/2026-12-11/suite_main_2026-12-11.log`: Ran 3898 tests in 1241.4s, FAILED (failures=7, errors=10, skipped=4); isolation runs of `test_regen_e2e.TestRegenEndToEnd.test_dry_run_promotes_verifies_reports_and_records`
- Claim: `test_regen_e2e.py:71-88` stages 12 files into the scratch run dir but NOT `xg_provenance.py`. `model_core.py:117` does `import xg_provenance`, so `tier1_ratings` fails to import, `slip_builder.py:234-240` catches the `ImportError` and sets `_TIER1_MODULES_AVAILABLE = False`, and the Tier 1 calibrated pool builds empty — '3 odds' has 0 legs and `thousand_odds` (composite of Tier 1 + 100-odds legs) collapses to a duplicate of `hundred_odds`. The test then fails its slip-name assertion: got `['2.28 odds', 'Halves 10', 'Match result 10', 'NONSENIOR']` vs pinned `['100 odds', '1000 odds', '3 odds', 'Halves 10', 'Match result 10']`. The pinned list is itself stale twice over: '100 odds'/'1000 odds' are pre-D-21 target names (the board now renames shortfall slips to achieved odds, '2.28 odds' / '5.88 odds') and 'NONSENIOR' (D-17 routing) is missing from it. The F6 `SLIPS_JSON_MD5` pin (`book_main_slips.py:137`, `5b1886260fc022a54bec0c25bec295a4`) is stale too — the current 4-slip board hashes `f10fc5d26e2dbc781eed126e57a00ce3` — but the live test's book step is `--dry-run` (stale run-folder copy returns early, F-292), so the md5 is NOT exercised live; the md5 mismatch is the separate pre-existing-on-main issue (Phase 4 merge changed builder output), fixed by PR #138. Do NOT re-pin to `dfacc0e6` on-branch (that hash is a Phase 7 worktree artifact, superseded by PR #138's `a62cfdd3`).
- Evidence: `suite_main_2026-12-11.log:5913` (regen e2e `FAIL`, same 4-name got-list); isolation run without `PYTHONPATH` reproduces it exactly (run dir `ne15-e2e-o59hfjbq`, 'slips' step 0 slips, report 4 slips); A/B on the SAME run dir: `build_report.py --slips-only` WITH `PYTHONPATH=<files>` builds 6 slips (incl. '3 odds' 5 legs @2.5757, '5.88 odds' 8 legs) vs WITHOUT builds 4 slips — proving the difference is module resolution, not the builder; `python3 -c "import tier1_ratings"` in the run dir without `PYTHONPATH` raises `ModuleNotFoundError: No module named 'xg_provenance'` (`model_core.py:117` via `tier1_ratings.py:55`); `slip_builder._TIER1_MODULES_AVAILABLE` is `False` there; `xg_provenance.py` exists in the live files dir but is absent from the test's staging list (`test_regen_e2e.py:71-88`); `md5sum` of the 4-slip `slips.json` is `f10fc5d26e2dbc781eed126e57a00ce3` vs pin `5b1886260fc022a54bec0c25bec295a4`.
- Status: open
- Fix: stage `xg_provenance.py` in the regen test (PR #138, commit 7533812, does this plus re-pins the md5 to `a62cfdd3` and the slip-name list); the test's expected names must be re-pinned to the D-21 achieved names + NONSENIOR. Coordinator decides; merges queued after the 06:00 board.
- Verifier: (pending) the regen e2e test passes in the full suite with Tier 1 building 5 legs and the md5 matching the re-pinned value.

### F-296 — FootyMetrics league pages attached by league-name match only, no team check: 42 fixtures carry a wrong/unusable league page, 13 verified-covered fixtures carry none (acquire stage 3d)

- Date: 2026-12-11 (found 11 Dec ~02:15 WAT by Agent E, merge + enrich verification)
- Severity: MEDIUM
- Source: `~/workspace/daily-runs/2026-12-11/events.json` (`external.footymetrics_league`) cross-checked against Agent D's independent verification `footymetrics_verify_2026-12-11.json` (fresh index, per-fixture team-overlap check)
- Claim: `acquire.py:731-760` (stage 3d) matches leagues by exact normalised name only (`matched = {L: league_links[L] for L in sb_leagues if L in league_links}`), fetches up to 40 pages, and stores `{url, text_len, snippet}` with no check that either fixture team appears on the page — the "keep team rows that mention our teams" comment describes a filter the code never applies. Result for 11 Dec: 75 fixtures / 22 leagues attached vs 46 fully covered by Agent D's verification (37 usable + 9 partial-covered). 42 attached-but-uncovered, including all 15 "Premier League" fixtures on the wrong-country England page (`https://footymetrics.com/leagues/3-premier-league` — the 15 are Bahrain/Malta/Uganda/Ethiopia/Azerbaijan/Kenya/Tanzania/Israel domestic leagues; verify file: both=0 none=15 for all three Premier League candidates) and 6 NOT_USABLE leagues (First Division 2, Premiership 1, Primera Division 1, Super League 2, Stars League 3, plus Premier League 15). 13 covered-but-unattached because acquire's exact match missed the loose matches the verifier confirmed (LaLiga 1, LaLiga 2 1, A-League 2, Saudi Pro League 3, Super League Women 2, V-League 1 2, Botola Pro D1 2). `enrich_v2.py` contains no FootyMetrics code, so the attachment predates enrichment and an enrich re-run cannot fix it. Verdict impact is nil — no analysis batch reads `footymetrics_league` (grep over analyse_batch1-4.py, analyze_batch6.py, build_batch5.py, story_selector.py, goat_pricing.py: zero hits) — but `build_report.py:1492-1497` renders it as "FootyMetrics league rates: League page: <url>" with status Verified, and `sources_used` claims `footymetrics` for 75 fixtures where only 46 have team coverage.
- Evidence: `coverage.json: footymetrics_leagues_matched 22`; per-league attached/covered table in `~/workspace/scratch/goat-2026-12-11/merge-enrich/summary.md` (Agent E); `footymetrics_verify_2026-12-11.json` (`verified_usable_fixtures 37`, `partial_fixtures_fully_covered 9`, `total_fixtures_fully_covered 46`); `acquire.py:731-760` (name-only match, no team check); `build_report.py:1492-1497` (renders URL as Verified).
- Status: open
- Fix: add per-fixture team verification to acquire stage 3d (attach a league page only when at least one fixture team is found on it; use the verified-usable set / the verify file as the allow-list) and re-check `sources_used`. Coordinator decides; owed after the board — do NOT hand-edit `events.json` or `enrichment_v2.json` to paper it over.
- Verifier: (pending) a re-run of the attach step yields attached == verified-covered (46/172) with zero attached-but-uncovered and zero covered-but-unattached, and the report shows no FootyMetrics URL for uncovered fixtures.

### F-297 — rss_news_consumer.py not synced into the run folder: RSS news join absent for the whole board (0/172 has_news)

- Date: 2026-12-11 (found 11 Dec ~02:15 WAT by Agent E, merge + enrich verification)
- Severity: MEDIUM
- Source: `~/workspace/daily-runs/2026-12-11/coverage_v2.json:882` (pre-fix) + `enrich_v2.py:2031-2033` import fallback
- Claim: `rss_news_consumer.py` exists in the live files dir and in the 2026-12-09 and 2026-12-10 run folders (md5 `c11924eb39906700321ce1e0f4f25bba`) but was absent from the 2026-12-11 run folder, so `enrich_v2.py`'s `import rss_news_consumer` failed and every fixture degraded to a `no_news` block — news 0/172 has_news, 0 rows — even though `rss_news_2026-12-11.json` (fetched 21:49 WAT) carries items for 3 fixture teams. Isolated join test (consumer from the live dir, same inputs enrich uses) proves 3 fixtures would be `has_news`: sr:match:72340154 (Bolton–Wrexham, away Wrexham CEO item), sr:match:73603238 (Middlesbrough U21, home item), sr:match:73346144 (Tottenham Women, home item).
- Evidence: `coverage_v2.json:882` pre-fix note `rss_news: rss_news_consumer not importable (No module named 'rss_news_consumer'); news blocks will be no_news`; `ls` of the run folder (no `rss_news_consumer.py`) vs live dir + 12-09/12-10 folders (present, identical md5); Agent E isolated join output (3/3 fixtures join, 1 row each).
- Status: fixed
- Fix: copied `rss_news_consumer.py` (md5-verified identical to the live/12-10 copy) into the run folder and re-ran `enrich_v2.py` (same invocation as acquire stage 4: `GOAT_RUN_DIR=$RUN python3 enrich_v2.py`, exit 0, ~28 s, cache hits 1480/1480 stats, 2782/2783 timelines, 340/340 lastx, 172/172 livescore). Post-fix verification: news 3 has_news / 169 no_news, exactly the 3 expected fixtures, 1 row each, `fetched_at 2026-12-10T21:49:11Z`; all other counts unchanged (weather 118/54, referee identity 31/141, averages NPA 172/172, top cards 167/5, xG 0/344 valued, "Insufficient sample" 14); `enrichment_summary.json` now `partial=false` (was `partial=true`); `coverage_v2.json` news family count 0 → 3, rss note gone. New `enrichment_v2.json` sha256 `78330d2adbb67ac1ffe7b59595e206b3cbc2b51188700d569397e071a4bf6bbf` (was `5358514f466506fa8e2383c1614fb6f9dfb482ba3b45c78706a23cc7412540e1`).
- Verifier: (done) post-fix `verify_after.py` output in `~/workspace/scratch/goat-2026-12-11/merge-enrich/summary.md`; the 03:15 repair re-run must confirm the module is present in the run folder before it re-runs enrich (else repaired fixtures regress to no_news). Standing fix owed: add `rss_news_consumer.py` (and `livescore_join.py`, same pattern) to the run-folder sync checklist so a missing module fails the sync, not the board.

### F-298 — checklist drift WITHHELD the 11 Dec board: canonical family set, slip rank keys, slip-merge lookup all one generation behind

- Date: 2026-12-11 (found 11 Dec ~04:26 WAT at the checklist gate; fixed 11 Dec ~05:07 WAT by the fix agent)
- Severity: HIGH
- Source: `run_checklist.py` vs `goat_merge.py` WHITELIST_FAMILIES, `slips_config.json` v2.5, `booking_2026-12-11.json`
- Claim: (a) an-checklist enforced a 19-key CANONICAL set while the engines evaluate 22 keys (Phase 1 + D-27 + Asian Totals + Anytime Goalscorer + Shots on Target + Draw-or-BTTS); every main verdict carries all 22, so the item failed on non-canonical keys. (b) slip-build demanded combined_score ordering for every slip while slips_config ranks hundred_odds/thousand_odds by story_conviction (D-23) and three_odds by calibrated_p; the two story-conviction slips failed. (c) slip-merge looked up booking slips by normalized name only while the booker keys booking['slips'] by display name, so all 10 slips reported "not in booking file" (book-verify already canonicalizes both sides, so it passed). Severity note: blocked the board; no board error — all three were checklist-vs-config/booker drift.
- Evidence: checklist --final exit 1 at 04:26 WAT (18 PASS / 5 FAIL / 3 WARN / 3 N/A / 2 PENDING); the three FAILs named above; goat_merge.py WHITELIST_FAMILIES 21 + CUT cards_shots_fouls_offsides = 22 keys verified against verdicts.json (168 main verdicts carry all 22; the 4 early verdicts carry 16, early_pass_done=True); slips.json hundred_odds legs in story-conviction order (0.9876 → 0.6762) and thousand_odds in _rank_story_conviction order verified by re-computing the builder sort keys; booking_2026-12-11.json keys are display names, journal intact (10 codes).
- Status: fixed
- Fix: run_checklist.py (backup ~/workspace/scratch/goat-2026-12-11/fix-run/run_checklist.py.bak-2026-12-11, md5 a36e3731fa36a6dd54c951647b6be10f): (1) CANONICAL 19 → 22 keys (added anytime_goalscorer, draw_or_btts, shots_on_target) + F-298 comment; (2) coverage arm splits missing_cov into main (FAIL) vs early-pass (WARN with evidence) — on this board 3 early verdicts gap, all on clean_sheet (sr:match:77321194, sr:match:77608512, sr:match:77575742, which also gaps on cards_shots_fouls_offsides); the 16-key early set predates both D-27 (clean_sheet) and Phase 1; every early pick sits in an evaluated family and passed validator + verifier; (3) slip-build dispatches on the effective rank key from slips_config.json (flag-aware, mirroring slip_builder._effective_rank_key) with sort keys mirroring slip_builder.RANKERS (_rank_story_conviction, _rank_calibrated_p, _rank_edge, combined_score/corrected_score); the Tier-1 c_hat exemption is kept first; an edge slip whose legs carry no edge field WARNs instead of passing vacuously; (4) slip-merge resolves both spellings via SLIP_NORMALIZED_TO_DISPLAY and the stale NE23 comment is corrected. No engine, verdict, slip, or booking file changed; no flag flipped; the 10 booked codes are reused untouched. Status note: fixed (live files dir only; repo port owed).
- Verifier: targeted checklist tests 100/100 pass (tests/test_run_checklist.py, tests/test_d56_checklist_fixes.py, tests/test_ne18_checklist_regen.py — the calibrated_p branch was added because test_all_ten_approved_names_pass caught the missing key; live three_odds legs carry c_hat=None and confidence=c_hat value, so the helper reads confidence for tier1-sourced legs). Checklist --final re-run 11 Dec ~05:07 WAT exit 0: 20 PASS / 2 FAIL (both non-blocking: an-scored-share 15.1% vs 95% floor, rep-fixtures not yet built) / 4 WARN / 3 N/A / 2 PENDING (rep-deliver + wa-deliver, exempt); an-checklist WARN, slip-build PASS, slip-merge PASS. scored_share.json regenerated standalone before the re-run (172 fixtures, 28,267 offered / 4,262 scored, 15.1%).
- Owed follow-ups: (1) port all four fixes to the repo (goat-engine) — the live files dir is ahead of the repo until then; (2) upgrade the 22:00 early-pass driver to the 22-family scope so early verdicts stop gapping (the WARN scoping is a gate accommodation, not a fix); (3) market_families() conflates "Shots on Target" markets into cards_shots_fouls_offsides via the "shot" keyword — mapping fix owed (it widens, not narrows, the early gap; main verdicts unaffected); (4) F-294 atomic manifest write in xg_prep; (5) F-292/F-293/F-295 harness fixes via PR #138 + live sync.

### F-299 — D-20 scored-share header prints "census unavailable": build_report.py cannot import scored_share from the run folder

- Date: 2026-12-11 (found 11 Dec ~05:10 WAT by the fix agent while verifying the rebuilt report.html)
- Severity: MEDIUM
- Source: `~/workspace/daily-runs/2026-12-11/build_report.py:2311` (`import scored_share` inside the D-20 header block) + `~/workspace/daily-runs/2026-12-11/report.html:75,79` (first build)
- Claim: `build_report.py` computes the D-20 census in-process via `scored_share.compute_scored_share`, but `scored_share.py` lives only in the live files dir — it is not synced into run folders, and the report build runs with cwd = the run folder, so `import scored_share` raises `ModuleNotFoundError: No module named 'scored_share'`. The fail-open handler then prints "Markets scored (census unavailable)" in the header stat and note, even though `scored_share.json` (the real census, 15.1%) exists in the same folder. First occurrence: the D-20 header code is new in the 11 Dec run-folder build_report.py (the 10 Dec copy has no scored_share references and no scored_share.json). Severity note: board header carried a wrong "unavailable" instead of the real 15.1% figure; the checklist section in the same report carried the real figure, so the board was inconsistent with itself — not a withheld-board defect, but a wrong header on a delivered board.
- Evidence: first build (04:04 UTC) `report.html` lines 75/79: `<div class="stat"><b>n/a</b>Markets scored (census unavailable)</div>` and `<p class="note"><b>Markets scored: census unavailable.</b> No module named &#x27;scored_share&#x27; — the share is not printed rather than guessed.</p>`; `scored_share.json` on disk at the same time held the good census (share 0.15077652386174692, unavailable None, generated 2026-12-11T04:02:00Z) because the fix agent generated it standalone before the build; the build's exception happened at the import, before `write_scored_share`, so the good file was not overwritten.
- Status: fixed
- Fix: rebuilt report.html with the live files dir on the module path (`PYTHONPATH=/home/hatch/workspace/goals/daily-oracle-report-pipeline/files python3 build_report.py --use-existing-slips`, cwd = run folder). The rebuild renders the header correctly: `<b>15.1%</b>Markets scored (floor 95%)` and `Markets scored: 4262 of 28267 (15.1%). BELOW the 95% floor.` with the 314-market residue table. Diff of the two builds is exactly 2 changed lines (75, 79) — nothing else moved; slips.json / verdicts.json / codes.json / booking files untouched (mtimes 03:12–03:23, pre-build). The rebuilt report also re-wrote scored_share.json with the same census (share 0.15077652386174692, generated 2026-12-11T04:07:37Z). Status note: fixed for this board (workaround); proper fix owed.
- Verifier: (done) header greps on the rebuilt report.html — "Markets scored (floor 95%)", "Markets scored: 4262 of 28267 (15.1%)", 0 hits for "census unavailable"; diff vs the first build confined to lines 75/79.
- Owed follow-ups: proper fix — either sync `scored_share.py` into run folders (add it to the run-folder sync list, same class as the F-297 rss_news_consumer.py gap) or have `build_report.py` resolve it from the live files dir; the PYTHONPATH rebuild is a per-board workaround, not the fix. Also note for the next run: the checklist's an-scored-share item reads scored_share.json from disk, so it was correct even while the header was wrong — the two paths disagree, which is why the header must be verified, not assumed.

### F-300 — Telegram codes message printed ANALYSED totals, not booked totals: build_telegram_codes_message.py looked the booking up by normalized key

- Date: 2026-12-11 (found 11 Dec ~05:20 WAT by the fix agent while verifying telegram_codes_message.txt before the Telegram send)
- Severity: HIGH
- Source: `build_telegram_codes_message.py:276-286` (pre-fix) vs `booking_2026-12-11.json` ("slips" keyed by display name)
- Claim: the builder resolves the booking entry by the normalized category (`booked_key` = slips.json "category", e.g. "hundred_odds") and does `booking.get(booked_key)`. The booker keys `booking['slips']` by DISPLAY name ("100 odds"), so the lookup missed every slip and the builder fell back to `slip.get("combined_odds")` — the analysed total — printing it as the booked total. Same display-vs-normalized mismatch as F-298's slip-merge bug, in a second consumer; the D-57 fix (9 Dec) did not cover this lookup. Severity note: would have repeated the 9 Dec D-57 error on Telegram: 9 of 10 slips printed the analysed total instead of the booked total — e.g. 100 odds 100.14 instead of the booked 96.23; Lottery ticket 291,610.18 instead of 320,887.57.
- Evidence: first generated message (05:19 WAT) printed 3 odds @2.33, 100 odds @100.14, 1000 odds @874.25, Lottery @291,610.18, 20,000 odds @21,200.12, Defensible 10 @22.46, Match result 10 @2.38, Halves 10 @25.38, NONSENIOR @4.68 — all analysed totals from slips.json; booking_2026-12-11.json holds the booked totals 2.35, 96.23, 882.84, 320887.57, 22798.40, 23.01, 2.37, 27.54, 4.70 (Corners 1.64 identical either way).
- Status: fixed
- Fix: build_telegram_codes_message.py (backup ~/workspace/scratch/goat-2026-12-11/fix-run/build_telegram_codes_message.py.bak-2026-12-11, md5 82969d4e66288463303ce2e0408094f9): the booking lookup now tries the display name first (`booking.get(name)`), then the normalized key (for pre-D-21 booking files keyed by category). The D-21 guard (`if not slip_cat and booked_key in cats_in_slips: booked = {}`) still applies to the fallback path and still prevents a renamed slip's booking attaching to a canonical name the board does not carry. No booking, codes, or slips file changed. Status note: fixed (live files dir only; repo port owed).
- Verifier: regenerated telegram_codes_message.txt prints the booked totals on all 10 slips (2.35, 96.23, 882.84, 320,887.57, 22,798.40, 23.01, 2.37, 27.54, 1.64, 4.70 — each cross-checked against booking_2026-12-11.json totalOdds); targeted Telegram tests 70/70 pass (tests/test_e4_telegram.py, tests/test_telegram_agent.py).
- Owed follow-ups: port the fix to the repo (goat-engine); the D-57 follow-up (Telegram correction for the 9 Dec numbers) is still open — this finding is the same root cause in the same builder, so the D-57 close-out should cite F-300.

### F-301 — The story-first merge lets pre-F-250 "Or Under" board picks stand: the "published pick stands" branches never ask whether the board pick itself is Under-direction (Phase 8)

- Date: 2026-12-10 (found while building Phase 8 of the story-first redesign, probing the new path over the real 9 + 10 Dec run data)
- Severity: HIGH
- Source: `files/goat_merge.py` `_apply_story_phase3` and `_apply_story_to_verdict` (Phase 2 region) vs the F-250 fix (PR #88, merged as `695421b`), which arms only the old path: `validate_board.is_under` (R17), `goat_verifier_rederive.is_under_direction`, `merge_main.is_under_direction`, `goat_merge._is_under_candidate` + eligibility recompute in `normalise_candidates`, and the batch-4 exclusions.
- Claim: The story selector itself never emits Or Under legs (`story_selector.py` `build_legs` records them as evaluated-not-selected), and `goat_scoring.decide_pick` over `normalise_candidates` is clean in every flag combo (0 Or Under picks out of 115 fixtures on 9 Dec and 89 on 10 Dec). But the merge-time story application has a hole: the "published pick stands" branches (`_apply_story_phase3` pick-None / not-story-candidate-found; `_apply_story_to_verdict` not-found / ineligible / too_far / g2_blocked / swap_blocked) never ask whether the board pick itself is Under-direction. `_apply_story_phase3` even asserts "the published pick itself is a gated pick (the drivers gated it)" — false for persisted verdicts carrying pre-F-250 driver picks. Replaying `apply_story_at_merge` over deep-copied real 9 Dec verdicts under P2+P3 left 4 Or Under selections standing (Siarka Tarnobrzeg @1.57 `sr:match:77396300` Home Or Under; Deportivo Mixco @1.30 `sr:match:77600360` Away; AmaZulu @1.37 `sr:match:77648702` Away; Rs Berkane @1.19 `sr:match:77615754` Home). Only OFK Petrovac @1.29 `sr:match:72304394` was swapped by the normal story bind. 10 Dec: 0 final Or Under picks. The merge gate (F-250 arm, runs after story application, exit 1) and validate_board R17 would have withheld the board rather than ship it as Under — so this is a correctness hole caught by the backstop, not a shipped Under board — but the backstop withholds the whole board, so the hole must be closed at the merge.
- Evidence: Probe `probe_newpath.py` (scratch, replaying the new path over `~/workspace/daily-runs/2026-12-09` and `2026-12-10`) on pre-fix code: 9 Dec P2+P3 `apply_story_at_merge` — 4 Or Under finals, `under_pivots` absent; 10 Dec — 0. After the fix: 9 Dec P2+P3 — 0 Or Under finals, `under_pivots` 4, swaps 20 → 24; P2-only — 0 Or Under finals, `under_pivots` 5, swaps 62; flag OFF — the shipped five stand, swaps 0. 10 Dec P2+P3 — 0 Or Under finals, `under_pivots` 0, swaps 28 (unchanged). The four P3 landings match the F-250 replay exactly (Siarka → Home O/U Over 0.5; Mixco → Excluded Goals 2; Berkane → Away To Win Either Half; AmaZulu → 2nd Half Double Chance).
- Status: fixed
- Fix: branch `feat/phase8-orunder-drift`: the F-250 rule (market name contains "Or Under", whatever family/outcome) in three places, reusing the existing story-first flags (`GOAT_PHASE2_STORY_FIRST`, `GOAT_PHASE3_EDGE_GATE`, default OFF — no new flag). (1) The pick (`files/goat_scoring.py`): new `is_or_under_market` + `_cand_market` helpers; the main pool is filtered under P2 ON; `_decide_pick_gated`'s pool is filtered the same way regardless of the driver `eligible` flag (it runs only when P3 is ON, so it is flag-gated by construction); the rule-21 fallback pool is filtered under P2 ON, returning pick None with a rule-17 reason and `no_bet_reason_code: None` when nothing non-Under remains (drivers handle pick None; code None lets their permitted-code fallbacks apply — this is not an edge-gate outcome so it must not wear the gate's code). (2) The merge (`files/goat_merge.py`): new `_board_pick_is_under` (verdict-level check via `_is_under_candidate`, agreeing with `merge_main.is_under_direction` by construction) and `_try_under_pivot` (swaps an Under board pick to `decide_pick`'s pick via `_swap_pick`; sets `pivoted=True`, `original_under_market`, `pivot_record`; strips the false "Story pick binds" rationale sentence when the replacement is not the story pick; records disagreement via `_record_engine_stands` so `_resolve_story` releases the leg; counts `under_pivots`, and `story_first_binds` only when the replacement is the story pick). Call sites: `_apply_story_phase3` (gated to branches where the normal path would not swap anyway — pick None or no gated story market) and `_apply_story_to_verdict` Phase 2 region (after `board_is_story`, before the `not found` branch). On a failed pivot it falls through to the existing branches and the merge gate withholds the board. (3) The verifier's checks already carry the rule (`goat_verifier_rederive.is_under_direction`, `goat_verifier_swap.py`) — verified, not re-implemented. AH landing: the merge-level pivot lands on `decide_pick`'s pick (best non-Under gated/story pick), matching the F-250 replay outcomes exactly; the AH-specific landing stays in the drivers' NE28 pivot (fires on the clean pick at batch time; on the 9 Dec evidence it fires for one of the five — Berkane — and lands on the fallback pool's best non-Under market because no AH line clears the bars). The merge does not re-run NE28. Also folded in (repo side of the goal-verifier two-way merge): live-ahead swap-target event threading into `files/goal_verifier.py` (`audit_swap_target(..., event=None)`, `audit_pick(..., event=event)` at both call sites), byte-identical to live. The repo-ahead early booking journal stays a live-sync item (see DRIFT.md).
- Verifier: New regression test `files/tests/test_phase8_or_under_newpath.py` (12 tests, real 9/10 Dec data + synthetics): the five are caught and pivoted under P2+P3 (4 under-pivots + 1 story bind) and P2-only (5 under-pivots) with exact landings; 10 Dec clean under both combos; flag OFF pins the shipped five standing with swaps 0; synthetic gate/fallback tests with flag-OFF controls; all four checkers agree on the five plus Or Over controls; `_swap_pick` refuses an Or Under target; the verifier event threading is proved by a recorder. Neighbours pass: `test_f250_or_under_ban`, `test_phase2_story_first_merge`, `test_story_merge_time`, `test_item3_acceptance.RegisterParserTest` (72 tests), `test_phase2_story_first` + `test_phase3_edge_gate` (64 tests).
- Register note: First filed as F-290 on the Phase 8 branch, then renumbered to F-301 at rebase time (11 Dec 2026): F-289 landed with Phase 4 (PR #125), F-290 landed with Phase 5 (PR #139), and the live register had already assigned F-291–F-300 to 11 Dec findings not yet ported into this repo register. F-301 is therefore the next free number across both registers. `files/tests/test_item3_acceptance.py` reserves F-291–F-300 in `KNOWN_UNASSIGNED_IDS` until those live entries are ported here; F-289 is dropped from that set because it has landed.

### F-302 — The standalone Goal Verifier could not block a bad board: its audit re-derived from the engine's computed fields, its blocker needed an opt-in flag the crons never passed, D10 read an engine-written field, and missing inputs passed silently (Phase 5)

- Date: 2026-12-10 (found while building Phase 5 of the story-first rebuild; Peter approved all six verifier fixes 10 Dec 2026 ~18:18 WAT)
- Severity: CRITICAL
- Source: `files/goal_verifier.py` (pre-Phase 5, now `files/engine/goal_verifier.py`): `would_block = engine_mismatch and args["blocking"]` (the blocker needed `--blocking`, which neither daily cron ever passed); `files/engine/goal_verifier_evidence.py` `audit_pick` / `resolve_lambdas` (the rationale lambda pair was the fallback when the Skellam inversion failed, so the audit could reproduce the engine's own error as SUPPORTED); `files/engine/goat_verifier_rederive.py` `rederive_leg` D10 (read the verdict's `previews_found` field, which the engine itself wrote); `files/engine/goal_verifier.py` per-leg loop (no tri-state, no inputs accounting — a leg the check could not judge was not distinguished from a supported one); `files/goat_merge.py:2181` C2 construction (only ran where the story was applied).
- Claim: Four holes, one outcome — the verifier could stamp a failing board PASS_LABELLED and the pipeline shipped it. (1) The audit re-derived from the engine's computed fields, so a wrong recorded number could be re-derived from itself and come back SUPPORTED (the F-229 order violation: on the Al Sadd leg the rationale pair recomputed the same 62.7%, delta 0.0, SUPPORTED, while the blended 1X2 said P(home win) 53.6% and the book said ~28%). (2) The publication blocker was opt-in: `would_block` was False unless `--blocking` was passed, and the crons never passed it — so the 8 Dec board (139/154 legs mismatch, 90.3%), the 9 Dec board (113/122, 92.6%) and the 10 Dec board (94/99, 94.9%) all shipped with verdict PASS_LABELLED, exit 0, `would_block` False. (3) D10 read `previews_found`, an engine-written count — the rule-16 web-search counts were never persisted anywhere, so the check measured the engine's own claim. (4) A leg with missing inputs was not flagged as such: the 9 Dec board carries 71 `cannot_derive_probability` legs and 0 agree, yet shipped. Separately, the C2 story/board comparison never ran on fixtures where the story was not applied, so the four 9 Dec disagreements (America de Cali v Bucaramanga, Dimas Escazu v Alajuelense, Sporting FC v Saprissa, SS Pennarossa v Tre Penne) were never surfaced.
- Evidence: Recorded `~/workspace/daily-runs/<date>/verifier_result_<date>.json`: 8 Dec — PASS_LABELLED, exit 0, `would_block` False, `blocking_mode` False, mismatch 139/154 (90.3%), `cannot_derive_probability` 75, agree 0; 9 Dec — PASS_LABELLED, exit 0, disagreement_share 0.926 (113/122), `cannot_derive_probability` 71, agree 0, swaps 2, labels 24; 10 Dec — PASS_LABELLED, exit 0, 94/99 mismatch (94.9%), `cannot_derive_probability` 40, swaps 4, labels 27. Verifier ran 05:41 (8 Dec), 07:18 (9 Dec) and 04:01 (10 Dec) — after booking on 8/9 Dec, before booking on 10 Dec. Mismatch bar record (`files/engine/phase5_checks.py`): on the recorded 9 Dec board, 51 legs carry both recorded and re-derived probability; gap distribution median 5.6, p25 2.3, p75 9.7, max 66.9; 51% above 5.0, 37% above 8.0 — the 5.0-pt bar sits above the validator's ±1.5 pt arithmetic tolerance and D4's 2.0-pt bar, below D5's 8 pp market-model bar, and matches the codebase's existing 5-pt materiality scale (`STORY_NEAR_TIE_PTS = 5.0`).
- Status: fixed
- Fix: branch `feat/phase5-verifier-foldin` (Phase 5 of the story-first rebuild, plan §7): the eleven verifier files moved into `files/engine/` with `files/engine_selfcheck.py` as the CLI entry point; the check is flag-gated (`GOAT_PHASE5_VERIFIER_FOLDIN`, default OFF; flag OFF byte-identical, proved by the `--dump-off` comparison in `files/phase5_proof.py`). Fix 1 — re-derivation from raw inputs first (F-229 order): `raw_only_verdict` strips engine-written claim fields, `resolve_lambdas`/`audit_pick` gained `trust_cited_pair=False` (a failed Skellam inversion is UNVERIFIABLE, never SUPPORTED on the cited pair). Fix 2 — tri-state outcomes (`SUPPORTED`/`CONTRADICTED`/`UNVERIFIED`) with per-leg `inputs_used`/`missing_inputs` accounting; UNVERIFIED is never SUPPORTED. Fix 3 — new M1 swap trigger on re-derivation mismatch beyond the 5.0-pt bar, swap target through the same screens (S6, pool gate, P1, P3) with a difference log; an unlogged swap blocks the run. Fix 4 — D10 rebuilt from the raw enrichment trail (`sources_used` + RSS news rows with fetch timestamps); a fixture with no countable raw trail is UNVERIFIED on D10, and the old field-read D10 path is removed under flag ON. Step 1 — the 0.25 `disagreement_share` block bar is enforced always-on (the `--blocking` opt-in is gone). Step 10 — C2 runs on every fixture where both views exist and are mappable, whether or not the story was applied. All callers re-pointed (two daily crons, checklist blocking gate, slip eligibility, board evidence rendering, WITHHELD triggering, post-booking verification, regen driver, `goat_verify` CLI, watchdog, golden-master freeze). The canonical result file `engine_selfcheck_result_<date>.json` is written always, flag ON or OFF.
- Verifier: `files/phase5_proof.py` — PROOF: PASS over the recorded 8/9/10 Dec boards (408 legs): (a) all three withheld under flag ON, exit 1 CANNOT_DERIVE_CAP (8 Dec 23 unjudged, 9 Dec 22, 10 Dec 14; cap 10%) — the stricter Phase 5 audit moves legs to UNVERIFIABLE, so the pre-existing cap trips before the disagreement-share block; the withheld event + page are emitted and the canonical result file is written on every withhold route (the early-canonical fix); (b) perturbed leg sr:match:72523578 (gap 0.0, +20 pts) -> CONTRADICTED, action SWAP; (c) consensus-deleted leg sr:match:77471500 -> CONTRADICTED with consensus recorded in missing_inputs (flagged, not passed; UNVERIFIED is for legs the checks could not judge at all); (d) 3 M1 swaps fired on the reduced 9 Dec board (120 of 142 verdicts, unjudged dropped), all in the difference log, none reverted by P1, all on the swapped board; (e) wiring: both daily crons call engine_selfcheck.py, --verifier at the canonical result files, 11 old files gone; (f) no-drop: swapped board carries all 120 reduced-board eventIds; (g) C2: all four 9 Dec fixtures surfaced (4 disagreements total). Flag-OFF byte-identical: the per-leg dump (408 legs, 8/9/10 Dec) from the new code with the flag OFF is identical to the dump from the base code at ddcd0f0 (diff empty). `files/tests/test_phase5_verifier_foldin.py`: 27 tests pass; verifier neighbours (test_stage_run_chain_d70, test_goat_verifier_poolweight, test_goat_verifier, test_goal_verifier_evidence, test_verifier_power_devig, test_ne28_verifier_swap_integrity, test_goal_verifier_independence, test_goal_verifier_ne5, test_f3_verifier_completion): 281 tests pass (1 skipped). NOT green: the full suite was not run (load/memory gate never cleared); test_regen_e2e's md5 failure is pre-existing on base (book_main_slips.py pins the old slips.json md5) and out of scope for this PR.
- Register note: Filed as F-290, the next free number after F-289 — F-289 was claimed in flight by Phase 4 (PR #125, merged 10 Dec 2026 as 8992343) while this branch was in flight, so this entry is filed as F-290 and sits after F-289 at rebase time. `KNOWN_UNASSIGNED_IDS` unchanged ({F-081, F-082, F-083, F-084}).
- Live-register renumber note (11 Dec 2026 replacement-board sync): filed in the repo register as F-290 (Phase 5, PR #139), but the live register had already assigned F-290 to the nightly-settlement finding and F-291–F-300 to 11 Dec findings. Renumbered F-302 here so both entries survive with unique ids; repo references to F-290 mean this entry.

### F-303 — Phase 5 disagreement bar withholds every normal board: any-of-D1–D10 metric, no-bets in the denominator, 25% bar initial/not fitted

- Date: 2026-12-11 (found 11 Dec ~10:07 WAT at the replacement-board gate; diagnosed 11 Dec ~10:13 WAT)
- Severity: CRITICAL
- Source: `~/workspace/daily-runs/2026-12-11/engine_selfcheck_result_2026-12-11.json` (replacement board: 172 legs, 136 mismatch / 7 agree / 6 unverifiable / 23 no-bets, disagreement 79.1%); `verifier_params.json` disagreement bar 0.25; Phase 5 proof record (F-302)
- Claim: The Phase 5 disagreement metric counts a leg as disagreeing when ANY of D1–D10 disagrees, and its denominator includes no-bet legs. On the 11 Dec replacement board that gives 79.1% overall and 91.3% on selections only, against a 25% blocking bar. Historical boards sit at roughly 90–97% on the same metric; no recorded board comes near 25%. The bar was recorded as initial/not fitted, changeable only through this register plus the A4 significance gate. The Phase 5 proof asserted that flag-ON boards would fail loudly/withhold when disagreement exceeded the bar — it proved the blocker fires, not that a normal board can pass. Turning the Phase 5 flag ON therefore withholds every normal board until the metric/bar are redesigned or the flag is rolled back. Two contributors are separable from the design flaw: D8 produced 39 false positives on this board from a binder bug (result_and_totals missing from the binder family map; the fallback substring scan bound an empty-name market and read an unrelated Yes price, rejecting verbatim Or-Over prices) — fixed 11 Dec, replay drops D8 disagreements 39 -> 0 of 149 priced legs; D6 contributed 93 legs where market-model EV was below -3% despite story-claimed edge, which is close to inherent in story-first selection and should not by itself block publication.
- Evidence: Replacement self-check result above (79.1% overall, 91.3% selections-only, bar 25%); historical disagreement norm ~90–97% across recorded boards; `verifier_params.json` bar recorded initial/not fitted; Phase 5 proof pass condition was withholding above the bar (F-302 verifier section); D8 replay after binder fix: 149/149 priced legs AGREE, 0 DISAGREE (before: 39 DISAGREE, all Or-Over markets).
- Status: open
- Fix: Redesign being implemented today (11 Dec 2026) per Peter's decision, not deferred to Sunday; A4 significance gate applies to the fitted thresholds, and the flag is re-enabled only after proof: (1) block publication only on hard-integrity checks D2/D3/D7/D8; (2) label, do not block, on model-disagreement checks D4/D5/D6/D10; (3) fit the label/disagreement bar from recorded board data instead of the initial 25%; (4) use selections as the denominator, excluding no-bets. Interim flag state is Peter's decision; this entry does not roll back or change any rollout flag.
- Verifier: (pending) redesigned metric replayed over recorded boards showing normal boards pass the hard-integrity block while seeded integrity faults still withhold; fitted thresholds derived from data with the A4 gate result attached; Phase 5 flag re-enabled only after that proof passes.

### F-304 — Acquire stage 3 has no checkpoint, progress, or budget: a restart during sequential weather enrichment loses the whole acquire

- Date: 2026-12-11 (second-board acquire re-attempt killed by service restart in stage 3; 09:42 WAT events/enrichment reused)
- Severity: HIGH
- Source: `~/workspace/daily-runs/2026-12-11/acquire_second.log` (stops after "beyondELO teams indexed: 1469", i.e. inside stage 3c weather); run log 11 Dec second-board entry; `files/acquire.py` stage 3c
- Claim: Stage 3c geocode+forecast is sequential, up to two 25s-timeout fetches per fixture, with no progress output, no time budget, and no checkpoint — events.json is written only after stage 3 completes. A slow Open-Meteo is indistinguishable from a hang, and any restart in stage 3 discards stages 1-2 (bookie odds + gismo, the expensive irreplaceable part). The 11 Dec kill was a service restart, not a proven code hang; the code defect is the missing resilience around it.
- Evidence: acquire_second.log ends at beyondELO indexed (stage 3b done, 3c silent); run log records kill by service restart in stage 3 and reuse of 09:42 events/enrichment; acquire.py fetch timeout 25s, weather loop had no prints/budget, first events.json write after stage 3d.
- Status: fixed
- Fix: stage-2 atomic checkpoint `events_checkpoint.json` before stage 3; weather progress every 30 fixtures; stage-3c budget `GOAT_STAGE3_WEATHER_BUDGET_S` (default 600s) after which remaining fixtures record the skip as their weather error and acquire proceeds. Live + repo PR (second-board close-out). Repo register port of F-302/F-303/F-304 still owed.
- Verifier: `files/tests/test_second_board_closeout.py` pins checkpoint-before-stage-3, budget and progress; acquire not re-run against live board state.

### F-305 — Slip eligibility still implemented the pre-Phase-5 contract, starving every slip pool (11 Dec second board)

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/slip_builder.py` `eligibility()` (KEEP_LABELLED never eligible; WEAKLY_SUPPORTED/UNVERIFIABLE audit ineligible; blanket VERIFIER_FLAG gate; self-check CONTRADICTED KEEP ineligible) vs the Phase 5 redesign principle (hard integrity excludes/labels, model disagreement labels only and ships).
- Claim: On the 11 Dec 2026 second board (172 fixtures, 139 selections) eligibility starved the pool to 31/139: 85 KEEP_LABELLED excluded (76 GOAL_STORY model disagreement + 9 M1 hard), 19 self-check-contradicted KEEP excluded, 4 WEAKLY/UNVERIFIABLE audit excluded. Match result, Corners, NONSENIOR and 20,000 odds shipped empty/removed although the underlying selections existed; the morning board (pre-labels) had filled them.
- Evidence: Parent-verified counts on the 11 Dec verdicts; fail-before tests in `files/tests/test_empty_slip_categories.py` (9 failures + 2 errors on unmodified code). Dry-run after the fix on the same verdicts: 130/139 eligible (only the 9 M1 hard legs excluded), every category fills except xG (0/172 fixtures with xG values — genuine data gap) and Overnight (4 early fixtures, 0 early selections on the main board, no standing code).
- Status: fixed
- Fix: branch `fix/empty-slip-categories` (stacked on `fix/second-board-closeout`): eligibility excludes only hard integrity — M1/hard trigger, NOT_SUPPORTED audit or swap target, calibrated edge below -5, cut family, Under-direction, missing verifier/swap-target audit. GOAL_STORY/GOAL_BOTH, WEAKLY_SUPPORTED/UNVERIFIABLE, self-check CONTRADICTED without a hard trigger, unresolved story disagreement and VERIFIER_FLAG on a non-hard leg are labelled-but-eligible, flag ON or OFF. `slips_config.json` eligibility notes updated to match.
- Verifier: `test_empty_slip_categories` eligibility + board tests; dry-run table on 11 Dec verdicts (scratch, board/codes untouched).
- Register note: Filed as F-305 — F-302–F-304 are assigned in the live register / in flight (F-304 in the stacked second-board closeout) but not yet ported into this repo register, so they are reserved in `KNOWN_UNASSIGNED_IDS` until ported.

### F-306 — Family category pools only saw each fixture's final pick, so Corners/Match result/Halves could almost never fill

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/slip_builder.py` `_filtered_pool()` family filter over eligible final selections only.
- Claim: Corners had 0 final selections on 11 Dec while 19 fixtures carried an evaluated corners best_line (16 positive edge); match-result final selections were 38 1X2 + 10 DNB + 2 DC yet only 1 eligible family leg survived; halves had 11 final selections and 1 eligible leg, with 99 halves best_lines (97 positive edge) invisible to the pool.
- Evidence: Parent-verified best_line counts on the 11 Dec verdicts (`verdicts.json` evaluated_families); fail-before family-pool tests in `files/tests/test_empty_slip_categories.py`. Dry-run after the fix: Corners 10 legs from 15 candidates, Match result 10 from 104, Halves 10 from 82.
- Status: fixed
- Fix: family categories draw candidate legs from `evaluated_families` best_line per eligible senior fixture (corners; 1x2+draw_no_bet+double_chance; halves+both_halves — config `build.best_line_families`), positive calibrated edge only, odds > 1, no Under-direction, hard fixtures excluded, plus the final selection when in family; one leg per fixture (higher edge wins), ranked by calibrated edge, cap 10, thin books short with counts. Candidate legs carry the exact bookAs triple and `sourced_from="family_best_line:<family>"`; the validator checks them against the recorded best_line and the verifier never rewrites them on a swap.
- Verifier: `test_empty_slip_categories` family tests (fill, no-Under, hard excluded, final-selection dedupe, bookAs triple).
- Register note: Filed as F-306, next after F-305; F-302–F-304 reserved as live-only (see F-305 note).

### F-307 — 20,000 odds exhausted the starved pool below target and duplicated the Lottery ticket; empty categories rendered a generic reason

- Date: 2026-12-11
- Severity: MEDIUM
- Source: `files/slip_builder.py` `_build_accumulate()` (20,000 odds) and the empty-category rendering in `build_report.py` / `build_telegram_codes_message.py`.
- Claim: With a 31-leg pool the 20,000-odds accumulation exhausted at the Lottery product (3,042.90) with an identical leg set, so dedup removed it; xG and Overnight empties rendered as generic "no qualifying selections" although the real causes (0/172 xG values; 4 early fixtures, empty early slip, no standing code) were known.
- Evidence: 11 Dec second board `codes.json` / report; fail-before 20k-identical and telegram-reason tests in `files/tests/test_empty_slip_categories.py`. Dry-run after the fix: 20,000 odds 24 legs @ 20,225.74, distinct from Lottery (40 legs); xG/Overnight carry counted empty reasons.
- Status: fixed
- Fix: 20,000 odds accumulates eligible edge-ranked legs to target/cap 40, extends into remaining positive-edge selections (edge, then odds; hard legs never resurrected) or swaps in higher-odds remaining legs when cap-bound, and never holds a Lottery-identical set (lowest-odds leg swapped for the next distinct candidate, noted). `build_slips` returns every category with legs or `empty_reason` + `pool_counts`; slips.json, the report table and the Telegram message render the real reason, generic text only as fallback.
- Verifier: `test_empty_slip_categories` 20k distinct/target, identical-swap, empty-reason and telegram tests; 11 Dec dry-run.
- Register note: Filed as F-307, next after F-306; F-302–F-304 reserved as live-only (see F-305 note).
### F-308 — "Or Over" composites dominated selections and slips: story order beat edge, slip pool starved, no diversity evidence

- Date: 2026-12-11
- Severity: MEDIUM
- Source: `files/goat_scoring.py` `_decide_pick_gated()` (Phase 3 story walk), `files/slip_builder.py` eligibility (F-305), `files/build_report.py` (no diversity section).
- Claim: result_and_totals ("Draw/Home/Away Or Over X.5") was 37/139 selections (26.6%) and 28/31 Lottery legs on 11 Dec although the median fixture had 89 offered markets and 18 families were priced. Three causes: (1) the Phase 3 walk stopped at the FIRST gated story market in arbitration order, not the max calibrated edge among story-aligned gated markets — chosen pick was within 0.05 points of the best evaluated best-line edge on only 14/139 fixtures, median best-vs-chosen gap 5.8 points; (2) slip eligibility starvation left 28 of 31 eligible legs result_and_totals (F-305), so edge-ranked slips inherited the concentration; (3) calibrated edge itself favours high-probability composites: the F7 band map fitted on 1X2 argmax picks gives a -3.8 point discount (i.e. +3.8 confidence) at 70%+ implied, so Or-Over best lines carried median +3.8 band inflation vs +1.0 for 1X2 — noted, not changed here; refitting per family is a calibration decision, not a slip fix.
- Evidence: 11 Dec `verdicts.json` / `story_verdicts.json` / `events.json` / `slips.json` (median 89 offered markets/fixture, max 1,292 mostly player props, 316 distinct market names, 18 families with best lines); fail-before max-edge test in `files/tests/test_market_diversity_f308.py`. Dry-run simulation on 11 Dec best lines (story-aligned max edge): result_and_totals 37 -> 8, halves 11 -> 47, both_halves 7 -> 29, 1x2 38 -> 14; median edge gain +4.3 points. No artificial diversity forced.
- Status: fixed
- Fix: `_decide_pick_gated` evaluates every story entry and picks the max calibrated edge among story-aligned gated candidates (story order breaks exact ties only; every entry recorded, winner flagged chosen). Report gains a Market diversity section: family counts/shares, priced coverage, median offered markets, catalogue-only statement (player props and other markets with no model/data remain unpriced — an invented edge is worse than no price), and a guard flagging any family over 35% of selections (basis: largest historical share 31.0% halves on 10 Dec; 2 Dec 20.8%, 11 Dec 27.3%) with the reason required in the report.
- Verifier: `test_market_diversity_f308` (max-edge story-aligned, tie-break, no unaligned hijack, diversity counts/flag/no-flag) + `test_phase3_edge_gate`; 11 Dec dry-run simulation.
- Register note: Filed as F-308, next after F-307; F-302–F-304 reserved as live-only (see F-305 note).
### F-309 — Peter's 39 ground-truth selections: 0/39 exact match; corners-total story leg could never match engine; slip odds bands

- Date: 2026-12-11
- Severity: MEDIUM
- Source: `files/story_selector.py` `ENGINE_MARKET_FOR_STORY`, `files/slip_builder.py` band accumulation, `files/slips_config.json`.
- Claim: Against Peter's 39 top-40 selections (corners x4, AH x5, DC Home-or-Away x7, team totals x4, Goal Bounds x2, Over 3 x5, DNB x2, Both Halves No x2, Or-Over x4) the board matched 0/39 exact markets and chose Or-Over on 15/39. Peter's family was priced (best_line present) on 37/39, but: story "Total Corners" mapped to engine market "Total Corners" while engine candidates carry the book name "Corners - Over/Under", so a corners-total story leg could never match; DC Home-or-Away best lines priced exact but at edge <= 0 on the replay fixtures (gate-rejected); AH/corners best_line is the max-edge line (team corners / other handicap lines), not Peter's exact line; 2 fixtures D-42 excluded (Talleres Women thin data; Inter Santa Tecla league "Primera Division, Reserves" development marker, Data 0 — level Senior but reserve competition, not a level misclassification). Slip odds also ignored Peter's band rule (3 odds shipped 2.44).
- Evidence: replay table `~/workspace/scratch/empty-slips-2026-12-11/replay/replay.md` (39 rows, cause classified per fixture); 11 Dec verdicts/story verdicts/events.
- Status: fixed
- Fix: "Total Corners" maps to "Corners - Over/Under" (F-308 max-edge story-aligned pick already lets corners/AH/DC/team-totals/goal-bounds win when their calibrated edge is highest; no artificial quotas). Leading-digit odds bands (Peter 11 Dec 13:45 WAT): 3 odds [3,4), 100 [100,200), 1000 [1000,2000), 20,000 [20000,30000) — accumulate into band, skip legs breaching the exclusive ceiling and try later legs that fit, band-fit swaps when safest-first stalls below the floor, never reach the ceiling, closest below floor ships with the band reason and achieved odds in the name/report. Dry-run 11 Dec: 3 odds 5@3.23 (was 2.44 shipped / 2.33 dry), 100 odds 21@113.49, 1000 odds 29@1,123.96, 20,000 24@20,225.74 — all inside band.
- Verifier: `test_market_diversity_f308` band + corners-mapping tests; `test_empty_slip_categories` 20k band re-pin; 11 Dec dry-run.
- Register note: Filed as F-309, next after F-308; F-302–F-304 reserved as live-only (see F-305 note).
### F-310 — Board shipped longshots against the bookmaker, negative-edge and maths-error picks, and no-bets with no written reason (Batch A, board audit 11 Dec 2026)

- Date: 2026-12-11 (board audit of both 11 Dec boards; fix approved same day)
- Severity: HIGH
- Source: `files/board_gate.py` (new), hooked in `files/merge_main.py` after normalisation and in `files/validate_board.py` as structural check R27.
- Claim: The gate asked only whether estimated chance beat implied chance, so a 17% pick at odds implying 14.2% shipped (Acad Viitorul Cluj 1X2 Home @6.25, previews away majority), a negative value edge shipped (CS Drobeta, -2.6), and a +78.6-point raw edge shipped (FC Arda). Nine no-positive-edge fixtures carried an empty reason, stale "scores below the selected market" text survived with nothing selected, reserve sides (Dinamo 2, FCSB 2, Voluntari II, Craiova II and more) were labelled Senior, and equal-lambda data-void fixtures were priced silently.
- Evidence: Dry-run command `python3 files/board_gate.py ~/workspace/daily-runs/2026-12-11/verdicts.json` over the recorded 11 Dec 2026 verdicts (189 verdicts, 153 selections): 15 selections under 40% confidence and 26 under 50% before, 0 below the floor after; 5 story-aligned fall-throughs, 11 longshot_watch, 1 quarantined raw edge, 1 negative-edge block; 52 written no-bet reasons (all 9 previously empty reasons written, with data score, markets offered, best edge and rule); 13 reserve fixtures reclassified out of Senior; 1 equal-lambda data-void flagged. validate_board R27: 122 findings on the raw board, 0 on the gated board.
- Status: fixed
- Fix: branch `fix/audit-batch-a-selection-gate`: new `files/board_gate.py` — 40% confidence floor with fall-through to the next story-aligned candidate at >=40% with positive calibrated edge, else labelled longshot_watch (NO_BET verdict, never a slip leg); story-agreement check (story_disagrees, recorded preview majority, or lambda gap >=0.75 against a result pick) requiring a written data-backed `story_override_reason`; raw edge >25 points quarantined and recorded even when a fall-through rescues the fixture; negative value edge hard-blocked; every NO_BET gets a written reason with numbers and one of five buckets (no_data, no_value, story_value_conflict, kicked_off, nonsenior_thin); reserve team names (trailing 2/3/II/III/B/Reserves) reclassified out of Senior; equal lambdas flagged data-void; reason text reconciled to the shipped market/outcome and NO_BET records stripped of market/confidence. Already-booked early-pass selections are recorded exempt, never rewritten.
- Verifier: `files/tests/test_board_gate_batch_a.py` (19 tests, fixtures mirroring the 11 Dec failure shapes) plus `test_validate_board` (103 tests together) and neighbours `test_d42_non_senior_exclusion` + `test_f227_classifier` (35 tests) green. Dry-run numbers above; today's delivered board and codes untouched.
- Register note: Filed as F-310 to avoid the in-flight F-305..F-309 entries on the empty-slip-categories branch; F-302..F-304 reserved in `KNOWN_UNASSIGNED_IDS` until their entries land.

### F-311 — VERIFIER_FLAG excluded at board scale: 85 of 139 selections flagged, 2 reached a slip; data-rich fixtures filtered off every slip (board audit Finding 3, Batch B)

- Date: 2026-12-11 (board audit of both 11 Dec boards; fix approved by Peter 11 Dec 2026)
- Severity: HIGH
- Source: `files/slip_builder.py` `eligibility()` (blanket `verifier_flag` exclusion under Phase 4, F-289; `KEEP_LABELLED` never eligible; `selfcheck_contradicted` exclusion); 11 Dec 2026 second board `verdicts.json` / `slips.json` (read-only dry-run).
- Claim: The flag designed for isolated bad legs was applied at board scale. Second board: 85 of 139 selections carried VERIFIER_FLAG, only 2 reached a slip; eligible pool was 31 legs. Of 54 selections with Data score >= 80, only 22 were on any slip (11 of 23 with Data>=80 and confidence>=75). Of the 85 flagged legs, 76 were GOAL_STORY model disagreements and 9 M1-triggered; 17 carried hard-integrity evidence (M1 trigger or a hard arithmetic D2/D3/D7/D8 disagreement). A further 19 KEEP legs were excluded as `selfcheck_contradicted` with no M1 trigger and no hard code recorded — the same model-disagreement class. One leg was dropped at booking on a fetch failure with no retry and no named note on the delivered board.
- Evidence: Read-only dry-run on `~/workspace/daily-runs/2026-12-11/` (Phase 4 flag ON): eligible 31 -> 96 under scoped flags; VERIFIER_FLAG legs eligible 0 -> 53 of 85 (17 hard-integrity exclusions remain; the rest still face the audit gate — 12 audit_UNVERIFIABLE, 1 audit_WEAKLY_SUPPORTED, 2 story-disagreement blocks among flagged legs); data-rich on slips 22/54 -> 31/54; Data>=80 & confidence>=75 on slips 11/23 -> 16/23, the other 7 carrying written exclusion reasons (3 audit_WEAKLY_SUPPORTED, 4 hard-integrity flag). Per-category eligibility table produced for all 13 categories (e.g. defensible_10 pool 94 eligible; corners_10 pool 0 — family_mismatch 94, xg_10 pool 0 — no_xg 94; those pools are another fix's territory, now visible instead of silent). Fail-before: `files/tests/test_audit_batch_b_slip_eligibility.py` errors on base (module absent); 13 tests pass after.
- Status: fixed
- Fix: branch `fix/audit-batch-b-slip-eligibility`: new `files/slip_eligibility.py` layer over slip_builder (builder untouched). (1) Flag scope: only hard-integrity flags (hard D2/D3/D7/D8 arithmetic disagreement or M1 trigger, per the Phase 5 split) exclude from slips; model-disagreement labels (GOAL_STORY/GOAL_BOTH KEEP_LABELLED, self-check CONTRADICTED with no hard evidence) label but do not exclude — the leg is re-judged by slip_builder.eligibility itself on a normalised copy, so the audit gate and every veto still bite and no veto logic is duplicated. (2) Per-category eligibility report: eligible/excluded counts with reason tallies, machine-readable plus printed summary lines the board can render. (3) Data-rich route: a Data>=80, confidence>=75 leg must reach a slip or carry a written exclusion reason; route-in is via the widened Defensible pool (swap over the lowest-confidence non-data-rich leg only when recorded confidence is higher; append when short of cap; one leg per fixture, cap 40 respected, thin books short). Route-ins require full eligibility and non-negative calibrated value edge — accumulator EV multiplies per-leg return factors, so padding negative value multiplies the whole ticket down (research: OddsFantasy positive-EV parlay maths; PySoccer accumulator probability/margin compounding; calibration-vs-accuracy distinction, WCWINS Academy; value-audit slip-structure proposal S-1 edge ranking kept for value slips, Top 5 trial unchanged). (4) Booking: `book_slips_api.py` gives a fetch-failed leg one retry (cached failure evicted, paced re-fetch) and records named booking-drop notes in the bind audit and booking log for the delivered board; other drops are decisions and are never retried. `regenerate_board.py` pool lists use scoped eligibility. Integration note: the main slip build still calls slip_builder.build_slips from build_report.py; switching that one call to slip_eligibility.build_slips_v2 (and rendering report summary_lines) is the remaining wiring, deliberately left to land after the parallel empty-slip-categories branch that heavily edits build_report.py/slip_builder.py.
- Verifier: `files/tests/test_audit_batch_b_slip_eligibility.py` 13/13 (flag scope hard/model/audit-gate, report counts, data-rich route seat/negative-value reason/hard-flag reason, booking retry once/no-retry-on-decision/drop note). Dry-run numbers above; three_odds built empty in the dry-run because events/enrichment inputs were not passed (builder's documented degraded behaviour), so dry-run slip odds are not board-comparable for that category. Today's delivered board and codes untouched.
- Register note: Filed as F-311 — F-302 to F-310 are claimed by parallel 11 Dec branches (empty-slip categories F-305 to F-309 among them) not yet on main; `KNOWN_UNASSIGNED_IDS` in `files/tests/test_item3_acceptance.py` reserves them until each lands.

### F-312 — Pricing coverage was invisible: families that cannot be priced scored zero in silence (Batch C)

- Date: 2026-12-11 (board audit Finding 5, approved Batch C)
- Severity: MEDIUM
- Source: 11 Dec 2026 recorded board (172 fixtures, median 89 markets offered, 22 families evaluated); `files/market_coverage.py` (new).
- Claim: Catalogue coverage is not pricing coverage. Anytime goalscorer, cards/shots/fouls and clean sheet priced 0/172 while offered on 25/15/153 fixtures; handicap 3-way priced 27/172 (offered 164), shots on target 14/172. Nothing published offered-vs-priced per family, so a zero score read as "evaluated, no value" instead of "not priced". Correction to the audit text: corners were offered on 23/172 fixtures and priced on all 23 (not 93 offered-but-unpriced — 93 was the count of Corners Over/Under market entries across lines, not fixtures); the corners gap is line coverage and model shape (F-313), not fixture coverage.
- Evidence: `python3 files/market_coverage.py ~/workspace/daily-runs/2026-12-11` — read-only dry-run over the recorded 11 Dec run (`market_coverage.board_coverage`): clean_sheet offered 153 priced 0; handicap_3way 164/27; anytime_goalscorer 25/0; cards 15/0; corners 23/23; median markets offered 89.0 — matching the audit's median and family counts except the corners offered split corrected above.
- Status: fixed
- Fix: branch `fix/audit-batch-c-corners-coverage`: new `files/market_coverage.py` — FAMILY_MARKETS register for all 22 families, FAMILY_STAGE proof-gated staging (team totals / handicap variants / corners / clean sheet / shots partial; anytime goalscorer and cards not priced; no unproven family ships picks by appearing here), per-fixture status priced / "not priced — offered by the book, no priced line" / not offered, board aggregate and markdown table, read-only CLI over a run folder. Report wiring is deliberately not in this branch (build_report.py is edited by the empty-slip branch); the table is publishable as-is.
- Verifier: `files/tests/test_audit_batch_c_corners_coverage.py` CoverageTest (3 tests, fail-before on base: module absent; pass after). Dry-run table above reproduced from recorded data, board unchanged.
- Register note: F-302–F-311 are claimed in flight by the parallel 11 Dec audit/empty-slip branches; reserved in KNOWN_UNASSIGNED_IDS until they land.

### F-313 — Corners priced with plain Poisson on a fixed line set, additive rates (Batch C)

- Date: 2026-12-11 (board audit Finding 5, approved Batch C)
- Severity: MEDIUM
- Source: `files/analyse_batch1.py`–`analyse_batch4.py` corners block (plain Poisson, team 3.5/4.5 and total 7.5/8.5/9.5 only, additive 0.5*(for+against) rates); `files/build_batch5.py` / `files/analyze_batch6.py` corners (Poisson); `files/corners_pricing.py` (new).
- Claim: Corners cluster (serial dependence), so plain Poisson is too narrow; the literature uses negative binomial / compound Poisson (Yip et al. 2021, arXiv:2112.13001, 20,190 matches, measured variance/mean 1.1856 — already carried in story_selector COUNT_VARIANCE_RATIO). Team expectation should be corner-winning rate x opponent conceding rate x venue adjustment, not an additive average. Fixed lines also left most offered Over lines unpriced: 116 corner candidates on the recorded board vs 269 offered Over lines priced by the new module across the same 23 fixtures.
- Evidence: `python3 ~/workspace/scratch/audit-batch-c/dry_run.py` — dry-run read-only on 11 Dec recorded data: corner candidates 116 -> 269, fixtures priced 23/172 before and after (book offers corners on 23), 84 gate-passing lines on 17 fixtures. Peter's four corner picks under the new model: Udinese Over 8.5 @1.32 mu 11.56 P 79.1% imp 69.7% calibrated edge +8.4 gate pass; Magdeburg Over 8.5 @1.40 mu 10.53 P 70.2% imp 64.4% edge +4.8 pass; Bielefeld Over 8.5 @1.44 mu 9.75 P 62.1% imp 66.3% edge -5.2 fail; Bolton Over 7.5 @1.26 mu 8.67 P 61.8% imp 72.2% edge -10.6 fail. Two pass, two honestly fail — the model is not tuned to agree.
- Status: fixed
- Fix: branch `fix/audit-batch-c-corners-coverage`: new `files/corners_pricing.py` — NB Over pricing (variance ratio 1.1856, whole-line push), multiplicative winning x conceding / league-mean expectations shrunk n/(n+5) with the measured +0.95 venue split, rule-23 n>=3 quarantine, Over only (corners Under is Under-direction, rule 17 — existing rule, unchanged), selectable only at confidence >= 40% (Batch A floor) with positive calibrated edge. Drivers hook flag-gated GOAT_BATCHC_CORNERS_NB (default off, old block byte-identical): analyse_batch1-4 price every offered Over line via the module; build_batch5/analyze_batch6 swap Poisson for NB in their corners blocks. Game-state standardisation stays in corners_model.py (no state-mix data today, rates unchanged and flagged).
- Verifier: `files/tests/test_audit_batch_c_corners_coverage.py` NbModelTest + PriceCornersTest (8 tests, fail-before on base, pass after); py_compile on all six drivers; dry-run above. Flag flip is a separate approval after proof.
- Register note: See F-312 note on reserved F-302–F-311.

### F-314 — Board confidence, raw probability, implied probability and edge could disagree with each other and ship unflagged (Batch D, Finding 4)

- Date: 2026-12-11 (board audit, both boards)
- Severity: MEDIUM
- Source: `files/board_honesty.py` (new) vs the 11 Dec 2026 verdicts.
- Claim: Confidence, raw probability, calibrated edge and EV are computed on different bases and printed side by side with no coherence check. Second board: 41/139 selections raw edge at or below zero, 11 negative-EV, 3 confidence/raw gaps over 20 pts, 9 round-integer template confidences.
- Evidence: Dry-run of the new check on the recorded 11 Dec `verdicts.json` (153 selections incl. early-pass rows): 53 flagged — raw_edge_nonpositive 45, negative_ev 11, conf_raw_gap 3, edge_arithmetic_mismatch 17, edge_sanity 3; 34 template confidences labelled.
- Status: fixed
- Fix: branch `fix/audit-batch-d-board-honesty`: `coherence_check`/`coherence_summary` flag each incoherent selection with code, reason and values. Tolerances grounded in research (value-audit brief; pooled calibration classification n=1,279, mean raw 77.6% vs claimed 63.8% — hence conf/raw flag at 20 pts, beyond the systematic discount; arithmetic identities at the validator's 1.5 pts; edge sanity 25 pts). Round-integer confidences labelled `template_confidence`.
- Verifier: `files/tests/test_board_honesty.py` coherence tests (fail-before import error, pass-after green); dry-run numbers above, read-only, today's board untouched.
- Register note: F-314..F-316 for Batch D (11 Dec board audit); F-305..F-312 left for the other audit batches.

### F-315 — Replacement/midday boards shipped with no diff against the previous board and no odds age; kicked-off fixtures silently dropped (Batch D, Finding 7)

- Date: 2026-12-11 (board audit)
- Severity: MEDIUM
- Source: `files/board_honesty.py` (new).
- Claim: Only 16/172 fixtures kept the same pick morning-to-second board (audit count); 21 became no-bets purely because the re-run happened at 12:44 WAT; odds retrieved 08:36 WAT with no age stated at delivery.
- Evidence: Dry-run diff of recorded 11 Dec `verdicts.json` vs morning backup `verdicts.json.pre-gv-main-2026-12-11` (same market+outcome+specifier = kept): kept 9, changed 130, became no-bet 33 (21 kicked_off, 9 no_positive_edge, 3 d42_non_senior), 17 new early fixtures. Odds age 08:36→13:15 WAT = 4h 39m.
- Status: fixed
- Fix: `board_diff` returns kept/changed/became-no-bet/became-selection with reasons; kicked-off-in-the-rerun-window entries are `protected` with the earlier pick in `standing_pick` and the label "earlier pick stands (kicked off in the re-run window)". `odds_age` returns retrieval timestamp, age at delivery and a stale label; a missing retrieval time is reported as not recorded, never invented.
- Verifier: diff/odds-age tests in `files/tests/test_board_honesty.py`; dry-run above.
- Register note: see F-314.

### F-316 — Per-fixture data gaps and short slip categories were invisible on the board (Batch D, Finding 8 + category contents)

- Date: 2026-12-11 (board audit)
- Severity: MEDIUM
- Source: `files/board_honesty.py` (new).
- Claim: Data score, previews found and xG provenance were recorded in files but not surfaced per fixture; thin-data picks were not labelled or kept out of slips by default; category labels ("Halves 10" shipping 1 leg) described intention, not contents.
- Evidence: `files/board_honesty.py` dry-run on 11 Dec verdicts.json: Data score present 185/189, previews 189/189, xG basis `none` on 189/189 (sources named, home/away values null — no xG actually used), thin-data 31/189. Categories: Halves 10 shipped 1/10 legs.
- Status: fixed
- Fix: `data_line` per fixture (Data score, previews, xG basis real/proxy/mirrored/none, odds age; thin-data labelled with `slip_eligible_default=False`), `data_line_completeness`, and `category_contents` (legs/target/short_by/reason_if_short, using eligible-pool counts when supplied).
- Verifier: data-line/category tests in `files/tests/test_board_honesty.py`; dry-run above.
- Register note: see F-314.


### F-317 — Partial delivery never alerted: 8 Dec codes message never attempted, no absence check

- Date: 2026-12-11 (ledger read-back resolution)
- Severity: HIGH
- Source: `files/delivery_ledger.py`, `files/pipeline_health.py`.
- Claim: The 8 Dec Telegram codes message was never sent and never attempted (no INTENDED entry); dedupe and integrity checks only inspect entries that exist, so nothing alerted that day. Message-id sequence read-back proved NOT_SENT; entry resolved append-only 11 Dec.
- Evidence: Live ledger 8 Dec SENT families = report + all_fixtures only; `delivery_ledger.py completeness --run-date 2026-12-08` now exits 2 naming codes NOT_SENT, 11 Dec exits 0. Historical note: 4 Dec all_fixtures also absent (stream not yet running then) — guard is forward-looking from the 06:05 tick.
- Status: fixed
- Fix: `delivery_completeness` checks absence per channel: once any board family (codes/report/all-fixtures, canonicalised across sender label variants) is SENT, every family must be SENT; never-attempted and INTENDED/AMBIGUOUS/NOT_SENT-only families are named. Withheld-only day is complete. Wired into `pipeline_health.py check` past 06:00 WAT (06:05 cron): partial board or unreadable ledger alerts exit 2 same morning. Scope: ledger-recorded channels (Telegram); WhatsApp/main-chat sends are not in this ledger and remain unverified by this guard.
- Verifier: `files/tests/test_f317_delivery_completeness.py` (9 tests) + live-ledger runs above.

### F-318 — Early-pass picks shipped exempt from Batch A gate; story odds_check dropped at merge (D-63)

- Date: 2026-12-11 (D-63 cohort audit)
- Severity: HIGH
- Source: `files/board_gate.py`, `files/merge_early.py`, `files/goat_merge.py`, `files/merge_main.py`, `files/story_selector.py`.
- Claim: Early-pass selections were the worst cohort (-66.1% ROI) and exempt post-booking (`board_gate_early_exempt` recorded, never gated); story `odds_check` never reached final verdicts, so R27 unverified-story-odds FAIL could not fire.
- Evidence: `files/tests/test_early_gating_odds_check.py` plus dry-run gate on recorded early boards 2-11 Dec: 106 selections -> 39 after gate (30 quarantined raw edge >25, 37 negative value edge); 11 Dec early 4 -> 0, all quarantined (raw edges 26.5-35.8). odds_check propagation dry-run: 11 Dec 19 propagated / 134 mismatch / 0 R27-would-fail; 10 Dec 28 / 68 / 0.
- Status: fixed
- Fix: `gate_early_verdicts` (Batch A, no early exemption) runs in `merge_early.py` merge + rebuild modes before slips/booking, fail-closed if gate unavailable, early candidates wired for fall-through; main merge keeps exemption for already-booked picks. `odds_check` emitted in story handoff, carried by `load_story_verdicts` from recorded outer records, propagated merge-owned only when final pick matches story market+outcome (mismatch recorded, never inherited), including early verdicts appended in `merge_main.py`.
- Verifier: `files/tests/test_early_gating_odds_check.py` (9 tests); dry-run numbers above, read-only.
- Follow-up: early driver edge basis is inflated vs main board (quarantine rate proves it); recalibrating early confidence/edge is separate work, cap not weakened.

### F-319 — Early-pass edge basis inflated vs main board: unanchored agent model

- Date: 2026-12-11 (F-318 follow-up)
- Severity: HIGH
- Source: `files/build_early_analysis.py`, `files/goat_scoring.py`.
- Claim: The early driver priced from an agent-written model file whose 1X2 triple was never anchored to the book (median max |model - de-vigged book| 15-22 pts, 6-11 Dec), and half for-rates were unshrunk empiricals incoherent with match lambdas (11 Dec Sporting away halves summed 1.87 vs la 1.11). Main drivers fit lambdas to the book 1X2/total and blend 60/40 toward de-vigged implied. Same edge formula, different basis: early claimed raw edges median ~25 pts vs main-board 1.5-6, so the Batch A 25-pt cap quarantined 28/59 recorded early selections 6-11 Dec (11 Dec 4/4).
- Evidence: `files/tests/test_early_edge_main_basis.py` plus recorded early verdicts vs model files 6-11 Dec; re-proof rerunning the driver on recorded early boards 6-11 Dec after recalibration: picks raw-edge median 8.7, quarantined ~5/60, 11 Dec claimed value edges 26.5-35.8 -> 10.9-21.4 with 0 quarantined. Research: selecting max claimed edge with no story constraint is a winner's-curse machine (largest market disagreement is usually the model's largest error; blending toward the market is the standard shrinkage fix — FootInsights "Can you beat the bookmaker with maths?"; betting-forum blending test: model alone worse than market on log-loss, blend better than both).
- Status: fixed
- Fix: `gs.main_basis_early_model` recalibrates the agent model onto the main basis before pricing, treating agent lambdas as preview xG: total 50/50 with book-implied total, split 60/40 toward book-fitted split, 1X2 triple 60% Poisson / 40% de-vigged book, half for-rates rescaled coherent with recalibrated lambdas. Measured half rates (D-18) and corners untouched. Original agent values preserved under `agent_model`. The 25-pt cap is NOT weakened (pinned by test).
- Verifier: `files/tests/test_early_edge_main_basis.py` (5 tests); recorded-board re-proof above, scratch only.
- Follow-up: max-edge selection with no story input still claims median value edge ~13 vs main ~3.4; story selector at 22:00 remains the structural fix.

### F-320 — WhatsApp/main-chat sends unverifiable by completeness guard

- Date: 2026-12-11
- Severity: MEDIUM
- Source: `files/delivery_ledger.py`, pipeline cron mirror.
- Claim: F-317 guard covered Telegram only; WhatsApp board/all-fixtures/Feeling Lucky and main-chat delivery had no ledger entries, so a missing send on those channels could not alert.
- Evidence: `files/delivery_ledger.py` plus `~/workspace/daily-runs/2026-12-11/run_log_2026-12-11.md` WhatsApp landing verified from cron run history; `python3 files/delivery_ledger.py completeness --run-date 2026-12-11` showed no WhatsApp/main channel before backfill.
- Status: fixed
- Fix: `record_channel_delivery` + `record-delivery` CLI record WhatsApp/main sends from evidence only (cron run verified / read-back), append-only, identical evidence deduplicates, corrected board creates attempt-N. Completeness expectations are channel-aware: WhatsApp board+all_fixtures+feeling_lucky, main codes/report/all_fixtures, Telegram unchanged. Pipeline cron instructs recording after verification/presentation; never record without evidence, never resend. 11 Dec backfilled from run-log cron-run evidence.
- Note: filed live as F-319 concurrently with the early-edge F-319 (PR #177); renumbered F-320 on live sync to avoid collision — repo port must use F-320.

### F-321 — Fresh-board checklist 5 FAILs were verifier/projection mismatches

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/run_checklist.py`, `files/build_report.py`, `files/verify_fixtures_file.py`, `files/story_validator.py`, `files/engine_selfcheck.py`, `files/acquire.py`.
- Claim: fresh board checklist exit 1 with acq-count, an-scored-share, slip-build, rep-fixtures, st-story-rules FAIL; all-fixtures 7/9; booker post-verify 64 problems. Each traced to a verifier/projection mismatch, not a board defect: non-board empty inventories, D-20 flag treated as gate, leg value_edge/c_hat dropped by the slips projection, empty-inventory unavailable set, corners Phase 2 exemption not mirrored in the validator, codes resolved by display name instead of category and alternative-market legs compared to the final selection.
- Evidence: `~/workspace/scratch/fresh-board-2026-12-11/checklist_fresh.log` plus `~/workspace/daily-runs/2026-12-11/checklist.json`; fixed checklist on the same board: acq-count WARN, an-scored-share WARN, rep-fixtures PASS, st-story-rules WARN, booker verify 0 problems.
- Status: fixed
- Fix: classify empty inventory by board membership (board fixture still FAILs), scored-share below floor WARN per D-20, leg projection carries value_edge/c_hat/bookAs/level/score_breakdown, accumulated legs presented rank-ordered, fixtures verifier unavailable set includes empty inventory, story validator mirrors corners exemption as WARN, booker verify resolves codes by category and checks alternative-market legs against their source, acquire retries empty detail once when listing priced the fixture and records the empty-inventory error.
### F-322 — Self-check swaps reintroduced gated picks; gate ran only at merge

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/board_gate.py`, `files/engine_selfcheck.py`, `files/regenerate_board.py`.
- Claim: The Batch A board gate ran at merge time (merge_main.py) but not after the engine self-check promoted its swapped board. Swaps reintroduced picks the gate had cut: the 11 Dec 2026 fresh board booked 11 codes, then validator R27 failed 27 times (below-floor story-against longshots conf 6-28, raw-edge quarantine 25.7, NO_BET stale pick text). The gate was re-applied by hand (57 -> 51 selections), slips rebuilt and re-booked.
- Evidence: `files/tests/test_selfcheck_swap_gate.py` plus `~/workspace/scratch/fresh-board-2026-12-11/validator_fresh.log` (27 FAIL), `board_gate_post.log` (manual gate counts), `validator_fresh2.log` (PASS after manual gate); replay of the recorded pre-gate board through `board_gate.gate_board_file` reproduces the manual counts exactly (61 verdicts, 57 -> 51, 5 fallthroughs, 5 longshot_watch, 1 quarantined) and is idempotent.
- Status: fixed
- Fix: `board_gate.gate_board_file` gates a verdicts file in place, fail-closed on any remaining R27-shape violation, and reports whether selections changed. `engine_selfcheck --promote` (both Phase 5 flag paths) now promotes, gates, and rebuilds slips.json from the gated board before report/book; gate or rebuild failure quarantines slips.json and exits non-zero. The regen driver gates again after verify (covering --verifier-cmd overrides) and rebuilds slips before report/book. Board-gate CLI exits non-zero when violations remain after gating.
- Verifier: `files/tests/test_selfcheck_swap_gate.py` (8 tests) plus recorded-board replay above.

### F-323 — Early pick has no story input; story runs at 22:00 but never binds

- Date: 2026-12-11 (F-319 follow-up)
- Severity: MEDIUM
- Source: `files/build_early_analysis.py`, `files/early_story_shadow.py`, early-pass cron mirror.
- Claim: The story selector already runs LIVE at 22:00 before the verifier, but only feeds the verifier; the early pick stays max calibrated edge with no story input (claimed median value edge ~13 vs main ~3.4 after F-319). `build_early_analysis` reads `early_story/story_verdicts.json`, a path nothing writes (cron writes `<run>/story_verdicts.json`).
- Evidence: `files/early_story_shadow.py` dry-run on recorded early boards 6-11 Dec (8-9 Dec story file missing, counted): direct story-pick binding fails the unchanged Batch A gate 0/49 (story calibrated edge median -7 to -9; band-discounted confidence below de-vigged implied), so binding must use main-style story-aligned fall-through over gated candidates (`gs.decide_pick`, Phase 2/3/7), simulated in shadow. Recorded candidates predate F-319 recalibration, so simulated claimed edges stay inflated (median 12.6-31.3) — shadow from tonight measures the true effect on recalibrated candidates.
- Status: open
- Fix: record-only `early_story_shadow.py` (no driver imports it, test-enforced; fail-open, never blocks booking) logs early pick vs story pick vs simulated binding per fixture. Cron mirror note added; live cron body application is the parent step after tonight's 22:00 run so tonight is undisturbed. Promotion bar: >=7 shadow nights, simulated median claimed edge materially below max-edge median and gate-pass rate at least equal, then bind in merge_early behind a flag, Batch A gate unchanged.
- Verifier: `files/tests/test_early_story_shadow.py` (5 tests).

### F-324 — Fresh-board audit Batch A: kicked-off leg, Tier 1 NO_BET, best-line floor, silent exclusions

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/book_slips_api.py`, `files/book_main_slips.py`, `files/slip_builder.py`, `files/slip_eligibility.py`.
- Claim: audit 01/05 (`board-audit-fresh-2026-12-11`): Etoile Carouge leg booked 26s after 20:15 WAT kickoff in 6 slips (bind-time check, mint later — check-then-act gap); Tier 1 shipped Academico Over 1.5 while board said NO_BET; Match family best-lines at confidence 19.8-33.4 bypassed the 40% floor; three selections excluded from every slip with no written reason.
- Evidence: audit reports 01-integrity.md / 05-slips.md; `files/tests/test_f324_audit_batch_a.py` reproduces the 20:15:26 case.
- Status: fixed
- Fix: 30-minute delivered-board kickoff buffer in both bookers and Tier 1 pool; per-leg `kickoff_recheck` immediately before each share POST (unknown kickoff relies on bind live check; known inside buffer drops named `kickoff_too_close` in unmatched); Tier 1 pool excludes NO_BET/longshot_watch verdicts with counted reasons; family/totals best-lines require confidence >= 40 (missing fails closed); `selection_exclusions` writes a reason for every selection on no slip, rendered in eligibility summary lines.
- Research: TOCTOU guidance — re-validate at point of use, never trust a stale check (tacnode.io/glossary/race-condition; nhimg.org TOCTOU explainer); closing line is the last pre-kickoff price, so a post-kickoff leg has no valid pre-match price basis (fasthorseswin.com/calculator/closing-line-value; polycoolapp.com/learn/live-betting on in-play repricing/suspension). Parameter note: 30 min is Peter's approved delivered-board buffer, wider than the prior 10, absorbing bind-to-mint delay observed 11 Dec.
- Verifier: `files/tests/test_f324_audit_batch_a.py` (4 checks) plus neighbouring slip-eligibility/empty-category tests.

### F-325 — Inventory widening: corners/full markets only 23/189, thin detail never re-fetched

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/acquire.py` Stage 1, `files/inventory_widening.py`.
- Claim: corners markets existed on only 23/189 fixtures; median detail inventory 75 markets vs median listing totalMarketSize 84. Mostly the book's catalogue (low fixtures offered Main/Goals/Half/Combo only, ~67 markets; corners/bookings/players groups only on large-catalogue fixtures), but 8 fixtures had zero detail despite a priced listing, 17 detail below half their listing, and 5 large-listing (~515) fixtures had no Corners group with no refetch or not-offered accounting.
- Evidence: audit `board-audit-fresh-2026-12-11/06-corners-coverage.md`; recorded 11 Dec events.json counts (189 fixtures, corners 23, median detail 75, median listing 84, zero-detail 8, groups: Main 181, Goals 162, Half 137, Combo 115, Corners 23, Bookings 22, Players 25); Ligue 2 five at listing ~515/detail 226/no corners = book not offering, to be confirmed by refetch not assumed.
- Status: fixed
- Fix: `inventory_widening.py` classifies every fixture (missing_detail / thin_detail / large_no_corners / full_with_corners / thin_catalogue_not_offered), re-fetches candidates once paced (default 1.0s, budget 80 extra calls, both env-tunable) with the bizCode guard (19411 never merged), merges the market union, and records not_offered_confirmed when a large fixture still has no corners. Wired fail-open into acquire.py after Stage 1; writes inventory_coverage.json (before/widening/after). CLI dry-run over a recorded run folder prints the plan without fetching.
- Research: rate evidence in-repo — prep_snapshot_odds 1s pace on 599 fixtures hit bizCode 19411 ~30%, 3s cleared it; widening is a capped tail pass (<=80 calls) after Stage 1's one-call-per-fixture, so 1s pace plus 19411 rejection is proportionate, pace env raised on big days. No invented markets: widening only re-reads the book's own detail endpoint.
- Verifier: `files/tests/test_inventory_widening.py` (6 tests) plus dry-run proof on recorded 11 Dec run folder.

### F-326 — Confidence uplift, dual EV basis, unshrunk halves rates shipped

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/coherence_gate.py`, `files/board_gate.py`, `files/slip_eligibility.py`.
- Claim: fresh-board audits 03/04: confidence >= raw_prob on 43/51 (template uplift, no calibration discount credited), 9 negative-EV picks shipped claiming positive value, 5 raw_edge <= 0, Both Halves raw = unshrunk last-10 rate, 15 evidence-delta > 5 pts, DC edge_basis split EV/implied.
- Evidence: `~/workspace/scratch/board-audit-fresh-2026-12-11/03-data-backing.md`, `04-coherence.md`; replay of fresh verdicts through gated board: 51 -> 28 selections, 21 coherence-blocked, 0 negative-EV/raw<=0 shipped, remaining violations none.
- Status: fixed
- Fix: c_hat = raw - band discount capped at raw (discount credited, uplift never); confidence/value/raw/EV recomputed on single calibrated push-adjusted basis; hard-block raw<=0, value<=0, EV<0, evidence delta >10 selection / >5 slips, odds-implied-only; Both Halves Beta shrinkage toward evidence recomputation or 0.65 prior (weight 10); DC/DNB printed p_win_dc/p_push/dc_basis; fall-through story-directed only. Research: Efron-Morris shrinkage, Brown 2008, Guo et al. 2017 calibration.

### F-327 — Market register/story pool covered 17 of 316 offered market types

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/market_register.py`, `files/story_selector.py`, `files/market_coverage.py`.
- Claim: inventory audit 08: 316 distinct names, 69.3% of rows outside the 22-family register; story pool 17 types, no AH/team totals/clean sheet/corner handicap. Root causes: Asian Handicap is name "Handicap" with "Asian" in the desc (indexer checked the name, all AH rows landed ah_euro, zero AH legs); team totals are "Home O/U"/"Away O/U" (indexer required "total goals", zero indexed, synthetic [o,o*1.5] devig); Corner Handicap misfiled into goals-handicap bucket.
- Evidence: `board-audit-fresh-2026-12-11/08-inventory-detail.md`; register replay on recorded 11 Dec inventory (status-0 rows 25,796, 314 names): selectable 11,368 rows/66 names, shadow 5,986/85, record-only 8,442/163, unmapped 0; richest fixture replay 98 story legs/22 market types (AH 16, Handicap 14, Team Over 7, Clean Sheet shadow 2, Draw or BTTS 1, Excluded 3, DC&Total 3).
- Status: fixed
- Fix: `market_register.classify_market` maps every name to family+stage (selectable/shadow/record-only with named reason, unknown counted unmapped); story arms added from the one score grid: AH by desc, handicap 3-way, team totals all offered lines with real pair devig, clean sheet shadow (eligible=False, proof pending), draw-or-BTTS, excluded goals, goal bounds 1-2..3-5, result+totals lines 0.5-4.5, double-chance & total; corners extended types shadow in register (Batch D owns corners pricing; existing total/team Over path unchanged); coverage table offered/priced/selectable + register denominator. Player/bookings/exact/timing record-only counted, never selectable without a data basis.
- Research: Dixon & Coles 1997 score grid -- one joint distribution prices all groupings coherently (predictionengine.app/learn/dixon-coles-soccer-model; sekin.in Dixon-Coles write-up, checked 11 Dec); unproven families shadow until proof, apparent edge from uncalibrated model is usually model error (footinsights.com "Can you beat the bookmaker with maths?"); coverage denominators published (dev.to coverage-gate audit).
- Verifier: `files/tests/test_market_register_expand.py` (7 tests) plus neighbouring story/corners-coverage suites.

### F-328 — Corner selections only team Over 3.5; most corner markets never priced

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/story_selector.py`, `files/corners_pricing.py`, `files/corners_coverage_shadow.py`, `files/market_coverage.py`, `files/validate_board.py`, `files/acquire.py`.
- Claim: Fresh-board corner selections were 3x team Over 3.5 + 1x Home Over 4.5 carrying the 3.5 probability; booked Corners legs all team Over 3.5. No total line, corner handicap, 1X2, range or team 2.5/5.5 ever selected. Four layers: corners offered 23/189 fixtures; `index_inventory` filed Corner Handicap into ah_euro and all 1H corners into halves, dropped 1X2/range; live drivers hardcode team {3.5,4.5}/total {7.5,8.5,9.5} Poisson (NB flag OFF, proof failed); distance rule made only the line below mu selectable.
- Evidence: audit 6 `scratch/board-audit-fresh-2026-12-11/06-corners-coverage.md`; shadow dry-run 11 Dec recorded board: 1,281 rows, 23 fixtures, corners offered 23/189, every offered market priced or named not-priced. Research: Yip et al. compound-Poisson corners (20,190 matches, variance/mean 1.1856); SmartBet/FootInsights practitioner NB models — one overdispersed distribution per team prices totals/team/handicap/range coherently, Poisson misprices tail lines most.
- Status: fixed
- Promotion: selectable promotion open (shadow until NB proof passes)
- Fix: corner markets indexed before handicap/halves buckets (1H separate counts, regression test); `price_all_corner_markets` prices every offered full-time corner market from the two team NB distributions (total/team all lines, handicap difference distribution with push, 1X2, ranges, odd/even; 1H named not-priced, no measured share); rung above mu competes in would_select with anti-trivial floor kept; NEW markets record-only via `corners_coverage_shadow.py` (no driver imports, test-enforced; existing selectable path unchanged) until NB proof passes January retest; validator R28 line-exact hard-fail; corners coverage table on board face; acquire records corners_market_count (detail fetch already per fixture — widening is book-side, shadow header tracks offered count daily).
- Verifier: `files/tests/test_corners_coverage.py` (8 tests) plus shadow dry-run above.

### F-329 — Verifier supported=0/51: integrity and model opinion folded into one outcome; D12 stale

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/engine/phase5_checks.py`, `files/engine/goal_verifier.py`, `files/engine/goat_verifier_rederive.py`.
- Claim: fresh-board self-check contradicted 46/51, supported 0, unverified 15. Root cause structural, not board quality: SUPPORTED required AGREE, AGREE required every D-check to agree, including model-disagreement D4/D5/D6 which penalise the claimed edge by construction (D6 38/51, D5 35/51, D4 22/51). The 5 legs with all hard checks agreeing but D4 CANNOT_DERIVE counted UNVERIFIED, and 10 NO_BET legs diluted unverified 5 -> 15. VERIFIER_FLAG carried no scope, so hard and model flags were indistinguishable on the board (58/127 slip legs). D12 still approved 12 categories (Top 5 missing) and demanded combined-score order on slips ranked by calibrated edge / story conviction / calibrated_p, flagging every slip.
- Evidence: audit 04-coherence.md; replay of recorded `engine_selfcheck_result_2026-12-11.json` through the fix: supported 44, contradicted 7 (the hard D7/D8 legs, none on slips), unverified 0, model disagreement 44/51 reported separately.
- Status: fixed
- Fix: `leg_outcome` splits integrity (hard D2/D3/D7/D8 only) from model codes/outcome; `honest_counts` excludes NO_BET/SKIPPED and reports model disagreement count/share beside verified share; verdicts carry `verifier_label_scope` hard_integrity vs model_disagreement (label string kept for existing readers, eligibility unchanged); D12 approved 13 incl. Top 5 and checks each slip against its config rank field (value_edge, story_conviction tuple, calibrated_p/p_model_pct), skipping order judgement when the rank field is absent.
- Verifier: `files/tests/test_f329_verifier_supported_split.py` (7 tests) plus recorded-board replay above.
- Note: Batch E's parallel `honest_counts` split (PR #187) is superseded by this entry's `honest_counts`/`leg_outcome`; Batch E must rebase and drop its duplicate split, keeping render/ledger/family work.

### F-330 — Two data scores, story-thin ships, false story agreement

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/data_honesty.py`, `files/board_gate.py`, `files/goat_merge.py`, `files/merge_main.py`, `files/build_report.py`.
- Claim: fresh board verdict vs story data scores diverged >=20 pts on 41/51 selections with slips/report using the higher; 6 story-thin (data_100=39) selections shipped thin_data=False; story_disagrees=False on 51/51 while exact story match was 4/51 and self-check agree 0/51; odds_check on 11/51, rationale odds ~18h stale; engine xG none 51/51 while rationale mentioned preview xG 49/51; news 100 with zero verified rows.
- Evidence: `board-audit-fresh-2026-12-11/03-data-backing.md` audit 03 (51 selections checked); `files/tests/test_batch_c_data_honesty.py` replay through new gate: 51 selections -> 0 ship (40 data-honesty blocked, 11 odds-check blocked on stale recorded odds), rates exact-match 4/51, self-check agree 0/51.
- Status: fixed
- Fix: single published data score = lower of verdict/story (both preserved), published <40 or story-thin gates to NO_BET; divergence >=20 recorded/labelled (sanity replay: rubrics differ by construction, verdict median 85 vs story 55, divergence alone blocked 40/51 fresh-odds selections — double-counting the stricter rubric; fresh-odds replay ships 45/51, 6 thin blocked); story_disagrees truthful exact market+outcome, unaligned disagreement gated, aligned fall-through recorded; odds_check re-derived exact shipped market from inventory retrieved within 2h or gated; xG basis printed (Not publicly available when none); news capped 40 with zero verified rows; board rates published in verdicts doc and report.
- Verifier: `files/tests/test_batch_c_data_honesty.py` (8 tests).

### F-331 — Story gate: selections story-directed only, no non-story fallback

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/goat_scoring.py` (`_decide_pick_gated`), `files/story_gate.py`, `files/validate_board.py` R29.
- Claim: fresh-board audit 03: story exact match 4/51 against story selection, self-check agree 0/51, story_disagrees=False 51/51. Root cause: when no story market cleared the Phase 3 edge gate, decide_pick let the max-edge non-story gated pick stand.
- Evidence: `files/story_gate.py` replay on 11 Dec fresh verdicts: aligned 47/51, 4 violating selections caught (story_unaligned/no_story_pick + untruthful flag); audit `board-audit-fresh-2026-12-11/03-data-backing.md`.
- Status: fixed
- Fix: story present but no story-aligned gated market returns pick None, no_bet_reason_code story_value_conflict, story_disagrees True; board gate converts any surviving disagreeing pick to NO_BET; validator R29 recomputes exact/fall-through alignment, blocks odds-implied-only and untruthful story_disagrees, prints exact/aligned/agree rates. Early pass no-story gap unchanged (shadow F-323; story binds at merge).
- Research: odds-implied probability recovers the book's belief after margin removal, not independent information (Shin 1993); value audit 5 Dec: edge needs information the close lacks.
- Verifier: `files/tests/test_story_gate.py` (8 tests) plus updated Phase 3 tests.

### F-332 — Validator/merge NO_BET enum missed coherence_gate; enum hand-copied in two places
- Date: 2026-12-11
- Severity: HIGH
- Evidence: board_gate.py coherence branch sets code "coherence_gate"; validate_board.NO_BET_CODES and merge_main.PERMITTED_NB_CODES lacked it (grep, 11 Dec); scorecard reasons covered 5/15 codes.
- Status: fixed
- Claim: board_gate (F-326) emits no_bet_reason_code "coherence_gate", but validate_board.NO_BET_CODES and merge_main.PERMITTED_NB_CODES never listed it, so every coherence-blocked NO_BET failed validator R21 / merge validation permanently. The enum lived as two hand-copied literals and drifted from its emitters; build_scorecard.NO_BET_REASONS covered only 5 of 15 codes.
- Fix: single source files/no_bet_codes.py (17 codes incl. coherence_gate, data_honesty_gate, odds_check_gate); validate_board and merge_main import it; scorecard reasons completed for all 17. tests/test_no_bet_codes_enum.py statically scans every literal emitter in files/*.py (field, _nb_code, board_gate code/bucket/classify_bucket, D-42 constants) and fails if an emitted code is unregistered or a consumer drifts; dynamic test proves a coherence-blocked pick becomes a valid NO_BET.
- Audit: all gate reason codes checked — acquisition/story, Phase 3 no_positive_edge, D-42 pair, Batch A buckets/labels, F-326 coherence_gate. coherence_gate was the only unregistered emitter at audit; the completeness test then caught Batch C data_honesty_gate/odds_check_gate on merge and they were registered in the same change.

### F-333 — Fresh-board audit batch E: renamed codes unchecked, ledger vacuous, halves concentration

- Date: 2026-12-11
- Severity: HIGH
- Source: `files/regenerate_board.py`, `files/run_checklist.py`, `files/delivery_ledger.py`, `files/pipeline_health.py`, `files/slip_eligibility.py`, `files/build_report.py`, `files/engine/phase5_checks.py`, `files/family_edge_audit.py`.
- Claim: 11 Dec fresh board report missed 3 renamed band codes (QCNNDL/XULNZS/LAZPQ2) and the honesty/eligibility section; completeness passed on second-board WhatsApp/main entries; halves+both_halves 70.6% of selections, Top 5 5/5; self-check supported=0 with contradicted 46/51 diluting the label.
- Evidence: `~/workspace/scratch/board-audit-fresh-2026-12-11/01-integrity.md`, `02-methodology.md`, `05-slips.md`; family audit on scored history (5-6 Dec excluded): halves gap +2.0pts roi/pick -0.094, both_halves gap +15.5pts roi -0.289 (n=32), corners gap +25.4pts roi -0.301 claimed_edge_inflated, AH/DC/goal_bounds underconfident — halves concentration is not supported by realised family returns.
- Status: fixed
- Fix: regen verifier iterates codes.json itself (renamed slips included) and requires the honesty section; checklist rep-build asserts honesty section + every booked code present; completeness takes board_generated_at freshness (stale sends named STALE_BEFORE_BOARD) and expected channel kinds (absent channel named), pipeline health derives board time from codes.json; halves super-family 35% cap on generic slips swap-or-drop, never negative pad, board-face concentration warning incl. super-family share; honest_counts splits contradicted hard vs model-only with board explanation; family_edge_audit.py claimed-vs-realised/CLV per family, never pooled.
- Verifier: `files/tests/test_f333_batch_e.py` (11 tests).
- Collision note: PR #187 merged Batch E as F-332, colliding with validator F-332; renumbered Batch E to F-333 (register, code and test references) in PR #192 so numbering is sequential and matches live.

### F-334 — Closing drivers whole-loaded 773MB events.json, OOM losing closes
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/closing_odds.py`, `files/closing_snapshot_driver.py`, `files/closing_sweep_summary.py` (maybe_finalize loaded fixtures, then compute_summary loaded them again).
- Claim: events.json grew to 773-810MB (full market inventory per fixture); closing code json.load'ed the whole file though it only needs scalar identity fields (eventId, kickoff, home, away). Enrich/acquire peaks ~3.2GB; closing ticks OOM-killed, closing coverage/summary missed closes for scoring.
- Fix: `files/fixture_stream.py` streaming slim loader parses the fixture array incrementally, keeps scalar fields only, peak bounded by largest single fixture; all three closing drivers use it for events/early_events (incl. next-day early). Verdicts unchanged (small).
- Evidence: 12 Dec events.json 811,585,150 bytes; slim load 632 rows/632 kickoffs in 2.9s at 50MB peak (probe 12 Dec); coverage compute_summary 11 Dec 98.5% (64/65, missing 1), 12 Dec due 10/10.
- Status: fixed
- Verifier: `files/tests/test_fixture_stream.py` large synthetic fixture regression.

### F-335 — Corners data present, drivers blind: side-id dropped by OOM compacting, lambda read only per_match
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/enrich_v2.py`, `files/early_enrich_v2.py`, `files/goat_scoring.py`, `files/analyse_batch1.py` (mirrored batch2/3/4, `files/build_batch5.py`), `files/corners_pricing.py`.
- Claim: 12 Dec corners offered 123 fixtures, lastx data on 122/123, yet drivers priced 2 and Corners slip pool was 0. Root: run-folder OOM compacting of match_statistics/timeline docs dropped match.teams, so team_rates failed "team side not identified" x5,972 and matches_with_data=0 slate-wide; drivers then read only per_match corners_for gated n>=3, ignoring corners_lastxextended and season averages already in enrichment.
- Evidence: `~/workspace/scratch/corners-12dec-probe/REPORT.md`; recorded Fulham v Brentford (sr:match:72221484) uid 43, past match 72221454 teams Tottenham uid 33 / Fulham uid 43, per_match all unusable, lastx for 3.6/against 5.8 n=5.
- Status: fixed
- Fix: compacting ported into repo retaining slim team uids (stats+timeline, enrich+early); _identify_side normalises uid types and falls back to season-fixtures record; failures counted in coverage side_identification with warning. goat_scoring.non_goal_lambda fallback per_match -> corners_lastxextended (n>=3, shrunk n/(n+5)) -> season average labelled (stronger n/(n+15)), provenance per side in md; same chain SoT/cards; corners_pricing shadow path same fallback. NB selectable flag, haircut and quarantine unchanged.
- Verifier: `files/tests/test_f335_corners_side_lambda.py` (6 tests, recorded fixture); replay recorded 12 Dec enrichment: 122/123 offered fixtures priced (was 2), 521/632 overall.

### F-336 — 12 Dec delivery incomplete: artifact clash, unrecorded WhatsApp, determinism rebuild OOM

- Date: 2026-12-12
- Severity: HIGH
- Source: `files/send_telegram.py`, `files/create_whatsapp_jobs.py`, `files/pipeline_health.py`, `files/build_fixtures_file.py`, `files/verify_fixtures_file.py`, `files/run_checklist.py`.
- Claim: 12 Dec board booked/delivered but 06:05 health alerted delivery incomplete (all_fixtures NEVER_ATTEMPTED Telegram; board/all_fixtures/feeling_lucky NEVER_ATTEMPTED WhatsApp; main unrecorded). Causes: send-text hardcoded ledger artifact codes_text, so the all-fixtures withheld notice clashed with the already-SENT codes text and was refused; WhatsApp jobs said "do nothing else" and relied on a coordinator F-320 recording step that never ran; deliver stage recorded ok with no completeness validation; all-fixtures withheld 8/9 because determinism check 9 demanded a second full build, which OOM-killed at 632 fixtures.
- Evidence: `files/tests/test_f336_delivery_permanent.py`; 12 Dec ledger entries (codes_text/report SENT Telegram, withheld notice only after manual distinct-artifact send; WhatsApp delivered 05:11-05:12 WAT, recorded only in recovery); health alert 06:05 WAT exit 2.
- Status: fixed
- Fix: `send_telegram.py --artifact` on send-text/send-document (bare-label validated; withheld notices pass all_fixtures_withheld, family all_fixtures); WhatsApp jobs self-record F-320 immediately before final reply (identical evidence deduplicates), withheld-notice variant job (`--fixtures-withheld`, auto-detected from all_fixtures_withheld_<date>.txt), feeling-lucky job created by the same script when its message exists; `pipeline_health.py validate-delivery` + `record-stage deliver --validate-delivery` validates the completeness plan (Telegram SENT families, scheduled self-recording WhatsApp jobs, main package) before deliver may record ok, gaps downgrade the stage naming them; builder writes determinism proof manifest (streaming SHA-256 of inputs/builder/outputs + generated_at) and verifier check 9 re-hashes against it with NO rebuild, checklist requires 9/9 (retired "8/9 proven elsewhere").
- Verifier: `files/tests/test_f336_delivery_permanent.py` (10 tests) plus neighbouring whatsapp/health/completeness/telegram/fixtures suites.

### F-337 — Corners shadows OOM/zero-row silent; board reason false blanket
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/corners_coverage_shadow.py`, `files/corners_pressure_shadow.py`, `files/fixture_stream.py`, `files/market_coverage.py`, `files/build_report.py`, `files/run_checklist.py`.
- Claim: 12 Dec corners offered on 123 fixtures, priced on 2, Corners slip empty; coverage shadow OOM-killed whole-loading 774MB events.json + enrichment, pressure shadow 0 rows, neither banked a shadow day nor named the failure; board reason claimed "no corner data/market" where both existed.
- Evidence: `~/workspace/scratch/corners-12dec-probe/REPORT.md`; streaming replay on recorded 12 Dec inputs: offered 123/632, rows 0 (rates broken upstream, items 1-2), peak 84MB, named failure exit 2 both shadows.
- Status: fixed
- Fix: fixture_stream incremental array/object iterators + slim non_goal_rates loader; both shadows stream events one at a time and write rows incrementally; offered>0 with 0 rows is named failure `corners_shadow_zero_rows` in meta header, stderr and exit 2; board corners table prints reason split not-offered/offered-no-rates/offered-rates-not-priced/offered-priced-not-selected/offered-priced-selected with counts; checklist item an-corners-priced FAILs when corners offered>=20 and priced==0.
- Verifier: `files/tests/test_corners_coverage.py` TestShadowStreamingAndReasonSplit.

### F-338 — Story corners mu constant 9.5; CORNERS story_pick lost/incomplete in merge
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/story_selector.py` (build_features counts), `files/goat_merge.py` (propagate_story_data, Phase 3 swap/engine-stands).
- Claim: 12 Dec probe items 3-4: mu_corners was the constant 9.5 on all 633 story verdicts (last-5 count rates absent) while enrichment carried corners_lastxextended on 625 fixtures, 122 of 123 corners-offered; story CORNERS selections recorded story_pick outcome None and fall-through overwrote story_pick with the shipped market, losing the original story direction.
- Evidence: `~/workspace/scratch/corners-12dec-probe/REPORT.md`; `files/tests/test_f338_corners_story_mu.py` Cardiff-like mu raw 13.40 shrunk, propagate CORNERS Over 2.5 complete.
- Status: fixed
- Fix: build_features reconciles corners mu last-5 -> corners_lastxextended for/against n>=3 (mu_side=(for+opp against)/2, shrunk n/(n+5)) -> season average labelled k=15, provenance on verdict (mu_corners_home/away, corners_mu_source, corners_rates_verified) and data_100 credit +10 verified; propagate_story_data records complete original story_pick (derived Over line, family, story) with displaced fall-through as story_market_used; Phase 3 swap/engine-stands preserve original story_pick. NB selectable flag GOAT_BATCHC_CORNERS_NB stays OFF, extended corner markets stay shadow, corners haircut 12.6 unchanged.
- Research: corners overdispersed count data, NB/compound-Poisson (Yip et al.; Laurens & Palsson 2023); empirical-Bayes shrinkage vs hard n cliffs (probe report citations).
- Verifier: `files/tests/test_f338_corners_story_mu.py` (8 tests).

### F-339 — 12 Dec pipeline: suite 10 failures, checklist validator OOM, gate basis mismatch
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/run_checklist.py`, `files/validate_board.py`, `files/fixture_stream.py`, `files/goat_merge.py`, `files/slip_builder.py`, `files/board_gate.py`, `files/engine/goal_verifier.py`.
- Claim: suite 4623 tests 10 failures before booking (R27/R29 gates invalidated frozen-board pins 118->241 FAIL, swap-revert re-shipped Under on R29 mention, merge let published pick stand when story gate returned no pick, regen stage list stale, golden v7 stale, as-of patch test missing new deps); checklist 16 PASS 8 FAIL with validator_exit -9 (checklist + validator each whole-loaded 774MB events.json); slip-build ranking broken by halves-guard re-sort; haircut rewrote leg raw_prob breaking R19; board 41 selections / 591 no-bets (coherence 219, data_honesty 142, longshot 60, story 60) from upstream value_edge vs de-vigged implied (median +5.6pts vs actual price) feeding a gate judging EV vs obtainable price.
- Evidence: `~/workspace/daily-runs/2026-12-12/suite_main_2026-12-12.log`, `checklist.json`, `~/workspace/scratch/pipeline-fix-2026-12-12/GATE-AUDIT.md`; validator streamed peak 122MB on 12 Dec board.
- Status: fixed
- Fix: fixture_stream.load_gate_events streamed slim rows for checklist+validator; merge pick-None converts to honest NO_BET story_value_conflict/no_positive_edge with gated_original_pick preserved; swap-revert only on R17/R24/R26/R27 target findings, never R29; halves guard re-sorts by configured rank_key; haircut demotes ranking edge only, raw_prob untouched; fallthrough rescue judged/ranked on EV vs actual odds; pins re-baselined at equal strength with composition asserted; golden promoted v7->v8 reviewed (validate 218->356 FAIL, board_hash unchanged). No threshold relaxed: EV/data/confidence floors unchanged, data=35 band shadow-only per gate audit.
- Verifier: `files/tests/test_f339_pipeline_fix.py`.

### F-340 — Gate-audit follow-up: root causes, data=35 shadow, rejection record, broken scales, stream strictness
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/gate_shadow.py`, `files/board_gate.py`, `files/coherence_gate.py`, `files/story_selector.py`, `files/goat_merge.py`, `files/fixture_stream.py`, `files/refresh_selection_odds.py`.
- Claim: 12 Dec gate audit remaining proposals: thin data (86% of 591 no-bets) counted under four codes; fall-through rescue unauditable (33 rescued, 0 shipped, no per-candidate reasons); data=35 cohort (79, EV>=0, conf>=40, story-matched, 70% halves) one coarse step below the 40 floor with no shadow scoring; story_data_100 two values slate-wide (39x498, 30x134, story_thin 632/632); calibration discount 0 in 478/487 rows unlabelled; stream parser swallowed truncation/trailing garbage; gate events re-parsed 41-68s vs 120s checklist timeout; refresh-odds script run-folder-only hardcoded 2026-12-12.
- Evidence: `~/workspace/scratch/pipeline-fix-2026-12-12/GATE-AUDIT.md`; replay on recorded 12 Dec verdicts: root causes no_data 445, nonsenior_thin 62, longshot 47, story 18, coherence 17, no_markets 2 (surface coherence 219 -> root 17); shadow eligible 80 admitted record-only, proof-counted 13 under halves cap.
- Status: fixed
- Fix: single primary root cause per no-bet in fixed gate order (thin data-primary over judgement gates, never over no_markets/kicked_off) plus secondary flags, stamped by board gate with report counts; data=35 record-only shadow tier, full cohort banked, halves super-family capped at 35% of the promotion proof sample, promotion bar >=200 scored + hit>=claimed + CLV>=0 + parent decision, never automatic; per-candidate fallthrough_rejections with reasons (conf/EV-basis/value/raw/story/under/odds) and pool size; calibration signed fitted discount + basis label recorded, positive fitted discount applied in full, fitted uplift never credited (c_hat<=raw); smooth story data score (venue partial credit, components + uncapped score recorded/propagated, thin cap 39 and V-T1 preserved); stream strict mode raises on truncation/trailing garbage; producer slim index bound by source sha256 with verified load/fallback; refresh_selection_odds parameterised in repo (--run-dir/--date, atomic write, gone market = odds_check_gate/no_value). No live threshold relaxed: EV/data/confidence/story floors unchanged, shadow never ships.
- Research: selective prediction/abstention risk-coverage operating point on held-out data (Geifman & El-Yaniv NeurIPS 2017; El-Yaniv & Wiener JMLR 2010); conformal abstention calibration set; audit betting study CLV arbitrates thresholds.
- Verifier: `files/tests/test_f340_gate_audit_follow.py`, `files/tests/test_f340_stream_refresh.py`.

### F-341 — Slim index wired into daily producer/checklist path
- Date: 2026-12-12
- Severity: MEDIUM
- Source: `files/fixture_stream.py`, `files/acquire.py`, `files/run_checklist.py`, `files/validate_board.py`, `crons/daily/daily-oracle-pipeline__daily@01:00:00.md`.
- Claim: F-340 shipped write_slim_index/load_slim_index but nothing in the daily path produced or consumed the index, so checklist + validator still stream-parsed ~774MB events.json (41-68s against the 120s checklist validator timeout) on every run and re-run.
- Evidence: F-340 handoff remaining item (producer/checklist wiring not in cron path); grep at F-341 start showed slim_index referenced only in fixture_stream.py and its tests.
- Status: fixed
- Fix: acquire.py writes events.json.slim.json best-effort after the sidecar snapshot of the final events.json (failure printed, never raised); fixture_stream.load_gate_events_cached prefers the sha256-verified index and falls back to streaming on any miss; run_checklist.py consumes with refresh_index=True so a miss rebinds the index for the validator subprocess and re-runs; validate_board.py consumes, fail-closed on supplied-but-unreadable events unchanged; standalone producer CLI `fixture_stream.py slim-index|check <events.json>` (exit 2 not-written, log and continue); pipeline cron paragraph added. Fallback-safe: missing/corrupt/stale index stream-parses exactly as before, absence is never a gate failure, no threshold changed.
- Verifier: `files/tests/test_f341_slim_index_wire.py`.

### F-342 — Corners slip emptied by exact-duplicate dedup despite 4 corners selections
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/slip_builder.py` (apply_exact_duplicate_dedup).
- Claim: 12 Dec fresh board had 4 selections, all corners; corners_10 held the same 4-leg set as top_5, so Opp-1/D-21 dedup emptied it and delivery reported "Corners 10: no code (no eligible legs)" — false, 4 eligible corners legs existed.
- Evidence: `~/workspace/daily-runs/2026-12-12/slips.json` corners_10 empty_reason "identical leg set to top_5", note "4 final selection(s)"; verdicts.json 4 SELECTION all market_family corners.
- Status: fixed
- Fix: family products (match_result_10, halves_10, corners_10, xg_10) identical to an earlier generic slip keep their legs and book under their own category with the identity recorded in notes; they do not register in the dedup seen-set, so generic-vs-generic dedup (D-21) is unchanged.
- Verifier: `files/tests/test_f10_opp1_dedup.py::TestDedupUnit.test_family_product_identical_to_generic_keeps_legs`.

### F-343 — Board-gate fall-through swap kept dead pick's coherence basis; rescues all died, corners-only board
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/board_gate.py` (_swap_to, _cand_fields).
- Claim: 12 Dec fresh board 4 selections all Home/Away Corners Over 3.5, no other markets; 114 fall-through rescues all NO_BET, 37 on data>=40 fixtures, 31 coherence-gated on stale ev_value/c_hat from the gated pick (e.g. Fulham rescue Handicap Home (0) conf 44 judged on stale EV -49.5/c_hat 22.3). Corners survived because their original picks needed no rescue. Corners slip separately emptied by dedup (F-342).
- Evidence: `~/workspace/daily-runs/2026-12-12/verdicts.json` board_gate_fallthrough 114/114 NO_BET; slips.json corners_10 identical-to-top_5.
- Status: fixed
- Fix: _swap_to moves whole probability basis (raw_prob derived candidate implied+raw_edge, stale both-halves/p_win/p_draw/ranking fields cleared, p_push from candidate, coherence_gate.normalise recomputes c_hat/value/raw/EV); odds_check never inherited across markets (candidate check pass-through with age recomputed, else cleared + needs_odds_refresh, fail-closed until post-gate refresh); story alignment flags updated on swap. No threshold weakened.
- Verifier: `files/tests/test_f343_swap_basis.py`.

### F-344 — Fresh-board audit: venue splits, odds candidates, corners rationale, empty reason, xG fallback
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/enrich_v2.py`, `files/early_enrich_v2.py`, `files/story_selector.py`, `files/refresh_selection_odds.py`, `files/goat_merge.py`, `files/create_whatsapp_jobs.py`, `files/fotmob_xg_refresh.py`.
- Claim: venue_n 0 on 583/633 story fixtures although gismo season-table home/away splits existed; stale-odds refresh covered selections only with fixed pace; corners rationale cited shots-on-target instead of corners lastx/mu; WhatsApp replaced empty_reason with generic unbooked text; FootyStats xG prep refused on credits and blocked fresh FotMob xG.
- Evidence: `files/enrich_v2.py` venue splits; 12 Dec story_verdicts thin_reasons venue_n 0 <5 count 583; verdicts rationale Away SoT on corners picks; xg_prep status refused, chunk cost 297/143 credits vs balance 22; fotmob heartbeat failed on prep status.
- Status: fixed
- Fix: enrichment emits played/goals venue splits; adapter never strips nested enrichment/goal-timing/non-goal rates; effective sample = max(venue, gismo splits, goal-timing matches, season sample) and season attacking/defensive rates precede league mean; replay 12 Dec thin 583/633 -> 75/632, not-thin 557, story markets AH173 Excluded133 DC100 Handicap55 TeamOver41 halves52 1X2/DNB23 totals6 (unique per fixture, no quota); refresh prioritises selections then stale candidates by edge/confidence/kickoff with adaptive pace/backoff; corners rationale strips SoT and cites corners_lastxextended for/against plus reconciled mu; WhatsApp renders empty_reason verbatim; FotMob bootstraps partial FotMob-only xG when prep refused.
- Verifier: `files/tests/test_f344_fresh_board_audit.py`.

### F-345 — Post-gate odds refresh had no consumer; data-honesty rubric omitted core enrichment
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/board_gate.py`, `files/refresh_selection_odds.py`, `files/data_honesty.py`.
- Claim: fall-through swaps set needs_odds_refresh but the gate immediately no-bet odds-only picks, so no consumer could ever refresh them; candidate refresh shared selection pace and mark_gone-d non-selections; data_honesty published min(legacy verdict rubric, story rubric) although legacy credits only xG/Elo/weather/sample/previews and omits last5/venue/H2H/season stats/verified corners.
- Evidence: `files/board_gate.py` regen2 board_gate data_honesty_blocked 277; of those, story_data_100 >=40 and story_thin=False on 235, story components last5 20 + stats 10 on all 277, venue 15 on 239, H2H 10 on 210, corners 10 on 141; verdict scores only 0/10/25/35.
- Status: fixed
- Fix: odds-only violation defers as provisional SELECTION with needs_odds_refresh (remaining_violations still blocks slips/booking); refresh consumer queues needs first, then selections, then opt-in candidates at candidate pace >=1.0s with adaptive 19411 backoff, candidate-gone counted never mark_gone, success clears flag and recomputes de-vigged implied + coherence value/EV, --regate finalises pending as truthful NO_BET, exit 3 while pending; story core-enrichment rubric is authoritative published score when present, legacy preserved, story-thin still gates. Replay restored gated picks: data_honesty_blocked 277 -> 44, selections 155 (149 provisional pending refresh; restored implied/EV approximate, so replay is directional not a board).
- Verifier: `files/tests/test_f345_post_gate_odds.py`.

### F-346 — Stale-odds gate removed (Peter); batch listing refresh capacity
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/data_honesty.py`, `files/board_gate.py`, `files/refresh_selection_odds.py`.
- Claim: 12 Dec board 385/451 no-bets odds_check_gate; per-event refresh (451 fetches, 19411 backoff 60/120s serial) could never clear the queue inside the regen window.
- Evidence: verdicts.json odds_check_gate 385, odds_age 12h x338 / 3h x104; pcUpcomingEvents verified live 12 Dec: 6 market ids x 100 events/page with markets+specifiers 1.74MB/4.0s, 23 ids x100 HTTP 504 (chunking required), listing pace 2.0s clean, 19411 page retry 3/6/9s (book_slips_api).
- Status: fixed
- Fix: Peter removed the stale-odds gate — analysis uses acquired day odds at any age (age still recorded truthfully), booking live-verifies gone/30-min buffer only; honesty_violations no longer emits odds_check_missing_or_stale, board-gate deferral/bucket removed, swap no longer sets needs_odds_refresh. Refresh capacity: chunked pcUpcomingEvents batch sweep (6 ids x 100/page) before per-event fallback, kickoff-first priority, gated bookAs recovered from gated_original_pick, inventory cache reused to 6900s with truthful mtime checked_at, fresh selections not re-fetched, event 19411 backoff 10/40s.
- Verifier: `files/tests/test_f346_odds_capacity.py`, `files/tests/test_f345_post_gate_odds.py`.

### F-347 — Rescue single-shot, runner-up unknown, story family stripped; coherence/story/data audit
- Date: 2026-12-12
- Severity: HIGH
- Source: `files/board_gate.py`, `files/data_honesty.py`, `files/goat_merge.py`; audit `~/workspace/scratch/gate-audit-f347-2026-12-12/AUDIT.md`.
- Claim: remaining board 352 fixtures, 18 selections, no-bets coherence/no_value 209 (207 coherence-gate), story_value_conflict 73, no_data 52. Bulk is honest gate (negative EV on calibrated basis 201/209; story conflict positive-EV max-edge picks against story 68/73; data thin cup/lower samples, attack/defence league-mean, score 30-39). Defects stacked on top: (1) rescue tried ONE ranked aligned candidate, 85 fixtures died when it failed and the next was never tried; (2) fall-through alignment knew only the single story pick, never the story runner-up (passing runner-market candidate on 36 blocked fixtures); (3) data_honesty.reconcile stripped story_pick family/story/line before the gate, making _aligned's family branch dead code; (4) candidate pool ranked on confidence EV while coherence re-judges raw_prob, wasting rescues on negative-EV-gate-basis candidates.
- Evidence: verdicts.json buckets no_value 209/story 73/no_data 52; coherence sub-reasons negative_ev 201, story_against 94, negative_value 55; board_gate_fallthrough attempted on 85 no-bets; fallthrough_rejections passing EV>0 candidate on 59 no_value + 54 story fixtures (mostly not_story_aligned/same_as_shipped); story_verdicts runner_up EV>0 on 152/209 + 66/73; data components last5 20 + stats 10 on all 52, venue 0 on most, thin reasons attack/defence missing + sample <5.
- Status: fixed
- Fix: rescue iterates ranked aligned pool with snapshot/restore until a candidate passes the full gate (gated pick restored truthfully if none); alignment targets story pick + story runner-up (propagated in goat_merge.propagate_story_data, preserved in data_honesty.reconcile with family/story/line); pool rejects negative-EV-on-gate-basis candidates with recorded reason. No threshold weakened. Replay reconstructed pre-gate board: selections 28 -> 33, no_value 203 -> 199, story 69 -> 68, no_data 52 unchanged (honest thin). Cron bodies: stale fresh-odds sentence removed (F-346), OOM guard paragraph added (stream/slim-index, never whole-load events/enrichment, serial suite).
- Verifier: `files/tests/test_f347_rescue_iteration.py` (5 tests); neighbours 66 tests, same 2 pre-existing failures as live code.

### F-348 — Every fixture carries a market; gates are labels, slip eligibility separate (Peter)
- Date: 2026-12-12
- Severity: HIGH
- Source: Peter directive 12 Dec ~15:02 WAT; `files/board_gate.py`, `files/story_gate.py`, `files/slip_eligibility.py`, `files/slip_builder.py`.
- Claim: 18 selections from 352 remaining fixtures unacceptable; every analysed fixture with markets/data must carry its best story-aligned market. Gates become labels/ranking, not No bet, except no markets/no data/kicked/SRL. Slip eligibility separate value/confidence.
- Evidence: `files/board_gate.py` replay reconstructed 12 Dec board: selections 352/352, slip-eligible 29, gate-labelled 310, families spread excluded-goals 78/halves 69/AH 32/goal-bounds 29/totals 29/team-totals 28/result-totals 24/DC 18+.
- Status: fixed
- Fix: board_gate assigns best story-aligned market (rescue pool first, then best aligned candidate any value/confidence, upstream No bet assigned too), records gate_labels + ranking_penalty_pts, slip_eligible only when no labels and conf>=40/value>0/EV>=0/raw 0-25. Validator R27/R29 fail only slip-eligible violations or unlabelled/untruthful; slip_builder + slip_eligibility exclude gate-labelled board-only legs. No-data/SRL/kicked/no-markets remain No bet.
- Verifier: `files/tests/test_f348_every_fixture.py` (6 tests); neighbours updated to new rule, 2 pre-existing bucket failures unchanged.

### F-349 — Full directive consolidation (Peter option A)
- Date: 2026-12-12
- Severity: HIGH
- Source: Peter approval 15:16 WAT; DIRECTIVE_REGISTER.md.
- Claim: directives contradicted across layers; validator/selfcheck/checklist/scoring/cron/tests enforced old honest-No-bet rule against F-348 every-fixture code.
- Evidence: `files/DIRECTIVE_REGISTER.md`; stopped regen validator 327 FAIL; after consolidation validator PASS 0 FAIL/11 WARN on 326 selections (19 slip-eligible, 307 labelled), self-check PASS_WITH_SWAPS, codes reload-verified, Telegram 76-84, WhatsApp jobs 15:45-15:47.
- Status: fixed
- Fix: one directive register; labelled board-only WARN not FAIL in validator/story/selfcheck; R30 eligibility coherence; story_unaligned/evidence labels in board_gate; combined_score recompute single-home weights; remaining_violations excludes labelled; checklist/scoring labelled_separate denominator; slip Tier1 excludes labelled; cron bodies updated to every-fixture rule.
- Verifier: tests/test_f348_every_fixture.py, tests/test_f348_validator_selfcheck.py.


### F-350 — C-plus: every fixture analysed, story assigns, negative EV never blocks
- Date: 2026-12-12
- Severity: HIGH
- Source: Peter directive 12 Dec 16:18 WAT; `files/DIRECTIVE_REGISTER.md`, `files/slip_builder.py`, `files/board_gate.py`, `files/goat_scoring.py`.
- Claim: negative EV/value/confidence and gate labels prevented analysis, story assignment and slip fill; slips did not fill from all assigned selections.
- Evidence: `files/DIRECTIVE_REGISTER.md` consolidated directive; 12 Dec board 19 slip-eligible / 307 labelled board-only with 211 negative-EV labels.
- Status: fixed
- Fix: Peter approved C-plus 16:18 WAT with refinement: every fixture analysed,
story selector assigns the market, negative EV must not prevent analysis,
assignment, or making the slips. Removed: max-EDGE assignment / 5-point
near-tie bar / Phase-3 edge gate / story-candidate eligibility veto in
goat_scoring.decide_pick (story pick, then aligned fall-through, then
aligned candidates; Under pivots; unpriced story assigns best available
labelled unaligned); D-42 exclusion; board-gate fall-through rewriting
story assignments and short-odds swap; gate-labels-to-board-only fencing
(slip_eligible always true for SELECTION, ranking_edge =
combined_score_labelled); slip eligibility quality fences (EV/value/
confidence/thin/story/evidence/raw/M1/NOT_SUPPORTED/missing verifier/
value floor) in slip_builder + slip_eligibility; family best-line
edge/confidence fences; halves-guard replacement pool fences and
leg-dropping; validator R29/R30/R21 severity aligned (labels WARN,
untruthful FAIL, No bet only kicked/no-markets/no-data/SRL); checklist
an-rule21/slip-build aligned; scoring headline = slip legs as shipped
with clean/labelled split, board-only labelled separate. Kept: halves
35% guard, haircuts, raw-edge demotion, combined cap, leg caps, dedup
(+Defensible keep-legs), senior routing, family/Tier-1 definitions,
band ceilings, kickoff/gone-market booking integrity.


### F-351 — C-plus audit recommendations implemented
- Date: 2026-12-12
- Severity: HIGH
- Source: independent audit `~/workspace/scratch/board-audit-cplus-2026-12-12/REPORT.md`; Peter approved all recommendations 18:58 WAT.
- Claim: whole-line AH EV double-counted push (80/95 against-odds, not 67); booking evaporation no refill; upstream Phase-3 gate/cron flags contradicted F-350; push confidence overstated; two aligned definitions; halves probabilities implausible; rationale stale; xG prep refused; ledger/checklist close-out stale; sync debt; CI red 11 annotations.
- Evidence: `files/slip_builder.py`, `files/book_slips_api.py`; PR #213 merged dae7f26, live synced 12 Dec evening; evening board 18/18 selections, codes reload-verified.
- Status: fixed
- Fix: unconditional EV P(win)*odds+P(push)-1 + win/push/lose headline; booking backfill penalty-ranked + drop_summary + achieved-odds headings; upstream gate + cron flags removed, repo crons synced; single aligned definition; halves shrink keep 35% excess; rationale regenerated leg-level; xG chunk shrink on credit refusal + coverage gate; checklist C-plus rank keys/board-scoped/close-out; WhatsApp ledger self-record; live-only files synced, identifiers scrubbed; CI sweep stale tests to C-plus contract (base 144 CI-sim failures).


### F-352 — Goals-rich league prioritisation Option A, shadow-first
- Date: 2026-12-12
- Severity: MEDIUM
- Source: Peter approved Option A 12 Dec 21:55 WAT; plan `~/workspace/scratch/goals-rich-leagues-plan-2026-12-12/PLAN.md`.
- Claim: goals-rich leagues were researched/planned only; no registry, enrichment priority or slip ranking bonus existed.
- Evidence: `files/league_goals_registry.json` + `files/goals_rich.py`; verified tiers in plan (Tier A OBOS-ligaen..Danish Superliga; Tier B 2. Bundesliga/A-League/Premier League; Austria watch 2.70; PL2 non-senior); backtest `~/workspace/scratch/goals-rich-impl-2026-12-12/backtest/REPORT.md`; market-efficiency caveat (Over 2.5 -5.3% backing all) bars hard curation.
- Status: fixed
- Fix: league_goals_registry.json (13 canonical leagues, sourced seasons, version+hash) + goals_rich.py (ambiguous-name-safe resolve, dynamic tier thresholds/shrinkage, bonus, cap-relax, enrichment order, rationale) + refresh/validation script; slip_builder shadow/promoted paths for three_odds/top_5 inside penalty tier with notes + goals_rich leg audit; enrich_v2 Tier-A-first ordering; slips_config global.goals_rich shadow=true + kill switch. Promotion gated on backtest + 14 scored shadow days + Peter decision.

### F-353 (part) — Audit fixes 6-7 — formation path, player-market non-goal, listing snapshot (13 Dec 2026)
- Date: 2026-12-13
- Severity: MEDIUM
- Source: SportyBet + Sportradar data-completeness audit 13 Dec 2026, fixes 6-7.
- Claim: (6) story formation came only from `lineups`, which the adapter set None, so formation multipliers were inert while avg-squad formation (27% of teams) sat report-only; avg-squad `players[]` was dropped at distil; player markets (81/625 fixtures) had no explicit non-goal. (7) the fresh listing odds snapshot for the 9 requested ids was discarded; the Stage-1 empty-detail retry keyed on `marketCount_listing`, created only at combine, so it never fired.
- Evidence: `files/tests/test_audit_fix_6_7.py`; audit report; real-data smoke 13 Dec — listing vs detail on Arsenal-Bournemouth moved on 34/59 compared outcomes (detail prep-cache age), avg-squad sample carries formation + 11 players with positions.
- Status: fixed
- Fix: adapter + story_selector feed avg-squad formation as UNCONFIRMED lineups (half prior, present-only, per-side provenance; confirmed XI wins); formation_input carries `source`. `players[]` distilled to identity+position in enrich/early-enrich `distill_additions.avg_squad_players` + tactical val cell + report row stating player markets not priced; `market_register.NON_GOALS` records player_props/anytime_goalscorer as explicit non-goals (record_only, never priced without a player model). Sweep keeps `listing_markets` snapshot + timestamp in fixtures.json; acquire records `odds.listing_freshness` cross-check (recorded, never overwrites detail) and the retry reads the fixtures shape via `listing_snapshot.listing_market_count`.
- Verifier: `files/tests/test_audit_fix_6_7.py` (14 tests).


### F-353 (part) — Coverage honesty + known-not-called endpoint decisions (audit fixes 8-9)
- Date: 2026-12-13
- Severity: MEDIUM
- Source: SportyBet + Sportradar data-completeness audit 13 Dec 2026, recommended fixes 8-9.
- Claim: coverage gates/reports quoted present/file-count shares while most gismo families arrived as empty shells (averagesquad 911/1250 empty, funfacts 390/625, topgoals 262/334, topassists 303/334, injuries 273/334, season-goals 197/334); KE/GH/ZM sister odds, flexiblebet getOddsKey and the livescore statistics-tab API were known but not called with no decision on record.
- Evidence: audit report endpoint inventory + empty-shell counts (predicates in coverage_honesty reproduce them exactly from the 13 Dec raw cache); getOddsKey logged-out probe 13 Dec 2026 HTTP 200 bizCode 10000 returning the flexi-bet oddsKey ladder; build_consensus.py sister-country exclusion; enrich_v2.py parse_livescore_html docstring.
- Status: fixed
- Fix: files/coverage_honesty.py (per-family non-empty payload share, fixture/team/season units deduped) wired into acquire.py coverage.json payload_coverage + report.md, build_report.py board payload-coverage table, run_checklist.py acq-enrich (PASS requires payload_coverage, quotes worst usable shares; odds gate unchanged). ENDPOINT_DECISIONS register (sister odds reference-only, getOddsKey reference-only, livescore stats API unavailable; none a pick input or independent book) copied into coverage.json; MSport remains the wired independent cross-book reference. Record: docs/endpoint-decisions.md.
- Verifier: files/tests/test_audit_8_9_coverage_endpoints.py; files/tests/test_run_checklist.py acq-enrich payload tests.

### F-353 — SportyBet + Sportradar data audit, all 9 fixes
- Date: 2026-12-13
- Severity: HIGH
- Source: data-completeness audit 13 Dec 2026 `~/workspace/scratch/sporty-sportradar-data-audit-2026-12-13/REPORT.md`; Peter ordered all 9 fixes before today's board delivery.
- Claim: specifier dropped (widening destroyed 357 markets), 17,817 inactive outcomes stored as live, injuries/formation shape-dead, stored book fields unused, orphaned referee/topcards cache, listing snapshot discarded + dead retry, coverage file-counts overstated usable data, known endpoints undecided.
- Evidence: `files/market_flatten.py` + `files/book_signals.py` + `files/coverage_honesty.py`; audit endpoint inventory and 13 Dec counts.
- Status: fixed
- Fix: shared flattener keeps specifier/favourite/early-payout and excludes inactive outcomes (recorded in outcomes_inactive); merge key includes specifier; injuries adapter decision shape with top-scorer match; book probability/last-change signals consumed; listing identity + snapshot kept with freshness cross-check and live retry; referees/topcards wired or resolved per slice entry; avg-squad formation fed unconfirmed at half prior, player markets explicit non-goal; coverage payload-share honesty in coverage/report/checklist; endpoint decisions recorded in docs/endpoint-decisions.md.
- Verifier: files/tests/test_f353_audit_fixes.py, test_audit_4_5_stored_fields.py, test_audit_fix_6_7.py, test_audit_8_9_coverage_endpoints.py.

### F-354 — WhatsApp job files never registered; main-chat package never written (13 Dec 2026)
- Date: 2026-12-13
- Severity: HIGH
- Source: Peter 13 Dec 08:50 WAT "address these issues" (WhatsApp unproven, deliver stage failed).
- Claim: create_whatsapp_jobs.py wrote job .md files into crons/runonce/ and reported "verified — both WhatsApp jobs exist", but files there are read-only copies of saved definitions; writing one does not register it with the scheduler. The 06:10 board and 07:15 all-fixtures jobs were never in cron.list, had no runs, and never sent. Feeling Lucky sent only because that job was created via cron.add. Same delivery step also never wrote main_chat_board_delivery.txt (previously hand-written by an agent), so validate_delivery_plan failed the deliver stage at 05:40 WAT. Board body also duplicated every slip line ('? legs') because slips use snake_case categories + display_name while codes{} is keyed by display name.
- Evidence: cron.list/cron.runs empty for both ids 13 Dec ~08:51 WAT; WhatsApp chat history newest board-related message = Feeling Lucky 05:43 WAT, no board/all-fixtures; stage_results.json deliver=failed 05:40:52 WAT; ledger untouched 05:29 WAT until repair records.
- Status: fixed
- Note: live; repo PR pending connector fallback, SSH fetch blocked (13 Dec 2026 filing). The second 13 Dec filing under this id (gate FAILs root-caused) is kept below as F-354 (part), same convention as F-353 (part), so ids stay unique and ordered.
- Fix: slip_lines dedupes display-name codes keys; delivery step writes main_chat_board_delivery.txt and whatsapp_job_specs.json (registered:false) and prints NOT-registered warning requiring cron.add + cron.list confirmation; pipeline_health validate_delivery_plan names a gap when a WhatsApp job file is 30m past fire time with no ledger SENT. Repair sends 13 Dec registered via cron.add 08:54/08:56 WAT; Feeling Lucky + main codes/report ledger-recorded from proven evidence.
- Verifier: tests/test_create_whatsapp_jobs.py F354DeliveryRegistration; tests/test_f336_delivery_permanent.py F354PostFireWhatsAppGapTest.

### F-354 (part) — 13 Dec gate FAILs root-caused (checklist/booking accounting drift)
- Date: 2026-12-13
- Severity: HIGH
- Source: Peter order 13 Dec 08:50 WAT; main board shipped 18 PASS / 6 FAIL / 7 WARN, early board withheld, watcher validator 4 R22 FAILs, suite killed.
- Claim: (1) slip-build: checklist verified every category against C-plus haircut key while builder ranks 100/1000 by story_conviction, family slips by value_edge, and haircut base was combined_score_labelled not the builder edge; leg projection dropped ranking_edge. (2) book-live/book-verify/slip-merge: backfill pool re-tried original bind drops, recording each drop twice; never_rebook Overnight entry carried unmatched=[] while its 16 kickoff drops sat only in the global list. (3) st-story-rules: selector prices DRAW_OR_BTTS (canonical family) but neither selectable list named it. (4) R22: validator recomputed with its shell env weights; watcher ran without rollout flags. (5) acq-xg-fresh: disclosed refused xG + goals-only (designed degradation, non-blocking) reported FAIL.
- Evidence: `~/workspace/daily-runs/2026-12-13/checklist.json`, `booking_2026-12-13.json` (drop_summary 20 vs unmatched 4; NONSENIOR dup bind/backfill), watcher logs in goal hidden_files.
- Status: fixed
- Fix: builder `category_rank_key` single home + final leg sort + ranking_edge/family_haircut in leg projection; checklist verifies category key; refill excludes original drops; Overnight unmatched carries drops (faithful-drop shape, error stays loud); DRAW_OR_BTTS selectable in both lists; score_breakdown stamps weights, R22 uses stamped; xG disclosed failure WARN, wiring failure still FAIL. Gate not weakened: misordered slips, missing xG join, unaccounted drops still FAIL.
- Verifier: `files/tests/test_f354_gate_repair.py` (8 tests).
### F-355 — APWin season xG/xGA wired shadow-first (13 Dec 2026)
- Date: 2026-12-13
- Severity: MEDIUM
- Source: Peter 13 Dec 09:53 WAT "Wire APWin xG in free, shadow first"; probe `~/workspace/scratch/firecrawl-xg-probe-2026-12-13/REPORT.md` (23/30 valid, senior 84.6%, method undocumented, differs from Football Charts; Firecrawl subscription rejected — fetcher, not source).
- Claim: xG coverage 0% on 13 Dec board (FotMob 401, FBref dead, no gismo xG); APWin public team pages carry season xG/xGA for most senior teams free.
- Status: fixed
- Note: shadow only; promotion bar below.
- Evidence: probe `~/workspace/scratch/firecrawl-xg-probe-2026-12-13/REPORT.md` (23/30 valid, senior 84.6%); xG coverage 0% on 13 Dec board.
- Fix: `files/apwin_xg.py` + `apwin_xg_config.json` (shadow=true, kill switch) + `apwin_aliases.json` (probe-verified seed). Identity gate (alias + seniority match, exact slug only), freshness gate (current season, matches played, as-of), provenance source=APWin method-unknown, separate `apwin_xg`/`apwin_xga` fields in enrich_v2 — never blended into `xg`, never overwrites FotMob/Football Charts. 22:00 prep step writes `apwin_xg_shadow.json` sidecar with coverage (teams/fixtures, senior vs non-senior, misses by league) + would-be shadow lambdas; selections/probabilities/confidence unchanged. Cache 3-day TTL, bounded budget, failure = disclosed unavailable, never blocks board.
- Promotion: >=14 scored shadow days + agreement vs Football Charts/FotMob where both exist + hit/CLV bar + Peter decision. APWin ToS/counsel call required before subscriber-facing reliance.
- Verifier: `files/tests/test_apwin_xg_shadow.py` (11 tests).

### F-356 — Corners P0: venue+against verified rates, distance/low-line penalty, batch 2.5 parity, total-vs-team shadow (13 Dec 2026)
- Date: 2026-12-13
- Severity: HIGH
- Source: 13 Dec board audit (`~/workspace/scratch/board-audit-2026-12-13/REPORT.md`), Slice 4 P0 corners.
- Claim: corners template 13 final (Away O3.5 8, H/A O3.5 69%); live mu from unverified last-5 for-only rates with no venue/against split (max total 17.2, Away overrated); batches 1-5 priced no team 2.5 so story 2.5 converted to 3.5 while batch6 shipped exact 2.5; corner discount 0 under Phase 2 and distance guard exempt for corners, so low team lines won on raw probability; total-vs-team never compared on shadow NB EV (shadow total EV>0 0/348, team won story ranking 70/72).
- Evidence: `~/workspace/scratch/board-audit-2026-12-13/REPORT.md` corners template section; `files/corners_pricing.py`; code inspection 13 Dec (story last-5 path for-only, `_side_rates` averaging unusable/excluded rows and trusting inflated `matches_with_data`, season fallback inventing against=for, driver line sets 3.5/4.5 in batches 1-5).
- Status: fixed
- Note: NB flag stays OFF; proof bar unmet.
- Fix: verified rates only (usable, corners not excluded, finite for+against, per-game average <=15 quarantine, n = verified rows); venue rows partial-pooled nv/(nv+3) toward overall in `corners_pricing.team_expectations` and live `goat_scoring.non_goal_lambda`; season-only against = league prior flagged `rates_verified=False`, priced/recorded never selectable in NB path; story mu prefers verified lastx for/against over last-5 for-only and carries the +0.95 home-advantage split (total unchanged). Distance/low-line penalty 4pts/rung below distance line (cap 12) in NB pricing, shadow would_select, and every live batch driver; >1 rung below distance priced but not in_set, flag-independent. Batch parity: team Over 2.5 priced + in_set-eligible in batches 1-6. Shadow: per-fixture `corners_total_vs_team` record-only row (best total vs best team Over on NB EV, winner, margin, verified/venue provenance) + shadow log header winner/EV-positive counts. `proof_bar_passes` codifies promotion bar (>=7 held days, Brier<=implied, ROI>=0, fair CLV>=0, missing fails closed); `GOAT_BATCHC_CORNERS_NB` default OFF and shadow record-only even with flag on; corners haircut unchanged.
- Verifier: `files/tests/test_corners_slice4_p0.py` (16 tests); F-338 expectation updated for venue split (total unchanged).
### F-357 — Slice 3 P0: rationale data narrative restored, thin discount enforced (13 Dec 2026)
- Date: 2026-12-13
- Severity: HIGH
- Source: 13 Dec board audit (`~/workspace/scratch/board-audit-2026-12-13/REPORT.md`) P0 items 4-5.
- Claim: final rationale template mentioned form/xG/H2H/news/gaps on 0/625 (pre-assignment median 916 chars vs final 371); thin median confidence 60.1 because coherence normalise recomputed confidence as raw - band and refunded the NE28 -5 thin discount; xG 0/625, previews 0/625, news rows 23/625 with absence never printed; score divergence (501/625 >= 20 pts) labelled only; evidence-audit text could describe a stale pre-assignment market.
- Status: fixed
- Fix: `coherence_gate.normalise` subtracts the -5 thin discount (flag, story flag, or published score < 40) and stamps `thin_discount_pts`; `regenerate_rationale` restores market-independent fixture-data sentences from the pre-assignment text (pick/runner-up/stale-odds sentences dropped), always prints Data & gaps (published score, divergence with story vs legacy scores and not-averaged resolution, thin discount, xG/news/preview absence, sources), and labels a stale evidence audit instead of printing it as judging the assigned leg (`evidence_audit_stale`); `data_honesty.reconcile` records `data_score_divergence_resolution`.
- Evidence: `files/coherence_gate.py` normalise replay on the 13 Dec board (625): Fixture data 528/625, Form 402/625, xG absence 625/625, no-verified-news 602/625, previews 625/625, divergence 625/625, median rationale 371 -> 1164 chars, thin median confidence 60.1 -> 55.1 (55 thin legs discounted).
- Verifier: `files/tests/test_slice3_rationale_confidence.py` (11 tests, TDD red first).
### F-358 — Family calibration P1: Away team totals, Both Halves data, weak DC/DNB, Draw Or Over (13 Dec 2026)
- Date: 2026-12-13
- Severity: HIGH
- Source: 13 Dec 2026 board audit P1 (594 graded of 598 kicked off <=19:45 WAT, 335W-241L-18P, ROI -7.7%).
- Claim: team_totals 65-66 ROI -13.8% with Away skew 95/131 (Away Over 1.5 20/48 ROI -15.6%); both_halves 19-15 ROI -14.4% priced without a measured-halves-data requirement in ranking; double_chance 14-10 ROI -20.0% evidence WEAK 25/26 and draw_no_bet ROI -4.4% evidence WEAK 58/58 ranked on the F-333 haircuts alone (DC 0.5); Draw Or Over 2.5 19-8 ROI -11.5% at conf74.4 vs hit70.4 carried no haircut (result_and_totals 0).
- Evidence: board-audit summary/graded rows 13 Dec 2026; verdicts.json evidence_audit counts (DC WEAK 25/26, DNB WEAK 58/58); replay of new haircuts on the 625-verdict board demotes 253 legs, all in the audited families.
- Status: fixed
- Fix: new `files/family_calibration.py` owns haircuts: partial pooling gap*n/(n+100), 11 Dec prior folded with 13 Dec scored evidence (n-weighted), no-relax on one day (team_totals 5.1->5.3, double_chance 0.5->1.1, both_halves keeps 6.1, draw_no_bet keeps 1.4 as its push-adjusted confidence gap is not comparable). Surcharges, ranking-only: Away team total Over>=1.5 +1.6 / Over 0.5 +0.7; Both Halves measured-data requirement (both teams n>=5 counted halves; surcharge (10-min_n)*0.3 capped 3.0, missing data pays cap); weak-evidence DC +1.6 / DNB +0.8 inside the C-plus penalty tier; Draw Or Over +0.9 pooled plus overconfidence shrinkage (conf-70)*0.15 capped 1.5. `slip_builder.family_haircut_pts` delegates; `haircut_copy` stamps the component breakdown. Probability/confidence/EV/value edge untouched; labels still rank, never block.
- Verifier: `files/tests/test_f358_family_calibration.py` (18 tests); F-333/F-351/phase4/slip-structure suites green.
### F-359 — P0-4 shadow books: No-Under counterfactual + global-argmax, record-only (14 Dec 2026)
- Date: 2026-12-14
- Severity: MEDIUM
- Note: doctrine measurement; zero live change.
- Source: amended P0 approval 14 Dec 2026; FINAL-PLAN.md P0-4 + section 8 R12 (promotion bars corrected).
- Claim: story-first selection and the No-Under rule are live doctrine never priced against their counterfactuals; without paired shadow records any relaxation debate is argument, not evidence.
- Status: fixed
- Note: shadow, record-only; not wired into analysis drivers.
- Evidence: `files/shadow_books.py` + `files/tests/test_shadow_books.py` (11 tests); pre-registered bar hashed 2026-12-14 in code.
- Fix: new `files/shadow_books.py` records per fixture (a) best Under-direction candidate the pivot displaced and (b) unrestricted global argmax over all candidates, each paired with the live pick, deep-copied so board/inputs cannot be mutated (asserted in tests). Settlement at closing odds alongside live: hit, ROI at closing, CLV, paired Brier/log-loss vs devigged market and vs live, day-clustered bootstrap CI. Flag `GOAT_SHADOW_BOOKS` default ON (record-only), `0/off/false/no` kill switch records nothing and exits 0 so board delivery is never blocked. Pre-registered bar hashed/dated 2026-12-14 (sha256 cc29746824c964457e49517b1849fc17d26436eaef76c39226d37232b6030f37): >=28 scored days + >=3,000 paired rows + family share <=35%, primary paired Brier/log-loss CI upper bound < 0 vs market and vs live, CLV secondary, ROI never the gate; clearing the bar still requires explicit owner approval before any doctrine change.
- Verifier: `files/tests/test_shadow_books.py` (11 tests: synthetic pairing, settlement, no-live-mutation board-unchanged, kill switch, bar/hash).

### F-360 — P1-1/P1-2 shadow: NB corners per-league dispersion + Dixon-Coles scoreline space (14 Dec 2026)
- Date: 2026-12-14
- Severity: MEDIUM
- Note: model shadow; zero live change.
- Source: FINAL-PLAN.md P1-1 + P1-2 as amended by section 8 (R8/R1, R12 bars); issue #266.
- Claim: corners NB pricing carried one global variance ratio and Over lines only, so per-league dispersion and team/total/Under coherence were unmeasured; goal families were priced by separate paths, the F-351 class (push double-count, families disagreeing).
- Status: fixed
- Note: shadow, record-only; corners flag GOAT_BATCHC_CORNERS_NB stays OFF, no live pick change, never ship Under.
- Fix: `files/nb_corners_shadow.py` — per-league VR partial-pooled to prior 1.19 (K=30 pseudo-matches, clip [1,2]), home/away/total all offered lines from one NB space (common p, total exact under independence), Poisson comparator per row, paired Brier/log-loss evaluator, kill switch GOAT_NB_CORNERS_SHADOW. `files/dixon_coles_shadow.py` — one DC matrix (rho=-0.10 unfitted prior; per-league fit is follow-up) deriving 1X2/DC/DNB/AH incl quarter lines/totals/team totals/BTTS via (win,push,lose) settlement grids, kill switch GOAT_DIXON_COLES_SHADOW. Both decides=False/selectable=False, Under rows flagged never selectable, pre-registered R12 bars hashed/dated 2026-12-14 in code (>=28 days, >=3,000 paired rows, family share <=35%, day-clustered CI upper <0 vs Poisson/market resp. market/incumbent, CLV secondary, ROI never gate, human promotion). Not wired into analysis drivers: sidecar writers only, so board delivery cannot be blocked; wiring is a later slice once a caller supplies mus/lambdas per fixture.
- Evidence: `files/nb_corners_shadow.py` + `files/dixon_coles_shadow.py`; golden tests DC=sum of 1X2 parts, DNB push=draw prob, quarter=mean of adjacent, all triples sum 1; NB held-out sanity on synthetic overdispersed counts (real corners history DB empty, 0 bytes) NB beats Poisson Brier/log-loss with VR fitted on train half only.
- Verifier: `files/tests/test_p1_nb_corners_dixon_coles_shadow.py` (12 tests).

### F-361 — Stage/delivery bookkeeping false failure (14 Dec 2026)
- Date: 2026-12-14
- Severity: HIGH
- Source: Peter order 14 Dec 2026 07:48 WAT; 06:05 health check exit 2.
- Claim: 12 codes reload-verified, Telegram 97/98/99, WhatsApp board 06:10:56 / Feeling Lucky 06:12:25 / all-fixtures 07:14:24 WAT sent, yet book=failed/stopped_at=book, deliver unrecorded, WhatsApp+main NEVER_ATTEMPTED at 06:05. Root causes: (1) `engine_selfcheck.verify_booked_codes` treated explicit recorded no-code slips (xG 10 empty 0 legs, Overnight never-rebook/no standing code; codes map "" + booking entry with reason) as missing codes, so post-booking verify FAILED and the coordinator recorded book failed + outcome failure at 02:49 WAT and stopped before deliver/main recording although a finisher delivered. (2) `pipeline_health.evaluate_health` flagged WhatsApp at 06:05 although self-recording jobs were scheduled 06:10/06:12/07:15; validate_delivery_plan already treats scheduled jobs as coverage until fire+grace. (3) record_stage/record_outcome overwrote history, leaving no append-only reconciliation path. (4) record_main_chat_presentation had no CLI or named owner; the coordinator cannot record after its own final reply.
- Evidence: `~/workspace/daily-runs/2026-12-14/stage_results.json` (book failed 02:49 WAT, no deliver), `booking_finisher_2026-12-14.log` (12 reload-verified codes; post-booking verify FAIL xg_10/overnight no code), `telegram_send_finisher_2026-12-14.log` (97/98/99), delivery ledger WhatsApp SENT 05:10:56/05:12:25/06:14:24 UTC, health check rerun 07:49 WAT exit 2 main NEVER_ATTEMPTED only.
- Status: fixed
- Fix: verify_booked_codes accepts explicit "" + booking-record no-code (absent from either still FAILs); evaluate_health honours scheduled WhatsApp coverage until fire+30m (past grace no SENT still alerts); record-stage/record-outcome `--reconcile-evidence` appends correction records keeping the superseded record verbatim with reconciled-at WAT + evidence source, never backdated; `delivery_ledger.py record-main-presentation` one-command CLI + cron owner named (parent/close-out after presentation); cron text: a failed book record never cancels deliver/main recording when delivery actually happens. Guard not weakened: unrecorded missing codes, stale WhatsApp jobs and unrecorded main still alert.
- Verifier: `files/tests/test_f361_stage_delivery_bookkeeping.py` (8 tests); verify-codes on the real 14 Dec run folder PASS 14 slips/107 verdicts/0 problems.

### F-362 — book-verify accounting: backfill-candidate drops break the shortfall identity (14 Dec 2026)
- Date: 2026-12-14
- Severity: HIGH
- Source: revised board booked/delivered 14:04-14:09 WAT, 9 codes reload-verified; post-booking checklist 22 PASS / 1 FAIL / 8 WARN / 1 N/A / 0 PENDING, the FAIL book-verify.
- Claim: `unmatched` carries three kinds of drop — original slip legs dropped at bind, counted legs (original or successfully backfilled) dropped at mint, and backfill CANDIDATES tried and dropped before they could be added (stage=backfill, or stage=mint for a candidate that bound then failed the mint recheck). The checklist identity `requested + backfill_added - booked == len(unmatched)` only balances the first two kinds; candidates are in neither term. 14 Dec: 100 odds requested 14 + backfilled 5 - booked 15 = 4 against 5 unmatched (1 candidate, Van Spor FK v Esenler Erokspor, BOOK_AS_NOT_OFFERED); Defensible 10 requested 10 + backfilled 3 - booked 10 = 3 against 5 unmatched (2 candidates). The booker comment asserted the false identity. E3-ambiguous and reload-mismatch entries also omitted `backfill_added` entirely, and the NEVER_REBOOK carried entry reset `requested` to the booked count, orphaning any early unmatched drops.
- Evidence: `~/workspace/daily-runs/2026-12-14/booking_2026-12-14.json` (100 odds / Defensible 10 entries, stage split bind 4+backfill 1 / bind 3+backfill 2), `revised-1345/booking.log` (backfill +5 -> 15 legs, +3 -> 10 legs; 25 drop instances), `revised-1345/verify_codes.log` (9 codes reload-verified OK), pre-fix `checklist.json` 22/1/8/1/0.
- Status: fixed
- Fix: run copy live 14 Dec; permanent PR held at the tonight merge gate, not merged. `refill_slip` returns `candidates_dropped`; the booker records `backfill_candidates_dropped` on every slip entry shape (success, faithful drop, mint-buffer no-code, E3 ambiguous, reload mismatch, journal skip preserved verbatim, NEVER_REBOOK carried accounting preserved) and in codes.json. The checklist identity is `requested + backfill_added + backfill_candidates_dropped - booked == len(unmatched)`, cross-checks a recorded count against the candidate drops in `unmatched`, and derives the count from recorded stages on pre-F-362 booking files (stage=backfill always a candidate; stage=mint a candidate only when its event is in neither the slip legs nor backfill_added) — today's booking file reconciles truthfully with no history rewritten. Faithful-drop test uses the same identity.
- Verifier: `files/tests/test_run_checklist.py` TestBookVerify +6 (legacy candidate, recorded candidate, recorded-count mismatch FAILs, mint candidate, mint counted leg not double-counted, faithful drop with candidate); `files/tests/test_f351_slice_b.py` TestBackfillCandidateAccounting +2. Checklist rerun on the 14 Dec run folder after the run-copy fix: 23 PASS / 0 FAIL / 8 WARN / 1 N/A / 0 PENDING, only book-verify changed (FAIL -> PASS); booking/codes files untouched, board codes unaffected. Pre-existing on freeze 5656f47: 2 test_f354_gate_repair rank-key failures (separate held fix).

### F-363 — Snapshot incoherence, hcp dialect drops, no drop-rate gate (15 Dec 2026)
- Date: 2026-12-15
- Severity: HIGH
- Source: 15 Dec board audit Phase 0 items 4-5; withheld recurred 13:23 WAT.
- Claim: selection prices spliced inventory stamps (21:02Z) with refresh stamps (01:25Z), so slips priced off two snapshots; booking dropped 85 of 218 attempted leg instances (84 BOOK_AS_NOT_OFFERED) with no rate gate. Root bind cause: Handicap market 14 (3-way, hcp=0:1, Away (0:1)) and market 16 (Asian, hcp=-1, Away (+1.0)) share the name; verdicts carried market 16's priced product under id 14, exact-id binding dropped them, and no binder parsed the hcp=X:Y dialect.
- Evidence: `~/workspace/daily-runs/2026-12-15/booking_2026-12-15.json` drop_summary 85 instances / 84 BOOK_AS_NOT_OFFERED; verdict odds_check checked_at span 2026-12-14T21:02:28Z to 2026-12-15T01:25:35Z; Peterborough United v Notts County inventory market 14 hcp=0:1 Away (0:1) @1.64 beside market 16 hcp=-1 Away (+1.0) @1.32, verdict market_id 14 with the 16 product.
- Status: fixed
- Fix: hcp=X:Y folds to the home-signed line X-Y in all three binders and refresh pricing; bind prefers the exact priced product (name + specifier + outcome, unique) under a corrected market id, recorded as market_id_corrected_from, never the same-line different-settlement market; dialect binds recorded. Refresh stamps one snapshot_id per run (batch and per-event tiers share it, fresh selections carried in explicitly), refuses a priced board (exit 4; --invalidate-priced-board renames slips/checklist/report aside) and always refuses a booked board. validate_board R32 fails mixed or partial snapshot ids, pending needs_odds_refresh, or selection prices spanning over 60 minutes. Checklist book-live drop-rate gate: WARN over 10 percent of attempted leg instances, FAIL over 25 percent (under 10 attempted, WARN only).
- Verifier: `files/tests/test_slice4_snapshot_specifier_droprate.py` (12 tests, real 15 Dec Peterborough inventory and withheld timestamp replay).

### F-364: Drop gate hard-failed evidenced kickoff and market-gone drops, printed rate used wrong numerator (16 Dec 2026)
- Date: 2026-12-16
- Severity: MEDIUM
- Source: 16 Dec board review item 7 (specifier dialect normalisation and booking drop gate), Slice D audit of the F-363 fix.
- Evidence: `files/tests/test_slice4_snapshot_specifier_droprate.py` TestDropRateGate red before the fix, green after; 16 Dec board review item 7.
- Claim: F-363 landed hcp dialect normalisation in all three binders, refresh pricing and the verifier, plus WARN over 10 percent and FAIL over 25 percent. Two gaps remained against item 7. First, every bind and mint drop counted toward the hard FAIL, including kickoff and market-gone drops with evidence, which item 7 exempts from the hard fail. Second, the printed rate divided all unmatched instances (including backfill candidates never attempted as slip legs) by bind attempted, so the board could print a rate above the true bind drop rate. One bind-stage unmatched shape also dropped the evidence fields (analysed kickoff, not-offered recheck flag).
- Status: fixed
- Fix: run_checklist drop_evidence_exempt requires evidence on the record: kickoff_too_close with a recorded start time, already_started with a live status, or BOOK_AS_NOT_OFFERED only after the normalised re-check also missed, so a dialect miss cannot dress up as market-gone; kickoff_unknown is never exempt. Hard FAIL now applies to the non-exempt share over 25 percent; the total rate still WARNs over 10 percent and prints with the exempt and non-exempt split. Printed numerator is bind and mint drops only. The main booker bind-stage unmatched record now carries analysed_kickoff_wat and not_offered_rechecked like the original-drop shape.
- Review round (16 Dec 2026): exemption evidence must be real (parseable start time, recorded minutes inside the buffer, live status not a placeholder); a mint-dropped backfill candidate no longer counts in the bind numerator (F-362 split, unknown counted set fails closed); every unmatched shape in all three bookers stamps the audit fields (minutes_to_kickoff, kickoff_buffer_min, match_status, not_offered_first_reason, stage, analysed/live kickoff, not_offered_rechecked); the printed rate carries a scope stamp (counted bind/mint leg instances, backfill candidates excluded) and clamps the exempt count.
- Verifier: `files/tests/test_slice4_snapshot_specifier_droprate.py` TestDropRateGate (boundaries at exactly 10 and 25 percent, evidenced exemption, evidence required and real, printed numerator and scope stamp, mint-candidate exclusion, audit fields), red before each fix, green after; `test_run_checklist.py` plus booking suites OK.

### F-365: Telegram codes fingerprint hashed raw file, sender hashed disclosed sent text; health alert had no repair owner (16 Dec 2026)
- Date: 2026-12-16
- Severity: HIGH
- Source: Peter order 16 Dec 2026 08:21 WAT after the 06:05 WAT health alert was restated for over 2 hours with no fix owner.
- Claim: Telegram codes message_id 124 was SENT 04:42 WAT and the ledger hash e8f1d662b88e7198da3d3e0e3696150762e22dbbd128d028af4458c78d31bbed (2361 bytes) is exactly the cosmetic disclosure line plus blank line plus raw telegram_codes_message.txt (2255 bytes, sha256 8a0225cac296aa16596f368429bc8616182d02aa0e9730b8f1440d9a4f0cea7e). send_telegram.py prepends the disclosure via with_cosmetic_disclosure and hashes the exact sent text; pipeline_health.py _expected_fingerprints hashed the raw file only. checklist.json was refreshed 06:27 WAT with an empty cosmetic set, so recomputing the disclosure later cannot reproduce the sent text. Root cause: no send-time snapshot binding source to sent text. Second failure: the 06:05 health cron was alert-only, so nobody owned reconciliation. Document captions are not the same false-alert class: proof_for_file hashes file bytes as content_sha256 and the caption separately as caption_sha256, and health compares only the file hash for report and all-fixtures, which matched.
- Evidence: health check 16 Dec 2026 08:24 WAT exit 2, only gap codes FINGERPRINT_MISMATCH on channel 1115144531, all other families SENT; exact reconstruction hash equals ledger hash; `telegram_codes_message.txt` in the 16 Dec run folder.
- Status: fixed
- Fix: send_telegram.write_sent_snapshot writes telegram_codes_sent.txt plus telegram_sent_manifest.json after a proven SENT, binding source sha256 to sent sha256 and disclosure; pipeline_health trusts the sent sha only while the current source still hashes to the manifest source sha and the snapshot on disk hashes to the manifest sent sha, else it falls back to the raw sha so a regenerated board or tampered snapshot still alerts. Health cron now requires dispatching a repair agent for record, ledger and fingerprint reconciliation, never resend, never re-book; real missing or ambiguous delivery goes to Peter, never reconciled away.
- Verifier: files/tests/test_f365_telegram_sent_snapshot.py (5 tests, red first: 1 failure, 4 errors; green after), plus health, slice7, slice G and telegram suites.

### F-366: Checklist judged a flag-ON board under checker shell flags (16 Dec 2026)
- Date: 2026-12-16
- Severity: HIGH
- Source: Peter urgent 12:41 WAT; replacement board booked 12:40 WAT, 12 codes reload verified, final checklist 13 PASS / 4 FAIL / 5 WARN / 5 N/A / 6 PENDING, validator exit 1.
- Claim: Board built with rollout flags ON (Phase 4 ranking, Phase 7 LowVar weight 0.00). Checklist shell lacked the flags, so R22 recomputed 96 unstamped verdicts with LowVar 0.15 (Celta v Oviedo 48.31 vs 55.81, gap exactly lowvar 50 x 0.15), slip-build verified lottery_ticket against legacy combined_score penalty-labelled order, and slip-validate said do not book. Board was correct; checker read the shell, not the board. Fourth FAIL, rep-fixtures check 9, was separate: midday inputs arrived after the 11:48 WAT fixtures build, manifest recorded them null, hash check failed.
- Evidence: evidence/evidence_f366_checklist_board_flags_2026-12-16.md in the 16 Dec run folder. Bare-shell validator exit 1 with 96 R22 lines; with GOAT_PHASE7_OBJECTIVE=1 exit 0, zero R22. All 116 selection totals match ON weights, 96 carried no stamp.
- Status: fixed
- Fix: board_gate._label_selection and goat_merge._refresh_score_edge stamp the weights used into the breakdown (F-354 stamp completed); slip_builder.build_flags is stamped into slips.json by slips_document and the build_report envelope; run_checklist.apply_board_flags applies the stamp over shell env before the validator subprocess and rank checks. No stamp, no change, so flag-OFF rollback keeps shell behaviour. Gate not weakened: totals still recompute and fail on mismatch under stamped weights. Today board repaired metadata only: 96 breakdowns stamped after total proof, slips build_flags stamped, legs hash and codes and journal hashes unchanged, no re-booking. All-fixtures rebuilt with manifest after the stamp.
- Verifier: files/tests/test_checklist_board_flags_16dec.py (6 tests, red first, green after); affected 220 tests OK, test_run_checklist 96 OK; bare-shell validator exit 0; verify_fixtures checks 1-9 PASS; bare-shell checklist --final 21 PASS / 0 FAIL / 9 WARN / 2 N/A / 1 PENDING (rep-deliver), validator exit 0.

### F-367: Missing stats recorded unavailable with no targeted search attempted (17 Dec 2026)
- Date: 2026-12-17
- Severity: MEDIUM
- Source: Peter approved 17 Dec 2026 09:06 WAT "Proceed with all recommendations" after asking whether preview search covers missing stats.
- Evidence: `files/tests/test_missing_stat_search.py` red first (8 errors); 17 Dec verdicts xg_source none on 83/83.
- Claim: Preview search looked for match previews only. A stat the story needed (xG, corners, half goals, clean sheet, BTTS form, H2H) that enrichment missed was recorded "Not publicly available" with no search for that stat by name. On the 17 Dec board xg_source was none on 83/83 verdicts.
- Status: fixed
- Fix: preview_search.plan_missing_stat_searches (cap 2 per fixture, 40 per board, top-confidence/near-gate/thin-data first, deduped by team+stat) plus run_missing_stat_pass (free search first, keyed only behind credit pre-flight and circuit-break, two independent vetted sources required, attempt recorded, unavailable stays "Not publicly available"). Cron step 6 wires it before finalising verdicts and persists missing_stat_search_<date>.json. Checklist an-previews line reports attempted/found/unavailable.
- Verifier: files/tests/test_missing_stat_search.py (8 tests, red first: 8 errors; green after) plus test_preview_search_credit_guard.py; dry run on 17 Dec verdicts planned 40 searches (xg 24, h2h 9, half_goals 5, btts 2).

### F-368: Preview pass sent every fixture to keyed search (17 Dec 2026)
- Date: 2026-12-17
- Severity: MEDIUM
- Source: Peter approved 17 Dec 2026 11:56 WAT, gap fix 2 of 4 (preview credits).
- Evidence: `files/tests/test_preview_credits_top20.py` red first (2 failures, 10 errors); 107 fixtures at 2 credits each in the claim.
- Claim: preview_search.run_preview_pass had one injected search and sent every fixture to it when credits allowed, so a keyed Firecrawl caller burned 2 credits per fixture across the whole board (107 fixtures, 214 credits at limit 10). The missing-stat pass from PR #535 already ran free first; the preview pass did not, and its circuit-break covered 402 only, not 429 or auth refusals. No production code called run_preview_pass; the cron prose left provider choice to the run agent.
- Status: fixed
- Fix: Free search is the default for every fixture. Keyed search supplements only the top 20 fixtures ranked by combined score, then confidence, then input order, and only where free search found fewer than 10 vetted previews. Credit pre-flight is sized to the top-20 cap; unknown or zero credits means no keyed call and the free records stand. The first 402, 429 or auth error breaks the keyed circuit. A fixture nobody searched records previews_found None, preview_status not-attempted-credit and the note Not publicly available. Cron steps 5a and 6 wire the provider rule; the keyed supplement runs in step 6 once confidence ranking exists. Missing-stat caps (2 per fixture, 40 per board, two-source rule) are untouched; that pass now shares the same break helper.
- Verifier: files/tests/test_preview_credits_top20.py (9 tests, red first: 2 failures, 10 errors; green after) plus test_preview_search_credit_guard.py and the missing-stat suites.

### F-369: Preflight-only failure could not emit WITHHELD (17 Dec 2026)
- Date: 2026-12-17
- Severity: HIGH
- Source: 18 Dec 2026 early pass, 22:00 WAT. Preflight refuse failed checks (a), (b) and (h) on live/repo drift before acquisition, so no checklist.json existed in the run folder.
- Claim: emit_withheld.py required checklist.json and exited 1 with no event and no page, so a preflight-only gate failure could not follow the WITHHELD policy (never silent, page naming the failing checks).
- Evidence: early_preflight_2026-12-18.log in the 2026-12-18 run folder records PREFLIGHT FAIL with 3 checks; the early-pass worker recorded emit_withheld exit 1, no checklist.json.
- Status: fixed
- Fix: emit_withheld.py falls back to a preflight log in the run folder (early_preflight_<date>.log first) when checklist.json is absent, parses its FAIL checks with evidence, and emits the same event and code-free page naming them. A preflight PASS log exits 2, nothing withheld. No checklist and no log still exits 1. The gate itself is unchanged.
- Verifier: files/tests/test_emit_withheld.py TestEmitWithheldPreflightOnly (2 tests, red first: exit 1 where 0 and 2 were required; green after), full test_emit_withheld module 18 tests OK.

### F-370: Gate manifest missed board_gate and validator imports (17 Dec 2026)
- Date: 2026-12-17
- Severity: HIGH
- Source: 18 Dec 2026 early pass after preflight PASS. merge_early failed closed with board_gate unavailable (No module named market_register); validate_board then failed R28 corners_pricing unavailable and R32 xg_provenance missing.
- Claim: gate_modules_manifest.json did not name market_register.py, corners_pricing.py or xg_provenance.py, although board_gate.py and validate_board.py import them, so sync_run_folder produced a run folder the gates could not run in.
- Evidence: early_merge.log and early_validator.log first runs in the 2026-12-18 run folder; manifest held 91 names, none of the three.
- Status: fixed
- Fix: the three modules join import_closure in gate_modules_manifest.json with the reason recorded in import_closure_why. Sync then copies 94 modules and preflight check (k) proves them present at live hashes.
- Verifier: files/tests/test_slice_d_preflight.py ManifestImportClosureTest (1 test, red first, green after).

### F-371: Register parser swallowed colon headings, suite red since 17 Dec (18 Dec 2026)
- Date: 2026-12-18
- Severity: HIGH
- Source: Peter question 18 Dec 2026 07:28 WAT on suite still red.
- Claim: parse_register in files/acceptance.py only recognised em dash headings, so F-364 to F-370 colon headings merged into F-363 and overwrote its evidence, failing test_a3_ratification and test_item3_acceptance in both trees. The same drift class left live tree copies stale (local CI gate files, cron prose, golden corpus), failing 14 more tests in the live suite at 01:42 WAT, and acceptance failed on suite timeout plus an 8-file temp copy checklist.
- Evidence: `~/workspace/daily-runs/2026-12-18/suite_main_2026-12-18.log` Ran 6406 FAILED failures=14 errors=4; `~/workspace/daily-runs/2026-12-18/acceptance_2026-12-18.log` suite exit 124 and checklist-final FAIL; python3 parse_register probe 18 Dec 2026 gave 359 entries and the single F-363 anchor error.
- Status: fixed
- Fix: parser accepts colon and part headings and fails closed on any unparsed F- heading; missing Evidence lines added to F-364, F-367, F-368 and anchored on F-365; log and txt count as file anchors. Acceptance checklist step copies the whole run folder by reflink. Suite shards balance by test count. Live tree synced from merged main after merge.
- Verifier: files/tests/test_item3_acceptance.py and files/tests/test_a3_ratification.py register tests, plus full suite to completion in the live tree.
