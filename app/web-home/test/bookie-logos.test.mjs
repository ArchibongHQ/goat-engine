import {readFileSync, existsSync} from 'node:fs';
import assert from 'node:assert';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
// Sameness rule (Peter, 19 Dec 2026): repo, Space, public link and zip
// must be the same site. Bookie logos are intentional text wordmarks,
// so no copy may request a logo asset file that another copy lacks.
const referenced = [...html.matchAll(/assets\/([a-z0-9-]+-logo\.png)/g)].map(m => m[1]);
const missing = referenced.filter(f => !existsSync(new URL('../assets/' + f, import.meta.url)));
const checks = [
  ['no logo asset requests are constructed', !html.includes("assets/'+") && !html.includes('assets/" +')],
  ['every referenced logo asset exists in repo', missing.length === 0],
  ['wall renders text wordmarks directly', html.includes("el('span','text-logo '+b[1],b[0])")],
  ['hub badge renders text wordmark directly', html.includes("el('span','text-logo '+LOGOS[book],book)")],
  ['betano and premier bet wordmarks named', html.includes("'Betano','betano'") && html.includes("'Premier Bet','premier-bet'")],
  ['no banned dash', !html.includes('\u2014')],
];
let failed = 0;
for (const [name, ok] of checks) if (!ok) { failed++; console.log('FAIL', name); }
assert.equal(failed, 0, failed + ' bookie logo checks failed');
console.log('web-home bookie logo tests: ' + checks.length + '/' + checks.length + ' pass');
