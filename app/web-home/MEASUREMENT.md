# Defter website measurement plan

Recorded 23 December 2026. Machine-readable list: `analytics-events.json`
in this folder. The two must match.

No analytics script, tag or cookie is added by this plan. Events are
aggregate counts only, ready for an aggregate analytics tool once a real
account id exists and consent and privacy wording are approved.

Hard rules:

- No personal data in any event or property: no account id, no email, no
  phone, no slip, no booking code, no free text, no fingerprinting.
- Session recording is off and stays off. No replay, no heatmap capture
  of signed-in or support surfaces.
- Private surfaces are never measured with public-site events. See
  `PRIVATE-NOINDEX.md`.

## Events

| Event | Fires when | Properties |
| --- | --- | --- |
| page_view | A public page loads | path |
| hero_cta_click | Hero Try Free Trial clicked | position |
| secondary_click | Hero How it works clicked | position |
| pricing_view | Pricing section enters view | none |
| pricing_toggle | Currency or duration toggled | currency, duration |
| plan_click | A plan button clicked | plan |
| bookie_section_view | Bookies section enters view | none |
| faq_open | A FAQ answer opened | question_index |
| referral_view | Referral card enters view | none |
| support_entry_click | In-app support entry clicked | position |
| legal_page_view | A legal page loads | path |
| ticker_pause | Hits ticker pause toggled | paused |
| phone_pause | Hero phone pause toggled | paused |
| theme_toggle | Light or dark chosen | theme |

## Rollback

Keep the previous published file copy and its hash beside the merge commit.
If the published page is broken, wrong or untrue, restore the previous
published version first, then land a repo revert pull request. Repo copy
and published copy must match again before the incident closes.
