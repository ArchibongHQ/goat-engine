// Zero-dependency lint subset: secret-shaped strings and forbidden
// terms. Full ESLint runs once dependencies land (see
// eslint.config.mjs). Fail closed (D17): a file type this gate does
// not know, a symlink, invalid UTF-8, an empty scan or extra CLI
// arguments are problems, never a clean pass. Findings name the
// file and pattern label only, never the matched value.
import { lstatSync, readdirSync, readFileSync } from 'node:fs';
import { extname, join, relative } from 'node:path';
import { pathToFileURL } from 'node:url';

const bad = [
  ['api-key', /\bsk-[A-Za-z0-9_-]{20,}\b/],
  ['private-key', /-----BEGIN [A-Z ]*PRIVATE KEY-----/],
  ['github-token', /\bgh[pousr]_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b/],
  ['aws-key', /\bAKIA[0-9A-Z]{16}\b/],
  ['slack-token', /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/],
  ['forbidden-term', new RegExp('\\b' + 'jar' + 'vis\\b', 'i')],
];
const textExt = new Set([
  '.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx', '.json', '.md', '.yml',
  '.yaml', '.html', '.css', '.svg', '.sql', '.txt', '.toml', '.sh',
  '.py', '.webmanifest', '.example', '.xml',
]);
const binaryExt = new Set([
  '.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.pdf',
  '.woff', '.woff2', '.ttf', '.zip', '.gz',
]);
const textName = new Set(['dockerfile', '.gitignore', '.nvmrc', '.env']);
const decoder = new TextDecoder('utf-8', { fatal: true });

export function scanLint(root) {
  const problems = [];
  let scanned = 0;
  const walk = (dir) => {
    let entries;
    try {
      entries = readdirSync(dir).sort();
    } catch {
      problems.push(`${relative(root, dir) || '.'}: unreadable directory`);
      return;
    }
    for (const e of entries) {
      // Test temp output is generated scratch, never shipped code.
      // The admin real records suite writes its disposable store
      // under .tmp-test, including writer lock files that are not
      // source and must not fail the secret and forbidden term gate.
      if (e === 'node_modules' || e === '__pycache__' || e === '.tmp-test') continue;
      const p = join(dir, e);
      const rel = relative(root, p);
      let st;
      try {
        st = lstatSync(p);
      } catch {
        problems.push(`${rel}: unreadable entry`);
        continue;
      }
      if (st.isSymbolicLink()) {
        problems.push(`${rel}: symlink not scanned, refused`);
      } else if (st.isDirectory()) {
        walk(p);
      } else if (!st.isFile()) {
        problems.push(`${rel}: not a regular file, refused`);
      } else {
        const ext = extname(e).toLowerCase();
        if (binaryExt.has(ext)) continue;
        if (!textExt.has(ext) && !textName.has(e.toLowerCase())
          && !e.toLowerCase().startsWith('.env.')) {
          problems.push(`${rel}: unknown file type, add it to the gate explicitly`);
          continue;
        }
        let text;
        try {
          text = decoder.decode(readFileSync(p));
        } catch {
          problems.push(`${rel}: not valid UTF-8 text`);
          continue;
        }
        scanned += 1;
        for (const [label, re] of bad) {
          if (re.test(text)) problems.push(`${rel}: matches ${label}`);
        }
      }
    }
  };
  walk(root);
  if (scanned === 0) problems.push('no files scanned, refusing a clean pass');
  return { ok: problems.length === 0, problems, scanned };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length > 2) {
    console.error('lint: takes no arguments');
    process.exit(1);
  }
  const root = new URL('..', import.meta.url).pathname;
  const r = scanLint(root);
  for (const p of r.problems) console.error(`lint: ${p}`);
  if (!r.ok) process.exit(1);
  console.log(`lint: ok scanned=${r.scanned}`);
}
