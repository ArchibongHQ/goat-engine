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
// alone cannot hide a site either. A spread scan also sees a same-file
// base object spread into the return, or joined by Object.assign, so
// splitting the shape across a variable cannot hide a site either. A
// mutation scan also sees fields assigned after the object exists, or
// a placeholder literal reassigned in before the completing mutation,
// so building the shape by assignment cannot hide a site either. An
// alias scan also follows a plain second name for the same object, so
// completing the shape through the alias, or spreading the alias of
// a remembered base, cannot hide a site either. A computed key that
// plainly names an outcome field, quoted, joined, template or held
// in a same-file name, is read as that field, so spelling the key
// indirectly cannot hide a site either. A helper scan also reads a
// same-file helper that writes outcome fields onto its parameter as
// those assignments at each call on a plain object name, so moving
// the completing assignment into a helper cannot hide a site either.
// A deletion scan also sees the sent false honesty blocker deleted
// after the literal, directly, through an alias or through a helper,
// so removing the blocker cannot hide a site either. An imported
// scan also follows a relative import inside the scan root, named,
// default, namespace or re-exported, so moving the placeholder base
// or the completing helper into another file cannot hide a site
// either. A dynamic scan also follows a relative dynamic import
// inside the scan root, destructured, as a namespace, through a
// promise variable, inside a then callback or as a parenthesized
// awaited member, so loading the placeholder half dynamically
// cannot hide a site either. A require scan also follows a relative
// CommonJS require inside the scan root, destructured, as a
// namespace, as a member or inline, with CommonJS export shapes in
// the defining file, so loading the placeholder half through
// CommonJS either. A plain quoted outcome key is read as that
// field, a unicode or hex escape spelling a letter is read as
// that letter, a placeholder value joined from plain string
// pieces or held in a template expression is read joined, a
// comment inside a template expression is blanked like any
// other comment, parentheses around an outcome value are
// stripped, and ok or queued written as a negation of a plain
// literal, in any plain
// number spelling, or of null, undefined, NaN or an empty array
// counts, so
// spelling the shape indirectly cannot hide a site either. Only this module own
// real path is excluded by identity, never a file that merely
// shares its name, a test-named file, a file under a test
// folder and a file under node_modules that a production file
// imports are scanned like production, and jsx, ts, tsx, mts
// and cts files scan beside js, in any extension case.
// Named limits remain: prose-only placeholder wording in a note field,
// splits under non-envelope keys, spreads of parameter or
// call-result values, a computed key built from a call, a parameter,
// an import or a template expression, a helper reached through a
// property other than an imported namespace or a variable holding
// it, or mutating through a nested call or a returned object, an
// alias passed through a function call or returned from one, a
// deletion that removes placeholder evidence from a shape another
// scan already counted, an import that escapes the scan root, and a
// computed dynamic import or require path, a nested member or
// bracket member destructure, a destructure default and a JSON
// require are not seen, an outcome field written as a getter or
// through defineProperty is not seen, a placeholder shape inside
// an html inline script or a json file is not seen, and a brace
// inside a regex literal can confuse block matching in that file.
// A negated void zero outcome, a double negation of an empty
// object, an outcome written as a Boolean call, a mode written
// with String.raw, and a tracked field written as a double
// negation of a hex number are not read either.
// Scan cost grows with nesting depth in a generated file, so a
// deeply nested file can slow the gate even though direct child
// lookup is indexed. A
// clean census is not proof no placeholder success exists.
import { readdirSync, readFileSync, realpathSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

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
  /\bok\s*:\s*(?:true|!0|!!1)\b.*placeholder/i,
  /\bok\s*:\s*(?:true|!0|!!1)\b.*\bmode\s*:\s*['"`]mock['"`]/,
  // A mock verify reading as a successful payment.
  /\bstatus\s*:\s*['"`]success['"`].*\bmode\s*:\s*['"`]mock['"`]/,
  // Queued true beside the word placeholder, with no ok field at all.
  /\bqueued\s*:\s*(?:true|!0|!!1)\b.*placeholder/i,
];

// Placeholder evidence inside a multiline block must be a field shape,
// not a word in a sentence. A note saying real records sit beside local
// placeholder items is prose about honest data, not a placeholder mode.
const BLOCK_PLACEHOLDER = new RegExp([
  String.raw`\b(?:mode|source|status|kind|auth|provider)\s*:\s*['\"\x60][^'\"\x60]*placeholder[^'\"\x60]*['\"\x60]`,
  String.raw`\b(?:hostedCheckoutUrl|checkoutUrl|url)\s*:\s*['\"\x60][^'\"\x60]*placeholder[^'\"\x60]*['\"\x60]`,
  String.raw`\bplaceholder\s*:\s*(?:true|!0|!!1)\b`,
].join('|'), 'i');
const BLOCK_OK = /\bok\s*:\s*(?:true|!0|!!1)\b/;
const BLOCK_QUEUED = /\bqueued\s*:\s*(?:true|!0|!!1)\b/;
const BLOCK_MOCK = /\bmode\s*:\s*['"`]mock['"`]/;
const BLOCK_SUCCESS = /\bstatus\s*:\s*['"`]success['"`]/;
const BLOCK_SENT_FALSE = /\bsent\s*:\s*(?:false|!1|!!0)\b/;

const PRODUCTION_EXTENSIONS = ['mjs', 'cjs', 'js', 'jsx', 'ts', 'tsx', 'mts', 'cts'];

function isProductionFile(name) {
  return new RegExp(`\\.(?:${PRODUCTION_EXTENSIONS.join('|')})$`, 'i').test(name)
    && !name.toLowerCase().includes('.test.');
}

// This module names the shapes it counts, so scanning itself would
// count its own patterns. Only its own real file is excluded, by
// device and inode so a hard link under another name is the same
// file. A different file that shares the name scans normally.
const OWN_FILE_KEY = (() => {
  try {
    const stat = statSync(fileURLToPath(import.meta.url));
    return `${stat.dev}:${stat.ino}`;
  } catch { return null; }
})();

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

// Own fields are the block with every direct child blanked out, so
// evidence inside a nested record never leaks into the parent. A
// direct envelope child body folds into the parent evidence, a
// non-envelope child body drops out so nested records stay honest.
// Direct children of every block, indexed once per block list, so
// evidence lookup stays near linear instead of rescanning every
// block for every block in a deeply nested file.
const childrenIndex = new WeakMap();
function directChildren(blocks, start, end) {
  let index = childrenIndex.get(blocks);
  if (!index) {
    index = new Map();
    const sorted = [...blocks].sort((a, b) => a[0] - b[0] || b[1] - a[1]);
    const stack = [];
    for (const block of sorted) {
      while (stack.length > 0 && block[0] > stack[stack.length - 1][1]) stack.pop();
      const parent = stack[stack.length - 1];
      if (parent) {
        const key = `${parent[0]}:${parent[1]}`;
        if (!index.has(key)) index.set(key, []);
        index.get(key).push(block);
      }
      stack.push(block);
    }
    childrenIndex.set(blocks, index);
  }
  return index.get(`${start}:${end}`) ?? [];
}

function ownEvidence(text, blocks, start, end) {
  const children = directChildren(blocks, start, end);
  let own = '';
  let cursor = start;
  for (const [cs, ce] of children.sort((a, b) => a[0] - b[0])) {
    own += text.slice(cursor, cs);
    own += ENVELOPE_KEY.test(own) ? `\n${text.slice(cs, ce + 1)}\n` : ' ';
    cursor = ce + 1;
  }
  own += text.slice(cursor, end + 1);
  return own;
}

// Reads one evidence string for a placeholder success shape. Queued
// true counts even with sent false, because queued still reads as
// accepted. Any other sent false shape is honest.
function shapeHit(evidence) {
  const queued = BLOCK_QUEUED.test(evidence);
  const placeholder = BLOCK_PLACEHOLDER.test(evidence);
  const hit = (BLOCK_OK.test(evidence) && (placeholder || BLOCK_MOCK.test(evidence)))
    || (queued && placeholder)
    || (BLOCK_SUCCESS.test(evidence) && BLOCK_MOCK.test(evidence));
  return hit && (queued || !BLOCK_SENT_FALSE.test(evidence));
}

// A mock success guarded by the explicit local mock opt-in is a
// configured local mode, not a placeholder. The guard usually sits
// in the statement just before the object, so read a short window
// before the block as well as the block itself.
function guardedLocalMock(text, start, block) {
  const before = text.slice(Math.max(0, start - 80), start);
  const guardWindow = before.slice(before.lastIndexOf(';') + 1);
  return /\blocalMock\(\)/.test(guardWindow) || /\blocalMock\(\)/.test(block);
}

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
    if (!shapeHit(ownEvidence(text, blocks, start, end))) continue;
    if (guardedLocalMock(text, start, block)) continue;
    counted.push([start, end]);
    sites += 1;
  }
  return sites;
}

// Simple same-file object literal definitions, by name, with their
// field evidence. Only a direct const, let or var assignment of an
// object literal is remembered. A parameter or call-result value has
// no definition here, so spreading it stays unseen, a named limit in
// the header. An imported definition is folded in by the imported
// scan below. The first definition of a name wins, so a later honest
// redefinition in another scope cannot hide an earlier base.
function objectDefinitions(text, blocks) {
  const definitions = new Map();
  const pattern = /\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*\{/g;
  for (const match of text.matchAll(pattern)) {
    const start = match.index + match[0].length - 1;
    const block = blocks.find(([cs]) => cs === start);
    if (block && !definitions.has(match[1])) {
      definitions.set(match[1], ownEvidence(text, blocks, block[0], block[1]));
    }
  }
  return definitions;
}

// Evidence folded in by spreading remembered definitions named in one
// evidence string. A definition built by spreading another definition
// carries that evidence too. The seen set and depth cap stop a cycle
// or a long chain from looping the scan.
function spreadEvidence(evidence, definitions, seen = new Set(), depth = 0) {
  if (depth > 4) return '';
  let folded = '';
  for (const match of evidence.matchAll(/\.\.\.\s*([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)/g)) {
    const name = match[1];
    if (!definitions.has(name) || seen.has(name)) continue;
    const nextSeen = new Set(seen).add(name);
    const body = definitions.get(name);
    folded += `\n${body}\n${spreadEvidence(body, definitions, nextSeen, depth + 1)}`;
  }
  return folded;
}

// True when a line overlapping the block already counts under the
// line scan patterns, so the spread scan must not count it again.
function lineAlreadyCounts(text, start, end) {
  const from = text.lastIndexOf('\n', start) + 1;
  const to = text.indexOf('\n', end);
  const lines = text.slice(from, to === -1 ? text.length : to).split('\n');
  return lines.some((line) => !line.trimStart().startsWith('//')
    && !/\blocalMock\(\)/.test(line)
    && (SITE_PATTERNS[4].test(line)
      || (!/\bsent\s*:\s*(?:false|!1|!!0)\b/.test(line)
        && SITE_PATTERNS.slice(1).some((pattern) => pattern.test(line)))));
}


// Plain same-file alias assignments, in file order: a name set to
// another plain name, with or without a declaration keyword. A call
// result, a member read or a literal is not an alias here, so those
// splits stay unseen, a named limit in the header.
function aliasAssignments(clean) {
  const aliases = [];
  const pattern = /(?<![\w$.])(?:(?:const|let|var)\s+)?([A-Za-z_$][\w$]*)\s*=(?![=>])\s*([A-Za-z_$][\w$]*)\s*(?=[;\n,)])/g;
  for (const match of clean.matchAll(pattern)) {
    if (match[1] === match[2]) continue;
    if (['true', 'false', 'null', 'undefined', 'this'].includes(match[2])) continue;
    aliases.push({ at: match.index, name: match[1], target: match[2] });
  }
  return aliases;
}

// Counts placeholder success shapes completed by spreading a
// remembered base, or by joining one with Object.assign. A site only
// adds here when the spread or assign completes the shape: the block
// without the folded evidence does not already count under the line
// or multiline scans. Honest rules carry over from shapeHit and the
// local mock guard.
function countSpreadSites(text, importedDefinitions = new Map()) {
  const blocks = braceBlocks(text)
    .sort((a, b) => (a[1] - a[0]) - (b[1] - b[1]));
  const definitions = objectDefinitions(text, blocks);
  for (const [name, evidence] of importedDefinitions) {
    if (!definitions.has(name)) definitions.set(name, evidence);
  }
  if (definitions.size === 0) return 0;
  // An alias of a remembered base carries the base evidence, so
  // spreading the alias folds the same shape in. Assignments read in
  // file order, so an alias later pointed elsewhere drops the link.
  const remembered = new Set(definitions.keys());
  for (const alias of aliasAssignments(blankComments(text))) {
    if (definitions.has(alias.target)) definitions.set(alias.name, definitions.get(alias.target));
    else if (!remembered.has(alias.name)) definitions.delete(alias.name);
  }
  const counted = [];
  let sites = 0;
  for (const [start, end] of blocks) {
    if (counted.some(([cs, ce]) => cs > start && ce < end)) continue;
    const own = ownEvidence(text, blocks, start, end);
    const folded = spreadEvidence(own, definitions);
    if (!folded) continue;
    if (!shapeHit(`${own}\n${folded}`)) continue;
    const block = text.slice(start, end + 1);
    const already = (block.includes('\n') && shapeHit(own))
      || lineAlreadyCounts(text, start, end);
    if (already) continue;
    if (guardedLocalMock(text, start, block)) continue;
    counted.push([start, end]);
    sites += 1;
  }
  // Object.assign builds the same shape without spread syntax. The
  // literal arguments hold one half, a remembered name argument holds
  // the other. An assign holding a spread literal is left to the
  // block scan above, so one site never counts twice.
  for (const match of text.matchAll(/\bObject\.assign\s*\(/g)) {
    const open = match.index + match[0].length - 1;
    let depth = 0;
    let close = -1;
    for (let i = open; i < text.length; i += 1) {
      if (text[i] === '(') depth += 1;
      else if (text[i] === ')') { depth -= 1; if (depth === 0) { close = i; break; } }
    }
    if (close === -1) continue;
    const args = text.slice(open + 1, close);
    if (/\.\.\./.test(args)) continue;
    const inside = blocks.filter(([cs, ce]) => cs > open && ce < close);
    const literals = inside.filter(([cs, ce]) => !inside.some(
      ([os, oe]) => os < cs && ce < oe));
    const plain = literals
      .map(([cs, ce]) => ownEvidence(text, blocks, cs, ce)).join('\n');
    let folded = '';
    for (const name of definitions.keys()) {
      if (new RegExp(`(^|[,\\s])${name.replace(/\./g, '\\.')}([,\\s]|$)`).test(args)) {
        folded += `\n${definitions.get(name)}`;
        folded += spreadEvidence(definitions.get(name), definitions, new Set([name]));
      }
    }
    if (!folded || !shapeHit(`${plain}\n${folded}`)) continue;
    if (shapeHit(plain) || lineAlreadyCounts(text, match.index, close)) continue;
    if (guardedLocalMock(text, match.index, args)) continue;
    sites += 1;
  }
  return sites;
}

// Comments blanked out at the same offsets, so a mutation named in
// prose never counts and every position still lines up with the
// original text. Strings stay, because the assigned values live in
// them. A template expression is code, so a comment inside one is
// blanked like any other comment, while the string parts of the
// template stay exactly as written. The frame stack follows
// nested templates, strings and braces inside an expression, so
// only a real comment is ever blanked.
function blankComments(text) {
  const chars = text.split('');
  const stack = [{ kind: 'code', braces: 0, expression: false }];
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const next = text[i + 1] ?? '';
    const frame = stack[stack.length - 1];
    if (frame.kind === 'line' || frame.kind === 'block') {
      if (ch !== '\n') chars[i] = ' ';
      if (frame.kind === 'line' && ch === '\n') stack.pop();
      else if (frame.kind === 'block' && ch === '*' && next === '/') {
        chars[i + 1] = ' ';
        stack.pop();
        i += 1;
      }
    } else if (frame.kind === 'string') {
      if (ch === '\\') i += 1;
      else if (ch === frame.quote || ch === '\n') stack.pop();
    } else if (frame.kind === 'template') {
      if (ch === '\\') i += 1;
      else if (ch === '`') stack.pop();
      else if (ch === '$' && next === '{') {
        stack.push({ kind: 'code', braces: 0, expression: true });
        i += 1;
      }
    } else if (ch === '/' && next === '/') {
      stack.push({ kind: 'line' });
      chars[i] = ' ';
    } else if (ch === '/' && next === '*') {
      stack.push({ kind: 'block' });
      chars[i] = ' ';
    } else if (ch === "'" || ch === '"') {
      stack.push({ kind: 'string', quote: ch });
    } else if (ch === '`') {
      stack.push({ kind: 'template' });
    } else if (frame.expression && ch === '{') {
      frame.braces += 1;
    } else if (frame.expression && ch === '}') {
      if (frame.braces === 0) stack.pop();
      else frame.braces -= 1;
    }
  }
  return chars.join('');
}

// Outcome fields a mutation can complete, the same fields the block
// scan reads inside a literal.
const MUTATION_FIELDS = [
  'ok', 'queued', 'sent', 'placeholder', 'mode', 'source', 'status',
  'kind', 'auth', 'provider', 'hostedCheckoutUrl', 'checkoutUrl', 'url',
];

// Plain string assignments in file order, so a name holding a field
// name resolves to its latest value before each use. A template with
// an expression inside is not a plain field name and is not kept.
function stringAssignments(clean) {
  const assignments = [];
  const pattern = /(?<![\w$.])(?:(?:const|let|var)\s+)?([A-Za-z_$][\w$]*)\s*=(?![=>])\s*(['"`])((?:(?!\2)[^\\])*)\2\s*(?=[;\n,)])/g;
  for (const match of clean.matchAll(pattern)) {
    if (match[3].includes('${')) continue;
    assignments.push({ at: match.index, name: match[1], value: match[3] });
  }
  return assignments;
}

// Computed keys that plainly name an outcome field are rewritten as
// that field before every scan runs, so a joined, template, quoted
// or named key counts exactly like the plain spelling and no scan
// counts it twice. Only the outcome fields above are rewritten. Any
// other computed key, and a key built from a call or an expression,
// is left exactly as written, a named limit in the header.
// A plain quoted outcome key, and a unicode or hex escape
// spelling a plain letter, are rewritten as the field they name
// before every scan runs, so quoting or escaping the key cannot
// hide a site. The escape decoding also reads a placeholder
// value spelled with escapes as the word it spells, plain
// string pieces joined with a plus or held in a template
// expression, parenthesised or not, are read joined,
// parentheses around an outcome value or a joined piece are
// stripped, and a negation of a plain literal, in any plain
// number spelling, or of null, undefined, NaN or an empty
// array is read as the boolean it evaluates to, so
// splitting or wrapping the value cannot hide a site either.
// Only outcome fields are rewritten as keys. A quoted key
// naming anything else stays exactly as written.
function normalizeQuotedKeys(clean) {
  const letter = (whole, hex) => {
    const ch = String.fromCodePoint(Number.parseInt(hex, 16));
    return /^[A-Za-z]$/.test(ch) ? ch : whole;
  };
  let decoded = clean
    .replace(/\\u\{([0-9a-fA-F]+)\}/g, letter)
    .replace(/\\u([0-9a-fA-F]{4})/g, letter)
    .replace(/\\x([0-9a-fA-F]{2})/g, letter);
  const fields = MUTATION_FIELDS.join('|');
  // One plain literal: a quoted string with no expression inside, a
  // boolean, null, undefined, NaN, Infinity, an empty array, or a
  // plain number in any spelling JavaScript allows, dot decimal,
  // exponent, hex, binary, octal, underscore separated, bigint or
  // signed. Every rewrite below only fires on these, so a call, a
  // name or an expression stays as written.
  const quotedAt = (n) => "(['\"\\x60])((?:(?!\\" + n + "|\\$\\{)[^\\\\])*)\\" + n;
  const joined = new RegExp(String.raw`${quotedAt(1)}\s*\+\s*${quotedAt(3)}`, 'g');
  const templatePiece = /`([^`$\\]*)\$\{\s*(['"`])((?:(?!\2|\$\{)[^\\])*)\2\s*\}([^`$\\]*)`/g;
  const templateParenPiece = /`([^`$\\]*)\$\{\s*(?:\(\s*)+(['"`])((?:(?!\2|\$\{)[^\\])*)\2(?:\s*\))+\s*\}([^`$\\]*)`/g;
  const templateParenJoined = new RegExp(
    '\\x60([^\\x60$\\\\]*)\\$\\{\\s*(?:\\(\\s*)+' + quotedAt(2)
    + '\\s*\\+\\s*' + quotedAt(4) + '(?:\\s*\\))+\\s*\\}([^\\x60$\\\\]*)\\x60',
    'g',
  );
  const parenPieceLeft = new RegExp(String.raw`\(\s*${quotedAt(1)}\s*\)(\s*\+)`, 'g');
  const parenPieceRight = new RegExp(String.raw`(\+\s*)\(\s*${quotedAt(2)}\s*\)`, 'g');
  const fieldParen = new RegExp(
    String.raw`(\b(?:${fields})\s*(?::|=(?![=>]))\s*)(?:\(\s*)+`
    + String.raw`(true|false|${quotedAt(3)}|\d+(?:\.\d+)?)(?:\s*\))+(?=\s*[,};\n])`,
    'g',
  );
  // A negation of a plain literal evaluates to a plain boolean:
  // double negation keeps the truthiness, single negation flips
  // it. An empty string, false, null, undefined, NaN and zero in
  // any number spelling are the falsy literals here, every other
  // plain literal is truthy, an empty array included.
  const plainNumber = String.raw`[+-]?(?:0[xX][0-9a-fA-F_]+n?|0[bB][01_]+n?|0[oO][0-7_]+n?|\d[\d_]*n|(?:\d[\d_]*(?:\.[\d_]*)?|\.[\d_]+)(?:[eE][+-]?[\d_]+)?)`;
  const negation = new RegExp(
    String.raw`(?<![\w$.'\"\x60])(!!|!)(\s*(?:\(\s*)*)(true|false|null|undefined|NaN|Infinity|\[\s*\]|${quotedAt(4)}|${plainNumber})(\s*(?:\)\s*)*)(?![\w$.])`,
    'g',
  );
  for (let pass = 0; pass < 32; pass += 1) {
    let changed = false;
    const step = (pattern, build) => {
      decoded = decoded.replace(pattern, (...args) => {
        const next = build(...args);
        if (next !== args[0]) changed = true;
        return next;
      });
    };
    step(templatePiece, (whole, before, quote, inside, after) => {
      if (before.includes('${') || after.includes('${')) return whole;
      return `'${before}${inside}${after}'`;
    });
    step(templateParenPiece, (whole, before, quote, inside, after) => {
      if (before.includes('${') || after.includes('${')) return whole;
      return `'${before}${inside}${after}'`;
    });
    step(templateParenJoined, (whole, before, q1, left, q2, right, after) => {
      if (before.includes('${') || after.includes('${')) return whole;
      return `'${before}${left}${right}${after}'`;
    });
    step(parenPieceLeft, (whole, quote, body, plus) => `${quote}${body}${quote}${plus}`);
    step(parenPieceRight, (whole, plus, quote, body) => `${plus}${quote}${body}${quote}`);
    step(joined, (whole, q1, left, q2, right) => `${q1}${left}${right}${q1}`);
    step(fieldParen, (whole, prefix, value, quote, body) => (
      `${prefix}${quote ? `${quote}${body}${quote}` : value}`));
    step(negation, (whole, bangs, openings, value, quote, body, closings) => {
      const truthy = quote !== undefined ? body.length > 0
        : ['true', 'Infinity'].includes(value) || value.startsWith('[') ? true
          : ['false', 'null', 'undefined', 'NaN'].includes(value) ? false
            : Number(value.replace(/_/g, '').replace(/n$/, '')) !== 0;
      // Only the closing parentheses that match an opening one
      // belong to the operand. Any excess closes an outer group
      // and stays.
      const opened = (openings.match(/\(/g) ?? []).length;
      const closed = (closings.match(/\)/g) ?? []).length;
      const excess = ')'.repeat(Math.max(0, closed - opened));
      return String(bangs === '!!' ? truthy : !truthy) + excess;
    });
    if (!changed) break;
  }
  const pattern = new RegExp(
    String.raw`(?<=[{,;(\n]\s*)['"](${fields})['"](\s*:)`, 'g');
  return decoded.replace(pattern, '$1$2');
}

function normalizeComputedKeys(clean) {
  clean = normalizeQuotedKeys(clean);
  const fields = new Set(MUTATION_FIELDS);
  const strings = stringAssignments(clean);
  const quoted = String.raw`(?:'[^']*'|"[^"]*"|` + '`[^`]*`' + String.raw`)`;
  const pattern = new RegExp(
    String.raw`\[\s*(?:(${quoted}(?:\s*\+\s*${quoted})*)|([A-Za-z_$][\w$]*))\s*\](\s*(?::|=(?![=>])))`,
    'g',
  );
  return clean.replace(pattern, (whole, joined, name, suffix, at) => {
    let field = null;
    if (joined) {
      field = [...joined.matchAll(/'([^']*)'|"([^"]*)"|`([^`]*)`/g)]
        .map((part) => part[1] ?? part[2] ?? part[3]).join('');
    } else {
      const latest = [...strings].reverse()
        .find((item) => item.name === name && item.at < at);
      field = latest?.value ?? null;
    }
    if (!fields.has(field)) return whole;
    return suffix.trimStart().startsWith(':') ? `${field}${suffix}` : `.${field}${suffix}`;
  });
}

// Same-file helpers that write outcome fields onto their first
// parameter, a function declaration or an arrow or function value
// held in a plain name. Each write is remembered with its value. A
// value that is exactly another parameter name takes the matching
// call argument, so passing the completing value in cannot hide it.
// A helper reached through a property other than an imported
// namespace or a variable holding it stays unseen, a named limit
// above. An imported helper is folded in by the imported scan.
// Outcome field writes and deletions on one helper parameter inside
// one helper body, in the shape the mutation scan applies at a call.
function helperWrites(body, param) {
  const fieldPattern = MUTATION_FIELDS.join('|');
  const writePattern = new RegExp(
    String.raw`(?<![\w$.])${param}\.(${fieldPattern})\s*=(?![=>])\s*([^;\n}]+)`,
    'g',
  );
  const writes = [...body.matchAll(writePattern)]
    .map((write) => ({ field: write[1], value: write[2].trim() }));
  const deletePattern = new RegExp(
    String.raw`(?:\bdelete\s+${param}(?:\.(${fieldPattern})|\[\s*['"](${fieldPattern})['"]\s*\])|\bReflect\.deleteProperty\s*\(\s*${param}\s*,\s*['"](${fieldPattern})['"]\s*\))`,
    'g',
  );
  for (const deletion of body.matchAll(deletePattern)) {
    writes.push({
      field: deletion[1] ?? deletion[2] ?? deletion[3],
      value: null, deletion: true,
    });
  }
  return writes;
}

function helperDefinitions(clean, blocks) {
  const helpers = [];
  const patterns = [
    { declaration: true, pattern: /(?<![\w$.])(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*\{/g },
    { declaration: false, pattern: /(?<![\w$.])(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\s*)?\(([^)]*)\)\s*(?:=>\s*)?\{/g },
  ];
  for (const { declaration, pattern } of patterns) {
    for (const match of clean.matchAll(pattern)) {
      const params = match[2].split(',').map((part) => part.trim().split('=')[0].trim())
        .filter((part) => /^[A-Za-z_$][\w$]*$/.test(part));
      if (params.length === 0) continue;
      const start = match.index + match[0].length - 1;
      const block = blocks.find(([cs]) => cs === start);
      if (!block) continue;
      const body = clean.slice(block[0], block[1] + 1);
      const writes = helperWrites(body, params[0]);
      if (writes.length === 0) continue;
      helpers.push({
        name: match[1], params, writes, declaration,
        at: match.index, bodyStart: block[0], bodyEnd: block[1],
      });
    }
  }
  return helpers.sort((a, b) => a.at - b.at);
}

// Call arguments split on top-level commas, so a string or a nested
// call holding a comma stays one argument. Returns null when the
// closing bracket is not found.
function callArguments(clean, openAt) {
  const args = [];
  let depth = 0;
  let quote = null;
  let current = '';
  for (let i = openAt; i < clean.length; i += 1) {
    const ch = clean[i];
    if (quote) {
      current += ch;
      if (ch === '\\') { current += clean[i + 1] ?? ''; i += 1; }
      else if (ch === quote) quote = null;
      continue;
    }
    if (ch === "'" || ch === '"' || ch === '`') { quote = ch; current += ch; continue; }
    if ('([{'.includes(ch)) { depth += 1; if (depth > 1) current += ch; continue; }
    if (')]}'.includes(ch)) {
      depth -= 1;
      if (depth === 0) { if (current.trim()) args.push(current.trim()); return args; }
      current += ch;
      continue;
    }
    if (ch === ',' && depth === 1) { args.push(current.trim()); current = ''; continue; }
    current += ch;
  }
  return null;
}

// Counts placeholder success shapes completed by assigning fields
// after the object exists. The last literal assigned to a name holds
// one half, field assignments after it hold the other, and a shape
// built by mutation alone on a call result counts too. A site only
// adds here when the mutation completes the shape: the literal alone
// does not already count under the line, block or spread scans. A
// field overwritten by mutation drops its literal evidence, so an
// honest overwrite stays honest. Honest rules carry over from
// shapeHit and the local mock guard. A same-file helper call on a
// plain object name adds the helper writes as assignments on that
// object at the call, and the writes inside the helper body alone
// count nothing until a call performs them.
function countMutationSites(text, imported = { definitions: new Map(), helpers: [] }) {
  const clean = blankComments(text);
  const blocks = braceBlocks(clean);
  const definitions = objectDefinitions(clean, blocks);
  for (const [name, evidence] of imported.definitions) {
    if (!definitions.has(name)) definitions.set(name, evidence);
  }
  // Last literal assigned to each name, definition or reassignment,
  // with spread evidence folded in the same way the spread scan does.
  const literals = new Map();
  const literalEvents = new Map();
  const literalPattern = /(?<![\w$.])(?:(?:const|let|var)\s+)?([A-Za-z_$][\w$]*)\s*=(?![=>])\s*\{/g;
  for (const match of clean.matchAll(literalPattern)) {
    const start = match.index + match[0].length - 1;
    const block = blocks.find(([cs]) => cs === start);
    if (!block) continue;
    const own = ownEvidence(clean, blocks, block[0], block[1]);
    if (!literalEvents.has(match[1])) literalEvents.set(match[1], []);
    literalEvents.get(match[1]).push(match.index);
    literals.set(match[1], {
      at: match.index,
      evidence: `${own}\n${spreadEvidence(own, definitions)}`,
    });
  }
  // An imported base is a literal that exists before this file runs,
  // so a field assigned or deleted on it here completes its shape
  // the same way a same-file literal does.
  for (const [name, evidence] of imported.definitions) {
    if (!name.includes('.') && !literals.has(name)) {
      literals.set(name, { at: -1, evidence });
    }
  }
  const fieldPattern = MUTATION_FIELDS.join('|');
  const mutationPattern = new RegExp(
    String.raw`(?<![\w$.])([A-Za-z_$][\w$]*)(?:\.(${fieldPattern})|\[\s*['"](${fieldPattern})['"]\s*\])\s*=(?![=>])\s*([^;\n]+)`,
    'g',
  );
  // A mutation through an alias belongs to the object the alias
  // pointed at when the field was assigned. The latest alias
  // assignment before the mutation wins, a literal assigned to the
  // alias after that breaks the link, and a chain resolves to the
  // root name, so neither hop can hide the completing field.
  const aliases = aliasAssignments(clean);
  function resolveAlias(name, at) {
    let current = name;
    const seen = new Set([current]);
    for (;;) {
      const link = [...aliases].reverse()
        .find((item) => item.name === current && item.at < at);
      if (!link) return current;
      const reliteral = (literalEvents.get(current) ?? [])
        .some((eventAt) => eventAt > link.at && eventAt < at);
      if (reliteral || seen.has(link.target)) return current;
      seen.add(link.target);
      current = link.target;
    }
  }
  const mutations = new Map();
  function addMutation(name, at, field, value, deletion = false) {
    if (!mutations.has(name)) mutations.set(name, []);
    mutations.get(name).push({ at, field, value, deletion });
  }
  const helpers = [...imported.helpers, ...helperDefinitions(clean, blocks)];
  for (const match of clean.matchAll(mutationPattern)) {
    // A write onto a helper parameter inside its own body performs
    // nothing until a call runs it, so it is not a site by itself.
    const insideHelper = helpers.some((helper) => helper.params[0] === match[1]
      && match.index > helper.bodyStart && match.index < helper.bodyEnd);
    if (insideHelper) continue;
    addMutation(resolveAlias(match[1], match.index), match.index,
      match[2] ?? match[3], match[4].trim());
  }
  // A deletion of an outcome field is an event on that object too.
  // Deleting sent removes the sent false honesty blocker, so the
  // shape left behind counts. A delete inside a helper body performs
  // nothing until a call runs it, the same rule as a helper write.
  const deletionPatterns = [
    new RegExp(
      String.raw`\bdelete\s+([A-Za-z_$][\w$]*)(?:\.(${fieldPattern})|\[\s*['"](${fieldPattern})['"]\s*\])`,
      'g',
    ),
    new RegExp(
      String.raw`\bReflect\.deleteProperty\s*\(\s*([A-Za-z_$][\w$]*)\s*,\s*['"](${fieldPattern})['"]\s*\)`,
      'g',
    ),
  ];
  for (const deletionPattern of deletionPatterns) {
    for (const match of clean.matchAll(deletionPattern)) {
      const insideHelper = helpers.some((helper) => helper.params[0] === match[1]
        && match.index > helper.bodyStart && match.index < helper.bodyEnd);
      if (insideHelper) continue;
      addMutation(resolveAlias(match[1], match.index), match.index,
        match[2] ?? match[3], null, true);
    }
  }
  // Each call to a remembered helper on a plain object name adds the
  // helper writes on that object at the call position. The latest
  // definition before the call wins. A declaration also counts when
  // the call sits above it, because declarations hoist. An arrow or
  // function value only counts after its definition. A recursive
  // call inside the helper body adds nothing on its own.
  for (const helper of helpers) {
    const callPattern = new RegExp(
      String.raw`(?<![\w$.])${helper.name.replace(/\./g, '\\.')}\s*\(`,
      'g',
    );
    for (const match of clean.matchAll(callPattern)) {
      const governing = [...helpers].reverse().find((item) => item.name === helper.name
        && (item.at < match.index || item.declaration));
      if (governing !== helper) continue;
      if (match.index >= helper.at && match.index < helper.bodyEnd) continue;
      const args = callArguments(clean, match.index + match[0].length - 1);
      if (!args || !/^[A-Za-z_$][\w$]*$/.test(args[0] ?? '')) continue;
      const name = resolveAlias(args[0], match.index);
      for (const write of helper.writes) {
        const paramAt = helper.params.indexOf(write.value);
        const value = paramAt > 0 ? (args[paramAt] ?? 'undefined') : write.value;
        addMutation(name, match.index, write.field, value, write.deletion === true);
      }
    }
  }
  let sites = 0;
  for (const [name, assigned] of mutations) {
    const literal = literals.get(name);
    const after = (literal ? assigned.filter((item) => item.at > literal.at) : assigned)
      .sort((a, b) => a.at - b.at);
    if (after.length === 0) continue;
    if (literal && shapeHit(literal.evidence)) continue;
    let base = literal ? literal.evidence : '';
    for (const field of new Set(after.map((item) => item.field))) {
      base = base.replace(
        new RegExp(String.raw`\b${field}\s*:\s*(?:'[^']*'|"[^"]*"|[^,}\n]+)`, 'g'),
        ' ',
      );
    }
    // Events apply in file order, so the last word on a field wins:
    // a deletion drops the field, a later assignment restores it.
    const finalFields = new Map();
    for (const item of after) {
      if (item.deletion) finalFields.delete(item.field);
      else finalFields.set(item.field, item.value);
    }
    const evidence = `${base}\n${[...finalFields]
      .map(([field, value]) => `${field}: ${value}`).join('\n')}`;
    if (!shapeHit(evidence)) continue;
    if (after.some((item) => guardedLocalMock(clean, item.at, ''))) continue;
    sites += 1;
  }
  return sites;
}

// Resolves a relative import specifier to a file inside the scan
// root, with the extension and index spellings the app uses. A
// non-relative specifier, a missing file and a path escaping the
// root resolve to nothing, so the scan never crashes on an import
// it cannot follow and never reads outside the tree it was given.
function insideRoot(path, rootDir) {
  // A symlink inside the root can point outside it, so containment
  // is judged on the real path, never the spelling. A missing path
  // is outside by refusal.
  try {
    const root = realpathSync(rootDir);
    const real = realpathSync(path);
    return real === root || real.startsWith(root + sep);
  } catch {
    return false;
  }
}

function resolveImport(spec, fromPath, rootDir) {
  if (!spec.startsWith('./') && !spec.startsWith('../')) return null;
  const base = resolve(dirname(fromPath), spec);
  const extension = PRODUCTION_EXTENSIONS.join('|');
  const candidates = new RegExp(`\\.(?:${extension})$`, 'i').test(base)
    ? [base]
    : [base,
      ...PRODUCTION_EXTENSIONS.map((ext) => `${base}.${ext}`),
      ...PRODUCTION_EXTENSIONS.map((ext) => join(base, `index.${ext}`))];
  for (const candidate of candidates) {
    // A folder candidate is never a file to read: require of a
    // folder must fall through to its index file.
    let isFile = false;
    try { isFile = statSync(candidate).isFile(); } catch { isFile = false; }
    if (isFile && insideRoot(candidate, rootDir)) return candidate;
  }
  return null;
}

// Import and export name lists, each entry the name on the far side
// and the name on this side, renamed entries included.
function parseNameList(list) {
  return list.split(',').map((part) => part.trim()).filter(Boolean)
    .map((part) => {
      const renamed = part.match(/^([A-Za-z_$][\w$]*|default)\s+as\s+([A-Za-z_$][\w$]*|default)$/);
      return renamed
        ? { from: renamed[1], to: renamed[2] }
        : { from: part, to: part };
    })
    .filter(({ from, to }) => /^[A-Za-z_$][\w$]*$|^default$/.test(from)
      && /^[A-Za-z_$][\w$]*$|^default$/.test(to));
}

// Destructured names off an imported module, each entry the export
// name and the local name, renamed entries with a colon included.
// A nested destructure or a rest entry binds no plain name here.
function parseDestructureList(list) {
  return list.split(',').map((part) => part.trim()).filter(Boolean)
    .map((part) => {
      const renamed = part.match(/^([A-Za-z_$][\w$]*|default)\s*:\s*([A-Za-z_$][\w$]*)(?:\s*=.*)?$/);
      if (renamed) return { from: renamed[1], to: renamed[2] };
      const plain = part.match(/^([A-Za-z_$][\w$]*|default)(?:\s*=.*)?$/);
      return plain ? { from: plain[1], to: plain[1] } : null;
    })
    .filter(Boolean);
}

// Exported object evidence and helper writes of one file, by export
// name. A re-export follows to the defining file, with the seen set
// stopping a cycle. Evidence folds spread bases from the same file,
// so an exported base built on another base carries both halves.
function exportedBindings(path, rootDir, seen = new Set()) {
  const definitions = new Map();
  const helpers = new Map();
  if (seen.has(path)) return { definitions, helpers };
  seen.add(path);
  let text;
  try {
    text = normalizeComputedKeys(blankComments(readFileSync(path, 'utf8')));
  } catch {
    return { definitions, helpers };
  }
  const blocks = braceBlocks(text);
  const local = objectDefinitions(text, blocks);
  for (const alias of aliasAssignments(text)) {
    if (local.has(alias.target) && !local.has(alias.name)) {
      local.set(alias.name, local.get(alias.target));
    }
  }
  const evidenceOf = (name) => (local.has(name)
    ? `${local.get(name)}\n${spreadEvidence(local.get(name), local)}`
    : null);
  const localHelpers = new Map();
  for (const helper of helperDefinitions(text, blocks)) {
    localHelpers.set(helper.name, helper);
  }
  // A base or helper this file itself imports, statically or
  // dynamically, and then re-exports under a plain name carries its
  // evidence through the middle file. The seen set already holds
  // this path, so an import cycle back here binds nothing.
  const importedHere = importedBindings(text, path, rootDir, seen);
  for (const [name, evidence] of importedHere.definitions) {
    if (!local.has(name)) local.set(name, evidence);
  }
  for (const helper of importedHere.helpers) {
    if (!localHelpers.has(helper.name)) localHelpers.set(helper.name, helper);
  }
  const bind = (exportName, localName) => {
    const evidence = evidenceOf(localName);
    if (evidence !== null) definitions.set(exportName, evidence);
    if (localHelpers.has(localName)) helpers.set(exportName, localHelpers.get(localName));
  };
  for (const match of text.matchAll(/\bexport\s+(?:const|let|var|function|async\s+function)\s+([A-Za-z_$][\w$]*)/g)) {
    bind(match[1], match[1]);
  }
  for (const match of text.matchAll(/\bexport\s*\{([^}]*)\}(\s*from\s*['"]([^'"]+)['"])?/g)) {
    const names = parseNameList(match[1]);
    if (!match[3]) {
      for (const { from, to } of names) bind(to, from);
      continue;
    }
    const target = resolveImport(match[3], path, rootDir);
    if (!target) continue;
    const far = exportedBindings(target, rootDir, seen);
    for (const { from, to } of names) {
      if (far.definitions.has(from)) definitions.set(to, far.definitions.get(from));
      if (far.helpers.has(from)) helpers.set(to, far.helpers.get(from));
      for (const [name, evidence] of far.definitions) {
        if (name.startsWith(`${from}.`)) definitions.set(to + name.slice(from.length), evidence);
      }
      for (const [name, helper] of far.helpers) {
        if (name.startsWith(`${from}.`)) helpers.set(to + name.slice(from.length), helper);
      }
    }
  }
  for (const match of text.matchAll(/\bexport\s*\*\s*(?:as\s+([A-Za-z_$][\w$]*)\s*)?from\s*['"]([^'"]+)['"]/g)) {
    const target = resolveImport(match[2], path, rootDir);
    if (!target) continue;
    const far = exportedBindings(target, rootDir, seen);
    const prefix = match[1] ? `${match[1]}.` : '';
    for (const [name, evidence] of far.definitions) {
      if (prefix || name !== 'default') definitions.set(prefix + name, evidence);
    }
    for (const [name, helper] of far.helpers) {
      if (prefix || name !== 'default') helpers.set(prefix + name, helper);
    }
  }
  const defaultName = text.match(/\bexport\s+default\s+([A-Za-z_$][\w$]*)\s*;/);
  if (defaultName) bind('default', defaultName[1]);
  const defaultObject = text.match(/\bexport\s+default\s*\{/);
  if (defaultObject) {
    const start = defaultObject.index + defaultObject[0].length - 1;
    const block = blocks.find(([cs]) => cs === start);
    if (block) {
      const own = ownEvidence(text, blocks, block[0], block[1]);
      definitions.set('default', `${own}\n${spreadEvidence(own, local)}`);
    }
  }
  const defaultHelper = text.match(/\bexport\s+default\s+(?:async\s*)?(?:function\s*(?:[A-Za-z_$][\w$]*)?\s*)?\(([^)]*)\)\s*(?:=>\s*)?\{/);
  if (defaultHelper && !helpers.has('default')) {
    const params = defaultHelper[1].split(',').map((part) => part.trim().split('=')[0].trim())
      .filter((part) => /^[A-Za-z_$][\w$]*$/.test(part));
    const start = defaultHelper.index + defaultHelper[0].length - 1;
    const block = blocks.find(([cs]) => cs === start);
    if (params.length > 0 && block) {
      const writes = helperWrites(text.slice(block[0], block[1] + 1), params[0]);
      if (writes.length > 0) {
        helpers.set('default', {
          name: 'default', params, writes, declaration: true,
          at: -1, bodyStart: -1, bodyEnd: -1,
        });
      }
    }
  }
  // CommonJS export shapes bind the same evidence: a member
  // assignment on exports or module.exports, an exports object
  // literal with plain or renamed entries, and a whole
  // module.exports assignment of a plain name, an object literal, a
  // helper or a require re-export. A whole assignment also marks
  // the module so a plain require binding reads the default
  // evidence directly, the way CommonJS returns it.
  let cjsWhole = false;
  const bindValue = (exportName, at) => {
    const rest = text.slice(at);
    const required = rest.match(/^require\s*\(\s*(['"`])((?:(?!\$\{)[^'"`])+)\1\s*\)(?:\.([A-Za-z_$][\w$]*))?/);
    if (required) {
      const target = resolveImport(required[2], path, rootDir);
      if (!target) return;
      const far = exportedBindings(target, rootDir, new Set(seen));
      if (required[3]) {
        if (far.definitions.has(required[3])) definitions.set(exportName, far.definitions.get(required[3]));
        if (far.helpers.has(required[3])) helpers.set(exportName, far.helpers.get(required[3]));
        return;
      }
      for (const [name, evidence] of far.definitions) {
        definitions.set(exportName === 'default' ? name : `${exportName}.${name}`, evidence);
      }
      for (const [name, helper] of far.helpers) {
        helpers.set(exportName === 'default' ? name : `${exportName}.${name}`, helper);
      }
      if (exportName === 'default' && far.cjsWhole) cjsWhole = true;
      return;
    }
    if (rest.startsWith('{')) {
      const block = blocks.find(([cs]) => cs === at);
      if (!block) return;
      if (exportName === 'default') {
        // An exports object literal names its entries, it is not a
        // whole-module base, so each entry binds under its own name.
        let cursor = block[0] + 1;
        for (const entry of callArguments(text, block[0]) ?? []) {
          const entryAt = text.indexOf(entry, cursor);
          cursor = entryAt + entry.length;
          const method = entry.match(/^(?:async\s+)?([A-Za-z_$][\w$]*)\s*\(/);
          const renamed = entry.match(/^([A-Za-z_$][\w$]*)\s*:\s*/);
          if (renamed) bindValue(renamed[1], entryAt + renamed[0].length);
          else if (method) bindValue(method[1], entryAt);
          else if (/^[A-Za-z_$][\w$]*$/.test(entry)) bind(entry, entry);
        }
        return;
      }
      const own = ownEvidence(text, blocks, block[0], block[1]);
      definitions.set(exportName, `${own}\n${spreadEvidence(own, local)}`);
      return;
    }
    const helper = rest.match(/^(?:async\s*)?(?:function\s*(?:[A-Za-z_$][\w$]*)?\s*|[A-Za-z_$][\w$]*\s*)?\(([^)]*)\)\s*(?:=>\s*)?\{/);
    if (helper) {
      const params = helper[1].split(',').map((part) => part.trim().split('=')[0].trim())
        .filter((part) => /^[A-Za-z_$][\w$]*$/.test(part));
      const start = at + helper[0].length - 1;
      const block = blocks.find(([cs]) => cs === start);
      if (params.length > 0 && block) {
        const writes = helperWrites(text.slice(block[0], block[1] + 1), params[0]);
        if (writes.length > 0) {
          helpers.set(exportName, {
            name: exportName, params, writes, declaration: true,
            at: -1, bodyStart: -1, bodyEnd: -1,
          });
        }
      }
      return;
    }
    const plain = rest.match(/^([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)\s*(?=[;,})]|$)/);
    if (plain) bind(exportName, plain[1]);
  };
  for (const match of text.matchAll(/\b(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=\s*/g)) {
    bindValue(match[1], match.index + match[0].length);
  }
  for (const match of text.matchAll(/\bmodule\.exports\s*=\s*/g)) {
    const at = match.index + match[0].length;
    const rest = text.slice(at);
    // An object literal exports named entries. Anything else is the
    // whole module value a plain require binding receives.
    if (!rest.startsWith('{')) cjsWhole = true;
    bindValue('default', at);
  }
  return { definitions, helpers, cjsWhole };
}

// Object evidence and helper writes one file imports, under the
// local names the import binds. Named, default and namespace
// imports all bind, renamed imports under their local name, and a
// relative dynamic import binds the same way destructured, as a
// namespace, through a promise variable or in a then callback. An
// imported helper is marked as existing before this file runs, so
// every call in the file counts the same way a hoisted declaration
// does, and its body offsets in the defining file never leak in.
function importedBindings(text, path, rootDir, seen = new Set()) {
  const definitions = new Map();
  const helpers = [];
  const namespaces = new Map();
  const farFor = (spec) => {
    const target = resolveImport(spec, path, rootDir);
    return target ? exportedBindings(target, rootDir, new Set(seen)) : null;
  };
  const bindNamespace = (far, localName) => {
    namespaces.set(localName, far);
    // A whole-module CommonJS value is what a plain require
    // binding receives, so spreading or calling the binding itself
    // reads the default evidence.
    if (far.cjsWhole) bind(far, 'default', localName);
    for (const name of new Set([...far.definitions.keys(), ...far.helpers.keys()])) {
      bind(far, name, `${localName}.${name}`);
    }
  };
  const bind = (far, exportName, localName) => {
    if (far.definitions.has(exportName)) {
      definitions.set(localName, far.definitions.get(exportName));
    }
    if (far.helpers.has(exportName)) {
      helpers.push({
        ...far.helpers.get(exportName),
        name: localName, declaration: true, at: -1, bodyStart: -1, bodyEnd: -1,
      });
    }
    for (const [name, evidence] of far.definitions) {
      if (name.startsWith(`${exportName}.`)) {
        definitions.set(localName + name.slice(exportName.length), evidence);
      }
    }
    for (const [name, helper] of far.helpers) {
      if (name.startsWith(`${exportName}.`)) {
        helpers.push({
          ...helper,
          name: localName + name.slice(exportName.length),
          declaration: true, at: -1, bodyStart: -1, bodyEnd: -1,
        });
      }
    }
  };
  const pattern = /\bimport\s+(?:([^'";]+?)\s+from\s+)?['"]([^'"]+)['"]/g;
  for (const match of text.matchAll(pattern)) {
    if (!match[1]) continue;
    const far = farFor(match[2]);
    if (!far) continue;
    let clause = match[1].trim();
    const named = clause.match(/\{([^}]*)\}/);
    if (named) {
      for (const { from, to } of parseNameList(named[1])) bind(far, from, to);
      clause = clause.replace(named[0], '').replace(/,\s*$/, '').trim();
    }
    const namespace = clause.match(/\*\s+as\s+([A-Za-z_$][\w$]*)/);
    if (namespace) {
      bindNamespace(far, namespace[1]);
      clause = clause.replace(namespace[0], '').replace(/,\s*$/, '').trim();
    }
    const fallback = clause.match(/^([A-Za-z_$][\w$]*)$/);
    if (fallback) bind(far, 'default', fallback[1]);
  }
  // Dynamic imports of a plain relative string literal bind the
  // same evidence as static imports. A computed path, a missing
  // file and a path escaping the root bind nothing, so the scan
  // never crashes on a dynamic import it cannot follow. Comments
  // are already blanked, so a dynamic import named in prose binds
  // nothing either.
  const promises = new Map();
  const promisePattern = /\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*import\s*\(\s*['"]([^'"]+)['"]\s*\)/g;
  for (const match of text.matchAll(promisePattern)) {
    const far = farFor(match[2]);
    if (far) promises.set(match[1], far);
  }
  const awaited = String.raw`await\s+(?:import\s*\(\s*['"]([^'"]+)['"]\s*\)|([A-Za-z_$][\w$]*))`;
  const destructurePattern = new RegExp(
    String.raw`\b(?:const|let|var)\s*\{([^}]*)\}\s*=\s*${awaited}`, 'g');
  for (const match of text.matchAll(destructurePattern)) {
    const far = match[2] ? farFor(match[2]) : promises.get(match[3]);
    if (!far) continue;
    for (const { from, to } of parseDestructureList(match[1])) bind(far, from, to);
  }
  const namespacePattern = new RegExp(
    String.raw`\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*${awaited}`, 'g');
  for (const match of text.matchAll(namespacePattern)) {
    const far = match[2] ? farFor(match[2]) : promises.get(match[3]);
    if (far) bindNamespace(far, match[1]);
  }
  // Completing inside a then callback binds the callback parameter
  // as the module namespace, or its destructured names directly.
  const thenPattern = /\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)\s*\.then\s*\(\s*(?:async\s*)?(?:\(\s*\{([^}]*)\}\s*\)|\(\s*([A-Za-z_$][\w$]*)\s*\)|([A-Za-z_$][\w$]*)\s*=>)/g;
  for (const match of text.matchAll(thenPattern)) {
    const far = farFor(match[1]);
    if (!far) continue;
    if (match[2]) {
      for (const { from, to } of parseDestructureList(match[2])) bind(far, from, to);
    } else {
      bindNamespace(far, match[3] ?? match[4]);
    }
  }
  // A require of a static relative string or template literal binds
  // the same
  // evidence as an import. The call rewrites to a synthetic
  // namespace name in the text the spread and mutation scans see,
  // so a destructure, a namespace binding, a member alias and an
  // inline member spread or helper call all read through the same
  // namespace paths below. A computed path, a missing file and a
  // path escaping the root bind nothing and stay as written.
  // Comments are already blanked, so a require named in prose binds
  // nothing either.
  let rewritten = text;
  let requireCounter = 0;
  rewritten = rewritten.replace(
    /(^|[^\w$.]|\.\.\.\s*)require\s*\(\s*(['"`])((?:(?!\$\{)[^'"`])+)\2\s*\)/g,
    (whole, prefix, quote, spec) => {
      const far = farFor(spec);
      if (!far) return whole;
      let localName = `__requireImport${requireCounter}`;
      requireCounter += 1;
      while (text.includes(localName)) {
        localName = `__requireImport${requireCounter}`;
        requireCounter += 1;
      }
      bindNamespace(far, localName);
      return prefix + localName;
    },
  );
  // A destructure, member alias or plain alias off a bound
  // namespace carries the exported evidence under the plain local
  // name.
  const namespaceQueue = [...namespaces];
  for (let queueAt = 0; queueAt < namespaceQueue.length; queueAt += 1) {
    const [localName, far] = namespaceQueue[queueAt];
    const escaped = localName.replace(/\./g, '\\.');
    const fromNamespace = new RegExp(
      String.raw`\b(?:const|let|var)\s*\{([^}]*)\}\s*=\s*${escaped}\b`, 'g');
    for (const match of rewritten.matchAll(fromNamespace)) {
      for (const { from, to } of parseDestructureList(match[1])) bind(far, from, to);
    }
    const memberAlias = new RegExp(
      String.raw`\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*${escaped}\.([A-Za-z_$][\w$]*)\b`, 'g');
    for (const match of rewritten.matchAll(memberAlias)) bind(far, match[2], match[1]);
    const plainAlias = new RegExp(
      String.raw`\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*${escaped}\s*(?=[;,})]|$)`, 'g');
    for (const match of rewritten.matchAll(plainAlias)) {
      if (match[1] !== localName && !namespaces.has(match[1])) {
        bindNamespace(far, match[1]);
        namespaceQueue.push([match[1], far]);
      }
    }
  }
  // A parenthesized awaited member reads through a synthetic
  // namespace name in the rewritten text the spread and mutation
  // scans see, so spreading or calling it counts the same way.
  let counter = 0;
  rewritten = rewritten.replace(
    /\(\s*await\s+import\s*\(\s*['"]([^'"]+)['"]\s*\)\s*\)/g,
    (whole, spec) => {
      const far = farFor(spec);
      if (!far) return whole;
      let localName = `__dynamicImport${counter}`;
      counter += 1;
      while (text.includes(localName)) {
        localName = `__dynamicImport${counter}`;
        counter += 1;
      }
      bindNamespace(far, localName);
      return localName;
    },
  );
  return { definitions, helpers, text: rewritten };
}

// Collects production files under a directory, once each. A
// symlinked directory or file inside the root is an alias for a
// file the walk may already have, so directories are visited by
// real path and files are kept by device and inode, which also
// folds a hard link. Without that, a loop symlink to the root
// counts one file until path limits stop it and an alias counts
// it twice. The caller walks plain entries first, so a file keeps
// its real name over an alias name. Exclusion is judged on the
// real path too, never the entry spelling, so an alias to a test
// folder or to node_modules stays excluded and an alias file
// cannot rename a text file or a test file into production.
function realSegments(path, root) {
  try {
    const rel = relative(realpathSync(root), realpathSync(path));
    if (rel === '') return [];
    if (rel === '..' || rel.startsWith('..' + sep)) return null;
    return rel.split(sep);
  } catch { return null; }
}

function isExcludedDir(segments) {
  return segments === null
    || segments.some((part) => part === 'test' || part === 'node_modules');
}

function collectFiles(dir, root, files, seenDirs, followSymlinks) {
  let realDir;
  try { realDir = realpathSync(dir); } catch { return; }
  if (seenDirs.has(realDir)) return;
  seenDirs.add(realDir);
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const entryPath = join(dir, entry.name);
    const isLink = entry.isSymbolicLink();
    if (isLink && !followSymlinks) continue;
    let entryIsDirectory = entry.isDirectory();
    let entryIsFile = entry.isFile();
    if (isLink) {
      try {
        const stat = statSync(entryPath);
        entryIsDirectory = stat.isDirectory();
        entryIsFile = stat.isFile();
      } catch { entryIsDirectory = false; entryIsFile = false; }
    }
    if (entryIsDirectory) {
      if (!isExcludedDir(realSegments(entryPath, root))) {
        collectFiles(entryPath, root, files, seenDirs, followSymlinks);
      }
    } else if (entryIsFile) {
      const segments = realSegments(entryPath, root);
      if (segments === null || segments.length === 0
        || isExcludedDir(segments.slice(0, -1))
        || !isProductionFile(segments[segments.length - 1])) continue;
      let key;
      try {
        const stat = statSync(entryPath);
        key = `${stat.dev}:${stat.ino}`;
      } catch { continue; }
      if (key === OWN_FILE_KEY) continue;
      if (!files.has(key)) files.set(key, entryPath);
    }
  }
}

function scanFile(path, root, counts) {
  let sites = 0;
  // Comments blanked and computed outcome keys read as the field
  // they name, once, so every scan below sees the same shape.
  const text = normalizeComputedKeys(blankComments(readFileSync(path, 'utf8')));
  // Placeholder calls count only while the file defines the
  // helper returning ok true. Once the helper returns ok false
  // with a named reason, its call sites are honest shapes. The
  // helper definition may itself be split across lines.
  const helperSuccess = /\bplaceholder\s*=[^;]{0,200}?\bok\s*:\s*(?:true|!0|!!1)\b/.test(text);
  for (const line of text.split('\n')) {
    // Full-line comments name the shape, they do not return it.
    if (line.trimStart().startsWith('//')) continue;
    // Queued true beside placeholder counts even with sent false,
    // because queued still reads as accepted. Any other sent false
    // line is honest however ok reads beside it.
    const queued = SITE_PATTERNS[4].test(line);
    if (!queued && /\bsent\s*:\s*(?:false|!1|!!0)\b/.test(line)) continue;
    const patterns = helperSuccess ? SITE_PATTERNS : SITE_PATTERNS.slice(1);
    // A mock success guarded on the same line by the explicit
    // local mock opt-in is a configured local mode, not a
    // placeholder. An unguarded mock success still counts.
    const guardedMock = /\blocalMock\(\)/.test(line);
    if (!guardedMock && (queued || patterns.some((pattern) => pattern.test(line)))) sites += 1;
  }
  const imported = importedBindings(text, path, root);
  sites += countMultilineSites(text);
  sites += countSpreadSites(imported.text, imported.definitions);
  sites += countMutationSites(imported.text, imported);
  if (sites > 0) counts[relative(root, path).split(sep).join('/')] = sites;
}

// Counts placeholder success sites under rootDir, by file path relative
// to rootDir with forward slashes. Files with no site are absent.
export function scanPlaceholderSuccess(rootDir) {
  const counts = {};
  const files = new Map();
  const seenDirs = new Set();
  collectFiles(rootDir, rootDir, files, seenDirs, false);
  // Second pass follows symlinks inside the root for files the
  // plain walk could not reach. Kept files carry over, so an alias
  // adds nothing the real path already gave, and a fresh visited
  // set stops a loop in this pass too.
  collectFiles(rootDir, rootDir, files, new Set(), true);
  // A test-named file, a file under a test folder and a file
  // under node_modules that a scanned file imports are
  // production in effect, whatever the path says, so they join
  // the scan and their own imports are followed the same way.
  // A file in an excluded tree that nothing scanned imports
  // stays excluded, so honest tests never count.
  const queue = [...files.values()];
  for (let at = 0; at < queue.length; at += 1) {
    let text;
    try { text = readFileSync(queue[at], 'utf8'); } catch { continue; }
    const specs = [
      ...text.matchAll(/\bfrom\s*['"]([^'"]+)['"]/g),
      ...text.matchAll(/\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)/g),
      ...text.matchAll(/\brequire\s*\(\s*['"`]([^'"`]+)['"`]\s*\)/g),
    ].map((match) => match[1]);
    for (const spec of specs) {
      const target = resolveImport(spec, queue[at], rootDir);
      if (!target) continue;
      const segments = realSegments(target, rootDir);
      if (segments === null || segments.length === 0) continue;
      const name = segments[segments.length - 1];
      if (!new RegExp(`\\.(?:${PRODUCTION_EXTENSIONS.join('|')})$`, 'i').test(name)) continue;
      let key;
      try {
        const stat = statSync(target);
        key = `${stat.dev}:${stat.ino}`;
      } catch { continue; }
      if (key === OWN_FILE_KEY || files.has(key)) continue;
      files.set(key, target);
      queue.push(target);
    }
  }
  for (const path of files.values()) scanFile(path, rootDir, counts);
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
