// Production caller for the closeout artefact producers.
// Purpose: run the producers at closeout time against the real
// board run folder, so the owner route loaders read artefacts
// written from observed records in that same folder instead of
// files nobody produces. The chats bundle derives from the loaded
// board the caller supplies. The mobile capture and the booking
// reload records are read only from their named input files in
// the run folder, never from a request body. Every missing,
// unreadable or unbound input fails closed: the producer refuses
// by name, any stale artefact of that name is cleared by the
// write step, the artefact is named missing, and ready and spend
// stay false. Nothing here books, mints codes, sends, deploys or
// reads credentials.
import { existsSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import {
  CLOSEOUT_ARTEFACT_FILES, closeoutArtefactLoaders,
} from './closeout-artefact-loaders.mjs';
import {
  produceBookingReceipts, produceChatsBundle,
  produceMobileProofArtefact, writeCloseoutArtefacts,
} from './closeout-artefact-producers.mjs';

// Observed-record input files in the board run folder. A device
// capture lane writes the mobile capture record and the booking
// lane writes its exact reload records under these names; until
// a lane writes one, that artefact stays missing by name.
export const CLOSEOUT_ARTEFACT_INPUT_FILES = Object.freeze({
  mobileCapture: 'mobile-capture.json',
  bookingReloadRecords: 'booking-reload-records.json',
});

const KEYS = Object.keys(CLOSEOUT_ARTEFACT_FILES);
const isObject = (v) => Boolean(v) && typeof v === 'object'
  && !Array.isArray(v);
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap

// Real artefact paths for one run folder. Input: the folder, or
// null when no board run folder exists. Output: one absolute
// path per artefact, or null per artefact when there is no
// folder, so a caller can name exactly where each artefact
// would live without inventing a folder.
export function closeoutArtefactPaths(dir) {
  const paths = {};
  for (const key of KEYS) {
    paths[key] = nonEmpty(dir) ? join(dir, CLOSEOUT_ARTEFACT_FILES[key]) : null;
  }
  return paths;
}

// Read one observed-record input file. Output: the parsed JSON,
// or null when absent, unreadable or not JSON. Never repaired.
function readInput(dir, file) {
  try {
    return JSON.parse(readFileSync(join(dir, file), 'utf8'));
  } catch {
    return null;
  }
}

// Produce every closeout artefact into the board run folder.
// Inputs: the run folder, the loaded board from that folder, the
// expected mobile head from the operator binding, and the clock.
// Optional injected capture and reload records exist for tests;
// production passes neither and reads the named input files.
// Output: written real paths, refused reasons by artefact name,
// the missing artefact names, and ready and spend both false
// from production alone. Readiness is judged only by the
// combined closeout over the loaders. A folder that does not
// exist, a producer refusal or a write failure names every
// affected artefact missing instead of throwing.
export function produceCloseoutArtefactsFromRunFolder({
  dir = null, board = null, expectedMobileHead = null,
  nowMs = Date.now(), mobileCapture = undefined,
  bookingReloadRecords = undefined,
} = {}) {
  const paths = closeoutArtefactPaths(dir);
  const failAll = (reason) => ({
    ok: false,
    dir: nonEmpty(dir) ? dir : null,
    paths,
    written: {},
    refused: Object.fromEntries(KEYS.map((key) => [key, reason])),
    missing: [...KEYS],
    ready: false,
    spend_allowed: false,
  });
  let folder = false;
  try {
    folder = nonEmpty(dir) && existsSync(dir) && statSync(dir).isDirectory();
  } catch {
    folder = false;
  }
  if (!folder) return failAll('board_run_folder_missing');

  const capture = mobileCapture === undefined
    ? readInput(dir, CLOSEOUT_ARTEFACT_INPUT_FILES.mobileCapture)
    : mobileCapture;
  const reloadDoc = bookingReloadRecords === undefined
    ? readInput(dir, CLOSEOUT_ARTEFACT_INPUT_FILES.bookingReloadRecords)
    : bookingReloadRecords;
  const reloadRecords = Array.isArray(reloadDoc)
    ? reloadDoc
    : isObject(reloadDoc) && Array.isArray(reloadDoc.records)
      ? reloadDoc.records
      : null;

  let outcome;
  try {
    outcome = writeCloseoutArtefacts(dir, {
      chatsBundle: produceChatsBundle(board),
      mobileProof: produceMobileProofArtefact(isObject(capture) ? capture : null, {
        expectedHead: expectedMobileHead, nowMs,
      }),
      bookingReceipts: produceBookingReceipts(board, reloadRecords),
    });
  } catch {
    return failAll('closeout_artefact_write_failed');
  }

  // Read back through the registered loaders, the exact path the
  // owner route judges. A written artefact the loader cannot
  // read is missing by name, never counted as produced.
  const loaders = closeoutArtefactLoaders(() => dir);
  const loaded = {
    chatsBundle: loaders.loadChatsBundle(),
    mobileProof: loaders.loadMobileProof(),
    bookingReceipts: loaders.loadBookingReceipts(),
  };
  const written = {};
  const refused = { ...outcome.refused };
  for (const key of KEYS) {
    if (outcome.written[key] && loaded[key]) {
      written[key] = outcome.written[key];
    } else if (outcome.written[key]) {
      refused[key] = 'closeout_artefact_readback_missing';
    }
  }
  const missing = KEYS.filter((key) => !written[key]); // rule-map: D36 effect=filter
  return {
    ok: missing.length === 0,
    dir,
    paths,
    written,
    refused,
    missing,
    ready: false,
    spend_allowed: false,
  };
}
