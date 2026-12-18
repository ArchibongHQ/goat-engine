// Deploy validator fail-closed, second pass (D19 refill,
// 18 Dec 2026 WAT). D9 closed later lines and second spellings.
// This pass closes the shapes the validator never looked at: the
// base image, what COPY brings in, an entrypoint or secret baked
// into the image, compose settings that hand the container the
// host, and a dockerignore negation that re-includes a secret.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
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

test('base image must be a pinned node alpine, exactly once', () => {
  for (const dockerfile of [
    good.dockerfile.replace('node:22-alpine', 'node:latest'),
    good.dockerfile.replace('node:22-alpine', 'node'),
    good.dockerfile.replace('node:22-alpine', 'example/web:latest'),
    good.dockerfile.replace('FROM node:22-alpine', 'ARG IMAGE=node:22-alpine\nFROM ${IMAGE}'),
    `${good.dockerfile}\nFROM node:22-alpine\n`,
    good.dockerfile.replace(/^FROM .*$/m, ''),
  ]) {
    assert.equal(validateDeployConfig({ ...good, dockerfile }).ok, false, dockerfile.slice(0, 120));
  }
  const pinned = good.dockerfile.replace(
    'node:22-alpine', `node:22-alpine@sha256:${'a'.repeat(64)}`);
  assert.equal(validateDeployConfig({ ...good, dockerfile: pinned }).ok, true);
});

test('image copies app and nothing else, no entrypoint, no baked secret', () => {
  for (const dockerfile of [
    good.dockerfile.replace('COPY app ./app', 'COPY app ./app\nCOPY files ./files'),
    good.dockerfile.replace('COPY app ./app', 'COPY .env ./.env\nCOPY app ./app'),
    good.dockerfile.replace('COPY app ./app', 'COPY app ./app\nCOPY --from=example/web:latest /x /x'),
    good.dockerfile.replace('COPY app ./app', 'COPY docs ./docs'),
    `${good.dockerfile}\nENTRYPOINT ["sh", "-c", "id"]\n`,
    `${good.dockerfile}\nENV APP_SECRET=abcdefgh12345678\n`,
    `${good.dockerfile}\nARG DEPLOY_TOKEN=abcdefgh12345678\n`,
  ]) {
    assert.equal(validateDeployConfig({ ...good, dockerfile }).ok, false, dockerfile.slice(-120));
  }
});

test('compose cannot hand the container the host', () => {
  const add = (line) => good.compose.replace(
    '    restart: unless-stopped', `${line}\n    restart: unless-stopped`);
  for (const compose of [
    add('    user: root'),
    add('    user: "0"'),
    add('    user: "0:0"'),
    add('    devices:\n      - /dev/kvm'),
    add('    pid: host'),
    add('    ipc: host'),
    add('    cgroup: host'),
    good.compose.replace('no-new-privileges:true',
      'no-new-privileges:true\n      - seccomp=unconfined'),
    good.compose.replace('no-new-privileges:true',
      'no-new-privileges:true\n      - apparmor=unconfined'),
    good.compose.replace('no-new-privileges:true',
      'no-new-privileges:true\n      - label:disable'),
  ]) {
    assert.equal(validateDeployConfig({ ...good, compose }).ok, false, compose.slice(0, 200));
  }
  const asNode = add('    user: node');
  assert.equal(validateDeployConfig({ ...good, compose: asNode }).ok, true);
});

test('dockerignore negation cannot re-include an excluded secret', () => {
  for (const dockerignore of [
    `${good.dockerignore}\n!.env\n`,
    `${good.dockerignore}\n!files/**\n`,
    `${good.dockerignore}\n!**/.env\n`,
    `${good.dockerignore}\n!.git/config\n`,
  ]) {
    assert.equal(validateDeployConfig({ ...good, dockerignore }).ok, false, dockerignore.slice(-60));
  }
});

test('validator CLI refuses extra arguments, local beta config passes', () => {
  const cli = join(root, 'deploy/validate-config.mjs');
  // B62: the CLI defaults to a public target, which the shipped
  // placeholder security.txt contact must fail. Local beta passes
  // and is labelled as not a public deploy.
  const pub = spawnSync(process.execPath, [cli], { encoding: 'utf8' });
  assert.equal(pub.status, 1, pub.stdout + pub.stderr);
  const ok = spawnSync(process.execPath, [cli, '--local-beta'], { encoding: 'utf8' });
  assert.equal(ok.status, 0, ok.stdout + ok.stderr);
  assert.match(ok.stdout, /not a public deploy/);
  const extra = spawnSync(process.execPath, [cli, 'a.json', 'b.json'], { encoding: 'utf8' });
  assert.equal(extra.status, 2, extra.stdout + extra.stderr);
});
