// Real frontend caller for the prepared-heads readiness contract.
// Purpose: prove featured 12 first, adopted 51 rows, mobile motion
// and unavailable verbatim from observed artefacts, never asserted
// booleans. The board must be the real loaded board for today in
// Nigerian time, bound by date and source to what the closeout
// caller expected; a withheld, stale or hand-made board fails
// closed by name. Featured order is derived from the subscriber
// files on disk, so until a featured renderer exists in index.html
// and app.js that proof stays missing by name. Mobile motion needs
// a bound device proof artefact beside the code; code presence
// alone is never device proof. No spend is allowed from this
// caller alone, and other surfaces stay missing and named.
import { readFileSync } from 'node:fs';
import { Script } from 'node:vm';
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

// Board binding, same rule as the dashboard caller: date today in
// Africa/Lagos, status published, source named, and both matching
// the binding the closeout caller expected from the real board.
function boardBinding(board, expected, nowMs) {
  const b = obj(board);
  const e = obj(expected);
  const binding = {
    board_date: typeof b.date === 'string' ? b.date : null,
    board_status: typeof b.status === 'string' ? b.status : null,
    source_id: nonEmpty(b.source) ? b.source : null,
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
  } else if (e.board_date !== binding.board_date
    || e.source_id !== binding.source_id) {
    binding.reason = 'board_binding_mismatch';
  } else {
    binding.bound = true;
  }
  return binding;
}

// Rendered section order from subscriber markup. A featured
// container must appear before the adopted board slips container.
// Exported pure so the order rule is testable without pretending
// the current markup has a featured section it does not have.
export function parseRenderedSections(html) {
  const text = typeof html === 'string' ? html : '';
  const featuredAt = text.search(
    /id=["'](?:featured12|featuredSlips)["']|data-section=["']featured12["']/);
  const adoptedAt = text.search(/id=["']boardSlips["']/);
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
//
// Whether a slash opens a regex or divides depends on full
// expression and statement context, so the masker is a tokenizer
// with a frame stack, not a keyword list. It tracks control-head
// parentheses, function, method, arrow and class bodies in both
// declaration and expression position, object and class member
// state, ternary colons, postfix increment, and the contextual
// keywords await, yield and for-of. A slash after a value, a
// value parenthesis or bracket, an object, function-expression,
// arrow-body or class-expression close, or a postfix increment
// divides. A slash after an operator, an expression keyword such
// as throw, instanceof, extends or case, a control-head close,
// or a block, function-declaration or class-declaration close
// opens a regex. The caller also gates the whole source through
// the real V8 parser (node:vm Script) before masking, so
// unparseable text earns nothing. The served app.js is a classic
// script, so module-only syntax fails closed by name in the
// limits, never silently counted.
const CONTAINER_IDS = new Set(['featured12', 'featuredSlips', 'boardSlips']);
const EMPTY_STATE_TEXT = /No featured|featured12-empty|featured[\s\S]{0,80}empty/i;
const EXPR_KEYWORDS = new Set(['return', 'throw', 'case', 'typeof',
  'delete', 'void', 'in', 'instanceof', 'new', 'else', 'do',
  'extends', 'default']);
const CONTROL_WORDS = new Set(['if', 'for', 'while', 'with',
  'switch', 'catch']);
const PUNCTUATORS = ['>>>=', '...', '===', '!==', '>>>', '<<=',
  '>>=', '**=', '&&=', '||=', '??=', '=>', '++', '--', '&&', '||',
  '??', '?.', '==', '!=', '<=', '>=', '+=', '-=', '*=', '%=',
  '&=', '|=', '^=', '<<', '>>', '**', '?.'];
const ID_START = /[\p{ID_Start}$_]/u;
const ID_CONTINUE = /[\p{ID_Continue}$\u200c\u200d]/u;

function maskJsLiterals(text) {
  const src = typeof text === 'string' ? text : '';
  let out = '';
  let i = 0;
  let line = 1;
  const stack = [];
  const pending = [];
  const history = [];
  let prev = null;
  let nextBrace = null;
  let pendingArrow = null;
  let failed = false;

  const top = () => stack[stack.length - 1] || null;
  // Class bodies carry declaration or expression kinds; one
  // predicate reads both so no class-context check can test a
  // kind value that is never assigned.
  const isClassFrame = (f) => Boolean(f)
    && (f.braceKind === 'class-decl' || f.braceKind === 'class-expr');
  const isKeyFrame = (f) => Boolean(f)
    && (f.braceKind === 'object' || isClassFrame(f));
  // A class field needs no semicolon before the next member
  // when a line terminator separates them: automatic semicolon
  // insertion ends the field. Without restoring member-key
  // expectation the next member reads as plain values, its body
  // as a plain block, and await or yield inside it as plain
  // identifiers, so a regex after them reads as division and
  // leaks. Restoration fires only at class level (looking
  // through expression arrow scopes a field initializer opened,
  // which the inserted semicolon also closes), only across a
  // line terminator, and only where the previous token can end
  // a bare field (the member name itself) or a field
  // initializer (a value, including a value parenthesis: a
  // call, grouping, optional call or arrow-body call close,
  // never a control-head or parameter close, which end no
  // initializer). Continuation shapes never restore: an
  // operator, member access, call, index, tagged template or,
  // where an initializer is open, the instanceof and in words
  // on the next line continue the initializer, and a computed
  // name or generator star after an initializer is index or
  // multiplication continuation in the grammar, so those and
  // in or instanceof method names restore only after a bare
  // field. Anything else the parser gate already refused, so // rule-map: D36 effect=gate
  // no shape here needs a fail-closed refusal.
  const restoreClassMember = (startsMember, bareOnly = false) => {
    if (!startsMember || !prev || line <= prev.endLine) return false;
    let depth = stack.length - 1;
    while (depth >= 0 && stack[depth].kind === 'arrow-scope') {
      if (stack[depth].ternary > 0) return false;
      depth -= 1;
    }
    const frame = stack[depth];
    if (!isClassFrame(frame) || frame.expectKey || !frame.afterKey
      || frame.ternary > 0) return false;
    const bare = Boolean(prev.wasKey);
    if (bareOnly && !bare) return false;
    // A closing parenthesis ends an initializer only when it
    // closes a value parenthesis. Control-head and parameter
    // closes are told apart by the frame recorded on the
    // token, so a method or function parameter list or an if
    // head never restores member-key expectation.
    const valueParen = prev.value === ')' && prev.parenFrame
      && !prev.parenFrame.control && !prev.parenFrame.params;
    if (!bare && !(frame.fieldInit
      && (prev.kind === 'value' || valueParen))) {
      return false;
    }
    stack.length = depth + 1;
    frame.expectKey = true;
    frame.afterKey = false;
    frame.fieldInit = false;
    frame.keyPrefix = null;
    frame.keyAsync = false;
    return true;
  };
  const emit = (value, kind, regexAfter, shown) => {
    out += shown === undefined ? value : shown;
    const token = {
      value, kind, regexAfter, endLine: line, wasKey: false,
    };
    history.push(token);
    if (history.length > 8) history.shift();
    prev = token;
    return token;
  };
  const statementPosition = () => {
    if (!prev) return true;
    if ([';', '{', '}'].includes(prev.value)) return true;
    if (prev.kind === 'word'
      && ['else', 'do', 'export', 'default'].includes(prev.value)) {
      return true;
    }
    if (prev.value === ':' && prev.colonKind !== 'ternary'
      && prev.colonKind !== 'object') return true;
    if (prev.value === ')' && prev.controlParen) return true;
    return false;
  };
  const asyncContext = () => {
    for (let k = stack.length - 1; k >= 0; k -= 1) { // rule-map: D36 effect=cap
      const frame = stack[k];
      if (frame.funcBoundary) {
        return {
          async: Boolean(frame.async),
          generator: Boolean(frame.generator),
        };
      }
    }
    return { async: false, generator: false };
  };
  const popArrowScopes = () => {
    while (top() && top().kind === 'arrow-scope') stack.pop();
  };
  // Scan a template text part starting just after a backtick or
  // after a template expression close. Returns the raw content,
  // whether an expression follows, and the index past the part.
  const scanTemplatePart = (start) => {
    let j = start;
    let content = '';
    while (j < src.length) {
      if (src[j] === '\\') { content += src[j + 1] || ''; j += 2; continue; }
      if (src[j] === '`') return { content, expr: false, end: j + 1 };
      if (src[j] === '$' && src[j + 1] === '{') {
        return { content, expr: true, end: j + 2 };
      }
      if (src[j] === '\n') line += 1;
      content += src[j];
      j += 1;
    }
    return { content, expr: false, end: j, unterminated: true };
  };
  const literalShown = (content, quote) => {
    if (CONTAINER_IDS.has(content)) return quote + content + quote;
    if (EMPTY_STATE_TEXT.test(content)) return "'featured12-empty'";
    return quote + quote;
  };

  while (i < src.length && !failed) {
    const ch = src[i];
    const next = src[i + 1] || '';
    if (ch === '\n' || ch === '\u2028' || ch === '\u2029') {
      line += 1; i += 1; out += ch; continue;
    }
    if (/\s/.test(ch)) { i += 1; out += ch; continue; }
    if (ch === '/' && next === '/') {
      while (i < src.length && src[i] !== '\n'
        && src[i] !== '\u2028' && src[i] !== '\u2029') i += 1;
      out += ' ';
      continue;
    }
    if (ch === '/' && next === '*') {
      i += 2;
      let closed = false;
      while (i < src.length) {
        // Every line terminator counts, including U+2028 and
        // U+2029: one inside a block comment still separates
        // a class field from the next member for automatic
        // semicolon insertion.
        if (src[i] === '\n' || src[i] === '\u2028'
          || src[i] === '\u2029') line += 1;
        if (src[i] === '*' && src[i + 1] === '/') {
          closed = true; i += 2; break;
        }
        i += 1;
      }
      if (!closed) failed = true;
      out += ' ';
      continue;
    }
    if (ch === '<' && src.startsWith('<!--', i)) {
      while (i < src.length && src[i] !== '\n'
        && src[i] !== '\u2028' && src[i] !== '\u2029') i += 1;
      out += ' ';
      continue;
    }
    if (i === 0 && ch === '#' && next === '!') {
      while (i < src.length && src[i] !== '\n'
        && src[i] !== '\u2028' && src[i] !== '\u2029') i += 1;
      continue;
    }
    // An arrow with an expression body opens a scope so await
    // inside it reads as a keyword only for an async arrow. A
    // brace body is handled by the brace classifier instead.
    if (pendingArrow && ch !== '{') {
      stack.push({
        kind: 'arrow-scope', funcBoundary: true,
        async: pendingArrow.async, generator: false, ternary: 0,
      });
      pendingArrow = null;
    }
    let frame = top();

    if (ch === "'" || ch === '"') {
      restoreClassMember(true);
      frame = top();
      let j = i + 1;
      let content = '';
      let closed = false;
      while (j < src.length) {
        if (src[j] === '\\') {
          if (src[j + 1] === '\n') line += 1;
          content += src[j + 1] || ''; j += 2; continue;
        }
        if (src[j] === ch) { closed = true; break; }
        if (src[j] === '\n') break;
        content += src[j]; j += 1;
      }
      if (!closed) { failed = true; break; }
      const token = emit(ch, 'value', false,
        literalShown(content, ch));
      if (frame && isKeyFrame(frame) && frame.expectKey) {
        token.wasKey = true; frame.expectKey = false;
        frame.afterKey = true;
      }
      i = j + 1;
      continue;
    }
    if (ch === '`') {
      const part = scanTemplatePart(i + 1);
      if (part.unterminated) { failed = true; break; }
      if (!part.expr) {
        emit('`', 'value', false, literalShown(part.content, '`'));
        i = part.end;
        continue;
      }
      out += (EMPTY_STATE_TEXT.test(part.content)
        ? "'featured12-empty'" : '``') + '+(';
      stack.push({ kind: 'template', ternary: 0 });
      prev = {
        value: '(', kind: 'punct', regexAfter: true, endLine: line,
      };
      history.push(prev);
      i = part.end;
      continue;
    }
    if (ch === '/' && next !== '/' && next !== '*') {
      let regexAllowed = !prev || prev.regexAfter;
      if (prev && prev.kind === 'word'
        && (prev.value === 'break' || prev.value === 'continue')
        && line > prev.endLine) regexAllowed = true;
      if (regexAllowed) {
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
        if (!closed) { failed = true; break; }
        j += 1;
        while (j < src.length && /[\w$]/.test(src[j])) j += 1;
        emit('/x/', 'value', false);
        i = j;
        continue;
      }
      if (next === '=') { emit('/=', 'punct', true); i += 2; }
      else { emit('/', 'punct', true); i += 1; }
      continue;
    }
    if (/[0-9]/.test(ch) || (ch === '.' && /[0-9]/.test(next))) {
      restoreClassMember(true);
      frame = top();
      let j = i;
      while (j < src.length && /[\w.]/.test(src[j])) {
        if ((src[j] === 'e' || src[j] === 'E')
          && (src[j + 1] === '+' || src[j + 1] === '-')) j += 1;
        j += 1;
      }
      const token = emit(src.slice(i, j), 'value', false);
      if (frame && isKeyFrame(frame) && frame.expectKey) {
        token.wasKey = true; frame.expectKey = false;
        frame.afterKey = true;
      }
      i = j;
      continue;
    }
    if (ID_START.test(ch) || ch === '\\'
      || (ch === '#' && ID_START.test(next))) {
      let j = i;
      let escaped = false;
      if (src[j] === '#') j += 1;
      while (j < src.length) {
        if (src[j] === '\\' && src[j + 1] === 'u') {
          escaped = true;
          j += src[j + 2] === '{'
            ? src.indexOf('}', j) + 1 : j + 6;
          continue;
        }
        const cp = src.codePointAt(j);
        const char = String.fromCodePoint(cp);
        if (!ID_CONTINUE.test(char)) break;
        j += char.length;
      }
      const word = src.slice(i, j);
      // in and instanceof continue an open initializer, so
      // they restore only after a bare field, where they can
      // only be the next member name.
      restoreClassMember(true,
        word === 'instanceof' || word === 'in');
      frame = top();
      const isProperty = prev
        && (prev.value === '.' || prev.value === '?.');
      const inKeyFrame = frame && isKeyFrame(frame);
      const wasExpectKey = Boolean(inKeyFrame && frame.expectKey);
      let kind = 'value';
      let regexAfter = false;
      let wasKey = false;
      const classPending = pending[pending.length - 1];
      if (!escaped && !isProperty && word === 'function'
        && !wasExpectKey) {
        const asyncPrev = prev && prev.value === 'async'
          && prev.asyncCandidate;
        pending.push({
          type: 'function', depth: stack.length, stage: 'params',
          declaration: asyncPrev
            ? prev.asyncStatement : statementPosition(),
          async: Boolean(asyncPrev),
          generator: src[j] === '*'
            || /^\s*\*/.test(src.slice(j, j + 4)),
        });
        kind = 'word';
      } else if (!escaped && !isProperty && word === 'class'
        && !wasExpectKey) {
        pending.push({
          type: 'class', depth: stack.length, stage: 'name',
          declaration: statementPosition(),
        });
        kind = 'word';
      } else if (!escaped && !isProperty && word === 'extends'
        && classPending && classPending.type === 'class'
        && classPending.depth === stack.length
        && (classPending.stage === 'name'
          || classPending.stage === 'after-name')) {
        classPending.stage = 'heritage';
        kind = 'word'; regexAfter = true;
      } else if (!escaped && !isProperty && word === 'await'
        && !wasExpectKey && asyncContext().async) {
        kind = 'word'; regexAfter = true;
      } else if (!escaped && !isProperty && word === 'yield'
        && !wasExpectKey && asyncContext().generator) {
        kind = 'word'; regexAfter = true;
      } else if (!escaped && !isProperty && word === 'of'
        && frame && frame.kind === 'paren' && frame.forHead
        && frame.forState === 'after-binding') {
        frame.forState = 'head-expr';
        frame.declActive = false;
        kind = 'word'; regexAfter = true;
      } else if (!escaped && !isProperty && !wasExpectKey
        && EXPR_KEYWORDS.has(word)) {
        kind = 'word'; regexAfter = true;
      } else if (!escaped && !isProperty && !wasExpectKey
        && (CONTROL_WORDS.has(word)
          || ['else', 'do', 'try', 'finally', 'catch'].includes(word)
          || ['const', 'let', 'var', 'break', 'continue',
            'debugger', 'export', 'import'].includes(word))) {
        kind = 'word';
        regexAfter = word === 'else' || word === 'do';
      } else if (wasExpectKey) {
        wasKey = true;
        // Member prefixes keep the frame expecting the real name.
        const afterWord = src.slice(j).match(/^\s*(\S)/);
        if (['get', 'set', 'async', 'static', 'accessor']
          .includes(word) && afterWord
          && !'(:,'.includes(afterWord[1])
          && afterWord[1] !== '=' && afterWord[1] !== '}') {
          frame.keyPrefix = word;
          if (word === 'async') frame.keyAsync = true;
          wasKey = false;
        } else {
          frame.expectKey = false;
          frame.afterKey = true;
        }
      }
      if (classPending && classPending.type === 'class'
        && classPending.depth === stack.length
        && classPending.stage === 'name' && word !== 'class'
        && word !== 'extends') {
        classPending.stage = 'after-name';
      }
      if (frame && frame.kind === 'paren' && frame.forHead) {
        if (frame.forState === 'start'
          && ['const', 'let', 'var'].includes(word)) {
          frame.forState = 'after-decl';
          frame.declActive = true;
        } else if ((frame.forState === 'start'
          || frame.forState === 'after-decl')
          && kind === 'value') {
          frame.forState = 'after-binding';
        } else if (frame.forState === 'after-binding'
          && word !== 'of' && word !== 'in') {
          frame.forState = 'head-expr';
        }
      }
      if (frame && ['const', 'let', 'var'].includes(word)
        && !isProperty && !wasExpectKey) {
        frame.declActive = true;
      }
      const token = emit(word, kind, regexAfter);
      token.wasKey = wasKey;
      if (word === 'async' && !isProperty) {
        token.asyncCandidate = true;
        token.asyncStatement = statementPositionForAsync(history);
      }
      i = j;
      continue;
    }
    // Punctuators, longest first. Optional chain is not a
    // ternary question mark when a digit follows the dot.
    let punct = null;
    for (const candidate of PUNCTUATORS) {
      if (!src.startsWith(candidate, i)) continue;
      if (candidate === '?.' && /[0-9]/.test(src[i + 2] || '')) {
        continue;
      }
      punct = candidate;
      break;
    }
    if (!punct) punct = ch;
    const before = prev;
    if (punct === '(') {
      const fnPending = pending[pending.length - 1];
      const isFunctionParams = fnPending
        && fnPending.type === 'function'
        && fnPending.depth === stack.length
        && fnPending.stage === 'params';
      if (isFunctionParams) fnPending.stage = 'body';
      const isMethodParams = frame
        && isKeyFrame(frame)
        && before && (before.wasKey || frame.keyPrefix)
        && !frame.afterKeyValue;
      const control = before && before.kind === 'word'
        && CONTROL_WORDS.has(before.value) && !before.wasKey
        || (before && before.value === 'await'
          && history[history.length - 2]
          && history[history.length - 2].value === 'for');
      stack.push({
        kind: 'paren', ternary: 0, control: Boolean(control),
        params: Boolean(isFunctionParams || isMethodParams),
        methodParams: Boolean(isMethodParams),
        forHead: Boolean(control && before
          && (before.value === 'for'
            || (history[history.length - 2]
              && history[history.length - 2].value === 'for'))),
        forState: 'start',
        funcBoundary: Boolean(isFunctionParams
          || isMethodParams),
        async: isFunctionParams ? fnPending.async
          : Boolean(frame && (frame.keyPrefix === 'async'
            || frame.keyAsync)),
        generator: isFunctionParams ? fnPending.generator
          : Boolean(frame && frame.keyPrefix === '*'),
        prevWord: before ? before.value : null,
        prevAsync: Boolean(before && before.value === 'async'
          && before.asyncCandidate),
      });
      if (frame) { frame.keyPrefix = null; frame.keyAsync = false; }
      emit('(', 'punct', true);
      i += 1;
      continue;
    }
    if (punct === ')') {
      popArrowScopes();
      const paren = top();
      if (!paren || paren.kind !== 'paren') { failed = true; break; }
      stack.pop();
      const token = emit(')', 'punct', paren.control);
      token.controlParen = paren.control;
      token.parenFrame = paren;
      const parent = top();
      if (parent && parent.kind === 'paren' && parent.forHead
        && (parent.forState === 'start'
          || parent.forState === 'after-decl')) {
        parent.forState = 'after-binding';
      }
      i += 1;
      continue;
    }
    if (punct === '[') {
      restoreClassMember(true, true);
      stack.push({ kind: 'bracket', ternary: 0 });
      emit('[', 'punct', true);
      i += 1;
      continue;
    }
    if (punct === ']') {
      popArrowScopes();
      const bracket = top();
      if (!bracket || bracket.kind !== 'bracket') {
        failed = true; break;
      }
      stack.pop();
      const token = emit(']', 'value', false);
      const parent = top();
      if (parent && isKeyFrame(parent) && parent.expectKey) {
        token.wasKey = true;
        parent.expectKey = false;
        parent.afterKey = true;
      }
      if (parent && parent.kind === 'paren' && parent.forHead
        && (parent.forState === 'start'
          || parent.forState === 'after-decl')) {
        parent.forState = 'after-binding';
      }
      i += 1;
      continue;
    }
    if (punct === '{') {
      let braceKind = null;
      let braceAsync = false;
      let braceGenerator = false;
      const pend = pending[pending.length - 1];
      if (pendingArrow) {
        braceKind = 'arrow-body';
        braceAsync = pendingArrow.async;
        pendingArrow = null;
      } else if (pend && pend.type === 'function'
        && pend.depth === stack.length && pend.stage === 'body'
        && before && before.value === ')') {
        braceKind = pend.declaration
          ? 'function-decl' : 'function-expr';
        braceAsync = pend.async;
        braceGenerator = pend.generator;
        pending.pop();
      } else if (before && before.value === ')'
        && before.parenFrame && before.parenFrame.methodParams) {
        braceKind = 'method-body';
        braceAsync = before.parenFrame.async;
        braceGenerator = before.parenFrame.generator;
      } else if (before && before.value === ')'
        && before.parenFrame && before.parenFrame.control
        && history[history.length - 2]
        && history[history.length - 2].value === 'catch') {
        braceKind = 'block';
      } else if (pend && pend.type === 'class'
        && pend.depth === stack.length
        && before && (before.kind === 'value'
          || before.value === 'class' || before.value === '}'
          || before.value === ']' || before.value === ')'
          || before.value === '`')) {
        braceKind = pend.declaration ? 'class-decl' : 'class-expr';
        pending.pop();
      } else if (before && before.value === 'static'
        && frame && isClassFrame(frame)
        && frame.keyPrefix === 'static') {
        braceKind = 'static-block';
        braceAsync = true;
        frame.keyPrefix = null;
      } else if (before && before.kind === 'word'
        && ['try', 'finally', 'else', 'do', 'catch']
          .includes(before.value)) {
        braceKind = 'block';
      } else if (!before || [';', '{', '}'].includes(before.value)
        || (before.value === ')' && before.controlParen)) {
        braceKind = 'block';
      } else if (before.value === ':') {
        if (before.colonKind === 'object') braceKind = 'object';
        else if (before.colonKind === 'ternary') braceKind = 'object';
        else braceKind = 'block';
      } else if (before.kind === 'word'
        && ['const', 'let', 'var'].includes(before.value)) {
        braceKind = 'object';
      } else if (before.value === ',' && frame
        && ((frame.kind === 'paren' && frame.params)
          || frame.declActive)) {
        braceKind = 'object';
      } else if (before.value === '(' && frame
        && frame.kind === 'paren' && frame.params) {
        braceKind = 'object';
      } else if (before.value === '...' && frame
        && frame.kind === 'paren' && frame.params) {
        braceKind = 'object';
      } else if (before.regexAfter || before.value === '?'
        || before.value === '...' || before.value === '=>') {
        braceKind = 'object';
      } else {
        braceKind = 'block';
      }
      stack.push({
        kind: 'brace', braceKind, ternary: 0,
        expectKey: braceKind === 'object'
          || braceKind === 'class-decl'
          || braceKind === 'class-expr',
        afterKey: false, keyPrefix: null, declActive: false,
        funcBoundary: ['function-decl', 'function-expr',
          'arrow-body', 'method-body', 'static-block',
          'class-decl', 'class-expr'].includes(braceKind),
        async: braceAsync, generator: braceGenerator,
      });
      if (frame && frame.braceKind === 'object') {
        frame.afterKeyValue = true;
      }
      emit('{', 'punct', true);
      i += 1;
      continue;
    }
    if (punct === '}') {
      popArrowScopes();
      const brace = top();
      if (brace && brace.kind === 'template') {
        stack.pop();
        const part = scanTemplatePart(i + 1);
        if (part.unterminated) { failed = true; break; }
        out += ')+' + (EMPTY_STATE_TEXT.test(part.content)
          ? "'featured12-empty'" : '``');
        if (part.expr) {
          out += '+(';
          stack.push({ kind: 'template', ternary: 0 });
          prev = {
            value: '(', kind: 'punct', regexAfter: true,
            endLine: line,
          };
          history.push(prev);
        } else {
          prev = {
            value: '`', kind: 'value', regexAfter: false,
            endLine: line,
          };
          history.push(prev);
        }
        i = part.end;
        continue;
      }
      if (!brace || brace.kind !== 'brace') { failed = true; break; }
      stack.pop();
      const statementClose = ['block', 'function-decl',
        'class-decl', 'static-block', 'switch']
        .includes(brace.braceKind);
      emit('}', 'value', statementClose);
      const parent = top();
      if (parent && parent.kind === 'paren' && parent.forHead
        && (parent.forState === 'start'
          || parent.forState === 'after-decl')) {
        parent.forState = 'after-binding';
      }
      if (parent && isClassFrame(parent)
        && brace.braceKind === 'method-body') {
        parent.expectKey = true;
        parent.afterKey = false;
        parent.fieldInit = false;
      }
      i += 1;
      continue;
    }
    if (punct === ';' || punct === ',') {
      popArrowScopes();
      const current = top();
      if (current) {
        if (punct === ';') current.declActive = false;
        if (current.braceKind === 'object' && punct === ',') {
          current.expectKey = true;
          current.afterKey = false;
          current.afterKeyValue = false;
        }
        if (isClassFrame(current) && punct === ';') {
          current.expectKey = true;
          current.afterKey = false;
          current.fieldInit = false;
          current.keyPrefix = null;
        }
        if (current.kind === 'paren' && current.forHead
          && punct === ';') {
          current.forState = 'head-expr';
          current.declActive = false;
        }
      }
      emit(punct, 'punct', true);
      i += 1;
      continue;
    }
    if (punct === ':') {
      while (top() && top().kind === 'arrow-scope'
        && top().ternary === 0) stack.pop();
      const current = top();
      let colonKind = 'label';
      if (current && current.braceKind === 'object'
        && current.afterKey && !current.afterKeyValue) {
        colonKind = 'object';
        current.afterKeyValue = true;
      } else if (current && current.ternary > 0) {
        colonKind = 'ternary';
        current.ternary -= 1;
      } else if (current && current.braceKind === 'switch') {
        colonKind = 'case';
      }
      const token = emit(':', 'punct', true);
      token.colonKind = colonKind;
      i += 1;
      continue;
    }
    if (punct === '?') {
      const current = top();
      if (current) current.ternary += 1;
      emit('?', 'punct', true);
      i += 1;
      continue;
    }
    if (punct === '=>') {
      popArrowScopes();
      let async = false;
      if (before && before.value === ')'
        && before.parenFrame && before.parenFrame.prevAsync) {
        async = true;
      } else if (before && before.kind === 'value'
        && history[history.length - 2]
        && history[history.length - 2].value === 'async'
        && history[history.length - 2].asyncCandidate) {
        async = true;
      }
      emit('=>', 'punct', true);
      pendingArrow = { async };
      i += 2;
      continue;
    }
    if (punct === '++' || punct === '--') {
      const postfix = before && before.kind === 'value'
        && line === before.endLine;
      emit(punct, postfix ? 'value' : 'punct', !postfix);
      i += 2;
      continue;
    }
    restoreClassMember(punct === '*', true);
    frame = top();
    if (punct === '*' && frame
      && isKeyFrame(frame) && frame.expectKey) {
      frame.keyPrefix = '*';
      emit('*', 'punct', false);
      i += 1;
      continue;
    }
    if (punct === '=' && frame && isClassFrame(frame)
      && frame.afterKey) {
      frame.fieldInit = true;
    }
    const regexAfter = !(punct === '.' || punct === '?.');
    emit(punct, 'punct', regexAfter);
    i += punct.length;
  }
  if (failed || stack.some((f) => f.kind !== 'arrow-scope')) {
    return '';
  }
  return out;

  // Statement position as it was before the async word itself,
  // for async function declarations. History already holds async.
  function statementPositionForAsync(hist) {
    const beforeAsync = hist[hist.length - 2];
    if (!beforeAsync) return true;
    if ([';', '{', '}'].includes(beforeAsync.value)) return true;
    if (beforeAsync.kind === 'word'
      && ['else', 'do', 'export', 'default']
        .includes(beforeAsync.value)) return true;
    if (beforeAsync.value === ':'
      && beforeAsync.colonKind !== 'ternary'
      && beforeAsync.colonKind !== 'object') return true;
    return Boolean(beforeAsync.value === ')'
      && beforeAsync.controlParen);
  }
}

// Featured renderer call shape in app.js. Dead text earns
// nothing: the proof is read through the literal masker above,
// so the exact call shape sitting inside a string, template or
// regex literal, or a line or block comment, is masked away.
// The live code must define the cards function and assign its
// output, fed from the board featured section, into the
// featured container before the adopted board slips container
// is assigned. Exported pure for regression tests.
export function parseFeaturedRenderer(js) {
  // Real parser gate first: source the V8 parser rejects as a // rule-map: D36 effect=gate
  // classic script, which is how app.js is served, earns no
  // proof however renderer-shaped its dead text looks.
  try { new Script(typeof js === 'string' ? js : ''); }
  catch { return false; }
  const text = maskJsLiterals(js);
  const featuredAt = text.search(
    /\$\(\s*['"]featured12['"]\s*\)\.innerHTML\s*=\s*featured12Cards\(\s*b\.featured12\s*\)/);
  const adoptedAt = text.search(
    /\$\(\s*['"]boardSlips['"]\s*\)\.innerHTML\s*=/);
  return /function\s+featured12Cards\s*\(/.test(text)
    && featuredAt >= 0 && adoptedAt > featuredAt;
}

// Observe the subscriber files on disk. Featured proof needs both
// the container order and the renderer call shape in app.js.
// Motion code presence is recorded separately, never counts alone.
function observeSubscriberFiles() {
  const read = (name) => {
    try { return readFileSync(join(HERE, name), 'utf8'); }
    catch { return ''; }
  };
  const html = read('index.html');
  const js = read('app.js');
  const css = read('app.css');
  return {
    sections: parseRenderedSections(html),
    featured_renderer_present: parseFeaturedRenderer(js),
    motion_code_present: css.includes('prefers-reduced-motion')
      && js.includes('motionPause'),
  };
}

// Mobile proof artefact binding: exact expected head, captured
// today in Nigerian time, a real mobile viewport, reduced motion
// respected, the pause control exercised, and a named source.
function mobileProofBinding(proof, expectedHead, nowMs) {
  const p = obj(proof);
  const capturedMs = typeof p.captured_at === 'string'
    ? Date.parse(p.captured_at) : NaN;
  const binding = {
    head: nonEmpty(p.head) ? p.head : null,
    captured_at: nonEmpty(p.captured_at) ? p.captured_at : null,
    viewport_width: Number.isInteger(p.viewport_width)
      ? p.viewport_width : null,
    source_id: nonEmpty(p.source_id) ? p.source_id : null,
    bound: false,
    reason: null,
  };
  if (!p || Object.keys(p).length === 0) {
    binding.reason = 'mobile_proof_artefact_missing';
  } else if (!nonEmpty(expectedHead) || binding.head !== expectedHead) {
    binding.reason = 'mobile_proof_head_mismatch';
  } else if (!Number.isFinite(capturedMs)
    || lagosDate(capturedMs) !== lagosDate(nowMs)) {
    binding.reason = 'mobile_proof_stale';
  } else if (!binding.viewport_width
    || binding.viewport_width < 240 || binding.viewport_width > 480) {
    binding.reason = 'mobile_proof_viewport_invalid';
  } else if (p.reduced_motion_respected !== true
    || p.motion_pause_exercised !== true) {
    binding.reason = 'mobile_proof_motion_unproven';
  } else if (!binding.source_id) {
    binding.reason = 'mobile_proof_source_missing';
  } else {
    binding.bound = true;
  }
  return binding;
}

const emptySource = () => ({
  sections: [],
  adopted_rows: 0,
  adopted_categories: [],
  mobile_motion: {
    mobile_proven: false, reduced_motion_respected: false,
    head: null, captured_at: null, viewport_width: null,
  },
  unavailable_text: null,
  unavailable_missing_fields: [],
});

// Observe the frontend source artefacts. A failed check yields a
// source shape the producer rejects, never a caller-asserted pass. // rule-map: D36 effect=gate
export function observeFrontendSource(options = {}) {
  const nowMs = Number.isFinite(options.nowMs) ? options.nowMs : Date.now();
  const binding = boardBinding(options.board, options.expectedBoard, nowMs);
  const files = observeSubscriberFiles();
  const mobile = mobileProofBinding(
    options.mobileProof, options.expectedHead, nowMs);
  const checks = {
    board_bound: binding.bound,
    featured12_first: false,
    featured_renderer_present: files.featured_renderer_present,
    adopted51_rows: false,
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
  const expectedCategories = BOARD_51_DEFS.map((d) => d.category);
  checks.adopted51_rows = paid.access === 'full'
    && categories.length === expectedCategories.length
    && categories.every((c, i) => c === expectedCategories[i])
    && rows.every((r) => nonEmpty(obj(r).status));

  checks.featured12_first = files.sections[0] === 'featured12'
    && files.sections.indexOf('adopted51') > 0
    && files.featured_renderer_present;

  const unavailable = arr(paid.fixtures)
    .map((f) => obj(obj(f).explanation))
    .find((e) => arr(e.missing).length > 0 // rule-map: D36 effect=cap
      && nonEmpty(e.note)
      && e.note.includes('Not publicly available')
      && arr(e.missing).every((m) => e.note.includes(m)));
  checks.unavailable_verbatim = Boolean(unavailable);

  checks.mobile_motion = mobile.bound && files.motion_code_present;

  const source = {
    sections: checks.featured12_first ? files.sections : [],
    adopted_rows: checks.adopted51_rows ? categories.length : 0,
    adopted_categories: checks.adopted51_rows ? categories : [],
    mobile_motion: {
      mobile_proven: checks.mobile_motion,
      reduced_motion_respected: checks.mobile_motion,
      head: checks.mobile_motion ? mobile.head : null,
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
