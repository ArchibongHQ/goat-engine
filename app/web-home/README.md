# GOAT AI website (web-home)

`index.html` is the published GOAT AI website as one self-contained file.
Open it in any browser; it needs no server and no build step.

## How changes flow

Standard dev practice, owner instruction 16 Dec 2026:

1. Make the change locally first (this folder, or the site builder).
2. Confirm it locally: render check, `node app/web-home/test/design.test.mjs`,
   banned dash count zero.
3. Only then push: feature branch, atomic Conventional Commit, pull request,
   CI green, merge to `main`. Never commit directly to `main`.
4. The repo copy and the published site must match. If they differ, the
   repo is stale and that is a defect to fix, not a state to accept.

## Notes

- Brand Guide link lives in the footer only, exactly once. The test guards it.
- Proof row stays labelled design examples until real permissioned proof
  replaces it.
- GitHub holds code only. It is never the deployment target.
