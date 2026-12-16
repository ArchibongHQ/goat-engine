# Q105 One-command local
Run: node scripts/run-local.mjs then open the printed local address. It serves the admin UI and
this slice docs with placeholder data, no accounts, no keys, no network calls out.
Full stack local (database container, mocked providers, seed script, pre-commit secret scan and
formatting, onboarding doc with a C4 diagram) is specified here and plugs in at integration;
this slice must not invent a second stack. Pre-commit: secret scan plus formatter, always.
