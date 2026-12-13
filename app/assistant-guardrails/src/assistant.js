// Assistant orchestrator stub. Billing/quota and geo routing happen in
// code BEFORE any model call; the model is an injected function (tests
// pass a fake — there are no live model calls in this slice). The model
// can only request structured tool calls, which the typed registry
// validates; free text from the model is never executed. Refused tool
// calls (unknown/bad args/not entitled/quota) never execute and never
// consume tool quota; an executed mutating tool that fails is reported
// as a failure, never as a retryable refusal (no duplicate side effects).
import { scanForInjection, wrapUntrusted, sanitizeToolResult } from './injection.js';
import { routeProvider, redactPersonalData } from './geo.js';

const MAX_TOOL_CONTENT = 8000;

export function createAssistant({ registry, quota, model = null, maxToolSteps = 5, disabledProviders = [] } = {}) {
  if (!registry || !quota) throw new Error('registry and quota required');
  if (!Number.isInteger(maxToolSteps) || maxToolSteps < 0 || maxToolSteps > 20)
    throw new Error('maxToolSteps must be an integer 0..20');
  return {
    quota,
    async turn(input = {}) {
      const { userId, tier, countryCode, message } = input ?? {};
      if (typeof userId !== 'string' || !userId ||
          typeof message !== 'string' || !message.trim() ||
          typeof tier !== 'string' || !tier)
        return { ok: false, reason: 'invalid_input', injectionFlagged: false };
      const injection = scanForInjection(message);
      const flag = injection.suspicious;
      // Geo routing first: personal data never reaches the fallback,
      // and a blocked turn burns no quota.
      const route = routeProvider({ countryCode, text: message, disabled: disabledProviders });
      if (!route.provider) return { ok: false, reason: route.reason, injectionFlagged: flag };
      if (typeof model !== 'function')
        return { ok: false, reason: 'model_unavailable', provider: route.provider, injectionFlagged: flag };
      // Quota before any model call.
      const q = quota.consume(userId, tier, 'messages');
      if (!q.ok) return { ok: false, reason: 'quota_exceeded', injectionFlagged: flag };

      const context = [{ role: 'user', content: wrapUntrusted(message, 'user_message') }];
      let toolCallsExecuted = 0;
      let attempts = 0;
      for (;;) {
        let reply;
        try {
          reply = await model({
            provider: route.provider, tier,
            context: structuredClone(context), // model cannot mutate our context
            tools: registry.list(),
          });
        } catch {
          return { ok: false, reason: 'model_error', toolCallsExecuted, injectionFlagged: flag };
        }
        if (reply && reply.type === 'text' && typeof reply.text === 'string')
          return { ok: true, text: reply.text, provider: route.provider, toolCallsExecuted, injectionFlagged: flag };
        if (!reply || reply.type !== 'tool_call' || typeof reply.name !== 'string')
          return { ok: false, reason: 'invalid_model_reply', toolCallsExecuted, injectionFlagged: flag };
        if (attempts >= maxToolSteps)
          return { ok: false, reason: 'tool_loop_limit', toolCallsExecuted, injectionFlagged: flag };
        attempts++;

        // Pre-flight: refused calls do not execute and consume no quota.
        let meta;
        try { meta = registry.check(reply.name, reply.args ?? {}, { tier }); }
        catch {
          context.push({ role: 'tool', name: reply.name.slice(0, 64),
                         content: wrapUntrusted('tool call refused by policy', 'tool_error') });
          continue;
        }
        if (quota.remaining(userId, tier, 'toolCalls') <= 0) {
          context.push({ role: 'tool', name: reply.name,
                         content: wrapUntrusted('tool quota exhausted for this tier', 'tool_error') });
          continue;
        }
        // Conversion charged on any attempt, before execution, no refund.
        if (meta.charges === 'conversions' || meta.mutating) {
          const cq = quota.consume(userId, tier, 'conversions');
          if (!cq.ok && (meta.charges === 'conversions' || reply.name.startsWith('convert'))) {
            context.push({ role: 'tool', name: reply.name,
                           content: wrapUntrusted('conversion quota exhausted for this tier', 'tool_error') });
            continue;
          }
        }
        try {
          const raw = await registry.call(reply.name, reply.args ?? {}, { tier });
          toolCallsExecuted++;
          quota.consume(userId, tier, 'toolCalls');
          const { data, quarantined } = sanitizeToolResult(raw);
          let content = JSON.stringify(data);
          if (route.provider === 'deepseek_fallback') content = redactPersonalData(content);
          if (content.length > MAX_TOOL_CONTENT)
            content = content.slice(0, MAX_TOOL_CONTENT) + '…[truncated]';
          context.push({ role: 'tool', name: reply.name, quarantined,
                         content: wrapUntrusted(content, 'tool_result') });
        } catch (err) {
          if (err.executed) {
            // Side effect may have happened: never present as retryable.
            toolCallsExecuted++;
            quota.consume(userId, tier, 'toolCalls');
            return { ok: false, reason: 'tool_execution_failed', toolCallsExecuted, injectionFlagged: flag };
          }
          context.push({ role: 'tool', name: reply.name.slice(0, 64),
                         content: wrapUntrusted('tool call refused by policy', 'tool_error') });
        }
      }
    },
  };
}
