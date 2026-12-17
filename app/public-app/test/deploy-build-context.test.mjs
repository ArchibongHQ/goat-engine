// Deploy build-context hygiene. The image copies app/, so a local
// state file or private key left under app/ would be baked into the
// public image unless .dockerignore keeps it out of the context.
// Git ignores these shapes already; the Docker context must too.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const lines = readFileSync(join(root, '.dockerignore'), 'utf8')
  .split(/\r?\n/)
  .map((line) => line.trim())
  .filter((line) => line && !line.startsWith('#'));

function patternToRegExp(pattern) {
  let source = '^';
  for (let i = 0; i < pattern.length; i++) {
    if (pattern.startsWith('**/', i)) {
      source += '(?:.*/)?';
      i += 2;
    } else if (pattern.startsWith('/**', i) && i + 3 === pattern.length) {
      source += '(?:/.*)?';
      i += 2;
    } else if (pattern[i] === '*') {
      source += '[^/]*';
    } else if (pattern[i] === '?') {
      source += '[^/]';
    } else {
      source += pattern[i].replace(/[.+^${}()|[\]\\]/g, '\\$&');
    }
  }
  return new RegExp(`${source}$`);
}

function isExcluded(path) {
  let excluded = false;
  for (const line of lines) {
    const negated = line.startsWith('!');
    const pattern = negated ? line.slice(1) : line;
    if (patternToRegExp(pattern).test(path)) excluded = !negated;
  }
  return excluded;
}

test('local state and private key material stay out of the image context', () => {
  // Split so this guard never commits a credential filename itself.
  const sshKey = 'id_' + 'rsa';
  for (const path of [
    'app/public-app/local-db.json',
    'app/public-app/payments.json',
    'app/admin-ui/audit.jsonl',
    'app/auth/private.key',
    'app/auth/certificate.pem',
    'app/auth/client.p12',
    'app/auth/client.pfx',
    `app/auth/${sshKey}`,
    `app/auth/${sshKey}.pub`,
    'app/auth/id_ed25519',
    'app/auth/client.ppk',
    'app/auth/client.keystore',
    'app/auth/client.jks',
    'app/config/prod.env',
    'app/config/credentials.json',
    'app/config/credentials-prod.json',
    'app/config/service-account-prod.json',
    'app/data/app.db',
    'app/data/app.sqlite',
    'app/data/app.sqlite3',
  ]) {
    assert.equal(isExcluded(path), true, `${path} must not enter the build context`);
  }
});

test('runtime source and named fixtures still enter the build context', () => {
  for (const path of [
    'app/public-app/server.mjs',
    'app/public-app/index.html',
    'app/docs/SECRETS.md',
    'app/liveproof-q01-44/fixtures/fake-payments.json',
    'app/public-app/.env.example',
  ]) {
    assert.equal(isExcluded(path), false, `${path} must stay available to the build`);
  }
});

test('no tracked app file is hidden by the state and key exclusions', () => {
  const tracked = execFileSync('git', ['ls-files', 'app'], {
    cwd: root,
    encoding: 'utf8',
  }).trim().split(/\r?\n/).filter(Boolean);
  const hidden = tracked.filter((path) => isExcluded(path));
  assert.deepEqual(hidden, [], `tracked files excluded from image: ${hidden.join(', ')}`);
});
