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

function tagAttribute(tag, name) {
  const match = new RegExp(`\\s${name}=["']([^"']*)["']`, 'i').exec(tag);
  return match ? match[1] : null;
}

// Stylesheet rules that hide the container: a rule whose last
// compound selector names the container id, its data-section or
// one of its classes, with display none or visibility hidden in
// the body. Descendant rules such as '#featured12 .card' target
// the card, not the container, and do not hide the section.
function stylesheetHides(css, tag) {
  const id = tagAttribute(tag, 'id');
  const section = tagAttribute(tag, 'data-section');
  const classes = (tagAttribute(tag, 'class') || '').split(/\s+/).filter(Boolean);
  const targets = [
    ...(id ? [`#${id}`] : []),
    ...(section ? [`[data-section="${section}"]`, `[data-section='${section}']`] : []),
    ...classes.map((name) => `.${name}`),
  ];
  if (!targets.length) return false;
  const rules = String(css || '').replace(/\/\*[\s\S]*?\*\//g, '');
  for (const rule of rules.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (!/display\s*:\s*none|visibility\s*:\s*hidden/i.test(rule[2])) continue;
    for (const selector of rule[1].split(',')) {
      const compounds = selector.trim().split(/[\s>+~]+/).filter(Boolean);
      const last = compounds[compounds.length - 1] || '';
      if (targets.some((target) => last === target
        || last.startsWith(`${target}.`) || last.startsWith(`${target}#`)
        || last.startsWith(`${target}[`) || last.startsWith(`${target}:`))) {
        return true;
      }
    }
  }
  return false;
}

function visibleContainerAt(html, idPattern, css) {
  const tagPattern = new RegExp(
    `<[^>]+(?:id=["'](?:${idPattern})["']`
    + `|data-section=["'](?:${idPattern})["'])[^>]*>`, 'i');
  const match = tagPattern.exec(html);
  if (!match) return -1;
  const tag = match[0];
  const classes = (tagAttribute(tag, 'class') || '')
    .split(/\s+/).filter(Boolean);
  if (/\shidden(?:\s|=|>)/i.test(tag)
    || /aria-hidden=["']true["']/i.test(tag)
    || /style=["'][^"']*display\s*:\s*none/i.test(tag)
    || /style=["'][^"']*visibility\s*:\s*hidden/i.test(tag)
    || classes.some((name) => HIDDEN_CLASSES.has(name.toLowerCase()))
    || stylesheetHides(css, tag)) {
    return -1;
  }
  return match.index;
}

// Rendered section order from subscriber markup. A visible
// featured container must appear before the visible adopted
// board slips container. Exported pure so the order rule is
// testable without pretending the current markup has a featured
// section it does not have.
export function parseRenderedSections(html, css = '') {
  const text = stripHtmlComments(typeof html === 'string' ? html : '');
  // Inline style blocks hide a container the same way the app
  // stylesheet does, so both are read before a section is earned.
  const inlineCss = [...text.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi)]
    .map((match) => match[1]).join('\n');
  const allCss = `${inlineCss}\n${typeof css === 'string' ? css : ''}`;
  const featuredAt = visibleContainerAt(text, 'featured12|featuredSlips', allCss);
  const adoptedAt = visibleContainerAt(text, 'boardSlips', allCss);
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

// A renderer is bound only when live code assigns rendered
// featured rows into the featured container from the board
// featured section, with a named empty state. A comment, a dead
// string or a bare featured word earns nothing.
export function featuredRendererBound(js) {
  const code = maskJsLiterals(js);
  const assigns = /(?:\$\(\s*['"](?:featured12|featuredSlips)['"]\s*\)|getElementById\(\s*['"](?:featured12|featuredSlips)['"]\s*\))[^;]{0,80}\.innerHTML\s*=[^;]*/.test(code);
  const consumes = /\b\w+\.(?:featured12|featuredSlips)\b/.test(code);
  const emptyState = /No featured|featured12-empty|featured[\s\S]{0,80}empty/i
    .test(code);
  return assigns && consumes && emptyState;
}

// The adopted renderer is bound only when live code assigns the
// board51 rows into the board slips container.
export function adoptedRendererBound(js) {
  const code = maskJsLiterals(js);
  return /(?:\$\(\s*['"]boardSlips['"]\s*\)|getElementById\(\s*['"]boardSlips['"]\s*\))[^;]{0,80}\.innerHTML\s*=[^;]*\bboard51\b/
    .test(code);
}

// Observe the subscriber files on disk. Featured proof needs the
// visible container order and a bound renderer in app.js. Motion
// code presence is recorded separately and never counts alone.

// Featured renderer call shape in app.js. A dead string naming
// featured12 earns nothing: the live code must define the cards
// function and assign its output, fed from the board featured
// section, into the featured container before the adopted board
// slips container is assigned. Exported pure for regression tests.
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
    sections: parseRenderedSections(html, css),
    featured_renderer_present: featuredRendererBound(js)
      && parseFeaturedRenderer(js),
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
