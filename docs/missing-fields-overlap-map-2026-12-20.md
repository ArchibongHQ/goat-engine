# Missing fields slice overlap map, 20 Dec 2026

Scope: revised plan sections 3 to 5 and section 9 step 4, resumed
alongside the frozen Oracle, Servy, Arbiter and market completeness
work. This map names every frozen branch checked, the overlap with
this slice, and the queue decision. Nothing is omitted silently.

This slice touches three files: `files/enrich_v2.py`,
`files/gismo_missing_fields.py` and its test. Every field is
display or shadow only. Pricing promotion is none.

## Map

| Frozen work | Head | File overlap with this slice | Real overlap | Decision |
|---|---|---|---|---|
| `feat/v2-market-completeness` | `78014f8b` | None | Completeness honesty. That branch adds a market manifest. Main already carries a market manifest from `21729ef6`, so the branch version would regress it. | Queue for reconciliation against main. Do not combine into this branch. |
| `feat/v2-phase1-safety-a` | `35446eaa` | None | Coverage manifest and heartbeat. This slice adds a coverage family and a named enrichment step that a coverage manifest can read later. | Queue. No code combine needed now. |
| `feat/v2-phase1-safety-b` | `e2be5c7d` | None | Servy worker sequencer, settlement slot and closing sweep state. This slice adds paced fetch jobs, so a sequencer would govern them later. | Queue as Servy. Combining it here would widen the pull request into runtime control. |
| `feat/v2-phase2-context-shadow` | `c655b6e5` | None | Context shadow fields. Same shadow rule as this slice. | Queue. Shared rule only. |
| `feat/v2-phase34-verifier-blend` | `1494f142` | None | Verifier and blend promotion. This slice stays shadow until a promotion gate like that one passes. | Queue. No reader added here. |
| `feat/arbiter-core` | `4afda3cc` | None | Arbiter fact check contract. The `missing_fields_shadow` block carries route status and field values an Arbiter can cite later. | Queue. Block shape is the safe combine point. No Arbiter code in this branch. |
| `feat/arbiter-slips-karpathy` | `6f1dd050` | None | Arbiter slips, booking guard and Karpathy audit. Pick and booking logic. | Queue. Unrelated to enrichment fields. |
| Oracle free wiring | merged, PR 864 | None | Oracle route knowledge named the sibling families. Already on main. | Combined by base. Nothing to add. |
| Oracle blocked adapters | merged, PR 865 | None | Lawful adapter boundary. Already on main. | Combined by base. Nothing to add. |
| Oracle adopt live | merged, PR 549 | None | Oracle identity rules. Already on main. | Combined by base. Nothing to add. |

## Safe combine in this branch

Only the shared evidence shape is combined here: one
`missing_fields_shadow` block per fixture with explicit route
status, source, shadow flag and pricing promotion none. Oracle,
Arbiter, verifier and presentation readers can consume that shape
later without this slice touching pick, slip, booking or pricing
code.

## Queue order after this slice

1. Market completeness reconciliation against the manifest already
   on main.
2. Arbiter core, then Arbiter slips and Karpathy, after their own
   exact head gates.
3. Servy worker sequencer with phase 1 safety, then context shadow,
   then verifier and blend, each on its own branch and gate.

Heavy gates run serially, suites capped at 2 workers, load at most
8. Built is not merged. Merged is not live. Live is not proven.
