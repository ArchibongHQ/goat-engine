// Ticket verbs on the localhost surface (PRD promises 1, 2, 3, 6, 9, 10).
// Reuses the liveproof-promises runner: schema check, hash-bound confirm
// card, quota charged on attempt. Legs come from today's board only.
// A caller leg that is not in the board is refused before any charge,
// and caller odds or value figures are replaced by the board row, so
// nobody can price their own leg. No booking code is minted here:
// code stays null until a live bookmaker route is proven.
// Q38: fixture lookup reuses AliasFixtureLookup, entitlement inside
// the query. Q43: the local board is an unsigned run folder today and
// says so; signed bundle keys and sequence checks gate live publish.
import { createHash } from 'node:crypto';
import { createPromiseRunner, xImportCopy } from '../liveproof-promises/promises.mjs';
import { AliasFixtureLookup } from '../liveproof-q01-44/src/index.mjs';
import { getTierPolicy } from '../backend/chat-tiers/index.js';

export const TICKET_TOOLS = ['buildTicket', 'splitSlip', 'swapMarket', 'reshapeSlip', 'importSlip'];

export function boardLegs(board) {
  return (board?.fixtures ?? [])
    .filter((f) => f.decision === 'selection' && f.eventId && f.pick && Number.isFinite(f.odds) && f.odds > 1)
    .map((f) => ({
      fixtureId: f.eventId, fixture: `${f.home} vs ${f.away}`, market: f.pick,
      odds: f.odds, lbEv: f.lbEv ?? null,
      probability: Number.isFinite(f.confidencePct) ? f.confidencePct / 100 : null,
      storyAligned: true, rationale: f.rationale ?? null,
    }));
}

export const snapshotIdFor = (board, legs) => createHash('sha256')
  .update(JSON.stringify({ date: board?.date ?? null, generatedAt: board?.generatedAt ?? null, legs }))
  .digest('hex').slice(0, 16);

export function createTicketTools({ boardFor }) {
  const balances = new Map(); const charged = new Set();
  const quotaLedger = {
    balance: (userId) => balances.get(userId) ?? 0,
    chargeAttempt(userId, key) {
      const attempt = `${userId}:${key}`;
      if (charged.has(attempt)) return 'replay';
      const bal = balances.get(userId) ?? 0;
      if (bal < 1) return 'exhausted';
      balances.set(userId, bal - 1); charged.add(attempt);
      return 'charged';
    },
  };
  const ctx = { bundleLegs: [], fixtures: [], mappingTable: null, killSwitchOpen: false };
  const runner = createPromiseRunner({ quotaLedger, ctx });

  const fresh = () => {
    const board = boardFor();
    const legs = boardLegs(board);
    ctx.bundleLegs = legs;
    return { board, legs, snapshotId: snapshotIdFor(board, legs) };
  };
  const boardLeg = (legs, leg) => legs.find((l) =>
    l.fixtureId === leg?.fixtureId && l.market === leg?.market && l.odds === leg?.odds) ?? null;

  // Replace caller legs with board rows, or refuse. Runs before the
  // confirm card is issued, so a refused leg charges nothing.
  function groundArgs(tool, args, legs, snapshotId) {
    if (!TICKET_TOOLS.includes(tool))
      return { error: { status: 'unknown-tool', quotaCharged: 0, label: `Ticket tools here: ${TICKET_TOOLS.join(', ')}.` } };
    if (!args || typeof args !== 'object' || Array.isArray(args))
      return { error: { status: 'schema-refused', quotaCharged: 0, label: 'Args must be an object.' } };
    const out = { ...args };
    if (Array.isArray(args.legs)) {
      const grounded = args.legs.map((l) => boardLeg(legs, l));
      if (grounded.some((l) => !l))
        return { error: { status: 'leg-not-in-board', quotaCharged: 0,
          label: "A leg is not in today's board. Ticket tools only reshape board picks, nothing was charged." } };
      out.legs = grounded;
    }
    if (tool === 'swapMarket') {
      const leg = boardLeg(legs, args.leg);
      if (!leg) return { error: { status: 'leg-not-in-board', quotaCharged: 0,
        label: "That leg is not in today's board. Nothing was charged." } };
      out.leg = leg;
      if (args.snapshotId !== snapshotId)
        return { error: { status: 'stale-snapshot', quotaCharged: 0, snapshotId,
          label: 'Board moved since that snapshot. Rebuild the ticket, then swap. Nothing was charged.' } };
      const candidate = legs.find((l) => l.fixtureId === leg.fixtureId && l.market === args.candidate?.market && l.market !== leg.market);
      if (!candidate)
        return { error: { status: 'no-candidate', quotaCharged: 0, snapshotId,
          label: "No priced alternative market for that fixture in today's board, so there is nothing honest to swap to. Nothing was charged." } };
      out.candidate = { ...candidate, snapshotId };
    }
    if (tool === 'reshapeSlip' && Array.isArray(args.candidates)) {
      out.candidates = args.candidates.map((c) => boardLeg(legs, c)).filter(Boolean);
    }
    return { args: out };
  }

  return {
    preview(tool, args, userId) {
      const { legs, snapshotId } = fresh();
      const g = groundArgs(tool, args, legs, snapshotId);
      if (g.error) return { http: 422, body: { ...g.error, snapshotId } };
      return { http: 200, body: { ...runner.preview(tool, g.args, { userId }), snapshotId, groundedArgs: g.args } };
    },
    execute(tool, args, { card, idempotencyKey, userId, tier }) {
      const { legs, snapshotId } = fresh();
      const g = groundArgs(tool, args, legs, snapshotId);
      if (g.error) return { http: 422, body: { ...g.error, snapshotId } };
      if (!balances.has(userId)) balances.set(userId, getTierPolicy(tier).quotas.queriesPerDay);
      const r = runner.execute(tool, g.args, { card, userId, idempotencyKey });
      const result = r.result ? { ...r.result, code: r.result.code ?? null } : r.result;
      return { http: r.status === 'ok' ? 200 : 422,
        body: { ...r, result, snapshotId, quotaLeft: quotaLedger.balance(userId),
          label: r.label ?? 'Built from today board picks only. No booking code is minted here.' } };
    },
    fixtures(query, tier) {
      const { board } = fresh();
      const lookup = new AliasFixtureLookup();
      for (const f of board?.fixtures ?? []) {
        if (!f.eventId || !f.home || !f.away) continue;
        try {
          lookup.add({ eventId: f.eventId, home: f.home, away: f.away,
            kickoff: f.kickoffWat ?? `${board.date ?? '1970-01-01'}T00:00:00Z`,
            source: 'sportybet_ng', league: f.league || null });
        } catch { /* one bad row never breaks lookup */ }
      }
      const leagues = [...new Set((board?.fixtures ?? []).map((f) => f.league).filter(Boolean))];
      const results = lookup.search({ query, entitledLeagues: tier === 'free-trial' ? [] : leagues })
        .map(({ eventId, home, away, kickoff, league, similarity }) =>
          ({ eventId, home, away, kickoff, league, similarity: Math.round(similarity * 1000) / 1000 }));
      return { query, results, deterministic: true,
        label: results.length ? null : "No fixture in today's board matches. Nothing was invented." };
    },
    bundleContract() {
      const { board, legs, snapshotId } = fresh();
      return { signed: false, snapshotId, boardDate: board?.date ?? null,
        boardStatus: board?.status ?? 'empty', legCount: legs.length,
        label: 'Unsigned local run folder. Ticket tools read it as local proof only, never as a signed bundle.',
        liveGate: 'Bundle signing keys and sequence checks enforced on the live publish path (Q43), then this surface verifies Ed25519, expiry and replay before reading legs.' };
    },
    screenshotShape: () => ({ status: 'shape-only', imageStored: false, imageDeletedAfterParse: null,
      steps: ['Send a slip screenshot in chat.', 'Extracted legs are shown back for your confirmation, low-confidence legs flagged.', 'Only confirmed legs can be reshaped or converted.'],
      label: 'Screenshot import flow shape only on this surface. The OCR pipeline is not wired here yet, so no image is accepted, stored or deleted here. Paste the slip text instead and confirm every leg.',
      xImport: xImportCopy() }),
  };
}
