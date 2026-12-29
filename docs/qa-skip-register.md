# Skipped test register (QA-015)

Scanned on 23 December 2026, Nigerian time, at branch head 3bbe312f
plus the QA-015 change in this commit, scanned again on
24 December 2026, Nigerian time, and regenerated on
25 December 2026, Nigerian time, after the suite red fix lane
found eleven sites with no row: nine had moved lines and two
were new. The scan found 72 static skip
sites in Python test files under `files/tests` and JavaScript test
files under `app`. A static site is a place in code that can skip.
It is not the runtime skipped count: the nightly record quoted 36
skipped tests per flag mode on 23 December 2026, up from 15, and one
static site can skip many tests or none on a given run. Quote the
two numbers separately and name which one you mean.

Every row below needs a named owner, an expiry date, and the
condition that would unskip it. Those three facts are marked UNKNOWN
because no record named them and this register must not invent them.
Filling them in is a named open item for the test owners. Until then
the strict check fails on purpose:

```bash
python3 .qa/qa_proof.py skip-audit --root .          # completeness
python3 .qa/qa_proof.py skip-audit --root . --strict # owners too
```

A new skip site without a row here fails the completeness check. A
skip that means not measured must be reported as not measured in
every summary that quotes the run. Never delete, skip, or weaken a
test to get green; a genuine test change names its reason.

| Skip site | Reason found by scan | Owner | Expiry | Unskip condition |
|---|---|---|---|---|
| files/tests/test_a3_ratification.py:133 | missing register: {REGISTER} | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_a3_ratification.py:252 | missing fixture: {p} | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_a3_ratification.py:359 | missing fixture: {p} | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_a4_ah_parser_patch.py:56 | live refresh.py not present in this environment | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_a4_wiring_after_landing.py:44 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_d23_odds_target.py:382 | 10 Dec run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_d23_odds_target.py:441 | 10 Dec run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_d27_half_scoped_clean_sheet.py:355 | 2 Dec run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_d30_append_only_ledger.py:271 | live ledger not present at %s | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_d71_f233_specifier.py:58 | 10 Dec run folder absent: %s | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_d71_f233_specifier.py:61 | 10 Dec batch_5.json absent | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_e3_score_path.py:535 | closing_snapshot_driver.py not on path | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_empty_majority_core_gate_20261223.py:371 | historical slips file absent: | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_exposure_cap.py:300 | 1 Dec corrected board not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_exposure_cap.py:587 | C1 staged build not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_f250_or_under_ban.py:120 | VM-only: 9 Dec 2026 run folder absent | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_f250_or_under_ban.py:141 | VM-only: 9 Dec 2026 batch-4 candidates absent | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_f250_or_under_ban.py:174 | VM-only: 9 Dec 2026 batch-4 candidates absent | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_f250_or_under_ban.py:204 | VM-only: 10 Dec 2026 run folder absent | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_f6_independent_lambda.py:228 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_f8_shadow_trial.py:124 | VM-only fixture absent: 2-4 Dec run folders %s | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_fix2_f8.py:202 | 2 Dec early events not present (read-only fixture) | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_fix2_f8.py:204 | 2 Dec delivered early analysis not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_fix3_f1f2f3.py:341 | proof-rerun3 story output not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_goat_scoring_v4.py:438 | model_core not importable from this layout | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_goat_verifier.py:906 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_golden_master_e7.py:161 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_golden_master_e7.py:305 | GOAT_GOLDEN_E2E=0 (slow end-to-end test) | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_golden_master_e7.py:307 | golden events packet is an unmaterialised LFS pointer locally | UNKNOWN | UNKNOWN | The golden events packet is materialised from LFS, so the byte for byte check runs instead of skipping |
| files/tests/test_golden_master_e7.py:330 | GOAT_GOLDEN_E2E=0 (slow end-to-end test) | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_item3_acceptance.py:88 | missing fixture: {p} | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_item3_acceptance.py:185 | missing register: {REGISTER} | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_item4_v6.py:41 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_item5_scoring.py:424 | live BetExplorer page not saved in /tmp/item5probe | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_lane123_release_review_20261225.py:663 | home repository checkout absent | UNKNOWN | UNKNOWN | The home repository checkout is present, so the suite directory resolution check runs instead of skipping |
| files/tests/test_lane64_generation_servy_nested.py:253 | 24 December run folder is not present | UNKNOWN | UNKNOWN | The 24 December 2026 run folder is present, so the generation identity check runs on that board instead of skipping |
| files/tests/test_ne16_merge_margin.py:266 | real run files not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_ne18_checklist_regen.py:386 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_ne18_checklist_regen.py:399 | dry-run story_verdicts.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_ne18_checklist_regen.py:424 | dry-run story_verdicts.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_p8.py:1221 | 1 Dec run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase1_market_catalogue.py:178 | audit table only exists on the dev VM | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase2_d67_fixes.py:494 | 2 Dec early events not present (read-only fixture) | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase8_or_under_newpath.py:135 | recorded day fixture absent: %s | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase8_or_under_newpath.py:174 | 2026-12-09 run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase8_or_under_newpath.py:192 | 2026-12-09 run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase8_or_under_newpath.py:204 | 2026-12-09 run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase8_or_under_newpath.py:226 | 2026-12-10 run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_phase8_or_under_newpath.py:244 | 2026-12-09 run folder not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_qa_gates_slice_c.py:310 | repo-root writing scope; live files layout has no app tree | qa gates test owner | 2027-01-23 | The app tree is present in the repo layout, so the writing scope check runs instead of skipping |
| files/tests/test_qa_gates_slice_c.py:329 | repo-root writing scope; live files layout | qa gates test owner | 2027-01-23 | The writing scope plan document is present in the repo layout, so the check runs instead of skipping |
| files/tests/test_rank_key_fix.py:137 | evidence absent under {base} | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_rating_rules.py:190 | live files dir absent | rating rules test owner | 2027-01-23 | The live files folder is present, so the tripwire scan runs instead of skipping |
| files/tests/test_rating_rules.py:203 | live files dir absent | rating rules test owner | 2027-01-23 | The live files folder is present, so the display only scan runs instead of skipping |
| files/tests/test_story_selector.py:280 | live model_core.py not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:429 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:477 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:531 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:567 | 1 Dec events.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:571 | Holstein Kiel fixture not on the 1 Dec board | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:587 | 1 Dec events.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:591 | Holstein Kiel fixture not on the 1 Dec board | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:613 | 1 Dec events.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:617 | Holstein Kiel fixture not on the 1 Dec board | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:1177 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:1187 | No reason string found by scan; a person must read the site and name the reason | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:1309 | 1 Dec events.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_story_selector.py:1330 | 1 Dec events.json not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
| files/tests/test_suite_gate_red_log_20261224.py:160 | symbolic links are not available here | suite gate test owner | 2027-01-23 | Symbolic links are available here, so the link is created and the gate check runs instead of skipping |
| files/tests/test_suite_gate_red_log_20261224.py:255 | symbolic links are not available here | suite gate test owner | 2027-01-23 | Symbolic links are available here, so the link is created and the gate check runs instead of skipping |
| files/tests/test_suite_gate_red_log_20261224.py:269 | symbolic links are not available here | suite gate test owner | 2027-01-23 | Symbolic links are available here, so the link is created and the gate check runs instead of skipping |
| files/tests/test_validate_board.py:577 | 1 Dec corrected board not present | UNKNOWN | UNKNOWN | UNKNOWN: name the condition that unskips it |
