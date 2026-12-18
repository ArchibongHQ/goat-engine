# Security.txt deploy guard (B62, Q101), 18 December 2026

Checklist item Q101, security, stays BUILT. This slice adds the
guard that was missing. It does not buy a domain, invent a
mailbox, or publish anything.

## What changed

- `deploy/validate-config.mjs`, the existing deploy validator,
  now takes a target and the security.txt text. Public,
  production and staging targets are refused while security.txt
  carries the placeholder contact, an example.invalid address,
  another example domain, or no Contact mailto line at all. The
  refusal names the fix: a real monitored mailbox.
- Local beta keeps the placeholder. The CLI labels that result
  as local-beta only, not a public deploy.
- The CLI defaults to a public target, so a plain
  `node deploy/validate-config.mjs` run fails today, on purpose,
  until the real mailbox exists. An unknown target or flag is a
  usage error, never a quiet local pass.
- Callers that name no target keep the old shape only contract,
  so existing shape tests keep proving what they proved.

## Proof

- `app/public-app/test/deploy-security-txt-guard-b62.test.mjs`:
  public targets refuse the shipped placeholder, missing and
  example contacts fail, a real shaped mailbox passes, local
  beta keeps the placeholder, an unknown target fails closed,
  and the CLI defaults to public while local beta is labelled.
- The older validator CLI test now asserts the same split
  instead of a plain pass.
- One duplicate security.txt row sat in the OpenAPI route table
  on main and failed the drift check. The duplicate row is
  removed; the Q101 row stays, so the table names the route
  once.

## Still owed for DONE

Public deploy serving security.txt with a real monitored
mailbox on the bought domain. That needs the buy word, the
domain and the mailbox, so Q101 stays BUILT and the count does
not move from this slice.
