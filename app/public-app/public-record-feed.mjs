// PROD-005: assess the daily public record feed before anything is
// published from it. Stale data, counts that do not add up, and
// claims the sample cannot support are named, never smoothed over.
// Publishable means at least 30 scored days, at least 300 decisive
// picks in every confidence band shown, and closing line value
// coverage of at least 80 percent. Anything less is interim.

export const PUBLISH_MIN_SCORED_DAYS = 30;
export const PUBLISH_MIN_BAND_N = 300;
export const PUBLISH_MIN_CLV_COVERAGE_PCT = 80;
export const FRESH_MAX_AGE_DAYS = 2;

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);

// Lane789: shape plus Date.parse is not a calendar check, because
// Date.parse rolls overflow days forward instead of refusing, so a
// latest scored date of 2026-02-30 read as 2 March and dressed as
// fresh beside the publish gates. Round-trip both dates: the parsed
// instant formatted back to an ISO date must equal the input string
// exactly, else the date is unreadable and nothing is publishable.
function parseDay(v) {
  if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return null;
  const ms = Date.parse(`${v}T00:00:00Z`);
  return Number.isFinite(ms)
    && new Date(ms).toISOString().slice(0, 10) === v ? ms : null;
}

function ageInDays(latest, today) {
  const a = parseDay(latest);
  const b = parseDay(today);
  if (a === null || b === null) return null;
  return Math.round((b - a) / 86400000);
}

export function assessPublicRecordFeed(record, { today } = {}) {
  if (!record || typeof record !== 'object') {
    return {
      freshness: 'unavailable', ageDays: null, publishable: false,
      errors: ['public record feed is missing'],
      publishBlockers: ['public record feed is missing'],
      label: 'Not publicly available',
    };
  }
  const errors = [];
  const blockers = [];
  const ageDays = record.latestScoredDate && today
    ? ageInDays(record.latestScoredDate, today) : null;
  let freshness = 'unavailable';
  if (ageDays === null) {
    // Name the date that is actually at fault, without echoing it.
    errors.push(parseDay(record.latestScoredDate) !== null
      ? 'today date is missing or unreadable'
      : 'latest scored date is missing or unreadable');
  } else if (ageDays < 0) {
    errors.push('latest scored date is in the future');
    freshness = 'stale';
  } else {
    freshness = ageDays <= FRESH_MAX_AGE_DAYS ? 'fresh' : 'stale';
  }
  if (freshness === 'stale') {
    blockers.push(`feed is stale: latest scored day is ${ageDays} days old`);
  }

  const wins = num(record.wins), losses = num(record.losses);
  const decisive = num(record.decisivePicks);
  if (wins === null || losses === null || decisive === null) {
    errors.push('wins, losses, or decisive pick count is missing');
  } else if (wins + losses !== decisive) {
    errors.push(
      `wins plus losses (${wins} + ${losses}) does not equal `
      + `decisive picks (${decisive})`);
  }
  const hitRate = num(record.hitRatePct);
  if (hitRate !== null && decisive > 0 && wins !== null) {
    const expected = (100 * wins) / decisive;
    if (Math.abs(hitRate - expected) > 0.6) {
      errors.push(
        `hit rate ${hitRate} percent does not match wins over `
        + `decisive picks (${expected.toFixed(1)} percent)`);
    }
  }
  const bands = Array.isArray(record.bands) ? record.bands : [];
  if (!bands.length) blockers.push('no confidence bands are shown');
  for (const band of bands) {
    const n = num(band?.n), bw = num(band?.wins), bl = num(band?.losses);
    if (n === null || bw === null || bl === null || bw + bl !== n) {
      errors.push(`band ${band?.band ?? 'unknown'} counts do not add up`);
    } else if (n < PUBLISH_MIN_BAND_N) {
      blockers.push(
        `band ${band.band} has ${n} decisive picks, below the `
        + `${PUBLISH_MIN_BAND_N} needed to publish a calibration claim`);
    }
  }
  const scoredDays = num(record.scoredDays) ?? 0;
  if (scoredDays < PUBLISH_MIN_SCORED_DAYS) {
    blockers.push(
      `${scoredDays} scored days so far, below the `
      + `${PUBLISH_MIN_SCORED_DAYS} scored days needed before any `
      + 'proven claim');
  }
  const clv = num(record.clvCoveragePct);
  if (clv === null || clv < PUBLISH_MIN_CLV_COVERAGE_PCT) {
    blockers.push(
      'closing line value coverage is '
      + (clv === null ? 'not recorded' : `${clv} percent`)
      + `, below the ${PUBLISH_MIN_CLV_COVERAGE_PCT} percent needed `
      + 'to publish');
  }
  const publishable = errors.length === 0 && blockers.length === 0
    && freshness === 'fresh';
  return {
    freshness, ageDays, publishable, errors,
    publishBlockers: blockers,
    label: publishable
      ? 'Proven record: sample and closing coverage meet the bar'
      : 'Interim record: no proven edge claimed yet',
  };
}
