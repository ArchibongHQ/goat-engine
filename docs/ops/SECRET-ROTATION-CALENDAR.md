# Secret rotation calendar (Q53)

Names only. Values live in the host secret store per environment and
in Secure Vault. No value, hint or fragment belongs in this file.

| Secret name | Store | Rotate every | Owner | Last rotated | Next due | Canary |
|---|---|---|---|---|---|---|
| PAYSTACK_SECRET_KEY | host store, per env | 90 days and on suspicion | owner | not recorded | set at first live wiring | fake key planted, alert on use |
| CLERK_SECRET_KEY | host store, per env | 90 days and on suspicion | owner | not recorded | set at first live wiring | fake key planted, alert on use |
| CLERK_WEBHOOK_SECRET | host store, per env | 90 days and on suspicion | owner | not recorded | set at first live wiring | n/a |
| TELEGRAM_BOT_TOKEN | host store, per env | on suspicion | owner | not recorded | set at first live wiring | n/a |
| Bundle signing private key | offline encrypted copies, see SIGNING-KEY-CUSTODY.md | yearly and on suspicion | owner | not recorded | set at first publish | n/a |

Rules: agents hold no production secrets. Rotation is done by the
owner in the store, then the old value is revoked and the revocation
is recorded here with date and time in WAT. `rotationDue` in
app/beta-ops/src/ops-security.mjs fails closed on a bad date.
Canary check runs weekly: any use of a planted fake key is SEV-1.
