# Local flawless surface sweep

Run the five-surface sweep from a clean checkout at the exact head
being proven:

`node scripts/local-flawless-sweep.mjs --out-dir artifacts/local-flawless-sweeps/<date>`

The sweep probes frontend, backend, user chats, dashboard and God
Mode, binds raw responses and test logs by hash, and fails closed on
a missing capture, stale artefact, wrong run identity or failing
surface. Dated artefacts prove only the head and date named inside
them. Regenerate fresh artefacts at the settled head before claiming
local flawless proof. This tool never buys, deploys, books or sends
anything.
