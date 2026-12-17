// Linked-account bot dispatch (Q96 parity). Thin wrapper over the
// shared public-app chat/Telegram service, so web and Telegram read
// the same account, entitlement, quota counter and history. Local
// only: no token, no live bot. start() in bot.js stays the live path.
export function createLinkedBot({ chatTelegram, rateLimiter } = {}) {
  if (!chatTelegram) throw new Error('chatTelegram service required');
  return {
    mode: 'local-linked',
    async handle({ telegramUserId, handle, text } = {}) {
      if (rateLimiter && !rateLimiter.allow(telegramUserId)) {
        return 'Too many messages. Please wait a moment.';
      }
      return chatTelegram.handleTelegramText({ telegramUserId, handle, text });
    },
  };
}
