// Guard: real booking codes must never be committed in fixtures, tests
// or READMEs. A real-looking code is a standalone 6 character uppercase
// letter and digit mix. Synthetic TESTnn codes, the ABC123 demo code and
// hash names are allowed. Hits report file and line only, never the code,
// so the guard cannot leak what it bans. History is not rewritten here;
// this stops the next leak, it does not clean old commits.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { pathToFileURL } from 'node:url';

// Underscore is a wrapper, not a boundary: slip_CODE_today still leaks.
// A split code (three chars, separator, three chars) counts only when both halves mix letters
// and digits, which keeps queue ids and dates out.
const CODE = /(?<![A-Z0-9])(?=[A-Z0-9]{6}(?![A-Z0-9]))(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*[0-9])[A-Z0-9]{6}/g;
const SPLIT = /(?<![A-Z0-9_])([A-Z0-9]{3})[-. _]([A-Z0-9]{3})(?![A-Z0-9_])/g;
const ALLOWED = /^(TEST[0-9]{2}|ABC123|SHA256|SHA512)$/;
const mixed = (s) => /[A-Z]/.test(s) && /[0-9]/.test(s);

// Undo the cheap encodings before scanning: zero-width joiners and
// numeric HTML entities. The code value itself is never reported.
const normalize = (line) => line
  .replace(/[\u200b-\u200d\ufeff]/g, '')
  .replace(/&#(x[0-9a-fA-F]+|[0-9]+);/g, (_, n) =>
    String.fromCodePoint(n[0] === 'x' ? parseInt(n.slice(1), 16) : Number(n)));

export function findBookingCodes(text) {
  const hits = [];
  text.split('\n').forEach((line, i) => {
    const clean = normalize(line);
    for (const m of clean.matchAll(CODE)) {
      if (!ALLOWED.test(m[0])) hits.push({ line: i + 1 });
    }
    for (const m of clean.matchAll(SPLIT)) {
      if (mixed(m[1]) && mixed(m[2]) && !ALLOWED.test(m[1] + m[2])) hits.push({ line: i + 1 });
    }
  });
  return hits;
}

const inScope = (root, file) => {
  const parts = relative(root, file).split(sep);
  return parts.includes('fixtures') || parts[0] === 'tests'
    || (parts[0] === 'public-app' && parts.includes('test'))
    || parts[0] === 'board-product' || parts.at(-1).startsWith('README');
};

export function scanApp(root) {
  const hits = [];
  const walk = (dir) => {
    for (const e of readdirSync(dir)) {
      if (e === 'node_modules') continue;
      const p = join(dir, e);
      if (statSync(p).isDirectory()) walk(p);
      else if (/\.(js|mjs|json|md|txt|yml|yaml|ts|tsx|jsx|html|csv|xml)$/.test(e) && inScope(root, p)) {
        for (const h of findBookingCodes(readFileSync(p, 'utf8'))) hits.push({ file: p, line: h.line });
      }
    }
  };
  walk(root);
  return hits;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const root = new URL('..', import.meta.url).pathname;
  const hits = scanApp(root);
  for (const h of hits) console.error(`fixture-code-scan: ${relative(root, h.file)}:${h.line} real-looking booking code (value withheld)`);
  if (hits.length) process.exit(1);
  console.log('fixture-code-scan: clean (fixtures, tests, READMEs, board-product)');
}
