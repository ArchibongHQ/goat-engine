// Real frontend caller for the prepared-heads readiness contract.
// Purpose: prove featured 12 first, adopted 51 rows, mobile motion
// and unavailable verbatim from observed artefacts, never asserted
// booleans. The board must be the real loaded board for today in
// Nigerian time, bound by date, source and generation to what
// the closeout caller expected; a withheld, stale or hand-made board fails
// closed by name. Featured order is derived from the subscriber
// files on disk: the featured renderer in index.html and app.js
// must be bound to the featured rows, or that proof stays missing
// by name. Mobile motion needs
// a bound device proof artefact beside the code; code presence
// alone is never device proof. No spend is allowed from this
// caller alone, and other surfaces stay missing and named.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { BOARD_51_DEFS } from '../board-product/src/index.js';
import { boardForTier } from './board-feed.mjs';
import {
  frontendEvidence, preparedHeadsFromSources,
} from './prepared-heads.mjs';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap
const BOARD_DATE = /^\d{4}-\d{2}-\d{2}$/;
const HERE = dirname(fileURLToPath(import.meta.url));

const lagosDate = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

// Board binding: date today in Africa/Lagos, status published,
// source and generation named, and all matching the binding the
// closeout caller expected from an independent operator record.
// Date and source alone cannot tell a republished board from the
// expected one, so generation is part of the binding.
function boardBinding(board, expected, nowMs) {
  const b = obj(board);
  const e = obj(expected);
  const generation = b.generationId || b.generation_id
    || b.board_generation || obj(b.freeTrialClaim).generationId;
  const binding = {
    board_date: typeof b.date === 'string' ? b.date : null,
    board_status: typeof b.status === 'string' ? b.status : null,
    source_id: nonEmpty(b.source) ? b.source : null,
    generation_id: nonEmpty(generation) ? generation : null,
    expected_date: lagosDate(nowMs),
    bound: false,
    reason: null,
  };
  if (!BOARD_DATE.test(binding.board_date || '')) {
    binding.reason = 'board_date_missing_or_invalid';
  } else if (binding.board_date !== binding.expected_date) {
    binding.reason = 'board_date_stale';
  } else if (binding.board_status !== 'published') {
    binding.reason = 'board_not_published';
  } else if (!binding.source_id) {
    binding.reason = 'board_source_missing';
  } else if (!binding.generation_id) {
    binding.reason = 'board_generation_missing';
  } else if (e.board_date !== binding.board_date
    || e.source_id !== binding.source_id
    || e.generation_id !== binding.generation_id) {
    binding.reason = 'board_binding_mismatch';
  } else {
    binding.bound = true;
  }
  return binding;
}

// Comments never count as proof. Markup and script are read with
// comments stripped, and a hidden container earns no section.
const stripHtmlComments = (text) => text.replace(/<!--[\s\S]*?-->/g, '');

// Dead text never counts as proof either. Renderer proof is read
// from code with comments removed and every string, template and
// regex literal masked, so renderer-shaped text sitting inside a
// literal earns nothing. Two literal shapes survive masking
// because live renderer code needs them and neither can smuggle
// code: a literal whose whole content is exactly a container id
// (the $('featured12') argument), and a literal carrying the
// named featured empty-state words, which only counts beside a
// live assignment and a live board featured read. Template
// expressions are code and stay readable; their text parts mask.
const CONTAINER_IDS = new Set(['featured12', 'featuredSlips', 'boardSlips']);
const EMPTY_STATE_TEXT = /No featured|featured12-empty|featured[\s\S]{0,80}empty/i;

function maskJsLiterals(text, preserved = new Set()) {
  const src = typeof text === 'string' ? text : '';
  let out = '';
  let i = 0;
  // Whether a slash here can open a regex literal: true after an
  // operator, opener or keyword, false after a value (division).
  let regexAllowed = true;
  const stack = []; // template expression brace depths
  while (i < src.length) {
    const ch = src[i];
    const next = src[i + 1] || '';
    if (ch === '/' && next === '/') {
      while (i < src.length && src[i] !== '\n') i += 1;
      continue;
    }
    if (ch === '/' && next === '*') {
      i += 2;
      while (i < src.length && !(src[i] === '*' && src[i + 1] === '/')) i += 1;
      i += 2;
      out += ' ';
      continue;
    }
    if (ch === "'" || ch === '"') {
      let j = i + 1;
      let content = '';
      while (j < src.length && src[j] !== ch && src[j] !== '\n') {
        if (src[j] === '\\') { content += src[j + 1] || ''; j += 2; }
        else { content += src[j]; j += 1; }
      }
      if (CONTAINER_IDS.has(content) || preserved.has(content)
        || /^[a-z][\w\s.#>~+[\]=*'-]*\bsection\b[\w\s.#>~+[\]=*'-]*$/i.test(content)) {
        out += ch + content + ch;
      } else if (EMPTY_STATE_TEXT.test(content)) out += "'featured12-empty'";
      else out += ch + ch;
      i = j + 1;
      regexAllowed = false;
      continue;
    }
    if (ch === '`') {
      let j = i + 1;
      let content = '';
      let hasExpr = false;
      let closed = false;
      while (j < src.length) {
        if (src[j] === '\\') { content += src[j + 1] || ''; j += 2; continue; }
        if (src[j] === '`') { closed = true; break; }
        if (src[j] === '$' && src[j + 1] === '{') { hasExpr = true; break; }
        content += src[j];
        j += 1;
      }
      if (!hasExpr) {
        if (CONTAINER_IDS.has(content) || preserved.has(content)) out += '`' + content + '`';
        else if (EMPTY_STATE_TEXT.test(content)) out += "'featured12-empty'";
        else out += '``';
        i = closed ? j + 1 : j;
        regexAllowed = false;
        continue;
      }
      // Template with expressions: mask the text part, then read
      // the expression as code until its closing brace.
      out += EMPTY_STATE_TEXT.test(content) ? "'featured12-empty'+(" : '``+(';
      stack.push(1);
      i = j + 2;
      regexAllowed = true;
      continue;
    }
    if (ch === '{' && stack.length) stack[stack.length - 1] += 1;
    if (ch === '}' && stack.length) {
      stack[stack.length - 1] -= 1;
      if (stack[stack.length - 1] === 0) {
        stack.pop();
        out += ')';
        i += 1;
        // Resume the template text after the expression.
        let j = i;
        let content = '';
        let hasExpr = false;
        let closed = false;
        while (j < src.length) {
          if (src[j] === '\\') { content += src[j + 1] || ''; j += 2; continue; }
          if (src[j] === '`') { closed = true; break; }
          if (src[j] === '$' && src[j + 1] === '{') { hasExpr = true; break; }
          content += src[j];
          j += 1;
        }
        if (EMPTY_STATE_TEXT.test(content)) out += "+'featured12-empty'";
        if (hasExpr) {
          out += '+(';
          stack.push(1);
          i = j + 2;
          regexAllowed = true;
        } else {
          i = closed ? j + 1 : j;
          regexAllowed = false;
        }
        continue;
      }
    }
    if (ch === '/' && regexAllowed) {
      let j = i + 1;
      let inClass = false;
      let closed = false;
      while (j < src.length && src[j] !== '\n') {
        if (src[j] === '\\') { j += 2; continue; }
        if (src[j] === '[') inClass = true;
        else if (src[j] === ']') inClass = false;
        else if (src[j] === '/' && !inClass) { closed = true; break; }
        j += 1;
      }
      if (closed) {
        j += 1;
        while (j < src.length && /[a-z]/i.test(src[j])) j += 1;
        out += '/x/';
        i = j;
        regexAllowed = false;
        continue;
      }
    }
    out += ch;
    if (/[\w$]/.test(ch)) {
      // A word: regex may follow only after a keyword such as
      // return; read the whole word to decide.
      let j = i;
      while (j < src.length && /[\w$]/.test(src[j])) j += 1; // rule-map: D36 effect=cap
      const word = src.slice(i, j);
      out = out.slice(0, -1) + word;
      regexAllowed = /^(?:return|typeof|case|delete|void|in|of|new|yield|await|else|do)$/.test(word);
      i = j;
      continue;
    }
    if (!/\s/.test(ch)) regexAllowed = !')]}'.includes(ch);
    i += 1;
  }
  return out;
}

// The identifier a text ends with, or undefined when it ends
// with anything else. Equivalent to matching
// /([A-Za-z_$][\w$]*)$/ but scanned backwards from the end:
// the regex rescans the whole file for every parenthesis it is
// asked about, which made observing the real app.js take
// minutes on 30 Dec 2026. Only the trailing word run is read.
function trailingIdentifier(text, end = text.length) {
  let start = end;
  while (start > 0 && /[\w$]/.test(text[start - 1])) start -= 1;
  while (start < end && !/[A-Za-z_$]/.test(text[start])) {
    start += 1;
  }
  return start < end ? text.slice(start, end) : undefined;
}

// Named limit, 30 Dec 2026: this hand-written scope collector
// is quadratic on a full subscriber bundle. Observing the real
// app.js (about 52 KB) took minutes and blocked the owner
// closeout route, so analysis above this size refuses and the
// proof stays missing by name, ready false and spend false.
// The parser-based scope replacement must lift this bound and
// prove the real bundle promptly before featured or adopted
// renderer proof can be earned from it. Refusing is the safe
// direction: no proof is granted that was not checked.
const MAX_ANALYSED_JS = 16384; // rule-map: D36 effect=gate
const analysableJs = (js) => typeof js === 'string'
  && js.length <= MAX_ANALYSED_JS; // rule-map: D36 effect=cap

// A container hidden by class or stylesheet earns no section,
// the same as one hidden by attribute or inline style. The class
// names below are the hiding utilities this app and common
// frameworks use; refusing them fails closed by name.
const HIDDEN_CLASSES = new Set([
  'hidden', 'visually-hidden', 'sr-only', 'invisible', 'hide',
  'is-hidden', 'd-none', 'display-none', 'opacity-0',
]);

// Attributes are read quoted or unquoted alike: class=hidden
// hides exactly as class="hidden" does, and a boolean attribute
// such as hidden carries the empty string.
function tagAttributes(tag) {
  const attrs = new Map();
  const body = String(tag).replace(/^<\/?[a-z][\w-]*/i, '');
  for (const match of body.matchAll(
    /([a-z][\w-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+)))?/gi)) {
    attrs.set(match[1].toLowerCase(),
      match[2] ?? match[3] ?? match[4] ?? '');
  }
  return attrs;
}

function tagAttribute(tag, name) {
  const attrs = tagAttributes(tag);
  return attrs.has(name) ? attrs.get(name) : null;
}

function tagName(tag) {
  const match = /^<\/?([a-z][\w-]*)/i.exec(String(tag));
  return match ? match[1].toLowerCase() : '';
}

// Declarations that hide an element, in a style attribute or a
// stylesheet rule body. Opacity zero and content-visibility
// hidden hide as surely as display none, so all are read.
const HIDING_PROPS = [
  'display', 'visibility', 'content-visibility', 'opacity',
];

function declarationHides(prop, value) {
  const v = String(value).trim().toLowerCase();
  if (prop === 'display') return v === 'none';
  if (prop === 'visibility') return v === 'hidden' || v === 'collapse';
  if (prop === 'content-visibility') return v === 'hidden';
  if (prop === 'opacity') return /^0(?:\.0+)?%?$/.test(v);
  return false;
}

// The hiding-relevant declarations in a rule body or style
// attribute, last one per property, with !important kept so the
// cascade below can weigh a showing rule against a hiding one.
function hidingDeclarations(text) {
  const found = new Map();
  for (const part of String(text || '').split(';')) {
    const match = /^\s*([a-z-]+)\s*:\s*(.+?)\s*$/i.exec(part);
    if (!match) continue;
    const prop = match[1].toLowerCase();
    if (!HIDING_PROPS.includes(prop)) continue;
    const important = /!important\s*$/i.test(match[2]);
    found.set(prop, {
      value: match[2].replace(/!important\s*$/i, '').trim(),
      important,
    });
  }
  return found;
}

function declarationsHide(text) {
  return [...hidingDeclarations(text)]
    .some(([prop, decl]) => declarationHides(prop, decl.value));
}

// Whether one compound selector can match this element. Every
// simple selector in the compound must be able to match: the
// element name or universal selector at the front, each id,
// class and attribute selector, quoted or unquoted. A rule such
// as section{display:none}, *{display:none} or
// [data-hide]{display:none} therefore hides a matching
// container or ancestor exactly as #featured12{display:none}
// does, while section#other or div.promo against a section
// container does not. Pseudo classes are read as able to match,
// so :not(...) and state selectors fail closed rather than
// earning a section the stylesheet may hide.
function compoundMatchesElement(compound, tag) {
  const attrs = tagAttributes(tag);
  const classes = new Set((attrs.get('class') || '')
    .split(/\s+/).filter(Boolean));
  // Functional pseudo contents are not simple selectors of this
  // element; drop them and let the rest decide, fail closed.
  const rest = String(compound)
    .replace(/::?[a-z-]+\([^)]*\)/gi, '');
  const element = /^(\*|[a-z][\w-]*)/i.exec(rest.trim());
  if (element && element[1] !== '*'
    && element[1].toLowerCase() !== tagName(tag)) return false;
  for (const match of rest.matchAll(/#([\w-]+)/g)) {
    if (attrs.get('id') !== match[1]) return false;
  }
  for (const match of rest.matchAll(/\.([\w-]+)/g)) {
    if (!classes.has(match[1])) return false;
  }
  for (const match of rest.matchAll(
    /\[([\w-]+)\s*(?:([~|^$*]?=)\s*(?:"([^"]*)"|'([^']*)'|([\w-]+)))?\s*\]/g)) {
    const name = match[1].toLowerCase();
    if (!attrs.has(name)) return false;
    if (!match[2]) continue;
    const actual = attrs.get(name);
    const value = match[3] ?? match[4] ?? match[5] ?? '';
    const ok = match[2] === '=' ? actual === value
      : match[2] === '~=' ? actual.split(/\s+/).includes(value)
        : match[2] === '|=' ? actual === value
          || actual.startsWith(`${value}-`)
          : match[2] === '^=' ? value !== '' && actual.startsWith(value)
            : match[2] === '$=' ? value !== '' && actual.endsWith(value)
              : value !== '' && actual.includes(value);
    if (!ok) return false;
  }
  return true;
}

// Rough specificity of one compound, enough to weigh a hiding
// rule against a showing rule for the same element: ids first,
// then classes, attributes and pseudo classes, then elements.
function compoundSpecificity(compound) {
  const ids = (compound.match(/#[\w-]+/g) || []).length;
  const mids = (compound.match(/\.[\w-]+|\[[^\]]*\]|::?[a-z-]+/gi)
    || []).length;
  const elements = /^(\*|[a-z][\w-]*)/i.test(compound.trim())
    && !compound.trim().startsWith('*') ? 1 : 0;
  return [ids, mids, elements];
}

// Split one selector into compounds and the combinators between
// them, respecting attribute brackets and functional pseudo
// parentheses. Whitespace is the descendant combinator.
function splitSelector(selector) {
  const compounds = [];
  const combinators = [];
  let current = '';
  let depth = 0;
  let quote = '';
  const text = String(selector).trim();
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quote) {
      current += ch;
      if (ch === quote) quote = '';
      continue;
    }
    if (ch === '"' || ch === "'") { quote = ch; current += ch; continue; }
    if (ch === '[' || ch === '(') depth += 1;
    if (ch === ']' || ch === ')') depth -= 1;
    if (depth === 0 && '>+~'.includes(ch)) {
      if (current.trim()) compounds.push(current.trim());
      combinators.push(ch);
      current = '';
      continue;
    }
    if (depth === 0 && /\s/.test(ch)) {
      if (current.trim()) {
        compounds.push(current.trim());
        combinators.push(' ');
        current = '';
      }
      continue;
    }
    current += ch;
  }
  if (current.trim()) compounds.push(current.trim());
  // A combinator written with spaces around it records twice;
  // keep the explicit one and drop the descendant marker.
  const clean = [];
  for (const comb of combinators) {
    if (comb === ' ' && clean.length
      && '>+~'.includes(clean[clean.length - 1])) continue;
    if (comb !== ' ' && clean[clean.length - 1] === ' ') {
      clean[clean.length - 1] = comb;
      continue;
    }
    clean.push(comb);
  }
  return { compounds, combinators: clean.slice(0, compounds.length - 1) };
}

function selectorSpecificity(compounds) {
  return compounds.reduce((total, compound) => {
    const spec = compoundSpecificity(compound);
    return [total[0] + spec[0], total[1] + spec[1],
      total[2] + spec[2]];
  }, [0, 0, 0]);
}

// Whether the full selector context can match this element under
// these ancestors, outermost first. The last compound must match
// the element, a child combinator must match the immediate
// ancestor, and a descendant combinator must match some ancestor
// above the compounds already placed. Sibling combinators cannot
// be proven from ancestors alone and never match here, so a
// showing rule that needs a sibling earns nothing.
function selectorContextMatches(selector, tag, ancestors = []) {
  const { compounds, combinators } = splitSelector(selector);
  if (compounds.length === 0) return false;
  if (!compoundMatchesElement(compounds[compounds.length - 1], tag)) {
    return false;
  }
  let limit = ancestors.length; // rule-map: D36 effect=cap
  for (let i = compounds.length - 2; i >= 0; i -= 1) { // rule-map: D36 effect=cap
    const comb = combinators[i] || ' ';
    if (comb === '+' || comb === '~') return false;
    if (comb === '>') {
      if (limit === 0 // rule-map: D36 effect=gate
        || !compoundMatchesElement(compounds[i], ancestors[limit - 1])) {
        return false;
      }
      limit -= 1; // rule-map: D36 effect=gate
      continue;
    }
    let found = -1;
    for (let j = limit - 1; j >= 0; j -= 1) { // rule-map: D36 effect=cap
      if (compoundMatchesElement(compounds[i], ancestors[j])) {
        found = j;
        break;
      }
    }
    if (found < 0) return false;
    limit = found; // rule-map: D36 effect=gate
  }
  return true;
}

// Stylesheet rules with their conditional context. A rule inside
// a media, supports, container, layer or scope block is marked
// conditional: its hiding declarations still fail closed, but
// its showing declarations earn nothing, because this static
// proof cannot show the condition applies. Font, keyframe and
// page blocks carry no element rules and are skipped whole.
let cssRulesCache = { css: null, rules: null };
function parseCssRules(css) {
  if (cssRulesCache.css === css) return cssRulesCache.rules;
  const rules = [];
  let order = 0;
  const parseBlock = (text, conditional) => {
    let i = 0;
    while (i < text.length) {
      let j = i;
      let quote = '';
      while (j < text.length) {
        const ch = text[j];
        if (quote) { if (ch === quote) quote = ''; }
        else if (ch === '"' || ch === "'") quote = ch;
        else if (ch === '{' || ch === ';') break;
        j += 1;
      }
      if (j >= text.length) break;
      if (text[j] === ';') { i = j + 1; continue; }
      const prelude = text.slice(i, j).trim();
      let depth = 1;
      let k = j + 1;
      quote = '';
      while (k < text.length && depth > 0) {
        const ch = text[k];
        if (quote) { if (ch === quote) quote = ''; }
        else if (ch === '"' || ch === "'") quote = ch;
        else if (ch === '{') depth += 1;
        else if (ch === '}') depth -= 1;
        k += 1;
      }
      const body = text.slice(j + 1, depth === 0 ? k - 1 : k);
      i = k;
      if (!prelude) continue;
      if (prelude.startsWith('@')) {
        const name = (/^@([\w-]+)/.exec(prelude) || [])[1] || '';
        if (['font-face', 'keyframes', '-webkit-keyframes', 'page',
          'property', 'counter-style'].includes(name.toLowerCase())) {
          continue;
        }
        parseBlock(body, true);
        continue;
      }
      order += 1;
      rules.push({ selectorText: prelude, body, conditional, order });
    }
  };
  parseBlock(String(css || '').replace(/\/\*[\s\S]*?\*\//g, ''), false);
  cssRulesCache = { css, rules };
  return rules;
}

// Stylesheet hiding for one element, cascade included: a rule
// whose last compound selector can match it contributes its
// hiding declarations, and per property the winning declaration
// decides, !important first, then full-selector specificity,
// then source order. A showing declaration counts only when the
// full selector context can match this element under its
// ancestors, the rule is not conditional, and the selector
// carries no pseudo class this proof cannot evaluate, so
// .wrap #featured12{display:block} earns nothing without a wrap
// ancestor and a media-query showing rule earns nothing at all.
// Hiding declarations keep failing closed on the last compound
// alone. An inline declaration beats the stylesheet unless the
// stylesheet rule is !important.
function stylesheetHides(css, tag, inline = new Map(), ancestors = []) {
  const winners = new Map();
  for (const rule of parseCssRules(css)) {
    const decls = hidingDeclarations(rule.body);
    if (decls.size === 0) continue;
    for (const selector of rule.selectorText.split(',')) {
      const { compounds } = splitSelector(selector);
      const last = compounds[compounds.length - 1] || '';
      if (!last || !compoundMatchesElement(last, tag)) continue;
      const context = selectorContextMatches(selector, tag, ancestors);
      const pseudo = compounds.some((compound) => compound.includes(':'));
      const spec = selectorSpecificity(compounds);
      for (const [prop, decl] of decls) {
        const showing = !declarationHides(prop, decl.value);
        if (showing && (rule.conditional || !context || pseudo)) continue;
        const prev = winners.get(prop);
        const wins = !prev
          || (decl.important && !prev.important)
          || (decl.important === prev.important
            && (spec[0] > prev.spec[0]
              || (spec[0] === prev.spec[0] && spec[1] > prev.spec[1])
              || (spec[0] === prev.spec[0] && spec[1] === prev.spec[1]
                && (spec[2] > prev.spec[2]
                  || (spec[2] === prev.spec[2]
                    && rule.order >= prev.order)))));
        if (wins) winners.set(prop, { ...decl, spec, order: rule.order });
      }
    }
  }
  return [...winners].some(([prop, decl]) => {
    if (!declarationHides(prop, decl.value)) return false;
    const inlineDecl = inline.get(prop);
    if (inlineDecl && !decl.important
      && !declarationHides(prop, inlineDecl.value)) return false;
    return true;
  });
}

// One element hidden by attribute, class, inline style or
// stylesheet. Used for the container and every ancestor, so
// moving the hiding class, element rule or attribute one level
// up earns nothing either. Attributes count unquoted alike.
function tagHidden(tag, css, ancestors = []) {
  const attrs = tagAttributes(tag);
  const classes = (attrs.get('class') || '')
    .split(/\s+/).filter(Boolean);
  const inline = hidingDeclarations(attrs.get('style') || '');
  return attrs.has('hidden')
    || (attrs.get('aria-hidden') || '').toLowerCase() === 'true'
    || [...inline].some(([prop, decl]) =>
      declarationHides(prop, decl.value))
    || classes.some((name) => HIDDEN_CLASSES.has(name.toLowerCase()))
    || stylesheetHides(css, tag, inline, ancestors);
}

const VOID_TAGS = new Set([
  'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
  'link', 'meta', 'param', 'source', 'track', 'wbr',
]);

// Whether the code at one index sits in a scope that can run:
// top level, or the innermost function range containing it when
// that range is reachable. A match inside a never-called
// function is dead code and earns no proof, wherever it sits.
function scopeReachableAt(ranges, reachable, index) {
  let best = null;
  for (const range of ranges) {
    if (index >= range.start && index < range.end
      && (!best || range.end - range.start < best.end - best.start)) {
      best = range;
    }
  }
  return !best || reachable.has(best);
}

// The router toggle that activates one tab section, read from
// masked live code so a comment or string earns nothing. It must
// be tied to this section: either a direct lookup by this
// section id with the classList call directly on that element,
// no intervening member access or operator, adding the on class
// or toggling it with no force argument or a provably true one,
// or an iteration over a section selector whose context can
// match this section under its ancestors, toggling on by exactly
// comparing each section id to the route. A forced-off toggle, a
// toggle on the parent, an untied element beside the lookup, a
// comparison widened or narrowed by another operator and a
// toggle inside a scope nothing can reach all earn nothing,
// because none of them shows this section.
function routerToggleBound(js, tag, ancestors) {
  const id = tagAttribute(tag, 'id');
  if (!id) return false;
  const code = maskJsLiterals(js, new Set(['on', id]));
  const ranges = functionRanges(code);
  const reachable = reachableRanges(code, ranges);
  const esc = id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const direct = new RegExp(
    `(?:\\$\\(\\s*['"]${esc}['"]\\s*\\)`
    + `|getElementById\\(\\s*['"]${esc}['"]\\s*\\))`
    + `\\s*(?:\\?\\.|\\.)classList\\.(toggle|add)`
    + `\\(\\s*['"]on['"]\\s*(?:,([^)]*))?\\)`, 'g');
  for (const match of code.matchAll(direct)) {
    if (!scopeReachableAt(ranges, reachable, match.index)) continue;
    if (match[1] === 'add') return true;
    const force = (match[2] || '').trim();
    if (force === '' || force === 'true') return true;
  }
  const route = '[A-Za-z_$][\\w$]*(?:\\.[A-Za-z_$][\\w$]*)*';
  const iterate = new RegExp(
    "querySelectorAll\\(\\s*['\"]([^'\"]*\\bsection\\b[^'\"]*)['\"]\\s*\\)"
    + "\\s*\\.forEach\\(\\s*(?:function\\s*)?\\(?\\s*"
    + "([A-Za-z_$][\\w$]*)\\s*(?:,[^)]*)?\\)?\\s*(?:=>)?\\s*\\{?\\s*"
    + "\\2\\.classList\\.toggle\\(\\s*['\"]on['\"]\\s*,\\s*"
    + `(?:\\2\\.id\\s*===\\s*${route}|${route}\\s*===\\s*\\2\\.id)`
    + "\\s*\\)", 'g');
  for (const match of code.matchAll(iterate)) {
    if (!scopeReachableAt(ranges, reachable, match.index)) continue;
    if (selectorContextMatches(match[1], tag, ancestors)) return true;
  }
  return false;
}

// A tab section hidden by an element rule is not permanently
// hidden when the stylesheet shows it under an added class and
// the router code toggles that class onto the section whose id
// matches the route: the board section is reachable at its
// hash, and order inside it is real order. Without both the
// showing rule and the tied toggle code, the ancestor hides as
// usual. Inline hiding and aria-hidden refuse outright, because
// adding the on class removes neither. The container itself
// never gets this allowance.
function ancestorActivatable(tag, css, js, ancestors = []) {
  if (tagName(tag) !== 'section' || !js) return false;
  const attrs = tagAttributes(tag);
  const inline = hidingDeclarations(attrs.get('style') || '');
  if (!attrs.get('id')
    || attrs.has('hidden')
    || (attrs.get('aria-hidden') || '').toLowerCase() === 'true'
    || [...inline].some(([prop, decl]) =>
      declarationHides(prop, decl.value))
    || (attrs.get('class') || '').split(/\s+/)
      .some((name) => HIDDEN_CLASSES.has(name.toLowerCase()))) {
    return false;
  }
  if (!stylesheetHides(css, tag, inline, ancestors)) return false;
  const shown = tag.replace(/^(<section\b[^>]*?)\/?>$/i,
    (whole, open) => (attrs.has('class')
      ? open.replace(/class=(["'])([^"']*)\1/i,
        (m, q, value) => `class=${q}${value} on${q}`)
        .replace(/class=([^\s>"']+)/i, 'class="$1 on"')
      : `${open} class="on"`) + '>');
  if (stylesheetHides(css, shown, inline, ancestors)) return false;
  return routerToggleBound(js, tag, ancestors);
}

function visibleContainerAt(html, idPattern, css, js = '') {
  const idRe = new RegExp(`^(?:${idPattern})$`, 'i');
  const stack = [];
  for (const match of html.matchAll(
    /<(\/?)([a-z][\w-]*)\b[^>]*?(\/?)>/gi)) {
    const tag = match[0];
    const name = match[2].toLowerCase();
    if (match[1] === '/') {
      const at = stack.map((entry) => entry.name).lastIndexOf(name);
      if (at >= 0) stack.length = at;
      continue;
    }
    const ancestors = stack.map((entry) => entry.tag);
    const id = tagAttribute(tag, 'id');
    const section = tagAttribute(tag, 'data-section');
    if ((id && idRe.test(id)) || (section && idRe.test(section))) {
      const hiddenByAncestor = stack.some((entry) => entry.hidden);
      return hiddenByAncestor || tagHidden(tag, css, ancestors)
        ? -1 : match.index;
    }
    if (!VOID_TAGS.has(name) && match[3] !== '/') {
      stack.push({
        name,
        tag,
        hidden: name === 'template'
          || (tagHidden(tag, css, ancestors)
            && !ancestorActivatable(tag, css, js, ancestors)),
      });
    }
  }
  return -1;
}

// Rendered section order from subscriber markup. A visible
// featured container must appear before the visible adopted
// board slips container. Exported pure so the order rule is
// testable without pretending the current markup has a featured
// section it does not have.
export function parseRenderedSections(html, css = '', js = '') {
  // Oversized bundle: router proof is not analysed, so a hidden
  // section stays hidden and earns no order. See MAX_ANALYSED_JS.
  if (!analysableJs(js)) js = '';
  const text = stripHtmlComments(typeof html === 'string' ? html : '');
  // Inline style blocks hide a container the same way the app
  // stylesheet does, so both are read before a section is earned.
  const inlineCss = [...text.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi)]
    .map((match) => match[1]).join('\n');
  const allCss = `${inlineCss}\n${typeof css === 'string' ? css : ''}`;
  // Script and style text is not markup: a container named only
  // inside a script string earns no section.
  const markup = text
    .replace(/<style[^>]*>[\s\S]*?<\/style>/gi, '')
    .replace(/<script[^>]*>[\s\S]*?<\/script>/gi, '');
  const featuredAt = visibleContainerAt(markup, 'featured12|featuredSlips', allCss, js);
  const adoptedAt = visibleContainerAt(markup, 'boardSlips', allCss, js);
  const sections = [];
  if (featuredAt >= 0 && adoptedAt >= 0) { // rule-map: D36 effect=cap
    sections.push(...(featuredAt < adoptedAt
      ? ['featured12', 'adopted51'] : ['adopted51', 'featured12']));
  } else if (adoptedAt >= 0) {
    sections.push('adopted51');
  } else if (featuredAt >= 0) {
    sections.push('featured12');
  }
  return sections;
}

// The object a method shorthand belongs to, as a dotted path
// such as view or view.inner, read from the brace that opens
// the object or class holding the method. An object assigned to
// a named local or property path ties the method to that path,
// and a nested object extends the path by its key. A class
// ties only a static method to the class name, because an
// instance method runs on an instance this proof cannot name.
// An object passed, returned or stored in an array has no
// nameable owner, so its methods fail closed: a call on some
// other object with the same method name earns nothing.
function methodOwner(code, matchIndex) {
  const enclosingBrace = (from) => {
    let depth = 0;
    for (let i = from; i >= 0; i -= 1) { // rule-map: D36 effect=cap
      if (code[i] === '}') depth += 1;
      else if (code[i] === '{') {
        if (depth === 0) return i;
        depth -= 1;
      }
    }
    return -1;
  };
  const ownerAtBrace = (brace, depth) => {
    if (brace < 0 || depth > 8) return null;
    const before = code.slice(0, brace);
    const assignedClass = /([A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*=\s*class(?:\s+[A-Za-z_$][\w$]*)?(?:\s+extends\s+[A-Za-z_$][\w$.]*)?\s*$/
      .exec(before);
    if (assignedClass) {
      return {
        owner: assignedClass[1].replace(/\s+/g, ''), classBody: true,
      };
    }
    const klass = /\bclass\s+([A-Za-z_$][\w$]*)(?:\s+extends\s+[A-Za-z_$][\w$.]*)?\s*$/
      .exec(before);
    if (klass) return { owner: klass[1], classBody: true };
    if (/\bclass(?:\s+extends\s+[A-Za-z_$][\w$.]*)?\s*$/.test(before)) {
      return null;
    }
    const assigned = /([A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*=(?![=>])\s*$/
      .exec(before);
    if (assigned) {
      return { owner: assigned[1].replace(/\s+/g, ''), classBody: false };
    }
    const nested = /([A-Za-z_$][\w$]*)\s*:\s*$/.exec(before);
    if (nested) {
      const outer = ownerAtBrace(enclosingBrace(brace - 1), depth + 1);
      return outer && !outer.classBody
        ? { owner: `${outer.owner}.${nested[1]}`, classBody: false }
        : null;
    }
    return null;
  };
  return ownerAtBrace(enclosingBrace(matchIndex), 0);
}

// Every compound assignment operator, longest first where one
// spelling prefixes another, so no spelling of reassignment
// slips past an untie or an overwrite check.
const COMPOUND_OPS = '(?:\\*\\*=|>>>=|<<=|>>=|\\|\\|=|&&=|\\?\\?='
  + '|\\+=|-=|\\*=|\\/=|%=|&=|\\|=|\\^=)';

// Whether masked text binds one name by destructuring, at any
// nesting depth: the name sits inside an object or array
// pattern whose closing bracket is followed by an assignment
// or by a loop of or in. A name read inside a block, an object
// literal or an index expression binds nothing and returns
// false, because no assignment follows its bracket. A name
// that is only a field, a default value or an index inside a
// real pattern still returns true: that reading is wrong in
// the safe direction, refusing proof rather than earning it.
function destructuringAssigns(text, name) {
  const esc = name.replace(/\$/g, '\\$');
  const stack = [];
  let scanned = 0;
  for (const match of String(text).matchAll(
    new RegExp(`\\b${esc}\\b`, 'g'))) {
    while (scanned < match.index) {
      if (text[scanned] === '{' || text[scanned] === '[') {
        stack.push({ open: text[scanned], at: scanned });
      } else if (text[scanned] === '}' || text[scanned] === ']') {
        const want = text[scanned] === '}' ? '{' : '[';
        if (stack.length && stack[stack.length - 1].open === want) {
          stack.pop();
        }
      }
      scanned += 1;
    }
    if (/[\w$.]/.test(text[match.index - 1] || '')) continue;
    for (const entry of stack) {
      const close = entry.open === '{' ? '}' : ']';
      let depth = 0;
      let end = entry.at;
      while (end < text.length) {
        if (text[end] === entry.open) depth += 1;
        else if (text[end] === close) {
          depth -= 1;
          if (depth === 0) break;
        }
        end += 1;
      }
      if (end >= text.length) continue;
      if (/^\s*\)*\s*(?:=(?![=>])|\b(?:of|in)\b)/
        .test(text.slice(end + 1))) return true;
    }
  }
  return false;
}

// Function body ranges in masked code, so assignments can be
// grouped by the execution scope that contains them. A later
// assignment in the same scope overwrites an earlier one; an
// assignment in a separate handler scope, such as the adopted
// loading skeleton, does not overwrite the board render scope.
// Each range records how it can be reached: a name it is bound
// to, whether it is passed inline as a callback, stored on an
// object, exported, or immediately invoked. Every spelling of
// scope records a range, expression-bodied arrows and
// generator, computed-name, private and string-named methods
// alike, because a scope with no range would be judged as
// reachable top-level code and dead code would earn proof. A
// method whose name is computed, private or a masked string
// records no name, so nothing can credit it and it fails
// closed. Cross-scope execution order among reachable scopes
// cannot be proven statically and stays a named limit of this
// proof, but a scope nothing can reach earns no proof at all.
let functionRangesCache = { code: null, ranges: null };
function functionRanges(code) {
  if (functionRangesCache.code === code) {
    return functionRangesCache.ranges;
  }
  const ranges = [];
  // Parameter lists are scanned with a balance counter, never
  // matched by a fixed-depth pattern, so a default value nested
  // at any depth still records its scope. A scope with no range
  // would be judged reachable top-level code, and dead code
  // would earn proof. Masked literals carry no parentheses, so
  // the counter sees only real delimiters.
  const balancedClose = (open) => {
    let depth = 0;
    for (let i = open; i < code.length; i += 1) {
      if (code[i] === '(') depth += 1;
      else if (code[i] === ')') {
        depth -= 1;
        if (depth === 0) return i;
      }
    }
    return -1;
  };
  const candidates = [];
  const headPatterns = [
    // Function declaration or expression, generator or not.
    [0, new RegExp(
      '(?:async\\s+)?function\\s*\\*?\\s*'
      + '([A-Za-z_$][\\w$]*)?\\s*\\(', 'g')],
    // Method. The separator before it may be a newline alone,
    // because a class field needs no semicolon before the next
    // method. A prefix such as static, async, get or set binds
    // to the method name only on the same line: a field named
    // static separated by a newline from the next method is a
    // field, and that method is an instance method, so it
    // fails closed for a class call. An async generator may be
    // written async*name with no space. A computed, private or
    // string name records no name and fails closed.
    [2, new RegExp(
      '(?:^|[{,;}\\n])\\s*(?:static[ \\t]+)?'
      + '(?:(?:async[ \\t]*)?\\*\\s*|async[ \\t]+|(?:get|set)[ \\t]+)?'
      + '(?:([A-Za-z_$][\\w$]*)|#[A-Za-z_$][\\w$]*'
      + "|'[^'\\n]*'|\"[^\"\\n]*\"|\\d+(?:\\.\\d+)?"
      + '|\\[(?:[^\\[\\]]|\\[(?:[^\\[\\]]|\\[[^\\]]*\\])*\\])*\\])'
      + '\\s*\\(', 'g')],
  ];
  for (const [kind, pattern] of headPatterns) {
    for (const match of code.matchAll(pattern)) {
      const open = match.index + match[0].length - 1;
      const close = balancedClose(open);
      if (close < 0) continue;
      let body = close + 1;
      while (body < code.length && /\s/.test(code[body])) body += 1;
      if (code[body] !== '{') continue;
      candidates.push({
        kind, index: match.index, name: match[1] || null,
        bodyStart: body + 1,
      });
    }
  }
  // Arrows: the parameter list, when parenthesised, is found by
  // scanning backwards from the closing parenthesis, so nested
  // defaults at any depth stay inside the scope.
  for (const match of code.matchAll(/=>/g)) {
    let beforeArrow = match.index - 1;
    while (beforeArrow >= 0 && /\s/.test(code[beforeArrow])) {
      beforeArrow -= 1;
    }
    let start = -1;
    if (code[beforeArrow] === ')') {
      let depth = 0;
      for (let i = beforeArrow; i >= 0; i -= 1) { // rule-map: D36 effect=cap
        if (code[i] === ')') depth += 1;
        else if (code[i] === '(') {
          depth -= 1;
          if (depth === 0) { start = i; break; }
        }
      }
    } else {
      const name = trailingIdentifier(code.slice(0, beforeArrow + 1));
      if (name) start = beforeArrow + 1 - name.length;
    }
    if (start < 0) continue;
    let body = match.index + 2;
    while (body < code.length && /\s/.test(code[body])) body += 1;
    const expr = code[body] !== '{';
    candidates.push({
      kind: expr ? 3 : 1, index: start, name: null,
      bodyStart: expr ? body : body + 1,
    });
  }
  const keywords = new Set([
    'if', 'for', 'while', 'switch', 'catch', 'with', 'return',
    'typeof', 'function', 'else', 'do',
  ]);
  for (const candidate of candidates) {
    const { kind } = candidate;
    const match = { index: candidate.index, 1: candidate.name };
    {
      // A keyword name is a method only inside an object or
      // class body with a nameable owner. Elsewhere the same
      // spelling is a control statement, whose block runs with
      // its containing scope and records no range of its own.
      const ownerInfo = kind === 2
        ? methodOwner(code, match.index) : null;
      if (kind === 2 && keywords.has(match[1]) && !ownerInfo) {
        continue;
      }
      const headText = code.slice(match.index, candidate.bodyStart);
      const bodyStart = candidate.bodyStart;
      let end = bodyStart;
      if (kind === 3) {
        // An expression body ends at the first top-level
        // semicolon or comma, or at a closer that belongs to
        // the enclosing expression. Delimiters inside the
        // body balance, so a call, an object or a nested
        // arrow inside it stays inside the range.
        let depth = 0;
        while (end < code.length) {
          const ch = code[end];
          if ('([{'.includes(ch)) depth += 1;
          else if (')]}'.includes(ch)) {
            if (depth === 0) break;
            depth -= 1;
          } else if (depth === 0 && (ch === ';' || ch === ',')) {
            break;
          }
          end += 1;
        }
      } else {
        let depth = 1;
        while (end < code.length && depth > 0) {
          if (code[end] === '{') depth += 1;
          else if (code[end] === '}') depth -= 1;
          end += 1;
        }
      }
      const before = code.slice(Math.max(0, match.index - 90),
        match.index);
      const declaredAssigned = new RegExp(
        '(?:const|let|var)\\s+([A-Za-z_$][\\w$]*)'
        + '\\s*=\\s*(?:\\(\\s*)*(?:async\\s*)?$').exec(before);
      const assigned = declaredAssigned
        || /(?:^|[;{},])\s*([A-Za-z_$][\w$]*)\s*=\s*(?:\(\s*)*(?:async\s*)?$/
          .exec(before);
      const stored = new RegExp(
        '[A-Za-z_$][\\w$]*\\s*(?:\\?\\.)?\\.'
        + '\\s*[A-Za-z_$][\\w$]*\\s*=\\s*(?:async\\s*)?$')
        .test(before);
      // A class field function is bound to the instance, never
      // to a plain local of the field name, so a same-name call
      // must not credit it.
      const fieldInfo = kind !== 2 && assigned
        ? methodOwner(code, match.index) : null;
      const boundName = fieldInfo && fieldInfo.classBody
        ? null : (assigned && assigned[1]) || null;
      // A named function expression binds its name only inside
      // itself. Only a declaration binds the name outside, and
      // only a declaration is hoisted over an earlier write.
      const declared = kind === 0 && Boolean(match[1])
        && /(?:^|[;{}])\s*(?:export\s+)?(?:default\s+)?(?:async\s*)?$/
          .test(before);
      ranges.push({
        start: match.index,
        end,
        name: kind === 2
          ? match[1] || null
          : declared ? match[1] : boundName,
        method: kind === 2,
        owner: ownerInfo ? ownerInfo.owner : null,
        classBody: Boolean(ownerInfo && ownerInfo.classBody),
        // A generator body does not run when the generator is
        // called, only when the iterator is advanced, which
        // this proof never sees, so it earns nothing.
        generator: (kind === 0
          && /^(?:async\s+)?function\s*\*/.test(headText))
          || (kind === 2 && new RegExp(
            '(?:^|[{,;}\\n])\\s*(?:static[ \\t]+)?(?:async[ \\t]*)?\\*\\s*'
            + "(?:[A-Za-z_$#\\['\"])").test(headText)),
        declared,
        // A const, let or var binding shadows its whole scope,
        // unlike a plain reassignment, which only replaces the
        // binding for references after it.
        lexical: Boolean(declaredAssigned),
        staticMethod: kind === 2
          && new RegExp(
            '(?:^|[{,;}\\n])\\s*static[ \\t]+'
            + '(?:async[ \\t]*\\*\\s*|async[ \\t]+|get[ \\t]+|set[ \\t]+|\\*\\s*)?'
            + "(?:[A-Za-z_$#\\['\"])").test(headText)
          && !/(?:^|[{,;}\n])\s*static\s*\(/.test(headText),
        accessor: kind === 2
          && new RegExp(
            '(?:^|[{,;}\\n])\\s*(?:static[ \\t]+)?(?:get|set)[ \\t]+'
            + "(?:[A-Za-z_$#\\['\"])").test(headText),
        inline: kind !== 2 && /[(,?]\s*(?:async\s*)?$/.test(before),
        stored,
        exported: /(?:^|[;{}])\s*export\s+(?:default\s+)?(?:async\s*)?$/
          .test(before)
          || new RegExp(
            '(?:^|[;{}])\\s*export\\s+(?:const|let|var)'
            + '\\s+[A-Za-z_$][\\w$]*\\s*=\\s*(?:async\\s*)?$')
            .test(before),
        invoked: /^\s*\)?\s*\(/.test(code.slice(end, end + 8))
          && /[(,=!:]\s*(?:async\s*)?$/.test(before),
      });
    }
  }
  functionRangesCache = { code, ranges };
  return ranges;
}

// The scopes that can run, judged from live code only. Top
// level runs. An inline callback, a stored function and an
// immediately invoked function run when the scope containing
// them runs. An exported function can be called from outside.
// A named function runs when reachable code outside itself
// references the name as a value, by calling it or passing it,
// never merely by declaring it, keying an object with it or
// reading a property of the same name, and only where that
// reference can see the declaration: a name declared inside
// another scope is invisible outside it, so a same-name
// reference at top level reaches some other binding or none.
// A method runs only when reachable code calls it on the very
// object it was defined on, or passes that bound path as a
// callback; a call on an unrelated object with the same method
// name, and a method whose owner cannot be named, earn
// nothing. A reference before the definition in the same
// scope earns nothing, and neither does a reference after the
// owner path or the name was reassigned, because that call
// runs the replacement, not the body carrying the proof. A
// generator body never earns reachability here, because
// calling a generator does not run its body. A never-called
// function is dead: a good assignment inside it earns nothing
// beside a live scope whose final assignment clears the
// container.
let reachableRangesCache = { code: null, ranges: null, reachable: null };
function reachableRanges(code, ranges) {
  if (reachableRangesCache.code === code
    && reachableRangesCache.ranges === ranges) {
    return reachableRangesCache.reachable;
  }
  const containing = (range) => {
    let best = null;
    for (const other of ranges) {
      if (other !== range && range.start >= other.start
        && range.start < other.end
        && (!best || other.end - other.start < best.end - best.start)) {
        best = other;
      }
    }
    return best;
  };
  const reachable = new Set();
  const referenced = (range) => {
    if (!range.name || range.generator) return false;
    if (range.method && (!range.owner
      || (range.classBody && !range.staticMethod))) return false;
    const parent = containing(range);
    const inScope = (index) => !parent
      || (index >= parent.start && index < parent.end);
    const text = code;
    // A reference counts only in live code: top level or a
    // reachable scope, never inside this range itself or inside
    // a scope nothing can reach.
    const liveAt = (index) => !ranges.some((other) =>
      index >= other.start && index < other.end
      && (other === range || !reachable.has(other)));
    const esc = (value) => value.replace(/\$/g, '\\$');
    // A reference binds the nearest declaration of the name
    // whose scope contains it, and the latest of duplicates in
    // one scope. A reference inside a scope that redeclares the
    // name therefore earns nothing for an outer declaration it
    // cannot reach, and the reverse holds alike.
    const rivals = ranges
      .filter((candidate) => candidate !== range // rule-map: D36 effect=filter
        && candidate.name === range.name
        && Boolean(candidate.method) === Boolean(range.method)
        && (!range.method || candidate.owner === range.owner))
      .map((candidate) => {
        const scope = containing(candidate);
        // A rival bound by a declaration list, a parenthesised
        // initializer or a separate declaration followed by a
        // plain assignment is still a lexical binding, even
        // where the assignment spelling alone looks plain.
        // The whole rival scope is scanned, before and after
        // the assignment, and the scan crosses braces inside
        // earlier initializers and automatic semicolon
        // insertion. A match only ever refuses proof, so a
        // loose match fails closed.
        const scopeText = code.slice(scope ? scope.start : 0,
          scope ? scope.end : code.length);
        const nameAfterDecl = new RegExp('\\b' + esc(range.name)
          + '(?:\\s*(?:=|,|;|}|\\))|\\s+(?:of|in)\\b|\\s*[\\n\\r\\u2028\\u2029]|\\s*$)');
        const lexicalDeclared = candidate.lexical
          || [...scopeText.matchAll(/\b(?:const|let|var)\s+/g)]
            .some((decl) => {
              // Depth aware list scan: semicolons inside nested
              // braces, parentheses or brackets do not end the
              // declaration list, a semicolon at list depth or
              // the scope closing brace does.
              let depth = 0;
              let end = decl.index + decl[0].length;
              while (end < scopeText.length) {
                const ch = scopeText[end];
                if ('([{'.includes(ch)) depth += 1;
                else if (')]}'.includes(ch)) {
                  if (depth === 0) break;
                  depth -= 1;
                } else if (ch === ';' && depth === 0) break;
                end += 1;
              }
              return nameAfterDecl.test(scopeText.slice(
                decl.index + decl[0].length, end));
            });
        return {
          candidate,
          scope,
          lexicalDeclared,
          size: scope ? scope.end - scope.start : Infinity,
        };
      });
    const ownSize = parent ? parent.end - parent.start : Infinity;
    const shadowed = (index) => rivals.some(
      ({ candidate, scope, size, lexicalDeclared }) =>
      (!scope || (index >= scope.start && index < scope.end))
      // A hoisted declaration, a const, let or var binding and
      // a method shadow their whole scope; a plain assigned
      // replacement shadows only references after it, so a call
      // before the assignment still runs this body.
      && (candidate.declared || lexicalDeclared || candidate.method
        || index >= candidate.start)
      && (size < ownSize
        || (size === ownSize && candidate.start > range.start)));
    const innermostAt = (index) => {
      let best = null;
      for (const other of ranges) {
        if (index >= other.start && index < other.end
          && (!best
            || other.end - other.start < best.end - best.start)) {
          best = other;
        }
      }
      return best;
    };
    // A reference in the very scope that defines the range,
    // placed before the definition, cannot run this body: the
    // object or binding does not hold it yet. A reference
    // inside a nested scope is judged by reachability alone,
    // because that scope may only run after the definition.
    const beforeDefinition = (index) => index < range.start
      && innermostAt(index) === parent;
    // Whether the owner path or the name was reassigned after
    // the definition and before this reference, by plain or
    // compound assignment, increment, delete, destructuring,
    // a loop variable, a computed property assignment or a
    // reflective write on the owner. Such a reference runs
    // the replacement. The search is textual, so a rewrite
    // inside a scope that never runs also refuses: wrong in
    // the safe direction. A hoisted declaration is searched
    // from the start, because an assignment before its text
    // still overwrites it; every other definition wins over
    // writes placed before it, so its search starts at its
    // end.
    const overwritten = (index) => {
      const from = range.declared ? 0 : range.end;
      if (index <= from) return false;
      const segment = text.slice(from, index);
      const ownerParts = range.method ? range.owner.split('.') : [];
      const targets = range.method
        ? [...ownerParts.map((part, at) =>
          ownerParts.slice(0, at + 1).join('.')),
        `${range.owner}.${range.name}`]
        : [range.name];
      const outsideRange = (at) => from + at < range.start
        || from + at >= range.end;
      for (const target of targets) {
        const path = target.split('.').map(esc)
          .join('\\s*\\.\\s*');
        const writes = [
          new RegExp(
            `(?:^|[^\\w$.])${path}\\s*`
            + `(?:${COMPOUND_OPS}|=(?![=>])|\\+\\+|--)`, 'g'),
          new RegExp(`(?:\\+\\+|--)\\s*${path}\\b`, 'g'),
          new RegExp(`\\bdelete\\s+${path}\\b`, 'g'),
        ];
        if (range.method && target !== targets[targets.length - 1]) {
          writes.push(new RegExp(
            `(?:^|[^\\w$.])${path}\\s*\\[[^\\]]*\\]\\s*`
            + `(?:${COMPOUND_OPS}|=(?![=>]))`, 'g'));
          writes.push(new RegExp(
            '\\b(?:Object\\s*\\.\\s*(?:assign|defineProperty'
            + '|defineProperties)|Reflect\\s*\\.\\s*(?:set'
            + `|defineProperty|deleteProperty))\\s*\\(\\s*${path}\\b`,
          'g'));
        }
        for (const write of writes) {
          for (const match of segment.matchAll(write)) {
            if (outsideRange(match.index)) return true;
          }
        }
      }
      // A write through a computed segment, an alias or the
      // global object can replace the owner, an intermediate
      // or the method itself, and the masked key or the alias
      // name hides which one. Every such write before the
      // reference refuses credit, wrong in the safe direction.
      // An alias is a binding of a target prefix in any of
      // the forms collected below, or a chain of those;
      // writing the remaining path, any computed segment, a
      // delete or a reflective write through it counts as
      // writing the target. A binding whose value cannot be
      // named exactly, from a computed source or a call
      // return, fails closed on a write along any
      // remaining target segment path through it, while a
      // read and a plain rebind still pass.
      const computedSeg = '\\s*\\[(?:[^\\[\\]]|\\[[^\\]]*\\])*\\]';
      const anySeg = `(?:${computedSeg}|\\s*\\.\\s*[A-Za-z_$][\\w$]*)`;
      const writeTail = `(?:\\s*(?:${COMPOUND_OPS}|=(?![=>])`
        + '|\\+\\+|--))';
      const reflective = '\\b(?:Object\\s*\\.\\s*(?:assign'
        + '|defineProperty|defineProperties)|Reflect\\s*\\.\\s*'
        + '(?:set|defineProperty|deleteProperty))\\s*\\(\\s*';
      const pathWrite = (base, suffix, computedOnly) => {
        const tail = suffix
          ? suffix.split('.').map((part) =>
            `(?:\\s*\\.\\s*${esc(part)}|${computedSeg})`).join('')
          : '';
        // A bare alias is checked computed-only: its own
        // declaration and a plain rebind write nothing on the
        // target and must not refuse, while a computed write,
        // a computed delete or a reflective write through it
        // may name the method and still refuses.
        const patterns = computedOnly ? [
          new RegExp(`(?:^|[^\\w$.])${base}${computedSeg}`
            + `${anySeg}*${writeTail}`, 'g'),
          new RegExp(`\\bdelete\\s+${base}${computedSeg}`
            + `${anySeg}*`, 'g'),
          new RegExp(`${reflective}${base}(?:${anySeg})*`
            + '\\s*[,)]', 'g'),
        ] : [
          new RegExp(`(?:^|[^\\w$.])${base}${tail}`
            + `${writeTail}`, 'g'),
          new RegExp(`\\bdelete\\s+${base}${tail}\\b`, 'g'),
          new RegExp(`${reflective}${base}(?:\\s*[,)])`, 'g'),
        ];
        if (!suffix && !computedOnly) {
          patterns.push(new RegExp(
            `(?:^|[^\\w$.])${base}${computedSeg}${anySeg}*`
            + writeTail, 'g'));
          patterns.push(new RegExp(
            `\\bdelete\\s+${base}${computedSeg}`, 'g'));
        }
        return patterns.some((pattern) =>
          [...segment.matchAll(pattern)]
            .some((match) => outsideRange(match.index)));
      };
      const fullTarget = targets[targets.length - 1];
      // Writing any prefix of the remaining path replaces
      // everything below it, so every prefix is checked.
      const writeThrough = (base, suffix, aliasBase = false) => {
        const parts = suffix ? suffix.split('.') : [];
        for (let at = 0; at <= parts.length; at += 1) {
          // Rebinding an alias name, including its own
          // declaration, writes nothing on the target. Only a
          // computed, delete or reflective write through the
          // bare alias counts.
          if (pathWrite(base, parts.slice(0, at).join('.'),
            aliasBase && at === 0)) return true;
        }
        return false;
      };
      for (const target of targets) {
        const base = target.split('.').map(esc)
          .join('\\s*\\.\\s*');
        // Computed intermediate: a computed segment anywhere
        // on a path starting at a target prefix, ending in a
        // write, may name the next segment or the method.
        if (new RegExp(`(?:^|[^\\w$.])${base}${computedSeg}`
          + `${anySeg}*${writeTail}`).test(segment)) return true;
        if (new RegExp(`\\bdelete\\s+${base}${computedSeg}`)
          .test(segment)) return true;
        // Global object: globalThis, window, self, global or
        // this holding the root, by name or by computed key.
        for (const holder of ['globalThis', 'window', 'self',
          'global', 'this']) {
          if (writeThrough(`${holder}\\s*\\.\\s*${base}`,
            fullTarget.slice(target.length).replace(/^\./, ''))) {
            return true;
          }
          // A computed global base may name the root, so any
          // segment path after it, ending in a write, a
          // delete or a reflective write, may replace an
          // intermediate or the method and refuses. A read
          // through the same path writes nothing.
          const computedBase = `${holder}${computedSeg}`;
          const globalPatterns = [
            new RegExp(`(?:^|[^\\w$.])${computedBase}`
              + `${anySeg}*${writeTail}`, 'g'),
            new RegExp(`\\bdelete\\s+${computedBase}`
              + `${anySeg}*`, 'g'),
            new RegExp(`${reflective}${computedBase}`
              + `${anySeg}*\\s*[,)]`, 'g'),
          ];
          if (globalPatterns.some((pattern) =>
            [...segment.matchAll(pattern)]
              .some((match) => outsideRange(match.index)))) {
            return true;
          }
        }
      }
      // Aliases, collected from every binding before the
      // reference and followed through chains. Exact forms
      // name the canonical target prefix they bind:
      // parenthesised, ternary and logical branches,
      // destructuring with or without defaults at any depth,
      // array destructuring, and a callback or loop parameter
      // the target is passed to. Computed-source and
      // call-return bindings cannot be named exactly, so
      // they are uncertain and fail closed on a write
      // along any remaining target segment path through them. A read, a declaration and a plain
      // rebind of any alias write nothing and pass.
      const aliasOf = new Map();
      const uncertain = new Set();
      const beforeRef = text.slice(0, index);
      const rootName = targets[0].split('.')[0];
      const addAlias = (name, canonical) => {
        if (name && name !== rootName && !targets.includes(name)
          && !aliasOf.has(name) && !uncertain.has(name)) {
          aliasOf.set(name, canonical);
        }
      };
      const addUncertain = (name) => {
        if (name && name !== rootName && !targets.includes(name)
          && !aliasOf.has(name)) uncertain.add(name);
      };
      const splitTop = (inner) => {
        const parts = [];
        let depth = 0;
        let start = 0;
        for (let i = 0; i < inner.length; i += 1) {
          if ('([{'.includes(inner[i])) depth += 1;
          else if (')]}'.includes(inner[i])) depth -= 1;
          else if (inner[i] === ',' && depth === 0) {
            parts.push(inner.slice(start, i));
            start = i + 1;
          }
        }
        parts.push(inner.slice(start));
        return parts;
      };
      const stripDefault = (entry) => {
        let depth = 0;
        for (let i = 0; i < entry.length; i += 1) {
          if ('([{'.includes(entry[i])) depth += 1;
          else if (')]}'.includes(entry[i])) depth -= 1;
          else if (entry[i] === '=' && depth === 0
            && entry[i + 1] !== '=' && entry[i + 1] !== '>') {
            return entry.slice(0, i);
          }
        }
        return entry;
      };
      const boundNames = (pattern) => [...pattern.matchAll(
        /[A-Za-z_$][\w$]*/g)].map((match) => match[0])
        .filter((name) => !['const', 'let', 'var'].includes(name)); // rule-map: D36 effect=filter
      const collectPattern = (pattern, canonical, force) => {
        const trimmed = stripDefault(pattern.trim()).trim();
        if (force) {
          for (const name of boundNames(trimmed)) {
            addUncertain(name);
          }
          return;
        }
        if (trimmed.startsWith('{') && trimmed.endsWith('}')) {
          for (const raw of splitTop(trimmed.slice(1, -1))) {
            const entry = raw.trim();
            if (!entry) continue;
            if (entry.startsWith('...')) {
              addUncertain(entry.slice(3).trim()
                .match(/^[A-Za-z_$][\w$]*/)?.[0]);
              continue;
            }
            const bare = stripDefault(entry).trim();
            const colon = bare.indexOf(':');
            if (colon < 0) {
              const name = bare.match(/^[A-Za-z_$][\w$]*/)?.[0];
              const path = `${canonical}.${name}`;
              if (name && (fullTarget === path
                || fullTarget.startsWith(`${path}.`))) {
                addAlias(name, path);
              }
              continue;
            }
            const field = bare.slice(0, colon).trim();
            const rest = bare.slice(colon + 1).trim();
            if (!/^[A-Za-z_$][\w$]*$/.test(field)) {
              for (const name of boundNames(rest)) {
                addUncertain(name);
              }
              continue;
            }
            const path = `${canonical}.${field}`;
            const onPath = fullTarget === path
              || fullTarget.startsWith(`${path}.`);
            if (/^[A-Za-z_$][\w$]*$/.test(rest)) {
              if (onPath) addAlias(rest, path);
            } else if (rest.startsWith('{')
              || rest.startsWith('[')) {
              collectPattern(rest, path, !onPath);
            }
          }
          return;
        }
        if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
          for (const raw of splitTop(trimmed.slice(1, -1))) {
            const entry = stripDefault(raw.trim()).trim();
            if (!entry) continue;
            if (entry.startsWith('...')) {
              addUncertain(entry.slice(3).trim()
                .match(/^[A-Za-z_$][\w$]*/)?.[0]);
            } else if (/^[A-Za-z_$][\w$]*$/.test(entry)) {
              addAlias(entry, canonical);
            } else if (entry.startsWith('{')
              || entry.startsWith('[')) {
              collectPattern(entry, canonical, false);
            }
          }
        }
      };
      const patternBefore = (closeAt) => {
        const close = beforeRef[closeAt];
        const open = close === '}' ? '{' : '[';
        let depth = 0;
        for (let i = closeAt; i >= 0; i -= 1) { // rule-map: D36 effect=cap
          if (beforeRef[i] === close) depth += 1;
          else if (beforeRef[i] === open) {
            depth -= 1;
            if (depth === 0) return beforeRef.slice(i, closeAt + 1);
          }
        }
        return null;
      };
      const addParams = (params, canonical, force) => {
        for (const raw of splitTop(params || '')) {
          const entry = stripDefault(raw.trim()).trim()
            .replace(/^\.\.\./, '');
          if (/^[A-Za-z_$][\w$]*$/.test(entry)) {
            if (force) addUncertain(entry);
            else addAlias(entry, canonical);
          } else if (entry.startsWith('{')
            || entry.startsWith('[')) {
            collectPattern(entry, canonical, force);
          }
        }
      };
      // Structural collection for shapes regex enumeration
      // kept missing: a callback on either side of the target
      // in one call, a property-stored alias, and a default
      // parameter bound to the target. Balanced scanning of
      // argument, parameter and object-literal lists replaces
      // a regex per spelling. A computed storage slot cannot
      // be named, so any write through its holder fails
      // closed. Parser-based scope analysis remains the
      // long-term replacement; it needs a parser dependency
      // decision in its own slot, named in the plan.
      const uncertainAny = new Set();
      let definitionsCache = null;
      const pairs = { '(': ')', '[': ']', '{': '}' };
      // Matching bracket for every opener in beforeRef, in one
      // stack pass with the same mismatch rule balancedEnd used
      // per opener: a closer that does not match the innermost
      // opener is ignored. Rescanning from every opener made
      // observing the real app.js take minutes on 30 Dec 2026.
      const bracketMatch = new Map();
      {
        const stack = [];
        for (let i = 0; i < beforeRef.length; i += 1) {
          const ch = beforeRef[i];
          if (pairs[ch]) stack.push(i);
          else if (stack.length
            && pairs[beforeRef[stack[stack.length - 1]]] === ch) {
            bracketMatch.set(stack.pop(), i);
          }
        }
      }
      const balancedEnd = (text, openAt) => {
        if (text === beforeRef) {
          return bracketMatch.has(openAt)
            ? bracketMatch.get(openAt) : -1;
        }
        const stack = [pairs[text[openAt]]];
        for (let i = openAt + 1; i < text.length; i += 1) {
          if (pairs[text[i]]) stack.push(pairs[text[i]]);
          else if (text[i] === stack[stack.length - 1]) {
            stack.pop();
            if (!stack.length) return i;
          }
        }
        return -1;
      };
      const normPath = (path) => path.replace(/\s+/g, '');
      const collectStructural = (source, canonical, force,
        addExact) => {
        const sourcePath = source.split('.').map(esc)
          .join('(?:\\s*\\.\\s*|\\s*\\?\\.\\s*)');
        const containsSource = new RegExp(
          `(?<![\\w$.])${sourcePath}(?![\\w$.])`);
        const classify = (expr) => {
          if (!expr.includes(source.split('.')[0])) return null;
          let value = expr.trim()
            .replace(/^(?:await|yield)\s+/, '');
          while (value.startsWith('(')
            && balancedEnd(value, 0) === value.length - 1) {
            value = value.slice(1, -1).trim();
          }
          if (normPath(value) === source) return 'exact';
          return containsSource.test(value) ? 'contains' : null;
        };
        const bindValue = (path, expr) => {
          const kind = classify(expr);
          if (!kind || path === fullTarget
            || path.startsWith(`${fullTarget}.`)) return;
          if (kind === 'exact' && !force) addAlias(path, canonical);
          else addUncertain(path);
        };
        const collectObject = (base, inner) => {
          for (const raw of splitTop(inner)) {
            const entry = raw.trim();
            if (!entry || entry.startsWith('...')) continue;
            let depth = 0;
            let colon = -1;
            for (let i = 0; i < entry.length; i += 1) {
              if ('([{'.includes(entry[i])) depth += 1;
              else if (')]}'.includes(entry[i])) depth -= 1;
              else if (entry[i] === ':' && depth === 0) {
                colon = i;
                break;
              }
            }
            if (colon < 0) continue;
            const key = entry.slice(0, colon).trim();
            const value = entry.slice(colon + 1).trim();
            if (key.startsWith('[')) {
              if (classify(value)) uncertainAny.add(base);
            } else if (/^[A-Za-z_$][\w$]*$/.test(key)) {
              if (value.startsWith('{')
                && balancedEnd(value, 0) === value.length - 1) {
                collectObject(`${base}.${key}`,
                  value.slice(1, -1));
              } else {
                bindValue(`${base}.${key}`, value);
              }
            }
          }
        };
        // Property-stored aliases, by assignment and by
        // object literal, nested holders included.
        const stored = /(?:^|[^\w$.])((?:[A-Za-z_$][\w$]*)(?:\s*\.\s*[A-Za-z_$][\w$]*)+)\s*=(?![=>])\s*([^;]+)/g;
        for (const match of beforeRef.matchAll(stored)) {
          bindValue(normPath(match[1]), match[2]);
        }
        const objectAssign = /(?:^|[^\w$.])((?:[A-Za-z_$][\w$]*)(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*=(?![=>])\s*\{/g;
        for (const match of beforeRef.matchAll(objectAssign)) {
          const openAt = match.index + match[0].length - 1;
          const closeAt = balancedEnd(beforeRef, openAt);
          if (closeAt > openAt) {
            collectObject(normPath(match[1]),
              beforeRef.slice(openAt + 1, closeAt));
          }
        }
        const computedStored = /(?:^|[^\w$.])((?:[A-Za-z_$][\w$]*)(?:\s*\.\s*[A-Za-z_$][\w$]*)*)\s*\[[^\]]*\]\s*=(?![=>])\s*([^;]+)/g;
        for (const match of beforeRef.matchAll(computedStored)) {
          // A declaration keyword before a bracket is a
          // destructuring pattern, not a computed storage slot.
          if (['const', 'let', 'var'].includes(normPath(match[1]))) {
            continue;
          }
          if (classify(match[2])) {
            uncertainAny.add(normPath(match[1]));
          }
        }
        const paramsOf = (arg) => {
          const value = arg.trim().replace(/^async\s+/, '');
          const fn = value.match(
            /^function\s*[A-Za-z_$][\w$]*\s*\(/)
            || value.match(/^function\s*\(/);
          if (fn) {
            const openAt = value.indexOf('(', fn[0].length - 1);
            const closeAt = balancedEnd(value, openAt);
            return closeAt > openAt
              ? value.slice(openAt + 1, closeAt) : null;
          }
          if (value.startsWith('(')) {
            const closeAt = balancedEnd(value, 0);
            if (closeAt > 0
              && value.slice(closeAt + 1).trim()
                .startsWith('=>')) {
              return value.slice(1, closeAt);
            }
            return null;
          }
          const single = value.match(
            /^([A-Za-z_$][\w$]*)\s*=>/);
          return single ? single[1] : null;
        };
        // Every parenthesised list: a parameter list binds
        // defaults, a call argument list binds a callback
        // parameter on either side of the target.
        for (let at = 0; at < beforeRef.length; at += 1) {
          if (beforeRef[at] !== '(') continue;
          const closeAt = balancedEnd(beforeRef, at);
          if (closeAt < 0) continue;
          // Both branches bind only through a value containing
          // the source root; a list without it binds nothing.
          const rootAt = beforeRef.indexOf(
            source.split('.')[0], at + 1);
          if (rootAt < 0 || rootAt >= closeAt) continue;
          const inner = beforeRef.slice(at + 1, closeAt);
          let afterAt = closeAt + 1;
          while (afterAt < beforeRef.length
            && /\s/.test(beforeRef[afterAt])) afterAt += 1;
          const after = beforeRef.slice(afterAt, afterAt + 2);
          let beforeAt = at - 1;
          while (beforeAt >= 0 && /\s/.test(beforeRef[beforeAt])) {
            beforeAt -= 1;
          }
          const before = beforeAt >= 0 ? beforeRef[beforeAt] : ''; // rule-map: D36 effect=cap
          const word = trailingIdentifier(beforeRef, beforeAt + 1);
          const keyword = ['if', 'for', 'while', 'switch',
            'catch', 'with', 'return', 'typeof'].includes(word);
          if (!keyword && (after.startsWith('=>')
            || (after.startsWith('{') && word))) {
            for (const raw of splitTop(inner)) {
              const entry = raw.trim();
              let depth = 0;
              let eq = -1;
              for (let i = 0; i < entry.length; i += 1) {
                if ('([{'.includes(entry[i])) depth += 1;
                else if (')]}'.includes(entry[i])) depth -= 1;
                else if (entry[i] === '=' && depth === 0
                  && entry[i + 1] !== '='
                  && entry[i + 1] !== '>') {
                  eq = i;
                  break;
                }
              }
              if (eq < 0) continue;
              const lhs = entry.slice(0, eq).trim()
                .replace(/^\.\.\./, '');
              const kind = classify(entry.slice(eq + 1));
              if (!kind) continue;
              if (kind === 'exact' && !force
                && /^[A-Za-z_$][\w$]*$/.test(lhs)) {
                addExact(lhs);
              } else if (kind === 'exact' && !force
                && (lhs.startsWith('{') || lhs.startsWith('['))) {
                collectPattern(lhs, canonical, false);
              } else {
                for (const name of boundNames(lhs)) {
                  addUncertain(name);
                }
              }
            }
            continue;
          }
          if (keyword || word === 'function'
            || !/[\w$)\]]/.test(before)) continue;
          const args = splitTop(inner);
          let kind = null;
          for (const arg of args) {
            const found = classify(arg);
            if (found === 'exact') kind = 'exact';
            else if (found && !kind) kind = 'contains';
          }
          if (!kind) continue;
          for (const arg of args) {
            const params = paramsOf(arg);
            if (params !== null) {
              addParams(params, canonical,
                force || kind !== 'exact');
            }
          }
        }
      };
      for (let pass = 0; pass < 4; pass += 1) { // rule-map: D36 effect=cap
        const sizeBefore = aliasOf.size + uncertain.size
          + uncertainAny.size;
        const known = [...targets, ...aliasOf.keys(),
          ...uncertain];
        for (const source of known) {
          if (!beforeRef.includes(source.split('.')[0])) continue;
          const force = uncertain.has(source);
          const canonical = aliasOf.get(source) || source;
          const addExact = (name) => {
            if (force) addUncertain(name);
            else addAlias(name, canonical);
          };
          const sourcePath = source.split('.').map(esc)
            .join('(?:\\s*\\.\\s*|\\s*\\?\\.\\s*)');
          const lhs = '([A-Za-z_$][\\w$]*)';
          const assign = '(?:^|[^\\w$.])(?:const|let|var)?\\s*'
            + `${lhs}\\s*=(?![=>])\\s*`;
          const end = '\\s*(?=[;,)\\n\\]}])';
          const exactForms = [
            // Plain and parenthesised, awaited or yielded.
            `${assign}(?:await\\s+|yield\\s+)?\\(*\\s*`
              + `${sourcePath}\\s*\\)*${end}`,
            // Ternary branches, either side.
            `${assign}[^;]*?\\?\\s*\\(*\\s*${sourcePath}`
              + '\\s*\\)*\\s*:',
            `${assign}[^;]*?\\?[^;:]*:\\s*\\(*\\s*`
              + `${sourcePath}\\s*\\)*${end}`,
            // Logical branches and a comma sequence.
            `${assign}[^;]*?(?:\\|\\||&&|\\?\\?)\\s*\\(*\\s*`
              + `${sourcePath}\\s*\\)*${end}`,
            // Bare or parenthesised first logical branch.
            `${assign}(?:await\\s+|yield\\s+)?\\(*\\s*`
              + `${sourcePath}\\s*\\)*\\s*(?:\\|\\||&&|\\?\\?)`,
            `${assign}\\([^;]*?,\\s*${sourcePath}\\s*\\)${end}`,
          ];
          for (const form of exactForms) {
            for (const match of beforeRef.matchAll(
              new RegExp(form, 'g'))) addExact(match[1]);
          }
          const computedSegOpt = '\\s*(?:\\?\\.)?'
            + '\\[(?:[^\\[\\]]|\\[[^\\]]*\\])*\\]';
          const uncertainForms = [
            // Computed source, with any path after it.
            `${assign}\\(*\\s*${sourcePath}${computedSegOpt}`
              + `${anySeg}*\\)*${end}`,
            // A call return the target was passed to, an
            // identity call included, and a container holding
            // the target.
            `${assign}(?:await\\s+)?(?:new\\s+)?`
              + '(?:\\((?:[^()]|\\([^()]*\\))*\\)'
              + '|[A-Za-z_$][\\w$.]*)\\s*\\([^;]*?'
              + `(?<![\\w$.])${sourcePath}(?![\\w$.])`
              + `[^;]*?\\)${end}`,
            `${assign}[\\[{][^;]*?(?<![\\w$.])${sourcePath}`
              + `(?![\\w$.])[^;]*?[\\]}]${end}`,
          ];
          for (const form of uncertainForms) {
            for (const match of beforeRef.matchAll(
              new RegExp(form, 'g'))) addUncertain(match[1]);
          }
          // Destructuring an exact right-hand side, defaults
          // and nesting included, and array destructuring of
          // an array literal holding the target.
          const exactRhs = new RegExp(
            `=\\s*\\(*\\s*${sourcePath}\\s*\\)*${end}`, 'g');
          for (const match of beforeRef.matchAll(exactRhs)) {
            let at = match.index - 1;
            while (at >= 0 && /\s/.test(beforeRef[at])) at -= 1;
            if (beforeRef[at] === '}' || beforeRef[at] === ']') {
              const pattern = patternBefore(at);
              if (pattern) collectPattern(pattern, canonical, force);
            }
          }
          const arrayRhs = new RegExp(
            `([\\]}])\\s*=\\s*\\[([^;]*?(?<![\\w$.])`
            + `${sourcePath}(?![\\w$.])[^;]*?)\\]`, 'g');
          for (const match of beforeRef.matchAll(arrayRhs)) {
            const pattern = patternBefore(match.index);
            if (pattern) collectPattern(pattern, canonical, force);
          }
          // Destructuring any other right-hand side holding
          // the target, a ternary, call or computed source,
          // binds names that cannot be named exactly.
          const otherRhs = new RegExp(
            `([\\]}])\\s*=(?![=>])\\s*([^;]*?)`
            + `(?<![\\w$.])${sourcePath}(?![\\w$.])`, 'g');
          for (const match of beforeRef.matchAll(otherRhs)) {
            const rhs = match[2].trim();
            if (!rhs || /^\(+$/.test(rhs) || rhs.startsWith('[')) {
              continue;
            }
            const pattern = patternBefore(match.index);
            if (pattern) {
              for (const name of boundNames(pattern)) {
                addUncertain(name);
              }
            }
          }
          // Callback and loop parameters the target is passed
          // to: array iteration, a loop over an array literal,
          // a promise then, a callback beside the target in
          // one call, and an immediately invoked function.
          const paramList = '(?:\\(([^)]*)\\)'
            + '|([A-Za-z_$][\\w$]*)\\s*=>)';
          const callbackForms = [
            `\\[\\s*(?:[^\\]]*,\\s*)?${sourcePath}(?![\\w$.])[^\\]]*\\]`
              + `\\s*\\.\\s*[A-Za-z_$][\\w$]*\\s*\\(\\s*`
              + `(?:async\\s*)?(?:function\\s*\\w*\\s*)?${paramList}`,
            `\\bPromise\\s*\\.\\s*resolve\\s*\\(\\s*${sourcePath}`
              + `\\s*\\)\\s*\\.\\s*then\\s*\\(\\s*(?:async\\s*)?`
              + paramList,
            `\\([^;]*?(?<![\\w$.])${sourcePath}(?![\\w$.])`
              + `[^;]*?(?:\\(([^)]*)\\)`
              + '|([A-Za-z_$][\\w$]*))\\s*=>',
            `\\(?\\(([^)]*)\\)\\s*=>[\\s\\S]*?\\}\\s*\\)\\s*\\(\\s*`
              + `(?:[^)]*,\\s*)?${sourcePath}(?![\\w$.])`,
            `\\(\\s*(?:async\\s*)?function\\s*\\w*\\s*`
              + `\\(([^)]*)\\)[\\s\\S]*?\\}\\s*\\)\\s*\\(\\s*`
              + `(?:[^)]*,\\s*)?${sourcePath}(?![\\w$.])`,
          ];
          for (const form of callbackForms) {
            for (const match of beforeRef.matchAll(
              new RegExp(form, 'g'))) {
              addParams(match[1] || match[2] || '', canonical, force);
            }
          }
          const loopForm = new RegExp(
            '\\bfor\\s*\\(\\s*(?:const|let|var)?\\s*'
            + '([A-Za-z_$][\\w$]*|\\{[^{}]*\\}|\\[[^\\[\\]]*\\])'
            + `\\s+of\\s+\\[\\s*(?:[^\\]]*,\\s*)?${sourcePath}(?![\\w$.])`,
          'g');
          for (const match of beforeRef.matchAll(loopForm)) {
            addParams(match[1], canonical, force);
          }
          // A named function whose call, or whose passing
          // beside the target in one call, binds its
          // parameters to the target.
          const definitions = definitionsCache
            || (definitionsCache = [...beforeRef.matchAll(new RegExp(
            '(?:function\\s+([A-Za-z_$][\\w$]*)\\s*\\(([^)]*)\\)'
            + '|(?:const|let|var)\\s+([A-Za-z_$][\\w$]*)\\s*=\\s*'
            + '(?:async\\s*)?(?:function\\s*\\w*\\s*)?\\(([^)]*)\\)'
            + '|(?:const|let|var)\\s+([A-Za-z_$][\\w$]*)\\s*=\\s*'
            + '(?:async\\s*)?([A-Za-z_$][\\w$]*)\\s*=>'
            + '|(?:^|[{,;\\n])\\s*(?:static[ \\t]+)?'
            + '(?:async[ \\t]+)?([A-Za-z_$][\\w$]*)\\s*'
            + '\\(([^)]*)\\)\\s*\\{)', 'g'))]);
          for (const match of definitions) {
            const fname = match[1] || match[3] || match[5]
              || match[7];
            const params = match[2] || match[4] || match[6]
              || match[8] || '';
            if (!fname || fname === rootName
              || ['if', 'for', 'while', 'switch', 'catch',
                'with', 'return', 'function'].includes(fname)) {
              continue;
            }
            // Every call alternative needs the name and the
            // source root in one semicolon-free span; without
            // one the regex cannot match, so skip its scan.
            const sourceRoot = source.split('.')[0];
            let nearCall = false;
            for (let at = beforeRef.indexOf(fname);
              at >= 0 && !nearCall;
              at = beforeRef.indexOf(fname, at + 1)) {
              for (let root = beforeRef.indexOf(sourceRoot);
                root >= 0 && !nearCall;
                root = beforeRef.indexOf(sourceRoot, root + 1)) {
                nearCall = !beforeRef
                  .slice(Math.min(at, root), Math.max(at, root))
                  .includes(';');
              }
            }
            if (!nearCall) continue;
            const call = new RegExp(
              `(?:^|[^\\w$])${esc(fname)}\\s*\\([^;]*?`
              + `(?<![\\w$.])${sourcePath}(?![\\w$.])[^;]*?\\)`
              + '|\\([^;]*?(?<![\\w$.])'
              + `${sourcePath}(?![\\w$.])[^;]*?\\b${esc(fname)}\\b`
              + '|\\([^;]*?\\b' + esc(fname)
              + `\\b[^;]*?(?<![\\w$.])${sourcePath}`
              + '(?![\\w$.])[^;]*?\\)', 'g');
            for (const found of beforeRef.matchAll(call)) {
              const before = beforeRef.slice(
                Math.max(0, found.index - 12), found.index + 1);
              if (/function\s*$/.test(before)) continue;
              addParams(params, canonical, force);
              break;
            }
          }
          collectStructural(source, canonical, force, addExact);
        }
        if (aliasOf.size + uncertain.size + uncertainAny.size
          === sizeBefore) break;
      }
      for (const [alias, canonical] of aliasOf) {
        const suffix = fullTarget.slice(canonical.length)
          .replace(/^\./, '');
        if (writeThrough(alias.split('.').map(esc)
          .join('\\s*\\.\\s*'), suffix, true)) return true;
      }
      for (const alias of uncertain) {
        const base = alias.split('.').map(esc)
          .join('\\s*\\.\\s*');
        // An uncertain alias may hold any target prefix, so
        // a write along any remaining segment path, named or
        // computed, may replace an intermediate or the
        // method. A named segment off that path, a read and
        // a plain rebind write nothing on the target.
        const patterns = [
          new RegExp(`${reflective}${base}(?:${anySeg})*`
            + '\\s*[,)]', 'g'),
        ];
        const parts = fullTarget.split('.');
        for (let offset = 0; offset < parts.length; offset += 1) {
          const rest = parts.slice(offset);
          for (let at = 1; at <= rest.length; at += 1) {
            const tail = rest.slice(0, at).map((part) =>
              `(?:\\s*\\.\\s*${esc(part)}|${computedSeg})`)
              .join('');
            patterns.push(new RegExp(
              `(?:^|[^\\w$.])${base}${tail}${writeTail}`, 'g'));
            patterns.push(new RegExp(
              `\\bdelete\\s+${base}${tail}\\b`, 'g'));
          }
        }
        if (patterns.some((pattern) =>
          [...segment.matchAll(pattern)]
            .some((match) => outsideRange(match.index)))) {
          return true;
        }
      }
      for (const holder of uncertainAny) {
        const base = holder.split('.').map(esc)
          .join('\\s*\\.\\s*');
        const patterns = [
          new RegExp(`(?:^|[^\\w$.])${base}${anySeg}*`
            + writeTail, 'g'),
          new RegExp(`\\bdelete\\s+${base}${anySeg}*`, 'g'),
          new RegExp(`${reflective}${base}${anySeg}*`
            + '\\s*[,)]', 'g'),
        ];
        if (patterns.some((pattern) =>
          [...segment.matchAll(pattern)]
            .some((match) => outsideRange(match.index)))) {
          return true;
        }
      }
      const root = targets[0].split('.')[0];
      if (destructuringAssigns(segment, root)) return true;
      return new RegExp(
        `\\bfor\\s*\\(\\s*(?:const|let|var)?\\s*${esc(root)}`
        + '\\s+(?:of|in)\\b').test(segment);
    };
    if (range.method) {
      const owner = range.owner.split('.').map(esc).join('\\s*\\.\\s*');
      const pattern = new RegExp(
        `${owner}\\s*\\.\\s*${esc(range.name)}\\b`, 'g');
      for (const match of text.matchAll(pattern)) {
        if (!inScope(match.index) || !liveAt(match.index)
          || shadowed(match.index)
          || beforeDefinition(match.index)
          || overwritten(match.index)) continue;
        const before = text.slice(Math.max(0, match.index - 24),
          match.index);
        if (/[\w$.]$/.test(before)
          || /(?:\+\+|--)\s*$/.test(before)
          || /\bdelete\s*$/.test(before)) continue;
        const after = text.slice(match.index + match[0].length,
          match.index + match[0].length + 8);
        if (/^\s*\(/.test(after)) return true;
        if (/^\s*=(?![=>])/.test(after)) continue;
        if (range.accessor) return true;
        if (/[(,]\s*$/.test(before) && /^\s*[,)]/.test(after)) {
          return true;
        }
      }
      return false;
    }
    const pattern = new RegExp(`\\b${esc(range.name)}\\b`, 'g');
    for (const match of text.matchAll(pattern)) {
      if (!inScope(match.index) || !liveAt(match.index)
        || shadowed(match.index)
        || beforeDefinition(match.index)
        || overwritten(match.index)) continue;
      const before = text.slice(Math.max(0, match.index - 24),
        match.index);
      const after = text.slice(match.index + range.name.length,
        match.index + range.name.length + 24);
      // A destructuring binding target writes the name; it is
      // not a reference that runs this body.
      if (/^\s*[\]}]+\s*=(?![=>])/.test(after)) continue;
      if (/\.\s*$/.test(before)
        || /(?:\+\+|--)\s*$/.test(before)
        || /\bdelete\s*$/.test(before)
        || /function\s*$/.test(before)
        || /(?:const|let|var)\s*$/.test(before)
        || /^\s*:(?!:)/.test(after)
        || new RegExp(
          `^\\s*(?:${COMPOUND_OPS}|=(?![=>])|\\+\\+|--)`)
          .test(after)) continue;
      return true;
    }
    return false;
  };
  let grew = true;
  while (grew) {
    grew = false;
    for (const range of ranges) {
      if (reachable.has(range) || range.generator) continue;
      const parent = containing(range);
      const parentRuns = !parent || reachable.has(parent);
      if (range.exported
        || (parentRuns && (range.inline || range.stored
          || range.invoked))
        || referenced(range)) {
        reachable.add(range);
        grew = true;
      }
    }
  }
  reachableRangesCache = { code, ranges, reachable };
  return reachable;
}

// Every right-hand side assigned into a named container, read
// from masked code with its execution scope. Proof is judged on
// the assignment itself, never on fragments elsewhere in the
// file: an empty-string assignment beside an unrelated board
// read and a dead empty label is not a renderer.
function containerAssignments(code, ids) {
  const ranges = functionRanges(code);
  const reachable = reachableRanges(code, ranges);
  const scopeAt = (index) => {
    let best = null;
    for (const range of ranges) {
      if (index >= range.start && index < range.end
        && (!best || range.end - range.start < best.end - best.start)) {
        best = range;
      }
    }
    if (!best) return 0;
    return reachable.has(best) ? best.start : -1;
  };
  const pattern = new RegExp(
    `(?:\\$\\(\\s*['"](?:${ids})['"]\\s*\\)`
    + `|getElementById\\(\\s*['"](?:${ids})['"]\\s*\\))`
    + `[^;{}]{0,80}\\.innerHTML\\s*=(?!=)`, 'g');
  const sides = [];
  for (const match of code.matchAll(pattern)) {
    let depth = 0;
    let end = match.index + match[0].length;
    const start = end;
    while (end < code.length) {
      const ch = code[end];
      if ('([{'.includes(ch)) depth += 1;
      else if (')]}'.includes(ch)) {
        if (depth === 0) break;
        depth -= 1;
      } else if (ch === ';' && depth === 0) break;
      end += 1;
    }
    sides.push({ side: code.slice(start, end), scope: scopeAt(match.index) });
  }
  return sides;
}

// The final assignment into a container in each reachable
// execution scope. Only that assignment stands in its scope,
// so a good assignment overwritten by an empty string in the
// same scope earns nothing, for featured and adopted alike,
// and an assignment in a dead scope stands nowhere.
function finalContainerAssignments(code, ids) {
  const byScope = new Map();
  for (const entry of containerAssignments(code, ids)) {
    if (entry.scope < 0) continue;
    byScope.set(entry.scope, entry.side);
  }
  return [...byScope.values()];
}

// The definition of a named renderer in masked code: its body
// and its first parameter, block or arrow expression alike, or
// null when it is defined elsewhere. The parameter names the
// featured rows inside the body, so the length guard and the
// mapped rows can be tied to the argument the caller passes.
function rendererDefinition(code, name) {
  const block = new RegExp(
    `(?:function\\s+${name}\\s*\\(([^)]*)\\)`
    + `|(?:const|let|var)\\s+${name}\\s*=\\s*`
    + `(?:function\\s*)?\\(([^)]*)\\)\\s*(?:=>)?)\\s*\\{`);
  const match = block.exec(code);
  if (match) {
    let depth = 1;
    let end = match.index + match[0].length;
    const start = end;
    while (end < code.length && depth > 0) {
      if (code[end] === '{') depth += 1;
      else if (code[end] === '}') depth -= 1;
      end += 1;
    }
    if (depth !== 0) return null;
    return { body: code.slice(start, end - 1), params: match[1] ?? match[2] ?? '' };
  }
  const arrow = new RegExp(
    `(?:const|let|var)\\s+${name}\\s*=\\s*`
    + `(?:\\(([^)]*)\\)|([A-Za-z_$][\\w$]*))\\s*=>\\s*([^;]+);`);
  const arrowMatch = arrow.exec(code);
  if (!arrowMatch) return null;
  return {
    body: `return ${arrowMatch[3]};`,
    params: arrowMatch[1] ?? arrowMatch[2] ?? '',
  };
}

// A call in the assigned expression whose argument reads the
// named board section, returning the callee name. A bare board
// word, or a conditional empty string beside one, is not a
// render call.
function renderCall(side, sectionPattern) {
  const pattern = new RegExp(
    `([A-Za-z_$][\\w$]*)\\s*\\((?:[^()]|\\([^()]*\\))*`
    + `\\b\\w+\\.(?:${sectionPattern})\\b`);
  const match = pattern.exec(side);
  return match ? match[1] : null;
}

// Split a top-level ternary in masked code, or return null.
// Optional chaining is not a ternary and earns nothing here.
function splitTernary(expr) {
  let depth = 0;
  let question = -1;
  for (let i = 0; i < expr.length; i += 1) {
    const ch = expr[i];
    if ('([{'.includes(ch)) depth += 1;
    else if (')]}'.includes(ch)) depth -= 1;
    else if (ch === '?' && depth === 0 && expr[i + 1] !== '.'
      && expr[i + 1] !== '?') { question = i; break; }
  }
  if (question < 0) return null;
  depth = 0;
  let nested = 0;
  for (let i = question + 1; i < expr.length; i += 1) {
    const ch = expr[i];
    if ('([{'.includes(ch)) depth += 1;
    else if (')]}'.includes(ch)) depth -= 1;
    else if (depth === 0 && ch === '?'
      && expr[i + 1] !== '.' && expr[i + 1] !== '?') nested += 1;
    else if (depth === 0 && ch === ':') {
      if (nested === 0) {
        return {
          condition: expr.slice(0, question),
          whenTrue: expr.slice(question + 1, i),
          whenFalse: expr.slice(i + 1),
        };
      }
      nested -= 1;
    }
  }
  return null;
}

const normalizePath = (path) => String(path)
  .replace(/\?\./g, '.').replace(/[\s()]/g, '');

// What a length condition means and which path it reads: kind
// 'empty' when true means no rows, 'rows' when true means rows
// exist, null when the condition says neither plainly. The path
// is returned so callers can tie the guard to the featured rows
// being rendered instead of any array that happens to be near.
function parseLengthCondition(condition) {
  const cond = String(condition).trim()
    .replace(/^\((.*)\)$/s, '$1').trim();
  const path = '([\\w$]+(?:\\?\\.[\\w$]+|\\.[\\w$]+)*)';
  let match = new RegExp(`^!\\s*${path}\\.length$`).exec(cond)
    || new RegExp(`^${path}\\.length\\s*===?\\s*0$`).exec(cond)
    || new RegExp(`^${path}\\.length\\s*<=?\\s*0$`).exec(cond)
    || new RegExp(`^${path}\\.length\\s*<\\s*1$`).exec(cond);
  if (match) return { kind: 'empty', path: normalizePath(match[1]) };
  match = new RegExp(`^${path}\\.length$`).exec(cond)
    || new RegExp(`^${path}\\.length\\s*>\\s*0$`).exec(cond)
    || new RegExp(`^${path}\\.length\\s*!==?\\s*0$`).exec(cond)
    || new RegExp(`^${path}\\.length\\s*>=\\s*1$`).exec(cond);
  if (match) return { kind: 'rows', path: normalizePath(match[1]) };
  return null;
}

function lengthCondition(condition, tied = null) {
  const parsed = parseLengthCondition(condition);
  if (!parsed) return null;
  if (tied && !tied.has(parsed.path)) return null;
  return parsed.kind;
}

const EMPTY_LITERAL = "'featured12-empty'";
// Callees that convert a value to text but render no rows. A
// string conversion of the featured section concatenated with
// the empty label is the exact fragment shape this refuses.
const NON_RENDERERS = new Set([
  'String', 'Number', 'Boolean', 'Array', 'Object', 'stringify',
  'join', 'toString',
]);

function isEmptyBranch(expr) {
  return expr.includes(EMPTY_LITERAL)
    && !/\.map\s*\(/.test(expr)
    && !renderCall(expr, 'featured12|featuredSlips');
}

// Top-level statements of a renderer body in order. Statements
// after an unconditional return are dead code and are never
// reached by the proof below.
function bodyStatements(body) {
  const statements = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < body.length; i += 1) {
    const ch = body[i];
    if ('([{'.includes(ch)) depth += 1;
    else if (')]}'.includes(ch)) {
      depth -= 1;
      if (ch === '}' && depth === 0
        && /^\s*if\b/.test(body.slice(start, i + 1))
        && !/^\s*else\b/.test(body.slice(i + 1))) {
        statements.push(body.slice(start, i + 1));
        start = i + 1;
      }
    } else if (ch === ';' && depth === 0) {
      statements.push(body.slice(start, i + 1));
      start = i + 1;
    }
  }
  if (body.slice(start).trim()) statements.push(body.slice(start));
  return statements.map((stmt) => stmt.trim()).filter(Boolean); // rule-map: D36 effect=filter
}

// The destructured fields that name the featured rows. Any
// other field, however it is renamed locally, is an unrelated
// value and earns no tied path.
const TIED_FIELDS = new Set(['slips', 'featured12', 'featuredSlips']);

// Split destructuring parts into the locals that name tied
// fields and the locals that do not, so an unrelated field can
// also untie a local it shadows. Nested destructuring and rest
// locals fail closed as untied.
function destructuredLocals(parts) {
  const tiedLocals = [];
  const untiedLocals = [];
  for (const raw of String(parts).split(',')) {
    const part = raw.trim();
    if (!part) continue;
    const colon = part.indexOf(':');
    const field = (colon >= 0 ? part.slice(0, colon) : part) // rule-map: D36 effect=cap
      .trim().split('=')[0].trim();
    const local = (colon >= 0 ? part.slice(colon + 1) : part) // rule-map: D36 effect=cap
      .trim().split('=')[0].trim();
    if (!/^[A-Za-z_$][\w$]*$/.test(local)) continue;
    if (TIED_FIELDS.has(field)) tiedLocals.push(local);
    else untiedLocals.push(local);
  }
  return { tiedLocals, untiedLocals };
}

function untieLocal(tied, local) {
  for (const path of [...tied]) {
    if (path === local || path.startsWith(`${local}.`)) {
      tied.delete(path);
    }
  }
}

// The row paths a renderer parameter names. The caller passes
// the featured section, so the parameter itself, its slips and
// its nested featured section are the featured rows; a
// destructured slips or featured section names them directly.
// Any other array in the body is unrelated and earns no path.
function initialTiedPaths(params) {
  const tied = new Set();
  const text = String(params || '').trim().replace(/^\.\.\./, '');
  const first = text.split(',')[0].trim().split('=')[0].trim();
  if (text.startsWith('{')) {
    const close = text.indexOf('}');
    const inner = close >= 0 ? text.slice(1, close) : text.slice(1); // rule-map: D36 effect=cap
    for (const local of destructuredLocals(inner).tiedLocals) {
      tied.add(local);
      tied.add(`${local}.slips`);
    }
    return tied;
  }
  if (/^[A-Za-z_$][\w$]*$/.test(first)) {
    for (const suffix of ['', '.slips', '.rows', '.items',
      '.featured12', '.featured12.slips',
      '.featuredSlips', '.featuredSlips.slips']) {
      tied.add(first + suffix);
    }
  }
  return tied;
}

// Whether an expression is one of the tied row paths, allowing
// a fallback to an empty array and a filter or slice of the // rule-map: D36 effect=gate
// rows, which keeps the guard and the map on the same rows.
function isTiedExpression(expr, tied) {
  let text = String(expr).trim().replace(/;\s*$/, '');
  text = text.split(/\|\||\?\?/)[0].trim();
  while (text.startsWith('(') && text.endsWith(')')) {
    text = text.slice(1, -1).trim();
  }
  if (tied.has(normalizePath(text))) return true;
  const derived = /^([\w$]+(?:\?\.\w+|\.\w+)*)\.(?:filter|slice)\s*\(/.exec(text); // rule-map: D36 effect=gate
  return Boolean(derived && tied.has(normalizePath(derived[1])));
}

// A local alias of the tied rows joins the tied set, so
// const slips = featured.slips keeps the guard and the map
// tied to the featured rows through the alias. The reverse
// also holds: a declaration or reassignment that binds a local
// to an untied expression, or destructures an unrelated field
// into it, drops that local from the tied set, so guarding and
// mapping the reassigned name earns nothing.
function learnAlias(stmt, tied) {
  const destructured = new RegExp(
    '^(?:const|let|var)?\\s*\\(?\\s*\\{([^}]*)\\}'
    + '\\s*=\\s*([\\s\\S]+?);?\\)?$').exec(stmt);
  if (destructured && /^(?:const|let|var|\()/.test(stmt)) {
    const { tiedLocals, untiedLocals } =
      destructuredLocals(destructured[1]);
    const sourceTied = isTiedExpression(destructured[2], tied);
    for (const local of untiedLocals) untieLocal(tied, local);
    for (const local of tiedLocals) {
      if (sourceTied) {
        tied.add(local);
        tied.add(`${local}.slips`);
      } else {
        untieLocal(tied, local);
      }
    }
    return true;
  }
  const declared = /^(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([\s\S]+?);?$/
    .exec(stmt);
  const reassigned = declared ? null
    : new RegExp(
      '^([A-Za-z_$][\\w$]*)\\s*'
      + `(${COMPOUND_OPS}|=(?![=>]))`
      + '\\s*([\\s\\S]+?);?$').exec(stmt);
  const alias = declared
    ? { local: declared[1], expr: declared[2], plain: true }
    : reassigned && {
      local: reassigned[1],
      expr: reassigned[3],
      plain: reassigned[2] === '=',
    };
  if (alias) {
    if (alias.plain && isTiedExpression(alias.expr, tied)) {
      tied.add(alias.local);
      tied.add(`${alias.local}.slips`);
    } else {
      untieLocal(tied, alias.local);
    }
    return true;
  }
  return false;
}

// Any other assignment to a tied local, wherever it sits in a
// statement, unties that local. A plain alias statement is
// judged by learnAlias above, but a reassignment behind a
// condition, inside a bare block or loop, behind a
// short-circuit operator, by destructuring at any nesting
// depth, by any compound assignment operator, by increment,
// as a loop variable, or into a property of the tied rows can
// all replace or mutate the rows before the guard and the map
// read them, so guarding and mapping the name afterwards earns
// nothing. Comparisons, object keys and property reads of the
// same name assign nothing and leave the tie standing.
function untieAssigned(stmt, tied) {
  const roots = [...new Set(
    [...tied].map((path) => path.split('.')[0]))];
  for (const root of roots) {
    if (destructuringAssigns(String(stmt), root)) {
      untieLocal(tied, root);
      continue;
    }
    const esc = root.replace(/\$/g, '\\$');
    const patterns = [
      new RegExp(
        `\\b${esc}\\b(?:\\s*\\.\\s*[A-Za-z_$][\\w$]*`
        + '|\\s*\\[[^\\]]*\\])*\\s*'
        + `(?:${COMPOUND_OPS}|=(?![=>]))`),
      new RegExp(`\\b${esc}\\s*(?:\\+\\+|--)`),
      new RegExp(`(?:\\+\\+|--)\\s*${esc}\\b`),
      new RegExp(
        `\\bfor\\s*\\(\\s*(?:const|let|var)?\\s*${esc}\\s+(?:of|in)\\b`),
    ];
    for (const pattern of patterns) {
      for (const match of String(stmt).matchAll(
        new RegExp(pattern.source, 'g'))) {
        const before = String(stmt).slice(
          Math.max(0, match.index - 1), match.index);
        if (/[\w$.]/.test(before)) continue;
        untieLocal(tied, root);
        break;
      }
    }
  }
}

// Whether an expression maps the tied rows themselves, not some
// other array that happens to sit beside a featured word.
function mapsTiedRows(expr, tied) {
  for (const match of String(expr).matchAll(
    /([\w$]+(?:\?\.\w+|\.\w+)*)\s*(?:\?\.)?\.map\s*\(/g)) {
    if (tied.has(normalizePath(match[1]))) return true;
  }
  for (const match of String(expr).matchAll(/\(([^()]*)\)\.map\s*\(/g)) {
    if (isTiedExpression(match[1], tied)) return true;
  }
  return false;
}

// A defined renderer proves itself only by reachable paths tied
// to the featured rows: the empty state returned when those
// rows are empty, and those rows mapped when they exist. A
// guard on an unrelated array, an unproven guarded return that
// could pre-empt either path, and dead fragments after an
// unconditional return all earn nothing.
function rendererBodyBound(definition) {
  if (!definition) return false;
  const tied = initialTiedPaths(definition.params);
  let emptyPath = false;
  let rowsPath = false;
  for (const stmt of bodyStatements(definition.body)) {
    if (learnAlias(stmt, tied)) continue;
    untieAssigned(stmt, tied);
    const guarded = /^if\s*\(([^)]*)\)\s*\{?\s*return\b([\s\S]*)$/
      .exec(stmt);
    if (guarded) {
      const kind = lengthCondition(guarded[1], tied);
      if (kind === 'empty' && isEmptyBranch(guarded[2])) {
        emptyPath = true;
        continue;
      }
      if (kind === 'rows' && mapsTiedRows(guarded[2], tied)
        && !guarded[2].includes(EMPTY_LITERAL)) {
        rowsPath = true;
        continue;
      }
      return false;
    }
    if (/^return\b/.test(stmt)) {
      const expr = stmt.replace(/^return\b/, '').replace(/;\s*$/, '');
      const ternary = splitTernary(expr);
      if (ternary && lengthCondition(ternary.condition, tied)) {
        const kind = lengthCondition(ternary.condition, tied);
        const emptySide = kind === 'empty'
          ? ternary.whenTrue : ternary.whenFalse;
        const rowsSide = kind === 'empty'
          ? ternary.whenFalse : ternary.whenTrue;
        if (isEmptyBranch(emptySide)) emptyPath = true;
        if (mapsTiedRows(rowsSide, tied)) rowsPath = true;
      } else if (mapsTiedRows(expr, tied)
        && !expr.includes(EMPTY_LITERAL)) {
        rowsPath = true;
      } else if (isEmptyBranch(expr) && rowsPath) {
        emptyPath = true;
      }
      break;
    }
  }
  return emptyPath && rowsPath;
}

// The rows side of an assignment: the featured rows mapped in
// place, or a render call taking the featured section. When the
// callee is defined in this file its reachable paths must map
// the tied rows without an unrelated guard pre-empting them; a
// known text conversion never does.
function isRowsBranch(expr, code) {
  const featuredPaths = new Set();
  for (const match of String(expr).matchAll(
    /\b([A-Za-z_$][\w$]*\.(?:featured12|featuredSlips)(?:\.slips)?)\b/g)) {
    featuredPaths.add(match[1]);
  }
  if (mapsTiedRows(expr, featuredPaths)) return true;
  const callee = renderCall(expr, 'featured12|featuredSlips');
  if (!callee || NON_RENDERERS.has(callee)) return false;
  const definition = rendererDefinition(code, callee);
  if (!definition) return true;
  if (rendererBodyBound(definition)) return true;
  const tied = initialTiedPaths(definition.params);
  for (const stmt of bodyStatements(definition.body)) {
    if (learnAlias(stmt, tied)) continue;
    untieAssigned(stmt, tied);
    const guarded = /^if\s*\(([^)]*)\)\s*\{?\s*return\b([\s\S]*)$/
      .exec(stmt);
    if (guarded) {
      const kind = lengthCondition(guarded[1], tied);
      if (kind === 'empty' && isEmptyBranch(guarded[2])) continue;
      if (kind === 'rows' && mapsTiedRows(guarded[2], tied)) return true;
      return false;
    }
    if (/^return\b/.test(stmt)) {
      const expr2 = stmt.replace(/^return\b/, '').replace(/;\s*$/, '');
      const ternary = splitTernary(expr2);
      if (ternary && lengthCondition(ternary.condition, tied)) {
        const rowsSide = lengthCondition(ternary.condition, tied) === 'rows'
          ? ternary.whenTrue : ternary.whenFalse;
        return mapsTiedRows(rowsSide, tied);
      }
      return mapsTiedRows(expr2, tied)
        && !expr2.includes(EMPTY_LITERAL);
    }
  }
  return false;
}

// A renderer is bound only when the final assignment in a
// reachable scope renders rows on the non-empty path and shows the named
// empty state on the empty path and nowhere else: either the
// assignment itself is a length ternary on the featured rows
// with the render call on the rows side and the empty state on
// the empty side, or it plainly calls a defined renderer whose
// reachable tied paths do both. A conversion beside an
// unconditional empty label, a guard on an unrelated array,
// dead code after an early return, a good assignment in a dead
// scope, and a later overwrite in the same scope all earn
// nothing.
export function featuredRendererBound(js) {
  if (!analysableJs(js)) return false;
  const code = maskJsLiterals(js);
  return finalContainerAssignments(code, 'featured12|featuredSlips')
    .some((side) => {
      const ternary = splitTernary(side);
      if (ternary) {
        const parsed = parseLengthCondition(ternary.condition);
        if (!parsed
          || !/^[A-Za-z_$][\w$]*\.(?:featured12|featuredSlips)(?:\.slips)?$/
            .test(parsed.path)) return false;
        const emptySide = parsed.kind === 'empty'
          ? ternary.whenTrue : ternary.whenFalse;
        const rowsSide = parsed.kind === 'empty'
          ? ternary.whenFalse : ternary.whenTrue;
        return isEmptyBranch(emptySide)
          && isRowsBranch(rowsSide, code);
      }
      if (side.includes(EMPTY_LITERAL)) return false;
      const callee = renderCall(side, 'featured12|featuredSlips');
      if (!callee || NON_RENDERERS.has(callee)) return false;
      return rendererBodyBound(rendererDefinition(code, callee));
    });
}

// The adopted renderer is bound only when the final assignment
// in a reachable scope into the board slips container itself
// renders the board51 rows through a call taking them. A
// conditional empty string beside a bare board51 word, a good
// assignment in a dead scope, and a later overwrite in the
// same scope, earn nothing.
export function adoptedRendererBound(js) {
  if (!analysableJs(js)) return false;
  const code = maskJsLiterals(js);
  return finalContainerAssignments(code, 'boardSlips')
    .some((side) => {
      const callee = renderCall(side, 'board51');
      return Boolean(callee) && !NON_RENDERERS.has(callee);
    });
}

// Observe the subscriber files on disk. Featured proof needs the
// visible container order and a bound renderer in app.js. Motion
// code presence is recorded separately and never counts alone.
function observeSubscriberFiles() {
  const read = (name) => {
    try { return readFileSync(join(HERE, name), 'utf8'); }
    catch { return ''; }
  };
  const html = read('index.html');
  const js = read('app.js');
  const css = read('app.css');
  return {
    sections: parseRenderedSections(html, css, js),
    featured_renderer_present: featuredRendererBound(js),
    adopted_renderer_present: adoptedRendererBound(js),
    motion_code_present: css.includes('prefers-reduced-motion')
      && js.includes('motionPause'),
  };
}

// Mobile proof artefact binding: exact expected head, producer
// and source supplied independently by the closeout caller, a
// record identity and content hash, captured today in Nigerian
// time and not in the future, a real mobile viewport, reduced
// motion respected and the pause control exercised. A hand-made
// object with invented fields and no expected producer or source
// binding earns nothing.
function mobileProofBinding(proof, expected, nowMs) {
  const p = obj(proof);
  const e = obj(expected);
  const capturedMs = typeof p.captured_at === 'string'
    ? Date.parse(p.captured_at) : NaN;
  const binding = {
    head: nonEmpty(p.head) ? p.head : null,
    captured_at: nonEmpty(p.captured_at) ? p.captured_at : null,
    viewport_width: Number.isInteger(p.viewport_width)
      ? p.viewport_width : null,
    source_id: nonEmpty(p.source_id) ? p.source_id : null,
    producer_id: nonEmpty(p.producer_id) ? p.producer_id : null,
    record_id: nonEmpty(p.record_id) ? p.record_id : null,
    artefact_sha256: typeof p.artefact_sha256 === 'string'
      && /^[0-9a-f]{64}$/.test(p.artefact_sha256)
      ? p.artefact_sha256 : null,
    bound: false,
    reason: null,
  };
  if (!p || Object.keys(p).length === 0) {
    binding.reason = 'mobile_proof_artefact_missing';
  } else if (!nonEmpty(e.head) || binding.head !== e.head) {
    binding.reason = 'mobile_proof_head_mismatch';
  } else if (!nonEmpty(e.producer_id)
    || binding.producer_id !== e.producer_id) {
    binding.reason = 'mobile_proof_producer_mismatch';
  } else if (!nonEmpty(e.source_id)
    || binding.source_id !== e.source_id) {
    binding.reason = 'mobile_proof_source_mismatch';
  } else if (!binding.record_id || !binding.artefact_sha256) {
    binding.reason = 'mobile_proof_record_unbound';
  } else if (!Number.isFinite(capturedMs)) {
    binding.reason = 'mobile_proof_stale';
  } else if (capturedMs > nowMs + 5 * 60 * 1000) {
    binding.reason = 'mobile_proof_future';
  } else if (lagosDate(capturedMs) !== lagosDate(nowMs)) {
    binding.reason = 'mobile_proof_stale';
  } else if (!binding.viewport_width
    || binding.viewport_width < 240 || binding.viewport_width > 480) {
    binding.reason = 'mobile_proof_viewport_invalid';
  } else if (p.reduced_motion_respected !== true
    || p.motion_pause_exercised !== true) {
    binding.reason = 'mobile_proof_motion_unproven';
  } else {
    binding.bound = true;
  }
  return binding;
}

const emptySource = () => ({
  sections: [],
  featured_renderer_bound: false,
  adopted_rows: 0,
  adopted_categories: [],
  adopted_statuses: [],
  adopted_renderer_bound: false,
  board_date: null,
  generation_id: null,
  mobile_motion: {
    mobile_proven: false, reduced_motion_respected: false,
    motion_pause_exercised: false,
    head: null, producer_id: null, source_id: null, record_id: null,
    artefact_sha256: null, captured_at: null, viewport_width: null,
  },
  unavailable_text: null,
  unavailable_missing_fields: [],
});
const ADOPTED_ROW_STATUSES = new Set([
  'booked', 'empty', 'short', 'alias', 'benchmark', 'print-only',
  'shadow-stripped', 'not-live', 'unknown-stripped', 'retired-stripped',
]);

// Observe the frontend source artefacts. A failed check yields a
// source shape the producer rejects, never a caller-asserted pass. // rule-map: D36 effect=gate
export function observeFrontendSource(options = {}) {
  const nowMs = Number.isFinite(options.nowMs) ? options.nowMs : Date.now();
  const binding = boardBinding(options.board, options.expectedBoard, nowMs);
  const files = observeSubscriberFiles();
  const mobile = mobileProofBinding(options.mobileProof, {
    head: options.expectedHead,
    producer_id: options.expectedMobileProducer,
    source_id: options.expectedMobileSource,
  }, nowMs);
  const checks = {
    board_bound: binding.bound,
    featured12_first: false,
    featured_renderer_present: files.featured_renderer_present,
    adopted51_rows: false,
    adopted_renderer_present: files.adopted_renderer_present,
    mobile_motion: false,
    motion_code_present: files.motion_code_present,
    unavailable_verbatim: false,
  };
  if (!binding.bound) {
    return {
      source: emptySource(), checks,
      board_date: binding.board_date, board_binding: binding,
      mobile_binding: mobile, sections: files.sections,
    };
  }

  const paid = boardForTier(options.board, 'odogwu');
  const rows = arr(paid.board51);
  const categories = rows.map((r) => obj(r).category);
  const statuses = rows.map((r) => obj(r).status);
  const expectedCategories = BOARD_51_DEFS.map((d) => d.category);
  // Scaffold alone earns nothing: exact categories, lawful
  // statuses, real fixtures, at least one booked row carrying a
  // code, a load link and legs, and the bound adopted renderer.
  checks.adopted51_rows = paid.access === 'full'
    && categories.length === expectedCategories.length
    && categories.every((c, i) => c === expectedCategories[i])
    && statuses.every((status) => ADOPTED_ROW_STATUSES.has(status))
    && arr(paid.fixtures).length > 0
    && rows.some((r) => obj(r).status === 'booked'
      && nonEmpty(obj(r).code)
      && nonEmpty(obj(r).loadUrl)
      && Number.isInteger(obj(r).legs) && obj(r).legs > 0)
    && files.adopted_renderer_present;

  checks.featured12_first = files.sections[0] === 'featured12'
    && files.sections.indexOf('adopted51') > 0
    && files.featured_renderer_present;

  const unavailable = arr(paid.fixtures)
    .map((f) => obj(obj(f).explanation))
    .find((e) => arr(e.missing).length > 0 // rule-map: D36 effect=cap
      && nonEmpty(e.note)
      && e.note.includes("Not publicly available in today's bundle:")
      && arr(e.missing).every((m) => e.note.includes(m)));
  checks.unavailable_verbatim = Boolean(unavailable);

  checks.mobile_motion = mobile.bound && files.motion_code_present;

  const source = {
    sections: checks.featured12_first ? files.sections : [],
    featured_renderer_bound: checks.featured12_first,
    adopted_rows: checks.adopted51_rows ? categories.length : 0,
    adopted_categories: checks.adopted51_rows ? categories : [],
    adopted_statuses: checks.adopted51_rows ? statuses : [],
    adopted_renderer_bound: checks.adopted51_rows
      && files.adopted_renderer_present,
    board_date: binding.board_date,
    generation_id: binding.generation_id,
    mobile_motion: {
      mobile_proven: checks.mobile_motion,
      reduced_motion_respected: checks.mobile_motion,
      motion_pause_exercised: checks.mobile_motion,
      head: checks.mobile_motion ? mobile.head : null,
      producer_id: checks.mobile_motion ? mobile.producer_id : null,
      source_id: checks.mobile_motion ? mobile.source_id : null,
      record_id: checks.mobile_motion ? mobile.record_id : null,
      artefact_sha256: checks.mobile_motion
        ? mobile.artefact_sha256 : null,
      captured_at: checks.mobile_motion ? mobile.captured_at : null,
      viewport_width: checks.mobile_motion
        ? mobile.viewport_width : null,
    },
    unavailable_text: unavailable ? unavailable.note : null,
    unavailable_missing_fields: unavailable
      ? arr(unavailable.missing) : [],
  };
  return {
    source, checks,
    board_date: binding.board_date, board_binding: binding,
    mobile_binding: mobile, sections: files.sections,
  };
}

// Judge the frontend surface from observed artefacts. The full
// prepared-heads verdict is returned so missing admin, backend,
// dashboard and chats proof stays named; spend is never allowed
// from this caller alone.
export function frontendPreparedHeads(options = {}) {
  const observed = observeFrontendSource(options);
  const evidence = frontendEvidence(observed.source);
  const verdict = preparedHeadsFromSources(
    { frontend: observed.source });
  return {
    ok: true,
    frontend: verdict.surfaces.frontend,
    evidence,
    checks: observed.checks,
    sections: observed.sections,
    board_date: observed.board_date,
    board_binding: observed.board_binding,
    mobile_binding: observed.mobile_binding,
    ready: verdict.ready,
    spend_allowed: false,
    surfaces: verdict.surfaces,
    note: verdict.note,
  };
}
