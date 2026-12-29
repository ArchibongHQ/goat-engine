// Owner-only closeout route for the prepared-heads contract.
// Purpose: give the combined closeout caller one production entry
// point that only the owner, freshly stepped up, can run, without
// letting the request supply the evidence it is judged on. The body
// may carry only the expected bindings, recorded by the operator
// from independent records. Artefacts, sources, observers and any
// spend approval in the body are refused by name. Admin artefacts
// come from server state; the chats bundle, the dashboard board and
// the frontend and backend observers come only from server
// registration. Until the serial slot registers those loaders and
// observers, their surfaces stay missing by name, ready stays false
// and spend stays false. Spend is never allowed from this route; a
// recorded owner approval is a separate gate.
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
// either the two expected bindings, or a named refusal listing every
// field the route does not accept, so an echoed artefact or a spend
// approval attempt is visible instead of silently ignored.
export function parseCloseoutRequest(body) {
  const input = obj(body) || {};
  const refused = Object.keys(input)
    .filter((key) => !['expected_bundle', 'expected_board'].includes(key));
  const bundle = obj(input.expected_bundle) || {};
  const board = obj(input.expected_board) || {};
  for (const key of Object.keys(bundle)) {
    if (!['bundle_date', 'generation_id', 'source_id'].includes(key)) {
      refused.push(`expected_bundle.${key}`);
    }
  }
  for (const key of Object.keys(board)) {
    if (!['board_date', 'source_id'].includes(key)) {
      refused.push(`expected_board.${key}`);
    }
  }
  if (refused.length) {
    return { ok: false, error: 'closeout_fields_refused', refused };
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
      source_id: text(board.source_id),
    },
  };
}

// Run one owner closeout. Inputs: the session, the clock reading,
// admin artefacts from server state, the parsed body, and the
// server-registered loaders and observers (all optional; absent
// means that surface stays missing by name). Output: an HTTP status
// and body. The owner check and the step-up check are explicit
// here because the server gate exempts the owner from both.
export async function runOwnerCloseout({
  session = null, nowMs = Date.now(), admin = {}, body = {},
  loadChatsBundle = null, loadDashboardBoard = null,
  observeFrontend = null, observeBackend = null,
  frontendOptions = {}, backendOptions = {},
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
  const bundle = typeof loadChatsBundle === 'function'
    ? await loadChatsBundle() : null;
  const board = typeof loadDashboardBoard === 'function'
    ? await loadDashboardBoard() : null;
  const verdict = await combinedCloseoutPreparedHeads({
    admin,
    chats: {
      bundle, expected_bundle: parsed.expectedBundle, now: () => nowMs,
    },
    dashboard: { board, expectedBoard: parsed.expectedBoard, nowMs },
    observeFrontend,
    observeBackend,
    frontendOptions,
    backendOptions,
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
        dashboard_board: board ? 'loaded' : 'missing',
      },
    },
  };
}
