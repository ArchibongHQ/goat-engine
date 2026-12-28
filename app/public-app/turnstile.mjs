// Turnstile server side check for auth forms.
//
// Purpose: verify one browser Turnstile token with Cloudflare siteverify
// before an auth form handler trusts the request. This module is dark
// until a caller wires it to a named form. Widget creation, keys, and
// the sign in failure behaviour are owner decisions, so the default
// here refuses on every vendor problem and only an explicit ruled
// policy may let sign in through a vendor outage.
//
// Inputs: env carrying TURNSTILE_SECRET_KEY by name, the token string,
// the form name, optional expected hostname and action, optional
// remote IP, and a fetch implementation for tests.
// Outputs: a plain result object. Verified true means Cloudflare said
// success and every named expectation matched. Local mode and the
// ruled vendor error allowance return ok true with verified false, so
// no caller can mistake them for a real check.
// Failure behaviour: missing token, missing configuration, forged or
// replayed token, mismatch, timeout, and malformed vendor reply all
// refuse by name. The secret and the token never appear in a result.

const SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
const MAX_TOKEN_LENGTH = 4096;
const DEFAULT_TIMEOUT_MS = 5000;
const SIGN_IN_FORMS = new Set(["sign_in", "login"]);

function refuse(reason, extra = {}) {
  return { ok: false, verified: false, mode: "refused", reason, ...extra };
}

export async function verifyTurnstile({
  env = {},
  token,
  form,
  expectedHostname,
  expectedAction,
  remoteIp,
  failurePolicy,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  fetchImpl = globalThis.fetch,
} = {}) {
  if (typeof token !== "string" || token.trim() === "") {
    return refuse("turnstile_token_missing");
  }
  if (token.length > MAX_TOKEN_LENGTH) {
    return refuse("turnstile_token_too_large");
  }
  const secret = typeof env.TURNSTILE_SECRET_KEY === "string" ? env.TURNSTILE_SECRET_KEY.trim() : "";
  if (!secret) {
    if (env.GOAT_ENV === "local") {
      return { ok: true, verified: false, mode: "local", reason: "turnstile_local_mode" };
    }
    return refuse("turnstile_not_configured");
  }
  if (typeof fetchImpl !== "function") {
    return vendorError(form, failurePolicy);
  }

  const body = new URLSearchParams({ secret, response: token });
  if (typeof remoteIp === "string" && remoteIp.trim() !== "") body.set("remoteip", remoteIp.trim());
  body.set("idempotency_key", globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`);

  let payload;
  try {
    const response = await fetchImpl(SITEVERIFY_URL, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body,
      signal: AbortSignal.timeout(Math.max(1, Math.min(timeoutMs, 30000))),
    });
    if (!response || response.ok !== true) return vendorError(form, failurePolicy);
    payload = await response.json();
  } catch {
    return vendorError(form, failurePolicy);
  }

  if (!payload || typeof payload !== "object" || typeof payload.success !== "boolean") {
    return vendorError(form, failurePolicy);
  }
  if (payload.success !== true) {
    const errorCodes = Array.isArray(payload["error-codes"])
      ? payload["error-codes"].filter((code) => typeof code === "string").slice(0, 8)
      : [];
    return refuse("turnstile_rejected", { errorCodes });
  }
  if (expectedHostname && payload.hostname !== expectedHostname) {
    return refuse("turnstile_hostname_mismatch");
  }
  if (expectedAction && payload.action !== expectedAction) {
    return refuse("turnstile_action_mismatch");
  }
  return { ok: true, verified: true, mode: "verified", reason: "turnstile_verified" };
}

// Vendor trouble refuses by default. The one allowance is sign in under
// an explicit ruled policy, so a Cloudflare outage cannot lock paying
// users out only after that behaviour has been decided and named by
// the caller. Signup, trial, and password forms never take it.
function vendorError(form, failurePolicy) {
  if (SIGN_IN_FORMS.has(form) && failurePolicy === "allow_sign_in_on_vendor_error") {
    return { ok: true, verified: false, mode: "vendor_error_allowed", reason: "turnstile_vendor_error_allowed" };
  }
  return refuse("turnstile_vendor_error");
}
