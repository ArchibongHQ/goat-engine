// Live tracking alerts (CP-11). A user watches supplied legs; each
// poll diffs the new sourced snapshot from trackSlip against the
// last one and raises alerts only for changes a sourced score can
// prove: kick-off seen, a goal, a score correction, a leg that is
// mathematically cut or landed, stale data and full time. A score
// never settles a leg here. Settlement stays with the scored
// record. With no sender wired, alerts are stored and marked not
// sent. Nothing claims a Telegram or WhatsApp message went out
// until a sender returns success for that channel.
import { randomBytes } from 'node:crypto';
import { trackSlip } from './live-tracking.mjs';
import { parseStrictTimestampMs } from './strict-timestamp.mjs';

export const TRACKING_CHANNELS = Object.freeze(['telegram', 'whatsapp']);
export const MAX_WATCHES_PER_USER = 10;
export const MAX_ALERTS_PER_WATCH = 100;
const MAX_LEGS = 50;

const norm = (v) => String(v ?? '').trim().toLowerCase().replace(/\s+/g, ' ');
const clip = (v, n) => String(v ?? '').trim().slice(0, n);
const legKey = (l) => l?.fixtureId ? `id:${l.fixtureId}`
  : `${norm(l?.home)}|${norm(l?.away)}`;

// Cut or landed only where the score alone settles it for good,
// whatever happens next: goal totals and both-teams-scored. A 1x2
// leg is never called before full time, and even then this module
// reports the score, not a settlement.
export function legCutState(market, selection, score) {
  if (!score) return null;
  const m = norm(market);
  const s = norm(selection);
  const total = score.homeGoals + score.awayGoals;
  const line = m.match(/^(?:over|under|o|u)?\s*(\d+)\.5(?:\s*goals?)?$/)
    || s.match(/^(?:over|under)\s*(\d+)\.5$/);
  const isOver = /^over|^o\s*\d/.test(m) || s.startsWith('over');
  const isUnder = /^under|^u\s*\d/.test(m) || s.startsWith('under');
  if (line && (isOver || isUnder)) {
    const passed = total > Number(line[1]);
    if (!passed) return null;
    return isOver ? 'landed' : 'cut';
  }
  const btts = /btts|both teams|gg/.test(m) || /btts|both teams|gg/.test(s);
  if (btts && score.homeGoals > 0 && score.awayGoals > 0) {
    return /\bno\b/.test(s) || /gg\s*-\s*no/.test(m) ? 'cut' : 'landed';
  }
  return null;
}

const scoreText = (l) => `${l.home} ${l.score.homeGoals}-${l.score.awayGoals} ${l.away}`
  + (l.score.minute != null ? ` (${l.score.minute}')` : '');

// Pure diff. prev and next are tracked leg arrays from trackSlip.
// An older sourced score never replaces a newer one, so a late
// search result cannot rewind a match or repeat an alert.
export function diffLegAlerts(prev, next) {
  const before = new Map((Array.isArray(prev) ? prev : []).map((l) => [legKey(l), l]));
  const alerts = [];
  const merged = [];
  for (const leg of Array.isArray(next) ? next : []) {
    const old = before.get(legKey(leg));
    // Lane807: strict parse both stamps. An overflow observed
    // time rolls forward under Date.parse and would replace a
    // newer valid score; here it never replaces, never alerts,
    // and its raw string rides nowhere.
    const nextMs = leg.score
      ? parseStrictTimestampMs(leg.score.observedAt) : NaN;
    const oldMs = old?.score
      ? parseStrictTimestampMs(old.score.observedAt) : NaN;
    // Lane821: a stored previous score whose stamp fails strict
    // parse, as a watch saved before lane807 can carry, is no
    // score at all. It is never kept in merged output and never
    // an alert baseline, so its raw string rides nowhere.
    const oldScore = old?.score && Number.isFinite(oldMs)
      ? old.score : null;
    if (oldScore && leg.score
      && (!Number.isFinite(nextMs) || nextMs < oldMs)) {
      merged.push(old);
      continue;
    }
    if (leg.score && !Number.isFinite(nextMs)) {
      merged.push({ ...leg, score: null,
        alerted: { ...(old?.alerted || {}) } });
      continue;
    }
    const kept = { ...leg, alerted: { ...(old?.alerted || {}) } };
    merged.push(kept);
    if (!leg.score) continue;
    const base = { fixtureId: leg.fixtureId ?? null, home: leg.home, away: leg.away,
      market: leg.market ?? null, selection: leg.selection ?? null,
      score: { ...leg.score } };
    if (!oldScore) {
      const early = leg.score.minute != null && leg.score.minute <= 15
        && !leg.score.finished;
      alerts.push({ ...base, kind: early ? 'kickoff' : 'first_score',
        text: early ? `Kick-off seen: ${scoreText(leg)}.`
          : `First sourced score: ${scoreText(leg)}.` });
    } else if (leg.score.homeGoals !== oldScore.homeGoals
      || leg.score.awayGoals !== oldScore.awayGoals) {
      const down = leg.score.homeGoals < oldScore.homeGoals
        || leg.score.awayGoals < oldScore.awayGoals;
      alerts.push({ ...base, kind: down ? 'score_corrected' : 'goal',
        text: down
          ? `Score corrected: ${scoreText(leg)}. The earlier score was wrong, so treat any alert from it as withdrawn.`
          : `Goal: ${scoreText(leg)}.` });
    }
    const cut = legCutState(leg.market, leg.selection, leg.score);
    if (cut && !kept.alerted[cut]) {
      kept.alerted[cut] = true;
      alerts.push({ ...base, kind: cut,
        text: cut === 'cut'
          ? `Leg cut: ${leg.home} v ${leg.away}, ${leg.market} ${leg.selection}. The score ${leg.score.homeGoals}-${leg.score.awayGoals} means this leg can no longer land. The slip is not settled here.`
          : `Leg landed: ${leg.home} v ${leg.away}, ${leg.market} ${leg.selection}. The score ${leg.score.homeGoals}-${leg.score.awayGoals} means this leg cannot be lost. The slip is not settled here.` });
    }
    if (leg.score.finished && !oldScore?.finished) {
      alerts.push({ ...base, kind: 'full_time',
        text: `Full time: ${scoreText(leg)}. Settlement follows the scored record, not this alert.` });
    } else if (leg.state === 'stale' && old?.state === 'live') {
      alerts.push({ ...base, kind: 'stale',
        text: `Score may be stale: ${scoreText(leg)}. Last sourced at ${leg.score.observedAt}.` });
    }
  }
  return { alerts, legs: merged };
}

function cleanLegs(legs) {
  if (!Array.isArray(legs) || !legs.length || legs.length > MAX_LEGS) return null;
  const out = [];
  for (const l of legs) {
    const home = clip(l?.home, 80);
    const away = clip(l?.away, 80);
    if (!home || !away) return null;
    out.push({ fixtureId: l?.fixtureId ? clip(l.fixtureId, 80) : null,
      home, away, market: clip(l?.market, 60) || null,
      selection: clip(l?.selection, 60) || null });
  }
  return out;
}

export function createTrackingAlerts({ db, now = () => Date.now(),
  provider = null, sender = null } = {}) {
  db.data.trackingWatches = db.data.trackingWatches || [];
  const mine = (userId) => db.data.trackingWatches.filter((w) => w.userId === userId);
  const view = (w) => ({ id: w.id, code: w.code, channels: w.channels,
    status: w.status, legs: w.legs, alerts: w.alerts,
    createdAt: w.createdAt, lastPolledAt: w.lastPolledAt,
    label: 'Alerts come from sourced AI search scores, not a licensed feed. '
      + 'A pasted code is stored as a label only. It is not resolved to legs '
      + 'until live bookmaker adapters are cleared.' });

  return {
    watch(userId, body = {}) {
      const legs = cleanLegs(body.legs);
      if (!legs) return { ok: false, reason: 'legs_required',
        label: 'Send 1 to 50 legs, each with home and away teams.' };
      const channels = Array.isArray(body.channels) && body.channels.length
        ? [...new Set(body.channels)] : [...TRACKING_CHANNELS];
      if (channels.some((c) => !TRACKING_CHANNELS.includes(c))) {
        return { ok: false, reason: 'unknown_channel', channels: TRACKING_CHANNELS };
      }
      const code = body.code ? clip(body.code, 40) : null;
      const fingerprint = JSON.stringify({ legs, channels, code });
      const existing = mine(userId).find((w) => w.fingerprint === fingerprint
        && w.status === 'watching');
      if (existing) return { ok: true, deduped: true, watch: view(existing) };
      if (mine(userId).filter((w) => w.status === 'watching').length
        >= MAX_WATCHES_PER_USER) {
        return { ok: false, reason: 'watch_cap_reached', cap: MAX_WATCHES_PER_USER };
      }
      const at = new Date(now()).toISOString();
      const row = { id: `watch-${randomBytes(6).toString('hex')}`,
        userId, code, channels, fingerprint, status: 'watching',
        legs: legs.map((l) => ({ ...l, state: 'unknown', score: null, alerted: {} })),
        alerts: [], createdAt: at, lastPolledAt: null };
      db.data.trackingWatches.push(row);
      db.audit?.('tracking.watch_created', { userId, watchId: row.id, legs: legs.length });
      db.save();
      return { ok: true, watch: view(row) };
    },
    list(userId) {
      return { ok: true, watches: mine(userId).map(view) };
    },
    unwatch(userId, id) {
      const row = mine(userId).find((w) => w.id === id);
      if (!row) return { ok: false, reason: 'watch_not_found' };
      row.status = 'stopped';
      db.save();
      return { ok: true, watch: view(row) };
    },
    async poll(userId) {
      const rows = mine(userId).filter((w) => w.status === 'watching');
      const raised = [];
      let status = 'ai_search';
      for (const row of rows) {
        const r = await trackSlip(row.legs, { provider });
        row.lastPolledAt = new Date(now()).toISOString();
        if (r.status === 'unavailable') { status = 'unavailable'; continue; }
        const { alerts, legs } = diffLegAlerts(row.legs, r.legs);
        row.legs = legs;
        for (const alert of alerts) {
          const stored = { id: `alert-${randomBytes(5).toString('hex')}`,
            watchId: row.id, at: row.lastPolledAt, ...alert,
            sourceUrl: alert.score.sourceUrl, observedAt: alert.score.observedAt,
            delivery: {} };
          for (const channel of row.channels) {
            if (typeof sender !== 'function') {
              stored.delivery[channel] = { sent: false, reason: 'no_sender_wired' };
              continue;
            }
            try {
              const sent = await sender({ userId, channel,
                text: alert.text, alert: stored });
              stored.delivery[channel] = sent
                ? { sent: true } : { sent: false, reason: 'sender_refused' };
            } catch {
              stored.delivery[channel] = { sent: false, reason: 'sender_failed' };
            }
          }
          row.alerts.push(stored);
          raised.push(stored);
        }
        row.alerts = row.alerts.slice(-MAX_ALERTS_PER_WATCH);
        if (row.legs.length && row.legs.every((l) => l.score?.finished)) {
          row.status = 'finished';
        }
      }
      if (rows.length) db.save();
      return { ok: true, status, licensedFeed: false, alerts: raised,
        watches: mine(userId).map(view),
        label: status === 'unavailable'
          ? 'Live scores are unavailable right now, so no alert was raised and no score was guessed.'
          : 'Alerts fire once per change. Re-polling the same sourced score raises nothing new.' };
    },
  };
}
