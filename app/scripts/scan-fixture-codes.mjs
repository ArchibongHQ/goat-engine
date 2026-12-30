// Guard: real booking codes must never be committed in fixtures, tests
// or READMEs. A real-looking code is a standalone 6 character uppercase
// letter and digit mix. Synthetic TESTnn codes, the ABC123 demo code and
// hash names are allowed. Hits report file and line only, never the code,
// so the guard cannot leak what it bans. History is not rewritten here;
// this stops the next leak, it does not clean old commits.
import { lstatSync, readdirSync, readFileSync } from 'node:fs';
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

// The two Oracle-native ladder category identifiers end in a
// six-character suffix that matches the code shape. They are
// published category names, not booking codes, and renaming them
// would break category identity. The allowance is exact and
// contextual: only the suffix of the full LADDER_ identifier with
// non-identifier boundaries on both sides is allowed, so the same
// token standing alone, prefixed, suffixed or wrapped in
// underscores still fails.
const CATEGORY_SUFFIX = new Set(['OVER15', 'OVER25']);
const isCategorySuffix = (line, m) => {
  if (!CATEGORY_SUFFIX.has(m[0])) return false;
  const before = line.slice(0, m.index);
  if (!before.endsWith('LADDER_')) return false;
  const prefix = before.slice(0, -'LADDER_'.length);
  if (prefix && /[A-Za-z0-9_]$/.test(prefix)) return false;
  const after = line[m.index + m[0].length];
  return after === undefined || !/[A-Za-z0-9_]/.test(after);
};

export function findBookingCodes(text) {
  const hits = [];
  text.split('\n').forEach((line, i) => {
    const clean = normalize(line);
    for (const m of clean.matchAll(CODE)) {
      if (!ALLOWED.test(m[0]) && !isCategorySuffix(clean, m)) hits.push({ line: i + 1 });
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

// Every text surface a fixture can hide in, case-insensitive, plus an
// extensionless README. A file outside this list in scope is not
// silently passed over as clean; it simply is not a text fixture.
const TEXT_EXT = /\.(js|mjs|cjs|json|md|txt|yml|yaml|ts|mts|tsx|jsx|html|csv|xml|css|svg|sh|py|toml)$/i;
const isTextFile = (name) => name.startsWith('README') || TEXT_EXT.test(name);

export function scanApp(root) {
  const hits = [];
  let scanned = 0;
  const walk = (dir) => {
    for (const e of readdirSync(dir)) {
      if (e === 'node_modules' || e === '.git') continue;
      const p = join(dir, e);
      const st = lstatSync(p);
      // A symlink can point outside the tree or loop back into it.
      // Refuse it outright instead of following or skipping it.
      if (st.isSymbolicLink()) throw new Error(`fixture-code-scan: refusing symlink ${relative(root, p)}`);
      if (st.isDirectory()) walk(p);
      else if (isTextFile(e) && inScope(root, p)) {
        scanned += 1;
        for (const h of findBookingCodes(readFileSync(p, 'utf8'))) hits.push({ file: p, line: h.line });
      }
    }
  };
  walk(root);
  // Zero files judged is a broken or empty tree, never a clean one.
  if (scanned === 0) throw new Error('fixture-code-scan: no in-scope files scanned, refusing to report clean');
  return hits;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length > 2) {
    console.error('usage: node app/scripts/scan-fixture-codes.mjs');
    process.exit(2);
  }
  const root = new URL('..', import.meta.url).pathname;
  const hits = scanApp(root);
  for (const h of hits) console.error(`fixture-code-scan: ${relative(root, h.file)}:${h.line} real-looking booking code (value withheld)`);
  if (hits.length) process.exit(1);
  console.log('fixture-code-scan: clean (fixtures, tests, READMEs, board-product)');
}
