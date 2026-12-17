// Deploy and vendor offline proof, second slice. The image copies all
// of app/, so the env contract scan must cover all shipped source, not
// four top folders. Container hardening and secret-shape refusals are
// proven over file text, with no server, no buy and no vendor call.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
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

function shippedEnvNames(dir = join(root, 'app'), names = new Set()) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (['test', 'tests', 'node_modules'].includes(entry.name)) continue;
      shippedEnvNames(join(dir, entry.name), names);
    } else if (/\.(mjs|js)$/.test(entry.name) && !/\.test\./.test(entry.name)) {
      const src = readFileSync(join(dir, entry.name), 'utf8');
      for (const m of src.matchAll(/(?:process\.env|env)\.([A-Z][A-Z0-9_]*)/g)) names.add(m[1]);
      for (const m of src.matchAll(/env\[['"]([A-Z][A-Z0-9_]*)['"]\]/g)) names.add(m[1]);
    }
  }
  return names;
}

test('every env name read in shipped app source is in the deploy contract', () => {
  const deployMd = read('deploy/DEPLOY.md');
  const missing = [...shippedEnvNames()].filter((n) => !deployMd.includes(n));
  assert.deepEqual(missing, [], `undocumented env names: ${missing.join(', ')}`);
});

test('real deploy files pass config validation', () => {
  assert.deepEqual(validateDeployConfig(files()), { ok: true, problems: [] });
});

test('compose hardening regressions are refused', () => {
  const base = files();
  for (const [label, mutate] of [
    ['read_only', (c) => c.replace(/read_only:\s*true/, 'read_only: false')],
    ['cap_drop', (c) => c.replace(/cap_drop:[\s\S]*?- ALL/, 'cap_drop: []')],
    ['no-new-privileges', (c) => c.replace(/no-new-privileges:true/, 'label=disable')],
    ['log rotation', (c) => c.replace(/max-size:.*/, 'max-size: "0"')],
    ['tmpfs tmp', (c) => c.replace(/- \/tmp[^\n]*/, '- /var/tmp')],
  ]) {
    const r = validateDeployConfig({ ...base, compose: mutate(base.compose) });
    assert.equal(r.ok, false, `${label} removal must fail validation`);
  }
});

test('secret shapes hidden in compose are refused', () => {
  const base = files();
  for (const line of [
    '      PAYSTACK_SECRET_KEY: "${PAYSTACK_SECRET_KEY:-sk_test_hardcodedvalue}"',
    '      DATABASE_URL: "postgres://user:hardcodedpass@host/db"',
    '      CLERK_SECRET_KEY: ${CLERK_SECRET_KEY:-hardcodedvalue}',
  ]) {
    const compose = base.compose.replace('      GOAT_ENV: "staging"', `      GOAT_ENV: "staging"\n${line}`);
    assert.equal(validateDeployConfig({ ...base, compose }).ok, false, line);
  }
  // Plain pass-through interpolation with no default stays allowed.
  const ok = base.compose.replace('      GOAT_ENV: "staging"',
    '      GOAT_ENV: "staging"\n      PAYSTACK_SECRET_KEY: "${PAYSTACK_SECRET_KEY}"');
  assert.equal(validateDeployConfig({ ...base, compose: ok }).ok, true);
});

test('dockerignore keeps nested env files out of the build context', () => {
  const base = files();
  const lines = base.dockerignore.split(/\r?\n/);
  assert.ok(lines.includes('**/.env'), 'nested .env excluded');
  assert.ok(lines.includes('**/.env.*'), 'nested .env variants excluded');
  const stripped = lines.filter((l) => !l.startsWith('**/.env')).join('\n');
  assert.equal(validateDeployConfig({ ...base, dockerignore: stripped }).ok, false);
});
