// This module reads the summary records from the local daily board
// run folders so the admin overview and board runs screens can show
// real run history. It returns counts and status only. It never
// returns slip codes, fixture picks, or credentials, and it never
// returns the configured run directory path. A missing or unreadable
// directory is named by state in a generic note, so overview and board
// runs viewers learn the truth without learning the host path. The
// bounded path lives only in the operations payload failure states.
import { existsSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { discoverDatedRuns, runsDirectoryState } from './run-date.mjs';
import { dirname, join } from 'node:path';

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

export function defaultDailyRunsDir(env = process.env, home = homedir()) {
  if (env.GOAT_DAILY_RUNS_DIR) return env.GOAT_DAILY_RUNS_DIR;
  if (env.GOAT_BOARD_DIR) return dirname(env.GOAT_BOARD_DIR);
  // The pipeline writes daily runs under the home workspace folder.
  // The admin default must point at that same folder, never beside
  // the checkout, or God Mode shows a silent blank history.
  return join(home, 'workspace', 'daily-runs');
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
    recordedAt: cleanText(withheld.timestamp_utc, 64),
    fixedAt: cleanText(withheld.fixed_at_utc, 64),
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
      generatedAt: cleanText(codes?.generated_at_utc || verdictsDocument?.generated_at_utc, 64),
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
  // Present means a readable directory only. Missing and unreadable
  // states are named in a generic note with no host path, so every
  // gated viewer reads the same truth and none reads the setting.
  const dirState = runsDirectoryState(dir);
  if (dirState !== 'present') {
    return {
      status: dirState === 'runs_dir_missing' ? 'not_configured' : 'unreadable',
      reason: dirState,
      runs: [],
      incidents: [],
      note: dirState === 'runs_dir_missing'
        ? 'runs_dir_missing: the configured daily run folder does not exist, so the admin screens show an honest empty board history. Check GOAT_DAILY_RUNS_DIR against the pipeline run folder.'
        : 'runs_dir_unreadable: the configured daily run folder cannot be read as a directory, so the admin screens show an honest empty board history. Check GOAT_DAILY_RUNS_DIR against the pipeline run folder.',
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
