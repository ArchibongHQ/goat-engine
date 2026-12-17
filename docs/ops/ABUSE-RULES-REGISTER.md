# Abuse and fraud rules register (Q61)

Source of truth in code: ABUSE_RULES in app/admin-ui/server.mjs.
Applying a rule needs the threshold met, a written reason and an
audit entry. Editing a rule needs admin plus step-up.

| Rule | Threshold | Action | Owner |
|---|---|---|---|
| Trial farming | 3 trials per device in 7 days | throttle | unassigned, assign before beta |
| JJC repeat | 2 JJC passes in 7 days | warn | unassigned, assign before beta |
| Card testing | 5 failed payments in 1 hour | suspend | unassigned, assign before beta |
| Scrapers | 100 board reads in 1 hour | throttle | unassigned, assign before beta |
| Hammering | 300 requests in 10 minutes | throttle | unassigned, assign before beta |

Thresholds are starting guesses. Tune only on real beta signals:
record date, signal count, old and new threshold, reason, owner.
