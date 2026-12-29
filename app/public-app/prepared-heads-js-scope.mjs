// Parser slot for frontend renderer proof (prep, behind fallback).
// Purpose: replace hand-written alias text scans with acorn AST +
// eslint-scope bindings. Approved deps: acorn@8.19.2,
// eslint-scope@9.1.3. Until the full frontend caller regression
// suite passes on this path, callers keep the old collector as
// fallback: when deps are missing or parsing fails, this returns
// the fallback verdict tagged by name, never a silent pass.
// Inputs: js source string, options { fallback: () => verdict }.
// Output: { engine: 'acorn-eslint-scope'|'fallback', ok, reason,
//   aliases: [{name, of}], writes: [name], dynamic: bool }.
// Failure: any error returns fallback verdict or ok:false named.

export async function analyzeFrontendJs(js, options = {}) {
  const fallback = typeof options.fallback === 'function'
    ? options.fallback : null;
  const useFallback = (reason) => {
    if (fallback) {
      return { engine: 'fallback', reason, verdict: fallback() };
    }
    return { engine: 'fallback', reason, ok: false, aliases: [],
      writes: [], dynamic: false };
  };
  let acorn; let eslintScope;
  try {
    acorn = await import('acorn');
    eslintScope = await import('eslint-scope');
  } catch {
    return useFallback('parser_deps_missing');
  }
  let ast = null; let lastError = null;
  for (const sourceType of ['script', 'module']) {
    try {
      ast = acorn.parse(String(js ?? ''), {
        ecmaVersion: 'latest', sourceType, locations: false,
      });
      break;
    } catch (error) { lastError = error; }
  }
  if (!ast) {
    return useFallback(`parse_failed:${lastError?.message ?? 'unknown'}`);
  }
  try {
    const scopeManager = eslintScope.analyze(ast, {
      ecmaVersion: 2024, sourceType: ast.sourceType ?? 'script',
      impliedStrict: false,
    });
    const aliases = []; const writes = []; let dynamic = false;
    for (const scope of scopeManager.scopes) {
      if (scope.through?.some((ref) => ref.identifier?.name === 'eval')) {
        dynamic = true;
      }
      for (const variable of scope.variables) {
        for (const def of variable.defs) {
          const init = def.node?.init;
          if (init?.type === 'Identifier') {
            aliases.push({ name: variable.name, of: init.name });
          }
        }
        for (const ref of variable.references) {
          if (ref.isWrite()) writes.push(variable.name);
        }
      }
    }
    // Direct eval / with make scope facts unreliable: fail closed
    // to fallback by name rather than crediting the parser verdict.
    const src = String(js ?? '');
    if (dynamic || /\bwith\s*\(/.test(src)) {
      return useFallback('dynamic_scope_eval_or_with');
    }
    return { engine: 'acorn-eslint-scope', ok: true, reason: null,
      aliases, writes: [...new Set(writes)], dynamic: false };
  } catch (error) {
    return useFallback(`scope_failed:${error?.message ?? 'unknown'}`);
  }
}
