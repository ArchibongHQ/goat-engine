// Typed tool registry: the ONLY tools the assistant can ever call.
// Allowlist by construction — no shell, filesystem, network or eval tool
// can be reached because it is never registered. Arguments and outputs
// are schema-validated in code; the prompt is never the enforcement layer.
// Definitions are deep-cloned + frozen at registration and list() hands
// out clones, so neither the caller nor the model can mutate tiers or
// schemas after the fact. Arguments are snapshotted (each property read
// exactly once) before validation, closing getter/Proxy TOCTOU.

const TYPES = new Set(['string', 'number', 'integer', 'boolean', 'array', 'object']);

function validateSchema(schema, path) {
  if (!schema || typeof schema !== 'object' || Array.isArray(schema))
    throw new Error(`${path}: schema object required`);
  if (!TYPES.has(schema.type)) throw new Error(`${path}: unknown schema type ${schema.type}`);
  if (schema.pattern != null) {
    if (typeof schema.pattern !== 'string') throw new Error(`${path}: pattern must be string`);
    new RegExp(schema.pattern); // throws on invalid pattern, at registration
  }
  if (schema.enum != null && !Array.isArray(schema.enum)) throw new Error(`${path}: enum must be array`);
  if (schema.type === 'object') {
    for (const [k, v] of Object.entries(schema.properties || {})) validateSchema(v, `${path}.${k}`);
    for (const r of schema.required || [])
      if (typeof r !== 'string') throw new Error(`${path}: required entries must be strings`);
  }
  if (schema.type === 'array' && schema.items) validateSchema(schema.items, `${path}[]`);
}

// Read every property exactly once into plain data. Non-plain objects
// (boxed primitives, class instances), cycles and excess depth rejected.
function snapshot(value, depth = 0, seen = new Set()) {
  if (depth > 50) throw new Error('too deeply nested');
  if (value === null || ['string', 'number', 'boolean'].includes(typeof value)) return value;
  if (Array.isArray(value)) {
    if (seen.has(value)) throw new Error('cyclic value');
    seen.add(value);
    const out = [];
    for (let i = 0; i < value.length; i++) {
      if (!(i in value)) throw new Error('sparse array not allowed');
      out.push(snapshot(value[i], depth + 1, seen));
    }
    for (const k of Object.keys(value))
      if (!/^(0|[1-9]\d*)$/.test(k) || Number(k) >= value.length)
        throw new Error(`array extra property not allowed: ${k}`);
    seen.delete(value);
    return out;
  }
  if (typeof value === 'object') {
    const proto = Object.getPrototypeOf(value);
    if (proto !== Object.prototype && proto !== null) throw new Error('non-plain object not allowed');
    if (seen.has(value)) throw new Error('cyclic value');
    seen.add(value);
    const out = {};
    for (const k of Object.keys(value))
      Object.defineProperty(out, k, { value: snapshot(value[k], depth + 1, seen), enumerable: true, writable: true, configurable: true });
    seen.delete(value);
    return out;
  }
  throw new Error(`unsupported value type: ${typeof value}`);
}

function check(schema, value, path, errors) {
  if (schema.enum && !schema.enum.includes(value)) errors.push(`${path}: not in enum`);
  switch (schema.type) {
    case 'string': {
      if (typeof value !== 'string') { errors.push(`${path}: expected string`); return; }
      if (schema.maxLength != null && value.length > schema.maxLength) errors.push(`${path}: too long`);
      if (schema.minLength != null && value.length < schema.minLength) errors.push(`${path}: too short`);
      if (schema.pattern && !(new RegExp(schema.pattern)).test(value)) errors.push(`${path}: pattern mismatch`);
      return;
    }
    case 'number': case 'integer': {
      if (typeof value !== 'number' || !Number.isFinite(value)) { errors.push(`${path}: expected number`); return; }
      if (schema.type === 'integer' && !Number.isInteger(value)) errors.push(`${path}: expected integer`);
      if (schema.minimum != null && value < schema.minimum) errors.push(`${path}: below minimum`);
      if (schema.maximum != null && value > schema.maximum) errors.push(`${path}: above maximum`);
      return;
    }
    case 'boolean':
      if (typeof value !== 'boolean') errors.push(`${path}: expected boolean`);
      return;
    case 'array': {
      if (!Array.isArray(value)) { errors.push(`${path}: expected array`); return; }
      if (schema.maxItems != null && value.length > schema.maxItems) errors.push(`${path}: too many items`);
      // holes / extra props (validateArgs may be called on raw values)
      for (let i = 0; i < value.length; i++)
        if (!(i in value)) errors.push(`${path}[${i}]: sparse hole`);
      for (const k of Object.keys(value))
        if (!/^(0|[1-9]\d*)$/.test(k) || Number(k) >= value.length) errors.push(`${path}.${k}: not allowed`);
      if (schema.items) value.forEach((v, i) => check(schema.items, v, `${path}[${i}]`, errors));
      return;
    }
    case 'object': {
      if (!value || typeof value !== 'object' || Array.isArray(value)) { errors.push(`${path}: expected object`); return; }
      const props = schema.properties || {};
      for (const req of schema.required || [])
        if (!Object.hasOwn(value, req)) errors.push(`${path}.${req}: required`);
      for (const k of Object.keys(value)) {
        if (!Object.hasOwn(props, k)) {
          if (schema.additionalProperties === false) errors.push(`${path}.${k}: not allowed`);
          continue;
        }
        check(props[k], value[k], `${path}.${k}`, errors);
      }
      return;
    }
  }
}

export function validateArgs(schema, value) {
  const errors = [];
  try { check(schema, value, '$', errors); } catch (e) { errors.push(String(e.message)); }
  return { ok: errors.length === 0, errors };
}

const deepFreeze = (v) => {
  if (v && typeof v === 'object') { Object.values(v).forEach(deepFreeze); Object.freeze(v); }
  return v;
};

export function createToolRegistry(definitions) {
  const tools = new Map();
  for (const def of definitions) {
    if (!def?.name || typeof def.name !== 'string') throw new Error('tool needs a name');
    if (tools.has(def.name)) throw new Error(`duplicate tool: ${def.name}`);
    if (!def.input || def.input.type !== 'object') throw new Error(`tool ${def.name}: input schema required`);
    if (!def.output || def.output.type !== 'object') throw new Error(`tool ${def.name}: output schema required`);
    validateSchema(def.input, `${def.name}.input`);
    validateSchema(def.output, `${def.name}.output`);
    if (typeof def.handler !== 'function') throw new Error(`tool ${def.name}: handler required`);
    if (!Array.isArray(def.tiers) || def.tiers.length === 0 ||
        def.tiers.some((t) => typeof t !== 'string' || !t))
      throw new Error(`tool ${def.name}: tiers must be non-empty strings`);
    tools.set(def.name, deepFreeze({
      name: def.name, description: String(def.description || ''),
      tiers: [...def.tiers], mutating: !!def.mutating,
      charges: def.charges === 'conversions' ? 'conversions' : null,
      input: structuredClone(def.input), output: structuredClone(def.output),
      handler: def.handler,
    }));
  }

  // Pre-flight without executing: unknown / entitlement / args.
  function preflight(name, args, tier) {
    const tool = typeof name === 'string' ? tools.get(name) : undefined;
    if (!tool) { const e = new Error(`unknown tool: ${name}`); e.code = 'unknown_tool'; e.executed = false; throw e; }
    if (typeof tier !== 'string' || !tool.tiers.includes(tier)) {
      const e = new Error(`not entitled: tier ${tier} cannot call ${name}`);
      e.code = 'not_entitled'; e.executed = false; throw e;
    }
    let snap;
    try { snap = snapshot(args ?? {}); }
    catch (err) {
      const e = new Error(`invalid arguments for ${name}: ${err.message}`);
      e.code = 'invalid_arguments'; e.executed = false; throw e;
    }
    const v = validateArgs(tool.input, snap);
    if (!v.ok) {
      const e = new Error(`invalid arguments for ${name}: ${v.errors.join('; ')}`);
      e.code = 'invalid_arguments'; e.executed = false; throw e;
    }
    return { tool, snap };
  }

  return Object.freeze({
    has: (name) => typeof name === 'string' && tools.has(name),
    list: () => [...tools.values()].map((t) => deepFreeze(structuredClone({
      name: t.name, description: t.description, tiers: t.tiers,
      mutating: t.mutating, charges: t.charges, input: t.input }))),
    check(name, args, { tier } = {}) {
      const { tool } = preflight(name, args, tier);
      return { name: tool.name, mutating: tool.mutating, charges: tool.charges };
    },
    async call(name, args, { tier } = {}) {
      const { tool, snap } = preflight(name, args, tier);
      let raw;
      try { raw = await tool.handler(structuredClone(snap)); }
      catch (err) { err.executed = true; err.code = err.code || 'handler_error'; throw err; }
      let out;
      try { out = snapshot(raw); }
      catch (err) {
        const e = new Error(`invalid tool output from ${name}: ${err.message}`);
        e.code = 'tool_output_invalid'; e.executed = true; throw e;
      }
      const ov = validateArgs(tool.output, out);
      if (!ov.ok) {
        const e = new Error(`invalid tool output from ${name}: ${ov.errors.join('; ')}`);
        e.code = 'tool_output_invalid'; e.executed = true; throw e;
      }
      return out;
    },
  });
}
