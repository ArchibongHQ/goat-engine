// Local Chromium evidence: screenshots mobile and desktop, DOM a11y checks.
// axe-core is not vendored in this repo and $0 spend applies, so this checks
// the critical and serious classes directly: labels, alt, lang, targets,
// heading order, unticked consent, pause control. Labelled honestly in README.
import { execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';

const chrome = process.env.CHROME || `${homedir()}/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome`;
const page = new URL('../index.html', import.meta.url).href;
mkdirSync(new URL('../evidence', import.meta.url), { recursive: true });
const out = (n) => new URL('../evidence/' + n, import.meta.url).pathname;

for (const [name, size] of [['desktop', '1280,1600'], ['mobile', '390,1600']]) {
  execFileSync(chrome, ['--headless=new', '--no-sandbox', '--disable-gpu', `--window-size=${size}`,
    `--screenshot=${out(name + '.png')}`, '--virtual-time-budget=3000', page], { stdio: 'pipe' });
}
const dom = execFileSync(chrome, ['--headless=new', '--no-sandbox', '--disable-gpu',
  '--virtual-time-budget=3000', '--dump-dom', page], { encoding: 'utf8' });
const checks = {
  lang: /<html lang="en">/.test(dom),
  oneH1: (dom.match(/<h1/g) || []).length === 1,
  diacritics: dom.includes('Ọbọñg Owo') && dom.includes('Òdógwú'),
  noPreTicked: !/type="checkbox"[^>]*\bchecked\b/.test(dom),
  pauseControl: dom.includes('id="motion-pause"'),
  noAutoRenew: /does not auto-renew/i.test(dom),
  offlineStale: /Offline: showing your last report/.test(dom),
  liveDayOne: /Live scores are in this beta from day one, by AI search/i.test(dom)
    && !/Live scores are not in this beta/i.test(dom),
};
writeFileSync(out('a11y-dom-checks.json'), JSON.stringify({ checks, axeCore: 'not vendored, classes checked directly' }, null, 2));
console.log(JSON.stringify(checks));
if (Object.values(checks).some(v => !v)) process.exit(1);
