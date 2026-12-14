# Immutable-release SHA gate, results ledger, drift completion

Decision record, 14 Dec 2026. Implements FINAL-PLAN P2-3 / P2-4 as
strengthened by §8 R24 (immutable-release SHA gate, audited-override
KPI, determinism probes). Record-only: nothing here publishes to
subscribers.

## Decision: warn-first

The SHA gate ships **warn-first**. Rationale: no immutable release has
been recorded yet, and live↔repo syncs land several times a day during
the audit-fix programme; a refuse-by-default gate armed before the
first release record exists would break the fresh-board re-run for a
bookkeeping omission, not for real drift. So:

- No recorded release (`release_sha.json`, `GOAT_RELEASE_SHA`,
  `GOAT_RELEASE_DIGEST` all absent): preflight check (h) is **SKIP**,
  never PASS — an unarmed gate must not read as a clean bill.
- Recorded release + drift, default mode: **WARN**, run continues,
  drift named (live manifest digest vs recorded digest, repo HEAD vs
  recorded SHA).
- `GOAT_SHA_GATE=refuse` (or `preflight.py --sha-gate refuse`): drift
  **FAILs** preflight and refuses the run. Arm this once release
  recording is part of the merge routine.
- `GOAT_SHA_GATE=off`: explicit SKIP, visible in the output.

## Recording a release

After a merge + live sync, from the live files dir:

```
python3 preflight.py --repo-dir <repo>/files --live-dir <live> --record-release-sha
```

Writes `release_sha.json` in the live dir: repo HEAD SHA, live
gate-module manifest digest, WAT timestamp. The digest covers the
`gate_modules_manifest.json` set (modules + import closure) in
canonical name order — the same set preflight (b) drift-checks file by
file and the run-folder sync copies.

## Audited override + KPI

Drift can be overridden only with a reason:

```
GOAT_SHA_GATE_OVERRIDE="<reason>" python3 preflight.py ...
# or: python3 preflight.py --override-reason "<reason>"
```

Each override appends one JSON line (time, reason, mode, drift,
recorded release, live digest, repo HEAD) to
`sha_gate_overrides.jsonl` in the run folder (else the live dir;
`GOAT_SHA_GATE_OVERRIDE_LOG` overrides the path) and the preflight
output prints the running count. That count is the **override KPI**:
reviewed at the Sunday review; a rising count means the gate is being
routed around and refuse mode / release-recording discipline is owed.
An empty reason is not an override.

## Determinism probe

Preflight check (i) recomputes the manifest digest for repo and live
twice and requires byte-identical results — no dict-order, mtime or
walk-order leakage into the release fingerprint.

## Results ledger (P2-3)

`files/daily_bundle_ledger.py`, wired live in `p0_live.bundle_commit`:

- `bundle_commitment` entries are written pre-kickoff on board build:
  bundle SHA-256, previous-entry hash, pick count, earliest kickoff,
  and `committed_before_kickoff` (true/false, or null when a timestamp
  cannot be parsed — unknown is never recorded as a pass).
- Identical same-date re-runs append nothing; a changed same-date
  bundle appends a new entry naming the commitment it `supersedes`.
- `results` entries chain settled results to the commitment they
  settle (`bundle_entry_hash`); results with no commitment are refused.
- Appending to a broken chain is refused, so tampering cannot be
  laundered into a valid-looking head.
- Reveal/verify CLI (read-only): `verify`, `reveal`, `reveal-results`,
  with optional Ed25519 public-key signature checking reusing the
  bundle-bridge signing scheme. Unsigned entries say algorithm "none".
- Known limit: tail truncation is not detectable from the file alone;
  anchoring the head hash externally is the future subscriber-publish
  step, deliberately not built here.

## Early-pass / drift completion (P2-4)

- Coverage-API checklist wiring: `run_checklist.py` an-checklist now
  calls `market_coverage.checklist_coverage_check` over the board
  funnel (offered→priced→candidate→selectable). Ledger contradictions
  FAIL; the PASS evidence quotes the funnel instead of claiming "every
  offered family priced". `market_coverage.py` joined
  `gate_modules_manifest.json` so it syncs to run folders and is
  drift-checked live↔repo by preflight (b).
- Early-pass flag consistency stays preflight check (c); live↔repo
  drift stays check (b) over the manifest set, now also summarised as
  the single release digest in check (h). `drift_report.py` remains
  the full-tree weekly report.
