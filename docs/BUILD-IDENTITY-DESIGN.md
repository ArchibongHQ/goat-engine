# Build identity design

Status: landed on main with the local flawless stack, 30 December 2026. Local flawless itself is not proven: ready and spend stay false until every surface binds on a fresh board.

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
eligible source reports exactly that commit and the expectation
source is `operator-record`. No valid record, no binding, named
missing with the record refusal reason. The checkout head is
recorded beside the expectation, never used as its own
expectation. A direct caller-supplied commit is named
`caller-supplied` for diagnosis and never binds. Supplying both a
record and a direct commit is a named conflict.

## Operator record

The merge coordinator writes the record outside the artefact from
merge evidence, never by deriving it from the checkout being
proved. The production commands accept only its absolute path.
There is no default path and no environment, checkout, manifest,
or direct-commit fallback. The exact shape is:

```json
{
  "kind": "expected-build",
  "expected_commit": "<40 hex merged commit>",
  "recorded_at": "<ISO time>",
  "recorded_by": "<operator or coordinator name>",
  "source_ref": "<independent merge evidence reference>"
}
```

The reader refuses a relative path, a missing, symlinked,
oversized, future-dated, or wrongly shaped record, any file named
`build-identity.json`, and any record inside the artefact tree,
so the artefact can never supply its own expectation. In a
checkout, the backend caller also refuses a record anywhere in
the repository tree, including the repository root outside
`app/`, because a committed record there would leave the tree
clean and bind the artefact to its own record. When only the app
artefact is deployed, its parent folder carries no checkout
marker and a record beside the artefact stays allowed.

## Packaging and closeout commands

Before packaging a deployed artefact, from a clean checkout at
exactly the recorded merged commit, run:

```sh
npm --prefix app run package:build-identity -- \
  --expected-build-record /absolute/path/expected-build.json
```

The writer first removes any previous manifest, then reads the
operator record, verifies the checkout head equals the recorded
commit and the tree is clean, writes `app/build-identity.json`
atomically, and reads it back field by field. Clean means an
empty status and no hidden index flag: skip-worktree and
assume-unchanged entries hide tracked changes from status, so
packaging refuses them by name, and the checkout-clean identity
source counts them as dirty for the same reason. A sparse
checkout therefore refuses until its flags are cleared. A dirty
tree, wrong head, invalid record, or failed write refuses by
name and leaves no usable stale manifest. The manifest shape is:

```json
{ "commit": "<40 hex merged commit>", "built_at": "<ISO time>" }
```

The file is gitignored and must never be committed, because a
committed manifest goes stale on the next commit. It is not
dockerignored, so an image build from the packaged tree carries
it. Rollback must restore the previous artefact with its own
manifest, never edit a manifest in place.

Backend closeout uses the same record:

```sh
npm --prefix app run closeout:backend -- \
  --expected-build-record /absolute/path/expected-build.json
```

Exit 0 means `api_health` bound honestly. Backend readiness can
still be false by name, for example without board pipeline proof,
and spend stays false in the printed verdict. The combined owner
closeout must pass the same record path into the backend caller
when the stacks reconcile; it must not echo a commit from the
artefact, the checkout, or the request body.

## Limits, named plainly

- The manifest is only as honest as the packaging step. Anyone
  who can write the artefact can write the manifest, which is the
  same trust boundary as the code itself. The independent
  expectation catches a stale or wrong artefact, not a hostile
  one.
- The operator record is only as independent as the coordinator
  process that writes it. Code enforces its shape and refuses
  artefact, environment, checkout, and direct-commit fallbacks; it
  cannot prove a human or coordinator did not copy the commit from
  the artefact into the record. The serial slot must show the
  record beside the merge evidence it names.
- Packaging directory fsync is best effort on platforms that
  refuse it. The atomic rename and readback prove the manifest in
  the packaged tree; crash durability there stays platform-bound.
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
