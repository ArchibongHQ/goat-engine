// Bot core, grammY-shaped but dependency-free for local foundations:
// handle({userId, text}) is the testable dispatch; start() is the only
// place grammY is loaded, and only when a token is configured.
// No token = stub mode, start() refuses. Nothing here talks to Telegram.
import { dispatchCommand } from './commands.js';
import { gateLLM } from './billing-gate.js';
import { createRateLimiter } from './rate-limit.js';

export function createBot({ config, llm, entitlementProvider, rateLimiter, parityProvider, converter } = {}) {
  const limiter = rateLimiter || createRateLimiter();
  const llmFn = llm || (async () => 'Analysis chat is not live yet (beta setup).');
  const getEntitlement = entitlementProvider || (async () => null);

  async function handle({ userId, chatId, text } = {}) {
    if (!limiter.allow(userId)) return 'Too many messages — please wait a moment.';
    const body = String(text || '').trim();
    if (body.startsWith('/')) return dispatchCommand(body, { userId, chatId, converter, parity: parityProvider ? await parityProvider(userId) : null });
    // Free text = analysis chat: billing verified BEFORE any LLM call.
    const entitlement = await getEntitlement(userId);
    const result = await gateLLM({ userId, text: body, entitlement }, llmFn);
    return result.reply;
  }

  async function start() {
    if (!config?.hasToken)
      throw new Error('No token configured — stub mode, refusing to start a live bot.');
    // Live wiring (later phase, token via Secure Vault): grammY Bot,
    // command registration mirroring COMMANDS, webhook/long-poll choice
    // at deploy. Imported lazily so local tests need no dependency.
    const { Bot } = await import('grammy');
    const bot = new Bot(config.token);
    bot.on('message:text', async (ctx) => {
      // ctx.reply answers in the same chat, group included (CP-05).
      const reply = await handle({ userId: ctx.from?.id, chatId: ctx.chat?.id, text: ctx.message.text });
      await ctx.reply(reply);
    });
    await bot.start();
    return bot;
  }

  return { handle, start, mode: config?.mode ?? 'stub' };
}
