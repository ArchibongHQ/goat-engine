#!/bin/sh
# Install repo git hooks for this clone: points core.hooksPath at
# .githooks so the pre-push targeted-test hook runs on every push.
set -eu
cd "$(git rev-parse --show-toplevel)"
git config core.hooksPath .githooks
chmod +x .githooks/pre-push
echo "hooks installed: core.hooksPath=.githooks"
echo "pre-push runs targeted tests for changed files; docs-only fast path;"
echo "emergency override: GOAT_PREPUSH_SKIP=1 git push (name why in the PR)"
