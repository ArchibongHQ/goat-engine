// Code Hub slice (pure JS ESM, in-memory, deterministic, no network).
//
// Rules encoded:
// - Bookmaker is compulsory on every submission. Empty, whitespace-only,
//   missing, or non-string bookmakers are rejected.
// - Category must be one of CATEGORIES. Code must be 4 to 32 characters,
//   start alphanumeric, and contain only letters, digits, hyphens, or
//   underscores (no spaces). Codes are stored trimmed and uppercased.
// - Listing is recency ranked: newest first, ties broken by later
//   submission first.
// - Today only: an entry lives only on the Africa/Lagos calendar date it
//   was submitted. Entries from a previous Lagos day are removed on the
//   next access (submit, list, get, report, moderate, or action), and
//   pruneExpired() can be called explicitly.
// - Moderation and report states: visible -> reported -> visible
//   (approve), hidden (hide, restorable), or removed (terminal).
// - Copy, convert, and book are deterministic local stubs. They never
//   touch the network, never fabricate a converted or booking code, and
//   never claim a bet was placed.

export const CATEGORIES = Object.freeze([
  'single',
  '2-odds',
  '3-odds',
  '5-odds',
  '10-odds',
  '20-odds',
  '50-odds',
  '100-plus-odds',
  'accumulator',
]);

export const STATUSES = Object.freeze(['visible', 'reported', 'hidden', 'removed']);

export const MODERATION_ACTIONS = Object.freeze(['approve', 'hide', 'remove', 'restore']);

const CODE_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{3,31}$/;
const BOOKMAKER_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 .'-]{0,63}$/;
const REPORT_REASONS = Object.freeze(['spam', 'wrong-code', 'expired', 'offensive', 'other']);

export class CodeHubError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'CodeHubError';
    this.code = code;
  }
}

function fail(code, message) {
  throw new CodeHubError(code, message);
}

const lagosFormatter = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

// Africa/Lagos calendar date key, e.g. "2026-12-15".
export function lagosDateKey(date) {
  const d = date instanceof Date ? date : new Date(date);
  if (Number.isNaN(d.getTime())) fail('DATE_INVALID', 'date is invalid');
  return lagosFormatter.format(d);
}

export function validateBookmaker(bookmaker) {
  if (typeof bookmaker !== 'string' || bookmaker.trim() === '') {
    fail('BOOKMAKER_REQUIRED', 'bookmaker is compulsory and must not be empty');
  }
  const normalized = bookmaker.trim().replace(/\s+/g, ' ');
  if (!BOOKMAKER_PATTERN.test(normalized)) {
    fail('BOOKMAKER_INVALID', 'bookmaker must be 1 to 64 characters: letters, digits, spaces, dots, apostrophes, or hyphens');
  }
  return normalized;
}

export function validateCategory(category) {
  if (typeof category !== 'string' || !CATEGORIES.includes(category.trim().toLowerCase())) {
    fail('CATEGORY_INVALID', `category must be one of: ${CATEGORIES.join(', ')}`);
  }
  return category.trim().toLowerCase();
}

export function validateCode(code) {
  if (typeof code !== 'string' || code.trim() === '') {
    fail('CODE_REQUIRED', 'code is compulsory and must not be empty');
  }
  const normalized = code.trim().toUpperCase();
  if (!CODE_PATTERN.test(normalized)) {
    fail('CODE_INVALID', 'code must be 4 to 32 characters, start alphanumeric, and contain only letters, digits, hyphens, or underscores');
  }
  return normalized;
}

function requireActor(value, field) {
  if (typeof value !== 'string' || value.trim() === '') {
    fail('ACTOR_REQUIRED', `${field} is compulsory and must not be empty`);
  }
  return value.trim();
}

function optionalText(value, field, maxLength) {
  if (value === undefined || value === null) return null;
  if (typeof value !== 'string') fail('TEXT_INVALID', `${field} must be a string`);
  const trimmed = value.trim();
  if (trimmed.length > maxLength) fail('TEXT_INVALID', `${field} must be at most ${maxLength} characters`);
  return trimmed === '' ? null : trimmed;
}

function copyEntry(entry) {
  return {
    ...entry,
    reports: (entry.reports || []).map((report) => ({ ...report })),
    moderationHistory: (entry.moderationHistory || []).map((h) => ({ ...h })),
  };
}

export function createCodeHub({ now = () => Date.now(), initial = [], onChange = null } = {}) {
  if (typeof now !== 'function') fail('CLOCK_INVALID', 'now must be a function');
  const entries = new Map();
  let sequence = 0;
  // Durable store seam: the caller restores today's entries from its
  // store and receives the full list back after every change, so a
  // restart or a moderation decision in another process survives.
  // Malformed restored rows are dropped, never trusted blindly.
  for (const raw of Array.isArray(initial) ? initial : []) {
    if (!raw || typeof raw !== 'object' || typeof raw.id !== 'string'
      || typeof raw.code !== 'string' || typeof raw.bookmaker !== 'string'
      || !STATUSES.includes(raw.status) || typeof raw.lagosDate !== 'string') continue;
    const entry = { reports: [], moderationHistory: [], reportCount: 0,
      activeReportCount: 0, moderation: 'unreviewed', ...structuredClone(raw) };
    entries.set(entry.id, entry);
    if (Number.isInteger(entry.sequence)) sequence = Math.max(sequence, entry.sequence);
  }
  const persist = () => { if (onChange) onChange([...entries.values()].map(copyEntry)); };

  function nowMs() {
    const value = now();
    const ms = value instanceof Date ? value.getTime() : Number(value);
    if (!Number.isFinite(ms)) fail('CLOCK_INVALID', 'now() must return a valid time');
    return ms;
  }

  // Today-only expiry: drop anything not submitted on today's Lagos date.
  function pruneExpired() {
    const today = lagosDateKey(nowMs());
    const removedIds = [];
    for (const entry of entries.values()) {
      if (entry.lagosDate !== today) {
        entries.delete(entry.id);
        removedIds.push(entry.id);
      }
    }
    if (removedIds.length) persist();
    return { removedCount: removedIds.length, removedIds, lagosDate: today };
  }

  function findLive(id) {
    pruneExpired();
    const entry = entries.get(id);
    if (!entry) fail('NOT_FOUND', `no live code hub entry with id ${String(id)}`);
    return entry;
  }

  function findActionable(id) {
    const entry = findLive(id);
    if (entry.status === 'hidden' || entry.status === 'removed') {
      fail('NOT_ACTIONABLE', `entry ${entry.id} is ${entry.status} and cannot be used`);
    }
    return entry;
  }

  function submit(input = {}) {
    if (input === null || typeof input !== 'object' || Array.isArray(input)) {
      fail('SUBMISSION_INVALID', 'submission must be an object');
    }
    const bookmaker = validateBookmaker(input.bookmaker);
    const category = validateCategory(input.category);
    const code = validateCode(input.code);
    const submitterId = requireActor(input.submitterId, 'submitterId');
    const title = optionalText(input.title, 'title', 120);
    const note = optionalText(input.note, 'note', 500);
    const legs = Number.isInteger(input.legs) && input.legs>0 ? input.legs : null;
    const totalOdds = Number.isFinite(input.totalOdds) && input.totalOdds>1 ? input.totalOdds : null;

    const submittedMs = nowMs();
    let createdMs = submittedMs;
    if (input.createdAt !== undefined) {
      createdMs = input.createdAt instanceof Date ? input.createdAt.getTime() : Number(new Date(input.createdAt).getTime());
      if (!Number.isFinite(createdMs)) fail('DATE_INVALID', 'createdAt is invalid');
      if (createdMs > submittedMs) fail('DATE_INVALID', 'createdAt must not be in the future');
    }

    pruneExpired();
    if (lagosDateKey(createdMs) !== lagosDateKey(submittedMs)) {
      fail('EXPIRED', 'only codes submitted today (Africa/Lagos) can be listed');
    }

    for (const entry of entries.values()) {
      if (
        entry.status !== 'removed' &&
        entry.bookmaker.toLowerCase() === bookmaker.toLowerCase() &&
        entry.category === category &&
        entry.code === code
      ) {
        fail('DUPLICATE_CODE', 'this code is already listed for this bookmaker and category today');
      }
    }

    sequence += 1;
    const entry = {
      id: `code-${String(sequence).padStart(6, '0')}`,
      bookmaker,
      category,
      code,
      submitterId, legs, totalOdds,
      title,
      note,
      status: 'visible',
      moderation: 'unreviewed',
      reportCount: 0,
      activeReportCount: 0,
      reports: [],
      moderationHistory: [],
      createdAt: new Date(createdMs).toISOString(),
      createdAtMs: createdMs,
      lagosDate: lagosDateKey(createdMs),
      sequence,
    };
    entries.set(entry.id, entry);
    persist();
    return copyEntry(entry);
  }

  function list({ category, bookmaker, status, moderator = false, search, sort = 'newest' } = {}) {
    pruneExpired();
    const wantedCategory = category === undefined ? null : validateCategory(category);
    const wantedBookmaker = bookmaker === undefined ? null : validateBookmaker(bookmaker).toLowerCase();
    if (status !== undefined && !STATUSES.includes(status)) {
      fail('STATUS_INVALID', `status must be one of: ${STATUSES.join(', ')}`);
    }
    return [...entries.values()]
      .filter((entry) => {
        if (status !== undefined) return entry.status === status;
        // Public listing: visible and reported (flagged) only.
        // Moderator listing also sees hidden, never removed.
        return moderator
          ? entry.status !== 'removed'
          : entry.status === 'visible' || entry.status === 'reported';
      })
      .filter((entry) => wantedCategory === null || entry.category === wantedCategory)
      .filter((entry) => wantedBookmaker === null || entry.bookmaker.toLowerCase() === wantedBookmaker)
      .filter((entry) => !search || [entry.bookmaker,entry.code,entry.category,entry.title??''].join(' ').toLowerCase().includes(String(search).toLowerCase()))
      .sort((a,b)=> sort==='highest-odds' ? (b.totalOdds??0)-(a.totalOdds??0) || b.sequence-a.sequence : sort==='most-legs' ? (b.legs??0)-(a.legs??0) || b.sequence-a.sequence : b.createdAtMs-a.createdAtMs || b.sequence-a.sequence)
      .map(copyEntry);
  }

  function get(id) {
    return copyEntry(findLive(id));
  }

  function report(id, { reporterId, reason = 'other' } = {}) {
    const entry = findLive(id);
    const reporter = requireActor(reporterId, 'reporterId');
    if (!REPORT_REASONS.includes(reason)) {
      fail('REPORT_REASON_INVALID', `reason must be one of: ${REPORT_REASONS.join(', ')}`);
    }
    if (entry.status === 'hidden' || entry.status === 'removed') {
      fail('INVALID_TRANSITION', `a ${entry.status} entry cannot be reported`);
    }
    if (entry.reports.some((r) => r.reporterId === reporter && r.active)) {
      return { entry: copyEntry(entry), alreadyReported: true };
    }
    entry.reports.push({
      reporterId: reporter,
      reason,
      active: true,
      reportedAt: new Date(nowMs()).toISOString(),
    });
    entry.reportCount += 1;
    entry.activeReportCount += 1;
    entry.status = 'reported';
    entry.moderation = 'unreviewed';
    persist();
    return { entry: copyEntry(entry), alreadyReported: false };
  }

  function moderate(id, { action, moderatorId } = {}) {
    const entry = findLive(id);
    requireActor(moderatorId, 'moderatorId');
    if (!MODERATION_ACTIONS.includes(action)) {
      fail('MODERATION_ACTION_INVALID', `action must be one of: ${MODERATION_ACTIONS.join(', ')}`);
    }
    const from = entry.status;
    const allowed = {
      approve: ['visible', 'reported'],
      hide: ['visible', 'reported'],
      remove: ['visible', 'reported', 'hidden'],
      restore: ['hidden'],
    }[action];
    if (!allowed.includes(from)) {
      fail('INVALID_TRANSITION', `cannot ${action} an entry that is ${from}`);
    }
    if (action === 'approve' || action === 'restore') {
      entry.status = 'visible';
      entry.moderation = 'approved';
      for (const r of entry.reports) r.active = false;
      entry.activeReportCount = 0;
    } else if (action === 'hide') {
      entry.status = 'hidden';
      entry.moderation = 'rejected';
    } else {
      entry.status = 'removed';
      entry.moderation = 'rejected';
      for (const r of entry.reports) r.active = false;
      entry.activeReportCount = 0;
    }
    entry.moderatedBy = moderatorId.trim();
    entry.moderatedAt = new Date(nowMs()).toISOString();
    entry.moderationHistory = [...(entry.moderationHistory || []),
      { action, by: entry.moderatedBy, at: entry.moderatedAt }];
    persist();
    return copyEntry(entry);
  }

  // Deterministic action stubs. No network, no fabricated codes.
  function copyCode(id) {
    const entry = findActionable(id);
    return {
      action: 'copy',
      status: 'stubbed',
      network: false,
      entryId: entry.id,
      bookmaker: entry.bookmaker,
      category: entry.category,
      code: entry.code,
      clipboardText: entry.code,
      reported: entry.status === 'reported',
    };
  }

  function convertCode(id, { targetBookmaker } = {}) {
    const entry = findActionable(id);
    const target = validateBookmaker(targetBookmaker);
    if (target.toLowerCase() === entry.bookmaker.toLowerCase()) {
      return {
        action: 'convert',
        status: 'not-needed',
        network: false,
        entryId: entry.id,
        sourceBookmaker: entry.bookmaker,
        targetBookmaker: target,
        sourceCode: entry.code,
        convertedCode: entry.code,
        reported: entry.status === 'reported',
      };
    }
    return {
      action: 'convert',
      status: 'stubbed',
      network: false,
      entryId: entry.id,
      sourceBookmaker: entry.bookmaker,
      targetBookmaker: target,
      sourceCode: entry.code,
      convertedCode: null,
      reported: entry.status === 'reported',
      message: 'conversion is a local stub in this slice; no converted code was created',
    };
  }

  function bookCode(id, { bookmaker } = {}) {
    const entry = findActionable(id);
    const target = bookmaker === undefined ? entry.bookmaker : validateBookmaker(bookmaker);
    if (target.toLowerCase() !== entry.bookmaker.toLowerCase()) {
      fail('BOOKMAKER_MISMATCH', 'convert the code to the target bookmaker before booking');
    }
    return {
      action: 'book',
      status: 'stubbed',
      network: false,
      placed: false,
      entryId: entry.id,
      bookmaker: entry.bookmaker,
      category: entry.category,
      code: entry.code,
      bookingCode: null,
      reported: entry.status === 'reported',
      message: 'booking is a local stub in this slice; no bet was placed',
    };
  }

  return {
    submit,
    list,
    get,
    report,
    moderate,
    copyCode,
    convertCode,
    bookCode,
    pruneExpired,
    get size() {
      pruneExpired();
      return entries.size;
    },
  };
}
