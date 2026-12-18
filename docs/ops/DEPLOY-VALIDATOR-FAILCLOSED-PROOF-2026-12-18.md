# Deploy validator fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written. This
slice touches only the validator, one new test file and this
record. It avoids the compose and Dockerfile lines held by the
blocked D6, D7 and D8 branches, which were not retried.

Mapping: DEPLOY65 deploy shape items, under BUILT until buy day.

## Gap found

`deploy/validate-config.mjs` is the pre-buy proof that the
container shape is safe. It checked that safe lines exist, not
that later lines leave them standing. Each of these passed with
ok true on the old code:

- `USER root` after `USER node`. Docker obeys the last USER, so
  the container would run as root.
- `HEALTHCHECK NONE` after the real healthcheck, and the space
  form `ENV NODE_ENV production`, which the equals-only check
  missed.
- `ADD https://...` in the image, which fetches a remote file or
  unpacks a tarball past the build-context exclusions.
- `env_file: .env` in compose, which would carry workstation
  secrets onto the host.
- A prebuilt `image:` line in place of the build block, which
  bypasses every Dockerfile check at once.
- Quoted `privileged: "true"`, long-syntax and quoted bind
  mounts of host paths, a disabled compose healthcheck,
  `restart: "no"`, a duplicate `read_only` key, and a list-form
  `GOAT_ENV=production` beside the staging map entry.
- Bad input shapes threw instead of failing closed. A numeric
  dockerignore raised a TypeError with no named problem.

## Fix

In `deploy/validate-config.mjs` only:

- The last USER line must be node. HEALTHCHECK NONE and ADD are
  refused. Production in either ENV spelling is refused.
- Compose must build from the repo root context with
  deploy/Dockerfile. A prebuilt image line and an env_file are
  refused.
- Privileged, bind mounts, a disabled healthcheck and the
  list-form GOAT_ENV are refused in their second spellings too.
  Restart must be unless-stopped. Critical keys may appear once.
- Non-string file text, a non-object input and a non-object
  rollback manifest return named problems. Nothing throws.

## Proof

One test file was written first and seen red on the old code:
`app/public-app/test/deploy-validator-failclosed.test.mjs`,
4 tests. The shipped config still passes, each mutation above is
refused, and bad shapes fail closed. Beside it, the deploy proof,
staging contract and deploy ops proof suites pass. Together:
22 tests, 22 pass, with `node --test --test-concurrency=2`.
`node deploy/validate-config.mjs` still reports the shipped
config ok.

## Still gated

Buy word for the domain and host, the Docker build on the server,
public TLS, DNS, the real phone check and public webhooks stay
buy-day steps. This proof only hardens the local gate that reads
the config before that day.
