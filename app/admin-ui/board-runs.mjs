// This module reads the summary records from the local daily board
// run folders so the admin overview and board runs screens can show
// real run history. It returns counts and status only. It never
// returns slip codes, fixture picks, credentials, or file paths.
import { existsSync, readFileSync } from 'node:fs';
import { discoverDatedRuns } from './run-date.mjs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { boundTimestamp } from '../board-product/src/index.js';

const MAX_RUNS = 14;

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, 'utf8'));
  } catch {
    return null;
  }
}

function cleanText(value, limit = 240) {
  if (typeof value !== 'string') return null;
  const text = value.replace(/[\u2014\u2013]/g, '-').trim();
  return text ? text.slice(0, limit) : null;
}

function countValue(value) {
  return Number.isInteger(value) && value >= 0 ? value : null;
}

export function defaultDailyRunsDir(env = process.env) {
  if (env.GOAT_DAILY_RUNS_DIR) return env.GOAT_DAILY_RUNS_DIR;
  if (env.GOAT_BOARD_DIR) return dirname(env.GOAT_BOARD_DIR);
  return join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'daily-runs');
}

function summariseRun(root, runId, date) {
  const folder = join(root, runId);
  const codes = readJson(join(folder, 'codes.json'));
  const verdictsDocument = readJson(join(folder, 'verdicts.json'));
  const checklist = readJson(join(folder, 'checklist.json'));
  const withheldNames = [...new Set([`withheld_${date}.json`,
    `withheld_${runId}.json`])];
  let withheld = null;
  for (const name of withheldNames) {
    withheld = readJson(join(folder, name));
    if (withheld) break;
  }
  if (!withheld && withheldNames.some((name) =>
    existsSync(join(folder, name)))) {
    withheld = { fixed: false, status: 'unreadable',
      failing_checks: [{ name: 'withheld_record_unreadable' }] };
  }
  const verdicts = Array.isArray(verdictsDocument?.verdicts)
    ? verdictsDocument.verdicts
    : [];
  const slips = Array.isArray(codes?.slips) ? codes.slips : [];
  const bookedSlips = slips.filter((slip) => Boolean(slip?.code)).length;
  const selections = verdicts.filter((verdict) => verdict?.verdict === 'SELECTION').length;
  const hasBoard = Boolean(codes || verdicts.length);
  const withheldOpen = Boolean(withheld && withheld.fixed !== true
    && String(withheld.status || '').toLowerCase() !== 'fixed');
  // A board can be withheld in the morning and delivered later the
  // same day. The run status follows the board record, while the
  // withheld incident stays visible until its own record is fixed.
  const status = hasBoard
    ? 'published'
    : withheldOpen
      ? 'withheld'
      : checklist
        ? 'checked_no_board'
        : 'no_board_record';
  const summary = checklist?.summary && typeof checklist.summary === 'object'
    ? checklist.summary
    : {};
  const incident = withheld ? {
    id: cleanText(withheld.run_id, 80) || `withheld-${runId}`,
    title: `Withheld board for ${date}`,
    date,
    status: withheldOpen ? 'open' : 'fixed',
    cause: Array.isArray(withheld.failing_checks)
      ? withheld.failing_checks.map((item) => cleanText(
        typeof item === 'string' ? item : item?.name || item?.check || item?.reason,
        160,
      )).filter(Boolean).slice(0, 8)
      : [],
    fixAgentStatus: Array.isArray(withheld.fix_attempts) && withheld.fix_attempts.length
      ? `${withheld.fix_attempts.length} fix attempt${withheld.fix_attempts.length === 1 ? '' : 's'} recorded`
      : 'No fix attempt recorded',
    // Lane 4946: incident times are timestamps, never free text,
    // so they share the one boundTimestamp helper with the feed.
    recordedAt: boundTimestamp(withheld.timestamp_utc),
    fixedAt: boundTimestamp(withheld.fixed_at_utc),
    source: 'local daily run record',
  } : null;
  return {
    run: {
      id: `daily-run-${runId}`,
      runId,
      date: cleanText(codes?.date || verdictsDocument?.date || withheld?.date, 32) || date,
      status,
      fixtures: verdicts.length || null,
      selections: verdicts.length ? selections : null,
      noBets: verdicts.length ? verdicts.length - selections : null,
      bookedSlips: codes ? bookedSlips : null,
      // Lane 4946: generated time shares boundTimestamp, codes
      // first then verdicts, so an invalid codes time falls back
      // to a lawful verdicts time and never serves raw.
      generatedAt: boundTimestamp(codes?.generated_at_utc)
        || boundTimestamp(verdictsDocument?.generated_at_utc),
      checklist: checklist ? {
        pass: countValue(summary.PASS),
        fail: countValue(summary.FAIL),
        warn: countValue(summary.WARN),
        pending: countValue(summary.PENDING),
        finalGateBlocked: checklist.final_gate?.blocked === true,
      } : null,
      source: 'local daily run record',
    },
    incident,
  };
}

export function loadBoardRunHistory({ dir = defaultDailyRunsDir(), limit = MAX_RUNS } = {}) {
  if (!dir || !existsSync(dir)) {
    return {
      status: 'not_configured',
      runs: [],
      incidents: [],
      note: 'No local daily run folder was found, so the admin screens show an honest empty board history.',
    };
  }
  let discovered;
  try {
    discovered = discoverDatedRuns(dir,
      Math.max(1, Math.min(limit, MAX_RUNS)));
  } catch {
    return {
      status: 'unreadable',
      runs: [],
      incidents: [],
      note: 'The local daily run folder could not be read, so the admin screens show an honest empty board history.',
    };
  }
  const summaries = discovered.map((run) => summariseRun(dir, run.runId, run.date));
  return {
    status: summaries.length ? 'loaded' : 'empty',
    runs: summaries.map((item) => item.run),
    incidents: summaries.map((item) => item.incident).filter(Boolean),
    note: summaries.length
      ? 'Board history comes from the local daily run records. Slip codes and fixture picks are not shown on this admin screen.'
      : 'The local daily run folder has no dated board runs yet, so the admin screens show an honest empty board history.',
  };
}
