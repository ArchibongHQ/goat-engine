// One account everywhere (D8): single-use Telegram link tokens, 10
// minute expiry, stored hashed only. Redeeming binds one Telegram id to
// one account; a second account cannot claim the same Telegram id.
import { createHash, randomBytes } from 'node:crypto';

const hash = (t) => createHash('sha256').update(String(t)).digest('hex');

export function createTelegramLinkTokens({ now = () => Date.now(), ttlMs = 10 * 60_000 } = {}) {
  const tokens = new Map(); // tokenHash -> { userId, expiresAt, used }
  const byUser = new Map(); // userId -> telegramId
  const byTelegram = new Map(); // telegramId -> userId
  return {
    issue(userId) {
      if (!userId) return { ok: false, reason: 'missing_user_id' };
      // Reissue kills every earlier unused token for this user, so a
      // leaked old token cannot relink the account after rotation.
      for (const row of tokens.values()) if (row.userId === userId && !row.used) row.used = true;
      const token = randomBytes(24).toString('base64url');
      const expiresAt = now() + ttlMs;
      tokens.set(hash(token), { userId, expiresAt, used: false });
      return { ok: true, token, expiresAt };
    },
    redeem(token, telegramId) {
      if (!telegramId) return { ok: false, reason: 'missing_telegram_id' };
      const row = tokens.get(hash(token || ''));
      if (!row || row.used) return { ok: false, reason: 'token_used_or_unknown' };
      if (now() >= row.expiresAt) return { ok: false, reason: 'token_expired' };
      const holder = byTelegram.get(String(telegramId));
      if (holder && holder !== row.userId) return { ok: false, reason: 'telegram_already_linked' };
      row.used = true;
      const previous = byUser.get(row.userId);
      if (previous && previous !== String(telegramId)) byTelegram.delete(previous);
      byUser.set(row.userId, String(telegramId));
      byTelegram.set(String(telegramId), row.userId);
      return { ok: true, userId: row.userId, telegramId: String(telegramId) };
    },
    linkedTelegramId: (userId) => byUser.get(userId) || null,
    unlink(userId) {
      for (const row of tokens.values()) if (row.userId === userId && !row.used) row.used = true;
      const tg = byUser.get(userId);
      if (tg) byTelegram.delete(tg);
      byUser.delete(userId);
      return { ok: true };
    },
    // Test and audit view: hashes and bindings only, never raw tokens.
    snapshot: () => ({ tokens: [...tokens.entries()].map(([h, r]) => ({ hash: h, ...r })),
      links: [...byUser.entries()].map(([userId, telegramId]) => ({ userId, telegramId })) }),
  };
}
