# Deploy supervisor fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Localhost hardening moves no count. Nothing was bought, deployed
public, reconnected or sent. No secret value was read or written.
This slice touches only the localhost supervisor script, one new
test file and this record. It avoids the compose, Dockerfile,
dockerignore and phone-ready lines held by the blocked D6, D7, D8
and D10 branches, which were not retried. The open A21 pull
request and the pending CP-27 and CP-29 approvals were left alone.

Mapping: DEPLOY65 deploy shape items, under BUILT until buy day.

## Gap found

`scripts/localhost-supervisor.sh` keeps the localhost app and the
admin UI alive. It trusted its caller shell:

- `HOST` came from the caller, so `HOST=0.0.0.0` bound the public
  app on every interface from a script whose name and job are
  localhost only. The new test saw the app log a public bind on
  the old code. The admin UI already pins loopback in its own
  server; the public app does not.
- Bad ports crash-looped. A non-numeric, privileged or out of
  range `PORT` or `ADMIN_PORT`, or both set to the same port,
  started the loops anyway and retried every 3 seconds for ever,
  filling the log and never serving.
- A production mode or the live-vendor flag in the caller shell
  passed straight through to the localhost app.
- A second supervisor, or any stranger already holding the app
  port, also crash-looped instead of refusing once with a clear
  line.

## Fix

In `scripts/localhost-supervisor.sh` only, before anything starts:

- `HOST` is pinned to `127.0.0.1`, whatever the caller set.
- `PORT` and `ADMIN_PORT` must be numbers from 1024 to 65535 and
  must differ, or the supervisor exits 2 naming the bad variable.
- `NODE_ENV`, `GOAT_ENV`, `APP_ENV` or `ENVIRONMENT` naming
  production or prod, in any case or padding, exits 2. So does
  `GOAT_ALLOW_LIVE_VENDORS` set to any on spelling; only the
  explicit off spellings pass.
- An app port that already answers a connection exits 2 saying
  the port is already listening, instead of looping against
  whoever holds it.

Restart behaviour is unchanged: the app restarts 3 seconds after
a crash, the admin holds with a clear log line when no password
hash is set, and an admin already up outside the supervisor is
still reported, not fought.

## Proof

New tests in
`app/public-app/test/deploy-supervisor-failclosed.test.mjs`,
written first and seen red 0 of 3 on the old script: the app
started on a taken port and bound `0.0.0.0` when the caller set
it. After the fix, 3 of 3 pass: eight bad env shapes and a shared
port refuse with exit 2 and the app never starts, a taken port
refuses, and a caller `HOST=0.0.0.0` still binds loopback only.

Localhost check at slice start: the live app on 8788 answered
HTTP 200 and the admin port 8789 stayed down, which is its safe
state without a password hash. The running supervisor still holds
pre-merge code until it is restarted from merged main; this slice
does not restart it and claims no live change.

## Honest limits

The taken-port check is a connect probe, so a port grabbed in the
gap between probe and bind still crash-loops as before. The
supervisor still inherits the rest of the caller environment,
including vendor keys a shell may hold; only the production mode
and live-vendor flag are refused here. Public deploy, TLS and a
real phone check stay owed until buy day.
