# Frontend parser slot design, Task 6, 2026-12-29

Status: design only. No dependency was added and no product code was changed in this task. No tests were run for this design document. Implementation waits for the owner's decision on the dependency.

## 1. Context and snapshot

The approved frontend caller wiring lives on `origin/fix/slot14-local-flawless-stack-20261229` at head `b152dac1`. It is not on `origin/main` at `6456bb4f`, which is the base of this design branch. All file names, line counts and test counts below describe that approved stack head at the time of this design.

The proof surface is `app/public-app/prepared-heads-frontend-caller.mjs`, about 2,700 lines. It exports:

- `parseRenderedSections(html, css, js)`
- `featuredRendererBound(js)`
- `adoptedRendererBound(js)`
- `observeFrontendSource(options)`
- `frontendPreparedHeads(options)`

The public return shapes are consumed by `app/public-app/prepared-heads-closeout-caller.mjs`, the admin closeout route and the prepared-heads contract. The parser slot must preserve those export names and return shapes.

The current JavaScript proof has two layers:

1. `maskJsLiterals` removes comments and masks strings, templates and regex literals while preserving a small allowlist of container ids and the featured empty-state words.
2. Hand-written regular expressions and character scans then find renderer definitions, execution scopes, reachable scopes, container assignments, router toggles and aliases. The alias collector keeps an `aliasOf` map and an `uncertain` set inside the renderer check, then refuses a credited call when a textual write appears through an alias or owner path.

This wiring was approved with hostile spellings named as limits, not blockers. The repeated review findings were neighbouring spellings of the same idea. A parser plus scope model addresses that cause: names, references, writes and scopes come from syntax, not from nearby text.

The associated `app/public-app/prepared-heads-featured-caller.mjs` (about 1,050 lines) already uses `node:vm` `Script` as a parse gate before its own text proof. It is adjacent work. This design targets the hand-written alias collector in `prepared-heads-frontend-caller.mjs`; unifying the featured caller later is a separate decision.

## 2. Parser survey

Registry facts were read with `npm view` on 2026-12-29. Weekly download figures are npm downloads API values at the same time. Sizes are unpacked published package sizes, not install time disk usage after duplicate resolution.

| Option | Licence | Current version and size | Maintenance state | AST and scope | Verdict for this slot |
|---|---|---|---|---|---|
| `acorn` | MIT | `8.19.2`, 573,296 bytes, 10 files, zero runtime dependencies. Published 2026-12-11. About 350 million weekly downloads. | Long-lived project since 2012, active in December 2026, maintained by Marijn Haverbeke and contributors. Used as the parser base under ESLint via espree. | Full ESTree-compatible AST for scripts and modules. No scope analyser. Needs `eslint-scope` or a local scope pass beside it. | Recommended parser. Smallest dependency footprint, mature and standard AST. |
| `meriyah` | ISC | `7.4.7`, 1,424,680 bytes, 34 files, zero runtime dependencies. Published 2026-12-17. About 9.9 million weekly downloads. | Active since 2019, four maintainers, recent release. README states ECMAScript 2024 compliance with some stage 3 options. | Full ESTree-compatible AST, optional ranges and locations. No scope analyser. Needs a scope pass beside it. | Not recommended as primary. Larger package and less proven with `eslint-scope`, with no scope advantage. |
| Node `vm` | MIT (Node itself) | Built into Node. Repository host runs Node `v24.20.0`; `app/package.json` engines are `>=22 <27`. Zero installed package bytes. | Maintained with Node releases and security releases. | No AST API and no scope information. `new vm.Script(code)` compiles and validates classic script syntax; `runInContext` executes it. `vm.compileFunction` also exposes no AST or bindings. | Rejected for scope analysis. Useful only as a syntax gate, which the featured caller already does. It cannot name aliases, bindings or writes. |
| `eslint-scope` | BSD-2-Clause | `9.1.3`, 184,998 bytes, plus `estraverse` 5.3.0 (BSD-2-Clause, 37,094 bytes) and `@types/estree` 1.0.11 (MIT, 26,448 bytes). Published 2026-12-11. About 269 million weekly downloads. | Maintained by the ESLint organisation under the OpenJS Foundation. | Scope analyser only. Takes an ESTree AST and returns scopes, variables, definitions and references, including dynamic `with` and direct `eval` flags. Needs a parser beside it. | Recommended companion to acorn. The ESLint/espree pairing is the proven path for ESTree scope analysis. |

## 3. Recommendation, cost and the decision the owner would make

Recommendation: add `acorn@8.19.2` as the parser and `eslint-scope@9.1.3` as the scope analyser, both pinned exactly, with a committed lockfile for the `app` workspace. The two direct packages bring two transitive packages, `estraverse@5.3.0` and `@types/estree@1.0.11`.

Rationale:

- Acorn gives a standard ESTree AST with syntax errors that can fail closed by name.
- `eslint-scope` gives hoisting, block scope, function and arrow scope, catch bindings, class scope, `var` and parameter handling, reference resolution, and dynamic `eval`/`with` signals. Those are the exact rules the hand-written collector has been approximating.
- The pair is the same parser and scope stack used by ESLint through espree, so edge syntax has broad test coverage outside this repository.
- Meriyah offers no scope analysis and is larger, so it does not reduce the dependency count or the custom scope code.
- Node `vm` gives neither AST nor scope, so it does not solve the cause.

Downsides, stated plainly:

- The public-app caller slice is dependency-free today. The `app/package.json` root declares no dependencies and `app/public-app` has no package file. Three unrelated workspace packages (`app/apps/web`, `app/bot`, `app/db/pglite-harness`) do declare dependencies, but none is in this proof path. This change ends the zero-dependency property for the frontend proof path.
- Unpacked package size for the selected four packages is about 822 KB (573,296 + 184,998 + 37,094 + 26,448 bytes). The installed footprint may be slightly larger due to directory layout, and a new `app/package-lock.json` is needed because the app root has no lockfile today.
- Two direct dependencies and two transitive packages add update duty, security advisory review duty, licence notice duty and lockfile review duty. The update lane must rerun the regression suites on every parser or scope bump and treat a new syntax form as a test addition.
- `eslint-scope` is built for ESTree nodes. Any acorn syntax option that produces non-standard nodes must be rejected or tested before adoption.
- If the parser is removed before the old collector is retired, the parser path fails to import. The slot must fail closed, so renderer proof becomes false and the frontend surface reports featured and adopted proof missing by name. After the old collector is retired there is no text fallback, so removal breaks that proof until a replacement parser is installed.

Exact decision for the owner if he approves this slot:

> Approve adding `acorn@8.19.2` and `eslint-scope@9.1.3` (with transitive `estraverse@5.3.0` and `@types/estree@1.0.11`) to `app/package.json` with a committed `app/package-lock.json`, and authorise the parser-slot implementation lane behind the old collector fallback until the full frontend caller regression suite passes.

A second, separate decision is whether `prepared-heads-featured-caller.mjs` should also move to the same parser slot later. It is not required for this port.

## 4. Port design

### 4.1 Slot boundary

Proposed new internal module: `app/public-app/prepared-heads-js-scope.mjs`. It owns parsing, scope analysis and the renderer/alias verdict. No product file is created in this design task.

`prepared-heads-frontend-caller.mjs` keeps:

- `parseRenderedSections`, HTML and CSS hiding rules, router toggle and tab allowance checks that are not JavaScript alias analysis.
- board binding, subscriber file reading, mobile proof binding, `observeFrontendSource` and `frontendPreparedHeads`.
- the old collector functions behind a clearly named fallback until the retirement step.

The slot function shape:

```text
analyzeFrontendJs(js, options) -> {
  ok: boolean,                 // false on any parse or analysis failure
  reason: string | null,       // named fail-closed reason
  featuredRendererBound: boolean,
  adoptedRendererBound: boolean
}
```

The caller keeps returning the same booleans and the same missing-proof names. No new success path and no new spend permission is introduced.

### 4.2 Pipeline

1. Parse `js` as a classic script with acorn (`ecmaVersion: 'latest'`, `sourceType: 'script'`, `locations: true`, `ranges: true`). This matches the served `app.js`. Module-only syntax fails parse and earns no proof, with reason `module_syntax_unsupported`. A parse error earns no proof, with reason `parse_failed`.
2. Build a scope model with `eslint-scope` (`ecmaVersion: 'latest'`, `sourceType: 'script'`, `optimistic: false`). The model records scopes, variables, definitions, references, resolved bindings, write references, direct `eval` and `with` scopes.
3. Normalise credited targets. A target is the container expression assigned to `.innerHTML` for `featured12`, `featuredSlips` or `boardSlips`, from `$('<id>')` or `document.getElementById('<id>')`. Reads through `.innerHTML` are reads. Assignments, compound assignments, updates, deletes, `Object.assign`, `Reflect.set`, `Object.defineProperty`, descriptor writes and destructuring writes to a target or an alias are writes.
4. Bind aliases from AST definitions, not text:
   - variable declarations, parameter bindings, destructuring patterns and defaults;
   - assignments, logical and conditional expressions whose value may carry the target;
   - object and array literals and spread copies;
   - member expressions and call arguments that pass the target by reference;
   - callback parameters and wrapper call arguments, including nested wrappers;
   - getters, setters and methods that may return or mutate the target.
   An alias inherits the canonical target path. A binding that cannot be resolved to one canonical path is marked uncertain and fails closed on any write along a possible target path.
5. Evaluate writes through any alias. Any write to the target, a target prefix, an alias of either, or through a reflective helper using either refuses the credited proof, whether or not the write looks reachable. Reads of the target through any alias pass.
6. Evaluate the renderer shape on the AST. The same conditions as today remain: a reachable scope's final container assignment renders rows on the non-empty path and shows the named empty state on the empty path only, with the guard and mapped rows tied to the featured rows for `featured12` and to the board rows for `boardSlips`. Function declarations, arrows, methods, classes, calls, dead scopes, overwrites and redefinitions are resolved by bindings, not by regex ranges.
7. Unknown helper calls that receive the target or an alias are escapes. An escape into a call that is not defined in the same parsed source marks the binding uncertain and refuses later writes or an unverifiable proof. This prevents a callback hidden inside an external wrapper from being credited.

### 4.3 Public rules kept unchanged

- Parse failure, unreadable source or unsupported syntax fails closed with a named reason and no proof.
- A read, declaration or plain rebind of an alias writes nothing and passes.
- A write through any alias refuses proof.
- Proof is judged per reachable scope on the final container assignment, preserving the dead scope, overwrite and tied-row rules in the current suite.

## 5. Shapes closed by the parser and shapes still open

Closed by AST and scope analysis, where the hand-written collector cannot be complete:

| Shape | What the parser closes |
|---|---|
| `Object.assign` and `Reflect.set` storage | The callee and argument nodes resolve to the target or alias binding even through nested aliases, parenthesised calls, default values, property holders and wrapper functions. Direct patterns already partly handled by regex become structural, including writes split across temporaries. |
| Getters and setters | Class and object getters/setters are distinct AST nodes. A getter that returns or mutates a target path is resolved as a reference and write/escape, not missed as a property spelling. |
| Spread | Object spread, array spread and call spread are explicit nodes. Copies through `{...target}` or `[...target]` and arguments passed through `fn(...args)` propagate aliasing or fail closed instead of being invisible to a text pattern. |
| Callback by reference | Passing a method or target alias as a value (`register(view.inner.load)`, `const cb = view.load`) creates a reference binding the callback, so a later call or write through it is resolved to the same target. |
| Wrapper-nested callbacks | Argument-to-parameter flow is followed through same-source wrapper calls at any depth. Once a target reaches an unknown external call or callback, the escape is marked uncertain and fails closed. |

Shapes the parser still cannot close, and the fail-closed rule for each:

| Shape | Why static scope cannot close it | Rule |
|---|---|---|
| `eval` and `Function` constructor | Code is built or loaded at runtime, outside the parsed source. | If a direct or indirect eval or `Function` construction is reachable in the parsed source, refuse proof with reason `dynamic_code`. Never execute the source to find out. |
| `with` statement | `with` changes name resolution dynamically by object shape. | Any `with` statement in the parsed source refuses proof with reason `with_statement`. |
| Dynamic or computed property names | The property key is only known at runtime. | A computed write through a target or alias path refuses proof. A computed read stays a read unless it can carry a target into a later write or escape, in which case it fails closed. |
| Proxy, host getters, prototype mutation | Behaviour lives outside the parsed call graph. | Escapes to unknown host objects and reflective calls on target prefixes mark the binding uncertain. Writes through uncertain bindings refuse. |
| Other scripts and inline event handlers | The proof parses one served source, not every script that can touch the page. | The proof is limited to the parsed `app.js`; if another source can hold the target, the proof must be treated as unproven. The current caller reads only its named subscriber files. |
| Runtime writes from external callers | Another loaded script or devtools can mutate DOM or objects after load. | Not provable by static analysis. The proof remains a source-shape proof, not a runtime guarantee, and this limit is named in the checks. |
| Module syntax in a classic script | Served `app.js` is a classic script. | Parse as script only; module-only syntax fails parse and earns no proof with a named reason. |

## 6. Acceptance gate and current regression suite counts

Counts below are static counts of `test(` declarations in the files at stack head `b152dac1`. They were not executed for this design task. No file currently lists `test.skip` or `test.todo`.

Core gate for the port, `app/tests/prepared-heads-frontend-caller.test.mjs`: 15 tests.

1. `featured, adopted 51 and unavailable prove, mobile named missing`
2. `bound mobile artefact proves motion, stale or wrong head refuses`
3. `stale, withheld and mismatched boards fail closed by name`
4. `rendered section order rule is exact`
5. `hand-made empty board and future mobile proof earn nothing`
6. `hidden, commented or dead-string featured proof earns nothing`
7. `tab allowance, showing context and final assignment refuse`
8. `router tie, dead scope and tied rows refuse`
9. `dead toggle, conditional untie and method receiver refuse`
10. `dead scope variants, nested untie and overwritten credit refuse`
11. `neighbouring scope and overwrite forms refuse`
12. `computed, alias and static neighbouring forms refuse`
13. `logical, callback-side, property and default aliases refuse`
14. `producer exact categories match the board contract`
15. `asserted frontend source shapes earn no proof`

Companion suites that must stay green because they import the same module or the prepared-heads contract:

| Test file | Count | Test names |
|---|---:|---|
| `app/tests/featured12-renderer.test.mjs` | 13 | `featured surface is allowlisted and link rebuilt`; `paid tier serves featured, free trial serves none`; `subscriber files render featured before adopted 51`; `empty, unavailable and invalid-code rows serve no legs`; `shortfall reason survives the paid boardForTier re-clean`; `featured proof needs the renderer call shape, not a string`; `dead call shape earns no featured renderer proof`; `statement-position regex earns no featured renderer proof`; `keyword-position regex earns no featured renderer proof`; `division pairing leaks no featured renderer proof`; `class-context regex earns no featured renderer proof`; `no-semicolon class field leaks no featured proof`; `paren field, comment terminator, keyword name leak nothing` |
| `app/tests/mobile-motion-proof-producer.test.mjs` | 5 | `valid capture produces artefact proving mobile motion`; `asserted booleans alone produce nothing`; `each broken binding refuses by name`; `boundary capture at judgement time and minimum height passes`; `capture script observes page state, never verdicts` |
| `app/public-app/test/prepared-heads.test.mjs` | 12 | `bare-boolean judge is not exported for production callers`; `missing evidence fails closed, spend blocked, backend named`; `bare boolean judge is not exported for production callers`; `ready local alone never allows spend; owner approval required`; `truthy non-boolean source proof does not pass`; `admin producer rejects login-only audit and withheld board`; `clean incident queue passes only with ack mechanism proof`; `unknown or malformed incident status blocks beside ack mechanism`; `producers derive ready evidence from observed artefacts`; `producers fail closed on malformed or reordered artefacts`; `dashboard featured evidence needs board and service fences`; `missing source surface is all-false, never ready` |
| `app/tests/prepared-heads-closeout-caller.test.mjs` | 7 | `real observers run, unproven proof stays missing by name`; `one deliberately broken surface shows not ready`; `unknown and unproven incidents block admin beside mechanism`; `injected fixture observers cannot complete readiness`; `loaded mobile proof and receipts reach the real observers`; `caller pipeline artefacts cannot prove a different board`; `throwing admin artefacts fail closed by name` |
| `app/tests/prepared-heads-backend-caller.test.mjs` | 6 | `health mechanics prove; no expectation, binding stays missing`; `asserted summary pipeline record never proves pipeline`; `withheld, stale, mismatched or unreconciled artefacts never prove pipeline`; `bound board and receipt artefacts prove pipeline only`; `producer rejects unbound health and unreconciled pipeline shapes`; `fabricated seam manifest never binds, even when expected matches` |
| `app/tests/prepared-heads-chats-caller.test.mjs` | 5 | `local fake runs derive ready chats evidence, spend blocked`; `observed source binds quota to the tier policy limit`; `missing or malformed bundle fails closed by name`; `producer rejects negative or fractional quota use`; `stale or mismatched bundle binding fails closed by name` |
| `app/tests/prepared-heads-dashboard-caller.test.mjs` | 3 | `dashboard surface proves from bound board and isolated store`; `stale, withheld and mismatched boards fail closed by name`; `unbound board earns no dashboard proof at all` |
| `app/admin-ui/test/prepared-heads-caller.test.mjs` | 5 | `real admin artefacts derive ready admin evidence, spend still blocked`; `open incident and non-owner audit fail closed by name`; `clean queue, login-only audit and withheld board are judged honestly`; `wrong step-up window and empty artefacts never pass`; `server route serves admin readiness from real board history` |
| `app/admin-ui/test/prepared-heads-closeout-route.test.mjs` | 5 | `manifest entry is owner only with step-up`; `body may carry only expected bindings`; `non-owner and stale step-up are refused before any verdict`; `owner closeout names unregistered artefacts, spend false`; `live route: anon 401, admin 403, owner needs step-up` |

Totals: core suite 15 tests; directly importing the frontend caller module are the core 15, the mobile producer 5 and the closeout caller 7, total 27; the whole listed prepared-heads family is 76 tests. The acceptance gate for switching the slot is all 15 core tests passing with every current dead shape refused and every live control passing, plus the companion suites above staying green.

## 7. Migration plan and rollback

Each step is small and leaves the old collector as the default until the parser path clears the whole suite.

1. Dependency step, only after the owner's approval: add pinned `acorn` and `eslint-scope` to `app/package.json`, commit `app/package-lock.json`, and verify install, licence notices and audit output. No product code switches yet.
2. New module step: add `prepared-heads-js-scope.mjs` with parse, scope model, target normalisation and renderer verdict. No caller change yet. Add focused test cases for the five newly closed shapes and the fail-closed `eval`, `with`, computed-key and escape rules in a new test file. Keep them listed separately from the existing gate.
3. Parity step: run the new module against every case in the 15-test core suite and the companion suites through a temporary harness and compare old and new verdicts. Any live-control refusal or dead-shape acceptance blocks the switch. No default behaviour changes in this step.
4. Switch step: make `featuredRendererBound` and `adoptedRendererBound` call the new module by default, keeping the old collector code and a one-line fallback switch in place. Run all suites listed in section 6. Land only through the exact suite gate. Rollback in this step is one code switch back to the old collector; there is no data migration and no state to undo.
5. New-shape step: land the new regression tests that prove `Object.assign`/`Reflect.set` storage, getters/setters, spread, callback by reference and wrapper-nested callbacks refuse, and that their live controls pass. Verify no existing live control became stricter than allowed.
6. Retirement step, after the parser path has stayed green through a review cycle: remove the old JavaScript masker, regex scope finder and alias collector from `prepared-heads-frontend-caller.mjs`, and keep the parser module as the only JavaScript proof path. Rollback for this step is `git revert` of the retirement commit, which restores the old collector from history; the parser dependency remains until The owner decides to remove it.

Rollback if the dependency itself causes install, audit or runtime problems: revert the dependency and switch steps together, restore `app/package.json` and the lockfile from the previous commit, and keep the old collector default. No data is written by the proof and no live state is changed, so rollback is a code and lockfile revert.

## 8. Effort estimate

This is an estimate, not a promise.

- About 2 to 3 implementation lanes: one lane for dependency plus parser/scope module, one lane for parity and the default switch, and one optional lane for the new-shape regression tests and old collector retirement.
- About 10 to 20 new focused test cases in 1 to 3 new test blocks, on top of the 15 existing core tests and the 61 companion tests listed above.
- Roughly 300 to 500 lines of new parser adapter and scope rules, plus about 700 to 1,200 lines removed when the old collector is retired. Those line counts are estimates; the exact diff depends on how much renderer-shape logic moves into the AST walker.
- Expect one review cycle per lane and one extra cycle for the retirement diff.

## 9. Limits of this design

- This document states an estimate, not a performance or compatibility promise. No parser was installed in this task.
- No tests were run for this document. Counts in section 6 are static counts from the approved stack head `b152dac1`.
- The design covers the frontend caller proof. It does not change the featured parser caller, backend, admin, dashboard, chat, money, booking or Oracle surfaces.
- Static scope analysis cannot prove against runtime mutation, external scripts, host getters, proxies, evaluation or computed keys; those shapes fail closed as named above.
- Implementation and any dependency addition wait for the owner's approval.
