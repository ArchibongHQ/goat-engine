# GOAT AI app

Subscriber app code lives inside the goat-engine repo (Peter decision, 13 Dec 2026 — one repo, no separate goat-ai-app repo). Security zones are enforced by directory boundaries plus the signed-bundle allowlist: engine internals never cross into app code except through bundle-bridge.

- bundle-bridge/ — signed-bundle bridge, Slice A (P1-21 to P1-24)
