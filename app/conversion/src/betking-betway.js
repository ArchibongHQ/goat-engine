// Phase 1 routes: BetKing logged-out create/load, Betway load/link only.
//
// No live endpoint is baked in. The transport is injected and must be
// learned in advance from a logged-out capture (roadmap adapter
// contract), never discovered at request time. Until a live 20 of 20
// exact reload runs in each direction the route allows, neither route
// counts as proven. No login, no stake, no bypass: credential fields
// are refused, and Betway code creation is refused outright because
// Betway makes codes only for logged-in players, so the Betway target
// route is a slip link, never a minted code.

export const BETKING_CODE_RE = /^[A-Z0-9]{6}$/;
export const BETWAY_CODE_RE = /^BW[A-Z0-9]{8}$/;
export const PROOF_LEGS = 20;
const MAX_LEGS = 50;

function refuseCredentials(obj, what) {
  if (obj && ('credentials' in obj || 'password' in obj || 'session' in obj
    || 'stake' in obj)) {
    throw new Error(`${what} must never carry credentials or a stake`);
  }
}

// Exact leg identity: fixture, market name, specifier, outcome.
// Never a market id. Specifier must be present (empty string for
// markets with no line) so a moved line can never pass as exact.
export function legIdentity(leg) {
  const fields = ['fixtureId', 'market', 'specifier', 'outcome'];
  for (const f of fields) {
    if (typeof leg?.[f] !== 'string' || (f !== 'specifier' && !leg[f].trim())) {
      throw new Error(`leg ${f} required for exact identity`);
    }
  }
  return fields.map((f) => leg[f].trim().toLowerCase()).join('|');
}

export function validateLegs(legs) {
  if (!Array.isArray(legs) || !legs.length) throw new Error('at least one leg required');
  if (legs.length > MAX_LEGS) throw new Error(`at most ${MAX_LEGS} legs per slip`);
  const seen = new Set();
  for (const leg of legs) {
    refuseCredentials(leg, 'legs');
    const id = legIdentity(leg);
    if (seen.has(id)) throw new Error(`duplicate leg: ${id}`);
    seen.add(id);
  }
  return legs;
}

// Exact reload check, the proof bar. Missing legs are named dropped
// (kicked-off legs drop at load); extra legs fail the check. A route
// is proven only at 20 expected, 20 exact, no extras.
export function verifyReload(expectedLegs, reloadedLegs) {
  validateLegs(expectedLegs);
  const reloaded = Array.isArray(reloadedLegs) ? reloadedLegs : [];
  const expected = new Map(expectedLegs.map((l) => [legIdentity(l), l]));
  const got = new Map();
  for (const leg of reloaded) {
    try { got.set(legIdentity(leg), leg); } catch { got.set(`invalid:${got.size}`, leg); }
  }
  const dropped = [...expected].filter(([id]) => !got.has(id)).map(([, l]) => l);
  const extra = [...got].filter(([id]) => !expected.has(id)).map(([, l]) => l);
  const exact = expectedLegs.length - dropped.length;
  return {
    expected: expectedLegs.length, reloaded: reloaded.length, exact,
    dropped, extra,
    complete: dropped.length === 0 && extra.length === 0,
    proven: expectedLegs.length === PROOF_LEGS && exact === PROOF_LEGS
      && extra.length === 0,
    dropShare: dropped.length / expectedLegs.length,
  };
}

function normaliseCode(code, re, book) {
  const c = typeof code === 'string' ? code.trim().toUpperCase() : '';
  if (!re.test(c)) throw new Error(`invalid ${book} booking code`);
  return c;
}

// BetKing: create logged out, then reload and verify before the code
// is handed over. A partial reload reports dropped legs by name and
// asks before proceeding when more than 25 percent dropped. Extra or
// wrong legs withhold the code: fail loud, never ship a wrong slip.
export function createBetKingAdapter({ transport } = {}) {
  refuseCredentials(transport, 'transport');
  if (typeof transport?.createCode !== 'function'
    || typeof transport?.loadCode !== 'function') {
    throw new Error('BetKing transport with createCode and loadCode required (learned logged-out capture)');
  }
  return Object.freeze({
    bookmaker: 'BetKing', kind: 'phase1-logged-out', authMode: 'logged-out',
    canCreate: true, canLoad: true,
    async create(legs) {
      validateLegs(legs);
      const code = normaliseCode(await transport.createCode(structuredClone(legs)),
        BETKING_CODE_RE, 'BetKing');
      const check = verifyReload(legs, await transport.loadCode(code));
      if (check.extra.length) {
        return { status: 'failed', code: null, check,
          flags: ['reload-mismatch', 'code-withheld'] };
      }
      if (!check.complete) {
        return { status: 'partial', code, check,
          requiresConfirmation: check.dropShare > 0.25,
          flags: ['legs-dropped', ...(check.dropShare > 0.25
            ? ['confirm-over-25-percent-drop'] : [])] };
      }
      return { status: 'complete', code, check, flags: ['reload-verified'] };
    },
    async load(code) {
      const c = normaliseCode(code, BETKING_CODE_RE, 'BetKing');
      const legs = await transport.loadCode(c);
      validateLegs(legs);
      return { status: 'complete', code: c, legs, flags: [] };
    },
  });
}

// Betway: load logged out; create is refused (login required), so the
// target route is a slip link. The link template must come from a
// captured, working Betway slip link; without one, no link is offered
// and nothing is fabricated. Templates are https on a Betway Nigeria
// host only, with {code} or {selections} filled from validated input.
export function createBetwayRoute({ transport, slipLinkTemplate = null } = {}) {
  refuseCredentials(transport, 'transport');
  if (typeof transport?.loadCode !== 'function') {
    throw new Error('Betway transport with loadCode required (learned logged-out capture)');
  }
  if (slipLinkTemplate !== null) {
    const probe = new URL(slipLinkTemplate.replace('{code}', 'BW00000000')
      .replace('{selections}', 'x'));
    const hostOk = probe.hostname === 'betway.com.ng'
      || probe.hostname.endsWith('.betway.com.ng');
    if (probe.protocol !== 'https:' || !hostOk || probe.username || probe.password
      || (!slipLinkTemplate.includes('{code}')
        && !slipLinkTemplate.includes('{selections}'))) {
      throw new Error('Betway slip link template must be https on betway.com.ng with a {code} or {selections} slot');
    }
  }
  return Object.freeze({
    bookmaker: 'Betway', kind: 'phase1-link-only', authMode: 'logged-out',
    canCreate: false, canLoad: true,
    async create() {
      return { status: 'refused', code: null, link: null,
        flags: ['create-requires-login', 'link-route-only'] };
    },
    async load(code) {
      const c = normaliseCode(code, BETWAY_CODE_RE, 'Betway');
      const legs = await transport.loadCode(c);
      validateLegs(legs);
      return { status: 'complete', code: c, legs, flags: [] };
    },
    // Link target for a converted slip. Honest limit: a link fills the
    // betslip; it is not a booking code, and it only counts once the
    // filled slip reloads 20 of 20 exact in a live check.
    linkFor({ code = null, selectionIds = [] } = {}) {
      if (!slipLinkTemplate) {
        return { status: 'unavailable', link: null,
          flags: ['slip-link-template-not-captured'] };
      }
      let link = slipLinkTemplate;
      if (link.includes('{code}')) {
        link = link.replace('{code}',
          encodeURIComponent(normaliseCode(code, BETWAY_CODE_RE, 'Betway')));
      }
      if (link.includes('{selections}')) {
        if (!Array.isArray(selectionIds) || !selectionIds.length
          || selectionIds.length > MAX_LEGS
          || selectionIds.some((s) => !/^[A-Za-z0-9_-]+$/.test(s))) {
          throw new Error('selectionIds must be 1-50 plain identifiers');
        }
        link = link.replace('{selections}',
          selectionIds.map(encodeURIComponent).join(','));
      }
      return { status: 'link', link, code: null,
        flags: ['link-not-a-code', 'odds-may-differ'] };
    },
  });
}
