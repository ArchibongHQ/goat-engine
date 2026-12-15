# GOAT AI admin UI (local placeholder)
Screens: overview, users, payments, board runs, moderation, support, costs, kill switches,
audit, vendors, flags. Local HTML and JS wired to labelled placeholder fixtures in data.mjs.
Actions mutate local state only, require a reason where money or access is involved, and append
a local audit entry. No hosting, no real users, no real money, no secrets.
Run from the qqueue folder: node ux-eng-legal/scripts/run-local.mjs then open the printed address.
Test: node --test test/admin.test.mjs
Real wiring swaps data.mjs for the admin API behind auth; screens and rules stay.
