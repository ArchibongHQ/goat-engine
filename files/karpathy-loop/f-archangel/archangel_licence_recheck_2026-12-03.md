# Archangel licence re-check — 3 Dec 2026 ~11:48–11:52 WAT (Agent F, Karpathy Loop Phase 1 follow-up)

Peter instructed 3 Dec 2026 ~11:46 WAT: "ensure archangel is downloaded and used."
That instruction is GATED on the dataset's licence. This re-check was run before any
download, signup or payment.

Dataset: `archangel0x01/football-odds-movements-2018-2026` — 63,597 matches,
~37M price updates, Pinnacle/Singbet/SBOBET/Bet365, 1X2/AH/O-U.

## Verdict: RESTRICTIVE (paid-only) — gate does NOT flip to permissive

The author's only published licence terms for this data are paid-only.
The Kaggle page carries no licence statement at all. No permissive licence
(CC BY / CC0 / MIT / Apache) exists for this dataset anywhere found.

**Consequence: STOP. Do not download, do not sign up, do not pay.
`external_prices` stays 0. Verified in the DB at re-check time: 0 rows.**

## Evidence (verbatim, with source URLs + dates)

### 1. Kaggle dataset page — fresh fetch, NO licence field

- Source: https://www.kaggle.com/datasets/archangel0x01/football-odds-movements-2018-2026
- Fetched: 3 Dec 2026 ~11:48 WAT via `browser.open` (page crawled 2026-12-03 10:48 UTC).
  This time the fetch SUCCEEDED — no 429 (the 3 Dec ~09:35 re-check had crashed
  on Kaggle's own 429). Full page text returned, 230 lines.
- `browser.find` for the string "license" on the fetched page: **0 matches**.
- The page's "Additional Details" section (lines 223–230) lists only:
  - "Description: ## About this dataset This dataset follows the betting market
    for 63,597 football matches played between July 2018 and June 2026. ..."
  - "Updated: 2026-10-07T15:33:20.797Z"
  - There is NO License line. Compare: other Kaggle datasets rendered by the
    same crawler in the same search DO show a licence line (e.g. "## License /
    CC BY-NC-SA 4.0", "## License / Unknown", "## License / Other (specified
    in description)", "## License / CC0 (Public Domain)"). The crawler
    captures licence fields when present — for Archangel it is absent.
- Two older search-indexed crawls of the same page (3 days ago and 12 days
  ago) also show the full description with no licence section.
- The description's "More data" section (line 219–221) funnels to the paid
  bundle: "Details and free samples:
  https://vigarchive.com/datasets/bundle-all-football/". The funnel itself is
  NOT treated as a licence statement either way.

### 2. Author's own site (vigarchive) — written licence, paid-only

- Source: https://vigarchive.com/datasets/bundle-all-football/
- Fetched: 3 Dec 2026 ~11:48 WAT via `browser.open` (page crawled 2026-12-03 10:48 UTC).
- The page is the author's commercial storefront for the same collection.
  It lists this Kaggle dataset as the "Free sample on Kaggle" of the
  "Football Odds History: Europe" product (442M rows · 6.27 GB · $649).
- Verbatim "## License" section (lines 54–64):

  > ## License
  >
  > Standard $1,299
  >
  > 1 person
  >
  > - Use for research, analytics and models
  > - No resale or sharing of the raw files
  > - Credit vigarchive.com when you publish results

- Verbatim pricing (lines 20–32): "Bought separately: $1,984" — Europe $649,
  The Americas $349, Asia and Oceania $339, International Competitions $329,
  Africa $139, Match Data $179. Bundle price $1,299.00 USD, Availability:
  InStock (lines 104–108).
- Verbatim payment terms (lines 78–80, 89–92): "Only USDC and USDT. USDC
  works on BNB Smart Chain and Base. USDT works on BNB Smart Chain."
  "Crypto payments are final, so we cannot offer refunds. Open the free
  sample on Kaggle and read the schema before you buy." Contact:
  archangel0x01@gmail.com.
- Scope note, recorded honestly: this licence section is stated for the
  bundle/products on the author's storefront; the Kaggle free sample's own
  licence is not separately stated anywhere. The sample is free to download
  from Kaggle, but no permissive use licence exists for it, and the author's
  only published terms for this data are the paid licence above. That maps
  to paid-only → restrictive under the gate rule. It is NOT treated as
  "unclear": the author's commercial terms are explicit, and there is no
  permissive statement to weigh against them.

### 3. Third-party mirror — weak signal, NOT a licence statement

- Source: https://ailist.mobilesl.com/tool/bdlkfb (search-indexed copy, crawled 1 day ago).
- Verbatim: "Updated : 04.11.26, Tag : No, Category : Datasets, License : Paid, Views : 1".
- This is a mirror's label, not the author or Kaggle. Recorded only as a
  supporting observation, consistent with the author's paid licence above.

### 4. Targeted searches — no permissive licence anywhere

- Searches run 3 Dec 2026 ~11:50 WAT:
  - "archangel0x01 football-odds-movements-2018-2026 Kaggle license"
  - "\"archangel0x01\" OR \"vigarchive\" football odds dataset license terms"
  - "vigarchive.com datasets license \"research\" \"no resale\" football odds"
- No CC BY / CC0 / MIT / Apache or any permissive licence for this dataset
  was found. The only licences surfaced belong to unrelated projects
  (yasaiiko/vigil MIT — a different author and project; 0xArchive;
  foot.io; OddsIntel; Football Charts). None of them is this dataset.

## What would flip the gate

1. A permissive licence (CC BY / CC0 / MIT) stated by the author for this
   dataset, recorded verbatim with source URL + date → download allowed.
2. OR Peter purchases the licence — Europe product $649, or the full bundle
   $1,299 (USDC/USDT only, no refunds). Purchase is Peter's decision, not
   the agent's. After a purchase, record the paid licence verbatim and load
   under its terms (1 person; research/analytics/models; no resale or
   sharing of the raw files; credit vigarchive.com when publishing results).
   The Kaggle free sample alone does not carry a use licence.
3. Secondary blocker regardless of licence: downloading from Kaggle requires
   a Kaggle account / API token. No signup was done (forbidden by the task).
   If the gate ever flips, Peter provides access or downloads it himself.

## What was NOT done

- No download (no file fetched from Kaggle or vigarchive).
- No signup (no Kaggle account, no API token, no vigarchive account).
- No payment (no crypto sent, no purchase).
- No change to the loader, the schema, or any live file. No change to the
  database (`external_prices` verified 0 rows at re-check time).
- No change to the backfill runner or its lock.

## Files

- This report: `f-archangel/archangel_licence_recheck_2026-12-03.md`
- Updated licence_check copy (Archangel section replaced, for the
  coordinator/parent to land): `f-archangel/licence_check_2026-12-03_ARCHANGEL_RECHECK.md`
- Original (unchanged): `c-database/licence_check_2026-12-03.md`
