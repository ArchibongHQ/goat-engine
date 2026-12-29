// Server-registered artefact loaders for the owner closeout route.
// Purpose: feed the combined closeout the real chats bundle, mobile
// motion proof and booking receipts from the same daily run folder
// the board loader reads, so no artefact can arrive from the request
// body. Each artefact is one named JSON file in that folder, written
// by its own producer lane. An absent folder, absent file, unreadable
// JSON or wrong top-level shape yields null, which the route names
// as missing with ready false and spend false. Nothing is invented,
// defaulted or repaired here: binding, freshness and proof stay with
// the surface callers that judge each artefact.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

export const CLOSEOUT_ARTEFACT_FILES = Object.freeze({
  chatsBundle: 'chats-bundle.json',
  mobileProof: 'mobile-motion-proof.json',
  bookingReceipts: 'booking-receipts.json',
});

const isObject = (v) => Boolean(v) && typeof v === 'object'
  && !Array.isArray(v);

// Read one artefact file. Inputs: the run folder and the file name.
// Output: the parsed JSON, or null when the folder is unknown, the
// file is absent or the JSON does not parse.
function readArtefact(dir, file) {
  if (!dir || typeof dir !== 'string') return null;
  try {
    return JSON.parse(readFileSync(join(dir, file), 'utf8'));
  } catch {
    return null;
  }
}

// Build the three loaders for one run folder. Input: a function
// returning the current board run folder, resolved at call time so
// a folder that appears after server start is still read. Output:
// loader functions matching the owner route contract. The chats
// bundle and mobile proof must be JSON objects; booking receipts
// must be a JSON array, or an object carrying a receipts array, so
// a producer may stamp its envelope beside the receipts.
export function closeoutArtefactLoaders(resolveDir) {
  const dir = () => {
    try { return resolveDir(); } catch { return null; }
  };
  return {
    loadChatsBundle: () => {
      const doc = readArtefact(dir(), CLOSEOUT_ARTEFACT_FILES.chatsBundle);
      return isObject(doc) ? doc : null;
    },
    loadMobileProof: () => {
      const doc = readArtefact(dir(), CLOSEOUT_ARTEFACT_FILES.mobileProof);
      return isObject(doc) ? doc : null;
    },
    loadBookingReceipts: () => {
      const doc = readArtefact(
        dir(), CLOSEOUT_ARTEFACT_FILES.bookingReceipts);
      if (Array.isArray(doc)) return doc;
      if (isObject(doc) && Array.isArray(doc.receipts)) return doc.receipts;
      return null;
    },
  };
}
