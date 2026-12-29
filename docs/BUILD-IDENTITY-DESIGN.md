# Build identity design

Status: preparation branch, 29 December 2026. Not merged, not live.

## Problem

Health reported `local-unversioned` unless a caller injected
`GOAT_BUILD_ID` or `GIT_SHA`. An injected identity can never bind
itself, so backend `api_health` could never pass honestly and
local closeout could never prove which code is running.

## Decision

The server derives identity from the running artefact, in this
order, and reports the source by name as `buildSource`:

1. `artefact-manifest`: `app/build-identity.json` holding the
   merged commit, written by the packaging step. Bound eligible.
2. `checkout-clean`: the git head of a completely clean tree.
   Bound eligible.
3. `checkout-dirty`: the git head of a dirty tree, reported for
   diagnosis. Never binds, because dirty files may be the code
   that is actually running.
4. `env`: `GOAT_BUILD_ID` or `GIT_SHA`, display only. Never
   binds, because any caller or deploy step can assert it.
5. `none`: honest `local-unversioned`.

A present but invalid or unreadable manifest reports
`artefact-manifest-invalid` and fails closed. Only a manifest
that is not there at all falls through. It never falls through
to a weaker source that would mask a stale manifest.

A caller-supplied identity root is a test seam. It reports a
seam-named source, such as `artefact-manifest-seam` or
`checkout-clean-seam`, and never binds, because the caller chose
the folder and could have fabricated its contents. A fabricated
manifest plus a matching expected commit therefore stays missing
by name through the backend caller.

Binding needs two independent sides. The server reports the
artefact identity. The closeout supplies the expected commit from
an independent operator record, for example the merged main head
recorded at merge time. `api_health` counts only when a bound
eligible source reports exactly that commit. No expectation, no
binding, named missing. The checkout head is recorded beside the
expectation, never used as its own expectation.

## Packaging step owed at the serial slot

Before packaging a deployed artefact, write
`app/build-identity.json` from the merged commit:

```json
{ "commit": "<40 hex merged commit>", "built_at": "<ISO time>" }
```

The file is gitignored and must never be committed, because a
committed manifest goes stale on the next commit. The deploy
proof must show the manifest commit equals the merged head it
claims to ship, and rollback must restore the previous artefact
with its own manifest, never edit a manifest in place.

## Limits, named plainly

- The manifest is only as honest as the packaging step. Anyone
  who can write the artefact can write the manifest, which is the
  same trust boundary as the code itself. The independent
  expectation catches a stale or wrong artefact, not a hostile
  one.
- A clean checkout check covers tracked and untracked files at
  resolution time. It does not prove files were not changed after
  the server started. Identity resolves once per process.
- The producer shape remains assertable in isolation. Only the
  caller path, which observes the real server, is proof.
- `buildIdentityRoot` is a test seam on each server and on the
  backend caller. Setting it can no longer earn bound proof, but
  a real closeout should still never set it, because the seam
  identity is diagnostic only and api_health stays missing.
- Clerk production auth and the Windows fsync durability limit
  are unchanged vendor and platform gates.
