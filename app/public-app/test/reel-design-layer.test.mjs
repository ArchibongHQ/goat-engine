import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const home = readFileSync(new URL('../../web-home/index.html', import.meta.url), 'utf8');
const appJs = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
const appHtml = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const appCss = readFileSync(new URL('../app.css', import.meta.url), 'utf8');

test('reel Batch A website patterns present, hero phone untouched', () => {
  for (const marker of ['Spotlight blueprint', 'Split flap Code Hub', 'Skeleton Code Hub', 'Button progress trial', 'FAQ search expand', 'reel-reveal-btn', 'flap-char', 'faq-search']) assert.ok(home.includes(marker), marker);
  assert.ok(home.includes('id="phonePause"'));
  assert.ok(!home.includes('infinite zoom'));
});
test('reel Batch B and C website patterns present with pause and reduced motion', () => {
  for (const marker of ['Toggle squash pause', 'Particle decisive D', 'Dither challenge', 'Velocity tilt testimonials', 'prefers-reduced-motion', 'site-motion-paused']) assert.ok(home.includes(marker), marker);
});
test('reel app patterns: skeleton, progress, hold, saved fill', () => {
  assert.ok(appCss.includes('.skeleton'));
  assert.ok(appCss.includes('button.busy'));
  assert.ok(appCss.includes('.save-slip'));
  assert.ok(appJs.includes('data-save-slip'));
  assert.ok(appJs.includes('Hold to confirm'));
  assert.equal((appHtml.match(/data-hold=/g) || []).length, 4);
  assert.ok(!appHtml.includes('data-hold="900" data-action="dashAction" data-arg="/api/dashboard/cancel"'));
});
