// B51: Challenge settlement from scored records.
//
// The scored record is the same daily-runs scores.json the public
// record page reads. Only headline picks carry an exact market,
// specifier, outcome and grade, so only those can settle a leg.
// A leg with no exact match stays pending. Nothing here guesses a
// result from a score, a live feed or an eventId alone.
import { existsSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { findRunsDir, runDateNames } from './public-record.mjs';

const MAX_DAYS = 370;
let cache = { key: null, value: null };

export function loadScoredRecords({ runsDir = findRunsDir() } = {}) {
  // Lane800: impossible date directories never settle a leg.
  const all = runDateNames(runsDir);
  const names = all.names.slice(-MAX_DAYS);
  const invalidDateDirectories = all.invalidDateDirectories;
  // Cache on the file signature so a public leaderboard read does
  // not re-parse a year of scores files, and a fresh scored day
  // still lands on the next read.
  const signature = names.map((date) => {
    try {
      const st = statSync(join(runsDir, date, 'scores.json'));
      return `${date}:${st.size}:${Math.round(st.mtimeMs)}`;
    } catch { return `${date}:missing`; }
  }).join('|');
  const key = `${runsDir}\n${invalidDateDirectories}\n${signature}`;
  if (cache.key === key) return cache.value;

  const records = [];
  let scoredDays = 0;
  let latestScoredDate = null;
  for (const date of names) {
    const file = join(runsDir, date, 'scores.json');
    if (!existsSync(file)) continue;
    let doc;
    try { doc = JSON.parse(readFileSync(file, 'utf8')); } catch { continue; }
    const picks = Array.isArray(doc?.picks) ? doc.picks : [];
    if (!picks.length) continue;
    scoredDays += 1;
    latestScoredDate = date;
    for (const pick of picks) {
      if (!pick?.eventId || !pick.market || !pick.outcome) continue;
      records.push({
        eventId: String(pick.eventId),
        market: pick.market,
        specifier: pick.specifier ?? '',
        outcome: pick.outcome,
        grade: pick.grade?.outcome ?? pick.grade ?? null,
        date,
      });
    }
  }
  const value = {
    records,
    source: 'daily-runs scores.json, headline picks only',
    scoredDays,
    invalidDateDirectories,
    latestScoredDate,
    recordCount: records.length,
  };
  cache = { key, value };
  return value;
}
