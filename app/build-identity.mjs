// Build identity for every health surface.
// Purpose: the server derives its identity from the running
// artefact itself, never from a caller expectation, so a health
// identity can bind to an independently supplied expected commit.
// Precedence: artefact manifest written at packaging, then a clean
// git checkout head, then environment values for display only, then
// honest local-unversioned. Only the first two sources are bound
// eligible. Git cleanliness checks carry a short timeout so a
// slow tree cannot delay server boot; a timeout fails closed to
// checkout-dirty, never clean. An environment string, a dirty checkout and an invalid
// manifest report their source by name and never bind, because any
// caller or deploy step could assert them without running the code
// they name. A caller-supplied identity root is a test seam: it
// reports a seam-named source and never binds, so a fabricated
// manifest folder cannot earn bound proof through any caller.
// Failure behaviour: every failure degrades to a named unbound
// source, never a throw and never an invented identity.
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const BOUND_BUILD_SOURCES = Object.freeze([
  'artefact-manifest', 'checkout-clean',
]);

const COMMIT = /^[0-9a-f]{40}$/;
const APP_DIR = dirname(fileURLToPath(import.meta.url));

// Git status on a large tree is slow, and identity cannot change
// while a process runs, so real resolutions cache per root and
// environment pair. Injected test seams bypass the cache.
const cache = new Map();

function unbound(buildId, source) {
  return { buildId, source, boundEligible: false };
}

function bound(buildId, source) {
  return { buildId, source, boundEligible: true };
}

// Artefact manifest: app/build-identity.json, written by the
// packaging step from the merged commit and never committed. A
// present but invalid or unreadable manifest fails closed by name
// instead of falling through, so a stale, tampered or unreadable
// manifest cannot be masked by a weaker source. Only a manifest
// that is not there at all falls through to the next source.
function fromManifest(rootDir, read) {
  let text;
  try {
    text = read(join(rootDir, 'build-identity.json'), 'utf8');
  } catch (error) {
    if (error?.code === 'ENOENT') return null;
    return unbound('local-unversioned', 'artefact-manifest-invalid');
  }
  try {
    const manifest = JSON.parse(text);
    const commit = typeof manifest?.commit === 'string'
      ? manifest.commit.trim() : '';
    const builtAt = manifest?.built_at;
    if (!COMMIT.test(commit)
      || (builtAt !== undefined
        && Number.isNaN(Date.parse(String(builtAt))))) {
      return unbound('local-unversioned', 'artefact-manifest-invalid');
    }
    return bound(commit, 'artefact-manifest');
  } catch {
    return unbound('local-unversioned', 'artefact-manifest-invalid');
  }
}

// Head commit from git files where possible: a worktree .git file
// points at its git directory, HEAD names the branch or a detached
// commit, and refs live in the common directory. Reading files is
// fast and cannot time out the way a git process can under load.
// Any shape this cannot read falls back to git rev-parse.
export function gitHeadFromFiles(rootDir = APP_DIR, read = readFileSync) {
  for (const candidate of [join(rootDir, '..', '.git'), join(rootDir, '.git')]) {
    try {
      let gitDir = candidate;
      const marker = read(candidate, 'utf8').trim();
      if (marker.startsWith('gitdir:')) {
        gitDir = marker.slice('gitdir:'.length).trim();
        if (!gitDir.startsWith('/')) gitDir = join(rootDir, '..', gitDir);
      }
      const head = read(join(gitDir, 'HEAD'), 'utf8').trim();
      if (COMMIT.test(head)) return head;
      if (!head.startsWith('ref:')) continue;
      const ref = head.slice('ref:'.length).trim();
      let common = gitDir;
      try {
        const named = read(join(gitDir, 'commondir'), 'utf8').trim();
        common = named.startsWith('/') ? named : join(gitDir, named);
      } catch { /* a plain checkout has no commondir file */ }
      try {
        const sha = read(join(common, ref), 'utf8').trim();
        if (COMMIT.test(sha)) return sha;
      } catch { /* fall through to packed refs */ }
      for (const line of read(join(common, 'packed-refs'), 'utf8').split('\n')) {
        const [sha, name] = line.trim().split(/\s+/);
        if (name === ref && COMMIT.test(sha || '')) return sha;
      }
    } catch { /* try the next candidate, then git itself */ }
  }
  return null;
}

// Hidden index flags: git status reports an empty tree while a
// modified tracked file carries skip-worktree or assume-unchanged,
// so a status-only clean check can call a changed tree clean.
// ls-files -v names those entries: S for skip-worktree, a
// lowercase tag for assume-unchanged. The :/ pathspec covers the
// whole tree even when the caller runs inside app/. Output: the
// flag kind found, or null. A git failure throws to the caller,
// which must fail closed, never read it as clean. Sparse
// checkouts set skip-worktree on excluded paths, so they refuse // rule-map: D36 effect=gate
// here too until the flags are cleared; that is deliberate.
export function hiddenIndexFlag(exec, cwd) {
  const listing = exec('git',
    ['ls-files', '-v', '-z', '--cached', '--', ':/'],
    { cwd, encoding: 'utf8', timeout: 3000 });
  for (const record of String(listing).split('\0')) {
    if (record.length < 3 || record[1] !== ' ') continue;
    const tag = record[0];
    if (tag === 'S' || tag === 's') return 'skip-worktree';
    if (tag >= 'a' && tag <= 'z') return 'assume-unchanged';
  }
  return null;
}

// Clean checkout: the head commit binds only when the whole tree
// is clean, because dirty or untracked files may be the code that
// is actually running. A dirty tree still reports its head for
// diagnosis, named checkout-dirty and never bound eligible. A
// hidden index flag counts as dirty for the same reason: status
// cannot see the change it hides.
function fromCheckout(rootDir, read, exec) {
  let head = gitHeadFromFiles(rootDir, read);
  if (!head) {
    try {
      head = exec('git', ['rev-parse', 'HEAD'], {
        cwd: rootDir, encoding: 'utf8', timeout: 5000,
      }).trim();
    } catch {
      return null;
    }
  }
  if (!COMMIT.test(head)) return null;
  try {
    const status = exec('git', ['status', '--porcelain=v1'], {
      cwd: rootDir, encoding: 'utf8', timeout: 3000,
    });
    if (status.trim() !== '') return unbound(head, 'checkout-dirty');
    return hiddenIndexFlag(exec, rootDir)
      ? unbound(head, 'checkout-dirty')
      : bound(head, 'checkout-clean');
  } catch {
    return unbound(head, 'checkout-dirty');
  }
}

// Resolve the running artefact identity. Inputs: environment for
// the display-only fallback, the app root holding the manifest,
// whether that root was supplied through a caller test seam, and
// test seams for file and git reads. A seam root may report an
// identity for diagnosis, but its source is seam-named and never
// bound eligible, because the caller chose the folder and could
// have fabricated its contents. Output: buildId, its source by
// name, and whether that source may bind to an independently
// supplied expected commit.
export function resolveBuildIdentity({
  env = {}, rootDir = APP_DIR, seam = false,
  read = readFileSync, exec = execFileSync,
} = {}) {
  const envId = String(env.GOAT_BUILD_ID || env.GIT_SHA || '')
    .trim().slice(0, 128); // rule-map: D36 effect=cap
  const injected = read !== readFileSync || exec !== execFileSync;
  const key = `${rootDir}|${envId}|${seam ? 'seam' : 'artefact'}`;
  if (!injected && cache.has(key)) return cache.get(key);
  const resolved = fromManifest(rootDir, read)
    || fromCheckout(rootDir, read, exec)
    || (envId ? unbound(envId, 'env')
      : unbound('local-unversioned', 'none'));
  const identity = seam && resolved.boundEligible
    ? unbound(resolved.buildId, `${resolved.source}-seam`)
    : resolved;
  if (!injected) cache.set(key, identity);
  return identity;
}
