# Golden-master hook (C1) — coordinate with E7

`freeze.py` pins one run's inputs + verifier outputs into a
golden-master directory with a sha256 manifest, so later verifier
changes can be regression-tested against a pinned board.

## Corpus

The default golden corpus is the **corrected 1 Dec board**
(`~/workspace/daily-runs/2026-12-01/verdicts_v6_corrected.json`, 124
verdicts WITH B1 fields: `market_id`, `market_family`, `raw_prob`,
`p_win`/`p_draw` as fractions on DNB/DC, `score_breakdown`,
`previews_found`). The raw 1 Dec board (`verdicts.json`, 180 verdicts)
lacks B1 fields — `freeze.py` **refuses to pin it** unless
`--allow-incomplete` is passed, because a golden master must be a
board the verifier can actually re-derive from. The gate is two-tier:

- **Hard gate (refusal):** every SELECTION verdict must carry the
  core B1 triple (`market_id`, `market_family`, `raw_prob`). NO_BET
  verdicts are exempt — no market selected, nothing to carry.
- **Soft gate (warning, recorded in the manifest):** DNB/DC verdicts
  lacking `p_win`/`p_draw`. The verifier degrades gracefully on those
  (D2/D3 DISAGREE per rule 25), so they do not block a freeze — but
  they are a real board defect: the corrected 1 Dec file still has 15
  of 27 DNB/DC verdicts without them (the FCSB gap persists), and the
  count is printed on every freeze and stored as
  `dnb_dc_incomplete` in the manifest.

## Use

```bash
# Pin the corrected corpus (from the 1 Dec run folder):
python3 freeze.py --run-dir ~/workspace/daily-runs/2026-12-01 \
    --golden-dir golden_master/c1-freeze/2026-12-01 \
    --verdicts verdicts_v6_corrected.json --date 2026-12-01

# Pin the raw board anyway (records allow_incomplete=true in the manifest):
python3 freeze.py --run-dir ~/workspace/daily-runs/2026-12-01 \
    --golden-dir golden_master/c1-freeze/2026-12-01-raw \
    --verdicts verdicts.json --date 2026-12-01 --allow-incomplete

# Verify a frozen directory against its manifest:
python3 freeze.py --check --golden-dir golden_master/c1-freeze/2026-12-01
```

Exit codes: 0 pinned/intact, 1 golden master corrupt (hash mismatch or
missing file), 2 usage / refused (incomplete board without
`--allow-incomplete`, or missing verdicts file).

## What is frozen

`verdicts` (named file), `slips.json`, `events.json`,
`enrichment_v2.json` (or `enrichment.json`), and, after a verifier run,
`verifier_result_<date>.json` + `verifier_swaps_<date>.json` — each
with its sha256 in `manifest.json`, plus `field_complete`,
`verdicts_total` / `verdicts_incomplete` and the freeze timestamp.

## Coordination with E7

E7 owns the golden-master harness (which test runs the pinned boards
through the verifier and diffs the verdicts). This hook is the
freezing half: E7 consumes `golden_master/corpus/` (its own manifest
and frozen outputs), NOT `golden_master/c1-freeze/<date>/` — the two
directories are deliberately separate so a freeze can never collide
with the E7 corpus. No caller wires freeze yet: the first freeze
invocation must pass `--golden-dir golden_master/c1-freeze/<date>`
explicitly. At the time of writing the E7 staging directory is
empty, so no harness exists yet to wire into — the coordinator pairs
this hook with E7's harness when it lands. The hook is deliberately
standalone (stdlib only, no imports from the verifier) so E7 can call
it from any runner.
