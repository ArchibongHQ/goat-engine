// Owner-only closeout route for the prepared-heads contract.
// Purpose: give the combined closeout caller one production entry
// point that only the owner, freshly stepped up, can run, without
// letting the request supply the evidence it is judged on. The body
// may carry only the expected bindings, recorded by the operator
// from independent records. Artefacts, sources, observers and any
// spend approval in the body are refused by name. Admin artefacts
// come from server state; the loaded board, chats bundle, mobile
// proof and booking receipts come only from server-registered
// loaders, and frontend and backend are observed by their real
// caller modules inside the combined caller. A loader the server
// has not registered keeps its artefact missing by name, ready
// stays false and spend stays false. Spend is never allowed from
// this route; a recorded owner approval is a separate gate.
import {
  combinedCloseoutPreparedHeads,
} from './prepared-heads-closeout-caller.mjs';

export const CLOSEOUT_ROUTE = Object.freeze({
  method: 'POST',
  path: '/api/operations/prepared-heads/closeout',
  minRole: 'owner',
  stepUp: true,
  permission: 'operations:administer',
});

export const CLOSEOUT_STEP_UP_WINDOW_MS = 5 * 60 * 1000;

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
const text = (v) => (typeof v === 'string' && v.trim() ? v.trim() : null);

// Whitelist the request body. Inputs: the parsed JSON body. Output:
// either the expected bindings, or a named refusal listing every
// field the route does not accept, so an echoed artefact or a spend
// approval attempt is visible instead of silently ignored.
export function parseCloseoutRequest(body) {
  const input = obj(body) || {};
  const allowed = {
    expected_bundle: ['bundle_date', 'generation_id', 'source_id'],
    expected_board: ['board_date', 'generation_id', 'source_id'],
    expected_mobile: ['head', 'producer_id', 'source_id'],
  };
  // The written reason every privileged mutation carries is accepted
  // beside the bindings and stored in the audit log. It is never
  // evidence: artefacts, sources and spend approval still refuse.
  const refused = Object.keys(input)
    .filter((key) => key !== 'reason' && !Object.hasOwn(allowed, key)); // rule-map: D36 effect=filter
  for (const [group, keys] of Object.entries(allowed)) {
    for (const key of Object.keys(obj(input[group]) || {})) {
      if (!keys.includes(key)) refused.push(`${group}.${key}`);
    }
  }
  if (refused.length) {
    return { ok: false, error: 'closeout_fields_refused', refused };
  }
  const bundle = obj(input.expected_bundle) || {};
  const board = obj(input.expected_board) || {};
  const mobile = obj(input.expected_mobile) || {};
  return {
    ok: true,
    reason: text(input.reason),
    expectedBundle: {
      bundle_date: text(bundle.bundle_date),
      generation_id: text(bundle.generation_id),
      source_id: text(bundle.source_id),
    },
    expectedBoard: {
      board_date: text(board.board_date),
      generation_id: text(board.generation_id),
      source_id: text(board.source_id),
    },
    expectedMobile: {
      head: text(mobile.head),
      producer_id: text(mobile.producer_id),
      source_id: text(mobile.source_id),
    },
  };
}

// Load one server-registered artefact, failing closed to null when
// no loader is registered or the loader throws, so a broken loader
// names its artefact missing instead of crashing the closeout.
async function loadArtefact(loader) {
  if (typeof loader !== 'function') return null;
  try {
    return await loader();
  } catch {
    return null;
  }
}

// Run one owner closeout. Inputs: the session, the clock reading,
// admin artefacts from server state, the parsed body, and the
// server-registered artefact loaders (all optional; absent means
// that artefact stays missing by name). One loaded board feeds the
// dashboard, frontend and backend pipeline surfaces. Output: an
// HTTP status and body. The owner check and the step-up check are
// explicit here because the server gate exempts the owner from both.
export async function runOwnerCloseout({
  session = null, nowMs = Date.now(), admin = {}, body = {},
  loadChatsBundle = null, loadBoard = null,
  loadMobileProof = null, loadBookingReceipts = null,
} = {}) {
  if (!session?.account) {
    return { status: 401, body: { ok: false, error: 'auth_required' } };
  }
  if (session.account.role !== 'owner') {
    return {
      status: 403,
      body: { ok: false, error: 'owner_only', need: 'owner', have: session.account.role },
    };
  }
  if (!session.steppedUpAt
    || nowMs - session.steppedUpAt > CLOSEOUT_STEP_UP_WINDOW_MS) {
    return {
      status: 403,
      body: {
        ok: false, error: 'step_up_required',
        hint: 'Confirm your own account password again, then retry within 5 minutes.',
      },
    };
  }
  const parsed = parseCloseoutRequest(body);
  if (!parsed.ok) {
    return { status: 422, body: parsed };
  }
  const bundle = await loadArtefact(loadChatsBundle);
  const board = await loadArtefact(loadBoard);
  const mobileProof = await loadArtefact(loadMobileProof);
  const receipts = await loadArtefact(loadBookingReceipts);
  const verdict = await combinedCloseoutPreparedHeads({
    admin,
    chats: {
      bundle, expected_bundle: parsed.expectedBundle, now: () => nowMs,
    },
    dashboard: { board, expectedBoard: parsed.expectedBoard, nowMs },
    frontend: {
      board,
      expectedBoard: parsed.expectedBoard,
      mobileProof,
      expectedHead: parsed.expectedMobile.head,
      expectedMobileProducer: parsed.expectedMobile.producer_id,
      expectedMobileSource: parsed.expectedMobile.source_id,
      nowMs,
    },
    backend: { receipts: Array.isArray(receipts) ? receipts : [] },
    // Never from the request. A recorded owner approval record is
    // the only spend gate, and this route does not read one yet.
    ownerSpendApproval: false,
  });
  return {
    status: 200,
    body: {
      ...verdict,
      loaders: {
        chats_bundle: bundle ? 'loaded' : 'missing',
        board: board ? 'loaded' : 'missing',
        mobile_proof: mobileProof ? 'loaded' : 'missing',
        booking_receipts: Array.isArray(receipts) && receipts.length
          ? 'loaded' : 'missing',
      },
    },
  };
}
