// Off-port admin proof harness (B47).
//
// Proves the built admin surface without touching the live admin port
// (8789), without a public tunnel, and without the operator credential.
// It boots the real admin app on an ephemeral loopback port with a
// throwaway password generated in this process, hands the app only its
// scrypt hash, and checks:
//   1. anonymous GET /api/heartbeat   -> 401
//   2. anonymous GET /api/milestones  -> 401
//   3. login with the throwaway password -> 200
//   4. authenticated GET /api/milestones -> 200 with seeded milestones
//   5. authenticated GET /api/heartbeat  -> 200, first SSE tick ok
// The throwaway password, its hash and the session token are never
// printed, filed or returned. This proves the code path only. Live proof
// still needs the operator hash on 8789 and the approved tunnel, so a
// green run here never counts those items done.
//
// Run: node app/admin-ui/scripts/proof-off-port.mjs
// Exit 0 with a JSON proof line, exit 1 naming the failed check.
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { createApp, hashLocalPassword } from '../server.mjs';

export const LIVE_ADMIN_PORT = 8789;

export async function runProof() {
  const checks = [];
  const check = (name, ok, detail) => {
    checks.push({ name, ok: Boolean(ok), detail });
    if (!ok) throw Object.assign(new Error(`proof failed: ${name} (${detail})`), { checks });
  };
  // Throwaway credential: random per run, hash only reaches the app.
  const password = randomBytes(24).toString('base64url');
  const server = createApp({ env: { ADMIN_UI_LOCAL_PASSWORD_HASH: hashLocalPassword(password) } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port, address } = server.address();
  const base = `http://127.0.0.1:${port}`;
  try {
    check('off-port loopback bind', address === '127.0.0.1' && port !== LIVE_ADMIN_PORT,
      `bound ${address}:${port}, live admin port ${LIVE_ADMIN_PORT} untouched`);

    const anonHeartbeat = await fetch(`${base}/api/heartbeat`);
    await anonHeartbeat.text();
    check('anonymous heartbeat refused', anonHeartbeat.status === 401, `HTTP ${anonHeartbeat.status}`);

    const anonMilestones = await fetch(`${base}/api/milestones`);
    await anonMilestones.text();
    check('anonymous milestones refused', anonMilestones.status === 401, `HTTP ${anonMilestones.status}`);

    const wrong = await fetch(`${base}/api/auth/login`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'owner',
        password: 'fake-wrong-password' }),
    });
    await wrong.text();
    check('wrong password refused', wrong.status === 401, `HTTP ${wrong.status}`);

    const login = await fetch(`${base}/api/auth/login`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'owner', password }),
    });
    const { token } = await login.json().catch(() => ({}));
    check('hash-only login', login.status === 200 && Boolean(token), `HTTP ${login.status}`);

    const milestones = await fetch(`${base}/api/milestones`, {
      headers: { authorization: `Bearer ${token}` },
    });
    const body = await milestones.json().catch(() => ({}));
    check('authenticated milestones', milestones.status === 200
      && Array.isArray(body.milestones) && body.milestones.length > 0
      && Array.isArray(body.phases) && body.phases.length >= 3,
    `HTTP ${milestones.status}, ${body.milestones?.length ?? 0} milestones, ${body.phases?.length ?? 0} phases`);

    const ctrl = new AbortController();
    const heartbeat = await fetch(`${base}/api/heartbeat`, {
      headers: { authorization: `Bearer ${token}` }, signal: ctrl.signal,
    });
    const reader = heartbeat.body?.getReader();
    const first = reader ? new TextDecoder().decode((await reader.read()).value) : '';
    ctrl.abort();
    let tick = null;
    try { tick = JSON.parse(first.split('data: ')[1].split('\n')[0]); } catch { tick = null; }
    check('authenticated heartbeat tick', heartbeat.status === 200
      && /text\/event-stream/.test(heartbeat.headers.get('content-type') || '')
      && first.includes('event: heartbeat') && tick?.ok === true
      && Boolean(tick.at && tick.counts && tick.checks),
    `HTTP ${heartbeat.status}, tick ok=${tick?.ok === true}`);

    return {
      ok: true, scope: 'off-port code proof only, not live proof',
      liveAdminPort: LIVE_ADMIN_PORT, proofPort: port, checks,
      stillOwedForLive: ['operator hash on the live admin', 'approved public tunnel'],
    };
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  runProof()
    .then((proof) => { console.log(JSON.stringify(proof, null, 2)); })
    .catch((err) => {
      console.error(JSON.stringify({ ok: false, error: err.message, checks: err.checks ?? [] }, null, 2));
      process.exit(1);
    });
}
