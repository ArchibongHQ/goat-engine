// Board-chat integration adapter. The signed bundle is verified before
// any chat agent exists, so a tampered, expired or replayed bundle can
// never reach chat, billing or a model provider. Slip codes never enter
// the chat bundle or a model prompt: they are appended only from the
// per-tier read model, the same read model Telegram parity uses, and
// any code a tier may not see is scrubbed from every reply surface.
import { createBundleConsumer, tierReadModel, telegramParity } from '../../board-product/src/index.js';
import { createChatAgent, DISCLOSURE } from '../../chat-agent/src/chat-agent.mjs';
import {
  createFileSequenceStore, createPersistedBundleConsumer,
} from './sequence-store.js';

export {
  createFileSequenceStore, createMemorySequenceStore, createPersistedBundleConsumer,
} from './sequence-store.js';

function toChatBundle(board) {
  return {
    date: board.date,
    picks: (board.selections ?? []).map((s) => {
      const probability = s.probability ?? s.confidence;
      return {
        id: s.id ?? s.fixtureId,
        fixture: s.fixture ?? `${s.home} vs ${s.away}`,
        market: s.pick ?? s.market,
        odds: s.odds,
        probability,
        ev: s.ev ?? Number((probability * s.odds - 1).toFixed(3)),
        story: s.story ?? 'board',
        rationale: s.rationale,
        coverage: s.coverage ?? {},
        bookmakerPrices: s.bookmakerPrices ?? {},
        altMarkets: s.altMarkets ?? [],
      };
    }),
  };
}

export function createBoardChat({
  envelope, consumer, keyring, billing, providers = {},
  now = () => Date.now(), secret, telegram = {},
  sequenceStore, sequenceStorePath,
} = {}) {
  if (!envelope) throw new Error('missing envelope/signature');
  if (consumer && (sequenceStore || sequenceStorePath)) {
    throw new Error('pass either consumer or a sequence store, not both');
  }
  if (sequenceStore && sequenceStorePath) {
    throw new Error('pass either sequenceStore or sequenceStorePath, not both');
  }
  // Replay state: a sequence store (or store file path) persists the
  // last consumed sequence across restarts. Without one, protection
  // is in-memory only and a fresh process cannot see old replays.
  const store = sequenceStore
    ?? (sequenceStorePath ? createFileSequenceStore(sequenceStorePath) : null);
  const bundleConsumer = consumer
    ?? (store ? createPersistedBundleConsumer({ keyring, store }) : createBundleConsumer({ keyring }));
  // Verify first. Throws on tamper, expiry, replay, unknown key, a
  // key outside its window or a corrupt sequence store, before
  // billing or any provider is touched.
  const verified = bundleConsumer.consume(envelope, { now: new Date(now()).toISOString() });
  const board = verified.payload;
  const agent = createChatAgent({ billing, bundle: toChatBundle(board), providers, now, secret });
  const tg = telegramParity({ board, secretToken: telegram.secretToken, killSwitch: telegram.killSwitch });

  const allCodes = [
    ...board.categories.map((c) => c.code),
    board.feelingLucky?.code,
  ].filter(Boolean);

  function allowedCodes(tier) {
    let rm;
    try { rm = tierReadModel(board, tier, { now: new Date(now()).toISOString() }); }
    catch { return { rm: null, allowed: new Set() }; }
    const allowed = new Set(rm.slips.map((s) => s.code));
    if (rm.feelingLucky?.code) allowed.add(rm.feelingLucky.code);
    return { rm, allowed };
  }

  // Scrub codes this tier may not see from reply-bearing strings.
  // Token and hash fields are left alone so confirm integrity holds.
  const escapeRe = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  function scrub(value, allowed) {
    if (typeof value === 'string') {
      let out = value;
      // Case-insensitive: a model echo in lower case is the same code.
      for (const code of allCodes) {
        if (!allowed.has(code)) out = out.replace(new RegExp(escapeRe(code), 'gi'), '[not on your tier]');
      }
      return out;
    }
    if (Array.isArray(value)) return value.map((v) => scrub(v, allowed));
    if (value && typeof value === 'object') {
      return Object.fromEntries(Object.entries(value).map(([k, v]) =>
        [k, (k === 'token' || k === 'hash') ? v : scrub(v, allowed)]));
    }
    return value;
  }

  // A synthetic code on any surface carries the label. Template
  // replies already append it when slips ship; this covers model
  // echoes, confirm cards and a Feeling Lucky code with no slips.
  function labelled(result, allowed) {
    const out = scrub(result, allowed);
    if (board.synthetic !== true || !out || typeof out !== 'object') return out;
    const label = board.codeLabel ?? 'Synthetic fixture codes. Not real booking codes, not bookable.';
    const whole = JSON.stringify(out);
    const carriesCode = [...allowed].some((code) => new RegExp(escapeRe(code), 'i').test(whole));
    if (!carriesCode || whole.includes(label)) return out;
    return {
      ...out,
      codeLabel: label,
      ...(typeof out.reply === 'string' ? { reply: `${out.reply}\n${label}` } : {}),
    };
  }

  async function handle(input = {}) {
    const { rm, allowed } = allowedCodes(input.tier);
    let result;
    try {
      result = await agent.handle(input);
    } catch (err) {
      // Empty board: explain has no pick to explain. Billing, tier and
      // delay already ran inside the agent before this point.
      if ((board.selections ?? []).length > 0) throw err;
      return labelled({
        ok: false, route: 'refused', reason: 'no_pick_today', disclosure: DISCLOSURE,
        reply: 'No pick qualified on the verified board today. Nothing invented.',
        receipt: { provider: null, route: 'refused', queriesCharged: 0, tokensInEst: 0, tokensOutEst: 0 },
        banners: [], toolCards: [],
      }, allowed);
    }
    if (result.route === 'confirm' && result.confirmCard && (result.confirmCard.legs ?? []).length === 0) {
      result = {
        ...result, ok: false, route: 'refused', reason: 'no_pick_today', confirmCard: undefined,
        reply: 'No pick qualified on the verified board today, so no ticket was built. Nothing invented.',
      };
    }
    if (result.ok && result.route === 'template' && result.intent === 'todays_codes' && rm) {
      const picksLine = (board.selections ?? []).length === 0
        ? 'No picks qualified today. Nothing invented.\n' : '';
      const slips = rm.slips.length
        ? rm.slips.map((s) => `${s.name}: ${s.code} (${s.legs} legs)`).join('\n')
        : 'No slip codes on your tier today. Clean categories ship empty, never padded.';
      const lucky = rm.feelingLucky?.code ? `\n${rm.feelingLucky.label}` : '';
      // Synthetic fixture codes are labelled on the reply itself, the
      // same label Telegram parity appends, never shown as bookable.
      const syntheticNote = rm.synthetic && rm.slips.length ? `\n${rm.codeLabel}` : '';
      result = { ...result, reply: `${rm.freshness.label}\n${picksLine}${result.reply}\n${slips}${syntheticNote}${lucky}` };
    }
    return labelled(result, allowed);
  }

  return {
    handle,
    // Confirm results pass the same tier scrub as every other surface.
    // No tier on the input means no codes are allowed through.
    confirm: async (input = {}) => labelled(await agent.confirm(input), allowedCodes(input.tier).allowed),
    importScreenshot: async (input = {}) => labelled(await agent.importScreenshot(input), allowedCodes(input.tier).allowed),
    readModel: (tier) => tierReadModel(board, tier, { now: new Date(now()).toISOString() }),
    telegram: tg,
    fingerprint: verified.fingerprint,
    sequence: verified.sequence,
    boardDate: board.date,
    routeLog: agent.routeLog,
  };
}
