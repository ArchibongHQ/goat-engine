// Real frontend caller for the prepared-heads readiness contract.
// Purpose: prove featured 12 first, adopted 51 rows, mobile motion
// and unavailable verbatim from observed artefacts, never asserted
// booleans. The board must be the real loaded board for today in
// Nigerian time, bound by date, source and generation to what
// the closeout caller expected; a withheld, stale or hand-made board fails
// closed by name. Featured order is derived from the subscriber
// files on disk, so until a featured renderer exists in index.html
// and app.js that proof stays missing by name. Mobile motion needs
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
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0;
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

function maskJsLiterals(text) {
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
      if (CONTAINER_IDS.has(content)) out += ch + content + ch;
      else if (EMPTY_STATE_TEXT.test(content)) out += "'featured12-empty'";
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
        if (CONTAINER_IDS.has(content)) out += '`' + content + '`';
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
      while (j < src.length && /[\w$]/.test(src[j])) j += 1;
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

// Stylesheet hiding for one element, cascade included: a rule
// whose last compound selector can match it contributes its
// hiding-relevant declarations, and per property the winning
// declaration decides, !important first, then specificity, then
// source order. So section{display:none} hides a section
// container or ancestor, section.on{display:block} shows one
// carrying the on class, and a later showing rule at equal or
// higher specificity earns the section back. Descendant rules
// such as '#featured12 .card' target the card, not the
// container, because only the last compound is read. An inline
// declaration beats the stylesheet unless the stylesheet rule
// is !important.
function stylesheetHides(css, tag, inline = new Map()) {
  const rules = String(css || '').replace(/\/\*[\s\S]*?\*\//g, '');
  const winners = new Map();
  let order = 0;
  for (const rule of rules.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    order += 1;
    const decls = hidingDeclarations(rule[2]);
    if (decls.size === 0) continue;
    for (const selector of rule[1].split(',')) {
      const compounds = selector.trim().split(/[\s>+~]+/).filter(Boolean);
      const last = compounds[compounds.length - 1] || '';
      if (!last || !compoundMatchesElement(last, tag)) continue;
      const spec = compoundSpecificity(last);
      for (const [prop, decl] of decls) {
        const prev = winners.get(prop);
        const wins = !prev
          || (decl.important && !prev.important)
          || (decl.important === prev.important
            && (spec[0] > prev.spec[0]
              || (spec[0] === prev.spec[0] && spec[1] > prev.spec[1])
              || (spec[0] === prev.spec[0] && spec[1] === prev.spec[1]
                && spec[2] >= prev.spec[2])));
        if (wins) winners.set(prop, { ...decl, spec, order });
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
function tagHidden(tag, css) {
  const attrs = tagAttributes(tag);
  const classes = (attrs.get('class') || '')
    .split(/\s+/).filter(Boolean);
  const inline = hidingDeclarations(attrs.get('style') || '');
  return attrs.has('hidden')
    || (attrs.get('aria-hidden') || '').toLowerCase() === 'true'
    || [...inline].some(([prop, decl]) =>
      declarationHides(prop, decl.value))
    || classes.some((name) => HIDDEN_CLASSES.has(name.toLowerCase()))
    || stylesheetHides(css, tag, inline);
}

const VOID_TAGS = new Set([
  'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
  'link', 'meta', 'param', 'source', 'track', 'wbr',
]);

// A tab section hidden by an element rule is not permanently
// hidden when the stylesheet shows it under an added class and
// the router code toggles that class onto the section whose id
// matches the route: the board section is reachable at its
// hash, and order inside it is real order. Without both the
// showing rule and the toggle code, the ancestor hides as
// usual. The container itself never gets this allowance.
function ancestorActivatable(tag, css, js) {
  if (tagName(tag) !== 'section' || !js) return false;
  const attrs = tagAttributes(tag);
  if (attrs.has('hidden')
    || (attrs.get('class') || '').split(/\s+/)
      .some((name) => HIDDEN_CLASSES.has(name.toLowerCase()))) {
    return false;
  }
  if (!stylesheetHides(css, tag)) return false;
  const shown = tag.replace(/^(<section\b[^>]*?)\/?>$/i,
    (whole, open) => (attrs.has('class')
      ? open.replace(/class=(["'])([^"']*)\1/i,
        (m, q, value) => `class=${q}${value} on${q}`)
        .replace(/class=([^\s>"']+)/i, 'class="$1 on"')
      : `${open} class="on"`) + '>');
  if (stylesheetHides(css, shown)) return false;
  return /classList\.toggle\(\s*['"]on['"]\s*,[^)]*\.id\s*===/
    .test(js);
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
    const id = tagAttribute(tag, 'id');
    const section = tagAttribute(tag, 'data-section');
    if ((id && idRe.test(id)) || (section && idRe.test(section))) {
      const hiddenByAncestor = stack.some((entry) => entry.hidden);
      return hiddenByAncestor || tagHidden(tag, css)
        ? -1 : match.index;
    }
    if (!VOID_TAGS.has(name) && match[3] !== '/') {
      stack.push({
        name,
        hidden: name === 'template'
          || (tagHidden(tag, css)
            && !ancestorActivatable(tag, css, js)),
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
  if (featuredAt >= 0 && adoptedAt >= 0) {
    sections.push(...(featuredAt < adoptedAt
      ? ['featured12', 'adopted51'] : ['adopted51', 'featured12']));
  } else if (adoptedAt >= 0) {
    sections.push('adopted51');
  } else if (featuredAt >= 0) {
    sections.push('featured12');
  }
  return sections;
}

// Every right-hand side assigned into a named container, read
// from masked code. Proof is judged on the assignment itself,
// never on fragments elsewhere in the file: an empty-string
// assignment beside an unrelated board read and a dead empty
// label is not a renderer.
function containerAssignments(code, ids) {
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
    sides.push(code.slice(start, end));
  }
  return sides;
}

// The body of a named function definition in masked code, or
// null. The real featured renderer keeps its empty state inside
// the renderer function, so that body is part of the proof.
function functionBody(code, name) {
  const pattern = new RegExp(
    `(?:function\\s+${name}\\s*\\([^)]*\\)`
    + `|(?:const|let|var)\\s+${name}\\s*=\\s*`
    + `(?:function\\s*)?\\([^)]*\\)\\s*(?:=>)?)\\s*\\{`);
  const match = pattern.exec(code);
  if (!match) return null;
  let depth = 1;
  let end = match.index + match[0].length;
  const start = end;
  while (end < code.length && depth > 0) {
    if (code[end] === '{') depth += 1;
    else if (code[end] === '}') depth -= 1;
    end += 1;
  }
  return depth === 0 ? code.slice(start, end - 1) : null;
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

// What a length condition means: 'empty' when true means no
// rows, 'rows' when true means rows exist, null when the
// condition says neither plainly. Fragments such as a bare
// length read beside an empty label prove no path at all.
function lengthCondition(condition) {
  const cond = String(condition).trim()
    .replace(/^\((.*)\)$/s, '$1').trim();
  if (/^!\s*[\w$.]+\.length$/.test(cond)
    || /^[\w$.]+\.length\s*===?\s*0$/.test(cond)
    || /^[\w$.]+\.length\s*<\s*1$/.test(cond)) return 'empty';
  if (/^[\w$.]+\.length$/.test(cond)
    || /^[\w$.]+\.length\s*>\s*0$/.test(cond)
    || /^[\w$.]+\.length\s*!==?\s*0$/.test(cond)) return 'rows';
  return null;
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
  return statements.map((stmt) => stmt.trim()).filter(Boolean);
}

// A defined renderer proves itself only by reachable paths:
// the empty state returned on the empty path, and rows mapped
// on the non-empty path. An early unconditional return makes
// everything after it dead, so empty and map fragments sitting
// there earn nothing, and an unconditional empty label beside
// a conversion earns nothing either.
function rendererBodyBound(body) {
  if (!body) return false;
  let emptyPath = false;
  let rowsPath = false;
  for (const stmt of bodyStatements(body)) {
    const guarded = /^if\s*\(([^)]*)\)\s*\{?\s*return\b([\s\S]*)$/
      .exec(stmt);
    if (guarded) {
      const kind = lengthCondition(guarded[1]);
      if (kind === 'empty' && isEmptyBranch(guarded[2])) {
        emptyPath = true;
      }
      if (kind === 'rows' && /\.map\s*\(/.test(guarded[2])) {
        rowsPath = true;
      }
      continue;
    }
    if (/^return\b/.test(stmt)) {
      const expr = stmt.replace(/^return\b/, '').replace(/;\s*$/, '');
      const ternary = splitTernary(expr);
      if (ternary && lengthCondition(ternary.condition)) {
        const kind = lengthCondition(ternary.condition);
        const emptySide = kind === 'empty'
          ? ternary.whenTrue : ternary.whenFalse;
        const rowsSide = kind === 'empty'
          ? ternary.whenFalse : ternary.whenTrue;
        if (isEmptyBranch(emptySide)) emptyPath = true;
        if (/\.map\s*\(/.test(rowsSide)) rowsPath = true;
      } else if (/\.map\s*\(/.test(expr)
        && !expr.includes(EMPTY_LITERAL)) {
        rowsPath = true;
      } else if (isEmptyBranch(expr) && rowsPath) {
        // Rows returned under a rows guard above; this plain
        // empty return is the empty path.
        emptyPath = true;
      }
      break; // unconditional return: the rest is dead code
    }
  }
  return emptyPath && rowsPath;
}

// The body of the renderer a call names, block or arrow
// expression alike, or null when it is defined elsewhere.
function rendererBody(code, name) {
  const block = functionBody(code, name);
  if (block) return block;
  const pattern = new RegExp(
    `(?:const|let|var)\\s+${name}\\s*=\\s*`
    + `\\([^)]*\\)\\s*=>\\s*([^;]+);`);
  const match = pattern.exec(code);
  return match ? `return ${match[1]};` : null;
}

// The rows side of an assignment: a render call taking the
// featured section, or the section rows mapped in place. When
// the callee is defined in this file its body must render rows
// on a reachable path; a known text conversion never does.
function isRowsBranch(expr, code) {
  if (/\.map\s*\(/.test(expr)
    && /\b\w+\.(?:featured12|featuredSlips)\b/.test(expr)) return true;
  const callee = renderCall(expr, 'featured12|featuredSlips');
  if (!callee || NON_RENDERERS.has(callee)) return false;
  const body = rendererBody(code, callee);
  if (!body) return true; // defined elsewhere, named limit
  for (const stmt of bodyStatements(body)) {
    const guarded = /^if\s*\(([^)]*)\)\s*\{?\s*return\b([\s\S]*)$/
      .exec(stmt);
    if (guarded) {
      if (lengthCondition(guarded[1]) === 'rows'
        && /\.map\s*\(/.test(guarded[2])) return true;
      continue;
    }
    if (/^return\b/.test(stmt)) {
      const ternary = splitTernary(
        stmt.replace(/^return\b/, '').replace(/;\s*$/, ''));
      if (ternary && lengthCondition(ternary.condition)) {
        const rowsSide = lengthCondition(ternary.condition) === 'rows'
          ? ternary.whenTrue : ternary.whenFalse;
        return /\.map\s*\(/.test(rowsSide);
      }
      return /\.map\s*\(/.test(stmt)
        && !stmt.includes(EMPTY_LITERAL);
    }
  }
  return false;
}

// A renderer is bound only when rows render on the non-empty
// path and the named empty state shows on the empty path and
// nowhere else: either the assignment itself is a length
// ternary with the render call on the rows side and the empty
// state on the empty side, or it plainly calls a defined
// renderer whose reachable paths do both. A conversion beside
// an unconditional empty label, fragments assembled inside the
// assignment, and dead code after an early return earn nothing.
export function featuredRendererBound(js) {
  const code = maskJsLiterals(js);
  return containerAssignments(code, 'featured12|featuredSlips')
    .some((side) => {
      const ternary = splitTernary(side);
      if (ternary) {
        if (!/\b\w+\.(?:featured12|featuredSlips)\b/
          .test(ternary.condition)) return false;
        const kind = lengthCondition(ternary.condition);
        if (!kind) return false;
        const emptySide = kind === 'empty'
          ? ternary.whenTrue : ternary.whenFalse;
        const rowsSide = kind === 'empty'
          ? ternary.whenFalse : ternary.whenTrue;
        return isEmptyBranch(emptySide)
          && isRowsBranch(rowsSide, code);
      }
      if (side.includes(EMPTY_LITERAL)) return false;
      const callee = renderCall(side, 'featured12|featuredSlips');
      if (!callee || NON_RENDERERS.has(callee)) return false;
      return rendererBodyBound(rendererBody(code, callee));
    });
}

// The adopted renderer is bound only when the assignment into
// the board slips container itself renders the board51 rows
// through a call taking them. A conditional empty string beside
// a bare board51 word earns nothing.
export function adoptedRendererBound(js) {
  const code = maskJsLiterals(js);
  return containerAssignments(code, 'boardSlips')
    .some((side) => Boolean(renderCall(side, 'board51')));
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
// source shape the producer rejects, never a caller-asserted pass.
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
    .find((e) => arr(e.missing).length > 0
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
