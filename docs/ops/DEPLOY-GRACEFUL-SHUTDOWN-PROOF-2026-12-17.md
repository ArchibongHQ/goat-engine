# Deploy graceful shutdown proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written.

## Real gap found and fixed

The public app had no signal handler at all. In the image, node
runs as PID 1 through the exec-form CMD. PID 1 only receives
signals it has a handler for, so a Coolify redeploy or rollback
stop would send SIGTERM, get no answer, wait out the grace period
and hard-kill the container. A checkout or a payment webhook in
flight at that moment dies mid-write. The atomic state saves stop
a torn file, but the request itself is lost, and a webhook grant
can land while its answer never reaches the provider.

The compose file also set no stop_grace_period, so the default
10 seconds was the whole budget, and nothing refused a shell-form
CMD that would put a shell at PID 1 and swallow the signal. The
fresh-boot proof stopped its boots with a bare kill and a fixed
sleep, so none of this was ever exercised.

## Fix

- installGracefulShutdown in app/public-app/server.mjs handles
  SIGTERM and SIGINT. The first signal marks the server draining,
  closes the listener, sweeps idle keep-alive sockets and lets
  in-flight requests finish. Stragglers are force-closed at
  8 seconds. The process exits 0. A second signal exits at once.
- A request that starts during the drain gets 503 draining,
  health included, so the edge stops routing new work to a
  container that is going away. Work already in flight passed
  that check before the signal and completes.
- Compose sets stop_grace_period 15s. The config validator
  refuses a missing grace, a grace under 10s, and any CMD that is
  not the exec form.
- deploy/proof-local.mjs stops every boot with SIGTERM and
  asserts exit 0, instead of kill plus sleep. Waiting for the
  exit also removes the port-reuse race the sleep was covering.
- deploy/DEPLOY.md states the drain rule and adds the drain log
  check to the buy-day rollback drill.

## Proof

node --test app/public-app/test/deploy-graceful-shutdown.test.mjs

5 tests: a real child process holds a half-sent webhook body,
takes SIGTERM, refuses a new health connection, still answers the
held request and exits 0. An idle keep-alive socket does not hold
the exit open. The 8 second deadline force-closes and a second
signal exits at once, proven against a fake server with a short
deadline. A request starting during drain gets 503. Validator
mutations refuse missing grace, 2s grace and shell-form CMD. The
tests failed before the fix and pass after.

node deploy/proof-local.mjs and node deploy/validate-config.mjs
run green with the graceful stop steps included.

## Item mapping, all stay BUILT

Deploy, rollback and restart items under Q07, Q37, Q40, Q65 and
Q75: the stop half of a redeploy or rollback now drains offline
and the drill checks it. Paystack webhook items 17, 80, 102, 103,
111, 192: an in-flight webhook completes across a stop instead of
dying with its answer unsent. No item moves: each still needs the
bought host, a real container stop under Coolify, the public URL
and live webhook delivery to prove.

## Exact blockers left, unchanged

Buy word for the domain and the Hetzner host. Docker image build
and a real container stop on the server, since this VM has no
Docker, so PID 1 behaviour is proven by handler and child-process
tests, not by a running container. Public TLS, DNS, real phone
proof, Paystack and Telegram webhooks on the public URL. Vendor
keys and reconnects through Secure Vault for the production flip.
The admin UI on loopback has no drain handler; it is never in the
public compose file, so it stays out of this slice. Each blocker
holds its items in BUILT.
