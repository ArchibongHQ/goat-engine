// Census ratchet tests. The wired list must equal the renderTemplate
// names actually present in the public app server, so wiring a template
// without shrinking the unwired list in the same change fails here, and
// removing a caller without recording the template as unwired fails too.
import { test } from 'node:test';
import assert from 'node:assert';
import { readFileSync } from 'node:fs';
import { TEMPLATE_REGISTRY } from '../src/email.js';
import { WIRED_TEMPLATES, UNWIRED_TEMPLATES, templateCensus } from '../src/template-census.js';

test('census covers every registry template exactly once', () => {
  const census = templateCensus();
  assert.equal(census.total, Object.keys(TEMPLATE_REGISTRY).length);
  assert.equal(census.wiredCount + census.unwiredCount, census.total);
  assert.deepEqual([...census.wired, ...census.unwired].sort(), Object.keys(TEMPLATE_REGISTRY).sort());
  assert(Object.isFrozen(WIRED_TEMPLATES));
  assert(Object.isFrozen(UNWIRED_TEMPLATES));
});

// Test-change-reason, lane 4622: support_ack gained a real sender
// caller in the public app server, so the frozen unwired list shrinks
// from six to five in the same change, as the census ratchet requires.
test('unwired list is the frozen five, each with its registry event', () => {
  assert.deepEqual(Object.keys(UNWIRED_TEMPLATES).sort(), [
    'account_deleted',
    'export_ready',
    'legal_notice',
    'self_exclusion_confirmed',
    'support_reply',
  ]);
  for (const [name, event] of Object.entries(UNWIRED_TEMPLATES)) {
    assert.equal(event, TEMPLATE_REGISTRY[name].event, name);
    assert.equal(TEMPLATE_REGISTRY[name].carriesCode, false, name);
  }
});

test('wired list equals renderTemplate callers in the public app server', () => {
  const server = readFileSync(new URL('../../public-app/server.mjs', import.meta.url), 'utf8');
  const rendered = [...server.matchAll(/renderTemplate\('([a-z_]+)'/g)].map((m) => m[1]);
  assert.deepEqual([...new Set(rendered)].sort(), [...WIRED_TEMPLATES].sort());
  for (const name of Object.keys(UNWIRED_TEMPLATES)) {
    assert(!rendered.includes(name), `${name} gained a caller; shrink the unwired list in the same change`);
  }
});

test('trial code never rides email, wired or not', () => {
  assert.equal(TEMPLATE_REGISTRY.trial_started.carriesCode, false);
  assert.match(TEMPLATE_REGISTRY.trial_started.purpose, /dashboard/);
  assert(WIRED_TEMPLATES.includes('trial_started'));
});
