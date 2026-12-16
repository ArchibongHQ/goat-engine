# Q104 Baseline-gated CI
Known failures are recorded in ci-baseline.json with owner and date. CI fails on any new failure
and reports fixed ones so the baseline burns down. A permanently red suite is not tolerated,
because it hides new regressions. Runner: scripts/check-baseline.mjs.
