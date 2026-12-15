// Typed tool policy guardrails. Deny by default: only registered tools,
// only declared fields, only declared types. Money, stake, and external
// effects are never authorised by this stub policy, and credential-shaped
// fields cannot even be declared. A caller (human or model) cannot invent
// a tool, smuggle extra arguments, or widen its own tier.
import { hasTier, TIERS } from './auth.js';

const TYPES = {
  string: v => typeof v === 'string' && v.length <= 500,
  number: v => typeof v === 'number' && Number.isFinite(v),
  boolean: v => typeof v === 'boolean',
  'string[]': v => Array.isArray(v) && v.length <= 100 && v.every(x => typeof x === 'string' && x.length <= 500),
};
const CREDENTIAL_NAME = /password|secret|token|credential|api[_-]?key/i;
const FORBIDDEN_EFFECTS = ['money', 'stake', 'external'];

// tools: [{ name, effect: 'read'|'write'|'money'|'stake'|'external',
//           minTier?, fields: { name: 'string'|'number'|'boolean'|'string[]' },
//           required?: [field] }]
export function defineToolPolicy(tools = []) {
  const registry = new Map();
  for (const tool of tools) {
    if (!tool?.name || registry.has(tool.name)) throw new TypeError(`bad or duplicate tool name: ${tool?.name}`);
    if (!['read', 'write', ...FORBIDDEN_EFFECTS].includes(tool.effect))
      throw new TypeError(`tool ${tool.name}: unknown effect ${tool.effect}`);
    if (tool.minTier && !TIERS.includes(tool.minTier)) throw new TypeError(`tool ${tool.name}: unknown minTier`);
    for (const [field, type] of Object.entries(tool.fields ?? {})) {
      if (CREDENTIAL_NAME.test(field)) throw new TypeError(`tool ${tool.name}: credential field ${field} cannot be declared`);
      if (!TYPES[type]) throw new TypeError(`tool ${tool.name}: unknown type ${type} for ${field}`);
    }
    for (const field of tool.required ?? [])
      if (!(field in (tool.fields ?? {}))) throw new TypeError(`tool ${tool.name}: required field ${field} not declared`);
    registry.set(tool.name, Object.freeze({ ...tool, fields: Object.freeze({ ...tool.fields }), required: Object.freeze([...(tool.required ?? [])]) }));
  }
  return Object.freeze({ tools: registry });
}

export function authorizeToolCall(policy, { tool: name, args = {}, principal = null } = {}) {
  const deny = (...reasons) => ({ allowed: false, reasons });
  const tool = policy?.tools?.get(name);
  if (!tool) return deny('unknown_tool');
  if (FORBIDDEN_EFFECTS.includes(tool.effect)) return deny(`forbidden_effect:${tool.effect}`);
  if (!args || typeof args !== 'object' || Array.isArray(args)) return deny('args_not_object');
  const reasons = [];
  for (const field of Object.keys(args))
    if (!(field in tool.fields)) reasons.push(`undeclared_field:${field}`);
    else if (!TYPES[tool.fields[field]](args[field])) reasons.push(`bad_type:${field}`);
  for (const field of tool.required)
    if (!(field in args)) reasons.push(`missing_required:${field}`);
  if (tool.effect === 'write' && !principal) reasons.push('principal_required');
  if (tool.minTier && !hasTier(principal, tool.minTier)) reasons.push(`tier_required:${tool.minTier}`);
  return reasons.length ? deny(...reasons) : { allowed: true, reasons: [] };
}
