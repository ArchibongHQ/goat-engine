// Deploy resource bounds. The settled host is one shared 2 vCPU,
// 4 GB VPS for every project, Coolify included. Hardening so far
// covered read-only root, dropped capabilities, log rotation and
// the drain, but nothing bounded what this one container may take:
// a memory leak, a busy loop, a fork leak or a fat tmpfs could
// starve or OOM the neighbours. Proven over file text, offline.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateDeployConfig } from '../../../deploy/validate-config.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const read = (p) => readFileSync(join(root, p), 'utf8');
const files = () => ({
  dockerfile: read('deploy/Dockerfile'),
  compose: read('deploy/docker-compose.coolify.yml'),
  dockerignore: read('.dockerignore'),
});

test('real deploy files carry bounded resources and pass validation', () => {
  const base = files();
  assert.deepEqual(validateDeployConfig(base), { ok: true, problems: [] });
  assert.match(base.compose, /^\s+mem_limit:\s*"512m"$/m);
  assert.match(base.compose, /^\s+memswap_limit:\s*"512m"$/m);
  assert.match(base.compose, /^\s+cpus:\s*"1\.0"$/m);
  assert.match(base.compose, /^\s+pids_limit:\s*256$/m);
  assert.match(base.compose, /-\s*\/tmp:rw,noexec,nosuid,nodev,size=64m\b/);
});

test('missing or host-starving resource bounds are refused', () => {
  const base = files();
  for (const [label, mutate, named] of [
    ['mem_limit removed', (c) => c.replace(/^\s+mem_limit:.*\n/m, ''), /mem_limit/],
    ['mem_limit over a quarter of the host', (c) => c.replace('"512m"\n    memswap_limit: "512m"', '"2g"\n    memswap_limit: "2g"'), /mem_limit/],
    ['mem_limit too small to boot safely', (c) => c.replace('"512m"\n    memswap_limit: "512m"', '"64m"\n    memswap_limit: "64m"'), /mem_limit/],
    ['memswap_limit removed', (c) => c.replace(/^\s+memswap_limit:.*\n/m, ''), /memswap_limit/],
    ['swap allowed past the memory bound', (c) => c.replace('memswap_limit: "512m"', 'memswap_limit: "1g"'), /memswap_limit/],
    ['cpus removed', (c) => c.replace(/^\s+cpus:.*\n/m, ''), /cpus/],
    ['cpus takes the whole host', (c) => c.replace('cpus: "1.0"', 'cpus: "2.0"'), /cpus/],
    ['cpus zero', (c) => c.replace('cpus: "1.0"', 'cpus: "0"'), /cpus/],
    ['pids_limit removed', (c) => c.replace(/^\s+pids_limit:.*\n/m, ''), /pids_limit/],
    ['pids_limit fork-bomb sized', (c) => c.replace('pids_limit: 256', 'pids_limit: 8192'), /pids_limit/],
    ['pids_limit too small for node threads', (c) => c.replace('pids_limit: 256', 'pids_limit: 4'), /pids_limit/],
  ]) {
    const r = validateDeployConfig({ ...base, compose: mutate(base.compose) });
    assert.equal(r.ok, false, `${label} must fail validation`);
    assert.ok(r.problems.some((p) => named.test(p)),
      `${label} must name the bound, got: ${r.problems.join('; ')}`);
  }
});

test('tmpfs /tmp is size capped and cannot execute or carry devices', () => {
  const base = files();
  for (const [label, mutate] of [
    ['bare tmpfs, default size is half the host RAM', (c) => c.replace(/- \/tmp:[^\n]*/, '- /tmp')],
    ['tmpfs size over the cap', (c) => c.replace('size=64m', 'size=512m')],
    ['tmpfs executable', (c) => c.replace('noexec,', '')],
    ['tmpfs setuid allowed', (c) => c.replace('nosuid,', '')],
    ['tmpfs devices allowed', (c) => c.replace('nodev,', '')],
  ]) {
    const r = validateDeployConfig({ ...base, compose: mutate(base.compose) });
    assert.equal(r.ok, false, `${label} must fail validation`);
    assert.ok(r.problems.some((p) => /tmpfs/.test(p)),
      `${label} must name tmpfs, got: ${r.problems.join('; ')}`);
  }
});
