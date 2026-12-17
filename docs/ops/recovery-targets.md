# Recovery targets (RPO and RTO)

Beta targets, written 17 Dec 2026 (WAT). These are targets, not
measurements. They tighten only after a real restore drill measures
actual times.

| Scope | RPO (max data loss) | Backup cadence | RTO (service back) |
|---|---|---|---|
| Money tables | 1 hour | hourly | 4 hours |
| Everything else | 24 hours | daily | 4 hours |

Rules:

- Backup cadence must never exceed its RPO. The check in
  `app/qqueue/infra-obs/src/ops.mjs` (`checkRecovery`) enforces this
  and fails while no restore drill is recorded.
- Restore drill quarterly, plus the game days in the alerting
  runbook. A drill counts only when a backup was restored and read
  back with counts matching.
- Each drill records: date (WAT), backup used, restore start and
  finish, measured RPO and RTO, counts checked, one fix.
- An untested backup is not a backup.

## Drill log

| Date (WAT) | Backup | Measured RPO | Measured RTO | Result | Fix |
|---|---|---|---|---|---|
| none yet | - | - | - | no drill recorded | run first drill before beta exit |
