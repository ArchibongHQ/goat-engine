# Privileged actions register (Q54)

Every privileged action needs three things: a written reason, an
audit entry, and a fresh step-up MFA check. Local code enforces
reason plus audit plus step-up window in app/admin-ui/server.mjs,
and admin MFA freshness from the identity provider claim in
app/auth/src/clerk-session.js. Live proof needs the identity
provider with admins enrolled.

| Action group | Min role | Step-up | Reason | Audit |
|---|---|---|---|---|
| Kill switches, feature flags | admin | yes | yes | yes |
| User tier, suspend, role, cohort, badge | admin | yes | yes | yes |
| Entitlement grant, extend, revoke | admin | yes | yes | yes |
| Payment reconcile, refund | admin | yes | yes | yes |
| Abuse rule edit, harm controls | admin | yes | yes | yes |
| Abuse rule apply | operator | suspend needs admin step-up | yes | yes |
| Announcements, costs feed | admin | yes | yes | yes |

Next proof: enrol one admin in the live identity provider, run one
action inside and one outside the step-up window, keep both audit
entries with WAT timestamps.
