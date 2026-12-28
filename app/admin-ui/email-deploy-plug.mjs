// Account email deploy plug, lane 4683. The admin server holds no
// vendor keys by design, so the deploy entry builds the lane 4676
// transport from env here and passes it into the supportReplyEmail
// and selfExclusionEmail seams of createApp. Tests and rehearsal
// keep the null defaults and stay gated.
//
// Honest states only. Unconfigured (missing key, missing or
// placeholder sender) returns null seams, so the senders keep
// reporting gated and no fetch is attempted. Configured, a
// non-queued transport result throws a named error with the status
// only, because the senders read any non-throwing seam call as
// queued and an unavailable transport must never read that way.
// Queued means the provider took the message, never receipt.
// Wired is not delivered: domain sender proof stays a Peter gate.
import { createAccountEmailTransport, isPlaceholderSender } from '../email/src/transport.js';

const ADDRESS = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// Same sender check as the transport, one shared placeholder rule:
// display name allowed, the address inside the brackets must be real.
function configured(env) {
  const key = String(env?.RESEND_API_KEY ?? '').trim();
  const from = String(env?.RESEND_FROM ?? '').trim();
  const match = /<([^<>]+)>$/.exec(from);
  const address = match ? match[1].trim() : from;
  return Boolean(key) && ADDRESS.test(address) && !isPlaceholderSender(from);
}

// Build the createApp seam options for the deploy entry. Returns
// null seams when unconfigured so gated stays the honest note.
export function createAdminEmailSeams({ env = {}, fetchImpl = globalThis.fetch } = {}) {
  if (!configured(env))
    return { supportReplyEmail: null, selfExclusionEmail: null };
  const transport = createAccountEmailTransport({ env, fetchImpl });
  const seam = async (message) => {
    const result = await transport(message);
    if (result?.status !== 'queued')
      throw new Error(`email_deploy_plug_not_queued:${result?.status ?? 'no_result'}`);
    return result;
  };
  return { supportReplyEmail: seam, selfExclusionEmail: seam };
}
