// Account email transport, lane 4676. The deploy plug for the admin
// support_reply and self_exclusion_confirmed seams: those senders take
// an injected function because the admin server holds no vendor keys
// by design, so the deploy layer builds this transport from env and
// passes it in. Public senders keep riding vendors.email.
//
// Fail closed: a missing key, a missing or placeholder sender, or an
// invalid message returns unavailable or invalid with no fetch call.
// Nothing here fakes queued. A configured send posts once to Resend
// with the stable idempotency key the sender already chose, so a
// retry never sends a second copy. Queued means the provider took
// the message, never that the user received it. Wired is not
// delivered: domain sender proof stays a Peter gate.
const ADDRESS = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// Sender may carry a display name: Defter <hello@domain>. Validate
// the address inside the brackets, or the bare address itself.
function senderAddress(from) {
  const match = /<([^<>]+)>$/.exec(String(from ?? '').trim());
  return match ? match[1].trim() : String(from ?? '').trim();
}

export function createAccountEmailTransport({ env = {}, fetchImpl = globalThis.fetch } = {}) {
  return async function sendAccountEmail({ to, subject, text, idempotencyKey } = {}) {
    if (!ADDRESS.test(to ?? '') || !subject || !text || !idempotencyKey)
      return { status: 'invalid' };
    const key = String(env.RESEND_API_KEY ?? '').trim();
    const from = String(env.RESEND_FROM ?? '').trim();
    if (!key || !ADDRESS.test(senderAddress(from)) || /example\.invalid/i.test(from))
      return { status: 'unavailable',
        reason: 'sender domain proof blocked until the domain is bought and verified' };
    const res = await fetchImpl('https://api.resend.com/emails', {
      method: 'POST',
      headers: { authorization: `Bearer ${key}`,
        'content-type': 'application/json',
        'Idempotency-Key': idempotencyKey },
      body: JSON.stringify({ from, to, subject, text }),
      signal: AbortSignal.timeout(10000),
    });
    if (!res?.ok) throw new Error(`email_transport_refused:${res?.status ?? 'no_reply'}`);
    const data = await res.json().catch(() => ({}));
    return { status: 'queued', id: data?.id ?? null };
  };
}
