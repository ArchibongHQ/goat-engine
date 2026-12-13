// Syntax/typecheck gate until TypeScript deps land: node --check every source
// file. tsconfig.json is the contract; tsc joins CI with first TS slice (ADR-0001).
import { readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
const root = new URL('..', import.meta.url).pathname;
const walk = (d) => { for (const e of readdirSync(d)) { const p = join(d, e);
  if (statSync(p).isDirectory()) { if (e !== 'node_modules') walk(p); }
  else if (/\.(js|mjs)$/.test(e)) execFileSync(process.execPath, ['--check', p], { stdio: 'inherit' }); } };
walk(root);
console.log('typecheck: all sources parse (tsc pending TS deps, ADR-0001)');
