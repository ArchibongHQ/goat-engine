// Q63: adapter sandbox. Third-party or provider adapters run with a
// frozen context, a capability-limited API, a timeout and output schema
// validation. No network, filesystem or env access is handed in.
export async function runAdapter(adapter, input, { timeoutMs = 5_000, validate } = {}) {
  if (typeof adapter !== "function") return { ok: false, reason: "adapter-not-a-function" };
  const calls = [];
  const api = Object.freeze({
    log: (msg) => calls.push({ kind: "log", msg: String(msg).slice(0, 200) }),
    now: () => Date.now(),
  });
  const ctx = Object.freeze({ api, input: Object.freeze(structuredClone(input ?? {})) });
  let timer;
  try {
    const output = await Promise.race([
      Promise.resolve().then(() => adapter(ctx)),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("timeout")), timeoutMs); }),
    ]);
    if (validate) {
      const verdict = validate(output);
      if (!verdict.ok) return { ok: false, reason: "output-schema", detail: verdict.errors ?? [], calls };
    }
    return { ok: true, output, calls };
  } catch (e) {
    return { ok: false, reason: e.message === "timeout" ? "timeout" : "adapter-error", detail: String(e.message ?? e), calls };
  } finally { clearTimeout(timer); }
}
export function requireFields(...fields) {
  return (output) => {
    if (!output || typeof output !== "object") return { ok: false, errors: ["output not an object"] };
    const errors = fields.filter((f) => output[f] === undefined).map((f) => `missing ${f}`);
    return { ok: errors.length === 0, errors };
  };
}
