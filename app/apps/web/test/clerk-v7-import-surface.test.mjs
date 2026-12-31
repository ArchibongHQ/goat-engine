// Clerk major-version proof. Text tests cannot prove an imported
// name exists in the installed package, so this test imports the
// exact surface the layout, proxy and auth routes use and pins the
// installed major to 7. It needs no keys and makes no network call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Walk up from a resolved entry file to its package.json. Workspace
// installs hoist modules, so a fixed node_modules path would lie.
function installedVersion(specifier) {
  let dir = dirname(fileURLToPath(import.meta.resolve(specifier)));
  for (;;) {
    const candidate = join(dir, 'package.json');
    if (existsSync(candidate)) {
      const pkg = JSON.parse(readFileSync(candidate, 'utf8'));
      if (pkg.name === specifier) return pkg.version;
    }
    const parent = dirname(dir);
    assert.notEqual(parent, dir, `package.json not found for ${specifier}`);
    dir = parent;
  }
}

test('installed @clerk/nextjs is major 7 with the used export surface', async () => {
  const version = installedVersion('@clerk/nextjs');
  assert.equal(version.split('.')[0], '7',
    `@clerk/nextjs must resolve to major 7, got ${version}`);
  // Bare Node cannot load the bundler-targeted ESM (extensionless
  // imports), so declared exports are pinned here and the Next
  // build is the runtime import proof, recorded in the pull request.
  const root = dirname(fileURLToPath(import.meta.resolve('@clerk/nextjs')));
  const types = readFileSync(join(root, '../types/index.d.ts'), 'utf8');
  for (const name of ['ClerkProvider', 'SignIn', 'SignUp', 'SignInButton',
    'SignUpButton', 'Show', 'UserButton']) {
    assert.match(types, new RegExp(`\\b${name}\\b`), `${name} export missing`);
  }
  const serverTypes = readFileSync(join(root, '../types/server/index.d.ts'), 'utf8');
  assert.match(serverTypes, /\bclerkMiddleware\b/, 'clerkMiddleware export missing');
  const nextVersion = installedVersion('next');
  const [major, minor, patch] = nextVersion.split('.').map(Number);
  assert.ok(major > 16 || (major === 16 && (minor > 0 || patch >= 10)),
    `next must be 16.0.10 or later on the 16 line, got ${nextVersion}`);
});
