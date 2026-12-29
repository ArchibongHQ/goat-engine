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
} from '../public-app/prepared-heads-closeout-caller.mjs';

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
  const input = obj(body);
  if (!input) {
    return { ok: false, error: 'closeout_body_invalid', refused: ['body'] };
  }
  const allowed = {
    expected_bundle: ['bundle_date', 'generation_id', 'source_id'],
    expected_board: ['board_date', 'generation_id', 'source_id'],
    expected_mobile: ['head', 'producer_id', 'source_id'],
  };
  const refused = Object.keys(input)
    .filter((key) => !Object.hasOwn(allowed, key));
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
  // Bindings must be complete and named. A missing or malformed
  // field refuses by name instead of coercing to null, so a run
  // never judges against a binding nobody actually supplied. The
  // operator record must still name where each binding came from;
  // this route cannot prove it was not echoed from an artefact.
  const missing = [];
  if (!text(bundle.bundle_date)) missing.push('expected_bundle.bundle_date');
  if (!text(bundle.generation_id)) missing.push('expected_bundle.generation_id');
  if (!text(bundle.source_id)) missing.push('expected_bundle.source_id');
  if (!text(board.board_date)) missing.push('expected_board.board_date');
  if (!text(board.source_id)) missing.push('expected_board.source_id');
  if (missing.length) {
    return { ok: false, error: 'closeout_bindings_incomplete', missing };
  }
  return {
    ok: true,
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
  const stepUpAgeMs = typeof session.steppedUpAt === 'number'
    ? nowMs - session.steppedUpAt : null;
  if (stepUpAgeMs === null || stepUpAgeMs < 0
    || stepUpAgeMs > CLOSEOUT_STEP_UP_WINDOW_MS) {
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
  // A throwing loader names its artefact missing by status
  // instead of propagating, so the caller still gets a verdict
  // and the server audit entry for the run is still written.
  const load = async (loader) => {
    if (typeof loader !== 'function') return { value: null, status: 'missing' };
    try {
      const value = await loader();
      return { value: value || null, status: value ? 'loaded' : 'missing' };
    } catch {
      return { value: null, status: 'failed' };
    }
  };
  const chatsLoad = await load(loadChatsBundle);
  const boardLoad = await load(loadBoard);
  const mobileLoad = await load(loadMobileProof);
  const receiptsLoad = await load(loadBookingReceipts);
  const bundle = chatsLoad.value;
  const board = boardLoad.value;
  const mobileProof = mobileLoad.value;
  const receipts = receiptsLoad.value;
  let verdict;
  try {
    verdict = await combinedCloseoutPreparedHeads({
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
  } catch {
    verdict = {
      ready: false, spend_allowed: false,
      missing: { closeout: ['combined_closeout_failed'] },
      observers: { frontend: 'failed', backend: 'failed' },
    };
  }
  return {
    status: 200,
    body: {
      ...verdict,
      // ok mirrors readiness so a careless consumer cannot read a
      // not-ready verdict as success.
      ok: verdict.ready === true,
      loaders: {
        chats_bundle: chatsLoad.status,
        board: boardLoad.status,
        dashboard_board: boardLoad.status,
        mobile_proof: mobileLoad.status,
        booking_receipts: Array.isArray(receipts) && receipts.length
          ? receiptsLoad.status : 'missing',
      },
    },
  };
}
