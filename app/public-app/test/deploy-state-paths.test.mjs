// Deploy state paths: every state path the app reads must live on
// the /data volume in the image and in compose. A path left unset
// falls back to a repo-relative folder that does not exist in the
// container, so the surface reads empty forever on the VPS while
// localhost looks fine. GOAT_RUNS_DIR (public record, CP-07/CP-20)
// was named in the env contract but set nowhere.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateDeployConfig } from '../../../deploy/validate-config.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..', '..');
const dockerfile = readFileSync(join(root, 'deploy/Dockerfile'), 'utf8');
const compose = readFileSync(join(root, 'deploy/docker-compose.coolify.yml'), 'utf8');
const dockerignore = readFileSync(join(root, '.dockerignore'), 'utf8');

const STATE_PATHS = {
  GOAT_LOCAL_DB: '/data/local-db.json',
  GOAT_PAYMENTS_STORE_PATH: '/data/payments.json',
  GOAT_BOARD_DIR: '/data/board',
  GOAT_RUNS_DIR: '/data/runs',
};

test('image sets every state path on the /data volume', () => {
  for (const [name, path] of Object.entries(STATE_PATHS)) {
    assert.ok(dockerfile.includes(`${name}=${path}`),
      `Dockerfile must set ${name}=${path}`);
  }
});

test('compose sets every state path on the /data volume, once each', () => {
  for (const [name, path] of Object.entries(STATE_PATHS)) {
    const hits = compose.match(new RegExp(`^\\s+${name}:\\s*"${path}"$`, 'gm')) || [];
    assert.equal(hits.length, 1, `compose must set ${name}: "${path}" exactly once`);
  }
});

test('image creates the state directories the volume inherits', () => {
  assert.ok(/mkdir -p \/data\/board \/data\/runs/.test(dockerfile),
    'Dockerfile must mkdir /data/board and /data/runs before USER node');
});

test('validator refuses a state path off the volume or unset', () => {
  const good = validateDeployConfig({ dockerfile, compose, dockerignore });
  assert.deepEqual(good.problems, []);
  const unset = validateDeployConfig({
    dockerfile,
    compose: compose.replace(/^\s+GOAT_RUNS_DIR:.*\n/m, ''),
    dockerignore,
  });
  assert.equal(unset.ok, false);
  assert.ok(unset.problems.some((p) => p.includes('GOAT_RUNS_DIR')),
    `problems must name GOAT_RUNS_DIR: ${unset.problems.join('; ')}`);
  const offVolume = validateDeployConfig({
    dockerfile: dockerfile.replace('GOAT_BOARD_DIR=/data/board', 'GOAT_BOARD_DIR=/srv/board'),
    compose,
    dockerignore,
  });
  assert.equal(offVolume.ok, false);
  assert.ok(offVolume.problems.some((p) => p.includes('GOAT_BOARD_DIR')),
    `problems must name GOAT_BOARD_DIR: ${offVolume.problems.join('; ')}`);
});
