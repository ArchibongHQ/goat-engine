# Deploy validator fail-closed proof, second pass (D19, 18 Dec 2026)

Gap: `deploy/validate-config.mjs` is the offline proof that the
container shape is safe before any host exists. The D9 pass closed
later lines and second spellings of settings it already checked.
It never looked at the base image, what the image copies in, or
several compose lines that hand the container the host. On main at
e07f263 each of these read as ok: a floating or foreign base
image, a second COPY bringing run data or a secret file into the
image, an entrypoint replacing the exec-form CMD, a secret baked
into ENV or ARG, compose `user: root`, host devices, host pid,
ipc or cgroup namespaces, seccomp or apparmor set to unconfined,
and a `.dockerignore` negation re-including an excluded secret.
Extra CLI arguments were also ignored.

Fix: the validator now requires one pinned node alpine FROM
(a digest pin is allowed), exactly one COPY of app to ./app, no
ENTRYPOINT, and no secret value in ENV or ARG. Compose user must
be node when set, devices and host namespaces refuse, and
unconfined seccomp, apparmor or label settings refuse. A
dockerignore negation may only re-include the example env file.
The CLI refuses extra arguments with a usage line and exit 2.
The shipped Dockerfile, compose file and dockerignore pass
unchanged. No buy, vendor, phone or deploy step is involved.
This is an offline gate only.

Proof: red first in
`app/public-app/test/deploy-validator2-failclosed.test.mjs`
(5 tests, 1 pass, 4 fail on the unmodified validator), then
green at 6 of 6 with the CLI case added. Neighbouring deploy
suites pass 45 of 45. Status is BUILT until merged and rerun on
main. Counts stay 34 DONE, 219 BUILT, 20 BLOCKED of 273.
