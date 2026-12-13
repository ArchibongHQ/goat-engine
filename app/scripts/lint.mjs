// Zero-dependency lint subset: secret-shaped strings and forbidden terms.
// Full ESLint runs once dependencies land (see eslint.config.mjs).
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
const bad = [/sk-[A-Za-z0-9]{20,}/, /-----BEGIN (RSA |EC )?PRIVATE KEY-----/, new RegExp('\\b' + 'jar' + 'vis\\b', 'i')];
let fail = 0;
const walk = (d) => { for (const e of readdirSync(d)) { const p = join(d, e);
  if (statSync(p).isDirectory()) { if (e !== 'node_modules') walk(p); }
  else if (/\.(js|mjs|json|md|yml)$/.test(e)) { const t = readFileSync(p, 'utf8');
    for (const re of bad) if (re.test(t)) { console.error(`lint: ${p} matches ${re}`); fail = 1; } } } };
walk(new URL('..', import.meta.url).pathname);
process.exit(fail);
