# GOAT AI website measurement plan

No analytics script, tag or cookie is added by this plan. Event names are
ready for Umami and Clarity once real account IDs exist and consent and
privacy wording are approved. No personal data, slip, booking code or free
text goes in any event property.

## Events

| Event | Fires when | Properties |
| --- | --- | --- |
| page_view | Page loads | path, theme |
| hero_cta_click | Hero Try Free Trial clicked | position |
| secondary_click | Hero How it works clicked | position |
| ticker_pause | Hits ticker pause toggled | paused |
| phone_pause | Hero phone pause toggled | paused |
| pricing_toggle | Currency or duration toggled | currency, duration |
| plan_click | A plan button clicked | plan |
| faq_open | A FAQ answer opened | question index |
| bookie_section_view | Bookies section enters view | none |
| challenge_click | Challenge entry clicked | position |
| code_hub_click | Code Hub entry clicked | position |
| telegram_copy | Telegram handle copied | none |
| theme_toggle | Light or dark chosen | theme |

## A/B hypotheses, documented only

No split runs until a baseline exists. Each test declares the smallest
worthwhile lift before it starts, uses a two-proportion sample size at
alpha 0.05 and power 0.80, splits 50/50, and does not peek.

1. Hero Direction 2, "Every fixture checked. One clear story.", against
   Direction 1 campaign voice. Metric: hero Try Free Trial clicks divided
   by hero views.
2. Top dated hits ticker against a static proof strip. Metric: pricing
   section views divided by page views.

## Rollback

Keep the previous published file copy and its hash beside the merge commit.
If the published page is broken, wrong or untrue, restore the previous
published version first, then land a repo revert pull request. Repo copy
and published copy must match again before the incident closes.
