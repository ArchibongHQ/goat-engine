# Deploy resource bounds proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written.

## Real gap found and fixed

The settled host is one Hetzner CPX22, 2 vCPU and 4 GB, shared by
every project with Coolify on the same box. The compose file
already ran read only, dropped all capabilities, set
no-new-privileges, rotated logs, drained on SIGTERM, and the app
bounds every vendor call. Nothing bounded what this one container
may take from the host.

There was no memory limit, so a leak could OOM Coolify or a
neighbour project instead of this container. There was no CPU
limit, so a busy loop could starve the whole box. There was no
process limit, so a fork leak had no ceiling. The tmpfs at /tmp
was bare, and a bare tmpfs defaults to half the host RAM, allows
execution and setuid, and counts toward memory.

## Fix

- Compose sets mem_limit 512m and memswap_limit 512m, so there
  is no swap past the memory bound. Localhost RSS sits near
  80 MB, so 512m leaves headroom for the board and chat while
  staying at an eighth of the host RAM.
- Compose sets cpus 1.0, half the host, and pids_limit 256.
  Node threads and the occasional helper process fit well inside
  that; a fork leak hits the cap instead of the host.
- The tmpfs is now /tmp:rw,noexec,nosuid,nodev,size=64m.
- The config validator refuses each regression by name: a
  missing bound, memory over 1g or under 256m, swap past the
  memory bound, CPU over 1.0 or at zero, a process cap over 512
  or under 32, and a tmpfs that is bare, oversized, executable,
  setuid or device carrying. The floors matter too. A bound set
  too small would boot-loop the app on buy day.
- deploy/DEPLOY.md states the bounds and adds the buy day check:
  docker inspect must show the limits on the running container.

## Proof

node --test app/public-app/test/deploy-resource-bounds.test.mjs

3 tests. The real files carry the bounds and pass validation.
Eleven memory, swap, CPU and process mutations each fail and
name the bound they broke. Five tmpfs mutations each fail and
name tmpfs. The tests failed before the fix and pass after.

Neighbouring deploy suites stay green: resource bounds, vendor
offline, graceful shutdown, staging contract, deploy proof,
restore fail-closed, vendor timeout and beta ops deploy proof,
40 tests. node deploy/validate-config.mjs passes on the real
files and now reports bounded resources in its ok line.

## Item mapping, all stay BUILT

Deploy, rollback and restart items under Q07, Q37, Q40, Q65 and
Q75: the container that Coolify stops, starts and rolls back now
has a bounded share of the shared host, proven as config shape.
No item moves. Each still needs the bought host and a running
container to prove the limits are applied, not just written.

## Exact blockers left, unchanged

Buy word for the domain and the Hetzner host. Docker image build
and a real container on the server, since this VM has no Docker,
so the bounds are proven as config shape only. On buy day, check
docker inspect for the memory, CPU and process limits, and watch
the first board and chat load against the 512m cap before calling
the size right. Public TLS, DNS, real phone proof, Paystack and
Telegram webhooks on the public URL. Vendor keys and reconnects
through Secure Vault for the production flip. Each blocker holds
its items in BUILT.
