import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { runProof, LIVE_ADMIN_PORT } from '../scripts/proof-off-port.mjs';

const run = promisify(execFile);

test('off-port proof: anon 401s, hash-only login, milestones and heartbeat tick', async () => {
  const proof = await runProof();
  assert.equal(proof.ok, true);
  assert.notEqual(proof.proofPort, LIVE_ADMIN_PORT);
  assert.match(proof.scope, /not live proof/);
  const byName = Object.fromEntries(proof.checks.map((c) => [c.name, c]));
  for (const name of [
    'off-port loopback bind',
    'anonymous heartbeat refused',
    'anonymous milestones refused',
    'wrong password refused',
    'hash-only login',
    'authenticated milestones',
    'authenticated heartbeat tick',
  ]) assert.equal(byName[name]?.ok, true, `${name}: ${byName[name]?.detail}`);
  // No credential material may ride in the proof output.
  assert.doesNotMatch(JSON.stringify(proof), /scrypt\$|Bearer |token/i);
});

test('off-port proof CLI exits 0 and prints the same proof as JSON', async () => {
  const { stdout } = await run(process.execPath,
    [fileURLToPath(new URL('../scripts/proof-off-port.mjs', import.meta.url))],
    { timeout: 30000 });
  const proof = JSON.parse(stdout);
  assert.equal(proof.ok, true);
  assert.equal(proof.checks.every((c) => c.ok), true);
  assert.doesNotMatch(stdout, /scrypt\$|Bearer /);
});
