// Q89 static accessibility gate. Runs the band-tested checks in
// app/qqueue/ux-eng-legal/src/wcag-gate.mjs over every public page
// plus the design tokens, and fails on critical or serious findings.
// Static checks only. This is not a full WCAG 2.2 AA pass: axe in a
// browser, VoiceOver, TalkBack and a phone check are still owed, and
// they plug into the same { pass, blocking } verdict shape.
import { readFileSync, readdirSync } from 'node:fs';
import { join, resolve, sep } from 'node:path';
import { auditHtml, auditTokens, gate } from '../app/qqueue/ux-eng-legal/src/wcag-gate.mjs';

export function publicPages(root) {
  const home = readdirSync(join(root, 'app/web-home'))
    .filter((f) => f.endsWith('.html'))
    .sort()
    .map((f) => `app/web-home/${f}`);
  return ['app/public-app/index.html', ...home];
}

export function auditPages(root, pages = publicPages(root)) {
  const base = resolve(root);
  const violations = [];
  for (const page of pages) {
    const path = resolve(base, page);
    if (path !== base && !path.startsWith(base + sep)) {
      throw new Error(`page path outside the repo root: ${page}`);
    }
    for (const v of auditHtml(readFileSync(path, 'utf8'))) violations.push({ page, ...v });
  }
  for (const v of auditTokens()) violations.push({ page: 'design tokens', ...v });
  return violations;
}

function main() {
  const root = new URL('..', import.meta.url).pathname;
  const pages = process.argv.slice(2);
  let verdict;
  try {
    verdict = gate(auditPages(root, pages.length ? pages : undefined));
  } catch (err) {
    console.error(`Q89 FAIL: gate could not run: ${err.message}`);
    process.exit(1);
  }
  if (!verdict.pass) {
    for (const v of verdict.blocking) {
      console.error(`Q89 FAIL: ${v.page} ${v.severity} ${v.rule}: ${v.detail}`);
    }
    process.exit(1);
  }
  const count = pages.length || publicPages(root).length;
  console.log(`Q89 ok: static accessibility gate passed on ${count} public page(s) plus design tokens, no critical or serious findings. Static checks only, not a full WCAG 2.2 AA pass: axe in a browser plus VoiceOver, TalkBack and phone checks still owed.`);
}

if (import.meta.url === `file://${process.argv[1]}`) main();
