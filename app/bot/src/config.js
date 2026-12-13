// Config: token comes from Secure Vault -> env at deploy time only.
// No token (or malformed) = stub mode. The token value is never logged,
// never included in summaries, never committed.
const TOKEN_RE = /^\d{5,}:[A-Za-z0-9_-]{30,}$/;

export function loadConfig(env = {}) {
  const raw = env.TELEGRAM_BOT_TOKEN;
  const hasToken = typeof raw === 'string' && TOKEN_RE.test(raw.trim());
  return {
    mode: hasToken ? 'live' : 'stub',
    hasToken,
    // Internal only; summary() is the only loggable view.
    token: hasToken ? raw.trim() : null,
    summary() {
      return { mode: this.mode, hasToken: this.hasToken };
    },
  };
}
