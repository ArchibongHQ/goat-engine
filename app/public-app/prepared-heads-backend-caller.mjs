// Backend prepared-heads caller.
// Purpose: observe backend proof from the real local server and an
// isolated temporary store, never from caller-asserted booleans and
// never from real subscriber data. Health proof is local server
// mechanics only: the caller never injects a build identity into the
// server environment, so an echoed identity can never bind itself.
// The server derives identity from the running artefact, and binding
// counts only when a bound-eligible source reports the expected
// commit the closeout supplied from an independent operator record.
// Without that expectation, binding stays missing by name.
// Board pipeline proof requires board and booking receipt
// artefacts bound to an independently
// supplied generation; an asserted summary record fails closed.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomBytes } from 'node:crypto';
import { createApp } from './server.mjs';
import { createLocalAuth, createLocalDb, LEGAL_VERSION } from './local-services.mjs';
import { backendEvidence, preparedHeadsFromSources } from './prepared-heads.mjs';
import { BOUND_BUILD_SOURCES, gitHeadFromFiles } from '../build-identity.mjs';
import {
  OPERATOR_RECORD_SOURCE, readExpectedBuildRecord,
} from '../build-expectation.mjs';

const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap
const isObj = (v) => v && typeof v === 'object' && !Array.isArray(v);

// Checkout head derived independently of the server, from the tree
// this module lives in. Null when git or the checkout is unavailable;
// a null head can never bind a build identity.
function checkoutHead() {
  // Git files first: a git process can time out under load and a
  // null head would look like missing identity, not slow git.
  const fromFiles = gitHeadFromFiles(
    join(dirname(fileURLToPath(import.meta.url)), '..'));
  if (fromFiles) return fromFiles;
  try {
    const dir = dirname(fileURLToPath(import.meta.url));
    const head = execFileSync('git', ['rev-parse', 'HEAD'], {
      cwd: dir, encoding: 'utf8', timeout: 5000,
    }).trim();
    return /^[0-9a-f]{40}$/.test(head) ? head : null;
  } catch {
    return null;
  }
}

// Board date in Africa/Lagos, the product timezone. A pipeline board
// from any other date is stale and cannot prove today's pipeline.
function lagosDate(nowMs) {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date(nowMs));
}

// Pipeline proof from artefacts only: the loaded board plus booking
// receipts, bound to the expected generation supplied independently
// by the closeout caller. Every receipt must carry a unique category,
// a non-empty unique code, the same generation and an exact reload.
// A summary record without artefacts proves nothing.
function pipelineSource(artefacts, nowMs) {
  const missing = {
    board_produced: false, booking_reload_exact: false,
    generation_id: null, codes_booked: 0, receipts_verified: 0,
  };
  const a = isObj(artefacts) ? artefacts : {};
  const board = isObj(a.board) ? a.board : {};
  const receipts = Array.isArray(a.receipts) ? a.receipts : [];
  const generation = board.generation_id || board.generationId || null;
  if (!nonEmpty(a.expected_generation_id)
    || generation !== a.expected_generation_id
    || (board.board_date || board.date) !== lagosDate(nowMs)
    || board.status !== 'published'
    || receipts.length === 0) return missing;
  const categories = new Set();
  const codes = new Set();
  for (const receipt of receipts) {
    const r = isObj(receipt) ? receipt : {};
    if (!nonEmpty(r.category) || !nonEmpty(r.code)
      || categories.has(r.category) || codes.has(r.code)
      || (r.generation_id || r.generationId) !== generation
      || r.booking_reload_exact !== true) return missing;
    categories.add(r.category);
    codes.add(r.code);
  }
  return {
    board_produced: true,
    booking_reload_exact: true,
    generation_id: generation,
    codes_booked: receipts.length,
    receipts_verified: receipts.length,
  };
}

// Roots the operator record must live outside. The app artefact
// tree always counts. Its parent counts too when that parent is
// a checkout root, marked by a .git entry, because a record
// committed at the repository root would otherwise let the tree
// being proved supply its own expectation. When only the app
// artefact is deployed, the parent is a plain filesystem folder
// with no .git entry and stays allowed, so a record beside the
// deployed artefact is not refused for its address alone.
function expectationForbiddenRoots() {
  const appDir = join(dirname(fileURLToPath(import.meta.url)), '..');
  const repoRoot = join(appDir, '..');
  return existsSync(join(repoRoot, '.git'))
    ? [repoRoot, appDir] : [appDir];
}

// Resolve the expected commit and its source. Production wiring
// supplies only an operator record path; the reader has no env,
// checkout, manifest, or default fallback. A direct expectedBuildId
// remains visible for diagnosis in older callers, named
// caller-supplied, but it can never bind below. Supplying both a
// record and a direct commit is a named conflict, never a choice
// the caller can use to pick the answer that binds.
function resolveExpectation({
  expectedBuildId, expectedBuildRecordPath, nowMs,
}) {
  const direct = typeof expectedBuildId === 'string'
    && /^[0-9a-f]{40}$/.test(expectedBuildId.trim())
    ? expectedBuildId.trim() : null;
  const hasRecordPath = expectedBuildRecordPath !== null
    && expectedBuildRecordPath !== undefined;
  if (hasRecordPath && expectedBuildId !== null
    && expectedBuildId !== undefined) {
    return {
      expected: null,
      source: null,
      reason: 'expected-build-source-conflict',
    };
  }
  if (hasRecordPath) {
    const record = readExpectedBuildRecord({
      recordPath: expectedBuildRecordPath,
      // The record must live outside the running artefact tree,
      // and outside the repository tree when this is a checkout.
      forbiddenRoots: expectationForbiddenRoots(),
      nowMs,
    });
    return {
      expected: record.ok ? record.expectedBuildId : null,
      source: record.ok ? OPERATOR_RECORD_SOURCE : null,
      reason: record.reason,
    };
  }
  return {
    expected: direct,
    source: direct ? 'caller-supplied' : null,
    reason: null,
  };
}

// Observe health mechanics, auth and persistence against real local
// artefacts. Inputs: optional pipeline artefacts, a clock, and the
// explicit operator record path for the expected commit. The server
// starts with an empty environment, so its reported build identity
// is whatever the server itself derives, never an injected
// expectation. Output: the producer source shape plus named checks.
// No token or password leaves this module. Failure behaviour: any
// probe failure yields false proof by name, never a throw that a
// caller could mistake for readiness.
export async function observeBackendSource({
  pipelineArtefacts = null, now = () => Date.now(),
  expectedBuildId = null, expectedBuildRecordPath = null,
  buildIdentityRoot = undefined,
} = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-backend-prepared-'));
  const checks = {
    health_local_mechanics: false,
    health_build_bound: false,
    auth_session_revoked: false,
    persistence_reloaded: false,
  };
  const head = checkoutHead();
  const expectation = resolveExpectation({
    expectedBuildId, expectedBuildRecordPath, nowMs: now(),
  });
  const expected = expectation.expected;
  let health = {
    status: 'unavailable', build_id: null, build_source: null,
    checkout_head: head, expected_build_id: expected,
    expected_build_source: expectation.source,
    expected_build_record_reason: expectation.reason,
    build_binding: 'missing', database_mode: null, money: false,
  };
  try {
    const server = createApp({
      now: () => new Date(now()),
      dbPath: join(dir, 'health-db.json'),
      env: {},
      // Test seam only. A seam root reports a seam-named source
      // and can never bind, so a fabricated folder plus a matching
      // expectation still stays missing by name below.
      ...(buildIdentityRoot ? { buildIdentityRoot } : {}),
    });
    try {
      await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
      const res = await fetch(
        `http://127.0.0.1:${server.address().port}/health`,
        { signal: AbortSignal.timeout(5000) },
      );
      const body = await res.json().catch(() => ({}));
      const reported = nonEmpty(body.buildId) ? body.buildId : null;
      const source = nonEmpty(body.buildSource) ? body.buildSource : null;
      // Bound only when a bound-eligible artefact source reports
      // the commit from the independent operator record. A direct
      // caller-supplied commit, environment identity, dirty,
      // invalid, seam and unversioned sources stay missing, and so
      // does a run with no valid operator record at all.
      const bound = Boolean(expected) && reported === expected
        && expectation.source === OPERATOR_RECORD_SOURCE
        && BOUND_BUILD_SOURCES.includes(source);
      health = {
        status: res.ok && body.ok === true ? 'ok' : 'unavailable',
        build_id: reported,
        build_source: source,
        checkout_head: head,
        expected_build_id: expected,
        expected_build_source: expectation.source,
        expected_build_record_reason: expectation.reason,
        build_binding: bound ? 'bound' : 'missing',
        database_mode: body.database || null,
        money: body.money === true,
      };
      checks.health_local_mechanics = health.status === 'ok'
        && health.money === false;
      checks.health_build_bound = checks.health_local_mechanics && bound;
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }

    // Auth and persistence probes run only in this isolated store.
    const dbPath = join(dir, 'probe-db.json');
    const db = createLocalDb({ path: dbPath });
    const auth = createLocalAuth({ db, now });
    const email = `prepared-${randomBytes(6).toString('hex')}@example.invalid`;
    const password = randomBytes(18).toString('base64url');
    const registered = auth.register({
      email, password, ageDeclared18: true, legalVersion: LEGAL_VERSION,
    });
    const login = registered.ok ? auth.login({ email, password }) : { ok: false };
    const verified = login.ok ? auth.verify(login.token) : null;
    const logout = login.ok ? auth.logout(login.token) : { ok: false };
    const revoked = login.ok ? auth.verify(login.token) : 'not-run';
    checks.auth_session_revoked = Boolean(registered.ok && login.ok && verified
      && logout.ok && revoked === null);

    const sentinel = `prepared-heads-${randomBytes(8).toString('hex')}`;
    db.audit('prepared_heads.sentinel', { sentinel }, now());
    const reloaded = createLocalDb({ path: dbPath });
    checks.persistence_reloaded = reloaded.data.audit.some(
      (row) => row.action === 'prepared_heads.sentinel'
        && row.detail?.sentinel === sentinel,
    );

    const source = {
      health,
      auth: {
        session_verified: Boolean(verified),
        revoked_after_logout: revoked === null,
        isolated_store: true,
      },
      persistence: {
        round_trip: checks.persistence_reloaded,
        reloaded_from_disk: checks.persistence_reloaded,
      },
      pipeline: pipelineSource(pipelineArtefacts, now()),
    };
    return { source, checks };
  } catch {
    return {
      source: {
        health,
        auth: { session_verified: false, revoked_after_logout: false, isolated_store: true },
        persistence: { round_trip: false, reloaded_from_disk: false },
        pipeline: pipelineSource(pipelineArtefacts, now()),
      },
      checks,
    };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// Full verdict for the backend surface only. Other surfaces stay
// missing by name, overall ready stays false and spend stays false.
export async function backendPreparedHeads(options = {}) {
  const { source, checks } = await observeBackendSource(options);
  const verdict = preparedHeadsFromSources({ backend: source });
  return {
    ...verdict,
    backend: verdict.surfaces.backend,
    evidence: backendEvidence(source),
    checks,
    build_id: source.health.build_id || null,
    build_source: source.health.build_source || null,
    checkout_head: source.health.checkout_head || null,
    expected_build_id: source.health.expected_build_id || null,
    expected_build_source:
      source.health.expected_build_source || null,
    expected_build_record_reason:
      source.health.expected_build_record_reason || null,
    build_binding: source.health.build_binding,
    generation_id: source.pipeline.generation_id,
  };
}
