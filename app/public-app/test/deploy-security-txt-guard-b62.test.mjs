// B62 (Q101): a public deploy must be refused while security.txt
// still carries the placeholder contact. Local beta stays allowed,
// and says so. The mailbox itself is not invented here: a real
// monitored mailbox needs the bought domain, which is a later step.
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
const shipped = read('app/public-app/.well-known/security.txt');
const real = 'Contact: mailto:security@company-domain.org\n'
  + 'Expires: 2027-06-17T00:00:00.000Z\nPreferred-Languages: en\n';

test('B62 public targets refuse the shipped placeholder contact', () => {
  assert.match(shipped, /security@example\.invalid/);
  for (const target of ['public', 'production', 'staging']) {
    const r = validateDeployConfig({ ...good, target, securityTxt: shipped });
    assert.equal(r.ok, false, target);
    assert.ok(r.problems.some((p) => /security\.txt/.test(p)
      && /placeholder|example\.invalid/.test(p)
      && /real monitored mailbox/.test(p)), `${target}: ${r.problems.join('; ')}`);
  }
});

test('B62 public target refuses missing, contactless and example contacts', () => {
  for (const securityTxt of [
    undefined,
    '',
    'Expires: 2027-06-17T00:00:00.000Z\n',
    'Contact: https://company-domain.org/security\n',
    'Contact: mailto:security@example.com\n',
    'Contact: mailto:security@mail.example.invalid\n',
    'Contact: mailto:placeholder@company-domain.org\n',
    '# Placeholder contact\nContact: mailto:security@company-domain.org\n',
  ]) {
    const r = validateDeployConfig({ ...good, target: 'public', securityTxt });
    assert.equal(r.ok, false, JSON.stringify(securityTxt));
    assert.ok(r.problems.some((p) => /security\.txt/.test(p)),
      JSON.stringify(securityTxt));
  }
});

test('B62 public target accepts a real shaped mailbox, local beta keeps placeholder', () => {
  assert.deepEqual(
    validateDeployConfig({ ...good, target: 'public', securityTxt: real }),
    { ok: true, problems: [] });
  assert.deepEqual(
    validateDeployConfig({ ...good, target: 'local-beta', securityTxt: shipped }),
    { ok: true, problems: [] });
  // Shape only callers that name no target keep the old contract.
  assert.deepEqual(validateDeployConfig(good), { ok: true, problems: [] });
});

test('B62 unknown target fails closed instead of guessing local', () => {
  const r = validateDeployConfig({ ...good, target: 'prod-ish', securityTxt: shipped });
  assert.equal(r.ok, false);
  assert.ok(r.problems.some((p) => /target/.test(p)), r.problems.join('; '));
});

test('B62 validator CLI defaults to public, local beta is labelled', () => {
  const cli = join(root, 'deploy/validate-config.mjs');
  const pub = spawnSync(process.execPath, [cli], { encoding: 'utf8' });
  assert.equal(pub.status, 1, pub.stdout + pub.stderr);
  assert.match(pub.stdout, /security\.txt/);
  assert.match(pub.stdout, /real monitored mailbox/);
  const local = spawnSync(process.execPath, [cli, '--local-beta'], { encoding: 'utf8' });
  assert.equal(local.status, 0, local.stdout + local.stderr);
  assert.match(local.stdout, /local-beta/);
  assert.match(local.stdout, /not a public deploy/i);
  const bad = spawnSync(process.execPath, [cli, '--target=prod-ish'], { encoding: 'utf8' });
  assert.equal(bad.status, 2, bad.stdout + bad.stderr);
});
