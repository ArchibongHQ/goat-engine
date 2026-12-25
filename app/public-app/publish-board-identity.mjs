// Lane841 producer identity client. Generation completion calls
// this after the board bundle is signed and before the serving
// pointer flips. Identity is built locally from the generation
// board: hashes and leg tuples are computed producer side and the
// code is stripped before any request is made, so the code and the
// whole board never cross the wire. The app validates the identity
// against its own loaded signed board and records the day in date
// order; exact republication is idempotent, so bounded retry is
// safe. Failure is named and blocks only the trial reveal path;
// the board stays readable and paid tiers are unaffected.
// Downside named plainly: a new authenticated surface, a shared
// secret that belongs in the secure vault and reaches this client
// through the environment only, and app store availability coupled
// to generation. The secret is never printed, logged, or stored.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const hash = (kind, value) => createHash('sha256')
  .update(`free-trial-b8:${kind}:${value}`).digest('hex');

const legTuplesOf = (slip) => {
  if (!Array.isArray(slip?.legs) || !slip.legs.length) return null;
  const tuples = [];
  for (const leg of slip.legs) {
    const event = leg?.eventId ?? leg?.event_id ?? leg?.fixtureId;
    const market = leg?.market ?? leg?.market_name;
    const outcome = leg?.outcome ?? leg?.selection;
    if (!event || !market || !leg || !('specifier' in leg) || !outcome) {
      return null;
    }
    tuples.push([String(event), String(market),
      String(leg.specifier ?? ''), String(outcome)]);
  }
  tuples.sort((a, b) => JSON.stringify(a)
    .localeCompare(JSON.stringify(b)));
  return tuples;
};

// Builds the identity-only payload from a generation board object.
// Returns null when the board carries no valid date shape; the app
// remains the judge of calendar validity, order, and agreement.
export function buildBoardIdentity(board) {
  if (!board || typeof board !== 'object' || Array.isArray(board)
    || typeof board.date !== 'string') return null;
  const slip = board.freeTrialSlip
    || (Array.isArray(board.slips) ? board.slips : [])
      .find((x) => x?.category === 'three_odds') || null;
  const generationId = board.generationId || board.generation_id
    || slip?.generationId || slip?.generation_id
    || board.freeTrialClaim?.generationId || null;
  // Lane855: generation stringifies once here, so an unavailable
  // day with numeric generation builds the same string form the
  // product accepts on the coded path instead of refusing its own
  // producer as malformed.
  const base = { boardDate: board.date,
    generationId: generationId == null ? null : String(generationId),
    category: 'three_odds', codeHash: null, legIdentityHash: null,
    legIdentityHashLimit: null, legCount: null, combinedOdds: null };
  if (board.status === 'withheld') {
    return { ...base, status: 'withheld' };
  }
  if (board.status !== 'published') {
    return { ...base, status: 'unknown' };
  }
  if (!slip?.code) return { ...base, status: 'empty' };
  if (slip.category !== 'three_odds' || !generationId) {
    return { ...base, status: 'identity_unbound' };
  }
  const tuples = legTuplesOf(slip);
  const legCount = Array.isArray(slip.legs) ? slip.legs.length
    : (Number.isInteger(slip.legs) ? slip.legs : null);
  if (!legCount) return { ...base, status: 'identity_unbound' };
  const legIdentityHash = tuples
    ? hash('legs', JSON.stringify(tuples))
    : (board.freeTrialClaim?.legIdentityHash || null);
  return { ...base, status: 'coded',
    codeHash: hash('code', String(slip.code)),
    legIdentityHash,
    legIdentityHashLimit: tuples ? null
      : 'leg_hash_unproven_stripped_slip',
    legCount,
    combinedOdds: slip.combinedOdds ?? slip.combined_odds ?? null,
    ...(tuples ? { legTuples: tuples } : {}) };
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Posts one identity to the internal entry. Retry is bounded and
// idempotent-safe: network failure and server failure retry, a
// named refusal never retries because the same payload would
// refuse again. The result carries the publish outcome only.
export async function publishBoardIdentity({ identity, url, secret,
  fetchImpl = fetch, retries = 3, delayMs = 1000 } = {}) {
  if (!secret) {
    return { ok: false, reason: 'board_identity_secret_missing',
      attempts: 0 };
  }
  if (!identity || typeof identity !== 'object'
    || Array.isArray(identity)) {
    return { ok: false, reason: 'board_identity_malformed',
      attempts: 0 };
  }
  if ('code' in identity || 'shareCode' in identity
    || 'loadUrl' in identity) {
    return { ok: false, reason: 'board_identity_code_forbidden',
      attempts: 0 };
  }
  const attempts = Math.max(1, Math.min(5,
    Number.isInteger(retries) ? retries : 3));
  let last = { ok: false, reason: 'board_identity_unreachable' };
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      const res = await fetchImpl(url, { method: 'POST',
        headers: { 'content-type': 'application/json',
          'x-board-identity-secret': secret },
        body: JSON.stringify(identity) });
      const body = await res.json().catch(() => null);
      // Lane855: whitelist the publish outcome fields. Spreading
      // the whole server body let a code or extra field ride into
      // the result the command line prints; the own server never
      // sends one, and the client claim is outcome only. Attempts
      // and http status are set by this client, never the body.
      const named = (v) => (typeof v === 'string'
        && /^[a-z][a-z0-9_]*$/.test(v) ? v : null);
      last = { ok: Boolean(body?.ok),
        recorded: body?.recorded === true,
        status: named(body?.status),
        reason: named(body?.reason) || named(body?.error)
          || (body?.ok ? null : 'board_identity_refused'),
        boardDate: typeof body?.boardDate === 'string'
          && /^\d{4}-\d{2}-\d{2}$/.test(body.boardDate)
          ? body.boardDate : null,
        mismatch: body?.mismatch === true,
        httpStatus: res.status, attempts: attempt };
      if (res.status < 500) return last;
    } catch {
      last = { ok: false, reason: 'board_identity_unreachable',
        attempts: attempt };
    }
    if (attempt < attempts && delayMs > 0) {
      await sleep(delayMs * attempt);
    }
  }
  return last;
}

// Command line entry for the generation step. Reads a generation
// board JSON file, or a prebuilt identity JSON file with
// --identity, and posts identity only. The secret comes from
// GOAT_BOARD_IDENTITY_SECRET in the environment, never an argument,
// so it stays out of process listings and shell history. Exit zero
// only when the app records or exactly republishes the day; a named
// refusal exits two so generation can hold the trial path while
// the board itself still serves.
async function main(argv) {
  const arg = (name) => {
    const i = argv.indexOf(name);
    return i >= 0 ? argv[i + 1] : null;
  };
  const url = arg('--url')
    || process.env.GOAT_BOARD_IDENTITY_URL || null;
  const boardPath = arg('--board');
  const identityPath = arg('--identity');
  if (!url || (!boardPath && !identityPath)) {
    console.error('usage: publish-board-identity.mjs --url URL '
      + '(--board board.json | --identity identity.json)');
    return 2;
  }
  let identity;
  try {
    const parsed = JSON.parse(readFileSync(
      identityPath || boardPath, 'utf8'));
    identity = identityPath ? parsed : buildBoardIdentity(parsed);
  } catch {
    console.error(JSON.stringify({ ok: false,
      reason: 'board_identity_input_unreadable' }));
    return 2;
  }
  if (!identity) {
    console.error(JSON.stringify({ ok: false,
      reason: 'board_identity_malformed' }));
    return 2;
  }
  const result = await publishBoardIdentity({ identity, url,
    secret: process.env.GOAT_BOARD_IDENTITY_SECRET || '' });
  console.log(JSON.stringify(result));
  return result.ok ? 0 : 2;
}

if (process.argv[1]
  && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2));
}
