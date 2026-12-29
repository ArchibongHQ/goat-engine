# Pre-push hook

Install once per clone:

```sh
scripts/install-hooks.sh
```

On every push the hook runs targeted tests for the changed files
only: changed Python modules map to test modules by name, changed
JS files map to node test files by name, changed test files run
themselves. Docs-only pushes take a fast path. A code change with
no mapped targeted test fails closed by name. Load above the
ceiling of 8 refuses to start tests; retry when the box settles.

The hook never runs the exact suite. The exact suite remains the
merge gate in CI or the serial slot.

Emergency override, to be named in the pull request:

```sh
GOAT_PREPUSH_SKIP=1 git push
```
