# Deploy setup-local fail-closed proof (D14, 18 Dec 2026)

Gap: `app/beta-ops/scripts/setup-local.mjs` is the one-command local
setup proof, and it booted the public app with the whole caller
shell spread into the child env on one fixed port. A production
mode, the live-vendor flag, vendor keys or real state paths in the
caller shell reached a no-spend setup boot. A stranger already
listening on the fixed port answered health while the setup child
died, and any ok-shaped reply counted as proof. The health fetch
had no timeout, and the stop was a kill nobody waited on.

Fix: a free port per run, a child env allowlisted to PATH plus
temp state paths, health accepted only as the local no-money shape
from a child still alive, a one second fetch timeout, and a
SIGTERM stop that must exit 0. No buy, vendor, phone or deploy
step is involved. This is offline setup hardening only.

Proof: red first in
`app/beta-ops/test/deploy-setup-local-failclosed.test.mjs`, where a
hostile caller shell failed the boot and a stranger on the old
fixed port was polled for health. Then green with both refused.
Status is BUILT until merged and rerun on main. Counts stay
34 DONE, 219 BUILT, 20 BLOCKED of 273.
