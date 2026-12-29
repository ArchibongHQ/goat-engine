// Backend prepared-heads caller.
// Purpose: observe backend proof from the real local server and an
// isolated temporary store, never from caller-asserted booleans and
// never from real subscriber data. Board pipeline proof stays missing
// by name until a bound, published, reload-exact board record exists;
// withheld boards and unbound records fail closed.
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { createApp } from './server.mjs';
import { createLocalAuth, createLocalDb, LEGAL_VERSION } from './local-services.mjs';
import { backendEvidence, preparedHeadsFromSources } from './prepared-heads.mjs';

const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0;

// Board date in Africa/Lagos, the product timezone. A pipeline record
// from any other date is stale and cannot prove today's pipeline.
function lagosDate(nowMs) {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date(nowMs));
}

// Pipeline proof is accepted only from a bound record: today's board
// date, a generation identity, published status, at least one booked
// code and an exact booking reload. Anything else stays missing.
function pipelineSource(record, nowMs) {
  const r = record && typeof record === 'object' ? record : {};
  const bound = r.board_date === lagosDate(nowMs)
    && nonEmpty(r.generation_id)
    && r.status === 'published'
    && Number.isInteger(r.codes_booked) && r.codes_booked > 0
    && r.booking_reload_exact === true;
  return bound
    ? { board_produced: true, booking_reload_exact: true, generation_id: r.generation_id }
    : { board_produced: false, booking_reload_exact: false, generation_id: null };
}

// Observe health, auth and persistence against real local artefacts.
// Inputs: expectedBuildId the running build must report, an optional
// bound pipeline record, and a clock. Output: the producer source
// shape plus named checks. No token or password leaves this module.
// Failure behaviour: any probe failure yields false proof by name,
// never a throw that a caller could mistake for readiness.
export async function observeBackendSource({ expectedBuildId, pipelineRecord = null, now = () => Date.now() } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-backend-prepared-'));
  const checks = {
    health_build_bound: false,
    auth_session_revoked: false,
    persistence_reloaded: false,
  };
  let health = { status: 'unavailable' };
  try {
    if (nonEmpty(expectedBuildId)) {
      const server = createApp({
        now: () => new Date(now()),
        dbPath: join(dir, 'health-db.json'),
        env: { GOAT_BUILD_ID: expectedBuildId },
      });
      try {
        await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
        const res = await fetch(`http://127.0.0.1:${server.address().port}/health`);
        const body = await res.json().catch(() => ({}));
        health = {
          status: res.ok && body.ok === true ? 'ok' : 'unavailable',
          build_id: body.buildId || null,
          expected_build_id: expectedBuildId,
          database_mode: body.database || null,
          money: body.money === true,
        };
        checks.health_build_bound = health.status === 'ok'
          && health.build_id === expectedBuildId
          && health.money === false;
      } finally {
        await new Promise((resolve) => server.close(resolve));
      }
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
        session_verified: checks.auth_session_revoked,
        revoked_after_logout: revoked === null,
        isolated_store: true,
      },
      persistence: {
        round_trip: checks.persistence_reloaded,
        reloaded_from_disk: checks.persistence_reloaded,
      },
      pipeline: pipelineSource(pipelineRecord, now()),
    };
    return { source, checks };
  } catch {
    return {
      source: {
        health,
        auth: { session_verified: false, revoked_after_logout: false, isolated_store: true },
        persistence: { round_trip: false, reloaded_from_disk: false },
        pipeline: pipelineSource(pipelineRecord, now()),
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
    generation_id: source.pipeline.generation_id,
  };
}
