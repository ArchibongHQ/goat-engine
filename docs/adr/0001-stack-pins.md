# ADR 0001: Stack pins re-verified at scaffold (P1-05)

Status: accepted locally, 13 Dec 2026 (WAT). Deploy gated on hosting.
Context: pins drift silently when ranges float, and a scaffold that
needs an install before CI runs cannot prove itself on a clean box.
Decision: exact pins below, no ranges, each dependency installed with
the slice that first needs it, lockfile committed then.
Consequences: upgrades are deliberate edits with a registry recheck.
The scaffold stays zero-dependency, so CI is green before any install.
Revisit trigger: a pin blocks a security patch, or workspace count
outgrows npm workspaces.

Checked against npm registry 13 Dec 2026. Exact pins, no ranges, install with
the slice that first needs each dependency; lockfile committed then.

| Layer | Pin | Drift vs 12 Dec foundations |
|---|---|---|
| Node.js | 26.x (.nvmrc; engines >=22 <27 for local dev) | none |
| TypeScript | 7.0.2 (+ 6.0 API side-by-side if tooling needs it) | none |
| Next.js | 16.5.1 (take 15 Dec security patch on arrival) | none |
| grammY | 1.48.0 (package name `grammy` only: typosquat warning) | none |
| Vercel AI SDK | ai 7.1.5 | patch drift from 7.1.4, accepted |
| Drizzle ORM | 0.45.4 (no 1.0 RC) | none |
| Zod | 4.6.7 | pinned at scaffold as planned |
| Vitest | 5.1.2 | pinned at scaffold as planned |

Scaffold itself is zero-dependency (node:test, node --check, pattern lint) so
CI is green before any install. npm workspaces chosen over pnpm: no extra
tool to install on the box; revisit if workspace count outgrows it.
