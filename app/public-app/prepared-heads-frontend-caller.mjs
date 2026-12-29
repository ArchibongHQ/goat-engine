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
  // Statement position matters after a closer: a slash after the
  // closing parenthesis of an if, for, while, with, switch or
  // catch head, or after a block closing brace, starts a new
  // statement and can open a regex, while a slash after a value
  // parenthesis, a bracket or an object literal brace is
  // division. The stacks below track that distinction, because
  // treating every closer as a value leaked regex contents in
  // statement position as if they were live code.
  let regexAllowed = true;
  const stack = []; // template expression brace depths
  const parenStack = []; // true where a paren is a control head
  const braceStack = []; // true where a brace opens a block
  let lastWord = '';
  let lastToken = '';
  let controlParenNext = false;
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
      lastWord = ''; lastToken = ch; controlParenNext = false;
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
        lastWord = ''; lastToken = '`'; controlParenNext = false;
        continue;
      }
      // Template with expressions: mask the text part, then read
      // the expression as code until its closing brace.
      out += EMPTY_STATE_TEXT.test(content) ? "'featured12-empty'+(" : '``+(';
      stack.push(1);
      i = j + 2;
      regexAllowed = true;
      lastWord = ''; lastToken = '('; controlParenNext = false;
      continue;
    }
    if (ch === '{') {
      if (stack.length) stack[stack.length - 1] += 1;
      // Object literal only in clear value position; every other
      // brace is a block, biased that way so a block close fails
      // closed into statement position rather than leaking.
      const objectBrace = ['=', '(', ',', '[', '?', '!', '&', '|',
        '+', '-', '*', '/', '%', '<', '^', '~'].includes(lastToken)
        || /^(?:return|typeof|case|delete|void|in|of|new|yield|await)$/
          .test(lastWord);
      braceStack.push(!objectBrace);
      out += ch;
      i += 1;
      regexAllowed = true;
      lastWord = ''; lastToken = '{'; controlParenNext = false;
      continue;
    }
    if (ch === '}') {
      if (stack.length) {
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
            lastWord = ''; lastToken = '('; controlParenNext = false;
          } else {
            i = closed ? j + 1 : j;
            regexAllowed = false;
            lastWord = ''; lastToken = '`'; controlParenNext = false;
          }
          continue;
        }
      }
      const blockBrace = braceStack.pop();
      out += ch;
      i += 1;
      // A block close starts a new statement, so a regex may
      // follow; an object close is a value, so a slash divides.
      // An unmatched brace fails closed as statement position.
      regexAllowed = blockBrace !== false;
      lastWord = ''; lastToken = '}'; controlParenNext = false;
      continue;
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
        lastWord = ''; lastToken = '/'; controlParenNext = false;
        continue;
      }
    }
    out += ch;
    if (/[\w$]/.test(ch)) {
      // A word: regex may follow only after a keyword such as
      // return; read the whole word to decide. A control keyword
      // also marks the next parenthesis as a control head, unless
      // it is a property name after a dot.
      let j = i;
      while (j < src.length && /[\w$]/.test(src[j])) j += 1;
      const word = src.slice(i, j);
      out = out.slice(0, -1) + word;
      regexAllowed = /^(?:return|typeof|case|delete|void|in|of|new|yield|await|else|do)$/.test(word);
      controlParenNext = lastToken !== '.'
        && /^(?:if|for|while|with|switch|catch)$/.test(word);
      lastWord = word;
      lastToken = 'word';
      i = j;
      continue;
    }
    if (ch === '(') {
      parenStack.push(controlParenNext);
      regexAllowed = true;
    } else if (ch === ')') {
      // A control head close starts its statement, so a regex
      // may follow; a value close divides. An unmatched close
      // is a value, matching the division reading.
      regexAllowed = parenStack.pop() === true;
    } else if (ch === ']') {
      regexAllowed = false;
    } else if (!/\s/.test(ch)) {
      regexAllowed = true;
    }
    if (!/\s/.test(ch)) {
      lastWord = '';
      lastToken = ch;
      controlParenNext = false;
    }
    i += 1;
  }
  return out;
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
// source shape the producer rejects, never a caller-asserted pass.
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
    .find((e) => arr(e.missing).length > 0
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
