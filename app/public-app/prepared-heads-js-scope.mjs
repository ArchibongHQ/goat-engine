// Parser slot for frontend renderer proof (behind fallback).
// Purpose: replace hand-written alias text scans with acorn AST +
// eslint-scope bindings. Approved deps: acorn@8.19.2,
// eslint-scope@9.1.3. Until the full frontend caller regression
// suite passes on this path, callers keep the old collector as
// fallback: when deps are missing or parsing fails, this returns
// the fallback verdict tagged by name, never a silent pass.
// Inputs: js source string, options { fallback: () => verdict }.
// Output: one uniform verdict on every path:
//   { engine: 'acorn-eslint-scope'|'fallback', ok, reason,
//     aliases: [{name, of}], writes: [name], dynamic: bool,
//     verdict: fallback verdict or null }.
// Failure: any error returns the fallback verdict in that same
// shape, or ok:false named when no fallback was supplied. A
// fallback verdict counts as ok only when it says bound or ok
// true; anything else fails closed.

function uniform(engine, reason, verdict, facts = {}) {
  const ok = engine === 'acorn-eslint-scope'
    ? true
    : Boolean(verdict && (verdict.bound === true
      || verdict.ok === true));
  return {
    engine,
    ok,
    reason: reason ?? null,
    aliases: facts.aliases ?? [],
    writes: facts.writes ?? [],
    dynamic: facts.dynamic ?? false,
    verdict: verdict ?? null,
  };
}

// Dotted path for a member chain rooted at an identifier, such
// as board.featured12.slips; null when any segment is computed
// or the root is not a plain name, because that target cannot
// be named exactly and must not be credited as an alias.
function memberPath(node) {
  const parts = [];
  let current = node;
  while (current?.type === 'MemberExpression') {
    if (current.computed || current.property?.type !== 'Identifier') {
      return null;
    }
    parts.unshift(current.property.name);
    current = current.object;
  }
  if (current?.type !== 'Identifier') return null;
  parts.unshift(current.name);
  return parts.join('.');
}

function aliasSource(node) {
  if (node?.type === 'Identifier') return node.name;
  if (node?.type === 'MemberExpression') return memberPath(node);
  return null;
}

// Walk every AST node once. Alias, write and dynamic facts are
// read from node shapes, never from source text, so a string or
// comment naming eval, with or an assignment earns nothing.
function collectFacts(ast, scopeManager) {
  const aliases = [];
  const writes = new Set();
  let dynamic = false;
  const addAlias = (name, of) => {
    if (name && of && name !== of
      && !aliases.some((x) => x.name === name && x.of === of)) {
      aliases.push({ name, of });
    }
  };
  const visit = (node) => {
    if (!node || typeof node.type !== 'string') return;
    if (node.type === 'VariableDeclarator'
      && node.id?.type === 'Identifier') {
      addAlias(node.id.name, aliasSource(node.init));
    }
    if (node.type === 'AssignmentExpression') {
      if (node.left?.type === 'Identifier') {
        writes.add(node.left.name);
        if (node.operator === '=') {
          addAlias(node.left.name, aliasSource(node.right));
        }
      } else if (node.left?.type === 'MemberExpression') {
        const path = memberPath(node.left);
        if (path) writes.add(path);
        else if (node.left.object?.type === 'Identifier') {
          // Computed write: the root is written, the exact
          // segment cannot be named, so only the root is named.
          writes.add(node.left.object.name);
        }
      }
    }
    if (node.type === 'UpdateExpression'
      && node.argument?.type === 'Identifier') {
      writes.add(node.argument.name);
    }
    if (node.type === 'UnaryExpression' && node.operator === 'delete'
      && node.argument?.type === 'MemberExpression') {
      const path = memberPath(node.argument);
      if (path) writes.add(path);
    }
    if (node.type === 'WithStatement') dynamic = true;
    if (node.type === 'CallExpression'
      || node.type === 'NewExpression') {
      const callee = node.callee;
      // Direct or indirect eval and the Function constructor
      // run code this static proof cannot see.
      if (callee?.type === 'Identifier'
        && (callee.name === 'eval' || callee.name === 'Function')) {
        dynamic = true;
      }
      if (callee?.type === 'MemberExpression'
        && !callee.computed
        && callee.property?.name === 'eval') {
        dynamic = true;
      }
      // Reflective writes name their target as first argument.
      const reflective = callee?.type === 'MemberExpression'
        && !callee.computed
        && ((callee.object?.name === 'Object'
          && ['assign', 'defineProperty', 'defineProperties']
            .includes(callee.property?.name))
          || (callee.object?.name === 'Reflect'
            && ['set', 'defineProperty', 'deleteProperty']
              .includes(callee.property?.name)));
      if (reflective && node.arguments?.[0]?.type === 'Identifier') {
        writes.add(node.arguments[0].name);
      }
    }
    if (node.type === 'ImportExpression') dynamic = true;
    for (const value of Object.values(node)) {
      if (Array.isArray(value)) value.forEach(visit);
      else if (value && typeof value === 'object') visit(value);
    }
  };
  visit(ast);
  // Scope writes cover bindings the AST walk names only as
  // declarations, such as a parameter reassigned in a handler.
  for (const scope of scopeManager.scopes) {
    for (const variable of scope.variables) {
      for (const ref of variable.references) {
        if (ref.isWrite() && ref.init !== true) {
          writes.add(variable.name);
        }
      }
    }
  }
  return { aliases, writes: [...writes], dynamic };
}

export async function analyzeFrontendJs(js, options = {}) {
  const fallback = typeof options.fallback === 'function'
    ? options.fallback : null;
  const useFallback = (reason, facts) => uniform(
    'fallback', reason, fallback ? fallback() : null, facts);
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
    const facts = collectFacts(ast, scopeManager);
    // Eval, Function, with and dynamic import make scope facts
    // unreliable: fail closed to the named fallback, carrying
    // the facts found, rather than crediting the parser verdict.
    if (facts.dynamic) {
      return useFallback('dynamic_scope_eval_or_with', facts);
    }
    return uniform('acorn-eslint-scope', null, null, facts);
  } catch (error) {
    return useFallback(`scope_failed:${error?.message ?? 'unknown'}`);
  }
}
