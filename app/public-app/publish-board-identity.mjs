// Lane841 producer identity client. Generation completion calls
// this after the board bundle is signed and before the serving
// pointer flips. Identity is built locally from the generation
// board: hashes and leg tuples are computed producer side and the
// code is stripped before any request is made, so the code and the
// whole board never cross the wire. The app validates the identity
// against its own loaded signed board and records the day in date
// order; exact republication is idempotent, so bounded retry is
// safe. Failure is named as generationRecordFailed: the producer record
// did not land and must alarm, while claim self-record still records
// the coded day and reveals once;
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

// Lane870: closed vocabularies for the result the command line
// prints. Status and reason survive only when they are values the
// publish path itself emits: the five identity statuses plus
// malformed and identity_mismatch from publishObservation, and the
// named refusal and publish reasons from the route and product.
// Any other string, including a lowercase code-shaped token a body
// the client does not control asserts, reads as no status and the
// client named refusal. The own server never sends such a body;
// the client claim is outcome only, judged against that body.
const RESULT_STATUSES = new Set(['coded', 'withheld', 'empty',
  'unknown', 'identity_unbound', 'malformed', 'identity_mismatch']);
const RESULT_REASONS = new Set(['board_identity_malformed',
  'board_identity_code_forbidden', 'board_identity_mismatch',
  'board_identity_unbound', 'board_identity_auth_required',
  'board_malformed', 'board_unavailable', 'board_withheld',
  'board_publication_future_date', 'board_publication_out_of_order',
  'board_record_failed', 'b8_store_corrupt', 'three_odds_empty',
  'invalid_json']);
const closedStatus = (v) => (RESULT_STATUSES.has(v) ? v : null);
const closedReason = (v) => (RESULT_REASONS.has(v) ? v : null);
// Lane914: the five lawful identity statuses, each paired with
// the one reason the own server prints beside ok true for it,
// coded null included. Malformed and identity_mismatch are
// refusal outcomes, never lawful identity statuses.
const PAIRED_REASONS = { coded: null, withheld: 'board_withheld',
  empty: 'three_odds_empty', unknown: 'board_unavailable',
  identity_unbound: 'board_identity_unbound' };
// Real calendar date, shape plus round-trip, the same check the
// product validDate uses: an impossible date such as 9999-99-99
// or 2026-02-30 reads null instead of surviving as a board date.
const calendarDate = (v) => {
  if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) {
    return null;
  }
  const ms = Date.parse(`${v}T00:00:00Z`);
  return !Number.isNaN(ms)
    && new Date(ms).toISOString().slice(0, 10) === v ? v : null;
};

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
  // Lane870: non-scalar generation refuses locally. Object, array,
  // and boolean generation must never stringify into an identity,
  // because the product stated-generation compare stringifies an
  // identically malformed served board the same way and the pair
  // would record under that string. String and finite number are
  // the only generation shapes this builder will carry.
  if (generationId != null && typeof generationId !== 'string'
    && !(typeof generationId === 'number'
      && Number.isFinite(generationId))) return null;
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
  // Lane870: a prebuilt identity the builder never saw gets the
  // same generation rule. Present and non-null must be a string;
  // an object or array generation refuses here by name with zero
  // attempts instead of crossing the wire to be stringified and
  // matched against an identically malformed served board.
  if (identity.generationId != null
    && typeof identity.generationId !== 'string') {
    return { ok: false, reason: 'board_identity_malformed',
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
      // Lane870: ok is bound, never trusted from the body alone.
      // True only at http 200 with body ok strictly true and a
      // boolean recorded: recorded true is a fresh record, recorded
      // false is exact republication, and every other combination,
      // a refusal status asserting ok, a string ok, a non-boolean
      // recorded, is not ok, so the command line exit and the
      // generation step cannot believe a refused day recorded.
      // Status, reason, and boardDate carry closed values only.
      // Lane892: ok also binds to the outcome it prints. Status
      // must equal the identity status sent, boardDate must equal
      // the identity boardDate sent, and mismatch must not be true:
      // a 200 body printing identity_mismatch, a malformed status,
      // another day, or no day is a refused day by its own printed
      // fields, however coherent its ok and recorded pair reads.
      // Every own-server ok shape satisfies this, because the route
      // answers 200 only when published.ok and publishObservation
      // ok true only on record or exact republication with the
      // observation status and board date and mismatch false.
      // Lane914: reason and identity lawfulness bind too. The
      // identity status must be one of the five lawful statuses,
      // the identity boardDate a real calendar date, mismatch
      // strictly false, and reason the one paired reason for that
      // status with no error fallback beside it: a body printing
      // mismatch, corrupt store, or record failed beside ok true,
      // a malformed identity echoed back, an impossible day
      // echoed back, or no mismatch field at all is a refused day
      // by its own printed fields. Every own-server ok shape
      // satisfies this. Recorded prints true only on a bound ok
      // record outcome, never beside a refused ok.
      const ok = res.status === 200 && body?.ok === true
        && typeof body?.recorded === 'boolean'
        && body?.mismatch === false
        && Object.hasOwn(PAIRED_REASONS, identity.status)
        && calendarDate(identity.boardDate) === identity.boardDate
        && body?.status === identity.status
        && body?.boardDate === identity.boardDate
        && body?.reason === PAIRED_REASONS[identity.status]
        && body?.error == null;
      last = { ok,
        recorded: ok && body?.recorded === true,
        status: closedStatus(body?.status),
        reason: closedReason(body?.reason)
          || closedReason(body?.error)
          || (ok ? null : 'board_identity_refused'),
        boardDate: calendarDate(body?.boardDate),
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

// Lane1129 generation completion call site. The generation runner
// hands over every finished board, viewed or unviewed, plus its own
// bundle signing step and serving pointer step. Order is fixed
// here so no caller can reorder it: sign first, publish identity
// second, move the serving pointer third. Boards publish in date
// order, once per exact date and generation identity, so an
// unviewed coded day still records and exact republication stays
// idempotent at the app. Identity is built locally, so the code
// is stripped before any request and only identity crosses the
// wire. A record failure still moves the pointer, because the
// board itself serves and generationRecordFailed alarms the
// fault while claim self-record still reveals once; later dates stop,
// so a retry publishes the failed
// day before any later day can poison the recorded order. A
// signing failure publishes nothing and moves no pointer.
export async function completeGeneration({ boards, signBundle,
  moveServingPointer, publishIdentity = null, url = null,
  secret = '', fetchImpl = fetch } = {}) {
  const malformed = { ok: false,
    reason: 'generation_completion_malformed',
    generationRecordFailed: true, results: [] };
  if (!Array.isArray(boards) || typeof signBundle !== 'function'
    || typeof moveServingPointer !== 'function'
    || (publishIdentity !== null
      && typeof publishIdentity !== 'function')) return malformed;
  const entries = [];
  const seen = new Set();
  for (const board of boards) {
    const identity = buildBoardIdentity(board);
    if (!identity || calendarDate(identity.boardDate)
      !== identity.boardDate) return malformed;
    const key = JSON.stringify(identity);
    if (seen.has(key)) continue;
    seen.add(key);
    entries.push({ board, identity });
  }
  // Stable sort by date only: same-date generations keep the
  // order generation produced them, so a replacement never
  // publishes ahead of the generation it replaced.
  entries.sort((a, b) => a.identity.boardDate
    .localeCompare(b.identity.boardDate));
  const results = [];
  for (const { board, identity } of entries) {
    const row = { boardDate: identity.boardDate,
      generationId: identity.generationId, status: identity.status,
      recorded: false, reason: null, pointerMoved: false };
    let signed;
    try {
      signed = await signBundle(board);
      if (!signed) throw new Error('unsigned');
    } catch {
      row.reason = 'board_bundle_signing_failed';
      results.push(row);
      return { ok: false, reason: row.reason,
        generationRecordFailed: true, results };
    }
    let published;
    try {
      published = publishIdentity
        ? await publishIdentity(identity)
        : await publishBoardIdentity({ identity, url, secret,
          fetchImpl });
    } catch {
      published = { ok: false, reason: 'board_record_failed' };
    }
    row.recorded = published?.ok === true
      && published?.recorded === true;
    row.reason = published?.ok === true ? null
      : (closedReason(published?.reason)
        || 'board_record_failed');
    try {
      await moveServingPointer(board, signed);
      row.pointerMoved = true;
    } catch {
      row.reason = row.reason || 'board_pointer_move_failed';
      results.push(row);
      return { ok: false, reason: row.reason,
        generationRecordFailed: published?.ok !== true,
        results };
    }
    results.push(row);
    if (published?.ok !== true) {
      return { ok: false, reason: row.reason,
        generationRecordFailed: true, results };
    }
  }
  return { ok: true, reason: null,
    generationRecordFailed: false, results };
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
