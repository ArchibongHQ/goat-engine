// Closeout artefact producers for the owner closeout route.
// Purpose: write the three artefacts the registered loaders read
// (chats-bundle.json, mobile-motion-proof.json and
// booking-receipts.json) into the board run folder, deriving each
// one only from observed artefacts: the loaded board, a device
// capture record, and booking reload records cross-checked against
// the board codes. A producer that cannot bind its artefact refuses
// by name and writes nothing, so the route keeps naming that
// artefact missing with ready false and spend false. Nothing here
// books, mints, sends, deploys or runs a browser; who calls these
// producers at board time is serial slot wiring.
import { renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { CLOSEOUT_ARTEFACT_FILES } from './closeout-artefact-loaders.mjs';
import {
  produceMobileMotionProof,
} from '../public-app/mobile-motion-proof-producer.mjs';

// Producer identities stamped on the artefacts, so the operator
// binding recorded for the closeout can name these producers as
// the source instead of echoing an artefact field.
export const CHATS_BUNDLE_SOURCE_ID = 'closeout-chats-bundle-producer';
export const BOOKING_RECEIPTS_SOURCE_ID = 'closeout-booking-receipts-producer';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0;
const finite = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const refuse = (reason) => ({ ok: false, reason, artefact: null });

// Board identity every producer binds to. Inputs: the loaded board
// from board-feed. Output: date and generation, or null when the
// board is unpublished or carries no generation, because an
// unbound artefact must never be written.
function boardIdentity(board) {
  const b = obj(board);
  if (!b || b.status !== 'published') return null;
  const date = nonEmpty(b.date) ? b.date : null;
  const generation = b.generation_id ?? b.generationId;
  if (!date || !nonEmpty(generation)) return null;
  return { date, generation_id: generation };
}

// Derive the chats bundle from the loaded board. Picks are the
// board selection fixtures only, with the fixture name, odds and,
// when the board carries them, probability and lower-bound value.
// A fixture without a finite odds number above 1 cannot ground a
// chat number, so it is left out; a board with no usable pick
// refuses instead of writing an empty bundle.
export function produceChatsBundle(board) {
  const identity = boardIdentity(board);
  if (!identity) return refuse('chats_bundle_board_unbound');
  const picks = [];
  for (const fixture of arr(board.fixtures)) {
    const f = obj(fixture);
    if (!f || f.decision !== 'selection') continue;
    const odds = finite(f.odds);
    if (!nonEmpty(f.home) || !nonEmpty(f.away) || odds === null || odds <= 1) {
      continue;
    }
    picks.push({
      fixture: `${f.home.trim()} vs ${f.away.trim()}`,
      ...(nonEmpty(f.pick) ? { pick: f.pick.trim() } : {}),
      odds,
      probability: finite(f.confidencePct),
      ev: finite(f.lbEv),
    });
  }
  if (picks.length === 0) return refuse('chats_bundle_no_usable_picks');
  return {
    ok: true,
    reason: null,
    artefact: {
      date: identity.date,
      generation_id: identity.generation_id,
      source_id: CHATS_BUNDLE_SOURCE_ID,
      picks,
    },
  };
}

// Derive the mobile motion proof artefact from a device capture
// record. All binding and derivation stay in the mobile producer;
// this wrapper only carries its verdict, so a refused capture can
// never reach the run folder.
export function produceMobileProofArtefact(capture, options = {}) {
  const produced = produceMobileMotionProof(capture, options);
  if (!produced.ok) return refuse(produced.reason);
  return { ok: true, reason: null, artefact: produced.artefact };
}

// Board slip codes by category, from the served slips and the
// adopted 51 surface. The same category carrying two different
// codes is a board defect and returns null, so receipts can never
// be cross-checked against an ambiguous board.
function boardCodes(board) {
  const codes = new Map();
  const rows = [...arr(board?.slips), ...arr(board?.board51)];
  for (const row of rows) {
    const r = obj(row);
    if (!r || !nonEmpty(r.category) || !nonEmpty(r.code)) continue;
    if (codes.has(r.category) && codes.get(r.category) !== r.code) {
      return null;
    }
    codes.set(r.category, r.code);
  }
  return codes;
}

// Derive booking receipts from reload records, cross-checked
// against the loaded board. Every record must name a category the
// board booked with the exact same code, the board generation,
// and an exact reload; duplicates, mismatches and non-exact
// reloads refuse the whole artefact, never a partial receipt set.
// Every receipt carries its own generation_id, because the loader
// drops envelope stamps. No record at all refuses: an empty
// receipts file would read as missing anyway and must not be
// written as if booking had happened.
export function produceBookingReceipts(board, reloadRecords) {
  const identity = boardIdentity(board);
  if (!identity) return refuse('booking_receipts_board_unbound');
  const codes = boardCodes(board);
  if (!codes) return refuse('booking_receipts_board_code_conflict');
  const records = arr(reloadRecords);
  if (records.length === 0) return refuse('booking_receipts_none_recorded');
  const seenCategories = new Set();
  const seenCodes = new Set();
  const receipts = [];
  for (const record of records) {
    const r = obj(record);
    const generation = r?.generation_id ?? r?.generationId;
    const reloadExact = r?.booking_reload_exact ?? r?.reload_exact;
    if (!r || !nonEmpty(r.category) || !nonEmpty(r.code)
      || seenCategories.has(r.category) || seenCodes.has(r.code)
      || codes.get(r.category) !== r.code
      || generation !== identity.generation_id
      || reloadExact !== true) {
      return refuse('booking_receipts_record_unbound');
    }
    seenCategories.add(r.category);
    seenCodes.add(r.code);
    receipts.push({
      category: r.category,
      code: r.code,
      generation_id: identity.generation_id,
      booking_reload_exact: true,
    });
  }
  return {
    ok: true,
    reason: null,
    artefact: {
      board_date: identity.date,
      generation_id: identity.generation_id,
      source_id: BOOKING_RECEIPTS_SOURCE_ID,
      receipts,
    },
  };
}

// Write one artefact atomically: temporary file in the same folder
// plus rename, so a loader never reads a half-written artefact.
// Inputs: the run folder, the artefact file name and the artefact
// object. Output: the written path. Throws on a missing folder or
// a non-object artefact; callers name that failure, never repair.
function writeArtefact(dir, file, artefact) {
  if (!nonEmpty(dir) || !obj(artefact)) {
    throw new Error('closeout_artefact_write_unbound');
  }
  const path = join(dir, file);
  const temporary = `${path}.tmp-${process.pid}`;
  writeFileSync(temporary, `${JSON.stringify(artefact, null, 2)}\n`);
  renameSync(temporary, path);
  return path;
}

// Write every accepted producer result into the run folder under
// the exact loader file names. Inputs: the run folder and producer
// results keyed chatsBundle, mobileProof and bookingReceipts.
// Refused or absent results write nothing and are named in the
// output, so a partial closeout stays honest about what is missing.
export function writeCloseoutArtefacts(dir, results = {}) {
  const written = {};
  const refused = {};
  for (const key of Object.keys(CLOSEOUT_ARTEFACT_FILES)) {
    const result = obj(results[key]);
    if (!result || result.ok !== true || !obj(result.artefact)) {
      refused[key] = nonEmpty(result?.reason)
        ? result.reason : 'producer_not_run';
      continue;
    }
    written[key] = writeArtefact(
      dir, CLOSEOUT_ARTEFACT_FILES[key], result.artefact);
  }
  return { written, refused };
}
