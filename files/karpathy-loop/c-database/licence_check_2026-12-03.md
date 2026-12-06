# Licence check — re-checked 3 Dec 2026 ~09:35 WAT (Slice C, Phase 1); Archangel re-checked 3 Dec 2026 ~11:48–11:52 WAT (Agent F)
## Verdicts

| Dataset | Status | Gate | What it means for the DB |
|---|---|---|---|
| `archangel0x01/football-odds-movements-2018-2026` | **RESTRICTIVE (paid-only) — gate CLOSED** (upgraded from UNCLEAR on the 11:48 WAT re-check; the author's own licence terms are paid-only) | Do NOT download | `external_prices` stays empty (verified 0 rows at re-check time). No AH/Pinnacle-close replay until the gate flips to permissive WITH licence text, or Peter purchases the licence (Europe $649 / bundle $1,299, crypto only, no refunds). |
| `adamgbor/club-football-match-data-2000-2025` | **MIT (author's GitHub repo) — underlying-source caveat** (upgraded from UNVERIFIED) | Proceed per Peter ruling 4 (1 Dec 2026) | Loaded as results-based rates only. `price_basis=avg_non_closing` always; price replay forbidden by trigger + views. Licence + provenance carried per row (`licence`, `provenance`, `quarantined` columns) so the corpus can be quarantined later without rebuilding. |

## Archangel — method (3 Dec 2026 re-check, Agent F, ~11:48–11:52 WAT)
- **Verdict changed UNCLEAR → RESTRICTIVE (paid-only).** The 09:35 re-check had
  crashed on Kaggle's own 429 (no licence visible) and left the gate unclear.
  This re-check fetched the Kaggle page successfully AND found the author's
  own written licence terms on vigarchive.com. They are paid-only. No
  permissive licence exists anywhere found.
- Kaggle dataset page, fresh fetch via `browser.open` (verbatim URL
  `https://www.kaggle.com/datasets/archangel0x01/football-odds-movements-2018-2026`,
  page crawled 2026-12-03 10:48 UTC; full text 230 lines): **no licence field
  anywhere.** `browser.find` for "license" returns 0 matches. The "Additional
  Details" section lists only Description + "Updated: 2026-10-07T15:33:20.797Z".
  Other Kaggle datasets rendered by the same crawler DO show a licence line
  (e.g. "## License / CC BY-NC-SA 4.0", "## License / Unknown",
  "## License / Other (specified in description)", "## License / CC0 (Public
  Domain)") — the crawler captures licence fields when present; for Archangel
  it is absent. Two older search-indexed crawls (3 days ago, 12 days ago)
  agree: full description, no licence section.
- Author's own site, fresh fetch via `browser.open`
  (`https://vigarchive.com/datasets/bundle-all-football/`, page crawled
  2026-12-03 10:48 UTC): the page is the author's commercial storefront for
  the same collection and lists this Kaggle dataset as the "Free sample on
  Kaggle" of the "Football Odds History: Europe" product (442M rows ·
  6.27 GB · $649). Verbatim "## License" section (lines 54–64):

  > ## License
  >
  > Standard $1,299
  >
  > 1 person
  >
  > - Use for research, analytics and models
  > - No resale or sharing of the raw files
  > - Credit vigarchive.com when you publish results

  Verbatim pricing: "Bought separately: $1,984" — Europe $649, The Americas
  $349, Asia and Oceania $339, International Competitions $329, Africa $139,
  Match Data $179; bundle $1,299.00 USD, Availability: InStock. Verbatim
  payment terms: "Only USDC and USDT. USDC works on BNB Smart Chain and
  Base. USDT works on BNB Smart Chain." "Crypto payments are final, so we
  cannot offer refunds. Open the free sample on Kaggle and read the schema
  before you buy." Contact: archangel0x01@gmail.com.
- Scope note, recorded honestly: the vigarchive licence section is stated
  for the bundle/products on the author's storefront; the Kaggle free
  sample's own licence is not separately stated anywhere. The sample is free
  to download from Kaggle, but no permissive use licence exists for it, and
  the author's only published terms for this data are the paid licence above.
  That maps to paid-only → restrictive under the gate rule. It is NOT
  "unclear": the author's commercial terms are explicit, and there is no
  permissive statement to weigh against them. The "More data / free samples"
  funnel on the Kaggle page is NOT itself treated as a licence statement.
- Third-party mirror (`ailist.mobilesl.com`, crawled 1 day ago) lists the
  dataset as "License: Paid" — a mirror's label, not the author or Kaggle,
  recorded only as a supporting observation consistent with the paid licence.
- Targeted web searches (3 Dec 2026 ~11:50 WAT) found no CC BY / CC0 / MIT /
  Apache or any permissive licence for this dataset. The only licences
  surfaced belong to unrelated projects (yasaiiko/vigil MIT — a different
  author/project; 0xArchive; foot.io; OddsIntel; Football Charts).
- Kaggle's own Terms of Use apply in addition to any dataset licence.
- **What would flip the gate:** (1) a permissive licence (CC BY / CC0 /
  MIT) stated by the author for this dataset, recorded verbatim with source
  URL + date → download allowed; (2) OR Peter purchases the licence (Europe
  product $649, or the full bundle $1,299; USDC/USDT only, no refunds) —
  purchase is Peter's decision; after a purchase, record the paid licence
  verbatim and load under its terms (1 person; research/analytics/models; no
  resale or sharing of the raw files; credit vigarchive.com when publishing
  results). Secondary blocker regardless: Kaggle downloads require a Kaggle
  account / API token; no signup was done; Peter provides access or downloads
  it himself. Until then: **do not download, do not sign up, do not pay.**
- **What was NOT done in this re-check:** no download, no signup, no
  payment, no loader/schema/live-file change, no change to the database
  (`external_prices` verified 0 rows at re-check time).

## Adamgbor — method (3 Dec 2026 re-check; status UPGRADED)
- The Kaggle dataset page itself still shows **no licence text** in its
  search-indexed copy (same as 1 Dec — page unreadable then, no licence
  section in the crawl now).
- **New primary evidence:** the author's own GitHub repository for the
  identical dataset — `xgabora/Club-Football-Match-Data-2000-2025` — fetched
  3 Dec 2026. It shows **"License: MIT License (MIT)"** with a `LICENSE`
  file in the repo root, 238,858 match records / 38 divisions (identical to
  the Kaggle original's counts), created 2025-01-01. The repo README states
  match results/statistics are sourced from **football-data.co.uk** and Elo
  data from **ClubElo**, and a DeepWiki legal page for the same repo confirms
  the MIT licence (Copyright (c) 2025 xgabora) **with the caveat that the
  underlying data originates from external sources with their own terms of
  use**.
- Recorded licence string in the DB (per row, `external_matches.licence`):
  "MIT (author's GitHub repo xgabora/Club-Football-Match-Data-2000-2025,
  LICENSE file, verified 3 Dec 2026); underlying data from
  football-data.co.uk + ClubElo under their own terms; Kaggle page itself
  shows no licence text".
- **What this changes:** the licence record moves from UNVERIFIED to
  MIT-with-underlying-source-caveat. It does **not** change the price-basis
  rule (odds are non-closing averages — a data-semantics fact, not a
  licence fact) and it does not change Peter's ruling-4 "proceed" posture.
  If the underlying sources' terms ever become an issue, the corpus is
  quarantined with one statement (`UPDATE external_matches SET quarantined=1
  WHERE source='adamgbor'`) and every replay view excludes it — no rebuild.

## Football Charts (unchanged, for completeness)
- CC BY 4.0, DOI 10.5281/zenodo.22295583, v2026.10. No odds, no licence issue.

## How the DB carries this (D11)
- `external_matches.licence` (verbatim string per source), `.provenance`
  (source + file), `.quarantined` (0/1). `v_replayable_matches` filters
  `quarantined = 0`. `ingest_log` records the licence verdict per load.
