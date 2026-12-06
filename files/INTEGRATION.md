# Integration note — verifier agent (staged)

**Date:** 1 Dec 2026 · **Author:** verifier-agent builder (subagent) ·
**Status:** staged, NOT wired into any live cron, live file, or the plan doc.

## 1. What was built (all files in this staging dir)

| File | Role | Lines |
|---|---|---|
| `verifier_agent.py` | Agent operator: subprocess gate invocation (P1→P2→P3), verdict-hash verification, adjudication, swap approve/refuse, hash-bound sign-off, WITHHELD handling, fail-closed `main()` | ~700 |
| `verifier_fixloop.py` | WITHHELD fix-loop driver: diagnosis from the verdict file only, closed fix-command allowlist, bounded attempts (default 3, hard cap 5), deadline escalation | ~330 |
| `verifier_agent_audit.py` | Audit-log schema (`verifier_agent_log_<date>.json`) + replay procedure (`replay_agent_run`, CLI: `verifier_agent_audit.py replay <log> <run-dir>`) | ~230 |
| `run_verifier_agent.sh` | Cron wrapper: cron step → agent → verifier code; writes the withheld event itself if the agent dies with no verdict file | — |
| `fix_config.json` | Closed fix-command allowlist (staged example — see §4 blocker) | — |
| `INVOCATION.md` | Invocation-shape spec: exact command, flags/defaults, env, exit codes, failure-mode table, wrapper fail-closed rule | — |
| `research_note.md` | Live research (Google + arXiv, 1 Dec 2026) with sources, what changed, proposed findings entries F-VA-01/F-VA-02 | — |
| `tests/test_verifier_agent.py` | 11 tests (5 required boundary tests + pool-weight + fix-loop tests) against a stub gate | ~450 |

No live/shared file was edited. No cron was touched. The plan doc was not
edited.

## 2. Interfaces consumed (C1 staging, read as specified — verified present)

| Interface | Location | How the agent uses it |
|---|---|---|
| `goat_verifier.py` CLI | `builds/holistic/C1/goat_verifier.py` | Subprocess only: `--stage p1p2|p3 --date --run-dir --verdicts --slips --events --enrichment [--pool-weights] [--scope] [--blocking] [--verifier-params] [--timeout] [--fixed-timestamp]`; exit 0/1/2; writes `verifier_result_<date>.json` + `verifier_swaps_<date>.json` into the run/out dir |
| `verifier_result_<date>.json` | run dir | Verdict, `board_hash`, `params` (thresholds), `legs[]` (with `checks` D1–D11, `p_mm`, `ev_mm`, `web_fact_confirmed`), `summary.disagreement_share`, `hard_failures` |
| `verifier_swaps_<date>.json` | run dir | Difference-log records: `kind`, `trigger`, `original`/`swapped` (full), `delta` (`d_combined_score`, `d_p_mm` as fractions), `evidence.p_mm_*`, `pool_weight_status` |
| `verifier_params.json` | `builds/holistic/C1/verifier_params.json` | Read-only thresholds: `swap_min_score_gain` 2.0, `swap_min_pmm_gain` 0.04, `swap_min_pmm_odds` 1.25, `pool_weight.min_n` 300, `disagreement_share` 0.25, `timeout_seconds` 600 |
| `goat_verifier_poolweight.pool_weight_status` | `builds/holistic/C1/goat_verifier_poolweight.py` | Imported when the verifier dir provides it; returns `pass`/`blocked`/`unknown` per family (`p_mm` for S1). Absent → `unknown` |
| `goat_verifier_rederive.is_under_direction` / `infer_family` | `builds/holistic/C1/goat_verifier_rederive.py` | Imported when available for the Under-direction refusal check; conservative string fallback otherwise |
| `goat_verifier_withheld.write_withheld_event` | `builds/holistic/C1/goat_verifier_withheld.py` | Preferred writer for `withheld_<date>.json`; same-shape local fallback when unavailable |
| `validate_board.py` (P1, live) | pipeline files dir | Invoked only inside the gate (subprocess), never by the agent directly |

**Assumptions the agent makes about C1 (to confirm when C1 lands live):**
the verdict file's `legs[]` entries carry `checks` with `D5`/`D10`
`{status, detail}` and top-level `p_mm`/`ev_mm`/`web_fact_confirmed`
(as in `rederive_leg`'s documented return shape); swap-log `delta.d_p_mm`
is a fraction difference (0.04 = 4 pp), matching C1's `_diff` on
0–1 probabilities; the gate writes the swap log before the verdict file
(so a missing swap log on a PASS_WITH_SWAPS verdict is treated as a
refusal-safe empty list — the agent logs `approve_swap` for zero records
and signs off; see §4 open point).

## 3. Wiring the coordinator still has to do (exact diffs)

1. **Copy (not move) into the live pipeline files dir**
   (`~/workspace/goals/daily-oracle-report-pipeline/files/`):
   `verifier_agent.py`, `verifier_fixloop.py`,
   `verifier_agent_audit.py`, `run_verifier_agent.sh`, `fix_config.json`
   (after §4's placeholder is replaced). No existing live file is
   modified by the copy.
2. **Cron: replace the direct gate call with the wrapper.** In the
   04:15 daily cron, the step that currently runs (or would run)
   `goat_verifier.py --stage p1p2 ...` becomes:
   `run_verifier_agent.sh --date <date> --run-dir <run-dir>
   --verifier-dir <live files dir> --agent-dir <live files dir>`
   and the post-booking step becomes the same wrapper with
   `--stage p3`. Booking must additionally require
   `verifier_agent_signoff_<date>.json` whose `verdict_hash` equals the
   sha256 of the current `verifier_result_<date>.json` (one-line check;
   the replay procedure does exactly this).
3. **Fix config:** replace the `refetch_inputs` placeholder with the
   real re-acquire command (see §4).
4. **Checklist:** add the proposed `an-verifier-agent` item (F-VA-02):
   gate ran, verdict file produced, 100% of slip legs reviewed, swap
   log complete, agent sign-off present with a matching verdict hash,
   audit log present with every action recorded. Evidence: the sign-off
   file + the agent log.
5. **Watcher handoff (F-VA-01):** define who pages Peter and who
   re-triggers a fix when the agent escalates at 06:00 vs the live
   06:25/22:45 watchers.
6. **Regression suite:** add `tests/test_verifier_agent.py` to the
   pipeline suite run (`python3 tests/run_tests.py`); the 11 tests take
   ~60 s (dominated by the 10 s gate-timeout test + fix-loop backoffs).

## 4. Blockers / open points (for Peter / the coordinator)

- **B1 — fix-config placeholder (must be resolved before the first live
  run):** `fix_config.json`'s `refetch_inputs` command
  (`acquire.py ... --refetch-missing`) is a staged example; the flag is
  NOT verified against `acquire.py`'s real CLI. Until the coordinator
  confirms/replaces it, the safe live value is `"true"` (re-gate without
  an input repair). The loader's forbidden-fragment rejection was tested
  (`test_fix_config_cannot_touch_thresholds_or_verdicts`).
- **B2 — agent needs decision power? NO — none found.** The build was
  completable inside the boundary: every adjudication the task asks for
  (explain/label/escalate) is expressible without overturning a check,
  and every fix the loop needs is an input repair or a re-gate. No open
  question for Peter on decision power. (If a future run shows a class
  of WITHHELD that only a human judgement call can clear — e.g. a
  disputed D5 web fact — that is an escalation, already built, not a
  redesign.)
- **Proposed findings-register entries:** F-VA-01 (watcher handoff at
  the 06:00 deadline) and F-VA-02 (checklist home for adjudication
  output) — full text in `research_note.md` §4.
- **Known limitation, recorded honestly:** replay can diverge on live
  data alone (the gate re-reads the live SportyBet inventory at D7).
  The replay procedure reports this as `DIVERGED_LIVE`, never as a
  silent reproduction. A frozen-inventory snapshot mode in the gate
  would make replay byte-exact; that is a C1 change, not an agent one.

## 5. Verification performed

- **Unit/boundary suite:** `python3 -m unittest discover -s tests` —
  **11/11 pass** (~60 s). Covers: swap margin refusal, no-selection
  code path + byte-identical inputs + planted override ignored, replay
  reproduces the verdict hash, fix loop bounded (2 attempts, stays
  WITHHELD), gate crash/timeout → WITHHELD, pool-weight blocked S1
  refusal, pool-weight unknown proceeds flagged, fix loop clears a
  fixable WITHHELD, non-fixable WITHHELD escalates with zero fix
  attempts, fix-config forbidden-path rejection, Under-direction swap
  refusal.
- **Real-gate smoke (1 Dec 2026 ~20:20 WAT):** the agent drove the real
  staged C1 `goat_verifier.py` over the real 1 Dec board (180 verdicts)
  in a scratch run dir. The gate issued WITHHELD `SRL_IN_UNIVERSE`; the
  agent diagnosed it as non-fixable, escalated with zero fix attempts,
  wrote the withheld event, exited 1, and logged 5 actions
  (`run_gate`, `diagnose_withheld`, `escalate`). Board hash verified
  end-to-end (agent-computed `5dd3efb6…` recorded in the log). Scratch
  dir removed afterwards. (An earlier attempt failed on `/tmp` being a
  full 512M tmpfs — environment note, not a code issue; the smoke ran
  under the staging dir instead.)
- **Live regression suite not re-run:** this build touches no live file,
  so the 513-test suite was not re-run here; the coordinator re-runs it
  after the §3 copy (the agent adds no live-file changes to regress).
