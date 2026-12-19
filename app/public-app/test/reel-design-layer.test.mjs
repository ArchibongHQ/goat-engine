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
  for (const marker of ['Toggle squash pause', 'Particle decisive D', 'Dither challenge', 'prefers-reduced-motion', 'site-motion-paused']) assert.ok(home.includes(marker), marker);
  // Owner order 19 Dec 2026: testimonial tab and cards removed
  // from the homepage for now. They stay removed until he says
  // they return, so absence is the assertion, not presence.
  assert.ok(!/testimonial/i.test(home), 'testimonials stay off the homepage');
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

test('reel gap fix: exploded view, tab pill, hub search, bookie origin menu', () => {
  for (const marker of [
    'reel-explode-btn', 'Explode the slip', 'Assemble the slip', 'reel-exploded',
    'reel-tab-pill', 'reel-pill-ready', 'movePill', 'ArrowRight',
    'reel-search-toggle', 'Search codes', 'reel-search-expand', "aria-controls','hubSearch'",
    'reel-bookie-btn', 'Choose a bookie', 'reel-bookie-menu', 'reel-bookie-hit',
    "aria-haspopup','menu'", 'Conversion refused, no link offered',
  ]) assert.ok(home.includes(marker), marker);
  assert.ok(home.includes('#2E96' + 'FF')); // split so fixture scan does not read the colour as a booking code
});

test('reel gap fix: before and after drag is wired, not just styled', () => {
  assert.ok(home.includes('id="baPanel"'));
  assert.ok(home.includes('ba-range'));
  assert.ok(home.includes("range.addEventListener('input'"));
  assert.ok(home.includes('fromX(e.clientX)'));
  assert.ok(home.includes('ba.addEventListener(\'pointerdown\''));
});

test('reel gap fix: mobile header and pause pill cannot clip or cover text', () => {
  assert.ok(home.includes('@media(max-width:360px)'));
  assert.ok(home.includes('.nav-in{gap:5px;padding:0 8px}'));
  assert.ok(home.includes('.nav-cta{flex:none;white-space:nowrap}') || home.includes('.menu-btn,.theme-toggle,.nav-cta{flex:none;white-space:nowrap}'));
  assert.ok(home.includes('env(safe-area-inset-bottom'));
  // Pause controls sit in reserved layout space now (position
  // static), so no fixed pill can cover page end text and the
  // old 76px body padding is gone. Safe area padding remains.
  assert.ok(home.includes('.motion-pause-btn{position:static'));
  assert.ok(home.includes('padding-bottom:max(env(safe-area-inset-bottom,0px),var(--bottom-padding,0px))'));
  assert.ok(home.includes('.hero{padding-bottom:96px}'));
  assert.ok(!home.includes('\u2014'), 'em dash ban on home page');
});
