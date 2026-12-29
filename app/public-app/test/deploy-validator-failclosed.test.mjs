// Deploy validator fail-closed (D9 refill, 18 Dec 2026 WAT).
// The validator is the pre-buy proof that the container shape is
// safe. A later line that undoes an earlier safe line, or a second
// spelling of the same unsafe setting, must not read as ok.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateDeployConfig } from '../../../deploy/validate-config.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const read = (p) => readFileSync(join(root, p), 'utf8');
const good = {
  dockerfile: read('deploy/Dockerfile'),
  compose: read('deploy/docker-compose.coolify.yml'),
  dockerignore: read('.dockerignore'),
};

test('shipped deploy config still passes', () => {
  assert.deepEqual(validateDeployConfig(good), { ok: true, problems: [] });
});

test('a later Dockerfile line cannot undo the safe shape', () => {
  for (const dockerfile of [
    `${good.dockerfile}\nUSER root\n`,
    `${good.dockerfile}\nUSER 0\n`,
    `${good.dockerfile}\nHEALTHCHECK NONE\n`,
    `${good.dockerfile}\nENV NODE_ENV production\n`,
    `${good.dockerfile}\nENV GOAT_ENV production\n`,
    good.dockerfile.replace('COPY app ./app', 'COPY app ./app\nADD https://example.com/x.tar.gz /tmp/'),
    good.dockerfile.replace('COPY app ./app', 'ADD app ./app'),
  ]) {
    const r = validateDeployConfig({ ...good, dockerfile });
    assert.equal(r.ok, false, dockerfile.slice(-80));
  }
});

test('a second compose spelling cannot undo the safe shape', () => {
  // Normalise CRLF checkouts so the multi-line build replacement below
  // applies on Windows instead of silently leaving the text unchanged.
  const composeText = good.compose.replace(/\r\n/g, '\n');
  const swap = (from, to) => composeText.replace(from, to);
  for (const compose of [
    swap('    restart: unless-stopped', '    restart: unless-stopped\n    env_file:\n      - .env'),
    swap('    read_only: true', '    privileged: "true"\n    read_only: true'),
    swap('      - app-data:/data', '      - app-data:/data\n      - type: bind\n        source: /etc\n        target: /host-etc'),
    swap('      - app-data:/data', '      - app-data:/data\n      - "/etc:/host-etc"'),
    swap('    healthcheck:', '    healthcheck:\n      disable: true'),
    swap('test: ["CMD", "wget"', 'test: ["NONE", "wget"'),
    swap('restart: unless-stopped', 'restart: "no"'),
    swap('    build:\n      context: ..\n      dockerfile: deploy/Dockerfile', '    image: example/web:latest'),
    swap('    read_only: true', '    read_only: true\n    read_only: false'),
    swap('      GOAT_ENV: "staging"', '      GOAT_ENV: "staging"\n      - GOAT_ENV=production'),
  ]) {
    const r = validateDeployConfig({ ...good, compose });
    assert.equal(r.ok, false, compose.slice(0, 200));
  }
});

test('bad input shapes fail closed with problems, never throw', () => {
  for (const bad of [
    { ...good, dockerignore: 123 },
    { ...good, dockerfile: null },
    { ...good, compose: ['x'] },
    { ...good, manifest: 'latest' },
    null,
    undefined,
  ]) {
    const r = validateDeployConfig(bad);
    assert.equal(r.ok, false, JSON.stringify(bad));
    assert.ok(r.problems.length > 0);
  }
});
