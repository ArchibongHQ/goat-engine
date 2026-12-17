# Incident tabletop drill 1, 17 Dec 2026 WAT (Q62)

Paper drill, scenario clock. No live system was touched. Scenario:
forged payment webhook plus a leaked key found in a log, board time.

| Time WAT | Step | Decision |
|---|---|---|
| 06:10 | Alert: webhook bad-signature spike | SEV-2 opened, owner paged on paper route |
| 06:14 | Check entitlement grants | None from forged events, signature gate held |
| 06:18 | Leaked key spotted in log sample | Escalate SEV-1, breach clock starts 06:18 WAT |
| 06:22 | Kill switch decision | Payments stay up, key rotation starts, reason recorded |
| 06:30 | Status note drafted | Payments confirming slowly template, next update 07:00 WAT |
| 06:40 | Counsel call step | Confirm NDPC 72 hour clock trigger and format |
| 06:55 | Evidence preserved | Logs, payloads, audit entries frozen, nothing edited |
| 07:05 | Fix filed | Redaction gap issue, owner named, due date set |
| 07:15 | Drill ends | Gaps below, second drill still owed |

Gaps found: paging route is paper only, status page is a local
placeholder, counsel has not confirmed breach clock wording, key
rotation has no recorded last-rotated date. Drill 2 (webhook down
at board time) still owed before beta.
