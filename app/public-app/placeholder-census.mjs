// Placeholder census: counts placeholder success sites in app production
// code. A placeholder success site returns a success shape for code that
// is not configured, so a caller branching on ok, queued, tracked or
// captured reads nothing happening as something done. Honesty slices fix
// one vendor at a time. This census freezes every current site by file
// and count, fails on a new site by name, and fails on a removed site
// until the frozen list shrinks in the same change. The list only
// shrinks. A line scan sees one-line shapes. A block scan also sees an
// object split across lines, where ok true and the placeholder mode sit
// apart, so formatting alone cannot hide a site. A nested scan also
// sees the split across an envelope object, ok true outside with the
// placeholder mode inside result or detail, or the reverse, so nesting
// alone cannot hide a site either. Named limits remain: prose-only
// placeholder wording in a note field, splits under non-envelope keys,
// and shapes built by spreading or variables are not seen, and a brace
// inside a regex literal can
// confuse block matching in that file. A clean census is not proof no placeholder
// success exists.
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

// Frozen at origin main ffaef12f, 28 December 2026, 23 sites. Lane
// 4558 removed the 12 vendors.mjs sites, lane 4575 removed the 3
// neon-client sites, lane 4581 removed the 3 payments sites and
// lane 4588 removed the last 5, leaving none. Any new placeholder
// success site fails by name against this empty list.
export const PLACEHOLDER_CENSUS = Object.freeze({});

const SITE_PATTERNS = [
  // Placeholder helper definition or call. The helper returns ok true,
  // so every call site is a success shape whatever the detail says.
  /\bplaceholder\s*\(/,
  // ok true beside the word placeholder or a mock mode on one line.
  // The wording varies: a placeholder mode, a placeholder checkout
  // address, a placeholder auth label. All read as success.
  /\bok\s*:\s*true\b.*placeholder/i,
  /\bok\s*:\s*true\b.*\bmode\s*:\s*['"]mock['"]/,
  // A mock verify reading as a successful payment.
  /\bstatus\s*:\s*['"]success['"].*\bmode\s*:\s*['"]mock['"]/,
  // Queued true beside the word placeholder, with no ok field at all.
  /\bqueued\s*:\s*true\b.*placeholder/i,
];

// Placeholder evidence inside a multiline block must be a field shape,
// not a word in a sentence. A note saying real records sit beside local
// placeholder items is prose about honest data, not a placeholder mode.
const BLOCK_PLACEHOLDER = new RegExp([
  String.raw`\b(?:mode|source|status|kind|auth|provider)\s*:\s*['"][^'"]*placeholder[^'"]*['"]`,
  String.raw`\b(?:hostedCheckoutUrl|checkoutUrl|url)\s*:\s*['"][^'"]*placeholder[^'"]*['"]`,
  String.raw`\bplaceholder\s*:\s*true\b`,
].join('|'), 'i');
const BLOCK_OK = /\bok\s*:\s*true\b/;
const BLOCK_QUEUED = /\bqueued\s*:\s*true\b/;
const BLOCK_MOCK = /\bmode\s*:\s*['"]mock['"]/;
const BLOCK_SUCCESS = /\bstatus\s*:\s*['"]success['"]/;
const BLOCK_SENT_FALSE = /\bsent\s*:\s*false\b/;

function isProductionFile(name) {
  return /\.(?:mjs|js)$/.test(name)
    && !name.includes('.test.')
    && name !== 'placeholder-census.mjs';
}

// Returns every brace block in text as start and end offsets. Braces
// inside strings and comments do not open or close a block, so prose
// naming a brace cannot split an object. Template literals are read as
// one string, so a brace inside a template expression is not counted.
function braceBlocks(text) {
  const blocks = [];
  const stack = [];
  let mode = null;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const next = text[i + 1] ?? '';
    if (mode === 'line') {
      if (ch === '\n') mode = null;
    } else if (mode === 'block') {
      if (ch === '*' && next === '/') { mode = null; i += 1; }
    } else if (mode === "'" || mode === '"' || mode === '`') {
      if (ch === '\\') i += 1;
      else if (ch === mode) mode = null;
      else if (mode !== '`' && ch === '\n') mode = null;
    } else if (ch === '/' && next === '/') { mode = 'line'; i += 1; }
    else if (ch === '/' && next === '*') { mode = 'block'; i += 1; }
    else if (ch === "'" || ch === '"' || ch === '`') mode = ch;
    else if (ch === '{') stack.push(i);
    else if (ch === '}' && stack.length > 0) blocks.push([stack.pop(), i]);
  }
  return blocks;
}

// Envelope keys carry the outcome of the call itself, so success and
// placeholder evidence split between a parent object and a direct
// envelope child still describe one placeholder success. A nested
// record under any other key is data the call returned, and stays
// honest beside an outer ok true.
const ENVELOPE_KEY = /\b(?:result|detail|details|data|meta|outcome|response|payload)\s*:\s*$/;

// Counts multiline placeholder success blocks in one file. Innermost
// blocks count on their own fields. A parent block counts on its own
// fields plus its direct envelope children, so a shape split across
// the envelope counts once, and a parent holding the whole shape
// beside a nested object counts too. A counted block suppresses its
// ancestors, so no site counts twice. Single-line blocks are left to
// the line scan. Field order inside a block does not matter.
function countMultilineSites(text) {
  const blocks = braceBlocks(text)
    .sort((a, b) => (a[1] - a[0]) - (b[1] - b[0]));
  const counted = [];
  let sites = 0;
  for (const [start, end] of blocks) {
    const block = text.slice(start, end + 1);
    if (!block.includes('\n')) continue;
    if (counted.some(([cs, ce]) => cs > start && ce < end)) continue;
    const children = blocks.filter(([cs, ce]) => cs > start && ce < end
      && !blocks.some(([os, oe]) => os > start && oe < end && os < cs && ce < oe));
    // Own fields are the block with every direct child blanked out, so
    // evidence inside a nested record never leaks into the parent.
    let own = '';
    let cursor = start;
    for (const [cs, ce] of children.sort((a, b) => a[0] - b[0])) {
      own += text.slice(cursor, cs);
      // Fold an envelope child body into the parent evidence, drop a
      // non-envelope child body so nested records stay honest data.
      const key = own.match(ENVELOPE_KEY);
      own += key ? `\n${text.slice(cs, ce + 1)}\n` : ' ';
      cursor = ce + 1;
    }
    own += text.slice(cursor, end + 1);
    const queued = BLOCK_QUEUED.test(own);
    const placeholder = BLOCK_PLACEHOLDER.test(own);
    const hit = (BLOCK_OK.test(own) && (placeholder || BLOCK_MOCK.test(own)))
      || (queued && placeholder)
      || (BLOCK_SUCCESS.test(own) && BLOCK_MOCK.test(own));
    if (!hit) continue;
    // Queued true counts even with sent false, because queued still
    // reads as accepted. Any other sent false shape is honest.
    if (!queued && BLOCK_SENT_FALSE.test(own)) continue;
    // A mock success guarded by the explicit local mock opt-in is a
    // configured local mode, not a placeholder. The guard usually sits
    // in the statement just before the object, so read a short window
    // before the block as well as the block itself.
    const before = text.slice(Math.max(0, start - 80), start);
    const guardWindow = before.slice(before.lastIndexOf(';') + 1);
    if (/\blocalMock\(\)/.test(guardWindow) || /\blocalMock\(\)/.test(block)) continue;
    counted.push([start, end]);
    sites += 1;
  }
  return sites;
}

function walk(dir, root, counts) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (entry.name !== 'node_modules' && entry.name !== 'test') {
        walk(join(dir, entry.name), root, counts);
      }
    } else if (isProductionFile(entry.name)) {
      const path = join(dir, entry.name);
      let sites = 0;
      const text = readFileSync(path, 'utf8');
      // Placeholder calls count only while the file defines the
      // helper returning ok true. Once the helper returns ok false
      // with a named reason, its call sites are honest shapes. The
      // helper definition may itself be split across lines.
      const helperSuccess = /\bplaceholder\s*=[^;]{0,200}?\bok\s*:\s*true\b/.test(text);
      for (const line of text.split('\n')) {
        // Full-line comments name the shape, they do not return it.
        if (line.trimStart().startsWith('//')) continue;
        // Queued true beside placeholder counts even with sent false,
        // because queued still reads as accepted. Any other sent false
        // line is honest however ok reads beside it.
        const queued = SITE_PATTERNS[4].test(line);
        if (!queued && /\bsent\s*:\s*false\b/.test(line)) continue;
        const patterns = helperSuccess ? SITE_PATTERNS : SITE_PATTERNS.slice(1);
        // A mock success guarded on the same line by the explicit
        // local mock opt-in is a configured local mode, not a
        // placeholder. An unguarded mock success still counts.
        const guardedMock = /\blocalMock\(\)/.test(line);
        if (!guardedMock && (queued || patterns.some((pattern) => pattern.test(line)))) sites += 1;
      }
      sites += countMultilineSites(text);
      if (sites > 0) counts[relative(root, path).split(sep).join('/')] = sites;
    }
  }
}

// Counts placeholder success sites under rootDir, by file path relative
// to rootDir with forward slashes. Files with no site are absent.
export function scanPlaceholderSuccess(rootDir) {
  const counts = {};
  walk(rootDir, rootDir, counts);
  return Object.fromEntries(Object.entries(counts).sort(([a], [b]) => a.localeCompare(b)));
}

// Compares a fresh scan with the frozen census. Added names files whose
// count grew past the frozen count. Removed names files whose count
// fell below it, so progress must shrink the list to pass.
export function comparePlaceholderCensus(actual, frozen) {
  const added = [];
  const removed = [];
  for (const file of new Set([...Object.keys(actual), ...Object.keys(frozen)])) {
    const now = actual[file] ?? 0;
    const was = frozen[file] ?? 0;
    if (now > was) added.push(file);
    if (now < was) removed.push(file);
  }
  return { added: added.sort(), removed: removed.sort() };
}
