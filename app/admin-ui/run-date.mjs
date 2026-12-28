// One calendar date out of every run label, mirroring files/run_date.py,
// plus the one shared truthful state for the run directory itself.
//
// Fresh and revised boards live in folders like 2026-12-23-revised.
// The label is not the date. Every admin reader derives the calendar
// date here, so a suffixed folder cannot hide a withheld record from
// one screen while another screen reads it. A label that only looks
// like a date, such as 2026-13-40-revised, returns null so callers
// fail closed instead of naming a day that never was.
import { accessSync, constants, readdirSync, statSync } from 'node:fs';
import { basename, dirname, join, normalize } from 'node:path';

const DATE_PREFIX = /^(\d{4}-\d{2}-\d{2})(?:[-_].*)?$/;

export function calendarDate(value) {
  const match = DATE_PREFIX.exec(String(value || '').trim());
  if (!match) return null;
  const [year, month, day] = match[1].split('-').map(Number);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  if (parsed.getUTCFullYear() !== year
    || parsed.getUTCMonth() !== month - 1
    || parsed.getUTCDate() !== day) return null;
  return match[1];
}

export function runLabel(runDir) {
  return basename(normalize(String(runDir || '')));
}

export function runDate(runDir) {
  let current = normalize(String(runDir || ''));
  for (let depth = 0; depth < 6; depth += 1) {
    const found = calendarDate(basename(current));
    if (found) return found;
    const parent = dirname(current);
    if (parent === current) break;
    current = parent;
  }
  return runLabel(runDir);
}

function newestFileMtimeMs(folder) {
  let newest = 0;
  try {
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
      if (!entry.isFile()) continue;
      try {
        newest = Math.max(newest, statSync(join(folder, entry.name)).mtimeMs);
      } catch { /* one unreadable file never hides the whole run */ }
    }
  } catch { /* missing folder reads as no evidence, never green */ }
  return newest;
}

// Latest dated run first. Same-date plain, fresh, and revised folders
// order by newest evidence file inside the folder, not folder touch
// time, so touching an older plain folder cannot bury a later revised
// withheld record.
export function discoverDatedRuns(dailyRunsDir, limit = 14) {
  try {
    return readdirSync(dailyRunsDir, { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => ({ runId: entry.name, date: calendarDate(entry.name) }))
      .filter((run) => run.date)
      .map((run) => ({ ...run,
        mtimeMs: newestFileMtimeMs(join(dailyRunsDir, run.runId)) }))
      .sort((a, b) => b.date.localeCompare(a.date)
        || b.mtimeMs - a.mtimeMs
        || b.runId.localeCompare(a.runId))
      .slice(0, Math.max(1, limit));
  } catch { return []; }
}

// One truthful state for the configured daily run directory, shared by
// every admin reader. Present means a readable directory only. A file
// path or an unreadable directory is named unreadable, never present
// with zero runs, and a missing path is named missing. Callers decide
// whether the bounded path may be shown. Board history notes never
// carry it. The operations payload carries it only in failure states.
export function runsDirectoryState(dir) {
  if (!dir || typeof dir !== 'string') return 'runs_dir_missing';
  let stats;
  try {
    stats = statSync(dir);
  } catch (error) {
    return error?.code === 'ENOENT' || error?.code === 'ENOTDIR'
      ? 'runs_dir_missing' : 'runs_dir_unreadable';
  }
  if (!stats.isDirectory()) return 'runs_dir_unreadable';
  try {
    accessSync(dir, constants.R_OK | constants.X_OK);
    return 'present';
  } catch {
    return 'runs_dir_unreadable';
  }
}
